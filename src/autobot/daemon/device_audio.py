"""autobot's speech, sent to a device to be played (DK-19 to DK-21). No audio device.

The daemon renders every line: piper on the NUC, or Mother's voice streamed
from the inference server. The room's lines are played on the NUC's
speaker. A device's are sent to its page, which plays them with WebAudio in
the same tab that captures, so that Chrome's echo canceller has them as its
reference.

`DeviceAudio` is the `AudioBackend` a device session's `FaceContext` plays
through, in place of the sound card:

- `play(clip)` sends a `speech` event (the line, the persona, the sample
  rate, how long the listener holds), then the clip's 16-bit mono PCM in
  chunks of `CHUNK_SAMPLES` samples, then `speech-end`.
- `play_stream(buffer)` sends the `speech` event at once and each chunk as
  the buffer fills (`tick`, on the daemon's loop), then `speech-end` once
  the stream has ended: Mother's sentence leaves as it arrives (DK-21).
- `stop_playback()` sends `stop`: the page drops what it has scheduled and
  queued, which is what makes a barge-in land in time (DK-20).

One line is in flight at a time. `playing` is true from a line's `speech`
until the page answers `played` for it, or until the line's own length and
a margin have passed with no answer; the face counts it as speaking
meanwhile (EC-13), so the next line is not started and the listener's hold
of the device's source stands. Nothing is kept: a clip is sent and
forgotten, and a page that is not there is sent nothing.

The device list is a stand-in with one device under the configured output's
name, so that `autobot.audio_check.resolve_device` resolves as it does for
the sound card. It opens no microphone: a device's audio comes through the
relay.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from autobot.audio_check import DeviceKind
from autobot.config import DeviceSpec
from autobot.tui.audio import (
    AudioError,
    BlockHandler,
    Clip,
    InputStream,
    StreamBuffer,
)

# The samples of one binary message of a clip.
CHUNK_SAMPLES = 4096
# How long after a line's own length the page's `played` is waited for.
PLAYED_MARGIN_SECONDS = 2.0
# How long a streamed line may be, when its end is not known yet.
STREAM_SECONDS = 60.0

EVENT_SPEECH = "speech"
EVENT_SPEECH_END = "speech-end"
EVENT_STOP = "stop"


class Page(Protocol):
    """What speech is sent through: the device's WebSocket, or a test's fake."""

    def send_json(self, data: Mapping[str, Any]) -> None: ...

    def send_binary(self, data: bytes) -> None: ...


class DeviceAudio:
    """An output "device" that is a page in a browser on the LAN."""

    def __init__(
        self,
        output: DeviceSpec,
        clock: Callable[[], float],
        line: Callable[[], tuple[str, str]] = lambda: ("", ""),
    ) -> None:
        self._output = output
        self._clock = clock
        # The line being spoken and its persona, as the face has them.
        self._line = line
        # The page to send to; None while the device has none open.
        self.page: Page | None = None
        self._next = 0
        # The line in flight: its id, and when its `played` is given up on.
        self._flying: int | None = None
        self._until = 0.0
        # A stream being forwarded, with its id.
        self._stream: tuple[int, StreamBuffer] | None = None
        # The lines waiting their turn, oldest first, each with what it says.
        self._waiting: deque[tuple[Clip | StreamBuffer, tuple[str, str]]] = deque()
        # The last line the page said it played: its id and its measured seconds.
        self.last_played: tuple[int, float] | None = None

    # --- the backend's own shape ------------------------------------------------

    def query_devices(self) -> list[Mapping[str, Any]]:
        """One stand-in device, at the index or under the name the configuration names."""
        spec = self._output
        count = spec + 1 if isinstance(spec, int) else 1
        name = "the deck" if isinstance(spec, int) else str(spec)
        return [
            {"name": name, "max_input_channels": 0, "max_output_channels": 1}
            for _ in range(max(1, count))
        ]

    def supports(self, index: int, kind: DeviceKind, sample_rate: int) -> bool:
        return kind == "output"

    def open_input(
        self, index: int, sample_rate: int, block_samples: int, on_block: BlockHandler
    ) -> InputStream:
        raise AudioError("a device's microphone is heard through the relay")

    # --- speech ---------------------------------------------------------------------

    @property
    def playing(self) -> bool:
        """Whether a line is in flight or waits behind one: not yet played by the page."""
        self._give_up()
        return self._flying is not None or bool(self._waiting)

    def _give_up(self) -> None:
        """Stop waiting for a page that never answered: the line's own time has passed."""
        if (
            self._flying is not None
            and self._stream is None
            and self._clock() >= self._until
        ):
            self._flying = None
            self._advance()

    def _open(
        self, sample_rate: int, seconds: float, said: tuple[str, str]
    ) -> int | None:
        page = self.page
        if page is None:
            return None
        self._next += 1
        text, persona = said
        page.send_json(
            {
                "event": EVENT_SPEECH,
                "id": self._next,
                "text": text,
                "persona": persona,
                "sample_rate": sample_rate,
                "hold_seconds": round(seconds, 2),
            }
        )
        self._flying = self._next
        self._until = self._clock() + seconds + PLAYED_MARGIN_SECONDS
        return self._next

    def play(self, clip: Clip, index: int) -> None:
        """Send one rendered line whole: `speech`, its chunks, `speech-end`.

        One line is in flight at a time: while one is, this one waits its
        turn, and is sent when the page has played the one before (DK-21).
        """
        self._waiting.append((clip, self._line()))
        self._advance()

    def play_stream(self, buffer: StreamBuffer, index: int) -> None:
        """Begin a line that still arrives: its chunks go out on `tick`, in its turn."""
        self._waiting.append((buffer, self._line()))
        self._advance()
        self.tick()

    def _advance(self) -> None:
        """Send the next waiting line, when none is in flight."""
        while self._flying is None and self._waiting:
            sound, said = self._waiting.popleft()
            page = self.page
            if page is None:
                continue
            if isinstance(sound, StreamBuffer):
                line = self._open(sound.sample_rate, STREAM_SECONDS, said)
                if line is not None:
                    self._stream = (line, sound)
                continue
            line = self._open(sound.sample_rate, sound.seconds, said)
            if line is None:
                continue
            pcm = sound.samples.astype("<i2")
            for start in range(0, len(pcm), CHUNK_SAMPLES):
                page.send_binary(pcm[start : start + CHUNK_SAMPLES].tobytes())
            page.send_json({"event": EVENT_SPEECH_END, "id": line})

    def tick(self) -> None:
        """Send what a streamed line has gained since last asked; close it when it has ended."""
        self._give_up()
        stream, page = self._stream, self.page
        if stream is None:
            return
        line, buffer = stream
        if page is None:
            self._stream = None
            return
        samples = buffer.take_available()
        if len(samples):
            page.send_binary(samples.astype("<i2").tobytes())
        if buffer.ended:
            page.send_json({"event": EVENT_SPEECH_END, "id": line})
            self._stream = None
            # Its length is known now: the page's answer is waited for that long.
            self._until = self._clock() + buffer.seconds + PLAYED_MARGIN_SECONDS

    def played(self, line: int, seconds: float) -> None:
        """The page says it has played the line `line`, in `seconds` as it measured."""
        self.last_played = (line, seconds)
        if line == self._flying:
            self._flying = None
            self._advance()

    def stop_playback(self) -> None:
        """Have the page drop every sound scheduled and queued, now (DK-20).

        The lines waiting their turn are dropped with it: they are never sent.
        """
        was = self._flying is not None or self._stream is not None
        self._flying = None
        self._stream = None
        self._waiting.clear()
        page = self.page
        if page is not None and was:
            page.send_json({"event": EVENT_STOP})

    def detach(self) -> None:
        """The page is gone: nothing is in flight to it any more."""
        self.page = None
        self._flying = None
        self._stream = None
        self._waiting.clear()
