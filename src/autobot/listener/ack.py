"""The spoken acknowledgement: "Yes?" from the speaker on every wake.

`render` synthesises `[ack].text` once with piper-tts, locally
(CONSTRAINTS.md CN-2), in the `reflex` persona's voice, `[voices] reflex`
(MO-5, MO-7), from the voice file `models/piper/<voice>.onnx`, into memory. The text is scrubbed first (`autobot.reflexes.scrub`, edge control
plane spec EC-15): a wake phrase directly followed by a reflex phrase is not
said, so the acknowledgement never sets the listener's reflexes off. `Acknowledgement.play` starts that clip on the configured output
device and returns at once, with the monotonic time it ends (`ends_at`): the
listener goes on taking frames while it plays, so that a reflex said over the
acknowledgement is still heard (edge control plane spec EC-13). Rendering once
keeps the response immediate and keeps the always-on loop free of synthesis
work.

`python -m autobot.listener.ack` renders the acknowledgement, plays it once
and exits; the terminal user interface runs it as a subprocess. Like every
other audio command it runs on the NUC only.

`sounddevice` and `piper` are imported inside the functions that need them.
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
    AckConfig,
    ConfigError,
    DeviceSpec,
    ReflexConfig,
    load_config,
)
from autobot.listener.audio import AudioError, require_nuc
from autobot.listener.models import ModelMissingError, enforce_offline, piper_voice_path
from autobot.reflexes import scrub

# Silence after the speech, so the output device does not cut the last sound.
TAIL_SECONDS = 0.15


@dataclass(frozen=True)
class AckClip:
    """The rendered acknowledgement: mono int16 samples at the voice's rate."""

    samples: npt.NDArray[np.int16]
    sample_rate: int

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.sample_rate


def render(
    ack: AckConfig,
    voice_name: str,
    *,
    wake_phrases: Sequence[str] = (),
    reflexes: Sequence[ReflexConfig] = (),
) -> AckClip:
    """Synthesise the acknowledgement text, scrubbed, in the voice `voice_name`.

    The voice is the `reflex` persona's: the acknowledgement is autobot's
    own line (MO-7).
    """
    model = piper_voice_path(voice_name)
    enforce_offline()
    from piper import PiperVoice

    voice = PiperVoice.load(model)
    text = scrub(ack.text, wake_phrases, reflexes)
    chunks = [chunk.audio_int16_array for chunk in voice.synthesize(text)]
    rate = int(voice.config.sample_rate)
    tail = np.zeros(int(TAIL_SECONDS * rate), dtype=np.int16)
    return AckClip(samples=np.concatenate([*chunks, tail]), sample_rate=rate)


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


def main() -> int:
    try:
        config = load_config()
        require_nuc(config, "the acknowledgement")
        clip = render(
            config.ack,
            config.voices.reflex,
            wake_phrases=[phrase.phrase for phrase in config.wake_phrases],
            reflexes=config.reflexes,
        )
        acknowledgement = Acknowledgement(clip, config.audio.output_device)
        acknowledgement.play()
        acknowledgement.wait()
    except (ConfigError, AudioError, ModelMissingError) as error:
        print(error, file=sys.stderr)
        return 1
    print(
        f"ack spoken: {config.ack.text!r} in voice {config.voices.reflex} "
        f"({clip.seconds:.1f} s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
