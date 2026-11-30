"""Fakes for the terminal user interface tests: no terminal, no audio, no commands."""

from __future__ import annotations

import curses
import json
import wave
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from agents.agent_fakes import FakeLaunch, FakeLookup, FakeModel
from autobot.agents.weather_api import Forecast
from autobot.audio_check import DeviceKind
from autobot.config import ROOM, Config
from autobot.daemon.events import DaemonPublisher
from autobot.daemon.scratch import Scratch
from autobot.daemon.service import ready
from autobot.daemon.sessions import Session
from autobot.gcp.client import GcpError, GoogleCloud
from autobot.gcp.keyfile import IGNORED, NOT_IGNORED
from autobot.server.watch import DOWN as SERVER_DOWN
from autobot.server.watch import ServerWatch
from autobot.tui.app import App, Services
from autobot.tui.audio import (
    BlockHandler,
    Clip,
    InputStream,
    Samples,
    StreamBuffer,
)
from autobot.tui.board import position
from autobot.tui.config_edit import ConfigStore
from autobot.tui.face import FaceModel
from autobot.tui.pipewire import PipeWire
from autobot.tui.runner import (
    DAEMON_CONTROL_MODULE,
    LISTENER_SESSION_TIMEOUT,
    LISTENER_STATUS_TIMEOUT,
    BackgroundJob,
    CommandResult,
    FunctionTask,
    Task,
)
from autobot.tui.themes import PALETTES
from autobot.tui.ui import Glyphs, Theme
from autobot.wakeword.dataset import VOICE_DIR, VoiceDataset
from autobot.wakeword.evaluate import KindScores, RealScores
from autobot.wakeword.script import Prompt
from gcp.gcp_fakes import FakeGoogleCloud, write_key
from server.server_fakes import FakeTransport, FakeWatch, client_on

CONFIG_TEXT = """\
# autobot configuration: the comments here must survive every write.

[host]
# Hostname of the Intel NUC.
nuc_hostname = "nuc"

[audio]
# "pipewire" follows PipeWire's default source and sink.
input_device = "pipewire"
output_device = "pipewire"  # the speaker
sample_rate = 16000
frame_ms = 80

[[wake_phrases]]
phrase = "autobot"
# kind is the detector that implements the phrase.
kind = "text_match"
model = ""
# Score from 0 to 1 at which the detector fires.
threshold = 0.5
target = "ack"

[tones]
sound = "blip"

[voices]
reflex = "en_US-joe-medium"
mother = "en_US-lessac-medium"

[tui]
# The colour theme: "light", "dark" or "sun".
theme = "light"
"""

# The shape of `sounddevice.query_devices()` on the NUC.
DEVICES: list[Mapping[str, Any]] = [
    {
        "name": "HDA Intel PCH: ALC256 Analog (hw:0,0)",
        "max_input_channels": 2,
        "max_output_channels": 2,
    },
    {
        "name": "AIRHUG 21: USB Audio (hw:1,0)",
        "max_input_channels": 2,
        "max_output_channels": 0,
    },
    {"name": "sysdefault", "max_input_channels": 128, "max_output_channels": 128},
    {"name": "pipewire", "max_input_channels": 64, "max_output_channels": 64},
    {"name": "default", "max_input_channels": 64, "max_output_channels": 64},
]
# The hardware devices reject 16 kHz, as on the NUC.
USABLE = (2, 3, 4)

WPCTL_STATUS = """\
PipeWire 'pipewire-0' [1.0.5, owner@nuc, cookie:1]
 └─ Clients:
        32. pipewire                            [1.0.5, owner@nuc, pid:3215]

Audio
 ├─ Devices:
 │      46. Built-in Audio                      [alsa]
 │      47. AIRHUG 21                           [alsa]
 │  
 ├─ Sinks:
 │  *   48. Built-in Audio Analog Stereo        [vol: 1.00]
 │  
 ├─ Sink endpoints:
 │  
 ├─ Sources:
 │  *   33. AIRHUG 21 Analog Stereo             [vol: 0.94]
 │      49. Built-in Audio Analog Stereo        [vol: 1.00]
 │  
 ├─ Source endpoints:
 │  
 └─ Streams:

Video
 ├─ Devices:
 │  
 ├─ Sinks:
 │  
 ├─ Sources:
 │      71. Webcam                              [v4l2]
 │  
 └─ Streams:

Settings
 └─ Default Configured Node Names:
         0. Audio/Sink    auto_null
         1. Audio/Source  alsa_input.usb-Generic_AIRHUG_21-00.analog-stereo
"""

