"""The Tool editor's model: the catalogue, one tool's fields, and a try. No drawing.

The Tool editor (TK-14) is two screens over this module:

- the list shows the catalogue, the `[[tools]]` tables of
  `config/autobot.toml` and the defaults of the tools the file does not
  define (`lines`);
- the tool view shows one tool: what its code does (`about`, from the tool
  registry), then its `Field`s, built by `fields`. Its name, its parameters
  and its skill are shown and not edited, because the code reads them. Its
  description and its own settings are written to its `[[tools]]` table, and
  the settings its skill shares to that skill's `[[skills]]` table (TK-4).
  `carried_line` names the agents whose `tools` name it.

A field is written at once, by `save`. The file may define fewer tables than
there are tools and skills, so `save` finds the table by its `name` in the
file's text, and adds one that holds the name and the key when the file has
none. Either way the edit is verified and the configuration parsed again
before the file is replaced (`autobot.tui.config_edit`).

A try runs the tool as Mother's call would (TK-14): `typed_arguments` turns
what the owner typed into values of each parameter's type and checks them
against the catalogue entry, before anything runs; `run_tool` makes the
tool's runner with `build_tools` and calls it; `try_tool` does both and
answers a `Tried`, whose text is the result or the one line `error: <reason>`
(TK-6), never a traceback.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from autobot.agents.core import TOOL_FAILED
from autobot.agents.tools.registry import (
    TOOLS,
    ToolContext,
    ToolError,
    argument_complaint,
    build_tools,
    check_arguments,
)
from autobot.config import (
    SKILL_SETTINGS,
    TOOL_SETTINGS,
    Config,
    ParameterConfig,
    ToolEntry,
)
from autobot.tui.agent_edit import limit_complaint, parameters_text
from autobot.tui.config_edit import Change, ConfigStore, Scalar

TABLE_TOOLS = "tools"
TABLE_SKILLS = "skills"

# What Enter does on a field.
READ_ONLY = "read-only"
TEXT = "text"
TOGGLE = "toggle"

PARAMETERS_NOTE = "shown, not edited here: the tool's code reads them"
SKILL_NOTE = "the code behind the tool; its settings are shared by its tools"
NAME_NOTE = "the name the model calls the tool by: it is not edited here"
NO_ABOUT = "This tool has no code in the tool registry."
NO_AGENT = "no agent"
# What a typed argument of the type `boolean` may be.
_TRUE = ("true", "yes", "on")
_FALSE = ("false", "no", "off")

type Complaint = Callable[[str], str | None]


# --- the catalogue ----------------------------------------------------------------


def catalogue(config: Config) -> tuple[ToolEntry, ...]:
    """The tools of the catalogue, in its order: the file's, then the defaults."""
    return config.tools


def carriers(config: Config, name: str) -> tuple[str, ...]:
    """The agents whose `tools` name the tool `name`, in the agents' order."""
    return tuple(agent.name for agent in config.agents if name in agent.tools)


def carried_line(config: Config, name: str) -> str:
    """`carried by: mother`, or `carried by: no agent`."""
    return f"carried by: {', '.join(carriers(config, name)) or NO_AGENT}"


def about(name: str) -> str:
    """What the tool's code does and what it reaches, from the tool registry (TK-3)."""
    built = TOOLS.get(name)
    return built.about if built is not None else NO_ABOUT


@dataclass(frozen=True)
class Line:
    """One row of the list: a tool, its skill and the agents that carry it."""

    name: str
    skill: str
    carried: str
    description: str


def lines(config: Config) -> list[Line]:
    """The list's rows, one for each catalogue entry."""
    return [
        Line(
            entry.name,
            entry.skill or "(none)",
            carried_line(config, entry.name),
            entry.description,
        )
        for entry in catalogue(config)
    ]


# --- one tool's fields --------------------------------------------------------------


