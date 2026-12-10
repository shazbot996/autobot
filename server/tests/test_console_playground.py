"""`autobot_server.console.playground`: routing, chat and the dry run, the Stop and the hold (IC-16, IC-17)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.config import ServerSettings
from autobot_server.console import playground, render
from autobot_server.console.app import BadRequest, ConsoleApp
from autobot_server.console.playground import (
    CANDIDATE,
    CONFIRM,
    INSTALLED,
    ChatEvents,
    Playground,
    displaces,
)
from autobot_server.console.server_link import LinkError
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import StoreError
from autobot_server.contract import (
    Message,
    StreamDone,
    StreamToken,
    Tokens,
    Tool,
    contract_dir,
    format_event,
)
from autobot_server.ollama import Ollama
from autobot_server.profiles import DEFAULT_FORMAT_TEXT, first_profile
from tests.server_fakes import FakeClock, FakeReply
from tests.test_console_screens import HOST, PORT, Desk

ANSWER = '{"summary": "It is sunny.", "detail": ["High 70", "Low 50"]}'


def example(name: str) -> Any:
    return json.loads((contract_dir() / name).read_text(encoding="utf-8"))


def chat_chunks(text: str = ANSWER, pieces: int = 3) -> list[dict[str, Any]]:
    """Ollama's lines for a streamed answer of `text`, in `pieces`."""
    size = -(-len(text) // pieces)
    parts = [text[start : start + size] for start in range(0, len(text), size)]
    chunks: list[dict[str, Any]] = [
        {"message": {"role": "assistant", "content": part}, "done": False}
        for part in parts
    ]
    chunks.append(
        {
            "message": {"role": "assistant", "content": ""},
            "done": True,
            "prompt_eval_count": 412,
            "eval_count": 21,
        }
    )
    return chunks


class Ticking(FakeClock):
    """A clock that moves a quarter of a second every time it is read."""

    def __call__(self) -> float:
        now = self.now
        self.now += 0.25
        return now


class Trial:
    """A Playground on a `Desk`, with a candidate made as the test asks."""

    def __init__(self, root: Path, **candidate: Any) -> None:
        self.desk = Desk(root)
        self.desk.candidate("tuned", **candidate)
        self.runtimes: list[tuple[str, int]] = []
        self.playground = Playground(
            console=self.desk.console,
            link=self.desk.link,
            runtime_for=self._runtime,
            clock=Ticking(),
        )

    def _runtime(self, profile: Any) -> Ollama:
        self.runtimes.append((profile.model, profile.context))
        return Ollama(
            "http://127.0.0.1:11434",
            profile.model,
            profile.context,
            opener=self.desk.http,
        )

    def ollama_sent(self) -> list[dict[str, Any]]:
        """The bodies of the generations sent to Ollama."""
        return [body for path, body in self.desk.http.requests if path == "/api/chat"]

    def chat(self, choice: str, text: str = "hello", **more: Any) -> Response:
        body = {
            "profile": choice,
            "messages": [{"role": "user", "content": text}],
            **more,
        }
        return self.playground.run("chat", body)


def events(response: Response) -> list[tuple[str, dict[str, Any]]]:
    assert not isinstance(response.body, bytes)
    found = []
    for chunk in response.body:
        name, data = chunk.decode("utf-8").strip().split("\n", 1)
        found.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return found


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


# --- chat ---------------------------------------------------------------------------------


def test_a_candidate_chat_is_streamed_with_its_timing_and_its_two_parts(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, chat_temperature=0.7, chat_max_tokens=512)
    trial.desk.http.answers["/api/chat"] = chat_chunks()
    response = trial.chat(CANDIDATE)
    assert dict(response.headers)["Content-Type"] == "text/event-stream"
    found = events(response)
    names = [name for name, _ in found]
    # The first token, the timing right after it, the rest, the end, the result.
    assert names == ["token", "timing", "token", "token", "done", "result"]
    assert "".join(data["text"] for name, data in found if name == "token") == ANSWER
    assert found[1][1] == {"first_token_seconds": 0.25}
    result = found[-1][1]
    assert result["summary"] == "It is sunny."
    assert result["detail"] == ["High 70", "Low 50"]
    assert result["content"] == ANSWER
    assert result["tokens"] == {"prompt": 412, "completion": 21}
    assert (result["first_token_seconds"], result["total_seconds"]) == (0.25, 0.5)
    assert result["model"] == "qwen3:8b"
    # It went to Ollama directly, through the server's own request code.
    assert trial.desk.link.chats == [] and trial.runtimes == [("qwen3:8b", 8192)]
    (sent,) = trial.ollama_sent()
    assert (
        sent["stream"] is True and sent["think"] is False and sent["keep_alive"] == -1
    )
    assert sent["options"] == {"num_ctx": 8192, "temperature": 0.7, "num_predict": 512}
    assert sent["messages"][-1] == {"role": "user", "content": "hello"}
    # The core agent's prompt, as the NUC builds it, with the candidate's format text.
    system = sent["messages"][0]["content"]
    assert sent["messages"][0]["role"] == "system"
    assert (
        '{"summary": "...", "detail": ["...", "..."]}' in system
        and "- question: " in system
    )
    assert sent["format"]["required"] == ["summary", "detail"]
    assert sent["format"]["properties"]["handoff"]["properties"]["agent"]["enum"] == [
        "question"
    ]
    assert trial.desk.http.replies[-1].closed


def test_a_stopped_candidate_chat_closes_its_connection_to_ollama(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    trial.desk.http.answers["/api/chat"] = chat_chunks(pieces=6)
    response = trial.chat(CANDIDATE)
    assert isinstance(response.body, ChatEvents)
    first = next(response.body)
    assert first.startswith(b"event: token\n")
    reply = trial.desk.http.replies[-1]
    assert not reply.closed
    # The browser hangs up: the console's HTTP server closes the body.
    response.body.close()
    assert reply.closed
    # Nothing more comes: no `result`, so the page adds nothing to its conversation.
    assert list(response.body) == []
    assert reply.read < len(reply.lines)
    response.body.close()


def test_the_installed_profile_is_tried_through_the_server(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    stream = (
        format_event(StreamToken(text="It is "))
        + format_event(StreamToken(text="sunny."))
    ) + format_event(
        StreamDone(model="qwen3:8b", tokens=Tokens(prompt=400, completion=5))
    )
    raw = stream.encode("utf-8")
    # The server's events arrive cut anywhere, as a socket gives them.
    trial.desk.link.chat_lines = [raw[:7], raw[7:40], raw[40:]]
    found = events(trial.chat(INSTALLED, "what's the weather"))
    assert [name for name, _ in found] == ["token", "timing", "token", "done", "result"]
    # Free text is still two parts: its first sentence, and its lines.
    assert found[-1][1]["summary"] == "It is sunny."
    assert found[-1][1]["detail"] == ["It is sunny."]
    assert found[-1][1]["tokens"] == {"prompt": 400, "completion": 5}
    (sent,) = trial.desk.link.chats
    assert sent["stream"] is True and sent["messages"] == [
        {"role": "user", "content": "what's the weather"}
    ]
    assert sent["system"].endswith("- question: " + _question(trial) + "\n")
    assert "response_schema" in sent
    # Nothing went to Ollama from the console, and the server's reply is closed.
    assert trial.ollama_sent() == [] and trial.desk.link.replies[-1].closed
    # Stopping closes the console's connection to the server.
    trial.desk.link.chat_lines = [raw[:7], raw[7:]]
    stopped = trial.chat(INSTALLED)
    assert isinstance(stopped.body, ChatEvents)
    next(stopped.body)
    stopped.body.close()
    assert trial.desk.link.replies[-1].closed and list(stopped.body) == []


def _question(trial: Trial) -> str:
    from autobot_server.console import nuc_config

    agent = nuc_config.read(trial.desk.store.path).agent("question")
    assert agent is not None
    return agent.description


def test_a_stream_that_ends_without_its_done_ends_in_an_error() -> None:
    ended: list[bool] = []
    token = format_event(StreamToken(text="It is")).encode("utf-8")
    reply = FakeReply([token])
    stream = ChatEvents(reply, 0.0, Ticking(), lambda: ended.append(True))
    names = [chunk.decode().split("\n")[0] for chunk in stream]
    assert names == ["event: token", "event: timing", "event: error"]
    assert ended == [True] and reply.closed
    # An event that is not the contract's is not passed on.
    odd = ChatEvents(
        FakeReply([b"event: other\ndata: {}\n\n", b": comment\n\n"]),
        0.0,
        Ticking(),
        lambda: None,
    )
    assert [chunk.decode().split("\n")[0] for chunk in odd] == ["event: error"]


def test_the_conversation_must_be_the_contracts_messages(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    for messages in (
        None,
        [],
        "hello",
        [{"role": "user"}],
        [{"role": "owner", "content": "x"}],
    ):
        with pytest.raises(BadRequest):
            trial.playground.run("chat", {"profile": INSTALLED, "messages": messages})
    assert trial.desk.link.chats == [] and trial.ollama_sent() == []


# --- routing --------------------------------------------------------------------------------


def test_the_installed_route_is_the_servers_answer_and_its_seconds(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    trial.desk.link.route_answer = example("route-response.json")
    response = trial.playground.run(
        "route",
        {"profile": INSTALLED, "transcript": "  what's the   weather tomorrow "},
    )
    answer = body_of(response)
    assert answer == {
        **example("route-response.json"),
        "seconds": 0.25,
        "through": "the server",
    }
    (sent,) = trial.desk.link.routes
    assert sent["transcript"] == "what's the weather tomorrow"
    names = [agent["name"] for agent in sent["agents"]]
    assert "weather" in names and "mother" not in names
    assert trial.ollama_sent() == [] and trial.desk.link.holds == 0


def test_a_candidate_route_uses_its_prompt_and_sampling_against_ollama(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, route_temperature=0, route_prompt="Choose:\n{agents}\n")
    routed = {
        "agent": "weather",
        "mode": "forecast",
        "confidence": 0.92,
        "parameters": {},
    }
    trial.desk.http.answers["/api/chat"] = {
        "message": {"role": "assistant", "content": json.dumps(routed)},
        "done": True,
    }
    answer = body_of(
        trial.playground.run(
            "route", {"profile": CANDIDATE, "transcript": "the forecast"}
        )
    )
    assert answer == {**routed, "seconds": 0.25, "through": "Ollama"}
    (sent,) = trial.ollama_sent()
    assert sent["messages"][0]["content"].startswith("Choose:\n- ")
    assert sent["options"] == {"num_ctx": 8192, "temperature": 0.0}
    assert sent["stream"] is False and "enum" in json.dumps(sent["format"])
    assert trial.desk.link.routes == []
    # An answer outside the closed list is refused, as the server refuses it.
    trial.desk.http.answers["/api/chat"]["message"]["content"] = '{"agent": "nobody"}'
    with pytest.raises(Exception, match="named an agent outside the list"):
        trial.playground.run("route", {"profile": CANDIDATE, "transcript": "x"})


# --- the dry run ----------------------------------------------------------------------------

TIMER = {
    "name": "set_timer",
    "description": "Starts a timer.",
    "parameters": [{"name": "minutes", "type": "integer", "required": True}],
}
CALLS = [
    {"function": {"name": "set_timer", "arguments": {"minutes": 10}}},
    {"function": {"name": "set_timer", "arguments": {"minutes": 20}}},
]


def test_a_dry_run_shows_the_tool_calls_and_runs_nothing(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    trial.desk.http.answers["/api/chat"] = {
        "message": {"role": "assistant", "content": "", "tool_calls": CALLS},
        "done": True,
    }
    answer = body_of(
        trial.playground.run(
            "tools",
            {
                "profile": CANDIDATE,
                "text": "two timers, ten and twenty",
                "tools": TIMER,
            },
        )
    )
    assert answer["tool_calls"] == [
        {"id": "call-1", "name": "set_timer", "arguments": {"minutes": 10}},
        {"id": "call-2", "name": "set_timer", "arguments": {"minutes": 20}},
    ]
    assert answer["tools_sent"] == ["set_timer"] and answer["seconds"] == 0.25
    assert "runs no tool" in answer["note"]
    # One request, with the tool's schema, not streamed; no result was sent back.
    (sent,) = trial.ollama_sent()
    assert sent["stream"] is False
    assert [tool["function"]["name"] for tool in sent["tools"]] == ["set_timer"]
    assert [message["role"] for message in sent["messages"]] == ["system", "user"]
    assert not any(message["role"] == "tool" for message in sent["messages"])
    assert len(trial.desk.http.requests) == 1


def test_a_dry_run_through_the_server_and_with_the_core_agents_own_tools(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    whole = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": "call-1", "name": "set_timer", "arguments": {"minutes": 5}}
            ],
        },
        "model": "qwen3:8b",
        "tokens": {"prompt": 300, "completion": 12},
    }
    trial.desk.link.chat_lines = [json.dumps(whole).encode("utf-8")]
    answer = body_of(
        trial.playground.run(
            "tools", {"profile": INSTALLED, "text": "a timer", "tools": [TIMER]}
        )
    )
    assert answer["tool_calls"] == [
        {"id": "call-1", "name": "set_timer", "arguments": {"minutes": 5}}
    ]
    (sent,) = trial.desk.link.chats
    assert sent["stream"] is False
    assert sent["tools"] == [Tool.from_json(TIMER).to_json()]
    assert trial.desk.link.replies[-1].closed
    # Without a typed schema, the core agent's own tools go: her fifteen (TK-13, KA-8).
    trial.desk.link.chat_lines = [
        json.dumps({"message": {"role": "assistant", "content": "{}"}}).encode()
    ]
    plain = body_of(
        trial.playground.run("tools", {"profile": INSTALLED, "text": "a timer"})
    )
    assert plain["tools_sent"] == [
        "list_lists",
        "create_list",
        "add_item",
        "remove_item",
        "read_list",
        "get_week_context",
        "search_recipes",
        "propose_alternatives",
        "set_slot",
        "swap_slots",
        "add_experiment_recipe",
        "add_extra_item",
        "set_pantry_level",
        "pantry_query",
        "explain_plan",
    ]
    assert plain["tool_calls"] == []
    with pytest.raises(BadRequest, match="the tool schema is not a tool"):
        trial.playground.run(
            "tools", {"profile": INSTALLED, "text": "x", "tools": {"nam": "x"}}
        )


# --- the hold (IC-17) -------------------------------------------------------------------------


def test_a_candidate_displaces_when_its_model_or_context_differs() -> None:
    running = first_profile(ServerSettings(llm_model="qwen3:8b"), "a")
    from dataclasses import replace

    assert not displaces(replace(running, name="b", format_text="x"), running)
    assert displaces(replace(running, model="qwen3:14b"), running)
    assert displaces(replace(running, context=10240), running)


def test_a_displacing_candidate_is_confirmed_then_held_around_the_run(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, context=10240)
    routed = {"agent": "time", "mode": "", "confidence": 0.9, "parameters": {}}
    trial.desk.http.answers["/api/chat"] = {
        "message": {"role": "assistant", "content": json.dumps(routed)},
        "done": True,
    }
    body = {"profile": CANDIDATE, "transcript": "what time is it"}
    first = body_of(trial.playground.run("route", body))
    assert (
        first
        == {"confirm": "the NUC will fall back while this runs"}
        == {"confirm": CONFIRM}
    )
    # Nothing ran, and nothing was held.
    assert trial.ollama_sent() == [] and trial.desk.link.holds == 0
    answer = body_of(trial.playground.run("route", {**body, "confirmed": True}))
    assert answer["agent"] == "time"
    assert (trial.desk.link.holds, trial.desk.link.releases) == (1, 1)
    assert not trial.desk.link.held
    # The candidate's own context went to Ollama.
    assert trial.runtimes == [("qwen3:8b", 10240)]
    assert trial.ollama_sent()[0]["options"]["num_ctx"] == 10240
    # The installed profile never needs a hold, confirmed or not.
    trial.desk.link.route_answer = routed
    trial.playground.run("route", {"profile": INSTALLED, "transcript": "x"})
    assert trial.desk.link.holds == 1


def test_a_held_chat_is_released_when_its_stream_ends_or_is_stopped(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, model="qwen3:14b")
    trial.desk.http.answers["/api/chat"] = chat_chunks()
    assert body_of(trial.chat(CANDIDATE)) == {"confirm": CONFIRM}
    response = trial.chat(CANDIDATE, confirmed=True)
    # Held while the answer streams.
    assert (trial.desk.link.holds, trial.desk.link.releases, trial.desk.link.held) == (
        1,
        0,
        True,
    )
    assert [name for name, _ in events(response)][-1] == "result"
    assert (trial.desk.link.holds, trial.desk.link.releases) == (1, 1)
    # A stopped one is released at once, and only once.
    stopped = trial.chat(CANDIDATE, confirmed=True)
    assert isinstance(stopped.body, ChatEvents)
    next(stopped.body)
    stopped.body.close()
    stopped.body.close()
    assert (trial.desk.link.holds, trial.desk.link.releases) == (2, 2)


def test_a_run_that_fails_gives_the_hold_back(tmp_path: Path) -> None:
    trial = Trial(tmp_path, context=10240)
    trial.desk.http.error = OSError("refused")
    for kind, body in (
        ("route", {"transcript": "x"}),
        ("tools", {"text": "x"}),
        ("chat", {"messages": [{"role": "user", "content": "x"}]}),
    ):
        with pytest.raises(Exception, match="is not answering"):
            trial.playground.run(
                kind, {"profile": CANDIDATE, "confirmed": True, **body}
            )
    assert (trial.desk.link.holds, trial.desk.link.releases) == (3, 3)
    # A server that refuses the hold runs nothing.
    trial.desk.http.error = None
    trial.desk.link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering: refused"
    )
    tried = len(trial.ollama_sent())
    with pytest.raises(LinkError):
        trial.playground.run(
            "route", {"profile": CANDIDATE, "confirmed": True, "transcript": "x"}
        )
    assert len(trial.ollama_sent()) == tried


def test_leaving_the_screen_releases_a_hold(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    assert trial.playground.leave() == {"released": False}
    assert trial.desk.link.releases == 0
    trial.desk.link.hold()
    assert trial.playground.leave() == {"released": True}
    assert (trial.desk.link.releases, trial.desk.link.held) == (1, False)


# --- the screen and the routes ---------------------------------------------------------------


def test_the_screen_says_what_can_be_tried_and_that_the_nuc_shares_the_card(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, context=10240)
    shown = trial.playground.screen()
    assert (shown["installed"], shown["candidate"]) == ("default", "tuned")
    assert shown["displaces"] is True and shown["confirm"] == CONFIRM
    assert "may wait or time out" in shown["note"]
    assert (
        [tool["name"] for tool in shown["core_tools"]][:5]
        == ["list_lists", "create_list", "add_item", "remove_item", "read_list"]
        and len(shown["core_tools"]) == 15
        and shown["nuc_error"] == ""
        and shown["held"] is False
    )
    (tmp_path / "other").mkdir()
    assert not Trial(tmp_path / "other").playground.screen()["displaces"]


def test_what_cannot_be_tried_is_refused_in_one_line(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    alone = Playground(
        console=desk.console,
        link=desk.link,
        runtime_for=lambda profile: Ollama("http://127.0.0.1:11434", "", 0),
    )
    assert (
        alone.screen()["candidate"] == ""
        and alone.screen()["installed"] == "the [server] settings"
    )
    with pytest.raises(StoreError, match="there is no candidate profile to try"):
        alone.run("route", {"profile": CANDIDATE, "transcript": "x"})
    with pytest.raises(
        BadRequest, match="the profile to try is installed or candidate"
    ):
        alone.run("route", {"profile": "previous", "transcript": "x"})
    with pytest.raises(BadRequest, match="the request must carry transcript"):
        alone.run("route", {"profile": INSTALLED})
    with pytest.raises(BadRequest, match="the trial is route, chat or tools"):
        alone.run("speak", {"profile": INSTALLED})


def test_the_playground_is_reached_through_the_dispatch_and_keeps_nothing(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    get, post = playground.routes(trial.playground)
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
    assert set(post) == {
        "/api/playground/run",
        "/api/playground/route",
        "/api/playground/chat",
        "/api/playground/tools",
        "/api/playground/leave",
    }
    assert app.handle("GET", "/api/playground", HOST, b"").status == 200
    trial.desk.link.route_answer = example("route-response.json")
    said = "a transcript nobody else should read"
    body = json.dumps(
        {"kind": "route", "profile": INSTALLED, "transcript": said}
    ).encode()
    assert app.handle("POST", "/api/playground/run", page, body).status == 200
    assert app.handle("POST", "/api/playground/route", page, body).status == 200
    assert app.handle("POST", "/api/playground/leave", page, b"{}").status == 200
    assert app.handle("POST", "/api/playground/run", page, b"{}").status == 400
    # A trial without the page's session is refused, and a GET never runs one.
    assert app.handle("POST", "/api/playground/route", HOST, body).status == 403
    assert app.handle("GET", "/api/playground/route", HOST, b"").status == 405
    # The log has the paths and nothing of what was typed (IC-19).
    assert log[1] == "POST /api/playground/run 200 0.000"
    assert not any(said in line or "transcript" in line for line in log)
    assert list(tmp_path.rglob("*conversation*")) == []


def test_the_default_format_text_is_what_an_untouched_candidate_sends(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    assert trial.desk.profile("tuned").format_text == DEFAULT_FORMAT_TEXT
    assert render.response_schema([]) == {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "detail": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["summary", "detail"],
    }
    assert render.two_parts(
        '```json\n{"summary": "Hi  there.", "detail": "a\\nb"}\n```'
    ) == (
        "Hi there.",
        ("a", "b"),
    )
    assert render.two_parts("Just text. And more.\nSecond line.") == (
        "Just text.",
        ("Just text. And more.", "Second line."),
    )
    assert Message(role="user", content="x").to_json() == {
        "role": "user",
        "content": "x",
    }


def test_the_playgrounds_chat_is_titled_mother_and_drawn_as_her_panel(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    shown = trial.playground.screen()
    assert shown["chat"] == {"title": "Mother", "panel": "crt"}
    # Her prompt goes with every chat, and names her.
    trial.desk.http.answers["/api/chat"] = chat_chunks()
    events(trial.chat(CANDIDATE))
    (sent,) = trial.ollama_sent()
    assert sent["messages"][0]["content"].startswith(
        "You are Mother, the part of autobot"
    )
