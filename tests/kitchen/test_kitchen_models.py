"""The kitchen's domain model: every shape round-trips, and every fault is one line.

Runs on values built here and on the committed seed of an invented household
(KS-26). Nothing reads `data/kitchen/`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from autobot.kitchen.models import (
    Asker,
    ExtraItem,
    Goals,
    Household,
    Ingredient,
    JournalLine,
    KitchenError,
    Observation,
    Override,
    PantryItem,
    Person,
    PlanSlot,
    PresenceRule,
    Rating,
    Recipe,
    RecipeIngredient,
    Step,
    Week,
    check_unique,
    name_key,
)
from kitchen.kitchen_fakes import MONDAY, seed_object

AT = datetime(2026, 12, 8, 18, 0, 0, tzinfo=UTC)


def household_json(**changes: Any) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "name": "The Lindqvist house",
        "timezone": "America/Chicago",
        "week_start": "mon",
        "produce_source": "the market",
        "owner": "Marta",
    }
    obj.update(changes)
    return obj


def slot_json(day: int, **changes: Any) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "date": (MONDAY + timedelta(days=day)).isoformat(),
        "kind": "cook",
    }
    obj.update(changes)
    return obj


def week_json(**changes: Any) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "start_date": MONDAY.isoformat(),
        "slots": [slot_json(day) for day in range(7)],
    }
    obj.update(changes)
    return obj


def refusal(error: pytest.ExceptionInfo[KitchenError]) -> str:
    """The error's message, checked to be one line."""
    message = str(error.value)
    assert message and "\n" not in message
    return message


# --- round trips --------------------------------------------------------------


def test_household_round_trips() -> None:
    household = Household.from_json(household_json())
    assert household.owner == "Marta"
    assert Household.from_json(household.to_json()) == household


def test_person_round_trips_with_every_presence_kind() -> None:
    person = Person(
        display_name="Marta",
        restrictions=("reflux",),
        dislikes=("mushrooms",),
        likes=("soup",),
        presence=(
            PresenceRule(
                kind="away_range",
                start=date(2026, 12, 17),
                until=date(2026, 12, 19),
                note="work trip",
            ),
            PresenceRule(
                kind="recurring", pattern="alternate_weeks", anchor_date=MONDAY
            ),
            PresenceRule(kind="default_home", home=False),
        ),
    )
    obj = person.to_json()
    assert obj["presence"][0] == {
        "kind": "away_range",
        "from": "2026-12-17",
        "until": "2026-12-19",
        "note": "work trip",
    }
    assert Person.from_json(obj) == person


def test_ingredient_round_trips() -> None:
    ingredient = Ingredient(
        canonical_name="garlic powder", aliases=("granulated garlic",), category="spice"
    )
    assert Ingredient.from_json(ingredient.to_json()) == ingredient
    assert ingredient.names() == ("garlic powder", "granulated garlic")


def test_recipe_round_trips() -> None:
    recipe = Recipe(
        name="Chicken tacos",
        effort="quick",
        servings_base=4,
        cuisine_tags=("mexican",),
        ingredients=(
            RecipeIngredient(ingredient="chicken thighs", qty=1.5, unit="lb"),
            RecipeIngredient(ingredient="cilantro", qty=1, unit="bunch", optional=True),
        ),
        steps=(Step(text="Season."), Step(text="Cook.", timer_seconds=600)),
        trigger_tags=("reflux",),
        source="experiment",
        ratings=(
            Rating(week=MONDAY, thumbs="up", at=AT, person="Tobias"),
            Rating(week=MONDAY, thumbs="down", at=AT),
        ),
    )
    assert Recipe.from_json(recipe.to_json()) == recipe


def test_pantry_item_round_trips_with_level_and_count() -> None:
    level = PantryItem(
        ingredient="cumin",
        tracking="level",
        target="half",
        observations=(Observation(level="1/4", at=AT, source="voice", person="Marta"),),
    )
    count = PantryItem(
        ingredient="eggs",
        tracking="count",
        target=6,
        observations=(Observation(level=12, at=AT, source="web"),),
    )
    assert PantryItem.from_json(level.to_json()) == level
    assert PantryItem.from_json(count.to_json()) == count
    assert "level" not in {key for key in level.to_json() if key != "observations"}


