"""The lists skill on fakes: the five operations, the shopping list and the rate (TK-5 to TK-11).

The lists are a `FakeListStore`, the kitchen is its in-memory store seeded
with the invented household, and the clock is fixed on a Tuesday of the week
that starts on `MONDAY`. Nothing reaches a network or the owner's kitchen.
"""

from __future__ import annotations

import json
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agents.agent_fakes import AGENT_CONFIG_TEXT
from agents.lists_fakes import NOW, FakeListStore, WallClock, lists_context
from autobot.agents.lists_skill import (
    CALLS_FILE,
    NO_BUCKET,
    ListsSkill,
    week_start_on_or_before,
)
from autobot.agents.lists_store import ListError, NoSuchList
from autobot.agents.tools.registry import ToolContext
from autobot.config import Config, parse_config
from autobot.kitchen.models import Asker
from autobot.kitchen.views import load_kitchen, shopping_list
from kitchen.kitchen_fakes import MONDAY, InMemoryKitchenStore, seeded

LIMITED = """
[[skills]]
name = "lists"
minute_limit = 10
daily_limit = 12
"""


def config_of(extra: str = "") -> Config:
    return parse_config(tomllib.loads(AGENT_CONFIG_TEXT + extra))


class Bench:
    """One skill on fakes, with what it was made from."""

    def __init__(self, tmp_path: Path, extra: str = "") -> None:
        self.store = FakeListStore()
        self.kitchen: InMemoryKitchenStore = seeded()
        self.clock = WallClock()
        self.context: ToolContext = lists_context(
            config_of(extra),
            tmp_path,
            store=self.store,
            kitchen=self.kitchen,
            clock=self.clock,
        )
        self.skill: ListsSkill = self.context.lists()


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def refused(call: object) -> str:
    """The one line a call that must refuse raises."""
    assert callable(call)
    with pytest.raises(ListError) as caught:
        call()
    line = str(caught.value)
    assert line and "\n" not in line
    return line


# --- the lists in the store ----------------------------------------------------------


def test_the_five_operations_on_a_list(bench: Bench) -> None:
    skill = bench.skill
    assert skill.create_list("Camping") == "Made the camping list."
    assert skill.add_item("camping", "tent") == "Added tent to the camping list."
    assert skill.add_item("the Camping List", "Stove.") == (
        "Added Stove to the camping list."
    )
    assert json.loads(skill.read_list("camping")) == {
        "list": "camping",
        "items": ["tent", "Stove"],
    }
    assert json.loads(skill.list_lists()) == {"lists": ["shopping", "Camping"]}
    assert skill.remove_item("camping", "TENT") == (
        "Removed TENT from the camping list."
    )
    assert bench.store.lists["camping"] == ("Camping", ["Stove"])


def test_the_shopping_list_and_shopping_are_one_key(bench: Bench) -> None:
    bench.skill.add_item("the Shopping List", "milk")
    bench.skill.add_item("shopping", "eggs")
    assert json.loads(bench.skill.read_list("Shopping list")) == {
        "list": "shopping",
        "items": ["milk", "eggs"],
    }
    # Neither went to the store of the other lists.
    assert bench.store.calls == []


def test_create_list_twice_says_it_already_exists(bench: Bench) -> None:
    bench.skill.create_list("camping")
    assert "already exists" in refused(
        lambda: bench.skill.create_list("the Camping list")
    )
    assert list(bench.store.lists) == ["camping"]


def test_add_item_to_an_unmade_list_is_refused(bench: Bench) -> None:
    with pytest.raises(NoSuchList) as caught:
        bench.skill.add_item("camping", "tent")
    assert str(caught.value) == "there is no camping list"
    assert bench.store.lists == {}
    assert (
        refused(lambda: bench.skill.read_list("camping")) == "there is no camping list"
    )
    assert refused(lambda: bench.skill.remove_item("camping", "tent")) == (
        "there is no camping list"
    )


