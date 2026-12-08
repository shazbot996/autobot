"""`remove_extra_item` and `item_key`: the shopping list's extra items, taken off as spoken (TK-7, TK-8).

The lists skill's "shopping" list is the current week's `extra_items`. An
item is added with `add_extra_item` and taken off with `remove_extra_item`,
which compares texts with `item_key`. The household is the committed
invented one, on the fake store.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from autobot.kitchen import operations as ops
from autobot.kitchen.models import Week, item_key
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.views import load_kitchen, shopping_list
from kitchen.kitchen_fakes import (
    MONDAY,
    PHONE,
    ROOM,
    FakeClock,
    InMemoryKitchenStore,
    seeded,
)

NEXT_MONDAY = MONDAY + timedelta(days=7)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(clock: FakeClock) -> InMemoryKitchenStore:
    """The seeded store with a draft week starting `MONDAY`."""
    store = seeded(clock)
    ops.get_or_create_week(store, ROOM, clock, MONDAY)
    return store


def refused(store: InMemoryKitchenStore, call: Callable[[], Any]) -> str:
    """Run a call that must refuse; its one line, once nothing was written."""
    writes, lines = store.writes, len(store.journal)
    with pytest.raises(KitchenRefused) as caught:
        call()
    assert store.writes == writes
    assert len(store.journal) == lines
    message = str(caught.value)
    assert message and "\n" not in message
    return message


def wrote_one(store: InMemoryKitchenStore, call: Callable[[], Any]) -> Any:
    """Run a call that must make exactly one write and one journal line."""
    writes, lines = store.writes, len(store.journal)
    result = call()
    assert store.writes == writes + 1
    assert len(store.journal) == lines + 1
    return result


def add(store: InMemoryKitchenStore, clock: FakeClock, *texts: str) -> None:
    for text in texts:
        ops.add_extra_item(store, ROOM, clock, MONDAY, text)


def extras(store: InMemoryKitchenStore) -> list[str]:
    week = store.read_week(MONDAY)[1]
    assert week is not None
    return [item.text for item in week.extra_items]


def listed(store: InMemoryKitchenStore) -> list[str]:
    """Every line of the week's shopping list, by name."""
    week = store.read_week(MONDAY)[1]
    assert week is not None
    lines = shopping_list(load_kitchen(store), week)
    return [line.name for line in (*lines.delivery, *lines.produce)]


# --- the key ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("milk", "milk"),
        ("Milk", "milk"),
        ("Milk.", "milk"),
        ("the milk", "milk"),
        ("  The   MILK!  ", "milk"),
        ("Parchment Paper.", "parchment paper"),
        ("a shopping list", "a shopping list"),
        ("salt and the pepper", "salt and the pepper"),
        ("the", "the"),
        ("", ""),
        (" . ", ""),
    ],
)
def test_item_key_folds_case_spaces_punctuation_and_a_leading_the(
    text: str, key: str
) -> None:
    assert item_key(text) == key


# --- the removal --------------------------------------------------------------


def test_remove_extra_item_takes_off_the_item_whose_key_matches(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins", "parchment paper", "foil")

    week = wrote_one(
        store,
        lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "Parchment Paper."),
    )

    assert isinstance(week, Week)
    assert [item.text for item in week.extra_items] == ["napkins", "foil"]
    assert store.read_week(MONDAY)[1] == week
    assert extras(store) == ["napkins", "foil"]


@pytest.mark.parametrize("said", ["milk", "Milk", "the milk", "Milk.", " MILK "])
def test_an_item_is_removed_however_it_is_said(
    store: InMemoryKitchenStore, clock: FakeClock, said: str
) -> None:
    add(store, clock, "The Milk", "eggs")
    ops.remove_extra_item(store, ROOM, clock, MONDAY, said)
    assert extras(store) == ["eggs"]


def test_of_two_equal_items_only_the_first_goes(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "Milk", "eggs", "the milk")

    wrote_one(store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "milk"))
    assert extras(store) == ["eggs", "the milk"]

    wrote_one(store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "milk"))
    assert extras(store) == ["eggs"]

    refused(store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "milk"))
    assert extras(store) == ["eggs"]


