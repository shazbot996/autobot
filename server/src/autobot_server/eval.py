"""`make server-eval`: measure a language model, on `GAMEON1`, against the real runtime (IS-26).

    python -m autobot_server.eval [--model NAME | --profile NAME] [--stt | --no-stt]

The tests of the server run on fakes and can say nothing of a real model's
accuracy or speed. This command can: it is how the language model of IS-10
is chosen. It runs on `GAMEON1` only, against the runtime at `[server]
runtime_url`, for the model named by `--model` (`MODEL=` of the make
target), or `[server] llm_model` when none is named. The runtime must
already have the model: nothing is pulled.

`--profile` (`PROFILE=` of the make target) measures a profile of
`[[server.profiles]]` instead, the candidate, the installed one or any
other (IC-18): its model and context, its route prompt and its two
samplings, and its speech-to-text settings. `--model` measures `[server]`'s
own settings with that tag, as it always did.

It measures:

- **Route accuracy**, on the committed, labelled set of typed utterances in
  `server/eval/utterances.jsonl`. Each is one thing the owner might say,
  typed, with the agent, the mode and the parameters it should route to, or
  `none`. They are text only: no audio and nothing of the owner's voice
  (TS-5). Each goes through `autobot_server.route` as a request does, with
  the closed list of agents of the contract's example.
- **JSON validity**: whether each answer is the schema's shape and names an
  agent on the list.
- **Latency**: of each route answer, and, for the contract's chat example
  streamed through `autobot_server.chat`, to the first token and to the
  full answer.
- **Tool calls** (TK-16), on the committed, labelled set of typed
  conversations in `server/eval/tool_calls.jsonl`. Each is a conversation
  with the tools offered, labelled with the tool call that should follow, or
  with `none`. A label's `also` lists other calls that count as right too,
  where a second answer does no harm. A tool's result, where a conversation has one, is written into
  the set: the server runs no tool, here either (IS-21). Each goes through
  `autobot_server.chat` as a request does, under `TOOL_CALL_SYSTEM`, and the
  report's `tool_calls` part holds how often the right tool was called, or
  none, how often a call's arguments fit the tool's parameters, and how long
  each answer took. No budget is held against it: there is none yet (TK-6).

- **Speech-to-text**, for a profile, or when `--stt` asks for it: each
  committed speech fixture of `tests/fixtures/audio/` listed in
  `server/eval/fixtures.jsonl` is transcribed with the profile's
  settings and compared with the text it was synthesised from, as a
  word error rate, and timed. The fixtures are synthesised, not the
  owner's voice (TS-5). `--no-stt` skips it. The speech model is loaded
  here, beside the server's own.

and says whether each stays within the latency budget of IS-4: a routed
command within 1.5 s, a streamed chat reply starting within 2.0 s.

The report is written to `run/server-eval-<model>.json`, or
`run/server-eval-<profile>.json` for a profile, with the settings it
measured in it, and summarised on the terminal. `favoured` picks among
reports as IS-26 does: of those within both budgets, the best on agent,
mode and parameters, then on JSON validity; the speech figures are beside
it for the owner to weigh, and are not part of that choice. The candidate with the best route accuracy and JSON validity
that stays within the budget is the one to write to `[server] llm_model`,
which the owner does himself.

For a profile that names a voice, Mother's voice is measured too (MV-8): each
committed sentence of `server/eval/sentences.jsonl`, text only, is spoken
with the card otherwise idle and again while a chat streams, and the report's
`tts` part holds the time to the first audio and the real-time factor of
both, with MV-7's budgets, 0.3 s and 0.25, held against the 95th percentile
under load. Each other voice the engine offers is spoken once, the preview
line, for its time to first audio. The audio is counted and dropped. These
figures are beside the criterion, as the speech-to-text ones are.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import statistics
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from autobot_server.chat import chat_request
from autobot_server.config import (
    ServerConfigError,
    ServerSettings,
    load_settings,
    resolve_checkout_path,
)
from autobot_server.contract import (
    NO_AGENT,
    ROLE_USER,
    ChatRequest,
    ContractError,
    Message,
    ParameterValue,
    RouteAgent,
    RouteRequest,
    SttRequest,
    Tool,
    contract_dir,
)
from autobot_server.hostcheck import WrongHostError, require_server_host
from autobot_server.job import NotReady, one_line
from autobot_server.ollama import Ollama
from autobot_server.profiles import Profile, SttOptions, find, first_profile
from autobot_server.route import ROUTE_SYSTEM, read_answer, route_request
from autobot_server.runtime import WARM_UP_PROMPT, Answer, Runtime, fits, whole
from autobot_server.stt import (
    SpeechLoader,
    SpeechModel,
    Whisper,
    WhisperJob,
    decode_wav,
)
from autobot_server.stt import Utterance as Speech
from autobot_server.tts import PREVIEW_LINE, KokoroEngine, TtsEngine
from autobot_server.tts import Utterance as Sentence

UTTERANCES = Path("server/eval/utterances.jsonl")
# The committed speech fixtures and the text each was synthesised from.
FIXTURES = Path("server/eval/fixtures.jsonl")
FIXTURE_AUDIO = Path("tests/fixtures/audio")
# The committed sentences Mother's voice is measured on: text only, never a
# recording (MV-24).
SENTENCES = Path("server/eval/sentences.jsonl")
SENTENCE_CHARS = 120
# The committed, labelled conversations the tool calls are measured on (TK-16).
TOOL_CALLS = Path("server/eval/tool_calls.jsonl")
# What a case is labelled with when no tool should be called.
NO_TOOL = "none"
# What a planning turn's chained cases are grouped under (KA-18).
PLAN_GROUP = "plan-week"
# An argument's label that stands for any text that is not blank, as a
# rationale is: `{"nonempty": true}`.
NONEMPTY = {"nonempty": True}
# The system prompt every case is asked under: the lists workflow of TK-13
# and the kitchen's of KA-11 and KA-12, in few words. The cases are labelled
# against these words.
TOOL_CALL_SYSTEM = """\
You are Mother, the voice of the house. You talk with the owner out loud, one
turn at a time. Keep each reply short and plain.
You keep the owner's lists with the tools you are given:
- When the owner asks you to keep or manage a list without naming one, ask
  which list. Call no tool.
