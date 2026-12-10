"""The kitchen API: the store's reads, the operations' door and the event stream (KW-5 to KW-9).

This module holds no socket and draws nothing. `autobot.daemon.web` gives it
a request that has already passed the Host, Origin and device-gate checks
(KW-3), and it answers with a status and a JSON object.

- `KitchenEvents` is the fan-out of the event stream (KW-7): the web
  server's threads subscribe, and whoever writes the store publishes.
- `PublishingKitchenStore` is the one `KitchenStore` the daemon gives every
  door. After each successful write it publishes the versions, and nothing
  but the versions, as a `version` event and as the `kitchen-version` line
  of `run/daemon.sock`.
- `KitchenApi` answers `GET` with a collection or a derived view and its
  version, and `POST` by calling one operation of KS-16 with an `Asker`
  built from the gate's `Admitted`: the page never says who it is (KW-3).
  A refusal is `409 {"refused": "<the operation's line>"}`, unchanged.
- `plan` and `ask` are handed to a `TurnRunner` and answered `202`; their
  progress comes back on the stream (KW-6).

Nothing here computes a rule of the domain: attendance, the shopping list
and the pantry's ages are `autobot.kitchen.views`', and every check is the
operations'.
"""

from __future__ import annotations

import json
import queue
import threading
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import parse_qs, unquote

from autobot.config import Config
from autobot.daemon.devices import Admitted
from autobot.kitchen import operations
from autobot.kitchen.models import (
    WEEK_DAYS,
    Asker,
    Goals,
    Household,
    Ingredient,
    JournalLine,
    KitchenError,
    PantryItem,
    Person,
    Recipe,
    Week,
    name_key,
)
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.planning import propose_alternatives
from autobot.kitchen.store import (
    HOUSEHOLD_FILE,
    INGREDIENTS_FILE,
    PANTRY_FILE,
    PEOPLE_FILE,
    RECIPES_FILE,
    KitchenStore,
    VersionConflict,
    week_file,
)
from autobot.kitchen.views import (
    Kitchen,
    ShoppingLine,
    attendance,
    current_week_start,
    load_kitchen,
    pantry_status,
    shopping_list,
)

# The largest body a write may carry (KW-3).
MAX_BODY = 64 * 1024
JSON_CONTENT = "application/json"
SURFACE_HEADER = "x-kitchen-surface"
SOURCE_WEB = "web"
SOURCE_DISPLAY = "display"
# The fields of who asked: the gate's, never the body's (KW-3).
ASKER_FIELDS = ("source", "device")

# A subscription this far behind is closed, as the publisher drops a slow reader.
MAX_UNREAD = 256
# How long the stream stays quiet before it sends a ping (KW-7).
PING_SECONDS = 15.0
PING = b": ping\n\n"

EVENT_VERSION = "version"
EVENT_PLAN = "plan"
EVENT_ASK = "ask"
# The line of `run/daemon.sock` (KW-7), under this session.
SOCKET_EVENT = "kitchen-version"
SOCKET_SESSION = "room"

TURN_PLAN = "plan"
TURN_ASK = "ask"
MAX_ASK = 500
MAX_ALTERNATIVES = 5

NO_HOUSEHOLD = "the kitchen has no household yet: import a seed first"
NO_TURNS = "this daemon runs no planning turns"
BUSY = "a turn is already running for this device"

Clock = Callable[[], datetime]


# --- the event stream's fan-out ----------------------------------------------------------


class Subscription:
    """One reader of the kitchen's events: a queue the publisher fills."""

    def __init__(self, forget: Callable[[Subscription], None]) -> None:
        self._events: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=MAX_UNREAD)
        self._forget = forget
        self.closed = False

    def put(self, event: Mapping[str, Any]) -> bool:
        """Take one event; False, and closed, when this reader is too far behind."""
        try:
            self._events.put_nowait(dict(event))
        except queue.Full:
            self.closed = True
            return False
        return True

    def next(self, timeout: float) -> dict[str, Any] | None:
        """The next event, or None when `timeout` seconds pass with none."""
        try:
            if timeout <= 0:
                return self._events.get_nowait()
            return self._events.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self.closed = True
        self._forget(self)


