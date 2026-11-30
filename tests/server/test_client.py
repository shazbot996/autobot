"""`autobot.server.client`: each endpoint, its timeout and its one failure (IS-4, IS-13)."""

from __future__ import annotations

import http.client
import socket
import threading
from pathlib import Path

import pytest

from autobot.server import ping
from autobot.server.client import (
    CANCELLED,
    HttpTransport,
    InFlight,
    ServerClient,
    ServerUnavailable,
)
from autobot.server.contract import (
    ChatRequest,
    ChatResponse,
    Health,
    Message,
    RouteRequest,
    RouteResponse,
    StreamDone,
    StreamToken,
    SttResponse,
    Tokens,
    TtsAudio,
    TtsDone,
)
from autobot.server.token import (
    NO_TOKEN,
    TokenError,
    main,
    read_token,
)
from autobot.server.token import (
    write_token as save,
)
from server.server_fakes import (
    TOKEN,
    FakeClock,
    FakeConnection,
    FakeTransport,
    Sent,
    client_on,
    example,
    example_text,
    server_config,
    write_token,
)


def chat_request(stream: bool = False) -> ChatRequest:
    return ChatRequest(
        system="You are autobot.",
        messages=(Message(role="user", content="what time is it"),),
        stream=stream,
    )


# --- the endpoints ------------------------------------------------------------


