"""An agent's answer in two parts: a spoken summary and a detail visual (AG-4). No drawing.

The summary is what the summary panel shows and autobot reads aloud. The
detail is the companion the agent puts in the detail panel, laid out to fit
the panel as it is, not scrolled into: `layout` folds each line to the
panel's width and keeps the first lines that fit its height.

An agent that calls a language model asks it, in its prompt, for one JSON
object, `{"summary": "...", "detail": ["...", "..."]}`, and
`parse_model_response` takes that apart. It is lenient: a fenced block is
unwrapped, and any text that is not that shape still becomes two parts, its
first sentence as the summary and the whole text as the detail.

**Content.** Beside the detail, an answer may carry `content`: what the
deck's projection shows (DK-30). An item is one of four kinds: `text`
(lines), `table` (columns, rows, a caption), `image` (a file's name in the
session's scratch directory, and its alt text) and `page` (a URL and a
title). An answer with no content projects as one `text` item of its
detail, so every agent has a projection. A model may send `text` and
`table` items in a `"content"` list; an item of another kind is dropped,
and a `page` from a model always is: the pages an agent may show come from
its definition, never from a model (DK-32).
"""

from __future__ import annotations

import json
import re
import textwrap
from dataclasses import dataclass
from typing import Any

# A fenced block, as a model writes one: ```json ... ```.
_FENCE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\n?(.*?)```", re.DOTALL)
# The first sentence of a text: up to the first stop followed by a space.
_SENTENCE = re.compile(r"(.+?[.!?])(?=\s|$)")


KIND_TEXT = "text"
KIND_TABLE = "table"
KIND_IMAGE = "image"
KIND_PAGE = "page"
# The kinds of content a projection shows (DK-30).
KINDS = (KIND_TEXT, KIND_TABLE, KIND_IMAGE, KIND_PAGE)
# The kinds a model's answer may carry: the others come from an agent's code.
MODEL_KINDS = (KIND_TEXT, KIND_TABLE)


@dataclass(frozen=True)
class Content:
    """One item of an answer's content, of one of `KINDS` (DK-30)."""

    kind: str
    # `text`: its lines.
    lines: tuple[str, ...] = ()
    # `table`: its column headings and its rows, a cell to a column.
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    caption: str = ""
    # `image`: the file's name in the session's scratch directory, and its alt text.
    name: str = ""
    alt: str = ""
    # `page`: its address and its title.
    url: str = ""
    title: str = ""

    def to_json(self) -> dict[str, Any]:
        """The item as the `projection` event carries it: its kind's fields only."""
        if self.kind == KIND_TEXT:
            return {"kind": self.kind, "lines": list(self.lines)}
        if self.kind == KIND_TABLE:
            return {
                "kind": self.kind,
                "columns": list(self.columns),
                "rows": [list(row) for row in self.rows],
                "caption": self.caption,
            }
        if self.kind == KIND_IMAGE:
            return {"kind": self.kind, "name": self.name, "alt": self.alt}
        return {"kind": self.kind, "url": self.url, "title": self.title}

    def line(self) -> str:
        """The item as one line, for a screen that draws text only (DK-30)."""
        if self.kind == KIND_TABLE:
            return f"[table: {self.caption or ', '.join(self.columns)}]"
        if self.kind == KIND_IMAGE:
            return f"[image: {self.alt or self.name}]"
        if self.kind == KIND_PAGE:
            return f"[page: {self.title or self.url}]"
        return " ".join(self.lines)


@dataclass(frozen=True)
class Response:
    """What an agent answers: the spoken summary and the detail visual's lines."""

    summary: str
    detail: tuple[str, ...] = ()
    # What the deck's projection shows; empty for the detail as text (DK-30).
    content: tuple[Content, ...] = ()

    def projection(self) -> tuple[Content, ...]:
        """The content, or one `text` item of the detail when there is none."""
        if self.content:
            return self.content
        return (Content(KIND_TEXT, lines=self.detail),)


def other_kinds(response: Response) -> list[str]:
    """One line for each item of the content that is not text: what a text screen shows (DK-30).

    None when the response has a detail: the detail is then the content's
    own text, as a forecast's lines are its table's, and is not said twice.
    """
    if response.detail:
        return []
    return [item.line() for item in response.content if item.kind != KIND_TEXT]


def layout(response: Response, rows: int, cols: int) -> list[str]:
    """The detail fitted to a panel `rows` high and `cols` wide.

    Each line is folded at word breaks to `cols`, a word longer than that is
    cut, and the first `rows` lines are kept.
    """
    if rows <= 0 or cols <= 0:
        return []
    lines: list[str] = []
    for line in response.detail:
        folded = textwrap.wrap(
            line, cols, break_long_words=True, break_on_hyphens=False
        )
        lines.extend(folded or [""])
        if len(lines) >= rows:
            break
    return lines[:rows]


def parse_model_response(text: str) -> Response:
    """The two parts of a model's answer, from the shape the prompt asks for or any text."""
    parsed = _from_json(text)
    if parsed is not None:
        return parsed
    plain = text.strip()
    fenced = _FENCE.search(plain)
    if fenced:
        plain = fenced.group(1).strip()
    return Response(_first_sentence(plain), _lines(plain))


def _from_json(text: str) -> Response | None:
    """The answer as `{"summary": ..., "detail": [...]}`; None when it is not that."""
    candidates = [match.group(1) for match in _FENCE.finditer(text)]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        summary = data.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            continue
        detail = data.get("detail", [])
        if isinstance(detail, str):
            lines = _lines(detail)
        elif isinstance(detail, list):
            lines = tuple(str(line).strip() for line in detail)
        else:
            lines = ()
        return Response(" ".join(summary.split()), lines, _content(data.get("content")))
    return None


def _texts(value: object) -> tuple[str, ...]:
    return tuple(str(item).strip() for item in value) if isinstance(value, list) else ()


def _content(items: object) -> tuple[Content, ...]:
    """A model's `content` list: its `text` and `table` items, the rest dropped."""
    if not isinstance(items, list):
        return ()
    kept: list[Content] = []
    for item in items:
        if not isinstance(item, dict) or item.get("kind") not in MODEL_KINDS:
            # An unknown kind, an image or a page: never from a model (DK-32).
            continue
        if item["kind"] == KIND_TEXT:
            lines = _texts(item.get("lines"))
            if lines:
                kept.append(Content(KIND_TEXT, lines=lines))
            continue
        columns = _texts(item.get("columns"))
        rows = item.get("rows")
        if not columns or not isinstance(rows, list):
            continue
        kept.append(
            Content(
                KIND_TABLE,
                columns=columns,
                rows=tuple(_texts(row) for row in rows if isinstance(row, list)),
                caption=str(item.get("caption", "")).strip(),
            )
        )
    return tuple(kept)


def _first_sentence(text: str) -> str:
    flat = " ".join(text.split())
    match = _SENTENCE.match(flat)
    return match.group(1) if match else flat


def _lines(text: str) -> tuple[str, ...]:
    """The text's lines, trimmed, without the blank ones at its ends."""
    return tuple(line.strip() for line in text.strip().splitlines())
