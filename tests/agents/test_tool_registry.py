"""The tool registry: code for the catalogue's entries, made lazily (TK-1 to TK-3).

The lists are a `FakeListStore` and the kitchen its in-memory store; the
model is a fake. No tool here opens a connection.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from agents.agent_fakes import (
    AGENT_CONFIG_TEXT,
    FRAME,
    AgentRig,
    FakeModel,
    fake_models,
)
from agents.lists_fakes import FakeListStore, lists_context
from autobot.agents.core import Core, tools_of
from autobot.agents.gemini import ChatAnswer
from autobot.agents.lists_store import ListError
from autobot.agents.tools.registry import (
    TOOLS,
    ToolError,
    build_content,
    build_tools,
    check_arguments,
    check_catalogue,
)
from autobot.config import (
    AGENT_MOTHER,
    DEFAULT_TOOLS,
    KITCHEN_TOOLS,
    LISTS_TOOLS,
    Config,
    ConfigError,
    load_config,
    parse_config,
    repo_root,
)
from autobot.server.contract import Message, ToolCall
from autobot.tui.face import Seams
from server.server_fakes import FakeWatch

TWO_TOOLS = """
[[agents]]
name = "mother"
model = "local"
tools = ["add_item", "read_list"]
"""
NO_CODE = """
[[tools]]
name = "set_timer"
description = "Starts a timer."
"""


def config_of(extra: str = "") -> Config:
    return parse_config(tomllib.loads(AGENT_CONFIG_TEXT + extra))


def test_naming_the_registry_imports_no_tool_module() -> None:
    # A fresh interpreter, so that no other test's import is counted.
    code = (
        "import sys\n"
        "from autobot.agents.tools.registry import TOOLS\n"
        "assert len(TOOLS) == 15, sorted(TOOLS)\n"
        "loaded = [name for name in sys.modules if name in (\n"
        "    'autobot.agents.tools.lists_tools', 'autobot.agents.lists_gcs',\n"
        "    'autobot.agents.tools.kitchen', 'autobot.kitchen.planning',\n"
        "    'autobot.gcp.client', 'requests', 'google.auth')]\n"
        "assert not loaded, loaded\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


def test_the_registry_has_the_list_tools_and_the_kitchen_tools() -> None:
    assert tuple(TOOLS) == (*LISTS_TOOLS, *KITCHEN_TOOLS)
    assert [entry.name for entry in DEFAULT_TOOLS] == list(TOOLS)
    assert all(tool.about for tool in TOOLS.values())
    # The lists reach Cloud Storage; the kitchen is on this machine (KA-1).
    assert all(TOOLS[name].sends_requests for name in LISTS_TOOLS)
    assert not any(TOOLS[name].sends_requests for name in KITCHEN_TOOLS)
    # The two tools that describe a week also show it (KA-16).
    assert sorted(build_content(config_of())) == ["explain_plan", "get_week_context"]


def test_an_entry_with_no_code_is_refused_in_one_line() -> None:
    config = config_of(NO_CODE)
    with pytest.raises(ConfigError) as caught:
        check_catalogue(config)
    assert str(caught.value) == "tool 'set_timer' has no code in the tool registry"
    with pytest.raises(ConfigError):
        build_tools(config, lists_context(config, Path()))


def test_the_committed_config_passes_the_check() -> None:
    config = load_config(repo_root() / "config" / "autobot.toml")
    check_catalogue(config)
    assert [entry.name for entry in config.tools] == [*LISTS_TOOLS, *KITCHEN_TOOLS]


def test_an_agent_carries_the_schemas_of_the_tools_it_names() -> None:
    config = config_of(TWO_TOOLS)
    sent = tools_of(config.agent(AGENT_MOTHER), config)
    assert [tool.name for tool in sent] == ["add_item", "read_list"]
    assert [tool.description for tool in sent] == [
        config.tool("add_item").description,
        config.tool("read_list").description,
    ]
    assert [parameter.name for parameter in sent[0].parameters] == ["list", "item"]
    assert all(parameter.required for parameter in sent[0].parameters)


def test_the_arguments_of_a_call_are_checked_against_the_entry() -> None:
    entry = config_of().tool("add_item")
    assert check_arguments(entry, {"list": "camping", "item": "tent"}) == {
        "list": "camping",
        "item": "tent",
    }
    for arguments, line in (
        ({"list": "camping"}, "item is required"),
        ({"list": "camping", "item": "  "}, "item is required"),
        ({"list": "camping", "item": 3}, "item must be a string"),
        ({"list": "camping", "item": "tent", "aisle": "4"}, "no argument named aisle"),
    ):
        with pytest.raises(ToolError, match=line):
            check_arguments(entry, arguments)


def test_the_runners_call_the_one_skill(tmp_path: Path) -> None:
    config = config_of()
    store = FakeListStore()
    tools = build_tools(config, lists_context(config, tmp_path, store=store))
    assert list(tools) == [*LISTS_TOOLS, *KITCHEN_TOOLS]
    assert tools["create_list"]({"name": "camping"}) == "Made the camping list."
    assert tools["add_item"]({"list": "camping", "item": "tent"}) == (
        "Added tent to the camping list."
    )
    assert json.loads(tools["read_list"]({"list": "camping"}))["items"] == ["tent"]
    assert json.loads(tools["list_lists"]({})) == {"lists": ["shopping", "camping"]}
    assert tools["remove_item"]({"list": "camping", "item": "tent"}).startswith(
        "Removed"
    )
    with pytest.raises(ListError, match="there is no garden list"):
        tools["add_item"]({"list": "garden", "item": "hose"})
    with pytest.raises(ToolError, match="list is required"):
        tools["read_list"]({})


def test_a_tool_call_from_the_model_is_run_and_its_result_sent_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a tool opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    call = ToolCall(
        id="call-1", name="add_item", arguments={"list": "camping", "item": "tent"}
    )
    local = FakeModel(
        replies=[
            ChatAnswer("", (call,)),
            ChatAnswer(json.dumps({"summary": "Tent is on the camping list."})),
        ]
    )
    store = FakeListStore()
    store.create("camping")
    config = config_of()
    # What the screen showed when the result went back to the model.
    shown: list[list[str]] = []
    seams = Seams(
        models=fake_models(local=local),
        watch=FakeWatch(),
        tools=build_tools(config, lists_context(config, tmp_path, store=store)),
    )
    rig = AgentRig(tmp_path, seams=seams)
    local.on_chat = lambda: shown.append(rig.detail)
    agent = rig.run(AGENT_MOTHER, "put a tent on the camping list")
    assert isinstance(agent, Core)
    waited = 0.0
    while agent.stage != "listening":
        assert waited < 30.0, rig.summary
        rig.frames(FRAME)
        waited += FRAME

    assert store.lists["camping"] == ("camping", ["tent"])
    assert "tool add_item: Added tent to the camping list." in shown[1]
    first, second = local.chats
    assert [tool.name for tool in first.tools] == [*LISTS_TOOLS, *KITCHEN_TOOLS]
    assert second.messages[-1] == Message(
        role="tool", content="Added tent to the camping list.", tool_call_id="call-1"
    )
    assert rig.voice.said == ["Tent is on the camping list."]
