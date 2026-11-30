"""The Deck screen, opened from the main menu of the real `App` on fakes (DK-35).

No daemon is started: the fake runner answers `python -m autobot.daemon.control`
as the daemon's control would. Nothing under `secrets/` is read: the
certificate is an empty stand-in in a temporary directory, looked for and
never opened.
"""

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    ENTER,
    ESC,
    WALL_CLOCK,
    Harness,
    Key,
    make_harness,
    open_entry,
    select_entry,
    typed,
)

from autobot.config import DeviceConfig, load_config, parse_config
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.config_edit import (
    ConfigEditError,
    apply_append,
    apply_remove,
)
from autobot.tui.runner import CommandResult, daemon_control_argv, daemon_status_argv
from autobot.tui.screens.deck import (
    NONE_SEEN,
    NOT_ASKED,
    DeckStatus,
    SeenDevice,
    age_text,
    deck_address,
    device_line,
    format_mac,
    panel_lines,
    parse_status,
    refused,
    seen_line,
)

# The main menu's ninth entry, under Service.
OPEN = open_entry("Deck")
# The Deck screen's entries, by the digit that chooses them.
START, STOP, STATUS, INSTALL, APPROVE, EDIT, REMOVE = "1", "2", "3", "4", "5", "6", "7"
CLEAR = 21  # Ctrl-U empties a prompt's field.
CONTROL = [sys.executable, "-m", "autobot.daemon.control"]
NOW = WALL_CLOCK.timestamp()

SEEN = {"mac": "deadbeef0001", "at": NOW - 180, "agent": "Chrome on Android"}
UNKNOWN = {"mac": "unknown", "at": NOW - 30, "agent": "Safari on iPhone"}
DEVICES = """
# The household's devices the deck admits.
[[devices]]
mac = "aa:bb:cc:dd:ee:ff"
# What the device is called.
label = "kitchen tablet"
person = "Charles"
"""
TABLET = DeviceConfig(mac="aa:bb:cc:dd:ee:ff", label="kitchen tablet", person="Charles")


