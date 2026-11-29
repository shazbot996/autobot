"""The Face screen: autobot's face, and the agent a command after a wake routes to.

It draws `autobot.tui.face.FaceModel` (FS-2), from top to bottom:

- a header row: `MIC` and the microphone's compact meter at the left
  (FS-4), `FACE` in the middle, and whether the listener's event stream is
  connected at the right;
- the upper band, about a third of the body: the **Summary** panel on the
  left (FS-8) and the **autobot** panel on the right, with the eyes (FS-5)
  and the mouth meter under them (FS-6);
- the detail panel, taking the rest of the body (FS-9), which is a game
  screen (AG-3): see below;
- the ticker of what the listener hears, on the last row (FS-3).

The detail panel's left is the **Skills** panel (FS-16), and its right is
the playing field. While no agent runs, the playing field is titled **Map**
and shows the agent tree (`autobot.agents.tree`) with the protagonist, a
mini-autobot with the face's own eyes, at its centre: the map slides under
him as the session moves (`autobot.tui.tree_game`), the box he is at or
heading for is drawn in the theme's green, and a confirmation's question is
written under the node it is asked at. While an agent runs the playing
field is that agent's running view, titled with its name: the detail it
lays out. The view stays for a little while after the agent ends, or until
the next wake, so that an answer can be read; then the protagonist walks
back to the root.

Mother has a level of her own at the end of the map, where she is the
boss (MO-23): her node and her two edges are drawn in Tier 2's colour.
When she runs, the protagonist walks to her node and the whole screen
then shifts into **Mother mode** (MO-24): her character panel, a circle on
a CRT, green on black, with a ring that follows her speech (MO-25); her
view, a mainframe's printout with her transcript on the left and the
content she shows in the main area (MO-26); the skills panel, since the
wake word, the reflexes and the commands stay on; and autobot's own last
line, in Tier 1's colour. When she ends, the screen is the map again.

The skills panel stays while an agent runs. It lists the configured
reflexes, each marked ` ?` when it asks first, and under `Always` the
Cancel skill, the global action keywords (AG-14); a skill something has
switched off is drawn dim, with an `x` for its mark. Under them is the
reflex heard last (edge control plane spec EC-19): its recognition time,
its open confirmation with the seconds left of its window, and one line
for each row over its EC-16 budget. A barge-in, a cancel and an aside each
set a mark over the protagonist's head, beside their line in the summary.

The app's message line and key bar stay below the frame. Up, Down, PgUp,
PgDn and End scroll an agent's running view, as on the Live monitor; on the
map they do nothing. Tab or Esc returns to the main menu (AG-8).

The screen does no logic of its own: every frame it polls the event stream
on `run/listener.sock` and feeds the model, which moves the ticker and the
eyes and runs the router (`autobot.tui.router`): a wake starts it, it
listens for a command, and the agent the command routes to runs on the
face. Off the NUC the screen still
opens, with the meter and the mouth idle and the ticker reading the socket,
and the microphone and autobot's voice refuse with the usual line (FS-14,
TS-11). All audio stays on this machine (`CN-1`, `CN-2`).
"""

from __future__ import annotations

import curses
import itertools
import math
from collections.abc import Sequence

from autobot.agents import question
from autobot.agents.tree import (
    LEVEL_ROOT,
    Node,
    Picture,
    build_tree,
    layout,
)
from autobot.tui.app import App, View
from autobot.tui.echo import prepare
from autobot.tui.face import MARK_CANCELLED, SKILL_CANCEL, FaceModel, Skill
from autobot.tui.face_meters import Bar
from autobot.tui.face_mother import (
    HEADER,
    NUMBER_WIDTH,
    circle,
    printout,
    transcript_width,
)
from autobot.tui.face_reactions import draw_eyes
from autobot.tui.router import Router
from autobot.tui.tree_game import (
    PHASE_CONFIRMING,
    PHASE_LISTENING,
    PHASE_RUNNING,
    PROTAGONIST_ROWS,
    PROTAGONIST_WIDTH,
    Game,
    Position,
    draw_protagonist,
)
from autobot.tui.ui import Canvas, Rect, fit, wrap

