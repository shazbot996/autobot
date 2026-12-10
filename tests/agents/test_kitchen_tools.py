"""The ten kitchen tools: Mother's door to the kitchen skill (KA-3 to KA-7, KA-13, KA-16).

Each runner is driven on a session's view of a tool context over the fake
kitchen store holding the invented household, with a fixed clock. No model is
asked and nothing leaves the test.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agents.agent_fakes import AGENT_CONFIG_TEXT
from agents.lists_fakes import lists_context
from autobot.agents.response import KIND_TABLE
from autobot.agents.tools.kitchen import week_table
from autobot.agents.tools.registry import ToolError, ToolRunner, build_tools
from autobot.config import KITCHEN_TOOLS, parse_config
from autobot.kitchen import operations
from autobot.kitchen.models import Asker, KitchenError
from autobot.kitchen.operations import KitchenRefused
from kitchen.kitchen_fakes import (
    IMPORT,
    MONDAY,
    FakeClock,
    InMemoryKitchenStore,
    seeded,
)

MAC = "aa:bb:cc:dd:ee:01"
WEEK = MONDAY.isoformat()
TUESDAY, WEDNESDAY, THURSDAY = "2026-12-08", "2026-12-09", "2026-12-10"


class FakeTurn:
    """A kitchen page's turn: what the tools reported through it."""

    def __init__(self) -> None:
        self.slots: list[tuple[date, Any, str]] = []

    def slot(self, on: date, result: Any, refused: str = "") -> None:
        self.slots.append((on, result, refused))


class Rig:
    """The kitchen tools of one session, over the seeded fake store."""

    def __init__(self, tmp_path: Path, *, week: bool = True) -> None:
        self.config = parse_config(tomllib.loads(AGENT_CONFIG_TEXT))
        self.store: InMemoryKitchenStore = seeded()
        self.asker: Asker | None = None
        self.turn: FakeTurn | None = None
        context = lists_context(self.config, tmp_path, kitchen=self.store)
        self.tools: Mapping[str, ToolRunner] = build_tools(
            self.config, context.for_session(lambda: self.asker, lambda: self.turn)
        )
        if week:
            operations.get_or_create_week(self.store, IMPORT, FakeClock(), MONDAY)

    def call(self, tool: str, /, **arguments: Any) -> str:
        return self.tools[tool](arguments)

    def read(self, tool: str, /, **arguments: Any) -> Any:
        return json.loads(self.call(tool, **arguments))

    def lock(self, on: str) -> None:
        operations.lock_slot(
            self.store, IMPORT, FakeClock(), MONDAY, date.fromisoformat(on), True
        )


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# --- the ten answer ---------------------------------------------------------------------


def test_the_reading_tools_answer_small_json(rig: Rig) -> None:
    context = rig.read("get_week_context")
    assert context["start_date"] == WEEK and len(context["slots"]) == 7
    assert context["people"][0]["restrictions"] == ["reflux"]
    assert rig.read("get_week_context", week=WEEK) == context

    found = rig.read("search_recipes", cuisine="Mexican", effort="quick")
    assert [recipe["name"] for recipe in found["recipes"]] == [
        "Cheese quesadillas",
        "Chicken tacos",
    ]
    assert found["recipes"][0]["rating"] == {"up": 0, "down": 0}
    assert [
        r["name"] for r in rig.read("search_recipes", text="SALMON")["recipes"]
    ] == [
        "Grilled salmon tacos",
        "Lemon salmon with rice",
    ]
    assert len(rig.read("search_recipes")["recipes"]) == 10
    assert [
        r["name"] for r in rig.read("search_recipes", source="experiment")["recipes"]
    ] == ["Baked potato bar"]

    offered = rig.read("propose_alternatives", date=TUESDAY, n=2)
    assert offered["date"] == TUESDAY and offered["reason"] == ""
    assert len(offered["alternatives"]) == 2
    assert len(rig.read("propose_alternatives", date=TUESDAY)["alternatives"]) == 3

    plan = rig.read("explain_plan")
    assert plan["status"] == "draft" and plan["slots"][1]["date"] == TUESDAY


def test_the_pantry_is_answered_with_its_age(rig: Rig) -> None:
    # The clock is 2026-12-08; rice was last seen on the 5th, by Marta.
    assert rig.read("pantry_query", ingredient="white rice") == {
        "ingredient": "rice",
        "level": "1/4",
        "age_days": 3,
        "person": "Marta",
    }
    assert rig.read("pantry_query", ingredient="garlic powder") == {
        "ingredient": "garlic powder",
        "tracked": False,
    }
    assert rig.read("pantry_query", ingredient="spinach") == {
        "ingredient": "spinach",
        "tracked": False,
    }
    assert rig.read("pantry_query") == {
        "below_target": [{"ingredient": "rice", "level": "1/4", "age_days": 3}]
    }
    with pytest.raises(KitchenRefused, match="not sure which ingredient 'garlic s' is"):
        rig.call("pantry_query", ingredient="garlic s")


