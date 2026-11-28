"""The Reflexes and timing screen: the session's two timings, and the reflexes.

The `[session]` table of `config/autobot.toml` (`autobot.config.SessionConfig`)
holds the two timings every session shares (edge control plane spec EC-9):
`confirm_seconds`, how long every confirmation waits for its yes or its no,
counted from when its question has been spoken, and `idle_seconds`, how long
the session waits for a command after the wake before it ends. The router's,
an agent's and a reflex's confirmations all wait the one `confirm_seconds`.
This screen edits both, and every change is written to the config file
through `autobot.tui.config_edit`, keeping the file's comments (TS-10).

It also lists the `[[reflexes]]` entries, each phrase with its action and
whether it asks first. They are shown, not edited: an entry is changed in
the config file by hand.

The reading of a typed number does no drawing.
"""

from __future__ import annotations

from functools import partial

from autobot.config import SESSION_SECONDS_MAX, ReflexConfig
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change
from autobot.tui.menu import MenuItem
from autobot.tui.ui import Canvas, Rect, fit

TABLE = "session"
# Each timing: its key in the `[session]` table, its menu label, and the
# prompt's line saying what it is.
TIMINGS: tuple[tuple[str, str, str], ...] = (
    (
        "confirm_seconds",
        "Confirmation window",
        "Seconds a confirmation waits for yes or no, after its question:",
    ),
    (
        "idle_seconds",
        "Command wait",
        "Seconds the session waits for a command after the wake:",
    ),
)
HINTS = {
    "confirm_seconds": "How long every confirmation waits for its answer; "
    "Enter changes it",
    "idle_seconds": "How long the session listens for a command before it ends; "
    "Enter changes it",
}
NO_REFLEXES = "(no reflexes are configured)"
# The panel's rows: the heading line, then one row for each of the five
# reflexes of EC-8.
PANEL_ROWS = 6


def parse_seconds(text: str) -> float:
    """The seconds the owner typed. Raises `ValueError` with a one-line reason."""
    try:
        value = float(text.strip())
    except ValueError:
        raise ValueError("type a number of seconds, for example 5") from None
    if not 0.0 < value <= SESSION_SECONDS_MAX:
        raise ValueError(
            f"the seconds must be above 0 and at most {SESSION_SECONDS_MAX:g}"
        )
    return round(value, 2)


def reflex_line(reflex: ReflexConfig) -> str:
    """One reflex in one line: its phrase, its action, and whether it asks first."""
    asks = (
        f'asks "{reflex.confirm_question}" first' if reflex.confirm else "acts at once"
    )
    return f'"{reflex.phrase}" -> {reflex.action}, {asks}'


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

    # --- drawing ------------------------------------------------------------

    def facts(self) -> list[tuple[str, str, str]]:
        return [
            ("Confirmations", "the router's, an agent's and a reflex's", "value"),
            ("Counted from", "when the question has been spoken", "value"),
            ("Reflexes", "shown here; edited in the config file", "value"),
        ]

    def items(self) -> list[MenuItem]:
        session = self.app.config.session
        items = [
            MenuItem(
                f"{label}: {getattr(session, key):g} s",
                partial(self.edit_timing, key, label, question),
                HINTS[key],
            )
            for key, label, question in TIMINGS
        ]
        items.append(MenuItem("Back", self.app.pop, "Return to the main menu"))
        return items

    def draw_panel(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = rect.width - 2
        config = self.app.config
        phrase = config.wake_phrases[0].phrase
        lines = [(f'Say "{phrase}", then one of these, with nothing else:', "normal")]
        lines.extend((reflex_line(reflex), "dim") for reflex in config.reflexes)
        if not config.reflexes:
            lines.append((NO_REFLEXES, "dim"))
        for row, (text, role) in enumerate(lines[: rect.height]):
            canvas.put_in(rect, row, 1, fit(text, width), getattr(theme, role))
