"""The deck's WebSocket (DK-4, DK-15): frames as pure functions, a connection over a socket pair."""

from __future__ import annotations

import json
import socket
import struct
import time
from collections.abc import Callable, Iterator

import pytest

from autobot.daemon.websocket import (
    MAX_PAYLOAD,
    OP_BINARY,
    OP_CLOSE,
    OP_PING,
    OP_PONG,
    OP_TEXT,
    Frame,
    Message,
    ProtocolError,
    WebSocketConnection,
    accept_key,
    build_frame,
    parse_frame,
)

MASK = b"\x37\xfa\x21\x3d"
# One listener frame: 1,280 samples of 16 bits.
LISTENER_FRAME = bytes(range(256)) * 10
# How long a test waits for the connection's threads, in seconds.
PATIENCE = 5.0


def test_the_handshake_answers_the_rfcs_own_example() -> None:
    assert accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


# --- frames ---------------------------------------------------------------------


def test_the_rfcs_own_frames_are_read_and_written() -> None:
    # RFC 6455 section 5.7: "Hello", unmasked from a server and masked from a client.
    unmasked = bytes.fromhex("810548656c6c6f")
    masked = bytes.fromhex("818537fa213d7f9f4d5158")
    assert build_frame(OP_TEXT, b"Hello") == unmasked
    assert build_frame(OP_TEXT, b"Hello", mask=MASK) == masked
    assert parse_frame(masked) == (Frame(OP_TEXT, b"Hello", masked=True), 11)
    assert parse_frame(unmasked, require_mask=False) == (Frame(OP_TEXT, b"Hello"), 7)


def test_a_masked_text_frame_round_trips() -> None:
    text = "wake — autobot".encode()
    frame = build_frame(OP_TEXT, text, mask=MASK)
    assert text not in frame
    parsed = parse_frame(frame)
    assert parsed is not None
    assert parsed == (Frame(OP_TEXT, text, masked=True), len(frame))


def test_a_listener_frame_round_trips_both_ways() -> None:
    assert len(LISTENER_FRAME) == 2560
    from_page = build_frame(OP_BINARY, LISTENER_FRAME, mask=MASK)
    assert parse_frame(from_page) == (
        Frame(OP_BINARY, LISTENER_FRAME, masked=True),
        2 + 2 + 4 + 2560,
    )
    to_page = build_frame(OP_BINARY, LISTENER_FRAME)
    assert to_page[:4] == b"\x82\x7e" + struct.pack("!H", 2560)
    assert parse_frame(to_page, require_mask=False) == (
        Frame(OP_BINARY, LISTENER_FRAME),
        4 + 2560,
    )


@pytest.mark.parametrize(
    ("size", "head"),
    [(0, 2), (125, 2), (126, 4), (65535, 4), (65536, 10), (MAX_PAYLOAD, 10)],
)
def test_each_length_form_round_trips(size: int, head: int) -> None:
    payload = bytes(index % 251 for index in range(size))
    for mask in (None, MASK):
        frame = build_frame(OP_BINARY, payload, mask=mask)
        assert len(frame) == head + (4 if mask else 0) + size
        parsed = parse_frame(frame + b"\x81", require_mask=mask is not None)
        assert parsed == (
            Frame(OP_BINARY, payload, masked=mask is not None),
            len(frame),
        )


def test_ping_pong_and_close_round_trip() -> None:
    for opcode, payload in (
        (OP_PING, b"are you there"),
        (OP_PONG, b"are you there"),
        (OP_PING, b""),
        (OP_CLOSE, struct.pack("!H", 1000)),
        (OP_CLOSE, b""),
    ):
        frame = build_frame(opcode, payload, mask=MASK)
        assert parse_frame(frame) == (Frame(opcode, payload, masked=True), len(frame))
        plain = build_frame(opcode, payload)
        assert parse_frame(plain, require_mask=False) == (
            Frame(opcode, payload),
            len(plain),
        )


def test_a_frame_that_is_not_all_there_is_none() -> None:
    for payload in (b"Hello", LISTENER_FRAME, bytes(70000)):
        frame = build_frame(OP_BINARY, payload, mask=MASK)
        for cut in (0, 1, 2, 3, 5, 9, 10, len(frame) - 1):
            assert parse_frame(frame[:cut]) is None, cut
    assert parse_frame(b"") is None


def test_two_frames_in_one_buffer_are_taken_one_at_a_time() -> None:
    first = build_frame(OP_TEXT, b"one", mask=MASK)
    second = build_frame(OP_BINARY, b"two", mask=MASK)
    parsed = parse_frame(first + second)
    assert parsed == (Frame(OP_TEXT, b"one", masked=True), len(first))
    assert parse_frame((first + second)[len(first) :]) == (
        Frame(OP_BINARY, b"two", masked=True),
        len(second),
    )


def with_first_byte(frame: bytes, first: int) -> bytes:
    return bytes([first]) + frame[1:]


