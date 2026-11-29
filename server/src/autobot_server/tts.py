"""Text-to-speech: `POST /v1/tts`, Mother's voice (MV-1 to MV-7, MV-18).

The `tts` job runs one speech engine on the card, from the directory the
profile's `tts_model` names under the checkout's `models/`. The NUC sends
one sentence and the persona who speaks it, `mother`; the profile maps that
persona to the engine's voice, `tts_voice`, so the NUC never names an
engine voice (MV-18). While no voice is chosen the job is not ready, and
says "no voice chosen" in `/health`, and the NUC speaks with piper.

The answer is a stream of server-sent events on the same port (MV-2): one
`event: audio` for each chunk of 16-bit mono PCM as the engine makes it, the
sample rate in the first, then `event: done` with the audio's length, the
time to the first chunk, the engine's model and the voice. An engine that
fails after the headers ends the stream with one `event: error`. Closing the
connection is the cancel: the job's place is given back and the engine stops
between two clauses.

The sentence is held in the endpoint's locals and the stream's closure while
it is spoken and then dropped: it is never written, kept or logged, and
neither is the audio (MV-3). The log line of a request is the app's: method,
endpoint, size, duration, status. Each request stands alone (MV-4).

The engine is loaded from its local directory only. The offline environment
is set before the engine's libraries are imported, so that nothing of them
reaches the network (MV-7, `CONVENTIONS.md` "Local-only speech"); the server
keeps its own copy of that environment because it does not import `autobot`.
A missing file makes the job not ready, with the reason; it is never a
fetch: `make server-fetch-models` is the one downloader on this host.

The engine is the `kokoro` package's `KModel`, Kokoro-82M (plan choice 1).
It synthesises a segment whole, so a sentence is cut at its clause ends and
each clause is a chunk: the first leaves before the rest is made (plan
choice 2). The tests run on a fake engine and need neither `kokoro` nor
torch (MV-22).
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import time
import wave
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from autobot_server.app import EVENT_STREAM_TYPE, Endpoint, Response, request_json
from autobot_server.contract import (
    FORMAT_PCM16,
    PERSONA_MOTHER,
    TTS_TEXT_CHARS,
    ContractError,
    JobHealth,
    TtsAudio,
    TtsDone,
    TtsError,
    TtsRequest,
    format_event,
)
from autobot_server.job import NOT_READY, Job, NotReady, Source, current, one_line
from autobot_server.profiles import KOKORO_FILES, VOICE_SUFFIX, VOICES_DIR

TTS_PATH = "/v1/tts"

# Why the job is not ready while the profile names no voice (MV-18).
NO_VOICE = "no voice chosen"
# What `/health` says of a server built without the job.
NO_ENGINE = "no text-to-speech engine"
# The committed preview sentence (MV-24): what the Voices screen plays when
# nothing is typed, and the engine's warm-up. It is text, never a recording.
PREVIEW_LINE = "This is Mother. The house is quiet, and everything is in order."

# The engine's name in `/health` and in each `done` event.
KOKORO_NAME = "kokoro-82m"
# Kokoro's output: 24 kHz mono.
KOKORO_SAMPLE_RATE = 24000
# 16-bit PCM: two bytes a sample, and its full scale.
SAMPLE_WIDTH = 2
INT16_MAX = 32767
# Where a sentence is cut into clauses: after `,`, `;`, `:` or a sentence's
# end, at the white space that follows.
_CLAUSE_END = re.compile(r"(?<=[,;:.!?])\s+")

# Environment that keeps the speech libraries off the network, the same as
# `autobot_server.stt`'s. It must be set before the engine's libraries are
# imported: call `enforce_offline()` first.
_OFFLINE_ENV = {
    "ORT_DISABLE_TELEMETRY": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
    "DO_NOT_TRACK": "1",
}


def enforce_offline() -> None:
    """Set the offline environment. Call before importing the engine's libraries."""
    os.environ.update(_OFFLINE_ENV)


@dataclass(frozen=True)
class Chunk:
    """One piece of a sentence's audio: 16-bit mono PCM, little-endian."""

    samples: bytes
    sample_rate: int


@dataclass(frozen=True)
class Utterance:
    """One sentence for the engine, and the engine's voice to speak it in.

    The text is held only while the request runs (MV-3).
    """

    text: str
    voice: str


class TtsEngine(Protocol):
    """A speech engine behind the `tts` job: Kokoro on the card, or a test fake."""

    @property
    def model(self) -> str:
        """The engine's name, as `/health` reports it."""
        ...

    @property
    def sample_rate(self) -> int:
        """The rate of the samples it makes, in Hz."""
        ...

    @property
    def path(self) -> Path:
        """The directory it loads from."""
        ...

    def voices(self) -> tuple[str, ...]:
        """The voices it offers, by name. No model is loaded to answer."""
        ...

    def reconfigure(self, path: Path) -> None:
        """Name another directory, and drop what is loaded."""
        ...

    def load(self) -> None:
        """Load the model from its local files; `NotReady` when one is missing."""
        ...

    def warm_up(self) -> None:
        """Speak the preview line once, so that the first real sentence is quick."""
        ...

    def run(self, request: Utterance) -> Iterator[Chunk]:
        """The sentence's audio, a chunk at a time as it is made."""
        ...


