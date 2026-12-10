"""`autobot.config`: the `[[reflexes]]` table and the `[session]` timings (EC-6, EC-9)."""

from typing import Any

import pytest

from autobot.config import (
    CONFIG_ENV_VAR,
    DEFAULT_REFLEXES,
    REFLEX_ACTIONS,
    SESSION_REFLEX_ACTIONS,
    TONES_MUST_DIFFER,
    ConfigError,
    MotherTonesConfig,
    ReflexConfig,
    SessionConfig,
    TimingConfig,
    WordsConfig,
    load_config,
    parse_config,
)


def data(**tables: Any) -> dict[str, Any]:
    return {
        "audio": {"input_device": "pipewire", "output_device": "pipewire"},
        "wake_phrases": [{"phrase": "autobot", "kind": "text_match", "target": "ack"}],
        **tables,
    }


def refused(**tables: Any) -> str:
    with pytest.raises(ConfigError) as caught:
        parse_config(data(**tables))
    message = str(caught.value)
    assert "\n" not in message
    return message


def test_the_committed_config_has_the_eleven_reflexes_and_the_timings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    config = load_config()
    assert [(reflex.phrase, reflex.action) for reflex in config.reflexes] == [
        ("cancel", "cancel"),
        ("check progress", "progress"),
        ("stop talking", "quiet"),
        ("repeat that", "repeat"),
        ("server status", "server"),
        ("that's all", "submit"),
        ("hold on", "hold"),
        ("scratch that", "drop_last"),
        ("read it back", "read_back"),
        ("long question", "compose"),
        ("short question", "quick"),
    ]
    assert config.reflexes == DEFAULT_REFLEXES
    assert config.session.idle_seconds == 5.0
    # Mother's turn-taking as it ships (TT-3, TT-14, TT-18, TT-19).
    assert config.timing == TimingConfig()
    assert config.timing.turn_quiet_seconds == 0.9
    assert config.tones.mother == MotherTonesConfig("sine", ("C4", "G4"), 0.3)
    assert config.words.compose == (
        "I have a longer question",
        "long question",
        "let me think out loud",
    )
    assert (config.words.yes, config.words.no) == (
        ("yes", "yeah", "yep"),
        ("no", "nope", "that's it"),
    )


def test_a_file_without_the_tables_loads_the_defaults() -> None:
    config = parse_config(data())
    assert config.reflexes == DEFAULT_REFLEXES
    assert config.session == SessionConfig(idle_seconds=5.0)
    assert {reflex.action for reflex in DEFAULT_REFLEXES} == set(REFLEX_ACTIONS)
    assert config.audio.raw_input_device == ""


def test_an_entry_is_read() -> None:
    config = parse_config(
        data(reflexes=[{"phrase": "  Hush   now ", "action": "quiet"}])
    )
    assert config.reflexes == (ReflexConfig(phrase="Hush now", action="quiet"),)


def test_a_phrase_that_is_a_route_command_is_refused_naming_the_route() -> None:
    message = refused(reflexes=[{"phrase": "weather", "action": "server"}])
    assert "reflexes #1" in message
    assert "[[routes]]" in message
    assert "'weather'" in message
    assert "agent weather" in message


def test_a_route_command_is_matched_as_the_routing_rules_normalise() -> None:
    message = refused(
        routes=[{"command": "check progress", "agent": "echo"}],
        reflexes=[{"phrase": "Check, Progress!", "action": "progress"}],
    )
    assert "'check progress'" in message


def test_an_empty_phrase_is_refused() -> None:
    assert "phrase must not be empty" in refused(
        reflexes=[{"phrase": "  ", "action": "cancel"}]
    )
    assert "has no words" in refused(reflexes=[{"phrase": "?!", "action": "cancel"}])
    assert "missing key: phrase" in refused(reflexes=[{"action": "cancel"}])


def test_a_phrase_given_twice_is_refused() -> None:
    message = refused(
        reflexes=[
            {"phrase": "stop talking", "action": "quiet"},
            {"phrase": "Stop  talking.", "action": "cancel"},
        ]
    )
    assert "more than once" in message


