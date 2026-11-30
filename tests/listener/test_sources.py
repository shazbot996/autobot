"""The listener hears every source: the room and each device, apart (DK-16).

The sources are built as the listener builds them, over the real models,
and fed the committed fixtures: no microphone, no speaker and no network.
The sources socket is a Unix socket in a temporary directory.
"""

from __future__ import annotations

import json
import socket
import stat
import time
from pathlib import Path

import numpy as np
import pytest

from autobot.listener import service
from autobot.listener.detector import Frame, WakeEvent
from autobot.listener.events import (
    AlreadyRunningError,
    Event,
    ReflexEvent,
    TranscriptEvent,
    to_json_line,
)
from autobot.listener.service import Devices, Shared, Source, build_source, share_models
from autobot.listener.sources import (
    SOURCE_ROOM,
    RemoteSource,
    SourcesServer,
    read_header,
)
from autobot.listener.vad import SileroVad

from .conftest import FRAME_SAMPLES, SAMPLE_RATE, load_clip, make_config, silence

MAC = "aabbccddeeff"
OTHER = "112233445566"
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Heard:
    """Two sources, the room and a device, over one set of models."""

    def __init__(self, shared: Shared) -> None:
        self.config = make_config("text_match")
        self.clock = Clock()
        self.published: list[Event] = []
        self.room = self.build(SOURCE_ROOM, shared)
        self.device = self.build(MAC, shared)

    def build(self, name: str, shared: Shared) -> Source:
        return build_source(
            self.config, name, shared, self.published.append, clock=self.clock
        )

    def say(self, source: Source, clip: str, frames: int | None = None) -> None:
        """Feed `source` a fixture, then quiet; its own threads' work is done here."""
        for frame in [*load_clip(clip)[:frames], *silence(12)]:
            self.clock.now += FRAME_SECONDS
            source.listening.frame(frame, self.clock.now)
        while source.reflexes.work(timeout=0.0):
            pass
        source.listening.publish_ready()

    def wakes(self) -> list[str]:
        return [
            event.source for event in self.published if isinstance(event, WakeEvent)
        ]


@pytest.fixture(scope="module")
def shared(models: None) -> Shared:
    return share_models(make_config("text_match"))


@pytest.fixture
def heard(shared: Shared) -> Heard:
    return Heard(shared)


# --- two sources, heard apart ----------------------------------------------------------


def test_the_fixture_wakes_each_source_separately_with_its_source_on_every_line(
    heard: Heard,
) -> None:
    heard.say(heard.room, "autobot")
    assert heard.wakes() == ["room"]
    assert {event.source for event in heard.published} == {"room"}
    heard.published.clear()
    heard.say(heard.device, "autobot")
    assert heard.wakes() == [MAC]
    # Every line the device's audio gave names the device: scores and transcripts too.
    assert {event.source for event in heard.published} == {MAC}
    lines = [json.loads(to_json_line(event)) for event in heard.published]
    assert all(line["source"] == MAC for line in lines)
    assert {"transcript", "score", "wake"} <= {line["event"] for line in lines}


def test_each_source_numbers_its_own_stretches_and_keeps_its_own_state(
    heard: Heard,
) -> None:
    heard.say(heard.room, "autobot")
    heard.say(heard.room, "hey_autobot")
    heard.say(heard.device, "autobot")
    stretches = {
        source: sorted(
            {
                event.stretch
                for event in heard.published
                if isinstance(event, TranscriptEvent) and event.source == source
            }
        )
        for source in ("room", MAC)
    }
    # The device's first stretch is its stretch 1, whatever the room has heard.
    assert stretches[MAC] == [1] and stretches["room"][0] == 1
    assert len(stretches["room"]) >= 2
    # Nothing but the models is shared.
    assert heard.room.pipeline is not heard.device.pipeline
    assert heard.room.speaking is not heard.device.speaking
    assert heard.room.session is not heard.device.session
    assert heard.room.reflexes is not heard.device.reflexes


def test_a_hold_on_one_source_leaves_the_others_wakes_published(heard: Heard) -> None:
    service.answer_request(
        f"hold 30 {MAC}",
        heard.room.speaking,
        heard.room.session,
        {MAC: heard.device.held},
    )
    assert heard.device.speaking.closed and not heard.room.speaking.closed
    heard.say(heard.device, "autobot")
    assert heard.wakes() == []
    heard.say(heard.room, "autobot")
    assert heard.wakes() == ["room"]
    # And the other way round: a hold with no source is the room's.
    fresh = Heard(share_models(make_config("text_match")))
    service.answer_request(
        "hold 30", fresh.room.speaking, fresh.room.session, {MAC: fresh.device.held}
    )
    assert fresh.room.speaking.closed and not fresh.device.speaking.closed
    fresh.say(fresh.device, "autobot")
    assert fresh.wakes() == [MAC]


