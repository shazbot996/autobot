"""Mother, the core agent, on the local language model (IS-19, IS-20, IS-21, MO-1). No drawing.

Mother is the part of autobot the owner talks with: Tier 2. autobot himself,
Tier 1, is the wake word, the reflexes, the commands and the tones
(MO-2). `mother` is the one agent in the role of core agent, which is why
the class keeps the name `Core`. She is reached two ways:

- **By fall-through.** She is the default of the routing cascade: what no
  cascade tier is admitted for comes here when the inference server's chat
  is ready (IS-17). Nothing is said before her first sentence, and no
  request is added: her voice is the signal (MO-10).
- **By name.** The command `mother` routes straight to her, at cascade tier
  1, whether or not the server is up (MO-14, MO-15). Her first turn is then
  the whole of what was said after the wake phrase. "Mother" said alone
  opens her session silently: she listens, and says nothing first.

A detail line says which brought her. Her personality is her system prompt,
in her definition.

**Her voice.** Everything she says is spoken as her definition's persona,
`mother` (MO-7): her answers from any model of her chain, her chain's
spoken line, and the answer of an agent she handed to. A handoff is never
confirmed first: she asks the agent at once.

**Her first word.** The time from the end of the owner's speech
(`FaceContext.speech_ended_at`) to the start of her first sentence is
shown beside the time to the first token. A turn over `[timing]
first_word_budget_seconds` adds one detail line; it is not an error
(MO-12).

**A conversation, kept here.** The agent holds the session's messages, on
the NUC and in memory only (AG-11): nothing is written to disk and nothing
outlives the session. The server keeps no state (IS-5), so every request
carries the conversation whole, with the oldest turns dropped until it fits
the model's context, `[server] llm_context` less a margin for the reply.

**One turn.**

1. The request goes to the first model of the agent's chain that can be
   asked now (`autobot.agents.models`): its own, `local`, then its
   fallback. It asks for the two parts of AG-4 as one JSON object, with an
   optional `handoff`, and carries the definition's tools as schemas.
2. The answer is streamed. Its summary is cut into sentences as it comes,
   at `.`, `?` or `!` followed by a space or the end, and each sentence is
   spoken by a `Speaker` of its own in her voice, so she starts
   speaking at the first full sentence and not at the last token. A
   sentence that ends in a wake phrase waits for the next one and is said
   with it, so the voice's scrub can drop that wake phrase when a reflex
   phrase follows (EC-15). The detail panel shows the time to the first token. A model that fails
   before its first token is passed over for the next of the chain; when
   the chain ends in its spoken line, the agent says it and the session
   ends.
3. **Tools.** When the model answers with tool calls, the NUC runs each
   from `Seams.tools` and sends the results back as tool messages, for at
   most `[server] tool_rounds` rounds in a turn; then it stops with a
   trouble line. The server runs no tool (IS-21).
4. **Handoff.** When the answer names a `handoff`, an agent from the closed
   list of those whose model is `gemini` and the query it should get, a
   "thinking" cue is shown at once, the agent's before-a-request question
   is asked if its definition turns it on (AG-13), and the query goes to
   that agent's own model chain from the NUC, as the service account. The
   server is never asked to call a cloud service (IS-7, IS-20).
5. **The next turn.** After a reply the agent listens. What the listener
   transcribes meanwhile is gathered until the owner has paused for
   `[timing] turn_quiet_seconds`, and is the next turn. With her
   definition's `stays` on, the default, she listens for as long as the
   owner leaves her there: the session ends only on a home word ("go
   back"), `cancel` (AG-14) or the `cancel` reflex. With it off, she
   listens for `[server] core_listen_seconds`, and when that time passes
   with nothing said, the session ends.
   The wait is measured on the session's clock (`FaceContext.session_clock`),
   as the router's is (EC-9).

**Her voice, on the server.** With `[server] tts_enabled` on and the
server's `tts` job ready, an answer's sentences are sent to the server to be
spoken, one request in flight at a time, the next fetched while the one
before plays (`autobot.agents.server_voice`, MV-9, MV-11). The choice is
made once for an answer, and the detail panel says `voice: server` or
`voice: piper` beside the time to her first word (MV-10). A sentence the
server cannot say is said whole by piper, and so is the rest of the answer,
with one line saying why (MV-15).

**Two listening modes** (TT-1). She listens in `quick` mode or in
`composing` mode. Every turn starts in the face's standing mode
(`FaceContext.listening_mode`), which is `[timing] listening_mode` until the
`compose` reflex ("long question") or the `quick` reflex ("short question")
changes it: the owner picks the mode he wants to stay in with one command,
in or out of a session, and a `[words] compose` phrase or `compose` inside a
session still enters composing for one turn.

- **Quick.** What the listener transcribes is gathered a stretch at a time,
  and the turn is taken once the owner has paused for `[timing]
  turn_quiet_seconds`. With `[timing] endpoint_check` on, a turn that does
  not read as finished is first put to the home model, as text, with a
  yes-or-no question (`ENDPOINT_PROMPT`); a "no" inside `[timing]
  endpoint_check_seconds` extends the pause once, and anything else takes
  the turn at once (TT-4).
- **Composing.** Entered by a `[words] compose` phrase said alone as a
  turn, or by the `compose` reflex. She says one line, gathers every
  stretch, and never takes the turn on silence: no model is asked while she
  gathers. After `[timing] compose_prompt_seconds` of silence she plays the
  `waiting` tone and asks "More?", at most `[timing] compose_prompts`
  times; a `[words] yes` word keeps composing, a `[words] no` word takes
  the turn, and after the last prompt she says how to send it or leave and
  waits quietly (TT-5, TT-6, TT-7). The turn is taken by the `submit`
  reflex, its stretches joined with spaces, and she is in quick mode again.

**The session verbs** (TT-8) reach her through the router: `submit()` takes
the turn now, `hold()` gives it one more pause (or restarts the prompt's
timer in composing), `drop_last()` drops the last stretch, `read_back(face)`
says what she has gathered, `compose(face)` enters composing, after the
answer under way when there is one, and `quick(face)` goes back to quick,
keeping what she gathered for the next pause to take. Each answers whether
it had anything to act on.

**Her tones** (TT-13) are played through `FaceContext.chime` from
`[tones.mother]`: `caught` for each stretch gathered (in quick mode only
while `[timing] quick_caught_tone` is on), `taken` as a turn's first
request leaves, `waiting` with "More?", and `fallback` once per answer as
her chain passes to Gemini. The gathered turn is held in `_turn` only: it
is never written anywhere, and a cancel drops it (TT-20).

**Quiet.** The `quiet` reflex, "stop talking", ends the answer under way
(EC-8, MV-13): the chat stream and the speech request are closed, the
sentences waiting and their audio are dropped, and only the sentences she
had finished saying join the conversation as her turn, as a two-part answer
with an empty detail. Then she listens.

**Progress.** `stage` and `waiting_on` are what the `progress` reflex reads
through the router (EC-12): the stage, and whether it waits on the home
model, Gemini, a tool or the owner. Reading them changes nothing.

**A cancel drops what is on its way.** Every turn has a generation number,
which `cancel` moves on. Each worker checks it: a token, an answer or a
Gemini reply that arrives after a cancel is dropped. It is never spoken,
never added to `messages`, and no other model is asked in its place. A
stream still arriving is closed, and a request the owner's cancel closed
(`autobot.agents.local_model.Cancelled`) ends the chain (EC-10).

What the agent reads is the listener's own transcript, and what it speaks is
the local voice (`CN-1`, `CN-2`): only text goes to the inference server on
the house LAN, and to Gemini only by a handoff or the fallback.
"""

from __future__ import annotations