def test_an_unknown_action_or_key_is_refused() -> None:
    message = refused(reflexes=[{"phrase": "dance", "action": "dance"}])
    assert "action = 'dance' is not one of" in message
    assert "unknown key: colour" in refused(
        reflexes=[{"phrase": "cancel", "action": "cancel", "colour": "red"}]
    )
    # A reflex never asks first: its old keys are refused by name.
    for key, value in (("confirm", True), ("confirm_question", "Sure?")):
        assert f"[reflexes #1] {key} has gone" in refused(
            reflexes=[{"phrase": "cancel", "action": "cancel", key: value}]
        )


def test_the_table_must_hold_tables() -> None:
    assert "one or more tables" in refused(reflexes=[])
    assert "must be a table" in refused(reflexes=["cancel"])


def test_the_session_timings_are_read_and_bounded() -> None:
    session = parse_config(data(session={"idle_seconds": 60}))
    assert session.session == SessionConfig(idle_seconds=60.0)
    for bad in (0, -1, 60.5, True, "5"):
        assert "idle_seconds must be a number of seconds above 0" in refused(
            session={"idle_seconds": bad}
        )
    assert "[session] confirm_seconds has gone" in refused(
        session={"confirm_seconds": 5}
    )
    assert "at most 60" in refused(session={"idle_seconds": 61})
    assert "[session] unknown key: window" in refused(session={"window": 5})


def test_the_raw_input_device_is_read_when_given() -> None:
    config = parse_config(
        {
            **data(),
            "audio": {
                "input_device": "pipewire",
                "output_device": "pipewire",
                "raw_input_device": "AIRHUG 21",
            },
        }
    )
    assert config.audio.raw_input_device == "AIRHUG 21"
    with pytest.raises(ConfigError, match="raw_input_device must not be empty"):
        parse_config(
            {
                **data(),
                "audio": {
                    "input_device": "pipewire",
                    "output_device": "pipewire",
                    "raw_input_device": " ",
                },
            }
        )


# --- Mother's turn-taking (TT-3, TT-8, TT-14, TT-17, TT-18, TT-19) ------------


def test_without_the_tables_the_turn_taking_defaults_stand() -> None:
    config = parse_config(data())
    assert SESSION_REFLEX_ACTIONS == (
        "submit",
        "hold",
        "drop_last",
        "read_back",
        "compose",
        "quick",
    )
    assert config.timing == TimingConfig(
        listening_mode="quick",
        turn_quiet_seconds=0.9,
        first_word_budget_seconds=2.0,
        quick_caught_tone=True,
        endpoint_check=False,
        endpoint_check_seconds=0.25,
        compose_prompt_seconds=8.0,
        compose_prompts=3,
    )
    assert config.tones.mother == MotherTonesConfig()
    assert config.words == WordsConfig()
    # A `[tones.mother]` with one key keeps the defaults of the others.
    partly = parse_config(data(tones={"mother": {"notes": ["D4", "A4"]}}))
    assert partly.tones.mother == MotherTonesConfig(notes=("D4", "A4"))
    # Her volume may be 0, which turns her tones off (TT-17).
    assert parse_config(data(tones={"mother": {"volume": 0}})).tones.mother.volume == 0


