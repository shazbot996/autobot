"""Fakes for the daemon's tests: no browser, no microphone, no speaker, no network (DK-40).

`Bench` is the daemon's sessions on fakes: the agents' own rig pieces (a
clock a test moves, a sound card that keeps what it is given, a runner that
records the listener's control commands, a voice that renders silence) and
the NUC's side of the inference server faked (`tests/server/server_fakes.py`).
A device's page is a `FakePage`: what the daemon sends it is kept, and what
it "sends" is what the test queues.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.agent_fakes import (
    AGENT_CONFIG_TEXT,
    FRAME,
    RigAudio,
    RigClock,
    RigRunner,
    RigVoice,
)
from autobot.agents.tools.registry import ToolContext, give_tools
from autobot.config import Config, DeviceConfig, parse_config
from autobot.daemon.devices import Admitted, Refused
from autobot.daemon.events import DaemonPublisher
from autobot.daemon.kitchen_api import (
    KitchenApi,
    KitchenEvents,
    PublishingKitchenStore,
    TurnBusy,
)
from autobot.daemon.scratch import Scratch
from autobot.daemon.sessions import Session, Sessions
from autobot.daemon.web import DeckApp, Response
from autobot.server.client import InFlight
from autobot.tui.audio import AudioBackend
from autobot.tui.face import Seams
from autobot.tui.runner import FunctionTask
from kitchen.kitchen_fakes import FakeClock, InMemoryKitchenStore, seeded
from server.server_fakes import FakeWatch

MAC = "aabbccddeeff"
# Long enough for the open tone of a device's wake to have played, and its hold to end.
OPEN_TONE_SECONDS = 1.5
OTHER_MAC = "112233445566"
AT = "2026-11-29T12:00:00.000+00:00"
NOON = datetime(2026, 11, 29, 12, 0, 0)

DEVICES = """
[[devices]]
mac = "AA:BB:CC:DD:EE:FF"
label = "kitchen tablet"
person = "Sam"

[[devices]]
mac = "11-22-33-44-55-66"
label = "phone"
person = "Alex"
"""


def make_config(extra: str = "") -> Config:
    return parse_config(tomllib.loads(AGENT_CONFIG_TEXT + DEVICES + extra))


@dataclass(frozen=True)
class Message:
    """One message a fake page "sent", as the WebSocket gives it."""

    kind: str
    data: str | bytes


class FakePage:
    """A device's page: keeps what it is sent, and gives what the test queued."""

    def __init__(self) -> None:
        self.json: list[dict[str, Any]] = []
        self.binary: list[bytes] = []
        # Everything sent, in order: a dict, or bytes.
        self.sent: list[dict[str, Any] | bytes] = []
        self.incoming: list[Message] = []
        self.on_binary: Callable[[bytes], None] | None = None
        self._closed = False
        self.closes = 0
        self._played: list[int] = []

    def send_json(self, data: Mapping[str, Any]) -> None:
        # As the socket would: it must be JSON.
        event = json.loads(json.dumps(dict(data)))
        self.json.append(event)
        self.sent.append(event)

    def send_binary(self, data: bytes) -> None:
        self.binary.append(data)
        self.sent.append(data)

    def receive(self) -> Message | None:
        return self.incoming.pop(0) if self.incoming else None

    def close(self, code: int = 1000) -> None:
        self._closed = True
        self.closes += 1

    @property
    def closed(self) -> bool:
        return self._closed

    # --- what a test has the page do --------------------------------------------

    def says(self, event: str, **more: Any) -> None:
        """Queue one JSON message of the page."""
        self.incoming.append(Message("text", json.dumps({"event": event, **more})))

    def frame(self, data: bytes) -> None:
        """One binary message, as the socket's reader thread hands it on."""
        if self.on_binary is not None:
            self.on_binary(data)

    def goes(self) -> None:
        """The page is closed by its browser."""
        self._closed = True

    def plays(self) -> int:
        """Answer `played` for every line sent whole and not yet answered; how many."""
        ended = [event["id"] for event in self.events("speech-end")]
        fresh = [line for line in ended if line not in self._played]
        for line in fresh:
            self._played.append(line)
            self.says("played", id=line, seconds=0.25)
        return len(fresh)

    def events(self, name: str) -> list[dict[str, Any]]:
        return [event for event in self.json if event.get("event") == name]

    def last(self, name: str) -> dict[str, Any]:
        found = self.events(name)
        assert found, f"no {name} event was sent: {[e.get('event') for e in self.json]}"
        return found[-1]


