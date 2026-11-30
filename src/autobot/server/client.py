"""The NUC's client of the inference server: one method to an endpoint (IS-4, IS-13).

`ServerClient` speaks the contract of `autobot.server.contract` to the
server at `[server] url`, over the standard library's `http.client`, with
the shared bearer token on every request. The token is read from `[server]
token_file` for each call and is never logged or put in a message.

The NUC never depends on the server, so every call has its short timeout
from `[server]` (IS-4):

| Call | Timeout |
| --- | --- |
| `health` | `health_timeout` |
| `stt` | `stt_timeout_base` plus `stt_timeout_per_second` per second of audio |
| `route` | `route_timeout` |
| `chat` | `chat_timeout` |
| `stream_chat` | `chat_first_token_timeout` to the first token, `chat_timeout` in all |
| `stream_tts` | `tts_timeout_base` to the first chunk, the base plus `tts_timeout_per_char` a character in all, `tts_chunk_timeout` between two chunks |

A timeout, a refused connection, a status other than `200`, an answer that
is not the contract's shape, a missing token: each is one `ServerUnavailable`
whose message is one line. The request is not tried again; the caller falls
back at once.

**Closing what is in flight (EC-10, EC-11).** The client takes an
`InFlight` registry, and each `stt`, `route`, `chat`, `stream_chat` and
`stream_tts` call registers its connection there as soon as the socket is open. From any
thread, `InFlight.close_all()` shuts every one of them down, and the call
it interrupts ends in `ServerUnavailable("cancelled")`, which nothing tries
again. Closing the connection is the cancel: the server sees the hang-up
and frees the job. There is no cancel endpoint. The watcher's `health` poll
is not a session's request and is never closed.

Every call blocks, so the face makes it on a worker thread. The `Transport`
protocol is the one place that opens a socket, and what the tests fake.

Only the house's LAN is crossed: the server is the owner's own machine and
no cloud service is involved (`CN-1`, `CN-2`, IS-7).
"""

from __future__ import annotations

import contextlib
import http.client
import json
import socket
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Protocol

from autobot.config import ServerConfig
from autobot.server.contract import (
    ChatRequest,
    ChatResponse,
    ContractError,
    Health,
    RouteRequest,
    RouteResponse,
    Shape,
    StreamEvent,
    StreamToken,
    SttRequest,
    SttResponse,
    TtsAudio,
    TtsDone,
    TtsError,
    TtsRequest,
    iter_stream,
    iter_tts_stream,
)
from autobot.server.token import TokenError, read_token

HEALTH_PATH = "/health"
STT_PATH = "/v1/stt"
ROUTE_PATH = "/v1/route"
CHAT_PATH = "/v1/chat"
TTS_PATH = "/v1/tts"

JSON_TYPE = "application/json"
EVENT_STREAM_TYPE = "text/event-stream"

# What a call that `InFlight.close_all` interrupted ends in.
CANCELLED = "cancelled"


class ServerUnavailable(Exception):
    """The server could not answer this request. The message is one line."""


class Connection(Protocol):
    """An open connection to the server, as the registry holds it."""

    def shutdown(self) -> None:
        """Shut the socket down, from any thread; what waits on it returns at once."""
        ...


type Opened = Callable[[Connection], None]


class Call:
    """One request in flight: its connection once open, and whether it was cancelled."""

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock
        self._connection: Connection | None = None
        self._cancelled = False

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def opened(self, connection: Connection) -> None:
        """The transport has opened the socket; shut at once when already cancelled."""
        with self._lock:
            self._connection = connection
            cancelled = self._cancelled
        if cancelled:
            connection.shutdown()

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            connection = self._connection
        if connection is not None:
            connection.shutdown()


class InFlight:
    """The requests in flight to the server, so that all can be closed at once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: set[Call] = set()

    def begin(self) -> Call:
        """A request starts: it is closed by every `close_all` until it ends."""
        call = Call(self._lock)
        with self._lock:
            self._calls.add(call)
        return call

    def end(self, call: Call) -> None:
        """The request has ended, answered or not."""
        with self._lock:
            self._calls.discard(call)

    def close_all(self) -> int:
        """Shut every request in flight down, from any thread; how many there were.

        A request that has not opened its socket yet is shut as soon as it
        does. One that starts after this is not touched.
        """
        with self._lock:
            calls, self._calls = self._calls, set()
        for call in calls:
            call.cancel()
        return len(calls)

    def __len__(self) -> int:
        with self._lock:
            return len(self._calls)


def _unwatched(connection: Connection) -> None:
    """What a request that is never closed does with its connection: nothing."""


class Lines(Protocol):
    """An open streamed answer: its lines as they arrive, and a close."""

    def __iter__(self) -> Iterator[str]: ...

    def close(self) -> None: ...


class Transport(Protocol):
    """What carries a request to the server; `OSError` when it cannot.

    `opened` is given the connection as soon as its socket is open, before
    the request is sent, so that it can be shut down while the answer is
    awaited.
    """

    def send(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
        *,
        opened: Opened,
    ) -> tuple[int, bytes]:
        """The status and the body of the whole answer."""
        ...

    def stream(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
        *,
        opened: Opened,
    ) -> tuple[int, Lines]:
        """The status and the answer's lines; `timeout` bounds each wait for one."""
        ...


