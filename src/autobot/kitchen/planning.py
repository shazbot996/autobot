"""What the kitchen skill computes: candidates for a night, the week's context, the plan.

Three derived computations beside `views` (KS-13, KA-4, KA-6). Each takes a
`Kitchen` snapshot and a `Week`, calls no model, takes no store and writes
nothing (KS-27). Both doors of the kitchen skill and the pages' alternatives
route stand on them, so the rules are written once.

`propose_alternatives` only leaves a recipe out; the check that refuses a
write is `set_slot`'s own (KS-17), and no door adds another.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from autobot.kitchen.models import WEEK_DAYS, Recipe, Week, name_key
from autobot.kitchen.operations import _dislike_clauses
from autobot.kitchen.views import (
    Kitchen,
    attendance,
    below_target,
    pantry_status,
)

DEFAULT_ALTERNATIVES = 3
MAX_ALTERNATIVES = 5
# How far back a rating is part of the week's context, and how far when it is trimmed.
RATING_WEEKS = 4
TRIMMED_RATING_WEEKS = 2
# The pantry items a trimmed context keeps.
TRIMMED_PANTRY = 20

NO_RECIPES = "there are no recipes"
ALL_TAGGED = "every recipe is tagged for someone eating on {date}"
ALL_REFUSED = "every recipe left is of a cuisine the week says no to"
ALL_PLANNED = "every recipe is planned this week"


def dumps(value: Any) -> str:
    """The JSON a tool answers with: compact, and in the household's own letters."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# --- candidates (KA-6) ----------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    """A recipe that may be cooked on a night, and what to know of it."""

    recipe: Recipe
    notes: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.recipe.name,
            "cuisine_tags": list(self.recipe.cuisine_tags),
            "effort": self.recipe.effort,
            "source": self.recipe.source,
            "rating": rating_summary(self.recipe),
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class Proposals:
    """The candidates for a night, best first; `reason` says why there are none."""

    candidates: tuple[Candidate, ...] = ()
    reason: str = ""


def rating_summary(recipe: Recipe) -> dict[str, int]:
    """How many thumbs up and down the recipe has, from anyone."""
    up = sum(1 for rating in recipe.ratings if rating.thumbs == "up")
    return {"up": up, "down": len(recipe.ratings) - up}


def _net(recipe: Recipe, people: set[str] | None = None) -> int:
    """Thumbs up minus thumbs down, from `people` by key, or from anyone."""
    total = 0
    for rating in recipe.ratings:
        if people is not None and name_key(rating.person or "") not in people:
            continue
        total += 1 if rating.thumbs == "up" else -1
    return total


def _use_up(week: Week, recipe: Recipe) -> list[str]:
    """One `use up <ingredient>` per chip of the week that names an ingredient of the recipe."""
    notes: list[str] = []
    for chip in week.goals.chips:
        words = name_key(chip)
        if not words:
            continue
        for part in recipe.ingredients:
            key = name_key(part.ingredient)
            if key and (key in words or words in key):
                notes.append(f"use up {part.ingredient}")
                break
    return notes


def propose_alternatives(
    kitchen: Kitchen, week: Week, on: date, n: int = DEFAULT_ALTERNATIVES
) -> Proposals:
    """Up to `n` recipes for the night `on`, best first (KA-6).

    Left out, in this order: a recipe tagged with a restriction of anybody
    eating that night, a recipe of a cuisine the week says no to, and a
    recipe another `cook` slot of the week already has. `n` is held to 1..5.
    """
    count = max(1, min(MAX_ALTERNATIVES, n))
    eating = attendance(kitchen, week, on)
    left = list(kitchen.recipes)
    if not left:
        return Proposals(reason=NO_RECIPES)

    restricted = {
        name_key(restriction)
        for person in kitchen.people
        if person.display_name in eating
        for restriction in person.restrictions
    }
    left = [
        recipe
        for recipe in left
        if not restricted & {name_key(tag) for tag in recipe.trigger_tags}
    ]
    if not left:
        return Proposals(reason=ALL_TAGGED.format(date=on.isoformat()))

    refused = {name_key(tag) for tag in week.goals.cuisines_no}
    left = [
        recipe
        for recipe in left
        if not refused & {name_key(tag) for tag in recipe.cuisine_tags}
    ]
    if not left:
        return Proposals(reason=ALL_REFUSED)

    planned = {
        name_key(slot.recipe)
        for slot in week.slots
        if slot.kind == "cook" and slot.recipe and slot.date != on
    }
    left = [recipe for recipe in left if name_key(recipe.name) not in planned]
    if not left:
        return Proposals(reason=ALL_PLANNED)

    effort = week.goals.effort_by_day.get(WEEK_DAYS[on.weekday()], "")
    wanted = {name_key(tag) for tag in week.goals.cuisines_yes}
    attendees = {name_key(name) for name in eating}

    def rank(recipe: Recipe) -> tuple[bool, bool, int, int, bool, str]:
        return (
            bool(effort) and recipe.effort != effort,
            not wanted & {name_key(tag) for tag in recipe.cuisine_tags},
            -_net(recipe, attendees),
            -_net(recipe),
            recipe.source != "family",
            name_key(recipe.name),
        )

    left.sort(key=rank)
    return Proposals(
        candidates=tuple(
            Candidate(
                recipe,
                notes=(
                    *_dislike_clauses(kitchen, week, on, recipe),
                    *_use_up(week, recipe),
                ),
            )
            for recipe in left[:count]
        )
    )