- Before you act on a list, call list_lists, unless its result is already in
  the conversation.
- A name that matches an existing list is managed: add_item, remove_item or
  read_list, with the list's name as list_lists gave it.
- A name that matches no existing list is created with create_list.
- When the name is close to an existing one but not the same, or you cannot
  tell, ask before you act. Call no tool.
- When the owner asks which lists there are, call list_lists.
You plan the household's dinners and keep its pantry with the kitchen tools:
- What is for dinner, or what the week is: call explain_plan.
- The pantry: set_pantry_level records a level, pantry_query answers one.
  Add something to the shopping list with add_extra_item.
- A night out, or any one night: call set_slot. Never move a locked night.
- To plan a week: call get_week_context once; then propose_alternatives for
  an open cook night; then set_slot with a candidate, kind cook and a
  one-line rationale; then explain_plan once.
- When a tool refuses a recipe, call set_slot with the next candidate.
- When a tool is not sure which ingredient was meant, ask the owner which.
  Call no tool, and never pick one yourself.
Call one tool at a time. Call no tool for anything that is not about a list
or the kitchen.
"""
# The arguments that name a list, compared as list names are (TK-8); every
# other argument is compared as an item is.
LIST_NAME_ARGUMENTS = ("list", "name")
REPORT_DIR = Path("run")
REPORT_NAME = "server-eval-{model}.json"

# The latency budget of IS-4, in seconds, measured here at the server.
ROUTE_BUDGET_SECONDS = 1.5
CHAT_FIRST_TOKEN_BUDGET_SECONDS = 2.0
# How many times the chat example is asked.
CHAT_RUNS = 5
# MV-7's two latency conditions for a voice, measured while a chat streams:
# the time to the first audio, and how long the audio takes to make as a
# share of how long it plays (the real-time factor).
TTS_FIRST_AUDIO_BUDGET_SECONDS = 0.3
TTS_REAL_TIME_FACTOR_BUDGET = 0.25
# 16-bit PCM: two bytes a sample.
TTS_SAMPLE_WIDTH = 2
# How long the evaluation waits for the chat that loaded the card to end.
CHAT_LOAD_JOIN_SECONDS = 60.0


class EvalError(Exception):
    """The evaluation cannot be run. The message is one line."""


@dataclass(frozen=True)
class Utterance:
    """One labelled, typed utterance: what was said, and where it should go."""

    text: str
    agent: str
    mode: str = ""
    parameters: dict[str, ParameterValue] = field(default_factory=dict)


@dataclass(frozen=True)
class RouteResult:
    """One utterance's answer, scored."""

    text: str
    expected: str
    # What the model answered; empty when its answer was not valid.
    agent: str
    mode: str
    parameters: dict[str, ParameterValue]
    valid: bool
    agent_right: bool
    mode_right: bool
    parameters_right: bool
    seconds: float
    # Why the answer was not valid; empty when it was.
    error: str = ""

    @property
    def right(self) -> bool:
        """Whether the agent, the mode and the parameters are all as labelled."""
        return self.agent_right and self.mode_right and self.parameters_right


@dataclass(frozen=True)
class ChatResult:
    """One streamed chat answer, timed."""

    first_token_seconds: float
    total_seconds: float
    completion_tokens: int
    valid: bool


@dataclass(frozen=True)
class Fixture:
    """One committed speech fixture: its file, and the text it was synthesised from."""

    file: str
    text: str


@dataclass(frozen=True)
class SttResult:
    """One fixture's transcript, scored against its text."""

    file: str
    text: str
    heard: str
    # Words of the text the transcript got wrong: Levenshtein, over words.
    word_errors: int
    words: int
    seconds: float
    # Why there is no transcript; empty when there is one.
    error: str = ""


@dataclass(frozen=True)
class TtsResult:
    """One sentence spoken by the engine, and what it took."""

    text: str
    voice: str
    # From the request to the first chunk of audio.
    first_audio_seconds: float
    # How long the sentence took to make, and how long its audio plays.
    seconds: float
    audio_seconds: float
    # Why the engine failed, in one line; empty when it did not.
    error: str = ""

    @property
    def real_time_factor(self) -> float:
        """The time to make the audio as a share of the time it plays; 0 with none."""
        return self.seconds / self.audio_seconds if self.audio_seconds else 0.0


