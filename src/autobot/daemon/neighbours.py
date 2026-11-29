"""Which MAC address an IP address on the LAN belongs to (DK-8). No drawing.

The deck admits a device by its MAC address. A request arrives from an IP
address, and the kernel's neighbour table says which MAC that address is:
`IpNeigh` reads it with `ip -json neigh show`, IPv4 and IPv6 in one call,
and takes each entry's `lladdr`. The output is parsed as JSON, so that a
change in `ip`'s format is a parse error and never a wrong MAC (plan
choice 4).

An address the table has no entry for answers `None`: the device is then
refused as `unknown`. The table is read for each check; a page is opened
rarely, and a stale answer could admit the wrong device.

`NeighbourTable` is the seam: the tests give a fake.
"""

from __future__ import annotations

import ipaddress
import json
import subprocess
from collections.abc import Callable, Sequence
from typing import Protocol

from autobot.config import normalise_mac

# The read of the neighbour table: every family, as JSON.
IP_NEIGH = ("ip", "-json", "neigh", "show")
# How long `ip` may take, in seconds.
IP_TIMEOUT = 2.0

# Runs a command and gives its standard output; `OSError` or a non-zero exit raise.
type Run = Callable[[Sequence[str]], str]


class NeighbourTable(Protocol):
    """The LAN's address-to-MAC table."""

    def mac_of(self, address: str) -> str | None:
        """The normalised MAC of `address`; None when the table has no entry."""
        ...


def _run(argv: Sequence[str]) -> str:
    done = subprocess.run(
        list(argv), capture_output=True, text=True, timeout=IP_TIMEOUT, check=True
    )
    return done.stdout


def canonical(address: str) -> str:
    """An address as the table writes it: an IPv4-mapped IPv6 address as its IPv4."""
    try:
        parsed = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)
    return str(parsed)


def parse_neighbours(output: str) -> dict[str, str]:
    """`ip -json neigh show`'s entries: each address with its normalised MAC.

    An entry without `lladdr` (one that failed, or is incomplete) is left
    out. Output that is not the JSON list `ip` writes raises `ValueError`.
    """
    entries = json.loads(output) if output.strip() else []
    if not isinstance(entries, list):
        # A value error like any other output that is not `ip`'s JSON.
        raise ValueError("ip -json neigh did not answer a list")  # noqa: TRY004
    found: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        address, mac = entry.get("dst"), entry.get("lladdr")
        if isinstance(address, str) and isinstance(mac, str) and mac.strip():
            found[canonical(address)] = normalise_mac(mac)
    return found


class IpNeigh:
    """The kernel's neighbour table, read with `ip -json neigh show`."""

    def __init__(self, run: Run = _run) -> None:
        self._run = run

    def mac_of(self, address: str) -> str | None:
        try:
            table = parse_neighbours(self._run(IP_NEIGH))
        except (OSError, ValueError, subprocess.SubprocessError):
            # The table cannot be read: no device is admitted on a guess.
            return None
        return table.get(canonical(address))
