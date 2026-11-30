"""The echo canceller's nodes: checked before the listener starts, and installed (EC-3, EC-17).

    python -m autobot.listener.echo_cancel <subcommand>

    status      say whether the nodes and their ALSA devices are there
    install     install the PipeWire and ALSA drop-ins and restart PipeWire
    uninstall   remove them and restart PipeWire

These are what `make echo-cancel-status`, `echo-cancel-install` and
`echo-cancel-uninstall` run. They run on the NUC only.

Everything autobot plays goes to an echo-cancel sink, and the listener reads
only the echo-cancelled source, so that autobot does not hear itself. The
canceller is PipeWire's echo-cancel module with the WebRTC backend. Two
files under `deploy/` set it up:

- `deploy/pipewire/autobot-echo-cancel.conf` loads the module and names its
  nodes `autobot_ec_source` and `autobot_ec_sink`. It goes to
  `~/.config/pipewire/pipewire.conf.d/`.
- `deploy/alsa/autobot-echo-cancel.conf` defines an ALSA device of the same
  name for each node, through PipeWire's own ALSA device with the node as
  its target. PortAudio lists ALSA devices and not PipeWire nodes, so this
  is what lets `[audio] input_device` and `output_device` name the nodes
  and every place that opens a device find them. It goes to
  `~/.config/alsa/`, and `~/.config/alsa/asoundrc` is made to include it.

`require_nodes` is the listener's check before it opens the microphone: it
asks `wpctl status` whether the configured source and sink exist. When one
does not, it raises `EchoCancelMissing`, one line naming the node and what
installs it, and the listener exits with status 1, so systemd starts it
again once PipeWire has the node. The listener never falls back to the raw
microphone (EC-17).

`install` refuses while the listener runs, and takes its own change back
when the nodes do not appear after PipeWire is restarted, so a drop-in that
PipeWire does not accept is not left in place.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from autobot.config import AudioConfig, ConfigError, load_config, resolve_repo_path
from autobot.listener.audio import AudioError, require_nuc
from autobot.tui.pipewire import WPCTL, WPCTL_TIMEOUT, parse_status
from autobot.tui.runner import CommandResult, run_command

# The drop-ins in the repository, and the name both are installed under.
DROP_IN = "autobot-echo-cancel.conf"
PIPEWIRE_DEPLOY = Path("deploy/pipewire") / DROP_IN
ALSA_DEPLOY = Path("deploy/alsa") / DROP_IN
# The ALSA device of the microphone before cancellation (`make echo-check`).
RAW_DEVICE = "autobot_raw_source"

INSTALL_TARGET = "make echo-cancel-install"
# The units restarted so that PipeWire reads its configuration again.
PIPEWIRE_UNITS = ("pipewire.service",)
RESTART_TIMEOUT = 30.0
# How long the nodes may take to appear after a restart, in seconds.
NODES_TIMEOUT = 15.0

# Runs a command and answers its result; the tests give a fake.
type Run = Callable[[Sequence[str]], CommandResult]


class EchoCancelMissing(AudioError):
    """An echo-cancel node is not in PipeWire. The message is one line."""


class EchoCancelError(Exception):
    """The canceller could not be installed or removed. The message is one line."""


def _run(argv: Sequence[str]) -> CommandResult:
    return run_command(argv, timeout=WPCTL_TIMEOUT)


def missing_nodes(audio: AudioConfig, run: Run | None = None) -> list[str]:
    """What `require_nodes` would refuse for: a line for each node that is missing."""
    result = (run or _run)([WPCTL, "status"])
    if not result.ok:
        return [f"cannot ask PipeWire for the echo-cancel nodes: {result.summary()}"]
    status = parse_status(result.output)
    sources = {node.name for node in status.sources}
    sinks = {node.name for node in status.sinks}
    lines: list[str] = []
    for what, device, present in (
        ("source", audio.input_device, sources),
        ("sink", audio.output_device, sinks),
    ):
        if str(device) not in present:
            lines.append(
                f"the echo-cancel {what} {device} is not in PipeWire: "
                f"'{INSTALL_TARGET}' installs {PIPEWIRE_DEPLOY}"
            )
    return lines


def require_nodes(audio: AudioConfig, run: Run | None = None) -> None:
    """Raise `EchoCancelMissing` unless the configured source and sink are PipeWire nodes.

    `[audio] input_device` must be the echo-cancelled source and
    `output_device` the echo-cancel sink (EC-3). The first one missing is
    named.
    """
    lines = missing_nodes(audio, run)
    if lines:
        raise EchoCancelMissing(lines[0])


# --- where the drop-ins go --------------------------------------------------------


@dataclass(frozen=True)
class Places:
    """Where the two drop-ins are installed, under the user's configuration."""

    pipewire: Path
    alsa: Path
    # ALSA's per-user configuration, which is made to include `alsa`.
    asoundrc: Path

    @property
    def include(self) -> str:
        """The line of `asoundrc` that includes the ALSA drop-in."""
        return f"<{self.alsa}>"