# What `App.require_nuc` names off the NUC.
WHAT = "the face's microphone and voice"
HINT = 'Say the wake phrase, then a command such as "time"'
NAME = "FACE"
CONNECTED = "connected"
DOWN = "down"
DETAIL_EMPTY = "(nothing yet: what the agent is doing appears here)"
# The detail panel's title while it shows the map.
MAP = "Map"
# How long an agent's running view stays after the agent ends, in seconds,
# unless a wake comes first: long enough to read an answer.
LEVEL_LINGER_SECONDS = 20.0
# The skills panel (FS-16): its title, its headings, and its width, a quarter
# of the detail panel's within these bounds.
SKILLS = "Skills"
SKILLS_REFLEXES = "Reflexes"
SKILLS_ALWAYS = "Always"
SKILLS_MIN_WIDTH = 20
SKILLS_MAX_WIDTH = 28
# A disabled skill's mark, and the word its row ends in where it fits.
SKILL_OFF_MARK = "x"
SKILL_OFF = "off"
# What a reflex that asks first has after its phrase (EC-9).
SKILL_ASKS = " ?"
# The last row when even the skills do not all fit.
SKILLS_MORE = "+{count} more"
# The upper band is a third of the body, and never fewer rows than this.
BAND_MIN_ROWS = 6
# The summary panel's share of the upper band's width, in fifths.
SUMMARY_FIFTHS = 3
# The meters' widths, in cells.
MIC_CELLS = 12
MOUTH_CELLS = 9
# Mother mode (MO-24): the left column's width, a third of the screen
# within these bounds, and her character panel's height, two fifths of the
# body within these.
MOTHER_LEFT_MIN = 24
MOTHER_LEFT_MAX = 40
MOTHER_PANEL_MIN_ROWS = 7
MOTHER_PANEL_MAX_ROWS = 15
# How fine the ring's radius follows the mouth: its steps from 0 to 1.
MOTHER_LEVELS = 24
# autobot's own last line, under her view: Tier 1 speaks there.
AUTOBOT_LINE = "AUTOBOT: {text}"


def draw_bar(canvas: Canvas, y: int, x: int, meter: Bar) -> None:
    """A meter at (y, x), in the Audio screen's three bands, with its hold marker."""
    theme = canvas.theme
    glyphs = canvas.glyphs
    canvas.put(y, x, glyphs.empty * meter.width, theme.dim)
    for start, end, attr in (
        (0, meter.warn, theme.meter_low),
        (meter.warn, meter.hot, theme.meter_mid),
        (meter.hot, meter.width, theme.meter_high),
    ):
        filled = min(meter.cells, end) - start
        if filled > 0:
            canvas.put(y, x + start, glyphs.full * filled, attr)
    if meter.hold:
        canvas.put(y, x + meter.hold - 1, glyphs.hold, theme.value)


def skill_row(skill: Skill, bullet: str, width: int) -> str:
    """A skill's row: its mark, its label, ` ?` when it asks first, `off` at the end.

    `off` is there only where the row has room for it.
    """
    mark = SKILL_OFF_MARK if skill.disabled else bullet
    text = f"{mark} {skill.label}{SKILL_ASKS if skill.asks_first else ''}"
    if skill.disabled and len(text) + 1 + len(SKILL_OFF) <= width:
        return text.ljust(width - len(SKILL_OFF)) + SKILL_OFF
    return fit(text, width)


def skills_rows(
    skills: int, status: Sequence[int], height: int
) -> tuple[bool, bool, int, int]:
    """What of the skills panel fits in `height` rows.

    `skills` is how many skills there are, and `status` how many rows each
    status line takes, oldest first. Returns whether the `Reflexes` and the
    `Always` headings are shown, how many skills, and how many of the newest
    status lines, each shown whole. The skills always stay: the `Reflexes`
    heading goes first, then `Always`, then the oldest status lines; when
    even the skills do not all fit, the last row is left for `+N more`.
    """
    height = max(0, height)
    if skills > height:
        return False, False, max(0, height - 1), 0
    spare = height - skills
    shown = 0
    for rows in reversed(status):
        if rows > spare:
            break
        spare -= rows
        shown += 1
    always = spare >= 1
    reflexes = spare >= 2
    return reflexes, always, skills, shown


