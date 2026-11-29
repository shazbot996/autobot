"""The daemon's sessions: one for the room, one for each device (DK-3, DK-9). No drawing.

A `Session` is the face's own model (`autobot.tui.face.FaceModel`) with its
router, its agents and its speakers, under a key: `room`, heard by the NUC's
microphone and spoken on its speaker, or a device's normalised MAC address,
heard through the relay and spoken on the device. Nothing of one session is
another's: its conversation, its confirmation, its position on the tree and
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
  page sends it. A tapped reflex acts without asking first, Cancel is the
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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from autobot.agents.base import Agent
from autobot.agents.registry import AGENTS
from autobot.agents.response import Response
from autobot.agents.speech import Speaker
from autobot.agents.tree import build_tree
from autobot.agents.words import home_word
from autobot.config import ROOM, AgentConfig, Config, DeviceConfig
from autobot.daemon.device_audio import DeviceAudio
from autobot.daemon.devices import LOCAL_MAC, Seen
from autobot.daemon.events import DaemonPublisher, tree_event
from autobot.daemon.projection import project
from autobot.daemon.relay import RelayError, SourceLink
from autobot.daemon.scratch import Scratch
from autobot.reflexes import match_reflex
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
        # autobot's "Yes?" to a device, spoken by the daemon (plan choice 9).
        self._ack: Speaker | None = None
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

    def say(self, text: str, key: str = "") -> None:
        """A tapped skill's phrase, put to the session as the word said would be.

        A reflex's phrase is a reflex, heard as the listener hears one, and
        tapped, so it acts without asking first; any other is a turn of the
        session, so it meets the same keyword check and the same cascade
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
        pending = self.model.reflexes.pending
        if reflex is not None:
            event: dict[str, Any] = {
                "event": "reflex",
                "stretch": stretch,
                "phrase": reflex.phrase,
                "action": reflex.action,
                "latency_ms": 0,
                # A touch is its own yes: the reflex does not ask first.
                "tapped": True,
            }
        elif pending is not None and pending.listening:
            # The answer to a reflex's question is heard as the listener's
            # own transcript of it is (EC-9).
            event = {
                "event": "transcript",
                "kind": "reflex",
                "stretch": stretch,
                "text": words,
                "latency_ms": 0,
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
            # A device is acknowledged by the daemon, on the device (WW-8).
            self._ack = Speaker(self.config.ack.text)
            self._ack.start(self.model.context)
        if not running and self._was_running:
            # Back at the root: what the session showed is gone (DK-31).
            self._scratch.remove(self.key)
        self._was_running = running
        if self._ack is not None:
            self._ack.tick(self.model.context)
            if self._ack.done:
                self._ack = None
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


def _json(text: object) -> dict[str, Any] | None:
    import json

    if not isinstance(text, str):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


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
    ) -> None:
        self.config = config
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
        session.attach(page)
        return session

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
