"""`autobot.tui.themes`, the `T` key, and every screen drawn in every theme."""

import curses
from collections.abc import Callable
from pathlib import Path

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    ENTER,
    ESC,
    F1,
    FakeScreen,
    Key,
    fake_colour_theme,
    make_harness,
    open_entry,
    typed,
)

from autobot.config import TUI_THEMES, load_config
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.board import LABELS, LAYOUT
from autobot.tui.screens.main import BANNER, BANNER_PLAIN, BANNER_WIDTH, TAGLINE
from autobot.tui.themes import PAIRS_NEEDED, PALETTES, Ink, next_theme
from autobot.tui.ui import Glyphs, Theme, theme_roles

STANDARD_COLOURS = range(8)
# The fewest rows at which the board draws its banner and the config file's
# facts, the theme's name among them, above the grid (CM-3).
HEADER_HEIGHT = 28


def theme_in_file(path: Path) -> str:
    return load_config(path).tui.theme


def test_the_three_themes_in_the_order_t_cycles_them() -> None:
    assert tuple(PALETTES) == TUI_THEMES == ("light", "dark", "sun")
    assert [palette.name for palette in PALETTES.values()] == list(TUI_THEMES)


def test_next_theme_cycles_and_wraps() -> None:
    assert next_theme("light") == "dark"
    assert next_theme("dark") == "sun"
    assert next_theme("sun") == "light"
    assert next_theme("no such theme") == "light"


@pytest.mark.parametrize("name", TUI_THEMES)
def test_a_palette_colours_every_role_with_the_eight_standard_colours(
    name: str,
) -> None:
    palette = PALETTES[name]
    assert set(palette.inks) == set(theme_roles())
    for role, ink in palette.inks.items():
        assert isinstance(ink, Ink), role
        assert ink.foreground in STANDARD_COLOURS, role
        assert ink.background in STANDARD_COLOURS, role
        # Text must stand off its background.
        if role != "shadow":
            assert ink.foreground != ink.background, role
    # Few enough pairs for the Linux console (64) and an 8-colour xterm.
    assert palette.pairs() <= PAIRS_NEEDED < 64


def test_the_themes_differ_where_it_shows() -> None:
    bodies = {name: palette.inks["normal"] for name, palette in PALETTES.items()}
    assert len({ink.background for ink in bodies.values()}) == 3
    assert bodies["light"].background == curses.COLOR_WHITE
    assert bodies["dark"].background == curses.COLOR_BLUE
    assert bodies["sun"].background == curses.COLOR_BLACK
    # sun is the high-contrast one: bold white or yellow on black, nothing dim.
    sun = PALETTES["sun"].inks
    assert sun["normal"] == Ink(curses.COLOR_WHITE, curses.COLOR_BLACK, True)
    assert sun["dim"].foreground == curses.COLOR_WHITE
    # Dark text on the light page is never bold: bold is the bright colour.
    light = PALETTES["light"].inks
    for role in ("frame", "heading", "value", "warning", "ok", "banner", "panel"):
        assert not light[role].bold, role


def test_every_palette_colours_the_wake_pop_bold_red_on_its_page() -> None:
    for name, palette in PALETTES.items():
        wake = palette.inks["wake"]
        page = palette.inks["normal"].background
        assert wake == Ink(curses.COLOR_RED, page, True), name
        # The pair is one the palette already had.
        others = {
            (ink.foreground, ink.background)
            for role, ink in palette.inks.items()
            if role != "wake"
        }
        assert (wake.foreground, wake.background) in others, name
    # The wake pop needs no pair of its own. The tier colours and Mother's
    # panel brought the count up from 14.
    assert PAIRS_NEEDED == max(palette.pairs() for palette in PALETTES.values())
    assert 14 <= PAIRS_NEEDED <= 20
    assert Theme.mono().wake == curses.A_REVERSE | curses.A_BOLD


