"""`autobot.listener.service`, `ack` and `control`: what runs without hardware."""

from __future__ import annotations

import argparse
import io
import json
import os
import signal
import socket
import sys
import wave
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from autobot.config import (
    CONFIG_ENV_VAR,
    DEFAULT_REFLEXES,
    REFLEX_CANCEL,
    REFLEX_QUIET,
    TonesConfig,
    resolve_repo_path,
)
from autobot.listener import ack, control, service
from autobot.listener.audio import AudioError, WrongHostError, require_nuc
from autobot.listener.detector import Frame, WakeEvent
from autobot.listener.engines.text_match import TextMatchDetector, Transcript
from autobot.listener.events import (
    Event,
    EventPublisher,
    ReflexEvent,
    ScoreEvent,
    TranscriptEvent,
)
from autobot.listener.reflex import KIND_REFLEX, ReflexListener
from autobot.listener.service import (
    ACK_TAIL_SECONDS,
    Pipeline,
    RecentAudio,
    SnapshotError,
    Speaking,
    answer_requests,
    answer_snapshot_request,
    step,
    write_snapshot,
)
from autobot.listener.vad import SpeechGate

from .conftest import (
    FIXED_TIME,
    FRAME_SAMPLES,
    SAMPLE_RATE,
    NetworkAccessError,
    load_clip,
    make_config,
    silence,
)

CONFIG_TEXT = """
[host]
nuc_hostname = "the-nuc"

[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"
"""


class AlwaysSpeech:
    def probability(self, frame: Frame) -> float:
        return 1.0

    def reset(self) -> None:
        return None


class CountingDetector:
    """Fires on the third frame of each stretch and on its end."""

    def __init__(self) -> None:
        self.fed = 0
        self.resets = 0

    def _event(self) -> WakeEvent:
        return WakeEvent("autobot", "ack", "fake", 1.0, FIXED_TIME)

    def feed(self, frame: Frame) -> WakeEvent | None:
        self.fed += 1
        return self._event() if self.fed == 3 else None

    def end_of_speech(self) -> WakeEvent | None:
        return self._event()

    def reset(self) -> None:
        self.fed = 0
        self.resets += 1


def test_the_network_guard_is_active() -> None:
    with pytest.raises(NetworkAccessError):
        socket.create_connection(("192.0.2.1", 9), timeout=0.1)
    with pytest.raises(NetworkAccessError):
        socket.getaddrinfo("example.invalid", 80)
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"


def test_pipeline_feeds_every_detector_and_collects_events() -> None:
    detectors = [CountingDetector(), CountingDetector()]
    pipeline = Pipeline(SpeechGate(AlwaysSpeech()), detectors)
    events = [len(pipeline.process(frame)) for frame in silence(4)]
    assert events == [0, 0, 2, 0]
    assert [detector.fed for detector in detectors] == [4, 4]
    pipeline.reset()
    assert [detector.resets for detector in detectors] == [1, 1]
    assert not pipeline.gate.in_speech


def test_require_nuc_refuses_another_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "gethostname", lambda: "wsl-box")
    with pytest.raises(WrongHostError) as error:
        require_nuc(make_config(nuc_hostname="the-nuc"), "the listener")
    assert str(error.value) == "the listener runs on the NUC only; this host is wsl-box"
    monkeypatch.setattr(socket, "gethostname", lambda: "the-nuc")
    require_nuc(make_config(nuc_hostname="the-nuc"), "the listener")


def test_the_listener_refuses_to_run_off_the_nuc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    config.write_text(CONFIG_TEXT)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config))
    monkeypatch.setattr(socket, "gethostname", lambda: "wsl-box")
    # main() installs signal handlers; keep the test process's own.
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    assert service.main() == service.EXIT_PERMANENT
    captured = capsys.readouterr()
    assert captured.err == "the listener runs on the NUC only; this host is wsl-box\n"


def test_the_ack_command_refuses_to_run_off_the_nuc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    config.write_text(CONFIG_TEXT)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config))
    monkeypatch.setattr(socket, "gethostname", lambda: "wsl-box")
    assert ack.main([]) == 1
    assert "runs on the NUC only" in capsys.readouterr().err


def test_the_acknowledgement_is_the_open_tone_rendered_to_memory() -> None:
    clip = ack.render(TonesConfig())
    assert clip.samples.dtype == np.int16
    assert clip.samples.ndim == 1
    # A brief blip: the whole open tone is a quarter of a second at most.
    assert 0.05 < clip.seconds <= 0.25
    assert int(np.abs(clip.samples).max()) > 1000
    # The open tone, from no voice model: nothing is spoken.
    assert clip.samples.tolist() == ack.render(TonesConfig(), "open").samples.tolist()


