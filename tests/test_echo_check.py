"""`autobot.echo_check`: the measures, on synthetic arrays, and the refusals.

No test opens a microphone or a speaker, or loads a speech model.
"""

import math
import socket
import sys
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from autobot import echo_check
from autobot.config import (
    CONFIG_ENV_VAR,
    Config,
    ReflexConfig,
    load_config,
    parse_config,
)
from autobot.echo_check import (
    SERVER_VOICE,
    EchoCheckError,
    Play,
    Results,
    Try,
    Voiced,
    attenuation_db,
    check_host,
    clip_names,
    fixture_path,
    heard,
    load_clips,
    measure,
    read_fixture,
    verdict,
)

RATE = 16000
WAKES = ["autobot"]
REFLEXES = (
    ReflexConfig("cancel", "cancel", True, "Cancel everything?"),
    ReflexConfig("stop talking", "quiet", True, "Stop talking?"),
)


def tone(level: float, seconds: float = 1.0, hertz: float = 1000.0) -> np.ndarray:
    """A sine at `hertz`, `level` of int16 full scale, as int16 samples."""
    time = np.arange(int(seconds * RATE)) / RATE
    return np.round(level * 32767 * np.sin(2 * np.pi * hertz * time)).astype(np.int16)


def plays(count: int = 10, db: float = 25.0) -> tuple[Play, ...]:
    return tuple(Play(db) for _ in range(count))


def tries(recognised: int, count: int = 10) -> tuple[Try, ...]:
    return tuple(
        Try(True, 0.6) if number < recognised else Try(False) for number in range(count)
    )


# --- attenuation ------------------------------------------------------------


def test_a_tone_30_db_lower_measures_30_db() -> None:
    raw = tone(0.5)
    cancelled = tone(0.5 * 10 ** (-30 / 20))
    assert attenuation_db(raw, cancelled) == pytest.approx(30.0, abs=0.05)


def test_an_untouched_recording_measures_0_db() -> None:
    raw = tone(0.3)
    assert attenuation_db(raw, raw.copy()) == pytest.approx(0.0, abs=1e-9)


def test_a_silent_cancelled_recording_is_infinitely_lower() -> None:
    assert attenuation_db(tone(0.3), np.zeros(RATE, dtype=np.int16)) == math.inf


def test_a_silent_raw_recording_is_refused() -> None:
    with pytest.raises(EchoCheckError, match="raw recording is pure silence"):
        attenuation_db(np.zeros(RATE, dtype=np.int16), tone(0.1))


# --- what a transcript sets off ---------------------------------------------


def test_heard_names_a_reflex_before_its_wake() -> None:
    assert heard("Autobot, cancel.", WAKES, REFLEXES) == 'reflex "cancel"'
    assert heard("auto bot stop talking", WAKES, REFLEXES) == 'reflex "stop talking"'


def test_heard_names_a_wake_that_is_not_a_reflex() -> None:
    assert heard("hey autobot cancel", WAKES, REFLEXES) == 'wake "autobot"'
    assert heard("Autobot.", WAKES, REFLEXES) == 'wake "autobot"'


def test_heard_is_none_for_other_speech() -> None:
    assert heard("cancel that order", WAKES, REFLEXES) is None
    assert heard("", WAKES, REFLEXES) is None


# --- the verdict ------------------------------------------------------------


def results(
    reflex: tuple[Play, ...],
    said: tuple[Try, ...] | None = None,
    mother: tuple[Play, ...] | None = None,
) -> Results:
    """Both personas' plays: Mother's as good as `plays()` unless given."""
    return Results(
        (
            Voiced("reflex", reflex),
            Voiced("mother", plays() if mother is None else mother),
        ),
        said,
    )


def test_the_verdict_passes_when_all_three_hold() -> None:
    outcome = verdict(results(plays(db=20.0), tries(9), plays(db=20.0)))
    assert outcome.passed
    assert outcome.lines[-1] == "echo-check: pass"


def test_8_of_10_recognitions_fail() -> None:
    outcome = verdict(results(plays(), tries(8)))
    assert not outcome.passed
    assert outcome.lines[4] == (
        "double-talk: 8 of 10 recognised, slowest 0.60 s (needs at least 9 of 10): fail"
    )
    assert outcome.lines[-1] == "echo-check: fail"


def test_one_play_under_20_db_fails() -> None:
    outcome = verdict(results((*plays(9), Play(19.9)), tries(10)))
    assert not outcome.passed
    assert outcome.lines[0].startswith("reflex: attenuation: worst 19.9 dB")
    assert outcome.lines[0].endswith(": fail")


