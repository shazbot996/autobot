"""Runtime control of the daemon: what `make deck-up`, `deck-down`, `deck-status` and `deck-logs` run.

    python -m autobot.daemon.control <subcommand>

    up         start the daemon
    down       stop the daemon
    status     show whether it runs, its uptime, CPU and memory, its address,
               the sessions open and the devices connected (`--json` prints
               one JSON object instead)
    logs       print the end of the log (`--follow` keeps following it)
    reload     have the running daemon read the device list again
    install    install the systemd user unit (does not start or enable it)
    uninstall  stop, disable and remove the unit
    enable     start the unit at boot: enable it and turn lingering on
    disable    stop starting the unit at boot

Every subcommand prints human-readable text on stdout. A failure is one line
on stderr and a non-zero exit status. `status` exits 0 whether or not the
daemon runs: the first line says which.

The daemon runs on the NUC only (deck spec DK-7), and so does its control
(DK-39): every subcommand but `status` and `logs` refuses on any other host,
with one line and exit status 1. `status` and `logs` only read, and work
anywhere.

Two modes, one set of commands, the listener's (DK-6):

- **Foreground mode** (the unit is not installed): `up` starts
  `python -m autobot.daemon` in the background, detached, with its pid in
  `run/daemon.pid` and its output appended to `run/daemon.log`.
- **Service mode** (the unit is installed at
  `~/.config/systemd/user/autobot-daemon.service`): `up`, `down` and
  `status` drive `systemctl --user`. The unit appends to the same
  `run/daemon.log`, so `logs` is the same in both modes.

The unit file is rendered from the template `deploy/autobot-daemon.service`
by replacing `@REPO_ROOT@` with this checkout's path.

`up` waits for the line the daemon logs once it serves,
`deck: serving https://<hostname>:<port>`, and prints it.

`status` asks the running daemon for its sessions and devices: one
`GET /status` on the daemon's own HTTPS port, on loopback, verified against
the authority's certificate `secrets/deck/ca.crt` under the first of
`[deck] hostnames`. With `--json` it prints exactly one object and nothing
else, which is what the Deck screen reads (DK-35):

    {"running": bool, "address": "https://<first hostname>:<port>",
     "certificate": bool, "sessions": [...], "devices": [...], "seen": [...]}

`certificate` says whether `secrets/deck/ca.crt` exists; the file is never
read here. The three lists are empty when the daemon does not run or does
not answer.

`reload` sends the running daemon `SIGHUP`, on which it reads the device
list of `config/autobot.toml` again, so an approval on the Deck screen takes
effect without a restart. It exits 1 with one line when the daemon is not
running.

This module shares the listener control's rules, not its code: the daemon
package never imports the listener package (DK-5).
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import http.client
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from autobot.config import (
    Config,
    ConfigError,
    load_config,
    repo_root,
    resolve_repo_path,
)

UNIT_NAME = "autobot-daemon.service"
UNIT_TEMPLATE = Path("deploy") / UNIT_NAME
REPO_ROOT_PLACEHOLDER = "@REPO_ROOT@"
RUN_DIR = Path("run")
PID_FILE = RUN_DIR / "daemon.pid"
LOG_FILE = RUN_DIR / "daemon.log"
DAEMON_MODULE = "autobot.daemon"
# What the daemon logs once it serves; the address follows it on the line.
READY_PREFIX = "deck: serving "
# The authority's certificate, which a device trusts. Never read here: its
# path is handed to the TLS library, and `is_file()` says whether it exists.
CA_CERT = Path("secrets") / "deck" / "ca.crt"
LOOPBACK = "127.0.0.1"

START_TIMEOUT_SECONDS = 45.0
STOP_TIMEOUT_SECONDS = 10.0
STATUS_TIMEOUT_SECONDS = 2.0
DEFAULT_LOG_LINES = 40
DEFAULT_SAMPLE_SECONDS = 1.0
# The lists of the daemon's `/status` answer.
STATUS_LISTS = ("sessions", "devices", "seen")


class ControlError(Exception):
    """A control command failed. The message is one line."""


# --- the host ----------------------------------------------------------------


def require_nuc(config: Config, what: str) -> None:
    """Raise `ControlError` unless this machine is the configured NUC (DK-7).

    The same hostname check, and the same wording, as the listener's.
    """
    hostname = socket.gethostname()
    nuc = config.host.nuc_hostname
    if not nuc or hostname.lower() != nuc.lower():
        raise ControlError(f"{what} runs on the NUC only; this host is {hostname}")


def address(config: Config) -> str:
    """Where the deck is served: the first of `[deck] hostnames`, and the port."""
    return f"https://{config.deck.hostnames[0]}:{config.deck.port}"


# --- paths -------------------------------------------------------------------


def unit_path() -> Path:
    """Where the systemd user unit is installed."""
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config_home) / "systemd" / "user" / UNIT_NAME


def unit_installed() -> bool:
    return unit_path().is_file()


def render_unit(template: str, root: Path) -> str:
    """The unit file text for a checkout at `root`."""
    if any(character.isspace() for character in str(root)):
        raise ControlError(
            f"cannot install the unit: the repository path has a space in it: {root}"
        )
    return template.replace(REPO_ROOT_PLACEHOLDER, str(root))


# --- processes ---------------------------------------------------------------


@dataclass(frozen=True)
class ProcessStats:
    pid: int
    # Seconds of CPU time used since the process started.
    cpu_seconds: float
    # Seconds since the process started.
    uptime_seconds: float
    # Resident memory in bytes.
    rss_bytes: int


def process_stats(pid: int) -> ProcessStats | None:
    """CPU time, uptime and resident memory of `pid` from /proc; None when gone."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        status = Path(f"/proc/{pid}/status").read_text()
        system_uptime = float(Path("/proc/uptime").read_text().split()[0])
    except OSError:
        return None
    # The command name, field 2, may hold spaces: split after its closing bracket.
    fields = stat.rsplit(")", 1)[1].split()
    ticks = os.sysconf("SC_CLK_TCK")
    cpu_seconds = (int(fields[11]) + int(fields[12])) / ticks
    started = int(fields[19]) / ticks
    rss_kib = 0
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            rss_kib = int(line.split()[1])
    return ProcessStats(
        pid=pid,
        cpu_seconds=cpu_seconds,
        uptime_seconds=max(0.0, system_uptime - started),
        rss_bytes=rss_kib * 1024,
    )


