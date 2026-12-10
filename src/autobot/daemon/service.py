"""The daemon's loop: every session, the socket, and the deck's server (DK-3, DK-6).

    python -m autobot.daemon

Before anything is opened it checks, each with a one-line refusal and exit
status 2: the configuration; that this host is `[host] nuc_hostname` (the
daemon runs on the NUC only, DK-7); that no daemon already holds
`run/daemon.sock`; and that the deck's certificate is there (`make
deck-cert` makes it). An audio device that cannot be used is exit status 1:
it may come back, and the unit restarts the daemon.

Then, until it is stopped:

- it publishes every session's events on `run/daemon.sock`
  (`autobot.daemon.events`);
- it reads the listener's event stream on `run/listener.sock`, as the face
  did, and gives each event to the session of its source (DK-5, DK-16);
- it serves the deck over HTTPS, on each of the NUC's LAN addresses and on
  loopback, never on every address (`autobot.daemon.tls`, DK-37);
- it ticks every session every `TICK_SECONDS`, on this one loop: the
  WebSocket connections and the HTTPS server are on threads of their own
  and only hand over (plan choice 16);
- on `SIGHUP` it reads the configuration again for the device list, so an
  approval on the Deck screen takes effect without a restart (plan choice
  12).

The daemon reaches the listener only through `python -m
autobot.listener.control`, as a subprocess, and the listener's two sockets:
it never imports the listener's service (DK-5). It processes no speech.

**The log.** `log` writes one timestamped line on stdout, which `run/daemon.log`
collects: when the daemon starts and stops, each request the deck's server
answers, and each page that connects or goes. A line never carries audio, a
transcript or anything of a conversation (DK-36).
"""

from __future__ import annotations

import signal
import socket
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any

from autobot.config import Config, ConfigError, load_config, repo_root
from autobot.daemon.devices import DeviceGate
from autobot.daemon.events import SOCKET_PATH, AlreadyRunningError, DaemonPublisher
from autobot.daemon.kitchen_api import (
    KitchenApi,
    KitchenEvents,
    PublishingKitchenStore,
)
from autobot.daemon.neighbours import IpNeigh
from autobot.daemon.relay import SOURCES_SOCKET_PATH
from autobot.daemon.scratch import SCRATCH_DIR, Scratch
from autobot.daemon.sessions import Sessions
from autobot.kitchen.store import FileKitchenStore, KitchenStore, kitchen_dir
from autobot.tui.audio import AudioBackend, AudioError, Clip
from autobot.tui.face import FaceModel, Seams
from autobot.tui.face_voice import VOICES
from autobot.tui.monitor import EventSource, EventStream
from autobot.tui.runner import (
    AGENTS_LOG,
    FunctionTask,
    Runner,
    SubprocessRunner,
    launch_detached,
    spawn_function,
)

EXIT_OK = 0
EXIT_TRANSIENT = 1
EXIT_PERMANENT = 2

# The line `control up` waits for, followed by the deck's address.
READY_MESSAGE = "deck: serving"
# How often every session is ticked, in seconds (plan choice 16).
TICK_SECONDS = 0.05
# The listener's event stream, read as the face read it (DK-5).
LISTENER_SOCKET = Path("run/listener.sock")
MODELS_ROOT_ENV_VAR = "AUTOBOT_MODELS_ROOT"


class WrongHostError(Exception):
    """The daemon was started off the NUC. The message is one line."""


