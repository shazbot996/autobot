"""The configuration board: the main menu, as five panels in a grid (CM-1 to CM-10).

`make launch` opens on this screen, in configuration mode (AG-8). Its frame
is titled **Configuration**. The screens of the interface are grouped into
five framed panels, numbered in the order a fresh install is set up, in a
grid of two rows of three cells (CM-2, CM-3):

    1 This NUC      2 Sound         3 Wake word
    4 Agents        5 Connections   State

Each panel has its number and title set into its frame, a dim line saying
what the group is for, and its entries, one a row. The sixth cell is the
state cell: where the wake-word listener stands (`autobot.tui.state`, TS-2),
what the voice dataset holds, whether a session is complete, which is when
the first training run is offered, and the inference server's line (IS-23).
It holds no entry. What the cell has to cut, F1 shows in full.

One entry is selected: its row is highlighted, its panel's frame is drawn in
the theme's heading colour, in bold, and its hint is in the message bar (CM-5). All
four arrows move the selection in two dimensions without wrapping, the
digits 1 to 5 select a panel, and Enter opens the entry's screen (CM-4);
the model that moves it is `autobot.tui.board`, which does no drawing. A
bullet in the gutter beside one entry marks the next step of the setup
(CM-6), and the board opens on it. Candidate shows *ready* and Service
shows *down* beside their labels when that is so (CM-7).

When the terminal has the rows to spare, the block-letter banner and what
the config file says are drawn above the grid; otherwise they are left out,
and F1 lists the facts.
"""

from __future__ import annotations

import curses
import textwrap
from collections.abc import Sequence

from autobot.tui import board
from autobot.tui.app import KEYS_ENTER, App, View
from autobot.tui.board import LAYOUT, Board, Panel, next_step, state_word
from autobot.tui.menu import MenuItem
from autobot.tui.screens.audio import AudioScreen
from autobot.tui.screens.candidate import CandidateScreen
from autobot.tui.screens.dataset import DatasetScreen, minutes_text
from autobot.tui.screens.deck import DeckScreen
from autobot.tui.screens.gcp import GcpScreen
from autobot.tui.screens.host import HostScreen
from autobot.tui.screens.monitor import open_monitor
from autobot.tui.screens.reflexes import ReflexesScreen
from autobot.tui.screens.routing import RoutingScreen
from autobot.tui.screens.server import ServerScreen
from autobot.tui.screens.service import ServiceScreen
from autobot.tui.screens.session import open_session
from autobot.tui.screens.tones import TonesScreen
from autobot.tui.screens.wake_phrase import TrainScreen, WakePhraseScreen
from autobot.tui.server_state import LINE_ROLES as SERVER_LINE_ROLES
from autobot.tui.server_state import describe as server_describe
from autobot.tui.server_state import summary as server_summary
from autobot.tui.session import complete_speakers
from autobot.tui.state import (
    BADGE_ROLES,
    State,
    down_reason,
    explain,
    leftover_model,
)
from autobot.tui.ui import Canvas, Rect, fit, fit_left, wrap
from autobot.wakeword.data import phrase_table
from autobot.wakeword.dataset import (
    LABEL_AMBIENT,
    LABEL_NEGATIVE,
    LABEL_POSITIVE,
    DatasetError,
    LabelCount,
)

# "autobot" in block letters, two rows high; `BANNER_PLAIN` where the terminal
# cannot draw them (ASCII mode).
BANNER = (
    "▄▀█ █ █ ▀█▀ █▀█ █▄▄ █▀█ ▀█▀",
    "█▀█ █▄█  █  █▄█ █▄█ █▄█  █ ",
)
BANNER_PLAIN = ("", "a u t o b o t")
TAGLINE = "configuration"
# The header above the grid, drawn when the terminal has the rows: the banner
# box on the left, what the config file says on the right.
HEADER_ROWS = 5
BANNER_WIDTH = 34
# The grid's cells across, and the rows of a panel besides its entries: its
# frame's two edges and its purpose line.
GRID_COLUMNS = 3
PANEL_EXTRA_ROWS = 3
# The state cell's title.
STATE_TITLE = "State"
# How often the dataset line is counted again while the board is on top.
STATS_SECONDS = 10.0

