"""`autobot.listener.reflex`: the reflex listener, on fakes only.

No microphone, no model and no network: the VAD scores, the transcriber and
the clocks are fakes (edge control plane spec EC-18).
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import replace

import numpy as np
import numpy.typing as npt
import pytest

from autobot.config import DEFAULT_REFLEXES, REFLEX_QUIET
from autobot.listener.detector import Frame
from autobot.listener.engines.text_match import TextMatchDetector, Transcript
from autobot.listener.events import Event, ReflexEvent, ScoreEvent, TranscriptEvent
from autobot.listener.reflex import KIND_REFLEX, ReflexListener
from autobot.listener.service import Pipeline, RecentAudio, step
from autobot.listener.vad import SpeechGate

from .conftest import FIXED_TIME, FRAME_SAMPLES

FRAME_SECONDS = 0.08
# Five quiet frames, four of speech, and the quiet after: the default gate
# releases frames 2 to 14 and ends the stretch on frame 14, the sixth quiet
# frame. Its last voiced frame is frame 8.
ONE_STRETCH = [0.0] * 5 + [1.0] * 4 + [0.0] * 8


class CountingTranscriber:
    """A `Transcriber` that hears the same text every time and counts its calls."""

    def __init__(self, text: str, score: float = 0.9):
        self.text = text
        self.score = score
        self.calls = 0
        self.hints: list[str] = []

    def transcribe(self, samples: npt.NDArray[np.float32], hint: str) -> Transcript:
        self.calls += 1
        self.hints.append(hint)
        return Transcript(text=self.text, score=self.score)


class ScriptedVad:
    """Speech probabilities from a list, one per frame; quiet after it ends."""

    def __init__(self, scores: list[float]):
        self._scores = list(scores)

    def probability(self, frame: Frame) -> float:
        return self._scores.pop(0) if self._scores else 0.0

    def reset(self) -> None:
        return None


class PeakDetector:
    """Stands in for `openwakeword`: wider margins, a peak, no transcript."""

    phrase = "autobot"
    kind = "openwakeword"
    gate_margins = (12, 10)

    def __init__(self) -> None:
        self.last_peak: float | None = None

    def feed(self, frame: Frame) -> None:
        self.last_peak = 0.1

    def end_of_speech(self) -> None:
        return None

    def reset(self) -> None:
        self.last_peak = None


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def frames(count: int) -> list[Frame]:
    return [np.full(FRAME_SAMPLES, index, dtype=np.int16) for index in range(count)]


def listener(
    transcriber: CountingTranscriber,
    monotonic: FakeMonotonic | None = None,
    pending_frames: int = 250,
) -> ReflexListener:
    return ReflexListener(
        SpeechGate(None),
        transcriber,
        ["autobot"],
        DEFAULT_REFLEXES,
        pending_frames=pending_frames,
        clock=lambda: FIXED_TIME,
        monotonic=monotonic or FakeMonotonic(),
    )


def hear_all(
    reflexes: ReflexListener, scores: list[float], stretch: int = 1, start: int = 0
) -> None:
    """Feed one frame per score, frame `n` captured at `n` frames' time."""
    for index, (frame, score) in enumerate(zip(frames(len(scores)), scores)):
        reflexes.hear(
            frame, score, stretch, captured_at=(start + index) * FRAME_SECONDS
        )


def test_a_reflex_said_alone_is_published_with_its_action_and_latency() -> None:
    transcriber = CountingTranscriber("Autobot, stop talking.")
    monotonic = FakeMonotonic()
    reflexes = listener(transcriber, monotonic)
    hear_all(reflexes, ONE_STRETCH, stretch=4)
    # The stretch waits for the reflex listener's thread; nothing is ready yet.
    assert reflexes.waiting == 1
    assert reflexes.drain() == []
    assert reflexes.work(timeout=0.0)
    monotonic.now = 1.0
    events = reflexes.drain()
    assert events == [
        # From frame 8, the last voiced one (0.64 s), to the drain at 1.0 s:
        # the transcript carries it as the reflex does (MO-12).
        TranscriptEvent(
            "autobot", KIND_REFLEX, "Autobot, stop talking.", 4, FIXED_TIME, 360
        ),
        ReflexEvent(4, "stop talking", REFLEX_QUIET, 360, FIXED_TIME),
    ]
    assert transcriber.calls == 1
    assert transcriber.hints == ["autobot"]
    assert reflexes.drain() == []


