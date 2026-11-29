"""`python -m autobot.daemon.control` and the `deck-` targets: no daemon is started.

Every way out is a fake: the process `up` starts, the signals, the pid
lookup, the daemon's `/status` answer and the host name. Paths resolve into
a temporary directory, and nothing under `secrets/` is read.
"""

from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest

from autobot.config import repo_root
from autobot.daemon import control

ROOT = repo_root()
NUC = "branch"
ADDRESS = "https://branch.local:8443"
TARGETS = (
    "deck-up",
    "deck-down",
    "deck-status",
    "deck-logs",
    "deck-install",
    "deck-cert",
)

STATUS: dict[str, Any] = {
    "sessions": [
        {"key": "room", "label": "the room", "person": "", "state": "idle"},
        {"key": "aabbccddeeff", "label": "tablet", "person": "ada", "state": "agent"},
    ],
    "devices": [
        {"mac": "aabbccddeeff", "label": "tablet", "person": "ada", "connected": True},
        {"mac": "001122334455", "label": "phone", "person": "", "connected": False},
    ],
    "seen": [{"mac": "665544332211", "at": "2026-11-29T18:00:00", "agent": "Firefox"}],
}


def stub_config() -> Any:
    """The parts of the configuration the control reads."""
    return SimpleNamespace(
        host=SimpleNamespace(nuc_hostname=NUC),
        deck=SimpleNamespace(port=8443, hostnames=("branch.local", "branch.lan")),
    )