class KitchenEvents:
    """The subscriptions of the stream, and one `publish` for all of them (KW-7)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: list[Subscription] = []

    def subscribe(self) -> Subscription:
        subscription = Subscription(self._forget)
        with self._lock:
            self._open.append(subscription)
        return subscription

    def publish(self, event: Mapping[str, Any]) -> None:
        """Give `event` to every open subscription; one that is full is closed."""
        with self._lock:
            self._open = [reader for reader in self._open if reader.put(event)]

    def _forget(self, subscription: Subscription) -> None:
        with self._lock:
            self._open = [reader for reader in self._open if reader is not subscription]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._open)


class SocketPublisher(Protocol):
    """What the store needs of `autobot.daemon.events.DaemonPublisher`."""

    def publish(self, event: Mapping[str, Any], session: str) -> str: ...


def versions(store: KitchenStore, clock: Clock) -> dict[str, Any]:
    """Every collection's version, each week's, and the current week's (KW-7).

    Versions only: no document, no journal line, and nothing of who wrote.
    """
    household_version, household = store.read_household()
    weeks = {
        start.isoformat(): store.read_week(start)[0] for start in store.list_weeks()
    }
    current: dict[str, Any] | None = None
    if household is not None:
        start = current_week_start(household, today_of(household, clock))
        current = {
            "start_date": start.isoformat(),
            "version": weeks.get(start.isoformat(), 0),
        }
    return {
        "household": household_version,
        "people": store.read_people()[0],
        "ingredients": store.read_ingredients()[0],
        "recipes": store.read_recipes()[0],
        "pantry": store.read_pantry()[0],
        "week": current,
        "weeks": weeks,
    }


def today_of(household: Household, clock: Clock) -> date:
    """Today's date where the household lives."""
    return local_now(household, clock).date()


def local_now(household: Household, clock: Clock) -> datetime:
    """The clock's reading in the household's timezone."""
    zone = Kitchen(household=household).zone()
    return clock().astimezone(zone)


class PublishingKitchenStore:
    """A `KitchenStore` that tells the stream after each write (KW-7, plan choice 3).

    Every call is the wrapped store's. The writes are taken one at a time,
    because the web server's threads and the daemon's loop both write. The
    `kitchen-version` line of the daemon's socket is kept until `flush`,
    which the daemon's loop calls: the socket's publisher is the loop's.
    """

    def __init__(
        self,
        store: KitchenStore,
        events: KitchenEvents,
        clock: Clock,
        publisher: SocketPublisher | None = None,
    ) -> None:
        self._store = store
        self._events = events
        self._clock = clock
        self._publisher = publisher
        self._lock = threading.RLock()
        self._pending: deque[dict[str, Any]] = deque()

    # --- reads: the wrapped store's ------------------------------------------------------

    def read_household(self) -> tuple[int, Household | None]:
        return self._store.read_household()

    def read_people(self) -> tuple[int, tuple[Person, ...]]:
        return self._store.read_people()

    def read_ingredients(self) -> tuple[int, tuple[Ingredient, ...]]:
        return self._store.read_ingredients()

    def read_recipes(self) -> tuple[int, tuple[Recipe, ...]]:
        return self._store.read_recipes()

    def read_pantry(self) -> tuple[int, tuple[PantryItem, ...]]:
        return self._store.read_pantry()

    def read_week(self, start_date: date) -> tuple[int, Week | None]:
        return self._store.read_week(start_date)

    def list_weeks(self) -> tuple[date, ...]:
        return self._store.list_weeks()

    def read_journal(self) -> tuple[JournalLine, ...]:
        return self._store.read_journal()

    def append_journal(self, line: JournalLine) -> None:
        # The journal is not published: the stream carries versions only.
        with self._lock:
            self._store.append_journal(line)

    # --- writes: the wrapped store's, then the event -----------------------------------

    def write_household(
        self, household: Household | None, expected_version: int
    ) -> int:
        with self._lock:
            version = self._store.write_household(household, expected_version)
            self._wrote()
        return version

    def write_people(self, people: Sequence[Person], expected_version: int) -> int:
        with self._lock:
            version = self._store.write_people(people, expected_version)
            self._wrote()
        return version

    def write_ingredients(
        self, ingredients: Sequence[Ingredient], expected_version: int
    ) -> int:
        with self._lock:
            version = self._store.write_ingredients(ingredients, expected_version)
            self._wrote()
        return version

    def write_recipes(self, recipes: Sequence[Recipe], expected_version: int) -> int:
        with self._lock:
            version = self._store.write_recipes(recipes, expected_version)
            self._wrote()
        return version

    def write_pantry(self, pantry: Sequence[PantryItem], expected_version: int) -> int:
        with self._lock:
            version = self._store.write_pantry(pantry, expected_version)
            self._wrote()
        return version

    def write_week(
        self, start_date: date, week: Week | None, expected_version: int
    ) -> int:
        with self._lock:
            version = self._store.write_week(start_date, week, expected_version)
            self._wrote()
        return version

    def _wrote(self) -> None:
        try:
            now = versions(self._store, self._clock)
        except KitchenError:
            # A store that cannot be read says nothing; the write itself stood.
            return
        self._events.publish({"event": EVENT_VERSION, **now})
        self._pending.append({"event": SOCKET_EVENT, **now})

    def flush(self) -> int:
        """Write the waiting `kitchen-version` lines to the daemon's socket; how many."""
        sent = 0
        while self._pending:
            line = self._pending.popleft()
            if self._publisher is not None:
                self._publisher.publish(line, SOCKET_SESSION)
            sent += 1
        return sent


