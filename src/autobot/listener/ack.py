"""The acknowledgement: the open tone from the speaker on every wake.

autobot no longer says "Yes?". `render` makes the `open` tone of `[tones]`
(`autobot.tones`): its two notes in order, in its sound, made from numbers on
this machine, into memory. A tone has no words, so it can never set the
listener's reflexes off, and it needs no voice model (CONSTRAINTS.md CN-2).
`Acknowledgement.play` starts that clip on the configured output device and
returns at once, with the monotonic time it ends (`ends_at`): the listener
goes on taking frames while it plays, so that a reflex said over the
acknowledgement is still heard (edge control plane spec EC-13). Rendering once
keeps the response immediate and keeps the always-on loop free of that work.

`python -m autobot.listener.ack [verb]` renders one verb's tone, `open` when
none is named, plays it once and exits; the terminal user interface runs it
as a subprocess to let the owner hear each tone. A verb of Mother's
(`caught`, `taken`, `waiting`, `fallback`) is rendered from `[tones.mother]`
(TT-16); the listener itself plays autobot's `open` and nothing of hers.
Like every other audio command it runs on the NUC only.

`sounddevice` is imported inside the functions that need it.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from autobot.audio_check import AudioCheckError, resolve_device
from autobot.config import (
    ConfigError,
    DeviceSpec,
    MotherTonesConfig,
    TonesConfig,
    load_config,
)
from autobot.listener.audio import AudioError, require_nuc
from autobot.tones import ALL_VERBS, MOTHER_VERBS, SAMPLE_RATE, VERB_OPEN
from autobot.tones import render as render_tone


@dataclass(frozen=True)
class AckClip:
    """A rendered tone: mono int16 samples at its rate."""

    samples: npt.NDArray[np.int16]
    sample_rate: int

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.sample_rate


def render(tones: TonesConfig | MotherTonesConfig, verb: str = VERB_OPEN) -> AckClip:
    """The tone of `verb`, `open` by default: the acknowledgement of a wake."""
    samples = render_tone(tones.sound, tones.notes, verb, volume=tones.volume)
    return AckClip(samples=samples, sample_rate=SAMPLE_RATE)


class Acknowledgement:
    """Plays the rendered clip on the configured output device, without waiting.

    `ends_at` is the monotonic time the clip last started has finished, or
    None before the first `play`.
    """

    def __init__(
        self,
        clip: AckClip,
        output_device: DeviceSpec,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.clip = clip
        self._output_device = output_device
        self._clock = clock
        self.ends_at: float | None = None

    def play(self) -> float:
        """Start the clip and return at once: the monotonic time it ends."""
        import sounddevice as sd

        try:
            # Resolved on every play: device indexes move when hardware is plugged in.
            index = resolve_device(
                self._output_device, "output", list(sd.query_devices())
            )
            sd.play(
                self.clip.samples,
                samplerate=self.clip.sample_rate,
                device=index,
                blocking=False,
            )
        except AudioCheckError as error:
            raise AudioError(str(error)) from None
        except sd.PortAudioError as error:
            raise AudioError(f"cannot play on the output device: {error}") from None
        self.ends_at = self._clock() + self.clip.seconds
        return self.ends_at

    def wait(self) -> None:
        """Return once the clip started last has finished playing."""
        import sounddevice as sd

        try:
            sd.wait()
        except sd.PortAudioError as error:
            raise AudioError(f"cannot play on the output device: {error}") from None


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    verb = args[0] if args else VERB_OPEN
    if len(args) > 1 or verb not in ALL_VERBS:
        print(f"usage: python -m autobot.listener.ack [{'|'.join(ALL_VERBS)}]")
        return 2
    try:
        config = load_config()
        require_nuc(config, "the tones")
        hers = verb in MOTHER_VERBS
        tones: TonesConfig | MotherTonesConfig = (
            config.tones.mother if hers else config.tones
        )
        clip = render(tones, verb)
        acknowledgement = Acknowledgement(clip, config.audio.output_device)
        acknowledgement.play()
        acknowledgement.wait()
    except (ConfigError, AudioError) as error:
        print(error, file=sys.stderr)
        return 1
    family = "Mother's" if hers else "autobot's"
    print(
        f"{verb} tone played: {tones.sound}, {' '.join(tones.notes)} "
        f"({clip.seconds:.1f} s, {family})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
