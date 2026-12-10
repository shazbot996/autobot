"""The Tones screen: the sounds and the notes autobot and Mother play.

The `[tones]` table of `config/autobot.toml` (`autobot.config.TonesConfig`)
holds what autobot plays where he used to speak (`autobot.tones`). Each
step of a session is a verb, and every verb is the same two notes in its
own order: `open` (the wake) plays A then B, `close` (a session ends) B
then A, and `heard` (a command is handed on, or a reflex acts) A alone. The
sound is the timbre all of them are played in, one of eleven, like a ring
tone: changing it changes every verb and keeps the notes.

`[tones.mother]` (`autobot.config.MotherTonesConfig`) is Mother's own
family, with the same keys (TT-14, TT-16): `caught` (a stretch landed in
her turn) plays A alone, `taken` (the turn was sent) A then B, `waiting`
(she waits on the owner, composing) B alone, and `fallback` (her answer
comes from Gemini) B A A. Her volume may be 0, which turns her tones off.

The screen edits one family at a time: its menu holds that family's sound,
notes and volume and a Play entry for each of its verbs, which says what
the verb is for, and one entry switches to the other family. Above the menu
the two families stand side by side, autobot's column and Mother's, each
verb as it plays. A sound or a note
that would make the two families the same is refused with the loader's
line. Each verb is played once on the output device through `python -m
autobot.listener.ack`, which runs on the NUC only. Every change is written
to the config file through `autobot.tui.config_edit`, keeping the file's
comments (TS-10).

The reading of a typed volume and the lines it shows do no drawing.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from autobot.config import TONES_MUST_DIFFER, MotherTonesConfig, TonesConfig
from autobot.tones import (
    MOTHER_VERB_USES,
    MOTHER_VERBS,
    PICKABLE_NOTES,
    SOUNDS,
    VERB_OPEN,
    VERB_USES,
    VERBS,
    sequence,
)
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change
from autobot.tui.menu import MenuItem
from autobot.tui.runner import LISTENER_ACK_MODULE, listener_ack_argv

TABLE = "tones"
MOTHER_TABLE = "tones.mother"
# The two families, as the screen names them.
AUTOBOT = "autobot"
MOTHER = "Mother"
# The notes' places in the pair, as the screen names them.
NOTE_NAMES = ("A", "B")
# The mark beside the family the menu edits, and beside Mother's when her
# volume is 0.
EDITING = " (editing)"
OFF = ", off"

type Family = TonesConfig | MotherTonesConfig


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


def parse_mother_volume(text: str) -> float:
    """Mother's volume as typed: from 0, which turns her tones off, to 1 (TT-17)."""
    try:
        value = float(text.strip())
    except ValueError:
        raise ValueError("type a number from 0 to 1, for example 0.3") from None
    if not 0.0 <= value <= 1.0:
        raise ValueError("the volume is from 0 to 1; 0 turns her tones off")
    return round(value, 2)


def tone_line(tones: Family, verb: str) -> str:
    """One verb as it plays: `open: E5 A5 on blip`."""
    return f"{verb}: {' '.join(sequence(verb, tones.notes))} on {tones.sound}"


def open_tone(tones: TonesConfig) -> str:
    """The acknowledgement as the Wake phrase screen names it: the open tone."""
    return (
        f"the open tone, {' '.join(sequence(VERB_OPEN, tones.notes))} on {tones.sound}"
    )


def same_complaint(sound: str, notes: Sequence[str], other: Family) -> str | None:
    """The loader's line when a family would equal the other; None otherwise (TT-14)."""
    if (sound, tuple(notes)) == (other.sound, tuple(other.notes)):
        return TONES_MUST_DIFFER
    return None


