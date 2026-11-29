"""`autobot_server.admin`: the hold, its lease and the reload, for a loopback caller only (IC-6)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from autobot_server.admin import (
    HOLD_PATH,
    HOLD_REASON,
    HOLD_SECONDS,
    RELEASE_PATH,
    RELOAD_PATH,
    SPEAK_PATH,
    VOICES_PATH,
    Lease,
    Reloader,
    Running,
    admin_endpoints,
)
from autobot_server.app import App, Response
from autobot_server.chat import CHAT_PATH, chat_endpoint
from autobot_server.config import ServerConfigError, ServerSettings, parse_settings
from autobot_server.contract import contract_dir
from autobot_server.health import Status
from autobot_server.job import LOADING, NOT_READY, READY, Gated, Job, NotReady
from autobot_server.profiles import Sampling, effective, first_profile, to_table
from autobot_server.route import ROUTE_PATH, ROUTE_SYSTEM, route_endpoint
from autobot_server.runtime import Answer, LanguageModel, Request, Token
from autobot_server.stt import (
    STT_PATH,
    Transcribed,
    Utterance,
    WhisperJob,
    stt_endpoint,
)
from autobot_server.tts import Chunk, TtsJob
from autobot_server.tts import Utterance as Sentence
from tests.server_fakes import (
    BEARER,
    FakeClock,
    FakeEngine,
    FakeLoader,
    FakeRuntime,
    FakeTtsEngine,
    make_app,
    model_dir,
)

LOOPBACK = "127.0.0.1"
LAN = "192.168.86.50"


def example(name: str) -> Any:
    return json.loads((contract_dir() / name).read_text(encoding="utf-8"))


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


@dataclass
class Server:
    """The server as `__main__` builds it, on fakes, with a file it reads again."""

    root: Path
    clock: FakeClock = field(default_factory=FakeClock)
    log: list[str] = field(default_factory=list)
    # The `[server]` table the next reload reads.
    table: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        model_dir(self.root / "models" / "faster-whisper")
        model_dir(self.root / "models" / "faster-whisper", name="small.en")
        settings = self.settings()
        self.running = Running(effective(settings))
        profile = self.running.profile
        self.loader = FakeLoader()
        self.whisper = WhisperJob(
            self.resolve(profile.stt.model),
            profile.stt.compute_type,
            profile.stt,
            loader=self.loader,
        )
        self.stt: Job[Utterance, Transcribed] = Job(
            "stt", self.whisper, clock=self.clock
        )
        self.runtime = FakeRuntime(
            Answer(content=json.dumps(example("route-response.json"))),
            model=profile.model,
        )
        self.runtime.context = profile.context
        llm = LanguageModel(self.runtime)
        self.lease = Lease(clock=self.clock)
        self.route: Gated[Request, Answer | Iterator[Token]] = Gated(
            Job("route", llm, clock=self.clock), self.lease.reason
        )
        self.chat: Gated[Request, Answer | Iterator[Token]] = Gated(
            Job("chat", llm, clock=self.clock), self.lease.reason
        )
        # Mother's voice: a fake engine at the profile's directory.
        self.voice_engine = FakeTtsEngine(path=self.resolve(profile.tts.model))
        self.speech: Job[Sentence, Iterator[Chunk]] = Job(
            "tts", self.voice_engine, clock=self.clock
        )
        self.tts = TtsJob(self.speech, lambda: self.running.profile.tts.voice)
        for job in (self.stt, self.route, self.chat, self.tts):
            job.start()
        self.runtime.calls.clear()
        self.reloader = Reloader(
            running=self.running,
            runtime=self.runtime,
            speech=self.whisper,
            route=self.route,
            chat=self.chat,
            stt=self.stt,
            voice=self.voice_engine,
            tts=self.tts,
            load=self.settings,
            resolve=self.resolve,
        )
        self.app: App = make_app(
            {
                "stt": self.stt,
                "route": self.route,
                "chat": self.chat,
                "tts": self.tts,
            },
            endpoints={
                STT_PATH: stt_endpoint(self.stt, lambda: self.whisper.model),
                ROUTE_PATH: route_endpoint(
                    self.route,
                    lambda: self.running.profile.route_prompt,
                    lambda: self.running.profile.route,
                ),
                CHAT_PATH: chat_endpoint(
                    self.chat, lambda: llm.model, lambda: self.running.profile.chat
                ),
            },
            admin=admin_endpoints(
                self.lease, self.reloader, self.voice_engine, self.tts
            ),
            status=lambda: Status(
                profile=self.running.profile.name,
                context=self.running.profile.context,
                hold=self.lease.reason(),
            ),
            log=self.log,
            clock=self.clock,
        )

    def settings(self) -> ServerSettings:
        return parse_settings({"server": {"llm_model": "qwen3:8b", **self.table}})

    def resolve(self, path: str) -> Path:
        return self.root / path

    def post(self, path: str, peer: str = LOOPBACK, body: bytes = b"") -> Response:
        return self.app.handle("POST", path, BEARER, body, peer=peer)

    def health(self) -> dict[str, Any]:
        return body_of(self.app.handle("GET", "/health", BEARER, b""))

    def install(self, **changes: Any) -> None:
        """Write a profile named `tuned` into the file, installed."""
        table = to_table(first_profile(self.settings(), "tuned"))
        self.table = {"profiles": [{**table, **changes}], "profile": "tuned"}


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


ROUTE_BODY = json.dumps(example("route-request.json")).encode("utf-8")
CHAT_BODY = json.dumps(example("chat-request.json")).encode("utf-8")


# --- the hold ---------------------------------------------------------------------------


def test_a_hold_makes_route_and_chat_not_ready_and_leaves_stt(server: Server) -> None:
    response = server.post(HOLD_PATH)
    assert response.status == 200
    assert body_of(response) == {
        "held": True,
        "held_until_seconds": 600.0,
        "reloaded": [],
    }
    jobs = server.health()["jobs"]
    for name in ("route", "chat"):
        assert jobs[name] == {
            "ready": False,
            "model": "qwen3:8b",
            "reason": "held by the console",
        }
    assert jobs["stt"]["ready"] is True
    assert server.health()["hold"] == HOLD_REASON == "held by the console"


def test_a_held_job_refuses_and_sends_nothing_to_the_runtime(server: Server) -> None:
    server.post(HOLD_PATH)
    for path, body in ((ROUTE_PATH, ROUTE_BODY), (CHAT_PATH, CHAT_BODY)):
        response = server.app.handle("POST", path, BEARER, body, peer=LAN)
        assert response.status == 503
        assert "is not ready: held by the console" in body_of(response)["error"]
    stream = {**example("chat-request.json"), "stream": True}
    refused = server.app.handle(
        "POST", CHAT_PATH, BEARER, json.dumps(stream).encode("utf-8"), peer=LAN
    )
    assert refused.status == 503
    # Nothing reached the runtime, and the keep-warm loop leaves the jobs alone.
    server.route.tick()
    server.chat.tick()
    assert server.runtime.calls == []
    assert (server.route.state, server.route.reason) == (NOT_READY, HOLD_REASON)


def test_release_ends_the_hold(server: Server) -> None:
    server.post(HOLD_PATH)
    answer = body_of(server.post(RELEASE_PATH))
    assert answer == {"held": False, "held_until_seconds": 0.0, "reloaded": []}
    health = server.health()
    assert health["jobs"]["route"]["ready"] and health["jobs"]["chat"]["ready"]
    assert "hold" not in health
    assert server.app.handle("POST", ROUTE_PATH, BEARER, ROUTE_BODY).status == 200


def test_a_hold_that_is_not_renewed_lapses_after_ten_minutes(server: Server) -> None:
    server.post(HOLD_PATH)
    server.clock.advance(599.0)
    assert server.health()["jobs"]["route"]["ready"] is False
    assert body_of(server.post(HOLD_PATH))["held_until_seconds"] == 600.0
    # Renewed: ten minutes from the renewal, not from the first hold.
    server.clock.advance(599.0)
    assert server.health()["hold"] == HOLD_REASON
    server.clock.advance(1.0)
    health = server.health()
    assert "hold" not in health
    assert health["jobs"]["route"] == {"ready": True, "model": "qwen3:8b", "reason": ""}
    assert server.app.handle("POST", ROUTE_PATH, BEARER, ROUTE_BODY).status == 200
    assert HOLD_SECONDS == 600.0


def test_the_lease_by_itself() -> None:
    clock = FakeClock()
    lease = Lease(clock=clock)
    assert (lease.held, lease.reason(), lease.remaining()) == (False, "", 0.0)
    lease.renew()
    clock.advance(100.0)
    assert (lease.held, lease.reason(), lease.remaining()) == (True, HOLD_REASON, 500.0)
    lease.release()
    assert not lease.held
    lease.renew()
    clock.advance(600.0)
    assert not lease.held and lease.reason() == ""


# --- who may call it ------------------------------------------------------------------------


@pytest.mark.parametrize("path", [HOLD_PATH, RELEASE_PATH, RELOAD_PATH])
def test_a_caller_that_is_not_loopback_is_refused_even_with_the_token(
    server: Server, path: str
) -> None:
    response = server.post(path, peer=LAN)
    assert response.status == 403
    assert body_of(response) == {
        "error": "the admin path answers a loopback caller only"
    }
    # Nothing happened.
    assert not server.lease.held
    assert server.health()["jobs"]["route"]["ready"] is True


@pytest.mark.parametrize("peer", ["", "10.0.0.1", "localhost", "127.0.0.2"])
def test_only_a_loopback_address_is_loopback(server: Server, peer: str) -> None:
    assert server.post(HOLD_PATH, peer=peer).status == 403


@pytest.mark.parametrize("peer", ["127.0.0.1", "::1", "::ffff:127.0.0.1"])
def test_each_loopback_address_may_call(server: Server, peer: str) -> None:
    assert server.post(HOLD_PATH, peer=peer).status == 200


def test_the_token_is_checked_first(server: Server) -> None:
    for peer in (LOOPBACK, LAN):
        response = server.app.handle("POST", HOLD_PATH, {}, b"", peer=peer)
        assert response.status == 401
    assert not server.lease.held


def test_the_admin_path_answers_post_only_and_knows_its_three_calls(
    server: Server,
) -> None:
    assert server.app.handle("GET", HOLD_PATH, BEARER, b"", peer=LOOPBACK).status == 405
    assert server.post("/admin/pull").status == 404
    # A job endpoint is not an admin call, and an admin call is not under /v1.
    assert server.post("/v1/hold").status == 404
    assert all(
        path.startswith("/admin/") for path in (HOLD_PATH, RELEASE_PATH, RELOAD_PATH)
    )


def test_each_admin_call_leaves_the_one_log_line(server: Server) -> None:
    server.post(HOLD_PATH)
    server.post(RELOAD_PATH, peer=LAN)
    assert server.log == [
        "POST /admin/hold 0 B 0.000 s 200",
        "POST /admin/reload 0 B 0.000 s 403",
    ]


# --- the reload -----------------------------------------------------------------------------


def test_with_no_profile_the_server_runs_its_own_settings(server: Server) -> None:
    health = server.health()
    assert "profile" not in health and health["context"] == 8192
    server.app.handle("POST", ROUTE_PATH, BEARER, ROUTE_BODY)
    (call,) = server.runtime.calls
    assert call.sampling == Sampling()
    assert call.system.startswith(ROUTE_SYSTEM.split("{agents}")[0])


def test_a_reload_runs_the_installed_profile(server: Server) -> None:
    server.install(
        model="qwen3:14b",
        context=10240,
        route_temperature=0.0,
        chat_temperature=0.7,
        route_prompt="Choose:\n{agents}\n",
    )
    answer = body_of(server.post(RELOAD_PATH))
    assert answer == {
        "held": False,
        "held_until_seconds": 0.0,
        "reloaded": ["route", "chat"],
    }
    health = server.health()
    assert (health["profile"], health["context"]) == ("tuned", 10240)
    assert (
        health["jobs"]["route"]["model"]
        == health["jobs"]["chat"]["model"]
        == "qwen3:14b"
    )
    assert health["jobs"]["route"]["ready"] is True
    assert (server.runtime.model, server.runtime.context) == ("qwen3:14b", 10240)
    # The model was checked and warmed again, once for each job.
    assert len(server.runtime.calls) == 2
    server.runtime.calls.clear()
    server.app.handle("POST", ROUTE_PATH, BEARER, ROUTE_BODY)
    server.app.handle("POST", CHAT_PATH, BEARER, CHAT_BODY)
    route, chat = server.runtime.calls
    assert route.system.startswith("Choose:\n- ")
    assert route.sampling == Sampling(temperature=0.0)
    assert chat.sampling == Sampling(temperature=0.7)


def test_a_reload_that_changes_only_a_request_setting_keeps_the_speech_model(
    server: Server,
) -> None:
    assert len(server.loader.loads) == 1
    server.install(stt_beam_size=2)
    answer = body_of(server.post(RELOAD_PATH))
    assert answer["reloaded"] == ["route", "chat"]
    assert len(server.loader.loads) == 1
    assert server.stt.state == READY
    # The new beam size applies from the next request.
    server.stt.run(Utterance(b"\0\0"))
    assert server.loader.model.options[-1].beam_size == 2


def test_a_reload_that_changes_the_compute_type_loads_the_speech_model_again(
    server: Server,
) -> None:
    server.install(stt_compute_type="float16")
    answer = body_of(server.post(RELOAD_PATH))
    assert answer["reloaded"] == ["stt", "route", "chat"]
    assert len(server.loader.loads) == 2
    assert server.loader.loads[-1] == (
        server.root / "models" / "faster-whisper" / "large-v3-turbo",
        "float16",
    )
    assert server.stt.state == READY


def test_a_reload_that_names_another_speech_model_loads_it(server: Server) -> None:
    server.install(stt_model="models/faster-whisper/small.en")
    assert body_of(server.post(RELOAD_PATH))["reloaded"] == ["stt", "route", "chat"]
    assert server.health()["jobs"]["stt"] == {
        "ready": True,
        "model": "small.en",
        "reason": "",
    }
    # A model that is not on disk leaves `stt` not ready, and the rest serving.
    server.install(stt_model="models/faster-whisper/absent")
    server.post(RELOAD_PATH)
    health = server.health()
    assert health["jobs"]["stt"]["ready"] is False
    assert "make server-fetch-models" in health["jobs"]["stt"]["reason"]
    assert health["jobs"]["route"]["ready"] is True


def test_a_file_that_cannot_be_read_changes_nothing(server: Server) -> None:
    server.install(context=10240)
    server.post(RELOAD_PATH)
    server.table = {"profile": "nobody"}
    with pytest.raises(ServerConfigError):
        server.reloader.reload()
    response = server.post(RELOAD_PATH)
    assert response.status == 500
    assert "names no [[server.profiles]] table" in body_of(response)["error"]
    assert server.health()["profile"] == "tuned"
    assert server.health()["jobs"]["route"]["ready"] is True


def test_taking_the_profile_out_goes_back_to_the_servers_settings(
    server: Server,
) -> None:
    server.install(context=10240, chat_max_tokens=256)
    server.post(RELOAD_PATH)
    server.table = {}
    server.post(RELOAD_PATH)
    health = server.health()
    assert "profile" not in health and health["context"] == 8192
    assert server.running.profile == effective(server.settings())


# --- the gate and the reload of a job ---------------------------------------------------------


def test_a_job_loads_again_on_reload_and_reports_loading_meanwhile() -> None:
    engine = FakeEngine("qwen3:8b")
    states: list[str] = []
    job: Job[object, object] = Job("route", engine, clock=FakeClock())
    job.start()
    load = engine.load

    def watched() -> None:
        states.append(job.state)
        load()

    engine.load = watched  # type: ignore[method-assign]
    job.reload()
    assert states == [LOADING]
    assert (engine.loads, engine.warm_ups, job.state) == (2, 2, READY)
    # A reload that fails is a reason, retried like any other.
    engine.load_error = NotReady("the runtime does not have the model")
    job.reload()
    assert (job.state, job.reason) == (NOT_READY, "the runtime does not have the model")


def test_a_gate_that_is_open_changes_nothing() -> None:
    engine = FakeEngine("qwen3:8b")
    shut = {"reason": ""}
    job: Job[object, object] = Job("chat", engine, clock=FakeClock())
    gated = Gated(job, lambda: shut["reason"])
    gated.start()
    assert (gated.name, gated.state, gated.reason) == ("chat", READY, "")
    assert gated.run("hello") == "hello"
    assert gated.health() == job.health()
    shut["reason"] = "held by the console"
    with pytest.raises(NotReady, match="chat is not ready: held by the console"):
        gated.run("hello")
    with pytest.raises(NotReady):
        gated.stream("hello")
    assert engine.runs == ["hello"]
    # The job behind the gate is as ready as it was.
    assert job.state == READY


# --- Mother's voice: speak, voices and the reload rule (MV-19, MV-20) --------------------


def speak(text: str = "Good evening.", voice: str = "bf_emma") -> bytes:
    return json.dumps({"text": text, "voice": voice}).encode("utf-8")


def test_speak_answers_a_wav_of_the_engines_chunks_in_any_engine_voice(
    server: Server,
) -> None:
    import io
    import wave

    response = server.post(SPEAK_PATH, body=speak())
    assert response.status == 200
    assert dict(response.headers)["Content-Type"] == "audio/wav"
    assert isinstance(response.body, bytes)
    with wave.open(io.BytesIO(response.body), "rb") as reader:
        frames = reader.getnframes()
        assert (
            reader.getframerate(),
            reader.getnchannels(),
            reader.getsampwidth(),
        ) == (
            24000,
            1,
            2,
        )
    assert frames == sum(len(chunk) // 2 for chunk in server.voice_engine.chunks) == 6
    # No voice is chosen in the profile: the preview runs all the same.
    assert server.running.profile.tts.voice == ""
    assert server.voice_engine.runs == [Sentence("Good evening.", "bf_emma")]
    assert server.tts.admitted == 0


def test_speak_is_refused_off_loopback_and_for_what_it_cannot_say(
    server: Server,
) -> None:
    assert server.post(SPEAK_PATH, peer=LAN, body=speak()).status == 403
    for body, message in (
        (
            speak(voice="zz_nobody"),
            "the voice 'zz_nobody' is not one the engine offers",
        ),
        (speak(""), "the text is empty"),
        (speak("a" * 501), "the text is 501 characters, over the 500 of one request"),
        (b"[]", "the speak request is not a JSON object"),
        (b'{"text": "Hello."}', "the speak request needs text and voice, both strings"),
    ):
        response = server.post(SPEAK_PATH, body=body)
        assert (response.status, body_of(response)["error"]) == (400, message)
    assert server.voice_engine.runs == []


def test_speak_writes_nothing_and_logs_no_text(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.chdir(scratch)
    server.log.clear()
    body = speak("The combination of the safe is nine four two.")
    assert server.post(SPEAK_PATH, body=body).status == 200
    assert list(scratch.iterdir()) == []
    assert server.log == [f"POST /admin/speak {len(body)} B 0.000 s 200"]


def test_voices_lists_what_the_engine_offers_and_what_runs(server: Server) -> None:
    answer = body_of(server.post(VOICES_PATH))
    assert answer == {
        "model": "kokoro-82m",
        "directory": str(server.root / "models/kokoro/v1.0"),
        "voices": ["af_heart", "af_bella", "bf_emma"],
        "voice": "",
    }
    assert server.post(VOICES_PATH, peer=LAN).status == 403
    assert server.voice_engine.runs == []


def test_a_reload_with_only_the_voice_changed_loads_no_engine(server: Server) -> None:
    loads = server.voice_engine.loads
    server.install(tts_voice="af_heart")
    answer = body_of(server.post(RELOAD_PATH))
    assert answer["reloaded"] == ["route", "chat"]
    assert server.voice_engine.loads == loads
    # The voice applies at once: the job is ready, and names it.
    assert server.health()["jobs"]["tts"] == {
        "ready": True,
        "model": "kokoro-82m",
        "reason": "",
        "voice": "af_heart",
    }
    assert body_of(server.post(VOICES_PATH))["voice"] == "af_heart"


def test_a_reload_that_names_another_engine_loads_it(server: Server) -> None:
    loads = server.voice_engine.loads
    server.install(tts_model="models/kokoro/other", tts_voice="af_heart")
    answer = body_of(server.post(RELOAD_PATH))
    assert answer["reloaded"] == ["tts", "route", "chat"]
    assert server.voice_engine.loads == loads + 1
    assert server.voice_engine.path == server.root / "models/kokoro/other"
    # The same file again loads nothing.
    assert body_of(server.post(RELOAD_PATH))["reloaded"] == ["route", "chat"]
    assert server.voice_engine.loads == loads + 1
