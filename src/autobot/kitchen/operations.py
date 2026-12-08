"""The kitchen's operations: the one API through which anything changes the store.

Every operation takes a `KitchenStore`, the `Asker` and a clock, then its own
arguments. It loads what it needs, checks it, and either raises
`KitchenRefused` with one line or makes exactly one write and then one journal
line (KS-16). `import_seed` is the one exception: it writes each of the five
collections, with a journal line for each. Every check of KS-17 to KS-23 is
here, in the code, and is no prompt's job.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from autobot.kitchen.models import (
    CATEGORIES,
    SLOT_KINDS,
    THUMBS,
    WEEK_DAYS,
    Asker,
    Clock,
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
    Rating,
    Recipe,
    Week,
    check_level,
    check_unique,
    item_key,
    name_key,
    parse_date,
)
from autobot.kitchen.store import (
    HOUSEHOLD_FILE,
    INGREDIENTS_FILE,
    PANTRY_FILE,
    PEOPLE_FILE,
    RECIPES_FILE,
    WEEKS_DIR,
    KitchenStore,
    week_file,
)
from autobot.kitchen.views import Kitchen, attendance, load_kitchen

# At or above this `difflib` ratio a name is taken as the ingredient (KS-20).
RESOLVE_THRESHOLD = 0.85


class KitchenRefused(KitchenError):
    """An operation refused, and wrote nothing. The message is one line."""


# --- the collections that are lists -------------------------------------------


@dataclass(frozen=True)
class _Collection[T]:
    """One list collection: its file, its read and write, and its documents' key."""

    file: str
    read: Callable[[KitchenStore], tuple[int, tuple[T, ...]]]
    write: Callable[[KitchenStore, Sequence[T], int], int]
    key: Callable[[T], str]
    parse: Callable[[object], T]
    to_json: Callable[[T], dict[str, Any]]


_PEOPLE = _Collection[Person](
    PEOPLE_FILE,
    lambda store: store.read_people(),
    lambda store, items, version: store.write_people(items, version),
    lambda person: person.display_name,
    Person.from_json,
    Person.to_json,
)
_INGREDIENTS = _Collection[Ingredient](
    INGREDIENTS_FILE,
    lambda store: store.read_ingredients(),
    lambda store, items, version: store.write_ingredients(items, version),
    lambda ingredient: ingredient.canonical_name,
    Ingredient.from_json,
    Ingredient.to_json,
)
_RECIPES = _Collection[Recipe](
    RECIPES_FILE,
    lambda store: store.read_recipes(),
    lambda store, items, version: store.write_recipes(items, version),
    lambda recipe: recipe.name,
    Recipe.from_json,
    Recipe.to_json,
)
_PANTRY = _Collection[PantryItem](
    PANTRY_FILE,
    lambda store: store.read_pantry(),
    lambda store, items, version: store.write_pantry(items, version),
    lambda item: item.ingredient,
    PantryItem.from_json,
    PantryItem.to_json,
)


def _journal(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    name: str,
    args: Mapping[str, Any],
    *,
    file: str,
    version: int,
    key: str | None,
    replaced: Any,
) -> None:
    store.append_journal(
        JournalLine(
            at=clock(),
            source=asker.source,
            person=asker.person,
            device=asker.device,
            operation={"name": name, "args": dict(args)},
            collection={"file": file, "version": version, "key": key},
            replaced=replaced,
        )
    )


def _put[T](
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    collection: _Collection[T],
    document: T,
    name: str,
    args: Mapping[str, Any],
) -> T:
    """Write one document into a list collection, in place of the one of its key."""
    version, items = collection.read(store)
    key = name_key(collection.key(document))
    old = next((item for item in items if name_key(collection.key(item)) == key), None)
    if old is None:
        new_items = [*items, document]
    else:
        new_items = [document if item is old else item for item in items]
    new_version = collection.write(store, new_items, version)
    _journal(
        store,
        asker,
        clock,
        name,
        args,
        file=collection.file,
        version=new_version,
        key=collection.key(document),
        replaced=None if old is None else collection.to_json(old),
    )
    return document


