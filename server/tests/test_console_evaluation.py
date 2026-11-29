"""`autobot_server.console.evaluation`: the evaluation as a subprocess, and its reports side by side (IC-17, IC-18)."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.console import evaluation
from autobot_server.console.app import BadRequest, Conflict, ConsoleApp
from autobot_server.console.evaluation import (
    BUSY,
    EvalEvents,
    Evaluation,
    Runner,
    reports,
    side_by_side,
)
from autobot_server.console.playground import CONFIRM
from autobot_server.console.server_link import LinkError
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import StoreError
from tests.server_fakes import FakeClock
from tests.test_console_screens import HOST, PORT, Desk

LINES = [
    "measuring profile tuned (qwen3:8b) on 60 utterances...\n",
    "route accuracy: 95.0% of 60 (agent, mode and parameters: 90.0%)\n",
    "report: run/server-eval-tuned.json\n",
]


class FakeProcess:
    """A subprocess that prints `lines` and exits with `status`."""

    def __init__(self, lines: Sequence[str], status: int = 0):
        self.stdout = list(lines)
        self.status = status
        self.terminated = False
        self.waited = False

    def wait(self) -> int:
        self.waited = True
        return self.status

    def poll(self) -> int | None:
        return self.status if self.waited or self.terminated else None

    def terminate(self) -> None:
        self.terminated = True


class FakeSpawn:
    """Starts a `FakeProcess` and keeps the arguments it was started with."""

    def __init__(self, lines: Sequence[str] = LINES, status: int = 0):
        self.lines = lines
        self.status = status
        self.started: list[list[str]] = []
        self.processes: list[FakeProcess] = []
        self.error: OSError | None = None

    def __call__(self, arguments: Sequence[str]) -> FakeProcess:
        self.started.append(list(arguments))
        if self.error is not None:
            raise self.error
        self.processes.append(FakeProcess(self.lines, self.status))
        return self.processes[-1]


class Bench:
    """An Evaluation screen on a `Desk`, with a fake subprocess."""

    def __init__(self, root: Path, **candidate: Any) -> None:
        self.desk = Desk(root)
        self.desk.candidate("tuned", **candidate)
        self.spawn = FakeSpawn()
        self.runner = Runner(
            self.spawn, python=lambda: "/checkout/.venv-server/bin/python"
        )
        self.evaluation = Evaluation(
            console=self.desk.console, link=self.desk.link, runner=self.runner
        )

    def run(self, name: str = "tuned", **more: Any) -> Response:
        return self.evaluation.run({"profile": name, **more})


def events(response: Response) -> list[tuple[str, dict[str, Any]]]:
    assert not isinstance(response.body, bytes)
    found = []
    for chunk in response.body:
        name, data = chunk.decode("utf-8").strip().split("\n", 1)
        found.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return found


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


# --- running it -----------------------------------------------------------------------------


def test_the_subprocesss_lines_arrive_as_events_and_then_its_end(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    response = bench.run()
    assert dict(response.headers)["Content-Type"] == "text/event-stream"
    assert bench.spawn.started == [
        [
            "/checkout/.venv-server/bin/python",
            "-m",
            "autobot_server.eval",
            "--profile",
            "tuned",
        ]
    ]
    found = events(response)
    # Three lines, three events; then the end, with the exit status.
    assert [(name, data.get("text")) for name, data in found[:3]] == [
        ("line", line.rstrip("\n")) for line in LINES
    ]
    assert found[3:] == [("done", {"profile": "tuned", "exit_status": 0})]
    # The run is over: the runner is free, and nothing was held for it.
    assert bench.runner.running is False
    assert (bench.desk.link.holds, bench.desk.link.releases) == (0, 0)
    assert bench.spawn.processes[0].terminated is False


def test_a_second_run_is_refused_while_the_first_is_open(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    first = bench.run()
    assert bench.runner.running is True
    with pytest.raises(Conflict) as refused:
        bench.run()
    assert str(refused.value) == BUSY == "an evaluation is running"
    assert len(bench.spawn.started) == 1
    assert bench.evaluation.screen()["running"] is True
    events(first)
    # Once the first has ended, another may start.
    assert bench.runner.running is False
    assert events(bench.run())[-1][0] == "done"


def test_closing_the_request_stops_the_evaluation_and_frees_the_runner(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    response = bench.run()
    assert isinstance(response.body, EvalEvents)
    next(response.body)
    response.body.close()
    process = bench.spawn.processes[0]
    assert process.terminated is True and bench.runner.running is False
    assert list(response.body) == []
    response.body.close()
    # A run that ended by itself is not terminated.
    again = bench.run()
    events(again)
    assert bench.spawn.processes[1].terminated is False


def test_a_failed_evaluation_says_its_exit_status(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    bench.spawn.lines = ["no profile named tuned: [[server.profiles]] has none\n"]
    bench.spawn.status = 1
    found = events(bench.run())
    assert found[-1] == ("done", {"profile": "tuned", "exit_status": 1})
    bench.spawn.error = FileNotFoundError(2, "No such file or directory")
    with pytest.raises(StoreError, match="cannot start the evaluation: No such file"):
        bench.run()
    assert bench.runner.running is False


def test_a_profile_that_displaces_the_running_model_is_confirmed_and_held(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, context=10240)
    assert body_of(bench.run()) == {"confirm": CONFIRM}
    assert bench.spawn.started == [] and bench.desk.link.holds == 0
    assert bench.runner.running is False
    response = bench.run(confirmed=True)
    # Held while it runs, released when it ends.
    assert (bench.desk.link.holds, bench.desk.link.releases) == (1, 0)
    assert events(response)[-1][0] == "done"
    assert (bench.desk.link.holds, bench.desk.link.releases) == (1, 1)
    # The installed profile is measured without a hold.
    assert events(bench.run("default"))[-1][0] == "done"
    assert bench.desk.link.holds == 1
    # A stopped run gives the hold back too.
    stopped = bench.run(confirmed=True)
    assert isinstance(stopped.body, EvalEvents)
    stopped.body.close()
    assert (bench.desk.link.holds, bench.desk.link.releases) == (2, 2)


def test_a_hold_the_server_refuses_starts_nothing(tmp_path: Path) -> None:
    bench = Bench(tmp_path, context=10240)
    bench.desk.link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering: refused"
    )
    with pytest.raises(LinkError):
        bench.run(confirmed=True)
    assert bench.spawn.started == [] and bench.runner.running is False


def test_only_a_profile_there_is_can_be_measured(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    with pytest.raises(StoreError, match="no profile named nobody"):
        bench.run("nobody")
    for body in ({}, {"profile": ""}, {"profile": 3}):
        with pytest.raises(BadRequest, match="must name the profile to measure"):
            bench.evaluation.run(body)
    # A name is never a flag: it is one argument after --profile.
    bench.desk.store.copy("default", "x")
    assert bench.spawn.started == []


def test_the_interpreter_is_the_servers_venvs_when_there_is_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        evaluation, "resolve_checkout_path", lambda path: tmp_path / path
    )
    assert evaluation.interpreter() == sys.executable
    python = tmp_path / ".venv-server" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    assert evaluation.interpreter() == str(python)


# --- the reports ------------------------------------------------------------------------------


def test_two_reports_are_tabulated_with_the_favoured_one_marked(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    bench.desk.report("default")
    better = {
        "accuracy": 0.97,
        "exact": 0.95,
        "json_validity": 1.0,
        "seconds": {"median": 0.5, "p95": 1.0, "max": 1.2},
        "within_budget": True,
    }
    # The better router hears worse: the speech figure is shown, and is not the mark.
    worse_heard = {
        "word_error_rate": 0.4,
        "seconds": {"median": 0.6, "p95": 0.7, "max": 0.7},
    }
    bench.desk.report("tuned", route=better, stt=worse_heard)
    (tmp_path / "run" / "server-eval-broken.json").write_text(
        "not json", encoding="utf-8"
    )
    (tmp_path / "run" / "notes.json").write_text("{}", encoding="utf-8")
    shown = bench.evaluation.screen()
    rows = shown["reports"]
    assert [row["profile"] for row in rows] == ["default", "tuned"]
    first, second = rows
    assert (first["favoured"], second["favoured"]) == (False, True)
    assert (second["right_agent"], second["exact"]) == (0.97, 0.95)
    assert (second["route_json_validity"], second["chat_json_validity"]) == (1.0, 1.0)
    assert second["route_seconds"] == {"median": 0.5, "p95": 1.0, "max": 1.2}
    assert second["chat_first_token_seconds"] == {"median": 0.5, "p95": 0.8, "max": 0.9}
    assert second["route_within_budget"] and second["chat_within_budget"]
    # The speech figures are present in both, and the worse one is on the marked row.
    assert (first["word_error_rate"], second["word_error_rate"]) == (0.05, 0.4)
    assert second["stt_seconds"]["median"] == 0.6
    # Each report says what it measured.
    assert (
        second["settings"]["name"] == "tuned"
        and second["file"] == "server-eval-tuned.json"
    )
    assert "IS-26" in shown["criterion"]
    assert shown["budgets"] == {
        "route_seconds": 1.5,
        "chat_first_token_seconds": 2.0,
        "tts_first_audio_seconds": 0.3,
        "tts_real_time_factor": 0.25,
    }
    assert [profile["name"] for profile in shown["profiles"]] == ["default", "tuned"]


def test_a_report_over_the_budget_is_never_the_favoured_one(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    slow = {"accuracy": 1.0, "exact": 1.0, "json_validity": 1.0, "within_budget": False}
    bench.desk.report("tuned", route=slow, stt=None)
    (row,) = side_by_side(reports(tmp_path / "run"))
    assert row["favoured"] is False and row["route_within_budget"] is False
    # A report without a speech measurement has none to show.
    assert row["word_error_rate"] is None and row["stt_seconds"] == {}
    assert row["route_seconds"] == {}
    assert reports(tmp_path / "nowhere") == [] and side_by_side([]) == []
    # A report of a model, measured without a profile, is listed by its model.
    bench.desk.report("default", profile=None)
    assert side_by_side(reports(tmp_path / "run"))[0]["profile"] == ""


def test_the_evaluation_is_reached_through_the_dispatch(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    get, post = evaluation.routes(bench.evaluation)
    sessions = Sessions()
    app = ConsoleApp(
        PORT,
        get=get,
        post=post,
        sessions=sessions,
        log=lambda line: None,
        clock=FakeClock(),
    )
    session = sessions.start()
    page = {
        **HOST,
        "Origin": f"http://127.0.0.1:{PORT}",
        "Cookie": f"console={session.id}",
        "X-Console-Token": session.token,
    }
    assert app.handle("GET", "/api/evaluation", HOST, b"").status == 200
    body = json.dumps({"profile": "tuned"}).encode("utf-8")
    first = app.handle("POST", "/api/evaluation/run", page, body)
    assert first.status == 200 and not isinstance(first.body, bytes)
    # A second request while the first is open is 409, in one line.
    second = app.handle("POST", "/api/evaluation/run", page, body)
    assert second.status == 409
    assert body_of(second) == {"error": "an evaluation is running"}
    list(first.body)
    assert app.handle("POST", "/api/evaluation/run", HOST, body).status == 403
    assert app.handle("GET", "/api/evaluation/run", HOST, b"").status == 405


# --- Mother's voice beside the criterion (MV-8) -------------------------------------------

TTS = {
    "model": "kokoro-82m",
    "voice": "af_heart",
    "first_audio_seconds": {"median": 0.08, "p95": 0.1, "max": 0.1},
    "real_time_factor": {"median": 0.05, "p95": 0.06, "max": 0.06},
    "under_load": {
        "first_audio_seconds": {"median": 0.15, "p95": 0.22, "max": 0.25},
        "real_time_factor": {"median": 0.1, "p95": 0.14, "max": 0.15},
    },
    "budget": {"first_audio_seconds": 0.3, "real_time_factor": 0.25},
    "within_budget": True,
    "voices": {"bf_emma": 0.09},
}


def test_the_voices_figures_are_columns_of_the_table_and_not_the_mark(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    bench.desk.report("default")
    bench.desk.report("tuned", tts={**TTS, "listening": {"passed": True}})
    shown = bench.evaluation.screen()
    plain, voiced = shown["reports"]
    assert voiced["tts_voice"] == "af_heart"
    # The figures while a chat streams: what MV-7 is held against.
    assert voiced["tts_first_audio_seconds"] == {
        "median": 0.15,
        "p95": 0.22,
        "max": 0.25,
    }
    assert voiced["tts_real_time_factor"]["p95"] == 0.14
    assert (
        voiced["tts_within_budget"] is True and voiced["tts_listening_passed"] is True
    )
    # A report with no voice measured has none to show.
    assert (plain["tts_voice"], plain["tts_first_audio_seconds"]) == ("", {})
    assert plain["tts_within_budget"] is None and plain["tts_listening_passed"] is None
    # The budgets are shown, and the note says the figures are beside the criterion.
    assert shown["budgets"]["tts_first_audio_seconds"] == 0.3
    assert shown["budgets"]["tts_real_time_factor"] == 0.25
    assert "beside the criterion" in shown["note"]
    # A voice over its budget does not unmark the favoured report.
    slow = {**TTS, "within_budget": False}
    bench.desk.report("tuned", tts=slow)
    rows = side_by_side(reports(tmp_path / "run"))
    assert [row["favoured"] for row in rows].count(True) == 1
    assert rows[1]["tts_within_budget"] is False
