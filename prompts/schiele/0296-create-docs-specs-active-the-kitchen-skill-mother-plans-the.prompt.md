---
run: schiele/0296
at: 2026-12-08T16:56:20.092Z
mode: create
agent: create
model: claude:claude-fable-5-1
target: docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
template: create
prompt-sha: 9452aa81f492
template-sha: e4ed5d31de6e
commit: c5fcc99+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
  - docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - config/autobot.toml
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
outcome: success
usage:
  input: 333752
  output: 19018
  peak: 118990
  window: 1000000
cost: 0
---

Create docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md:
"The kitchen skill: Mother plans the week and keeps the pantry". Second of three
kitchen specs; it depends on the kitchen store spec (KS-*) and on the tools spec's
registry and catalogue (TK-1 to TK-6), which must be built first. It settles that no
hosted planning model is added: Mother's own chain, local then gemini (IS-18), is the
planner, and the code makes planning tractable for an 8B model by computing the
candidates so the model chooses and explains. Rules KA-1 onward, each with its reason.

Specify: (1) The kitchen skill as one skill with two doors (TK-5), both calling
autobot.kitchen in-process in the daemon; no HTTP between Mother and the store
(TK-2). (2) The tools, in the [[tools]] catalogue (TK-4), run by Core._run_tools:
get_week_context (goals, attendance, plan, attendees' restrictions and preferences,
pantry status, recent ratings, sized to fit [server] llm_context), search_recipes,
propose_alternatives(date, n) (computed by code: filtered by restrictions, cuisine,
effort, ratings; returns candidates, writes nothing), set_slot, swap_slots,
add_experiment_recipe, add_extra_item, set_pantry_level, pantry_query, explain_plan.
Every write goes through the domain operations of KS, so a restriction violation is
refused by code with a reason Mother can act on; the prompt is never the only guard.
Results are short text or small JSON (TK-6). (3) The keyword door: a model = "none"
agent named kitchen with [[routes]] commands dinner, pantry and kitchen, with
examples for cascade tier 2, understanding a small fixed set of forms: "what's for
dinner", "we're out of X", "we're low on X", "halfway through X", "how much X do we
have", "what are we low on", "add X to the list", "we're eating out <day>",
"undo that". It answers as reflex (MO-7) with the two parts of AG-4, works while
GAMEON1 is away (IS-4), and passes nothing it cannot parse to Mother. (4) Mother's
prompt fragment and workflow, edited in the Agent editor (AG-10, TK-13): plan from
the family library first, mark anything new as an experiment, never touch a locked
slot, give a one-line rationale per slot, ask when an ingredient resolves with low
confidence ("garlic powder or garlic salt?"), and answer pantry queries with the
observation's age. The "plan my week" flow: get_week_context, then one
propose_alternatives per open slot, then set_slot each, then explain_plan. (5)
Confirmation and undo: every write by voice is confirmed aloud in one short line
("Garlic powder, half.") and tagged source voice with the session's person and device
(DK-10); undo is one step per session through KS's journal; a low-confidence item
resolution asks once in autobot's voice (AG-13, [words] yes/no) and otherwise drops
the write and says so. (6) What Mother shows: the week as a table content item and
tonight's dinner as text (DK-30), so the face's detail panel and the deck's projection
both draw it. (7) Evaluation: the kitchen tools join the labelled tool-call set of
make server-eval (TK-16, IS-26) with cases for every form above and for a planning
turn. (8) Constraints: text only, no audio path (CN-1, CN-2); tests on the fake
KitchenStore and the fakes of tests/agents/agent_fakes.py, no model, no network.

Under "Changes needed elsewhere" list: config/autobot.toml (the kitchen agent, its
routes, the kitchen tools in [[tools]], Mother's tools list and prompt); the tools
spec (its "in the face's process" now reads "in the daemon", DK-3); the agents spec
(the kitchen agent on the tree, AG-2); the Mother spec (her kitchen workflow as a
named structure under MO-27); SCHEMA.md; AGENTS.md (the agent list). Under "Open
Questions" record: whether qwen3:8b plans a full week acceptably with the
candidate-first design or whether planning turns should prefer gemini; the budget of
a planning turn against MO-12; and whether ratings should be asked by voice after
dinner or left to the display.
