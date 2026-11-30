"""The Word lists screen, opened from the main menu of the real `App` on fakes."""

from pathlib import Path

import pytest
from tui_fakes import CONFIG_TEXT, ENTER, ESC, Key, make_harness, open_entry, typed

from autobot.config import WordsConfig
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.screens.agent_words import (
    EMPTY,
    NO_MATCH,
    complaint,
    describe,
    split_words,
)

# Up from the first entry wraps to Quit; then Google Cloud, then Word lists.
OPEN = open_entry("Word lists")
CLEAR = 21  # Ctrl-U empties a prompt's field.
WORDS = """
[words]
# The words that leave what runs.
actions = ["cancel", "stop"]
home = ["go back"]  # the words that go home
"""
DEFAULTS = WordsConfig()


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_screen_shows_the_two_lists_with_their_defaults(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [*OPEN, -1, ESC, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    screen = harness.screen
    for text in (
        "═ Word lists ",
        "┌─ What each list is for ",
        "act at every level, tried before the rules",
        "said alone, end the session and go home",
        "stands in one list only",
        "1  Global action keywords: cancel",
        "2  Home words: go back, go home",
        "3  Try a word...",
        "4  Back",
        "Home words alone first, then the action keywords.",
        "(type a sentence to see which list it hits)",
    ):
        assert screen.saw(text), text
    # There are no yes or no words: autobot never asks for a confirmation.
    assert not screen.saw("Yes words") and not screen.saw("No words")
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    # Nothing was changed, so nothing was written.
    assert harness.config_text() == CONFIG_TEXT


def test_a_typed_list_is_written_to_the_config_file(tmp_path: Path) -> None:
    keys = [*OPEN, "2", CLEAR, *typed("go back, go home, home"), ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys, config_text=CONFIG_TEXT + WORDS)
    assert harness.run() == 0
    text = harness.config_text()
    assert 'home = ["go back", "go home", "home"]  # the words that go home' in text
    # The comments and the other list survive the write.
    assert "# The words that leave what runs." in text
    assert 'actions = ["cancel", "stop"]' in text
    assert text.startswith(CONFIG_TEXT)
    assert harness.app.config.words.home == ("go back", "go home", "home")
    assert harness.screen.saw("2  Home words: go back, go home, home")


def test_a_file_without_the_table_gets_one(tmp_path: Path) -> None:
    keys = [*OPEN, "2", CLEAR, *typed("go back, home"), ENTER, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    text = harness.config_text()
    assert "[words]" in text
    assert 'home = ["go back", "home"]' in text
    assert text.startswith(CONFIG_TEXT)
    words = harness.app.config.words
    assert words.home == ("go back", "home")
    # The list the file does not give keeps its default.
    assert words.actions == DEFAULTS.actions


def test_a_typed_list_is_trimmed_lower_cased_and_freed_of_duplicates(
    tmp_path: Path,
) -> None:
    keys = [
        *OPEN,
        "1",
        CLEAR,
        *typed(" Cancel ,  Stop  It, cancel,, "),
        ENTER,
        -1,
        ESC,
        "q",
    ]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert 'actions = ["cancel", "stop it"]' in harness.config_text()
    assert harness.screen.saw("1  Global action keywords: cancel, stop it")


def test_a_word_of_another_list_is_refused_in_one_line(tmp_path: Path) -> None:
    keys: list[Key] = [
        *OPEN,
        "2",
        CLEAR,
        *typed("go back, cancel"),
        ENTER,
        -1,
        ESC,
        -1,
        ESC,
        "q",
    ]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw('"cancel" is already a global action keyword')
    assert harness.config_text() == CONFIG_TEXT
    assert harness.app.config.words == DEFAULTS


def test_an_empty_list_is_refused(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN, "2", CLEAR, *typed(" , "), ENTER, -1, ESC, -1, ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw(EMPTY)
    assert harness.config_text() == CONFIG_TEXT


def test_a_sentence_is_tried_against_the_lists(tmp_path: Path) -> None:
    keys: list[Key] = [*OPEN]
    for sentence in ("please cancel", "Go back.", "yes"):
        keys += ["3", CLEAR, *typed(sentence), ENTER, -1]
    keys += [ESC, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    screen = harness.screen
    for sentence, result in (
        ("please cancel", 'global action keyword "cancel": leaves what runs'),
        ("Go back.", 'home word "go back": ends the session and goes home'),
        ("yes", NO_MATCH),
    ):
        assert screen.saw(f'Tried: "{sentence}"'), sentence
        assert screen.saw(result), result
    assert harness.config_text() == CONFIG_TEXT


def test_back_returns_to_the_main_menu(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [*OPEN, -1, "4", -1, "q"])
    assert harness.run() == 0
    assert "Word lists: " not in harness.screen.frames[-1]
    assert "What each list is for" not in harness.screen.frames[-1]


# --- the functions that do no drawing -------------------------------------------


def test_split_words_trims_lowers_and_drops_duplicates() -> None:
    assert split_words("go back, home, quit") == ["go back", "home", "quit"]
    assert split_words("  Go   Home ,HOME,home,, quit ") == [
        "go home",
        "home",
        "quit",
    ]
    assert split_words(" , ") == []


def test_complaint_names_the_list_that_already_has_the_word() -> None:
    assert complaint("home", "go back, home", DEFAULTS) is None
    assert complaint("home", "", DEFAULTS) == EMPTY
    assert (
        complaint("home", "home, Cancel", DEFAULTS)
        == '"cancel" is already a global action keyword'
    )
    assert complaint("actions", "cancel, go home", DEFAULTS) == (
        '"go home" is already a home word'
    )
    # A word of the list being edited is no clash with itself.
    assert complaint("actions", "cancel, stop", DEFAULTS) is None
    for line in (complaint("home", "cancel", DEFAULTS), EMPTY):
        assert line is not None and "\n" not in line


def test_describe_says_which_list_a_sentence_hits() -> None:
    assert describe("please cancel that", DEFAULTS).startswith(
        'global action keyword "cancel"'
    )
    # A yes or a no is in no list: nothing is ever confirmed.
    assert describe("yes", DEFAULTS) == NO_MATCH
    assert describe("nah", DEFAULTS) == NO_MATCH
    assert describe("cancellation", DEFAULTS) == NO_MATCH
    # A home word counts said alone, and not inside a sentence.
    assert describe("Go home!", DEFAULTS).startswith('home word "go home"')
    assert describe("go back to the weather", DEFAULTS) == NO_MATCH
