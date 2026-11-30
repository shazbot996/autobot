"""The profiles written back to `config/autobot.toml`, with its comments kept (IC-10).

`tomllib` reads TOML and cannot write it, and the configuration file carries
comments that must survive. So this module edits the file's text, as the
NUC's `autobot.tui.config_edit` does for the terminal user interface. It is
a port of that editor into the server package, because the console cannot
import `autobot` (IC-7). It makes two kinds of edit:

- `set_value` replaces, or adds, one `key = value` line of the `[server]`
  table: the three keys that name the installed, the previous and the
  candidate profile.
- `set_profile` replaces the `[[server.profiles]]` block whose `name` is the
  profile's, or adds one at the end of the file. A block is written a key to
  a line, with the two prompts as multi-line basic strings.

It writes nothing else: no `[[agents]]`, no `[[routes]]`, no key of the
NUC's (IC-20). A profile is never deleted here; the owner can take a block
out of the file by hand.

Editing text by hand is only safe when it is checked, so every edit is
verified before the file is replaced:

1. the new text is parsed with `tomllib`;
2. the result must equal the old parsed data with exactly the requested
   change applied, so that a comment, another key or another table cannot
   have been disturbed;
3. the result must pass `autobot_server.config.parse_settings`.

Only then is the file replaced, atomically: the text goes to a temporary
file in the same directory, which is renamed over the original.

`ProfileStore` is the file as the console sees it. It keeps nothing in
memory: every read reads the file, and every write re-reads it first. It
refuses to save a profile that `autobot_server.profiles.complaints` refuses
(IC-11, IC-26).
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from autobot_server.config import (
    PROFILE_NAMES,
    ServerConfigError,
    ServerSettings,
    parse_settings,
)
from autobot_server.profiles import (
    DEFAULT_CACHE_TYPE,
    Profile,
    complaints,
    find,
    to_table,
)

SERVER_TABLE = "server"
PROFILES_TABLE = "server.profiles"
# The keys of a profile's block written as multi-line strings.
MULTI_LINE_KEYS = ("route_prompt", "format_text")
# What a profile's name may be: it names a block, a report file and a mark.
PROFILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")

type Scalar = str | int | float | bool


class StoreError(Exception):
    """A change could not be written, or was refused. The message is one line."""


_HEADER = re.compile(r"^\s*(\[\[|\[)\s*([A-Za-z0-9_.-]+)\s*(\]\]|\])\s*(#.*)?$")
# A one-line scalar: a basic string, a literal string, or a bare token.
_VALUE = r"""(?:"(?:[^"\\]|\\.)*"|'[^']*'|[^\s#"'\[]+)"""
# Any `key =` at the start of a line, and what follows the `=`.
_ANY_KEY = re.compile(r"^\s*[A-Za-z0-9_-]+\s*=\s*")
# The delimiters of a multi-line string: basic, then literal.
_MULTI_LINE = ('"""', "'''")


def format_value(value: Scalar) -> str:
    """A Python value as a one-line TOML value."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise StoreError(f"cannot write the number {value}")
        return repr(value)
    # A JSON string is a valid TOML basic string.
    return json.dumps(value, ensure_ascii=False)


def multi_line(value: str) -> str:
    """`value` as a multi-line basic string: three quotes, its lines, three quotes.

    The newline after the opening delimiter is not part of the value. When
    the value does not end in a newline, its last line ends in a backslash,
    which joins it to the closing delimiter.
    """
    body: list[str] = []
    quotes = 0
    for char in value:
        quotes = quotes + 1 if char == '"' else 0
        if char == "\\":
            body.append("\\\\")
        elif char == '"' and quotes == 3:
            # Every third quote in a row is escaped, so none closes the string.
            body.append('\\"')
            quotes = 0
        elif char in "\n\t":
            body.append(char)
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            body.append(f"\\u{ord(char):04X}")
        else:
            body.append(char)
    end = "" if value.endswith("\n") else "\\\n"
    return f'"""\n{"".join(body)}{end}"""'


def _string_end(text: str, start: int, delimiter: str) -> int | None:
    """Where the multi-line string whose body begins at `start` ends.

    The index just past its closing delimiter, which takes up to two more
    quotes of the body before it; None when it is never closed.
    """
    index = start
    while index < len(text):
        if delimiter == '"""' and text[index] == "\\":
            index += 2
            continue
        if text.startswith(delimiter, index):
            end = index + 3
            for _ in range(2):
                if text.startswith(delimiter[0], end):
                    end += 1
            return end
        index += 1
    return None


def _block_end(
    lines: Sequence[str], number: int, start: int, delimiter: str
) -> int | None:
    """The line a multi-line string opened on line `number` closes on; None when never."""
    text = "".join(lines[number:])
    end = _string_end(text, start, delimiter)
    return None if end is None else number + text.count("\n", 0, end)


def _lines(text: str) -> list[str]:
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    return lines


