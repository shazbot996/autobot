"""The kitchen store's seam: the `KitchenStore` protocol and its file implementation.

One file per collection, each `{version, items}` (`{version, item}` for the
household and for a week), written whole and atomically, with an append-only
journal beside them (KS-1 to KS-5). The operations are written against the
protocol and never against a path. The in-memory fake is in
`tests/kitchen/kitchen_fakes.py`; it and `FileKitchenStore` share
`DocumentKitchenStore`, so both keep the same versions and the same conflicts.
"""

from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from autobot.config import repo_root
from autobot.kitchen.models import (
    Household,
    Ingredient,
    JournalLine,
    KitchenError,
    PantryItem,
    Person,
    Recipe,
    Week,
)

HOUSEHOLD_FILE = "household.json"
PEOPLE_FILE = "people.json"
INGREDIENTS_FILE = "ingredients.json"
RECIPES_FILE = "recipes.json"
PANTRY_FILE = "pantry.json"
WEEKS_DIR = "weeks"
JOURNAL_FILE = "journal.jsonl"

# The five collections that are one file each, in the order they are shown.
COLLECTION_FILES = (
    HOUSEHOLD_FILE,
    PEOPLE_FILE,
    INGREDIENTS_FILE,
    RECIPES_FILE,
    PANTRY_FILE,
)

KITCHEN_DIR_ENV = "AUTOBOT_KITCHEN_DIR"


class VersionConflict(KitchenError):
    """A write was built from a version the file is no longer at (KS-2)."""


def week_file(start_date: date) -> str:
    """The name of a week's file, under the store's directory."""
    return f"{WEEKS_DIR}/{start_date.isoformat()}.json"


def default_kitchen_dir() -> Path:
    """`data/kitchen/` in the checkout: the owner's store (KS-1)."""
    return repo_root() / "data" / "kitchen"


def kitchen_dir(override: str | Path | None = None) -> Path:
    """The store's directory: `override`, else `AUTOBOT_KITCHEN_DIR`, else `data/kitchen/`."""
    if override:
        return Path(override).expanduser()
    from_environment = os.environ.get(KITCHEN_DIR_ENV, "")
    if from_environment:
        return Path(from_environment).expanduser()
    return default_kitchen_dir()


class KitchenStore(Protocol):
    """One read and one versioned write per collection, and the journal (KS-5).

    A read gives the file's version and its documents; a missing file reads
    as version 0 and empty. A write names the version it was built from,
    refuses with `VersionConflict` when the file is at any other, and gives
    back the new version.
    """

    def read_household(self) -> tuple[int, Household | None]: ...
    def write_household(
        self, household: Household | None, expected_version: int
    ) -> int: ...

    def read_people(self) -> tuple[int, tuple[Person, ...]]: ...
    def write_people(self, people: Sequence[Person], expected_version: int) -> int: ...

    def read_ingredients(self) -> tuple[int, tuple[Ingredient, ...]]: ...
    def write_ingredients(
        self, ingredients: Sequence[Ingredient], expected_version: int
    ) -> int: ...

    def read_recipes(self) -> tuple[int, tuple[Recipe, ...]]: ...
    def write_recipes(
        self, recipes: Sequence[Recipe], expected_version: int
    ) -> int: ...

    def read_pantry(self) -> tuple[int, tuple[PantryItem, ...]]: ...
    def write_pantry(
        self, pantry: Sequence[PantryItem], expected_version: int
    ) -> int: ...

    def read_week(self, start_date: date) -> tuple[int, Week | None]: ...
    def write_week(
        self, start_date: date, week: Week | None, expected_version: int
    ) -> int: ...
    def list_weeks(self) -> tuple[date, ...]: ...

    def append_journal(self, line: JournalLine) -> None: ...
    def read_journal(self) -> tuple[JournalLine, ...]: ...