# A key of a scripted keyboard: a key code, a character, a function to call
# between two keys, or several keys in a row (as `open_entry` gives).
type Key = int | str | Callable[[], None] | tuple[Key, ...]

# The time the harness's wall clock always says, and its weather.
WALL_CLOCK = datetime(2026, 11, 27, 15, 42, 7)
FORECAST = Forecast(
    place="43215",
    condition="Partly cloudy",
    temperature=54,
    feels_like=51,
    high=58,
    low=41,
    precipitation=20,
    humidity=60,
    wind="8 mph NW",
)

ENTER = 10
ESC = 27
BACKSPACE = 127
UP = curses.KEY_UP
DOWN = curses.KEY_DOWN
F1 = curses.KEY_F1
F10 = curses.KEY_F10


class ScriptExhausted(AssertionError):
    """The interface asked for more keys than the test scripted: it did not quit."""


class FakeScreen:
    """A grid of characters with a scripted keyboard.

    Like curses, `addstr` raises when asked to draw off the screen, so a test
    also proves the drawing code clips. Every refresh is kept in `frames`.
    """

    def __init__(self, keys: Sequence[Key], rows: int = 24, cols: int = 80) -> None:
        self.keys: list[Key] = list(keys)
        self.rows = rows
        self.cols = cols
        self.grid: list[list[str]] = []
        # The attribute each cell was last drawn with, beside its character.
        self.attrs: list[list[int]] = []
        self.frames: list[str] = []
        # The background attribute the application set, as curses' `bkgd` takes it.
        self.background = 0
        self.delay = -1
        self.erase()

    def getmaxyx(self) -> tuple[int, int]:
        return self.rows, self.cols

    def resize(self, rows: int, cols: int) -> None:
        self.rows, self.cols = rows, cols
        self.erase()

    def erase(self) -> None:
        self.grid = [[" "] * self.cols for _ in range(self.rows)]
        self.attrs = [[self.background] * self.cols for _ in range(self.rows)]

    def bkgd(self, character: str, attr: int = 0) -> None:
        self.background = attr

    def timeout(self, delay: int) -> None:
        # How long the last `getch` would have waited for a key, in milliseconds.
        self.delay = delay

    def attr_at(self, y: int, x: int) -> int:
        return self.attrs[y][x]

    def addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        if not (0 <= y < self.rows and 0 <= x and x + len(text) <= self.cols):
            raise curses.error("addstr off the screen")
        self.grid[y][x : x + len(text)] = list(text)
        self.attrs[y][x : x + len(text)] = [attr] * len(text)
        if y == self.rows - 1 and x + len(text) == self.cols:
            raise curses.error("addstr moved the cursor off the screen")

    def refresh(self) -> None:
        self.frames.append(self.text())

    def text(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.grid)

    def getch(self) -> int:
        if not self.keys:
            raise ScriptExhausted(f"no more keys; the screen shows:\n{self.text()}")
        key = self.keys.pop(0)
        while isinstance(key, tuple):
            # Several keys in a row: the first is pressed now, the rest follow.
            self.keys[0:0] = list(key)
            if not self.keys:
                raise ScriptExhausted(f"no more keys; the screen shows:\n{self.text()}")
            key = self.keys.pop(0)
        if callable(key):
            key()
            return -1
        return ord(key) if isinstance(key, str) else key

    def saw(self, text: str) -> bool:
        """Whether any frame so far showed `text`."""
        return any(text in frame for frame in self.frames)


def typed(text: str) -> list[Key]:
    return list(text)


def select_entry(label: str) -> tuple[Key, ...]:
    """The keys that select the configuration board's entry `label` without opening it."""
    panel, row = position(label)
    return (str(panel), *[DOWN] * row)


