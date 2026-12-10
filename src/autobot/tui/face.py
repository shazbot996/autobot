"""The face's frame: its two panels, what an experience drives, and the model. No drawing.

`autobot.tui.screens.face` draws this.

- `SummaryPanel` holds what the experience says about the session, newest
  at the bottom (FS-8). Before the first wake it says what to do: say the
  first wake phrase. It is cleared when a session begins.
- **Going home.** When a session ends its screen stays as it was for the
  linger of what ran (the agent's `linger_seconds`, or `ENDED_LINGER_SECONDS`
  for a session that ended without one), and then goes home: the summary
  says how to wake again, the detail and the projection are emptied, and
  the game screen shows the map. `FaceModel.go_home` goes home at once from
  anywhere, ending the session that runs: the deck's Home button, and a
  home word said in a session (`[words] home`, through the router).
- `DetailPanel` holds the lines the experience puts there (FS-9). The face
  draws them and does not read them. They scroll with the Live monitor's
  keys, and a panel scrolled back stays on the lines it shows.
- `Experience` is one spoken exchange from a wake to an end (FS-10). It is
  driven by `tick`, once a frame, and never blocks.
- `FaceContext` is what an experience drives: the panels, the reactions,
  autobot's voice, the microphone's capture, the listener's hold, playback
  and the clock. `say` shows a line in the summary and queues the same
  text to be spoken, so the spoken and the shown summary are one text.
  `respond` answers in two parts (AG-4): the summary is spoken and shown,
  and the detail is laid out to fit the detail panel as it was last shown.
  `chime` plays one of autobot's tones (`autobot.tones`) where he used to
  speak: nothing is ever asked first, and no yes or no is listened for.
  `session_clock` is the clock less the time spent speaking asides, which
  a session's windows are measured on (edge control plane spec EC-9).
  `seams` is what an agent reaches the world through: the wall clock, the
  start of a local command, Google Cloud as the service account, the
  weather lookup and the language model. Tests give fakes for each.
- `FaceModel` owns the ticker, the eyes, the meters, the panels and the
  running experience. Every wake goes to the ticker and plays *wake* at
  once. A wake while nothing runs also clears the panels and starts a new
  experience; a wake during one reaches the ticker and the eyes, and the
  experience hears only the words said after its wake phrase.
- What the listener hears while an experience runs is put in
  `FaceContext.heard`, so that the experience can listen for a command: the
  words after the wake phrase in the transcript that woke it first, then
  the text of each `turn` the listener publishes after it (edge control
  plane spec EC-14). A turn is what the owner said in the session the
  listener opened on its wake, whatever the wake phrase's kind, transcribed
  by the inference server or by the NUC's `tiny.en`; the listener's other
  transcripts are no longer put there. Nothing is put there while the face
  holds the listener's ears, and it is emptied when a session begins.
- The listener's session stays open while the face renews it:
  `FaceContext.keep_session` and `close_session` run `control session keep`
  and `control session close`, which the router calls.
- `FaceContext.in_flight` is the one registry of the face's requests to the
  inference server, the one its seams' client registers with:
  `in_flight.close_all()` closes every one of them, from any thread
  (EC-10, EC-11).
- A `reflex` line the listener publishes is handled before anything else
  of the same poll, by `autobot.tui.reflex_actions` (EC-7, EC-8): the turn
  of that stretch is dropped, the words of a reflex that woke the listener
  are never a command, and the session that reflex's own wake began is
  ended before any command is routed. A reflex acts at once: it never asks
  first. `FaceContext.hush` silences autobot at once for `cancel` and
  `quiet`.
- **The tones** (`FaceContext.chime`). The listener plays the `open` tone
  on a wake in the room; the face plays it on a device's wake, the `heard`
  tone when a command is handed on or a reflex acts, and the `close` tone
  when a session ends (`FaceModel.end_session`, and an experience that is
  done). A session the listener opened for a reflex said alone ends with
  no tone of its own. A tone holds the listener's ears as a line does, and
  a line not yet started waits for the tones before it.
- An aside is a side task's answer (EC-12): `FaceContext.aside` shows it
  in the summary and speaks it at once when autobot is silent, or in the
  next gap between two of autobot's lines, which wait for it. Its length
  is added to `aside_seconds`, which the session's clock leaves out. It is
  never a turn, and `last_summary`, the summary an agent last gave, is what
  the `repeat` reflex says again.
- What the game screen shows of the control plane (EC-19, FS-16):
  `FaceModel.skills` lists what the face's skills panel shows, each
  configured reflex and then Cancel, the global action keywords, with the
  ones switched off marked disabled and the reflex heard marked heard. An
  experience switches a skill off with `FaceContext.disable_skill`, or by
  its `disabled_skills`, for no longer than the session. And
  `FaceModel.reflex_status` gives the reflex heard last and a line for each
  of its rows over budget (EC-16). A reflex heard while autobot plays is a
  barge-in (EC-13): one summary line. A barge-in, a cancel and an aside
  each set `FaceContext.mark`, which stands over the protagonist for
  `MARK_SECONDS`.
- **The control plane's ears.** In a session a command is said without the
  wake phrase, and autobot's own words, `cancel` and the home words, are
  tried on every turn before the running agent hears it, Mother included.
  A turn is not heard while autobot or Mother speaks: `FaceModel.ears`
  says so and why, and each skill carries
  whether its words said alone are heard now (`Skill.spoken`, `why`). What
  is heard over speech is the wake phrase followed by a reflex, or by a
  home word: "autobot, go back" goes home at once from anywhere, from the
  reflex listener's transcript, and begins no session.

The listener is reached only through `python -m autobot.listener.control`
as a subprocess and the events read from `run/listener.sock` (TS-10). The
face itself sends no audio anywhere: the listener sends a session's turns
to the inference server on the house LAN, never to a cloud service (`CN-1`,
`CN-2`).
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from autobot.audio_check import AudioCheckError, resolve_device
from autobot.config import (
    AGENT_MOTHER,
    MODE_REFLEX_ACTIONS,
    PERSONA_MOTHER,
    PERSONA_REFLEX,
    REFLEX_CANCEL,
    REFLEX_PROGRESS,
    REFLEX_QUIET,
    REFLEX_REPEAT,
    REFLEX_SERVER,
    ROOM,
    SESSION_REFLEX_ACTIONS,
    AgentConfig,
    Config,
    ReflexConfig,
    VoicesConfig,
)
from autobot.reflexes import match_call, match_reflex, scrub
from autobot.server.client import InFlight
from autobot.tones import VERB_CLOSE
from autobot.tui.audio import AudioBackend, AudioError, Capture, Clip, StreamBuffer
from autobot.tui.face_meters import MicMeter, Mouth
from autobot.tui.face_reactions import Eyes, Pose, ReactionSet
from autobot.tui.face_ticker import (
    DEFAULT_MARKER,
    EVENT_TRANSCRIPT,
    Ticker,
    phrase_span,
)
from autobot.tui.monitor import EVENT_SCORE, EVENT_WAKE, Event
from autobot.tui.runner import (
    LISTENER_SESSION_TIMEOUT,
    FunctionTask,
    Runner,
    Task,
    listener_hold_argv,
    listener_session_close_argv,
    listener_session_keep_argv,
)
from autobot.tui.server_state import ServerNotice

if TYPE_CHECKING:
    from autobot.agents.gemini import Model
    from autobot.agents.hearing import Hearing
    from autobot.agents.lists_skill import ListsSkill
    from autobot.agents.response import Content, Response
    from autobot.agents.speech import Speaker
    from autobot.agents.weather_api import Lookup
    from autobot.embedding import Embedder
    from autobot.gcp.client import GoogleCloud
    from autobot.kitchen.models import Asker
    from autobot.kitchen.store import KitchenStore
    from autobot.server.client import ServerClient
    from autobot.server.watch import ServerWatch
    from autobot.tui.app import Services
    from autobot.tui.chime import Chime
    from autobot.tui.reflex_actions import Reflexes
    from autobot.tui.tree_game import Position

# What the summary says before the first wake.
PROMPT = 'Say "{phrase}" to wake me.'
# How many lines each panel keeps.
SUMMARY_LINES = 100
DETAIL_LINES = 500
# `control hold` waits up to 5 s for the listener; this leaves it room.
HOLD_TIMEOUT = 15.0
# How many transcripts `FaceContext.heard` keeps for the experience.
HEARD_LINES = 20
# The detail panel's width before the screen has shown it once.
DETAIL_COLS = 60
# The listener's line for what the owner said in a session.
EVENT_TURN = "turn"
# The session's states, as the daemon publishes them (DK-15).
STATE_IDLE = "idle"
STATE_LISTENING = "listening"
STATE_THINKING = "thinking"
STATE_SPEAKING = "speaking"
# Mother gathers a long turn and waits to be told (TT-2).
STATE_COMPOSING = "composing"
STATES = (
    STATE_IDLE,
    STATE_LISTENING,
    STATE_THINKING,
    STATE_SPEAKING,
    STATE_COMPOSING,
)
# How much of each panel a published event carries.
PUBLISHED_SUMMARY_LINES = 12
PUBLISHED_DETAIL_LINES = 60
# The detail lines that are measurements, and the one that says a fall-back.
MEASURED_PREFIXES = (
    "first token after",
    "first word after",
    "voice: ",
    # Mother's turn-taking: each tone, its lateness, and the semantic check (TT-22).
    "caught tone after",
    "endpoint check:",
    "tone: ",
)
# The detail line of a tone of Mother's, and of what it was for (TT-22).
TONE_PLAYED = "tone: {verb}"
FALLBACK_PREFIX = "voice: fell back to piper: "
# The listener's line for a stretch that was a reflex, and the `kind` of the
# reflex listener's own transcripts (edge control plane spec EC-5, EC-7).
EVENT_REFLEX = "reflex"
KIND_REFLEX = "reflex"
# The marks the game screen sets over the protagonist (EC-19), and how long
# one stays there, in seconds.
MARK_BARGE_IN = "barge-in"
MARK_CANCELLED = "cancelled"
MARK_ASIDE = "aside"
MARK_SECONDS = 3.0
# The summary's line for a reflex heard over autobot's speech (EC-13).
BARGED_IN = 'Heard "{phrase}" over my speech.'
# How long the game screen shows a reflex heard after it was taken, in
# seconds (EC-19).
REFLEX_SHOWN_SECONDS = 20.0
# The game screen's line for the reflex heard (EC-19).
REFLEX_HEARD = 'reflex "{phrase}" ({action}): recognised in {seconds:.1f} s'
OVER_BUDGET = "{action}: {row} after {seconds:.1f} s (budget {budget:.1f} s)"
# The skills panel's kinds of skill, and the key of the Cancel skill: the
# global action keywords, one level back (FS-16, AG-14).
SKILL_REFLEX = "reflex"
SKILL_CANCEL = "cancel"
# The Cancel skill's label when `[words] actions` is empty.
CANCEL_LABEL = "cancel"
# The Go back skill: the home words, which end the session and go home; its
# label when `[words] home` is empty.
SKILL_HOME = "home"
HOME_LABEL = "go back"
# How long the screen of a session that ended without an agent finishing
# (nothing heard, a cancel) stays before it goes home, in seconds.
ENDED_LINGER_SECONDS = 3.0
# Why a word said alone in a session ("cancel", "go back") is not heard now,
# and what can be said instead: the wake phrase first, which is heard over
# speech too (`FaceModel.ears`).
EARS_SPEAKING = "Not hearing commands while {who} speaks."
EARS_SAY = "Say {calls}."
EARS_OR = " or "
EARS_NOT_LISTENING = "The {agent} agent does not listen for it (listening is off)."
WHO_AUTOBOT = "autobot"
WHO_MOTHER = "Mother"


class FaceError(Exception):
    """Something the face was asked to do cannot be done. The message is one line."""


def prompt_text(phrase: str) -> str:
    """The summary before the first wake: `Say "autobot" to wake me.`"""
    return PROMPT.format(phrase=phrase)


# --- the panels ---------------------------------------------------------------


@dataclass(frozen=True)
class SummaryLine:
    """One line of the summary panel, or of the game screen's reflex lines."""

    text: str
    # True for trouble or an error: drawn in the theme's warning role.
    trouble: bool = False


