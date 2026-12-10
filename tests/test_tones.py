"""`autobot.tones`: the notes, the verbs and the eleven sounds. No audio device."""

import numpy as np
import pytest

from autobot.tones import (
    ALL_VERBS,
    DEFAULT_NOTES,
    DEFAULT_SOUND,
    MOTHER_VERB_USES,
    MOTHER_VERBS,
    NOTE_GAP_SECONDS,
    PICKABLE_NOTES,
    SAMPLE_RATE,
    SOUNDS,
    TAIL_SECONDS,
    VERB_CAUGHT,
    VERB_CLOSE,
    VERB_FALLBACK,
    VERB_HEARD,
    VERB_OPEN,
    VERB_TAKEN,
    VERB_USES,
    VERB_WAITING,
    VERBS,
    WAVES,
    frequency,
    note_complaint,
    render,
    sequence,
)


def test_a_note_is_named_as_on_a_keyboard() -> None:
    assert frequency("A4") == pytest.approx(440.0)
    assert frequency("A5") == pytest.approx(880.0)
    assert frequency("C4") == pytest.approx(261.63, abs=0.01)
    assert frequency("F#5") == pytest.approx(frequency("Gb5"))
    assert frequency(" e5 ") == pytest.approx(659.26, abs=0.01)
    for name in PICKABLE_NOTES:
        assert note_complaint(name) is None, name


def test_a_bad_note_is_one_line() -> None:
    for bad, reason in (
        ("H5", "is not a note"),
        ("E", "is not a note"),
        ("E#55", "is not a note"),
        ("A9", "out of range"),
        ("C2", "out of range"),
    ):
        complaint = note_complaint(bad)
        assert complaint is not None and reason in complaint and "\n" not in complaint
        with pytest.raises(ValueError, match=reason):
            frequency(bad)


def test_each_verb_plays_the_pair_in_its_own_order() -> None:
    # Open rises A B, close falls B A, and heard is A alone.
    assert sequence(VERB_OPEN, ("E5", "A5")) == ("E5", "A5")
    assert sequence(VERB_CLOSE, ("E5", "A5")) == ("A5", "E5")
    assert sequence(VERB_HEARD, ("E5", "A5")) == ("E5",)
    assert set(VERB_USES) == set(VERBS)
    with pytest.raises(ValueError, match="is not a verb"):
        sequence("ring", DEFAULT_NOTES)
    with pytest.raises(ValueError, match="a pair"):
        sequence(VERB_OPEN, ("E5",))


@pytest.mark.parametrize("sound", list(SOUNDS))
def test_every_sound_renders_every_verb_softly(sound: str) -> None:
    for verb in VERBS:
        samples = render(sound, DEFAULT_NOTES, verb, volume=0.3)
        assert samples.dtype == np.int16 and samples.ndim == 1
        # Every tone is brief: a quarter of a second at most.
        assert 0.03 < len(samples) / SAMPLE_RATE <= 0.25
        # The loudest sample is the volume asked for, and nothing clips.
        assert int(np.abs(samples).max()) == pytest.approx(0.3 * 32767, abs=2)
        # It starts and ends near silence: no click.
        assert abs(int(samples[0])) < 500 and abs(int(samples[-1])) < 50


@pytest.mark.parametrize("sound", list(SOUNDS))
def test_every_sound_is_heard_at_the_ends_of_the_range(sound: str) -> None:
    # A glide or a modulator never pushes a note out of what the rate can
    # carry so far that it falls silent.
    for notes in (("C3", "D3"), ("A7", "B7")):
        for verb in VERBS:
            samples = render(sound, notes, verb, volume=0.3)
            assert int(np.abs(samples).max()) == pytest.approx(0.3 * 32767, abs=2)


def test_there_are_eleven_sounds_each_with_a_label() -> None:
    assert len(SOUNDS) == 11
    assert DEFAULT_SOUND in SOUNDS
    assert all(sound.label and sound.wave in WAVES for sound in SOUNDS.values())


def test_open_and_close_are_the_same_notes_the_other_way_round() -> None:
    opened = render("blip", ("C5", "G5"), VERB_OPEN)
    closed = render("blip", ("G5", "C5"), VERB_CLOSE)
    assert opened.tolist() == closed.tolist()
    # Open is two notes, heard one: heard is the shorter.
    assert len(render("blip", ("C5", "G5"), VERB_HEARD)) < len(opened)


def test_a_bad_sound_or_volume_is_refused() -> None:
    with pytest.raises(ValueError, match="is not a sound"):
        render("kazoo", DEFAULT_NOTES, VERB_OPEN)
    for volume in (-0.1, 1.5):
        with pytest.raises(ValueError, match="volume"):
            render("blip", DEFAULT_NOTES, VERB_OPEN, volume=volume)


# --- Mother's verbs (TT-13) ---------------------------------------------------

HERS = ("C4", "G4")


def test_mothers_four_verbs_play_her_pair_in_their_own_orders() -> None:
    assert sequence(VERB_CAUGHT, HERS) == ("C4",)
    assert sequence(VERB_TAKEN, HERS) == ("C4", "G4")
    assert sequence(VERB_WAITING, HERS) == ("G4",)
    assert sequence(VERB_FALLBACK, HERS) == ("G4", "C4", "C4")
    assert MOTHER_VERBS == (VERB_CAUGHT, VERB_TAKEN, VERB_WAITING, VERB_FALLBACK)
    assert ALL_VERBS == (*VERBS, *MOTHER_VERBS) and len(set(ALL_VERBS)) == 7
    assert set(MOTHER_VERB_USES) == set(MOTHER_VERBS)
    with pytest.raises(ValueError, match="is not a verb: one of open, close, heard"):
        sequence("thinking", HERS)


def test_fallback_is_three_notes_long_and_every_tone_is_brief() -> None:
    note = int(SOUNDS["sine"].length * SAMPLE_RATE)
    gap = int(NOTE_GAP_SECONDS * SAMPLE_RATE)
    tail = int(TAIL_SECONDS * SAMPLE_RATE)
    assert len(render("sine", HERS, VERB_FALLBACK)) == 2 * gap + note + tail
    assert len(render("sine", HERS, VERB_CAUGHT)) == note + tail
    for verb in MOTHER_VERBS:
        assert len(render("sine", HERS, verb)) / SAMPLE_RATE <= 0.25


def test_caught_reversed_is_the_same_note_flipped_in_time() -> None:
    forward = render("sine", HERS, VERB_CAUGHT)
    back = render("sine", HERS, VERB_CAUGHT, reverse=True)
    tail = int(TAIL_SECONDS * SAMPLE_RATE)
    assert len(back) == len(forward)
    assert back[:-tail].tolist() == np.flip(forward[:-tail]).tolist()
    # The closing silence is still at the end, and the two are not the same.
    assert not back[-tail:].any()
    assert back.tolist() != forward.tolist()


def test_a_volume_of_zero_is_silence_of_the_tones_length() -> None:
    silent = render("sine", HERS, VERB_TAKEN, volume=0)
    assert len(silent) == len(render("sine", HERS, VERB_TAKEN))
    assert not silent.any()
