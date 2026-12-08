"""`autobot_server.console.render` and `nuc_config`: the NUC's prompts, rendered here (IC-15, IC-20)."""

from __future__ import annotations

from pathlib import Path

import pytest

from autobot_server.config import checkout_root
from autobot_server.console import nuc_config, render
from autobot_server.console.nuc_config import (
    NucAgent,
    NucConfig,
    NucConfigError,
    NucRoute,
)
from autobot_server.contract import Parameter, RouteAgent, Tool
from autobot_server.profiles import DEFAULT_FORMAT_TEXT
from autobot_server.route import ROUTE_SYSTEM, describe_agents

SHIPPED = checkout_root() / "config" / "autobot.toml"

TEXT = '''
[[agents]]
name = "weather"
description = "  Says the weather.  "
confirm_entry = false
zip_code = "10001"

[[agents.parameters]]
name = "day"
values = ["today", "tomorrow"]

[[agents]]
name = "question"
description = "Answers a question."
model = "gemini"
prompt = "Answer briefly."

[[agents]]
name = "mother"
description = "Talks."
model = "local"
prompt = """
You are autobot.

Be brief.

"""
tools = ["set_timer", "not_in_the_catalogue"]

[[tools]]
name = "set_timer"
description = "Starts a timer."

[[tools.parameters]]
name = "minutes"
type = "integer"
required = true

[[tools]]
name = "unused"

[[routes]]
command = "weather"
agent = "weather"

[[routes]]
command = " forecast "
agent = "weather"
mode = "forecast"

[[routes]]
command = "outlook"
agent = "weather"
mode = "forecast"

[[routes]]
command = "question"
agent = "question"

[words]
yes = ["yes"]
'''


def config(tmp_path: Path, text: str = TEXT) -> NucConfig:
    path = tmp_path / "autobot.toml"
    path.write_text(text, encoding="utf-8")
    return nuc_config.read(path)


def test_the_agents_and_routes_are_read_and_nothing_else(tmp_path: Path) -> None:
    read = config(tmp_path)
    assert [agent.name for agent in read.agents] == ["weather", "question", "mother"]
    weather = read.agent("weather")
    assert weather == NucAgent(
        name="weather",
        description="Says the weather.",
        parameters=(Parameter(name="day", values=("today", "tomorrow")),),
    )
    core = read.agent("mother")
    assert core is not None
    assert core.model == "local" and core.prompt == "You are autobot.\n\nBe brief.\n\n"
    assert core.tools == (
        Tool(
            name="set_timer",
            description="Starts a timer.",
            parameters=(Parameter(name="minutes", type="integer", required=True),),
        ),
    )
    assert read.routes[1] == NucRoute(
        command="forecast", agent="weather", mode="forecast"
    )
    assert read.commands("weather") == ("weather", "forecast", "outlook")
    # The modes of an agent, each once, without the empty one.
    assert read.modes("weather") == ("forecast",) and read.modes("question") == ()
    assert read.agent("nobody") is None


def test_a_file_that_cannot_be_read_is_one_line(tmp_path: Path) -> None:
    with pytest.raises(NucConfigError, match="config file not found"):
        nuc_config.read(tmp_path / "absent.toml")
    with pytest.raises(NucConfigError, match="is not valid TOML"):
        config(tmp_path, "[[agents\n")
    # A file with neither table has no agents and no routes.
    assert config(tmp_path, "[audio]\n") == NucConfig(agents=(), routes=())
    assert nuc_config.parse(
        {"agents": "x", "routes": [{"command": "a"}, 3]}
    ) == NucConfig((), ())


def test_the_route_list_is_every_agent_but_the_core_one(tmp_path: Path) -> None:
    read = config(tmp_path)
    agents = render.route_agents(read)
    assert agents == (
        RouteAgent(
            name="weather",
            description="Says the weather.",
            commands=("weather", "forecast", "outlook"),
            modes=("forecast",),
            parameters=(Parameter(name="day", values=("today", "tomorrow")),),
        ),
        RouteAgent(
            name="question",
            description="Answers a question.",
            commands=("question",),
            modes=(),
        ),
    )
    preview = render.route_preview(ROUTE_SYSTEM, agents)
    assert preview == ROUTE_SYSTEM.replace("{agents}", describe_agents(agents))
    assert (
        "- weather: Says the weather. Commands: weather, forecast, outlook." in preview
    )
    assert render.route_preview("List:\n{agents}", ()) == "List:\n"


def test_the_core_prompt_is_the_personality_then_the_format_text(
    tmp_path: Path,
) -> None:
    read = config(tmp_path)
    core = read.agent("mother")
    assert core is not None
    handoff = render.handoff_agents(read)
    # Only an agent whose model is `gemini` can be handed to.
    assert [agent.name for agent in handoff] == ["question"]
    prompt = render.core_system_prompt(core, handoff, DEFAULT_FORMAT_TEXT)
    assert prompt == (
        "You are autobot.\n\nBe brief.\n"
        "\n"
        "Reply with one JSON object and nothing else:\n"
        '{"summary": "...", "detail": ["...", "..."]}\n'
        "The summary is read aloud: one to three short sentences in plain words.\n"
        "The detail is a few short lines for a small text screen, or an empty list.\n"
        'You may add "content": a list of things to show on a larger screen, each\n'
        '{"kind": "text", "lines": ["..."]} or\n'
        '{"kind": "table", "columns": ["..."], "rows": [["...", "..."]], "caption": "..."}.\n'
        "To hand the owner's request to one of the agents below, add\n"
        '"handoff": {"agent": "<name>", "query": "<the question that agent should get>"}\n'
        "and make the summary one short line saying that you are asking it.\n"
        "The agents you can hand to:\n"
        "- question: Answers a question.\n"
    )
    assert render.core_tools(core) == core.tools


def test_a_format_text_of_the_owners_is_rendered_the_same_way() -> None:
    agents = (
        NucAgent(name="a", description="One."),
        NucAgent(name="b", description="Two."),
    )
    text = 'Say {{"x": 1}} then:\n{agents}\n'
    assert (
        render.format_text(text, agents) == 'Say {"x": 1} then:\n- a: One.\n- b: Two.\n'
    )
    # A text with no placeholder and single braces is left as it is.
    assert render.format_text('{"summary": ""}', agents) == '{"summary": ""}'
    core = NucAgent(name="mother", prompt="Hi.\n\n\n")
    assert render.core_system_prompt(core, (), "Plain.\n") == "Hi.\n\nPlain.\n"


def test_the_shipped_file_has_every_agent_and_a_core_one() -> None:
    read = nuc_config.read(SHIPPED)
    assert read.agent("mother") is not None
    names = [agent.name for agent in render.route_agents(read)]
    assert "mother" not in names and {"weather", "time"} <= set(names)
    # The question agent has no rule: Mother hands off to it, no tier routes to it.
    assert "question" not in names
    assert [agent.name for agent in render.handoff_agents(read)] == ["question"]
    assert all(agent.commands for agent in render.route_agents(read))