def test_the_writing_tools_answer_one_short_line(rig: Rig) -> None:
    assert (
        rig.call(
            "set_slot",
            date=TUESDAY,
            kind="cook",
            recipe="cheese quesadillas",
            rationale="quick night",
        )
        == "Tuesday: Cheese quesadillas, 2 servings"
    )
    assert rig.call("set_slot", date=THURSDAY, kind="eat_out") == "Thursday: eating out"
    assert rig.call("swap_slots", date_a=TUESDAY, date_b=THURSDAY) == (
        "Tuesday: eating out. Thursday: Cheese quesadillas, 2 servings"
    )
    assert rig.call(
        "set_pantry_level", ingredient="granulated garlic", level="half"
    ) == ("Garlic powder: half")
    assert rig.call("add_extra_item", text="parchment  paper") == (
        "Parchment paper, on the list"
    )
    week = rig.store.read_week(MONDAY)[1]
    assert week is not None and week.extra_items[-1].text == "parchment paper"
    assert (
        rig.call(
            "add_experiment_recipe",
            name="Lemon rice",
            cuisine_tags="comfort; quick",
            effort="quick",
            servings_base=2,
            ingredients="2 cup white rice; 1 lemons; butter",
            steps="Cook the rice; Add lemon and butter",
            trigger_tags="",
        )
        == "Lemon rice, added as an experiment"
    )
    added = next(r for r in rig.store.read_recipes()[1] if r.name == "Lemon rice")
    assert added.source == "experiment" and added.cuisine_tags == ("comfort", "quick")
    assert [(p.ingredient, p.qty, p.unit) for p in added.ingredients] == [
        ("rice", 2.0, "cup"),
        ("lemons", 1.0, ""),
        ("butter", 1.0, ""),
    ]
    assert [step.text for step in added.steps] == [
        "Cook the rice",
        "Add lemon and butter",
    ]


def test_a_week_nobody_opened_is_made_for_the_context_and_the_list(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, week=False)
    with pytest.raises(ToolError, match="there is no week starting 2026-12-07"):
        rig.call("explain_plan")
    with pytest.raises(ToolError, match="there is no week starting 2026-12-07"):
        rig.call("propose_alternatives", date=TUESDAY)
    assert rig.read("get_week_context")["start_date"] == WEEK
    assert rig.read("explain_plan")["start_date"] == WEEK


# --- the arguments ----------------------------------------------------------------------


def test_every_tool_checks_its_arguments_against_its_entry(rig: Rig) -> None:
    assert list(rig.tools)[-10:] == list(KITCHEN_TOOLS)
    for name in KITCHEN_TOOLS:
        with pytest.raises(ToolError, match=f"{name} has no argument named aisle"):
            rig.call(name, aisle="4")
    with pytest.raises(ToolError, match="date is required"):
        rig.call("set_slot", kind="cook")
    with pytest.raises(ToolError, match="kind must be one of: cook, leftovers"):
        rig.call("set_slot", date=TUESDAY, kind="feast")
    with pytest.raises(
        ToolError, match="level must be one of: out, low, 1/4, half, 3/4, full"
    ):
        rig.call("set_pantry_level", ingredient="cumin", level="some")
    with pytest.raises(ToolError, match="n must be a integer"):
        rig.call("propose_alternatives", date=TUESDAY, n="two")
    with pytest.raises(KitchenError, match="date"):
        rig.call("set_slot", date="tuesday", kind="eat_out")


# --- who asked (KA-13) ------------------------------------------------------------------


def test_a_write_carries_the_sessions_tag(rig: Rig) -> None:
    rig.asker = Asker("web", "Tobias", MAC)
    rig.call("set_slot", date=TUESDAY, kind="eat_out")
    line = rig.store.read_journal()[-1]
    assert (line.name, line.source, line.person, line.device) == (
        "set_slot",
        "web",
        "Tobias",
        MAC,
    )
    # A session that names nobody: the household's owner asked (KS-7).
    rig.asker = Asker("display", "", MAC)
    rig.call("set_pantry_level", ingredient="cumin", level="low")
    line = rig.store.read_journal()[-1]
    assert (line.source, line.person, line.device) == ("display", "Marta", MAC)
    assert rig.store.read_pantry()[1][0].observations[-1].source == "display"
    # A face with no session of its own is the room's voice.
    rig.asker = None
    rig.call("set_slot", date=WEDNESDAY, kind="not_home")
    line = rig.store.read_journal()[-1]
    assert (line.source, line.person, line.device) == ("voice", "Marta", "room")


def test_a_list_tool_carries_the_same_tag(rig: Rig) -> None:
    rig.asker = Asker("web", "Tobias", MAC)
    rig.call("add_item", list="shopping", item="string")
    line = rig.store.read_journal()[-1]
    assert (line.name, line.source, line.person, line.device) == (
        "add_extra_item",
        "web",
        "Tobias",
        MAC,
    )


# --- the refusals are the store's own (KA-5) --------------------------------------------