class FaceScreen(View):
    title = "Face"
    help_lines = (
        "Up, Down       scroll an agent's view (also PgUp, PgDn)",
        "End            follow the agent's view again",
        "Tab            back to the main menu (also Esc)",
        "",
    )

    def __init__(self, app: App) -> None:
        super().__init__(app)
        # Built in `enter`, on the config file as it is when the screen opens.
        self.model: FaceModel
        self.picture: Picture
        self.game: Game
        # The running position of the agent whose view is shown, and when
        # the view goes once the agent has ended; None on the map.
        self._level: Position | None = None
        self._level_until: float | None = None

    # --- opening and closing --------------------------------------------------

    def enter(self) -> None:
        app = self.app
        self.model = FaceModel.from_services(
            app.config, app.services, Router, marker=app.canvas.glyphs.bullet
        )
        # The map: the agent tree as it is configured now, in this terminal's
        # line-drawing characters.
        self.picture = layout(build_tree(app.config), app.canvas.glyphs)
        self.game = Game(self.picture)
        self._level = None
        self._level_until = None
        if not app.require_nuc(WHAT):
            return
        if not self.model.open():
            app.error(f"The microphone did not open: {self.model.mic.error}")
        # Rendered once per visit, so the first wake's reply is quick.
        # Both personas' voices are loaded now, in the background, so that
        # Mother's first sentence never waits for hers (MO-12).
        self.model.voice.preload()
        prepare(self.model.voice)
        question.prepare(self.model.voice)
        # Loaded once per visit, off the frame, so the first sentence that
        # no keyword matches does not wait for the model (IS-17). A model
        # that is missing says so when it is first needed.
        embedder = app.services.embedder
        if embedder is not None:
            app.services.spawn(embedder.load)

    def leave(self) -> None:
        self.model.close()
        self.app.services.events.close()

    def tick(self) -> None:
        events = self.app.services.events
        self.model.feed(events.poll(), connected=events.connected)
        self.model.tick()
        self.follow(self.app.services.clock())

    def follow(self, now: float) -> None:
        """Give the game the session's position, holding an agent's view a while."""
        position = self.model.position
        boss = self.picture.tree.boss
        if position.phase == PHASE_RUNNING:
            self._level = position
            self._level_until = None
        elif self._level is not None:
            if boss is not None and self._level.node == boss.name:
                # Mother has ended: the screen is the map again, at once (MO-24).
                self._level = None
            elif position.phase != PHASE_LISTENING or self.model.mark == MARK_CANCELLED:
                # A wake, or `cancel`, the keyword or the reflex (EC-10): back
                # on the map at once.
                self._level = None
            elif self._level_until is None:
                self._level_until = now + LEVEL_LINGER_SECONDS
            elif now >= self._level_until:
                self._level = None
        self.game.follow(self._level or position, now)

    @property
    def level_view(self) -> bool:
        """Whether the detail panel is an agent's running view, not the map."""
        return self.game.level_view(self.app.services.clock())

    @property
    def mother_mode(self) -> bool:
        """Whether the screen is in Mother mode: she runs, and he has reached her (MO-24)."""
        return self.game.mother_mode(self.app.services.clock())

    def frame_wait(self) -> int:
        # The next frame is drawn when the ticker's next column is due, so it
        # scrolls a column at a time at even intervals.
        return math.ceil(self.model.next_frame() * 1000)

    # --- keys -----------------------------------------------------------------

    def key(self, key: int) -> bool:
        detail = self.model.detail
        scrolls = (
            curses.KEY_UP,
            curses.KEY_DOWN,
            curses.KEY_PPAGE,
            curses.KEY_NPAGE,
            curses.KEY_END,
        )
        if key in scrolls and (not self.level_view or self.mother_mode):
            # The map follows the protagonist, and Mother's view is laid out
            # whole: there is nothing to scroll.
            return True
        if key == curses.KEY_UP:
            detail.up()
        elif key == curses.KEY_DOWN:
            detail.down()
        elif key == curses.KEY_PPAGE:
            detail.page_up()
        elif key == curses.KEY_NPAGE:
            detail.page_down()
        elif key == curses.KEY_END:
            detail.end()
        else:
            return False
        return True

    def hint(self) -> str:
        return self.model.mic.warning or HINT

    def key_bar(self) -> Sequence[tuple[str, str]]:
        return (
            ("F1", "Help"),
            (self.app.canvas.glyphs.up_down, "Scroll"),
            ("Tab", "Menu"),
            ("Esc", "Back"),
            ("F10", "Quit"),
        )

    # --- drawing --------------------------------------------------------------

    def draw(self, canvas: Canvas, rect: Rect) -> None:
        if rect.height < 4 or rect.width < 20:
            return
        self.draw_header(canvas, Rect(rect.y, rect.x, 1, rect.width))
        if self.mother_mode:
            self.draw_mother(canvas, rect)
            self.draw_ticker(canvas, Rect(rect.bottom - 1, rect.x, 1, rect.width))
            return
        body = rect.height - 2
        band = min(body, max(BAND_MIN_ROWS, body // 3))
        summary_width = rect.width * SUMMARY_FIFTHS // 5
        self.draw_summary(canvas, Rect(rect.y + 1, rect.x, band, summary_width))
        self.draw_character(
            canvas,
            Rect(rect.y + 1, rect.x + summary_width, band, rect.width - summary_width),
        )
        detail = body - band
        if detail >= 3:
            self.draw_detail(
                canvas, Rect(rect.y + 1 + band, rect.x, detail, rect.width)
            )
        self.draw_ticker(canvas, Rect(rect.bottom - 1, rect.x, 1, rect.width))

    def draw_header(self, canvas: Canvas, rect: Rect) -> None:
        """`MIC` and its meter, the screen's name, and the listener's connection."""
        theme = canvas.theme
        mic = self.model.mic
        canvas.put_in(rect, 0, 1, "MIC", theme.heading)
        cells = min(MIC_CELLS, max(0, rect.width // 4))
        draw_bar(canvas, rect.y, rect.x + 5, mic.bar(cells))
        name_at = max(0, (rect.width - len(NAME)) // 2)
        reading_at = 5 + cells + 1
        role = {
            "live": theme.value,
            "silent": theme.error,
            "failed": theme.warning,
            "off": theme.dim,
        }[mic.state]
        canvas.put_in(
            rect, 0, reading_at, fit(mic.text, name_at - reading_at - 1), role
        )
        canvas.put_in(rect, 0, name_at, NAME, theme.heading)
        connected = self.app.services.events.connected
        state = CONNECTED if connected else DOWN
        label = "listener: "
        at = rect.width - len(label) - len(state) - 1
        if at > name_at + len(NAME):
            canvas.put_in(rect, 0, at, label, theme.normal)
            canvas.put_in(
                rect,
                0,
                at + len(label),
                state,
                theme.ok if connected else theme.warning,
            )

    def draw_summary(self, canvas: Canvas, rect: Rect) -> None:
        """What the experience says about the session, newest at the bottom."""
        theme = canvas.theme
        inside = canvas.panel(rect, "Summary", title_attr=theme.heading)
        if inside.height <= 0 or inside.width <= 0:
            return
        rows: list[tuple[str, int]] = []
        for line in self.model.summary.lines:
            attr = theme.warning if line.trouble else theme.normal
            rows += [(text, attr) for text in wrap([line.text], inside.width)]
        for row, (text, attr) in enumerate(rows[-inside.height :]):
            canvas.put_in(inside, row, 0, fit(text, inside.width), attr)

    def draw_character(self, canvas: Canvas, rect: Rect) -> None:
        """The eyes, centred, and the mouth meter under them.

        Where the panel has no row to spare under the eyes, the mouth is set
        into the panel's lower edge.
        """
        theme = canvas.theme
        inside = canvas.panel(rect, "autobot", title_attr=theme.heading)
        if inside.height <= 0 or inside.width <= 0:
            return
        eyes = draw_eyes(self.model.pose(), canvas.glyphs)
        left = max(0, (inside.width - len(eyes[0])) // 2)
        top = max(0, (inside.height - len(eyes) - 1) // 2)
        for row, line in enumerate(eyes):
            canvas.put_in(inside, top + row, left, line, theme.value)
        cells = min(MOUTH_CELLS, inside.width)
        mouth_row = top + len(eyes)
        y = inside.y + mouth_row if mouth_row < inside.height else rect.bottom - 1
        x = inside.x + max(0, (inside.width - cells) // 2)
        draw_bar(canvas, y, x, self.model.mouth.bar(cells))

    def draw_detail(self, canvas: Canvas, rect: Rect) -> None:
        """The skills panel, and beside it the map or the running agent's view (FS-16)."""
        now = self.app.services.clock()
        detail = self.model.detail
        skills_width = min(SKILLS_MAX_WIDTH, max(SKILLS_MIN_WIDTH, rect.width // 4))
        self.draw_skills(canvas, Rect(rect.y, rect.x, rect.height, skills_width))
        field = Rect(
            rect.y, rect.x + skills_width, rect.height, rect.width - skills_width
        )
        if self.game.level_view(now):
            self.draw_level(canvas, field, self.game.position.node)
            return
        inside = canvas.panel(field, MAP, title_attr=canvas.theme.heading)
        # An answer is laid out to the panel as it is shown now (AG-4).
        detail.page = max(1, inside.height)
        detail.cols = max(1, inside.width)
        if inside.height > 0 and inside.width > 0:
            self.draw_map(canvas, inside, now)

    def draw_skills(self, canvas: Canvas, rect: Rect) -> None:
        """The skills panel (FS-16): the reflexes, Cancel, and the reflex heard.

        Under `Reflexes` each configured reflex, and under `Always` the
        Cancel skill: a disabled skill dim, with an `x` for its mark, the
        skill of the reflex heard in the accent. Under them the reflex heard
        last (EC-19): its recognition time, its open confirmation with the
        seconds left of its window, and each row over its EC-16 budget, in
        the warning colour.
        """
        theme = canvas.theme
        inside = canvas.panel(rect, SKILLS, title_attr=theme.heading)
        if inside.height <= 0 or inside.width <= 0:
            return
        width = inside.width
        skills = self.model.skills()
        # Each status line of the reflex heard, wrapped to the panel.
        status: list[list[tuple[str, int]]] = []
        for line in self.model.reflex_status():
            attr = theme.warning if line.trouble else theme.accent
            status.append([(text, attr) for text in wrap([line.text], width)])
        reflexes, always, count, shown = skills_rows(
            len(skills), [len(rows) for rows in status], inside.height
        )
        rows: list[tuple[str, int]] = []
        if reflexes:
            rows.append((fit(SKILLS_REFLEXES, width), theme.heading))
        for skill in skills[:count]:
            if always and skill.kind == SKILL_CANCEL:
                rows.append((fit(SKILLS_ALWAYS, width), theme.heading))
            if skill.disabled:
                attr = theme.dim
            elif skill.heard:
                attr = theme.accent
            else:
                attr = theme.normal
            rows.append((skill_row(skill, canvas.glyphs.bullet, width), attr))
        if count < len(skills):
            more = SKILLS_MORE.format(count=len(skills) - count)
            rows.append((fit(more, width), theme.dim))
        for line_rows in status[len(status) - shown :]:
            rows += [(fit(text, width), attr) for text, attr in line_rows]
        for row, (text, attr) in enumerate(rows):
            canvas.put_in(inside, row, 0, text, attr)

    def draw_level(self, canvas: Canvas, rect: Rect, agent: str) -> None:
        """An agent's running view: its lines; a view scrolled back says so in its edge."""
        theme = canvas.theme
        title = agent or MAP
        inside = canvas.panel(rect, title, title_attr=theme.heading)
        detail = self.model.detail
        detail.cols = max(1, inside.width)
        # A barge-in or an aside while the agent runs: its mark in the edge,
        # beside the title, as it stands over the protagonist on the map (EC-19).
        mark = self.model.mark
        if mark:
            text = f" [{mark}] "
            at = len(title) + 5
            if at + len(text) <= rect.width - 2:
                canvas.put_in(rect, 0, at, text, theme.warning)
        lines = detail.shown(inside.height)
        if not lines:
            canvas.put_in(inside, 0, 0, fit(DETAIL_EMPTY, inside.width), theme.dim)
            return
        for row, line in enumerate(lines):
            canvas.put_in(inside, row, 0, fit(line, inside.width), theme.normal)
        if detail.scroll:
            note = f" scrolled back {detail.scroll} lines: End follows "
            at = rect.width - len(note) - 2
            if at > len(title) + 4:
                canvas.put_in(rect, 0, at, note, theme.warning)

    def draw_map(self, canvas: Canvas, inside: Rect, now: float) -> None:
        """The agent tree, slid so that the protagonist's cell is the panel's centre."""
        theme = canvas.theme
        picture = self.picture
        game = self.game
        top, left = game.offset(now, inside.height, inside.width)

        def put(map_row: int, map_col: int, text: str, attr: int) -> None:
            """Write `text`, which starts at a cell of the map, clipped to the panel."""
            row, col = map_row - top, map_col - left
            if not 0 <= row < inside.height:
                return
            if col < 0:
                text, col = text[-col:], 0
            canvas.put_in(inside, row, col, text[: max(0, inside.width - col)], attr)

        for map_row, text in enumerate(picture.rows):
            put(map_row, 0, text, theme.normal)
        # Mother, the boss at the end of the map, and the edges that reach
        # her, in Tier 2's colour (MO-11, MO-23).
        boss = picture.tree.boss
        if boss is not None:
            box = picture.boxes[boss]
            for map_row in range(box.y, box.bottom):
                put(
                    map_row,
                    box.x,
                    picture.rows[map_row][box.x : box.right],
                    theme.tier2,
                )
            for map_row, map_col in picture.boss_lines:
                put(map_row, map_col, picture.rows[map_row][map_col], theme.tier2)
            for edge in picture.tree.edges_to(boss):
                map_row, map_col = picture.labels[edge]
                put(map_row, map_col, edge.label, theme.tier2)
        position = game.position
        # The box he is at, or heading for, in the theme's green (AG-3).
        node = self.target(position)
        if node is not None:
            box = picture.boxes[node]
            for map_row in range(box.y, box.bottom):
                put(map_row, box.x, picture.rows[map_row][box.x : box.right], theme.ok)
        # The tier of the cascade that decided, on the edge into the box (IS-17).
        mark = game.tier_mark()
        if mark and node is not None:
            put(picture.boxes[node].y - 1, picture.boxes[node].x, mark, theme.accent)
        # A confirmation's question, under the node it is asked at (AG-13).
        if position.phase == PHASE_CONFIRMING and node is not None and position.node:
            question = self.app.config.agent(position.node).confirm_entry_question
            text = fit(question, inside.width)
            row = picture.boxes[node].bottom - top
            if 0 <= row < inside.height:
                canvas.put_in(
                    inside,
                    row,
                    max(0, (inside.width - len(text)) // 2),
                    text,
                    theme.warning,
                )
        # The protagonist stands over the centre cell, on top of the box.
        eyes = draw_protagonist(self.model.pose(), canvas.glyphs)
        centre_row, centre_col = inside.height // 2, inside.width // 2
        for offset, line in enumerate(eyes):
            row = centre_row - 1 - PROTAGONIST_ROWS + offset
            if 0 <= row < inside.height:
                canvas.put_in(
                    inside,
                    row,
                    max(0, centre_col - PROTAGONIST_WIDTH // 2),
                    line,
                    theme.value,
                )
        # A barge-in, a cancel or an aside: its mark over his head (EC-19).
        mark = self.model.mark
        row = centre_row - 2 - PROTAGONIST_ROWS
        if mark and 0 <= row < inside.height:
            text = fit(f"[{mark}]", inside.width)
            canvas.put_in(
                inside, row, max(0, centre_col - len(text) // 2), text, theme.warning
            )

    # --- Mother mode (MO-24) -----------------------------------------------------

    def draw_mother(self, canvas: Canvas, rect: Rect) -> None:
        """The whole screen as Mother's: her character, her view, and what stays autobot's.

        Left, her character panel over the skills panel; right, her
        printout; under them autobot's own last line. The header above
        and the ticker below are drawn by `draw`.
        """
        body = Rect(rect.y + 1, rect.x, rect.height - 2, rect.width)
        if body.height < 3:
            return
        # The last row of the body is autobot's line.
        area = Rect(body.y, body.x, body.height - 1, body.width)
        left = min(MOTHER_LEFT_MAX, max(MOTHER_LEFT_MIN, area.width // 3))
        left = min(left, area.width // 2)
        panel_rows = min(
            MOTHER_PANEL_MAX_ROWS, max(MOTHER_PANEL_MIN_ROWS, area.height * 2 // 5)
        )
        panel_rows = min(panel_rows, area.height)
        self.draw_mother_character(canvas, Rect(area.y, area.x, panel_rows, left))
        skills = area.height - panel_rows
        if skills >= 3:
            self.draw_skills(canvas, Rect(area.y + panel_rows, area.x, skills, left))
        self.draw_printout(
            canvas, Rect(area.y, area.x + left + 1, area.height, area.width - left - 1)
        )
        self.draw_autobot_line(canvas, Rect(body.bottom - 1, body.x, 1, body.width))

    def draw_mother_character(self, canvas: Canvas, rect: Rect) -> None:
        """Her character panel: the CRT, green on black, the only panel drawn so (MO-25)."""
        theme = canvas.theme
        if rect.height < 3 or rect.width < 5:
            return
        canvas.fill(rect, theme.crt)
        inside = canvas.panel(
            rect, HEADER, attr=theme.crt, title_attr=theme.crt | curses.A_BOLD
        )
        if inside.height <= 0 or inside.width <= 0:
            return
        # The ring follows her speech, as the mouth meter follows every voice (FS-6).
        level = self.model.mouth.bar(MOTHER_LEVELS).cells / MOTHER_LEVELS
        raster = circle(inside.height, inside.width, level, canvas.glyphs)
        for row, (text, dim) in enumerate(zip(raster.rows, raster.dim, strict=True)):
            # Every other row is a scan line: the same green, not bright.
            attr = theme.crt if dim else theme.crt | curses.A_BOLD
            canvas.put_in(inside, row, 0, text, attr)

    def draw_printout(self, canvas: Canvas, rect: Rect) -> None:
        """Her view: the printout, with her transcript left and her content right (MO-26)."""
        if rect.height <= 0 or rect.width <= 0:
            return
        face = self.model.context
        detail = self.model.detail
        # Her content is laid out to the main area as it is shown now (AG-4).
        main = rect.width - transcript_width(rect.width) - 3 - NUMBER_WIDTH
        detail.cols = max(1, main)
        detail.page = max(1, rect.height)
        content = list(face.content)
        status = [line for line in detail.lines if line not in content]
        rows = printout(
            face.narrative,
            content,
            rect.height,
            rect.width,
            status=status,
            job=max(1, len(face.narrative)),
            time=face.seams.wall_clock().strftime("%H:%M:%S"),
        )
        for row, text in enumerate(rows):
            canvas.put_in(rect, row, 0, text, canvas.theme.normal)

    def draw_autobot_line(self, canvas: Canvas, rect: Rect) -> None:
        """autobot's own last line, in Tier 1's colour: control stays his (MO-16).

        A barge-in, a cancel or an aside puts its mark at the row's end.
        """
        theme = canvas.theme
        lines = self.model.summary.lines
        if lines:
            last = lines[-1]
            attr = theme.warning if last.trouble else theme.tier1
            text = AUTOBOT_LINE.format(text=last.text)
            canvas.put_in(rect, 0, 1, fit(text, rect.width - 2), attr)
        mark = self.model.mark
        if mark:
            text = f"[{mark}]"
            at = rect.width - len(text) - 1
            if at > 0:
                canvas.put_in(rect, 0, at, text, theme.warning)

    def target(self, position: Position) -> Node | None:
        """The node the protagonist is at or heading for; None between the levels."""
        tree = self.picture.tree
        if position.level == LEVEL_ROOT or position.phase == PHASE_LISTENING:
            return tree.root
        if position.node:
            try:
                return tree.node(position.node)
            except KeyError:
                return None
        return None

    def draw_ticker(self, canvas: Canvas, rect: Rect) -> None:
        """What the listener hears, with the popped wake phrase in `theme.wake`."""
        theme = canvas.theme
        ticker = self.model.ticker
        cells = ticker.view(rect.width - 2)
        if ticker.down:
            text = "".join(cell.char for cell in cells)
            canvas.put_in(rect, 0, 1, text, theme.warning)
            return
        column = 1
        for wake, group in itertools.groupby(cells, key=lambda cell: cell.wake):
            text = "".join(cell.char for cell in group)
            canvas.put_in(rect, 0, column, text, theme.wake if wake else theme.normal)
            column += len(text)
