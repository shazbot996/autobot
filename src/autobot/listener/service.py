"""The listener service: `python -m autobot.listener`.

Main loop: load the configuration, build one detector per `[[wake_phrases]]`
entry, take the microphone's frames from the fan-out, gate them through the
VAD, feed the detectors, publish every `WakeEvent`, and speak the
acknowledgement.

**One capture, fanned out.** The microphone is opened once, here
(`autobot.listener.fanout`). A capture thread reads it and offers every frame
to each consumer's own bounded queue, which drops its oldest frame when full
and counts it; the capture never waits on a consumer. The consumers are the
wake pipeline (`wake`), the rolling buffer of `RecentAudio` (`recent`) and
the level publisher (`level`), all three drained on the main loop. The level
publisher publishes a `level` event for the latest frame each time round the
loop, a hold included. When the listener stops, and every ten minutes while
it runs, the log gets one line per consumer with its count of dropped frames,
and one for the reflex listener's queue (`reflex`).

**Reflexes.** The reflex listener (`autobot.listener.reflex`) is given each
frame the wake pipeline takes, with the frame's VAD score, and cuts its own
stretches by it with the default margins. A stretch a `text_match` detector
transcribed whole is not transcribed again; any other goes to the reflex
listener's own queue and is transcribed with the shared `tiny.en` on a
thread of its own. Its `transcript` lines (kind `reflex`) and `reflex`
events are published from the main loop, each time round and after each
frame's wakes. It hears every frame, while the speaking gate is closed too
(see "The speaking gate" below).

**The session's stream.** A wake opens a session (`autobot.listener.session`),
which the face keeps open with `session keep` and closes with `session
close` (see "Requests" below). Each stretch the reflex listener transcribes
is handed to the session's capture, which publishes the stretches said in
the session as `turn` events: sent to the inference server's `/v1/stt` when
`[server] stt_enabled` is true and the face says its `stt` is ready, the
reflex listener's own `tiny.en` transcript otherwise. A reflex, the stretch
a wake fired in, and a stretch heard while the speaking gate was closed are
never turns.

`Pipeline` is the frame path, gate then detectors, on its own. The service
and the fixture tests both drive detectors through `Pipeline.process`, so the
tests exercise the path the microphone takes.

The only network connection the process opens is the session's request to
`/v1/stt` on the configured inference server, a machine of the owner's on
the house LAN, with the audio of a stretch said after a wake (CONSTRAINTS.md
CN-1 item 3); with `[server] stt_enabled` false it opens none. The wake path
never waits on it. All models are local files and the offline environment is
set before any speech library is imported (CN-1, CN-2).

Exit status: 0 after SIGTERM or SIGINT; 1 for a fault that may pass (the audio
device); 2 for one that will not (configuration, a missing model, the wrong
host, a listener already running). The systemd unit restarts on 1, not on 2.

Set `AUTOBOT_LISTENER_DEBUG=1` to log what the detectors heard. It is off by
default: the log would otherwise hold a transcript of the room.

**Stretches and their scores.** A *stretch* is one stretch of speech as the
pipeline's stretch gate lets it through: the pre-roll frames from just before
the speech, the speech, and the quiet frames that end it. The stretch gate is
the gate with the longest pre-roll and the longest hangover any detector asks
for (`Pipeline.stretch_gate`). With one detector kind configured it is that
kind's own gate: 3 frames before and 6 after for `text_match`, 12 and 10 for
`openwakeword`. With both kinds configured it is the `openwakeword` gate,
whose stretches contain the shorter ones the `text_match` detector is fed.
Each stretch gets the next identifier, a counter that starts at 1 with each
listener run, and one `ScoreEvent` per detector (`autobot.listener.events`
gives the line and what `score` is). A stretch is scored when it ends, or
just before the first wake event inside it, whichever comes first, so its
score events are always published before a wake it causes. A wake whose
acknowledgement is spoken ends its stretch there: the audio captured while
the speaking gate is closed reaches no detector, and speech that goes on
afterwards is a new stretch. A stretch the reflex listener ends while the
gate is closed takes the next identifier for itself, so that no stretch of
the pipeline shares it.

**Transcripts.** Each transcription a detector makes (a `text_match`
detector's `last_transcript`) is published as a `TranscriptEvent` on the
socket, stamped with the identifier of the stretch it belongs to, in the
frame it is made and before that frame's score and wake events. It never
reaches the log; only the debug switch above logs what was heard.

**What is kept in memory, and the snapshot.** For the live monitor (studio
spec rule TS-9) `RecentAudio` keeps the audio of the last five scored
stretches, each with its pre-roll (at most the last `MAX_STRETCH_SECONDS` of
a stretch longer than that), and the last ten seconds of microphone frames
(125 of them, from the `recent` consumer), as int16 samples and nothing else. Neither is ever written
anywhere by the listener on its own. `python -m autobot.listener.control
snapshot` asks for one of them:

1. It writes `run/snapshot.request`, holding a stretch identifier or the word
   `buffer`, and sends the listener `SIGUSR1`.
2. The signal only sets a flag. The main loop sees it before the next frame
   and writes the audio asked for as `run/snapshot.wav` (16 kHz mono 16-bit,
   mode 0600) through a temporary name and `os.replace`, then logs
   "snapshot written". When it cannot (the stretch is no longer among the
   five held, nothing has been heard yet, the request is unreadable) it
   writes the one-line reason to `run/snapshot.error` the same way and logs
   "snapshot refused". Either way it removes the request file.

The three `run/snapshot.*` files are removed when the listener starts and
when it stops.

**The speaking gate** (`Speaking`, edge control plane spec EC-13). While
sound plays that the listener must not take for a command, the gate is
closed: while its own acknowledgement plays, while another process's hold
runs, and for `ACK_TAIL_SECONDS` after either. The acknowledgement is
started without waiting (`Acknowledgement.play`), so the main loop goes on
taking frames while it plays. While the gate is closed, each frame is still
scored by the VAD and given to the reflex listener, whose `transcript` and
`reflex` lines are published, and still goes to the rolling buffer; no
detector hears it, so no score, wake or detector transcript is published.
That is barge-in: a reflex said over the listener's own speech, or over the
face's, is heard. The pipeline's open stretch ends where the gate closes.
When the gate reopens, the listener resets the pipeline, as it did after its
acknowledgement, and the frame goes through the pipeline again.
`Listening` is that frame path.

**Requests.** Every request to the listener but the snapshot goes through
the request directory, `run/listener.requests/`:

1. `python -m autobot.listener.control` writes the request as one file of
   its own, `<time>-<pid>.request`, under a temporary name first and renamed
   into place, so the listener never reads half of one. It holds one line:
   `hold S`, `session keep ready`, `session keep off` or `session close`. It
   then sends the listener `SIGUSR2`, which means "a request waits".
2. The signal only sets a flag. Before the next frame the main loop takes
   every request waiting, oldest first, and removes each file once taken,
   which is how `control` knows it was. An unreadable or unknown request is
   logged as refused and changes nothing.

The directory's files are removed when the listener starts and when it stops.

**The hold.** Another process that is about to play sound (the face, before
it speaks or plays a recording back) can close the speaking gate for a
while, so the listener does not hear that sound as a wake.
`python -m autobot.listener.control hold --seconds S` asks for it with the
request `hold S` (S more than 0, at most `MAX_HOLD_SECONDS`). The main loop
closes the gate until S + `ACK_TAIL_SECONDS` from now and logs "hold: S s".
An out-of-range request is logged as "hold refused" and leaves the gate as
it was. A new request extends the hold and never shortens it.

**The session.** `session keep ready|off` renews the open session's lease
and says whether the face's watcher holds the server's `stt` job ready;
`session close` closes the session. A session opens only on a wake: a
`session keep` while none is open is logged and changes nothing.
"""