def test_a_refusal_is_the_operations_line_and_writes_nothing(rig: Rig) -> None:
    rig.lock(TUESDAY)
    written = len(rig.store.read_journal())
    with pytest.raises(KitchenRefused) as locked:
        rig.call("set_slot", date=TUESDAY, kind="eat_out")
    assert str(locked.value) == "slot 2026-12-08 is locked"
    with pytest.raises(KitchenRefused) as tagged:
        rig.call("set_slot", date=WEDNESDAY, kind="cook", recipe="Chicken tacos")
    assert str(tagged.value) == (
        "Chicken tacos on 2026-12-09 is tagged reflux, which Marta must not eat"
    )
    with pytest.raises(KitchenRefused) as swapped:
        rig.call("swap_slots", date_a=TUESDAY, date_b=WEDNESDAY)
    assert str(swapped.value) == "slot 2026-12-08 is locked"
    with pytest.raises(KitchenRefused) as unsure:
        rig.call("set_pantry_level", ingredient="garlic s", level="out")
    assert str(unsure.value).startswith(
        "not sure which ingredient 'garlic s' is: garlic"
    ) and str(unsure.value).endswith("?")
    with pytest.raises(KitchenRefused, match="there is already a recipe called"):
        rig.call(
            "add_experiment_recipe",
            name="chicken tacos",
            cuisine_tags="mexican",
            effort="quick",
            servings_base=2,
            ingredients="1 tortillas",
            steps="Fold",
        )
    assert len(rig.store.read_journal()) == written


def test_the_turn_hears_each_slot_and_each_refusal(rig: Rig) -> None:
    rig.lock(TUESDAY)
    rig.turn = FakeTurn()
    rig.call("set_slot", date=WEDNESDAY, kind="cook", recipe="Cheese quesadillas")
    with pytest.raises(KitchenRefused):
        rig.call("set_slot", date=TUESDAY, kind="eat_out")
    rig.call("swap_slots", date_a=WEDNESDAY, date_b=THURSDAY)
    assert [(on.isoformat(), refused) for on, _, refused in rig.turn.slots] == [
        (WEDNESDAY, ""),
        (TUESDAY, "slot 2026-12-08 is locked"),
        (WEDNESDAY, ""),
        (THURSDAY, ""),
    ]
    first = rig.turn.slots[0][1]
    assert (first["date"], first["kind"], first["recipe"]) == (
        WEDNESDAY,
        "cook",
        "Cheese quesadillas",
    )
    assert rig.turn.slots[1][1] is None
    assert rig.turn.slots[3][1]["recipe"] == "Cheese quesadillas"


# --- what a result holds (KA-4, KA-7) ---------------------------------------------------


def test_no_result_holds_a_journal_a_path_a_version_or_an_address(rig: Rig) -> None:
    rig.asker = Asker("web", "Tobias", MAC)
    results = [
        rig.call("get_week_context"),
        rig.call("search_recipes"),
        rig.call("propose_alternatives", date=TUESDAY),
        rig.call("set_slot", date=TUESDAY, kind="cook", recipe="Mushroom omelette"),
        rig.call("swap_slots", date_a=TUESDAY, date_b=WEDNESDAY),
        rig.call("add_extra_item", text="string"),
        rig.call("set_pantry_level", ingredient="cumin", level="out"),
        rig.call("pantry_query"),
        rig.call("pantry_query", ingredient="cumin"),
        rig.call("explain_plan"),
    ]
    for tool, refused in (
        ("set_slot", {"date": TUESDAY, "kind": "cook", "recipe": "Chicken tacos"}),
        ("set_pantry_level", {"ingredient": "garlic s", "level": "out"}),
    ):
        with pytest.raises(KitchenError) as caught:
            rig.call(tool, **refused)
        results.append(str(caught.value))
    for result in results:
        assert "\n" not in result
        for word in ("journal", ".json", "version", MAC, '"room"'):
            assert word not in result, (word, result)


def test_the_context_fits_a_quarter_of_the_models_window(rig: Rig) -> None:
    result = rig.call("get_week_context")
    assert len(result) <= rig.config.server.llm_context
    assert json.loads(result)["goals"]["notes"] == ""


# --- the week's table (KA-16) -----------------------------------------------------------


def test_a_week_is_shown_as_a_table_of_seven_nights(rig: Rig) -> None:
    rig.call(
        "set_slot",
        date=TUESDAY,
        kind="cook",
        recipe="Mushroom omelette",
        rationale="quick night",
    )
    rig.call("set_slot", date=WEDNESDAY, kind="eat_out")
    rig.lock(TUESDAY)
    for name in ("explain_plan", "get_week_context"):
        table = week_table(rig.call(name))
        assert table is not None and table.kind == KIND_TABLE, name
        assert table.columns == ("Day", "Dinner", "Who", "Note")
        assert table.caption == "week of 2026-12-07 (draft)"
        assert len(table.rows) == 7
        assert table.rows[0] == ("Monday", "Nothing planned", "Marta, Tobias", "")
        assert table.rows[1] == (
            "Tuesday",
            "Mushroom omelette",
            "Marta, Tobias",
            "* quick night; Marta dislikes mushrooms",
        )
        assert table.rows[2][:2] == ("Wednesday", "Eating out")
    assert week_table("Tuesday: tacos, 4 servings") is None
    assert week_table(rig.call("search_recipes")) is None
    assert week_table('{"slots": [{"date": "soon"}]}') is None
