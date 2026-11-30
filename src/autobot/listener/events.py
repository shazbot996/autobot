"""Publish the listener's events as JSON lines: wakes, scores, transcripts, levels, reflexes, turns.

Every event is one JSON object on one line, UTF-8, ending in a newline. `at`
is ISO 8601 in UTC with milliseconds. There are six events.

**`source`** is on every line (DK-16): who was heard. `room` is the NUC's own
microphone; a device the deck relays is named by its normalised MAC address,
`aabbccddeeff`. Each source has its own stretches, numbered from 1, its own
speaking gate and its own session. The examples below leave the key out for
brevity; a reader that does not know it reads the room's lines as before.

**`wake`**: a wake phrase was heard (`WakeEvent`). It goes to the log and to
the socket. It is the hand-off seam to the routing layer:

    {"event": "wake", "phrase": "autobot", "target": "ack", "kind": "text_match", "score": 0.79, "at": "2026-11-25T21:40:03.512+00:00"}

**`score`**: what one detector made of one stretch of speech (`ScoreEvent`).
It goes to the socket only, never to the log, so the log holds what it always
held. The live monitor reads it:

    {"event": "score", "phrase": "autobot", "kind": "openwakeword", "score": 0.912, "stretch": 7, "at": "2026-11-26T18:02:11.480+00:00"}

- `phrase` and `kind` are the configured wake phrase and its detector kind.
  A stretch yields one `score` line per configured wake phrase, in the order
  of the configuration, all with the same `stretch`.
- `score` is the detector's score for the stretch, from 0 to 1, rounded to
  three decimals: for `openwakeword` the model's highest score over the
  stretch (`last_peak`); for `text_match` the confidence of the stretch's
  last transcript (`last_transcript.score`). It is `null` when the detector
  produced no score for the stretch (a detector kind with neither figure, or
  a `text_match` stretch that was not transcribed).
- `stretch` is the stretch identifier: an integer that starts at 1 with each
  listener run and rises by one per stretch. It is the name to give
  `python -m autobot.listener.control snapshot --stretch`. The listener holds
  the audio of the last five only.
- `at` is when the line was published: the end of the stretch, or the wake
  that closed its score early (below).

**`transcript`**: the text of one transcription a detector made of speech in
a stretch (`TranscriptEvent`). It goes to the socket only, never to the log,
like `score`: a transcript of the room is not something to keep. The face's
ticker reads it:

    {"event": "transcript", "phrase": "autobot", "kind": "text_match", "text": "Hey autobot.", "stretch": 7, "at": "2026-11-26T18:02:11.480+00:00"}

- `phrase` and `kind` are the configured wake phrase and the detector kind
  whose transcription it is. Only a detector that transcribes speech
  (`text_match`) yields any; a detector makes one per transcription, so a
  long stretch can yield several.
- `kind` is `reflex` for the reflex listener's transcript of a stretch
  (`autobot.listener.reflex`): one per stretch, whatever the wake kind, with
  `phrase` the first configured wake phrase. Under `text_match` it is the
  detector's own transcript of the stretch, published again under this kind
  just after the detector's line, with the same text.
- `text` is what the detector's speech-to-text wrote, as it wrote it. A
  transcription with no text is not published.
- `stretch` is the identifier of the stretch the transcribed speech belongs
  to: the same as its `score` lines.
- `at` is when the line was published: when the transcription was made.

**Order.** For each stretch: transcripts, then scores, then wakes. A
stretch's `transcript` lines are published as the transcriptions are made,
so before its `score` lines; its `score` lines are published before any
`wake` it causes, so a reader ties a `wake` to the stretch of the `score`
lines just before it. A stretch is scored once: when it ends, or, when a
detector fires inside it, at that moment, just before the first `wake` (the
`score` of the detector that fired is then the score it fired at). A
transcription made in a stretch after it was scored early is published after
that stretch's `score` and `wake` lines, with the same `stretch`. See
`autobot.listener.service` for which audio a stretch is. The reflex
listener's lines are published when they are ready. Its `transcript` of a
stretch a detector transcribed whole comes just after that detector's line.
Any other, and every `reflex`, comes once its own thread has transcribed the
stretch: after the `wake` lines of the frame that ended its stretch, and,
under wider margins than its own (`openwakeword`), possibly before the
stretch's `score` lines.

**`reflex`**: a stretch was a reflex: the wake phrase and a `[[reflexes]]`
phrase, said alone (`ReflexEvent`; edge control plane spec EC-7). It goes to
the socket only, never to the log. The face acts on it:

    {"event": "reflex", "stretch": 7, "phrase": "stop talking", "action": "quiet", "latency_ms": 612, "at": "2026-11-26T18:02:11.480+00:00"}

- `stretch` is the identifier of the stretch the reflex was said in: the
  same as its `score` and `transcript` lines.
- `phrase` and `action` are the reflex's, as `[[reflexes]]` configures them.
- `latency_ms` is the time from the stretch's last voiced frame to the
  publish, in whole milliseconds (EC-16 budgets it at 900).
- `at` is when the line was published.

**`turn`**: what the owner said in one stretch of a session (`TurnEvent`;
edge control plane spec EC-14). It goes to the socket only, never to the
log. The face routes it and hands it to the running agent:

    {"event": "turn", "stretch": 9, "text": "Echo that.", "transcriber": "server:large-v3-turbo", "latency_ms": 840, "source": "room", "at": "2026-11-26T18:02:13.020+00:00"}

- A session is open from the listener's own wake until the face closes it
  or stops renewing it (`autobot.listener.session`). A stretch that ends in
  it is a turn unless it was a reflex, a wake fired in it, or any of it was
  heard while the speaking gate was closed. The stretch that woke the
  listener is never a turn.
- `text` is the transcript. A stretch that transcribes to nothing is not
  published.
- `transcriber` says who transcribed it (IS-15): `server:<model>`, the inference
  server's `/v1/stt`, or `local:tiny.en`, the reflex listener's own
  transcript of the stretch, when the server's speech-to-text is not ready,
  is switched off, or failed.
- `stretch` is the identifier of the stretch: the same as its `transcript`
  lines of kind `reflex`.
- `latency_ms` is the time from the stretch's last voiced frame to the
  publish, in whole milliseconds, as `reflex` carries it: how long ago the
  owner stopped speaking. The face counts Mother's first spoken word from
  there (MO-12). A `transcript` of kind `reflex` carries it too; a line
  whose maker does not know the last voiced frame leaves it out.
- `at` is when the line was published. A turn the server transcribes comes
  after it answers; turns are published in the order of their stretches.

**`level`**: the level of the microphone as the listener captures it
(`LevelEvent`). It goes to the socket only, never to the log. A meter reads
it, so that nothing but the listener opens the microphone:

    {"event": "level", "dbfs": -31.4, "peak_dbfs": -24.9, "at": "2026-11-26T18:02:11.480+00:00"}

- `dbfs` is the peak sample of the latest frame, in dB relative to int16 full
  scale, rounded to one decimal; `null` for a frame of digital silence.
- `peak_dbfs` is the held peak in the same unit: the highest frame peak,
  decaying by a tenth per frame (as the Audio screen's meter holds it).
- One line per frame at most, so at most one every 80 ms. When the listener
  takes several frames at once it publishes one line, for the latest, with
  the peak held over all of them. `level` lines belong to no stretch, and are
  published whatever the stretches do, a hold included.

Socket semantics (`run/listener.sock`):

- A Unix domain **stream** socket that the listener binds and listens on.
  Readers connect to it; any number may be connected at once.
- Every event is **broadcast** to every reader connected at that moment.
  There is no backlog and no replay: a reader gets the events published after
  it connected. The log holds the history of the wakes.
- The listener only writes. Anything a reader sends is ignored.
- Publishing never blocks the audio loop. Connections are accepted and written
  without blocking; with no reader connected a wake goes to the log only. A
  reader that has disconnected, or is so far behind that its socket buffer is
  full, is dropped: it must reconnect.
- The socket file is created with mode 0600, when the listener starts, and
  removed when it stops. A socket file something still answers on means a
  listener is already running, and a second one refuses to start.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Self, TextIO

from autobot.listener.detector import WakeEvent

# The room's source: the NUC's own microphone (DK-16).
SOURCE_ROOM = "room"

SOCKET_PATH = Path("run/listener.sock")
SOCKET_BACKLOG = 8


class AlreadyRunningError(Exception):
    """Another listener holds the socket. The message is one line."""


@dataclass(frozen=True)
class ScoreEvent:
    """What one detector made of one stretch of speech."""

    # The configured phrase, as written in the configuration.
    phrase: str
    # The detector kind that scored it.
    kind: str
    # The detector's score for the stretch, from 0 to 1; None when it has none.
    score: float | None
    # The stretch identifier: 1 for the first stretch of a listener run.
    stretch: int
    # When the score was published: timezone-aware, UTC.
    at: datetime
    # Who was heard: `room`, or a device's MAC (DK-16).
    source: str = SOURCE_ROOM


@dataclass(frozen=True)
class TranscriptEvent:
    """The text of one transcription a detector made of speech in a stretch."""

    # The configured phrase whose detector made the transcription.
    phrase: str
    # The detector kind that made it.
    kind: str
    # What speech-to-text wrote; never empty.
    text: str
    # The identifier of the stretch the speech belongs to.
    stretch: int
    # When the transcript was published: timezone-aware, UTC.
    at: datetime
    # From the stretch's last voiced frame to the publish, in milliseconds,
    # as `reflex` carries it (MO-12); None when its maker does not know
    # the last voiced frame.
    latency_ms: int | None = None
    # Who was heard: `room`, or a device's MAC (DK-16).
    source: str = SOURCE_ROOM


@dataclass(frozen=True)
class TurnEvent:
    """What the owner said in one stretch of a session, and who transcribed it."""

    # The identifier of the stretch the turn was said in.
    stretch: int
    # What was said; never empty.
    text: str
    # Who transcribed it: `server:<model>` or `local:tiny.en`.
    transcriber: str
    # When the turn was published: timezone-aware, UTC.
    at: datetime
    # From the stretch's last voiced frame to the publish, in milliseconds:
    # how long ago the owner stopped speaking (MO-12). None when not known.
    latency_ms: int | None = None
    # Who was heard: `room`, or a device's MAC (DK-16).
    source: str = SOURCE_ROOM


@dataclass(frozen=True)
class LevelEvent:
    """The level of the microphone at the latest frame the listener took."""

    # The frame's peak in dBFS, rounded to one decimal; None for silence.
    dbfs: float | None
    # The held peak in dBFS, rounded to one decimal; None for silence.
    peak_dbfs: float | None
    # When the level was published: timezone-aware, UTC.
    at: datetime
    # Whose microphone it is: the room's (DK-16).
    source: str = SOURCE_ROOM


@dataclass(frozen=True)
class ReflexEvent:
    """A stretch was a reflex: the wake phrase and a reflex's phrase, alone."""

    # The identifier of the stretch the reflex was said in.
    stretch: int
    # The reflex's phrase and action, as `[[reflexes]]` configures them.
    phrase: str
    action: str
    # From the stretch's last voiced frame to the publish, in milliseconds.
    latency_ms: int
    # When the reflex was published: timezone-aware, UTC.
    at: datetime
    # Who said it: `room`, or a device's MAC (DK-16).
    source: str = SOURCE_ROOM


