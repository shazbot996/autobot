"""The device gate: who may open the deck (DK-8). No drawing.

The deck has no login (DK-12). What it has is a list: `[[devices]]` in
`config/autobot.toml` names the household's devices by MAC address, each
with a label and the person who uses it. `DeviceGate.check` looks up the
MAC of the address a request came from (`autobot.daemon.neighbours`) and
answers `Admitted`, with the device's entry, or `Refused`.

A refused device is remembered in `seen`, in memory only: its MAC, when it
was last refused and the browser it said it was, newest first, one entry
to a MAC. That list is what the Deck screen shows the owner to approve
from; it is never written anywhere and is gone when the daemon stops. A
peer the neighbour table has no entry for is refused as `unknown`.

The refusal is one page that says so, names the MAC the device was seen as,
and says the owner approves it on the Deck screen. It carries no script.

The gate holds the configuration the daemon holds; `reload` takes a new
one, which is how an approval takes effect without a restart (plan choice
12). A loopback peer is the NUC itself: it is admitted as the room's own
screen, with no entry needed, so that the owner can open the deck on the
NUC.
"""

from __future__ import annotations

import html
import time
from collections.abc import Callable
from dataclasses import dataclass

from autobot.config import Config, DeviceConfig
from autobot.daemon.neighbours import NeighbourTable, canonical

# What a peer with no neighbour entry is seen as.
UNKNOWN = "unknown"
# The addresses that are the NUC itself.
LOOPBACK = ("127.0.0.1", "::1")
# The NUC's own entry: the deck opened on the NUC, in its own browser.
LOCAL_MAC = "000000000000"
LOCAL_DEVICE = DeviceConfig(mac=LOCAL_MAC, label="this NUC", person="")
# The most refused devices remembered.
SEEN_LIMIT = 50
# The longest browser name kept.
AGENT_CHARS = 120

REFUSED_TITLE = "This device is not approved"


@dataclass(frozen=True)
class Admitted:
    """A device on the list: its entry, with its label and its person."""

    device: DeviceConfig

    @property
    def key(self) -> str:
        """The device's normalised MAC: its session key and its listener source."""
        return self.device.key


@dataclass(frozen=True)
class Refused:
    """A device not on the list: the MAC it was seen as, or `unknown`."""

    mac: str


@dataclass(frozen=True)
class Seen:
    """A device the gate refused: what the Deck screen offers to approve."""

    mac: str
    # When it was last refused, on the gate's clock (the wall clock, in seconds).
    at: float
    # What its browser said it was; empty when it said nothing.
    agent: str


def format_mac(mac: str) -> str:
    """A normalised MAC as people write one: `aa:bb:cc:dd:ee:ff`."""
    if len(mac) != 12:
        return mac
    return ":".join(mac[index : index + 2] for index in range(0, 12, 2))


def refusal_page(mac: str) -> str:
    """The one page a refused device is shown. It carries no script."""
    seen = html.escape(format_mac(mac))
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{REFUSED_TITLE}</title>\n</head>\n<body>\n"
        f"<h1>{REFUSED_TITLE}</h1>\n"
        f"<p>autobot saw this device as <strong>{seen}</strong>.</p>\n"
        "<p>The owner approves a device on the Deck screen of autobot's "
        "interface on the NUC. Once it is approved, open this page again.</p>\n"
        "</body>\n</html>\n"
    )


class DeviceGate:
    """Admits the listed devices, and remembers the ones it refused."""

    def __init__(
        self,
        config: Config,
        neighbours: NeighbourTable,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._config = config
        self._neighbours = neighbours
        self._clock = clock
        # The refused devices, by MAC: in memory only.
        self._seen: dict[str, Seen] = {}

    def reload(self, config: Config) -> None:
        """Take a new configuration: an approval is read at the next connection."""
        self._config = config
        for device in config.devices:
            self._seen.pop(device.key, None)

    def approved(self) -> tuple[DeviceConfig, ...]:
        """The configured devices, in the file's order."""
        return self._config.devices

    def check(self, peer_address: str, user_agent: str = "") -> Admitted | Refused:
        """Whether the device at `peer_address` may open the deck."""
        if canonical(peer_address) in LOOPBACK:
            return Admitted(LOCAL_DEVICE)
        mac = self._neighbours.mac_of(peer_address)
        if mac is not None:
            device = self._config.device(mac)
            if device is not None:
                return Admitted(device)
        seen = mac or UNKNOWN
        self._seen.pop(seen, None)
        self._seen[seen] = Seen(
            seen, self._clock(), " ".join(user_agent.split())[:AGENT_CHARS]
        )
        while len(self._seen) > SEEN_LIMIT:
            self._seen.pop(next(iter(self._seen)))
        return Refused(seen)

    @property
    def seen(self) -> tuple[Seen, ...]:
        """The refused devices, newest first, one entry to a MAC."""
        return tuple(reversed(self._seen.values()))
