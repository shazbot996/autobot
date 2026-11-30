"""Speech-to-text: `POST /v1/stt` (IS-6, IS-7, IS-8, IS-16).

The `stt` job runs faster-whisper `large-v3-turbo` on the card, from the
directory `[server] stt_model` names under the checkout's `models/`, in the
compute type `[server] stt_compute_type` names (IS-10). The caller never
names the model (IS-8).

The model is loaded from its local directory only. The offline environment
is set before faster-whisper is imported, so neither its Hugging Face code
nor onnxruntime reaches the network (IS-7, `CONVENTIONS.md` "Local-only
speech"). The server keeps its own copy of that environment because it does
not import `autobot`. A missing directory makes the job not ready, with the
reason; it is never a fetch: `make server-fetch-models` is the one
downloader on this host.

A request is one utterance as a WAV file, 16 kHz mono 16-bit PCM, the format
the listener records; anything else is `400`. It is decoded with the
standard library's `wave`, in memory. The samples live in one local variable
while the model transcribes them and are then dropped: nothing is written,
kept or forwarded (IS-6).

The request's hints, autobot's own words, are given to the model as
hotwords, worded as a glossary entry as the NUC's `text_match` engine words
its phrase ("Glossary: autobot, weather."), which tells the decoder how the
words are spelled without forcing them onto other speech (IS-16).
"""

from __future__ import annotations

import io
import os
import time
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from autobot_server.app import Endpoint, Response, json_response, request_json
from autobot_server.config import ServerSettings, resolve_checkout_path
from autobot_server.contract import ContractError, Segment, SttRequest, SttResponse
from autobot_server.job import NotReady, Runs, Source, current
from autobot_server.profiles import (
    DEFAULT_HOTWORDS_WORDING,
    HINTS_PLACEHOLDER,
    WHISPER_FILES,
    SttOptions,
    effective,
)

STT_PATH = "/v1/stt"

# The one audio format the endpoint takes, as the listener records it (IS-8).
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
INT16_FULL_SCALE = 32768.0

# The owner speaks English, and a short command is too little audio for the
# model to tell its language reliably.
LANGUAGE = "en"
# The beam size, the VAD filter, the wording of the hints and the initial
# prompt are the profile's `SttOptions` (IC-26); see the module docstring
# for the wording.
# The warm-up: one second of silence, so that the first real request does not
# pay for CUDA's first kernels.
WARM_UP_SECONDS = 1.0

# Environment that keeps the speech libraries off the network, the same as the
# NUC's `autobot.listener.models._OFFLINE_ENV`. It must be set before
# faster-whisper is imported: call `enforce_offline()` first.
_OFFLINE_ENV = {
    "ORT_DISABLE_TELEMETRY": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
    "DO_NOT_TRACK": "1",
}


def enforce_offline() -> None:
    """Set the offline environment. Call before importing faster-whisper."""
    os.environ.update(_OFFLINE_ENV)


@dataclass(frozen=True)
class Utterance:
    """One utterance for the model: its samples and the NUC's hints.

    `pcm` is the WAV file's frames, 16 kHz mono 16-bit little-endian; it is
    held only while the request runs (IS-6).
    """

    pcm: bytes
    # autobot's own words, as the NUC sent them (IS-16); worded for the
    # model by `hotwords` with the options' wording.
    hints: tuple[str, ...] = ()


@dataclass(frozen=True)
class Transcribed:
    """What the model heard: the text, its language and its segments."""

    text: str
    language: str
    segments: tuple[Segment, ...]


class SpeechModel(Protocol):
    """A loaded speech-to-text model: faster-whisper on the card, or a test fake."""

    def transcribe(self, utterance: Utterance, options: SttOptions) -> Transcribed:
        """The transcript of `utterance`, decoded as `options` says."""
        ...


# Loads the model from its directory in a compute type.
type SpeechLoader = Callable[[Path, str], SpeechModel]


def whisper_arguments(utterance: Utterance, options: SttOptions) -> dict[str, Any]:
    """What faster-whisper's `transcribe` is given beside the samples."""
    arguments: dict[str, Any] = {
        "language": LANGUAGE,
        "beam_size": options.beam_size,
        # One pass at temperature 0: deterministic, and bounded in time.
        "temperature": 0.0,
        "condition_on_previous_text": False,
        # Off by default: the NUC's VAD has already cut the utterance (IS-8).
        "vad_filter": options.vad_filter,
        "hotwords": hotwords(utterance.hints, options.hotwords_wording),
        "initial_prompt": options.initial_prompt or None,
    }
    if options.vad_filter:
        arguments["vad_parameters"] = {
            "threshold": options.vad_threshold,
            "min_silence_duration_ms": options.vad_min_silence_ms,
        }
    return arguments


