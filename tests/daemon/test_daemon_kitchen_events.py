"""The kitchen's version events and its stream (KW-7): read with no socket."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from daemon_fakes import (
    MAC,
    OTHER_MAC,
    PHONE_PEER,
    KitchenBench,
)

from autobot.daemon.kitchen_api import KitchenEvents, versions
from autobot.kitchen import operations
from autobot.kitchen.models import Household
from autobot.kitchen.views import current_week_start
from kitchen.kitchen_fakes import MONDAY, ROOM

FILES = {"household", "people", "ingredients", "recipes", "pantry"}


def parse(frame: bytes) -> tuple[str, dict[str, Any]]:
    """A server-sent event's name and its data."""
    first, second, *rest = frame.decode("utf-8").split("\n")
    assert first.startswith("event: ") and second.startswith("data: ")
    assert rest == ["", ""]
    return first.removeprefix("event: "), json.loads(second.removeprefix("data: "))


def week(bench: KitchenBench) -> None:
    operations.get_or_create_week(bench.store, ROOM, bench.clock, MONDAY)


def test_a_write_through_the_operations_publishes_the_versions_and_nothing_else(
    tmp_path: Path,
) -> None:
    bench = KitchenBench(tmp_path)
    week(bench)
    reader = bench.events.subscribe()
    bench.store.flush()
    bench.lines.clear()

    operations.set_slot(bench.store, ROOM, bench.clock, MONDAY, MONDAY, "eat_out", None)

    event = reader.next(0)
    assert event is not None and reader.next(0) is None
    assert event.pop("event") == "version"
    assert set(event) == FILES | {"week", "weeks"}
    assert event["week"] == {"start_date": MONDAY.isoformat(), "version": 2}
    assert event["weeks"] == {MONDAY.isoformat(): 2}
    text = json.dumps(event)
    for word in ("journal", "device", "person", "Marta", "room", "eat_out"):
        assert word not in text, word
    # The daemon's socket gets the same, as one line, when the loop flushes.
    assert bench.lines == []
    assert bench.store.flush() == 1
    (line,) = bench.lines
    assert (line["event"], line["session"]) == ("kitchen-version", "room")
    assert line["week"] == event["week"]


def test_a_reader_too_far_behind_is_closed_and_the_others_are_not() -> None:
    events = KitchenEvents()
    slow, quick = events.subscribe(), events.subscribe()
    for number in range(300):
        events.publish({"event": "version", "n": number})
        assert quick.next(0) == {"event": "version", "n": number}
    assert slow.closed and not quick.closed
    assert events.count == 1
    quick.close()
    assert events.count == 0


def test_the_current_week_starts_on_the_households_day() -> None:
    household = Household("h", "America/Chicago", "mon", "market", "Marta")
    for day in range(7):
        assert current_week_start(household, MONDAY + timedelta(days=day)) == MONDAY
    assert current_week_start(household, MONDAY - timedelta(days=1)) == (
        MONDAY - timedelta(days=7)
    )
    sunday = Household("h", "America/Chicago", "sun", "market", "Marta")
    assert current_week_start(sunday, MONDAY) == date(2026, 12, 6)


def test_the_versions_name_the_week_that_holds_today(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    assert versions(bench.store, bench.clock)["week"] == {
        "start_date": MONDAY.isoformat(),
        "version": 0,
    }
    status, answered = bench.get("versions")
    assert status == 200 and answered == versions(bench.store, bench.clock)


def test_the_stream_sends_the_versions_at_once_then_each_write(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    week(bench)
    answer = bench.request("GET", "/kitchen/events")
    assert answer.status == 200 and answer.body == b""
    headers = dict(answer.headers)
    assert headers["Content-Type"].startswith("text/event-stream")
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Security-Policy"] == "default-src 'self'"
    stream = answer.stream
    assert stream is not None

    name, first = parse(next(stream))
    assert name == "version" and first["week"]["version"] == 1

    # A write by a page, and one by a voice door through the operations.
    assert (
        bench.post(f"weeks/{MONDAY}/lock", {"date": str(MONDAY), "locked": True})[0]
        == 200
    )
    name, second = parse(next(stream))
    assert name == "version" and second["week"]["version"] == 2
    operations.add_extra_item(bench.store, ROOM, bench.clock, MONDAY, "foil")
    name, third = parse(next(stream))
    assert name == "version" and third["week"]["version"] == 3
    assert "foil" not in json.dumps(third)

    # The reader that goes is forgotten.
    assert bench.events.count == 1
    close = getattr(stream, "close", None)
    assert callable(close)
    close()
    assert bench.events.count == 0


def test_the_stream_pings_when_nothing_happens(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    device = bench.config.device(MAC)
    assert device is not None
    from autobot.daemon.devices import Admitted

    stream = bench.api.events(Admitted(device), ping=0)
    assert parse(next(stream))[0] == "version"
    assert next(stream) == b": ping\n\n"


def test_a_turns_events_go_to_its_device_only_and_without_its_key(
    tmp_path: Path,
) -> None:
    bench = KitchenBench(tmp_path)
    tablet = bench.request("GET", "/kitchen/events").stream
    phone = bench.request("GET", "/kitchen/events", peer=PHONE_PEER).stream
    assert tablet is not None and phone is not None
    next(tablet), next(phone)

    bench.events.publish(
        {"event": "plan", "device": OTHER_MAC, "turn": "turn-1", "state": "started"}
    )
    bench.events.publish({"event": "version", "week": None})

    assert parse(next(phone)) == ("plan", {"turn": "turn-1", "state": "started"})
    # The tablet never sees the phone's turn: its next frame is the version.
    assert parse(next(tablet)) == ("version", {"week": None})


def test_the_stream_is_behind_the_gate(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    refused = bench.request("GET", "/kitchen/events", peer="192.168.86.99")
    assert refused.status == 403 and refused.stream is None