def log(message: str) -> None:
    """One timestamped line on stdout, which is the daemon's log (DK-36)."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"{stamp} daemon: {message}", flush=True)


def require_nuc(config: Config, hostname: str) -> None:
    """Raise `WrongHostError` unless this machine is `[host] nuc_hostname` (DK-7)."""
    nuc = config.host.nuc_hostname
    if not nuc:
        raise WrongHostError(
            "the daemon runs on the NUC only; set [host] nuc_hostname in "
            "config/autobot.toml to its hostname"
        )
    if hostname.lower() != nuc.lower():
        raise WrongHostError(
            f"the daemon runs on the NUC only; this host is {hostname}"
        )


@dataclass
class DaemonServices:
    """Everything a session reaches outside itself: the seams the interface's services build.

    Each is built from the configuration unless given; the tests give fakes
    that open no device, no socket and no model.
    """

    config: Config
    repo: Path
    hostname: str
    runner: Runner = field(default_factory=SubprocessRunner)
    clock: Callable[[], float] = time.monotonic
    wall_clock: Callable[[], datetime] = datetime.now
    spawn: Callable[[Callable[[], object]], FunctionTask] = spawn_function
    models_root: Path = field(default=None)  # type: ignore[assignment]
    voice: Callable[[str, str, Path], Clip] = VOICES
    # The NUC's sound card, for the room's session.
    audio: AudioBackend = field(default=None)  # type: ignore[assignment]
    launch: Callable[[Sequence[str], Path], str] = field(default=None)  # type: ignore[assignment]
    weather_lookup: Any = None
    model: Any = None
    hearing: Any = None
    embedder: Any = None
    gcp_connect: Any = None
    # What the tools are made with, once for the daemon (TK-11).
    _tool_context: Any = field(default=None, repr=False)
    # The kitchen store, the one every door of the daemon writes through
    # (KS-6): `Daemon.open` wraps it so that each write is published (KW-7).
    kitchen_store: KitchenStore = field(default=None)  # type: ignore[assignment]
    # The clock the kitchen's journal and its week are read on: aware.
    kitchen_clock: Callable[[], datetime] = lambda: datetime.now(UTC).astimezone()
    # The watcher of the inference server: one for the daemon, shared.
    server_watch: Any = None
    # Makes a client of the inference server; one to a session, so that a
    # cancel closes that session's requests and no other's (EC-10, DK-18).
    make_client: Callable[[], Any] = field(default=None)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        config = self.config
        if self.models_root is None:
            self.models_root = self.repo
        if self.kitchen_store is None:
            self.kitchen_store = FileKitchenStore(kitchen_dir())
        if self.audio is None:
            from autobot.tui.audio import SoundDeviceBackend

            self.audio = SoundDeviceBackend()
        if self.launch is None:
            agents_log = self.repo / AGENTS_LOG
            self.launch = lambda argv, cwd: launch_detached(argv, cwd, agents_log)
        if self.weather_lookup is None:
            from autobot.agents.weather_api import GoogleWeather

            self.weather_lookup = GoogleWeather(self.models_root)
        if self.model is None:
            from autobot.agents.gemini import AdkModel

            self.model = AdkModel
        if self.gcp_connect is None:
            from autobot.gcp.client import connect

            self.gcp_connect = connect
        if self.make_client is None:
            from autobot.server.client import ServerClient

            clock = self.clock
            self.make_client = lambda: ServerClient(config.server, clock=clock)
        if self.server_watch is None:
            from autobot.server.watch import ServerWatch

            self.server_watch = ServerWatch(
                config.server, self.make_client(), clock=self.clock, spawn=self.spawn
            )
        if self.embedder is None:
            from autobot.embedding import LocalEmbedder

            self.embedder = LocalEmbedder(
                self.models_root / config.server.embedding_model
            )
        if self.hearing is None:
            from autobot.agents.hearing import LocalHearing

            self.hearing = LocalHearing(self.models_root)

    def room_audio(self) -> AudioBackend:
        return self.audio

    def seams(self) -> Seams:
        """What one session's agents reach the world through, with a client of its own."""
        from autobot.agents.local_model import ServerModel
        from autobot.config import MODEL_GEMINI, MODEL_LOCAL

        client = self.make_client()
        config = self.config
        hearing = self.hearing
        if config.server.enabled and config.server.stt_enabled:
            from autobot.agents.hearing import ServerHearing
            from autobot.server.hints import build_hints

            hearing = ServerHearing(
                client, self.server_watch, self.hearing, build_hints(config)
            )
        seams = Seams(
            wall_clock=self.wall_clock,
            launch=self.launch,
            connect=self.gcp_connect,
            weather=self.weather_lookup,
            models={
                MODEL_GEMINI: self.model,
                MODEL_LOCAL: lambda config, repo: ServerModel(client),
            },
            hearing=hearing,
            watch=self.server_watch,
            server=client,
            embedder=self.embedder,
        )
        in_flight = getattr(client, "in_flight", None)
        if in_flight is not None:
            # The client's own registry, so that the session closes its requests.
            seams.in_flight = in_flight
        # The tools of the catalogue, from the tool registry (TK-3): one
        # context for the daemon, so one lists skill serves every session.
        from autobot.agents.tools.registry import ToolContext, give_tools

        if self._tool_context is None:
            self._tool_context = ToolContext(
                config=config,
                repo=self.repo,
                wall_clock=self.wall_clock,
                connect=self.gcp_connect,
                # The one store that publishes, so a tool's write reaches the pages.
                kitchen=lambda: self.kitchen_store,
                kitchen_clock=lambda: self.kitchen_clock(),
            )
        # Each session's tools read its own tag and its own kitchen turn (KA-13).
        give_tools(seams, config, self._tool_context)
        return seams


