"""A device's microphone frames, on to the listener (DK-16, DK-17). No audio device.

The page captures with Chrome's own echo canceller and sends one listener
frame in each binary WebSocket message: `frame_samples` samples of 16-bit
mono PCM (DK-13). The daemon processes none of it: no voice activity
detection, no wake word and no transcription run here (`CN-1`). `SourceLink`
passes each frame on to the listener's sources socket,
`run/listener.sources.sock`, where the listener hears the device exactly as
it hears the NUC's microphone:

1. one header line, `{"source": "<the device's normalised MAC>"}`;
2. then every frame, as it came, with nothing between.

A message that is not exactly one frame long is dropped and counted. A
frame is written and forgotten: nothing of a device's audio is kept here or
written anywhere (DK-17). The link closes when the page switches its
microphone off, closes, or is taken over; closing it ends the device's
source in the listener.

`on_frame`, when set, is given each frame too: the session's capture, for
an agent that records the device's owner (the echo agent; plan choice 10).
It keeps what it is given in memory only, as it does in the room.
"""

from __future__ import annotations

import contextlib
import json
import socket
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np
import numpy.typing as npt

SOURCES_SOCKET_PATH = Path("run/listener.sources.sock")
SAMPLE_WIDTH = 2
# int16 full scale, for the level a page is shown of its own microphone.
FULL_SCALE = 32768.0
# How long a write to the listener may wait, in seconds: the audio is live.
SEND_SECONDS = 0.5

type Frame = npt.NDArray[np.int16]


class RelayError(Exception):
    """The listener's sources socket cannot be reached. The message is one line."""


class SourceLink:
    """One device's frames, written to the listener's sources socket."""

    def __init__(self, path: Path, source: str, frame_samples: int) -> None:
        self._path = path
        self.source = source
        self._frame_bytes = frame_samples * SAMPLE_WIDTH
        self._socket: socket.socket | None = None
        self._lock = threading.Lock()
        # Frames passed on, and messages dropped for not being one frame.
        self.sent = 0
        self.dropped = 0
        # The peak of the last frame, from 0 to 1: the page's own level, echoed.
        self.level = 0.0
        # Given each frame as samples, when set: the session's capture.
        self.on_frame: Callable[[Frame], None] | None = None

    @property
    def open(self) -> bool:
        return self._socket is not None

    def connect(self) -> None:
        """Open the connection and name the source. `RelayError` when the listener is away."""
        if self._socket is not None:
            return
        link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            link.settimeout(SEND_SECONDS)
            link.connect(str(self._path))
            link.sendall(json.dumps({"source": self.source}).encode() + b"\n")
        except OSError:
            link.close()
            raise RelayError(
                f"the listener is not hearing devices: {self._path} does not answer"
            ) from None
        with self._lock:
            self._socket = link

    def send(self, message: bytes) -> bool:
        """Pass one binary message on as one frame; False when it was dropped.

        Called on the WebSocket's reader thread. A message that is not one
        frame is dropped and counted; a listener that has gone closes the link.
        """
        if len(message) != self._frame_bytes:
            self.dropped += 1
            return False
        with self._lock:
            link = self._socket
            if link is None:
                return False
            try:
                link.sendall(message)
            except OSError:
                self._socket = None
                with contextlib.suppress(OSError):
                    link.close()
                return False
        self.sent += 1
        samples = np.frombuffer(message, dtype="<i2").astype(np.int16)
        if len(samples):
            self.level = float(np.abs(samples.astype(np.int32)).max()) / FULL_SCALE
        hear = self.on_frame
        if hear is not None:
            hear(samples)
        return True

    def close(self) -> None:
        """End the device's source: the microphone is off, or the page is gone."""
        with self._lock:
            link, self._socket = self._socket, None
        if link is not None:
            with contextlib.suppress(OSError):
                link.close()
        self.level = 0.0
