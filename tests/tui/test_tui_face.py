"""`autobot.tui.face`: the panels, what an experience drives, and the face's model."""

import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    VOICE_FIXTURE,
    FakeAudio,
    FakeRunner,
    FakeVoice,
    fixture_clip,
)

from autobot.audio_check import resolve_device
from autobot.config import Config, VoicesConfig, WordsConfig, parse_config
from autobot.tones import SAMPLE_RATE
from autobot.tui.face import (
    SKILL_CANCEL,
    SKILL_HOME,
    DetailPanel,
    Ears,
    FaceContext,
    FaceError,
    FaceModel,
    Skill,
    SummaryLine,
    SummaryPanel,
    Voice,
    prompt_text,
    reflex_skill,
)
from autobot.tui.face_reactions import ReactionSet, reaction_set
from autobot.tui.face_ticker import Cell
from autobot.tui.face_voice import VoiceError
from autobot.tui.runner import FunctionTask, listener_hold_argv

AT = "2026-11-27T05:30:00.000+00:00"
WIDTH = 40
# One frame of the interface, in seconds.
FRAME = 0.1


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeExperience:
    """An experience that says one line, runs for `seconds`, and ends."""

    def __init__(self, seconds: float = 3.0, reactions: ReactionSet | None = None):
        self.seconds = seconds
        self.reactions = reactions
        self.done = False
        self.started_at: float | None = None
        self.ticks = 0
        self.wake_on_start = ""

    def start(self, face: FaceContext) -> None:
        self.started_at = face.clock()
        self.wake_on_start = face.eyes.name
        face.summary.add("I heard you.")
        face.detail.append("started")

    def tick(self, face: FaceContext) -> None:
        self.ticks += 1
        assert self.started_at is not None
        # A frame's worth of float error is not a frame short.
        if face.clock() - self.started_at >= self.seconds - FRAME / 2:
            face.summary.add("Finished.")
            self.done = True


def config(text: str = CONFIG_TEXT) -> Config:
    return parse_config(tomllib.loads(text))


