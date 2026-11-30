"""Profiles: the home model's whole setting, as one named thing (IC-8 to IC-11, IC-26).

A profile holds everything the server's three jobs run with:

- the **model tag** as Ollama names it, and the **context** length, which
  routing and chat share because one model is resident (IS-10);
- a `Sampling` for routing and one for chat: temperature, `top_p`, `top_k`,
  repeat penalty, maximum tokens, and whether the model thinks. A field left
  `None` is not sent, so the model's own default applies;
- the **route prompt**, the routing system prompt, and the **format text**,
  the text the NUC puts after the core agent's personality;
- the speech-to-text settings, `SttOptions`: the model, the compute type,
  the beam size, the VAD filter and its two settings, the hotwords wording
  and the initial prompt;
- the text-to-speech settings, `TtsOptions`: the engine's directory and the
  engine's voice Mother speaks in, empty until one is chosen (MV-18).

Profiles are `[[server.profiles]]` tables of `config/autobot.toml`, in keys
only the server reads (IC-10). `[server] profile` names the installed one,
`previous_profile` the one it replaced and `candidate_profile` the one being
tried. Each table is flat, a key to a line, so that the console can write
one back with the file's comments kept:

    [[server.profiles]]
    name = "default"
    model = "qwen3:8b"
    context = 8192
    route_temperature = 0.0
    chat_max_tokens = 512
    stt_model = "models/faster-whisper/large-v3-turbo"
    ...

`effective(settings)` is the one shape the rest of the server reads: the
installed profile, or, with none installed, a profile built from `[server]
llm_model`, `llm_context`, `stt_model`, `stt_compute_type` and `tts_model` with today's
built-in values, so that a checkout with no profile answers exactly as it
did (IC-9, IC-25).

`complaints` gives the refusals: the settings that would drop the start of
a prompt, overrun the card, fail to render, leave speech-to-text not
ready, or name a voice the engine's directory does not hold (IC-11, IC-26,
MV-19). Anything else outside a safe range is only marked, by
the console.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from autobot_server.config import ServerSettings

# The name of the first profile, made from the server's current settings.
FIRST_PROFILE = "default"

# The speech-to-text values the server has always used (IC-26).
DEFAULT_BEAM_SIZE = 5
DEFAULT_VAD_FILTER = False
# faster-whisper's own defaults for its VAD filter.
DEFAULT_VAD_THRESHOLD = 0.5
DEFAULT_VAD_MIN_SILENCE_MS = 2000
# The hints worded as a glossary entry: how the words are spelled (IS-16).
DEFAULT_HOTWORDS_WORDING = "Glossary: {hints}."
HINTS_PLACEHOLDER = "{hints}"
AGENTS_PLACEHOLDER = "{agents}"

# The chat format text: what the NUC puts after the core agent's personality.
# A verbatim copy of `FORMAT` followed by `HANDOFF_FORMAT` in the NUC's
# `autobot.agents.core`, which the server cannot import; a test on the NUC
# holds the two equal.
DEFAULT_FORMAT_TEXT = """\
Reply with one JSON object and nothing else:
{"summary": "...", "detail": ["...", "..."]}
The summary is read aloud: one to three short sentences in plain words.
The detail is a few short lines for a small text screen, or an empty list.
You may add "content": a list of things to show on a larger screen, each
{"kind": "text", "lines": ["..."]} or
{"kind": "table", "columns": ["..."], "rows": [["...", "..."]], "caption": "..."}.
To hand the owner's request to one of the agents below, add
"handoff": {{"agent": "<name>", "query": "<the question that agent should get>"}}
and make the summary one short line saying that you are asking it.
The agents you can hand to:
{agents}
"""

# The limits of IC-11.
# The reply margin the NUC keeps free of the context (`REPLY_MARGIN_TOKENS`).
MAX_CHAT_TOKENS = 1024
# IS-10's budget for the language model's KV cache, in MiB.
KV_CACHE_BUDGET_MIB = 1536
# What a token of context costs `qwen3:8b` in KiB of KV cache, by Ollama's
# cache type (IC-13): 36 layers, 8 KV heads of 128, keys and values, at 16
# bits; half of it at `q8_0`, a quarter at `q4_0`.
KV_KIB_PER_TOKEN = {"f16": 144.0, "q8_0": 72.0, "q4_0": 36.0}
DEFAULT_CACHE_TYPE = "f16"
# The files of a faster-whisper model directory the server needs.
WHISPER_FILES = ("model.bin", "config.json", "tokenizer.json")
# The text-to-speech engine's directory when a table names none (MV-7).
DEFAULT_TTS_MODEL = "models/kokoro/v1.0"
# The files of a Kokoro directory the server needs, and where its voices
# are: one `.pt` file each, named for the voice.
KOKORO_FILES = ("config.json", "kokoro-v1_0.pth")
VOICES_DIR = "voices"
VOICE_SUFFIX = ".pt"


class ProfileError(Exception):
    """A `[[server.profiles]]` table cannot be read. The message is one line."""


@dataclass(frozen=True)
class Sampling:
    """How the model samples for one job. `None` leaves the model's own default."""

    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    repeat_penalty: float | None = None
    # The longest the answer may be, in tokens (`num_predict`).
    max_tokens: int | None = None
    # Whether the model reasons privately before it answers.
    think: bool = False


