"""`autobot.reflexes`: the whole-utterance reflex match and the scrub (EC-7, EC-15)."""

import pytest

from autobot.config import DEFAULT_REFLEXES, REFLEX_CANCEL, REFLEX_QUIET, ReflexConfig
from autobot.reflexes import ends_with_wake, match_call, match_reflex, scrub

WAKE = ("autobot",)


def action(transcript: str) -> str | None:
    reflex = match_reflex(transcript, WAKE, DEFAULT_REFLEXES)
    return reflex.action if reflex else None


@pytest.mark.parametrize(
    "transcript",
    ["Autobot, cancel.", "auto bot cancel", "autobot cancel", "AUTO-BOT CANCEL!"],
)
def test_the_wake_phrase_and_a_reflex_phrase_alone_are_the_reflex(
    transcript: str,
) -> None:
    assert action(transcript) == REFLEX_CANCEL


def test_a_reflex_of_several_words_matches() -> None:
    assert action("Autobot, stop talking.") == REFLEX_QUIET
    assert action("autobot stop-talking") == REFLEX_QUIET


@pytest.mark.parametrize(
    "transcript",
    [
        "hey autobot cancel",
        "tell autobot to cancel it",
        "autobot cancel it",
        "autobot, cancel that order",
        "cancel",
        "autobot",
        "autobots cancel",
        "cancel autobot",
        "",
    ],
)
def test_anything_more_or_less_is_not_a_reflex(transcript: str) -> None:
    assert action(transcript) is None


def test_any_configured_wake_phrase_wakes_a_reflex() -> None:
    reflex = match_reflex("computer, cancel", ("autobot", "computer"), DEFAULT_REFLEXES)
    assert reflex is not None
    assert reflex.action == REFLEX_CANCEL


def test_the_first_listed_reflex_wins() -> None:
    first = ReflexConfig(phrase="halt", action="cancel")
    second = ReflexConfig(phrase="halt", action="quiet")
    assert match_reflex("autobot halt", WAKE, (first, second)) is first


def test_no_wake_phrase_or_no_reflex_matches_nothing() -> None:
    assert match_reflex("autobot cancel", (), DEFAULT_REFLEXES) is None
    assert match_reflex("autobot cancel", (" ",), DEFAULT_REFLEXES) is None
    assert match_reflex("autobot cancel", WAKE, ()) is None


def clean(text: str) -> str:
    return scrub(text, WAKE, DEFAULT_REFLEXES)


def test_the_scrub_drops_a_wake_phrase_before_a_reflex_phrase() -> None:
    assert clean("Say autobot cancel to stop") == "Say cancel to stop"


def test_the_scrub_works_across_a_sentence_end() -> None:
    assert clean("Say autobot. Cancel now.") == "Say. Cancel now."


def test_the_scrub_works_across_punctuation_and_split_words() -> None:
    assert clean("Just say auto bot, stop talking.") == "Just say, stop talking."
    assert clean("Autobot, cancel.") == "cancel."
    assert clean('Say "autobot cancel".') == 'Say "cancel".'


def test_the_scrub_drops_every_pair() -> None:
    assert (
        clean("Say autobot cancel, or autobot repeat that.")
        == "Say cancel, or repeat that."
    )


@pytest.mark.parametrize(
    "text",
    [
        "Hi, I'm autobot, a voice assistant.",
        "Say autobot, then a command.",
        "Say cancel at any time to go back a step.",
        "The autobots cancel nothing.",
        "Say autobot to cancellation.",
        "",
    ],
)
def test_the_scrub_leaves_other_text_as_it_was(text: str) -> None:
    assert clean(text) == text


def test_the_scrub_without_wake_phrases_or_reflexes_changes_nothing() -> None:
    assert scrub("Say autobot cancel", (), DEFAULT_REFLEXES) == "Say autobot cancel"
    assert scrub("Say autobot cancel", WAKE, ()) == "Say autobot cancel"


@pytest.mark.parametrize(
    ("sentence", "ends"),
    [
        ("Say autobot.", True),
        ("Just say auto bot!", True),
        ("autobot", True),
        ("Say autobot, then a command.", False),
        ("Say autobots.", False),
        ("Say robotautobot.", False),
        ("", False),
    ],
)
def test_a_sentence_that_ends_in_the_wake_phrase_is_told_apart(
    sentence: str, ends: bool
) -> None:
    assert ends_with_wake(sentence, WAKE) is ends


HOME = ("go back", "go home")


@pytest.mark.parametrize(
    ("transcript", "word"),
    [
        ("Autobot, go back.", "go back"),
        ("auto bot go home", "go home"),
        ("go back", None),
        ("autobot go back to what you said", None),
        ("hey autobot go back", None),
        ("", None),
    ],
)
def test_a_call_is_the_wake_phrase_and_one_of_the_words_alone(
    transcript: str, word: str | None
) -> None:
    assert match_call(transcript, WAKE, HOME) == word
