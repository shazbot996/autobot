"""Reflex matching and the scrub of spoken text. Pure code: no audio, no drawing.

A reflex is the wake phrase and a reflex's phrase, said alone (EC-6, EC-7).
`match_reflex` decides whether one stretch's transcript is a reflex. It is
normalised as the routing rules are (`autobot.routing.normalise`), and it
must be exactly a wake phrase followed by the reflex's phrase, with nothing
before or after. The comparison removes the spaces, as WW-6's rule does, so
"Autobot, cancel." and "auto bot cancel" are the `cancel` reflex. "Hey
autobot cancel" and "tell autobot to cancel it" are not reflexes.

`scrub` keeps autobot from setting itself off (EC-15). Wherever a wake
phrase is directly followed by a reflex phrase, it drops the wake phrase from
text that is about to be spoken. The pair is found word by word, across
punctuation and sentence ends, and the rest of the text is left as it was.
`ends_with_wake` tells the sentence cut that a sentence ends in a wake phrase,
so that sentence is held back until the next one and the scrub sees the pair
whole.

A wake phrase or a reflex phrase is matched here on whole words of the text,
with the spaces between those words removed: "auto bot" is `autobot`, and
"autobots" is not.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from autobot.config import ReflexConfig
from autobot.routing import normalise

# A run of the text that `normalise` keeps as one word: letters, digits, and
# the apostrophes it drops without breaking the word.
_WORD = re.compile(r"[A-Za-z0-9'’]+")
_APOSTROPHES = re.compile(r"['’]")


@dataclass(frozen=True)
class _Word:
    """One word of a text: its normalised letters and where it stands."""

    letters: str
    start: int
    end: int


def _compact(text: str) -> str:
    """`text` normalised, with its spaces removed."""
    return normalise(text).replace(" ", "")


def _words(text: str) -> list[_Word]:
    """The words of `text` as `normalise` splits them, each with its place."""
    words: list[_Word] = []
    for found in _WORD.finditer(text):
        letters = _APOSTROPHES.sub("", found.group().lower())
        if letters:
            words.append(_Word(letters, found.start(), found.end()))
    return words


def _consume(words: Sequence[_Word], start: int, wanted: str) -> int | None:
    """The index after the words from `start` that spell exactly `wanted`; None when none do."""
    if not wanted:
        return None
    spelled = ""
    index = start
    while index < len(words) and len(spelled) < len(wanted):
        spelled += words[index].letters
        index += 1
        if not wanted.startswith(spelled):
            return None
    return index if spelled == wanted else None


def match_reflex(
    transcript: str, wake_phrases: Sequence[str], reflexes: Sequence[ReflexConfig]
) -> ReflexConfig | None:
    """The reflex `transcript` is, in the order `reflexes` lists them; None when it is none.

    It is a reflex only when, spaces removed, it is exactly a wake phrase
    followed by the reflex's phrase.
    """
    heard = _compact(transcript)
    if not heard:
        return None
    wakes = [wake for wake in (_compact(phrase) for phrase in wake_phrases) if wake]
    for reflex in reflexes:
        phrase = _compact(reflex.phrase)
        if phrase and any(heard == wake + phrase for wake in wakes):
            return reflex
    return None


def match_call(
    transcript: str, wake_phrases: Sequence[str], phrases: Sequence[str]
) -> str | None:
    """The phrase of `phrases` that `transcript` calls after a wake phrase, said alone.

    The same rule as `match_reflex`, for words that are not reflexes: the
    home words, "autobot, go back". None when it is none of them.
    """
    heard = _compact(transcript)
    if not heard:
        return None
    wakes = [wake for wake in (_compact(phrase) for phrase in wake_phrases) if wake]
    for phrase in phrases:
        compact = _compact(phrase)
        if compact and any(heard == wake + compact for wake in wakes):
            return phrase
    return None


def scrub(
    text: str, wake_phrases: Sequence[str], reflexes: Sequence[ReflexConfig]
) -> str:
    """`text` with every wake phrase that is directly followed by a reflex phrase dropped.

    The space before a dropped wake phrase goes with it, so "Say autobot
    cancel to stop" becomes "Say cancel to stop", and "Say autobot. Cancel
    now." becomes "Say. Cancel now.". A wake phrase with no space before it,
    at the start of the text or after an opening mark, takes with it what
    stands between it and the reflex phrase, so "Autobot, cancel." becomes
    "cancel.". Everything else is left as it was.
    """
    wakes = [wake for wake in (_compact(phrase) for phrase in wake_phrases) if wake]
    phrases = [
        phrase for phrase in (_compact(reflex.phrase) for reflex in reflexes) if phrase
    ]
    if not wakes or not phrases:
        return text
    words = _words(text)
    cuts: list[tuple[int, int]] = []
    index = 0
    while index < len(words):
        follows = _reflex_after_wake(words, index, wakes, phrases)
        if follows is None:
            index += 1
            continue
        start, end = words[index].start, words[follows - 1].end
        if start > 0 and text[start - 1].isspace():
            while start > 0 and text[start - 1].isspace():
                start -= 1
        else:
            end = words[follows].start
        cuts.append((start, end))
        index = follows
    for start, end in reversed(cuts):
        text = text[:start] + text[end:]
    return text


def _reflex_after_wake(
    words: Sequence[_Word], index: int, wakes: Sequence[str], phrases: Sequence[str]
) -> int | None:
    """The index after a wake phrase at `index` that a reflex phrase follows; None when none does."""
    for wake in wakes:
        after = _consume(words, index, wake)
        if after is None:
            continue
        if any(_consume(words, after, phrase) is not None for phrase in phrases):
            return after
    return None


def ends_with_wake(sentence: str, wake_phrases: Sequence[str]) -> bool:
    """Whether the last words of `sentence` are a wake phrase, punctuation aside."""
    words = _words(sentence)
    for wake in (_compact(phrase) for phrase in wake_phrases):
        if not wake:
            continue
        for index in range(len(words)):
            if _consume(words, index, wake) == len(words):
                return True
    return False