def test_the_stretch_given_to_the_transcriber_is_the_default_gates() -> None:
    seen: list[int] = []

    class Measuring(CountingTranscriber):
        def transcribe(self, samples: npt.NDArray[np.float32], hint: str) -> Transcript:
            seen.append(len(samples))
            return super().transcribe(samples, hint)

    reflexes = listener(Measuring("autobot cancel"))
    hear_all(reflexes, ONE_STRETCH)
    reflexes.work(timeout=0.0)
    # Three frames of pre-roll, four of speech, six of hangover.
    assert seen == [13 * FRAME_SAMPLES]


@pytest.mark.parametrize(
    "text",
    ["hey autobot cancel", "tell autobot to cancel it", "autobot", "stop talking"],
)
def test_a_transcript_that_is_not_a_reflex_alone_is_only_a_transcript(
    text: str,
) -> None:
    reflexes = listener(CountingTranscriber(text))
    hear_all(reflexes, ONE_STRETCH)
    reflexes.work(timeout=0.0)
    events = reflexes.drain()
    assert [type(event) for event in events] == [TranscriptEvent]
    assert isinstance(events[0], TranscriptEvent)
    assert events[0].kind == KIND_REFLEX


def test_a_transcript_with_no_words_publishes_nothing() -> None:
    reflexes = listener(CountingTranscriber("  "))
    hear_all(reflexes, ONE_STRETCH)
    assert reflexes.work(timeout=0.0)
    assert reflexes.drain() == []


def test_a_stretch_the_detector_transcribed_whole_is_not_transcribed_again() -> None:
    transcriber = CountingTranscriber("autobot cancel")
    reflexes = listener(transcriber)
    for index, (frame, score) in enumerate(zip(frames(len(ONE_STRETCH)), ONE_STRETCH)):
        ended = index == len(ONE_STRETCH) - 3
        given = reflexes.hear(frame, score, 2, "Autobot, cancel." if ended else None)
        if ended:
            # Returned at once, to go out among the frame's transcripts.
            (taken,) = given
            assert replace(taken, latency_ms=None) == TranscriptEvent(
                "autobot", KIND_REFLEX, "Autobot, cancel.", 2, FIXED_TIME
            )
            # Measured from its last voiced frame, as every transcript's is.
            assert taken.latency_ms is not None and taken.latency_ms >= 0
        else:
            assert given == []
    assert reflexes.waiting == 0
    assert not reflexes.work(timeout=0.0)
    events = reflexes.drain()
    assert [(type(event), getattr(event, "action", None)) for event in events] == [
        (ReflexEvent, "cancel")
    ]
    assert transcriber.calls == 0
    assert (reflexes.taken_over, reflexes.transcribed) == (1, 0)


def drive(pipeline: Pipeline, reflexes: ReflexListener, count: int) -> list[Event]:
    """Run `count` frames through `step` with the reflex listener; drain it as the thread would."""
    published: list[Event] = []
    recent = RecentAudio(clock=lambda: FIXED_TIME)
    for frame in frames(count):
        recent.hear(frame)
        step(pipeline, recent, frame, published.append, reflexes=reflexes)
        while reflexes.work(timeout=0.0):
            pass
    published.extend(reflexes.drain())
    return published


def test_under_text_match_the_transcriber_is_called_once_for_the_stretch() -> None:
    transcriber = CountingTranscriber("autobot stop talking")
    # A threshold above the score: the detector transcribes once and never
    # confirms, so every call it makes is its one transcription.
    detector = TextMatchDetector(
        "autobot", "ack", transcriber, threshold=0.95, clock=lambda: FIXED_TIME
    )
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(ONE_STRETCH)), [detector], [("autobot", "text_match")]
    )
    reflexes = ReflexListener(
        pipeline.default_gate(),
        transcriber,
        ["autobot"],
        DEFAULT_REFLEXES,
        clock=lambda: FIXED_TIME,
    )
    published = drive(pipeline, reflexes, len(ONE_STRETCH))
    assert transcriber.calls == 1
    assert (reflexes.taken_over, reflexes.transcribed) == (1, 0)
    # The detector's transcript, the reflex listener's, the score, the reflex.
    assert [type(event) for event in published] == [
        TranscriptEvent,
        TranscriptEvent,
        ScoreEvent,
        ReflexEvent,
    ]
    first, second, _score, reflex = published
    assert isinstance(first, TranscriptEvent) and isinstance(second, TranscriptEvent)
    assert (first.kind, second.kind) == ("text_match", KIND_REFLEX)
    assert first.text == second.text == "autobot stop talking"
    assert isinstance(reflex, ReflexEvent)
    assert (reflex.stretch, reflex.action) == (1, REFLEX_QUIET)
    assert reflex.latency_ms >= 0


