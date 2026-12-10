"""The Reflexes and timing screen: the session's timing, Mother's timing, and the reflexes.

The `[session]` table of `config/autobot.toml` (`autobot.config.SessionConfig`)
holds the timing every session shares (edge control plane spec EC-9):
`idle_seconds`, how long the session waits for a command after the wake
before it ends. This screen edits it, and every change is written to the
config file through `autobot.tui.config_edit`, keeping the file's comments
(TS-10). There is no confirmation window: autobot never asks first.

Under it is **Mother's timing**, the `[timing]` table
(`autobot.config.TimingConfig`, TT-3, TT-18), grouped by the mode each
setting belongs to: first the standing listening mode she starts every turn
in, which Enter turns between quick and composing (the "long question" and
"short question" reflexes change the same thing by voice until the daemon
restarts); then quick mode's settings (the quick pause, whether her `caught`
tone plays, the semantic check and its wait); then composing mode's (the
prompt's silence and count); then what both share (the budget for her first
word). Each entry's hint names its mode and the value it ships with, and an
entry that has been changed shows the default beside its value, so that the
owner can see which timings exist and where each stands. A number is typed
and held to the loader's bounds; a switch is turned by Enter and written as
`true` or `false`.

It also lists the `[[reflexes]]` entries, each phrase with its action, in
two columns where the panel is wide enough. Each acts at once. They are
shown, not edited: an entry is changed in the config file by hand.

The reading of a typed number does no drawing.
"""

from __future__ import annotations

from functools import partial

from autobot.config import (
    COMPOSE_PROMPTS_MAX,
    LISTENING_MODE_COMPOSING,
    LISTENING_MODE_QUICK,
    SESSION_SECONDS_MAX,
    TIMING_SECONDS_MAX,
    TURN_QUIET_SECONDS_MAX,
    ReflexConfig,
    TimingConfig,
)
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change
from autobot.tui.menu import MenuItem
from autobot.tui.ui import Canvas, Rect, fit

TABLE = "session"
TIMING_TABLE = "timing"
# Each timing: its key in the `[session]` table, its menu label, and the
# prompt's line saying what it is.
TIMINGS: tuple[tuple[str, str, str], ...] = (
    (
        "idle_seconds",
        "Command wait",
        "Seconds the session waits for a command after the wake:",
    ),
)
HINTS = {
    "idle_seconds": "How long the session listens for a command before it ends; "
    "Enter changes it",
}
# The defaults every `[timing]` entry is measured against.
DEFAULTS = TimingConfig()
# The mode each entry belongs to, as its hint says it.
GROUP_QUICK = "Quick mode"
GROUP_COMPOSING = "Composing mode"
GROUP_BOTH = "Both modes"
# Mother's timing (TT-18): each key of `[timing]` that is a number of
# seconds, its menu label, its prompt, its mode, its hint, and the most it
# may be.
MOTHER_SECONDS: tuple[tuple[str, str, str, str, str, float], ...] = (
    (
        "turn_quiet_seconds",
        "Quick pause",
        "Seconds of silence before Mother takes your turn:",
        GROUP_QUICK,
        "the silence that ends a turn in quick mode; Enter changes it",
        TURN_QUIET_SECONDS_MAX,
    ),
    (
        "first_word_budget_seconds",
        "First word budget",
        "Seconds Mother has for her first spoken word:",
        GROUP_BOTH,
        "a turn over this budget is one line on the face; Enter changes it",
        TIMING_SECONDS_MAX,
    ),
    (
        "endpoint_check_seconds",
        "Semantic check wait",
        "Seconds Mother waits for the home model's yes or no:",
        GROUP_QUICK,
        "how long the semantic check may take; Enter changes it",
        TIMING_SECONDS_MAX,
    ),
    (
        "compose_prompt_seconds",
        "Composing prompt after",
        'Seconds of silence before Mother asks "More?" while composing:',
        GROUP_COMPOSING,
        'the silence before "More?" while she composes; Enter changes it',
        TIMING_SECONDS_MAX,
    ),
)
# Her switches: the key, the menu label, its mode and the hint.
MOTHER_SWITCHES: tuple[tuple[str, str, str, str], ...] = (
    (
        "quick_caught_tone",
        "Caught tone in quick mode",
        GROUP_QUICK,
        "her caught tone for each stretch in quick mode; Enter turns it",
    ),
    (
        "endpoint_check",
        "Semantic check",
        GROUP_QUICK,
        "ask the home model whether a turn reads as finished; Enter turns it",
    ),
)
PROMPTS_KEY = "compose_prompts"
PROMPTS_LABEL = "Composing prompts"
PROMPTS_HINT = (
    'how many times she asks "More?" before she waits quietly; Enter changes it'
)
# The standing listening mode (TT-1): Enter turns it, as the "long question"
# and "short question" reflexes do by voice.
MODE_KEY = "listening_mode"
MODE_LABEL = "Listening mode"
MODE_HINT = (
    "Mother starts every turn in this mode; Enter turns it. "
    '"long question" and "short question" change it by voice until a restart'
)
NO_REFLEXES = "(no reflexes are configured)"
# The panel's rows: the heading line, then the eleven reflexes of EC-8 and
# TT-8 in two columns of six. In a terminal of the minimum size the panel
# is one row short, and the heading gives way to the sixth row.
PANEL_ROWS = 7
# The panel's mode lines, shown above the reflexes when the terminal has
# the rows for them: each mode and its settings, as they stand.
MODE_LINES_ROWS = 3
# The narrowest column a reflex's line is shown in, beside another.
COLUMN_WIDTH = 30


