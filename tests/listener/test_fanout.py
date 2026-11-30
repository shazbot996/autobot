"""`autobot.listener.fanout`: one capture, each consumer's own queue, the level."""

from __future__ import annotations

import io
import json
import threading
from pathlib import Path

import numpy as np
import pytest

from autobot.listener.detector import Frame
from autobot.listener.events import EventPublisher, LevelEvent, to_json_line
from autobot.listener.fanout import (
    Consumer,
    DropReporter,
    FanOut,
    LevelPublisher,
    drop_report,
    frame_peak,
    to_dbfs,
)
from autobot.listener.service import queue_frames

from .conftest import FIXED_TIME, FRAME_SAMPLES, make_config


class FakeSource:
    """Gives its frames one per read, then None; counts the reads."""

    def __init__(self, frames: list[Frame]):
        self._frames = list(frames)
        self.reads = 0

    def read(self, timeout: float) -> Frame | None:
        self.reads += 1
        return self._frames.pop(0) if self._frames else None


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def numbered(count: int) -> list[Frame]:
    """Frames that can be told apart: frame `n` holds the value `n`."""
    return [np.full(FRAME_SAMPLES, index, dtype=np.int16) for index in range(count)]


def values(frames: list[Frame]) -> list[int]:
    return [int(frame[0]) for frame in frames]


def test_a_consumer_that_never_drains_loses_its_own_oldest_frames_only() -> None:
    fanout = FanOut(FakeSource(numbered(20)))
    wake = fanout.add("wake", 50)
    slow = fanout.add("slow", 4)
    recent = fanout.add("recent", 50)
    seen_by_wake: list[Frame] = []
    dropped_by_slow: list[int] = []
    for _ in range(20):
        assert fanout.pump()
        # The wake consumer drains each frame as it comes; the slow one never.
        seen_by_wake.extend(wake.drain())
        dropped_by_slow.append(slow.dropped)
    assert values(seen_by_wake) == list(range(20))
    assert values(recent.drain()) == list(range(20))
    # The slow consumer holds its last four frames, and counted every other.
    assert values(slow.drain()) == [16, 17, 18, 19]
    assert dropped_by_slow == [0, 0, 0, 0, *range(1, 17)]
    assert fanout.dropped() == [("wake", 0), ("slow", 16), ("recent", 0)]
    assert fanout.frames == 20
    # The source has run dry: nothing is offered.
    assert not fanout.pump()
    assert fanout.frames == 20


def test_a_frame_cleared_by_the_owner_is_not_counted_as_dropped() -> None:
    consumer = Consumer("wake", 10)
    for frame in numbered(3):
        consumer.offer(frame)
    assert len(consumer) == 3
    assert consumer.clear() == 3
    assert len(consumer) == 0
    assert consumer.dropped == 0
    assert consumer.get(timeout=0.0) is None


def test_get_takes_the_oldest_frame_first() -> None:
    consumer = Consumer("wake", 10)
    for frame in numbered(3):
        consumer.offer(frame)
    taken = [consumer.get(timeout=0.0) for _ in range(4)]
    assert [None if frame is None else int(frame[0]) for frame in taken] == [
        0,
        1,
        2,
        None,
    ]


def test_consumers_are_named_once_and_hold_at_least_one_frame() -> None:
    fanout = FanOut(FakeSource([]))
    fanout.add("wake", 1)
    with pytest.raises(ValueError, match="'wake' is already registered"):
        fanout.add("wake", 5)
    with pytest.raises(ValueError, match="at least one frame"):
        fanout.add("level", 0)


def test_the_capture_thread_offers_every_frame_and_stops() -> None:
    source = FakeSource(numbered(30))
    fanout = FanOut(source)
    consumer = fanout.add("wake", 100)
    received: list[Frame] = []
    with fanout:
        while len(received) < 30:
            frame = consumer.get(timeout=2.0)
            assert frame is not None, "the capture thread stopped offering frames"
            received.append(frame)
    assert values(received) == list(range(30))
    assert not any(
        thread.name == "listener-capture" for thread in threading.enumerate()
    )


