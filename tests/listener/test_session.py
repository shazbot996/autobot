"""`autobot.listener.session`: the session's stream, on fakes (edge control plane plan step 7).

No microphone, no speaker, no network: the transcriber, the server's
client, the acknowledgement and the clock are fakes.
"""

from __future__ import annotations

import io
import wave
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from autobot.config import DEFAULT_REFLEXES, REFLEX_CANCEL
from autobot.listener import service
from autobot.listener.detector import Frame, WakeEvent
from autobot.listener.engines.text_match import Transcript
from autobot.listener.events import Event, ReflexEvent, TurnEvent, to_json_line
from autobot.listener.reflex import HeardStretch, ReflexListener
from autobot.listener.service import Pipeline, RecentAudio, Speaking
from autobot.listener.session import (
    LEASE_SECONDS,
    LOCAL_SOURCE,
    SessionCapture,
    SttClient,
    wav_bytes,
)
from autobot.listener.vad import SpeechGate
from autobot.server.client import ServerUnavailable
from autobot.server.contract import SttResponse
from server.server_fakes import FakeTransport, client_on

from .conftest import FIXED_TIME, FRAME_SAMPLES, SAMPLE_RATE

FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
MODEL = "large-v3-turbo"
# Five quiet frames, four of speech and eight quiet: the default gate ends
# the stretch on its fifteenth frame.
SPOKEN = [0.0] * 5 + [1.0] * 4 + [0.0] * 8


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class ScriptedVad:
    def __init__(self, scores: list[float]):
        self._scores = list(scores)

    def probability(self, frame: Frame) -> float:
        return self._scores.pop(0) if self._scores else 0.0

    def reset(self) -> None:
        return None


class TextsTranscriber:
    """The reflex listener's `tiny.en`: hears the given texts in turn."""

    def __init__(self, *texts: str):
        self._texts = list(texts)
        self.calls = 0

    def transcribe(self, samples: npt.NDArray[np.float32], hint: str) -> Transcript:
        self.calls += 1
        return Transcript(text=self._texts.pop(0), score=0.9)


class WakeOnce:
    """A model-scored detector (as `openwakeword` is): fires once, at the first stretch's end."""

    phrase = "autobot"
    kind = "openwakeword"

    def __init__(self, target: str = "other", on: int = 1) -> None:
        self._target = target
        self._on = on
        self._ended = 0

    def feed(self, frame: Frame) -> WakeEvent | None:
        return None

    def end_of_speech(self) -> WakeEvent | None:
        self._ended += 1
        if self._ended != self._on:
            return None
        return WakeEvent("autobot", self._target, self.kind, 0.9, FIXED_TIME)

    def reset(self) -> None:
        return None


class FakeStt:
    """The server's client: answers each stretch, or fails; keeps what it was sent."""

    def __init__(self, *texts: str, error: str = "") -> None:
        self._texts = list(texts)
        self.error = error
        self.sent: list[tuple[bytes, float, tuple[str, ...]]] = []
        self.during: list[object] = []

    def stt(
        self, audio: bytes, seconds: float, hints: Iterable[str] = ()
    ) -> SttResponse:
        self.sent.append((audio, seconds, tuple(hints)))
        for call in self.during:
            assert callable(call)
            call()
        if self.error:
            raise ServerUnavailable(self.error)
        return SttResponse(self._texts.pop(0), "en", (), seconds, 0.2, MODEL)


class FakeAck:
    def __init__(self, clock: FakeClock, seconds: float):
        self._clock = clock
        self._seconds = seconds

    def play(self) -> float:
        return self._clock() + self._seconds


