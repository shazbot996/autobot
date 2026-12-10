"""`autobot_server.eval`'s tool-call measure, on a fake runtime (TK-16).

The measure itself runs on `GAMEON1` against a real model. Here only its
arithmetic is tested: what counts as the right tool, as the right arguments
and as valid ones, what the report's `tool_calls` part holds, and that the
committed set is one it can be run on. No model is asked and no tool is run.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from autobot_server.config import checkout_root, parse_settings
from autobot_server.contract import (
    ROLE_ASSISTANT,
    ROLE_TOOL,
    ROLE_USER,
    Message,
    Parameter,
    Tool,
    ToolCall,
)
from autobot_server.eval import (
    NO_TOOL,
    NONEMPTY,
    PLAN_GROUP,
    TOOL_CALL_SYSTEM,
    TOOL_CALLS,
    EvalError,
    ToolCase,
    Utterance,
    argument_error,
    chat_example,
    evaluate,
    example_agents,
    favoured,
    load_tool_cases,
    same_arguments,
    score_tool_call,
    summary_lines,
)
from autobot_server.job import NotReady
from autobot_server.profiles import Sampling, first_profile
from autobot_server.runtime import Answer
from tests.server_fakes import FakeClock, FakeRuntime


def text(name: str) -> Parameter:
    return Parameter(name=name, type="string", required=True)


# The five tools of the lists skill, as the catalogue gives them (TK-7).
LIST_TOOLS = (
    Tool("list_lists", "Gives the names of every list the owner keeps."),
    Tool(
        "create_list",
        "Makes a new, empty list. Refuses a name that already exists.",
        (text("name"),),
    ),
    Tool(
        "add_item",
        "Adds an item to a list that exists. Refuses a list that does not exist.",
        (text("list"), text("item")),
    ),
    Tool(
        "remove_item",
        "Removes an item from a list, and says so when it was not there.",
        (text("list"), text("item")),
    ),
    Tool(
        "read_list",
        "Gives the items of a list, in the order they were added.",
        (text("list"),),
    ),
)
BY_NAME = {tool.name: tool for tool in LIST_TOOLS}
# The ten tools of the kitchen skill, in the catalogue's order (KA-3).
KITCHEN_TOOLS = (
    "get_week_context",
    "search_recipes",
    "propose_alternatives",
    "set_slot",
    "swap_slots",
    "add_experiment_recipe",
    "add_extra_item",
    "set_pantry_level",
    "pantry_query",
    "explain_plan",
)


class Ticking(FakeClock):
    """A clock that moves `step` seconds every time it is read."""

    def __init__(self, step: float) -> None:
        super().__init__()
        self.step = step

    def __call__(self) -> float:
        now = self.now
        self.now += self.step
        return now


def calls(name: str, /, **arguments: object) -> Answer:
    """The model asking for one tool."""
    return Answer(content="", tool_calls=(ToolCall("call-1", name, dict(arguments)),))


def perfect(case: ToolCase) -> Answer:
    """What a model that follows the label answers."""
    if case.tool == NO_TOOL:
        return Answer(content="Which list would you like?")
    # A label that stands for any text is answered with some.
    return calls(
        case.tool,
        **{
            name: "because it is quick" if value == NONEMPTY else value
            for name, value in case.arguments.items()
        },
    )


def case(said: str, tool: str = NO_TOOL, /, **arguments: object) -> ToolCase:
    return ToolCase(
        (Message(role=ROLE_USER, content=said),), LIST_TOOLS, tool, dict(arguments)
    )


def after_lists(
    said: str, lists: list[str], tool: str, /, **arguments: object
) -> ToolCase:
    """A case whose last turn is the result of `list_lists`."""
    return ToolCase(
        (
            Message(role=ROLE_USER, content=said),
            Message(
                role=ROLE_ASSISTANT,
                content="",
                tool_calls=(ToolCall("call-1", "list_lists", {}),),
            ),
            Message(
                role=ROLE_TOOL,
                content=json.dumps({"lists": lists}),
                tool_call_id="call-1",
            ),
        ),
        LIST_TOOLS,
        tool,
        dict(arguments),
    )


CASES = [
    case("which lists do I have", "list_lists"),
    after_lists(
        "add milk to the shopping list",
        ["shopping", "packing"],
        "add_item",
        list="shopping",
        item="milk",
    ),
    after_lists("start a garden list", ["shopping"], "create_list", name="garden"),
    case("good morning"),
]


def run(
    runtime: FakeRuntime, cases: list[ToolCase], step: float = 0.2
) -> dict[str, Any]:
    """The whole evaluation with `cases`; the runtime's first three answers go elsewhere."""
    data = evaluate(
        runtime,
        [Utterance("what time is it", "time")],
        example_agents(),
        chat_example(),
        chat_runs=1,
        clock=Ticking(step),
        at="2026-12-08T10:00:00-05:00",
        tool_cases=cases,
    )
    part = data["tool_calls"]
    assert isinstance(part, dict)
    return data