import dataclasses
import json
import queue
import re
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from autobot.agents.base import Launch
from autobot.agents.gemini import ChatAnswer, Model, ModelError, Token
from autobot.agents.local_model import Cancelled
from autobot.agents.models import (
    KIND_LINE,
    KIND_NOTHING,
    Answered,
    Choice,
    choices,
    first_answer,
)
from autobot.agents.personas import persona_of
from autobot.agents.response import (
    KIND_TEXT,
    Content,
    Response,
    layout,
    other_kinds,
    parse_model_response,
)
from autobot.agents.server_voice import PIPER, SERVER, StreamSpeaker, choose_voice
from autobot.agents.speech import Speaker
from autobot.agents.words import said_alone
from autobot.config import (
    AGENT_MOTHER,
    LISTENING_MODE_COMPOSING,
    LISTENING_MODE_QUICK,
    MODEL_GEMINI,
    MODEL_LOCAL,
    REFLEX_CANCEL,
    REFLEX_SUBMIT,
    AgentConfig,
    Config,
)
from autobot.reflexes import ends_with_wake
from autobot.server.client import InFlight
from autobot.server.contract import (
    ROLE_ASSISTANT,
    ROLE_TOOL,
    ROLE_USER,
    ChatRequest,
    Message,
    Parameter,
    Tool,
    ToolCall,
)
from autobot.tones import VERB_CAUGHT, VERB_FALLBACK, VERB_TAKEN, VERB_WAITING
from autobot.tui.chime import Chime
from autobot.tui.face import FaceContext
from autobot.tui.face_reactions import ReactionSet
from autobot.tui.runner import FunctionTask

type Stage = Literal[
    "thinking", "handoff", "tools", "listening", "composing", "closing", "done"
]

# The two listening modes (TT-1), as `[timing] listening_mode` names them.
MODE_QUICK = LISTENING_MODE_QUICK
MODE_COMPOSING = LISTENING_MODE_COMPOSING
# The header of her view's column while she listens (TT-2).
HEADER_LISTENING = "LISTENING"
HEADER_COMPOSING = "COMPOSING ({stretches})"
# What she says as she starts composing: it names the configured phrase of
# the `submit` reflex, read when the line is spoken (TT-5, TT-11).
OPENING_LINE = "Go ahead. Say {wake}, {submit} when you're done."
OPENING_LINE_ALONE = "Go ahead."
# A submit with nothing gathered, and a read-back of nothing (TT-6, TT-8).
NOTHING_YET_LINE = "I have nothing yet."
READ_BACK_NOTHING = "Nothing yet."
# The waiting prompt, and what she says after the last one (TT-7).
MORE_LINE = "More?"
KEEP_LINE = (
    "I'll keep what you said. Say {wake}, {submit} to send it, or {wake}, {cancel}."
)
KEEP_LINE_ALONE = "I'll keep what you said. Say {wake}, {cancel} to leave."
# The detail line when `[[reflexes]]` has no entry for an action she names (TT-11).
NOT_CONFIGURED = "reflex action {action} is not configured"
# The detail lines of composing and of the prompt's answers (TT-22).
COMPOSING_BEGAN = "mode: composing"
COMPOSING_STANDING = "mode: composing (the standing mode)"
QUICK_AGAIN = "mode: quick"
MODE_AGAIN = "mode: {mode} ({stretches} sent as one turn)"
ANSWERED_YES = 'heard "{text}": more to come'
ANSWERED_NO = 'heard "{text}": that is all'
DROPPED = "dropped the last stretch: {left} left"
HELD = "holding: one more pause"
# From the end of a stretch to the start of its `caught` tone (TT-12).
CAUGHT_AFTER = "caught tone after {seconds:.2f} s"
CAUGHT_BUDGET_SECONDS = 0.5
CAUGHT_OVER = "over budget: caught tone after {seconds:.1f} s (budget {budget:.1f} s)"

# The semantic check (TT-4): what the home model is asked about a turn that
# may not be finished. Tuned here, in the code.
ENDPOINT_PROMPT = (
    "You are checking whether a spoken request is finished. The user's message "
    "is the transcript of what someone has said so far to a home assistant. "
    "Answer with one word: yes if it reads as a complete request or question, "
    "no if the speaker has clearly stopped part-way through a sentence."
)
# A turn that ends in one of these words is unlikely to be finished.
CONTINUATION_WORDS = (
    "and",
    "or",
    "but",
    "the",
    "a",
    "to",
    "of",
    "with",
    "in",
    "on",
    "for",
    "that",
    "so",
    "because",
    "if",
    "when",
)
ENDPOINT_COMPLETE = "endpoint check: complete"
ENDPOINT_EXTENDED = "endpoint check: not complete: pause extended"
ENDPOINT_NO_ANSWER = "endpoint check: no answer in {seconds:g} s"
ENDPOINT_FAILED = "endpoint check: no answer: {reason}"

THINKING = "Thinking..."
LISTENING = "Go on: I'm listening."
HEARD = 'you: "{text}"'
FIRST_TOKEN = "first token after {seconds:.2f} s"
# The sentence that tells her who she is talking with, on a device (DK-10).
TALKING_WITH = "You are talking with {person}."
# Which voice an answer is spoken in, beside the time to her first word (MV-10).
VOICE = "voice: {voice}"
# One line when the server's voice failed and piper took the answer over (MV-15).
FELL_BACK = "voice: fell back to piper: {reason}"
# From the end of the owner's speech to the start of her first sentence (MO-12).
FIRST_WORD = "first word after {seconds:.2f} s"
OVER_BUDGET = "over budget: first word after {seconds:.1f} s (budget {budget:.1f} s)"
# What brought her, as the detail panel says it (MO-11).
REACHED_BY_COMMAND = "reached by the mother command"
REACHED_BY_FALL_THROUGH = "reached by fall-through"
ANSWERED_BY = "answered by the {kind} model{name}"
HANDOFF_CUE = "Asking the {agent} agent..."
TOO_MANY_ROUNDS = "the model asked for tools more than {rounds} times in one turn"
NO_TOOL = "error: there is no tool named {name}"
TOOL_FAILED = "error: {reason}"
TOOL_RAN = "tool {name}: {result}"
# What a Gemini request is told when the definition names tools: they are
# offered on the inference server's path only (TK-13), and she says so (KA-2).
TOOLS_UNAVAILABLE = (
    "Your tools are unavailable now. If the owner asks about the kitchen or a "
    "list, say in one line that you cannot reach it, and stop."
)
TOOLS_AWAY = "tools: unavailable on the gemini path"
ENDED = "Talk to you later."

# What each stage waits on, as `check progress` says it (EC-12).
WAITING_ON: Mapping[str, str] = {
    MODEL_LOCAL: "the home model",
    MODEL_GEMINI: "Gemini",
}
WAITING_TOOL = "a tool"
WAITING_OWNER = "you"

# How long the owner must have paused before what was heard is taken as the
# turn is `[timing] turn_quiet_seconds`: the listener transcribes speech a
# piece at a time.
# The tokens kept free of the context for the model's reply.
REPLY_MARGIN_TOKENS = 1024
# A token is about four characters of English; each message costs a few more.
CHARS_PER_TOKEN = 4
MESSAGE_TOKENS = 4

# How the answer's shape is put to the model, after the personality.
FORMAT = """\
Reply with one JSON object and nothing else:
{"summary": "...", "detail": ["...", "..."]}
The summary is read aloud: one to three short sentences in plain words.
The detail is a few short lines for a small text screen, or an empty list.
You may add "content": a list of things to show on a larger screen, each
{"kind": "text", "lines": ["..."]} or
{"kind": "table", "columns": ["..."], "rows": [["...", "..."]], "caption": "..."}.
"""
HANDOFF_FORMAT = """\
To hand the owner's request to one of the agents below, add
"handoff": {{"agent": "<name>", "query": "<the question that agent should get>"}}
and make the summary one short line saying that you are asking it.
The agents you can hand to:
{agents}
"""

# The end of a sentence: closing punctuation, then a space (plan choice 8).
_SENTENCE_END = re.compile(r"[.?!]+[\"')\]]*(?=\s)")
_SUMMARY_KEY = re.compile(r'"summary"\s*:\s*"')
_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}

# A tool the NUC runs for a model: its arguments in, its result as text out.
type ToolRunner = Callable[[Mapping[str, Any]], str]


