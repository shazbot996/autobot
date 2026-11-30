"""Runtime control of the console on `GAMEON1`: what the `console-*` targets run (IC-22).

    python -m autobot_server.console.control <subcommand>

    up        start the console
    down      stop the console
    status    show whether it runs, the address to open, the profiles and the hold
    logs      print the end of the log (`--follow` keeps following it)
    install   install the systemd user unit, enable it and turn lingering on

It mirrors `autobot_server.control`, so that the two programs on this host
are run the same way. Every subcommand prints human-readable text on
stdout; a failure is one line on stderr and a non-zero exit status. Every
subcommand refuses on any host but `[server] hostname`, as the console
itself does (IC-1).

Two modes, one set of commands:

- **Foreground mode** (the unit is not installed): `up` starts
  `python -m autobot_server.console` in the background, detached, with its
  pid in `run/console.pid` and its output appended to `run/console.log`.
- **Service mode** (the unit is installed at
  `~/.config/systemd/user/autobot-console.service`): `up`, `down` and
  `status` drive `systemctl --user`. The unit appends to the same
  `run/console.log`, so `logs` is the same in both modes.

`install` renders the unit from the template `deploy/autobot-console.service`
by replacing `@REPO_ROOT@` with this checkout's path, enables it, and turns
lingering on. The unit starts after the server's and does not require it:
the console runs with the server down, and says so on its Status screen
(IC-5).

Nothing here opens a port to the LAN, adds a firewall rule or starts a
tunnel: the console binds loopback, and that is all (IC-2).
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from autobot_server.auth import TokenError
from autobot_server.check import CheckError, loopback, read_health
from autobot_server.config import (
    ServerConfigError,
    ServerSettings,
    checkout_root,
    load_settings,
    resolve_checkout_path,
)
from autobot_server.console.__main__ import BIND_ADDRESS, READY_MESSAGE
from autobot_server.control import (
    DEFAULT_LOG_LINES,
    RUN_DIR,
    START_TIMEOUT_SECONDS,
    STOP_TIMEOUT_SECONDS,
    VENV,
    ControlError,
    linger_enabled,
    render_unit,
)
from autobot_server.hostcheck import WrongHostError, require_server_host

UNIT_NAME = "autobot-console.service"
UNIT_TEMPLATE = Path("deploy") / UNIT_NAME
PID_FILE = RUN_DIR / "console.pid"
LOG_FILE = RUN_DIR / "console.log"
CONSOLE_MODULE = "autobot_server.console"


# --- paths and processes -------------------------------------------------------


def unit_path() -> Path:
    """Where the systemd user unit is installed."""
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config_home) / "systemd" / "user" / UNIT_NAME


def unit_installed() -> bool:
    return unit_path().is_file()


def is_console(pid: int) -> bool:
    """True when `pid` is alive and is a console process."""
    try:
        arguments = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return CONSOLE_MODULE.encode() in arguments


def foreground_pid() -> int | None:
    """The pid of the console started by `up` in foreground mode, if it runs."""
    try:
        pid = int(resolve_checkout_path(PID_FILE).read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if is_console(pid) else None


def _systemctl(*arguments: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["systemctl", "--user", *arguments],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise ControlError("systemctl is not available on this machine") from None


def _systemctl_checked(*arguments: str) -> str:
    result = _systemctl(*arguments)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        reason = detail[-1] if detail else f"exit status {result.returncode}"
        raise ControlError(f"systemctl --user {' '.join(arguments)} failed: {reason}")
    return result.stdout


def unit_properties() -> dict[str, str]:
    output = _systemctl(
        "show",
        UNIT_NAME,
        "--property=ActiveState,SubState,MainPID,UnitFileState,Result,NRestarts",
    ).stdout
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def service_pid() -> int | None:
    """The main pid of the unit when it is active."""
    properties = unit_properties()
    pid = int(properties.get("MainPID", "0") or 0)
    return pid if properties.get("ActiveState") == "active" and pid > 0 else None


# --- the log -------------------------------------------------------------------


def _log_size() -> int:
    try:
        return resolve_checkout_path(LOG_FILE).stat().st_size
    except OSError:
        return 0


def _log_since(offset: int) -> str:
    try:
        with resolve_checkout_path(LOG_FILE).open("rb") as handle:
            handle.seek(offset)
            return handle.read().decode(errors="replace")
    except OSError:
        return ""


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "nothing was logged"


def wait_until_serving(
    offset: int,
    alive: Callable[[], bool],
    what: str,
    *,
    timeout: float = START_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Wait for the serving line in the log written since `offset`.

    Raises `ControlError` when the console dies first, with the last line
    it logged (a taken port, for one), or takes longer than `timeout`.
    """
    deadline = clock() + timeout
    while clock() < deadline:
        if f"console: {READY_MESSAGE}" in _log_since(offset):
            return
        if not alive():
            raise ControlError(
                f"{what} did not start: {_last_line(_log_since(offset))}"
            )
        sleep(0.2)
    raise ControlError(f"{what} is not serving after {timeout:g} s: see {LOG_FILE}")