class SummaryPanel:
    """What the experience says about the session, newest at the bottom."""

    def __init__(self, phrase: str) -> None:
        self.lines: deque[SummaryLine] = deque(
            [SummaryLine(prompt_text(phrase))], maxlen=SUMMARY_LINES
        )

    def add(self, text: str) -> None:
        self.lines.append(SummaryLine(text))

    def update(self, text: str) -> None:
        """Replace the newest line, as a countdown does; add one when there is none."""
        if self.lines:
            self.lines.pop()
        self.add(text)

    def trouble(self, text: str) -> None:
        """Add a line about trouble or an error."""
        self.lines.append(SummaryLine(text, trouble=True))

    def clear(self) -> None:
        """A session begins: the last one's messages go."""
        self.lines.clear()

    def reset(self, phrase: str) -> None:
        """The screen has gone home: only what to say to wake is shown."""
        self.lines.clear()
        self.add(prompt_text(phrase))

    @property
    def texts(self) -> list[str]:
        return [line.text for line in self.lines]


class DetailPanel:
    """The experience's lines, and how far the owner has scrolled back through them.

    `scroll` counts lines back from the end, 0 following it, as on the Live
    monitor: Up and Down move one line, PgUp and PgDn one `page`, End
    follows again. `page` is the height the panel was last shown at.
    """

    def __init__(self) -> None:
        self.lines: deque[str] = deque(maxlen=DETAIL_LINES)
        self.scroll = 0
        self.page = 10
        # The width the panel was last shown at: a response's detail is laid
        # out to `page` rows of `cols` columns (AG-4).
        self.cols = DETAIL_COLS

    def append(self, line: str) -> None:
        self.lines.append(line)
        # A panel scrolled back stays on the lines it shows.
        if self.scroll:
            self.scroll += 1

    def update(self, line: str) -> None:
        """Replace the last line, as a running count does; add one when there is none."""
        if self.lines:
            self.lines[-1] = line
        else:
            self.append(line)

    def clear(self) -> None:
        self.lines.clear()
        self.scroll = 0

    def up(self) -> None:
        self.scroll += 1

    def down(self) -> None:
        self.scroll = max(0, self.scroll - 1)

    def page_up(self) -> None:
        self.scroll += self.page

    def page_down(self) -> None:
        self.scroll = max(0, self.scroll - self.page)

    def end(self) -> None:
        self.scroll = 0

    def shown(self, rows: int) -> list[str]:
        """The lines a panel `rows` high shows, oldest first; it becomes the page."""
        rows = max(0, rows)
        self.page = max(1, rows)
        lines = list(self.lines)
        self.scroll = max(0, min(self.scroll, len(lines) - rows))
        if rows == 0:
            return []
        return lines[: len(lines) - self.scroll][-rows:]


# --- the skills (FS-16) -----------------------------------------------------------


def reflex_skill(action: str) -> str:
    """The key of the skill of the reflex that runs `action`: `reflex:quiet`."""
    return f"{SKILL_REFLEX}:{action}"


@dataclass(frozen=True)
class Skill:
    """One entry of the face's skills panel: a reflex, Cancel, or Go back."""

    # `cancel`, `home`, or `reflex:<action>` (`reflex_skill`).
    key: str
    # `reflex`, `cancel` or `home`.
    kind: str
    # The reflex's phrase, or the global action keywords or the home words
    # joined by ` / `.
    label: str
    # The reflex's action; `cancel` for the Cancel skill, `home` for Go back.
    action: str
    # Whether something running has switched the skill off.
    disabled: bool = False
    # Whether it is the reflex whose status the game screen shows (EC-19).
    heard: bool = False
    # Whether it would do anything now: the deck greys a skill that would
    # not, as Cancel with no session. Said aloud it is still heard.
    ready: bool = True
    # Whether its words said aloud now, without the wake phrase, are heard;
    # a tap still works when they are not. `why` says why not, and what to
    # say instead.
    spoken: bool = True
    why: str = ""


