"""The tools autobot has, by name: the twin of the agent registry (TK-3). No drawing.

`TOOLS` holds one `BuiltTool` per tool name. Each says what the tool's code
does and what it reaches (`about`, for the Tool editor, TK-14), whether it
sends a request off the machine, and how its runner is made. A tool's code is
in its own module, imported when the tool is first made, so naming a tool
loads nothing.

The catalogue is data: the `[[tools]]` tables of `config/autobot.toml`
(TK-4). `check_catalogue` refuses a catalogue entry that has no code here,
and `build_tools` makes the runner of every entry, for `Seams.tools`. Every
runner takes the call's arguments and answers text; it raises with one line
when the call fails, which the tool loop writes as `error: <reason>` (TK-6).

Nothing here listens for anything: a tool is called in the face's own process
(TK-2).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from autobot.config import (
    SKILL_LISTS,
    TOOL_ADD_ITEM,
    TOOL_CREATE_LIST,
    TOOL_LIST_LISTS,
    TOOL_READ_LIST,
    TOOL_REMOVE_ITEM,
    Config,
    ConfigError,
    ParameterConfig,
    ToolEntry,
)

if TYPE_CHECKING:
    from autobot.agents.lists_skill import ListsSkill
    from autobot.agents.lists_store import ListStore
    from autobot.gcp.client import GoogleCloud
    from autobot.kitchen.store import KitchenStore

# A tool's runner: the call's arguments in, the result as text out.
type ToolRunner = Callable[[Mapping[str, Any]], str]

NO_CODE = "tool {name!r} has no code in the tool registry"
NO_CONNECTION = "this face was given no way to reach Google Cloud"


class ToolError(Exception):
    """A tool call was refused before it ran. The message is one line."""


@dataclass
class ToolContext:
    """What a tool's factory is given: the configuration, the clock and the skills.

    One context serves one face process, so the one `ListsSkill` it makes,
    when a list is first asked for, serves both doors and all five tools
    (TK-11). `connect` is Google Cloud as the service account (GC-4).
    `kitchen` and `lists_store` are given by the tests; left None, the
    kitchen is the store under `data/kitchen/` and the lists are the
    skill's bucket, reached when a list is first used.
    """

    config: Config
    repo: Path
    wall_clock: Callable[[], datetime] = datetime.now
    connect: Callable[[Config, Path], GoogleCloud] | None = None
    kitchen: Callable[[], KitchenStore] | None = None
    lists_store: ListStore | None = None
    _lists: ListsSkill | None = field(default=None, repr=False)

    def now(self) -> datetime:
        """The wall clock, aware: a clock that gives no zone is this machine's."""
        return self.wall_clock().astimezone()

    def lists(self) -> ListsSkill:
        """The one lists skill of this process, made when first asked for."""
        if self._lists is None:
            from autobot.agents.lists_skill import CALLS_FILE, ListsSkill
            from autobot.agents.weather_api import RateControl
            from autobot.kitchen.models import Asker

            settings = self.config.skill(SKILL_LISTS)
            self._lists = ListsSkill(
                self._list_store(),
                self.kitchen or self._kitchen,
                RateControl(
                    settings.daily_limit,
                    settings.minute_limit,
                    self.repo / CALLS_FILE,
                    lambda: self.wall_clock().timestamp(),
                ),
                self.now,
                Asker(source="agent", device="room"),
            )
        return self._lists

    def _kitchen(self) -> KitchenStore:
        from autobot.kitchen.store import FileKitchenStore, kitchen_dir

        return FileKitchenStore(kitchen_dir())

    def _list_store(self) -> ListStore | None:
        """The lists' store: the tests' own, the bucket's, or none while no bucket is set."""
        if self.lists_store is not None:
            return self.lists_store
        settings = self.config.skill(SKILL_LISTS)
        if not settings.bucket:
            return None
        from autobot.agents.lists_gcs import connected
        from autobot.agents.lists_store import LazyListStore, ListError

        connect, config, repo = self.connect, self.config, self.repo

        def make() -> ListStore:
            if connect is None:
                raise ListError(NO_CONNECTION)
            return connected(
                lambda: connect(config, repo),
                settings.bucket,
                settings.prefix,
                self.now,
            )

        return LazyListStore(make)


@dataclass(frozen=True)
class BuiltTool:
    """One tool: what the editor shows of its code, and how its runner is made."""

    name: str
    about: str
    sends_requests: bool
    # Makes the runner; it imports the tool's module when first called.
    factory: Callable[[ToolContext], ToolRunner]

    def make(self, context: ToolContext) -> ToolRunner:
        return self.factory(context)