type Event = (
    WakeEvent | ScoreEvent | TranscriptEvent | LevelEvent | ReflexEvent | TurnEvent
)


def _latency(latency_ms: int | None) -> dict[str, int]:
    """The `latency_ms` key of a line, when its maker measured one."""
    return {} if latency_ms is None else {"latency_ms": latency_ms}


def to_json_line(event: Event) -> str:
    """The event as its one JSON line, without the newline."""
    if isinstance(event, TurnEvent):
        return json.dumps(
            {
                "event": "turn",
                "stretch": event.stretch,
                "text": event.text,
                "transcriber": event.transcriber,
                **_latency(event.latency_ms),
                "source": event.source,
                "at": event.at.isoformat(timespec="milliseconds"),
            }
        )
    if isinstance(event, ReflexEvent):
        return json.dumps(
            {
                "event": "reflex",
                "stretch": event.stretch,
                "phrase": event.phrase,
                "action": event.action,
                "latency_ms": event.latency_ms,
                "source": event.source,
                "at": event.at.isoformat(timespec="milliseconds"),
            }
        )
    if isinstance(event, LevelEvent):
        return json.dumps(
            {
                "event": "level",
                "dbfs": event.dbfs,
                "peak_dbfs": event.peak_dbfs,
                "source": event.source,
                "at": event.at.isoformat(timespec="milliseconds"),
            }
        )
    if isinstance(event, TranscriptEvent):
        return json.dumps(
            {
                "event": "transcript",
                "phrase": event.phrase,
                "kind": event.kind,
                "text": event.text,
                "stretch": event.stretch,
                **_latency(event.latency_ms),
                "source": event.source,
                "at": event.at.isoformat(timespec="milliseconds"),
            }
        )
    if isinstance(event, ScoreEvent):
        return json.dumps(
            {
                "event": "score",
                "phrase": event.phrase,
                "kind": event.kind,
                "score": event.score,
                "stretch": event.stretch,
                "source": event.source,
                "at": event.at.isoformat(timespec="milliseconds"),
            }
        )
    return json.dumps(
        {
            "event": "wake",
            "phrase": event.phrase,
            "target": event.target,
            "kind": event.kind,
            "score": event.score,
            "source": event.source,
            "at": event.at.isoformat(timespec="milliseconds"),
        }
    )


