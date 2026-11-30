"""`autobot_server.contract`: the server reads every example under `server/contract/` (IS-12).

The NUC's suite reads the same files through `autobot.server.contract`; a
field renamed in an example, or in either side's shape, fails one of them.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from autobot_server.contract import (
    TTS_TEXT_CHARS,
    ChatRequest,
    ChatResponse,
    ContractError,
    ContractInfo,
    Health,
    JobHealth,
    RouteRequest,
    RouteResponse,
    Shape,
    SttRequest,
    SttResponse,
    TtsAudio,
    TtsDone,
    TtsError,
    TtsRequest,
    contract_dir,
    contract_version,
    format_event,
    iter_stream,
    iter_tts_stream,
)

EXAMPLES: dict[str, type[Shape]] = {
    "contract.json": ContractInfo,
    "health.json": Health,
    "stt-request.json": SttRequest,
    "stt-response.json": SttResponse,
    "route-request.json": RouteRequest,
    "route-response.json": RouteResponse,
    "chat-request.json": ChatRequest,
    "chat-response.json": ChatResponse,
    "tts-request.json": TtsRequest,
}
STREAM = "chat-stream.txt"
TTS_STREAM = "tts-stream.txt"


def example(name: str) -> Any:
    return json.loads((contract_dir() / name).read_text(encoding="utf-8"))


def normalised(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def test_every_example_has_a_shape() -> None:
    assert {path.name for path in contract_dir().iterdir()} == {
        *EXAMPLES,
        STREAM,
        TTS_STREAM,
    }


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_an_example_reads_back_as_it_stands(name: str) -> None:
    data = example(name)
    assert normalised(EXAMPLES[name].from_json(data).to_json()) == normalised(data)


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_a_renamed_field_is_refused(name: str) -> None:
    data = example(name)
    first = next(iter(data))
    data[f"{first}_renamed"] = data.pop(first)
    with pytest.raises(ContractError, match=f"unknown field: {first}_renamed"):
        EXAMPLES[name].from_json(data)


def test_the_stream_example_reads_back_as_it_stands() -> None:
    text = (contract_dir() / STREAM).read_text(encoding="utf-8")
    events = list(iter_stream(text.splitlines(keepends=True)))
    assert "".join(format_event(event) for event in events) == text


def test_the_version_is_read_from_contract_json() -> None:
    assert contract_version() == "1.2"


# --- Mother's voice: `/v1/tts` and the `tts` job (MV-1, MV-2, MV-5, MV-6) ----------


def test_the_tts_stream_example_reads_back_as_it_stands() -> None:
    text = (contract_dir() / TTS_STREAM).read_text(encoding="utf-8")
    events = list(iter_tts_stream(text.splitlines(keepends=True)))
    assert [type(event) for event in events] == [TtsAudio, TtsAudio, TtsDone]
    assert "".join(format_event(event) for event in events) == text
    first, second, done = events
    assert isinstance(first, TtsAudio) and isinstance(second, TtsAudio)
    # The rate is in the first chunk only; the samples are 16-bit PCM.
    assert (first.sample_rate, second.sample_rate) == (24000, 0)
    assert len(first.samples) == 12 and len(second.samples) == 12
    assert TtsAudio.from_samples(first.samples, 24000) == first
    assert isinstance(done, TtsDone) and done.voice == "af_heart"


def test_an_error_event_and_a_chat_event_in_a_tts_stream() -> None:
    lines = ["event: error\n", 'data: {"error": "CUDA out of memory"}\n', "\n"]
    assert list(iter_tts_stream(lines)) == [TtsError(error="CUDA out of memory")]
    assert format_event(TtsError(error="x")) == 'event: error\ndata: {"error": "x"}\n\n'
    with pytest.raises(
        ContractError, match="'token' is not one of: audio, done, error"
    ):
        list(iter_tts_stream(["event: token\n", 'data: {"text": "hi"}\n', "\n"]))
    with pytest.raises(ContractError, match="samples_base64 is not base64"):
        _ = TtsAudio(samples_base64="not base64!").samples


def test_the_tts_request_is_one_sentence_for_mother_in_pcm16() -> None:
    request = TtsRequest.from_json(example("tts-request.json"))
    assert (request.voice, request.format) == ("mother", "pcm16")
    assert 0 < len(request.text) <= TTS_TEXT_CHARS == 500
    assert TtsRequest(text="Hello.").to_json() == {
        "text": "Hello.",
        "voice": "mother",
        "format": "pcm16",
    }


def test_health_has_the_tts_job_and_no_tts_flag() -> None:
    data = example("health.json")
    assert "tts" not in data
    health = Health.from_json(data)
    assert health.jobs.tts == JobHealth(
        ready=False, model="kokoro-82m", reason="no voice chosen"
    )
    # A job's voice is left out while it has none, and carried when it has one.
    assert "voice" not in health.jobs.tts.to_json()
    ready = JobHealth(ready=True, model="kokoro-82m", voice="af_heart")
    assert ready.to_json()["voice"] == "af_heart"
    assert JobHealth.from_json(ready.to_json()) == ready
    # Half a gigabyte moved from speech-to-text: the total is what it was.
    budget = health.budget
    assert (budget.stt_mib, budget.tts_mib, budget.total_mib) == (2560, 512, 10752)
    assert budget.total_mib == (
        budget.stt_mib
        + budget.tts_mib
        + budget.llm_weights_mib
        + budget.llm_kv_cache_mib
        + budget.cuda_contexts_mib
    )