# The warm-up, one route and one chat come before the tool calls.
BEFORE = (
    Answer(content="ready"),
    Answer(
        content='{"agent": "time", "mode": "", "confidence": 0.9, "parameters": {}}'
    ),
    Answer(content='{"summary": "Done.", "detail": []}'),
)


# --- the scoring --------------------------------------------------------------------


def test_a_perfect_model_scores_one_on_both_rates() -> None:
    runtime = FakeRuntime(*BEFORE, *(perfect(each) for each in CASES))
    data = run(runtime, CASES)
    part = data["tool_calls"]
    assert part["cases"] == 4
    assert part["right_tool"] == 1.0
    assert part["right_arguments"] == 1.0
    # Three of the four answers called a tool, and each call's arguments fit.
    assert part["calls"] == 3
    assert part["argument_validity"] == 1.0
    assert part["seconds"] == {"median": 0.2, "p95": 0.2, "max": 0.2}
    assert part["by_tool"] == {
        "list_lists": {"cases": 1, "right": 1},
        "add_item": {"cases": 1, "right": 1},
        "create_list": {"cases": 1, "right": 1},
        NO_TOOL: {"cases": 1, "right": 1},
    }
    assert part["wrong"] == []
    assert [answer["tool"] for answer in part["answers"]] == [
        "list_lists",
        "add_item",
        "create_list",
        NO_TOOL,
    ]
    # The rest of the report is as it was.
    assert data["route"]["accuracy"] == 1.0
    assert data["chat"]["runs"] == 1


def test_each_case_goes_through_chat_with_its_tools_and_the_system_prompt() -> None:
    runtime = FakeRuntime(*BEFORE, *(perfect(each) for each in CASES))
    run(runtime, CASES)
    asked = runtime.calls[len(BEFORE) :]
    assert len(asked) == len(CASES)
    for call, each in zip(asked, CASES, strict=True):
        assert call.system == TOOL_CALL_SYSTEM
        assert call.messages == each.messages
        assert call.tools == LIST_TOOLS
        assert call.schema is None
        assert call.stream is False


def test_the_profiles_chat_sampling_is_what_a_case_is_asked_with() -> None:
    profile = replace(
        first_profile(parse_settings({}), name="careful"),
        chat=Sampling(temperature=0.1),
    )
    runtime = FakeRuntime(perfect(CASES[0]))
    result = score_tool_call(runtime, CASES[0], FakeClock(), profile)
    assert result.right
    assert runtime.calls[0].sampling == Sampling(temperature=0.1)


def test_creating_a_list_that_exists_is_the_wrong_tool() -> None:
    answers = [perfect(each) for each in CASES]
    # "add milk to the shopping list", and shopping is there: she makes it again.
    answers[1] = calls("create_list", name="shopping")
    part = run(FakeRuntime(*BEFORE, *answers), CASES)["tool_calls"]
    assert part["right_tool"] == 0.75
    assert part["right_tool"] < 1.0
    assert part["right_arguments"] == 0.75
    # The call itself fits create_list's parameters: it is wrong, not invalid.
    assert part["argument_validity"] == 1.0
    assert part["by_tool"]["add_item"] == {"cases": 1, "right": 0}
    assert part["wrong"] == [
        {
            "text": "add milk to the shopping list",
            "expected": "add_item",
            "expected_arguments": {"list": "shopping", "item": "milk"},
            "tool": "create_list",
            "arguments": {"name": "shopping"},
            "error": "",
        }
    ]


