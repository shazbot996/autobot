"""The kitchen pages' turns through Mother (KW-6): the door, and the daemon's runner on fakes."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from daemon_fakes import (
    MAC,
    NOON,
    OTHER_MAC,
    PHONE_PEER,
    Bench,
    KitchenBench,
)

from agents.agent_fakes import FakeModel, fake_models
from autobot.agents.core import Core
from autobot.agents.gemini import ChatAnswer
from autobot.daemon.kitchen_api import KitchenEvents, KitchenTurn
from autobot.daemon.sessions import KITCHEN_AWAY, TURN_ENDED, KitchenTurns
from autobot.kitchen import operations
from autobot.kitchen.models import Asker
from autobot.server.contract import ToolCall
from autobot.tui.face import Seams
from kitchen.kitchen_fakes import IMPORT, MONDAY
from server.server_fakes import FakeWatch

WEEK = MONDAY.isoformat()
TUESDAY = "2026-12-08"
WEDNESDAY = "2026-12-09"


# --- the door ---------------------------------------------------------------------------


def test_plan_answers_202_with_a_turn_and_a_second_one_is_409(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    assert bench.post("plan", {"start_date": WEEK}) == (202, {"turn": "turn-1"})
    assert bench.post("plan", {"start_date": WEEK}) == (
        409,
        {"refused": "a turn is already running for this device"},
    )
    # Another device's turn is its own.
    assert bench.post("plan", {"start_date": WEEK}, peer=PHONE_PEER)[0] == 202
    # The page's face is the tag of the turn's writes (KA-13).
    assert bench.turns.started[0] == ("plan", MAC, "Sam", MONDAY, None, "", "web")
    assert bench.post("plan", {"start_date": WEEK}, peer=PHONE_PEER, display=True)[
        0
    ] == (409)
    bench.turns.running.clear()
    assert bench.post("plan", {"start_date": WEEK}, display=True)[0] == 202
    assert bench.turns.started[-1][-1] == "display"
    # A turn writes nothing of its own: the page never plans (KW-6).
    assert bench.journal()[-1].name == "import_seed"


def test_ask_takes_a_date_and_up_to_500_characters(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    assert bench.post("ask", {"start_date": WEEK, "text": "x" * 501})[0] == 400
    assert bench.post("ask", {"start_date": WEEK, "text": "  "})[0] == 400
    assert bench.post("ask", {"start_date": WEEK})[0] == 400
    assert bench.post("ask", {"text": "why fish"})[0] == 400
    assert (
        bench.post("ask", {"start_date": WEEK, "date": "tue", "text": "why"})[0] == 400
    )
    assert bench.turns.started == []
    status, answered = bench.post(
        "ask", {"start_date": WEEK, "date": TUESDAY, "text": "  why  fish? "}
    )
    assert (status, answered) == (202, {"turn": "turn-1"})
    assert bench.turns.started[0][0] == "ask"
    assert bench.turns.started[0][4:] == (date(2026, 12, 8), "why fish?", "web")


def test_without_a_runner_a_turn_is_refused_in_one_line(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    bench.api.turns = None
    assert bench.post("plan", {"start_date": WEEK}) == (
        501,
        {"refused": "this daemon runs no planning turns"},
    )


def test_a_turn_reports_through_the_stream_and_ends_once() -> None:
    events = KitchenEvents()
    reader = events.subscribe()
    ended: list[str] = []
    turn = KitchenTurn(
        "turn-1", "plan", MAC, events, on_over=lambda t: ended.append(t.id)
    )
    turn.started()
    turn.slot(MONDAY, {"kind": "cook", "recipe": "Chicken and rice soup"})
    turn.slot(date(2026, 12, 8), None, "slot 2026-12-08 is locked")
    turn.done("Seven dinners, two of them soup.")
    turn.failed("too late")
    told = []
    while (event := reader.next(0)) is not None:
        assert (event.pop("event"), event.pop("device"), event.pop("turn")) == (
            "plan",
            MAC,
            "turn-1",
        )
        told.append(event)
    assert told == [
        {"state": "started"},
        {
            "state": "slot",
            "date": WEEK,
            "slot": {"kind": "cook", "recipe": "Chicken and rice soup"},
        },
        {"state": "slot", "date": TUESDAY, "refused": "slot 2026-12-08 is locked"},
        {"state": "done", "text": "Seven dinners, two of them soup.", "slots": []},
    ]
    assert ended == ["turn-1"] and turn.over


# --- the daemon's runner ------------------------------------------------------------------


class Daemon:
    """The sessions on fakes, with Mother on a fake model and the kitchen's events read."""

    def __init__(
        self, tmp_path: Path, local: FakeModel, watch: FakeWatch | None = None
    ) -> None:
        self.events = KitchenEvents()
        self.local = local
        watch = watch or FakeWatch()
        # Every session carries the real tools, over the fake kitchen store.
        self.bench = Bench(
            tmp_path,
            seams=lambda: Seams(
                wall_clock=lambda: NOON, watch=watch, models=fake_models(local=local)
            ),
            kitchen_events=self.events,
            tools=True,
        )
        self.store = self.bench.services.kitchen_store
        self.reader = self.events.subscribe()
        self.turns: KitchenTurns = self.bench.sessions.kitchen_turns

    def told(self) -> list[dict[str, Any]]:
        found = []
        while (event := self.reader.next(0)) is not None:
            found.append(event)
        return found