# --- cross-references ---------------------------------------------------------


def _check_owner(household: Household, people: Sequence[Person]) -> None:
    keys = {name_key(person.display_name) for person in people}
    if name_key(household.owner) not in keys:
        raise KitchenRefused(
            f"household: the owner '{household.owner}' is not a person"
        )


def _check_ingredient_names(ingredients: Sequence[Ingredient]) -> None:
    owners: dict[str, str] = {}
    for ingredient in ingredients:
        for name in ingredient.names():
            owner = owners.setdefault(name_key(name), ingredient.canonical_name)
            if owner != ingredient.canonical_name:
                raise KitchenRefused(
                    f"ingredient '{ingredient.canonical_name}': the name '{name}' is "
                    f"already '{owner}'"
                )


def _check_recipe(recipe: Recipe, ingredients: Sequence[Ingredient]) -> None:
    keys = {name_key(ingredient.canonical_name) for ingredient in ingredients}
    for part in recipe.ingredients:
        if name_key(part.ingredient) not in keys:
            raise KitchenRefused(
                f"recipe '{recipe.name}': unknown ingredient '{part.ingredient}'"
            )


def _check_pantry_item(item: PantryItem, ingredients: Sequence[Ingredient]) -> None:
    keys = {name_key(ingredient.canonical_name) for ingredient in ingredients}
    if name_key(item.ingredient) not in keys:
        raise KitchenRefused(f"pantry item '{item.ingredient}': unknown ingredient")


# --- the library --------------------------------------------------------------


def set_household(
    store: KitchenStore, asker: Asker, clock: Clock, household: Household
) -> Household:
    """Write the household. Its owner must be a person."""
    household = Household.from_json(household.to_json())
    _check_owner(household, store.read_people()[1])
    version, old = store.read_household()
    new_version = store.write_household(household, version)
    _journal(
        store,
        asker,
        clock,
        "set_household",
        {"household": household.to_json()},
        file=HOUSEHOLD_FILE,
        version=new_version,
        key=None,
        replaced=None if old is None else old.to_json(),
    )
    return household


def upsert_person(
    store: KitchenStore, asker: Asker, clock: Clock, person: Person
) -> Person:
    """Write one person, in place of the one of that name."""
    person = Person.from_json(person.to_json())
    return _put(
        store,
        asker,
        clock,
        _PEOPLE,
        person,
        "upsert_person",
        {"person": person.to_json()},
    )


def upsert_ingredient(
    store: KitchenStore, asker: Asker, clock: Clock, ingredient: Ingredient
) -> Ingredient:
    """Write one ingredient. None of its names may be another ingredient's."""
    ingredient = Ingredient.from_json(ingredient.to_json())
    key = name_key(ingredient.canonical_name)
    others = [
        item
        for item in store.read_ingredients()[1]
        if name_key(item.canonical_name) != key
    ]
    _check_ingredient_names([*others, ingredient])
    return _put(
        store,
        asker,
        clock,
        _INGREDIENTS,
        ingredient,
        "upsert_ingredient",
        {"ingredient": ingredient.to_json()},
    )


def upsert_recipe(
    store: KitchenStore, asker: Asker, clock: Clock, recipe: Recipe
) -> Recipe:
    """Write one recipe. Every ingredient it names must exist."""
    recipe = Recipe.from_json(recipe.to_json())
    _check_recipe(recipe, store.read_ingredients()[1])
    return _put(
        store,
        asker,
        clock,
        _RECIPES,
        recipe,
        "upsert_recipe",
        {"recipe": recipe.to_json()},
    )


def add_experiment_recipe(
    store: KitchenStore, asker: Asker, clock: Clock, recipe: Recipe
) -> Recipe:
    """Add a new recipe as an experiment; refuses a name that exists (KS-19).

    Adding it is allowed whatever its tags: planning it on a night meets the
    check of `set_slot`, as any recipe does.
    """
    recipe = Recipe.from_json(
        dataclasses.replace(recipe, source="experiment").to_json()
    )
    key = name_key(recipe.name)
    if any(name_key(item.name) == key for item in store.read_recipes()[1]):
        raise KitchenRefused(f"there is already a recipe called '{recipe.name}'")
    _check_recipe(recipe, store.read_ingredients()[1])
    return _put(
        store,
        asker,
        clock,
        _RECIPES,
        recipe,
        "add_experiment_recipe",
        {"recipe": recipe.to_json()},
    )