def test_a_wake_opens_that_sources_session_only_and_a_close_closes_it_only(
    heard: Heard,
) -> None:
    heard.say(heard.device, "autobot")
    assert heard.device.session.is_open and not heard.room.session.is_open
    heard.say(heard.room, "autobot")
    assert heard.room.session.is_open
    sources = {MAC: heard.device.held}
    service.answer_request(
        f"session close {MAC}", heard.room.speaking, heard.room.session, sources
    )
    assert not heard.device.session.is_open and heard.room.session.is_open
    service.answer_request(
        "session close", heard.room.speaking, heard.room.session, sources
    )
    assert not heard.room.session.is_open


def test_a_reflex_on_a_device_is_that_devices_and_acts_on_its_session_only(
    heard: Heard,
) -> None:
    # Both are in a session.
    heard.say(heard.room, "autobot")
    heard.say(heard.device, "autobot")
    heard.published.clear()
    # The echo check's clip opens with "Autobot, cancel.", in autobot's own voice.
    heard.say(heard.device, "echo-check", frames=40)
    reflexes = [event for event in heard.published if isinstance(event, ReflexEvent)]
    assert [(event.phrase, event.source) for event in reflexes] == [("cancel", MAC)]
    assert {event.source for event in heard.published} == {MAC}
    # The room heard nothing of it: its session stands as it stood.
    assert heard.room.session.is_open


def test_a_request_for_a_source_that_is_gone_changes_nothing(
    heard: Heard, capsys: pytest.CaptureFixture[str]
) -> None:
    service.answer_request(
        f"hold 30 {OTHER}",
        heard.room.speaking,
        heard.room.session,
        {MAC: heard.device.held},
    )
    assert not heard.room.speaking.closed and not heard.device.speaking.closed
    assert f"request refused: no source {OTHER}" in capsys.readouterr().out
    service.answer_request(f"session keep ready {OTHER}", heard.room.speaking, None, {})
    assert f"request refused: no source {OTHER}" in capsys.readouterr().out
    # A room request spelled out is the room's.
    service.answer_request("hold 5 room", heard.room.speaking, heard.room.session, {})
    assert heard.room.speaking.closed


def test_a_devices_vad_shares_the_model_and_not_the_state(shared: Shared) -> None:
    other = SileroVad.with_shared_session(shared.vad)
    assert other._session is shared.vad._session
    speech = load_clip("autobot")
    for frame in speech[:10]:
        other.probability(frame)
    assert (
        not np.array_equal(other._state, shared.vad._state) or other is not shared.vad
    )
    shared.vad.reset()
    assert float(np.abs(shared.vad._state).sum()) == 0.0
    assert float(np.abs(other._state).sum()) > 0.0


# --- the sources socket -------------------------------------------------------------------


def frame_bytes(value: int) -> bytes:
    return np.full(FRAME_SAMPLES, value, dtype="<i2").tobytes()


def connect(path: Path, name: str = MAC) -> socket.socket:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(path))
    client.sendall(json.dumps({"source": name}).encode() + b"\n")
    return client


def opened(server: SourcesServer, count: int = 1) -> list[RemoteSource]:
    found: list[RemoteSource] = []
    deadline = time.monotonic() + 5.0
    while len(found) < count and time.monotonic() < deadline:
        found += server.poll()
        time.sleep(0.005)
    assert len(found) == count
    return found


def frames_of(source: RemoteSource, count: int) -> list[Frame]:
    got: list[Frame] = []
    while len(got) < count:
        frame = source.read(5.0)
        assert frame is not None
        got.append(frame)
    return got


def test_the_socket_is_made_at_0600_and_removed_on_stop(tmp_path: Path) -> None:
    path = tmp_path / "run" / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 8) as server:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_ISSOCK(path.stat().st_mode)
        assert server.poll() == []
        # A second listener is refused while this one answers.
        with pytest.raises(AlreadyRunningError, match="already running"):
            SourcesServer(path, FRAME_SAMPLES, 8).open()
    assert not path.exists()
    # A stale file is replaced.
    path.touch()
    with SourcesServer(path, FRAME_SAMPLES, 8):
        assert stat.S_ISSOCK(path.stat().st_mode)