@dataclass(frozen=True)
class ToolCase:
    """One labelled, typed conversation: the tools offered, and the call that should follow."""

    messages: tuple[Message, ...]
    tools: tuple[Tool, ...]
    # The tool that should be called next, or `NO_TOOL`.
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    # Other calls that also count as right: each a tool, or `NO_TOOL`, and its
    # arguments. A case has them where a second answer does no harm, as when
    # the model acts on the named list without looking the lists up first.
    also: tuple[tuple[str, dict[str, Any]], ...] = ()
    # The chain the case is a step of, as the planning turn's cases are
    # (`PLAN_GROUP`); empty for a case that stands alone.
    group: str = ""

    @property
    def accepted(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """Every call that counts as right: the labelled one first."""
        return ((self.tool, self.arguments), *self.also)

    @property
    def text(self) -> str:
        """The last thing the owner said in it, which is what a report shows of a case."""
        said = [
            message.content for message in self.messages if message.role == ROLE_USER
        ]
        return said[-1] if said else ""


@dataclass(frozen=True)
class ToolCallResult:
    """One case's answer, scored."""

    text: str
    expected: str
    expected_arguments: dict[str, Any]
    # The first tool the model called, or `NO_TOOL`; empty when it did not answer.
    tool: str
    arguments: dict[str, Any]
    tool_right: bool
    # The right tool, and its arguments as labelled, names compared as TK-8 does.
    arguments_right: bool
    # Whether a tool was called, and whether its arguments fit its parameters.
    called: bool
    valid: bool
    seconds: float
    # Why the arguments do not fit, or why there is no answer; empty otherwise.
    error: str = ""
    # The case's group; empty when it has none.
    group: str = ""

    @property
    def right(self) -> bool:
        """Whether the tool and its arguments are both as labelled."""
        return self.tool_right and self.arguments_right


def load_sentences(path: Path) -> list[str]:
    """The committed sentences, a JSON object with `text` to a line (MV-24)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise EvalError(f"cannot read the sentences {path}") from None
    sentences: list[str] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            raise EvalError(f"{where} is not valid JSON") from None
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip() or set(data) != {"text"}:
            raise EvalError(f"{where} must be an object with only text, a sentence")
        if len(text) > SENTENCE_CHARS:
            raise EvalError(
                f"{where} is {len(text)} characters, over the {SENTENCE_CHARS} of a sentence"
            )
        sentences.append(text)
    if not sentences:
        raise EvalError(f"{path.name} holds no sentence")
    return sentences


def score_tts(
    engine: TtsEngine,
    sentence: str,
    voice: str,
    clock: Callable[[], float] = time.monotonic,
) -> TtsResult:
    """Speak one sentence and time it: to the first chunk, and in all (MV-8).

    The audio is counted and dropped: nothing of it is kept or written.
    """
    started = clock()
    first: float | None = None
    frames, rate = 0, engine.sample_rate
    try:
        for chunk in engine.run(Sentence(sentence, voice)):
            if first is None:
                first = clock() - started
                rate = chunk.sample_rate or rate
            frames += len(chunk.samples) // TTS_SAMPLE_WIDTH
    except Exception as error:  # noqa: BLE001
        return TtsResult(sentence, voice, 0.0, 0.0, 0.0, one_line(error))
    seconds = clock() - started
    if first is None:
        return TtsResult(sentence, voice, 0.0, seconds, 0.0, "the engine made no audio")
    return TtsResult(sentence, voice, first, seconds, frames / rate if rate else 0.0)


def load_fixtures(path: Path) -> list[Fixture]:
    """The speech fixtures of `path`, one JSON object a line."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise EvalError(f"cannot read the fixture list {path}") from None
    fixtures: list[Fixture] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            raise EvalError(f"{where} is not JSON") from None
        if (
            not isinstance(data, dict)
            or set(data) != {"file", "text"}
            or not all(
                isinstance(value, str) and value.strip() for value in data.values()
            )
        ):
            raise EvalError(f"{where} must hold a file and its text")
        if Path(data["file"]).name != data["file"]:
            raise EvalError(f"{where} names a path, not a file of the fixtures")
        fixtures.append(Fixture(file=data["file"], text=data["text"]))
    if not fixtures:
        raise EvalError(f"{path} lists no fixture")
    return fixtures


def load_utterances(path: Path, agents: Sequence[RouteAgent]) -> list[Utterance]:
    """The labelled set; `EvalError` when a line is not a label for one of `agents`."""
    names = {agent.name for agent in agents} | {NO_AGENT}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise EvalError(f"cannot read {path}: {error.strerror}") from None
    utterances: list[Utterance] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            raise EvalError(f"{where} is not valid JSON") from None
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            raise EvalError(f"{where} has no text")
        agent = data.get("agent")
        if agent not in names:
            raise EvalError(f"{where} names {agent!r}, which is not on the list")
        parameters = data.get("parameters", {})
        if not isinstance(parameters, dict):
            raise EvalError(f"{where}: parameters is not an object")
        utterances.append(
            Utterance(data["text"], str(agent), str(data.get("mode", "")), parameters)
        )
    if not utterances:
        raise EvalError(f"{path} holds no utterances")
    return utterances


def argument_error(tool: Tool, arguments: Mapping[str, Any]) -> str:
    """Why `arguments` do not fit `tool`'s parameters, in one line; empty when they do.

    They fit when every required parameter is there, none is unknown, and
    each value is of its parameter's type and among its allowed values.
    """
    slots = {parameter.name: parameter for parameter in tool.parameters}
    for parameter in tool.parameters:
        if parameter.required and parameter.name not in arguments:
            return f"{tool.name} is missing {parameter.name}"
    for name, value in arguments.items():
        if name not in slots:
            return f"{tool.name} has no parameter {name}"
        if not fits(slots[name], value):
            return f"{tool.name}: {name} is not a {slots[name].type} it allows"
    return ""


def load_tool_cases(path: Path) -> list[ToolCase]:
    """The labelled conversations of `path`, one JSON object a line (TK-16).

    `EvalError` when a line is not a conversation, its tools and a label
    that one of those tools allows.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise EvalError(f"cannot read the tool-call set {path}") from None
    cases: list[ToolCase] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            raise EvalError(f"{where} is not valid JSON") from None
        needed = {"messages", "tools", "expect"}
        if not isinstance(data, dict) or not needed <= set(data) <= needed | {"group"}:
            raise EvalError(f"{where} must hold messages, tools and expect, only")
        messages, tools, expect = data["messages"], data["tools"], data["expect"]
        group = data.get("group", "")
        if not isinstance(group, str):
            raise EvalError(f"{where}: group is not a name")
        if not isinstance(messages, list) or not messages:
            raise EvalError(f"{where} has no messages")
        if not isinstance(tools, list) or not tools:
            raise EvalError(f"{where} offers no tools")
        try:
            turns = tuple(Message.from_json(turn) for turn in messages)
            offered = tuple(Tool.from_json(tool) for tool in tools)
        except ContractError as error:
            raise EvalError(f"{where}: {error}") from None
        if not isinstance(expect, dict) or not set(expect) <= {
            "tool",
            "arguments",
            "also",
        }:
            raise EvalError(f"{where}: expect must hold a tool, and its arguments")
        others = expect.get("also", [])
        if not isinstance(others, list):
            raise EvalError(f"{where}: also is not a list of calls")
        by_name = {tool.name: tool for tool in offered}
        labels: list[tuple[str, dict[str, Any]]] = []
        for label in (expect, *others):
            if label is not expect and (
                not isinstance(label, dict) or not set(label) <= {"tool", "arguments"}
            ):
                raise EvalError(
                    f"{where}: also must hold calls, each a tool and its arguments"
                )
            name, arguments = label.get("tool"), label.get("arguments", {})
            if not isinstance(arguments, dict):
                raise EvalError(f"{where}: arguments is not an object")
            if name == NO_TOOL:
                if arguments:
                    raise EvalError(f"{where} expects no tool, and arguments for it")
            elif not isinstance(name, str) or name not in by_name:
                raise EvalError(
                    f"{where} expects {name!r}, which is not a tool it offers"
                )
            else:
                # A label that stands for any text is checked as a text.
                wrong = argument_error(
                    by_name[name],
                    {
                        key: "text" if value == NONEMPTY else value
                        for key, value in arguments.items()
                    },
                )
                if wrong:
                    raise EvalError(f"{where}: {wrong}")
            labels.append((str(name), arguments))
        (name, arguments), also = labels[0], tuple(labels[1:])
        cases.append(ToolCase(turns, offered, name, arguments, also, group))
    if not cases:
        raise EvalError(f"{path} holds no cases")
    return cases


def spoken_name(value: object, *, of_list: bool) -> object:
    """A name as TK-8 compares it: lower-cased, its spaces collapsed, without a leading "the".

    A list's name loses a trailing "list" too. What is not text is left as it is.
    """
    if not isinstance(value, str):
        return value
    words = value.lower().split()
    if words[:1] == ["the"]:
        words = words[1:]
    if of_list and words[-1:] == ["list"]:
        words = words[:-1]
    return " ".join(words)


def same_arguments(expected: Mapping[str, Any], given: Mapping[str, Any]) -> bool:
    """Whether a call's arguments are the labelled ones, names compared as spoken (TK-8).

    A label of `NONEMPTY` is met by any text that is not blank.
    """

    def same(name: str, value: Any) -> bool:
        said = given[name]
        if value == NONEMPTY:
            return isinstance(said, str) and bool(said.strip())
        of_list = name in LIST_NAME_ARGUMENTS
        return bool(
            spoken_name(value, of_list=of_list) == spoken_name(said, of_list=of_list)
        )

    return set(expected) == set(given) and all(
        same(name, value) for name, value in expected.items()
    )


def score_tool_call(
    runtime: Runtime,
    case: ToolCase,
    clock: Callable[[], float] = time.monotonic,
    profile: Profile | None = None,
) -> ToolCallResult:
    """Ask the model for the next turn of one case, as a chat request would, and score it.

    The first tool call of the answer is the one scored. Nothing is run:
    the call is only read (IS-21).
    """
    request = ChatRequest(
        system=TOOL_CALL_SYSTEM, messages=case.messages, tools=case.tools
    )
    call = chat_request(request, profile.chat if profile else None)
    started = clock()
    try:
        answer = whole(
            runtime.generate(
                call.system,
                call.messages,
                call.schema,
                call.tools,
                sampling=call.sampling,
            )
        )
    except NotReady as error:
        return ToolCallResult(
            text=case.text,
            expected=case.tool,
            expected_arguments=dict(case.arguments),
            tool="",
            arguments={},
            tool_right=False,
            arguments_right=False,
            called=False,
            valid=False,
            seconds=clock() - started,
            error=str(error),
            group=case.group,
        )
    seconds = clock() - started
    first = answer.tool_calls[0] if answer.tool_calls else None
    name = first.name if first is not None else NO_TOOL
    arguments = dict(first.arguments) if first is not None else {}
    wrong = ""
    if first is not None:
        offered = {tool.name: tool for tool in case.tools}
        wrong = (
            argument_error(offered[name], arguments)
            if name in offered
            else f"{name} is not a tool that was offered"
        )
    # The labelled call, or one the case says also counts.
    tool_right = any(name == tool for tool, _ in case.accepted)
    arguments_right = any(
        name == tool and same_arguments(wanted, arguments)
        for tool, wanted in case.accepted
    )
    return ToolCallResult(
        text=case.text,
        expected=case.tool,
        expected_arguments=dict(case.arguments),
        tool=name,
        arguments=arguments,
        tool_right=tool_right,
        arguments_right=arguments_right,
        called=first is not None,
        valid=first is not None and not wrong,
        seconds=seconds,
        error=wrong,
        group=case.group,
    )


def example_agents() -> tuple[RouteAgent, ...]:
    """The closed list the set is labelled against: the contract example's agents."""
    path = contract_dir() / "route-request.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return RouteRequest.from_json(data).agents
    except (OSError, json.JSONDecodeError, ContractError):
        raise EvalError(f"cannot read the contract example {path}") from None


def score_route(
    runtime: Runtime,
    utterance: Utterance,
    agents: Sequence[RouteAgent],
    clock: Callable[[], float] = time.monotonic,
    profile: Profile | None = None,
) -> RouteResult:
    """Ask the model to route one utterance, as a request would, and score the answer."""
    request = RouteRequest(transcript=utterance.text, agents=tuple(agents))
    call = route_request(
        request,
        profile.route_prompt if profile else ROUTE_SYSTEM,
        profile.route if profile else None,
    )
    started = clock()
    seconds: float | None = None
    try:
        answer = whole(
            runtime.generate(
                call.system,
                call.messages,
                call.schema,
                call.tools,
                sampling=call.sampling,
            )
        )
        seconds = clock() - started
        routed = read_answer(request, answer.content)
    except NotReady as error:
        # Timed once: when the answer came, or when the runtime failed.
        taken = seconds if seconds is not None else clock() - started
        return RouteResult(
            text=utterance.text,
            expected=utterance.agent,
            agent="",
            mode="",
            parameters={},
            valid=False,
            agent_right=False,
            mode_right=False,
            parameters_right=False,
            seconds=taken,
            error=str(error),
        )
    agent_right = routed.agent == utterance.agent
    return RouteResult(
        text=utterance.text,
        expected=utterance.agent,
        agent=routed.agent,
        mode=routed.mode,
        parameters=dict(routed.parameters),
        valid=True,
        agent_right=agent_right,
        mode_right=agent_right and routed.mode == utterance.mode,
        parameters_right=agent_right and routed.parameters == utterance.parameters,
        seconds=seconds,
    )


def score_chat(
    runtime: Runtime,
    request: ChatRequest,
    clock: Callable[[], float] = time.monotonic,
    profile: Profile | None = None,
) -> ChatResult:
    """Ask the chat example as a stream; time its first token and its end."""
    call = chat_request(request, profile.chat if profile else None)
    started = clock()
    first: float | None = None
    final: Answer | None = None
    answer = runtime.generate(
        call.system,
        call.messages,
        call.schema,
        call.tools,
        stream=True,
        sampling=call.sampling,
    )
    if isinstance(answer, Answer):
        first, final = clock() - started, answer
    else:
        for token in answer:
            if first is None and (token.text or token.final is not None):
                first = clock() - started
            if token.final is not None:
                final = token.final
    total = clock() - started
    valid = final is not None and bool(final.content.strip() or final.tool_calls)
    if valid and final is not None and request.response_schema and not final.tool_calls:
        try:
            valid = isinstance(json.loads(final.content), dict)
        except json.JSONDecodeError:
            valid = False
    return ChatResult(
        first_token_seconds=first if first is not None else total,
        total_seconds=total,
        completion_tokens=final.tokens.completion if final is not None else 0,
        valid=valid,
    )


_WORD = re.compile(r"[a-z0-9']+")


def spoken_words(text: str) -> list[str]:
    """The words of `text`, lower-cased and without punctuation."""
    return _WORD.findall(text.lower())


def word_errors(text: str, heard: str) -> int:
    """How many words of `text` the transcript `heard` got wrong.

    The Levenshtein distance between the two, over words: every word
    put in, left out or replaced counts one.
    """
    wanted, got = spoken_words(text), spoken_words(heard)
    row = list(range(len(got) + 1))
    for i, word in enumerate(wanted, start=1):
        previous, row[0] = row[0], i
        for j, other in enumerate(got, start=1):
            previous, row[j] = (
                row[j],
                min(row[j] + 1, row[j - 1] + 1, previous + (word != other)),
            )
    return row[-1]


def word_error_rate(errors: int, words: int) -> float:
    """The word errors as a share of the words there were to hear."""
    return round(errors / words, 4) if words else 0.0


def example_hints() -> tuple[str, ...]:
    """The hints of the contract's speech-to-text example: autobot's own words."""
    path = contract_dir() / "stt-request.json"
    try:
        request = SttRequest.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ContractError):
        raise EvalError(f"cannot read the contract example {path}") from None
    return tuple(request.hints)


