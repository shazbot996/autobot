"""The daemon's sessions: one for the room, one for each device (DK-3, DK-9). No drawing.

A `Session` is the face's own model (`autobot.tui.face.FaceModel`) with its
router, its agents and its speakers, under a key: `room`, heard by the NUC's
microphone and spoken on its speaker, or a device's normalised MAC address,
heard through the relay and spoken on the device. Nothing of one session is
another's: its conversation, its tones, its position on the tree and
its requests in flight are its own, and a reflex acts on the session of the
source it was heard from (DK-18).

`Sessions` holds them by key and runs them on the daemon's one loop, as the
interface ticks one model per frame: nothing of a session runs on two
threads (plan choice 16). The pages' sockets and the HTTPS server are on
threads of their own and only ever hand over: a new page is queued by
`arrive`, and taken on the loop.

**A device's page.** One live page per device: a second page of the same
device takes the session over, and the first is told `taken-over` and
closed (DK-9). A page that goes away leaves its session standing for
`LEASE_SECONDS`, the listener's lease, so a reconnection finds it; after
that the session is ended as idle. What a page sends:

- binary: one listener frame, passed on by the relay (`autobot.daemon.relay`);
- `mic` on or off: the relay's link to the listener is opened or closed, so
  capture is only ever what the page has switched on and can see (DK-14);
- `tap`: the session begins as on a wake (DK-14);
- `home`: the Home button: the session ends, whatever runs, and the screen
  goes home to the map (`FaceModel.go_home`);
- `say`: a skill was tapped: its phrase is put to the session as the word
  said would be (DK-33; plan choice 11), with the skill's `key` when the
  page sends it. A tapped reflex acts at once, as a spoken one does, Cancel is the
  keyword (one level back) even where a reflex has the same phrase, and Go
  back is the Home button;
- `played`: a spoken line's playback has ended, with its measured length;
- `pong`: the answer to a `ping`, which gives the round trip (DK-27).

**What a device is not offered.** The camera agent opens a window on the
NUC's own screen: it is left out of a device session's tree, its routes
and its agents, and stays in the room's (DK-32).

Nothing here is written to disk, and the daemon's log is given no audio,
no transcript and no conversation (DK-36).
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from autobot.agents.base import Agent
from autobot.agents.registry import AGENTS
from autobot.agents.response import Response
from autobot.agents.tree import build_tree
from autobot.agents.words import home_word
from autobot.config import AGENT_MOTHER, ROOM, AgentConfig, Config, DeviceConfig
from autobot.daemon.device_audio import DeviceAudio
from autobot.daemon.devices import LOCAL_MAC, Seen
from autobot.daemon.events import DaemonPublisher, tree_event
from autobot.daemon.kitchen_api import (
    BUSY,
    TURN_PLAN,
    KitchenEvents,
    KitchenTurn,
    TurnBusy,
)
from autobot.daemon.projection import project
from autobot.daemon.relay import RelayError, SourceLink
from autobot.daemon.scratch import Scratch
from autobot.kitchen.models import Asker
from autobot.reflexes import match_reflex
from autobot.tones import VERB_OPEN
from autobot.tui.audio import AudioBackend, Clip
from autobot.tui.face import SKILL_CANCEL, SKILL_HOME, FaceModel, Seams, reflex_skill
from autobot.tui.router import Router
from autobot.tui.runner import FunctionTask, Runner

# How long a device's session stands after its page has gone (DK-9): the
# listener's lease.
LEASE_SECONDS = 30.0
# How often a page is pinged, for the round trip (DK-27).
PING_SECONDS = 5.0
# The agents a device is not offered: they act on the NUC's own screen (DK-32).
ROOM_ONLY_AGENTS = frozenset({"camera"})
# The events a page is not sent: they are for a screen that plays no audio.
NOT_FOR_A_PAGE = frozenset({"mouth", "speaking", "mother", "pose"})
# What the listener publishes of a source that its session passes on: what
# was said in the session, always; and what a ticker shows, unless the
# session held the listener's ears when it came (FS-12).
PASSED_ON = ("turn", "reflex")
PASSED_ON_UNLESS_HELD = ("transcript", "score", "wake")
# Who a tapped skill's words are said to have been transcribed by.
TRANSCRIBER_DECK = "deck"
# And a kitchen page's turn's (KW-6).
TRANSCRIBER_KITCHEN = "kitchen"
# The words a kitchen page's turn is put to Mother with (KW-6, plan choice 7).
PLAN_TEXT = "plan my week starting {start}"
ASK_TEXT = "about the week starting {start}: {text}"
ASK_DATE_TEXT = "about {date}, in the week starting {start}: {text}"
# How long a kitchen turn may run before it is called failed, in seconds.
KITCHEN_TURN_SECONDS = 300.0
TURN_TOO_LONG = "Mother did not finish the turn"
# What a planning turn fails with while the inference server is away (KA-2).
KITCHEN_AWAY = "I cannot reach the kitchen now."
TURN_ENDED = "the session ended before Mother answered"
NOT_LISTED = "this device is no longer on the list"

EVENT_HELLO = "hello"
EVENT_TAKEN_OVER = "taken-over"
EVENT_PING = "ping"
EVENT_RTT = "rtt"
EVENT_LEVEL = "level"
EVENT_LISTENER = "listener"
EVENT_ERROR = "error"


class Page(Protocol):
    """A device's page, as the session uses its socket; a fake in the tests."""

    on_binary: Callable[[bytes], None] | None

    def send_json(self, data: Mapping[str, Any]) -> None: ...

    def send_binary(self, data: bytes) -> None: ...

    def receive(self) -> Any: ...

    def close(self, code: int = 1000) -> None: ...

    @property
    def closed(self) -> bool: ...


