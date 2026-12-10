"""The `kitchen` agent on the rig: fixed sentences, no model (KA-9, KA-10, KA-13 to KA-15).

The store is the kitchen's in-memory fake holding the invented household,
behind `Seams.kitchen`, with the wall clock fixed on a Tuesday. The models
are fakes that must record no call, and the only voice is the rig's (KA-19).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from agents.agent_fakes import AgentRig, FakeModel, fake_models
from autobot.agents.kitchen import (
    FORMS,
    NO_WORDS,
    NOT_GIVEN,
    NOT_WRITTEN,
    YES_WORDS,
    Ask,
    KitchenAgent,
    parse,
    resolve_day,
)
from autobot.agents.registry import AGENTS
from autobot.agents.response import KIND_TEXT, Response
from autobot.config import AGENT_KITCHEN, PERSONA_REFLEX
from autobot.kitchen import operations
from autobot.kitchen.models import Household
from autobot.routing import match_route
from autobot.tui.face import Seams
from kitchen.kitchen_fakes import IMPORT, MONDAY, FakeClock, seeded

# A Tuesday, at noon in the invented household's Chicago.
NOW = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
TUESDAY = date(2026, 12, 8)
FRAME = 0.05


class Bench:
    """The rig with the kitchen store behind `Seams.kitchen`."""

    def __init__(self, tmp_path: Path) -> None:
        self.local, self.gemini = FakeModel(), FakeModel()
        self.store = seeded()
        store = self.store
        seams = Seams(
            wall_clock=lambda: NOW,
            models=fake_models(gemini=self.gemini, local=self.local),
            kitchen=lambda: store,
        )
        self.rig = AgentRig(tmp_path, seams=seams)
        self.shown: list[Response] = []
        self.rig.face.show = (  # type: ignore[method-assign]
            lambda response, definition=None: self.shown.append(response)
        )

    def start(self, sentence: str) -> KitchenAgent:
        agent = self.rig.run(AGENT_KITCHEN, sentence)
        assert isinstance(agent, KitchenAgent)
        return agent

    def say(self, sentence: str) -> list[str]:
        """Run the agent on `sentence` to its end; what it said aloud."""
        before = len(self.rig.voice.said)
        self.rig.finish(self.start(sentence))
        return self.rig.voice.said[before:]

    def week(self) -> None:
        operations.get_or_create_week(self.store, IMPORT, FakeClock(), MONDAY)

    def no_model_was_asked(self) -> bool:
        return not (
            self.local.calls
            or self.local.chats
            or self.gemini.calls
            or self.gemini.chats
        )

    def cumin(self) -> list[str | int]:
        pantry = self.store.read_pantry()[1]
        item = next(item for item in pantry if item.ingredient == "cumin")
        return [observation.level for observation in item.observations]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


# --- the forms (KA-10) ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "ask"),
    [
        ("what's for dinner", Ask("tonight")),
        ("What is for dinner tonight?", Ask("tonight")),
        ("what are we having", Ask("tonight")),
        ("we're out of cumin", Ask("observe", "cumin", "out")),
        ("autobot, pantry, we're out of cumin", Ask("observe", "cumin", "out")),
        ("Autobot, we're out of cumin.", Ask("observe", "cumin", "out")),
        ("we are low on the olive oil", Ask("observe", "olive oil", "low")),
        ("halfway through the rice", Ask("observe", "rice", "half")),
        ("how much rice do we have", Ask("query", "rice")),
        ("how many eggs do we have?", Ask("query", "eggs")),
        ("what are we low on", Ask("low")),
        ("add parchment paper to the list", Ask("add", "parchment paper")),
        ("we're eating out friday", Ask("eat_out", day="friday")),
        ("kitchen, we're eating out on Friday", Ask("eat_out", day="friday")),
        ("undo that", Ask("undo")),
    ],
)
def test_the_fixed_sentences(said: str, ask: Ask) -> None:
    assert parse(said) == ask


@pytest.mark.parametrize(
    "said", ["dinner", "pantry", "sing me a recipe", "plan my week", "what is low"]
)
def test_a_sentence_that_fits_no_form_is_not_guessed(said: str) -> None:
    assert parse(said) is None


def test_a_day_is_a_date_of_this_week_or_nothing() -> None:
    household = Household(
        name="H",
        timezone="America/Chicago",
        week_start="mon",
        produce_source="",
        owner="M",
    )
    for word, day in (
        ("tonight", 8),
        ("tomorrow", 9),
        ("monday", 7),
        ("on Friday", 11),
        ("this sunday", 13),
        ("2026-12-10", 10),
    ):
        assert resolve_day(word, household, TUESDAY) == date(2026, 12, day), word
    for word in ("next month", "2026-12-14", "someday", ""):
        assert resolve_day(word, household, TUESDAY) is None, word
    # The last night of a week has no tomorrow in it.
    assert resolve_day("tomorrow", household, date(2026, 12, 13)) is None


def test_the_three_commands_route_to_the_agent(bench: Bench) -> None:
    config = bench.rig.config
    for said in (
        "what's for dinner",
        "pantry, we're out of cumin",
        "kitchen, undo that",
    ):
        found = match_route(said, config.routes)
        assert found is not None and found.route.agent == AGENT_KITCHEN, said
    built = AGENTS[AGENT_KITCHEN]
    assert not built.uses_model and not built.sends_requests
    definition = config.agent(AGENT_KITCHEN)
    assert definition.model == "none" and definition.voice == PERSONA_REFLEX


@pytest.mark.parametrize("sentence", ["sing me a recipe", "dinner"])
def test_a_sentence_it_does_not_know_says_the_forms(
    bench: Bench, sentence: str
) -> None:
    assert " ".join(bench.say(sentence)) == " ".join(FORMS.split())
    assert bench.store.read_journal()[-1].name == "import_seed"
    assert bench.no_model_was_asked()


# --- the pantry (KA-13) -----------------------------------------------------------------


def test_out_of_cumin_is_written_as_the_voice_of_the_room(bench: Bench) -> None:
    assert bench.say("we're out of cumin") == ["Cumin: out."]
    assert bench.cumin() == ["half", "out"]
    line = bench.store.read_journal()[-1]
    assert (line.name, line.source, line.device, line.person) == (
        "observe_pantry",
        "voice",
        "room",
        "Marta",
    )
    assert bench.no_model_was_asked()
    # Every line is autobot's own voice, the reflex persona's (MO-7).
    reflex = bench.rig.config.voices.voice(PERSONA_REFLEX)
    assert {voice for _, voice in bench.rig.voice.voices} == {reflex}


def test_a_level_is_said_with_its_date(bench: Bench) -> None:
    assert bench.say("how much rice do we have") == [
        "About a quarter, as of December 5."
    ]
    assert bench.rig.detail[:2] == ["Rice: 1/4", "3 days ago, said by Marta"]
    assert bench.say("how many eggs do we have") == ["12, as of December 6."]
    assert bench.say("how much garlic powder do we have") == ["Never tracked."]
    assert bench.say("what are we low on") == ["Low on rice."]
    bench.say("we're low on cumin")
    assert bench.say("what are we low on") == ["Low on cumin and rice."]
    assert bench.no_model_was_asked()


def test_undo_takes_back_the_sessions_last_write_and_only_once(bench: Bench) -> None:
    bench.say("we're out of cumin")
    assert bench.say("undo that") == ["Undone: the level of cumin."]
    assert bench.cumin() == ["half"]
    assert bench.say("undo that") == ["Nothing to undo."]


# --- the week ---------------------------------------------------------------------------


def test_whats_for_dinner_says_tonight_and_shows_it_as_text(bench: Bench) -> None:
    assert bench.say("what's for dinner") == ["Nothing planned yet."]
    bench.week()
    operations.set_slot(
        bench.store,
        IMPORT,
        FakeClock(),
        MONDAY,
        TUESDAY,
        "cook",
        "Chicken and rice soup",
        "soup night",
    )
    assert bench.say("what's for dinner") == ["Chicken and rice soup tonight."]
    lines = (
        "Chicken and rice soup",
        "For Marta and Tobias, 2 servings",
        "soup night",
    )
    (item,) = bench.shown[-1].content
    assert (item.kind, item.lines) == (KIND_TEXT, lines)
    assert tuple(bench.rig.detail[:3]) == lines
    assert bench.no_model_was_asked()


def test_eating_out_writes_the_night_or_says_the_stores_refusal(bench: Bench) -> None:
    assert bench.say("we're eating out friday") == ["Friday: eating out."]
    week = bench.store.read_week(MONDAY)[1]
    assert week is not None and week.slots[4].kind == "eat_out"
    assert bench.store.read_journal()[-1].source == "voice"
    assert bench.say("what's for dinner") == ["Nothing planned yet."]
    operations.lock_slot(bench.store, IMPORT, FakeClock(), MONDAY, TUESDAY, True)
    assert bench.say("we're eating out tuesday") == ["Slot 2026-12-08 is locked."]
    written = len(bench.store.read_journal())
    assert bench.say("we're eating out next month") == ["That's not in this week."]
    assert len(bench.store.read_journal()) == written
    assert bench.say("undo that") == ["Undone: the dinner on 2026-12-11."]


def test_add_to_the_list_lands_on_this_weeks_list(bench: Bench) -> None:
    assert bench.say("kitchen, add parchment paper to the list") == [
        "Parchment paper, on the list."
    ]
    week = bench.store.read_week(MONDAY)[1]
    assert week is not None
    assert [item.text for item in week.extra_items] == ["parchment paper"]


# --- the one question (KA-15) -----------------------------------------------------------


def ask_about_garlic(bench: Bench) -> tuple[KitchenAgent, str]:
    """Say an uncertain name, and run until the question has been spoken."""
    found = operations.match_ingredient(bench.store.read_ingredients()[1], "garlic s")
    assert found.ingredient is None
    closest = found.candidates[0].ingredient.canonical_name
    agent = bench.start("we're out of garlic s")
    bench.rig.frames(1.0)
    assert bench.rig.voice.said == [f"{closest.capitalize()}?"]
    assert not agent.done
    return agent, closest


def levels(bench: Bench, ingredient: str) -> list[str | int]:
    for item in bench.store.read_pantry()[1]:
        if item.ingredient == ingredient:
            return [observation.level for observation in item.observations]
    return []


def test_an_uncertain_ingredient_is_asked_once_and_written_on_a_yes(
    bench: Bench,
) -> None:
    agent, closest = ask_about_garlic(bench)
    written = len(bench.store.read_journal())
    assert levels(bench, closest) == []
    bench.rig.hear("Yes.")
    bench.rig.finish(agent)
    assert bench.rig.voice.said[1:] == [f"{closest.capitalize()}: out."]
    assert levels(bench, closest) == ["out"]
    assert len(bench.store.read_journal()) == written + 1
    assert bench.no_model_was_asked()
    assert "yes" in YES_WORDS and "no" in NO_WORDS


@pytest.mark.parametrize("heard", ["no", "Nope.", "the other one"])
def test_anything_but_a_yes_writes_nothing(bench: Bench, heard: str) -> None:
    agent, _ = ask_about_garlic(bench)
    written = len(bench.store.read_journal())
    bench.rig.hear(heard)
    bench.rig.finish(agent)
    assert bench.rig.voice.said[1:] == [NOT_WRITTEN]
    assert len(bench.store.read_journal()) == written


def test_silence_for_the_idle_wait_writes_nothing(bench: Bench) -> None:
    agent, closest = ask_about_garlic(bench)
    idle = bench.rig.config.session.idle_seconds
    bench.rig.frames(idle - 1.5)
    assert not agent.done and len(bench.rig.voice.said) == 1
    bench.rig.finish(agent)
    assert bench.rig.voice.said[1:] == [NOT_WRITTEN]
    assert levels(bench, closest) == []


def test_a_cancel_while_it_waits_says_and_writes_nothing(bench: Bench) -> None:
    agent, closest = ask_about_garlic(bench)
    agent.cancel()
    bench.rig.frames(1.0)
    assert agent.done and len(bench.rig.voice.said) == 1
    assert levels(bench, closest) == []


def test_without_the_store_it_says_so_as_trouble(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path, seams=Seams())
    agent = rig.run(AGENT_KITCHEN, "we're out of cumin")
    assert agent.done and rig.troubles == [NOT_GIVEN]
    assert rig.voice.said == []