@pytest.mark.parametrize(
    ("tables", "message"),
    [
        (
            {"timing": {"turn_quiet_seconds": 0}},
            "[timing] turn_quiet_seconds must be a number of seconds above 0 and at most 5",
        ),
        (
            {"timing": {"turn_quiet_seconds": 5.5}},
            "[timing] turn_quiet_seconds must be a number of seconds above 0 and at most 5",
        ),
        (
            {"timing": {"compose_prompt_seconds": 61}},
            "[timing] compose_prompt_seconds must be a number of seconds above 0 and at most 60",
        ),
        (
            {"timing": {"endpoint_check_seconds": True}},
            "[timing] endpoint_check_seconds must be a number of seconds above 0 and at most 60",
        ),
        (
            {"timing": {"first_word_budget_seconds": -1}},
            "[timing] first_word_budget_seconds must be a number of seconds above 0 and at most 60",
        ),
        (
            {"timing": {"compose_prompts": 0}},
            "[timing] compose_prompts must be a whole number from 1 to 10",
        ),
        (
            {"timing": {"compose_prompts": 11}},
            "[timing] compose_prompts must be a whole number from 1 to 10",
        ),
        (
            {"timing": {"compose_prompts": 2.5}},
            "[timing] compose_prompts must be a whole number from 1 to 10",
        ),
        (
            {"timing": {"quick_caught_tone": "on"}},
            "[timing] quick_caught_tone must be true or false",
        ),
        (
            {"timing": {"endpoint_check": 1}},
            "[timing] endpoint_check must be true or false",
        ),
        ({"timing": {"patience": 1}}, "[timing] unknown key: patience"),
        (
            {"tones": {"mother": {"sound": "blip", "notes": ["E5", "A5"]}}},
            TONES_MUST_DIFFER,
        ),
        (
            {
                "tones": {
                    "sound": "sine",
                    "notes": ["C4", "G4"],
                }
            },
            TONES_MUST_DIFFER,
        ),
        (
            {"tones": {"mother": {"volume": 1.5}}},
            "[tones.mother] volume must be a number from 0 to 1",
        ),
        (
            {"tones": {"volume": 0}},
            "[tones] volume must be a number above 0 and at most 1",
        ),
        (
            {"tones": {"mother": {"sound": "kazoo"}}},
            "[tones.mother] sound = 'kazoo' is not one of: blip, chirp",
        ),
        (
            {"tones": {"mother": {"notes": ["H4", "G4"]}}},
            "[tones.mother] notes: 'H4' is not a note",
        ),
        ({"tones": {"mother": {"pitch": 1}}}, "[tones.mother] unknown key: pitch"),
        ({"tones": {"mother": "sine"}}, "[tones.mother] must be a table"),
        ({"words": {"compose": []}}, "[words] compose must list at least one phrase"),
        (
            {"words": {"compose": ["That's all"]}},
            (
                '[words] compose: "That\'s all" is the phrase of the submit reflex: '
                "one phrase cannot be both"
            ),
        ),
        (
            {"words": {"compose": ["hold on"]}},
            "[words] compose: 'hold on' is the phrase of the hold reflex",
        ),
        (
            {"words": {"compose": ["Weather"]}},
            (
                "[words] compose: 'Weather' is the command of the [[routes]] rule "
                "'weather' (agent weather)"
            ),
        ),
        (
            {"words": {"compose": ["check progress"]}},
            "[words] compose: 'check progress' is the phrase of the progress reflex",
        ),
        (
            {"words": {"compose": ["go home"]}},
            "[words] 'go home' is in both home and compose",
        ),
        (
            {"words": {"actions": ["stop"], "compose": ["stop"]}},
            "[words] 'stop' is in both actions and compose",
        ),
        (
            {"words": {"no": ["nope", "yes"]}},
            "[words] 'yes' is in both yes and no",
        ),
        (
            {
                "reflexes": [{"phrase": "let me think out loud", "action": "submit"}],
            },
            "[words] compose: 'let me think out loud' is the phrase of the submit reflex",
        ),
        (
            {"timing": {"listening_mode": "slow"}},
            "[timing] listening_mode must be one of: quick, composing",
        ),
    ],
)
def test_each_turn_taking_refusal_is_one_line(
    tables: dict[str, Any], message: str
) -> None:
    assert refused(**tables).startswith(message)


def test_the_standing_mode_is_read() -> None:
    # The mode Mother starts every turn in, until a reflex changes it (TT-1).
    config = parse_config(data(timing={"listening_mode": "composing"}))
    assert config.timing.listening_mode == "composing"
    assert parse_config(data()).timing.listening_mode == "quick"


def test_the_compose_reflex_may_share_its_phrase_with_the_composing_list() -> None:
    # "long question" is the compose reflex's phrase and a composing phrase:
    # said either way it means the one thing (TT-5).
    config = parse_config(data())
    assert "long question" in config.words.compose
    assert [r.phrase for r in config.reflexes if r.action == "compose"] == [
        "long question"
    ]
    # The yes and no words are word lists again (TT-7).
    renamed = parse_config(data(words={"yes": ["aye"], "no": ["nay"]}))
    assert (renamed.words.yes, renamed.words.no) == (("aye",), ("nay",))