@dataclass(frozen=True)
class SttOptions:
    """How the `stt` job transcribes (IC-26)."""

    # The model's directory, relative to the checkout.
    model: str
    # One of `autobot_server.config.STT_COMPUTE_TYPES`.
    compute_type: str
    beam_size: int = DEFAULT_BEAM_SIZE
    vad_filter: bool = DEFAULT_VAD_FILTER
    # Used only with the filter on.
    vad_threshold: float = DEFAULT_VAD_THRESHOLD
    vad_min_silence_ms: int = DEFAULT_VAD_MIN_SILENCE_MS
    # How the NUC's hints are put to the model; holds `{hints}` once.
    hotwords_wording: str = DEFAULT_HOTWORDS_WORDING
    # Text the model treats as said just before the utterance; empty for none.
    initial_prompt: str = ""


@dataclass(frozen=True)
class TtsOptions:
    """How the `tts` job speaks (MV-18)."""

    # The engine's directory, relative to the checkout.
    model: str = DEFAULT_TTS_MODEL
    # The engine's voice Mother speaks in; empty until one is chosen, and
    # the job is not ready while it is.
    voice: str = ""


@dataclass(frozen=True)
class Profile:
    """The home model's whole setting (IC-8)."""

    name: str
    # The model tag, as Ollama names it.
    model: str
    # The context length, in tokens, which routing and chat share.
    context: int
    route: Sampling
    chat: Sampling
    # The routing system prompt; holds `{agents}` once.
    route_prompt: str
    # The text the NUC puts after the core agent's personality.
    format_text: str
    stt: SttOptions
    tts: TtsOptions = TtsOptions()


# --- reading `[[server.profiles]]` ----------------------------------------------

_SAMPLING_KEYS = {
    "temperature": float,
    "top_p": float,
    "top_k": int,
    "repeat_penalty": float,
    "max_tokens": int,
    "think": bool,
}
_STT_KEYS = {
    "model": str,
    "compute_type": str,
    "beam_size": int,
    "vad_filter": bool,
    "vad_threshold": float,
    "vad_min_silence_ms": int,
    "hotwords_wording": str,
    "initial_prompt": str,
}
_TTS_KEYS = {"model": str, "voice": str}
_TOP_KEYS = {
    "name": str,
    "model": str,
    "context": int,
    "route_prompt": str,
    "format_text": str,
}
# Every key of a profile's table, with its type: `route_temperature`,
# `chat_think`, `stt_beam_size` and so on.
PROFILE_KEYS: dict[str, type] = {
    **_TOP_KEYS,
    **{f"route_{key}": kind for key, kind in _SAMPLING_KEYS.items()},
    **{f"chat_{key}": kind for key, kind in _SAMPLING_KEYS.items()},
    **{f"stt_{key}": kind for key, kind in _STT_KEYS.items()},
    **{f"tts_{key}": kind for key, kind in _TTS_KEYS.items()},
}
_REQUIRED = ("name", "model", "context", "stt_model", "stt_compute_type")


def _typed(value: object, kind: type) -> bool:
    if kind is bool:
        return isinstance(value, bool)
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind is float:
        return isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, str)


_KIND_WORDS = {
    bool: "true or false",
    int: "a whole number",
    float: "a number",
    str: "a string",
}


def _number(value: object) -> float:
    """A value already checked to be a number, as a float."""
    assert isinstance(value, int | float)
    return float(value)


def _sampling(table: Mapping[str, object], prefix: str) -> Sampling:
    values: dict[str, object] = {}
    for key, kind in _SAMPLING_KEYS.items():
        if f"{prefix}_{key}" in table:
            value = table[f"{prefix}_{key}"]
            values[key] = _number(value) if kind is float else value
    return Sampling(**values)  # type: ignore[arg-type]


