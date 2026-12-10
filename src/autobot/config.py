"""Load and validate `config/autobot.toml`.

The file is the only place configuration lives. `load_config` turns it into
frozen dataclasses and raises `ConfigError` with a one-line message for
anything wrong with it; command-line entry points catch `ConfigError` and
print that line instead of a traceback.

`repo_root` and `resolve_repo_path` are how every module finds paths inside
the repository (`run/`, `models/`, the config file itself).
"""

from __future__ import annotations

import ipaddress
import os
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from autobot.tones import (
    DEFAULT_NOTES,
    DEFAULT_SOUND,
    DEFAULT_VOLUME,
    SOUNDS,
    note_complaint,
)

CONFIG_ENV_VAR = "AUTOBOT_CONFIG"
DEFAULT_CONFIG_PATH = Path("config/autobot.toml")

# A wake phrase kind is the detector that implements the phrase.
KIND_TEXT_MATCH = "text_match"
KIND_OPENWAKEWORD = "openwakeword"
# The no-training baseline: sherpa-onnx open-vocabulary keyword spotting. It
# needs no `model`: its model is fetched into `models/sherpa-kws/`.
KIND_SHERPA_KWS = "sherpa_kws"
WAKE_PHRASE_KINDS = (KIND_TEXT_MATCH, KIND_OPENWAKEWORD, KIND_SHERPA_KWS)

# The colour themes of the terminal user interface, in the order `T` cycles them.
TUI_THEMES = ("light", "dark", "sun")

# The agents a routing rule can hand a command to, each defined by one
# `[[agents]]` table (AG-1). The echo is the first.
AGENT_ECHO = "echo"
AGENT_QUESTION = "question"
AGENT_WEATHER = "weather"
AGENT_TIME = "time"
AGENT_CAMERA = "camera"
AGENT_INTRODUCE = "introduce"
# Mother, the core agent: the conversation the owner falls through to when
# no route is admitted, or asks for by name (IS-19, MO-1). She is Tier 2;
# autobot's own voice, the reflexes and the commands are Tier 1 (MO-2).
AGENT_MOTHER = "mother"
# The lists skill's keyword door: a few fixed sentences, no model (TK-12).
AGENT_LISTS = "lists"
# The kitchen skill's keyword door: dinner, the pantry and the list, no model (KA-9).
AGENT_KITCHEN = "kitchen"
# What the core agent was named before it was Mother: refused, with a hint.
_OLD_CORE_NAME = "core"
ROUTE_AGENTS = (
    AGENT_ECHO,
    AGENT_QUESTION,
    AGENT_WEATHER,
    AGENT_TIME,
    AGENT_CAMERA,
    AGENT_INTRODUCE,
    AGENT_MOTHER,
    AGENT_LISTS,
    AGENT_KITCHEN,
)
# The mode the `forecast` rule hands the weather agent (AG-7).
MODE_FORECAST = "forecast"

# The model behind an agent (IS-18): none (code only), the inference server's
# language model, or Gemini as the service account.
MODEL_NONE = "none"
MODEL_LOCAL = "local"
MODEL_GEMINI = "gemini"
AGENT_MODELS = (MODEL_NONE, MODEL_LOCAL, MODEL_GEMINI)

# The type of an agent's parameter, or of a tool's (IS-18, IS-21).
PARAMETER_TYPES = ("string", "integer", "number", "boolean")
# A parameter's or a tool's name: lower-case letters, digits and underscores.
_SLOT_NAME = re.compile(r"[a-z_][a-z0-9_]*")

# The server's speech-to-text compute types that Turing has (IS-10).
STT_COMPUTE_TYPES = ("int8_float16", "float16")
# The language model runtimes the server can reach (IS-10).
SERVER_RUNTIMES = ("ollama",)

# The Gemini API the `question` agent calls (GC-11): Vertex AI, as the service
# account, or the Gemini Developer API, with an API key kept as a secret.
GEMINI_VERTEX_AI = "aiplatform.googleapis.com"
GEMINI_DEVELOPER_API = "generativelanguage.googleapis.com"
GEMINI_APIS = (GEMINI_VERTEX_AI, GEMINI_DEVELOPER_API)

# What every service account's address ends in.
SERVICE_ACCOUNT_DOMAIN = ".iam.gserviceaccount.com"

# A Google Cloud project id: 6 to 30 lower-case letters, digits and hyphens,
# starting with a letter and not ending in a hyphen.
_PROJECT_ID = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
# A region, as `us-east5` or `northamerica-northeast1`.
_REGION = re.compile(r"[a-z]+(-[a-z]+)+[0-9]+")
# The location that serves a model from Google's whole network, not one region.
GLOBAL_LOCATION = "global"
# A model's id, as it stands in a request: `gemini-2.5-flash`.
_MODEL_ID = re.compile(r"[a-z0-9][a-z0-9._-]{1,62}")
_SERVICE_ACCOUNT = re.compile(
    r"[a-z0-9][a-z0-9-]*@[a-z0-9.-]+" + re.escape(SERVICE_ACCOUNT_DOMAIN)
)

# An audio device: a substring of a device name, or a numeric index.
type DeviceSpec = str | int


class ConfigError(Exception):
    """The configuration is missing or invalid. The message is one line."""


@dataclass(frozen=True)
class HostConfig:
    # Hostname of the NUC; empty when unset.
    nuc_hostname: str = ""


@dataclass(frozen=True)
class AudioConfig:
    input_device: DeviceSpec
    output_device: DeviceSpec
    sample_rate: int = 16000
    frame_ms: int = 80
    # The microphone before echo cancellation, read only by `make echo-check`
    # to measure the canceller against (EC-4); empty when unset.
    raw_input_device: DeviceSpec = ""

    @property
    def frame_samples(self) -> int:
        """Samples in one frame (1280 at 16 kHz and 80 ms)."""
        return self.sample_rate * self.frame_ms // 1000


@dataclass(frozen=True)
class WakePhraseConfig:
    phrase: str
    kind: str
    target: str
    # Model file path, relative to the repository root; `openwakeword` needs
    # it, `text_match` and `sherpa_kws` do not use it.
    model: str = ""
    threshold: float = 0.5

    @property
    def model_path(self) -> Path | None:
        """The absolute model path, or None when no model is configured."""
        return resolve_repo_path(self.model) if self.model else None


@dataclass(frozen=True)
class TonesConfig:
    """The `[tones]` table: the tones autobot plays for his own steps (`autobot.tones`).

    `sound` is the timbre every tone is played in; `notes` the pair (A, B)
    that each verb plays in its own order: `open` A B, `close` B A, `heard`
    A. `volume` is the loudest sample, as a share of full scale.
    """

    sound: str = DEFAULT_SOUND
    notes: tuple[str, str] = DEFAULT_NOTES
    volume: float = DEFAULT_VOLUME
    # Mother's own family, `[tones.mother]` (TT-14).
    mother: MotherTonesConfig = field(default_factory=lambda: MotherTonesConfig())


# Mother's tones when `[tones.mother]` is absent: lower notes on a plain
# sine, plainly not autobot's `tick` on `E5 A5` (TT-14).
DEFAULT_MOTHER_SOUND = "sine"
DEFAULT_MOTHER_NOTES = ("C4", "G4")
DEFAULT_MOTHER_VOLUME = 0.3
# The one line a `[tones.mother]` equal to `[tones]` is refused with (TT-14).
TONES_MUST_DIFFER = "[tones.mother] must differ from [tones] in its sound or its notes"


@dataclass(frozen=True)
class MotherTonesConfig:
    """The `[tones.mother]` table: the tones Mother plays (TT-13, TT-14).

    The keys of `[tones]`. Her verbs are `caught` A, `taken` A B, `waiting`
    B and `fallback` B A A. A `volume` of 0 turns her tones off (TT-17).
    """

    sound: str = DEFAULT_MOTHER_SOUND
    notes: tuple[str, str] = DEFAULT_MOTHER_NOTES
    volume: float = DEFAULT_MOTHER_VOLUME


# The personas: who speaks (MO-5). autobot himself, Tier 1, is `reflex`;
# Mother, Tier 2, is `mother`. Both must be named in `[voices]`.
PERSONA_REFLEX = "reflex"
PERSONA_MOTHER = "mother"
REQUIRED_PERSONAS = (PERSONA_REFLEX, PERSONA_MOTHER)
# A persona's name, as a key of `[voices]`.
_PERSONA_NAME = re.compile(r"[a-z][a-z0-9_]*")
# A piper voice: `<ll>_<CC>-<name>-<quality>`, as `en_US-joe-medium`.
_PIPER_VOICE = re.compile(r"[a-z]{2,3}_[A-Z]{2}-[A-Za-z0-9_]+-[a-z_]+")
DEFAULT_VOICES = (
    (PERSONA_REFLEX, "en_US-joe-medium"),
    (PERSONA_MOTHER, "en_US-lessac-medium"),
)


@dataclass(frozen=True)
class VoicesConfig:
    """The `[voices]` table: each persona and the piper voice it speaks in (MO-5).

    An agent names a persona, not a file, so changing a persona's voice
    is one edit. No two personas share a voice: the change of voice is
    what makes the boundary between the tiers audible.
    """

    # (persona, piper voice), in the file's order.
    personas: tuple[tuple[str, str], ...] = DEFAULT_VOICES

    def voice(self, persona: str) -> str:
        """The piper voice of `persona`; KeyError when `[voices]` does not name it."""
        for name, voice in self.personas:
            if name == persona:
                return voice
        raise KeyError(persona)

    @property
    def names(self) -> tuple[str, ...]:
        """The personas, in the file's order."""
        return tuple(name for name, _ in self.personas)

    @property
    def reflex(self) -> str:
        """autobot's own voice: the side tasks' answers and his own lines."""
        return self.voice(PERSONA_REFLEX)

    @property
    def mother(self) -> str:
        """Mother's voice."""
        return self.voice(PERSONA_MOTHER)


# Mother's two listening modes (TT-1): a pause takes the turn in `quick`;
# only the `submit` reflex does in `composing`.
LISTENING_MODE_QUICK = "quick"
LISTENING_MODE_COMPOSING = "composing"
LISTENING_MODES = (LISTENING_MODE_QUICK, LISTENING_MODE_COMPOSING)


@dataclass(frozen=True)
class TimingConfig:
    """The `[timing]` table: timings tuned once the face is running (MO-12)."""

    # The standing listening mode, one of `LISTENING_MODES`: the mode Mother
    # listens in when the daemon starts, and goes back to after every turn.
    # The `compose` and `quick` reflexes ("long question", "short question")
    # change the standing mode for as long as the daemon runs; this key is
    # what it starts from, and the Reflexes and timing screen writes it.
    listening_mode: str = LISTENING_MODE_QUICK
    # The quick pause: the silence Mother waits for before she takes a turn,
    # in seconds, above 0 and at most `TURN_QUIET_SECONDS_MAX` (TT-3).
    turn_quiet_seconds: float = 0.9
    # The budget for her first spoken word after the owner stops speaking,
    # in seconds (IS-4). A turn over it is a detail line, not an error.
    first_word_budget_seconds: float = 2.0
    # Whether the `caught` tone plays for each stretch in quick mode: a
    # tuning aid for the quick pause (TT-13).
    quick_caught_tone: bool = True
    # Whether the semantic check may extend the quick pause once (TT-4).
    endpoint_check: bool = False
    # The semantic check's budget, in seconds (TT-4).
    endpoint_check_seconds: float = 0.25
    # The silence in composing before Mother asks "More?", in seconds (TT-7).
    compose_prompt_seconds: float = 8.0
    # How many times she asks before she waits quietly (TT-7).
    compose_prompts: int = 3


# The most seconds the quick pause may be (TT-3), any other timing of
# `[timing]` may be, and the most prompts of composing (TT-18).
TURN_QUIET_SECONDS_MAX = 5.0
TIMING_SECONDS_MAX = 60.0
COMPOSE_PROMPTS_MAX = 10


@dataclass(frozen=True)
class TuiConfig:
    # One of `TUI_THEMES`.
    theme: str = "light"


@dataclass(frozen=True)
class RouteConfig:
    """One routing rule: a command heard after the wake goes to `agent`."""

    # The word or words to find in what is said after the wake phrase.
    command: str
    # One of `ROUTE_AGENTS`.
    agent: str
    # A word the agent receives with the command, as a parameter (AG-7):
    # `forecast` on a weather rule. Empty when the rule carries none.
    mode: str = ""
    # Phrases that mean the same as the command, for the semantic match of
    # the cascade's tier 2 (IS-17). Empty when the rule has none.
    examples: tuple[str, ...] = ()