def answer(text: str) -> ChatAnswer:
    return ChatAnswer(json.dumps({"summary": text}))


def test_a_plan_turn_opens_mother_on_the_device_and_names_the_week(
    tmp_path: Path,
) -> None:
    daemon = Daemon(tmp_path, FakeModel(replies=[answer("I cannot plan a week yet.")]))
    turn = daemon.turns.start("plan", MAC, "Sam", MONDAY, None, "")
    assert turn == "turn-1"
    # One turn at a time for a device (KW-6), and nothing happens off the loop.
    with pytest.raises(Exception, match="already running"):
        daemon.turns.start("ask", MAC, "Sam", MONDAY, None, "why")
    assert daemon.bench.sessions.get(MAC) is None and daemon.told() == []

    daemon.bench.frames(0.1)

    session = daemon.bench.sessions.get(MAC)
    assert session is not None and session.page is None and session.person == "Sam"
    assert daemon.told() == [
        {"event": "plan", "device": MAC, "turn": "turn-1", "state": "started"}
    ]
    daemon.bench.frames(3.0)
    # Mother was opened by name, and her first turn names the week.
    assert isinstance(getattr(session.model.experience, "agent", None), Core)
    (asked,) = daemon.local.chats
    # She gets the whole of what was "said", as the `mother` rule gives it.
    assert asked.messages[-1].content == f"mother, plan my week starting {WEEK}"
    # Her answer ends the turn, on that device's stream.
    (done,) = daemon.told()
    assert (done["event"], done["device"], done["state"]) == ("plan", MAC, "done")
    assert done["text"] == "I cannot plan a week yet."
    # The device is free again, and its session lives on without a page.
    assert daemon.turns.start(
        "ask", MAC, "Sam", MONDAY, date(2026, 12, 8), "why fish"
    ) == ("turn-2")
    daemon.bench.frames(3.0)
    assert daemon.local.chats[-1].messages[-1].content == (
        f"about {TUESDAY}, in the week starting {WEEK}: why fish"
    )
    states = [(event["event"], event["state"]) for event in daemon.told()]
    assert states == [("ask", "started"), ("ask", "done")]
    assert session.model.context.seams.kitchen_turn is None


def test_a_turn_for_a_device_that_is_not_listed_fails_in_one_line(
    tmp_path: Path,
) -> None:
    daemon = Daemon(tmp_path, FakeModel())
    daemon.turns.start("plan", "020000000009", "", MONDAY, None, "")
    daemon.bench.frames(0.1)
    (failed,) = daemon.told()
    assert (failed["state"], failed["refused"]) == (
        "failed",
        "this device is no longer on the list",
    )
    assert daemon.turns.running() == []


def test_a_session_that_ends_before_mother_answers_fails_the_turn(
    tmp_path: Path,
) -> None:
    daemon = Daemon(tmp_path, FakeModel(replies=[answer("Fine.")]))
    daemon.turns.start("plan", OTHER_MAC, "Alex", MONDAY, None, "")
    daemon.bench.frames(0.1)
    session = daemon.bench.sessions.get(OTHER_MAC)
    assert session is not None
    session.home()
    daemon.bench.frames(0.2)
    states = [event["state"] for event in daemon.told()]
    assert states[0] == "started" and states[-1] == "failed"
    assert TURN_ENDED


def call(number: int, name: str, **arguments: Any) -> ToolCall:
    return ToolCall(id=f"call-{number}", name=name, arguments=arguments)


