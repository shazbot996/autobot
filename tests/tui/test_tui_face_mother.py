"""`autobot.tui.face_mother`: Mother's character and her view, as text, and Mother mode on the screen (MO-23 to MO-27)."""

from __future__ import annotations

import curses
import math
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import CONFIG_TEXT, make_harness

from autobot.tui.face_mother import (
    CELL_ASPECT,
    HEADER,
    Raster,
    circle,
    largest_radius,
    printout,
    ring_radius,
)
from autobot.tui.themes import PALETTES
from autobot.tui.ui import Glyphs


class FakeClock:
    """A clock the test moves."""

    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


# --- her character: a circle and its ring, as a raster (MO-25) ---------------------


def ring_cells(raster: Raster, glyphs: Glyphs) -> list[tuple[int, int]]:
    return [
        (row, col)
        for row, text in enumerate(raster.rows)
        for col, char in enumerate(text)
        if char == glyphs.bullet
    ]


def distance(raster: Raster, cell: tuple[int, int]) -> float:
    return math.hypot(
        cell[0] - raster.centre[0], (cell[1] - raster.centre[1]) * CELL_ASPECT
    )


@pytest.mark.parametrize(
    "glyphs", [Glyphs.ascii(), Glyphs.unicode()], ids=["ascii", "unicode"]
)
def test_the_ring_grows_with_her_speech_around_the_same_centre(glyphs: Glyphs) -> None:
    quiet = circle(11, 40, 0.0, glyphs)
    loud = circle(11, 40, 1.0, glyphs)
    # The same centre, and the same lens; a different ring.
    assert quiet.centre == loud.centre == (5.0, 19.5)
    assert quiet.lens == loud.lens
    assert quiet.ring < loud.ring
    assert quiet.ring == ring_radius(11, 40, 0.0) and loud.ring == ring_radius(
        11, 40, 1.0
    )
    # The ring's cells stand at its radius, all round the centre.
    for raster in (quiet, loud):
        cells = ring_cells(raster, glyphs)
        assert cells
        assert all(abs(distance(raster, cell) - raster.ring) <= 0.5 for cell in cells)
        rows = {row for row, _ in cells}
        assert min(rows) < raster.centre[0] < max(rows)
        cols = {col for _, col in cells}
        assert min(cols) < raster.centre[1] < max(cols)
    assert max(distance(loud, cell) for cell in ring_cells(loud, glyphs)) > max(
        distance(quiet, cell) for cell in ring_cells(quiet, glyphs)
    )
    # The ring stays outside the lens, and inside the panel.
    assert quiet.ring > quiet.lens
    assert loud.ring <= largest_radius(11, 40)


def test_the_level_is_held_between_nothing_and_everything() -> None:
    assert ring_radius(11, 40, -3.0) == ring_radius(11, 40, 0.0)
    assert ring_radius(11, 40, 9.0) == ring_radius(11, 40, 1.0)
    half = ring_radius(11, 40, 0.5)
    assert ring_radius(11, 40, 0.0) < half < ring_radius(11, 40, 1.0)


@pytest.mark.parametrize(
    "glyphs", [Glyphs.ascii(), Glyphs.unicode()], ids=["ascii", "unicode"]
)
def test_the_lens_is_solid_and_round_on_the_screen(glyphs: Glyphs) -> None:
    raster = circle(11, 40, 0.3, glyphs)
    lens = [
        (row, col)
        for row, text in enumerate(raster.rows)
        for col, char in enumerate(text)
        if char == glyphs.full
    ]
    assert lens and all(distance(raster, cell) <= raster.lens for cell in lens)
    # A cell is twice as tall as it is wide: the lens is about twice as many
    # columns across as it is rows high.
    height = len({row for row, _ in lens})
    width = len({col for _, col in lens})
    assert 1.5 <= width / height <= 3.0
    # Only the glyph set's own characters, and every row the panel's width.
    assert {char for text in raster.rows for char in text} <= {
        " ",
        glyphs.full,
        glyphs.bullet,
    }
    assert len(raster.rows) == 11 and all(len(text) == 40 for text in raster.rows)


def test_every_other_row_is_a_dim_scan_line() -> None:
    raster = circle(8, 30, 0.5)
    assert raster.dim == (False, True, False, True, False, True, False, True)
    # Without a glyph set it is plain ASCII.
    assert all(text.isascii() for text in raster.rows)