class Rig:
    """A listener on fakes, frame by frame, with the session's capture wired in."""

    def __init__(
        self,
        texts: tuple[str, ...],
        client: SttClient | None,
        *,
        cancel: Callable[[], object] = lambda: None,
        ack_seconds: float | None = None,
        wake_on: int = 1,
        scores: list[float] | None = None,
    ) -> None:
        self.clock = FakeClock()
        self.logged: list[str] = []
        self.transcriber = TextsTranscriber(*texts)
        target = "ack" if ack_seconds is not None else "other"
        pipeline = Pipeline(
            SpeechGate(ScriptedVad(scores or SPOKEN * 4)), [WakeOnce(target, wake_on)]
        )
        gate = pipeline.default_gate()
        self.session = SessionCapture(
            sample_rate=SAMPLE_RATE,
            frame_seconds=FRAME_SECONDS,
            client=client,
            hints=("autobot", "echo"),
            pre_roll_frames=gate.pre_roll_frames,
            clock=lambda: FIXED_TIME,
            monotonic=self.clock,
            log=self.logged.append,
            cancel=cancel,
        )
        self.reflexes = ReflexListener(
            gate,
            self.transcriber,
            ["autobot"],
            DEFAULT_REFLEXES,
            clock=lambda: FIXED_TIME,
            monotonic=self.clock,
            on_stretch=self.session.heard,
        )
        self.published: list[Event] = []
        self.listening = service.Listening(
            pipeline,
            RecentAudio(clock=lambda: FIXED_TIME),
            Speaking(self.clock),
            self.published.append,
            reflexes=self.reflexes,
            reflex_gate=gate,
            ack=(FakeAck(self.clock, ack_seconds) if ack_seconds is not None else None),
            session=self.session,
        )
        self.count = 0

    def feed(self, frames: int) -> None:
        """Frames one frame apart; frame `n` holds the value `n`."""
        for _ in range(frames):
            self.clock.now += FRAME_SECONDS
            frame = np.full(FRAME_SAMPLES, self.count, dtype=np.int16)
            self.count += 1
            self.listening.frame(frame, self.clock.now)

    def stretch(self) -> None:
        """One spoken stretch, transcribed, and the frames after it."""
        self.feed(15)
        self.reflexes.work(timeout=0.0)
        self.feed(len(SPOKEN) - 15)

    def turns(self) -> list[TurnEvent]:
        """The turns published, without their latency, which `latencies` gives."""
        return [
            replace(event, latency_ms=None)
            for event in self.published
            if isinstance(event, TurnEvent)
        ]

    def latencies(self) -> list[int | None]:
        return [
            event.latency_ms for event in self.published if isinstance(event, TurnEvent)
        ]


def sent_frames(audio: bytes) -> npt.NDArray[np.int16]:
    with wave.open(io.BytesIO(audio)) as reader:
        assert reader.getframerate() == SAMPLE_RATE
        assert reader.getnchannels() == 1
        assert reader.getsampwidth() == 2
        return np.frombuffer(reader.readframes(reader.getnframes()), "<i2")


def test_a_stretch_after_the_wake_goes_to_the_server_and_the_waking_one_never_does() -> (
    None
):
    client = FakeStt("Echo that.")
    rig = Rig(("autobot", "echo that"), client)
    # The waking stretch: the wake opens the session.
    rig.stretch()
    assert rig.session.is_open
    rig.session.keep(stt_ready=True)
    rig.session.work(timeout=0.0)
    assert client.sent == []
    # The next stretch, said in the session, goes to `/v1/stt` with the hints.
    rig.stretch()
    assert rig.session.work(timeout=0.0)
    rig.feed(1)
    assert len(client.sent) == 1
    audio, seconds, hints = client.sent[0]
    samples = sent_frames(audio)
    # Only the second stretch's frames: none of the first's 17 frames.
    assert samples.min() >= len(SPOKEN)
    assert seconds == pytest.approx(len(samples) / SAMPLE_RATE)
    assert hints == ("autobot", "echo")
    assert rig.turns() == [
        TurnEvent(2, "Echo that.", f"server:{MODEL}", FIXED_TIME),
    ]
    # One local transcription per stretch: the server's answer replaced none.
    assert rig.transcriber.calls == 2
    assert rig.session.server_turns == 1


def test_with_stt_off_the_turn_is_the_reflex_listeners_local_transcript() -> None:
    client = FakeStt("never asked")
    rig = Rig(("autobot", "echo that"), client)
    rig.stretch()
    rig.session.keep(stt_ready=False)
    rig.stretch()
    rig.session.work(timeout=0.0)
    assert client.sent == []
    assert rig.turns() == [TurnEvent(2, "echo that", LOCAL_SOURCE, FIXED_TIME)]
    # From the stretch's last voiced frame to the publish (MO-12).
    (latency,) = rig.latencies()
    assert latency is not None and latency > 0
    assert LOCAL_SOURCE == "local:tiny.en"
    assert rig.transcriber.calls == 2


def test_without_a_client_stt_enabled_off_nothing_is_sent_even_when_ready() -> None:
    rig = Rig(("autobot", "echo that"), None)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    assert not rig.session.sends
    rig.stretch()
    assert rig.turns() == [TurnEvent(2, "echo that", LOCAL_SOURCE, FIXED_TIME)]


def test_after_session_close_nothing_more_is_sent_or_published() -> None:
    client = FakeStt("Echo that.", "And this.")
    rig = Rig(("autobot", "echo that", "and this"), client)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    rig.stretch()
    # Closed before the worker sent the stretch: it is never sent.
    assert rig.session.close("the face closed it")
    rig.session.work(timeout=0.0)
    assert client.sent == []
    rig.stretch()
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert client.sent == []
    assert rig.turns() == []
    assert "session closed: the face closed it" in rig.logged


