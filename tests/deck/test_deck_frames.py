"""`autobot.deck.frames`: Chrome's audio made into listener frames (DK-13).

No test opens a browser, a microphone or the network (DK-40). The conversion
the capture worklet does is written once in Python, and is run here three ways:

- on numbers, to hold the arithmetic to what the module says;
- on the `autobot` fixture, resampled up to the rates Chrome captures at and
  converted back, to show the frames wake the `text_match` detector through
  the listener's own `Pipeline.process`, as the original clip does;
- against the worklet itself, run under `node` where there is one, to show
  the JavaScript makes the same samples as the Python it follows.

The fixture test needs the model files under `models/`, as the listener's
tests do. A missing one fails the run with a message naming it: it is never
downloaded, and the test is never skipped.
"""

from __future__ import annotations

import shutil
import subprocess
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from autobot.config import Config, parse_config
from autobot.deck.frames import (
    FRAME_SAMPLES,
    SAMPLE_RATE,
    frames_of,
    listener_frames,
    resample_linear,
    to_int16,
)
from autobot.listener.detector import Frame, WakeEvent
from autobot.listener.engines.text_match import WHISPER_FILES
from autobot.listener.models import (
    FASTER_WHISPER_MODEL_DIR,
    SILERO_VAD_MODEL,
    ModelMissingError,
    enforce_offline,
    require_dir,
    require_file,
)
from autobot.listener.service import Pipeline, build_pipeline

# Before the pipeline imports onnxruntime or faster-whisper.
enforce_offline()

REPO = Path(__file__).resolve().parent.parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "audio" / "autobot.wav"
WORKLET = REPO / "src" / "autobot" / "deck" / "static" / "capture-worklet.js"
# The rates Chrome's audio context runs at on the household's devices.
CHROME_RATES = (48000, 44100)
# The samples the worklet is given at a time: one render quantum.
RENDER_QUANTUM = 128

# The worklet's scope, as much of it as the worklet uses, and a loop that
# feeds it a file of float samples a render quantum at a time.
HARNESS = """
"use strict";
const fs = require("fs");
const vm = require("vm");
const [worklet, input, rate, to, frameSamples, output] = process.argv.slice(2);
const frames = [];
let Processor = null;
globalThis.sampleRate = Number(rate);
globalThis.AudioWorkletProcessor = class {
  constructor() {
    this.port = { postMessage: (buffer) => frames.push(Buffer.from(buffer)) };
  }
};
globalThis.registerProcessor = (name, made) => {
  if (name !== "capture") throw new Error("the processor is named " + name);
  Processor = made;
};
vm.runInThisContext(fs.readFileSync(worklet, "utf8"), { filename: worklet });
const bytes = fs.readFileSync(input);
const samples = new Float32Array(bytes.buffer, bytes.byteOffset, bytes.length / 4);
const processor = new Processor({
  processorOptions: { sampleRate: Number(to), frameSamples: Number(frameSamples) },
});
for (let start = 0; start < samples.length; start += QUANTUM) {
  processor.process([[samples.subarray(start, start + QUANTUM)]]);
}
fs.writeFileSync(output, Buffer.concat(frames));
""".replace("QUANTUM", str(RENDER_QUANTUM))


def fixture_samples() -> npt.NDArray[np.int16]:
    """The `autobot` clip: 16 kHz, mono, 16-bit, as the listener hears it."""
    if not FIXTURE.is_file():
        pytest.fail(f"fixture clip is missing: {FIXTURE}", pytrace=False)
    with wave.open(str(FIXTURE), "rb") as wav:
        assert wav.getframerate() == SAMPLE_RATE, f"{FIXTURE.name} is not 16 kHz"
        assert wav.getnchannels() == 1, f"{FIXTURE.name} is not mono"
        assert wav.getsampwidth() == 2, f"{FIXTURE.name} is not 16-bit"
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)


