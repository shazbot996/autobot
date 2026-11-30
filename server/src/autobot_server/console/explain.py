"""The home model's settings, in plain words (IC-13, IC-26).

The owner is configuring a language model, and a speech model, for the first
time. A setting he cannot read in plain words, with a range and a value to
start from, is one he cannot choose. So the two tables of the spec are data
here: one `Explanation` a setting, with what it does, its safe range, its
recommended value for routing and for chat, and when a change takes effect.
The Parameters and Speech-to-text screens show them beside each value, and
the script that draws the page holds none of these words.

The recommended values are starting points for `qwen3:8b` on the 2080 Ti,
to be confirmed with `make server-eval` (IC-18).

A value outside its safe range is allowed: the owner is learning, and the
ranges inform him rather than forbid. `marks` lists each such value, for the
editors and for the install confirmation. The few values that are refused
outright are `autobot_server.profiles.complaints`.
"""

from __future__ import annotations

from dataclasses import dataclass

from autobot_server.profiles import Profile, Sampling

# When a change takes effect.
PER_REQUEST = "per request"
MODEL_LOAD = "model load"
OLLAMA_SERVICE = "Ollama service"
SPEECH_RELOAD = "speech reload"
NEVER = "—"
READ_ONLY = "read-only"

# The kinds of value an editor takes.
TEXT = "text"
LONG_TEXT = "long text"
INTEGER = "integer"
NUMBER = "number"
BOOLEAN = "boolean"


@dataclass(frozen=True)
class Explanation:
    """One setting: what it does, its safe range, a value to start from."""

    setting: str
    # What it does, in plain words.
    words: str
    safe_range: str
    # The recommended value for routing; for a setting both jobs share, or
    # one of the speech model, the one recommended value.
    recommended_route: str
    # The recommended value for chat; empty when the setting is not per job.
    recommended_chat: str
    # One of the constants above.
    takes_effect: str
    # The profile's field the setting is: `temperature`, `context`,
    # `beam_size`. Empty for a setting no profile holds.
    key: str = ""
    # Fixed by the contract or by IS-24: shown, never edited.
    read_only: bool = False
    # One value for routing and chat both: what Ollama loads the model with.
    shared: bool = False
    kind: str = NUMBER
    # The bounds of the safe range, for a number: routing's, then chat's.
    # None when the range is not a pair of numbers.
    route_range: tuple[float, float] | None = None
    chat_range: tuple[float, float] | None = None