def test_an_answer_that_arrives_after_the_close_is_dropped() -> None:
    client = FakeStt("Echo that.")
    rig = Rig(("autobot", "echo that"), client)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    rig.stretch()
    client.during.append(lambda: rig.session.close("the face closed it"))
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert len(client.sent) == 1
    assert rig.turns() == []


def test_session_close_closes_the_stt_request_in_flight(tmp_path: Path) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    rig = Rig(("autobot", "echo that"), client, cancel=client.in_flight.close_all)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    rig.stretch()
    # The face closes the session while the server has the stretch.
    transport.on_send = lambda sent: rig.session.close("the face closed it")
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert transport.paths() == ["/v1/stt"]
    (connection,) = transport.connections
    assert connection.shut
    assert len(client.in_flight) == 0
    # Closed, not failed: no turn, and no fall-back to the local transcript.
    assert rig.turns() == []
    assert not any("fell back" in line for line in rig.logged)


def test_a_server_that_fails_falls_back_to_the_local_transcript_at_once() -> None:
    client = FakeStt(error="the server is away: timed out")
    rig = Rig(("autobot", "echo that"), client)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    rig.stretch()
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert len(client.sent) == 1
    assert rig.turns() == [TurnEvent(2, "echo that", LOCAL_SOURCE, FIXED_TIME)]
    assert "stt fell back to tiny.en: the server is away: timed out" in rig.logged
    # The log carries the reason, never what was said.
    assert not any("echo" in line for line in rig.logged)
    assert rig.session.fell_back == 1


def test_a_reflex_in_the_session_is_never_a_turn_nor_sent() -> None:
    client = FakeStt("never asked")
    rig = Rig(("autobot", "autobot cancel"), client)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    rig.stretch()
    rig.session.work(timeout=0.0)
    assert client.sent == []
    assert rig.turns() == []
    reflexes = [event for event in rig.published if isinstance(event, ReflexEvent)]
    assert [event.action for event in reflexes] == [REFLEX_CANCEL]


def test_nothing_said_before_the_wake_is_a_turn_and_a_keep_opens_no_session() -> None:
    client = FakeStt("never asked")
    rig = Rig(("echo that", "autobot"), client, wake_on=2)
    # Said before any wake: no session is open, and a keep opens none.
    rig.stretch()
    assert not rig.session.is_open
    assert not rig.session.keep(stt_ready=True)
    # The wake: its own stretch is not a turn either.
    rig.stretch()
    assert rig.session.is_open
    assert rig.logged == ["session opened on the wake"]
    rig.session.keep(stt_ready=True)
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert client.sent == []
    assert rig.turns() == []


def test_a_stretch_heard_over_the_acknowledgement_is_never_a_turn() -> None:
    client = FakeStt("never asked")
    rig = Rig(("autobot", "echo that"), client, ack_seconds=3.0)
    rig.stretch()
    rig.session.keep(stt_ready=True)
    assert rig.listening.speaking.closed
    # "echo that" said while "Yes?" plays: heard by the reflex listener only.
    rig.stretch()
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert client.sent == []
    assert rig.turns() == []


def test_a_stretch_said_as_the_gate_reopens_is_sent_without_the_quiet_before_it() -> (
    None
):
    client = FakeStt("Echo that.")
    # The wake's stretch ends on frame 15 (index 14); speech starts again on
    # index 19, so its three frames of pre-roll are indices 16 to 18.
    scores = SPOKEN[:15] + [0.0] * 4 + [1.0] * 4 + [0.0] * 8
    rig = Rig(("autobot", "echo that"), client, ack_seconds=0.0, scores=scores)
    rig.feed(15)
    rig.reflexes.work(timeout=0.0)
    rig.session.keep(stt_ready=True)
    assert rig.listening.speaking.closed
    # The tail is 0.25 s: indices 15 to 17 are heard with the gate closed.
    rig.feed(3)
    assert rig.listening.speaking.closed
    rig.feed(11)
    assert not rig.listening.speaking.closed
    rig.reflexes.work(timeout=0.0)
    rig.feed(1)
    rig.session.work(timeout=0.0)
    rig.feed(1)
    assert [turn.transcriber for turn in rig.turns()] == [f"server:{MODEL}"]
    samples = sent_frames(client.sent[0][0])
    # The pre-roll heard while the gate was closed is left out; the rest is sent.
    assert samples.min() == 18
    assert samples.max() == 28


