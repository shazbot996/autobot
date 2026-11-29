"""Mother mode on the face: her character and her view, as text (MO-24 to MO-27). No drawing.

When Mother runs and the small autobot has walked to her node, the face
shows her instead of the map. Two things are laid out here, and the screen
only puts them down:

- **Her character**, `circle`: a stylised circle in place of autobot's eyes,
  with a ring around it, concentric with it, whose radius follows her speech
  as the mouth meter follows every voice (FS-6). It is drawn as a raster, a
  cell at a time, as a picture tube would draw it, with every other row dim
  for the scan lines. It nods to the console room and is never the film's
  creature (MO-17). A terminal's cell is about twice as tall as it is wide,
  so a column counts for half a row, and the circle is round on the screen.
- **Her view**, `printout`: a mainframe's printout, made by layout and by the
  characters used, since a terminal fixes the typeface (MO-26). Her
  transcript, the narratives she has spoken, is the left column, newest
  last. The main area is the content she chose to show beside the latest
  one (MO-27). The headers are upper-case, the rules are `-`, a banner line
  carries a job number and the time, and every line has its number in the
  left margin.

Both use only characters the theme's glyph set has, and plain ASCII where it
has no blocks.
"""

from __future__ import annotations

import math
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass

from autobot.tui.ui import Glyphs

# What a column counts for beside a row: a cell is about twice as tall as wide.
CELL_ASPECT = 0.5
# The lens, the solid circle at the centre, as a share of the largest radius.
LENS_SHARE = 0.38
# The ring's radius at a level of 0 and of 1, as shares of the largest radius.
RING_MIN_SHARE = 0.55
RING_MAX_SHARE = 1.0
# How thick an outline is, in rows.
STROKE = 0.5

# The header of her panel and of her printout: spaced capitals stand in for
# the display type a terminal does not have (MO-18).
HEADER = "M O T H E R"
TRANSCRIPT = "TRANSCRIPT"
CONTENT = "CONTENT"
STATUS = "STATUS"
BANNER = "AUTOBOT / {header}   TIER 2   JOB {job:04d}"
NO_TRANSCRIPT = "(NOTHING SPOKEN YET)"
NO_CONTENT = "(NO CONTENT)"
# The left column's share of the width, and its bounds.
TRANSCRIPT_SHARE = 0.38
TRANSCRIPT_MIN = 18
TRANSCRIPT_MAX = 44
# The margin of line numbers: three digits and a space.
NUMBER_WIDTH = 4
# The status lines kept at the foot of the main area, at most.
STATUS_ROWS = 4


@dataclass(frozen=True)
class Raster:
    """Her character as cells: rows of text, and which rows are the dim scan lines."""

    rows: tuple[str, ...]
    # True for a row drawn dim.
    dim: tuple[bool, ...]
    # The centre of the circle and of its ring: (row, column), in cells.
    centre: tuple[float, float]
    # The radii, in rows: the lens, and the ring as it stands at this level.
    lens: float
    ring: float


def largest_radius(rows: int, cols: int) -> float:
    """The largest radius, in rows, a circle can have in a panel `rows` by `cols`."""
    return max(0.0, min((rows - 1) / 2, (cols - 1) / 2 * CELL_ASPECT))


def ring_radius(rows: int, cols: int, level: float) -> float:
    """The ring's radius, in rows, at a speech level from 0 to 1."""
    share = RING_MIN_SHARE + (RING_MAX_SHARE - RING_MIN_SHARE) * min(
        1.0, max(0.0, level)
    )
    return largest_radius(rows, cols) * share


