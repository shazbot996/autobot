"""`autobot_server.console.screens`: what each screen shows and changes (IC-9, IC-11 to IC-15, IC-26)."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.config import ServerSettings, checkout_root
from autobot_server.console import explain, screens
from autobot_server.console.app import BadRequest, ConsoleApp
from autobot_server.console.server_link import LinkError
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import ProfileStore, StoreError
from autobot_server.ollama import Ollama
from autobot_server.profiles import (
    DEFAULT_FORMAT_TEXT,
    Profile,
    Sampling,
    find,
    first_profile,
)
from autobot_server.route import ROUTE_SYSTEM
from tests.server_fakes import (
    FakeCommand,
    FakeOllamaHttp,
    FakeServerLink,
    model_dir,
)

SHIPPED = checkout_root() / "config" / "autobot.toml"
PORT = 8301
HOST = {"Host": f"127.0.0.1:{PORT}"}

SYSTEMCTL = (
    "Environment=OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NUM_PARALLEL=1 "
    '"OLLAMA_ORIGINS=a b"\n'
    "ActiveState=active\n"
    "FragmentPath=/etc/systemd/system/ollama.service\n"
)
TAGS = {
    "models": [
        {
            "name": "qwen3:8b",
            "size": 5225388164,
            "details": {
                "family": "qwen3",
                "parameter_size": "8.2B",
                "quantization_level": "Q4_K_M",
            },
        },
        {"name": "qwen3:14b", "size": 9276198565, "details": {"family": "qwen3"}},
    ]
}
PS = {"models": [{"name": "qwen3:8b", "size_vram": 6651000000}]}
SHOW = {"parameters": "temperature 0.6\ntop_k 20\ntop_p 0.95\nrepeat_penalty 1\n"}
PULL = [
    {"status": "pulling a3de86cd1c13", "total": 5225374720, "completed": 0},
    {"status": "pulling a3de86cd1c13", "total": 5225374720, "completed": 1048576},
    {"status": "success"},
]


@dataclass
class Desk:
    """A console on fakes, over a copy of the shipped configuration file."""

    root: Path
    link: FakeServerLink = field(default_factory=FakeServerLink)
    command: FakeCommand = field(default_factory=lambda: FakeCommand(SYSTEMCTL))

    def __post_init__(self) -> None:
        path = self.root / "autobot.toml"
        shutil.copy(SHIPPED, path)
        model_dir(self.root / "models" / "faster-whisper")
        model_dir(self.root / "models" / "faster-whisper", name="small.en")
        self.http = FakeOllamaHttp(
            {"/api/tags": TAGS, "/api/ps": PS, "/api/show": SHOW, "/api/pull": PULL}
        )
        self.store = ProfileStore(
            path,
            cache_type=lambda: screens.cache_type(self.command),
            models_root=self.root,
        )
        self.console = screens.Console(
            store=self.store,
            link=self.link,
            ollama=Ollama("http://127.0.0.1:11434", "qwen3:8b", 8192, opener=self.http),
            run_command=self.command,
            report_path=lambda name: self.root / "run" / f"server-eval-{name}.json",
            address="http://127.0.0.1:8301/",
        )

    def profile(self, name: str) -> Profile:
        found = find(self.store.load(), name)
        assert found is not None
        return found

    def report(self, name: str, **changes: Any) -> None:
        """Write an evaluation report for the profile `name`, as it is now."""
        data: dict[str, Any] = {
            "model": self.profile(name).model,
            "at": "2026-11-28T15:00:00-05:00",
            "profile": asdict(self.profile(name)),
            "route": {
                "accuracy": 0.95,
                "exact": 0.9,
                "json_validity": 1.0,
                "seconds": {"median": 0.4, "p95": 0.9, "max": 1.1},
                "within_budget": True,
            },
            "chat": {
                "json_validity": 1.0,
                "first_token_seconds": {"median": 0.5, "p95": 0.8, "max": 0.9},
                "within_budget": True,
            },
            "stt": {
                "word_error_rate": 0.05,
                "seconds": {"median": 0.3, "p95": 0.4, "max": 0.4},
            },
        }
        data.update(changes)
        path = self.root / "run" / f"server-eval-{name}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def candidate(self, name: str = "tuned", **values: Any) -> None:
        """Make the first profile, install it, and copy it as the candidate `name`."""
        screens.make_first(self.console)
        screens.confirm(self.console, screens.INSTALL)
        screens.copy_profile(self.console, "default", name)
        if values:
            screens.edit_candidate(self.console, values, frozenset(values))


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


# --- Profiles (IC-9) ---------------------------------------------------------------------


def test_with_no_profile_the_first_copies_the_servers_settings(desk: Desk) -> None:
    shown = screens.profiles(desk.console)
    assert shown["profiles"] == [] and shown["can_make_first"] is True
    assert (shown["installed"], shown["previous"], shown["candidate"]) == ("", "", "")
    assert shown["running"] == "the [server] settings (no profile installed)"
    assert not shown["can_install"] and not shown["can_revert"]
    made = screens.make_first(desk.console)
    (row,) = made["profiles"]
    assert (row["name"], row["model"], row["context"]) == ("default", "qwen3:8b", 8192)
    assert row["candidate"] and not row["installed"]
    assert row["complaints"] == [] and row["marks"] == []
    first = desk.profile("default")
    assert first == first_profile(desk.store.load(), "default")
    assert (first.route_prompt, first.format_text) == (
        ROUTE_SYSTEM,
        DEFAULT_FORMAT_TEXT,
    )
    assert first.route == Sampling() and first.stt.beam_size == 5
    # Nothing is installed by making it, and the server was not asked to reload.
    assert made["installed"] == "" and made["can_install"] and desk.link.reloads == 0
    with pytest.raises(StoreError, match="there are profiles already"):
        screens.make_first(desk.console)


def test_a_copy_is_made_the_candidate(desk: Desk) -> None:
    desk.candidate("tuned")
    shown = screens.profiles(desk.console)
    assert [row["name"] for row in shown["profiles"]] == ["default", "tuned"]
    assert (shown["installed"], shown["candidate"]) == ("default", "tuned")
    back = screens.set_candidate(desk.console, "default")
    assert back["candidate"] == "default" and not back["can_install"]
    with pytest.raises(StoreError, match="no profile named nobody"):
        screens.set_candidate(desk.console, "nobody")


def test_an_install_is_confirmed_then_written_and_reloaded(desk: Desk) -> None:
    desk.candidate("tuned", stt_model="models/faster-whisper/small.en")
    desk.report("default")
    reloads = desk.link.reloads
    confirmation = screens.confirmation(desk.console, screens.INSTALL)
    assert (confirmation["target"], confirmation["installed"]) == ("tuned", "default")
    assert confirmation["after"] == {
        "installed": "tuned",
        "previous": "default",
        "candidate": "tuned",
    }
    # The candidate was never measured, and it names another speech model.
    assert confirmation["lines"] == [
        "the candidate has no report",
        screens.RELOADS_SPEECH,
    ]
    assert screens.RELOADS_SPEECH == (
        "this install reloads the speech model: the NUC transcribes with tiny.en "
        "until stt is ready"
    )
    assert (
        confirmation["reloads_speech"] is True and confirmation["can_confirm"] is True
    )
    assert confirmation["reports"]["target"] is None
    assert confirmation["reports"]["installed"]["route"]["exact"] == 0.9
    assert "IS-26" in confirmation["criterion"]
    # Looking changed nothing.
    assert desk.store.load().profile == "default" and desk.link.reloads == reloads
    desk.link.reloaded = ["stt", "route", "chat"]
    answer = screens.confirm(desk.console, screens.INSTALL)
    settings = desk.store.load()
    assert (settings.profile, settings.previous_profile) == ("tuned", "default")
    assert desk.link.reloads == reloads + 1
    assert answer == {
        "action": "install",
        "installed": "tuned",
        "previous": "default",
        "candidate": "tuned",
        "reloaded": ["stt", "route", "chat"],
        "warning": "",
    }
    with pytest.raises(StoreError, match="is the installed profile already"):
        screens.confirm(desk.console, screens.INSTALL)


def test_a_revert_swaps_the_installed_and_the_previous_back(desk: Desk) -> None:
    desk.candidate("tuned")
    screens.confirm(desk.console, screens.INSTALL)
    reloads = desk.link.reloads
    confirmation = screens.confirmation(desk.console, screens.REVERT)
    assert confirmation["target"] == "default"
    assert confirmation["after"]["installed"] == "default"
    assert confirmation["after"]["previous"] == "tuned"
    # The two differ in nothing the speech model loads with.
    assert confirmation["reloads_speech"] is False
    screens.confirm(desk.console, screens.REVERT)
    settings = desk.store.load()
    assert (settings.profile, settings.previous_profile) == ("default", "tuned")
    assert settings.candidate_profile == "tuned"
    assert desk.link.reloads == reloads + 1
    # A second revert swaps them again.
    screens.confirm(desk.console, screens.REVERT)
    assert desk.store.load().profile == "tuned"


def test_the_first_install_can_be_taken_back_to_no_profile(desk: Desk) -> None:
    screens.make_first(desk.console)
    with pytest.raises(StoreError, match="nothing to revert"):
        screens.confirm(desk.console, screens.REVERT)
    screens.confirm(desk.console, screens.INSTALL)
    confirmation = screens.confirmation(desk.console, screens.REVERT)
    assert confirmation["target"] == ""
    assert confirmation["lines"] == [
        "this goes back to no profile: the server runs on its [server] settings"
    ]
    screens.confirm(desk.console, screens.REVERT)
    settings = desk.store.load()
    assert (settings.profile, settings.previous_profile) == ("", "default")


def test_the_confirmation_says_what_the_report_lacks(desk: Desk) -> None:
    desk.candidate("tuned")
    desk.report("tuned")
    assert screens.confirmation(desk.console, screens.INSTALL)["lines"] == []
    summary = screens.confirmation(desk.console, screens.INSTALL)["reports"]["target"]
    assert summary["stt"] == {
        "word_error_rate": 0.05,
        "seconds": {"median": 0.3, "p95": 0.4, "max": 0.4},
    }
    slow = {"accuracy": 1.0, "exact": 1.0, "json_validity": 1.0, "within_budget": False}
    desk.report("tuned", route=slow, stt=None)
    assert screens.confirmation(desk.console, screens.INSTALL)["lines"] == [
        "the candidate's report fails IS-26's criterion",
        "the report has no speech-to-text measurement",
    ]
    # A report of other settings than the candidate has now says so.
    desk.report("tuned")
    screens.edit_candidate(
        desk.console, {"chat_temperature": 0.9}, screens.PARAMETER_KEYS
    )
    assert screens.confirmation(desk.console, screens.INSTALL)["lines"] == [
        "the candidate's report measured other settings than it has now"
    ]
    # A report file that is not a report is no report.
    (desk.root / "run" / "server-eval-tuned.json").write_text("{}", encoding="utf-8")
    assert screens.confirmation(desk.console, screens.INSTALL)["lines"] == [
        "the candidate has no report"
    ]


def test_marks_are_shown_and_a_refusal_stops_the_install(desk: Desk) -> None:
    desk.candidate("tuned", chat_temperature=1.5)
    confirmation = screens.confirmation(desk.console, screens.INSTALL)
    assert confirmation["marks"] == [
        "chat Temperature 1.5 is outside its safe range, 0 to 1"
    ]
    assert confirmation["can_confirm"] is True
    # The speech model goes away from the disk: the profile is now refused.
    shutil.rmtree(desk.root / "models" / "faster-whisper" / "large-v3-turbo")
    confirmation = screens.confirmation(desk.console, screens.INSTALL)
    assert confirmation["can_confirm"] is False
    assert "make server-fetch-models" in confirmation["complaints"][0]
    with pytest.raises(StoreError, match="the profile tuned is refused"):
        screens.confirm(desk.console, screens.INSTALL)
    assert desk.store.load().profile == "default"


def test_an_install_the_server_does_not_reload_says_so(desk: Desk) -> None:
    desk.candidate("tuned")
    desk.link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering: refused"
    )
    answer = screens.confirm(desk.console, screens.INSTALL)
    assert desk.store.load().profile == "tuned"
    assert answer["reloaded"] == []
    assert answer["warning"].startswith(
        "the names are written, but the server did not reload"
    )
    assert answer["warning"].endswith("It runs this profile from its next start.")


def test_an_action_that_is_neither_is_refused(desk: Desk) -> None:
    with pytest.raises(BadRequest, match="the action is install or revert"):
        screens.confirmation(desk.console, "delete")
    with pytest.raises(StoreError, match="no candidate profile to install"):
        screens.confirmation(desk.console, screens.INSTALL)


# --- Status and Models (IC-12) -------------------------------------------------------------


def test_status_shows_the_jobs_the_card_the_names_and_the_hold(desk: Desk) -> None:
    desk.candidate("tuned")
    desk.link.health_body["hold"] = "held by the console"
    desk.link.health_body["jobs"]["route"] = {
        "ready": False,
        "model": "qwen3:8b",
        "reason": "held by the console",
    }
    shown = screens.status(desk.console)
    assert shown["server"]["up"] is True and shown["server"]["contract"] == "1.2"
    assert [job["name"] for job in shown["jobs"]] == ["stt", "route", "chat", "tts"]
    assert shown["jobs"][1] == {
        "name": "route",
        "ready": False,
        "model": "qwen3:8b",
        "reason": "held by the console",
    }
    assert shown["hold"] == "held by the console"
    assert shown["loaded"] == [{"name": "qwen3:8b", "vram_mib": 6343}]
    assert shown["gpu"] == {"used_mib": 7650, "free_mib": 3360}
    assert [part["mib"] for part in shown["budget"]] == [
        2560,
        512,
        5120,
        1536,
        1024,
        10752,
    ]
    assert shown["budget"][1]["part"] == "text-to-speech"
    assert shown["budget"][-1]["part"] == "total"
    assert (shown["installed"], shown["previous"], shown["candidate"]) == (
        "default",
        "",
        "tuned",
    )
    assert shown["address"] == "http://127.0.0.1:8301/"


def test_status_still_draws_when_the_server_or_ollama_is_away(desk: Desk) -> None:
    desk.link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering: refused"
    )
    desk.http.answers.pop("/api/ps")
    shown = screens.status(desk.console)
    assert shown["server"] == {
        "up": False,
        "error": "the server at http://127.0.0.1:8300 is not answering: refused",
    }
    assert shown["jobs"] == [] and shown["gpu"] is None
    assert shown["runtime_error"] == "the runtime refused /api/ps: 404 not found"


def test_models_lists_what_ollama_holds_and_whether_each_fits(desk: Desk) -> None:
    shown = screens.models(desk.console)
    assert (shown["context"], shown["cache_type"]) == (8192, "f16")
    assert shown["judged_for"] == "the [server] settings"
    small, big = shown["models"]
    assert small == {
        "name": "qwen3:8b",
        "size_bytes": 5225388164,
        "size_mib": 4983,
        "family": "qwen3",
        "parameter_size": "8.2B",
        "quantization": "Q4_K_M",
        "fits": True,
        "in_use": True,
        "remove_command": "ollama rm qwen3:8b",
    }
    assert (big["name"], big["fits"], big["in_use"]) == ("qwen3:14b", False, False)
    # It is judged at the candidate's context and the service's cache type.
    desk.command.output = SYSTEMCTL.replace(
        "OLLAMA_NUM_PARALLEL=1", "OLLAMA_KV_CACHE_TYPE=q8_0"
    )
    desk.candidate("wide", context=16384)
    wide = screens.models(desk.console)
    assert (wide["context"], wide["cache_type"], wide["judged_for"]) == (
        16384,
        "q8_0",
        "wide",
    )
    assert wide["models"][0]["fits"] is True
    desk.http.error = OSError("refused")
    assert screens.models(desk.console)["error"].startswith("the runtime at")


def test_a_pull_starts_at_once_and_streams_its_progress_with_the_tag_and_the_size(
    desk: Desk,
) -> None:
    response = screens.pull(desk.console, "qwen3:8b")
    assert response.status == 200
    assert dict(response.headers)["Content-Type"] == "text/event-stream"
    assert desk.http.requests[-1] == (
        "/api/pull",
        {"model": "qwen3:8b", "stream": True},
    )
    assert not isinstance(response.body, bytes)
    events = [chunk.decode("utf-8") for chunk in response.body]
    name, data = events[0].split("\n")[:2]
    assert name == "event: progress"
    assert json.loads(data.removeprefix("data: ")) == {
        "tag": "qwen3:8b",
        "status": "pulling a3de86cd1c13",
        "total_bytes": 5225374720,
        "completed_bytes": 0,
    }
    assert (
        json.loads(events[1].split("\n")[1].removeprefix("data: "))["completed_bytes"]
        == 1048576
    )
    assert events[-1] == 'event: done\ndata: {"tag": "qwen3:8b"}\n\n'
    assert all(event.endswith("\n\n") for event in events)


def test_closing_the_request_cancels_the_pull(desk: Desk) -> None:
    response = screens.pull(desk.console, "qwen3:8b")
    assert isinstance(response.body, screens.PullEvents)
    next(response.body)
    reply = desk.http.replies[-1]
    assert not reply.closed
    response.body.close()
    assert reply.closed
    assert list(response.body) == []


def test_a_pull_ollama_refuses_ends_in_an_error_event(desk: Desk) -> None:
    desk.http.answers["/api/pull"] = [
        {"error": "pull model manifest: file does not exist"}
    ]
    response = screens.pull(desk.console, "nothing:1b")
    assert not isinstance(response.body, bytes)
    events = [chunk.decode("utf-8") for chunk in response.body]
    (only,) = events
    assert only == (
        'event: error\ndata: {"tag": "nothing:1b", "error": '
        '"the runtime failed: pull model manifest: file does not exist"}\n\n'
    )


@pytest.mark.parametrize("tag", ["", "two words", "qwen3:8b; rm -rf /", "a:b:c", "-x"])
def test_something_that_is_not_a_tag_is_never_sent_to_ollama(
    desk: Desk, tag: str
) -> None:
    with pytest.raises(BadRequest):
        screens.pull(desk.console, tag)
    assert "/api/pull" not in desk.http.paths


def test_no_screen_ever_removes_a_model_or_runs_a_changing_command(desk: Desk) -> None:
    desk.candidate("tuned")
    for screen in (
        screens.profiles,
        screens.status,
        screens.models,
        screens.service,
        screens.parameters,
        screens.speech,
        screens.prompts,
    ):
        screen(desk.console)
    pulled = screens.pull(desk.console, "qwen3:8b").body
    assert not isinstance(pulled, bytes)
    list(pulled)
    assert set(desk.http.paths) <= {"/api/tags", "/api/ps", "/api/show", "/api/pull"}
    assert not any("delete" in path or "rm" in path for path in desk.http.paths)
    # The one command the console runs is the read of Ollama's unit.
    assert set(desk.command.calls) == {screens.SERVICE_COMMAND}
    assert screens.SERVICE_COMMAND[:2] == ("systemctl", "show")
    assert not any(
        "sudo" in part or "restart" in part for part in screens.SERVICE_COMMAND
    )


# --- the Ollama service (IC-14) --------------------------------------------------------------


def test_the_service_screen_shows_the_unit_and_the_commands_it_never_runs(
    desk: Desk,
) -> None:
    shown = screens.service(desk.console)
    assert shown["active_state"] == "active"
    assert shown["fragment_path"] == "/etc/systemd/system/ollama.service"
    assert shown["environment"] == {
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_NUM_PARALLEL": "1",
        "OLLAMA_ORIGINS": "a b",
    }
    assert (shown["cache_type"], shown["cache_type_set"]) == ("f16", False)
    assert shown["commands"] == [
        "sudo systemctl edit ollama.service",
        "sudo systemctl restart ollama.service",
    ]
    assert desk.command.calls == [
        (
            "systemctl",
            "show",
            "ollama.service",
            "--property=Environment,ActiveState,FragmentPath",
        )
    ]


def test_the_cache_type_is_the_units_and_f16_without_one(desk: Desk) -> None:
    assert desk.console.cache_type() == "f16"
    desk.command.output = (
        "Environment=OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_FLASH_ATTENTION=1\n"
    )
    assert desk.console.cache_type() == "q8_0"
    assert screens.service(desk.console)["cache_type_set"] is True
    # A host without the unit, or without systemctl, is judged at the full type.
    desk.command.status, desk.command.output = 1, ""
    assert desk.console.cache_type() == "f16"
    assert screens.service(desk.console)["error"] == (
        "cannot read ollama.service: systemctl show did not answer"
    )


# --- Parameters (IC-13) ------------------------------------------------------------------------


def test_the_parameters_screen_has_eleven_rows_each_explained(desk: Desk) -> None:
    desk.candidate("tuned", chat_temperature=1.5, route_temperature=0.0)
    shown = screens.parameters(desk.console)
    rows = shown["rows"]
    assert len(rows) == 11 == len(explain.PARAMETERS)
    assert [row["setting"] for row in rows] == [
        "Model tag",
        "Context length (num_ctx)",
        "Temperature",
        "top_p",
        "top_k",
        "Repeat penalty",
        "Maximum tokens (num_predict)",
        "Thinking (think)",
        "keep_alive",
        "KV cache type (OLLAMA_KV_CACHE_TYPE)",
        "OLLAMA_NUM_PARALLEL",
    ]
    assert all(
        row["words"] and row["safe_range"] and row["takes_effect"] for row in rows
    )
    temperature = rows[2]
    assert temperature["recommended_route"].startswith("0 ")
    assert temperature["recommended_chat"].startswith("0.7 ")
    assert temperature["takes_effect"] == "per request"
    assert (temperature["route"], temperature["chat"]) == (0.0, 1.5)
    assert (temperature["route_marked"], temperature["chat_marked"]) == (False, True)
    assert (temperature["route_field"], temperature["chat_field"]) == (
        "route_temperature",
        "chat_temperature",
    )
    # The model's own default, as Ollama reports it, and what the server uses today.
    assert temperature["model_default"] == "0.6"
    assert (temperature["today_route"], temperature["today_chat"]) == (None, None)
    assert shown["marks"] == ["chat Temperature 1.5 is outside its safe range, 0 to 1"]
    assert shown["profile"] == "tuned" and shown["editable"] is True
    assert desk.http.requests[-1] == ("/api/show", {"model": "qwen3:8b"})


def test_the_shared_the_fixed_and_the_service_rows(desk: Desk) -> None:
    desk.candidate("tuned")
    shown = screens.parameters(desk.console)
    rows = {row["setting"]: row for row in shown["rows"]}
    model, context = rows["Model tag"], rows["Context length (num_ctx)"]
    assert (model["value"], model["field"], model["shared"]) == (
        "qwen3:8b",
        "model",
        True,
    )
    assert (context["value"], context["today"], context["takes_effect"]) == (
        8192,
        8192,
        "model load",
    )
    assert model["editable"] and context["editable"]
    # Read-only: fixed by IS-24 and IS-10, or the owner's to change in the unit.
    assert rows["keep_alive"]["value"] == "-1" and rows["keep_alive"]["read_only"]
    assert rows["OLLAMA_NUM_PARALLEL"]["value"] == "1"
    assert rows["OLLAMA_NUM_PARALLEL"]["read_only"]
    cache = rows["KV cache type (OLLAMA_KV_CACHE_TYPE)"]
    assert (cache["value"], cache["editable"], cache["takes_effect"]) == (
        "f16",
        False,
        "Ollama service",
    )
    assert not any(
        rows[name]["editable"] for name in ("keep_alive", "OLLAMA_NUM_PARALLEL")
    )
    assert [row["setting"] for row in shown["fixed"]] == ["format", "tools", "stream"]
    assert all(row["read_only"] for row in shown["fixed"])
    thinking = rows["Thinking (think)"]
    assert (thinking["kind"], thinking["route"], thinking["optional"]) == (
        "boolean",
        False,
        False,
    )
    assert rows["top_k"]["optional"] is True


def test_the_candidates_parameters_are_edited_through_the_store(desk: Desk) -> None:
    desk.candidate("tuned")
    changed = screens.edit_candidate(
        desk.console,
        {
            "route_temperature": 0,
            "route_max_tokens": 128,
            "chat_top_p": 0.8,
            "context": 10240,
        },
        screens.PARAMETER_KEYS,
    )
    assert changed.route == Sampling(temperature=0.0, max_tokens=128)
    assert changed.chat == Sampling(top_p=0.8) and changed.context == 10240
    assert desk.profile("tuned") == changed
    # A null takes a value back to the model's own default.
    cleared = screens.edit_candidate(
        desk.console, {"route_max_tokens": None}, screens.PARAMETER_KEYS
    )
    assert cleared.route == Sampling(temperature=0.0)
    # The installed profile was not touched, and the server was not asked anything.
    assert desk.profile("default") == first_profile(desk.store.load(), "default")
    with pytest.raises(BadRequest, match="context cannot be left unset"):
        screens.edit_candidate(desk.console, {"context": None}, screens.PARAMETER_KEYS)
    with pytest.raises(
        BadRequest, match="stt_beam_size is not a setting of this screen"
    ):
        screens.edit_candidate(
            desk.console, {"stt_beam_size": 2}, screens.PARAMETER_KEYS
        )
    with pytest.raises(BadRequest, match="route_top_k must be a whole number"):
        screens.edit_candidate(
            desk.console, {"route_top_k": 2.5}, screens.PARAMETER_KEYS
        )
    with pytest.raises(StoreError, match="context 4096 is below"):
        screens.edit_candidate(desk.console, {"context": 4096}, screens.PARAMETER_KEYS)
    with pytest.raises(StoreError, match="chat maximum tokens 2048 is above 1024"):
        screens.edit_candidate(
            desk.console, {"chat_max_tokens": 2048}, screens.PARAMETER_KEYS
        )
    assert desk.profile("tuned") == cleared


def test_only_a_candidate_that_is_neither_installed_nor_previous_is_edited(
    desk: Desk,
) -> None:
    values = {"chat_temperature": 0.9}
    with pytest.raises(StoreError, match="there is no candidate profile"):
        screens.edit_candidate(desk.console, values, screens.PARAMETER_KEYS)
    shown = screens.parameters(desk.console)
    assert shown["editable"] is False and shown["profile"] == "the [server] settings"
    assert not any(row["editable"] for row in shown["rows"])
    desk.candidate("tuned")
    screens.confirm(desk.console, screens.INSTALL)
    with pytest.raises(
        StoreError, match="the candidate tuned is the installed profile"
    ):
        screens.edit_candidate(desk.console, values, screens.PARAMETER_KEYS)
    screens.set_candidate(desk.console, "default")
    with pytest.raises(
        StoreError, match="the candidate default is the previous profile"
    ):
        screens.edit_candidate(desk.console, values, screens.PARAMETER_KEYS)
    assert "copy it" in screens.parameters(desk.console)["why_not"]


def test_marks_list_every_value_outside_its_safe_range() -> None:
    base = first_profile(ServerSettings(llm_model="qwen3:8b"), "x")
    assert explain.marks(base) == []
    wide = replace(
        base,
        route=Sampling(temperature=0.3, top_p=0.4, max_tokens=512),
        chat=Sampling(top_k=100, repeat_penalty=1.3, max_tokens=128, think=True),
        stt=replace(
            base.stt,
            beam_size=10,
            vad_threshold=0.9,
            vad_min_silence_ms=100,
            initial_prompt="word " * 80,
        ),
    )
    assert explain.marks(wide) == [
        "route top_p 0.4 is outside its safe range, 0.5 to 1",
        "route Maximum tokens (num_predict) 512 is outside its safe range, 64 to 256",
        "chat top_k 100 is outside its safe range, 10 to 40",
        "chat Repeat penalty 1.3 is outside its safe range, 1 to 1.15",
        "chat Maximum tokens (num_predict) 128 is outside its safe range, 256 to 1024",
        "speech-to-text Beam size 10 is outside its safe range, 1 to 5",
        "speech-to-text VAD speech threshold 0.9 is outside its safe range, 0.3 to 0.7",
        "speech-to-text VAD minimum silence 100 is outside its safe range, 500 to 2000",
        "speech-to-text Initial prompt is longer than a sentence or two (400 characters)",
    ]


# --- Speech-to-text (IC-26) --------------------------------------------------------------------


def test_the_speech_screen_has_ten_rows_two_of_them_read_only(desk: Desk) -> None:
    desk.candidate("tuned", stt_beam_size=8)
    shown = screens.speech(desk.console)
    rows = shown["rows"]
    assert len(rows) == 10 == len(explain.SPEECH)
    read_only = [row for row in rows if row["read_only"]]
    assert [(row["setting"], row["value"]) for row in read_only] == [
        ("Language", "en"),
        ("Temperature", "0"),
    ]
    assert not any(row["editable"] for row in read_only)
    by_field = {row["field"]: row for row in rows if not row["read_only"]}
    assert set(by_field) == screens.SPEECH_KEYS
    beam = by_field["stt_beam_size"]
    assert (beam["value"], beam["today"], beam["marked"], beam["recommended"]) == (
        8,
        5,
        True,
        "5",
    )
    assert beam["takes_effect"] == "per request"
    assert by_field["stt_model"]["takes_effect"] == "speech reload"
    assert by_field["stt_compute_type"]["takes_effect"] == "speech reload"
    assert by_field["stt_hotwords_wording"]["value"] == "Glossary: {hints}."
    assert by_field["stt_vad_filter"]["kind"] == "boolean"
    assert shown["marks"] == [
        "speech-to-text Beam size 8 is outside its safe range, 1 to 5"
    ]
    assert "no audio" in shown["note"]


def test_a_speech_setting_that_would_leave_stt_not_ready_is_refused(desk: Desk) -> None:
    desk.candidate("tuned")
    for values, line in (
        ({"stt_beam_size": 0}, "beam size 0 is below 1"),
        ({"stt_compute_type": "int8"}, "compute type 'int8' is not one of"),
        (
            {"stt_hotwords_wording": "Glossary."},
            "the hotwords wording must contain {hints}",
        ),
        ({"stt_model": "models/faster-whisper/absent"}, "is missing model.bin"),
    ):
        with pytest.raises(StoreError) as refused:
            screens.edit_candidate(desk.console, values, screens.SPEECH_KEYS)
        assert line in str(refused.value)
    changed = screens.edit_candidate(
        desk.console,
        {
            "stt_vad_filter": True,
            "stt_initial_prompt": "Commands for a home assistant.",
        },
        screens.SPEECH_KEYS,
    )
    assert changed.stt.vad_filter is True
    assert changed.stt.initial_prompt == "Commands for a home assistant."


# --- Prompts (IC-15) ---------------------------------------------------------------------------


def test_the_prompts_screen_shows_the_two_texts_and_the_nucs_prompt_whole(
    desk: Desk,
) -> None:
    desk.candidate("tuned")
    shown = screens.prompts(desk.console)
    assert shown["route_prompt"] == ROUTE_SYSTEM
    assert shown["format_text"] == DEFAULT_FORMAT_TEXT
    assert shown["editable"] is True and shown["nuc_error"] == ""
    # The route prompt as the model reads it: the agent list in place.
    preview = shown["route_preview"]
    assert "{agents}" not in preview and "- weather: " in preview
    assert "Modes: forecast." in preview and "- mother:" not in preview
    assert preview.startswith(ROUTE_SYSTEM.split("{agents}")[0])
    # The core agent's whole prompt: personality, format, the handoff list.
    core = shown["core_prompt"]
    assert '{"summary": "...", "detail": ["...", "..."]}' in core
    assert '"handoff": {"agent": "<name>"' in core and "{{" not in core
    assert "- question: " in core and "{agents}" not in core
    assert [tool["name"] for tool in shown["core_tools"]] == [
        "list_lists",
        "create_list",
        "add_item",
        "remove_item",
        "read_list",
        "get_week_context",
        "search_recipes",
        "propose_alternatives",
        "set_slot",
        "swap_slots",
        "add_experiment_recipe",
        "add_extra_item",
        "set_pantry_level",
        "pantry_query",
        "explain_plan",
    ]
    assert "does not reach the NUC" in shown["note"]


def test_the_candidates_prompts_are_edited_and_previewed(desk: Desk) -> None:
    desk.candidate("tuned")
    changed = screens.edit_candidate(
        desk.console,
        {
            "route_prompt": "Choose one:\n{agents}\n",
            "format_text": "Answer in JSON.\n{agents}\n",
        },
        screens.PROMPT_KEYS,
    )
    assert changed.route_prompt == "Choose one:\n{agents}\n"
    shown = screens.prompts(desk.console)
    assert shown["route_preview"].startswith("Choose one:\n- ")
    assert shown["core_prompt"].endswith(
        "\n\nAnswer in JSON.\n- question: " + _question(desk) + "\n"
    )
    with pytest.raises(
        StoreError, match="the route prompt must contain {agents} exactly once"
    ):
        screens.edit_candidate(
            desk.console, {"route_prompt": "No list."}, screens.PROMPT_KEYS
        )
    with pytest.raises(
        BadRequest, match="chat_temperature is not a setting of this screen"
    ):
        screens.edit_candidate(
            desk.console, {"chat_temperature": 1}, screens.PROMPT_KEYS
        )
    # The NUC's agents, routes and words were not touched by any of it (IC-20).
    assert _agents(desk.store.path) == _agents(SHIPPED)


def _agents(path: Path) -> object:
    import tomllib

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [data.get(table) for table in ("agents", "routes", "reflexes", "words")]


def _question(desk: Desk) -> str:
    from autobot_server.console import nuc_config

    agent = nuc_config.read(desk.store.path).agent("question")
    assert agent is not None
    return agent.description


# --- through the dispatch ------------------------------------------------------------------------


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


def test_every_screen_is_a_get_and_every_change_a_post_from_the_page(
    desk: Desk,
) -> None:
    get, post = screens.routes(desk.console)
    sessions = Sessions()
    app = ConsoleApp(PORT, get=get, post=post, sessions=sessions, log=lambda line: None)
    session = sessions.start()
    page = {
        **HOST,
        "Origin": f"http://127.0.0.1:{PORT}",
        "Cookie": f"console={session.id}",
        "X-Console-Token": session.token,
    }

    def send(path: str, body: object = None) -> Response:
        return app.handle("POST", path, page, json.dumps(body or {}).encode("utf-8"))

    assert set(get) == {
        "/api/profiles",
        "/api/profiles/confirmation",
        "/api/status",
        "/api/models",
        "/api/service",
        "/api/parameters",
        "/api/stt",
        "/api/prompts",
    }
    for path in get:
        if path != "/api/profiles/confirmation":
            assert app.handle("GET", path, HOST, b"").status == 200, path
    # Reading every screen wrote nothing.
    assert desk.store.path.read_bytes() == SHIPPED.read_bytes()
    assert body_of(send("/api/profiles/new"))["candidate"] == "default"
    assert send("/api/profiles/install").status == 200
    copied = body_of(send("/api/profiles/copy", {"source": "default", "name": "tuned"}))
    assert copied["candidate"] == "tuned"
    saved = send("/api/parameters", {"values": {"chat_temperature": 1.5}})
    assert body_of(saved)["rows"][2]["chat_marked"] is True
    assert (
        body_of(send("/api/stt", {"values": {"stt_beam_size": 3}}))["rows"][2]["value"]
        == 3
    )
    prompt = "Pick:\n{agents}\n"
    assert (
        body_of(send("/api/prompts", {"values": {"route_prompt": prompt}}))[
            "route_prompt"
        ]
        == prompt
    )
    looked = app.handle("GET", "/api/profiles/confirmation?action=install", HOST, b"")
    assert body_of(looked)["target"] == "tuned"
    assert body_of(send("/api/profiles/install"))["installed"] == "tuned"
    assert body_of(send("/api/profiles/revert"))["installed"] == "default"
    # The refusals arrive as one line, and a change without the page is refused.
    refused = send("/api/stt", {"values": {"stt_beam_size": 0}})
    assert refused.status == 400
    assert body_of(refused) == {
        "error": "the candidate tuned is the previous profile, which a revert installs: "
        "copy it to change it"
    }
    assert send("/api/parameters", {}).status == 400
    assert send("/api/profiles/copy", {"source": "default"}).status == 400
    assert app.handle("POST", "/api/profiles/new", HOST, b"{}").status == 403
    assert app.handle("GET", "/api/profiles/install", HOST, b"").status == 405
    pulled = send("/api/models/pull", {"tag": "qwen3:8b"})
    assert pulled.status == 200 and not isinstance(pulled.body, bytes)


# --- Mother on the console (MO-1, MO-18) -----------------------------------------------


def test_the_prompts_screen_titles_her_prompt_mother_and_draws_it_as_her_panel(
    desk: Desk,
) -> None:
    shown = screens.prompts(desk.console)
    assert shown["core"] == {"title": "Mother", "panel": "crt"}
    # Her prompt names her as Mother, and never as autobot (MO-3).
    assert shown["core_prompt"].startswith("You are Mother, the part of autobot")
    assert "You are autobot" not in shown["core_prompt"]
    # The route prompt is the router's, not hers: it carries no panel.
    assert "panel" not in {key for key in shown if key != "core"}


def test_the_status_screen_marks_the_chat_job_as_mothers_and_no_other(
    desk: Desk,
) -> None:
    jobs = {job["name"]: job for job in screens.status(desk.console)["jobs"]}
    assert (jobs["chat"]["title"], jobs["chat"]["panel"]) == ("Mother", "crt")
    # The same model routes, and that is not Mother (MO-2).
    assert "panel" not in jobs["route"] and "title" not in jobs["route"]
    assert "panel" not in jobs["stt"]


def test_a_file_without_her_says_so_by_her_name(desk: Desk) -> None:
    text = desk.store.path.read_text(encoding="utf-8")
    start = text.index("# Mother is the core agent")
    end = text.index("# The tones: what autobot plays")
    desk.store.path.write_text(text[:start] + text[end:], encoding="utf-8")
    assert screens.prompts(desk.console)["nuc_error"] == (
        "the config file defines no Mother agent"
    )
