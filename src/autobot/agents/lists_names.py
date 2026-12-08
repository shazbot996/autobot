"""How list and item names are compared: as they are spoken (TK-8). No drawing.

Names arrive through speech-to-text, which drops and changes capitals and
articles, and the owner says "the shopping list" as often as "shopping". Two
names are one list when their `list_key` is the same; two items are one item
when their `item_key` is.
"""

from __future__ import annotations

import re

# The kitchen compares the shopping list's items the same way, and may not
# import the agents (KS-27): the item's key lives there.
from autobot.kitchen.models import item_key

__all__ = ["SHOPPING", "display_name", "item_key", "item_text", "list_key", "list_slug"]

# The kitchen store's one shopping list (TK-7, KS-14).
SHOPPING = "shopping"

_NOT_A_WORD = re.compile(r"[^\w]+")


def list_key(name: str) -> str:
    """The key a list is known by: `item_key`, with a trailing `list` dropped.

    So "the Shopping List" and "shopping" are one list.
    """
    words = item_key(name).split()
    if words and words[-1] in ("list", "lists"):
        words = words[:-1]
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def item_text(text: str) -> str:
    """An item as it is kept: its words as they were said, less the punctuation around them."""
    return " ".join(text.split()).strip(" .,;:!?\"'")


def display_name(name: str) -> str:
    """The name a list is created with: as it was said, less "the" and "list"."""
    words = item_text(name).split()
    said_list = bool(words) and words[-1].lower() in ("list", "lists")
    if said_list:
        words = words[:-1]
    # "the list" names nothing; a list called "The" keeps its name.
    if words and words[0].lower() == "the" and (said_list or len(words) > 1):
        words = words[1:]
    return " ".join(words)


def list_slug(name: str) -> str:
    """The key as an object's name is spelled: its words joined by hyphens."""
    return _NOT_A_WORD.sub("-", list_key(name)).strip("-")