def test_the_ack_command_refuses_a_verb_it_does_not_know(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert ack.main(["ding"]) == 2
    assert (
        "usage: python -m autobot.listener.ack "
        "[open|close|heard|caught|taken|waiting|fallback]"
    ) in capsys.readouterr().out


def test_the_unit_is_rendered_from_the_template() -> None:
    template = resolve_repo_path(control.UNIT_TEMPLATE).read_text()
    unit = control.render_unit(template, Path("/srv/autobot"))
    assert "@REPO_ROOT@" not in unit
    assert "ExecStart=/srv/autobot/.venv/bin/python -m autobot.listener\n" in unit
    assert "StandardOutput=append:/srv/autobot/run/listener.log\n" in unit
    assert "Restart=on-failure\n" in unit
    assert "WantedBy=default.target\n" in unit


def test_the_unit_is_not_rendered_for_a_path_with_a_space() -> None:
    with pytest.raises(control.ControlError, match="space"):
        control.render_unit("x", Path("/srv/my autobot"))


def test_the_unit_path_follows_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert control.unit_path() == (
        tmp_path / "systemd" / "user" / "autobot-listener.service"
    )
    assert not control.unit_installed()


def test_process_stats_reads_this_process() -> None:
    stats = control.process_stats(os.getpid())
    assert stats is not None
    assert stats.pid == os.getpid()
    assert stats.cpu_seconds > 0
    assert stats.uptime_seconds >= 0
    assert stats.rss_bytes > 1_000_000
    assert control.process_stats(2**22 + 1) is None


def test_only_a_listener_process_counts_as_the_listener() -> None:
    # This test process is pytest, not `python -m autobot.listener`.
    assert not control.is_listener(os.getpid())


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(5, "5 s"), (192, "3 min 12 s"), (7500, "2 h 5 min"), (200000, "2 d 7 h 33 min")],
)
def test_durations_read_naturally(seconds: int, text: str) -> None:
    assert control._duration(seconds) == text


# --- stretches, their scores and the snapshot (studio plan step 7) ------------


class ScriptedVad:
    """Speech probabilities from a list, one per frame; quiet after it ends."""

    def __init__(self, scores: list[float]):
        self._scores = list(scores)

    def probability(self, frame: Frame) -> float:
        return self._scores.pop(0) if self._scores else 0.0

    def reset(self) -> None:
        return None


class PeakDetector:
    """Stands in for a model-scored detector: `last_peak`, no transcript."""

    phrase = "autobot"
    kind = "peak"

    def __init__(
        self,
        peak: float,
        fire_on: int | None = None,
        margins: tuple[int, int] | None = None,
    ):
        self._peak = peak
        self._fire_on = fire_on
        self.fed: list[Frame] = []
        self.last_peak: float | None = None
        if margins is not None:
            self.gate_margins = margins

    def feed(self, frame: Frame) -> WakeEvent | None:
        self.fed.append(frame)
        if len(self.fed) == self._fire_on:
            # Once only.
            self._fire_on = None
            return WakeEvent(self.phrase, "other", self.kind, 0.5, FIXED_TIME)
        return None

    def end_of_speech(self) -> WakeEvent | None:
        self.last_peak = self._peak
        self.fed = []
        return None

    def reset(self) -> None:
        self.fed = []


def numbered(count: int, start: int = 0) -> list[Frame]:
    """Frames that can be told apart: frame `n` holds the value `start + n`."""
    return [
        np.full(FRAME_SAMPLES, start + index, dtype=np.int16) for index in range(count)
    ]


def drive(pipeline: Pipeline, recent: RecentAudio, frames: list[Frame]) -> list[Event]:
    """Run frames through `step` with a fake publisher; return what it was given.

    Each frame also goes to the rolling buffer, as the `recent` consumer's does.
    """
    published: list[Event] = []
    for frame in frames:
        recent.hear(frame)
        step(pipeline, recent, frame, published.append)
    return published


def one_stretch(speech: int = 2) -> list[float]:
    """VAD scores for five quiet frames, `speech` frames of speech, and the quiet after."""
    return [0.0] * 5 + [1.0] * speech + [0.0] * 8


def seconds_of(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        assert wav.getframerate() == SAMPLE_RATE
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        return wav.getnframes() / wav.getframerate()


def test_every_stretch_gets_one_score_event_with_the_next_identifier() -> None:
    scores = one_stretch() * 3
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector(0.25)])
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    published = drive(pipeline, recent, numbered(len(scores)))
    assert published == [
        ScoreEvent("autobot", "peak", 0.25, identifier, FIXED_TIME)
        for identifier in (1, 2, 3)
    ]
    assert recent.identifiers() == [1, 2, 3]


def test_a_held_stretch_is_its_pre_roll_its_speech_and_its_hangover() -> None:
    scores = one_stretch(speech=2)
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector(0.25)])
    recent = RecentAudio()
    drive(pipeline, recent, numbered(len(scores)))
    audio = recent.stretch_audio(1)
    assert audio is not None
    # Frames 2 to 4 are the pre-roll, 5 and 6 the speech, 7 to 12 the hangover.
    assert [int(value) for value in audio[::FRAME_SAMPLES]] == list(range(2, 13))
    assert audio.dtype == np.int16
    # The rolling buffer holds every microphone frame, speech or not.
    buffer = recent.buffer_audio()
    assert buffer is not None
    assert len(buffer) == len(scores) * FRAME_SAMPLES


