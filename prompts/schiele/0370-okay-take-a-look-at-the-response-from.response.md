---
run: schiele/0370
at: 2026-12-10T23:11:16.735Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: 99749d04f033
template-sha: 963e2e5821ed
commit: 0d63c57+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
  - src/autobot/agents/core.py
  - src/autobot/server/contract.py
  - server/src/autobot_server/contract.py
  - server/src/autobot_server/eval.py
outcome: success
usage:
  input: 5856360
  output: 37801
  peak: 135333
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 73
  sandbox: true
  changed:
    - config/autobot.toml
    - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
    - server/src/autobot_server/console/playground.py
    - server/src/autobot_server/console/render.py
    - server/src/autobot_server/contract.py
    - server/src/autobot_server/eval.py
    - server/src/autobot_server/profiles.py
    - server/tests/test_chat.py
    - server/tests/test_console_playground.py
    - server/tests/test_eval_tool_calls.py
    - src/autobot/agents/core.py
    - src/autobot/config.py
    - src/autobot/server/contract.py
    - tests/agents/test_agent_core.py
    - tests/test_config_agents.py
---

I fixed the bug the review found: Mother can call her tools again. She still needs a real test by voice (below), because no test here talks to a real model.

**The cause.** Every request Mother sent carried both her tools and a JSON answer schema. Ollama enforces the schema as a strict format, and a tool call doesn't fit it. So the model's only possible reply was `{"summary": "Okay.", ...}`. Her prompt's first planning step, "Say one short line first", told it to do exactly that.

**The fix (the review's first option):**
- **No schema when tools are offered.** A small rule now decides what Mother's request carries: tools and no schema, or a schema when there are no tools. It sits in both copies of the contract (the NUC's and the server's). The format text in her prompt still asks for the summary-and-detail answer, and a plain-text reply is already read as its own summary. Gemini is never offered tools, so its request gets the schema back, as before.
- **The prompt.** I removed "Say one short line first" from the planning steps, in both `config/autobot.toml` and the default in `config.py`. I edited only that block and left your tablet approval alone. The kitchen skill spec (KA-12) still wants a quick first word on a planning turn, so the NUC now says "Let me look at the week." itself when her first tool round calls `get_week_context`. It counts as her first word, and her answer is spoken after it. I corrected that one sentence of KA-12 to match.
- **The eval now matches what Mother sends.** Each tool-call case is built the way Mother's request is: the prompt, then the format text, then the same schema rule. `make server-eval` will now catch this bug if it comes back. The server isn't allowed to import the console, so I moved the small format-text helper into `profiles.py`. The console's request preview had the same problem and follows the same rule now.
- **New tests:**
  - a request with tools reaches the fake Ollama with tools and no `format`;
  - a definition with no tools still asks for the schema;
  - the Gemini path gets the schema back;
  - a round that reads the week says the line, then the answer;
  - an eval case is asked for the schema only when it offers no tools;
  - the prompt no longer has the "say a line first" step.

**Checks:**
- `make lint` and `make typecheck` pass.
- `make test`: 3623 passed, 36 failed, 9 errors, none from this change:
  - 40 are socket tests that the sandbox stops from opening a socket;
  - 4 fail because the committed `config/autobot.toml` differs from the defaults the tests expect (tone, theme, approved devices);
  - 1 (`test_client`) expects a server address and contract version that the committed config no longer has.
- The server's tests can't run here the usual way, since that environment only exists on GAMEON1. Run with this venv instead, all 558 pass.
- The conformance check passes, with one warning about a missing section in your kitchen face plan.

**What to do next.**
1. Run `make server-eval` on GAMEON1 to get real numbers. Her format text still says "Reply with one JSON object and nothing else", which could still put the model off calling a tool. The eval now measures exactly that.
2. Try her by voice: "autobot, mother, plan my week". You should hear "Let me look at the week.", and her detail panel should show `tool get_week_context: …` lines.

Files I changed:
- `src/autobot/server/contract.py`: the rule that drops the schema when tools are offered (NUC copy).
- `server/src/autobot_server/contract.py`: the same rule (server copy).
- `src/autobot/agents/core.py`: Mother's requests use the rule, Gemini gets the schema back, and the NUC says "Let me look at the week." on a planning turn.
- `src/autobot/config.py`: removed "Say one short line first" from the default prompt.
- `config/autobot.toml`: the same removal in the shipped prompt; nothing else in the file touched.
- `server/src/autobot_server/eval.py`: tool-call cases built as Mother's requests are.
- `server/src/autobot_server/profiles.py`: now holds the format-text helper.
- `server/src/autobot_server/console/render.py`: uses the helper from `profiles.py`.
- `server/src/autobot_server/console/playground.py`: the console's request follows the same rule.
- `docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md`: KA-12 says the NUC speaks the first line, not her prompt.
- `tests/agents/test_agent_core.py`: no schema beside tools, schema without tools, Gemini's schema, the planning line.
- `tests/test_config_agents.py`: the step order without the removed line, and a check that it stays out.
- `server/tests/test_chat.py`: the Ollama request has tools and no `format`.
- `server/tests/test_console_playground.py`: the console's request has tools and no schema.
- `server/tests/test_eval_tool_calls.py`: cases are asked as Mother's request is, with the schema only when no tools are offered.
