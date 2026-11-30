"""What a reflex does on the face: the control reflexes and the side tasks. No drawing.

The listener publishes a `reflex` line for a stretch that was a wake phrase
and a `[[reflexes]]` phrase said alone (edge control plane spec EC-5,
EC-7). `FaceModel.feed` hands it to `Reflexes.take` before anything else
of the same poll, and drops the turn of that stretch: a reflex utterance is
never a command or a turn of the core agent.

**The session its own wake began.** A reflex's stretch also woke the
listener. When the running session was begun by that very wake, nothing
has been routed in it, since the face never hands a reflex's words on as a
command, and the reflex ends it at once, with no tone, before it acts
(EC-7).

**Never asked first.** A reflex acts the moment it is heard, said or
tapped on the deck: there is no question, and no yes or no is listened
for. Its phrases are hard to say by chance, and a question in the middle
of a session broke its flow. The face plays the `heard` tone
(`FaceContext.chime`) as it acts, except where the reflex ends a session,
which the `close` tone says instead, and for the side tasks, whose spoken
answer says it.

**`cancel`** (EC-10), in this order:

1. playback stops, the queued speech is cleared and the renders not yet
   played are discarded (`FaceContext.hush`);
2. every request in flight to the inference server is closed
   (`InFlight.close_all`);
3. the running experience's `cancel()` drops what it holds: the router's
   stands the session at the root, and a core agent's drops any answer
   still on its way, Gemini's included;
4. the listener's session is closed, and the close tone plays; with no
   session to end, the heard tone plays;
5. "Cancelled." is shown in the summary, not spoken, and the eyes play
   *done*.

The spoken keyword `cancel` is not this: it keeps AG-14's one level back,
in the router.

**`quiet`** (EC-8). Playback stops, the queued speech is cleared and the
renders not yet played are discarded, and the running experience's
`quiet()` drops what it still had to say. The heard tone plays, and the
session goes on listening.

**The side tasks** (EC-12) read the session and change none of it: not
the stage, the conversation, the requests in flight or the experience.

- `progress` says what the running experience's `progress(face)` answers
  (the router's `Progress`): the agent, its stage, how long it has been
  there and what it waits on. With no session it says "Nothing is running."
- `repeat` says the summary an agent last gave again
  (`FaceContext.last_summary`).
- `server` says the inference server's state as the watcher holds it
  (IS-23), the main screen's line for it.

Each answer is one line in the summary panel, spoken as an aside
(`FaceContext.aside`): at once when autobot is silent, or in the next gap
between two of its lines. Its length is added to the session's clock, so
every window of the session is lengthened by it. It is never added to the
conversation, and it asks neither the server nor the cloud.

A reflex whose action the face does not have is one detail line.
A reflex whose skill is disabled (FS-16), whether on the context or by the
running experience's `disabled_skills`, is one detail line too: its turn is
still dropped, and it does not act.

**Timings** (EC-16). Each reflex heard is timed from the last voiced frame
of its stretch: the face takes the event's `latency_ms` off its own clock
at the moment the line came. That gives the row *recognised*, then, for
`cancel` and `quiet`, the row *silent* once the sound is cut, and for
`cancel` the row *ended* once the session has ended and the requests are
closed. A side task acted on while autobot was silent gives the row
*spoken* once its answer starts to play.
Each row is kept in `Reflexes.timings` with its budget.

Everything here is local: the reflex is the NUC's own transcript, its
tone is made on this machine, and a reflex makes no request of its own
(`CN-1`, `CN-2`, EC-1).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from autobot.config import (
    AGENT_MOTHER,
    REFLEX_CANCEL,
    REFLEX_PROGRESS,
    REFLEX_QUIET,
    REFLEX_REPEAT,
    REFLEX_SERVER,
    ReflexConfig,
)
from autobot.routing import normalise
from autobot.tones import VERB_HEARD
from autobot.tui.face import MARK_CANCELLED, FaceContext, FaceModel, reflex_skill
from autobot.tui.monitor import Event
from autobot.tui.router import Progress
from autobot.tui.server_state import describe

if TYPE_CHECKING:
    from autobot.agents.speech import Speaker

# What the summary shows after a `cancel`: shown, never spoken (EC-10).
CANCELLED = "Cancelled."
# The detail line of a reflex whose action the face does not have.
NOT_BUILT = 'reflex "{phrase}": the {action} action is not built'
# The detail line of a reflex whose skill is disabled (FS-16).
SKILL_OFF = '"{phrase}" is off right now.'
# What the side tasks say when there is nothing to tell (EC-12).
NOTHING_RUNNING = "Nothing is running."
SOMETHING_RUNNING = "A session is running."
NOTHING_TO_REPEAT = "There is nothing to repeat yet."
SERVER_UNWATCHED = "server: not watched from here"
# How `check progress` puts a stage, when it is not the stage's own name.
STAGE_WORDS: Mapping[str, str] = {
    "tools": "running a tool",
    "handoff": "handing off",
    "closing": "finishing",
}
# The stages said as they are named: "is thinking".
STAGE_VERBS = ("listening", "thinking", "running")

# The rows of EC-16 the face measures, and their budgets in seconds.
ROW_RECOGNISED = "recognised"
ROW_SILENT = "silent"
ROW_ENDED = "ended"
ROW_SPOKEN = "spoken"
BUDGETS: Mapping[str, float] = {
    ROW_RECOGNISED: 0.9,
    ROW_SILENT: 1.0,
    ROW_ENDED: 1.0,
    ROW_SPOKEN: 1.5,
}
# How many timings, and how many reflex stretches, the face keeps.
TIMINGS = 20
STRETCHES = 20


@dataclass(frozen=True)
class Heard:
    """A `reflex` line as the face took it."""

    stretch: int
    phrase: str
    action: str
    # From the stretch's last voiced frame to the publish, in seconds.
    latency: float
    # When the line came, on the face's clock.
    at: float

    @property
    def voiced_at(self) -> float:
        """The stretch's last voiced frame, on the face's clock."""
        return self.at - self.latency


@dataclass(frozen=True)
class Timing:
    """One row of EC-16 as the face measured it."""

    action: str
    row: str
    seconds: float
    budget: float

    @property
    def over(self) -> bool:
        """Whether it took longer than its budget."""
        return self.seconds > self.budget


def heard_from(event: Event, now: float) -> Heard | None:
    """The `reflex` line `event`, taken at `now`; None when it names no stretch or action."""
    stretch = event.get("stretch")
    action = str(event.get("action", "")).strip()
    if isinstance(stretch, bool) or not isinstance(stretch, int) or not action:
        return None
    latency = event.get("latency_ms", 0)
    if isinstance(latency, bool) or not isinstance(latency, int | float):
        latency = 0
    phrase = " ".join(str(event.get("phrase", "")).split())
    return Heard(stretch, phrase, action, max(0.0, latency / 1000), now)


def _seconds(seconds: float) -> str:
    whole = max(0, round(seconds))
    return f"{whole} second" if whole == 1 else f"{whole} seconds"


def progress_line(progress: Progress | None) -> str:
    """What `check progress` says: one line; "Nothing is running." with no session."""
    if progress is None:
        return NOTHING_RUNNING
    stage = progress.stage
    if not progress.agent and stage == "listening":
        doing = "is listening for a command"
    elif stage in STAGE_WORDS:
        doing = f"is {STAGE_WORDS[stage]}"
    elif stage in STAGE_VERBS:
        doing = f"is {stage}"
    else:
        doing = f"is at its {stage} stage"
    # Mother is named, as on every surface (MO-1); the others by their role.
    if progress.agent == AGENT_MOTHER:
        who = "Mother"
    else:
        who = f"The {progress.agent} agent" if progress.agent else "Autobot"
    line = f"{who} {doing}, for {_seconds(progress.seconds)}"
    if progress.waiting_on:
        line += f", waiting on {progress.waiting_on}"
    return line + "."


def reflex_for(heard: Heard, reflexes: Sequence[ReflexConfig]) -> ReflexConfig:
    """The configured reflex the line names; as the defaults have it when none is."""
    for reflex in reflexes:
        if reflex.action == heard.action and normalise(reflex.phrase) == normalise(
            heard.phrase
        ):
            return reflex
    return ReflexConfig(phrase=heard.phrase, action=heard.action)


def _skill_off(model: FaceModel, key: str) -> bool:
    """Whether the skill `key` is disabled: what the skills panel shows off does not act."""
    if model.context.skill_disabled(key):
        return True
    return any(skill.key == key and skill.disabled for skill in model.skills())


class Reflexes:
    """The reflexes the face has heard, and their timings."""

    def __init__(self) -> None:
        # The last reflex heard, and the measured rows, newest last.
        self.last: Heard | None = None
        self.timings: deque[Timing] = deque(maxlen=TIMINGS)
        self._stretches: deque[int] = deque(maxlen=STRETCHES)
        # The side tasks' answers whose start is timed: action, line, since.
        self._spoken: list[tuple[str, Speaker, float]] = []
        self._actions: Mapping[str, Callable[[FaceModel, float], None]] = {
            REFLEX_CANCEL: self._cancel,
            REFLEX_QUIET: self._quiet,
            REFLEX_PROGRESS: self._progress,
            REFLEX_REPEAT: self._repeat,
            REFLEX_SERVER: self._server,
        }

    def is_reflex(self, stretch: int | None) -> bool:
        """Whether `stretch` was a reflex."""
        return stretch is not None and stretch in self._stretches

    def drops(self, stretch: int | None) -> bool:
        """Whether the turn of `stretch` is dropped: it was a reflex."""
        return self.is_reflex(stretch)

    # --- a reflex heard ---------------------------------------------------------

    def take(self, model: FaceModel, event: Event) -> None:
        """A `reflex` line: end the session its wake began, then act at once."""
        face = model.context
        heard = heard_from(event, face.clock())
        if heard is None:
            return
        if heard.stretch not in self._stretches:
            self._stretches.append(heard.stretch)
        reflex = reflex_for(heard, face.config.reflexes)
        if _skill_off(model, reflex_skill(heard.action)):
            # Its turn is still dropped; nothing else happens (FS-16).
            face.detail.append(SKILL_OFF.format(phrase=reflex.phrase))
            return
        self.last = heard
        self._time(heard.action, ROW_RECOGNISED, heard.latency)
        if model.running and model.session_stretch == heard.stretch:
            # Nothing was routed in it: the reflex ends it, silently, before it acts.
            model.end_session(chime=False)
        if reflex.action not in self._actions:
            face.detail.append(
                NOT_BUILT.format(phrase=reflex.phrase, action=reflex.action)
            )
            return
        self._actions[reflex.action](model, heard.voiced_at)

    # --- each frame ---------------------------------------------------------------

    def tick(self, model: FaceModel) -> None:
        """One frame: the side tasks' answers that have started to play are timed."""
        self._time_spoken()

    def drop(self, face: FaceContext) -> None:
        """The face closes: nothing more is timed."""
        self._spoken.clear()

    # --- the actions --------------------------------------------------------------

    def _cancel(self, model: FaceModel, since: float) -> None:
        """End the session and everything in flight (EC-10)."""
        face = model.context
        face.hush()
        self._time(REFLEX_CANCEL, ROW_SILENT, face.clock() - since)
        face.in_flight.close_all()
        if model.running:
            # The close tone says the session has ended.
            model.end_session()
        else:
            face.chime(VERB_HEARD)
        self._time(REFLEX_CANCEL, ROW_ENDED, face.clock() - since)
        face.summary.add(CANCELLED)
        face.mark(MARK_CANCELLED)
        face.react("done")

    def _quiet(self, model: FaceModel, since: float) -> None:
        """Stop autobot's speech and drop what was queued; the session goes on (EC-8)."""
        face = model.context
        face.hush()
        quiet = getattr(model.experience, "quiet", None)
        if callable(quiet):
            quiet()
        self._time(REFLEX_QUIET, ROW_SILENT, face.clock() - since)
        face.chime(VERB_HEARD)

    # --- the side tasks (EC-12) -------------------------------------------------------

    def _progress(self, model: FaceModel, since: float) -> None:
        """Say where the session stands: read, never changed."""
        experience = model.experience
        if experience is None:
            line = NOTHING_RUNNING
        else:
            read = getattr(experience, "progress", None)
            progress = read(model.context) if callable(read) else None
            if isinstance(progress, Progress):
                line = progress_line(progress)
            else:
                line = SOMETHING_RUNNING
        self._aside(model.context, REFLEX_PROGRESS, line, since)

    def _repeat(self, model: FaceModel, since: float) -> None:
        """Say the last summary again."""
        face = model.context
        self._aside(face, REFLEX_REPEAT, face.last_summary or NOTHING_TO_REPEAT, since)

    def _server(self, model: FaceModel, since: float) -> None:
        """Say the inference server's state, as the watcher last learned it (IS-23)."""
        face = model.context
        watch = face.seams.watch
        line = SERVER_UNWATCHED if watch is None else describe(watch)
        self._aside(face, REFLEX_SERVER, line, since)

    def _aside(self, face: FaceContext, action: str, line: str, since: float) -> None:
        """Speak a side task's answer as an aside; time it when autobot was silent.

        No tone comes before it: the answer, said at once, is what says the
        reflex was heard.
        """
        silent = not face.playing and not face.ticker.muted and not face.aside_pending
        speaker = face.aside(line)
        if silent:
            self._spoken.append((action, speaker, since))
            self._time_spoken()

    def _time_spoken(self) -> None:
        """The row *spoken* of each side task's answer that has started to play."""
        waiting: list[tuple[str, Speaker, float]] = []
        for action, speaker, since in self._spoken:
            if speaker.played_at is not None:
                self._time(action, ROW_SPOKEN, speaker.played_at - since)
            elif not speaker.done:
                waiting.append((action, speaker, since))
        self._spoken = waiting

    def _time(self, action: str, row: str, seconds: float) -> None:
        self.timings.append(Timing(action, row, max(0.0, seconds), BUDGETS[row]))