def test_a_wake_inside_a_stretch_is_published_after_that_stretchs_score() -> None:
    scores = [0.0] * 5 + [1.0] * 6 + [0.0] * 8
    # Fires on the fifth frame it is fed: three of pre-roll, then the second of speech.
    detector = PeakDetector(0.9, fire_on=5)
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [detector])
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    published = drive(pipeline, recent, numbered(len(scores)))
    # Scored once, early, at the score it fired at; not again when it ended.
    assert published == [
        ScoreEvent("autobot", "peak", 0.5, 1, FIXED_TIME),
        WakeEvent("autobot", "other", "peak", 0.5, FIXED_TIME),
    ]
    # The stretch went on after the wake, and what is held went on with it.
    audio = recent.stretch_audio(1)
    assert audio is not None
    assert [int(value) for value in audio[::FRAME_SAMPLES]] == list(range(2, 17))


def test_a_stretch_cut_short_by_the_acknowledgement_is_held_up_to_the_wake() -> None:
    scores = [0.0] * 5 + [1.0] * 6 + one_stretch()
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector(0.9, fire_on=5)])
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    frames = numbered(len(scores))
    published = drive(pipeline, recent, frames[:7])
    assert [type(event) for event in published] == [ScoreEvent, WakeEvent]
    # What the service does after the acknowledgement was spoken.
    pipeline.reset()
    recent.reset()
    later = drive(pipeline, recent, [*frames[11:], *silence(8)])
    assert later == [ScoreEvent("autobot", "peak", 0.9, 2, FIXED_TIME)]
    first = recent.stretch_audio(1)
    assert first is not None
    assert [int(value) for value in first[::FRAME_SAMPLES]] == [2, 3, 4, 5, 6]


def test_the_widest_gate_is_the_one_whose_stretches_are_numbered_and_held() -> None:
    # Speech, seven quiet frames, speech again: the default gate (hangover 6)
    # hears two stretches, the wide one (hangover 10) hears one.
    scores = [0.0] * 14 + [1.0] * 2 + [0.0] * 7 + [1.0] * 2 + [0.0] * 12
    narrow = PeakDetector(0.25)
    wide = PeakDetector(0.75, margins=(12, 10))
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [narrow, wide])
    assert pipeline.stretch_gate.pre_roll_frames == 12
    assert pipeline.stretch_gate.hangover_frames == 10
    assert pipeline.gate.pre_roll_frames == 3
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    published = drive(pipeline, recent, numbered(len(scores)))
    # One stretch, one score event per detector, in the detectors' order.
    assert published == [
        ScoreEvent("autobot", "peak", 0.25, 1, FIXED_TIME),
        ScoreEvent("autobot", "peak", 0.75, 1, FIXED_TIME),
    ]
    assert pipeline.stretches == 2
    audio = recent.stretch_audio(1)
    assert audio is not None
    # Twelve frames of pre-roll (2 to 13), both bursts, and ten of hangover.
    assert [int(value) for value in audio[::FRAME_SAMPLES]] == list(range(2, 35))


def test_detectors_with_different_wishes_get_a_stretch_gate_that_covers_both() -> None:
    long_before = PeakDetector(0.25, margins=(12, 4))
    long_after = PeakDetector(0.75, margins=(2, 10))
    pipeline = Pipeline(SpeechGate(ScriptedVad([])), [long_before, long_after])
    gate = pipeline.stretch_gate
    assert (gate.pre_roll_frames, gate.hangover_frames) == (12, 10)


def test_a_detector_with_no_score_for_the_stretch_reports_none() -> None:
    scores = one_stretch()
    # CountingDetector has neither a transcript nor a peak.
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)), [CountingDetector()], [("autobot", "fake")]
    )
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    published = drive(pipeline, recent, numbered(len(scores)))
    # It fires on the third frame: the score it fired at is all there is.
    assert published[0] == ScoreEvent("autobot", "fake", 1.0, 1, FIXED_TIME)
    assert isinstance(published[1], WakeEvent)

    class Mute(CountingDetector):
        def feed(self, frame: Frame) -> WakeEvent | None:
            return None

        def end_of_speech(self) -> WakeEvent | None:
            return None

    scores = one_stretch()
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)), [Mute()], [("autobot", "fake")]
    )
    published = drive(pipeline, RecentAudio(clock=lambda: FIXED_TIME), numbered(19))
    assert published == [ScoreEvent("autobot", "fake", None, 1, FIXED_TIME)]


