"""`make server-echo-fixture`: the echo check's clip of the server's voice (MV-26).

    python -m autobot_server.tts_fixture

Run on `GAMEON1`. `make echo-check`, on the NUC, plays every voice that
comes out of the speaker and measures whether autobot hears itself in it
(edge control plane spec EC-4). The piper voices' clips are made on the NUC
by `tests/fixtures/audio/synthesise.py`. Mother's server voice can only be
made where its engine is, so its clip is made here: the first wake phrase
followed by each reflex phrase of `config/autobot.toml`, one pair at a time
with a second of silence between them, in the installed profile's voice,
resampled to 16 kHz mono, padded with silence and mixed with low seeded
noise as the other fixtures are.

It writes `tests/fixtures/audio/echo-check-mother-server.wav`, and nothing
else. This is the one deliberate write of synthesised audio on this host:
the server and the console never write audio. The file is committed from
here like the other fixtures. It is synthesised speech of the committed
phrases, never a recording (TS-5, MV-24).

The engine is loaded from its local directory only, as the server loads it;
nothing is fetched. numpy, which the engine brings, is imported here and
not by the server.
"""

from __future__ import annotations

import socket
import sys
import tomllib
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from autobot_server.config import (
    ServerConfigError,
    config_path,
    load_settings,
    resolve_checkout_path,
)
from autobot_server.hostcheck import WrongHostError, require_server_host
from autobot_server.job import NotReady
from autobot_server.profiles import effective
from autobot_server.tts import KokoroEngine, TtsEngine, Utterance

# Where the clip goes, and what the NUC's echo check looks for.
FIXTURE = Path("tests/fixtures/audio/echo-check-mother-server.wav")
# The fixtures' format, and how the others are padded and mixed
# (`tests/fixtures/audio/synthesise.py`).
SAMPLE_RATE = 16000
LEAD_SECONDS = 0.8
TAIL_SECONDS = 1.2
GAP_SECONDS = 1.0
NOISE_LEVEL = 60.0
SEED = 20261129


class FixtureError(Exception):
    """The clip cannot be made. The message is one line."""


def phrases(data: dict[str, Any]) -> tuple[str, list[str]]:
    """The first wake phrase and every reflex phrase of a parsed configuration."""
    wakes = data.get("wake_phrases")
    reflexes = data.get("reflexes")
    wake = wakes[0].get("phrase") if isinstance(wakes, list) and wakes else None
    said = (
        [entry.get("phrase") for entry in reflexes if isinstance(entry, dict)]
        if isinstance(reflexes, list)
        else []
    )
    if not isinstance(wake, str) or not wake.strip():
        raise FixtureError("config/autobot.toml has no wake phrase to say")
    words = [phrase for phrase in said if isinstance(phrase, str) and phrase.strip()]
    if not words:
        raise FixtureError("config/autobot.toml has no reflex phrase to say")
    return wake.strip(), words


def lines(wake: str, reflexes: Sequence[str]) -> list[str]:
    """What the clip says: the wake phrase and a reflex phrase, a pair to a line."""
    return [f"{wake.capitalize()}, {reflex}." for reflex in reflexes]


def resample(samples: Any, rate: int, to: int = SAMPLE_RATE) -> Any:
    """`samples`, float, from `rate` to `to` Hz: smoothed, then read off by interpolation."""
    import numpy as np

    if rate == to or len(samples) == 0:
        return samples
    if rate > to:
        # A short average keeps what is above the new rate's half from folding back.
        width = max(1, round(rate / to))
        samples = np.convolve(samples, np.ones(width) / width, mode="same")
    count = round(len(samples) * to / rate)
    return np.interp(np.arange(count) * (rate / to), np.arange(len(samples)), samples)


def build(
    engine: TtsEngine, voice: str, wake: str, reflexes: Sequence[str], seed: int = SEED
) -> bytes:
    """The clip's samples, 16 kHz mono 16-bit PCM: each line spoken, a second apart."""
    import numpy as np

    gap = np.zeros(int(GAP_SECONDS * SAMPLE_RATE))
    pieces: list[Any] = []
    for line in lines(wake, reflexes):
        chunks = list(engine.run(Utterance(line, voice)))
        if not chunks:
            raise FixtureError(f"the engine made no audio for {line!r}")
        spoken = np.concatenate(
            [np.frombuffer(chunk.samples, dtype="<i2") for chunk in chunks]
        ).astype(np.float64)
        if pieces:
            pieces.append(gap)
        pieces.append(resample(spoken, chunks[0].sample_rate))
    lead = np.zeros(int(LEAD_SECONDS * SAMPLE_RATE))
    tail = np.zeros(int(TAIL_SECONDS * SAMPLE_RATE))
    padded = np.concatenate([lead, *pieces, tail])
    noisy = padded + np.random.default_rng(seed).normal(0.0, NOISE_LEVEL, len(padded))
    clipped: bytes = np.clip(np.round(noisy), -32768, 32767).astype("<i2").tobytes()
    return clipped


def write_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(pcm)


def main(
    hostname: Callable[[], str] = socket.gethostname,
    make: Callable[[Path], TtsEngine] = KokoroEngine,
) -> int:
    try:
        settings = load_settings()
        require_server_host(hostname(), settings.hostname)
        profile = effective(settings)
        if not profile.tts.voice:
            raise FixtureError(
                "the installed profile names no voice: choose and install one on the "
                "console's Mother: voice screen first"
            )
        with config_path().open("rb") as handle:
            wake, reflexes = phrases(tomllib.load(handle))
        engine = make(resolve_checkout_path(profile.tts.model))
        engine.load()
        pcm = build(engine, profile.tts.voice, wake, reflexes)
        path = resolve_checkout_path(FIXTURE)
        write_wav(path, pcm)
    except (FixtureError, NotReady, ServerConfigError, WrongHostError) as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"cannot write the fixture: {error.strerror}", file=sys.stderr)
        return 1
    seconds = len(pcm) / 2 / SAMPLE_RATE
    print(f"wrote {path}: {seconds:.2f} s in {profile.tts.voice}")
    print("commit it from here, as the other fixtures are committed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