def test_every_request_carries_the_bearer_token_and_its_timeout(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    assert client.health() == Health.from_json(example("health.json"))
    assert client.stt(b"RIFF", 2.0, ("autobot", "weather")) == SttResponse.from_json(
        example("stt-response.json")
    )
    route = RouteRequest.from_json(example("route-request.json"))
    assert client.route(route) == RouteResponse.from_json(
        example("route-response.json")
    )
    assert client.chat(chat_request()) == ChatResponse.from_json(
        example("chat-response.json")
    )
    assert [(sent.method, sent.path, sent.timeout) for sent in transport.sent] == [
        ("GET", "/health", 1.0),
        # 0.5 s plus 0.25 s for each of the clip's two seconds.
        ("POST", "/v1/stt", 1.0),
        ("POST", "/v1/route", 1.5),
        ("POST", "/v1/chat", 30.0),
    ]
    assert all(
        sent.headers["Authorization"] == f"Bearer {TOKEN}" for sent in transport.sent
    )
    assert transport.sent[1].body == {
        "audio_base64": "UklGRg==",
        "hints": ["autobot", "weather"],
    }
    assert transport.sent[2].body == example("route-request.json")


@pytest.mark.parametrize(
    ("error", "line"),
    [
        (TimeoutError("timed out"), "the server is away: timed out"),
        (
            ConnectionRefusedError(111, "Connection refused"),
            "the server is away: Connection refused",
        ),
        (OSError(113, "No route to host"), "the server is away: No route to host"),
    ],
)
def test_a_server_that_does_not_answer_is_one_failure_and_no_retry(
    tmp_path: Path, error: Exception, line: str
) -> None:
    transport = FakeTransport(error=error)
    client = client_on(tmp_path, transport)
    with pytest.raises(ServerUnavailable) as away:
        client.stt(b"RIFF", 1.0)
    assert str(away.value) == line
    assert len(transport.sent) == 1


def test_a_status_other_than_200_says_the_servers_own_reason(tmp_path: Path) -> None:
    transport = FakeTransport(
        answers={
            "/v1/route": (503, {"error": "route is busy: try again in a moment"}),
            "/health": (401, {"error": "missing or wrong bearer token"}),
            "/v1/chat": (502, b"<html>"),
        }
    )
    client = client_on(tmp_path, transport)
    with pytest.raises(ServerUnavailable) as busy:
        client.route(RouteRequest.from_json(example("route-request.json")))
    assert str(busy.value) == (
        "the server answered 503: route is busy: try again in a moment"
    )
    with pytest.raises(ServerUnavailable) as refused:
        client.health()
    assert (
        str(refused.value) == "the server answered 401: missing or wrong bearer token"
    )
    with pytest.raises(ServerUnavailable) as broken:
        client.chat(chat_request())
    assert str(broken.value) == "the server answered 502"
    assert len(transport.sent) == 3


def test_an_answer_that_is_not_the_contract_is_a_failure(tmp_path: Path) -> None:
    transport = FakeTransport(
        answers={"/health": (200, {"server_version": "0.1.0"}), "/v1/stt": (200, b"x")}
    )
    client = client_on(tmp_path, transport)
    with pytest.raises(ServerUnavailable) as wrong:
        client.health()
    assert str(wrong.value) == "Health is missing the field: contract_version"
    with pytest.raises(ServerUnavailable) as garbage:
        client.stt(b"RIFF", 1.0)
    assert str(garbage.value) == "the server's answer to /v1/stt is not JSON"


def test_without_a_token_nothing_is_sent(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = ServerClient(server_config(tmp_path, token=False), transport)
    assert client.token_trouble() == "no server token: run make server-token"
    with pytest.raises(ServerUnavailable) as missing:
        client.health()
    assert str(missing.value) == NO_TOKEN
    assert transport.sent == []


# --- the stream ---------------------------------------------------------------


def test_a_streamed_chat_yields_the_tokens_then_done(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    events = list(client.stream_chat(chat_request(stream=True)))
    assert events == [
        StreamToken(text="It's"),
        StreamToken(text=" a quarter"),
        StreamToken(text=" past three."),
        StreamToken(text=" Anything"),
        StreamToken(text=" else?"),
        StreamDone(model="qwen3:8b", tokens=Tokens(prompt=212, completion=9)),
    ]
    (sent,) = transport.sent
    # Each wait for a line is bounded by the time allowed to the first token.
    assert (sent.path, sent.timeout) == ("/v1/chat", 3.0)
    assert sent.body["stream"] is True
    assert sent.headers["Authorization"] == f"Bearer {TOKEN}"
    assert transport.streams[0].closed


def test_a_first_token_that_is_late_raises(tmp_path: Path) -> None:
    transport = FakeTransport(stream_error=TimeoutError("timed out"))
    client = client_on(tmp_path, transport)
    with pytest.raises(ServerUnavailable) as late:
        list(client.stream_chat(chat_request(stream=True)))
    assert str(late.value) == "the chat stopped: timed out"
    assert transport.streams[0].closed


def test_a_stream_cut_short_or_too_long_raises_after_what_came(tmp_path: Path) -> None:
    transport = FakeTransport(
        stream_lines=["event: token", 'data: {"text": "It\'s"}', "", ""]
    )
    client = client_on(tmp_path, transport)
    events = client.stream_chat(chat_request(stream=True))
    assert next(events) == StreamToken(text="It's")
    with pytest.raises(ServerUnavailable) as cut:
        next(events)
    assert str(cut.value) == "the chat ended before it was done"

    clock = FakeClock()
    transport = FakeTransport()
    client = client_on(tmp_path, transport, clock)
    with pytest.raises(ServerUnavailable) as slow:
        for _event in client.stream_chat(chat_request(stream=True)):
            clock.advance(20.0)
    assert str(slow.value) == "the chat took over 30 s"

    transport = FakeTransport(answers={"/v1/chat": (503, {"error": "chat is busy"})})
    with pytest.raises(ServerUnavailable) as busy:
        list(client_on(tmp_path, transport).stream_chat(chat_request(stream=True)))
    assert str(busy.value) == "the server answered 503: chat is busy"


# --- closing what is in flight (EC-10, EC-11) ------------------------------------


def test_close_all_closes_a_stream_and_it_ends_cancelled(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    events = client.stream_chat(chat_request(stream=True))
    assert next(events) == StreamToken(text="It's")
    assert len(client.in_flight) == 1
    assert client.in_flight.close_all() == 1
    (connection,) = transport.connections
    assert connection.shut
    with pytest.raises(ServerUnavailable) as cancelled:
        next(events)
    assert str(cancelled.value) == CANCELLED
    assert transport.streams[0].closed
    assert len(client.in_flight) == 0
    # Nothing is tried again.
    assert len(transport.sent) == 1


def test_close_all_from_another_thread_while_the_answer_is_awaited(
    tmp_path: Path,
) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    closer = threading.Thread(target=client.in_flight.close_all)

    def hang_up(sent: Sent) -> None:
        # The owner cancels while the server has not answered yet.
        closer.start()
        closer.join()

    transport.on_send = hang_up
    with pytest.raises(ServerUnavailable) as cancelled:
        client.stt(b"RIFF", 1.0)
    assert str(cancelled.value) == CANCELLED
    assert transport.connections[0].shut
    assert transport.paths() == ["/v1/stt"]


def test_a_request_closed_before_its_socket_opened_is_shut_as_it_opens() -> None:
    in_flight = InFlight()
    call = in_flight.begin()
    assert in_flight.close_all() == 1
    connection = FakeConnection()
    call.opened(connection)
    assert connection.shut and call.cancelled
    # A request that starts after the close is not touched.
    later = in_flight.begin()
    fresh = FakeConnection()
    later.opened(fresh)
    assert not fresh.shut and not later.cancelled
    in_flight.end(later)
    assert in_flight.close_all() == 0


def test_route_and_chat_are_closed_and_health_never_is(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    transport.on_send = lambda sent: client.in_flight.close_all()
    with pytest.raises(ServerUnavailable, match=CANCELLED):
        client.route(RouteRequest.from_json(example("route-request.json")))
    with pytest.raises(ServerUnavailable, match=CANCELLED):
        client.chat(chat_request())
    # The watcher's poll is not a session's request.
    assert client.health() == Health.from_json(example("health.json"))
    assert [connection.shut for connection in transport.connections] == [
        True,
        True,
        False,
    ]


def test_clients_given_one_registry_are_closed_together(tmp_path: Path) -> None:
    in_flight = InFlight()
    first, second = FakeTransport(), FakeTransport()
    config = server_config(tmp_path)
    one = ServerClient(config, first, clock=FakeClock(), in_flight=in_flight)
    other = ServerClient(config, second, clock=FakeClock(), in_flight=in_flight)
    assert one.in_flight is other.in_flight is in_flight
    streams = [client.stream_chat(chat_request(stream=True)) for client in (one, other)]
    for events in streams:
        next(events)
    assert in_flight.close_all() == 2
    assert first.connections[0].shut and second.connections[0].shut


def test_the_real_transport_is_interrupted_by_close_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One end of a socket pair stands in for the connection: no port, no network.
    nuc, gameon = socket.socketpair()
    monkeypatch.setattr(
        http.client.HTTPConnection, "connect", lambda self: setattr(self, "sock", nuc)
    )
    hung_up = threading.Event()

    def server() -> None:
        received = b""
        while b"\r\n\r\n" not in received:
            received += gameon.recv(4096)
        gameon.sendall(
            b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n\r\n"
            b'event: token\ndata: {"text": "It\'s"}\n\n'
        )
        # Held before the next token, until the NUC hangs up.
        gameon.settimeout(10.0)
        while gameon.recv(4096):
            pass
        hung_up.set()

    thread = threading.Thread(target=server, daemon=True)
    thread.start()
    client = ServerClient(server_config(tmp_path), HttpTransport(), clock=FakeClock())
    try:
        events = client.stream_chat(chat_request(stream=True))
        assert next(events) == StreamToken(text="It's")
        failed: list[str] = []

        def wait_for_next() -> None:
            try:
                next(events)
            except ServerUnavailable as error:
                failed.append(str(error))

        waiting = threading.Thread(target=wait_for_next, daemon=True)
        waiting.start()
        waiting.join(timeout=0.2)
        # Blocked on the socket for the next token.
        assert waiting.is_alive()
        assert client.in_flight.close_all() == 1
        waiting.join(timeout=5.0)
        assert failed == [CANCELLED]
        assert hung_up.wait(timeout=5.0)
    finally:
        nuc.close()
        gameon.close()


def test_the_two_chat_calls_refuse_the_other_ones_request(tmp_path: Path) -> None:
    client = client_on(tmp_path, FakeTransport())
    with pytest.raises(ValueError, match="does not stream"):
        client.chat(chat_request(stream=True))
    with pytest.raises(ValueError, match="streams"):
        list(client.stream_chat(chat_request()))


# --- the token file -------------------------------------------------------------


def test_the_token_file_must_be_0600_and_hold_a_token(tmp_path: Path) -> None:
    path = write_token(tmp_path)
    assert read_token(path) == TOKEN
    path.chmod(0o644)
    with pytest.raises(TokenError) as loose:
        read_token(path)
    assert "has mode 0644, not 0600" in str(loose.value)
    assert TOKEN not in str(loose.value)
    path.chmod(0o600)
    path.write_text("\n")
    with pytest.raises(TokenError) as empty:
        read_token(path)
    assert str(empty.value) == NO_TOKEN


def test_the_token_is_entered_hidden_and_written_at_0600(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    target = tmp_path / "secrets" / "server-token"
    config.write_text(
        '[host]\n[audio]\ninput_device = "pipewire"\noutput_device = "pipewire"\n'
        '[[wake_phrases]]\nphrase = "autobot"\nkind = "text_match"\ntarget = "ack"\n'
        f'[server]\ntoken_file = "{target}"\n'
    )
    monkeypatch.setenv("AUTOBOT_CONFIG", str(config))
    assert main(prompt=lambda _question: "  entered-by-the-owner \n") == 0
    assert read_token(target) == "entered-by-the-owner"
    assert target.stat().st_mode & 0o777 == 0o600
    printed = capsys.readouterr()
    assert str(target) in printed.out
    assert "entered-by-the-owner" not in printed.out + printed.err
    # Nothing that is not one token is written.
    assert main(prompt=lambda _question: "two words") == 1
    assert main(prompt=lambda _question: "") == 1
    assert read_token(target) == "entered-by-the-owner"
    save(target, "another")
    assert read_token(target) == "another"


# --- make server-ping -----------------------------------------------------------


def test_ping_prints_up_and_the_contract_version(tmp_path: Path) -> None:
    config = server_config(tmp_path)
    watch = ping.ping(config, FakeTransport())
    lines = ping.describe(config, watch)
    assert lines[0] == "up"
    assert lines[1] == (
        "server: http://192.168.86.53:8300, version 0.1.0, contract 1.1"
    )
    assert "  stt   large-v3-turbo: ready" in lines
    assert lines[-1] == "gpu: 7650 MiB used, 3360 MiB free"


def test_ping_says_why_the_server_is_not_up(tmp_path: Path) -> None:
    config = server_config(tmp_path)
    away = ping.ping(config, FakeTransport(error=TimeoutError("timed out")))
    assert ping.describe(config, away)[0] == "down: the server is away: timed out"

    health = example("health.json")
    health["jobs"]["chat"] = {"ready": False, "model": "", "reason": "loading"}
    degraded = ping.ping(config, FakeTransport(answers={"/health": (200, health)}))
    lines = ping.describe(config, degraded)
    assert lines[0] == "degraded: chat not ready (loading)"
    assert "  chat  : not ready: loading" in lines

    health = example("health.json")
    health["contract_version"] = "2"
    other = ping.ping(config, FakeTransport(answers={"/health": (200, health)}))
    assert ping.describe(config, other)[0] == "down: contract 2 is not 1.2"

    no_token = server_config(tmp_path / "none", token=False)
    assert ping.describe(no_token, ping.ping(no_token, FakeTransport()))[0] == (
        "down: no server token: run make server-token"
    )
    off = server_config(tmp_path, enabled=False)
    assert ping.describe(off, ping.ping(off, FakeTransport()))[0] == (
        "off: [server] enabled is false"
    )


# --- Mother's voice: `stream_tts` and its three timeouts (MV-1, MV-16) ----------------

SENTENCE = "It is a quarter past three."


def test_a_spoken_sentence_yields_its_chunks_then_done(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    events = list(client.stream_tts(SENTENCE, "mother"))
    assert [type(event) for event in events] == [TtsAudio, TtsAudio, TtsDone]
    first, second, done = events
    assert isinstance(first, TtsAudio) and first.sample_rate == 24000
    assert isinstance(second, TtsAudio) and second.sample_rate == 0
    assert len(first.samples) == 12
    assert isinstance(done, TtsDone) and done.voice == "af_heart"
    (sent,) = transport.sent
    # Each wait for a line is bounded by the longest gap between two chunks.
    assert (sent.method, sent.path, sent.timeout) == ("POST", "/v1/tts", 0.5)
    assert sent.body == {"text": SENTENCE, "voice": "mother", "format": "pcm16"}
    assert sent.headers["Authorization"] == f"Bearer {TOKEN}"
    assert transport.streams[0].closed
    assert len(client.in_flight) == 0


def test_a_first_chunk_later_than_the_base_is_one_failure(tmp_path: Path) -> None:
    clock = FakeClock()
    # The first chunk's line comes 0.6 s after the request: over the 0.5 s base.
    transport = FakeTransport(
        on_line=lambda number: clock.advance(0.6 if number == 0 else 0)
    )
    client = client_on(tmp_path, transport, clock)
    with pytest.raises(ServerUnavailable) as late:
        list(client.stream_tts(SENTENCE, "mother"))
    assert str(late.value) == "the server's voice took over 0.5 s to start"
    assert transport.streams[0].closed and len(client.in_flight) == 0
    assert len(transport.sent) == 1


def test_a_gap_over_the_chunk_timeout_is_one_failure_after_what_came(
    tmp_path: Path,
) -> None:
    # The socket waits `tts_chunk_timeout` for the second chunk, and gives up.
    transport = FakeTransport(
        stream_error=TimeoutError("timed out"), stream_error_after=3
    )
    client = client_on(tmp_path, transport, tts_chunk_timeout=0.25)
    events = client.stream_tts(SENTENCE, "mother")
    assert isinstance(next(events), TtsAudio)
    with pytest.raises(ServerUnavailable) as gap:
        next(events)
    assert str(gap.value) == "the server's voice stopped: timed out"
    assert transport.sent[0].timeout == 0.25
    assert transport.streams[0].closed and len(client.in_flight) == 0


def test_a_sentence_over_its_per_character_budget_is_one_failure(
    tmp_path: Path,
) -> None:
    clock = FakeClock()
    # 27 characters: 0.5 + 27 x 0.01 = 0.77 s in all. Each line takes 0.1 s.
    transport = FakeTransport(on_line=lambda number: clock.advance(0.1))
    client = client_on(tmp_path, transport, clock)
    assert len(SENTENCE) == 27
    events = client.stream_tts(SENTENCE, "mother")
    assert isinstance(next(events), TtsAudio)
    assert isinstance(next(events), TtsAudio)
    with pytest.raises(ServerUnavailable) as slow:
        next(events)
    assert str(slow.value) == "the server's voice took over 0.77 s for the sentence"
    assert transport.streams[0].closed and len(client.in_flight) == 0
    # A longer sentence has longer: the same pace is within its budget.
    clock = FakeClock()
    transport = FakeTransport(on_line=lambda number: clock.advance(0.1))
    client = client_on(tmp_path, transport, clock)
    assert len(list(client.stream_tts(SENTENCE * 3, "mother"))) == 3


def test_a_refusal_an_error_event_and_a_cut_stream_are_each_one_failure(
    tmp_path: Path,
) -> None:
    busy = FakeTransport(answers={"/v1/tts": (503, {"error": "tts is busy"})})
    with pytest.raises(ServerUnavailable) as refused:
        list(client_on(tmp_path, busy).stream_tts(SENTENCE, "mother"))
    assert str(refused.value) == "the server answered 503: tts is busy"

    failed = FakeTransport(
        stream_lines=["event: error", 'data: {"error": "CUDA out of memory"}', "", ""]
    )
    with pytest.raises(ServerUnavailable) as error:
        list(client_on(tmp_path, failed).stream_tts(SENTENCE, "mother"))
    assert str(error.value) == "the server's voice failed: CUDA out of memory"

    lines = example_text("tts-stream.txt").splitlines()[:3]
    cut = FakeTransport(stream_lines=[*lines, ""])
    events = client_on(tmp_path, cut).stream_tts(SENTENCE, "mother")
    assert isinstance(next(events), TtsAudio)
    with pytest.raises(ServerUnavailable) as ended:
        next(events)
    assert str(ended.value) == "the server's voice ended before it was done"

    away = FakeTransport(error=ConnectionRefusedError(111, "Connection refused"))
    with pytest.raises(ServerUnavailable) as gone:
        list(client_on(tmp_path, away).stream_tts(SENTENCE, "mother"))
    assert str(gone.value) == "the server is away: Connection refused"


def test_close_all_closes_a_spoken_sentence_and_it_ends_cancelled(
    tmp_path: Path,
) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    events = client.stream_tts(SENTENCE, "mother")
    assert isinstance(next(events), TtsAudio)
    assert len(client.in_flight) == 1
    assert client.in_flight.close_all() == 1
    assert transport.connections[0].shut
    with pytest.raises(ServerUnavailable) as cancelled:
        next(events)
    assert str(cancelled.value) == CANCELLED
    assert transport.streams[0].closed and len(client.in_flight) == 0
