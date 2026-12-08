"""`undo`: one step back per session, from the journal alone (KS-23)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from autobot.kitchen import operations as ops
from autobot.kitchen.models import Ingredient, Person
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.views import load_kitchen
from kitchen.kitchen_fakes import (
    IMPORT,
    MONDAY,
    PHONE,
    ROOM,
    TABLET,
    FakeClock,
    InMemoryKitchenStore,
    seeded,
)

TUESDAY = MONDAY + timedelta(days=1)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(clock: FakeClock) -> InMemoryKitchenStore:
    """The seeded store with a draft week that the tablet's session made."""
    store = seeded(clock)
    ops.get_or_create_week(store, TABLET, clock, MONDAY)
    return store


def test_undo_restores_what_the_newest_line_of_the_session_replaced(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    before = store.read_week(MONDAY)[1]
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "cook", "Lemon salmon with rice")
    version = store.read_week(MONDAY)[0]
    lines = len(store.journal)

    reverted = ops.undo(store, ROOM, clock)

    assert reverted.name == "set_slot"
    assert store.read_week(MONDAY) == (version + 1, before)
    journal = store.read_journal()
    assert len(journal) == lines + 1
    line = journal[-1]
    assert line.operation == {"name": "undo", "args": {"line": lines}}
    assert line.collection == {
        "file": "weeks/2026-12-07.json",
        "version": version + 1,
        "key": "2026-12-07",
    }
    assert line.device == "room"
    assert line.replaced["slots"][0]["recipe"] == "Lemon salmon with rice"


def test_undo_reverts_only_the_asking_session(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "cook", "Lemon salmon with rice")
    ops.observe_pantry(store, PHONE, clock, "cumin", "out")

    assert ops.undo(store, ROOM, clock).name == "set_slot"

    week = store.read_week(MONDAY)[1]
    assert week is not None and week.slots[0].recipe is None
    cumin = load_kitchen(store).pantry_item("cumin")
    assert cumin is not None and cumin.observations[-1].level == "out"


def test_undo_removes_the_document_a_line_made(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.upsert_ingredient(store, PHONE, clock, Ingredient("leeks", (), "produce", True))
    ops.observe_pantry(store, PHONE, clock, "leeks", "low")
    assert load_kitchen(store).pantry_item("leeks") is not None

    ops.undo(store, PHONE, clock)
    assert load_kitchen(store).pantry_item("leeks") is None
    ops.undo(store, PHONE, clock)
    assert load_kitchen(store).ingredient("leeks") is None


def test_undo_puts_back_a_replaced_document_of_a_list(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    marta = store.read_people()[1][0]
    ops.upsert_person(store, PHONE, clock, Person("Marta"))
    ops.undo(store, PHONE, clock)
    assert store.read_people()[1][0] == marta
    assert len(store.read_people()[1]) == 3


def test_undoing_the_making_of_a_week_leaves_a_null_week_at_the_next_version(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    assert ops.undo(store, TABLET, clock).name == "get_or_create_week"
    assert store.read_week(MONDAY) == (2, None)
    assert store.list_weeks() == ()

    week = ops.get_or_create_week(store, TABLET, clock, MONDAY)
    assert store.read_week(MONDAY) == (3, week)


def test_undoing_the_acceptance_brings_the_week_back_to_draft(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.accept_week(store, ROOM, clock, MONDAY)
    with pytest.raises(KitchenRefused, match="is accepted"):
        ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "eat_out")

    assert ops.undo(store, ROOM, clock).name == "accept_week"

    week = store.read_week(MONDAY)[1]
    assert week is not None and week.status == "draft"
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "eat_out")


def test_an_undo_is_never_undone_and_each_step_goes_one_line_further_back(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "eat_out")
    ops.set_slot(store, ROOM, clock, MONDAY, TUESDAY, "eat_out")

    assert ops.undo(store, ROOM, clock).operation["args"]["date"] == "2026-12-08"
    assert ops.undo(store, ROOM, clock).operation["args"]["date"] == "2026-12-07"
    week = store.read_week(MONDAY)[1]
    assert week is not None
    assert [slot.kind for slot in week.slots[:2]] == ["cook", "cook"]

    writes, lines = store.writes, len(store.journal)
    with pytest.raises(KitchenRefused) as caught:
        ops.undo(store, ROOM, clock)
    assert str(caught.value) == "there is nothing to undo"
    assert (store.writes, len(store.journal)) == (writes, lines)
    assert [line.name for line in store.read_journal()[-2:]] == ["undo", "undo"]


def test_a_session_that_wrote_nothing_and_an_import_have_nothing_to_undo(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    for asker in (PHONE, IMPORT):
        with pytest.raises(KitchenRefused, match="there is nothing to undo"):
            ops.undo(store, asker, clock)
    assert store.read_people()[0] == 1


def test_undo_makes_one_write_and_one_line(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.add_rating(store, ROOM, clock, "Chicken tacos", MONDAY, "down", "Marta")
    writes, lines = store.writes, len(store.journal)
    ops.undo(store, ROOM, clock)
    assert (store.writes, len(store.journal)) == (writes + 1, lines + 1)
    tacos = load_kitchen(store).recipe("Chicken tacos")
    assert tacos is not None and tacos.ratings == ()
