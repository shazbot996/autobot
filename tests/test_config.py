"""`autobot.config`: loading, validation, and path resolution."""

from pathlib import Path
from typing import Any

import pytest

from autobot.config import (
    CONFIG_ENV_VAR,
    DEFAULT_ROUTES,
    KIND_TEXT_MATCH,
    TUI_THEMES,
    Config,
    ConfigError,
    RouteConfig,
    TonesConfig,
    TuiConfig,
    config_path,
    load_config,
    parse_config,
    repo_root,
    resolve_repo_path,
)

VALID_TOML = """
[host]
nuc_hostname = "nuc"

[audio]
input_device = "pipewire"
output_device = 3
sample_rate = 16000
frame_ms = 80

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
model = ""
threshold = 0.5
target = "ack"

[tones]
sound = "blip"

[voices]
reflex = "en_US-joe-medium"
mother = "en_US-lessac-medium"

[tui]
theme = "dark"
"""


def valid_data() -> dict[str, Any]:
    return {
        "host": {"nuc_hostname": "nuc"},
        "audio": {"input_device": "pipewire", "output_device": "pipewire"},
        "wake_phrases": [{"phrase": "autobot", "kind": "text_match", "target": "ack"}],
        "tones": {"sound": "blip", "notes": ["E5", "A5"]},
        "voices": {"reflex": "en_US-joe-medium", "mother": "en_US-lessac-medium"},
        "tui": {"theme": "sun"},
    }


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "autobot.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_repo_root_holds_the_project_definition() -> None:
    assert (repo_root() / "pyproject.toml").is_file()
    assert (repo_root() / "src" / "autobot").is_dir()


def test_resolve_repo_path(tmp_path: Path) -> None:
    assert (
        resolve_repo_path("run/listener.sock") == repo_root() / "run" / "listener.sock"
    )
    assert resolve_repo_path(tmp_path) == tmp_path


def test_config_path_default_and_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    assert config_path() == repo_root() / "config" / "autobot.toml"
    monkeypatch.setenv(CONFIG_ENV_VAR, str(tmp_path / "other.toml"))
    assert config_path() == tmp_path / "other.toml"
    monkeypatch.setenv(CONFIG_ENV_VAR, "config/other.toml")
    assert config_path() == repo_root() / "config" / "other.toml"


def test_the_committed_config_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    config = load_config()
    assert config.path == repo_root() / "config" / "autobot.toml"
    assert config.audio.sample_rate == 16000
    assert config.audio.frame_ms == 80
    assert [phrase.phrase for phrase in config.wake_phrases] == ["autobot"]
    assert config.wake_phrases[0].target == "ack"
    assert config.tones == TonesConfig(sound="blip")


def test_the_committed_config_is_a_fresh_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # TS-2 and TS-15: no trained model is configured, Joe Medium speaks, and
    # the interface opens in the first theme.
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    config = load_config()
    phrase = config.wake_phrases[0]
    assert (phrase.kind, phrase.model, phrase.threshold) == (KIND_TEXT_MATCH, "", 0.5)
    assert phrase.model_path is None
    assert config.voices.reflex == "en_US-joe-medium"
    assert config.tui == TuiConfig(theme="light")


def test_load_config_reads_every_field(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, VALID_TOML))
    assert config.host.nuc_hostname == "nuc"
    assert config.audio.input_device == "pipewire"
    assert config.audio.output_device == 3
    assert config.audio.frame_samples == 1280
    phrase = config.wake_phrases[0]
    assert (
        phrase.phrase,
        phrase.kind,
        phrase.model,
        phrase.threshold,
        phrase.target,
    ) == (
        "autobot",
        "text_match",
        "",
        0.5,
        "ack",
    )
    assert phrase.model_path is None
    assert config.voices.reflex == "en_US-joe-medium"
    assert config.tui.theme == "dark"


def test_load_config_honours_the_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write(tmp_path, VALID_TOML.replace('"nuc"', '"elsewhere"'))
    monkeypatch.setenv(CONFIG_ENV_VAR, str(path))
    assert load_config().host.nuc_hostname == "elsewhere"