def clauses(text: str) -> list[str]:
    """`text` cut at its clause ends: each piece is synthesised whole (plan choice 2)."""
    return [piece for piece in _CLAUSE_END.split(text.strip()) if piece.strip()]


class KokoroEngine:
    """Kokoro-82M on CUDA, in float16, loaded from a local directory only (MV-6, MV-7).

    The directory holds `config.json`, `kokoro-v1_0.pth` and `voices/`, one
    `.pt` file a voice. A voice's first letter is its language, as Kokoro
    names them (`a` American English, `b` British English).
    """

    def __init__(self, path: Path):
        self._path = path
        self._model: Any = None
        # A pipeline for each language code, made when first spoken in.
        self._pipelines: dict[str, Any] = {}

    @property
    def model(self) -> str:
        return KOKORO_NAME

    @property
    def sample_rate(self) -> int:
        return KOKORO_SAMPLE_RATE

    @property
    def path(self) -> Path:
        return self._path

    def voices(self) -> tuple[str, ...]:
        directory = self._path / VOICES_DIR
        if not directory.is_dir():
            return ()
        return tuple(
            sorted(
                found.stem
                for found in directory.iterdir()
                if found.suffix == VOICE_SUFFIX
            )
        )

    def reconfigure(self, path: Path) -> None:
        self._path = path
        self._model = None
        self._pipelines = {}

    def load(self) -> None:
        for name in KOKORO_FILES:
            if not (self._path / name).is_file():
                raise NotReady(
                    f"text-to-speech model file is missing: {self._path / name} "
                    "(models are never downloaded at run time; "
                    "'make server-fetch-models' fetches them)"
                )
        if not self.voices():
            raise NotReady(
                f"the text-to-speech model has no voices: {self._path / VOICES_DIR} "
                "('make server-fetch-models' fetches them)"
            )
        enforce_offline()
        try:
            from kokoro import KModel
        except ImportError:
            raise NotReady(
                "the kokoro package is not installed: 'make server-setup' installs it"
            ) from None
        model = KModel(
            config=str(self._path / KOKORO_FILES[0]),
            model=str(self._path / KOKORO_FILES[1]),
        )
        self._model = model.to("cuda").eval()
        self._pipelines = {}

    def warm_up(self) -> None:
        for _chunk in self.run(Utterance(PREVIEW_LINE, self.voices()[0])):
            pass

    def run(self, request: Utterance) -> Iterator[Chunk]:
        if self._model is None:
            raise NotReady("the text-to-speech model is not loaded")
        voice = self._path / VOICES_DIR / f"{request.voice}{VOICE_SUFFIX}"
        if not voice.is_file():
            raise NotReady(f"the voice {request.voice!r} has no file: {voice}")
        return self._speak(request.text, request.voice, voice)

    def _pipeline(self, voice: str) -> Any:
        from kokoro import KPipeline

        code = voice[:1]
        if code not in self._pipelines:
            self._pipelines[code] = KPipeline(lang_code=code, model=self._model)
        return self._pipelines[code]

    def _speak(self, text: str, name: str, voice: Path) -> Generator[Chunk]:
        import torch

        pipeline = self._pipeline(name)
        for clause in clauses(text):
            # Half precision on the card: the 2080 Ti's budget line is 512 MiB.
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
                made = [result.audio for result in pipeline(clause, voice=str(voice))]
            for audio in made:
                if audio is None:
                    continue
                samples = (
                    (audio.detach().float().clamp(-1.0, 1.0) * INT16_MAX)
                    .to(torch.int16)
                    .cpu()
                    .numpy()
                    .astype("<i2")
                    .tobytes()
                )
                if samples:
                    # A closed stream stops here, between two clauses.
                    yield Chunk(samples, KOKORO_SAMPLE_RATE)


class TtsJob:
    """The `tts` job: the engine's readiness, and the voice the profile names (MV-5, MV-18).

    `voice` gives the running profile's `tts_voice` at each call. While it
    is empty the job is not ready with `NO_VOICE`, whatever the engine's
    state, and refuses the NUC's requests; `speak` still runs the engine,
    so that the console can preview a voice before one is chosen (MV-20).
    """

    def __init__(self, job: Job[Utterance, Iterator[Chunk]], voice: Callable[[], str]):
        self._job = job
        self._voice = voice

    @property
    def name(self) -> str:
        return self._job.name

    @property
    def voice(self) -> str:
        """The engine's voice Mother speaks in now; empty when none is chosen."""
        return self._voice()

    @property
    def state(self) -> str:
        return self._job.state if self.voice else NOT_READY

    @property
    def admitted(self) -> int:
        return self._job.admitted

    def health(self) -> JobHealth:
        health = self._job.health()
        voice = self.voice
        if not voice:
            return JobHealth(ready=False, model=health.model, reason=NO_VOICE)
        return JobHealth(
            ready=health.ready, model=health.model, reason=health.reason, voice=voice
        )

    def start(self) -> None:
        self._job.start()

    def reload(self) -> None:
        self._job.reload()

    def tick(self) -> None:
        self._job.tick()

    def run(self, request: Utterance) -> Iterator[Chunk]:
        return self.stream(request)

    def stream(self, request: Utterance) -> Iterator[Chunk]:
        """The NUC's sentence: refused while no voice is chosen."""
        if not self.voice:
            raise NotReady(f"{self.name} is not ready: {NO_VOICE}")
        return self._job.stream(request)

    def speak(self, request: Utterance) -> Iterator[Chunk]:
        """A sentence in any voice of the engine, for the console's preview (MV-20)."""
        return self._job.stream(request)


