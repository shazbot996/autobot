---
run: schiele/0294
at: 2026-12-08T16:40:59.955Z
mode: create
agent: create
model: claude:claude-fable-5-1
target: docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md
template: create
prompt-sha: b028efe245c0
template-sha: e4ed5d31de6e
commit: c3668ca+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - docs/context/SCHEMA.md
  - docs/context/CONVENTIONS.md
  - docs/decisions/0002-gemini-adk-agents-with-local-state-ADR.md
  - src/autobot/agents/base.py
  - Makefile
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/context/ARCH.md
  - docs/context/GLOSSARY.md
  - .gitignore
  - docs/specs/active/autobot-wake-word-training-studio-SPEC.md
outcome: success
usage:
  input: 396684
  output: 17874
  peak: 128251
  window: 1000000
cost: 0
---

Create docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md:
"The kitchen store: household, recipes, pantry and the week, on the NUC". It is the
first of three kitchen specs and the first agent state autobot keeps (AG-11, ADR 0002,
base.py's "state lives on the NUC beside the agent's definition"). It builds no page and
no tool: it is the domain and its store, in a package src/autobot/kitchen/ that does no
drawing, no network and no model. Rules KS-1 onward, each with its reason.

Specify: (1) The store: a JSON document store under data/kitchen/ (git-ignored like
data/voice/, never leaves the NUC, TS-5), one file per collection (household, people,
ingredients, recipes, pantry, weeks/<start-date>.json), each with a version; every
write atomic (temp file + rename) and one line appended to journal.jsonl with at,
source (voice|web|display|agent|import), person, device, the operation and what it
replaced. A KitchenStore protocol with the file implementation and an in-memory fake
for tests. The daemon is the only writer; the terminal user interface never touches it.
(2) The domain model, adapted from the draft: Household (name, timezone, week start
day, produce_source note); Person (display_name, restrictions as hard tags,
dislikes and likes as soft tags, presence rules: away_range, recurring alternate
weeks / anchor date, default_home), tied to [[devices]] person by name; Ingredient
(canonical_name, aliases, category, is_produce); Recipe (name, cuisine_tags, effort
quick|normal|project, servings_base, ingredients with qty/unit/optional, steps with
optional timer_seconds, trigger_tags, source family|experiment, ratings); PantryItem
(ingredient, tracking level|count, target, observations full|3/4|half|1/4|low|out
with at, source, person); Week (start_date, goals: cuisines_yes/no, chips,
effort_by_day, notes; attendance overrides; seven PlanSlots of kind
cook|leftovers|eat_out|not_home with recipe, servings, rationale, locked; extra_items;
status draft|accepted). Drop fulfillment, oauth_ref and product_mapping: Kroger is a
later spec. (3) The derived views, computed and never stored: attendance(week, date);
shopping_list(week) = plan ingredients scaled by servings − pantry on hand + pantry
below target + extra_items, split into a delivery list and a produce list;
pantry_status(item) = last observation and its age. (4) The domain operations as one
Python API, the only way anything changes the store, each refusing with one line:
set_slot refuses a locked slot and any recipe whose trigger_tags meet an attendee's
restrictions that night; dislikes apply only to attendees and are reported in the
rationale; add_experiment_recipe passes the same check; ingredient aliases resolve to
one canonical ingredient with a confidence, and a low confidence is returned, not
guessed; an observation of low or out puts the item on the next list; a week is
accepted by freezing it; undo(session) reverts the newest journal line of that session.
(5) A command-line entry python -m autobot.kitchen with import (a hand-written JSON
seed of people, presence, restrictions, 10–15 recipes and pantry targets), export and
status, with make kitchen-import, kitchen-export and kitchen-status in the bare make
summary. (6) Tests on the fake and on a temporary directory with the committed seed
fixture, no disk outside tmp, no network (AG-12).

Under "Changes needed elsewhere" list: SCHEMA.md (the kitchen collections, the journal
line, and the first answer to its open "agent memory" shape); ARCH.md (the local
store gains data/kitchen/ and the kitchen seam); CONVENTIONS.md "Layout" (data/kitchen/
beside data/voice/); AGENTS.md (the make targets, and that agents never commit or copy
data/kitchen/); GLOSSARY.md (household, person, pantry observation, week, slot);
the tools spec (its ListStore chose Cloud Storage; record that the kitchen store is
local and that the lists skill may adopt the same store before its ADR is written).
Under "Open Questions" record: whether the lists skill's shopping list and the week's
extra_items are one thing; whether a second writer (the lists skill, a future TUI
screen) needs a lock beyond atomic rename; and whether the reflux trigger tag list is
curated in the seed or in the web app.