def parse_profile(table: object, number: int) -> Profile:
    """One `[[server.profiles]]` table; `ProfileError` when it is not a profile."""
    where = f"[[server.profiles]] #{number}"
    if not isinstance(table, Mapping):
        raise ProfileError(f"{where} must be a table")
    unknown = sorted(set(table) - set(PROFILE_KEYS))
    if unknown:
        raise ProfileError(f"{where} has an unknown key: {unknown[0]}")
    for key in _REQUIRED:
        if key not in table:
            raise ProfileError(f"{where} is missing the key: {key}")
    for key, value in table.items():
        kind = PROFILE_KEYS[key]
        if not _typed(value, kind):
            raise ProfileError(f"{where} {key} must be {_KIND_WORDS[kind]}")
    name = str(table["name"]).strip()
    if not name:
        raise ProfileError(f"{where} name must not be empty")
    if not str(table["model"]).strip():
        raise ProfileError(f"{where} model must not be empty")
    context = table["context"]
    assert isinstance(context, int)
    if context <= 0:
        raise ProfileError(f"{where} context must be a whole number above 0")
    stt: dict[str, object] = {}
    for key, kind in _STT_KEYS.items():
        if f"stt_{key}" in table:
            value = table[f"stt_{key}"]
            stt[key] = _number(value) if kind is float else value
    return Profile(
        name=name,
        model=str(table["model"]).strip(),
        context=context,
        route=_sampling(table, "route"),
        chat=_sampling(table, "chat"),
        route_prompt=str(table.get("route_prompt", default_route_prompt())),
        format_text=str(table.get("format_text", DEFAULT_FORMAT_TEXT)),
        stt=SttOptions(**stt),  # type: ignore[arg-type]
        tts=TtsOptions(
            model=str(table.get("tts_model", DEFAULT_TTS_MODEL)).strip()
            or DEFAULT_TTS_MODEL,
            voice=str(table.get("tts_voice", "")).strip(),
        ),
    )


def parse_profiles(tables: object) -> tuple[Profile, ...]:
    """The `[[server.profiles]]` tables, in order; `ProfileError` for a bad or repeated one."""
    if tables is None:
        return ()
    if not isinstance(tables, list):
        raise ProfileError("[[server.profiles]] must be an array of tables")
    profiles: list[Profile] = []
    for number, table in enumerate(tables, start=1):
        profile = parse_profile(table, number)
        if any(profile.name == other.name for other in profiles):
            raise ProfileError(
                f"[[server.profiles]] names {profile.name!r} more than once"
            )
        profiles.append(profile)
    return tuple(profiles)


def to_table(profile: Profile) -> dict[str, object]:
    """A profile as its `[[server.profiles]]` table: every key that is set."""
    table: dict[str, object] = {
        "name": profile.name,
        "model": profile.model,
        "context": profile.context,
    }
    for prefix, sampling in (("route", profile.route), ("chat", profile.chat)):
        for key in _SAMPLING_KEYS:
            value = getattr(sampling, key)
            if value is not None:
                table[f"{prefix}_{key}"] = value
    for key in _STT_KEYS:
        table[f"stt_{key}"] = getattr(profile.stt, key)
    table["tts_model"] = profile.tts.model
    if profile.tts.voice:
        table["tts_voice"] = profile.tts.voice
    table["route_prompt"] = profile.route_prompt
    table["format_text"] = profile.format_text
    return table


# --- the profile the server runs --------------------------------------------------


def default_route_prompt() -> str:
    """The server's built-in routing prompt, `ROUTE_SYSTEM`."""
    from autobot_server.route import ROUTE_SYSTEM

    return ROUTE_SYSTEM


def first_profile(settings: ServerSettings, name: str = FIRST_PROFILE) -> Profile:
    """A profile that copies the server's current settings (IC-9).

    The model and context of `[server]`, the built-in routing prompt and
    format text, Ollama's own defaults for the model (every sampling field
    left unset), the speech values the server uses today, and the
    text-to-speech engine of `[server]` with no voice chosen.
    """
    return Profile(
        name=name,
        model=settings.llm_model,
        context=settings.llm_context,
        route=Sampling(),
        chat=Sampling(),
        route_prompt=default_route_prompt(),
        format_text=DEFAULT_FORMAT_TEXT,
        stt=SttOptions(
            model=settings.stt_model, compute_type=settings.stt_compute_type
        ),
        tts=TtsOptions(model=settings.tts_model),
    )


def find(settings: ServerSettings, name: str) -> Profile | None:
    """The profile called `name`; None when there is none, or `name` is empty."""
    for profile in settings.profiles:
        if name and profile.name == name:
            return profile
    return None


def effective(settings: ServerSettings) -> Profile:
    """The profile the server runs: the installed one, or `[server]`'s own settings.

    With none installed its name is empty, and the server answers exactly
    as it does without profiles (IC-25).
    """
    installed = find(settings, settings.profile)
    return installed if installed is not None else first_profile(settings, name="")


# --- the refusals (IC-11, IC-26) --------------------------------------------------


def kv_cache_mib(context: int, cache_type: str = DEFAULT_CACHE_TYPE) -> float:
    """What a context of `context` tokens takes of the card for its KV cache, in MiB."""
    per_token = KV_KIB_PER_TOKEN.get(cache_type, KV_KIB_PER_TOKEN[DEFAULT_CACHE_TYPE])
    return context * per_token / 1024.0


