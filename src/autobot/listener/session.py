"""The session's stream: what is said after a wake, as turns (edge control plane spec EC-14).

**The session.** The listener opens a session on its own wake (`woke`), so
the first stretch after the wake is never missed. The face keeps it open by
renewing a lease of `LEASE_SECONDS` (`python -m autobot.listener.control
session keep --stt ready|off`, which also says whether the face's watcher
holds the server's `stt` job ready), and closes it when its session ends
(`session close`). A lease that lapses closes it too, so a face that has
gone cannot leave stretches going to the server. A wake while a session is
open renews its lease. A session opens with the server's `stt` taken as not
ready, until a `session keep` says otherwise.

**Which stretches are turns.** The reflex listener transcribes every stretch
once, on the NUC (`autobot.listener.reflex`), and hands each one here with
its audio and its transcript (`heard`). A stretch that ends while a session
is open becomes a turn unless:

- it was a reflex;
- a wake fired in it (the waking stretch, "autobot, echo that" said in one
  breath included, stays on the NUC: `CN-1` item 2);
- any of it was heard while the speaking gate was closed (EC-13), its
  pre-roll aside.

Those are dropped. Whether a wake fired in a stretch, or the gate was
closed during it, is told by time: the listener notes the capture time of
each wake (`woke`) and of each frame heard while the gate is closed
(`spoken_over`), and a stretch covers the frames from its first to its
last, one frame apart. The quiet pre-roll before the speech
(`pre_roll_frames`, the reflex listener's gate's) may have been heard while
the gate was closed, when the owner speaks as soon as it opens: those
frames are left out of the turn's audio, and the stretch still counts. A
wake noted up to `wake_margin` seconds after a stretch's last frame
still counts as fired in it, so a stretch is decided only once that margin
has passed: a wider detector gate can fire after the reflex listener's
narrower one has ended.

**Who transcribes a turn.** When `[server] stt_enabled` is true (a client
is given) and the face last said `stt` is ready, the stretch is sent as one
`POST /v1/stt` request (IS-8), a WAV of its frames with the hints of IS-16,
on a thread of its own (`work`), so the main loop never waits on the
network. When the server fails, the turn is the stretch's local `tiny.en`
transcript at once, with no second try (IS-4). In every other case the turn
is the local transcript. Each turn says its source (IS-15):
`server:<model>` or `local:tiny.en`. Turns are published in the order of
their stretches (`drain`), and a turn with no text is not published.

**Ending.** When the session closes, what is waiting is dropped and nothing
more is sent. A `/v1/stt` request already in flight is closed (`cancel`, the
client's `InFlight.close_all`), which is the cancel the server sees (EC-11),
and an answer that arrives after the close is dropped.

Only post-wake audio of a deliberate utterance crosses the house LAN, and
only to the configured inference server (`CN-1` item 3). Audio from before
the wake, the waking stretch, and every stretch outside a session stay on
the NUC. Nothing here writes audio or a transcript anywhere, and the log
lines it gives carry neither.
"""

from __future__ import annotations

import io
import threading
import time
import wave
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Protocol, Self

import numpy as np

from autobot.listener.detector import Clock, Frame, utc_now
from autobot.listener.events import TurnEvent
from autobot.listener.reflex import HeardStretch
from autobot.server.client import ServerUnavailable
from autobot.server.contract import SttResponse

# How long a session stays open after the wake or the last `session keep`.
LEASE_SECONDS = 30.0
# What `session keep --stt` says of the server's `stt` job.
STT_READY = "ready"
STT_OFF = "off"
STT_STATES = (STT_READY, STT_OFF)
# Where a turn's transcript came from (IS-15).
LOCAL_SOURCE = "local:tiny.en"
SERVER_SOURCE = "server:{model}"

# How many wakes and closed runs of the speaking gate are remembered.
REMEMBERED = 64
# How long one `work` waits for a stretch to send, on its own thread.
WORK_TIMEOUT_SECONDS = 0.5
# How long `stop` waits for a request under way to end.
STOP_TIMEOUT_SECONDS = 5.0
SAMPLE_WIDTH = 2


class SttClient(Protocol):
    """What sends a stretch to `/v1/stt`: `autobot.server.client.ServerClient`, or a fake."""

    def stt(
        self, audio: bytes, seconds: float, hints: Iterable[str] = ()
    ) -> SttResponse: ...