def test_a_stretch_the_detector_cut_into_pieces_is_transcribed_whole() -> None:
    # Speech long enough to fill text_match's two-second buffer: its
    # transcripts are pieces, so the reflex listener transcribes the stretch.
    scores = [0.0] * 5 + [1.0] * 40 + [0.0] * 8
    detector_transcriber = CountingTranscriber("and then autobot")
    detector = TextMatchDetector("autobot", "ack", detector_transcriber, threshold=0.95)
    pipeline = Pipeline(
        SpeechGate(ScriptedVad(scores)), [detector], [("autobot", "text_match")]
    )
    reflex_transcriber = CountingTranscriber("and then autobot cancel")
    reflexes = ReflexListener(
        pipeline.default_gate(),
        reflex_transcriber,
        ["autobot"],
        DEFAULT_REFLEXES,
        clock=lambda: FIXED_TIME,
    )
    published = drive(pipeline, reflexes, len(scores))
    assert detector_transcriber.calls >= 2
    assert reflex_transcriber.calls == 1
    reflex_lines = [
        event
        for event in published
        if isinstance(event, TranscriptEvent) and event.kind == KIND_REFLEX
    ]
    assert [event.text for event in reflex_lines] == ["and then autobot cancel"]
    assert not any(isinstance(event, ReflexEvent) for event in published)


def test_under_openwakeword_the_stretch_is_transcribed_and_keeps_its_identifier() -> (
    None
):
    scores = ONE_STRETCH * 2 + [0.0] * 6
    pipeline = Pipeline(SpeechGate(ScriptedVad(scores)), [PeakDetector()])
    transcriber = CountingTranscriber("autobot repeat that")
    reflexes = ReflexListener(
        pipeline.default_gate(),
        transcriber,
        ["autobot"],
        DEFAULT_REFLEXES,
        clock=lambda: FIXED_TIME,
    )
    published = drive(pipeline, reflexes, len(scores))
    assert transcriber.calls == 2
    by_stretch = [
        (type(event).__name__, getattr(event, "stretch", None)) for event in published
    ]
    # The wider gate's stretch ends after the reflex listener's: each reflex
    # comes before its stretch's score, with the score's identifier.
    assert by_stretch == [
        ("TranscriptEvent", 1),
        ("ReflexEvent", 1),
        ("ScoreEvent", 1),
        ("TranscriptEvent", 2),
        ("ReflexEvent", 2),
        ("ScoreEvent", 2),
    ]


def test_a_full_queue_drops_its_oldest_stretch_and_counts_its_frames() -> None:
    transcriber = CountingTranscriber("autobot cancel")
    # Room for one stretch of thirteen frames, not two.
    reflexes = listener(transcriber, pending_frames=20)
    hear_all(reflexes, ONE_STRETCH, stretch=1)
    hear_all(reflexes, ONE_STRETCH, stretch=2, start=len(ONE_STRETCH))
    assert reflexes.dropped == 13
    assert reflexes.waiting == 1
    reflexes.work(timeout=0.0)
    assert {event.stretch for event in reflexes.drain()} == {2}


def test_a_reset_drops_the_open_stretch_unheard() -> None:
    transcriber = CountingTranscriber("autobot cancel")
    reflexes = listener(transcriber)
    # Into the speech, then audio dropped, then only quiet.
    hear_all(reflexes, ONE_STRETCH[:8])
    reflexes.reset()
    hear_all(reflexes, [0.0] * 8, start=8)
    assert reflexes.waiting == 0
    assert transcriber.calls == 0


def test_the_thread_transcribes_what_waits_and_stops() -> None:
    transcriber = CountingTranscriber("autobot server status")
    with listener(transcriber) as reflexes:
        hear_all(reflexes, ONE_STRETCH)
        deadline = time.monotonic() + 5.0
        events: list[TranscriptEvent | ReflexEvent] = []
        while len(events) < 2 and time.monotonic() < deadline:
            events.extend(reflexes.drain())
            time.sleep(0.01)
    assert [type(event) for event in events] == [TranscriptEvent, ReflexEvent]
    assert transcriber.calls == 1


def test_the_reflex_listener_imports_nothing_from_the_server() -> None:
    script = (
        "import sys, autobot.listener.reflex\n"
        "unwanted = ('autobot.server', 'urllib.request', 'http.client')\n"
        "print(sorted(name for name in sys.modules if name.startswith(unwanted)))\n"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=True,
    )
    assert loaded.stdout.strip() == "[]"
