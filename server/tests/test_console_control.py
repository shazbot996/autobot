"""`autobot_server.console.control`: the `console-*` targets, and the checks for `GAMEON1` (IC-1, IC-22, IC-24)."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from autobot_server.config import ServerSettings, checkout_root
from autobot_server.console import control
from autobot_server.console.__main__ import BIND_ADDRESS, READY_MESSAGE
from autobot_server.control import ControlError, render_unit
from tests.server_fakes import FakeClock

ROOT = checkout_root()
TARGETS = (
    "console-up",
    "console-down",
    "console-status",
    "console-logs",
    "console-install",
)
CHECKS = ("server-test", "server-lint", "server-typecheck")


@pytest.mark.parametrize("command", ["up", "down", "status", "logs", "install"])
def test_every_console_command_refuses_off_the_server_host(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert control.main([command], hostname=lambda: "branch") == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == (
        "the inference server runs on GAMEON1 only; this host is branch"
    )
    assert captured.out == ""


def test_the_unit_is_rendered_from_the_template_for_this_checkout() -> None:
    template = (ROOT / control.UNIT_TEMPLATE).read_text(encoding="utf-8")
    assert "@REPO_ROOT@" in template
    unit = render_unit(template, Path("/home/owner/autobot"))
    assert "@" not in unit
    assert (
        "ExecStart=/home/owner/autobot/.venv-server/bin/python -m autobot_server.console\n"
        in unit
    )
    assert "StandardOutput=append:/home/owner/autobot/run/console.log\n" in unit
    assert "WorkingDirectory=/home/owner/autobot\n" in unit
    assert "Restart=on-failure\n" in unit and "RestartPreventExitStatus=2\n" in unit
    # After the server, and never requiring it (IC-5).
    assert "After=autobot-server.service\n" in unit
    assert not re.search(r"^(Requires|BindsTo|PartOf|Wants)=", unit, re.MULTILINE)
    with pytest.raises(ControlError, match="has a space in it"):
        render_unit(template, Path("/home/the owner/autobot"))


def test_the_unit_and_the_files_are_the_consoles_own() -> None:
    assert control.UNIT_NAME == "autobot-console.service"
    assert (control.PID_FILE, control.LOG_FILE) == (
        Path("run/console.pid"),
        Path("run/console.log"),
    )
    assert control.unit_path().name == "autobot-console.service"
    assert control.CONSOLE_MODULE == "autobot_server.console"
    # The address shown is loopback, on the console's own port.
    assert control.address(ServerSettings()) == f"http://{BIND_ADDRESS}:8301/"
    assert BIND_ADDRESS == "127.0.0.1"


def test_up_waits_for_the_serving_line_and_reports_a_start_that_died(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "run" / "console.log"
    log.parent.mkdir()
    monkeypatch.setattr(control, "resolve_checkout_path", lambda path: tmp_path / path)
    log.write_text(
        f"2026-11-28T15:00:00-05:00 console: {READY_MESSAGE} on http://127.0.0.1:8301/\n"
    )
    control.wait_until_serving(
        0, lambda: True, "the console", sleep=lambda seconds: None
    )
    # A console that died says why: its last line, as when the port is taken.
    offset = log.stat().st_size
    with log.open("a") as handle:
        handle.write("cannot bind port 8301: Address already in use\n")
    with pytest.raises(ControlError) as died:
        control.wait_until_serving(
            offset, lambda: False, "the console", sleep=lambda seconds: None
        )
    assert str(died.value) == (
        "the console did not start: cannot bind port 8301: Address already in use"
    )
    clock = FakeClock()
    with pytest.raises(
        ControlError, match="is not serving after 20 s: see run/console.log"
    ):
        control.wait_until_serving(
            log.stat().st_size,
            lambda: True,
            "the console",
            clock=clock,
            sleep=clock.advance,
        )


def test_a_pid_that_is_not_a_console_is_not_the_console(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(control, "resolve_checkout_path", lambda path: tmp_path / path)
    assert control.foreground_pid() is None
    (tmp_path / "run").mkdir()
    # This test's own process is alive, and is not a console.
    import os

    (tmp_path / "run" / "console.pid").write_text(f"{os.getpid()}\n")
    assert control.foreground_pid() is None
    (tmp_path / "run" / "console.pid").write_text("not a number\n")
    assert control.foreground_pid() is None


def test_the_logs_command_prints_the_end_of_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(control, "resolve_checkout_path", lambda path: tmp_path / path)
    args = control.build_parser().parse_args(["logs", "-n", "2"])
    with pytest.raises(ControlError, match="no log yet: run/console.log appears after"):
        control.cmd_logs(args)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "console.log").write_text("one\ntwo\nthree\n")
    assert control.cmd_logs(args) == 0
    assert capsys.readouterr().out == "two\nthree\n"
    assert control.build_parser().parse_args(["logs", "--follow"]).follow is True


def test_the_bare_make_summary_lists_the_console_targets_and_the_server_checks() -> (
    None
):
    summary = subprocess.run(
        ["make", "--no-print-directory"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for target in (*TARGETS, *CHECKS):
        assert re.search(rf"^\s*{target}\s+GAMEON1: ", summary, re.MULTILINE), target


def test_each_console_target_runs_its_command_behind_the_host_check() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for target, command in zip(
        TARGETS, ("up", "down", "status", "logs", "install"), strict=True
    ):
        rule = re.search(
            rf"^{target}: server-venv-check ## .*\n\t(.*)$", makefile, re.MULTILINE
        )
        assert rule is not None, target
        assert rule.group(1).startswith(
            f"@$(SERVER_PYTHON) -m autobot_server.console.control {command}"
        )
    assert "control logs $(if $(FOLLOW),--follow)" in makefile
    # No target opens the console to the LAN, a tunnel or a firewall.
    console = makefile[
        makefile.index("# --- console") : makefile.index("# --- server-token")
    ]
    assert not re.search(
        r"tunnel|firewall|netsh|0\.0\.0\.0|ufw", console.replace("never reachable", "")
    )


def test_the_three_checks_run_over_the_server_with_its_own_interpreter() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "server-test: server-venv-check" in makefile
    assert "\t$(SERVER_PYTHON) -m pytest server/tests\n" in makefile
    assert "\t$(SERVER_PYTHON) -m ruff check server\n" in makefile
    assert "\t$(SERVER_PYTHON) -m ruff format --check server\n" in makefile
    # The paths are given, so the root list of files, with the NUC's, is not used.
    assert "\t$(SERVER_PYTHON) -m mypy --strict server/src server/tests\n" in makefile
    assert "--editable './server[gpu,dev]'" in makefile


def test_the_server_package_has_the_dev_extra_and_ships_the_page() -> None:
    with (ROOT / "server" / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)
    extras = project["project"]["optional-dependencies"]
    assert extras["dev"] == ["mypy>=1.10", "pytest>=8", "ruff>=0.5"]
    # The server itself still depends on nothing.
    assert project["project"]["dependencies"] == []
    assert project["tool"]["setuptools"]["package-data"] == {
        "autobot_server": ["console/static/*"]
    }
    static = ROOT / "server" / "src" / "autobot_server" / "console" / "static"
    assert {path.name for path in static.iterdir()} == {
        "index.html",
        "console.js",
        "console.css",
        # The display type and its licence: served from here, never from outside.
        "michroma.woff2",
        "michroma-OFL.txt",
    }