def places(config_home: Path | None = None) -> Places:
    """The install paths under `$XDG_CONFIG_HOME`, or `~/.config`."""
    home = config_home or Path(
        os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    )
    return Places(
        pipewire=home / "pipewire" / "pipewire.conf.d" / DROP_IN,
        alsa=home / "alsa" / DROP_IN,
        asoundrc=home / "alsa" / "asoundrc",
    )


def write_files(where: Places, pipewire_text: str, alsa_text: str) -> None:
    """Put both drop-ins in place and have `asoundrc` include the ALSA one."""
    try:
        for path, text in ((where.pipewire, pipewire_text), (where.alsa, alsa_text)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        existing = (
            where.asoundrc.read_text(encoding="utf-8")
            if where.asoundrc.is_file()
            else ""
        )
        if where.include not in existing.splitlines():
            # Whatever the file held is kept: only the one line is added.
            joined = (
                existing if existing.endswith("\n") or not existing else existing + "\n"
            )
            where.asoundrc.write_text(f"{joined}{where.include}\n", encoding="utf-8")
    except OSError as error:
        raise EchoCancelError(
            f"cannot write {error.filename}: {error.strerror}"
        ) from None


def remove_files(where: Places) -> list[Path]:
    """Remove both drop-ins and the include line; the paths that were removed."""
    removed: list[Path] = []
    try:
        for path in (where.pipewire, where.alsa):
            if path.is_file():
                path.unlink()
                removed.append(path)
        if where.asoundrc.is_file():
            lines = where.asoundrc.read_text(encoding="utf-8").splitlines()
            kept = [line for line in lines if line != where.include]
            if kept != lines:
                if any(line.strip() for line in kept):
                    where.asoundrc.write_text("\n".join(kept) + "\n", encoding="utf-8")
                else:
                    # Nothing else was in it: the file was made by `install`.
                    where.asoundrc.unlink()
                removed.append(where.asoundrc)
    except OSError as error:
        raise EchoCancelError(
            f"cannot remove {error.filename}: {error.strerror}"
        ) from None
    return removed


# --- PipeWire ---------------------------------------------------------------------


def restart_pipewire(run: Run) -> None:
    """Restart PipeWire so that it reads its drop-ins again."""
    result = run(["systemctl", "--user", "restart", *PIPEWIRE_UNITS])
    if not result.ok:
        raise EchoCancelError(f"PipeWire did not restart: {result.summary()}")


def wait_for_nodes(
    audio: AudioConfig,
    run: Run | None = None,
    *,
    timeout: float = NODES_TIMEOUT,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str]:
    """What is still missing once the nodes have had `timeout` seconds to appear."""
    deadline = clock() + timeout
    while True:
        lines = missing_nodes(audio, run)
        if not lines or clock() >= deadline:
            return lines
        sleep(0.5)


def _restart(argv: Sequence[str]) -> CommandResult:
    return run_command(argv, timeout=RESTART_TIMEOUT)


def install(
    audio: AudioConfig,
    where: Places,
    *,
    run: Run | None = None,
    restart: Run | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Install both drop-ins and restart PipeWire; take it back when the nodes do not come.

    `EchoCancelError` says why, in one line.
    """
    try:
        pipewire_text = resolve_repo_path(PIPEWIRE_DEPLOY).read_text(encoding="utf-8")
        alsa_text = resolve_repo_path(ALSA_DEPLOY).read_text(encoding="utf-8")
    except OSError as error:
        raise EchoCancelError(
            f"cannot read {error.filename}: {error.strerror}"
        ) from None
    restart = restart or _restart
    write_files(where, pipewire_text, alsa_text)
    try:
        restart_pipewire(restart)
        lines = wait_for_nodes(audio, run, clock=clock, sleep=sleep)
    except EchoCancelError:
        remove_files(where)
        raise
    if lines:
        # A drop-in PipeWire did not accept is not left in place.
        remove_files(where)
        restart_pipewire(restart)
        raise EchoCancelError(f"taken back: {lines[0]}")


def uninstall(where: Places, *, restart: Run | None = None) -> list[Path]:
    """Remove both drop-ins and restart PipeWire; the paths that were removed."""
    removed = remove_files(where)
    if removed:
        restart_pipewire(restart or _restart)
    return removed


def alsa_devices(audio: AudioConfig, names: Sequence[str]) -> list[str]:
    """A line for each configured device PortAudio does not list, by name."""
    wanted = [
        ("input_device", audio.input_device),
        ("output_device", audio.output_device),
    ]
    if audio.raw_input_device != "":
        wanted.append(("raw_input_device", audio.raw_input_device))
    return [
        f"[audio] {key} = {device!r} is not an audio device here: "
        f"'{INSTALL_TARGET}' installs {ALSA_DEPLOY}"
        for key, device in wanted
        if isinstance(device, str) and device not in names
    ]


# --- the commands ------------------------------------------------------------------


def _listener_runs() -> bool:
    from autobot.listener.control import listener_pid

    return listener_pid() is not None


def _device_names() -> list[str]:
    import sounddevice as sd

    return [str(device["name"]) for device in sd.query_devices()]


def cmd_status(audio: AudioConfig, where: Places) -> int:
    for label, path in (
        ("PipeWire drop-in", where.pipewire),
        ("ALSA drop-in", where.alsa),
    ):
        print(f"{label}: {path if path.is_file() else 'not installed'}")
    lines = missing_nodes(audio)
    try:
        lines += alsa_devices(audio, _device_names())
    except Exception as error:  # noqa: BLE001
        lines.append(f"cannot list the audio devices: {error}")
    if lines:
        for line in lines:
            print(line)
        return 1
    print(
        f"the echo canceller is in place: {audio.input_device} and "
        f"{audio.output_device} are PipeWire nodes and audio devices"
    )
    return 0


def cmd_install(audio: AudioConfig, where: Places) -> int:
    if _listener_runs():
        raise EchoCancelError(
            "the listener is running: stop it with 'make down' first, since "
            "PipeWire is restarted"
        )
    install(audio, where)
    print(f"installed: {where.pipewire}")
    print(f"installed: {where.alsa} (included by {where.asoundrc})")
    print(
        f"PipeWire restarted: {audio.input_device} and {audio.output_device} "
        "are there. 'make echo-check' measures the canceller; 'make up' starts "
        "the listener on it."
    )
    return 0


def cmd_uninstall(where: Places) -> int:
    if _listener_runs():
        raise EchoCancelError(
            "the listener is running: stop it with 'make down' first, since "
            "PipeWire is restarted"
        )
    removed = uninstall(where)
    if not removed:
        print("the echo canceller is not installed")
        return 0
    for path in removed:
        print(f"removed: {path}")
    print("PipeWire restarted without the echo canceller")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m autobot.listener.echo_cancel",
        description="autobot's echo canceller on the NUC: its PipeWire nodes.",
    )
    parser.add_argument("command", choices=("status", "install", "uninstall"))
    args = parser.parse_args(argv)
    try:
        config = load_config()
        require_nuc(config, "the echo canceller")
        where = places()
        if args.command == "install":
            return cmd_install(config.audio, where)
        if args.command == "uninstall":
            return cmd_uninstall(where)
        return cmd_status(config.audio, where)
    except (AudioError, ConfigError, EchoCancelError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
