"""`autobot_server.http`: a streamed answer, and the NUC hanging up on one (EC-11).

The handler runs on one end of a socket pair and the test is the NUC on the
other: no port is bound and no network is used. The model is a fake that
can be held before its first token.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any, cast

from autobot_server.chat import CHAT_PATH, chat_endpoint
from autobot_server.http import Handler
from autobot_server.runtime import Answer, Token
from tests.server_fakes import TOKEN, FakeRuntime, llm_job, make_app

# EC-11: the job's place is free this soon after the NUC hangs up.
FREED_WITHIN = 0.5


class HeldRuntime(FakeRuntime):
    """A runtime that, once `hold` is set, waits for `go` before its first token."""

    def __init__(self) -> None:
        super().__init__(Answer(content="one two"))
        self.hold = False
        self.waiting = threading.Event()
        self.go = threading.Event()

    def _tokens(self, answer: Answer) -> Iterator[Token]:
        if self.hold:
            self.waiting.set()
            assert self.go.wait(timeout=10.0)
        yield from super()._tokens(answer)


class FakeServer:
    """What the handler reads of its server: the app."""

    def __init__(self, app: object) -> None:
        self.app = app


def request_bytes() -> bytes:
    body = json.dumps(
        {
            "system": "You are autobot.",
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
        }
    ).encode("utf-8")
    head = (
        f"POST {CHAT_PATH} HTTP/1.1\r\n"
        "Host: gameon1\r\n"
        f"Authorization: Bearer {TOKEN}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    )
    return head.encode("ascii") + body


def serve_one(app: object) -> tuple[socket.socket, threading.Thread, socket.socket]:
    """The NUC's end of a socket pair, and the handler serving the other end."""
    nuc, gameon = socket.socketpair()
    server = cast(Any, FakeServer(app))

    def handle() -> None:
        Handler(gameon, ("nuc", 0), server)

    thread = threading.Thread(target=handle, daemon=True)
    thread.start()
    return nuc, thread, gameon


def test_a_stream_is_sent_whole_while_the_nuc_listens() -> None:
    runtime = HeldRuntime()
    job = llm_job("chat", runtime)
    app = make_app(endpoints={CHAT_PATH: chat_endpoint(job, runtime.model)})
    nuc, thread, gameon = serve_one(app)
    try:
        nuc.sendall(request_bytes())
        nuc.settimeout(10.0)
        received = b""
        while b"event: done" not in received or not received.endswith(b"\n\n"):
            piece = nuc.recv(4096)
            assert piece, received
            received += piece
        thread.join(timeout=10.0)
        assert not thread.is_alive()
    finally:
        nuc.close()
        gameon.close()
    text = received.decode("utf-8")
    assert text.startswith("HTTP/1.0 200")
    assert 'event: token\ndata: {"text": "one"}' in text
    assert 'event: token\ndata: {"text": " two"}' in text
    assert job.admitted == 0


def test_a_nuc_that_hangs_up_before_the_first_token_frees_the_job_at_once() -> None:
    runtime = HeldRuntime()
    job = llm_job("chat", runtime)
    app = make_app(endpoints={CHAT_PATH: chat_endpoint(job, runtime.model)})
    runtime.hold = True
    nuc, thread, gameon = serve_one(app)
    try:
        nuc.sendall(request_bytes())
        # The model has been asked and has not given its first token.
        assert runtime.waiting.wait(timeout=10.0)
        assert job.admitted == 1
        nuc.close()
        hung_up = time.monotonic()
        while job.admitted and time.monotonic() - hung_up < 5.0:
            time.sleep(0.005)
        freed = time.monotonic() - hung_up
        assert job.admitted == 0
        assert freed < FREED_WITHIN, f"the job was freed after {freed:.2f} s"
        # A new request is admitted and answered while the first still waits.
        runtime.hold = False
        handled = app.handle(
            "POST",
            CHAT_PATH,
            {"Authorization": f"Bearer {TOKEN}"},
            request_bytes().split(b"\r\n\r\n", 1)[1],
        )
        assert not isinstance(handled.body, bytes)
        assert b"event: done" in b"".join(handled.body)
        assert job.admitted == 0
        # The held model goes on; the handler sends nothing more and ends.
        runtime.go.set()
        thread.join(timeout=10.0)
        assert not thread.is_alive()
        assert job.admitted == 0
    finally:
        runtime.go.set()
        nuc.close()
        gameon.close()


def test_the_handler_gives_the_app_the_peers_address() -> None:
    """The admin path's loopback check is made on the socket's address (IC-6)."""
    seen: list[str] = []

    class Recording:
        def handle(
            self, method: str, path: str, headers: object, body: bytes, peer: str = ""
        ) -> object:
            seen.append(peer)
            return make_app().handle("GET", "/health", {}, b"")

    for address in ("127.0.0.1", "192.168.86.50"):
        nuc, gameon = socket.socketpair()
        server = cast(Any, FakeServer(Recording()))
        head = "POST /admin/hold HTTP/1.1\r\nHost: gameon1\r\nContent-Length: 0\r\n\r\n"
        nuc.sendall(head.encode("ascii"))
        nuc.shutdown(socket.SHUT_WR)
        Handler(gameon, (address, 50000), server)
        nuc.close()
    assert seen == ["127.0.0.1", "192.168.86.50"]
