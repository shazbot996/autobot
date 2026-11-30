"""Fakes for the server's tests: the card, the models and the clock (IS-12).

No test of the server needs a GPU, a model or a network: the card is a
`FakeGpu`, every model is a `FakeEngine`, the voice is a `FakeTtsEngine`, and the token file is written in a
temporary directory at mode `0600`.
"""

from __future__ import annotations

import io
import json
import threading
import urllib.error
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from autobot_server.app import App, Endpoint, Response, json_response, request_json
from autobot_server.contract import (
    GpuMemory,
    Health,
    Message,
    Segment,
    Tool,
    contract_dir,
)
from autobot_server.gpu import GpuError
from autobot_server.health import Status
from autobot_server.job import Job, NotReady, Readiness
from autobot_server.profiles import Sampling, SttOptions
from autobot_server.runtime import Answer, LanguageModel, Request, Token
from autobot_server.stt import Transcribed, Utterance
from autobot_server.tts import Chunk, TtsJob
from autobot_server.tts import Utterance as Sentence

TOKEN = "a-test-token-that-is-not-a-secret"
BEARER = {"Authorization": f"Bearer {TOKEN}"}


class FakeGpu:
    """A card with the memory of `server/contract/health.json`, or none at all."""

    def __init__(
        self, used_mib: int = 7650, free_mib: int = 3360, broken: bool = False
    ):
        self.used_mib = used_mib
        self.free_mib = free_mib
        self.broken = broken

    def memory(self) -> GpuMemory:
        if self.broken:
            raise GpuError("nvidia-smi not found: the WSL GPU driver is not installed")
        return GpuMemory(used_mib=self.used_mib, free_mib=self.free_mib)