def test_the_fixtures_give_one_score_event_per_stretch_with_rising_identifiers(
    text_match_pipeline: Pipeline,
) -> None:
    recent = RecentAudio()
    frames: list[Frame] = []
    for clip in ("unrelated_speech", "autobot", "near_miss_auto", "room_noise"):
        frames += [*load_clip(clip), *silence(12)]
    published = drive(text_match_pipeline, recent, frames)
    scores = [event for event in published if isinstance(event, ScoreEvent)]
    wakes = [event for event in published if isinstance(event, WakeEvent)]
    assert text_match_pipeline.stretches >= 3
    # One per stretch, numbered from 1 with no gaps.
    assert [event.stretch for event in scores] == list(
        range(1, text_match_pipeline.stretches + 1)
    )
    assert all(event.phrase == "autobot" for event in scores)
    assert all(event.kind == "text_match" for event in scores)
    assert all(event.score is not None and 0.0 < event.score <= 1.0 for event in scores)
    # The one wake comes straight after the score event of its own stretch.
    assert len(wakes) == 1
    before = published[published.index(wakes[0]) - 1]
    assert isinstance(before, ScoreEvent)
    assert before.score == wakes[0].score
    # The stretch a mark on that detection would save is still held, whole.
    audio = recent.stretch_audio(before.stretch)
    assert audio is not None
    assert 0.8 < len(audio) / SAMPLE_RATE < len(load_clip("autobot")) * 0.08 + 1.0


def test_an_openwakeword_wake_follows_its_stretchs_score_event(
    openwakeword_pipeline: Pipeline,
) -> None:
    recent = RecentAudio()
    frames = [*load_clip("hey_autobot"), *silence(14), *load_clip("unrelated_speech")]
    published = drive(openwakeword_pipeline, recent, [*frames, *silence(14)])
    kinds = [type(event) for event in published]
    assert kinds[:2] == [ScoreEvent, WakeEvent]
    score, wake = published[0], published[1]
    assert isinstance(score, ScoreEvent) and isinstance(wake, WakeEvent)
    assert (score.stretch, score.kind, score.score) == (1, "openwakeword", wake.score)
    # The speech after it is further stretches, scored below the threshold.
    later = published[2:]
    assert later and all(isinstance(event, ScoreEvent) for event in later)
    assert [event.stretch for event in later if isinstance(event, ScoreEvent)] == list(
        range(2, 2 + len(later))
    )


# --- transcripts (face plan step 1) ------------------------------------------


class ScriptedTranscriber:
    """A `Transcriber` that hears the same text every time; loads no model."""

    def __init__(self, text: str, score: float = 0.9):
        self.text = text
        self.score = score

    def transcribe(self, samples: npt.NDArray[np.float32], hint: str) -> Transcript:
        return Transcript(text=self.text, score=self.score)


def text_match_with(text: str, threshold: float = 0.5) -> TextMatchDetector:
    return TextMatchDetector(
        "autobot",
        "ack",
        ScriptedTranscriber(text),
        threshold=threshold,
        clock=lambda: FIXED_TIME,
    )


def test_a_transcript_is_published_before_its_stretchs_score_and_wake(
    tmp_path: Path,
) -> None:
    scores = one_stretch(speech=4) * 2
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)),
        [text_match_with("hey autobot")],
        [("autobot", "text_match")],
    )
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    path = tmp_path / "listener.sock"
    log = io.StringIO()
    with EventPublisher(path, log) as publisher:
        reader = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        reader.settimeout(2.0)
        reader.connect(str(path))
        try:
            for frame in numbered(len(scores)):
                step(pipeline, recent, frame, publisher.publish)
            with reader.makefile() as stream:
                lines = [json.loads(stream.readline()) for _ in range(6)]
        finally:
            reader.close()
    # Per stretch: the transcript, then the score, then the wake, one identifier.
    for stretch, (transcript, score, wake) in enumerate(
        (lines[:3], lines[3:]), start=1
    ):
        assert transcript == {
            "event": "transcript",
            "phrase": "autobot",
            "kind": "text_match",
            "text": "hey autobot",
            "stretch": stretch,
            "source": "room",
            "at": "2026-11-25T21:30:00.500+00:00",
        }
        assert (score["event"], score["stretch"], score["score"]) == (
            "score",
            stretch,
            0.9,
        )
        assert (wake["event"], wake["phrase"], wake["kind"]) == (
            "wake",
            "autobot",
            "text_match",
        )
    # The log holds the wakes and nothing else: no transcript, no score.
    logged = [json.loads(line) for line in log.getvalue().splitlines()]
    assert [line["event"] for line in logged] == ["wake", "wake"]


def test_a_transcript_with_no_text_is_not_published() -> None:
    scores = one_stretch(speech=4)
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)),
        [text_match_with("  ")],
        [("autobot", "text_match")],
    )
    published = drive(
        pipeline, RecentAudio(clock=lambda: FIXED_TIME), numbered(len(scores))
    )
    assert published == [ScoreEvent("autobot", "text_match", 0.9, 1, FIXED_TIME)]


