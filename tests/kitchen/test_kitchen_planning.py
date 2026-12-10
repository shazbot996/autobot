"""The kitchen skill's computations: candidates, the week's context, the plan (KA-4, KA-6).

Each is pure over a `Kitchen` snapshot of the fake store's invented household
and a `Week` built here. The clock is fixed; no model is asked and nothing is
written.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Any

from autobot.kitchen.models import (
    Goals,
    Observation,
    Override,
    PantryItem,
    PlanSlot,
    Rating,
    Week,
)
from autobot.kitchen.planning import (
    Proposals,
    dumps,
    explain_plan,
    propose_alternatives,
    week_context,
)
from autobot.kitchen.views import Kitchen, load_kitchen
from kitchen.kitchen_fakes import MONDAY, seeded

TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
NOW = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
# The recipes of the seed tagged `reflux`, which Marta must not eat.
REFLUX = {"Chicken tacos", "Spaghetti with meat sauce", "Black bean chili"}


def kitchen(*recipes: str) -> Kitchen:
    """The invented household, with only the recipes named when any is."""
    loaded = load_kitchen(seeded())
    if not recipes:
        return loaded
    kept = tuple(recipe for recipe in loaded.recipes if recipe.name in recipes)
    assert len(kept) == len(recipes)
    return dataclasses.replace(loaded, recipes=kept)


def week(**changes: Any) -> Week:
    return dataclasses.replace(Week.new(MONDAY), **changes)


def rated(
    found: Kitchen, recipe: str, thumbs: str, person: str, weeks_ago: int = 0
) -> Kitchen:
    rating = Rating(
        week=MONDAY - timedelta(weeks=weeks_ago), thumbs=thumbs, at=NOW, person=person
    )
    return dataclasses.replace(
        found,
        recipes=tuple(
            dataclasses.replace(item, ratings=(*item.ratings, rating))
            if item.name == recipe
            else item
            for item in found.recipes
        ),
    )


def names(proposals: Proposals) -> list[str]:
    return [candidate.recipe.name for candidate in proposals.candidates]


# --- the exclusions ---------------------------------------------------------------------


def test_a_recipe_tagged_for_someone_eating_is_never_a_candidate() -> None:
    found = kitchen()
    every = names(propose_alternatives(found, week(), TUESDAY, 5))
    assert len(every) == 5 and not REFLUX & set(every)
    # Only the reflux recipes, and Marta home: nothing is left, and one line says why.
    only = kitchen(*REFLUX)
    assert propose_alternatives(only, week(), TUESDAY) == Proposals(
        reason="every recipe is tagged for someone eating on 2026-12-08"
    )
    # An override sends her away for the night: they are candidates then.
    away = week(overrides=(Override(person="Marta", date=TUESDAY, home=False),))
    assert set(names(propose_alternatives(only, away, TUESDAY))) == REFLUX
    assert names(propose_alternatives(only, away, WEDNESDAY)) == []


def test_a_refused_cuisine_and_a_recipe_planned_another_night_are_left_out() -> None:
    found = kitchen("Lemon salmon with rice", "Cheese quesadillas", "Mushroom omelette")
    no_mexican = week(goals=Goals(cuisines_no=("Mexican",)))
    assert names(propose_alternatives(found, no_mexican, TUESDAY)) == [
        "Lemon salmon with rice",
        "Mushroom omelette",
    ]
    only = kitchen("Cheese quesadillas")
    assert propose_alternatives(only, no_mexican, TUESDAY) == Proposals(
        reason="every recipe left is of a cuisine the week says no to"
    )
    planned = week()
    planned = dataclasses.replace(
        planned,
        slots=tuple(
            dataclasses.replace(slot, recipe="Lemon salmon with rice", servings=2)
            if slot.date == MONDAY
            else slot
            for slot in planned.slots
        ),
    )
    assert names(propose_alternatives(found, planned, TUESDAY)) == [
        "Cheese quesadillas",
        "Mushroom omelette",
    ]
    # The night's own recipe is still a candidate for that night.
    assert "Lemon salmon with rice" in names(
        propose_alternatives(found, planned, MONDAY)
    )
    assert propose_alternatives(
        kitchen("Lemon salmon with rice"), planned, TUESDAY
    ) == Proposals(reason="every recipe is planned this week")
    assert propose_alternatives(
        dataclasses.replace(found, recipes=()), week(), TUESDAY
    ) == Proposals(reason="there are no recipes")


# --- the ranking ------------------------------------------------------------------------


def test_effort_then_cuisine_then_thumbs_then_family_then_name() -> None:
    found = kitchen(
        "Beef and pepper stir-fry",
        "Cheese quesadillas",
        "Lemon salmon with rice",
        "Mushroom omelette",
        "Spinach and potato frittata",
    )
    # Marta eats on Monday and liked the omelette; Ines is away and liked the frittata.
    found = rated(found, "Mushroom omelette", "up", "Marta")
    found = rated(found, "Spinach and potato frittata", "up", "Ines")
    goals = Goals(cuisines_yes=("fish",), effort_by_day={"mon": "quick"})
    assert names(propose_alternatives(found, week(goals=goals), MONDAY, 5)) == [
        # Quick, and a cuisine the week asks for.
        "Lemon salmon with rice",
        # Quick, with a thumbs up from somebody eating.
        "Mushroom omelette",
        "Cheese quesadillas",
        # Not quick: a thumbs up from anyone, then the name.
        "Spinach and potato frittata",
        "Beef and pepper stir-fry",
    ]
    # With no effort set for the day, a thumbs down from an attendee sinks a recipe.
    sunk = rated(found, "Lemon salmon with rice", "down", "Tobias")
    assert names(propose_alternatives(sunk, week(), MONDAY, 5))[-1] == (
        "Lemon salmon with rice"
    )
    # The family's own before an experiment, then by name.
    assert names(
        propose_alternatives(
            kitchen(
                "Baked potato bar",
                "Roast chicken and potatoes",
                "Chicken and rice soup",
            ),
            week(),
            MONDAY,
        )
    ) == ["Chicken and rice soup", "Roast chicken and potatoes", "Baked potato bar"]


def test_a_candidate_says_a_dislike_and_what_it_uses_up() -> None:
    found = rated(kitchen("Mushroom omelette"), "Mushroom omelette", "down", "Ines")
    chips = week(goals=Goals(chips=("use up the eggs", "something warm")))
    (candidate,) = propose_alternatives(found, chips, TUESDAY).candidates
    assert candidate.to_json() == {
        "name": "Mushroom omelette",
        "cuisine_tags": ["eggs"],
        "effort": "quick",
        "source": "family",
        "rating": {"up": 0, "down": 1},
        "notes": ["Marta dislikes mushrooms", "use up eggs"],
    }


def test_the_count_is_held_between_one_and_five() -> None:
    found = kitchen()
    assert len(propose_alternatives(found, week(), TUESDAY, 9).candidates) == 5
    assert len(propose_alternatives(found, week(), TUESDAY, 0).candidates) == 1
    assert len(propose_alternatives(found, week(), TUESDAY).candidates) == 3


# --- the plan and the context -----------------------------------------------------------


def test_the_plan_is_seven_nights_with_who_eats() -> None:
    found = kitchen()
    planned = week()
    planned = dataclasses.replace(
        planned,
        slots=(
            PlanSlot(
                date=MONDAY,
                recipe="Chicken and rice soup",
                servings=2,
                rationale="soup night",
                locked=True,
            ),
            *planned.slots[1:],
        ),
    )
    plan = explain_plan(found, planned)
    assert (plan["start_date"], plan["status"]) == ("2026-12-07", "draft")
    assert len(plan["slots"]) == 7
    assert plan["slots"][0] == {
        "date": "2026-12-07",
        "weekday": "mon",
        "kind": "cook",
        "recipe": "Chicken and rice soup",
        "servings": 2,
        "locked": True,
        "rationale": "soup night",
        "attendance": ["Marta", "Tobias"],
    }
    assert plan["slots"][6]["weekday"] == "sun"


def crowded() -> Kitchen:
    """The household with old and new ratings and twenty-five items running low."""
    found = kitchen()
    found = rated(found, "Cheese quesadillas", "up", "Marta", weeks_ago=1)
    found = rated(found, "Chicken and rice soup", "down", "Tobias", weeks_ago=3)
    found = rated(found, "Mushroom omelette", "down", "Marta", weeks_ago=6)
    low = Observation(
        level="low", at=NOW - timedelta(days=3), source="voice", person="Marta"
    )
    return dataclasses.replace(
        found,
        pantry=tuple(
            PantryItem(ingredient=f"spice {number:02d}", observations=(low,))
            for number in range(25)
        ),
    )


def test_the_context_holds_the_six_parts() -> None:
    context = week_context(crowded(), week(), NOW, 100_000)
    assert {
        "goals",
        "attendance",
        "slots",
        "people",
        "pantry_below_target",
        "ratings",
    } <= set(context)
    assert context["attendance"]["2026-12-08"] == ["Marta", "Tobias"]
    assert len(context["slots"]) == 7
    assert [person["name"] for person in context["people"]] == [
        "Marta",
        "Tobias",
        "Ines",
    ]
    assert context["people"][0] == {
        "name": "Marta",
        "restrictions": ["reflux"],
        "dislikes": ["mushrooms"],
        "likes": ["soup", "fish"],
    }
    assert len(context["pantry_below_target"]) == 25
    assert context["pantry_below_target"][0] == {
        "ingredient": "spice 00",
        "level": "low",
        "age_days": 3,
    }
    # The last four weeks' ratings: the one of six weeks ago is not among them.
    assert [rating["recipe"] for rating in context["ratings"]] == [
        "Chicken and rice soup",
        "Cheese quesadillas",
    ]
    assert context["ratings"][1] == {
        "recipe": "Cheese quesadillas",
        "thumbs": "up",
        "person": "Marta",
        "week": "2026-11-30",
    }


def test_the_context_is_trimmed_in_order_and_never_loses_a_restriction() -> None:
    found, planned = crowded(), week()

    def at(budget: int) -> tuple[dict[str, Any], int]:
        context = week_context(found, planned, NOW, budget)
        return context, len(dumps(context))

    whole, size = at(100_000)
    # One character too few: the ratings older than two weeks go, and nothing else.
    first, size_1 = at(size - 1)
    assert [rating["recipe"] for rating in first["ratings"]] == ["Cheese quesadillas"]
    assert first["people"] == whole["people"] and size_1 < size
    # Then every `likes`.
    second, size_2 = at(size_1 - 1)
    assert all("likes" not in person for person in second["people"])
    assert len(second["people"]) == 3 and size_2 < size_1
    # Then the people not eating this week.
    third, size_3 = at(size_2 - 1)
    assert [person["name"] for person in third["people"]] == ["Marta", "Tobias"]
    assert len(third["pantry_below_target"]) == 25 and size_3 < size_2
    # Then the pantry items past the first twenty.
    fourth, size_4 = at(size_3 - 1)
    assert len(fourth["pantry_below_target"]) == 20 and size_4 < size_3
    # However small the budget, the goals, who eats, the slots and the restrictions stay.
    least, _ = at(10)
    assert least["people"][0]["restrictions"] == ["reflux"]
    assert least["goals"] == whole["goals"] and least["slots"] == whole["slots"]
    assert least["attendance"] == whole["attendance"]
    assert size <= 100_000
