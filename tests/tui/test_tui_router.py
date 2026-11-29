"""`autobot.tui.router`: the wake wakes autobot, and a command routes to an agent."""

import dataclasses
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from tui_fakes import CONFIG_TEXT, FakeAudio, FakeRunner, FakeVoice

from agents.agent_fakes import FakeEmbedder
from autobot.agents.base import Launch
from autobot.agents.registry import AGENTS
from autobot.config import SessionConfig, parse_config
from autobot.server.watch import DEGRADED as SERVER_DEGRADED
from autobot.server.watch import DOWN as SERVER_DOWN
from autobot.tui.echo import Echo
from autobot.tui.face import (
    ENDED_LINGER_SECONDS,
    SKILL_CANCEL,
    Experience,
    FaceContext,
    FaceModel,
    Seams,
)
from autobot.tui.face_reactions import ReactionSet, reaction_set
from autobot.tui.router import (
    CANCELLED,
    DID_NOT_CATCH,
    KEEP_FAILED,
    KEEP_SECONDS,
    LISTENING,
    NO_ANSWER,
    NO_MATCH,
    NO_RULES,
    NOT_CONFIRMED,
    NOTHING_HEARD,
    ROUTED,
    ROUTED_MOTHER,
    TO_CORE,
    WAITING,
    Router,
)
from autobot.tui.runner import (
    CommandResult,
    FunctionTask,
    listener_session_close_argv,
    listener_session_keep_argv,
)
from autobot.tui.tree_game import Position
from server.server_fakes import FakeTransport, FakeWatch, client_on

AT = "2026-11-27T07:00:00.000+00:00"
FRAME = 0.1
# The session's timings when the file has no `[session]` table (EC-9).
IDLE_SECONDS = SessionConfig().idle_seconds
CONFIRM_SECONDS = SessionConfig().confirm_seconds
# The one rule most tests route by: "echo" runs the echo.
ECHO_ONLY = """
[[routes]]
command = "echo"
agent = "echo"
"""
ROUTES = """
[[routes]]
command = "make a list"
agent = "echo"

[[routes]]
command = "echo"
agent = "echo"
"""


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeAgent:
    """An agent's experience that says one line and ends after `frames` frames."""

    def __init__(self, reactions: ReactionSet | None = None, frames: int = 3):
        self.reactions = reactions
        self.frames = frames
        self.done = False
        self.started = False
        self.ticks = 0

    def start(self, face: FaceContext) -> None:
        self.started = True
        face.summary.add("agent started")

    def tick(self, face: FaceContext) -> None:
        self.ticks += 1
        if self.ticks >= self.frames:
            face.summary.add("agent finished")
            self.done = True


class FakeAgentDef:
    """An agent, in the registry's shape, whose experience is a test's fake."""

    def __init__(self, name: str, make: Callable[[], Experience]) -> None:
        self.name = name
        self.about = "a test's agent"
        self.uses_model = False
        self.sends_requests = False
        self.settings: tuple[str, ...] = ()
        self._make = make
        self.launches: list[Launch] = []

    def make(self, launch: Launch) -> Experience:
        self.launches.append(launch)
        return self._make()


def transcript(text: str, stretch: int) -> dict[str, Any]:
    return {
        "event": "transcript",
        "phrase": "autobot",
        "kind": "text_match",
        "text": text,
        "stretch": stretch,
        "at": AT,
    }


def turn(text: str, stretch: int, transcriber: str = "local:tiny.en") -> dict[str, Any]:
    """What the listener publishes for a stretch said in its session."""
    return {
        "event": "turn",
        "stretch": stretch,
        "text": text,
        "transcriber": transcriber,
        "at": AT,
    }


def score(stretch: int, kind: str = "text_match") -> dict[str, Any]:
    return {
        "event": "score",
        "phrase": "autobot",
        "kind": kind,
        "score": 1.0,
        "stretch": stretch,
        "at": AT,
    }


def wake(kind: str = "text_match") -> dict[str, Any]:
    return {
        "event": "wake",
        "phrase": "autobot",
        "target": "ack",
        "kind": kind,
        "score": 1.0,
        "at": AT,
    }


def woke(text: str, stretch: int) -> list[dict[str, Any]]:
    """What the listener publishes for a stretch that woke it."""
    return [transcript(text, stretch), score(stretch), wake()]


