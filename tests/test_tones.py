"""`autobot.tones`: the notes, the verbs and the ten sounds. No audio device."""

import numpy as np
import pytest

from autobot.tones import (
    DEFAULT_NOTES,
    DEFAULT_SOUND,
    PICKABLE_NOTES,
    SAMPLE_RATE,
    SOUNDS,
    VERB_CLOSE,
    VERB_HEARD,
    VERB_OPEN,
    VERB_USES,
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


def test_there_are_ten_sounds_each_with_a_label() -> None:
    assert len(SOUNDS) == 10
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
    with pytest.raises(ValueError, match="volume"):
        render("blip", DEFAULT_NOTES, VERB_OPEN, volume=0)