def test_a_transcript_after_an_early_score_keeps_the_stretchs_identifier() -> None:
    # Speech long enough to fill the two-second buffer twice: the first
    # transcription fires, scores the stretch early, and the refractory period
    # passes before the stretch ends, so its end is transcribed again.
    scores = [0.0] * 5 + [1.0] * 60 + [0.0] * 8
    detector = text_match_with("hey autobot")
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)), [detector], [("autobot", "text_match")]
    )
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    published = drive(pipeline, recent, numbered(len(scores)))
    transcripts = [event for event in published if isinstance(event, TranscriptEvent)]
    assert len(transcripts) >= 2
    assert {event.stretch for event in transcripts} == {1}
    assert isinstance(published[0], TranscriptEvent)
    assert recent.identifiers() == [1]
    assert recent.open_identifier() == 2


def filled(stretches: int, stretch_frames: int = 20) -> RecentAudio:
    """A recorder that has heard `stretches` stretches and a full ten seconds."""
    scores = ([0.0] * 12 + [1.0] * (stretch_frames - 9) + [0.0] * 6) * stretches
    scores += [0.0] * 125
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector(0.25)])
    recent = RecentAudio()
    drive(pipeline, recent, numbered(len(scores)))
    return recent


def test_the_snapshot_of_a_stretch_is_a_wav_of_that_stretch(tmp_path: Path) -> None:
    recent = filled(stretches=2)
    path = tmp_path / "snapshot.wav"
    said = write_snapshot(recent, "2\n", path, SAMPLE_RATE)
    # Three frames of pre-roll, eleven of speech, six of hangover: 1.6 s.
    assert seconds_of(path) == pytest.approx(20 * 0.08)
    assert said == "stretch 2 (1.60 s)"
    with wave.open(str(path), "rb") as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    held = recent.stretch_audio(2)
    assert held is not None
    assert np.array_equal(samples, held)
    assert not list(tmp_path.glob("*.tmp"))
    assert path.stat().st_mode & 0o777 == 0o600


def test_the_snapshot_of_the_buffer_is_the_last_ten_seconds(tmp_path: Path) -> None:
    recent = filled(stretches=1)
    path = tmp_path / "snapshot.wav"
    assert write_snapshot(recent, "buffer", path, SAMPLE_RATE) == (
        "the rolling buffer (10.00 s)"
    )
    assert seconds_of(path) == pytest.approx(10.0)
    assert len(recent.buffer) == 125


def test_a_sixth_stretch_drops_the_first(tmp_path: Path) -> None:
    recent = filled(stretches=6)
    assert recent.identifiers() == [2, 3, 4, 5, 6]
    path = tmp_path / "snapshot.wav"
    with pytest.raises(SnapshotError) as error:
        write_snapshot(recent, "1", path, SAMPLE_RATE)
    assert str(error.value) == (
        "stretch 1 is no longer held: the listener holds stretches 2 to 6"
    )
    assert not path.exists()
    write_snapshot(recent, "6", path, SAMPLE_RATE)
    assert seconds_of(path) == pytest.approx(1.6)
    with pytest.raises(SnapshotError, match="stretch 7 is not held"):
        write_snapshot(recent, "7", path, SAMPLE_RATE)
    with pytest.raises(SnapshotError, match="bad snapshot request"):
        write_snapshot(recent, "everything", path, SAMPLE_RATE)


def test_nothing_heard_yet_is_said_in_one_line(tmp_path: Path) -> None:
    with pytest.raises(SnapshotError) as error:
        write_snapshot(RecentAudio(), "buffer", tmp_path / "snapshot.wav", SAMPLE_RATE)
    assert str(error.value) == "the listener has heard no audio yet"
    with pytest.raises(SnapshotError) as error:
        write_snapshot(RecentAudio(), "1", tmp_path / "snapshot.wav", SAMPLE_RATE)
    assert str(error.value) == "stretch 1 is not held: the listener holds no stretches"


def test_a_long_stretch_keeps_only_its_last_seconds() -> None:
    scores = [1.0] * 40
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector(0.25)])
    recent = RecentAudio(max_stretch_frames=10)
    drive(pipeline, recent, numbered(len(scores) + 6))
    audio = recent.stretch_audio(1)
    assert audio is not None
    assert [int(value) for value in audio[::FRAME_SAMPLES]] == list(range(36, 46))