@dataclass(frozen=True)
class Field:
    """One row of the tool view: a part of the tool, and how it is changed."""

    label: str
    # One of READ_ONLY, TEXT, TOGGLE.
    kind: str
    value: str | int | float | bool = ""
    # The array of tables the field writes, `tools` or `skills`; empty when none.
    table: str = ""
    # The `name` of the table the field writes: the tool's, or its skill's.
    owner: str = ""
    # The key the field writes; empty when it writes none.
    key: str = ""
    # What is said beside a field that is not typed into here.
    note: str = ""
    # The one-line complaint for a typed value; None accepts every text.
    check: Complaint | None = None

    @property
    def editable(self) -> bool:
        """Whether the field writes a key of the configuration."""
        return self.kind in (TEXT, TOGGLE)

    @property
    def text(self) -> str:
        """The value as it stands in a text field."""
        if isinstance(self.value, bool):
            return "on" if self.value else "off"
        return str(self.value)

    @property
    def shown(self) -> str:
        """The value on one line, as the field's row shows it."""
        return self.text or "(not set)" if self.editable else self.text

    @property
    def where(self) -> str:
        """The table and the key the field writes, as the hint and the prompt name it."""
        return f"[[{self.table}]] {self.key}"

    @property
    def hint(self) -> str:
        """What Enter does on the field, in one line."""
        if self.kind == TEXT:
            return f"Enter changes {self.where} of {self.owner}, written at once"
        if self.kind == TOGGLE:
            turn = "off" if self.value else "on"
            return f"Enter turns {self.where} of {self.owner} {turn}, written at once"
        return self.note

    def complaint(self, text: str) -> str | None:
        """The one line that says why `text` is refused; None when it is accepted."""
        return self.check(text) if self.check else None

    def typed(self, text: str = "") -> Scalar:
        """The value the field writes: `text` as typed, or the toggle flipped.

        A whole number is written as one, and a line of text without the
        spaces around it.
        """
        if self.kind == TOGGLE:
            return not self.value
        if self.kind != TEXT:
            raise ValueError(f"{self.label} is not written to the config file")
        if isinstance(self.value, int):
            return int(text.strip())
        if isinstance(self.value, float):
            return float(text.strip())
        return text.strip()


def bucket_complaint(buckets: tuple[str, ...]) -> Complaint:
    """A skill's `bucket` is one of `[gcp] buckets`, or empty until it is set (TK-9)."""

    def complaint(text: str) -> str | None:
        typed = text.strip()
        if not typed or typed in buckets:
            return None
        if not buckets:
            return "[gcp] buckets names no bucket yet: the Google Cloud screen sets it"
        return f"type one of [gcp] buckets: {', '.join(buckets)}"

    return complaint


def prefix_complaint(text: str) -> str | None:
    """A `prefix` is the start of an object's name: no spaces, no leading slash."""
    typed = text.strip()
    if typed.startswith("/") or any(char.isspace() for char in typed):
        return "a prefix has no spaces and no leading slash"
    return None


def _whole_complaint(text: str) -> str | None:
    try:
        int(text.strip())
    except ValueError:
        return "type a whole number"
    return None


def _number_complaint(text: str) -> str | None:
    try:
        float(text.strip())
    except ValueError:
        return "type a number"
    return None


def _own_setting(entry: ToolEntry, key: str) -> Field:
    """The field of one of the settings a tool owns (`TOOL_SETTINGS`)."""
    value = entry.settings.get(key, "")
    label = f"Setting: {key}"
    if isinstance(value, bool):
        return Field(label, TOGGLE, value, TABLE_TOOLS, entry.name, key)
    check: Complaint | None = None
    if isinstance(value, int):
        check = _whole_complaint
    elif isinstance(value, float):
        check = _number_complaint
    return Field(label, TEXT, value, TABLE_TOOLS, entry.name, key, check=check)


def _skill_setting(config: Config, skill: str, key: str) -> Field:
    """The field of one of the settings a skill shares (`SKILL_SETTINGS`)."""
    checks: dict[str, Complaint] = {
        "bucket": bucket_complaint(config.gcp.buckets),
        "prefix": prefix_complaint,
        "daily_limit": limit_complaint,
        "minute_limit": limit_complaint,
    }
    return Field(
        f"{skill}: {key}",
        TEXT,
        getattr(config.skill(skill), key),
        TABLE_SKILLS,
        skill,
        key,
        check=checks.get(key),
    )


def fields(config: Config, name: str) -> list[Field]:
    """The tool view's rows for the tool `name`, in order (TK-14).

    KeyError when the catalogue has no such tool.
    """
    entry = config.tool(name)
    rows = [
        Field("Name", READ_ONLY, entry.name, note=NAME_NOTE),
        Field(
            "Description",
            TEXT,
            entry.description,
            TABLE_TOOLS,
            entry.name,
            "description",
        ),
        Field(
            "Parameters",
            READ_ONLY,
            parameters_text(entry.parameters),
            note=PARAMETERS_NOTE,
        ),
        Field("Skill", READ_ONLY, entry.skill or "(none)", note=SKILL_NOTE),
    ]
    rows += [_own_setting(entry, key) for key in TOOL_SETTINGS.get(entry.name, ())]
    rows += [
        _skill_setting(config, entry.skill, key)
        for key in SKILL_SETTINGS.get(entry.skill, ())
    ]
    return rows


# --- writing a field ------------------------------------------------------------------