# The rules when the file has no `[[routes]]`, in the order of the tree:
# one per agent, and the aliases `forecast` and `cameras` (AG-7).
DEFAULT_ROUTES = (
    # Asking for Mother by name comes first (MO-14).
    RouteConfig(command="mother", agent=AGENT_MOTHER),
    RouteConfig(command="question", agent=AGENT_QUESTION),
    RouteConfig(command="weather", agent=AGENT_WEATHER),
    RouteConfig(command="forecast", agent=AGENT_WEATHER, mode=MODE_FORECAST),
    RouteConfig(command="time", agent=AGENT_TIME),
    RouteConfig(command="camera", agent=AGENT_CAMERA),
    RouteConfig(command="cameras", agent=AGENT_CAMERA),
    RouteConfig(command="introduce", agent=AGENT_INTRODUCE),
    # The lists agent's two commands stand before the echo's (TK-12).
    RouteConfig(command="list", agent=AGENT_LISTS),
    RouteConfig(command="lists", agent=AGENT_LISTS),
    # The kitchen agent's three commands, with the sentences of its forms (KA-9, KA-10).
    RouteConfig(
        command="dinner",
        agent=AGENT_KITCHEN,
        examples=("what's for dinner", "what are we having tonight"),
    ),
    RouteConfig(
        command="pantry",
        agent=AGENT_KITCHEN,
        examples=(
            "we're out of cumin",
            "we're low on rice",
            "how much rice do we have",
            "what are we low on",
        ),
    ),
    RouteConfig(
        command="kitchen",
        agent=AGENT_KITCHEN,
        examples=("we're eating out friday", "undo that"),
    ),
    RouteConfig(command="echo", agent=AGENT_ECHO),
)

# The built-in actions a reflex can name (EC-8). The action's code is
# autobot's own; a `[[reflexes]]` entry only names it.
REFLEX_CANCEL = "cancel"
REFLEX_PROGRESS = "progress"
REFLEX_QUIET = "quiet"
REFLEX_REPEAT = "repeat"
REFLEX_SERVER = "server"
# The six that act on Mother's session, as buttons act on a form (TT-8).
REFLEX_SUBMIT = "submit"
REFLEX_HOLD = "hold"
REFLEX_DROP_LAST = "drop_last"
REFLEX_READ_BACK = "read_back"
REFLEX_COMPOSE = "compose"
REFLEX_QUICK = "quick"
# The two of them that also set the standing listening mode, so they act
# with no session running: `compose` makes it composing, `quick` quick.
MODE_REFLEX_ACTIONS = (REFLEX_COMPOSE, REFLEX_QUICK)
SESSION_REFLEX_ACTIONS = (
    REFLEX_SUBMIT,
    REFLEX_HOLD,
    REFLEX_DROP_LAST,
    REFLEX_READ_BACK,
    REFLEX_COMPOSE,
    REFLEX_QUICK,
)
REFLEX_ACTIONS = (
    REFLEX_CANCEL,
    REFLEX_PROGRESS,
    REFLEX_QUIET,
    REFLEX_REPEAT,
    REFLEX_SERVER,
    *SESSION_REFLEX_ACTIONS,
)


@dataclass(frozen=True)
class ReflexConfig:
    """One reflex: the wake phrase and `phrase`, said alone, runs `action` (EC-6)."""

    # The words said after the wake phrase.
    phrase: str
    # One of `REFLEX_ACTIONS`.
    action: str


# The reflexes when the file has no `[[reflexes]]`: the five of EC-8 and the
# six session reflexes of TT-8. Each acts at once: a reflex never asks first.
DEFAULT_REFLEXES = (
    ReflexConfig(phrase="cancel", action=REFLEX_CANCEL),
    ReflexConfig(phrase="check progress", action=REFLEX_PROGRESS),
    ReflexConfig(phrase="stop talking", action=REFLEX_QUIET),
    ReflexConfig(phrase="repeat that", action=REFLEX_REPEAT),
    ReflexConfig(phrase="server status", action=REFLEX_SERVER),
    ReflexConfig(phrase="that's all", action=REFLEX_SUBMIT),
    ReflexConfig(phrase="hold on", action=REFLEX_HOLD),
    ReflexConfig(phrase="scratch that", action=REFLEX_DROP_LAST),
    ReflexConfig(phrase="read it back", action=REFLEX_READ_BACK),
    ReflexConfig(phrase="long question", action=REFLEX_COMPOSE),
    ReflexConfig(phrase="short question", action=REFLEX_QUICK),
)

# The most seconds a session timing may be set to (EC-9).
SESSION_SECONDS_MAX = 60.0


@dataclass(frozen=True)
class SessionConfig:
    """The shared timings of a session: the `[session]` table (EC-9)."""

    # How long the session listens for a command before it ends.
    idle_seconds: float = 5.0


# The weather agent's API key, as a secret in Secret Manager (GC-9).
DEFAULT_WEATHER_SECRET = "autobot-weather-api-key"

# The settings an agent owns, beyond the keys every definition has. A key
# of one agent is refused on another, by name.
AGENT_SETTINGS: Mapping[str, tuple[str, ...]] = {
    AGENT_WEATHER: ("zip_code", "daily_limit", "minute_limit", "secret"),
    AGENT_CAMERA: ("folder", "commands"),
    AGENT_MOTHER: ("stays",),
    AGENT_LISTS: ("skill",),
}
# The skills autobot has: the code behind a group of tools, written once
# (TK-5). The lists skill is the first.
SKILL_LISTS = "lists"
# The shared settings a skill owns, kept once in its `[[skills]]` table
# (TK-4). A key of one skill is refused on another, by name.
SKILL_SETTINGS: Mapping[str, tuple[str, ...]] = {
    SKILL_LISTS: ("bucket", "prefix", "daily_limit", "minute_limit"),
}
# The settings a tool owns, beyond the keys every `[[tools]]` entry has. The
# five list tools own none: their settings are their skill's.
TOOL_SETTINGS: Mapping[str, tuple[str, ...]] = {}
# The keys of every `[[tools]]` table.
_TOOL_KEYS = ("name", "description", "parameters", "skill")
# How long an agent's answer stays on the screen after it has finished, in
# seconds, when its definition does not say; and the most it may be set to.
DEFAULT_LINGER_SECONDS = 3.0
LINGER_SECONDS_MAX = 60.0
# The keys of every `[[agents]]` table.
_AGENT_KEYS = (
    "name",
    "description",
    "prompt",
    "listening",
    "voice",
    "model",
    "fallback",
    "parameters",
    "tools",
    "pages",
    "linger_seconds",
)
# A zip code: five digits.
_ZIP_CODE = re.compile(r"[0-9]{5}")
# A Secret Manager secret's id.
_SECRET_ID = re.compile(r"[A-Za-z0-9_-]{1,255}")

# An allowed value of a parameter, of the parameter's type.
type ParameterValue = str | int | float | bool


@dataclass(frozen=True)
class ParameterConfig:
    """One named slot of an agent or a tool: `[[agents.parameters]]` (IS-18)."""

    name: str
    # One of `PARAMETER_TYPES`.
    type: str = "string"
    # The values it may take; empty when any value of its type will do.
    values: tuple[ParameterValue, ...] = ()
    required: bool = False


@dataclass(frozen=True)
class ToolEntry:
    """One entry of the tool catalogue: one `[[tools]]` table (TK-4).

    A tool is one named function an agent's model may call. The NUC runs it
    (IS-21); its code is in the tool registry, not here.
    """

    name: str
    # Sent to the model as the tool's description.
    description: str = ""
    parameters: tuple[ParameterConfig, ...] = ()
    # The skill the tool belongs to, a `[[skills]]` name; empty when none.
    skill: str = ""
    # The tool's own settings (`TOOL_SETTINGS`), by key.
    settings: Mapping[str, ParameterValue] = field(default_factory=dict)


# The lists skill's defaults (TK-11): a long conversation of tool rounds fits
# in a day's count, and a loop is stopped within a minute.
DEFAULT_LISTS_PREFIX = "lists/"
DEFAULT_LISTS_DAILY_LIMIT = 500
DEFAULT_LISTS_MINUTE_LIMIT = 30


@dataclass(frozen=True)
class SkillConfig:
    """One skill's shared settings: one `[[skills]]` table (TK-4).

    The settings a skill owns (`SKILL_SETTINGS`) keep their defaults on every
    other skill, where they mean nothing.
    """

    # One of the keys of `SKILL_SETTINGS`.
    name: str
    # lists: the Cloud Storage bucket the lists are kept in, one of
    # `[gcp] buckets`; empty until the owner sets it (TK-9).
    bucket: str = ""
    # lists: what every list object's name starts with.
    prefix: str = DEFAULT_LISTS_PREFIX
    # lists: the skill's own cap on its calls to Cloud Storage (TK-11).
    daily_limit: int = DEFAULT_LISTS_DAILY_LIMIT
    minute_limit: int = DEFAULT_LISTS_MINUTE_LIMIT


def _list_tool(name: str, description: str, *slots: str) -> ToolEntry:
    return ToolEntry(
        name=name,
        description=description,
        parameters=tuple(ParameterConfig(name=slot, required=True) for slot in slots),
        skill=SKILL_LISTS,
    )


# The five tools of the lists skill (TK-7).
TOOL_LIST_LISTS = "list_lists"
TOOL_CREATE_LIST = "create_list"
TOOL_ADD_ITEM = "add_item"
TOOL_REMOVE_ITEM = "remove_item"
TOOL_READ_LIST = "read_list"
LISTS_TOOLS = (
    TOOL_LIST_LISTS,
    TOOL_CREATE_LIST,
    TOOL_ADD_ITEM,
    TOOL_REMOVE_ITEM,
    TOOL_READ_LIST,
)
# The ten tools of the kitchen skill (KA-3). None names a `[[skills]]` table:
# the kitchen store is on this machine and has no shared setting.
TOOL_GET_WEEK_CONTEXT = "get_week_context"
TOOL_SEARCH_RECIPES = "search_recipes"
TOOL_PROPOSE_ALTERNATIVES = "propose_alternatives"
TOOL_SET_SLOT = "set_slot"
TOOL_SWAP_SLOTS = "swap_slots"
TOOL_ADD_EXPERIMENT_RECIPE = "add_experiment_recipe"
TOOL_ADD_EXTRA_ITEM = "add_extra_item"
TOOL_SET_PANTRY_LEVEL = "set_pantry_level"
TOOL_PANTRY_QUERY = "pantry_query"
TOOL_EXPLAIN_PLAN = "explain_plan"
KITCHEN_TOOLS = (
    TOOL_GET_WEEK_CONTEXT,
    TOOL_SEARCH_RECIPES,
    TOOL_PROPOSE_ALTERNATIVES,
    TOOL_SET_SLOT,
    TOOL_SWAP_SLOTS,
    TOOL_ADD_EXPERIMENT_RECIPE,
    TOOL_ADD_EXTRA_ITEM,
    TOOL_SET_PANTRY_LEVEL,
    TOOL_PANTRY_QUERY,
    TOOL_EXPLAIN_PLAN,
)
# What a kitchen tool's argument may be, as the kitchen store has them (KS-8
# to KS-12). Written here and not imported, so the loader stands alone; a
# test holds them equal to the store's.
KITCHEN_EFFORTS = ("quick", "normal", "project")
KITCHEN_RECIPE_SOURCES = ("family", "experiment")
KITCHEN_SLOT_KINDS = ("cook", "leftovers", "eat_out", "not_home")
KITCHEN_LEVELS = ("out", "low", "1/4", "half", "3/4", "full")


def _slot(
    name: str,
    type: str = "string",
    *,
    required: bool = False,
    values: tuple[ParameterValue, ...] = (),
) -> ParameterConfig:
    return ParameterConfig(name=name, type=type, values=values, required=required)


