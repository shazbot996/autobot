"""The NUC's prompts and agent lists, rendered as the NUC renders them (IC-15).

The owner cannot tune a prompt he cannot see whole. What the NUC sends is
built by the NUC's own code, which this host does not have (IC-7), so the
three renderings are made again here, from the agents and routes of the
checkout's configuration file:

- `core_system_prompt`: the whole system prompt of Mother, the core agent, as
  `autobot.agents.core.system_prompt` builds it: its personality, then the
  format text, with the list of the agents it can hand to.
- `core_tools`: Mother's tools, as `tools_of` gives them.
- `route_agents`: the closed list of a routing request, as
  `autobot.cascade.route_request` builds it.
- `response_schema`: the JSON schema of Mother's answer, as
  `autobot.agents.core.response_schema` gives it.
- `two_parts`: an answer taken apart into its spoken summary and its
  detail lines, as `autobot.agents.response.parse_model_response` does
  (AG-4).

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

import json
import re
from collections.abc import Sequence
from typing import Any

from autobot_server.console.nuc_config import (
    AGENT_MOTHER,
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
    """The agents Mother can hand to: every one whose model is `gemini` (IS-20)."""
    return tuple(
        agent
        for agent in config.agents
        if agent.model == MODEL_GEMINI and agent.name != AGENT_MOTHER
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
    """Mother's system prompt: her personality, then the format text.

    `agents` are the ones it can hand to, and `text` the format text. With
    no agent to hand to, the NUC leaves its handoff part out; the format
    text here is one text, so it is rendered whole, with an empty list.
    """
    return (
        "\n".join([core.prompt.rstrip(), "", format_text(text, agents).rstrip()]) + "\n"
    )


def core_tools(core: NucAgent) -> tuple[Tool, ...]:
    """Mother's tools, as the schemas a chat request carries (IS-21)."""
    return core.tools


def route_agents(config: NucConfig) -> tuple[RouteAgent, ...]:
    """The closed list of a routing request: every agent with a rule, but Mother (IS-9).

    Mother is asked for by her command, at cascade tier 1, or is where what
    nothing takes goes: no model routes to her (MO-14). An agent with no
    rule is not routed to either: Mother hands off to it.
    """
    return tuple(
        RouteAgent(
            name=agent.name,
            description=agent.description,
            commands=config.commands(agent.name),
            modes=config.modes(agent.name),
            parameters=agent.parameters,
        )
        for agent in config.agents
        if agent.name != AGENT_MOTHER and config.commands(agent.name)
    )


def route_preview(prompt: str, agents: tuple[RouteAgent, ...]) -> str:
    """The route prompt with the agent list in it, as the model reads it."""
    return prompt.replace(AGENTS_PLACEHOLDER, describe_agents(agents))


def response_schema(handoff: Sequence[str]) -> dict[str, Any]:
    """The JSON schema of Mother's answer: AG-4's two parts and a handoff (IS-20)."""
    properties: dict[str, Any] = {
        "summary": {"type": "string"},
        "detail": {"type": "array", "items": {"type": "string"}},
    }
    if handoff:
        properties["handoff"] = {
            "type": "object",
            "properties": {
                "agent": {"type": "string", "enum": list(handoff)},
                "query": {"type": "string"},
            },
            "required": ["agent", "query"],
        }
    return {
        "type": "object",
        "properties": properties,
        "required": ["summary", "detail"],
    }


# A fenced block, as a model writes one: ```json ... ```.
_FENCE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\n?(.*?)```", re.DOTALL)
# The first sentence of a text: up to the first stop followed by a space.
_SENTENCE = re.compile(r"(.+?[.!?])(?=\s|$)")


def _lines(text: str) -> tuple[str, ...]:
    """The text's lines, trimmed, without the blank ones at its ends."""
    return tuple(line.strip() for line in text.strip().splitlines())


def _from_json(text: str) -> tuple[str, tuple[str, ...]] | None:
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
        return " ".join(summary.split()), lines
    return None


def two_parts(text: str) -> tuple[str, tuple[str, ...]]:
    """A model's answer as AG-4 takes it apart: the summary, and the detail's lines.

    The shape the prompt asks for, `{"summary": ..., "detail": [...]}`, or,
    leniently, any text: its first sentence, and its lines.
    """
    parsed = _from_json(text)
    if parsed is not None:
        return parsed
    plain = text.strip()
    fenced = _FENCE.search(plain)
    if fenced:
        plain = fenced.group(1).strip()
    flat = " ".join(plain.split())
    match = _SENTENCE.match(flat)
    return (match.group(1) if match else flat), _lines(plain)