def status(
    *seen: dict[str, Any], running: bool = True, connected: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The object `control status --json` prints."""
    return {
        "running": running,
        "address": "https://branch.local:8443",
        "certificate": False,
        "sessions": [
            {"key": "room", "label": "room", "person": "", "state": "listening"}
        ]
        if running
        else [],
        "devices": [
            {"mac": mac, "label": "", "person": "", "connected": True}
            for mac in connected
        ],
        "seen": list(seen),
    }


def daemon(
    answer: dict[str, Any], reload: CommandResult | None = None
) -> Callable[[list[str]], CommandResult | None]:
    """The fake runner's answer to the daemon's control: its status and its reload."""

    def answered(argv: list[str]) -> CommandResult | None:
        if argv[:3] != CONTROL:
            return None
        if argv[3] == "status":
            return CommandResult(0, json.dumps(answer) + "\n")
        if argv[3] == "reload":
            return reload or CommandResult(0, "the daemon reads its devices again\n")
        return None

    return answered


def deck(
    tmp_path: Path,
    keys: list[Key],
    answer: dict[str, Any],
    *,
    config_text: str = CONFIG_TEXT,
    reload: CommandResult | None = None,
    rows: int = 24,
    cols: int = 80,
) -> Harness:
    harness = make_harness(
        tmp_path, keys, rows=rows, cols=cols, config_text=config_text
    )
    harness.runner.answer = daemon(answer, reload)
    return harness


def comments(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.lstrip().startswith("#")]


def actions(harness: Harness) -> list[list[str]]:
    """What the screen ran of the daemon's control, without the interpreter."""
    assert all(call[:3] == CONTROL for call in harness.runner.calls)
    return [call[3:] for call in harness.runner.calls]


# --- the screen ---------------------------------------------------------------


def test_the_board_has_deck_first_in_the_connections_panel(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [-1, "q"])
    assert harness.run() == 0
    rows = harness.screen.frames[0].splitlines()
    title = next(number for number, row in enumerate(rows) if "5 Connections" in row)
    # The inside of the panel starts a column left of the title in its frame.
    column = rows[title].index("5 Connections") - 1
    # Under the title: the purpose line, then Deck as the first entry (CM-2).
    assert rows[title + 1][column:].startswith("Beyond this machine")
    assert rows[title + 2][column:].startswith("Deck")
    # The board alone asks the daemon nothing.
    assert harness.runner.calls == []


def test_the_hint_says_what_the_screen_is_for(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [select_entry("Deck"), -1, "q"])
    assert harness.run() == 0
    assert harness.screen.saw(
        "Run the daemon; approve and label the household's devices"
    )


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_screen_shows_the_daemon_the_address_and_the_devices(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = deck(
        tmp_path,
        [*OPEN, -1, ESC, "q"],
        status(SEEN, connected=("aabbccddeeff",)),
        config_text=CONFIG_TEXT + DEVICES,
        rows=rows,
        cols=cols,
    )
    assert harness.run() == 0
    screen = harness.screen
    for text in (
        "═ Deck ",
        "running, 1 session",
        "https://branch.local:8443",
        "secrets/deck/ca.crt (missing: run make deck-cert)",
        "1 approved, 1 seen and refused",
        "1  Start",
        "2  Stop",
        "3  Status",
        "4  Install the unit",
        "5  Approve a seen device...",
        "6  Edit a device...",
        "7  Remove a device...",
        "8  Back",
        "Approved devices (1)",
        "kitchen tablet  Charles  aa:bb:cc:dd:ee:ff  connected",
        "Seen and refused (1)",
    ):
        assert screen.saw(text), text
    if rows > MIN_HEIGHT:
        assert screen.saw("┌─ The deck's daemon ")
        assert screen.saw("de:ad:be:ef:00:01  Chrome on Android  3 min ago")
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    # Entering asks the daemon once, and writes nothing.
    assert harness.runner.calls == [daemon_status_argv()]
    assert harness.config_text() == CONFIG_TEXT + DEVICES


def test_the_certificate_is_looked_for_and_never_opened(tmp_path: Path) -> None:
    certificate = tmp_path / "secrets" / "deck" / "ca.crt"
    certificate.parent.mkdir(parents=True)
    certificate.touch()
    # Unreadable: a screen that opened it would fail.
    certificate.chmod(0)
    harness = deck(tmp_path, [*OPEN, -1, ESC, "q"], status())
    assert harness.run() == 0
    assert harness.screen.saw("secrets/deck/ca.crt (present)")
    assert not harness.screen.saw("missing: run make deck-cert")


def test_a_daemon_that_is_not_running_is_said_so(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, -1, ESC, "q"], status(running=False))
    assert harness.run() == 0
    assert harness.screen.saw("Daemon       not running")
    assert harness.screen.saw(NONE_SEEN)


def test_an_answer_that_is_no_status_is_shown_as_it_came(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [*OPEN, -1, STATUS, -1, ESC, "q"])
    refusal = "the daemon runs on the NUC only; this host is testbox"
    harness.runner.result = CommandResult(1, refusal + "\n")
    assert harness.run() == 0
    assert harness.screen.saw(f"Daemon       {refusal}")
    assert harness.screen.saw(f"Status failed: {refusal}")
    assert harness.screen.saw(NOT_ASKED)


def test_the_screen_says_so_when_the_daemon_is_not_built(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [*OPEN, -1, START, -1, STATUS, -1, ESC, "q"], available=False
    )
    assert harness.run() == 0
    assert harness.runner.calls == []
    assert harness.screen.saw(
        "The daemon is not built yet (autobot.daemon.control is missing)."
    )


# --- running the daemon -------------------------------------------------------


def test_start_runs_the_daemons_control_up(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, START, -1, ESC, "q"], status())
    harness.runner.result = CommandResult(
        0, "autobot daemon ready at https://branch.local:8443\n"
    )
    assert harness.run() == 0
    assert [
        sys.executable,
        "-m",
        "autobot.daemon.control",
        "up",
    ] in harness.runner.calls
    assert harness.runner.calls[1] == daemon_control_argv("up")
    # The daemon is asked where it stands on entry and after the action.
    assert actions(harness) == [["status", "--json"], ["up"], ["status", "--json"]]
    assert harness.screen.saw(
        "Start: autobot daemon ready at https://branch.local:8443"
    )


