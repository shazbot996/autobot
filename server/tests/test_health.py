"""`autobot_server.health` and `gpu`: what `/health` reports, and the VRAM budget (IS-10, IS-11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from autobot_server.contract import GpuMemory, Health, JobHealth, contract_version
from autobot_server.gpu import (
    TOTAL_MIB,
    GpuError,
    budget,
    check_budget,
    find_nvidia_smi,
    parse_memory,
)
from autobot_server.health import health
from autobot_server.job import Job, NotReady
from tests.server_fakes import (
    FakeClock,
    FakeEngine,
    FakeGpu,
    FakeTtsEngine,
    health_jobs,
    tts_job,
)


def test_the_budget_is_that_of_is_10() -> None:
    plan = budget()
    assert (
        plan.stt_mib,
        plan.tts_mib,
        plan.llm_weights_mib,
        plan.llm_kv_cache_mib,
        plan.cuda_contexts_mib,
    ) == (2560, 512, 5120, 1536, 1024)
    assert plan.total_mib == TOTAL_MIB == 10752


def test_the_budget_fits_the_2080_ti() -> None:
    check_budget(FakeGpu(used_mib=300, free_mib=10964))


def test_a_card_too_small_for_the_budget_stops_the_server_in_one_line() -> None:
    with pytest.raises(
        GpuError, match="budget of 10752 MiB exceeds the card's 8192 MiB"
    ):
        check_budget(FakeGpu(used_mib=300, free_mib=7892))


def test_nvidia_smis_figures_are_read() -> None:
    assert parse_memory("7650, 3360\n") == GpuMemory(used_mib=7650, free_mib=3360)


@pytest.mark.parametrize("output", ["", "N/A, N/A", "7650"])
def test_nvidia_smi_without_figures_is_one_line(output: str) -> None:
    with pytest.raises(GpuError, match="nvidia-smi gave no memory figures"):
        parse_memory(output)


def test_health_reports_every_job_and_the_card() -> None:
    answer = health(health_jobs(), FakeGpu(), contract_version())
    assert answer.contract_version == "1.2"
    # The fourth job is there, and the reserved flag is gone (MV-5).
    assert "tts" not in answer.to_json()
    assert answer.jobs.tts == JobHealth(
        ready=False, model="kokoro-82m", reason="no voice chosen"
    )
    assert answer.jobs.stt.ready and answer.jobs.stt.model == "large-v3-turbo"
    assert answer.gpu == GpuMemory(used_mib=7650, free_mib=3360)
    assert answer.budget == budget()
    assert Health.from_json(answer.to_json()) == answer


def test_a_job_not_ready_says_why_and_its_model_is_not_touched() -> None:
    engine = FakeEngine("qwen3:8b")
    engine.load_error = NotReady("model qwen3:8b is not in Ollama")
    chat: Job[object, object] = Job("chat", engine)
    chat.start()
    jobs = {**health_jobs(), "chat": chat}
    before = (engine.loads, engine.warm_ups, len(engine.runs))
    answer = health(jobs, FakeGpu(), "1")
    assert (engine.loads, engine.warm_ups, len(engine.runs)) == before
    assert not answer.jobs.chat.ready
    assert answer.jobs.chat.reason == "model qwen3:8b is not in Ollama"
    assert answer.jobs.chat.model == "qwen3:8b"


def test_health_answers_when_the_card_cannot_be_read() -> None:
    answer = health(health_jobs(), FakeGpu(broken=True), "1")
    assert answer.gpu == GpuMemory(used_mib=0, free_mib=0)


def test_nvidia_smi_is_found_on_the_path_or_where_wsl_puts_it(tmp_path: Path) -> None:
    on_path = tmp_path / "bin"
    on_path.mkdir()
    tool = on_path / "nvidia-smi"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    wsl = tmp_path / "wsl" / "nvidia-smi"
    assert find_nvidia_smi(str(on_path), wsl) == str(tool)

    # A systemd user unit's PATH has no /usr/lib/wsl/lib.
    empty = tmp_path / "empty"
    empty.mkdir()
    wsl.parent.mkdir()
    wsl.write_text("")
    assert find_nvidia_smi(str(empty), wsl) == str(wsl)

    wsl.unlink()
    with pytest.raises(GpuError, match="nvidia-smi not found"):
        find_nvidia_smi(str(empty), wsl)


# --- the `tts` job (MV-5, MV-6, MV-18) ------------------------------------------------


def test_tts_with_a_voice_and_a_warm_engine_is_ready_and_names_the_voice() -> None:
    engine = FakeTtsEngine()
    jobs = {**health_jobs(), "tts": tts_job(engine, "af_heart")}
    answer = health(jobs, FakeGpu(), contract_version())
    assert answer.jobs.tts == JobHealth(
        ready=True, model="kokoro-82m", reason="", voice="af_heart"
    )
    assert (engine.loads, engine.warm_ups) == (1, 1)
    assert answer.to_json()["jobs"]["tts"]["voice"] == "af_heart"


def test_tts_without_a_voice_is_not_ready_whatever_the_engine_says() -> None:
    engine = FakeTtsEngine()
    job = tts_job(engine, "")
    assert job.health() == JobHealth(
        ready=False, model="kokoro-82m", reason="no voice chosen"
    )
    assert job.state == "not ready"


def test_tts_out_of_memory_leaves_the_other_jobs_ready() -> None:
    """It loads last and gives way first: only `tts` is not ready (MV-6)."""
    import threading

    from autobot_server.job import Job, Readiness, keep_warm

    engine = FakeTtsEngine()
    engine.load_error = RuntimeError("CUDA out of memory. Tried to allocate 320 MiB")
    clock = FakeClock()
    others: dict[str, Readiness] = {
        name: Job(name, FakeEngine(model), clock=clock)
        for name, model in (("stt", "large-v3-turbo"), ("route", "q"), ("chat", "q"))
    }
    from autobot_server.tts import TtsJob

    tts = TtsJob(Job("tts", engine, clock=clock), lambda: "af_heart")
    jobs: dict[str, Readiness] = {**others, "tts": tts}
    # `tts` is the last the server starts.
    assert list(jobs)[-1] == "tts"
    stop = threading.Event()
    stop_after = iter([False, True])
    stop.wait = lambda timeout=None: next(stop_after)  # type: ignore[method-assign]
    keep_warm(jobs.values(), stop)
    answer = health(jobs, FakeGpu(), contract_version())
    assert answer.jobs.stt.ready and answer.jobs.route.ready and answer.jobs.chat.ready
    assert answer.jobs.tts.ready is False
    assert answer.jobs.tts.reason == "CUDA out of memory. Tried to allocate 320 MiB"
    # It is tried again later, and is ready once the card has room.
    engine.load_error = None
    clock.advance(31.0)
    tts.tick()
    assert health(jobs, FakeGpu(), contract_version()).jobs.tts.ready is True


def test_a_server_built_without_the_job_says_so() -> None:
    jobs = {name: job for name, job in health_jobs().items() if name != "tts"}
    answer = health(jobs, FakeGpu(), contract_version())
    assert answer.jobs.tts == JobHealth(
        ready=False, model="", reason="no text-to-speech engine"
    )
