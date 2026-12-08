"""Fakes for the kitchen tests: a clock that is set, and a store that is memory.

`InMemoryKitchenStore` keeps the same collections, the same versions, the
same conflicts and the same journal as the file store, and touches no disk
(KS-5). `seeded` gives a store with the committed invented household in it.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from autobot.kitchen.models import Asker
from autobot.kitchen.operations import import_seed, parse_seed
from autobot.kitchen.store import WEEKS_DIR, DocumentKitchenStore

SEED_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "kitchen" / "seed.json"

# The fixture household's week starts on a Monday; this is one.
MONDAY = date(2026, 12, 7)

ROOM = Asker(source="voice", person="Marta", device="room")
PHONE = Asker(source="web", person="Marta", device="aa:bb:cc:dd:ee:01")
TABLET = Asker(source="display", person="Tobias", device="aa:bb:cc:dd:ee:02")
IMPORT = Asker(source="import")


class FakeClock:
    """A clock that says what it was last set to."""

    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 12, 8, 18, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def set(self, now: datetime) -> None:
        self.now = now


class InMemoryKitchenStore(DocumentKitchenStore):
    """The kitchen store with no disk under it."""

    def __init__(self) -> None:
        self.files: dict[str, str] = {}
        self.journal: list[str] = []
        self.writes = 0

    def _read_text(self, name: str) -> str | None:
        return self.files.get(name)

    def _write_text(self, name: str, text: str) -> None:
        self.files[name] = text
        self.writes += 1

    def _week_names(self) -> list[str]:
        prefix = f"{WEEKS_DIR}/"
        return sorted(
            name[len(prefix) :] for name in self.files if name.startswith(prefix)
        )

    def _append_line(self, text: str) -> None:
        self.journal.append(text)

    def _journal_text(self) -> str:
        return "".join(self.journal)


def seed_object() -> dict[str, Any]:
    """The committed seed, as the JSON object it is."""
    loaded: dict[str, Any] = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return loaded


def seeded(clock: FakeClock | None = None) -> InMemoryKitchenStore:
    """A fake store holding the committed seed, at version 1 throughout."""
    store = InMemoryKitchenStore()
    import_seed(store, IMPORT, clock or FakeClock(), parse_seed(seed_object()))
    return store