TRAINING_NOT_YET = "Training is offered once a session is complete"
# The training line where the whole sentence does not fit the state cell.
NO_SESSION_YET = "No session complete"
SESSION_COMPLETE = "A session is complete"
# What the board's own keys are, for F1 (each line at most 60 characters).
BOARD_HELP_LINES = (
    "Up, Down, Left, Right   move between entries and panels",
    "h, j, k, l     move as Left, Down, Up and Right do",
    "Home, End      the first and last entry of the panel",
    "1 to 5         go to that panel; nothing is opened",
    "Enter          open the selected entry's screen",
    "Tab            open the face",
)
MARKER_HELP = "{bullet} beside an entry marks the next step of the setup"
NO_MARKER_HELP = "No entry is marked: nothing is next"


def dataset_line(counts: dict[str, LabelCount]) -> str:
    return (
        f"Dataset: {counts[LABEL_POSITIVE].clips} positives, "
        f"{counts[LABEL_NEGATIVE].clips} negatives, "
        f"{minutes_text(counts[LABEL_AMBIENT].minutes)} min ambient"
    )


def open_agent_editor(app: App) -> None:
    """Open the Agent editor's tree; its module is loaded when it is first opened."""
    from autobot.tui.screens.agent_editor import AgentTreeScreen

    app.push(AgentTreeScreen(app))


def open_tools(app: App) -> None:
    """Open the Tool editor's list; its module is loaded when it is first opened."""
    from autobot.tui.screens.tools import ToolsScreen

    app.push(ToolsScreen(app))


def open_word_lists(app: App) -> None:
    from autobot.tui.screens.agent_words import WordListsScreen

    app.push(WordListsScreen(app))


