"""The kitchen's domain model: the shapes of KS-7 to KS-12 and the journal line.

Every shape is a frozen dataclass with `from_json`, which validates and raises
`KitchenError` with one line naming the first fault, and `to_json`, which
gives back what `from_json` reads. Dates are `datetime.date` and moments are
aware `datetime`s here, and ISO 8601 text in the files.

Nothing in this module reads a file, a clock or the network (KS-27).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

WEEK_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CATEGORIES = (
    "produce",
    "protein",
    "dairy",
    "pantry",
    "spice",
    "frozen",
    "bakery",
    "household",
    "other",
)
EFFORTS = ("quick", "normal", "project")
RECIPE_SOURCES = ("family", "experiment")
SLOT_KINDS = ("cook", "leftovers", "eat_out", "not_home")
WEEK_STATUSES = ("draft", "accepted")
# From the emptiest to the fullest: a level is below another when it stands
# earlier here (KS-14).
LEVELS = ("out", "low", "1/4", "half", "3/4", "full")
TRACKINGS = ("level", "count")
THUMBS = ("up", "down")
SOURCES = ("voice", "web", "display", "agent", "import")
PRESENCE_KINDS = ("away_range", "recurring", "default_home")
RECURRING_PATTERNS = ("alternate_weeks",)


class KitchenError(Exception):
    """Something of the kitchen's is wrong. The message is one line."""


# The clock an operation is given: it returns an aware `datetime`.
Clock = Callable[[], datetime]


def name_key(text: str) -> str:
    """The key two names are compared by: lower case, spaces collapsed."""
    return " ".join(text.split()).casefold()


def item_key(text: str) -> str:
    """The key two items of a list are compared by, as they are spoken (TK-8).

    Lower case, spaces collapsed, the punctuation around it and a leading
    `the` dropped: so "Milk." removes "the milk".
    """
    words = name_key(text).strip(" .,;:!?\"'").split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def check_unique(names: Iterable[str], what: str) -> None:
    """Raise when two of `names` are the same without regard to case."""
    seen: set[str] = set()
    for name in names:
        key = name_key(name)
        if key in seen:
            raise KitchenError(f"{what} '{name}' stands more than once")
        seen.add(key)


def moment_text(moment: datetime) -> str:
    """ISO 8601 with seconds and the UTC offset, as the journal's `at` is."""
    return moment.isoformat(timespec="seconds")


# --- reading JSON -------------------------------------------------------------


