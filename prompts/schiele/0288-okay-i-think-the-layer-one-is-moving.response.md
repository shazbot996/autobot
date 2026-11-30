---
run: schiele/0288
at: 2026-11-30T03:27:56.636Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: 24a8e09cc974
template-sha: 44af0dfef32e
commit: 6b7de75+
attachments: []
read:
  - AGENTS.md
  - docs/context/ARCH.md
  - docs/context/INFRASTRUCTURE.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - src/autobot/agents/core.py
  - src/autobot/agents/local_model.py
  - src/autobot/agents/models.py
  - src/autobot/agents/gemini.py
  - server/src/autobot_server/chat.py
  - config/autobot.toml
  - src/autobot/agents/registry.py
  - src/autobot/gcp/client.py
  - src/autobot/agents/weather_api.py
  - src/autobot/tui/face.py
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - src/autobot/tui/app.py
outcome: success
usage:
  input: 665764
  output: 9917
  peak: 147662
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 24
  sandbox: false
---

## The short answer

You don't have a two-server problem. You have a naming problem: "Mother lives on `GAMEON1`" is only half true, and the half that matters for this question is false.

What lives on `GAMEON1` is Mother's **language model**. Mother the **agent**, the thing that holds her conversation, decides what to do with her answers, and reaches the world, is `Core` in `src/autobot/agents/core.py`, and it runs on the NUC, inside the face's process, next to your Google Cloud key. The spec already fixed this on purpose:

- **IS-5**: the server is stateless; every request carries the whole conversation from the NUC.
- **IS-7**: the server reaches no cloud service and holds no Google Cloud credential. Gemini is "still called by the NUC as the service account".
- **IS-21**: "The server executes no tool and holds no agent list. Adding an agent or a tool changes only the NUC's configuration and code."
- **IS-20**: a handoff to Gemini is carried out by the NUC.

And the code does exactly that. `Core.request()` sends the definition's tools as schemas (`tools_of`), `server/src/autobot_server/chat.py` passes them to the model and only *reports* the tool calls back, and `Core._run_tools` runs each one on the NUC from `Seams.tools` and sends the results back as `role: tool` messages, for up to `[server] tool_rounds` rounds. The whole loop is built. The one thing that doesn't exist is a tool to register: `Seams.tools` in `src/autobot/tui/face.py` says it plainly, *"None ships."*

So: **the NUC does not need to become an API server or an MCP server.** It is already the tool runner. An MCP server on the NUC would need `GAMEON1` to call *into* the NUC, which reverses the one direction of trust you have (NUC → `GAMEON1:8300`, token, firewall from one address, IS-13), puts your GCP identity behind a network surface, and contradicts IS-7 and IS-21. Keep the model dumb and remote; keep the hands local. Calls only ever go NUC → `GAMEON1` and NUC → Google.

## Your first skill is already there

"Let Mother make a Gemini query" is built in two forms:

- **Handoff (IS-20).** `handoff_agents()` in `core.py` gives Mother the closed list of every agent whose `model = "gemini"`. Today that's `question`. Her prompt tells her to hand hard questions off; `read_handoff` checks the answer; `_send_handoff` asks that agent's chain from the NUC as the service account; she speaks the answer in her own voice (MO-7).
- **Fallback (IS-18).** `fallback = ["gemini", "the server is away"]` in `config/autobot.toml`: when `GAMEON1` is down, `models.choices()` passes over `local` and asks `AdkModel`.

If that doesn't feel like it's working, the thing to test is the handoff, not the plumbing.

## The lists skill: what's missing and the pattern it sets

The lists workflow you describe ("which list? I'll make it or manage it") is a textbook multi-turn tool-calling conversation, and yes, Mother can run it herself once she has the tools. What's missing is three things, and they are the pattern for every skill after it:

**1. A tool registry on the NUC.** The twin of `AGENTS` in `src/autobot/agents/registry.py`: one `BuiltTool` per name, with its code in its own module, imported on first use, and a one-paragraph `about` for the editor. The app builds `Seams.tools` from it. A tool reaches Google Cloud only through `autobot.gcp.client.connect` (GC-4), exactly as `weather_api.py` reaches Secret Manager.

**2. One skill, two doors.** Build the lists code once, behind a storage seam (`ListStore` protocol, a Cloud Storage implementation and a fake), and expose it two ways:
- as **tools** Mother calls (`list_lists`, `create_list`, `add_item`, `remove_item`, `read_list`), for the conversational "which list would you like me to maintain?" flow;
- as a **`model = "none"` agent** reached by keyword (`"autobot, add milk to the shopping list"`), for Tier 1, so the common case never pays for a model round-trip and works when `GAMEON1` is off.

That second door matters: a tool round costs two model passes plus a GCS round trip, so a Mother-driven list edit will likely blow MO-12's 2.0 s first-word budget. That's one detail line, not an error, but a Tier 1 keyword path is the one that'll feel good.