from __future__ import annotations

import contextlib
import os
import signal
import sys
import threading
import time
import wave
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from types import FrameType
from typing import Protocol

import numpy as np

from autobot.config import Config, ConfigError, load_config, resolve_repo_path
from autobot.listener.ack import Acknowledgement, render
from autobot.listener.audio import (
    QUEUE_SECONDS,
    AudioError,
    Microphone,
    WrongHostError,
    require_nuc,
)
from autobot.listener.detector import (
    Clock,
    Detector,
    Frame,
    UnknownKindError,
    WakeEvent,
    build_detector,
    utc_now,
)
from autobot.listener.echo_cancel import require_nodes
from autobot.listener.engines.text_match import Transcriber, shared_transcriber
from autobot.listener.events import (
    SOCKET_PATH,
    SOURCE_ROOM,
    AlreadyRunningError,
    Event,
    EventPublisher,
    ScoreEvent,
    TranscriptEvent,
)
from autobot.listener.fanout import (
    DropReporter,
    FanOut,
    LevelPublisher,
    drop_report,
)
from autobot.listener.models import ModelMissingError, enforce_offline
from autobot.listener.reflex import CONSUMER_REFLEX, ReflexListener
from autobot.listener.session import STT_READY, STT_STATES, SessionCapture
from autobot.listener.sources import SOURCES_SOCKET_PATH, RemoteSource, SourcesServer
from autobot.listener.vad import SileroVad, SpeechGate, VadError
from autobot.server.client import ServerClient
from autobot.server.hints import build_hints

EXIT_OK = 0
EXIT_TRANSIENT = 1
EXIT_PERMANENT = 2

TARGET_ACK = "ack"
DEBUG_ENV_VAR = "AUTOBOT_LISTENER_DEBUG"
# The line `make up` waits for.
READY_MESSAGE = "listening"

READ_TIMEOUT_SECONDS = 0.5
# No audio at all for this long means the input device has gone.
STALLED_SECONDS = 10.0
# Audio is dropped for this long after the acknowledgement ends, so its echo
# in the room is not heard as speech.
ACK_TAIL_SECONDS = 0.25

# The fan-out's consumers, by the names the log gives their dropped frames.
CONSUMER_WAKE = "wake"
CONSUMER_RECENT = "recent"
CONSUMER_LEVEL = "level"

# How many scored stretches are held, and how much microphone audio.
RECENT_STRETCHES = 5
BUFFER_SECONDS = 10.0
# A held stretch keeps at most its last this many seconds: speech that never
# pauses (a radio) must not grow in memory without bound.
MAX_STRETCH_SECONDS = 30.0

# The snapshot hand-off with `autobot.listener.control snapshot`.
SNAPSHOT_REQUEST = Path("run/snapshot.request")
SNAPSHOT_FILE = Path("run/snapshot.wav")
SNAPSHOT_ERROR = Path("run/snapshot.error")
# What the request file holds to ask for the rolling buffer.
SNAPSHOT_BUFFER = "buffer"
SNAPSHOT_SAMPLE_WIDTH = 2

# The request hand-off with `autobot.listener.control`: one file per request.
REQUESTS_DIR = Path("run/listener.requests")
REQUEST_SUFFIX = ".request"
TEMPORARY_SUFFIX = ".tmp"
# The requests, by their first words.
REQUEST_HOLD = "hold"
REQUEST_SESSION = "session"
SESSION_KEEP = "keep"
SESSION_CLOSE = "close"
# The longest hold one request may ask for: a faulty request must not leave
# the listener deaf for long.
MAX_HOLD_SECONDS = 60.0