class SessionServices(Protocol):
    """What the daemon gives every session: the seams the interface's services build."""

    @property
    def runner(self) -> Runner: ...

    @property
    def repo(self) -> Path: ...

    @property
    def models_root(self) -> Path: ...

    @property
    def hostname(self) -> str: ...

    @property
    def clock(self) -> Callable[[], float]: ...

    @property
    def spawn(self) -> Callable[[Callable[[], object]], FunctionTask]: ...

    @property
    def voice(self) -> Callable[[str, str, Path], Clip]: ...

    def room_audio(self) -> AudioBackend: ...

    def seams(self) -> Seams: ...


def device_config(config: Config) -> Config:
    """`config` as a device session reads it: without the agents that are the room's (DK-32)."""
    return replace(
        config,
        routes=tuple(
            route for route in config.routes if route.agent not in ROOM_ONLY_AGENTS
        ),
    )


def device_agents() -> dict[str, Agent]:
    """The agents a device session routes to: all but the room's own."""
    return {
        name: agent for name, agent in AGENTS.items() if name not in ROOM_ONLY_AGENTS
    }


class Session:
    """One session: a face model under a key, and, for a device, its page."""

    def __init__(
        self,
        key: str,
        config: Config,
        services: SessionServices,
        publisher: DaemonPublisher,
        scratch: Scratch,
        *,
        label: str = "",
        person: str = "",
        audio: AudioBackend,
        agents: Mapping[str, Agent] | None = None,
        sources_path: Path | None = None,
    ) -> None:
        self.key = key
        self.label = label
        self.person = person
        self.config = config
        self._publisher = publisher
        self._scratch = scratch
        self._clock = services.clock
        self._sources_path = sources_path
        self.audio = audio
        self.page: Page | None = None
        # When the page went away, on the clock; None while it is there, and
        # for the room, which has none.
        self.gone_at: float | None = None
        self.link: SourceLink | None = None
        self._pinged: tuple[int, float] | None = None
        self._ping_at = 0.0
        self._pings = 0
        self.rtt_ms: float | None = None
        self._level = 0.0
        # The skills tapped so far: each is a stretch of its own.
        self._taps = 0
        self.model = FaceModel(
            config,
            experience=lambda: Router(agents),
            audio=audio,
            runner=services.runner,
            render=services.voice,
            spawn=services.spawn,
            repo=services.repo,
            models_root=services.models_root,
            hostname=services.hostname,
            clock=services.clock,
            seams=services.seams(),
            source=key,
            person=person,
            publish=self.publish,
        )
        face = self.model.context
        # What is said in a session is voice, whichever microphone heard it (KA-13).
        face.seams.kitchen_asker = self.asker()
        face.scratch = lambda: scratch.directory_of(key)
        face.project = self.project
        without = () if key == ROOM else ROOM_ONLY_AGENTS
        self.tree = tree_event(build_tree(config, without))
        self._was_running = False

    @property
    def is_room(self) -> bool:
        return self.key == ROOM

    # --- what the session publishes ---------------------------------------------

    def publish(self, event: Mapping[str, Any]) -> None:
        """One event of the session: to the daemon's socket, and to its page."""
        self._publisher.publish(event, self.key)
        page = self.page
        if page is not None and event.get("event") not in NOT_FOR_A_PAGE:
            page.send_json({**event, "session": self.key})

    def project(
        self, response: Response, definition: AgentConfig | None
    ) -> list[dict[str, Any]]:
        """What `response` shows on the deck; a refused item is one detail line (DK-30)."""
        items, refused = project(response, definition, self.key, self._scratch.path)
        for line in refused:
            self.model.detail.append(line)
        return items

    def greeting(self) -> list[dict[str, Any]]:
        """What a reader that has just come is told: the tree, and the session as it stands."""
        current = self.model.current()
        return [
            self.tree,
            *({"event": name, **payload} for name, payload in current.items()),
        ]

    # --- the page -------------------------------------------------------------------

    def attach(self, page: Page) -> None:
        """A page of this device has connected: it takes the session (DK-9)."""
        old = self.page
        if old is not None and old is not page:
            old.send_json({"event": EVENT_TAKEN_OVER, "session": self.key})
            old.close()
        self._close_link()
        self.page = page
        self.gone_at = None
        if isinstance(self.audio, DeviceAudio):
            self.audio.page = page
        audio = self.config.audio
        page.send_json(
            {
                "event": EVENT_HELLO,
                "session": self.key,
                "label": self.label,
                "person": self.person,
                "sample_rate": audio.sample_rate,
                "frame_samples": audio.frame_samples,
            }
        )
        for event in self.greeting():
            if event.get("event") not in NOT_FOR_A_PAGE:
                page.send_json({**event, "session": self.key})
        self._ping_at = self._clock()

    def detach(self) -> None:
        """The page has gone: the session stands for the lease, and hears nothing meanwhile."""
        self._close_link()
        self.page = None
        self.gone_at = self._clock()
        if isinstance(self.audio, DeviceAudio):
            self.audio.detach()

    def _close_link(self) -> None:
        if self.link is not None:
            self.link.close()
            self.link = None
        if self.page is not None:
            self.page.on_binary = None

    def _mic(self, on: bool) -> None:
        """The page switched its microphone: open or close the relay's link (DK-14)."""
        page = self.page
        if not on or page is None or self._sources_path is None:
            self._close_link()
            return
        if self.link is not None:
            return
        link = SourceLink(self._sources_path, self.key, self.config.audio.frame_samples)
        try:
            link.connect()
        except RelayError as error:
            page.send_json(
                {"event": EVENT_ERROR, "session": self.key, "message": str(error)}
            )
            return
        # A recording agent hears the device's owner through the same frames.
        link.on_frame = self.model.mic.capture.feed
        self.link = link

        def relay(message: bytes) -> None:
            link.send(message)

        page.on_binary = relay

    def _take(self, message: Mapping[str, Any]) -> None:
        """One JSON message of the page."""
        kind = message.get("event")
        if kind == "mic":
            self._mic(message.get("on") is True)
        elif kind == "tap":
            self.wake_by_touch()
        elif kind == "home":
            self.home()
        elif kind == "say":
            text, key = message.get("text"), message.get("key")
            if isinstance(text, str) and text.strip():
                self.say(text, key if isinstance(key, str) else "")
        elif kind == "played":
            line, seconds = message.get("id"), message.get("seconds")
            if isinstance(self.audio, DeviceAudio) and isinstance(line, int):
                measured = float(seconds) if isinstance(seconds, int | float) else 0.0
                self.audio.played(line, measured)
        elif kind == "pong":
            pinged = self._pinged
            if pinged is not None and message.get("id") == pinged[0]:
                self._pinged = None
                self.rtt_ms = round((self._clock() - pinged[1]) * 1000.0, 1)
                self.publish({"event": EVENT_RTT, "ms": self.rtt_ms})

    # --- what a touch does (DK-14, DK-33) -----------------------------------------------

    def wake_by_touch(self) -> None:
        """Begin the session as a wake does; nothing when one is running."""
        if self.model.running:
            return
        # No words were said: nothing heard before the touch is a command.
        self.model._transcript = None
        phrase = self.config.wake_phrases[0].phrase
        self.publish({"event": "wake", "phrase": phrase, "kind": "tap"})
        self.model._wake(phrase)

    def home(self) -> None:
        """The Home button: end whatever runs and take the screen home, now."""
        self.model.go_home()

    def asker(self) -> Asker:
        """Who a spoken write of this session is journalled as (KA-13)."""
        return Asker(source="voice", person=self.person, device=self.key)

    def kitchen_say(self, text: str) -> None:
        """A kitchen page's turn, put to Mother by name (KW-6, plan choice 7).

        A session that is not running is begun as a touch begins one, and
        the words go to Mother as the `mother` rule sends them; one that is
        running hears them as its next turn.
        """
        words = " ".join(text.split())
        if not self.model.running:
            self.wake_by_touch()
            route = next(
                (r for r in self.config.routes if r.agent == AGENT_MOTHER), None
            )
            if route is not None:
                words = f"{route.command}, {words}"
        self._taps += 1
        self.model._turn(
            {
                "event": "turn",
                "stretch": -self._taps,
                "text": words,
                "transcriber": TRANSCRIBER_KITCHEN,
                "latency_ms": 0,
                "source": self.key,
            }
        )

    def say(self, text: str, key: str = "") -> None:
        """A tapped skill's phrase, put to the session as the word said would be.

        A reflex's phrase is a reflex, heard as the listener hears one, and
        it acts at once; any other is a turn of the session, so it meets the same keyword check and the same cascade
        (plan choice 11). `key` is the skill's, when the page sends it: the
        Cancel skill is then always the keyword, and Go back goes home.
        """
        words = " ".join(text.split())
        if key == SKILL_HOME or (not key and home_word(words, self.config)):
            self.home()
            return
        wake = self.config.wake_phrases[0].phrase
        reflex = (
            None
            if key == SKILL_CANCEL
            else next(
                (r for r in self.config.reflexes if reflex_skill(r.action) == key),
                None,
            )
            or match_reflex(f"{wake} {words}", [wake], self.config.reflexes)
        )
        # A stretch of its own, below the listener's, which count up from 1.
        self._taps += 1
        stretch = -self._taps
        if reflex is not None:
            event: dict[str, Any] = {
                "event": "reflex",
                "stretch": stretch,
                "phrase": reflex.phrase,
                "action": reflex.action,
                "latency_ms": 0,
                "tapped": True,
            }
        else:
            # A turn of the session. It is heard even while autobot speaks
            # and the listener's ears are held: a touch is not his own voice.
            self.model._turn(
                {
                    "event": "turn",
                    "stretch": stretch,
                    "text": words,
                    "transcriber": TRANSCRIBER_DECK,
                    "latency_ms": 0,
                    "source": self.key,
                }
            )
            return
        self.model.feed([{**event, "source": self.key}])

    # --- each pass of the loop ---------------------------------------------------------------

    def feed(self, events: Sequence[Mapping[str, Any]], connected: bool) -> None:
        """The listener's events of this session's source, and whether its stream is up."""
        mine = [
            dict(event) for event in events if event.get("source", ROOM) == self.key
        ]
        held = self.model.ticker.muted
        self.model.feed(mine, connected=connected)
        for event in mine:
            kind = event.get("event")
            if kind in PASSED_ON or (kind in PASSED_ON_UNLESS_HELD and not held):
                self.publish(
                    {key: value for key, value in event.items() if key != "source"}
                )

    def tick(self) -> None:
        """One pass: the page's messages, the session's frame, the speech on its way."""
        page = self.page
        if page is not None:
            if page.closed:
                self.detach()
            else:
                self._read(page)
        running = self.model.running
        if running and not self._was_running and not self.is_room:
            # A device is acknowledged by the daemon, on the device, with
            # the open tone (WW-8).
            self.model.context.chime(VERB_OPEN)
        if not running and self._was_running:
            # Back at the root: what the session showed is gone (DK-31).
            self._scratch.remove(self.key)
        self._was_running = running
        self.model.tick()
        if isinstance(self.audio, DeviceAudio):
            self.audio.tick()
        self._ping()
        self._echo_level()

    def _read(self, page: Page) -> None:
        while True:
            message = page.receive()
            if message is None:
                return
            if getattr(message, "kind", "") != "text":
                continue
            data = _json(getattr(message, "data", ""))
            if data is not None:
                self._take(data)

    def _ping(self) -> None:
        page = self.page
        now = self._clock()
        if page is None or now - self._ping_at < PING_SECONDS:
            return
        self._ping_at = now
        self._pings += 1
        self._pinged = (self._pings, now)
        page.send_json({"event": EVENT_PING, "session": self.key, "id": self._pings})

    def _echo_level(self) -> None:
        """The page's own microphone level, echoed (DK-15)."""
        link, page = self.link, self.page
        level = round(link.level, 3) if link is not None else 0.0
        if page is not None and level != self._level:
            self._level = level
            page.send_json(
                {"event": EVENT_LEVEL, "session": self.key, "peak": level, "rms": level}
            )

    def end(self) -> None:
        """End the session for good: its page, its link, its sound and its scratch."""
        self.model.context.stop()
        self.model.end_session()
        self._close_link()
        page, self.page = self.page, None
        if page is not None:
            page.close()
        self._scratch.remove(self.key)


