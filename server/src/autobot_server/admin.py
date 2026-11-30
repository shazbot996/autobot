"""The server's admin path: hold, release, reload, speak and voices, for the console only (IC-6, MV-20).

Five `POST` endpoints under `/admin/`, outside `/v1`, so that the NUC's
contract is unchanged and none can be mistaken for a job endpoint. The
dispatch answers them only for a peer on a loopback address that presents
the server's token (`autobot_server.app`); the NUC never calls them.

- `/admin/hold` takes, or renews, the **hold**: while it stands, `route` and
  `chat` report not ready with the reason "held by the console" and send
  nothing to Ollama, so that a candidate model can borrow the card. The NUC
  falls back meanwhile, as it does whenever a job is not ready (IS-4). The
  hold is a lease of ten minutes: a console that dies mid-hold cannot leave
  the house without its home model. `stt` is not held: a hold is about the
  card the language model uses.
- `/admin/release` ends the hold.
- `/admin/reload` reads the configuration file again and runs the profile it
  now names as installed: the model and its context, the route prompt and
  the two samplings, and it warms `route` and `chat` again. The speech
  model is loaded again only when the profile names another model directory
  or compute type; otherwise `stt` stays loaded and its other settings
  apply from the next request. The speech engine of `tts` is loaded again
  only when the profile names another `tts_model`; a change of voice alone
  loads nothing, and applies from the next sentence (MV-19).
- `/admin/speak` takes `{text, voice}`, where `voice` is any voice of the
  engine, and answers the sentence as a WAV file built in memory. It is
  how the console previews a voice (MV-20). It runs through the `tts` job,
  so it shares the job's one running place; the text is capped as
  `/v1/tts` caps it, and neither it nor the audio is written or logged.
- `/admin/voices` answers the engine's name, the voices it offers, read
  from its directory's file names, and the voice the running profile names.

The first three each answer `{"held": bool, "held_until_seconds": float, "reloaded": [...]}`:
whether the hold stands, the seconds it still has, and the jobs this call
loaded again.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol

from autobot_server.app import Endpoint, Response, json_response, request_json
from autobot_server.config import ServerSettings, load_settings, resolve_checkout_path
from autobot_server.contract import ContractError
from autobot_server.profiles import Profile, SttOptions, effective
from autobot_server.tts import Chunk, Utterance, check_text, wav_bytes

ADMIN_PREFIX = "/admin/"
HOLD_PATH = "/admin/hold"
RELEASE_PATH = "/admin/release"
RELOAD_PATH = "/admin/reload"
SPEAK_PATH = "/admin/speak"
VOICES_PATH = "/admin/voices"

WAV_TYPE = "audio/wav"

# How long a hold stands without being renewed, in seconds (IC-6).
HOLD_SECONDS = 600.0
HOLD_REASON = "held by the console"


class Lease:
    """The console's hold on the card: taken, renewed, released, or lapsed."""

    def __init__(
        self,
        *,
        seconds: float = HOLD_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._seconds = seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._until: float | None = None

    def renew(self) -> None:
        """Take the hold, or keep it for another ten minutes from now."""
        with self._lock:
            self._until = self._clock() + self._seconds

    def release(self) -> None:
        """End the hold."""
        with self._lock:
            self._until = None

    def remaining(self) -> float:
        """The seconds the hold still has; 0 when there is none, or it lapsed."""
        with self._lock:
            if self._until is None:
                return 0.0
            return max(0.0, self._until - self._clock())

    @property
    def held(self) -> bool:
        return self.remaining() > 0.0

    def reason(self) -> str:
        """`held by the console` while the hold stands, otherwise empty."""
        return HOLD_REASON if self.held else ""


class Running:
    """The profile the server runs now; the endpoints read it at each request."""

    def __init__(self, profile: Profile):
        self._lock = threading.Lock()
        self._profile = profile

    @property
    def profile(self) -> Profile:
        with self._lock:
            return self._profile

    def replace(self, profile: Profile) -> None:
        with self._lock:
            self._profile = profile


class Configurable(Protocol):
    """A runtime whose model and context a reload can change."""

    def configure(self, model: str, context: int) -> None: ...


class Reloadable(Protocol):
    """A job that can load its model again."""

    def reload(self) -> None: ...


class SpeechEngine(Protocol):
    """What a reload needs of the `stt` job's engine."""

    @property
    def path(self) -> Path: ...

    @property
    def compute_type(self) -> str: ...

    def set_options(self, options: SttOptions) -> None: ...

    def reconfigure(self, path: Path, compute_type: str) -> None: ...


class VoiceEngine(Protocol):
    """What a reload and the console's preview need of the `tts` job's engine."""

    @property
    def model(self) -> str: ...

    @property
    def sample_rate(self) -> int: ...

    @property
    def path(self) -> Path: ...

    def voices(self) -> tuple[str, ...]: ...

    def reconfigure(self, path: Path) -> None: ...


class Previews(Protocol):
    """What `/admin/speak` needs of the `tts` job: a sentence in any engine voice."""

    @property
    def voice(self) -> str: ...

    def speak(self, request: Utterance) -> Iterator[Chunk]: ...


class Reloader:
    """Runs the installed profile again, as the configuration file now names it."""

    def __init__(
        self,
        *,
        running: Running,
        runtime: Configurable,
        speech: SpeechEngine,
        route: Reloadable,
        chat: Reloadable,
        stt: Reloadable,
        voice: VoiceEngine | None = None,
        tts: Reloadable | None = None,
        load: Callable[[], ServerSettings] = load_settings,
        resolve: Callable[[str], Path] = resolve_checkout_path,
    ):
        self._running = running
        self._runtime = runtime
        self._speech = speech
        self._route = route
        self._chat = chat
        self._stt = stt
        # The speech engine and its job; none on a server built without them.
        self._voice = voice
        self._tts = tts
        self._load = load
        self._resolve = resolve
        # One reload at a time.
        self._lock = threading.Lock()

    def reload(self) -> tuple[str, ...]:
        """Read the file, run its installed profile, and name the jobs loaded again.

        A file that cannot be read raises, and nothing changes.
        """
        with self._lock:
            profile = effective(self._load())
            self._runtime.configure(profile.model, profile.context)
            self._running.replace(profile)
            reloaded = ["route", "chat"]
            path = self._resolve(profile.stt.model)
            same_model = (path, profile.stt.compute_type) == (
                self._speech.path,
                self._speech.compute_type,
            )
            self._speech.set_options(profile.stt)
            if not same_model:
                # The speech model loads first: it takes most of the warm-up.
                self._speech.reconfigure(path, profile.stt.compute_type)
                self._stt.reload()
                reloaded.insert(0, "stt")
            if self._voice is not None and self._tts is not None:
                # The voice is read from the running profile at each sentence,
                # so only another engine is a load (MV-19).
                engine = self._resolve(profile.tts.model)
                if engine != self._voice.path:
                    self._voice.reconfigure(engine)
                    self._tts.reload()
                    reloaded.insert(0, "tts")
            self._route.reload()
            self._chat.reload()
            return tuple(reloaded)


def admin_endpoints(
    lease: Lease,
    reloader: Reloader,
    voice: VoiceEngine | None = None,
    tts: Previews | None = None,
) -> dict[str, Endpoint]:
    """The admin endpoints, by path; `speak` and `voices` with a speech engine."""

    def answer(reloaded: tuple[str, ...] = ()) -> Response:
        return json_response(
            200,
            {
                "held": lease.held,
                "held_until_seconds": round(lease.remaining(), 3),
                "reloaded": list(reloaded),
            },
        )

    def hold(body: bytes) -> Response:
        lease.renew()
        return answer()

    def release(body: bytes) -> Response:
        lease.release()
        return answer()

    def reload(body: bytes) -> Response:
        return answer(reloader.reload())

    endpoints: dict[str, Endpoint] = {
        HOLD_PATH: hold,
        RELEASE_PATH: release,
        RELOAD_PATH: reload,
    }
    if voice is None or tts is None:
        return endpoints
    engine, job = voice, tts

    def speak(body: bytes) -> Response:
        # The text lives in this call only: it is not kept, written or logged.
        data = request_json(body)
        if not isinstance(data, dict):
            raise ContractError("the speak request is not a JSON object")
        text, name = data.get("text"), data.get("voice")
        if not isinstance(text, str) or not isinstance(name, str):
            raise ContractError("the speak request needs text and voice, both strings")
        check_text(text, "the text")
        if name not in engine.voices():
            raise ContractError(f"the voice {name!r} is not one the engine offers")
        audio = wav_bytes(job.speak(Utterance(text, name)), engine.sample_rate)
        return Response(200, (("Content-Type", WAV_TYPE),), audio)

    def voices(body: bytes) -> Response:
        return json_response(
            200,
            {
                "model": engine.model,
                "directory": str(engine.path),
                "voices": list(engine.voices()),
                "voice": job.voice,
            },
        )

    endpoints[SPEAK_PATH] = speak
    endpoints[VOICES_PATH] = voices
    return endpoints