**3. Where tools are declared and managed.** The loader already accepts `[[agents.tools]]` under each agent (the config comment says so, and `tools_of` reads it). I'd move the catalogue up one level: a top-level `[[tools]]` table (name, description, parameters, and the tool's own settings, e.g. `bucket`, `prefix`, rate limits), with each agent's `tools = ["lists"]` naming entries, the same way `[[routes]]` name agents. Reason: the lists tool will be carried by Mother *and* by the `lists` agent; a tool declared inside one agent can't be shared. Then the management surface is obvious:
- **4 Agents → Tools** (a Tool editor): the catalogue, each tool's description, parameters and settings, which agents carry it, and a "try" that runs the tool with typed arguments against the fake or the real store, like Agent routing's try.
- **Agent editor**: the agent's `tools` as checkboxes.
- **5 Connections → Google Cloud, step 8 Cloud Storage**: already exists and already checks `[gcp] buckets`; it gains the bucket, `storage.googleapis.com` in `needs.py`, and `roles/storage.objectAdmin` on *that bucket only* (GC-6). You run the `gcloud` it shows.
- **Nothing on the inference server console.** IS-21 keeps the server tool-blind, and that's right.

## Two things I'd flag before you commit

**GCS vs ADR 0002.** `AGENTS.md` says "Never move agent memory or agent state off the local machine," and AG-11 says agent state lives on the NUC. A list in a bucket sits right on that line. I think the honest resolution is a new decision: *the owner's documents (lists) are not agent state; they may live in the owner's own bucket; Mother's conversation memory and every agent's state stay on the NUC.* That keeps ADR 0002's purpose (nothing autobot *learns* leaves the house) and gives you the GCS exercise you want. The alternative, local file as source of truth with GCS as a write-through mirror, keeps lists working when the internet's down and is what I'd do if the lists were going to matter daily. Your call; the spec should record it either way.

**Tool calls on `qwen3:8b` are unmeasured.** `make server-eval` (IS-26) measures routing JSON, not tool-call validity. Add a labelled tool-call set to `server/eval/` before trusting the conversational flow. Also, `AdkModel.chat` in `gemini.py` "is given no tools: a tool call is the local model's to make", so with the server away, lists through Mother won't work; the keyword agent still will. Fine for now; note it.

## Recommended action

Write one spec, with the lists skill as its first worked instance, and let it list the ADR and the schema changes under "Changes needed elsewhere". Then a plan from it. Here's the prompt:

---

**Prompt (create a spec):**

> Create `docs/specs/active/autobot-tools-and-skills-SPEC.md`: "Tools and skills: how Mother reaches services from the NUC". It settles that the inference server stays tool-blind and stateless (IS-5, IS-7, IS-21) and that every tool runs on the NUC, from the face's process, reaching Google Cloud only through `autobot.gcp.client.connect` as the service account (GC-4). No API or MCP server is added to the NUC; calls go only NUC → `GAMEON1` and NUC → Google.
>
> Specify: (1) a **tool registry** `src/autobot/agents/tools/registry.py`, the twin of `agents/registry.py`, one `BuiltTool` per name with its code in its own module and an `about` for the editor; the app builds `Seams.tools` from it. (2) A top-level **`[[tools]]`** catalogue in `config/autobot.toml` (name, description, parameters in the existing `Parameter` shape, and per-tool settings), replacing `[[agents.tools]]`; an agent's `tools` lists names from it. `core.tools_of` reads the catalogue. (3) The **"one skill, two doors"** rule: a skill's code is written once behind a seam and may be exposed both as tools Mother calls and as a `model = "none"` keyword agent, so the common case stays in Tier 1. (4) The **lists skill** as the first instance: tools `list_lists`, `create_list`, `add_item`, `remove_item`, `read_list`; a `ListStore` protocol with a Cloud Storage implementation over `storage.googleapis.com` in one bucket named in `[gcp] buckets`, with the service account holding `roles/storage.objectAdmin` on that bucket only (GC-6), plus a fake for tests; a `lists` agent with routes `list`/`lists`; Mother's prompt and the workflow (name a list; existing → manage, new → create, ask when unsure); a rate control in the pattern of `weather_api.RateControl` (AG-6, GC-10). (5) **Management**: a **Tools** entry in the configuration board's **4 Agents** panel (the Tool editor: catalogue, settings, which agents carry each, a "try" with typed arguments); the Agent editor shows `tools` as a choice; the Google Cloud screen's Cloud Storage step checks the bucket, the API and the role and shows the `gcloud`; nothing on the inference server console. (6) **Evaluation**: `make server-eval` gains a labelled tool-call set under `server/eval/` (IS-26). (7) **Constraints**: no new audio path (`CN-1`, `CN-2`), tests on fakes with no network (AG-12), the NUC-only rules unchanged.
>
> Under "Changes needed elsewhere" list: a new ADR, "The owner's documents may live in Cloud Storage; agent memory and state stay on the NUC" (ADR 0002, AG-11, AGENTS.md "What not to touch"); `SCHEMA.md` (`[[tools]]`, agent `tools`, the `ListStore` object shape); `needs.py` (`storage.googleapis.com`, the bucket role); `AGENTS.md` and `ARCH.md` (the tool seam); the agents spec (AG-1 gains `tools`; AG-10 the choice); the configuration board spec (the Tools entry); IS-26 (the tool-call set). Under "Open Questions" record: GCS as source of truth vs a local file with GCS write-through; whether `AdkModel.chat` should be given tools so lists work through Mother's Gemini fallback; and MO-12's budget on a tool round.