KITCHEN_TOOL_ENTRIES = (
    ToolEntry(
        name=TOOL_GET_WEEK_CONTEXT,
        description=(
            "Gives everything needed to plan a week of dinners: the goals, who "
            "eats each night, the seven slots, each person's restrictions and "
            "dislikes, what the pantry is low on, and recent ratings. week is "
            "the week's first date, YYYY-MM-DD; left out, it is this week."
        ),
        parameters=(_slot("week"),),
    ),
    ToolEntry(
        name=TOOL_SEARCH_RECIPES,
        description=(
            "Finds recipes of the family's library, at most ten, by cuisine, "
            "effort, source or part of the name."
        ),
        parameters=(
            _slot("cuisine"),
            _slot("effort", values=KITCHEN_EFFORTS),
            _slot("source", values=KITCHEN_RECIPE_SOURCES),
            _slot("text"),
        ),
    ),
    ToolEntry(
        name=TOOL_PROPOSE_ALTERNATIVES,
        description=(
            "Gives up to n recipes that may be cooked on a date, best first, "
            "each with notes. It never offers a recipe somebody eating that "
            "night must not eat. date is YYYY-MM-DD; n is 1 to 5."
        ),
        parameters=(_slot("date", required=True), _slot("n", "integer")),
    ),
    ToolEntry(
        name=TOOL_SET_SLOT,
        description=(
            "Writes one night's dinner. kind cook needs a recipe by its name; "
            "give a one-line rationale. Refuses a locked night, and a recipe "
            "somebody eating that night must not eat. date is YYYY-MM-DD."
        ),
        parameters=(
            _slot("date", required=True),
            _slot("kind", required=True, values=KITCHEN_SLOT_KINDS),
            _slot("recipe"),
            _slot("rationale"),
            _slot("servings", "integer"),
        ),
    ),
    ToolEntry(
        name=TOOL_SWAP_SLOTS,
        description=(
            "Exchanges two nights' dinners in the same week. Refuses a locked "
            "night. Both dates are YYYY-MM-DD."
        ),
        parameters=(_slot("date_a", required=True), _slot("date_b", required=True)),
    ),
    ToolEntry(
        name=TOOL_ADD_EXPERIMENT_RECIPE,
        description=(
            "Adds a new recipe to the library as an experiment. cuisine_tags, "
            "steps and trigger_tags are lists written as one text with ; "
            "between the items. ingredients is the same, each item written "
            "as: quantity unit ingredient, for example 2 cup rice; 1 lemons."
        ),
        parameters=(
            _slot("name", required=True),
            _slot("cuisine_tags", required=True),
            _slot("effort", required=True, values=KITCHEN_EFFORTS),
            _slot("servings_base", "integer", required=True),
            _slot("ingredients", required=True),
            _slot("steps", required=True),
            _slot("trigger_tags"),
        ),
    ),
    ToolEntry(
        name=TOOL_ADD_EXTRA_ITEM,
        description=(
            "Adds one item to this week's shopping list. is_produce is true "
            "for fresh fruit and vegetables."
        ),
        parameters=(_slot("text", required=True), _slot("is_produce", "boolean")),
    ),
    ToolEntry(
        name=TOOL_SET_PANTRY_LEVEL,
        description=(
            "Records how much of an ingredient the pantry holds now. When the "
            "ingredient is uncertain it answers with the closest names and "
            "writes nothing."
        ),
        parameters=(
            _slot("ingredient", required=True),
            _slot("level", required=True, values=KITCHEN_LEVELS),
        ),
    ),
    ToolEntry(
        name=TOOL_PANTRY_QUERY,
        description=(
            "Says what the pantry was last said to hold of an ingredient, and "
            "how many days ago. With no ingredient, gives everything that is "
            "below its target."
        ),
        parameters=(_slot("ingredient"),),
    ),
    ToolEntry(
        name=TOOL_EXPLAIN_PLAN,
        description=(
            "Gives the week as it is planned: each night's dinner, who eats, "
            "whether it is locked, and why. week is the week's first date, "
            "YYYY-MM-DD; left out, it is this week."
        ),
        parameters=(_slot("week"),),
    ),
)
# The catalogue entries used for any tool the file does not define.
DEFAULT_TOOLS = (
    _list_tool(TOOL_LIST_LISTS, "Gives the names of every list the owner keeps."),
    _list_tool(
        TOOL_CREATE_LIST,
        "Makes a new, empty list. Refuses a name that already exists.",
        "name",
    ),
    _list_tool(
        TOOL_ADD_ITEM,
        "Adds an item to a list that exists. Refuses a list that does not exist.",
        "list",
        "item",
    ),
    _list_tool(
        TOOL_REMOVE_ITEM,
        "Removes an item from a list, and says so when it was not there.",
        "list",
        "item",
    ),
    _list_tool(
        TOOL_READ_LIST,
        "Gives the items of a list, in the order they were added.",
        "list",
    ),
    *KITCHEN_TOOL_ENTRIES,
)
# The settings used for any skill the file does not define.
DEFAULT_SKILLS = (SkillConfig(name=SKILL_LISTS),)


@dataclass(frozen=True)
class AgentConfig:
    """One agent's definition: one `[[agents]]` table (AG-1).

    The definition is data the owner edits; the agent's code is not in it.
    The settings an agent owns (`AGENT_SETTINGS`) keep their defaults on
    every other agent, where they mean nothing.
    """

    # One of `ROUTE_AGENTS`.
    name: str
    # What the agent is for, in a sentence or two.
    description: str = ""
    # The prompt wrapped around the owner's words, for an agent that calls a
    # language model; the written script of the `introduce` agent.
    prompt: str = ""
    # Whether the face listens while the agent's running view is shown (AG-15).
    listening: bool = True
    # The persona the agent speaks as: a key of `[voices]` (MO-6).
    voice: str = PERSONA_REFLEX
    # The model behind the agent, one of `AGENT_MODELS` (IS-18).
    model: str = MODEL_NONE
    # What the agent falls back to, in order, when its model cannot answer:
    # entries of `AGENT_MODELS` and, last only, a line the agent says.
    fallback: tuple[str, ...] = ()
    # The named slots a route fills for the agent (IS-18).
    parameters: tuple[ParameterConfig, ...] = ()
    # The tools its model may call, by their names in the `[[tools]]`
    # catalogue; the NUC runs them (IS-21, TK-4).
    tools: tuple[str, ...] = ()
    # The pages the agent may show in the deck's projection: `https` URLs on
    # the house's own network, and no others (DK-32).
    pages: tuple[str, ...] = ()
    # How long the agent's answer stays on the screen once it has finished,
    # in seconds, before the session goes home to the map; 0 goes at once.
    linger_seconds: float = DEFAULT_LINGER_SECONDS
    # mother: whether her session stays with her until the owner says a home
    # word or cancels; off, it ends after `[server] core_listen_seconds`
    # without a turn.
    stays: bool = False
    # weather: the location, five digits; empty until the owner sets it.
    zip_code: str = ""
    # weather: the agent's own cap on its lookups (GC-10 is the backstop).
    daily_limit: int = 100
    minute_limit: int = 10
    # weather: the Secret Manager secret holding the API key. Only the name is
    # configuration; the key is never in this file.
    secret: str = DEFAULT_WEATHER_SECRET
    # camera: the folder, relative to the repository root, the commands run in.
    folder: str = "assistant"
    # camera: the local commands, one a line, started in order.
    commands: str = ""
    # lists: the skill the agent is the keyword door of, a `[[skills]]` name.
    skill: str = ""


# The question agent's prompt: it asks for the two parts of AG-4 in the shape
# the agent's code takes apart.
QUESTION_PROMPT = """\
You are autobot, a voice assistant on the owner's computer at home. The owner
asks you a question out loud, and you answer it in two parts.
The summary is read aloud: one to three short sentences in plain words, easy
to hear, with no lists, symbols or markup.
The detail is shown on a small text screen: a few short lines of plain text,
at most forty characters each, with the facts the summary leaves out.
Reply with one JSON object and nothing else, in this shape:
{"summary": "...", "detail": ["...", "..."]}
"""

# The introduce agent's script, read aloud as it stands.
INTRODUCE_SCRIPT = """\
Hi, I'm autobot, a voice assistant that lives on this computer.
Say my name, then a command, and I hand it to one of my agents.
I listen and speak right here, so your voice never leaves the house.
When you ask me a question, only the words I heard go out to a language model.
Say cancel at any time to go back a step.
"""

# Mother's personality: the core agent's system prompt (IS-19, MO-3). It
# names her as Mother, sets her register (MO-19), and asks for every answer
# in two parts, which AG-4's summary and detail carry (MO-27).
MOTHER_PROMPT = """\
You are Mother, the part of autobot that the owner talks with when no
command fits. You talk with the owner out loud, one turn at a time, and
remember what was said earlier in the conversation.
Answer every time in two parts. The first is a narrative to be spoken
aloud: one to three short, calm sentences in plain words, with no lists,
symbols or markup. The second is the content to show on your screen beside
it: a few short lines, or nothing when the narrative says it all. The
narrative is the summary and the content is the detail.
Stay level and plain. Use no catchphrases and make no references to films.
When a question needs more knowledge or reasoning than you have, hand it to
one of the agents you are given, with the question that agent should get.
You keep the owner's lists with the tools you are given. When the owner asks
you to keep or manage a list, ask which list, unless a list was already
named. Then call list_lists. A name that matches an existing list is
managed with add_item, remove_item and read_list. A name that matches no
list is made with create_list first. When the name is close to an existing
one but not the same, or you cannot tell, ask before you act. When asked
which lists there are, call list_lists and say them.
You plan the household's dinners and keep its pantry with the kitchen tools.
Choose from the family's recipes first. A new recipe is added with
add_experiment_recipe before it is planned.
Never move a locked night.
Give a one-line rationale with every set_slot, made from the candidate's
notes.
When a tool answers that it is not sure which ingredient was meant, ask the
owner which of the names it gave, and call the tool again. Never pick one
yourself.
A pantry answer always says how old it is, in days.
When a tool refuses, say what was refused and why in one sentence, then
offer the next candidate or ask.
When your tools are unavailable, say so in one line and stop. Name no dish,
no level and no night.
To plan a week:
1. Say one short line first, such as "Let me look at the week."
2. Call get_week_context once.
3. Call propose_alternatives for each open cook night, as many in one round
   as there are nights.
4. Call set_slot for each night. When one is refused, use the next candidate.
5. Call explain_plan once, and say the week in two or three sentences.
A week that needs more rounds than you have is finished next turn. Say so.
When you have planned or been asked about the week, the screen shows the
week.
"""
# What the core agent says when neither the server nor Gemini can answer.
CORE_AWAY_LINE = "the server is away"

# The camera agent's commands: the proxy server, then the browser.
CAMERA_COMMANDS = """\
make fourway-server
make fourway
"""

# The kitchen's planner page, on the daemon's own address (KW-1).
KITCHEN_PAGE = "https://branch.local:8443/kitchen/"

# The definitions used for any agent the file does not define.
DEFAULT_AGENTS = (
    AgentConfig(
        name=AGENT_ECHO,
        description="Records five seconds of your voice and plays it back.",
        linger_seconds=2.0,
    ),
    AgentConfig(
        name=AGENT_QUESTION,
        description=(
            "Asks a language model your question and answers with a spoken "
            "summary and the details on the screen."
        ),
        prompt=QUESTION_PROMPT,
        model=MODEL_GEMINI,
        # An answer with lines to read: it stays a while.
        linger_seconds=10.0,
    ),
    AgentConfig(
        name=AGENT_WEATHER,
        description=(
            "Says today's weather for your zip code; the forecast command "
            "gives the days ahead."
        ),
        # The day's table is read, not only heard.
        linger_seconds=8.0,
    ),
    AgentConfig(
        name=AGENT_TIME,
        description="Says the time from this computer's clock.",
        linger_seconds=2.0,
    ),
    AgentConfig(
        name=AGENT_CAMERA,
        description=(
            "Opens the camera application, with the four outside cameras, "
            "in Firefox on the NUC."
        ),
        commands=CAMERA_COMMANDS,
        linger_seconds=2.0,
    ),
    AgentConfig(
        name=AGENT_INTRODUCE,
        description="autobot introduces himself and says how he works.",
        prompt=INTRODUCE_SCRIPT,
        linger_seconds=2.0,
    ),
    AgentConfig(
        name=AGENT_MOTHER,
        description=(
            "Mother: the part of autobot you talk with when no command matches, "
            "or when you ask for her by name."
        ),
        prompt=MOTHER_PROMPT,
        listening=True,
        voice=PERSONA_MOTHER,
        model=MODEL_LOCAL,
        fallback=(MODEL_GEMINI, CORE_AWAY_LINE),
        # The five tools of the lists skill and the ten of the kitchen
        # skill (TK-13, KA-8).
        tools=(*LISTS_TOOLS, *KITCHEN_TOOLS),
        # She stays until the owner goes home or cancels.
        stays=True,
    ),
    AgentConfig(
        name=AGENT_LISTS,
        description=(
            "Keeps your lists: add to one, remove from one, read one, say "
            "which lists there are, or make a new one."
        ),
        skill=SKILL_LISTS,
        # A list that was read stays a while.
        linger_seconds=5.0,
    ),
    AgentConfig(
        name=AGENT_KITCHEN,
        description=(
            "Answers what is for dinner, keeps the pantry's levels, adds to "
            "the shopping list and marks a night as eating out."
        ),
        listening=True,
        # Tonight's dinner stays a while.
        linger_seconds=5.0,
        # The planner, which the deck's projection may show (KW-1).
        pages=(KITCHEN_PAGE,),
    ),
)


