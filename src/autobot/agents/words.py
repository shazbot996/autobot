"""The shared words: global action keywords and the words that answer. No drawing.

The `[words]` table of `config/autobot.toml` (`autobot.config.WordsConfig`)
holds four lists every agent shares: the words that answer a confirmation
yes, the words that answer it no (AG-13), the global action keywords,
which act at any level of the tree and are tried before the rules (AG-14),
and the home words, which end the session and take the screen home.

A home word counts only when it is all that was said ("go back", "Go
back."), so that a sentence to Mother that holds the words ("go back to
what you said") is still hers.

A word stands in a transcript by the rules' containment rule
(`autobot.routing.contains_command`): lower-cased, apostrophes dropped,
punctuation turned into word breaks, spaces ignored, starting at the start
of a word. A word of these lists must also end where a word of the
transcript ends, so "please cancel that" holds `cancel` and "cancellation"
does not, and "nothing" is not "no".

Everything here is text: the listener's local transcript (`CN-1`).
"""

from __future__ import annotations

from collections.abc import Iterable

from autobot.config import Config
from autobot.routing import normalise


def stands_in(transcript: str, word: str) -> bool:
    """Whether `word` stands in `transcript`, from a word's start to a word's end."""
    wanted = normalise(word).replace(" ", "")
    if not wanted:
        return False
    words = normalise(transcript).split()
    compact = "".join(words)
    starts: list[int] = []
    ends: set[int] = set()
    at = 0
    for part in words:
        starts.append(at)
        at += len(part)
        ends.add(at)
    return any(
        compact.startswith(wanted, start) and start + len(wanted) in ends
        for start in starts
    )


def match_word(transcript: str, words: Iterable[str]) -> str | None:
    """The first word of `words` that stands in `transcript`; None when none does."""
    for word in words:
        if stands_in(transcript, word):
            return word
    return None


def action_keyword(transcript: str, config: Config) -> str | None:
    """The global action keyword said in `transcript`, from `[words] actions` (AG-14)."""
    return match_word(transcript, config.words.actions)


def said_alone(transcript: str, words: Iterable[str]) -> str | None:
    """The first word of `words` that is all `transcript` says; None when none is."""
    said = normalise(transcript).replace(" ", "")
    if not said:
        return None
    for word in words:
        if normalise(word).replace(" ", "") == said:
            return word
    return None


def home_word(transcript: str, config: Config) -> str | None:
    """The home word `transcript` is, said alone, from `[words] home`; None otherwise."""
    return said_alone(transcript, config.words.home)
