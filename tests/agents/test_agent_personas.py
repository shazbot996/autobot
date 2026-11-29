"""`autobot.agents.personas`: who speaks in which voice, on the rig (MO-5 to MO-8, MO-16)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from agents.agent_fakes import FRAME, AgentRig
from autobot.agents.personas import (
    REFLEX_SPEAKERS,
    SPEAKER_ACKNOWLEDGEMENT,
    SPEAKER_AGENT,
    SPEAKER_ASIDE,
    SPEAKER_CONFIRMATION,
    SPEAKER_DID_NOT_CATCH,
    SPEAKERS,
    PersonaError,
    persona_of,
    speaker_persona,
    voice_of,
)
from autobot.agents.response import Response
from autobot.agents.speech import Reply, Speaker
from autobot.config import PERSONA_MOTHER, PERSONA_REFLEX
from autobot.tui.audio import Clip
from autobot.tui.face_voice import PIPER_VOICES_DIR, Voices

JOE = "en_US-joe-medium"
LESSAC = "en_US-lessac-medium"


def finish(rig: AgentRig, speaker: Any) -> None:
    waited = 0.0
    while not speaker.done:
        assert waited < 10.0
        rig.frames(FRAME)
        speaker.tick(rig.face)
        waited += FRAME


# --- resolving ------------------------------------------------------------------------


def test_an_agents_persona_is_its_voice_and_reflex_for_none(tmp_path: Path) -> None:
    config = AgentRig(tmp_path).config
    assert persona_of(config.agent("mother")) == PERSONA_MOTHER == "mother"
    for name in ("time", "weather", "question", "echo", "camera", "introduce"):
        assert persona_of(config.agent(name)) == PERSONA_REFLEX == "reflex"
    assert persona_of(None) == "reflex"


def test_a_persona_resolves_to_its_own_voice_and_never_to_anothers(
    tmp_path: Path,
) -> None:
    config = AgentRig(tmp_path).config
    assert voice_of(config, "reflex") == JOE
    assert voice_of(config, "mother") == LESSAC
    with pytest.raises(PersonaError) as refused:
        voice_of(config, "fleet")
    assert str(refused.value) == "[voices] names no voice for the persona fleet"


def test_control_is_always_autobots_voice_and_an_answer_is_its_agents(
    tmp_path: Path,
) -> None:
    config = AgentRig(tmp_path).config
    mother, question = config.agent("mother"), config.agent("question")
    # The acknowledgement, a confirmation, an aside, "did not catch that":
    # reflex, even inside Mother's session (MO-7, MO-16).
    for speaker in (
        SPEAKER_ACKNOWLEDGEMENT,
        SPEAKER_CONFIRMATION,
        SPEAKER_ASIDE,
        SPEAKER_DID_NOT_CATCH,
    ):
        assert speaker_persona(speaker) == "reflex"
        assert speaker_persona(speaker, mother) == "reflex"
    assert set(REFLEX_SPEAKERS) | {SPEAKER_AGENT} == set(SPEAKERS)
    # An agent's own answer is in its persona.
    assert speaker_persona(SPEAKER_AGENT, mother) == "mother"
    assert speaker_persona(SPEAKER_AGENT, question) == "reflex"
    # A handed-off answer is spoken by the agent that handed off, so the
    # question agent's answer is Mother's when she asked for it.
    assert speaker_persona(SPEAKER_AGENT, mother) == persona_of(mother)
    # An agent set to her persona speaks as her.
    assert speaker_persona(SPEAKER_AGENT, replace(question, voice="mother")) == "mother"
    with pytest.raises(ValueError, match="is not a kind of spoken line"):
        speaker_persona("earcon")


# --- on the face ------------------------------------------------------------------------


def test_the_same_line_said_by_mother_and_by_autobot_renders_twice(
    tmp_path: Path,
) -> None:
    rig = AgentRig(tmp_path)
    as_mother = Speaker("Good morning.", persona="mother")
    as_mother.start(rig.face)
    finish(rig, as_mother)
    as_autobot = Speaker("Good morning.")
    as_autobot.start(rig.face)
    finish(rig, as_autobot)
    # Two renders of the one line, each in its own voice.
    assert rig.voice.voices == [("Good morning.", LESSAC), ("Good morning.", JOE)]
    assert (as_mother.persona, as_autobot.persona) == ("mother", "reflex")
    # Said again by either, it is not rendered again.
    again = Speaker("Good morning.", persona="mother")
    again.start(rig.face)
    finish(rig, again)
    assert len(rig.voice.voices) == 2
    assert rig.face.voice.clip("Good morning.", "mother") is not None
    assert rig.face.voice.clip("Good morning.") is not None
    assert rig.face.voice.clip("Good morning.", "fleet") is None


def test_a_confirmation_asked_while_mother_speaks_is_autobots(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path)
    speaker = Speaker("Let me ask about that.", persona="mother")
    speaker.start(rig.face)
    confirmation = rig.face.confirm("This may cost a few cents. Ask?")
    for _ in range(40):
        rig.frames(FRAME)
        speaker.tick(rig.face)
        confirmation.tick(rig.face)
    assert ("Let me ask about that.", LESSAC) in rig.voice.voices
    assert ("This may cost a few cents. Ask?", JOE) in rig.voice.voices
    assert ("This may cost a few cents. Ask?", LESSAC) not in rig.voice.voices


def test_an_aside_is_autobots_unless_said(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path)
    aside = rig.face.aside("Mother is thinking, for 2 seconds.")
    assert aside.persona == "reflex"
    rig.frames(0.5)
    assert rig.voice.voices == [("Mother is thinking, for 2 seconds.", JOE)]


def test_a_reply_is_spoken_in_the_persona_it_is_given(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path)
    reply = Reply(
        rig.face, Response("The sky scatters blue light.", ("Rayleigh",)), "mother"
    )
    finish(rig, reply)
    assert rig.voice.voices == [("The sky scatters blue light.", LESSAC)]
    assert reply.persona == "mother"
    plain = Reply(rig.face, Response("It's 3:42."))
    finish(rig, plain)
    assert rig.voice.voices[-1] == ("It's 3:42.", JOE)


# --- a voice never borrows another's (MO-8) ------------------------------------------------


class FakePiper:
    """A loaded piper voice that says every line as a short silence."""

    def __init__(self, model: Path) -> None:
        self.model = model
        self.config = SimpleNamespace(sample_rate=16000)
        self.lines: list[str] = []

    def synthesize(self, text: str) -> list[SimpleNamespace]:
        self.lines.append(text)
        return [SimpleNamespace(audio_int16_array=np.zeros(800, dtype=np.int16))]


def voices_with(root: Path, *names: str) -> tuple[Voices, list[FakePiper]]:
    """Real `Voices` on a fake loader, with the files of `names` on the disk."""
    directory = root / PIPER_VOICES_DIR
    directory.mkdir(parents=True)
    for name in names:
        (directory / f"{name}.onnx").write_bytes(b"")
        (directory / f"{name}.onnx.json").write_text("{}")
    loaded: list[FakePiper] = []

    def load(model: Path, settings: Path) -> FakePiper:
        loaded.append(FakePiper(model))
        return loaded[-1]

    return Voices(load), loaded


def test_a_missing_voice_of_mothers_is_shown_and_never_said_in_autobots(
    tmp_path: Path,
) -> None:
    rig = AgentRig(tmp_path)
    voices, loaded = voices_with(tmp_path, JOE)
    rig.face.voice._render = voices
    reply = Reply(rig.face, Response("The sky scatters blue light."), "mother")
    finish(rig, reply)
    # Her line is shown, with why it was not spoken.
    assert "The sky scatters blue light." in rig.summary
    missing = tmp_path / PIPER_VOICES_DIR / f"{LESSAC}.onnx"
    (line,) = [line for line in rig.detail if line.startswith("voice: ")]
    assert line.startswith(f"voice: piper voice file is missing: {missing}")
    # Nothing was rendered in Joe's voice, and Joe's voice was not even loaded.
    assert loaded == [] and rig.audio.played == []
    # autobot's own line still speaks, in his own voice.
    own = Speaker("I didn't catch that.")
    own.start(rig.face)
    finish(rig, own)
    assert [piper.model.name for piper in loaded] == [f"{JOE}.onnx"]
    assert loaded[0].lines == ["I didn't catch that."]


def test_each_voice_is_loaded_once_and_kept(tmp_path: Path) -> None:
    voices, loaded = voices_with(tmp_path, JOE, LESSAC)
    for thread in voices.preload([JOE, LESSAC, JOE], tmp_path):
        thread.join(timeout=5.0)
    assert sorted(piper.model.name for piper in loaded) == [
        f"{JOE}.onnx",
        f"{LESSAC}.onnx",
    ]
    assert voices.loaded(JOE, tmp_path) and voices.loaded(LESSAC, tmp_path)
    clip = voices("Hello.", LESSAC, tmp_path)
    assert isinstance(clip, Clip) and clip.sample_rate == 16000
    voices("Hello again.", LESSAC, tmp_path)
    voices("Yes?", JOE, tmp_path)
    # No voice was loaded again for a line.
    assert len(loaded) == 2
    by_name = {piper.model.name: piper.lines for piper in loaded}
    assert by_name[f"{LESSAC}.onnx"] == ["Hello.", "Hello again."]
    assert by_name[f"{JOE}.onnx"] == ["Yes?"]


def test_a_voice_that_is_missing_at_preload_fails_only_its_own_lines(
    tmp_path: Path,
) -> None:
    voices, _loaded = voices_with(tmp_path, JOE)
    for thread in voices.preload([JOE, LESSAC], tmp_path):
        thread.join(timeout=5.0)
    assert voices.loaded(JOE, tmp_path) and not voices.loaded(LESSAC, tmp_path)
    with pytest.raises(Exception, match="en_US-lessac-medium.onnx") as refused:
        voices("Hello.", LESSAC, tmp_path)
    assert "\n" not in str(refused.value)
    assert voices("Yes?", JOE, tmp_path).sample_rate == 16000
    # Once the file is fetched, the voice loads without the face being reopened.
    for suffix in (".onnx", ".onnx.json"):
        (tmp_path / PIPER_VOICES_DIR / f"{LESSAC}{suffix}").write_bytes(b"{}")
    assert voices("Hello.", LESSAC, tmp_path).sample_rate == 16000


def test_the_face_has_every_personas_voice_loaded_when_it_opens(tmp_path: Path) -> None:
    rig = AgentRig(tmp_path)
    asked: list[tuple[list[str], Path]] = []

    class Preloading:
        def preload(self, names: list[str], root: Path) -> None:
            asked.append((list(names), root))

        def __call__(self, text: str, voice: str, root: Path) -> Clip:
            return Clip(np.zeros(800, dtype=np.int16), 16000)

    rig.face.voice._render = Preloading()
    rig.face.voice.preload()
    assert asked == [([JOE, LESSAC], tmp_path)]
    # A render that keeps no voices, as a test's fake, has nothing to load.
    AgentRig(tmp_path / "plain").face.voice.preload()
