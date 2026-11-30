"""`autobot_server.profiles`: the home model's whole setting, read and refused (IC-8 to IC-11, IC-26)."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from autobot_server.config import (
    KNOWN_KEYS,
    ServerConfigError,
    ServerSettings,
    load_settings,
    parse_settings,
)
from autobot_server.profiles import (
    DEFAULT_FORMAT_TEXT,
    DEFAULT_HOTWORDS_WORDING,
    FIRST_PROFILE,
    KOKORO_FILES,
    PROFILE_KEYS,
    WHISPER_FILES,
    Profile,
    ProfileError,
    Sampling,
    SttOptions,
    TtsOptions,
    complaints,
    effective,
    find,
    first_profile,
    kv_cache_mib,
    offered_voices,
    parse_profiles,
    renamed,
    to_table,
)
from autobot_server.route import ROUTE_SYSTEM

SETTINGS = ServerSettings(llm_model="qwen3:8b")

TABLE: dict[str, Any] = {
    "name": "careful",
    "model": "qwen3:8b",
    "context": 8192,
    "route_temperature": 0,
    "route_top_k": 20,
    "route_max_tokens": 128,
    "chat_temperature": 0.7,
    "chat_top_p": 0.8,
    "chat_repeat_penalty": 1.0,
    "chat_max_tokens": 512,
    "chat_think": False,
    "stt_model": "models/faster-whisper/large-v3-turbo",
    "stt_compute_type": "int8_float16",
    "stt_beam_size": 3,
    "stt_vad_filter": True,
    "stt_vad_threshold": 0.4,
    "stt_hotwords_wording": "Words: {hints}.",
    "route_prompt": "Route it.\n{agents}\n",
    "format_text": "Reply plainly.\n",
}


def models(tmp_path: Path, files: tuple[str, ...] = WHISPER_FILES) -> Path:
    """A models root holding a stand-in `large-v3-turbo` directory with `files`."""
    directory = tmp_path / "models" / "faster-whisper" / "large-v3-turbo"
    directory.mkdir(parents=True)
    for name in files:
        (directory / name).write_bytes(b"")
    return tmp_path


def profile(**changes: Any) -> Profile:
    return replace(first_profile(SETTINGS), **changes)


# --- reading ----------------------------------------------------------------------


def test_a_table_is_read_with_every_key_named_and_typed() -> None:
    (read,) = parse_profiles([TABLE])
    assert read == Profile(
        name="careful",
        model="qwen3:8b",
        context=8192,
        route=Sampling(temperature=0.0, top_k=20, max_tokens=128),
        chat=Sampling(
            temperature=0.7, top_p=0.8, repeat_penalty=1.0, max_tokens=512, think=False
        ),
        route_prompt="Route it.\n{agents}\n",
        format_text="Reply plainly.\n",
        stt=SttOptions(
            model="models/faster-whisper/large-v3-turbo",
            compute_type="int8_float16",
            beam_size=3,
            vad_filter=True,
            vad_threshold=0.4,
            hotwords_wording="Words: {hints}.",
        ),
    )
    # A whole number where a number is meant is a number.
    assert isinstance(read.route.temperature, float)
    # What a table does not say is the model's own default, or today's value.
    assert (read.route.top_p, read.route.repeat_penalty) == (None, None)
    assert read.stt.vad_min_silence_ms == 2000 and read.stt.initial_prompt == ""


def test_a_table_with_only_what_is_required_takes_the_built_in_prompts() -> None:
    minimal = {
        key: TABLE[key]
        for key in ("name", "model", "context", "stt_model", "stt_compute_type")
    }
    (read,) = parse_profiles([minimal])
    assert read.route_prompt == ROUTE_SYSTEM
    assert read.format_text == DEFAULT_FORMAT_TEXT
    assert read.route == Sampling() and read.chat == Sampling()
    assert read.stt.hotwords_wording == DEFAULT_HOTWORDS_WORDING == "Glossary: {hints}."
    assert parse_profiles(None) == ()


def test_a_profile_goes_to_its_table_and_back() -> None:
    (read,) = parse_profiles([TABLE])
    table = to_table(read)
    assert set(table) <= set(PROFILE_KEYS)
    # A field left unset is not written, so the model's own default still applies.
    assert "route_top_p" not in table and table["chat_think"] is False
    assert parse_profiles([table]) == (read,)
    # It is flat TOML, a key to a line.
    assert all(isinstance(value, str | int | float | bool) for value in table.values())


@pytest.mark.parametrize(
    ("change", "line"),
    [
        ({"colour": "red"}, "[[server.profiles]] #1 has an unknown key: colour"),
        ({"context": "big"}, "[[server.profiles]] #1 context must be a whole number"),
        (
            {"context": 0},
            "[[server.profiles]] #1 context must be a whole number above 0",
        ),
        (
            {"route_temperature": "hot"},
            "[[server.profiles]] #1 route_temperature must be a number",
        ),
        ({"chat_think": 1}, "[[server.profiles]] #1 chat_think must be true or false"),
        (
            {"stt_beam_size": 2.5},
            "[[server.profiles]] #1 stt_beam_size must be a whole number",
        ),
        ({"name": " "}, "[[server.profiles]] #1 name must not be empty"),
        (
            {"route_top_k": True},
            "[[server.profiles]] #1 route_top_k must be a whole number",
        ),
    ],
)
def test_a_table_that_is_not_a_profile_is_refused_in_one_line(
    change: dict[str, Any], line: str
) -> None:
    with pytest.raises(ProfileError) as refused:
        parse_profiles([{**TABLE, **change}])
    assert str(refused.value) == line


def test_a_missing_key_and_a_repeated_name_are_refused() -> None:
    without = {key: value for key, value in TABLE.items() if key != "stt_model"}
    with pytest.raises(ProfileError, match="#1 is missing the key: stt_model"):
        parse_profiles([without])
    with pytest.raises(ProfileError) as twice:
        parse_profiles([TABLE, {**TABLE, "context": 9000}])
    assert str(twice.value) == "[[server.profiles]] names 'careful' more than once"
    with pytest.raises(ProfileError, match="must be an array of tables"):
        parse_profiles({"name": "x"})
    with pytest.raises(ProfileError, match="#2 must be a table"):
        parse_profiles([TABLE, "careful"])


# --- the configuration ---------------------------------------------------------------


def test_the_shipped_file_has_no_profile_and_the_consoles_port() -> None:
    settings = load_settings(Path("config/autobot.toml"))
    assert settings.profiles == ()
    assert settings.console_port == 8301
    assert (
        settings.profile,
        settings.previous_profile,
        settings.candidate_profile,
    ) == (
        "",
        "",
        "",
    )
    assert {
        "profile",
        "previous_profile",
        "candidate_profile",
        "profiles",
        "console_port",
    } <= KNOWN_KEYS


def test_the_settings_hold_the_profiles_and_the_three_names() -> None:
    other = {**TABLE, "name": "bold", "chat_temperature": 0.9}
    settings = parse_settings(
        {
            "server": {
                "profiles": [TABLE, other],
                "profile": "careful",
                "previous_profile": "bold",
                "candidate_profile": "bold",
                "console_port": 8400,
            }
        }
    )
    assert [entry.name for entry in settings.profiles] == ["careful", "bold"]
    assert (
        settings.profile,
        settings.previous_profile,
        settings.candidate_profile,
    ) == (
        "careful",
        "bold",
        "bold",
    )
    assert settings.console_port == 8400
    assert find(settings, "bold") == settings.profiles[1]
    assert find(settings, "") is None and find(settings, "nobody") is None


@pytest.mark.parametrize(
    ("server", "line"),
    [
        (
            {"profile": "careful"},
            "[server] profile = 'careful' names no [[server.profiles]] table",
        ),
        (
            {"profiles": [TABLE], "candidate_profile": "bold"},
            "[server] candidate_profile = 'bold' names no [[server.profiles]] table",
        ),
        ({"previous_profile": 3}, "[server] previous_profile must be a string"),
        (
            {"console_port": 0},
            "[server] console_port must be a whole number from 1 to 65535",
        ),
        (
            {"console_port": 70000},
            "[server] console_port must be a whole number from 1 to 65535",
        ),
        (
            {"console_port": "8301"},
            "[server] console_port must be a whole number from 1 to 65535",
        ),
        (
            {"console_port": 8300},
            "[server] console_port = 8300 is the server's own port: the console needs another",
        ),
        (
            {"profiles": [{**TABLE, "context": -1}]},
            "[[server.profiles]] #1 context must be a whole number above 0",
        ),
    ],
)
def test_a_bad_name_port_or_profile_is_one_line(
    server: dict[str, Any], line: str
) -> None:
    with pytest.raises(ServerConfigError) as refused:
        parse_settings({"server": server})
    assert str(refused.value) == line


def test_a_profile_block_in_the_file_is_read_as_toml() -> None:
    text = '''
[server]
profile = "careful"

[[server.profiles]]
name = "careful"
model = "qwen3:8b"
context = 8192
route_temperature = 0.0
stt_model = "models/faster-whisper/large-v3-turbo"
stt_compute_type = "float16"
route_prompt = """
Route it.
{agents}
"""
'''
    settings = parse_settings(tomllib.loads(text))
    installed = effective(settings)
    assert (installed.name, installed.stt.compute_type) == ("careful", "float16")
    assert installed.route_prompt == "Route it.\n{agents}\n"


# --- the profile the server runs -------------------------------------------------------


def test_with_none_installed_the_server_runs_on_its_own_settings() -> None:
    settings = ServerSettings(
        llm_model="qwen3:8b", llm_context=8192, stt_compute_type="float16"
    )
    running = effective(settings)
    # Unnamed: nothing is installed, and nothing differs from today (IC-25).
    assert running.name == ""
    assert (running.model, running.context) == ("qwen3:8b", 8192)
    assert running.route == Sampling() and running.chat == Sampling()
    assert running.route.think is False
    assert running.route_prompt == ROUTE_SYSTEM
    assert running.stt == SttOptions(
        model="models/faster-whisper/large-v3-turbo", compute_type="float16"
    )
    assert (running.stt.beam_size, running.stt.vad_filter) == (5, False)
    # The first profile is the same settings, under a name.
    first = first_profile(settings)
    assert first.name == FIRST_PROFILE == "default"
    assert renamed(first, "") == running


def test_the_installed_profile_is_the_one_the_server_runs() -> None:
    settings = parse_settings({"server": {"profiles": [TABLE], "profile": "careful"}})
    assert effective(settings) == settings.profiles[0]
    # A candidate that is not installed changes nothing.
    trying = parse_settings(
        {"server": {"profiles": [TABLE], "candidate_profile": "careful"}}
    )
    assert effective(trying).name == ""


# --- the refusals ------------------------------------------------------------------------


def test_a_good_profile_has_no_complaint(tmp_path: Path) -> None:
    assert complaints(profile(), SETTINGS, "f16", models(tmp_path)) == []


def test_a_context_below_the_nucs_budget_is_refused(tmp_path: Path) -> None:
    (line,) = complaints(profile(context=4096), SETTINGS, "f16", models(tmp_path))
    assert line.startswith("context 4096 is below [server] llm_context 8192")


def test_a_context_that_overruns_the_kv_cache_budget_is_refused(tmp_path: Path) -> None:
    root = models(tmp_path)
    (line,) = complaints(profile(context=12288), SETTINGS, "f16", root)
    assert line == (
        "context 12288 needs about 1728 MiB of KV cache at f16, "
        "over the 1536 MiB budget"
    )
    # The same context fits at the quantised cache type, and 10,240 fits at f16.
    assert complaints(profile(context=12288), SETTINGS, "q8_0", root) == []
    assert complaints(profile(context=10240), SETTINGS, "f16", root) == []
    assert kv_cache_mib(8192) == 1152.0 and kv_cache_mib(8192, "q8_0") == 576.0
    # An unknown cache type is judged as the full one.
    assert kv_cache_mib(8192, "other") == 1152.0


def test_the_other_limits_of_the_home_model_are_refused(tmp_path: Path) -> None:
    root = models(tmp_path)
    (line,) = complaints(profile(chat=Sampling(max_tokens=2048)), SETTINGS, "f16", root)
    assert line.startswith("chat maximum tokens 2048 is above 1024")
    assert (
        complaints(profile(chat=Sampling(max_tokens=1024)), SETTINGS, "f16", root) == []
    )
    # A long route answer is a matter of taste, not a refusal.
    assert (
        complaints(profile(route=Sampling(max_tokens=4096)), SETTINGS, "f16", root)
        == []
    )
    for prompt in (
        "No list.",
        "{agents} and {agents}",
        "{agents} {other}",
        "{agents} }",
    ):
        (line,) = complaints(profile(route_prompt=prompt), SETTINGS, "f16", root)
        assert line == (
            "the route prompt must contain {agents} exactly once and no other brace"
        )


def test_the_speech_refusals(tmp_path: Path) -> None:
    root = models(tmp_path, files=("model.bin",))
    (line,) = complaints(profile(), SETTINGS, "f16", root)
    assert line == (
        "the speech-to-text model models/faster-whisper/large-v3-turbo is missing "
        "config.json, tokenizer.json: 'make server-fetch-models' fetches the model"
    )
    full = models(tmp_path / "full")
    stt = first_profile(SETTINGS).stt
    (line,) = complaints(
        profile(stt=replace(stt, compute_type="int8")), SETTINGS, "f16", full
    )
    assert line == "compute type 'int8' is not one of: int8_float16, float16"
    (line,) = complaints(profile(stt=replace(stt, beam_size=0)), SETTINGS, "f16", full)
    assert line == "beam size 0 is below 1"
    for wording in ("Glossary.", "{hints} {hints}", "{hints} {more}"):
        (line,) = complaints(
            profile(stt=replace(stt, hotwords_wording=wording)), SETTINGS, "f16", full
        )
        assert line == (
            "the hotwords wording must contain {hints} exactly once and no other brace"
        )
    # Outside the safe range, and allowed: the console only marks these.
    wide = replace(stt, beam_size=10, vad_filter=True, vad_threshold=0.9)
    assert complaints(profile(stt=wide), SETTINGS, "f16", full) == []


def test_every_refusal_of_a_profile_is_listed(tmp_path: Path) -> None:
    stt = replace(first_profile(SETTINGS).stt, beam_size=0, compute_type="int8")
    bad = profile(
        context=4096, route_prompt="none", chat=Sampling(max_tokens=9999), stt=stt
    )
    lines = complaints(bad, SETTINGS, "f16", models(tmp_path))
    assert len(lines) == 5 and all("\n" not in line for line in lines)


def test_the_built_in_texts_pass_their_own_rules() -> None:
    first = first_profile(SETTINGS)
    assert first.route_prompt.count("{agents}") == 1
    assert first.stt.hotwords_wording.count("{hints}") == 1
    # The format text keeps the NUC's own escaped braces and its one placeholder.
    assert DEFAULT_FORMAT_TEXT.count("{agents}") == 1 and "{{" in DEFAULT_FORMAT_TEXT


# --- Mother's voice in the profile (MV-18, MV-19) --------------------------------------


def kokoro(root: Path, voices: tuple[str, ...] = ("af_heart", "bf_emma")) -> Path:
    """A stand-in Kokoro directory under `root`: empty files, named as the engine's are."""
    directory = root / "models" / "kokoro" / "v1.0"
    (directory / "voices").mkdir(parents=True)
    for name in KOKORO_FILES:
        (directory / name).write_bytes(b"")
    for voice in voices:
        (directory / "voices" / f"{voice}.pt").write_bytes(b"")
    return root


