"""The Voices screen: list, preview, check, choose, and the install it gates (MV-18 to MV-21).

The server is a fake link and Lessac a fake renderer: no engine, no piper
and no audio device are used, and the only file written is the result of
the listening check, into a report under `tmp_path`.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.console import screens, voices
from autobot_server.console.app import BadRequest, ConsoleApp
from autobot_server.console.listening import (
    CANDIDATE,
    LESSAC,
    REFERENCE,
    Check,
    ListeningError,
    lessac_wav,
)
from autobot_server.console.server_link import LinkError
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import StoreError
from autobot_server.console.voices import Voices
from autobot_server.profiles import KOKORO_FILES
from autobot_server.tts import PREVIEW_LINE
from tests.server_fakes import FakeClock
from tests.test_console_screens import HOST, PORT, Desk

SENTENCES = ["One.", "Two.", "Three.", "Four.", "Five."]
AT = "2026-11-29T12:00:00-05:00"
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


def kokoro(root: Path, name: str = "v1.0") -> None:
    """A stand-in engine directory under `root`, with the fake engine's voices."""
    directory = root / "models" / "kokoro" / name
    (directory / "voices").mkdir(parents=True)
    for file in KOKORO_FILES:
        (directory / file).write_bytes(b"")
    for voice in ("af_heart", "af_bella", "bf_emma"):
        (directory / "voices" / f"{voice}.pt").write_bytes(b"")


class Booth:
    """The Voices screen on a `Desk`: a candidate `tuned`, a fake link, a fake Lessac."""

    def __init__(self, root: Path, voice: str = "") -> None:
        self.root = root
        self.desk = Desk(root)
        kokoro(root)
        self.desk.candidate("tuned")
        self.lessac: list[str] = []

        def render(text: str) -> bytes:
            self.lessac.append(text)
            return b"RIFF-lessac"

        self.voices = Voices(
            console=self.desk.console,
            link=self.desk.link,
            lessac=render,
            sentences=lambda: list(SENTENCES),
            rng=random.Random(7),
            now=lambda: AT,
            models_root=root,
        )
        if voice:
            self.voices.choose({"voice": voice})

    def report(self, **tts: Any) -> None:
        """Write the candidate's report as it stands now, with a `tts` part."""
        self.desk.report("tuned", tts={**TTS, **tts})

    def read_report(self) -> dict[str, Any]:
        path = self.root / "run" / "server-eval-tuned.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        return data

    def run_check(self, for_candidate: int) -> dict[str, Any]:
        """Start a check and answer it, preferring the candidate in `for_candidate` pairs."""
        shown = self.voices.check_start()
        check = self.voices.check
        assert check is not None
        for pair in check.pairs:
            wanted = CANDIDATE if pair.number <= for_candidate else REFERENCE
            clip = next(clip for clip in pair.clips if clip.side == wanted)
            shown = self.voices.check_answer({"pair": pair.number, "id": clip.id})
        return shown


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


# --- the list (MV-19, MV-21) ---------------------------------------------------------


def test_the_screen_is_mothers_and_lists_the_engines_voices(tmp_path: Path) -> None:
    booth = Booth(tmp_path)
    shown = booth.voices.screen()
    assert shown["title"] == "Mother"
    # The voice in use and the candidate's are drawn in her panel.
    assert shown["installed"]["panel"] == "crt" and shown["candidate"]["panel"] == "crt"
    assert (shown["installed"]["voice"], shown["installed"]["engine"]) == (
        "",
        "kokoro-82m",
    )
    assert shown["candidate"] == {
        "profile": "tuned",
        "model": "models/kokoro/v1.0",
        "voice": "",
        "panel": "crt",
        "same_engine": True,
    }
    assert [row["voice"] for row in shown["voices"]] == [
        "af_heart",
        "af_bella",
        "bf_emma",
    ]
    # Nothing is measured yet, and every voice can be heard.
    assert all(row["measured"] == "not measured" for row in shown["voices"])
    assert all(row["can_preview"] for row in shown["voices"])
    assert shown["editable"] is True and shown["needs_install"] == ""
    assert shown["preview_line"] == PREVIEW_LINE and shown["text_chars"] == 500
    assert [row["setting"] for row in shown["explanations"]] == [
        "Engine ([server] tts_model)",
        "Voice (tts_voice)",
    ]
    assert shown["listening"] is None and shown["check"] is None
    assert "at least 4" in shown["check_rule"] and LESSAC in shown["check_rule"]
    # The shared card's note, as the Playground has it (IC-16).
    assert shown["note"]


