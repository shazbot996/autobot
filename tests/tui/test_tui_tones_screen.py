"""The Tones screen, opened from the board of the real `App` on fakes."""

import sys
from pathlib import Path

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    DOWN,
    ENTER,
    ESC,
    Key,
    make_harness,
    open_entry,
    typed,
)

from autobot.config import TONES_MUST_DIFFER, TonesConfig
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.screens.tones import (
    open_tone,
    parse_mother_volume,
    parse_volume,
    same_complaint,
    tone_line,
)

OPEN = open_entry("Tones")
CLEAR = 21  # Ctrl-U empties a prompt's field.


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_screen_shows_the_sound_the_notes_and_each_verb(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [*OPEN, -1, ESC, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    screen = harness.screen
    for text in (
        "═ Tones ",
        "1  Sound: blip",
        "2  Note A: E5",
        "3  Note B: A5",
        "4  Volume: 0.3",
        "5  Play open (A B)",
        "6  Play close (B A)",
        "7  Play heard (A)",
        "the wake: a session opens",
        "a session ends",
        "open: E5 A5 on blip",
        "close: A5 E5 on blip",
        "heard: E5 on blip",
    ):
        assert screen.saw(text), text
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    assert harness.config_text() == CONFIG_TEXT


def test_a_sound_picked_is_written_and_keeps_the_notes(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, "1", -1, DOWN, ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("Chirp: a sine that flicks up into the note")
    assert harness.config_text() == CONFIG_TEXT.replace(
        'sound = "blip"', 'sound = "chirp"'
    )
    assert harness.app.config.tones == TonesConfig(sound="chirp")
    assert harness.screen.saw("open: E5 A5 on chirp")


def test_a_note_picked_is_written_as_the_pair(tmp_path: Path) -> None:
    # Note B is A5 of the list; one down is A#5.
    keys: list[Key] = [*OPEN, "3", -1, DOWN, ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert 'notes = ["E5", "A#5"]' in harness.config_text()
    assert harness.app.config.tones.notes == ("E5", "A#5")
    assert harness.screen.saw("close: A#5 E5 on blip")


def test_the_volume_is_typed_and_bounded(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, "4", CLEAR, *typed("2"), ENTER, -1]
    keys += [CLEAR, *typed("0.5"), ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("the volume is above 0 and at most 1")
    assert "volume = 0.5" in harness.config_text()
    assert harness.app.config.tones.volume == 0.5


@pytest.mark.parametrize(
    ("key", "verb", "line"),
    [
        ("5", "open", "Played open: E5 A5 on blip."),
        ("6", "close", "Played close: A5 E5 on blip."),
        ("7", "heard", "Played heard: E5 on blip."),
    ],
)
def test_each_verb_is_played_by_the_listeners_command(
    tmp_path: Path, key: str, verb: str, line: str
) -> None:
    harness = make_harness(tmp_path, [*OPEN, key, -1, ESC, "q"])
    assert harness.run() == 0
    assert harness.runner.calls == [
        [sys.executable, "-m", "autobot.listener.ack", verb]
    ]
    assert harness.screen.saw(line)


def test_the_lines_and_the_volume_do_no_drawing() -> None:
    tones = TonesConfig("chirp", ("C5", "G5"))
    assert tone_line(tones, "open") == "open: C5 G5 on chirp"
    assert tone_line(tones, "heard") == "heard: C5 on chirp"
    assert open_tone(tones) == "the open tone, C5 G5 on chirp"
    assert parse_volume(" 0.25 ") == 0.25
    for bad in ("loud", "0", "1.5"):
        with pytest.raises(ValueError):
            parse_volume(bad)


# --- Mother's family (TT-13 to TT-17) -------------------------------------------------

MOTHER = [*OPEN, "8", -1]
# Mother's family one note away from autobot's, in the same sound.
NEARLY_THE_SAME = """
[tones.mother]
sound = "blip"
notes = ["E5", "A#5"]
"""


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_two_families_stand_side_by_side(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [*MOTHER, ESC, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    screen = harness.screen
    for text in (
        "autobot (editing)",
        "8  Mother's tones...",
        # Her column, while autobot's family is the one edited.
        "caught: C4 on sine",
        "taken: C4 G4 on sine",
        "waiting: G4 on sine",
        "fallback: G4 C4 C4 on sine",
        # Her own menu, after the switch.
        "Mother (editing)",
        "1  Sound: sine",
        "2  Note A: C4",
        "3  Note B: G4",
        "4  Volume: 0.3",
        "5  Play caught (A)",
        "6  Play taken (A B)",
        "7  Play waiting (B)",
        "8  Play fallback (B A A)",
        "9  autobot's tones...",
        "0  Back",
    ):
        assert screen.saw(text), text
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    assert harness.config_text() == CONFIG_TEXT


def test_mothers_note_is_written_to_her_own_table(tmp_path: Path) -> None:
    # Note B is G4 of the list; one down is G#4.
    keys: list[Key] = [*MOTHER, "3", -1, DOWN, ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    text = harness.config_text()
    assert "[tones.mother]" in text and 'notes = ["C4", "G#4"]' in text
    assert harness.app.config.tones.mother.notes == ("C4", "G#4")
    # autobot's family is as it was.
    assert harness.app.config.tones.notes == ("E5", "A5")
    assert harness.screen.saw("taken: C4 G#4 on sine")


def test_mothers_volume_may_be_zero_and_autobots_may_not(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, "4", CLEAR, *typed("0"), ENTER, -1, ESC, -1]
    keys += ["8", -1, "4", CLEAR, *typed("0"), ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("the volume is above 0 and at most 1")
    assert harness.app.config.tones.volume == 0.3
    assert harness.app.config.tones.mother.volume == 0.0
    assert "[tones.mother]" in harness.config_text()
    # Off is said beside her name.
    assert harness.screen.saw("Mother (editing), off")
    assert parse_mother_volume("0") == 0.0 and parse_mother_volume(" 1 ") == 1.0
    with pytest.raises(ValueError, match="from 0 to 1"):
        parse_mother_volume("1.5")


def test_a_change_that_makes_the_families_the_same_is_refused(tmp_path: Path) -> None:
    # autobot's Note B one down is A#5: the same sound and notes as hers.
    keys: list[Key] = [*OPEN, "3", -1, DOWN, ENTER, -1, ESC, -1, ESC, "q"]
    text = CONFIG_TEXT + NEARLY_THE_SAME
    harness = make_harness(tmp_path, keys, config_text=text)
    assert harness.run() == 0
    assert harness.screen.saw(TONES_MUST_DIFFER)
    assert harness.config_text() == text
    assert same_complaint("blip", ["E5", "A5"], TonesConfig()) == TONES_MUST_DIFFER
    assert same_complaint("sine", ["E5", "A5"], TonesConfig()) is None


@pytest.mark.parametrize(
    ("key", "verb", "line"),
    [
        ("5", "caught", "Played caught: C4 on sine."),
        ("6", "taken", "Played taken: C4 G4 on sine."),
        ("7", "waiting", "Played waiting: G4 on sine."),
        ("8", "fallback", "Played fallback: G4 C4 C4 on sine."),
    ],
)
def test_each_of_her_verbs_is_played_by_the_listeners_command(
    tmp_path: Path, key: str, verb: str, line: str
) -> None:
    harness = make_harness(tmp_path, [*MOTHER, key, -1, ESC, "q"])
    assert harness.run() == 0
    assert harness.runner.calls == [
        [sys.executable, "-m", "autobot.listener.ack", verb]
    ]
    assert harness.screen.saw(line)
