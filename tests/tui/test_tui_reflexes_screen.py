"""The Reflexes and timing screen, pushed onto the real `App` on fakes."""

from collections.abc import Sequence
from pathlib import Path

import pytest
from tui_fakes import CONFIG_TEXT, ENTER, ESC, Harness, Key, make_harness, typed

from autobot.config import DEFAULT_REFLEXES
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.screens.reflexes import ReflexesScreen, parse_seconds, reflex_line

CLEAR = 21  # Ctrl-U empties a prompt's field.
SESSION = """
[session]
# How long every confirmation waits for its answer.
confirm_seconds = 5.0
# How long the session listens for a command.
idle_seconds = 5.0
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
    for text in (
        "═ Reflexes and timing ",
        "1  Confirmation window: 5 s",
        "2  Command wait: 5 s",
        'Say "autobot", then one of these, with nothing else:',
    ):
        assert screen.saw(text), text
    for reflex in DEFAULT_REFLEXES:
        assert screen.saw(f'"{reflex.phrase}" -> {reflex.action}'), reflex.phrase
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    # Nothing was changed, so nothing was written.
    assert harness.config_text() == CONFIG_TEXT


def test_the_confirmation_window_is_written_keeping_the_comments(
    tmp_path: Path,
) -> None:
    keys = ["1", CLEAR, *typed("3"), ENTER, -1, ESC, "q"]
    harness = harness_on_screen(tmp_path, keys, config_text=CONFIG_TEXT + SESSION)
    assert harness.run() == 0
    text = harness.config_text()
    assert "confirm_seconds = 3.0\n" in text
    assert "idle_seconds = 5.0\n" in text
    assert "# How long every confirmation waits for its answer." in text
    assert harness.app.config.session.confirm_seconds == 3.0
    assert harness.screen.saw("Confirmation window: 3 s")


def test_a_file_without_a_session_table_gains_one(tmp_path: Path) -> None:
    keys = ["2", CLEAR, *typed("8.5"), ENTER, -1, ESC, "q"]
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


def test_a_reflex_line_says_whether_it_asks_first() -> None:
    cancel = DEFAULT_REFLEXES[0]
    assert reflex_line(cancel) == '"cancel" -> cancel, asks "Cancel everything?" first'
    at_once = type(cancel)(phrase="stop talking", action="quiet", confirm=False)
    assert reflex_line(at_once) == '"stop talking" -> quiet, acts at once'
