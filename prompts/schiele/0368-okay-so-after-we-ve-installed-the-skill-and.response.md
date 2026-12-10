---
run: schiele/0368
at: 2026-12-10T22:55:37.734Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: 92de1553df63
template-sha: 44af0dfef32e
commit: 57c263a+
attachments: []
read:
  - AGENTS.md
  - src/autobot/agents/kitchen.py
  - docs/plans/active/the-kitchen-face-PLAN.md
  - src/autobot/agents/personas.py
  - config/autobot.toml
  - src/autobot/agents/core.py
  - src/autobot/agents/local_model.py
  - tests/daemon/test_daemon_kitchen_turns.py
  - src/autobot/agents/tools/kitchen.py
  - src/autobot/daemon/service.py
  - server/src/autobot_server/chat.py
  - server/src/autobot_server/ollama.py
  - src/autobot/daemon/projection.py
  - server/src/autobot_server/eval.py
  - server/eval/tool_calls.jsonl
  - src/autobot/deck/static/deck.js
  - server/src/autobot_server/runtime.py
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
outcome: success
usage:
  input: 907496
  output: 8681
  peak: 167706
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 30
  sandbox: false
---

I've read enough to answer both halves. Here is what I found and what I'd do.

## Part 1: Why Mother says "okay" and then does nothing

This is a bug, not a gap in your sessions, and it's a specific one: **Mother can't call a tool in production, because the request she sends constrains the model to a JSON shape that has no room for a tool call.**

The chain:

1. `Core.request()` in `src/autobot/agents/core.py` builds every request with **both** `response_schema=schema` (the `{"summary", "detail"}` object from `response_schema()`) **and** `tools=tools_of(...)`.
2. `Ollama.request_body()` in `server/src/autobot_server/ollama.py` turns the schema into `body["format"] = schema` and the tools into `body["tools"]`. Ollama's `format` is a grammar constraint: the model's output *must* be a JSON object with `summary` and `detail`. Qwen3's tool calls are emitted as text that Ollama parses out of the content; under that grammar they cannot be emitted. So the model's only legal move is `{"summary": "Okay.", "detail": []}`.
3. Her prompt in `config/autobot.toml` then makes it worse: step 1 of "To plan a week" is *"Say one short line first, such as 'Let me look at the week.'"*. The model does exactly that, as its whole turn, since it has no way to also call `get_week_context`.
4. Back in `Core._finished()`: `final.tool_calls` is empty, content is non-empty, so she speaks the summary and goes to `_listen()`. That's the "okay" and silence. Her detail panel should show `answered by the local model (qwen3:8b)` with **no** `tool ...:` lines, which would confirm it.

Why this was never caught:

- The tests (`tests/daemon/test_daemon_kitchen_turns.py`) drive `Core` with a `FakeModel` that returns scripted `ChatAnswer(..., tool_calls)`. The loop in `_run_tools` / `_tools_ran` is correct and tested; the fake just never has to obey a grammar.
- The server eval, which was the one thing that touched a real model, measures tool calls **without the schema**: `score_tool_call()` in `server/src/autobot_server/eval.py` builds `ChatRequest(system=TOOL_CALL_SYSTEM, messages=..., tools=case.tools)` and never sets `response_schema`. So "right tool 9x%" in a report says nothing about what Mother actually sends.

Two side effects you've probably hit too: the same path is behind the planner page's **Plan** button (`KitchenTurns` opens Mother on the device and sends `"mother, plan my week starting ..."`), so the planner can't plan either, and "add bread to the grocery list" said to Mother goes nowhere for the same reason. Meanwhile the kitchen display is empty because nothing has ever written a week: it's drawing an honest empty store, not a broken one.

One thing that *does* work today: the `kitchen` keyword door (`src/autobot/agents/kitchen.py`) calls no model. "what's for dinner", "we're out of eggs", "add bread to the list", "we're eating out friday" all hit it directly through the `dinner`/`pantry`/`kitchen` routes and their `examples`. "Add bread to the grocery list" misses because `_ADD` wants `to the (shopping )?list`; "add bread to the list" would land.

### The fix (a build task, not an ask)

Pick one of three; I'd take the first.