@pytest.mark.parametrize(
    ("arguments", "why"),
    [
        ({"list": "shopping"}, "add_item is missing item"),
        (
            {"list": "shopping", "item": "milk", "amount": "two"},
            "add_item has no parameter amount",
        ),
        (
            {"list": "shopping", "item": 2},
            "add_item: item is not a string it allows",
        ),
    ],
)
def test_arguments_that_do_not_fit_the_parameters_are_not_valid(
    arguments: dict[str, object], why: str
) -> None:
    answers = [perfect(each) for each in CASES]
    answers[1] = calls("add_item", **arguments)
    part = run(FakeRuntime(*BEFORE, *answers), CASES)["tool_calls"]
    # The tool is the right one; one of the three calls does not validate.
    assert part["right_tool"] == 1.0
    assert part["argument_validity"] == pytest.approx(2 / 3, abs=1e-4)
    assert part["argument_validity"] < 1.0
    assert part["right_arguments"] == 0.75
    assert [entry["error"] for entry in part["wrong"]] == [why]


def test_a_value_outside_the_allowed_ones_is_not_valid() -> None:
    tool = Tool(
        "set_mode", "Sets it.", (Parameter("mode", "string", ("on", "off"), True),)
    )
    assert argument_error(tool, {"mode": "on"}) == ""
    assert argument_error(tool, {"mode": "dim"}) == (
        "set_mode: mode is not a string it allows"
    )


def test_a_tool_that_was_not_offered_is_wrong_and_not_valid() -> None:
    result = score_tool_call(
        FakeRuntime(calls("delete_list", name="shopping")), CASES[1], FakeClock()
    )
    assert (result.tool, result.tool_right, result.called, result.valid) == (
        "delete_list",
        False,
        True,
        False,
    )
    assert result.error == "delete_list is not a tool that was offered"


def test_a_tool_called_where_none_should_be_is_wrong() -> None:
    result = score_tool_call(FakeRuntime(calls("list_lists")), CASES[3], FakeClock())
    assert (result.tool_right, result.right, result.valid) == (False, False, True)
    # And no call where one should be.
    result = score_tool_call(
        FakeRuntime(Answer(content="Which list?")), CASES[0], FakeClock()
    )
    assert (result.tool, result.tool_right, result.called) == (NO_TOOL, False, False)


def test_a_call_the_case_says_also_counts_is_right() -> None:
    # The label is to look the lists up first; acting on the named list does no harm.
    direct = ("add_item", {"list": "hardware", "item": "batteries"})
    loose = ToolCase(
        (Message(role=ROLE_USER, content="add batteries to the hardware list"),),
        LIST_TOOLS,
        "list_lists",
        {},
        (direct, (NO_TOOL, {})),
    )
    for answer in (
        calls("list_lists"),
        calls("add_item", list="the Hardware list", item="batteries"),
        Answer(content="Which list?"),
    ):
        result = score_tool_call(FakeRuntime(answer), loose, FakeClock())
        assert (result.tool_right, result.right) == (True, True), answer
        assert result.expected == "list_lists"
    # Another list is the right tool by name, and not the right call.
    result = score_tool_call(
        FakeRuntime(calls("add_item", list="garden", item="batteries")),
        loose,
        FakeClock(),
    )
    assert (result.tool_right, result.right) == (True, False)
    # A tool the case does not name stays wrong.
    result = score_tool_call(
        FakeRuntime(calls("create_list", name="hardware")), loose, FakeClock()
    )
    assert (result.tool_right, result.right) == (False, False)


def test_the_cases_that_also_count_are_read_from_the_set(tmp_path: Path) -> None:
    path = tmp_path / "tool_calls.jsonl"
    path.write_text(
        '{"messages": ' + TURN + ', "tools": ' + TOOLS_JSON + ', "expect": '
        '{"tool": "list_lists", "also": [{"tool": "read_list", "arguments": '
        '{"list": "packing"}}, {"tool": "none"}]}}\n',
        encoding="utf-8",
    )
    (read,) = load_tool_cases(path)
    assert (read.tool, read.arguments) == ("list_lists", {})
    assert read.also == (("read_list", {"list": "packing"}), (NO_TOOL, {}))
    assert read.accepted[0] == ("list_lists", {})


def test_only_the_first_tool_call_is_scored() -> None:
    answer = Answer(
        content="",
        tool_calls=(
            ToolCall("call-1", "list_lists", {}),
            ToolCall("call-2", "create_list", {"name": "x"}),
        ),
    )
    result = score_tool_call(FakeRuntime(answer), CASES[0], FakeClock())
    assert result.right
    assert result.tool == "list_lists"


