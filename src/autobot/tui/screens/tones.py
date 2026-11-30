"""The Tones screen: the sound and the two notes autobot plays for his own steps.

The `[tones]` table of `config/autobot.toml` (`autobot.config.TonesConfig`)
holds what autobot plays where he used to speak (`autobot.tones`). Each
step of a session is a verb, and every verb is the same two notes in its
own order: `open` (the wake) plays A then B, `close` (a session ends) B
then A, and `heard` (a command is handed on, or a reflex acts) A alone. The
sound is the timbre all of them are played in, one of ten, like a ring
tone: changing it changes every verb and keeps the notes.

This screen picks the sound, each note and the volume, and plays each verb
once on the output device through `python -m autobot.listener.ack`, which
runs on the NUC only. Every change is written to the config file through
`autobot.tui.config_edit`, keeping the file's comments (TS-10).

The reading of a typed volume and the lines it shows do no drawing.
"""

from __future__ import annotations

from functools import partial

from autobot.config import TonesConfig
from autobot.tones import (
    PICKABLE_NOTES,
    SOUNDS,
    VERB_CLOSE,
    VERB_HEARD,
    VERB_OPEN,
    VERB_USES,
    VERBS,
    sequence,
)
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change
from autobot.tui.menu import MenuItem
from autobot.tui.runner import LISTENER_ACK_MODULE, listener_ack_argv
from autobot.tui.ui import Canvas, Rect, fit

TABLE = "tones"
# The notes' places in the pair, as the screen names them.
NOTE_NAMES = ("A", "B")
# The panel's rows: one line for each verb, and the line under them.
PANEL_ROWS = len(VERBS) + 1


def parse_volume(text: str) -> float:
    """The volume the owner typed. Raises `ValueError` with a one-line reason."""
    try:
        value = float(text.strip())
    except ValueError:
        raise ValueError(
            "type a number above 0 and at most 1, for example 0.3"
        ) from None
    if not 0.0 < value <= 1.0:
        raise ValueError("the volume is above 0 and at most 1")
    return round(value, 2)


def tone_line(tones: TonesConfig, verb: str) -> str:
    """One verb as it plays: `open: E5 A5 on blip`."""
    return f"{verb}: {' '.join(sequence(verb, tones.notes))} on {tones.sound}"


def open_tone(tones: TonesConfig) -> str:
    """The acknowledgement as the Wake phrase screen names it: the open tone."""
    return (
        f"the open tone, {' '.join(sequence(VERB_OPEN, tones.notes))} on {tones.sound}"
    )


class TonesScreen(MenuView):
    title = "Tones"
    facts_title = "What each tone is for"
    panel_rows = PANEL_ROWS

    # --- actions ------------------------------------------------------------

    def pick_sound(self) -> None:
        names = list(SOUNDS)
        current = self.app.config.tones.sound
        chosen = self.app.pick(
            "Sound",
            [SOUNDS[name].label for name in names],
            names.index(current) if current in names else 0,
            "Every tone is played in this sound.",
        )
        if chosen is not None and names[chosen] != current:
            self.app.save(Change(TABLE, "sound", names[chosen]))

    def pick_note(self, place: int) -> None:
        notes = list(self.app.config.tones.notes)
        options = list(PICKABLE_NOTES)
        if notes[place] not in options:
            options.insert(0, notes[place])
        chosen = self.app.pick(
            f"Note {NOTE_NAMES[place]}",
            options,
            options.index(notes[place]),
            "open plays A then B; close B then A; heard A alone.",
        )
        if chosen is None or options[chosen] == notes[place]:
            return
        notes[place] = options[chosen]
        self.app.save(Change(TABLE, "notes", notes))

    def edit_volume(self) -> None:
        def complaint(text: str) -> str | None:
            try:
                parse_volume(text)
            except ValueError as error:
                return str(error)
            return None

        current = self.app.config.tones.volume
        typed = self.app.prompt(
            "Volume",
            "The loudest sample, above 0 and at most 1:",
            f"{current:g}",
            complaint,
        )
        if typed is not None:
            self.app.save(Change(TABLE, "volume", parse_volume(typed)))

    def play(self, verb: str) -> None:
        app = self.app
        if not app.services.module_available(LISTENER_ACK_MODULE):
            app.error(
                f"The tones are not built yet ({LISTENER_ACK_MODULE} is missing)."
            )
            return
        result = app.run_command(f"Playing the {verb} tone", listener_ack_argv(verb))
        if result.ok:
            app.say(f"Played {tone_line(app.config.tones, verb)}.", "ok")
        else:
            app.report_failure("Tone failed", result)

    # --- drawing ------------------------------------------------------------

    def facts(self) -> list[tuple[str, str, str]]:
        return [(verb, VERB_USES[verb], "value") for verb in VERBS]

    def items(self) -> list[MenuItem]:
        tones = self.app.config.tones
        items = [
            MenuItem(
                f"Sound: {tones.sound}",
                self.pick_sound,
                "The sound every tone is played in, one of ten; Enter picks it",
            ),
            *(
                MenuItem(
                    f"Note {name}: {tones.notes[place]}",
                    partial(self.pick_note, place),
                    f"Note {name} of the pair; Enter picks it",
                )
                for place, name in enumerate(NOTE_NAMES)
            ),
            MenuItem(
                f"Volume: {tones.volume:g}",
                self.edit_volume,
                "The loudest sample, as a share of full scale; Enter changes it",
            ),
        ]
        items += [
            MenuItem(
                f"Play {verb} ({' '.join(sequence(verb, NOTE_NAMES))})",
                partial(self.play, verb),
                f"Plays the {verb} tone once on the output device (NUC only)",
            )
            for verb in (VERB_OPEN, VERB_CLOSE, VERB_HEARD)
        ]
        items.append(MenuItem("Back", self.app.pop, "Return to the main menu"))
        return items

    def draw_panel(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = rect.width - 2
        tones = self.app.config.tones
        lines = [(tone_line(tones, verb), "normal") for verb in VERBS]
        lines.append(("autobot plays these where he used to speak.", "dim"))
        for row, (text, role) in enumerate(lines[: rect.height]):
            canvas.put_in(rect, row, 1, fit(text, width), getattr(theme, role))
