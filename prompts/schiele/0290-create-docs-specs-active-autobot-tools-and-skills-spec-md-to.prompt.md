---
run: schiele/0290
at: 2026-11-30T03:47:53.237Z
mode: create
agent: create
model: claude:claude-opus-5-5
target: docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
template: create
prompt-sha: a73ce1afb720
template-sha: d7922285ccf1
commit: f3fd85b+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - docs/specs/active/autobot-google-cloud-configuration-screen-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - src/autobot/agents/registry.py
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - config/autobot.toml
  - src/autobot/agents/core.py
  - docs/specs/active/autobot-configuration-board-SPEC.md
  - src/autobot/agents/weather_api.py
outcome: success
usage:
  input: 536287
  output: 18021
  peak: 109480
  window: 1000000
cost: 0
---

Create docs/specs/active/autobot-tools-and-skills-SPEC.md: "Tools and skills: how Mother reaches services from the NUC". It settles that the inference server stays tool-blind and stateless (IS-5, IS-7, IS-21) and that every tool runs on the NUC, from the face's process, reaching Google Cloud only through autobot.gcp.client.connect as the service account (GC-4). No API or MCP server is added to the NUC; calls go only NUC → GAMEON1 and NUC → Google.

Specify: (1) a tool registry src/autobot/agents/tools/registry.py, the twin of agents/registry.py, one BuiltTool per name with its code in its own module and an about for the editor; the app builds Seams.tools from it. (2) A top-level [[tools]] catalogue in config/autobot.toml (name, description, parameters in the existing Parameter shape, and per-tool settings), replacing [[agents.tools]]; an agent's tools lists names from it. core.tools_of reads the catalogue. (3) The "one skill, two doors" rule: a skill's code is written once behind a seam and may be exposed both as tools Mother calls and as a model = "none" keyword agent, so the common case stays in Tier 1. (4) The lists skill as the first instance: tools list_lists, create_list, add_item, remove_item, read_list; a ListStore protocol with a Cloud Storage implementation over storage.googleapis.com in one bucket named in [gcp] buckets, with the service account holding roles/storage.objectAdmin on that bucket only (GC-6), plus a fake for tests; a lists agent with routes list/lists; Mother's prompt and the workflow (name a list; existing → manage, new → create, ask when unsure); a rate control in the pattern of weather_api.RateControl (AG-6, GC-10). (5) Management: a Tools entry in the configuration board's 4 Agents panel (the Tool editor: catalogue, settings, which agents carry each, a "try" with typed arguments); the Agent editor shows tools as a choice; the Google Cloud screen's Cloud Storage step checks the bucket, the API and the role and shows the gcloud; nothing on the inference server console. (6) Evaluation: make server-eval gains a labelled tool-call set under server/eval/ (IS-26). (7) Constraints: no new audio path (CN-1, CN-2), tests on fakes with no network (AG-12), the NUC-only rules unchanged.

Under "Changes needed elsewhere" list: a new ADR, "The owner's documents may live in Cloud Storage; agent memory and state stay on the NUC" (ADR 0002, AG-11, AGENTS.md "What not to touch"); SCHEMA.md ([[tools]], agent tools, the ListStore object shape); needs.py (storage.googleapis.com, the bucket role); AGENTS.md and ARCH.md (the tool seam); the agents spec (AG-1 gains tools; AG-10 the choice); the configuration board spec (the Tools entry); IS-26 (the tool-call set). Under "Open Questions" record: GCS as source of truth vs a local file with GCS write-through; whether AdkModel.chat should be given tools so lists work through Mother's Gemini fallback; and MO-12's budget on a tool round.