def test_what_the_protocol_forbids_is_a_protocol_error() -> None:
    text = build_frame(OP_TEXT, b"Hello", mask=MASK)
    for reserved in (0x40, 0x20, 0x10):
        with pytest.raises(ProtocolError) as refused:
            parse_frame(with_first_byte(text, 0x80 | reserved | OP_TEXT))
        assert refused.value.code == 1002
    for opcode in (0x3, 0x7, 0xB, 0xF):
        with pytest.raises(ProtocolError) as refused:
            parse_frame(with_first_byte(text, 0x80 | opcode))
        assert refused.value.code == 1002
    # A frame from the page that is not masked.
    with pytest.raises(ProtocolError) as refused:
        parse_frame(build_frame(OP_TEXT, b"Hello"))
    assert refused.value.code == 1002
    # A ping too long to be one.
    long_ping = with_first_byte(build_frame(OP_BINARY, bytes(126), mask=MASK), 0x89)
    with pytest.raises(ProtocolError):
        parse_frame(long_ping)
    with pytest.raises(ProtocolError):
        build_frame(OP_PING, bytes(126))
    with pytest.raises(ProtocolError):
        build_frame(0x3, b"")
    with pytest.raises(ProtocolError):
        build_frame(OP_TEXT, b"", mask=b"abc")


def test_a_fragmented_message_is_refused_with_1003() -> None:
    text = build_frame(OP_TEXT, b"Hel", mask=MASK)
    # The first fragment: FIN is not set.
    with pytest.raises(ProtocolError) as refused:
        parse_frame(with_first_byte(text, OP_TEXT))
    assert refused.value.code == 1003
    # A continuation, with or without FIN.
    for first in (0x80, 0x00):
        with pytest.raises(ProtocolError) as refused:
            parse_frame(with_first_byte(text, first))
        assert refused.value.code == 1003


def test_a_payload_over_the_cap_is_refused_from_its_head_alone() -> None:
    head = b"\x82\xff" + struct.pack("!Q", MAX_PAYLOAD + 1)
    with pytest.raises(ProtocolError) as refused:
        parse_frame(head)
    assert refused.value.code == 1009
    with pytest.raises(ProtocolError):
        build_frame(OP_BINARY, bytes(MAX_PAYLOAD + 1))
    with pytest.raises(ProtocolError):
        parse_frame(build_frame(OP_BINARY, bytes(300), mask=MASK), max_payload=299)


# --- a connection, over a socket pair: no port ----------------------------------


