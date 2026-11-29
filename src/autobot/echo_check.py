"""`make echo-check`: measure the echo canceller on the NUC (edge control plane spec EC-4).

It refuses on any host other than `host.nuc_hostname`, with the same line as
the listener's (TS-11), and it refuses while the listener runs, so that the
listener's reflexes do not act on the check's playback.

**The playback test.** It plays one committed fixture for each persona of
`[voices]` (MO-20): `tests/fixtures/audio/echo-check.wav`, autobot's own
piper voice, the `reflex` persona's, and `echo-check-mother.wav`, Mother's.
Each says the wake phrase followed by each reflex phrase, and each is
played to `[audio] output_device` ten times: every voice the speaker
plays is checked against exactly the speech that could make autobot hear
itself.
During each play it records the microphone before echo cancellation
(`[audio] raw_input_device`) and after it (`[audio] input_device`) at once. For
each play it reports how many decibels the cancelled recording is below the
raw one, and whether the NUC's local `tiny.en` heard the wake phrase or a
reflex in the cancelled recording. The cancelled recording is cut into
stretches by the listener's speech gate on Silero VAD, with the reflex
listener's margins, and each stretch is transcribed, as the reflex listener
does (EC-5).

**The double-talk test.** With `--talk` (`make echo-check TALK=1`) it then
asks the owner for ten tries. In each the owner says a reflex over the
playback; it reports whether the reflex was recognised and how fast: the
gate's closing run of quiet frames and the transcription, which is what the
listener's `latency_ms` measures (EC-16).

**The verdict.** `verdict` reports each persona's voice on its own: how far
its playback was cancelled, and whether a wake or a reflex was heard in
it. It passes when all three of EC-4 hold, the first two for every
persona: the playback is at least 20 dB lower in every cancelled
recording, ten plays cause no wake and no reflex, and at least nine of ten
double-talk tries are recognised.
Without `--talk` the third is not measured, and the check does not pass.

**Nothing is kept.** The recordings are held in memory for the length of one
play or one try and dropped after it; nothing is written, and the owner's
voice from the double-talk test never reaches a file (TS-5). Everything runs
on the NUC, and nothing is sent anywhere (CONSTRAINTS.md CN-1, CN-2).

The measures (`attenuation_db`, `heard`, `verdict`) do no audio and are what
the tests run. `sounddevice` and the speech models are loaded only by
`run_check`.
"""

from __future__ import annotations

import argparse
import math
import socket
import sys
import threading
import time
import wave
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from autobot.audio_check import AudioCheckError, resolve_device
from autobot.config import (
    PERSONA_REFLEX,
    Config,
    ConfigError,
    ReflexConfig,
    load_config,
    resolve_repo_path,
)
from autobot.listener.engines.text_match import (
    INT16_FULL_SCALE,
    Transcriber,
    contains_phrase,
)
from autobot.reflexes import match_reflex

# The committed fixtures the playback test plays, one a persona
# (`synthesise.py` makes them): the `reflex` persona's keeps the first name.
FIXTURE_DIR = Path("tests/fixtures/audio")
FIXTURE_NAME = "echo-check"
FIXTURE = FIXTURE_DIR / f"{FIXTURE_NAME}.wav"
# EC-4's pass conditions.
PLAYS = 10
TRIES = 10
MIN_ATTENUATION_DB = 20.0
MIN_RECOGNISED = 9
# How long each recording runs on after the playback, for the room's echo
# and the gate's closing run of quiet frames.
TAIL_SECONDS = 1.0
# The reflex listener's margins, in frames (`autobot.listener.reflex`).
PRE_ROLL_FRAMES = 3
HANGOVER_FRAMES = 6


class EchoCheckError(Exception):
    """The echo check cannot run. The message is one line."""


# The third voice the speaker plays while `[server] tts_enabled` is on:
# Mother in the inference server's voice (MV-26). Its clip is made on
# `GAMEON1`, where the engine is, and committed like the others.
SERVER_VOICE = "mother-server"
MAKE_PIPER = (
    "tests/fixtures/audio/synthesise.py --only echo-check makes one for each "
    "persona of [voices]"
)
MAKE_SERVER = (
    "'make server-echo-fixture' on GAMEON1 makes it, and it is committed from there"
)


