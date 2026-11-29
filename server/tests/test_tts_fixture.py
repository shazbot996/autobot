"""`autobot_server.tts_fixture`: the echo check's clip of the server's voice (MV-26).

The engine is a fake: nothing here needs torch or a card. The one file the
module ever writes is the fixture, and the tests write it under `tmp_path`.
"""

from __future__ import annotations

import io
import tomllib
import wave
from pathlib import Path

import numpy as np
import pytest

from autobot_server import tts_fixture
from autobot_server.config import checkout_root
from autobot_server.tts import Utterance
from autobot_server.tts_fixture import (
    FIXTURE,
    SAMPLE_RATE,
    FixtureError,
    build,
    lines,
    phrases,
    resample,
    write_wav,
)
from tests.server_fakes import FakeTtsEngine

SHIPPED = checkout_root() / "config" / "autobot.toml"


def engine(seconds: float = 0.5, rate: int = 24000) -> FakeTtsEngine:
    tone = (
        4000 * np.sin(2 * np.pi * 220 * np.arange(int(rate * seconds)) / rate)
    ).astype("<i2")
    return FakeTtsEngine([tone.tobytes()], sample_rate=rate)


def test_the_clip_says_the_wake_phrase_and_each_reflex_of_the_shipped_file() -> None:
    wake, reflexes = phrases(tomllib.loads(SHIPPED.read_text(encoding="utf-8")))
    assert wake == "autobot"
    assert reflexes[:3] == ["cancel", "check progress", "stop talking"]
    assert lines(wake, reflexes)[:2] == ["Autobot, cancel.", "Autobot, check progress."]
    with pytest.raises(FixtureError, match="no wake phrase"):
        phrases({"reflexes": [{"phrase": "cancel"}]})
    with pytest.raises(FixtureError, match="no reflex phrase"):
        phrases({"wake_phrases": [{"phrase": "autobot"}]})


def test_the_clip_is_each_line_in_the_voice_a_second_apart_at_16_khz() -> None:
    fake = engine(0.5)
    pcm = build(fake, "af_heart", "autobot", ["cancel", "stop talking"])
    assert fake.runs == [
        Utterance("Autobot, cancel.", "af_heart"),
        Utterance("Autobot, stop talking.", "af_heart"),
    ]
    samples = np.frombuffer(pcm, dtype="<i2")
    # Lead 0.8 s, half a second, a second apart, half a second, tail 1.2 s.
    assert len(samples) == int(SAMPLE_RATE * (0.8 + 0.5 + 1.0 + 0.5 + 1.2))
    lead = samples[: int(0.8 * SAMPLE_RATE)]
    spoken = samples[int(0.8 * SAMPLE_RATE) : int(1.3 * SAMPLE_RATE)]
    gap = samples[int(1.4 * SAMPLE_RATE) : int(2.2 * SAMPLE_RATE)]
    # Speech where the lines are, and only the low noise between them.
    assert np.abs(spoken).max() > 3000
    assert np.abs(lead).max() < 400 and np.abs(gap).max() < 400
    assert np.abs(lead).max() > 0
    # The noise is seeded: the same clip every time.
    assert build(engine(0.5), "af_heart", "autobot", ["cancel", "stop talking"]) == pcm
    with pytest.raises(FixtureError, match="made no audio"):
        build(FakeTtsEngine([]), "af_heart", "autobot", ["cancel"])


def test_resampling_keeps_the_length_in_seconds_and_the_tone() -> None:
    rate = 24000
    tone = 4000 * np.sin(2 * np.pi * 220 * np.arange(rate) / rate)
    out = resample(tone, rate)
    assert len(out) == SAMPLE_RATE
    assert 3500 < np.abs(out).max() <= 4000
    assert resample(tone, SAMPLE_RATE) is tone
    assert len(resample(np.zeros(0), rate)) == 0


def test_the_file_is_a_16_khz_mono_16_bit_wav(tmp_path: Path) -> None:
    pcm = build(engine(0.25), "af_heart", "autobot", ["cancel"])
    path = tmp_path / "fixtures" / "echo-check-mother-server.wav"
    write_wav(path, pcm)
    with wave.open(io.BytesIO(path.read_bytes()), "rb") as reader:
        assert (
            reader.getframerate(),
            reader.getnchannels(),
            reader.getsampwidth(),
        ) == (
            16000,
            1,
            2,
        )
        assert reader.readframes(reader.getnframes()) == pcm
    assert [found.name for found in tmp_path.rglob("*") if found.is_file()] == [
        path.name
    ]
    assert FIXTURE == Path("tests/fixtures/audio/echo-check-mother-server.wav")


def test_it_refuses_off_the_server_host_and_without_a_voice(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[Path] = []

    def make(path: Path) -> FakeTtsEngine:
        made.append(path)
        return engine()

    assert tts_fixture.main(lambda: "branch", make) == 1
    assert "GAMEON1" in capsys.readouterr().err
    # On the host, with the shipped file: no voice is chosen, so nothing is made.
    assert tts_fixture.main(lambda: "GAMEON1", make) == 1
    assert "names no voice" in capsys.readouterr().err
    assert made == []


def test_the_make_target_is_there_and_names_the_file() -> None:
    makefile = (checkout_root() / "Makefile").read_text(encoding="utf-8")
    assert "server-echo-fixture: server-venv-check ## GAMEON1:" in makefile
    assert "@$(SERVER_PYTHON) -m autobot_server.tts_fixture" in makefile
