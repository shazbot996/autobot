"""The router: the session the face runs on a wake, from the wake to its end. No drawing.

The wake phrase only wakes autobot. The router then walks the agent tree
(AG-2) with what the owner says, and publishes where the session stands as
a `Position` each frame, which the game screen follows (AG-3):

1. **The agents' level.** The summary says which commands autobot knows,
   and the eyes play *listening*. The words said after the wake phrase in
   the transcript that woke the listener count, so "autobot, echo" routes
   at once; otherwise each turn the listener publishes is tried in order
   (`FaceContext.heard`). A global action keyword is tried before the
   rules (AG-14): `cancel` here ends the session, since one level up is the
   root. While the Cancel skill is disabled (FS-16) no keyword is tried, at
   this level or while an agent listens, and the transcript goes on to the
   rules. Then the routing cascade decides (IS-17, `autobot.cascade`): the
   keyword rules at once, in the frame; when none matches, the semantic
   match on the NUC and then the inference server's model, on a worker
   thread, while the router waits for their answer and hears nothing else.
   What no tier is admitted for goes to the core agent, autobot himself,
   when the server's chat is ready; otherwise the summary says "I didn't
   catch that." and the router keeps listening.
2. **Command.** The decision is named in the detail panel with the tier
   that made it and its mode, and the session stands on the agent's node.
   Nothing is asked first: the face plays the `heard` tone
   (`FaceContext.chime`) and the agent starts at once. Mother gets no tone:
   her own voice is the signal (MO-10), and a tone would delay it.
3. **Running.** The agent is handed a `Launch` (its definition, the
   decision's mode, the transcript and the parameters a tier filled) and
   makes its experience, which gets every frame
   from then on, with its reactions. While the agent's `listening` is on,
   each transcript is first tried for a global action keyword: `cancel`
   ends the experience and returns to the agents' level. While it is off
   (AG-15), what is heard is dropped unread.
4. **Done.** The agent's experience ends: the session returns to the root
   and ends. Its answer stays on the screen for the definition's
   `linger_seconds` (`linger_seconds` here, which the face reads), and the
   screen then goes home to the map.
5. **Nothing heard.** When no command came within `[session] idle_seconds`,
   the summary says so and the session ends. The wait is measured on the
   session's clock (`FaceContext.session_clock`) (edge control plane spec
   EC-9).
6. **Going home.** A home word (`[words] home`, "go back") said alone, at
   any step and whatever the agent's `listening`, ends the session at
   once: the agent's work is dropped, the sound is cut, the requests in
   flight are closed, and the screen goes home with no linger. It is
   tried before the global action keywords: `cancel` goes back one level,
   a home word all the way.

**The listener's session.** The listener opens a session on its own wake
and publishes what is said in it as `turn` events, whatever the wake
phrase's kind (WW-4, edge control plane spec EC-14). The router keeps that
session open while its own lasts: it sends `control session keep` on its
first frame, every `KEEP_SECONDS` after, and at once when the watcher's word
on the server's `stt` job changes, saying whether it is ready. It sends
`control session close` when its session ends, so that nothing more is sent.
A keep that fails is one detail line, once.

**Reflexes.** The face handles a reflex before the router hears anything
(edge control plane spec EC-7, `autobot.tui.reflex_actions`). The `cancel`
reflex calls `cancel`: the agent's work is dropped and the session ends at
the root from whatever level it stood at, where the spoken keyword `cancel`
goes back one level only (AG-14). The `quiet` reflex calls `quiet`: the
running agent drops what it still has to say, and the session goes on.
The `progress` reflex reads `progress`, a `Progress` snapshot that changes
nothing (EC-12): the agent running, its stage (the agent's own `stage`, or
the router's phase before one runs), how long it has been at it, and what
it waits on.

Its only sounds are the `heard` tone when it hands a command on, and "I
didn't catch that." in the face's local voice: the listener's open tone is
the reply to the wake, and the face plays the close tone when the session
ends. What it reads is the listener's text: a turn transcribed by the
inference server on the house LAN or by the NUC's own `tiny.en` (`CN-1`).
Only that text, never audio, is what tier 3 sends to the server.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from autobot.agents.base import Agent, Launch
from autobot.agents.personas import SPEAKER_DID_NOT_CATCH, speaker_persona
from autobot.agents.registry import AGENTS
from autobot.agents.speech import Speaker
from autobot.agents.tree import LEVEL_AGENTS, LEVEL_ROOT
from autobot.agents.words import action_keyword, home_word
from autobot.cascade import (
    TIER_KEYWORD,
    Decision,
    Notes,
    ServerRoute,
    ServerRouter,
    decide_fast,
    decide_slow,
)
from autobot.config import AGENT_MOTHER
from autobot.routing import Match, commands_text
from autobot.tones import VERB_HEARD
from autobot.tui.face import (
    ENDED_LINGER_SECONDS,
    SKILL_CANCEL,
    Experience,
    FaceContext,
)
from autobot.tui.face_reactions import ReactionSet
from autobot.tui.runner import FunctionTask, Task
from autobot.tui.tree_game import (
    PHASE_COMMAND,
    PHASE_DONE,
    PHASE_RUNNING,
    PHASE_WAKE,
    Position,
)

LISTENING = "Listening for a command: say {commands}."
WAITING = "waiting up to {seconds:g} s for a command"
NO_MATCH = 'heard "{text}": no rule matched'
ROUTED = "Routing to the {agent} agent."
# Mother is named, as on every surface (MO-1). Shown, never spoken (MO-10).
ROUTED_MOTHER = "Routing to Mother."
NOTHING_HEARD = "No command heard. Say the wake phrase to try again."
NO_RULES = "no routing rules are configured: add a [[routes]] entry"
CANCELLED = "Cancelled."
# How often the router renews the listener's session: well inside its
# 30-second lease (`autobot.listener.session.LEASE_SECONDS`).
KEEP_SECONDS = 10.0
# The detail line of a session keep the listener did not take.
KEEP_FAILED = "the listener's session was not renewed: {reason}"
KEYWORD = 'heard "{text}": the keyword {keyword}'
HOME_HEARD = 'heard "{text}": the home word {word}'
GOING_HOME = "Going home."
# What the summary says when no tier is admitted and the core agent cannot
# take the request (IS-17).
DID_NOT_CATCH = "I didn't catch that."
# The detail line of a request handed to the core agent, Mother (MO-4).
TO_CORE = "no cascade tier matched -> Mother"
# The detail line of a decision that could not be made.
NOT_DECIDED = "the cascade failed: {reason}"

# The stages a `Progress` names before an agent runs, and while one runs
# without a stage of its own.
STAGE_LISTENING = "listening"
STAGE_THINKING = "thinking"
STAGE_RUNNING = "running"
# What a stage waits on, as `check progress` says it (EC-12).
WAITING_OWNER = "you"
WAITING_HOME = "the home model"
WAITING_GEMINI = "Gemini"
WAITING_TOOL = "a tool"


@dataclass(frozen=True)
class Progress:
    """Where a session stands, for `check progress` (EC-12): read, never changed."""

    # The agent running; empty before one runs.
    agent: str
    # `listening`, `thinking`, `tools`, `handoff`, or the
    # agent's own stage.
    stage: str
    # How long the session has been at that stage, in seconds.
    seconds: float
    # What it waits on: `you`, the home model, Gemini, a tool; empty for nothing.
    waiting_on: str = ""
    # The stretches Mother has gathered into the turn she is composing (TT-9).
    stretches: int = 0


def _keyword(text: str, face: FaceContext) -> str | None:
    """The global action keyword `text` says; None while the Cancel skill is off (FS-16)."""
    if face.skill_disabled(SKILL_CANCEL):
        return None
    return action_keyword(text, face.config)


class Router:
    """Walk the agent tree with what is said after the wake, then run the agent."""

    def __init__(self, agents: Mapping[str, Agent] | None = None) -> None:
        self._agents = AGENTS if agents is None else agents
        self._since = 0.0
        # When the words being decided were taken, on the face's clock.
        self._heard_at = 0.0
        self._done = False
        # Where the session stands on the tree: the game screen follows it.
        self.position = Position(LEVEL_AGENTS, "", PHASE_WAKE)
        # The cascade's decision, and the agent's experience it started.
        self.decision: Decision | None = None
        self.agent: Experience | None = None
        # Tiers 2 and 3 at work on a transcript, off the frame: the task,
        # the transcript and the notes it leaves.
        self._deciding: tuple[FunctionTask, str, Notes] | None = None
        # autobot's own line being said: "I didn't catch that." (MO-7).
        self._saying: Speaker | None = None
        # The listener's session: when it was last renewed and with which
        # word on `stt`, the last keep sent, whether one failed, and whether
        # the close has been sent.
        self._kept_at: float | None = None
        self._kept_stt = False
        self._keeping: Task | None = None
        self._keep_failed = False
        self._closed = False
        # The agent and the stage last seen, and when the session came to it.
        self._stage: tuple[str, str] | None = None
        self._stage_since = 0.0
        # How long the screen stays once the session has ended, before it
        # goes home: the agent's own linger once one has finished.
        self._linger = ENDED_LINGER_SECONDS

    @property
    def linger_seconds(self) -> float:
        """How long the ended session's screen stays before it goes home, in seconds."""
        return self._linger

    @property
    def reactions(self) -> ReactionSet | None:
        """The agent's own set once it runs; the built-in set before."""
        return self.agent.reactions if self.agent is not None else None

    @property
    def done(self) -> bool:
        return self._done

    @property
    def match(self) -> Match | None:
        """The keyword rule that matched, when tier 1 decided; None otherwise."""
        decision = self.decision
        if decision is None or decision.route is None or decision.tier != 1:
            return None
        return Match(decision.route, decision.number, decision.transcript)

    def start(self, face: FaceContext) -> None:
        config = face.config
        if not config.routes:
            self._end(face, NO_RULES, trouble=True)
            return
        self._agents_level(face)
        face.detail.append(WAITING.format(seconds=config.session.idle_seconds))
        self._listen(face)
        self._note_stage(face)

    def cancel(self) -> None:
        """The `cancel` reflex (EC-10): the agent's work is dropped and the session ends.

        The running agent's own `cancel()` drops what it holds, a decision
        still being made is not waited for, and the session stands at the
        root, done, from whatever level it stood at. The face cuts the sound,
        closes the requests in flight and closes the listener's session
        itself, so the router sends no close of its own.
        """
        agent = self.agent
        cancel = getattr(agent, "cancel", None)
        if callable(cancel):
            cancel()
        if self._deciding is not None:
            self._deciding[0].cancel()
        self.agent = None
        self.decision = None
        self._deciding = None
        self.position = Position(LEVEL_ROOT, "", PHASE_DONE)
        self._done = True
        self._closed = True

    def quiet(self) -> None:
        """The `quiet` reflex (EC-8): the running agent drops what it still has to say.

        The session goes on where it stood.
        """
        quiet = getattr(self.agent, "quiet", None)
        if callable(quiet):
            quiet()

    def progress(self, face: FaceContext) -> Progress:
        """Where the session stands now; it changes nothing (EC-12)."""
        agent, stage, waiting_on = self._stage_now(face)
        since = self._stage_since if self._stage == (agent, stage) else face.clock()
        stretches = getattr(self.agent, "stretches", 0)
        return Progress(
            agent,
            stage,
            max(0.0, face.clock() - since),
            waiting_on,
            stretches if isinstance(stretches, int) else 0,
        )

    # --- the session verbs (TT-8) ---------------------------------------------------

    def _verb(self, name: str, *arguments: object) -> object:
        """Hand a session verb to the running agent; False when it has none."""
        method = getattr(self.agent, name, None)
        if not callable(method):
            return False
        return method(*arguments)

    def submit(self) -> bool:
        """The `submit` reflex: the running agent takes the turn it holds now."""
        return bool(self._verb("submit"))

    def hold(self) -> bool:
        """The `hold` reflex: the running agent keeps listening a little longer."""
        return bool(self._verb("hold"))

    def drop_last(self) -> bool:
        """The `drop_last` reflex: the running agent drops the last stretch it gathered."""
        return bool(self._verb("drop_last"))

    def read_back(self, face: FaceContext) -> object:
        """The `read_back` reflex: the running agent says what it has gathered.

        Its answer is the agent's: the line being spoken, or False when no
        agent that gathers is running.
        """
        return self._verb("read_back", face)

    def compose(self, face: FaceContext) -> bool:
        """The `compose` reflex: the running agent gathers until it is told."""
        return bool(self._verb("compose", face))

    def quick(self, face: FaceContext) -> bool:
        """The `quick` reflex: the running agent lets a pause take the turn again."""
        return bool(self._verb("quick", face))

    def tick(self, face: FaceContext) -> None:
        if self._done:
            return
        self._keep_session(face)
        if self._home_heard(face):
            return
        if self._saying is not None:
            self._saying.tick(face)
            if self._saying.done:
                self._saying = None
        if self.agent is not None:
            self._running(face)
        else:
            self._listen(face)
            waiting = self._listening_for_a_command and self._deciding is None
            idle = face.config.session.idle_seconds
            if waiting and face.session_clock() - self._since >= idle:
                self._end(face, NOTHING_HEARD)
        self._note_stage(face)

    # --- progress (EC-12) -----------------------------------------------------------

    def _stage_now(self, face: FaceContext) -> tuple[str, str, str]:
        """The agent, its stage and what it waits on, as they stand."""
        name = self.decision.agent if self.decision is not None else ""
        agent = self.agent
        if agent is not None:
            stage = getattr(agent, "stage", None)
            waiting_on = getattr(agent, "waiting_on", "")
            return (
                name,
                stage if isinstance(stage, str) and stage else STAGE_RUNNING,
                waiting_on if isinstance(waiting_on, str) else "",
            )
        if self._deciding is not None:
            seams = face.seams
            server = (
                seams.server is not None
                and seams.watch is not None
                and seams.watch.ready("route")
            )
            return "", STAGE_THINKING, WAITING_HOME if server else ""
        return "", STAGE_LISTENING, WAITING_OWNER

    def _note_stage(self, face: FaceContext) -> None:
        """Remember when the session came to the stage it stands at."""
        agent, stage, _waiting_on = self._stage_now(face)
        if self._stage != (agent, stage):
            self._stage = (agent, stage)
            self._stage_since = face.clock()

    # --- the agents' level --------------------------------------------------------

    def _agents_level(self, face: FaceContext) -> None:
        """Stand on the agents' level and listen for a command, the idle wait anew."""
        self.decision = None
        self.agent = None
        self._deciding = None
        self._since = face.session_clock()
        self.position = Position(LEVEL_AGENTS, "", PHASE_WAKE)
        face.reactions = None
        face.summary.add(LISTENING.format(commands=commands_text(face.config.routes)))
        face.react("listening")

    def _listen(self, face: FaceContext) -> None:
        """Try each transcript heard since the last frame: keywords first, then the cascade."""
        if self._deciding is not None:
            self._decided(face)
        while face.heard and self._listening_for_a_command and self._deciding is None:
            text = face.heard.popleft()
            self._heard_at = face.clock()
            word = home_word(text, face.config)
            if word is not None:
                face.detail.append(HOME_HEARD.format(text=text, word=word))
                self._go_home(face)
                return
            keyword = _keyword(text, face)
            if keyword is not None:
                # One level up from here is the root: the session ends.
                face.detail.append(KEYWORD.format(text=text, keyword=keyword))
                self._end(face, CANCELLED)
                return
            notes = Notes()
            decision = decide_fast(text, face.config, notes)
            if decision is not None:
                self._route(face, decision)
                continue
            self._decide(face, text, notes)

    @property
    def _listening_for_a_command(self) -> bool:
        return self.agent is None and not self._done

    # --- tiers 2 and 3, off the frame ----------------------------------------------

    def _decide(self, face: FaceContext, text: str, notes: Notes) -> None:
        """Hand `text` to tiers 2 and 3 on a worker thread, when either can be asked."""
        seams = face.seams
        embedder = seams.embedder
        server: ServerRoute | None = None
        if seams.server is not None and seams.watch is not None:
            server = ServerRouter(seams.server, seams.watch)
        if embedder is None and (server is None or not server.ready()):
            self._unmatched(face, text, notes)
            return
        config = face.config
        task = face.spawn(lambda: decide_slow(text, config, embedder, server, notes))
        self._deciding = (task, text, notes)
        # An answer that is already there is taken in this frame.
        self._decided(face)

    def _decided(self, face: FaceContext) -> None:
        assert self._deciding is not None
        task, text, notes = self._deciding
        result = task.poll()
        if result is None:
            return
        self._deciding = None
        if not result.ok:
            face.detail.append(NOT_DECIDED.format(reason=result.summary()))
        decision = task.value if isinstance(task.value, Decision) else None
        if decision is None:
            self._unmatched(face, text, notes)
            return
        for line in notes.lines:
            face.detail.append(line)
        self._route(face, decision)

    def _unmatched(self, face: FaceContext, text: str, notes: Notes) -> None:
        """No tier was admitted: the core agent takes it, or autobot did not catch it."""
        face.detail.append(NO_MATCH.format(text=text))
        for line in notes.lines:
            face.detail.append(line)
        watch = face.seams.watch
        if AGENT_MOTHER in self._agents and watch is not None and watch.ready("chat"):
            # Mother: no cascade tier chose her, so hers is 0 (IS-17, IS-19).
            self._route(
                face,
                Decision(
                    agent=AGENT_MOTHER,
                    mode="",
                    parameters={},
                    tier=0,
                    confidence=0.0,
                    transcript=" ".join(text.split()),
                ),
            )
            return
        # autobot's own line, in his own voice: no model is involved (MO-7).
        self._saying = Speaker(
            DID_NOT_CATCH, persona=speaker_persona(SPEAKER_DID_NOT_CATCH)
        )
        self._saying.start(face)

    # --- the command ----------------------------------------------------------------

    def _route(self, face: FaceContext, decision: Decision) -> None:
        name = decision.agent
        agent = self._agents.get(name)
        if agent is None:
            self._end(face, f"the {name} agent is not built", trouble=True)
            return
        self.decision = decision
        tier = decision.tier
        # What the cascade decided, and how long it took from the words (DK-26).
        face.publish(
            {
                "event": "decision",
                "agent": name,
                "mode": decision.mode,
                "tier": tier,
                "confidence": round(decision.confidence, 3),
                "seconds": round(max(0.0, face.clock() - self._heard_at), 3),
            }
        )
        self.position = Position(LEVEL_AGENTS, name, PHASE_COMMAND, tier)
        said = TO_CORE if name == AGENT_MOTHER and not tier else decision.describe()
        face.detail.append(f'{said}, heard "{decision.transcript}"')
        face.heard.clear()
        if name != AGENT_MOTHER:
            # Taken: the heard tone says so, and the agent starts at once.
            # Mother's own voice is her signal (MO-10): no tone delays it.
            face.chime(VERB_HEARD)
        self._start_agent(face)

    def _start_agent(self, face: FaceContext) -> None:
        assert self.decision is not None
        decision = self.decision
        name = decision.agent
        face.summary.add(
            ROUTED_MOTHER if name == AGENT_MOTHER else ROUTED.format(agent=name)
        )
        face.heard.clear()
        launch = Launch(
            face.config.agent(name),
            decision.mode,
            decision.transcript,
            dict(decision.parameters),
            # The rule's command, when a keyword rule brought the agent.
            decision.route.command
            if decision.route is not None and decision.tier == TIER_KEYWORD
            else "",
            # Whose session it is, and who is speaking (DK-9, DK-10).
            device=face.source,
            person=face.person,
        )
        experience = self._agents[name].make(launch)
        self.agent = experience
        self.position = Position(LEVEL_AGENTS, name, PHASE_RUNNING, decision.tier)
        face.reactions = experience.reactions
        experience.start(face)
        self._finish_if_done(face)

    # --- the agent runs -----------------------------------------------------------

    def _running(self, face: FaceContext) -> None:
        assert self.agent is not None and self.decision is not None
        if face.config.agent(self.decision.agent).listening:
            if self._cancelled(face):
                return
        else:
            face.heard.clear()
        self.agent.tick(face)
        self._finish_if_done(face)

    def _cancelled(self, face: FaceContext) -> bool:
        """Whether a global action keyword was heard: the agent ends, one level back."""
        for text in face.heard:
            keyword = _keyword(text, face)
            if keyword is None:
                continue
            face.detail.append(KEYWORD.format(text=text, keyword=keyword))
            experience = self.agent
            cancel = getattr(experience, "cancel", None)
            if callable(cancel):
                cancel()
            # Whatever it was saying or playing stops, and the face hears again.
            face.stop()
            face.release()
            face.speech.clear()
            face.heard.clear()
            face.summary.add(CANCELLED)
            self._agents_level(face)
            return True
        return False

    def _finish_if_done(self, face: FaceContext) -> None:
        if self.agent is not None and self.agent.done:
            if self.decision is not None:
                self._linger = face.config.agent(self.decision.agent).linger_seconds
            self.position = Position(LEVEL_ROOT, "", PHASE_DONE)
            self._done = True
            self._close_session(face)

    # --- going home -----------------------------------------------------------------

    def _home_heard(self, face: FaceContext) -> bool:
        """Whether a home word was said alone: the session then ends and goes home."""
        for text in face.heard:
            word = home_word(text, face.config)
            if word is None:
                continue
            face.detail.append(HOME_HEARD.format(text=text, word=word))
            self._go_home(face)
            return True
        return False

    def _go_home(self, face: FaceContext) -> None:
        """End the session at once, from any step, and go home with no linger."""
        cancel = getattr(self.agent, "cancel", None)
        if callable(cancel):
            cancel()
        if self._deciding is not None:
            self._deciding[0].cancel()
        face.hush()
        face.in_flight.close_all()
        face.heard.clear()
        face.summary.add(GOING_HOME)
        face.react("done")
        self.agent = None
        self.decision = None
        self._deciding = None
        self._saying = None
        self.position = Position(LEVEL_ROOT, "", PHASE_DONE)
        self._linger = 0.0
        self._done = True
        self._close_session(face)

    def _end(self, face: FaceContext, text: str, *, trouble: bool = False) -> None:
        if trouble:
            face.summary.trouble(text)
            face.react("trouble")
        else:
            face.summary.add(text)
            face.react("done")
        self.position = Position(LEVEL_ROOT, "", PHASE_DONE)
        self._done = True
        self._close_session(face)

    # --- the listener's session ---------------------------------------------------

    def _keep_session(self, face: FaceContext) -> None:
        """Renew the listener's session when it is due, or when `stt` changed."""
        keeping = self._keeping
        result = keeping.poll() if keeping is not None else None
        if result is not None:
            self._keeping = None
            if not result.ok and not self._keep_failed:
                self._keep_failed = True
                face.detail.append(KEEP_FAILED.format(reason=result.summary()))
        watch = face.seams.watch
        stt = watch is not None and watch.ready("stt")
        now = face.clock()
        due = self._kept_at is None or now - self._kept_at >= KEEP_SECONDS
        if not due and stt == self._kept_stt:
            return
        self._kept_at = now
        self._kept_stt = stt
        self._keeping = face.keep_session(stt)

    def _close_session(self, face: FaceContext) -> None:
        """The session has ended: the listener closes its own, once."""
        if self._closed:
            return
        self._closed = True
        face.close_session()
