"""What each screen of the console shows, as JSON, and what it changes.

Every screen is a function of a `Console`: the profile store, the link to
the server, the Ollama client and a runner of read-only commands. Each
answers a JSON object the page draws as it is, so that the behaviour is here
and in the tests, and the page's script decides nothing (IC-23). `routes`
puts them under `/api/`: a `GET` for each screen, which reads, and a `POST`
for each change.

- **Profiles** (IC-9): every profile, with the installed one, the previous
  one and the candidate marked. A profile is made by copying one; with none
  yet, the first copies the server's current settings. Install and revert
  are two steps: `confirmation` answers what the owner is shown, and
  `confirm` writes the names and has the server reload.
- **Status** (IC-12): the jobs, the models Ollama has loaded, the card
  against its budget, the three profile names and the hold.
- **Models** (IC-12): the models Ollama holds, and whether each fits. A pull
  starts at once when the owner asks for a tag, and its progress is
  streamed; closing the request cancels it. Removal is a command shown,
  never run.
- **Ollama service** (IC-14): the unit's settings, read with `systemctl
  show`, and the commands that change them, shown and never run.
- **Parameters** and **Speech-to-text** (IC-13, IC-26): each setting of the
  candidate, explained, beside the model's own default and the value the
  server uses today.
- **Prompts** (IC-15): the candidate's route prompt and format text, the
  route prompt as the model reads it, and Mother's whole system
  prompt and tools, read-only.

Only the candidate is edited, and only while it is neither the installed
profile nor the previous one: a profile the server runs, or would run after
a revert, changes only through an install the owner confirms (IC-9).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from autobot_server.app import EVENT_STREAM_TYPE, Response
from autobot_server.config import ServerSettings
from autobot_server.console import explain, nuc_config, render
from autobot_server.console.app import BadRequest, Call, Route, json_answer
from autobot_server.console.explain import Explanation
from autobot_server.console.server_link import LinkError
from autobot_server.console.store import ProfileStore, StoreError
from autobot_server.contract import Health
from autobot_server.eval import report_path
from autobot_server.job import NotReady
from autobot_server.ollama import MIB, LoadedModel, ModelInfo, Pull, fits
from autobot_server.profiles import (
    DEFAULT_CACHE_TYPE,
    FIRST_PROFILE,
    PROFILE_KEYS,
    Profile,
    ProfileError,
    effective,
    find,
    first_profile,
    parse_profile,
    to_table,
)

# The read-only command that shows Ollama's unit (IC-14).
SERVICE_COMMAND = (
    "systemctl",
    "show",
    "ollama.service",
    "--property=Environment,ActiveState,FragmentPath",
)
# The commands that change the unit: shown to the owner, never run.
SERVICE_COMMANDS = (
    "sudo systemctl edit ollama.service",
    "sudo systemctl restart ollama.service",
)
CACHE_TYPE_VARIABLE = "OLLAMA_KV_CACHE_TYPE"
PARALLEL_VARIABLE = "OLLAMA_NUM_PARALLEL"
COMMAND_TIMEOUT = 5.0

# A model tag as Ollama takes it: a name, with a namespace and a tag at most.
MODEL_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*(?::[A-Za-z0-9._-]+)?")

INSTALL = "install"
REVERT = "revert"

# The plain lines of the install confirmation (IC-9).
NO_REPORT = "the candidate has no report"
FAILS_CRITERION = "the candidate's report fails IS-26's criterion"
NO_SPEECH_MEASURE = "the report has no speech-to-text measurement"
STALE_REPORT = "the candidate's report measured other settings than it has now"
# Mother's voice (MV-7): a profile that names a voice is installed only once
# its report shows the voice within both budgets and preferred in the blind
# listening check.
NO_TTS_MEASURE = "the report has no text-to-speech measurement of the voice"
NO_LISTENING_CHECK = "the voice has not had its listening check"
VOICE_FAILS_MV7 = (
    "the voice fails MV-7: it must be within both latency budgets while a chat "
    "streams, and preferred in at least four of the five listening pairs"
)
RELOADS_VOICE = (
    "the install loads another speech engine: Mother speaks with piper on the "
    "NUC until it has loaded and warmed up"
)
RELOADS_SPEECH = (
    "this install reloads the speech model: the NUC transcribes with tiny.en "
    "until stt is ready"
)
CRITERION = (
    "IS-26: of the candidates within the latency budget, a routed command "
    "within 1.5 s and a streamed chat reply starting within 2.0 s, the one "
    "with the best route accuracy and JSON validity"
)
FORMAT_NOTE = (
    "The format text does not reach the NUC. It is what the console's own "
    "requests use; the NUC keeps sending its own text, and installing a "
    "profile does not change that. A literal brace is written doubled, {{ and "
    "}}, where the NUC's own text has it so."
)

# A `Sampling`'s fields, as Ollama's `parameters` names their defaults.
_OLLAMA_NAMES = {
    "temperature": "temperature",
    "top_p": "top_p",
    "top_k": "top_k",
    "repeat_penalty": "repeat_penalty",
    "max_tokens": "num_predict",
    "context": "num_ctx",
}
_SAMPLING_FIELDS = (
    "temperature",
    "top_p",
    "top_k",
    "repeat_penalty",
    "max_tokens",
    "think",
)
PARAMETER_KEYS = frozenset(
    (
        "model",
        "context",
        *(f"{job}_{key}" for job in ("route", "chat") for key in _SAMPLING_FIELDS),
    )
)
SPEECH_KEYS = frozenset(key for key in PROFILE_KEYS if key.startswith("stt_"))
PROMPT_KEYS = frozenset(("route_prompt", "format_text"))
# The keys a null takes back to "not set": the model's own default applies.
UNSETTABLE = frozenset(
    f"{job}_{key}"
    for job in ("route", "chat")
    for key in _SAMPLING_FIELDS
    if key != "think"
)


class Link(Protocol):
    """What the screens need of the server: its health and its reload."""

    def health(self) -> Health: ...

    def reload(self) -> dict[str, Any]: ...


class Runtime(Protocol):
    """What the screens need of Ollama."""

    def tags(self) -> tuple[ModelInfo, ...]: ...

    def ps(self) -> tuple[LoadedModel, ...]: ...

    def show(self, tag: str) -> dict[str, str]: ...

    def pull(self, tag: str) -> Pull: ...


# Runs a read-only command: its arguments in, its exit status and output out.
type RunCommand = Callable[[Sequence[str]], tuple[int, str]]


def run_command(arguments: Sequence[str]) -> tuple[int, str]:
    """Run a read-only command and give its exit status and what it printed."""
    try:
        done = subprocess.run(
            list(arguments),
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, type(error).__name__
    return done.returncode, done.stdout


@dataclass
class Console:
    """Everything the screens are functions of."""

    store: ProfileStore
    link: Link
    ollama: Runtime
    run_command: RunCommand = run_command
    # Where a profile's evaluation report is.
    report_path: Callable[[str], Path] = report_path
    # The address the owner opens, for the Status screen.
    address: str = ""

    def cache_type(self) -> str:
        """Ollama's KV cache type now: the unit's, `f16` when it names none."""
        return cache_type(self.run_command)


# --- the Ollama service (IC-14) -----------------------------------------------------


def read_service(run: RunCommand) -> dict[str, Any]:
    """Ollama's unit as `systemctl show` gives it; an `error` line when it does not."""
    status, output = run(SERVICE_COMMAND)
    shown: dict[str, Any] = {
        "active_state": "",
        "fragment_path": "",
        "environment": {},
        "error": "",
    }
    if status != 0:
        shown["error"] = "cannot read ollama.service: systemctl show did not answer"
        return shown
    for line in output.splitlines():
        name, _, value = line.partition("=")
        if name == "ActiveState":
            shown["active_state"] = value.strip()
        elif name == "FragmentPath":
            shown["fragment_path"] = value.strip()
        elif name == "Environment":
            try:
                pairs = shlex.split(value)
            except ValueError:
                pairs = value.split()
            for pair in pairs:
                key, _, setting = pair.partition("=")
                if key:
                    shown["environment"][key] = setting
    return shown