class FakeClock:
    """A monotonic clock that moves only when told to."""

    def __init__(self, now: float = 0.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeEngine:
    """A model that answers each request with itself, and can fail or hold.

    `load_error` and `warm_error` make the load or the warm-up fail;
    `run_error` makes the next run fail. With `hold` set, a run waits until
    `release` is called, so that a test can have one request running while
    it sends others.
    """

    def __init__(self, model: str = "fake-model", *, hold: bool = False):
        self._model = model
        self.loads = 0
        self.warm_ups = 0
        self.runs: list[object] = []
        self.load_error: Exception | None = None
        self.warm_error: Exception | None = None
        self.run_error: Exception | None = None
        self.hold = hold
        self.running = threading.Event()
        self._released = threading.Event()

    @property
    def model(self) -> str:
        return self._model

    def load(self) -> None:
        self.loads += 1
        if self.load_error is not None:
            raise self.load_error

    def warm_up(self) -> None:
        self.warm_ups += 1
        if self.warm_error is not None:
            raise self.warm_error

    def run(self, request: object) -> object:
        self.runs.append(request)
        if self.run_error is not None:
            error, self.run_error = self.run_error, None
            raise error
        if self.hold:
            self.running.set()
            self._released.wait(timeout=5.0)
        return request

    def release(self) -> None:
        self._released.set()


def pcm(*samples: int) -> bytes:
    """16-bit little-endian PCM of `samples`."""
    return b"".join(sample.to_bytes(2, "little", signed=True) for sample in samples)


class FakeTtsEngine:
    """A speech engine that says scripted chunks, and can fail or be closed (MV-22).

    Each run yields `chunks`. `fail_after` makes a run raise `error` after
    that many chunks. `closed` counts the runs whose iterator was closed
    before its end, as when the NUC hangs up. Nothing is ever written.
    """

    def __init__(
        self,
        chunks: Sequence[bytes] = (pcm(0, 1200, 2400), pcm(1200, 0, -1200)),
        *,
        model: str = "kokoro-82m",
        sample_rate: int = 24000,
        voices: Sequence[str] = ("af_heart", "af_bella", "bf_emma"),
        path: Path = Path("models/kokoro/v1.0"),
    ):
        self._model = model
        self._sample_rate = sample_rate
        self._voices = tuple(voices)
        self._path = path
        self.chunks = list(chunks)
        self.loads = 0
        self.warm_ups = 0
        self.runs: list[Sentence] = []
        self.load_error: Exception | None = None
        self.fail_after: int | None = None
        self.error: Exception = RuntimeError("the engine failed")
        self.closed = 0
        self.finished = 0
        # Called before each chunk is given, as a clock's tick.
        self.before_chunk: Callable[[int], None] = lambda number: None

    @property
    def model(self) -> str:
        return self._model

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def path(self) -> Path:
        return self._path

    def voices(self) -> tuple[str, ...]:
        return self._voices

    def reconfigure(self, path: Path) -> None:
        self._path = path

    def load(self) -> None:
        self.loads += 1
        if self.load_error is not None:
            raise self.load_error

    def warm_up(self) -> None:
        self.warm_ups += 1

    def run(self, request: Sentence) -> Iterator[Chunk]:
        self.runs.append(request)
        return self._say()

    def _say(self) -> Iterator[Chunk]:
        try:
            for number, samples in enumerate(self.chunks):
                if self.fail_after is not None and number >= self.fail_after:
                    raise self.error
                self.before_chunk(number)
                yield Chunk(samples, self._sample_rate)
            if self.fail_after is not None and self.fail_after >= len(self.chunks):
                raise self.error
        except GeneratorExit:
            self.closed += 1
            raise
        self.finished += 1


def tts_job(
    engine: FakeTtsEngine, voice: str = "af_heart", clock: FakeClock | None = None
) -> TtsJob:
    """The `tts` job on a fake engine, started, speaking in `voice`."""
    job: Job[Sentence, Iterator[Chunk]] = Job("tts", engine, clock=clock or FakeClock())
    job.start()
    return TtsJob(job, lambda: voice)


def ready_job(
    name: str, model: str, clock: FakeClock | None = None
) -> Job[object, object]:
    """A job whose fake model has loaded and warmed up."""
    job: Job[object, object] = Job(name, FakeEngine(model), clock=clock or FakeClock())
    job.start()
    return job


def health_jobs() -> dict[str, Readiness]:
    """The jobs of `server/contract/health.json`, all ready."""
    return {
        "stt": ready_job("stt", "large-v3-turbo"),
        "route": ready_job("route", "qwen3:8b"),
        "chat": ready_job("chat", "qwen3:8b"),
        # No voice is chosen in the example: not ready, and says so.
        "tts": tts_job(FakeTtsEngine(), ""),
    }


def echo_endpoint(job: Job[object, object]) -> Endpoint:
    """A job endpoint that runs the request's JSON through `job` and answers it."""

    def endpoint(body: bytes) -> Response:
        answer = job.run(request_json(body))
        assert isinstance(answer, Mapping)
        return json_response(200, answer)

    return endpoint


def write_token(directory: Path, token: str = TOKEN, mode: int = 0o600) -> Path:
    """A token file in `directory`, at `mode`."""
    path = directory / "token"
    path.write_text(f"{token}\n", encoding="utf-8")
    path.chmod(mode)
    return path


def make_app(
    jobs: Mapping[str, Readiness] | None = None,
    *,
    gpu: FakeGpu | None = None,
    endpoints: Mapping[str, Endpoint] | None = None,
    admin: Mapping[str, Endpoint] | None = None,
    status: Callable[[], Status] | None = None,
    log: list[str] | None = None,
    clock: FakeClock | None = None,
) -> App:
    """An app with the fake token, the given jobs and endpoints, logging into `log`."""
    lines = log if log is not None else []
    return App(
        token=TOKEN,
        jobs=jobs if jobs is not None else health_jobs(),
        gpu=gpu or FakeGpu(),
        contract_version="1.2",
        endpoints=endpoints,
        admin=admin,
        # The profile and context of `server/contract/health.json`.
        status=status or (lambda: Status(profile="default", context=8192)),
        log=lines.append,
        clock=clock or FakeClock(),
    )


class FakeRuntime:
    """A language model runtime that answers what it is told to, and keeps the calls.

    `answers` are given out in order, the last one again once they run out.
    A whole answer is cut at spaces into tokens when a stream is asked for,
    unless `pieces` says how. `missing` makes `check` fail as a runtime
    without the model does, and `error` makes the next generation fail.
    """

    def __init__(
        self,
        *answers: Answer,
        model: str = "qwen3:8b",
        pieces: tuple[str, ...] | None = None,
    ):
        self._model = model
        self.answers = list(answers) or [Answer(content="ready")]
        self.pieces = pieces
        self.calls: list[Request] = []
        self.context = 0
        self.checks = 0
        self.missing = False
        self.error: Exception | None = None
        self.stream_error: Exception | None = None

    @property
    def model(self) -> str:
        return self._model

    def configure(self, model: str, context: int) -> None:
        self._model = model
        self.context = context

    def check(self) -> None:
        self.checks += 1
        if self.missing:
            raise NotReady(
                f"the runtime does not have the model {self._model}: "
                f"'ollama pull {self._model}' fetches it (the server never pulls)"
            )

    def generate(
        self,
        system: str,
        messages: Sequence[Message],
        schema: dict[str, Any] | None = None,
        tools: Sequence[Tool] = (),
        stream: bool = False,
        sampling: Sampling | None = None,
    ) -> Answer | Iterator[Token]:
        self.calls.append(
            Request(system, tuple(messages), schema, tuple(tools), stream, sampling)
        )
        if self.error is not None:
            error, self.error = self.error, None
            raise error
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return self._tokens(answer) if stream else answer

    def _tokens(self, answer: Answer) -> Iterator[Token]:
        pieces = self.pieces
        if pieces is None:
            words = answer.content.split(" ")
            pieces = tuple(
                word if number == 0 else f" {word}" for number, word in enumerate(words)
            )
        for piece in pieces:
            yield Token(piece)
            if self.stream_error is not None:
                error, self.stream_error = self.stream_error, None
                raise error
        yield Token("", final=answer)


def llm_job(
    name: str, runtime: FakeRuntime, clock: FakeClock | None = None
) -> Job[Request, Answer | Iterator[Token]]:
    """A `route` or `chat` job on `runtime`, loaded and warmed up, its calls cleared."""
    job: Job[Request, Answer | Iterator[Token]] = Job(
        name, LanguageModel(runtime), clock=clock or FakeClock()
    )
    job.start()
    runtime.calls.clear()
    return job


HEARD = Transcribed(
    text="Hey autobot.",
    language="en",
    segments=(Segment(start_seconds=0.0, end_seconds=1.8, text="Hey autobot."),),
)


class FakeSpeechModel:
    """A speech model that hears `heard` and keeps what it was given."""

    def __init__(self, heard: Transcribed = HEARD):
        self.heard = heard
        self.utterances: list[Utterance] = []
        self.options: list[SttOptions] = []
        self.error: Exception | None = None

    def transcribe(self, utterance: Utterance, options: SttOptions) -> Transcribed:
        self.utterances.append(utterance)
        self.options.append(options)
        if self.error is not None:
            error, self.error = self.error, None
            raise error
        return self.heard


class FakeLoader:
    """Hands out one `FakeSpeechModel`, and records what it was asked to load."""

    def __init__(self) -> None:
        self.model = FakeSpeechModel()
        self.loads: list[tuple[Path, str]] = []

    def __call__(self, path: Path, compute_type: str) -> FakeSpeechModel:
        self.loads.append((path, compute_type))
        return self.model


def model_dir(
    root: Path,
    files: tuple[str, ...] = ("model.bin", "config.json", "tokenizer.json"),
    name: str = "large-v3-turbo",
) -> Path:
    """A stand-in speech model directory under `root`, holding `files`."""
    path = root / name
    path.mkdir(parents=True)
    for file in files:
        (path / file).write_bytes(b"")
    return path


class FakeReply:
    """An open reply of Ollama: its lines, read one at a time, and whether it was closed."""

    def __init__(self, lines: Sequence[bytes]):
        self.lines = list(lines)
        self.read = 0
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        for line in self.lines:
            if self.closed:
                return
            self.read += 1
            yield line

    def close(self) -> None:
        self.closed = True


class FakeOllamaHttp:
    """An opener that answers each of Ollama's paths from canned bodies.

    `answers` maps a path (`/api/tags`) to what it answers: one JSON value,
    or a list of them for a reply of several lines, as a pull's or a chat's
    is. A path with no answer is refused `404`, as Ollama refuses it. The
    requests are kept, with their bodies parsed, and so is every reply, with
    how far it was read and whether it was closed.
    """

    def __init__(self, answers: Mapping[str, Any] | None = None):
        self.answers: dict[str, Any] = dict(answers or {})
        self.requests: list[tuple[str, Any]] = []
        self.replies: list[FakeReply] = []
        self.error: Exception | None = None

    def __call__(self, url: str, body: bytes | None, timeout: float) -> FakeReply:
        path = "/" + url.split("://", 1)[-1].split("/", 1)[-1]
        self.requests.append((path, json.loads(body) if body else None))
        if self.error is not None:
            raise self.error
        if path not in self.answers:
            raise urllib.error.HTTPError(
                url,
                404,
                "Not Found",
                None,  # type: ignore[arg-type]
                io.BytesIO(b'{"error": "not found"}'),
            )
        answer = self.answers[path]
        lines = answer if isinstance(answer, list) else [answer]
        reply = FakeReply([json.dumps(line).encode("utf-8") + b"\n" for line in lines])
        self.replies.append(reply)
        return reply

    @property
    def paths(self) -> list[str]:
        return [path for path, _body in self.requests]


class FakeServerLink:
    """The server, as the console calls it: canned health, and every call counted."""

    def __init__(self, health: Mapping[str, Any] | None = None):
        path = contract_dir() / "health.json"
        self.health_body: dict[str, Any] = dict(
            health
            if health is not None
            else json.loads(path.read_text(encoding="utf-8"))
        )
        self.holds = 0
        self.releases = 0
        self.reloads = 0
        self.held = False
        # What a reload answers as loaded again.
        self.reloaded: list[str] = ["route", "chat"]
        self.routes: list[Mapping[str, Any]] = []
        self.route_answer: dict[str, Any] = {}
        self.chats: list[Mapping[str, Any]] = []
        self.chat_lines: list[bytes] = []
        self.replies: list[FakeReply] = []
        # Raised by the next call, as a server that is away raises.
        self.error: Exception | None = None
        # The engine's voices as `/admin/voices` answers, and each line spoken.
        self.voice_answer: dict[str, Any] = {
            "model": "kokoro-82m",
            "directory": "models/kokoro/v1.0",
            "voices": ["af_heart", "af_bella", "bf_emma"],
            "voice": "",
        }
        self.spoken: list[tuple[str, str]] = []

    def _fail(self) -> None:
        if self.error is not None:
            raise self.error

    def health(self) -> Health:
        self._fail()
        return Health.from_json(self.health_body)

    def hold(self) -> dict[str, Any]:
        self._fail()
        self.holds += 1
        self.held = True
        return {"held": True, "held_until_seconds": 600.0, "reloaded": []}

    def release(self) -> dict[str, Any]:
        self._fail()
        self.releases += 1
        self.held = False
        return {"held": False, "held_until_seconds": 0.0, "reloaded": []}

    def reload(self) -> dict[str, Any]:
        self._fail()
        self.reloads += 1
        return {"held": self.held, "held_until_seconds": 0.0, "reloaded": self.reloaded}

    def voices(self) -> dict[str, Any]:
        self._fail()
        return dict(self.voice_answer)

    def speak(self, text: str, voice: str) -> bytes:
        """A WAV that names the voice in its bytes, so a test can tell the sides apart."""
        self._fail()
        self.spoken.append((text, voice))
        return b"RIFF-server-" + voice.encode("ascii")

    def route(self, body: Mapping[str, Any]) -> dict[str, Any]:
        self._fail()
        self.routes.append(body)
        return dict(self.route_answer)

    def chat_stream(self, body: Mapping[str, Any]) -> FakeReply:
        self._fail()
        self.chats.append(body)
        self.replies.append(FakeReply(self.chat_lines))
        return self.replies[-1]


class FakeCommand:
    """A runner of read-only commands that answers what it is told to, and keeps the calls."""

    def __init__(self, output: str = "", status: int = 0):
        self.output = output
        self.status = status
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, arguments: Sequence[str]) -> tuple[int, str]:
        self.calls.append(tuple(arguments))
        return self.status, self.output
