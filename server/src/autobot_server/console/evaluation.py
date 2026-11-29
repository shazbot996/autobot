"""The Evaluation screen: `make server-eval` against a profile, and reports side by side (IC-18).

IS-26's evaluation is how the home model is chosen, and the console is where
the owner chooses it. This module runs the evaluation and reads its reports.

- **Running it.** `Runner` starts `python -m autobot_server.eval --profile
  <name>` with `.venv-server`'s interpreter, as a subprocess, and streams
  what it prints as server-sent events, a line an event. One run at a time:
  a second request while one runs is refused. Closing the request, as when
  the owner leaves the screen, stops the subprocess. The console itself
  loads no model and reads no audio: the subprocess reads the committed
  fixtures, and the console shows only its text (IC-21).
- **The hold.** A profile that displaces the model the server runs is
  confirmed, then held, first, as in the Playground (IC-17). The hold is
  released when the run ends.
- **Side by side.** `reports` reads every `run/server-eval-*.json`, and
  `side_by_side` tabulates them: right agent; agent, mode and parameters;
  JSON validity for routing and for chat; routing latency against 1.5 s;
  chat's first token against 2.0 s; the speech-to-text word error rate and
  the time a transcription took. One report is marked as the one IS-26's
  criterion favours. The speech figures are beside it for the owner to
  weigh, and are not part of that mark.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from autobot_server.app import EVENT_STREAM_TYPE, Response
from autobot_server.config import checkout_root, resolve_checkout_path
from autobot_server.console import screens
from autobot_server.console.app import BadRequest, Conflict, Route, json_answer
from autobot_server.console.playground import CONFIRM, displaces
from autobot_server.console.screens import CRITERION, event
from autobot_server.console.store import StoreError
from autobot_server.control import VENV, server_environment
from autobot_server.eval import (
    CHAT_FIRST_TOKEN_BUDGET_SECONDS,
    REPORT_NAME,
    ROUTE_BUDGET_SECONDS,
    TTS_FIRST_AUDIO_BUDGET_SECONDS,
    TTS_REAL_TIME_FACTOR_BUDGET,
    favoured,
)
from autobot_server.profiles import effective, find

EVAL_MODULE = "autobot_server.eval"
BUSY = "an evaluation is running"


class Process(Protocol):
    """A running evaluation: what it prints, and how it ends."""

    @property
    def stdout(self) -> Iterable[str] | None: ...

    def wait(self) -> int: ...

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...


# Starts a subprocess from its arguments.
type Spawn = Callable[[Sequence[str]], Process]


def interpreter() -> str:
    """`.venv-server`'s interpreter; this process's own when there is none."""
    python = resolve_checkout_path(VENV) / "bin" / "python"
    return str(python) if python.is_file() else sys.executable


def spawn(arguments: Sequence[str]) -> Process:
    """Start the evaluation, in the checkout, with the server's own environment."""
    return subprocess.Popen(
        list(arguments),
        cwd=checkout_root(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        # The NVIDIA wheels' libraries, as the server has them: the
        # evaluation loads the speech model.
        env=server_environment(os.environ, resolve_checkout_path(VENV)),
    )


class EvalEvents:
    """A running evaluation's output as server-sent events; closing it stops the run."""

    def __init__(self, name: str, process: Process, on_end: Callable[[], None]):
        self._name = name
        self._process = process
        self._lines = iter(process.stdout or ())
        self._on_end = on_end
        self._finished = False
        self._ended = False

    def __iter__(self) -> Iterator[bytes]:
        return self

    def __next__(self) -> bytes:
        if self._finished:
            self._end()
            raise StopIteration
        try:
            line = next(self._lines)
        except (StopIteration, OSError, ValueError):
            self._finished = True
            status = self._process.wait()
            return event("done", {"profile": self._name, "exit_status": status})
        return event("line", {"text": line.rstrip("\r\n")})

    def _end(self) -> None:
        if self._ended:
            return
        self._ended = True
        try:
            if self._process.poll() is None:
                self._process.terminate()
        finally:
            self._on_end()

    def close(self) -> None:
        """Stop the evaluation, when it still runs, and free the runner."""
        self._finished = True
        self._end()


class Runner:
    """Runs the evaluation of one profile at a time."""

    def __init__(self, spawn: Spawn = spawn, python: Callable[[], str] = interpreter):
        self._spawn = spawn
        self._python = python
        self._lock = threading.Lock()
        self._running = False

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def claim(self) -> None:
        """Take the runner; `Conflict` while an evaluation runs."""
        with self._lock:
            if self._running:
                raise Conflict(BUSY)
            self._running = True

    def free(self) -> None:
        with self._lock:
            self._running = False

    def start(self, name: str, on_end: Callable[[], None]) -> EvalEvents:
        """Start the evaluation of the profile `name`; the runner must be claimed.

        `on_end` runs once when the run is over, however it ends.
        """

        def ended() -> None:
            try:
                on_end()
            finally:
                self.free()

        try:
            process = self._spawn(
                [self._python(), "-m", EVAL_MODULE, "--profile", name]
            )
        except OSError as error:
            ended()
            raise StoreError(
                f"cannot start the evaluation: {error.strerror or error}"
            ) from None
        return EvalEvents(name, process, ended)


# --- the reports -----------------------------------------------------------------------


def reports(directory: Path) -> list[dict[str, Any]]:
    """Every evaluation report under `directory`, by file name; a bad file is left out."""
    found: list[dict[str, Any]] = []
    for path in sorted(directory.glob(REPORT_NAME.format(model="*"))):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and "route" in data and "chat" in data:
            found.append({**data, "file": path.name})
    return found


def _spread(part: Mapping[str, Any], key: str) -> dict[str, Any]:
    spread = part.get(key)
    return dict(spread) if isinstance(spread, dict) else {}


def side_by_side(found: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The reports as rows of one table, with the one IS-26 favours marked."""
    chosen = favoured(found)
    rows = []
    for data in found:
        route, chat, stt = data["route"], data["chat"], data.get("stt")
        profile = data.get("profile")
        tts = data.get("tts") if isinstance(data.get("tts"), dict) else None
        loaded = tts.get("under_load") if tts else None
        listening = tts.get("listening") if tts else None
        rows.append(
            {
                "file": data.get("file", ""),
                "profile": profile.get("name", "") if isinstance(profile, dict) else "",
                "model": data.get("model", ""),
                "at": data.get("at", ""),
                # The settings it measured, so a report says what it is of.
                "settings": profile if isinstance(profile, dict) else None,
                "right_agent": route.get("accuracy"),
                "exact": route.get("exact"),
                "route_json_validity": route.get("json_validity"),
                "chat_json_validity": chat.get("json_validity"),
                "route_seconds": _spread(route, "seconds"),
                "route_within_budget": bool(route.get("within_budget")),
                "chat_first_token_seconds": _spread(chat, "first_token_seconds"),
                "chat_within_budget": bool(chat.get("within_budget")),
                # Shown beside the mark, and not part of it.
                "word_error_rate": stt.get("word_error_rate")
                if isinstance(stt, dict)
                else None,
                "stt_seconds": _spread(stt, "seconds") if isinstance(stt, dict) else {},
                # Mother's voice (MV-8): beside the mark too, and not part of it.
                "tts_voice": tts.get("voice", "") if tts else "",
                "tts_first_audio_seconds": (
                    _spread(loaded, "first_audio_seconds")
                    if isinstance(loaded, dict)
                    else {}
                ),
                "tts_real_time_factor": (
                    _spread(loaded, "real_time_factor")
                    if isinstance(loaded, dict)
                    else {}
                ),
                "tts_within_budget": bool(tts.get("within_budget")) if tts else None,
                "tts_listening_passed": (
                    bool(listening.get("passed"))
                    if isinstance(listening, dict)
                    else None
                ),
                "favoured": data is chosen,
            }
        )
    return rows


@dataclass
class Evaluation:
    """The Evaluation screen, as functions of the console, the server link and a runner."""

    console: screens.Console
    link: Any
    runner: Runner

    def _directory(self) -> Path:
        return self.console.report_path("x").parent

    def screen(self) -> dict[str, Any]:
        """The profiles there are to measure, and every report, side by side."""
        settings = self.console.store.load()
        running = effective(settings)
        return {
            "profiles": [
                {
                    "name": profile.name,
                    "installed": profile.name == settings.profile,
                    "candidate": profile.name == settings.candidate_profile,
                    "displaces": displaces(profile, running),
                }
                for profile in settings.profiles
            ],
            "running": self.runner.running,
            "reports": side_by_side(reports(self._directory())),
            "criterion": CRITERION,
            "budgets": {
                "route_seconds": ROUTE_BUDGET_SECONDS,
                "chat_first_token_seconds": CHAT_FIRST_TOKEN_BUDGET_SECONDS,
                "tts_first_audio_seconds": TTS_FIRST_AUDIO_BUDGET_SECONDS,
                "tts_real_time_factor": TTS_REAL_TIME_FACTOR_BUDGET,
            },
            "confirm": CONFIRM,
            "note": (
                "The evaluation runs as a subprocess, one at a time. It reads the "
                "committed utterances and speech fixtures, never the owner's voice. "
                "The speech figures, and those of Mother's voice, are beside the "
                "criterion for you to weigh; they are not part of the mark."
            ),
        }

    def run(self, body: Mapping[str, Any]) -> Response:
        """Measure a profile; one that displaces the running model is confirmed and held first."""
        name = body.get("profile")
        if not isinstance(name, str) or not name.strip():
            raise BadRequest("the request must name the profile to measure")
        settings = self.console.store.load()
        profile = find(settings, name.strip())
        if profile is None:
            raise StoreError(f"no profile named {name.strip()}")
        needs_hold = displaces(profile, effective(settings))
        if needs_hold and body.get("confirmed") is not True:
            return json_answer({"confirm": CONFIRM})
        self.runner.claim()
        try:
            if needs_hold:
                self.link.hold()
        except BaseException:
            self.runner.free()
            raise

        def release() -> None:
            if needs_hold:
                self.link.release()

        stream = self.runner.start(profile.name, release)
        return Response(200, (("Content-Type", EVENT_STREAM_TYPE),), stream)


def routes(evaluation: Evaluation) -> tuple[dict[str, Route], dict[str, Route]]:
    """The Evaluation screen's routes: the screen, and the run."""
    get: dict[str, Route] = {
        "/api/evaluation": lambda call: json_answer(evaluation.screen()),
    }
    post: dict[str, Route] = {
        "/api/evaluation/run": lambda call: evaluation.run(call.json()),
    }
    return get, post