def is_daemon(pid: int) -> bool:
    """True when `pid` is alive and is a daemon process."""
    try:
        arguments = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return DAEMON_MODULE.encode() in arguments


def foreground_pid() -> int | None:
    """The pid of the daemon started by `up` in foreground mode, if it runs."""
    try:
        pid = int(resolve_repo_path(PID_FILE).read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if is_daemon(pid) else None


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


def daemon_pid() -> int | None:
    """The pid of the running daemon, in service or foreground mode."""
    pid = service_pid() if unit_installed() else None
    return pid if pid is not None else foreground_pid()


def linger_enabled() -> bool | None:
    """Whether lingering is on for this user; None when it cannot be told."""
    try:
        result = subprocess.run(
            [
                "loginctl",
                "show-user",
                getpass.getuser(),
                "--property=Linger",
                "--value",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    value = result.stdout.strip()
    return value == "yes" if result.returncode == 0 and value else None


# --- the log -----------------------------------------------------------------


def _log_size() -> int:
    try:
        return resolve_repo_path(LOG_FILE).stat().st_size
    except OSError:
        return 0


def _log_since(offset: int) -> str:
    try:
        with resolve_repo_path(LOG_FILE).open("rb") as handle:
            handle.seek(offset)
            return handle.read().decode(errors="replace")
    except OSError:
        return ""


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "nothing was logged"


def _ready_line(text: str) -> str | None:
    """The ready line in `text`, from `deck: serving` on; None when not there yet."""
    for line in text.splitlines(keepends=True):
        # A line still being written has no end yet, and its address may be cut.
        if READY_PREFIX in line and line.endswith("\n"):
            return line[line.index(READY_PREFIX) :].strip()
    return None


def _wait_until_ready(offset: int, alive: Callable[[], bool], what: str) -> str:
    """Wait for the ready line in the log written since `offset`, and return it.

    `alive` says whether the daemon is still starting or running. Raises
    `ControlError` when it dies or takes too long.
    """
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        ready = _ready_line(_log_since(offset))
        if ready is not None:
            return ready
        if not alive():
            # Read once more: the last line may have landed after the first read.
            raise ControlError(
                f"{what} did not start: {_last_line(_log_since(offset))}"
            )
        time.sleep(0.2)
    raise ControlError(
        f"{what} is not ready after {START_TIMEOUT_SECONDS:g} s: see {LOG_FILE}"
    )


# --- the daemon's own answer -------------------------------------------------


class _LoopbackConnection(http.client.HTTPSConnection):
    """HTTPS to this machine's loopback, verified under the deck's own name.

    The certificate names the deck's hostnames, not `127.0.0.1`: the
    connection goes to loopback, and the name it checks and sends as `Host`
    is the hostname it was made with.
    """

    def __init__(self, hostname: str, port: int, context: ssl.SSLContext) -> None:
        super().__init__(
            hostname, port, timeout=STATUS_TIMEOUT_SECONDS, context=context
        )
        self._tls = context

    def connect(self) -> None:
        plain = socket.create_connection(
            (LOOPBACK, self.port), timeout=STATUS_TIMEOUT_SECONDS
        )
        try:
            self.sock = self._tls.wrap_socket(plain, server_hostname=self.host)
        except BaseException:
            plain.close()
            raise


def fetch_status(config: Config) -> dict[str, Any] | None:
    """The running daemon's `GET /status` answer; None when it cannot be reached.

    Asked on loopback, on `[deck] port`, with the certificate verified
    against `secrets/deck/ca.crt` under the first of `[deck] hostnames`.
    The daemon answers `/status` to the NUC itself only.
    """
    hostname = config.deck.hostnames[0]
    try:
        context = ssl.create_default_context(cafile=str(resolve_repo_path(CA_CERT)))
        connection = _LoopbackConnection(hostname, config.deck.port, context)
        try:
            connection.request("GET", "/status")
            response = connection.getresponse()
            body = response.read()
        finally:
            connection.close()
        if response.status != 200:
            return None
        answer = json.loads(body.decode("utf-8"))
    except (OSError, http.client.HTTPException, ValueError):
        return None
    return answer if isinstance(answer, dict) else None


def _status_lists(answer: dict[str, Any] | None) -> dict[str, list[Any]]:
    """The three lists of the daemon's answer; each empty when it is not there."""
    lists: dict[str, list[Any]] = {}
    for name in STATUS_LISTS:
        value = answer.get(name) if answer is not None else None
        lists[name] = list(value) if isinstance(value, list) else []
    return lists


# --- subcommands -------------------------------------------------------------


def cmd_up(args: argparse.Namespace) -> int:
    config = load_config()
    require_nuc(config, "the daemon")
    resolve_repo_path(RUN_DIR).mkdir(parents=True, exist_ok=True)
    if unit_installed():
        return _service_up(config)
    pid = foreground_pid()
    if pid is not None:
        print(f"daemon already running (pid {pid})")
        print(f"{READY_PREFIX}{address(config)}")
        return 0
    offset = _log_size()
    with resolve_repo_path(LOG_FILE).open("ab") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", DAEMON_MODULE],
            cwd=repo_root(),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    pid_file = resolve_repo_path(PID_FILE)
    pid_file.write_text(f"{process.pid}\n")
    try:
        ready = _wait_until_ready(offset, lambda: process.poll() is None, "the daemon")
    except ControlError:
        if process.poll() is None:
            process.terminate()
        pid_file.unlink(missing_ok=True)
        raise
    print(f"daemon started (pid {process.pid}); log: {LOG_FILE}")
    print(ready)
    return 0


def _service_up(config: Config) -> int:
    pid = service_pid()
    if pid is not None:
        print(f"daemon already running (systemd unit {UNIT_NAME}, pid {pid})")
        print(f"{READY_PREFIX}{address(config)}")
        return 0
    stray = foreground_pid()
    if stray is not None:
        raise ControlError(
            f"a foreground daemon (pid {stray}) is still running: "
            "stop it with 'down' first"
        )
    offset = _log_size()
    _systemctl_checked("start", UNIT_NAME)

    def alive() -> bool:
        return unit_properties().get("ActiveState") in ("active", "activating")

    ready = _wait_until_ready(offset, alive, f"the unit {UNIT_NAME}")
    print(
        f"daemon started (systemd unit {UNIT_NAME}, pid {service_pid()}); "
        f"log: {LOG_FILE}"
    )
    print(ready)
    return 0


def cmd_down(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon")
    stopped = False
    if unit_installed() and unit_properties().get("ActiveState") in (
        "active",
        "activating",
        "deactivating",
    ):
        _systemctl_checked("stop", UNIT_NAME)
        print(f"daemon stopped (systemd unit {UNIT_NAME})")
        stopped = True
    pid = foreground_pid()
    if pid is not None:
        _stop_foreground(pid)
        print(f"daemon stopped (pid {pid})")
        stopped = True
    resolve_repo_path(PID_FILE).unlink(missing_ok=True)
    if not stopped:
        print("daemon is not running")
    return 0


def _stop_foreground(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if not is_daemon(pid):
            return
        time.sleep(0.1)
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    time.sleep(0.2)
    if is_daemon(pid):
        raise ControlError(f"the daemon (pid {pid}) did not stop")


def cmd_status(args: argparse.Namespace) -> int:
    config = load_config()
    installed = unit_installed()
    pid = service_pid() if installed else None
    how = f"systemd unit {UNIT_NAME}"
    if pid is None:
        pid = foreground_pid()
        how = "foreground, run/daemon.pid"
    if args.json:
        return _status_json(config, pid)
    properties = unit_properties() if installed else {}
    before = process_stats(pid) if pid is not None else None
    if pid is None or before is None:
        print("daemon: not running")
    else:
        time.sleep(max(0.1, args.sample))
        after = process_stats(pid)
        if after is None:
            print("daemon: not running (it stopped while being measured)")
        else:
            elapsed = after.uptime_seconds - before.uptime_seconds
            recent = (
                100.0 * (after.cpu_seconds - before.cpu_seconds) / elapsed
                if elapsed > 0
                else 0.0
            )
            average = (
                100.0 * after.cpu_seconds / after.uptime_seconds
                if after.uptime_seconds > 0
                else 0.0
            )
            started = datetime.fromtimestamp(time.time() - after.uptime_seconds)
            print(f"daemon: running (pid {pid}; {how})")
            print(
                f"uptime:   {_duration(after.uptime_seconds)} "
                f"(since {started:%Y-%m-%d %H:%M:%S})"
            )
            print(
                f"cpu:      {recent:.1f}% of one core over the last {elapsed:.0f} s; "
                f"{average:.1f}% average since start "
                f"({after.cpu_seconds:.1f} s of CPU time)"
            )
            print(f"memory:   {after.rss_bytes / 2**20:.1f} MiB resident")
            _print_deck(config, fetch_status(config))
    if installed:
        linger = {True: "on", False: "off", None: "unknown"}[linger_enabled()]
        print(
            f"unit:     installed, {properties.get('UnitFileState', 'unknown')}; "
            f"state {properties.get('ActiveState', 'unknown')} "
            f"({properties.get('SubState', 'unknown')}), "
            f"{properties.get('NRestarts', '0')} restarts; lingering {linger}"
        )
    else:
        print("unit:     not installed (foreground mode)")
    return 0


def _status_json(config: Config, pid: int | None) -> int:
    """Print the one JSON object of `status --json`, and nothing else."""
    running = pid is not None
    answer = fetch_status(config) if running else None
    print(
        json.dumps(
            {
                "running": running,
                "address": address(config),
                "certificate": resolve_repo_path(CA_CERT).is_file(),
                **_status_lists(answer),
            },
            ensure_ascii=False,
        )
    )
    return 0


def _print_deck(config: Config, answer: dict[str, Any] | None) -> None:
    """The address, the sessions open and the devices connected."""
    print(f"address:  {address(config)}")
    if answer is None:
        print(
            f"deck:     no answer from /status on {LOOPBACK}:{config.deck.port}: "
            f"see {LOG_FILE}"
        )
        return
    lists = _status_lists(answer)
    sessions = [entry for entry in lists["sessions"] if isinstance(entry, dict)]
    devices = [entry for entry in lists["devices"] if isinstance(entry, dict)]
    connected = [entry for entry in devices if entry.get("connected")]
    print(f"sessions: {len(sessions)} open")
    for entry in sessions:
        print(
            f"  {_text(entry, 'key')}  {_who(entry)}  {_text(entry, 'state')}".rstrip()
        )
    print(f"devices:  {len(connected)} connected of {len(devices)} approved")
    for entry in connected:
        print(f"  {_text(entry, 'mac')}  {_who(entry)}".rstrip())


def _text(entry: dict[str, Any], key: str) -> str:
    return str(entry.get(key) or "")


def _who(entry: dict[str, Any]) -> str:
    """An entry's label, with the person who uses it when it names one."""
    label, person = _text(entry, "label"), _text(entry, "person")
    return f"{label} ({person})" if person else label


def _duration(seconds: float) -> str:
    whole = int(seconds)
    days, rest = divmod(whole, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} d {hours} h {minutes} min"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min {secs} s"
    return f"{secs} s"


def cmd_logs(args: argparse.Namespace) -> int:
    log = resolve_repo_path(LOG_FILE)
    if not log.is_file():
        raise ControlError(f"no log yet: {LOG_FILE} appears after the first 'up'")
    if args.follow:
        sys.stdout.flush()
        os.execvp("tail", ["tail", "-n", str(args.lines), "-F", str(log)])
    lines = log.read_text(errors="replace").splitlines()
    for line in lines[-args.lines :]:
        print(line)
    return 0


def cmd_reload(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon")
    pid = daemon_pid()
    if pid is None:
        raise ControlError("the daemon is not running")
    try:
        os.kill(pid, signal.SIGHUP)
    except ProcessLookupError:
        raise ControlError("the daemon is not running") from None
    print("daemon told to read the device list again")
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon service")
    root = repo_root()
    template = resolve_repo_path(UNIT_TEMPLATE)
    try:
        text = render_unit(template.read_text(), root)
    except OSError as error:
        raise ControlError(
            f"cannot read the unit template {template}: {error.strerror}"
        ) from None
    if not (root / ".venv" / "bin" / "python").is_file():
        raise ControlError("no .venv: run 'make setup' first")
    stray = foreground_pid()
    if stray is not None:
        _stop_foreground(stray)
        resolve_repo_path(PID_FILE).unlink(missing_ok=True)
        print(f"stopped the foreground daemon (pid {stray}); start it again with 'up'")
    resolve_repo_path(RUN_DIR).mkdir(parents=True, exist_ok=True)
    target = unit_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    except OSError as error:
        raise ControlError(f"cannot write {target}: {error.strerror}") from None
    _systemctl_checked("daemon-reload")
    print(f"unit installed: {target}")
    print("up, down and status now drive systemd; 'enable' starts it at boot")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon service")
    target = unit_path()
    if not target.is_file():
        print("unit is not installed")
        return 0
    _systemctl("stop", UNIT_NAME)
    _systemctl("disable", UNIT_NAME)
    try:
        target.unlink()
    except OSError as error:
        raise ControlError(f"cannot remove {target}: {error.strerror}") from None
    _systemctl_checked("daemon-reload")
    print(f"unit stopped, disabled and removed: {target}")
    print("up, down and status are back in foreground mode")
    return 0


def cmd_enable(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon service")
    _require_installed()
    _systemctl_checked("enable", UNIT_NAME)
    print(f"unit enabled: {UNIT_NAME} starts when the user's systemd instance starts")
    user = getpass.getuser()
    if linger_enabled():
        print(
            f"lingering is on for {user}: the unit starts at boot with nobody logged in"
        )
        return 0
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
        print(
            f"lingering turned on for {user}: the unit starts at boot with nobody logged in"
        )
        return 0
    detail = (result.stderr or result.stdout).strip().splitlines()
    reason = detail[-1] if detail else "loginctl reported no reason"
    raise ControlError(
        f"unit enabled, but lingering was refused ({reason}): the daemon will "
        f"start at login, not at boot, until 'sudo loginctl enable-linger {user}' is run"
    )


def cmd_disable(args: argparse.Namespace) -> int:
    require_nuc(load_config(), "the daemon service")
    _require_installed()
    _systemctl_checked("disable", UNIT_NAME)
    print(
        f"unit disabled: {UNIT_NAME} no longer starts by itself (lingering is unchanged)"
    )
    return 0


def _require_installed() -> None:
    if not unit_installed():
        raise ControlError("the unit is not installed: run 'install' first")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m autobot.daemon.control",
        description="Runtime control of the autobot daemon, which serves the deck.",
    )
    commands = parser.add_subparsers(
        dest="command", required=True, metavar="subcommand"
    )
    commands.add_parser("up", help="start the daemon").set_defaults(run=cmd_up)
    commands.add_parser("down", help="stop the daemon").set_defaults(run=cmd_down)
    status = commands.add_parser(
        "status", help="show state, uptime, CPU, memory, sessions and devices"
    )
    status.add_argument(
        "--sample",
        type=float,
        default=DEFAULT_SAMPLE_SECONDS,
        metavar="SECONDS",
        help="how long to measure CPU for (default: %(default)s)",
    )
    status.add_argument(
        "--json",
        action="store_true",
        help="print one JSON object: running, address, certificate, sessions, "
        "devices and seen",
    )
    status.set_defaults(run=cmd_status)
    logs = commands.add_parser("logs", help="print the end of the log")
    logs.add_argument("-n", "--lines", type=int, default=DEFAULT_LOG_LINES)
    logs.add_argument("-f", "--follow", action="store_true", help="keep following")
    logs.set_defaults(run=cmd_logs)
    commands.add_parser(
        "reload", help="have the running daemon read the device list again"
    ).set_defaults(run=cmd_reload)
    commands.add_parser("install", help="install the systemd user unit").set_defaults(
        run=cmd_install
    )
    commands.add_parser("uninstall", help="remove the systemd user unit").set_defaults(
        run=cmd_uninstall
    )
    commands.add_parser("enable", help="start the unit at boot").set_defaults(
        run=cmd_enable
    )
    commands.add_parser("disable", help="stop starting the unit at boot").set_defaults(
        run=cmd_disable
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args))
    except (ControlError, ConfigError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
