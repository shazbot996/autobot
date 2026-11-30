"""The blind listening check of a candidate voice (MV-7, MV-8). No HTTP.

MV-7's third condition is not a number: the owner must prefer the candidate
voice to the piper voice the NUC speaks Mother in today,
`en_US-lessac-medium`, in at least four of five blind pairs. A `Check` is
one run of that:

- five pairs, each one committed sentence spoken twice, once by the
  candidate's voice and once by Lessac;
- the order of each pair's two clips comes from a seeded `random.Random`,
  and each clip is named by an id that says nothing of which side it is, so
  the page cannot show, and the owner cannot see, which is which;
- `answer(pair, id)` records the clip preferred; `result()` gives how many
  of the five went to the candidate, and `passed` when at least four did.

The check's state lives in the console's memory for one run and only its
result is ever written, into the candidate's evaluation report (plan choice
12, IC-19). The audio is made when a clip is asked for and is never kept.

`lessac_wav` renders a sentence in Lessac, with piper, in the console's own
process and in memory: the model file is the one `make server-fetch-models`
puts under `models/piper/`. It is loaded from that local file only.
"""

from __future__ import annotations

import io
import random
import wave
from dataclasses import dataclass
from pathlib import Path

# The piper voice the NUC speaks Mother in: what a candidate is heard against.
LESSAC = "en_US-lessac-medium"
LESSAC_MODEL = Path("models/piper") / f"{LESSAC}.onnx"
# MV-7: five pairs, and the candidate preferred in at least four.
PAIRS = 5
NEEDED = 4

CANDIDATE = "candidate"
REFERENCE = "reference"


class ListeningError(Exception):
    """The check cannot do what was asked. The message is one line."""


@dataclass(frozen=True)
class Clip:
    """One clip of a pair: its opaque id, and which side it secretly is."""

    id: str
    side: str
    text: str


@dataclass(frozen=True)
class Pair:
    """One sentence, spoken by both voices, in an order the owner is not told."""

    number: int
    text: str
    clips: tuple[Clip, Clip]


class Check:
    """One run of the blind check of the voice `voice`."""

    def __init__(self, voice: str, sentences: list[str], rng: random.Random) -> None:
        if len(sentences) < PAIRS:
            raise ListeningError(
                f"the listening check needs {PAIRS} sentences, and has {len(sentences)}"
            )
        self.voice = voice
        pairs: list[Pair] = []
        for number, text in enumerate(sentences[:PAIRS], start=1):
            sides = [CANDIDATE, REFERENCE]
            rng.shuffle(sides)
            first, second = (
                Clip(f"{rng.getrandbits(64):016x}", side, text) for side in sides
            )
            pairs.append(Pair(number, text, (first, second)))
        self.pairs = tuple(pairs)
        self._clips = {clip.id: clip for pair in pairs for clip in pair.clips}
        # The clip preferred in each pair answered, by the pair's number.
        self._preferred: dict[int, Clip] = {}

    def shown(self) -> list[dict[str, object]]:
        """The pairs as the page is given them: ids only, and what was answered."""
        return [
            {
                "pair": pair.number,
                "text": pair.text,
                "clips": [clip.id for clip in pair.clips],
                "answered": pair.number in self._preferred,
            }
            for pair in self.pairs
        ]

    def clip(self, clip_id: str) -> Clip:
        """The clip named `clip_id`; `ListeningError` when the check has none."""
        clip = self._clips.get(clip_id)
        if clip is None:
            raise ListeningError("the listening check has no such clip")
        return clip

    def answer(self, pair: int, clip_id: str) -> None:
        """The owner prefers `clip_id` of pair `pair`; an answer may be changed."""
        found = next((entry for entry in self.pairs if entry.number == pair), None)
        if found is None:
            raise ListeningError(f"the listening check has no pair {pair}")
        clip = self.clip(clip_id)
        if clip not in found.clips:
            raise ListeningError(f"that clip is not one of pair {pair}")
        self._preferred[pair] = clip

    @property
    def complete(self) -> bool:
        return len(self._preferred) == len(self.pairs)

    def result(self) -> dict[str, object]:
        """How many pairs went to the candidate, and whether that passes MV-7."""
        preferred = sum(clip.side == CANDIDATE for clip in self._preferred.values())
        return {
            "voice": self.voice,
            "against": LESSAC,
            "pairs": len(self.pairs),
            "preferred": preferred,
            "passed": self.complete and preferred >= NEEDED,
        }


def lessac_wav(text: str, model: Path) -> bytes:
    """`text` in the piper voice at `model`, as a WAV file built in memory.

    `ListeningError` when the model file or piper is not there: the check
    then says what to run. Nothing is written and nothing is fetched.
    """
    if not model.is_file():
        raise ListeningError(
            f"the piper voice {model} is missing: 'make server-fetch-models' fetches it"
        )
    try:
        from piper import PiperVoice
    except ImportError:
        raise ListeningError(
            "piper is not installed: 'make server-setup' installs it"
        ) from None
    voice = PiperVoice.load(str(model))
    chunks = list(voice.synthesize(text))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(chunks[0].sample_rate if chunks else 22050)
        for chunk in chunks:
            writer.writeframes(chunk.audio_int16_array.astype("<i2").tobytes())
    return buffer.getvalue()