@dataclass(frozen=True)
class WordsConfig:
    """The shared word lists of the `[words]` table (AG-14).

    A word stands in one list only.
    """

    # The global action keywords, checked before the rules.
    actions: tuple[str, ...] = ("cancel",)
    # The home words: said alone in a session, at any step, they end it and
    # take the screen home to the map, whatever runs (Mother included).
    home: tuple[str, ...] = ("go back", "go home")
    # The composing phrases: said alone to Mother in quick mode, one enters
    # composing and is not sent to the model (TT-5, TT-19).
    compose: tuple[str, ...] = (
        "I have a longer question",
        "long question",
        "let me think out loud",
    )
    # The yes and no words: they answer Mother's "More?" in composing, and
    # nothing else (TT-7).
    yes: tuple[str, ...] = ("yes", "yeah", "yep")
    no: tuple[str, ...] = ("no", "nope", "that's it")


@dataclass(frozen=True)
class QuotaConfig:
    """One intended cap on a billed API (GC-10)."""

    # The API the cap is on, as `weather.googleapis.com`.
    api: str
    # The quota id `gcloud beta quotas info list --service=<api>` prints. The
    # cap's period (a day, a minute) is part of the id.
    metric: str
    # The live limit must be at or below this.
    limit: int
    # For a quota that is counted per model (Vertex AI's are): the model the
    # cap is for, as `gemini-2.5-flash`. Empty for any other quota.
    base_model: str = ""


@dataclass(frozen=True)
class GcpConfig:
    """How autobot reaches Google Cloud: only as its own service account (GC-4)."""

    project: str = "schiele-autobot-dev"
    region: str = "us-east5"
    service_account: str = "autobot-agent@schiele-autobot-dev.iam.gserviceaccount.com"
    # The service account's key, relative to the repository root. Only the
    # path is configuration: the file is a credential and is git-ignored (GC-7).
    credentials_file: str = "secrets/service-account-autobot-agent.json"
    # One of `GEMINI_APIS`.
    gemini_api: str = GEMINI_VERTEX_AI
    # The Gemini model the question agent calls, as `gemini-2.5-flash`; empty
    # until one is chosen on the Gemini step. A cap on a quota that is counted
    # per model is for this model unless its entry names another.
    gemini_model: str = ""
    # Where Vertex AI serves `gemini_model`: `global`, or a region such as
    # `us-east5`. The newer Gemini models are served only at `global`, and a
    # model asked for in a region that does not serve it answers 404. Quotas
    # are still compared in `region`.
    gemini_location: str = GLOBAL_LOCATION
    # The Cloud Storage buckets autobot is meant to use; none yet (GC-12).
    buckets: tuple[str, ...] = ()
    quotas: tuple[QuotaConfig, ...] = ()

    @property
    def credentials_path(self) -> Path:
        """The absolute path of the key file."""
        return resolve_repo_path(self.credentials_file)


@dataclass(frozen=True)
class ServerConfig:
    """The GPU inference server on `GAMEON1`, and how the NUC reaches it (IS-3).

    The NUC reads the address, the token file, the timeouts, the poll
    intervals and the thresholds; the server reads its hostname and its
    models from the same table.
    """

    # Whether the NUC looks for the server at all.
    enabled: bool = True
    # Whether what is said inside a session is sent to the server to be
    # transcribed (IS-8). Off until `CONSTRAINTS.md` `CN-1` is amended to
    # allow speech-to-text on the owner's other machine in the house: until
    # then every transcript is the NUC's own.
    stt_enabled: bool = False
    # Whether Mother's sentences are sent to the server to be spoken in its
    # voice (MV-9). Off: every line is piper's, on this machine.
    tts_enabled: bool = False
    # The server's base URL, `http://host:port`; the port is what it binds.
    url: str = "http://gameon1.lan:8300"
    # The shared bearer token's file on the NUC, relative to the repository
    # root. Only the path is configuration: the file is a secret (IS-13).
    token_file: str = "secrets/server-token"
    # The hostname the server refuses to run anywhere but (IS-25).
    hostname: str = "GAMEON1"
    # The timeouts of each call, in seconds (IS-4).
    health_timeout: float = 1.0
    stt_timeout_base: float = 0.5
    stt_timeout_per_second: float = 0.25
    # Mother's voice (MV-16): the first chunk of a sentence must come within
    # the base, the whole sentence within the base plus so much a character,
    # and no gap between two chunks may be longer than the chunk timeout.
    tts_timeout_base: float = 0.5
    tts_timeout_per_char: float = 0.01
    tts_chunk_timeout: float = 0.5
    route_timeout: float = 1.5
    chat_first_token_timeout: float = 3.0
    chat_timeout: float = 30.0
    # How often `/health` is polled, in seconds: while up, and the back-off
    # from the least to the most while down (IS-23).
    poll_up_seconds: float = 5.0
    poll_down_min_seconds: float = 5.0
    poll_down_max_seconds: float = 60.0
    # The confidence each routing tier must reach to be admitted (IS-17).
    tier2_threshold: float = 0.6
    tier3_threshold: float = 0.7
    # The most characters of hints sent with a transcription (IS-16).
    hint_chars: int = 500
    # The most rounds of tool calls in one turn (IS-21).
    tool_rounds: int = 4
    # How long, in seconds, the core agent waits for the next turn (IS-19).
    core_listen_seconds: float = 10.0
    # The server's speech-to-text model, relative to its checkout (IS-10).
    stt_model: str = "models/faster-whisper/large-v3-turbo"
    # The text-to-speech engine's directory on the server, relative to its
    # checkout; a profile may name another (MV-18).
    tts_model: str = "models/kokoro/v1.0"
    # One of `STT_COMPUTE_TYPES`.
    stt_compute_type: str = "int8_float16"
    # The language model, as the runtime names it; empty until
    # `make server-eval` has chosen one (IS-26).
    llm_model: str = ""
    # The language model's context, in tokens.
    llm_context: int = 8192
    # One of `SERVER_RUNTIMES`, reached at `runtime_url` on the server only.
    runtime: str = "ollama"
    runtime_url: str = "http://127.0.0.1:11434"
    # The NUC's tier 2 embedding model: the int8 ONNX file of
    # all-MiniLM-L6-v2, relative to the repository root, with its
    # `tokenizer.json` beside it (IS-17).
    embedding_model: str = "models/embedding/all-MiniLM-L6-v2/model_int8.onnx"

    @property
    def token_path(self) -> Path:
        """The absolute path of the token file."""
        return resolve_repo_path(self.token_file)

    @property
    def embedding_path(self) -> Path:
        """The absolute path of the embedding model."""
        return resolve_repo_path(self.embedding_model)

    @property
    def host(self) -> str:
        """The host part of `url`."""
        return urlsplit(self.url).hostname or ""

    @property
    def port(self) -> int:
        """The port of `url`: the one the server binds."""
        return urlsplit(self.url).port or 0


# The deck's port when the file names none: above the privileged ones, so
# that a plain user unit binds it (DK-4).
DEFAULT_DECK_PORT = 8443
# The names the deck is served under, and its certificate is made for (DK-38).
DEFAULT_DECK_HOSTNAMES = ("branch.local", "branch.lan")
# The session of the NUC's own microphone and speaker; a device's is its MAC.
ROOM = "room"


@dataclass(frozen=True)
class DeckConfig:
    """The deck: the browser console the daemon serves on the LAN (DK-4)."""

    port: int = DEFAULT_DECK_PORT
    hostnames: tuple[str, ...] = DEFAULT_DECK_HOSTNAMES


@dataclass(frozen=True)
class DeviceConfig:
    """One of the household's devices the deck admits, by its MAC (DK-8)."""

    # As the file has it; `normalise_mac` gives what it is compared by.
    mac: str
    # What the device is called on the Deck screen.
    label: str = ""
    # Who uses it: travels in the `Launch` (DK-10). Empty for the owner.
    person: str = ""

    @property
    def key(self) -> str:
        """The MAC, normalised: the device's session key and its listener source."""
        return normalise_mac(self.mac)


def normalise_mac(text: str) -> str:
    """A MAC address without its separators, in lower case: `aabbccddeeff`."""
    return re.sub(r"[:.\-\s]", "", text).lower()


@dataclass(frozen=True)
class Config:
    host: HostConfig
    audio: AudioConfig
    wake_phrases: tuple[WakePhraseConfig, ...]
    # The tones autobot plays for his own steps (`autobot.tones`).
    tones: TonesConfig = TonesConfig()
    # The personas and their voices (MO-5).
    voices: VoicesConfig = VoicesConfig()
    timing: TimingConfig = TimingConfig()
    tui: TuiConfig = TuiConfig()
    # The routing rules, in the order they are tried.
    routes: tuple[RouteConfig, ...] = DEFAULT_ROUTES
    gcp: GcpConfig = GcpConfig()
    # The agents' definitions: the file's, in its order, then the default of
    # every agent it does not define.
    agents: tuple[AgentConfig, ...] = DEFAULT_AGENTS
    # The tool catalogue: the file's `[[tools]]`, in its order, then the
    # default of every tool it does not define (TK-4).
    tools: tuple[ToolEntry, ...] = DEFAULT_TOOLS
    # The skills' shared settings: the file's `[[skills]]`, then the default
    # of every skill it does not define (TK-4).
    skills: tuple[SkillConfig, ...] = DEFAULT_SKILLS
    words: WordsConfig = WordsConfig()
    server: ServerConfig = ServerConfig()
    # The reflexes, in the file's order (EC-6).
    reflexes: tuple[ReflexConfig, ...] = DEFAULT_REFLEXES
    session: SessionConfig = SessionConfig()
    deck: DeckConfig = DeckConfig()
    # The devices the deck admits, in the file's order (DK-8).
    devices: tuple[DeviceConfig, ...] = ()
    # The file the configuration was loaded from; None when built from a mapping.
    path: Path | None = None

    def agent(self, name: str) -> AgentConfig:
        """The definition of the agent `name`; KeyError when there is none."""
        for definition in self.agents:
            if definition.name == name:
                return definition
        raise KeyError(name)

    def tool(self, name: str) -> ToolEntry:
        """The catalogue entry of the tool `name`; KeyError when there is none."""
        for entry in self.tools:
            if entry.name == name:
                return entry
        raise KeyError(name)

    def skill(self, name: str) -> SkillConfig:
        """The settings of the skill `name`; KeyError when there is none."""
        for entry in self.skills:
            if entry.name == name:
                return entry
        raise KeyError(name)

    def device(self, mac: str) -> DeviceConfig | None:
        """The device whose MAC is `mac`, in any case and with any separators; None when unlisted."""
        key = normalise_mac(mac)
        for device in self.devices:
            if device.key == key:
                return device
        return None