def test_the_list_carries_the_reports_times(tmp_path: Path) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report()
    rows = {row["voice"]: row for row in booth.voices.screen()["voices"]}
    # The measured voice has its own figure; the others the preview line's.
    assert rows["af_heart"]["measured"] == "0.08 s to first audio"
    assert rows["af_heart"]["first_audio_seconds"] == 0.08
    assert rows["bf_emma"]["measured"] == "0.09 s to first audio"
    assert rows["af_bella"]["measured"] == "not measured"
    assert rows["af_heart"]["chosen"] and not rows["bf_emma"]["chosen"]
    assert not rows["af_heart"]["installed"]


def test_a_candidate_naming_another_engine_is_listed_from_its_directory(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path)
    directory = tmp_path / "models" / "kokoro" / "other"
    (directory / "voices").mkdir(parents=True)
    for file in KOKORO_FILES:
        (directory / file).write_bytes(b"")
    (directory / "voices" / "zz_new.pt").write_bytes(b"")
    booth.voices.choose({"voice": "zz_new", "model": "models/kokoro/other"})
    shown = booth.voices.screen()
    assert shown["candidate"]["same_engine"] is False
    assert [row["voice"] for row in shown["voices"]] == ["zz_new"]
    # The server has not loaded that engine: hearing it needs the install.
    assert shown["voices"][0]["can_preview"] is False
    assert "hearing one needs the install" in shown["needs_install"]


def test_a_server_that_is_away_is_said_and_the_screen_still_answers(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path)
    booth.desk.link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering"
    )
    shown = booth.voices.screen()
    assert shown["server_error"].startswith("the server at")
    assert shown["voices"] == [] and shown["title"] == "Mother"


# --- preview (MV-20) --------------------------------------------------------------------


def test_a_preview_is_a_wav_relayed_from_the_servers_speak(tmp_path: Path) -> None:
    booth = Booth(tmp_path)
    response = booth.voices.preview({"voice": "bf_emma"})
    assert response.status == 200
    assert dict(response.headers)["Content-Type"] == "audio/wav"
    assert dict(response.headers)["Cache-Control"] == "no-store"
    assert response.body == b"RIFF-server-bf_emma"
    # With nothing typed, the committed preview line is spoken.
    assert booth.desk.link.spoken == [(PREVIEW_LINE, "bf_emma")]
    booth.voices.preview({"voice": "af_heart", "text": "  Good evening.  "})
    assert booth.desk.link.spoken[-1] == ("Good evening.", "af_heart")


