"""The console's renderings equal the NUC's own, from the shipped file (IC-24).

The inference server's console shows the owner what the NUC would send: the
core agent's system prompt and tools, and the agent list of a routing
request. It cannot import `autobot` on `GAMEON1`, so it renders them again
in `autobot_server.console.render`, from its own reading of `[[agents]]` and
`[[routes]]`. This test runs on the NUC, where both packages are installed,
and holds the two equal, so that the console never shows a prompt the NUC
does not send.
"""

from __future__ import annotations

from autobot.agents.core import handoff_agents, system_prompt, tools_of
from autobot.cascade import route_request
from autobot.config import AGENT_MOTHER, load_config, repo_root
from autobot_server.console import nuc_config, render
from autobot_server.contract import RouteRequest
from autobot_server.profiles import DEFAULT_FORMAT_TEXT
from autobot_server.route import ROUTE_SYSTEM, describe_agents
from autobot_server.route import route_request as server_route_request

SHIPPED = repo_root() / "config" / "autobot.toml"


def test_the_core_agents_system_prompt_is_the_nucs() -> None:
    config = load_config(SHIPPED)
    read = nuc_config.read(SHIPPED)
    core = read.agent(nuc_config.AGENT_MOTHER)
    assert core is not None and nuc_config.AGENT_MOTHER == AGENT_MOTHER
    rendered = render.core_system_prompt(
        core, render.handoff_agents(read), DEFAULT_FORMAT_TEXT
    )
    assert rendered == system_prompt(config.agent(AGENT_MOTHER), handoff_agents(config))
    # The handoff list is the same agents, in the same order.
    assert [agent.name for agent in render.handoff_agents(read)] == [
        agent.name for agent in handoff_agents(config)
    ]


def test_the_core_agents_tools_are_the_nucs() -> None:
    config = load_config(SHIPPED)
    core = nuc_config.read(SHIPPED).agent(nuc_config.AGENT_MOTHER)
    assert core is not None
    assert [tool.to_json() for tool in render.core_tools(core)] == [
        tool.to_json() for tool in tools_of(config.agent(AGENT_MOTHER), config)
    ]


def test_the_route_agent_list_is_the_nucs() -> None:
    config = load_config(SHIPPED)
    mine = render.route_agents(nuc_config.read(SHIPPED))
    theirs = route_request("x", config).agents
    assert [agent.to_json() for agent in mine] == [agent.to_json() for agent in theirs]
    # So the route prompt the console previews is the one the server builds
    # from the NUC's request.
    sent = server_route_request(RouteRequest(transcript="x", agents=mine))
    assert render.route_preview(ROUTE_SYSTEM, mine) == sent.system
    assert describe_agents(mine) in sent.system


def test_every_agent_and_rule_the_nuc_has_is_in_the_file() -> None:
    """The console reads the file only: a default the file leaves out would be unseen."""
    config = load_config(SHIPPED)
    read = nuc_config.read(SHIPPED)
    assert [agent.name for agent in read.agents] == [
        agent.name for agent in config.agents
    ]
    assert [(route.command, route.agent, route.mode) for route in read.routes] == [
        (route.command, route.agent, route.mode) for route in config.routes
    ]
    for mine, theirs in zip(read.agents, config.agents, strict=True):
        assert (mine.description, mine.prompt) == (theirs.description, theirs.prompt)


def test_the_response_schema_is_the_nucs() -> None:
    from autobot.agents.core import response_schema

    config = load_config(SHIPPED)
    names = [agent.name for agent in handoff_agents(config)]
    assert render.response_schema(names) == response_schema(names)
    assert render.response_schema([]) == response_schema([])


def test_an_answer_is_taken_apart_as_the_nuc_takes_it() -> None:
    from autobot.agents.response import parse_model_response

    for text in (
        '{"summary": "It is sunny.", "detail": ["High 70", "Low 50"]}',
        '{"summary": "  Spaced   out. ", "detail": "one\\ntwo"}',
        '```json\n{"summary": "Fenced.", "detail": []}\n```',
        'Here you go: {"summary": "Inside text.", "detail": [1, 2]} thanks',
        '{"summary": "", "detail": ["no summary"]}',
        '{"detail": ["none at all"]}',
        "Plain text. With two sentences.\nAnd a second line.",
        "```\nfenced plain text\n```",
        "no stop at the end",
        "",
        "[1, 2, 3]",
    ):
        theirs = parse_model_response(text)
        assert render.two_parts(text) == (theirs.summary, theirs.detail), text


def test_the_console_names_the_core_agent_as_the_nuc_does() -> None:
    """Both call her `mother`, and the console finds her in the shipped file (MO-1, IC-24)."""
    assert nuc_config.AGENT_MOTHER == AGENT_MOTHER == "mother"
    read = nuc_config.read(SHIPPED)
    mother = read.agent(nuc_config.AGENT_MOTHER)
    assert mother is not None
    config = load_config(SHIPPED)
    assert mother.prompt == config.agent(AGENT_MOTHER).prompt
    assert mother.description == config.agent(AGENT_MOTHER).description
    # She is not in the closed list a model routes among, on either side.
    names = [agent.name for agent in render.route_agents(read)]
    assert "mother" not in names
    assert "mother" not in [agent.name for agent in route_request("x", config).agents]
    # Her rule is in the file, first, as the NUC's reader has it.
    assert (read.routes[0].command, read.routes[0].agent) == ("mother", "mother")
    assert config.routes[0].command == "mother"