def upsert_pantry_item(
    store: KitchenStore, asker: Asker, clock: Clock, item: PantryItem
) -> PantryItem:
    """Write one pantry item. Its ingredient must exist."""
    item = PantryItem.from_json(item.to_json())
    _check_pantry_item(item, store.read_ingredients()[1])
    return _put(
        store,
        asker,
        clock,
        _PANTRY,
        item,
        "upsert_pantry_item",
        {"item": item.to_json()},
    )


def add_rating(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    recipe: str,
    week: date,
    thumbs: str,
    person: str | None = None,
) -> Recipe:
    """Append a rating to a recipe. It applies to an accepted week too (KS-22)."""
    if thumbs not in THUMBS:
        raise KitchenRefused(f"unknown thumbs '{thumbs}' (one of {', '.join(THUMBS)})")
    found = load_kitchen(store).recipe(recipe)
    if found is None:
        raise KitchenRefused(f"there is no recipe called '{recipe}'")
    rating = Rating(week=week, thumbs=thumbs, at=clock(), person=person or None)
    rated = dataclasses.replace(found, ratings=(*found.ratings, rating))
    args = {
        "recipe": found.name,
        "week": week.isoformat(),
        "thumbs": thumbs,
        "person": person,
    }
    return _put(store, asker, clock, _RECIPES, rated, "add_rating", args)


# --- resolution ---------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    """An ingredient a text might mean, and how close its nearest name is."""

    ingredient: Ingredient
    confidence: float


@dataclass(frozen=True)
class Resolution:
    """What a text resolved to (KS-20).

    `ingredient` is set when the confidence is at least `RESOLVE_THRESHOLD`.
    Below it, `ingredient` is None and `candidates` holds the three closest.
    """

    text: str
    ingredient: Ingredient | None
    confidence: float
    candidates: tuple[Candidate, ...] = ()


def match_ingredient(ingredients: Sequence[Ingredient], text: str) -> Resolution:
    """Resolve a text against the names and aliases of the ingredients given."""
    wanted = name_key(text)
    scored: list[Candidate] = []
    for ingredient in ingredients:
        keys = [name_key(name) for name in ingredient.names()]
        if wanted in keys:
            return Resolution(text=text, ingredient=ingredient, confidence=1.0)
        best = max(SequenceMatcher(None, wanted, key).ratio() for key in keys)
        scored.append(Candidate(ingredient=ingredient, confidence=best))
    scored.sort(key=lambda candidate: candidate.confidence, reverse=True)
    if scored and scored[0].confidence >= RESOLVE_THRESHOLD:
        return Resolution(
            text=text, ingredient=scored[0].ingredient, confidence=scored[0].confidence
        )
    return Resolution(
        text=text,
        ingredient=None,
        confidence=scored[0].confidence if scored else 0.0,
        candidates=tuple(scored[:3]),
    )


def resolve_ingredient(
    store: KitchenStore, asker: Asker, clock: Clock, text: str
) -> Resolution:
    """Which ingredient a text means, with a confidence. Reads only (KS-20)."""
    return match_ingredient(store.read_ingredients()[1], text)


def _resolved(ingredients: Sequence[Ingredient], text: str) -> Ingredient:
    """The ingredient a text means, or a refusal naming the candidates."""
    resolution = match_ingredient(ingredients, text)
    if resolution.ingredient is not None:
        return resolution.ingredient
    names = [candidate.ingredient.canonical_name for candidate in resolution.candidates]
    if not names:
        raise KitchenRefused(
            f"not sure which ingredient '{text}' is: there are no ingredients"
        )
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
    raise KitchenRefused(f"not sure which ingredient '{text}' is: {listed}?")


# --- the pantry ---------------------------------------------------------------