# --- the turns through Mother (KW-6) --------------------------------------------------


class TurnBusy(Exception):
    """That device's turn is still running. The message is one line."""


class TurnRunner(Protocol):
    """What starts a planning or an asking turn for a device."""

    def start(
        self,
        kind: str,
        device: str,
        person: str,
        start_date: date,
        on: date | None,
        text: str,
        source: str,
    ) -> str:
        """Start the turn and give its id; `TurnBusy` while that device's runs.

        `source` is the page's face, `web` or `display`: what the turn's
        writes are tagged with (KA-13).
        """
        ...


@dataclass
class KitchenTurn:
    """One running turn: what the kitchen tools and Mother report through (plan step 6).

    Each report is published as a `plan` or an `ask` event with the device's
    key, which the stream uses to give it to that device only and never
    sends. `done` and `failed` end the turn.
    """

    id: str
    kind: str
    device: str
    events: KitchenEvents
    over: bool = False
    on_over: Callable[[KitchenTurn], None] = field(default=lambda turn: None)

    def _publish(self, state: str, **more: Any) -> None:
        self.events.publish(
            {
                "event": self.kind,
                "device": self.device,
                "turn": self.id,
                "state": state,
                **more,
            }
        )

    def started(self) -> None:
        self._publish("started")

    def slot(
        self, on: date, result: Mapping[str, Any] | None, refused: str = ""
    ) -> None:
        """One `set_slot` of the turn: the slot as written, or the store's refusal."""
        more: dict[str, Any] = {"date": on.isoformat()}
        if refused:
            more["refused"] = refused
        else:
            more["slot"] = dict(result or {})
        self._publish("slot", **more)

    def done(self, summary: str, slots: Sequence[str] = ()) -> None:
        if self.over:
            return
        self._publish("done", text=summary, slots=list(slots))
        self._end()

    def failed(self, line: str) -> None:
        if self.over:
            return
        self._publish("failed", refused=line)
        self._end()

    def _end(self) -> None:
        self.over = True
        self.on_over(self)


# --- the answers ------------------------------------------------------------------------


@dataclass(frozen=True)
class ApiAnswer:
    """What the API answers: a status and a JSON object; `allow` on a 405."""

    status: int
    data: Mapping[str, Any]
    allow: str = ""

    def body(self) -> bytes:
        return json.dumps(dict(self.data), ensure_ascii=False).encode("utf-8")


class _Fault(Exception):
    """A request that cannot be answered as asked: its status and its one line."""

    def __init__(self, status: int, line: str, **more: Any) -> None:
        super().__init__(line)
        self.status = status
        self.line = line
        self.more = more


def _error(status: int, line: str) -> ApiAnswer:
    return ApiAnswer(status, {"error": line})


def read_body(headers: Mapping[str, str], body: bytes) -> dict[str, Any] | ApiAnswer:
    """The JSON object of a write's body, or the refusal (KW-3). `headers` are lower-cased."""
    content = headers.get("content-type", "").split(";")[0].strip().lower()
    if content != JSON_CONTENT:
        return _error(415, "the kitchen API takes application/json only")
    if len(body) > MAX_BODY:
        return _error(400, f"the request body is over {MAX_BODY} bytes")
    try:
        parsed = json.loads(body.decode("utf-8")) if body.strip() else {}
    except (ValueError, UnicodeDecodeError):
        return _error(400, "the request body is not JSON")
    if not isinstance(parsed, dict):
        return _error(400, "the request body is not a JSON object")
    return parsed


def surface(headers: Mapping[str, str]) -> str | ApiAnswer:
    """The write's `source`: `web`, or `display` by the header (KW-4)."""
    said = headers.get(SURFACE_HEADER, "").strip().lower()
    if said in ("", SOURCE_WEB):
        return SOURCE_WEB
    if said == SOURCE_DISPLAY:
        return SOURCE_DISPLAY
    return _error(400, "X-Kitchen-Surface is web or display")