def _opens_string(body: str) -> tuple[int, str] | None:
    """The column a multi-line string's body begins at on this line, and its delimiter."""
    assignment = _ANY_KEY.match(body)
    if assignment is None:
        return None
    opener = body[assignment.end() : assignment.end() + 3]
    return (assignment.end() + 3, opener) if opener in _MULTI_LINE else None


def _tables(lines: Sequence[str]) -> list[tuple[str, bool, int, int, int]]:
    """Every table of the file: name, whether `[[array]]`, header, end, last content.

    `end` is the line of the next header, or the number of lines; `last
    content` the last line of the table that is neither blank nor a
    comment, so that the comments above the next table stay with it. A line
    inside a multi-line string is never taken for a header.
    """
    found: list[list[Any]] = []
    number = 0
    while number < len(lines):
        body = lines[number].rstrip("\r\n")
        match = _HEADER.match(body)
        if match and len(match.group(1)) == len(match.group(3)):
            if found:
                found[-1][3] = number
            found.append(
                [match.group(2), match.group(1) == "[[", number, len(lines), number]
            )
            number += 1
            continue
        opened = _opens_string(body)
        if opened is not None:
            closing = _block_end(lines, number, *opened)
            if closing is None:
                raise StoreError("the config file has a string that is never closed")
            number = closing
        if (
            found
            and body.strip()
            and not body.lstrip().startswith("#")
            or found
            and opened is not None
        ):
            found[-1][4] = number
        number += 1
    return [
        (name, array, header, end, last) for name, array, header, end, last in found
    ]


def set_value(text: str, table: str, key: str, value: Scalar) -> str:
    """Return `text` with `key` of `[table]` set to `value`. Does not verify: see `apply`."""
    lines = _lines(text)
    new_line = f"{key} = {format_value(value)}\n"
    span = next(
        (entry for entry in _tables(lines) if entry[0] == table and not entry[1]), None
    )
    if span is None:
        gap = [] if not lines or not lines[-1].strip() else ["\n"]
        return "".join([*lines, *gap, f"[{table}]\n", new_line])
    _name, _array, header, end, last = span
    key_line = re.compile(rf"^(\s*{re.escape(key)}\s*=\s*)")
    one_line = re.compile(rf"({_VALUE})(\s*(?:#.*)?)$")
    number = header + 1
    while number < end:
        body = lines[number].rstrip("\r\n")
        ending = lines[number][len(body) :]
        found = key_line.match(body)
        if found:
            rest = one_line.match(body[found.end() :])
            if rest is None:
                raise StoreError(
                    f"[{table}] {key} is not a value the console can rewrite; "
                    "edit the config file by hand"
                )
            lines[number] = (
                found.group(1) + format_value(value) + rest.group(2) + ending
            )
            return "".join(lines)
        opened = _opens_string(body)
        if opened is not None:
            # Skip another key's multi-line string whole.
            number = _block_end(lines, number, *opened) or number
        number += 1
    lines.insert(last + 1, new_line)
    return "".join(lines)


def profile_block(profile: Profile) -> str:
    """A profile as its `[[server.profiles]]` block, a key to a line."""
    out = [f"[[{PROFILES_TABLE}]]\n"]
    for key, value in to_table(profile).items():
        assert isinstance(value, str | int | float | bool)
        if key in MULTI_LINE_KEYS:
            assert isinstance(value, str)
            out.append(f"{key} = {multi_line(value)}\n")
        else:
            out.append(f"{key} = {format_value(value)}\n")
    return "".join(out)


def set_profile(text: str, profile: Profile) -> str:
    """Return `text` with the profile's block replaced, or added at the end.

    The block replaced is the one whose `name` is the profile's. Does not
    verify: see `apply`.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise StoreError(f"the config file is not valid TOML: {error}") from None
    server = data.get(SERVER_TABLE)
    existing = server.get("profiles") if isinstance(server, dict) else None
    names = [
        entry.get("name") if isinstance(entry, dict) else None
        for entry in (existing if isinstance(existing, list) else [])
    ]
    lines = _lines(text)
    block = profile_block(profile)
    blocks = [
        entry for entry in _tables(lines) if entry[0] == PROFILES_TABLE and entry[1]
    ]
    if profile.name in names:
        index = names.index(profile.name)
        if index >= len(blocks):
            raise StoreError(
                "the profiles of the config file are not written as "
                f"[[{PROFILES_TABLE}]] blocks; edit the file by hand"
            )
        _name, _array, header, _end, last = blocks[index]
        lines[header : last + 1] = [block]
        return "".join(lines)
    while lines and not lines[-1].strip():
        lines.pop()
    gap = ["\n"] if lines else []
    return "".join([*lines, *gap, block])


def _verified(
    before: dict[str, Any], new_text: str, expected: dict[str, Any], what: str
) -> None:
    try:
        after = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as error:
        raise StoreError(
            f"refusing to write: the edit would break the config file ({error})"
        ) from None
    if after != expected:
        raise StoreError(f"refusing to write: the edit would change more than {what}")
    parse_settings(after)


def _parsed(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise StoreError(f"the config file is not valid TOML: {error}") from None


def apply_values(text: str, values: dict[str, Scalar]) -> str:
    """`text` with the `[server]` keys of `values` set, verified.

    `StoreError` when the edit cannot be made safely, `ServerConfigError`
    when the result is not a configuration the server reads.
    """
    before = _parsed(text)
    expected = copy.deepcopy(before)
    table = expected.setdefault(SERVER_TABLE, {})
    if not isinstance(table, dict):
        raise StoreError("[server] is not a table")
    new_text = text
    for key, value in values.items():
        new_text = set_value(new_text, SERVER_TABLE, key, value)
        table[key] = value
    what = ", ".join(f"[server] {key}" for key in values)
    _verified(before, new_text, expected, what)
    return new_text


def apply_profile(text: str, profile: Profile) -> str:
    """`text` with the profile's block replaced or added, verified."""
    before = _parsed(text)
    expected = copy.deepcopy(before)
    table = expected.setdefault(SERVER_TABLE, {})
    if not isinstance(table, dict):
        raise StoreError("[server] is not a table")
    entries = table.setdefault("profiles", [])
    if not isinstance(entries, list):
        raise StoreError("[[server.profiles]] is not an array of tables")
    new = to_table(profile)
    for index, entry in enumerate(entries):
        if isinstance(entry, dict) and entry.get("name") == profile.name:
            entries[index] = new
            break
    else:
        entries.append(new)
    new_text = set_profile(text, profile)
    _verified(before, new_text, expected, f"the profile {profile.name}")
    return new_text