def test_the_lease_lapses_without_a_keep_and_a_keep_renews_it() -> None:
    clock = FakeClock()
    logged: list[str] = []
    session = SessionCapture(
        sample_rate=SAMPLE_RATE,
        frame_seconds=FRAME_SECONDS,
        monotonic=clock,
        log=logged.append,
    )
    session.woke()
    clock.now += LEASE_SECONDS - 1.0
    assert session.keep(stt_ready=False)
    clock.now += LEASE_SECONDS - 1.0
    session.drain()
    assert session.is_open
    clock.now += 1.0
    session.drain()
    assert not session.is_open
    assert logged[-1] == f"session closed: no session keep for {LEASE_SECONDS:g} s"
    assert not session.keep(stt_ready=True)


def test_a_session_opens_with_stt_not_ready_until_the_face_says_so() -> None:
    session = SessionCapture(
        sample_rate=SAMPLE_RATE, frame_seconds=FRAME_SECONDS, client=FakeStt()
    )
    session.woke()
    assert not session.sends
    session.keep(stt_ready=True)
    assert session.sends
    session.close("the face closed it")
    session.woke()
    assert not session.sends


def heard(stretch: int, ended_at: float, text: str, frames: int = 10) -> HeardStretch:
    samples = tuple(np.zeros(FRAME_SAMPLES, np.int16) for _ in range(frames))
    return HeardStretch(stretch, samples, ended_at, text, reflex=False)


def test_a_stretch_waits_for_a_late_wake_within_the_margin() -> None:
    clock = FakeClock()
    session = SessionCapture(
        sample_rate=SAMPLE_RATE,
        frame_seconds=FRAME_SECONDS,
        wake_margin=0.32,
        clock=lambda: FIXED_TIME,
        monotonic=clock,
    )
    session.woke(90.0)
    session.heard(heard(4, 100.0, "autobot echo"))
    clock.now = 100.1
    assert session.drain() == []
    # A wider detector gate fires after the reflex listener's has ended.
    session.woke(100.2)
    clock.now = 100.4
    assert session.drain() == []
    session.heard(heard(5, 101.0, "echo that"))
    clock.now = 101.4
    assert session.drain() == [TurnEvent(5, "echo that", LOCAL_SOURCE, FIXED_TIME)]


def test_turns_are_published_in_the_order_of_their_stretches() -> None:
    clock = FakeClock()
    client = FakeStt("First.")
    session = SessionCapture(
        sample_rate=SAMPLE_RATE,
        frame_seconds=FRAME_SECONDS,
        client=client,
        clock=lambda: FIXED_TIME,
        monotonic=clock,
    )
    session.woke(90.0)
    session.keep(stt_ready=True)
    session.heard(heard(3, 95.0, "first"))
    assert session.drain() == []
    session.keep(stt_ready=False)
    session.heard(heard(4, 96.0, "second"))
    # The local turn waits for the server's answer to the stretch before it.
    assert session.drain() == []
    session.work(timeout=0.0)
    assert session.drain() == [
        TurnEvent(3, "First.", f"server:{MODEL}", FIXED_TIME),
        TurnEvent(4, "second", LOCAL_SOURCE, FIXED_TIME),
    ]


def test_a_stretch_with_no_words_is_not_a_turn() -> None:
    clock = FakeClock()
    session = SessionCapture(
        sample_rate=SAMPLE_RATE, frame_seconds=FRAME_SECONDS, monotonic=clock
    )
    session.woke(90.0)
    session.heard(heard(3, 95.0, "  "))
    assert session.drain() == []


def test_the_wav_is_16_khz_mono_16_bit() -> None:
    frames = [np.full(FRAME_SAMPLES, 7, np.int16), np.full(FRAME_SAMPLES, -7, np.int16)]
    samples = sent_frames(wav_bytes(frames, SAMPLE_RATE))
    assert len(samples) == 2 * FRAME_SAMPLES
    assert samples[0] == 7 and samples[-1] == -7


def test_the_turn_line() -> None:
    line = to_json_line(TurnEvent(9, "Echo that.", f"server:{MODEL}", FIXED_TIME, 840))
    # How long ago the owner stopped speaking, before when it was published (MO-12).
    assert line == (
        '{"event": "turn", "stretch": 9, "text": "Echo that.", '
        f'"transcriber": "server:{MODEL}", "latency_ms": 840, '
        '"source": "room", "at": "2026-11-25T21:30:00.500+00:00"}'
    )
    # A turn whose last voiced frame is not known leaves the key out.
    plain = to_json_line(TurnEvent(9, "Echo that.", f"server:{MODEL}", FIXED_TIME))
    assert "latency_ms" not in plain
