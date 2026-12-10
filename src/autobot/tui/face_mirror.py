"""The face as a view of the daemon's room session (DK-34). No drawing, no audio.

The daemon runs the room's session: its router, its agents and its speakers
(`autobot.daemon`). The face screen no longer runs any of that. `FaceMirror`
reads what the daemon publishes of the session `room` on `run/daemon.sock`
and builds, from those events alone, everything the screen draws:

- the **ticker**, fed the room's `transcript`, `score` and `wake` lines as
  the daemon passes them on, and the daemon's own `note` lines;
- the **eyes**, from `pose`: the pose the daemon's eyes hold, as it changes;
- the **mouth**, from `mouth`: the level of what autobot is saying;
- the **summary** and **detail** panels, the **position** on the tree, the
  **skills**, the reflex heard last (`reflex_status`),
  whether autobot hears a word said alone now (`ears`),
  the **mark**, and Mother's narrative and content;
- the inference **server**'s state, and whether the listener answers;
- `daemon_down`: the daemon's socket is not connected. The screen then says
  so in its header, and draws the idle face.

The **microphone meter** reads `level` lines of the source `room` from the
listener's own socket, `run/listener.sock`: nothing but the listener opens
the microphone (FS-4 as EC-2 amends it).

The mirror runs no router, no agent, no speaker and no capture, and opens
no audio device. It keeps nothing but what is on the screen.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from autobot.agents.tree import LEVEL_ROOT
from autobot.audio_check import INT16_FULL_SCALE
from autobot.config import ROOM, Config
from autobot.tui.face import (
    DetailPanel,
    Ears,
    Skill,
    SummaryLine,
    SummaryPanel,
)
from autobot.tui.face_meters import Bar, bar
from autobot.tui.face_reactions import Pose
from autobot.tui.face_ticker import DEFAULT_MARKER, Ticker
from autobot.tui.monitor import Event, EventSource
from autobot.tui.tree_game import PHASE_LISTENING, Position

# The header's readings, as the microphone meter words them.
OFF_TEXT = "OFF"
SILENT_TEXT = "NO SIGNAL"
# A level line older than this is no level: the listener stopped publishing.
LEVEL_SECONDS = 2.0
# Digital silence for this long is a muted microphone, as the Audio screen says.
SILENCE_SECONDS = 2.0
SILENCE_WARNING = "the microphone delivers silence: check its mute button"

EVENT_LEVEL = "level"


def _level(dbfs: object) -> float:
    """A level in dBFS as sample units; 0 for silence or no reading."""
    if isinstance(dbfs, bool) or not isinstance(dbfs, int | float):
        return 0.0
    return float(INT16_FULL_SCALE) * 10 ** (float(dbfs) / 20.0)


class LevelMeter:
    """The room's microphone level, from the listener's `level` lines (FS-4)."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._at: float | None = None
        self._dbfs: float | None = None
        self._peak: float | None = None
        self._silent_since: float | None = None
        # Kept for the screens that read a meter's error: a mirror has none.
        self.error = ""

    def feed(self, event: Mapping[str, Any]) -> None:
        """One `level` line of the room."""
        now = self._clock()
        dbfs, peak = event.get("dbfs"), event.get("peak_dbfs")
        self._dbfs = float(dbfs) if isinstance(dbfs, int | float) else None
        self._peak = float(peak) if isinstance(peak, int | float) else None
        self._at = now
        if self._dbfs is None:
            if self._silent_since is None:
                self._silent_since = now
        else:
            self._silent_since = None

    @property
    def state(self) -> str:
        """`live`, `silent` or `off`: `off` while no level line comes."""
        now = self._clock()
        if self._at is None or now - self._at > LEVEL_SECONDS:
            return "off"
        since = self._silent_since
        if since is not None and now - since >= SILENCE_SECONDS:
            return "silent"
        return "live"

    @property
    def text(self) -> str:
        state = self.state
        if state == "off":
            return OFF_TEXT
        if state == "silent":
            return SILENT_TEXT
        return "-inf dBFS" if self._dbfs is None else f"{self._dbfs:.1f} dBFS"

    @property
    def warning(self) -> str:
        return SILENCE_WARNING if self.state == "silent" else ""

    def bar(self, width: int) -> Bar:
        if self.state != "live":
            return bar(0.0, 0.0, width)
        return bar(_level(self._dbfs), _level(self._peak), width)


