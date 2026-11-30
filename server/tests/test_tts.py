"""`autobot_server.tts`: `/v1/tts` and the `tts` job, on a fake engine (MV-1 to MV-4, MV-22).

Nothing here needs torch, `kokoro` or a card. The endpoint is driven through
`App.handle`, as every endpoint's tests drive it.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.contract import (
    TtsAudio,
    TtsDone,
    TtsError,
    contract_dir,
    iter_tts_stream,
)
from autobot_server.tts import (
    NO_VOICE,
    PREVIEW_LINE,
    TTS_PATH,
    Chunk,
    KokoroEngine,
    Utterance,
    clauses,
    tts_endpoint,
    wav_bytes,
)
from tests.server_fakes import (
    BEARER,
    FakeClock,
    FakeTtsEngine,
    make_app,
    pcm,
    tts_job,
)

SENTENCE = "It is a quarter past three."


def body(text: str = SENTENCE, **more: Any) -> bytes:
    return json.dumps({"text": text, **more}).encode("utf-8")


class Rig:
    """The app with the `tts` job on a fake engine."""

    def __init__(self, voice: str = "af_heart", engine: FakeTtsEngine | None = None):
        self.engine = engine or FakeTtsEngine()
        self.clock = FakeClock()
        self.voice = voice
        self.job = tts_job(self.engine, voice, self.clock)
        self.log: list[str] = []
        self.app = make_app(
            {"tts": self.job},
            endpoints={
                TTS_PATH: tts_endpoint(
                    self.job, lambda: self.voice, "kokoro-82m", clock=self.clock
                )
            },
            log=self.log,
            clock=self.clock,
        )

    def post(self, data: bytes) -> Response:
        return self.app.handle("POST", TTS_PATH, BEARER, data)

    def events(self, data: bytes) -> list[Any]:
        response = self.post(data)
        assert response.status == 200, response.body
        assert dict(response.headers)["Content-Type"] == "text/event-stream"
        assert not isinstance(response.body, bytes)
        text = b"".join(response.body).decode("utf-8")
        return list(iter_tts_stream(text.splitlines(keepends=True)))


def error_of(response: Response) -> str:
    assert isinstance(response.body, bytes)
    return str(json.loads(response.body)["error"])


# --- the stream (MV-2) ------------------------------------------------------------------


def test_a_sentence_comes_back_as_audio_events_and_a_done() -> None:
    rig = Rig()
    # The engine takes 0.12 s to its first chunk.
    rig.engine.before_chunk = lambda number: rig.clock.advance(
        0.12 if number == 0 else 0.05
    )
    events = rig.events(body(voice="mother", format="pcm16"))
    assert [type(event) for event in events] == [TtsAudio, TtsAudio, TtsDone]
    first, second, done = events
    # The rate is in the first chunk only, and the samples are the engine's.
    assert (first.sample_rate, second.sample_rate) == (24000, 0)
    assert first.samples == pcm(0, 1200, 2400)
    assert second.samples == pcm(1200, 0, -1200)
    assert done == TtsDone(
        duration_seconds=round(6 / 24000, 4),
        first_chunk_seconds=0.12,
        model="kokoro-82m",
        voice="af_heart",
    )
    # The engine was given the sentence and the profile's voice for `mother`.
    assert rig.engine.runs == [Utterance(SENTENCE, "af_heart")]
    assert rig.job.admitted == 0


def test_the_stream_has_the_shape_of_the_contracts_example() -> None:
    example = (contract_dir() / "tts-stream.txt").read_text(encoding="utf-8")
    wanted = [
        type(event) for event in iter_tts_stream(example.splitlines(keepends=True))
    ]
    assert [type(event) for event in Rig().events(body())] == wanted
    request = (contract_dir() / "tts-request.json").read_bytes()
    assert [type(event) for event in Rig().events(request)] == wanted


def test_an_engine_that_fails_part_way_ends_the_stream_with_one_error_event() -> None:
    rig = Rig()
    rig.engine.fail_after = 1
    rig.engine.error = RuntimeError("the vocoder failed\nwith a traceback")
    events = rig.events(body())
    assert [type(event) for event in events] == [TtsAudio, TtsError]
    assert events[1] == TtsError(error="the vocoder failed")
    assert rig.job.admitted == 0
    # A lost card marks the job not ready, and the next request is `503`.
    rig.engine.fail_after = 0
    rig.engine.error = RuntimeError("CUDA out of memory")
    assert rig.events(body()) == [TtsError(error="CUDA out of memory")]
    assert rig.job.health().ready is False
    refused = rig.post(body())
    assert refused.status == 503
    assert error_of(refused) == "tts is not ready: CUDA out of memory"


# --- the refusals (MV-1) -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (body(""), "TtsRequest.text is empty"),
        (body("   "), "TtsRequest.text is empty"),
        (
            body("a" * 501),
            "TtsRequest.text is 501 characters, over the 500 of one request",
        ),
        (
            body(voice="reflex"),
            "TtsRequest.voice 'reflex' is not a persona the server speaks as: mother",
        ),
        (
            body(voice="af_heart"),
            "TtsRequest.voice 'af_heart' is not a persona the server speaks as: mother",
        ),
        (body(format="opus"), "TtsRequest.format 'opus' is not: pcm16"),
        (b"{}", "TtsRequest is missing the field: text"),
        (b"not json", "the request body is not valid JSON"),
        (body(speed=2), "TtsRequest has an unknown field: speed"),
    ],
)
def test_a_request_that_is_not_one_sentence_for_mother_is_400(
    data: bytes, message: str
) -> None:
    rig = Rig()
    response = rig.post(data)
    assert response.status == 400
    assert error_of(response) == message
    assert rig.engine.runs == []


def test_500_characters_is_a_sentence() -> None:
    assert len(Rig().events(body("a" * 500))) == 3


def test_with_no_voice_chosen_the_job_is_not_ready_and_answers_503() -> None:
    rig = Rig(voice="")
    assert rig.job.health().reason == NO_VOICE
    response = rig.post(body())
    assert response.status == 503
    assert error_of(response) == "tts is not ready: no voice chosen"
    assert rig.engine.runs == []


def test_beyond_one_running_and_one_waiting_is_503_with_retry_after() -> None:
    rig = Rig()
    running = rig.post(body())
    assert running.status == 200 and rig.job.admitted == 1
    # A second waits for the first's place, on another thread.
    waiting: list[Response] = []
    thread = threading.Thread(target=lambda: waiting.append(rig.post(body())))
    thread.start()
    for _ in range(1000):
        if rig.job.admitted == 2:
            break
        threading.Event().wait(0.001)
    assert rig.job.admitted == 2
    refused = rig.post(body())
    assert refused.status == 503
    assert dict(refused.headers)["Retry-After"] == "1"
    assert error_of(refused) == "tts is busy: try again in a moment"
    # The first ends: the one that waited runs.
    assert not isinstance(running.body, bytes)
    assert len(list(running.body)) == 3
    thread.join(timeout=5.0)
    assert waiting[0].status == 200
    assert not isinstance(waiting[0].body, bytes)
    assert len(list(waiting[0].body)) == 3
    assert rig.job.admitted == 0


# --- cancel by close (MV-2) -----------------------------------------------------------------


def test_closing_the_stream_before_its_end_stops_the_engine_and_frees_the_place() -> (
    None
):
    rig = Rig(engine=FakeTtsEngine([pcm(1), pcm(2), pcm(3), pcm(4)]))
    response = rig.post(body())
    assert not isinstance(response.body, bytes)
    stream = iter(response.body)
    next(stream)
    assert rig.job.admitted == 1
    # The NUC hangs up: the HTTP layer closes the body.
    response.body.close()  # type: ignore[attr-defined]
    assert rig.engine.closed == 1 and rig.engine.finished == 0
    assert rig.job.admitted == 0
    assert list(stream) == []
    # The next sentence runs at once.
    assert len(rig.events(body())) == 5


# --- nothing kept (MV-3, MV-4) ----------------------------------------------------------------


def test_nothing_is_written_and_the_text_is_in_no_log_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    rig = Rig()
    secret = "The combination of the safe is nine four two."
    rig.events(body(secret))
    rig.post(body(secret, format="opus"))
    rig.post(body(""))
    assert list(tmp_path.iterdir()) == []
    assert os.listdir(tmp_path) == []
    assert len(rig.log) == 3
    for line in rig.log:
        assert "combination" not in line and "safe" not in line
    # IS-5's line: method, endpoint, size, duration, status.
    size = len(body(secret))
    assert rig.log[0] == f"POST /v1/tts {size} B 0.000 s 200"
    assert rig.log[1].endswith(" s 400") and rig.log[2].endswith(" s 400")


def test_each_request_stands_alone() -> None:
    rig = Rig()
    first = rig.events(body("One."))
    second = rig.events(body("Two."))
    assert first == second
    assert rig.engine.runs == [
        Utterance("One.", "af_heart"),
        Utterance("Two.", "af_heart"),
    ]
    # A change of voice in the profile applies at the next sentence, with no load.
    rig.voice = "bf_emma"
    done = rig.events(body("Three."))[-1]
    assert done.voice == "bf_emma" and rig.engine.loads == 1


# --- the engine's own pieces ---------------------------------------------------------------------


def test_a_sentence_is_cut_at_its_clause_ends() -> None:
    assert clauses("It is three, or near it; the tea: ready. Shall I pour?") == [
        "It is three,",
        "or near it;",
        "the tea:",
        "ready.",
        "Shall I pour?",
    ]
    assert clauses("  One clause  ") == ["One clause"]
    assert clauses("") == []
    # A number's comma and a time's colon have no space after them, and stay.
    assert clauses("It costs 1,200 at 3:15.") == ["It costs 1,200 at 3:15."]
    assert clauses(PREVIEW_LINE)[0] == "This is Mother."


def test_the_kokoro_engine_names_what_is_missing_and_never_fetches(
    tmp_path: Path,
) -> None:
    from autobot_server.job import NotReady

    directory = tmp_path / "models" / "kokoro" / "v1.0"
    engine = KokoroEngine(directory)
    assert engine.model == "kokoro-82m" and engine.sample_rate == 24000
    assert engine.voices() == ()
    with pytest.raises(
        NotReady, match="text-to-speech model file is missing: .*config.json"
    ):
        engine.load()
    (directory / "voices").mkdir(parents=True)
    (directory / "config.json").write_bytes(b"")
    (directory / "kokoro-v1_0.pth").write_bytes(b"")
    with pytest.raises(NotReady, match="has no voices"):
        engine.load()
    (directory / "voices" / "af_heart.pt").write_bytes(b"")
    (directory / "voices" / "notes.txt").write_bytes(b"")
    assert engine.voices() == ("af_heart",)
    with pytest.raises(NotReady, match="not loaded"):
        engine.run(Utterance("Hello.", "af_heart"))
    # Nothing was made beside what the test made.
    assert sorted(path.name for path in directory.iterdir()) == [
        "config.json",
        "kokoro-v1_0.pth",
        "voices",
    ]


def test_a_wav_is_built_in_memory_from_the_chunks() -> None:
    import io
    import wave

    audio = wav_bytes(iter([Chunk(pcm(1, 2), 24000), Chunk(pcm(3), 24000)]), 16000)
    with wave.open(io.BytesIO(audio), "rb") as reader:
        assert (
            reader.getframerate(),
            reader.getnchannels(),
            reader.getsampwidth(),
        ) == (
            24000,
            1,
            2,
        )
        assert reader.readframes(reader.getnframes()) == pcm(1, 2, 3)
    with wave.open(io.BytesIO(wav_bytes(iter(()), 16000)), "rb") as reader:
        assert (reader.getframerate(), reader.getnframes()) == (16000, 0)