def observe_pantry(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    ingredient_text: str,
    level: str | int,
) -> PantryItem:
    """Append an observation to an ingredient's pantry item (KS-21).

    The item is made on first mention, tracking a level with a `half` target.
    Nothing else is written: `low` or `out` puts the item on the shopping
    list because it is then below target.
    """
    ingredient = _resolved(store.read_ingredients()[1], ingredient_text)
    key = name_key(ingredient.canonical_name)
    item = next(
        (item for item in store.read_pantry()[1] if name_key(item.ingredient) == key),
        PantryItem(ingredient=ingredient.canonical_name),
    )
    try:
        checked = check_level(
            item.tracking, level, f"pantry item '{item.ingredient}'", "level"
        )
    except KitchenError as error:
        raise KitchenRefused(str(error)) from None
    observation = Observation(
        level=checked, at=clock(), source=asker.source, person=asker.person
    )
    observed = dataclasses.replace(item, observations=(*item.observations, observation))
    args = {"ingredient_text": ingredient_text, "level": checked}
    return _put(store, asker, clock, _PANTRY, observed, "observe_pantry", args)


# --- the week -----------------------------------------------------------------


def _week(store: KitchenStore, start_date: date) -> tuple[int, Week]:
    version, week = store.read_week(start_date)
    if week is None:
        raise KitchenRefused(f"there is no week starting {start_date.isoformat()}")
    return version, week


def _draft(store: KitchenStore, start_date: date) -> tuple[int, Week]:
    version, week = _week(store, start_date)
    if week.status == "accepted":
        raise KitchenRefused(f"week {start_date.isoformat()} is accepted")
    return version, week


def _slot(week: Week, on: date) -> PlanSlot:
    slot = week.slot(on)
    if slot is None:
        raise KitchenRefused(
            f"{on.isoformat()} is not in the week starting {week.start_date.isoformat()}"
        )
    return slot


def _with_slots(week: Week, *slots: PlanSlot) -> Week:
    by_date = {slot.date: slot for slot in slots}
    return dataclasses.replace(
        week, slots=tuple(by_date.get(slot.date, slot) for slot in week.slots)
    )


def _save_week(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    name: str,
    args: Mapping[str, Any],
    version: int,
    old: Week | None,
    new: Week,
) -> Week:
    new = Week.from_json(new.to_json())
    new_version = store.write_week(new.start_date, new, version)
    _journal(
        store,
        asker,
        clock,
        name,
        {"week": new.start_date.isoformat(), **args},
        file=week_file(new.start_date),
        version=new_version,
        key=new.start_date.isoformat(),
        replaced=None if old is None else old.to_json(),
    )
    return new


def _clash(
    kitchen: Kitchen, week: Week, on: date, recipe: Recipe
) -> tuple[str, str] | None:
    """The first person eating that night whose restrictions the recipe meets (KS-17)."""
    eating = attendance(kitchen, week, on)
    tags = {name_key(tag) for tag in recipe.trigger_tags}
    for person in kitchen.people:
        if person.display_name not in eating:
            continue
        for restriction in person.restrictions:
            if name_key(restriction) in tags:
                return person.display_name, restriction
    return None


def _refuse_clash(kitchen: Kitchen, week: Week, on: date, recipe: Recipe) -> None:
    clash = _clash(kitchen, week, on, recipe)
    if clash is not None:
        person, tag = clash
        raise KitchenRefused(
            f"{recipe.name} on {on.isoformat()} is tagged {tag}, which {person} must not eat"
        )


def _dislike_clauses(
    kitchen: Kitchen, week: Week, on: date, recipe: Recipe
) -> list[str]:
    """One clause per dislike of a person eating that night that the recipe meets (KS-18)."""
    eating = attendance(kitchen, week, on)
    tags = {
        name_key(tag)
        for tag in (
            *recipe.cuisine_tags,
            *recipe.trigger_tags,
            *(part.ingredient for part in recipe.ingredients),
        )
    }
    return [
        f"{person.display_name} dislikes {dislike}"
        for person in kitchen.people
        if person.display_name in eating
        for dislike in person.dislikes
        if name_key(dislike) in tags
    ]