class Rig:
    """`FaceModel` running the router on fakes, with the agents it started."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        config_text: str = CONFIG_TEXT + ECHO_ONLY,
        reactions: ReactionSet | None = None,
        seams: Seams | None = None,
        agents: Sequence[str] = (),
    ) -> None:
        self.clock = FakeClock()
        self.agents: list[FakeAgent] = []
        self.routers: list[Router] = []
        self.voice = FakeVoice()

        def agent() -> FakeAgent:
            made = FakeAgent(reactions)
            self.agents.append(made)
            return made

        self.echo = FakeAgentDef("echo", agent)
        # The other agents a test routes to, each a fake of its own.
        self.defs = {name: FakeAgentDef(name, agent) for name in agents}

        def router() -> Router:
            made = Router({"echo": self.echo, **self.defs})
            self.routers.append(made)
            return made

        self.model = FaceModel(
            parse_config(tomllib.loads(config_text)),
            experience=router,
            audio=FakeAudio(),
            runner=FakeRunner(),
            render=self.voice,
            spawn=lambda function: FunctionTask(function, inline=True),
            repo=tmp_path,
            models_root=tmp_path,
            hostname="nuc",
            clock=self.clock,
            seams=seams,
        )

    @property
    def router(self) -> Router:
        return self.routers[-1]

    @property
    def summary(self) -> list[str]:
        return self.model.summary.texts

    @property
    def detail(self) -> list[str]:
        return list(self.model.detail.lines)

    def frames(self, seconds: float) -> None:
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.model.tick()


def test_the_echo_agent_runs_the_echo(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    launch = Launch(rig.model.context.config.agent("echo"), "", "echo", command="echo")
    assert isinstance(AGENTS["echo"].make(launch), Echo)


def test_the_agent_is_launched_with_its_definition_and_the_transcript(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.model.feed([turn("please echo that", 2)])
    rig.model.tick()
    assert rig.echo.launches == [
        Launch(
            rig.model.context.config.agent("echo"),
            "",
            "please echo that",
            command="echo",
        )
    ]


def test_a_wake_alone_listens_for_a_command_and_starts_no_agent(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    assert rig.model.eyes.name == "listening"
    rig.frames(2.0)
    assert rig.model.running
    assert rig.agents == []
    assert rig.summary == [LISTENING.format(commands='"echo"')]
    assert rig.detail == [WAITING.format(seconds=IDLE_SECONDS)]


def test_a_command_among_other_words_starts_its_agent(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.frames(1.0)
    rig.model.feed([turn("Could you echo my voice?", 2)])
    rig.model.tick()
    assert len(rig.agents) == 1 and rig.agents[0].started
    assert rig.router.match is not None
    assert rig.router.match.number == 1
    assert ROUTED.format(agent="echo") in rig.summary
    assert rig.detail[-1] == (
        'cascade tier 1: rule 1: "echo" -> echo agent, heard "Could you echo my voice?"'
    )
    # The router passes the frames to the agent; the session ends with it.
    rig.frames(1.0)
    assert rig.summary[-1] == "agent finished"
    assert not rig.model.running


def test_a_command_in_the_waking_transcript_routes_at_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("Hey autobot, echo this.", 1))
    assert len(rig.agents) == 1 and rig.agents[0].started
    assert rig.detail[-1] == (
        'cascade tier 1: rule 1: "echo" -> echo agent, heard "echo this."'
    )


def test_only_the_words_after_the_wake_phrase_count(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("echo, autobot", 1))
    rig.frames(0.5)
    assert rig.agents == []


def test_what_was_said_before_the_wake_does_not_count(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed([transcript("echo echo", 1), score(1)])
    rig.model.feed(woke("hey autobot", 2))
    rig.frames(0.5)
    assert rig.agents == []


def test_words_no_rule_matches_are_a_detail_line(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.model.feed([turn("what time is it", 2)])
    rig.model.tick()
    assert rig.detail[-1] == NO_MATCH.format(text="what time is it")
    assert rig.model.running and rig.agents == []
    # autobot says, in his own voice, that he did not catch it (MO-7).
    assert rig.summary[-1] == DID_NOT_CATCH
    rig.frames(4.0)
    # It keeps listening: a later command still routes.
    rig.model.feed([turn("echo", 3)])
    rig.model.tick()
    assert len(rig.agents) == 1


def test_the_first_rule_that_matches_wins(tmp_path: Path) -> None:
    rig = Rig(tmp_path, config_text=CONFIG_TEXT + ROUTES)
    rig.model.feed(woke("hey autobot", 1))
    assert rig.summary == [LISTENING.format(commands='"make a list" or "echo"')]
    rig.model.feed([turn("echo it and make a list", 2)])
    rig.model.tick()
    assert rig.router.match is not None
    assert rig.router.match.number == 1


def test_no_command_in_time_ends_the_session(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.frames(IDLE_SECONDS - 1.0)
    assert rig.model.running
    rig.frames(1.5)
    assert not rig.model.running
    assert rig.summary[-1] == NOTHING_HEARD
    assert rig.model.eyes.name == "done"
    # A command now is too late: it needs a new wake.
    rig.model.feed([turn("echo", 2)])
    rig.frames(0.5)
    assert rig.agents == []
    rig.model.feed(woke("autobot echo", 3))
    assert len(rig.agents) == 1


def test_a_second_wake_while_listening_can_carry_the_command(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.frames(1.0)
    rig.model.feed(woke("autobot echo", 2))
    rig.model.tick()
    assert len(rig.routers) == 1
    assert len(rig.agents) == 1


def test_nothing_is_heard_while_the_face_holds_the_listener(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.model.ticker.muted = True
    rig.model.feed([turn("echo", 2)])
    rig.model.tick()
    assert rig.agents == []
    assert list(rig.model.context.heard) == []


def test_the_agents_own_reactions_play_once_it_runs(tmp_path: Path) -> None:
    own = reaction_set({"wake": {"poses": [{"pupil": "up left", "hold": 400}]}})
    rig = Rig(tmp_path, reactions=own)
    rig.model.feed(woke("hey autobot", 1))
    assert rig.model.context.reactions is None
    rig.model.feed([turn("echo", 2)])
    rig.model.tick()
    assert rig.router.reactions is own
    assert rig.model.context.reactions is own


def test_under_an_openwakeword_phrase_a_command_still_routes(tmp_path: Path) -> None:
    # The wake word alone wakes; the command is the listener's next turn (WW-4).
    text = CONFIG_TEXT.replace(
        'kind = "text_match"\nmodel = ""',
        'kind = "openwakeword"\nmodel = "models/wakeword/autobot.onnx"',
    )
    assert 'kind = "openwakeword"' in text
    rig = Rig(tmp_path, config_text=text + ECHO_ONLY)
    rig.model.feed([score(1, "openwakeword"), wake("openwakeword")])
    assert rig.model.running
    rig.frames(0.5)
    rig.model.feed([turn("autobot, echo that", 2, "server:large-v3-turbo")])
    rig.model.tick()
    assert rig.echo.launches == [
        Launch(
            rig.model.context.config.agent("echo"),
            "",
            "autobot, echo that",
            command="echo",
        )
    ]


def test_a_detector_transcript_after_the_wake_is_not_a_command(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    rig.model.feed([transcript("echo", 2), score(2)])
    rig.model.tick()
    assert rig.agents == []
    assert list(rig.model.context.heard) == []


def test_the_router_keeps_the_listeners_session_and_closes_it_at_the_end(
    tmp_path: Path,
) -> None:
    watch = FakeWatch()
    rig = Rig(tmp_path, seams=Seams(watch=watch))
    runner = rig.model.context.runner
    assert isinstance(runner, FakeRunner)
    rig.model.feed(woke("hey autobot", 1))
    assert runner.sessions == []
    # The first frame renews it, saying `stt` is ready.
    rig.frames(FRAME)
    assert runner.sessions == [listener_session_keep_argv(True)]
    # At once when the watcher's word on `stt` changes.
    watch.set(SERVER_DEGRADED, stt="the model is loading")
    rig.frames(FRAME)
    assert runner.sessions[-1] == listener_session_keep_argv(False)
    assert len(runner.sessions) == 2
    # The session ends with nothing heard: the listener is told to close it, once.
    rig.frames(IDLE_SECONDS)
    assert not rig.model.running
    assert runner.sessions[-1] == listener_session_close_argv()
    assert runner.sessions.count(listener_session_close_argv()) == 1
    # None of these are among the commands a screen ran.
    assert runner.calls == []


def test_the_router_renews_the_listeners_session_while_its_agent_runs(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    slow = SlowAgent()
    rig.echo = FakeAgentDef("echo", lambda: slow)
    runner = rig.model.context.runner
    assert isinstance(runner, FakeRunner)
    rig.model.feed(woke("hey autobot, echo", 1))
    assert slow.started
    rig.frames(KEEP_SECONDS * 3 + 0.5)
    # The first frame, then every ten seconds; no server, so `stt` is off.
    assert runner.sessions == [listener_session_keep_argv(False)] * 4
    assert rig.model.running


def test_a_session_keep_that_fails_is_one_detail_line(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    runner = rig.model.context.runner
    assert isinstance(runner, FakeRunner)
    runner.session = CommandResult(1, "the listener is not running\n")
    rig.model.feed(woke("hey autobot", 1))
    # Up to the end of the idle wait: once the session has ended, its screen
    # goes home and the detail with it.
    rig.frames(IDLE_SECONDS - FRAME)
    failed = KEEP_FAILED.format(reason="the listener is not running")
    assert rig.detail.count(failed) == 1


def test_a_rule_for_an_agent_not_built_is_trouble(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    router = Router({})
    face = rig.model.context
    face.heard.append("echo")
    router.start(face)
    assert router.done
    assert face.summary.lines[-1].text == "the echo agent is not built"
    assert face.summary.lines[-1].trouble


def test_no_rules_is_trouble(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    router = Router()
    face = rig.model.context
    face.config = dataclasses.replace(face.config, routes=())
    router.start(face)
    assert router.done
    assert face.summary.lines[-1].text == NO_RULES


# --- the session: levels, keywords, confirmations, listening --------------------

SESSION_ROUTES = """
[[routes]]
command = "weather"
agent = "weather"