def log(message: str) -> None:
    """One timestamped line on stdout, which is the listener's log."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"{stamp} listener: {message}", flush=True)


class Pipeline:
    """The frame path: the speech gate, then every detector.

    One VAD scores each frame once. A detector that needs wider margins than
    the gate's (a `gate_margins` attribute: see `autobot.listener.detector`)
    is fed through a gate of its own with those margins, driven by the same
    score. `gate` is the gate the first detector is fed through.

    `stretch_gate` is the gate whose stretches are numbered, scored and kept
    for the live monitor: the one with the longest pre-roll and the longest
    hangover any detector asks for, so that its stretches contain every
    detector's. It is one of the detectors' gates when one has both; else a
    gate of its own. After each `process`, `stretch_frames` holds the frames
    that gate released for the microphone frame, `stretch_ended` says whether
    the frame ended its stretch, and `stretch_scores` gives each detector's
    score for the stretch. `transcripts` holds the `(phrase, kind, text)` of
    each transcription a detector made during the frame, in the order they
    were made; a transcription with no text is left out.

    For the reflex listener (`autobot.listener.reflex`): `probability` is the
    VAD's score for the frame, and `default_gate` makes a gate with the
    default margins to cut stretches by it. `whole_transcript` is the text a
    detector fed through the default margins made of a stretch this frame
    ended, when that was its one transcription of the stretch, made as it
    ended (the last such detector's, with several); else None. An empty text
    still counts: the stretch was transcribed and heard nothing.

    `names` is the `(phrase, kind)` of each detector, in order, for the score
    events; without it the detectors' own `phrase` and `kind` attributes are
    used, where they have them.
    """

    def __init__(
        self,
        gate: SpeechGate,
        detectors: Sequence[Detector],
        names: Sequence[tuple[str, str]] | None = None,
    ):
        self.detectors = tuple(detectors)
        self.names: tuple[tuple[str, str], ...] = (
            tuple(names)
            if names is not None
            else tuple(
                (
                    str(getattr(detector, "phrase", "")),
                    str(getattr(detector, "kind", "")),
                )
                for detector in self.detectors
            )
        )
        # The gate that owns the VAD.
        self._source = gate
        default = (gate.pre_roll_frames, gate.hangover_frames)
        by_margins: dict[tuple[int, int], tuple[SpeechGate, list[Detector]]] = {}
        for detector in self.detectors:
            margins: tuple[int, int] = (
                getattr(detector, "gate_margins", None) or default
            )
            if margins not in by_margins:
                own = gate if margins == default else gate.with_margins(*margins)
                by_margins[margins] = (own, [])
            by_margins[margins][1].append(detector)
        self._routes = tuple(by_margins.values())
        self.gate = self._routes[0][0] if self._routes else gate
        widest = (
            max((pre_roll for pre_roll, _hangover in by_margins), default=default[0]),
            max((hangover for _pre_roll, hangover in by_margins), default=default[1]),
        )
        self._stretch_gate_is_a_route = widest in by_margins
        self.stretch_gate = (
            by_margins[widest][0]
            if self._stretch_gate_is_a_route
            else gate.with_margins(*widest)
        )
        self.stretch_frames: tuple[Frame, ...] = ()
        self.stretch_ended = False
        self._stretch_open = False
        self.transcripts: list[tuple[str, str, str]] = []
        # Per detector (by `id`): its name, and the transcript it held when
        # last checked, so that a new transcription is seen once.
        self._names_by_id = {
            id(detector): name
            for detector, name in zip(self.detectors, self.names, strict=True)
        }
        self._transcripts_seen: dict[int, object] = {
            id(detector): getattr(detector, "last_transcript", None)
            for detector in self.detectors
        }
        # Per detector (by `id`), for the open stretch: the transcript it held
        # when the stretch opened, whether its own gate has ended since, and
        # the score it first fired at.
        self._transcripts_before: dict[int, object] = {}
        self._ended: set[int] = set()
        self._fired: dict[int, float] = {}
        # Per detector (by `id`): transcriptions made since its gate last ended.
        self._made: dict[int, int] = {}
        self.probability = 0.0
        self.whole_transcript: str | None = None
        # Counters for the log: frames seen, frames let through, stretches ended.
        self.frames = 0
        self.voiced_frames = 0
        self.stretches = 0

    def process(self, frame: Frame) -> list[WakeEvent]:
        """Take one microphone frame; return the wake events it completed."""
        probability = self._source.probability(frame)
        self.probability = probability
        self.frames += 1
        self.transcripts = []
        self.whole_transcript = None
        # Every gate first: the stretch's bookkeeping must be in place before
        # a detector hears the frame.
        results = [gate.push_scored(frame, probability) for gate, _ in self._routes]
        stretch = (
            next(
                result
                for (gate, _), result in zip(self._routes, results, strict=True)
                if gate is self.stretch_gate
            )
            if self._stretch_gate_is_a_route
            else self.stretch_gate.push_scored(frame, probability)
        )
        if stretch.frames and not self._stretch_open:
            self._stretch_open = True
            self._transcripts_before = {
                id(detector): getattr(detector, "last_transcript", None)
                for detector in self.detectors
            }
            self._ended = set()
            self._fired = {}
        self.stretch_frames = stretch.frames
        self.stretch_ended = stretch.speech_ended
        events: list[WakeEvent] = []
        for (gate, detectors), result in zip(self._routes, results, strict=True):
            if gate is self.gate:
                self.voiced_frames += len(result.frames)
                self.stretches += result.speech_ended
            for voiced in result.frames:
                for detector in detectors:
                    event = detector.feed(voiced)
                    self._note_transcript(detector)
                    if event is not None:
                        events.append(event)
                        self._fired.setdefault(id(detector), event.score)
            if result.speech_ended:
                for detector in detectors:
                    before = self._made.get(id(detector), 0)
                    event = detector.end_of_speech()
                    self._note_transcript(detector)
                    made = self._made.pop(id(detector), 0)
                    if gate is self._source and before == 0 and made == 1:
                        self.whole_transcript = str(
                            getattr(
                                getattr(detector, "last_transcript", None), "text", ""
                            )
                        )
                    self._ended.add(id(detector))
                    if event is not None:
                        events.append(event)
                        self._fired.setdefault(id(detector), event.score)
        if stretch.speech_ended:
            self._stretch_open = False
        return events

    def _note_transcript(self, detector: Detector) -> None:
        """Record the detector's transcription, if it made one since last checked."""
        key = id(detector)
        transcript = getattr(detector, "last_transcript", None)
        if transcript is None or transcript is self._transcripts_seen.get(key):
            return
        self._transcripts_seen[key] = transcript
        self._made[key] = self._made.get(key, 0) + 1
        text = str(getattr(transcript, "text", ""))
        if text.strip():
            phrase, kind = self._names_by_id[key]
            self.transcripts.append((phrase, kind, text))

    def stretch_scores(self) -> list[float | None]:
        """Each detector's score for the stretch open now, or the one that last ended.

        In the order of `detectors`. A transcribing detector gives the
        confidence of the last transcript it made in the stretch
        (`last_transcript.score`); a model-scored one the highest score of the
        stretch (`last_peak`) once its gate has ended, and before that the
        score it fired at. None when the detector has none of these for the
        stretch.
        """
        scores: list[float | None] = []
        for detector in self.detectors:
            key = id(detector)
            transcript = getattr(detector, "last_transcript", None)
            peak = getattr(detector, "last_peak", None)
            score: float | None = None
            if (
                transcript is not None
                and transcript is not self._transcripts_before.get(key)
            ):
                score = float(transcript.score)
            elif peak is not None and key in self._ended:
                score = float(peak)
            elif key in self._fired:
                score = self._fired[key]
            scores.append(None if score is None else round(score, 3))
        return scores

    def reset(self) -> None:
        """Forget everything buffered: audio was dropped."""
        self._source.reset()
        for gate, _detectors in self._routes:
            gate.reset()
        if not self._stretch_gate_is_a_route:
            self.stretch_gate.reset()
        for detector in self.detectors:
            detector.reset()
        self.stretch_frames = ()
        self.stretch_ended = False
        self._stretch_open = False
        self.transcripts = []
        self._made = {}
        self.whole_transcript = None

    def score(self, frame: Frame) -> float:
        """Score one microphone frame with the VAD alone; return `probability`.

        No gate and no detector takes the frame, and it is not counted among
        the frames the detectors saw: for the reflex listener while the
        speaking gate is closed.
        """
        self.probability = self._source.probability(frame)
        self.transcripts = []
        self.whole_transcript = None
        return self.probability

    def default_gate(self) -> SpeechGate:
        """A new gate, with no VAD, with the default margins and thresholds."""
        return self._source.with_margins(
            self._source.pre_roll_frames, self._source.hangover_frames
        )


def build_pipeline(config: Config, vad: SileroVad | None = None) -> Pipeline:
    """The gate and one detector per configured wake phrase.

    `vad` is the VAD the gate scores with; a new one is loaded when none is given.
    """
    gate = SpeechGate(vad or SileroVad(config.audio.sample_rate))
    detectors = [build_detector(phrase, config.audio) for phrase in config.wake_phrases]
    names = [(phrase.phrase, phrase.kind) for phrase in config.wake_phrases]
    return Pipeline(gate, detectors, names)


@dataclass(frozen=True)
class Stretch:
    """A scored stretch of speech held in memory."""

    identifier: int
    # Its frames, pre-roll first. Shared with the recorder while the stretch
    # is still open, so a stretch scored early by a wake keeps growing.
    frames: deque[Frame]


class RecentAudio:
    """The last few scored stretches and the last seconds of microphone audio.

    The stretches come from the pipeline, through `observe`; the rolling
    buffer from the microphone frames given to `hear`, the `recent` consumer's.

    In memory only: int16 frames, never written anywhere except by
    `write_snapshot`, on request. See the module docstring.
    """

    def __init__(
        self,
        *,
        stretches: int = RECENT_STRETCHES,
        buffer_frames: int = 125,
        max_stretch_frames: int = 375,
        clock: Clock = utc_now,
    ):
        self.stretches: deque[Stretch] = deque(maxlen=stretches)
        self.buffer: deque[Frame] = deque(maxlen=buffer_frames)
        self._max_stretch_frames = max_stretch_frames
        self._clock = clock
        # The frames of the stretch open now, and whether it has been scored.
        self._open: deque[Frame] | None = None
        self._scored = False
        self.next_identifier = 1

    @classmethod
    def for_config(cls, config: Config) -> RecentAudio:
        """Sized for the configured frames: ten seconds, and the stretch cap."""
        per_second = config.audio.sample_rate / config.audio.frame_samples
        return cls(
            buffer_frames=round(BUFFER_SECONDS * per_second),
            max_stretch_frames=round(MAX_STRETCH_SECONDS * per_second),
        )

    def observe(
        self, pipeline: Pipeline, frame: Frame, events: Sequence[WakeEvent]
    ) -> list[ScoreEvent]:
        """Take in what `pipeline.process(frame)` just did.

        Returns the score events of a stretch that this frame ended, or that a
        wake event in `events` scores early: publish them before `events`.
        The frame itself goes to the rolling buffer through `hear`, not here.
        """
        if pipeline.stretch_frames:
            if self._open is None:
                self._open = deque(maxlen=self._max_stretch_frames)
                self._scored = False
            self._open.extend(pipeline.stretch_frames)
        scores: list[ScoreEvent] = []
        if (
            self._open is not None
            and not self._scored
            and (pipeline.stretch_ended or events)
        ):
            identifier = self.next_identifier
            self.next_identifier += 1
            self._scored = True
            self.stretches.append(Stretch(identifier, self._open))
            at = self._clock()
            scores = [
                ScoreEvent(phrase, kind, score, identifier, at)
                for (phrase, kind), score in zip(
                    pipeline.names, pipeline.stretch_scores(), strict=True
                )
            ]
        if pipeline.stretch_ended:
            self._open = None
        return scores

    def hear(self, frame: Frame) -> None:
        """Take one microphone frame into the rolling buffer."""
        self.buffer.append(frame)

    def open_identifier(self) -> int:
        """The identifier of the stretch open now, or of the next one to open.

        That is the identifier the stretch has once scored, or will be given
        when it is scored. Ask before `observe` takes the frame in.
        """
        if self._open is not None and self._scored:
            return self.next_identifier - 1
        return self.next_identifier

    def transcript_events(self, pipeline: Pipeline) -> list[TranscriptEvent]:
        """The transcriptions `pipeline.process` just made, as events.

        Stamped with `open_identifier()`: call it before `observe`.
        """
        if not pipeline.transcripts:
            return []
        identifier = self.open_identifier()
        at = self._clock()
        return [
            TranscriptEvent(phrase, kind, text, identifier, at)
            for phrase, kind, text in pipeline.transcripts
        ]

    def reset(self) -> None:
        """Audio was dropped: the open stretch ends here. What is held stays."""
        self._open = None

    def skip_identifier(self) -> None:
        """A stretch only the reflex listener heard took the next identifier.

        Call it with no stretch open (after `reset`): the pipeline's next
        stretch is given the identifier after it.
        """
        self.next_identifier += 1

    def identifiers(self) -> list[int]:
        """The identifiers of the stretches held, oldest first."""
        return [stretch.identifier for stretch in self.stretches]

    def stretch_audio(self, identifier: int) -> Frame | None:
        """The samples of a held stretch, pre-roll included; None when not held."""
        for stretch in self.stretches:
            if stretch.identifier == identifier:
                return np.concatenate(list(stretch.frames))
        return None

    def buffer_audio(self) -> Frame | None:
        """The samples of the rolling buffer; None when it is empty."""
        return np.concatenate(list(self.buffer)) if self.buffer else None


type Publish = Callable[[Event], object]


def step(
    pipeline: Pipeline,
    recent: RecentAudio,
    frame: Frame,
    publish: Publish,
    *,
    reflexes: ReflexListener | None = None,
    captured_at: float | None = None,
) -> list[WakeEvent]:
    """One microphone frame through the pipeline, with its events published.

    The frame's transcript events are published first, the detectors' and
    then the reflex listener's transcript of a stretch it took over from
    them; then a stretch's score events, then the wake events of the same
    frame, and last what the reflex listener has ready (`ReflexListener.drain`).
    `captured_at` is the monotonic time the frame was captured, for the
    reflex listener's `latency_ms`. Returns the wake events.
    """
    events = pipeline.process(frame)
    for transcript in recent.transcript_events(pipeline):
        publish(transcript)
    if reflexes is not None:
        for transcript in reflexes.hear(
            frame,
            pipeline.probability,
            recent.open_identifier(),
            pipeline.whole_transcript,
            captured_at,
        ):
            publish(transcript)
    for score in recent.observe(pipeline, frame, events):
        publish(score)
    for event in events:
        publish(event)
    if reflexes is not None:
        for ready in reflexes.drain():
            publish(ready)
    return events


class SnapshotError(Exception):
    """A snapshot cannot be written. The message is one line."""


def write_snapshot(
    recent: RecentAudio, request: str, path: Path, sample_rate: int
) -> str:
    """Write the audio `request` names to `path` as a WAV; say what was written.

    `request` is a stretch identifier or `buffer`. The file appears whole or
    not at all: it is written under a temporary name and renamed into place.
    """
    wanted = request.strip()
    if wanted == SNAPSHOT_BUFFER:
        samples = recent.buffer_audio()
        what = "the rolling buffer"
        if samples is None:
            raise SnapshotError("the listener has heard no audio yet")
    else:
        try:
            identifier = int(wanted)
        except ValueError:
            raise SnapshotError(
                f"bad snapshot request {wanted[:40]!r}: "
                f"expected a stretch identifier or {SNAPSHOT_BUFFER!r}"
            ) from None
        samples = recent.stretch_audio(identifier)
        what = f"stretch {identifier}"
        if samples is None:
            held = recent.identifiers()
            holds = f"stretches {held[0]} to {held[-1]}" if held else "no stretches"
            gone = (
                "no longer held" if identifier < recent.next_identifier else "not held"
            )
            raise SnapshotError(
                f"stretch {identifier} is {gone}: the listener holds {holds}"
            )
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle, wave.open(handle, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(SNAPSHOT_SAMPLE_WIDTH)
        wav.setframerate(sample_rate)
        wav.writeframes(samples.astype("<i2").tobytes())
    os.replace(temporary, path)
    return f"{what} ({len(samples) / sample_rate:.2f} s)"


def snapshot_paths(run_dir: Path) -> tuple[Path, Path, Path]:
    """The request, WAV and error files of the snapshot hand-off in `run_dir`."""
    return (
        run_dir / SNAPSHOT_REQUEST.name,
        run_dir / SNAPSHOT_FILE.name,
        run_dir / SNAPSHOT_ERROR.name,
    )


def clear_snapshot_files(run_dir: Path) -> None:
    """Remove what a snapshot hand-off left in `run_dir`."""
    for path in snapshot_paths(run_dir):
        for leftover in (path, path.with_name(path.name + ".tmp")):
            with contextlib.suppress(OSError):
                leftover.unlink()


@contextlib.contextmanager
def snapshot_files_cleared(run_dir: Path) -> Iterator[None]:
    """Clear the snapshot files on the way in and on the way out."""
    clear_snapshot_files(run_dir)
    try:
        yield
    finally:
        clear_snapshot_files(run_dir)


def answer_snapshot_request(
    recent: RecentAudio, sample_rate: int, run_dir: Path
) -> None:
    """Do what `snapshot.request` in `run_dir` asks: the WAV, or the error file.

    Never raises: a snapshot that fails must not stop the listener.
    """
    request_path, wav_path, error_path = snapshot_paths(run_dir)
    try:
        try:
            request = request_path.read_text(errors="replace")
        except OSError:
            raise SnapshotError("no snapshot request was found") from None
        written = write_snapshot(recent, request, wav_path, sample_rate)
    except (SnapshotError, OSError) as error:
        reason = (
            str(error)
            if isinstance(error, SnapshotError)
            else f"cannot write {SNAPSHOT_FILE}: {error.strerror}"
        )
        log(f"snapshot refused: {reason}")
        with contextlib.suppress(OSError):
            temporary = error_path.with_name(error_path.name + ".tmp")
            temporary.write_text(reason + "\n")
            os.replace(temporary, error_path)
    else:
        with contextlib.suppress(OSError):
            error_path.unlink()
        log(f"snapshot written: {written}")
    with contextlib.suppress(OSError):
        request_path.unlink()


class Speaking:
    """The speaking gate: until when sound plays that no detector may hear.

    `close_until(T)` closes it until `ACK_TAIL_SECONDS` after the monotonic
    time T, the end of the acknowledgement; `extend(S)`, a hold, until
    S + `ACK_TAIL_SECONDS` from now. Either leaves it closed for longer when
    it already is: a closing never shortens it. `closed` says whether it is
    closed now; `reopened()` is true once, at the first call after it has
    opened again.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._until: float | None = None

    def close_until(self, ends_at: float) -> None:
        until = ends_at + ACK_TAIL_SECONDS
        if self._until is None or until > self._until:
            self._until = until

    def extend(self, seconds: float) -> None:
        self.close_until(self._clock() + seconds)

    @property
    def closed(self) -> bool:
        return self._until is not None and self._clock() < self._until

    def reopened(self) -> bool:
        if self._until is None or self._clock() < self._until:
            return False
        self._until = None
        return True


class AckPlayer(Protocol):
    """What `Listening` plays on a wake: `Acknowledgement`, or a fake."""

    def play(self) -> float:
        """Start playing without waiting; return the monotonic time it ends."""
        ...


class Listening:
    """The main loop's path for one microphone frame, through the speaking gate.

    While `speaking` is open, the frame goes through `step`. When it gave a
    wake whose target is `ack`, the acknowledgement is started and the gate
    closed until it has ended; when it cannot be played, for the tail only.

    While the gate is closed, the frame is scored by the VAD alone
    (`Pipeline.score`) and given to the reflex listener, and what the reflex
    listener has ready is published; nothing else is. On the first such frame
    the pipeline's open stretch ends (`RecentAudio.reset`). A stretch the
    reflex listener ends while the gate is closed takes the next identifier
    for itself (`RecentAudio.skip_identifier`). `reflex_gate` is the gate the
    reflex listener was built with: its `in_speech` going false says that it
    ended a stretch.

    When the gate has reopened, the pipeline is reset and the open stretch
    ended before the frame goes through `step`. The reflex listener is not
    reset: it heard every frame.

    `session` is the session's capture. It is told of each wake, which
    opens the session, and of each frame heard while the gate is closed, and
    the turns it has ready are published after each frame.
    """

    def __init__(
        self,
        pipeline: Pipeline,
        recent: RecentAudio,
        speaking: Speaking,
        publish: Publish,
        *,
        reflexes: ReflexListener | None = None,
        reflex_gate: SpeechGate | None = None,
        ack: AckPlayer | None = None,
        session: SessionCapture | None = None,
    ):
        self.pipeline = pipeline
        self.recent = recent
        self.speaking = speaking
        self.reflexes = reflexes
        self.session = session
        self._reflex_gate = reflex_gate
        self._publish = publish
        self._ack = ack
        # Whether the last frame came while the gate was closed.
        self._was_closed = False

    def frame(self, frame: Frame, captured_at: float | None = None) -> list[WakeEvent]:
        """Take one microphone frame; return the wake events it gave."""
        if self.speaking.closed:
            if not self._was_closed:
                self._was_closed = True
                self.recent.reset()
            if self.session is not None:
                self.session.spoken_over(captured_at)
            self._hear_while_speaking(frame, captured_at)
            self.publish_turns()
            return []
        if self.speaking.reopened() or self._was_closed:
            self._was_closed = False
            self.pipeline.reset()
            self.recent.reset()
        events = step(
            self.pipeline,
            self.recent,
            frame,
            self._publish,
            reflexes=self.reflexes,
            captured_at=captured_at,
        )
        if events and self.session is not None:
            self.session.woke(captured_at)
        if self._ack is not None and any(
            event.target == TARGET_ACK for event in events
        ):
            self._acknowledge(self._ack)
        self.publish_turns()
        return events

    def publish_ready(self) -> None:
        """Publish what the source's own threads have ready: reflexes, then turns."""
        if self.reflexes is not None:
            for ready in self.reflexes.drain():
                self._publish(ready)
        self.publish_turns()

    def publish_turns(self) -> None:
        """Publish the turns the session's capture has ready."""
        if self.session is not None:
            for turn in self.session.drain():
                self._publish(turn)

    def _hear_while_speaking(self, frame: Frame, captured_at: float | None) -> None:
        probability = self.pipeline.score(frame)
        if self.reflexes is None:
            return
        gate = self._reflex_gate
        in_stretch = gate is not None and gate.in_speech
        for transcript in self.reflexes.hear(
            frame, probability, self.recent.open_identifier(), None, captured_at
        ):
            self._publish(transcript)
        if in_stretch and gate is not None and not gate.in_speech:
            self.recent.skip_identifier()
        for ready in self.reflexes.drain():
            self._publish(ready)

    def _acknowledge(self, ack: AckPlayer) -> None:
        """Start the acknowledgement and close the gate until it has ended."""
        try:
            ends_at = ack.play()
        except AudioError as error:
            log(f"ack failed: {error}")
            self.speaking.extend(0.0)
        else:
            log("ack spoken")
            self.speaking.close_until(ends_at)


class HoldError(Exception):
    """A hold request cannot be taken. The message is one line."""


def parse_hold_seconds(text: str) -> float:
    """The seconds a hold request asks for: more than 0, at most the cap."""
    wanted = text.strip()
    try:
        seconds = float(wanted)
    except ValueError:
        raise HoldError(
            f"bad hold request {wanted[:40]!r}: expected a number of seconds"
        ) from None
    if not 0.0 < seconds <= MAX_HOLD_SECONDS:
        raise HoldError(
            f"bad hold request {wanted[:40]!r}: "
            f"expected more than 0 and at most {MAX_HOLD_SECONDS:g} seconds"
        )
    return seconds


def requests_path(run_dir: Path) -> Path:
    """The request directory in `run_dir`."""
    return run_dir / REQUESTS_DIR.name


def write_request(run_dir: Path, request: str) -> Path:
    """Write `request` as one file of the request directory in `run_dir`.

    The file appears whole or not at all: it is written under a temporary
    name and renamed into place. Returns its path; `OSError` when it cannot
    be written.
    """
    directory = requests_path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns():020d}-{os.getpid()}"
    path = directory / (name + REQUEST_SUFFIX)
    temporary = directory / (name + TEMPORARY_SUFFIX)
    temporary.write_text(request + "\n")
    os.replace(temporary, path)
    return path


def waiting_requests(run_dir: Path) -> list[Path]:
    """The request files waiting in `run_dir`, oldest first."""
    try:
        names = [
            path
            for path in requests_path(run_dir).iterdir()
            if path.name.endswith(REQUEST_SUFFIX)
        ]
    except OSError:
        return []
    return sorted(names, key=lambda path: path.name)


def clear_request_files(run_dir: Path) -> None:
    """Remove what the request hand-off left in `run_dir`; the directory stays."""
    try:
        leftovers = list(requests_path(run_dir).iterdir())
    except OSError:
        return
    for leftover in leftovers:
        if leftover.name.endswith((REQUEST_SUFFIX, TEMPORARY_SUFFIX)):
            with contextlib.suppress(OSError):
                leftover.unlink()


@contextlib.contextmanager
def request_files_cleared(run_dir: Path) -> Iterator[None]:
    """Clear the request files on the way in and on the way out."""
    clear_request_files(run_dir)
    with contextlib.suppress(OSError):
        requests_path(run_dir).mkdir(parents=True, exist_ok=True)
    try:
        yield
    finally:
        clear_request_files(run_dir)


# A source's speaking gate and its session's capture, for a request.
type Held = tuple[Speaking, SessionCapture | None]


def answer_request(
    request: str,
    speaking: Speaking,
    session: SessionCapture | None,
    sources: Mapping[str, Held] | None = None,
) -> None:
    """Do what one request asks. Never raises: one that cannot be done is logged.

    A request may end in the source it is for (DK-16): `hold S [source]`,
    `session keep ready|off [source]`, `session close [source]`. Without
    one it is for the room, whose gate and capture are `speaking` and
    `session`; `sources` are the devices', by name. A request for a source
    that is gone is logged and changes nothing.
    """
    words = request.split()
    shown = " ".join(words)[:60]
    expected = {REQUEST_HOLD: 2, REQUEST_SESSION: 3}.get(words[0] if words else "", 0)
    if words[:2] == [REQUEST_SESSION, SESSION_CLOSE]:
        expected = 2
    if expected and len(words) == expected + 1:
        name = words.pop()
        if name != SOURCE_ROOM:
            found = (sources or {}).get(name)
            if found is None:
                log(f"request refused: no source {name[:20]}")
                return
            speaking, session = found
    if words[:1] == [REQUEST_HOLD] and len(words) <= 2:
        try:
            seconds = parse_hold_seconds(words[1] if len(words) == 2 else "")
        except HoldError as error:
            log(f"hold refused: {error}")
        else:
            speaking.extend(seconds)
            log(f"hold: {seconds:g} s")
        return
    if (
        words[:2] == [REQUEST_SESSION, SESSION_KEEP]
        and len(words) == 3
        and words[2] in STT_STATES
    ):
        if session is not None and session.keep(words[2] == STT_READY):
            return
        log("session keep refused: no session is open")
        return
    if words == [REQUEST_SESSION, SESSION_CLOSE]:
        if session is not None:
            session.close("the face closed it")
        return
    log(f"request refused: {shown!r} is not a request the listener takes")


def answer_requests(
    speaking: Speaking,
    session: SessionCapture | None,
    run_dir: Path,
    sources: Mapping[str, Held] | None = None,
) -> None:
    """Take every request waiting in `run_dir`, oldest first, and remove each file.

    Never raises: a request that cannot be taken changes nothing and is logged.
    """
    waiting = waiting_requests(run_dir)
    if not waiting:
        log("request refused: no request was found")
    for path in waiting:
        try:
            request = path.read_text(errors="replace")
        except OSError:
            continue
        answer_request(request, speaking, session, sources)
        with contextlib.suppress(OSError):
            path.unlink()


@dataclass(frozen=True)
class Shared:
    """The models every source is heard through, loaded once (DK-16)."""

    # The room's VAD: a device's shares its loaded model, with a state of its own.
    vad: SileroVad
    # The one `tiny.en`, whatever the wake kind (EC-5).
    transcriber: Transcriber


def share_models(config: Config) -> Shared:
    """Load what every source shares."""
    return Shared(SileroVad(config.audio.sample_rate), shared_transcriber())


@dataclass
class Source:
    """Everything the listener keeps for one source it hears (DK-16).

    The room, heard by the NUC's microphone, and each device the deck
    relays have one each: a pipeline with its gate and detectors, the
    stretches' bookkeeping, a speaking gate, a reflex listener, a session's
    capture, and the path a frame takes through them. Nothing of one
    source's state is another's: a hold, a wake, a reflex and a session
    belong to the source they came from.
    """

    name: str
    pipeline: Pipeline
    recent: RecentAudio
    speaking: Speaking
    reflexes: ReflexListener
    reflex_gate: SpeechGate
    session: SessionCapture
    listening: Listening

    def open(self) -> None:
        """Start the source's own threads: the reflex listener's and the capture's."""
        self.reflexes.__enter__()
        self.session.__enter__()

    def close(self) -> None:
        """Stop the source's threads; a session open on it is closed."""
        self.session.__exit__(None, None, None)
        self.reflexes.__exit__(None, None, None)

    @property
    def held(self) -> Held:
        return self.speaking, self.session


def named(publish: Publish, name: str) -> Publish:
    """`publish`, with every event marked as the source `name`'s."""
    if name == SOURCE_ROOM:
        return publish
    return lambda event: publish(replace(event, source=name))


def build_source(
    config: Config,
    name: str,
    shared: Shared,
    publish: Publish,
    *,
    ack: AckPlayer | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Source:
    """The source `name`: its own state over the shared models (DK-16).

    `ack` is the acknowledgement's player, the room's only: the NUC's
    speaker is the room's, and a device is acknowledged by the daemon, on
    the device (plan choice 9).
    """
    vad = (
        shared.vad if name == SOURCE_ROOM else SileroVad.with_shared_session(shared.vad)
    )
    pipeline = build_pipeline(config, vad)
    recent = RecentAudio.for_config(config)
    frame_seconds = config.audio.frame_samples / config.audio.sample_rate
    reflex_gate = pipeline.default_gate()
    session = build_session(config, pipeline, reflex_gate)
    reflexes = ReflexListener.for_config(
        config,
        reflex_gate,
        shared.transcriber,
        pending_frames=queue_frames(config),
        max_stretch_frames=round(MAX_STRETCH_SECONDS / frame_seconds),
        on_stretch=session.heard,
    )
    speaking = Speaking(clock)
    listening = Listening(
        pipeline,
        recent,
        speaking,
        named(publish, name),
        reflexes=reflexes,
        reflex_gate=reflex_gate,
        ack=ack,
        session=session,
    )
    return Source(
        name, pipeline, recent, speaking, reflexes, reflex_gate, session, listening
    )


class Devices:
    """The devices' sources: opened as they connect, heard, dropped when they close."""

    def __init__(
        self,
        server: SourcesServer,
        build: Callable[[str], Source],
        frame_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._server = server
        self._build = build
        self._frame_seconds = frame_seconds
        self._clock = clock
        self._live: dict[str, tuple[RemoteSource, Source]] = {}

    @property
    def held(self) -> dict[str, Held]:
        """Each live device's gate and capture, for the requests."""
        return {name: source.held for name, (_feed, source) in self._live.items()}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._live)

    def source(self, name: str) -> Source | None:
        found = self._live.get(name)
        return found[1] if found is not None else None

    def hear(self) -> None:
        """One pass: take new connections, hear every frame waiting, drop the closed."""
        for opened in self._server.poll():
            replaced = self._live.pop(opened.name, None)
            if replaced is not None:
                replaced[1].close()
            source = self._build(opened.name)
            source.open()
            self._live[opened.name] = (opened, source)
            log(f"source {opened.name}: open")
        for name, (feed, source) in list(self._live.items()):
            frames = feed.drain()
            now = self._clock()
            for index, frame in enumerate(frames):
                # The frames behind this one were captured after it, one apart.
                behind = len(frames) - 1 - index
                source.listening.frame(frame, now - behind * self._frame_seconds)
            source.listening.publish_ready()
            if feed.finished:
                source.close()
                del self._live[name]
                log(f"source {name}: closed")

    def close(self) -> None:
        for _feed, source in self._live.values():
            source.close()
        self._live = {}

    def dropped(self) -> list[tuple[str, int]]:
        """Each device's frames dropped, for the drop report."""
        drops: list[tuple[str, int]] = []
        for name, (feed, source) in self._live.items():
            drops.append((name, feed.consumer.dropped))
            drops.append((f"{name}:{CONSUMER_REFLEX}", source.reflexes.dropped))
        return drops


def run(
    config: Config,
    stop: threading.Event,
    snapshot: threading.Event | None = None,
    request: threading.Event | None = None,
) -> None:
    """Run until `stop` is set. Opens the microphone, the speaker and the socket.

    `snapshot` is set, by `SIGUSR1`, when a snapshot request is waiting;
    `request`, by `SIGUSR2`, when a request waits in the request directory.
    """
    debug = bool(os.environ.get(DEBUG_ENV_VAR))
    shared = share_models(config)
    frame_seconds = config.audio.frame_samples / config.audio.sample_rate
    run_dir = resolve_repo_path(SNAPSHOT_REQUEST).parent
    needs_ack = any(phrase.target == TARGET_ACK for phrase in config.wake_phrases)
    ack = (
        Acknowledgement(
            render(
                config.ack,
                config.voices.reflex,
                wake_phrases=[phrase.phrase for phrase in config.wake_phrases],
                reflexes=config.reflexes,
            ),
            config.audio.output_device,
        )
        if needs_ack
        else None
    )
    phrases = ", ".join(
        f"{phrase.phrase!r} ({phrase.kind})" for phrase in config.wake_phrases
    )
    with (
        EventPublisher(resolve_repo_path(SOCKET_PATH)) as publisher,
        # We hold the socket by now, so the files are nobody else's.
        snapshot_files_cleared(run_dir),
        request_files_cleared(run_dir),
        # Where the daemon relays each device's microphone (DK-16).
        SourcesServer(
            resolve_repo_path(SOURCES_SOCKET_PATH),
            config.audio.frame_samples,
            queue_frames(config),
        ) as remote,
        Microphone(config.audio) as microphone,
    ):
        # The room: the microphone, and the only source that is acknowledged
        # on the NUC's speaker.
        room = build_source(config, SOURCE_ROOM, shared, publisher.publish, ack=ack)
        pipeline, recent, speaking = room.pipeline, room.recent, room.speaking
        reflexes, session, listening = room.reflexes, room.session, room.listening
        devices = Devices(
            remote,
            lambda name: build_source(config, name, shared, publisher.publish),
            frame_seconds,
        )
        fanout = FanOut(microphone)
        capacity = queue_frames(config)
        wake_feed = fanout.add(CONSUMER_WAKE, capacity)
        recent_feed = fanout.add(CONSUMER_RECENT, capacity)
        levels = LevelPublisher(fanout.add(CONSUMER_LEVEL, capacity))
        reporter = DropReporter()
        try:
            with fanout, reflexes, session:
                log(
                    f"{READY_MESSAGE} on {microphone.device_name!r} for {phrases}; "
                    f"events on {SOCKET_PATH}; devices on {SOURCES_SOCKET_PATH}"
                )
                was_in_speech = False
                while not stop.is_set():
                    publisher.poll()
                    if snapshot is not None and snapshot.is_set():
                        # Cleared first: a request signalled meanwhile is not lost.
                        snapshot.clear()
                        answer_snapshot_request(
                            recent, config.audio.sample_rate, run_dir
                        )
                    if request is not None and request.is_set():
                        request.clear()
                        answer_requests(speaking, session, run_dir, devices.held)
                    if reporter.due():
                        _log_drops(fanout, reflexes, devices)
                    # Every device's frames, between two of the room's.
                    devices.hear()
                    level = levels.drain()
                    if level is not None:
                        publisher.publish(level)
                    for ready in reflexes.drain():
                        publisher.publish(ready)
                    listening.publish_turns()
                    # The rolling buffer takes every frame, the gate closed too.
                    for heard in recent_feed.drain():
                        recent.hear(heard)
                    frame = wake_feed.get(READ_TIMEOUT_SECONDS)
                    if frame is None:
                        if fanout.seconds_since_audio() > STALLED_SECONDS:
                            raise AudioError(
                                "no audio from the input device for "
                                f"{STALLED_SECONDS:g} s"
                            )
                        continue
                    # The frames still queued behind this one were captured
                    # after it, one frame apart.
                    captured_at = time.monotonic() - len(wake_feed) * frame_seconds
                    listening.frame(frame, captured_at)
                    if debug:
                        _log_debug(pipeline, was_in_speech)
                        was_in_speech = pipeline.gate.in_speech
        finally:
            _log_drops(fanout, reflexes, devices)
            devices.close()
        voiced = 100.0 * pipeline.voiced_frames / max(1, pipeline.frames)
        log(
            f"heard {pipeline.stretches} stretches of speech; "
            f"{voiced:.0f}% of the audio reached the detectors"
        )
        if session.server_turns or session.local_turns:
            log(
                f"turns: {session.server_turns} transcribed by the server, "
                f"{session.local_turns} on the NUC "
                f"({session.fell_back} after the server failed)"
            )
        if microphone.dropped or microphone.overflows:
            log(
                f"audio: {microphone.dropped} frames dropped, "
                f"{microphone.overflows} input overflows"
            )


def build_session(
    config: Config, pipeline: Pipeline, reflex_gate: SpeechGate
) -> SessionCapture:
    """The session's capture, sending to `/v1/stt` only when `[server] stt_enabled`."""
    frame_seconds = config.audio.frame_samples / config.audio.sample_rate
    # A wider detector gate than the reflex listener's can fire this much
    # after the reflex listener's stretch has ended.
    later = pipeline.stretch_gate.hangover_frames - reflex_gate.hangover_frames
    client = ServerClient(config.server) if config.server.stt_enabled else None
    return SessionCapture(
        sample_rate=config.audio.sample_rate,
        frame_seconds=frame_seconds,
        client=client,
        hints=build_hints(config),
        wake_margin=max(0, later) * frame_seconds,
        pre_roll_frames=reflex_gate.pre_roll_frames,
        log=log,
        # Closing the session closes its `/v1/stt` request in flight (EC-11).
        cancel=client.in_flight.close_all if client is not None else lambda: None,
    )


def queue_frames(config: Config) -> int:
    """How many frames each consumer's queue holds: `QUEUE_SECONDS` of audio."""
    per_second = config.audio.sample_rate / config.audio.frame_samples
    return max(1, round(QUEUE_SECONDS * per_second))


def _log_drops(
    fanout: FanOut, reflexes: ReflexListener, devices: Devices | None = None
) -> None:
    """The drop report: the room's consumers, then each device's, by name."""
    dropped = [*fanout.dropped(), (CONSUMER_REFLEX, reflexes.dropped)]
    if devices is not None:
        dropped += devices.dropped()
    for line in drop_report(dropped):
        log(line)


def _log_debug(pipeline: Pipeline, was_in_speech: bool) -> None:
    in_speech = pipeline.gate.in_speech
    if in_speech and not was_in_speech:
        log("debug: speech started")
    if was_in_speech and not in_speech:
        heard = [
            f"{transcript.text!r} ({transcript.score:.2f})"
            for detector in pipeline.detectors
            if (transcript := getattr(detector, "last_transcript", None)) is not None
        ]
        # A model-scored detector has no transcript: log its highest score.
        heard += [
            f"peak score {peak:.2f}"
            for detector in pipeline.detectors
            if (peak := getattr(detector, "last_peak", None)) is not None
        ]
        log(f"debug: speech ended; heard {', '.join(heard) or 'nothing'}")


def main() -> int:
    enforce_offline()
    stop = threading.Event()
    snapshot = threading.Event()
    request = threading.Event()

    def on_signal(signum: int, frame: FrameType | None) -> None:
        stop.set()

    def on_snapshot(signum: int, frame: FrameType | None) -> None:
        # Only a flag: the main loop writes the snapshot between two frames.
        snapshot.set()

    def on_request(signum: int, frame: FrameType | None) -> None:
        # Only a flag: the main loop takes the requests between two frames.
        request.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGUSR1, on_snapshot)
    signal.signal(signal.SIGUSR2, on_request)
    try:
        config = load_config()
        require_nuc(config, "the listener")
        # No echo-cancelled source, no listener: it never falls back to the
        # raw microphone, where it would hear itself (EC-3, EC-17).
        require_nodes(config.audio)
        run(config, stop, snapshot, request)
    except (
        AlreadyRunningError,
        ConfigError,
        ModelMissingError,
        UnknownKindError,
        VadError,
        WrongHostError,
    ) as error:
        print(error, file=sys.stderr, flush=True)
        return EXIT_PERMANENT
    except AudioError as error:
        # A device may come back; the unit restarts the listener.
        print(error, file=sys.stderr, flush=True)
        return EXIT_TRANSIENT
    log("stopped")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
