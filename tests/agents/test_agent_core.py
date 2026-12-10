"""The core agent on the rig: turns, streamed speech, the handoff and tools (IS-19 to IS-21).

Every model is a fake and the watcher is a fake: nothing is asked of the
inference server or of Gemini, and no tool does anything.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from agents.agent_fakes import (
    FRAME,
    AgentRig,
    FakeModel,
    FakeTool,
    fake_models,
)
from autobot.agents.base import Launch
from autobot.agents.core import (
    ENDED,
    FIRST_TOKEN,
    FIRST_WORD,
    HANDOFF_CUE,
    LISTENING,
    OVER_BUDGET,
    REACHED_BY_FALL_THROUGH,
    THINKING,
    TOO_MANY_ROUNDS,
    TOOLS_UNAVAILABLE,
    Core,
    SummaryStream,
    estimate_tokens,
    handoff_agents,
    read_handoff,
    response_schema,
    summary_so_far,
    system_prompt,
    trim,
)
from autobot.agents.gemini import ChatAnswer, ModelError, Token
from autobot.agents.local_model import Cancelled, ServerModel
from autobot.agents.models import first_answer
from autobot.agents.registry import AGENTS
from autobot.agents.response import KIND_TABLE, KIND_TEXT, Content, Response
from autobot.config import AGENT_MOTHER, MOTHER_PROMPT, QUESTION_PROMPT, TimingConfig
from autobot.server.contract import ChatRequest, Message, ToolCall
from autobot.server.watch import DOWN
from autobot.tui.face import Seams
from autobot.tui.runner import FunctionTask
from server.server_fakes import FakeTransport, FakeWatch, client_on, example

SAID = "how are you today"

# The pause before a later turn is taken: `[timing] turn_quiet_seconds`.
TURN_QUIET_SECONDS = TimingConfig().turn_quiet_seconds


def reply(summary: str, *detail: str, **more: object) -> ChatAnswer:
    """A model's answer in the shape the core agent asks for."""
    return ChatAnswer(
        json.dumps({"summary": summary, "detail": list(detail), **more}),
        model="qwen3:8b",
    )


def rig_with(
    tmp_path: Path,
    *,
    local: FakeModel | None = None,
    gemini: FakeModel | None = None,
    watch: FakeWatch | None = None,
    extra: str = "",
    tools: dict[str, FakeTool] | None = None,
) -> AgentRig:
    seams = Seams(
        models=fake_models(gemini=gemini, local=local),
        watch=watch or FakeWatch(),
        tools=dict(tools or {}),
    )
    return AgentRig(tmp_path, extra=extra, seams=seams)


def start(rig: AgentRig, said: str = SAID) -> Core:
    agent = rig.run(AGENT_MOTHER, said)
    assert isinstance(agent, Core)
    return agent


def until(rig: AgentRig, agent: Core, stage: str, limit: float = 30.0) -> None:
    """Run frames until the agent reaches `stage`; fail when it does not."""
    waited = 0.0
    while agent.stage != stage:
        assert waited < limit, f"not at {stage} after {limit:g} s: {rig.summary}"
        rig.frames(FRAME)
        waited += FRAME


# --- one turn ---------------------------------------------------------------------


def test_the_core_agent_is_registered_and_makes_a_core(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    assert isinstance(AGENTS[AGENT_MOTHER].make(rig.launch(AGENT_MOTHER, SAID)), Core)
    assert AGENTS[AGENT_MOTHER].uses_model and AGENTS[AGENT_MOTHER].sends_requests


def test_a_turn_is_answered_by_the_local_model_and_spoken(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("I am well. And you?", "mood: good")])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.voice.said == ["I am well.", "And you?"]
    assert rig.summary[-4:] == [THINKING, "I am well.", "And you?", LISTENING]
    assert rig.detail[0] == "mood: good"
    assert rig.detail[1] == "answered by the local model (qwen3:8b)"
    assert rig.detail[2].startswith("first token after ")
    (request,) = local.chats
    assert request.stream is True
    assert request.system.startswith(MOTHER_PROMPT.rstrip())
    assert '{"summary": "...", "detail": ["...", "..."]}' in request.system
    assert request.messages == (Message(role="user", content=SAID),)
    assert request.response_schema == response_schema(["question"])
    assert agent.first_token_seconds is not None


