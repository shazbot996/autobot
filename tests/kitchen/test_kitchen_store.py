"""The kitchen store: versions, conflicts, atomic writes and the journal.

The shared tests run against both the file store, in a temporary directory,
and the in-memory fake (KS-5). Nothing reads or writes `data/kitchen/`.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from autobot.config import repo_root
from autobot.kitchen.models import (
    Household,
    Ingredient,
    JournalLine,
    PantryItem,
    Person,
    Recipe,
    Week,
)
from autobot.kitchen.store import (
    JOURNAL_FILE,
    KITCHEN_DIR_ENV,
    DocumentKitchenStore,
    FileKitchenStore,
    KitchenStore,
    VersionConflict,
    kitchen_dir,
)
from kitchen.kitchen_fakes import MONDAY, InMemoryKitchenStore

AT = datetime(2026, 12, 8, 18, 0, 0, tzinfo=UTC)
HOUSEHOLD = Household(
    name="The Lindqvist house",
    timezone="America/Chicago",
    week_start="mon",
    produce_source="",
    owner="Marta",
)
MARTA = Person(display_name="Marta", restrictions=("reflux",))
TOBIAS = Person(display_name="Tobias")
RICE = Ingredient(canonical_name="rice", category="pantry")
TOAST = Recipe(name="Toast", effort="quick", servings_base=2)


def journal_line(name: str, version: int = 1) -> JournalLine:
    return JournalLine(
        at=AT,
        source="voice",
        person="Marta",
        device="room",
        operation={"name": name, "args": {}},
        collection={"file": "people.json", "version": version, "key": "Marta"},
    )


@pytest.fixture(params=["file", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> DocumentKitchenStore:
    if request.param == "file":
        return FileKitchenStore(tmp_path / "kitchen")
    return InMemoryKitchenStore()


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "kitchen"


@pytest.fixture
def files(directory: Path) -> FileKitchenStore:
    return FileKitchenStore(directory)


# --- both implementations -----------------------------------------------------


def test_both_implementations_are_kitchen_stores(store: DocumentKitchenStore) -> None:
    seam: KitchenStore = store
    assert seam.read_people() == (0, ())


def test_a_missing_file_reads_as_version_zero_and_empty(
    store: DocumentKitchenStore,
) -> None:
    assert store.read_household() == (0, None)
    assert store.read_people() == (0, ())
    assert store.read_ingredients() == (0, ())
    assert store.read_recipes() == (0, ())
    assert store.read_pantry() == (0, ())
    assert store.read_week(MONDAY) == (0, None)
    assert store.list_weeks() == ()
    assert store.read_journal() == ()


def test_each_write_raises_the_version_by_one(store: DocumentKitchenStore) -> None:
    assert store.write_people([MARTA], 0) == 1
    assert store.read_people() == (1, (MARTA,))
    assert store.write_people([MARTA, TOBIAS], 1) == 2
    assert store.write_people([TOBIAS], 2) == 3
    assert store.read_people() == (3, (TOBIAS,))


def test_every_collection_keeps_its_own_version(store: DocumentKitchenStore) -> None:
    pantry = PantryItem(ingredient="rice")
    assert store.write_household(HOUSEHOLD, 0) == 1
    assert store.write_ingredients([RICE], 0) == 1
    assert store.write_ingredients([RICE], 1) == 2
    assert store.write_recipes([TOAST], 0) == 1
    assert store.write_pantry([pantry], 0) == 1
    assert store.read_household() == (1, HOUSEHOLD)
    assert store.read_ingredients() == (2, (RICE,))
    assert store.read_recipes() == (1, (TOAST,))
    assert store.read_pantry() == (1, (pantry,))
    assert store.read_people() == (0, ())


def test_a_stale_write_refuses_and_changes_nothing(store: DocumentKitchenStore) -> None:
    store.write_people([MARTA], 0)
    store.write_people([MARTA, TOBIAS], 1)
    with pytest.raises(VersionConflict) as error:
        store.write_people([TOBIAS], 1)
    message = str(error.value)
    assert "\n" not in message
    assert "people.json" in message
    assert "version 2" in message
    assert "version 1" in message
    assert store.read_people() == (2, (MARTA, TOBIAS))


def test_a_first_write_built_from_a_later_version_refuses(
    store: DocumentKitchenStore,
) -> None:
    with pytest.raises(VersionConflict, match="household.json is at version 0"):
        store.write_household(HOUSEHOLD, 3)
    assert store.read_household() == (0, None)


def test_weeks_are_read_and_written_by_start_date(store: DocumentKitchenStore) -> None:
    later = MONDAY + timedelta(days=7)
    assert store.write_week(later, Week.new(later), 0) == 1
    assert store.write_week(MONDAY, Week.new(MONDAY), 0) == 1
    assert store.write_week(MONDAY, Week.new(MONDAY), 1) == 2
    assert store.read_week(MONDAY) == (2, Week.new(MONDAY))
    assert store.read_week(later) == (1, Week.new(later))
    assert store.list_weeks() == (MONDAY, later)
    with pytest.raises(VersionConflict, match="weeks/2026-12-07.json"):
        store.write_week(MONDAY, Week.new(MONDAY), 1)


def test_a_week_is_written_under_its_own_start_date(
    store: DocumentKitchenStore,
) -> None:
    later = MONDAY + timedelta(days=7)
    with pytest.raises(Exception, match="cannot be written as weeks/2026-12-14.json"):
        store.write_week(later, Week.new(MONDAY), 0)
    assert store.list_weeks() == ()


def test_list_weeks_skips_a_null_week(store: DocumentKitchenStore) -> None:
    later = MONDAY + timedelta(days=7)
    store.write_week(MONDAY, Week.new(MONDAY), 0)
    store.write_week(later, Week.new(later), 0)
    assert store.write_week(MONDAY, None, 1) == 2
    assert store.read_week(MONDAY) == (2, None)
    assert store.list_weeks() == (later,)
    assert store.write_week(MONDAY, Week.new(MONDAY), 2) == 3
    assert store.list_weeks() == (MONDAY, later)


def test_the_journal_only_grows_and_reads_newest_last(
    store: DocumentKitchenStore,
) -> None:
    store.append_journal(journal_line("first"))
    assert [line.name for line in store.read_journal()] == ["first"]
    store.append_journal(journal_line("second", 2))
    store.write_people([MARTA], 0)
    store.append_journal(journal_line("third", 3))
    lines = store.read_journal()
    assert [line.name for line in lines] == ["first", "second", "third"]
    assert lines[0] == journal_line("first")


def test_a_write_adds_no_journal_line_of_its_own(store: DocumentKitchenStore) -> None:
    store.write_people([MARTA], 0)
    store.write_week(MONDAY, Week.new(MONDAY), 0)
    assert store.read_journal() == ()


# --- the file store -----------------------------------------------------------


def test_a_collection_file_is_version_and_items(
    files: FileKitchenStore, directory: Path
) -> None:
    files.write_people([MARTA], 0)
    files.write_people([MARTA, TOBIAS], 1)
    body = json.loads((directory / "people.json").read_text(encoding="utf-8"))
    assert body == {"version": 2, "items": [MARTA.to_json(), TOBIAS.to_json()]}


def test_the_household_file_is_version_and_item(
    files: FileKitchenStore, directory: Path
) -> None:
    files.write_household(HOUSEHOLD, 0)
    body = json.loads((directory / "household.json").read_text(encoding="utf-8"))
    assert body == {"version": 1, "item": HOUSEHOLD.to_json()}


def test_week_files_go_under_weeks(files: FileKitchenStore, directory: Path) -> None:
    files.write_week(MONDAY, Week.new(MONDAY), 0)
    path = directory / "weeks" / "2026-12-07.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body == {"version": 1, "item": Week.new(MONDAY).to_json()}
    assert not (directory / "2026-12-07.json").exists()


def test_no_temporary_file_is_left_after_a_write(
    files: FileKitchenStore, directory: Path
) -> None:
    files.write_household(HOUSEHOLD, 0)
    files.write_people([MARTA], 0)
    files.write_people([MARTA, TOBIAS], 1)
    files.write_week(MONDAY, Week.new(MONDAY), 0)
    files.append_journal(journal_line("first"))
    assert sorted(path.name for path in directory.iterdir()) == [
        "household.json",
        "journal.jsonl",
        "people.json",
        "weeks",
    ]
    assert [path.name for path in (directory / "weeks").iterdir()] == [
        "2026-12-07.json"
    ]


def test_a_failed_rename_leaves_the_old_file_and_no_journal_line(
    files: FileKitchenStore, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files.write_people([MARTA], 0)
    files.append_journal(journal_line("first"))
    before = (directory / "people.json").read_bytes()
    journal_before = (directory / JOURNAL_FILE).read_bytes()

    def fail(source: object, target: object) -> None:
        raise OSError("the disk said no")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="the disk said no"):
        files.write_people([MARTA, TOBIAS], 1)
    monkeypatch.undo()

    assert (directory / "people.json").read_bytes() == before
    assert (directory / JOURNAL_FILE).read_bytes() == journal_before
    assert sorted(path.name for path in directory.iterdir()) == [
        "journal.jsonl",
        "people.json",
    ]
    assert files.read_people() == (1, (MARTA,))
    assert [line.name for line in files.read_journal()] == ["first"]
    assert files.write_people([MARTA, TOBIAS], 1) == 2


def test_a_failed_first_write_leaves_no_file_at_all(
    files: FileKitchenStore, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(source: object, target: object) -> None:
        raise OSError("the disk said no")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        files.write_week(MONDAY, Week.new(MONDAY), 0)
    monkeypatch.undo()

    assert list((directory / "weeks").iterdir()) == []
    assert files.read_week(MONDAY) == (0, None)
    assert files.list_weeks() == ()


def test_the_journal_is_utf8_lines_each_ending_in_a_newline(
    files: FileKitchenStore, directory: Path
) -> None:
    first = journal_line("first")
    second = JournalLine(
        at=AT,
        source="web",
        person="Zoë",
        device="aa:bb:cc:dd:ee:01",
        operation={"name": "add_extra_item", "args": {"text": "crème fraîche"}},
        collection={"file": "weeks/2026-12-07.json", "version": 2, "key": "2026-12-07"},
    )
    files.append_journal(first)
    after_one = (directory / JOURNAL_FILE).read_bytes()
    files.append_journal(second)
    raw = (directory / JOURNAL_FILE).read_bytes()
    assert raw.startswith(after_one)
    assert raw.endswith(b"\n")
    lines = raw.decode("utf-8").split("\n")
    assert lines[-1] == ""
    assert len(lines) == 3
    assert json.loads(lines[0]) == first.to_json()
    assert json.loads(lines[1]) == second.to_json()
    assert "crème fraîche".encode() in raw
    assert files.read_journal() == (first, second)


def test_reading_does_not_create_the_directory(
    files: FileKitchenStore, directory: Path
) -> None:
    files.read_household()
    files.read_people()
    files.read_week(MONDAY)
    files.list_weeks()
    files.read_journal()
    assert not directory.exists()


def test_a_second_store_on_the_directory_sees_the_first_ones_writes(
    files: FileKitchenStore, directory: Path
) -> None:
    files.write_people([MARTA], 0)
    other = FileKitchenStore(directory)
    assert other.read_people() == (1, (MARTA,))
    other.write_people([MARTA, TOBIAS], 1)
    with pytest.raises(VersionConflict):
        files.write_people([TOBIAS], 1)


# --- where the store is -------------------------------------------------------


def test_kitchen_dir_takes_the_override_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KITCHEN_DIR_ENV, str(tmp_path / "from-environment"))
    assert kitchen_dir(tmp_path / "override") == tmp_path / "override"
    assert kitchen_dir(str(tmp_path / "override")) == tmp_path / "override"


def test_kitchen_dir_takes_the_environment_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KITCHEN_DIR_ENV, str(tmp_path / "from-environment"))
    assert kitchen_dir() == tmp_path / "from-environment"
    assert kitchen_dir(None) == tmp_path / "from-environment"


def test_kitchen_dir_falls_back_to_data_kitchen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(KITCHEN_DIR_ENV, raising=False)
    assert kitchen_dir() == repo_root() / "data" / "kitchen"
