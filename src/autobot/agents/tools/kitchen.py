"""The ten kitchen tools: Mother's door to the kitchen skill (KA-3 to KA-7). No drawing.

Each runner checks the call's arguments against the tool's catalogue
parameters, reads the kitchen store of the face's process, and either
answers from a computation of `autobot.kitchen.planning` and the views, or
calls exactly one operation of the store (KA-5). A tool checks nothing the
operation checks: a refusal is the operation's own line, raised unchanged,
which the tool loop writes as `error: <line>` (TK-6).

Who asked is the session's to say (KA-13): the journal's tag comes from the
tool context's session view. A result is short text or one small JSON
object, and never holds a journal line, a path, a version or a device's
address (KA-7).

`week_table` turns a result that describes a week into the one `table` item
Mother's answer shows (KA-16): code builds it, not the model.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from autobot.agents.response import KIND_TABLE, Content
from autobot.agents.tools.registry import (
    ToolContext,
    ToolError,
    ToolRunner,
    check_arguments,
)
from autobot.config import (
    TOOL_ADD_EXPERIMENT_RECIPE,
    TOOL_ADD_EXTRA_ITEM,
    TOOL_EXPLAIN_PLAN,
    TOOL_GET_WEEK_CONTEXT,
    TOOL_PANTRY_QUERY,
    TOOL_PROPOSE_ALTERNATIVES,
    TOOL_SEARCH_RECIPES,
    TOOL_SET_PANTRY_LEVEL,
    TOOL_SET_SLOT,
    TOOL_SWAP_SLOTS,
)
from autobot.kitchen import operations
from autobot.kitchen.models import (
    Asker,
    Household,
    PlanSlot,
    Recipe,
    Week,
    name_key,
    parse_date,
)
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.planning import (
    DEFAULT_ALTERNATIVES,
    dumps,
    explain_plan,
    propose_alternatives,
    rating_summary,
    week_context,
)
from autobot.kitchen.store import KitchenStore
from autobot.kitchen.views import (
    below_target,
    current_week_start,
    load_kitchen,
    pantry_status,
)

NO_HOUSEHOLD = "there is no household yet: import a seed first"
NO_WEEK = "there is no week starting {start}"
MAX_RECIPES = 10
# A night's kind, in words, where it has no recipe.
KIND_WORDS = {
    "cook": "nothing planned",
    "leftovers": "leftovers",
    "eat_out": "eating out",
    "not_home": "nobody home",
}
WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
# The mark of a locked night in the table's Note: one every screen draws alike.
LOCK_MARK = "*"
TABLE_COLUMNS = ("Day", "Dinner", "Who", "Note")
# The session's tag where a face has no session of its own: the room's voice.
ROOM_ASKER = Asker(source="voice", device="room")


# --- what every runner needs ------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Call:
    """One call: the store, who asked, the clock and the household, read once."""

    context: ToolContext
    store: KitchenStore
    household: Household
    asker: Asker

    def today(self) -> date:
        return self.context.kitchen_now().astimezone(self.household.zone()).date()

    def week_of(self, on: date) -> date:
        """The start of the week that holds a date."""
        return current_week_start(self.household, on)

    def start(self, given: object) -> date:
        """The week a `week` argument names; this week when it names none."""
        if given:
            return parse_date(given, "week", "week")
        return self.week_of(self.today())

    def week(self, start: date) -> Week:
        week = self.store.read_week(start)[1]
        if week is None:
            raise ToolError(NO_WEEK.format(start=start.isoformat()))
        return week


def _call(context: ToolContext) -> _Call:
    store = context.kitchen_store()
    household = store.read_household()[1]
    if household is None:
        raise ToolError(NO_HOUSEHOLD)
    asker = context.session_asker() or ROOM_ASKER
    if not asker.person:
        # Nobody named: the household's owner asked (KS-7).
        asker = dataclasses.replace(asker, person=household.owner)
    return _Call(context, store, household, asker)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def dinner(slot: PlanSlot | Mapping[str, Any]) -> str:
    """A night's dinner in words: its recipe, or its kind."""
    recipe = slot.recipe if isinstance(slot, PlanSlot) else slot.get("recipe")
    kind = slot.kind if isinstance(slot, PlanSlot) else str(slot.get("kind", "cook"))
    if kind == "leftovers" and recipe:
        return f"leftovers of {recipe}"
    return str(recipe) if recipe else KIND_WORDS.get(kind, kind)


def slot_line(slot: PlanSlot) -> str:
    """One written night as a short line: "Tuesday: Chicken tacos, 4 servings"."""
    line = f"{WEEKDAYS[slot.date.weekday()]}: {dinner(slot)}"
    if slot.recipe:
        plural = "" if slot.servings == 1 else "s"
        line += f", {slot.servings} serving{plural}"
    return line


def _slot_of(week: Week, on: date) -> PlanSlot:
    return next(slot for slot in week.slots if slot.date == on)


