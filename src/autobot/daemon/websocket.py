"""The deck's WebSocket, written by hand (DK-4, DK-15; RFC 6455). No framework.

The deck's page holds one connection to the daemon: binary audio both ways
and JSON events both ways (DK-15). The standard library has no WebSocket, and
the deck adds no dependency for one (plan choice 2), so this module is the
protocol: the handshake's answer, the frames, and one connection.

The pure functions are what the tests drive:

- `accept_key` answers a `Sec-WebSocket-Key`.
- `build_frame` writes one frame: text, binary, ping, pong or close.
- `parse_frame` reads one frame from the head of a buffer, or says the buffer
  holds no whole frame yet. What the protocol forbids raises `ProtocolError`,
  which carries the close code to answer with.

A frame from the page must be masked and a frame to the page never is. A
message is one frame: the page sends listener frames of a few kilobytes and
short JSON, so a fragmented message is refused with close code 1003 and not
put together. A payload over 1 MiB is refused.

`WebSocketConnection` runs one connection on two threads. The reader takes
frames off the socket, answers a ping with a pong, hands a binary message to
`on_binary` when that is set, and keeps the other messages for `receive()`.
The writer drains a bounded queue. `send_json` and `send_binary` only put a
frame on that queue and never wait: when it is full the page is too slow to
keep up, and the connection is closed, never waited on. Messages nobody
takes with `receive()` are bounded the same way: the oldest is dropped.

The socket is used without blocking and every read and write of it is made
under one lock, so that the two threads are never inside the TLS layer at
the same moment. Nothing of a message is logged or written (DK-36).
"""

from __future__ import annotations

import base64
import collections
import contextlib
import hashlib
import json
import queue
import select
import socket
import ssl
import struct
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

# The handshake's fixed string (RFC 6455 section 1.3).
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONTINUATION = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA
OPCODES = (OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG)
CONTROL_OPCODES = (OP_CLOSE, OP_PING, OP_PONG)

# The largest payload read or written, in bytes.
MAX_PAYLOAD = 1024 * 1024
# The largest payload of a control frame (RFC 6455 section 5.5).
MAX_CONTROL = 125

# The close codes used (RFC 6455 section 7.4.1).
CLOSE_NORMAL = 1000
CLOSE_PROTOCOL = 1002
CLOSE_UNSUPPORTED = 1003
CLOSE_BAD_DATA = 1007
CLOSE_TOO_BIG = 1009
CLOSE_FAILED = 1011
CLOSE_OVERLOADED = 1013

KIND_TEXT = "text"
KIND_BINARY = "binary"

# How long the threads wait on the socket before they look at the
# connection's state again, in seconds.
POLL_SECONDS = 0.25
# How long one frame may take to leave before the page is given up on, in seconds.
SEND_SECONDS = 5.0
# How long the close frame may take to leave, in seconds.
CLOSE_SECONDS = 1.0
# The most read from the socket at once, in bytes.
READ_BYTES = 65536

# What a socket that does not block raises when it has nothing to give or take.
_NOT_READY = (
    ssl.SSLWantReadError,
    ssl.SSLWantWriteError,
    BlockingIOError,
    InterruptedError,
)


class ProtocolError(Exception):
    """A frame the protocol forbids. `code` is the close code to answer with."""

    def __init__(self, message: str, code: int = CLOSE_PROTOCOL):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Frame:
    """One frame: what it is and what it carries, unmasked."""

    opcode: int
    payload: bytes
    # Whether the frame came masked, as every frame from a page does.
    masked: bool = False


@dataclass(frozen=True)
class Message:
    """One message from the page."""

    kind: str  # "text" or "binary"
    data: str | bytes


