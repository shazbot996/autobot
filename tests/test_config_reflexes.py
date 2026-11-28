"""`autobot.config`: the `[[reflexes]]` table and the `[session]` timings (EC-6, EC-9)."""

from typing import Any

import pytest

from autobot.config import (
    CONFIG_ENV_VAR,
    DEFAULT_REFLEXES,
    REFLEX_ACTIONS,
    ConfigError,
    ReflexConfig,
    SessionConfig,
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


def test_the_committed_config_has_the_five_reflexes_and_the_timings(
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
    ]
    assert all(reflex.confirm for reflex in config.reflexes)
    assert all(reflex.confirm_question for reflex in config.reflexes)
    assert config.session.confirm_seconds == config.session.idle_seconds == 5.0


def test_a_file_without_the_tables_loads_the_defaults() -> None:
    config = parse_config(data())
    assert config.reflexes == DEFAULT_REFLEXES
    assert config.session == SessionConfig(confirm_seconds=5.0, idle_seconds=5.0)
    assert {reflex.action for reflex in DEFAULT_REFLEXES} == set(REFLEX_ACTIONS)
    assert all(reflex.confirm for reflex in DEFAULT_REFLEXES)
    assert DEFAULT_REFLEXES[0].confirm_question == "Cancel everything?"
    assert config.audio.raw_input_device == ""


def test_an_entry_is_read_and_its_question_defaults_by_action() -> None:
    config = parse_config(
        data(
            reflexes=[
                {"phrase": "  Hush   now ", "action": "quiet", "confirm": False},
                {"phrase": "abort", "action": "cancel", "confirm_question": "Sure?"},
            ]
        )
    )
    assert config.reflexes == (
        ReflexConfig(
            phrase="Hush now",
            action="quiet",
            confirm=False,
            confirm_question="Stop talking?",
        ),
        ReflexConfig(phrase="abort", action="cancel", confirm_question="Sure?"),
    )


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
    assert "confirm must be true or false" in refused(
        reflexes=[{"phrase": "cancel", "action": "cancel", "confirm": "yes"}]
    )


def test_the_table_must_hold_tables() -> None:
    assert "one or more tables" in refused(reflexes=[])
    assert "must be a table" in refused(reflexes=["cancel"])


def test_the_session_timings_are_read_and_bounded() -> None:
    session = parse_config(data(session={"confirm_seconds": 3, "idle_seconds": 60}))
    assert session.session == SessionConfig(confirm_seconds=3.0, idle_seconds=60.0)
    for bad in (0, -1, 60.5, True, "5"):
        assert "confirm_seconds must be a number of seconds above 0" in refused(
            session={"confirm_seconds": bad}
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