def summary_so_far(raw: str) -> str:
    """The text of the `summary` string in a JSON answer that is still arriving.

    Plain text that is not a JSON object is its own summary. A JSON object
    whose summary has not started gives nothing yet.
    """
    stripped = raw.lstrip()
    if not stripped.startswith("{"):
        return "" if stripped.startswith("```") else raw
    found = _SUMMARY_KEY.search(raw)
    if found is None:
        return ""
    text: list[str] = []
    index = found.end()
    while index < len(raw):
        character = raw[index]
        if character == '"':
            break
        if character != "\\":
            text.append(character)
            index += 1
            continue
        if index + 1 >= len(raw):
            break
        escape = raw[index + 1]
        if escape == "u":
            digits = raw[index + 2 : index + 6]
            if len(digits) < 4:
                break
            try:
                text.append(chr(int(digits, 16)))
            except ValueError:
                text.append("?")
            index += 6
            continue
        text.append(_ESCAPES.get(escape, escape))
        index += 2
    return "".join(text)


class SummaryStream:
    """Cuts the summary of an answer that is still arriving into its sentences.

    A sentence that ends in a wake phrase is held back until the next one is
    cut, and the two are given out as one, so the scrub of the speech path
    sees a wake phrase and the reflex phrase that may follow it together
    (`autobot.reflexes.ends_with_wake`, edge control plane spec EC-15).
    """

    def __init__(self, wake_phrases: Sequence[str] = ()) -> None:
        self._raw = ""
        # How much of the summary has been cut into sentences.
        self._given = 0
        self._wake_phrases = tuple(wake_phrases)
        # The sentence held back because it ends in a wake phrase; empty when none is.
        self._held = ""

    @property
    def raw(self) -> str:
        """Everything the model has sent so far."""
        return self._raw

    def feed(self, text: str) -> list[str]:
        """Take the next piece; the sentences it completed, in order."""
        self._raw += text
        return self._cut(summary_so_far(self._raw), final=False)

    def finish(self, fallback: str = "") -> list[str]:
        """The stream has ended: what is left of the summary, as its last sentence.

        `fallback` is the summary as the whole answer was parsed, said when
        nothing of it could be read while it arrived (a fenced answer).
        """
        text = summary_so_far(self._raw)
        if not text.strip() and self._given == 0:
            text = fallback
        return self._cut(text, final=True)

    def _cut(self, text: str, *, final: bool) -> list[str]:
        sentences: list[str] = []
        while True:
            found = _SENTENCE_END.search(text, self._given)
            if found is None:
                break
            sentence = " ".join(text[self._given : found.end()].split())
            self._given = found.end()
            if sentence:
                self._give(sentence, sentences)
        if final:
            rest = " ".join(text[self._given :].split())
            self._given = len(text)
            last = " ".join(part for part in (self._held, rest) if part)
            self._held = ""
            if last:
                sentences.append(last)
        return sentences

    def _give(self, sentence: str, sentences: list[str]) -> None:
        """Give `sentence` out, joined to the one held back; or hold it back in turn."""
        if self._held:
            sentence = f"{self._held} {sentence}"
            self._held = ""
        if ends_with_wake(sentence, self._wake_phrases):
            self._held = sentence
            return
        sentences.append(sentence)


def likely_unfinished(text: str) -> bool:
    """Whether a turn ends in a way unlikely to be a sentence's end (TT-4).

    It ends in a comma, or in a word of `CONTINUATION_WORDS`, or without a
    `.`, `?` or `!`. A turn of one word is never checked: a yes or a no is
    its likely meaning.
    """
    said = text.strip()
    words = _words(said)
    if len(words) < 2:
        return False
    if said.endswith(","):
        return True
    if words[-1] in CONTINUATION_WORDS:
        return True
    return not said.rstrip("\"')]").endswith((".", "?", "!"))


# What a line of the turn-taking begins with: the lines an answer's detail keeps.
TURN_TAKING_PREFIXES = (
    "tone: ",
    "caught tone after",
    "over budget: caught",
    "endpoint check:",
)


def _turn_taking(lines: list[str]) -> list[str]:
    """The turn-taking lines written since the last answer was laid out."""
    last = max(
        (number for number, line in enumerate(lines) if line.startswith("voice: ")),
        default=-1,
    )
    return [line for line in lines[last + 1 :] if line.startswith(TURN_TAKING_PREFIXES)]


def phrase_of(config: Config, action: str) -> str:
    """The configured phrase of the reflex that runs `action`; empty when none does (TT-11)."""
    for reflex in config.reflexes:
        if reflex.action == action:
            return reflex.phrase
    return ""


@dataclass(frozen=True)
class _Fallback:
    """The chain has passed to Gemini: the frame plays the `fallback` tone (TT-13)."""


@dataclass
class _Check:
    """A semantic check under way: its worker, and when it was asked."""

    task: FunctionTask
    asked_at: float


@dataclass(frozen=True)
class _End:
    """The end of one answer, as the worker hands it to the frame."""

    choice: Choice
    final: ChatAnswer | None = None
    # Why the answer stopped part-way; empty when it did not.
    error: str = ""
    # Why the models before this one were passed over or failed.
    troubles: tuple[str, ...] = ()


def _close(answer: object) -> None:
    """Close a stream that is no longer read, so its request is closed too."""
    closer = getattr(answer, "close", None)
    if callable(closer):
        closer()


def response_schema(handoff_agents: Sequence[str]) -> dict[str, Any]:
    """The JSON schema of the core agent's answer: AG-4's two parts and a handoff (IS-20)."""
    properties: dict[str, Any] = {
        "summary": {"type": "string"},
        "detail": {"type": "array", "items": {"type": "string"}},
    }
    if handoff_agents:
        properties["handoff"] = {
            "type": "object",
            "properties": {
                "agent": {"type": "string", "enum": list(handoff_agents)},
                "query": {"type": "string"},
            },
            "required": ["agent", "query"],
        }
    return {
        "type": "object",
        "properties": properties,
        "required": ["summary", "detail"],
    }


def handoff_agents(config: Config) -> tuple[AgentConfig, ...]:
    """The closed list of the handoff: every agent whose model is `gemini` (IS-20)."""
    return tuple(
        agent
        for agent in config.agents
        if agent.model == MODEL_GEMINI and agent.name != AGENT_MOTHER
    )


def system_prompt(
    definition: AgentConfig, agents: Sequence[AgentConfig], person: str = ""
) -> str:
    """The personality, then the answer's shape and the agents it can hand to.

    `person` is who she is talking with, from the device the session is on
    (DK-10): one sentence after her personality. Empty, the owner at the
    NUC, adds nothing.
    """
    parts = [definition.prompt.rstrip()]
    if person.strip():
        parts.append(TALKING_WITH.format(person=" ".join(person.split())))
    parts += ["", FORMAT.rstrip()]
    if agents:
        listed = "\n".join(f"- {agent.name}: {agent.description}" for agent in agents)
        parts.append(HANDOFF_FORMAT.format(agents=listed).rstrip())
    return "\n".join(parts) + "\n"


def tools_of(definition: AgentConfig, config: Config) -> tuple[Tool, ...]:
    """The catalogue entries the definition names, as the request's schemas (IS-21, TK-4).

    In the definition's order. A name the catalogue no longer holds is left
    out: the loader refuses one, so this is a definition older than the file.
    """
    catalogue = {entry.name: entry for entry in config.tools}
    return tuple(
        Tool(
            name=tool.name,
            description=tool.description,
            parameters=tuple(
                Parameter(
                    name=slot.name,
                    type=slot.type,
                    values=slot.values,
                    required=slot.required,
                )
                for slot in tool.parameters
            ),
        )
        for tool in (catalogue[name] for name in definition.tools if name in catalogue)
    )


def estimate_tokens(text: str) -> int:
    """About how many tokens `text` is: its characters over four, rounded up."""
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def message_tokens(message: Message) -> int:
    calls = sum(
        estimate_tokens(call.name + json.dumps(call.arguments))
        for call in message.tool_calls
    )
    return MESSAGE_TOKENS + estimate_tokens(message.content) + calls


def trim(messages: Sequence[Message], budget: int) -> tuple[Message, ...]:
    """The newest of `messages` that fit `budget` tokens, starting at an owner's turn.

    The oldest turns are dropped first (IS-19). The last message is always
    kept, whatever its size: a turn is never answered with nothing.
    """
    kept = list(messages)
    while len(kept) > 1 and (
        sum(message_tokens(message) for message in kept) > budget
        or kept[0].role != ROLE_USER
    ):
        kept.pop(0)
    return tuple(kept)