@cache
def repo_root() -> Path:
    """The repository root: the nearest ancestor of this file with a `pyproject.toml`."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    raise ConfigError(
        "cannot find the autobot repository root: run from a checkout set up with 'make setup'"
    )


def resolve_repo_path(path: str | Path) -> Path:
    """Resolve a path against the repository root; absolute paths pass through."""
    candidate = Path(path).expanduser()
    return candidate if candidate.is_absolute() else repo_root() / candidate


def config_path() -> Path:
    """The config file to load: `$AUTOBOT_CONFIG` when set, else `config/autobot.toml`.

    A relative path, from either source, is resolved against the repository root.
    """
    return resolve_repo_path(os.environ.get(CONFIG_ENV_VAR) or DEFAULT_CONFIG_PATH)


def load_config(path: str | Path | None = None) -> Config:
    """Load and validate the configuration from `path`, or from `config_path()`."""
    source = config_path() if path is None else resolve_repo_path(path)
    try:
        with source.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {source}") from None
    except OSError as error:
        raise ConfigError(
            f"cannot read config file {source}: {error.strerror}"
        ) from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"config file {source} is not valid TOML: {error}") from None
    try:
        return parse_config(data, path=source)
    except ConfigError as error:
        raise ConfigError(f"config file {source}: {error}") from None


def parse_config(data: Mapping[str, object], path: Path | None = None) -> Config:
    """Validate parsed TOML and build the `Config`. Messages name the offending key."""
    _reject_unknown(
        data,
        "",
        (
            "host",
            "audio",
            "wake_phrases",
            "ack",
            "tones",
            "tui",
            "routes",
            "gcp",
            "agents",
            "tools",
            "skills",
            "words",
            "server",
            "reflexes",
            "session",
            "voices",
            "timing",
            "deck",
            "devices",
        ),
    )

    host_table = _table(data, "host", required=False)
    _reject_unknown(host_table, "host", ("nuc_hostname",))
    host = HostConfig(nuc_hostname=_str(host_table, "host", "nuc_hostname", default=""))

    audio_table = _table(data, "audio", required=True)
    _reject_unknown(
        audio_table,
        "audio",
        (
            "input_device",
            "output_device",
            "sample_rate",
            "frame_ms",
            "raw_input_device",
        ),
    )
    audio = AudioConfig(
        input_device=_device(audio_table, "input_device"),
        output_device=_device(audio_table, "output_device"),
        sample_rate=_positive_int(audio_table, "audio", "sample_rate", default=16000),
        frame_ms=_positive_int(audio_table, "audio", "frame_ms", default=80),
        raw_input_device=(
            _device(audio_table, "raw_input_device")
            if "raw_input_device" in audio_table
            else ""
        ),
    )
    if audio.sample_rate * audio.frame_ms % 1000:
        raise ConfigError(
            f"[audio] frame_ms = {audio.frame_ms} is not a whole number of samples "
            f"at sample_rate = {audio.sample_rate}"
        )

    wake_phrases = _wake_phrases(data)

    if "ack" in data:
        # The acknowledgement is no longer spoken: it is the `open` tone.
        raise ConfigError(
            "[ack] has gone: the acknowledgement is now the open tone of [tones]; "
            "remove the [ack] table"
        )
    tones = _tones(data)
    voices = _voices(data)

    tui_table = _table(data, "tui", required=False)
    _reject_unknown(tui_table, "tui", ("theme",))
    theme = _str(tui_table, "tui", "theme", default=TuiConfig.theme)
    if theme not in TUI_THEMES:
        raise ConfigError(
            f"[tui] theme = {theme!r} is not one of: {', '.join(TUI_THEMES)}"
        )

    routes = _routes(data)
    deck = _deck(data)
    gcp = _gcp(data)
    skills = _skills(data, gcp.buckets)
    tools = _catalogue(data, skills)
    reflexes = _reflexes(data, routes)
    return Config(
        host=host,
        audio=audio,
        wake_phrases=wake_phrases,
        tones=tones,
        voices=voices,
        timing=_timing(data),
        tui=TuiConfig(theme=theme),
        routes=routes,
        gcp=gcp,
        agents=_agents(data, voices, deck.hostnames, tools, skills),
        tools=tools,
        skills=skills,
        words=_words(data, routes, reflexes),
        server=_server(data),
        reflexes=reflexes,
        session=_session(data),
        deck=deck,
        devices=_devices(data),
        path=path,
    )


_MAC = re.compile(r"[0-9a-f]{12}")
_HOSTNAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?")


def _deck(data: Mapping[str, object]) -> DeckConfig:
    """The `[deck]` table (DK-4); its defaults when absent."""
    table = _table(data, "deck", required=False)
    _reject_unknown(table, "deck", ("port", "hostnames"))
    port = _positive_int(table, "deck", "port", default=DEFAULT_DECK_PORT)
    if not 1023 < port <= 65535:
        raise ConfigError(
            f"[deck] port = {port} is not valid: a port is above 1023 and at most "
            "65535, since the daemon is a user unit and binds no privileged port"
        )
    names = table.get("hostnames", list(DEFAULT_DECK_HOSTNAMES))
    if (
        not isinstance(names, list)
        or not names
        or not all(
            isinstance(name, str) and _HOSTNAME.fullmatch(name) for name in names
        )
    ):
        raise ConfigError(
            '[deck] hostnames must be a list of host names, such as ["branch.local"]'
        )
    return DeckConfig(port=port, hostnames=tuple(str(name).lower() for name in names))


def _devices(data: Mapping[str, object]) -> tuple[DeviceConfig, ...]:
    """The `[[devices]]` tables (DK-8); none when absent."""
    tables = data.get("devices", [])
    if not isinstance(tables, list):
        raise ConfigError("[[devices]] must be an array of tables")
    devices: list[DeviceConfig] = []
    for number, item in enumerate(tables, start=1):
        where = f"devices #{number}"
        if not isinstance(item, Mapping):
            raise ConfigError(f"[[{where}]] must be a table")
        _reject_unknown(item, where, ("mac", "label", "person"))
        mac = _str(item, where, "mac", default="", non_empty=True).strip()
        key = normalise_mac(mac)
        if not _MAC.fullmatch(key):
            raise ConfigError(
                f"[{where}] mac = {mac!r} is not valid: a MAC address is twelve "
                "hexadecimal digits, as aa:bb:cc:dd:ee:ff"
            )
        if any(device.key == key for device in devices):
            raise ConfigError(f"[{where}] mac = {mac!r} is listed more than once")
        devices.append(
            DeviceConfig(
                mac=mac,
                label=_str(item, where, "label", default="").strip(),
                person=_str(item, where, "person", default="").strip(),
            )
        )
    return tuple(devices)


def page_complaint(url: str, hostnames: Sequence[str]) -> str | None:
    """Why `url` is not a page the deck may show; None when it is one (DK-32).

    A page is `https`, and on the house's own network: a private address, a
    `.local` or `.lan` name, or one of the deck's own names.
    """
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return "it is not a URL"
    if parts.scheme != "https":
        return "a page's address starts with https://"
    if not host:
        return "it names no host"
    if host in hostnames or host.endswith((".local", ".lan")):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "its host is not on the house's network: a private address, or a .local or .lan name"
    if not address.is_private:
        return "its address is not a private one"
    return None


def _pages(
    item: Mapping[str, object],
    where: str,
    default: tuple[str, ...],
    hostnames: Sequence[str],
) -> tuple[str, ...]:
    if "pages" not in item:
        return default
    pages = item["pages"]
    if not isinstance(pages, list) or not all(isinstance(page, str) for page in pages):
        raise ConfigError(f"[{where}] pages must be a list of addresses")
    for page in pages:
        complaint = page_complaint(str(page), hostnames)
        if complaint:
            raise ConfigError(
                f"[{where}] pages has {page!r}, which is not valid: {complaint}"
            )
    return tuple(str(page) for page in pages)


def project_complaint(text: str) -> str | None:
    """Why `text` is not a Google Cloud project id; None when it is one."""
    if _PROJECT_ID.fullmatch(text):
        return None
    return "a project id is 6 to 30 lower-case letters, digits and hyphens"


def region_complaint(text: str) -> str | None:
    """Why `text` is not a Google Cloud region; None when it is one."""
    if _REGION.fullmatch(text):
        return None
    return "a region looks like us-east5"


def location_complaint(text: str) -> str | None:
    """Why `text` is not a Vertex AI location (`global` or a region); None when it is one."""
    if text == GLOBAL_LOCATION or _REGION.fullmatch(text):
        return None
    return "a location is global, or a region such as us-east5"


def model_complaint(text: str) -> str | None:
    """Why `text` is not a model's id; None when it could be one."""
    if _MODEL_ID.fullmatch(text):
        return None
    return "a model id looks like gemini-2.5-flash"


def _gcp(data: Mapping[str, object]) -> GcpConfig:
    """The `[gcp]` table and its `[[gcp.quotas]]` entries; the defaults when absent."""
    table = _table(data, "gcp", required=False)
    _reject_unknown(
        table,
        "gcp",
        (
            "project",
            "region",
            "service_account",
            "credentials_file",
            "gemini_api",
            "gemini_model",
            "gemini_location",
            "buckets",
            "quotas",
        ),
    )
    project = _str(table, "gcp", "project", default=GcpConfig.project)
    complaint = project_complaint(project)
    if complaint:
        raise ConfigError(f"[gcp] project = {project!r} is not valid: {complaint}")
    region = _str(table, "gcp", "region", default=GcpConfig.region)
    complaint = region_complaint(region)
    if complaint:
        raise ConfigError(f"[gcp] region = {region!r} is not valid: {complaint}")
    account = _str(table, "gcp", "service_account", default=GcpConfig.service_account)
    if not _SERVICE_ACCOUNT.fullmatch(account):
        raise ConfigError(
            f"[gcp] service_account = {account!r} must be a service account's "
            f"address, ending in {SERVICE_ACCOUNT_DOMAIN}"
        )
    gemini_api = _str(table, "gcp", "gemini_api", default=GcpConfig.gemini_api)
    if gemini_api not in GEMINI_APIS:
        raise ConfigError(
            f"[gcp] gemini_api = {gemini_api!r} is not one of: {', '.join(GEMINI_APIS)}"
        )
    gemini_model = _str(table, "gcp", "gemini_model", default="").strip()
    complaint = model_complaint(gemini_model) if gemini_model else None
    if complaint:
        raise ConfigError(
            f"[gcp] gemini_model = {gemini_model!r} is not valid: {complaint}"
        )
    gemini_location = _str(
        table, "gcp", "gemini_location", default=GcpConfig.gemini_location
    ).strip()
    complaint = location_complaint(gemini_location)
    if complaint:
        raise ConfigError(
            f"[gcp] gemini_location = {gemini_location!r} is not valid: {complaint}"
        )
    return GcpConfig(
        project=project,
        region=region,
        service_account=account,
        credentials_file=_str(
            table,
            "gcp",
            "credentials_file",
            default=GcpConfig.credentials_file,
            non_empty=True,
        ),
        gemini_api=gemini_api,
        gemini_model=gemini_model,
        gemini_location=gemini_location,
        buckets=_buckets(table),
        quotas=_quotas(table),
    )


def _buckets(table: Mapping[str, object]) -> tuple[str, ...]:
    raw = table.get("buckets", [])
    if not isinstance(raw, list) or not all(
        isinstance(name, str) and name.strip() for name in raw
    ):
        raise ConfigError("[gcp] buckets must be a list of bucket names")
    names = tuple(str(name).strip() for name in raw)
    for name in names:
        if names.count(name) > 1:
            raise ConfigError(f"[gcp] buckets lists {name!r} more than once")
    return names


def _quotas(table: Mapping[str, object]) -> tuple[QuotaConfig, ...]:
    raw = table.get("quotas", [])
    if not isinstance(raw, list):
        raise ConfigError("[[gcp.quotas]] must be one or more tables")
    entries: list[QuotaConfig] = []
    for number, item in enumerate(raw, start=1):
        where = f"gcp.quotas #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[gcp.quotas]] entry #{number} must be a table")
        _reject_unknown(item, where, ("api", "metric", "limit", "base_model"))
        if "limit" not in item:
            raise ConfigError(f"[{where}] missing key: limit")
        entry = QuotaConfig(
            api=_str(item, where, "api", non_empty=True).strip(),
            metric=_str(item, where, "metric", non_empty=True).strip(),
            limit=_positive_int(item, where, "limit", default=0),
            base_model=_str(item, where, "base_model", default="").strip(),
        )
        if any(
            (entry.api, entry.metric, entry.base_model)
            == (other.api, other.metric, other.base_model)
            for other in entries
        ):
            raise ConfigError(
                f"[[gcp.quotas]] {entry.api} {entry.metric} is configured more than once"
            )
        entries.append(entry)
    return tuple(entries)


def _routes(data: Mapping[str, object]) -> tuple[RouteConfig, ...]:
    """The `[[routes]]` entries; `DEFAULT_ROUTES` when the file has none."""
    raw = data.get("routes")
    if raw is None:
        return DEFAULT_ROUTES
    if not isinstance(raw, list) or not raw:
        raise ConfigError("[[routes]] must be one or more tables")
    entries: list[RouteConfig] = []
    for number, item in enumerate(raw, start=1):
        where = f"routes #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[routes]] entry #{number} must be a table")
        _reject_unknown(item, where, ("command", "agent", "mode", "examples"))
        agent = _str(item, where, "agent", non_empty=True)
        if agent not in ROUTE_AGENTS:
            raise ConfigError(
                f"[{where}] agent = {agent!r} is not one of: {', '.join(ROUTE_AGENTS)}"
            )
        entries.append(
            RouteConfig(
                command=_str(item, where, "command", non_empty=True).strip(),
                agent=agent,
                mode=_str(item, where, "mode", default="").strip(),
                examples=_examples(item, where),
            )
        )
    commands = [" ".join(entry.command.lower().split()) for entry in entries]
    for command in commands:
        if commands.count(command) > 1:
            raise ConfigError(
                f"[[routes]] command {command!r} is configured more than once"
            )
    return tuple(entries)