def test_stop_install_and_status_run_their_actions(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, STOP, INSTALL, STATUS, -1, ESC, "q"], status())
    assert harness.run() == 0
    ran = [action for action in actions(harness) if action != ["status", "--json"]]
    assert ran == [["down"], ["install"]]
    assert actions(harness)[-1] == ["status", "--json"]
    assert harness.screen.saw("Status: running, 1 session")


def test_a_failing_action_is_shown(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, START, -1, ESC, "q"], status(running=False))
    harness.runner.result = CommandResult(
        1, "the daemon runs on the NUC only; this host is testbox\n"
    )
    assert harness.run() == 0
    assert harness.screen.saw(
        "Start failed: the daemon runs on the NUC only; this host is testbox"
    )


# --- the device list ----------------------------------------------------------


def test_approve_writes_the_device_with_its_label_and_person(tmp_path: Path) -> None:
    keys: list[Key] = [
        *OPEN,
        APPROVE,
        ENTER,  # the one seen device
        *typed("kitchen  tablet"),
        ENTER,
        *typed("Charles"),
        ENTER,
        -1,
        ESC,
        "q",
    ]
    harness = deck(tmp_path, keys, status(SEEN))
    assert harness.run() == 0
    text = harness.config_text()
    assert text.startswith(CONFIG_TEXT)
    assert text[len(CONFIG_TEXT) :] == (
        "\n[[devices]]\n"
        'mac = "de:ad:be:ef:00:01"\n'
        'label = "kitchen tablet"\n'
        'person = "Charles"\n'
    )
    # The comments of the file are kept, and it is still a configuration.
    assert "# autobot configuration: the comments here must survive every write." in (
        text.splitlines()
    )
    assert comments(text) == comments(CONFIG_TEXT)
    device = DeviceConfig(
        mac="de:ad:be:ef:00:01", label="kitchen tablet", person="Charles"
    )
    assert load_config(harness.config_file).devices == (device,)
    assert parse_config(tomllib.loads(text)).device("DE-AD-BE-EF-00-01") == device
    # The daemon is told to read the list again, after the write.
    assert actions(harness) == [["status", "--json"], ["reload"]]
    screen = harness.screen
    assert screen.saw("═ Approve de:ad:be:ef:00:01 ")
    assert screen.saw(
        "Approved kitchen tablet (de:ad:be:ef:00:01); the daemon has read"
    )
    # Approved, it is listed and no longer waits to be decided on.
    assert screen.saw("kitchen tablet  Charles  de:ad:be:ef:00:01")
    assert screen.saw("1 approved, 0 seen and refused")


def test_a_person_left_empty_is_the_owner(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, APPROVE, ENTER, *typed("phone"), ENTER, ENTER, -1, ESC]
    harness = deck(tmp_path, [*keys, "q"], status(SEEN))
    assert harness.run() == 0
    assert load_config(harness.config_file).devices == (
        DeviceConfig(mac="de:ad:be:ef:00:01", label="phone", person=""),
    )
    assert harness.screen.saw("phone  (the owner)  de:ad:be:ef:00:01")