def test_from_palette_numbers_the_pairs_and_sets_bold() -> None:
    initialised: list[tuple[int, int, int]] = []
    theme = Theme.from_palette(
        PALETTES["dark"],
        lambda number, foreground, background: initialised.append(
            (number, foreground, background)
        ),
        lambda number: number << 8,
    )
    assert theme.name == "dark"
    numbers = [number for number, _, _ in initialised]
    assert numbers == list(range(1, PALETTES["dark"].pairs() + 1))
    assert initialised[0] == (1, curses.COLOR_WHITE, curses.COLOR_BLUE)
    assert theme.normal == 1 << 8
    assert theme.value == (1 << 8) | curses.A_BOLD
    # Roles drawn alike share a pair.
    assert theme.title == theme.key_label == theme.selected


def test_the_mono_theme_has_every_role_and_no_colour() -> None:
    theme = Theme.mono()
    assert theme.name == ""
    for role in theme_roles():
        assert getattr(theme, role) >> 8 == 0 or getattr(theme, role) in (
            curses.A_BOLD,
            curses.A_REVERSE,
            curses.A_DIM,
            curses.A_UNDERLINE,
            curses.A_REVERSE | curses.A_BOLD,
        ), role


# --- the T key ------------------------------------------------------------------


def test_t_cycles_light_dark_sun_light_in_the_config_file(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [], rows=HEADER_HEIGHT, theme="light")
    seen: list[tuple[str, str, int]] = []

    def note() -> None:
        seen.append(
            (
                theme_in_file(harness.config_file),
                harness.app.canvas.theme.name,
                harness.screen.background,
            )
        )

    harness.screen.keys = ["T", note, "t", note, "T", note, "q"]
    assert harness.run() == 0
    assert [(in_file, on_screen) for in_file, on_screen, _ in seen] == [
        ("dark", "dark"),
        ("sun", "sun"),
        ("light", "light"),
    ]
    # The page itself changed colour each time.
    # (Without bold: curses would add it to every character on the page.)
    assert [background for _, _, background in seen] == [
        fake_colour_theme(name).normal & ~curses.A_BOLD
        for name in ("dark", "sun", "light")
    ]
    assert harness.screen.saw("Theme: dark.")
    assert harness.screen.saw("Theme   sun")
    # Only the theme line changed, and the comments survived.
    assert harness.config_text() == CONFIG_TEXT


def test_t_changes_the_colours_at_once(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [], theme="light")
    screen = harness.screen
    seen: list[int] = []
    # The title bar's first cell, drawn in the theme's title colours.
    screen.keys = [
        -1,
        lambda: seen.append(screen.attr_at(0, 0)),
        "T",
        -1,
        lambda: seen.append(screen.attr_at(0, 0)),
        "q",
    ]
    harness.run()
    assert seen == [fake_colour_theme("light").title, fake_colour_theme("dark").title]
    assert seen[0] != seen[1]


def test_t_works_inside_a_screen_and_inside_a_dialog(tmp_path: Path) -> None:
    # On the Wake phrase screen, then inside its kind picker.
    keys: list[Key] = [open_entry("Wake phrase"), "t", "2", "t", ESC, ESC, "q"]
    harness = make_harness(tmp_path, keys, theme="light")
    harness.run()
    assert theme_in_file(harness.config_file) == "sun"
    assert harness.screen.saw("═ Kind of detector ")


def test_t_types_a_letter_in_the_speakers_name(tmp_path: Path) -> None:
    keys: list[Key] = [
        open_entry("Recording session"),
        *typed("Tate T"),
        ENTER,
        ESC,
        "q",
    ]
    harness = make_harness(tmp_path, keys, theme="light", hostname="nuc")
    harness.run()
    assert harness.screen.saw("Tate T_")
    assert harness.screen.saw("Speaker Tate T")
    # No theme was switched while the name was typed.
    assert theme_in_file(harness.config_file) == "light"
    assert harness.config_text() == CONFIG_TEXT