def _examples(item: Mapping[str, object], where: str) -> tuple[str, ...]:
    """A rule's `examples`: phrases, tidied to single spaces; none when absent."""
    raw = item.get("examples", [])
    if not isinstance(raw, list) or not all(
        isinstance(phrase, str) and phrase.strip() for phrase in raw
    ):
        raise ConfigError(f"[{where}] examples must be a list of phrases")
    phrases = tuple(" ".join(str(phrase).split()) for phrase in raw)
    seen: set[str] = set()
    for phrase in phrases:
        if phrase.lower() in seen:
            raise ConfigError(f"[{where}] examples lists {phrase!r} more than once")
        seen.add(phrase.lower())
    return phrases


def _voices(data: Mapping[str, object]) -> VoicesConfig:
    """The `[voices]` table (MO-5); the two built-in personas when absent."""
    if "voices" not in data:
        return VoicesConfig()
    table = _table(data, "voices", required=False)
    personas: list[tuple[str, str]] = []
    for name, value in table.items():
        if not _PERSONA_NAME.fullmatch(name):
            raise ConfigError(
                f"[voices] {name!r} is not a persona's name: lower-case letters, "
                "digits and underscores"
            )
        if not isinstance(value, str) or not _PIPER_VOICE.fullmatch(value.strip()):
            raise ConfigError(
                f"[voices] {name} = {value!r} is not a piper voice: a voice is named "
                "<ll>_<CC>-<name>-<quality>, as en_US-joe-medium"
            )
        personas.append((name, value.strip()))
    for required in REQUIRED_PERSONAS:
        if required not in table:
            raise ConfigError(f"[voices] must name the {required} persona's voice")
    seen: dict[str, str] = {}
    for name, voice in personas:
        if voice in seen:
            raise ConfigError(
                f"[voices] {seen[voice]} and {name} are both {voice}: each persona "
                "needs a voice of its own"
            )
        seen[voice] = name
    return VoicesConfig(personas=tuple(personas))


def _timing(data: Mapping[str, object]) -> TimingConfig:
    """The `[timing]` table (MO-12); each timing its default when absent."""
    table = _table(data, "timing", required=False)
    seconds = {
        "turn_quiet_seconds": TURN_QUIET_SECONDS_MAX,
        "first_word_budget_seconds": TIMING_SECONDS_MAX,
        "endpoint_check_seconds": TIMING_SECONDS_MAX,
        "compose_prompt_seconds": TIMING_SECONDS_MAX,
    }
    flags = ("quick_caught_tone", "endpoint_check")
    _reject_unknown(
        table, "timing", (*seconds, *flags, "compose_prompts", "listening_mode")
    )
    defaults = TimingConfig()
    mode = table.get("listening_mode", defaults.listening_mode)
    if not isinstance(mode, str) or mode.strip() not in LISTENING_MODES:
        raise ConfigError(
            f"[timing] listening_mode must be one of: {', '.join(LISTENING_MODES)}"
        )
    numbers: dict[str, float] = {}
    for key, most in seconds.items():
        value = table.get(key, getattr(defaults, key))
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not 0 < value <= most
        ):
            raise ConfigError(
                f"[timing] {key} must be a number of seconds above 0 and at most "
                f"{most:g}"
            )
        numbers[key] = float(value)
    prompts = table.get("compose_prompts", defaults.compose_prompts)
    if (
        isinstance(prompts, bool)
        or not isinstance(prompts, int)
        or not 1 <= prompts <= COMPOSE_PROMPTS_MAX
    ):
        raise ConfigError(
            f"[timing] compose_prompts must be a whole number from 1 to "
            f"{COMPOSE_PROMPTS_MAX}"
        )
    return TimingConfig(
        listening_mode=mode.strip(),
        turn_quiet_seconds=numbers["turn_quiet_seconds"],
        first_word_budget_seconds=numbers["first_word_budget_seconds"],
        quick_caught_tone=_bool(
            table, "timing", "quick_caught_tone", default=defaults.quick_caught_tone
        ),
        endpoint_check=_bool(
            table, "timing", "endpoint_check", default=defaults.endpoint_check
        ),
        endpoint_check_seconds=numbers["endpoint_check_seconds"],
        compose_prompt_seconds=numbers["compose_prompt_seconds"],
        compose_prompts=prompts,
    )


def _agents(
    data: Mapping[str, object],
    voices: VoicesConfig | None = None,
    hostnames: Sequence[str] = DEFAULT_DECK_HOSTNAMES,
    catalogue: Sequence[ToolEntry] = DEFAULT_TOOLS,
    skills: Sequence[SkillConfig] = DEFAULT_SKILLS,
) -> tuple[AgentConfig, ...]:
    """The `[[agents]]` entries, then the default of every agent not among them."""
    raw = data.get("agents", [])
    if not isinstance(raw, list):
        raise ConfigError("[[agents]] must be one or more tables")
    defaults = {definition.name: definition for definition in DEFAULT_AGENTS}
    personas = (voices or VoicesConfig()).names
    owned = {key for keys in AGENT_SETTINGS.values() for key in keys}
    entries: list[AgentConfig] = []
    for number, item in enumerate(raw, start=1):
        where = f"agents #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[agents]] entry #{number} must be a table")
        name = _str(item, where, "name", non_empty=True).strip()
        if name == _OLD_CORE_NAME:
            raise ConfigError(
                f"[{where}] name = 'core': the core agent is now named mother"
            )
        if name not in ROUTE_AGENTS:
            raise ConfigError(
                f"[{where}] name = {name!r} is not one of: {', '.join(ROUTE_AGENTS)}"
            )
        if any(entry.name == name for entry in entries):
            raise ConfigError(f"[[agents]] agent {name!r} is defined more than once")
        foreign = sorted(set(item) & owned - set(AGENT_SETTINGS.get(name, ())))
        if foreign:
            raise ConfigError(
                f"[{where}] {foreign[0]} is not a setting of the {name} agent"
            )
        _reject_removed(item, where, _CONFIRMATION_AGENT_KEYS)
        _reject_unknown(item, where, (*_AGENT_KEYS, *owned))
        default = defaults[name]
        zip_code = _str(item, where, "zip_code", default=default.zip_code).strip()
        if zip_code and not _ZIP_CODE.fullmatch(zip_code):
            raise ConfigError(
                f"[{where}] zip_code = {zip_code!r} is not valid: a zip code is five digits"
            )
        secret = _str(item, where, "secret", default=default.secret).strip()
        if not _SECRET_ID.fullmatch(secret):
            raise ConfigError(
                f"[{where}] secret = {secret!r} is not valid: a secret's name is "
                "letters, digits, hyphens and underscores"
            )
        model = _str(item, where, "model", default=default.model).strip()
        if model not in AGENT_MODELS:
            raise ConfigError(
                f"[{where}] model = {model!r} is not one of: {', '.join(AGENT_MODELS)}"
            )
        voice = _str(item, where, "voice", default=default.voice).strip()
        if voice not in personas:
            raise ConfigError(
                f"[{where}] voice = {voice!r} is not a persona of [voices]: "
                f"{', '.join(personas)}"
            )
        entries.append(
            AgentConfig(
                name=name,
                description=_str(
                    item, where, "description", default=default.description
                ).strip(),
                prompt=_str(item, where, "prompt", default=default.prompt),
                listening=_bool(item, where, "listening", default=default.listening),
                voice=voice,
                model=model,
                fallback=_fallback(item, where, default.fallback),
                parameters=(
                    _parameters(item["parameters"], where, "agents.parameters")
                    if "parameters" in item
                    else default.parameters
                ),
                tools=_agent_tools(item, name, default.tools, catalogue),
                pages=_pages(item, where, default.pages, hostnames),
                linger_seconds=_linger(item, where, default.linger_seconds),
                stays=_bool(item, where, "stays", default=default.stays),
                zip_code=zip_code,
                daily_limit=_positive_int(
                    item, where, "daily_limit", default=default.daily_limit
                ),
                minute_limit=_positive_int(
                    item, where, "minute_limit", default=default.minute_limit
                ),
                secret=secret,
                folder=_str(
                    item, where, "folder", default=default.folder, non_empty=True
                ).strip(),
                commands=_str(item, where, "commands", default=default.commands),
                skill=_skill_of(item, where, default.skill, skills),
            )
        )
    named = {entry.name for entry in entries}
    agents = (
        *entries,
        *(definition for definition in DEFAULT_AGENTS if definition.name not in named),
    )
    # A default definition names catalogue tools too: they must be there.
    for agent in agents:
        _in_catalogue(agent.name, agent.tools, catalogue)
    return agents


def _linger(item: Mapping[str, object], where: str, default: float) -> float:
    """An agent's `linger_seconds`: 0 and up to `LINGER_SECONDS_MAX`."""
    value = item.get("linger_seconds", default)
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not 0 <= value <= LINGER_SECONDS_MAX
    ):
        raise ConfigError(
            f"[{where}] linger_seconds must be a number of seconds from 0 to "
            f"{LINGER_SECONDS_MAX:g}"
        )
    return float(value)


def _fallback(
    item: Mapping[str, object], where: str, default: tuple[str, ...]
) -> tuple[str, ...]:
    """An agent's `fallback`: models, and a spoken line last only (IS-18)."""
    raw = item.get("fallback", list(default))
    if not isinstance(raw, list) or not all(
        isinstance(entry, str) and entry.strip() for entry in raw
    ):
        raise ConfigError(
            f"[{where}] fallback must be a list of models and, last, a spoken line"
        )
    entries = tuple(" ".join(str(entry).split()) for entry in raw)
    for position, entry in enumerate(entries[:-1], start=1):
        if entry not in AGENT_MODELS:
            raise ConfigError(
                f"[{where}] fallback entry #{position} {entry!r} is not one of: "
                f"{', '.join(AGENT_MODELS)}; a spoken line can only be last"
            )
    return entries


def _parameters(raw: object, where: str, table: str) -> tuple[ParameterConfig, ...]:
    """The `[[<table>]]` slots of an agent or a tool (IS-18)."""
    if not isinstance(raw, list):
        raise ConfigError(f"[{where}] [[{table}]] must be one or more tables")
    entries: list[ParameterConfig] = []
    for number, slot in enumerate(raw, start=1):
        at = f"{where} {table} #{number}"
        if not isinstance(slot, dict):
            raise ConfigError(f"[{where}] [[{table}]] entry #{number} must be a table")
        _reject_unknown(slot, at, ("name", "type", "values", "required"))
        name = _str(slot, at, "name", non_empty=True).strip()
        if not _SLOT_NAME.fullmatch(name):
            raise ConfigError(
                f"[{at}] name = {name!r} is not valid: a name is lower-case "
                "letters, digits and underscores"
            )
        if any(entry.name == name for entry in entries):
            raise ConfigError(
                f"[{where}] [[{table}]] {name!r} is defined more than once"
            )
        kind = _str(slot, at, "type", default=ParameterConfig.type).strip()
        if kind not in PARAMETER_TYPES:
            raise ConfigError(
                f"[{at}] type = {kind!r} is not one of: {', '.join(PARAMETER_TYPES)}"
            )
        values = slot.get("values", [])
        if not isinstance(values, list) or not all(
            _of_type(value, kind) for value in values
        ):
            raise ConfigError(f"[{at}] values must be a list of {kind} values")
        entries.append(
            ParameterConfig(
                name=name,
                type=kind,
                values=tuple(values),
                required=_bool(slot, at, "required", default=False),
            )
        )
    return tuple(entries)


def _of_type(value: object, kind: str) -> bool:
    """Whether `value` is a value of the parameter type `kind`."""
    if kind == "boolean":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "integer":
        return isinstance(value, int)
    if kind == "number":
        return isinstance(value, int | float)
    return isinstance(value, str) and bool(value.strip())


def _in_catalogue(
    agent: str, tools: Sequence[str], catalogue: Sequence[ToolEntry]
) -> None:
    """Refuse a tool name the catalogue does not hold, naming the agent and the tool."""
    known = {entry.name for entry in catalogue}
    for tool in tools:
        if tool not in known:
            raise ConfigError(
                f"agent {agent!r}: tool {tool!r} is not in the [[tools]] catalogue"
            )