class MirrorMouth:
    """The mouth, from the daemon's `mouth` and `speaking` lines."""

    def __init__(self) -> None:
        self.playing = False
        self._level = 0.0

    def follow(self, level: float) -> None:
        self._level = level

    def speaking(self, on: bool) -> None:
        self.playing = on
        if not on:
            self._level = 0.0

    def level(self) -> float:
        return self._level if self.playing else 0.0

    def bar(self, width: int) -> Bar:
        return bar(self.level(), 0.0, width)


@dataclass
class _Seams:
    wall_clock: Callable[[], datetime]


class MirrorContext:
    """What the screen reads of a face's context: Mother's view, and the clock."""

    def __init__(self, wall_clock: Callable[[], datetime]) -> None:
        self.narrative: list[str] = []
        self.content: list[str] = []
        # The header of her view's column while she listens (TT-2).
        self.mode_header = ""
        self.seams = _Seams(wall_clock)


def _lines(payload: Mapping[str, Any]) -> list[SummaryLine]:
    lines = payload.get("lines")
    if not isinstance(lines, list):
        return []
    return [
        SummaryLine(str(line.get("text", "")), trouble=bool(line.get("trouble")))
        for line in lines
        if isinstance(line, dict)
    ]


def _texts(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


class FaceMirror:
    """Everything the face screen draws, built from the daemon's events."""

    def __init__(
        self,
        config: Config,
        daemon: EventSource,
        listener: EventSource,
        *,
        clock: Callable[[], float],
        wall_clock: Callable[[], datetime] = datetime.now,
        marker: str = DEFAULT_MARKER,
        session: str = ROOM,
    ) -> None:
        self._config = config
        self._daemon = daemon
        self._listener = listener
        self._clock = clock
        self._session = session
        self.ticker = Ticker(marker)
        self.mic = LevelMeter(clock)
        self.mouth = MirrorMouth()
        self.summary = SummaryPanel(config.wake_phrases[0].phrase)
        self.detail = DetailPanel()
        self.context = MirrorContext(wall_clock)
        self.position = Position()
        self.mark = ""
        self.state = "idle"
        # Whether the session's screen is at home, its answer's linger over.
        self.at_home = True
        self.server: tuple[str, str] = ("", "")
        self.listener_up = True
        # True while the daemon's socket is not connected (DK-34).
        self.daemon_down = True
        self._pose = Pose()
        self._skills: list[Skill] = []
        self._reflex_status: list[SummaryLine] = []
        self._ears = Ears(session=False, on=False)
        # The agent tree as the daemon published it; None before it has.
        self.tree: Mapping[str, Any] | None = None

    # --- what the screen reads -----------------------------------------------------

    def pose(self) -> Pose:
        return self._pose

    def skills(self) -> list[Skill]:
        return list(self._skills)

    def reflex_status(self) -> list[SummaryLine]:
        return list(self._reflex_status)

    def ears(self) -> Ears:
        return self._ears

    def next_frame(self) -> float:
        """Seconds until the next frame is wanted: when the ticker's next column is due."""
        return self.ticker.due(self._clock())

    # --- each frame ------------------------------------------------------------------

    def tick(self) -> None:
        """One frame: take what the daemon and the listener have published."""
        events = self._daemon.poll()
        connected = self._daemon.connected
        if connected:
            for event in events:
                if event.get("session", ROOM) == self._session:
                    self._take(event)
        if connected == self.daemon_down:
            self.daemon_down = not connected
            if self.daemon_down:
                self._forget()
        for event in self._listener.poll():
            if event.get("event") == EVENT_LEVEL and event.get("source", ROOM) == ROOM:
                self.mic.feed(event)
        self.ticker.down = self.daemon_down or not self.listener_up
        self.ticker.advance(self._clock())

    def close(self) -> None:
        """The screen closes: both streams are let go. Nothing was opened but them."""
        for stream in (self._daemon, self._listener):
            close = getattr(stream, "close", None)
            if callable(close):
                close()

    def _forget(self) -> None:
        """The daemon is gone: nothing it said still stands; the idle face is drawn."""
        self.position = Position()
        self.mark = ""
        self.state = "idle"
        self.at_home = True
        self.mouth.speaking(False)
        self._pose = Pose()
        self._reflex_status = []
        self._ears = Ears(session=False, on=False)
        self.context.narrative = []
        self.context.content = []
        self.context.mode_header = ""

    def _take(self, event: Event) -> None:
        kind = event.get("event")
        if kind in ("transcript", "score", "wake"):
            self.ticker.feed([event])
        elif kind == "note":
            self.ticker.note(str(event.get("text", "")))
        elif kind == "pose":
            self._pose = Pose(
                across=str(event.get("across", "center")),
                level=str(event.get("level", "middle")),
                lid=str(event.get("lid", "open")),
            )
        elif kind == "mouth":
            level = event.get("level", 0.0)
            self.mouth.follow(float(level) if isinstance(level, int | float) else 0.0)
        elif kind == "speaking":
            self.mouth.speaking(event.get("on") is True)
        elif kind == "summary":
            self.summary.lines.clear()
            self.summary.lines.extend(_lines(event))
        elif kind == "detail":
            self._detail(_texts(event.get("lines")))
        elif kind == "position":
            self.position = Position(
                level=str(event.get("level", LEVEL_ROOT)),
                node=str(event.get("node", "")),
                phase=str(event.get("phase", PHASE_LISTENING)),
                tier=int(event.get("tier", 0) or 0),
            )
        elif kind == "skills":
            self._skills = _skills(event.get("skills"))
        elif kind == "reflex_status":
            self._reflex_status = _lines(event)
        elif kind == "ears":
            self._ears = Ears(
                session=event.get("active") is True,
                on=event.get("on") is True,
                why=str(event.get("why", "")),
            )
        elif kind == "mark":
            self.mark = str(event.get("mark", ""))
        elif kind == "state":
            self.state = str(event.get("state", "idle"))
        elif kind == "home":
            self.at_home = event.get("home") is not False
        elif kind == "mother":
            self.context.narrative = _texts(event.get("narrative"))
            self.context.content = _texts(event.get("content"))
            self.context.mode_header = str(event.get("mode", ""))
        elif kind == "server":
            self.server = (str(event.get("state", "")), str(event.get("reason", "")))
        elif kind == "listener":
            self.listener_up = event.get("state") != "down"
        elif kind == "tree":
            self.tree = event

    def _detail(self, lines: list[str]) -> None:
        """Replace the detail's lines; a panel scrolled back stays where it is."""
        scroll = self.detail.scroll
        self.detail.lines.clear()
        self.detail.lines.extend(lines)
        self.detail.scroll = min(scroll, max(0, len(lines) - 1)) if lines else 0


def _skills(value: object) -> list[Skill]:
    from autobot.tui.face import SKILL_CANCEL, SKILL_HOME, SKILL_REFLEX

    skills: list[Skill] = []
    if not isinstance(value, list):
        return skills
    for item in value:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", ""))
        kind = key if key in (SKILL_CANCEL, SKILL_HOME) else SKILL_REFLEX
        skills.append(
            Skill(
                key=key,
                kind=kind,
                label=str(item.get("label", "")),
                action=str(item.get("action", key.split(":", 1)[-1])),
                disabled=bool(item.get("disabled")),
                heard=bool(item.get("heard")),
                ready=item.get("ready") is not False,
                spoken=item.get("spoken") is not False,
                why=str(item.get("why", "")),
            )
        )
    return skills