def test_milk_removes_milk_and_an_absent_item_is_said_not_refused(bench: Bench) -> None:
    bench.skill.create_list("errands")
    bench.skill.add_item("errands", "milk")
    assert bench.skill.remove_item("errands", "Milk") == (
        "Removed Milk from the errands list."
    )
    assert bench.skill.remove_item("errands", "Milk") == (
        "Milk was not on the errands list."
    )
    assert bench.store.lists["errands"][1] == []


def test_a_name_or_an_item_with_no_words_is_refused(bench: Bench) -> None:
    assert refused(lambda: bench.skill.create_list("the list")) == "a list needs a name"
    assert refused(lambda: bench.skill.add_item("  ", "milk")) == "a list needs a name"
    assert refused(lambda: bench.skill.add_item("shopping", " . ")) == (
        "an item needs its words"
    )
    assert bench.store.calls == []


# --- the shopping list (TK-7) --------------------------------------------------------


def test_shopping_is_always_listed_and_never_a_list_of_the_store(bench: Bench) -> None:
    assert json.loads(bench.skill.list_lists()) == {"lists": ["shopping"]}
    # An object by that name in the bucket is never listed: there is one shopping list.
    bench.store.lists["shopping"] = ("Shopping", ["stale"])
    bench.store.lists["camping"] = ("camping", [])
    assert json.loads(bench.skill.list_lists()) == {"lists": ["shopping", "camping"]}
    assert refused(lambda: bench.skill.create_list("Shopping")) == (
        "the shopping list already exists"
    )
    assert json.loads(bench.skill.read_list("shopping"))["items"] == []


def test_add_item_puts_an_extra_item_in_the_current_week_and_remove_takes_it_out(
    bench: Bench,
) -> None:
    kitchen = bench.kitchen
    lines = len(kitchen.journal)
    assert kitchen.list_weeks() == ()

    assert bench.skill.add_item("shopping", "parchment paper") == (
        "Added parchment paper to the shopping list."
    )

    # The clock is a Tuesday: the current week is the one that Monday starts.
    assert kitchen.list_weeks() == (MONDAY,)
    week = kitchen.read_week(MONDAY)[1]
    assert week is not None
    assert [item.text for item in week.extra_items] == ["parchment paper"]
    listed = shopping_list(load_kitchen(kitchen), week)
    assert "parchment paper" in [line.name for line in listed.delivery]
    # The week was made on this first add, then the item added: a line each.
    journal = kitchen.read_journal()
    assert [line.name for line in journal[lines:]] == [
        "get_or_create_week",
        "add_extra_item",
    ]
    added = journal[-1]
    # A tool's write is journalled as the agent's, for the household's owner (KS-4).
    assert (added.source, added.person, added.device) == ("agent", "Marta", "room")

    bench.skill.add_item("shopping", "foil")
    assert [line.name for line in kitchen.read_journal()[lines + 2 :]] == [
        "add_extra_item"
    ]

    before = len(kitchen.journal)
    assert bench.skill.remove_item("shopping", "Parchment Paper") == (
        "Removed Parchment Paper from the shopping list."
    )
    assert [line.name for line in kitchen.read_journal()[before:]] == [
        "remove_extra_item"
    ]
    assert json.loads(bench.skill.read_list("shopping"))["items"] == ["foil"]

    assert bench.skill.remove_item("shopping", "parchment paper") == (
        "parchment paper was not on the shopping list."
    )
    assert len(kitchen.journal) == before + 1


def test_reading_the_shopping_list_never_writes(bench: Bench) -> None:
    writes = bench.kitchen.writes
    assert json.loads(bench.skill.read_list("the shopping list")) == {
        "list": "shopping",
        "items": [],
    }
    assert bench.skill.remove_item("shopping", "milk") == (
        "milk was not on the shopping list."
    )
    assert bench.kitchen.writes == writes
    assert bench.kitchen.list_weeks() == ()