def transcript(text: str, stretch: int) -> dict[str, Any]:
    return {
        "event": "transcript",
        "phrase": "autobot",
        "kind": "text_match",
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


def heard(text: str, stretch: int) -> list[dict[str, Any]]:
    """What the listener publishes for a stretch that woke it."""
    return [transcript(text, stretch), score(stretch), wake()]


def popped(cells: list[Cell]) -> str:
    return "".join(cell.char for cell in cells if cell.wake)


class Rig:
    """`FaceModel` on fakes, with the experiences it made."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        hostname: str = "nuc",
        seconds: float = 3.0,
        reactions: ReactionSet | None = None,
    ) -> None:
        self.clock = FakeClock()
        self.audio = FakeAudio()
        self.runner = FakeRunner()
        self.voice = FakeVoice()
        self.made: list[FakeExperience] = []
        self.models_root = tmp_path / "models-root"

        def make() -> FakeExperience:
            experience = FakeExperience(seconds, reactions)
            self.made.append(experience)
            return experience

        self.model = FaceModel(
            config(),
            experience=make,
            audio=self.audio,
            runner=self.runner,
            render=self.voice,
            spawn=lambda function: FunctionTask(function, inline=True),
            repo=tmp_path,
            models_root=self.models_root,
            hostname=hostname,
            clock=self.clock,
        )

    def frames(self, seconds: float) -> None:
        """Run the face for `seconds` of frames."""
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.model.tick()


# --- the summary panel ----------------------------------------------------------


def test_the_summary_says_what_to_do_before_the_first_wake() -> None:
    panel = SummaryPanel("autobot")
    assert panel.texts == ['Say "autobot" to wake me.']
    assert prompt_text("hey there") == 'Say "hey there" to wake me.'


def test_the_summary_keeps_lines_newest_at_the_bottom() -> None:
    panel = SummaryPanel("autobot")
    panel.clear()
    assert panel.texts == []
    panel.add("I heard you.")
    panel.add("Recording: 5 s left")
    panel.update("Recording: 4 s left")
    panel.trouble("no output device")
    assert list(panel.lines) == [
        SummaryLine("I heard you."),
        SummaryLine("Recording: 4 s left"),
        SummaryLine("no output device", trouble=True),
    ]
    panel.clear()
    panel.update("only line")
    assert panel.texts == ["only line"]


# --- the detail panel -------------------------------------------------------------


def detail_with(count: int) -> DetailPanel:
    model = FaceModel(
        config(),
        experience=FakeExperience,
        audio=FakeAudio(),
        runner=FakeRunner(),
        render=FakeVoice(),
        spawn=lambda function: FunctionTask(function, inline=True),
        repo=Path("."),
        models_root=Path("."),
        hostname="nuc",
        clock=FakeClock(),
    )
    panel = model.detail
    for number in range(1, count + 1):
        panel.append(f"line {number}")
    return panel


def test_the_detail_panel_shows_its_newest_lines() -> None:
    panel = detail_with(10)
    assert panel.shown(3) == ["line 8", "line 9", "line 10"]
    panel.update("line ten")
    assert panel.shown(3)[-1] == "line ten"
    assert panel.shown(0) == []
    panel.clear()
    assert panel.shown(3) == []
    panel.update("first")
    assert panel.shown(3) == ["first"]


def test_the_detail_panel_scrolls_with_the_live_monitors_keys() -> None:
    panel = detail_with(20)
    assert panel.shown(5)[-1] == "line 20"
    panel.up()
    assert panel.shown(5)[-1] == "line 19"
    panel.page_up()
    assert panel.shown(5)[-1] == "line 14"
    panel.page_down()
    panel.down()
    assert panel.shown(5)[-1] == "line 20"
    panel.down()
    assert panel.scroll == 0
    # Never further back than the first line.
    for _ in range(10):
        panel.page_up()
    assert panel.shown(5) == [f"line {n}" for n in range(1, 6)]
    panel.end()
    assert panel.shown(5)[-1] == "line 20"


def test_a_detail_panel_scrolled_back_stays_on_the_lines_it_shows() -> None:
    panel = detail_with(20)
    panel.shown(5)
    panel.up()
    before = panel.shown(5)
    panel.append("line 21")
    panel.append("line 22")
    assert panel.shown(5) == before
    panel.end()
    assert panel.shown(5)[-1] == "line 22"


# --- one experience at a time ----------------------------------------------------


def test_two_wakes_a_second_apart_start_one_experience(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(heard("hey autobot", 1))
    rig.frames(1.0)
    rig.model.feed(heard("autobot again", 2))
    rig.frames(1.0)
    assert len(rig.made) == 1
    assert rig.model.experience is rig.made[0]
    # The second wake reached the experience nowhere: it was not started again.
    assert rig.made[0].started_at == 100.0
    assert rig.made[0].ticks == 20
    # Both wakes popped on the ticker, once the second has scrolled in.
    rig.frames(1.5)
    cells = rig.model.ticker.view(WIDTH)
    text = "".join(cell.char for cell in cells)
    assert "hey autobot" in text
    assert "autobot again" in text
    assert popped(cells) == "autobotautobot"


def test_every_wake_plays_the_wake_reaction_at_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert rig.model.eyes.name == "idle"
    rig.model.feed(heard("hey autobot", 1))
    # Already playing when the experience started.
    assert rig.made[0].wake_on_start == "wake"
    rig.frames(2.0)
    assert rig.model.eyes.name == "idle"
    rig.model.feed(heard("autobot", 2))
    assert rig.model.eyes.name == "wake"
    assert len(rig.made) == 1


def test_the_summary_is_cleared_at_each_sessions_wake(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert rig.model.summary.texts == ['Say "autobot" to wake me.']
    rig.model.feed(heard("hey autobot", 1))
    assert rig.model.summary.texts == ["I heard you."]
    rig.frames(3.0)
    # The run is over; its messages stay to be read.
    assert not rig.model.running
    assert rig.model.summary.texts == ["I heard you.", "Finished."]
    assert rig.model.detail.shown(5) == ["started"]
    rig.model.feed(heard("autobot", 2))
    assert len(rig.made) == 2
    assert rig.model.summary.texts == ["I heard you."]
    assert rig.model.detail.shown(5) == ["started"]


def test_an_experiences_own_reactions_are_played(tmp_path: Path) -> None:
    own = reaction_set({"wake": {"poses": [{"pupil": "up left", "hold": 400}]}})
    rig = Rig(tmp_path, reactions=own)
    rig.model.feed(heard("hey autobot", 1))
    assert rig.model.context.reactions is own
    rig.model.tick()
    assert (rig.model.pose().across, rig.model.pose().level) == ("left", "up")
    # A name the set leaves out is the built-in reaction.
    rig.model.context.react("done")
    assert rig.model.eyes.name == "done"
    rig.frames(3.0)
    assert rig.model.context.reactions is None


def test_a_disconnected_stream_puts_the_ticker_down(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed([], connected=False)
    assert rig.model.ticker.down
    rig.model.feed(heard("hey autobot", 1))
    assert not rig.model.ticker.down
    assert len(rig.made) == 1


# --- what an experience drives -----------------------------------------------------


def test_say_shows_the_line_and_queues_the_same_text_to_be_spoken(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    face = rig.model.context
    face.summary.clear()
    face.say("Hey, I'm going to record your voice. Go ahead.")
    assert face.summary.texts == ["Hey, I'm going to record your voice. Go ahead."]
    assert list(face.speech) == ["Hey, I'm going to record your voice. Go ahead."]
    assert rig.voice.calls == [
        (
            "Hey, I'm going to record your voice. Go ahead.",
            "en_US-joe-medium",
            rig.models_root,
        )
    ]
    clip = face.voice.clip("Hey, I'm going to record your voice. Go ahead.")
    assert clip is not None
    assert clip.seconds == fixture_clip(VOICE_FIXTURE).seconds


def test_a_line_is_rendered_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    voice = rig.model.voice
    voice.prepare("Go ahead.")
    voice.prepare("Go ahead.")
    assert len(rig.voice.calls) == 1
    assert voice.clip("never asked") is None
    assert voice.error("never asked") == ""


def test_a_voice_that_fails_gives_its_one_line(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.voice.error = VoiceError("piper voice file is missing: x.onnx")
    rig.model.voice.prepare("Go ahead.")
    assert rig.model.voice.clip("Go ahead.") is None
    assert rig.model.voice.error("Go ahead.") == "piper voice file is missing: x.onnx"


def test_a_hold_runs_control_hold_and_mutes_the_ticker(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    face = rig.model.context
    task = face.hold(2.5)
    assert rig.runner.calls == [listener_hold_argv(2.5)]
    assert task.poll() is not None
    assert rig.model.ticker.muted
    rig.model.feed([transcript("what autobot says", 1), score(1)])
    assert "what autobot says" not in rig.model.ticker.text
    face.release()
    assert not rig.model.ticker.muted


def test_playing_a_clip_moves_the_mouth_on_the_output_device(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    face = rig.model.context
    clip = fixture_clip(VOICE_FIXTURE)
    face.play(clip)
    index = resolve_device("pipewire", "output", rig.audio.query_devices())
    assert rig.audio.played == [(clip, index)]
    assert face.playing
    rig.clock.now += 0.5
    assert rig.model.mouth.level() > 0
    face.stop()
    assert rig.audio.stops == 1
    assert not face.playing
    assert rig.model.mouth.level() == 0.0


def test_an_output_device_that_does_not_resolve_is_a_face_error(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.audio.devices = []
    with pytest.raises(FaceError, match="output"):
        rig.model.context.play(fixture_clip(VOICE_FIXTURE))
    assert rig.audio.played == []
    assert not rig.model.context.playing


def test_off_the_nuc_the_face_gives_the_usual_line(tmp_path: Path) -> None:
    assert Rig(tmp_path).model.context.refusal("the echo") == ""
    face = Rig(tmp_path, hostname="laptop").model.context
    assert not face.on_nuc
    assert face.refusal("the echo") == (
        "the echo runs on the NUC only; this host is laptop"
    )


def test_the_microphone_feeds_the_capture_the_experience_records_with(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    assert rig.model.open()
    rig.audio.feed(8000)
    assert rig.model.mic.state == "live"
    assert rig.model.context.capture is rig.model.mic.capture
    assert rig.model.context.capture.level().peak == 8000


def test_closing_the_face_drops_the_experience_and_stops_its_sound(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    assert rig.model.open()
    rig.model.feed(heard("hey autobot", 1))
    face = rig.model.context
    face.capture.start_recording(5.0)
    face.play(fixture_clip(VOICE_FIXTURE))
    face.hold(1.0)
    rig.model.close()
    assert rig.model.experience is None
    assert not face.capture.recording
    # The recording that was stopped is dropped, not kept for later.
    assert face.capture.take_clip() is None
    assert rig.audio.stops == 1
    assert rig.audio.streams[0].closed
    assert not face.playing
    assert not rig.model.ticker.muted


# --- reflexes, the speech gate and the hush (edge control plane spec EC-7 to EC-10) -----


class Unfinished(FunctionTask):
    """A render that never ends."""

    def __init__(self, function: Any) -> None:
        self.value = None
        self._result = None
        self._abandoned = False


def reflex(stretch: int, phrase: str = "cancel", action: str = "cancel") -> Any:
    return {
        "event": "reflex",
        "stretch": stretch,
        "phrase": phrase,
        "action": action,
        "latency_ms": 300,
        "at": AT,
    }


def test_a_render_still_under_way_is_discarded(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    voice = Voice(rig.voice, Unfinished, VoicesConfig(), tmp_path)
    voice.prepare("Go ahead.")
    voice.discard_pending()
    assert voice.clip("Go ahead.") is None and voice.error("Go ahead.") == ""
    # Asked for again, it is rendered anew; a finished render is kept.
    rig.model.voice.prepare("Kept.")
    rig.model.voice.discard_pending()
    assert rig.model.voice.clip("Kept.") is not None


def test_the_voice_renders_a_line_scrubbed_and_keys_it_by_the_line_shown(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    face = rig.model.context
    face.say("Say autobot cancel to stop.")
    assert rig.voice.calls[-1][0] == "Say cancel to stop."
    assert face.summary.texts[-1] == "Say autobot cancel to stop."
    assert list(face.speech) == ["Say autobot cancel to stop."]
    assert face.voice.clip("Say autobot cancel to stop.") is not None
    # A wake phrase with no reflex phrase after it is said as it is.
    face.say("I am autobot.")
    assert rig.voice.calls[-1][0] == "I am autobot."


def test_a_reflex_is_taken_first_and_while_the_face_holds_the_listener(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(heard("hey autobot", 1))
    assert rig.model.running
    rig.model.context.hold(2.0)
    rig.model.feed([reflex(2)])
    # It acts at once: nothing is asked, and the session ends with the close tone.
    last = rig.model.reflexes.last
    assert last is not None and last.action == "cancel"
    assert not rig.model.running
    assert [chime.verb for chime in rig.model.context.chimes] == ["close"]
    assert not any("Cancel everything?" in call[0] for call in rig.voice.calls)


def test_a_line_waits_while_a_tone_is_pending(tmp_path: Path) -> None:
    from autobot.agents.speech import Speaker

    rig = Rig(tmp_path)
    face = rig.model.context
    face.chime("heard")
    speaker = Speaker("Go ahead.")
    speaker.start(face)
    speaker.tick(face)
    # The tone comes first: the line is rendered and waits.
    assert not speaker.done and list(face.speech) == ["Go ahead."]
    rig.frames(2.0)
    assert not face.chimes and len(rig.audio.played) == 1
    assert rig.audio.played[0][0].sample_rate == SAMPLE_RATE
    speaker.tick(face)
    assert rig.runner.calls[-1] == listener_hold_argv(
        fixture_clip(VOICE_FIXTURE).seconds
    )
    assert face.playing and not face.speech


def test_a_hush_ends_a_line_unsaid_and_without_an_error(tmp_path: Path) -> None:
    from autobot.agents.speech import Speaker

    rig = Rig(tmp_path)
    face = rig.model.context
    speaker = Speaker("Go ahead.")
    speaker.start(face)
    assert face.playing and rig.model.ticker.muted
    # A line rendered and waiting behind a tone, neither yet played.
    face.chime("heard")
    waiting = Speaker("Then this.")
    waiting.start(face)
    face.hush()
    assert not face.playing and not rig.model.ticker.muted and not face.speech
    assert not face.chimes
    speaker.tick(face)
    waiting.tick(face)
    assert speaker.done and waiting.done
    assert speaker.error == waiting.error == ""
    assert len(rig.audio.played) == 1
    # A line started after the hush is spoken.
    after = Speaker("After.")
    after.start(face)
    assert face.playing and len(rig.audio.played) == 2


# --- the skills (FS-16) ----------------------------------------------------------


class SkillsOff(FakeExperience):
    """An experience that switches skills off while it runs."""

    def __init__(self, disabled: frozenset[str], seconds: float = 3.0) -> None:
        super().__init__(seconds)
        self.disabled_skills = disabled


def test_the_skills_are_the_reflexes_in_order_then_cancel_then_go_back(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    skills = rig.model.skills()
    assert [skill.key for skill in skills] == [
        "reflex:cancel",
        "reflex:progress",
        "reflex:quiet",
        "reflex:repeat",
        "reflex:server",
        "reflex:submit",
        "reflex:hold",
        "reflex:drop_last",
        "reflex:read_back",
        "reflex:compose",
        "reflex:quick",
        SKILL_CANCEL,
        SKILL_HOME,
    ]
    assert [skill.label for skill in skills] == [
        "cancel",
        "check progress",
        "stop talking",
        "repeat that",
        "server status",
        "that's all",
        "hold on",
        "scratch that",
        "read it back",
        "long question",
        "short question",
        "cancel",
        "go back / go home",
    ]
    assert all(skill.kind == "reflex" for skill in skills[:-2])
    cancel, home = skills[-2:]
    assert (cancel.kind, cancel.action) == ("cancel", "cancel")
    assert (home.kind, home.action) == ("home", "home")
    assert not any(skill.disabled or skill.heard for skill in skills)
    assert reflex_skill("quiet") == "reflex:quiet"


def test_a_skill_that_would_do_nothing_now_is_not_ready(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    ready = {skill.key: skill.ready for skill in rig.model.skills()}
    # No session: nothing to cancel, go back from, ask about or quieten;
    # nothing said yet to repeat, and no server watched.
    assert ready == {
        "reflex:cancel": False,
        "reflex:progress": False,
        "reflex:quiet": False,
        "reflex:repeat": False,
        "reflex:server": False,
        # The session reflexes act on Mother's session and on no other (TT-8);
        # the two mode reflexes always have the standing mode to set.
        "reflex:submit": False,
        "reflex:hold": False,
        "reflex:drop_last": False,
        "reflex:read_back": False,
        "reflex:compose": True,
        "reflex:quick": True,
        SKILL_CANCEL: False,
        SKILL_HOME: False,
    }
    rig.model.feed(heard("hey autobot", 1))
    assert rig.model.running
    ready = {skill.key: skill.ready for skill in rig.model.skills()}
    assert ready["reflex:cancel"] and ready[SKILL_CANCEL] and ready[SKILL_HOME]
    # A session with no agent running yet is not Mother's.
    assert not ready["reflex:submit"] and ready["reflex:compose"]
    # Not ready is not switched off: said aloud, the skill is still heard.
    assert not any(skill.disabled for skill in rig.model.skills())


def test_the_cancel_skill_is_labelled_with_the_global_action_keywords(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    face = rig.model.context
    face.config = replace(face.config, words=WordsConfig(actions=("cancel", "stop it")))
    assert rig.model.skills()[-2] == Skill(
        key=SKILL_CANCEL,
        kind="cancel",
        label="cancel / stop it",
        action="cancel",
        ready=False,
    )
    # With no keyword configured, Cancel is still listed; and Go back too.
    face.config = replace(face.config, words=WordsConfig(actions=(), home=()))
    assert [skill.label for skill in rig.model.skills()[-2:]] == ["cancel", "go back"]


def test_a_skill_switched_off_is_disabled_until_the_session_ends(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(heard("hey autobot", 1))
    face = rig.model.context
    face.disable_skill("reflex:quiet")
    assert face.skill_disabled("reflex:quiet")
    assert [skill.key for skill in rig.model.skills() if skill.disabled] == [
        "reflex:quiet"
    ]
    face.enable_skill("reflex:quiet")
    assert not any(skill.disabled for skill in rig.model.skills())
    face.disable_skill("reflex:quiet")
    rig.model.end_session()
    assert not face.skill_disabled("reflex:quiet")
    assert not any(skill.disabled for skill in rig.model.skills())
    # A session that ends by itself, and the face's close, clear it too.
    rig.model.feed(heard("hey autobot", 2))
    face.disable_skill(SKILL_CANCEL)
    rig.frames(3.0)
    assert not rig.model.running and not face.skill_disabled(SKILL_CANCEL)
    face.disable_skill(SKILL_CANCEL)
    rig.model.close()
    assert not face.skill_disabled(SKILL_CANCEL)


def test_an_experiences_disabled_skills_last_while_it_runs(tmp_path: Path) -> None:
    clock = FakeClock()
    made: list[SkillsOff] = []

    def make() -> SkillsOff:
        made.append(SkillsOff(frozenset({SKILL_CANCEL})))
        return made[-1]

    model = FaceModel(
        config(),
        experience=make,
        audio=FakeAudio(),
        runner=FakeRunner(),
        render=FakeVoice(),
        spawn=lambda function: FunctionTask(function, inline=True),
        repo=tmp_path,
        models_root=tmp_path,
        hostname="nuc",
        clock=clock,
    )
    assert not model.skills()[-1].disabled
    model.feed(heard("hey autobot", 1))
    assert [skill.key for skill in model.skills() if skill.disabled] == [SKILL_CANCEL]
    # Only the face's own set is what `skill_disabled` reads.
    assert not model.context.skill_disabled(SKILL_CANCEL)
    for _ in range(round(3.0 / FRAME)):
        clock.now += FRAME
        model.tick()
    assert made[0].done and not model.running
    assert not any(skill.disabled for skill in model.skills())


def test_the_reflex_heard_is_the_heard_skill_while_its_status_shows(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(heard("hey autobot", 1))
    rig.model.feed([reflex(2, "stop talking", "quiet")])
    assert rig.model.reflex_status()
    assert [skill.key for skill in rig.model.skills() if skill.heard] == [
        "reflex:quiet"
    ]
    # Unanswered, the confirmation closes; the status goes a while after.
    rig.frames(40.0)
    assert rig.model.reflex_status() == []
    assert not any(skill.heard for skill in rig.model.skills())


# --- the control plane's ears -----------------------------------------------------


def reflex_transcript(text: str, stretch: int) -> dict[str, Any]:
    """The reflex listener's transcript of a stretch: heard over speech too."""
    return {**transcript(text, stretch), "kind": "reflex"}


def test_the_ears_are_on_in_a_session_and_off_while_autobot_speaks(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    # No session: the wake phrase begins one, so there is no reason to give.
    assert rig.model.ears() == Ears(session=False, on=False)
    rig.model.feed(heard("hey autobot", 1))
    assert rig.model.ears() == Ears(session=True, on=True)
    assert all(skill.spoken and not skill.why for skill in rig.model.skills())
    rig.model.context.hold(2.0)
    ears = rig.model.ears()
    assert ears.session and not ears.on
    assert ears.why == (
        "Not hearing commands while autobot speaks. "
        'Say "autobot, go back" or "autobot, cancel".'
    )
    skills = {skill.key: skill for skill in rig.model.skills()}
    # Cancel and Go back said alone are not heard; a tap on them still works.
    for key in (SKILL_CANCEL, SKILL_HOME):
        assert not skills[key].spoken and skills[key].why == ears.why
        assert skills[key].ready
    # A reflex is heard over speech: it stays as it was.
    assert skills["reflex:cancel"].spoken
    assert rig.model.current()["ears"] == {
        "active": True,
        "on": False,
        "why": ears.why,
    }
    rig.model.context.release()
    assert rig.model.ears().on


def test_cancel_is_not_heard_while_the_running_agent_does_not_listen(
    tmp_path: Path,
) -> None:
    from autobot.agents.tree import LEVEL_AGENTS
    from autobot.tui.tree_game import PHASE_RUNNING, Position

    rig = Rig(tmp_path)
    face = rig.model.context
    face.config = replace(
        face.config,
        agents=tuple(
            replace(agent, listening=False) if agent.name == "echo" else agent
            for agent in face.config.agents
        ),
    )
    rig.model.feed(heard("hey autobot", 1))
    rig.made[-1].position = Position(LEVEL_AGENTS, "echo", PHASE_RUNNING)  # type: ignore[attr-defined]
    skills = {skill.key: skill for skill in rig.model.skills()}
    assert not skills[SKILL_CANCEL].spoken
    assert "echo agent does not listen" in skills[SKILL_CANCEL].why
    # A home word is always heard while the ears are on.
    assert skills[SKILL_HOME].spoken


def test_autobot_go_back_over_speech_goes_home_at_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path, seconds=60.0)
    rig.model.feed(heard("hey autobot", 1))
    experience = rig.made[-1]
    rig.model.context.hold(5.0)
    assert rig.model.running and not rig.model.ears().on
    # The wake detector does not hear it, but the reflex listener does.
    rig.model.feed([reflex_transcript("Autobot, go back.", 2)])
    assert not rig.model.running and rig.model.at_home
    assert not rig.model.ticker.muted
    assert experience.ticks == 0
    assert rig.model.summary.texts == [prompt_text("autobot")]


def test_autobot_go_back_begins_no_session_of_its_own(tmp_path: Path) -> None:
    rig = Rig(tmp_path, seconds=60.0)
    rig.model.feed(heard("hey autobot", 1))
    # Heard with the face listening: the reflex listener's transcript, then
    # the detector's own and its wake.
    rig.model.feed(
        [reflex_transcript("autobot go back", 2), *heard("autobot go back", 2)]
    )
    assert not rig.model.running and rig.model.at_home
    assert len(rig.made) == 1
    # Said at home it does nothing, and no session begins.
    rig.model.feed(
        [reflex_transcript("autobot go back", 3), *heard("autobot go back", 3)]
    )
    assert not rig.model.running and len(rig.made) == 1


def test_a_home_word_alone_over_speech_is_not_heard(tmp_path: Path) -> None:
    rig = Rig(tmp_path, seconds=60.0)
    rig.model.feed(heard("hey autobot", 1))
    rig.model.context.hold(5.0)
    rig.model.feed([reflex_transcript("go back", 2)])
    assert rig.model.running


def test_the_voice_never_says_autobot_go_back(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.context.say("Say autobot, go back to go home.")
    assert rig.voice.calls[-1][0] == "Say, go back to go home."


# --- when the owner stopped speaking (MO-12) -------------------------------------


def test_the_speech_ended_exactly_its_latency_before_the_turn_arrived(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, seconds=60.0)
    assert rig.model.context.speech_ended_at is None
    rig.model.feed(heard("hey autobot", 1))
    rig.frames(1.0)
    rig.clock.now = 50.0
    turn = {
        "event": "turn",
        "stretch": 2,
        "text": "why is the sky blue",
        "transcriber": "local:tiny.en",
        "latency_ms": 640,
        "at": AT,
    }
    rig.model.feed([turn])
    face = rig.model.context
    assert list(face.heard)[-1] == "why is the sky blue"
    assert face.speech_ended_at == 50.0 - 0.640
    # A line that carries no latency ended when it arrived.
    rig.clock.now = 60.0
    later = {key: value for key, value in turn.items() if key != "latency_ms"}
    rig.model.feed([{**later, "stretch": 3, "text": "and at night"}])
    assert face.speech_ended_at == 60.0


def test_the_words_after_the_wake_ended_their_transcripts_latency_ago(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, seconds=60.0)
    rig.clock.now = 20.0
    said = {**transcript("autobot why is the sky blue", 1), "latency_ms": 900}
    rig.model.feed([said, score(1), wake()])
    face = rig.model.context
    assert list(face.heard) == ["why is the sky blue"]
    assert face.speech_ended_at == 20.0 - 0.900


# --- streamed playback on the face (MV-12, EC-13) ------------------------------------------


def test_a_stream_plays_on_the_output_device_and_counts_as_speaking(
    tmp_path: Path,
) -> None:
    import numpy as np

    from autobot.tui.audio import StreamBuffer

    rig = Rig(tmp_path)
    face = rig.model.context
    buffer = StreamBuffer(24000)
    face.play_stream(buffer)
    # The same device as a clip's, so the echo canceller has it as its reference.
    ((streamed, index),) = rig.audio.streamed
    assert streamed is buffer and index == face.output_device()
    assert rig.audio.played == []
    assert face.playing
    buffer.append(np.full(24000, 6000, dtype=np.int16))
    assert rig.model.mouth.level() == 6000.0
    # `stop` covers the stream: the device is stopped and the mouth is flat.
    stops = rig.audio.stops
    face.stop()
    assert rig.audio.stops == stops + 1 and not face.playing
    # `hush` covers it too.
    face.play_stream(StreamBuffer(24000))
    face.hush()
    assert not face.playing and rig.model.mouth.level() == 0.0