def test_week_round_trips() -> None:
    week = Week(
        start_date=MONDAY,
        slots=(
            PlanSlot(
                date=MONDAY,
                kind="cook",
                recipe="Chicken tacos",
                servings=2,
                locked=True,
            ),
            PlanSlot(
                date=MONDAY + timedelta(days=1),
                kind="leftovers",
                recipe="Chicken tacos",
            ),
            PlanSlot(date=MONDAY + timedelta(days=2), kind="leftovers"),
            PlanSlot(
                date=MONDAY + timedelta(days=3), kind="eat_out", rationale="birthday"
            ),
            PlanSlot(date=MONDAY + timedelta(days=4), kind="not_home"),
            PlanSlot(date=MONDAY + timedelta(days=5)),
            PlanSlot(date=MONDAY + timedelta(days=6)),
        ),
        goals=Goals(
            cuisines_yes=("mexican",),
            cuisines_no=("soup",),
            chips=("no peas",),
            effort_by_day={"mon": "quick", "sat": "project"},
            notes="guests on Saturday",
        ),
        overrides=(Override(person="Ines", date=MONDAY, home=True),),
        extra_items=(
            ExtraItem(text="parchment paper", category="household"),
            ExtraItem(
                text="lemons", ingredient="lemons", category="produce", is_produce=True
            ),
        ),
        status="accepted",
    )
    assert Week.from_json(week.to_json()) == week
    assert week.slot(MONDAY + timedelta(days=3)) == week.slots[3]
    assert week.slot(MONDAY + timedelta(days=7)) is None
    assert week.slot(MONDAY - timedelta(days=1)) is None


def test_journal_line_round_trips() -> None:
    line = JournalLine(
        at=AT,
        source="voice",
        person="Marta",
        device="room",
        operation={"name": "set_slot", "args": {"date": "2026-12-07"}},
        collection={"file": "weeks/2026-12-07.json", "version": 2, "key": "2026-12-07"},
        replaced={"start_date": "2026-12-07"},
    )
    obj = line.to_json()
    assert obj["at"] == "2026-12-08T18:00:00+00:00"
    assert JournalLine.from_json(obj) == line
    assert line.name == "set_slot"


def test_every_document_of_the_seed_round_trips() -> None:
    seed = seed_object()
    household = Household.from_json(seed["household"])
    assert household.to_json() == seed["household"]
    for obj in seed["people"]:
        assert Person.from_json(obj).to_json() == obj
    for obj in seed["ingredients"]:
        assert Ingredient.from_json(obj).to_json() == obj
    for obj in seed["recipes"]:
        assert Recipe.from_json(obj).to_json() == obj
    for obj in seed["pantry"]:
        assert PantryItem.from_json(obj).to_json() == obj
    assert len(seed["people"]) == 3
    assert len(seed["recipes"]) == 12


# --- the week's own rules -----------------------------------------------------


def test_a_new_week_is_seven_unplanned_cook_slots() -> None:
    week = Week.new(MONDAY)
    assert week.status == "draft"
    assert [slot.date for slot in week.slots] == [
        MONDAY + timedelta(days=d) for d in range(7)
    ]
    assert all(slot.kind == "cook" and slot.recipe is None for slot in week.slots)
    assert all(slot.unplanned and not slot.locked for slot in week.slots)
    assert Week.from_json(week.to_json()) == week


def test_an_unplanned_slot_may_be_locked() -> None:
    slot = PlanSlot.from_json(slot_json(0, locked=True))
    assert slot.unplanned and slot.locked


def test_a_week_of_six_slots_is_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Week.from_json(week_json(slots=[slot_json(day) for day in range(6)]))
    assert "has 6 slots" in refusal(error)
    assert "exactly seven" in refusal(error)


def test_slots_must_be_on_consecutive_dates() -> None:
    slots = [slot_json(day) for day in range(7)]
    slots[3] = slot_json(4)
    with pytest.raises(KitchenError) as error:
        Week.from_json(week_json(slots=slots))
    assert "slot 4 is dated 2026-12-11, not 2026-12-10" in refusal(error)


def test_a_cook_slot_without_a_recipe_is_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Week.from_json(
            week_json(slots=[slot_json(0, servings=2), *map(slot_json, range(1, 7))])
        )
    assert refusal(error) == "slot 2026-12-07: a cook slot needs a recipe"
    with pytest.raises(KitchenError, match="a cook slot needs a recipe"):
        PlanSlot.from_json(slot_json(0, rationale="something quick"))