def test_the_keyword_door_is_journalled_as_voice_in_its_own_session(
    bench: Bench,
) -> None:
    door = bench.skill.as_asker(Asker(source="voice", person="Tobias", device="room"))
    door.add_item("shopping", "milk")
    line = bench.kitchen.read_journal()[-1]
    assert (line.source, line.person, line.device) == ("voice", "Tobias", "room")
    # The same skill behind both doors: the tool's side reads what the voice added.
    assert json.loads(bench.skill.read_list("shopping"))["items"] == ["milk"]


def test_the_current_week_is_the_newest_week_start_on_or_before_today() -> None:
    assert week_start_on_or_before(MONDAY, "mon") == MONDAY
    assert week_start_on_or_before(MONDAY + timedelta(days=6), "mon") == MONDAY
    assert week_start_on_or_before(MONDAY + timedelta(days=7), "mon") == (
        MONDAY + timedelta(days=7)
    )
    assert week_start_on_or_before(MONDAY, "sun") == MONDAY - timedelta(days=1)


def test_today_is_taken_in_the_households_timezone(bench: Bench) -> None:
    # 03:00 UTC on Monday the 14th is still Sunday evening in Chicago.
    bench.clock.now = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)
    bench.skill.add_item("shopping", "milk")
    assert bench.kitchen.list_weeks() == (MONDAY,)


def test_with_no_household_the_shopping_list_says_so(tmp_path: Path) -> None:
    context = lists_context(config_of(), tmp_path, kitchen=InMemoryKitchenStore())
    line = refused(lambda: context.lists().add_item("shopping", "milk"))
    assert line == "the kitchen has no household yet, so there is no shopping list"


# --- the rate (TK-11) ----------------------------------------------------------------


def test_the_eleventh_call_in_a_minute_is_refused_and_never_reaches_the_store(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, LIMITED)
    bench.skill.create_list("errands")
    for number in range(9):
        bench.skill.add_item("errands", f"thing {number}")
    assert len(bench.store.calls) == 10

    line = refused(lambda: bench.skill.add_item("errands", "one too many"))

    assert line.startswith("the lists skill's minute limit of 10 calls is reached")
    assert len(bench.store.calls) == 10
    assert len(bench.store.lists["errands"][1]) == 9
    # The moments are kept under run/, in the skill's own file.
    calls = json.loads((tmp_path / CALLS_FILE).read_text(encoding="utf-8"))
    assert len(calls["calls"]) == 10

    # A shopping call is not counted: it never leaves the NUC.
    assert bench.skill.add_item("shopping", "milk").startswith("Added milk")

    # A minute on, the minute limit has cleared, and the daily one is two calls off.
    bench.clock.now = NOW + timedelta(seconds=61)
    bench.skill.add_item("errands", "eleventh")
    bench.skill.read_list("errands")
    line = refused(lambda: bench.skill.list_lists())
    assert line.startswith("the lists skill's daily limit of 12 calls is reached")


def test_one_count_serves_both_doors(tmp_path: Path) -> None:
    bench = Bench(tmp_path, LIMITED)
    door = bench.skill.as_asker(Asker(source="voice", device="room"))
    bench.skill.create_list("errands")
    for number in range(9):
        (door if number % 2 else bench.skill).add_item("errands", f"thing {number}")
    refused(lambda: door.read_list("errands"))
    refused(lambda: bench.skill.read_list("errands"))


# --- no bucket (TK-9) ----------------------------------------------------------------


def test_with_no_bucket_only_the_shopping_list_works(tmp_path: Path) -> None:
    context = ToolContext(
        config=config_of(),
        repo=tmp_path,
        wall_clock=WallClock(),
        kitchen=seeded,
    )
    skill = context.lists()
    assert json.loads(skill.list_lists()) == {"lists": ["shopping"]}
    for call in (
        lambda: skill.create_list("camping"),
        lambda: skill.add_item("camping", "tent"),
        lambda: skill.remove_item("camping", "tent"),
        lambda: skill.read_list("camping"),
    ):
        assert refused(call) == NO_BUCKET
    assert not (tmp_path / CALLS_FILE).exists()