def test_names_are_compared_as_they_are_spoken() -> None:
    # TK-8: lower-cased, spaces collapsed, no leading "the", no trailing "list".
    wanted = {"list": "shopping", "item": "oat milk"}
    assert same_arguments(wanted, {"list": "The Shopping  List", "item": "Oat  Milk"})
    assert same_arguments(wanted, {"list": "shopping", "item": "the oat milk"})
    # An item keeps its "list": only a list's name drops it.
    assert not same_arguments(
        {"list": "errands", "item": "guest"}, {"list": "errands", "item": "guest list"}
    )
    assert same_arguments({"name": "reading"}, {"name": "Reading list"})
    assert not same_arguments(wanted, {"list": "shop", "item": "oat milk"})
    assert not same_arguments(wanted, {"list": "shopping"})
    assert not same_arguments({}, {"list": "shopping"})
    assert same_arguments({}, {})


def test_the_right_tool_with_another_item_is_right_by_name_only() -> None:
    result = score_tool_call(
        FakeRuntime(calls("add_item", list="the shopping list", item="eggs")),
        CASES[1],
        FakeClock(),
    )
    assert (result.tool_right, result.arguments_right, result.valid) == (
        True,
        False,
        True,
    )


def test_a_runtime_that_fails_is_a_wrong_answer_with_its_reason() -> None:
    runtime = FakeRuntime()
    runtime.error = NotReady("the runtime is not answering")
    result = score_tool_call(runtime, CASES[0], Ticking(0.5))
    assert (result.tool, result.tool_right, result.called, result.valid) == (
        "",
        False,
        False,
        False,
    )
    assert result.error == "the runtime is not answering"
    assert result.seconds == 0.5


# --- the report ---------------------------------------------------------------------


def test_the_summary_has_a_tool_call_line() -> None:
    answers = [perfect(each) for each in CASES]
    answers[1] = calls("create_list", name="shopping")
    data = run(FakeRuntime(*BEFORE, *answers), CASES)
    assert summary_lines(data)[-1] == (
        "tool calls: right tool 75.0% of 4 (tool and arguments: 75.0%), "
        "valid arguments 100.0% of 3 calls, median 0.2 s, p95 0.2 s"
    )


def test_a_report_without_tool_cases_has_no_tool_call_part() -> None:
    data = evaluate(
        FakeRuntime(*BEFORE),
        [Utterance("what time is it", "time")],
        example_agents(),
        chat_example(),
        chat_runs=1,
        clock=Ticking(0.2),
    )
    assert "tool_calls" not in data
    assert not any(line.startswith("tool calls") for line in summary_lines(data))


def test_the_tool_calls_are_not_part_of_the_criterion() -> None:
    good = run(FakeRuntime(*BEFORE, *(perfect(each) for each in CASES)), CASES)
    bad = run(FakeRuntime(*BEFORE, Answer(content="no tools for me")), CASES)
    assert bad["tool_calls"]["right_tool"] == 0.25
    # Equal on routing and chat: the first of equals wins, whatever its tool calls.
    assert favoured([bad, good]) is bad


# --- the committed set --------------------------------------------------------------


def committed() -> list[ToolCase]:
    return load_tool_cases(checkout_root() / TOOL_CALLS)


def lists_cases() -> list[ToolCase]:
    """The cases of the lists skill: the five list tools are all they offer."""
    return [each for each in committed() if each.tools == LIST_TOOLS]


def kitchen_cases() -> list[ToolCase]:
    """The cases of the kitchen skill: they offer Mother's fifteen tools (KA-18)."""
    return [each for each in committed() if each.tools != LIST_TOOLS]


def test_the_committed_set_offers_five_tools_or_mothers_fifteen() -> None:
    assert 25 <= len(lists_cases()) <= 40
    kitchen = kitchen_cases()
    assert 14 <= len(kitchen) <= 30
    for each in kitchen:
        # As her request carries them: the list tools, then the kitchen's ten.
        assert each.tools[:5] == LIST_TOOLS, each.text
        assert [tool.name for tool in each.tools[5:]] == list(KITCHEN_TOOLS), each.text


