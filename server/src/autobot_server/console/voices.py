"""The Voices screen: Mother's voice, listed, heard, checked and chosen (MV-18 to MV-21).

The voice Mother speaks in on the server is a setting of the profile,
`tts_voice`, with the engine's directory, `tts_model`. This screen is where
the owner manages it, on the same console that edits the other profile
settings (plan choice 14):

- **List.** The voices the server's engine offers, read by the server from
  its directory's file names, each with its time to first audio from the
  candidate's evaluation report, or "not measured". A candidate that names
  another engine is listed from that directory, and the screen says that
  hearing it needs the install (plan choice 8).
- **Preview.** One line, the committed preview line or one the owner types,
  spoken in any offered voice. The console asks the server's admin `speak`
  on loopback and relays the WAV to the browser; the typed line is held
  only in that request and is never logged or written (MV-20).
- **Check.** The blind listening check of MV-7: five pairs, the candidate's
  voice against the NUC's Lessac, played from the page with two unlabelled
  buttons (`autobot_server.console.listening`). The last answer writes the
  result into the candidate's evaluation report, `tts.listening`.
- **Choose.** Sets the voice on the candidate profile. It takes effect on
  the server only through the Profiles screen's install, which refuses a
  voice that has not passed MV-7 (plan choice 9).

The screen is Mother's (MV-21): its title is hers, and the voice in use and
the candidate's are drawn in her CRT panel. Every answer here is JSON for
the page to draw, or a WAV for it to play; the page decides nothing (IC-23).
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from autobot_server.app import Response
from autobot_server.config import resolve_checkout_path
from autobot_server.console import explain, nuc_config, screens
from autobot_server.console.app import BadRequest, Call, Route, json_answer
from autobot_server.console.listening import (
    CANDIDATE,
    LESSAC,
    LESSAC_MODEL,
    NEEDED,
    PAIRS,
    Check,
    ListeningError,
    lessac_wav,
)
from autobot_server.console.playground import SHARED_NOTE
from autobot_server.console.server_link import LinkError
from autobot_server.console.store import StoreError
from autobot_server.contract import TTS_TEXT_CHARS
from autobot_server.eval import SENTENCES, EvalError, load_sentences
from autobot_server.profiles import effective, find, offered_voices
from autobot_server.tts import PREVIEW_LINE

WAV_TYPE = "audio/wav"
# The keys of a profile this screen may set.
VOICE_KEYS = frozenset({"tts_model", "tts_voice"})

NOT_MEASURED = "not measured"
NEEDS_INSTALL = (
    "the candidate names another engine than the server runs: its voices are "
    "listed from its directory, and hearing one needs the install"
)
NO_CANDIDATE_VOICE = "the candidate has no voice chosen: choose one first"
NO_REPORT = (
    "the candidate has no evaluation report yet: measure it on the Evaluation "
    "screen first, so that the check's result has a report to go into"
)
NO_TTS_IN_REPORT = (
    "the candidate's report has no text-to-speech measurement of this voice: "
    "measure the candidate again on the Evaluation screen"
)
NO_CHECK = "no listening check is running: start one"


class VoiceLink(Protocol):
    """What the screen needs of the server: its voices, and a line spoken."""

    def voices(self) -> dict[str, Any]: ...

    def speak(self, text: str, voice: str) -> bytes: ...


def _lessac(text: str) -> bytes:
    return lessac_wav(text, resolve_checkout_path(LESSAC_MODEL))


def _sentences() -> list[str]:
    try:
        return load_sentences(resolve_checkout_path(SENTENCES))
    except EvalError as error:
        raise StoreError(str(error)) from None


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def wav_answer(audio: bytes) -> Response:
    """A WAV for the page to play from memory; never cached."""
    return Response(
        200, (("Content-Type", WAV_TYPE), ("Cache-Control", "no-store")), audio
    )


@dataclass
class Voices:
    """The Voices screen, as functions of the console and the server link."""

    console: screens.Console
    link: VoiceLink
    # The NUC's piper voice of Mother, rendered in this process, in memory.
    lessac: Callable[[str], bytes] = _lessac
    sentences: Callable[[], list[str]] = _sentences
    rng: random.Random = field(default_factory=random.Random)
    now: Callable[[], str] = _now
    # The directory the engines are looked for under; the checkout's when None.
    models_root: Path | None = None
    # The listening check under way: in memory only (plan choice 12).
    check: Check | None = None

    # --- the screen -------------------------------------------------------------

    def screen(self) -> dict[str, Any]:
        settings = self.console.store.load()
        running = effective(settings)
        candidate = find(settings, settings.candidate_profile)
        editable, why_not = screens._editable(settings)
        engine: dict[str, Any] = {}
        server_error = ""
        try:
            engine = self.link.voices()
        except LinkError as error:
            server_error = str(error)
        offered = [str(name) for name in engine.get("voices", [])]
        same_engine = candidate is None or candidate.tts.model == running.tts.model
        listed = offered
        if candidate is not None and not same_engine:
            # Another engine: read from its directory's names, no model loaded.
            listed = list(offered_voices(candidate.tts.model, self.models_root))
        report = (
            screens._read_report(self.console, candidate.name) if candidate else None
        )
        tts = report.get("tts") if isinstance(report, dict) else None
        times = _times(tts) if isinstance(tts, dict) else {}
        chosen = candidate.tts.voice if candidate else ""
        return {
            "title": nuc_config.MOTHER_TITLE,
            "installed": {
                "profile": running.name or "the [server] settings",
                "model": running.tts.model,
                "voice": str(engine.get("voice", running.tts.voice)),
                "engine": str(engine.get("model", "")),
                "panel": nuc_config.MOTHER_PANEL,
            },
            "candidate": None
            if candidate is None
            else {
                "profile": candidate.name,
                "model": candidate.tts.model,
                "voice": chosen,
                "panel": nuc_config.MOTHER_PANEL,
                "same_engine": same_engine,
            },
            "editable": editable is not None,
            "why_not": why_not,
            "voices": [
                {
                    "voice": name,
                    "first_audio_seconds": times.get(name),
                    "measured": (
                        f"{times[name]:g} s to first audio"
                        if name in times
                        else NOT_MEASURED
                    ),
                    "installed": name == running.tts.voice,
                    "chosen": name == chosen,
                    # A voice of another engine cannot be heard before the install.
                    "can_preview": name in offered,
                }
                for name in listed
            ],
            "needs_install": "" if same_engine else NEEDS_INSTALL,
            "server_error": server_error,
            "preview_line": PREVIEW_LINE,
            "text_chars": TTS_TEXT_CHARS,
            "listening": tts.get("listening") if isinstance(tts, dict) else None,
            "check": self._check_shown(),
            "check_rule": (
                f"The listening check plays {PAIRS} pairs: the candidate's voice and "
                f"the NUC's {LESSAC}, in an order you are not told. The voice passes "
                f"when you prefer it in at least {NEEDED}."
            ),
            "explanations": [screens._row(row) for row in explain.VOICE],
            "complaints": (
                self.console.store.complaints(candidate, settings) if candidate else []
            ),
            "note": SHARED_NOTE,
        }

    def _check_shown(self) -> dict[str, Any] | None:
        check = self.check
        if check is None:
            return None
        return {
            "voice": check.voice,
            "pairs": check.shown(),
            "complete": check.complete,
        }

    # --- preview (MV-20) ----------------------------------------------------------

    def preview(self, body: Mapping[str, Any]) -> Response:
        """One line in one offered voice, as a WAV relayed from the server."""
        voice = body.get("voice")
        if not isinstance(voice, str) or not voice.strip():
            raise BadRequest("the request must name the voice to hear")
        # The typed line lives in this call only: it is not kept, logged or written.
        text = body.get("text", "")
        if not isinstance(text, str):
            raise BadRequest("the line to speak must be text")
        text = text.strip() or PREVIEW_LINE
        if len(text) > TTS_TEXT_CHARS:
            raise BadRequest(
                f"the line is {len(text)} characters, over the {TTS_TEXT_CHARS} of one request"
            )
        return wav_answer(self.link.speak(text, voice.strip()))

    # --- choose (MV-19) -------------------------------------------------------------

    def choose(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Set the voice, and the engine when named, on the candidate profile."""
        voice = body.get("voice")
        if not isinstance(voice, str):
            raise BadRequest("the request must name the voice to choose")
        values: dict[str, Any] = {"tts_voice": voice.strip()}
        model = body.get("model")
        if isinstance(model, str) and model.strip():
            values["tts_model"] = model.strip()
        screens.edit_candidate(self.console, values, VOICE_KEYS)
        # Another voice is another check.
        self.check = None
        return self.screen()

    # --- the listening check (MV-7, MV-8) ---------------------------------------------

    def _candidate_voice(self) -> tuple[str, str]:
        settings = self.console.store.load()
        candidate = find(settings, settings.candidate_profile)
        if candidate is None:
            raise StoreError(
                "there is no candidate profile: make one on the Profiles screen"
            )
        if not candidate.tts.voice:
            raise StoreError(NO_CANDIDATE_VOICE)
        return candidate.name, candidate.tts.voice

    def _report(self, name: str, voice: str) -> tuple[Path, dict[str, Any]]:
        """The candidate's report, with a `tts` part of this voice; `StoreError` else."""
        path = self.console.report_path(name)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise StoreError(NO_REPORT) from None
        tts = data.get("tts") if isinstance(data, dict) else None
        if not isinstance(tts, dict) or tts.get("voice") != voice:
            raise StoreError(NO_TTS_IN_REPORT)
        return path, data

    def check_start(self) -> dict[str, Any]:
        """Begin a check of the candidate's voice: five pairs, in an unseen order."""
        name, voice = self._candidate_voice()
        # Refused now, in one line, rather than after five pairs were heard.
        self._report(name, voice)
        try:
            self.check = Check(voice, self.sentences(), self.rng)
        except ListeningError as error:
            raise StoreError(str(error)) from None
        return self.screen()

    def check_audio(self, body: Mapping[str, Any]) -> Response:
        """One clip of the check, by its id: the candidate's voice, or Lessac."""
        check = self.check
        if check is None:
            raise StoreError(NO_CHECK)
        clip_id = body.get("id")
        if not isinstance(clip_id, str):
            raise BadRequest("the request must name the clip")
        try:
            clip = check.clip(clip_id)
            if clip.side == CANDIDATE:
                return wav_answer(self.link.speak(clip.text, check.voice))
            return wav_answer(self.lessac(clip.text))
        except ListeningError as error:
            raise StoreError(str(error)) from None

    def check_answer(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """The clip preferred in a pair; the last answer writes the result (IC-19)."""
        check = self.check
        if check is None:
            raise StoreError(NO_CHECK)
        pair, clip_id = body.get("pair"), body.get("id")
        if not isinstance(pair, int) or isinstance(pair, bool):
            raise BadRequest("the request must name the pair")
        if not isinstance(clip_id, str):
            raise BadRequest("the request must name the clip preferred")
        try:
            check.answer(pair, clip_id)
        except ListeningError as error:
            raise BadRequest(str(error)) from None
        if check.complete:
            name, voice = self._candidate_voice()
            if voice != check.voice:
                self.check = None
                raise StoreError(
                    "the candidate's voice changed during the check: start it again"
                )
            path, data = self._report(name, voice)
            data["tts"]["listening"] = {**check.result(), "at": self.now()}
            path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            self.check = None
        return self.screen()


def _times(tts: Mapping[str, Any]) -> dict[str, float]:
    """Each voice's time to first audio in a report's `tts` part."""
    times: dict[str, float] = {}
    others = tts.get("voices")
    if isinstance(others, dict):
        for name, seconds in others.items():
            if isinstance(seconds, int | float) and not isinstance(seconds, bool):
                times[str(name)] = float(seconds)
    spread = tts.get("first_audio_seconds")
    measured = tts.get("voice")
    if isinstance(measured, str) and isinstance(spread, dict):
        median = spread.get("median")
        if isinstance(median, int | float) and not isinstance(median, bool):
            times[measured] = float(median)
    return times


def routes(voices: Voices) -> tuple[dict[str, Route], dict[str, Route]]:
    """The Voices screen's routes: the one that reads, and those that act."""

    def acts(action: Callable[[Mapping[str, Any]], dict[str, Any]]) -> Route:
        return lambda call: json_answer(action(call.json()))

    def plays(action: Callable[[Mapping[str, Any]], Response]) -> Route:
        def route(call: Call) -> Response:
            return action(call.json())

        return route

    get: dict[str, Route] = {"/api/voices": lambda call: json_answer(voices.screen())}
    post: dict[str, Route] = {
        "/api/voices/preview": plays(voices.preview),
        "/api/voices/choose": acts(voices.choose),
        "/api/voices/check/start": lambda call: json_answer(voices.check_start()),
        "/api/voices/check/audio": plays(voices.check_audio),
        "/api/voices/check/answer": acts(voices.check_answer),
    }
    return get, post
