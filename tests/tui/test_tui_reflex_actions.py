"""`autobot.tui.reflex_actions`: the control reflexes and the side tasks on the face.

The face runs the real router and the real core agent on fakes: the model,
the watcher, the voice, the audio, the listener's commands and the clock.
A request in flight is a fake connection in the face's registry. Nothing
is asked of a server and nothing is played.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import CONFIG_TEXT, FakeAudio, FakeRunner, FakeVoice

from agents.agent_fakes import FakeModel, fake_models
from autobot.agents.core import LISTENING, Core
from autobot.agents.gemini import ChatAnswer
from autobot.config import parse_config
from autobot.server.contract import Message
from autobot.tones import SAMPLE_RATE
from autobot.tui.face import MEASURED_PREFIXES, FaceModel, Seams, reflex_skill
from autobot.tui.reflex_actions import (
    CANCELLED,
    LISTENING_MODE,
    NOT_BUILT,
    NOTHING_RUNNING,
    NOTHING_TO,
    NOTHING_TO_REPEAT,
    ROW_CHANGED,
    ROW_ENDED,
    ROW_RECOGNISED,
    ROW_SILENT,
    ROW_SPOKEN,
    ROW_TAKEN,
    SERVER_UNWATCHED,
    SKILL_OFF,
    heard_from,
    progress_line,
)
from autobot.tui.router import Progress, Router
from autobot.tui.runner import FunctionTask, listener_session_close_argv
from autobot.tui.tree_game import PHASE_DONE, Position
from server.server_fakes import FakeConnection, FakeWatch

AT = "2026-11-28T17:30:00.000+00:00"
FRAME = 0.1
SAID = "tell me a joke"
ANSWER = "It is three. Anything else?"
# Long enough for the fake voice's clips to be spoken.
SPOKEN = 10.0
REFLEXES = """
[[reflexes]]
phrase = "cancel"
action = "cancel"

[[reflexes]]
phrase = "stop talking"
action = "quiet"

[[reflexes]]
phrase = "server status"
action = "server"
"""
# The side tasks.
SIDE_TASKS = """
[[reflexes]]
phrase = "cancel"
action = "cancel"

[[reflexes]]
phrase = "check progress"
action = "progress"

[[reflexes]]
phrase = "repeat that"
action = "repeat"