PARAMETERS: tuple[Explanation, ...] = (
    Explanation(
        setting="Model tag",
        words="Which model Ollama runs. One model serves both jobs (IS-10).",
        safe_range="a model Ollama holds that fits the budget",
        recommended_route="qwen3:8b",
        recommended_chat="",
        takes_effect=MODEL_LOAD,
        key="model",
        shared=True,
        kind=TEXT,
    ),
    Explanation(
        setting="Context length (num_ctx)",
        words=(
            "How much text the model can see at once: the system prompt, the agent "
            "list, the conversation and the reply. More costs VRAM: about 144 KiB a "
            "token for qwen3:8b at f16, so 8,192 tokens is about 1.1 GiB."
        ),
        safe_range=(
            "from [server] llm_context up to what fits 1.5 GB: about 10,240 at f16, "
            "about twice that at q8_0"
        ),
        recommended_route="8192",
        recommended_chat="",
        takes_effect=MODEL_LOAD,
        key="context",
        shared=True,
        kind=INTEGER,
    ),
    Explanation(
        setting="Temperature",
        words=(
            "How adventurous each next word is. At 0 the model always takes the "
            "likeliest word and gives the same answer every time. Higher values "
            "give more variety and more mistakes."
        ),
        safe_range="0 to 1.0",
        recommended_route=(
            "0 (0 to 0.3): routing is a classification, and the same transcript "
            "should route the same way every time"
        ),
        recommended_chat="0.7 (0.3 to 1.0): Qwen's own value for non-thinking chat",
        takes_effect=PER_REQUEST,
        key="temperature",
        route_range=(0.0, 1.0),
        chat_range=(0.0, 1.0),
    ),
    Explanation(
        setting="top_p",
        words=(
            "Considers only the likeliest words whose chances add up to this share. "
            "Lower is safer and plainer. No effect at temperature 0."
        ),
        safe_range="0.5 to 1.0",
        recommended_route="0.8",
        recommended_chat="0.8",
        takes_effect=PER_REQUEST,
        key="top_p",
        route_range=(0.5, 1.0),
        chat_range=(0.5, 1.0),
    ),
    Explanation(
        setting="top_k",
        words=(
            "Considers only this many of the likeliest words. No effect at "
            "temperature 0."
        ),
        safe_range="10 to 40",
        recommended_route="20",
        recommended_chat="20",
        takes_effect=PER_REQUEST,
        key="top_k",
        kind=INTEGER,
        route_range=(10, 40),
        chat_range=(10, 40),
    ),
    Explanation(
        setting="Repeat penalty",
        words="Makes words already used less likely. 1.0 is off.",
        safe_range="1.0 to 1.15",
        recommended_route=(
            "1.0: a route must repeat agent and mode names from its prompt, and a "
            "penalty pushes the model away from them"
        ),
        recommended_chat="1.0; raise toward 1.1 only if replies loop",
        takes_effect=PER_REQUEST,
        key="repeat_penalty",
        route_range=(1.0, 1.15),
        chat_range=(1.0, 1.15),
    ),
    Explanation(
        setting="Maximum tokens (num_predict)",
        words=(
            "The longest the answer may be. The model stops there, even mid-sentence."
        ),
        safe_range="routing 64 to 256; chat 256 to 1024",
        recommended_route="128: a route answer is a short JSON object",
        recommended_chat="512",
        takes_effect=PER_REQUEST,
        key="max_tokens",
        kind=INTEGER,
        route_range=(64, 256),
        chat_range=(256, 1024),
    ),
    Explanation(
        setting="Thinking (think)",
        words=(
            "Qwen3 can reason privately before it answers. Those tokens come first "
            "and are never spoken, so they delay the answer by seconds."
        ),
        safe_range="on or off",
        recommended_route="off: routing has 1.5 s (IS-4)",
        recommended_chat="off: the first spoken token has 2.0 s (IS-4)",
        takes_effect=PER_REQUEST,
        key="think",
        kind=BOOLEAN,
    ),
    Explanation(
        setting="keep_alive",
        words="How long Ollama keeps the model loaded after a request.",
        safe_range="fixed at -1, forever (IS-24)",
        recommended_route=READ_ONLY,
        recommended_chat=READ_ONLY,
        takes_effect=NEVER,
        read_only=True,
    ),
    Explanation(
        setting="KV cache type (OLLAMA_KV_CACHE_TYPE)",
        words=(
            "The precision of the model's working memory of the context. f16 is "
            "full; q8_0 uses half the memory, usually with little loss; q4_0 uses a "
            "quarter, with noticeable loss. It needs OLLAMA_FLASH_ATTENTION=1, "
            "which is untried on Turing."
        ),
        safe_range="f16 or q8_0",
        recommended_route="f16 (service-wide)",
        recommended_chat="",
        takes_effect=OLLAMA_SERVICE,
        shared=True,
        kind=TEXT,
    ),
    Explanation(
        setting="OLLAMA_NUM_PARALLEL",
        words="How many requests Ollama runs at once.",
        safe_range="fixed at 1 (IS-10)",
        recommended_route=READ_ONLY,
        recommended_chat=READ_ONLY,
        takes_effect=OLLAMA_SERVICE,
        read_only=True,
    ),
)