def score_stt(
    model: SpeechModel,
    fixture: Fixture,
    options: SttOptions,
    clock: Callable[[], float] = time.monotonic,
    *,
    audio_dir: Path | None = None,
    hints: Sequence[str] = (),
) -> SttResult:
    """Transcribe one fixture as a request would be, and score it against its text."""
    directory = audio_dir or resolve_checkout_path(FIXTURE_AUDIO)
    count = len(spoken_words(fixture.text))
    try:
        audio = (directory / fixture.file).read_bytes()
    except OSError:
        raise EvalError(f"cannot read the fixture {directory / fixture.file}") from None
    try:
        pcm, _seconds = decode_wav(audio)
    except ContractError as error:
        raise EvalError(f"{fixture.file}: {error}") from None
    started = clock()
    try:
        heard = model.transcribe(Speech(pcm, tuple(hints)), options).text
    except Exception as error:  # noqa: BLE001
        # Whatever the model raised: every word of the fixture is unheard.
        return SttResult(
            file=fixture.file,
            text=fixture.text,
            heard="",
            word_errors=count,
            words=count,
            seconds=clock() - started,
            error=one_line(error),
        )
    return SttResult(
        file=fixture.file,
        text=fixture.text,
        heard=heard,
        word_errors=word_errors(fixture.text, heard),
        words=count,
        seconds=clock() - started,
    )