@dataclass(frozen=True)
class Ears:
    """Whether autobot, the control plane, hears a word said alone in the session now.

    `session` is whether a session runs. `on` is false while autobot or
    Mother speaks, and `why` then says so and what to say instead: the wake phrase first, "autobot, go back"
    or "autobot, cancel", which is heard over speech too.
    """

    session: bool
    on: bool
    why: str = ""


# --- autobot's voice ------------------------------------------------------------


class Voice:
    """Lines rendered in a persona's voice in the background, each once.

    `prepare` starts a render with `Services.spawn`; `clip` gives it once it
    is ready, and `error` its one-line failure. A rendered line is kept for
    as long as the face is open, so it is spoken again at once.

    Every line is asked for in a persona, `reflex` unless said: autobot's
    own voice. A render is keyed by the persona and the line, so the same
    words said by autobot and by Mother are two renders, each in its own
    voice (MO-7). A persona whose voice cannot be rendered fails in its
    own line: it is never rendered in another persona's voice (MO-8).

    What is rendered is the line scrubbed (`autobot.reflexes.scrub`, EC-15):
    a wake phrase directly followed by a reflex phrase is not said, so
    autobot never sets itself off. The render is keyed by the line as it is
    shown, which is left as it was, so every caller asks for the line it
    shows.
    """

    def __init__(
        self,
        render: Callable[[str, str, Path], Clip],
        spawn: Callable[[Callable[[], object]], FunctionTask],
        voices: VoicesConfig,
        models_root: Path,
        *,
        wake_phrases: Sequence[str] = (),
        reflexes: Sequence[ReflexConfig] = (),
    ) -> None:
        self._render = render
        self._spawn = spawn
        # The personas and the piper voice of each (MO-5).
        self.voices = voices
        self.models_root = models_root
        self.wake_phrases = tuple(wake_phrases)
        self.reflexes = tuple(reflexes)
        # A render to each (persona, line).
        self._tasks: dict[tuple[str, str], FunctionTask] = {}

    def preload(self) -> None:
        """Have every persona's voice loaded in the background (MO-12).

        Only a render that keeps its voices loaded can: a test's fake has
        nothing to load.
        """
        preload = getattr(self._render, "preload", None)
        if callable(preload):
            preload([voice for _, voice in self.voices.personas], self.models_root)

    def prepare(self, text: str, persona: str = PERSONA_REFLEX) -> None:
        """Start rendering `text` scrubbed, in `persona`'s voice, unless it has been started."""
        key = (persona, text)
        if key in self._tasks:
            return
        spoken = scrub(text, self.wake_phrases, self.reflexes)
        try:
            voice = self.voices.voice(persona)
        except KeyError:
            # No voice of its own: the line fails; it borrows none (MO-8).
            self._tasks[key] = self._spawn(lambda: _no_voice(persona))
            return
        self._tasks[key] = self._spawn(
            lambda: self._render(spoken, voice, self.models_root)
        )

    def clip(self, text: str, persona: str = PERSONA_REFLEX) -> Clip | None:
        """The rendered `text`; None while it renders, or when it failed or was never asked for."""
        task = self._tasks.get((persona, text))
        if task is None:
            return None
        result = task.poll()
        if result is None or not result.ok or not isinstance(task.value, Clip):
            return None
        return task.value

    def error(self, text: str, persona: str = PERSONA_REFLEX) -> str:
        """The one line of a render of `text` that failed; empty otherwise."""
        task = self._tasks.get((persona, text))
        result = task.poll() if task is not None else None
        if result is None or result.ok:
            return ""
        return result.summary()

    def discard_pending(self) -> None:
        """Drop every render still under way: none of them is played (EC-10).

        A render's thread cannot be stopped; what it makes is never taken.
        A line asked for again later is rendered anew.
        """
        for key, task in list(self._tasks.items()):
            if task.poll() is None:
                task.cancel()
                del self._tasks[key]


def _no_voice(persona: str) -> Clip:
    raise FaceError(f"[voices] names no voice for the persona {persona}")


# --- experiences ---------------------------------------------------------------


def _no_launch(argv: Sequence[str], cwd: Path) -> str:
    return "no local command can be started here"


@dataclass
class Seams:
    """What an agent reaches the world through, each one faked in the tests.

    `launch` starts a local command detached and answers its one-line error,
    empty when it started. `connect` is Google Cloud as the service account,
    or `GcpError`. `weather` is the weather lookup, `models` makes the
    language model of each kind, `local` and `gemini`, for a configuration
    (IS-18), and `hearing` transcribes, locally,
    a recording an agent made after its own cue (`CN-1`). A seam left None is one the face was
    not given: the agent that needs it says so in one line.
    """

    wall_clock: Callable[[], datetime] = datetime.now
    launch: Callable[[Sequence[str], Path], str] = _no_launch
    connect: Callable[[Config, Path], GoogleCloud] | None = None
    weather: Lookup | None = None
    models: Mapping[str, Callable[[Config, Path], Model]] = field(default_factory=dict)
    hearing: Hearing | None = None
    # The inference server on the LAN: what the NUC last learned of it, and
    # the client that calls it (IS-23). None where the face was given none.
    watch: ServerWatch | None = None
    server: ServerClient | None = None
    # The registry `server` registers its requests in flight with, so that a
    # cancel closes them all (EC-10): the client's own when there is one.
    in_flight: InFlight = field(default_factory=InFlight)
    # The NUC's own sentence embeddings, for tier 2 of the routing cascade
    # (IS-17). None where the face was given none: that tier is then skipped.
    embedder: Embedder | None = None
    # The tools a model may call, by name: each takes the call's arguments
    # and answers its result as text. The NUC runs them (IS-21). The
    # application fills them from the tool registry (TK-3).
    tools: Mapping[str, Callable[[Mapping[str, Any]], str]] = field(
        default_factory=dict
    )
    # The one lists skill of this process, made when first asked for: the
    # same one the list tools call (TK-5). None where the face was given none.
    lists: Callable[[], ListsSkill] | None = None
    # The kitchen page's turn this session is running, when it runs one: the
    # kitchen tools report each slot through it (KW-6). An object with
    # `slot(date, result, refused)`, `done(summary)` and `failed(line)`:
    # `autobot.daemon.kitchen_api.KitchenTurn`. None otherwise.
    kitchen_turn: Any = None
    # The kitchen store every door of this process writes through, for the
    # kitchen agent (KA-9). None where the face was given none.
    kitchen: Callable[[], KitchenStore] | None = None
    # Who is asking in this session, as the kitchen's journal tags a write
    # (KA-13): `voice` for a session, `web` or `display` while a kitchen
    # page's turn runs. None where the face has no session of its own.
    kitchen_asker: Asker | None = None
    # What builds the content a tool's result shows, by the tool's name
    # (KA-16): the result as text in, one content item or None out.
    tool_content: Mapping[str, Callable[[str], Content | None]] = field(
        default_factory=dict
    )


class Experience(Protocol):
    """One spoken exchange the face runs from a wake to an end (FS-10).

    An experience may also have `cancel()`, called when the owner says a
    global action keyword while it runs (AG-14), or the `cancel` reflex
    (EC-10): it drops what it holds. The face stops its playback either way.
    It may have `quiet()`, called for the `quiet` reflex: it drops the
    speech it still has to say, and goes on (EC-8). It may have
    `progress(face)`, which the `progress` reflex reads and which changes
    nothing (EC-12): the router's answers an `autobot.tui.router.Progress`.
    It may have the six session verbs (TT-8): `submit()`, `hold()`,
    `drop_last()`, `read_back(face)`, `compose(face)` and `quick(face)`, each
    answering whether it took the verb; the router forwards them to the
    running agent, and only Mother has them. That makes nine duck-typed
    methods: `cancel`, `quiet`, `progress` and these six.
    It may have `disabled_skills`, the keys of the skills it switches off
    while it runs (FS-16): `SKILL_CANCEL`, or `reflex_skill(action)`. The
    skills panel shows them disabled until it is done.
    """

    @property
    def reactions(self) -> ReactionSet | None:
        """The experience's own reactions; None plays the built-in set."""

    @property
    def done(self) -> bool:
        """Whether it has ended; the face is then idle again."""

    def start(self, face: FaceContext) -> None:
        """The wake that began it: the *wake* reaction is already playing."""

    def tick(self, face: FaceContext) -> None:
        """One frame. Never blocks."""