[[reflexes]]
phrase = "server status"
action = "server"
"""


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def transcript(text: str, stretch: int, kind: str = "text_match") -> dict[str, Any]:
    return {
        "event": "transcript",
        "phrase": "autobot",
        "kind": kind,
        "text": text,
        "stretch": stretch,
        "at": AT,
    }


def score(stretch: int) -> dict[str, Any]:
    return {
        "event": "score",
        "phrase": "autobot",
        "kind": "text_match",
        "score": 1.0,
        "stretch": stretch,
        "at": AT,
    }


def wake() -> dict[str, Any]:
    return {
        "event": "wake",
        "phrase": "autobot",
        "target": "ack",
        "kind": "text_match",
        "score": 1.0,
        "at": AT,
    }


def turn(text: str, stretch: int) -> dict[str, Any]:
    return {
        "event": "turn",
        "stretch": stretch,
        "text": text,
        "transcriber": "local:tiny.en",
        "at": AT,
    }


def reflex(
    phrase: str, action: str, stretch: int, latency_ms: int = 400
) -> dict[str, Any]:
    return {
        "event": "reflex",
        "stretch": stretch,
        "phrase": phrase,
        "action": action,
        "latency_ms": latency_ms,
        "at": AT,
    }


# Mother's tones are off here: these tests time her speech frame by frame,
# and her tones have tests of their own (TT-17).
MOTHER_SILENT = """
[tones.mother]
volume = 0
"""


class Rig:
    """The face running the router, with the core agent on a fake local model."""

    def __init__(self, tmp_path: Path, extra: str = "") -> None:
        self.clock = FakeClock()
        self.audio = FakeAudio()
        self.runner = FakeRunner()
        self.voice = FakeVoice()
        self.local = FakeModel(
            replies=[
                ChatAnswer(json.dumps({"summary": ANSWER, "detail": []})),
            ]
        )
        self.routers: list[Router] = []

        def router() -> Router:
            made = Router()
            self.routers.append(made)
            return made

        self.model = FaceModel(
            parse_config(
                tomllib.loads(
                    CONFIG_TEXT
                    + extra
                    + ("" if "[tones.mother]" in extra else MOTHER_SILENT)
                )
            ),
            experience=router,
            audio=self.audio,
            runner=self.runner,
            render=self.voice,
            spawn=lambda function: FunctionTask(function, inline=True),
            repo=tmp_path,
            models_root=tmp_path,
            hostname="nuc",
            clock=self.clock,
            seams=Seams(models=fake_models(local=self.local), watch=FakeWatch()),
        )
        self.stretch = 0

    @property
    def face(self) -> Any:
        return self.model.context

    @property
    def router(self) -> Router:
        return self.routers[-1]

    @property
    def summary(self) -> list[str]:
        return self.model.summary.texts

    def next_stretch(self) -> int:
        self.stretch += 1
        return self.stretch

    def wake(self) -> None:
        stretch = self.next_stretch()
        self.model.feed([transcript("hey autobot", stretch), score(stretch), wake()])

    def feed(self, *events: dict[str, Any]) -> None:
        self.model.feed(list(events))
        self.model.tick()

    def frames(self, seconds: float) -> None:
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.model.tick()

    def core_turn(self) -> Core:
        """Wake, and ask the core agent something: its first sentence is being spoken."""
        self.wake()
        self.feed(turn(SAID, self.next_stretch()))
        agent = self.router.agent
        assert isinstance(agent, Core)
        assert self.face.playing and len(self.audio.played) == 1
        return agent

    def in_flight(self) -> FakeConnection:
        """A request of the session open to the inference server."""
        connection = FakeConnection()
        self.face.in_flight.begin().opened(connection)
        return connection

    def chimes(self) -> list[str]:
        """The verbs of the tones waiting to be played, or playing."""
        return [chime.verb for chime in self.face.chimes]

    def rows(self) -> list[tuple[str, str]]:
        return [(timing.action, timing.row) for timing in self.model.reflexes.timings]


# --- cancel -------------------------------------------------------------------------


def test_cancel_during_a_core_turn_ends_everything_at_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path, REFLEXES)
    core = rig.core_turn()
    connection = rig.in_flight()
    stops = rig.audio.stops
    rig.feed(reflex("cancel", "cancel", rig.next_stretch(), latency_ms=450))
    # Nothing is asked: playback stopped, the request was closed, the session
    # is at the root, and the close tone says it has ended.
    assert rig.audio.stops == stops + 1
    assert connection.shut and len(rig.face.in_flight) == 0 and not rig.model.running
    assert rig.router.position == Position("root", "", PHASE_DONE)
    assert rig.runner.sessions[-1] == listener_session_close_argv()
    assert rig.chimes() == ["close"]
    # Shown, not spoken, and nothing is left to say.
    assert rig.summary[-1] == CANCELLED
    assert CANCELLED not in [text for text, _, _ in rig.voice.calls]
    assert not rig.face.speech
    assert core.done and core.messages == [Message(role="user", content=SAID)]
    assert rig.model.eyes.name == "done"
    rig.frames(5.0)
    # The sentence that was cut, then the close tone: nothing more of hers.
    assert len(rig.audio.played) == 2 and not rig.face.chimes
    timings = list(rig.model.reflexes.timings)
    # Each row is timed from the stretch's last voiced frame.
    assert [(timing.row, timing.budget) for timing in timings] == [
        (ROW_RECOGNISED, 0.9),
        (ROW_SILENT, 1.0),
        (ROW_ENDED, 1.0),
    ]
    assert [timing.seconds for timing in timings] == pytest.approx([0.45] * 3)
    assert not any(timing.over for timing in timings)


def test_a_reflex_over_its_budget_is_marked(tmp_path: Path) -> None:
    rig = Rig(tmp_path, REFLEXES)
    rig.core_turn()
    rig.feed(reflex("cancel", "cancel", rig.next_stretch(), latency_ms=1300))
    over = [timing.row for timing in rig.model.reflexes.timings if timing.over]
    assert over == [ROW_RECOGNISED, ROW_SILENT, ROW_ENDED]


# --- quiet -----------------------------------------------------------------------------


def test_quiet_cuts_the_sentence_being_spoken_and_plays_the_heard_tone(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, REFLEXES)
    core = rig.core_turn()
    rig.feed(reflex("stop talking", "quiet", rig.next_stretch()))
    assert not rig.face.speech
    assert rig.chimes() == ["heard"]
    rig.frames(2.0)
    # The rest of the answer was never spoken: only the heard tone played.
    assert len(rig.audio.played) == 2 and not rig.face.chimes
    assert core.stage == "listening" and not core.done
    assert rig.model.running and rig.summary[-1] == LISTENING
    assert rig.rows() == [("quiet", ROW_RECOGNISED), ("quiet", ROW_SILENT)]


# --- the session a reflex's own wake began ------------------------------------------


def test_a_reflex_that_woke_the_listener_begins_no_session(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    stretch = rig.next_stretch()
    rig.model.feed([transcript("Autobot, cancel.", stretch), score(stretch), wake()])
    assert rig.routers == [] and not rig.model.running
    assert rig.runner.sessions == [listener_session_close_argv()]
    rig.feed(reflex("cancel", "cancel", stretch))
    # It acts at once; with no session to end, the heard tone says it was taken.
    assert rig.summary[-1] == CANCELLED
    assert rig.chimes() == ["heard"]


def test_a_reflex_ends_the_session_its_wake_began_before_any_command(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    # A wake kind that fires before the stretch is transcribed.
    stretch = rig.next_stretch()
    rig.model.feed([score(stretch), wake()])
    router = rig.router
    assert rig.model.running
    rig.feed(
        transcript("autobot cancel", stretch, kind="reflex"),
        reflex("cancel", "cancel", stretch),
    )
    assert not rig.model.running
    assert router.done and router.agent is None and router.decision is None
    assert rig.runner.sessions[-1] == listener_session_close_argv()
    # The session its own wake began ends with no close tone of its own.
    assert rig.chimes() == ["heard"]


def test_the_turn_of_a_reflex_stretch_is_dropped(tmp_path: Path) -> None:
    rig = Rig(tmp_path, REFLEXES)
    rig.wake()
    stretch = rig.next_stretch()
    rig.feed(turn("weather", stretch), reflex("server status", "server", stretch))
    assert rig.router.agent is None and rig.router.decision is None
    assert rig.summary[-1] == "server: up (stt, route, chat)"


def test_a_reflex_whose_action_the_face_lacks_is_one_detail_line(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.wake()
    rig.feed(reflex("dance", "dance", rig.next_stretch()))
    assert rig.model.detail.lines[-1] == NOT_BUILT.format(
        phrase="dance", action="dance"
    )
    assert rig.model.running


# --- a disabled skill (FS-16) -----------------------------------------------------


def test_a_reflex_whose_skill_is_disabled_does_not_act(tmp_path: Path) -> None:
    rig = Rig(tmp_path, REFLEXES)
    rig.wake()
    rig.face.disable_skill(reflex_skill("cancel"))
    stops = rig.audio.stops
    stretch = rig.next_stretch()
    rig.feed(turn("weather", stretch), reflex("cancel", "cancel", stretch))
    assert rig.model.detail.lines[-1] == SKILL_OFF.format(phrase="cancel")
    # The session runs on, and its stretch's turn was dropped.
    assert rig.model.running and not rig.router.done
    assert rig.router.agent is None and rig.router.decision is None
    # Nothing else: no hush, no tone, no line in the summary.
    assert CANCELLED not in rig.summary
    assert rig.chimes() == []
    assert rig.audio.stops == stops and rig.rows() == []
    # Enabled again, the same reflex acts.
    rig.face.enable_skill(reflex_skill("cancel"))
    rig.feed(reflex("cancel", "cancel", rig.next_stretch()))
    assert rig.summary[-1] == CANCELLED and not rig.model.running


def test_a_reflex_its_experience_disables_does_not_act_either(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.wake()
    rig.router.disabled_skills = {reflex_skill("quiet")}  # type: ignore[attr-defined]
    rig.feed(reflex("stop talking", "quiet", rig.next_stretch()))
    assert rig.model.detail.lines[-1] == SKILL_OFF.format(phrase="stop talking")
    assert rig.chimes() == [] and rig.model.running


def test_a_reflex_line_without_a_stretch_is_not_taken() -> None:
    assert heard_from({"event": "reflex", "action": "cancel"}, 0.0) is None
    heard = heard_from(reflex("cancel", "cancel", 3, latency_ms=250), 10.0)
    assert heard is not None and heard.voiced_at == 9.75


# --- the side tasks ---------------------------------------------------------------------


def until(rig: Rig, condition: Callable[[], bool], seconds: float = 30.0) -> None:
    """Run frames until `condition` holds, failing after `seconds`."""
    for _ in range(round(seconds / FRAME)):
        if condition():
            return
        rig.frames(FRAME)
    assert condition()


def spoken(rig: Rig) -> list[str]:
    """The lines rendered in autobot's voice, in order."""
    return [text for text, _, _ in rig.voice.calls]