def test_missing_file_is_a_one_line_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="config file not found") as raised:
        load_config(tmp_path / "absent.toml")
    assert "\n" not in str(raised.value)


def test_malformed_toml_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="is not valid TOML"):
        load_config(write(tmp_path, "[audio\ninput_device = "))


def test_validation_errors_name_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, VALID_TOML.replace("sample_rate = 16000", "sample_rate = 0"))
    with pytest.raises(ConfigError, match="sample_rate") as raised:
        load_config(path)
    assert str(path) in str(raised.value)


def test_defaults_apply_to_optional_keys() -> None:
    data = valid_data()
    del data["host"]
    del data["tones"]
    del data["tui"]
    config = parse_config(data)
    assert config.voices.reflex == "en_US-joe-medium"
    assert config.tui.theme == "light"
    assert config.host.nuc_hostname == ""
    assert config.audio.sample_rate == 16000
    assert config.audio.frame_ms == 80
    assert config.wake_phrases[0].threshold == 0.5
    assert config.tones == TonesConfig()
    assert config.path is None


def test_config_is_frozen() -> None:
    config = parse_config(valid_data())
    assert isinstance(config, Config)
    with pytest.raises(AttributeError):
        setattr(config.audio, "sample_rate", 8000)  # noqa: B010


def test_openwakeword_model_path_resolves_against_the_repo_root() -> None:
    data = valid_data()
    data["wake_phrases"][0].update(
        kind="openwakeword", model="models/wakeword/autobot.onnx"
    )
    phrase = parse_config(data).wake_phrases[0]
    assert phrase.model_path == repo_root() / "models" / "wakeword" / "autobot.onnx"


def test_every_theme_name_is_accepted() -> None:
    assert TUI_THEMES == ("light", "dark", "sun")
    for theme in TUI_THEMES:
        assert parse_config(set_key("tui", "theme", theme)).tui.theme == theme


def test_an_unknown_theme_fails_to_load_naming_the_key(tmp_path: Path) -> None:
    path = write(tmp_path, VALID_TOML.replace('theme = "dark"', 'theme = "neon"'))
    with pytest.raises(ConfigError) as raised:
        load_config(path)
    message = str(raised.value)
    assert "[tui] theme = 'neon' is not one of: light, dark, sun" in message
    assert "\n" not in message


def set_key(table: str, key: str, value: object) -> dict[str, Any]:
    data = valid_data()
    target = data["wake_phrases"][0] if table == "wake_phrases" else data[table]
    target[key] = value
    return data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, r"missing table \[audio\]"),
        ({**valid_data(), "wake_phrases": []}, "at least one"),
        ({**valid_data(), "extra": {}}, "unknown key: extra"),
        (set_key("audio", "input_device", ""), "input_device must not be empty"),
        (set_key("audio", "input_device", 1.5), "input_device must be a device name"),
        (
            set_key("audio", "output_device", True),
            "output_device must be a device name",
        ),
        (set_key("audio", "output_device", -1), "negative index"),
        (
            set_key("audio", "sample_rate", "16000"),
            "sample_rate must be a positive whole",
        ),
        (set_key("audio", "frame_ms", 0), "frame_ms must be a positive whole"),
        (set_key("audio", "sample_rate", 1001), "not a whole number of samples"),
        (set_key("audio", "channels", 2), r"\[audio\] unknown key: channels"),
        (set_key("host", "nuc_hostname", 7), "nuc_hostname must be a string"),
        (set_key("wake_phrases", "phrase", " "), "phrase must not be empty"),
        (
            set_key("wake_phrases", "kind", "magic"),
            "is not one of: text_match, openwakeword",
        ),
        (set_key("wake_phrases", "kind", "openwakeword"), "needs a model file path"),
        (set_key("wake_phrases", "threshold", 0), "threshold = 0 must be above 0"),
        (set_key("wake_phrases", "threshold", 1.5), "threshold = 1.5 must be above 0"),
        (set_key("wake_phrases", "threshold", "high"), "threshold must be a number"),
        (set_key("wake_phrases", "target", ""), "target must not be empty"),
        (set_key("tones", "sound", ""), r"\[tones\] sound = .. is not one of"),
        (set_key("tui", "theme", "neon"), r"\[tui\] theme = 'neon' is not one of"),
        (set_key("tui", "theme", 3), r"\[tui\] theme must be a string"),
        (set_key("tui", "colour", "red"), r"\[tui\] unknown key: colour"),
        ({**valid_data(), "tui": "dark"}, r"\[tui\] must be a table"),
    ],
)
def test_invalid_config_is_rejected(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message) as raised:
        parse_config(data)
    assert "\n" not in str(raised.value)


