"""The NUC's agents and routes, read from the checkout's `config/autobot.toml` (IC-15, IC-20).

The console shows what the NUC would send: the agent list of a routing
request, and the system prompt and tools of Mother, the core agent. Those come from the
`[[agents]]` and `[[routes]]` tables of the one configuration file, and the
`[[tools]]` catalogue an agent's `tools` names (TK-4), which this checkout
has too. The console cannot import the NUC's reader (IC-7), so this module
reads those tables with `tomllib` into small shapes, and nothing else of
the file.

It is read-only: the console never edits an agent, a route, a reflex or a
word list (IC-20), and it never connects to the NUC. What it reads is this
host's checkout, which a `git pull` brings level with the NUC's.

It reads what the file says. An agent or a routing rule the file leaves out
takes a built-in default on the NUC, which this host cannot see; the shipped
file defines every agent and every rule, and a test on the NUC holds this
reading equal to the NUC's own for that file (IC-24).
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from autobot_server.contract import Parameter, Tool

# The agent the NUC answers conversation with, and never routes to.
AGENT_MOTHER = "mother"
# How the console names her, and how it draws her parts: the CRT panel is
# Mother's own and is used for nothing else (MO-17, MO-18).
MOTHER_TITLE = "Mother"
MOTHER_PANEL = "crt"
NO_MOTHER = "the config file defines no Mother agent"
# The model of an agent the core agent can hand a request to (IS-20).
MODEL_GEMINI = "gemini"


class NucConfigError(Exception):
    """The agents or routes of the file cannot be read. The message is one line."""


@dataclass(frozen=True)
class NucAgent:
    """One `[[agents]]` table, as far as a prompt or a request shows it."""

    name: str
    description: str = ""
    prompt: str = ""
    # `gemini`, `local` or `none`; empty when the file does not say.
    model: str = ""
    parameters: tuple[Parameter, ...] = ()
    tools: tuple[Tool, ...] = ()


@dataclass(frozen=True)
class NucRoute:
    """One `[[routes]]` rule: a command, its agent and its mode."""

    command: str
    agent: str
    mode: str = ""


@dataclass(frozen=True)
class NucConfig:
    """The agents and the routing rules of the file, in its order."""

    agents: tuple[NucAgent, ...]
    routes: tuple[NucRoute, ...]

    def agent(self, name: str) -> NucAgent | None:
        """The agent called `name`; None when the file defines none."""
        for agent in self.agents:
            if agent.name == name:
                return agent
        return None

    def commands(self, agent: str) -> tuple[str, ...]:
        """The commands of the rules that go to `agent`."""
        return tuple(route.command for route in self.routes if route.agent == agent)

    def modes(self, agent: str) -> tuple[str, ...]:
        """The modes of `agent`'s rules, without the empty mode, each once."""
        modes: list[str] = []
        for route in self.routes:
            if route.agent == agent and route.mode and route.mode not in modes:
                modes.append(route.mode)
        return tuple(modes)


def _text(table: Mapping[str, object], key: str) -> str:
    value = table.get(key, "")
    return value if isinstance(value, str) else ""


def _parameters(raw: object) -> tuple[Parameter, ...]:
    found: list[Parameter] = []
    for slot in raw if isinstance(raw, list) else ():
        if not isinstance(slot, dict) or not _text(slot, "name").strip():
            continue
        values = slot.get("values", [])
        found.append(
            Parameter(
                name=_text(slot, "name").strip(),
                type=_text(slot, "type").strip() or "string",
                values=tuple(values) if isinstance(values, list) else (),
                required=slot.get("required") is True,
            )
        )
    return tuple(found)


def _catalogue(raw: object) -> dict[str, Tool]:
    """The `[[tools]]` catalogue, by name (TK-4)."""
    found: dict[str, Tool] = {}
    for tool in raw if isinstance(raw, list) else ():
        if not isinstance(tool, dict) or not _text(tool, "name").strip():
            continue
        name = _text(tool, "name").strip()
        found[name] = Tool(
            name=name,
            description=_text(tool, "description").strip(),
            parameters=_parameters(tool.get("parameters", [])),
        )
    return found


def _tools(raw: object, catalogue: Mapping[str, Tool]) -> tuple[Tool, ...]:
    """An agent's `tools`: the catalogue entries it names, in its order."""
    return tuple(
        catalogue[name.strip()]
        for name in (raw if isinstance(raw, list) else ())
        if isinstance(name, str) and name.strip() in catalogue
    )


def parse(data: Mapping[str, object]) -> NucConfig:
    """The agents and routes of parsed configuration data."""
    agents: list[NucAgent] = []
    catalogue = _catalogue(data.get("tools", []))
    raw_agents = data.get("agents", [])
    for table in raw_agents if isinstance(raw_agents, list) else ():
        if not isinstance(table, dict) or not _text(table, "name").strip():
            continue
        agents.append(
            NucAgent(
                name=_text(table, "name").strip(),
                description=_text(table, "description").strip(),
                # The prompt is kept as written: the NUC trims only its end.
                prompt=_text(table, "prompt"),
                model=_text(table, "model").strip(),
                parameters=_parameters(table.get("parameters", [])),
                tools=_tools(table.get("tools", []), catalogue),
            )
        )
    routes: list[NucRoute] = []
    raw_routes = data.get("routes", [])
    for table in raw_routes if isinstance(raw_routes, list) else ():
        if not isinstance(table, dict):
            continue
        command, agent = _text(table, "command").strip(), _text(table, "agent").strip()
        if command and agent:
            routes.append(
                NucRoute(
                    command=command, agent=agent, mode=_text(table, "mode").strip()
                )
            )
    return NucConfig(agents=tuple(agents), routes=tuple(routes))


def read(path: Path) -> NucConfig:
    """The agents and routes of the configuration file at `path`."""
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise NucConfigError(f"config file not found: {path}") from None
    except OSError as error:
        raise NucConfigError(
            f"cannot read config file {path}: {error.strerror}"
        ) from None
    except tomllib.TOMLDecodeError as error:
        raise NucConfigError(f"config file {path} is not valid TOML: {error}") from None
    return parse(data)
