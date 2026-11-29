"""`autobot.listener.control hold` and `session`: what runs without a listener."""

from __future__ import annotations

import argparse
import os
import signal
from pathlib import Path

import pytest

from autobot.listener import control, service
from autobot.listener.service import Speaking, answer_requests
from autobot.listener.session import SessionCapture


def hold_args(*arguments: str) -> argparse.Namespace:
    return control.build_parser().parse_args(["hold", *arguments])


def test_the_hold_command_takes_seconds_up_to_the_cap() -> None:
    assert hold_args("--seconds", "2.40").seconds == pytest.approx(2.4)
    assert hold_args("--seconds", "60").seconds == 60.0
    for bad in (
        [],
        ["--seconds", "0"],
        ["--seconds", "-1"],
        ["--seconds", "60.01"],
        ["--seconds", "x"],
        ["--seconds", "nan"],
    ):
        with pytest.raises(SystemExit):
            hold_args(*bad)


def test_the_hold_help_lists_the_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        control.main(["hold", "--help"])
    assert exited.value.code == 0
    assert "--seconds S" in capsys.readouterr().out


def test_hold_fails_in_one_line_when_the_listener_is_not_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: None)
    assert control.main(["hold", "--seconds", "2"]) == 1
    captured = capsys.readouterr()
    assert captured.err == "the listener is not running\n"
    assert captured.out == ""
    assert list(tmp_path.iterdir()) == []


def fake_listener(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hold: Speaking,
    session: SessionCapture | None = None,
) -> list[int]:
    """Make `control` see a running listener that answers SIGUSR2 at once."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "listener.sock").touch()
    signals: list[int] = []

    def kill(pid: int, signum: int) -> None:
        assert pid == 4242
        signals.append(signum)
        answer_requests(hold, session, run_dir)

    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: 4242)
    monkeypatch.setattr(control, "is_listener", lambda pid: True)
    monkeypatch.setattr(os, "kill", kill)
    return signals


def waiting(tmp_path: Path) -> list[Path]:
    return service.waiting_requests(tmp_path / "run")


def test_hold_signals_the_listener_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hold = Speaking()
    signals = fake_listener(tmp_path, monkeypatch, hold)
    assert control.main(["hold", "--seconds", "2.40"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "listener holding for 2.4 s"
    assert "listener: hold: 2.4 s" in captured.out
    assert captured.err == ""
    assert signals == [signal.SIGUSR2]
    assert hold.closed
    assert waiting(tmp_path) == []
    # The request went through the request directory, and nothing is left there.
    assert list(service.requests_path(tmp_path / "run").iterdir()) == []


def test_hold_gives_up_when_the_listener_does_not_take_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_listener(tmp_path, monkeypatch, Speaking())
    monkeypatch.setattr(os, "kill", lambda pid, signum: None)
    monkeypatch.setattr(control, "REQUEST_TIMEOUT_SECONDS", 0.2)
    assert control.main(["hold", "--seconds", "1"]) == 1
    assert capsys.readouterr().err == (
        "the listener did not take the hold within 0.2 s\n"
    )
    assert waiting(tmp_path) == []


# --- session keep and session close (edge control plane plan step 7) ---------


def session_args(*arguments: str) -> argparse.Namespace:
    return control.build_parser().parse_args(["session", *arguments])


def test_the_session_command_keeps_with_the_stt_word_or_closes() -> None:
    assert session_args("keep", "--stt", "ready").stt == "ready"
    assert session_args("keep", "--stt", "off").stt == "off"
    assert session_args("close").action == "close"
    for bad in ([], ["keep"], ["keep", "--stt", "maybe"], ["open"]):
        with pytest.raises(SystemExit):
            session_args(*bad)


def test_session_keep_renews_the_listeners_session_and_passes_the_stt_word(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    session = SessionCapture(sample_rate=16000, frame_seconds=0.08)
    session.woke()
    signals = fake_listener(tmp_path, monkeypatch, Speaking(), session)
    assert control.main(["session", "keep", "--stt", "ready"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == (
        "listener told to keep its session open (stt ready)"
    )
    assert captured.err == ""
    assert signals == [signal.SIGUSR2]
    assert session.is_open and session.stt_ready
    assert waiting(tmp_path) == []


def test_session_close_closes_the_listeners_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    session = SessionCapture(sample_rate=16000, frame_seconds=0.08)
    session.woke()
    fake_listener(tmp_path, monkeypatch, Speaking(), session)
    assert control.main(["session", "close"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "listener told to close its session"
    )
    assert not session.is_open


def test_a_session_keep_with_no_session_open_is_logged_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    session = SessionCapture(sample_rate=16000, frame_seconds=0.08)
    fake_listener(tmp_path, monkeypatch, Speaking(), session)
    assert control.main(["session", "keep", "--stt", "off"]) == 0
    assert "session keep refused: no session is open" in capsys.readouterr().out
    assert not session.is_open


def test_session_fails_in_one_line_when_the_listener_is_not_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: None)
    assert control.main(["session", "close"]) == 1
    assert capsys.readouterr().err == "the listener is not running\n"
    assert list(tmp_path.iterdir()) == []


# --- a request names the source it is for (DK-16) ------------------------------------


def sent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Make `control` see a running listener, and keep the text of each request."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "listener.sock").touch()
    requests: list[str] = []

    def kill(pid: int, signum: int) -> None:
        for path in service.waiting_requests(run_dir):
            requests.append(path.read_text().strip())
            path.unlink()

    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: 4242)
    monkeypatch.setattr(control, "is_listener", lambda pid: True)
    monkeypatch.setattr(os, "kill", kill)
    return requests


def test_a_request_without_a_source_is_the_rooms_and_reads_as_it_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = sent(tmp_path, monkeypatch)
    assert control.main(["hold", "--seconds", "2.5"]) == 0
    assert control.main(["session", "keep", "--stt", "ready"]) == 0
    assert control.main(["session", "close"]) == 0
    assert control.main(["hold", "--seconds", "1", "--source", "room"]) == 0
    assert requests == ["hold 2.5", "session keep ready", "session close", "hold 1.0"]


def test_a_request_with_a_source_ends_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = sent(tmp_path, monkeypatch)
    mac = "aabbccddeeff"
    assert control.main(["hold", "--seconds", "2.5", "--source", mac]) == 0
    assert control.main(["session", "keep", "--stt", "off", "--source", mac]) == 0
    assert control.main(["session", "close", "--source", mac.upper()]) == 0
    assert requests == [
        f"hold 2.5 {mac}",
        f"session keep off {mac}",
        f"session close {mac}",
    ]


def test_a_source_that_is_not_one_is_refused_before_anything_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    requests = sent(tmp_path, monkeypatch)
    with pytest.raises(SystemExit):
        control.main(["hold", "--seconds", "1", "--source", "aa:bb:cc:dd:ee:ff"])
    assert "is not a source" in capsys.readouterr().err
    assert requests == []


def test_a_request_for_a_device_reaches_that_devices_gate_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    room, device = Speaking(), Speaking()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "listener.sock").touch()

    def kill(pid: int, signum: int) -> None:
        answer_requests(room, None, run_dir, {"aabbccddeeff": (device, None)})

    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "listener_pid", lambda: 4242)
    monkeypatch.setattr(control, "is_listener", lambda pid: True)
    monkeypatch.setattr(os, "kill", kill)
    assert control.main(["hold", "--seconds", "3", "--source", "aabbccddeeff"]) == 0
    assert device.closed and not room.closed
    assert control.main(["hold", "--seconds", "3"]) == 0
    assert room.closed
