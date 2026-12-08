"""`autobot.agents.lists_names`: list and item names compared as they are spoken (TK-8)."""

from __future__ import annotations

import pytest

from autobot.agents.lists_names import (
    SHOPPING,
    display_name,
    item_key,
    item_text,
    list_key,
    list_slug,
)
from autobot.kitchen import models as kitchen_models


@pytest.mark.parametrize(
    "name",
    [
        "shopping",
        "Shopping",
        "the Shopping List",
        "the shopping list",
        "shopping list",
        "Shopping list.",
        "  The   SHOPPING   list  ",
        "shopping lists",
        '"Shopping"',
        "shopping!",
    ],
)
def test_every_way_of_saying_the_shopping_list_is_one_key(name: str) -> None:
    assert list_key(name) == SHOPPING == "shopping"


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Camping", "camping"),
        ("the camping list", "camping"),
        ("Camping Trip", "camping trip"),
        ("  camping \t trip  ", "camping trip"),
        ("The Camping Trip List.", "camping trip"),
        ("to do", "to do"),
        ("To-Do", "to-do"),
        # A `the` or a `list` inside the name is part of it.
        ("over the hill", "over the hill"),
        ("list of gifts", "list of gifts"),
    ],
)
def test_a_list_key_folds_case_spaces_and_the_words_around_the_name(
    name: str, key: str
) -> None:
    assert list_key(name) == key


@pytest.mark.parametrize("name", ["the list", "The List.", "list", "lists", "", "  ."])
def test_the_list_alone_names_no_list(name: str) -> None:
    assert list_key(name) == ""
    assert list_slug(name) == ""


@pytest.mark.parametrize(
    "item",
    ["milk", "Milk", "MILK", "the milk", "The Milk", "Milk.", " milk, ", "milk!"],
)
def test_every_way_of_saying_an_item_is_one_key(item: str) -> None:
    assert item_key(item) == "milk"


@pytest.mark.parametrize(
    ("item", "key"),
    [
        ("Parchment  Paper.", "parchment paper"),
        ("the oat milk", "oat milk"),
        # Only a leading `the` goes, and only when words follow it.
        ("salt and the pepper", "salt and the pepper"),
        ("the", "the"),
        ("", ""),
        ("?!", ""),
    ],
)
def test_an_item_key_folds_case_spaces_and_the_punctuation_around_it(
    item: str, key: str
) -> None:
    assert item_key(item) == key


@pytest.mark.parametrize(
    "item", ["a guest list", "the guest list", "price lists", "list"]
)
def test_a_trailing_list_is_not_dropped_from_an_item(item: str) -> None:
    assert item_key(item).split()[-1] in ("list", "lists")
    assert item_key("a guest list") == "a guest list"
    assert item_key("the guest list") == "guest list"
    # The same words name a list without it.
    assert list_key("the guest list") == "guest"


def test_the_item_key_is_the_kitchens() -> None:
    # The kitchen compares the shopping list's items the same way (KS-27).
    assert item_key is kitchen_models.item_key


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("Milk.", "Milk"),
        ("  two   Rolls of baking paper, ", "two Rolls of baking paper"),
        ("the oat milk", "the oat milk"),
        ('"crème fraîche"', "crème fraîche"),
        ("a guest list", "a guest list"),
        ("...", ""),
    ],
)
def test_an_item_is_kept_as_it_was_said_less_the_punctuation_around_it(
    said: str, kept: str
) -> None:
    assert item_text(said) == kept


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("Camping", "Camping"),
        ("the Camping list", "Camping"),
        ("The Camping Trip List.", "Camping Trip"),
        ("camping  trip lists", "camping trip"),
        ("To Do", "To Do"),
        ("Over the Hill", "Over the Hill"),
        ("the list", ""),
        ("The", "The"),
    ],
)
def test_a_display_name_keeps_the_case_and_drops_the_and_list(
    said: str, shown: str
) -> None:
    assert display_name(said) == shown


def test_a_display_name_has_the_key_of_the_name_it_was_made_from() -> None:
    for said in ("the Camping Trip List.", "To Do", "Shopping list", "Over the Hill"):
        assert list_key(display_name(said)) == list_key(said), said


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Camping", "camping"),
        ("the Camping Trip list", "camping-trip"),
        ("To Do", "to-do"),
        ("to-do", "to-do"),
        ("Mum's birthday", "mum-s-birthday"),
        ("gifts & cards", "gifts-cards"),
        ("the Shopping List", "shopping"),
    ],
)
def test_a_slug_joins_the_keys_words_with_hyphens(name: str, slug: str) -> None:
    assert list_slug(name) == slug
    assert " " not in list_slug(name)
    # A slug names its own list: what `GcsListStore.names` reads back.
    assert list_slug(list_slug(name)) == slug