def test_a_panel_too_small_for_a_circle_is_still_drawn() -> None:
    assert circle(0, 0, 1.0).rows == ()
    tiny = circle(1, 3, 1.0)
    assert len(tiny.rows) == 1 and len(tiny.rows[0]) == 3
    assert largest_radius(1, 3) == 0.0


# --- her view: a mainframe's printout (MO-26) ----------------------------------------

CONTENT = ["Rayleigh scattering", "blue scatters five times more than red"]


def test_the_printout_is_her_content_under_a_banner() -> None:
    rows = printout(CONTENT, 24, 80, job=2, time="09:14:02")
    assert len(rows) == 24 and all(len(row) == 80 for row in rows)
    # A banner with the job and the time, then a rule of `-` across.
    assert rows[0].startswith("AUTOBOT / M O T H E R   TIER 2   JOB 0002")
    assert rows[0].endswith("09:14:02")
    assert rows[1] == "-" * 80
    # An upper-case header, and a rule under it.
    assert rows[2].strip() == "CONTENT" and rows[3] == "-" * 80
    # The content she chose to show, in upper case, numbered in the margin.
    assert rows[4].rstrip() == "001 RAYLEIGH SCATTERING"
    assert rows[5].rstrip() == "002 BLUE SCATTERS FIVE TIMES MORE THAN RED"
    # One column: what she says is in the Summary panel, not here.
    assert not any("TRANSCRIPT" in row or "|" in row for row in rows)


def test_a_long_line_is_folded_to_the_width_and_nothing_to_show_says_so() -> None:
    rows = printout(["word " * 30], 12, 40)
    body = [row.rstrip() for row in rows[4:] if row.strip()]
    assert len(body) > 1 and all(len(row) <= 40 for row in body)
    assert [row[:4] for row in body[:2]] == ["001 ", "002 "]
    assert printout([], 8, 60)[4].strip() == "(NO CONTENT)"


def test_the_status_of_the_turn_is_at_the_foot() -> None:
    status = ["reached by the mother command", "answered by the local model (qwen3:8b)"]
    rows = [row.rstrip() for row in printout(CONTENT, 24, 80, status=status)]
    assert rows[-3:] == [
        "STATUS",
        "REACHED BY THE MOTHER COMMAND",
        "ANSWERED BY THE LOCAL MODEL (QWEN3:8B)",
    ]
    assert rows[-4] == "-" * 80


@pytest.mark.parametrize(
    ("rows", "cols"), [(24, 80), (10, 40), (3, 20), (1, 5), (0, 0), (30, 200)]
)
def test_the_printout_is_exactly_the_size_it_is_given(rows: int, cols: int) -> None:
    drawn = printout(CONTENT, rows, cols, status=["x"], time="09:14:02")
    assert len(drawn) == rows
    assert all(len(row) == cols for row in drawn)
    assert all(row.isascii() for row in drawn)


# --- Mother mode on the screen (MO-23, MO-24) ----------------------------------------

FACE = 9
ESC = 27
AT = "2026-11-29T09:14:00.000+00:00"
FRAME = 0.1
# The default rules: `mother` first, then one for each agent.
WITH_MOTHER = CONFIG_TEXT


def event(name: str, **more: Any) -> dict[str, Any]:
    return {"event": name, "at": AT, **more}


def woke(stretch: int) -> list[dict[str, Any]]:
    return [
        event(
            "transcript",
            phrase="autobot",
            kind="text_match",
            text="hey autobot",
            stretch=stretch,
        ),
        event("score", phrase="autobot", kind="text_match", score=1.0, stretch=stretch),
        event("wake", phrase="autobot", target="ack", kind="text_match", score=1.0),
    ]


def turn(text: str, stretch: int) -> dict[str, Any]:
    return event("turn", stretch=stretch, text=text, transcriber="local:tiny.en")