class Speaks(Protocol):
    """What the endpoint needs of the job: a sentence in, its chunks out."""

    def stream(self, request: Utterance) -> Iterator[Chunk]: ...


class TtsStream:
    """A spoken sentence as server-sent events, a chunk of bytes to an event."""

    def __init__(
        self,
        chunks: Iterator[Chunk],
        model: str,
        voice: str,
        started: float,
        clock: Callable[[], float],
    ):
        self._chunks = chunks
        self._events = _events(chunks, model, voice, started, clock)

    def __iter__(self) -> Iterator[bytes]:
        return self

    def __next__(self) -> bytes:
        return next(self._events)

    def close(self) -> None:
        """End the stream and give the job's place back, from any thread (MV-2)."""
        try:
            with contextlib.suppress(ValueError):
                # "generator already executing": it waits on another thread.
                self._events.close()
        finally:
            with contextlib.suppress(ValueError):
                _close(self._chunks)


def _events(
    chunks: Iterator[Chunk],
    model: str,
    voice: str,
    started: float,
    clock: Callable[[], float],
) -> Generator[bytes]:
    frames = 0
    rate = 0
    first: float | None = None
    try:
        for chunk in chunks:
            if first is None:
                first = clock() - started
                rate = chunk.sample_rate
                event = TtsAudio.from_samples(chunk.samples, chunk.sample_rate)
            else:
                event = TtsAudio.from_samples(chunk.samples)
            frames += len(chunk.samples) // SAMPLE_WIDTH
            yield format_event(event).encode("utf-8")
    except Exception as error:  # noqa: BLE001
        # The headers are sent: the NUC is told in the stream, and falls back.
        yield format_event(TtsError(error=one_line(error))).encode("utf-8")
        return
    finally:
        _close(chunks)
    done = TtsDone(
        duration_seconds=round(frames / rate, 4) if rate else 0.0,
        first_chunk_seconds=round(first or 0.0, 3),
        model=model,
        voice=voice,
    )
    yield format_event(done).encode("utf-8")


def _close(chunks: Iterator[Chunk]) -> None:
    closer = getattr(chunks, "close", None)
    if callable(closer):
        closer()


def check_text(text: str, where: str = "TtsRequest.text") -> str:
    """`text` as a sentence the engine may be given; `ContractError` otherwise (MV-1)."""
    if not text.strip():
        raise ContractError(f"{where} is empty")
    if len(text) > TTS_TEXT_CHARS:
        raise ContractError(
            f"{where} is {len(text)} characters, over the {TTS_TEXT_CHARS} of one request"
        )
    return text


def tts_endpoint(
    job: Speaks,
    voice: Source[str],
    model: Source[str],
    *,
    clock: Callable[[], float] = time.monotonic,
) -> Endpoint:
    """`POST /v1/tts`: one sentence through `job`, as a stream of audio events.

    `voice` is the engine's voice the running profile maps `mother` to, and
    `model` the engine's name, each read at the request so that an install
    applies without a restart (MV-18).
    """

    def endpoint(body: bytes) -> Response:
        request = TtsRequest.from_json(request_json(body))
        text = check_text(request.text)
        if request.voice != PERSONA_MOTHER:
            raise ContractError(
                f"TtsRequest.voice {request.voice!r} is not a persona the server "
                f"speaks as: {PERSONA_MOTHER}"
            )
        if request.format != FORMAT_PCM16:
            raise ContractError(
                f"TtsRequest.format {request.format!r} is not: {FORMAT_PCM16}"
            )
        # With no voice chosen the job refuses, `503`, as a job not ready does.
        spoken_in = current(voice)
        started = clock()
        chunks = job.stream(Utterance(text, spoken_in))
        return Response(
            200,
            (("Content-Type", EVENT_STREAM_TYPE),),
            TtsStream(chunks, current(model), spoken_in, started, clock),
        )

    return endpoint


def wav_bytes(chunks: Iterator[Chunk], sample_rate: int) -> bytes:
    """`chunks` as one WAV file, built in memory: nothing is written (MV-20).

    The rate is the first chunk's, or `sample_rate` when there is none.
    """
    pieces = list(chunks)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(pieces[0].sample_rate if pieces else sample_rate)
        writer.writeframes(b"".join(piece.samples for piece in pieces))
    return buffer.getvalue()
