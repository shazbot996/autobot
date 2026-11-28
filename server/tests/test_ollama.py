"""`autobot_server.ollama`: what the console reads of the runtime, and the pull (IC-12)."""

from __future__ import annotations

import urllib.error

import pytest

from autobot_server.job import NotReady
from autobot_server.ollama import (
    LoadedModel,
    ModelInfo,
    Ollama,
    PullProgress,
    fits,
    parse_parameters,
)
from tests.server_fakes import FakeOllamaHttp

GIB = 1024**3

TAGS = {
    "models": [
        {
            "name": "qwen3:8b",
            "model": "qwen3:8b",
            "size": 5225388164,
            "details": {
                "family": "qwen3",
                "parameter_size": "8.2B",
                "quantization_level": "Q4_K_M",
            },
        },
        {"name": "llama3.1:latest", "size": 4920753328},
        "not a model",
    ]
}
PS = {
    "models": [
        {
            "name": "qwen3:8b",
            "model": "qwen3:8b",
            "size": 6700000000,
            "size_vram": 6651000000,
        }
    ]
}
SHOW = {
    "parameters": (
        'repeat_penalty 1\nstop "<|im_start|>"\nstop "<|im_end|>"\n'
        "temperature 0.6\ntop_k 20\ntop_p 0.95\n"
    ),
    "details": {"family": "qwen3"},
}
PULL = [
    {"status": "pulling manifest"},
    {"status": "pulling a3de86cd1c13", "digest": "sha256:a3de", "total": 5225374720},
    {
        "status": "pulling a3de86cd1c13",
        "digest": "sha256:a3de",
        "total": 5225374720,
        "completed": 1048576,
    },
    {"status": "verifying sha256 digest"},
    {"status": "success"},
]


def ollama(http: FakeOllamaHttp) -> Ollama:
    return Ollama("http://127.0.0.1:11434", "qwen3:8b", 8192, opener=http)


def test_tags_lists_the_models_with_family_parameters_and_quantization() -> None:
    http = FakeOllamaHttp({"/api/tags": TAGS})
    first, second = ollama(http).tags()
    assert first == ModelInfo(
        name="qwen3:8b",
        size_bytes=5225388164,
        family="qwen3",
        parameter_size="8.2B",
        quantization="Q4_K_M",
    )
    # A model listed without its details is still listed.
    assert second == ModelInfo(name="llama3.1:latest", size_bytes=4920753328)
    assert http.requests == [("/api/tags", None)]
    assert all(reply.closed for reply in http.replies)


def test_check_still_finds_the_model_among_the_tags() -> None:
    http = FakeOllamaHttp({"/api/tags": TAGS})
    ollama(http).check()
    Ollama("http://127.0.0.1:11434", "llama3.1", 8192, opener=http).check()
    with pytest.raises(NotReady, match="'ollama pull other:8b' fetches it"):
        Ollama("http://127.0.0.1:11434", "other:8b", 8192, opener=http).check()
    assert set(http.paths) == {"/api/tags"}


def test_ps_lists_what_is_loaded_and_its_vram() -> None:
    http = FakeOllamaHttp({"/api/ps": PS})
    assert ollama(http).ps() == (
        LoadedModel(name="qwen3:8b", size_vram_bytes=6651000000),
    )
    assert ollama(FakeOllamaHttp({"/api/ps": {"models": []}})).ps() == ()
    assert ollama(FakeOllamaHttp({"/api/ps": {}})).ps() == ()


def test_show_gives_the_models_own_default_parameters() -> None:
    http = FakeOllamaHttp({"/api/show": SHOW})
    assert ollama(http).show("qwen3:8b") == {
        "repeat_penalty": "1",
        "stop": '"<|im_start|>", "<|im_end|>"',
        "temperature": "0.6",
        "top_k": "20",
        "top_p": "0.95",
    }
    assert http.requests == [("/api/show", {"model": "qwen3:8b"})]
    # A model that carries none has none.
    assert ollama(FakeOllamaHttp({"/api/show": {"details": {}}})).show("x") == {}
    assert parse_parameters("\n  temperature   0.7  \nalone\n") == {
        "temperature": "0.7"
    }


def test_a_pull_yields_its_progress_with_the_total_from_the_second_line() -> None:
    http = FakeOllamaHttp({"/api/pull": PULL})
    pull = ollama(http).pull("qwen3:8b")
    assert http.requests == [("/api/pull", {"model": "qwen3:8b", "stream": True})]
    first = next(pull)
    assert first == PullProgress(status="pulling manifest", total=0, completed=0)
    second = next(pull)
    # The size is known as soon as a line carries it.
    assert second == PullProgress("pulling a3de86cd1c13", total=5225374720, completed=0)
    rest = list(pull)
    assert rest[0].completed == 1048576
    # A line without figures keeps the last ones.
    assert rest[1] == PullProgress("verifying sha256 digest", 5225374720, 1048576)
    assert rest[-1].status == "success"
    assert http.replies[0].closed


def test_closing_the_iterator_closes_the_reply_which_cancels_the_pull() -> None:
    http = FakeOllamaHttp({"/api/pull": PULL})
    pull = ollama(http).pull("qwen3:8b")
    next(pull)
    next(pull)
    (reply,) = http.replies
    assert not reply.closed
    pull.close()
    assert reply.closed and pull.closed
    # Nothing more is read, and nothing more is yielded.
    assert list(pull) == []
    assert reply.read == 2
    pull.close()


def test_a_pull_ollama_refuses_is_one_line() -> None:
    http = FakeOllamaHttp(
        {
            "/api/pull": [
                {"status": "pulling manifest"},
                {"error": "pull model manifest: file does not exist"},
            ]
        }
    )
    pull = ollama(http).pull("nothing:1b")
    next(pull)
    with pytest.raises(NotReady) as refused:
        next(pull)
    assert str(refused.value) == (
        "the runtime failed: pull model manifest: file does not exist"
    )
    assert http.replies[0].closed


def test_a_runtime_that_is_away_is_one_line_for_every_call() -> None:
    http = FakeOllamaHttp()
    http.error = urllib.error.URLError("Connection refused")
    client = ollama(http)
    for call in (
        client.tags,
        client.ps,
        lambda: client.show("x"),
        lambda: client.pull("x"),
    ):
        with pytest.raises(NotReady) as refused:
            call()
        assert str(refused.value) == (
            "the runtime at http://127.0.0.1:11434 is not answering: Connection refused"
        )
    # A path the runtime does not have is refused in its own words.
    with pytest.raises(NotReady, match="the runtime refused /api/ps: 404 not found"):
        ollama(FakeOllamaHttp()).ps()


def test_a_model_fits_when_its_weights_and_its_cache_fit_the_budget() -> None:
    qwen = ModelInfo(name="qwen3:8b", size_bytes=5225388164)
    assert fits(qwen, 8192)
    assert fits(qwen, 10240, "f16")
    # The cache overruns 1536 MiB at f16, and fits at q8_0.
    assert not fits(qwen, 12288, "f16")
    assert fits(qwen, 12288, "q8_0")
    # Weights over 5120 MiB do not fit, whatever the context.
    big = ModelInfo(name="qwen3:14b", size_bytes=9 * GIB)
    assert not fits(big, 8192)
    assert fits(ModelInfo(name="edge", size_bytes=5 * GIB), 8192)
    assert not fits(ModelInfo(name="edge", size_bytes=5 * GIB + 1), 8192)
