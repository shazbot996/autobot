---
run: schiele/0292
at: 2026-12-08T16:30:10.036Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: a2d4ff733dd1
template-sha: 44af0dfef32e
commit: f405f5d+
attachments: []
read:
  - AGENTS.md
  - docs/context/ARCH.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - src/autobot/agents/core.py
  - config/autobot.toml
  - src/autobot/daemon/web.py
  - docs/decisions/0002-gemini-adk-agents-with-local-state-ADR.md
  - src/autobot/agents/base.py
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
  - docs/context/SCHEMA.md
  - src/autobot/daemon/service.py
  - docs/context/CONVENTIONS.md
outcome: success
usage:
  input: 570116
  output: 16441
  peak: 137023
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 26
  sandbox: false
---

## The short version

The other agent's spec is good product thinking and wrong about the plumbing in three places that matter, because it couldn't see the repo:

1. **The "backend service" already exists.** The daemon (`python -m autobot.daemon`, `src/autobot/daemon/`) is a headless HTTPS server on the NUC at `https://branch.local:8443`, standard library only, serving static pages and a WebSocket, gating every connection by the `[[devices]]` MAC list (DK-3, DK-4, DK-8). The Pixel Tablet is one `[[devices]]` entry. "Device token with read + feedback scope" is already solved by the MAC gate; "magic link vs Google sign-in" is answered by DK-12: there is no auth, and the `person` on the `[[devices]]` entry is who's acting (DK-10). The one thing the daemon can't do today is **accept a write**: `web.py` answers every non-GET with `405` because "the deck changes nothing" (DK-12). The kitchen needs a narrow amendment to that rule.

2. **The "shared tool layer" is already specified, not built.** `tools-and-skills-...-SPEC.md` (TK-1 to TK-17) defines the tool registry, the `[[tools]]` catalogue, and "one skill, two doors" (TK-5): a skill's code written once, exposed both as tools Mother calls and as a `model = "none"` keyword agent so the common case stays in Tier 1 and works with `GAMEON1` down. `Core._run_tools` and `Seams.tools` exist in `core.py`; `src/autobot/agents/tools/` does not. That spec is the kitchen's foundation and it has no plan yet. Note also that spec picked **Cloud Storage** for the lists skill; your "no cloud layer" wish for the kitchen pulls the other way, and the ADR it depends on is unwritten, so now is the cheap time to decide.

3. **"Hosted frontier model for planning" is unnecessary.** Mother's chain is already `model = "local"`, `fallback = ["gemini", ...]` (IS-18). Planning quality on `qwen3:8b` is a real risk, but the fix is structural, not a cloud model: make the code compute the candidates (`propose_alternatives` filters the library by restrictions, cuisine, effort, ratings) and have the model **choose and explain**, with every `set_slot` validated server-side. Gemini stays her fallback for free.

Also: Kroger needs the *owner's* OAuth consent, which cuts across GC-4 (autobot touches clouds only as its own service account). That's a decision, not a build step. Keep it out of these specs.

## Storage recommendation

A **local JSON document store under `data/kitchen/`**, owned by the daemon, which is the only writer. Not a database.

- One file per collection: `household.json`, `people.json`, `ingredients.json`, `recipes.json`, `pantry.json`, `weeks/<start-date>.json`. Each file carries a `version` integer.
- Every write is atomic (write a temp file, `rename`) and appends one line to `journal.jsonl`: `at`, `source` (`voice` | `web` | `display` | `agent` | `import`), `person`, `device`, the operation, and what it replaced. The journal is what gives you the audit trail, `source: voice` tagging, **one-step undo** (revert the last journal line of this session), and pantry level history for free (observations *are* journal-shaped).
- Derived views (attendance, shopping list, pantry status with age) are computed in code every time, never stored. Principle 1 and 3 of the spec fall out of this.
- Behind a `KitchenStore` protocol with a file implementation and an in-memory fake, the way `GoogleCloud` and the tools spec's `ListStore` are done, so every test runs with no disk and no network.
- `data/` is already git-ignored and "never leaves the NUC" (CONVENTIONS "Layout", TS-5). This is exactly ADR 0002's "agent state lives locally", and `base.py` already says "when an agent keeps state it lives on the NUC beside its definition" (AG-11). The kitchen is the first agent state; SCHEMA.md's open "agent memory" shape gets its first answer.
- SQLite (stdlib) is the fallback if queries ever outgrow "load the JSON, compute in Python". With ~15 recipes, 5 people and a week, they won't for a long time, and Mother needs a compact whole-context view anyway (8,192-token context, `[server] llm_context`), which a JSON tree gives directly.

A `python -m autobot.kitchen` with `import`, `export` and `status` (the `make kitchen-*` targets) lets you seed 10–15 recipes from a hand-written JSON file before any web page exists, and doubles as backup.

## Spec strategy: three specs, in this order

Each is testable on its own and matches your "service first, then Mother, then test" sequence. The tools spec needs to be built (at least TK-1 to TK-6) **before spec 2**; it's a prerequisite, not part of the kitchen.

