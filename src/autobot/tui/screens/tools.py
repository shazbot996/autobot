"""The Tool editor: the catalogue as a list, and one tool's view (TK-14).

`ToolsScreen` lists the tool catalogue, the `[[tools]]` tables of
`config/autobot.toml` and the defaults of the tools the file does not define:
each tool's name, its skill and the agents that carry it. Enter opens the
selected tool's `ToolView`.

`ToolView` shows one tool: what its code does and what it reaches, as text,
which agents carry it, then its catalogue entry as a list of fields
(`autobot.tui.tool_edit`). Enter on the description or on a setting changes
it in a prompt, and the change is written at once: to the tool's `[[tools]]`
table, or, for a setting its skill shares, to that skill's `[[skills]]`
table. The name, the parameters and the skill are shown and not edited,
because the tool's code reads them.

The last row is the try. Enter asks for each parameter in turn, and refuses
a value that is not of the parameter's type, is not one of its values, or is
empty where one is required, before anything runs. The tool then runs as
Mother's call would, against the real store and as the service account, on
a thread (`Services.spawn`) behind a busy box, since a list in the bucket is
a request to Cloud Storage. The result, or the one line `error: <reason>`,
stays on the screen under the try.
"""

from __future__ import annotations

import curses
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass

from autobot.agents.tools.registry import ToolError
from autobot.config import ConfigError, ParameterConfig
from autobot.tui import tool_edit
from autobot.tui.app import KEYS_ENTER, App, View
from autobot.tui.config_edit import ConfigEditError
from autobot.tui.runner import CANCELLED
from autobot.tui.tool_edit import TEXT, TOGGLE, Field, Tried
from autobot.tui.ui import Canvas, Rect, fit

# The rows under the list that say what the selected tool is.
INFO_ROWS = 5
# The columns of the list: the tool's name, then its skill.
NAME_WIDTH = 16
SKILL_WIDTH = 10
# The column the fields' values start at, after the pointer and the label.
LABEL_WIDTH = 25
TRY_LABEL = "Try it"
TRY_HINT = "Enter asks for each argument, then runs the tool as Mother would"
NO_TOOLS = "The [[tools]] catalogue holds no tool"


