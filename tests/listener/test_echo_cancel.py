"""The echo canceller's nodes: the listener's check, and the install (EC-3, EC-17).

`wpctl` and `systemctl` are fakes, and the drop-ins are installed under a
temporary directory: no test asks PipeWire anything or restarts it.
"""

from __future__ import annotations

import signal
import socket
import tomllib
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from autobot.config import (
    CONFIG_ENV_VAR,
    AudioConfig,
    load_config,
    parse_config,
    resolve_repo_path,
)
from autobot.listener import echo_cancel, service
from autobot.listener.audio import AudioError
from autobot.listener.echo_cancel import (
    ALSA_DEPLOY,
    PIPEWIRE_DEPLOY,
    RAW_DEVICE,
    EchoCancelError,
    EchoCancelMissing,
    alsa_devices,
    install,
    missing_nodes,
    places,
    require_nodes,
    uninstall,
)
from autobot.tui.runner import CommandResult
from autobot.tui.state import State, down_reason, explain

AUDIO = AudioConfig(input_device="autobot_ec_source", output_device="autobot_ec_sink")

# `wpctl status` on the NUC with the canceller loaded, as read on 2026-11-28.
WITH_NODES = """\
PipeWire 'pipewire-0' [1.0.5, schiele@branch, cookie:1]

Audio
 ├─ Devices:
 │      46. Built-in Audio                      [alsa]
 │      47. AIRHUG 21                           [alsa]
 │
 ├─ Sinks:
 │  *   48. Built-in Audio Analog Stereo        [vol: 1.00]
 │      83. autobot_ec_sink                     [vol: 1.00]
 │
 ├─ Sink endpoints:
 │
 ├─ Sources:
 │      49. Built-in Audio Analog Stereo        [vol: 1.00]
 │  *   87. AIRHUG 21 Analog Stereo             [vol: 0.94]
 │      95. autobot_ec_source                   [vol: 1.00]
 │
 ├─ Source endpoints:
 │
 └─ Streams:

Video
"""
WITHOUT_NODES = "\n".join(
    line for line in WITH_NODES.splitlines() if "autobot_ec" not in line
)
NO_SOURCE = "\n".join(
    line for line in WITH_NODES.splitlines() if "autobot_ec_source" not in line
)


class FakeRun:
    """`wpctl status` answering what it is told, and `systemctl` that records."""

    def __init__(self, status: str = WITH_NODES, ok: bool = True) -> None:
        self.status = status
        self.ok = ok
        # What `status` becomes after each restart, in order; the last one stays.
        self.after_restart: list[str] = []
        self.calls: list[list[str]] = []
        self.restart_ok = True

    def __call__(self, argv: Sequence[str]) -> CommandResult:
        self.calls.append(list(argv))
        if argv[0] == "systemctl":
            if not self.restart_ok:
                return CommandResult(1, "Failed to restart pipewire.service: boom")
            if self.after_restart:
                self.status = self.after_restart.pop(0)
            return CommandResult(0, "")
        if not self.ok:
            return CommandResult(127, "command not found: wpctl")
        return CommandResult(0, self.status)

    @property
    def restarts(self) -> int:
        return sum(call[0] == "systemctl" for call in self.calls)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


# --- the listener's check ---------------------------------------------------------


def test_both_nodes_present_is_no_refusal() -> None:
    require_nodes(AUDIO, FakeRun())
    assert missing_nodes(AUDIO, FakeRun()) == []


def test_a_missing_source_is_named_with_what_installs_it() -> None:
    with pytest.raises(EchoCancelMissing) as refused:
        require_nodes(AUDIO, FakeRun(NO_SOURCE))
    assert str(refused.value) == (
        "the echo-cancel source autobot_ec_source is not in PipeWire: "
        "'make echo-cancel-install' installs deploy/pipewire/autobot-echo-cancel.conf"
    )
    # It is an audio fault, so the listener's exit status is the one that is retried.
    assert isinstance(refused.value, AudioError)


def test_the_source_is_looked_for_among_sources_and_the_sink_among_sinks() -> None:
    swapped = replace(
        AUDIO, input_device="autobot_ec_sink", output_device="autobot_ec_source"
    )
    lines = missing_nodes(swapped, FakeRun())
    assert len(lines) == 2
    assert lines[0].startswith("the echo-cancel source autobot_ec_sink is not")
    assert lines[1].startswith("the echo-cancel sink autobot_ec_source is not")


def test_the_plain_pipewire_device_is_not_an_echo_cancelled_source() -> None:
    plain = replace(AUDIO, input_device="pipewire", output_device="pipewire")
    with pytest.raises(EchoCancelMissing, match="echo-cancel source pipewire is not"):
        require_nodes(plain, FakeRun())


def test_pipewire_that_cannot_be_asked_is_a_refusal_too() -> None:
    with pytest.raises(EchoCancelMissing) as refused:
        require_nodes(AUDIO, FakeRun(ok=False))
    assert str(refused.value) == (
        "cannot ask PipeWire for the echo-cancel nodes: command not found: wpctl"
    )


