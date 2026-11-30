"""Ollama as the server's language model runtime (IS-10).

Ollama runs on `GAMEON1` bound to `127.0.0.1` only, behind this server, which
is the only thing the NUC talks to. It is reached at `[server] runtime_url`
with the standard library's `urllib`, on its own HTTP API:

- `GET /api/tags` lists the models it has. The server never pulls one: a
  model Ollama does not have is a not-ready reason that names the
  `ollama pull` the owner runs (IS-10).
- `POST /api/chat` generates. `format` is the JSON schema the answer is
  constrained to (IS-9), `options.num_ctx` the context of `[server]
  llm_context`, and `keep_alive` is `-1`, so the model stays resident
  (IS-24). Thinking is off unless the request's `Sampling` turns it on: a
  routing answer has 1.5 s (IS-4). The other fields of a `Sampling` go
  into `options` (`temperature`, `top_p`, `top_k`, `repeat_penalty`,
  `num_predict`), and one left unset is not sent, so that the model's
  own default applies (IC-8).

The console looks at the runtime through the same client (IC-12): `tags()`
lists the models Ollama holds, `GET /api/ps` the ones loaded with their
VRAM, `POST /api/show` a model's own default parameters. `pull()` is the
one call that fetches anything, `POST /api/pull`, and only the console
makes it, when the owner asks there; closing its iterator closes the
connection, which cancels the pull. The server itself still never pulls.

One request at a time reaches the model: each job admits one running request
(IS-24), and Ollama itself is to run with `OLLAMA_NUM_PARALLEL=1`, which is
a setting of its service and not of a request (`INFRASTRUCTURE.md`).

This is loopback traffic to the owner's own runtime, not a cloud service
(IS-7).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from autobot_server.contract import (
    ROLE_ASSISTANT,
    ROLE_TOOL,
    Message,
    Tokens,
    Tool,
    ToolCall,
)
from autobot_server.job import NotReady
from autobot_server.profiles import (
    DEFAULT_CACHE_TYPE,
    KV_CACHE_BUDGET_MIB,
    Sampling,
    kv_cache_mib,
)
from autobot_server.runtime import Answer, Token, parameters_schema

TAGS_PATH = "/api/tags"
CHAT_PATH = "/api/chat"
PS_PATH = "/api/ps"
SHOW_PATH = "/api/show"
PULL_PATH = "/api/pull"
# IS-10's budget for the language model's weights, in MiB.
WEIGHTS_BUDGET_MIB = 5120
MIB = 1024 * 1024
# The model stays loaded for good (IS-24).
KEEP_ALIVE = -1
# How long the runtime may take to say which models it has, in seconds.
CHECK_TIMEOUT = 5.0
# How long one read of a generation may take, in seconds: the first answer
# after a start waits for the model to load onto the card.
GENERATE_TIMEOUT = 180.0
# A `Sampling`'s fields, as Ollama's `options` names them.
SAMPLING_OPTIONS = (
    ("temperature", "temperature"),
    ("top_p", "top_p"),
    ("top_k", "top_k"),
    ("repeat_penalty", "repeat_penalty"),
    ("max_tokens", "num_predict"),
)
# The tag Ollama gives a model pulled without one.
DEFAULT_TAG = ":latest"


class Reply(Protocol):
    """An open HTTP response: its lines, and a close."""

    def __iter__(self) -> Iterator[bytes]: ...

    def close(self) -> None: ...


# Opens a request to the runtime: URL, JSON body or none, timeout.
type Opener = Callable[[str, bytes | None, float], Reply]


def open_url(url: str, body: bytes | None, timeout: float) -> Reply:
    """`urllib`'s opener: a `GET` without a body, a JSON `POST` with one."""
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
        method="POST" if body is not None else "GET",
    )
    reply: Reply = urllib.request.urlopen(request, timeout=timeout)
    return reply


