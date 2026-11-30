"""What a response shows on the deck, and what it may not (DK-30 to DK-32)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from daemon_fakes import MAC, OTHER_MAC, Bench, make_config, turn

from autobot.agents.response import Content, Response, parse_model_response
from autobot.agents.weather import days_response
from autobot.agents.weather_api import Day, Forecast
from autobot.config import ROOM
from autobot.daemon.devices import Admitted
from autobot.daemon.projection import project
from autobot.daemon.scratch import Scratch
from autobot.daemon.web import DeckApp

PAGE = "https://192.168.86.10/cameras"
PAGES = f'\n[[agents]]\nname = "question"\npages = ["{PAGE}"]\n'


def scratch(tmp_path: Path) -> Scratch:
    return Scratch(tmp_path / "run" / "deck")


def test_text_and_tables_pass_through_as_they_are(tmp_path: Path) -> None:
    table = Content(
        "table", columns=("Day", "High"), rows=(("Mon", "50°F"),), caption="Week"
    )
    response = Response(
        "Here.", ("a line",), (Content("text", lines=("a", "b")), table)
    )
    items, refused = project(response, None, MAC, scratch(tmp_path).path)
    assert refused == []
    assert items == [
        {"kind": "text", "lines": ["a", "b"]},
        {
            "kind": "table",
            "columns": ["Day", "High"],
            "rows": [["Mon", "50°F"]],
            "caption": "Week",
        },
    ]
    # A response with no content projects its detail as text.
    plain, _ = project(
        Response("Hi.", ("one", "two")), None, MAC, scratch(tmp_path).path
    )
    assert plain == [{"kind": "text", "lines": ["one", "two"]}]
    json.dumps(items)


def test_an_image_in_the_sessions_scratch_is_given_its_address(tmp_path: Path) -> None:
    files = scratch(tmp_path)
    (files.directory_of(MAC) / "route.png").write_bytes(b"\x89PNG")
    response = Response(
        "Here is the way.", (), (Content("image", name="route.png", alt="the route"),)
    )
    items, refused = project(response, None, MAC, files.path)
    assert refused == []
    assert items == [
        {"kind": "image", "url": f"/s/{MAC}/route.png", "alt": "the route"}
    ]
    # The same name is nothing in another session's scratch.
    other, why = project(response, None, OTHER_MAC, files.path)
    assert other == []
    assert why == [
        "projection: image refused: route.png is not a file in the session's scratch directory"
    ]


def test_an_image_that_is_not_a_plain_file_of_the_scratch_is_refused(
    tmp_path: Path,
) -> None:
    files = scratch(tmp_path)
    directory = files.directory_of(MAC)
    (tmp_path / "secret.png").write_bytes(b"x")
    (directory / "link.png").symlink_to(tmp_path / "secret.png")
    (directory / "folder.png").mkdir()
    for name in (
        "../secret.png",
        "link.png",
        "folder.png",
        "missing.png",
        "",
        ".hidden",
    ):
        items, refused = project(
            Response("x", (), (Content("image", name=name, alt="x"),)),
            None,
            MAC,
            files.path,
        )
        assert items == [], name
        assert len(refused) == 1 and refused[0].startswith("projection: image refused:")


def test_the_web_route_serves_an_image_to_its_own_session_only(tmp_path: Path) -> None:
    files = scratch(tmp_path)
    (files.directory_of(MAC) / "route.png").write_bytes(b"\x89PNG-bytes")
    config = make_config()
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    owners = {"192.168.86.31": MAC, "192.168.86.32": OTHER_MAC}

    class Gate:
        def check(self, peer_address: str, user_agent: str = "") -> Admitted:
            device = config.device(owners[peer_address])
            assert device is not None
            return Admitted(device)

    app = DeckApp(
        config=config,
        gate=Gate(),
        addresses=["192.168.86.20"],
        static=static,
        scratch=files.path,
        log=lambda line: None,
    )
    headers = {"Host": "branch.local:8443"}
    mine = app.handle("GET", f"/s/{MAC}/route.png", headers, b"", "192.168.86.31")
    assert mine.status == 200 and mine.body == b"\x89PNG-bytes"
    assert dict(mine.headers)["Content-Type"] == "image/png"
    # The same request from another device is not found: it is not that session's.
    theirs = app.handle("GET", f"/s/{MAC}/route.png", headers, b"", "192.168.86.32")
    assert theirs.status == 404 and b"PNG" not in theirs.body
    # Nor may it ask for its own session's path to reach the file.
    assert (
        app.handle(
            "GET", f"/s/{OTHER_MAC}/route.png", headers, b"", "192.168.86.32"
        ).status
        == 404
    )


def test_a_page_is_shown_only_when_it_is_one_of_the_agents_own(tmp_path: Path) -> None:
    config = make_config(PAGES)
    definition = config.agent("question")
    files = scratch(tmp_path)
    mine = Response("Here.", (), (Content("page", url=PAGE, title="Cameras"),))
    items, refused = project(mine, definition, MAC, files.path)
    assert (
        items == [{"kind": "page", "url": PAGE, "title": "Cameras"}] and refused == []
    )
    other = Response(
        "Here.", (), (Content("page", url="https://192.168.86.99/", title="x"),)
    )
    items, refused = project(other, definition, MAC, files.path)
    assert items == []
    assert refused == [
        "projection: page refused: https://192.168.86.99/ is not in the agent's pages"
    ]
    # An agent with no pages shows none, and neither does a response with no agent.
    assert project(mine, config.agent("time"), MAC, files.path)[0] == []
    assert project(mine, None, MAC, files.path)[0] == []
    # A page never comes from a model's answer at all.
    answer = json.dumps(
        {
            "summary": "Here.",
            "detail": [],
            "content": [{"kind": "page", "url": PAGE, "title": "x"}],
        }
    )
    assert parse_model_response(answer).content == ()


def test_a_refused_item_is_one_detail_line_of_the_session(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    face = device.model.context
    response = Response(
        "Here.",
        (),
        (
            Content("text", lines=("kept",)),
            Content("page", url="https://192.168.86.99/", title="x"),
            Content("image", name="missing.png", alt="x"),
        ),
    )
    face.show(response, bench.config.agent("question"))
    projection = page.last("projection")
    assert projection["items"] == [{"kind": "text", "lines": ["kept"]}]
    assert [
        line for line in device.model.detail.lines if line.startswith("projection:")
    ] == [
        "projection: page refused: https://192.168.86.99/ is not in the agent's pages",
        "projection: image refused: missing.png is not a file in the session's scratch directory",
    ]
    # The daemon's socket carries the same event for the session.
    assert bench.published("projection", MAC)[-1]["items"] == projection["items"]


def test_an_agents_answer_is_projected_when_it_responds(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    _device, page = bench.open()
    bench.wake(page)
    bench.sessions.feed([turn("time", MAC)])
    bench.settle(page, 0.5)
    projection = page.last("projection")
    # The time agent's detail, as one text item.
    (item,) = projection["items"]
    assert item["kind"] == "text" and item["lines"]


# --- the scratch (DK-31) -------------------------------------------------------------------


def test_the_scratch_is_made_on_demand_and_emptied_when_the_daemon_starts(
    tmp_path: Path,
) -> None:
    files = scratch(tmp_path)
    assert not files.directory.exists()
    mine = files.directory_of(MAC)
    assert mine == tmp_path / "run" / "deck" / MAC and mine.is_dir()
    (mine / "a.png").write_bytes(b"x")
    (files.directory_of(ROOM) / "b.png").write_bytes(b"x")
    assert files.path(MAC, "a.png") == mine / "a.png"
    assert files.path(MAC, "b.png") is None and files.path("../x", "a.png") is None
    files.remove(MAC)
    assert not mine.exists() and files.path(ROOM, "b.png") is not None
    files.empty()
    assert list(files.directory.iterdir()) == []
    # A key that is not a session's is refused outright.
    for bad in ("", "../etc", "AA:BB", "a/b"):
        try:
            files.directory_of(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} was taken as a session's key")


def test_a_sessions_scratch_is_removed_when_it_returns_to_the_root(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.wake(page)
    face = device.model.context
    assert face.scratch is not None
    directory = face.scratch()
    (directory / "map.png").write_bytes(b"x")
    assert directory == bench.scratch.directory / MAC and directory.is_dir()
    # The session ends: idle, back at the root.
    bench.sessions.feed([turn("cancel", MAC)])
    bench.settle(page, 1.0)
    assert not device.model.running
    assert not directory.exists()


# --- the forecast's table (DK-30) -----------------------------------------------------------


def test_the_forecast_carries_a_table_with_a_row_for_each_day() -> None:
    days = tuple(
        Day(name=name, condition=condition, high=high, low=low, precipitation=20)
        for name, high, low, condition in (
            ("Saturday", 58, 41, "Light rain"),
            ("Sunday", 61, 40, "Sunny"),
            ("Monday", 55, 39, "Cloudy"),
        )
    )
    forecast = _forecast(days)
    response = days_response(forecast)
    (table,) = response.content
    assert table.kind == "table"
    assert table.columns == ("Day", "High", "Low", "Condition")
    assert table.rows == (
        ("Saturday", "58°F", "41°F", "Light rain"),
        ("Sunday", "61°F", "40°F", "Sunny"),
        ("Monday", "55°F", "39°F", "Cloudy"),
    )
    assert table.caption == f"Forecast for {forecast.place}"
    # The detail is still there for a screen of text: a line a day.
    assert len(response.detail) == 1 + len(days)
    # With no days there is nothing to tabulate.
    assert days_response(replace(forecast, days=())).content == ()


def _forecast(days: tuple[Day, ...]) -> Forecast:
    import dataclasses

    values: dict[str, object] = {}
    for item in dataclasses.fields(Forecast):
        if item.name == "days":
            values[item.name] = days
        elif item.type in ("str", str):
            values[item.name] = "43215" if item.name == "place" else "x"
        else:
            values[item.name] = 0
    return Forecast(**values)  # type: ignore[arg-type]


# --- the camera stays the room's (DK-32) ------------------------------------------------------


def test_the_devices_tree_has_no_camera_and_the_rooms_has(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    _device, page = bench.open()
    device_tree = page.last("tree")
    room_tree = bench.room.tree
    assert "camera" not in [agent["name"] for agent in device_tree["agents"]]
    assert "camera" in [agent["name"] for agent in room_tree["agents"]]
    assert {agent["name"] for agent in room_tree["agents"]} - {
        agent["name"] for agent in device_tree["agents"]
    } == {"camera"}