def parse_seconds(text: str, most: float = SESSION_SECONDS_MAX) -> float:
    """The seconds the owner typed. Raises `ValueError` with a one-line reason."""
    try:
        value = float(text.strip())
    except ValueError:
        raise ValueError("type a number of seconds, for example 5") from None
    if not 0.0 < value <= most:
        raise ValueError(f"the seconds must be above 0 and at most {most:g}")
    return round(value, 2)


def parse_prompts(text: str) -> int:
    """How many prompts the owner typed. Raises `ValueError` with a one-line reason."""
    try:
        value = int(text.strip())
    except ValueError:
        raise ValueError("type a whole number, for example 3") from None
    if not 1 <= value <= COMPOSE_PROMPTS_MAX:
        raise ValueError(f"the prompts must be from 1 to {COMPOSE_PROMPTS_MAX}")
    return value


def switch_word(on: bool) -> str:
    """A switch as the menu says it."""
    return "on" if on else "off"


def reflex_line(reflex: ReflexConfig) -> str:
    """One reflex in one line: its phrase and its action."""
    return f'"{reflex.phrase}" -> {reflex.action}'


def shown(value: object) -> str:
    """A `[timing]` value as the screen says it: `0.9 s`, `on`, `3`, `quick`."""
    if isinstance(value, bool):
        return switch_word(value)
    if isinstance(value, float):
        return f"{value:g} s"
    return str(value)


def label_for(timing: TimingConfig, key: str, label: str) -> str:
    """The menu label of `key`: its value, and the default when it differs."""
    value = getattr(timing, key)
    text = f"{label}: {shown(value)}"
    default = getattr(DEFAULTS, key)
    if value != default:
        text += f" (default {shown(default)})"
    return text


def hint_for(key: str, group: str, hint: str) -> str:
    """The hint of `key`: its mode, what it does, and what it ships as."""
    return f"{group}: {hint}; default {shown(getattr(DEFAULTS, key))}"


def mode_lines(timing: TimingConfig) -> list[str]:
    """Each mode and its settings as they stand, one line per mode."""
    check = shown(timing.endpoint_check)
    if timing.endpoint_check:
        check += f", {shown(timing.endpoint_check_seconds)} wait"
    return [
        (
            f"Standing mode: {timing.listening_mode}. Both: first word budget "
            f"{shown(timing.first_word_budget_seconds)}."
        ),
        (
            f"Quick: pause {shown(timing.turn_quiet_seconds)}, caught tone "
            f"{shown(timing.quick_caught_tone)}, semantic check {check}."
        ),
        (
            f'Composing: "More?" after {shown(timing.compose_prompt_seconds)}, '
            f"{timing.compose_prompts} times, then she waits."
        ),
    ]