@dataclass(frozen=True)
class ModelInfo:
    """A model Ollama holds, as `/api/tags` lists it."""

    name: str
    size_bytes: int = 0
    # The model's family, as Ollama names it: `qwen3`.
    family: str = ""
    # Its parameter count, in Ollama's words: `8.2B`.
    parameter_size: str = ""
    # Its quantization: `Q4_K_M`.
    quantization: str = ""


@dataclass(frozen=True)
class LoadedModel:
    """A model Ollama has loaded, and what it takes of the card."""

    name: str
    size_vram_bytes: int = 0


@dataclass(frozen=True)
class PullProgress:
    """One line of a pull: what Ollama is doing, and how far it is.

    `total` and `completed` are bytes of the layer being fetched; both
    are 0 until a line carries them, and keep their last value on a
    line that does not.
    """

    status: str
    total: int = 0
    completed: int = 0


class Pull:
    """A running pull: its progress, a line at a time. Closing it cancels the pull."""

    def __init__(self, reply: Reply, away: Callable[[OSError], str]):
        self._reply = reply
        self._away = away
        self._lines = iter(reply)
        self._total = 0
        self._completed = 0
        self.closed = False

    def __iter__(self) -> Iterator[PullProgress]:
        return self

    def __next__(self) -> PullProgress:
        while not self.closed:
            try:
                line = next(self._lines)
            except StopIteration:
                break
            except OSError as error:
                self.close()
                raise NotReady(self._away(error)) from None
            if not line.strip():
                continue
            try:
                chunk = _chunk(line)
            except NotReady:
                self.close()
                raise
            if "total" in chunk:
                self._total = _count(chunk.get("total"))
                self._completed = _count(chunk.get("completed"))
            return PullProgress(
                str(chunk.get("status", "")), self._total, self._completed
            )
        self.close()
        raise StopIteration

    def close(self) -> None:
        """Close the connection to Ollama, which stops the pull."""
        if not self.closed:
            self.closed = True
            self._reply.close()


def fits(info: ModelInfo, context: int, cache_type: str = DEFAULT_CACHE_TYPE) -> bool:
    """Whether the model's weights and a KV cache of `context` fit IS-10's budget.

    The weights are taken as the size of the model on disk, against 5120
    MiB; the cache as `kv_cache_mib` gives it, against 1536 MiB.
    """
    return (
        info.size_bytes <= WEIGHTS_BUDGET_MIB * MIB
        and kv_cache_mib(context, cache_type) <= KV_CACHE_BUDGET_MIB
    )


def parse_parameters(text: str) -> dict[str, str]:
    """The `parameters` text of `/api/show`, a setting to a line, as a mapping.

    A setting given more than once, as `stop` is, keeps every value,
    joined with a comma.
    """
    found: dict[str, str] = {}
    for line in text.splitlines():
        name, _, value = line.strip().partition(" ")
        value = value.strip()
        if not name or not value:
            continue
        found[name] = f"{found[name]}, {value}" if name in found else value
    return found