def test_the_capture_thread_never_waits_on_a_full_queue() -> None:
    source = FakeSource(numbered(10))
    fanout = FanOut(source)
    stuck = fanout.add("stuck", 2)
    fast = fanout.add("fast", 100)
    received: list[Frame] = []
    # Nobody drains the stuck consumer: the capture drops its oldest frames
    # and goes on offering every frame to the other one.
    with fanout:
        while len(received) < 10:
            frame = fast.get(timeout=2.0)
            assert frame is not None
            received.append(frame)
    assert values(received) == list(range(10))
    assert stuck.dropped == 8


def test_seconds_since_audio_follows_the_last_frame() -> None:
    clock = FakeClock()
    source = FakeSource(numbered(1))
    fanout = FanOut(source, clock=clock)
    clock.now = 4.0
    assert fanout.seconds_since_audio() == 4.0
    assert fanout.pump()
    clock.now = 6.5
    assert fanout.seconds_since_audio() == 2.5
    assert not fanout.pump()
    clock.now = 16.5
    assert fanout.seconds_since_audio() == 12.5


def test_the_drop_report_is_one_line_per_consumer() -> None:
    assert drop_report([("wake", 0), ("recent", 3), ("level", 12)]) == [
        "fan-out: wake dropped 0 frames",
        "fan-out: recent dropped 3 frames",
        "fan-out: level dropped 12 frames",
    ]


def test_the_drop_report_falls_due_every_ten_minutes() -> None:
    clock = FakeClock()
    reporter = DropReporter(clock=clock)
    clock.now = 599.0
    assert not reporter.due()
    clock.now = 600.0
    assert reporter.due()
    assert not reporter.due()
    clock.now = 1199.0
    assert not reporter.due()
    clock.now = 1200.5
    assert reporter.due()


# --- the level ------------------------------------------------------------------


def test_levels_are_peak_dbfs_with_silence_as_none() -> None:
    assert to_dbfs(0.0) is None
    assert to_dbfs(32768.0) == 0.0
    assert to_dbfs(3277.0) == -20.0
    frame = np.zeros(FRAME_SAMPLES, dtype=np.int16)
    frame[10] = -32768
    assert frame_peak(frame) == 32768.0
    assert frame_peak(np.zeros(0, dtype=np.int16)) == 0.0


def test_a_level_line_is_published_for_each_frame(tmp_path: Path) -> None:
    peaks = [3277, 32767, 0, 1000]
    frames = [np.full(FRAME_SAMPLES, peak, dtype=np.int16) for peak in peaks]
    fanout = FanOut(FakeSource(frames))
    levels = LevelPublisher(fanout.add("level", 10), clock=lambda: FIXED_TIME)
    log = io.StringIO()
    # Not bound: with no reader, `publish` gives back the line it would send.
    publisher = EventPublisher(tmp_path / "listener.sock", log)
    lines = []
    while fanout.pump():
        event = levels.drain()
        assert event is not None
        lines.append(json.loads(publisher.publish(event)))
        assert levels.drain() is None
    assert len(lines) == len(frames)
    assert [line["event"] for line in lines] == ["level"] * 4
    assert [line["dbfs"] for line in lines] == [-20.0, -0.0, None, -30.3]
    # The held peak: the highest frame, then a tenth less per frame.
    assert [line["peak_dbfs"] for line in lines] == [-20.0, -0.0, -0.9, -1.8]
    assert {line["at"] for line in lines} == {"2026-11-25T21:30:00.500+00:00"}
    # A level is never logged.
    assert log.getvalue() == ""


def test_frames_taken_together_give_one_line_for_the_latest() -> None:
    frames = [np.full(FRAME_SAMPLES, peak, dtype=np.int16) for peak in (32767, 3277)]
    consumer = Consumer("level", 10)
    for frame in frames:
        consumer.offer(frame)
    event = LevelPublisher(consumer, clock=lambda: FIXED_TIME).drain()
    assert event == LevelEvent(-20.0, -0.9, FIXED_TIME)
    assert json.loads(to_json_line(event)) == {
        "event": "level",
        "dbfs": -20.0,
        "peak_dbfs": -0.9,
        "source": "room",
        "at": "2026-11-25T21:30:00.500+00:00",
    }


# --- the listener's consumers ---------------------------------------------------


def test_the_listener_gives_each_consumer_twenty_seconds_of_frames() -> None:
    # 16 kHz in frames of 1280 samples: 12.5 frames a second.
    assert queue_frames(make_config()) == 250