def as_chrome_gives(rate: int) -> npt.NDArray[np.float32]:
    """The fixture as Chrome would hand it to the worklet: floats, at `rate` Hz."""
    floats = fixture_samples().astype(np.float64) / 32768.0
    return resample_linear(floats, SAMPLE_RATE, rate).astype(np.float32)


def silence(frames: int) -> list[Frame]:
    return [np.zeros(FRAME_SAMPLES, dtype=np.int16) for _ in range(frames)]


def run(pipeline: Pipeline, frames: list[Frame]) -> list[WakeEvent]:
    """Feed the frames, then a second of quiet, through the pipeline."""
    events: list[WakeEvent] = []
    for frame in [*frames, *silence(12)]:
        events.extend(pipeline.process(frame))
    pipeline.reset()
    return events


def heard(events: list[WakeEvent]) -> list[tuple[str, str, str]]:
    return [(event.phrase, event.kind, event.target) for event in events]


def text_match_config() -> Config:
    """One `autobot` wake phrase of the `text_match` kind, apart from the repo's file."""
    return parse_config(
        {
            "host": {"nuc_hostname": "nuc"},
            "audio": {"input_device": "pipewire", "output_device": "pipewire"},
            "wake_phrases": [
                {
                    "phrase": "autobot",
                    "kind": "text_match",
                    "model": "",
                    "threshold": 0.5,
                    "target": "ack",
                }
            ],
        }
    )


@pytest.fixture(scope="module")
def pipeline() -> Iterator[Pipeline]:
    """The listener's own frame path, real VAD and real whisper, for `text_match`."""
    try:
        require_file(SILERO_VAD_MODEL, "Silero VAD")
        require_dir(FASTER_WHISPER_MODEL_DIR, "faster-whisper", WHISPER_FILES)
    except ModelMissingError as error:
        pytest.fail(
            f"{error}. The deck's frame test needs the model files in place; "
            "they are never downloaded by a test run.",
            pytrace=False,
        )
    built = build_pipeline(text_match_config())
    yield built
    built.reset()


# --- the arithmetic ------------------------------------------------------------


def test_the_constants_are_the_listeners_frame() -> None:
    config = text_match_config()
    assert config.audio.sample_rate == SAMPLE_RATE == 16000
    assert FRAME_SAMPLES == 1280
    # 80 ms at 16 kHz.
    assert FRAME_SAMPLES * 1000 // SAMPLE_RATE == 80


def test_resampling_takes_each_position_between_its_two_neighbours() -> None:
    ramp = np.array([0.0, 0.3, 0.6, 0.9], dtype=np.float32)
    # At the same rate nothing changes.
    assert np.array_equal(resample_linear(ramp, 16000, 16000), ramp.astype(np.float64))
    # Twice the rate: every other sample is half-way between two.
    doubled = resample_linear(ramp, 16000, 32000)
    assert len(doubled) == 7
    assert np.allclose(doubled, [0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9])
    # Half the rate: every other sample, untouched.
    assert np.array_equal(resample_linear(doubled, 32000, 16000), doubled[::2])
    # 48 kHz to 16 kHz reads every third sample: positions 0, 3, 6.
    third = resample_linear(np.arange(8, dtype=np.float64), 48000, 16000)
    assert np.array_equal(third, [0.0, 3.0, 6.0])
    # 44.1 kHz to 16 kHz: sample n is at n * 44100 / 16000 in the input.
    line = resample_linear(np.arange(100, dtype=np.float64), 44100, 16000)
    assert len(line) == 99 * 16000 // 44100 + 1
    assert np.allclose(line, np.arange(len(line)) * 44100 / 16000)
    assert resample_linear(np.zeros(0), 48000).shape == (0,)
    assert resample_linear(np.arange(4.0), 16000).dtype == np.float64


def test_resampling_refuses_what_is_not_one_channel_at_a_rate() -> None:
    with pytest.raises(ValueError, match="positive"):
        resample_linear(np.zeros(4), 0)
    with pytest.raises(ValueError, match="one channel"):
        resample_linear(np.zeros((2, 4)), 48000)