def write_atomic(path: Path, text: str) -> None:
    """Replace `path` with `text` through a temporary file and a rename."""
    target = path.resolve()
    handle, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as temp:
            temp.write(text)
            temp.flush()
            os.fsync(temp.fileno())
        try:
            os.chmod(temp_name, target.stat().st_mode & 0o777)
        except FileNotFoundError:
            pass
        os.replace(temp_name, target)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


class ProfileStore:
    """The profiles of the configuration file, as the console reads and writes them.

    `cache_type` gives Ollama's KV cache type now, and `models_root` the
    directory the speech models are looked for under; both are what the
    refusals are judged with.
    """

    def __init__(
        self,
        path: Path,
        *,
        cache_type: Callable[[], str] = lambda: DEFAULT_CACHE_TYPE,
        models_root: Path | None = None,
    ):
        self.path = path
        self._cache_type = cache_type
        self._models_root = models_root

    def load(self) -> ServerSettings:
        """The server's settings and profiles, as the file has them now."""
        return parse_settings(_parsed(self._read()))

    def complaints(
        self, profile: Profile, settings: ServerSettings | None = None
    ) -> list[str]:
        """Why `profile` cannot be saved or installed; empty when it can (IC-11, IC-26)."""
        return complaints(
            profile, settings or self.load(), self._cache_type(), self._models_root
        )

    def save(self, profile: Profile) -> ServerSettings:
        """Write the profile's block; `StoreError` naming why when it is refused."""
        if not PROFILE_NAME.fullmatch(profile.name):
            raise StoreError(
                f"a profile's name is letters, digits, dots, hyphens and underscores, "
                f"at most 40: {profile.name!r} is not"
            )
        text = self._read()
        refused = self.complaints(profile, parse_settings(_parsed(text)))
        if refused:
            raise StoreError(
                f"the profile {profile.name} is refused: " + "; ".join(refused)
            )
        self._write(text, apply_profile(text, profile))
        return self.load()

    def set_names(
        self, installed: str, previous: str, candidate: str
    ) -> ServerSettings:
        """Name the installed, the previous and the candidate profile; empty for none."""
        text = self._read()
        values: dict[str, Scalar] = dict(
            zip(PROFILE_NAMES, (installed, previous, candidate), strict=True)
        )
        try:
            new_text = apply_values(text, values)
        except ServerConfigError as error:
            raise StoreError(str(error)) from None
        self._write(text, new_text)
        return self.load()

    def copy(self, source: str, new_name: str) -> Profile:
        """A copy of the profile `source`, saved under `new_name`."""
        settings = self.load()
        original = find(settings, source)
        if original is None:
            raise StoreError(f"no profile named {source}")
        if find(settings, new_name) is not None:
            raise StoreError(f"a profile named {new_name} already exists")
        made = replace(original, name=new_name)
        self.save(made)
        return made

    def _read(self) -> str:
        try:
            with self.path.open(encoding="utf-8", newline="") as handle:
                return handle.read()
        except FileNotFoundError:
            raise StoreError(f"config file not found: {self.path}") from None
        except (OSError, UnicodeDecodeError) as error:
            raise StoreError(f"cannot read config file {self.path}: {error}") from None

    def _write(self, old: str, new: str) -> None:
        if new == old:
            return
        try:
            write_atomic(self.path, new)
        except OSError as error:
            raise StoreError(
                f"cannot write config file {self.path}: {error.strerror}"
            ) from None
