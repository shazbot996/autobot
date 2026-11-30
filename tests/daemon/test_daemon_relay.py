"""The relay: a device's frames, passed on to the listener and kept nowhere (DK-16, DK-17).

The listener's sources socket is a plain Unix socket in a temporary
directory: no listener runs, and no audio device is opened.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

import numpy as np
import pytest
from daemon_fakes import MAC, Bench

from autobot.daemon.relay import RelayError, SourceLink

FRAME_SAMPLES = 1280
FRAME_BYTES = FRAME_SAMPLES * 2


class Sources:
    """A stand-in for `run/listener.sources.sock`: accepts, and keeps what it is sent."""

    def __init__(self, tmp_path: Path) -> None:
        self.path = tmp_path / "listener.sources.sock"
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.path))
        self._server.listen(4)
        self._server.settimeout(5.0)
        self.connections: list[socket.socket] = []

    def accept(self) -> socket.socket:
        connection, _address = self._server.accept()
        connection.settimeout(5.0)
        self.connections.append(connection)
        return connection

    def close(self) -> None:
        for connection in self.connections:
            connection.close()
        self._server.close()


@pytest.fixture
def sources(tmp_path: Path) -> object:
    made = Sources(tmp_path)
    yield made
    made.close()


def read(connection: socket.socket, count: int) -> bytes:
    data = b""
    while len(data) < count:
        chunk = connection.recv(count - len(data))
        if not chunk:
            break
        data += chunk
    return data


def frame(value: int = 1000) -> bytes:
    return np.full(FRAME_SAMPLES, value, dtype="<i2").tobytes()


def test_a_frame_is_written_as_it_came_after_the_header_line(sources: Sources) -> None:
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    link.connect()
    connection = sources.accept()
    header = json.dumps({"source": MAC}).encode() + b"\n"
    assert read(connection, len(header)) == header
    assert link.send(frame(1000)) is True
    assert link.send(frame(-2000)) is True
    # One frame to a message, with nothing before, between or after.
    assert read(connection, FRAME_BYTES * 2) == frame(1000) + frame(-2000)
    assert (link.sent, link.dropped) == (2, 0)
    # The page's own level, for the echo it is sent: the last frame's peak.
    assert link.level == pytest.approx(2000 / 32768)
    link.close()


def test_a_message_that_is_not_one_frame_is_dropped_and_counted(
    sources: Sources,
) -> None:
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    link.connect()
    connection = sources.accept()
    read(connection, len(json.dumps({"source": MAC})) + 1)
    assert link.send(b"\x00" * 2000) is False
    assert link.send(b"") is False
    assert link.send(frame() + b"\x00\x00") is False
    assert (link.sent, link.dropped) == (0, 3)
    # What comes next is still one whole frame: nothing of the dropped ones was written.
    link.send(frame(7))
    assert read(connection, FRAME_BYTES) == frame(7)
    link.close()


def test_closing_the_link_ends_the_devices_source(sources: Sources) -> None:
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    link.connect()
    connection = sources.accept()
    read(connection, len(json.dumps({"source": MAC})) + 1)
    assert link.open
    link.close()
    assert not link.open and link.level == 0.0
    # The listener sees the end of the connection.
    assert connection.recv(16) == b""
    # A frame after the close goes nowhere.
    assert link.send(frame()) is False


def test_a_listener_that_is_away_is_one_line(tmp_path: Path) -> None:
    link = SourceLink(tmp_path / "nowhere.sock", MAC, FRAME_SAMPLES)
    with pytest.raises(RelayError) as away:
        link.connect()
    assert str(away.value).startswith("the listener is not hearing devices:")
    assert not link.open


def test_a_listener_that_goes_away_closes_the_link(sources: Sources) -> None:
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    link.connect()
    connection = sources.accept()
    connection.close()
    # A write to a closed peer fails within a few frames, and the link is closed.
    for _ in range(50):
        if not link.send(frame()):
            break
    assert not link.open


def test_each_frame_is_given_to_the_sessions_capture_too(sources: Sources) -> None:
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    heard: list[np.ndarray] = []
    link.on_frame = heard.append
    link.connect()
    sources.accept()
    link.send(frame(321))
    link.send(b"short")
    assert len(heard) == 1
    assert heard[0].dtype == np.int16 and len(heard[0]) == FRAME_SAMPLES
    assert int(heard[0][0]) == 321
    link.close()


def test_nothing_of_the_audio_is_written_anywhere(
    sources: Sources, tmp_path: Path
) -> None:
    before = sorted(path.name for path in tmp_path.iterdir())
    link = SourceLink(sources.path, MAC, FRAME_SAMPLES)
    link.connect()
    sources.accept()
    for value in range(20):
        link.send(frame(value))
    link.close()
    assert sorted(path.name for path in tmp_path.iterdir()) == before


# --- the page's switch (DK-14) ----------------------------------------------------------


def test_mic_on_opens_the_link_and_mic_off_closes_it(
    tmp_path: Path, sources: Sources
) -> None:
    bench = Bench(tmp_path, sources_path=sources.path)
    device, page = bench.open()
    # Before the switch: no link, and a frame the page sends goes nowhere.
    assert device.link is None and page.on_binary is None
    page.says("mic", on=True, aec=True)
    bench.frames(0.1)
    connection = sources.accept()
    header = json.dumps({"source": MAC}).encode() + b"\n"
    assert read(connection, len(header)) == header
    assert device.link is not None and device.link.open
    # A binary message of 2,560 bytes is one frame at the listener.
    page.frame(frame(1500))
    assert read(connection, FRAME_BYTES) == frame(1500)
    # A 2,000-byte message is dropped and counted.
    page.frame(b"\x00" * 2000)
    assert (device.link.sent, device.link.dropped) == (1, 1)
    # The page's own level is echoed to it.
    bench.frames(0.1)
    assert page.last("level")["peak"] == pytest.approx(1500 / 32768, abs=0.001)
    link = device.link
    page.says("mic", on=False)
    bench.frames(0.1)
    assert device.link is None and not link.open and page.on_binary is None
    assert connection.recv(16) == b""


def test_the_link_closes_when_the_page_goes_and_on_a_takeover(
    tmp_path: Path, sources: Sources
) -> None:
    bench = Bench(tmp_path, sources_path=sources.path)
    device, page = bench.open()
    page.says("mic", on=True)
    bench.frames(0.1)
    first = sources.accept()
    link = device.link
    assert link is not None
    # Another page of the device takes the session: the first page's link is closed.
    _again, second = bench.open()
    assert not link.open and device.link is None
    # The listener sees the first connection end, after its header line.
    header = json.dumps({"source": MAC}).encode() + b"\n"
    assert read(first, len(header) + 1) == header
    second.says("mic", on=True)
    bench.frames(0.1)
    sources.accept()
    link = device.link
    assert link is not None and link.open
    # The page goes away: the link closes at once, whatever the session's lease.
    second.goes()
    bench.frames(0.1)
    assert not link.open and device.link is None
    assert bench.sessions.get(MAC) is device


def test_a_listener_that_is_not_hearing_devices_is_told_to_the_page(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, sources_path=tmp_path / "nowhere.sock")
    device, page = bench.open()
    page.says("mic", on=True)
    bench.frames(0.1)
    assert device.link is None
    assert page.last("error")["message"].startswith(
        "the listener is not hearing devices"
    )


def test_the_echo_agent_records_what_the_device_streams(
    tmp_path: Path, sources: Sources
) -> None:
    """A recording agent hears the device's owner through the relayed frames (plan choice 10)."""
    bench = Bench(tmp_path, sources_path=sources.path)
    device, page = bench.open()
    page.says("mic", on=True)
    bench.frames(0.1)
    sources.accept()
    capture = device.model.mic.capture
    capture.start_recording(1.0)
    for _ in range(3):
        page.frame(frame(2500))
    capture.stop_recording()
    clip = capture.take_clip()
    assert clip is not None and len(clip.samples) == FRAME_SAMPLES * 3
    assert int(clip.samples[0]) == 2500