def test_a_request_is_answered_with_the_wav_or_with_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recent = filled(stretches=6)
    request, wav, error = service.snapshot_paths(tmp_path)
    request.write_text("1\n")
    answer_snapshot_request(recent, SAMPLE_RATE, tmp_path)
    assert error.read_text() == (
        "stretch 1 is no longer held: the listener holds stretches 2 to 6\n"
    )
    assert not wav.exists()
    assert not request.exists()
    assert "snapshot refused: stretch 1 is no longer held" in capsys.readouterr().out

    request.write_text("buffer\n")
    answer_snapshot_request(recent, SAMPLE_RATE, tmp_path)
    assert seconds_of(wav) == pytest.approx(10.0)
    # A good answer clears the reason an earlier one left.
    assert not error.exists()
    assert not request.exists()
    assert "listener: snapshot written: the rolling buffer" in capsys.readouterr().out

    service.clear_snapshot_files(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_nothing_is_written_without_a_request(tmp_path: Path) -> None:
    recent = filled(stretches=3)
    assert recent.identifiers() == [1, 2, 3]
    # A signal with no request file leaves a reason, and never any audio.
    answer_snapshot_request(recent, SAMPLE_RATE, tmp_path)
    assert [path.name for path in tmp_path.iterdir()] == ["snapshot.error"]
    assert (tmp_path / "snapshot.error").read_text() == (
        "no snapshot request was found\n"
    )


def snapshot_args(*arguments: str) -> argparse.Namespace:
    return control.build_parser().parse_args(["snapshot", *arguments])


def test_the_snapshot_command_takes_a_stretch_or_the_buffer() -> None:
    assert snapshot_args("--stretch", "7").stretch == 7
    assert snapshot_args("--buffer").buffer is True
    for bad in (
        ["--stretch", "0"],
        ["--stretch", "x"],
        [],
        ["--stretch", "1", "--buffer"],
    ):
        with pytest.raises(SystemExit):
            snapshot_args(*bad)


def test_snapshot_fails_in_one_line_when_the_listener_is_not_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: None)
    assert control.main(["snapshot", "--buffer"]) == 1
    captured = capsys.readouterr()
    assert captured.err == "the listener is not running\n"
    assert captured.out == ""
    assert list(tmp_path.iterdir()) == []


def fake_listener(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recent: RecentAudio
) -> list[int]:
    """Make `control` see a running listener that answers SIGUSR1 at once."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "listener.sock").touch()
    signals: list[int] = []

    def kill(pid: int, signum: int) -> None:
        assert pid == 4242
        signals.append(signum)
        answer_snapshot_request(recent, SAMPLE_RATE, run_dir)

    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: 4242)
    monkeypatch.setattr(control, "is_listener", lambda pid: True)
    monkeypatch.setattr(os, "kill", kill)
    return signals


def test_snapshot_signals_the_listener_and_prints_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    signals = fake_listener(tmp_path, monkeypatch, filled(stretches=2))
    # A snapshot left by an earlier request must not be taken for this one's.
    (tmp_path / "run" / "snapshot.wav").write_bytes(b"old")
    assert control.main(["snapshot", "--stretch", "2"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "run/snapshot.wav"
    assert captured.err == ""
    assert signals == [signal.SIGUSR1]
    assert seconds_of(tmp_path / "run" / "snapshot.wav") == pytest.approx(1.6)
    assert not (tmp_path / "run" / "snapshot.request").exists()

    assert control.main(["snapshot", "--buffer"]) == 0
    assert seconds_of(tmp_path / "run" / "snapshot.wav") == pytest.approx(10.0)


def test_snapshot_fails_in_one_line_when_the_stretch_is_no_longer_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_listener(tmp_path, monkeypatch, filled(stretches=6))
    assert control.main(["snapshot", "--stretch", "1"]) == 1
    captured = capsys.readouterr()
    assert captured.err == (
        "stretch 1 is no longer held: the listener holds stretches 2 to 6\n"
    )
    assert "run/snapshot.wav" not in captured.out
    assert sorted(path.name for path in (tmp_path / "run").iterdir()) == [
        "listener.sock"
    ]


def test_snapshot_gives_up_when_the_listener_does_not_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_listener(tmp_path, monkeypatch, RecentAudio())
    monkeypatch.setattr(os, "kill", lambda pid, signum: None)
    monkeypatch.setattr(control, "SNAPSHOT_TIMEOUT_SECONDS", 0.2)
    assert control.main(["snapshot", "--buffer"]) == 1
    assert capsys.readouterr().err == (
        "the listener did not write run/snapshot.wav within 0.2 s\n"
    )
    assert not (tmp_path / "run" / "snapshot.request").exists()


# --- the hold (face plan step 2) ---------------------------------------------


class FakeClock:
    """A monotonic clock that moves only when told to."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_a_hold_lasts_its_seconds_and_the_acknowledgements_tail() -> None:
    assert ACK_TAIL_SECONDS == 0.25
    clock = FakeClock()
    hold = Speaking(clock)
    assert not hold.closed
    assert not hold.reopened()
    hold.extend(2.0)
    assert hold.closed
    clock.now += 2.24
    assert hold.closed
    assert not hold.reopened()
    clock.now += 0.02
    assert not hold.closed
    # The end is seen once: that is when the listener resets.
    assert hold.reopened()
    assert not hold.reopened()


def test_a_new_hold_extends_and_never_shortens() -> None:
    clock = FakeClock()
    hold = Speaking(clock)
    hold.extend(5.0)
    clock.now += 1.0
    hold.extend(1.0)
    clock.now += 3.0
    assert hold.closed
    hold.extend(4.0)
    clock.now += 4.2
    assert hold.closed
    clock.now += 0.1
    assert not hold.closed
    assert hold.reopened()


def test_a_hold_request_is_taken_and_its_file_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = FakeClock()
    hold = Speaking(clock)
    request = service.write_request(tmp_path, "hold 2.4")
    assert request.parent == service.requests_path(tmp_path)
    answer_requests(hold, None, tmp_path)
    assert hold.closed
    assert not request.exists()
    assert "listener: hold: 2.4 s" in capsys.readouterr().out
    clock.now += 2.4 + ACK_TAIL_SECONDS
    assert not hold.closed


