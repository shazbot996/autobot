"""The Reflexes and timing screen, pushed onto the real `App` on fakes."""

from collections.abc import Sequence
from pathlib import Path

import pytest
from tui_fakes import CONFIG_TEXT, ENTER, ESC, Harness, Key, make_harness, typed

from autobot.config import DEFAULT_REFLEXES, TimingConfig
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.screens.reflexes import (
    ReflexesScreen,
    label_for,
    mode_lines,
    parse_prompts,
    parse_seconds,
    reflex_line,
    switch_word,
)

CLEAR = 21  # Ctrl-U empties a prompt's field.
SESSION = """
[session]
# How long the session listens for a command.
idle_seconds = 5.0  # the command wait
"""


def harness_on_screen(
    tmp_path: Path,
    keys: Sequence[Key],
    *,
    rows: int = 24,
    cols: int = 80,
    config_text: str = CONFIG_TEXT,
) -> Harness:
    """A harness whose first key pushes the screen, then presses `keys`."""
    harness = make_harness(tmp_path, [], rows=rows, cols=cols, config_text=config_text)

    def open_screen() -> None:
        harness.app.push(ReflexesScreen(harness.app))

    harness.screen.keys = [open_screen, -1, *keys]
    return harness


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_screen_shows_the_timings_and_lists_the_reflexes(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = harness_on_screen(tmp_path, [ESC, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    screen = harness.screen
    for text in ("═ Reflexes and timing ", "1  Command wait: 5 s"):
        assert screen.saw(text), text
    heading = 'Say "autobot", then one of these, with nothing else:'
    # At the minimum size the eleven reflexes take the heading's row.
    assert screen.saw(heading) == (rows > MIN_HEIGHT)
    for reflex in DEFAULT_REFLEXES:
        assert screen.saw(f'"{reflex.phrase}" -> {reflex.action}'), reflex.phrase
    # There is no confirmation window: a reflex acts at once.
    assert not screen.saw("Confirmation window")
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    # Nothing was changed, so nothing was written.
    assert harness.config_text() == CONFIG_TEXT


def test_the_command_wait_is_written_keeping_the_comments(tmp_path: Path) -> None:
    keys = ["1", CLEAR, *typed("3"), ENTER, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys, config_text=CONFIG_TEXT + SESSION)
    assert harness.run() == 0
    text = harness.config_text()
    assert "idle_seconds = 3.0  # the command wait\n" in text
    assert "# How long the session listens for a command." in text
    assert harness.app.config.session.idle_seconds == 3.0
    assert harness.screen.saw("Command wait: 3 s")


def test_a_file_without_a_session_table_gains_one(tmp_path: Path) -> None:
    keys = ["1", CLEAR, *typed("8.5"), ENTER, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys)
    assert harness.run() == 0
    assert harness.config_text().endswith("[session]\nidle_seconds = 8.5\n")
    assert harness.app.config.session.idle_seconds == 8.5


def test_a_timing_out_of_range_is_refused(tmp_path: Path) -> None:
    keys: list[Key] = ["1", CLEAR, *typed("61"), ENTER, -1, ESC, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("the seconds must be above 0 and at most 60")
    assert harness.config_text() == CONFIG_TEXT


def test_typed_seconds_are_read_or_refused_in_one_line() -> None:
    assert parse_seconds(" 3 ") == 3.0
    assert parse_seconds("0.25") == 0.25
    for bad, reason in (
        ("soon", "type a number of seconds"),
        ("0", "above 0"),
        ("-1", "above 0"),
        ("60.5", "at most 60"),
    ):
        with pytest.raises(ValueError, match=reason):
            parse_seconds(bad)


def test_a_reflex_line_is_its_phrase_and_its_action() -> None:
    assert reflex_line(DEFAULT_REFLEXES[0]) == '"cancel" -> cancel'


# --- Mother's timing (TT-3, TT-4, TT-7, TT-18) ----------------------------------------


def test_mothers_timing_stands_under_the_command_wait(tmp_path: Path) -> None:
    harness = harness_on_screen(tmp_path, [ESC, "q"])
    assert harness.run() == 0
    for text in (
        "2  Listening mode: quick",
        "3  Quick pause: 0.9 s",
        "4  Caught tone in quick mode: on",
        "5  Semantic check: off",
        "6  Semantic check wait: 0.25 s",
        "7  Composing prompt after: 8 s",
        "8  Composing prompts: 3",
        "9  First word budget: 2 s",
        "0  Back",
    ):
        assert harness.screen.saw(text), text


def test_each_entry_names_its_mode_and_its_default(tmp_path: Path) -> None:
    # The hints say which mode a timing belongs to and what it ships as; the
    # panel sums each mode up when the terminal is tall enough.
    harness = harness_on_screen(tmp_path, [ESC, "q"], rows=40, cols=120)
    assert harness.run() == 0
    screen = harness.screen
    items = ReflexesScreen(harness.app).items()
    hints = {item.label.split(":")[0]: item.hint for item in items}
    assert hints["Quick pause"].startswith("Quick mode: ")
    assert hints["Quick pause"].endswith("default 0.9 s")
    assert hints["Composing prompts"].startswith("Composing mode: ")
    assert hints["Composing prompts"].endswith("default 3")
    assert hints["First word budget"].startswith("Both modes: ")
    assert "long question" in hints["Listening mode"]
    for text in (
        "Standing mode: quick. Both: first word budget 2 s.",
        "Quick: pause 0.9 s, caught tone on, semantic check off.",
        'Composing: "More?" after 8 s, 3 times, then she waits.',
    ):
        assert screen.saw(text), text
    assert mode_lines(TimingConfig(endpoint_check=True))[1].endswith(
        "semantic check on, 0.25 s wait."
    )
    assert label_for(
        TimingConfig(turn_quiet_seconds=1.2), "turn_quiet_seconds", "Quick pause"
    ) == ("Quick pause: 1.2 s (default 0.9 s)")


def test_the_listening_mode_is_turned_and_written(tmp_path: Path) -> None:
    harness = harness_on_screen(tmp_path, ["2", -1, ESC, "q"])
    assert harness.run() == 0
    assert 'listening_mode = "composing"' in harness.config_text()
    assert harness.app.config.timing.listening_mode == "composing"
    assert harness.screen.saw("Listening mode: composing (default quick)")
    # A terminal of 24 rows has no room for the panel's mode lines.
    assert not harness.screen.saw("Standing mode: composing")


def test_the_quick_pause_is_bounded_at_five_seconds(tmp_path: Path) -> None:
    keys: list[Key] = ["3", CLEAR, *typed("6"), ENTER, -1]
    keys += [CLEAR, *typed("1.2"), ENTER, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("the seconds must be above 0 and at most 5")
    assert "turn_quiet_seconds = 1.2" in harness.config_text()
    assert harness.app.config.timing.turn_quiet_seconds == 1.2
    # A changed value shows what it was shipped as (TT-18).
    assert harness.screen.saw("Quick pause: 1.2 s (default 0.9 s)")


def test_a_switch_is_written_as_true_or_false(tmp_path: Path) -> None:
    harness = harness_on_screen(tmp_path, ["4", -1, "5", -1, ESC, "q"])
    assert harness.run() == 0
    text = harness.config_text()
    assert "quick_caught_tone = false" in text and "endpoint_check = true" in text
    assert harness.app.config.timing.quick_caught_tone is False
    assert harness.app.config.timing.endpoint_check is True
    assert harness.screen.saw("Caught tone in quick mode: off")
    assert harness.screen.saw("Semantic check: on")
    assert (switch_word(True), switch_word(False)) == ("on", "off")


def test_the_prompts_are_a_whole_number_from_one_to_ten(tmp_path: Path) -> None:
    keys: list[Key] = ["8", CLEAR, *typed("11"), ENTER, -1]
    keys += [CLEAR, *typed("2"), ENTER, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys)
    assert harness.run() == 0
    assert harness.screen.saw("the prompts must be from 1 to 10")
    assert "compose_prompts = 2" in harness.config_text()
    assert harness.app.config.timing.compose_prompts == 2
    assert parse_prompts(" 10 ") == 10
    for bad in ("0", "2.5", "many"):
        with pytest.raises(ValueError, match="whole number|from 1 to 10"):
            parse_prompts(bad)
    assert parse_seconds("5", 5.0) == 5.0
    with pytest.raises(ValueError, match="at most 5"):
        parse_seconds("5.5", 5.0)