def _split(text: object) -> list[str]:
    """A list argument: one text with `;` between its items (plan choice 6)."""
    return [
        " ".join(item.split()) for item in str(text or "").split(";") if item.strip()
    ]


# --- the reading tools ------------------------------------------------------------------


def _get_week_context(call: _Call, args: Mapping[str, Any]) -> str:
    start = call.start(args.get("week"))
    clock = call.context.kitchen_now
    # A week nobody has opened yet is made, so that it can be planned.
    week = operations.get_or_create_week(call.store, call.asker, clock, start)
    budget = call.context.config.server.llm_context // 4 * 4
    return dumps(week_context(load_kitchen(call.store), week, clock(), budget))


def _recipe_json(recipe: Recipe) -> dict[str, Any]:
    return {
        "name": recipe.name,
        "cuisine_tags": list(recipe.cuisine_tags),
        "effort": recipe.effort,
        "source": recipe.source,
        "rating": rating_summary(recipe),
    }


def _search_recipes(call: _Call, args: Mapping[str, Any]) -> str:
    cuisine = name_key(str(args.get("cuisine", "")))
    text = name_key(str(args.get("text", "")))
    effort, source = args.get("effort"), args.get("source")
    found = [
        recipe
        for recipe in call.store.read_recipes()[1]
        if (not cuisine or cuisine in {name_key(tag) for tag in recipe.cuisine_tags})
        and (not effort or recipe.effort == effort)
        and (not source or recipe.source == source)
        and (not text or text in name_key(recipe.name))
    ]
    found.sort(key=lambda recipe: name_key(recipe.name))
    return dumps({"recipes": [_recipe_json(recipe) for recipe in found[:MAX_RECIPES]]})


def _propose_alternatives(call: _Call, args: Mapping[str, Any]) -> str:
    on = parse_date(args["date"], "date", "date")
    week = call.week(call.week_of(on))
    found = propose_alternatives(
        load_kitchen(call.store), week, on, int(args.get("n", DEFAULT_ALTERNATIVES))
    )
    return dumps(
        {
            "date": on.isoformat(),
            "alternatives": [candidate.to_json() for candidate in found.candidates],
            "reason": found.reason,
        }
    )


def _pantry_query(call: _Call, args: Mapping[str, Any]) -> str:
    kitchen = load_kitchen(call.store)
    now = call.context.kitchen_now()
    asked = args.get("ingredient")
    if not asked:
        return dumps(
            {
                "below_target": [
                    {
                        "ingredient": item.ingredient,
                        "level": status.level,
                        "age_days": status.age_days,
                    }
                    for item in kitchen.pantry
                    if below_target(item)
                    for status in (pantry_status(kitchen, item, now),)
                ]
            }
        )
    # An uncertain name is refused with the closest names, as a write is (KS-20).
    ingredient = operations._resolved(kitchen.ingredients, str(asked))
    item = kitchen.pantry_item(ingredient.canonical_name)
    status = pantry_status(kitchen, item, now) if item is not None else None
    if status is None or not status.tracked:
        return dumps({"ingredient": ingredient.canonical_name, "tracked": False})
    return dumps(
        {
            "ingredient": ingredient.canonical_name,
            "level": status.level,
            "age_days": status.age_days,
            "person": status.person,
        }
    )


def _explain_plan(call: _Call, args: Mapping[str, Any]) -> str:
    week = call.week(call.start(args.get("week")))
    return dumps(explain_plan(load_kitchen(call.store), week))


# --- the writing tools: one operation each (KA-5) ---------------------------------------


def _report(call: _Call, on: date, slot: PlanSlot | None, refused: str = "") -> None:
    """Tell the kitchen page's turn, when the session runs one (KW-6)."""
    turn = call.context.session_turn()
    if turn is not None:
        turn.slot(on, None if slot is None else slot.to_json(), refused)


def _set_slot(call: _Call, args: Mapping[str, Any]) -> str:
    on = parse_date(args["date"], "date", "date")
    try:
        week = operations.set_slot(
            call.store,
            call.asker,
            call.context.kitchen_now,
            call.week_of(on),
            on,
            str(args["kind"]),
            args.get("recipe"),
            str(args.get("rationale", "")),
            args.get("servings"),
        )
    except KitchenRefused as refused:
        _report(call, on, None, str(refused))
        raise
    slot = _slot_of(week, on)
    _report(call, on, slot)
    return slot_line(slot)


def _swap_slots(call: _Call, args: Mapping[str, Any]) -> str:
    date_a = parse_date(args["date_a"], "date_a", "date_a")
    date_b = parse_date(args["date_b"], "date_b", "date_b")
    try:
        week = operations.swap_slots(
            call.store,
            call.asker,
            call.context.kitchen_now,
            call.week_of(date_a),
            date_a,
            date_b,
        )
    except KitchenRefused as refused:
        _report(call, date_a, None, str(refused))
        raise
    slots = [_slot_of(week, on) for on in (date_a, date_b)]
    for slot in slots:
        _report(call, slot.date, slot)
    return ". ".join(slot_line(slot) for slot in slots)