def wav_bytes(frames: Sequence[Frame], sample_rate: int) -> bytes:
    """The frames as a WAV file in memory: 16-bit PCM, mono, as IS-8 takes it."""
    samples = np.concatenate(list(frames)) if frames else np.zeros(0, np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(sample_rate)
        writer.writeframes(samples.astype("<i2").tobytes())
    return buffer.getvalue()


@dataclass
class _Turn:
    """A stretch on its way to becoming a turn."""

    # The session it belongs to.
    session: int
    stretch: int
    # The local transcript, and then the turn's text.
    text: str
    # None while the server transcribes it; then where its text came from.
    source: str | None
    # What goes to the server, while it waits to be sent; dropped once sent.
    audio: bytes = b""
    seconds: float = 0.0
    # The monotonic time of the stretch's last voiced frame; None when not known.
    voiced_at: float | None = None


def _quiet(message: str) -> None:
    return None


class SessionCapture:
    """The session and the turns said in it. See the module docstring."""

    def __init__(
        self,
        *,
        sample_rate: int,
        frame_seconds: float,
        client: SttClient | None = None,
        hints: Sequence[str] = (),
        wake_margin: float = 0.0,
        pre_roll_frames: int = 0,
        lease_seconds: float = LEASE_SECONDS,
        clock: Clock = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        log: Callable[[str], object] = _quiet,
        cancel: Callable[[], object] = lambda: None,
    ):
        self._sample_rate = sample_rate
        self._frame_seconds = frame_seconds
        self._client = client
        self._hints = tuple(hints)
        self._wake_margin = max(0.0, wake_margin)
        self._pre_roll_frames = max(0, pre_roll_frames)
        self._lease_seconds = lease_seconds
        self._clock = clock
        self._monotonic = monotonic
        self._log = log
        # Closes the client's requests in flight: `InFlight.close_all`.
        self._cancel = cancel
        # One lock for the session's state, the turns and the jobs: the
        # main loop, the reflex listener's thread and the worker share them.
        self._lock = threading.Condition()
        self._session = 0
        self._open = False
        self._opened_at = 0.0
        self._lease_until = 0.0
        self._stt_ready = False
        # The stretches handed on, waiting to be decided, oldest first.
        self._heard: deque[HeardStretch] = deque()
        # The turns being made, in the order of their stretches; and those
        # waiting to be sent to the server.
        self._turns: deque[_Turn] = deque()
        self._jobs: deque[_Turn] = deque()
        # Capture times of the wakes, and the closed runs of the speaking gate.
        self._wakes: deque[float] = deque(maxlen=REMEMBERED)
        self._closed: deque[list[float]] = deque(maxlen=REMEMBERED)
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        # Stretches sent to the server, turns it made, turns made locally
        # (a fallback included), and fallbacks after a failed request.
        self.sent = 0
        self.server_turns = 0
        self.local_turns = 0
        self.fell_back = 0

    # --- the session --------------------------------------------------------

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open

    @property
    def stt_ready(self) -> bool:
        """Whether the face last said the server's `stt` is ready, this session."""
        with self._lock:
            return self._stt_ready

    @property
    def sends(self) -> bool:
        """Whether a stretch decided now would go to the server."""
        with self._lock:
            return self._open and self._stt_ready and self._client is not None

    def woke(self, at: float | None = None) -> None:
        """A wake fired on the frame captured at `at`: open the session, or renew it."""
        now = self._monotonic()
        at = now if at is None else at
        with self._lock:
            self._wakes.append(at)
            self._lease_until = now + self._lease_seconds
            if self._open:
                return
            self._session += 1
            self._open = True
            self._opened_at = at
            self._stt_ready = False
            self._heard.clear()
        self._log("session opened on the wake")

    def keep(self, stt_ready: bool) -> bool:
        """Renew the open session's lease, and take the face's word on `stt`.

        False, and nothing changes, when no session is open.
        """
        with self._lock:
            if not self._open:
                return False
            self._lease_until = self._monotonic() + self._lease_seconds
            changed = stt_ready != self._stt_ready
            self._stt_ready = stt_ready
        if changed:
            state = STT_READY if stt_ready else STT_OFF
            sent = "sent to the server" if self.sends else "transcribed on the NUC"
            self._log(f"session: stt {state}; turns are {sent}")
        return True

    def close(self, reason: str) -> bool:
        """Close the session: what waits is dropped, what is in flight is closed.

        False when none was open.
        """
        with self._lock:
            if not self._open:
                return False
            self._open = False
            self._stt_ready = False
            self._heard.clear()
            self._turns.clear()
            self._jobs.clear()
        self._cancel()
        self._log(f"session closed: {reason}")
        return True

    def expire(self) -> None:
        """Close the session when its lease has lapsed."""
        with self._lock:
            lapsed = self._open and self._monotonic() >= self._lease_until
        if lapsed:
            self.close(f"no session keep for {self._lease_seconds:g} s")

    # --- what the main loop and the reflex listener tell it -----------------

    def spoken_over(self, at: float | None = None) -> None:
        """A frame captured at `at` was heard while the speaking gate was closed."""
        at = self._monotonic() if at is None else at
        with self._lock:
            last = self._closed[-1] if self._closed else None
            if last is not None and at - last[1] <= 1.5 * self._frame_seconds:
                last[1] = max(last[1], at)
            else:
                self._closed.append([at, at])

    def heard(self, stretch: HeardStretch) -> None:
        """A stretch the reflex listener transcribed. Called from any thread."""
        with self._lock:
            if self._open:
                self._heard.append(stretch)

    # --- the main loop ------------------------------------------------------

    def drain(self) -> list[TurnEvent]:
        """Decide the stretches that can be decided; return the turns ready, in order."""
        self.expire()
        now = self._monotonic()
        with self._lock:
            while self._heard:
                stretch = self._heard[0]
                if not stretch.reflex and now < stretch.ended_at + self._wake_margin:
                    # A wake may still be noted in it.
                    break
                self._heard.popleft()
                self._decide(stretch)
            ready: list[_Turn] = []
            while self._turns and self._turns[0].source is not None:
                ready.append(self._turns.popleft())
        at = self._clock()
        events: list[TurnEvent] = []
        for turn in ready:
            text = " ".join(turn.text.split())
            if text and turn.source is not None:
                # How long ago the owner stopped speaking (MO-12).
                latency = (
                    None
                    if turn.voiced_at is None
                    else max(0, round((self._monotonic() - turn.voiced_at) * 1000))
                )
                events.append(TurnEvent(turn.stretch, text, turn.source, at, latency))
        return events

    def _decide(self, stretch: HeardStretch) -> None:
        """Make `stretch` a turn, or drop it. Holds the lock."""
        if stretch.reflex or not self._open or stretch.ended_at < self._opened_at:
            return
        started_at = stretch.ended_at - (len(stretch.frames) - 1) * self._frame_seconds
        late = stretch.ended_at + self._wake_margin
        if any(started_at <= at <= late for at in self._wakes):
            return
        times = [
            started_at + index * self._frame_seconds
            for index in range(len(stretch.frames))
        ]
        # Pre-roll heard while the gate was closed is quiet: it is left out.
        lead = 0
        while lead < min(self._pre_roll_frames, len(times)) and self._spoken_over(
            times[lead]
        ):
            lead += 1
        if any(self._spoken_over(at) for at in times[lead:]):
            return
        frames = stretch.frames[lead:]
        if self._stt_ready and self._client is not None:
            turn = _Turn(
                self._session,
                stretch.stretch,
                stretch.text,
                None,
                wav_bytes(frames, self._sample_rate),
                len(frames) * self._frame_seconds,
                stretch.voiced_at,
            )
            self._turns.append(turn)
            self._jobs.append(turn)
            self._lock.notify()
            return
        self.local_turns += 1
        self._turns.append(
            _Turn(
                self._session,
                stretch.stretch,
                stretch.text,
                LOCAL_SOURCE,
                voiced_at=stretch.voiced_at,
            )
        )

    def _spoken_over(self, at: float) -> bool:
        """Whether the frame captured at `at` came while the gate was closed. Holds the lock."""
        slack = self._frame_seconds / 2
        return any(start - slack <= at <= end + slack for start, end in self._closed)

    # --- the worker's own thread --------------------------------------------

    def work(self, timeout: float = WORK_TIMEOUT_SECONDS) -> bool:
        """Send the oldest waiting stretch to the server; False when none came within `timeout`."""
        client = self._client
        with self._lock:
            if not self._lock.wait_for(lambda: bool(self._jobs), timeout):
                return False
            turn = self._jobs.popleft()
            if client is None or not self._current(turn):
                return True
            audio, seconds = turn.audio, turn.seconds
            turn.audio = b""
            self.sent += 1
        try:
            answer = client.stt(audio, seconds, self._hints)
        except ServerUnavailable as error:
            text, source = turn.text, LOCAL_SOURCE
            failed = str(error)
        else:
            text, source = answer.text, SERVER_SOURCE.format(model=answer.model)
            failed = ""
        with self._lock:
            if not self._current(turn):
                return True
            turn.text, turn.source = text, source
            if failed:
                self.fell_back += 1
                self.local_turns += 1
            else:
                self.server_turns += 1
        if failed:
            self._log(f"stt fell back to tiny.en: {failed}")
        return True

    def _current(self, turn: _Turn) -> bool:
        """Whether `turn` belongs to the session open now. Holds the lock."""
        return self._open and turn.session == self._session

    def start(self) -> None:
        """Run `work` on a thread of its own until `stop`."""
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run, name="listener-session", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread; a request under way is waited for, a little."""
        self._stopping.set()
        with self._lock:
            self._lock.notify_all()
        if self._thread is not None:
            self._thread.join(STOP_TIMEOUT_SECONDS)
            self._thread = None

    def _run(self) -> None:
        while not self._stopping.is_set():
            self.work()

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()