def test_a_profile_with_a_voice_goes_to_its_table_and_back() -> None:
    table = {**TABLE, "tts_voice": "af_heart"}
    (read,) = parse_profiles([table])
    assert read.tts == TtsOptions(model="models/kokoro/v1.0", voice="af_heart")
    written = to_table(read)
    assert (written["tts_model"], written["tts_voice"]) == (
        "models/kokoro/v1.0",
        "af_heart",
    )
    assert parse_profiles([written]) == (read,)
    # With no voice chosen the key is not written, and reads back empty.
    (plain,) = parse_profiles([TABLE])
    assert plain.tts.voice == "" and "tts_voice" not in to_table(plain)
    assert {"tts_model", "tts_voice"} <= set(PROFILE_KEYS)
    with pytest.raises(ProfileError, match="tts_voice must be a string"):
        parse_profiles([{**TABLE, "tts_voice": 3}])


def test_the_first_profile_copies_the_servers_engine_with_no_voice() -> None:
    settings = replace(SETTINGS, tts_model="models/kokoro/other")
    assert first_profile(settings).tts == TtsOptions(model="models/kokoro/other")
    assert effective(settings).tts.voice == ""


def test_a_profile_with_no_voice_asks_nothing_of_the_engines_files(
    tmp_path: Path,
) -> None:
    root = models(tmp_path)
    assert complaints(profile(), SETTINGS, models_root=root) == []


def test_the_voice_refusals(tmp_path: Path) -> None:
    root = models(tmp_path)
    chosen = profile(tts=TtsOptions(voice="af_heart"))
    # The engine's directory is not there at all.
    (missing,) = complaints(chosen, SETTINGS, models_root=root)
    assert missing == (
        "the text-to-speech model models/kokoro/v1.0 is missing config.json, "
        "kokoro-v1_0.pth: 'make server-fetch-models' fetches the model"
    )
    kokoro(root)
    assert complaints(chosen, SETTINGS, models_root=root) == []
    assert offered_voices("models/kokoro/v1.0", root) == ("af_heart", "bf_emma")
    # A voice the directory holds no file for: read from the names, no model loaded.
    other = profile(tts=TtsOptions(voice="zz_nobody"))
    (unknown,) = complaints(other, SETTINGS, models_root=root)
    assert unknown == (
        "the voice 'zz_nobody' is not one models/kokoro/v1.0 offers: its voices/ "
        "holds no zz_nobody.pt"
    )