class FakeServices:
    """What the daemon gives every session, on fakes."""

    def __init__(
        self, tmp_path: Path, seams: Callable[[], Seams] | None = None
    ) -> None:
        self._clock = RigClock()
        self._runner = RigRunner()
        self._voice = RigVoice()
        self._audio = RigAudio()
        self._repo = tmp_path
        self.watch = FakeWatch()
        self._seams = seams
        self.made: list[Seams] = []
        # Set to a configuration, every session's seams carry the real tools
        # of its catalogue, over the fake kitchen store below.
        self.tools_of: Config | None = None
        self._tool_context: ToolContext | None = None
        # The kitchen, seeded with the invented household (KS-26).
        self.kitchen_clock = FakeClock()
        self.kitchen_store: InMemoryKitchenStore = seeded(self.kitchen_clock)

    @property
    def runner(self) -> RigRunner:
        return self._runner

    @property
    def repo(self) -> Path:
        return self._repo

    @property
    def models_root(self) -> Path:
        return self._repo

    @property
    def hostname(self) -> str:
        return "nuc"

    @property
    def clock(self) -> RigClock:
        return self._clock

    @property
    def spawn(self) -> Callable[[Callable[[], object]], FunctionTask]:
        return lambda function: FunctionTask(function, inline=True)

    @property
    def voice(self) -> RigVoice:
        return self._voice

    def room_audio(self) -> AudioBackend:
        return self._audio

    def seams(self) -> Seams:
        """A session's own seams: its own registry of requests, the shared watcher."""
        seams = (
            self._seams()
            if self._seams is not None
            else Seams(wall_clock=lambda: NOON, watch=self.watch)
        )
        seams.in_flight = InFlight()
        if self.tools_of is not None:
            if self._tool_context is None:
                self._tool_context = ToolContext(
                    config=self.tools_of,
                    repo=self._repo,
                    wall_clock=lambda: NOON,
                    kitchen=lambda: self.kitchen_store,
                    kitchen_clock=self.kitchen_clock,
                )
            give_tools(seams, self.tools_of, self._tool_context)
        self.made.append(seams)
        return seams


class Bench:
    """The daemon's sessions on fakes, with a publisher whose lines are kept."""

    def __init__(
        self,
        tmp_path: Path,
        extra: str = "",
        seams: Callable[[], Seams] | None = None,
        sources_path: Path | None = None,
        kitchen_events: KitchenEvents | None = None,
        tools: bool = False,
    ) -> None:
        self.tmp_path = tmp_path
        self.config = make_config(extra)
        self.services = FakeServices(tmp_path, seams)
        if tools:
            self.services.tools_of = self.config
        self.lines: list[dict[str, Any]] = []
        self.publisher = _KeptPublisher(tmp_path / "daemon.sock", self.lines)
        self.scratch = Scratch(tmp_path / "run" / "deck")
        self.sessions = Sessions(
            self.config,
            self.services,
            self.publisher,
            self.scratch,
            sources_path=sources_path,
            kitchen_events=kitchen_events,
        )

    @property
    def clock(self) -> RigClock:
        return self.services.clock

    @property
    def room(self) -> Session:
        return self.sessions.room

    def device(self, mac: str = MAC) -> DeviceConfig:
        found = self.config.device(mac)
        assert found is not None
        return found

    def open(self, mac: str = MAC) -> tuple[Session, FakePage]:
        """A page of the device `mac` connects; its session, and the page."""
        page = FakePage()
        return self.sessions.connect(page, self.device(mac)), page

    def frames(self, seconds: float) -> None:
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.sessions.tick()

    def wake(self, page: FakePage, mac: str = MAC) -> None:
        """The device is woken by the wake phrase, and has played the open tone."""
        self.sessions.feed(woke(mac))
        self.settle(page, OPEN_TONE_SECONDS)

    def settle(self, page: FakePage, seconds: float = 0.6) -> None:
        """Run frames, with the page playing each line it is sent as a browser would."""
        for _ in range(round(seconds / FRAME)):
            self.clock.now += FRAME
            self.sessions.tick()
            page.plays()

    def published(self, name: str, session: str | None = None) -> list[dict[str, Any]]:
        return [
            line
            for line in self.lines
            if line["event"] == name and (session is None or line["session"] == session)
        ]

    def commands(self) -> list[list[str]]:
        """The listener's control commands the sessions started, without the interpreter."""
        return [call[3:] for call in self.services.runner.calls]


class _KeptPublisher(DaemonPublisher):
    """A publisher that opens no socket and keeps every line as its dict."""

    def __init__(self, path: Path, lines: list[dict[str, Any]]) -> None:
        super().__init__(path)
        self._kept = lines

    def publish(self, event: Mapping[str, Any], session: str) -> str:
        line = self.line(event, session)
        self._kept.append(json.loads(line))
        return line


def event(name: str, source: str = "room", **more: Any) -> dict[str, Any]:
    """One line of the listener's, for `source`."""
    return {"event": name, "source": source, "at": AT, **more}


def woke(source: str = "room", stretch: int = 1) -> list[dict[str, Any]]:
    """The lines of a wake by the wake phrase said alone, for `source`."""
    return [
        event(
            "transcript",
            source,
            phrase="autobot",
            kind="text_match",
            text="hey autobot",
            stretch=stretch,
        ),
        event(
            "score",
            source,
            phrase="autobot",
            kind="text_match",
            score=1.0,
            stretch=stretch,
        ),
        event(
            "wake", source, phrase="autobot", target="ack", kind="text_match", score=1.0
        ),
    ]