def test_a_connection_is_a_source_of_frames_after_its_header_line(
    tmp_path: Path,
) -> None:
    path = tmp_path / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 8) as server:
        client = connect(path)
        (source,) = opened(server)
        assert source.name == MAC and not source.closed
        # Frames arrive whole however the bytes are cut.
        data = frame_bytes(7) + frame_bytes(8) + frame_bytes(9)
        client.sendall(data[:1000])
        client.sendall(data[1000:5000])
        client.sendall(data[5000:])
        first, second, third = frames_of(source, 3)
        assert first.dtype == np.int16 and len(first) == FRAME_SAMPLES
        assert (int(first[0]), int(second[0]), int(third[-1])) == (7, 8, 9)
        assert source.read(0.05) is None
        # The connection ends: the source is closed, and finished once drained.
        client.sendall(frame_bytes(10))
        client.close()
        assert int(frames_of(source, 1)[0][0]) == 10
        deadline = time.monotonic() + 5.0
        while not source.finished and time.monotonic() < deadline:
            time.sleep(0.005)
        assert source.finished


def test_frames_sent_with_the_header_are_not_lost(tmp_path: Path) -> None:
    path = tmp_path / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 8) as server:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(path))
        client.sendall(
            json.dumps({"source": MAC}).encode() + b"\n" + frame_bytes(3)[:100]
        )
        (source,) = opened(server)
        client.sendall(frame_bytes(3)[100:] + frame_bytes(4))
        first, second = frames_of(source, 2)
        assert (int(first[0]), int(first[-1]), int(second[0])) == (3, 3, 4)
        client.close()


def test_a_second_connection_naming_a_live_source_replaces_it(tmp_path: Path) -> None:
    path = tmp_path / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 8) as server:
        first_client = connect(path)
        (first,) = opened(server)
        second_client = connect(path)
        (second,) = opened(server)
        assert second is not first and second.name == first.name == MAC
        assert first.closed and not second.closed
        second_client.sendall(frame_bytes(5))
        assert int(frames_of(second, 1)[0][0]) == 5
        # Another device is another source, beside it.
        other_client = connect(path, OTHER)
        (other,) = opened(server)
        assert other.name == OTHER and not second.closed
        for client in (first_client, second_client, other_client):
            client.close()


@pytest.mark.parametrize(
    "header",
    [
        b"not json\n",
        b'{"source": "room"}\n',
        b'{"source": "AA:BB:CC:DD:EE:FF"}\n',
        b'{"name": "aabbccddeeff"}\n',
        b"[]\n",
        b"x" * 400,
    ],
)
def test_a_connection_without_a_good_header_is_refused(
    tmp_path: Path, header: bytes
) -> None:
    path = tmp_path / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 8) as server:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(path))
        client.sendall(header)
        deadline = time.monotonic() + 5.0
        while not server.refused and time.monotonic() < deadline:
            assert server.poll() == []
            time.sleep(0.005)
        assert server.refused == 1
        # The listener closed it.
        client.settimeout(5.0)
        assert client.recv(1) == b""
        client.close()


def test_the_header_reader_gives_what_followed_the_line() -> None:
    ours, theirs = socket.socketpair()
    theirs.sendall(b'{"source": "aabbccddeeff"}\nabc')
    assert read_header(ours) == (MAC, b"abc")
    ours.close()
    theirs.close()


# --- the devices, as the loop hears them ----------------------------------------------------


def test_a_device_that_connects_is_heard_and_dropped_when_it_closes(
    tmp_path: Path, shared: Shared, capsys: pytest.CaptureFixture[str]
) -> None:
    config = make_config("text_match")
    published: list[Event] = []
    path = tmp_path / "listener.sources.sock"
    with SourcesServer(path, FRAME_SAMPLES, 200) as server:
        devices = Devices(
            server,
            lambda name: build_source(config, name, shared, published.append),
            FRAME_SECONDS,
        )
        client = connect(path)
        deadline = time.monotonic() + 5.0
        while not devices.names and time.monotonic() < deadline:
            devices.hear()
            time.sleep(0.005)
        assert devices.names == (MAC,)
        assert set(devices.held) == {MAC}
        for frame in [*load_clip("autobot"), *silence(12)]:
            client.sendall(frame.astype("<i2").tobytes())
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline and not any(
            isinstance(event, WakeEvent) for event in published
        ):
            devices.hear()
            time.sleep(0.01)
        wakes = [event for event in published if isinstance(event, WakeEvent)]
        assert [wake.source for wake in wakes] == [MAC]
        # The page goes away: the source is dropped, and nothing is left of it.
        client.close()
        deadline = time.monotonic() + 5.0
        while devices.names and time.monotonic() < deadline:
            devices.hear()
            time.sleep(0.005)
        assert not devices.names and devices.source(MAC) is None
    out = capsys.readouterr().out
    assert f"source {MAC}: open" in out and f"source {MAC}: closed" in out
    # The log carries no transcript of what the device said (DK-36).
    assert "autobot" not in out.lower().replace("listener:", "")