def test_the_first_sentence_is_spoken_before_the_stream_ends(tmp_path: Path) -> None:
    release = threading.Event()
    reached = threading.Event()

    def gate(number: int) -> None:
        # After the fifth token the first sentence is whole: hold the stream there.
        if number == 4:
            reached.set()
            assert release.wait(timeout=10.0)

    local = FakeModel(replies=[reply("It is three. Anything else?")], on_token=gate)
    rig = rig_with(tmp_path, local=local)
    # A real thread, so that the stream and the frames run side by side.
    rig.face.spawn = FunctionTask
    agent = start(rig)

    def wait_for(done: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 10.0
        while not done():
            assert time.monotonic() < deadline, rig.summary
            rig.frames(FRAME)
            time.sleep(0.002)

    assert reached.wait(timeout=10.0)
    wait_for(lambda: rig.voice.said == ["It is three."])
    # The model is still held in the middle of its answer.
    assert not release.is_set() and agent.stage == "thinking"
    assert "It is three." in rig.summary and "Anything else?" not in rig.summary
    assert any(line.startswith("first token after ") for line in rig.detail)
    release.set()
    wait_for(lambda: agent.stage == "listening")
    assert rig.voice.said == ["It is three.", "Anything else?"]


def test_the_time_to_the_first_token_is_shown(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    agent = start(rig)
    until(rig, agent, "listening")
    assert agent.first_token_seconds == 0.0
    assert FIRST_TOKEN.format(seconds=0.0) in rig.detail


# --- the conversation -------------------------------------------------------------


def test_the_previous_turn_is_in_the_next_request(tmp_path: Path) -> None:
    first, second = reply("It is sunny."), reply("Tomorrow it rains.")
    local = FakeModel(replies=[first, second])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig, "what is the weather like")
    until(rig, agent, "listening")
    # What is heard is gathered until the owner has paused.
    rig.hear("and what")
    rig.frames(0.5)
    rig.hear("about tomorrow")
    assert len(local.chats) == 1
    rig.frames(TURN_QUIET_SECONDS + 0.2)
    until(rig, agent, "listening")
    assert local.chats[1].messages == (
        Message(role="user", content="what is the weather like"),
        Message(role="assistant", content=first.content),
        Message(role="user", content="and what about tomorrow"),
    )
    assert agent.messages[-1] == Message(role="assistant", content=second.content)
    assert rig.voice.said == ["It is sunny.", "Tomorrow it rains."]
    assert not agent.done


# Mother set to time out: her definition's `stays` off.
TIMES_OUT = '[[agents]]\nname = "mother"\nstays = false\n'


def test_mother_stays_listening_until_she_is_sent_home(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    agent = start(rig)
    until(rig, agent, "listening")
    # Far past `core_listen_seconds`: she is still there, listening.
    rig.frames(rig.config.server.core_listen_seconds * 6)
    assert not agent.done and agent.stage == "listening"
    assert ENDED not in rig.summary


def test_the_session_ends_when_the_listening_time_passes_with_no_speech(
    tmp_path: Path,
) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]), extra=TIMES_OUT)
    agent = start(rig)
    until(rig, agent, "listening")
    seconds = rig.config.server.core_listen_seconds
    assert seconds == 10.0
    rig.frames(seconds - 0.5)
    assert not agent.done
    rig.frames(1.0)
    assert agent.done and agent.stage == "done"
    assert rig.summary[-1] == ENDED


def test_the_listening_time_is_its_own_setting(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]), extra=TIMES_OUT)
    agent = start(rig)
    until(rig, agent, "listening")
    # What was heard while autobot thought and spoke is not a turn.
    assert not rig.face.heard
    short = AgentRig(
        tmp_path,
        extra=TIMES_OUT + "[server]\ncore_listen_seconds = 2\n",
        seams=Seams(
            models=fake_models(local=FakeModel(replies=[reply("Fine.")])),
            watch=FakeWatch(),
        ),
    )
    other = start(short)
    until(short, other, "listening")
    short.frames(2.5)
    assert other.done and not agent.done


def test_cancel_ends_the_session_at_once(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    agent = start(rig)
    until(rig, agent, "listening")
    agent.cancel()
    assert agent.done


def worker_tasks(rig: AgentRig) -> list[FunctionTask]:
    """Run the agent's workers on real threads, and keep each task to wait on."""
    tasks: list[FunctionTask] = []

    def spawn(function: Callable[[], object]) -> FunctionTask:
        task = FunctionTask(function)
        tasks.append(task)
        return task

    rig.face.spawn = spawn
    return tasks


def wait_done(task: FunctionTask) -> None:
    deadline = time.monotonic() + 10.0
    while task.poll() is None:
        assert time.monotonic() < deadline, "the worker did not end"
        time.sleep(0.002)


def test_a_cancel_mid_stream_adds_nothing_and_says_nothing(tmp_path: Path) -> None:
    release = threading.Event()
    reached = threading.Event()
    seen: list[int] = []

    def gate(number: int) -> None:
        seen.append(number)
        # Two tokens in, before any sentence is whole: hold the stream there.
        if number == 1:
            reached.set()
            assert release.wait(timeout=10.0)

    local = FakeModel(replies=[reply("It is three. Anything else?")], on_token=gate)
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "Gemini here."}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    tasks = worker_tasks(rig)
    agent = start(rig)
    assert reached.wait(timeout=10.0)
    rig.frames(FRAME)
    agent.cancel()
    assert agent.done
    release.set()
    wait_done(tasks[0])
    rig.frames(1.0)
    # The rest of the answer came after the cancel: none of it is kept or said.
    assert agent.messages == [Message(role="user", content=SAID)]
    assert rig.voice.said == [] and not rig.face.speech
    assert "It is three." not in rig.summary
    # The stream was closed, not read on, and no other model was asked.
    assert seen == [0, 1]
    assert len(local.chats) == 1 and gemini.chats == []