@pytest.fixture
def on_nuc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The control on the NUC, in foreground mode, with nothing running."""
    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)
    monkeypatch.setattr(control, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(control, "load_config", stub_config)
    monkeypatch.setattr(socket, "gethostname", lambda: NUC.upper())
    monkeypatch.setattr(control, "unit_installed", lambda: False)
    monkeypatch.setattr(control, "foreground_pid", lambda: None)

    def no_fetch(config: Any) -> dict[str, Any] | None:
        raise AssertionError("the daemon was asked while it does not run")

    monkeypatch.setattr(control, "fetch_status", no_fetch)
    return tmp_path


class FakeDaemon:
    """What `subprocess.Popen` gives `up`: a daemon that logs and stays up."""

    pid = 4242
    started: ClassVar[list[list[str]]]
    lines: ClassVar[tuple[str, ...]] = ()
    alive: ClassVar[bool] = True

    def __init__(self, argv: list[str], **options: Any) -> None:
        type(self).started.append(argv)
        assert options["start_new_session"] is True
        assert options["stdin"] is subprocess.DEVNULL
        for line in self.lines:
            options["stdout"].write(line.encode())
        options["stdout"].flush()
        self.terminated = False

    def poll(self) -> int | None:
        return None if self.alive else 2

    def terminate(self) -> None:
        self.terminated = True


def fake_popen(
    monkeypatch: pytest.MonkeyPatch, lines: tuple[str, ...], alive: bool = True
) -> type[FakeDaemon]:
    class Daemon(FakeDaemon):
        pass

    Daemon.started = []
    Daemon.lines = lines
    Daemon.alive = alive
    daemon = Daemon
    monkeypatch.setattr(subprocess, "Popen", daemon)
    return daemon


# --- up and down ----------------------------------------------------------------


def test_up_in_foreground_mode_writes_the_pid_waits_for_the_ready_line_and_prints_the_address(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run = on_nuc / "run"
    run.mkdir()
    # An earlier run's ready line is not this one's: the wait starts after it.
    (run / "daemon.log").write_text(
        "2026-11-28T09:00:00 daemon: deck: serving https://old.local:1\n"
    )
    daemon = fake_popen(
        monkeypatch,
        (
            "2026-11-29T18:00:00 daemon: starting\n",
            f"2026-11-29T18:00:01 daemon: deck: serving {ADDRESS}\n",
        ),
    )
    assert control.main(["up"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "daemon started (pid 4242); log: run/daemon.log",
        f"deck: serving {ADDRESS}",
    ]
    assert captured.err == ""
    assert (run / "daemon.pid").read_text() == "4242\n"
    assert [argv[1:] for argv in daemon.started] == [["-m", "autobot.daemon"]]


def test_up_says_why_in_one_line_when_the_daemon_dies_at_start(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    refusal = "no deck certificate: run 'make deck-cert' first"
    fake_popen(monkeypatch, (f"2026-11-29T18:00:00 daemon: {refusal}\n",), alive=False)
    assert control.main(["up"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        f"the daemon did not start: 2026-11-29T18:00:00 daemon: {refusal}\n"
    )
    assert not (on_nuc / "run" / "daemon.pid").exists()


def test_up_leaves_a_running_daemon_alone(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    daemon = fake_popen(monkeypatch, ())
    monkeypatch.setattr(control, "foreground_pid", lambda: 77)
    assert control.main(["up"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "daemon already running (pid 77)",
        f"deck: serving {ADDRESS}",
    ]
    assert daemon.started == []


@pytest.mark.parametrize(
    ("command", "what"),
    [
        ("up", "the daemon"),
        ("down", "the daemon"),
        ("reload", "the daemon"),
        ("install", "the daemon service"),
        ("uninstall", "the daemon service"),
        ("enable", "the daemon service"),
        ("disable", "the daemon service"),
    ],
)
def test_off_the_nuc_a_command_is_one_line_and_exit_1(
    command: str,
    what: str,
    on_nuc: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    daemon = fake_popen(monkeypatch, ())
    monkeypatch.setattr(socket, "gethostname", lambda: "laptop")

    def no_signal(pid: int, signum: int) -> None:
        raise AssertionError("a signal was sent off the NUC")

    def no_systemctl(*arguments: str) -> subprocess.CompletedProcess[str]:
        raise AssertionError("systemctl was run off the NUC")

    monkeypatch.setattr(os, "kill", no_signal)
    monkeypatch.setattr(control, "_systemctl", no_systemctl)
    assert control.main([command]) == 1
    captured = capsys.readouterr()
    assert captured.err == f"{what} runs on the NUC only; this host is laptop\n"
    assert captured.out == ""
    assert daemon.started == []
    assert list(on_nuc.iterdir()) == []


def test_down_stops_the_foreground_daemon_and_removes_its_pid_file(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run = on_nuc / "run"
    run.mkdir()
    (run / "daemon.pid").write_text("4242\n")
    running = [True]
    signals: list[tuple[int, int]] = []

    def kill(pid: int, signum: int) -> None:
        signals.append((pid, signum))
        running[0] = False

    monkeypatch.setattr(control, "foreground_pid", lambda: 4242)
    monkeypatch.setattr(control, "is_daemon", lambda pid: running[0])
    monkeypatch.setattr(os, "kill", kill)
    assert control.main(["down"]) == 0
    assert capsys.readouterr().out == "daemon stopped (pid 4242)\n"
    assert signals == [(4242, signal.SIGTERM)]
    assert not (run / "daemon.pid").exists()


def test_down_with_nothing_running_says_so(
    on_nuc: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert control.main(["down"]) == 0
    assert capsys.readouterr().out == "daemon is not running\n"


# --- status ---------------------------------------------------------------------


def test_status_says_when_the_daemon_is_not_running(
    on_nuc: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert control.main(["status"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "daemon: not running",
        "unit:     not installed (foreground mode)",
    ]


def test_status_works_off_the_nuc(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(socket, "gethostname", lambda: "laptop")
    assert control.main(["status"]) == 0
    assert capsys.readouterr().out.startswith("daemon: not running\n")


def test_status_of_a_running_daemon_adds_the_address_the_sessions_and_the_devices(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "foreground_pid", lambda: os.getpid())
    monkeypatch.setattr(control, "fetch_status", lambda config: STATUS)
    assert control.main(["status", "--sample", "0.1"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == (
        f"daemon: running (pid {os.getpid()}; foreground, run/daemon.pid)"
    )
    assert [line.split(":")[0] for line in lines[1:4]] == ["uptime", "cpu", "memory"]
    assert lines[4:] == [
        f"address:  {ADDRESS}",
        "sessions: 2 open",
        "  room  the room  idle",
        "  aabbccddeeff  tablet (ada)  agent",
        "devices:  1 connected of 2 approved",
        "  aabbccddeeff  tablet (ada)",
        "unit:     not installed (foreground mode)",
    ]


def test_status_says_when_the_running_daemon_does_not_answer(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "foreground_pid", lambda: os.getpid())
    monkeypatch.setattr(control, "fetch_status", lambda config: None)
    assert control.main(["status", "--sample", "0.1"]) == 0
    out = capsys.readouterr().out
    assert f"address:  {ADDRESS}\n" in out
    assert "deck:     no answer from /status on 127.0.0.1:8443: see run/daemon.log" in (
        out
    )


def test_status_json_of_a_running_daemon_is_one_object(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[Any] = []

    def fetch(config: Any) -> dict[str, Any]:
        asked.append(config.deck.port)
        return STATUS

    monkeypatch.setattr(control, "foreground_pid", lambda: 4242)
    monkeypatch.setattr(control, "fetch_status", fetch)
    # An empty stand-in, in the temporary directory: only its being there counts.
    (on_nuc / "secrets" / "deck").mkdir(parents=True)
    (on_nuc / "secrets" / "deck" / "ca.crt").touch()
    assert control.main(["status", "--json"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert len(captured.out.splitlines()) == 1
    assert json.loads(captured.out) == {
        "running": True,
        "address": ADDRESS,
        "certificate": True,
        "sessions": STATUS["sessions"],
        "devices": STATUS["devices"],
        "seen": STATUS["seen"],
    }
    assert asked == [8443]


def test_status_json_when_not_running_has_empty_lists(
    on_nuc: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert control.main(["status", "--json"]) == 0
    captured = capsys.readouterr()
    assert len(captured.out.splitlines()) == 1
    assert json.loads(captured.out) == {
        "running": False,
        "address": ADDRESS,
        "certificate": False,
        "sessions": [],
        "devices": [],
        "seen": [],
    }


def test_status_json_of_a_daemon_that_does_not_answer_has_empty_lists(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "foreground_pid", lambda: 4242)
    monkeypatch.setattr(control, "fetch_status", lambda config: None)
    assert control.main(["status", "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["running"] is True
    assert (answer["sessions"], answer["devices"], answer["seen"]) == ([], [], [])


def test_fetch_status_is_none_when_nothing_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No authority's certificate is there, so nothing is connected to.
    monkeypatch.setattr(control, "resolve_repo_path", lambda path: tmp_path / path)

    def no_connection(*arguments: Any, **options: Any) -> socket.socket:
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "create_connection", no_connection)
    assert control.fetch_status(stub_config()) is None


# --- logs -----------------------------------------------------------------------


def test_logs_prints_the_end_of_the_log_anywhere(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(socket, "gethostname", lambda: "laptop")
    assert control.main(["logs"]) == 1
    assert capsys.readouterr().err == (
        "no log yet: run/daemon.log appears after the first 'up'\n"
    )
    (on_nuc / "run").mkdir()
    (on_nuc / "run" / "daemon.log").write_text("one\ntwo\nthree\n")
    assert control.main(["logs", "--lines", "2"]) == 0
    assert capsys.readouterr().out == "two\nthree\n"


# --- reload ---------------------------------------------------------------------


def test_reload_sends_the_daemon_sighup(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    signals: list[tuple[int, int]] = []
    monkeypatch.setattr(control, "foreground_pid", lambda: 4242)
    monkeypatch.setattr(os, "kill", lambda pid, signum: signals.append((pid, signum)))
    assert control.main(["reload"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "daemon told to read the device list again\n"
    assert captured.err == ""
    assert signals == [(4242, signal.SIGHUP)]


def test_reload_refuses_in_one_line_when_nothing_runs(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_signal(pid: int, signum: int) -> None:
        raise AssertionError("a signal was sent")

    monkeypatch.setattr(os, "kill", no_signal)
    assert control.main(["reload"]) == 1
    captured = capsys.readouterr()
    assert captured.err == "the daemon is not running\n"
    assert captured.out == ""


# --- the unit -------------------------------------------------------------------


def test_the_unit_renders_with_the_repo_root_and_starts_after_the_listener() -> None:
    template = (ROOT / control.UNIT_TEMPLATE).read_text(encoding="utf-8")
    unit = control.render_unit(template, Path("/srv/autobot"))
    assert "@REPO_ROOT@" not in unit
    assert "ExecStart=/srv/autobot/.venv/bin/python -m autobot.daemon\n" in unit
    assert "WorkingDirectory=/srv/autobot\n" in unit
    assert "StandardOutput=append:/srv/autobot/run/daemon.log\n" in unit
    after = re.search(r"^After=(.*)$", unit, re.MULTILINE)
    assert after is not None
    assert "autobot-listener.service" in after.group(1).split()
    assert "Restart=on-failure\n" in unit
    assert "RestartPreventExitStatus=2\n" in unit
    assert control.UNIT_NAME == "autobot-daemon.service"


def test_a_repo_path_with_a_space_cannot_be_installed() -> None:
    with pytest.raises(control.ControlError, match="space"):
        control.render_unit("x", Path("/srv/my autobot"))


def test_the_unit_path_follows_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert control.unit_path() == (
        tmp_path / "systemd" / "user" / "autobot-daemon.service"
    )
    assert not control.unit_installed()


def test_install_writes_the_rendered_unit_and_reloads_systemd(
    on_nuc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (on_nuc / "deploy").mkdir()
    (on_nuc / "deploy" / control.UNIT_NAME).write_text(
        (ROOT / control.UNIT_TEMPLATE).read_text(encoding="utf-8")
    )
    (on_nuc / ".venv" / "bin").mkdir(parents=True)
    (on_nuc / ".venv" / "bin" / "python").touch()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(on_nuc / "xdg"))
    ran: list[tuple[str, ...]] = []

    def systemctl(*arguments: str) -> subprocess.CompletedProcess[str]:
        ran.append(arguments)
        return subprocess.CompletedProcess(list(arguments), 0, "", "")

    monkeypatch.setattr(control, "_systemctl", systemctl)
    assert control.main(["install"]) == 0
    installed = on_nuc / "xdg" / "systemd" / "user" / control.UNIT_NAME
    assert f"ExecStart={on_nuc}/.venv/bin/python -m autobot.daemon\n" in (
        installed.read_text()
    )
    assert ran == [("daemon-reload",)]
    assert capsys.readouterr().out.splitlines()[0] == f"unit installed: {installed}"


# --- the daemon package keeps off the listener package (DK-5) -------------------


def test_the_control_imports_nothing_from_the_listener() -> None:
    source = Path(control.__file__).read_text(encoding="utf-8")
    imports = [
        line
        for line in source.splitlines()
        if re.match(r"\s*(from|import)\s", line) and not line.startswith("    python")
    ]
    assert imports
    assert not [line for line in imports if "autobot.listener" in line]
    assert not re.search(r"^\s*(from|import)\s+autobot\.listener", source, re.MULTILINE)


def test_a_process_is_the_daemon_only_by_its_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This test process is not one, and neither is the control itself.
    assert not control.is_daemon(os.getpid())
    assert not control.is_daemon(2**22 + 1)


# --- the Makefile (DK-39) -------------------------------------------------------


def test_a_bare_make_lists_the_six_deck_targets_each_with_a_summary() -> None:
    summary = subprocess.run(
        ["make", "--no-print-directory"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for target in TARGETS:
        assert re.search(rf"^\s*{target}\s+Deck: \S", summary, re.MULTILINE), target
    assert re.search(r"^\s*launch\s+.*Deck screen", summary, re.MULTILINE)


def test_each_deck_target_runs_its_command_behind_the_venv_check() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    commands = (
        "autobot.daemon.control up",
        "autobot.daemon.control down",
        "autobot.daemon.control status",
        "autobot.daemon.control logs $(if $(FOLLOW),--follow)",
        "autobot.daemon.control install",
        "autobot.deck.cert",
    )
    for target, command in zip(TARGETS, commands, strict=True):
        rule = re.search(
            rf"^# --- {target} -+\n(?:#.*\n)*\.PHONY: {target}\n"
            rf"{target}: venv-check ## (.*)\n\t(.*)$",
            makefile,
            re.MULTILINE,
        )
        assert rule is not None, target
        assert rule.group(2) == f"@$(PYTHON) -m {command}"
        # The targets that change something say where they run.
        if target not in ("deck-status", "deck-logs"):
            assert "NUC only" in rule.group(1), target