def _share(count: int, of: int) -> float:
    return round(count / of, 4) if of else 0.0


def _spread(seconds: Sequence[float]) -> dict[str, float]:
    """The median, the 95th percentile and the longest of some times, in seconds."""
    if not seconds:
        return {"median": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(seconds)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return {
        "median": round(statistics.median(ordered), 3),
        "p95": round(p95, 3),
        "max": round(ordered[-1], 3),
    }


def report(
    model: str,
    routes: Sequence[RouteResult],
    chats: Sequence[ChatResult],
    at: str,
    profile: Profile | None = None,
    stts: Sequence[SttResult] | None = None,
    tts: TtsMeasured | None = None,
    tool_calls: Sequence[ToolCallResult] | None = None,
) -> dict[str, Any]:
    """The report file's contents: the figures first, then every answer.

    With a `profile`, its every setting is in the report, so that a
    report says what it measured (IC-18); with `stts`, the
    speech-to-text figures are; with `tts`, Mother's voice's are (MV-8);
    with `tool_calls`, the tool calls' are (TK-16).
    """
    count = len(routes)
    route_seconds = _spread([result.seconds for result in routes])
    first_token = _spread([chat.first_token_seconds for chat in chats])
    by_agent: dict[str, dict[str, int]] = {}
    for result in routes:
        tally = by_agent.setdefault(result.expected, {"utterances": 0, "right": 0})
        tally["utterances"] += 1
        tally["right"] += result.agent_right
    data: dict[str, Any] = {
        "model": model,
        "at": at,
        "route": {
            "utterances": count,
            # The agent alone, which is what routing depends on.
            "accuracy": _share(sum(result.agent_right for result in routes), count),
            # The agent, its mode and its parameters, all as labelled.
            "exact": _share(sum(result.right for result in routes), count),
            "json_validity": _share(sum(result.valid for result in routes), count),
            "seconds": route_seconds,
            "budget_seconds": ROUTE_BUDGET_SECONDS,
            "within_budget": bool(routes)
            and route_seconds["p95"] <= ROUTE_BUDGET_SECONDS,
            "by_agent": by_agent,
        },
        "chat": {
            "runs": len(chats),
            "json_validity": _share(sum(chat.valid for chat in chats), len(chats)),
            "first_token_seconds": first_token,
            "total_seconds": _spread([chat.total_seconds for chat in chats]),
            "budget_seconds": CHAT_FIRST_TOKEN_BUDGET_SECONDS,
            "within_budget": bool(chats)
            and first_token["p95"] <= CHAT_FIRST_TOKEN_BUDGET_SECONDS,
        },
        "wrong": [
            {
                "text": result.text,
                "expected": result.expected,
                "agent": result.agent,
                "mode": result.mode,
                "parameters": result.parameters,
                "error": result.error,
            }
            for result in routes
            if not result.right
        ],
        "answers": [asdict(result) for result in routes],
    }
    if profile is not None:
        data["profile"] = asdict(profile)
    if stts is not None:
        errors = sum(result.word_errors for result in stts)
        words = sum(result.words for result in stts)
        data["stt"] = {
            "fixtures": len(stts),
            "words": words,
            "word_errors": errors,
            "word_error_rate": word_error_rate(errors, words),
            "seconds": _spread([result.seconds for result in stts]),
            "by_fixture": [
                {
                    **asdict(result),
                    "word_error_rate": word_error_rate(
                        result.word_errors, result.words
                    ),
                    "seconds": round(result.seconds, 3),
                }
                for result in stts
            ],
        }
    if tts is not None:
        data["tts"] = tts_report(tts)
    if tool_calls is not None:
        data["tool_calls"] = tool_calls_report(tool_calls)
    return data


def tool_calls_report(results: Sequence[ToolCallResult]) -> dict[str, Any]:
    """The report's `tool_calls` part: the two rates, the latency, then every answer (TK-16)."""
    count = len(results)
    called = [result for result in results if result.called]
    by_tool: dict[str, dict[str, int]] = {}
    for result in results:
        tally = by_tool.setdefault(result.expected, {"cases": 0, "right": 0})
        tally["cases"] += 1
        tally["right"] += result.tool_right
    # Each chain of cases: how many of its steps were right, and in how many
    # the model called a tool, which is the rounds a planning turn took (KA-18).
    groups: dict[str, dict[str, int]] = {}
    for result in results:
        if not result.group:
            continue
        chain = groups.setdefault(result.group, {"cases": 0, "right": 0, "rounds": 0})
        chain["cases"] += 1
        chain["right"] += result.right
        chain["rounds"] += result.called
    return {
        "cases": count,
        # The first tool called is the labelled one, or none was and none is.
        "right_tool": _share(sum(result.tool_right for result in results), count),
        # The tool and its arguments, all as labelled.
        "right_arguments": _share(sum(result.right for result in results), count),
        # Of the answers that called a tool: its arguments fit its parameters.
        "calls": len(called),
        "argument_validity": _share(
            sum(result.valid for result in called), len(called)
        ),
        "seconds": _spread([result.seconds for result in results]),
        "by_tool": by_tool,
        "groups": groups,
        "wrong": [
            {
                "text": result.text,
                "expected": result.expected,
                "expected_arguments": result.expected_arguments,
                "tool": result.tool,
                "arguments": result.arguments,
                "error": result.error,
            }
            for result in results
            if not result.right or (result.called and not result.valid)
        ],
        "answers": [asdict(result) for result in results],
    }


@dataclass(frozen=True)
class TtsMeasured:
    """What the evaluation measured of a voice (MV-8)."""

    model: str
    voice: str
    # Each committed sentence with the card otherwise idle, and again while
    # a chat streams.
    idle: Sequence[TtsResult]
    under_load: Sequence[TtsResult]
    # Each other voice the engine offers, with the preview line only: its
    # time to the first audio, so the Voices screen can show one beside each.
    voices: Mapping[str, float]


def _tts_figures(results: Sequence[TtsResult]) -> dict[str, Any]:
    good = [result for result in results if not result.error]
    return {
        "sentences": len(results),
        "failed": len(results) - len(good),
        "first_audio_seconds": _spread([result.first_audio_seconds for result in good]),
        "real_time_factor": _spread([result.real_time_factor for result in good]),
    }


def tts_report(measured: TtsMeasured) -> dict[str, Any]:
    """The report's `tts` part: the figures idle and under load, and MV-7's two budgets."""
    idle, loaded = _tts_figures(measured.idle), _tts_figures(measured.under_load)
    within = (
        bool(measured.under_load)
        and loaded["failed"] == 0
        and loaded["first_audio_seconds"]["p95"] <= TTS_FIRST_AUDIO_BUDGET_SECONDS
        and loaded["real_time_factor"]["p95"] <= TTS_REAL_TIME_FACTOR_BUDGET
    )
    errors = [
        f"{result.text!r}: {result.error}"
        for result in (*measured.idle, *measured.under_load)
        if result.error
    ]
    return {
        "model": measured.model,
        "voice": measured.voice,
        "sentences": idle["sentences"],
        "first_audio_seconds": idle["first_audio_seconds"],
        "real_time_factor": idle["real_time_factor"],
        "under_load": {
            "first_audio_seconds": loaded["first_audio_seconds"],
            "real_time_factor": loaded["real_time_factor"],
        },
        "budget": {
            "first_audio_seconds": TTS_FIRST_AUDIO_BUDGET_SECONDS,
            "real_time_factor": TTS_REAL_TIME_FACTOR_BUDGET,
        },
        # The p95 under load is within both: MV-7's measured conditions.
        "within_budget": within,
        "voices": {
            name: round(seconds, 3) for name, seconds in measured.voices.items()
        },
        "errors": errors,
    }


def report_path(model: str) -> Path:
    """`run/server-eval-<name>.json`: a model's or a profile's name, made safe for a file name."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", model).strip("-") or "model"
    return resolve_checkout_path(REPORT_DIR / REPORT_NAME.format(model=safe))


def summary_lines(data: dict[str, Any]) -> list[str]:
    """What the terminal says of a report."""
    route, chat = data["route"], data["chat"]

    def within(part: dict[str, Any]) -> str:
        word = "within" if part["within_budget"] else "OVER"
        return f"{word} the {part['budget_seconds']:g} s budget"

    routed, first = route["seconds"], chat["first_token_seconds"]
    accuracy = (
        f"route accuracy: {route['accuracy']:.1%} of {route['utterances']} "
        f"(agent, mode and parameters: {route['exact']:.1%})"
    )
    validity = (
        f"JSON validity: {route['json_validity']:.1%} (route), "
        f"{chat['json_validity']:.1%} (chat)"
    )
    route_latency = (
        f"route latency: median {routed['median']:g} s, "
        f"p95 {routed['p95']:g} s: {within(route)}"
    )
    chat_latency = (
        f"chat first token: median {first['median']:g} s, "
        f"p95 {first['p95']:g} s: {within(chat)}"
    )
    lines = [
        f"model: {data['model']}",
        accuracy,
        validity,
        route_latency,
        chat_latency,
        f"chat full answer: median {chat['total_seconds']['median']:g} s",
    ]
    name = data.get("profile", {}).get("name", "")
    if name:
        lines.insert(0, f"profile: {name}")
    stt = data.get("stt")
    if stt is not None:
        lines.append(
            f"speech-to-text: word error rate {stt['word_error_rate']:.1%} over "
            f"{stt['fixtures']} fixtures ({stt['word_errors']} of {stt['words']} words), "
            f"median {stt['seconds']['median']:g} s each"
        )
    tts = data.get("tts")
    if tts is not None:
        loaded = tts["under_load"]
        word = "within" if tts["within_budget"] else "OVER"
        lines.append(
            f"text-to-speech: {tts['voice']} by {tts['model']}, first audio p95 "
            f"{loaded['first_audio_seconds']['p95']:g} s and real-time factor p95 "
            f"{loaded['real_time_factor']['p95']:g} while a chat streams: {word} "
            f"the {tts['budget']['first_audio_seconds']:g} s and "
            f"{tts['budget']['real_time_factor']:g} budgets"
        )
    tools = data.get("tool_calls")
    if tools is not None:
        lines.append(
            f"tool calls: right tool {tools['right_tool']:.1%} of {tools['cases']} "
            f"(tool and arguments: {tools['right_arguments']:.1%}), valid arguments "
            f"{tools['argument_validity']:.1%} of {tools['calls']} calls, "
            f"median {tools['seconds']['median']:g} s, p95 {tools['seconds']['p95']:g} s"
        )
        plan = tools.get("groups", {}).get(PLAN_GROUP)
        if plan is not None:
            lines.append(
                f"planning turn: {plan['rounds']} rounds, "
                f"{plan['right']} of {plan['cases']} steps right"
            )
    return lines


def favoured(reports: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The report IS-26's criterion favours; None when none is within the budgets.

    Of the reports within both latency budgets, the best on agent, mode
    and parameters (`route.exact`), then on JSON validity, routing's
    plus chat's. The first of equals wins. The speech-to-text figures
    are not part of it (IC-18), and neither are the voice's (MV-8) nor
    the tool calls' (TK-16).
    """
    best: Mapping[str, Any] | None = None
    best_score: tuple[float, float] | None = None
    for data in reports:
        route, chat = data["route"], data["chat"]
        if not (route["within_budget"] and chat["within_budget"]):
            continue
        score = (route["exact"], route["json_validity"] + chat["json_validity"])
        if best_score is None or score > best_score:
            best, best_score = data, score
    return best


def evaluate(
    runtime: Runtime,
    utterances: Sequence[Utterance],
    agents: Sequence[RouteAgent],
    chat: ChatRequest,
    *,
    chat_runs: int = CHAT_RUNS,
    clock: Callable[[], float] = time.monotonic,
    at: str = "",
    profile: Profile | None = None,
    speech: SpeechModel | None = None,
    fixtures: Sequence[Fixture] = (),
    audio_dir: Path | None = None,
    hints: Sequence[str] = (),
    voice: TtsEngine | None = None,
    sentences: Sequence[str] = (),
    tool_cases: Sequence[ToolCase] = (),
) -> dict[str, Any]:
    """Run the whole evaluation of the runtime's model and build its report.

    With a `profile`, routing and chat are asked with its prompt and its
    samplings; with a `speech` model too, each of `fixtures` is
    transcribed with the profile's speech-to-text settings; with a `voice`
    engine and a profile that names a voice, each of `sentences` is spoken
    with the card otherwise idle and again while a chat streams (MV-8).
    With `tool_cases`, each is asked as a chat with its tools offered, under
    the profile's chat sampling (TK-16).
    """
    # One answer that is not timed, so the model is on the card for the rest.
    whole(runtime.generate("", (Message(role=ROLE_USER, content=WARM_UP_PROMPT),)))
    routes = [
        score_route(runtime, utterance, agents, clock, profile)
        for utterance in utterances
    ]
    chats = [score_chat(runtime, chat, clock, profile) for _ in range(chat_runs)]
    tool_calls: list[ToolCallResult] | None = None
    if tool_cases:
        tool_calls = [
            score_tool_call(runtime, case, clock, profile) for case in tool_cases
        ]
    stts: list[SttResult] | None = None
    if speech is not None and profile is not None:
        stts = [
            score_stt(
                speech, fixture, profile.stt, clock, audio_dir=audio_dir, hints=hints
            )
            for fixture in fixtures
        ]
    tts: TtsMeasured | None = None
    if voice is not None and profile is not None and profile.tts.voice:
        tts = measure_tts(
            voice, profile.tts.voice, sentences, runtime, chat, clock, profile
        )
    return report(runtime.model, routes, chats, at, profile, stts, tts, tool_calls)


def measure_tts(
    engine: TtsEngine,
    voice: str,
    sentences: Sequence[str],
    runtime: Runtime,
    chat: ChatRequest,
    clock: Callable[[], float] = time.monotonic,
    profile: Profile | None = None,
) -> TtsMeasured:
    """The voice measured idle, then while a chat streams, then each other voice once (MV-8)."""
    idle = [score_tts(engine, sentence, voice, clock) for sentence in sentences]
    # A chat streams on another thread for as long as the sentences are spoken:
    # the language model and the voice share the card.
    stop = threading.Event()

    def chatting() -> None:
        while not stop.is_set():
            try:
                score_chat(runtime, chat, clock, profile)
            except Exception:  # noqa: BLE001
                # A chat that fails loads the card no more: the voice's figures stand.
                return

    load = threading.Thread(target=chatting, name="eval-chat", daemon=True)
    load.start()
    try:
        under_load = [
            score_tts(engine, sentence, voice, clock) for sentence in sentences
        ]
    finally:
        stop.set()
        load.join(timeout=CHAT_LOAD_JOIN_SECONDS)
    others: dict[str, float] = {}
    for name in engine.voices():
        if name == voice:
            continue
        heard = score_tts(engine, PREVIEW_LINE, name, clock)
        if not heard.error:
            others[name] = heard.first_audio_seconds
    return TtsMeasured(engine.model, voice, idle, under_load, others)


def chat_example() -> ChatRequest:
    path = contract_dir() / "chat-request.json"
    try:
        return ChatRequest.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ContractError):
        raise EvalError(f"cannot read the contract example {path}") from None