def read_handoff(content: str, allowed: Sequence[str]) -> tuple[str, str] | None:
    """The agent and the query of an answer's `handoff`, when it names one of `allowed`."""
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return None
    handoff = data.get("handoff") if isinstance(data, dict) else None
    if not isinstance(handoff, dict):
        return None
    agent, query = handoff.get("agent"), handoff.get("query")
    if not isinstance(agent, str) or agent not in allowed:
        return None
    if not isinstance(query, str) or not query.strip():
        return None
    return agent, " ".join(query.split())


def _words(text: str) -> list[str]:
    """The words of `text`, lower-cased and without punctuation."""
    return re.findall(r"[a-z0-9']+", text.lower())


class Core:
    """One session with Mother: turns, each answered as it streams."""

    def __init__(self, launch: Launch) -> None:
        self._definition = launch.definition
        self._first = launch.transcript
        # The persona everything she says is spoken as (MO-7).
        self._persona = persona_of(launch.definition)
        # The command that asked for her by name; empty for a fall-through.
        self._command = launch.command
        # Who she is talking with, from the device's entry; empty for the owner (DK-10).
        self._person = launch.person
        # Whether she listens with no time limit, until the owner leaves her.
        self._stays = launch.definition.stays
        # From the end of the owner's speech to her first spoken word, for
        # the turn under way; None until she has spoken (MO-12).
        self.first_word_seconds: float | None = None
        self._speech_ended_at: float | None = None
        # The conversation so far, oldest first: kept here and nowhere else.
        self.messages: list[Message] = []
        self.stage: Stage = "thinking"
        # Seconds from the last request to its first token; None before one came.
        self.first_token_seconds: float | None = None
        self._done = False
        self._pieces: queue.SimpleQueue[Token | _End | _Fallback] = queue.SimpleQueue()
        self._task: FunctionTask | None = None
        self._stream = SummaryStream()
        self._end: _End | None = None
        self._asked_at = 0.0
        self._waiting: deque[Speaker] = deque()
        self._speaking: Speaker | None = None
        self._rounds = 0
        self._handoff: tuple[AgentConfig, str] | None = None
        # True once the handed-off answer has come and is being spoken.
        self._handed = False
        # The voice of the answer under way, chosen once: `SERVER` or `PIPER`.
        self.voice = PIPER
        # Why the server's voice gave this answer over to piper; empty when it did not.
        self._fell_back = ""
        # Whether the panel has been told which voice speaks this answer.
        self._voice_said = False
        # The sentences of the answer under way whose playback has ended.
        self._spoken: list[str] = []
        # The face's registry of requests in flight, kept from `start`.
        self._in_flight: InFlight | None = None
        self._turn: list[str] = []
        self._turn_at = 0.0
        self._listen_until = 0.0
        # Moved on by `cancel`: a worker of an older generation hands nothing on.
        self._generation = 0
        # True once `quiet` came during this answer: the rest is not spoken.
        self._quiet = False
        # The kind of the model the worker is asking, `local` or `gemini`:
        # written by the worker of the current generation, read by the frame.
        self._asking = ""
        # What this turn's tools produced to show, one item of a kind
        # (KA-16): code built it, and it stands before what the model chose.
        self._kept: list[Content] = []
        # The listening mode (TT-1): each turn starts in the face's standing one.
        self.mode = MODE_QUICK
        # The face, kept from `start`: the session verbs come without one.
        self._face: FaceContext | None = None
        # `compose` came during an answer: she composes once it has been said.
        self._compose_after = False
        # Quick mode: whether `hold` has given this turn its one more pause,
        # and whether the semantic check has extended it (TT-4, TT-8).
        self._held = False
        self._extended = False
        self._check: _Check | None = None
        # Composing: the session clock when something last happened, the
        # prompts given since the owner last spoke, whether one waits for
        # its answer, and whether the last line has been said (TT-7).
        self._quiet_since = 0.0
        self._prompts = 0
        self._prompted = False
        self._keep_said = False
        # Her own lines outside an answer: the opening line, "More?".
        self._lines: deque[Speaker] = deque()
        self._line: Speaker | None = None
        # The `caught` tones not yet timed: each with its stretch's end (TT-12).
        self._caught: list[tuple[Chime, float | None]] = []
        # Whether this answer's `fallback` tone has been played (TT-13).
        self._fallback_said = False

    @property
    def reactions(self) -> ReactionSet | None:
        return None

    @property
    def done(self) -> bool:
        return self._done

    @property
    def waiting_on(self) -> str:
        """What the stage waits on: the home model, Gemini, a tool or the owner (EC-12).

        Empty while the answer that has come is being spoken.
        """
        if self.stage == "thinking":
            return "" if self._end is not None else WAITING_ON.get(self._asking, "")
        if self.stage == "tools":
            return WAITING_TOOL
        if self.stage == "handoff":
            if self._handed or self._handoff is None:
                return ""
            return WAITING_ON.get(self._handoff[0].model, "")
        if self.stage in ("listening", "composing"):
            return WAITING_OWNER
        return ""

    @property
    def stretches(self) -> int:
        """How many stretches the turn being gathered holds (TT-2, TT-9)."""
        return len(self._turn)

    def start(self, face: FaceContext) -> None:
        self._face = face
        self._in_flight = face.in_flight
        reached = REACHED_BY_COMMAND if self._command else REACHED_BY_FALL_THROUGH
        if self._command and _words(self._first) == _words(self._command):
            # "Mother" said alone: she says nothing before she listens, and
            # the panel is the only sign (MO-14).
            face.detail.append(reached)
            self._listen(face, silent=True)
            return
        self._speech_ended_at = face.speech_ended_at
        self._user(face, self._first, reached)

    def tick(self, face: FaceContext) -> None:
        self._face = face
        if self._done:
            face.mode_header = ""
            return
        self._time_caught(face)
        self._tick_lines(face)
        self._tick(face)
        face.mode_header = "" if self._done else self._header()

    def _header(self) -> str:
        """What heads her view's column: the mode, while she listens (TT-2)."""
        if self.stage == "composing":
            return HEADER_COMPOSING.format(stretches=len(self._turn))
        if self.stage == "listening":
            return HEADER_LISTENING
        return ""

    def _tick(self, face: FaceContext) -> None:
        if self.stage == "thinking":
            self._answering(face)
        elif self.stage == "handoff":
            self._handing_off(face)
        elif self.stage == "tools":
            self._tools_ran(face)
        elif self.stage == "listening":
            self._listening(face)
        elif self.stage == "composing":
            self._composing(face)
        elif self.stage == "closing":
            self._closing(face)

    def cancel(self) -> None:
        """The owner said `cancel`: the session ends, and an answer on its way is dropped.

        So is a turn she was gathering: it is never sent and never joins
        the conversation (TT-9).
        """
        self._generation += 1
        self._task = None
        self._waiting.clear()
        self._speaking = None
        self._turn = []
        self._lines.clear()
        self._line = None
        self._check = None
        self._caught = []
        self._compose_after = False
        self.mode = MODE_QUICK
        if self._face is not None:
            self._face.mode_header = ""
        self._done = True

    def quiet(self) -> None:
        """The owner had her stop talking (EC-8, MV-13): the answer under way ends here.

        The chat stream and the speech request are closed, the sentences
        waiting and their audio are dropped, and nothing more of the answer
        is read, spoken or kept. On the next frame the sentences she had
        finished saying join the conversation as her turn, and she listens.
        Outside an answer nothing is in flight, and nothing changes.
        """
        for speaker in (self._speaking, *self._waiting):
            if isinstance(speaker, StreamSpeaker):
                speaker.abandon()
        self._waiting.clear()
        self._speaking = None
        # A line of her own is cut too; the turn she gathers is kept (TT-9).
        self._lines.clear()
        self._line = None
        if self.stage == "thinking" or (self.stage == "handoff" and self._handed):
            # A worker of this answer hands nothing more on.
            self._generation += 1
            if self._in_flight is not None:
                self._in_flight.close_all()
            self._quiet = True

    def _quieted(self, face: FaceContext) -> None:
        """After `quiet`: what she had said is her turn, and she listens (MV-13)."""
        self._task = None
        self._end = None
        self._handed = False
        self._handoff = None
        self._quiet = False
        if self._spoken:
            # One shape for every turn of hers: AG-4's two parts, the detail empty.
            said = json.dumps({"summary": " ".join(self._spoken), "detail": []})
            self.messages.append(Message(role=ROLE_ASSISTANT, content=said))
            self._spoken = []
        self._listen(face)

    # --- a turn ---------------------------------------------------------------------

    def _user(
        self, face: FaceContext, text: str, reached: str = "", *, composed: bool = False
    ) -> None:
        said = " ".join(text.split())
        if reached:
            face.detail.append(reached)
        face.detail.append(HEARD.format(text=said))
        if not composed and said_alone(said, face.config.words.compose) is not None:
            # A composing phrase said alone: it is not sent to any model (TT-5).
            self._enter_composing(face)
            return
        self.messages.append(Message(role=ROLE_USER, content=said))
        self._rounds = 0
        self._kept = []
        self.first_word_seconds = None
        # Her turn has left: the `taken` tone plays as the request goes (TT-17).
        face.chime(VERB_TAKEN)
        self._ask(face)

    def _current(self, generation: int) -> Callable[[], bool]:
        """Whether no cancel has come since `generation`; asked from a worker thread."""
        return lambda: self._generation == generation

    def request(self, config: Config) -> ChatRequest:
        """The next request: the conversation, trimmed to the context, as a stream."""
        agents = handoff_agents(config)
        system = system_prompt(self._definition, agents, self._person)
        schema = response_schema([agent.name for agent in agents])
        tools = tools_of(self._definition, config)
        fixed = (
            estimate_tokens(system)
            + estimate_tokens(json.dumps(schema))
            + sum(
                estimate_tokens(json.dumps(tool.to_json(), ensure_ascii=False))
                for tool in tools
            )
        )
        budget = config.server.llm_context - REPLY_MARGIN_TOKENS - fixed
        return ChatRequest(
            system=system,
            messages=trim(self.messages, budget),
            response_schema=schema,
            tools=tools,
            stream=True,
        )

    def _ask(self, face: FaceContext) -> None:
        definition, seams = self._definition, face.seams
        config, repo = face.config, face.repo
        request = self.request(config)
        pieces: queue.SimpleQueue[Token | _End | _Fallback] = queue.SimpleQueue()
        current = self._current(self._generation)
        own = definition.model

        def run() -> None:
            """Ask each model of the chain in turn; hand its tokens to the frame."""
            troubles: list[str] = []
            for choice in choices(definition, seams, config, repo):
                if not current():
                    return
                model = choice.model
                if model is None:
                    pieces.put(_End(choice, troubles=(*choice.passed, *troubles)))
                    return
                self._asking = choice.kind
                text: list[str] = []
                # Tools are offered on the inference server's path only: a
                # Gemini choice is asked without them (TK-13).
                asked = request
                if choice.kind == MODEL_GEMINI:
                    if own != MODEL_GEMINI:
                        # Her answer comes from her fallback (TT-13).
                        pieces.put(_Fallback())
                    asked = dataclasses.replace(request, tools=())
                    if request.tools:
                        # She is told, so that she says so and invents nothing (KA-2).
                        asked = dataclasses.replace(
                            asked, system=f"{request.system}{TOOLS_UNAVAILABLE}\n"
                        )
                try:
                    answer = model.chat(asked)
                    if not current():
                        _close(answer)
                        return
                    if isinstance(answer, ChatAnswer):
                        if answer.content:
                            pieces.put(Token(answer.content))
                        pieces.put(_End(choice, answer))
                        return
                    for token in answer:
                        if not current():
                            # Cancelled: the rest of the answer is not read.
                            _close(answer)
                            return
                        if token.final is not None:
                            pieces.put(_End(choice, token.final))
                            return
                        if token.text:
                            text.append(token.text)
                            pieces.put(token)
                    pieces.put(_End(choice, ChatAnswer("".join(text))))
                    return
                except Cancelled:
                    # The owner's cancel closed the request: nothing is asked again.
                    return
                except ModelError as error:
                    if not current():
                        return
                    if text:
                        # Part of the answer was spoken: it is not asked again.
                        pieces.put(_End(choice, error=str(error)))
                        return
                    # Nothing came: the next model of the chain is asked (IS-4).
                    troubles.append(str(error))

        self.stage = "thinking"
        self._quiet = False
        self._asking = ""
        self._spoken = []
        self._fell_back = ""
        self._voice_said = False
        self._fallback_said = False
        # The answer's voice, chosen once, from what the watcher last learned (MV-9).
        self.voice = choose_voice(face.config, seams.watch, self._persona)
        self._pieces = pieces
        self._stream = SummaryStream([wake.phrase for wake in face.config.wake_phrases])
        self._end = None
        self.first_token_seconds = None
        self._asked_at = face.clock()
        face.summary.add(THINKING)
        face.react("working")
        self._task = face.spawn(run)
        self._answering(face)

    def _answering(self, face: FaceContext) -> None:
        """Take what the model has sent since the last frame, and speak what is whole."""
        if self._quiet:
            self._quieted(face)
            return
        while self._end is None:
            try:
                piece = self._pieces.get_nowait()
            except queue.Empty:
                break
            if isinstance(piece, _Fallback):
                if not self._fallback_said:
                    # Once per answer, before her first sentence (TT-13).
                    self._fallback_said = True
                    face.chime(VERB_FALLBACK, why="gemini")
                continue
            if isinstance(piece, _End):
                self._end = piece
                self._ended(face, piece)
                break
            if self.first_token_seconds is None:
                self.first_token_seconds = face.clock() - self._asked_at
                face.detail.append(FIRST_TOKEN.format(seconds=self.first_token_seconds))
            self._queue(self._stream.feed(piece.text))
        if self._end is None:
            task = self._task
            result = task.poll() if task is not None else None
            if result is not None and not result.ok and self._pieces.empty():
                self._trouble(face, result.summary())
                return
        if not self._speak(face):
            return
        if self._end is not None:
            self._finished(face, self._end)

    def _queue(self, sentences: Sequence[str]) -> None:
        if self._quiet:
            return
        for sentence in sentences:
            if self.voice == SERVER:
                self._waiting.append(StreamSpeaker(sentence, persona=self._persona))
            else:
                self._waiting.append(Speaker(sentence, persona=self._persona))

    def _speak(self, face: FaceContext) -> bool:
        """Say the sentences that wait, one at a time; whether all have been said."""
        while True:
            if self._speaking is None:
                if not self._waiting:
                    return True
                self._speaking = self._waiting.popleft()
                self._speaking.start(face)
            speaking = self._speaking
            self._release(face, speaking)
            speaking.tick(face)
            self._first_word(face, speaking)
            if not speaking.done:
                return False
            if isinstance(speaking, StreamSpeaker) and speaking.fallback_reason:
                self._fall_back(face, speaking)
                continue
            if speaking.error:
                # Shown though not said: the render or the playback failed.
                face.summary.add(speaking.text)
                face.detail.append(f"voice: {speaking.error}")
            elif speaking.played_at is not None:
                self._spoken.append(speaking.text)
            self._speaking = None

    def _release(self, face: FaceContext, speaking: Speaker) -> None:
        """Send the next sentence's request, so that one is in flight at a time (MV-11).

        The speaking sentence's first; then, once its stream has ended, the
        next waiting one's, so that it is fetched while this one plays.
        """
        if not isinstance(speaking, StreamSpeaker):
            return
        if not speaking.requested:
            speaking.release_request(face)
            return
        if not speaking.stream_done or not self._waiting:
            return
        following = self._waiting[0]
        if isinstance(following, StreamSpeaker) and not following.requested:
            following.release_request(face)

    def _fall_back(self, face: FaceContext, struck: StreamSpeaker) -> None:
        """The server's voice failed: piper says this sentence whole, and the rest (MV-15)."""
        waiting = list(self._waiting)
        for speaker in waiting:
            if isinstance(speaker, StreamSpeaker):
                speaker.abandon()
        self._waiting = deque(
            Speaker(speaker.text, persona=self._persona) for speaker in waiting
        )
        self.voice = PIPER
        self._fell_back = struck.fallback_reason
        face.detail.append(FELL_BACK.format(reason=struck.fallback_reason))
        # The struck sentence is in the summary already: it is not shown twice.
        self._speaking = Speaker(struck.text, persona=self._persona, shown=True)
        self._speaking.start(face)

    def _first_word(self, face: FaceContext, speaker: Speaker) -> None:
        """Note when her first sentence of this turn began to play, and in which voice (MO-12, MV-10)."""
        if speaker.played_at is None:
            return
        if self.first_word_seconds is not None:
            return
        ended = self._speech_ended_at
        if ended is None:
            # Nothing says when the owner stopped speaking: nothing to count from.
            if not self._voice_said:
                self._voice_said = True
                face.detail.append(VOICE.format(voice=self.voice))
            return
        seconds = max(0.0, speaker.played_at - ended)
        self.first_word_seconds = seconds
        face.detail.append(FIRST_WORD.format(seconds=seconds))
        if not self._voice_said:
            self._voice_said = True
            face.detail.append(VOICE.format(voice=self.voice))
        budget = face.config.timing.first_word_budget_seconds
        if seconds > budget:
            # One line, as a slow reflex is one line: not an error.
            face.detail.append(OVER_BUDGET.format(seconds=seconds, budget=budget))

    def _ended(self, face: FaceContext, end: _End) -> None:
        """The stream is over: queue what is left of the summary, or the chain's line."""
        if end.final is not None and not end.final.tool_calls:
            parsed = parse_model_response(end.final.content)
            self._queue(self._stream.finish(parsed.summary))
        elif end.choice.kind == KIND_LINE:
            self._queue([end.choice.line])

    def _finished(self, face: FaceContext, end: _End) -> None:
        """Everything of the answer has been said: what the turn does next."""
        self._task = None
        if end.error:
            self._trouble(face, end.error)
            return
        if end.choice.kind == KIND_LINE:
            # Neither model could answer: the line was said, and the session ends.
            self._printed(face, Response(end.choice.line))
            for trouble in end.troubles:
                face.detail.append(f"x {trouble}")
            self._close(face)
            return
        final = end.final
        if end.choice.kind == KIND_NOTHING or final is None:
            reason = end.troubles[-1] if end.troubles else "no model can answer"
            self._trouble(face, reason)
            return
        if final.tool_calls:
            self.messages.append(
                Message(
                    role=ROLE_ASSISTANT,
                    content=final.content,
                    tool_calls=final.tool_calls,
                )
            )
            self._run_tools(face, final.tool_calls)
            return
        if not final.content.strip():
            self._trouble(face, "the language model gave no answer")
            return
        self.messages.append(Message(role=ROLE_ASSISTANT, content=final.content))
        self._show(face, parse_model_response(final.content), end.choice, final)
        allowed = handoff_agents(face.config)
        handoff = read_handoff(final.content, [agent.name for agent in allowed])
        if handoff is not None:
            name, query = handoff
            target = next(agent for agent in allowed if agent.name == name)
            self._begin_handoff(face, target, query)
            return
        self._listen(face)

    def _show(
        self, face: FaceContext, response: Response, choice: Choice, final: ChatAnswer
    ) -> None:
        """Lay the answer's detail out, with which model gave it and how fast."""
        face.last_summary = response.summary
        self._printed(face, response)
        taking = _turn_taking(list(face.detail.lines))
        face.detail.clear()
        for line in layout(response, face.detail.page, face.detail.cols):
            face.detail.append(line)
        # What her tools produced stands first, then what she chose to show.
        # It goes to the deck's projection; a screen of text draws each
        # table as one line (DK-30, KA-16).
        for item in self._kept:
            face.detail.append(item.line())
        for line in other_kinds(response):
            face.detail.append(line)
        if self._kept:
            own = tuple(
                item
                for item in response.projection()
                if item.kind != KIND_TEXT or item.lines
            )
            response = dataclasses.replace(response, content=(*self._kept, *own))
        face.show(response, self._definition)
        name = f" ({final.model})" if final.model else ""
        face.detail.append(ANSWERED_BY.format(kind=choice.kind, name=name))
        if choice.kind == MODEL_GEMINI and self._definition.tools:
            face.detail.append(TOOLS_AWAY)
        if self.first_token_seconds is not None:
            face.detail.append(FIRST_TOKEN.format(seconds=self.first_token_seconds))
        if self.first_word_seconds is not None:
            seconds = self.first_word_seconds
            face.detail.append(FIRST_WORD.format(seconds=seconds))
            budget = face.config.timing.first_word_budget_seconds
            if seconds > budget:
                face.detail.append(OVER_BUDGET.format(seconds=seconds, budget=budget))
        # Which voice spoke the answer, and why piper took it over if it did.
        face.detail.append(VOICE.format(voice=self.voice))
        # How this turn was taken: its tones and its check stay to be read (TT-22).
        for line in taking:
            face.detail.append(line)
        if self._fell_back:
            face.detail.append(FELL_BACK.format(reason=self._fell_back))

    def _printed(self, face: FaceContext, response: Response) -> None:
        """Give her view the answer's two parts: the narrative, and the content (MO-27).

        The narrative is what she speaks, the summary; the content is what
        she chose to show beside it, the detail. No structure is defined
        for the content yet: she composes it.
        """
        if response.summary.strip():
            face.narrative.append(response.summary)
        face.content[:] = list(response.detail)

    # --- tools (IS-21) ---------------------------------------------------------------

    def _run_tools(self, face: FaceContext, calls: Sequence[ToolCall]) -> None:
        self._rounds += 1
        limit = face.config.server.tool_rounds
        if self._rounds > limit:
            face.summary.trouble(TOO_MANY_ROUNDS.format(rounds=limit))
            face.react("trouble")
            self._listen(face)
            return
        tools = face.seams.tools
        current = self._current(self._generation)

        def run() -> list[Message]:
            results: list[Message] = []
            for call in calls:
                if not current():
                    # Cancelled: no further tool is run.
                    break
                tool = tools.get(call.name)
                if tool is None:
                    result = NO_TOOL.format(name=call.name)
                else:
                    try:
                        result = str(tool(call.arguments))
                    except Exception as error:  # noqa: BLE001
                        line = " ".join(str(error).split()) or type(error).__name__
                        result = TOOL_FAILED.format(reason=line)
                results.append(
                    Message(role=ROLE_TOOL, content=result, tool_call_id=call.id)
                )
            return results

        self.stage = "tools"
        face.react("working")
        self._task = face.spawn(run)
        self._tools_ran(face)

    def _tools_ran(self, face: FaceContext) -> None:
        task = self._task
        if task is None:
            return
        result = task.poll()
        if result is None:
            return
        self._task = None
        if not result.ok or not isinstance(task.value, list):
            self._trouble(face, result.summary() or "the tools could not be run")
            return
        calls = {call.id: call.name for call in self.messages[-1].tool_calls}
        for message in task.value:
            name = calls.get(message.tool_call_id, "?")
            face.detail.append(TOOL_RAN.format(name=name, result=message.content))
            self.messages.append(message)
            self._keep(face, name, message.content)
        # The results go back in the next request of the same turn.
        self._ask(face)

    def _keep(self, face: FaceContext, name: str, result: str) -> None:
        """Keep what a tool's result shows, in place of an older item of its kind."""
        build = face.seams.tool_content.get(name)
        if build is None:
            return
        try:
            item = build(result)
        except Exception:  # noqa: BLE001
            # A result that cannot be shown is still an answer to the model.
            return
        if item is None:
            return
        self._kept = [kept for kept in self._kept if kept.kind != item.kind]
        self._kept.append(item)

    # --- the handoff (IS-20) ----------------------------------------------------------

    def _begin_handoff(
        self, face: FaceContext, target: AgentConfig, query: str
    ) -> None:
        # The cue comes first: the owner sees at once that it is being asked.
        face.summary.add(HANDOFF_CUE.format(agent=target.name))
        face.react("working")
        self._handoff = (target, query)
        self._send_handoff(face)

    def _send_handoff(self, face: FaceContext) -> None:
        assert self._handoff is not None
        target, query = self._handoff
        seams, config, repo = face.seams, face.config, face.repo
        current = self._current(self._generation)

        def asking(model: Model) -> str:
            if not current():
                # Cancelled before this model was asked: none is.
                raise Cancelled("cancelled")
            return model.ask(target.prompt, query)

        def ask() -> Answered:
            # That agent's own chain, asked from the NUC (IS-20).
            return first_answer(target, seams, config, repo, asking)

        self.stage = "handoff"
        self._handed = False
        self._task = face.spawn(ask)
        self._handing_off(face)

    def _handing_off(self, face: FaceContext) -> None:
        if self._quiet:
            self._quieted(face)
            return
        if not self._handed:
            task = self._task
            if task is None:
                return
            result = task.poll()
            if result is None:
                return
            self._task = None
            answered = task.value if isinstance(task.value, Answered) else None
            target = self._handoff[0] if self._handoff is not None else None
            self._handoff = None
            if answered is not None and answered.text.strip():
                self.messages.append(
                    Message(role=ROLE_ASSISTANT, content=answered.text)
                )
                # The answer of the agent she handed to is hers to speak (MO-7).
                handed = parse_model_response(answered.text)
                self._printed(face, handed)
            elif answered is not None and answered.choice.kind == KIND_LINE:
                handed = Response(answered.choice.line)
            else:
                reason = (answered.trouble if answered else "") or result.summary()
                name = target.name if target is not None else "other"
                face.summary.trouble(
                    f"the {name} agent could not answer: {reason or 'no model'}"
                )
                face.react("trouble")
                self._listen(face)
                return
            # It is laid out as every answer is (AG-4), and spoken as her own
            # sentences are: cut, queued, and in the voice of this answer (MV-9).
            face.detail.clear()
            for line in layout(handed, face.detail.page, face.detail.cols):
                face.detail.append(line)
            face.last_summary = handed.summary
            wakes = [wake.phrase for wake in face.config.wake_phrases]
            self._spoken = []
            self._queue(SummaryStream(wakes).finish(handed.summary))
            self._handed = True
        if not self._speak(face):
            return
        self._handed = False
        self._listen(face)

    # --- the next turn (IS-19) ----------------------------------------------------------

    def _listen(self, face: FaceContext, silent: bool = False) -> None:
        """Wait for the owner's next turn: `core_listen_seconds` from now, or for good.

        `silent` leaves the "go on" line out: her session was opened by
        her name alone (MO-14). When the `compose` reflex came during the
        answer just said, she composes instead (TT-9).
        """
        if self._compose_after:
            self._compose_after = False
            face.heard.clear()
            self._enter_composing(face)
            return
        self.stage = "listening"
        self.mode = MODE_QUICK
        # What was heard while autobot thought and spoke is not a turn.
        face.heard.clear()
        self._turn = []
        self._held = False
        self._extended = False
        self._check = None
        if face.listening_mode == MODE_COMPOSING:
            # The standing mode is composing: she gathers, and says nothing
            # of it, since this is how she listens every time (TT-1, TT-2).
            self._enter_composing(face, announce=False)
            return
        listen = face.config.server.core_listen_seconds
        self._listen_until = face.session_clock() + listen
        if not silent:
            face.summary.add(LISTENING)
        face.react("listening")

    def _listening(self, face: FaceContext) -> None:
        now = face.session_clock()
        while face.heard:
            text = " ".join(face.heard.popleft().split())
            if text:
                self._gather(face, text, now)
                # More came: a check of what stood before is of no use now.
                self._check = None
        if self._turn:
            # The listener hears a sentence a piece at a time: wait for the pause.
            if now - self._turn_at < face.config.timing.turn_quiet_seconds:
                return
            if self._endpoint_checked(face):
                self._take(face)
            return
        if not self._stays and now >= self._listen_until:
            face.summary.add(ENDED)
            face.react("done")
            self.stage = "done"
            self._done = True

    def _gather(self, face: FaceContext, text: str, now: float) -> None:
        """One more stretch of the turn; its `caught` tone, where one plays (TT-13)."""
        self._turn.append(text)
        self._turn_at = now
        composing = self.mode == MODE_COMPOSING
        if not composing and not face.config.timing.quick_caught_tone:
            return
        chime = face.chime(VERB_CAUGHT, why=f"stretch {len(self._turn)}")
        if not chime.done:
            self._caught.append((chime, face.speech_ended_at))

    def _time_caught(self, face: FaceContext) -> None:
        """Say how long after its stretch each `caught` tone began (TT-12)."""
        waiting: list[tuple[Chime, float | None]] = []
        for chime, ended in self._caught:
            if chime.played_at is None:
                if not chime.done:
                    waiting.append((chime, ended))
                continue
            if ended is None:
                continue
            seconds = max(0.0, chime.played_at - ended)
            face.detail.append(CAUGHT_AFTER.format(seconds=seconds))
            if seconds > CAUGHT_BUDGET_SECONDS:
                # One line, as a slow reflex is one line: not an error.
                face.detail.append(
                    CAUGHT_OVER.format(seconds=seconds, budget=CAUGHT_BUDGET_SECONDS)
                )
        self._caught = waiting

    def _take(self, face: FaceContext) -> None:
        """The gathered turn is the owner's turn now: joined, and sent (TT-6)."""
        composed = self.mode == MODE_COMPOSING
        stretches = len(self._turn)
        said, self._turn = " ".join(self._turn), []
        self._check = None
        # A later turn is counted from the end of the owner's turn (MO-12).
        self._speech_ended_at = face.speech_ended_at
        if composed:
            # Her next turn starts in the standing mode again (TT-1).
            self.mode = MODE_QUICK
            self._lines.clear()
            face.detail.append(
                MODE_AGAIN.format(mode=face.listening_mode, stretches=stretches)
            )
        self._user(face, said, composed=composed)

    # --- the semantic check (TT-4) -----------------------------------------------------

    def _endpoint_checked(self, face: FaceContext) -> bool:
        """Whether the turn may be taken now: the pause has passed.

        False while the home model is being asked whether the turn reads as
        complete, and when its "no" has just extended the pause.
        """
        check = self._check
        timing = face.config.timing
        if check is None:
            if self._extended or not self._may_check(face):
                return True
            self._check = self._ask_endpoint(face, " ".join(self._turn))
            if self._check is None:
                return True
            check = self._check
        result = check.task.poll()
        if result is None:
            if face.clock() - check.asked_at < timing.endpoint_check_seconds:
                return False
            # Too slow to be worth the wait: the request is closed (TT-4).
            self._check = None
            face.in_flight.close_all()
            face.detail.append(
                ENDPOINT_NO_ANSWER.format(seconds=timing.endpoint_check_seconds)
            )
            return True
        self._check = None
        answer = check.task.value if result.ok else None
        if not isinstance(answer, str):
            reason = result.summary() or "no answer"
            face.detail.append(ENDPOINT_FAILED.format(reason=reason))
            return True
        if _words(answer)[:1] == ["no"]:
            # One more pause, once: then the turn is taken whatever it says.
            self._extended = True
            self._turn_at += timing.turn_quiet_seconds
            face.detail.append(ENDPOINT_EXTENDED)
            return face.session_clock() - self._turn_at >= timing.turn_quiet_seconds
        face.detail.append(ENDPOINT_COMPLETE)
        return True

    def _may_check(self, face: FaceContext) -> bool:
        """Whether the semantic check runs for the turn as it stands (TT-4)."""
        config = face.config
        if not config.timing.endpoint_check or not config.server.stt_enabled:
            return False
        if self.mode != MODE_QUICK:
            return False
        watch = face.seams.watch
        if watch is None or not watch.ready("chat"):
            return False
        said = " ".join(self._turn)
        if said_alone(said, config.words.compose) is not None:
            # A composing phrase is no request: it is hers to act on (TT-5).
            return False
        return likely_unfinished(said)

    def _ask_endpoint(self, face: FaceContext, said: str) -> _Check | None:
        """Ask the home model whether `said` reads as complete: text, and one message."""
        make = face.seams.models.get(MODEL_LOCAL)
        if make is None:
            return None
        config, repo = face.config, face.repo
        request = ChatRequest(
            system=ENDPOINT_PROMPT,
            messages=(Message(role=ROLE_USER, content=said),),
            stream=False,
        )

        def run() -> str:
            answer = make(config, repo).chat(request)
            if isinstance(answer, ChatAnswer):
                return answer.content
            return "".join(token.text for token in answer)

        return _Check(face.spawn(run), face.clock())

    # --- composing (TT-5, TT-6, TT-7) --------------------------------------------------

    def _enter_composing(self, face: FaceContext, *, announce: bool = True) -> None:
        """Start composing: one line in her voice, and no tone (TT-2, TT-5).

        Without `announce` she says nothing: composing is the standing mode,
        and the header and the `caught` tones are what say so.
        """
        self.mode = MODE_COMPOSING
        self.stage = "composing"
        self._turn = []
        self._check = None
        self._prompts = 0
        self._prompted = False
        self._keep_said = False
        self._quiet_since = face.session_clock()
        if not announce:
            face.detail.append(COMPOSING_STANDING)
            face.react("listening")
            return
        face.detail.append(COMPOSING_BEGAN)
        config = face.config
        submit = phrase_of(config, REFLEX_SUBMIT)
        if submit:
            line = OPENING_LINE.format(wake=self._wake(config), submit=submit)
        else:
            line = OPENING_LINE_ALONE
            face.detail.append(NOT_CONFIGURED.format(action=REFLEX_SUBMIT))
        self._say_line(face, line)
        face.react("listening")

    @staticmethod
    def _wake(config: Config) -> str:
        return config.wake_phrases[0].phrase

    def _keep_line(self, face: FaceContext) -> str:
        """What she says after the last prompt: how to send the turn, or leave (TT-7, TT-11)."""
        config = face.config
        wake = self._wake(config)
        cancel = phrase_of(config, REFLEX_CANCEL) or next(
            iter(config.words.actions), "cancel"
        )
        submit = phrase_of(config, REFLEX_SUBMIT)
        if not submit:
            face.detail.append(NOT_CONFIGURED.format(action=REFLEX_SUBMIT))
            return KEEP_LINE_ALONE.format(wake=wake, cancel=cancel)
        return KEEP_LINE.format(wake=wake, submit=submit, cancel=cancel)

    def _say_line(self, face: FaceContext, text: str) -> None:
        """Queue one line of her own, in her voice, outside an answer."""
        self._lines.append(Speaker(text, persona=self._persona))
        self._tick_lines(face)

    def _tick_lines(self, face: FaceContext) -> None:
        """Say her own lines, one at a time."""
        while True:
            if self._line is None:
                if not self._lines:
                    return
                self._line = self._lines.popleft()
                self._line.start(face)
            line = self._line
            line.tick(face)
            if not line.done:
                return
            if line.error:
                face.detail.append(f"voice: {line.error}")
            self._line = None

    def _composing(self, face: FaceContext) -> None:
        """One frame of composing: gather, and prompt after a long silence."""
        now = face.session_clock()
        words = face.config.words
        while face.heard:
            text = " ".join(face.heard.popleft().split())
            if not text:
                continue
            prompted = self._prompted
            # The owner spoke: the prompts start over (TT-7).
            self._prompted = False
            self._keep_said = False
            self._prompts = 0
            self._quiet_since = now
            if prompted and said_alone(text, words.yes) is not None:
                # More is coming: the yes itself is not part of the turn.
                face.detail.append(ANSWERED_YES.format(text=text))
                continue
            if prompted and said_alone(text, words.no) is not None:
                face.detail.append(ANSWERED_NO.format(text=text))
                self._submit_composed(face)
                return
            self._gather(face, text, now)
        if self._line is not None or self._lines:
            # She is speaking: the silence is counted from her last word.
            self._quiet_since = now
            return
        timing = face.config.timing
        if now - self._quiet_since < timing.compose_prompt_seconds:
            return
        if self._prompts < timing.compose_prompts:
            self._prompts += 1
            self._prompted = True
            self._quiet_since = now
            face.chime(VERB_WAITING, why=f"prompt {self._prompts}")
            self._say_line(face, MORE_LINE)
        elif not self._keep_said:
            # After the last prompt: one line, then she waits quietly.
            self._keep_said = True
            self._say_line(face, self._keep_line(face))

    def _submit_composed(self, face: FaceContext) -> None:
        """Take the composed turn; with nothing gathered she says so and goes on (TT-6)."""
        if not self._turn:
            self._quiet_since = face.session_clock()
            self._say_line(face, NOTHING_YET_LINE)
            return
        self._take(face)

    # --- the session verbs (TT-8) -------------------------------------------------------

    def submit(self) -> bool:
        """Take the turn now; whether there was a turn to take, or she was composing."""
        face = self._face
        if face is None or self._done:
            return False
        if self.stage == "composing":
            self._submit_composed(face)
            return True
        if self.stage == "listening" and self._turn:
            self._take(face)
            return True
        return False

    def hold(self) -> bool:
        """Keep listening: one more pause in quick mode, once; the prompt's timer in composing."""
        face = self._face
        if face is None or self._done:
            return False
        if self.stage == "composing":
            self._prompted = False
            self._quiet_since = face.session_clock()
            face.detail.append(HELD)
            return True
        if self.stage == "listening" and self._turn and not self._held:
            self._held = True
            self._check = None
            self._turn_at = face.session_clock()
            face.detail.append(HELD)
            return True
        return False

    def drop_last(self) -> bool:
        """Drop the last stretch gathered; False with nothing gathered (TT-8)."""
        face = self._face
        if face is None or self._done or not self._turn:
            return False
        if self.stage not in ("listening", "composing"):
            return False
        self._turn.pop()
        self._check = None
        now = face.session_clock()
        self._turn_at = now
        self._quiet_since = now
        face.detail.append(DROPPED.format(left=len(self._turn)))
        # The same note backwards: a stretch went out (TT-13).
        face.chime(VERB_CAUGHT, reverse=True, why="dropped")
        return True

    def read_back(self, face: FaceContext) -> Speaker | bool:
        """Say the gathered turn, joined as it would be sent, and go on gathering."""
        if self._done:
            return False
        self._face = face
        text = " ".join(self._turn) or READ_BACK_NOTHING
        self._quiet_since = face.session_clock()
        return face.aside(text, persona=self._persona)

    def compose(self, face: FaceContext) -> bool:
        """Enter composing: at once when she listens, else after the answer under way (TT-9)."""
        if self._done or self.stage in ("closing", "done"):
            return False
        self._face = face
        if self.mode == MODE_COMPOSING:
            # Already composing: nothing happens and nothing is said (TT-5).
            return True
        if self.stage == "listening":
            face.heard.clear()
            self._enter_composing(face)
        else:
            self._compose_after = True
        return True

    def quick(self, face: FaceContext) -> bool:
        """Back to quick: what she has gathered is taken after the next pause (TT-8).

        During an answer a `compose` that waited for its end is forgotten;
        her next turn starts in the standing mode, which the reflex has set.
        """
        if self._done or self.stage in ("closing", "done"):
            return False
        self._face = face
        self._compose_after = False
        if self.mode != MODE_COMPOSING:
            # Already quick: nothing happens and nothing is said.
            return True
        self.mode = MODE_QUICK
        self.stage = "listening"
        # "More?" still queued is not asked; the gathered stretches stay.
        self._lines.clear()
        self._held = False
        self._extended = False
        self._check = None
        now = face.session_clock()
        self._turn_at = now
        self._listen_until = now + face.config.server.core_listen_seconds
        face.detail.append(QUICK_AGAIN)
        return True

    # --- the end ---------------------------------------------------------------------------

    def _close(self, face: FaceContext) -> None:
        self.stage = "closing"
        self._closing(face)

    def _closing(self, face: FaceContext) -> None:
        if not self._speak(face):
            return
        face.react("done")
        self.stage = "done"
        self._done = True

    def _trouble(self, face: FaceContext, reason: str) -> None:
        self._task = None
        self._waiting.clear()
        self._speaking = None
        self.stage = "done"
        face.summary.trouble(reason)
        face.detail.append(f"x {reason}")
        face.react("trouble")
        face.release()
        self._done = True