class DocumentKitchenStore(ABC):
    """`KitchenStore` over whole JSON documents that a subclass keeps somewhere.

    The subclass reads and writes a file's text and appends to the journal;
    the versions, the conflicts and the shapes are here.
    """

    @abstractmethod
    def _read_text(self, name: str) -> str | None:
        """The text of the file of that name; None when there is none."""

    @abstractmethod
    def _write_text(self, name: str, text: str) -> None:
        """Replace the file of that name, whole and atomically."""

    @abstractmethod
    def _week_names(self) -> list[str]:
        """The names of the week files that exist."""

    @abstractmethod
    def _append_line(self, text: str) -> None:
        """Append one line to the journal."""

    @abstractmethod
    def _journal_text(self) -> str:
        """The journal, whole; empty when there is none."""

    # --- one file -------------------------------------------------------------

    def _read(self, name: str, key: str) -> tuple[int, Any]:
        text = self._read_text(name)
        if text is None:
            return 0, None
        try:
            body = json.loads(text)
        except ValueError:
            raise KitchenError(f"{name} is not JSON") from None
        version = body.get("version") if isinstance(body, dict) else None
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise KitchenError(f"{name} carries no version")
        return version, body.get(key)

    def _write(self, name: str, key: str, payload: Any, expected_version: int) -> int:
        version, _ = self._read(name, key)
        if version != expected_version:
            raise VersionConflict(
                f"{name} is at version {version}, and this write was built from "
                f"version {expected_version}"
            )
        body = {"version": version + 1, key: payload}
        self._write_text(name, json.dumps(body, ensure_ascii=False, indent=2) + "\n")
        return version + 1

    def _read_items[T](
        self, name: str, parse: Callable[[object], T]
    ) -> tuple[int, tuple[T, ...]]:
        version, items = self._read(name, "items")
        if items is None:
            return version, ()
        if not isinstance(items, list):
            raise KitchenError(f"{name}: 'items' must be a list")
        return version, tuple(parse(item) for item in items)

    # --- the collections ------------------------------------------------------

    def read_household(self) -> tuple[int, Household | None]:
        version, item = self._read(HOUSEHOLD_FILE, "item")
        return version, None if item is None else Household.from_json(item)

    def write_household(
        self, household: Household | None, expected_version: int
    ) -> int:
        payload = None if household is None else household.to_json()
        return self._write(HOUSEHOLD_FILE, "item", payload, expected_version)

    def read_people(self) -> tuple[int, tuple[Person, ...]]:
        return self._read_items(PEOPLE_FILE, Person.from_json)

    def write_people(self, people: Sequence[Person], expected_version: int) -> int:
        return self._write(
            PEOPLE_FILE, "items", [p.to_json() for p in people], expected_version
        )

    def read_ingredients(self) -> tuple[int, tuple[Ingredient, ...]]:
        return self._read_items(INGREDIENTS_FILE, Ingredient.from_json)

    def write_ingredients(
        self, ingredients: Sequence[Ingredient], expected_version: int
    ) -> int:
        payload = [item.to_json() for item in ingredients]
        return self._write(INGREDIENTS_FILE, "items", payload, expected_version)

    def read_recipes(self) -> tuple[int, tuple[Recipe, ...]]:
        return self._read_items(RECIPES_FILE, Recipe.from_json)

    def write_recipes(self, recipes: Sequence[Recipe], expected_version: int) -> int:
        payload = [recipe.to_json() for recipe in recipes]
        return self._write(RECIPES_FILE, "items", payload, expected_version)

    def read_pantry(self) -> tuple[int, tuple[PantryItem, ...]]:
        return self._read_items(PANTRY_FILE, PantryItem.from_json)

    def write_pantry(self, pantry: Sequence[PantryItem], expected_version: int) -> int:
        payload = [item.to_json() for item in pantry]
        return self._write(PANTRY_FILE, "items", payload, expected_version)

    # --- the weeks ------------------------------------------------------------

    def read_week(self, start_date: date) -> tuple[int, Week | None]:
        version, item = self._read(week_file(start_date), "item")
        return version, None if item is None else Week.from_json(item)

    def write_week(
        self, start_date: date, week: Week | None, expected_version: int
    ) -> int:
        if week is not None and week.start_date != start_date:
            raise KitchenError(
                f"week {week.start_date.isoformat()} cannot be written as "
                f"{week_file(start_date)}"
            )
        payload = None if week is None else week.to_json()
        return self._write(week_file(start_date), "item", payload, expected_version)

    def list_weeks(self) -> tuple[date, ...]:
        """The start dates of the weeks that exist, oldest first.

        A week whose making was undone is a file whose `item` is null, and is
        not listed.
        """
        starts: list[date] = []
        for name in self._week_names():
            try:
                start = date.fromisoformat(Path(name).stem)
            except ValueError:
                continue
            if self.read_week(start)[1] is not None:
                starts.append(start)
        return tuple(sorted(starts))

    # --- the journal ----------------------------------------------------------

    def append_journal(self, line: JournalLine) -> None:
        self._append_line(json.dumps(line.to_json(), ensure_ascii=False) + "\n")

    def read_journal(self) -> tuple[JournalLine, ...]:
        """The journal's lines, newest last."""
        lines: list[JournalLine] = []
        for number, text in enumerate(self._journal_text().splitlines(), start=1):
            try:
                lines.append(JournalLine.from_json(json.loads(text)))
            except ValueError:
                raise KitchenError(
                    f"{JOURNAL_FILE}: line {number} is not JSON"
                ) from None
        return tuple(lines)


class FileKitchenStore(DocumentKitchenStore):
    """The store on disk, under one directory (KS-1 to KS-4).

    A write goes to a temporary file in the same directory, is flushed and
    synced, and is moved into place with `os.replace`, so a reader never sees
    half a file. The journal is opened for appending only: nothing here
    truncates or rewrites it. The directory is made on the first write, never
    on a read.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def _read_text(self, name: str) -> str | None:
        try:
            return (self.directory / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def _write_text(self, name: str, text: str) -> None:
        target = self.directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, target)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    def _week_names(self) -> list[str]:
        weeks = self.directory / WEEKS_DIR
        if not weeks.is_dir():
            return []
        return sorted(
            path.name for path in weeks.glob("*.json") if not path.name.startswith(".")
        )

    def _append_line(self, text: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / JOURNAL_FILE).open("a", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())

    def _journal_text(self) -> str:
        try:
            return (self.directory / JOURNAL_FILE).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""