def get_or_create_week(
    store: KitchenStore, asker: Asker, clock: Clock, start_date: date
) -> Week:
    """The week starting that date, made new when there is none (KS-12).

    Refuses a date that is not on the household's `week_start` day. A week
    that exists is returned and nothing is written.
    """
    household = store.read_household()[1]
    if household is None:
        raise KitchenRefused("there is no household yet: import a seed first")
    day = WEEK_DAYS[start_date.weekday()]
    if day != household.week_start:
        raise KitchenRefused(
            f"{start_date.isoformat()} is a {day}, and a week starts on {household.week_start}"
        )
    version, week = store.read_week(start_date)
    if week is not None:
        return week
    return _save_week(
        store,
        asker,
        clock,
        "get_or_create_week",
        {},
        version,
        None,
        Week.new(start_date),
    )


def set_goals(
    store: KitchenStore, asker: Asker, clock: Clock, week: date, goals: Goals
) -> Week:
    """Write the week's goals. Refuses an accepted week."""
    version, old = _draft(store, week)
    new = dataclasses.replace(old, goals=goals)
    return _save_week(
        store, asker, clock, "set_goals", {"goals": goals.to_json()}, version, old, new
    )


def set_override(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    week: date,
    person: str,
    on: date,
    home: bool,
) -> Week:
    """Write one attendance override. Refuses an accepted week.

    It also refuses to seat a person at a planned dinner whose recipe meets
    their restrictions, naming the date, the recipe, the person and the tag.
    """
    version, old = _draft(store, week)
    slot = _slot(old, on)
    kitchen = load_kitchen(store)
    found = kitchen.person(person)
    if found is None:
        raise KitchenRefused(f"there is no person called '{person}'")
    recipe = kitchen.recipe(slot.recipe) if slot.recipe else None
    if home and recipe is not None:
        tags = {name_key(tag) for tag in recipe.trigger_tags}
        for restriction in found.restrictions:
            if name_key(restriction) in tags:
                raise KitchenRefused(
                    f"{found.display_name} cannot be home on {on.isoformat()}: {recipe.name} "
                    f"is tagged {restriction}, which {found.display_name} must not eat"
                )
    key = name_key(found.display_name)
    kept = tuple(
        item
        for item in old.overrides
        if not (item.date == on and name_key(item.person) == key)
    )
    override = Override(person=found.display_name, date=on, home=home)
    new = dataclasses.replace(old, overrides=(*kept, override))
    args = {"person": found.display_name, "date": on.isoformat(), "home": home}
    return _save_week(store, asker, clock, "set_override", args, version, old, new)


def set_slot(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    week: date,
    on: date,
    kind: str,
    recipe: str | None = None,
    rationale: str = "",
    servings: int | None = None,
) -> Week:
    """Write one slot (KS-17, KS-18).

    Refuses an accepted week, a locked slot, `cook` with no recipe, a recipe
    that does not exist, and a recipe whose `trigger_tags` meet the
    restrictions of anybody eating that night. A dislike of somebody eating
    that night never refuses: it is appended to the rationale. `servings`
    defaults to the number of people eating.
    """
    version, old = _draft(store, week)
    slot = _slot(old, on)
    if slot.locked:
        raise KitchenRefused(f"slot {on.isoformat()} is locked")
    if kind not in SLOT_KINDS:
        raise KitchenRefused(f"unknown kind '{kind}' (one of {', '.join(SLOT_KINDS)})")
    if kind == "cook" and not recipe:
        raise KitchenRefused(f"slot {on.isoformat()}: a cook slot needs a recipe")
    if kind in ("eat_out", "not_home") and recipe:
        raise KitchenRefused(f"slot {on.isoformat()}: a {kind} slot takes no recipe")
    if servings is not None and servings < 0:
        raise KitchenRefused(f"slot {on.isoformat()}: servings cannot be below zero")
    kitchen = load_kitchen(store)
    found: Recipe | None = None
    if recipe:
        found = kitchen.recipe(recipe)
        if found is None:
            raise KitchenRefused(f"there is no recipe called '{recipe}'")
        _refuse_clash(kitchen, old, on, found)
        clauses = _dislike_clauses(kitchen, old, on, found)
        rationale = "; ".join([*([rationale] if rationale else []), *clauses])
    if servings is None:
        servings = len(attendance(kitchen, old, on))
    new_slot = PlanSlot(
        date=on,
        kind=kind,
        recipe=found.name if found else None,
        servings=servings,
        rationale=rationale,
        locked=False,
    )
    args = {
        "date": on.isoformat(),
        "kind": kind,
        "recipe": new_slot.recipe,
        "rationale": rationale,
        "servings": servings,
    }
    return _save_week(
        store, asker, clock, "set_slot", args, version, old, _with_slots(old, new_slot)
    )


