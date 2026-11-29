"""`autobot.listener.events`: the JSON line and the socket's semantics."""

from __future__ import annotations

import io
import json
import socket
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from autobot.listener.detector import WakeEvent
from autobot.listener.events import (
    SOURCE_ROOM,
    AlreadyRunningError,
    Event,
    EventPublisher,
    LevelEvent,
    ReflexEvent,
    ScoreEvent,
    TranscriptEvent,
    TurnEvent,
    to_json_line,
)

from .conftest import FIXED_TIME

EVENT = WakeEvent(
    phrase="autobot", target="ack", kind="text_match", score=0.79, at=FIXED_TIME
)
EXPECTED = {
    "event": "wake",
    "phrase": "autobot",
    "target": "ack",
    "kind": "text_match",
    "score": 0.79,
    "source": "room",
    "at": "2026-11-25T21:30:00.500+00:00",
}
SCORE = ScoreEvent(
    phrase="autobot", kind="openwakeword", score=0.912, stretch=7, at=FIXED_TIME
)
EXPECTED_SCORE = {
    "event": "score",
    "phrase": "autobot",
    "kind": "openwakeword",
    "score": 0.912,
    "stretch": 7,
    "source": "room",
    "at": "2026-11-25T21:30:00.500+00:00",
}


TRANSCRIPT = TranscriptEvent(
    phrase="autobot", kind="text_match", text="Hey autobot.", stretch=7, at=FIXED_TIME
)
EXPECTED_TRANSCRIPT = {
    "event": "transcript",
    "phrase": "autobot",
    "kind": "text_match",
    "text": "Hey autobot.",
    "stretch": 7,
    "source": "room",
    "at": "2026-11-25T21:30:00.500+00:00",
}


def connect(path: Path) -> socket.socket:
    reader = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    reader.settimeout(2.0)
    reader.connect(str(path))
    return reader


def test_the_json_line_is_one_line_with_the_event_fields() -> None:
    line = to_json_line(EVENT)
    assert "\n" not in line
    assert json.loads(line) == EXPECTED


def test_the_json_line_of_a_score_event_carries_its_stretch() -> None:
    line = to_json_line(SCORE)
    assert "\n" not in line
    assert json.loads(line) == EXPECTED_SCORE
    # The field order is part of the documented line.
    assert list(json.loads(line)) == [
        "event",
        "phrase",
        "kind",
        "score",
        "stretch",
        "source",
        "at",
    ]


def test_the_json_line_of_a_transcript_event_carries_its_text_and_stretch() -> None:
    line = to_json_line(TRANSCRIPT)
    assert "\n" not in line
    assert json.loads(line) == EXPECTED_TRANSCRIPT
    # The field order is part of the documented line.
    assert list(json.loads(line)) == [
        "event",
        "phrase",
        "kind",
        "text",
        "stretch",
        "source",
        "at",
    ]


def test_a_detector_with_no_score_for_the_stretch_gives_null() -> None:
    silent = ScoreEvent("autobot", "text_match", None, 3, FIXED_TIME)
    assert json.loads(to_json_line(silent)) == {
        **EXPECTED_SCORE,
        "kind": "text_match",
        "score": None,
        "stretch": 3,
    }
    assert '"score": null' in to_json_line(silent)