CONFIG_TEXT = """
[host]
nuc_hostname = "nuc"

[audio]
input_device = "autobot_ec_source"
output_device = "autobot_ec_sink"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"
"""


def test_the_listener_exits_1_without_the_source_and_the_main_screen_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    config.write_text(CONFIG_TEXT)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config))
    monkeypatch.setattr(socket, "gethostname", lambda: "nuc")
    # main() installs signal handlers; keep the test process's own.
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    fake = FakeRun(NO_SOURCE)
    monkeypatch.setattr(
        echo_cancel, "run_command", lambda argv, timeout=0.0: fake(argv)
    )

    def never(*args: object) -> None:
        raise AssertionError("the microphone was opened without the canceller")

    monkeypatch.setattr(service, "run", never)
    # Status 1 is the one systemd retries: PipeWire may yet provide the node.
    assert service.main() == service.EXIT_TRANSIENT == 1
    line = capsys.readouterr().err.strip()
    assert line.startswith(
        "the echo-cancel source autobot_ec_source is not in PipeWire"
    )
    assert "\n" not in line
    # The unit appends what the listener prints to its log; the main screen
    # shows the log's last line as the reason the listener is down.
    log = tmp_path / "run" / "listener.log"
    log.parent.mkdir()
    log.write_text(
        "2026-11-28T10:00:00-05:00 listener: stopped\n" + line + "\n\n",
        encoding="utf-8",
    )
    assert down_reason(tmp_path) == line
    shown = explain(State.LISTENER_DOWN, None, down_reason(tmp_path))
    assert shown.startswith(f"{line}. a model is installed but the listener is not")
    # The reason belongs to that state only.
    assert explain(State.INSTALLED, None, line) == explain(State.INSTALLED)


def test_a_listener_that_stopped_as_asked_has_no_reason(tmp_path: Path) -> None:
    assert down_reason(tmp_path) == ""
    log = tmp_path / "run" / "listener.log"
    log.parent.mkdir()
    log.write_text("2026-11-28T10:00:00-05:00 listener: stopped\n", encoding="utf-8")
    assert down_reason(tmp_path) == ""
    log.write_text(
        "2026-11-28T10:00:00-05:00 listener: cannot open the input device: busy\n"
    )
    assert down_reason(tmp_path) == "cannot open the input device: busy"


# --- the install --------------------------------------------------------------------


def test_install_puts_both_drop_ins_in_place_and_restarts_pipewire(
    tmp_path: Path,
) -> None:
    where = places(tmp_path)
    fake = FakeRun(WITHOUT_NODES)
    fake.after_restart = [WITH_NODES]
    clock = FakeClock()
    install(AUDIO, where, run=fake, restart=fake, clock=clock, sleep=clock.sleep)
    assert where.pipewire == (
        tmp_path / "pipewire" / "pipewire.conf.d" / "autobot-echo-cancel.conf"
    )
    assert where.pipewire.read_text() == resolve_repo_path(PIPEWIRE_DEPLOY).read_text()
    assert where.alsa.read_text() == resolve_repo_path(ALSA_DEPLOY).read_text()
    assert where.asoundrc.read_text() == f"<{where.alsa}>\n"
    assert fake.calls[0] == ["systemctl", "--user", "restart", "pipewire.service"]
    assert fake.restarts == 1


def test_install_keeps_what_asoundrc_held_and_adds_its_line_once(
    tmp_path: Path,
) -> None:
    where = places(tmp_path)
    where.asoundrc.parent.mkdir(parents=True)
    where.asoundrc.write_text("defaults.pcm.card 1")
    fake = FakeRun()
    for _ in range(2):
        install(AUDIO, where, run=fake, restart=fake)
    assert where.asoundrc.read_text() == f"defaults.pcm.card 1\n<{where.alsa}>\n"
    # Uninstalling takes only its own line back out.
    removed = uninstall(where, restart=fake)
    assert set(removed) == {where.pipewire, where.alsa, where.asoundrc}
    assert where.asoundrc.read_text() == "defaults.pcm.card 1\n"
    assert not where.pipewire.exists() and not where.alsa.exists()


def test_install_waits_for_the_nodes_to_appear(tmp_path: Path) -> None:
    where = places(tmp_path)
    fake = FakeRun(WITHOUT_NODES)
    clock = FakeClock()

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock.now >= 2.0:
            fake.status = WITH_NODES

    install(AUDIO, where, run=fake, restart=fake, clock=clock, sleep=sleep)
    assert where.pipewire.is_file() and clock.now == pytest.approx(2.0)


def test_an_install_whose_nodes_never_come_is_taken_back(tmp_path: Path) -> None:
    where = places(tmp_path)
    fake = FakeRun(WITHOUT_NODES)
    clock = FakeClock()
    with pytest.raises(EchoCancelError) as failed:
        install(AUDIO, where, run=fake, restart=fake, clock=clock, sleep=clock.sleep)
    assert str(failed.value).startswith(
        "taken back: the echo-cancel source autobot_ec_source is not in PipeWire"
    )
    # Nothing is left behind, and PipeWire was restarted again without it.
    assert not where.pipewire.exists() and not where.alsa.exists()
    assert not where.asoundrc.exists()
    assert fake.restarts == 2