def clip_names(config: Config) -> list[str]:
    """Every voice the speaker plays: each persona's, and the server's when it is on."""
    names = list(config.voices.names)
    if config.server.tts_enabled:
        names.append(SERVER_VOICE)
    return names


def load_clips(config: Config, root: Path) -> dict[str, npt.NDArray[np.int16]]:
    """The clip of every voice of `clip_names`, read from under `root`."""
    return {
        name: read_fixture(root / fixture_path(name), config.audio.sample_rate)
        for name in clip_names(config)
    }


def fixture_path(persona: str) -> Path:
    """The clip of `persona`'s voice: `echo-check.wav` for `reflex`, else `echo-check-<persona>.wav`."""
    if persona == PERSONA_REFLEX:
        return FIXTURE
    return FIXTURE_DIR / f"{FIXTURE_NAME}-{persona}.wav"


# --- the measures: no audio ---------------------------------------------------


def rms(samples: npt.NDArray[Any]) -> float:
    """The root mean square of `samples`, in their own units; 0 when there are none."""
    if samples.size == 0:
        return 0.0
    values = samples.astype(np.float64)
    return float(np.sqrt(np.mean(values * values)))


def attenuation_db(raw: npt.NDArray[Any], cancelled: npt.NDArray[Any]) -> float:
    """How many decibels `cancelled` is below `raw`, by their RMS levels.

    Infinite when the cancelled recording is pure silence. A silent raw
    recording has nothing to measure against, and is an `EchoCheckError`.
    """
    raw_level = rms(raw)
    if raw_level == 0.0:
        raise EchoCheckError(
            "the raw recording is pure silence: check [audio] raw_input_device "
            "and the speaker's volume"
        )
    cancelled_level = rms(cancelled)
    if cancelled_level == 0.0:
        return math.inf
    return 20.0 * math.log10(raw_level / cancelled_level)


def heard(
    transcript: str, wake_phrases: Sequence[str], reflexes: Sequence[ReflexConfig]
) -> str | None:
    """What a stretch's transcript would set off in the listener; None when nothing.

    A reflex (`match_reflex`) is named before a wake (`contains_phrase`),
    since a reflex holds a wake phrase too.
    """
    reflex = match_reflex(transcript, wake_phrases, reflexes)
    if reflex is not None:
        return f'reflex "{reflex.phrase}"'
    for phrase in wake_phrases:
        if contains_phrase(transcript, phrase):
            return f'wake "{phrase}"'
    return None


@dataclass(frozen=True)
class Play:
    """One play of the fixture."""

    # How far the cancelled recording is below the raw one, in dB.
    attenuation_db: float
    # What the cancelled recording set off: each wake or reflex heard.
    heard: tuple[str, ...] = ()


@dataclass(frozen=True)
class Try:
    """One double-talk try: a reflex said over the playback."""

    recognised: bool
    # From the last voiced frame to the match, in seconds; None when not recognised.
    seconds: float | None = None


@dataclass(frozen=True)
class Voiced:
    """The plays of one persona's clip."""

    persona: str
    plays: tuple[Play, ...]


@dataclass(frozen=True)
class Results:
    # Each persona's plays, in the order of `[voices]` (MO-20).
    voices: tuple[Voiced, ...]
    # None when the double-talk test was not run.
    tries: tuple[Try, ...] | None = None

    @property
    def plays(self) -> tuple[Play, ...]:
        """Every play, of every persona's clip."""
        return tuple(play for voiced in self.voices for play in voiced.plays)


@dataclass(frozen=True)
class Verdict:
    passed: bool
    # One line for each condition, then the overall line.
    lines: tuple[str, ...]


def _pass(ok: bool) -> str:
    return "pass" if ok else "fail"


def _db(value: float) -> str:
    return "inf dB" if math.isinf(value) else f"{value:.1f} dB"