def _one_placeholder(text: str, placeholder: str) -> bool:
    """Whether `text` holds `placeholder` exactly once and no other brace."""
    if text.count(placeholder) != 1:
        return False
    rest = text.replace(placeholder, "", 1)
    return "{" not in rest and "}" not in rest


def complaints(
    profile: Profile,
    settings: ServerSettings,
    cache_type: str = DEFAULT_CACHE_TYPE,
    models_root: Path | None = None,
) -> list[str]:
    """Why `profile` cannot be saved or installed, a line each; empty when it can."""
    from autobot_server.config import STT_COMPUTE_TYPES, resolve_checkout_path

    lines: list[str] = []
    if profile.context < settings.llm_context:
        lines.append(
            f"context {profile.context} is below [server] llm_context "
            f"{settings.llm_context}: the NUC trims conversations to that budget, "
            "and a smaller context would cut off the start of the prompt"
        )
    needed = kv_cache_mib(profile.context, cache_type)
    if needed > KV_CACHE_BUDGET_MIB:
        lines.append(
            f"context {profile.context} needs about {needed:.0f} MiB of KV cache at "
            f"{cache_type}, over the {KV_CACHE_BUDGET_MIB} MiB budget"
        )
    chat_tokens = profile.chat.max_tokens
    if chat_tokens is not None and chat_tokens > MAX_CHAT_TOKENS:
        lines.append(
            f"chat maximum tokens {chat_tokens} is above {MAX_CHAT_TOKENS}, the "
            "reply margin the NUC keeps free of the context"
        )
    if not _one_placeholder(profile.route_prompt, AGENTS_PLACEHOLDER):
        lines.append(
            f"the route prompt must contain {AGENTS_PLACEHOLDER} exactly once "
            "and no other brace"
        )
    directory = (
        Path(profile.stt.model)
        if Path(profile.stt.model).is_absolute()
        else (
            models_root / profile.stt.model
            if models_root is not None
            else resolve_checkout_path(profile.stt.model)
        )
    )
    missing = [name for name in WHISPER_FILES if not (directory / name).is_file()]
    if missing:
        lines.append(
            f"the speech-to-text model {profile.stt.model} is missing "
            f"{', '.join(missing)}: 'make server-fetch-models' fetches the model"
        )
    if profile.stt.compute_type not in STT_COMPUTE_TYPES:
        lines.append(
            f"compute type {profile.stt.compute_type!r} is not one of: "
            f"{', '.join(STT_COMPUTE_TYPES)}"
        )
    if profile.stt.beam_size < 1:
        lines.append(f"beam size {profile.stt.beam_size} is below 1")
    if not _one_placeholder(profile.stt.hotwords_wording, HINTS_PLACEHOLDER):
        lines.append(
            f"the hotwords wording must contain {HINTS_PLACEHOLDER} exactly once "
            "and no other brace"
        )
    lines += voice_complaints(profile.tts, models_root)
    return lines


def tts_directory(model: str, models_root: Path | None = None) -> Path:
    """The engine's directory `model`, under `models_root` or the checkout."""
    from autobot_server.config import resolve_checkout_path

    path = Path(model)
    if path.is_absolute():
        return path
    return (
        models_root / path if models_root is not None else resolve_checkout_path(path)
    )


def offered_voices(model: str, models_root: Path | None = None) -> tuple[str, ...]:
    """The voices the engine's directory holds, read from its file names.

    No model is loaded: a voice is a `.pt` file of the directory's `voices/`.
    """
    directory = tts_directory(model, models_root) / VOICES_DIR
    if not directory.is_dir():
        return ()
    return tuple(
        sorted(path.stem for path in directory.iterdir() if path.suffix == VOICE_SUFFIX)
    )


def voice_complaints(tts: TtsOptions, models_root: Path | None = None) -> list[str]:
    """Why the voice `tts` names cannot be saved or installed (MV-19).

    A profile with no voice asks nothing of the engine's files: the `tts`
    job is then not ready, and says so in `/health`.
    """
    if not tts.voice:
        return []
    directory = tts_directory(tts.model, models_root)
    missing = [name for name in KOKORO_FILES if not (directory / name).is_file()]
    if missing:
        files = ", ".join(missing)
        return [
            (
                f"the text-to-speech model {tts.model} is missing {files}: "
                "'make server-fetch-models' fetches the model"
            )
        ]
    if tts.voice not in offered_voices(tts.model, models_root):
        return [
            (
                f"the voice {tts.voice!r} is not one {tts.model} offers: its "
                f"{VOICES_DIR}/ holds no {tts.voice}{VOICE_SUFFIX}"
            )
        ]
    return []


def renamed(profile: Profile, name: str) -> Profile:
    """A copy of `profile` under another name."""
    return replace(profile, name=name)