def test_check_progress_is_spoken_between_two_sentences(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    core = rig.core_turn()
    rig.frames(2.0)
    messages = list(core.messages)
    rig.feed(reflex("check progress", "progress", rig.next_stretch()))
    line = "Mother is thinking, for 2 seconds."
    assert rig.summary[-1] == line
    aside = rig.face.asides[0]
    # The sentence being spoken is not cut.
    assert len(rig.audio.played) == 1 and aside.played_at is None
    until(rig, lambda: aside.played_at is not None)
    # The aside plays in the gap; the next sentence waits for it.
    assert len(rig.audio.played) == 2
    assert list(rig.face.speech) == ["Anything else?"]
    assert rig.face.aside_seconds == pytest.approx(rig.audio.played[1][0].seconds)
    until(rig, lambda: len(rig.audio.played) == 3)
    assert aside.done and not rig.face.asides
    assert core.messages == messages
    rig.frames(SPOKEN)
    # Nothing of the aside joins the conversation, and the stage was not changed.
    assert core.stage == "listening"
    assert [message.role for message in core.messages] == ["user", "assistant"]
    assert all(line not in message.content for message in core.messages)
    assert spoken(rig).count(line) == 1


def test_an_aside_moves_the_core_agents_listen_deadline(tmp_path: Path) -> None:
    # Mother set to time out, so that she has a deadline to move.
    rig = Rig(tmp_path, SIDE_TASKS + '[[agents]]\nname = "mother"\nstays = false\n')
    core = rig.core_turn()
    until(rig, lambda: core.stage == "listening")
    listen = rig.face.config.server.core_listen_seconds
    began = rig.clock.now
    rig.feed(reflex("check progress", "progress", rig.next_stretch()))
    line = "Mother is listening, for 0 seconds, waiting on you."
    assert rig.summary[-1] == line
    # autobot was silent: it is spoken at once.
    assert len(rig.audio.played) == 3
    length = rig.audio.played[2][0].seconds
    assert rig.face.aside_seconds == pytest.approx(length)
    rig.frames(listen + 0.5)
    # Without the aside the core agent would have stopped listening by now.
    assert not core.done and core.stage == "listening"
    until(rig, lambda: core.done)
    assert rig.clock.now - began == pytest.approx(listen + length, abs=2 * FRAME)
    assert [message.role for message in core.messages] == ["user", "assistant"]


def test_check_progress_with_no_session(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.feed(reflex("check progress", "progress", rig.next_stretch()))
    assert rig.summary[-1] == NOTHING_RUNNING
    assert spoken(rig) == [NOTHING_RUNNING]
    assert not rig.model.running
    # autobot was silent: the answer's start is timed.
    assert rig.rows() == [("progress", ROW_RECOGNISED), ("progress", ROW_SPOKEN)]
    timing = rig.model.reflexes.timings[-1]
    assert timing.budget == 1.5 and not timing.over


def test_check_progress_at_the_agents_level(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.wake()
    rig.frames(1.0)
    router = rig.router
    position = router.position
    rig.feed(reflex("check progress", "progress", rig.next_stretch()))
    assert rig.summary[-1] == (
        "Autobot is listening for a command, for 1 second, waiting on you."
    )
    assert router.position == position and rig.model.running


def test_repeat_says_the_last_summary_again(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    core = rig.core_turn()
    until(rig, lambda: core.stage == "listening")
    messages = list(core.messages)
    rig.feed(reflex("repeat that", "repeat", rig.next_stretch()))
    assert rig.summary[-1] == ANSWER
    assert spoken(rig)[-1] == ANSWER
    assert core.messages == messages and core.stage == "listening"


def test_repeat_with_nothing_said_yet(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.feed(reflex("repeat that", "repeat", rig.next_stretch()))
    assert rig.summary[-1] == NOTHING_TO_REPEAT


def test_server_status_says_what_the_watcher_holds(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.feed(reflex("server status", "server", rig.next_stretch()))
    assert rig.summary[-1] == "server: up (stt, route, chat)"
    watch = rig.model.context.seams.watch
    assert isinstance(watch, FakeWatch)
    watch.set("down", "the server is away: timed out")
    rig.frames(SPOKEN)
    rig.feed(reflex("server status", "server", rig.next_stretch()))
    assert rig.summary[-1] == "server: down: the server is away: timed out"


def test_server_status_without_a_watcher(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.model.context.seams.watch = None
    rig.feed(reflex("server status", "server", rig.next_stretch()))
    assert rig.summary[-1] == SERVER_UNWATCHED


def test_a_cancel_drops_an_aside_not_yet_spoken(tmp_path: Path) -> None:
    rig = Rig(tmp_path, SIDE_TASKS)
    rig.core_turn()
    rig.feed(reflex("server status", "server", rig.next_stretch()))
    rig.feed(reflex("cancel", "cancel", rig.next_stretch()))
    rig.frames(SPOKEN)
    # The cut sentence, then the close tone, and no aside.
    assert len(rig.audio.played) == 2
    assert rig.audio.played[1][0].sample_rate == SAMPLE_RATE
    assert not rig.face.asides and not rig.face.aside_pending
    assert rig.face.aside_seconds == 0.0


def test_progress_lines() -> None:
    assert progress_line(None) == NOTHING_RUNNING
    assert progress_line(Progress("mother", "handoff", 1.2, "Gemini")) == (
        "Mother is handing off, for 1 second, waiting on Gemini."
    )
    assert progress_line(Progress("mother", "tools", 3.0, "a tool")) == (
        "Mother is running a tool, for 3 seconds, waiting on a tool."
    )
    assert progress_line(Progress("weather", "lookup", 0.4)) == (
        "The weather agent is at its lookup stage, for 0 seconds."
    )


# --- the session reflexes (TT-8, TT-12) ---------------------------------------------

# Mother's tones on, as they ship: the session reflexes are timed by them.
TONES_ON = """
[tones.mother]
volume = 0.3
"""
# The fake voice takes ten seconds over every line.
LINE = SPOKEN + 1.0


def composing_rig(tmp_path: Path) -> tuple[Rig, Core]:
    """Mother composing, entered by the reflex, her opening line said."""
    rig = Rig(tmp_path, TONES_ON)
    rig.wake()
    rig.feed(turn(SAID, rig.next_stretch()))
    core = rig.router.agent
    assert isinstance(core, Core)
    until(rig, lambda: core.stage == "listening")
    rig.feed(reflex("long question", "compose", rig.next_stretch()))
    assert core.stage == "composing"
    rig.frames(LINE)
    return rig, core


def said(rig: Rig, *stretches: str) -> None:
    for text in stretches:
        rig.feed(turn(text, rig.next_stretch()))
        rig.frames(0.5)


def tone_lines(rig: Rig) -> list[str]:
    return [line for line in rig.model.detail.lines if line.startswith("tone: ")]


def test_the_compose_reflex_changes_her_mode_and_is_timed(tmp_path: Path) -> None:
    rig, core = composing_rig(tmp_path)
    assert core.mode == "composing" and rig.model.state_name() == "composing"
    # The phrase was a reflex: it is no turn of the owner's.
    assert [m.content for m in core.messages if m.role == "user"] == [SAID]
    assert rig.rows() == [("compose", ROW_RECOGNISED), ("compose", ROW_CHANGED)]
    changed = rig.model.reflexes.timings[-1]
    assert changed.budget == 1.0 and not changed.over
    ready = {skill.key: skill.ready for skill in rig.model.skills()}
    assert ready["reflex:submit"] and ready["reflex:drop_last"]


def test_submit_sends_the_gathered_turn_and_is_timed_at_its_tone(
    tmp_path: Path,
) -> None:
    rig, core = composing_rig(tmp_path)
    said(rig, "buy milk", "and eggs")
    rig.model.reflexes.timings.clear()
    rig.feed(reflex("that's all", "submit", rig.next_stretch(), latency_ms=300))
    assert core.mode == "quick"
    assert [m.content for m in core.messages if m.role == "user"][-1] == (
        "buy milk and eggs"
    )
    rig.frames(0.5)
    assert rig.rows() == [("submit", ROW_RECOGNISED), ("submit", ROW_TAKEN)]
    taken = rig.model.reflexes.timings[-1]
    # From the reflex's last voiced frame to the start of the `taken` tone.
    assert taken.budget == 1.0 and 0.29 <= taken.seconds <= 0.6 and not taken.over
    assert tone_lines(rig)[-1] == "tone: taken"
    # EC-7: no heard tone answers a reflex that acted.
    assert "heard" not in rig.chimes()


def test_scratch_hold_and_read_back_go_to_her(tmp_path: Path) -> None:
    rig, core = composing_rig(tmp_path)
    said(rig, "buy milk", "and eggs", "and a pony")
    rig.model.reflexes.timings.clear()
    rig.feed(reflex("scratch that", "drop_last", rig.next_stretch()))
    rig.frames(0.5)
    assert core.stretches == 2 and tone_lines(rig)[-1] == "tone: caught (dropped)"
    rig.feed(reflex("hold on", "hold", rig.next_stretch()))
    rig.feed(reflex("read it back", "read_back", rig.next_stretch()))
    rig.frames(LINE)
    assert rig.summary[-1] == "buy milk and eggs"
    assert core.stage == "composing" and core.stretches == 2
    assert rig.rows() == [
        ("drop_last", ROW_RECOGNISED),
        ("drop_last", ROW_CHANGED),
        ("hold", ROW_RECOGNISED),
        ("hold", ROW_CHANGED),
        ("read_back", ROW_RECOGNISED),
        ("read_back", ROW_SPOKEN),
    ]


def test_a_late_session_reflex_is_marked_over_its_budget(tmp_path: Path) -> None:
    rig, _core = composing_rig(tmp_path)
    said(rig, "buy milk")
    rig.model.reflexes.timings.clear()
    rig.feed(reflex("that's all", "submit", rig.next_stretch(), latency_ms=1300))
    rig.frames(0.5)
    over = [timing.row for timing in rig.model.reflexes.timings if timing.over]
    assert over == [ROW_RECOGNISED, ROW_TAKEN]


@pytest.mark.parametrize(
    ("phrase", "action", "verb"),
    [
        ("that's all", "submit", "submit"),
        ("hold on", "hold", "hold"),
        ("scratch that", "drop_last", "scratch"),
        ("read it back", "read_back", "read back"),
    ],
)
def test_a_session_reflex_with_no_session_says_so_with_the_heard_tone(
    tmp_path: Path, phrase: str, action: str, verb: str
) -> None:
    rig = Rig(tmp_path, TONES_ON)
    rig.feed(reflex(phrase, action, rig.next_stretch()))
    assert rig.model.detail.lines[-1] == NOTHING_TO.format(verb=verb)
    assert rig.chimes() == ["heard"]
    assert not rig.model.running
    assert rig.rows() == [(action, ROW_RECOGNISED)]


@pytest.mark.parametrize(
    ("phrase", "action", "mode"),
    [("long question", "compose", "composing"), ("short question", "quick", "quick")],
)
def test_a_mode_reflex_with_no_session_sets_the_standing_mode(
    tmp_path: Path, phrase: str, action: str, mode: str
) -> None:
    # "autobot, long question" at the root: Mother's next turn starts
    # composing, and the heard tone says the setting changed.
    rig = Rig(tmp_path, TONES_ON)
    rig.model.context.listening_mode = "quick" if mode == "composing" else "composing"
    ready = {skill.key: skill.ready for skill in rig.model.skills()}
    assert ready["reflex:compose"] and ready["reflex:quick"]
    rig.feed(reflex(phrase, action, rig.next_stretch()))
    assert rig.model.context.listening_mode == mode
    assert rig.model.detail.lines[-1] == LISTENING_MODE.format(mode=mode)
    assert NOTHING_TO.format(verb=action) not in rig.model.detail.lines
    assert rig.chimes() == ["heard"]
    assert not rig.model.running
    assert rig.rows() == [(action, ROW_RECOGNISED), (action, ROW_CHANGED)]


def test_the_standing_mode_begins_as_the_configured_one(tmp_path: Path) -> None:
    rig = Rig(tmp_path, TONES_ON + '\n[timing]\nlistening_mode = "composing"\n')
    assert rig.model.context.listening_mode == "composing"


def test_the_quick_reflex_brings_her_back_from_composing(tmp_path: Path) -> None:
    rig, core = composing_rig(tmp_path)
    said(rig, "buy milk", "and eggs")
    rig.model.reflexes.timings.clear()
    rig.feed(reflex("short question", "quick", rig.next_stretch()))
    assert core.mode == "quick" and core.stage == "listening"
    assert rig.model.context.listening_mode == "quick"
    # What she gathered stays, and the next pause takes it.
    assert core.stretches == 2
    rig.frames(1.5)
    assert [m.content for m in core.messages if m.role == "user"][-1] == (
        "buy milk and eggs"
    )
    assert rig.rows()[:2] == [("quick", ROW_RECOGNISED), ("quick", ROW_CHANGED)]


def test_a_session_reflex_does_nothing_to_another_agent(tmp_path: Path) -> None:
    rig = Rig(tmp_path, TONES_ON)
    rig.wake()
    rig.feed(turn("echo", rig.next_stretch()))
    agent = rig.router.agent
    assert agent is not None and not isinstance(agent, Core)
    ready = {skill.key: skill.ready for skill in rig.model.skills()}
    # The mode reflexes always have the standing mode to set (TT-8).
    assert not ready["reflex:submit"] and ready["reflex:compose"]
    rig.feed(reflex("that's all", "submit", rig.next_stretch()))
    # Not hers to take: one line, and the heard tone, as for any reflex
    # that found nothing to act on.
    assert NOTHING_TO.format(verb="submit") in rig.model.detail.lines
    assert rig.chimes()[0] == "heard"
    assert rig.rows() == [("submit", ROW_RECOGNISED)]


def test_submit_in_quick_mode_with_nothing_gathered_is_nothing_to_submit(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, TONES_ON)
    rig.wake()
    rig.feed(turn(SAID, rig.next_stretch()))
    core = rig.router.agent
    assert isinstance(core, Core)
    until(rig, lambda: core.stage == "listening")
    rig.face.chimes.clear()
    rig.feed(reflex("that's all", "submit", rig.next_stretch()))
    assert rig.model.detail.lines[-1] == NOTHING_TO.format(verb="submit")
    assert rig.chimes() == ["heard"] and core.stage == "listening"


def test_the_measured_lines_carry_her_tones(tmp_path: Path) -> None:
    rig, _core = composing_rig(tmp_path)
    rig.face.speech_ended_at = rig.clock.now
    said(rig, "buy milk")
    measured = [
        line for line in rig.model.detail.lines if line.startswith(MEASURED_PREFIXES)
    ]
    assert "tone: caught (stretch 1)" in measured
    assert any(line.startswith("caught tone after ") for line in measured)


def test_progress_says_she_is_composing_and_how_much(tmp_path: Path) -> None:
    assert progress_line(Progress("mother", "composing", 12.2, "you", stretches=3)) == (
        "Mother is composing, 3 stretches, for 12 seconds, waiting on you."
    )
    assert progress_line(Progress("mother", "composing", 2.0, "you", stretches=1)) == (
        "Mother is composing, 1 stretch, for 2 seconds, waiting on you."
    )