def _persona_lines(voiced: Voiced) -> tuple[bool, list[str]]:
    """Whether one persona's clip passes EC-4's first two conditions, with a line for each."""
    plays = voiced.plays
    who = voiced.persona
    lines: list[str] = []
    if plays:
        values = [play.attenuation_db for play in plays]
        worst = min(values)
        mean = sum(values) / len(values)
        attenuated = len(plays) >= PLAYS and worst >= MIN_ATTENUATION_DB
        lines.append(
            f"{who}: attenuation: worst {_db(worst)}, mean {_db(mean)} over "
            f"{len(plays)} plays (needs at least {MIN_ATTENUATION_DB:g} dB in "
            f"{PLAYS}): {_pass(attenuated)}"
        )
    else:
        attenuated = False
        lines.append(f"{who}: attenuation: no plays: fail")

    triggers = [
        f"play {number}: {', '.join(play.heard)}"
        for number, play in enumerate(plays, start=1)
        if play.heard
    ]
    quiet = len(plays) >= PLAYS and not triggers
    if triggers:
        lines.append(
            f"{who}: self-triggers: {len(triggers)} of {len(plays)} plays "
            f"({'; '.join(triggers)}): fail"
        )
    else:
        lines.append(
            f"{who}: self-triggers: none in {len(plays)} plays "
            f"(needs none in {PLAYS}): {_pass(quiet)}"
        )
    return attenuated and quiet, lines


def verdict(results: Results) -> Verdict:
    """Whether the canceller passes EC-4's three conditions, with a line for each.

    The first two are held for every persona's voice, each reported in a
    block of its own (MO-20): one persona that fails either fails the check.
    """
    lines: list[str] = []
    played = bool(results.voices)
    if not played:
        lines.append("attenuation: no plays: fail")
    for voiced in results.voices:
        passed, block = _persona_lines(voiced)
        played = played and passed
        lines += block

    if results.tries is None:
        talked = False
        lines.append("double-talk: not run (TALK=1 runs it): fail")
    else:
        recognised = sum(1 for one in results.tries if one.recognised)
        talked = recognised >= MIN_RECOGNISED
        times = [one.seconds for one in results.tries if one.seconds is not None]
        slowest = f", slowest {max(times):.2f} s" if times else ""
        lines.append(
            f"double-talk: {recognised} of {len(results.tries)} recognised{slowest} "
            f"(needs at least {MIN_RECOGNISED} of {TRIES}): {_pass(talked)}"
        )

    passed = played and talked
    lines.append(f"echo-check: {_pass(passed)}")
    return Verdict(passed=passed, lines=tuple(lines))


# Plays a clip once and records the microphone before and after cancellation.
type Recorder = Callable[
    [npt.NDArray[np.int16]], tuple[npt.NDArray[Any], npt.NDArray[Any]]
]
# The transcripts of the stretches heard in a recording.
type Listener = Callable[[npt.NDArray[Any]], Sequence[str]]


def measure(
    clips: Mapping[str, npt.NDArray[np.int16]],
    record: Recorder,
    listen: Listener,
    wake_phrases: Sequence[str],
    reflexes: Sequence[ReflexConfig],
    say: Callable[[str], None] = print,
) -> tuple[Voiced, ...]:
    """The playback test: each persona's clip played `PLAYS` times and measured.

    `clips` maps a persona to its clip. `record` plays a clip and gives the
    raw and the cancelled recording, and `listen` the transcripts of what
    was heard in a recording: the hardware and the models, or a test's fakes.
    The recordings are dropped after each play.
    """
    voices: list[Voiced] = []
    for persona, clip in clips.items():
        say(f"The {persona} voice, {PLAYS} times:")
        plays: list[Play] = []
        for number in range(1, PLAYS + 1):
            raw, cancelled = record(clip)
            lower = attenuation_db(raw, cancelled)
            set_off = tuple(
                what
                for text in listen(cancelled)
                if (what := heard(text, wake_phrases, reflexes)) is not None
            )
            del raw, cancelled
            plays.append(Play(lower, set_off))
            say(
                f"  play {number} of {PLAYS}: {_db(lower)} lower; "
                f"{'heard ' + ', '.join(set_off) if set_off else 'set off nothing'}"
            )
        voices.append(Voiced(persona, tuple(plays)))
    return tuple(voices)


# --- the run: the NUC's audio hardware ----------------------------------------


def check_host(config: Config, hostname: str) -> None:
    """Raise unless `hostname` is the configured NUC, with the listener's line (TS-11)."""
    nuc = config.host.nuc_hostname
    if not nuc or hostname.lower() != nuc.lower():
        raise EchoCheckError(
            f"echo-check runs on the NUC only; this host is {hostname}"
        )