def test_t_types_a_letter_in_any_text_field(tmp_path: Path) -> None:
    # The model path of the Wake phrase screen.
    keys: list[Key] = [open_entry("Wake phrase"), "3", *typed("t"), ESC, ESC, "q"]
    harness = make_harness(tmp_path, keys, theme="dark")
    harness.run()
    assert harness.screen.saw("models/wakeword/autobot.onnxt_")
    assert theme_in_file(harness.config_file) == "light"


def test_without_colours_t_says_so_and_writes_nothing(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, ["T", -1, "q"], rows=HEADER_HEIGHT)
    harness.run()
    assert harness.screen.saw("this terminal has no colours")
    assert harness.screen.saw("Theme   no colours")
    assert harness.config_text() == CONFIG_TEXT


def test_where_the_header_does_not_fit_f1_names_the_theme(tmp_path: Path) -> None:
    text = CONFIG_TEXT.replace('theme = "light"', 'theme = "sun"')
    harness = make_harness(
        tmp_path,
        [-1, F1, ESC, "q"],
        rows=MIN_HEIGHT,
        cols=MIN_WIDTH,
        config_text=text,
        theme="sun",
    )
    harness.run()
    screen = harness.screen
    # The board alone has no room for the facts at this size (CM-3).
    assert "Theme" not in screen.frames[0].replace("T Theme", "")
    assert screen.saw("═ Help ")
    assert screen.saw("Theme: sun")


def test_the_interface_opens_in_the_saved_theme(tmp_path: Path) -> None:
    text = CONFIG_TEXT.replace('theme = "light"', 'theme = "sun"')
    harness = make_harness(
        tmp_path, ["T", "q"], rows=HEADER_HEIGHT, config_text=text, theme="sun"
    )
    harness.run()
    assert harness.screen.frames[0].count("Theme   sun") == 1
    assert theme_in_file(harness.config_file) == "light"


def test_a_config_file_without_a_tui_table_gets_one(tmp_path: Path) -> None:
    text = CONFIG_TEXT[: CONFIG_TEXT.index("[tui]")]
    harness = make_harness(tmp_path, ["T", "q"], config_text=text, theme="light")
    harness.run()
    assert theme_in_file(harness.config_file) == "dark"
    assert harness.config_text().startswith(text.rstrip())


def test_the_key_bar_shows_t_theme(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, ["q"], rows=MIN_HEIGHT, cols=MIN_WIDTH)
    harness.run()
    bar = harness.screen.frames[-1].splitlines()[-1]
    assert bar.startswith(" F1 Help   ←↑↓→ Move   Enter Open   Tab Face   F10 Quit  ")
    assert bar.endswith("T Theme")


# --- the look ---------------------------------------------------------------------


def test_the_banner_fits_its_frame_in_the_narrowest_terminal() -> None:
    inside = BANNER_WIDTH - 4
    assert all(len(line) <= inside for line in (*BANNER, *BANNER_PLAIN, TAGLINE))
    assert len(BANNER[0]) == len(BANNER[1])
    # The frame leaves the config file's facts room beside it.
    assert BANNER_WIDTH <= MIN_WIDTH // 2


def panel_titles() -> list[str]:
    """Every panel's title as its frame shows it, and the state cell's."""
    return [f"┌─ {spec.number} {spec.title} " for spec in LAYOUT] + ["┌─ State "]