def run_mother(
    tmp_path: Path, theme: str | None = "light", rows: int = 40, cols: int = 120
) -> tuple[Any, list[str], list[Any]]:
    """Open the face, ask for Mother by name, and cancel; the shots, and the screens' attributes."""
    harness = make_harness(
        tmp_path,
        [],
        hostname="nuc",
        rows=rows,
        cols=cols,
        config_text=WITH_MOTHER,
        theme=theme,
    )
    clock = FakeClock()
    harness.app.services.clock = clock

    def frame() -> None:
        clock.now += FRAME

    shots: list[str] = []
    attrs: list[Any] = []

    def shoot() -> None:
        shots.append(harness.screen.text())
        attrs.append([list(row) for row in harness.screen.attrs])

    harness.screen.keys = [
        FACE,
        -1,
        shoot,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("mother", 2)),
        # The walk to her node is seen first...
        frame,
        frame,
        shoot,
        # ...and then the whole screen is hers.
        *[frame] * 10,
        shoot,
        # `cancel` ends her session: the map again.
        lambda: harness.events.feed(turn("cancel", 3)),
        *[frame] * 3,
        shoot,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    return harness, shots, attrs


def panel_at(shot: str, title: str) -> tuple[int, int]:
    """Where the panel titled `title` starts: its row and its column."""
    for row, line in enumerate(shot.splitlines()):
        if f"┌─ {title} " in line:
            return row, line.index(f"┌─ {title} ")
    raise AssertionError(f"no panel titled {title}")


def test_the_map_then_the_walk_then_mother_mode_then_the_map_again(
    tmp_path: Path,
) -> None:
    _harness, shots, _attrs = run_mother(tmp_path)
    opened, walking, mother, back = shots
    # Before a wake: the map, and autobot's own panel.
    assert "┌─ Map " in opened and "JOB 0001" not in opened
    assert "┌─ autobot " in opened
    # After the command he is on his way: still the map and his own face.
    assert "┌─ Map " in walking and "┌─ autobot " in walking
    # Mother mode: her character in the character panel, her view in the field.
    assert "┌─ M O T H E R " in mother and "┌─ autobot " not in mother
    assert "┌─ mother " in mother and "┌─ Map " not in mother
    assert "AUTOBOT / M O T H E R   TIER 2   JOB 0001" in mother
    assert "CONTENT" in mother and "TRANSCRIPT" not in mother
    # What brought her is in the status of her printout.
    assert "REACHED BY THE MOTHER COMMAND" in mother
    # After `cancel` the screen is the map again.
    assert "┌─ Map " in back and "┌─ M O T H E R " not in back
    assert "┌─ autobot " in back and "JOB 0001" not in back


def test_mother_mode_keeps_the_four_panels_where_they_are(tmp_path: Path) -> None:
    """Only the character and the field's contents change: the layout does not."""
    _harness, shots, _attrs = run_mother(tmp_path)
    opened, _walking, mother, _back = shots
    # The same four panels, each at the cell it has on autobot's own screen.
    assert panel_at(mother, "Summary") == panel_at(opened, "Summary")
    assert panel_at(mother, "Skills") == panel_at(opened, "Skills")
    assert panel_at(mother, "M O T H E R") == panel_at(opened, "autobot")
    assert panel_at(mother, "mother") == panel_at(opened, "Map")
    # The panels have the sizes they had: the same frame lines above the field,
    # and the same bottom edge under it.
    top = panel_at(opened, "Skills")[0]
    frame = "┌┐└┘"

    def corners(shot: str) -> list[tuple[int, int]]:
        lines = shot.splitlines()
        bottom = max(row for row, line in enumerate(lines) if "└" in line)
        return [
            (row, col)
            for row, line in enumerate(lines)
            for col, char in enumerate(line)
            if char in frame and (row <= top or row == bottom)
        ]

    assert corners(mother) == corners(opened)
    # The Summary is what is spoken, and the skills stay as they are.
    summary_row, summary_col = panel_at(mother, "Summary")
    character_col = panel_at(mother, "M O T H E R")[1]
    skills_row = panel_at(mother, "Skills")[0]
    spoken = [
        line[summary_col:character_col]
        for line in mother.splitlines()[summary_row + 1 : skills_row]
    ]
    assert any("Routing to Mother." in line for line in spoken)
    assert "● cancel" in mother
    # Her view repeats nothing of the other three panels.
    field_col = panel_at(mother, "mother")[1]
    field = [line[field_col:] for line in mother.splitlines()[skills_row:]]
    assert not any("Routing to Mother." in line for line in field)
    assert not any("AUTOBOT:" in line for line in field)