def _line_json(line: ShoppingLine) -> dict[str, Any]:
    return {
        "name": line.name,
        "category": line.category,
        "is_produce": line.is_produce,
        "quantities": [
            {"qty": quantity.qty, "unit": quantity.unit} for quantity in line.quantities
        ],
        "reasons": list(line.reasons),
        "ingredient": line.ingredient,
    }


_LEVEL_WORDS = {"1/4": "a quarter", "3/4": "three quarters"}


def journal_text(line: JournalLine) -> str:
    """One line of words for the newest write: what was done, and to what (KW-9).

    Never a MAC, a path or a version: the operation's name in words and the
    name it was done to.
    """
    args = line.operation.get("args", {})
    args = args if isinstance(args, Mapping) else {}
    key = line.collection.get("key")
    name = line.name
    if name == "observe_pantry":
        level = str(args.get("level", ""))
        return f"{key}: {_LEVEL_WORDS.get(level, level)}"
    if name == "add_extra_item":
        item = args.get("item", {})
        text = item.get("text", "") if isinstance(item, Mapping) else ""
        return f"added {text} to the list"
    if name == "remove_extra_item":
        return f"took {args.get('text', '')} off the list"
    if name == "set_slot":
        kind = str(args.get("kind", "")).replace("_", " ")
        recipe = args.get("recipe")
        return f"{args.get('date', key)}: {recipe or kind}"
    words = name.replace("_", " ")
    text = f"{words}: {key}" if isinstance(key, str) and key else words
    return text.replace("/", " ")