class FaceContext:
    """What an experience drives: the face's parts, and the listener's hold."""

    def __init__(
        self,
        config: Config,
        *,
        audio: AudioBackend,
        runner: Runner,
        voice: Voice,
        repo: Path,
        hostname: str,
        clock: Callable[[], float],
        ticker: Ticker,
        eyes: Eyes,
        mic: MicMeter,
        mouth: Mouth,
        spawn: Callable[[Callable[[], object]], FunctionTask] | None = None,
        models_root: Path | None = None,
        seams: Seams | None = None,
        source: str = ROOM,
        person: str = "",
        publish: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        # Whose session it is: `room`, or a device's MAC, which is also the
        # listener's source its holds and its session are asked for (DK-9,
        # DK-16); and who is speaking, from the device's entry (DK-10).
        self.source = source
        self.person = person
        # What the daemon publishes of the session: one plain dict to an
        # event. Nothing is published where the face was given none.
        self._publish = publish
        # The line being spoken, and its persona: what a device's page is
        # told with the audio it is sent (DK-19).
        self.saying: tuple[str, str] = ("", "")
        # Where an agent may write an image for the deck's projection, made
        # on demand; None where the session has no scratch (DK-31).
        self.scratch: Callable[[], Path] | None = None
        # Turns a response into what the deck's projection shows; None draws
        # the content as it stands (DK-30).
        self.project: (
            Callable[[Response, AgentConfig | None], list[dict[str, Any]]] | None
        ) = None
        # Starts a slow call without blocking the frame, as `Services.spawn`.
        self.spawn = spawn if spawn is not None else FunctionTask
        self.models_root = models_root if models_root is not None else repo
        self.seams = seams if seams is not None else Seams()
        # The face's one registry of requests in flight to the inference
        # server, shared with its seams: `close_all` closes them (EC-11).
        self.in_flight = self.seams.in_flight
        self.config = config
        self.audio = audio
        self.runner = runner
        self.voice = voice
        self.repo = repo
        self.hostname = hostname
        self.clock = clock
        self.ticker = ticker
        self.eyes = eyes
        self.mic = mic
        self.mouth = mouth
        self.summary = SummaryPanel(config.wake_phrases[0].phrase)
        self.detail = DetailPanel()
        # The texts `say` has queued to be spoken, oldest first.
        self.speech: deque[str] = deque()
        # What the listener heard since the session began, oldest first: the
        # experience takes the lines it reads.
        self.heard: deque[str] = deque(maxlen=HEARD_LINES)
        # When the owner stopped speaking the line last put in `heard`, on
        # the face's clock: its arrival less the line's `latency_ms`. Mother
        # counts her first spoken word from here (MO-12). None before any.
        self.speech_ended_at: float | None = None
        # What Mother's view shows (MO-26, MO-27): the narratives she has
        # spoken this session, oldest first, and the content she chose to
        # show beside the latest one. Her agent writes them; the screen
        # lays them out in Mother mode.
        self.narrative: list[str] = []
        self.content: list[str] = []
        # The header of her view's column while she listens: `LISTENING` in
        # quick mode, `COMPOSING (3)` with the stretches gathered in
        # composing; empty otherwise. Her agent sets it each frame (TT-2).
        self.mode_header = ""
        # The standing listening mode (TT-1): the one Mother starts each turn
        # in. It begins as `[timing] listening_mode` and the `compose` and
        # `quick` reflexes change it, with or without a session running, for
        # as long as the face lives. The listener is never told it.
        self.listening_mode = config.timing.listening_mode
        # The running experience's reactions; None plays the built-in set.
        self.reactions: ReactionSet | None = None
        # The seconds spent speaking asides so far, which the session's clock
        # leaves out (edge control plane spec EC-12).
        self.aside_seconds = 0.0
        # The tones to be played, oldest first (`chime`).
        self.chimes: deque[Chime] = deque()
        # Moved on by `hush`: a line started before it is never played.
        self.hushes = 0
        # The side tasks' answers to be spoken, oldest first (EC-12).
        self.asides: deque[Speaker] = deque()
        # The summary an agent last gave (AG-4), for the `repeat` reflex.
        self.last_summary = ""
        # The mark over the protagonist on the game screen, and until when it
        # is shown, on the clock (EC-19).
        self._mark = ""
        self._mark_until = 0.0
        # The keys of the skills switched off; the face empties it when a
        # session ends or the face closes (FS-16).
        self._disabled_skills: set[str] = set()

    def session_clock(self) -> float:
        """The clock less the time the session's windows leave out: what they run on.

        The router's wait for a command and the core agent's wait for the
        next turn measure their windows with it, so an aside lengthens each
        of them by its own length (EC-9, EC-12).
        """
        return self.clock() - self.aside_seconds

    # --- what the owner sees --------------------------------------------------

    def publish(self, event: Mapping[str, Any]) -> None:
        """Publish one event of the session; nothing where nobody listens."""
        if self._publish is not None:
            self._publish(dict(event))

    def react(self, name: str) -> None:
        """Play the reaction `name`, from the running experience's set."""
        self.eyes.play(name, self.reactions)
        self.publish({"event": "reaction", "name": name})

    def mark(self, text: str) -> None:
        """Set `text` over the protagonist for `MARK_SECONDS` (EC-19)."""
        self._mark = text
        self._mark_until = self.clock() + MARK_SECONDS

    @property
    def shown_mark(self) -> str:
        """The mark over the protagonist now; empty when none is shown."""
        return self._mark if self.clock() < self._mark_until else ""

    # --- the skills (FS-16) ------------------------------------------------------

    def disable_skill(self, key: str) -> None:
        """Switch the skill `key` off until it is enabled or the session ends."""
        self._disabled_skills.add(key)

    def enable_skill(self, key: str) -> None:
        """Switch the skill `key` on again; nothing when it is not off."""
        self._disabled_skills.discard(key)

    def skill_disabled(self, key: str) -> bool:
        """Whether the skill `key` has been switched off with `disable_skill`."""
        return key in self._disabled_skills

    def say(self, text: str, persona: str = PERSONA_REFLEX) -> None:
        """Show `text` in the summary and queue the same text to be spoken as `persona`."""
        self.summary.add(text)
        self.speech.append(text)
        self.voice.prepare(text, persona)

    def respond(self, response: Response, persona: str = PERSONA_REFLEX) -> Speaker:
        """Answer in two parts (AG-4): say the summary as `persona`, lay the detail out.

        The detail replaces what the panel holds, fitted to the panel as it
        was last shown, not scrolled into. The caller ticks the speaker it
        is given until it is done.
        """
        from autobot.agents.response import layout, other_kinds
        from autobot.agents.speech import Speaker

        self.detail.clear()
        for line in layout(response, self.detail.page, self.detail.cols):
            self.detail.append(line)
        # A screen of text draws each other kind as one line (DK-30).
        for line in other_kinds(response):
            self.detail.append(line)
        self.last_summary = response.summary
        self.show(response)
        speaker = Speaker(response.summary, persona=persona)
        speaker.start(self)
        return speaker

    def show(self, response: Response, definition: AgentConfig | None = None) -> None:
        """Publish what `response` shows on the deck's projection (DK-30).

        `definition` is the agent's, whose `pages` are the only pages it may
        show (DK-32); without one, no page is shown.
        """
        if self._publish is None:
            return
        if self.project is not None:
            items = self.project(response, definition)
        else:
            items = [content.to_json() for content in response.projection()]
        self.publish({"event": "projection", "items": items})

    # --- the tones ------------------------------------------------------------------

    def chime(self, verb: str, *, reverse: bool = False, why: str = "") -> Chime:
        """Play the tone of `verb` (`autobot.tones`) as soon as autobot is silent.

        It is made at once, here, from `[tones]` or, for a verb of
        Mother's, from `[tones.mother]`, and played after what is playing
        now; a line not yet started waits for it. A tone that cannot be made
        or played is one detail line. A tone of Mother's is a detail line as
        it is asked for, `tone: caught (stretch 3)`, with `why` in brackets
        (TT-22); with her volume at 0 nothing plays and nothing is shown.
        """
        from autobot.tones import MOTHER_VERBS
        from autobot.tui.chime import Chime

        chime = Chime(verb, reverse=reverse)
        self.chimes.append(chime)
        chime.start(self)
        if verb in MOTHER_VERBS and not chime.silent:
            line = TONE_PLAYED.format(verb=verb)
            self.detail.append(f"{line} ({why})" if why else line)
        return chime

    @property
    def chime_pending(self) -> bool:
        """Whether a tone waits to be played, or is playing."""
        return any(not chime.done for chime in self.chimes)

    def tick_chimes(self) -> None:
        """One frame of the tones: the oldest plays; one played goes."""
        while self.chimes:
            chime = self.chimes[0]
            chime.tick(self)
            if not chime.done:
                return
            self.chimes.popleft()
            if chime.error:
                self.detail.append(f"tone: {chime.error}")

    # --- asides (EC-12) -----------------------------------------------------------

    def aside(self, text: str, persona: str = PERSONA_REFLEX) -> Speaker:
        """Show `text` in the summary and speak it in the next gap, or at once.

        The line is never a turn and is never given to the experience. Its
        length is left out of the session's clock once it plays. A side
        task's answer is autobot's own, so it is `reflex` unless said, even
        between Mother's sentences (MO-7).
        """
        from autobot.agents.speech import Speaker

        speaker = Speaker(text, aside=True, persona=persona)
        self.asides.append(speaker)
        speaker.start(self)
        self.mark(MARK_ASIDE)
        return speaker

    @property
    def aside_pending(self) -> bool:
        """Whether an aside waits to be spoken, or is being spoken."""
        return any(not speaker.done for speaker in self.asides)

    def may_play(self, speaker: Speaker) -> bool:
        """Whether the rendered line of `speaker` may start now (EC-12).

        Every line waits while a tone is pending: the tone comes first.
        Another line waits while an aside is pending, so the aside plays in
        the next gap. An aside plays once autobot is silent, and the oldest
        first.
        """
        if self.chime_pending:
            return False
        pending = [aside for aside in self.asides if not aside.done]
        if not speaker.aside:
            return not pending
        silent = not self.playing and not self.ticker.muted
        return silent and bool(pending) and pending[0] is speaker

    def tick_asides(self) -> None:
        """One frame of the asides: the oldest is spoken; one spoken goes."""
        while self.asides:
            speaker = self.asides[0]
            speaker.tick(self)
            if not speaker.done:
                return
            self.asides.popleft()
            if speaker.error:
                self.detail.append(f"voice: {speaker.error}")

    # --- the NUC and the devices ----------------------------------------------

    @property
    def on_nuc(self) -> bool:
        nuc = self.config.host.nuc_hostname
        return bool(nuc) and nuc.lower() == self.hostname.lower()

    def refusal(self, what: str) -> str:
        """The line the other audio paths give off the NUC (TS-11); empty on it."""
        if self.on_nuc:
            return ""
        return f"{what} runs on the NUC only; this host is {self.hostname}"

    @property
    def capture(self) -> Capture:
        """The microphone meter's capture: it records as well."""
        return self.mic.capture

    def output_device(self) -> int:
        """The index of `[audio] output_device`, or `FaceError`."""
        try:
            return resolve_device(
                self.config.audio.output_device, "output", self.audio.query_devices()
            )
        except (AudioCheckError, AudioError) as error:
            raise FaceError(str(error)) from None

    # --- the listener's ears ----------------------------------------------------

    def hold(self, seconds: float) -> Task:
        """Ask the listener not to hear the next `seconds`, and mute the ticker (FS-12).

        The command runs as a subprocess and is polled by the caller.
        """
        self.ticker.muted = True
        return self.runner.start(
            listener_hold_argv(seconds, source=self.source),
            cwd=self.repo,
            timeout=HOLD_TIMEOUT,
        )

    def release(self) -> None:
        """The face has finished making sound: the ticker shows what is heard again."""
        self.ticker.muted = False

    def keep_session(self, stt_ready: bool) -> Task:
        """Renew the listener's session, saying whether the server's `stt` is ready.

        The command runs as a subprocess; the caller may poll it.
        """
        return self.runner.start(
            listener_session_keep_argv(stt_ready, source=self.source),
            cwd=self.repo,
            timeout=LISTENER_SESSION_TIMEOUT,
        )

    def close_session(self) -> Task:
        """Have the listener close its session: nothing more is sent."""
        return self.runner.start(
            listener_session_close_argv(source=self.source),
            cwd=self.repo,
            timeout=LISTENER_SESSION_TIMEOUT,
        )

    # --- playback ------------------------------------------------------------------

    def play(self, clip: Clip) -> None:
        """Play `clip` on the output device, with the mouth following it; or `FaceError`."""
        index = self.output_device()
        try:
            self.audio.play(clip, index)
        except AudioError as error:
            raise FaceError(str(error)) from None
        self.mouth.play(clip)

    def play_stream(self, buffer: StreamBuffer) -> None:
        """Play `buffer` as it fills, with the mouth following it; or `FaceError` (MV-12).

        It is the same output device as a clip's, so the echo canceller
        has it as its reference, and it counts as autobot speaking (EC-13).
        """
        index = self.output_device()
        try:
            self.audio.play_stream(buffer, index)
        except AudioError as error:
            raise FaceError(str(error)) from None
        self.mouth.follow(buffer)

    @property
    def playing(self) -> bool:
        """Whether autobot is speaking: a clip or a stream still plays (EC-13).

        On a device it is also true while a line sent to the page has not
        been played there yet: the backend says so (DK-21).
        """
        return self.mouth.playing or bool(getattr(self.audio, "playing", False))

    def stop(self) -> None:
        """Stop whatever is playing, a clip or a stream; the mouth is flat."""
        self.audio.stop_playback()
        self.mouth.stop()

    def hush(self) -> None:
        """autobot falls silent at once (EC-8, EC-10).

        The clip playing is cut, the face hears again, the queued lines and
        tones are dropped and the renders not yet played are discarded.
        Every line started before this ends unsaid (`Speaker`). A tone asked
        for after the hush still plays: the close tone of a `cancel`.
        """
        self.hushes += 1
        self.stop()
        self.release()
        self.speech.clear()
        self.chimes.clear()
        self.voice.discard_pending()


class FaceModel:
    """The face: its parts, and the experience that runs after a wake.

    `experience` makes a new experience for each session: the echo in the
    interface, a test's fake in the tests. The clock is in seconds,
    `time.monotonic` in the interface and a fake in the tests.
    """

    def __init__(
        self,
        config: Config,
        *,
        experience: Callable[[], Experience],
        audio: AudioBackend,
        runner: Runner,
        render: Callable[[str, str, Path], Clip],
        spawn: Callable[[Callable[[], object]], FunctionTask],
        repo: Path,
        models_root: Path,
        hostname: str,
        clock: Callable[[], float],
        chance: random.Random | None = None,
        marker: str = DEFAULT_MARKER,
        seams: Seams | None = None,
        source: str = ROOM,
        person: str = "",
        publish: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._make = experience
        # What was last published of each part of the session, by event name.
        self._published: dict[str, dict[str, Any]] = {}
        self.ticker = Ticker(marker)
        self.eyes = Eyes(clock, chance)
        self.mic = MicMeter(Capture(config.audio.sample_rate))
        self.mouth = Mouth(clock)
        self.context = FaceContext(
            config,
            audio=audio,
            runner=runner,
            voice=Voice(
                render,
                spawn,
                config.voices,
                models_root,
                wake_phrases=[wake.phrase for wake in config.wake_phrases],
                # The home words are scrubbed as the reflexes are: autobot
                # never says "autobot, go back" and sends himself home (EC-15).
                reflexes=(
                    *config.reflexes,
                    *(
                        ReflexConfig(phrase=word, action=SKILL_HOME)
                        for word in config.words.home
                    ),
                ),
            ),
            repo=repo,
            hostname=hostname,
            clock=clock,
            ticker=self.ticker,
            eyes=self.eyes,
            mic=self.mic,
            mouth=self.mouth,
            spawn=spawn,
            models_root=models_root,
            seams=seams,
            source=source,
            person=person,
            publish=publish,
        )
        self.experience: Experience | None = None
        self._pose = self.eyes.pose()
        # The stretch of the last score or transcript line, and the last
        # transcript with its stretch: a wake belongs to that stretch.
        self._stretch: int | None = None
        self._transcript: tuple[int, str] | None = None
        # When the owner stopped speaking that transcript, on the face's clock.
        self._transcript_ended_at: float | None = None
        # The stretch of the wake that began the running experience.
        self.session_stretch: int | None = None
        # Tells when the inference server comes or goes (IS-23).
        self._server_notice = ServerNotice()
        # The reflexes heard, and their timings.
        from autobot.tui.reflex_actions import Reflexes

        self.reflexes: Reflexes = Reflexes()
        # When a reflex heard was taken, on the clock (EC-19).
        self._reflex_active: float | None = None
        # Whether the screen is at home: the map, and only how to wake. When
        # a finished session's screen goes home, on the clock; None when
        # nothing waits to go.
        self.at_home = True
        self._home_at: float | None = None

    @classmethod
    def from_services(
        cls,
        config: Config,
        services: Services,
        experience: Callable[[], Experience],
        marker: str = DEFAULT_MARKER,
    ) -> FaceModel:
        """The face on the interface's own services."""
        return cls(
            config,
            experience=experience,
            audio=services.audio,
            runner=services.runner,
            render=services.voice,
            spawn=services.spawn,
            repo=services.repo,
            models_root=services.models_root,
            hostname=services.hostname,
            clock=services.clock,
            marker=marker,
            seams=services.seams(config),
        )

    # --- what the experience and the screen read -------------------------------

    @property
    def summary(self) -> SummaryPanel:
        return self.context.summary

    @property
    def detail(self) -> DetailPanel:
        return self.context.detail

    @property
    def voice(self) -> Voice:
        return self.context.voice

    @property
    def running(self) -> bool:
        """Whether an experience is running."""
        return self.experience is not None

    def pose(self) -> Pose:
        """The eyes' pose as of the last `tick`."""
        return self._pose

    @property
    def position(self) -> Position:
        """Where the session stands on the agent tree (AG-3).

        It is the running experience's, when it publishes one (the router
        does); at the root, listening, when the face is idle.
        """
        from autobot.tui.tree_game import Position

        position = getattr(self.experience, "position", None)
        return position if isinstance(position, Position) else Position()

    # --- the microphone ----------------------------------------------------------

    def open(self) -> bool:
        """Open `[audio] input_device` into the meter's capture; False when it fails.

        The caller checks the NUC first (FS-14): off it, nothing is opened.
        """
        audio = self.context.config.audio
        return self.mic.open(
            self.context.audio, audio.input_device, audio.frame_samples
        )

    def close(self) -> None:
        """The face closes: playback and recording stop, and the experience is dropped."""
        self.context.stop()
        self.mic.close()
        # The recording that stopping finished is dropped, never kept.
        self.mic.capture.take_clip()
        self.experience = None
        self.context.reactions = None
        self.context.speech.clear()
        self.context.asides.clear()
        self.context.chimes.clear()
        self.context.heard.clear()
        self.context._disabled_skills.clear()
        self.reflexes.drop(self.context)
        self.ticker.muted = False

    def end_session(self, *, chime: bool = True) -> None:
        """End the running session at once (EC-7, EC-10); nothing when none runs.

        The experience's `cancel()` drops what it holds, the listener closes
        its session, and the face is idle. Sound is the caller's to stop;
        the close tone then plays, unless `chime` is false.
        """
        experience = self.experience
        if experience is None:
            return
        cancel = getattr(experience, "cancel", None)
        if callable(cancel):
            cancel()
        face = self.context
        face.close_session()
        self.experience = None
        face.reactions = None
        face.heard.clear()
        face._disabled_skills.clear()
        if chime:
            face.chime(VERB_CLOSE)
        self._linger(ENDED_LINGER_SECONDS)

    def go_home(self) -> None:
        """Go home at once, from anywhere: the session ends, and the screen shows the map.

        Whatever runs is ended as the `cancel` reflex ends it: the sound is
        cut, the requests in flight are closed and the listener's session is
        closed, and the close tone plays. With no session it only takes the
        screen home.
        """
        face = self.context
        if self.experience is not None:
            face.hush()
            face.in_flight.close_all()
            self.reflexes.drop(face)
            self.end_session()
        face.asides.clear()
        self._home()

    def _linger(self, seconds: float) -> None:
        """The session has ended: its screen goes home after `seconds`, or now."""
        if seconds <= 0:
            self._home()
        else:
            self._home_at = self.context.clock() + seconds

    def _home(self) -> None:
        """The screen goes home: how to wake, an empty detail, the map."""
        face = self.context
        self._home_at = None
        self.at_home = True
        face.summary.reset(face.config.wake_phrases[0].phrase)
        face.detail.clear()
        face.narrative.clear()
        face.mode_header = ""
        face.content.clear()
        # The deck's projection empties, and the map shows through (DK-28).
        face.publish({"event": "projection", "items": []})

    # --- each frame ------------------------------------------------------------------

    def feed(self, events: Iterable[Event], *, connected: bool = True) -> None:
        """Take what `EventSource.poll` returned, and whether the stream is connected."""
        # The listener hears every source: only this session's are its own (DK-16).
        source = self.context.source
        events = [event for event in events if event.get("source", ROOM) == source]
        if connected:
            self.ticker.down = False
        # Muted while the face holds the listener's ears: nothing is heard.
        muted = self.ticker.muted
        self.ticker.feed(events)
        # A reflex comes before anything else, heard over autobot's speech
        # too, and so does a home word called after the wake phrase.
        for event in events:
            kind = event.get("event")
            if kind == EVENT_REFLEX:
                self._reflex(event)
            elif kind == EVENT_TRANSCRIPT and event.get("kind") == KIND_REFLEX:
                self._home_call(event)
        for event in events:
            kind = event.get("event")
            if kind == EVENT_REFLEX:
                continue
            if kind == EVENT_WAKE:
                self._wake(str(event.get("phrase", "")))
            elif muted:
                continue
            elif kind == EVENT_TRANSCRIPT:
                self._heard(event)
            elif kind == EVENT_TURN:
                if not self.reflexes.drops(_stretch_id(event)):
                    self._turn(event)
            elif kind == EVENT_SCORE:
                stretch = _stretch_id(event)
                if stretch is not None:
                    self._stretch = stretch
        if not connected:
            self.ticker.down = True
            self._stretch = None
            self._transcript = None

    def _reflex(self, event: Event) -> None:
        """A `reflex` line: a barge-in when autobot is speaking, then the reflex's own."""
        from autobot.tui.reflex_actions import heard_from

        face = self.context
        heard = heard_from(event, face.clock())
        if heard is None:
            return
        if face.playing:
            # Heard over autobot's speech (EC-13): shown before the reflex acts.
            face.summary.add(BARGED_IN.format(phrase=heard.phrase))
            face.mark(MARK_BARGE_IN)
        self._reflex_active = face.clock()
        self.reflexes.take(self, event)

    def _calls_home(self, text: str) -> bool:
        """Whether `text` is a wake phrase and a home word, said alone: "autobot, go back"."""
        config = self.context.config
        wakes = [wake.phrase for wake in config.wake_phrases]
        return match_call(text, wakes, config.words.home) is not None

    def _home_call(self, event: Event) -> None:
        """A `transcript` line of kind `reflex`: "autobot, go back" goes home at once.

        The reflex listener hears every stretch, while autobot or Mother
        speaks too, so this is heard where a home word said alone is not:
        the control plane is always on. With nothing to leave it does
        nothing, and the wake it fired is never a session (`_wake`).
        """
        text = " ".join(str(event.get("text", "")).split())
        if not text or not self._calls_home(text):
            return
        if self.running or not self.at_home:
            self.go_home()

    def _heard(self, event: Event) -> None:
        text = " ".join(str(event.get("text", "")).split())
        stretch = _stretch_id(event)
        if stretch is None or not text:
            return
        if self._transcript == (stretch, text):
            # Another `text_match` phrase transcribed the same speech.
            return
        self._stretch = stretch
        self._transcript = (stretch, text)
        self._transcript_ended_at = _speech_ended_at(event, self.context.clock())

    def _turn(self, event: Event) -> None:
        """What the owner said in the session: the running experience hears it."""
        text = " ".join(str(event.get("text", "")).split())
        if text and self.experience is not None:
            self.context.heard.append(text)
            self.context.speech_ended_at = _speech_ended_at(event, self.context.clock())

    def _waking_transcript(self) -> str:
        """The transcript of the stretch that woke the listener; empty when none came yet."""
        if self._transcript is None or self._transcript[0] != self._stretch:
            return ""
        return self._transcript[1]

    def _woken_by_reflex(self) -> bool:
        """Whether the stretch that woke the listener was a reflex (EC-7), or a home call.

        "autobot, go back" has gone home already (`_home_call`): it begins
        no session either.
        """
        if self.reflexes.is_reflex(self._stretch):
            return True
        text = self._waking_transcript()
        if not text:
            return False
        config = self.context.config
        wakes = [wake.phrase for wake in config.wake_phrases]
        if match_reflex(text, wakes, config.reflexes) is not None:
            return True
        return self._calls_home(text)

    def _waking_words(self, phrase: str) -> str:
        """The words after `phrase` in the transcript that woke the listener.

        A reflex's words are never a command (EC-7): they give nothing.
        """
        text = self._waking_transcript()
        if not text or self._woken_by_reflex():
            return ""
        span = phrase_span(text, phrase)
        # "Hey autobot, echo this." -> "echo this."
        return text[span[1] :].lstrip(" ,;:.!?-").strip() if span else text

    def _wake(self, phrase: str) -> None:
        if self.experience is not None:
            # Shown on the ticker and the eyes. The words after the wake
            # phrase are heard, as the first wake's are: the listener never
            # makes a waking stretch a turn (EC-14).
            self.context.react("wake")
            words = "" if self.ticker.muted else self._waking_words(phrase)
            if words:
                self.context.heard.append(words)
                self.context.speech_ended_at = self._transcript_ended_at
            return
        face = self.context
        if self._woken_by_reflex():
            # A reflex said alone: no session begins for it, and the one the
            # listener opened on this wake is closed before anything is
            # routed (EC-7). The reflex itself does what it does.
            face.react("wake")
            face.close_session()
            return
        face.summary.clear()
        face.detail.clear()
        face.speech.clear()
        face.heard.clear()
        face.narrative.clear()
        face.mode_header = ""
        face.content.clear()
        self.at_home = False
        self._home_at = None
        words = self._waking_words(phrase)
        if words:
            face.heard.append(words)
            face.speech_ended_at = self._transcript_ended_at
        experience = self._make()
        self.experience = experience
        self.session_stretch = self._stretch
        face.reactions = experience.reactions
        face.react("wake")
        experience.start(face)
        self._finish_if_done()

    def tick(self) -> None:
        """One frame: the ticker moves; the tones, the asides and the experience run."""
        self.ticker.advance(self.context.clock())
        self._notice_server()
        self.context.tick_chimes()
        self.context.tick_asides()
        self.reflexes.tick(self)
        if self.experience is not None:
            self.experience.tick(self.context)
            self._finish_if_done()
        home_at = self._home_at
        if (
            home_at is not None
            and self.experience is None
            and self.context.clock() >= home_at
        ):
            self._home()
        self._pose = self.eyes.pose()
        self.publish_changes()

    # --- what the daemon publishes of the session (DK-6, DK-15) -------------------

    def state_name(self) -> str:
        """The session's state, as a page shows it: one of `STATES` (DK-15)."""
        from autobot.tui.tree_game import PHASE_COMMAND, PHASE_RUNNING

        face = self.context
        if face.playing:
            return STATE_SPEAKING
        if self.experience is None:
            return STATE_IDLE
        position = self.position
        if position.phase in (PHASE_COMMAND, PHASE_RUNNING):
            waiting = getattr(self.experience, "progress", None)
            if callable(waiting):
                stage = waiting(face).stage
                if stage == "composing":
                    return STATE_COMPOSING
                if stage in ("listening", "done"):
                    return STATE_LISTENING
            return STATE_THINKING
        return STATE_LISTENING

    def current(self) -> dict[str, dict[str, Any]]:
        """What the session looks like now, as events by name: what a page draws.

        A page or a reader that has just connected is sent these, and gets
        nothing of the session's past beyond what its panels hold (DK-15).
        """
        from autobot.tui.tree_game import PHASE_RUNNING

        face = self.context
        position = self.position
        mother = position.node == AGENT_MOTHER and position.phase == PHASE_RUNNING
        watch = face.seams.watch
        detail = list(face.detail.lines)[-PUBLISHED_DETAIL_LINES:]
        ears = self.ears()
        events: dict[str, dict[str, Any]] = {
            "state": {"state": self.state_name()},
            "position": {
                "level": position.level,
                "node": position.node,
                "phase": position.phase,
                "tier": position.tier,
            },
            # Tier 1 is autobot, Tier 2 Mother: her mode, and her voice (MO-11).
            "tier": {
                "tier": 2 if mother else 1,
                "persona": PERSONA_MOTHER if mother else PERSONA_REFLEX,
            },
            "summary": {
                "lines": [
                    {"text": line.text, "trouble": line.trouble}
                    for line in list(face.summary.lines)[-PUBLISHED_SUMMARY_LINES:]
                ]
            },
            "detail": {"lines": detail},
            "skills": {
                "skills": [
                    {
                        "key": skill.key,
                        "action": skill.action,
                        "label": skill.label,
                        "phrase": skill.label.split(" / ")[0],
                        "disabled": skill.disabled,
                        "heard": skill.heard,
                        "ready": skill.ready,
                        "spoken": skill.spoken,
                        "why": skill.why,
                    }
                    for skill in self.skills()
                ]
            },
            # Whether autobot hears a word said alone in the session now, and
            # why not: the deck says it, and greys the skills it holds back.
            "ears": {"active": ears.session, "on": ears.on, "why": ears.why},
            "mark": {"mark": self.mark},
            # Whether the screen is at home: a screen that holds an agent's
            # view lets it go when this comes back true.
            "home": {"home": self.at_home},
            "reflex_status": {
                "lines": [
                    {"text": line.text, "trouble": line.trouble}
                    for line in self.reflex_status()
                ]
            },
            "mother": {
                "narrative": list(face.narrative),
                "content": list(face.content),
                "mode": face.mode_header,
            },
            "server": {
                "state": watch.state if watch is not None else "off",
                "reason": watch.reason if watch is not None else "",
            },
            "speaking": {"on": face.playing},
            # The eyes, as they stand: a screen that mirrors the session draws them.
            "pose": {
                "across": self._pose.across,
                "level": self._pose.level,
                "lid": self._pose.lid,
            },
            # The rows the face measures, as it words them (DK-27).
            "measure": {
                "lines": [line for line in detail if line.startswith(MEASURED_PREFIXES)]
            },
            "fallback": {
                "reason": next(
                    (
                        line.removeprefix(FALLBACK_PREFIX)
                        for line in reversed(detail)
                        if line.startswith(FALLBACK_PREFIX)
                    ),
                    "",
                )
            },
        }
        return events

    def publish_changes(self) -> None:
        """Publish each part of the session that is not as it was last published."""
        face = self.context
        if face._publish is None:
            return
        for name, payload in self.current().items():
            if self._published.get(name) != payload:
                self._published[name] = payload
                face.publish({"event": name, **payload})
        if face.playing:
            # The mouth, for a screen that cannot follow the samples itself.
            face.publish({"event": "mouth", "level": round(face.mouth.level(), 1)})

    # --- the game screen's reflex lines (EC-19) -----------------------------------

    @property
    def mark(self) -> str:
        """The mark over the protagonist now: a barge-in, a cancel or an aside."""
        return self.context.shown_mark

    def skills(self) -> list[Skill]:
        """What the skills panel lists (FS-16): each reflex in order, Cancel, then Go back.

        A skill is disabled while it is switched off on the context, or by
        the running experience's `disabled_skills`. The reflex heard is
        `heard` while `reflex_status` shows it. Cancel is the `[words]`
        global action keywords, labelled `cancel` when there are none, and
        Go back the home words, labelled `go back` when there are none. Go
        back is never switched off: it always ends the session.
        """
        face = self.context
        off = face._disabled_skills | self._experience_disabled_skills()
        last = self.reflexes.last
        heard = last.action if last is not None and self.reflex_status() else None
        ears = self.ears()
        # A word said alone is heard only while the ears are on. Cancel is
        # also not heard while the running agent does not listen (AG-15).
        cancel_why = ears.why
        agent = self._running_agent()
        if not cancel_why and agent is not None and not agent.listening:
            cancel_why = EARS_NOT_LISTENING.format(agent=agent.name)
        skills = [
            Skill(
                key=reflex_skill(reflex.action),
                kind=SKILL_REFLEX,
                label=reflex.phrase,
                action=reflex.action,
                disabled=reflex_skill(reflex.action) in off,
                heard=reflex.action == heard,
                ready=self._reflex_ready(reflex.action),
            )
            for reflex in face.config.reflexes
        ]
        keywords = face.config.words.actions
        skills.append(
            Skill(
                key=SKILL_CANCEL,
                kind=SKILL_CANCEL,
                label=" / ".join(keywords) if keywords else CANCEL_LABEL,
                action=SKILL_CANCEL,
                disabled=SKILL_CANCEL in off,
                ready=self.running,
                spoken=not cancel_why,
                why=cancel_why,
            )
        )
        home = face.config.words.home
        skills.append(
            Skill(
                key=SKILL_HOME,
                kind=SKILL_HOME,
                label=" / ".join(home) if home else HOME_LABEL,
                action=SKILL_HOME,
                ready=self.running or not self.at_home,
                spoken=ears.on or not ears.session,
                why=ears.why,
            )
        )
        return skills

    def ears(self) -> Ears:
        """Whether a word said alone in the session is heard now, and why not.

        Off while autobot or Mother speaks, since the listener does not take
        what is said over the face's own sound for a turn (EC-13). What is
        still heard is the wake phrase followed by a reflex or
        a home word: `why` names them. With no session it is off with no
        reason: the wake phrase begins one.
        """
        from autobot.tui.tree_game import PHASE_RUNNING

        face = self.context
        if self.experience is None:
            return Ears(session=False, on=False)
        if self.ticker.muted or face.playing:
            position = self.position
            mother = position.node == AGENT_MOTHER and position.phase == PHASE_RUNNING
            who = WHO_MOTHER if mother else WHO_AUTOBOT
            why = f"{EARS_SPEAKING.format(who=who)} {self._calls_instead()}"
            return Ears(True, False, why.strip())
        return Ears(session=True, on=True)

    def _calls_instead(self) -> str:
        """What is heard when a word said alone is not: `Say "autobot, go back" or ...`."""
        config = self.context.config
        wake = config.wake_phrases[0].phrase
        calls = [f"{wake}, {word}" for word in config.words.home[:1]]
        calls += [
            f"{wake}, {reflex.phrase}"
            for reflex in config.reflexes
            if reflex.action == REFLEX_CANCEL
        ][:1]
        if not calls:
            return ""
        return EARS_SAY.format(calls=EARS_OR.join(f'"{call}"' for call in calls))

    def _running_agent(self) -> AgentConfig | None:
        """The definition of the agent running in the session; None before one runs."""
        from autobot.tui.tree_game import PHASE_RUNNING

        position = self.position
        if self.experience is None or position.phase != PHASE_RUNNING:
            return None
        try:
            return self.context.config.agent(position.node)
        except KeyError:
            return None

    def _reflex_ready(self, action: str) -> bool:
        """Whether the reflex that runs `action` would do anything now."""
        face = self.context
        if action in (REFLEX_CANCEL, REFLEX_PROGRESS):
            return self.running
        if action == REFLEX_QUIET:
            return self.running or face.playing
        if action == REFLEX_REPEAT:
            return bool(face.last_summary)
        if action == REFLEX_SERVER:
            return face.seams.watch is not None
        if action in MODE_REFLEX_ACTIONS:
            # They set the standing mode, so they always have something to do.
            return True
        if action in SESSION_REFLEX_ACTIONS:
            # They act on Mother's session and on no other (TT-8, DK-33).
            agent = self._running_agent()
            return agent is not None and agent.name == AGENT_MOTHER
        return True

    def _experience_disabled_skills(self) -> set[str]:
        """The keys the running experience's `disabled_skills` names; empty when idle."""
        keys = getattr(self.experience, "disabled_skills", None)
        if not isinstance(keys, set | frozenset | list | tuple):
            return set()
        return {key for key in keys if isinstance(key, str)}

    def reflex_status(self) -> list[SummaryLine]:
        """The reflex heard last and its rows over budget.

        Empty before one is heard, and `REFLEX_SHOWN_SECONDS` after it was
        taken. Each row over its EC-16 budget is one line of trouble.
        """
        from autobot.tui.reflex_actions import ROW_RECOGNISED

        heard = self.reflexes.last
        active = self._reflex_active
        face = self.context
        if (
            heard is None
            or active is None
            or face.clock() - active > REFLEX_SHOWN_SECONDS
        ):
            return []
        # The rows measured since the last reflex was recognised are its own.
        timings = list(self.reflexes.timings)
        starts = [i for i, t in enumerate(timings) if t.row == ROW_RECOGNISED]
        rows = timings[starts[-1] :] if starts else []
        seconds = rows[0].seconds if rows else heard.latency
        lines = [
            SummaryLine(
                REFLEX_HEARD.format(
                    phrase=heard.phrase, action=heard.action, seconds=seconds
                )
            )
        ]
        lines += [
            SummaryLine(
                OVER_BUDGET.format(
                    action=row.action,
                    row=row.row,
                    seconds=row.seconds,
                    budget=row.budget,
                ),
                trouble=True,
            )
            for row in rows
            if row.over
        ]
        return lines

    def next_frame(self) -> float:
        """Seconds until the next frame is wanted: when the ticker's next column is due."""
        return self.ticker.due(self.context.clock())

    def _notice_server(self) -> None:
        """React when the inference server has come or gone (IS-23)."""
        watch = self.context.seams.watch
        if watch is None:
            return
        line = self._server_notice.changed(watch)
        if not line:
            return
        self.ticker.note(line)
        self.context.publish({"event": "note", "text": line})
        # The eyes are an experience's while one runs: the ticker says it then.
        if self.experience is None:
            self.eyes.play("notice")

    def _finish_if_done(self) -> None:
        experience = self.experience
        if experience is not None and experience.done:
            self.experience = None
            self.context.reactions = None
            self.context._disabled_skills.clear()
            self.context.chime(VERB_CLOSE)
            # The answer stays for the linger of what ran, then goes home.
            linger = getattr(experience, "linger_seconds", ENDED_LINGER_SECONDS)
            if isinstance(linger, bool) or not isinstance(linger, int | float):
                linger = ENDED_LINGER_SECONDS
            self._linger(float(linger))


def _speech_ended_at(event: Event, arrived: float) -> float:
    """When the owner stopped speaking the line of `event`, on the face's clock.

    The line's arrival less its `latency_ms`, the time the listener measured
    from the stretch's last voiced frame to the publish (MO-12). A line that
    carries none is taken to have ended when it arrived.
    """
    latency = event.get("latency_ms")
    if isinstance(latency, bool) or not isinstance(latency, int | float) or latency < 0:
        return arrived
    return arrived - latency / 1000.0


def _stretch_id(event: Event) -> int | None:
    value = event.get("stretch")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value
