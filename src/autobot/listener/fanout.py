"""One capture, fanned out: every frame of the microphone to every consumer.

The listener opens the microphone once (edge control plane spec EC-2). A
`FanOut` takes each frame from it and offers the frame to every registered
`Consumer`. Each consumer has a queue of its own, a `deque` with a fixed
length: when it is full, the oldest frame is dropped and counted against that
consumer, and the new frame is queued. The capture never waits on a consumer,
so one that is slow (a transcription) loses its own oldest audio and takes
nothing from the others.

`FanOut.start` runs the capture on a thread of its own: it reads the source
and offers each frame, and does nothing else. A consumer is drained wherever
its owner runs: the wake pipeline, `RecentAudio` and the level publisher on
the listener's main loop. `FanOut.pump` does one read and offer by hand, for
the tests.

`LevelPublisher` is the consumer behind the `level` event
(`autobot.listener.events`): the peak of each frame in dBFS and its held
peak, which a meter reads in place of opening the microphone itself.

Nothing here opens a device or a connection: the source is anything with
`read(timeout)`, as `autobot.listener.audio.Microphone` has.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from types import TracebackType
from typing import Protocol, Self

import numpy as np

from autobot.audio_check import INT16_FULL_SCALE
from autobot.listener.detector import Clock, Frame, utc_now
from autobot.listener.events import LevelEvent

# How long one read of the source waits for a frame, on the capture thread.
PUMP_TIMEOUT_SECONDS = 0.5
# How much the held peak keeps of itself per frame: the Audio screen's decay.
PEAK_HOLD_DECAY = 0.9
# How often the counts of dropped frames go to the log, besides at stop.
DROP_REPORT_SECONDS = 600.0


class FrameSource(Protocol):
    """Where the frames come from: the microphone, or a fake in a test."""

    def read(self, timeout: float) -> Frame | None: ...


class Consumer:
    """One consumer's own queue of frames, oldest dropped when full.

    `offer` is called by the capture, `get`, `drain` and `clear` by the
    consumer's owner, from any thread. `dropped` counts the frames the queue
    let go because it was full; frames the owner throws away with `clear`
    are not counted.
    """

    def __init__(self, name: str, capacity: int):
        if capacity < 1:
            raise ValueError(f"a consumer queue holds at least one frame: {name}")
        self.name = name
        self.capacity = capacity
        self.dropped = 0
        self._frames: deque[Frame] = deque(maxlen=capacity)
        self._ready = threading.Condition()

    def __len__(self) -> int:
        with self._ready:
            return len(self._frames)

    def offer(self, frame: Frame) -> None:
        """Queue a frame; never waits. A full queue drops its oldest frame."""
        with self._ready:
            if len(self._frames) == self.capacity:
                self.dropped += 1
            self._frames.append(frame)
            self._ready.notify()

    def get(self, timeout: float) -> Frame | None:
        """The oldest queued frame, or None when none comes within `timeout`."""
        with self._ready:
            if not self._ready.wait_for(lambda: bool(self._frames), timeout):
                return None
            return self._frames.popleft()

    def drain(self) -> list[Frame]:
        """Every queued frame, oldest first; the queue is left empty."""
        with self._ready:
            frames = list(self._frames)
            self._frames.clear()
            return frames

    def clear(self) -> int:
        """Throw away every queued frame; return how many there were."""
        with self._ready:
            count = len(self._frames)
            self._frames.clear()
            return count


class FanOut:
    """Reads the source and offers each frame to every consumer.

    A context manager: `with fanout:` starts the capture thread and stops it
    on the way out. `seconds_since_audio` says how long the source has given
    no frame, so that the owner can tell when the device has gone.
    """

    def __init__(
        self, source: FrameSource, clock: Callable[[], float] = time.monotonic
    ):
        self._source = source
        self._clock = clock
        self._consumers: list[Consumer] = []
        self._last_audio = clock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        # Frames taken from the source.
        self.frames = 0

    @property
    def consumers(self) -> tuple[Consumer, ...]:
        return tuple(self._consumers)

    def add(self, name: str, capacity: int) -> Consumer:
        """Register a consumer with a queue of `capacity` frames."""
        if any(consumer.name == name for consumer in self._consumers):
            raise ValueError(f"a consumer named {name!r} is already registered")
        if self._thread is not None:
            raise RuntimeError("consumers are registered before the capture starts")
        consumer = Consumer(name, capacity)
        self._consumers.append(consumer)
        return consumer

    def pump(self, timeout: float = PUMP_TIMEOUT_SECONDS) -> bool:
        """Read one frame and offer it to every consumer; False when none came."""
        frame = self._source.read(timeout)
        if frame is None:
            return False
        self._last_audio = self._clock()
        self.frames += 1
        for consumer in self._consumers:
            consumer.offer(frame)
        return True

    def seconds_since_audio(self) -> float:
        """How long since the source last gave a frame (or the fan-out began)."""
        return self._clock() - self._last_audio

    def dropped(self) -> list[tuple[str, int]]:
        """Each consumer's name and its count of dropped frames, in order."""
        return [(consumer.name, consumer.dropped) for consumer in self._consumers]

    def start(self) -> None:
        """Run the capture on a thread of its own until `stop`."""
        if self._thread is not None:
            return
        self._stopping.clear()
        self._last_audio = self._clock()
        self._thread = threading.Thread(
            target=self._capture, name="listener-capture", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the capture thread and wait for it."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _capture(self) -> None:
        while not self._stopping.is_set():
            self.pump()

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


def drop_report(dropped: Sequence[tuple[str, int]]) -> list[str]:
    """One log line per consumer, with its count of dropped frames."""
    return [f"fan-out: {name} dropped {count} frames" for name, count in dropped]


class DropReporter:
    """Says when the counts of dropped frames are due in the log again."""

    def __init__(
        self,
        every: float = DROP_REPORT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._every = every
        self._clock = clock
        self._next = clock() + every

    def due(self) -> bool:
        """True once per period, at the first call after it has passed."""
        now = self._clock()
        if now < self._next:
            return False
        self._next = now + self._every
        return True


def frame_peak(frame: Frame) -> float:
    """The frame's peak, in int16 sample units."""
    if len(frame) == 0:
        return 0.0
    return float(np.max(np.abs(frame.astype(np.int32))))


def to_dbfs(level: float) -> float | None:
    """A level in sample units as dBFS, one decimal; None for silence."""
    if level <= 0:
        return None
    return round(20 * math.log10(level / INT16_FULL_SCALE), 1)


class LevelPublisher:
    """The level consumer's frames as `level` events: the frame and its held peak."""

    def __init__(self, consumer: Consumer, clock: Clock = utc_now):
        self.consumer = consumer
        self._clock = clock
        # The held peak, in sample units.
        self._hold = 0.0

    def take(self, frames: Sequence[Frame]) -> LevelEvent | None:
        """The event for these frames, the latest of them; None for no frames."""
        if not frames:
            return None
        peak = 0.0
        for frame in frames:
            peak = frame_peak(frame)
            self._hold = max(peak, self._hold * PEAK_HOLD_DECAY)
        return LevelEvent(to_dbfs(peak), to_dbfs(self._hold), self._clock())

    def drain(self) -> LevelEvent | None:
        """The event for what the consumer queued since the last drain."""
        return self.take(self.consumer.drain())
