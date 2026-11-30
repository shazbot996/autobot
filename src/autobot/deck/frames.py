"""Chrome's audio made into listener frames, written once in Python (DK-13).

On a device the capture worklet, `static/capture-worklet.js`, takes the
float samples Chrome gives at the audio context's rate, resamples them to
the listener's rate by linear interpolation, converts them to 16-bit
integers and posts one listener frame at a time. This module is that
conversion in Python: the reference the worklet follows, and what the tests
run, because no test opens a browser (DK-40). The worklet's arithmetic is
written to match this module's step for step, and each says so of the other:

- The position of output sample `n` in the input is `n * rate / to`, the
  product first and the division second, in double precision. Nothing is
  accumulated, so the position never drifts.
- The output is `left + (right - left) * share`, where `left` is the input
  sample at the whole part of the position, `right` the one after it, and
  `share` the fractional part. No filter is applied before or after.
- A float sample becomes an integer as `floor(clipped * 32767 + 0.5)`, with
  the sample clipped to -1.0 .. 1.0 first.
- Frames are whole: samples that do not fill a frame are not sent.

The worklet hears a stream that never ends, and this module is given a clip
that does. The two agree on every output sample whose right neighbour
exists; at the very end of a clip the last input sample stands in for the
neighbour it does not have.

It imports nothing of the listener or of the daemon, and opens nothing.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

# The listener's sample rate and frame length: 16 kHz, 80 ms (`[audio]`).
# The page carries the configured values in `data-` attributes, and the
# worklet is given them; these are what they are when nothing is configured.
SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280
# What a float sample of 1.0 becomes as a 16-bit integer.
INT16_SCALE = 32767.0

type Floats = npt.NDArray[np.floating]
type Int16 = npt.NDArray[np.int16]


def resample_linear(samples: Floats, rate: int, to: int = SAMPLE_RATE) -> Floats:
    """`samples` at `rate` Hz as samples at `to` Hz, by linear interpolation.

    The result is double precision and has one sample for every position
    `n * rate / to` that lies on or before the last input sample.
    """
    if rate <= 0 or to <= 0:
        raise ValueError(f"a sample rate is a positive number, not {rate} or {to}")
    source = np.asarray(samples, dtype=np.float64)
    if source.ndim != 1:
        raise ValueError("the samples are one channel, a one-dimensional array")
    if len(source) == 0:
        return np.zeros(0, dtype=np.float64)
    # The last output sample is the last whose position is inside the input.
    count = (len(source) - 1) * to // rate + 1
    positions = np.arange(count, dtype=np.float64) * rate / to
    whole = np.floor(positions)
    share = positions - whole
    left = whole.astype(np.int64)
    right = np.minimum(left + 1, len(source) - 1)
    resampled: Floats = source[left] + (source[right] - source[left]) * share
    return resampled


def to_int16(samples: Floats) -> Int16:
    """Float samples in -1.0 .. 1.0 as 16-bit integers; what is outside is clipped."""
    clipped = np.clip(np.asarray(samples, dtype=np.float64), -1.0, 1.0)
    return np.floor(clipped * INT16_SCALE + 0.5).astype(np.int16)


def frames_of(samples: Int16, frame_samples: int = FRAME_SAMPLES) -> list[Int16]:
    """`samples` cut into whole frames of `frame_samples`; the rest is left out."""
    if frame_samples <= 0:
        raise ValueError(f"a frame is at least one sample, not {frame_samples}")
    whole = len(samples) - len(samples) % frame_samples
    return [
        samples[start : start + frame_samples]
        for start in range(0, whole, frame_samples)
    ]


def listener_frames(
    samples: Floats,
    rate: int,
    to: int = SAMPLE_RATE,
    frame_samples: int = FRAME_SAMPLES,
) -> list[Int16]:
    """What the worklet posts for `samples` at `rate` Hz: the listener's frames."""
    return frames_of(to_int16(resample_linear(samples, rate, to)), frame_samples)