def _last_trouble(face: Any, default: str) -> str:
    """The newest trouble line of a session's summary, or `default`."""
    lines = [line.text for line in face.summary.lines if line.trouble]
    return lines[-1] if lines else default


def _json(text: object) -> dict[str, Any] | None:
    import json

    if not isinstance(text, str):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


@dataclass
class _Asked:
    """A kitchen turn the web server's thread asked for, for the loop to take."""

    turn: KitchenTurn
    person: str
    start_date: date
    on: date | None
    text: str
    # The page's face, `web` or `display`: the tag of the turn's writes (KA-13).
    source: str = "web"
    # On the loop: when it was put to the session, and what Mother had said by then.
    put_at: float | None = None
    said: int = 0
    # How long her conversation was when it was put.
    messages: int = 0


class KitchenTurns:
    """The kitchen pages' turns through Mother: one at a time per device (KW-6).

    `start` is called on the web server's thread and only queues; `Sessions`
    takes the turn on the daemon's loop.
    """

    def __init__(self, events: KitchenEvents) -> None:
        self._events = events
        self._lock = threading.Lock()
        self._running: dict[str, _Asked] = {}
        self._asked: queue.SimpleQueue[_Asked] = queue.SimpleQueue()
        self._count = 0

    def start(
        self,
        kind: str,
        device: str,
        person: str,
        start_date: date,
        on: date | None,
        text: str,
        source: str = "web",
    ) -> str:
        with self._lock:
            if device in self._running:
                raise TurnBusy(BUSY)
            self._count += 1
            turn = KitchenTurn(
                id=f"turn-{self._count}",
                kind=kind,
                device=device,
                events=self._events,
                on_over=self._over,
            )
            asked = _Asked(turn, person, start_date, on, text, source)
            self._running[device] = asked
        self._asked.put(asked)
        return turn.id

    def _over(self, turn: KitchenTurn) -> None:
        with self._lock:
            self._running.pop(turn.device, None)

    def take(self) -> list[_Asked]:
        """The turns asked for since the last pass."""
        taken: list[_Asked] = []
        while True:
            try:
                taken.append(self._asked.get_nowait())
            except queue.Empty:
                return taken

    def running(self) -> list[_Asked]:
        with self._lock:
            return list(self._running.values())