class KitchenApi:
    """The kitchen's endpoints, each a thin door to the store (KW-5)."""

    def __init__(
        self,
        store: KitchenStore,
        config: Config,
        events: KitchenEvents,
        clock: Clock,
        turns: TurnRunner | None = None,
    ) -> None:
        self._store = store
        self._config = config
        self._events = events
        self._clock = clock
        self.turns = turns

    def reload(self, config: Config) -> None:
        """A new device list: `has_device` reads it."""
        self._config = config

    # --- the door ----------------------------------------------------------------------

    def handle(
        self,
        method: str,
        rest: str,
        query: str,
        headers: Mapping[str, str],
        body: bytes,
        admitted: Admitted,
    ) -> ApiAnswer:
        """Answer one request under `/kitchen/api/`. `headers` are lower-cased."""
        parts = [unquote(part) for part in rest.strip("/").split("/") if part]
        try:
            if method == "GET":
                return self._get(parts, parse_qs(query))
            source = surface(headers)
            if isinstance(source, ApiAnswer):
                return source
            parsed = read_body(headers, body)
            if isinstance(parsed, ApiAnswer):
                return parsed
            # Who asked is the gate's to say, never the page's (KW-3).
            for name in ASKER_FIELDS:
                parsed.pop(name, None)
            asker = Asker(
                source=source, person=admitted.device.person, device=admitted.key
            )
            return self._post(parts, parsed, asker)
        except _Fault as fault:
            return ApiAnswer(fault.status, {"error": fault.line, **fault.more})
        except KitchenRefused as refused:
            return ApiAnswer(409, {"refused": str(refused)})
        except VersionConflict as conflict:
            return ApiAnswer(409, {"refused": str(conflict), "stale": True})
        except KitchenError as error:
            return _error(400, str(error))

    # --- reads -------------------------------------------------------------------------

    def _get(self, parts: list[str], query: Mapping[str, list[str]]) -> ApiAnswer:
        store = self._store
        match parts:
            case ["household"]:
                version, household = store.read_household()
                return ApiAnswer(
                    200,
                    {
                        "version": version,
                        "household": household.to_json() if household else None,
                    },
                )
            case ["people"]:
                version, people = store.read_people()
                return ApiAnswer(
                    200,
                    {
                        "version": version,
                        "people": [self._person_json(person) for person in people],
                    },
                )
            case ["ingredients"]:
                version, ingredients = store.read_ingredients()
                return ApiAnswer(
                    200,
                    {
                        "version": version,
                        "ingredients": [item.to_json() for item in ingredients],
                    },
                )
            case ["recipes"]:
                return self._recipes(query)
            case ["pantry"]:
                return self._pantry()
            case ["weeks"]:
                return self._weeks()
            case ["weeks", start]:
                return ApiAnswer(200, self._week_view(self._start(start)))
            case ["weeks", start, "alternatives", on]:
                return self._alternatives(self._start(start), _date(on, "date"), query)
            case ["journal", "newest"]:
                return self._newest()
            case ["versions"]:
                return ApiAnswer(200, versions(store, self._clock))
        if _is_write_path(parts):
            return ApiAnswer(
                405, {"error": "this endpoint answers POST only"}, allow="POST"
            )
        raise _Fault(404, f"no kitchen endpoint at /{'/'.join(parts)}")

    def _person_json(self, person: Person) -> dict[str, Any]:
        """The person, and whether a device of the list is theirs: a yes or a no only."""
        key = name_key(person.display_name)
        has = any(
            name_key(device.person) == key
            for device in self._config.devices
            if device.person
        )
        return {**person.to_json(), "has_device": has}

    def _recipes(self, query: Mapping[str, list[str]]) -> ApiAnswer:
        version, recipes = self._store.read_recipes()
        servings: int | None = None
        if "servings" in query:
            try:
                servings = int(query["servings"][0])
            except ValueError:
                servings = 0
            if servings < 1:
                raise _Fault(400, "servings is a whole number, 1 or more")
        shown = [_recipe_json(recipe, servings) for recipe in recipes]
        if "name" in query:
            wanted = name_key(query["name"][0])
            found = next(
                (
                    data
                    for recipe, data in zip(recipes, shown, strict=True)
                    if name_key(recipe.name) == wanted
                ),
                None,
            )
            if found is None:
                raise _Fault(404, f"there is no recipe called '{query['name'][0]}'")
            return ApiAnswer(200, {"version": version, "recipe": found})
        return ApiAnswer(200, {"version": version, "recipes": shown})

    def _pantry(self) -> ApiAnswer:
        version, pantry = self._store.read_pantry()
        kitchen = load_kitchen(self._store)
        now = self._clock()
        items = []
        for item in pantry:
            status = pantry_status(kitchen, item, now)
            items.append(
                {
                    **item.to_json(),
                    "status": {
                        "tracked": status.tracked,
                        "level": status.level,
                        "at": status.at.isoformat() if status.at else None,
                        "person": status.person,
                        "source": status.source,
                        "age_days": status.age_days,
                    },
                }
            )
        return ApiAnswer(200, {"version": version, "pantry": items})

    def _household(self) -> Household:
        household = self._store.read_household()[1]
        if household is None:
            raise _Fault(404, NO_HOUSEHOLD)
        return household

    def _weeks(self) -> ApiAnswer:
        store = self._store
        weeks = []
        for start in store.list_weeks():
            week = store.read_week(start)[1]
            if week is not None:
                weeks.append({"start_date": start.isoformat(), "status": week.status})
        data: dict[str, Any] = {"weeks": weeks, "current": None, "next": None}
        household = store.read_household()[1]
        if household is not None:
            current = current_week_start(household, today_of(household, self._clock))
            data["current"] = current.isoformat()
            data["next"] = (current + timedelta(days=7)).isoformat()
        return ApiAnswer(200, data)

    def _start(self, text: str) -> date:
        """A week's start from the path: a date, or `current`."""
        if text == "current":
            household = self._household()
            return current_week_start(household, today_of(household, self._clock))
        return _date(text, "start_date")

    def _week_view(self, start: date) -> dict[str, Any]:
        """The week with everything a page draws of it (KW-5)."""
        version, week = self._store.read_week(start)
        if week is None:
            raise _Fault(
                404,
                f"there is no week starting {start.isoformat()}",
                start_date=start.isoformat(),
            )
        kitchen = load_kitchen(self._store)
        household = self._household()
        now = local_now(household, self._clock)
        listed = shopping_list(kitchen, week)
        ratings = [
            {"recipe": recipe.name, **rating.to_json()}
            for recipe in kitchen.recipes
            for rating in recipe.ratings
            if rating.week == start
        ]
        return {
            "version": version,
            "week": week.to_json(),
            "start_date": start.isoformat(),
            "previous": (start - timedelta(days=7)).isoformat(),
            "next": (start + timedelta(days=7)).isoformat(),
            "people": [person.display_name for person in kitchen.people],
            "attendance": {
                slot.date.isoformat(): sorted(attendance(kitchen, week, slot.date))
                for slot in week.slots
            },
            "shopping_list": {
                "delivery": [_line_json(line) for line in listed.delivery],
                "produce": [_line_json(line) for line in listed.produce],
            },
            "ratings": ratings,
            "today": now.date().isoformat(),
            "local_time": now.strftime("%H:%M"),
        }

    def _alternatives(
        self, start: date, on: date, query: Mapping[str, list[str]]
    ) -> ApiAnswer:
        """The candidates of KA-6 for a night, and one line when there are none."""
        try:
            count = int(query.get("n", ["3"])[0])
        except ValueError:
            count = 0
        if not 1 <= count <= MAX_ALTERNATIVES:
            raise _Fault(400, f"n is a whole number from 1 to {MAX_ALTERNATIVES}")
        week = self._store.read_week(start)[1]
        if week is None:
            raise _Fault(
                404,
                f"there is no week starting {start.isoformat()}",
                start_date=start.isoformat(),
            )
        found = propose_alternatives(load_kitchen(self._store), week, on, count)
        return ApiAnswer(
            200,
            {
                "date": on.isoformat(),
                "alternatives": [item.to_json() for item in found.candidates],
                "reason": found.reason,
            },
        )

    def _newest(self) -> ApiAnswer:
        lines = self._store.read_journal()
        if not lines:
            return ApiAnswer(200, {})
        line = lines[-1]
        return ApiAnswer(
            200,
            {
                "text": journal_text(line),
                "person": line.person,
                "source": line.source,
            },
        )

    # --- writes ------------------------------------------------------------------------

    def _post(self, parts: list[str], body: dict[str, Any], asker: Asker) -> ApiAnswer:
        store, clock = self._store, self._clock
        stale = body.pop("version", None)
        match parts:
            case ["household"]:
                self._fresh(stale, HOUSEHOLD_FILE, store.read_household()[0])
                household = operations.set_household(
                    store, asker, clock, Household.from_json(body.get("household"))
                )
                return ApiAnswer(
                    200,
                    {
                        "version": store.read_household()[0],
                        "household": household.to_json(),
                    },
                )
            case ["people"]:
                self._fresh(stale, PEOPLE_FILE, store.read_people()[0])
                person = operations.upsert_person(
                    store, asker, clock, Person.from_json(body.get("person"))
                )
                return ApiAnswer(
                    200,
                    {
                        "version": store.read_people()[0],
                        "person": self._person_json(person),
                    },
                )
            case ["ingredients"]:
                self._fresh(stale, INGREDIENTS_FILE, store.read_ingredients()[0])
                ingredient = operations.upsert_ingredient(
                    store, asker, clock, Ingredient.from_json(body.get("ingredient"))
                )
                return ApiAnswer(
                    200,
                    {
                        "version": store.read_ingredients()[0],
                        "ingredient": ingredient.to_json(),
                    },
                )
            case ["recipes"] | ["recipes", "experiment"]:
                self._fresh(stale, RECIPES_FILE, store.read_recipes()[0])
                write = (
                    operations.upsert_recipe
                    if len(parts) == 1
                    else operations.add_experiment_recipe
                )
                recipe = write(
                    store, asker, clock, Recipe.from_json(body.get("recipe"))
                )
                return self._recipe_answer(recipe)
            case ["recipes", name, "rating"]:
                self._fresh(stale, RECIPES_FILE, store.read_recipes()[0])
                eater = body.get("person")
                if eater is not None and not isinstance(eater, str):
                    raise _Fault(400, "person is text, or left out")
                recipe = operations.add_rating(
                    store,
                    asker,
                    clock,
                    name,
                    _date(body.get("week"), "week"),
                    _text(body, "thumbs"),
                    # The tablet is everyone's: an empty person is nobody's (KW-21).
                    (eater or "").strip() or None,
                )
                return self._recipe_answer(recipe)
            case ["pantry"]:
                self._fresh(stale, PANTRY_FILE, store.read_pantry()[0])
                item = operations.upsert_pantry_item(
                    store, asker, clock, PantryItem.from_json(body.get("item"))
                )
                return ApiAnswer(
                    200, {"version": store.read_pantry()[0], "item": item.to_json()}
                )
            case ["pantry", "observe"]:
                self._fresh(stale, PANTRY_FILE, store.read_pantry()[0])
                text = _text(body, "ingredient")
                level = body.get("level")
                if isinstance(level, bool) or not isinstance(level, str | int):
                    raise _Fault(400, "level is a level's name, or a whole number")
                with self._candidates(text):
                    item = operations.observe_pantry(store, asker, clock, text, level)
                return ApiAnswer(
                    200, {"version": store.read_pantry()[0], "item": item.to_json()}
                )
            case ["weeks"]:
                week = operations.get_or_create_week(
                    store, asker, clock, _date(body.get("start_date"), "start_date")
                )
                return ApiAnswer(200, self._week_view(week.start_date))
            case ["weeks", start, action]:
                return self._week_write(
                    _date(start, "start_date"), action, body, stale, asker
                )
            case ["undo"]:
                undone = operations.undo(store, asker, clock)
                return ApiAnswer(
                    200,
                    {
                        "undone": journal_text(undone),
                        "versions": versions(store, clock),
                    },
                )
            case ["import"]:
                seed = operations.parse_seed(
                    {key: value for key, value in body.items() if key != "person"}
                )
                operations.import_seed(store, asker, clock, seed)
                return ApiAnswer(200, {"versions": versions(store, clock)})
            case ["plan"]:
                return self._turn(TURN_PLAN, body, asker)
            case ["ask"]:
                return self._turn(TURN_ASK, body, asker)
        if _is_read_path(parts):
            return ApiAnswer(
                405, {"error": "this endpoint answers GET only"}, allow="GET"
            )
        raise _Fault(404, f"no kitchen endpoint at /{'/'.join(parts)}")

    def _recipe_answer(self, recipe: Recipe) -> ApiAnswer:
        return ApiAnswer(
            200,
            {"version": self._store.read_recipes()[0], "recipe": recipe.to_json()},
        )

    def _fresh(self, said: object, file: str, version: int) -> None:
        """Refuse a write built on a stale view, in KS-2's words, before anything is called."""
        if said is None:
            return
        if isinstance(said, bool) or not isinstance(said, int):
            raise _Fault(400, "version is a whole number")
        if said != version:
            raise VersionConflict(
                f"{file} is at version {version}, and this write was built from "
                f"version {said}"
            )

    def _candidates(self, text: str) -> _Candidates:
        return _Candidates(self._store, text)

    def _week_write(
        self,
        start: date,
        action: str,
        body: dict[str, Any],
        stale: object,
        asker: Asker,
    ) -> ApiAnswer:
        store, clock = self._store, self._clock
        if action not in WEEK_WRITES:
            if action == "alternatives":
                return ApiAnswer(
                    405, {"error": "this endpoint answers GET only"}, allow="GET"
                )
            raise _Fault(404, f"no kitchen endpoint at /weeks/{start}/{action}")
        self._fresh(stale, week_file(start), store.read_week(start)[0])
        if action == "goals":
            operations.set_goals(
                store, asker, clock, start, Goals.from_json(body.get("goals"))
            )
        elif action == "override":
            home = body.get("home")
            if not isinstance(home, bool):
                raise _Fault(400, "home is true or false")
            operations.set_override(
                store,
                asker,
                clock,
                start,
                _text(body, "person"),
                _date(body.get("date"), "date"),
                home,
            )
        elif action == "slot":
            servings = body.get("servings")
            if servings is not None and (
                isinstance(servings, bool) or not isinstance(servings, int)
            ):
                raise _Fault(400, "servings is a whole number")
            operations.set_slot(
                store,
                asker,
                clock,
                start,
                _date(body.get("date"), "date"),
                _text(body, "kind"),
                _opt_text(body, "recipe"),
                _opt_text(body, "rationale") or "",
                servings,
            )
        elif action == "swap":
            operations.swap_slots(
                store,
                asker,
                clock,
                start,
                _date(body.get("date_a"), "date_a"),
                _date(body.get("date_b"), "date_b"),
            )
        elif action == "lock":
            locked = body.get("locked")
            if not isinstance(locked, bool):
                raise _Fault(400, "locked is true or false")
            operations.lock_slot(
                store, asker, clock, start, _date(body.get("date"), "date"), locked
            )
        elif action == "extra":
            produce = body.get("is_produce")
            if produce is not None and not isinstance(produce, bool):
                raise _Fault(400, "is_produce is true or false")
            ingredient = _opt_text(body, "ingredient")
            with self._candidates(ingredient or ""):
                operations.add_extra_item(
                    store,
                    asker,
                    clock,
                    start,
                    _opt_text(body, "text") or "",
                    produce,
                    ingredient,
                    _opt_text(body, "category"),
                )
        else:
            operations.accept_week(store, asker, clock, start)
        return ApiAnswer(200, self._week_view(start))

    def _turn(self, kind: str, body: dict[str, Any], asker: Asker) -> ApiAnswer:
        start = _date(body.get("start_date"), "start_date")
        on: date | None = None
        text = ""
        if kind == TURN_ASK:
            if body.get("date") is not None:
                on = _date(body.get("date"), "date")
            said = body.get("text")
            text = " ".join(said.split()) if isinstance(said, str) else ""
            if not 1 <= len(text) <= MAX_ASK:
                raise _Fault(400, f"text is 1 to {MAX_ASK} characters")
        if self.turns is None:
            return ApiAnswer(501, {"refused": NO_TURNS})
        try:
            turn = self.turns.start(
                kind, asker.device, asker.person, start, on, text, asker.source
            )
        except TurnBusy as busy:
            return ApiAnswer(409, {"refused": str(busy) or BUSY})
        return ApiAnswer(202, {"turn": turn})

    # --- the stream --------------------------------------------------------------------

    def events(self, admitted: Admitted, ping: float = PING_SECONDS) -> Iterator[bytes]:
        """The frames of one device's event stream (KW-7).

        One `version` frame at once, then each event as it is published, and
        a ping comment whenever `ping` seconds pass with none. A `plan` or
        an `ask` event goes to the device whose turn it is, without its key.
        """
        subscription = self._events.subscribe()
        device = admitted.key

        def frames() -> Iterator[bytes]:
            try:
                yield frame(EVENT_VERSION, versions(self._store, self._clock))
                while not subscription.closed:
                    event = subscription.next(ping)
                    if event is None:
                        yield PING
                        continue
                    name = str(event.pop("event", EVENT_VERSION))
                    turn = name in (EVENT_PLAN, EVENT_ASK)
                    # A turn's progress is its own device's, and its key is never sent.
                    if turn and event.pop("device", None) != device:
                        continue
                    yield frame(name, event)
            finally:
                subscription.close()

        return frames()


