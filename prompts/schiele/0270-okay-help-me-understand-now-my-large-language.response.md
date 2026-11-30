---
run: schiele/0270
at: 2026-11-29T21:00:12.383Z
mode: direct
agent: direct:ask
model: claude:claude-opus-5-5
target: null
template: direct/ask
prompt-sha: 512837e6ab91
template-sha: 44af0dfef32e
commit: 569e2c2+
attachments: []
read:
  - AGENTS.md
  - src/autobot/agents/local_model.py
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - server/src/autobot_server/chat.py
  - src/autobot/agents/core.py
  - config/autobot.toml
  - src/autobot/agents/base.py
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - src/autobot/agents/registry.py
  - src/autobot/tui/face.py
outcome: success
usage:
  input: 754722
  output: 4722
  peak: 86795
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 20
  sandbox: false
---

Mother can do much more than route. The part that lets her use tools is already built from end to end, but she has no tools, so all she can do today is talk and pass a question to Gemini. Nothing here was run; this is from reading the code and config.

## What Mother can do today
In `src/autobot/agents/core.py`, each turn she can do three things:
1. **Answer from the model.** She keeps the conversation in memory for that session only.
2. **Hand off to a Gemini agent.** She can only hand to agents whose `model = "gemini"` (`handoff_agents`). In `config/autobot.toml` that is only `question`, so her only option is "ask Gemini a question".
3. **Call tools.** This is the unused part:
   - **Declaring.** Tools are declared in an agent's definition as `[[agents.tools]]`, each with a name, a description and parameters. They are sent with every request as schemas (`tools_of`).
   - **Calling.** The model on GAMEON1 can answer with tool calls. The server only passes them back and never runs anything (IS-21, `server/src/autobot_server/chat.py`).
   - **Running.** The NUC looks each call up by name in `Seams.tools` and runs it. The text result goes back to the model, for up to `[server] tool_rounds = 3` rounds per turn (`_run_tools`).

Two things are empty. Mother's `[[agents]]` entry declares no tools, and `Seams.tools` in `src/autobot/tui/face.py` says "None ships." That's why she "doesn't really do anything".

## How a capability is defined
A Mother tool needs two pieces:
- **The declaration, in `config/autobot.toml`.** Add an `[[agents.tools]]` entry under her agent. Its parameters can only be `string`, `integer`, `number` or `boolean`, optionally limited to a list of allowed values. Nested objects aren't supported.
- **The code, on the NUC.** A Python function that takes the call's arguments and returns text, registered under the same name in `Seams.tools` where the app builds its `Seams`.

You don't change the server to add a tool. That was the point of IS-21.

## Where each kind of thing should live
| Kind of task | Best place | Why |
| --- | --- | --- |
| Commands you say often that always do the same thing ("time", "camera") | A Tier 1 agent with a keyword route | No model, quickest, works when GAMEON1 is off |
| Looking up data or taking an action in conversation ("is it colder tomorrow?", "set a timer", "add milk to the list", smart-home control) | A Mother tool | The model picks the tool and fills in the arguments, and your code does the work |
| Hard reasoning, broad knowledge, long tasks, cloud data | A Gemini agent she hands off to | Bigger model, and it runs from the NUC as the service account, within its quota caps |

A useful first step is to expose code you already have as tools. The weather lookup (`seams.weather`) and the clock (`seams.wall_clock`) already exist as seams. As tools, Mother could answer "do I need a jacket tonight?" instead of you having to say the `weather` command.

## How capable the model is
She runs `qwen3:8b` with an 8,192-token context on the 2080 Ti.

**It handles well:**
- choosing among a small set of clearly described tools, roughly 5 to 10;
- filling in simple arguments;
- chaining 1 to 3 calls;
- turning a tool's result into a short spoken answer.

**It struggles with:**
- many similar tools;
- long plans of many steps;
- exact facts it would have to remember;
- arithmetic;
- long documents.

The 8k context also has to hold her prompt, every tool's schema and the conversation. `request()` drops the oldest turns to fit, so each tool you add costs her some memory of the conversation.

**Each tool round is another full trip to the model.** Your 2-second first-word budget (MO-12) covers only the first answer. A turn with a tool call will often run over it. That just adds a line on the screen; nothing fails.

## Gaps to know about before you build
- **Nothing persists.** Her conversation is gone when the session ends (AG-11). ADR 0002 says agent state should live on the NUC, but no agent keeps state yet (`src/autobot/agents/base.py`). Long-term memory, like notes or preferences, would be a NUC tool backed by a local file, not something stored in the cloud.
- **Tools aren't confirmed first.** The "this may cost money" question (`confirm_request`) applies to handoffs only. A tool that spends money or does something hard to undo needs its own check.
- **Only one handoff target.** To give her more than `question`, add more `[[agents]]` with `model = "gemini"` and a clear `description`. She chooses between them by those descriptions.
- **No screen layouts for her answers yet.** MO-27 leaves these to be defined as her tools are built. A tool that returns something like a table or a forecast is the natural time to add the first one.

I can write a spec for a first set of Mother tools (weather, time, timers, notes) and how they're registered and tested, if you'd like.