def test_a_score_event_goes_to_the_socket_and_not_to_the_log(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    log = io.StringIO()
    with EventPublisher(path, log) as publisher:
        reader = connect(path)
        try:
            publisher.publish(SCORE)
            publisher.publish(EVENT)
            with reader.makefile() as stream:
                assert json.loads(stream.readline()) == EXPECTED_SCORE
                assert json.loads(stream.readline()) == EXPECTED
        finally:
            reader.close()
    # Only the wake reached the log.
    assert [json.loads(line) for line in log.getvalue().splitlines()] == [EXPECTED]


def test_a_transcript_event_goes_to_the_socket_and_not_to_the_log(
    tmp_path: Path,
) -> None:
    path = tmp_path / "listener.sock"
    log = io.StringIO()
    with EventPublisher(path, log) as publisher:
        reader = connect(path)
        try:
            publisher.publish(TRANSCRIPT)
            publisher.publish(SCORE)
            publisher.publish(EVENT)
            with reader.makefile() as stream:
                assert json.loads(stream.readline()) == EXPECTED_TRANSCRIPT
                assert json.loads(stream.readline()) == EXPECTED_SCORE
                assert json.loads(stream.readline()) == EXPECTED
        finally:
            reader.close()
    # Only the wake reached the log.
    assert [json.loads(line) for line in log.getvalue().splitlines()] == [EXPECTED]


REFLEX = ReflexEvent(
    stretch=7, phrase="stop talking", action="quiet", latency_ms=612, at=FIXED_TIME
)
EXPECTED_REFLEX = {
    "event": "reflex",
    "stretch": 7,
    "phrase": "stop talking",
    "action": "quiet",
    "latency_ms": 612,
    "source": "room",
    "at": "2026-11-25T21:30:00.500+00:00",
}


def test_the_json_line_of_a_reflex_event_carries_its_action_and_latency() -> None:
    line = to_json_line(REFLEX)
    assert "\n" not in line
    assert json.loads(line) == EXPECTED_REFLEX
    # The field order is part of the documented line.
    assert list(json.loads(line)) == [
        "event",
        "stretch",
        "phrase",
        "action",
        "latency_ms",
        "source",
        "at",
    ]


def test_a_reflex_event_goes_to_the_socket_and_not_to_the_log(
    tmp_path: Path,
) -> None:
    path = tmp_path / "listener.sock"
    log = io.StringIO()
    with EventPublisher(path, log) as publisher:
        reader = connect(path)
        try:
            publisher.publish(EVENT)
            publisher.publish(REFLEX)
            with reader.makefile() as stream:
                assert json.loads(stream.readline()) == EXPECTED
                assert json.loads(stream.readline()) == EXPECTED_REFLEX
        finally:
            reader.close()
    # Only the wake reached the log.
    assert [json.loads(line) for line in log.getvalue().splitlines()] == [EXPECTED]


def test_publish_with_no_reader_writes_the_log_and_does_not_block(
    tmp_path: Path,
) -> None:
    log = io.StringIO()
    with EventPublisher(tmp_path / "listener.sock", log) as publisher:
        line = publisher.publish(EVENT)
        assert publisher.reader_count == 0
    assert log.getvalue() == line + "\n"
    assert json.loads(log.getvalue()) == EXPECTED


def test_every_connected_reader_gets_every_line(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    with EventPublisher(path, io.StringIO()) as publisher:
        first, second = connect(path), connect(path)
        try:
            publisher.publish(EVENT)
            publisher.publish(EVENT)
            assert publisher.reader_count == 2
            for reader in (first, second):
                with reader.makefile() as stream:
                    assert json.loads(stream.readline()) == EXPECTED
                    assert json.loads(stream.readline()) == EXPECTED
        finally:
            first.close()
            second.close()


def test_a_reader_gets_only_events_published_after_it_connected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "listener.sock"
    with EventPublisher(path, io.StringIO()) as publisher:
        publisher.publish(EVENT)
        reader = connect(path)
        try:
            later = WakeEvent("autobot", "ack", "text_match", 0.9, FIXED_TIME)
            publisher.publish(later)
            assert json.loads(reader.makefile().readline())["score"] == 0.9
        finally:
            reader.close()


def test_a_reader_that_went_away_is_dropped(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    with EventPublisher(path, io.StringIO()) as publisher:
        reader = connect(path)
        publisher.poll()
        assert publisher.reader_count == 1
        reader.close()
        publisher.publish(EVENT)
        publisher.publish(EVENT)
        assert publisher.reader_count == 0


def test_a_reader_that_never_reads_is_dropped_not_waited_for(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    with EventPublisher(path, io.StringIO()) as publisher:
        reader = connect(path)
        try:
            # Far more than a socket buffer holds; publish must keep returning.
            for _ in range(20000):
                publisher.publish(EVENT)
                if publisher.reader_count == 0:
                    break
            assert publisher.reader_count == 0
        finally:
            reader.close()


def test_the_socket_file_is_private_and_removed_on_close(tmp_path: Path) -> None:
    path = tmp_path / "run" / "listener.sock"
    publisher = EventPublisher(path, io.StringIO())
    publisher.open()
    try:
        mode = path.stat().st_mode
        assert stat.S_ISSOCK(mode)
        assert stat.S_IMODE(mode) == 0o600
    finally:
        publisher.close()
    assert not path.exists()


def test_a_stale_socket_file_is_replaced(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    dead.bind(str(path))
    dead.close()
    assert path.exists()
    with EventPublisher(path, io.StringIO()) as publisher:
        reader = connect(path)
        publisher.publish(EVENT)
        assert json.loads(reader.makefile().readline()) == EXPECTED
        reader.close()


def test_a_second_listener_on_a_live_socket_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "listener.sock"
    with EventPublisher(path, io.StringIO()):
        with pytest.raises(AlreadyRunningError, match="already running"):
            EventPublisher(path, io.StringIO()).open()
        # The refusal must not have removed the live socket.
        assert path.exists()


def test_a_transcript_and_a_turn_carry_how_long_ago_the_speech_ended() -> None:
    """`latency_ms`, from the last voiced frame to the publish, as `reflex` has it (MO-12)."""
    from autobot.listener.events import TurnEvent

    at = TRANSCRIPT.at
    turn = json.loads(
        to_json_line(TurnEvent(9, "Why is the sky blue?", "local:tiny.en", at, 412))
    )
    assert turn["latency_ms"] == 412
    assert list(turn) == [
        "event",
        "stretch",
        "text",
        "transcriber",
        "latency_ms",
        "source",
        "at",
    ]
    transcript = json.loads(
        to_json_line(
            TranscriptEvent(
                TRANSCRIPT.phrase,
                TRANSCRIPT.kind,
                TRANSCRIPT.text,
                TRANSCRIPT.stretch,
                at,
                385,
            )
        )
    )
    assert transcript["latency_ms"] == 385
    assert list(transcript) == [
        "event",
        "phrase",
        "kind",
        "text",
        "stretch",
        "latency_ms",
        "source",
        "at",
    ]
    # A maker that does not know the last voiced frame leaves it out.
    assert "latency_ms" not in json.loads(to_json_line(TRANSCRIPT))
    assert TRANSCRIPT.latency_ms is None


# --- every line says who was heard (DK-16) -----------------------------------------


def test_every_event_carries_its_source_and_the_room_is_the_default() -> None:
    events: list[Event] = [
        WakeEvent("autobot", "ack", "text_match", 0.79, FIXED_TIME),
        ScoreEvent("autobot", "text_match", 0.9, 7, FIXED_TIME),
        TranscriptEvent("autobot", "text_match", "Hey autobot.", 7, FIXED_TIME),
        LevelEvent(-31.4, -24.9, FIXED_TIME),
        ReflexEvent(7, "stop talking", "quiet", 612, FIXED_TIME),
        TurnEvent(9, "Echo that.", "local:tiny.en", FIXED_TIME),
    ]
    for event in events:
        assert event.source == SOURCE_ROOM == "room"
        line = json.loads(to_json_line(event))
        assert line["source"] == "room"
        # A device's line names its MAC, and is otherwise the same line.
        device = json.loads(to_json_line(replace(event, source="aabbccddeeff")))
        assert device == {**line, "source": "aabbccddeeff"}


def test_a_turn_names_its_transcriber_apart_from_its_source() -> None:
    turn = TurnEvent(9, "Echo that.", "server:large-v3-turbo", FIXED_TIME, 840)
    assert turn.transcriber == "server:large-v3-turbo"
    line = json.loads(to_json_line(replace(turn, source="aabbccddeeff")))
    assert (line["transcriber"], line["source"]) == (
        "server:large-v3-turbo",
        "aabbccddeeff",
    )
