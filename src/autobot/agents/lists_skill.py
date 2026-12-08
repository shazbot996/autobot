"""The lists skill: the code behind the five list tools and the `lists` agent (TK-5). No drawing.

One `ListsSkill` holds all the logic, and both doors call it: Mother's tools
(`autobot.agents.tools.lists_tools`) and the keyword agent
(`autobot.agents.lists_agent`). Neither door has logic the other lacks.

The "shopping" list is not a list of the skill's own: it is the kitchen
store's one shopping list, the current week's `extra_items`, read and written
through the kitchen's operations (TK-7, KS-14, KS-16). Every other list lives
behind the `ListStore` seam, in Cloud Storage (TK-9). While no bucket is set
there is no such store, and every list but "shopping" answers one line.

The skill counts its calls to the `ListStore` against its two limits, in
`run/lists-calls.json` (TK-11). A shopping call is not counted: it never
leaves the NUC.

Every result is short text (TK-6): `list_lists` and `read_list` give a small
JSON object, the other three one sentence. Every refusal is a `ListError`
whose message is one line.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import TypeVar

from autobot.agents.lists_names import (
    SHOPPING,
    display_name,
    item_key,
    item_text,
    list_key,
)
from autobot.agents.lists_store import ListError, ListStore, NoSuchList
from autobot.agents.weather_api import RateControl
from autobot.kitchen import operations as kitchen_operations
from autobot.kitchen.models import WEEK_DAYS, Asker, Household, KitchenError
from autobot.kitchen.store import KitchenStore

# Where the moments of the skill's calls to Cloud Storage are kept (TK-11).
CALLS_FILE = "run/lists-calls.json"

NO_BUCKET = "no lists bucket is set; only the shopping list works"
NO_HOUSEHOLD = "the kitchen has no household yet, so there is no shopping list"
NEEDS_NAME = "a list needs a name"
NEEDS_ITEM = "an item needs its words"
EXISTS = "the {name} list already exists"
NO_LIST = "there is no {name} list"
MADE = "Made the {name} list."
ADDED = "Added {item} to the {name} list."
REMOVED = "Removed {item} from the {name} list."
NOT_THERE = "{item} was not on the {name} list."

T = TypeVar("T")


def week_start_on_or_before(today: date, week_start: str) -> date:
    """The newest `week_start` day on or before `today`."""
    back = (today.weekday() - WEEK_DAYS.index(week_start)) % 7
    return today - timedelta(days=back)


def _text(value: str) -> str:
    return " ".join(str(value).split())


class ListsSkill:
    """The five operations of TK-7, for both doors.

    `store` is None while no bucket is set. `kitchen` gives the kitchen
    store when the shopping list is first asked for. `clock` is the wall
    clock, aware. `asker` is who the kitchen's journal says asked: its
    source is `voice` for the keyword door and `agent` for Mother's tools,
    and an empty person is read as the household's owner (KS-4).
    """

    def __init__(
        self,
        store: ListStore | None,
        kitchen: Callable[[], KitchenStore],
        rate: RateControl,
        clock: Callable[[], datetime],
        asker: Asker,
    ) -> None:
        self._store = store
        self._kitchen = kitchen
        self._rate = rate
        self._clock = clock
        self._asker = asker

    def as_asker(self, asker: Asker) -> ListsSkill:
        """The same skill, the same store and the same count, asked by another door."""
        return ListsSkill(self._store, self._kitchen, self._rate, self._clock, asker)

    # --- the five operations ------------------------------------------------------

    def list_lists(self) -> str:
        """The names of every list, "shopping" first, as a small JSON object."""
        names = [SHOPPING]
        store = self._store
        if store is not None:
            listed = self._counted(store.names)
            # A bucket object by that name is never listed: there is one shopping list.
            names += sorted(
                (name for name in listed if list_key(name) != SHOPPING), key=list_key
            )
        return json.dumps({"lists": names}, ensure_ascii=False)

    def create_list(self, name: str) -> str:
        """Make an empty list; refuses a name that exists, and says it exists."""
        shown = self._name(name)
        if shown == SHOPPING:
            raise ListError(EXISTS.format(name=SHOPPING))
        store = self._bucket()
        self._counted(lambda: store.create(display_name(name)))
        return MADE.format(name=shown)

    def add_item(self, name: str, item: str) -> str:
        """Add the item to a list that exists."""
        shown, text = self._name(name), self._item(item)
        if shown == SHOPPING:
            kitchen, asker, week = self._shopping()
            self._kitchen_call(
                lambda: kitchen_operations.get_or_create_week(
                    kitchen, asker, self._clock, week
                )
            )
            self._kitchen_call(
                lambda: kitchen_operations.add_extra_item(
                    kitchen, asker, self._clock, week, text
                )
            )
        else:
            store = self._bucket()
            self._counted(lambda: store.add(shown, text), shown)
        return ADDED.format(item=text, name=shown)

    def remove_item(self, name: str, item: str) -> str:
        """Remove the item from the list, and say so when it was not there."""
        shown, text = self._name(name), self._item(item)
        if shown == SHOPPING:
            kitchen, asker, week = self._shopping()
            found = self._kitchen_call(lambda: kitchen.read_week(week))[1]
            wanted = item_key(text)
            if found is None or all(
                item_key(extra.text) != wanted for extra in found.extra_items
            ):
                return NOT_THERE.format(item=text, name=shown)
            self._kitchen_call(
                lambda: kitchen_operations.remove_extra_item(
                    kitchen, asker, self._clock, week, text
                )
            )
            return REMOVED.format(item=text, name=shown)
        store = self._bucket()
        removed = self._counted(lambda: store.remove(shown, text), shown)
        return (REMOVED if removed else NOT_THERE).format(item=text, name=shown)

    def read_list(self, name: str) -> str:
        """The list's items, in the order they were added, as a small JSON object."""
        shown = self._name(name)
        if shown == SHOPPING:
            kitchen, _, week = self._shopping()
            found = self._kitchen_call(lambda: kitchen.read_week(week))[1]
            items = [extra.text for extra in found.extra_items] if found else []
        else:
            store = self._bucket()
            items = list(self._counted(lambda: store.items(shown), shown))
        return json.dumps({"list": shown, "items": items}, ensure_ascii=False)

    # --- what the operations share ----------------------------------------------------

    def _name(self, name: str) -> str:
        key = list_key(str(name))
        if not key:
            raise ListError(NEEDS_NAME)
        return key

    def _item(self, item: str) -> str:
        text = item_text(str(item))
        if not item_key(text):
            raise ListError(NEEDS_ITEM)
        return text

    def _bucket(self) -> ListStore:
        if self._store is None:
            raise ListError(NO_BUCKET)
        return self._store

    def _counted(self, call: Callable[[], T], name: str = "") -> T:
        """One call to the `ListStore`, counted against the skill's limits (TK-11)."""
        refusal = self._rate.refusal()
        if refusal:
            # `RateControl` words its line for the weather agent.
            raise ListError(refusal.replace("the weather agent's", "the lists skill's"))
        self._rate.record()
        try:
            return call()
        except NoSuchList:
            raise NoSuchList(NO_LIST.format(name=name)) from None

    def _kitchen_call(self, call: Callable[[], T]) -> T:
        try:
            return call()
        except KitchenError as error:
            raise ListError(_text(str(error))) from None

    def _shopping(self) -> tuple[KitchenStore, Asker, date]:
        """The kitchen store, who asks, and the current week's start (TK-7)."""
        kitchen = self._kitchen()
        household: Household | None = self._kitchen_call(kitchen.read_household)[1]
        if household is None:
            raise ListError(NO_HOUSEHOLD)
        today = self._clock().astimezone(household.zone()).date()
        asker = self._asker
        if not asker.person:
            asker = dataclasses.replace(asker, person=household.owner)
        return kitchen, asker, week_start_on_or_before(today, household.week_start)
