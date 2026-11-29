"""The daemon's socket: every session's events, to whoever reads it (DK-6)."""

from __future__ import annotations

import json
import socket
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from daemon_fakes import MAC, Bench, make_config

from autobot.agents.tree import build_tree
from autobot.daemon.events import (
    AlreadyRunningError,
    DaemonPublisher,
    to_line,
    tree_event,
)

FIXED = datetime(2026, 11, 29, 12, 0, 0, 500000, tzinfo=UTC)


def reader(path: Path) -> socket.socket:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(path))
    client.settimeout(2.0)
    return client


def lines(client: socket.socket, count: int) -> list[dict[str, Any]]:
    data = b""
    while data.count(b"\n") < count:
        data += client.recv(65536)
    return [json.loads(line) for line in data.decode().splitlines()[:count]]


def test_a_line_carries_its_event_its_session_and_when() -> None:
    line = to_line({"event": "state", "state": "listening"}, MAC, FIXED)
    assert json.loads(line) == {
        "event": "state",
        "session": MAC,
        "state": "listening",
        "at": "2026-11-29T12:00:00.500+00:00",
    }
    assert "\n" not in line
    # The event and the session come first, and nothing an event says can replace them.
    forged = json.loads(
        to_line({"event": "x", "session": "room", "at": "then"}, MAC, FIXED)
    )
    assert (forged["session"], forged["at"]) == (MAC, "2026-11-29T12:00:00.500+00:00")
    assert list(json.loads(line))[:2] == ["event", "session"]


def test_the_tree_is_the_one_the_face_draws() -> None:
    config = make_config()
    tree = build_tree(config)
    event = tree_event(tree)
    assert event["event"] == "tree" and event["root"] == "autobot"
    assert [agent["name"] for agent in event["agents"]] == [
        node.name for node in tree.agents
    ]
    assert event["boss"] == "mother"
    by_name = {agent["name"]: agent["commands"] for agent in event["agents"]}
    assert by_name["time"] == ["time"]
    assert "forecast (forecast)" in by_name["weather"]
    # Every rule is an edge, and the edge no rule stands behind says so.
    assert len(event["edges"]) == len(tree.edges)
    assert [edge["to"] for edge in event["edges"] if edge["default"]] == ["mother"]
    json.dumps(event)


def test_the_socket_is_0600_gone_on_stop_and_refuses_a_second_daemon(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run" / "daemon.sock"
    with DaemonPublisher(path) as publisher:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_ISSOCK(path.stat().st_mode)
        with pytest.raises(AlreadyRunningError) as running:
            DaemonPublisher(path).open()
        assert str(running.value) == f"a daemon is already running: {path} is in use"
        assert publisher.reader_count == 0
    assert not path.exists()
    # A stale file left by a daemon that died is replaced.
    path.touch()
    with DaemonPublisher(path):
        assert stat.S_ISSOCK(path.stat().st_mode)


def test_a_new_reader_is_sent_the_tree_and_the_room_first(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    path = tmp_path / "daemon.sock"
    publisher = DaemonPublisher(path, clock=lambda: FIXED)
    # The greeting is the room's, as the sessions give it.
    publisher.greeting = lambda: [
        publisher.line(event, "room") for event in bench.room.greeting()
    ]
    with publisher:
        client = reader(path)
        publisher.poll()
        greeting = lines(client, len(bench.room.greeting()))
        assert greeting[0]["event"] == "tree" and greeting[0]["session"] == "room"
        assert greeting[0]["root"] == "autobot"
        names = [line["event"] for line in greeting]
        assert {"state", "position", "skills", "summary"} <= set(names)
        assert all(line["session"] == "room" for line in greeting)
        # After the greeting it gets what is published, and nothing of the past.
        publisher.publish({"event": "state", "state": "thinking"}, MAC)
        (line,) = lines(client, 1)
        assert line == {
            "event": "state",
            "session": MAC,
            "state": "thinking",
            "at": "2026-11-29T12:00:00.500+00:00",
        }
        client.close()


def test_every_reader_gets_every_line_and_a_gone_one_is_dropped(tmp_path: Path) -> None:
    path = tmp_path / "daemon.sock"
    with DaemonPublisher(path, clock=lambda: FIXED) as publisher:
        one, two = reader(path), reader(path)
        publisher.poll()
        assert publisher.reader_count == 2
        publisher.publish({"event": "wake", "phrase": "autobot"}, "room")
        assert lines(one, 1) == lines(two, 1)
        one.close()
        publisher.publish({"event": "state", "state": "idle"}, "room")
        publisher.publish({"event": "state", "state": "idle"}, "room")
        assert publisher.reader_count == 1
        assert lines(two, 2)[1]["state"] == "idle"
        two.close()


def test_a_reader_whose_socket_is_full_is_dropped_and_never_waited_for(
    tmp_path: Path,
) -> None:
    path = tmp_path / "daemon.sock"
    with DaemonPublisher(path, clock=lambda: FIXED) as publisher:
        slow = reader(path)
        slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        publisher.poll()
        assert publisher.reader_count == 1
        big = {"event": "detail", "lines": ["x" * 2000] * 20}
        # It never reads: its buffer fills, and it is dropped; nothing blocks.
        for _ in range(200):
            publisher.publish(big, "room")
            if publisher.reader_count == 0:
                break
        assert publisher.reader_count == 0 and publisher.dropped == 1
        # Publishing with nobody reading is nothing.
        publisher.publish(big, "room")
        slow.close()


def test_nothing_published_is_written_anywhere(tmp_path: Path) -> None:
    run = tmp_path / "run"
    with DaemonPublisher(run / "daemon.sock") as publisher:
        publisher.publish(
            {"event": "turn", "text": "the safe is nine four two"}, "room"
        )
        assert [found.name for found in run.iterdir()] == ["daemon.sock"]
    assert list(run.iterdir()) == []