def swap_slots(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    week: date,
    date_a: date,
    date_b: date,
) -> Week:
    """Exchange two slots' kind, recipe, servings and rationale.

    Refuses an accepted week and a locked slot, and runs the restriction
    check of `set_slot` for each recipe on its new date.
    """
    version, old = _draft(store, week)
    slot_a, slot_b = _slot(old, date_a), _slot(old, date_b)
    for slot in (slot_a, slot_b):
        if slot.locked:
            raise KitchenRefused(f"slot {slot.date.isoformat()} is locked")
    kitchen = load_kitchen(store)
    for moved, on in ((slot_a, date_b), (slot_b, date_a)):
        recipe = kitchen.recipe(moved.recipe) if moved.recipe else None
        if recipe is not None:
            _refuse_clash(kitchen, old, on, recipe)
    new_a = dataclasses.replace(slot_b, date=slot_a.date, locked=False)
    new_b = dataclasses.replace(slot_a, date=slot_b.date, locked=False)
    args = {"date_a": date_a.isoformat(), "date_b": date_b.isoformat()}
    return _save_week(
        store,
        asker,
        clock,
        "swap_slots",
        args,
        version,
        old,
        _with_slots(old, new_a, new_b),
    )


def lock_slot(
    store: KitchenStore, asker: Asker, clock: Clock, week: date, on: date, locked: bool
) -> Week:
    """Set or lift the pin on a slot. Refuses an accepted week."""
    version, old = _draft(store, week)
    slot = dataclasses.replace(_slot(old, on), locked=locked)
    args = {"date": on.isoformat(), "locked": locked}
    return _save_week(
        store, asker, clock, "lock_slot", args, version, old, _with_slots(old, slot)
    )


def add_extra_item(
    store: KitchenStore,
    asker: Asker,
    clock: Clock,
    week: date,
    text: str,
    is_produce: bool | None = None,
    ingredient: str | None = None,
    category: str | None = None,
) -> Week:
    """Add an extra item to the week's shopping list. It applies to an accepted week.

    With an `ingredient`, the text is resolved as KS-20 says, refusing when
    it is uncertain, and the category and `is_produce` default to the
    ingredient's. The category otherwise defaults to `other`.
    """
    version, old = _week(store, week)
    if not text.strip():
        raise KitchenRefused("an extra item needs its text")
    if category is not None and category not in CATEGORIES:
        raise KitchenRefused(
            f"unknown category '{category}' (one of {', '.join(CATEGORIES)})"
        )
    found = _resolved(store.read_ingredients()[1], ingredient) if ingredient else None
    item = ExtraItem(
        text=text,
        ingredient=found.canonical_name if found else None,
        category=category or (found.category if found else "other"),
        is_produce=is_produce
        if is_produce is not None
        else bool(found and found.is_produce),
    )
    new = dataclasses.replace(old, extra_items=(*old.extra_items, item))
    return _save_week(
        store,
        asker,
        clock,
        "add_extra_item",
        {"item": item.to_json()},
        version,
        old,
        new,
    )


