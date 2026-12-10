"""The derived views: who eats, what to buy, and what the pantry was last said to hold.

Each is computed on every call from a `Kitchen`, a read-only snapshot of the
collections, and none is ever stored (KS-13 to KS-15). Nothing here takes a
store or a path, and nothing here writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo

from autobot.kitchen.models import (
    LEVELS,
    WEEK_DAYS,
    Household,
    Ingredient,
    Observation,
    PantryItem,
    Person,
    Recipe,
    Week,
    name_key,
)
from autobot.kitchen.store import KitchenStore


@dataclass(frozen=True)
class Kitchen:
    """The collections as they stood at one read."""

    household: Household | None = None
    people: tuple[Person, ...] = ()
    ingredients: tuple[Ingredient, ...] = ()
    recipes: tuple[Recipe, ...] = ()
    pantry: tuple[PantryItem, ...] = ()

    def person(self, name: str) -> Person | None:
        key = name_key(name)
        return next((p for p in self.people if name_key(p.display_name) == key), None)

    def ingredient(self, name: str) -> Ingredient | None:
        """The ingredient of that canonical name."""
        key = name_key(name)
        return next(
            (i for i in self.ingredients if name_key(i.canonical_name) == key), None
        )

    def recipe(self, name: str) -> Recipe | None:
        key = name_key(name)
        return next((r for r in self.recipes if name_key(r.name) == key), None)

    def pantry_item(self, ingredient: str) -> PantryItem | None:
        key = name_key(ingredient)
        return next((i for i in self.pantry if name_key(i.ingredient) == key), None)

    def zone(self) -> tzinfo:
        """The household's timezone; UTC while there is no household."""
        return self.household.zone() if self.household is not None else UTC


def load_kitchen(store: KitchenStore) -> Kitchen:
    """Read the five collections into one snapshot."""
    return Kitchen(
        household=store.read_household()[1],
        people=store.read_people()[1],
        ingredients=store.read_ingredients()[1],
        recipes=store.read_recipes()[1],
        pantry=store.read_pantry()[1],
    )


# --- attendance ---------------------------------------------------------------


def is_home(person: Person, week: Week, on: date) -> bool:
    """Whether the person eats at home on that date (KS-14).

    The first that applies decides: an override of the week, an `away_range`
    that covers the date, a `recurring` rule, a `default_home` rule; with no
    rule at all the person is home.
    """
    key = name_key(person.display_name)
    for override in week.overrides:
        if override.date == on and name_key(override.person) == key:
            return override.home
    for rule in person.presence:
        if (
            rule.kind == "away_range"
            and rule.start is not None
            and rule.until is not None
            and rule.start <= on <= rule.until
        ):
            return False
    for rule in person.presence:
        if rule.kind == "recurring" and rule.anchor_date is not None:
            return (week.start_date - rule.anchor_date).days // 7 % 2 == 0
    for rule in person.presence:
        if rule.kind == "default_home" and rule.home is not None:
            return rule.home
    return True


def current_week_start(household: Household, today: date) -> date:
    """The start of the week that holds `today`: the newest `week_start` day at or before it."""
    back = (today.weekday() - WEEK_DAYS.index(household.week_start)) % 7
    return today - timedelta(days=back)


def attendance(kitchen: Kitchen, week: Week, on: date) -> set[str]:
    """The names of the people eating on that date."""
    return {p.display_name for p in kitchen.people if is_home(p, week, on)}


# --- the shopping list --------------------------------------------------------


@dataclass(frozen=True)
class Quantity:
    qty: float
    unit: str


@dataclass(frozen=True)
class ShoppingLine:
    """One line of the list.

    `quantities` is what the week's recipes need, one entry per unit, and is
    empty for a line that is there only because the pantry is below target or
    because somebody added it. `reasons` says why the line is there: any of
    `recipe`, `below_target` and `extra`.
    """

    name: str
    category: str
    is_produce: bool
    quantities: tuple[Quantity, ...] = ()
    reasons: tuple[str, ...] = ()
    ingredient: str | None = None


@dataclass(frozen=True)
class ShoppingList:
    """The one shopping list, split in two, each sorted by category then name."""

    delivery: tuple[ShoppingLine, ...] = ()
    produce: tuple[ShoppingLine, ...] = ()


def newest(item: PantryItem) -> Observation | None:
    return item.observations[-1] if item.observations else None