def test_missing_required_wake_phrase_key() -> None:
    data = valid_data()
    del data["wake_phrases"][0]["target"]
    with pytest.raises(ConfigError, match="missing key: target"):
        parse_config(data)


def test_duplicate_wake_phrases_are_rejected() -> None:
    data = valid_data()
    data["wake_phrases"].append(
        {"phrase": "Autobot", "kind": "text_match", "target": "ack"}
    )
    with pytest.raises(ConfigError, match="configured more than once"):
        parse_config(data)


# --- agent routing ------------------------------------------------------------


def with_routes(*routes: object) -> dict[str, Any]:
    return {**valid_data(), "routes": list(routes)}


def test_without_routes_each_agent_has_its_default_rules() -> None:
    config = parse_config(valid_data())
    assert config.routes == DEFAULT_ROUTES
    assert [(route.command, route.agent, route.mode) for route in config.routes] == [
        ("mother", "mother", ""),
        ("question", "question", ""),
        ("weather", "weather", ""),
        ("forecast", "weather", "forecast"),
        ("time", "time", ""),
        ("camera", "camera", ""),
        ("cameras", "camera", ""),
        ("introduce", "introduce", ""),
        ("list", "lists", ""),
        ("lists", "lists", ""),
        ("dinner", "kitchen", ""),
        ("pantry", "kitchen", ""),
        ("kitchen", "kitchen", ""),
        ("echo", "echo", ""),
    ]
    # The kitchen's rules carry the sentences of its forms, for tier 2 (KA-9).
    assert all(
        len(route.examples) >= 2 for route in config.routes if route.agent == "kitchen"
    )


def test_a_rule_may_carry_a_mode() -> None:
    config = parse_config(
        with_routes(
            {"command": "weather", "agent": "weather"},
            {"command": "forecast", "agent": "weather", "mode": " forecast "},
        )
    )
    assert config.routes == (
        RouteConfig("weather", "weather"),
        RouteConfig("forecast", "weather", "forecast"),
    )


def test_routes_are_read_in_the_order_they_are_tried() -> None:
    config = parse_config(
        with_routes(
            {"command": " say it again ", "agent": "echo"},
            {"command": "echo", "agent": "echo"},
        )
    )
    assert config.routes == (
        RouteConfig("say it again", "echo"),
        RouteConfig("echo", "echo"),
    )


def test_the_committed_config_routes_the_default_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    routes = load_config().routes
    # All but the question agent's: it is not on the map, and Mother hands
    # off to it.
    assert routes == tuple(
        route for route in DEFAULT_ROUTES if route.agent != "question"
    )
    assert RouteConfig("forecast", "weather", "forecast") in routes
    assert RouteConfig("echo", "echo") in routes


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (with_routes(), r"\[\[routes\]\] must be one or more tables"),
        ({**valid_data(), "routes": "echo"}, r"must be one or more tables"),
        (with_routes("echo"), r"\[\[routes\]\] entry #1 must be a table"),
        (with_routes({"agent": "echo"}), r"\[routes #1\] missing key: command"),
        (
            with_routes({"command": " ", "agent": "echo"}),
            r"\[routes #1\] command must not be empty",
        ),
        (
            with_routes({"command": "timer", "agent": "timers"}),
            r"\[routes #1\] agent = 'timers' is not one of: echo, question, weather",
        ),
        (
            with_routes({"command": "echo", "agent": "echo", "word": "x"}),
            r"\[routes #1\] unknown key: word",
        ),
        (
            with_routes(
                {"command": "echo", "agent": "echo"},
                {"command": "Echo", "agent": "echo"},
            ),
            r"command 'echo' is configured more than once",
        ),
        (
            with_routes(
                {"command": "weather", "agent": "weather"},
                {"command": "Weather", "agent": "weather", "mode": "forecast"},
            ),
            r"command 'weather' is configured more than once",
        ),
        (
            with_routes({"command": "forecast", "agent": "weather", "mode": 3}),
            r"\[routes #1\] mode must be a string",
        ),
    ],
)
def test_invalid_routes_are_rejected(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message) as raised:
        parse_config(data)
    assert "\n" not in str(raised.value)