def remove_extra_item(
    store: KitchenStore, asker: Asker, clock: Clock, week: date, text: str
) -> Week:
    """Remove the first extra item whose text matches, as items are compared (TK-8).

    It applies to an accepted week, as `add_extra_item` does (KS-22), and
    refuses with one line when no extra item matched.
    """
    version, old = _week(store, week)
    wanted = item_key(text)
    index = next(
        (
            number
            for number, item in enumerate(old.extra_items)
            if wanted and item_key(item.text) == wanted
        ),
        None,
    )
    if index is None:
        raise KitchenRefused(
            f"'{text}' is not an extra item of the week starting {week.isoformat()}"
        )
    kept = (*old.extra_items[:index], *old.extra_items[index + 1 :])
    new = dataclasses.replace(old, extra_items=kept)
    return _save_week(
        store, asker, clock, "remove_extra_item", {"text": text}, version, old, new
    )


def accept_week(store: KitchenStore, asker: Asker, clock: Clock, week: date) -> Week:
    """Freeze the week (KS-22).

    All seven slots are checked against the attendance as it stands now,
    because an edit to a person's presence or to a recipe's `trigger_tags`
    reaches a planned dinner without passing through `set_slot`. On a clash
    it refuses, naming the date, the recipe, the person and the tag.
    """
    version, old = _draft(store, week)
    kitchen = load_kitchen(store)
    for slot in old.slots:
        recipe = kitchen.recipe(slot.recipe) if slot.recipe else None
        if recipe is not None:
            _refuse_clash(kitchen, old, slot.date, recipe)
    new = dataclasses.replace(old, status="accepted")
    return _save_week(store, asker, clock, "accept_week", {}, version, old, new)


# --- undo ---------------------------------------------------------------------


def _restore[T](
    store: KitchenStore, collection: _Collection[T], key: str, replaced: Any
) -> tuple[int, Any]:
    """Put back, or take out, the document of that key; gives the version and what was there."""
    version, items = collection.read(store)
    wanted = name_key(key)
    current = next(
        (item for item in items if name_key(collection.key(item)) == wanted), None
    )
    kept = [item for item in items if item is not current]
    if replaced is not None:
        restored = collection.parse(replaced)
        if current is None:
            kept.append(restored)
        else:
            kept = [restored if item is current else item for item in items]
    new_version = collection.write(store, kept, version)
    return new_version, None if current is None else collection.to_json(current)


def undo(store: KitchenStore, asker: Asker, clock: Clock) -> JournalLine:
    """Revert the newest write of the asker's session (KS-23).

    It finds the newest journal line of `asker.device` that is not an `undo`
    and that no `undo` names, and restores what the line replaced, or removes
    the document the line made, as a new write at the current version. The
    line it reverted is returned. An undo is never undone.
    """
    if not asker.device:
        raise KitchenRefused("there is nothing to undo")
    lines = store.read_journal()
    undone = {
        line.operation.get("args", {}).get("line")
        for line in lines
        if line.name == "undo"
    }
    for number in range(len(lines), 0, -1):
        line = lines[number - 1]
        if line.device == asker.device and line.name != "undo" and number not in undone:
            break
    else:
        raise KitchenRefused("there is nothing to undo")

    file = str(line.collection["file"])
    key = line.collection.get("key")
    was: Any
    if file == HOUSEHOLD_FILE:
        version, household = store.read_household()
        restored = None if line.replaced is None else Household.from_json(line.replaced)
        new_version = store.write_household(restored, version)
        was = None if household is None else household.to_json()
    elif file.startswith(f"{WEEKS_DIR}/"):
        start = parse_date(key, "journal line", "key")
        version, week = store.read_week(start)
        new_version = store.write_week(
            start,
            None if line.replaced is None else Week.from_json(line.replaced),
            version,
        )
        was = None if week is None else week.to_json()
    else:
        collections: dict[str, _Collection[Any]] = {
            collection.file: collection
            for collection in (_PEOPLE, _INGREDIENTS, _RECIPES, _PANTRY)
        }
        if file not in collections or not isinstance(key, str):
            raise KitchenRefused(f"line {number} of the journal cannot be undone")
        new_version, was = _restore(store, collections[file], key, line.replaced)
    _journal(
        store,
        asker,
        clock,
        "undo",
        {"line": number},
        file=file,
        version=new_version,
        key=key if isinstance(key, str) else None,
        replaced=was,
    )
    return line


