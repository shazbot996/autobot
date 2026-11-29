"""Mother's sentences through the inference server's voice (MV-9 to MV-15). No drawing.

A sentence Mother speaks is either rendered whole by the local piper voice
(`autobot.agents.speech.Speaker`) or sent to the inference server's
`/v1/tts` and played while it still arrives (`StreamSpeaker`). Piper is
Tier 1's voice and the fallback: autobot's own lines, the confirmations, the
asides and everything said while the server's voice cannot be used are
piper's, on this machine (MV-25).

`choose_voice` decides for a whole answer, once: the server's voice only
for the persona `mother`, with `[server] tts_enabled` on and the watcher
saying the `tts` job is ready. Nothing is asked of the server to find out
(MV-17).

`StreamSpeaker` is a `Speaker` whose render is a request and whose clip is a
buffer:

1. **Prepare.** The line is shown and queued, as every line is. Its text is
   scrubbed exactly as `Voice.prepare` scrubs it, before it leaves the
   machine (EC-15, MV-9).
2. **Request.** `release_request` sends the scrubbed sentence, on a worker
   thread. The agent releases one at a time, so that only one request is in
   flight (MV-11); the next sentence's is released while this one plays.
3. **Hold and play.** At the first chunk it waits as every line waits (an
   aside, a reflex's confirmation, a hush), holds the listener's ears once,
   for an upper bound of the sentence's length, and plays the buffer on the
   output device as it fills (MV-12, MV-14).
4. **Done.** When playback has ended the face hears again.

A request that is refused, fails, is late or stops part-way sets
`fallback_reason`: the sentence is not spoken, and the agent says it whole
with piper (MV-15). The audio lives in memory only, in a
`autobot.tui.audio.StreamBuffer`, and is never written.

Only the house's LAN is crossed, to the owner's own machine: no cloud
service speaks (`CN-2`).
"""

from __future__ import annotations

import queue
from typing import TYPE_CHECKING

from autobot.agents.speech import Speaker, _unqueue, held
from autobot.config import PERSONA_MOTHER, Config
from autobot.reflexes import scrub
from autobot.server.client import ServerUnavailable
from autobot.server.contract import TtsAudio
from autobot.tui.audio import StreamBuffer
from autobot.tui.face import FaceContext, FaceError
from autobot.tui.runner import FunctionTask, Task

if TYPE_CHECKING:
    from autobot.server.watch import ServerWatch

# The two voices an answer can be spoken in.
SERVER = "server"
PIPER = "piper"
# The server's job that speaks.
TTS = "tts"

# The hold of a streamed sentence is asked for at its first chunk, before
# its length is known, so it is an upper bound: this long for each character
# of the sentence, plus a tail. They stand for the slowest rate the server's
# evaluation measures for the voice (`make server-eval`); the NUC has no
# report to read it from, so they are constants until it has (MV-14).
HOLD_SECONDS_PER_CHAR = 0.1
TAIL_SECONDS = 0.5

# What a sentence falls back for when the face was given no server client.
NO_SERVER = "the face has no server client"
# What a worker that ended without a word is reported as.
STOPPED = "the server's voice stopped"


def choose_voice(config: Config, watch: ServerWatch | None, persona: str) -> str:
    """The voice an answer of `persona` is spoken in: `SERVER` or `PIPER` (MV-9).

    The server's only for Mother, with `[server] tts_enabled` on and the
    `tts` job ready as the watcher last learned. It asks nothing.
    """
    if persona != PERSONA_MOTHER or not config.server.tts_enabled:
        return PIPER
    if watch is None or not watch.ready(TTS):
        return PIPER
    return SERVER


def hold_seconds(text: str) -> float:
    """The upper bound of how long the sentence `text` plays, for the hold (MV-14)."""
    return len(text) * HOLD_SECONDS_PER_CHAR + TAIL_SECONDS