# --- the personas, the agent's voice, Mother and the timings (MO-1, MO-5, MO-6, MO-12, MO-14)


def with_voices(**voices: object) -> dict[str, Any]:
    return {**valid_data(), "voices": dict(voices)}


def test_without_a_voices_table_the_two_personas_have_their_voices() -> None:
    data = {key: value for key, value in valid_data().items() if key != "voices"}
    config = parse_config(data)
    assert config.voices.personas == (
        ("reflex", "en_US-joe-medium"),
        ("mother", "en_US-lessac-medium"),
    )
    assert (config.voices.reflex, config.voices.mother) == (
        "en_US-joe-medium",
        "en_US-lessac-medium",
    )
    assert config.voices.names == ("reflex", "mother")
    assert config.voices.voice("mother") == "en_US-lessac-medium"
    with pytest.raises(KeyError):
        config.voices.voice("fleet")


def test_a_further_persona_may_be_named() -> None:
    config = parse_config(
        with_voices(
            reflex="en_US-joe-medium",
            mother="en_GB-alba-medium",
            fleet="en_US-amy-low",
        )
    )
    assert config.voices.names == ("reflex", "mother", "fleet")
    assert config.voices.mother == "en_GB-alba-medium"


@pytest.mark.parametrize(
    ("voices", "message"),
    [
        (
            {"reflex": "joe", "mother": "en_US-lessac-medium"},
            r"\[voices\] reflex = 'joe' is not a piper voice: a voice is named <ll>_<CC>-",
        ),
        (
            {"reflex": "en_US-joe-medium", "mother": 3},
            r"\[voices\] mother = 3 is not a piper voice",
        ),
        (
            {"reflex": "en_US-joe-medium"},
            r"\[voices\] must name the mother persona's voice",
        ),
        (
            {"mother": "en_US-lessac-medium"},
            r"\[voices\] must name the reflex persona's voice",
        ),
        (
            {"reflex": "en_US-joe-medium", "mother": "en_US-joe-medium"},
            r"\[voices\] reflex and mother are both en_US-joe-medium: each persona needs",
        ),
        (
            {
                "reflex": "en_US-joe-medium",
                "mother": "en_US-lessac-medium",
                "The Fleet": "en_US-amy-low",
            },
            r"\[voices\] 'The Fleet' is not a persona's name",
        ),
    ],
)
def test_a_bad_voices_table_is_refused_in_one_line(
    voices: dict[str, object], message: str
) -> None:
    with pytest.raises(ConfigError, match=message) as refused:
        parse_config(with_voices(**voices))
    assert "\n" not in str(refused.value)


def test_the_spoken_acknowledgement_is_refused_with_where_it_went() -> None:
    data = valid_data()
    data["ack"] = {"text": "Yes?"}
    with pytest.raises(ConfigError) as refused:
        parse_config(data)
    assert str(refused.value) == (
        "[ack] has gone: the acknowledgement is now the open tone of [tones]; "
        "remove the [ack] table"
    )


def test_the_tones_are_read() -> None:
    data = valid_data()
    data["tones"] = {"sound": "chirp", "notes": [" C5 ", "F#5"], "volume": 1}
    assert parse_config(data).tones == TonesConfig("chirp", ("C5", "F#5"), 1.0)