# --- the plan -------------------------------------------------------------------------


def explain_plan(kitchen: Kitchen, week: Week) -> dict[str, Any]:
    """The week as it stands: its status, and each night with who eats and why."""
    return {
        "start_date": week.start_date.isoformat(),
        "status": week.status,
        "slots": [
            {
                "date": slot.date.isoformat(),
                "weekday": WEEK_DAYS[slot.date.weekday()],
                "kind": slot.kind,
                "recipe": slot.recipe,
                "servings": slot.servings,
                "locked": slot.locked,
                "rationale": slot.rationale,
                "attendance": sorted(attendance(kitchen, week, slot.date)),
            }
            for slot in week.slots
        ],
    }


# --- the context (KA-4) ---------------------------------------------------------------


def week_context(
    kitchen: Kitchen, week: Week, now: datetime, budget_chars: int
) -> dict[str, Any]:
    """Everything a planner reads of the week, in one object of at most `budget_chars`.

    While its JSON is longer it drops, in this order: the ratings older than
    two weeks before the week, every `likes`, the people not eating this
    week, and the pantry items past the first twenty. The goals, the
    attendance, the slots and every attendee's restrictions are never
    dropped.
    """
    plan = explain_plan(kitchen, week)
    by_date = {
        slot.date.isoformat(): sorted(attendance(kitchen, week, slot.date))
        for slot in week.slots
    }
    eating = {name for names in by_date.values() for name in names}
    start = week.start_date
    below: list[dict[str, Any]] = []
    for item in kitchen.pantry:
        if not below_target(item):
            continue
        status = pantry_status(kitchen, item, now)
        below.append(
            {
                "ingredient": item.ingredient,
                "level": status.level,
                "age_days": status.age_days,
            }
        )
    context: dict[str, Any] = {
        "start_date": plan["start_date"],
        "status": plan["status"],
        "goals": week.goals.to_json(),
        "attendance": by_date,
        "slots": plan["slots"],
        "people": [
            {
                "name": person.display_name,
                "restrictions": list(person.restrictions),
                "dislikes": list(person.dislikes),
                "likes": list(person.likes),
            }
            for person in kitchen.people
        ],
        "pantry_below_target": below,
        "ratings": [
            {
                "recipe": recipe.name,
                "thumbs": rating.thumbs,
                "person": rating.person,
                "week": rating.week.isoformat(),
            }
            for recipe in kitchen.recipes
            for rating in recipe.ratings
            if rating.week >= start - timedelta(weeks=RATING_WEEKS)
        ],
    }

    def recent_ratings() -> None:
        oldest = (start - timedelta(weeks=TRIMMED_RATING_WEEKS)).isoformat()
        context["ratings"] = [
            rating for rating in context["ratings"] if rating["week"] >= oldest
        ]

    def no_likes() -> None:
        for person in context["people"]:
            person.pop("likes", None)

    def attendees_only() -> None:
        context["people"] = [
            person for person in context["people"] if person["name"] in eating
        ]

    def short_pantry() -> None:
        context["pantry_below_target"] = below[:TRIMMED_PANTRY]

    for trim in (recent_ratings, no_likes, attendees_only, short_pantry):
        if len(dumps(context)) <= budget_chars:
            break
        trim()
    return context