class StreamSpeaker(Speaker):
    """One sentence spoken by the server's voice, played as it arrives."""

    def __init__(self, text: str, *, persona: str = PERSONA_MOTHER) -> None:
        super().__init__(text, persona=persona)
        # Why the server's voice could not say it; the agent then says it
        # whole with piper (MV-15). Empty otherwise.
        self.fallback_reason = ""
        # True once the request has ended: its `done`, an error, or a close.
        self.stream_done = False
        # The scrubbed text that was sent; empty before the request.
        self.sent = ""
        self._requested = False
        self._abandoned = False
        # What the worker hands the frame: chunks, then how it ended.
        self._events: queue.SimpleQueue[tuple[str, bytes, int] | str | None] = (
            queue.SimpleQueue()
        )
        self._request: FunctionTask | None = None
        self._buffer: StreamBuffer | None = None
        self._ear: Task | None = None
        self._playing = False

    @property
    def requested(self) -> bool:
        """Whether the request has been sent."""
        return self._requested

    @property
    def buffer(self) -> StreamBuffer | None:
        """The audio so far; None before the first chunk."""
        return self._buffer

    def start(self, face: FaceContext) -> None:
        """Show the line and queue it; the request is the agent's to release."""
        if self._started:
            return
        self._started = True
        self._hushes = face.hushes
        face.summary.add(self.text)
        face.speech.append(self.text)
        self.tick(face)

    def release_request(self, face: FaceContext) -> None:
        """Send the scrubbed sentence to `/v1/tts`, once, on a worker thread (MV-11)."""
        if self._requested:
            return
        self._requested = True
        # Scrubbed as `Voice.prepare` scrubs it, before it leaves the machine.
        self.sent = scrub(self.text, face.voice.wake_phrases, face.voice.reflexes)
        server = face.seams.server
        if server is None:
            self._events.put(NO_SERVER)
            return
        text, persona, events = self.sent, self.persona, self._events

        def run() -> None:
            stream = server.stream_tts(text, persona)
            try:
                for event in stream:
                    if self._abandoned:
                        return
                    if isinstance(event, TtsAudio):
                        events.put(("audio", event.samples, event.sample_rate))
                events.put(None)
            except ServerUnavailable as error:
                events.put(str(error) or STOPPED)
            finally:
                # Closing the stream closes the connection: that is the cancel.
                closer = getattr(stream, "close", None)
                if callable(closer):
                    closer()

        self._request = face.spawn(run)

    def abandon(self) -> None:
        """The sentence will not be spoken by the server: its request is let go."""
        self._abandoned = True
        self.stream_done = True
        self._buffer = None

    def tick(self, face: FaceContext) -> None:
        if self._done or not self._started:
            return
        if face.hushes != self._hushes:
            self.abandon()
            self._ear = None
            self._hushed(face)
            return
        self._take(face)
        if self._done:
            return
        buffer = self._buffer
        if buffer is None:
            # Nothing has come yet.
            return
        if not self._playing:
            if self._ear is None:
                if face.speech_waits:
                    # A reflex's confirmation is open: the line waits for its answer.
                    return
                if not face.may_play(self):
                    return
                _unqueue(face, self.text)
                # One hold for the sentence, an upper bound of its length (MV-14).
                self._ear = face.hold(hold_seconds(self.sent))
            if not held(face, self._ear):
                return
            face.saying = (self.text, self.persona)
            try:
                face.play_stream(buffer)
            except FaceError as error:
                self.abandon()
                self._fail(face, str(error))
                return
            self._playing = True
            self.played_at = face.clock()
            face.react("speaking")
        if face.playing:
            return
        # Playback has ended: the face hears again.
        self._buffer = None
        face.release()
        self._done = True

    def _take(self, face: FaceContext) -> None:
        """Take what the worker has sent since the last frame."""
        while not self.stream_done:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            if event is None:
                self.stream_done = True
                if self._buffer is None:
                    self._fall_back(face, "the server's voice sent no audio")
                    return
                self._buffer.finish()
            elif isinstance(event, str):
                self._fall_back(face, event)
                return
            else:
                _kind, samples, rate = event
                if self._buffer is None:
                    self._buffer = StreamBuffer(rate)
                self._buffer.append(samples)
        if not self.stream_done and self._requested:
            request = self._request
            result = request.poll() if request is not None else None
            if result is not None and self._events.empty():
                # The worker ended without saying how.
                self._fall_back(face, result.summary() if not result.ok else STOPPED)

    def _fall_back(self, face: FaceContext, reason: str) -> None:
        """The server's voice failed: the sentence ends unsaid, for piper to say whole."""
        self.fallback_reason = reason
        self.abandon()
        _unqueue(face, self.text)
        if self._playing:
            # What had begun is cut: piper says the sentence from its start.
            face.stop()
        self._ear = None
        face.release()
        self._done = True