def test_the_removal_leaves_the_rest_of_the_week_as_it_was(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    ops.set_slot(store, ROOM, clock, MONDAY, MONDAY, "cook", "Lemon salmon with rice")
    before = store.read_week(MONDAY)[1]
    add(store, clock, "napkins")

    ops.remove_extra_item(store, ROOM, clock, MONDAY, "napkins")

    assert store.read_week(MONDAY)[1] == before


def test_the_removal_is_one_write_and_one_journal_line(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins", "parchment paper")
    version, before = store.read_week(MONDAY)
    assert before is not None

    wrote_one(
        store,
        lambda: ops.remove_extra_item(store, PHONE, clock, MONDAY, "Parchment Paper."),
    )

    assert store.read_week(MONDAY)[0] == version + 1
    line = store.read_journal()[-1]
    assert line.operation == {
        "name": "remove_extra_item",
        "args": {"week": "2026-12-07", "text": "Parchment Paper."},
    }
    assert line.collection == {
        "file": "weeks/2026-12-07.json",
        "version": version + 1,
        "key": "2026-12-07",
    }
    assert (line.source, line.person, line.device) == ("web", "Marta", PHONE.device)
    assert line.at == clock.now
    # The line holds the week as it was before, with the item still on it.
    assert line.replaced == before.to_json()
    assert [item["text"] for item in line.replaced["extra_items"]] == [
        "napkins",
        "parchment paper",
    ]


def test_an_item_that_is_not_there_is_refused_and_nothing_is_written(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    assert refused(
        store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "napkins")
    ) == ("'napkins' is not an extra item of the week starting 2026-12-07")

    add(store, clock, "parchment paper")

    def remove(text: str) -> Callable[[], Week]:
        return lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, text)

    for text in ("parchment", "paper", "parchment papers", "", " . ", "the"):
        message = refused(store, remove(text))
        assert message == (
            f"'{text}' is not an extra item of the week starting 2026-12-07"
        )
    assert extras(store) == ["parchment paper"]


def test_a_week_that_does_not_exist_is_refused_and_not_made(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins")

    assert refused(
        store,
        lambda: ops.remove_extra_item(store, ROOM, clock, NEXT_MONDAY, "napkins"),
    ) == ("there is no week starting 2026-12-14")
    assert store.read_week(NEXT_MONDAY)[1] is None
    assert extras(store) == ["napkins"]


def test_the_removal_applies_to_an_accepted_week(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins", "foil")
    ops.accept_week(store, ROOM, clock, MONDAY)

    week = wrote_one(
        store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "Napkins")
    )

    assert week.status == "accepted"
    assert [item.text for item in week.extra_items] == ["foil"]
    held = store.read_week(MONDAY)[1]
    assert held is not None and held.status == "accepted"
    # A removal that finds nothing is refused there as on a draft.
    assert "is not an extra item" in refused(
        store, lambda: ops.remove_extra_item(store, ROOM, clock, MONDAY, "napkins")
    )


def test_undo_in_the_same_session_puts_the_item_back(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins", "parchment paper", "foil")
    version, before = store.read_week(MONDAY)
    ops.remove_extra_item(store, ROOM, clock, MONDAY, "parchment paper")
    assert extras(store) == ["napkins", "foil"]

    reverted = wrote_one(store, lambda: ops.undo(store, ROOM, clock))

    assert reverted.name == "remove_extra_item"
    assert reverted.operation["args"] == {
        "week": "2026-12-07",
        "text": "parchment paper",
    }
    # The item is back where it stood, at the next version.
    assert store.read_week(MONDAY) == (version + 2, before)
    assert extras(store) == ["napkins", "parchment paper", "foil"]


def test_another_sessions_undo_does_not_bring_the_item_back(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    add(store, clock, "napkins")
    ops.remove_extra_item(store, ROOM, clock, MONDAY, "napkins")

    with pytest.raises(KitchenRefused):
        ops.undo(store, PHONE, clock)

    assert extras(store) == []


def test_an_item_added_then_removed_is_off_the_shopping_list(
    store: InMemoryKitchenStore, clock: FakeClock
) -> None:
    before = listed(store)
    assert "oat milk" not in before

    ops.add_extra_item(store, ROOM, clock, MONDAY, "oat milk")
    assert listed(store).count("oat milk") == 1

    ops.remove_extra_item(store, ROOM, clock, MONDAY, "The oat milk.")

    assert "oat milk" not in listed(store)
    # The rest of the list is what it was before the item came and went.
    assert listed(store) == before
    assert extras(store) == []