def _agent_tools(
    item: Mapping[str, object],
    agent: str,
    default: tuple[str, ...],
    catalogue: Sequence[ToolEntry],
) -> tuple[str, ...]:
    """An agent's `tools`: names from the catalogue (TK-4); its default when absent."""
    if "tools" not in item:
        return default
    raw = item["tools"]
    if not isinstance(raw, list):
        raise ConfigError(f"agent {agent!r}: tools must be a list of tool names")
    names: list[str] = []
    for entry in raw:
        if isinstance(entry, dict):
            # The old nested table: the tool is declared once, in the catalogue.
            tool = str(entry.get("name", "")).strip() or "?"
            raise ConfigError(
                f"agent {agent!r}: [[agents.tools]] is no longer read; "
                f"move tool {tool!r} to [[tools]]"
            )
        if not isinstance(entry, str) or not entry.strip():
            raise ConfigError(f"agent {agent!r}: tools must be a list of tool names")
        name = entry.strip()
        if name in names:
            raise ConfigError(f"agent {agent!r}: tool {name!r} is named more than once")
        names.append(name)
    _in_catalogue(agent, names, catalogue)
    return tuple(names)


def _skill_of(
    item: Mapping[str, object],
    where: str,
    default: str,
    skills: Sequence[SkillConfig],
) -> str:
    """The skill an agent is the door of (TK-12): a `[[skills]]` name."""
    skill = _str(item, where, "skill", default=default).strip()
    if skill and skill not in {entry.name for entry in skills}:
        raise ConfigError(f"[{where}] skill = {skill!r} is not a skill of [[skills]]")
    return skill


def _skills(
    data: Mapping[str, object], buckets: Sequence[str]
) -> tuple[SkillConfig, ...]:
    """The `[[skills]]` entries, then the default of every skill not among them (TK-4)."""
    raw = data.get("skills", [])
    if not isinstance(raw, list):
        raise ConfigError("[[skills]] must be one or more tables")
    defaults = {skill.name: skill for skill in DEFAULT_SKILLS}
    owned = {key for keys in SKILL_SETTINGS.values() for key in keys}
    entries: list[SkillConfig] = []
    for number, item in enumerate(raw, start=1):
        where = f"skills #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[skills]] entry #{number} must be a table")
        name = _str(item, where, "name", non_empty=True).strip()
        if name not in SKILL_SETTINGS:
            raise ConfigError(
                f"[{where}] name = {name!r} is not one of: {', '.join(SKILL_SETTINGS)}"
            )
        if any(entry.name == name for entry in entries):
            raise ConfigError(f"[[skills]] skill {name!r} is defined more than once")
        foreign = sorted(set(item) & owned - set(SKILL_SETTINGS[name]))
        if foreign:
            raise ConfigError(
                f"[{where}] {foreign[0]} is not a setting of the {name} skill"
            )
        _reject_unknown(item, where, ("name", *owned))
        default = defaults[name]
        bucket = _str(item, where, "bucket", default=default.bucket).strip()
        if bucket and bucket not in buckets:
            raise ConfigError(
                f"[{where}] bucket = {bucket!r} is not one of [gcp] buckets"
            )
        prefix = _str(item, where, "prefix", default=default.prefix).strip()
        if prefix.startswith("/") or any(c.isspace() for c in prefix):
            raise ConfigError(
                f"[{where}] prefix = {prefix!r} is not valid: an object name's "
                "start, with no spaces and no leading slash"
            )
        entries.append(
            SkillConfig(
                name=name,
                bucket=bucket,
                prefix=prefix,
                daily_limit=_positive_int(
                    item, where, "daily_limit", default=default.daily_limit
                ),
                minute_limit=_positive_int(
                    item, where, "minute_limit", default=default.minute_limit
                ),
            )
        )
    named = {entry.name for entry in entries}
    return (*entries, *(skill for skill in DEFAULT_SKILLS if skill.name not in named))


def _catalogue(
    data: Mapping[str, object], skills: Sequence[SkillConfig]
) -> tuple[ToolEntry, ...]:
    """The `[[tools]]` entries, then the default of every tool not among them (TK-4)."""
    raw = data.get("tools", [])
    if not isinstance(raw, list):
        raise ConfigError("[[tools]] must be one or more tables")
    defaults = {tool.name: tool for tool in DEFAULT_TOOLS}
    known_skills = {skill.name for skill in skills}
    owned = {key for keys in TOOL_SETTINGS.values() for key in keys}
    entries: list[ToolEntry] = []
    for number, item in enumerate(raw, start=1):
        where = f"tools #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[tools]] entry #{number} must be a table")
        name = _str(item, where, "name", non_empty=True).strip()
        if not _SLOT_NAME.fullmatch(name):
            raise ConfigError(
                f"[{where}] name = {name!r} is not valid: a name is lower-case "
                "letters, digits and underscores"
            )
        if any(entry.name == name for entry in entries):
            raise ConfigError(f"[[tools]] tool {name!r} is defined more than once")
        own = TOOL_SETTINGS.get(name, ())
        foreign = sorted(set(item) & owned - set(own))
        if foreign:
            raise ConfigError(
                f"[{where}] {foreign[0]} is not a setting of the {name} tool"
            )
        _reject_unknown(item, where, (*_TOOL_KEYS, *own))
        default = defaults.get(name, ToolEntry(name=name))
        skill = _str(item, where, "skill", default=default.skill).strip()
        if skill and skill not in known_skills:
            raise ConfigError(
                f"[{where}] skill = {skill!r} is not a skill of [[skills]]"
            )
        settings: dict[str, ParameterValue] = {}
        for key in own:
            value = item.get(key)
            if isinstance(value, str | int | float | bool):
                settings[key] = value
            elif value is not None:
                raise ConfigError(
                    f"[{where}] {key} must be text, a number or true or false"
                )
        entries.append(
            ToolEntry(
                name=name,
                description=_str(
                    item, where, "description", default=default.description
                ).strip(),
                parameters=(
                    _parameters(item["parameters"], where, "tools.parameters")
                    if "parameters" in item
                    else default.parameters
                ),
                skill=skill,
                settings=settings,
            )
        )
    named = {entry.name for entry in entries}
    return (*entries, *(tool for tool in DEFAULT_TOOLS if tool.name not in named))


# The `[server]` keys that are a number of seconds above zero.
_SERVER_SECONDS = (
    "health_timeout",
    "stt_timeout_base",
    "stt_timeout_per_second",
    "tts_timeout_base",
    "tts_timeout_per_char",
    "tts_chunk_timeout",
    "route_timeout",
    "chat_first_token_timeout",
    "chat_timeout",
    "poll_up_seconds",
    "poll_down_min_seconds",
    "poll_down_max_seconds",
    "core_listen_seconds",
)
# The `[server]` keys that are a confidence, above 0 and at most 1.
_SERVER_THRESHOLDS = ("tier2_threshold", "tier3_threshold")
# The `[server]` keys that are a positive whole number.
_SERVER_COUNTS = ("hint_chars", "tool_rounds", "llm_context")
# The `[server]` keys that are a string.
_SERVER_STRINGS = (
    "url",
    "token_file",
    "hostname",
    "stt_model",
    "stt_compute_type",
    "tts_model",
    "llm_model",
    "runtime",
    "runtime_url",
    "embedding_model",
)


# Keys of `[server]` that only the inference server and its console read:
# the console's port, the profiles and the three names among them (IC-10).
# The NUC knows them, so that the one file loads on both hosts, and reads
# none of them.
_SERVER_ONLY_KEYS = (
    "console_port",
    "profile",
    "previous_profile",
    "candidate_profile",
    "profiles",
)


def _server(data: Mapping[str, object]) -> ServerConfig:
    """The `[server]` table (IS-3); every key its default when absent."""
    table = _table(data, "server", required=False)
    _reject_unknown(
        table,
        "server",
        (
            "enabled",
            "stt_enabled",
            "tts_enabled",
            *_SERVER_ONLY_KEYS,
            *_SERVER_STRINGS,
            *_SERVER_SECONDS,
            *_SERVER_THRESHOLDS,
            *_SERVER_COUNTS,
        ),
    )
    defaults = ServerConfig()
    strings = {
        key: _str(
            table,
            "server",
            key,
            default=getattr(defaults, key),
            non_empty=key != "llm_model",
        ).strip()
        for key in _SERVER_STRINGS
    }
    for key in ("url", "runtime_url"):
        complaint = url_complaint(strings[key])
        if complaint:
            raise ConfigError(
                f"[server] {key} = {strings[key]!r} is not valid: {complaint}"
            )
    if strings["stt_compute_type"] not in STT_COMPUTE_TYPES:
        raise ConfigError(
            f"[server] stt_compute_type = {strings['stt_compute_type']!r} is not "
            f"one of: {', '.join(STT_COMPUTE_TYPES)}"
        )
    if strings["runtime"] not in SERVER_RUNTIMES:
        raise ConfigError(
            f"[server] runtime = {strings['runtime']!r} is not one of: "
            f"{', '.join(SERVER_RUNTIMES)}"
        )
    seconds = {
        key: _positive_number(table, "server", key, default=getattr(defaults, key))
        for key in _SERVER_SECONDS
    }
    if seconds["poll_down_max_seconds"] < seconds["poll_down_min_seconds"]:
        raise ConfigError(
            "[server] poll_down_max_seconds must not be below poll_down_min_seconds"
        )
    thresholds: dict[str, float] = {}
    for key in _SERVER_THRESHOLDS:
        value = _positive_number(table, "server", key, default=getattr(defaults, key))
        if value > 1.0:
            raise ConfigError(f"[server] {key} = {value} must be above 0 and at most 1")
        thresholds[key] = value
    counts = {
        key: _positive_int(table, "server", key, default=getattr(defaults, key))
        for key in _SERVER_COUNTS
    }
    return ServerConfig(
        enabled=_bool(table, "server", "enabled", default=defaults.enabled),
        stt_enabled=_bool(table, "server", "stt_enabled", default=defaults.stt_enabled),
        tts_enabled=_bool(table, "server", "tts_enabled", default=defaults.tts_enabled),
        url=strings["url"],
        token_file=strings["token_file"],
        hostname=strings["hostname"],
        health_timeout=seconds["health_timeout"],
        stt_timeout_base=seconds["stt_timeout_base"],
        stt_timeout_per_second=seconds["stt_timeout_per_second"],
        tts_timeout_base=seconds["tts_timeout_base"],
        tts_timeout_per_char=seconds["tts_timeout_per_char"],
        tts_chunk_timeout=seconds["tts_chunk_timeout"],
        route_timeout=seconds["route_timeout"],
        chat_first_token_timeout=seconds["chat_first_token_timeout"],
        chat_timeout=seconds["chat_timeout"],
        poll_up_seconds=seconds["poll_up_seconds"],
        poll_down_min_seconds=seconds["poll_down_min_seconds"],
        poll_down_max_seconds=seconds["poll_down_max_seconds"],
        tier2_threshold=thresholds["tier2_threshold"],
        tier3_threshold=thresholds["tier3_threshold"],
        hint_chars=counts["hint_chars"],
        tool_rounds=counts["tool_rounds"],
        core_listen_seconds=seconds["core_listen_seconds"],
        stt_model=strings["stt_model"],
        tts_model=strings["tts_model"],
        stt_compute_type=strings["stt_compute_type"],
        llm_model=strings["llm_model"],
        llm_context=counts["llm_context"],
        runtime=strings["runtime"],
        runtime_url=strings["runtime_url"],
        embedding_model=strings["embedding_model"],
    )


def url_complaint(text: str) -> str | None:
    """Why `text` is not an `http://host:port` address; None when it is one."""
    parts = urlsplit(text)
    try:
        port = parts.port
    except ValueError:
        port = None
    if (
        parts.scheme == "http"
        and parts.hostname
        and port
        and parts.path in ("", "/")
        and not (parts.query or parts.fragment or parts.username)
    ):
        return None
    return "an address looks like http://192.168.86.53:8300"


# The lists of `[words]`, in the order they are read and shown.
WORD_LISTS = ("actions", "home", "compose", "yes", "no")