class HeldModel(FakeModel):
    """A local model whose request is held until released, then fails as told."""

    def __init__(self, failure: ModelError) -> None:
        super().__init__()
        self.failure = failure
        self.asked = threading.Event()
        self.release = threading.Event()

    def chat(self, request: ChatRequest) -> ChatAnswer | Iterator[Token]:
        self.chats.append(request)
        self.asked.set()
        assert self.release.wait(timeout=10.0)
        raise self.failure


@pytest.mark.parametrize(
    "failure",
    [Cancelled("cancelled"), ModelError("the server is away: timed out")],
)
def test_a_request_that_fails_after_a_cancel_is_not_asked_of_another_model(
    tmp_path: Path, failure: ModelError
) -> None:
    local = HeldModel(failure)
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "Gemini here."}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    tasks = worker_tasks(rig)
    agent = start(rig)
    assert local.asked.wait(timeout=10.0)
    agent.cancel()
    local.release.set()
    wait_done(tasks[0])
    rig.frames(1.0)
    assert gemini.chats == [] and gemini.calls == []
    assert agent.messages == [Message(role="user", content=SAID)]
    assert rig.voice.said == [] and rig.troubles == []


def test_a_request_closed_by_close_all_is_cancelled_and_ends_the_chain(
    tmp_path: Path,
) -> None:
    transport = FakeTransport()
    client = client_on(tmp_path, transport)
    transport.on_send = lambda sent: client.in_flight.close_all()
    model = ServerModel(client)
    with pytest.raises(Cancelled, match="cancelled"):
        list(model.chat(chat_request()))  # type: ignore[arg-type]
    with pytest.raises(Cancelled):
        model.ask("You are autobot.", "hello")
    # A cancelled request ends the chain: the fallback is not asked.
    gemini = FakeModel()
    rig = rig_with(tmp_path, gemini=gemini)
    rig.face.seams.models = {
        **rig.face.seams.models,
        "local": lambda config, repo: model,
    }
    answered = first_answer(
        rig.config.agent(AGENT_MOTHER),
        rig.face.seams,
        rig.config,
        rig.repo,
        lambda chosen: chosen.ask("prompt", "query"),
    )
    assert answered.text == "" and answered.troubles[-1] == "cancelled"
    assert gemini.calls == []


def chat_request() -> ChatRequest:
    return ChatRequest(
        system="You are autobot.",
        messages=(Message(role="user", content="hello"),),
        stream=True,
    )


def test_old_turns_are_dropped_until_the_conversation_fits_the_context() -> None:
    turns = []
    for number in range(6):
        turns.append(Message(role="user", content=f"question {number} " + "x" * 400))
        turns.append(Message(role="assistant", content=f"answer {number} " + "y" * 400))
    turns.append(Message(role="user", content="the newest question"))
    everything = sum(estimate_tokens(turn.content) + 4 for turn in turns)
    assert trim(turns, everything) == tuple(turns)
    kept = trim(turns, 400)
    # The oldest go first, and what is kept starts at one of the owner's turns.
    assert kept == tuple(turns[-len(kept) :])
    assert kept[0].role == "user" and kept[-1].content == "the newest question"
    assert 1 < len(kept) < len(turns)
    # The newest turn is kept whatever its size.
    assert trim(turns, 1) == (turns[-1],)
    assert estimate_tokens("") == 0 and estimate_tokens("abcde") == 2


def test_a_long_conversation_is_trimmed_in_the_request(tmp_path: Path) -> None:
    rig = AgentRig(
        tmp_path,
        extra="[server]\nllm_context = 4096\n",
        seams=Seams(models=fake_models(local=FakeModel()), watch=FakeWatch()),
    )
    agent = Core(rig.launch(AGENT_MOTHER, "hello"))
    for number in range(40):
        agent.messages.append(
            Message(role="user", content=f"turn {number} " + "x" * 300)
        )
        agent.messages.append(Message(role="assistant", content="y" * 300))
    agent.messages.append(Message(role="user", content="the newest"))
    request = agent.request(rig.config)
    assert request.messages[-1].content == "the newest"
    assert request.messages[0].role == "user"
    assert 1 < len(request.messages) < len(agent.messages)
    # The conversation itself is kept whole on the NUC.
    assert len(agent.messages) == 81


# --- the fallback -----------------------------------------------------------------


def test_with_the_server_away_and_no_gemini_it_says_the_server_is_away(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    rig = rig_with(tmp_path, local=local, watch=FakeWatch(DOWN))
    agent = start(rig)
    rig.finish(agent)
    assert rig.voice.said == ["the server is away"]
    assert rig.summary[-1] == "the server is away"
    assert local.chats == [] and rig.troubles == []


def test_with_the_server_away_gemini_answers_whole(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "Gemini here. Hello!"}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini, watch=FakeWatch(DOWN))
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.voice.said == ["Gemini here.", "Hello!"]
    assert local.chats == [] and len(gemini.chats) == 1
    assert "answered by the gemini model" in rig.detail