def _lists_tool(name: str) -> Callable[[ToolContext], ToolRunner]:
    def factory(context: ToolContext) -> ToolRunner:
        from autobot.agents.tools.lists_tools import make

        return make(name, context)

    return factory


_LISTS_ABOUT = (
    "{does} It is one of the five tools of the lists skill, whose code also "
    "answers the lists agent. A list is one object in the skill's Cloud "
    "Storage bucket, reached over HTTPS as autobot's service account, and "
    'only when a list is asked for. The "shopping" list is not there: it is '
    "the kitchen store's shopping list, the current week's extra items, kept "
    "on this machine. The skill counts its calls to Cloud Storage against "
    "its two limits before a call goes out."
)


def _by_name(*tools: BuiltTool) -> Mapping[str, BuiltTool]:
    return {tool.name: tool for tool in tools}


# The tools, by name.
TOOLS: Mapping[str, BuiltTool] = _by_name(
    BuiltTool(
        TOOL_LIST_LISTS,
        _LISTS_ABOUT.format(does="Gives the names of every list, shopping first."),
        sends_requests=True,
        factory=_lists_tool(TOOL_LIST_LISTS),
    ),
    BuiltTool(
        TOOL_CREATE_LIST,
        _LISTS_ABOUT.format(
            does="Makes a new, empty list, and refuses a name that already exists."
        ),
        sends_requests=True,
        factory=_lists_tool(TOOL_CREATE_LIST),
    ),
    BuiltTool(
        TOOL_ADD_ITEM,
        _LISTS_ABOUT.format(
            does="Adds an item to a list, and refuses a list that was never made."
        ),
        sends_requests=True,
        factory=_lists_tool(TOOL_ADD_ITEM),
    ),
    BuiltTool(
        TOOL_REMOVE_ITEM,
        _LISTS_ABOUT.format(
            does="Removes an item from a list, and says so when it was not there."
        ),
        sends_requests=True,
        factory=_lists_tool(TOOL_REMOVE_ITEM),
    ),
    BuiltTool(
        TOOL_READ_LIST,
        _LISTS_ABOUT.format(does="Gives a list's items, in the order they were added."),
        sends_requests=True,
        factory=_lists_tool(TOOL_READ_LIST),
    ),
)


def check_catalogue(config: Config) -> None:
    """Refuse a catalogue entry that has no code here, with one line (TK-3)."""
    for entry in config.tools:
        if entry.name not in TOOLS:
            raise ConfigError(NO_CODE.format(name=entry.name))


def build_tools(config: Config, context: ToolContext) -> dict[str, ToolRunner]:
    """The runner of every catalogue entry, by name, for `Seams.tools`."""
    check_catalogue(config)
    return {entry.name: TOOLS[entry.name].make(context) for entry in config.tools}


# --- arguments -------------------------------------------------------------------------


def _fits(value: object, kind: str) -> bool:
    if kind == "boolean":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "integer":
        return isinstance(value, int)
    if kind == "number":
        return isinstance(value, int | float)
    return isinstance(value, str)


def argument_complaint(parameter: ParameterConfig, value: object) -> str:
    """Empty when `value` may fill the parameter; else one line saying why not."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return f"{parameter.name} is required" if parameter.required else ""
    if not _fits(value, parameter.type):
        return f"{parameter.name} must be a {parameter.type}"
    if parameter.values and value not in parameter.values:
        allowed = ", ".join(str(allowed) for allowed in parameter.values)
        return f"{parameter.name} must be one of: {allowed}"
    return ""


def check_arguments(entry: ToolEntry, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The arguments a call gave, checked against the entry's parameters.

    Raises `ToolError` with one line for an argument the entry does not
    have, a required one that is missing, or a value of the wrong type or
    outside the allowed values.
    """
    known = {parameter.name for parameter in entry.parameters}
    for name in arguments:
        if name not in known:
            raise ToolError(f"{entry.name} has no argument named {name}")
    checked: dict[str, Any] = {}
    for parameter in entry.parameters:
        value = arguments.get(parameter.name)
        complaint = argument_complaint(parameter, value)
        if complaint:
            raise ToolError(complaint)
        if value is not None and not (isinstance(value, str) and not value.strip()):
            checked[parameter.name] = value
    return checked