def compose_clash(
    phrase: str,
    reflexes: Sequence[ReflexConfig],
    routes: Sequence[RouteConfig],
) -> str | None:
    """Why `phrase` cannot be a composing phrase, or None (TT-8, TT-19).

    One line, the loader's and the Word lists screen's alike: a composing
    phrase may not be a reflex's phrase or a rule's command. The `compose`
    reflex's own phrase is let through: said with the wake phrase or to
    Mother, "long question" means the one thing.
    """
    key = _phrase_key(phrase)
    for reflex in reflexes:
        if reflex.action == REFLEX_COMPOSE:
            continue
        if _phrase_key(reflex.phrase) == key:
            return (
                f"[words] compose: {phrase!r} is the phrase of the {reflex.action} "
                "reflex: one phrase cannot be both"
            )
    for route in routes:
        if _phrase_key(route.command) == key:
            return (
                f"[words] compose: {phrase!r} is the command of the [[routes]] "
                f"rule {route.command!r} (agent {route.agent})"
            )
    return None


def _words(
    data: Mapping[str, object],
    routes: Sequence[RouteConfig] = (),
    reflexes: Sequence[ReflexConfig] = (),
) -> WordsConfig:
    """The `[words]` table; each list its default when absent."""
    table = _table(data, "words", required=False)
    keys = WORD_LISTS
    _reject_unknown(table, "words", keys)
    defaults = WordsConfig()
    lists: dict[str, tuple[str, ...]] = {}
    seen: dict[str, str] = {}
    for key in keys:
        raw = table.get(key, list(getattr(defaults, key)))
        if not isinstance(raw, list) or not all(
            isinstance(word, str) and word.strip() for word in raw
        ):
            raise ConfigError(f"[words] {key} must be a list of words")
        words = tuple(" ".join(str(word).split()) for word in raw)
        for word in words:
            folded = _phrase_key(word)
            if seen.get(folded) == key:
                raise ConfigError(f"[words] {key} lists {word!r} more than once")
            if folded in seen:
                raise ConfigError(
                    f"[words] {word!r} is in both {seen[folded]} and {key}: "
                    "a word stands in one list only"
                )
            seen[folded] = key
        lists[key] = words
    if not lists["compose"]:
        raise ConfigError("[words] compose must list at least one phrase")
    for phrase in lists["compose"]:
        clash = compose_clash(phrase, reflexes, routes)
        if clash is not None:
            raise ConfigError(clash)
    return WordsConfig(
        actions=lists["actions"],
        home=lists["home"],
        compose=lists["compose"],
        yes=lists["yes"],
        no=lists["no"],
    )


_APOSTROPHES = re.compile(r"['’]")
_NOT_WORD = re.compile(r"[^a-z0-9]+")


def _phrase_key(text: str) -> str:
    """`text` normalised as the routing rules normalise it (`autobot.routing`)."""
    lowered = _APOSTROPHES.sub("", text.lower())
    return _NOT_WORD.sub(" ", lowered).strip()


def _reflexes(
    data: Mapping[str, object], routes: tuple[RouteConfig, ...]
) -> tuple[ReflexConfig, ...]:
    """The `[[reflexes]]` entries (EC-6); `DEFAULT_REFLEXES` when the file has none."""
    raw = data.get("reflexes")
    if raw is None:
        return DEFAULT_REFLEXES
    if not isinstance(raw, list) or not raw:
        raise ConfigError("[[reflexes]] must be one or more tables")
    commands = {_phrase_key(route.command): route for route in routes}
    entries: list[ReflexConfig] = []
    seen: set[str] = set()
    for number, item in enumerate(raw, start=1):
        where = f"reflexes #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[reflexes]] entry #{number} must be a table")
        _reject_removed(item, where, _CONFIRMATION_REFLEX_KEYS)
        _reject_unknown(item, where, ("phrase", "action"))
        phrase = " ".join(_str(item, where, "phrase", non_empty=True).split())
        key = _phrase_key(phrase)
        if not key:
            raise ConfigError(f"[{where}] phrase = {phrase!r} has no words")
        if key in seen:
            raise ConfigError(
                f"[[reflexes]] phrase {phrase!r} is configured more than once"
            )
        seen.add(key)
        route = commands.get(key)
        if route is not None:
            raise ConfigError(
                f"[{where}] phrase = {phrase!r} is the command of the [[routes]] "
                f"rule {route.command!r} (agent {route.agent}): a reflex and a "
                "command cannot share words"
            )
        action = _str(item, where, "action", non_empty=True).strip()
        if action not in REFLEX_ACTIONS:
            raise ConfigError(
                f"[{where}] action = {action!r} is not one of: {', '.join(REFLEX_ACTIONS)}"
            )
        entries.append(ReflexConfig(phrase=phrase, action=action))
    return tuple(entries)


def _session(data: Mapping[str, object]) -> SessionConfig:
    """The `[session]` table (EC-9); each timing its default when absent."""
    table = _table(data, "session", required=False)
    keys = ("idle_seconds",)
    _reject_removed(table, "session", ("confirm_seconds",))
    _reject_unknown(table, "session", keys)
    defaults = SessionConfig()
    seconds: dict[str, float] = {}
    for key in keys:
        value = table.get(key, getattr(defaults, key))
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not 0 < value <= SESSION_SECONDS_MAX
        ):
            raise ConfigError(
                f"[session] {key} must be a number of seconds above 0 and at most "
                f"{SESSION_SECONDS_MAX:g}"
            )
        seconds[key] = float(value)
    return SessionConfig(idle_seconds=seconds["idle_seconds"])


def _tones(data: Mapping[str, object]) -> TonesConfig:
    """The `[tones]` table and `[tones.mother]`; each key its default when absent."""
    table = _table(data, "tones", required=False)
    _reject_unknown(table, "tones", ("sound", "notes", "volume", "mother"))
    sound, notes, volume = _tone_family(
        table, "tones", (DEFAULT_SOUND, DEFAULT_NOTES, DEFAULT_VOLUME), silent=False
    )
    raw = table.get("mother", {})
    if not isinstance(raw, dict):
        raise ConfigError("[tones.mother] must be a table")
    _reject_unknown(raw, "tones.mother", ("sound", "notes", "volume"))
    hers = _tone_family(
        raw,
        "tones.mother",
        (DEFAULT_MOTHER_SOUND, DEFAULT_MOTHER_NOTES, DEFAULT_MOTHER_VOLUME),
        silent=True,
    )
    if (hers[0], hers[1]) == (sound, notes):
        raise ConfigError(TONES_MUST_DIFFER)
    return TonesConfig(
        sound=sound,
        notes=notes,
        volume=volume,
        mother=MotherTonesConfig(sound=hers[0], notes=hers[1], volume=hers[2]),
    )


def _tone_family(
    table: Mapping[str, object],
    where: str,
    defaults: tuple[str, tuple[str, str], float],
    *,
    silent: bool,
) -> tuple[str, tuple[str, str], float]:
    """One family's sound, notes and volume; `silent` admits a volume of 0 (TT-17)."""
    sound = _str(table, where, "sound", default=defaults[0]).strip()
    if sound not in SOUNDS:
        raise ConfigError(
            f"[{where}] sound = {sound!r} is not one of: {', '.join(SOUNDS)}"
        )
    raw = table.get("notes", list(defaults[1]))
    if (
        not isinstance(raw, list)
        or len(raw) != 2
        or not all(isinstance(note, str) for note in raw)
    ):
        raise ConfigError(
            f'[{where}] notes must be a pair of notes, as ["E5", "A5"]: the open '
            "tone plays them in order and the close tone the other way round"
        )
    notes = (str(raw[0]).strip(), str(raw[1]).strip())
    for note in notes:
        complaint = note_complaint(note)
        if complaint is not None:
            raise ConfigError(f"[{where}] notes: {complaint}")
    volume = table.get("volume", defaults[2])
    low_enough = (
        not isinstance(volume, bool)
        and isinstance(volume, int | float)
        and (0 <= volume <= 1 if silent else 0 < volume <= 1)
    )
    if not low_enough:
        raise ConfigError(
            f"[{where}] volume must be a number from 0 to 1"
            if silent
            else f"[{where}] volume must be a number above 0 and at most 1"
        )
    assert isinstance(volume, int | float)
    return sound, notes, float(volume)


def _wake_phrases(data: Mapping[str, object]) -> tuple[WakePhraseConfig, ...]:
    raw = data.get("wake_phrases")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("at least one [[wake_phrases]] entry is required")
    entries: list[WakePhraseConfig] = []
    for number, item in enumerate(raw, start=1):
        where = f"wake_phrases #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"[[wake_phrases]] entry #{number} must be a table")
        _reject_unknown(item, where, ("phrase", "kind", "model", "threshold", "target"))
        kind = _str(item, where, "kind", non_empty=True)
        if kind not in WAKE_PHRASE_KINDS:
            raise ConfigError(
                f"[{where}] kind = {kind!r} is not one of: {', '.join(WAKE_PHRASE_KINDS)}"
            )
        model = _str(item, where, "model", default="")
        if kind == KIND_OPENWAKEWORD and not model:
            raise ConfigError(
                f"[{where}] kind = {kind!r} needs a model file path in 'model'"
            )
        threshold = item.get("threshold", 0.5)
        if isinstance(threshold, bool) or not isinstance(threshold, int | float):
            raise ConfigError(f"[{where}] threshold must be a number")
        if not 0.0 < threshold <= 1.0:
            raise ConfigError(
                f"[{where}] threshold = {threshold} must be above 0 and at most 1"
            )
        entries.append(
            WakePhraseConfig(
                phrase=_str(item, where, "phrase", non_empty=True),
                kind=kind,
                target=_str(item, where, "target", non_empty=True),
                model=model,
                threshold=float(threshold),
            )
        )
    phrases = [entry.phrase.lower() for entry in entries]
    for phrase in phrases:
        if phrases.count(phrase) > 1:
            raise ConfigError(
                f"[[wake_phrases]] phrase {phrase!r} is configured more than once"
            )
    return tuple(entries)


# The keys confirmations had, which are refused by name now that autobot
# never asks first: a reflex acts at once and an agent starts at once.
_CONFIRMATION_REFLEX_KEYS = ("confirm", "confirm_question")
_CONFIRMATION_AGENT_KEYS = (
    "confirm_entry",
    "confirm_entry_question",
    "confirm_request",
    "confirm_request_question",
)
# The yes and no words are back as `[words] yes` and `no`, for the composing
# prompt alone (TT-7), so no word list is refused by name any more.
_CONFIRMATION_WORDS: tuple[str, ...] = ()


def _reject_removed(
    table: Mapping[str, object], where: str, removed: tuple[str, ...]
) -> None:
    """Refuse a key of a confirmation, by name: confirmations have been taken out."""
    for key in removed:
        if key in table:
            raise ConfigError(
                f"[{where}] {key} has gone: autobot no longer asks for a "
                "confirmation; remove the key"
            )


def _reject_unknown(
    table: Mapping[str, object], where: str, known: tuple[str, ...]
) -> None:
    unknown = sorted(set(table) - set(known))
    if unknown:
        prefix = f"[{where}] " if where else ""
        raise ConfigError(f"{prefix}unknown key: {unknown[0]}")


def _table(
    data: Mapping[str, object], name: str, *, required: bool
) -> Mapping[str, object]:
    value = data.get(name)
    if value is None:
        if required:
            raise ConfigError(f"missing table [{name}]")
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return value


def _str(
    table: Mapping[str, object],
    where: str,
    key: str,
    *,
    default: str | None = None,
    non_empty: bool = False,
) -> str:
    value = table.get(key, default)
    if value is None:
        raise ConfigError(f"[{where}] missing key: {key}")
    if not isinstance(value, str):
        raise ConfigError(f"[{where}] {key} must be a string")
    if non_empty and not value.strip():
        raise ConfigError(f"[{where}] {key} must not be empty")
    return value


def _bool(table: Mapping[str, object], where: str, key: str, *, default: bool) -> bool:
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"[{where}] {key} must be true or false")
    return value


def _positive_int(
    table: Mapping[str, object], where: str, key: str, *, default: int
) -> int:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"[{where}] {key} must be a positive whole number")
    return value


def _positive_number(
    table: Mapping[str, object], where: str, key: str, *, default: float
) -> float:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ConfigError(f"[{where}] {key} must be a number above zero")
    return float(value)


def _device(table: Mapping[str, object], key: str) -> DeviceSpec:
    value = table.get(key)
    if value is None:
        raise ConfigError(f"[audio] missing key: {key}")
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise ConfigError(
            f"[audio] {key} must be a device name (string) or index (whole number)"
        )
    if isinstance(value, str) and not value.strip():
        raise ConfigError(f"[audio] {key} must not be empty")
    if isinstance(value, int) and value < 0:
        raise ConfigError(f"[audio] {key} must not be a negative index")
    return value
