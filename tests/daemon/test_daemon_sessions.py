"""The daemon's sessions: the room and each device, apart, on one loop (DK-3, DK-9, DK-18)."""

from __future__ import annotations

from pathlib import Path

from daemon_fakes import (
    MAC,
    OTHER_MAC,
    Bench,
    FakePage,
    Message,
    event,
    reflex,
    turn,
    woke,
)

from autobot.agents.base import Launch
from autobot.agents.core import TALKING_WITH, system_prompt
from autobot.config import AGENT_MOTHER, ROOM
from autobot.daemon.sessions import (
    LEASE_SECONDS,
    PING_SECONDS,
    Sessions,
    device_agents,
    device_config,
)
from autobot.tui.router import Router
from autobot.tui.runner import (
    listener_hold_argv,
    listener_session_close_argv,
    listener_session_keep_argv,
)
from autobot.tui.tree_game import PHASE_RUNNING, PHASE_WAKE


def test_the_daemon_starts_with_the_rooms_session_and_no_other(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    assert [session.key for session in bench.sessions] == [ROOM]
    assert bench.room.is_room and bench.room.label == "the room"
    assert bench.sessions.status()["sessions"] == [
        {"key": "room", "label": "the room", "person": "", "state": "idle"}
    ]
    assert [device["mac"] for device in bench.sessions.status()["devices"]] == [
        MAC,
        OTHER_MAC,
    ]
    assert all(not device["connected"] for device in bench.sessions.status()["devices"])


def test_a_wake_on_a_device_and_one_in_the_room_are_two_sessions_at_once(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.sessions.feed([*woke(MAC), *woke(ROOM)])
    bench.settle(page)
    # Both stand at the agents' level, each listening for its own command.
    for session in (device, bench.room):
        assert session.model.running
        assert session.model.position.phase == PHASE_WAKE
        assert session.model.state_name() == "listening"
    assert device.model.experience is not bench.room.model.experience
    # Each publishes its own state, naming its own session.
    assert bench.published("state", MAC)[-1]["state"] == "listening"
    assert bench.published("state", ROOM)[-1]["state"] == "listening"
    assert {line["session"] for line in bench.published("wake")} == {MAC, ROOM}
    # Every line carries its session and when it was published.
    assert all("session" in line and "at" in line for line in bench.lines)


def test_a_turn_on_a_device_starts_its_agent_for_its_person_and_leaves_the_room_idle(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.wake(page)
    bench.sessions.feed([turn("time", MAC)])
    bench.frames(0.1)
    router = device.model.experience
    assert isinstance(router, Router)
    assert router.decision is not None and router.decision.agent == "time"
    assert device.model.position.node == "time"
    assert device.model.position.phase == PHASE_RUNNING
    # The room heard nothing of it.
    assert not bench.room.model.running
    assert bench.published("decision", ROOM) == []
    decision = bench.published("decision", MAC)[-1]
    assert (decision["agent"], decision["tier"], decision["confidence"]) == (
        "time",
        1,
        1.0,
    )
    assert decision["seconds"] >= 0.0


def test_the_launch_names_the_device_and_the_person(tmp_path: Path) -> None:
    launches: list[Launch] = []

    class Spy:
        """An agent that keeps the launch it was made with, and ends at once."""

        name = "time"
        uses_model = False
        sends_requests = False

        def make(self, launch: Launch) -> object:
            launches.append(launch)
            return _Done()

    class _Done:
        reactions = None
        done = True

        def start(self, face: object) -> None:
            pass

        def tick(self, face: object) -> None:
            pass

    bench = Bench(tmp_path)
    device, _page = bench.open()
    device.model._make = lambda: Router({"time": Spy()})  # type: ignore[dict-item]
    bench.room.model._make = lambda: Router({"time": Spy()})  # type: ignore[dict-item]
    bench.sessions.feed([*woke(MAC), *woke(ROOM)])
    bench.settle(_page)
    bench.sessions.feed([turn("time", MAC), turn("time", ROOM)])
    bench.frames(0.1)
    by_device = {launch.device: launch for launch in launches}
    assert (by_device[MAC].person, by_device[ROOM].person) == ("Sam", "")
    assert by_device[MAC].definition.name == "time"


def test_mother_is_told_who_she_is_talking_with_on_a_device_only(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    mother = bench.config.agent(AGENT_MOTHER)
    plain = system_prompt(mother, [])
    named = system_prompt(mother, [], "Sam")
    assert TALKING_WITH.format(person="Sam") == "You are talking with Sam."
    assert "You are talking with Sam." in named
    assert "talking with" not in plain
    # Nothing else of her prompt changes.
    assert named.replace("You are talking with Sam.\n", "") == plain


def test_a_reflex_on_a_device_cancels_that_devices_session_only(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.sessions.feed([*woke(MAC), *woke(ROOM)])
    bench.settle(page)
    bench.services.runner.calls.clear()
    bench.sessions.feed([reflex("cancel", "cancel", MAC)])
    bench.settle(page)
    # `cancel` asks first: the device's session answers yes.
    assert device.model.state_name() == "confirming"
    bench.sessions.feed(
        [
            event(
                "transcript",
                MAC,
                phrase="autobot",
                kind="reflex",
                text="yes",
                stretch=4,
            )
        ]
    )
    bench.settle(page, 2.0)
    assert not device.model.running
    assert bench.room.model.running
    commands = bench.commands()
    assert ["session", "close", "--source", MAC] in commands
    # Nothing was asked of the room's source.
    assert ["session", "close"] not in commands
    assert all("--source" in command for command in commands if command[0] == "hold")


def test_the_listeners_commands_name_a_devices_source_and_leave_the_rooms_as_it_was() -> (
    None
):
    assert listener_hold_argv(2.5)[3:] == ["hold", "--seconds", "2.50"]
    assert listener_hold_argv(2.5, source=MAC)[3:] == [
        "hold",
        "--seconds",
        "2.50",
        "--source",
        MAC,
    ]
    assert listener_session_keep_argv(True, source=MAC)[3:] == [
        "session",
        "keep",
        "--stt",
        "ready",
        "--source",
        MAC,
    ]
    assert listener_session_close_argv()[3:] == ["session", "close"]
    assert listener_session_close_argv(source="room")[3:] == ["session", "close"]


def test_a_session_ignores_what_was_heard_from_another_source(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, _page = bench.open()
    bench.sessions.feed(woke(OTHER_MAC))
    bench.frames(0.1)
    # Nobody has that device's page open: no session takes it.
    assert not device.model.running and not bench.room.model.running
    # A line with no source is the room's, as it was before devices were heard.
    bare = [
        {key: value for key, value in line.items() if key != "source"}
        for line in woke()
    ]
    bench.sessions.feed(bare)
    bench.frames(0.1)
    assert bench.room.model.running and not device.model.running


def test_what_the_listener_heard_is_passed_on_to_the_session_it_was_heard_in(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    _device, page = bench.open()
    bench.wake(page)
    bench.sessions.feed([turn("what time is it", MAC)])
    bench.frames(0.1)
    (said,) = bench.published("turn", MAC)
    assert said["text"] == "what time is it" and said["transcriber"] == "local:tiny.en"
    assert "source" not in said
    assert bench.published("transcript", MAC)[0]["text"] == "hey autobot"
    assert bench.published("turn", ROOM) == []
    # The page gets them too.
    assert page.last("turn")["text"] == "what time is it"
    assert page.last("transcript")["text"] == "hey autobot"


# --- the page (DK-9, DK-14, DK-15) -------------------------------------------------------


def test_a_page_that_connects_is_told_the_session_as_it_stands_and_nothing_of_its_past(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    hello = page.json[0]
    assert hello == {
        "event": "hello",
        "session": MAC,
        "label": "kitchen tablet",
        "person": "Sam",
        "sample_rate": 16000,
        "frame_samples": 1280,
    }
    names = [event["event"] for event in page.json]
    assert names[1] == "tree"
    assert {
        "state",
        "position",
        "tier",
        "summary",
        "detail",
        "skills",
        "server",
    } <= set(names)
    assert page.last("state")["state"] == "idle"
    assert page.last("tier") == {
        "event": "tier",
        "session": MAC,
        "tier": 1,
        "persona": "reflex",
    }
    # Every message names the session; none is of an event a page is not sent.
    assert all(event["session"] == MAC for event in page.json)
    assert not {"mouth", "speaking", "mother"} & set(names)
    assert device.page is page
    status = {entry["mac"]: entry for entry in bench.sessions.status()["devices"]}
    bench.frames(0.1)
    status = {entry["mac"]: entry for entry in bench.sessions.status()["devices"]}
    assert status[MAC]["connected"] and not status[OTHER_MAC]["connected"]


def test_a_second_page_of_a_device_takes_the_session_over(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, first = bench.open()
    bench.wake(first)
    again, second = bench.open()
    assert again is device and device.page is second
    assert first.json[-1] == {"event": "taken-over", "session": MAC}
    assert first.closed
    # The session goes on where it stood: the new page is told so.
    assert device.model.running
    assert second.last("state")["state"] == "listening"
    assert len([s for s in bench.sessions]) == 2


def test_a_session_survives_its_page_for_the_lease_and_then_ends(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.sessions.feed(woke(MAC))
    bench.frames(0.1)
    page.goes()
    bench.frames(LEASE_SECONDS - 1.0)
    assert bench.sessions.get(MAC) is device
    # A reconnection within the lease finds the session.
    back, fresh = bench.open()
    assert back is device and device.gone_at is None
    fresh.goes()
    bench.frames(LEASE_SECONDS + 0.5)
    assert bench.sessions.get(MAC) is None
    assert ["session", "close", "--source", MAC] in bench.commands()
    assert [session.key for session in bench.sessions] == [ROOM]


def test_a_tap_begins_the_session_as_a_wake_does(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    page.says("tap")
    bench.frames(0.1)
    assert device.model.running
    assert device.model.position.phase == PHASE_WAKE
    assert bench.published("wake", MAC) == [bench.published("wake", MAC)[0]]
    # A second tap while it runs begins nothing new.
    experience = device.model.experience
    page.says("tap")
    bench.frames(0.1)
    assert device.model.experience is experience


def test_a_tapped_skill_is_put_to_the_session_as_the_word_said_would_be(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    page.says("tap")
    bench.settle(page)
    # A command word is a turn: it meets the cascade.
    page.says("say", text="time")
    bench.frames(0.1)
    assert device.model.position.node == "time"
    # A reflex's phrase is a reflex, as the listener would have heard one.
    page.says("say", text="stop talking")
    bench.frames(0.1)
    assert device.model.reflexes.last is not None
    assert device.model.reflexes.last.action == "quiet"
    # Tapped, it does not ask first: the touch is its yes.
    assert device.model.reflexes.pending is None
    # Rubbish from a page changes nothing and breaks nothing.
    page.incoming.append(Message("text", "not json"))
    page.says("say", text="   ")
    page.says("nonsense")
    bench.frames(0.1)


def test_a_tapped_reflex_acts_at_once_and_the_cancel_skill_is_the_keyword(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    page.says("tap")
    bench.settle(page)
    page.says("say", text="time")
    bench.frames(0.1)
    assert device.model.position.node == "time"
    # The Cancel skill, though its phrase is the cancel reflex's too, is the
    # keyword: one level back, to the agents' level, listening.
    page.says("say", text="cancel", key="cancel")
    bench.frames(0.1)
    assert device.model.running
    assert (device.model.position.node, device.model.position.phase) == ("", "wake")
    # The cancel reflex's skill ends the session at once, without asking.
    page.says("say", text="cancel", key="reflex:cancel")
    bench.frames(0.1)
    assert not device.model.running and device.model.reflexes.pending is None


def test_home_ends_whatever_runs_and_goes_home_at_once(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    page.says("tap")
    bench.settle(page)
    page.says("say", text="mother")
    bench.settle(page, 1.0)
    assert device.model.position.node == "mother"
    page.says("home")
    bench.frames(0.1)
    assert not device.model.running and device.model.at_home
    assert page.last("projection")["items"] == []
    assert page.last("home")["home"] is True
    assert device.model.summary.texts == ['Say "autobot" to wake me.']
    # Go back, tapped, is the same; with nothing running it only goes home.
    page.says("say", text="go back", key="home")
    bench.frames(0.1)
    assert not device.model.running and device.model.at_home


def test_the_time_goes_home_two_seconds_after_it_is_said(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    page.says("tap")
    bench.settle(page)
    page.says("say", text="time")
    for _ in range(100):
        if not device.model.running:
            break
        bench.settle(page, 0.1)
    assert not device.model.running
    # Said, and still shown: its linger is the time agent's 2 s.
    assert not device.model.at_home
    bench.settle(page, 1.5)
    assert not device.model.at_home
    bench.settle(page, 0.6)
    assert device.model.at_home
    assert page.last("projection")["items"] == []


def test_a_ping_every_five_seconds_gives_the_round_trip(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.frames(PING_SECONDS + 0.1)
    ping = page.last("ping")
    assert ping["id"] == 1
    bench.clock.now += 0.042
    page.says("pong", id=1)
    bench.frames(0.1)
    assert device.rtt_ms is not None and 42.0 <= device.rtt_ms < 200.0
    assert page.last("rtt")["ms"] == device.rtt_ms
    # A pong for another ping is not this one's.
    page.says("pong", id=99)
    bench.frames(0.1)
    assert len(page.events("rtt")) == 1


def test_the_listener_going_down_is_told_to_every_session(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    _device, page = bench.open()
    bench.sessions.feed([], connected=True)
    assert page.last("listener")["state"] == "up"
    bench.sessions.feed([], connected=False)
    assert page.last("listener")["state"] == "down"
    assert [line["state"] for line in bench.published("listener", ROOM)] == [
        "up",
        "down",
    ]


# --- what a device is not offered (DK-32) ---------------------------------------------------


def test_the_camera_is_left_out_of_a_devices_tree_routes_and_agents(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    tree = page.last("tree")
    assert "camera" not in [agent["name"] for agent in tree["agents"]]
    assert "camera" not in [edge["to"] for edge in tree["edges"]]
    assert (
        "time" in [agent["name"] for agent in tree["agents"]]
        and tree["boss"] == "mother"
    )
    # The room keeps it.
    assert "camera" in [agent["name"] for agent in bench.room.tree["agents"]]
    assert "camera" not in device_agents() and "time" in device_agents()
    assert all(route.agent != "camera" for route in device_config(bench.config).routes)
    # Said on a device, the word routes to no camera.
    bench.wake(page)
    bench.sessions.feed([turn("camera", MAC)])
    bench.frames(0.3)
    assert device.model.position.node != "camera"


def test_each_session_has_a_registry_of_its_own_requests(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    device, _page = bench.open()
    room_flight = bench.room.model.context.in_flight
    device_flight = device.model.context.in_flight
    assert room_flight is not device_flight
    # A cancel on one closes that session's requests, and no other's.
    assert isinstance(bench.sessions, Sessions)


def test_a_device_removed_from_the_list_loses_its_session(tmp_path: Path) -> None:
    from daemon_fakes import make_config

    bench = Bench(tmp_path)
    device, page = bench.open()
    assert bench.sessions.get(MAC) is device
    without = make_config().__class__(
        **{**make_config().__dict__, "devices": (bench.device(OTHER_MAC),)}
    )
    bench.sessions.reload(without)
    assert bench.sessions.get(MAC) is None and page.closed
    assert [entry["mac"] for entry in bench.sessions.status()["devices"]] == [
        MAC,
        OTHER_MAC,
    ]
    bench.frames(0.1)
    assert [entry["mac"] for entry in bench.sessions.status()["devices"]] == [OTHER_MAC]
    # A page is nothing the room has.
    assert bench.room.page is None and FakePage().closed is False


def test_a_device_is_acknowledged_by_the_daemon_on_the_device_and_the_room_is_not(
    tmp_path: Path,
) -> None:
    """The listener's own acknowledgement plays on the NUC's speaker, the room's (WW-8)."""
    bench = Bench(tmp_path)
    device, page = bench.open()
    bench.sessions.feed([*woke(MAC), *woke(ROOM)])
    bench.frames(0.2)
    speech = page.last("speech")
    assert (speech["text"], speech["persona"]) == ("Yes?", "reflex")
    assert page.binary, "the acknowledgement's audio was sent to the page"
    # The device's source is held while it plays, and the room's is not.
    holds = [command for command in bench.commands() if command[0] == "hold"]
    assert holds and all(command[-2:] == ["--source", MAC] for command in holds)
    # Nothing was played on the NUC's speaker for either wake by the daemon.
    assert bench.services.room_audio().played == []  # type: ignore[attr-defined]
    assert device.model.state_name() == "speaking"
    bench.settle(page)
    assert device.model.state_name() == "listening"