def test_a_typed_line_is_in_no_log_line_and_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    booth = Booth(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.chdir(scratch)
    before = sorted(path for path in tmp_path.rglob("*") if path.is_file())
    get, post = voices.routes(booth.voices)
    log: list[str] = []
    sessions = Sessions()
    app = ConsoleApp(
        PORT, get=get, post=post, sessions=sessions, log=log.append, clock=FakeClock()
    )
    session = sessions.start()
    page = {
        **HOST,
        "Origin": f"http://127.0.0.1:{PORT}",
        "Cookie": f"console={session.id}",
        "X-Console-Token": session.token,
    }
    secret = "The combination of the safe is nine four two."
    body = json.dumps({"voice": "af_heart", "text": secret}).encode("utf-8")
    response = app.handle("POST", "/api/voices/preview", page, body)
    assert response.status == 200
    assert dict(response.headers)["Content-Type"] == "audio/wav"
    assert dict(response.headers)["Content-Security-Policy"].endswith(
        "media-src 'self' blob:"
    )
    assert log == ["POST /api/voices/preview 200 0.000"]
    assert all("combination" not in line for line in log)
    # Nothing was written anywhere under the test's directory.
    assert sorted(path for path in tmp_path.rglob("*") if path.is_file()) == before
    assert list(scratch.iterdir()) == []
    # The screen is read, and the same routes refuse a request that is not the page's.
    assert app.handle("GET", "/api/voices", HOST, b"").status == 200
    assert app.handle("POST", "/api/voices/preview", HOST, body).status == 403


def test_a_preview_that_cannot_be_spoken_is_refused_in_one_line(tmp_path: Path) -> None:
    booth = Booth(tmp_path)
    with pytest.raises(BadRequest, match="must name the voice"):
        booth.voices.preview({})
    with pytest.raises(BadRequest, match="501 characters, over the 500"):
        booth.voices.preview({"voice": "af_heart", "text": "a" * 501})
    booth.desk.link.error = LinkError(
        "the server answered /admin/speak with 503: tts is busy"
    )
    with pytest.raises(LinkError, match="tts is busy"):
        booth.voices.preview({"voice": "af_heart"})


# --- choose (MV-19) ----------------------------------------------------------------------


def test_choosing_sets_the_voice_on_the_candidate_and_nothing_on_the_server(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path)
    shown = booth.voices.choose({"voice": "af_heart"})
    assert shown["candidate"]["voice"] == "af_heart"
    assert booth.desk.profile("tuned").tts.voice == "af_heart"
    # The installed profile is untouched, and the server was not told to reload.
    assert booth.desk.profile("default").tts.voice == ""
    assert booth.desk.link.reloads == 1  # the first install only
    # The file's block carries the key.
    assert 'tts_voice = "af_heart"' in booth.desk.store.path.read_text(encoding="utf-8")


def test_a_voice_the_engine_does_not_offer_and_a_missing_engine_are_refused(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path)
    with pytest.raises(StoreError, match="the voice 'zz_nobody' is not one"):
        booth.voices.choose({"voice": "zz_nobody"})
    with pytest.raises(StoreError, match="models/kokoro/absent is missing config.json"):
        booth.voices.choose({"voice": "af_heart", "model": "models/kokoro/absent"})
    assert booth.desk.profile("tuned").tts.voice == ""
    with pytest.raises(BadRequest, match="must name the voice to choose"):
        booth.voices.choose({})


# --- the listening check (MV-7, MV-8) -------------------------------------------------------


def test_a_check_is_five_blind_pairs_in_a_seeded_order() -> None:
    check = Check("af_heart", list(SENTENCES), random.Random(7))
    again = Check("af_heart", list(SENTENCES), random.Random(7))
    assert [pair.text for pair in check.pairs] == SENTENCES
    # The same seed gives the same order; the two sides are both in every pair.
    assert [[clip.side for clip in pair.clips] for pair in check.pairs] == [
        [clip.side for clip in pair.clips] for pair in again.pairs
    ]
    for pair in check.pairs:
        assert {clip.side for clip in pair.clips} == {CANDIDATE, REFERENCE}
    # The order is not always the same way round.
    assert len({pair.clips[0].side for pair in check.pairs}) == 2
    # What the page is given says nothing of the side: ids, and nothing else.
    shown = json.dumps(check.shown())
    assert CANDIDATE not in shown and REFERENCE not in shown and "lessac" not in shown
    assert "af_heart" not in shown
    ids = [clip_id for pair in check.shown() for clip_id in pair["clips"]]  # type: ignore[attr-defined]
    assert len(set(ids)) == 10 and all(len(clip_id) == 16 for clip_id in ids)
    with pytest.raises(ListeningError, match="needs 5 sentences, and has 2"):
        Check("af_heart", ["One.", "Two."], random.Random(1))


def test_a_check_counts_the_pairs_preferred_and_passes_at_four() -> None:
    def answered(count: int) -> dict[str, object]:
        check = Check("af_heart", list(SENTENCES), random.Random(3))
        for pair in check.pairs:
            wanted = CANDIDATE if pair.number <= count else REFERENCE
            check.answer(
                pair.number, next(c.id for c in pair.clips if c.side == wanted)
            )
        assert check.complete
        return check.result()

    assert answered(5) == {
        "voice": "af_heart",
        "against": LESSAC,
        "pairs": 5,
        "preferred": 5,
        "passed": True,
    }
    assert answered(4)["passed"] is True and answered(3)["passed"] is False
    # An unfinished check has not passed, and an answer may be changed.
    check = Check("af_heart", list(SENTENCES), random.Random(3))
    first = check.pairs[0]
    check.answer(1, first.clips[0].id)
    check.answer(1, first.clips[1].id)
    assert not check.complete and check.result()["passed"] is False
    with pytest.raises(ListeningError, match="no pair 9"):
        check.answer(9, first.clips[0].id)
    with pytest.raises(ListeningError, match="not one of pair 2"):
        check.answer(2, first.clips[0].id)
    with pytest.raises(ListeningError, match="no such clip"):
        check.clip("nope")


def test_each_clip_is_the_candidates_voice_or_lessac_and_neither_is_kept(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report()
    shown = booth.voices.check_start()
    assert shown["check"]["voice"] == "af_heart" and len(shown["check"]["pairs"]) == 5
    check = booth.voices.check
    assert check is not None
    pair = check.pairs[0]
    by_side = {clip.side: clip for clip in pair.clips}
    candidate = booth.voices.check_audio({"id": by_side[CANDIDATE].id})
    reference = booth.voices.check_audio({"id": by_side[REFERENCE].id})
    assert (
        candidate.body == b"RIFF-server-af_heart" and reference.body == b"RIFF-lessac"
    )
    assert dict(candidate.headers)["Content-Type"] == "audio/wav"
    # The candidate's side came from the server's speak, Lessac from this process.
    assert booth.desk.link.spoken == [("One.", "af_heart")]
    assert booth.lessac == ["One."]
    # No audio is anywhere on disk.
    assert not list(tmp_path.rglob("*.wav"))


def test_four_of_five_writes_a_pass_into_the_report_and_the_install_can_be_confirmed(
    tmp_path: Path,
) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report()
    # Before the check: the install is refused, in one line.
    before = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert before["can_confirm"] is False
    assert screens.NO_LISTENING_CHECK in before["lines"]
    with pytest.raises(StoreError, match="the voice has not had its listening check"):
        screens.confirm(booth.desk.console, screens.INSTALL)
    shown = booth.run_check(4)
    # The result is in the report, and nothing else of the report changed.
    listening = booth.read_report()["tts"]["listening"]
    assert listening == {
        "voice": "af_heart",
        "against": LESSAC,
        "pairs": 5,
        "preferred": 4,
        "passed": True,
        "at": AT,
    }
    assert booth.read_report()["tts"]["within_budget"] is True
    assert booth.read_report()["route"]["accuracy"] == 0.95
    assert shown["listening"] == listening and shown["check"] is None
    assert booth.voices.check is None
    # The confirmation shows the figures, and the install may be confirmed.
    after = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert after["can_confirm"] is True and after["voice"] == "af_heart"
    tts = after["reports"]["target"]["tts"]
    assert tts["voice"] == "af_heart" and tts["within_budget"] is True
    assert tts["listening"]["preferred"] == 4
    assert tts["under_load"]["first_audio_seconds"]["p95"] == 0.22
    assert not any("MV-7" in line or "listening" in line for line in after["lines"])
    # The install goes through, and no engine is loaded again for a voice alone.
    done = screens.confirm(booth.desk.console, screens.INSTALL)
    assert done["installed"] == "tuned" and after["reloads_voice"] is False


def test_three_of_five_fails_mv_7_and_the_install_is_refused(tmp_path: Path) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report()
    booth.run_check(3)
    assert booth.read_report()["tts"]["listening"]["passed"] is False
    shown = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert screens.VOICE_FAILS_MV7 in shown["lines"]
    assert shown["can_confirm"] is False
    with pytest.raises(StoreError, match="the voice fails MV-7"):
        screens.confirm(booth.desk.console, screens.INSTALL)
    assert booth.desk.store.load().profile == "default"


def test_a_voice_over_its_budget_fails_even_when_preferred(tmp_path: Path) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report(within_budget=False)
    booth.run_check(5)
    shown = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert screens.VOICE_FAILS_MV7 in shown["lines"] and not shown["can_confirm"]


def test_a_voice_never_measured_cannot_be_checked_or_installed(tmp_path: Path) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    # No report at all: the check is refused before a pair is heard.
    with pytest.raises(StoreError, match="has no evaluation report yet"):
        booth.voices.check_start()
    # A report that measured another voice is not this voice's.
    booth.report(voice="bf_emma")
    with pytest.raises(StoreError, match="no text-to-speech measurement of this voice"):
        booth.voices.check_start()
    shown = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert screens.NO_TTS_MEASURE in shown["lines"] and not shown["can_confirm"]
    # With no voice chosen there is nothing to check.
    (tmp_path / "plain").mkdir()
    plain = Booth(tmp_path / "plain")
    with pytest.raises(StoreError, match="has no voice chosen"):
        plain.voices.check_start()
    with pytest.raises(StoreError, match="no listening check is running"):
        plain.voices.check_answer({"pair": 1, "id": "x"})
    with pytest.raises(StoreError, match="no listening check is running"):
        plain.voices.check_audio({"id": "x"})


def test_a_profile_without_a_voice_installs_as_before_and_a_revert_is_never_refused(
    tmp_path: Path,
) -> None:
    plain = Booth(tmp_path)
    plain.desk.report("tuned")
    shown = screens.confirmation(plain.desk.console, screens.INSTALL)
    assert shown["can_confirm"] is True and shown["voice"] == ""
    assert not any("voice" in line for line in shown["lines"])
    screens.confirm(plain.desk.console, screens.INSTALL)
    # Reverting goes back whatever a report says of a voice.
    back = screens.confirmation(plain.desk.console, screens.REVERT)
    assert back["can_confirm"] is True
    assert screens.confirm(plain.desk.console, screens.REVERT)["installed"] == "default"


def test_an_install_that_names_another_engine_says_it_loads_one(tmp_path: Path) -> None:
    booth = Booth(tmp_path)
    kokoro(tmp_path, "other")
    booth.voices.choose({"voice": "af_heart", "model": "models/kokoro/other"})
    booth.report()
    booth.run_check(5)
    shown = screens.confirmation(booth.desk.console, screens.INSTALL)
    assert shown["reloads_voice"] is True and screens.RELOADS_VOICE in shown["lines"]
    assert shown["can_confirm"] is True


def test_choosing_another_voice_ends_the_check_under_way(tmp_path: Path) -> None:
    booth = Booth(tmp_path, voice="af_heart")
    booth.report()
    booth.voices.check_start()
    assert booth.voices.check is not None
    booth.voices.choose({"voice": "bf_emma"})
    assert booth.voices.check is None


def test_lessac_is_rendered_from_a_local_file_only(tmp_path: Path) -> None:
    with pytest.raises(ListeningError, match="'make server-fetch-models' fetches it"):
        lessac_wav("Hello.", tmp_path / "models" / "piper" / "en_US-lessac-medium.onnx")
    assert list(tmp_path.iterdir()) == []