@pytest.mark.parametrize("theme", ["light", "dark", "sun"])
def test_her_panel_is_green_on_black_in_every_theme_and_nothing_else_is(
    tmp_path: Path, theme: str
) -> None:
    harness, shots, attrs = run_mother(tmp_path, theme)
    mother, grid = shots[2], attrs[2]
    crt = harness.app.canvas.theme.crt
    ink = PALETTES[theme].inks["crt"]
    assert (ink.foreground, ink.background) == (curses.COLOR_GREEN, curses.COLOR_BLACK)
    lines = mother.splitlines()
    top = next(index for index, line in enumerate(lines) if "┌─ M O T H E R " in line)
    left = lines[top].index("┌─ M O T H E R ")
    bottom = next(
        index
        for index in range(top + 1, len(lines))
        if lines[index][left : left + 1] == "└"
    )
    right = left + len(lines[top][left:].split("┐")[0]) + 1
    plain = ~curses.A_BOLD
    # Every cell of her panel is the CRT's: bright rows and dim scan lines.
    for row in range(top, bottom + 1):
        for col in range(left, right):
            assert grid[row][col] & plain == crt & plain, (row, col)
    inside = [grid[row][left + 2] & curses.A_BOLD for row in range(top + 1, bottom)]
    assert any(inside) and not all(inside)
    # The printout beside it is in the theme's normal ink, not the CRT's.
    banner_row = next(index for index, line in enumerate(lines) if "JOB 0001" in line)
    banner_col = lines[banner_row].index("AUTOBOT /")
    assert grid[banner_row][banner_col] & plain != crt & plain
    assert grid[banner_row][banner_col] == harness.app.canvas.theme.normal
    # The circle is drawn in her panel.
    assert any("█" in line[left:right] for line in lines[top + 1 : bottom])
    assert any("●" in line[left:right] for line in lines[top + 1 : bottom])


def test_on_the_map_her_node_and_her_edges_are_in_tier_2s_colour(
    tmp_path: Path,
) -> None:
    # A terminal tall and wide enough to show the whole map at once.
    harness, shots, attrs = run_mother(tmp_path, "sun", rows=60, cols=200)
    opened, grid = shots[0], attrs[0]
    theme = harness.app.canvas.theme
    lines = opened.splitlines()
    row = next(index for index, line in enumerate(lines) if "M O T H E R" in line)
    col = lines[row].index("M O T H E R")
    assert grid[row][col] == theme.tier2
    # Her two edges' labels are in her colour; another agent's is not.
    label_row = next(
        index for index, line in enumerate(lines) if "(anything else)" in line
    )
    line = lines[label_row]
    assert grid[label_row][line.index("(anything else)")] == theme.tier2
    assert grid[label_row][line.index("mother")] == theme.tier2
    assert grid[label_row][line.index("weather")] != theme.tier2
    assert theme.tier2 != theme.normal


def test_the_face_draws_mother_mode_in_the_smallest_terminal(tmp_path: Path) -> None:
    from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH

    harness = make_harness(
        tmp_path,
        [],
        hostname="nuc",
        rows=MIN_HEIGHT,
        cols=MIN_WIDTH,
        config_text=WITH_MOTHER,
    )
    clock = FakeClock()
    harness.app.services.clock = clock

    def frame() -> None:
        clock.now += FRAME

    shots: list[str] = []
    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("mother", 2)),
        *[frame] * 12,
        lambda: shots.append(harness.screen.text()),
        ESC,
        "q",
    ]
    # The fake screen raises on any write off its edge: the drawing clips.
    assert harness.run() == 0
    assert HEADER in shots[0] and "CONTENT" in shots[0]


def test_the_faces_map_has_no_keyword_beside_it(tmp_path: Path) -> None:
    """`cancel` is in the Skills panel, and not beside the map's levels (FS-16)."""
    _harness, shots, _attrs = run_mother(tmp_path, "sun", rows=60, cols=170)
    opened = shots[0]
    assert "┌─ Map " in opened and "┌─ Skills " in opened
    assert "[cancel]" not in opened
    assert "● cancel" in opened


def test_the_printout_is_headed_by_her_mode() -> None:
    """The column's header says whether she listens or composes, and how much (TT-10)."""
    rows = printout(CONTENT, 24, 80, mode="Composing (3)")
    assert rows[2].strip() == "COMPOSING (3)"
    assert printout(CONTENT, 24, 80, mode="listening")[2].strip() == "LISTENING"
    assert all(len(row) == 80 for row in rows)