def chosen_profile(settings: ServerSettings, name: str, model: str) -> Profile:
    """The profile to measure: the one named, or `[server]`'s settings with `model`."""
    if name:
        profile = find(settings, name)
        if profile is None:
            known = ", ".join(entry.name for entry in settings.profiles) or "none"
            raise EvalError(f"no profile named {name}: [[server.profiles]] has {known}")
        return profile
    tag = model or settings.llm_model
    if not tag:
        raise EvalError(
            "no model to measure: name one with MODEL=, as "
            "'make server-eval MODEL=qwen3:8b'"
        )
    return replace(first_profile(settings, name=""), model=tag)


def load_speech(profile: Profile, loader: SpeechLoader = Whisper) -> SpeechModel:
    """The profile's speech model, loaded and warmed as the server's `stt` job does."""
    job = WhisperJob(
        resolve_checkout_path(profile.stt.model),
        profile.stt.compute_type,
        profile.stt,
        loader=loader,
    )
    job.load()
    job.warm_up()
    return job.loaded()


def load_voice(
    profile: Profile, make: Callable[[Path], TtsEngine] = KokoroEngine
) -> TtsEngine:
    """The profile's speech engine, loaded and warmed as the server's `tts` job does."""
    engine = make(resolve_checkout_path(profile.tts.model))
    engine.load()
    engine.warm_up()
    return engine


