"""The Deck screen: the daemon, and the household's devices the deck admits.

The deck is autobot in a browser, served by the daemon on the house LAN.
This screen runs the daemon and keeps the device list (DK-35). It shows
whether the daemon runs, the address to open, where the certificate the
devices must trust is, the approved devices and the devices the daemon has
seen and refused (DK-8). Approving a seen device asks for its label and the
person who uses it and writes one `[[devices]]` entry; an approved device is
edited or removed the same way.

Every entry that touches the daemon runs `python -m autobot.daemon.control
<action>` and shows what it printed. The daemon is not imported; that
command is the whole contract. What the daemon knows comes from `control
status --json`, one JSON object. Every write goes to `config/autobot.toml`
through `autobot.tui.config_edit`, keeping the file's comments (TS-10), and
is followed by `control reload`, so the daemon reads the list again.

The certificate is only looked for, never read, and nothing here shows a
key. The reading of the status and the lines of the panel do no drawing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from autobot.config import Config, ConfigError, DeviceConfig, normalise_mac
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change, ConfigEditError
from autobot.tui.menu import MenuItem
from autobot.tui.runner import (
    DAEMON_CONTROL_MODULE,
    CommandResult,
    daemon_control_argv,
    daemon_status_argv,
)
from autobot.tui.ui import Canvas, Rect, fit

TABLE = "devices"
# The certificate of the local authority the devices must trust (DK-38),
# under the repository root. Only whether it is there is looked at.
CA_CERTIFICATE = Path("secrets/deck/ca.crt")
# What the daemon reports a refused peer as when it has no neighbour entry
# (DK-8): there is no MAC to approve.
UNKNOWN_MAC = "unknown"
# (action, label, hint)
ACTIONS = (
    ("up", "Start", "Start the daemon"),
    ("down", "Stop", "Stop the daemon"),
    ("status", "Status", "Ask the daemon again: its sessions and the devices it saw"),
    ("install", "Install the unit", "Write the daemon's systemd user unit"),
)
NOT_BUILT = f"The daemon is not built yet ({DAEMON_CONTROL_MODULE} is missing)."
NO_DEVICES = "(no device is approved)"
NOT_ASKED = "(the daemon has not answered: its seen devices are not known)"
NONE_SEEN = "(the daemon has refused no device)"
# What follows a write when the daemon is not there to be told.
READ_AT_START = "the daemon reads it when it starts"
# The panel's rows: a heading and two lines for each of its two lists.
PANEL_ROWS = 6

_MAC_KEY = re.compile(r"[0-9a-f]{12}")


@dataclass(frozen=True)
class SeenDevice:
    """A device the daemon refused (DK-8): its MAC, when, and the browser's name."""

    # Normalised: twelve hexadecimal digits, or `unknown`.
    mac: str
    # Unix time of the last refusal.
    at: float = 0.0
    agent: str = ""

    @property
    def approvable(self) -> bool:
        """Whether there is a MAC to approve: a peer seen as `unknown` has none."""
        return _MAC_KEY.fullmatch(self.mac) is not None


@dataclass(frozen=True)
class DeckStatus:
    """What `control status --json` said, as far as this screen shows it."""

    running: bool
    address: str = ""
    sessions: int = 0
    # The normalised MACs of the approved devices that have a page open.
    connected: frozenset[str] = frozenset()
    # Newest first, as the daemon lists them.
    seen: tuple[SeenDevice, ...] = ()


def format_mac(mac: str) -> str:
    """A MAC address as the config file has it: `aa:bb:cc:dd:ee:ff`."""
    key = normalise_mac(mac)
    return ":".join(key[index : index + 2] for index in range(0, len(key), 2))


def deck_address(config: Config) -> str:
    """The address a device opens: the deck's first host name and its port."""
    return f"https://{config.deck.hostnames[0]}:{config.deck.port}"


def _tables(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def parse_status(output: str) -> DeckStatus | None:
    """The status in what the command printed; None when no line of it is one.

    The command prints one JSON object. A line that is not one, such as a
    refusal off the NUC, is passed over.
    """
    for line in [output, *output.splitlines()]:
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if not isinstance(data, Mapping) or "running" not in data:
            continue
        seen: list[SeenDevice] = []
        for item in _tables(data.get("seen")):
            at = item.get("at")
            seen.append(
                SeenDevice(
                    mac=normalise_mac(str(item.get("mac", UNKNOWN_MAC))),
                    at=float(at)
                    if isinstance(at, int | float) and not isinstance(at, bool)
                    else 0.0,
                    agent=" ".join(str(item.get("agent", "")).split()),
                )
            )
        return DeckStatus(
            running=data["running"] is True,
            address=str(data.get("address", "")),
            sessions=len(_tables(data.get("sessions"))),
            connected=frozenset(
                normalise_mac(str(item.get("mac", "")))
                for item in _tables(data.get("devices"))
                if item.get("connected") is True
            ),
            seen=tuple(seen),
        )
    return None


def refused(status: DeckStatus | None, config: Config) -> list[SeenDevice]:
    """The seen devices still to decide on: those the config file does not list.

    A device just approved stays in the daemon's list until it connects; it
    is left out here, so it is not offered twice.
    """
    if status is None:
        return []
    return [seen for seen in status.seen if config.device(seen.mac) is None]


def age_text(seconds: float) -> str:
    """How long ago, in one short phrase."""
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} d ago"