[[routes]]
command = "forecast"
agent = "weather"
mode = "forecast"

[[routes]]
command = "time"
agent = "time"
"""
QUESTION = "Shall I look that up?"
# Long enough for the fake voice's clip to be spoken: nothing is heard over it.
ASKED = 5.0
CONFIRM_ENTRY = f"""
[[agents]]
name = "weather"
confirm_entry = true
confirm_entry_question = "{QUESTION}"
"""
NOT_LISTENING = """
[[agents]]
name = "weather"
listening = false
"""


class SlowAgent(FakeAgent):
    """A fake agent that runs for a while and notes a `cancel`."""

    def __init__(self) -> None:
        super().__init__(frames=10_000)
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class SessionRig:
    """The router on fakes with a fake `weather` and `time` agent, both slow by default."""

    def __init__(self, tmp_path: Path, extra: str = "", *, slow: bool = True) -> None:
        self.clock = FakeClock()
        self.agents: list[FakeAgent] = []
        self.routers: list[Router] = []
        self.voice = FakeVoice()

        def agent() -> FakeAgent:
            made = SlowAgent() if slow else FakeAgent()
            self.agents.append(made)
            return made

        self.defs = {name: FakeAgentDef(name, agent) for name in ("weather", "time")}

        def router() -> Router:
            made = Router(self.defs)
            self.routers.append(made)
            return made

        self.model = FaceModel(
            parse_config(tomllib.loads(CONFIG_TEXT + SESSION_ROUTES + extra)),
            experience=router,
            audio=FakeAudio(),
            runner=FakeRunner(),
            render=self.voice,
            spawn=lambda function: FunctionTask(function, inline=True),
            repo=tmp_path,
            models_root=tmp_path,
            hostname="nuc",
            clock=self.clock,
        )
        self.stretch = 0

    @property
    def router(self) -> Router:
        return self.routers[-1]

    @property
    def summary(self) -> list[str]:
        return self.model.summary.texts

    @property
    def detail(self) -> list[str]:
        return list(self.model.detail.lines)

    @property
    def place(self) -> tuple[str, str, str]:
        position = self.model.position
        return (position.level, position.node, position.phase)

    def wake(self, text: str = "hey autobot") -> None:
        self.stretch += 1
        self.model.feed(woke(text, self.stretch))

    def say(self, text: str) -> None:
        self.stretch += 1
        self.model.feed([turn(text, self.stretch)])
        self.frames(FRAME)

    def frames(self, seconds: float) -> None:
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.model.tick()

    def spoken(self) -> list[str]:
        return [text for text, _, _ in self.voice.calls]


def test_cancel_at_the_agents_level_ends_the_session(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    assert rig.place == ("agents", "", "wake")
    rig.say("please cancel that")
    assert rig.summary[-1] == CANCELLED
    assert rig.detail[-1] == 'heard "please cancel that": the keyword cancel'
    assert not rig.model.running
    assert rig.agents == []
    assert rig.place == ("root", "", "listening")
    assert rig.routers[0].position.phase == "done"


def test_cancel_disabled_at_the_agents_level_does_not_end_the_session(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.model.context.disable_skill(SKILL_CANCEL)
    rig.say("cancel")
    # The keyword is not tried: the words go on to the rules, which match none.
    assert rig.model.running
    assert CANCELLED not in rig.summary
    assert rig.detail[-1] == 'heard "cancel": no rule matched'
    assert rig.place == ("agents", "", "wake")
    # "I didn't catch that." is said, and then the face hears again.
    rig.frames(4.0)
    # Enabled again, the keyword ends the session.
    rig.model.context.enable_skill(SKILL_CANCEL)
    rig.say("cancel")
    assert rig.summary[-1] == CANCELLED and not rig.model.running


def test_cancel_disabled_while_an_agent_listens_does_not_end_it(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.say("weather")
    agent = rig.agents[0]
    rig.model.context.disable_skill(SKILL_CANCEL)
    rig.say("okay, cancel")
    assert isinstance(agent, SlowAgent) and not agent.cancelled
    assert rig.router.agent is agent
    assert CANCELLED not in rig.summary


def test_a_word_that_only_starts_like_cancel_is_not_the_keyword(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.say("no cancellation please")
    assert rig.model.running
    assert CANCELLED not in rig.summary


def test_cancel_during_an_agent_ends_it_and_listens_again(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.say("weather")
    agent = rig.agents[0]
    assert isinstance(agent, SlowAgent) and agent.started
    assert rig.place == ("agents", "weather", "running")
    rig.frames(1.0)
    rig.say("okay, cancel")
    assert agent.cancelled
    assert rig.router.agent is None
    assert rig.place == ("agents", "", "wake")
    listening = LISTENING.format(commands='"weather", "forecast" or "time"')
    assert rig.summary[-2:] == [CANCELLED, listening]
    assert rig.summary.count(listening) == 2
    ticks = agent.ticks
    rig.frames(0.5)
    # The cancelled agent gets no more frames.
    assert agent.ticks == ticks
    # A command still routes, with its idle wait started again.
    rig.frames(IDLE_SECONDS - 1.0)
    rig.say("what time is it")
    assert len(rig.agents) == 2
    assert rig.place == ("agents", "time", "running")
    assert rig.model.running


def test_an_agent_without_cancel_is_dropped_all_the_same(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    plain = FakeAgent(frames=10_000)
    rig.defs["time"] = FakeAgentDef("time", lambda: plain)
    rig.wake()
    rig.say("time")
    rig.say("cancel")
    assert rig.router.agent is None
    assert rig.summary[-2] == CANCELLED


def test_an_agent_that_is_not_listening_does_not_hear_cancel(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path, NOT_LISTENING)
    rig.wake()
    rig.say("weather")
    agent = rig.agents[0]
    rig.say("cancel")
    rig.frames(1.0)
    assert isinstance(agent, SlowAgent) and not agent.cancelled
    assert rig.router.agent is agent
    assert CANCELLED not in rig.summary
    # What was heard was dropped unread.
    assert not rig.model.context.heard
    # The setting is the agent's own: the time agent still listens.
    assert rig.model.context.config.agent("time").listening


def test_a_confirmation_on_the_way_in_starts_the_agent_only_on_yes(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path, CONFIRM_ENTRY)
    rig.wake()
    rig.say("weather")
    # The question is asked at the node, and the agent has not started.
    assert rig.place == ("agents", "weather", "confirming")
    assert rig.spoken() == [QUESTION]
    assert QUESTION in rig.summary
    assert rig.agents == []
    rig.frames(ASKED)
    rig.say("you betcha")
    assert len(rig.agents) == 1 and rig.agents[0].started
    assert rig.place == ("agents", "weather", "running")
    assert rig.summary[-2] == ROUTED.format(agent="weather")
    # It was asked once.
    assert rig.spoken() == [QUESTION]


def test_a_no_returns_to_the_agents_level(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path, CONFIRM_ENTRY)
    rig.wake()
    rig.say("weather")
    rig.frames(ASKED)
    rig.say("nope")
    assert rig.agents == []
    assert rig.place == ("agents", "", "wake")
    assert rig.summary[-2] == NOT_CONFIRMED.format(agent="weather")
    assert rig.summary[-1].startswith("Listening for a command")
    # The time agent asks nothing: it starts at once.
    rig.say("time")
    assert len(rig.agents) == 1
    assert rig.place == ("agents", "time", "running")


def test_the_confirmation_window_without_an_answer_returns_to_the_agents_level(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path, CONFIRM_ENTRY)
    rig.wake()
    rig.say("weather")
    rig.frames(ASKED)
    rig.say("hmm, let me think")
    assert rig.place == ("agents", "weather", "confirming")
    rig.frames(CONFIRM_SECONDS + 3.0)
    assert rig.agents == []
    assert rig.place == ("agents", "", "wake")
    assert NO_ANSWER.format(agent="weather") in rig.summary
    assert rig.model.running
    # And the idle wait again with no command ends the session.
    for _ in range(round((IDLE_SECONDS + 0.5) / FRAME)):
        if not rig.model.running:
            break
        rig.frames(FRAME)
    assert not rig.model.running
    assert rig.summary[-1] == NOTHING_HEARD


def test_cancel_answers_a_confirmation_no(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path, CONFIRM_ENTRY)
    rig.wake()
    rig.say("weather")
    rig.frames(ASKED)
    rig.say("cancel")
    assert rig.agents == []
    assert rig.place == ("agents", "", "wake")
    assert rig.model.running


def test_the_position_follows_one_session_from_the_root_and_back(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path, slow=False)
    seen = [rig.place]
    rig.wake()
    seen.append(rig.place)
    rig.say("give me the forecast")
    seen.append(rig.place)
    rig.frames(1.0)
    seen.append(rig.place)
    assert seen == [
        ("root", "", "listening"),
        ("agents", "", "wake"),
        ("agents", "weather", "running"),
        ("root", "", "listening"),
    ]
    # The router's own last position is the root, done.
    assert rig.routers[0].position == Position("root", "", "done")
    # The mode of the rule reached the agent.
    launch = rig.defs["weather"].launches[0]
    assert launch.mode == "forecast"
    assert launch.transcript == "give me the forecast"
    assert 'rule 2: "forecast" -> weather agent (forecast)' in rig.detail[1]


def test_an_agent_asking_before_its_request_is_heard_though_not_listening(
    tmp_path: Path,
) -> None:
    class Asks(FakeAgent):
        def __init__(self) -> None:
            super().__init__(frames=10_000)
            self.outcome: str | None = None
            self.confirmation: Any = None

        def start(self, face: FaceContext) -> None:
            self.started = True
            self.confirmation = face.confirm("This may cost money. Go on?")

        def tick(self, face: FaceContext) -> None:
            if self.confirmation.done:
                self.outcome = self.confirmation.outcome
                self.done = True
            else:
                self.confirmation.tick(face)

    rig = SessionRig(tmp_path, NOT_LISTENING)
    asks = Asks()
    rig.defs["weather"] = FakeAgentDef("weather", lambda: asks)
    rig.wake()
    rig.say("weather")
    rig.frames(ASKED)
    assert rig.model.context.confirming
    rig.say("sure")
    rig.frames(0.5)
    assert asks.outcome == "yes"
    assert not rig.model.running


# --- the routing cascade (IS-17) ------------------------------------------------

OUTSIDE = "what's it like outside"


def cascade_rig(
    tmp_path: Path,
    *,
    embedder: FakeEmbedder | None = None,
    watch: FakeWatch | None = None,
    route: dict[str, Any] | None = None,
    agents: Sequence[str] = ("weather", "mother"),
) -> tuple[Rig, FakeTransport]:
    """The router on the default rules, with a fake embedder and a fake server."""
    transport = FakeTransport()
    if route is not None:
        transport.answers["/v1/route"] = (200, route)
    seams = Seams(
        embedder=embedder,
        watch=watch or FakeWatch(),
        server=client_on(tmp_path, transport),
    )
    rig = Rig(tmp_path, config_text=CONFIG_TEXT, seams=seams, agents=agents)
    rig.model.feed(woke("hey autobot", 1))
    rig.frames(0.5)
    return rig, transport


def say(rig: Rig, text: str, stretch: int = 2) -> None:
    rig.model.feed([turn(text, stretch)])
    rig.model.tick()


def test_a_sentence_with_no_keyword_routes_to_weather_by_tier_2(
    tmp_path: Path,
) -> None:
    embedder = FakeEmbedder({OUTSIDE: ("weather", 0.81)})
    rig, transport = cascade_rig(tmp_path, embedder=embedder)
    say(rig, OUTSIDE)
    assert rig.defs["weather"].launches == [
        Launch(rig.model.context.config.agent("weather"), "", OUTSIDE)
    ]
    assert rig.detail[-1] == f'cascade tier 2: 0.81 -> weather agent, heard "{OUTSIDE}"'
    assert ROUTED.format(agent="weather") in rig.summary
    position = rig.model.position
    assert (position.node, position.tier) == ("weather", 2)
    # No keyword rule matched, and the server was not needed.
    assert rig.router.match is None and transport.sent == []


def test_a_keyword_still_routes_as_tier_1_and_marks_the_position(
    tmp_path: Path,
) -> None:
    embedder = FakeEmbedder()
    rig, transport = cascade_rig(tmp_path, embedder=embedder)
    say(rig, "what's the weather")
    assert rig.model.position.tier == 1
    assert rig.router.match is not None and rig.router.match.route.agent == "weather"
    assert embedder.calls == [] and transport.sent == []


def test_tier_3_fills_the_agents_parameters_for_its_launch(tmp_path: Path) -> None:
    extra = """