1. **Drop the schema whenever tools are offered.** In `Core.request()`, send `response_schema=None` when `tools` is non-empty; keep the FORMAT text in the system prompt so the final answer is still asked for as JSON (`parse_model_response` already tolerates plain text and fenced JSON via `summary_so_far`). Then the model can call a tool *or* answer. This is what the eval already measures, so the measured numbers become true of production.
2. **Two-phase per round.** Ask with tools and no schema; when the answer has no tool calls and isn't valid JSON, re-ask once with the schema. Costs one extra round-trip on the last turn only.
3. **Do it server-side** in `request_body`: omit `format` when `tools` is present. Same effect, but it hides a contract decision in the runtime adapter; I'd rather the NUC decide.

Alongside it:

- **Fix the prompt.** Delete "Say one short line first" from the plan steps in Mother's `prompt`. The model treats it as a turn. If you want her to speak before a long tool chain, that belongs in code (a canned line spoken by `Core` when the first round's calls include `get_week_context`), not in the prompt.
- **Make the eval honest.** `score_tool_call` should build its request the way `Core.request()` does, including the schema decision, so `make server-eval` catches a regression.
- **Add one real-shape test.** A fake Ollama in `server/tests/test_chat.py` or `test_ollama.py` that asserts `format` is absent from the body when `tools` is present (or whichever rule you choose).

Do this before anything about the display, because every kitchen surface you build on Mother will look dead until she can call `set_slot`.

## Part 2: Fold the display into the deck?

I partly agree, and I think the design already does the folding for you in the right direction, just not the one you named.

**What's already built toward it:**

- The `kitchen` agent's definition carries `pages = ["https://branch.local:8443/kitchen/"]`, and `drawItem()` in `deck.js` already frames a `page` item in a sandboxed `<iframe>` (DK-32). So the deck *can* show the kitchen app in the game panel today; what's missing is the kitchen agent (or Mother's kitchen tools) actually emitting a `page` content item, and the projection's `project()` admits it only if it's in `pages`.
- The plan written last session, `docs/plans/active/the-kitchen-face-PLAN.md`, goes the other way: extract the deck's session client into `session.js` (step 1) and let the **display** join the tablet's deck session (steps 2–6), with the autobot cell, the heard line and the response sheet drawn in the kitchen's design. That gives you exactly one live, voice-paired kitchen application, on the tablet, in large type.

**Where I'd push back on "revamp the deck" as the frame:**

- The deck is a CRT console at phone distance; the display is a counter surface at two metres under a different design record (`parchment`, per `DESIGN.md`). An iframe of `/kitchen/display` inside the deck's `#content` box gives you a tablet UI squeezed into a game panel, in two visual languages at once, with the deck's chrome eating the room. It works as a *preview*; it isn't the kitchen face.
- The sandbox the deck gives a page (`allow-scripts allow-forms`, no `allow-same-origin`) blocks the kitchen page's `fetch` to `/kitchen/api/*` and its `EventSource`, so a framed kitchen page would be inert. You'd be loosening DK-32 to make it live, for a surface you didn't want it on.

**What I'd actually do, in order:**

1. Fix the tool-call bug above and the prompt. Verify by voice: "autobot, mother, plan my week" should produce `tool get_week_context: ...` lines in the detail and a week table in the projection (`week_table` in `tools/kitchen.py` already builds it).
2. Build `the-kitchen-face-PLAN.md` steps 1–3 and 5. After step 1, the deck and the display share one client; after 2–3 the tablet listens and shows autobot; after 5 you have "next step", "start the timer" at the stove. That's the "fully interactive application paired with the session" you described, with the kitchen design, not the console's.
3. Then, cheaply, make the deck show the kitchen as a *view* while the kitchen skill runs: have the `kitchen` agent's answers (and Mother's turns whose `_kept` content includes the week table) attach a `page` item for `/kitchen/display`, which the projection already admits. That's one line in `kitchen.py`'s `Response(... content=(Content(KIND_PAGE, url=..., title=...),))` plus deciding whether the iframe sandbox gains `allow-same-origin`. Treat it as a mirror of the tablet in the deck, not as the tablet.

So: yes to one live kitchen interface, no to building it inside the deck's console. The deck's *session machinery* is the thing to share, and that plan already shares it. The deck's *screen* stays the console, with the kitchen framed as a view when the skill is active.

One correction to how you framed it: you said you can't get to the display because you can't get Mother to save a record. The keyword door already saves: say "autobot, we're eating out friday" or "autobot, add bread to the list" and `data/kitchen/` gets a journal line and the display's Home/Lists redraw from `/kitchen/events`. That's a useful smoke test of the display *before* Mother is fixed.