| # | Spec | What it proves when done |
|---|---|---|
| **1** | *The kitchen store: household, recipes, pantry and the week, on the NUC* | A hand-entered week derives the right shopping list; a restriction violation is refused in code; import/export round-trips; no page, no model. |
| **2** | *The kitchen skill: Mother plans the week and keeps the pantry* | "Autobot, we're out of cumin" works at Tier 1 with the server off; "Mother, plan the week" fills seven slots through tools with no violation possible; every voice write confirms aloud and `undo` reverts it. |
| **3** | *The kitchen pages: the planner on a phone and the display on the Pixel Tablet* | Your spouse plans a week on her phone unaided; the tablet shows tonight, the week, recipe mode with timers and the lists, docked, for a week without a reload. |

**Kroger** is spec 4, later, after an ADR on acting as the owner. **Not** in this batch.

One ordering risk to accept: spec 2 lets Mother plan before there's a screen to review on. That's fine for your testing (the detail panel / projection shows `table` content, DK-30), and the TUI already shows her answers.

## The three prompts

### Prompt 1

```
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
```

### Prompt 2

```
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
```

### Prompt 3

```
Create docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md:
"The kitchen pages: the planner on a phone and the display on the Pixel Tablet".
Third of three kitchen specs; it depends on the kitchen store spec (KS-*) and the
kitchen skill spec (KA-*). It settles that the kitchen is served by the daemon on
the house LAN only (DK-2, DK-37), to approved devices (DK-8), with no login (DK-12)
and no public hostname, and that it is the first surface of the deck that writes.
Rules KW-1 onward, each with its reason.

Specify: (1) One mobile-first web application at /kitchen/ on the daemon's port,
standard library, static pages, no framework, no build step, nothing loaded from
outside, Content-Security-Policy default-src 'self' (DK-4, DK-22, IC-3), reachable
from the deck's page and listed as a pages entry of the kitchen agent so the
projection can frame it (DK-32). (2) The writes: a narrow amendment to DK-12: the
daemon accepts POST on /kitchen/api/* only, from an admitted device, with the Origin
check of DK-37, and such a request changes the kitchen store only, never
config/autobot.toml, never a device, never a setting; every other non-GET stays 405.
Each write carries source web or display and the device's person (DK-10). (3) The
kitchen API: GET endpoints returning the collections and the derived views with their
versions, POST endpoints that call the domain operations of KS and return their
one-line refusals; and GET /kitchen/events, a server-sent event stream of store
version changes so a page refetches; no second copy of the logic in JavaScript
(DK-29). (4) The planner, used on phones: one-time setup (household, people with
presence rules, restrictions and preferences, pantry targets, recipe add/edit/rate,
import of the seed); the four-screen "make my week" flow with big tap targets and no
drag-and-drop (who's home grid, cuisine tiles with three-tap cycling, chips and effort
per night remembered from last week, free text), then Make my week, which asks the
daemon to run the planning turn of KA through Mother and shows progress; the review
screen with seven day cards offering swap (three alternatives from
propose_alternatives), lock, change kind, and ask (free text to Mother); Accept week;
and the direct editor of the week for anyone who wants to skip the assistant. (5) The
display, for the Pixel Tablet in kiosk mode as an approved device: home (tonight's
card, who's eating, servings, the week strip, list counts), recipe mode (large type,
ingredients scaled, step by step, one-tap concurrent timers that run in the page and
sound through WebAudio, visible across views), lists (delivery and produce, produce
check-off), the after-dinner thumbs prompt that writes a Rating as source display,
auto-reconnect and survival of a reload; readable at two metres. (6) Kiosk
requirements on the owner: the tablet's hardware or static MAC approved on the Deck
screen (DK-8), the house certificate authority installed (DK-38), Fully Kiosk or app
pinning, screen kept on while docked; nothing in autobot installs any of it. (7)
Tests: DeckApp.handle driven as a pure function with the fake gate and the fake
KitchenStore for every route, every refusal and the Origin check; the pages'
JavaScript holds only what it draws; no browser, no port (DK-40).

Under "Changes needed elsewhere" list: the deck spec (DK-12 amended for the kitchen
writes; DK-4's routes gain /kitchen/; DK-32's pages gains the kitchen page); a new
ADR, "The kitchen: the first web application that writes, served inside the house",
beside the still-unwritten deck ADR that supersedes ADR 0006; BRIEF.md ("what it is
not" no longer excludes a web application for the household); INFRASTRUCTURE.md (the
Pixel Tablet as an approved device, kiosk setup); AGENTS.md (the kitchen pages, and
that agents never approve the tablet or install the certificate); SCHEMA.md (the
kitchen API's shapes and the SSE event). Under "Open Questions" record: whether
timers should later move to the daemon so a voice command can set one; whether the
display should show voice writes as a toast; and Kroger: acting as the owner through
Kroger OAuth cuts across GC-4 and needs its own ADR before a fulfilment spec is
written.
```

## Answers to the draft's §13, for when you refine

1. Week start day: a `household.json` field, not a constant; "make my week" is a phone action, so it's whenever you tap it.
2. Mother first; Gemini is already her fallback chain. No Claude API.
3. Neither: the MAC gate and `[[devices]] person` are the identity (DK-8, DK-10, DK-12).
4. A household tag list in the seed, editable in the planner; confirm with the doctor outside autobot.
5. Yes, via `make kitchen-import` of a hand-written seed, before any page exists.
6. There is no intent registry. Routing is `[[routes]]` keywords + `examples` for the semantic tier + Mother's fall-through (IS-17), and the tool registry is the tools spec's, unbuilt. The kitchen plugs into both; it introduces neither.