class MainMenu(View):
    """The configuration board. `App.switch_mode` knows it by this class."""

    title = "Configuration"
    # The board has its own keys: the single-column menu's are not listed.
    menu_keys = False

    def enter(self) -> None:
        self.counts: dict[str, LabelCount] | None = None
        self.complete: list[str] = []
        self.dataset_error = ""
        # `App.changes` when the board was last on top, to see it come back.
        self.seen = -1
        self.stats_at = 0.0
        self.refresh_stats()
        self.board = Board(self.panels())
        # Until the first key the selection follows the next-step marker: the
        # listener's state arrives a poll after the board opens (CM-6).
        self.touched = False
        self.follow_marker()

    def tick(self) -> None:
        app = self.app
        back_on_top = self.seen != app.changes
        self.seen = app.changes
        # Whether the listener runs: asked when the board is entered or comes
        # back on top, and every ten seconds while it stays there.
        app.poll_listener(now=back_on_top)
        if back_on_top or app.services.clock() - self.stats_at >= STATS_SECONDS:
            self.refresh_stats()
        if not self.touched:
            self.follow_marker()

    def refresh_stats(self) -> None:
        """Count the dataset again; the manifest is small, the answer is kept."""
        services = self.app.services
        phrase = self.app.config.wake_phrases[0].phrase
        self.stats_at = services.clock()
        try:
            self.counts = services.dataset.counts(phrase)
            self.complete = complete_speakers(
                services.dataset,
                phrase,
                services.build_script(phrase, phrase_table(phrase)),
            )
            self.dataset_error = ""
        except DatasetError as error:
            self.counts = None
            self.complete = []
            self.dataset_error = str(error)

    # --- the board's contents -------------------------------------------------

    def entries(self) -> dict[str, MenuItem]:
        """Every entry of the board by its label: what it opens, and its hint."""
        app = self.app
        # The *candidate ready* state links to the screen that decides on it.
        ready = app.state() is State.CANDIDATE_READY
        items = (
            MenuItem(
                board.HOST,
                lambda: app.push(HostScreen(app)),
                "Name this machine as the NUC",
            ),
            MenuItem(
                board.SERVICE,
                lambda: app.push(ServiceScreen(app)),
                "Install, enable, start and stop the listener's systemd unit",
            ),
            MenuItem(
                board.AUDIO,
                lambda: app.push(AudioScreen(app)),
                "Pick the microphone and speaker, watch the level, record a test clip",
            ),
            MenuItem(
                board.WAKE_PHRASE,
                lambda: app.push(WakePhraseScreen(app)),
                "Threshold, detector kind, model file, the acknowledgement",
            ),
            MenuItem(
                board.TONES,
                lambda: app.push(TonesScreen(app)),
                "The sound and the two notes autobot plays for open, close and heard",
            ),
            MenuItem(
                board.RECORDING_SESSION,
                lambda: open_session(app),
                "Record your voice, one prompt at a time; leave and resume any time",
            ),
            MenuItem(
                board.TRAIN,
                lambda: app.push(TrainScreen(app)),
                "Trains on the dataset; the run writes a candidate and installs nothing",
            ),
            MenuItem(
                board.CANDIDATE,
                lambda: app.push(CandidateScreen(app)),
                "A trained model awaits your decision: compare it, install it"
                if ready
                else "Compare the candidate with the installed model; install or revert",
            ),
            MenuItem(
                board.LIVE_MONITOR,
                lambda: open_monitor(app),
                "Watch the listener's scores; mark detections right, wrong or missed",
            ),
            MenuItem(
                board.DATASET,
                lambda: app.push(DatasetScreen(app)),
                "The recorded clips: play, delete, export one as a test fixture",
            ),
            MenuItem(
                board.AGENT_EDITOR,
                lambda: open_agent_editor(app),
                "The agents on their tree: walk it with the arrows, Enter edits one",
            ),
            MenuItem(
                board.TOOLS,
                lambda: open_tools(app),
                "The tools an agent's model may call: edit one, or try it",
            ),
            MenuItem(
                board.AGENT_ROUTING,
                lambda: app.push(RoutingScreen(app)),
                "The rules that hand a command after the wake to an agent",
            ),
            MenuItem(
                board.WORD_LISTS,
                lambda: open_word_lists(app),
                "The global action keywords and the home words",
            ),
            MenuItem(
                board.REFLEXES,
                lambda: app.push(ReflexesScreen(app)),
                "The command wait, and the reflexes",
            ),
            MenuItem(
                board.DECK,
                lambda: app.push(DeckScreen(app)),
                "Run the daemon; approve and label the household's devices",
            ),
            MenuItem(
                board.GOOGLE_CLOUD,
                lambda: app.push(GcpScreen(app)),
                "Connect autobot to Google Cloud as its own service account, "
                "one step at a time",
            ),
            MenuItem(
                board.INFERENCE_SERVER,
                lambda: app.push(ServerScreen(app)),
                "What Mother is and where Mother lives",
            ),
        )
        return {item.label: item for item in items}

    def panels(self) -> list[Panel]:
        """The five panels of CM-2, each entry of the layout with its action and hint."""
        entries = self.entries()
        return [
            Panel(
                spec.number,
                spec.title,
                spec.purpose,
                tuple(entries[label] for label in spec.labels),
            )
            for spec in LAYOUT
        ]

    # --- the next step ----------------------------------------------------------

    def marked(self) -> str | None:
        """The label of the entry that carries the next-step marker, if any (CM-6)."""
        return next_step(
            self.app.config.host.nuc_hostname, self.app.state(), bool(self.complete)
        )

    def follow_marker(self) -> None:
        """Select the marked entry, or Recording session when nothing is marked."""
        self.board.select_label(self.marked() or board.RECORDING_SESSION)

    # --- keys -------------------------------------------------------------------

    def key(self, key: int) -> bool:
        # From the first key on, the selection is the owner's alone.
        self.touched = True
        self.board.replace(self.panels())
        moves = {
            curses.KEY_UP: self.board.up,
            ord("k"): self.board.up,
            curses.KEY_DOWN: self.board.down,
            ord("j"): self.board.down,
            curses.KEY_LEFT: self.board.left,
            ord("h"): self.board.left,
            curses.KEY_RIGHT: self.board.right,
            ord("l"): self.board.right,
            curses.KEY_HOME: self.board.home,
            curses.KEY_END: self.board.end,
        }
        if key in moves:
            moves[key]()
        elif key in KEYS_ENTER:
            self.board.activate()
        elif ord("1") <= key <= ord("9"):
            # A digit goes to that panel and opens nothing; there are five.
            self.board.select_panel(key - ord("0"))
        else:
            # Tab, T, F1, F10, q and Esc are the application's.
            return False
        return True

    def hint(self) -> str:
        item = self.board.current
        return item.hint if item else ""

    def key_bar(self) -> Sequence[tuple[str, str]]:
        # Tab opens the face: run mode (AG-8). Esc and q quit here, as F10 does.
        return (
            ("F1", "Help"),
            (self.app.canvas.glyphs.arrows, "Move"),
            ("Enter", "Open"),
            ("Tab", "Face"),
            ("F10", "Quit"),
        )

    @property
    def help_lines(self) -> Sequence[str]:  # type: ignore[override]
        """The board's keys, the marker, the config facts and the state cell in full."""
        marked = self.marked()
        bullet = self.app.canvas.glyphs.bullet
        lines = [
            *BOARD_HELP_LINES,
            "",
            MARKER_HELP.format(bullet=bullet) if marked else NO_MARKER_HELP,
        ]
        if marked:
            lines.append(f"Next: {marked}")
        lines.append("")
        lines += wrap([f"{label}: {value}" for label, value in self.facts()], 60)
        lines.append("")
        lines += wrap([text for text, _role in self.state_texts()], 60)
        return [*lines, ""]

    # --- what the config file and the state say -----------------------------------

    def facts(self) -> list[tuple[str, str]]:
        """What the config file says: the five facts of the header (CM-3)."""
        config = self.app.config
        services = self.app.services
        phrase = config.wake_phrases[0]
        nuc = config.host.nuc_hostname
        here = nuc.lower() == services.hostname.lower()
        return [
            ("NUC", f"{nuc or '(not set)'}{' (this machine)' if nuc and here else ''}"),
            ("Audio", f"{config.audio.input_device} / {config.audio.output_device}"),
            ("Phrase", f"{phrase.phrase!r}, {phrase.kind}, {phrase.threshold:g}"),
            ("Theme", self.app.canvas.theme.name or "no colours"),
            ("Config", str(services.store.path)),
        ]

    def state_sentence(self) -> str:
        """The state's sentence, whole (TS-2)."""
        services = self.app.services
        leftover = leftover_model(self.app.config, services.models_root)
        shown = None
        if leftover is not None:
            try:
                shown = str(leftover.relative_to(services.models_root))
            except ValueError:
                shown = str(leftover)
        state = self.app.state()
        reason = down_reason(services.repo) if state is State.LISTENER_DOWN else ""
        return explain(state, shown, reason)

    def dataset_text(self) -> tuple[str, str]:
        if self.counts is not None:
            return dataset_line(self.counts), "normal"
        return f"Dataset: {self.dataset_error}", "warning"

    def training_line(self) -> tuple[str, str]:
        if not self.complete:
            return TRAINING_NOT_YET, "dim"
        names = ", ".join(self.complete)
        return f"A session is complete ({names}): Train the model is next", "ok"

    def state_texts(self) -> list[tuple[str, str]]:
        """The state cell's texts in full, each with its `Theme` role, for F1 (CM-3)."""
        state = self.app.state()
        watch = self.app.server
        return [
            (f"State: {state.value}: {self.state_sentence()}", "normal"),
            self.dataset_text(),
            self.training_line(),
            (server_describe(watch), SERVER_LINE_ROLES[watch.state]),
        ]

    # --- drawing ----------------------------------------------------------------

    def grid_rows(self) -> list[int]:
        """How tall each row of the grid is: as tall as its tallest panel (CM-3)."""
        heights = []
        for cells in self.board.grid:
            entries = [
                len(self.board.panels[number].items)
                for number in cells
                if number in self.board.panels
            ]
            heights.append(max(entries, default=0) + PANEL_EXTRA_ROWS)
        return heights

    def draw(self, canvas: Canvas, rect: Rect) -> None:
        self.board.replace(self.panels())
        heights = self.grid_rows()
        top = rect.y
        # The banner and the facts, when there are rows to spare for them.
        if rect.height >= sum(heights) + HEADER_ROWS + 2:
            self.draw_header(canvas, Rect(rect.y, rect.x, HEADER_ROWS, rect.width))
            top += HEADER_ROWS + 1
        # Three columns share the width; the remainder goes to the last.
        width = rect.width // GRID_COLUMNS
        marked = self.marked()
        for cells, height in zip(self.board.grid, heights, strict=True):
            if top + height > rect.bottom:
                break
            for column, number in enumerate(cells):
                x = rect.x + column * width
                last = column == len(cells) - 1
                cell = Rect(top, x, height, rect.right - x if last else width)
                if number is None:
                    self.draw_state(canvas, cell)
                elif number in self.board.panels:
                    self.draw_panel(canvas, cell, self.board.panels[number], marked)
            top += height

    def draw_panel(
        self, canvas: Canvas, rect: Rect, panel: Panel, marked: str | None
    ) -> None:
        """One panel: its number and title in the frame, its purpose, its entries."""
        theme = canvas.theme
        selected = self.board.panel == panel.number
        # The panel that holds the selection is drawn in the heading colour (CM-5).
        # Bold as well: in a palette whose heading and panel roles share an
        # ink, the frame still stands out.
        frame = theme.heading | curses.A_BOLD if selected else theme.panel
        inside = canvas.panel(
            rect, f"{panel.number} {panel.title}", attr=frame, title_attr=frame
        )
        if inside.height <= 0 or inside.width <= 0:
            return
        # The purpose line may use the gutter at its right too: at the minimum
        # width that is what the longest of them, twenty characters, needs.
        canvas.put(inside.y, inside.x, fit(panel.purpose, inside.width + 1), theme.dim)
        state = self.app.state()
        for index, item in enumerate(panel.items):
            row = 1 + index
            chosen = selected and index == self.board.row
            attr = theme.selected if chosen else theme.normal
            if chosen:
                canvas.put_in(inside, row, 0, " " * inside.width, attr)
            canvas.put_in(inside, row, 0, fit(item.label, inside.width), attr)
            word = state_word(item.label, state)
            if word is not None:
                text, role = word
                at = inside.width - len(text)
                if at > len(item.label):
                    canvas.put_in(inside, row, at, text, getattr(theme, role))
            if item.label == marked:
                # In the gutter between the frame and the label (CM-6).
                canvas.put(inside.y + row, inside.x - 1, canvas.glyphs.bullet, theme.ok)

    def draw_state(self, canvas: Canvas, rect: Rect) -> None:
        """The state cell: the badge, the sentence, the dataset, the training, the server."""
        theme = canvas.theme
        inside = canvas.panel(rect, STATE_TITLE)
        if inside.height <= 0 or inside.width <= 0:
            return
        width = inside.width
        state = self.app.state()
        canvas.put_in(
            inside,
            0,
            0,
            fit(f" {state.value.upper()} ", width),
            getattr(theme, BADGE_ROLES[state]),
        )
        # The three lines under the sentence keep the last rows; the sentence
        # is folded into what is left between them and the badge.
        dataset, dataset_role = self.dataset_text()
        if self.counts is not None and len(dataset) > width:
            counts = self.counts
            dataset = (
                f"Data {counts[LABEL_POSITIVE].clips}+ {counts[LABEL_NEGATIVE].clips}- "
                f"{minutes_text(counts[LABEL_AMBIENT].minutes)}m"
            )
        training, training_role = self.training_line()
        if len(training) > width:
            training = SESSION_COMPLETE if self.complete else NO_SESSION_YET
        watch = self.app.server
        tail = [
            (dataset, dataset_role),
            (training, training_role),
            (f"Server {server_summary(watch)}", SERVER_LINE_ROLES[watch.state]),
        ]
        room = max(0, inside.height - 1 - len(tail))
        sentence = textwrap.wrap(self.state_sentence(), max(8, width))[:room]
        if len(sentence) == room and room:
            # The last row of the sentence says so when more was cut.
            whole = textwrap.wrap(self.state_sentence(), max(8, width))
            if len(whole) > room:
                sentence[-1] = fit(sentence[-1] + " " + whole[room], width)
        row = 1
        for line in sentence:
            canvas.put_in(inside, row, 0, fit(line, width), theme.normal)
            row += 1
        for text, role in tail:
            if row >= inside.height:
                break
            canvas.put_in(inside, row, 0, fit(text, width), getattr(theme, role))
            row += 1

    def draw_header(self, canvas: Canvas, rect: Rect) -> None:
        """The framed banner on the left, and what the config file says on the right."""
        theme = canvas.theme
        banner = min(BANNER_WIDTH, rect.width)
        inside = canvas.panel(Rect(rect.y, rect.x, HEADER_ROWS, banner))
        letters = BANNER if canvas.glyphs.block_art else BANNER_PLAIN
        for row, line in enumerate(letters):
            canvas.put_in(
                inside, row, max(0, (inside.width - len(line)) // 2), line, theme.banner
            )
        canvas.put_in(
            inside,
            len(letters),
            max(0, (inside.width - len(TAGLINE)) // 2),
            TAGLINE,
            theme.accent,
        )
        facts = Rect(rect.y, rect.x + banner, HEADER_ROWS, rect.width - banner)
        if facts.width < 20:
            return
        for row, (label, value) in enumerate(self.facts()[:HEADER_ROWS]):
            shown = fit_left(value, facts.width - 11) if label == "Config" else value
            canvas.put_in(facts, row, 2, label, theme.dim)
            canvas.put_in(facts, row, 10, fit(shown, facts.width - 11), theme.dim)