class EventPublisher:
    """Writes events to the log stream and to the readers of the socket."""

    def __init__(self, socket_path: Path, log_stream: TextIO | None = None):
        self._path = socket_path
        self._log_stream = log_stream
        self._server: socket.socket | None = None
        self._readers: list[socket.socket] = []

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def reader_count(self) -> int:
        return len(self._readers)

    def open(self) -> None:
        """Bind and listen. Removes a stale socket file; refuses a live one."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists() or self._path.is_symlink():
            if _answers(self._path):
                raise AlreadyRunningError(
                    f"a listener is already running: {self._path} is in use"
                )
            self._path.unlink()
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            old_mask = os.umask(0o177)
            try:
                server.bind(str(self._path))
            finally:
                os.umask(old_mask)
            server.listen(SOCKET_BACKLOG)
            server.setblocking(False)
        except OSError:
            server.close()
            raise
        self._server = server

    def close(self) -> None:
        for reader in self._readers:
            with contextlib.suppress(OSError):
                reader.close()
        self._readers = []
        if self._server is not None:
            with contextlib.suppress(OSError):
                self._server.close()
            self._server = None
            with contextlib.suppress(OSError):
                self._path.unlink()

    def poll(self) -> None:
        """Accept waiting readers. Never blocks; call it often."""
        if self._server is None:
            return
        while True:
            try:
                reader, _address = self._server.accept()
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return
            reader.setblocking(False)
            self._readers.append(reader)

    def publish(self, event: Event) -> str:
        """Write the event's line to every reader; return the line.

        A wake event goes to the log as well. A score, transcript, level,
        reflex or turn event does not.
        """
        line = to_json_line(event)
        if isinstance(event, WakeEvent):
            stream = self._log_stream if self._log_stream is not None else sys.stdout
            print(line, file=stream, flush=True)
        self.poll()
        data = (line + "\n").encode()
        kept: list[socket.socket] = []
        for reader in self._readers:
            try:
                sent = reader.send(data)
            except OSError:
                sent = -1
            if sent == len(data):
                kept.append(reader)
            else:
                # Gone, or too far behind to take a whole line: drop it.
                with contextlib.suppress(OSError):
                    reader.close()
        self._readers = kept
        return line


def _answers(path: Path) -> bool:
    """True when something accepts connections on the socket at `path`."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(str(path))
    except OSError:
        return False
    finally:
        probe.close()
    return True