class ReflexesScreen(MenuView):
    title = "Reflexes and timing"
    facts_title = "The session's timings"
    panel_rows = PANEL_ROWS

    # --- actions ------------------------------------------------------------

    def edit_timing(self, key: str, label: str, question: str) -> None:
        def complaint(text: str) -> str | None:
            try:
                parse_seconds(text)
            except ValueError as error:
                return str(error)
            return None

        current: float = getattr(self.app.config.session, key)
        typed = self.app.prompt(label, question, f"{current:g}", complaint)
        if typed is not None:
            self.app.save(Change(TABLE, key, parse_seconds(typed)))

    def edit_mother_seconds(
        self, key: str, label: str, question: str, most: float
    ) -> None:
        def complaint(text: str) -> str | None:
            try:
                parse_seconds(text, most)
            except ValueError as error:
                return str(error)
            return None

        current: float = getattr(self.app.config.timing, key)
        typed = self.app.prompt(label, question, f"{current:g}", complaint)
        if typed is not None:
            self.app.save(Change(TIMING_TABLE, key, parse_seconds(typed, most)))

    def edit_prompts(self) -> None:
        def complaint(text: str) -> str | None:
            try:
                parse_prompts(text)
            except ValueError as error:
                return str(error)
            return None

        typed = self.app.prompt(
            PROMPTS_LABEL,
            'How many times Mother asks "More?" before she waits quietly:',
            str(self.app.config.timing.compose_prompts),
            complaint,
        )
        if typed is not None:
            self.app.save(Change(TIMING_TABLE, PROMPTS_KEY, parse_prompts(typed)))

    def turn(self, key: str) -> None:
        """Turn a switch of Mother's timing: written as `true` or `false`."""
        self.app.save(
            Change(TIMING_TABLE, key, not getattr(self.app.config.timing, key))
        )

    def turn_mode(self) -> None:
        """Turn the standing listening mode: quick to composing, or back."""
        quick = self.app.config.timing.listening_mode == LISTENING_MODE_QUICK
        mode = LISTENING_MODE_COMPOSING if quick else LISTENING_MODE_QUICK
        self.app.save(Change(TIMING_TABLE, MODE_KEY, mode))

    # --- drawing ------------------------------------------------------------

    def facts(self) -> list[tuple[str, str, str]]:
        # None: the menu and the ten reflexes take the smallest terminal
        # whole, and each entry's hint says what it is.
        return []

    def items(self) -> list[MenuItem]:
        session = self.app.config.session
        timing = self.app.config.timing
        items = [
            MenuItem(
                f"{label}: {getattr(session, key):g} s",
                partial(self.edit_timing, key, label, question),
                HINTS[key],
            )
            for key, label, question in TIMINGS
        ]
        # Mother's timing: the standing mode, then each mode's settings.
        seconds = {
            key: MenuItem(
                label_for(timing, key, label),
                partial(self.edit_mother_seconds, key, label, question, most),
                hint_for(key, group, hint),
            )
            for key, label, question, group, hint, most in MOTHER_SECONDS
        }
        switches = {
            key: MenuItem(
                label_for(timing, key, label),
                partial(self.turn, key),
                hint_for(key, group, hint),
            )
            for key, label, group, hint in MOTHER_SWITCHES
        }
        items += [
            MenuItem(
                label_for(timing, MODE_KEY, MODE_LABEL), self.turn_mode, MODE_HINT
            ),
            seconds["turn_quiet_seconds"],
            switches["quick_caught_tone"],
            switches["endpoint_check"],
            seconds["endpoint_check_seconds"],
            seconds["compose_prompt_seconds"],
            MenuItem(
                label_for(timing, PROMPTS_KEY, PROMPTS_LABEL),
                self.edit_prompts,
                hint_for(PROMPTS_KEY, GROUP_COMPOSING, PROMPTS_HINT),
            ),
            seconds["first_word_budget_seconds"],
        ]
        items.append(MenuItem("Back", self.app.pop, "Return to the main menu"))
        return items

    def draw_panel(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = rect.width - 2
        config = self.app.config
        lines = [reflex_line(reflex) for reflex in config.reflexes] or [NO_REFLEXES]
        # Two columns once one will not hold them all, where each has room.
        wide = width >= 2 * COLUMN_WIDTH
        needed = -(-len(lines) // 2) if wide and len(lines) > rect.height - 1 else 0
        top = 0
        if rect.height >= PANEL_ROWS + MODE_LINES_ROWS:
            # Room to spare: each mode and its settings, above the reflexes.
            for top, line in enumerate(mode_lines(config.timing)):
                canvas.put_in(rect, top, 1, fit(line, width), theme.dim)
            top += 1
        if rect.height - top > needed:
            phrase = config.wake_phrases[0].phrase
            heading = f'Say "{phrase}", then one of these, with nothing else:'
            canvas.put_in(rect, top, 1, fit(heading, width), theme.normal)
            top += 1
        rect = Rect(rect.y + top, rect.x, rect.height - top, rect.width)
        rows = max(1, rect.height)
        columns = 2 if len(lines) > rows and wide else 1
        column = max(1, width // columns)
        per = rows if columns == 1 else max(rows, -(-len(lines) // columns))
        for index, text in enumerate(lines):
            col, row = divmod(index, per)
            if col >= columns or row >= rows:
                continue
            canvas.put_in(rect, row, 1 + col * column, fit(text, column - 1), theme.dim)