# --- the seed -----------------------------------------------------------------


@dataclass(frozen=True)
class Seed:
    """A whole seed, validated: the five collections and no weeks (KS-24)."""

    household: Household
    people: tuple[Person, ...]
    ingredients: tuple[Ingredient, ...]
    recipes: tuple[Recipe, ...]
    pantry: tuple[PantryItem, ...]


_SEED_KEYS = ("household", "people", "ingredients", "recipes", "pantry")


def parse_seed(value: object) -> Seed:
    """Validate a whole seed, or raise one line naming its first fault.

    Every shape, every name that must stand once, and every reference: the
    owner to a person, a recipe's ingredients and a pantry item's ingredient
    to the ingredients.
    """
    if not isinstance(value, dict):
        raise KitchenError("seed must be an object")
    for key in value:
        if key not in _SEED_KEYS:
            raise KitchenError(f"seed: unknown field '{key}'")
    if "household" not in value:
        raise KitchenError("seed: 'household' is missing")

    def items(key: str) -> list[Any]:
        found = value.get(key, [])
        if not isinstance(found, list):
            raise KitchenError(f"seed: '{key}' must be a list")
        return found

    household = Household.from_json(value["household"])
    people = tuple(Person.from_json(item) for item in items("people"))
    check_unique((person.display_name for person in people), "person")
    ingredients = tuple(Ingredient.from_json(item) for item in items("ingredients"))
    check_unique(
        (ingredient.canonical_name for ingredient in ingredients), "ingredient"
    )
    recipes = tuple(Recipe.from_json(item) for item in items("recipes"))
    check_unique((recipe.name for recipe in recipes), "recipe")
    pantry = tuple(PantryItem.from_json(item) for item in items("pantry"))
    check_unique((item.ingredient for item in pantry), "pantry item")
    _check_owner(household, people)
    _check_ingredient_names(ingredients)
    for recipe in recipes:
        _check_recipe(recipe, ingredients)
    for item in pantry:
        _check_pantry_item(item, ingredients)
    return Seed(
        household=household,
        people=people,
        ingredients=ingredients,
        recipes=recipes,
        pantry=pantry,
    )


def import_seed(store: KitchenStore, asker: Asker, clock: Clock, seed: Seed) -> None:
    """Write the five collections from a seed, replacing what was there (KS-24).

    Each is written against the version read at the start, and each write has
    its own journal line, with `source = "import"`, no person and no device,
    and `replaced` holding the collection as it was. Weeks are left as they
    are.
    """
    importer = Asker(source="import")
    household_version, old_household = store.read_household()
    people_version, old_people = store.read_people()
    ingredients_version, old_ingredients = store.read_ingredients()
    recipes_version, old_recipes = store.read_recipes()
    pantry_version, old_pantry = store.read_pantry()

    def journal(file: str, version: int, replaced: Any) -> None:
        _journal(
            store, importer, clock, "import_seed", {}, file=file, version=version, key=None,
            replaced=replaced,
        )  # fmt: skip

    def was[T](version: int, items: Sequence[T], to_json: Callable[[T], Any]) -> Any:
        return None if version == 0 else [to_json(item) for item in items]

    journal(
        HOUSEHOLD_FILE,
        store.write_household(seed.household, household_version),
        None if old_household is None else old_household.to_json(),
    )
    journal(
        PEOPLE_FILE,
        store.write_people(seed.people, people_version),
        was(people_version, old_people, Person.to_json),
    )
    journal(
        INGREDIENTS_FILE,
        store.write_ingredients(seed.ingredients, ingredients_version),
        was(ingredients_version, old_ingredients, Ingredient.to_json),
    )
    journal(
        RECIPES_FILE,
        store.write_recipes(seed.recipes, recipes_version),
        was(recipes_version, old_recipes, Recipe.to_json),
    )
    journal(
        PANTRY_FILE,
        store.write_pantry(seed.pantry, pantry_version),
        was(pantry_version, old_pantry, PantryItem.to_json),
    )