def address(settings: ServerSettings) -> str:
    """The address the owner opens, in a browser on the PC itself."""
    return f"http://{BIND_ADDRESS}:{settings.console_port}/"


# --- subcommands -----------------------------------------------------------------


def cmd_up(args: argparse.Namespace) -> int:
    settings = load_settings()
    resolve_checkout_path(RUN_DIR).mkdir(parents=True, exist_ok=True)
    if unit_installed():
        return _service_up(settings)
    pid = foreground_pid()
    if pid is not None:
        print(f"console already running (pid {pid}): {address(settings)}")
        return 0
    offset = _log_size()
    with resolve_checkout_path(LOG_FILE).open("ab") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", CONSOLE_MODULE],
            cwd=checkout_root(),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    pid_file = resolve_checkout_path(PID_FILE)
    pid_file.write_text(f"{process.pid}\n")
    try:
        wait_until_serving(offset, lambda: process.poll() is None, "the console")
    except ControlError:
        if process.poll() is None:
            process.terminate()
        pid_file.unlink(missing_ok=True)
        raise
    print(f"console started (pid {process.pid}); log: {LOG_FILE}")
    print(f"open {address(settings)} in a browser on this PC")
    return 0


def _service_up(settings: ServerSettings) -> int:
    pid = service_pid()
    if pid is not None:
        print(
            f"console already running (systemd unit {UNIT_NAME}, pid {pid}): "
            f"{address(settings)}"
        )
        return 0
    stray = foreground_pid()
    if stray is not None:
        raise ControlError(
            f"a foreground console (pid {stray}) is still running: "
            "stop it with 'make console-down' first"
        )
    offset = _log_size()
    _systemctl_checked("start", UNIT_NAME)

    def alive() -> bool:
        return unit_properties().get("ActiveState") in ("active", "activating")

    wait_until_serving(offset, alive, f"the unit {UNIT_NAME}")
    print(
        f"console started (systemd unit {UNIT_NAME}, pid {service_pid()}); "
        f"log: {LOG_FILE}"
    )
    print(f"open {address(settings)} in a browser on this PC")
    return 0


def cmd_down(args: argparse.Namespace) -> int:
    stopped = False
    if unit_installed() and unit_properties().get("ActiveState") in (
        "active",
        "activating",
        "deactivating",
    ):
        _systemctl_checked("stop", UNIT_NAME)
        print(f"console stopped (systemd unit {UNIT_NAME})")
        stopped = True
    pid = foreground_pid()
    if pid is not None:
        _stop_foreground(pid)
        print(f"console stopped (pid {pid})")
        stopped = True
    resolve_checkout_path(PID_FILE).unlink(missing_ok=True)
    if not stopped:
        print("console is not running")
    return 0


