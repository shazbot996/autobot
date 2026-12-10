"""Mother and the list tools: offered to the home model, never to Gemini (TK-13).

Every model is a fake and the watcher is a fake.
"""

from __future__ import annotations

import json
from pathlib import Path

from agents.agent_fakes import FRAME, AgentRig, FakeModel, fake_models
from agents.lists_fakes import FakeListStore, lists_context
from autobot.agents.core import Core
from autobot.agents.gemini import ChatAnswer
from autobot.agents.lists_agent import ListsAgent
from autobot.agents.tools.registry import build_tools
from autobot.config import (
    AGENT_LISTS,
    AGENT_MOTHER,
    KITCHEN_TOOLS,
    LISTS_TOOLS,
    MOTHER_PROMPT,
)
from autobot.server.watch import DOWN
from autobot.tui.face import Seams
from server.server_fakes import FakeWatch

SAID = "put milk on the shopping list"


def bench(
    tmp_path: Path, local: FakeModel, gemini: FakeModel, watch: FakeWatch
) -> AgentRig:
    seams = Seams(models=fake_models(gemini=gemini, local=local), watch=watch)
    rig = AgentRig(tmp_path, seams=seams)
    context = lists_context(rig.config, tmp_path, store=FakeListStore())
    seams.tools = build_tools(rig.config, context)
    seams.lists = context.lists
    return rig


def turn(rig: AgentRig) -> Core:
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    waited = 0.0
    while agent.stage != "listening":
        assert waited < 30.0, rig.summary
        rig.frames(FRAME)
        waited += FRAME
    return agent


def answer(text: str) -> ChatAnswer:
    return ChatAnswer(json.dumps({"summary": text}))


def test_her_prompt_carries_the_lists_workflow() -> None:
    for word in ("list_lists", "create_list", "ask which list", "ask before you act"):
        assert word in MOTHER_PROMPT, word


def test_with_the_home_model_up_her_request_carries_her_fifteen_schemas(
    tmp_path: Path,
) -> None:
    local, gemini = FakeModel(replies=[answer("Done.")]), FakeModel()
    rig = bench(tmp_path, local, gemini, FakeWatch())
    turn(rig)
    (sent,) = local.chats
    assert [tool.name for tool in sent.tools] == [*LISTS_TOOLS, *KITCHEN_TOOLS]
    assert [tool.description for tool in sent.tools] == [
        rig.config.tool(name).description for name in (*LISTS_TOOLS, *KITCHEN_TOOLS)
    ]
    assert gemini.chats == []


def test_with_the_home_model_away_gemini_is_offered_no_tool(tmp_path: Path) -> None:
    local = FakeModel(replies=[answer("Done.")])
    gemini = FakeModel(replies=[answer("I cannot reach the lists just now.")])
    rig = bench(tmp_path, local, gemini, FakeWatch(DOWN))
    turn(rig)
    (sent,) = gemini.chats
    assert sent.tools == ()
    assert local.chats == []
    # The lists agent needs no model, so it still answers.
    agent = rig.run(AGENT_LISTS, "add milk to the shopping list")
    assert isinstance(agent, ListsAgent)
    rig.finish(agent)
    assert rig.voice.said[-1] == "Added milk to the shopping list."
    assert len(gemini.chats) == 1 and local.chats == []