def test_a_local_model_that_fails_before_its_first_token_falls_to_gemini(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[ModelError("the chat stopped: timed out")])
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "Gemini here."}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.voice.said == ["Gemini here."]
    # Each was asked once: the request is not tried again on the same model.
    assert len(local.chats) == 1 and len(gemini.chats) == 1


def test_a_stream_cut_after_it_began_is_trouble_and_is_not_asked_again(
    tmp_path: Path,
) -> None:
    local = FakeModel(
        replies=[reply("It is three. Anything else?")],
        stream_error=ModelError("the chat ended before it was done"),
        stream_error_after=5,
    )
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "Gemini here."}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    agent = start(rig)
    rig.finish(agent)
    assert rig.troubles == ["the chat ended before it was done"]
    assert gemini.chats == []


# --- the handoff (IS-20) ------------------------------------------------------------

HANDOFF = {"agent": "question", "query": "how far away is the moon"}
GEMINI_QUESTION = '[[agents]]\nname = "question"\nmodel = "gemini"\n'


def test_a_handoff_goes_to_the_question_agents_model_at_once(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Let me ask about that.", handoff=HANDOFF)])
    gemini = FakeModel(answer='{"summary": "About 384,400 km.", "detail": ["far"]}')
    rig = rig_with(tmp_path, local=local, gemini=gemini, extra=GEMINI_QUESTION)
    agent = start(rig, "how far is the moon")
    until(rig, agent, "listening")
    # The cue is shown, and nothing was asked first.
    assert HANDOFF_CUE.format(agent="question") in rig.summary
    # The question agent's own prompt, and the query the core agent gave.
    assert gemini.calls == [(QUESTION_PROMPT, "how far away is the moon")]
    assert rig.voice.said[-1] == "About 384,400 km."
    assert "far" in rig.detail
    assert agent.messages[-1].content == gemini.answer
    # The local model was asked once, and never to call a cloud service.
    assert len(local.chats) == 1 and gemini.chats == []


def test_a_handoff_without_a_confirmation_is_sent_at_once(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("Let me ask.", handoff=HANDOFF)])
    gemini = FakeModel(answer='{"summary": "About 384,400 km.", "detail": []}')
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    agent = start(rig, "how far is the moon")
    until(rig, agent, "listening")
    assert len(gemini.calls) == 1
    assert rig.voice.said == ["Let me ask.", "About 384,400 km."]


def test_a_handoff_outside_the_closed_list_is_not_followed(tmp_path: Path) -> None:
    outside = {"agent": "weather", "query": "is it raining"}
    local = FakeModel(replies=[reply("I will check.", handoff=outside)])
    gemini = FakeModel()
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    agent = start(rig)
    until(rig, agent, "listening")
    assert gemini.calls == []
    assert HANDOFF_CUE.format(agent="weather") not in rig.summary