def test_to_int16_scales_rounds_to_the_nearest_and_clips() -> None:
    floats = np.array([0.0, 1.0, -1.0, 2.0, -2.0, 0.6 / 32767, -0.6 / 32767, 0.25])
    assert to_int16(floats).tolist() == [0, 32767, -32767, 32767, -32767, 1, -1, 8192]
    assert to_int16(np.array([0.4 / 32767, -0.4 / 32767])).tolist() == [0, 0]
    assert to_int16(floats).dtype == np.int16


def test_frames_are_whole_and_the_rest_is_left_out() -> None:
    samples = np.arange(FRAME_SAMPLES * 2 + 5, dtype=np.int16)
    frames = frames_of(samples)
    assert [len(frame) for frame in frames] == [FRAME_SAMPLES, FRAME_SAMPLES]
    assert np.array_equal(np.concatenate(frames), samples[: FRAME_SAMPLES * 2])
    assert frames_of(samples[:100]) == []
    assert [len(frame) for frame in frames_of(samples[:10], 4)] == [4, 4]
    with pytest.raises(ValueError, match="at least one sample"):
        frames_of(samples, 0)


# --- the fixture, as a device would send it ------------------------------------------


def test_the_original_clip_wakes_the_detector(pipeline: Pipeline) -> None:
    samples = fixture_samples()
    assert heard(run(pipeline, frames_of(samples))) == [
        ("autobot", "text_match", "ack")
    ]


@pytest.mark.parametrize("rate", CHROME_RATES)
def test_the_converted_clip_wakes_the_detector_as_the_original_does(
    pipeline: Pipeline, rate: int
) -> None:
    original = frames_of(fixture_samples())
    frames = listener_frames(as_chrome_gives(rate), rate)
    # The listener's frames: 1,280 samples of 16-bit audio each, and as many
    # as the clip had, but for a last one the resampling may leave short.
    assert all(frame.dtype == np.int16 for frame in frames)
    assert all(len(frame) == FRAME_SAMPLES for frame in frames)
    assert len(original) - 1 <= len(frames) <= len(original)
    # The sound is the clip's: no sample moved by more than a little.
    whole = np.concatenate(frames).astype(np.int32)
    clip = np.concatenate(original).astype(np.int32)[: len(whole)]
    assert np.abs(whole - clip).max() < 0.1 * np.abs(clip).max()
    # And the detector hears in it what it hears in the original.
    assert heard(run(pipeline, frames)) == heard(run(pipeline, original))
    assert heard(run(pipeline, frames)) == [("autobot", "text_match", "ack")]


# --- the worklet follows the Python --------------------------------------------------


@pytest.mark.parametrize("rate", (*CHROME_RATES, 16000))
def test_the_worklet_makes_the_frames_the_python_makes(
    tmp_path: Path, rate: int
) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on the PATH: the worklet is not run")
    chrome = as_chrome_gives(rate)
    harness = tmp_path / "harness.js"
    given = tmp_path / "input.f32"
    made = tmp_path / "frames.pcm"
    harness.write_text(HARNESS, encoding="utf-8")
    given.write_bytes(chrome.astype("<f4").tobytes())
    subprocess.run(
        [
            node,
            str(harness),
            str(WORKLET),
            str(given),
            str(rate),
            str(SAMPLE_RATE),
            str(FRAME_SAMPLES),
            str(made),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    posted = np.frombuffer(made.read_bytes(), dtype="<i2")
    expected = listener_frames(chrome, rate)
    # Whole frames, one message each.
    assert len(posted) % FRAME_SAMPLES == 0
    count = len(posted) // FRAME_SAMPLES
    # The worklet waits for a sample's right neighbour, which the end of a
    # clip does not have: it may hold the clip's last frame back, and no more.
    assert len(expected) - 1 <= count <= len(expected)
    assert count > 0
    # Every sample it posts is the one the Python makes, bit for bit.
    assert np.array_equal(posted, np.concatenate(expected[:count]))