def test_a_label_is_asked_for_and_a_cancelled_approval_writes_nothing(
    tmp_path: Path,
) -> None:
    keys: list[Key] = [
        *OPEN,
        APPROVE,
        ENTER,
        ENTER,  # an empty label is refused in the field
        -1,
        *typed("phone"),
        ENTER,
        ESC,  # cancelled at the person
        -1,
        ESC,
        "q",
    ]
    harness = deck(tmp_path, keys, status(SEEN))
    assert harness.run() == 0
    assert harness.screen.saw("type what the device is called")
    assert harness.config_text() == CONFIG_TEXT
    assert actions(harness) == [["status", "--json"]]


def test_a_device_seen_as_unknown_is_not_offered_for_approval(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, APPROVE, -1, ESC, "q"], status(UNKNOWN))
    assert harness.run() == 0
    screen = harness.screen
    # It is shown, so the owner knows a device was refused.
    assert screen.saw("unknown (no MAC: not on this network)  Safari on iPhone")
    assert screen.saw("No seen device to approve")
    assert not screen.saw("═ Approve a seen device ")
    assert harness.config_text() == CONFIG_TEXT
    assert actions(harness) == [["status", "--json"]]


def test_among_seen_devices_only_those_with_a_mac_are_offered(tmp_path: Path) -> None:
    # The unknown one is the newest, so it is the first the daemon lists.
    keys: list[Key] = [*OPEN, APPROVE, ENTER, *typed("phone"), ENTER, ENTER, -1, ESC]
    harness = deck(tmp_path, [*keys, "q"], status(UNKNOWN, SEEN))
    assert harness.run() == 0
    assert [device.mac for device in load_config(harness.config_file).devices] == [
        "de:ad:be:ef:00:01"
    ]


def test_a_reload_with_no_daemon_running_is_not_trouble(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, APPROVE, ENTER, *typed("phone"), ENTER, ENTER, -1, ESC]
    harness = deck(
        tmp_path,
        [*keys, "q"],
        # A daemon that stopped still lists what it saw, in this test.
        status(SEEN, running=False),
        reload=CommandResult(1, "the daemon is not running\n"),
    )
    assert harness.run() == 0
    assert actions(harness)[-1] == ["reload"]
    screen = harness.screen
    assert screen.saw(
        "Approved phone (de:ad:be:ef:00:01); the daemon reads it when it starts"
    )
    assert not screen.saw("failed")
    assert screen.saw("Daemon       not running")
    assert len(load_config(harness.config_file).devices) == 1


def test_a_running_daemon_that_does_not_reload_is_said(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, APPROVE, ENTER, *typed("phone"), ENTER, ENTER, -1, ESC]
    harness = deck(
        tmp_path,
        [*keys, "q"],
        status(SEEN),
        reload=CommandResult(1, "cannot signal the daemon\n"),
    )
    assert harness.run() == 0
    assert harness.screen.saw(
        "Approved phone (de:ad:be:ef:00:01); reload failed: cannot signal the daemon"
    )
    # The write stands: the config file is the store.
    assert len(load_config(harness.config_file).devices) == 1


def test_edit_changes_a_devices_label_and_person(tmp_path: Path) -> None:
    keys: list[Key] = [
        *OPEN,
        EDIT,
        ENTER,  # the one approved device
        CLEAR,
        *typed("hall tablet"),
        ENTER,
        CLEAR,
        *typed("Dana"),
        ENTER,
        -1,
        ESC,
        "q",
    ]
    harness = deck(tmp_path, keys, status(), config_text=CONFIG_TEXT + DEVICES)
    assert harness.run() == 0
    text = harness.config_text()
    assert text == (CONFIG_TEXT + DEVICES).replace(
        '"kitchen tablet"', '"hall tablet"'
    ).replace('"Charles"', '"Dana"')
    assert comments(text) == comments(CONFIG_TEXT + DEVICES)
    assert load_config(harness.config_file).devices == (
        DeviceConfig(mac="aa:bb:cc:dd:ee:ff", label="hall tablet", person="Dana"),
    )
    assert actions(harness) == [["status", "--json"], ["reload"]]
    assert harness.screen.saw("═ Edit aa:bb:cc:dd:ee:ff ")
    assert harness.screen.saw("Saved hall tablet (aa:bb:cc:dd:ee:ff)")