def _obj(value: object, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise KitchenError(f"{what} must be an object")
    return value


def _known(obj: Mapping[str, Any], what: str, keys: tuple[str, ...]) -> None:
    for key in obj:
        if key not in keys:
            raise KitchenError(f"{what}: unknown field '{key}'")


def _text(
    obj: Mapping[str, Any], key: str, what: str, *, default: str | None = None
) -> str:
    if key not in obj or obj[key] is None:
        if default is None:
            raise KitchenError(f"{what}: '{key}' is missing")
        return default
    value = obj[key]
    if not isinstance(value, str):
        raise KitchenError(f"{what}: '{key}' must be text")
    if not value.strip() and default is None:
        raise KitchenError(f"{what}: '{key}' is empty")
    return value


def _opt_text(obj: Mapping[str, Any], key: str, what: str) -> str | None:
    if obj.get(key) is None:
        return None
    return _text(obj, key, what)


def _bool(
    obj: Mapping[str, Any], key: str, what: str, *, default: bool | None = None
) -> bool:
    if key not in obj:
        if default is None:
            raise KitchenError(f"{what}: '{key}' is missing")
        return default
    value = obj[key]
    if not isinstance(value, bool):
        raise KitchenError(f"{what}: '{key}' must be true or false")
    return value


def _whole(value: object, what: str, key: str, *, least: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise KitchenError(f"{what}: '{key}' must be a whole number")
    if value < least:
        raise KitchenError(f"{what}: '{key}' must be at least {least}")
    return value


def _int(
    obj: Mapping[str, Any],
    key: str,
    what: str,
    *,
    default: int | None = None,
    least: int = 0,
) -> int:
    if key not in obj:
        if default is None:
            raise KitchenError(f"{what}: '{key}' is missing")
        return default
    return _whole(obj[key], what, key, least=least)


def _list(obj: Mapping[str, Any], key: str, what: str) -> list[Any]:
    value = obj.get(key, [])
    if not isinstance(value, list):
        raise KitchenError(f"{what}: '{key}' must be a list")
    return value


def _tags(obj: Mapping[str, Any], key: str, what: str) -> tuple[str, ...]:
    tags = _list(obj, key, what)
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():
            raise KitchenError(f"{what}: '{key}' must be a list of non-empty text")
    return tuple(tags)


def _choice(
    obj: Mapping[str, Any],
    key: str,
    what: str,
    choices: tuple[str, ...],
    *,
    default: str | None = None,
) -> str:
    if key not in obj and default is not None:
        return default
    value = _text(obj, key, what)
    if value not in choices:
        raise KitchenError(
            f"{what}: unknown {key} '{value}' (one of {', '.join(choices)})"
        )
    return value


def parse_date(value: object, what: str, key: str) -> date:
    """A `YYYY-MM-DD` date, or one line saying it is not one."""
    if not isinstance(value, str):
        raise KitchenError(f"{what}: '{key}' must be a date, YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise KitchenError(
            f"{what}: '{key}' is not a date, YYYY-MM-DD: '{value}'"
        ) from None


def _date(obj: Mapping[str, Any], key: str, what: str) -> date:
    if key not in obj:
        raise KitchenError(f"{what}: '{key}' is missing")
    return parse_date(obj[key], what, key)


def _moment(obj: Mapping[str, Any], key: str, what: str) -> datetime:
    if key not in obj:
        raise KitchenError(f"{what}: '{key}' is missing")
    value = obj[key]
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise KitchenError(
            f"{what}: '{key}' must be a time with its UTC offset, ISO 8601"
        )
    return moment


# --- the household ------------------------------------------------------------


@dataclass(frozen=True)
class Household:
    """The one household of a store (KS-7)."""

    name: str
    timezone: str
    week_start: str
    produce_source: str
    owner: str

    @classmethod
    def from_json(cls, value: object) -> Household:
        what = "household"
        obj = _obj(value, what)
        _known(obj, what, ("name", "timezone", "week_start", "produce_source", "owner"))
        timezone = _text(obj, "timezone", what)
        try:
            ZoneInfo(timezone)
        except (KeyError, ValueError, OSError):
            raise KitchenError(f"{what}: unknown timezone '{timezone}'") from None
        return cls(
            name=_text(obj, "name", what),
            timezone=timezone,
            week_start=_choice(obj, "week_start", what, WEEK_DAYS),
            produce_source=_text(obj, "produce_source", what, default=""),
            owner=_text(obj, "owner", what),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "timezone": self.timezone,
            "week_start": self.week_start,
            "produce_source": self.produce_source,
            "owner": self.owner,
        }

    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


# --- people -------------------------------------------------------------------


@dataclass(frozen=True)
class PresenceRule:
    """One presence rule of a person, of one kind (KS-8).

    `away_range` uses `start` (the file's `from`) and `until`, inclusive;
    `recurring` uses `pattern` and `anchor_date`; `default_home` uses `home`.
    """

    kind: str
    start: date | None = None
    until: date | None = None
    pattern: str | None = None
    anchor_date: date | None = None
    home: bool | None = None
    note: str = ""

    @classmethod
    def from_json(cls, value: object, what: str = "presence rule") -> PresenceRule:
        obj = _obj(value, what)
        kind = _choice(obj, "kind", what, PRESENCE_KINDS)
        note = _text(obj, "note", what, default="")
        if kind == "away_range":
            _known(obj, what, ("kind", "from", "until", "note"))
            start = _date(obj, "from", what)
            until = _date(obj, "until", what)
            if until < start:
                raise KitchenError(f"{what}: 'until' is before 'from'")
            return cls(kind=kind, start=start, until=until, note=note)
        if kind == "recurring":
            _known(obj, what, ("kind", "pattern", "anchor_date", "note"))
            return cls(
                kind=kind,
                pattern=_choice(obj, "pattern", what, RECURRING_PATTERNS),
                anchor_date=_date(obj, "anchor_date", what),
                note=note,
            )
        _known(obj, what, ("kind", "home", "note"))
        return cls(kind=kind, home=_bool(obj, "home", what), note=note)

    def to_json(self) -> dict[str, Any]:
        obj: dict[str, Any] = {"kind": self.kind}
        if self.kind == "away_range":
            assert self.start is not None and self.until is not None
            obj["from"] = self.start.isoformat()
            obj["until"] = self.until.isoformat()
        elif self.kind == "recurring":
            assert self.anchor_date is not None
            obj["pattern"] = self.pattern
            obj["anchor_date"] = self.anchor_date.isoformat()
        else:
            obj["home"] = self.home
        if self.note:
            obj["note"] = self.note
        return obj


@dataclass(frozen=True)
class Person:
    """A person of the household, tied to `[[devices]]` by name (KS-8)."""

    display_name: str
    restrictions: tuple[str, ...] = ()
    dislikes: tuple[str, ...] = ()
    likes: tuple[str, ...] = ()
    presence: tuple[PresenceRule, ...] = ()

    @classmethod
    def from_json(cls, value: object) -> Person:
        obj = _obj(value, "person")
        name = _text(obj, "display_name", "person")
        what = f"person '{name}'"
        _known(
            obj, what, ("display_name", "restrictions", "dislikes", "likes", "presence")
        )
        return cls(
            display_name=name,
            restrictions=_tags(obj, "restrictions", what),
            dislikes=_tags(obj, "dislikes", what),
            likes=_tags(obj, "likes", what),
            presence=tuple(
                PresenceRule.from_json(rule, f"{what}: presence rule {number}")
                for number, rule in enumerate(_list(obj, "presence", what), start=1)
            ),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "display_name": self.display_name,
            "restrictions": list(self.restrictions),
            "dislikes": list(self.dislikes),
            "likes": list(self.likes),
            "presence": [rule.to_json() for rule in self.presence],
        }


# --- ingredients and recipes --------------------------------------------------


@dataclass(frozen=True)
class Ingredient:
    """One canonical ingredient and the other names it is called by (KS-9)."""

    canonical_name: str
    aliases: tuple[str, ...] = ()
    category: str = "other"
    is_produce: bool = False

    @classmethod
    def from_json(cls, value: object) -> Ingredient:
        obj = _obj(value, "ingredient")
        name = _text(obj, "canonical_name", "ingredient")
        what = f"ingredient '{name}'"
        _known(obj, what, ("canonical_name", "aliases", "category", "is_produce"))
        aliases = _tags(obj, "aliases", what)
        check_unique((name, *aliases), f"{what}: the name")
        return cls(
            canonical_name=name,
            aliases=aliases,
            category=_choice(obj, "category", what, CATEGORIES),
            is_produce=_bool(obj, "is_produce", what, default=False),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "canonical_name": self.canonical_name,
            "aliases": list(self.aliases),
            "category": self.category,
            "is_produce": self.is_produce,
        }

    def names(self) -> tuple[str, ...]:
        return (self.canonical_name, *self.aliases)


@dataclass(frozen=True)
class RecipeIngredient:
    ingredient: str
    qty: float
    unit: str = ""
    optional: bool = False

    @classmethod
    def from_json(
        cls, value: object, what: str = "recipe ingredient"
    ) -> RecipeIngredient:
        obj = _obj(value, what)
        _known(obj, what, ("ingredient", "qty", "unit", "optional"))
        qty = obj.get("qty")
        if isinstance(qty, bool) or not isinstance(qty, int | float) or qty <= 0:
            raise KitchenError(f"{what}: 'qty' must be a number above zero")
        return cls(
            ingredient=_text(obj, "ingredient", what),
            qty=qty,
            unit=_text(obj, "unit", what, default=""),
            optional=_bool(obj, "optional", what, default=False),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "ingredient": self.ingredient,
            "qty": self.qty,
            "unit": self.unit,
            "optional": self.optional,
        }


@dataclass(frozen=True)
class Step:
    text: str
    timer_seconds: int | None = None

    @classmethod
    def from_json(cls, value: object, what: str = "step") -> Step:
        obj = _obj(value, what)
        _known(obj, what, ("text", "timer_seconds"))
        timer = obj.get("timer_seconds")
        return cls(
            text=_text(obj, "text", what),
            timer_seconds=None
            if timer is None
            else _whole(timer, what, "timer_seconds", least=1),
        )

    def to_json(self) -> dict[str, Any]:
        obj: dict[str, Any] = {"text": self.text}
        if self.timer_seconds is not None:
            obj["timer_seconds"] = self.timer_seconds
        return obj


@dataclass(frozen=True)
class Rating:
    week: date
    thumbs: str
    at: datetime
    person: str | None = None

    @classmethod
    def from_json(cls, value: object, what: str = "rating") -> Rating:
        obj = _obj(value, what)
        _known(obj, what, ("person", "week", "thumbs", "at"))
        return cls(
            week=_date(obj, "week", what),
            thumbs=_choice(obj, "thumbs", what, THUMBS),
            at=_moment(obj, "at", what),
            person=_opt_text(obj, "person", what),
        )

    def to_json(self) -> dict[str, Any]:
        obj: dict[str, Any] = {
            "week": self.week.isoformat(),
            "thumbs": self.thumbs,
            "at": moment_text(self.at),
        }
        if self.person is not None:
            obj["person"] = self.person
        return obj


@dataclass(frozen=True)
class Recipe:
    """One dinner of the library (KS-10)."""

    name: str
    effort: str
    servings_base: int
    cuisine_tags: tuple[str, ...] = ()
    ingredients: tuple[RecipeIngredient, ...] = ()
    steps: tuple[Step, ...] = ()
    trigger_tags: tuple[str, ...] = ()
    source: str = "family"
    ratings: tuple[Rating, ...] = ()

    @classmethod
    def from_json(cls, value: object) -> Recipe:
        obj = _obj(value, "recipe")
        name = _text(obj, "name", "recipe")
        what = f"recipe '{name}'"
        _known(
            obj,
            what,
            (
                "name",
                "cuisine_tags",
                "effort",
                "servings_base",
                "ingredients",
                "steps",
                "trigger_tags",
                "source",
                "ratings",
            ),
        )
        return cls(
            name=name,
            effort=_choice(obj, "effort", what, EFFORTS),
            servings_base=_int(obj, "servings_base", what, least=1),
            cuisine_tags=_tags(obj, "cuisine_tags", what),
            ingredients=tuple(
                RecipeIngredient.from_json(item, f"{what}: ingredient {number}")
                for number, item in enumerate(_list(obj, "ingredients", what), start=1)
            ),
            steps=tuple(
                Step.from_json(item, f"{what}: step {number}")
                for number, item in enumerate(_list(obj, "steps", what), start=1)
            ),
            trigger_tags=_tags(obj, "trigger_tags", what),
            source=_choice(obj, "source", what, RECIPE_SOURCES, default="family"),
            ratings=tuple(
                Rating.from_json(item, f"{what}: rating {number}")
                for number, item in enumerate(_list(obj, "ratings", what), start=1)
            ),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "cuisine_tags": list(self.cuisine_tags),
            "effort": self.effort,
            "servings_base": self.servings_base,
            "ingredients": [item.to_json() for item in self.ingredients],
            "steps": [step.to_json() for step in self.steps],
            "trigger_tags": list(self.trigger_tags),
            "source": self.source,
            "ratings": [rating.to_json() for rating in self.ratings],
        }


# --- the pantry ---------------------------------------------------------------


def check_level(tracking: str, value: object, what: str, key: str) -> str | int:
    """A level of `level` tracking, or a whole number of `count` tracking."""
    if tracking == "count":
        return _whole(value, what, key)
    if not isinstance(value, str) or value not in LEVELS:
        raise KitchenError(
            f"{what}: unknown {key} '{value}' (one of {', '.join(LEVELS)})"
        )
    return value


@dataclass(frozen=True)
class Observation:
    """What somebody said the pantry holds, and when (KS-11)."""

    level: str | int
    at: datetime
    source: str
    person: str = ""

    @classmethod
    def from_json(
        cls, value: object, tracking: str, what: str = "observation"
    ) -> Observation:
        obj = _obj(value, what)
        _known(obj, what, ("level", "at", "source", "person"))
        return cls(
            level=check_level(tracking, obj.get("level"), what, "level"),
            at=_moment(obj, "at", what),
            source=_choice(obj, "source", what, SOURCES),
            person=_text(obj, "person", what, default=""),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "at": moment_text(self.at),
            "source": self.source,
            "person": self.person,
        }


@dataclass(frozen=True)
class PantryItem:
    """One tracked ingredient. It holds observations and no current level (KS-11)."""

    ingredient: str
    tracking: str = "level"
    target: str | int = "half"
    observations: tuple[Observation, ...] = ()

    @classmethod
    def from_json(cls, value: object) -> PantryItem:
        obj = _obj(value, "pantry item")
        name = _text(obj, "ingredient", "pantry item")
        what = f"pantry item '{name}'"
        _known(obj, what, ("ingredient", "tracking", "target", "observations"))
        tracking = _choice(obj, "tracking", what, TRACKINGS)
        return cls(
            ingredient=name,
            tracking=tracking,
            target=check_level(tracking, obj.get("target"), what, "target"),
            observations=tuple(
                Observation.from_json(item, tracking, f"{what}: observation {number}")
                for number, item in enumerate(_list(obj, "observations", what), start=1)
            ),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "ingredient": self.ingredient,
            "tracking": self.tracking,
            "target": self.target,
            "observations": [item.to_json() for item in self.observations],
        }


# --- the week -----------------------------------------------------------------


@dataclass(frozen=True)
class Goals:
    cuisines_yes: tuple[str, ...] = ()
    cuisines_no: tuple[str, ...] = ()
    chips: tuple[str, ...] = ()
    effort_by_day: Mapping[str, str] = field(default_factory=dict)
    notes: str = ""

    @classmethod
    def from_json(cls, value: object, what: str = "goals") -> Goals:
        obj = _obj(value, what)
        _known(
            obj,
            what,
            ("cuisines_yes", "cuisines_no", "chips", "effort_by_day", "notes"),
        )
        efforts = _obj(obj.get("effort_by_day", {}), f"{what}: 'effort_by_day'")
        for day, effort in efforts.items():
            if day not in WEEK_DAYS:
                raise KitchenError(f"{what}: unknown day '{day}' in 'effort_by_day'")
            if effort not in EFFORTS:
                raise KitchenError(
                    f"{what}: unknown effort '{effort}' (one of {', '.join(EFFORTS)})"
                )
        return cls(
            cuisines_yes=_tags(obj, "cuisines_yes", what),
            cuisines_no=_tags(obj, "cuisines_no", what),
            chips=_tags(obj, "chips", what),
            effort_by_day=dict(efforts),
            notes=_text(obj, "notes", what, default=""),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "cuisines_yes": list(self.cuisines_yes),
            "cuisines_no": list(self.cuisines_no),
            "chips": list(self.chips),
            "effort_by_day": dict(self.effort_by_day),
            "notes": self.notes,
        }


@dataclass(frozen=True)
class Override:
    """One attendance override: this person is, or is not, home on this date."""

    person: str
    date: date
    home: bool

    @classmethod
    def from_json(cls, value: object, what: str = "override") -> Override:
        obj = _obj(value, what)
        _known(obj, what, ("person", "date", "home"))
        return cls(
            person=_text(obj, "person", what),
            date=_date(obj, "date", what),
            home=_bool(obj, "home", what),
        )

    def to_json(self) -> dict[str, Any]:
        return {"person": self.person, "date": self.date.isoformat(), "home": self.home}


@dataclass(frozen=True)
class PlanSlot:
    """One dinner of the week (KS-12).

    A `cook` slot names its recipe. The one `cook` slot without a recipe is
    the slot nobody has planned yet, as a new week's seven are: no recipe, no
    servings and no rationale.
    """

    date: date
    kind: str = "cook"
    recipe: str | None = None
    servings: int = 0
    rationale: str = ""
    locked: bool = False

    @classmethod
    def from_json(cls, value: object, what: str = "slot") -> PlanSlot:
        obj = _obj(value, what)
        _known(obj, what, ("date", "kind", "recipe", "servings", "rationale", "locked"))
        slot = cls(
            date=_date(obj, "date", what),
            kind=_choice(obj, "kind", what, SLOT_KINDS),
            recipe=_opt_text(obj, "recipe", what),
            servings=_int(obj, "servings", what, default=0),
            rationale=_text(obj, "rationale", what, default=""),
            locked=_bool(obj, "locked", what, default=False),
        )
        what = f"slot {slot.date.isoformat()}"
        if slot.kind == "cook" and slot.recipe is None and not slot.unplanned:
            raise KitchenError(f"{what}: a cook slot needs a recipe")
        if slot.kind in ("eat_out", "not_home") and slot.recipe is not None:
            raise KitchenError(f"{what}: a {slot.kind} slot takes no recipe")
        return slot

    @property
    def unplanned(self) -> bool:
        """Whether this is the slot of a new week, which nobody has planned."""
        return (
            self.kind == "cook"
            and self.recipe is None
            and self.servings == 0
            and not self.rationale
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "kind": self.kind,
            "recipe": self.recipe,
            "servings": self.servings,
            "rationale": self.rationale,
            "locked": self.locked,
        }


@dataclass(frozen=True)
class ExtraItem:
    """An explicit addition to the one shopping list (KS-12, KS-14)."""

    text: str
    ingredient: str | None = None
    category: str = "other"
    is_produce: bool = False

    @classmethod
    def from_json(cls, value: object, what: str = "extra item") -> ExtraItem:
        obj = _obj(value, what)
        _known(obj, what, ("text", "ingredient", "category", "is_produce"))
        return cls(
            text=_text(obj, "text", what),
            ingredient=_opt_text(obj, "ingredient", what),
            category=_choice(obj, "category", what, CATEGORIES, default="other"),
            is_produce=_bool(obj, "is_produce", what, default=False),
        )

    def to_json(self) -> dict[str, Any]:
        obj: dict[str, Any] = {
            "text": self.text,
            "category": self.category,
            "is_produce": self.is_produce,
        }
        if self.ingredient is not None:
            obj["ingredient"] = self.ingredient
        return obj


@dataclass(frozen=True)
class Week:
    """One planning week: its goals, its overrides and seven dinners (KS-12)."""

    start_date: date
    slots: tuple[PlanSlot, ...]
    goals: Goals = field(default_factory=Goals)
    overrides: tuple[Override, ...] = ()
    extra_items: tuple[ExtraItem, ...] = ()
    status: str = "draft"

    @classmethod
    def new(cls, start_date: date) -> Week:
        """A new week: seven unlocked `cook` slots with no recipe, a draft."""
        return cls(
            start_date=start_date,
            slots=tuple(
                PlanSlot(date=start_date + timedelta(days=day)) for day in range(7)
            ),
        )

    @classmethod
    def from_json(cls, value: object) -> Week:
        obj = _obj(value, "week")
        start = _date(obj, "start_date", "week")
        what = f"week {start.isoformat()}"
        _known(
            obj,
            what,
            ("start_date", "goals", "overrides", "slots", "extra_items", "status"),
        )
        slots = tuple(
            PlanSlot.from_json(item, f"{what}: slot {number}")
            for number, item in enumerate(_list(obj, "slots", what), start=1)
        )
        if len(slots) != 7:
            raise KitchenError(
                f"{what}: has {len(slots)} slots, and a week has exactly seven"
            )
        for day, slot in enumerate(slots):
            if slot.date != start + timedelta(days=day):
                raise KitchenError(
                    f"{what}: slot {day + 1} is dated {slot.date.isoformat()}, "
                    f"not {(start + timedelta(days=day)).isoformat()}"
                )
        return cls(
            start_date=start,
            slots=slots,
            goals=Goals.from_json(obj.get("goals", {}), f"{what}: goals"),
            overrides=tuple(
                Override.from_json(item, f"{what}: override {number}")
                for number, item in enumerate(_list(obj, "overrides", what), start=1)
            ),
            extra_items=tuple(
                ExtraItem.from_json(item, f"{what}: extra item {number}")
                for number, item in enumerate(_list(obj, "extra_items", what), start=1)
            ),
            status=_choice(obj, "status", what, WEEK_STATUSES, default="draft"),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "start_date": self.start_date.isoformat(),
            "goals": self.goals.to_json(),
            "overrides": [item.to_json() for item in self.overrides],
            "slots": [slot.to_json() for slot in self.slots],
            "extra_items": [item.to_json() for item in self.extra_items],
            "status": self.status,
        }

    def slot(self, on: date) -> PlanSlot | None:
        """The slot of that date; None when the date is not in this week."""
        index = (on - self.start_date).days
        return self.slots[index] if 0 <= index < 7 else None


# --- the journal and the asker ------------------------------------------------


@dataclass(frozen=True)
class Asker:
    """Who asked for a write: the journal's `source`, `person` and `device` (KS-4)."""

    source: str
    person: str = ""
    device: str = ""

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise KitchenError(
                f"unknown source '{self.source}' (one of {', '.join(SOURCES)})"
            )


@dataclass(frozen=True)
class JournalLine:
    """One line of `journal.jsonl` (KS-4).

    `operation` is `{"name", "args"}`. `collection` is `{"file", "version",
    "key"}`: the file the write changed, the version it left it at, and the
    key of the document (its name, its ingredient or its `start_date`; None
    for the household and for an import). `replaced` is the document as it
    was before, or None when the write made a new one.
    """

    at: datetime
    source: str
    person: str
    device: str
    operation: Mapping[str, Any]
    collection: Mapping[str, Any]
    replaced: Any = None

    @classmethod
    def from_json(cls, value: object) -> JournalLine:
        what = "journal line"
        obj = _obj(value, what)
        _known(
            obj,
            what,
            ("at", "source", "person", "device", "operation", "collection", "replaced"),
        )
        operation = _obj(obj.get("operation"), f"{what}: 'operation'")
        _text(operation, "name", f"{what}: operation")
        _obj(operation.get("args", {}), f"{what}: operation 'args'")
        collection = _obj(obj.get("collection"), f"{what}: 'collection'")
        _text(collection, "file", f"{what}: collection")
        _int(collection, "version", f"{what}: collection", least=1)
        return cls(
            at=_moment(obj, "at", what),
            source=_choice(obj, "source", what, SOURCES),
            person=_text(obj, "person", what, default=""),
            device=_text(obj, "device", what, default=""),
            operation=operation,
            collection=collection,
            replaced=obj.get("replaced"),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "at": moment_text(self.at),
            "source": self.source,
            "person": self.person,
            "device": self.device,
            "operation": dict(self.operation),
            "collection": dict(self.collection),
            "replaced": self.replaced,
        }

    @property
    def name(self) -> str:
        return str(self.operation["name"])