def circle(rows: int, cols: int, level: float, glyphs: Glyphs | None = None) -> Raster:
    """Her character in a panel `rows` by `cols`, with the ring at `level`.

    The lens is solid, in the glyph set's full block. The ring is drawn in
    its bullet, at a radius between the lens and the edge of the panel that
    grows with `level`, the level of her speech from 0 to 1. Both have the
    panel's centre for theirs.
    """
    glyphs = glyphs or Glyphs.ascii()
    rows, cols = max(0, rows), max(0, cols)
    centre = ((rows - 1) / 2, (cols - 1) / 2)
    lens = largest_radius(rows, cols) * LENS_SHARE
    ring = ring_radius(rows, cols, level)
    drawn: list[str] = []
    for row in range(rows):
        line: list[str] = []
        for col in range(cols):
            distance = math.hypot(row - centre[0], (col - centre[1]) * CELL_ASPECT)
            if distance <= lens:
                line.append(glyphs.full)
            elif abs(distance - ring) <= STROKE:
                line.append(glyphs.bullet)
            else:
                line.append(" ")
        drawn.append("".join(line))
    # Every other row is dim: the scan lines of the tube.
    dim = tuple(row % 2 == 1 for row in range(rows))
    return Raster(tuple(drawn), dim, centre, lens, ring)


def _numbered(lines: Sequence[str], width: int) -> list[str]:
    """`lines` folded to `width`, each row with its number in the left margin."""
    body = max(1, width - NUMBER_WIDTH)
    rows: list[str] = []
    for line in lines:
        folded = textwrap.wrap(
            line.upper(), body, break_long_words=True, break_on_hyphens=False
        ) or [""]
        rows.extend(folded)
    return [f"{number:03d} {text}"[:width] for number, text in enumerate(rows, start=1)]


def transcript_width(cols: int) -> int:
    """The width of the transcript column in a printout `cols` wide."""
    wanted = int(cols * TRANSCRIPT_SHARE)
    return max(0, min(cols // 2, max(TRANSCRIPT_MIN, min(TRANSCRIPT_MAX, wanted))))


def printout(
    transcript: Sequence[str],
    content: Sequence[str],
    rows: int,
    cols: int,
    *,
    status: Sequence[str] = (),
    job: int = 1,
    time: str = "",
) -> list[str]:
    """Her view as a printout `rows` by `cols`: the transcript left, the content right.

    `transcript` is her spoken narratives so far, oldest first: the newest
    are kept when they do not all fit. `content` is the lines she chose to
    show beside the latest one. `status` is what the face says of the turn
    (which model answered, how fast), kept at the foot of the main area.
    Every row is exactly `cols` wide, and there are exactly `rows` of them.
    """
    rows, cols = max(0, rows), max(0, cols)
    if rows == 0 or cols == 0:
        return []
    left = transcript_width(cols)
    # The column rule takes three cells: a space, a bar, a space.
    right = max(0, cols - left - 3)
    banner = BANNER.format(header=HEADER, job=job)
    if time and len(banner) + len(time) + 2 <= cols:
        banner = banner + " " * (cols - len(banner) - len(time)) + time
    out = [banner, "-" * cols]

    def pair(first: str, second: str, rule: str = "|") -> str:
        return f"{first[:left].ljust(left)} {rule} {second[:right].ljust(right)}"

    out.append(pair(TRANSCRIPT, CONTENT))
    out.append(pair("-" * left, "-" * right, "+"))
    body = max(0, rows - len(out))
    said = _numbered(transcript, left) or [NO_TRANSCRIPT[:left]]
    shown = _numbered(content, right) or [NO_CONTENT[:right]]
    foot: list[str] = []
    if status and body > 3:
        kept = [line.upper() for line in status][-STATUS_ROWS:]
        kept = kept[-max(0, body - 3) :]
        foot = ["-" * right, STATUS, *kept]
    main_rows = max(0, body - len(foot))
    # The newest narratives stay in view, as on a printout that feeds upward.
    said = said[-body:] if body else []
    shown = shown[:main_rows]
    main = [*shown, *[""] * (main_rows - len(shown)), *foot]
    for row in range(body):
        first = said[row] if row < len(said) else ""
        second = main[row] if row < len(main) else ""
        out.append(pair(first, second))
    return [line[:cols].ljust(cols) for line in out[:rows]]