def _part(text: str, call: _Call) -> dict[str, Any]:
    """One ingredient of a new recipe, written "quantity unit ingredient"."""
    words = text.split()
    qty = 1.0
    try:
        qty = float(words[0])
        words = words[1:]
    except (ValueError, IndexError):
        pass
    ingredients = call.store.read_ingredients()[1]

    def known(name: str) -> str | None:
        found = operations.match_ingredient(ingredients, name).ingredient
        return found.canonical_name if found is not None and name else None

    whole = " ".join(words)
    # With no unit the words are all the ingredient's; else the first is the unit.
    name = known(whole)
    unit = ""
    if name is None and len(words) > 1:
        unit, rest = words[0], " ".join(words[1:])
        name = known(rest) or rest
    return {"ingredient": name or whole, "qty": qty, "unit": unit}


def _add_experiment_recipe(call: _Call, args: Mapping[str, Any]) -> str:
    recipe = Recipe.from_json(
        {
            "name": " ".join(str(args["name"]).split()),
            "cuisine_tags": _split(args["cuisine_tags"]),
            "effort": args["effort"],
            "servings_base": args["servings_base"],
            "ingredients": [_part(item, call) for item in _split(args["ingredients"])],
            "steps": [{"text": step} for step in _split(args["steps"])],
            "trigger_tags": _split(args.get("trigger_tags")),
        }
    )
    added = operations.add_experiment_recipe(
        call.store, call.asker, call.context.kitchen_now, recipe
    )
    return f"{added.name}, added as an experiment"


def _add_extra_item(call: _Call, args: Mapping[str, Any]) -> str:
    start = call.week_of(call.today())
    clock = call.context.kitchen_now
    # The list is the current week's; the week is made when there is none,
    # as the lists skill makes it (TK-7).
    operations.get_or_create_week(call.store, call.asker, clock, start)
    text = " ".join(str(args["text"]).split())
    operations.add_extra_item(
        call.store, call.asker, clock, start, text, args.get("is_produce")
    )
    return f"{_capital(text)}, on the list"


def _set_pantry_level(call: _Call, args: Mapping[str, Any]) -> str:
    item = operations.observe_pantry(
        call.store,
        call.asker,
        call.context.kitchen_now,
        str(args["ingredient"]),
        args["level"],
    )
    return f"{_capital(item.ingredient)}: {item.observations[-1].level}"


_CALLS: Mapping[str, Callable[[_Call, Mapping[str, Any]], str]] = {
    TOOL_GET_WEEK_CONTEXT: _get_week_context,
    TOOL_SEARCH_RECIPES: _search_recipes,
    TOOL_PROPOSE_ALTERNATIVES: _propose_alternatives,
    TOOL_SET_SLOT: _set_slot,
    TOOL_SWAP_SLOTS: _swap_slots,
    TOOL_ADD_EXPERIMENT_RECIPE: _add_experiment_recipe,
    TOOL_ADD_EXTRA_ITEM: _add_extra_item,
    TOOL_SET_PANTRY_LEVEL: _set_pantry_level,
    TOOL_PANTRY_QUERY: _pantry_query,
    TOOL_EXPLAIN_PLAN: _explain_plan,
}


def make(name: str, context: ToolContext) -> ToolRunner:
    """The runner of the kitchen tool `name`."""
    handler = _CALLS[name]

    def run(arguments: Mapping[str, Any]) -> str:
        # The entry is read at each call, so an edit of the catalogue holds at once.
        entry = context.config.tool(name)
        # A refusal of the store is raised as it is: its own line (KA-5, KA-7).
        return handler(_call(context), check_arguments(entry, arguments))

    return run


# --- the content (KA-16) ----------------------------------------------------------------


def week_table(result: str) -> Content | None:
    """The week a result describes, as one `table` item; None when it describes none."""
    try:
        week = json.loads(result)
    except ValueError:
        return None
    if not isinstance(week, dict) or not isinstance(week.get("slots"), list):
        return None
    rows: list[tuple[str, ...]] = []
    for slot in week["slots"]:
        if not isinstance(slot, dict):
            return None
        try:
            day = WEEKDAYS[date.fromisoformat(str(slot.get("date"))).weekday()]
        except ValueError:
            return None
        note = str(slot.get("rationale") or "")
        if slot.get("locked"):
            note = f"{LOCK_MARK} {note}".rstrip()
        who = ", ".join(str(name).split()[0] for name in slot.get("attendance") or [])
        rows.append((day, _capital(dinner(slot)), who, note))
    caption = f"week of {week.get('start_date', '')} ({week.get('status', '')})"
    return Content(KIND_TABLE, columns=TABLE_COLUMNS, rows=tuple(rows), caption=caption)