def main(
    argv: list[str] | None = None,
    *,
    hostname: Callable[[], str] = socket.gethostname,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m autobot_server.eval",
        description="Measure a language model, or a profile, against the real runtime (IS-26).",
    )
    parser.add_argument(
        "--model", default="", help="the model to measure (default: [server] llm_model)"
    )
    parser.add_argument(
        "--profile",
        default="",
        help="the profile of [[server.profiles]] to measure, instead of a model",
    )
    parser.add_argument(
        "--stt",
        action="store_true",
        help="measure speech-to-text too (always, for a profile)",
    )
    parser.add_argument(
        "--no-stt", action="store_true", help="do not measure speech-to-text"
    )
    parser.add_argument(
        "--no-tts",
        action="store_true",
        help="do not measure text-to-speech (measured for a profile that names a voice)",
    )
    args = parser.parse_args(argv)
    name, model = args.profile.strip(), args.model.strip()
    try:
        settings = load_settings()
        require_server_host(hostname(), settings.hostname)
        if name and model:
            raise EvalError("name a profile or a model, not both")
        profile = chosen_profile(settings, name, model)
        agents = example_agents()
        utterances = load_utterances(resolve_checkout_path(UTTERANCES), agents)
        chat = chat_example()
        tool_cases = load_tool_cases(resolve_checkout_path(TOOL_CALLS))
        with_stt = (bool(name) or args.stt) and not args.no_stt
        fixtures = load_fixtures(resolve_checkout_path(FIXTURES)) if with_stt else []
        hints = example_hints() if with_stt else ()
        runtime = Ollama(settings.runtime_url, profile.model, profile.context)
        runtime.check()
        speech = load_speech(profile) if with_stt else None
        # Mother's voice is measured for a profile that names one (MV-8).
        with_tts = bool(profile.tts.voice) and not args.no_tts
        sentences = load_sentences(resolve_checkout_path(SENTENCES)) if with_tts else []
        voice = load_voice(profile) if with_tts else None
        measured = f"profile {name} ({profile.model})" if name else profile.model
        print(
            f"measuring {measured} on {len(utterances)} utterances and "
            f"{len(tool_cases)} tool-call cases...",
            flush=True,
        )
        data = evaluate(
            runtime,
            utterances,
            agents,
            chat,
            at=datetime.now().astimezone().isoformat(timespec="seconds"),
            profile=profile,
            speech=speech,
            fixtures=fixtures,
            hints=hints,
            voice=voice,
            sentences=sentences,
            tool_cases=tool_cases,
        )
        path = report_path(name or profile.model)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except (EvalError, NotReady, ServerConfigError, WrongHostError) as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"cannot write the report: {error.strerror}", file=sys.stderr)
        return 1
    for line in summary_lines(data):
        print(line)
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