def test_a_handoff_whose_agent_cannot_answer_is_one_line_and_the_session_goes_on(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Let me ask.", handoff=HANDOFF)])
    gemini = FakeModel(error=ModelError("Gemini refused: quota"))
    rig = rig_with(tmp_path, local=local, gemini=gemini)
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.troubles == [
        "the question agent could not answer: Gemini refused: quota"
    ]
    assert not agent.done


def test_the_closed_list_is_the_agents_whose_model_is_gemini(tmp_path: Path) -> None:
    rig = rig_with(tmp_path)
    assert [agent.name for agent in handoff_agents(rig.config)] == ["question"]
    schema = response_schema(["question"])
    assert schema == example("chat-request.json")["response_schema"]
    assert "handoff" not in response_schema([])["properties"]
    prompt = system_prompt(rig.config.agent(AGENT_MOTHER), handoff_agents(rig.config))
    assert "- question: Asks a language model your question" in prompt
    content = json.dumps({"summary": "x", "detail": [], "handoff": HANDOFF})
    assert read_handoff(content, ["question"]) == (
        "question",
        "how far away is the moon",
    )
    assert read_handoff(content, []) is None
    assert read_handoff("not json", ["question"]) is None
    assert (
        read_handoff('{"summary": "x", "handoff": {"agent": "question"}}', ["question"])
        is None
    )


# --- tools (IS-21) -------------------------------------------------------------------

WITH_TOOL = f'''
[[agents]]
name = "mother"
model = "local"
fallback = ["gemini", "the server is away"]
prompt = """
{MOTHER_PROMPT}"""
tools = ["set_timer"]

[[tools]]
name = "set_timer"
description = "Starts a timer on the NUC that rings when it ends."

[[tools.parameters]]
name = "minutes"
type = "integer"
required = true
'''
CALL = ToolCall(id="call-1", name="set_timer", arguments={"minutes": 9})


def test_a_tool_call_is_run_on_the_nuc_for_one_round(tmp_path: Path) -> None:
    local = FakeModel(
        replies=[ChatAnswer("", (CALL,)), reply("Your nine minute timer is running.")]
    )
    tool = FakeTool(result='{"set": true, "minutes": 9}')
    rig = rig_with(tmp_path, local=local, extra=WITH_TOOL, tools={"set_timer": tool})
    agent = start(rig, "set a timer for nine minutes")
    until(rig, agent, "listening")
    assert tool.calls == [{"minutes": 9}]
    first, second = local.chats
    # The tool goes out as its schema, and its result comes back as a message.
    assert [sent.name for sent in first.tools] == ["set_timer"]
    assert first.tools[0].parameters[0].required
    assert second.messages == (
        Message(role="user", content="set a timer for nine minutes"),
        Message(role="assistant", content="", tool_calls=(CALL,)),
        Message(
            role="tool", content='{"set": true, "minutes": 9}', tool_call_id="call-1"
        ),
    )
    assert rig.voice.said == ["Your nine minute timer is running."]


def test_a_tool_that_is_missing_or_fails_is_told_to_the_model(tmp_path: Path) -> None:
    other = ToolCall(id="call-2", name="open_door", arguments={})
    local = FakeModel(replies=[ChatAnswer("", (CALL, other)), reply("I could not.")])
    tool = FakeTool(error=RuntimeError("the timer is broken\nbadly"))
    rig = rig_with(tmp_path, local=local, extra=WITH_TOOL, tools={"set_timer": tool})
    agent = start(rig)
    until(rig, agent, "listening")
    results = [message.content for message in local.chats[1].messages[-2:]]
    assert results == [
        "error: the timer is broken badly",
        "error: there is no tool named open_door",
    ]


def test_tool_calls_stop_after_the_configured_rounds_with_a_trouble_line(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[ChatAnswer("", (CALL,))])
    tool = FakeTool()
    rig = rig_with(tmp_path, local=local, extra=WITH_TOOL, tools={"set_timer": tool})
    rounds = rig.config.server.tool_rounds
    assert rounds == 4
    agent = start(rig)
    until(rig, agent, "listening")
    assert len(tool.calls) == rounds
    assert rig.troubles == [TOO_MANY_ROUNDS.format(rounds=rounds)]
    assert len(local.chats) == rounds + 1


# --- the summary as it streams -----------------------------------------------------------


def test_the_summary_is_read_out_of_json_that_is_still_arriving() -> None:
    assert summary_so_far('{"summ') == ""
    assert summary_so_far('{"summary": "It is th') == "It is th"
    assert summary_so_far('{"summary": "A \\"quoted\\" word\\n') == 'A "quoted" word\n'
    # An escape cut in two waits for its other half.
    assert summary_so_far('{"summary": "caf\\u00') == "caf"
    assert summary_so_far('{"summary": "caf\\u00e9", "detail": []}') == "café"
    assert summary_so_far('{"detail": [], "summary": "Last."}') == "Last."
    assert summary_so_far("Plain words. More.") == "Plain words. More."
    assert summary_so_far("```json\n{") == ""


def test_sentences_are_cut_at_their_ends_as_they_arrive() -> None:
    stream = SummaryStream()
    assert stream.feed('{"summary": "It is 3.5 degrees') == []
    assert stream.feed(" out. Do you") == ["It is 3.5 degrees out."]
    assert stream.feed(' want more?" ') == []
    assert stream.feed(', "detail": []}') == []
    assert stream.finish("It is 3.5 degrees out. Do you want more?") == [
        "Do you want more?"
    ]
    assert stream.finish() == []


def test_a_sentence_ends_at_punctuation_followed_by_a_space() -> None:
    stream = SummaryStream()
    assert stream.feed("Really?! Yes. ") == ["Really?!", "Yes."]
    assert stream.feed('He said "go." Then') == ['He said "go."']
    assert stream.finish() == ["Then"]


def test_a_sentence_ending_in_a_wake_phrase_waits_for_the_next() -> None:
    stream = SummaryStream(["autobot"])
    assert stream.feed('{"summary": "Say autobot. ') == []
    assert stream.feed("Cancel to stop. Then") == ["Say autobot. Cancel to stop."]
    assert stream.finish() == ["Then"]
    # One held back when the stream ends is given out with what is left.
    stream = SummaryStream(["autobot"])
    assert stream.feed("Hello, auto bot! ") == []
    assert stream.finish() == ["Hello, auto bot!"]
    # Without wake phrases nothing is held back.
    assert SummaryStream().feed("Say autobot. Cancel to stop. ") == [
        "Say autobot.",
        "Cancel to stop.",
    ]


def test_a_wake_phrase_before_a_reflex_phrase_is_shown_but_not_said(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Say autobot. Cancel to stop.")])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig)
    until(rig, agent, "listening")
    # The pair is cut as one sentence, and the render is asked for it scrubbed.
    assert rig.voice.said == ["Say. Cancel to stop."]
    assert "Say autobot. Cancel to stop." in rig.summary
    assert "Say. Cancel to stop." not in rig.summary


def test_an_answer_that_could_not_be_read_as_it_came_is_said_whole_at_the_end() -> None:
    stream = SummaryStream()
    assert stream.feed('```json\n{"summary": "Fenced. Twice."}\n```') == []
    assert stream.finish("Fenced. Twice.") == ["Fenced.", "Twice."]


def test_a_plain_answer_is_spoken_sentence_by_sentence(tmp_path: Path) -> None:
    local = FakeModel(replies=[ChatAnswer("I am well. Thanks for asking!")])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.voice.said == ["I am well.", "Thanks for asking!"]


def test_an_empty_answer_is_one_line_of_trouble(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[ChatAnswer("  ")]))
    agent = start(rig)
    rig.finish(agent)
    assert rig.troubles == ["the language model gave no answer"]


def test_with_no_model_at_all_it_says_why(tmp_path: Path) -> None:
    rig = AgentRig(
        tmp_path,
        extra='[[agents]]\nname = "mother"\nmodel = "local"\nfallback = []\n',
        seams=Seams(watch=FakeWatch()),
    )
    agent = start(rig)
    rig.finish(agent)
    assert rig.troubles == ["no local model is set up here"]


@pytest.mark.parametrize("said", ["  how   are you ", "how are you"])
def test_the_owners_words_are_squeezed(tmp_path: Path, said: str) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig, said)
    until(rig, agent, "listening")
    assert local.chats[0].messages[0].content == "how are you"
    assert agent.messages[0] == Message(role="user", content="how are you")


