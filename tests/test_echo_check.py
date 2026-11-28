"""`autobot.echo_check`: the measures, on synthetic arrays, and the refusals.

No test opens a microphone or a speaker, or loads a speech model.
"""

import math
import socket
import sys
from pathlib import Path

import numpy as np
import pytest

from autobot import echo_check
from autobot.config import CONFIG_ENV_VAR, ReflexConfig, parse_config
from autobot.echo_check import (
    EchoCheckError,
    Play,
    Results,
    Try,
    attenuation_db,
    check_host,
    heard,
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


def test_the_verdict_passes_when_all_three_hold() -> None:
    outcome = verdict(Results(plays(db=20.0), tries(9)))
    assert outcome.passed
    assert outcome.lines[-1] == "echo-check: pass"


def test_8_of_10_recognitions_fail() -> None:
    outcome = verdict(Results(plays(), tries(8)))
    assert not outcome.passed
    assert outcome.lines[2] == (
        "double-talk: 8 of 10 recognised, slowest 0.60 s (needs at least 9 of 10): fail"
    )
    assert outcome.lines[-1] == "echo-check: fail"


def test_one_play_under_20_db_fails() -> None:
    outcome = verdict(Results((*plays(9), Play(19.9)), tries(10)))
    assert not outcome.passed
    assert outcome.lines[0].startswith("attenuation: worst 19.9 dB")
    assert outcome.lines[0].endswith(": fail")


def test_one_self_trigger_fails_and_is_named() -> None:
    outcome = verdict(Results((*plays(9), Play(30.0, ('reflex "cancel"',))), tries(10)))
    assert not outcome.passed
    assert outcome.lines[1] == (
        'self-triggers: 1 of 10 plays (play 10: reflex "cancel"): fail'
    )


def test_fewer_than_ten_plays_fail() -> None:
    assert not verdict(Results(plays(9), tries(10))).passed


def test_without_the_double_talk_test_it_does_not_pass() -> None:
    outcome = verdict(Results(plays()))
    assert not outcome.passed
    assert outcome.lines[0] == (
        "attenuation: worst 25.0 dB, mean 25.0 dB over 10 plays "
        "(needs at least 20 dB in 10): pass"
    )
    assert (
        outcome.lines[1] == "self-triggers: none in 10 plays (needs none in 10): pass"
    )
    assert outcome.lines[2] == "double-talk: not run (TALK=1 runs it): fail"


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


def test_the_committed_fixture_is_16_khz_mono_speech() -> None:
    samples = read_fixture(
        Path(__file__).parent / "fixtures" / "audio" / "echo-check.wav", RATE
    )
    assert len(samples) > 5 * RATE
    assert np.abs(samples).max() > 3000