def cache_type(run: RunCommand) -> str:
    """The KV cache type the refusals are judged with: the unit's, else `f16`."""
    environment = read_service(run)["environment"]
    return str(environment.get(CACHE_TYPE_VARIABLE) or DEFAULT_CACHE_TYPE)


def service(console: Console) -> dict[str, Any]:
    """The Ollama service screen: its settings, and the commands the owner runs."""
    shown = read_service(console.run_command)
    environment = shown["environment"]
    return {
        **shown,
        "cache_type": str(environment.get(CACHE_TYPE_VARIABLE) or DEFAULT_CACHE_TYPE),
        "cache_type_set": CACHE_TYPE_VARIABLE in environment,
        "commands": list(SERVICE_COMMANDS),
        "note": (
            "Ollama is a system unit, installed with sudo. The console reads its "
            "settings and never changes them: run these yourself. A changed "
            "setting affects every model Ollama serves."
        ),
    }


# --- profiles (IC-9) ----------------------------------------------------------------


def _names(settings: ServerSettings) -> dict[str, str]:
    return {
        "installed": settings.profile,
        "previous": settings.previous_profile,
        "candidate": settings.candidate_profile,
    }


def _read_report(console: Console, name: str) -> dict[str, Any] | None:
    """The evaluation report of the profile `name`; None when there is none to read."""
    if not name:
        return None
    try:
        data = json.loads(console.report_path(name).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or "route" not in data or "chat" not in data:
        return None
    return data


def report_summary(data: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The figures of a report the confirmation sets side by side; None without one."""
    if data is None:
        return None
    route, chat, stt = data["route"], data["chat"], data.get("stt")
    tts = data.get("tts")
    return {
        "at": data.get("at", ""),
        "model": data.get("model", ""),
        "route": {
            "accuracy": route.get("accuracy"),
            "exact": route.get("exact"),
            "json_validity": route.get("json_validity"),
            "seconds": route.get("seconds"),
            "within_budget": bool(route.get("within_budget")),
        },
        "chat": {
            "json_validity": chat.get("json_validity"),
            "first_token_seconds": chat.get("first_token_seconds"),
            "within_budget": bool(chat.get("within_budget")),
        },
        "stt": None
        if not isinstance(stt, dict)
        else {
            "word_error_rate": stt.get("word_error_rate"),
            "seconds": stt.get("seconds"),
        },
        # Mother's voice: the figures under load, MV-7's budgets, and the
        # listening check when it has been done (MV-8).
        "tts": None
        if not isinstance(tts, dict)
        else {
            "model": tts.get("model", ""),
            "voice": tts.get("voice", ""),
            "first_audio_seconds": tts.get("first_audio_seconds"),
            "real_time_factor": tts.get("real_time_factor"),
            "under_load": tts.get("under_load"),
            "budget": tts.get("budget"),
            "within_budget": bool(tts.get("within_budget")),
            "listening": tts.get("listening"),
        },
    }


def within_budgets(data: Mapping[str, Any]) -> bool:
    """Whether a report is within both latency budgets, which IS-26 asks first."""
    return bool(data["route"].get("within_budget")) and bool(
        data["chat"].get("within_budget")
    )


def voice_refusals(target: Profile, report: Mapping[str, Any] | None) -> list[str]:
    """Why a profile that names a voice cannot be installed yet; empty when it can (MV-7).

    The voice must be the one the report measured, within both budgets
    under load, and preferred in the listening check. A profile with no
    voice asks nothing: the server's voice is then off.
    """
    if not target.tts.voice:
        return []
    tts = report.get("tts") if isinstance(report, Mapping) else None
    if not isinstance(tts, Mapping) or tts.get("voice") != target.tts.voice:
        return [NO_TTS_MEASURE]
    listening = tts.get("listening")
    if not isinstance(listening, Mapping):
        return (
            [NO_LISTENING_CHECK]
            if tts.get("within_budget")
            else [
                NO_LISTENING_CHECK,
                VOICE_FAILS_MV7,
            ]
        )
    if not (tts.get("within_budget") and listening.get("passed")):
        return [VOICE_FAILS_MV7]
    return []


def profiles(console: Console) -> dict[str, Any]:
    """The Profiles screen: every profile, and which is installed, previous, candidate."""
    settings = console.store.load()
    cache = console.cache_type()
    rows = []
    for profile in settings.profiles:
        rows.append(
            {
                "name": profile.name,
                "model": profile.model,
                "context": profile.context,
                "stt_model": profile.stt.model,
                "installed": profile.name == settings.profile,
                "previous": profile.name == settings.previous_profile,
                "candidate": profile.name == settings.candidate_profile,
                "has_report": _read_report(console, profile.name) is not None,
                "complaints": console.store.complaints(profile, settings),
                "marks": explain.marks(profile),
            }
        )
    running = effective(settings)
    return {
        "profiles": rows,
        **_names(settings),
        "cache_type": cache,
        # What the server runs with no profile installed (IC-9).
        "server_settings": {
            "model": settings.llm_model,
            "context": settings.llm_context,
            "stt_model": settings.stt_model,
            "stt_compute_type": settings.stt_compute_type,
        },
        "running": running.name or "the [server] settings (no profile installed)",
        "can_make_first": not settings.profiles,
        "can_install": bool(settings.candidate_profile)
        and settings.candidate_profile != settings.profile,
        "can_revert": bool(settings.profile or settings.previous_profile),
    }


def make_first(console: Console) -> dict[str, Any]:
    """Make the first profile, a copy of the server's current settings, as the candidate."""
    settings = console.store.load()
    if settings.profiles:
        raise StoreError("there are profiles already: copy one of them")
    first = first_profile(settings, FIRST_PROFILE)
    console.store.save(first)
    console.store.set_names(settings.profile, settings.previous_profile, first.name)
    return profiles(console)


def copy_profile(console: Console, source: str, name: str) -> dict[str, Any]:
    """Copy the profile `source` as `name`, and make the copy the candidate."""
    made = console.store.copy(source, name)
    settings = console.store.load()
    console.store.set_names(settings.profile, settings.previous_profile, made.name)
    return profiles(console)


def set_candidate(console: Console, name: str) -> dict[str, Any]:
    """Name the profile `name` the candidate."""
    settings = console.store.load()
    if find(settings, name) is None:
        raise StoreError(f"no profile named {name}")
    console.store.set_names(settings.profile, settings.previous_profile, name)
    return profiles(console)


@dataclass(frozen=True)
class _Change:
    """An install or a revert, worked out: the names before and after."""

    action: str
    # The profile that becomes the installed one; None when a revert goes
    # back to no profile, the server's own settings.
    target: Profile | None
    installed: str
    previous: str
    candidate: str


def _change(settings: ServerSettings, action: str) -> _Change:
    if action == INSTALL:
        target = find(settings, settings.candidate_profile)
        if target is None:
            raise StoreError("there is no candidate profile to install")
        if target.name == settings.profile:
            raise StoreError(
                f"the candidate {target.name} is the installed profile already"
            )
        return _Change(
            INSTALL, target, target.name, settings.profile, settings.candidate_profile
        )
    if action == REVERT:
        if not (settings.profile or settings.previous_profile):
            raise StoreError(
                "there is nothing to revert: no profile was ever installed"
            )
        return _Change(
            REVERT,
            find(settings, settings.previous_profile),
            settings.previous_profile,
            settings.profile,
            settings.candidate_profile,
        )
    raise BadRequest(f"the action is {INSTALL} or {REVERT}")


def confirmation(console: Console, action: str) -> dict[str, Any]:
    """What the owner is shown before an install or a revert: nothing is changed.

    The reports of the profile to install and of the installed one, side by
    side; the values outside their safe ranges; the refusals; and the plain
    lines of IC-9. The install is still the owner's choice.
    """
    settings = console.store.load()
    change = _change(settings, action)
    running = effective(settings)
    target = change.target or first_profile(settings, "")
    report = _read_report(console, target.name)
    lines: list[str] = []
    if change.target is None:
        lines.append(
            "this goes back to no profile: the server runs on its [server] settings"
        )
    elif report is None:
        lines.append(NO_REPORT)
    else:
        if report.get("profile") != asdict(target):
            lines.append(STALE_REPORT)
        if not within_budgets(report):
            lines.append(FAILS_CRITERION)
        if not isinstance(report.get("stt"), dict):
            lines.append(NO_SPEECH_MEASURE)
    reloads_speech = (target.stt.model, target.stt.compute_type) != (
        running.stt.model,
        running.stt.compute_type,
    )
    if reloads_speech:
        lines.append(RELOADS_SPEECH)
    reloads_voice = target.tts.model != running.tts.model
    if reloads_voice:
        lines.append(RELOADS_VOICE)
    refused = console.store.complaints(target, settings) if change.target else []
    # An install of a voice that has not passed MV-7 is refused, not only
    # marked; a revert is never refused on this (plan choice 9).
    voice = voice_refusals(target, report) if action == INSTALL else []
    lines += voice
    return {
        "action": action,
        "target": target.name,
        "installed": settings.profile,
        "after": {
            "installed": change.installed,
            "previous": change.previous,
            "candidate": change.candidate,
        },
        "reports": {
            "target": report_summary(report),
            "installed": report_summary(_read_report(console, settings.profile)),
        },
        "criterion": CRITERION,
        "lines": lines,
        "marks": explain.marks(target),
        "complaints": refused,
        "reloads_speech": reloads_speech,
        "reloads_voice": reloads_voice,
        "voice": target.tts.voice,
        "can_confirm": not refused and not voice,
    }


def confirm(console: Console, action: str) -> dict[str, Any]:
    """Install the candidate, or revert: write the names, and have the server reload."""
    settings = console.store.load()
    change = _change(settings, action)
    if change.target is not None:
        refused = console.store.complaints(change.target, settings)
        if refused:
            raise StoreError(
                f"the profile {change.target.name} is refused: " + "; ".join(refused)
            )
        if action == INSTALL:
            voice = voice_refusals(
                change.target, _read_report(console, change.target.name)
            )
            if voice:
                raise StoreError(
                    f"the profile {change.target.name} is refused: " + "; ".join(voice)
                )
    console.store.set_names(change.installed, change.previous, change.candidate)
    answer: dict[str, Any] = {
        "action": action,
        "installed": change.installed,
        "previous": change.previous,
        "candidate": change.candidate,
        "reloaded": [],
        "warning": "",
    }
    try:
        answer["reloaded"] = list(console.link.reload().get("reloaded", []))
    except LinkError as error:
        # The file is written: the server runs it from its next start.
        answer["warning"] = (
            f"the names are written, but the server did not reload: {error}. "
            "It runs this profile from its next start."
        )
    return answer


# --- status and models (IC-12) -------------------------------------------------------


def status(console: Console) -> dict[str, Any]:
    """The Status screen: the jobs, what Ollama has loaded, the card and the hold."""
    settings = console.store.load()
    shown: dict[str, Any] = {
        **_names(settings),
        "address": console.address,
        "server": {"up": False, "error": ""},
        "jobs": [],
        "hold": "",
        "gpu": None,
        "budget": [],
        "loaded": [],
        "runtime_error": "",
    }
    try:
        health = console.link.health()
    except LinkError as error:
        shown["server"]["error"] = str(error)
    else:
        shown["server"] = {
            "up": True,
            "error": "",
            "version": health.server_version,
            "contract": health.contract_version,
            "profile": health.profile,
            "context": health.context,
        }
        shown["jobs"] = [
            {"name": name, **getattr(health.jobs, name).to_json()}
            for name in ("stt", "route", "chat", "tts")
        ]
        # The `chat` and `tts` jobs are Mother's, her mind and her voice:
        # titled so, and drawn as her panel (MO-18, MV-21). The `route` job
        # is the same model as `chat`, and is not her (MO-2).
        for job in shown["jobs"][2:]:
            job.update(title=nuc_config.MOTHER_TITLE, panel=nuc_config.MOTHER_PANEL)
        shown["hold"] = health.hold
        shown["gpu"] = health.gpu.to_json()
        budget = health.budget
        shown["budget"] = [
            {"part": "speech-to-text", "mib": budget.stt_mib},
            {"part": "text-to-speech", "mib": budget.tts_mib},
            {"part": "language model weights", "mib": budget.llm_weights_mib},
            {"part": "language model KV cache", "mib": budget.llm_kv_cache_mib},
            {"part": "CUDA contexts", "mib": budget.cuda_contexts_mib},
            {"part": "total", "mib": budget.total_mib},
        ]
    try:
        shown["loaded"] = [
            {"name": model.name, "vram_mib": round(model.size_vram_bytes / MIB)}
            for model in console.ollama.ps()
        ]
    except NotReady as error:
        shown["runtime_error"] = str(error)
    return shown


def _measured_profile(settings: ServerSettings) -> Profile:
    """The profile a screen shows: the candidate, else what the server runs."""
    return find(settings, settings.candidate_profile) or effective(settings)


def models(console: Console) -> dict[str, Any]:
    """The Models screen: what Ollama holds, and whether each fits the budget."""
    settings = console.store.load()
    profile = _measured_profile(settings)
    cache = console.cache_type()
    shown: dict[str, Any] = {
        "context": profile.context,
        "cache_type": cache,
        "judged_for": profile.name or "the [server] settings",
        "models": [],
        "error": "",
        "note": (
            "Nothing is pulled unless you ask for a tag here. Removing a model is "
            "yours to run: the command is shown, never run."
        ),
    }
    try:
        held = console.ollama.tags()
    except NotReady as error:
        shown["error"] = str(error)
        return shown
    shown["models"] = [
        {
            "name": info.name,
            "size_bytes": info.size_bytes,
            "size_mib": round(info.size_bytes / MIB),
            "family": info.family,
            "parameter_size": info.parameter_size,
            "quantization": info.quantization,
            "fits": fits(info, profile.context, cache),
            "in_use": info.name in (profile.model, f"{profile.model}:latest"),
            # Shown for the owner to run; the console never removes a model.
            "remove_command": f"ollama rm {info.name}",
        }
        for info in held
    ]
    return shown


def event(name: str, data: Mapping[str, Any]) -> bytes:
    """One server-sent event."""
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


class PullEvents:
    """A pull's progress as server-sent events; closing it cancels the pull.

    Every event carries the tag and the size, in bytes, as soon as Ollama
    has reported one, so that the page can put both at the top (IC-12).
    """

    def __init__(self, tag: str, pull: Pull):
        self._tag = tag
        self._pull = pull
        self._ended = False

    def __iter__(self) -> Iterator[bytes]:
        return self

    def __next__(self) -> bytes:
        if self._ended:
            raise StopIteration
        try:
            progress = next(self._pull)
        except StopIteration:
            self._ended = True
            return event("done", {"tag": self._tag})
        except NotReady as error:
            self._ended = True
            return event("error", {"tag": self._tag, "error": str(error)})
        return event(
            "progress",
            {
                "tag": self._tag,
                "status": progress.status,
                "total_bytes": progress.total,
                "completed_bytes": progress.completed,
            },
        )

    def close(self) -> None:
        """Stop the pull: called when the page's request is closed."""
        self._ended = True
        self._pull.close()


def pull(console: Console, tag: str) -> Response:
    """Ask Ollama for the model `tag` at once, and stream its progress (IC-12)."""
    if not MODEL_TAG.fullmatch(tag):
        raise BadRequest(f"{tag!r} is not a model tag, such as qwen3:8b")
    stream = PullEvents(tag, console.ollama.pull(tag))
    return Response(200, (("Content-Type", EVENT_STREAM_TYPE),), stream)


# --- the candidate, and its three editors ----------------------------------------------


def _editable(settings: ServerSettings) -> tuple[Profile | None, str]:
    """The candidate when it may be edited, else None and why not."""
    candidate = find(settings, settings.candidate_profile)
    if candidate is None:
        return None, "there is no candidate profile: make one on the Profiles screen"
    if candidate.name == settings.profile:
        return None, (
            f"the candidate {candidate.name} is the installed profile: copy it "
            "to change it"
        )
    if candidate.name == settings.previous_profile:
        return None, (
            f"the candidate {candidate.name} is the previous profile, which a "
            "revert installs: copy it to change it"
        )
    return candidate, ""


def edit_candidate(
    console: Console, values: Mapping[str, Any], allowed: frozenset[str]
) -> Profile:
    """Set `values`, keys of a profile's table, on the candidate, and save it.

    A null takes a sampling field back to "not set", so that the model's own
    default applies. `StoreError` when there is no candidate to edit or the
    result is refused, `BadRequest` for a key or a value that is not the
    screen's.
    """
    settings = console.store.load()
    candidate, why_not = _editable(settings)
    if candidate is None:
        raise StoreError(why_not)
    table = to_table(candidate)
    for key, value in values.items():
        if key not in allowed:
            raise BadRequest(f"{key} is not a setting of this screen")
        if value is None:
            if key not in UNSETTABLE:
                raise BadRequest(f"{key} cannot be left unset")
            table.pop(key, None)
        else:
            table[key] = value
    try:
        changed = parse_profile(table, 1)
    except ProfileError as error:
        raise BadRequest(str(error).replace("[[server.profiles]] #1 ", "")) from None
    console.store.save(changed)
    return changed


def _editor(console: Console, settings: ServerSettings) -> dict[str, Any]:
    """What every editor says of the profile it shows."""
    candidate, why_not = _editable(settings)
    shown = candidate or _measured_profile(settings)
    return {
        "profile": shown.name or "the [server] settings",
        "editable": candidate is not None,
        "why_not": why_not,
        "marks": explain.marks(shown),
        "complaints": console.store.complaints(shown, settings) if shown.name else [],
    }


def _row(row: Explanation) -> dict[str, Any]:
    return {
        "setting": row.setting,
        "words": row.words,
        "safe_range": row.safe_range,
        "recommended_route": row.recommended_route,
        "recommended_chat": row.recommended_chat,
        "takes_effect": row.takes_effect,
        "read_only": row.read_only,
        "shared": row.shared,
        "kind": row.kind,
        "key": row.key,
    }


def _outside(value: object, bounds: tuple[float, float] | None) -> bool:
    if bounds is None or isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return not bounds[0] <= value <= bounds[1]


def parameters(console: Console) -> dict[str, Any]:
    """The Parameters screen: each setting of IC-13, explained, with its values."""
    settings = console.store.load()
    editor = _editor(console, settings)
    shown = find(settings, settings.candidate_profile) or effective(settings)
    today = effective(settings)
    environment = read_service(console.run_command)["environment"]
    defaults: dict[str, str] = {}
    defaults_error = ""
    try:
        defaults = console.ollama.show(shown.model) if shown.model else {}
    except NotReady as error:
        defaults_error = str(error)
    rows = []
    for explanation in explain.PARAMETERS:
        row = _row(explanation)
        key = explanation.key
        row["model_default"] = defaults.get(_OLLAMA_NAMES.get(key, ""), "")
        row["editable"] = editor["editable"] and bool(key) and not explanation.read_only
        if explanation.setting == "keep_alive":
            row["value"] = "-1"
        elif explanation.setting.startswith("KV cache type"):
            row["value"] = str(
                environment.get(CACHE_TYPE_VARIABLE) or DEFAULT_CACHE_TYPE
            )
        elif explanation.setting == PARALLEL_VARIABLE:
            row["value"] = str(
                environment.get(PARALLEL_VARIABLE) or "not set in the unit"
            )
        elif explanation.shared:
            row["value"] = getattr(shown, key)
            row["today"] = getattr(today, key)
            row["field"] = key
        else:
            for job, sampling, used, bounds in (
                ("route", shown.route, today.route, explanation.route_range),
                ("chat", shown.chat, today.chat, explanation.chat_range),
            ):
                value = getattr(sampling, key)
                row[job] = value
                row[f"today_{job}"] = getattr(used, key)
                row[f"{job}_field"] = f"{job}_{key}"
                row[f"{job}_marked"] = _outside(value, bounds)
            # Left empty, a sampling value is not sent; thinking is on or off.
            row["optional"] = key != "think"
        rows.append(row)
    return {
        **editor,
        "rows": rows,
        "fixed": [_row(explanation) for explanation in explain.FIXED],
        "defaults_error": defaults_error,
        "note": (
            "A value left empty is not sent: the model's own default applies. "
            "The recommended values are starting points for qwen3:8b on the 2080 "
            "Ti, to be confirmed with the evaluation."
        ),
    }


def speech(console: Console) -> dict[str, Any]:
    """The Speech-to-text screen: each setting of IC-26, explained, with its value."""
    settings = console.store.load()
    editor = _editor(console, settings)
    shown = find(settings, settings.candidate_profile) or effective(settings)
    today = effective(settings)
    rows = []
    for explanation in explain.SPEECH:
        row = _row(explanation)
        row["recommended"] = explanation.recommended_route
        row["editable"] = editor["editable"] and not explanation.read_only
        if explanation.read_only:
            row["value"] = "en" if explanation.setting == "Language" else "0"
        else:
            value = getattr(shown.stt, explanation.key)
            row["value"] = value
            row["today"] = getattr(today.stt, explanation.key)
            row["field"] = f"stt_{explanation.key}"
            row["marked"] = _outside(value, explanation.route_range)
        rows.append(row)
    return {
        **editor,
        "rows": rows,
        "note": (
            "This screen edits settings only. The console records, accepts and "
            "plays no audio, and transcribes nothing. A setting is measured by "
            "the evaluation, from the committed fixtures."
        ),
    }


def prompts(console: Console) -> dict[str, Any]:
    """The Prompts screen: the two texts edited, and the NUC's whole prompt read-only."""
    settings = console.store.load()
    editor = _editor(console, settings)
    shown = find(settings, settings.candidate_profile) or effective(settings)
    answer: dict[str, Any] = {
        **editor,
        "route_prompt": shown.route_prompt,
        "format_text": shown.format_text,
        "route_preview": "",
        "core_prompt": "",
        "core_tools": [],
        # The core agent is Mother: her prompt is titled so, and drawn as her
        # panel (MO-18).
        "core": {
            "title": nuc_config.MOTHER_TITLE,
            "panel": nuc_config.MOTHER_PANEL,
        },
        "nuc_error": "",
        "note": FORMAT_NOTE,
    }
    try:
        config = nuc_config.read(console.store.path)
    except nuc_config.NucConfigError as error:
        answer["nuc_error"] = str(error)
        return answer
    answer["route_preview"] = render.route_preview(
        shown.route_prompt, render.route_agents(config)
    )
    core = config.agent(nuc_config.AGENT_MOTHER)
    if core is None:
        answer["nuc_error"] = nuc_config.NO_MOTHER
        return answer
    answer["core_prompt"] = render.core_system_prompt(
        core, render.handoff_agents(config), shown.format_text
    )
    answer["core_tools"] = [tool.to_json() for tool in render.core_tools(core)]
    return answer


# --- the routes ------------------------------------------------------------------------


def _values(call: Call) -> Mapping[str, Any]:
    values = call.json().get("values")
    if not isinstance(values, dict) or not values:
        raise BadRequest("the request must carry the values to set")
    return values


def routes(console: Console) -> tuple[dict[str, Route], dict[str, Route]]:
    """The console's `/api/` routes: those that read, and those that change."""

    def reads(screen: Callable[[Console], dict[str, Any]]) -> Route:
        return lambda call: json_answer(screen(console))

    def saves(
        allowed: frozenset[str], screen: Callable[[Console], dict[str, Any]]
    ) -> Route:
        def route(call: Call) -> Response:
            edit_candidate(console, _values(call), allowed)
            return json_answer(screen(console))

        return route

    get: dict[str, Route] = {
        "/api/profiles": reads(profiles),
        "/api/profiles/confirmation": lambda call: json_answer(
            confirmation(console, call.query.get("action", ""))
        ),
        "/api/status": reads(status),
        "/api/models": reads(models),
        "/api/service": reads(service),
        "/api/parameters": reads(parameters),
        "/api/stt": reads(speech),
        "/api/prompts": reads(prompts),
    }
    post: dict[str, Route] = {
        "/api/profiles/new": lambda call: json_answer(make_first(console)),
        "/api/profiles/copy": lambda call: json_answer(
            copy_profile(console, call.text("source"), call.text("name"))
        ),
        "/api/profiles/candidate": lambda call: json_answer(
            set_candidate(console, call.text("name"))
        ),
        "/api/profiles/install": lambda call: json_answer(confirm(console, INSTALL)),
        "/api/profiles/revert": lambda call: json_answer(confirm(console, REVERT)),
        "/api/models/pull": lambda call: pull(console, call.text("tag")),
        "/api/parameters": saves(PARAMETER_KEYS, parameters),
        "/api/stt": saves(SPEECH_KEYS, speech),
        "/api/prompts": saves(PROMPT_KEYS, prompts),
    }
    return get, post