def table_index(text: str, table: str, name: str) -> int | None:
    """The number of the `[[table]]` entry named `name` in the config file's text.

    None when the file has no such entry, whose values are then the
    defaults. Raises `ValueError` when the text is not TOML.
    """
    tables = tomllib.loads(text).get(table, [])
    if not isinstance(tables, list):
        return None
    for index, entry in enumerate(tables):
        if isinstance(entry, dict) and str(entry.get("name", "")).strip() == name:
            return index
    return None


def describe(field: Field, value: Scalar) -> str:
    """What was written, in one line: `[[tools]] add_item: description = "..."`."""
    shown = Change(field.table, field.key, value).describe().split("] ", 1)[1]
    return f"[[{field.table}]] {field.owner}: {shown}"


def save(store: ConfigStore, field: Field, text: str = "") -> Config:
    """Write `text` to the field's table at once; the configuration the file now holds.

    The table is found by its name in the file as it stands now. A tool or
    a skill the file does not define gets a table of its own, holding its
    name and the key: every other key of it stays the default. Raises
    `ConfigError` or `ConfigEditError`, with one line, and then nothing was
    written.
    """
    value = field.typed(text)
    try:
        found = table_index(
            store.path.read_text(encoding="utf-8"), field.table, field.owner
        )
    except (OSError, ValueError):
        # A file that cannot be read: the update says what is wrong with it.
        found = 0
    if found is None:
        return store.append(field.table, {"name": field.owner, field.key: value})
    return store.update(Change(field.table, field.key, value, found))


# --- a try ------------------------------------------------------------------------------


def typed_value(parameter: ParameterConfig, text: str) -> object:
    """What the owner typed, as a value of the parameter's type.

    Text that is not of the type is given back as it was typed, so that the
    registry's own check says what the parameter must be.
    """
    typed = text.strip()
    if not typed or parameter.type == "string":
        return typed
    if parameter.type == "boolean":
        if typed.lower() in _TRUE:
            return True
        return False if typed.lower() in _FALSE else typed
    try:
        return int(typed) if parameter.type == "integer" else float(typed)
    except ValueError:
        return typed


def typed_complaint(parameter: ParameterConfig, text: str) -> str | None:
    """Why `text` may not fill the parameter, in one line; None when it may.

    An empty value for a required parameter is refused, and so is a value
    of the wrong type or outside the parameter's `values`.
    """
    return argument_complaint(parameter, typed_value(parameter, text)) or None


def typed_arguments(entry: ToolEntry, typed: Mapping[str, str]) -> dict[str, Any]:
    """The arguments of a try, each of its parameter's type, checked (TK-14).

    Raises `ToolError`, with one line, before anything runs.
    """
    by_name = {parameter.name: parameter for parameter in entry.parameters}
    return check_arguments(
        entry,
        {
            name: typed_value(by_name[name], text) if name in by_name else text
            for name, text in typed.items()
        },
    )


def call_text(name: str, arguments: Mapping[str, Any]) -> str:
    """The call as one line: `add_item(list="shopping", item="milk")`."""
    shown = ", ".join(f"{key}={value!r}" for key, value in arguments.items())
    return f"{name}({shown})"


def failure_line(reason: object) -> str:
    """`error: <reason>` on one line, as the tool loop writes a failed call (TK-6)."""
    line = " ".join(str(reason).split())
    if isinstance(reason, BaseException) and not line:
        line = type(reason).__name__
    return TOOL_FAILED.format(reason=line or "the tool failed")


def run_tool(
    config: Config, context: ToolContext, name: str, arguments: Mapping[str, Any]
) -> str:
    """Run the tool `name` through `build_tools`, as Mother's call would; its result.

    Raises with one line when the catalogue has no such tool, when the tool
    has no code, or when the call fails.
    """
    runner = build_tools(config, context).get(name)
    if runner is None:
        raise ToolError(f"there is no tool named {name}")
    return runner(arguments)


@dataclass(frozen=True)
class Tried:
    """What a try came to: the tool's result, or the one-line failure."""

    ok: bool
    # The result, or `error: <reason>`.
    text: str
    # Whether the tool was called at all: False when an argument was refused.
    ran: bool = True


def try_tool(
    config: Config, context: ToolContext, name: str, typed: Mapping[str, str]
) -> Tried:
    """Check what was typed, then run the tool; never raises (TK-14)."""
    try:
        arguments = typed_arguments(config.tool(name), typed)
    except KeyError:
        return Tried(False, failure_line(f"there is no tool named {name}"), ran=False)
    except ToolError as error:
        return Tried(False, failure_line(error), ran=False)
    try:
        return Tried(True, run_tool(config, context, name, arguments))
    # Whatever a tool raises is its one-line failure, as in the tool loop.
    except Exception as error:  # noqa: BLE001
        return Tried(False, failure_line(error))