[[agents]]
name = "weather"

[[agents.parameters]]
name = "day"
values = ["today", "tomorrow"]
"""
    transport = FakeTransport()
    transport.answers["/v1/route"] = (
        200,
        {
            "agent": "weather",
            "mode": "forecast",
            "confidence": 0.9,
            "parameters": {"day": "tomorrow"},
        },
    )
    seams = Seams(
        embedder=FakeEmbedder(),
        watch=FakeWatch(),
        server=client_on(tmp_path, transport),
    )
    rig = Rig(
        tmp_path, config_text=CONFIG_TEXT + extra, seams=seams, agents=("weather",)
    )
    rig.model.feed(woke("hey autobot", 1))
    say(rig, "will I need an umbrella tomorrow")
    (launch,) = rig.defs["weather"].launches
    assert (launch.mode, launch.parameters) == ("forecast", {"day": "tomorrow"})
    assert rig.detail[-1] == (
        "cascade tier 3: 0.90 -> weather agent (forecast) [day=tomorrow], "
        'heard "will I need an umbrella tomorrow"'
    )
    assert rig.model.position.tier == 3


def test_an_agent_the_config_does_not_have_is_refused_and_core_takes_it(
    tmp_path: Path,
) -> None:
    answer = {"agent": "lights", "mode": "", "confidence": 0.99, "parameters": {}}
    rig, transport = cascade_rig(tmp_path, embedder=FakeEmbedder(), route=answer)
    say(rig, "turn the lights on")
    assert transport.paths() == ["/v1/route"]
    assert "cascade tier 3: lights refused: lights is not an agent" in rig.detail
    assert rig.defs["weather"].launches == []
    (launch,) = rig.defs["mother"].launches
    assert (launch.definition.name, launch.transcript) == (
        "mother",
        "turn the lights on",
    )
    assert rig.detail[-1] == (
        'no cascade tier matched -> Mother, heard "turn the lights on"'
    )
    assert ROUTED_MOTHER in rig.summary
    # No tier chose the core agent: his edge carries no tier.
    assert (rig.model.position.node, rig.model.position.tier) == ("mother", 0)


def test_with_the_server_down_the_same_words_are_not_caught(tmp_path: Path) -> None:
    rig, transport = cascade_rig(
        tmp_path, embedder=FakeEmbedder(), watch=FakeWatch(SERVER_DOWN)
    )
    say(rig, "turn the lights on")
    assert rig.summary[-1] == DID_NOT_CATCH == "I didn't catch that."
    assert NO_MATCH.format(text="turn the lights on") in rig.detail
    assert transport.sent == []
    assert rig.defs["mother"].launches == [] and rig.defs["weather"].launches == []
    # It is spoken as `reflex`, autobot's own voice: no model is involved (MO-7).
    rig.frames(4.0)
    assert (DID_NOT_CATCH, "en_US-joe-medium") in [
        (text, voice) for text, voice, _root in rig.voice.calls
    ]
    # The router keeps listening: a command still routes.
    say(rig, "weather", 3)
    assert len(rig.defs["weather"].launches) == 1


def test_core_is_not_asked_while_chat_is_not_ready(tmp_path: Path) -> None:
    watch = FakeWatch(SERVER_DEGRADED, chat="the runtime does not have the model")
    answer = {"agent": "none", "mode": "", "confidence": 0.9, "parameters": {}}
    rig, transport = cascade_rig(
        tmp_path, embedder=FakeEmbedder(), watch=watch, route=answer
    )
    say(rig, "tell me a joke")
    # Routing was ready and was asked; chat was not, so core was not started.
    assert transport.paths() == ["/v1/route"]
    assert "cascade tier 3: no agent fits" in rig.detail
    assert rig.summary[-1] == DID_NOT_CATCH
    assert rig.defs["mother"].launches == []


def test_with_no_embedder_and_no_server_nothing_is_spawned(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.model.feed(woke("hey autobot", 1))
    say(rig, "nothing like a command")
    assert rig.summary[-1] == DID_NOT_CATCH
    assert rig.detail[-1] == NO_MATCH.format(text="nothing like a command")


class Pending(FunctionTask):
    """A task whose function runs only when the test says so."""

    def __init__(self, function: Callable[[], object]) -> None:
        self.value = None
        self._result = None
        self._abandoned = False
        self.function = function

    def finish(self) -> None:
        self._run(self.function)


def test_the_router_waits_for_a_decision_that_is_still_being_made(
    tmp_path: Path,
) -> None:
    tasks: list[Pending] = []

    embedder = FakeEmbedder({OUTSIDE: ("weather", 0.81)})
    rig, _transport = cascade_rig(tmp_path, embedder=embedder)

    def spawn(function: Callable[[], object]) -> FunctionTask:
        tasks.append(Pending(function))
        return tasks[-1]

    rig.model.context.spawn = spawn
    say(rig, OUTSIDE)
    assert len(tasks) == 1 and rig.defs["weather"].launches == []
    # What is heard meanwhile waits its turn, and the session does not time out.
    rig.model.feed([turn("echo", 3)])
    rig.frames(IDLE_SECONDS + 1.0)
    assert not rig.router.done and len(tasks) == 1
    tasks[0].finish()
    rig.model.tick()
    assert len(rig.defs["weather"].launches) == 1
    assert rig.model.position.tier == 2


# --- asking for Mother by name (MO-14, MO-15) ------------------------------------


def test_the_mother_command_reaches_her_at_cascade_tier_1_with_the_whole_utterance(
    tmp_path: Path,
) -> None:
    embedder = FakeEmbedder()
    rig, transport = cascade_rig(tmp_path, embedder=embedder)
    say(rig, "ask mother why the sky is blue")
    mother = rig.model.context.config.agent("mother")
    assert rig.defs["mother"].launches == [
        Launch(mother, "", "ask mother why the sky is blue", command="mother")
    ]
    decision = rig.router.decision
    assert decision is not None and (decision.agent, decision.tier) == ("mother", 1)
    # Cascade tiers 2 and 3 were never asked.
    assert embedder.calls == [] and transport.sent == []
    assert (
        'cascade tier 1: rule 1: "mother" -> Mother, heard "ask mother why the sky is blue"'
        in rig.detail
    )
    assert ROUTED_MOTHER in rig.summary
    assert rig.router.position.tier == 1


def test_with_the_server_away_the_mother_command_still_starts_her(
    tmp_path: Path,
) -> None:
    rig, transport = cascade_rig(
        tmp_path, embedder=FakeEmbedder(), watch=FakeWatch(SERVER_DOWN)
    )
    say(rig, "mother")
    # A route launch is not gated on the server's chat: her chain decides (MO-15).
    (launch,) = rig.defs["mother"].launches
    assert (launch.transcript, launch.command) == ("mother", "mother")
    assert DID_NOT_CATCH not in rig.summary and transport.sent == []


def test_a_fall_through_reaches_her_without_a_command(tmp_path: Path) -> None:
    rig, _transport = cascade_rig(tmp_path, embedder=FakeEmbedder())
    say(rig, "turn the lights on")
    (launch,) = rig.defs["mother"].launches
    assert (launch.transcript, launch.command) == ("turn the lights on", "")
    assert TO_CORE == "no cascade tier matched -> Mother"
    assert f'{TO_CORE}, heard "turn the lights on"' in rig.detail


# --- going home ------------------------------------------------------------------


def test_a_home_word_said_alone_ends_the_session_and_goes_home_at_once(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.say("time")
    assert rig.place == ("agents", "time", "running")
    # Heard while the agent runs, whatever its own state: it is dropped.
    rig.say("Go back.")
    agent = rig.agents[-1]
    assert isinstance(agent, SlowAgent) and agent.cancelled
    assert not rig.model.running and rig.model.at_home
    assert rig.place[0] == "root"
    assert rig.summary == ['Say "autobot" to wake me.']
    assert rig.detail == []


def test_a_home_word_inside_a_sentence_is_not_one(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.say("go back to the weather")
    # Routed as any sentence is: the weather rule matched.
    assert rig.place == ("agents", "weather", "running")
    assert rig.model.running


def test_an_agents_answer_stays_for_its_linger_then_goes_home(tmp_path: Path) -> None:
    linger = '[[agents]]\nname = "time"\nlinger_seconds = 1.5\n'
    rig = SessionRig(tmp_path, linger, slow=False)
    rig.wake()
    rig.say("time")
    rig.frames(FRAME * 3)
    assert not rig.model.running
    assert rig.summary[-1] == "agent finished" and not rig.model.at_home
    rig.frames(1.2)
    assert not rig.model.at_home
    rig.frames(0.5)
    assert rig.model.at_home and rig.summary == ['Say "autobot" to wake me.']


def test_a_session_that_ends_with_nothing_heard_goes_home_after_a_while(
    tmp_path: Path,
) -> None:
    rig = SessionRig(tmp_path)
    rig.wake()
    rig.frames(IDLE_SECONDS + FRAME)
    assert not rig.model.running and rig.summary[-1] == NOTHING_HEARD
    rig.frames(ENDED_LINGER_SECONDS + FRAME)
    assert rig.model.at_home
