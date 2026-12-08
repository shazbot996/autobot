"""The five list tools: Mother's door to the lists skill (TK-5, TK-7). No drawing.

Each runner checks the call's arguments against the tool's catalogue
parameters and calls the one `ListsSkill` of the face's process, the same one
the `lists` agent calls. It has no logic of its own. A refusal is raised with
its one line, which the tool loop writes as `error: <reason>` (TK-6).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from autobot.agents.lists_skill import ListsSkill
from autobot.agents.tools.registry import ToolContext, ToolRunner, check_arguments
from autobot.config import (
    TOOL_ADD_ITEM,
    TOOL_CREATE_LIST,
    TOOL_LIST_LISTS,
    TOOL_READ_LIST,
    TOOL_REMOVE_ITEM,
)

# What each tool asks of the skill, given its checked arguments.
_CALLS: Mapping[str, Callable[[ListsSkill, Mapping[str, Any]], str]] = {
    TOOL_LIST_LISTS: lambda skill, args: skill.list_lists(),
    TOOL_CREATE_LIST: lambda skill, args: skill.create_list(args["name"]),
    TOOL_ADD_ITEM: lambda skill, args: skill.add_item(args["list"], args["item"]),
    TOOL_REMOVE_ITEM: lambda skill, args: skill.remove_item(args["list"], args["item"]),
    TOOL_READ_LIST: lambda skill, args: skill.read_list(args["list"]),
}


def make(name: str, context: ToolContext) -> ToolRunner:
    """The runner of the list tool `name`."""
    call = _CALLS[name]

    def run(arguments: Mapping[str, Any]) -> str:
        # The entry is read at each call, so an edit of the catalogue holds at once.
        entry = context.config.tool(name)
        return call(context.lists(), check_arguments(entry, arguments))

    return run
