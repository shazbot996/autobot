"""The voices of the face: text rendered with local piper-tts. No drawing.

Each persona of `[voices]` speaks in a piper voice of its own (MO-5):
`reflex` is autobot himself, and `mother` is Mother. `Voices` renders a line
in a named voice, from the voice file `models/piper/<voice>.onnx` and its
`.onnx.json` under the models root, into memory.

A voice is loaded once and kept: `preload` loads every persona's voice in
the background when the face opens, so that Mother's first sentence never
waits for a voice to load (MO-12), and a render of a voice not yet loaded
loads it then. A voice whose file is missing is a one-line `VoiceError`
naming the file, never a download, and never a render in another persona's
voice (MO-8).

Synthesis is local (CONSTRAINTS.md CN-2): the offline environment is set
before `piper` is imported, and `piper` is imported inside the function, so
importing this module loads no speech library.

Only the offline guard is taken from `autobot.listener.models`: it is the one
list of offline variables, not the listener process, which the interface
never imports.

Piper is Tier 1's voice and the fallback of Mother's: her sentences go to the
inference server's voice when it is enabled and ready
(`autobot.agents.server_voice`), and come back here whenever it cannot say
one (MV-15, MV-25). Both of her piper voices stay loaded either way, so the
fallback never waits on a load (MV-17).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import numpy as np

from autobot.listener.models import enforce_offline
from autobot.tui.audio import Clip

# Where the piper voices are, under the models root.
PIPER_VOICES_DIR = Path("models/piper")
# Silence after the speech, so the output device does not cut the last sound.
TAIL_SECONDS = 0.15


class VoiceError(Exception):
    """A voice cannot be rendered. The message is one line."""


def voice_files(voice: str, models_root: Path) -> tuple[Path, Path]:
    """The `.onnx` file of a piper voice and its `.onnx.json`, or `VoiceError`."""
    model = models_root / PIPER_VOICES_DIR / f"{voice}.onnx"
    settings = models_root / PIPER_VOICES_DIR / f"{voice}.onnx.json"
    for path in (model, settings):
        if not path.is_file():
            raise VoiceError(
                f"piper voice file is missing: {path} ('make fetch-models' fetches it)"
            )
    return model, settings


def load_piper(model: Path, settings: Path) -> Any:
    """A piper voice loaded from its two files, offline."""
    enforce_offline()
    from piper import PiperVoice

    return PiperVoice.load(model, config_path=settings)


class Voices:
    """Piper voices, each loaded once and kept, and the lines rendered in them.

    It is called as `Services.voice` is: `(text, voice, models_root)` gives
    the clip. `load` is the loader of a voice from its two files; tests give
    a fake.
    """

    def __init__(self, load: Callable[[Path, Path], Any] = load_piper) -> None:
        self._load = load
        # Guards the table of loaded voices.
        self._lock = threading.Lock()
        # One synthesis at a time: piper's phonemiser keeps state of its own.
        self._speaking = threading.Lock()
        self._loaded: dict[Path, Any] = {}

    def loaded(self, voice: str, models_root: Path) -> bool:
        """Whether `voice` has been loaded."""
        with self._lock:
            return models_root / PIPER_VOICES_DIR / f"{voice}.onnx" in self._loaded

    def voice(self, voice: str, models_root: Path) -> Any:
        """The loaded piper voice `voice`, loading it the first time; `VoiceError` when it cannot be.

        A voice that cannot be loaded is tried again when it is next asked
        for: its file may have been fetched since.
        """
        model, settings = voice_files(voice, models_root)
        with self._lock:
            loaded = self._loaded.get(model)
            if loaded is None:
                try:
                    loaded = self._load(model, settings)
                except VoiceError:
                    raise
                except Exception as error:  # noqa: BLE001
                    reason = (
                        str(error).splitlines()[0]
                        if str(error)
                        else type(error).__name__
                    )
                    raise VoiceError(
                        f"piper voice {model} cannot be loaded: {reason}"
                    ) from None
                self._loaded[model] = loaded
            return loaded

    def preload(
        self, voices: Iterable[str], models_root: Path
    ) -> list[threading.Thread]:
        """Load each of `voices` in the background; a voice that fails is found at its render."""
        threads = []
        for voice in dict.fromkeys(voices):
            thread = threading.Thread(
                target=self._preload_one,
                args=(voice, models_root),
                name=f"voice-{voice}",
                daemon=True,
            )
            thread.start()
            threads.append(thread)
        return threads

    def _preload_one(self, voice: str, models_root: Path) -> None:
        try:
            self.voice(voice, models_root)
        except VoiceError:
            # Its render says so, in the persona's own line; never another voice.
            pass

    def __call__(self, text: str, voice: str, models_root: Path) -> Clip:
        """`text` spoken in `voice`, as mono int16 at the voice's own rate."""
        loaded = self.voice(voice, models_root)
        with self._speaking:
            chunks = [chunk.audio_int16_array for chunk in loaded.synthesize(text)]
        rate = int(loaded.config.sample_rate)
        tail = np.zeros(int(TAIL_SECONDS * rate), dtype=np.int16)
        return Clip(np.concatenate([*chunks, tail]).astype(np.int16), rate)


# The voices of this process: what `Services.voice` is unless a test gives a fake.
VOICES = Voices()


def synthesise(text: str, voice: str, models_root: Path) -> Clip:
    """`text` spoken in `voice`, with the process's kept voices."""
    return VOICES(text, voice, models_root)
