"""Who speaks in which voice (MO-5 to MO-8). No drawing.

A persona is who speaks: `reflex` is autobot himself, Tier 1, and `mother`
is Mother, Tier 2. Each has a piper voice of its own in `[voices]`, and an
agent's definition names the persona it speaks as, in its `voice` (MO-6).
The change of voice is how the owner hears which tier is speaking, so a
persona never borrows another's voice (MO-8).

This module answers the three questions the face asks:

- `persona_of(definition)`: the persona an agent speaks as.
- `voice_of(config, persona)`: the piper voice that persona speaks in.
- `speaker_persona(speaker, agent)`: the persona of one kind of spoken line
  (MO-7). Control keeps autobot's voice whatever is running: the
  acknowledgement, every confirmation question, every side-task answer and
  the line a fall-through gives when the server is away are `reflex`, even
  inside Mother's session. That voice says no model is involved and that
  "autobot cancel" will work. Only an agent's own answer takes the agent's
  persona. A handed-off answer is spoken by the agent that handed off: when
  Mother hands to the `question` agent, she speaks its answer.

Both voices are piper on the NUC (`CN-2`); a persona is a choice of voice,
not a new path for speech (MO-22).
"""

from __future__ import annotations

from autobot.config import PERSONA_REFLEX, AgentConfig, Config

# The kinds of spoken line of MO-7.
SPEAKER_ACKNOWLEDGEMENT = "acknowledgement"
SPEAKER_CONFIRMATION = "confirmation"
SPEAKER_ASIDE = "aside"
SPEAKER_DID_NOT_CATCH = "did not catch"
SPEAKER_AGENT = "agent"

# The lines that are autobot's own, whoever's session it is (MO-7, MO-16).
REFLEX_SPEAKERS = (
    SPEAKER_ACKNOWLEDGEMENT,
    SPEAKER_CONFIRMATION,
    SPEAKER_ASIDE,
    SPEAKER_DID_NOT_CATCH,
)
SPEAKERS = (*REFLEX_SPEAKERS, SPEAKER_AGENT)


class PersonaError(Exception):
    """A persona has no voice. The message is one line."""


def persona_of(definition: AgentConfig | None) -> str:
    """The persona an agent speaks as; `reflex` for no agent."""
    return definition.voice if definition is not None else PERSONA_REFLEX


def voice_of(config: Config, persona: str) -> str:
    """The piper voice `persona` speaks in; `PersonaError` when `[voices]` names none.

    It never answers another persona's voice (MO-8).
    """
    try:
        return config.voices.voice(persona)
    except KeyError:
        raise PersonaError(
            f"[voices] names no voice for the persona {persona}"
        ) from None


def speaker_persona(speaker: str, agent: AgentConfig | None = None) -> str:
    """The persona of one kind of spoken line (MO-7).

    `agent` is the agent whose answer it is: for a handed-off answer, the
    agent that handed off, not the one it handed to.
    """
    if speaker == SPEAKER_AGENT:
        return persona_of(agent)
    if speaker in REFLEX_SPEAKERS:
        return PERSONA_REFLEX
    raise ValueError(f"{speaker!r} is not a kind of spoken line")