def test_an_edit_that_changes_nothing_writes_nothing(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, EDIT, ENTER, ENTER, ENTER, -1, ESC, "q"]
    harness = deck(tmp_path, keys, status(), config_text=CONFIG_TEXT + DEVICES)
    assert harness.run() == 0
    assert harness.config_text() == CONFIG_TEXT + DEVICES
    assert actions(harness) == [["status", "--json"]]
    assert harness.screen.saw("Nothing changed")


def test_remove_drops_the_device_after_asking(tmp_path: Path) -> None:
    keys: list[Key] = [
        *OPEN,
        REMOVE,
        ENTER,
        "n",  # asked first: no keeps it
        REMOVE,
        ENTER,
        "y",
        -1,
        ESC,
        "q",
    ]
    harness = deck(tmp_path, keys, status(), config_text=CONFIG_TEXT + DEVICES)
    assert harness.run() == 0
    text = harness.config_text()
    assert "[[devices]]" not in text
    assert "aa:bb:cc:dd:ee:ff" not in text
    # The comment above the entry is the file's, and stays.
    assert "# The household's devices the deck admits." in text.splitlines()
    assert comments(text)[: len(comments(CONFIG_TEXT))] == comments(CONFIG_TEXT)
    assert load_config(harness.config_file).devices == ()
    assert actions(harness) == [["status", "--json"], ["reload"]]
    screen = harness.screen
    assert screen.saw("Remove kitchen tablet (aa:bb:cc:dd:ee:ff)?")
    assert screen.saw("Removed kitchen tablet (aa:bb:cc:dd:ee:ff)")
    assert screen.saw("(no device is approved)")


def test_an_approved_device_can_be_removed_again(tmp_path: Path) -> None:
    keys: list[Key] = [
        *OPEN,
        APPROVE,
        ENTER,
        *typed("phone"),
        ENTER,
        ENTER,
        REMOVE,
        ENTER,
        "y",
        -1,
        ESC,
        "q",
    ]
    harness = deck(tmp_path, keys, status(SEEN))
    assert harness.run() == 0
    # The file is as it was before the approval, to the byte.
    assert harness.config_text() == CONFIG_TEXT
    assert actions(harness) == [["status", "--json"], ["reload"], ["reload"]]


def test_edit_and_remove_say_so_when_no_device_is_approved(tmp_path: Path) -> None:
    harness = deck(tmp_path, [*OPEN, EDIT, -1, REMOVE, -1, ESC, "q"], status())
    assert harness.run() == 0
    assert harness.screen.saw("No device is approved yet")
    assert harness.config_text() == CONFIG_TEXT


def test_the_device_list_is_written_while_the_daemon_is_not_built(
    tmp_path: Path,
) -> None:
    keys: list[Key] = [*OPEN, REMOVE, ENTER, "y", -1, ESC, "q"]
    harness = make_harness(
        tmp_path, keys, config_text=CONFIG_TEXT + DEVICES, available=False
    )
    assert harness.run() == 0
    assert load_config(harness.config_file).devices == ()
    assert harness.runner.calls == []
    assert harness.screen.saw("the daemon reads it when it starts")


# --- the logic, which draws nothing -------------------------------------------


def test_the_status_is_read_from_the_one_object_the_command_prints() -> None:
    answer = status(UNKNOWN, SEEN, connected=("aabbccddeeff",))
    read = parse_status("a warning line\n" + json.dumps(answer) + "\n")
    assert read == DeckStatus(
        running=True,
        address="https://branch.local:8443",
        sessions=1,
        connected=frozenset({"aabbccddeeff"}),
        seen=(
            SeenDevice("unknown", NOW - 30, "Safari on iPhone"),
            SeenDevice("deadbeef0001", NOW - 180, "Chrome on Android"),
        ),
    )