def open_entry(label: str) -> tuple[Key, ...]:
    """The keys that open the configuration board's entry `label`.

    The panel's digit, the Downs to the entry's row, and Enter, read from
    the same layout the board is drawn from, so no test counts positions.
    They are one key of a script: `[open_entry("Audio"), -1, ESC, "q"]`.
    """
    return (*select_entry(label), ENTER)


class FakeStream:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeAudio:
    def __init__(self) -> None:
        self.devices = list(DEVICES)
        self.usable = set(USABLE)
        self.streams: list[FakeStream] = []
        self.opened: list[int] = []
        self.on_block: BlockHandler | None = None
        self.played: list[tuple[Clip, int]] = []
        self.stops = 0
        # The buffers handed to `play_stream`, each with its device.
        self.streamed: list[tuple[StreamBuffer, int]] = []

    def query_devices(self) -> list[Mapping[str, Any]]:
        return list(self.devices)

    def supports(self, index: int, kind: DeviceKind, sample_rate: int) -> bool:
        return index in self.usable

    def open_input(
        self, index: int, sample_rate: int, block_samples: int, on_block: BlockHandler
    ) -> InputStream:
        stream = FakeStream()
        self.streams.append(stream)
        self.opened.append(index)
        self.on_block = on_block
        return stream

    def play(self, clip: Clip, index: int) -> None:
        self.played.append((clip, index))

    def play_stream(self, buffer: StreamBuffer, index: int) -> None:
        self.streamed.append((buffer, index))

    def stop_playback(self) -> None:
        self.stops += 1

    def feed(self, value: int, samples: int = 1280) -> None:
        """Deliver one block of constant samples, as the audio thread would."""
        assert self.on_block is not None, "no input stream is open"
        self.on_block(tone(value, samples))


def tone(value: int, samples: int = 1280) -> Samples:
    return np.full(samples, value, dtype=np.int16)


# The committed fixtures, read by the fakes; never written by a test.
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "audio"
# The clip the fake voice "says": a committed fixture, so no model is loaded.
VOICE_FIXTURE = FIXTURES / "hey_autobot.wav"


