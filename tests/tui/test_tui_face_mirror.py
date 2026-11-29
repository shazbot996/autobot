"""The face's mirror of the daemon's room session (DK-34): events in, a picture out."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tui_fakes import CONFIG_TEXT, FakeEvents

from autobot.config import load_config
from autobot.tui.face_mirror import (
    LEVEL_SECONDS,
    OFF_TEXT,
    SILENCE_SECONDS,
    SILENT_TEXT,
    FaceMirror,
)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        path = tmp_path / "autobot.toml"
        path.write_text(CONFIG_TEXT, encoding="utf-8")
        self.clock = Clock()
        self.daemon = FakeEvents()
        self.listener = FakeEvents()
        self.mirror = FaceMirror(
            load_config(path), self.daemon, self.listener, clock=self.clock
        )

    def says(self, *events: dict[str, Any]) -> None:
        """The daemon publishes these of the room, and one frame passes."""
        self.daemon.feed(*({"session": "room", **event} for event in events))
        self.mirror.tick()


def test_before_the_daemon_answers_it_is_down_and_the_face_is_idle(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.mirror.tick()
    mirror = rig.mirror
    assert mirror.daemon_down
    assert mirror.ticker.down
    assert mirror.state == "idle"
    assert mirror.pose().lid == "open"
    assert mirror.skills() == [] and mirror.reflex_status() == []
    assert mirror.mic.state == "off" and mirror.mic.text == OFF_TEXT


def test_the_daemons_events_build_what_the_screen_draws(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.says(
        {"event": "state", "state": "thinking"},
        {"event": "position", "level": "agents", "node": "time", "phase": "running"},
        {
            "event": "summary",
            "lines": [{"text": "you: time"}, {"text": "no", "trouble": True}],
        },
        {"event": "detail", "lines": ["one", "two"]},
        {"event": "mark", "mark": "cancelled"},
        {"event": "pose", "across": "left", "level": "up", "lid": "half"},
        {"event": "speaking", "on": True},
        {"event": "mouth", "level": 9000.0},
        {"event": "reflex_status", "lines": [{"text": "quiet"}]},
        {"event": "mother", "narrative": ["She looks."], "content": ["a table"]},
        {"event": "server", "state": "up", "reason": ""},
        {
            "event": "skills",
            "skills": [
                {"key": "cancel", "label": "cancel", "action": "cancel"},
                {
                    "key": "reflex:quiet",
                    "label": "stop talking",
                    "action": "quiet",
                    "asks": True,
                    "disabled": True,
                    "heard": True,
                },
            ],
        },
    )
    mirror = rig.mirror
    assert not mirror.daemon_down
    assert mirror.state == "thinking"
    assert (mirror.position.level, mirror.position.node, mirror.position.phase) == (
        "agents",
        "time",
        "running",
    )
    assert [(line.text, line.trouble) for line in mirror.summary.lines] == [
        ("you: time", False),
        ("no", True),
    ]
    assert list(mirror.detail.lines) == ["one", "two"]
    assert mirror.mark == "cancelled"
    pose = mirror.pose()
    assert (pose.across, pose.level, pose.lid) == ("left", "up", "half")
    assert mirror.mouth.playing and mirror.mouth.bar(10).cells > 0
    assert [line.text for line in mirror.reflex_status()] == ["quiet"]
    assert mirror.context.narrative == ["She looks."]
    assert mirror.context.content == ["a table"]
    assert mirror.server == ("up", "")
    cancel, quiet = mirror.skills()
    assert cancel.kind == "cancel" and not cancel.disabled
    assert (quiet.key, quiet.action, quiet.label) == (
        "reflex:quiet",
        "quiet",
        "stop talking",
    )
    assert quiet.asks_first and quiet.disabled and quiet.heard


def test_the_ears_and_a_skill_not_heard_now_are_mirrored(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert not rig.mirror.ears().session
    why = 'Not hearing commands while Mother speaks. Say "autobot, go back".'
    rig.says(
        {"event": "ears", "active": True, "on": False, "why": why},
        {
            "event": "skills",
            "skills": [
                {"key": "cancel", "label": "cancel", "spoken": False, "why": why},
                {"key": "home", "label": "go back"},
            ],
        },
    )
    ears = rig.mirror.ears()
    assert ears.session and not ears.on and ears.why == why
    cancel, home = rig.mirror.skills()
    assert not cancel.spoken and cancel.why == why
    assert home.spoken and home.why == ""


def test_another_sessions_events_are_not_the_rooms(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.daemon.feed({"event": "state", "state": "speaking", "session": "aabbccddeeff"})
    rig.mirror.tick()
    assert not rig.mirror.daemon_down
    assert rig.mirror.state == "idle"


def test_the_ticker_takes_what_was_heard_and_the_daemons_notes(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.says(
        {"event": "transcript", "stretch": 1, "text": "good morning", "final": True},
        {"event": "note", "text": "server up"},
    )
    assert "good morning" in rig.mirror.ticker.text
    assert "server up" in rig.mirror.ticker.text


def test_when_the_daemon_goes_the_face_goes_idle_and_says_so(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.says(
        {"event": "state", "state": "speaking"},
        {"event": "speaking", "on": True},
        {"event": "position", "level": "agents", "node": "time", "phase": "running"},
        {"event": "mark", "mark": "cancelled"},
        {"event": "mother", "narrative": ["x"], "content": ["y"]},
    )
    rig.daemon.drop()
    rig.mirror.tick()
    mirror = rig.mirror
    assert mirror.daemon_down and mirror.ticker.down
    assert mirror.state == "idle" and mirror.mark == ""
    assert not mirror.mouth.playing
    assert mirror.position.node == ""
    assert mirror.context.narrative == [] and mirror.context.content == []
    # It comes back when the daemon does.
    rig.says({"event": "state", "state": "listening"})
    assert not mirror.daemon_down and mirror.state == "listening"


def test_the_listener_being_down_is_told_by_the_daemon(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.says({"event": "listener", "state": "down"})
    assert not rig.mirror.listener_up and rig.mirror.ticker.down
    rig.says({"event": "listener", "state": "up"})
    assert rig.mirror.listener_up and not rig.mirror.ticker.down


def test_the_meter_reads_the_rooms_level_lines_from_the_listener(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    mic = rig.mirror.mic
    # A device's level is not the room's.
    rig.listener.feed({"event": "level", "source": "aabbccddeeff", "dbfs": -3.0})
    rig.mirror.tick()
    assert mic.state == "off"
    rig.listener.feed(
        {"event": "level", "source": "room", "dbfs": -20.0, "peak_dbfs": -10.0}
    )
    rig.mirror.tick()
    assert mic.state == "live" and mic.text == "-20.0 dBFS"
    meter = mic.bar(20)
    assert meter.cells > 0 and meter.hold > meter.cells
    # Digital silence, for long enough, is a muted microphone.
    for _ in range(3):
        rig.listener.feed({"event": "level", "source": "room", "dbfs": None})
        rig.mirror.tick()
        rig.clock.now += SILENCE_SECONDS / 2
    rig.listener.feed({"event": "level", "source": "room", "dbfs": None})
    rig.mirror.tick()
    assert mic.state == "silent" and mic.text == SILENT_TEXT and mic.warning
    assert mic.bar(20).cells == 0
    # No level line for a while: the meter is off again.
    rig.clock.now += LEVEL_SECONDS + 0.1
    assert mic.state == "off" and mic.warning == ""


def test_closing_lets_both_streams_go_and_nothing_else(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.mirror.tick()
    rig.mirror.close()
    assert rig.daemon.closes == 1 and rig.listener.closes == 1