# What the contract fixes in every request: shown read-only (IC-13).
FIXED: tuple[Explanation, ...] = (
    Explanation(
        setting="format",
        words=(
            "The JSON schema the answer is held to: the closed list of agents for "
            "routing, the NUC's response schema for chat (IS-9)."
        ),
        safe_range="fixed by the contract",
        recommended_route=READ_ONLY,
        recommended_chat=READ_ONLY,
        takes_effect=NEVER,
        read_only=True,
    ),
    Explanation(
        setting="tools",
        words=(
            "The tools the model may call, sent as their schemas. The NUC runs "
            "them; the server runs none (IS-21)."
        ),
        safe_range="fixed by the contract",
        recommended_route=READ_ONLY,
        recommended_chat=READ_ONLY,
        takes_effect=NEVER,
        read_only=True,
    ),
    Explanation(
        setting="stream",
        words=(
            "Whether the answer comes a token at a time. Chat streams so the first "
            "words can be spoken early; routing does not."
        ),
        safe_range="fixed by the contract",
        recommended_route=READ_ONLY,
        recommended_chat=READ_ONLY,
        takes_effect=NEVER,
        read_only=True,
    ),
)

SPEECH: tuple[Explanation, ...] = (
    Explanation(
        setting="Model ([server] stt_model)",
        words=(
            "Which faster-whisper model transcribes. A larger model hears unclear "
            "words better, but is slower and uses more of the card."
        ),
        safe_range=(
            "a directory under models/ that holds model.bin, config.json and "
            "tokenizer.json, put there by make server-fetch-models"
        ),
        recommended_route="models/faster-whisper/large-v3-turbo",
        recommended_chat="",
        takes_effect=SPEECH_RELOAD,
        key="model",
        kind=TEXT,
    ),
    Explanation(
        setting="Compute type ([server] stt_compute_type)",
        words=(
            "The precision the model runs in on the card. int8_float16 uses less "
            "memory with little loss; float16 is full precision."
        ),
        safe_range="int8_float16 or float16 (IS-10)",
        recommended_route="int8_float16",
        recommended_chat="",
        takes_effect=SPEECH_RELOAD,
        key="compute_type",
        kind=TEXT,
    ),
    Explanation(
        setting="Beam size",
        words=(
            "How many guesses at the sentence the model keeps open while it "
            "decodes. At 1 it takes its first guess. More guesses catch unclear "
            "words better, and take longer."
        ),
        safe_range="1 to 5",
        recommended_route="5",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="beam_size",
        kind=INTEGER,
        route_range=(1, 5),
    ),
    Explanation(
        setting="VAD filter",
        words=(
            "The model's own voice-activity filter, which cuts silence out before "
            "transcribing. The NUC's VAD has already cut the utterance (IS-8), so a "
            "second cut can clip a first or last word."
        ),
        safe_range="on or off",
        recommended_route="off",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="vad_filter",
        kind=BOOLEAN,
    ),
    Explanation(
        setting="VAD speech threshold",
        words=(
            "Used only with the filter on. How sure the filter must be that a "
            "moment is speech before it keeps it."
        ),
        safe_range="0.3 to 0.7",
        recommended_route="0.5",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="vad_threshold",
        route_range=(0.3, 0.7),
    ),
    Explanation(
        setting="VAD minimum silence",
        words=(
            "Used only with the filter on. How long a pause must be before the "
            "filter cuts it out."
        ),
        safe_range="500 to 2000 ms",
        recommended_route="2000 ms",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="vad_min_silence_ms",
        kind=INTEGER,
        route_range=(500, 2000),
    ),
    Explanation(
        setting="Hotwords wording",
        words=(
            "How the hints the NUC sends with each utterance, autobot's own words "
            "(IS-16), are put to the model. It tells the model how those words are "
            "spelled without forcing them onto other speech. The hints themselves "
            "come from the NUC and are not edited here."
        ),
        safe_range="contains {hints} exactly once and no other brace",
        recommended_route="Glossary: {hints}.",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="hotwords_wording",
        kind=TEXT,
    ),
    Explanation(
        setting="Initial prompt",
        words=(
            "Text the model treats as if it had been said just before the "
            "utterance. It steers spelling, punctuation and style. A long or "
            "unusual prompt can make the model repeat it on near-silent audio. It "
            "shares the model's prompt of at most 224 tokens with the hotwords."
        ),
        safe_range="empty, or a sentence or two",
        recommended_route="empty",
        recommended_chat="",
        takes_effect=PER_REQUEST,
        key="initial_prompt",
        kind=LONG_TEXT,
    ),
    Explanation(
        setting="Language",
        words=(
            "The language the model transcribes. A short command is too little "
            "audio for the model to tell its language reliably."
        ),
        safe_range="fixed at en",
        recommended_route=READ_ONLY,
        recommended_chat="",
        takes_effect=NEVER,
        read_only=True,
        kind=TEXT,
    ),
    Explanation(
        setting="Temperature",
        words="One deterministic pass, bounded in time.",
        safe_range="fixed at 0",
        recommended_route=READ_ONLY,
        recommended_chat="",
        takes_effect=NEVER,
        read_only=True,
    ),
)

