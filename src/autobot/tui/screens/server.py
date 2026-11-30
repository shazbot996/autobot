"""The Inference server screen: what Mother is and where Mother lives. Read-only.

The **Inference server** entry of the configuration board's Connections
panel opens it (CM-2). It shows two things the interface already holds: the
line of the watcher that asks the server's `/health` (IS-23,
`autobot.tui.server_state`), and the address the `[server]` table of
`config/autobot.toml` names. It changes nothing and has no keys of its own:
Esc returns to the board.

This is a placeholder. What the screen shows beyond these two lines is for
the GPU inference server's spec to say.
"""

from __future__ import annotations

from autobot.tui.app import View
from autobot.tui.server_state import LINE_ROLES, describe
from autobot.tui.ui import Canvas, Rect, fit, wrap

TITLE = "Inference server"
WHAT = (
    "Mother is the inference server: the owner's GPU machine in the house, "
    "which this NUC asks for the larger models' work."
)
OFF_NOTE = "[server] enabled is false: this NUC does not look for the server."
MORE = (
    "This screen only shows. The server is run on its own machine with its "
    "make targets, and configured in the [server] table of the config file."
)


class ServerScreen(View):
    title = TITLE
    help_lines = ("Esc            back to the configuration board", "")

    def lines(self, width: int) -> list[tuple[str, str]]:
        """The screen's rows, each with its `Theme` role, folded to `width`."""
        app = self.app
        watch = app.server
        server = app.config.server
        rows: list[tuple[str, str]] = [(line, "normal") for line in wrap([WHAT], width)]
        rows.append(("", "normal"))
        rows += [
            (line, LINE_ROLES[watch.state]) for line in wrap([describe(watch)], width)
        ]
        rows.append((f"address: {server.url}", "value"))
        rows.append((f"hostname: {server.hostname}", "value"))
        if not server.enabled:
            rows.append((OFF_NOTE, "warning"))
        rows.append(("", "normal"))
        rows += [(line, "dim") for line in wrap([MORE], width)]
        return rows

    def draw(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = max(8, rect.width - 4)
        for row, (text, role) in enumerate(self.lines(width)):
            canvas.put_in(rect, row + 1, 2, fit(text, width), getattr(theme, role))

    def hint(self) -> str:
        return "What Mother is and where Mother lives; Esc returns to the board"
