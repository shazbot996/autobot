"""autobot's speech, rendered by the daemon and played by the device (DK-19 to DK-21)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from daemon_fakes import MAC, Bench, FakePage, reflex

from autobot.agents.speech import Speaker
from autobot.daemon.device_audio import CHUNK_SAMPLES, DeviceAudio
from autobot.tui.audio import AudioError, Clip, StreamBuffer

RATE = 22050


class Clock:
    def __init__(self) -> None:
        self.now = 50.0

    def __call__(self) -> float:
        return self.now


def clip(samples: int = 10000, value: int = 3000) -> Clip:
    return Clip(np.full(samples, value, dtype=np.int16), RATE)


def backend(page: FakePage | None = None) -> tuple[DeviceAudio, Clock]:
    clock = Clock()
    audio = DeviceAudio("autobot_ec_sink", clock, lambda: ("It is three.", "reflex"))
    audio.page = page
    return audio, clock


# --- the backend by itself -------------------------------------------------------------


def test_a_clip_is_a_speech_event_its_chunks_and_a_speech_end() -> None:
    page = FakePage()
    audio, _clock = backend(page)
    audio.play(clip(10000), 0)
    speech, first, second, third, end = page.sent
    assert speech == {
        "event": "speech",
        "id": 1,
        "text": "It is three.",
        "persona": "reflex",
        "sample_rate": RATE,
        "hold_seconds": round(10000 / RATE, 2),
    }
    # Three chunks of at most 4,096 samples of 16-bit PCM, in order.
    assert [len(chunk) for chunk in (first, second, third)] == [
        CHUNK_SAMPLES * 2,
        CHUNK_SAMPLES * 2,
        (10000 - 2 * CHUNK_SAMPLES) * 2,
    ]
    assert b"".join(page.binary) == clip(10000).samples.astype("<i2").tobytes()
    assert end == {"event": "speech-end", "id": 1}


def test_a_line_is_in_flight_until_the_page_says_it_played() -> None:
    page = FakePage()
    audio, clock = backend(page)
    assert not audio.playing
    audio.play(clip(), 0)
    assert audio.playing
    clock.now += 0.3
    assert audio.playing
    # Another line's answer is not this one's.
    audio.played(7, 0.4)
    assert audio.playing
    audio.played(1, 0.46)
    assert not audio.playing and audio.last_played == (1, 0.46)


def test_a_page_that_never_answers_is_given_up_on_after_the_lines_own_length() -> None:
    page = FakePage()
    audio, clock = backend(page)
    audio.play(clip(RATE), 0)
    clock.now += 2.9
    assert audio.playing
    clock.now += 0.2
    assert not audio.playing


def test_a_stream_goes_out_as_it_fills_and_ends_when_it_has() -> None:
    page = FakePage()
    audio, clock = backend(page)
    buffer = StreamBuffer(24000)
    audio.play_stream(buffer, 0)
    assert page.last("speech")["sample_rate"] == 24000
    assert page.binary == [] and audio.playing
    buffer.append(np.full(1200, 5, dtype=np.int16))
    audio.tick()
    buffer.append(np.full(2400, 6, dtype=np.int16))
    audio.tick()
    audio.tick()
    # Each chunk left as it arrived: nothing is held back for the end.
    assert [len(chunk) // 2 for chunk in page.binary] == [1200, 2400]
    assert page.events("speech-end") == []
    buffer.finish()
    audio.tick()
    assert page.last("speech-end") == {"event": "speech-end", "id": 1}
    # It is still in flight until the page has played it.
    clock.now += 0.1
    assert audio.playing
    audio.played(1, 0.15)
    assert not audio.playing


def test_stop_tells_the_page_to_drop_what_it_has_and_nothing_when_nothing_plays() -> (
    None
):
    page = FakePage()
    audio, _clock = backend(page)
    audio.stop_playback()
    assert page.sent == []
    audio.play(clip(), 0)
    audio.stop_playback()
    assert page.json[-1] == {"event": "stop"} and not audio.playing
    # A stream that is cut sends nothing more.
    buffer = StreamBuffer(24000)
    audio.play_stream(buffer, 0)
    audio.stop_playback()
    sent = len(page.sent)
    buffer.append(np.full(1200, 5, dtype=np.int16))
    audio.tick()
    assert len(page.sent) == sent


def test_with_no_page_nothing_is_sent_and_nothing_is_in_flight() -> None:
    audio, _clock = backend(None)
    audio.play(clip(), 0)
    audio.play_stream(StreamBuffer(24000), 0)
    audio.tick()
    assert not audio.playing


def test_the_stand_in_device_resolves_as_the_sound_card_does() -> None:
    from autobot.audio_check import resolve_device

    audio, _clock = backend()
    assert resolve_device("autobot_ec_sink", "output", audio.query_devices()) == 0
    numbered = DeviceAudio(3, Clock())
    assert resolve_device(3, "output", numbered.query_devices()) == 3
    assert audio.supports(0, "output", 22050) and not audio.supports(0, "input", 16000)
    with pytest.raises(AudioError, match="heard through the relay"):
        audio.open_input(0, 16000, 1280, lambda block: None)


# --- on a device's session ---------------------------------------------------------------


def big_voice(text: str, voice: str, models_root: Path) -> Clip:
    """A voice whose every line is three chunks long."""
    return clip(10000)


def test_a_speaker_on_a_device_holds_that_devices_source_and_sends_the_line(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    bench.services._voice = big_voice  # type: ignore[assignment]
    device, page = bench.open()
    face = device.model.context
    speaker = Speaker("It is three.")
    speaker.start(face)
    bench.frames(0.1)
    speaker.tick(face)
    speech = page.last("speech")
    assert (speech["text"], speech["persona"], speech["sample_rate"]) == (
        "It is three.",
        "reflex",
        RATE,
    )
    assert len(page.binary) == 3 and page.last("speech-end")["id"] == speech["id"]
    # The hold is asked of the device's own source, for the clip's length.
    hold = next(command for command in bench.commands() if command[0] == "hold")
    assert hold == ["hold", "--seconds", f"{10000 / RATE:.2f}", "--source", MAC]
    # Nothing was played on the NUC's speaker: the device plays it.
    assert bench.services.room_audio().played == []  # type: ignore[attr-defined]
    assert face.playing and not speaker.done


def test_a_second_line_waits_until_the_page_has_played_the_first(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    face = device.model.context
    first, second = Speaker("One."), Speaker("Two.")
    first.start(face)
    bench.frames(0.1)
    first.tick(face)
    assert [event["text"] for event in page.events("speech")] == ["One."]
    # The first clip's own time passes on the clock, but the page has not said so.
    bench.frames(0.5)
    first.tick(face)
    assert not first.done and face.playing
    # One line in flight: the second is not sent (DK-21).
    assert [event["text"] for event in page.events("speech")] == ["One."]
    page.says("played", id=page.last("speech")["id"], seconds=0.26)
    bench.frames(0.1)
    first.tick(face)
    assert first.done
    assert isinstance(device.audio, DeviceAudio)
    assert device.audio.last_played == (1, 0.26)
    second.start(face)
    bench.frames(0.1)
    second.tick(face)
    assert [event["text"] for event in page.events("speech")] == ["One.", "Two."]


QUIET_AT_ONCE = """
[[reflexes]]
phrase = "stop talking"
action = "quiet"
"""


def test_stop_talking_on_a_device_sends_stop_and_the_queued_line_is_never_sent(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, extra=QUIET_AT_ONCE)
    device, page = bench.open()
    bench.wake(page)
    face = device.model.context
    speaking = Speaker("A long answer, first part.")
    waiting = Speaker("A long answer, second part.")
    speaking.start(face)
    bench.frames(0.1)
    speaking.tick(face)
    waiting.start(face)
    waiting.tick(face)
    # The first line is in flight to the page, which is still playing it.
    assert face.playing
    assert [event["text"] for event in page.events("speech")][-1] == (
        "A long answer, first part."
    )
    # The `quiet` reflex, heard from the device over autobot's speech (DK-20).
    bench.sessions.feed([reflex("stop talking", "quiet", MAC)])
    bench.frames(0.1)
    # Only the first line was ever sent: the second waited its turn behind it.
    # What follows the stop is the heard tone, a line with no words.
    lines = [event["text"] for event in page.events("speech") if event["text"]]
    assert lines[-1] == "A long answer, first part."
    assert {"event": "stop"} in [
        {key: value for key, value in event.items() if key != "session"}
        for event in page.json
    ]
    # Nothing of the answer plays: only the heard tone, once it is its turn.
    assert not face.playing or face.chime_pending
    for _ in range(5):
        bench.frames(0.1)
        speaking.tick(face)
        waiting.tick(face)
    # Both lines ended unsaid, and the queued one never left for the page.
    assert speaking.done and waiting.done
    said = [event["text"] for event in page.events("speech")]
    assert "A long answer, second part." not in said
    # The hush was shown as a barge-in on the device's own session.
    assert bench.published("mark", MAC)[-1]["mark"] == "barge-in"


def test_mothers_server_voice_goes_to_the_device_at_its_own_rate(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    face = device.model.context
    face.saying = ("The sky is blue.", "mother")
    buffer = StreamBuffer(24000)
    face.play_stream(buffer)
    buffer.append(np.full(2400, 1000, dtype=np.int16))
    buffer.finish()
    bench.frames(0.1)
    speech = page.last("speech")
    assert (speech["persona"], speech["sample_rate"]) == ("mother", 24000)
    assert sum(len(chunk) for chunk in page.binary) == 2400 * 2
    assert page.last("speech-end")["id"] == speech["id"]
    # The mouth followed the samples as they were sent.
    assert face.playing


def test_what_the_face_measured_is_published_beside_the_round_trip(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    device, page = bench.open()
    device.model.detail.append("first token after 0.41 s")
    device.model.detail.append("first word after 1.20 s")
    device.model.detail.append("voice: server")
    device.model.detail.append("something else")
    bench.frames(0.1)
    assert page.last("measure")["lines"] == [
        "first token after 0.41 s",
        "first word after 1.20 s",
        "voice: server",
    ]
    device.model.detail.append("voice: fell back to piper: the server answered 503")
    bench.frames(0.1)
    assert page.last("fallback")["reason"] == "the server answered 503"


def test_a_line_played_while_one_is_in_flight_waits_its_turn_in_the_backend() -> None:
    """Two speakers at once still give the page one line at a time (DK-21)."""
    page = FakePage()
    audio, clock = backend(page)
    audio.play(clip(4000), 0)
    audio.play(clip(4000, value=7), 0)
    buffer = StreamBuffer(24000)
    audio.play_stream(buffer, 0)
    assert [event["id"] for event in page.events("speech")] == [1]
    assert audio.playing
    audio.played(1, 0.18)
    # The second leaves now, whole; the stream still waits behind it.
    assert [event["id"] for event in page.events("speech")] == [1, 2]
    assert audio.playing
    audio.played(2, 0.18)
    assert [event["id"] for event in page.events("speech")] == [1, 2, 3]
    assert page.last("speech")["sample_rate"] == 24000
    buffer.append(np.full(240, 1, dtype=np.int16))
    buffer.finish()
    audio.tick()
    audio.played(3, 0.01)
    assert not audio.playing
    # A page that never answers does not hold the next line back for ever.
    audio.play(clip(RATE), 0)
    audio.play(clip(RATE), 0)
    clock.now += 3.1
    assert audio.playing
    assert [event["id"] for event in page.events("speech")][-2:] == [4, 5]