class Sessions:
    """Every session, by key, run on the daemon's one loop."""

    def __init__(
        self,
        config: Config,
        services: SessionServices,
        publisher: DaemonPublisher,
        scratch: Scratch,
        *,
        sources_path: Path | None = None,
        seen: Callable[[], Sequence[Seen]] = lambda: (),
        kitchen_events: KitchenEvents | None = None,
    ) -> None:
        self.config = config
        # The kitchen pages' turns (KW-6): asked on a web thread, taken here.
        self.kitchen_turns = KitchenTurns(kitchen_events or KitchenEvents())
        self._services = services
        self._publisher = publisher
        self._scratch = scratch
        self._sources_path = sources_path
        self._seen = seen
        self._clock = services.clock
        # The pages the web server's threads have handed over, taken on the loop.
        self._arrivals: queue.SimpleQueue[tuple[Page, DeviceConfig]] = (
            queue.SimpleQueue()
        )
        self._listener_up: bool | None = None
        self.room = Session(
            ROOM,
            config,
            services,
            publisher,
            scratch,
            label="the room",
            audio=services.room_audio(),
        )
        self._sessions: dict[str, Session] = {ROOM: self.room}
        publisher.greeting = self._greeting
        self._status: dict[str, Any] = {}
        self._note_status()

    def __iter__(self) -> Any:
        return iter(self._sessions.values())

    def get(self, key: str) -> Session | None:
        return self._sessions.get(key)

    def _greeting(self) -> list[str]:
        """What a new reader of the daemon's socket is sent: the room, as it stands."""
        return [self._publisher.line(event, ROOM) for event in self.room.greeting()]

    # --- pages -------------------------------------------------------------------

    def arrive(self, page: Page, device: DeviceConfig) -> None:
        """A page's socket is open: called on the web server's thread, taken on the loop."""
        self._arrivals.put((page, device))

    def connect(self, page: Page, device: DeviceConfig) -> Session:
        """Give `device`'s page its session: the one it has, or a new one (DK-9)."""
        session = self._session_of(device)
        session.attach(page)
        return session

    def _session_of(self, device: DeviceConfig) -> Session:
        """The device's session: the one it has, or a new one with no page yet."""
        key = device.key
        session = self._sessions.get(key)
        if session is None:
            audio = DeviceAudio(self.config.audio.output_device, self._clock)
            session = Session(
                key,
                device_config(self.config),
                self._services,
                self._publisher,
                self._scratch,
                label=device.label,
                person=device.person,
                audio=audio,
                agents=device_agents(),
                sources_path=self._sources_path,
            )
            face = session.model.context
            audio._line = lambda: face.saying
            self._sessions[key] = session
        return session

    # --- the kitchen pages' turns (KW-6) ---------------------------------------------

    def _kitchen_pass(self) -> None:
        """Put each turn asked for to Mother, and end each one she has answered."""
        now = self._clock()
        for asked in self.kitchen_turns.take():
            self._put_turn(asked, now)
        for asked in self.kitchen_turns.running():
            turn = asked.turn
            if turn.over or asked.put_at is None:
                continue
            session = self._sessions.get(turn.device)
            if session is None:
                turn.failed(TURN_ENDED)
                continue
            if session.page is None:
                # It has no page of the deck: the turn keeps its session alive.
                session.gone_at = now
            face = session.model.context
            agent = getattr(session.model.experience, "agent", None)
            answered = len(face.narrative) > asked.said
            stage = getattr(agent, "stage", "")
            messages = getattr(agent, "messages", [])
            # Her last word of this turn was a call for tools, and she has stopped.
            stopped = len(messages) > asked.messages and bool(
                getattr(messages[-1], "tool_calls", ())
            )
            if answered and stage in ("listening", "done"):
                # Mother has answered: her narrative is the turn's summary.
                # The kitchen tools reported each slot as they wrote it.
                turn.done(face.narrative[-1])
            elif stopped and stage == "listening":
                # She stopped without an answer: the rounds ran out, or a
                # tool could not be run. What was written stays written.
                turn.failed(_last_trouble(face, TURN_ENDED))
            elif not session.model.running:
                turn.failed(
                    face.narrative[-1] if answered else _last_trouble(face, TURN_ENDED)
                )
            elif now - asked.put_at >= KITCHEN_TURN_SECONDS:
                turn.failed(TURN_TOO_LONG)
            if turn.over:
                face.seams.kitchen_turn = None
                # What is said in the session after the turn is voice again (KA-13).
                face.seams.kitchen_asker = session.asker()

    def _put_turn(self, asked: _Asked, now: float) -> None:
        turn = asked.turn
        device = self.config.device(turn.device)
        if device is None:
            turn.failed(NOT_LISTED)
            return
        session = self._session_of(device)
        if session.page is None:
            session.gone_at = now
        start = asked.start_date.isoformat()
        if turn.kind == TURN_PLAN:
            text = PLAN_TEXT.format(start=start)
        elif asked.on is not None:
            text = ASK_DATE_TEXT.format(
                date=asked.on.isoformat(), start=start, text=asked.text
            )
        else:
            text = ASK_TEXT.format(start=start, text=asked.text)
        face = session.model.context
        watch = face.seams.watch
        if turn.kind == TURN_PLAN and (watch is None or not watch.ready("chat")):
            # Planning needs the tools, and the tools need the inference
            # server: no model is asked while it is away (KA-2).
            turn.started()
            turn.failed(KITCHEN_AWAY)
            return
        face.seams.kitchen_turn = turn
        # The turn's writes are the page's: its face, its person, its device (KA-13).
        face.seams.kitchen_asker = Asker(asked.source, asked.person, turn.device)
        asked.said = len(face.narrative) if session.model.running else 0
        agent = getattr(session.model.experience, "agent", None)
        running = session.model.running
        asked.messages = len(getattr(agent, "messages", ())) if running else 0
        asked.put_at = now
        session.kitchen_say(text)
        turn.started()

    # --- each pass ------------------------------------------------------------------

    def feed(self, events: Sequence[Mapping[str, Any]], connected: bool = True) -> None:
        """The listener's events since the last pass, each to its source's session."""
        if connected != self._listener_up:
            self._listener_up = connected
            for session in self._sessions.values():
                session.publish(
                    {"event": EVENT_LISTENER, "state": "up" if connected else "down"}
                )
        for session in self._sessions.values():
            session.feed(events, connected)

    def tick(self) -> None:
        """One pass of the loop: new pages, every session's frame, the leases."""
        while True:
            try:
                page, device = self._arrivals.get_nowait()
            except queue.Empty:
                break
            self.connect(page, device)
        self._kitchen_pass()
        now = self._clock()
        for key, session in list(self._sessions.items()):
            session.tick()
            gone = session.gone_at
            if not session.is_room and gone is not None and now - gone >= LEASE_SECONDS:
                # Its page stayed away: the session ends as idle (DK-9).
                session.end()
                del self._sessions[key]
        self._note_status()

    def reload(self, config: Config) -> None:
        """Take a new device list: a device no longer listed loses its session."""
        self.config = config
        listed = {device.key for device in config.devices}
        for key, session in list(self._sessions.items()):
            if session.is_room or key in listed or key == LOCAL_MAC:
                continue
            session.end()
            del self._sessions[key]

    def close(self) -> None:
        for session in self._sessions.values():
            session.end()

    # --- what `control status` and the Deck screen read ---------------------------------

    def _note_status(self) -> None:
        connected = {
            key for key, session in self._sessions.items() if session.page is not None
        }
        self._status = {
            "sessions": [
                {
                    "key": session.key,
                    "label": session.label,
                    "person": session.person,
                    "state": session.model.state_name(),
                }
                for session in self._sessions.values()
            ],
            "devices": [
                {
                    "mac": device.key,
                    "label": device.label,
                    "person": device.person,
                    "connected": device.key in connected,
                }
                for device in self.config.devices
            ],
            "seen": [
                {"mac": seen.mac, "at": seen.at, "agent": seen.agent}
                for seen in self._seen()
            ],
        }

    def status(self) -> dict[str, Any]:
        """The sessions open, the devices and the devices refused, as last noted.

        Read from the web server's thread: it is a value the loop replaces
        whole, never one it changes in place.
        """
        return self._status
