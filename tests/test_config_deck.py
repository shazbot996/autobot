"""`[deck]`, `[[devices]]` and an agent's `pages` (DK-4, DK-8, DK-32)."""

from __future__ import annotations

import tomllib
from typing import Any

import pytest

from autobot.config import (
    ConfigError,
    DeckConfig,
    DeviceConfig,
    load_config,
    normalise_mac,
    page_complaint,
    parse_config,
)

BASE = """
[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"
"""


def parsed(extra: str = "") -> Any:
    return parse_config(tomllib.loads(BASE + extra))


def test_the_shipped_file_has_the_deck_on_8443_and_no_device() -> None:
    config = load_config()
    assert config.deck == DeckConfig(
        port=8443, hostnames=("branch.local", "branch.lan")
    )
    assert config.devices == ()
    assert parsed().deck == DeckConfig() and parsed().devices == ()


def test_a_privileged_port_is_refused_in_one_line() -> None:
    with pytest.raises(ConfigError) as refused:
        parsed("[deck]\nport = 443\n")
    message = str(refused.value)
    assert message.startswith("[deck] port = 443 is not valid: a port is above 1023")
    assert "\n" not in message
    with pytest.raises(ConfigError, match=r"\[deck\] port = 70000 is not valid"):
        parsed("[deck]\nport = 70000\n")
    assert parsed("[deck]\nport = 9443\n").deck.port == 9443


def test_the_hostnames_are_read_and_checked() -> None:
    deck = parsed('[deck]\nhostnames = ["Branch.Local", "deck.lan"]\n').deck
    assert deck.hostnames == ("branch.local", "deck.lan")
    with pytest.raises(ConfigError, match=r"\[deck\] hostnames must be a list"):
        parsed('[deck]\nhostnames = "branch.local"\n')
    with pytest.raises(ConfigError, match=r"unknown key"):
        parsed("[deck]\nbind = 1\n")


def devices(*macs: str) -> str:
    return "".join(
        f'[[devices]]\nmac = "{mac}"\nlabel = "tablet {number}"\nperson = "Sam"\n'
        for number, mac in enumerate(macs, start=1)
    )


def test_a_device_is_found_by_its_mac_whatever_the_case_or_separator() -> None:
    config = parsed(devices("AA:BB:CC:DD:EE:FF", "11-22-33-44-55-66"))
    first = config.device("aabbccddeeff")
    assert first == DeviceConfig(
        mac="AA:BB:CC:DD:EE:FF", label="tablet 1", person="Sam"
    )
    assert first.key == "aabbccddeeff"
    assert config.device("AA-BB-CC-DD-EE-FF") is first
    assert config.device("1122.3344.5566") is config.devices[1]
    assert config.device("00:00:00:00:00:00") is None
    assert normalise_mac("AA:BB:cc-dd.EE ff") == "aabbccddeeff"


def test_one_mac_written_two_ways_is_a_duplicate() -> None:
    with pytest.raises(ConfigError) as refused:
        parsed(devices("AA:BB:CC:DD:EE:FF", "aa-bb-cc-dd-ee-ff"))
    assert str(refused.value) == (
        "[devices #2] mac = 'aa-bb-cc-dd-ee-ff' is listed more than once"
    )


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('[[devices]]\nmac = "aa:bb"\n', "is not valid: a MAC address is twelve"),
        ('[[devices]]\nlabel = "x"\n', "mac"),
        ('[[devices]]\nmac = "aa:bb:cc:dd:ee:ff"\nowner = "x"\n', "unknown key"),
        ("devices = 3\n" + "", "must be an array of tables"),
    ],
)
def test_a_bad_device_is_one_line(table: str, message: str) -> None:
    text = table + BASE if table.startswith("devices") else BASE + table
    with pytest.raises(ConfigError, match=message):
        parse_config(tomllib.loads(text))


def agent(pages: str) -> str:
    return f'[[agents]]\nname = "question"\npages = {pages}\n'


def test_a_page_is_https_and_on_the_houses_network() -> None:
    config = parsed(
        agent(
            '["https://192.168.86.10/", "https://cams.local/view", "https://branch.lan:8443/x"]'
        )
    )
    assert config.agent("question").pages == (
        "https://192.168.86.10/",
        "https://cams.local/view",
        "https://branch.lan:8443/x",
    )
    assert config.agent("camera").pages == ()
    with pytest.raises(ConfigError) as refused:
        parsed(agent('["http://192.168.86.10/"]'))
    assert "pages has 'http://192.168.86.10/', which is not valid" in str(refused.value)
    assert "https://" in str(refused.value)
    for url in ("https://example.com/", "https://8.8.8.8/", "https:///nowhere"):
        with pytest.raises(ConfigError, match="which is not valid"):
            parsed(agent(f'["{url}"]'))
    with pytest.raises(ConfigError, match="pages must be a list"):
        parsed(agent('"https://192.168.86.10/"'))
    # The deck's own names are the house's too, whatever they are.
    assert page_complaint("https://deck.example/", ("deck.example",)) is None
    assert page_complaint("https://deck.example/", ("branch.local",)) is not None
