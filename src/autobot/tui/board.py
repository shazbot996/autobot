"""The configuration board's model: panels of entries, and one selection. No drawing.

The main menu is a board of five panels in a grid of two rows of three cells
(CM-2, CM-3); the sixth cell is the state cell, which holds no entry.
`autobot.tui.screens.main` draws it. This module is the board without a
terminal (CM-9), beside the single-column `Menu` of `autobot.tui.menu`,
which the other screens keep using:

- `LAYOUT` is the table of the panels: each one's number, title, purpose
  line and the labels of its entries, in order. The screen attaches an
  action and a hint to each label; a test finds an entry's place from the
  same table.
- `Board` holds the panels and one selection, a panel and a row in it, and
  moves it with all four arrows in two dimensions (CM-4): Up and Down within
  a panel and on to the panel above or below at its ends, Left and Right to
  the same row of the panel beside. It stops at the grid's edges and beside
  the state cell, and never wraps.
- `next_step` says which entry carries the next-step marker (CM-6), and
  `state_word` which entries show a word of state beside their label (CM-7).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from autobot.tui.menu import MenuItem
from autobot.tui.state import State

# The most entries a panel holds: what a row of the grid fits at the minimum
# terminal size (CM-8).
MAX_ENTRIES = 5
# The longest purpose line and the longest label that fit a panel at the
# minimum width (CM-2), and the room a label and its state word share (CM-7).
PURPOSE_CHARS = 22
LABEL_CHARS = 18
WORD_ROOM = 19

# The entries' labels (CM-2).
HOST = "Host"
SERVICE = "Service"
AUDIO = "Audio"
WAKE_PHRASE = "Wake phrase"
TONES = "Tones"
RECORDING_SESSION = "Recording session"
TRAIN = "Train the model"
CANDIDATE = "Candidate"
LIVE_MONITOR = "Live monitor"
DATASET = "Dataset"
AGENT_EDITOR = "Agent editor"
# The Tool editor (TK-14).
TOOLS = "Tools"
AGENT_ROUTING = "Agent routing"
WORD_LISTS = "Word lists"
REFLEXES = "Reflexes, timing"
DECK = "Deck"
GOOGLE_CLOUD = "Google Cloud"
INFERENCE_SERVER = "Inference server"


@dataclass(frozen=True)
class PanelSpec:
    """One panel of the layout: what it is called, what it is for, what it holds."""

    number: int
    title: str
    purpose: str
    labels: tuple[str, ...]


# The five panels, numbered in the order a fresh install is set up (CM-2).
LAYOUT = (
    PanelSpec(1, "This NUC", "The machine itself", (HOST, SERVICE)),
    PanelSpec(2, "Sound", "Hearing and speaking", (AUDIO, WAKE_PHRASE, TONES)),
    PanelSpec(
        3,
        "Wake word",
        "Your voice, in order",
        (RECORDING_SESSION, TRAIN, CANDIDATE, LIVE_MONITOR, DATASET),
    ),
    PanelSpec(
        4,
        "Agents",
        "Work after the wake",
        (AGENT_EDITOR, TOOLS, AGENT_ROUTING, WORD_LISTS, REFLEXES),
    ),
    PanelSpec(
        5,
        "Connections",
        "Beyond this machine",
        (DECK, GOOGLE_CLOUD, INFERENCE_SERVER),
    ),
)
# Where the panels sit: two rows of three cells; None is the state cell (CM-3).
GRID: tuple[tuple[int | None, ...], ...] = ((1, 2, 3), (4, 5, None))
# Every entry's label, in the layout's order.
LABELS = tuple(label for spec in LAYOUT for label in spec.labels)


def position(label: str) -> tuple[int, int]:
    """The panel number and the row of the entry `label`; KeyError when there is none."""
    for spec in LAYOUT:
        if label in spec.labels:
            return spec.number, spec.labels.index(label)
    raise KeyError(label)


@dataclass(frozen=True)
class Panel:
    """A panel of the board: its number, title, purpose line and entries."""

    number: int
    title: str
    purpose: str
    items: tuple[MenuItem, ...]


class Board:
    """The panels in their grid, with one entry selected.

    The selection is `(panel number, row)`. A board with no panels, or a
    selected panel with no entries, has no current entry.
    """

    def __init__(
        self,
        panels: Sequence[Panel],
        grid: Sequence[Sequence[int | None]] = GRID,
    ) -> None:
        self.grid = tuple(tuple(row) for row in grid)
        self.panels: dict[int, Panel] = {}
        self._set(panels)
        first = next(iter(self.panels), 0)
        self.panel = first
        self.row = 0

    def _set(self, panels: Sequence[Panel]) -> None:
        for panel in panels:
            if len(panel.items) > MAX_ENTRIES:
                raise ValueError(
                    f"panel {panel.number} ({panel.title}) holds {len(panel.items)} "
                    f"entries; a panel holds at most {MAX_ENTRIES}"
                )
        numbers = [panel.number for panel in panels]
        if len(set(numbers)) != len(numbers):
            raise ValueError("two panels have the same number")
        self.panels = {panel.number: panel for panel in panels}

    # --- what is selected -----------------------------------------------------

    @property
    def selection(self) -> tuple[int, int]:
        return (self.panel, self.row)

    @property
    def current(self) -> MenuItem | None:
        """The selected entry; None when the board has none."""
        panel = self.panels.get(self.panel)
        if panel is None or not panel.items:
            return None
        return panel.items[min(self.row, len(panel.items) - 1)]

    def activate(self) -> bool:
        """Run the selected entry's action. False when nothing is selected."""
        item = self.current
        if item is None:
            return False
        item.action()
        return True

    def replace(self, panels: Sequence[Panel]) -> None:
        """Swap in fresh entries (hints follow the state), keeping the position."""
        self._set(panels)
        if self.panel not in self.panels:
            self.panel = next(iter(self.panels), 0)
            self.row = 0
        self._clamp()

    # --- moving ---------------------------------------------------------------

    def up(self) -> None:
        """One entry up; from a panel's first entry, to the last of the panel above."""
        if self.row > 0:
            self.row -= 1
            return
        above = self._neighbour(-1, 0)
        if above is not None:
            self.panel = above
            self.row = self._last(above)

    def down(self) -> None:
        """One entry down; from a panel's last entry, to the first of the panel below."""
        if self.row < self._last(self.panel):
            self.row += 1
            return
        below = self._neighbour(1, 0)
        if below is not None:
            self.panel = below
            self.row = 0

    def left(self) -> None:
        self._beside(-1)

    def right(self) -> None:
        self._beside(1)

    def home(self) -> None:
        self.row = 0

    def end(self) -> None:
        self.row = self._last(self.panel)

    def select_panel(self, number: int) -> bool:
        """Move to the first entry of panel `number`; nothing is run (CM-4)."""
        if number not in self.panels:
            return False
        self.panel = number
        self.row = 0
        return True

    def select_label(self, label: str) -> bool:
        """Select the entry labelled `label`; False when the board has none."""
        for panel in self.panels.values():
            for row, item in enumerate(panel.items):
                if item.label == label:
                    self.panel = panel.number
                    self.row = row
                    return True
        return False

    # --- the grid -------------------------------------------------------------

    def _cell(self) -> tuple[int, int] | None:
        for y, cells in enumerate(self.grid):
            for x, number in enumerate(cells):
                if number == self.panel:
                    return y, x
        return None

    def _neighbour(self, rows: int, cols: int) -> int | None:
        """The panel `rows` down and `cols` right of the selected one, if one is there."""
        cell = self._cell()
        if cell is None:
            return None
        y, x = cell[0] + rows, cell[1] + cols
        if not 0 <= y < len(self.grid) or not 0 <= x < len(self.grid[y]):
            return None
        number = self.grid[y][x]
        # The state cell is not a panel, and neither is one the board lacks.
        return number if number in self.panels else None

    def _beside(self, cols: int) -> None:
        """To the same row of the panel beside, or its last entry when it is shorter."""
        beside = self._neighbour(0, cols)
        if beside is None:
            return
        self.panel = beside
        self._clamp()

    def _last(self, number: int) -> int:
        panel = self.panels.get(number)
        return max(0, len(panel.items) - 1) if panel is not None else 0

    def _clamp(self) -> None:
        self.row = max(0, min(self.row, self._last(self.panel)))


def next_step(nuc_hostname: str, state: State, sessions_complete: bool) -> str | None:
    """The label of the entry that carries the next-step marker; None for none (CM-6)."""
    if not nuc_hostname.strip():
        return HOST
    if state is State.LISTENER_DOWN:
        return SERVICE
    if state is State.RECORDING:
        return RECORDING_SESSION
    if state is State.UNTRAINED:
        return TRAIN if sessions_complete else RECORDING_SESSION
    if state is State.CANDIDATE_READY:
        return CANDIDATE
    # Installed: nothing is next. The *daemon down* state marks nothing either.
    return None


def state_word(label: str, state: State) -> tuple[str, str] | None:
    """The word of state an entry shows beside its label, and its `Theme` role (CM-7)."""
    if label == CANDIDATE and state is State.CANDIDATE_READY:
        return ("ready", "ok")
    if label == SERVICE and state is State.LISTENER_DOWN:
        return ("down", "error")
    return None
