"""A session's images, under `run/deck/<session>/` (DK-31). No drawing.

An agent that wants to show an image on the deck writes it into its
session's scratch directory, `FaceContext.scratch()`, and names it in its
response's `content`. The daemon serves the file to that session's own
device and to no other (`autobot.daemon.web`), under `/s/<session>/<name>`.

Nothing here outlives its session: the directory is made on demand, removed
when the session returns to the root, and `run/deck/` is emptied whole when
the daemon starts, so that a crash leaves nothing behind for the next run.
A name is one plain file name: no path, no hidden file, nothing that leaves
the session's own directory.
"""

from __future__ import annotations

import contextlib
import re
import shutil
from pathlib import Path

SCRATCH_DIR = Path("run/deck")
# A session's key: `room`, or a normalised MAC address.
_SESSION = re.compile(r"[a-z0-9]{1,32}")
# A file's name: letters, digits, dots, hyphens and underscores, not hidden.
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class Scratch:
    """The sessions' scratch directories under one directory."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def empty(self) -> None:
        """Remove every session's directory: what the daemon does when it starts."""
        with contextlib.suppress(OSError):
            for found in self.directory.iterdir():
                if found.is_dir() and not found.is_symlink():
                    shutil.rmtree(found, ignore_errors=True)
                else:
                    found.unlink(missing_ok=True)

    def directory_of(self, session: str) -> Path:
        """The session's directory, made when it is not there. `ValueError` for a bad key."""
        if not _SESSION.fullmatch(session):
            raise ValueError(f"{session!r} is not a session's key")
        path = self.directory / session
        path.mkdir(parents=True, exist_ok=True)
        return path

    def path(self, session: str, name: str) -> Path | None:
        """The file `name` of `session`'s scratch; None unless it is a regular file there."""
        if not _SESSION.fullmatch(session) or not _NAME.fullmatch(name):
            return None
        path = self.directory / session / name
        if path.is_symlink() or not path.is_file():
            return None
        return path

    def remove(self, session: str) -> None:
        """Remove the session's directory: it has returned to the root."""
        if _SESSION.fullmatch(session):
            shutil.rmtree(self.directory / session, ignore_errors=True)