@pytest.mark.parametrize("text", ["", "soon", "0", "-1", "60.5", "nan", "inf"])
def test_a_bad_hold_request_leaves_no_hold_and_removes_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    hold = Speaking(FakeClock())
    request = service.write_request(tmp_path, f"hold {text}")
    answer_requests(hold, None, tmp_path)
    assert not hold.closed
    assert not hold.reopened()
    assert not request.exists()
    out = capsys.readouterr().out
    assert "listener: hold refused: bad hold request" in out
    assert len(out.splitlines()) == 1


def test_a_request_signal_with_no_request_leaves_no_hold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hold = Speaking(FakeClock())
    answer_requests(hold, None, tmp_path)
    assert not hold.closed
    assert "request refused: no request was found" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_an_unknown_request_is_refused_in_one_line_and_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hold = Speaking(FakeClock())
    request = service.write_request(tmp_path, "open the pod bay doors")
    answer_requests(hold, None, tmp_path)
    assert not hold.closed
    assert not request.exists()
    out = capsys.readouterr().out
    assert "request refused: 'open the pod bay doors' is not a request" in out
    assert len(out.splitlines()) == 1


def test_waiting_requests_are_taken_oldest_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hold = Speaking(FakeClock())
    first = service.write_request(tmp_path, "hold 1")
    second = service.write_request(tmp_path, "hold 3")
    # A request still under its temporary name is not one yet.
    unfinished = service.requests_path(tmp_path) / "99999999999999999999-1.tmp"
    unfinished.write_text("hold 9\n")
    assert service.waiting_requests(tmp_path) == [first, second]
    answer_requests(hold, None, tmp_path)
    out = capsys.readouterr().out
    assert out.index("hold: 1 s") < out.index("hold: 3 s")
    assert "hold: 9 s" not in out
    assert service.waiting_requests(tmp_path) == []
    assert unfinished.exists()


def test_the_request_files_are_cleared(tmp_path: Path) -> None:
    request = service.write_request(tmp_path, "hold 1")
    request.with_name("1-1.tmp").write_text("hold 1\n")
    with service.request_files_cleared(tmp_path):
        assert list(service.requests_path(tmp_path).iterdir()) == []
        service.write_request(tmp_path, "hold 1")
    assert list(service.requests_path(tmp_path).iterdir()) == []


# --- barge-in: the speaking gate (edge control plane plan step 6) ------------


class FakeSounddevice:
    """Stands in for `sounddevice`: one output device; records each play."""

    class PortAudioError(Exception):
        pass

    def __init__(self) -> None:
        self.blocking: list[bool] = []
        self.waits = 0

    def query_devices(self) -> list[dict[str, object]]:
        return [{"name": "pipewire", "max_input_channels": 2, "max_output_channels": 2}]

    def play(
        self,
        samples: npt.NDArray[np.int16],
        *,
        samplerate: int,
        device: int,
        blocking: bool,
    ) -> None:
        self.blocking.append(blocking)

    def wait(self) -> None:
        self.waits += 1


def test_the_acknowledgement_starts_without_waiting_and_says_when_it_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeSounddevice()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    clip = ack.AckClip(np.zeros(8000, dtype=np.int16), 16000)
    acknowledgement = ack.Acknowledgement(clip, "pipewire", clock=FakeClock())
    assert acknowledgement.ends_at is None
    assert acknowledgement.play() == pytest.approx(100.5)
    assert acknowledgement.ends_at == pytest.approx(100.5)
    assert fake.blocking == [False]
    assert fake.waits == 0
    acknowledgement.wait()
    assert fake.waits == 1


def test_the_gate_stays_closed_for_the_tail_after_the_acknowledgement() -> None:
    clock = FakeClock()
    speaking = Speaking(clock)
    speaking.close_until(101.0)
    # A hold that ends sooner does not shorten it.
    speaking.extend(0.1)
    clock.now = 101.0 + ACK_TAIL_SECONDS - 0.01
    assert speaking.closed
    clock.now = 101.0 + ACK_TAIL_SECONDS
    assert not speaking.closed
    assert speaking.reopened()
    assert not speaking.reopened()


class TextsTranscriber:
    """A `Transcriber` that hears the given texts in turn."""

    def __init__(self, *texts: str):
        self._texts = list(texts)
        self.calls = 0

    def transcribe(self, samples: npt.NDArray[np.float32], hint: str) -> Transcript:
        self.calls += 1
        return Transcript(text=self._texts.pop(0), score=0.9)


class WakeAtEnd:
    """Fires an `ack` wake at the end of every stretch it hears."""

    phrase = "autobot"
    kind = "fake"

    def __init__(self) -> None:
        self.fed = 0
        self.resets = 0

    def feed(self, frame: Frame) -> WakeEvent | None:
        self.fed += 1
        return None

    def end_of_speech(self) -> WakeEvent | None:
        return WakeEvent("autobot", "ack", "fake", 1.0, FIXED_TIME)

    def reset(self) -> None:
        self.resets += 1