def turn(text: str, source: str = "room", stretch: int = 2) -> dict[str, Any]:
    return event(
        "turn", source, stretch=stretch, text=text, transcriber="local:tiny.en"
    )


def reflex(
    phrase: str, action: str, source: str = "room", stretch: int = 3
) -> dict[str, Any]:
    return event(
        "reflex", source, stretch=stretch, phrase=phrase, action=action, latency_ms=300
    )


# --- the kitchen pages (KW-25) ------------------------------------------------------------

PORT = 8443
KITCHEN_HOST = {"Host": f"branch.local:{PORT}"}
KITCHEN_ORIGIN = f"https://branch.local:{PORT}"
# The address the kitchen tablet of `DEVICES` is seen at, and one of no device.
TABLET_PEER = "192.168.86.31"
PHONE_PEER = "192.168.86.32"
STRANGER_PEER = "192.168.86.99"
JSON_HEADERS = {"Origin": KITCHEN_ORIGIN, "Content-Type": "application/json"}
KITCHEN_PAGE = (
    '<!doctype html>\n<html lang="en"><body data-surface="{{surface}}"></body></html>\n'
)


class KitchenGate:
    """A gate that admits the two devices of `DEVICES` by address, and no other."""

    def __init__(self, config: Config) -> None:
        self._peers = {TABLET_PEER: MAC, PHONE_PEER: OTHER_MAC}
        self._config = config

    def check(self, peer_address: str, user_agent: str = "") -> Admitted | Refused:
        device = self._config.device(self._peers.get(peer_address, ""))
        return Admitted(device) if device is not None else Refused("deadbeef0001")


class FakeTurnRunner:
    """A turn runner that starts nothing: it keeps what was asked, one turn per device."""

    def __init__(self) -> None:
        self.started: list[tuple[Any, ...]] = []
        self.running: set[str] = set()

    def start(self, *asked: Any) -> str:
        device = str(asked[1])
        if device in self.running:
            raise TurnBusy("a turn is already running for this device")
        self.running.add(device)
        self.started.append(asked)
        return f"turn-{len(self.started)}"


class KitchenBench:
    """The deck's app with the kitchen behind it, on fakes: no port, no disk but `tmp_path`."""

    def __init__(self, tmp_path: Path, static: Path | None = None) -> None:
        self.config = make_config()
        self.clock = FakeClock()
        self.raw: InMemoryKitchenStore = seeded(self.clock)
        self.events = KitchenEvents()
        self.lines: list[dict[str, Any]] = []
        self.publisher = _KeptPublisher(tmp_path / "daemon.sock", self.lines)
        self.store = PublishingKitchenStore(
            self.raw, self.events, self.clock, self.publisher
        )
        self.turns = FakeTurnRunner()
        self.api = KitchenApi(
            self.store, self.config, self.events, self.clock, turns=self.turns
        )
        if static is None:
            static = tmp_path / "static"
            (static / "kitchen").mkdir(parents=True)
            (static / "fonts").mkdir()
            (static / "index.html").write_text("<!doctype html>\n", encoding="utf-8")
            (static / "deck.js").write_text("'use strict';\n", encoding="utf-8")
            kitchen = static / "kitchen"
            (kitchen / "index.html").write_text(KITCHEN_PAGE, encoding="utf-8")
            (kitchen / "kitchen.css").write_text(":root {}\n", encoding="utf-8")
            (kitchen / "kitchen.js").write_text("'use strict';\n", encoding="utf-8")
            (kitchen / "notes.txt").write_text("not served\n", encoding="utf-8")
            (static / "fonts" / "inter.woff2").write_bytes(b"wOF2-font")
            (static / "fonts" / "inter-OFL.txt").write_text("a licence\n", "utf-8")
        self.logged: list[str] = []
        self.app = DeckApp(
            config=self.config,
            gate=KitchenGate(self.config),
            addresses=("192.168.86.20",),
            static=static,
            kitchen=self.api,
            log=self.logged.append,
        )

    def request(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str] | None = None,
        body: bytes = b"",
        peer: str = TABLET_PEER,
    ) -> Response:
        return self.app.handle(
            method, path, {**KITCHEN_HOST, **(headers or {})}, body, peer
        )

    def get(self, path: str, peer: str = TABLET_PEER) -> tuple[int, Any]:
        """A `GET` of the kitchen API: the status and the JSON it answered."""
        answer = self.request("GET", f"/kitchen/api/{path}", peer=peer)
        return answer.status, json.loads(answer.body)

    def post(
        self,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        peer: str = TABLET_PEER,
        display: bool = False,
    ) -> tuple[int, Any]:
        """A `POST` of the kitchen API from its own page: the status and the JSON."""
        headers = dict(JSON_HEADERS)
        if display:
            headers["X-Kitchen-Surface"] = "display"
        answer = self.request(
            "POST",
            f"/kitchen/api/{path}",
            headers,
            json.dumps(dict(body or {})).encode("utf-8"),
            peer,
        )
        return answer.status, json.loads(answer.body)

    def journal(self) -> list[Any]:
        return list(self.raw.read_journal())