class Ollama:
    """The language model `model`, served by Ollama at `url`."""

    def __init__(
        self,
        url: str,
        model: str,
        context: int,
        *,
        opener: Opener = open_url,
    ):
        self._url = url.rstrip("/")
        self._model = model
        self._context = context
        self._open = opener

    @property
    def model(self) -> str:
        return self._model

    @property
    def context(self) -> int:
        return self._context

    def configure(self, model: str, context: int) -> None:
        """Serve `model` with `context` from the next request on (IC-6)."""
        self._model = model
        self._context = context

    def check(self) -> None:
        """`NotReady` unless Ollama answers and has the model."""
        names: set[str] = set()
        for entry in self._models(TAGS_PATH):
            names.update(str(entry[key]) for key in ("name", "model") if key in entry)
        wanted = {self._model, f"{self._model}{DEFAULT_TAG}"}
        if not wanted & names:
            raise NotReady(
                f"the runtime does not have the model {self._model}: "
                f"'ollama pull {self._model}' fetches it (the server never pulls)"
            )

    def tags(self) -> tuple[ModelInfo, ...]:
        """The models Ollama holds; `NotReady` when it does not answer."""
        found: list[ModelInfo] = []
        for entry in self._models(TAGS_PATH):
            details = entry.get("details")
            details = details if isinstance(details, dict) else {}
            found.append(
                ModelInfo(
                    name=str(entry.get("name") or entry.get("model") or ""),
                    size_bytes=_count(entry.get("size")),
                    family=str(details.get("family") or ""),
                    parameter_size=str(details.get("parameter_size") or ""),
                    quantization=str(details.get("quantization_level") or ""),
                )
            )
        return tuple(found)

    def ps(self) -> tuple[LoadedModel, ...]:
        """The models Ollama has loaded now, with the VRAM each takes."""
        return tuple(
            LoadedModel(
                name=str(entry.get("name") or entry.get("model") or ""),
                size_vram_bytes=_count(entry.get("size_vram")),
            )
            for entry in self._models(PS_PATH)
        )

    def show(self, tag: str) -> dict[str, str]:
        """The default parameters the model `tag` carries: what applies when none is sent."""
        body = json.dumps({"model": tag}).encode("utf-8")
        data = self._json(SHOW_PATH, body, CHECK_TIMEOUT)
        parameters = data.get("parameters")
        return parse_parameters(parameters) if isinstance(parameters, str) else {}

    def pull(self, tag: str) -> Pull:
        """Fetch the model `tag` into Ollama, yielding its progress.

        Only the console calls this, when the owner asks for a model
        (IC-12). Closing what it returns cancels the pull.
        """
        body = json.dumps({"model": tag, "stream": True}).encode("utf-8")
        return Pull(self._reply(PULL_PATH, body, GENERATE_TIMEOUT), self._away)

    def _models(self, path: str) -> list[dict[str, Any]]:
        models = self._json(path, None, CHECK_TIMEOUT).get("models")
        if not isinstance(models, list):
            return []
        return [entry for entry in models if isinstance(entry, dict)]

    def generate(
        self,
        system: str,
        messages: Sequence[Message],
        schema: dict[str, Any] | None = None,
        tools: Sequence[Tool] = (),
        stream: bool = False,
        sampling: Sampling | None = None,
    ) -> Answer | Iterator[Token]:
        body = self.request_body(system, messages, schema, tools, stream, sampling)
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        reply = self._reply(CHAT_PATH, encoded, GENERATE_TIMEOUT)
        if stream:
            return self._tokens(reply)
        try:
            chunks = [_chunk(line) for line in reply if line.strip()]
        except OSError as error:
            raise NotReady(self._away(error)) from None
        finally:
            reply.close()
        return _answer(chunks)

    def request_body(
        self,
        system: str,
        messages: Sequence[Message],
        schema: dict[str, Any] | None,
        tools: Sequence[Tool],
        stream: bool,
        sampling: Sampling | None = None,
    ) -> dict[str, Any]:
        """The body of `POST /api/chat` for one generation."""
        options: dict[str, Any] = {"num_ctx": self._context}
        for field, option in SAMPLING_OPTIONS if sampling is not None else ():
            value = getattr(sampling, field)
            if value is not None:
                options[option] = value
        body: dict[str, Any] = {
            "model": self._model,
            "messages": ollama_messages(system, messages),
            "stream": stream,
            "think": sampling.think if sampling is not None else False,
            "keep_alive": KEEP_ALIVE,
            "options": options,
        }
        if schema is not None:
            body["format"] = schema
        if tools:
            body["tools"] = [ollama_tool(tool) for tool in tools]
        return body

    def _tokens(self, reply: Reply) -> Iterator[Token]:
        chunks: list[dict[str, Any]] = []
        try:
            for line in reply:
                if not line.strip():
                    continue
                chunk = _chunk(line)
                chunks.append(chunk)
                text = _content(chunk)
                if text:
                    yield Token(text)
        except OSError as error:
            raise NotReady(self._away(error)) from None
        finally:
            reply.close()
        yield Token("", final=_answer(chunks))

    def _reply(self, path: str, body: bytes | None, timeout: float) -> Reply:
        try:
            return self._open(f"{self._url}{path}", body, timeout)
        except urllib.error.HTTPError as error:
            raise NotReady(
                f"the runtime refused {path}: {error.code} {_reason(error)}"
            ) from None
        except OSError as error:
            raise NotReady(self._away(error)) from None

    def _json(self, path: str, body: bytes | None, timeout: float) -> dict[str, Any]:
        reply = self._reply(path, body, timeout)
        try:
            raw = b"".join(reply)
        except OSError as error:
            raise NotReady(self._away(error)) from None
        finally:
            reply.close()
        return _chunk(raw)

    def _away(self, error: OSError) -> str:
        reason = (
            getattr(error, "reason", None) or error.strerror or type(error).__name__
        )
        return f"the runtime at {self._url} is not answering: {reason}"


