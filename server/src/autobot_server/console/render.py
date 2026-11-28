"""The NUC's prompts and agent lists, rendered as the NUC renders them (IC-15).

The owner cannot tune a prompt he cannot see whole. What the NUC sends is
built by the NUC's own code, which this host does not have (IC-7), so the
three renderings are made again here, from the agents and routes of the
checkout's configuration file:

- `core_system_prompt`: the core agent's whole system prompt, as
  `autobot.agents.core.system_prompt` builds it: its personality, then the
  format text, with the list of the agents it can hand to.
- `core_tools`: the core agent's tools, as `tools_of` gives them.
- `route_agents`: the closed list of a routing request, as
  `autobot.cascade.route_request` builds it.

A test on the NUC, where both packages are installed, holds each equal to
the NUC's own for the shipped file (IC-24).

The format text is a profile's (IC-8); its default is the NUC's `FORMAT`
followed by `HANDOFF_FORMAT`, verbatim. The NUC writes a literal brace of
the second part doubled, `{{` and `}}`, and puts the agents where
`{agents}` is; `format_text` renders a text the same way. Installing a
profile does not change what the NUC sends: the NUC keeps its own text, and
a profile's is what the console's own requests use.
"""

from __future__ import annotations

from collections.abc import Sequence

from autobot_server.console.nuc_config import (
    AGENT_CORE,
    MODEL_GEMINI,
    NucAgent,
    NucConfig,
)
from autobot_server.contract import RouteAgent, Tool
from autobot_server.profiles import AGENTS_PLACEHOLDER
from autobot_server.route import describe_agents

# Stands for the agents while the doubled braces are made single.
_SENTINEL = "\x00agents\x00"


def handoff_agents(config: NucConfig) -> tuple[NucAgent, ...]:
    """The agents the core agent can hand to: every one whose model is `gemini` (IS-20)."""
    return tuple(
        agent
        for agent in config.agents
        if agent.model == MODEL_GEMINI and agent.name != AGENT_CORE
    )


def format_text(text: str, agents: Sequence[NucAgent]) -> str:
    """The format text with its agents listed and its doubled braces made single."""
    listed = "\n".join(f"- {agent.name}: {agent.description}" for agent in agents)
    return (
        text.replace(AGENTS_PLACEHOLDER, _SENTINEL)
        .replace("{{", "{")
        .replace("}}", "}")
        .replace(_SENTINEL, listed)
    )


def core_system_prompt(core: NucAgent, agents: Sequence[NucAgent], text: str) -> str:
    """The core agent's system prompt: its personality, then the format text.

    `agents` are the ones it can hand to, and `text` the format text. With
    no agent to hand to, the NUC leaves its handoff part out; the format
    text here is one text, so it is rendered whole, with an empty list.
    """
    return (
        "\n".join([core.prompt.rstrip(), "", format_text(text, agents).rstrip()]) + "\n"
    )


def core_tools(core: NucAgent) -> tuple[Tool, ...]:
    """The core agent's tools, as the schemas a chat request carries (IS-21)."""
    return core.tools


def route_agents(config: NucConfig) -> tuple[RouteAgent, ...]:
    """The closed list of a routing request: every agent but the core one (IS-9)."""
    return tuple(
        RouteAgent(
            name=agent.name,
            description=agent.description,
            commands=config.commands(agent.name),
            modes=config.modes(agent.name),
            parameters=agent.parameters,
        )
        for agent in config.agents
        if agent.name != AGENT_CORE
    )


def route_preview(prompt: str, agents: tuple[RouteAgent, ...]) -> str:
    """The route prompt with the agent list in it, as the model reads it."""
    return prompt.replace(AGENTS_PLACEHOLDER, describe_agents(agents))