def test_one_self_trigger_fails_and_is_named() -> None:
    outcome = verdict(results((*plays(9), Play(30.0, ('reflex "cancel"',))), tries(10)))
    assert not outcome.passed
    assert outcome.lines[1] == (
        'reflex: self-triggers: 1 of 10 plays (play 10: reflex "cancel"): fail'
    )


def test_fewer_than_ten_plays_fail() -> None:
    assert not verdict(results(plays(9), tries(10))).passed
    assert not verdict(results(plays(), tries(10), plays(9))).passed
    assert not verdict(Results((), tries(10))).passed


def test_without_the_double_talk_test_it_does_not_pass() -> None:
    outcome = verdict(results(plays()))
    assert not outcome.passed
    assert outcome.lines[0] == (
        "reflex: attenuation: worst 25.0 dB, mean 25.0 dB over 10 plays "
        "(needs at least 20 dB in 10): pass"
    )
    assert outcome.lines[1] == (
        "reflex: self-triggers: none in 10 plays (needs none in 10): pass"
    )
    assert outcome.lines[4] == "double-talk: not run (TALK=1 runs it): fail"


# --- every persona's voice (MO-20) -------------------------------------------


def test_each_persona_is_reported_in_a_block_of_its_own() -> None:
    outcome = verdict(results(plays(db=25.0), tries(10), plays(db=22.0)))
    assert outcome.passed
    assert [line.split(":")[0] for line in outcome.lines] == [
        "reflex",
        "reflex",
        "mother",
        "mother",
        "double-talk",
        "echo-check",
    ]
    assert outcome.lines[2] == (
        "mother: attenuation: worst 22.0 dB, mean 22.0 dB over 10 plays "
        "(needs at least 20 dB in 10): pass"
    )
    assert outcome.lines[3] == (
        "mother: self-triggers: none in 10 plays (needs none in 10): pass"
    )


def test_a_reflex_heard_in_either_voice_fails_the_check() -> None:
    heard_one = (*plays(9), Play(30.0, ('reflex "stop talking"',)))
    in_mothers = verdict(results(plays(), tries(10), heard_one))
    assert not in_mothers.passed
    assert in_mothers.lines[1].endswith(": pass")
    assert in_mothers.lines[3] == (
        'mother: self-triggers: 1 of 10 plays (play 10: reflex "stop talking"): fail'
    )
    in_autobots = verdict(results(heard_one, tries(10)))
    assert not in_autobots.passed
    assert in_autobots.lines[1].endswith(": fail") and in_autobots.lines[3].endswith(
        ": pass"
    )
    # A voice that is not cancelled deeply enough fails it too.
    shallow = verdict(results(plays(), tries(10), plays(db=12.0)))
    assert not shallow.passed and shallow.lines[2].endswith(": fail")