class _Socket:
    """An open socket as the registry shuts it down."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock

    def shutdown(self) -> None:
        with contextlib.suppress(OSError):
            self._sock.shutdown(socket.SHUT_RDWR)


def _broken(error: http.client.HTTPException) -> OSError:
    """An answer `http.client` could not read, as the transport's one failure."""
    line = " ".join(str(error).split())
    return OSError(line or type(error).__name__)


class _ReplyLines:
    """The lines of an open `http.client` answer, decoded; closing closes the connection."""

    def __init__(
        self, reply: http.client.HTTPResponse, connection: http.client.HTTPConnection
    ) -> None:
        self._reply = reply
        self._connection = connection

    def __iter__(self) -> Iterator[str]:
        try:
            for line in self._reply:
                yield line.decode("utf-8", errors="replace")
        except http.client.HTTPException as error:
            raise _broken(error) from None

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._reply.close()
        with contextlib.suppress(OSError):
            self._connection.close()


class HttpTransport:
    """The real transport: `http.client`, with no proxy and no retry.

    The socket is opened before the request is sent and handed to `opened`,
    so that another thread can shut it down while the answer is awaited.
    The server is on the LAN: no proxy is ever used.
    """

    def _connect(
        self, url: str, timeout: float, opened: Opened
    ) -> tuple[http.client.HTTPConnection, str]:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        connection: http.client.HTTPConnection
        if parts.scheme == "https":
            connection = http.client.HTTPSConnection(host, parts.port, timeout=timeout)
        elif parts.scheme == "http":
            connection = http.client.HTTPConnection(host, parts.port, timeout=timeout)
        else:
            raise OSError(f"{parts.scheme or 'no'} scheme in the server's url")
        try:
            connection.connect()
        except BaseException:
            connection.close()
            raise
        if connection.sock is not None:
            opened(_Socket(connection.sock))
        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"
        return connection, path

    def send(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
        *,
        opened: Opened,
    ) -> tuple[int, bytes]:
        connection, path = self._connect(url, timeout, opened)
        try:
            connection.request(method, path, body=body, headers=dict(headers))
            reply = connection.getresponse()
            return reply.status, reply.read()
        except http.client.HTTPException as error:
            raise _broken(error) from None
        finally:
            connection.close()

    def stream(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
        *,
        opened: Opened,
    ) -> tuple[int, Lines]:
        connection, path = self._connect(url, timeout, opened)
        try:
            connection.request(method, path, body=body, headers=dict(headers))
            reply = connection.getresponse()
            if reply.status != 200:
                text = reply.read().decode("utf-8", errors="replace")
                connection.close()
                return reply.status, _Text(text)
        except http.client.HTTPException as error:
            connection.close()
            raise _broken(error) from None
        except BaseException:
            connection.close()
            raise
        return reply.status, _ReplyLines(reply, connection)


class _Text:
    """A whole body as lines: what a refused stream answers."""

    def __init__(self, text: str) -> None:
        self._text = text

    def __iter__(self) -> Iterator[str]:
        return iter(self._text.splitlines())

    def close(self) -> None:
        pass


def _why(error: OSError) -> str:
    """An `OSError` from the transport as a few words."""
    if isinstance(error, TimeoutError):
        return "timed out"
    line = " ".join(str(error.strerror or error).split())
    return line or type(error).__name__