@pytest.mark.parametrize(
    "output", ["", "ok\n", "[1, 2]\n", '{"sessions": []}\n', "{not json}\n"]
)
def test_what_is_not_a_status_is_none(output: str) -> None:
    assert parse_status(output) is None


def test_a_status_with_odd_fields_is_read_without_them() -> None:
    read = parse_status(
        '{"running": "yes", "sessions": 3, "devices": [7], '
        '"seen": [{"mac": "DE:AD:BE:EF:00:01", "at": "noon"}, "x"]}'
    )
    assert read == DeckStatus(running=False, seen=(SeenDevice("deadbeef0001"),))


def test_only_a_mac_can_be_approved() -> None:
    assert SeenDevice("deadbeef0001").approvable
    assert not SeenDevice("unknown").approvable
    assert not SeenDevice("deadbeef00").approvable
    assert not SeenDevice("").approvable


def test_a_seen_device_the_file_lists_is_no_longer_waiting() -> None:
    config = parse_config(tomllib.loads(CONFIG_TEXT + DEVICES))
    answer = DeckStatus(
        running=True,
        seen=(SeenDevice("aabbccddeeff"), SeenDevice("deadbeef0001")),
    )
    assert refused(answer, config) == [SeenDevice("deadbeef0001")]
    assert refused(None, config) == []


def test_a_mac_is_written_with_colons() -> None:
    assert format_mac("deadbeef0001") == "de:ad:be:ef:00:01"
    assert format_mac("DE-AD-BE-EF-00-01") == "de:ad:be:ef:00:01"


def test_the_address_is_the_first_host_name_and_the_port() -> None:
    config = parse_config(tomllib.loads(CONFIG_TEXT))
    assert deck_address(config) == "https://branch.local:8443"
    other = (
        CONFIG_TEXT + '\n[deck]\nport = 9443\nhostnames = ["nuc.lan", "nuc.local"]\n'
    )
    assert deck_address(parse_config(tomllib.loads(other))) == "https://nuc.lan:9443"


def test_the_lines_of_a_device() -> None:
    assert device_line(TABLET) == "kitchen tablet  Charles  aa:bb:cc:dd:ee:ff"
    assert device_line(DeviceConfig(mac="AABBCCDDEEFF"), True) == (
        "(no label)  (the owner)  aa:bb:cc:dd:ee:ff  connected"
    )
    assert seen_line(SeenDevice("deadbeef0001", 100.0, "Chrome"), 160.0) == (
        "de:ad:be:ef:00:01  Chrome  1 min ago"
    )
    assert seen_line(SeenDevice("deadbeef0001"), 160.0) == "de:ad:be:ef:00:01"


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0, "just now"),
        (59, "just now"),
        (60, "1 min ago"),
        (3599, "59 min ago"),
        (7200, "2 h ago"),
        (3 * 86400, "3 d ago"),
    ],
)
def test_an_age_is_one_short_phrase(seconds: float, text: str) -> None:
    assert age_text(seconds) == text