def frame(name: str, data: Mapping[str, Any]) -> bytes:
    """One server-sent event."""
    text = json.dumps(dict(data), ensure_ascii=False)
    return f"event: {name}\ndata: {text}\n\n".encode()


class _Candidates:
    """Around a write that resolves a text: a refusal gains the three candidates (KW-8)."""

    def __init__(self, store: KitchenStore, text: str) -> None:
        self._store = store
        self._text = text

    def __enter__(self) -> None:
        return None

    def __exit__(
        self, kind: object, error: BaseException | None, trace: object
    ) -> None:
        if not isinstance(error, KitchenRefused) or not self._text:
            return
        found = operations.match_ingredient(
            self._store.read_ingredients()[1], self._text
        )
        if found.ingredient is None and found.candidates:
            names = [item.ingredient.canonical_name for item in found.candidates]
            raise _Fault(409, str(error), refused=str(error), candidates=names)


WEEK_WRITES = ("goals", "override", "slot", "swap", "lock", "extra", "accept")
_READS = ("household", "people", "ingredients", "recipes", "pantry", "weeks")


def _is_read_path(parts: list[str]) -> bool:
    """Whether a path is one that answers `GET` only."""
    return (
        parts in (["versions"], ["journal", "newest"])
        or (len(parts) == 2 and parts[0] == "weeks")
        or (len(parts) == 4 and parts[0] == "weeks" and parts[2] == "alternatives")
    )


