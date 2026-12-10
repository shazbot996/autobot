"""autobot's tones: the sounds he makes for his own steps. Pure code: no audio device.

autobot does not speak to say he heard. He plays a tone: a brief synthetic
blip made here from numbers, never from a recording and never by a service, so it is
ready at once and costs nothing (`CN-2`).

**The verbs.** Each step of a session is a verb, and each verb is the same
two notes played in its own order:

- `open`, the wake: the first note, then the second (A B). It is what the
  listener plays on a wake, where autobot used to say "Yes?".
- `close`, the session ends: the second note, then the first (B A).
- `heard`, something was taken: the first note alone. It plays when a
  command is handed to an agent and when a reflex acts.

Over time the owner learns the open and the close as a pair. A verb is
played with whatever pair it is given (`sequence`), and `[tones] notes` is
autobot's own pair.

**Mother's verbs.** Mother has four verbs of her own (TT-13), played on her
own pair in her own sound, `[tones.mother]`:

- `caught`, a stretch of what the owner said landed in her turn: A alone.
  Played reversed in time (`render(..., reverse=True)`) it says a stretch
  was dropped; that is the same verb backwards, not a fifth one.
- `taken`, the turn was sent to her chain: A then B.
- `waiting`, she is waiting on the owner while composing: B alone.
- `fallback`, her answer comes from her Gemini fallback: B, A, A.

**The sound.** `[tones] sound` is the timbre every note is played in, one
of `SOUNDS`, like a ring tone: changing it changes every verb at once and
keeps the notes. Each sound is a synthesiser patch (`Sound`): a waveform
built from its harmonics, with a fast attack and a quick decay, and on top
of that a pitch glide, a closing filter, FM, ring modulation, a click of
noise or bit-crushing. Every note is over in an eighth of a second or less,
so a whole tone is a quarter of a second at most.

A note is named as on a keyboard: a letter, an optional `#` or `b`, and an
octave, as `E5` or `F#5`, from `C3` to `B7`. `A4` is 440 Hz.

`numpy` is imported inside `render`, so the configuration can check a
note's name without loading it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

# The verbs: each step of a session that autobot answers with a tone.
VERB_OPEN = "open"
VERB_CLOSE = "close"
VERB_HEARD = "heard"
VERBS = (VERB_OPEN, VERB_CLOSE, VERB_HEARD)
# Mother's verbs (TT-13), played from `[tones.mother]`.
VERB_CAUGHT = "caught"
VERB_TAKEN = "taken"
VERB_WAITING = "waiting"
VERB_FALLBACK = "fallback"
MOTHER_VERBS = (VERB_CAUGHT, VERB_TAKEN, VERB_WAITING, VERB_FALLBACK)
# Every verb there is: the names are disjoint, so a verb names its family.
ALL_VERBS = (*VERBS, *MOTHER_VERBS)
# What each verb is for, as the Tones screen says it.
VERB_USES: Mapping[str, str] = {
    VERB_OPEN: "the wake: a session opens",
    VERB_CLOSE: "a session ends",
    VERB_HEARD: "a command is handed on, or a reflex acts",
}
MOTHER_VERB_USES: Mapping[str, str] = {
    VERB_CAUGHT: "a stretch you said landed in her turn",
    VERB_TAKEN: "your turn was sent to her",
    VERB_WAITING: "she is waiting on you, composing",
    VERB_FALLBACK: "her answer comes from Gemini",
}

# The rate every tone is rendered at.
SAMPLE_RATE = 22050
# The time from one note's start to the next one's, in seconds.
NOTE_GAP_SECONDS = 0.08
# Silence after the last note has rung out, so the device does not cut it.
TAIL_SECONDS = 0.02
# The defaults of `[tones]`.
DEFAULT_SOUND = "blip"
DEFAULT_NOTES = ("E5", "A5")
DEFAULT_VOLUME = 0.3

# The names of the notes in an octave, and the semitones of each from C.
_SEMITONES: Mapping[str, int] = {
    "C": 0,
    "D": 2,
    "E": 4,
    "F": 5,
    "G": 7,
    "A": 9,
    "B": 11,
}
_NOTE = re.compile(r"([A-Ga-g])([#b]?)([0-9])")
LOWEST_OCTAVE = 3
HIGHEST_OCTAVE = 7
# The notes the Tones screen offers: the naturals and sharps of octaves 4 to 6.
PICKABLE_NOTES = tuple(
    f"{name}{octave}"
    for octave in range(4, 7)
    for name in ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
)


# The waveforms a sound can be built from. Each is a sum of harmonics, so
# none is ever folded back above what the rate can carry.
WAVES = ("sine", "triangle", "square", "saw", "pulse")


@dataclass(frozen=True)
class Sound:
    """One synthetic timbre: a waveform, how it moves and how quickly it is gone.

    Every note is short: a blip, not a ring. On top of the waveform a sound
    can glide in pitch (`sweep`), darken as it fades (`darken`, a filter
    closing), be frequency-modulated (`fm_*`) or ring-modulated (`ring`),
    start with a click of noise (`noise`) and be bit-crushed (`crush_*`).
    """

    label: str
    # One of `WAVES`.
    wave: str
    # How long one note is rendered, in seconds.
    length: float
    # How long the level takes to fall to about a third, in seconds.
    decay: float
    # The rise from silence, in seconds.
    attack: float = 0.001
    # How much faster each higher harmonic fades than the first: 0 keeps the
    # tone's colour, more makes it close down like a filter, as an acid pluck.
    darken: float = 0.0
    # The pitch the note starts at, as a ratio of its own, and the seconds it
    # takes to glide there: 2.0 falls from an octave above, 0.5 rises from one
    # below, 1.0 holds still.
    sweep: float = 1.0
    sweep_seconds: float = 0.0
    # Frequency modulation: the modulator's ratio to the note, how deep it
    # goes at the start, and how quickly that depth fades, in seconds.
    fm_ratio: float = 0.0
    fm_index: float = 0.0
    fm_decay: float = 0.02
    # Ring modulation: the ratio to the note of the sine the tone is
    # multiplied by; 0 for none.
    ring: float = 0.0
    # A click of white noise at the start: its level and how fast it fades.
    noise: float = 0.0
    noise_decay: float = 0.003
    # Bit-crushing: the bits the level is kept to, and how many samples each
    # one is held for; 0 and 1 for none.
    crush_bits: int = 0
    crush_hold: int = 1


# The eleven sounds, in the order the Tones screen lists them. All are
# synthetic and brief: the longest note is an eighth of a second.
SOUNDS: Mapping[str, Sound] = {
    "blip": Sound(
        "Blip: a short square-wave beep",
        "square",
        length=0.07,
        decay=0.03,
        darken=0.15,
    ),
    "chirp": Sound(
        "Chirp: a sine that flicks up into the note",
        "sine",
        length=0.07,
        decay=0.035,
        sweep=0.5,
        sweep_seconds=0.025,
    ),
    "zap": Sound(
        "Zap: a sawtooth that drops into the note",
        "saw",
        length=0.08,
        decay=0.035,
        darken=0.3,
        sweep=2.0,
        sweep_seconds=0.04,
    ),
    "acid": Sound(
        "Acid: a squelchy sawtooth pluck",
        "saw",
        length=0.11,
        decay=0.07,
        darken=1.2,
        sweep=1.06,
        sweep_seconds=0.02,
    ),
    "fm ping": Sound(
        "FM ping: a metallic digital ping",
        "sine",
        length=0.1,
        decay=0.045,
        fm_ratio=1.41,
        fm_index=3.0,
        fm_decay=0.025,
    ),
    "8-bit": Sound(
        "8-bit: a thin pulse-wave beep",
        "pulse",
        length=0.06,
        decay=0.04,
    ),
    "crush": Sound(
        "Crush: a gritty, bit-crushed beep",
        "square",
        length=0.07,
        decay=0.035,
        crush_bits=4,
        crush_hold=3,
    ),
    "laser": Sound(
        "Laser: a pew, falling two octaves into the note",
        "triangle",
        length=0.12,
        decay=0.06,
        sweep=4.0,
        sweep_seconds=0.09,
    ),
    "tick": Sound(
        "Tick: a dry click with a pitch in it",
        "sine",
        length=0.045,
        decay=0.015,
        noise=0.6,
        noise_decay=0.003,
    ),
    "robot": Sound(
        "Robot: a ring-modulated beep",
        "triangle",
        length=0.08,
        decay=0.04,
        ring=2.37,
    ),
    "sine": Sound(
        "Sine: a plain, soft, pure tone",
        "sine",
        length=0.07,
        decay=0.03,
        attack=0.004,
    ),
}


def note_complaint(text: str) -> str | None:
    """What is wrong with the note named `text`; None when it is a note."""
    match = _NOTE.fullmatch(text.strip())
    if match is None:
        return (
            f"{text!r} is not a note: a letter A to G, an optional # or b, "
            "and an octave, as E5 or F#5"
        )
    octave = int(match.group(3))
    if not LOWEST_OCTAVE <= octave <= HIGHEST_OCTAVE:
        return (
            f"{text!r} is out of range: the octave is {LOWEST_OCTAVE} to "
            f"{HIGHEST_OCTAVE}"
        )
    return None


def frequency(note: str) -> float:
    """The frequency of the note named `note`, in Hz; ValueError when it is none."""
    complaint = note_complaint(note)
    if complaint is not None:
        raise ValueError(complaint)
    match = _NOTE.fullmatch(note.strip())
    assert match is not None
    letter, accidental, octave = match.groups()
    semitone = _SEMITONES[letter.upper()] + {"#": 1, "b": -1, "": 0}[accidental]
    # MIDI numbering: C4 is 60, A4 is 69 and 440 Hz.
    midi = 12 * (int(octave) + 1) + semitone
    return float(440.0 * 2.0 ** ((midi - 69) / 12))


def sequence(verb: str, notes: Sequence[str]) -> tuple[str, ...]:
    """The notes `verb` plays, in order, from the pair `notes` (A, B).

    `open` is A B, `close` is B A and `heard` is A; of Mother's, `caught`
    is A, `taken` A B, `waiting` B and `fallback` B A A (TT-13). ValueError
    for any other verb, or for a pair that is not two notes.
    """
    if len(notes) != 2:
        raise ValueError("a tone's notes are a pair: two notes")
    first, second = notes
    if verb == VERB_OPEN:
        return (first, second)
    if verb == VERB_CLOSE:
        return (second, first)
    if verb in (VERB_HEARD, VERB_CAUGHT):
        return (first,)
    if verb == VERB_TAKEN:
        return (first, second)
    if verb == VERB_WAITING:
        return (second,)
    if verb == VERB_FALLBACK:
        return (second, first, first)
    raise ValueError(f"{verb!r} is not a verb: one of {', '.join(ALL_VERBS)}")


def _harmonics(wave: str, limit: int) -> list[tuple[int, float]]:
    """The harmonics of `wave` up to `limit`: each one's number and level."""
    if wave == "sine":
        return [(1, 1.0)]
    if wave == "triangle":
        return [(k, (-1.0) ** ((k - 1) // 2) / (k * k)) for k in range(1, limit + 1, 2)]
    if wave == "square":
        return [(k, 1.0 / k) for k in range(1, limit + 1, 2)]
    if wave == "saw":
        return [(k, 1.0 / k) for k in range(1, limit + 1)]
    if wave == "pulse":
        # A pulse a quarter of the cycle wide: thinner than a square.
        return [
            (k, math.sin(math.pi * k * 0.25) / k)
            for k in range(1, limit + 1)
            if abs(math.sin(math.pi * k * 0.25)) > 1e-9
        ]
    raise ValueError(f"{wave!r} is not a waveform: one of {', '.join(WAVES)}")


def _note(sound: Sound, hz: float, rate: int) -> npt.NDArray[np.float64]:
    """One note of `sound` at `hz`, at full level, as float samples."""
    import numpy as np

    t = np.arange(int(sound.length * rate)) / rate
    ceiling = 0.45 * rate
    # The pitch at each sample: a glide from `sweep` times the note to the note.
    if sound.sweep != 1.0 and sound.sweep_seconds > 0:
        glide = np.minimum(1.0, t / sound.sweep_seconds)
        pitch = hz * sound.sweep ** (1.0 - glide)
    else:
        pitch = np.full_like(t, hz)
    pitch = np.minimum(pitch, ceiling)
    top = float(np.max(pitch))
    phase = 2 * math.pi * (np.cumsum(pitch) - pitch[0]) / rate
    # The highest any harmonic's sidebands reach, beyond the harmonic itself.
    spread = 0.0
    if sound.fm_index > 0 and sound.fm_ratio > 0:
        phase = phase + sound.fm_index * np.exp(-t / sound.fm_decay) * np.sin(
            2 * math.pi * hz * sound.fm_ratio * t
        )
        spread += (sound.fm_index + 1) * sound.fm_ratio * hz
    if sound.ring > 0:
        spread += sound.ring * hz
    limit = max(1, int((rate / 2 - spread) // top)) if top > 0 else 1
    wave = np.zeros_like(t)
    for k, level in _harmonics(sound.wave, limit):
        # Above what the rate can carry is left out, never folded back; the
        # first harmonic always plays, so no note is silent.
        decay = sound.decay / (1.0 + sound.darken * (k - 1))
        wave += level * np.exp(-t / decay) * np.sin(k * phase)
    if sound.ring > 0:
        wave *= np.sin(2 * math.pi * hz * sound.ring * t)
    if sound.noise > 0:
        # A fixed seed: the same note always sounds the same.
        click = np.random.default_rng(0).uniform(-1.0, 1.0, len(t))
        wave += sound.noise * np.exp(-t / sound.noise_decay) * click
    attack = np.minimum(1.0, t / sound.attack) if sound.attack > 0 else 1.0
    wave *= attack
    if sound.crush_bits > 0 or sound.crush_hold > 1:
        peak = float(np.max(np.abs(wave)))
        if peak > 0:
            wave /= peak
        if sound.crush_hold > 1:
            held = wave[:: sound.crush_hold]
            wave = np.repeat(held, sound.crush_hold)[: len(t)]
        if sound.crush_bits > 0:
            steps = 2 ** (sound.crush_bits - 1)
            wave = np.round(wave * steps) / steps
    # The last few milliseconds fade to nothing, so no note ends in a click.
    fade = min(len(t), int(0.006 * rate))
    if fade:
        wave[-fade:] *= np.linspace(1.0, 0.0, fade)
    return np.asarray(wave, dtype=np.float64)


def render(
    sound: str,
    notes: Sequence[str],
    verb: str,
    *,
    volume: float = DEFAULT_VOLUME,
    rate: int = SAMPLE_RATE,
    reverse: bool = False,
) -> npt.NDArray[np.int16]:
    """The verb `verb` played on `notes` in `sound`: mono int16 samples at `rate`.

    The notes start `NOTE_GAP_SECONDS` apart, each a short blip. The
    loudest sample is `volume` of full scale; a `volume` of 0 is silence of
    the tone's length (TT-17). With `reverse` the notes are flipped in time
    before the closing silence is added: the same notes with their
    envelopes backwards (TT-13). ValueError for an unknown sound, verb or
    note.
    """
    import numpy as np

    if sound not in SOUNDS:
        raise ValueError(f"{sound!r} is not a sound: one of {', '.join(SOUNDS)}")
    if not 0.0 <= volume <= 1.0:
        raise ValueError("a tone's volume is from 0 to 1")
    timbre = SOUNDS[sound]
    played = sequence(verb, notes)
    gap = int(NOTE_GAP_SECONDS * rate)
    length = int(timbre.length * rate)
    sounding = gap * (len(played) - 1) + length
    mix = np.zeros(sounding + int(TAIL_SECONDS * rate))
    for index, note in enumerate(played):
        start = index * gap
        mix[start : start + length] += _note(timbre, frequency(note), rate)
    if reverse:
        mix[:sounding] = mix[:sounding][::-1].copy()
    peak = float(np.max(np.abs(mix)))
    if peak > 0:
        mix *= volume / peak
    return np.asarray(np.round(mix * 32767), dtype=np.int16)