def accept_key(key: str) -> str:
    """The `Sec-WebSocket-Accept` that answers a `Sec-WebSocket-Key`."""
    digest = hashlib.sha1((key.strip() + GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def _masked(payload: bytes, mask: bytes) -> bytes:
    """`payload` with the four bytes of `mask` applied; the same call undoes it."""
    size = len(payload)
    if not size:
        return b""
    key = (mask * (size // 4 + 1))[:size]
    mixed = int.from_bytes(payload, "big") ^ int.from_bytes(key, "big")
    return mixed.to_bytes(size, "big")


def build_frame(opcode: int, payload: bytes, *, mask: bytes | None = None) -> bytes:
    """One whole frame. `mask`, four bytes, is given by a client and never by the daemon."""
    if opcode not in OPCODES:
        raise ProtocolError(f"unknown opcode {opcode:#x}")
    size = len(payload)
    if size > MAX_PAYLOAD:
        raise ProtocolError(f"a payload of {size} bytes is too large", CLOSE_TOO_BIG)
    if opcode in CONTROL_OPCODES and size > MAX_CONTROL:
        raise ProtocolError("a control frame carries at most 125 bytes")
    if mask is not None and len(mask) != 4:
        raise ProtocolError("a mask is four bytes")
    mask_bit = 0x80 if mask is not None else 0
    head = bytes([0x80 | opcode])
    if size <= MAX_CONTROL:
        head += bytes([mask_bit | size])
    elif size < 1 << 16:
        head += bytes([mask_bit | 126]) + struct.pack("!H", size)
    else:
        head += bytes([mask_bit | 127]) + struct.pack("!Q", size)
    if mask is None:
        return head + payload
    return head + mask + _masked(payload, mask)


def parse_frame(
    buffer: bytes, *, require_mask: bool = True, max_payload: int = MAX_PAYLOAD
) -> tuple[Frame, int] | None:
    """The frame at the head of `buffer` and the bytes it took; None when it is not all there.

    `require_mask` is the daemon's side: a frame from a page that is not
    masked is a `ProtocolError`. A reserved bit, an unknown opcode, a
    fragment, a control frame over 125 bytes and a payload over
    `max_payload` are too, as soon as the frame's head shows them.
    """
    if len(buffer) < 2:
        return None
    first, second = buffer[0], buffer[1]
    opcode = first & 0x0F
    if first & 0x70:
        raise ProtocolError("a reserved bit is set")
    if opcode == OP_CONTINUATION or (opcode in OPCODES and not first & 0x80):
        raise ProtocolError("a fragmented message is not taken", CLOSE_UNSUPPORTED)
    if opcode not in OPCODES:
        raise ProtocolError(f"unknown opcode {opcode:#x}")
    masked = bool(second & 0x80)
    if require_mask and not masked:
        raise ProtocolError("a frame from the page must be masked")
    size = second & 0x7F
    if opcode in CONTROL_OPCODES and size > MAX_CONTROL:
        raise ProtocolError("a control frame carries at most 125 bytes")
    offset = 2
    if size == 126:
        if len(buffer) < offset + 2:
            return None
        (size,) = struct.unpack_from("!H", buffer, offset)
        offset += 2
    elif size == 127:
        if len(buffer) < offset + 8:
            return None
        (size,) = struct.unpack_from("!Q", buffer, offset)
        offset += 8
    if size > max_payload:
        raise ProtocolError(f"a payload of {size} bytes is too large", CLOSE_TOO_BIG)
    mask = b""
    if masked:
        if len(buffer) < offset + 4:
            return None
        mask = bytes(buffer[offset : offset + 4])
        offset += 4
    if len(buffer) < offset + size:
        return None
    payload = bytes(buffer[offset : offset + size])
    if masked:
        payload = _masked(payload, mask)
    return Frame(opcode, payload, masked), offset + size


def close_payload(code: int) -> bytes:
    """What a close frame carries: its code."""
    return struct.pack("!H", code)


class WebSocketConnection:
    """One page's connection, after the handshake: a reader and a writer thread."""

    def __init__(self, sock: socket.socket | ssl.SSLSocket, *, queue_size: int = 256):
        self._sock = sock
        # The frames waiting to leave; None ends the writer.
        self._outgoing: queue.Queue[bytes | None] = queue.Queue(maxsize=queue_size)
        # The messages `receive()` has not taken yet: the oldest is dropped
        # when nobody takes them.
        self._incoming: collections.deque[Message] = collections.deque(
            maxlen=queue_size
        )
        # Called on the reader thread for each binary message when set;
        # otherwise binary messages go to `receive()`.
        self.on_binary: Callable[[bytes], None] | None = None
        self._closed = threading.Event()
        # Held to change the connection's state.
        self._state = threading.Lock()
        # Held for every read and write of the socket.
        self._io = threading.Lock()
        self._started = False
        # Set when what is queued was thrown away: the frame being written is
        # given up on too.
        self._dropped = threading.Event()
        # The close frame the writer sends last; None when the page is gone.
        self._farewell: bytes | None = None
        self._reader = threading.Thread(
            target=self._read, name="deck-socket-reader", daemon=True
        )
        self._writer = threading.Thread(
            target=self._write, name="deck-socket-writer", daemon=True
        )

    @property
    def closed(self) -> bool:
        """Whether the connection is over: closed here, by the page, or lost."""
        return self._closed.is_set()

    def start(self) -> None:
        """Start the reader and the writer threads."""
        with self._state:
            if self._started or self._closed.is_set():
                return
            self._started = True
        with contextlib.suppress(OSError, ValueError):
            self._sock.setblocking(False)
        self._reader.start()
        self._writer.start()

    def send_json(self, data: Mapping[str, Any]) -> None:
        """Queue `data` as a text message. Thread-safe; never blocks."""
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self._enqueue(build_frame(OP_TEXT, text.encode("utf-8")))

    def send_binary(self, data: bytes) -> None:
        """Queue `data` as a binary message. Thread-safe; never blocks."""
        self._enqueue(build_frame(OP_BINARY, bytes(data)))

    def receive(self) -> Message | None:
        """The next message from the page, or None when there is none. Never blocks."""
        try:
            return self._incoming.popleft()
        except IndexError:
            return None

    def close(self, code: int = CLOSE_NORMAL) -> None:
        """Close the connection: what is queued leaves first, then a close frame."""
        self._finish(build_frame(OP_CLOSE, close_payload(code)), drop=False)

    def _enqueue(self, frame: bytes) -> None:
        if self._closed.is_set():
            return
        try:
            self._outgoing.put_nowait(frame)
        except queue.Full:
            # The page does not keep up: it is dropped, never waited on.
            self._finish(
                build_frame(OP_CLOSE, close_payload(CLOSE_OVERLOADED)), drop=True
            )

    def _finish(self, farewell: bytes | None, *, drop: bool) -> None:
        """Mark the connection closed, once, and end the writer.

        `drop` throws away what is queued; otherwise it is thrown away only
        when the queue has no room for the writer's end mark.
        """
        with self._state:
            if self._closed.is_set():
                return
            self._closed.set()
            self._farewell = farewell
            started = self._started
        while True:
            if drop:
                with contextlib.suppress(queue.Empty):
                    while True:
                        self._outgoing.get_nowait()
            try:
                self._outgoing.put_nowait(None)
                break
            except queue.Full:
                drop = True
        if drop:
            self._dropped.set()
        if not started:
            self._shut()

    def _shut(self) -> None:
        """Let go of the socket."""
        with self._io:
            with contextlib.suppress(OSError, ValueError):
                self._sock.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError, ValueError):
                self._sock.close()

    def _wait(self, *, write: bool = False, seconds: float = POLL_SECONDS) -> None:
        """Wait until the socket can be read, or written when `write`, or for `seconds`."""
        ready: list[Any] = [self._sock]
        idle: list[Any] = []
        try:
            if write:
                select.select(idle, ready, idle, seconds)
            else:
                select.select(ready, idle, idle, seconds)
        except (OSError, ValueError):
            # The socket is gone: the next read or write says so.
            time.sleep(min(seconds, 0.01))

    # --- the writer thread -----------------------------------------------------

    def _write(self) -> None:
        while True:
            frame = self._outgoing.get()
            if frame is None:
                break
            if not self._send(frame, SEND_SECONDS):
                self._finish(None, drop=True)
                self._shut()
                return
        if self._farewell is not None:
            self._send(self._farewell, CLOSE_SECONDS, last=True)
        self._shut()

    def _send(self, frame: bytes, seconds: float, *, last: bool = False) -> bool:
        """Write one whole frame; False when the page did not take it in time.

        A frame that is not the `last` is given up on as soon as the queue
        is dropped. Half a frame may then have left, so nothing follows it.
        """
        view = memoryview(frame)
        deadline = time.monotonic() + seconds
        while view:
            if self._dropped.is_set() and not last:
                return False
            try:
                with self._io:
                    sent = self._sock.send(view)
            except _NOT_READY as waiting:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                # The TLS layer may need to read before it can write.
                reading = isinstance(waiting, ssl.SSLWantReadError)
                self._wait(write=not reading, seconds=min(left, POLL_SECONDS))
                continue
            except (OSError, ValueError):
                return False
            view = view[sent:]
        return True

    # --- the reader thread -----------------------------------------------------

    def _read(self) -> None:
        buffer = bytearray()
        while not self._closed.is_set():
            try:
                with self._io:
                    chunk = self._sock.recv(READ_BYTES)
            except _NOT_READY as waiting:
                self._wait(write=isinstance(waiting, ssl.SSLWantWriteError))
                continue
            except (OSError, ValueError):
                chunk = b""
            if not chunk:
                # The page is gone: there is nobody to say goodbye to.
                self._finish(None, drop=True)
                return
            buffer += chunk
            try:
                self._take(buffer)
            except ProtocolError as refused:
                self.close(refused.code)
                return

    def _take(self, buffer: bytearray) -> None:
        """Act on every whole frame in `buffer`, and take it off."""
        while not self._closed.is_set():
            parsed = parse_frame(bytes(buffer))
            if parsed is None:
                return
            frame, used = parsed
            del buffer[:used]
            self._act(frame)

    def _act(self, frame: Frame) -> None:
        if frame.opcode == OP_PING:
            self._enqueue(build_frame(OP_PONG, frame.payload))
        elif frame.opcode == OP_CLOSE:
            # The page closes: its code is answered, and that is the end.
            code = CLOSE_NORMAL
            if len(frame.payload) >= 2:
                (code,) = struct.unpack_from("!H", frame.payload)
            self.close(code)
        elif frame.opcode == OP_BINARY:
            handler = self.on_binary
            if handler is None:
                self._incoming.append(Message(KIND_BINARY, frame.payload))
                return
            try:
                handler(frame.payload)
            except Exception:  # noqa: BLE001
                raise ProtocolError(
                    "the daemon could not take the message", CLOSE_FAILED
                ) from None
        elif frame.opcode == OP_TEXT:
            try:
                text = frame.payload.decode("utf-8")
            except UnicodeDecodeError:
                raise ProtocolError(
                    "a text message is not UTF-8", CLOSE_BAD_DATA
                ) from None
            self._incoming.append(Message(KIND_TEXT, text))
        # A pong answers nothing here: the deck's round trip is measured in
        # JSON `ping` and `pong` messages (DK-27).
