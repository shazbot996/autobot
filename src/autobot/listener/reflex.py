"""The reflex listener: every stretch transcribed on the NUC, checked for a reflex.

A reflex is the wake phrase and a `[[reflexes]]` phrase, said alone (edge
control plane spec EC-5, EC-7). The reflex listener hears every stretch of
speech, whatever the wake phrase's kind, transcribes it with the NUC's local
faster-whisper `tiny.en`, and checks the transcript with
`autobot.reflexes.match_reflex`.

**Its stretches.** It cuts the stream into stretches through a gate of its
own with the speech gate's default margins (3 frames before, 6 after),
driven by the same VAD score as the wake pipeline: the listener scores each
frame once (`Pipeline.probability`) and gives the frame and its score to
`hear`. A stretch is stamped with the identifier of the pipeline's stretch it
falls in (`RecentAudio.open_identifier`), so its lines carry the same
`stretch` as that stretch's `score` lines.

**One transcription per stretch.** When a detector fed through the same
margins (`text_match`) transcribed the stretch whole, once, as it ended
(`Pipeline.whole_transcript`), that transcript is the reflex listener's as
well and the stretch is not transcribed again. That work is done in `hear`,
at once. Otherwise the stretch goes to the reflex listener's own queue and is
transcribed by `work`, which runs on a thread of its own (`start`), so a
transcription never delays the wake pipeline or the capture.

**Its queue.** It holds at most `pending_frames` frames of stretches waiting
for transcription. When a new stretch would overflow it, the oldest waiting
stretches are dropped and their frames counted in `dropped`, which the
listener's log reports with the fan-out's counts. A stretch longer than
`max_stretch_frames` keeps only its last frames, as `RecentAudio` does.

**What it publishes.** Nothing directly: `hear` returns the transcript event
of a stretch it took over, to be published among the frame's transcripts, and
`drain` returns, in order, the rest. That is each transcript it made, as a
`TranscriptEvent` of kind `reflex`, and a `ReflexEvent` for each stretch that
was a reflex. A transcript with no text is not published. `latency_ms` runs
from the stretch's last voiced frame to the `drain` that publishes it. The
last voiced frame is the one before the gate's closing run of quiet frames,
and its time is the capture time the caller gave `hear` for it.

The shared `tiny.en` is called from this thread and from the main loop's
`text_match` detectors. faster-whisper's model takes calls from several
threads and runs them one after another.

**The session's stream.** Each stretch, once its transcript is known, is
also handed to `on_stretch` when one is given, as a `HeardStretch`: its
audio, its transcript and whether it was a reflex. The session's capture
(`autobot.listener.session`) decides from it what becomes a turn, so that a
stretch is transcribed on the NUC once (edge control plane spec EC-5). It
is called on the thread that made the transcript.

It is on the NUC only. It imports nothing from `autobot.server`, sends
nothing anywhere and makes no network call (CONSTRAINTS.md CN-1).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from types import TracebackType
from typing import Self

import numpy as np

from autobot.config import Config, ReflexConfig
from autobot.listener.detector import Clock, Frame, utc_now
from autobot.listener.engines.text_match import INT16_FULL_SCALE, Transcriber
from autobot.listener.events import ReflexEvent, TranscriptEvent
from autobot.listener.vad import SpeechGate
from autobot.reflexes import match_reflex

# The `kind` of the reflex listener's `transcript` lines.
KIND_REFLEX = "reflex"
# The fan-out report's name for the reflex listener's dropped frames.
CONSUMER_REFLEX = "reflex"

# How long one `work` waits for a stretch, on the reflex listener's thread.
WORK_TIMEOUT_SECONDS = 0.5
# How long `stop` waits for a transcription under way to finish.
STOP_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True)
class HeardStretch:
    """A stretch the reflex listener transcribed, as it hands it on."""

    # The identifier of the pipeline's stretch it falls in.
    stretch: int
    # Its frames, pre-roll first, one frame apart.
    frames: tuple[Frame, ...]
    # The monotonic capture time of its last frame.
    ended_at: float
    # Its local `tiny.en` transcript; empty when it heard nothing.
    text: str
    # Whether it was a reflex.
    reflex: bool
    # The monotonic time of its last voiced frame; None when not known.
    voiced_at: float | None = None


@dataclass(frozen=True)
class _Job:
    """A stretch waiting for its transcription."""

    stretch: int
    frames: tuple[Frame, ...]
    # The monotonic time of the stretch's last voiced frame.
    voiced_at: float
    # The monotonic capture time of its last frame.
    ended_at: float


@dataclass(frozen=True)
class _Heard:
    """What the reflex listener made of a stretch, waiting to be published."""

    transcript: TranscriptEvent | None
    reflex: ReflexConfig | None
    stretch: int
    voiced_at: float


class ReflexListener:
    """Transcribes each stretch and finds the reflexes. See the module docstring."""

    def __init__(
        self,
        gate: SpeechGate,
        transcriber: Transcriber,
        wake_phrases: Sequence[str],
        reflexes: Sequence[ReflexConfig],
        *,
        pending_frames: int = 250,
        max_stretch_frames: int = 375,
        clock: Clock = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        on_stretch: Callable[[HeardStretch], object] | None = None,
    ):
        if pending_frames < 1:
            raise ValueError("the reflex listener's queue holds at least one frame")
        self._gate = gate
        self._transcriber = transcriber
        self._wake_phrases = tuple(wake_phrases)
        self._reflexes = tuple(reflexes)
        # The phrase its `transcript` lines carry, and the hint whisper gets.
        self._phrase = self._wake_phrases[0] if self._wake_phrases else ""
        self._hint = ", ".join(self._wake_phrases)
        self._pending_frames = pending_frames
        self._clock = clock
        self._monotonic = monotonic
        self._on_stretch = on_stretch
        # The stretch open now: its frames and the time each was captured.
        self._frames: deque[Frame] = deque(maxlen=max_stretch_frames)
        self._times: deque[float] = deque(maxlen=max_stretch_frames)
        self._jobs: deque[_Job] = deque()
        self._queued = 0
        self._jobs_ready = threading.Condition()
        self._heard: deque[_Heard] = deque()
        self._heard_lock = threading.Lock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        # Frames of waiting stretches dropped because the queue was full.
        self.dropped = 0
        # Stretches transcribed here, and stretches taken over from a detector.
        self.transcribed = 0
        self.taken_over = 0

    @classmethod
    def for_config(
        cls,
        config: Config,
        gate: SpeechGate,
        transcriber: Transcriber,
        *,
        pending_frames: int,
        max_stretch_frames: int,
        on_stretch: Callable[[HeardStretch], object] | None = None,
    ) -> ReflexListener:
        """For the configured wake phrases and reflexes."""
        return cls(
            gate,
            transcriber,
            [phrase.phrase for phrase in config.wake_phrases],
            config.reflexes,
            pending_frames=pending_frames,
            max_stretch_frames=max_stretch_frames,
            on_stretch=on_stretch,
        )

    # --- the main loop's side ----------------------------------------------

    def hear(
        self,
        frame: Frame,
        probability: float,
        stretch: int,
        whole_transcript: str | None = None,
        captured_at: float | None = None,
    ) -> list[TranscriptEvent]:
        """Take one microphone frame with its VAD score.

        `stretch` is the identifier of the pipeline's stretch the frame falls
        in, `whole_transcript` the transcript a detector made of the
        stretch this frame ended, when it transcribed it whole (else None),
        and `captured_at` the monotonic time the frame was captured (now,
        when not given). Returns the transcript event of a stretch taken over
        from a detector, to publish among this frame's transcripts.
        """
        at = self._monotonic() if captured_at is None else captured_at
        result = self._gate.push_scored(frame, probability)
        for released in result.frames:
            self._frames.append(released)
            self._times.append(at)
        if not result.speech_ended:
            return []
        frames = tuple(self._frames)
        voiced_at = self._voiced_at()
        job = _Job(stretch, frames, voiced_at, self._times[-1] if self._times else at)
        self._frames.clear()
        self._times.clear()
        if whole_transcript is not None:
            self.taken_over += 1
            heard = self._decide(whole_transcript, stretch, voiced_at)
            if heard.reflex is not None:
                with self._heard_lock:
                    self._heard.append(_Heard(None, heard.reflex, stretch, voiced_at))
            self._hand_on(job, whole_transcript, heard)
            if heard.transcript is None:
                return []
            return [replace(heard.transcript, latency_ms=self._latency(voiced_at))]
        self._queue(job)
        return []

    def drain(self) -> list[TranscriptEvent | ReflexEvent]:
        """What is ready to publish, in order; `latency_ms` is measured now."""
        with self._heard_lock:
            ready = list(self._heard)
            self._heard.clear()
        events: list[TranscriptEvent | ReflexEvent] = []
        for heard in ready:
            latency = self._latency(heard.voiced_at)
            if heard.transcript is not None:
                events.append(replace(heard.transcript, latency_ms=latency))
            if heard.reflex is not None:
                events.append(
                    ReflexEvent(
                        heard.stretch,
                        heard.reflex.phrase,
                        heard.reflex.action,
                        latency,
                        self._clock(),
                    )
                )
        return events

    def _latency(self, voiced_at: float) -> int:
        """From the last voiced frame at `voiced_at` to now, in whole milliseconds."""
        return max(0, round((self._monotonic() - voiced_at) * 1000))

    def reset(self) -> None:
        """Audio was dropped: the open stretch ends here, unheard.

        Stretches already waiting are still transcribed.
        """
        self._gate.reset()
        self._frames.clear()
        self._times.clear()

    def _voiced_at(self) -> float:
        """The capture time of the open stretch's last voiced frame."""
        if not self._times:
            return self._monotonic()
        # The gate closes on its run of quiet frames; the frame before is voiced.
        index = max(0, len(self._times) - 1 - self._gate.hangover_frames)
        return self._times[index]

    def _queue(self, job: _Job) -> None:
        with self._jobs_ready:
            while self._jobs and self._queued + len(job.frames) > self._pending_frames:
                oldest = self._jobs.popleft()
                self._queued -= len(oldest.frames)
                self.dropped += len(oldest.frames)
            self._jobs.append(job)
            self._queued += len(job.frames)
            self._jobs_ready.notify()

    # --- the reflex listener's own thread ----------------------------------

    @property
    def waiting(self) -> int:
        """How many stretches wait for their transcription."""
        with self._jobs_ready:
            return len(self._jobs)

    def work(self, timeout: float = WORK_TIMEOUT_SECONDS) -> bool:
        """Transcribe the oldest waiting stretch; False when none came within `timeout`."""
        with self._jobs_ready:
            if not self._jobs_ready.wait_for(lambda: bool(self._jobs), timeout):
                return False
            job = self._jobs.popleft()
            self._queued -= len(job.frames)
        samples = np.concatenate(job.frames).astype(np.float32) / INT16_FULL_SCALE
        text = self._transcriber.transcribe(samples, self._hint).text
        self.transcribed += 1
        heard = self._decide(text, job.stretch, job.voiced_at)
        if heard.transcript is not None or heard.reflex is not None:
            with self._heard_lock:
                self._heard.append(heard)
        self._hand_on(job, text, heard)
        return True

    def _hand_on(self, job: _Job, text: str, heard: _Heard) -> None:
        """Give the transcribed stretch to `on_stretch`, when there is one."""
        if self._on_stretch is not None:
            self._on_stretch(
                HeardStretch(
                    job.stretch,
                    job.frames,
                    job.ended_at,
                    text,
                    heard.reflex is not None,
                    job.voiced_at,
                )
            )

    def _decide(self, text: str, stretch: int, voiced_at: float) -> _Heard:
        """The stretch's transcript event, if it has words, and its reflex."""
        transcript = (
            TranscriptEvent(self._phrase, KIND_REFLEX, text, stretch, self._clock())
            if text.strip()
            else None
        )
        reflex = match_reflex(text, self._wake_phrases, self._reflexes)
        return _Heard(transcript, reflex, stretch, voiced_at)

    def start(self) -> None:
        """Run `work` on a thread of its own until `stop`."""
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run, name="listener-reflex", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread, once the transcription under way has finished."""
        self._stopping.set()
        with self._jobs_ready:
            self._jobs_ready.notify_all()
        if self._thread is not None:
            self._thread.join(STOP_TIMEOUT_SECONDS)
            self._thread = None

    def _run(self) -> None:
        while not self._stopping.is_set():
            self.work()

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()