def device_line(device: DeviceConfig, connected: bool = False) -> str:
    """One approved device in one line: its label, its person and its MAC."""
    parts = [
        device.label or "(no label)",
        device.person or "(the owner)",
        format_mac(device.mac),
    ]
    return "  ".join(parts) + ("  connected" if connected else "")


def seen_line(seen: SeenDevice, now: float) -> str:
    """One refused device in one line: its MAC, the browser's name and when."""
    mac = (
        format_mac(seen.mac)
        if seen.approvable
        else "unknown (no MAC: not on this network)"
    )
    parts = [mac, seen.agent, age_text(now - seen.at) if seen.at else ""]
    return "  ".join(part for part in parts if part)


def panel_lines(
    config: Config, status: DeckStatus | None, now: float, rows: int
) -> list[tuple[str, str]]:
    """The panel as (text, role) lines: the approved devices, then the seen ones.

    At most `rows` lines. Each list keeps its heading, which counts it, and
    gives up its last lines to "and N more" when the two do not fit.
    """
    connected = status.connected if status else frozenset()
    waiting = refused(status, config)
    approved = [
        (device_line(device, device.key in connected), "normal")
        for device in config.devices
    ] or [(NO_DEVICES, "dim")]
    if status is None:
        seen = [(NOT_ASKED, "dim")]
    else:
        seen = [(seen_line(device, now), "warning") for device in waiting] or [
            (NONE_SEEN, "dim")
        ]
    # The two headings take two rows; the approved list gets the larger half.
    room = max(0, rows - 2)
    seen_room = min(len(seen), max(room // 2, room - len(approved)))
    approved_room = room - seen_room
    return [
        (f"Approved devices ({len(config.devices)})", "heading"),
        *_shortened(approved, approved_room),
        (f"Seen and refused ({len(waiting)})", "heading"),
        *_shortened(seen, seen_room),
    ][: max(0, rows)]


def _shortened(lines: Sequence[tuple[str, str]], room: int) -> list[tuple[str, str]]:
    """`lines` in `room` rows: the last row says how many more there are."""
    if len(lines) <= room:
        return list(lines)
    if room <= 0:
        return []
    return [*lines[: room - 1], (f"... and {len(lines) - room + 1} more", "dim")]


def label_complaint(text: str) -> str | None:
    """Why `text` cannot be a device's label; None when it can."""
    if not text.strip():
        return "type what the device is called, for example kitchen tablet"
    return None


class DeckScreen(MenuView):
    title = "Deck"
    facts_title = "The deck's daemon"
    panel_rows = PANEL_ROWS

    def enter(self) -> None:
        # What the daemon last said; None until it has answered.
        self.status: DeckStatus | None = None
        # The one line the status command ended with when it gave no status.
        self.trouble = ""
        self.refresh(quiet=True)

    # --- the daemon -----------------------------------------------------------

    def built(self) -> bool:
        return self.app.services.module_available(DAEMON_CONTROL_MODULE)

    def refresh(self, *, quiet: bool = False) -> None:
        """Ask the daemon where it stands. `quiet` leaves the message bar alone."""
        app = self.app
        if not self.built():
            self.status, self.trouble = None, NOT_BUILT
            if not quiet:
                app.error(NOT_BUILT)
            return
        result = app.run_command("Status", daemon_status_argv())
        self.status = parse_status(result.output)
        self.trouble = "" if self.status else result.summary()
        if quiet:
            return
        if self.status is None:
            app.error(f"Status failed: {self.trouble}")
        else:
            app.say(f"Status: {self.daemon_text()}", "ok")

    def run(self, action: str) -> None:
        """Run one control action; the daemon is asked where it stands after it."""
        if action == "status":
            self.refresh()
            return
        app = self.app
        label = next(entry[1] for entry in ACTIONS if entry[0] == action)
        if not self.built():
            self.trouble = NOT_BUILT
            app.error(NOT_BUILT)
            return
        result = app.run_command(label, daemon_control_argv(action))
        self.refresh(quiet=True)
        if result.ok:
            app.say(f"{label}: {result.summary()}", "ok")
        else:
            app.error(f"{label} failed: {result.summary()}")

    def reload(self, saved: str) -> None:
        """Have the daemon read the device list again, and say what was saved.

        A daemon that is not running has nothing to read again: it reads the
        list when it starts, and that is said, not shown as trouble.
        """
        app = self.app
        result: CommandResult | None = None
        if self.built():
            result = app.run_command("Reload", daemon_control_argv("reload"))
        if result is not None and result.ok:
            app.say(f"{saved}; the daemon has read it", "ok")
        elif result is not None and self.status is not None and self.status.running:
            app.say(
                f"{saved}; reload failed: {result.summary()}",
                "warning",
            )
        else:
            app.say(f"{saved}; {READ_AT_START}", "ok")

    # --- the device list ------------------------------------------------------

    def write(self, saved: str, table_edit: partial[Config]) -> bool:
        """Make one change to `[[devices]]` and tell the daemon. False when refused."""
        app = self.app
        try:
            app.config = table_edit()
        except (ConfigError, ConfigEditError) as error:
            app.error(f"Not saved: {error}")
            return False
        self.reload(saved)
        return True

    def ask(self, title: str, label: str, person: str) -> tuple[str, str] | None:
        """Ask for a device's label, then its person; None when either is cancelled."""
        app = self.app
        new_label = app.prompt(
            title, "What the device is called:", label, label_complaint
        )
        if new_label is None:
            return None
        new_person = app.prompt(title, "Who uses it (empty for the owner):", person)
        if new_person is None:
            return None
        return " ".join(new_label.split()), " ".join(new_person.split())

    def approve(self) -> None:
        """Approve a device the daemon refused: one new `[[devices]]` entry (DK-35)."""
        app = self.app
        candidates = [
            seen for seen in refused(self.status, app.config) if seen.approvable
        ]
        if not candidates:
            app.error(
                "No seen device to approve: open the deck on the device, "
                "then choose Status"
            )
            return
        now = app.services.wall_clock().timestamp()
        chosen = app.pick(
            "Approve a seen device", [seen_line(seen, now) for seen in candidates]
        )
        if chosen is None:
            return
        mac = format_mac(candidates[chosen].mac)
        answer = self.ask(f"Approve {mac}", "", "")
        if answer is None:
            return
        label, person = answer
        self.write(
            f"Approved {label} ({mac})",
            partial(
                app.services.store.append,
                TABLE,
                {"mac": mac, "label": label, "person": person},
            ),
        )

    def choose(self, title: str) -> int | None:
        """The index of the approved device the owner picks; None when none is."""
        devices = self.app.config.devices
        if not devices:
            self.app.error("No device is approved yet")
            return None
        return self.app.pick(title, [device_line(device) for device in devices])

    def edit(self) -> None:
        """Change an approved device's label and person."""
        app = self.app
        index = self.choose("Edit a device")
        if index is None:
            return
        device = app.config.devices[index]
        answer = self.ask(f"Edit {format_mac(device.mac)}", device.label, device.person)
        if answer is None:
            return
        label, person = answer
        if (label, person) == (device.label, device.person):
            app.say("Nothing changed")
            return
        self.write(
            f"Saved {label} ({format_mac(device.mac)})",
            partial(
                app.services.store.update,
                Change(TABLE, "label", label, index),
                Change(TABLE, "person", person, index),
            ),
        )

    def remove(self) -> None:
        """Drop an approved device: the deck refuses it from its next connection."""
        app = self.app
        index = self.choose("Remove a device")
        if index is None:
            return
        device = app.config.devices[index]
        name = f"{device.label or '(no label)'} ({format_mac(device.mac)})"
        if not app.confirm("Remove a device", [f"Remove {name}?"]):
            return
        self.write(f"Removed {name}", partial(app.services.store.remove, TABLE, index))

    # --- drawing ------------------------------------------------------------

    def daemon_text(self) -> str:
        status = self.status
        if status is None:
            return self.trouble or "not asked"
        if not status.running:
            return "not running"
        sessions = f"{status.sessions} session{'' if status.sessions == 1 else 's'}"
        return f"running, {sessions}"

    def facts(self) -> list[tuple[str, str, str]]:
        app = self.app
        status = self.status
        present = (app.services.repo / CA_CERTIFICATE).is_file()
        waiting = len(refused(status, app.config))
        return [
            (
                "Daemon",
                self.daemon_text(),
                "ok" if status is not None and status.running else "warning",
            ),
            ("Address", deck_address(app.config), "value"),
            (
                "Certificate",
                f"{CA_CERTIFICATE} "
                + ("(present)" if present else "(missing: run make deck-cert)"),
                "value" if present else "warning",
            ),
            (
                "Devices",
                f"{len(app.config.devices)} approved, {waiting} seen and refused",
                "warning" if waiting else "value",
            ),
        ]

    def items(self) -> list[MenuItem]:
        items = [
            MenuItem(label, partial(self.run, action), hint)
            for action, label, hint in ACTIONS
        ]
        items.extend(
            [
                MenuItem(
                    "Approve a seen device...",
                    self.approve,
                    "Admit a device the daemon refused: its label and its person",
                ),
                MenuItem(
                    "Edit a device...",
                    self.edit,
                    "Change an approved device's label and person",
                ),
                MenuItem(
                    "Remove a device...",
                    self.remove,
                    "Stop admitting an approved device",
                ),
                MenuItem("Back", self.app.pop, "Return to the main menu"),
            ]
        )
        return items

    def draw_panel(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = rect.width - 2
        now = self.app.services.wall_clock().timestamp()
        lines = panel_lines(self.app.config, self.status, now, rect.height)
        for row, (text, role) in enumerate(lines):
            canvas.put_in(rect, row, 1, fit(text, width), getattr(theme, role))