class Whisper:
    """faster-whisper on CUDA, loaded from a local directory only."""

    def __init__(self, path: Path, compute_type: str):
        enforce_offline()
        from faster_whisper import WhisperModel

        self._model: Any = WhisperModel(
            str(path),
            device="cuda",
            compute_type=compute_type,
            local_files_only=True,
        )

    def transcribe(self, utterance: Utterance, options: SttOptions) -> Transcribed:
        import numpy as np

        samples = (
            np.frombuffer(utterance.pcm, dtype="<i2").astype(np.float32)
            / INT16_FULL_SCALE
        )
        found, info = self._model.transcribe(
            samples, **whisper_arguments(utterance, options)
        )
        segments = tuple(
            Segment(
                start_seconds=round(float(segment.start), 2),
                end_seconds=round(float(segment.end), 2),
                text=str(segment.text).strip(),
            )
            for segment in found
        )
        return Transcribed(
            text=" ".join(segment.text for segment in segments if segment.text),
            language=str(info.language),
            segments=segments,
        )


class WhisperJob:
    """The `stt` job's engine: the profile's speech model, kept resident.

    `options` are the per-request settings, changed with `set_options`
    without a load. `reconfigure` names another model directory or
    compute type and drops the loaded model, so that the job's next
    start loads again (IC-6).
    """

    def __init__(
        self,
        path: Path,
        compute_type: str,
        options: SttOptions | None = None,
        *,
        loader: SpeechLoader = Whisper,
    ):
        self._path = path
        self._compute_type = compute_type
        self._options = options or SttOptions(
            model=str(path), compute_type=compute_type
        )
        self._loader = loader
        self._model: SpeechModel | None = None

    @classmethod
    def from_settings(
        cls, settings: ServerSettings, *, loader: SpeechLoader = Whisper
    ) -> WhisperJob:
        """The engine of the profile the server runs: the installed one, or `[server]`'s."""
        options = effective(settings).stt
        return cls(
            resolve_checkout_path(options.model),
            options.compute_type,
            options,
            loader=loader,
        )

    @property
    def options(self) -> SttOptions:
        """The settings each request is transcribed with."""
        return self._options

    @property
    def path(self) -> Path:
        return self._path

    @property
    def compute_type(self) -> str:
        return self._compute_type

    def set_options(self, options: SttOptions) -> None:
        """Transcribe with `options` from the next request on; nothing is loaded."""
        self._options = options

    def reconfigure(self, path: Path, compute_type: str) -> None:
        """Name another model or compute type, and drop the loaded model."""
        self._path = path
        self._compute_type = compute_type
        self._model = None

    @property
    def model(self) -> str:
        """The model's name, as `/health` and each response report it: its directory's."""
        return self._path.name

    def load(self) -> None:
        """Load the model from its directory; `NotReady` naming what is missing."""
        for name in WHISPER_FILES:
            if not (self._path / name).is_file():
                raise NotReady(
                    f"speech-to-text model file is missing: {self._path / name} "
                    "(models are never downloaded at run time; "
                    "'make server-fetch-models' fetches them)"
                )
        self._model = self._loader(self._path, self._compute_type)

    def warm_up(self) -> None:
        """Transcribe one second of silence."""
        frames = int(SAMPLE_RATE * WARM_UP_SECONDS)
        self.loaded().transcribe(Utterance(bytes(frames * SAMPLE_WIDTH)), self._options)

    def run(self, request: Utterance) -> Transcribed:
        """The model's transcript of one utterance."""
        return self.loaded().transcribe(request, self._options)

    def loaded(self) -> SpeechModel:
        """The loaded model; `NotReady` when there is none."""
        if self._model is None:
            raise NotReady("the speech-to-text model is not loaded")
        return self._model


def decode_wav(audio: bytes) -> tuple[bytes, float]:
    """The frames of a 16 kHz mono 16-bit WAV file and its seconds; `ContractError` else."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as reader:
            rate = reader.getframerate()
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            count = reader.getnframes()
            pcm = reader.readframes(count)
    except (wave.Error, EOFError):
        raise ContractError(
            "SttRequest.audio_base64 is not a WAV file of 16-bit PCM"
        ) from None
    if (rate, channels, width) != (SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH):
        raise ContractError(
            f"the audio is {rate} Hz, {channels} channel(s), {width * 8}-bit: "
            f"it must be {SAMPLE_RATE} Hz, mono, {SAMPLE_WIDTH * 8}-bit PCM"
        )
    frames = len(pcm) // (CHANNELS * SAMPLE_WIDTH)
    return pcm, frames / SAMPLE_RATE


def hotwords(
    hints: Sequence[str], wording: str = DEFAULT_HOTWORDS_WORDING
) -> str | None:
    """The hints put to the model in `wording`; none when there are none."""
    words = [hint.strip() for hint in hints if hint.strip()]
    return wording.replace(HINTS_PLACEHOLDER, ", ".join(words)) if words else None


def stt_endpoint(
    job: Runs[Utterance, Transcribed],
    model: Source[str],
    *,
    clock: Callable[[], float] = time.monotonic,
) -> Endpoint:
    """`POST /v1/stt`: the request's WAV through `job`, as the IS-8 body."""

    def endpoint(body: bytes) -> Response:
        request = SttRequest.from_json(request_json(body))
        pcm, duration = decode_wav(request.audio)
        started = clock()
        heard = job.run(Utterance(pcm, tuple(request.hints)))
        elapsed = clock() - started
        answer = SttResponse(
            text=heard.text,
            language=heard.language,
            segments=heard.segments,
            duration_seconds=round(duration, 2),
            elapsed_seconds=round(elapsed, 3),
            model=current(model),
        )
        return json_response(200, answer.to_json())

    return endpoint