def test_the_planning_turn_reports_each_slot_then_the_summary(tmp_path: Path) -> None:
    """KA-12 on fakes, within `tool_rounds`: four rounds of tools, then her answer (KW-25)."""
    local = FakeModel(
        replies=[
            ChatAnswer("", (call(1, "get_week_context", week=WEEK),)),
            ChatAnswer(
                "",
                (
                    call(2, "propose_alternatives", date=WEDNESDAY),
                    call(3, "propose_alternatives", date=TUESDAY, n=2),
                ),
            ),
            ChatAnswer(
                "",
                (
                    call(
                        4,
                        "set_slot",
                        date=WEDNESDAY,
                        kind="cook",
                        recipe="Cheese quesadillas",
                        rationale="a quick night",
                    ),
                    call(
                        5,
                        "set_slot",
                        date=TUESDAY,
                        kind="cook",
                        recipe="Lemon salmon with rice",
                    ),
                ),
            ),
            ChatAnswer("", (call(6, "explain_plan", week=WEEK),)),
            answer("Quesadillas on Wednesday. Tuesday is locked, so I left it."),
        ]
    )
    daemon = Daemon(tmp_path, local)
    clock = daemon.bench.services.kitchen_clock
    operations.get_or_create_week(daemon.store, IMPORT, clock, MONDAY)
    operations.lock_slot(
        daemon.store, IMPORT, clock, MONDAY, date.fromisoformat(TUESDAY), True
    )
    written = len(daemon.store.read_journal())

    daemon.turns.start("plan", MAC, "Sam", MONDAY, None, "", "web")
    daemon.bench.frames(6.0)

    # The plan's events, in order, on that device's stream.
    told = daemon.told()
    assert [event["state"] for event in told] == ["started", "slot", "slot", "done"]
    assert {(event["event"], event["device"]) for event in told} == {("plan", MAC)}
    assert told[1]["date"] == WEDNESDAY
    assert (told[1]["slot"]["recipe"], told[1]["slot"]["rationale"]) == (
        "Cheese quesadillas",
        "a quick night",
    )
    assert (told[2]["date"], told[2]["refused"]) == (
        TUESDAY,
        "slot 2026-12-08 is locked",
    )
    assert (
        told[3]["text"] == "Quesadillas on Wednesday. Tuesday is locked, so I left it."
    )

    # Five requests: each after the last round's results, the first with her fifteen tools.
    assert len(local.chats) == 5
    assert len(local.chats[0].tools) == 15
    for request, results in zip(local.chats[1:], (1, 2, 2, 1), strict=True):
        tail = request.messages[-results:]
        assert all(message.role == "tool" for message in tail)
        assert request.messages[-results - 1].role == "assistant"
    refused = local.chats[3].messages[-1]
    assert refused.content == "error: slot 2026-12-08 is locked"
    assert json.loads(local.chats[2].messages[-1].content)["date"] == TUESDAY

    # One write, and it is the page's: its face, its person, its device (KA-13).
    lines = daemon.store.read_journal()[written:]
    assert [(line.name, line.source, line.person, line.device) for line in lines] == [
        ("set_slot", "web", "Sam", MAC)
    ]
    week = daemon.store.read_week(MONDAY)[1]
    assert week is not None and week.slots[2].recipe == "Cheese quesadillas"
    assert week.slots[1].recipe is None and week.slots[1].locked

    # The turn is over: the session's tag is the voice's again, and the week was shown.
    session = daemon.bench.sessions.get(MAC)
    assert session is not None
    seams = session.model.context.seams
    assert seams.kitchen_turn is None
    assert seams.kitchen_asker == Asker("voice", "Sam", MAC)
    assert any(
        line.get("event") == "projection" and line["items"][0]["kind"] == "table"
        for line in daemon.bench.lines
    )


def test_a_turn_that_runs_out_of_rounds_fails_and_keeps_what_was_written(
    tmp_path: Path,
) -> None:
    rounds: list[ChatAnswer | Exception] = [
        ChatAnswer("", (call(1, "get_week_context", week=WEEK),)),
        ChatAnswer("", (call(2, "propose_alternatives", date=WEDNESDAY),)),
        ChatAnswer("", (call(3, "set_slot", date=WEDNESDAY, kind="eat_out"),)),
        ChatAnswer("", (call(4, "explain_plan", week=WEEK),)),
        # A fifth round, where `[server] tool_rounds` is four.
        ChatAnswer("", (call(5, "explain_plan", week=WEEK),)),
    ]
    daemon = Daemon(tmp_path, FakeModel(replies=rounds))
    assert daemon.bench.config.server.tool_rounds == 4
    daemon.turns.start("plan", MAC, "Sam", MONDAY, None, "", "web")
    daemon.bench.frames(6.0)
    told = daemon.told()
    assert [event["state"] for event in told] == ["started", "slot", "failed"]
    assert told[2]["refused"] == (
        "the model asked for tools more than 4 times in one turn"
    )
    week = daemon.store.read_week(MONDAY)[1]
    assert week is not None and week.slots[2].kind == "eat_out"
    assert daemon.turns.running() == []


def test_a_plan_fails_before_any_model_while_the_server_is_away(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[answer("Fine.")])
    daemon = Daemon(tmp_path, local, FakeWatch(chat="loading"))
    daemon.turns.start("plan", MAC, "Sam", MONDAY, None, "", "web")
    daemon.bench.frames(1.0)
    told = daemon.told()
    assert [event["state"] for event in told] == ["started", "failed"]
    assert told[1]["refused"] == KITCHEN_AWAY == "I cannot reach the kitchen now."
    assert local.chats == [] and local.calls == []
    assert daemon.turns.running() == []
    # Asking is still put to her: her own line is the answer (KA-2).
    daemon.turns.start("ask", MAC, "Sam", MONDAY, None, "why fish", "web")
    daemon.bench.frames(0.1)
    assert [event["state"] for event in daemon.told()] == ["started"]