@pytest.mark.parametrize("kind", ["eat_out", "not_home"])
def test_a_slot_that_is_not_cooked_takes_no_recipe(kind: str) -> None:
    with pytest.raises(KitchenError) as error:
        PlanSlot.from_json(slot_json(0, kind=kind, recipe="Chicken tacos"))
    assert refusal(error) == f"slot 2026-12-07: a {kind} slot takes no recipe"
    assert PlanSlot.from_json(slot_json(0, kind=kind)).recipe is None


def test_leftovers_may_name_a_recipe_or_not() -> None:
    assert (
        PlanSlot.from_json(slot_json(0, kind="leftovers", recipe="Chili")).recipe
        == "Chili"
    )
    assert PlanSlot.from_json(slot_json(0, kind="leftovers")).recipe is None


def test_an_extra_item_category_defaults_to_other() -> None:
    item = ExtraItem.from_json({"text": "parchment paper"})
    assert item.category == "other"
    assert item.is_produce is False
    assert (
        ExtraItem.from_json({"text": "soap", "category": "household"}).category
        == "household"
    )


# --- the enumerations ---------------------------------------------------------


def test_a_bad_timezone_is_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Household.from_json(household_json(timezone="America/Nowhere"))
    assert refusal(error) == "household: unknown timezone 'America/Nowhere'"


def test_a_bad_week_start_is_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Household.from_json(household_json(week_start="monday"))
    assert "unknown week_start 'monday'" in refusal(error)


def test_an_unknown_category_is_refused_and_household_is_accepted() -> None:
    with pytest.raises(KitchenError) as error:
        Ingredient.from_json({"canonical_name": "soap", "category": "cleaning"})
    assert "ingredient 'soap': unknown category 'cleaning'" in refusal(error)
    soap = Ingredient.from_json({"canonical_name": "soap", "category": "household"})
    assert soap.category == "household"
    with pytest.raises(KitchenError, match="unknown category 'cleaning'"):
        ExtraItem.from_json({"text": "soap", "category": "cleaning"})


def recipe_json(**changes: Any) -> dict[str, Any]:
    obj: dict[str, Any] = {"name": "Toast", "effort": "quick", "servings_base": 2}
    obj.update(changes)
    return obj


def test_an_unknown_effort_and_source_are_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Recipe.from_json(recipe_json(effort="epic"))
    assert "recipe 'Toast': unknown effort 'epic'" in refusal(error)
    with pytest.raises(KitchenError) as error:
        Recipe.from_json(recipe_json(source="internet"))
    assert "unknown source 'internet'" in refusal(error)
    assert Recipe.from_json(recipe_json()).source == "family"


def test_an_unknown_kind_and_status_are_refused() -> None:
    with pytest.raises(KitchenError) as error:
        PlanSlot.from_json(slot_json(0, kind="takeaway"))
    assert "unknown kind 'takeaway'" in refusal(error)
    with pytest.raises(KitchenError) as error:
        Week.from_json(week_json(status="frozen"))
    assert "week 2026-12-07: unknown status 'frozen'" in refusal(error)
    with pytest.raises(KitchenError) as error:
        PresenceRule.from_json({"kind": "sometimes"})
    assert "unknown kind 'sometimes'" in refusal(error)


def test_an_unknown_level_and_target_are_refused() -> None:
    item: dict[str, Any] = {
        "ingredient": "cumin",
        "tracking": "level",
        "target": "plenty",
    }
    with pytest.raises(KitchenError) as error:
        PantryItem.from_json(item)
    assert "pantry item 'cumin': unknown target 'plenty'" in refusal(error)
    item["target"] = "half"
    item["observations"] = [{"level": "some", "at": AT.isoformat(), "source": "voice"}]
    with pytest.raises(KitchenError) as error:
        PantryItem.from_json(item)
    assert "observation 1: unknown level 'some'" in refusal(error)


def test_count_tracking_takes_whole_numbers() -> None:
    item: dict[str, Any] = {"ingredient": "eggs", "tracking": "count", "target": "half"}
    with pytest.raises(KitchenError) as error:
        PantryItem.from_json(item)
    assert "'target' must be a whole number" in refusal(error)
    item["target"] = 6
    item["observations"] = [{"level": "low", "at": AT.isoformat(), "source": "voice"}]
    with pytest.raises(KitchenError) as error:
        PantryItem.from_json(item)
    assert "'level' must be a whole number" in refusal(error)
    item["observations"][0]["level"] = True
    with pytest.raises(KitchenError, match="whole number"):
        PantryItem.from_json(item)
    item["observations"][0]["level"] = -1
    with pytest.raises(KitchenError, match="at least 0"):
        PantryItem.from_json(item)