def test_every_label_of_the_committed_set_is_one_the_tools_allow() -> None:
    for each in committed():
        by_name = {tool.name: tool for tool in each.tools}
        for tool, arguments in each.accepted:
            assert tool in (*by_name, NO_TOOL), each.text
            if tool == NO_TOOL:
                assert arguments == {}, each.text
                continue
            given = {
                name: "text" if value == NONEMPTY else value
                for name, value in arguments.items()
            }
            assert argument_error(by_name[tool], given) == "", each.text


def test_the_committed_set_covers_the_kitchen(tmp_path: Path) -> None:
    cases = kitchen_cases()
    expected = {each.tool for each in cases}
    # The forms said to Mother, the planning chain, and the two that call nothing.
    assert {
        "explain_plan",
        "set_pantry_level",
        "pantry_query",
        "add_extra_item",
        "set_slot",
        "get_week_context",
        "propose_alternatives",
        NO_TOOL,
    } <= expected
    assert sum(each.tool == NO_TOOL for each in cases) >= 3
    # The planning turn: four steps, in the order of KA-12, each one round.
    chain = [each for each in cases if each.group == PLAN_GROUP]
    assert [each.tool for each in chain] == [
        "get_week_context",
        "propose_alternatives",
        "set_slot",
        "explain_plan",
    ]
    assert [len(each.messages) for each in chain] == [1, 3, 5, 7]
    assert all(each.text == "plan my week" for each in chain)
    assert chain[2].arguments["kind"] == "cook"
    assert chain[2].arguments["rationale"] == NONEMPTY
    assert all(not each.group for each in lists_cases())
    # A refusal in the store's words is answered by another recipe; an
    # uncertain ingredient by a question, and no tool.
    refused = [
        each
        for each in cases
        if each.messages[-1].role == ROLE_TOOL
        and "must not eat" in each.messages[-1].content
    ]
    assert [each.tool for each in refused] == ["set_slot"]
    assert refused[0].arguments["recipe"] not in refused[0].messages[-1].content
    unsure = [
        each
        for each in cases
        if "not sure which ingredient" in each.messages[-1].content
    ]
    assert [each.tool for each in unsure] == [NO_TOOL]


def test_a_label_of_any_text_is_met_by_text_that_is_not_blank() -> None:
    wanted = {"date": "2026-12-07", "kind": "cook", "rationale": NONEMPTY}
    said = {"date": "2026-12-07", "kind": "cook"}
    assert same_arguments(wanted, {**said, "rationale": "Tuesday is quick night"})
    assert not same_arguments(wanted, {**said, "rationale": ""})
    assert not same_arguments(wanted, {**said, "rationale": "  "})
    assert not same_arguments(wanted, {**said, "rationale": 3})
    assert not same_arguments(wanted, said)


def test_the_planning_turn_is_reported_as_rounds_and_steps() -> None:
    chain = [each for each in kitchen_cases() if each.group == PLAN_GROUP]
    answers = [perfect(each) for each in chain]
    # The third step answers in words: one round fewer, and one step wrong.
    answers[2] = Answer(content="Stir-fry on Monday.")
    data = run(FakeRuntime(*BEFORE, *answers), chain)
    assert data["tool_calls"]["groups"] == {
        PLAN_GROUP: {"cases": 4, "right": 3, "rounds": 3}
    }
    assert summary_lines(data)[-1] == "planning turn: 3 rounds, 3 of 4 steps right"
    # A set with no chain has no such line.
    assert (
        run(FakeRuntime(*BEFORE, *(perfect(each) for each in CASES)), CASES)[
            "tool_calls"
        ]["groups"]
        == {}
    )


def test_the_committed_set_covers_the_lists_workflow() -> None:
    cases = lists_cases()
    # Every tool, and none, is expected often enough to mean something.
    for label in (*BY_NAME, NO_TOOL):
        assert sum(each.tool == label for each in cases) >= 3, label

    def lists_given(each: ToolCase) -> bool:
        return any(message.role == ROLE_TOOL for message in each.messages)

    # Asking which lists there are, with nothing known yet.
    assert any(each.tool == "list_lists" and not lists_given(each) for each in cases)
    # The follow-up after a result: managing, creating, and asking on a near miss.
    for label in ("add_item", "remove_item", "read_list", "create_list", NO_TOOL):
        assert any(
            each.tool == label and each.messages[-1].role == ROLE_TOOL for each in cases
        ), label
    # Small talk, and a list to keep that is not named: no result, and no tool.
    assert sum(each.tool == NO_TOOL and not lists_given(each) for each in cases) >= 4
    # No list is managed before the lists are known.
    for each in cases:
        if each.tool not in ("list_lists", NO_TOOL):
            assert lists_given(each), each.text


