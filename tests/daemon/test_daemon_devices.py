"""The device gate and the neighbour table (DK-8): no `ip` is run and no network is read."""

from __future__ import annotations

import json
import subprocess
import tomllib
from collections.abc import Sequence

import pytest

from autobot.config import Config, parse_config
from autobot.daemon.devices import (
    LOCAL_DEVICE,
    UNKNOWN,
    Admitted,
    DeviceGate,
    Refused,
    Seen,
    format_mac,
    refusal_page,
)
from autobot.daemon.neighbours import IP_NEIGH, IpNeigh, canonical, parse_neighbours

BASE = """
[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"
"""
TABLET = "192.168.86.31"
PHONE = "192.168.86.32"
STRANGER = "192.168.86.99"
NOBODY = "192.168.86.200"


def config(*macs: str) -> Config:
    devices = "".join(
        f'[[devices]]\nmac = "{mac}"\nlabel = "device {number}"\nperson = "Sam"\n'
        for number, mac in enumerate(macs, start=1)
    )
    return parse_config(tomllib.loads(BASE + devices))


class FakeNeighbours:
    """An address-to-MAC table a test fills in."""

    def __init__(self, **table: str) -> None:
        self.table = {
            TABLET: "aabbccddeeff",
            PHONE: "112233445566",
            STRANGER: "deadbeef0001",
            **table,
        }
        self.asked: list[str] = []

    def mac_of(self, address: str) -> str | None:
        self.asked.append(address)
        return self.table.get(address)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- the gate ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "written",
    ["AA:BB:CC:DD:EE:FF", "aa-bb-cc-dd-ee-ff", "aabb.ccdd.eeff", "aabbccddeeff"],
)
def test_a_listed_mac_is_admitted_whatever_its_case_or_separator(written: str) -> None:
    gate = DeviceGate(config(written), FakeNeighbours(), Clock())
    answer = gate.check(TABLET, "Chrome")
    assert isinstance(answer, Admitted)
    assert answer.device.label == "device 1" and answer.device.person == "Sam"
    assert answer.key == "aabbccddeeff"
    assert gate.seen == ()


def test_an_unlisted_mac_is_refused_with_a_page_that_names_it() -> None:
    gate = DeviceGate(config("AA:BB:CC:DD:EE:FF"), FakeNeighbours(), Clock())
    answer = gate.check(STRANGER, "Mozilla/5.0 (Linux; Android 14) Chrome/130")
    assert answer == Refused("deadbeef0001")
    page = refusal_page(answer.mac)
    assert "<h1>This device is not approved</h1>" in page
    assert "de:ad:be:ef:00:01" in page
    assert "Deck screen" in page
    # One plain page: no script, and nothing loaded from anywhere.
    assert "<script" not in page and "http" not in page and "src=" not in page


def test_a_peer_with_no_neighbour_entry_is_refused_as_unknown() -> None:
    gate = DeviceGate(config("AA:BB:CC:DD:EE:FF"), FakeNeighbours(), Clock())
    assert gate.check(NOBODY) == Refused(UNKNOWN)
    assert "unknown" in refusal_page(UNKNOWN)
    assert gate.seen == (Seen(UNKNOWN, 1000.0, ""),)
    assert format_mac(UNKNOWN) == UNKNOWN


def test_a_refused_mac_is_seen_once_with_its_later_time_newest_first() -> None:
    clock = Clock()
    gate = DeviceGate(config(), FakeNeighbours(), clock)
    gate.check(STRANGER, "Chrome on Android")
    clock.now = 1010.0
    gate.check(PHONE, "Safari")
    clock.now = 1020.0
    gate.check(STRANGER, "  Chrome   on\tAndroid 14 ")
    assert gate.seen == (
        Seen("deadbeef0001", 1020.0, "Chrome on Android 14"),
        Seen("112233445566", 1010.0, "Safari"),
    )
    # The browser's name is kept short, whatever it sends.
    gate.check(PHONE, "x" * 500)
    assert len(gate.seen[0].agent) == 120


def test_an_approval_is_read_at_the_next_connection() -> None:
    gate = DeviceGate(config(), FakeNeighbours(), Clock())
    assert isinstance(gate.check(STRANGER), Refused)
    assert gate.approved() == ()
    gate.reload(config("de:ad:be:ef:00:01"))
    assert isinstance(gate.check(STRANGER), Admitted)
    assert [device.key for device in gate.approved()] == ["deadbeef0001"]
    # It is no longer a device waiting to be approved.
    assert gate.seen == ()


def test_the_nuc_itself_is_admitted_without_an_entry_and_without_the_table() -> None:
    neighbours = FakeNeighbours()
    gate = DeviceGate(config(), neighbours, Clock())
    for address in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        answer = gate.check(address)
        assert answer == Admitted(LOCAL_DEVICE)
    assert neighbours.asked == [] and gate.seen == ()


def test_the_seen_list_is_bounded() -> None:
    table = {f"10.0.0.{number}": f"0000000000{number:02x}" for number in range(1, 80)}
    neighbours = FakeNeighbours()
    neighbours.table = table
    gate = DeviceGate(config(), neighbours, Clock())
    for address in table:
        gate.check(address)
    assert len(gate.seen) == 50
    assert gate.seen[0].mac == "00000000004f"


# --- the neighbour table ----------------------------------------------------------------

NEIGH = json.dumps(
    [
        {
            "dst": "192.168.86.31",
            "dev": "eno1",
            "lladdr": "AA:BB:CC:DD:EE:FF",
            "state": ["REACHABLE"],
        },
        {"dst": "192.168.86.40", "dev": "eno1", "state": ["FAILED"]},
        {
            "dst": "fe80::1",
            "dev": "eno1",
            "lladdr": "11:22:33:44:55:66",
            "state": ["STALE"],
        },
        "not an entry",
    ]
)


def test_the_table_is_parsed_from_json_and_an_entry_without_a_mac_is_left_out() -> None:
    assert parse_neighbours(NEIGH) == {
        "192.168.86.31": "aabbccddeeff",
        "fe80::1": "112233445566",
    }
    assert parse_neighbours("") == {}
    with pytest.raises(ValueError):
        parse_neighbours("192.168.86.31 dev eno1 lladdr aa:bb:cc:dd:ee:ff REACHABLE")
    with pytest.raises(ValueError):
        parse_neighbours('{"dst": "192.168.86.31"}')


def test_ip_neigh_is_one_json_call_for_both_families() -> None:
    calls: list[Sequence[str]] = []

    def run(argv: Sequence[str]) -> str:
        calls.append(argv)
        return NEIGH

    table = IpNeigh(run)
    assert table.mac_of("192.168.86.31") == "aabbccddeeff"
    assert table.mac_of("::ffff:192.168.86.31") == "aabbccddeeff"
    assert table.mac_of("fe80::1%eno1") == "112233445566"
    assert table.mac_of("192.168.86.40") is None
    assert table.mac_of("192.168.86.77") is None
    assert calls[0] == IP_NEIGH == ("ip", "-json", "neigh", "show")
    assert canonical("::ffff:10.0.0.1") == "10.0.0.1" and canonical("x") == "x"


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("ip"),
        subprocess.CalledProcessError(1, "ip"),
        subprocess.TimeoutExpired("ip", 2.0),
    ],
)
def test_a_table_that_cannot_be_read_admits_nobody(error: Exception) -> None:
    def run(argv: Sequence[str]) -> str:
        raise error

    assert IpNeigh(run).mac_of("192.168.86.31") is None
    assert IpNeigh(lambda argv: "garbage").mac_of("192.168.86.31") is None