# The longest initial prompt that is still "a sentence or two", in characters.
INITIAL_PROMPT_CHARS = 300

# What a change of the engine takes effect at.
VOICE_RELOAD = "voice reload"
NEXT_SENTENCE = "next sentence"

# Mother's voice (MV-18): the two settings of the Voices screen.
VOICE: tuple[Explanation, ...] = (
    Explanation(
        setting="Engine ([server] tts_model)",
        words=(
            "Which speech engine speaks Mother's sentences on the card. It is a "
            "directory of the engine's files; another engine is loaded when a "
            "profile that names it is installed."
        ),
        safe_range=(
            "a directory under models/ that holds config.json, kokoro-v1_0.pth "
            "and voices/, put there by make server-fetch-models"
        ),
        recommended_route="models/kokoro/v1.0",
        recommended_chat="",
        takes_effect=VOICE_RELOAD,
        key="model",
        kind=TEXT,
    ),
    Explanation(
        setting="Voice (tts_voice)",
        words=(
            "Which of the engine's voices Mother speaks in. The NUC asks for "
            "Mother and never names a voice: this setting is what she sounds "
            "like. Left empty, the server's voice is off and the NUC speaks with "
            "piper."
        ),
        safe_range=(
            "a voice the engine's voices/ holds a file for, that has passed the "
            "evaluation's two budgets and the listening check"
        ),
        recommended_route="the voice you prefer in the listening check",
        recommended_chat="",
        takes_effect=NEXT_SENTENCE,
        key="voice",
        kind=TEXT,
    ),
)


def _outside(value: object, bounds: tuple[float, float] | None) -> bool:
    if bounds is None or isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return not bounds[0] <= value <= bounds[1]


def _sampling_marks(job: str, sampling: Sampling) -> list[str]:
    lines: list[str] = []
    for row in PARAMETERS:
        bounds = row.route_range if job == "route" else row.chat_range
        if row.shared or row.read_only or not row.key or bounds is None:
            continue
        value = getattr(sampling, row.key)
        if _outside(value, bounds):
            lines.append(
                f"{job} {row.setting} {value:g} is outside its safe range, "
                f"{bounds[0]:g} to {bounds[1]:g}"
            )
    return lines


def marks(profile: Profile) -> list[str]:
    """Each value of `profile` outside its safe range, a line each.

    These are allowed, and shown: in the editor beside the value, and in the
    install confirmation (IC-11, IC-26).
    """
    lines = [
        *_sampling_marks("route", profile.route),
        *_sampling_marks("chat", profile.chat),
    ]
    for row in SPEECH:
        if row.read_only or row.route_range is None:
            continue
        value = getattr(profile.stt, row.key)
        if _outside(value, row.route_range):
            lines.append(
                f"speech-to-text {row.setting} {value:g} is outside its safe range, "
                f"{row.route_range[0]:g} to {row.route_range[1]:g}"
            )
    if len(profile.stt.initial_prompt) > INITIAL_PROMPT_CHARS:
        lines.append(
            "speech-to-text Initial prompt is longer than a sentence or two "
            f"({len(profile.stt.initial_prompt)} characters)"
        )
    return lines