def test_unknown_thumbs_are_refused() -> None:
    rating = {"week": MONDAY.isoformat(), "thumbs": "sideways", "at": AT.isoformat()}
    with pytest.raises(KitchenError) as error:
        Rating.from_json(rating)
    assert "unknown thumbs 'sideways'" in refusal(error)


def test_an_unknown_tracking_and_observation_source_are_refused() -> None:
    with pytest.raises(KitchenError, match="unknown tracking 'weight'"):
        PantryItem.from_json(
            {"ingredient": "rice", "tracking": "weight", "target": "half"}
        )
    with pytest.raises(KitchenError, match="unknown source 'phone'"):
        Observation.from_json(
            {"level": "low", "at": AT.isoformat(), "source": "phone"}, "level"
        )
    with pytest.raises(KitchenError, match="unknown source 'phone'"):
        Asker(source="phone")


# --- other faults -------------------------------------------------------------


def test_an_unknown_field_is_refused() -> None:
    with pytest.raises(KitchenError) as error:
        Recipe.from_json(recipe_json(triger_tags=["reflux"]))
    assert refusal(error) == "recipe 'Toast': unknown field 'triger_tags'"
    with pytest.raises(KitchenError, match="household: unknown field 'fulfillment'"):
        Household.from_json(household_json(fulfillment={}))
    with pytest.raises(KitchenError, match="unknown field 'until'"):
        PresenceRule.from_json(
            {"kind": "default_home", "home": True, "until": "2026-12-09"}
        )


def test_a_missing_or_malformed_field_is_one_line() -> None:
    with pytest.raises(KitchenError) as error:
        Household.from_json({"name": "House", "timezone": "UTC", "week_start": "mon"})
    assert refusal(error) == "household: 'owner' is missing"
    with pytest.raises(KitchenError, match="must be an object"):
        Person.from_json(["Marta"])
    with pytest.raises(KitchenError, match="'from' is not a date"):
        PresenceRule.from_json(
            {"kind": "away_range", "from": "next week", "until": "2026-12-09"}
        )
    with pytest.raises(KitchenError, match="'until' is before 'from'"):
        PresenceRule.from_json(
            {"kind": "away_range", "from": "2026-12-09", "until": "2026-12-08"}
        )
    with pytest.raises(KitchenError, match="'qty' must be a number above zero"):
        RecipeIngredient.from_json({"ingredient": "rice", "qty": 0})
    with pytest.raises(KitchenError, match="'servings_base' must be at least 1"):
        Recipe.from_json(recipe_json(servings_base=0))


def test_a_time_needs_its_utc_offset() -> None:
    rating = {"week": MONDAY.isoformat(), "thumbs": "up", "at": "2026-12-08T18:00:00"}
    with pytest.raises(KitchenError) as error:
        Rating.from_json(rating)
    assert "'at' must be a time with its UTC offset" in refusal(error)


def test_a_fault_names_the_document_it_is_in() -> None:
    person = {
        "display_name": "Ines",
        "presence": [{"kind": "default_home", "home": "no"}],
    }
    with pytest.raises(KitchenError) as error:
        Person.from_json(person)
    assert (
        refusal(error) == "person 'Ines': presence rule 1: 'home' must be true or false"
    )


def test_an_alias_cannot_repeat_the_name() -> None:
    with pytest.raises(KitchenError, match="stands more than once"):
        Ingredient.from_json(
            {"canonical_name": "Rice", "aliases": ["rice"], "category": "pantry"}
        )


def test_name_key_folds_case_and_spaces() -> None:
    assert name_key("  Garlic   Powder ") == "garlic powder"
    assert name_key("GARLIC POWDER") == name_key("garlic powder")
    assert name_key("garlic powder") != name_key("garlic salt")


def test_check_unique_refuses_a_name_that_stands_twice() -> None:
    check_unique(["Marta", "Tobias", "Ines"], "person")
    with pytest.raises(KitchenError) as error:
        check_unique(["Marta", "Tobias", "marta "], "person")
    assert refusal(error) == "person 'marta ' stands more than once"