class Page:
    """The page's end of a socket pair: it writes masked frames and reads plain ones."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.sock.settimeout(PATIENCE)
        self._buffer = b""

    def send(self, opcode: int, payload: bytes) -> None:
        self.sock.sendall(build_frame(opcode, payload, mask=MASK))

    def frame(self) -> Frame | None:
        """The next frame from the daemon; None when it hung up."""
        while True:
            parsed = parse_frame(self._buffer, require_mask=False)
            if parsed is not None:
                frame, used = parsed
                self._buffer = self._buffer[used:]
                return frame
            chunk = self.sock.recv(65536)
            if not chunk:
                return None
            self._buffer += chunk


def until(condition: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + PATIENCE
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def next_message(connection: WebSocketConnection) -> Message:
    found: list[Message] = []

    def took() -> bool:
        message = connection.receive()
        if message is not None:
            found.append(message)
        return bool(found)

    assert until(took)
    return found[0]


@pytest.fixture
def pair() -> Iterator[tuple[WebSocketConnection, Page]]:
    ours, theirs = socket.socketpair()
    connection = WebSocketConnection(ours)
    page = Page(theirs)
    try:
        yield connection, page
    finally:
        connection.close()
        theirs.close()
        assert until(lambda: ours.fileno() == -1)


def test_text_and_binary_from_the_page_are_received(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    assert connection.receive() is None
    connection.start()
    page.send(OP_TEXT, json.dumps({"type": "mic", "on": True}).encode())
    page.send(OP_BINARY, LISTENER_FRAME)
    first = next_message(connection)
    assert first.kind == "text"
    assert isinstance(first.data, str)
    assert json.loads(first.data) == {"type": "mic", "on": True}
    assert next_message(connection) == Message("binary", LISTENER_FRAME)
    assert connection.receive() is None
    assert not connection.closed


def test_binary_goes_to_on_binary_when_it_is_set(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    heard: list[bytes] = []
    connection.on_binary = heard.append
    connection.start()
    # Two frames in one write, and a third split across two.
    third = build_frame(OP_BINARY, b"three", mask=MASK)
    page.sock.sendall(
        build_frame(OP_BINARY, LISTENER_FRAME, mask=MASK)
        + build_frame(OP_BINARY, b"two", mask=MASK)
        + third[:4]
    )
    page.sock.sendall(third[4:])
    page.send(OP_TEXT, b'{"type":"tap"}')
    assert next_message(connection) == Message("text", '{"type":"tap"}')
    assert heard == [LISTENER_FRAME, b"two", b"three"]
    assert connection.receive() is None


def test_what_is_sent_reaches_the_page_unmasked(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    connection.start()
    connection.send_json({"type": "state", "state": "listening", "word": "café"})
    connection.send_binary(LISTENER_FRAME)
    first = page.frame()
    assert first is not None and first.opcode == OP_TEXT and not first.masked
    assert json.loads(first.payload) == {
        "type": "state",
        "state": "listening",
        "word": "café",
    }
    assert page.frame() == Frame(OP_BINARY, LISTENER_FRAME)


def test_a_ping_is_answered_with_a_pong(pair: tuple[WebSocketConnection, Page]) -> None:
    connection, page = pair
    connection.start()
    page.send(OP_PING, b"are you there")
    assert page.frame() == Frame(OP_PONG, b"are you there")
    # A pong from the page is nothing to answer.
    page.send(OP_PONG, b"")
    page.send(OP_TEXT, b"after")
    assert next_message(connection) == Message("text", "after")
    assert not connection.closed


def test_a_full_outgoing_queue_closes_the_connection() -> None:
    ours, theirs = socket.socketpair()
    try:
        # Not started: nothing drains the queue, as with a page that reads nothing.
        connection = WebSocketConnection(ours, queue_size=4)
        for _ in range(4):
            connection.send_binary(b"speech")
        assert not connection.closed
        connection.send_binary(b"one too many")
        assert connection.closed
        # Sending to a closed connection is nothing, and never raises.
        connection.send_json({"type": "state"})
        connection.send_binary(b"more")
        connection.close()
        assert ours.fileno() == -1
    finally:
        theirs.close()


def test_a_page_that_stops_reading_is_dropped_and_never_waited_on() -> None:
    ours, theirs = socket.socketpair()
    try:
        connection = WebSocketConnection(ours, queue_size=8)
        connection.start()
        chunk = bytes(MAX_PAYLOAD)
        started = time.monotonic()
        sent = 0
        while not connection.closed and sent < 10_000:
            connection.send_binary(chunk)
            sent += 1
        assert connection.closed
        # No send waited for the page.
        assert time.monotonic() - started < PATIENCE
    finally:
        theirs.close()


def test_a_close_from_the_page_is_answered_and_marks_it_closed(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    connection.start()
    page.send(OP_CLOSE, struct.pack("!H", 1001))
    assert page.frame() == Frame(OP_CLOSE, struct.pack("!H", 1001))
    assert page.frame() is None
    assert until(lambda: connection.closed)


def test_a_page_that_hangs_up_marks_it_closed(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    connection.start()
    page.sock.close()
    assert until(lambda: connection.closed)
    connection.send_json({"type": "state"})


def test_closing_sends_what_is_queued_then_a_close_frame(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair
    connection.start()
    connection.send_json({"type": "error", "message": "opened elsewhere"})
    connection.close(1001)
    assert connection.closed
    first = page.frame()
    assert first is not None and first.opcode == OP_TEXT
    assert page.frame() == Frame(OP_CLOSE, struct.pack("!H", 1001))
    assert page.frame() is None


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        # A fragment: FIN is not set.
        (with_first_byte(build_frame(OP_TEXT, b"Hel", mask=MASK), OP_TEXT), 1003),
        # A frame that is not masked.
        (build_frame(OP_TEXT, b"Hello"), 1002),
        # An opcode there is none of.
        (with_first_byte(build_frame(OP_TEXT, b"x", mask=MASK), 0x83), 1002),
        # Text that is not UTF-8.
        (build_frame(OP_TEXT, b"\xff\xfe", mask=MASK), 1007),
        # More than the cap, said in the frame's head.
        (b"\x82\xff" + struct.pack("!Q", MAX_PAYLOAD + 1), 1009),
    ],
)
def test_a_protocol_error_closes_with_its_code(
    pair: tuple[WebSocketConnection, Page], raw: bytes, code: int
) -> None:
    connection, page = pair
    connection.start()
    page.sock.sendall(raw)
    assert page.frame() == Frame(OP_CLOSE, struct.pack("!H", code))
    assert until(lambda: connection.closed)
    assert connection.receive() is None


def test_a_handler_that_fails_closes_the_connection(
    pair: tuple[WebSocketConnection, Page],
) -> None:
    connection, page = pair

    def broken(data: bytes) -> None:
        raise RuntimeError("no session")

    connection.on_binary = broken
    connection.start()
    page.send(OP_BINARY, b"frame")
    assert page.frame() == Frame(OP_CLOSE, struct.pack("!H", 1011))
    assert until(lambda: connection.closed)


def test_messages_nobody_takes_are_bounded() -> None:
    ours, theirs = socket.socketpair()
    try:
        connection = WebSocketConnection(ours, queue_size=4)
        page = Page(theirs)
        connection.start()
        for number in range(10):
            page.send(OP_TEXT, str(number).encode())
        page.send(OP_PING, b"done")
        assert page.frame() == Frame(OP_PONG, b"done")
        kept = []
        while (message := connection.receive()) is not None:
            kept.append(message.data)
        assert kept == ["6", "7", "8", "9"]
    finally:
        connection.close()
        theirs.close()