def check_listener_down() -> None:
    """Raise while the listener runs: its reflexes would act on the playback."""
    from autobot.listener.control import listener_pid

    pid = listener_pid()
    if pid is not None:
        raise EchoCheckError(
            f"echo-check needs the listener down (it runs as pid {pid}), so that "
            "its reflexes do not act on the playback: run 'make down' first"
        )


def read_fixture(path: Path, sample_rate: int) -> npt.NDArray[np.int16]:
    """The fixture's samples: 16-bit mono at the configured rate."""
    if not path.is_file():
        made = (
            MAKE_SERVER if path.name == fixture_path(SERVER_VOICE).name else MAKE_PIPER
        )
        raise EchoCheckError(f"the echo-check fixture is missing: {path} ({made})")
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise EchoCheckError(f"{path} is not 16-bit mono")
        if wav.getframerate() != sample_rate:
            raise EchoCheckError(
                f"{path} is at {wav.getframerate()} Hz, not the configured "
                f"{sample_rate} Hz"
            )
        data = wav.readframes(wav.getnframes())
    return np.frombuffer(data, dtype=np.int16).copy()


class _Recorder:
    """One input stream's frames, collected in memory while it runs."""

    def __init__(self) -> None:
        self._chunks: list[npt.NDArray[np.int16]] = []
        self._lock = threading.Lock()

    def callback(self, data: Any, _frames: int, _time: Any, _status: Any) -> None:
        with self._lock:
            self._chunks.append(data[:, 0].copy())

    def samples(self) -> npt.NDArray[np.int16]:
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.int16)
            return np.concatenate(self._chunks)


@dataclass(frozen=True)
class _Stretch:
    text: str
    # From the stretch's last voiced frame to its transcript, in seconds.
    seconds: float


class _Hearing:
    """The reflex listener's way of hearing a recording: gated stretches, each transcribed."""

    def __init__(self, config: Config, vad: Any, transcriber: Transcriber) -> None:
        from autobot.listener.vad import SpeechGate

        self._config = config
        self._vad = vad
        self._gate = SpeechGate(
            vad, pre_roll_frames=PRE_ROLL_FRAMES, hangover_frames=HANGOVER_FRAMES
        )
        self._transcriber = transcriber
        self._hint = ", ".join(phrase.phrase for phrase in config.wake_phrases)

    def stretches(self, samples: npt.NDArray[np.int16]) -> list[_Stretch]:
        size = self._config.audio.frame_samples
        hangover = HANGOVER_FRAMES * self._config.audio.frame_ms / 1000.0
        self._gate.reset()
        heard: list[_Stretch] = []
        held: list[npt.NDArray[np.int16]] = []
        for start in range(0, len(samples) - size + 1, size):
            result = self._gate.push(samples[start : start + size])
            held.extend(result.frames)
            if result.speech_ended:
                heard.append(self._transcribe(held, hangover))
                held = []
        if held:
            # Still in speech when the recording ended: heard as it stands.
            heard.append(self._transcribe(held, 0.0))
        return heard

    def _transcribe(
        self, frames: Sequence[npt.NDArray[np.int16]], hangover: float
    ) -> _Stretch:
        audio = np.concatenate(frames).astype(np.float32) / INT16_FULL_SCALE
        started = time.monotonic()
        text = self._transcriber.transcribe(audio, self._hint).text
        return _Stretch(text, hangover + time.monotonic() - started)


def _record_while_playing(
    sd: Any,
    config: Config,
    fixture: npt.NDArray[np.int16],
    inputs: Sequence[int],
    output: int,
) -> list[npt.NDArray[np.int16]]:
    """Play the fixture once, recording each input at once; the recordings, in memory."""
    audio = config.audio
    recorders = [_Recorder() for _ in inputs]
    streams = [
        sd.InputStream(
            samplerate=audio.sample_rate,
            channels=1,
            dtype="int16",
            blocksize=audio.frame_samples,
            device=device,
            callback=recorder.callback,
        )
        for device, recorder in zip(inputs, recorders, strict=True)
    ]
    try:
        for stream in streams:
            stream.start()
        sd.play(fixture, samplerate=audio.sample_rate, device=output, blocking=True)
        time.sleep(TAIL_SECONDS)
    finally:
        for stream in streams:
            stream.stop()
            stream.close()
    recordings = [recorder.samples() for recorder in recorders]
    length = min(len(recording) for recording in recordings)
    return [recording[:length] for recording in recordings]