class FakeAck:
    """An acknowledgement that 'plays' for `seconds` on the fake clock."""

    def __init__(self, clock: FakeClock, seconds: float, fails: bool = False):
        self._clock = clock
        self._seconds = seconds
        self._fails = fails
        self.plays = 0

    def play(self) -> float:
        self.plays += 1
        if self._fails:
            raise AudioError("cannot play on the output device: gone")
        return self._clock() + self._seconds


# Five quiet frames, four of speech and eight quiet: the default gate ends
# the stretch on frame 14, and two quiet frames follow.
SPOKEN = [0.0] * 5 + [1.0] * 4 + [0.0] * 8


def listening_on_fakes(
    scores: list[float],
    transcriber: TextsTranscriber,
    clock: FakeClock,
    ack_player: FakeAck | None,
) -> tuple[service.Listening, WakeAtEnd, ReflexListener, list[Event]]:
    detector = WakeAtEnd()
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [detector])
    reflex_gate = pipeline.default_gate()
    reflexes = ReflexListener(
        reflex_gate,
        transcriber,
        ["autobot"],
        DEFAULT_REFLEXES,
        clock=lambda: FIXED_TIME,
        monotonic=clock,
    )
    published: list[Event] = []
    listening = service.Listening(
        pipeline,
        RecentAudio(clock=lambda: FIXED_TIME),
        Speaking(clock),
        published.append,
        reflexes=reflexes,
        reflex_gate=reflex_gate,
        ack=ack_player,
    )
    return listening, detector, reflexes, published


def feed(listening: service.Listening, count: int) -> None:
    for frame in silence(count):
        listening.frame(frame)


def test_a_reflex_said_over_the_acknowledgement_is_heard_and_nothing_wakes() -> None:
    clock = FakeClock()
    played = FakeAck(clock, seconds=3.0)
    transcriber = TextsTranscriber("autobot", "autobot cancel", "autobot")
    listening, detector, reflexes, published = listening_on_fakes(
        SPOKEN * 3, transcriber, clock, played
    )
    # The wake: its stretch ends on frame 14, and the acknowledgement starts.
    feed(listening, 15)
    assert played.plays == 1
    assert listening.speaking.closed
    assert [type(event) for event in published] == [ScoreEvent, WakeEvent]
    fed = detector.fed
    reflexes.work(timeout=0.0)
    # "autobot cancel" said while the acknowledgement plays.
    feed(listening, 2 + len(SPOKEN))
    reflexes.work(timeout=0.0)
    feed(listening, 1)
    during = published[2:]
    assert not any(isinstance(event, (WakeEvent, ScoreEvent)) for event in during)
    assert [event for event in during if isinstance(event, ReflexEvent)] == [
        ReflexEvent(2, "cancel", REFLEX_CANCEL, 0, FIXED_TIME)
    ]
    assert {event.kind for event in during if isinstance(event, TranscriptEvent)} == {
        KIND_REFLEX
    }
    # No detector heard a frame of it, and nothing was played again.
    assert detector.fed == fed
    assert played.plays == 1
    assert detector.resets == 0
    # The gate reopens: the pipeline is reset, and its next stretch takes the
    # identifier after the one the reflex took.
    clock.now += 3.0 + ACK_TAIL_SECONDS
    feed(listening, len(SPOKEN) - 3)
    assert detector.resets == 1
    after = [event for event in published if isinstance(event, ScoreEvent)]
    assert [event.stretch for event in after] == [1, 3]
    assert played.plays == 2


def test_a_hold_mutes_the_wakes_but_not_the_reflexes() -> None:
    clock = FakeClock()
    transcriber = TextsTranscriber("autobot stop talking")
    listening, detector, reflexes, published = listening_on_fakes(
        SPOKEN, transcriber, clock, FakeAck(clock, seconds=1.0)
    )
    listening.speaking.extend(10.0)
    feed(listening, len(SPOKEN) - 2)
    reflexes.work(timeout=0.0)
    feed(listening, 1)
    assert detector.fed == 0
    assert [type(event) for event in published] == [TranscriptEvent, ReflexEvent]
    reflex = published[-1]
    assert isinstance(reflex, ReflexEvent)
    assert reflex.action == REFLEX_QUIET


def test_an_acknowledgement_that_cannot_play_closes_the_gate_for_the_tail_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = FakeClock()
    failing = FakeAck(clock, seconds=3.0, fails=True)
    listening, _detector, _reflexes, published = listening_on_fakes(
        SPOKEN, TextsTranscriber("autobot"), clock, failing
    )
    feed(listening, 15)
    assert WakeEvent("autobot", "ack", "fake", 1.0, FIXED_TIME) in published
    assert "ack failed: cannot play on the output device: gone" in (
        capsys.readouterr().out
    )
    assert listening.speaking.closed
    clock.now += ACK_TAIL_SECONDS
    assert not listening.speaking.closed