def test_the_panel_fits_its_rows_and_counts_what_it_leaves_out() -> None:
    text = CONFIG_TEXT + "".join(
        f'\n[[devices]]\nmac = "aa:bb:cc:dd:ee:0{number}"\nlabel = "d{number}"\n'
        for number in range(4)
    )
    config = parse_config(tomllib.loads(text))
    answer = DeckStatus(
        running=True,
        seen=tuple(SeenDevice(f"deadbeef000{number}") for number in range(3)),
    )
    whole = [line for line, _ in panel_lines(config, answer, 0.0, 20)]
    assert whole == [
        "Approved devices (4)",
        *(f"d{number}  (the owner)  aa:bb:cc:dd:ee:0{number}" for number in range(4)),
        "Seen and refused (3)",
        *(f"de:ad:be:ef:00:0{number}" for number in range(3)),
    ]
    assert [line for line, _ in panel_lines(config, answer, 0.0, 6)] == [
        "Approved devices (4)",
        "d0  (the owner)  aa:bb:cc:dd:ee:00",
        "... and 3 more",
        "Seen and refused (3)",
        "de:ad:be:ef:00:00",
        "... and 2 more",
    ]
    for rows in range(8):
        assert len(panel_lines(config, answer, 0.0, rows)) <= rows
    assert panel_lines(config, None, 0.0, 20)[-1] == (NOT_ASKED, "dim")


# --- one entry of an array of tables, added and removed ------------------------

EXAMPLE = """\
[deck]
port = 8443

# The household's devices the deck admits, by MAC address.
#   [[devices]]
#   mac = "aa:bb:cc:dd:ee:ff"

# Google Cloud.
[gcp]
project = "autobot-test"
"""
PHONE = {"mac": "de:ad:be:ef:00:01", "label": "phone", "person": ""}
TABLET_VALUES = {"mac": "aa:bb:cc:dd:ee:ff", "label": "tablet", "person": "Dana"}


def test_a_first_entry_goes_under_the_comment_that_shows_one() -> None:
    text = apply_append(CONFIG_TEXT + EXAMPLE, "devices", PHONE)
    assert text == CONFIG_TEXT + EXAMPLE.replace(
        '#   mac = "aa:bb:cc:dd:ee:ff"\n',
        '#   mac = "aa:bb:cc:dd:ee:ff"\n'
        "\n[[devices]]\n"
        'mac = "de:ad:be:ef:00:01"\n'
        'label = "phone"\n'
        'person = ""\n',
    )
    assert apply_remove(text, "devices", 0) == CONFIG_TEXT + EXAMPLE


def test_a_later_entry_follows_the_last_and_each_is_removed_alone() -> None:
    one = apply_append(CONFIG_TEXT + EXAMPLE, "devices", PHONE)
    two = apply_append(one, "devices", TABLET_VALUES)
    assert tomllib.loads(two)["devices"] == [PHONE, TABLET_VALUES]
    # The second stands after the first, before the next table's comment.
    assert two.index('label = "phone"') < two.index('label = "tablet"')
    assert two.index('label = "tablet"') < two.index("# Google Cloud.")
    assert comments(two) == comments(CONFIG_TEXT + EXAMPLE)
    assert apply_remove(two, "devices", 1) == one
    assert tomllib.loads(apply_remove(two, "devices", 0))["devices"] == [TABLET_VALUES]


def test_an_entry_that_is_not_there_is_not_removed() -> None:
    with pytest.raises(ConfigEditError, match=r"no \[\[devices\]\] entry #1"):
        apply_remove(CONFIG_TEXT, "devices", 0)
    with pytest.raises(ConfigEditError, match=r"no \[\[devices\]\] entry #2"):
        apply_remove(CONFIG_TEXT + DEVICES, "devices", 1)


def test_an_entry_the_configuration_refuses_is_not_written() -> None:
    with pytest.raises(Exception, match="listed more than once"):
        apply_append(CONFIG_TEXT + DEVICES, "devices", TABLET_VALUES)


def test_the_real_config_file_takes_a_device_and_gives_it_back() -> None:
    path = Path(__file__).resolve().parents[2] / "config" / "autobot.toml"
    text = path.read_text(encoding="utf-8")
    added = apply_append(text, "devices", PHONE)
    assert comments(added) == comments(text)
    assert parse_config(tomllib.loads(added)).devices[-1] == DeviceConfig(
        mac="de:ad:be:ef:00:01", label="phone", person=""
    )
    count = len(tomllib.loads(added)["devices"])
    assert apply_remove(added, "devices", count - 1) == text