# --- Mother: her voice, her command, what brought her, her first word (MO-7, MO-11 to MO-15)

JOE = "en_US-joe-medium"
LESSAC = "en_US-lessac-medium"


def by_command(rig: AgentRig, said: str) -> Core:
    """Start her as the router does when the `mother` rule matched in `said`."""
    launch = Launch(rig.config.agent(AGENT_MOTHER), "", said, command="mother")
    agent = rig.start(AGENTS[AGENT_MOTHER].make(launch))
    assert isinstance(agent, Core)
    return agent


def test_everything_she_says_is_in_her_own_voice(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("I am well. And you?")]))
    agent = start(rig)
    until(rig, agent, "listening")
    assert rig.voice.voices == [("I am well.", LESSAC), ("And you?", LESSAC)]
    assert REACHED_BY_FALL_THROUGH == "reached by fall-through"


def test_asked_for_by_name_her_first_turn_is_the_whole_utterance(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Sunlight scatters in the air.")])
    rig = rig_with(tmp_path, local=local)
    agent = by_command(rig, "ask mother why the sky is blue")
    # What brought her is said in the panel, before anything else of the turn.
    assert rig.detail[:2] == [
        "reached by the mother command",
        'you: "ask mother why the sky is blue"',
    ]
    until(rig, agent, "listening")
    (request,) = local.chats
    assert request.messages == (
        Message(role="user", content="ask mother why the sky is blue"),
    )
    assert rig.voice.voices == [("Sunlight scatters in the air.", LESSAC)]


def test_a_fall_through_says_so_in_the_panel(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    start(rig, "tell me about the tides")
    assert rig.detail[:2] == [
        "reached by fall-through",
        'you: "tell me about the tides"',
    ]


@pytest.mark.parametrize("said", ["mother", "Mother.", "  MOTHER!  "])
def test_mother_said_alone_opens_her_session_silently(
    tmp_path: Path, said: str
) -> None:
    local = FakeModel(replies=[reply("Sunlight scatters in the air.")])
    rig = rig_with(tmp_path, local=local)
    agent = by_command(rig, said)
    rig.frames(1.0)
    # Nothing is asked and nothing is said: she listens, and the panel is the sign.
    assert agent.stage == "listening" and agent.waiting_on == "you"
    assert rig.voice.said == [] and not rig.face.speech
    assert local.chats == [] and agent.messages == []
    assert LISTENING not in rig.summary and THINKING not in rig.summary
    assert rig.detail == ["reached by the mother command"]
    # The next thing the owner says is her first turn.
    rig.hear("why is the sky blue")
    rig.frames(TURN_QUIET_SECONDS + 0.3)
    until(rig, agent, "listening")
    assert local.chats[0].messages == (
        Message(role="user", content="why is the sky blue"),
    )
    assert rig.voice.voices == [("Sunlight scatters in the air.", LESSAC)]


def test_with_the_server_away_the_command_still_reaches_her_and_gemini_speaks_as_her(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    gemini = FakeModel(replies=[ChatAnswer('{"summary": "It scatters blue light."}')])
    rig = rig_with(tmp_path, local=local, gemini=gemini, watch=FakeWatch(DOWN))
    agent = by_command(rig, "mother why is the sky blue")
    until(rig, agent, "listening")
    # Her chain passed over the home model, and her fallback answered in her voice.
    assert local.chats == [] and len(gemini.chats) == 1
    assert rig.voice.voices == [("It scatters blue light.", LESSAC)]
    assert "answered by the gemini model" in rig.detail


def test_her_chains_spoken_line_is_in_her_voice_too(tmp_path: Path) -> None:
    rig = rig_with(
        tmp_path, local=FakeModel(replies=[reply("Fine.")]), watch=FakeWatch(DOWN)
    )
    agent = by_command(rig, "mother are you there")
    rig.finish(agent)
    assert rig.voice.voices == [("the server is away", LESSAC)]


def test_a_handed_off_answer_is_hers(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("Let me ask about that.", handoff=HANDOFF)])
    gemini = FakeModel(answer='{"summary": "About 384,400 km.", "detail": ["far"]}')
    rig = rig_with(tmp_path, local=local, gemini=gemini, extra=GEMINI_QUESTION)
    agent = start(rig, "how far is the moon")
    until(rig, agent, "listening")
    spoken = dict(rig.voice.voices)
    # Her line, and the question agent's answer as she speaks it (MO-7).
    assert spoken["Let me ask about that."] == LESSAC
    assert spoken["About 384,400 km."] == LESSAC


def test_the_question_agent_reached_by_its_own_keyword_speaks_as_autobot(
    tmp_path: Path,
) -> None:
    rig = rig_with(tmp_path, gemini=FakeModel(answer="It is far."))
    assert rig.config.agent("question").voice == "reflex"
    assert rig.config.agent(AGENT_MOTHER).voice == "mother"


def test_her_first_word_is_timed_from_the_end_of_the_owners_speech(
    tmp_path: Path,
) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    # The owner stopped speaking 1.2 s before she was started.
    rig.face.speech_ended_at = rig.clock.now - 1.2
    agent = start(rig)
    until(rig, agent, "listening")
    assert agent.first_word_seconds is not None
    assert 1.2 <= agent.first_word_seconds < 1.6
    line = FIRST_WORD.format(seconds=agent.first_word_seconds)
    assert line in rig.detail and line.startswith("first word after 1.")
    # Beside the time to the first token, and within the budget: no other line.
    assert any(text.startswith("first token after ") for text in rig.detail)
    assert not any(text.startswith("over budget") for text in rig.detail)


def test_a_first_word_over_the_budget_is_one_line_and_not_an_error(
    tmp_path: Path,
) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    rig.face.speech_ended_at = rig.clock.now - 2.3
    agent = start(rig)
    until(rig, agent, "listening")
    assert agent.first_word_seconds is not None
    assert 2.29 < agent.first_word_seconds < 2.7
    (over,) = [text for text in rig.detail if text.startswith("over budget")]
    assert over == OVER_BUDGET.format(seconds=agent.first_word_seconds, budget=2.0)
    assert over.startswith("over budget: first word after 2.") and over.endswith(
        "(budget 2.0 s)"
    )
    # A slow turn is not trouble: she answered, and she listens.
    assert rig.troubles == [] and rig.voice.said == ["Fine."]
    assert agent.stage == "listening"


def test_the_budget_and_the_pause_are_the_configured_ones(tmp_path: Path) -> None:
    timing = "\n[timing]\nturn_quiet_seconds = 0.4\nfirst_word_budget_seconds = 5.0\n"
    local = FakeModel(replies=[reply("Fine."), reply("Yes.")])
    rig = rig_with(tmp_path, local=local, extra=timing)
    rig.face.speech_ended_at = rig.clock.now - 2.3
    agent = start(rig)
    until(rig, agent, "listening")
    # 2.3 s is inside a budget of 5.0 s.
    assert not any(text.startswith("over budget") for text in rig.detail)
    # A later turn is taken after 0.4 s of quiet, not 1.2 s.
    rig.hear("and tomorrow")
    rig.frames(0.6)
    assert len(local.chats) == 2


def test_a_later_turn_is_timed_from_the_end_of_that_turn(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("Fine."), reply("Yes.")])
    rig = rig_with(tmp_path, local=local)
    agent = start(rig)
    until(rig, agent, "listening")
    # Nothing said when the first turn's speech ended: nothing was counted from.
    assert agent.first_word_seconds is None
    rig.hear("and tomorrow")
    rig.face.speech_ended_at = rig.clock.now
    rig.frames(TURN_QUIET_SECONDS + 0.3)
    until(rig, agent, "listening")
    # The pause she waited for is part of the time, as the owner waits through it.
    assert agent.first_word_seconds is not None
    assert agent.first_word_seconds >= TURN_QUIET_SECONDS


def test_her_answers_two_parts_go_to_her_view(tmp_path: Path) -> None:
    """The narrative she speaks, and the content she chose to show beside it (MO-27)."""
    local = FakeModel(
        replies=[
            reply("Air scatters blue light.", "Rayleigh scattering", "blue ~450 nm"),
            reply("At sunset the path is longer.", "sunset: red"),
        ]
    )
    rig = rig_with(tmp_path, local=local)
    agent = start(rig, "why is the sky blue")
    until(rig, agent, "listening")
    assert rig.face.narrative == ["Air scatters blue light."]
    assert rig.face.content == ["Rayleigh scattering", "blue ~450 nm"]
    rig.hear("and at sunset")
    rig.frames(TURN_QUIET_SECONDS + 0.3)
    until(rig, agent, "listening")
    # Her transcript grows; the content is the latest answer's.
    assert rig.face.narrative == [
        "Air scatters blue light.",
        "At sunset the path is longer.",
    ]
    assert rig.face.content == ["sunset: red"]
    # Only the narrative was spoken: the content is shown, never said.
    assert "Rayleigh scattering" not in rig.voice.said
    assert rig.voice.said == [
        "Air scatters blue light.",
        "At sunset the path is longer.",
    ]


# --- stop talking ends the answer, in piper's voice too (EC-8, MV-13) -----------------


def test_stop_talking_keeps_only_the_sentences_she_finished(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("It is three. It is cold. Wear a coat.")])
    # Her tones are off: the frames below are counted from her first word.
    rig = rig_with(tmp_path, local=local, extra="[tones.mother]\nvolume = 0\n")
    agent = start(rig)
    # The first sentence has been said, and the second is being said.
    rig.frames(0.4)
    assert agent.stage == "thinking"
    rig.face.hush()
    agent.quiet()
    until(rig, agent, "listening", limit=FRAME * 2)
    assert [message.role for message in agent.messages] == ["user", "assistant"]
    assert json.loads(agent.messages[-1].content) == {
        "summary": "It is three.",
        "detail": [],
    }
    # The rest is never said, and the model is not asked again for it.
    rig.frames(2.0)
    assert "Wear a coat." not in rig.voice.said
    assert len(local.chats) == 1
    assert agent.voice == "piper" and "voice: piper" in rig.detail