def ollama_messages(system: str, messages: Iterable[Message]) -> list[dict[str, Any]]:
    """The conversation as Ollama takes it, the system prompt first."""
    sent: list[dict[str, Any]] = []
    if system:
        sent.append({"role": "system", "content": system})
    # The name of each tool call, by its id, for the tool message answering it.
    called: dict[str, str] = {}
    for message in messages:
        entry: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.role == ROLE_ASSISTANT and message.tool_calls:
            entry["tool_calls"] = [
                {"function": {"name": call.name, "arguments": call.arguments}}
                for call in message.tool_calls
            ]
            called.update({call.id: call.name for call in message.tool_calls})
        if message.role == ROLE_TOOL and message.tool_call_id in called:
            entry["tool_name"] = called[message.tool_call_id]
        sent.append(entry)
    return sent


def ollama_tool(tool: Tool) -> dict[str, Any]:
    """One tool as the function schema Ollama takes (IS-21)."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": parameters_schema(tool.parameters),
        },
    }


def _chunk(line: bytes) -> dict[str, Any]:
    try:
        data = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise NotReady("the runtime answered something that is not JSON") from None
    if not isinstance(data, dict):
        raise NotReady("the runtime answered something that is not a JSON object")
    error = data.get("error")
    if error:
        raise NotReady(f"the runtime failed: {str(error).splitlines()[0]}")
    return data


def _content(chunk: dict[str, Any]) -> str:
    message = chunk.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    return content if isinstance(content, str) else ""


def _answer(chunks: Sequence[dict[str, Any]]) -> Answer:
    """The whole answer from every chunk Ollama sent: one, or a stream's."""
    calls: list[ToolCall] = []
    for chunk in chunks:
        message = chunk.get("message")
        found = message.get("tool_calls") if isinstance(message, dict) else None
        for call in found if isinstance(found, list) else ():
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                continue
            arguments = function.get("arguments")
            calls.append(
                ToolCall(
                    id=f"call-{len(calls) + 1}",
                    name=str(function.get("name", "")),
                    arguments=dict(arguments) if isinstance(arguments, dict) else {},
                )
            )
    last = chunks[-1] if chunks else {}
    return Answer(
        content="".join(_content(chunk) for chunk in chunks),
        tool_calls=tuple(calls),
        tokens=Tokens(
            prompt=_count(last.get("prompt_eval_count")),
            completion=_count(last.get("eval_count")),
        ),
    )


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _reason(error: urllib.error.HTTPError) -> str:
    """The runtime's own one-line reason for an HTTP error, when it gave one."""
    try:
        data = json.loads(error.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return str(error.reason)
    reason = data.get("error") if isinstance(data, dict) else None
    return str(reason).splitlines()[0] if reason else str(error.reason)
