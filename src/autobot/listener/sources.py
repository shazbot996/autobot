"""The listener hears every source: the room, and each device (DK-16). No audio device.

The room's source is the NUC's microphone. A device's is the audio its
browser captures, which the daemon relays here frame by frame
(`autobot.daemon.relay`). `SourcesServer` is where it arrives: a Unix domain
stream socket, `run/listener.sources.sock`, bound with the publisher's rules
(mode 0600, a stale file removed, a live one refused).

The protocol is the smallest that lets the listener hear a device exactly
as it hears the microphone (plan choice 6):

1. the connection's first line is one JSON object naming the source,
   `{"source": "aabbccddeeff"}`, the device's normalised MAC address;
2. after it, raw frames: `frame_samples` samples of 16-bit little-endian
   mono PCM each, at the listener's sample rate, with no header between.

Each connection becomes a `RemoteSource`, fed by a reader thread of its own
into a bounded queue, oldest frame dropped when full, as every consumer of
the microphone's fan-out is fed. The listener's loop takes the sources that
have opened with `poll`, reads each one's frames with `drain`, and drops a
source once its connection has closed and its queue is empty. A second
connection naming a source that is live replaces it: the first is closed.

Nothing of a device's audio is written anywhere: frames are held in the
queue until the loop takes them, as the microphone's are (DK-17).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import socket
import threading
from pathlib import Path
from types import TracebackType
from typing import Self

import numpy as np

from autobot.listener.detector import Frame
from autobot.listener.events import AlreadyRunningError, _answers
from autobot.listener.fanout import Consumer

SOURCES_SOCKET_PATH = Path("run/listener.sources.sock")
SOCKET_BACKLOG = 8
# The room: the NUC's own microphone. Never a name a connection may take.
SOURCE_ROOM = "room"
# A source's name: a normalised MAC address.
_NAME = re.compile(r"[0-9a-f]{12}")
# The longest header line taken, and how long a connection has to send it.
HEADER_BYTES = 256
HEADER_SECONDS = 2.0
SAMPLE_WIDTH = 2


class RemoteSource:
    """One device's audio, as frames: the `FrameSource` of a connection."""

    def __init__(self, name: str, connection: socket.socket, capacity: int) -> None:
        self.name = name
        self.consumer = Consumer(name, capacity)
        self._connection = connection
        self._closed = threading.Event()

    @property
    def closed(self) -> bool:
        """Whether the connection has ended: no further frame will come."""
        return self._closed.is_set()

    @property
    def finished(self) -> bool:
        """Closed, and every frame it sent has been taken."""
        return self.closed and len(self.consumer) == 0

    def read(self, timeout: float) -> Frame | None:
        """The oldest frame not yet taken; None when none comes within `timeout`."""
        return self.consumer.get(timeout)

    def drain(self) -> list[Frame]:
        """Every frame not yet taken, oldest first."""
        return self.consumer.drain()

    def close(self) -> None:
        """End the source: its connection is shut, and its reader thread ends."""
        self._closed.set()
        with contextlib.suppress(OSError):
            self._connection.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            self._connection.close()

    def pump(self, frame_samples: int) -> None:
        """Read frames until the connection ends. Runs on the source's own thread."""
        size = frame_samples * SAMPLE_WIDTH
        pending = b""
        try:
            while not self._closed.is_set():
                chunk = self._connection.recv(size * 4)
                if not chunk:
                    break
                pending += chunk
                while len(pending) >= size:
                    frame = np.frombuffer(pending[:size], dtype="<i2").astype(np.int16)
                    pending = pending[size:]
                    self.consumer.offer(frame)
        except OSError:
            pass
        finally:
            self._closed.set()
            with contextlib.suppress(OSError):
                self._connection.close()


def read_header(connection: socket.socket) -> tuple[str, bytes]:
    """The source a new connection names, and what it sent after the line.

    `ValueError` when the first line is not `{"source": "<normalised mac>"}`,
    is too long, or does not come within `HEADER_SECONDS`.
    """
    connection.settimeout(HEADER_SECONDS)
    data = b""
    while b"\n" not in data:
        if len(data) > HEADER_BYTES:
            raise ValueError("the header line is too long")
        try:
            chunk = connection.recv(HEADER_BYTES)
        except OSError:
            raise ValueError("no header line came") from None
        if not chunk:
            raise ValueError("the connection closed before its header line")
        data += chunk
    line, _, rest = data.partition(b"\n")
    try:
        header = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("the header line is not JSON") from None
    name = header.get("source") if isinstance(header, dict) else None
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError("the header names no source: a normalised MAC address")
    connection.settimeout(None)
    return name, rest


class SourcesServer:
    """Accepts the devices' audio connections; one `RemoteSource` to each."""

    def __init__(self, socket_path: Path, frame_samples: int, capacity: int) -> None:
        self._path = socket_path
        self._frame_samples = frame_samples
        self._capacity = capacity
        self._server: socket.socket | None = None
        self._lock = threading.Lock()
        # The sources opened since the last `poll`, and the live one of each name.
        self._opened: list[RemoteSource] = []
        self._live: dict[str, RemoteSource] = {}
        # Connections refused for a bad header, counted for the log.
        self.refused = 0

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
        """Close every source and the socket, and remove its file."""
        with self._lock:
            live, self._live, self._opened = list(self._live.values()), {}, []
        for source in live:
            source.close()
        if self._server is not None:
            with contextlib.suppress(OSError):
                self._server.close()
            self._server = None
            with contextlib.suppress(OSError):
                self._path.unlink()

    def poll(self) -> list[RemoteSource]:
        """Accept waiting connections; the sources that have opened since last asked.

        Never blocks: a connection's header is read on a thread of its own.
        """
        server = self._server
        while server is not None:
            try:
                connection, _address = server.accept()
            except (BlockingIOError, InterruptedError, OSError):
                break
            threading.Thread(
                target=self._serve, args=(connection,), name="source", daemon=True
            ).start()
        with self._lock:
            opened, self._opened = self._opened, []
        return opened

    def _serve(self, connection: socket.socket) -> None:
        """One connection: its header, then its frames until it ends."""
        try:
            name, rest = read_header(connection)
        except ValueError:
            self.refused += 1
            with contextlib.suppress(OSError):
                connection.close()
            return
        source = RemoteSource(name, connection, self._capacity)
        with self._lock:
            replaced = self._live.get(name)
            self._live[name] = source
            self._opened.append(source)
        if replaced is not None:
            # A second connection naming a live source replaces it.
            replaced.close()
        size = self._frame_samples * SAMPLE_WIDTH
        while len(rest) >= size:
            source.consumer.offer(
                np.frombuffer(rest[:size], dtype="<i2").astype(np.int16)
            )
            rest = rest[size:]
        if rest:
            # A frame begun in the header's read: take the rest of it first.
            try:
                while len(rest) < size:
                    more = connection.recv(size - len(rest))
                    if not more:
                        break
                    rest += more
            except OSError:
                rest = b""
            if len(rest) == size:
                source.consumer.offer(np.frombuffer(rest, dtype="<i2").astype(np.int16))
        source.pump(self._frame_samples)
        with self._lock:
            if self._live.get(name) is source:
                del self._live[name]