def test_stop_talking_while_she_listens_changes_nothing(tmp_path: Path) -> None:
    rig = rig_with(tmp_path, local=FakeModel(replies=[reply("Fine.")]))
    agent = start(rig)
    until(rig, agent, "listening")
    before = list(agent.messages)
    agent.quiet()
    rig.frames(FRAME)
    assert agent.stage == "listening" and agent.messages == before


# --- the kitchen on her turn (KA-2, KA-16) ---------------------------------------------


def test_on_the_gemini_path_she_is_told_her_tools_are_unavailable(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    gemini = FakeModel(replies=[reply("I cannot reach the kitchen now.")])
    rig = rig_with(
        tmp_path,
        local=local,
        gemini=gemini,
        watch=FakeWatch(chat="loading"),
        extra=WITH_TOOL,
        tools={"set_timer": FakeTool()},
    )
    agent = start(rig, "what's for dinner")
    until(rig, agent, "listening")
    assert local.chats == []
    (asked,) = gemini.chats
    # No tool is offered to Gemini (TK-13), and she is told so in her prompt.
    assert asked.tools == ()
    assert asked.system.endswith(TOOLS_UNAVAILABLE + "\n")
    assert asked.system.startswith(agent.request(rig.config).system)
    assert "tools: unavailable on the gemini path" in rig.detail
    assert rig.voice.said == ["I cannot reach the kitchen now."]


def test_a_gemini_answer_of_a_definition_with_no_tools_is_told_nothing(
    tmp_path: Path,
) -> None:
    gemini = FakeModel(replies=[reply("Hello.")])
    rig = rig_with(
        tmp_path,
        gemini=gemini,
        watch=FakeWatch(DOWN),
        extra='\n[[agents]]\nname = "mother"\ntools = []\n',
    )
    agent = start(rig)
    until(rig, agent, "listening")
    assert TOOLS_UNAVAILABLE not in gemini.chats[0].system
    assert "tools: unavailable on the gemini path" not in rig.detail


def test_what_a_tool_produced_is_shown_before_what_she_chose(tmp_path: Path) -> None:
    table = Content(
        KIND_TABLE,
        columns=("Day", "Dinner"),
        rows=(("Monday", "Soup"),),
        caption="week of 2026-12-07 (draft)",
    )
    built: list[str] = []

    def build(result: str) -> Content | None:
        built.append(result)
        return table if result.startswith("{") else None

    local = FakeModel(
        replies=[
            ChatAnswer("", (CALL,)),
            reply("Soup on Monday.", "Monday: soup"),
            reply("Nothing more."),
        ]
    )
    seams = Seams(
        models=fake_models(local=local),
        watch=FakeWatch(),
        tools={"set_timer": FakeTool(result='{"slots": []}')},
        tool_content={"set_timer": build},
    )
    rig = AgentRig(tmp_path, extra=WITH_TOOL, seams=seams)
    shown: list[Response] = []
    rig.face.show = lambda response, definition=None: shown.append(response)  # type: ignore[method-assign]
    agent = start(rig, "what is the week")
    until(rig, agent, "listening")
    assert built == ['{"slots": []}']
    (answer,) = shown
    # The table code built stands first; her own text follows it.
    assert answer.projection() == (
        table,
        Content(KIND_TEXT, lines=("Monday: soup",)),
    )
    assert "[table: week of 2026-12-07 (draft)]" in rig.detail
    # The next turn shows nothing of the last one's tools.
    rig.hear("thank you")
    rig.frames(TURN_QUIET_SECONDS + 0.2)
    until(rig, agent, "listening")
    assert len(shown) == 2
    assert shown[-1].projection() == (Content(KIND_TEXT, lines=()),)