def _refusal(status: int, body: bytes) -> str:
    """A status other than 200, with the server's own one-line reason when it gave one."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    reason = data.get("error") if isinstance(data, dict) else None
    line = " ".join(str(reason).split()) if reason else ""
    return f"the server answered {status}{': ' + line if line else ''}"


class ServerClient:
    """The inference server, as the NUC calls it."""

    def __init__(
        self,
        config: ServerConfig,
        transport: Transport | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        in_flight: InFlight | None = None,
    ) -> None:
        self._config = config
        self._transport = transport if transport is not None else HttpTransport()
        self._clock = clock
        self._base = config.url.rstrip("/")
        self._in_flight = in_flight if in_flight is not None else InFlight()

    @property
    def config(self) -> ServerConfig:
        return self._config

    @property
    def in_flight(self) -> InFlight:
        """The registry of this client's requests in flight: `close_all` closes them."""
        return self._in_flight

    def token_trouble(self) -> str:
        """Why the token cannot be used, in one line; empty when it can."""
        try:
            read_token(self._config.token_path)
        except TokenError as error:
            return str(error)
        return ""

    # --- the endpoints ---------------------------------------------------------

    def health(self) -> Health:
        """`GET /health`: what the server can do (IS-11). Never closed by `close_all`."""
        return self._ask(
            Health,
            "GET",
            HEALTH_PATH,
            None,
            self._config.health_timeout,
            watched=False,
        )

    def stt(
        self, audio: bytes, seconds: float, hints: Iterable[str] = ()
    ) -> SttResponse:
        """`POST /v1/stt`: the WAV file `audio`, `seconds` long, transcribed (IS-8)."""
        timeout = (
            self._config.stt_timeout_base
            + self._config.stt_timeout_per_second * max(0.0, seconds)
        )
        request = SttRequest.from_wav(audio, hints)
        return self._ask(SttResponse, "POST", STT_PATH, request, timeout)

    def route(self, request: RouteRequest) -> RouteResponse:
        """`POST /v1/route`: one agent of the request's list, or `none` (IS-9)."""
        return self._ask(
            RouteResponse, "POST", ROUTE_PATH, request, self._config.route_timeout
        )

    def chat(self, request: ChatRequest) -> ChatResponse:
        """`POST /v1/chat`: the model's whole answer (IS-9)."""
        if request.stream:
            raise ValueError("chat takes a request that does not stream")
        return self._ask(
            ChatResponse, "POST", CHAT_PATH, request, self._config.chat_timeout
        )

    def stream_chat(self, request: ChatRequest) -> Iterator[StreamEvent]:
        """`POST /v1/chat` streamed: each token as it comes, then the `done` event.

        `ServerUnavailable` when the first token is later than
        `chat_first_token_timeout`, when the whole answer takes longer than
        `chat_timeout`, when the stream ends without its `done`, or
        `cancelled` when `InFlight.close_all` closed it.
        """
        if not request.stream:
            raise ValueError("stream_chat takes a request that streams")
        started = self._clock()
        first = self._config.chat_first_token_timeout
        body = json.dumps(request.to_json(), ensure_ascii=False).encode("utf-8")
        headers = {**self._headers(), "Accept": EVENT_STREAM_TYPE}
        call = self._in_flight.begin()
        try:
            try:
                status, lines = self._transport.stream(
                    "POST",
                    f"{self._base}{CHAT_PATH}",
                    headers,
                    body,
                    first,
                    opened=call.opened,
                )
            except OSError as error:
                if call.cancelled:
                    raise ServerUnavailable(CANCELLED) from None
                raise ServerUnavailable(f"the server is away: {_why(error)}") from None
            try:
                yield from self._events(call, status, lines, started)
            finally:
                lines.close()
        finally:
            self._in_flight.end(call)

    def _events(
        self, call: Call, status: int, lines: Lines, started: float
    ) -> Iterator[StreamEvent]:
        """The events of an open stream, until its `done`; `cancelled` once closed."""
        try:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED)
            if status != 200:
                raise ServerUnavailable(
                    _refusal(status, "\n".join(lines).encode("utf-8"))
                )
            ended = False
            for event in iter_stream(lines):
                if call.cancelled:
                    raise ServerUnavailable(CANCELLED)
                if self._clock() - started > self._config.chat_timeout:
                    raise ServerUnavailable(
                        f"the chat took over {self._config.chat_timeout:g} s"
                    )
                yield event
                if not isinstance(event, StreamToken):
                    ended = True
                    break
            if not ended:
                if call.cancelled:
                    raise ServerUnavailable(CANCELLED)
                raise ServerUnavailable("the chat ended before it was done")
        except OSError as error:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED) from None
            raise ServerUnavailable(f"the chat stopped: {_why(error)}") from None
        except ContractError as error:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED) from None
            raise ServerUnavailable(str(error)) from None

    def stream_tts(self, text: str, persona: str) -> Iterator[TtsAudio | TtsDone]:
        """`POST /v1/tts`: the sentence's audio, a chunk as it comes, then `done` (MV-1).

        `text` is one sentence, already scrubbed, and `persona` who speaks
        it. `ServerUnavailable` when the first chunk is later than
        `tts_timeout_base`, when two chunks are further apart than
        `tts_chunk_timeout`, when the whole sentence takes longer than the
        base plus `tts_timeout_per_char` a character, when the server
        answers anything but `200` or sends an `error` event, when the
        stream ends without its `done`, or `cancelled` when
        `InFlight.close_all` closed it (MV-16). Nothing is tried again: the
        caller speaks the sentence with piper.
        """
        config = self._config
        started = self._clock()
        limit = config.tts_timeout_base + config.tts_timeout_per_char * len(text)
        request = TtsRequest(text=text, voice=persona)
        body = json.dumps(request.to_json(), ensure_ascii=False).encode("utf-8")
        headers = {**self._headers(), "Accept": EVENT_STREAM_TYPE}
        call = self._in_flight.begin()
        try:
            try:
                status, lines = self._transport.stream(
                    "POST",
                    f"{self._base}{TTS_PATH}",
                    headers,
                    body,
                    # Each wait for a line: the longest gap between two chunks.
                    config.tts_chunk_timeout,
                    opened=call.opened,
                )
            except OSError as error:
                if call.cancelled:
                    raise ServerUnavailable(CANCELLED) from None
                raise ServerUnavailable(f"the server is away: {_why(error)}") from None
            try:
                yield from self._speech(call, status, lines, started, limit)
            finally:
                lines.close()
        finally:
            self._in_flight.end(call)

    def _speech(
        self, call: Call, status: int, lines: Lines, started: float, limit: float
    ) -> Iterator[TtsAudio | TtsDone]:
        """The events of an open `/v1/tts` stream, until its `done`."""
        base = self._config.tts_timeout_base
        try:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED)
            if status != 200:
                raise ServerUnavailable(
                    _refusal(status, "\n".join(lines).encode("utf-8"))
                )
            heard = False
            for event in iter_tts_stream(lines):
                if call.cancelled:
                    raise ServerUnavailable(CANCELLED)
                taken = self._clock() - started
                if not heard and taken > base:
                    raise ServerUnavailable(
                        f"the server's voice took over {base:g} s to start"
                    )
                if taken > limit:
                    raise ServerUnavailable(
                        f"the server's voice took over {limit:g} s for the sentence"
                    )
                if isinstance(event, TtsError):
                    raise ServerUnavailable(f"the server's voice failed: {event.error}")
                heard = True
                yield event
                if isinstance(event, TtsDone):
                    return
            if call.cancelled:
                raise ServerUnavailable(CANCELLED)
            raise ServerUnavailable("the server's voice ended before it was done")
        except OSError as error:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED) from None
            raise ServerUnavailable(
                f"the server's voice stopped: {_why(error)}"
            ) from None
        except ContractError as error:
            if call.cancelled:
                raise ServerUnavailable(CANCELLED) from None
            raise ServerUnavailable(str(error)) from None

    # --- one request -------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        try:
            token = read_token(self._config.token_path)
        except TokenError as error:
            raise ServerUnavailable(str(error)) from None
        return {"Authorization": f"Bearer {token}", "Content-Type": JSON_TYPE}

    def _ask[S: Shape](
        self,
        shape: type[S],
        method: str,
        path: str,
        request: Shape | None,
        timeout: float,
        *,
        watched: bool = True,
    ) -> S:
        body = (
            None
            if request is None
            else json.dumps(request.to_json(), ensure_ascii=False).encode("utf-8")
        )
        headers = self._headers()
        call = self._in_flight.begin() if watched else None
        try:
            status, answer = self._transport.send(
                method,
                f"{self._base}{path}",
                headers,
                body,
                timeout,
                opened=call.opened if call is not None else _unwatched,
            )
        except OSError as error:
            if call is not None and call.cancelled:
                raise ServerUnavailable(CANCELLED) from None
            raise ServerUnavailable(f"the server is away: {_why(error)}") from None
        finally:
            if call is not None:
                self._in_flight.end(call)
        if call is not None and call.cancelled:
            raise ServerUnavailable(CANCELLED)
        if status != 200:
            raise ServerUnavailable(_refusal(status, answer))
        try:
            return shape.from_json(json.loads(answer.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ServerUnavailable(
                f"the server's answer to {path} is not JSON"
            ) from None
        except ContractError as error:
            raise ServerUnavailable(str(error)) from None
