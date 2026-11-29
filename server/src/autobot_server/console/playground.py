"""The Playground: a routing request, a chat and a tool-call dry run, on the owner's own words (IC-16, IC-17).

The owner learns what a setting does by trying it. Three trials, each for
the installed profile or for the candidate:

- **Routing.** A typed transcript, with the agent list the NUC would send.
  The answer is the agent, the mode, the confidence, the parameters and the
  seconds it took.
- **Chat.** The page's conversation with Mother, with her system prompt
  rendered as the NUC renders it, its response schema and its tools. The
  answer is streamed. The console adds the seconds to the first token and,
  at the end, the summary and the detail as AG-4 takes them apart, and the
  tokens used.
- **Dry run.** A typed request with Mother's tools, or a tool
  schema the owner types. The answer is the tool calls the model asks for.
  Nothing is run and no result is sent back: tools belong to the NUC.

**Which profile.** The installed profile is tried through the server, on its
own port, so the result includes the server's own path. A candidate is tried
against Ollama directly, through the server's own request code: the same
`route_request`, `chat_request` and `Ollama.request_body` (IC-7).

**Stopping.** The chat's response is a stream. Closing it closes the
console's own connection for that request, to the server or to Ollama,
which is the one cancel there is (EC-11); the console's HTTP server closes
it when the browser hangs up. Nothing of a stopped answer reaches the
page's conversation: the page adds an answer only when its `result` event
arrives.

**The hold.** A candidate whose model tag or context differs from what the
server runs displaces the installed model: Ollama must load it in the
installed model's place. Before such a trial the console answers the line
"the NUC will fall back while this runs" and runs nothing; asked again with
`confirmed`, it holds the server first (IC-6), runs, and releases the hold
when the run ends. Leaving the screen releases a hold too.

The console keeps no conversation: the page sends the whole of it with each
request, and nothing of it is logged or written (IC-19).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from autobot_server.app import EVENT_STREAM_TYPE, Response
from autobot_server.chat import EventStream, chat_request
from autobot_server.config import ServerSettings
from autobot_server.console import nuc_config, render, screens
from autobot_server.console.app import BadRequest, Call, Route, json_answer
from autobot_server.console.nuc_config import NucAgent, NucConfig
from autobot_server.console.screens import event
from autobot_server.console.store import StoreError
from autobot_server.contract import (
    EVENT_DONE,
    EVENT_TOKEN,
    ROLE_USER,
    ChatRequest,
    ContractError,
    Message,
    RouteRequest,
    Tool,
)
from autobot_server.ollama import Reply
from autobot_server.profiles import Profile, effective, find
from autobot_server.route import read_answer, route_request
from autobot_server.runtime import Answer, Runtime, Token, whole

INSTALLED = "installed"
CANDIDATE = "candidate"

# What the owner is told before a trial that displaces the installed model.
CONFIRM = "the NUC will fall back while this runs"
SHARED_NOTE = (
    "While the console generates, a request from the NUC may wait or time out "
    "and fall back to its own models."
)
DRY_RUN_NOTE = (
    "The tool calls the model asks for are shown, and that is all: the console "
    "runs no tool and sends no result back."
)


class Link(Protocol):
    """What the Playground needs of the server."""

    @property
    def held(self) -> bool: ...

    def hold(self) -> dict[str, Any]: ...

    def release(self) -> dict[str, Any]: ...

    def route(self, body: Mapping[str, Any]) -> dict[str, Any]: ...

    def chat_stream(self, body: Mapping[str, Any]) -> Reply: ...


def displaces(candidate: Profile, running: Profile) -> bool:
    """Whether Ollama must load `candidate` in the place of what the server runs (IC-17)."""
    return (candidate.model, candidate.context) != (running.model, running.context)


@dataclass
class Playground:
    """The trials, as functions of the console, a runtime for a candidate, and a clock."""

    console: screens.Console
    link: Link
    # The runtime that serves a candidate's model with its context.
    runtime_for: Callable[[Profile], Runtime]
    clock: Callable[[], float] = time.monotonic

    # --- which profile, and the hold -----------------------------------------------

    def _chosen(self, settings: ServerSettings, choice: str) -> Profile:
        if choice == INSTALLED:
            return effective(settings)
        if choice == CANDIDATE:
            candidate = find(settings, settings.candidate_profile)
            if candidate is None:
                raise StoreError("there is no candidate profile to try")
            return candidate
        raise BadRequest(f"the profile to try is {INSTALLED} or {CANDIDATE}")

    def needs_hold(self, settings: ServerSettings, choice: str) -> bool:
        """Whether a trial of `choice` displaces the model the server runs."""
        return choice == CANDIDATE and displaces(
            self._chosen(settings, choice), effective(settings)
        )

    def leave(self) -> dict[str, Any]:
        """Release a hold this console took: the owner left the screen."""
        released = self.link.held
        if released:
            self.link.release()
        return {"released": released}

    def _nuc(self) -> tuple[NucConfig, NucAgent]:
        try:
            config = nuc_config.read(self.console.store.path)
        except nuc_config.NucConfigError as error:
            raise StoreError(str(error)) from None
        core = config.agent(nuc_config.AGENT_MOTHER)
        if core is None:
            raise StoreError(nuc_config.NO_MOTHER)
        return config, core

    # --- the screen ------------------------------------------------------------------

    def screen(self) -> dict[str, Any]:
        """What the Playground shows before anything is tried."""
        settings = self.console.store.load()
        running = effective(settings)
        candidate = find(settings, settings.candidate_profile)
        shown: dict[str, Any] = {
            "installed": running.name or "the [server] settings",
            "installed_model": running.model,
            "candidate": candidate.name if candidate else "",
            "candidate_model": candidate.model if candidate else "",
            "displaces": candidate is not None and displaces(candidate, running),
            "confirm": CONFIRM,
            "note": SHARED_NOTE,
            "dry_run_note": DRY_RUN_NOTE,
            "held": self.link.held,
            # The chat is with Mother: titled so, and drawn as her panel (MO-18).
            "chat": {
                "title": nuc_config.MOTHER_TITLE,
                "panel": nuc_config.MOTHER_PANEL,
            },
            "core_tools": [],
            "nuc_error": "",
        }
        try:
            _config, core = self._nuc()
        except StoreError as error:
            shown["nuc_error"] = str(error)
        else:
            shown["core_tools"] = [tool.to_json() for tool in render.core_tools(core)]
        return shown

    # --- routing -----------------------------------------------------------------------

    def route(self, choice: str, transcript: str) -> dict[str, Any]:
        """Route `transcript` with the checkout's agent list, and time it."""
        settings = self.console.store.load()
        profile = self._chosen(settings, choice)
        config, _core = self._nuc()
        request = RouteRequest(
            transcript=" ".join(transcript.split()), agents=render.route_agents(config)
        )
        started = self.clock()
        if choice == INSTALLED:
            answer = self.link.route(request.to_json())
            seconds = self.clock() - started
            return {**answer, "seconds": round(seconds, 3), "through": "the server"}
        call = route_request(request, profile.route_prompt, profile.route)
        answered = whole(
            self.runtime_for(profile).generate(
                call.system,
                call.messages,
                call.schema,
                call.tools,
                sampling=call.sampling,
            )
        )
        seconds = self.clock() - started
        routed = read_answer(request, answered.content)
        return {**routed.to_json(), "seconds": round(seconds, 3), "through": "Ollama"}

    # --- chat and the dry run -------------------------------------------------------------

    def _chat_request(
        self,
        profile: Profile,
        messages: tuple[Message, ...],
        tools: tuple[Tool, ...] | None,
        stream: bool,
    ) -> ChatRequest:
        """The request as the NUC builds it: prompt, schema, tools, conversation."""
        config, core = self._nuc()
        handoff = render.handoff_agents(config)
        return ChatRequest(
            system=render.core_system_prompt(core, handoff, profile.format_text),
            messages=messages,
            response_schema=render.response_schema([agent.name for agent in handoff]),
            tools=render.core_tools(core) if tools is None else tools,
            stream=stream,
        )

    def chat(
        self, choice: str, messages: tuple[Message, ...], on_end: Callable[[], None]
    ) -> Response:
        """Stream Mother's answer to the page's conversation."""
        settings = self.console.store.load()
        profile = self._chosen(settings, choice)
        request = self._chat_request(profile, messages, None, stream=True)
        started = self.clock()
        upstream: Iterable[bytes]
        if choice == INSTALLED:
            upstream = self.link.chat_stream(request.to_json())
        else:
            call = chat_request(request, profile.chat)
            tokens = self.runtime_for(profile).generate(
                call.system,
                call.messages,
                call.schema,
                call.tools,
                stream=True,
                sampling=call.sampling,
            )
            upstream = EventStream(_as_tokens(tokens), profile.model)
        stream = ChatEvents(upstream, started, self.clock, on_end)
        return Response(200, (("Content-Type", EVENT_STREAM_TYPE),), stream)

    def dry_run(
        self, choice: str, text: str, tools: tuple[Tool, ...] | None
    ) -> dict[str, Any]:
        """The tool calls the model asks for; nothing is run or sent back."""
        settings = self.console.store.load()
        profile = self._chosen(settings, choice)
        messages = (Message(role=ROLE_USER, content=" ".join(text.split())),)
        request = self._chat_request(profile, messages, tools, stream=False)
        started = self.clock()
        if choice == INSTALLED:
            # The server answers a chat that does not stream in one body.
            reply = self.link.chat_stream(request.to_json())
            try:
                data = json.loads(b"".join(reply).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise StoreError(
                    "the server answered something that is not JSON"
                ) from None
            finally:
                reply.close()
            message = data.get("message", {}) if isinstance(data, dict) else {}
            calls = message.get("tool_calls", [])
            content = message.get("content", "")
        else:
            call = chat_request(request, profile.chat)
            answer = whole(
                self.runtime_for(profile).generate(
                    call.system,
                    call.messages,
                    call.schema,
                    call.tools,
                    sampling=call.sampling,
                )
            )
            calls = [tool_call.to_json() for tool_call in answer.tool_calls]
            content = answer.content
        return {
            "tool_calls": calls,
            "content": content,
            "tools_sent": [tool.name for tool in request.tools],
            "seconds": round(self.clock() - started, 3),
            "note": DRY_RUN_NOTE,
        }

    # --- one entry for the three, with the confirmation and the hold ------------------------

    def run(self, kind: str, body: Mapping[str, Any]) -> Response:
        """Run one trial; a displacing candidate is confirmed, then held, first (IC-17)."""
        choice = body.get("profile", INSTALLED)
        if not isinstance(choice, str):
            raise BadRequest(f"the profile to try is {INSTALLED} or {CANDIDATE}")
        work = self._work(kind, choice, body)
        settings = self.console.store.load()
        if not self.needs_hold(settings, choice):
            return work(lambda: None)
        if body.get("confirmed") is not True:
            return json_answer({"confirm": CONFIRM})
        self.link.hold()
        released = False

        def release() -> None:
            nonlocal released
            if not released:
                released = True
                self.link.release()

        try:
            return work(release)
        except BaseException:
            release()
            raise

    def _work(
        self, kind: str, choice: str, body: Mapping[str, Any]
    ) -> Callable[[Callable[[], None]], Response]:
        """The trial `kind` as a call that takes what to do when it ends."""
        if kind == "route":
            transcript = _text(body, "transcript")

            def route(done: Callable[[], None]) -> Response:
                try:
                    return json_answer(self.route(choice, transcript))
                finally:
                    done()

            return route
        if kind == "chat":
            messages = _messages(body.get("messages"))
            return lambda done: self.chat(choice, messages, done)
        if kind == "tools":
            text = _text(body, "text")
            tools = _tools(body.get("tools"))

            def dry_run(done: Callable[[], None]) -> Response:
                try:
                    return json_answer(self.dry_run(choice, text, tools))
                finally:
                    done()

            return dry_run
        raise BadRequest("the trial is route, chat or tools")


def _as_tokens(answer: Answer | Iterator[Token]) -> Iterator[Token]:
    """A runtime's answer as tokens, whichever way it came."""
    if isinstance(answer, Answer):
        return iter((Token(answer.content), Token("", final=answer)))
    return answer


def _text(body: Mapping[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BadRequest(f"the request must carry {key}")
    return value


def _messages(raw: object) -> tuple[Message, ...]:
    """The page's conversation, as the contract's messages."""
    if not isinstance(raw, list) or not raw:
        raise BadRequest("the request must carry the conversation's messages")
    try:
        return tuple(Message.from_json(entry) for entry in raw)
    except ContractError as error:
        raise BadRequest(str(error)) from None


def _tools(raw: object) -> tuple[Tool, ...] | None:
    """A typed tool schema, one tool or a list of them; None for Mother's own."""
    if raw is None or raw == "" or raw == []:
        return None
    entries = raw if isinstance(raw, list) else [raw]
    try:
        return tuple(Tool.from_json(entry) for entry in entries)
    except ContractError as error:
        raise BadRequest(f"the tool schema is not a tool: {error}") from None


class ChatEvents:
    """A streamed chat, passed through to the page, with the console's own events added.

    `upstream` gives the server's server-sent events, in chunks of any
    size. Each `token` and `done` event is passed on as it is. After the
    first token comes `event: timing`, with the seconds to it; after `done`
    comes `event: result`, with the whole answer, its summary and detail as
    AG-4 takes them apart, and the tokens used. A stream that ends without
    its `done` ends in `event: error`.

    `close` closes the upstream reply, which is the cancel (EC-11), and
    runs `on_end` once: that is where a hold is released.
    """

    def __init__(
        self,
        upstream: Iterable[bytes],
        started: float,
        clock: Callable[[], float],
        on_end: Callable[[], None],
    ):
        self._upstream = upstream
        self._chunks = iter(upstream)
        self._started = started
        self._clock = clock
        self._on_end = on_end
        self._buffer = b""
        self._queue: list[bytes] = []
        self._text: list[str] = []
        self._first: float | None = None
        self._finished = False
        self._ended = False

    def __iter__(self) -> Iterator[bytes]:
        return self

    def __next__(self) -> bytes:
        while not self._queue:
            if self._finished:
                self._end()
                raise StopIteration
            try:
                chunk = next(self._chunks)
            except StopIteration:
                self._finished = True
                self._queue.append(
                    event("error", {"error": "the answer ended before it was done"})
                )
                break
            except OSError:
                self._finished = True
                self._queue.append(
                    event("error", {"error": "the connection to the model was lost"})
                )
                break
            self._buffer += chunk
            while b"\n\n" in self._buffer:
                block, self._buffer = self._buffer.split(b"\n\n", 1)
                self._take(block.decode("utf-8", errors="replace"))
        return self._queue.pop(0)

    def _take(self, block: str) -> None:
        """One event of the upstream: pass it on, and add the console's own after it."""
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if name not in (EVENT_TOKEN, EVENT_DONE):
            return
        try:
            parsed = json.loads(data)
        except json.JSONDecodeError:
            return
        self._queue.append(f"{block}\n\n".encode())
        if name == EVENT_TOKEN:
            self._text.append(str(parsed.get("text", "")))
            if self._first is None:
                self._first = self._clock() - self._started
                self._queue.append(
                    event("timing", {"first_token_seconds": round(self._first, 3)})
                )
            return
        total = self._clock() - self._started
        content = "".join(self._text)
        summary, detail = render.two_parts(content) if content.strip() else ("", ())
        self._queue.append(
            event(
                "result",
                {
                    "content": content,
                    "summary": summary,
                    "detail": list(detail),
                    "tokens": parsed.get("tokens", {}),
                    "tool_calls": parsed.get("tool_calls", []),
                    "model": parsed.get("model", ""),
                    "first_token_seconds": round(
                        self._first if self._first is not None else total, 3
                    ),
                    "total_seconds": round(total, 3),
                },
            )
        )
        self._finished = True

    def _end(self) -> None:
        if self._ended:
            return
        self._ended = True
        closer = getattr(self._upstream, "close", None)
        try:
            if callable(closer):
                closer()
        finally:
            self._on_end()

    def close(self) -> None:
        """Stop: close the connection to the server or to Ollama, and end the run."""
        self._finished = True
        self._queue.clear()
        self._end()


def routes(playground: Playground) -> tuple[dict[str, Route], dict[str, Route]]:
    """The Playground's routes: its screen, the three trials, and leaving."""

    def trial(kind: str) -> Route:
        return lambda call: playground.run(kind, call.json())

    def any_trial(call: Call) -> Response:
        body = call.json()
        kind = body.get("kind")
        if not isinstance(kind, str):
            raise BadRequest("the trial is route, chat or tools")
        return playground.run(kind, body)

    get: dict[str, Route] = {
        "/api/playground": lambda call: json_answer(playground.screen()),
    }
    post: dict[str, Route] = {
        "/api/playground/run": any_trial,
        "/api/playground/route": trial("route"),
        "/api/playground/chat": trial("chat"),
        "/api/playground/tools": trial("tools"),
        "/api/playground/leave": lambda call: json_answer(playground.leave()),
    }
    return get, post
