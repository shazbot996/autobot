"""What the daemon publishes: every session, as JSON lines on `run/daemon.sock` (DK-6).

Every event is one JSON object on one line, UTF-8, ending in a newline. It
carries `event`, its name; `session`, whose session it is (`room`, or a
device's normalised MAC address); and `at`, ISO 8601 in UTC with
milliseconds. The rest is the event's own:

- `tree`: the agent tree as `autobot.agents.tree.build_tree` lays it out, so
  that the deck's page and the face draw one model (DK-29): `root`, `agents`
  (each with its `commands`), `boss`, and `edges` (each `to` an agent, with
  its `label`).
- `state`: `idle`, `listening`, `thinking`, `confirming`, `speaking` or
  `composing`, Mother gathering a long turn until she is told (TT-2).
- `position`: where the session stands on the tree: `level`, `node`,
  `phase`, `tier` (AG-3).
- `tier`: `1` and persona `reflex`, autobot; `2` and `mother`, Mother (MO-11).
- `summary`, `detail`, `reflex_status`: a panel's lines, whole, each time
  one changes.
- `skills`: what the skills panel lists (FS-16, DK-33), each with whether
  its words said alone are heard now (`spoken`) and why not (`why`).
- `ears`: whether autobot hears a word said alone in the session now:
  `active` (a session runs), `on`, and `why` not.
- `decision`: the agent, mode, cascade tier, confidence and seconds of a
  routing decision.
- `projection`: what a response shows on the deck (DK-30).
- `wake`, `transcript`, `turn`, `reflex`: what the listener heard of the
  session's source, passed on.
- `reaction`, `mark`, `speaking`, `mouth`: what the character does.
- `server`, `fallback`, `measure`, `rtt`, `listener`: the indicators and
  the measured rows (DK-26, DK-27).

The socket has the listener's rules (`autobot.listener.events`), in a class
of its own, because the daemon never imports the listener (plan choice 7):

- a Unix domain stream socket the daemon binds, mode 0600, removed when it
  stops; a socket file something still answers on means a daemon is already
  running, and a second one refuses to start;
- every event is broadcast to every reader connected at that moment, with
  no backlog and no replay; a reader that has just connected is sent
  `greeting()` first: the tree and the room's state as it stands;
- publishing never blocks the daemon's loop: a reader that is gone, or so
  far behind that its socket buffer is full, is dropped and must reconnect.

Nothing here carries audio, and nothing here is written to the log: a
transcript and a conversation are published to the readers of the socket,
on this machine, and kept nowhere (DK-36).
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from autobot.agents.tree import Tree

SOCKET_PATH = Path("run/daemon.sock")
SOCKET_BACKLOG = 8

EVENT_TREE = "tree"


class AlreadyRunningError(Exception):
    """Another daemon holds the socket. The message is one line."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def tree_event(tree: Tree) -> dict[str, Any]:
    """The agent tree as the `tree` event carries it (DK-29)."""
    commands: dict[str, list[str]] = {}
    for edge in tree.edges:
        if not edge.default:
            commands.setdefault(edge.node.name, []).append(edge.label)
    return {
        "event": EVENT_TREE,
        "root": tree.root.name,
        "agents": [
            {"name": node.name, "commands": commands.get(node.name, [])}
            for node in tree.agents
        ],
        "boss": tree.boss.name if tree.boss is not None else None,
        "edges": [
            {"to": edge.node.name, "label": edge.label, "default": edge.default}
            for edge in tree.edges
        ],
    }


def to_line(event: Mapping[str, Any], session: str, at: datetime) -> str:
    """The event as its one JSON line, with its `session` and `at`, without the newline."""
    data = {"event": event.get("event", ""), "session": session}
    data.update({key: value for key, value in event.items() if key != "event"})
    data["session"] = session
    data["at"] = at.isoformat(timespec="milliseconds")
    return json.dumps(data, ensure_ascii=False)


class DaemonPublisher:
    """Writes the sessions' events to the readers of the daemon's socket."""

    def __init__(
        self,
        socket_path: Path,
        greeting: Callable[[], Sequence[str]] = lambda: (),
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._path = socket_path
        # The lines a reader that has just connected is sent first.
        self.greeting = greeting
        self._clock = clock
        self._server: socket.socket | None = None
        self._readers: list[socket.socket] = []
        # Readers dropped for being gone or too far behind, for the log.
        self.dropped = 0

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
                    f"a daemon is already running: {self._path} is in use"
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
        """Accept waiting readers, and greet each. Never blocks; call it often."""
        if self._server is None:
            return
        while True:
            try:
                reader, _address = self._server.accept()
            except (BlockingIOError, InterruptedError, OSError):
                return
            reader.setblocking(False)
            if self._write(reader, self.greeting()):
                self._readers.append(reader)

    def line(self, event: Mapping[str, Any], session: str) -> str:
        """The event's line, stamped now."""
        return to_line(event, session, self._clock())

    def publish(self, event: Mapping[str, Any], session: str) -> str:
        """Write the event's line to every reader; return the line."""
        line = self.line(event, session)
        self.poll()
        kept = [reader for reader in self._readers if self._write(reader, (line,))]
        self._readers = kept
        return line

    def _write(self, reader: socket.socket, lines: Sequence[str]) -> bool:
        """Send `lines` whole; False, with the reader closed, when it cannot take them."""
        for line in lines:
            data = (line + "\n").encode()
            try:
                sent = reader.send(data)
            except OSError:
                sent = -1
            if sent != len(data):
                # Gone, or too far behind to take a whole line: drop it.
                self.dropped += 1
                with contextlib.suppress(OSError):
                    reader.close()
                return False
        return True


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
