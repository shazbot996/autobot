"""`autobot_server.eval`: the scoring, on a fake runtime (IS-26).

The evaluation itself runs on `GAMEON1` against a real model. Here only its
arithmetic is tested: what counts as right, valid and within the budget, and
what the report file holds. No model is asked.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from autobot_server import eval as evaluation
from autobot_server.config import ServerSettings, checkout_root, parse_settings
from autobot_server.contract import NO_AGENT, Tokens
from autobot_server.eval import (
    CHAT_FIRST_TOKEN_BUDGET_SECONDS,
    ROUTE_BUDGET_SECONDS,
    UTTERANCES,
    EvalError,
    Fixture,
    Utterance,
    chat_example,
    chosen_profile,
    evaluate,
    example_agents,
    favoured,
    load_fixtures,
    load_sentences,
    load_speech,
    load_utterances,
    load_voice,
    report_path,
    score_chat,
    score_route,
    score_stt,
    score_tts,
    spoken_words,
    summary_lines,
    word_error_rate,
    word_errors,
)
from autobot_server.job import NotReady
from autobot_server.profiles import (
    Profile,
    Sampling,
    SttOptions,
    TtsOptions,
    first_profile,
    to_table,
)
from autobot_server.runtime import Answer
from autobot_server.stt import Transcribed, decode_wav
from autobot_server.stt import Utterance as Speech
from autobot_server.tts import PREVIEW_LINE
from tests.server_fakes import (
    FakeClock,
    FakeLoader,
    FakeRuntime,
    FakeSpeechModel,
    FakeTtsEngine,
    model_dir,
    pcm,
)

AGENTS = example_agents()


def routed(agent: str, mode: str = "", **parameters: object) -> Answer:
    return Answer(
        content=json.dumps(
            {"agent": agent, "mode": mode, "confidence": 0.9, "parameters": parameters}
        )
    )


class Ticking(FakeClock):
    """A clock that moves `step` seconds every time it is read."""

    def __init__(self, step: float) -> None:
        super().__init__()
        self.step = step

    def __call__(self) -> float:
        now = self.now
        self.now += self.step
        return now


# --- the committed set --------------------------------------------------------------


def test_the_committed_set_covers_every_agent_and_none() -> None:
    utterances = load_utterances(checkout_root() / UTTERANCES, AGENTS)
    labels = {utterance.agent for utterance in utterances}
    assert labels == {agent.name for agent in AGENTS} | {NO_AGENT}
    assert len(utterances) >= 50
    # Each agent, and none, has enough utterances to mean something.
    for label in labels:
        assert sum(utterance.agent == label for utterance in utterances) >= 5, label
    # A mode and a parameter are labelled too.
    assert any(utterance.mode == "forecast" for utterance in utterances)
    assert any(utterance.parameters == {"day": "tomorrow"} for utterance in utterances)
    # Typed text only: no audio, and no path to any (TS-5).
    assert all(
        set(vars(utterance)) == {"text", "agent", "mode", "parameters"}
        for utterance in utterances
    )
    assert len({utterance.text for utterance in utterances}) == len(utterances)


def test_every_label_is_one_the_list_allows() -> None:
    by_name = {agent.name: agent for agent in AGENTS}
    for utterance in load_utterances(checkout_root() / UTTERANCES, AGENTS):
        if utterance.agent == NO_AGENT:
            assert (utterance.mode, utterance.parameters) == ("", {})
            continue
        agent = by_name[utterance.agent]
        assert utterance.mode in ("", *agent.modes), utterance.text
        slots = {slot.name: slot for slot in agent.parameters}
        for name, value in utterance.parameters.items():
            assert value in slots[name].values, utterance.text


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("not json", "is not valid JSON"),
        ('{"agent": "time"}', "has no text"),
        (
            '{"text": "x", "agent": "lights"}',
            "names 'lights', which is not on the list",
        ),
        (
            '{"text": "x", "agent": "time", "parameters": []}',
            "parameters is not an object",
        ),
    ],
)
def test_a_line_that_is_not_a_label_is_refused(
    tmp_path: Path, line: str, why: str
) -> None:
    path = tmp_path / "utterances.jsonl"
    path.write_text(f"{line}\n", encoding="utf-8")
    with pytest.raises(EvalError) as refused:
        load_utterances(path, AGENTS)
    assert str(refused.value) == f"utterances.jsonl line 1 {why}" or why in str(
        refused.value
    )
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(EvalError, match="holds no utterances"):
        load_utterances(path, AGENTS)
    with pytest.raises(EvalError, match="cannot read"):
        load_utterances(tmp_path / "missing.jsonl", AGENTS)


# --- scoring one answer -------------------------------------------------------------


def test_an_answer_is_right_when_agent_mode_and_parameters_are_as_labelled() -> None:
    utterance = Utterance(
        "what's the weather tomorrow", "weather", "", {"day": "tomorrow"}
    )
    clock = Ticking(0.4)
    result = score_route(
        FakeRuntime(routed("weather", day="tomorrow")), utterance, AGENTS, clock
    )
    assert (result.valid, result.agent_right, result.right) == (True, True, True)
    assert result.seconds == pytest.approx(0.4)
    # The right agent with the wrong mode or parameters is right for routing only.
    result = score_route(FakeRuntime(routed("weather", "forecast")), utterance, AGENTS)
    assert (result.agent_right, result.mode_right, result.parameters_right) == (
        True,
        False,
        False,
    )
    assert not result.right
    result = score_route(FakeRuntime(routed("time")), utterance, AGENTS)
    assert (result.valid, result.agent_right, result.right) == (True, False, False)


def test_none_is_right_only_when_none_was_labelled() -> None:
    chat = Utterance("tell me a joke", NO_AGENT)
    assert score_route(FakeRuntime(routed(NO_AGENT)), chat, AGENTS).right
    assert not score_route(FakeRuntime(routed("question")), chat, AGENTS).right


def test_an_answer_that_is_not_the_schema_is_not_valid_and_not_right() -> None:
    utterance = Utterance("what time is it", "time")
    for answer in (Answer(content="the time agent"), routed("clock")):
        result = score_route(FakeRuntime(answer), utterance, AGENTS)
        assert (result.valid, result.agent_right, result.right) == (False, False, False)
        assert result.error.startswith("route is not ready: ")
    runtime = FakeRuntime()
    runtime.error = NotReady("the runtime at http://127.0.0.1:11434 is not answering")
    result = score_route(runtime, utterance, AGENTS)
    assert not result.valid and "is not answering" in result.error


def test_a_chat_is_timed_to_its_first_token_and_to_its_end() -> None:
    content = '{"summary": "Your nine minute timer is running.", "detail": []}'
    runtime = FakeRuntime(
        Answer(content=content, tokens=Tokens(prompt=400, completion=20))
    )
    clock = Ticking(0.25)
    result = score_chat(runtime, chat_example(), clock)
    # The clock is read at the start, at the first token and at the end.
    assert result.first_token_seconds == pytest.approx(0.25)
    assert result.total_seconds == pytest.approx(0.5)
    assert (result.valid, result.completion_tokens) == (True, 20)
    assert runtime.calls[0].stream is True
    assert not score_chat(FakeRuntime(Answer(content="not json")), chat_example()).valid
    assert not score_chat(FakeRuntime(Answer(content="")), chat_example()).valid


# --- the report ---------------------------------------------------------------------


def run(
    runtime: FakeRuntime, clock: FakeClock, utterances: list[Utterance]
) -> dict[str, object]:
    return evaluate(
        runtime,
        utterances,
        AGENTS,
        chat_example(),
        chat_runs=2,
        clock=clock,
        at="2026-11-27T22:30:00-05:00",
    )


def test_the_report_holds_accuracy_validity_latency_and_the_budget() -> None:
    utterances = [
        Utterance("what time is it", "time"),
        Utterance("give me the forecast", "weather", "forecast"),
        Utterance("tell me a joke", NO_AGENT),
        Utterance("who are you", "introduce"),
    ]
    chat = Answer(content='{"summary": "Done.", "detail": []}')
    runtime = FakeRuntime(
        Answer(content="ready"),
        routed("time"),
        routed("weather"),
        Answer(content="chatting instead of routing"),
        routed("introduce"),
        chat,
        model="qwen3:8b",
    )
    data = run(runtime, Ticking(0.3), utterances)
    assert data["model"] == "qwen3:8b" and data["at"] == "2026-11-27T22:30:00-05:00"
    route = data["route"]
    assert isinstance(route, dict)
    assert route["utterances"] == 4
    # Three agents right of four; the forecast's mode was missed; one was not JSON.
    assert (route["accuracy"], route["exact"], route["json_validity"]) == (
        0.75,
        0.5,
        0.75,
    )
    assert route["seconds"] == {"median": 0.3, "p95": 0.3, "max": 0.3}
    assert (route["budget_seconds"], route["within_budget"]) == (
        ROUTE_BUDGET_SECONDS,
        True,
    )
    assert route["by_agent"] == {
        "time": {"utterances": 1, "right": 1},
        "weather": {"utterances": 1, "right": 1},
        NO_AGENT: {"utterances": 1, "right": 0},
        "introduce": {"utterances": 1, "right": 1},
    }
    chat_part = data["chat"]
    assert isinstance(chat_part, dict)
    assert (chat_part["runs"], chat_part["json_validity"]) == (2, 1.0)
    assert chat_part["first_token_seconds"]["median"] == 0.3
    assert chat_part["within_budget"] is True
    assert chat_part["budget_seconds"] == CHAT_FIRST_TOKEN_BUDGET_SECONDS
    wrong = data["wrong"]
    assert isinstance(wrong, list)
    assert [entry["text"] for entry in wrong] == [
        "give me the forecast",
        "tell me a joke",
    ]
    answers = data["answers"]
    assert isinstance(answers, list) and len(answers) == 4
    # The warm-up answer is not timed and not scored.
    assert len(runtime.calls) == 1 + 4 + 2
    lines = summary_lines(data)
    assert lines[0] == "model: qwen3:8b"
    assert lines[1] == (
        "route accuracy: 75.0% of 4 (agent, mode and parameters: 50.0%)"
    )
    assert "within the 1.5 s budget" in lines[3]
    assert "within the 2 s budget" in lines[4]


def test_a_model_that_is_too_slow_is_over_the_budget() -> None:
    runtime = FakeRuntime(Answer(content="ready"), routed("time"))
    data = run(runtime, Ticking(2.5), [Utterance("what time is it", "time")])
    route, chat = data["route"], data["chat"]
    assert isinstance(route, dict) and isinstance(chat, dict)
    assert (route["within_budget"], chat["within_budget"]) == (False, False)
    lines = summary_lines(data)
    assert "OVER the 1.5 s budget" in lines[3] and "OVER the 2 s budget" in lines[4]


def test_the_report_is_named_for_the_model() -> None:
    assert report_path("qwen3:8b").name == "server-eval-qwen3-8b.json"
    assert report_path("hf.co/org/Model-GGUF:Q4_K_M").name == (
        "server-eval-hf.co-org-Model-GGUF-Q4_K_M.json"
    )
    assert report_path("qwen3:8b").parent == checkout_root() / "run"
    assert report_path(":").name == "server-eval-model.json"


def test_the_evaluation_refuses_off_the_server_host(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert evaluation.main(["--model", "qwen3:8b"], hostname=lambda: "branch") == 1
    assert capsys.readouterr().err.strip() == (
        "the inference server runs on GAMEON1 only; this host is branch"
    )


# --- a profile, and speech-to-text (IC-18) ---------------------------------------------

SETTINGS = ServerSettings(llm_model="qwen3:8b")
PROFILE = replace(
    first_profile(SETTINGS, "careful"),
    route=Sampling(temperature=0.0, top_k=20, max_tokens=128),
    chat=Sampling(temperature=0.7, max_tokens=512),
    route_prompt="Choose one:\n{agents}\n",
)
AUDIO = checkout_root() / "tests" / "fixtures" / "audio"


class Hearing(FakeSpeechModel):
    """A speech model that hears, for each fixture in turn, what it is told to."""

    def __init__(self, *texts: str) -> None:
        super().__init__()
        self.texts = list(texts)

    def transcribe(self, utterance: Speech, options: SttOptions) -> Transcribed:
        super().transcribe(utterance, options)
        return Transcribed(text=self.texts.pop(0), language="en", segments=())


def test_the_committed_fixture_list_names_the_speech_fixtures_and_their_texts() -> None:
    fixtures = load_fixtures(checkout_root() / "server" / "eval" / "fixtures.jsonl")
    assert {fixture.file: fixture.text for fixture in fixtures} == {
        "autobot.wav": "Autobot.",
        "hey_autobot.wav": "Hey, autobot.",
        "yo_autobot.wav": "Yo, autobot.",
        "unrelated_speech.wav": "The weather tomorrow looks fine for a walk in the park.",
        "near_miss_auto.wav": "Auto.",
    }
    # Each is a committed file, and each text is the one its README says it was made from.
    readme = (AUDIO / "README.md").read_text(encoding="utf-8")
    for fixture in fixtures:
        assert (AUDIO / fixture.file).is_file()
        assert f'| `{fixture.file}` | "{fixture.text}" |' in readme
    # The noise and the echo canceller's own clip are not speech to transcribe.
    assert not {"room_noise.wav", "echo-check.wav"} & {
        fixture.file for fixture in fixtures
    }


@pytest.mark.parametrize(
    ("line", "complaint"),
    [
        ("not json", "fixtures.jsonl line 1 is not JSON"),
        ('{"file": "autobot.wav"}', "line 1 must hold a file and its text"),
        ('{"file": "autobot.wav", "text": ""}', "line 1 must hold a file and its text"),
        ('{"file": "../x.wav", "text": "Hello."}', "line 1 names a path, not a file"),
        ("", "lists no fixture"),
    ],
)
def test_a_line_that_is_not_a_fixture_is_refused(
    tmp_path: Path, line: str, complaint: str
) -> None:
    path = tmp_path / "fixtures.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(EvalError, match=complaint):
        load_fixtures(path)
    with pytest.raises(EvalError, match="cannot read the fixture list"):
        load_fixtures(tmp_path / "absent.jsonl")


def test_the_word_error_rate_is_levenshtein_over_words() -> None:
    said = "The weather tomorrow looks fine"
    # One wrong word in five.
    assert word_errors(said, "the weather tomorrow looks nice") == 1
    assert word_error_rate(1, 5) == 0.2
    # Case and punctuation are not errors.
    assert word_errors("Hey, autobot.", "hey autobot") == 0
    assert spoken_words("Hey, autobot. It's 5!") == ["hey", "autobot", "it's", "5"]
    # A word left out, a word put in, and nothing heard at all.
    assert word_errors(said, "the weather looks fine") == 1
    assert word_errors(said, "well the weather tomorrow looks fine") == 1
    assert word_errors(said, "") == 5
    assert word_errors("", "hello there") == 2
    assert word_errors("auto", "autobot") == 1
    assert word_error_rate(0, 0) == 0.0


def test_a_fixture_is_transcribed_with_the_profiles_settings_and_scored() -> None:
    model = Hearing("The weather tomorrow looks nice for a walk in the park.")
    options = replace(PROFILE.stt, beam_size=2)
    result = score_stt(
        model,
        Fixture(
            "unrelated_speech.wav",
            "The weather tomorrow looks fine for a walk in the park.",
        ),
        options,
        Ticking(0.25),
        hints=("autobot", "weather"),
    )
    assert (result.word_errors, result.words, result.seconds) == (1, 11, 0.25)
    assert result.heard.endswith("in the park.") and result.error == ""
    # The model got the fixture's frames, the hints and the profile's options.
    (utterance,) = model.utterances
    pcm, _seconds = decode_wav((AUDIO / "unrelated_speech.wav").read_bytes())
    assert utterance.pcm == pcm and utterance.hints == ("autobot", "weather")
    assert model.options == [options]


def test_a_transcription_that_fails_counts_every_word_and_says_why(
    tmp_path: Path,
) -> None:
    model = FakeSpeechModel()
    model.error = RuntimeError("CUDA failed with error out of memory")
    result = score_stt(model, Fixture("hey_autobot.wav", "Hey, autobot."), PROFILE.stt)
    assert (result.word_errors, result.words, result.heard) == (2, 2, "")
    assert "out of memory" in result.error
    with pytest.raises(EvalError, match="cannot read the fixture"):
        score_stt(
            model, Fixture("absent.wav", "Hello."), PROFILE.stt, audio_dir=tmp_path
        )
    (tmp_path / "bad.wav").write_bytes(b"not a wav file")
    with pytest.raises(EvalError, match="bad.wav: "):
        score_stt(model, Fixture("bad.wav", "Hello."), PROFILE.stt, audio_dir=tmp_path)


def profile_run(
    profile: Profile = PROFILE, speech: Hearing | None = None
) -> tuple[dict[str, Any], FakeRuntime]:
    runtime = FakeRuntime(
        Answer(content="ready"),
        routed("time"),
        Answer(content='{"summary": "Done.", "detail": []}'),
        model=profile.model,
    )
    data = evaluate(
        runtime,
        [Utterance("what time is it", "time")],
        AGENTS,
        chat_example(),
        chat_runs=1,
        clock=Ticking(0.3),
        at="2026-11-28T15:00:00-05:00",
        profile=profile,
        speech=speech,
        fixtures=[
            Fixture("hey_autobot.wav", "Hey, autobot."),
            Fixture("yo_autobot.wav", "Yo, autobot."),
            Fixture("near_miss_auto.wav", "Auto."),
        ],
        hints=("autobot",),
    )
    return data, runtime


def test_a_profiles_report_holds_its_every_setting() -> None:
    data, runtime = profile_run()
    assert data["profile"] == {
        "name": "careful",
        "model": "qwen3:8b",
        "context": 8192,
        "route": {
            "temperature": 0.0,
            "top_p": None,
            "top_k": 20,
            "repeat_penalty": None,
            "max_tokens": 128,
            "think": False,
        },
        "chat": {
            "temperature": 0.7,
            "top_p": None,
            "top_k": None,
            "repeat_penalty": None,
            "max_tokens": 512,
            "think": False,
        },
        "route_prompt": "Choose one:\n{agents}\n",
        "format_text": PROFILE.format_text,
        "stt": {
            "model": "models/faster-whisper/large-v3-turbo",
            "compute_type": "int8_float16",
            "beam_size": 5,
            "vad_filter": False,
            "vad_threshold": 0.5,
            "vad_min_silence_ms": 2000,
            "hotwords_wording": "Glossary: {hints}.",
            "initial_prompt": "",
        },
        "tts": {"model": "models/kokoro/v1.0", "voice": ""},
    }
    assert json.loads(json.dumps(data))["profile"]["name"] == "careful"
    # Without a speech model there is no speech figure, and the summary has none.
    assert "stt" not in data
    assert summary_lines(data)[:2] == ["profile: careful", "model: qwen3:8b"]
    assert not any("speech-to-text" in line for line in summary_lines(data))
    # The model was asked with the profile's prompt and samplings.
    _warm, route, chat = runtime.calls
    assert (
        route.system.startswith("Choose one:\n- ") and route.sampling == PROFILE.route
    )
    assert chat.sampling == PROFILE.chat and chat.stream is True


def test_a_report_without_a_profile_is_what_it_was() -> None:
    runtime = FakeRuntime(Answer(content="ready"), routed("time"))
    data = run(runtime, Ticking(0.3), [Utterance("what time is it", "time")])
    assert "profile" not in data and "stt" not in data
    assert runtime.calls[1].sampling is None
    assert summary_lines(data)[0] == "model: qwen3:8b"


def test_the_speech_figures_are_in_the_report_and_the_summary() -> None:
    data, _runtime = profile_run(speech=Hearing("Hey autobot.", "You, autobot.", ""))
    stt = data["stt"]
    assert (stt["fixtures"], stt["words"], stt["word_errors"]) == (3, 5, 2)
    assert stt["word_error_rate"] == 0.4
    assert stt["seconds"] == {"median": 0.3, "p95": 0.3, "max": 0.3}
    assert [line["file"] for line in stt["by_fixture"]] == [
        "hey_autobot.wav",
        "yo_autobot.wav",
        "near_miss_auto.wav",
    ]
    assert [line["word_error_rate"] for line in stt["by_fixture"]] == [0.0, 0.5, 1.0]
    assert stt["by_fixture"][1]["heard"] == "You, autobot."
    assert summary_lines(data)[-1] == (
        "speech-to-text: word error rate 40.0% over 3 fixtures (2 of 5 words), "
        "median 0.3 s each"
    )
    json.dumps(data)


def scored(
    exact: float,
    validity: float = 1.0,
    *,
    route_ok: bool = True,
    chat_ok: bool = True,
    wer: float = 0.0,
) -> dict[str, Any]:
    return {
        "route": {"exact": exact, "json_validity": validity, "within_budget": route_ok},
        "chat": {"json_validity": validity, "within_budget": chat_ok},
        "stt": {"word_error_rate": wer},
    }


def test_the_favoured_report_is_the_most_exact_within_the_budgets() -> None:
    lower, higher = scored(0.8), scored(0.9)
    assert favoured([lower, higher]) is higher
    assert favoured([higher, lower]) is higher
    # A report over either budget is out, however exact.
    slow_route = scored(1.0, route_ok=False)
    slow_chat = scored(1.0, chat_ok=False)
    assert favoured([slow_route, lower, slow_chat]) is lower
    assert favoured([slow_route, slow_chat]) is None
    assert favoured([]) is None
    # Equal on exactness: JSON validity decides; equal on both: the first.
    valid, less_valid = scored(0.9, 1.0), scored(0.9, 0.95)
    assert favoured([less_valid, valid]) is valid
    assert favoured([valid, scored(0.9, 1.0)]) is valid
    # The speech figures are not part of it.
    worse_heard = scored(0.9, wer=0.9)
    assert favoured([scored(0.8, wer=0.0), worse_heard]) is worse_heard


def test_the_profile_to_measure_is_the_named_one_or_the_servers_settings() -> None:
    settings = parse_settings(
        {"server": {"llm_model": "qwen3:8b", "profiles": [to_table(PROFILE)]}}
    )
    assert chosen_profile(settings, "careful", "") == PROFILE
    with pytest.raises(EvalError) as unknown:
        chosen_profile(settings, "bold", "")
    assert (
        str(unknown.value) == "no profile named bold: [[server.profiles]] has careful"
    )
    # A model alone is `[server]`'s settings with that tag, as it always was.
    plain = chosen_profile(settings, "", "qwen3:14b")
    assert (plain.name, plain.model, plain.context) == ("", "qwen3:14b", 8192)
    assert plain.route == Sampling() and plain.stt == first_profile(settings).stt
    assert chosen_profile(settings, "", "").model == "qwen3:8b"
    with pytest.raises(EvalError, match="no model to measure"):
        chosen_profile(ServerSettings(), "", "")


def test_the_speech_model_is_loaded_as_the_profile_names_it(tmp_path: Path) -> None:
    loader = FakeLoader()
    directory = model_dir(tmp_path)
    profile = replace(
        PROFILE, stt=replace(PROFILE.stt, model=str(directory), compute_type="float16")
    )
    assert load_speech(profile, loader) is loader.model
    assert loader.loads == [(directory, "float16")]
    # A model that is not on disk is a reason, and nothing is fetched.
    absent = replace(PROFILE, stt=replace(PROFILE.stt, model=str(tmp_path / "absent")))
    with pytest.raises(NotReady, match="make server-fetch-models"):
        load_speech(absent, loader)


def test_a_profiles_report_is_named_for_the_profile() -> None:
    assert report_path("careful").name == "server-eval-careful.json"
    assert report_path("my profile/2").name == "server-eval-my-profile-2.json"


def test_a_profile_and_a_model_together_are_refused_off_and_on_the_host(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert evaluation.main(["--profile", "x"], hostname=lambda: "branch") == 1
    assert "runs on GAMEON1 only" in capsys.readouterr().err
    code = evaluation.main(
        ["--profile", "x", "--model", "y"], hostname=lambda: "GAMEON1"
    )
    assert code == 1
    assert capsys.readouterr().err.strip() == "name a profile or a model, not both"
    assert evaluation.main(["--profile", "x"], hostname=lambda: "GAMEON1") == 1
    assert capsys.readouterr().err.strip() == (
        "no profile named x: [[server.profiles]] has none"
    )


def test_the_make_target_takes_a_profile() -> None:
    makefile = (checkout_root() / "Makefile").read_text(encoding="utf-8")
    assert "make server-eval PROFILE=x" in makefile
    assert '$(if $(PROFILE),--profile "$(PROFILE)")' in makefile
    assert '$(if $(MODEL),--model "$(MODEL)")' in makefile


# --- Mother's voice is measured (MV-7, MV-8, MV-24) -------------------------------------


def test_the_committed_sentences_are_five_short_lines_of_text_only() -> None:
    path = checkout_root() / "server" / "eval" / "sentences.jsonl"
    sentences = load_sentences(path)
    assert len(sentences) == 5
    assert all(0 < len(sentence) <= 120 for sentence in sentences)
    # Text and nothing else: never a recording, and never a file to play (MV-24).
    for line in path.read_text(encoding="utf-8").splitlines():
        assert set(json.loads(line)) == {"text"}


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not json", "line 1 is not valid JSON"),
        ('{"text": ""}', "line 1 must be an object with only text"),
        ('{"text": "Hi.", "voice": "x"}', "line 1 must be an object with only text"),
        ('{"text": "' + "a" * 121 + '"}', "line 1 is 121 characters, over the 120"),
        ("", "holds no sentence"),
    ],
)
def test_a_line_that_is_not_a_sentence_is_refused(
    tmp_path: Path, line: str, message: str
) -> None:
    path = tmp_path / "sentences.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(EvalError, match=message):
        load_sentences(path)
    with pytest.raises(EvalError, match="cannot read the sentences"):
        load_sentences(tmp_path / "nowhere.jsonl")


class Stepping(FakeClock):
    """A clock a test moves by hand, safe to read from two threads."""


def voiced(first: float, rest: float = 0.01) -> tuple[FakeTtsEngine, Stepping]:
    """An engine whose first chunk takes `first` seconds, on a clock it moves.

    Two chunks of half a second of audio each, so a sentence plays for a second.
    """
    clock = Stepping()
    half = pcm(*([1000] * 12000))
    engine = FakeTtsEngine([half, half])
    engine.before_chunk = lambda number: clock.advance(first if number == 0 else rest)
    return engine, clock


def test_a_sentence_is_timed_to_its_first_audio_and_against_its_length() -> None:
    engine, clock = voiced(0.1, 0.05)
    result = score_tts(engine, "It is three.", "af_heart", clock)
    assert result.error == ""
    assert result.first_audio_seconds == pytest.approx(0.1)
    assert result.audio_seconds == pytest.approx(1.0)
    assert result.seconds == pytest.approx(0.15)
    assert result.real_time_factor == pytest.approx(0.15)
    assert engine.runs[0].voice == "af_heart" and engine.runs[0].text == "It is three."
    # An engine that fails is one line, and never an exception.
    engine.fail_after = 0
    engine.error = RuntimeError("CUDA out of memory\nmore")
    assert score_tts(engine, "x", "af_heart", clock).error == "CUDA out of memory"


def tts_run(first: float, voice: str = "af_heart") -> dict[str, Any]:
    engine, clock = voiced(first)
    profile = replace(PROFILE, tts=TtsOptions(voice=voice))
    runtime = FakeRuntime(
        Answer(content="ready"),
        routed("time"),
        Answer(content='{"summary": "Done.", "detail": []}'),
        model=profile.model,
    )
    data = evaluate(
        runtime,
        [Utterance("what time is it", "time")],
        AGENTS,
        chat_example(),
        chat_runs=1,
        clock=clock,
        at="2026-11-29T12:00:00-05:00",
        profile=profile,
        voice=engine,
        sentences=["One.", "Two.", "Three."],
    )
    data["_runs"] = engine.runs
    return data


def test_a_voice_at_a_tenth_of_a_second_is_within_the_budget() -> None:
    data = tts_run(0.1)
    tts = data["tts"]
    assert (tts["model"], tts["voice"], tts["sentences"]) == (
        "kokoro-82m",
        "af_heart",
        3,
    )
    assert tts["budget"] == {"first_audio_seconds": 0.3, "real_time_factor": 0.25}
    assert tts["first_audio_seconds"]["p95"] == pytest.approx(0.1)
    assert tts["under_load"]["first_audio_seconds"]["p95"] == pytest.approx(0.1)
    assert tts["under_load"]["real_time_factor"]["p95"] == pytest.approx(0.11)
    assert tts["within_budget"] is True and tts["errors"] == []
    # Every other voice the engine offers has a time, from the preview line.
    assert set(tts["voices"]) == {"af_bella", "bf_emma"}
    runs = data["_runs"]
    # Three idle, three under load, then one for each other voice.
    assert [run.text for run in runs[:6]] == ["One.", "Two.", "Three."] * 2
    assert {(run.text, run.voice) for run in runs[6:]} == {
        (PREVIEW_LINE, "af_bella"),
        (PREVIEW_LINE, "bf_emma"),
    }
    assert any(
        line.startswith("text-to-speech: af_heart by kokoro-82m")
        for line in summary_lines(data)
    )
    assert "within the 0.3 s and 0.25 budgets" in summary_lines(data)[-1]


def test_a_voice_at_four_tenths_of_a_second_is_over_the_budget() -> None:
    data = tts_run(0.4)
    assert data["tts"]["under_load"]["first_audio_seconds"]["p95"] == pytest.approx(0.4)
    assert data["tts"]["within_budget"] is False
    assert "OVER the 0.3 s and 0.25 budgets" in summary_lines(data)[-1]
    # It is beside the criterion, and not part of it (MV-8).
    assert favoured([data]) is data


def test_a_profile_with_no_voice_and_a_run_with_no_engine_measure_no_tts() -> None:
    data, _runtime = profile_run()
    assert "tts" not in data
    assert not any(line.startswith("text-to-speech") for line in summary_lines(data))


def test_the_voice_engine_is_loaded_as_the_profile_names_it(tmp_path: Path) -> None:
    made: list[Path] = []

    def make(path: Path) -> FakeTtsEngine:
        made.append(path)
        return FakeTtsEngine(path=path)

    profile = replace(
        PROFILE, tts=TtsOptions(model=str(tmp_path / "kokoro"), voice="af_heart")
    )
    engine = load_voice(profile, make)
    assert made == [tmp_path / "kokoro"]
    assert isinstance(engine, FakeTtsEngine)
    assert (engine.loads, engine.warm_ups) == (1, 1)
