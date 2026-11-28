"""The server's one port: HTTP with JSON, and server-sent events for chat (IS-2).

A standard library `ThreadingHTTPServer`, bound to `0.0.0.0` inside WSL on the
port of `[server] url`, hands every request to `App.handle` and writes back
what it answers (plan choice 1). This module holds the socket and nothing
else: no endpoint, no check and no log line of its own.

A request body is read only up to `MAX_BODY` bytes; a larger one is refused
with `413` before it is read. A streamed response is sent a chunk at a time
until it ends or the NUC hangs up.

The NUC cancels a request by closing its connection (EC-11): there is no
cancel endpoint. While a streamed answer waits for its next token, a
watcher looks at the request's socket for the NUC's hang-up, and closes the
stream as soon as it sees one, which gives the job's place back at once,
not at the next write. The model's own reply is closed once the thread
waiting on it gets its next piece and lets the stream go.
"""

from __future__ import annotations

import contextlib
import os
import select
import socket
import threading
from collections.abc import Callable, Iterable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol

from autobot_server.app import Response

# Every address of the host: the firewall rules, not the bind, keep the port
# to the NUC (IS-13).
BIND_ADDRESS = "0.0.0.0"
# The largest request body read, in bytes: a minute of 16 kHz 16-bit audio,
# base64-encoded, is under 3 MiB.
MAX_BODY = 16 * 1024 * 1024
# How long the watcher waits before it looks again after the NUC sent bytes
# that were not a hang-up, in seconds: well within EC-11's half second.
WATCH_SECONDS = 0.1


class HangUpWatch:
    """Watches a request's socket for the peer's hang-up, on a thread of its own.

    `on_hang_up` runs once, on the watcher's thread, when the peer has closed
    its end. `stop` ends the watch at once and waits for the thread, so that
    `on_hang_up` is never running after it returns.
    """

    def __init__(self, sock: socket.socket, on_hang_up: Callable[[], None]):
        self._sock = sock
        self._fd = sock.fileno()
        self._on_hang_up = on_hang_up
        self._wake_read, self._wake_write = os.pipe()
        self._stopped = threading.Event()
        self.hung_up = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="hang-up-watch", daemon=True
        )

    def start(self) -> HangUpWatch:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stopped.set()
        with contextlib.suppress(OSError):
            os.write(self._wake_write, b"x")
        self._thread.join()
        for descriptor in (self._wake_read, self._wake_write):
            with contextlib.suppress(OSError):
                os.close(descriptor)

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                readable, _, _ = select.select([self._fd, self._wake_read], [], [])
            except (OSError, ValueError):
                return
            if self._stopped.is_set():
                return
            if self._fd not in readable:
                continue
            try:
                peeked = self._sock.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
            except BlockingIOError:
                continue
            except OSError:
                peeked = b""
            if peeked:
                # The NUC sent more than its request: not a hang-up.
                self._stopped.wait(WATCH_SECONDS)
                continue
            self.hung_up.set()
            self._on_hang_up()
            return


class Dispatch(Protocol):
    """What the handler needs of an app: the server's `App`, or the console's."""

    def handle(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: bytes,
        peer: str = "",
    ) -> Response: ...

    def refuse(
        self,
        method: str,
        path: str,
        size: int,
        status: int,
        message: str,
        peer: str = "",
    ) -> Response: ...


class Server(ThreadingHTTPServer):
    """The HTTP server, holding the app every request is handed to."""

    daemon_threads = True

    def __init__(self, app: Dispatch, port: int, address: str = BIND_ADDRESS):
        self.app = app
        super().__init__((address, port), Handler)


class Handler(BaseHTTPRequestHandler):
    """One request: read it, hand it to the app, write the answer."""

    server: Server

    def do_GET(self) -> None:
        self._serve("GET")

    def do_POST(self) -> None:
        self._serve("POST")

    def do_PUT(self) -> None:
        self._serve("PUT")

    def do_DELETE(self) -> None:
        self._serve("DELETE")

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the app writes the one log line of each request (IS-5)."""

    def _serve(self, method: str) -> None:
        app = self.server.app
        # The address the request came from: the admin path checks it (IC-6).
        peer = str(self.client_address[0])
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            self._send(
                app.refuse(method, self.path, 0, 400, "bad Content-Length", peer)
            )
            return
        if length > MAX_BODY:
            self._send(
                app.refuse(
                    method,
                    self.path,
                    length,
                    413,
                    f"the request body is over {MAX_BODY} bytes",
                    peer,
                )
            )
            return
        body = self.rfile.read(length) if length else b""
        headers = {name: value for name, value in self.headers.items()}
        self._send(app.handle(method, self.path, headers, body, peer))

    def _send(self, response: Response) -> None:
        self.send_response(response.status)
        for name, value in response.headers:
            self.send_header(name, value)
        try:
            if isinstance(response.body, bytes):
                self.send_header("Content-Length", str(len(response.body)))
                self.end_headers()
                self.wfile.write(response.body)
                return
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.flush()
            self._stream(response.body)
        except (BrokenPipeError, ConnectionResetError):
            # The NUC hung up, as it does on a timeout (IS-4).
            self.close_connection = True
        finally:
            # A stream gives its job's place back even when it was cut short.
            _close(response.body)

    def _stream(self, body: Iterable[bytes]) -> None:
        """Send the stream a chunk at a time; stop as soon as the NUC hangs up (EC-11)."""
        watch = HangUpWatch(self.connection, lambda: _close(body)).start()
        try:
            for chunk in body:
                if watch.hung_up.is_set():
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        finally:
            watch.stop()
        if watch.hung_up.is_set():
            self.close_connection = True


def _close(body: object) -> None:
    """Close a streamed body, from any thread; a body of bytes has nothing to close."""
    closer = getattr(body, "close", None)
    if callable(closer):
        closer()


def serve(app: Dispatch, port: int, address: str = BIND_ADDRESS) -> Server:
    """The server bound to `address:port`; `serve_forever()` runs it."""
    return Server(app, port, address)
