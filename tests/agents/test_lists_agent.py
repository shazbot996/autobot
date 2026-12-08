"""The `lists` agent on the rig: fixed sentences, no model (TK-12).

The skill is on a `FakeListStore` and the kitchen's in-memory store. The
models are fakes that must record no call.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.agent_fakes import AgentRig, FakeModel, fake_models
from agents.lists_fakes import FakeListStore, lists_context
from autobot.agents.lists_agent import (
    FORMS,
    NOT_GIVEN,
    Ask,
    ListsAgent,
    parse,
)
from autobot.agents.registry import AGENTS
from autobot.agents.tools.registry import ToolContext
from autobot.config import AGENT_LISTS
from autobot.routing import match_route
from autobot.tui.face import Seams
from kitchen.kitchen_fakes import MONDAY, seeded


class Bench:
    """The rig with the lists skill behind `Seams.lists`."""

    def __init__(self, tmp_path: Path) -> None:
        self.local, self.gemini = FakeModel(), FakeModel()
        self.store = FakeListStore()
        self.kitchen = seeded()
        seams = Seams(models=fake_models(gemini=self.gemini, local=self.local))
        self.rig = AgentRig(tmp_path, seams=seams)
        self.context: ToolContext = lists_context(
            self.rig.config, tmp_path, store=self.store, kitchen=self.kitchen
        )
        seams.lists = self.context.lists

    def say(self, sentence: str) -> list[str]:
        """Run the agent on `sentence` to its end; what it said aloud."""
        before = len(self.rig.voice.said)
        agent = self.rig.run(AGENT_LISTS, sentence)
        assert isinstance(agent, ListsAgent)
        self.rig.finish(agent)
        return self.rig.voice.said[before:]

    def no_model_was_asked(self) -> bool:
        return not (
            self.local.calls
            or self.local.chats
            or self.gemini.calls
            or self.gemini.chats
        )


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.mark.parametrize(
    ("said", "ask"),
    [
        ("add milk to the shopping list", Ask("add_item", "shopping", "milk")),
        ("Autobot, add eggs to the camping list.", Ask("add_item", "camping", "eggs")),
        ("add oat milk to the list", Ask("add_item", "shopping", "oat milk")),
        ("remove milk from the list", Ask("remove_item", "shopping", "milk")),
        ("take eggs off the shopping list", Ask("remove_item", "shopping", "eggs")),
        ("read me the camping list", Ask("read_list", "camping", "")),
        ("read the list", Ask("read_list", "shopping", "")),
        ("what lists do I have", Ask("list_lists", "", "")),
        ("make a list called camping", Ask("create_list", "camping", "")),
        ("new list hardware store", Ask("create_list", "hardware store", "")),
    ],
)
def test_the_fixed_sentences(said: str, ask: Ask) -> None:
    assert parse(said) == ask


@pytest.mark.parametrize(
    "said", ["lists", "list", "sing me a list", "the list of kings"]
)
def test_a_sentence_that_fits_no_form_is_not_guessed(said: str) -> None:
    assert parse(said) is None


def test_the_two_commands_route_to_the_agent(bench: Bench) -> None:
    config = bench.rig.config
    for said in ("add milk to the shopping list", "what lists do I have"):
        found = match_route(said, config.routes)
        assert found is not None and found.route.agent == AGENT_LISTS, said
    built = AGENTS[AGENT_LISTS]
    assert not built.uses_model and built.sends_requests


def test_add_milk_to_the_shopping_list_goes_to_the_kitchen(bench: Bench) -> None:
    assert bench.say("add milk to the shopping list") == [
        "Added milk to the shopping list."
    ]
    kitchen = bench.kitchen
    week = kitchen.read_week(MONDAY)[1]
    assert week is not None and [item.text for item in week.extra_items] == ["milk"]
    # The voice asked, on the room's microphone.
    assert kitchen.read_journal()[-1].source == "voice"
    assert bench.store.calls == []
    assert bench.no_model_was_asked()


def test_reading_a_list_says_the_count_and_shows_the_items(bench: Bench) -> None:
    bench.store.create("camping")
    for item in ("tent", "stove", "lantern"):
        bench.store.add("camping", item)
    assert bench.say("read the camping list") == ["The camping list has 3 items."]
    assert bench.rig.detail[:3] == ["tent", "stove", "lantern"]
    assert bench.no_model_was_asked()


def test_a_list_of_one_and_an_empty_one(bench: Bench) -> None:
    assert bench.say("read the list") == ["The shopping list is empty."]
    bench.say("add milk to the list")
    assert bench.say("read me the shopping list") == [
        "The shopping list has one item: milk."
    ]


def test_what_lists_names_them(bench: Bench) -> None:
    bench.store.create("camping")
    assert bench.say("what lists do I have") == ["Your lists are shopping and camping."]
    assert bench.rig.detail[:2] == ["shopping", "camping"]


def test_an_unmade_list_is_said_and_never_made(bench: Bench) -> None:
    said = bench.say("add nails to the hardware list")
    assert said == [
        'There is no hardware list. Say "make a list called hardware" to make it.'
    ]
    assert bench.store.lists == {}
    assert bench.say("make a list called hardware") == ["Made the hardware list."]
    assert bench.say("add nails to the hardware list") == [
        "Added nails to the hardware list."
    ]
    assert bench.say("remove screws from the hardware list") == [
        "screws was not on the hardware list."
    ]
    assert json.dumps(bench.store.lists["hardware"][1]) == '["nails"]'
    assert bench.no_model_was_asked()


def test_a_sentence_it_does_not_know_says_the_forms(bench: Bench) -> None:
    said = bench.say("lists")
    assert " ".join(said) == " ".join(FORMS.split())
    assert bench.store.calls == [] and bench.no_model_was_asked()


def test_a_refusal_is_said_as_one_sentence(bench: Bench) -> None:
    bench.say("make a list called camping")
    assert bench.say("make a list called camping") == [
        "The camping list already exists."
    ]


def test_without_the_skill_it_says_so_as_trouble(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path, seams=Seams())
    agent = rig.run(AGENT_LISTS, "add milk to the list")
    assert agent.done and rig.troubles == [NOT_GIVEN]
    assert rig.voice.said == []