@pytest.mark.parametrize(
    ("tones", "message"),
    [
        ({"sound": "kazoo"}, r"\[tones\] sound = 'kazoo' is not one of: blip, chirp"),
        ({"notes": ["E5"]}, r"\[tones\] notes must be a pair of notes"),
        ({"notes": ["E5", "H5"]}, r"\[tones\] notes: 'H5' is not a note"),
        ({"notes": ["E5", "A9"]}, r"\[tones\] notes: 'A9' is out of range"),
        ({"volume": 0}, r"\[tones\] volume must be a number above 0 and at most 1"),
        ({"volume": True}, r"\[tones\] volume must be a number"),
        ({"ring": "bell"}, r"\[tones\] unknown key: ring"),
    ],
)
def test_a_bad_tone_is_one_line(tones: dict[str, object], message: str) -> None:
    data = valid_data()
    data["tones"] = tones
    with pytest.raises(ConfigError, match=message) as refused:
        parse_config(data)
    assert "\n" not in str(refused.value)


def test_an_agents_voice_is_a_persona_and_defaults_to_reflex() -> None:
    config = parse_config(valid_data())
    assert config.agent("time").voice == "reflex"
    assert config.agent("question").voice == "reflex"
    assert config.agent("mother").voice == "mother"
    chosen = parse_config(
        {**valid_data(), "agents": [{"name": "time", "voice": "mother"}]}
    )
    assert chosen.agent("time").voice == "mother"
    with pytest.raises(ConfigError) as refused:
        parse_config({**valid_data(), "agents": [{"name": "time", "voice": "fleet"}]})
    assert str(refused.value) == (
        "[agents #1] voice = 'fleet' is not a persona of [voices]: reflex, mother"
    )
    with pytest.raises(ConfigError, match="voice must be a string"):
        parse_config({**valid_data(), "agents": [{"name": "time", "voice": 3}]})


def test_the_old_name_of_the_core_agent_is_refused_with_its_new_one() -> None:
    with pytest.raises(ConfigError) as refused:
        parse_config({**valid_data(), "agents": [{"name": "core", "model": "local"}]})
    assert str(refused.value) == (
        "[agents #1] name = 'core': the core agent is now named mother"
    )


def test_the_shipped_file_names_mother_her_voice_her_route_and_the_timings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    config = load_config()
    assert config.agent("mother").voice == "mother"
    assert config.routes[0].command == "mother"
    assert config.routes[0].agent == "mother"
    assert config.voices.personas == (
        ("reflex", "en_US-joe-medium"),
        ("mother", "en_US-lessac-medium"),
    )
    assert config.timing.turn_quiet_seconds == 0.9
    assert config.timing.first_word_budget_seconds == 2.0
    # She introduces herself as Mother, and never as autobot (MO-3).
    prompt = config.agent("mother").prompt
    assert prompt.startswith("You are Mother, the part of autobot")
    assert "You are autobot" not in prompt
    # Two parts, a calm register, and no film (MO-19, MO-27).
    assert "narrative" in prompt and "content to show" in prompt
    assert "no catchphrases" in prompt


def test_the_timings_default_and_must_be_above_zero() -> None:
    config = parse_config(valid_data())
    assert (
        config.timing.turn_quiet_seconds,
        config.timing.first_word_budget_seconds,
    ) == (
        0.9,
        2.0,
    )
    tuned = parse_config(
        {
            **valid_data(),
            "timing": {"turn_quiet_seconds": 0.8, "first_word_budget_seconds": 3},
        }
    )
    assert (
        tuned.timing.turn_quiet_seconds,
        tuned.timing.first_word_budget_seconds,
    ) == (
        0.8,
        3.0,
    )
    for key in ("turn_quiet_seconds", "first_word_budget_seconds"):
        for value in (0, -1.5, "soon", True):
            with pytest.raises(ConfigError) as refused:
                parse_config({**valid_data(), "timing": {key: value}})
            assert f"[timing] {key}" in str(refused.value)
            assert "\n" not in str(refused.value)
    with pytest.raises(ConfigError, match=r"\[timing\] unknown key: pause"):
        parse_config({**valid_data(), "timing": {"pause": 1}})