class ToolsScreen(View):
    title = "Tools"
    help_lines = (
        "Up, Down       move between the tools of the catalogue",
        "Home, End      the first and the last tool",
        "Enter          open the selected tool: edit it, or try it",
        "",
        "The catalogue is the [[tools]] tables of config/autobot.toml.",
        "An agent's tools are chosen in the Agent editor.",
    )

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.cursor = 0
        self.top = 0

    def lines(self) -> list[tool_edit.Line]:
        lines = tool_edit.lines(self.app.config)
        self.cursor = max(0, min(self.cursor, len(lines) - 1))
        return lines

    # --- keys ---------------------------------------------------------------

    def key(self, key: int) -> bool:
        lines = self.lines()
        count = max(1, len(lines))
        if key in (curses.KEY_UP, ord("k")):
            self.cursor = (self.cursor - 1) % count
        elif key in (curses.KEY_DOWN, ord("j")):
            self.cursor = (self.cursor + 1) % count
        elif key == curses.KEY_HOME:
            self.cursor = 0
        elif key == curses.KEY_END:
            self.cursor = count - 1
        elif key in KEYS_ENTER:
            if lines:
                self.app.push(ToolView(self.app, lines[self.cursor].name))
            else:
                self.app.error(NO_TOOLS)
        else:
            return False
        return True

    # --- drawing ------------------------------------------------------------

    def draw(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        lines = self.lines()
        head = f"   {'Tool':<{NAME_WIDTH}} {'Skill':<{SKILL_WIDTH}} Agents"
        canvas.put_in(rect, 0, 1, fit(head, rect.width - 2), theme.heading)
        if not lines:
            canvas.put_in(rect, 2, 2, fit(NO_TOOLS, rect.width - 3), theme.dim)
            return
        info = INFO_ROWS if rect.height > INFO_ROWS + 2 else 0
        body = Rect(rect.y + 1, rect.x, max(1, rect.height - 1 - info), rect.width)
        if self.cursor < self.top:
            self.top = self.cursor
        elif self.cursor >= self.top + body.height:
            self.top = self.cursor - body.height + 1
        self.top = max(0, min(self.top, len(lines) - body.height))
        for offset, line in enumerate(lines[self.top : self.top + body.height]):
            chosen = self.top + offset == self.cursor
            pointer = canvas.glyphs.pointer if chosen else " "
            text = (
                f" {pointer} {line.name:<{NAME_WIDTH}} {line.skill:<{SKILL_WIDTH}} "
                f"{line.carried}"
            )
            canvas.put_in(
                body,
                offset,
                1,
                fit(text, body.width - 2).ljust(body.width - 2),
                theme.selected if chosen else theme.normal,
            )
        if info:
            self.draw_info(
                canvas,
                Rect(rect.y + rect.height - info, rect.x, info, rect.width),
                lines[self.cursor],
            )

    def draw_info(self, canvas: Canvas, rect: Rect, line: tool_edit.Line) -> None:
        """What the selected tool is: who carries it, and its description."""
        theme = canvas.theme
        width = rect.width - 2
        canvas.rule(rect, 0, theme.frame)
        head = f"{line.name}: {line.carried}"
        canvas.put_in(rect, 1, 1, fit(head, width), theme.heading)
        folded = textwrap.wrap(line.description, width) or ["(no description)"]
        for offset, text in enumerate(folded[: INFO_ROWS - 2]):
            canvas.put_in(rect, 2 + offset, 1, fit(text, width), theme.normal)

    def hint(self) -> str:
        lines = self.lines()
        if not lines:
            return NO_TOOLS
        return f"Enter opens {lines[self.cursor].name}: edit it, or try it"

    def key_bar(self) -> Sequence[tuple[str, str]]:
        return (
            ("F1", "Help"),
            (self.app.canvas.glyphs.up_down, "Tool"),
            ("Enter", "Open"),
            ("Esc", "Back"),
        )


@dataclass(frozen=True)
class Row:
    """One row of the tool view's body."""

    text: str = ""
    role: str = "normal"
    # The index of the field the row is, the fields' count for the try, or -1.
    field: int = -1
    # Whether the row is the note under a field: drawn at the values' column.
    note: bool = False


class ToolView(View):
    help_lines = (
        "Up, Down       move between the fields, and the try",
        "Enter          change the field; on the try, type each",
        "               argument and run the tool",
        "",
        "Every change is written to config/autobot.toml at once.",
        "A try runs against the real store, as Mother's call would.",
        "Parameters are part of the tool's code: shown, not edited.",
    )

    def __init__(self, app: App, name: str) -> None:
        super().__init__(app)
        self.name = name
        self.title = f"Tools: {name}"
        self.cursor = 0
        self.top = 0
        self.fields: list[Field] = []
        # What was typed for each parameter in the last try, and what it came to.
        self.typed: dict[str, str] = {}
        self.call = ""
        self.tried: Tried | None = None
        self.refresh()

    def refresh(self) -> None:
        """Read the fields again from the configuration."""
        try:
            self.fields = tool_edit.fields(self.app.config, self.name)
        except KeyError:
            # The catalogue no longer holds the tool: only the try's row is left.
            self.fields = []
        self.cursor = min(self.cursor, len(self.fields))

    @property
    def on_try(self) -> bool:
        return self.cursor == len(self.fields)

    # --- changing a field -----------------------------------------------------

    def save(self, field: Field, text: str = "") -> bool:
        """Write the field at once; say why in one line when it cannot be."""
        app = self.app
        try:
            app.config = tool_edit.save(app.services.store, field, text)
        except (ConfigError, ConfigEditError) as error:
            app.error(f"Not saved: {error}")
            return False
        finally:
            self.refresh()
        app.say("Saved: " + tool_edit.describe(field, field.typed(text)), "ok")
        return True

    def activate(self) -> None:
        """Enter on the selected row."""
        self.refresh()
        app = self.app
        if self.on_try:
            self.try_it()
            return
        field = self.fields[self.cursor]
        if field.kind == TEXT:
            typed = app.prompt(
                f"{self.name}: {field.label}",
                f"{field.where} of {field.owner}:",
                field.text,
                field.complaint,
            )
            if typed is not None and field.typed(typed) != field.value:
                self.save(field, typed)
        elif field.kind == TOGGLE:
            self.save(field)
        else:
            app.say(f"{field.label}: {field.hint}")

    # --- the try --------------------------------------------------------------

    def ask(self, parameter: ParameterConfig) -> str | None:
        """What the owner types for one parameter; None when he cancels."""
        need = "required" if parameter.required else "may be left empty"
        values = ", ".join(str(value) for value in parameter.values)
        kind = f"{parameter.type}: {values}" if values else parameter.type
        return self.app.prompt(
            f"Try {self.name}",
            f"{parameter.name} ({kind}; {need}):",
            self.typed.get(parameter.name, ""),
            lambda text: tool_edit.typed_complaint(parameter, text),
        )

    def try_it(self) -> None:
        """Ask for each argument, check them all, then run the tool off the frame."""
        app = self.app
        services = app.services
        config = app.config
        try:
            entry = config.tool(self.name)
        except KeyError:
            app.error(f"{self.name} is no longer in the [[tools]] catalogue")
            return
        for parameter in entry.parameters:
            typed = self.ask(parameter)
            if typed is None:
                app.say("Cancelled: nothing ran")
                return
            self.typed[parameter.name] = typed
        asked = {parameter.name for parameter in entry.parameters}
        typed_now = {name: text for name, text in self.typed.items() if name in asked}
        try:
            arguments = tool_edit.typed_arguments(entry, typed_now)
        except ToolError as error:
            # Refused before anything ran.
            self.show(self.name, Tried(False, tool_edit.failure_line(error), ran=False))
            return
        name = self.name
        context = services.tool_context(config)
        task = services.spawn(
            lambda: tool_edit.run_tool(config, context, name, arguments)
        )
        result = app.wait(f"Trying {name}", task)
        call = tool_edit.call_text(name, arguments)
        if result.returncode == CANCELLED:
            app.say("Not waited for: the call was already on its way")
        elif result.ok:
            self.show(call, Tried(True, str(task.value)))
        else:
            self.show(call, Tried(False, tool_edit.failure_line(result.summary())))

    def show(self, call: str, tried: Tried) -> None:
        """Keep what a try came to on the screen, and say it in the message bar."""
        self.call = call
        self.tried = tried
        if tried.ok:
            self.app.say(f"{call}: {tried.text}", "ok")
        elif tried.ran:
            self.app.error(f"{call}: {tried.text}")
        else:
            self.app.error(f"Nothing ran: {tried.text}")

    # --- keys ---------------------------------------------------------------

    def key(self, key: int) -> bool:
        count = len(self.fields) + 1
        if key in (curses.KEY_UP, ord("k")):
            self.cursor = (self.cursor - 1) % count
        elif key in (curses.KEY_DOWN, ord("j")):
            self.cursor = (self.cursor + 1) % count
        elif key == curses.KEY_HOME:
            self.cursor = 0
        elif key == curses.KEY_END:
            self.cursor = count - 1
        elif key in KEYS_ENTER:
            self.activate()
        else:
            return False
        return True

    # --- drawing ------------------------------------------------------------

    def rows(self, width: int) -> list[Row]:
        """The body: what the code does, who carries it, the fields, the try."""
        fold = max(8, width - 4)
        rows = [Row(line) for line in textwrap.wrap(tool_edit.about(self.name), fold)]
        rows += [
            Row(),
            Row(tool_edit.carried_line(self.app.config, self.name), "value"),
            Row(),
            Row("Its catalogue entry: Enter changes a field", "heading"),
        ]
        for index, field in enumerate(self.fields):
            rows.append(Row(field=index))
            if field.note:
                rows.append(Row(field.note, "dim", index, note=True))
        rows += [
            Row(),
            Row("A try: the tool runs as Mother's call would", "heading"),
            Row(field=len(self.fields)),
        ]
        tried = self.tried
        if tried is not None:
            rows.append(Row(self.call, "dim"))
            role = "ok" if tried.ok else "error"
            rows += [Row(line, role) for line in textwrap.wrap(tried.text, fold)]
        return rows

    def draw(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        rows = self.rows(rect.width)
        body = Rect(rect.y + 1, rect.x, max(1, rect.height - 1), rect.width)
        # Scroll so that the selected row, and what stands under it, are shown:
        # a field's note, or what the last try came to.
        mine = [index for index, row in enumerate(rows) if row.field == self.cursor]
        last = len(rows) - 1 if self.on_try else mine[-1]
        if self.cursor == 0:
            self.top = 0
        elif mine[0] < self.top:
            self.top = mine[0]
        elif last >= self.top + body.height:
            self.top = min(mine[0], last - body.height + 1)
        self.top = max(0, min(self.top, len(rows) - body.height))

        head = f" The {self.name} tool: what its code does"
        canvas.put_in(rect, 0, 0, fit(head, rect.width), theme.heading)
        if len(rows) > body.height:
            end = min(len(rows), self.top + body.height)
            shown = f"rows {self.top + 1}-{end} of {len(rows)}"
            canvas.put_in(
                rect,
                0,
                max(len(head) + 1, rect.width - len(shown) - 1),
                shown,
                theme.dim,
            )
        value_at = LABEL_WIDTH + 5
        for offset, row in enumerate(rows[self.top : self.top + body.height]):
            if row.note:
                canvas.put_in(
                    body,
                    offset,
                    value_at,
                    fit(row.text, rect.width - value_at - 1),
                    theme.dim,
                )
            elif row.field >= 0:
                self.draw_field(canvas, body, offset, row.field)
            else:
                canvas.put_in(
                    body,
                    offset,
                    2,
                    fit(row.text, rect.width - 3),
                    getattr(theme, row.role),
                )

    def draw_field(self, canvas: Canvas, body: Rect, offset: int, index: int) -> None:
        theme = canvas.theme
        chosen = index == self.cursor
        pointer = canvas.glyphs.pointer if chosen else " "
        if index == len(self.fields):
            label, shown, editable = TRY_LABEL, self.try_text(), True
        else:
            field = self.fields[index]
            label, shown, editable = field.label, field.shown, field.editable
        head = f" {pointer} {label:<{LABEL_WIDTH}} "
        value = fit(shown, body.width - len(head) - 2)
        if chosen:
            canvas.put_in(
                body, offset, 1, f"{head}{value} ".ljust(body.width - 2), theme.selected
            )
            return
        canvas.put_in(body, offset, 1, head, theme.normal)
        canvas.put_in(
            body, offset, 1 + len(head), value, theme.value if editable else theme.dim
        )

    def try_text(self) -> str:
        """The try's row: the tool's name and the parameters it asks for."""
        try:
            entry = self.app.config.tool(self.name)
        except KeyError:
            return "(not in the catalogue)"
        names = ", ".join(parameter.name for parameter in entry.parameters)
        return f"{self.name}({names})"

    def hint(self) -> str:
        return TRY_HINT if self.on_try else self.fields[self.cursor].hint

    def key_bar(self) -> Sequence[tuple[str, str]]:
        return (
            ("F1", "Help"),
            (self.app.canvas.glyphs.up_down, "Field"),
            ("Enter", "Try" if self.on_try else "Change"),
            ("Esc", "Tools"),
        )
