"""Mother, the core agent, on the local language model (IS-19, IS-20, IS-21, MO-1). No drawing.

Mother is the part of autobot the owner talks with: Tier 2. autobot himself,
Tier 1, is the wake word, the reflexes, the commands and every confirmation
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
spoken line, and the answer of an agent she handed to. What is control
stays autobot's: a confirmation asked during her handoff goes through
`FaceContext.confirm`, and is spoken as `reflex`.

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
   as the router's and every confirmation's are (EC-9).

**Her voice, on the server.** With `[server] tts_enabled` on and the
server's `tts` job ready, an answer's sentences are sent to the server to be
spoken, one request in flight at a time, the next fetched while the one
before plays (`autobot.agents.server_voice`, MV-9, MV-11). The choice is
made once for an answer, and the detail panel says `voice: server` or
`voice: piper` beside the time to her first word (MV-10). A sentence the
server cannot say is said whole by piper, and so is the rest of the answer,
with one line saying why (MV-15).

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

import json
import queue
import re
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from autobot.agents.base import Launch
from autobot.agents.confirm import Confirmation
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
    Response,
    layout,
    other_kinds,
    parse_model_response,
)
from autobot.agents.server_voice import PIPER, SERVER, StreamSpeaker, choose_voice
from autobot.agents.speech import Speaker
from autobot.config import AGENT_MOTHER, MODEL_GEMINI, MODEL_LOCAL, AgentConfig, Config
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
from autobot.tui.face import FaceContext
from autobot.tui.face_reactions import ReactionSet
from autobot.tui.runner import FunctionTask

type Stage = Literal[
    "thinking", "confirming", "handoff", "tools", "listening", "closing", "done"
]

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
NOT_CONFIRMED = "Okay: I did not ask the {agent} agent."
TOO_MANY_ROUNDS = "the model asked for tools more than {rounds} times in one turn"
NO_TOOL = "error: there is no tool named {name}"
TOOL_FAILED = "error: {reason}"
TOOL_RAN = "tool {name}: {result}"
ENDED = "Talk to you later."

# What each stage waits on, as `check progress` says it (EC-12).
WAITING_ON: Mapping[str, str] = {
    MODEL_LOCAL: "the home model",
    MODEL_GEMINI: "Gemini",
}
WAITING_TOOL = "a tool"
WAITING_ANSWER = "your answer"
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


def tools_of(definition: AgentConfig) -> tuple[Tool, ...]:
    """The definition's tools as the schemas the chat request carries (IS-21)."""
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
        for tool in definition.tools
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
        self._pieces: queue.SimpleQueue[Token | _End] = queue.SimpleQueue()
        self._task: FunctionTask | None = None
        self._stream = SummaryStream()
        self._end: _End | None = None
        self._asked_at = 0.0
        self._waiting: deque[Speaker] = deque()
        self._speaking: Speaker | None = None
        self._rounds = 0
        self._confirmation: Confirmation | None = None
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
        if self.stage == "confirming":
            return WAITING_ANSWER
        if self.stage == "handoff":
            if self._handed or self._handoff is None:
                return ""
            return WAITING_ON.get(self._handoff[0].model, "")
        if self.stage == "listening":
            return WAITING_OWNER
        return ""

    def start(self, face: FaceContext) -> None:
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
        if self._done:
            return
        if self.stage == "thinking":
            self._answering(face)
        elif self.stage == "confirming":
            self._confirming(face)
        elif self.stage == "handoff":
            self._handing_off(face)
        elif self.stage == "tools":
            self._tools_ran(face)
        elif self.stage == "listening":
            self._listening(face)
        elif self.stage == "closing":
            self._closing(face)

    def cancel(self) -> None:
        """The owner said `cancel`: the session ends, and an answer on its way is dropped."""
        self._generation += 1
        self._task = None
        self._waiting.clear()
        self._speaking = None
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

    def _user(self, face: FaceContext, text: str, reached: str = "") -> None:
        said = " ".join(text.split())
        self.messages.append(Message(role=ROLE_USER, content=said))
        self._rounds = 0
        self.first_word_seconds = None
        if reached:
            face.detail.append(reached)
        face.detail.append(HEARD.format(text=said))
        self._ask(face)

    def _current(self, generation: int) -> Callable[[], bool]:
        """Whether no cancel has come since `generation`; asked from a worker thread."""
        return lambda: self._generation == generation

    def request(self, config: Config) -> ChatRequest:
        """The next request: the conversation, trimmed to the context, as a stream."""
        agents = handoff_agents(config)
        system = system_prompt(self._definition, agents, self._person)
        schema = response_schema([agent.name for agent in agents])
        tools = tools_of(self._definition)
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
        pieces: queue.SimpleQueue[Token | _End] = queue.SimpleQueue()
        current = self._current(self._generation)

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
                try:
                    answer = model.chat(request)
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
        face.detail.clear()
        for line in layout(response, face.detail.page, face.detail.cols):
            face.detail.append(line)
        # What she chose to show goes to the deck's projection; a screen of
        # text draws each table as one line (DK-30).
        for line in other_kinds(response):
            face.detail.append(line)
        face.show(response, self._definition)
        name = f" ({final.model})" if final.model else ""
        face.detail.append(ANSWERED_BY.format(kind=choice.kind, name=name))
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
        # The results go back in the next request of the same turn.
        self._ask(face)

    # --- the handoff (IS-20) ----------------------------------------------------------

    def _begin_handoff(
        self, face: FaceContext, target: AgentConfig, query: str
    ) -> None:
        # The cue comes first: the owner sees at once that it is being asked.
        face.summary.add(HANDOFF_CUE.format(agent=target.name))
        face.react("working")
        self._handoff = (target, query)
        if target.confirm_request:
            self.stage = "confirming"
            self._confirmation = face.confirm(target.confirm_request_question)
            self._confirming(face)
            return
        self._send_handoff(face)

    def _confirming(self, face: FaceContext) -> None:
        confirmation = self._confirmation
        assert confirmation is not None and self._handoff is not None
        confirmation.tick(face)
        if not confirmation.done:
            return
        self._confirmation = None
        if confirmation.outcome == "yes":
            face.react("working")
            self._send_handoff(face)
            return
        target, _query = self._handoff
        self._handoff = None
        face.summary.add(NOT_CONFIRMED.format(agent=target.name))
        self._listen(face)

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
        her name alone (MO-14).
        """
        self.stage = "listening"
        # What was heard while autobot thought and spoke is not a turn.
        face.heard.clear()
        self._turn = []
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
                self._turn.append(text)
                self._turn_at = now
        if self._turn:
            # The listener hears a sentence a piece at a time: wait for the pause.
            if now - self._turn_at >= face.config.timing.turn_quiet_seconds:
                said, self._turn = " ".join(self._turn), []
                # A later turn is counted from the end of the owner's turn (MO-12).
                self._speech_ended_at = face.speech_ended_at
                self._user(face, said)
            return
        if not self._stays and now >= self._listen_until:
            face.summary.add(ENDED)
            face.react("done")
            self.stage = "done"
            self._done = True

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