class Daemon:
    """The daemon, assembled: its publisher, its sessions, and one pass of its loop."""

    def __init__(
        self,
        config: Config,
        services: DaemonServices,
        *,
        events: EventSource | None = None,
        gate: DeviceGate | None = None,
        run_dir: Path | None = None,
    ) -> None:
        self.config = config
        self.services = services
        run = run_dir if run_dir is not None else services.repo / "run"
        self.publisher = DaemonPublisher(run / SOCKET_PATH.name)
        self.events = (
            events
            if events is not None
            else EventStream(run / LISTENER_SOCKET.name, services.clock)
        )
        self.gate = gate if gate is not None else DeviceGate(config, IpNeigh())
        self.scratch = Scratch(run / SCRATCH_DIR.name)
        self._sources_path = run / SOURCES_SOCKET_PATH.name
        self.sessions: Sessions | None = None
        # The kitchen: its event stream's fan-out, and the store wrapped so
        # that every write, from whichever door, is published (KW-7).
        self.kitchen_events = KitchenEvents()
        self.kitchen_store = PublishingKitchenStore(
            services.kitchen_store,
            self.kitchen_events,
            services.kitchen_clock,
            self.publisher,
        )
        services.kitchen_store = self.kitchen_store
        self.kitchen: KitchenApi | None = None

    def open(self) -> Sessions:
        """Take the socket, empty the scratch, and make the room's session."""
        self.publisher.open()
        self.scratch.empty()
        self.sessions = Sessions(
            self.config,
            self.services,
            self.publisher,
            self.scratch,
            sources_path=self._sources_path,
            seen=lambda: self.gate.seen,
            kitchen_events=self.kitchen_events,
        )
        self.kitchen = KitchenApi(
            self.kitchen_store,
            self.config,
            self.kitchen_events,
            self.services.kitchen_clock,
            turns=self.sessions.kitchen_turns,
        )
        return self.sessions

    def step(self) -> None:
        """One pass: the listener's events, every session's frame, the watcher."""
        sessions = self.sessions
        assert sessions is not None
        events = self.events.poll()
        sessions.feed(events, connected=self.events.connected)
        self.services.server_watch.tick()
        sessions.tick()
        # The kitchen's writes since the last pass, on the daemon's socket.
        self.kitchen_store.flush()
        self.publisher.poll()

    def reload(self, config: Config) -> None:
        """A new device list: the gate and the sessions read it (plan choice 12)."""
        self.config = config
        self.gate.reload(config)
        if self.sessions is not None:
            self.sessions.reload(config)
        if self.kitchen is not None:
            self.kitchen.reload(config)

    def close(self) -> None:
        if self.sessions is not None:
            self.sessions.close()
        self.publisher.close()
        self.scratch.empty()


def ready(model: FaceModel, services: DaemonServices) -> None:
    """Load the voices, the agents' fixed lines and the embedder, in the background."""
    from autobot.agents import question
    from autobot.tui.echo import prepare

    model.voice.preload()
    prepare(model.voice)
    question.prepare(model.voice)
    load = getattr(services.embedder, "load", None)
    if callable(load):
        services.spawn(load)


def run(
    config: Config,
    stop: threading.Event,
    reload: threading.Event | None = None,
    *,
    services: DaemonServices | None = None,
    hostname: str | None = None,
) -> None:
    """Run until `stop` is set. Opens the socket, the room's session and the deck's server.

    `reload` is set, by `SIGHUP`, when the device list is to be read again.
    """
    from autobot.daemon import tls
    from autobot.daemon.web import DeckApp

    host = hostname if hostname is not None else socket.gethostname()
    require_nuc(config, host)
    services = services or DaemonServices(config, repo_root(), host)
    daemon = Daemon(config, services)
    addresses = tls.lan_addresses()
    sessions = daemon.open()
    try:
        app = DeckApp(
            config=config,
            gate=daemon.gate,
            addresses=addresses,
            status=sessions.status,
            scratch=daemon.scratch.path,
            kitchen=daemon.kitchen,
            log=log,
        )
        server = tls.serve(app, config, addresses, sessions.arrive)
        server.start()
        try:
            name = config.deck.hostnames[0]
            log(f"{READY_MESSAGE} https://{name}:{config.deck.port}")
            # The room's recording agents hear through its microphone, as the
            # face's did; and everything the first answer needs is loaded now,
            # off the loop, so that it does not wait (MO-12, IS-17).
            sessions.room.model.open()
            ready(sessions.room.model, services)
            while not stop.is_set():
                started = time.monotonic()
                if reload is not None and reload.is_set():
                    reload.clear()
                    try:
                        daemon.reload(load_config())
                    except ConfigError as error:
                        log(f"reload refused: {error}")
                    else:
                        log("device list read again")
                daemon.step()
                stop.wait(max(0.0, TICK_SECONDS - (time.monotonic() - started)))
        finally:
            server.shutdown()
    finally:
        daemon.close()


def main() -> int:
    stop = threading.Event()
    reload = threading.Event()

    def on_signal(signum: int, frame: FrameType | None) -> None:
        stop.set()

    def on_reload(signum: int, frame: FrameType | None) -> None:
        # Only a flag: the loop reads the device list between two passes.
        reload.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGHUP, on_reload)
    from autobot.daemon.tls import CertificateMissing

    try:
        config = load_config()
        run(config, stop, reload)
    except (
        AlreadyRunningError,
        CertificateMissing,
        ConfigError,
        ValueError,
        WrongHostError,
    ) as error:
        print(error, file=sys.stderr, flush=True)
        return EXIT_PERMANENT
    except (AudioError, OSError) as error:
        # A device or a port may come back; the unit restarts the daemon.
        print(error, file=sys.stderr, flush=True)
        return EXIT_TRANSIENT
    log("stopped")
    return EXIT_OK