def on_hand(item: PantryItem | None) -> bool:
    """Whether the pantry says there is some: a yes or no, not a quantity."""
    if item is None:
        return False
    observation = newest(item)
    if observation is None:
        return False
    if item.tracking == "count":
        return isinstance(observation.level, int) and observation.level > 0
    return observation.level not in ("low", "out")


def below_target(item: PantryItem) -> bool:
    """Whether the newest observation is below the item's target."""
    observation = newest(item)
    if observation is None:
        return False
    level, target = observation.level, item.target
    if isinstance(level, int) and isinstance(target, int):
        return level < target
    if isinstance(level, str) and isinstance(target, str):
        return level in ("low", "out") or LEVELS.index(level) < LEVELS.index(target)
    return False


def shopping_list(kitchen: Kitchen, week: Week) -> ShoppingList:
    """What to buy for the week (KS-14).

    The required ingredients of every `cook` slot's recipe, scaled and summed
    by ingredient and unit, less what is on hand, plus every pantry item
    below target, plus the week's extra items. One line per ingredient.
    """
    names: dict[str, str] = {}
    needs: dict[str, dict[str, float]] = {}
    for slot in week.slots:
        recipe = (
            kitchen.recipe(slot.recipe) if slot.kind == "cook" and slot.recipe else None
        )
        if recipe is None or slot.servings <= 0:
            continue
        scale = slot.servings / recipe.servings_base
        for part in recipe.ingredients:
            if part.optional:
                continue
            key = name_key(part.ingredient)
            names.setdefault(key, part.ingredient)
            units = needs.setdefault(key, {})
            units[part.unit] = units.get(part.unit, 0.0) + part.qty * scale

    reasons: dict[str, list[str]] = {}
    for key in needs:
        if not on_hand(kitchen.pantry_item(names[key])):
            reasons.setdefault(key, []).append("recipe")
    for item in kitchen.pantry:
        if below_target(item):
            key = name_key(item.ingredient)
            names.setdefault(key, item.ingredient)
            reasons.setdefault(key, []).append("below_target")

    lines: list[ShoppingLine] = []
    extra_keys: set[str] = set()
    for extra in week.extra_items:
        key = name_key(extra.ingredient) if extra.ingredient else ""
        if key and (key in reasons or key in extra_keys):
            if key in reasons and "extra" not in reasons[key]:
                reasons[key].append("extra")
            continue
        if key:
            extra_keys.add(key)
        lines.append(
            ShoppingLine(
                name=extra.text,
                category=extra.category,
                is_produce=extra.is_produce,
                reasons=("extra",),
                ingredient=extra.ingredient,
            )
        )
    for key, why in reasons.items():
        ingredient = kitchen.ingredient(names[key])
        lines.append(
            ShoppingLine(
                name=ingredient.canonical_name if ingredient else names[key],
                category=ingredient.category if ingredient else "other",
                is_produce=ingredient.is_produce if ingredient else False,
                quantities=tuple(
                    Quantity(qty=round(qty, 4), unit=unit)
                    for unit, qty in sorted(needs.get(key, {}).items())
                ),
                reasons=tuple(why),
                ingredient=ingredient.canonical_name if ingredient else names[key],
            )
        )

    lines.sort(key=lambda line: (line.category, name_key(line.name)))
    return ShoppingList(
        delivery=tuple(line for line in lines if not line.is_produce),
        produce=tuple(line for line in lines if line.is_produce),
    )


# --- the pantry ---------------------------------------------------------------


@dataclass(frozen=True)
class PantryStatus:
    """The newest observation of an item and its age (KS-15).

    `tracked` is false, and everything after it empty, for an item nobody
    has observed: it is "never tracked".
    """

    ingredient: str
    tracking: str
    target: str | int
    tracked: bool = False
    level: str | int | None = None
    at: datetime | None = None
    person: str = ""
    source: str = ""
    age_days: int | None = None


def pantry_status(kitchen: Kitchen, item: PantryItem, now: datetime) -> PantryStatus:
    """What the item was last said to hold, by whom, and how many days ago.

    The age is the difference in calendar days, both dates taken in the
    household's timezone.
    """
    observation = newest(item)
    if observation is None:
        return PantryStatus(
            ingredient=item.ingredient, tracking=item.tracking, target=item.target
        )
    zone = kitchen.zone()
    age = now.astimezone(zone).date() - observation.at.astimezone(zone).date()
    return PantryStatus(
        ingredient=item.ingredient,
        tracking=item.tracking,
        target=item.target,
        tracked=True,
        level=observation.level,
        at=observation.at,
        person=observation.person,
        source=observation.source,
        age_days=max(age.days, 0),
    )