def fixture_clip(path: Path) -> Clip:
    """A committed fixture WAV as a clip."""
    with wave.open(str(path), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        return Clip(
            np.frombuffer(frames, dtype="<i2").astype(np.int16), wav.getframerate()
        )


@dataclass
class FakeVoice:
    """`Services.voice` without piper: every line sounds like the fixture.

    `error`, when set, is raised instead, as the real voice raises when its
    model file is missing.
    """

    calls: list[tuple[str, str, Path]] = field(default_factory=list)
    error: Exception | None = None

    def __call__(self, text: str, voice: str, models_root: Path) -> Clip:
        self.calls.append((text, voice, models_root))
        if self.error is not None:
            raise self.error
        return fixture_clip(VOICE_FIXTURE)


class DoneTask:
    def __init__(self, result: CommandResult) -> None:
        self.result = result

    def poll(self) -> CommandResult | None:
        return self.result

    def cancel(self) -> None:
        pass


@dataclass
class FakeRunner:
    """Records the commands the interface starts and answers them at once.

    The main menu's question whether the listener runs (asked with a timeout
    of its own) is kept apart in `polls` and answered with `status`, so
    `calls` holds only what a screen ran because the owner asked. `answer`,
    when set, sees each of those first: what it returns is the result, and
    None leaves it to `result` (a test's stand-in for a command that writes
    a file, as `control snapshot` does).

    The router's `control session keep` and `session close` (asked with a
    timeout of their own) are kept apart in `sessions` the same way and
    answered with `session`.
    """

    result: CommandResult = field(default_factory=lambda: CommandResult(0, "ok\n"))
    calls: list[list[str]] = field(default_factory=list)
    status: CommandResult = field(
        default_factory=lambda: CommandResult(
            0, "listener: running (pid 4242; foreground, run/listener.pid)\n"
        )
    )
    polls: list[list[str]] = field(default_factory=list)
    # The daemon's `status --json`, asked the same way: it runs, unless a test says not.
    daemon_status: CommandResult = field(
        default_factory=lambda: CommandResult(0, '{"running": true}\n')
    )
    daemon_polls: list[list[str]] = field(default_factory=list)
    answer: Callable[[list[str]], CommandResult | None] | None = None
    session: CommandResult = field(default_factory=lambda: CommandResult(0, "ok\n"))
    sessions: list[list[str]] = field(default_factory=list)

    def start(
        self, argv: Sequence[str], *, cwd: Path | None = None, timeout: float = 60.0
    ) -> Task:
        if timeout == LISTENER_STATUS_TIMEOUT and DAEMON_CONTROL_MODULE in argv:
            # The same question, asked of the daemon (DK-34).
            self.daemon_polls.append(list(argv))
            return DoneTask(self.daemon_status)
        if timeout == LISTENER_STATUS_TIMEOUT and "status" in argv:
            self.polls.append(list(argv))
            return DoneTask(self.status)
        if timeout == LISTENER_SESSION_TIMEOUT and "session" in argv:
            self.sessions.append(list(argv))
            return DoneTask(self.session)
        self.calls.append(list(argv))
        answered = self.answer(list(argv)) if self.answer else None
        return DoneTask(self.result if answered is None else answered)


class FakeEvents:
    """The listener's event stream, fed from a list: `EventSource` without a socket."""

    def __init__(self) -> None:
        self.connected = False
        self.pending: list[dict[str, Any]] = []
        self.closes = 0
        # Every other reader of the listener's socket: each gets every event too.
        self.taps: list[list[dict[str, Any]]] = []

    def feed(self, *events: dict[str, Any]) -> None:
        """Deliver events, as a connected listener would."""
        self.connected = True
        self.pending.extend(events)
        for tap in self.taps:
            tap.extend(events)

    def drop(self) -> None:
        """The listener stopped."""
        self.connected = False

    def poll(self) -> list[dict[str, Any]]:
        events, self.pending = self.pending, []
        return events

    def close(self) -> None:
        self.closes += 1


class _RoomServices:
    """The interface's services, as the daemon gives them to the room's session."""

    def __init__(self, services: Services) -> None:
        self._services = services

    def __getattr__(self, name: str) -> Any:
        return getattr(self._services, name)

    def room_audio(self) -> Any:
        return self._services.audio


class _Kept(DaemonPublisher):
    """A publisher that opens no socket and hands every line on as its dict."""

    def __init__(self, path: Path, out: list[dict[str, Any]]) -> None:
        super().__init__(path)
        self._out = out

    def publish(self, event: Mapping[str, Any], session: str) -> str:
        line = self.line(event, session)
        self._out.append(json.loads(line))
        return line


class FakeDaemon:
    """The daemon, for the face's tests: an `EventSource` that is the room's session.

    The face is a view of what the daemon publishes (DK-34). Here the daemon
    is the real room session (`autobot.daemon.sessions.Session`) on the
    harness's own fakes: each `poll` gives it what the fake listener
    published, ticks it once, and returns what it published, as the lines of
    `run/daemon.sock` would carry it. So a test feeds the listener as before
    and sees on the screen what the daemon makes of it.

    `down` makes it a daemon that is not running. `session` is the room's
    session, for a test that reaches into the brain; it is made at the first
    poll, on the configuration file as it is then, and made anew after
    `close`, as each visit of the face had a model of its own.
    """

    def __init__(self, services: Services, events: FakeEvents, root: Path) -> None:
        self._services = services
        self._events = events
        self._root = root
        self._heard: list[dict[str, Any]] = []
        events.taps.append(self._heard)
        self._out: list[dict[str, Any]] = []
        self.session: Session | None = None
        self.down = False
        self.closes = 0
        # Whether the listener's stream was up when last told to the readers.
        self._listener_up: bool | None = None

    @property
    def connected(self) -> bool:
        return not self.down

    @property
    def model(self) -> FaceModel:
        """The room's own model: the brain the face mirrors."""
        return self.open().model

    def open(self) -> Session:
        if self.session is None:
            services = self._services
            config = services.store.load()
            self._out.clear()
            self.session = Session(
                ROOM,
                config,
                _RoomServices(services),
                _Kept(self._root / "daemon.sock", self._out),
                Scratch(self._root / "run" / "deck"),
                label="the room",
                audio=services.audio,
            )
            nuc = config.host.nuc_hostname
            if nuc and nuc.lower() == services.hostname.lower():
                # On the NUC the room's recording agents hear its microphone,
                # and the daemon readies the voices, as it does when it starts.
                self.session.model.open()
                ready(self.session.model, services)  # type: ignore[arg-type]
            for event in self.session.greeting():
                self._out.append({**event, "session": ROOM})
        return self.session

    def poll(self) -> list[dict[str, Any]]:
        if self.down:
            self._heard.clear()
            return []
        session = self.open()
        up = self._events.connected
        if up != self._listener_up:
            # As the daemon's sessions tell every reader (`Sessions.feed`).
            self._listener_up = up
            session.publish({"event": "listener", "state": "up" if up else "down"})
        heard, self._heard[:] = list(self._heard), []
        session.feed(heard, self._events.connected)
        session.tick()
        out, self._out[:] = list(self._out), []
        return out

    def close(self) -> None:
        self.closes += 1
        if self.session is not None:
            self.session.model.close()
            self.session = None
            self._listener_up = None
        self._heard.clear()


def nothing_held_out(model: Path, dataset: VoiceDataset, phrase: str) -> RealScores:
    """The harness's scorer unless a test gives one: no model, nothing held out."""
    return RealScores(
        model=model,
        phrase=phrase,
        heldout_positives=0,
        heldout_negatives=0,
        heldout_ambient_minutes=0.0,
        rows=(),
        recommended=None,
    )


def no_baseline(kind: str, config: Config, dataset: VoiceDataset) -> KindScores:
    """The harness's baseline scorer unless a test gives one: nothing held out."""
    return KindScores(
        kind=kind,
        phrase=config.wake_phrases[0].phrase,
        threshold=0.5,
        heldout_positives=0,
        heldout_negatives=0,
        heldout_ambient_minutes=0.0,
        detected=0,
        false_accepts=0,
        ambient_false_accepts=0,
    )


@dataclass
class Harness:
    app: App
    screen: FakeScreen
    audio: FakeAudio
    runner: FakeRunner
    config_file: Path
    fixture_dir: Path
    wpctl_calls: list[list[str]]
    # The voice dataset the interface records into: `<tmp_path>/data/voice`.
    dataset: VoiceDataset
    # The listener's event stream: a test feeds it.
    events: FakeEvents
    # autobot's voice: a fixture clip for every line, no model.
    voice: FakeVoice
    # The daemon the face mirrors: the room's session, on the same fakes.
    daemon: FakeDaemon = field(default=None)  # type: ignore[assignment]
    # The fake Google Cloud the Google Cloud screen connects to; None when the
    # harness was made without one, as a checkout with no key.
    cloud: FakeGoogleCloud | None = None
    # How often the interface connected to Google Cloud.
    connects: list[Path] = field(default_factory=list)
    # What the agents reach the world through: the local commands started,
    # the weather lookup and the language model, each a fake.
    launch: FakeLaunch = field(default_factory=FakeLaunch)
    lookup: FakeLookup[Forecast] = field(default_factory=lambda: FakeLookup(FORECAST))
    model: FakeModel = field(default_factory=FakeModel)

    def run(self) -> int:
        return self.app.run()

    def config_text(self) -> str:
        return self.config_file.read_text(encoding="utf-8")

    def manifest(self) -> list[dict[str, str]]:
        """The lines of the voice dataset's manifest, parsed."""
        path = self.dataset.manifest
        if not path.exists():
            return []
        return [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]


def fake_colour_theme(name: str) -> Theme:
    """A colour theme without curses: pair `n` is the attribute `n << 8`, as in curses."""
    return Theme.from_palette(
        PALETTES[name], lambda number, foreground, background: None, lambda n: n << 8
    )


def make_harness(
    tmp_path: Path,
    keys: Sequence[Key],
    *,
    rows: int = 24,
    cols: int = 80,
    config_text: str = CONFIG_TEXT,
    hostname: str = "testbox",
    available: bool = True,
    train_argv: Sequence[str] = ("true",),
    script: Sequence[Prompt] | None = None,
    theme: str | None = None,
    glyphs: Glyphs | None = None,
    score_real: Callable[[Path, VoiceDataset, str], RealScores] = nothing_held_out,
    score_kind: Callable[[str, Config, VoiceDataset], KindScores] = no_baseline,
    cloud: FakeGoogleCloud | None = None,
    key_ignored: bool = True,
    server_transport: FakeTransport | None = None,
    server_watch: ServerWatch | None = None,
    connect_error: str = "",
) -> Harness:
    """The real `App` on fakes.

    `script` replaces the recording session's script (a short one, for a test
    that walks a whole session). `theme` names a colour theme to start in and
    turns the colour themes on, with fake colour pairs; None is the mono
    theme of a terminal without colours. `hostname="nuc"` is the configured
    NUC of `CONFIG_TEXT`. `score_real` stands in for the evaluation, so the
    Candidate screen needs no model; it runs inline, not on a thread.
    `score_kind` stands in for the baseline kind's scoring; the default has
    nothing held out, so the screen shows no baseline column.

    `cloud` is the fake Google Cloud the Google Cloud screen reaches: giving
    one also puts an empty stand-in for the service account's key at the
    configured path under `tmp_path`, so the key reads *ready*. Without one
    there is no key file, as on a fresh checkout. `key_ignored=False` has the
    fake git say the key's path is not ignored. `connect_error` is the one
    line the connection is refused with.
    """
    config_file = tmp_path / "autobot.toml"
    config_file.write_text(config_text, encoding="utf-8")
    screen = FakeScreen(keys, rows, cols)
    audio = FakeAudio()
    runner = FakeRunner()
    wpctl_calls: list[list[str]] = []
    dataset = VoiceDataset(tmp_path / VOICE_DIR)
    events = FakeEvents()
    voice = FakeVoice()

    connects: list[Path] = []
    launch = FakeLaunch()
    lookup = FakeLookup(FORECAST)
    model = FakeModel()

    def connect(config: Config, repo: Path) -> GoogleCloud:
        connects.append(repo)
        if connect_error:
            raise GcpError(connect_error)
        if cloud is None:
            raise GcpError("refused: no key")
        return cloud

    def wpctl(argv: Sequence[str]) -> CommandResult:
        wpctl_calls.append(list(argv))
        return CommandResult(0, WPCTL_STATUS if argv[1] == "status" else "")

    services = Services(
        store=ConfigStore(config_file),
        audio=audio,
        pipewire=PipeWire(wpctl),
        runner=runner,
        train_job=BackgroundJob(
            tmp_path / "train.log", tmp_path / "train.pid", "train-marker"
        ),
        train_argv=list(train_argv),
        hostname=hostname,
        repo=tmp_path,
        fixture_dir=tmp_path / "fixtures",
        module_available=lambda name: available,
        dataset=dataset,
        events=events,
        score_real=score_real,
        score_kind=score_kind,
        spawn=lambda function: FunctionTask(function, inline=True),
        voice=voice,
        gcp_connect=connect,
        launch=launch,
        wall_clock=lambda: WALL_CLOCK,
        weather_lookup=lookup,
        model=lambda config, repo: model,
        git_check_ignore=lambda repo, path: IGNORED if key_ignored else NOT_IGNORED,
        # The inference server on fakes: no socket is opened and no token of
        # the owner's is read. It is away unless the test gives a watcher.
        server_client=client_on(tmp_path, server_transport or FakeTransport()),
        server_watch=server_watch or FakeWatch(SERVER_DOWN),
    )
    daemon = FakeDaemon(services, events, tmp_path)
    services.daemon = daemon
    if cloud is not None or connect_error:
        write_key(services.store.load().gcp, tmp_path)
    if script is not None:
        chosen = list(script)
        services.build_script = lambda phrase, table: list(chosen)
    glyphs = glyphs or Glyphs.unicode()
    if theme is None:
        app = App(screen, Theme.mono(), glyphs, services)
    else:
        app = App(screen, Theme.mono(), glyphs, services, fake_colour_theme)
        app.apply_theme(fake_colour_theme(theme))
    return Harness(
        app,
        screen,
        audio,
        runner,
        config_file,
        tmp_path / "fixtures",
        wpctl_calls,
        dataset,
        events,
        voice,
        daemon,
        cloud,
        connects,
        launch,
        lookup,
        model,
    )
