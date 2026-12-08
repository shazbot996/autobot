"""The kitchen's operations, on the fake store: every refusal and every write (KS-16 to KS-22).

The household is the committed invented one. In the week of `MONDAY` Marta
(restriction `reflux`, dislikes mushrooms) and Tobias (dislikes cilantro) eat
at home and Ines is away; in the week after, Tobias is away too.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest

from autobot.kitchen import operations as ops
from autobot.kitchen.models import (
    Goals,
    Household,
    Ingredient,
    KitchenError,
    PantryItem,
    Person,
    PresenceRule,
    Recipe,
    RecipeIngredient,
)
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.store import VersionConflict
from autobot.kitchen.views import attendance, load_kitchen, shopping_list
from kitchen.kitchen_fakes import (
    IMPORT,
    MONDAY,
    PHONE,
    ROOM,
    FakeClock,
    InMemoryKitchenStore,
    seed_object,
    seeded,
)

TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
NEXT_MONDAY = MONDAY + timedelta(days=7)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(clock: FakeClock) -> InMemoryKitchenStore:
    """The seeded store with a draft week starting `MONDAY`."""
    store = seeded(clock)
    ops.get_or_create_week(store, ROOM, clock, MONDAY)
    return store


def refused(store: InMemoryKitchenStore, call: Callable[[], Any]) -> str:
    """Run a call that must refuse; its one line, once nothing was written."""
    writes, lines = store.writes, len(store.journal)
    with pytest.raises(KitchenRefused) as caught:
        call()
    assert store.writes == writes
    assert len(store.journal) == lines
    message = str(caught.value)
    assert message and "\n" not in message
    return message


def wrote_one(store: InMemoryKitchenStore, call: Callable[[], Any]) -> Any:
    """Run a call that must make exactly one write and one journal line."""
    writes, lines = store.writes, len(store.journal)
    result = call()
    assert store.writes == writes + 1
    assert len(store.journal) == lines + 1
    return result


# --- the library --------------------------------------------------------------


def test_each_library_operation_makes_one_write_and_one_line(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    wrote_one(store, lambda: ops.upsert_person(store, PHONE, clock, Person("Greta")))
    wrote_one(
        store,
        lambda: ops.upsert_ingredient(
            store, PHONE, clock, Ingredient("leeks", (), "produce")
        ),
    )
    soup = Recipe(
        "Leek soup", "normal", 4, ingredients=(RecipeIngredient("leeks", 3, "count"),)
    )
    wrote_one(store, lambda: ops.upsert_recipe(store, PHONE, clock, soup))
    wrote_one(
        store, lambda: ops.upsert_pantry_item(store, PHONE, clock, PantryItem("leeks"))
    )
    household = store.read_household()[1]
    assert household is not None
    renamed = dataclasses.replace(household, name="The Lindqvists", owner="greta")
    wrote_one(store, lambda: ops.set_household(store, PHONE, clock, renamed))

    assert store.read_people()[0] == 2
    assert store.read_household()[0] == 2
    line = store.read_journal()[-1]
    assert (line.source, line.person, line.device) == ("web", "Marta", PHONE.device)
    assert line.name == "set_household"
    assert line.collection == {"file": "household.json", "version": 2, "key": None}
    assert line.replaced == household.to_json()
    assert line.at == clock()


def test_upsert_replaces_the_document_of_the_same_name_whatever_its_case(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    before = store.read_people()[1]
    ops.upsert_person(
        store, PHONE, clock, Person("MARTA", restrictions=("reflux", "peanuts"))
    )
    after = store.read_people()[1]
    assert len(after) == len(before)
    assert after[0].restrictions == ("reflux", "peanuts")
    line = store.read_journal()[-1]
    assert line.replaced == before[0].to_json()
    assert line.collection["key"] == "MARTA"


def test_cross_references_are_checked(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    household = store.read_household()[1]
    assert household is not None
    nobody = dataclasses.replace(household, owner="Nobody")
    assert "Nobody" in refused(
        store, lambda: ops.set_household(store, PHONE, clock, nobody)
    )

    stew = Recipe(
        "Stew", "normal", 4, ingredients=(RecipeIngredient("turnips", 2, "count"),)
    )
    message = refused(store, lambda: ops.upsert_recipe(store, PHONE, clock, stew))
    assert message == "recipe 'Stew': unknown ingredient 'turnips'"

    message = refused(
        store,
        lambda: ops.upsert_pantry_item(store, PHONE, clock, PantryItem("turnips")),
    )
    assert "turnips" in message

    clash = Ingredient("coriander", ("cilantro",), "produce", True)
    message = refused(store, lambda: ops.upsert_ingredient(store, PHONE, clock, clash))
    assert "cilantro" in message


def test_a_document_that_fails_validation_is_one_line_and_no_write(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    writes = store.writes
    with pytest.raises(KitchenError, match="unknown category 'aisle 9'"):
        ops.upsert_ingredient(store, PHONE, clock, Ingredient("leeks", (), "aisle 9"))
    assert store.writes == writes


def test_add_experiment_recipe_marks_it_and_refuses_a_name_that_exists(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    curry = Recipe(
        "Bean curry",
        "normal",
        4,
        ingredients=(RecipeIngredient("black beans", 2, "can"),),
        trigger_tags=("reflux",),
    )
    added = wrote_one(
        store, lambda: ops.add_experiment_recipe(store, PHONE, clock, curry)
    )
    assert added.source == "experiment"
    assert load_kitchen(store).recipe("bean curry") == added
    assert store.read_journal()[-1].name == "add_experiment_recipe"

    message = refused(
        store,
        lambda: ops.add_experiment_recipe(
            store, PHONE, clock, Recipe("bean CURRY", "quick", 2)
        ),
    )
    assert message == "there is already a recipe called 'bean CURRY'"

    # KS-19: adding it was allowed; planning it meets the same check as any recipe.
    message = refused(
        store,
        lambda: ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "cook", "Bean curry"),
    )
    assert (
        message == "Bean curry on 2026-12-07 is tagged reflux, which Marta must not eat"
    )


# --- the week -----------------------------------------------------------------


def test_get_or_create_week_makes_seven_unlocked_cook_slots(clock: FakeClock) -> None:
    store = seeded(clock)
    week = wrote_one(store, lambda: ops.get_or_create_week(store, ROOM, clock, MONDAY))
    assert week.status == "draft"
    assert [slot.date for slot in week.slots] == [
        MONDAY + timedelta(days=d) for d in range(7)
    ]
    assert all(
        slot.kind == "cook" and slot.recipe is None and not slot.locked
        for slot in week.slots
    )
    assert store.list_weeks() == (MONDAY,)
    line = store.read_journal()[-1]
    assert line.collection == {
        "file": "weeks/2026-12-07.json",
        "version": 1,
        "key": "2026-12-07",
    }
    assert line.replaced is None

    writes = store.writes
    assert ops.get_or_create_week(store, ROOM, clock, MONDAY) == week
    assert store.writes == writes


def test_get_or_create_week_refuses_a_date_off_week_start(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    message = refused(
        store, lambda: ops.get_or_create_week(store, ROOM, clock, TUESDAY)
    )
    assert message == "2026-12-08 is a tue, and a week starts on mon"


def test_a_week_that_does_not_exist_refuses(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    message = refused(
        store,
        lambda: ops.set_slot(store, ROOM, clock, NEXT_MONDAY, NEXT_MONDAY, "eat_out"),
    )
    assert message == "there is no week starting 2026-12-14"


def test_set_slot_writes_the_slot_with_servings_from_attendance(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    week = wrote_one(
        store,
        lambda: ops.set_slot(
            store,
            ROOM,
            clock,
            MONDAY,
            TUESDAY,
            "cook",
            "lemon salmon with rice",
            "fish night",
        ),
    )
    slot = week.slots[1]
    assert (slot.kind, slot.recipe, slot.servings) == (
        "cook",
        "Lemon salmon with rice",
        2,
    )
    assert slot.rationale == "fish night"
    line = store.read_journal()[-1]
    assert line.operation["args"]["date"] == "2026-12-08"
    assert line.replaced["slots"][1]["recipe"] is None

    week = ops.set_slot(store, ROOM, clock, MONDAY, WEDNESDAY, "leftovers", servings=5)
    assert (week.slots[2].kind, week.slots[2].recipe, week.slots[2].servings) == (
        "leftovers",
        None,
        5,
    )


def test_set_slot_refusals(store: InMemoryKitchenStore, clock: FakeClock) -> None:
    def slot(on: date, kind: str, recipe: str | None = None) -> Callable[[], Any]:
        return lambda: ops.set_slot(store, ROOM, clock, MONDAY, on, kind, recipe)

    assert (
        refused(store, slot(MONDAY, "cook"))
        == "slot 2026-12-07: a cook slot needs a recipe"
    )
    assert (
        refused(store, slot(MONDAY, "cook", "Haggis"))
        == "there is no recipe called 'Haggis'"
    )
    assert "takes no recipe" in refused(store, slot(MONDAY, "eat_out", "Chicken tacos"))
    assert "unknown kind 'brunch'" in refused(store, slot(MONDAY, "brunch"))
    assert "is not in the week" in refused(store, slot(NEXT_MONDAY, "eat_out"))
    # KS-17: the recipe, the person and the tag.
    assert (
        refused(store, slot(MONDAY, "cook", "Chicken tacos"))
        == "Chicken tacos on 2026-12-07 is tagged reflux, which Marta must not eat"
    )

    ops.lock_slot(store, ROOM, clock, MONDAY, MONDAY, True)
    assert refused(store, slot(MONDAY, "eat_out")) == "slot 2026-12-07 is locked"


def test_a_restriction_binds_only_the_people_eating_that_night(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_override(store, ROOM, clock, MONDAY, "Marta", TUESDAY, False)
    week = ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "cook", "Chicken tacos")
    assert week.slots[1].recipe == "Chicken tacos"
    assert week.slots[1].servings == 1


def test_a_dislike_is_a_clause_in_the_rationale_only_when_the_person_eats(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    week = ops.set_slot(
        store, ROOM, clock, MONDAY, MONDAY, "cook", "Mushroom omelette", "quick night"
    )
    assert week.slots[0].rationale == "quick night; Marta dislikes mushrooms"

    # Tobias dislikes cilantro, an ingredient of the salmon tacos.
    week = ops.set_slot(
        store, ROOM, clock, MONDAY, TUESDAY, "cook", "Grilled salmon tacos"
    )
    assert week.slots[1].rationale == "Tobias dislikes cilantro"

    # Not eating that night: not consulted.
    ops.set_override(store, ROOM, clock, MONDAY, "Tobias", WEDNESDAY, False)
    week = ops.set_slot(
        store, ROOM, clock, MONDAY, WEDNESDAY, "cook", "Grilled salmon tacos"
    )
    assert week.slots[2].rationale == ""


def test_swap_slots_exchanges_all_but_the_date_and_the_pin(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(
        store, ROOM, clock, MONDAY, MONDAY, "cook", "Lemon salmon with rice", "fish", 3
    )
    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "eat_out", rationale="pizza")
    week = wrote_one(
        store, lambda: ops.swap_slots(store, ROOM, clock, MONDAY, MONDAY, TUESDAY)
    )
    first, second = week.slots[0], week.slots[1]
    assert (first.date, first.kind, first.recipe, first.rationale) == (
        MONDAY,
        "eat_out",
        None,
        "pizza",
    )
    assert (
        second.date,
        second.kind,
        second.recipe,
        second.servings,
        second.rationale,
    ) == (
        TUESDAY,
        "cook",
        "Lemon salmon with rice",
        3,
        "fish",
    )


def test_swap_slots_refuses_a_locked_slot_and_a_restriction_on_the_new_date(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    # Marta is out on Tuesday, so the tacos are fine there, and not on Monday.
    ops.set_override(store, ROOM, clock, MONDAY, "Marta", TUESDAY, False)
    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "cook", "Chicken tacos")
    message = refused(
        store, lambda: ops.swap_slots(store, ROOM, clock, MONDAY, MONDAY, TUESDAY)
    )
    assert (
        message
        == "Chicken tacos on 2026-12-07 is tagged reflux, which Marta must not eat"
    )

    ops.lock_slot(store, ROOM, clock, MONDAY, WEDNESDAY, True)
    message = refused(
        store, lambda: ops.swap_slots(store, ROOM, clock, MONDAY, WEDNESDAY, MONDAY)
    )
    assert message == "slot 2026-12-09 is locked"


def test_set_goals_and_lock_slot_write(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    goals = Goals(
        cuisines_yes=("soup",), chips=("no peas",), effort_by_day={"fri": "quick"}
    )
    week = wrote_one(store, lambda: ops.set_goals(store, ROOM, clock, MONDAY, goals))
    assert week.goals == goals
    week = wrote_one(
        store, lambda: ops.lock_slot(store, ROOM, clock, MONDAY, TUESDAY, True)
    )
    assert week.slots[1].locked
    week = ops.lock_slot(store, ROOM, clock, MONDAY, TUESDAY, False)
    assert not week.slots[1].locked


def test_set_override_writes_one_override_per_person_and_date(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    week = wrote_one(
        store,
        lambda: ops.set_override(store, ROOM, clock, MONDAY, "ines", TUESDAY, True),
    )
    assert attendance(load_kitchen(store), week, TUESDAY) == {"Marta", "Tobias", "Ines"}
    week = ops.set_override(store, ROOM, clock, MONDAY, "Ines", TUESDAY, False)
    assert len(week.overrides) == 1
    assert attendance(load_kitchen(store), week, TUESDAY) == {"Marta", "Tobias"}

    assert "no person called 'Otto'" in refused(
        store,
        lambda: ops.set_override(store, ROOM, clock, MONDAY, "Otto", TUESDAY, True),
    )


def test_set_override_refuses_to_seat_a_person_at_a_dinner_that_meets_their_restriction(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_override(store, ROOM, clock, MONDAY, "Marta", TUESDAY, False)
    ops.set_override(store, ROOM, clock, MONDAY, "Marta", WEDNESDAY, False)
    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "cook", "Black bean chili")
    ops.set_slot(
        store, ROOM, clock, MONDAY, WEDNESDAY, "cook", "Lemon salmon with rice"
    )

    message = refused(
        store,
        lambda: ops.set_override(store, ROOM, clock, MONDAY, "Marta", TUESDAY, True),
    )
    assert message == (
        "Marta cannot be home on 2026-12-08: Black bean chili is tagged reflux, "
        "which Marta must not eat"
    )
    # The same override on a night with another recipe is accepted.
    week = wrote_one(
        store,
        lambda: ops.set_override(store, ROOM, clock, MONDAY, "Marta", WEDNESDAY, True),
    )
    assert "Marta" in attendance(load_kitchen(store), week, WEDNESDAY)


# --- resolution and the pantry ------------------------------------------------


def test_resolve_ingredient_exact_close_and_uncertain(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    writes = store.writes
    exact = ops.resolve_ingredient(store, ROOM, clock, "  Granulated   GARLIC ")
    assert exact.ingredient is not None
    assert (exact.ingredient.canonical_name, exact.confidence) == ("garlic powder", 1.0)

    close = ops.resolve_ingredient(store, ROOM, clock, "garlic powdr")
    assert close.ingredient is not None
    assert close.ingredient.canonical_name == "garlic powder"
    assert ops.RESOLVE_THRESHOLD <= close.confidence < 1.0

    unsure = ops.resolve_ingredient(store, ROOM, clock, "garlic s")
    assert unsure.ingredient is None
    assert unsure.confidence < ops.RESOLVE_THRESHOLD
    assert len(unsure.candidates) == 3
    assert [c.ingredient.canonical_name for c in unsure.candidates[:2]] == [
        "garlic salt",
        "garlic powder",
    ]
    assert store.writes == writes
    assert len(store.read_ingredients()[1]) == len(seed_object()["ingredients"])


def test_observe_pantry_refuses_an_uncertain_name_with_its_candidates(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    message = refused(
        store, lambda: ops.observe_pantry(store, ROOM, clock, "garlic s", "low")
    )
    assert message.startswith(
        "not sure which ingredient 'garlic s' is: garlic salt, garlic powder"
    )


def test_observe_pantry_appends_an_observation_stamped_with_the_asker(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    item = wrote_one(
        store, lambda: ops.observe_pantry(store, ROOM, clock, "ground cumin", "3/4")
    )
    assert item.ingredient == "cumin"
    assert len(item.observations) == 2
    newest = item.observations[-1]
    assert (newest.level, newest.at, newest.source, newest.person) == (
        "3/4",
        clock(),
        "voice",
        "Marta",
    )
    assert "unknown level 'plenty'" in refused(
        store, lambda: ops.observe_pantry(store, ROOM, clock, "cumin", "plenty")
    )
    counted = ops.observe_pantry(store, ROOM, clock, "eggs", 2)
    assert counted.observations[-1].level == 2
    assert "whole number" in refused(
        store, lambda: ops.observe_pantry(store, ROOM, clock, "eggs", "low")
    )


def test_observing_low_makes_the_item_and_puts_it_on_the_list(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    week = store.read_week(MONDAY)[1]
    assert week is not None
    assert load_kitchen(store).pantry_item("chili powder") is None
    before = shopping_list(load_kitchen(store), week)
    assert "chili powder" not in [line.name for line in before.delivery]

    item = wrote_one(
        store, lambda: ops.observe_pantry(store, ROOM, clock, "chili powder", "low")
    )
    assert (item.tracking, item.target) == ("level", "half")
    after = shopping_list(load_kitchen(store), week)
    line = next(line for line in after.delivery if line.name == "chili powder")
    assert line.reasons == ("below_target",)
    assert store.read_journal()[-1].replaced is None


def test_add_extra_item_defaults_and_resolution(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    week = wrote_one(
        store,
        lambda: ops.add_extra_item(
            store, ROOM, clock, MONDAY, "birthday candles", False
        ),
    )
    assert week.extra_items[-1].category == "other"
    assert week.extra_items[-1].ingredient is None

    week = ops.add_extra_item(
        store,
        ROOM,
        clock,
        MONDAY,
        "two rolls of baking paper",
        ingredient="baking paper",
    )
    item = week.extra_items[-1]
    assert (item.ingredient, item.category, item.is_produce) == (
        "parchment paper",
        "household",
        False,
    )
    week = ops.add_extra_item(
        store, ROOM, clock, MONDAY, "limes or lemons", ingredient="lemons"
    )
    assert week.extra_items[-1].is_produce
    week = ops.add_extra_item(store, ROOM, clock, MONDAY, "foil", category="household")
    assert week.extra_items[-1].category == "household"

    message = refused(
        store,
        lambda: ops.add_extra_item(
            store, ROOM, clock, MONDAY, "garlic", ingredient="garlic s"
        ),
    )
    assert message.startswith("not sure which ingredient 'garlic s' is")
    assert "unknown category" in refused(
        store,
        lambda: ops.add_extra_item(
            store, ROOM, clock, MONDAY, "foil", category="metal"
        ),
    )

    listed = shopping_list(load_kitchen(store), week)
    assert "two rolls of baking paper" in [line.name for line in listed.delivery]
    assert "limes or lemons" in [line.name for line in listed.produce]


def test_add_rating_appends_to_the_recipe(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    rated = wrote_one(
        store,
        lambda: ops.add_rating(
            store, ROOM, clock, "chicken tacos", MONDAY, "up", "Tobias"
        ),
    )
    rating = rated.ratings[-1]
    assert (rating.week, rating.thumbs, rating.person, rating.at) == (
        MONDAY,
        "up",
        "Tobias",
        clock(),
    )
    assert "no recipe called" in refused(
        store, lambda: ops.add_rating(store, ROOM, clock, "Haggis", MONDAY, "up")
    )
    assert "unknown thumbs" in refused(
        store,
        lambda: ops.add_rating(store, ROOM, clock, "Chicken tacos", MONDAY, "meh"),
    )


# --- accepting ----------------------------------------------------------------


def test_an_accepted_week_refuses_planning_and_still_takes_items_and_ratings(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "cook", "Lemon salmon with rice")
    week = wrote_one(store, lambda: ops.accept_week(store, ROOM, clock, MONDAY))
    assert week.status == "accepted"

    accepted = "week 2026-12-07 is accepted"
    planning: list[Callable[[], Any]] = [
        lambda: ops.set_goals(store, ROOM, clock, MONDAY, Goals(notes="soup week")),
        lambda: ops.set_override(store, ROOM, clock, MONDAY, "Ines", MONDAY, True),
        lambda: ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "eat_out"),
        lambda: ops.swap_slots(store, ROOM, clock, MONDAY, MONDAY, TUESDAY),
        lambda: ops.lock_slot(store, ROOM, clock, MONDAY, MONDAY, True),
        lambda: ops.accept_week(store, ROOM, clock, MONDAY),
    ]
    for call in planning:
        assert refused(store, call) == accepted

    wrote_one(
        store, lambda: ops.add_extra_item(store, ROOM, clock, MONDAY, "napkins", False)
    )
    wrote_one(
        store,
        lambda: ops.add_rating(
            store, ROOM, clock, "Lemon salmon with rice", MONDAY, "up"
        ),
    )
    wrote_one(store, lambda: ops.observe_pantry(store, ROOM, clock, "rice", "out"))


def test_accept_week_refuses_when_a_presence_edit_seated_a_person_at_a_clash(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    # Planned while Marta's presence rule kept her out for the whole week.
    marta = store.read_people()[1][0]
    away = dataclasses.replace(
        marta,
        presence=(
            PresenceRule("away_range", start=MONDAY, until=MONDAY + timedelta(days=6)),
        ),
    )
    ops.upsert_person(store, PHONE, clock, away)
    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "cook", "Chicken tacos")
    # The rule is edited afterwards, past `set_slot` and `set_override`.
    ops.upsert_person(store, PHONE, clock, marta)

    message = refused(store, lambda: ops.accept_week(store, ROOM, clock, MONDAY))
    assert (
        message
        == "Chicken tacos on 2026-12-08 is tagged reflux, which Marta must not eat"
    )

    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "cook", "Lemon salmon with rice")
    assert ops.accept_week(store, ROOM, clock, MONDAY).status == "accepted"


def test_accept_week_refuses_when_a_recipe_gained_a_trigger_tag(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(
        store, ROOM, clock, MONDAY, WEDNESDAY, "cook", "Lemon salmon with rice"
    )
    salmon = load_kitchen(store).recipe("Lemon salmon with rice")
    assert salmon is not None
    ops.upsert_recipe(
        store, PHONE, clock, dataclasses.replace(salmon, trigger_tags=("Reflux",))
    )

    message = refused(store, lambda: ops.accept_week(store, ROOM, clock, MONDAY))
    assert message == (
        "Lemon salmon with rice on 2026-12-09 is tagged reflux, which Marta must not eat"
    )
    assert store.read_week(MONDAY)[1] is not None
    assert store.read_week(MONDAY)[1].status == "draft"  # type: ignore[union-attr]

    ops.upsert_recipe(store, PHONE, clock, salmon)
    assert ops.accept_week(store, ROOM, clock, MONDAY).status == "accepted"


# --- the seed -----------------------------------------------------------------


def test_importing_the_fixture_gives_version_one_and_five_lines(
    clock: FakeClock,
) -> None:
    store = InMemoryKitchenStore()
    ops.import_seed(store, ROOM, clock, ops.parse_seed(seed_object()))
    assert store.read_household()[0] == 1
    assert store.read_people()[0] == 1
    assert store.read_ingredients()[0] == 1
    assert store.read_recipes()[0] == 1
    assert store.read_pantry()[0] == 1
    assert len(store.read_people()[1]) == 3
    assert len(store.read_recipes()[1]) == 12
    lines = store.read_journal()
    assert len(lines) == 5
    for line in lines:
        assert (line.source, line.person, line.device) == ("import", "", "")
        assert line.name == "import_seed"
        assert line.collection["version"] == 1
        assert line.replaced is None
    assert [line.collection["file"] for line in lines] == [
        "household.json",
        "people.json",
        "ingredients.json",
        "recipes.json",
        "pantry.json",
    ]


def test_a_second_import_replaces_and_journals_what_was_there(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    seed = seed_object()
    seed["people"] = seed["people"][:2]
    people_before = [person.to_json() for person in store.read_people()[1]]
    ops.import_seed(store, IMPORT, clock, ops.parse_seed(seed))
    assert store.read_people() == (2, store.read_people()[1])
    assert len(store.read_people()[1]) == 2
    people_line = store.read_journal()[-4]
    assert people_line.collection == {"file": "people.json", "version": 2, "key": None}
    assert people_line.replaced == people_before
    # Weeks are left as they are.
    assert store.list_weeks() == (MONDAY,)


def test_the_fixture_household_is_what_the_plan_asks_for() -> None:
    seed = ops.parse_seed(seed_object())
    kinds = {rule.kind for person in seed.people for rule in person.presence}
    assert kinds == {"away_range", "recurring", "default_home"}
    assert len(seed.people) == 3
    assert [p.restrictions for p in seed.people if p.restrictions] == [("reflux",)]
    assert any(person.dislikes for person in seed.people)
    categories = {ingredient.category for ingredient in seed.ingredients}
    assert {"produce", "household"} <= categories
    assert any(ingredient.aliases for ingredient in seed.ingredients)
    assert len(seed.recipes) == 12
    assert any("reflux" in recipe.trigger_tags for recipe in seed.recipes)
    assert any(item.observations for item in seed.pantry)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda seed: seed["recipes"][0]["ingredients"].append(
                {"ingredient": "saffron", "qty": 1, "unit": "pinch"}
            ),
            "recipe 'Chicken tacos': unknown ingredient 'saffron'",
        ),
        (
            lambda seed: seed["household"].update(owner="Otto"),
            "the owner 'Otto' is not a person",
        ),
        (
            lambda seed: seed["pantry"].append(
                {"ingredient": "saffron", "tracking": "level", "target": "half"}
            ),
            "pantry item 'saffron': unknown ingredient",
        ),
        (
            lambda seed: seed["people"].append({"display_name": "marta"}),
            "person 'marta' stands more than once",
        ),
        (
            lambda seed: seed["ingredients"].append(
                {"canonical_name": "peas", "category": "frozen"}
            ),
            "the name 'peas' is already 'frozen peas'",
        ),
        (lambda seed: seed.update(weeks=[]), "seed: unknown field 'weeks'"),
        (lambda seed: seed.pop("household"), "seed: 'household' is missing"),
        (
            lambda seed: seed["recipes"][2].update(effort="heroic"),
            "recipe 'Lemon salmon with rice': unknown effort 'heroic'",
        ),
    ],
)
def test_a_faulty_seed_refuses_with_one_line_and_writes_nothing(
    change: Callable[[dict[str, Any]], object], message: str
) -> None:
    seed = seed_object()
    change(seed)
    with pytest.raises(KitchenError) as caught:
        ops.parse_seed(seed)
    assert message in str(caught.value)
    assert "\n" not in str(caught.value)


def test_import_seed_refuses_a_collection_that_moved_under_it(clock: FakeClock) -> None:
    store = seeded(clock)

    class Racing(InMemoryKitchenStore):
        """A store in which somebody else writes the recipes mid-import."""

        def write_ingredients(self, ingredients: Any, expected_version: int) -> int:
            version = super().write_ingredients(ingredients, expected_version)
            super().write_recipes(self.read_recipes()[1], self.read_recipes()[0])
            return version

    racing = Racing()
    racing.files = store.files
    with pytest.raises(VersionConflict, match=r"recipes\.json is at version 2"):
        ops.import_seed(racing, IMPORT, clock, ops.parse_seed(seed_object()))


def test_set_household_validates_the_timezone(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    writes = store.writes
    bad = Household("House", "Mars/Olympus", "mon", "", "Marta")
    with pytest.raises(KitchenError, match="unknown timezone 'Mars/Olympus'"):
        ops.set_household(store, PHONE, clock, bad)
    assert store.writes == writes