def test_the_committed_set_is_typed_conversations_that_end_before_the_model() -> None:
    cases = committed()
    for each in cases:
        # The next turn is the model's: the last one is the owner's or a tool's.
        assert each.messages[-1].role in (ROLE_USER, ROLE_TOOL), each.text
        assert each.messages[0].role == ROLE_USER
        # Every tool result answers a call written into the case.
        asked = {call.id for message in each.messages for call in message.tool_calls}
        for message in each.messages:
            if message.role == ROLE_TOOL:
                assert message.tool_call_id in asked, each.text
    for number, each in enumerate(cases):
        assert each.messages not in [other.messages for other in cases[:number]]
    # Text only: no audio, and no path to any (TS-5).
    for line in (checkout_root() / TOOL_CALLS).read_text(encoding="utf-8").splitlines():
        assert {"messages", "tools", "expect"} <= set(json.loads(line))
        assert set(json.loads(line)) <= {"messages", "tools", "expect", "group"}
        assert ".wav" not in line


def test_a_perfect_model_scores_one_on_the_committed_set() -> None:
    cases = committed()
    runtime = FakeRuntime(*BEFORE, *(perfect(each) for each in cases))
    part = run(runtime, cases)["tool_calls"]
    assert (part["right_tool"], part["right_arguments"]) == (1.0, 1.0)
    assert part["argument_validity"] == 1.0
    # The planning turn of a model that follows the labels is four rounds (KA-18).
    assert part["groups"] == {PLAN_GROUP: {"cases": 4, "right": 4, "rounds": 4}}


# --- the loader ---------------------------------------------------------------------

TOOLS_JSON = json.dumps([tool.to_json() for tool in LIST_TOOLS])
TURN = '[{"role": "user", "content": "x"}]'


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("not json", "is not valid JSON"),
        ('{"messages": ' + TURN + "}", "must hold messages, tools and expect, only"),
        (
            '{"messages": [], "tools": ' + TOOLS_JSON + ', "expect": {"tool": "none"}}',
            "has no messages",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "none"}, "group": 3}',
            "group is not a name",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "none"}, "note": "x"}',
            "must hold messages, tools and expect, only",
        ),
        (
            '{"messages": ' + TURN + ', "tools": [], "expect": {"tool": "none"}}',
            "offers no tools",
        ),
        (
            '{"messages": [{"role": "owner", "content": "x"}], "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "none"}}',
            "Message.role 'owner' is not one of",
        ),
        (
            '{"messages": ' + TURN + ', "tools": ' + TOOLS_JSON + ', "expect": "none"}',
            "expect must hold a tool, and its arguments",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "delete_list"}}',
            "expects 'delete_list', which is not a tool it offers",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "add_item", "arguments": {"list": "a"}}}',
            "add_item is missing item",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "none", "arguments": {"list": "a"}}}',
            "expects no tool, and arguments for it",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "read_list", "arguments": []}}',
            "arguments is not an object",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "list_lists", "also": {"tool": "none"}}}',
            "also is not a list of calls",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "list_lists", "also": [{"tool": "read_list"}]}}',
            "read_list is missing list",
        ),
        (
            '{"messages": '
            + TURN
            + ', "tools": '
            + TOOLS_JSON
            + ', "expect": {"tool": "list_lists", "also": [{"tool": "none", "also": []}]}}',
            "also must hold calls, each a tool and its arguments",
        ),
    ],
)
def test_a_line_that_is_not_a_labelled_case_is_refused(
    tmp_path: Path, line: str, why: str
) -> None:
    path = tmp_path / "tool_calls.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(EvalError, match="tool_calls.jsonl line 1") as raised:
        load_tool_cases(path)
    assert why in str(raised.value)


def test_a_set_that_is_missing_or_empty_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EvalError, match="cannot read the tool-call set"):
        load_tool_cases(tmp_path / "none.jsonl")
    empty = tmp_path / "tool_calls.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(EvalError, match="holds no cases"):
        load_tool_cases(empty)
