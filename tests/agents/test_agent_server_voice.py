"""Mother's sentences through the server's voice, on the rig (MV-9 to MV-15, MV-23).

The server is a `FakeTtsTransport` and the audio backend keeps what it is
given: nothing is asked of a real server and nothing is played.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.agent_fakes import (
    FRAME,
    TTS_CHUNK,
    AgentRig,
    FakeModel,
    FakeTtsTransport,
    Said,
    fake_models,
    fake_server,
)
from autobot.agents.core import FELL_BACK, VOICE, Core
from autobot.agents.gemini import ChatAnswer
from autobot.agents.server_voice import (
    HOLD_SECONDS_PER_CHAR,
    PIPER,
    SERVER,
    TAIL_SECONDS,
    StreamSpeaker,
    choose_voice,
    hold_seconds,
)
from autobot.config import AGENT_MOTHER, PERSONA_MOTHER, PERSONA_REFLEX
from autobot.reflexes import scrub
from autobot.server.client import InFlight
from autobot.tui.face import Seams
from server.server_fakes import FakeWatch

ENABLED = "\n[server]\ntts_enabled = true\n"
FIRST = "The sky is blue."
SECOND = "Air scatters blue light."
MOTHER_VOICE = "en_US-lessac-medium"
REFLEX_VOICE = "en_US-joe-medium"


def reply(summary: str, *detail: str, **more: object) -> ChatAnswer:
    return ChatAnswer(
        json.dumps({"summary": summary, "detail": list(detail), **more}),
        model="qwen3:8b",
    )


class Voiced:
    """The rig with Mother's model, the fake server's voice and a watcher."""

    def __init__(
        self,
        tmp_path: Path,
        *said: Said,
        answer: str = f"{FIRST} {SECOND}",
        enabled: bool = True,
        tts: str = "",
        extra: str = "",
        gemini: FakeModel | None = None,
        **server: float,
    ) -> None:
        self.local = FakeModel(replies=[reply(answer)])
        self.in_flight = InFlight()
        self.watch = FakeWatch(tts=tts)
        seams = Seams(
            models=fake_models(local=self.local, gemini=gemini),
            watch=self.watch,
            in_flight=self.in_flight,
        )
        self.rig = AgentRig(
            tmp_path, extra=(ENABLED if enabled else "") + extra, seams=seams
        )
        clock = self.rig.clock

        def advance(seconds: float) -> None:
            clock.now += seconds

        self.transport = FakeTtsTransport(*said, advance=advance)
        seams.server = fake_server(
            tmp_path, self.transport, clock, self.in_flight, **server
        )

    def start(self, said: str = "why is the sky blue") -> Core:
        agent = self.rig.run(AGENT_MOTHER, said)
        assert isinstance(agent, Core)
        self.agent = agent
        return agent

    def until(self, stage: str, limit: float = 30.0) -> None:
        waited = 0.0
        while self.agent.stage != stage:
            assert waited < limit, f"not at {stage}: {self.rig.summary}"
            self.rig.frames(FRAME)
            waited += FRAME

    @property
    def piper(self) -> list[tuple[str, str]]:
        """Each line piper rendered, with the voice it was rendered in."""
        return self.rig.voice.voices

    def holds(self) -> list[float]:
        """The seconds of each hold asked of the listener."""
        return [
            float(call[call.index("--seconds") + 1])
            for call in self.rig.runner.calls
            if "hold" in call
        ]


# --- the choice (MV-9, MV-17) ----------------------------------------------------------


def test_the_server_voice_is_chosen_only_for_mother_enabled_and_ready(
    tmp_path: Path,
) -> None:
    on = Voiced(tmp_path).rig.config
    off = Voiced(tmp_path, enabled=False).rig.config
    ready, no_voice = FakeWatch(tts=""), FakeWatch()
    assert choose_voice(on, ready, PERSONA_MOTHER) == SERVER
    # Tier 1 stays on piper, whatever the server can do (MV-25).
    assert choose_voice(on, ready, PERSONA_REFLEX) == PIPER
    assert choose_voice(off, ready, PERSONA_MOTHER) == PIPER
    assert choose_voice(on, no_voice, PERSONA_MOTHER) == PIPER
    assert choose_voice(on, FakeWatch("down"), PERSONA_MOTHER) == PIPER
    assert choose_voice(on, None, PERSONA_MOTHER) == PIPER
    assert hold_seconds("a" * 30) == 30 * HOLD_SECONDS_PER_CHAR + TAIL_SECONDS


# --- the server speaks (MV-9, MV-10, MV-11, MV-12, MV-14) --------------------------------


def test_a_two_sentence_answer_is_two_requests_one_in_flight_at_a_time(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path)
    agent = voiced.start()
    # The first sentence plays at once, and the second is fetched meanwhile.
    assert voiced.transport.texts == [FIRST]
    voiced.rig.frames(FRAME)
    assert voiced.transport.texts == [FIRST, SECOND]
    assert len(voiced.rig.audio.streamed) == 1
    voiced.until("listening")
    transport = voiced.transport
    # The texts are the sentences, the persona is Mother, the format PCM.
    assert transport.sent == [
        {"text": FIRST, "voice": "mother", "format": "pcm16"},
        {"text": SECOND, "voice": "mother", "format": "pcm16"},
    ]
    # The second was sent only after the first's stream had ended and closed.
    assert transport.log == ["request 1", "done 1", "request 2", "done 2"]
    assert transport.open_at_request == [0, 0] and transport.open == 0
    assert len(voiced.in_flight) == 0
    # Both were played from buffers, each a second of the server's audio.
    first, second = voiced.rig.audio.streamed
    assert first.sample_rate == 24000 and first.samples.tobytes() == TTS_CHUNK * 2
    assert second.seconds == 1.0 and first.ended is False and first.finished
    # Piper rendered neither sentence, and the model was asked once.
    assert [text for text, _voice in voiced.piper if text in (FIRST, SECOND)] == []
    assert len(voiced.local.chats) == 1
    # The panel says which voice spoke.
    assert VOICE.format(voice="server") in voiced.rig.detail
    assert agent.voice == SERVER
    # She said both, and both are in the summary once.
    assert voiced.rig.summary.count(FIRST) == 1
    assert voiced.rig.summary.count(SECOND) == 1


def test_each_sentence_holds_the_listener_once_for_an_upper_bound(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path)
    voiced.start()
    voiced.until("listening")
    assert voiced.holds() == [
        round(len(FIRST) * HOLD_SECONDS_PER_CHAR + TAIL_SECONDS, 2),
        round(len(SECOND) * HOLD_SECONDS_PER_CHAR + TAIL_SECONDS, 2),
    ]


def test_the_mouth_follows_the_streamed_audio_and_it_counts_as_speaking(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path)
    voiced.start()
    face = voiced.rig.face
    assert face.playing and voiced.rig.model.mouth.level() == 4000.0
    assert face.ticker.muted
    voiced.until("listening")
    assert not face.playing and not face.ticker.muted


def test_the_sentence_is_scrubbed_before_it_leaves_the_machine(tmp_path: Path) -> None:
    said = "Say autobot cancel to stop me."
    voiced = Voiced(tmp_path, answer=said)
    voiced.start()
    voiced.until("listening")
    voice = voiced.rig.face.voice
    scrubbed = scrub(said, voice.wake_phrases, voice.reflexes)
    assert scrubbed == "Say cancel to stop me." != said
    assert voiced.transport.texts == [scrubbed]
    # The summary shows what she said, as it shows every line.
    assert said in voiced.rig.summary


# --- piper speaks (MV-9, MV-17) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("enabled", "tts"), [(False, ""), (True, "no voice chosen"), (True, "loading")]
)
def test_off_or_not_ready_no_request_is_made_and_piper_says_both(
    tmp_path: Path, enabled: bool, tts: str
) -> None:
    voiced = Voiced(tmp_path, enabled=enabled, tts=tts)
    agent = voiced.start()
    voiced.until("listening")
    assert voiced.transport.sent == []
    assert voiced.rig.audio.streamed == []
    assert [line for line in voiced.piper if line[0] in (FIRST, SECOND)] == [
        (FIRST, MOTHER_VOICE),
        (SECOND, MOTHER_VOICE),
    ]
    assert VOICE.format(voice="piper") in voiced.rig.detail
    assert agent.voice == PIPER
    assert not any(line.startswith("voice: fell back") for line in voiced.rig.detail)


# --- the fallback (MV-15, MV-16) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        (Said(status=503, error="tts is busy"), "the server answered 503: tts is busy"),
        (
            Said(error="CUDA out of memory", after=0),
            "the server's voice failed: CUDA out of memory",
        ),
        (Said(late=0.6), "the server's voice took over 0.5 s to start"),
        (Said(gap=True, after=1), "the server's voice stopped: timed out"),
        (Said(cut=True, after=1), "the server's voice ended before it was done"),
    ],
    ids=["503", "error-event", "late-first-chunk", "gap", "cut-after-one-chunk"],
)
def test_a_failure_falls_back_to_piper_for_the_sentence_and_the_rest(
    tmp_path: Path, said: Said, reason: str
) -> None:
    voiced = Voiced(tmp_path, said)
    agent = voiced.start()
    voiced.until("listening")
    detail = voiced.rig.detail
    # One line says why, and the answer's voice is piper from here on.
    assert [line for line in detail if line.startswith("voice: fell back")] == [
        FELL_BACK.format(reason=reason)
    ]
    assert agent.voice == PIPER
    # The struck sentence is said whole by piper, and the next one by piper too.
    assert [line for line in voiced.piper if line[0] in (FIRST, SECOND)] == [
        (FIRST, MOTHER_VOICE),
        (SECOND, MOTHER_VOICE),
    ]
    # No further request was made, and the model was asked once.
    assert voiced.transport.texts == [FIRST]
    assert len(voiced.local.chats) == 1
    assert voiced.transport.open == 0 and len(voiced.in_flight) == 0
    # Each sentence is in the summary once: the struck one is not shown twice.
    assert voiced.rig.summary.count(FIRST) == 1
    assert voiced.rig.summary.count(SECOND) == 1
    assert voiced.rig.troubles == []


def test_a_stream_that_fails_while_it_plays_is_cut_and_said_again_whole(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path, Said(cut=True, after=1))
    voiced.start()
    voiced.until("listening")
    # Nothing of it was left playing: piper said the sentence from its start.
    assert (FIRST, MOTHER_VOICE) in voiced.piper
    assert len(voiced.rig.audio.played) >= 2


def test_the_second_sentences_failure_leaves_the_first_as_the_server_said_it(
    tmp_path: Path,
) -> None:
    voiced = Voiced(
        tmp_path, Said(), Said(status=503, error="tts is not ready: loading")
    )
    voiced.start()
    voiced.until("listening")
    assert voiced.transport.texts == [FIRST, SECOND]
    assert len(voiced.rig.audio.streamed) == 1
    assert [line for line in voiced.piper if line[0] in (FIRST, SECOND)] == [
        (SECOND, MOTHER_VOICE)
    ]
    assert (
        FELL_BACK.format(reason="the server answered 503: tts is not ready: loading")
        in voiced.rig.detail
    )


# --- stop talking, and cancel (MV-13) --------------------------------------------------------


def test_stop_talking_after_the_first_sentence_keeps_only_what_she_said(
    tmp_path: Path,
) -> None:
    third = "Red light passes through."
    voiced = Voiced(tmp_path, answer=f"{FIRST} {SECOND} {third}")
    agent = voiced.start()
    rig = voiced.rig
    # The first sentence plays to its end; the second has begun.
    rig.frames(1.2)
    assert len(rig.audio.streamed) == 2
    # The `quiet` reflex: the face hushes, then the experience is told.
    rig.face.hush()
    agent.quiet()
    rig.frames(FRAME)
    assert agent.stage == "listening"
    assert len(voiced.in_flight) == 0 and voiced.transport.open == 0
    # Her turn is the sentence whose playback ended, as a two-part answer.
    assert [message.role for message in agent.messages] == ["user", "assistant"]
    assert json.loads(agent.messages[-1].content) == {"summary": FIRST, "detail": []}
    # Nothing more is fetched, and nothing more is spoken: the third sentence,
    # fetched while the second played, is dropped with its audio.
    asked = list(voiced.transport.texts)
    rig.frames(3.0)
    assert voiced.transport.texts == asked
    assert len(rig.audio.streamed) == 2 and not rig.face.playing
    assert [
        text for text, _voice in voiced.piper if text in (FIRST, SECOND, third)
    ] == []
    assert len(voiced.local.chats) == 1


def test_stop_talking_before_she_finished_a_sentence_adds_no_turn(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path)
    agent = voiced.start()
    voiced.rig.frames(0.3)
    voiced.rig.face.hush()
    agent.quiet()
    voiced.rig.frames(FRAME)
    assert agent.stage == "listening"
    assert [message.role for message in agent.messages] == ["user"]
    assert len(voiced.in_flight) == 0


def test_the_next_turn_after_stop_talking_is_answered(tmp_path: Path) -> None:
    voiced = Voiced(tmp_path)
    agent = voiced.start()
    voiced.rig.frames(1.2)
    voiced.rig.face.hush()
    agent.quiet()
    voiced.rig.frames(FRAME)
    voiced.rig.hear("and at sunset")
    voiced.rig.frames(2.0)
    voiced.until("listening")
    assert len(voiced.local.chats) == 2
    roles = [message.role for message in voiced.local.chats[1].messages]
    assert roles == ["user", "assistant", "user"]
    # The server speaks again: the fallback of one answer is not the next one's.
    assert agent.voice == SERVER


def test_cancel_closes_everything_and_adds_nothing(tmp_path: Path) -> None:
    voiced = Voiced(tmp_path)
    agent = voiced.start()
    rig = voiced.rig
    rig.frames(1.2)
    before = list(agent.messages)
    # The `cancel` reflex: hush, close what is in flight, end the session.
    rig.face.hush()
    rig.face.in_flight.close_all()
    agent.cancel()
    rig.frames(1.0)
    assert agent.done
    assert len(voiced.in_flight) == 0 and voiced.transport.open == 0
    assert agent.messages == before
    assert [message.role for message in agent.messages] == ["user"]
    assert not rig.face.playing


# --- what stays autobot's (MO-16, MV-25) -------------------------------------------------------


def test_a_confirmation_in_her_session_is_still_in_autobots_voice(
    tmp_path: Path,
) -> None:
    question = "This may cost a few cents. Ask?"
    extra = (
        '\n[[agents]]\nname = "question"\nmodel = "gemini"\nconfirm_request = true\n'
        f'confirm_request_question = "{question}"\n'
    )
    handoff = {"agent": "question", "query": "how far is the moon"}
    voiced = Voiced(
        tmp_path,
        answer="I will ask.",
        extra=extra,
        gemini=FakeModel(answer='{"summary": "It is far.", "detail": []}'),
    )
    voiced.local.replies = [reply("I will ask.", handoff=handoff)]
    agent = voiced.start("how far is the moon")
    voiced.until("confirming")
    voiced.rig.frames(1.0)
    # The question is piper's, in autobot's voice, and never went to the server.
    assert (question, REFLEX_VOICE) in voiced.piper
    assert question not in voiced.transport.texts
    assert voiced.transport.texts == ["I will ask."]
    # Yes: the handed-off answer is hers to speak, in the server's voice (MV-9).
    voiced.rig.hear("yes")
    voiced.until("listening")
    assert voiced.transport.texts == ["I will ask.", "It is far."]
    assert [text for text, _voice in voiced.piper if text == "It is far."] == []
    assert agent.voice == SERVER


def test_a_stream_speaker_is_a_speaker_that_waits_for_its_request(
    tmp_path: Path,
) -> None:
    voiced = Voiced(tmp_path)
    face = voiced.rig.face
    speaker = StreamSpeaker(FIRST)
    speaker.start(face)
    # Shown and queued, and nothing sent until the agent releases it.
    assert FIRST in voiced.rig.summary and voiced.transport.sent == []
    assert not speaker.requested and not speaker.done
    speaker.release_request(face)
    speaker.release_request(face)
    assert voiced.transport.texts == [FIRST] and speaker.sent == FIRST
    speaker.tick(face)
    assert speaker.stream_done and speaker.played_at is not None
    assert speaker.persona == PERSONA_MOTHER and not speaker.fallback_reason
    voiced.rig.frames(1.2)
    speaker.tick(face)
    assert speaker.done and not speaker.error