def _stop_foreground(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if not is_console(pid):
            return
        time.sleep(0.1)
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    time.sleep(0.2)
    if is_console(pid):
        raise ControlError(f"the console (pid {pid}) did not stop")


def status_lines(settings: ServerSettings) -> list[str]:
    """The profiles the file names, and the hold as the server's `/health` has it."""
    names = (
        f"profiles: installed {settings.profile or 'none'}, "
        f"candidate {settings.candidate_profile or 'none'}, "
        f"previous {settings.previous_profile or 'none'}"
    )
    lines = [names]
    try:
        health = read_health(loopback(settings))
    except (CheckError, TokenError) as error:
        lines.append(f"hold:    unknown (the server: {error})")
    else:
        lines.append(f"hold:    {health.hold or 'none'}")
    return lines


def cmd_status(args: argparse.Namespace) -> int:
    settings = load_settings()
    installed = unit_installed()
    properties = unit_properties() if installed else {}
    pid = service_pid() if installed else None
    how = f"systemd unit {UNIT_NAME}"
    if pid is None:
        pid = foreground_pid()
        how = "foreground, run/console.pid"
    if pid is None:
        print("console: not running")
    else:
        print(f"console: running (pid {pid}; {how})")
        print(f"open:    {address(settings)} (this PC only)")
    for line in status_lines(settings):
        print(line)
    if installed:
        linger = {True: "on", False: "off", None: "unknown"}[linger_enabled()]
        print(
            f"unit:    installed, {properties.get('UnitFileState', 'unknown')}; "
            f"state {properties.get('ActiveState', 'unknown')} "
            f"({properties.get('SubState', 'unknown')}), "
            f"{properties.get('NRestarts', '0')} restarts; lingering {linger}"
        )
    else:
        print("unit:    not installed (foreground mode)")
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    log = resolve_checkout_path(LOG_FILE)
    if not log.is_file():
        raise ControlError(
            f"no log yet: {LOG_FILE} appears after the first 'make console-up'"
        )
    if args.follow:
        sys.stdout.flush()
        os.execvp("tail", ["tail", "-n", str(args.lines), "-F", str(log)])
    lines = log.read_text(errors="replace").splitlines()
    for line in lines[-args.lines :]:
        print(line)
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    settings = load_settings()
    root = checkout_root()
    template = resolve_checkout_path(UNIT_TEMPLATE)
    try:
        text = render_unit(template.read_text(), root)
    except OSError as error:
        raise ControlError(
            f"cannot read the unit template {template}: {error.strerror}"
        ) from None
    if not (root / VENV / "bin" / "python").is_file():
        raise ControlError(f"no {VENV}: run 'make server-setup' first")
    stray = foreground_pid()
    if stray is not None:
        _stop_foreground(stray)
        resolve_checkout_path(PID_FILE).unlink(missing_ok=True)
        print(f"stopped the foreground console (pid {stray})")
    resolve_checkout_path(RUN_DIR).mkdir(parents=True, exist_ok=True)
    target = unit_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    except OSError as error:
        raise ControlError(f"cannot write {target}: {error.strerror}") from None
    _systemctl_checked("daemon-reload")
    print(f"unit installed: {target}")
    _systemctl_checked("enable", UNIT_NAME)
    print(f"unit enabled: {UNIT_NAME} starts when the user's systemd instance starts")
    _enable_linger()
    return _service_up(settings)


def _enable_linger() -> None:
    user = getpass.getuser()
    if linger_enabled():
        print(f"lingering is on for {user}: the unit starts with nobody logged in")
        return
    try:
        result = subprocess.run(
            ["loginctl", "enable-linger", user],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise ControlError("unit enabled, but loginctl is not available") from None
    if result.returncode == 0 and linger_enabled():
        print(f"lingering turned on for {user}: the unit starts with nobody logged in")
        return
    detail = (result.stderr or result.stdout).strip().splitlines()
    reason = detail[-1] if detail else "loginctl reported no reason"
    raise ControlError(
        f"unit enabled, but lingering was refused ({reason}): the console will "
        f"start at login only, until 'sudo loginctl enable-linger {user}' is run"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m autobot_server.console.control",
        description="Runtime control of the inference server's console on GAMEON1.",
    )
    commands = parser.add_subparsers(
        dest="command", required=True, metavar="subcommand"
    )
    commands.add_parser("up", help="start the console").set_defaults(run=cmd_up)
    commands.add_parser("down", help="stop the console").set_defaults(run=cmd_down)
    commands.add_parser(
        "status", help="show its state, its address, the profiles and the hold"
    ).set_defaults(run=cmd_status)
    logs = commands.add_parser("logs", help="print the end of the log")
    logs.add_argument("-n", "--lines", type=int, default=DEFAULT_LOG_LINES)
    logs.add_argument("-f", "--follow", action="store_true", help="keep following")
    logs.set_defaults(run=cmd_logs)
    commands.add_parser(
        "install", help="install and enable the systemd user unit, with lingering"
    ).set_defaults(run=cmd_install)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    hostname: Callable[[], str] = socket.gethostname,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        require_server_host(hostname(), load_settings().hostname)
        return int(args.run(args))
    except (ControlError, ServerConfigError, WrongHostError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