class TonesScreen(MenuView):
    title = "Tones"
    facts_title = "The two families"

    def enter(self) -> None:
        # Which family the menu edits: autobot's first.
        self.mother = False

    # --- the family being edited ----------------------------------------------

    @property
    def family(self) -> Family:
        tones = self.app.config.tones
        return tones.mother if self.mother else tones

    @property
    def other(self) -> Family:
        tones = self.app.config.tones
        return tones if self.mother else tones.mother

    @property
    def table(self) -> str:
        return MOTHER_TABLE if self.mother else TABLE

    @property
    def verbs(self) -> tuple[str, ...]:
        return MOTHER_VERBS if self.mother else VERBS

    # --- actions ------------------------------------------------------------

    def switch(self) -> None:
        self.mother = not self.mother
        self.menu.first()

    def pick_sound(self) -> None:
        names = list(SOUNDS)
        family = self.family
        current = family.sound
        chosen = self.app.pick(
            "Sound",
            [SOUNDS[name].label for name in names],
            names.index(current) if current in names else 0,
            "Every tone of this family is played in this sound.",
        )
        if chosen is None or names[chosen] == current:
            return
        complaint = same_complaint(names[chosen], family.notes, self.other)
        if complaint is not None:
            self.app.error(complaint)
            return
        self.app.save(Change(self.table, "sound", names[chosen]))

    def pick_note(self, place: int) -> None:
        family = self.family
        notes = list(family.notes)
        options = list(PICKABLE_NOTES)
        if notes[place] not in options:
            options.insert(0, notes[place])
        note = (
            "caught plays A; taken A then B; waiting B; fallback B A A."
            if self.mother
            else "open plays A then B; close B then A; heard A alone."
        )
        chosen = self.app.pick(
            f"Note {NOTE_NAMES[place]}", options, options.index(notes[place]), note
        )
        if chosen is None or options[chosen] == notes[place]:
            return
        notes[place] = options[chosen]
        complaint = same_complaint(family.sound, notes, self.other)
        if complaint is not None:
            self.app.error(complaint)
            return
        self.app.save(Change(self.table, "notes", notes))

    def edit_volume(self) -> None:
        parse = parse_mother_volume if self.mother else parse_volume

        def complaint(text: str) -> str | None:
            try:
                parse(text)
            except ValueError as error:
                return str(error)
            return None

        typed = self.app.prompt(
            "Volume",
            "The loudest sample, from 0 (off) to 1:"
            if self.mother
            else "The loudest sample, above 0 and at most 1:",
            f"{self.family.volume:g}",
            complaint,
        )
        if typed is not None:
            self.app.save(Change(self.table, "volume", parse(typed)))

    def play(self, verb: str) -> None:
        app = self.app
        if not app.services.module_available(LISTENER_ACK_MODULE):
            app.error(
                f"The tones are not built yet ({LISTENER_ACK_MODULE} is missing)."
            )
            return
        result = app.run_command(f"Playing the {verb} tone", listener_ack_argv(verb))
        if result.ok:
            tones = app.config.tones
            family = tones.mother if verb in MOTHER_VERBS else tones
            app.say(f"Played {tone_line(family, verb)}.", "ok")
        else:
            app.report_failure("Tone failed", result)

    # --- drawing ------------------------------------------------------------

    def facts(self) -> list[tuple[str, str, str]]:
        """The two families side by side: autobot's column, then Mother's (TT-16)."""
        tones = self.app.config.tones
        his = AUTOBOT + ("" if self.mother else EDITING)
        hers = MOTHER + (EDITING if self.mother else "")
        if tones.mother.volume == 0:
            hers += OFF
        left = [tone_line(tones, verb) for verb in VERBS]
        right = [tone_line(tones.mother, verb) for verb in MOTHER_VERBS]
        left += [""] * (len(right) - len(left))
        return [
            (his, hers, "heading"),
            *((mine, yours, "value") for mine, yours in zip(left, right, strict=True)),
        ]

    def items(self) -> list[MenuItem]:
        tones = self.family
        whose = "Mother's" if self.mother else "autobot's"
        uses = MOTHER_VERB_USES if self.mother else VERB_USES
        items = [
            MenuItem(
                f"Sound: {tones.sound}",
                self.pick_sound,
                f"The sound {whose} tones are played in, one of {len(SOUNDS)}; "
                "Enter picks it",
            ),
            *(
                MenuItem(
                    f"Note {name}: {tones.notes[place]}",
                    partial(self.pick_note, place),
                    f"Note {name} of {whose} pair; Enter picks it",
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
                f"Play {verb} ({' '.join(sequence(verb, NOTE_NAMES))}): {uses[verb]}",
                partial(self.play, verb),
                f"Plays the {verb} tone once on the output device (NUC only)",
            )
            for verb in self.verbs
        ]
        items.append(
            MenuItem(
                f"{AUTOBOT if self.mother else MOTHER}'s tones...",
                self.switch,
                "Edit the other family's sound, notes and volume",
            )
        )
        items.append(MenuItem("Back", self.app.pop, "Return to the main menu"))
        return items