def _is_write_path(parts: list[str]) -> bool:
    """Whether a path is one that answers `POST` only."""
    return (
        parts
        in (
            ["undo"],
            ["import"],
            ["plan"],
            ["ask"],
            ["pantry", "observe"],
            ["recipes", "experiment"],
        )
        or (len(parts) == 3 and parts[0] == "recipes" and parts[2] == "rating")
        or (len(parts) == 3 and parts[0] == "weeks" and parts[2] in WEEK_WRITES)
    )


def _recipe_json(recipe: Recipe, servings: int | None) -> dict[str, Any]:
    """The recipe; with `servings`, each quantity scaled by `servings / servings_base`."""
    data = recipe.to_json()
    if servings is None:
        return data
    scale = servings / recipe.servings_base
    for ingredient in data.get("ingredients", []):
        qty = ingredient.get("qty")
        if isinstance(qty, int | float) and not isinstance(qty, bool):
            ingredient["qty"] = round(qty * scale, 2)
    data["servings"] = servings
    return data


def _date(value: object, key: str) -> date:
    if not isinstance(value, str):
        raise _Fault(400, f"{key} is a date, as 2026-12-07")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise _Fault(400, f"{key} is a date, as 2026-12-07") from None


def _text(body: Mapping[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _Fault(400, f"{key} is missing")
    return value


def _opt_text(body: Mapping[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _Fault(400, f"{key} is text")
    return value


__all__ = [
    "MAX_BODY",
    "WEEK_DAYS",
    "ApiAnswer",
    "KitchenApi",
    "KitchenEvents",
    "KitchenTurn",
    "PublishingKitchenStore",
    "Subscription",
    "TurnBusy",
    "TurnRunner",
    "frame",
    "journal_text",
    "read_body",
    "surface",
    "versions",
]