def run_check(config: Config, *, talk: bool) -> Results:
    """The playback test, and with `talk` the double-talk test. Opens real hardware."""
    from autobot.listener.engines.text_match import shared_transcriber
    from autobot.listener.models import ModelMissingError
    from autobot.listener.vad import SileroVad, VadError

    audio = config.audio
    if audio.raw_input_device == "":
        raise EchoCheckError(
            "[audio] raw_input_device is not set in config/autobot.toml: name the "
            "microphone before echo cancellation for echo-check to measure against"
        )
    wake_phrases = [phrase.phrase for phrase in config.wake_phrases]
    reflexes = config.reflexes
    if not wake_phrases or not reflexes:
        raise EchoCheckError(
            "echo-check needs a wake phrase and at least one reflex in config/autobot.toml"
        )
    # One clip for each persona's voice: every voice the speaker plays (MO-20).
    # With the server's voice on, its clip is a third (MV-26).
    clips = load_clips(config, resolve_repo_path(Path(".")))
    fixture = clips[PERSONA_REFLEX]
    try:
        hearing = _Hearing(config, SileroVad(audio.sample_rate), shared_transcriber())
    except (ModelMissingError, VadError) as error:
        raise EchoCheckError(str(error)) from None

    import sounddevice as sd

    try:
        devices = list(sd.query_devices())
        raw_index = resolve_device(audio.raw_input_device, "input", devices)
        cancelled_index = resolve_device(audio.input_device, "input", devices)
        output_index = resolve_device(audio.output_device, "output", devices)
        print(f"Raw input:       {devices[raw_index]['name']}")
        print(f"Cancelled input: {devices[cancelled_index]['name']}")
        print(f"Output:          {devices[output_index]['name']}")
        names = ", ".join(fixture_path(persona).name for persona in clips)
        print(f"Playing {names}, each {PLAYS} times; keep the room quiet.")

        def record(
            clip: npt.NDArray[np.int16],
        ) -> tuple[npt.NDArray[Any], npt.NDArray[Any]]:
            raw, cancelled = _record_while_playing(
                sd, config, clip, (raw_index, cancelled_index), output_index
            )
            return raw, cancelled

        def listen(recording: npt.NDArray[Any]) -> list[str]:
            return [stretch.text for stretch in hearing.stretches(recording)]

        voices = measure(clips, record, listen, wake_phrases, reflexes)

        tries: list[Try] | None = None
        if talk:
            tries = []
            wake = wake_phrases[0]
            print(f"Double-talk: {TRIES} tries, each a reflex said over the playback.")
            for number in range(1, TRIES + 1):
                reflex = reflexes[(number - 1) % len(reflexes)]
                input(
                    f'  try {number} of {TRIES}: say "{wake} {reflex.phrase}" while '
                    "it plays. Press Enter to start. "
                )
                (cancelled,) = _record_while_playing(
                    sd, config, fixture, (cancelled_index,), output_index
                )
                matched = [
                    stretch
                    for stretch in hearing.stretches(cancelled)
                    if match_reflex(stretch.text, wake_phrases, reflexes) == reflex
                ]
                del cancelled
                if matched:
                    tries.append(Try(True, matched[0].seconds))
                    print(f"    recognised in {matched[0].seconds:.2f} s")
                else:
                    tries.append(Try(False))
                    print("    not recognised")
    except sd.PortAudioError as error:
        raise EchoCheckError(f"audio device error: {error}") from None
    return Results(voices, None if tries is None else tuple(tries))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m autobot.echo_check",
        description="Measure the echo canceller on the NUC (EC-4).",
    )
    parser.add_argument(
        "--talk",
        action="store_true",
        help="also run the ten double-talk tries, with the owner speaking",
    )
    args = parser.parse_args(argv)
    try:
        config = load_config()
        check_host(config, socket.gethostname())
        check_listener_down()
        results = run_check(config, talk=args.talk)
    except (ConfigError, EchoCheckError, AudioCheckError) as error:
        print(error, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("echo-check stopped", file=sys.stderr)
        return 1
    outcome = verdict(results)
    for line in outcome.lines:
        print(line)
    return 0 if outcome.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