class FakeDevice:
    """A speaker and two microphones: the raw one hears the clip, the cancelled one less.

    `leak` maps a clip, by its first sample, to what the listener then
    transcribes in the cancelled recording.
    """

    def __init__(self, cancelled_db: float = 30.0) -> None:
        self.played: list[int] = []
        self.gain = 10 ** (-cancelled_db / 20.0)
        self.leak: dict[int, list[str]] = {}

    def record(self, clip: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.played.append(int(clip[0]))
        cancelled = np.round(clip * self.gain).astype(np.int16)
        # The first sample survives, so that `listen` knows whose clip it was.
        cancelled[0] = clip[0]
        return clip, cancelled

    def listen(self, recording: np.ndarray) -> list[str]:
        return self.leak.get(int(recording[0]), [])


def clip(marker: int) -> np.ndarray:
    samples = tone(0.5)
    samples[0] = marker
    return samples


def test_the_playback_test_plays_each_personas_clip_ten_times_on_a_fake_device() -> (
    None
):
    device = FakeDevice()
    said: list[str] = []
    voices = measure(
        {"reflex": clip(1), "mother": clip(2)},
        device.record,
        device.listen,
        ["autobot"],
        REFLEXES,
        said.append,
    )
    assert [voiced.persona for voiced in voices] == ["reflex", "mother"]
    assert device.played == [1] * 10 + [2] * 10
    for voiced in voices:
        assert len(voiced.plays) == 10
        assert all(29.0 < play.attenuation_db < 31.0 for play in voiced.plays)
        assert all(play.heard == () for play in voiced.plays)
    outcome = verdict(Results(voices, tries(10)))
    assert outcome.passed
    # Two blocks, one a persona, and the plays are said as they come.
    assert sum(line.startswith("reflex:") for line in outcome.lines) == 2
    assert sum(line.startswith("mother:") for line in outcome.lines) == 2
    assert (
        said[0] == "The reflex voice, 10 times:"
        and said[11] == "The mother voice, 10 times:"
    )
    assert said[1].startswith("  play 1 of 10: 30.0 dB lower; set off nothing")


def test_a_reflex_heard_in_mothers_clip_on_the_fake_device_fails_the_check() -> None:
    device = FakeDevice()
    device.leak[2] = ["Autobot, stop talking."]
    voices = measure(
        {"reflex": clip(1), "mother": clip(2)},
        device.record,
        device.listen,
        ["autobot"],
        REFLEXES,
        lambda line: None,
    )
    reflex, mother = voices
    assert all(play.heard == () for play in reflex.plays)
    assert all(play.heard == ('reflex "stop talking"',) for play in mother.plays)
    outcome = verdict(Results(voices, tries(10)))
    assert not outcome.passed
    assert outcome.lines[3].startswith("mother: self-triggers: 10 of 10 plays")
    # And the other way round: autobot's own clip setting off a wake.
    device.leak = {1: ["autobot"]}
    voices = measure(
        {"reflex": clip(1), "mother": clip(2)},
        device.record,
        device.listen,
        ["autobot"],
        REFLEXES,
        lambda line: None,
    )
    assert voices[0].plays[0].heard == ('wake "autobot"',)
    assert not verdict(Results(voices, tries(10))).passed


def test_each_persona_has_a_clip_of_its_own() -> None:
    assert fixture_path("reflex") == Path("tests/fixtures/audio/echo-check.wav")
    assert fixture_path("mother") == Path("tests/fixtures/audio/echo-check-mother.wav")
    assert fixture_path("fleet").name == "echo-check-fleet.wav"


# --- the refusals and the fixture -------------------------------------------


def test_check_host_refuses_another_host_with_the_listeners_line() -> None:
    config = parse_config(
        {
            "host": {"nuc_hostname": "nuc"},
            "audio": {"input_device": "pipewire", "output_device": "pipewire"},
            "wake_phrases": [
                {"phrase": "autobot", "kind": "text_match", "target": "ack"}
            ],
        }
    )
    check_host(config, "NUC")
    with pytest.raises(EchoCheckError) as raised:
        check_host(config, "wsl-dev")
    assert str(raised.value) == "echo-check runs on the NUC only; this host is wsl-dev"


def test_main_refuses_off_the_nuc_in_one_line_before_touching_audio(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "autobot.toml"
    path.write_text(
        '[host]\nnuc_hostname = "nuc"\n'
        '[audio]\ninput_device = "pipewire"\noutput_device = "pipewire"\n'
        '[[wake_phrases]]\nphrase = "autobot"\nkind = "text_match"\ntarget = "ack"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv(CONFIG_ENV_VAR, str(path))
    monkeypatch.setattr(socket, "gethostname", lambda: "wsl-dev")
    # Importing sounddevice would fail the test: the refusal must come first.
    monkeypatch.setitem(sys.modules, "sounddevice", None)

    assert echo_check.main([]) == 1
    captured = capsys.readouterr()
    assert captured.err == "echo-check runs on the NUC only; this host is wsl-dev\n"
    assert captured.out == ""


def test_main_refuses_while_the_listener_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "autobot.toml"
    path.write_text(
        '[host]\nnuc_hostname = "nuc"\n'
        '[audio]\ninput_device = "pipewire"\noutput_device = "pipewire"\n'
        '[[wake_phrases]]\nphrase = "autobot"\nkind = "text_match"\ntarget = "ack"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv(CONFIG_ENV_VAR, str(path))
    monkeypatch.setattr(socket, "gethostname", lambda: "nuc")
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    from autobot.listener import control

    monkeypatch.setattr(control, "listener_pid", lambda: 4242)

    assert echo_check.main([]) == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert "needs the listener down (it runs as pid 4242)" in err


@pytest.mark.parametrize("persona", ["reflex", "mother"])
def test_the_committed_fixture_of_each_persona_is_16_khz_mono_speech(
    persona: str,
) -> None:
    root = Path(__file__).parent.parent
    samples = read_fixture(root / fixture_path(persona), RATE)
    assert len(samples) > 5 * RATE
    assert np.abs(samples).max() > 3000


def test_the_two_committed_clips_are_two_voices() -> None:
    root = Path(__file__).parent.parent
    reflex = read_fixture(root / fixture_path("reflex"), RATE)
    mother = read_fixture(root / fixture_path("mother"), RATE)
    assert len(reflex) != len(mother) or not np.array_equal(reflex, mother)


def test_a_missing_clip_says_how_to_make_one_for_each_persona(tmp_path: Path) -> None:
    with pytest.raises(EchoCheckError) as refused:
        read_fixture(tmp_path / "echo-check-mother.wav", RATE)
    assert "echo-check-mother.wav" in str(refused.value)
    assert "synthesise.py --only echo-check" in str(refused.value)


# --- the server's voice is a third clip (MV-26) -------------------------------------


def config_with_server_voice(enabled: bool) -> Config:
    config = load_config()
    return replace(config, server=replace(config.server, tts_enabled=enabled))


def fixtures(root: Path, *names: str) -> None:
    """A stand-in clip, a second of tone, for each of `names` under `root`."""
    for name in names:
        path = root / fixture_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(tone(1.0).astype("<i2").tobytes())


def test_the_server_voice_is_played_only_while_it_is_enabled() -> None:
    assert clip_names(config_with_server_voice(False)) == ["reflex", "mother"]
    assert clip_names(config_with_server_voice(True)) == [
        "reflex",
        "mother",
        "mother-server",
    ]
    assert SERVER_VOICE == "mother-server"
    assert fixture_path(SERVER_VOICE) == Path(
        "tests/fixtures/audio/echo-check-mother-server.wav"
    )


def test_three_blocks_with_the_server_voice_on_and_two_with_it_off(
    tmp_path: Path,
) -> None:
    fixtures(tmp_path, "reflex", "mother", SERVER_VOICE)
    for enabled, blocks in ((True, 3), (False, 2)):
        config = config_with_server_voice(enabled)
        clips = load_clips(config, tmp_path)
        device = FakeDevice()
        voices = measure(
            clips,
            device.record,
            device.listen,
            ["autobot"],
            REFLEXES,
            lambda line: None,
        )
        assert len(voices) == blocks
        outcome = verdict(Results(voices, tries(10)))
        assert outcome.passed
        names = [line.split(":")[0] for line in outcome.lines[:-2]]
        assert names == [name for name in clip_names(config) for _ in range(2)]
        assert ("mother-server" in names) is enabled
        # Ten plays of each clip, and of no other.
        assert len(device.played) == 10 * blocks


def test_a_reflex_heard_in_the_server_voices_block_fails_the_check(
    tmp_path: Path,
) -> None:
    config = config_with_server_voice(True)
    clips = {"reflex": clip(1), "mother": clip(2), SERVER_VOICE: clip(3)}
    device = FakeDevice()
    device.leak[3] = ["Autobot, cancel."]
    voices = measure(
        clips, device.record, device.listen, ["autobot"], REFLEXES, lambda line: None
    )
    assert [voiced.persona for voiced in voices] == clip_names(config)
    outcome = verdict(Results(voices, tries(10)))
    assert not outcome.passed
    assert outcome.lines[1].endswith(": pass") and outcome.lines[3].endswith(": pass")
    assert outcome.lines[5].startswith(
        'mother-server: self-triggers: 10 of 10 plays (play 1: reflex "cancel"'
    )
    # A server voice not cancelled deeply enough fails it too (EC-4's first condition).
    shallow = FakeDevice()
    quiet = {"reflex": clip(1), "mother": clip(2)}
    good = measure(
        quiet, shallow.record, shallow.listen, ["autobot"], REFLEXES, lambda line: None
    )
    weak = FakeDevice(cancelled_db=10.0)
    (server,) = measure(
        {SERVER_VOICE: clip(3)},
        weak.record,
        weak.listen,
        ["autobot"],
        REFLEXES,
        lambda line: None,
    )
    failed = verdict(Results((*good, server), tries(10)))
    assert not failed.passed and failed.lines[4].startswith(
        "mother-server: attenuation"
    )
    assert failed.lines[4].endswith(": fail")


def test_a_missing_server_fixture_names_the_target_that_makes_it(
    tmp_path: Path,
) -> None:
    fixtures(tmp_path, "reflex", "mother")
    with pytest.raises(EchoCheckError) as missing:
        load_clips(config_with_server_voice(True), tmp_path)
    message = str(missing.value)
    assert "echo-check-mother-server.wav" in message
    assert "make server-echo-fixture" in message and "GAMEON1" in message
    assert "\n" not in message
    # With the voice off the file is not looked for.
    assert set(load_clips(config_with_server_voice(False), tmp_path)) == {
        "reflex",
        "mother",
    }