@pytest.mark.parametrize(("rows", "cols"), [(HEADER_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_board_has_a_framed_banner_and_a_state_badge(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [-1, "q"], rows=rows, cols=cols, theme="dark")
    harness.run()
    screen = harness.screen
    frame = screen.frames[0].splitlines()
    assert "═ Configuration " in frame[1]
    for line in BANNER:
        assert screen.saw(line)
    assert screen.saw(TAGLINE)
    # The banner sits in a single-line frame inside the double-line one, with
    # what the config file says to its right.
    top = next(row for row in frame if "┌" in row)
    assert top.startswith("║┌" + "─" * (BANNER_WIDTH - 2) + "┐  NUC ")
    assert top.endswith("║")
    assert screen.saw("Theme   dark")
    for title in panel_titles():
        assert screen.saw(title), title
    # The board opens on the next step, which carries the marker (CM-6).
    assert screen.saw("│●Recording session")
    assert screen.saw("│  UNTRAINED ")
    assert screen.saw("│ no trained model is")
    assert screen.saw("│ Server down")
    # Nothing is cut off at the right edge.
    assert all(len(row) <= cols for row in frame)


@pytest.mark.parametrize("rows", [MIN_HEIGHT, 24, HEADER_HEIGHT - 1])
def test_the_board_leaves_the_banner_out_where_the_rows_are_short(
    tmp_path: Path, rows: int
) -> None:
    harness = make_harness(
        tmp_path, [-1, F1, ESC, "q"], rows=rows, cols=MIN_WIDTH, theme="dark"
    )
    harness.run()
    screen = harness.screen
    board = screen.frames[0]
    assert BANNER[0] not in board
    assert TAGLINE not in board
    assert "Phrase" not in board
    # The whole board is there all the same (CM-8), and F1 lists the facts.
    for title in panel_titles():
        assert title in board, title
    for label in LABELS:
        assert label in board, label
    assert "│●Recording session" in board
    assert "│  UNTRAINED " in board
    assert all(len(row) <= MIN_WIDTH for row in board.splitlines())
    assert screen.saw("NUC: nuc")
    assert screen.saw("Phrase: 'autobot', text_match, 0.5")


def test_the_state_badge_is_drawn_in_its_own_colours(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [], theme="dark")
    screen = harness.screen
    found: list[int] = []

    def look() -> None:
        lines = screen.text().splitlines()
        # The badge is the first row of the state cell.
        top = next(index for index, line in enumerate(lines) if "┌─ State " in line)
        cell = lines[top].index("┌─ State ")
        column = lines[top + 1].index("UNTRAINED", cell)
        # The badge's padding, its word, and the first cell after it.
        found.extend(
            screen.attr_at(top + 1, at)
            for at in (column - 1, column, column + len("UNTRAINED"), column + 12)
        )

    screen.keys = [-1, look, "q"]
    harness.run()
    theme = fake_colour_theme("dark")
    assert found[:3] == [theme.badge_warning] * 3
    assert found[3] != theme.badge_warning
    assert theme.badge_warning != theme.normal


def frame_attr_of(screen: FakeScreen, title: str) -> int:
    """The attribute of the corner of the panel whose frame shows `title`."""
    lines = screen.text().splitlines()
    row = next(index for index, line in enumerate(lines) if title in line)
    return screen.attr_at(row, lines[row].index(title))


def label_attr_of(screen: FakeScreen, label: str) -> int:
    lines = screen.text().splitlines()
    row = next(index for index, line in enumerate(lines) if label in line)
    return screen.attr_at(row, lines[row].index(label))


@pytest.mark.parametrize("name", TUI_THEMES)
def test_the_selected_panel_is_framed_in_the_heading_colour(
    tmp_path: Path, name: str
) -> None:
    harness = make_harness(tmp_path, [], theme=name)
    screen = harness.screen
    theme = fake_colour_theme(name)
    seen: list[tuple[int, int, int, int, int]] = []

    def look() -> None:
        lines = screen.text().splitlines()
        row = next(index for index, line in enumerate(lines) if "●" in line)
        seen.append(
            (
                frame_attr_of(screen, "┌─ 3 Wake word "),
                frame_attr_of(screen, "┌─ 1 This NUC "),
                label_attr_of(screen, "Recording session"),
                label_attr_of(screen, "Host"),
                screen.attr_at(row, lines[row].index("●")),
            )
        )

    # The board opens on Recording session, in panel 3; `1` goes to panel 1.
    screen.keys = [-1, look, "1", -1, look, "q"]
    harness.run()
    # The selected panel's frame is the heading role in bold, so it stands
    # out in a palette whose heading and panel roles share an ink too.
    highlight = theme.heading | curses.A_BOLD
    assert seen == [
        (highlight, theme.panel, theme.selected, theme.normal, theme.ok),
        (theme.panel, highlight, theme.normal, theme.selected, theme.ok),
    ]
    assert highlight != theme.panel
    assert theme.selected != theme.normal


def test_ascii_mode_draws_the_banner_as_plain_text(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [-1, "q"], rows=HEADER_HEIGHT, glyphs=Glyphs.ascii()
    )
    harness.run()
    screen = harness.screen
    assert screen.saw("a u t o b o t")
    assert not screen.saw(BANNER[0])
    assert screen.saw("+- 3 Wake word -")
    assert screen.saw("|*Recording session")
    assert screen.saw(" F1 Help   Arrows Move   Enter Open   Tab Face   F10 Quit")
    assert all(ord(character) < 128 for character in screen.frames[0])


# What is pressed on each screen of the board once it is open, to draw a dialog
# on most of them, and to come back to the board.
SCREEN_KEYS: dict[str, list[Key]] = {
    "Host": [-1, ESC],
    "Service": ["7", ESC, ESC],  # its confirmation
    "Audio": ["1", ESC, ESC],  # its device picker
    # Its threshold prompt, and the training pane.
    "Wake phrase": [ENTER, ESC, "4", ESC, ESC],
    "Tones": ["1", ESC, ESC],  # its sound picker
    # Its name prompt, then its screen.
    "Recording session": [*typed("Sam"), ENTER, -1, ESC],
    "Train the model": [-1, ESC],
    "Candidate": [-1, ESC],  # there is none yet
    "Live monitor": [*typed("Sam"), ENTER, -1, ESC],
    "Dataset": [-1, ESC],
    "Agent editor": [-1, ESC],
    "Tools": [ENTER, -1, ESC, ESC],  # the first tool's view
    "Agent routing": [-1, ESC],
    "Word lists": [-1, ESC],
    "Reflexes, timing": [-1, ESC],
    "Deck": [-1, ESC],
    "Google Cloud": [-1, ESC],
    "Inference server": [-1, ESC],
}


def every_screen_keys(back_on_the_board: Callable[[], None]) -> list[Key]:
    """Open every entry of the board, a dialog on most screens, and the help."""
    keys: list[Key] = []
    for label in LABELS:
        keys += [open_entry(label), *SCREEN_KEYS[label], back_on_the_board]
    return [*keys, F1, ESC, "q"]


@pytest.mark.parametrize("theme", [None, *TUI_THEMES])
@pytest.mark.parametrize(
    ("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (24, 80), (50, 200)]
)
def test_every_screen_draws_in_every_theme_at_every_size(
    tmp_path: Path, theme: str | None, rows: int, cols: int
) -> None:
    assert set(SCREEN_KEYS) == set(LABELS) and len(LABELS) == 18
    harness = make_harness(
        tmp_path, [], rows=rows, cols=cols, theme=theme, hostname="nuc"
    )
    screen = harness.screen
    returns: list[bool] = []
    # Every screen is left for the board before the next entry is opened.
    screen.keys = every_screen_keys(
        lambda: returns.append("═ Configuration " in screen.text())
    )
    assert harness.run() == 0
    assert returns == [True] * len(LABELS)
    assert not screen.saw("Terminal too small")
    for title in (
        "═ Configuration ",
        *panel_titles(),
        "═ Recording session ",
        "═ Train the wake-word model ",
        "═ Candidate ",
        "═ Live monitor ",
        "┌─ Listener ",
        "═ Dataset ",
        "═ Audio ",
        "═ Input device ",
        "═ Wake phrase ",
        "═ Threshold ",
        "═ Service ",
        "═ Uninstall the unit ",
        "═ Agent editor ",
        "═ Agent routing ",
        "═ Word lists ",
        "═ Reflexes and timing ",
        "═ Deck ",
        "═ Google Cloud ",
        "═ Inference server ",
        "═ Host ",
        "═ Help ",
    ):
        assert screen.saw(title), title
    assert screen.saw("A U T O B O T")
    assert screen.saw("Level meter: on")
    # The fake screen raises, as curses does, on anything drawn off the screen;
    # and no frame is wider than the terminal.
    assert all(
        len(row) <= cols for frame in screen.frames for row in frame.splitlines()
    )
    assert harness.config_text() == CONFIG_TEXT


def test_the_facts_are_framed_when_there_is_room_and_ruled_when_not(
    tmp_path: Path,
) -> None:
    def audio_frame(rows: int) -> str:
        harness = make_harness(
            tmp_path, [open_entry("Audio"), -1, ESC, "q"], rows=rows, cols=80
        )
        harness.run()
        return next(frame for frame in harness.screen.frames if "═ Audio " in frame)

    roomy = audio_frame(24)
    assert "┌─ Devices " in roomy
    assert "Clip   (none recorded yet)" in roomy
    # At the minimum height the frame gives its row to the level meter's panel.
    tight = audio_frame(MIN_HEIGHT)
    assert "┌─ Devices " not in tight
    assert "Input device         'pipewire'  (#3 pipewire)" in tight
    assert "Clip   (none recorded yet)" in tight


# --- the voice tiers and Mother's panel (MO-17, MO-18) --------------------------


def test_the_tier_colours_and_the_crt_are_the_same_in_every_theme() -> None:
    assert {"tier1", "tier2", "tier3", "crt"} <= set(theme_roles())
    pages = {
        "light": curses.COLOR_WHITE,
        "dark": curses.COLOR_BLUE,
        "sun": curses.COLOR_BLACK,
    }
    for name, palette in PALETTES.items():
        inks = palette.inks
        page = inks["normal"].background
        assert page == pages[name]

        colours = {
            role: (ink.foreground, ink.background) for role, ink in inks.items()
        }.__getitem__

        # T1 yellow, the nearest to orange; T2 green; T3 blue: on the theme's page.
        assert colours("tier1") == (curses.COLOR_YELLOW, page)
        assert colours("tier2") == (curses.COLOR_GREEN, page)
        # Tier 3 is on the page too, but where the page is itself blue.
        tier3_page = curses.COLOR_BLACK if page == curses.COLOR_BLUE else page
        assert colours("tier3") == (curses.COLOR_BLUE, tier3_page)
        # Mother's panel is green on black, whatever the theme.
        assert colours("crt") == (curses.COLOR_GREEN, curses.COLOR_BLACK)
        # No role is ever drawn in one colour on itself.
        for role in ("tier1", "tier2", "tier3", "crt"):
            assert inks[role].foreground != inks[role].background


def test_a_theme_made_from_a_palette_has_the_four_roles() -> None:
    pairs: dict[int, tuple[int, int]] = {}
    theme = Theme.from_palette(
        PALETTES["sun"],
        init_pair=lambda number, fg, bg: pairs.__setitem__(number, (fg, bg)),
        colour_pair=lambda number: number << 8,
    )
    for role in ("tier1", "tier2", "tier3", "crt"):
        assert getattr(theme, role) != 0
    assert pairs[theme.crt >> 8] == (curses.COLOR_GREEN, curses.COLOR_BLACK)
    assert pairs[(theme.tier2 & ~curses.A_BOLD) >> 8] == (
        curses.COLOR_GREEN,
        curses.COLOR_BLACK,
    )
    mono = Theme.mono()
    assert mono.crt and mono.tier1 and mono.tier2 and mono.tier3
