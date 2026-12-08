"""The lists skill's seam: `ListStore`, and the errors a list operation raises (TK-9). No drawing.

`ListStore` is a protocol with the five operations of TK-7. Its Cloud Storage
implementation is `autobot.agents.lists_gcs.GcsListStore`; the in-memory fake
is in `tests/agents/lists_fakes.py`. A store compares names with
`lists_names.list_key` and items with `item_key`, and keeps the name a list
was created with.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class ListError(Exception):
    """A list operation refused or failed. The message is one line.

    It never holds a URL, a token or a key (TK-6).
    """


class NoSuchList(ListError):
    """The list named does not exist."""


class ListStore(Protocol):
    """The five operations of TK-7, over the lists the skill owns."""

    def names(self) -> tuple[str, ...]:
        """The name of every list, as each was created."""

    def create(self, name: str) -> None:
        """Make an empty list; `ListError` when one of that name exists."""

    def add(self, name: str, item: str) -> None:
        """Add the item to the list; `NoSuchList` when there is none."""

    def remove(self, name: str, item: str) -> bool:
        """Remove the item; False when it was not there. `NoSuchList` when there is no list."""

    def items(self, name: str) -> tuple[str, ...]:
        """The list's items, in the order they were added; `NoSuchList` when there is none."""


class LazyListStore:
    """A `ListStore` made when it is first used, not when the face starts (GC-4)."""

    def __init__(self, make: Callable[[], ListStore]) -> None:
        self._make = make
        self._store: ListStore | None = None

    def _made(self) -> ListStore:
        if self._store is None:
            self._store = self._make()
        return self._store

    def names(self) -> tuple[str, ...]:
        return self._made().names()

    def create(self, name: str) -> None:
        self._made().create(name)

    def add(self, name: str, item: str) -> None:
        self._made().add(name, item)

    def remove(self, name: str, item: str) -> bool:
        return self._made().remove(name, item)

    def items(self, name: str) -> tuple[str, ...]:
        return self._made().items(name)