def test_a_pipewire_that_does_not_restart_leaves_nothing_installed(
    tmp_path: Path,
) -> None:
    where = places(tmp_path)
    fake = FakeRun()
    fake.restart_ok = False
    with pytest.raises(EchoCancelError, match="PipeWire did not restart"):
        install(AUDIO, where, run=fake, restart=fake)
    assert not where.pipewire.exists() and not where.alsa.exists()


def test_uninstall_with_nothing_installed_restarts_nothing(tmp_path: Path) -> None:
    fake = FakeRun()
    assert uninstall(places(tmp_path), restart=fake) == []
    assert fake.calls == []
    # An asoundrc the install made, holding only its line, goes with it.
    where = places(tmp_path)
    install(AUDIO, where, run=fake, restart=fake)
    uninstall(where, restart=fake)
    assert not where.asoundrc.exists()


def test_the_install_paths_follow_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert places().alsa == tmp_path / "xdg" / "alsa" / "autobot-echo-cancel.conf"
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert places().asoundrc == tmp_path / "home" / ".config" / "alsa" / "asoundrc"


def test_the_commands_refuse_off_the_nuc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    config.write_text(CONFIG_TEXT)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config))
    monkeypatch.setattr(socket, "gethostname", lambda: "wsl-box")
    for command in ("status", "install", "uninstall"):
        assert echo_cancel.main([command]) == 1
        assert capsys.readouterr().err == (
            "the echo canceller runs on the NUC only; this host is wsl-box\n"
        )


def test_install_refuses_while_the_listener_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "autobot.toml"
    config.write_text(CONFIG_TEXT)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(socket, "gethostname", lambda: "nuc")
    monkeypatch.setattr(echo_cancel, "_listener_runs", lambda: True)
    for command in ("install", "uninstall"):
        assert echo_cancel.main([command]) == 1
        assert "the listener is running: stop it with 'make down' first" in (
            capsys.readouterr().err
        )
    assert not (tmp_path / "xdg").exists()


# --- the drop-ins and the shipped configuration agree ---------------------------------


def test_the_shipped_config_names_the_nodes_the_drop_ins_make() -> None:
    audio = load_config(resolve_repo_path("config/autobot.toml")).audio
    assert (audio.input_device, audio.output_device, audio.raw_input_device) == (
        "autobot_ec_source",
        "autobot_ec_sink",
        RAW_DEVICE,
    )
    pipewire = resolve_repo_path(PIPEWIRE_DEPLOY).read_text()
    alsa = resolve_repo_path(ALSA_DEPLOY).read_text()
    assert "libpipewire-module-echo-cancel" in pipewire
    assert "library.name = aec/libspa-aec-webrtc" in pipewire
    for node in (audio.input_device, audio.output_device):
        # The node's name, and the same as its description for `wpctl status`.
        assert f'node.name = "{node}"' in pipewire
        assert f'node.description = "{node}"' in pipewire
    # An ALSA device for each, named as the configuration names it.
    assert (
        f'pcm.{audio.input_device} {{\n\ttype pipewire\n\tcapture_node "{audio.input_device}"'
        in alsa
    )
    assert (
        f'pcm.{audio.output_device} {{\n\ttype pipewire\n\tplayback_node "{audio.output_device}"'
        in alsa
    )
    assert f"pcm.{RAW_DEVICE} {{\n\ttype pipewire\n\tcapture_node " in alsa
    # The reference is delayed to where this NUC's microphone hears it, with
    # room in the buffer for the delay, and the gain control is off.
    assert "buffer.play_delay = 6480/48000" in pipewire
    assert "buffer.max_size = 500" in pipewire
    assert "webrtc.gain_control = false" in pipewire
    # The raw device reads the same microphone the canceller captures from.
    microphone = "alsa_input.usb-Generic_AIRHUG_21_AIRHUG_21-00.analog-stereo"
    assert pipewire.count(microphone) == 1 and alsa.count(microphone) == 1


def test_a_configured_device_portaudio_does_not_list_is_named() -> None:
    audio = replace(AUDIO, raw_input_device=RAW_DEVICE)
    names = ["pipewire", "autobot_ec_source", "autobot_ec_sink", RAW_DEVICE]
    assert alsa_devices(audio, names) == []
    lines = alsa_devices(audio, ["pipewire", "autobot_ec_source"])
    fix = "'make echo-cancel-install' installs deploy/alsa/autobot-echo-cancel.conf"
    assert lines == [
        f"[audio] output_device = 'autobot_ec_sink' is not an audio device here: {fix}",
        f"[audio] raw_input_device = '{RAW_DEVICE}' is not an audio device here: {fix}",
    ]
    # A device given by its index is not looked for by name.
    by_index = parse_config(
        tomllib.loads(CONFIG_TEXT.replace('"autobot_ec_source"', "3"))
    ).audio
    assert alsa_devices(by_index, ["autobot_ec_sink"]) == []
