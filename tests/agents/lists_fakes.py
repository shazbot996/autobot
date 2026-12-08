"""Fakes for the lists skill's tests: a `ListStore` that is a dict, and the rig's seams.

`FakeListStore` keeps the lists in memory, compares names and items as the
real stores do (TK-8), and counts its calls. `lists_context` gives a
`ToolContext` on fakes only: the fake list store, the kitchen's in-memory
store seeded with the invented household, and a fixed clock. Nothing here
touches a disk outside the test's own directory or opens a connection.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from autobot.agents.lists_names import item_key, list_key
from autobot.agents.lists_store import ListError, ListStore, NoSuchList
from autobot.agents.tools.registry import ToolContext
from autobot.config import Config
from kitchen.kitchen_fakes import InMemoryKitchenStore, seeded

# A Tuesday in the week the kitchen fixture's Monday starts.
NOW = datetime(2026, 12, 8, 18, 0, 0, tzinfo=UTC)


class FakeListStore:
    """A `ListStore` in memory: `lists` by key, each its name and its items."""

    def __init__(self) -> None:
        self.lists: dict[str, tuple[str, list[str]]] = {}
        self.calls: list[str] = []

    def _items(self, name: str) -> list[str]:
        try:
            return self.lists[list_key(name)][1]
        except KeyError:
            raise NoSuchList(f"there is no {list_key(name)} list") from None

    def names(self) -> tuple[str, ...]:
        self.calls.append("names")
        return tuple(name for name, _ in self.lists.values())

    def create(self, name: str) -> None:
        self.calls.append("create")
        key = list_key(name)
        if key in self.lists:
            raise ListError(f"the {key} list already exists")
        self.lists[key] = (name, [])

    def add(self, name: str, item: str) -> None:
        self.calls.append("add")
        self._items(name).append(item)

    def remove(self, name: str, item: str) -> bool:
        self.calls.append("remove")
        items = self._items(name)
        for index, text in enumerate(items):
            if item_key(text) == item_key(item):
                del items[index]
                return True
        return False

    def items(self, name: str) -> tuple[str, ...]:
        self.calls.append("items")
        return tuple(self._items(name))


class WallClock:
    """A wall clock that says what it was last set to."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def lists_context(
    config: Config,
    repo: Path,
    *,
    store: ListStore | None = None,
    kitchen: InMemoryKitchenStore | None = None,
    clock: WallClock | None = None,
) -> ToolContext:
    """A tool context on fakes: `repo` is the test's own directory."""
    held = kitchen if kitchen is not None else seeded()
    return ToolContext(
        config=config,
        repo=repo,
        wall_clock=clock or WallClock(),
        kitchen=lambda: held,
        lists_store=store if store is not None else FakeListStore(),
    )
