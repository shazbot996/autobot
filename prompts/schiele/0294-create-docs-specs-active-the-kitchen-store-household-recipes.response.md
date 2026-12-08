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

---
type: spec
title: "The kitchen store: household, recipes, pantry and the week, on the NUC"
authority: prescriptive
status: active
describes:
  - src/autobot/kitchen/**
  - tests/kitchen/**
  - tests/fixtures/kitchen/**
provenance:
  - run: schiele/0293
    at: 2026-12-08T16:40:59.955Z
    mode: create
---

# The kitchen store: household, recipes, pantry and the week, on the NUC

The kitchen store is the first agent state autobot keeps: the household, its people and their presence, the recipe library, the pantry and the week's dinner plan, kept as JSON documents under `data/kitchen/` on the NUC and changed only through one Python API. It is the first of three kitchen specs, and it builds no page and no tool: it is the domain and its store, in one package, `src/autobot/kitchen/`, that does no drawing, opens no network connection and calls no model. The kitchen skill (Mother's tools and the keyword agent) and the kitchen pages (the planner on a phone, the display on the Pixel Tablet) are the two specs that follow, and both reach the kitchen only through the operations this spec defines. The store answers AG-11's "where state goes when an agent keeps one", ADR 0002's "agent state and memory are kept locally", and `base.py`'s "state lives on the NUC beside the agent's definition", and gives `SCHEMA.md`'s open "agent memory" shape its first answer. Rules KS-1 to KS-27 govern it. They build on AG-11, AG-12, DK-3, DK-9, DK-10, DK-12, TK-5, TS-5, TS-11, ADR 0002, and `CONVENTIONS.md` "Layout", "Testing" and "Control layers".

## Numbered rules, each with its reason

### The store

1. **KS-1. The kitchen store is a JSON document store under `data/kitchen/`, and it never leaves the NUC.**
   - It lives at `data/kitchen/` in the checkout, beside `data/voice/`. The whole of `data/` is git-ignored already, and nothing in autobot commits, copies, uploads or sends any file under `data/kitchen/`, or anything computed from one.
   - It is not a database. Each collection is one JSON file, read whole and written whole.
   - `AUTOBOT_KITCHEN_DIR` replaces `data/kitchen/` for a run that must not touch the owner's, as `AUTOBOT_VOICE_DIR` replaces `data/voice/`. The command line (KS-24) also takes `--dir`.

   Reason: ADR 0002 makes local persistence of agent state a core purpose of the NUC, and AG-11 names this layer as where it goes. The household's medical restrictions, who is away when, and what is in the cupboards are the house's own affairs, to which TS-5's reasoning applies as it does to the owner's voice. A JSON tree is what Mother will need as one compact view anyway, and with a handful of people, fifteen recipes and one week there is nothing a database would do that loading a file and computing in Python does not.

2. **KS-2. One file per collection, each carrying a version.**

   | File | Holds |
   | --- | --- |
   | `household.json` | The one `Household` (KS-7). |
   | `people.json` | The `Person` list (KS-8). |
   | `ingredients.json` | The `Ingredient` list (KS-9). |
   | `recipes.json` | The `Recipe` list (KS-10). |
   | `pantry.json` | The `PantryItem` list (KS-11). |
   | `weeks/<start-date>.json` | One `Week` (KS-12) per week, named by its `start_date` as `YYYY-MM-DD`. |
   | `journal.jsonl` | The journal (KS-4). Not a collection: it is never rewritten. |

   Each collection file is one JSON object with two keys: `version`, a whole number that starts at 1 and rises by one on every write of that file, and `items` (or `item` for `household.json`), the documents. A write that was built from version N and finds the file at any other version refuses with one line instead of writing. A missing file reads as version 0 and empty. Reason: a version on each file is what lets a reader say which state it saw, lets a page refetch only what changed, and keeps two writes close together from one losing the other's change, in the pattern TK-9 chose for the lists with Cloud Storage's generation. One file per collection keeps a change to the pantry from rewriting the recipes.

3. **KS-3. Every write is atomic: a temporary file in the same directory, then a rename.** A collection is written in full to a temporary name beside it and moved into place with `os.replace`, as the listener's snapshot and the request hand-off already are. A reader never sees a half-written file, and a crash leaves either the old file or the new one. Reason: the daemon runs at boot with nobody watching, and a plan half-written at the moment the NUC lost power is worse than the plan from a minute before.

4. **KS-4. Every write appends one line to `journal.jsonl`.** The line is written after the collection's rename succeeds, as one JSON object, UTF-8, ending in a newline, with these fields:

   | Field | Meaning |
   | --- | --- |
   | `at` | When, ISO 8601 with seconds and the UTC offset, as the manifest's `recorded_at` is. |
   | `source` | Who asked: `voice`, `web`, `display`, `agent` or `import`. |
   | `person` | The person who asked, as the `[[devices]]` entry names them (DK-10); the household's owner for the room; empty for an `import`. |
   | `device` | The session the write was made in: `room`, or the device's MAC (DK-9); empty for an `import`. It is the session that `undo` (KS-23) names. |
   | `operation` | The operation's name and its arguments (KS-16). |
   | `collection` | The file the write changed, and the `version` it left it at. |
   | `replaced` | The document the write replaced, as it was before, or `null` when it made a new one. |

   The journal is append-only and never rewritten or truncated by any part of autobot. Reason: a journal is what gives the kitchen its audit trail, its `source: voice` tagging for the skill spec, the pantry's level history, and a one-step undo, all from one line per write, with nothing kept twice. What a write replaced is what makes the revert possible without a second copy of every collection.

5. **KS-5. `KitchenStore` is the seam: a protocol, a file implementation, and an in-memory fake.**
   - **The protocol**, `KitchenStore` in `src/autobot/kitchen/store.py`, has one read and one versioned write per collection of KS-2, a read of the weeks that exist, an append to the journal and a read of the journal's lines, newest last.
   - **The file implementation** keeps the files of KS-2 under the directory of KS-1, with the writes of KS-3 and KS-4.
   - **The fake**, in memory, in `tests/kitchen/kitchen_fakes.py`, keeps the same collections and the same journal and touches no disk. Every test of the domain and its operations runs on it or on a temporary directory (KS-26).
   - The operations of KS-16 are written against the protocol and never against a path.

   Reason: `GoogleCloud` and its fake in `tests/gcp/gcp_fakes.py`, and the `ListStore` of TK-9, are the shape every seam of autobot's has, and TK-5 asks that a skill's code sit behind a protocol with a real implementation and a fake. A test that can run with no disk is one that can run anywhere.

6. **KS-6. The daemon is the writer, and the terminal user interface never touches the store.**
   - The daemon (DK-3) is the process that holds the store open and makes every write the house asks for, from whichever door asks (the kitchen skill and the kitchen pages, in their own specs). It is the only long-running writer.
   - `python -m autobot.kitchen` (KS-24) writes only for `import`, as `source = "import"`, and refuses with one line while the daemon runs.
   - The terminal user interface neither reads nor writes `data/kitchen/`. It has no kitchen screen, and nothing of the kitchen is configuration: `config/autobot.toml` gains no kitchen table.

   Reason: one writer keeps the version check of KS-2 honest and the journal in order, and the daemon is where every session already runs (DK-3). The terminal user interface is autobot's configuration and training face (DK-1) and holds no store of its own (TS-10); the kitchen is use, not configuration, so it has no place there. Whether a second writer needs more than atomic rename is open (Open Questions).

### The domain model

7. **KS-7. `Household`.** One per store, in `household.json`:

   | Field | Meaning |
   | --- | --- |
   | `name` | The household's name. |
   | `timezone` | An IANA zone name, such as `America/Chicago`. Every "today" and "tonight" is computed in it. |
   | `week_start` | The day a planning week starts on: `mon` … `sun`. Every `Week.start_date` falls on it. |
   | `produce_source` | A free-text note on where produce is bought by hand. |
   | `owner` | The `display_name` of the person the room session speaks for (DK-10). |

   Reason: these are the draft's fields less its fulfilment block, which belongs to a later spec. The week's start day is a field, not a constant, because the outside draft left it open and the household should set it once. The timezone is stored because the NUC's clock is UTC-aware and attendance is a question about an evening in the house.

8. **KS-8. `Person`, tied to `[[devices]]` by name.**

   | Field | Meaning |
   | --- | --- |
   | `display_name` | The person's name. It stands once in `people.json`, and it is the `person` of their `[[devices]]` entries (DK-8), compared without regard to case. |
   | `restrictions` | Hard tags: medical triggers and allergies. A recipe whose `trigger_tags` meet one is never planned for a night they eat (KS-17). |
   | `dislikes`, `likes` | Soft tags. They bear on a night only when the person is eating that night, and never refuse anything (KS-18). |
   | `presence` | A list of presence rules, each of one kind: `away_range` with `from` and `until` dates, inclusive; `recurring` with `pattern = "alternate_weeks"` and an `anchor_date`, a week start on which the person is home; `default_home`, true or false. Each may carry a `note`. |

   Reason: "restrictions are hard; preferences are soft" is the draft's second principle, and the two kinds of tag are kept in two fields so that no code can confuse them. Tying a person to `[[devices]]` by name is what lets a write from a phone carry its person (DK-10) without a second list of people in the configuration file.

9. **KS-9. `Ingredient`.** `canonical_name` (stands once, compared without regard to case), `aliases` (other names it is called by: "granulated garlic" for "garlic powder"), `category` (one of `produce`, `protein`, `dairy`, `pantry`, `spice`, `frozen`, `bakery`, `other`), and `is_produce` (whether it goes on the produce list, KS-14). The draft's `product_mapping` is dropped. Reason: one canonical ingredient per thing is what makes a shopping list add up and a pantry query find the jar; the aliases are how a spoken name reaches it (KS-20). Product mapping is Kroger's concern and waits for its own spec and decision.

10. **KS-10. `Recipe`.**

    | Field | Meaning |
    | --- | --- |
    | `name` | Stands once in `recipes.json`, compared without regard to case. |
    | `cuisine_tags` | Tags such as `mexican`, `grill`, `soup`. |
    | `effort` | `quick`, `normal` or `project`. |
    | `servings_base` | The servings the ingredient quantities are written for. |
    | `ingredients` | A list of `ingredient` (a canonical name of KS-9), `qty`, `unit` and `optional`. |
    | `steps` | A list of `text` with an optional `timer_seconds`. |
    | `trigger_tags` | The tags checked against a person's `restrictions` (KS-17). Curated by hand in this spec (Open Questions). |
    | `source` | `family` or `experiment`. |
    | `ratings` | A list of `person` (optional), `week` (a `start_date`), `thumbs` (`up` or `down`) and `at`. |

    Reason: the draft's recipe, with its fulfilment-side fields dropped. `source` is what lets the skill plan "from the family library first" and mark anything new as an experiment, and `trigger_tags` on the recipe is where the restriction check reads, so a recipe without tags is one that has not been checked, not one that is safe.

11. **KS-11. `PantryItem` holds observations, not a level.** An item has `ingredient` (a canonical name), `tracking` (`level` or `count`), `target` (a level, or a count), and `observations`, a list newest last of `level` (one of `full`, `3/4`, `half`, `1/4`, `low`, `out` for `level` tracking; a whole number for `count`), `at`, `source` and `person` (the fields of the journal line, KS-4). No field says what is in the pantry now: `pantry_status` (KS-15) reads the newest observation. Reason: "store observations, not state" is the draft's third principle. The system reports the last thing it was told and how old that is, and never pretends to know more.

12. **KS-12. `Week`.**

    | Field | Meaning |
    | --- | --- |
    | `start_date` | A date on the household's `week_start` day. The file is `weeks/<start_date>.json`. |
    | `goals` | `cuisines_yes`, `cuisines_no` (tags), `chips` (free tags such as "no peas", "grill night", "use up chicken"), `effort_by_day` (`mon` … `sun` to an effort of KS-10), `notes` (free text). |
    | `overrides` | Attendance overrides: `person`, `date`, `home` true or false. |
    | `slots` | Exactly seven `PlanSlot`s, one per date of the week, each with `date`, `kind` (`cook`, `leftovers`, `eat_out`, `not_home`), `recipe` (a recipe name; required for `cook`, allowed for `leftovers`, absent otherwise), `servings`, `rationale` (short text) and `locked`. A new week's slots are all `cook` with no recipe, unlocked. |
    | `extra_items` | Explicit additions to the shopping list: `text`, optionally an `ingredient`, and `is_produce`. |
    | `status` | `draft` or `accepted` (KS-22). |

    Reason: the draft's week, with the plan as seven slots of one dinner each, since dinners are the only meal planned. A locked slot is the owner's pin, which no operation moves (KS-17).

### The derived views

13. **KS-13. Derived views are computed on every call and never stored.** `attendance`, `shopping_list` and `pantry_status` are functions of the collections, in `src/autobot/kitchen/views.py`. No collection carries a cached copy of one, and no operation writes one. Reason: "derive, don't maintain" is the draft's first principle. A stored list drifts from the plan that made it; a computed one cannot.

14. **KS-14. `attendance(week, date)` and `shopping_list(week)`.**
    - **`attendance(week, date)`** is the set of people eating on that date. For each person, the first of these that applies decides: an override in the week for that person and date; an `away_range` rule that covers the date (away); a `recurring` rule, under which the person is home in weeks whose start is an even number of weeks from `anchor_date` and away otherwise; a `default_home` rule; and, with no rule at all, home.
    - **`shopping_list(week)`** is: the ingredients of every `cook` slot's recipe, each quantity scaled by `servings / servings_base`, summed by canonical ingredient, **minus** what is on hand, **plus** every pantry item below target, **plus** the week's `extra_items`. An ingredient is on hand when it has a pantry item whose newest observation is neither `low` nor `out` and, for `count` tracking, not zero; an ingredient with no pantry item is never on hand. A pantry item is below target when its newest observation is below `target`, and `low` and `out` are below every target, so an observation of `low` or `out` puts the item on the next list (KS-21). An `optional` ingredient is left off. The list is split into the **delivery list** (ingredients with `is_produce` false, and extra items marked so) and the **produce list** (the rest), each sorted by category then name.

    Reason: the draft's definitions, made exact enough to test. The attendance order puts the explicit over the recurring over the default, which is what "tap to override a night" means. The pantry is tracked in coarse levels, so "on hand" is a yes or no, not a quantity subtracted; a recipe that needs cumin lists it unless the pantry says there is some.

15. **KS-15. `pantry_status(item)` is the newest observation and its age.** It returns the level (or count), when it was observed, who observed it and through which source, and the age of the observation in whole days, computed in the household's timezone; an item with no observation is reported as never tracked. Reason: every pantry answer must say how old it is ("about a quarter, as of October 12"), because the system only knows what it was told.

### The domain operations

16. **KS-16. One Python API is the only way anything changes the store.** `src/autobot/kitchen/operations.py` holds the operations below. Each takes a `KitchenStore`, the asker's `source`, `person` and `device` (KS-4), and its own arguments; each makes at most one write and one journal line, or refuses. Nothing else writes a collection: not a tool, not a page, not the command line, which calls `import_seed` of this module.

    | Operation | Does |
    | --- | --- |
    | `set_household`, `upsert_person`, `upsert_ingredient`, `upsert_recipe`, `upsert_pantry_item` | Write one document of the named collection, checked against KS-7 to KS-11. |
    | `get_or_create_week(start_date)` | The week, made new as KS-12 says when it does not exist; refuses a date not on `week_start`. |
    | `set_goals(week, goals)` | Writes the goals. |
    | `set_override(week, person, date, home)` | Writes one attendance override. |
    | `set_slot(week, date, kind, recipe, rationale, servings)` | Writes one slot (KS-17, KS-18). `servings` defaults to the attendance count. |
    | `swap_slots(week, date_a, date_b)` | Exchanges two slots' kind, recipe, servings and rationale; refuses when either is locked. |
    | `lock_slot(week, date, locked)` | Sets the pin. |
    | `add_experiment_recipe(recipe)` | Adds a recipe with `source = "experiment"` (KS-19). |
    | `resolve_ingredient(text)` | Reads only (KS-20). |
    | `observe_pantry(ingredient_text, level)` | Appends an observation (KS-21). |
    | `add_extra_item(week, text, is_produce)` | Adds an extra item. |
    | `add_rating(recipe, week, thumbs, person)` | Appends a rating. |
    | `accept_week(week)` | Freezes the week (KS-22). |
    | `undo(device)` | Reverts the newest journal line of that session (KS-23). |
    | `import_seed(seed)` | Writes every collection from a seed (KS-24). |

    Reason: "the agent edits through tools only" and "one tool layer, many surfaces" are the draft's fifth and seventh principles, and TK-5 puts the logic behind the doors, not in them. Putting every check in the operation means a confused model, a mistyped page or a misheard sentence all meet the same refusal.

17. **KS-17. `set_slot` refuses a locked slot and any recipe that meets an attendee's restrictions.** It refuses, with one line naming the slot, when the slot is `locked`. It refuses, with one line naming the recipe, the person and the tag, when the recipe's `trigger_tags` share any tag with the `restrictions` of any person in `attendance(week, date)`. It refuses a `cook` slot with no recipe, a recipe that does not exist, and a week that is `accepted` (KS-22). The check is in the code and is not a prompt's job. Reason: a restriction is medical, and the outside draft's "validation is enforced server-side, not by prompt" is the right line. A pin is the owner's; the agent may not move it.

18. **KS-18. Dislikes apply only to attendees and are reported in the rationale, never refused.** When the recipe's `cuisine_tags`, `trigger_tags` or ingredient names share a tag with the `dislikes` of a person in that night's attendance, `set_slot` writes the slot and appends to its `rationale` one clause naming the person and the dislike. A person not eating that night is not consulted. Reason: "preferences are soft" and "applied only when that person is eating that night" are the draft's own words. Writing the clash into the rationale is what lets the planner, and the skill after it, see and say why a night is what it is.

19. **KS-19. `add_experiment_recipe` passes the same check.** It is `upsert_recipe` with `source = "experiment"`, refusing a name that exists. The recipe is checked as `set_slot` checks one before it is planned: adding it is allowed, planning it on a night meets KS-17. A recipe with no `trigger_tags` is accepted and planned as any other; curating its tags is the household's task (Open Questions). Reason: "anything new is marked as an experiment" is the draft's fourth principle, and an experiment should be no easier to plan past a restriction than a family recipe.

20. **KS-20. Ingredient aliases resolve to one canonical ingredient with a confidence, and a low confidence is returned, not guessed.** `resolve_ingredient(text)` compares the text, lower-cased and with spaces collapsed, with every `canonical_name` and alias. An exact match has confidence 1.0. Otherwise the closest name by the standard library's `difflib` ratio is the candidate, with that ratio as its confidence. At or above 0.85 the operation returns the ingredient. Below it, it returns the three closest candidates and no ingredient, and an operation that was given text (`observe_pantry`, `add_extra_item` with an `ingredient`) refuses with one line naming them instead of writing. No ingredient is ever created by resolution. Reason: names arrive through speech-to-text (TK-8's reasoning), and "garlic powder" and "garlic salt" are one letter of edit apart. A guess written into the pantry is a wrong jar on the list for a week; a question asked once costs a sentence. The threshold is this spec's choice.

21. **KS-21. An observation of `low` or `out` puts the item on the next list.** `observe_pantry` resolves the ingredient (KS-20), makes the pantry item when the ingredient has none (with `tracking = "level"` and `target = "half"`), and appends the observation with `at`, `source` and `person`. Nothing more is written: the item appears on `shopping_list` because it is below target (KS-14). Reason: "low or out → added to the next shopping list automatically" is the draft's rule, and in a derived list it costs no write. Creating the item on first mention is the draft's lazy tracking; the default target is this spec's choice.

22. **KS-22. A week is accepted by freezing it.** `accept_week` sets `status = "accepted"`. An accepted week refuses `set_goals`, `set_override`, `set_slot`, `swap_slots` and `lock_slot` with one line saying it is accepted; `add_extra_item`, `add_rating`, `observe_pantry` and `undo` still apply, so the list can grow and the week can be rated. The only way back to `draft` is `undo` of the acceptance within its session (KS-23). Reason: "accept week freezes the draft" is the draft's flow, and the lists derived from a frozen plan are what the household shops from. Extra items and ratings happen after the plan is set, so they must not be frozen with it.

23. **KS-23. `undo(device)` reverts the newest journal line of that session.** It finds the newest line whose `device` is the session's (KS-4), not itself an `undo` and not already undone, and restores what that line's `replaced` holds (or removes the document the line made), as a new write at the current version, journaled as `operation = "undo"` naming the line it reverted. A session with nothing to undo is one line saying so. One step: an undo is never undone. Reason: the skill spec wants a one-step undo per speaker session, and DK-9 already keys a session by its device. The journal's `replaced` is the whole of what the revert needs.

### The command line

24. **KS-24. `python -m autobot.kitchen` has `import`, `export` and `status`.**
    - **`import <seed.json>`** reads a hand-written JSON seed: the household, the people with their presence rules and restrictions, the ingredients, 10 to 15 recipes with their trigger tags, and the pantry items with their targets, in the shapes of KS-7 to KS-11. It validates the whole seed and refuses it with one line naming the first fault before writing anything, then writes every collection through `import_seed`, as `source = "import"`, replacing what was there. It refuses while the daemon runs (KS-6).
    - **`export <directory>`** writes every collection file and the journal, as they are, into the directory named. It refuses a directory inside the repository that is not git-ignored.
    - **`status`** prints the version of each collection, how many documents each holds, the weeks that exist with their status, and the newest journal line. It writes nothing.
    - All three take `--dir` (default `data/kitchen/`, or `AUTOBOT_KITCHEN_DIR`). `import` and `export` on the default directory refuse off the NUC with the one-line message of the other NUC-only paths (TS-11); `status` reads anywhere.

    Reason: the seed is how the kitchen gets its first 10 to 15 family dinners before any page exists, which the draft's phase P0 asks for; the export is the household's own backup, made by hand; `AGENTS.md` makes a `make` target or a control module the way an agent without a terminal runs anything. The export refusal keeps a backup of the house's data from landing in a commit.

25. **KS-25. `make kitchen-import`, `make kitchen-export` and `make kitchen-status` are in the bare `make` summary.** `kitchen-import` takes `SEED=<path>`, `kitchen-export` takes `DIR=<path>`, and each runs the command of KS-24 with the `## ` comment the summary is built from. Reason: `CONVENTIONS.md` "Control layers" makes the `Makefile` the runtime control layer and the summary the one place to look.

### Tests and constraints

26. **KS-26. Tests run on the fake and on a temporary directory with the committed seed fixture, and touch no disk outside it.**
    - `tests/fixtures/kitchen/seed.json` is a committed seed of a **made-up household**: invented people, presence rules, restrictions and 10 to 15 recipes. The owner's own seed is never committed; it lives under `data/kitchen/` or wherever he keeps it.
    - The model's validation, the file store's versions, atomic writes and journal, every operation and every refusal of KS-16 to KS-23, the three views of KS-13 to KS-15, resolution's thresholds, and the command line's three subcommands are tested on the fake of KS-5 and on a temporary directory seeded from the fixture.
    - The clock is a fake, so ages and attendance are tested on fixed dates.
    - No test reads or writes `data/kitchen/`, opens a network connection, or asks a model (AG-12, `CONVENTIONS.md` "Testing").

    Reason: the store holds the house's affairs, and a test that touched it would be a test that could lose a week's plan. A fixture household that is invented can be committed and read by anyone.

27. **KS-27. The package does no drawing, no network and no model, and adds no audio path.** `src/autobot/kitchen/` imports nothing from `autobot.tui`, `autobot.daemon`, `autobot.agents`, `autobot.gcp` or `autobot.server`, opens no socket, and calls no language model. What it needs of the outside, the clock and the store, it is given. Nothing here sends or receives audio (`CN-1`, `CN-2`). Reason: the two specs that follow are the ones that put the kitchen behind Mother's tools and the daemon's pages; keeping the domain free of both is what lets it be tested whole with no fakes but a clock and a store, and what keeps the dependency pointing one way.

## Not in this spec

- **Tools, the keyword agent and Mother's prompt:** the kitchen skill spec, which depends on TK-1 to TK-6 being built.
- **Pages, the API and the display:** the kitchen pages spec.
- **Fulfilment:** no `fulfillment`, `oauth_ref` or `product_mapping`, no Kroger. Acting as the owner through a grocer's OAuth cuts across GC-4 and needs its own decision first.
- **Breakfast, lunch, nutrition and multi-household service:** the draft's own non-goals.
- **Authentication:** DK-12 stands; a person is the `[[devices]]` entry's `person`.

## Settled without asking

- **Derived (AG-11, ADR 0002, `base.py`).** The store is on the NUC, owned by autobot's own code, beside the agent definitions; nothing of it goes to Google Cloud or to `GAMEON1` (KS-1).
- **Derived (`CONVENTIONS.md` "Layout", TS-5).** `data/` is already git-ignored, so `data/kitchen/` is never committed and never leaves the NUC without a new ignore rule (KS-1).
- **Derived (DK-3, DK-1, TS-10).** The daemon is the long-running writer and the terminal user interface never touches the store, because the daemon is where sessions run and the interface is configuration, with no store of its own (KS-6).
- **Derived (DK-9, DK-10).** The journal's `device` is the session key (`room` or a MAC) and `person` is the `[[devices]]` entry's `person`; `undo` takes the device, since the session is keyed by it (KS-4, KS-23).
- **Derived (TS-11).** `import` and `export` on the default directory refuse off the NUC, as every path that touches the NUC's own state does (KS-24).
- **Derived (`CONVENTIONS.md` "Language and formatting").** Every refusal is one line from a named exception, and the command line prints it and exits non-zero.
- **Default.** `Household` gains `owner`, the display name the room session's empty `person` is read as, because DK-10 reads the room as the owner and the journal needs a name (KS-7).
- **Default.** The alias threshold is 0.85 on `difflib`'s ratio, and three candidates are returned below it (KS-20).
- **Default.** A pantry item made on first mention tracks by level with target `half` (KS-21).
- **Default.** An optional ingredient is left off the shopping list, and "on hand" means the newest observation is not `low`, `out` or zero (KS-14).
- **Default.** Attendance precedence is override, then `away_range`, then `recurring`, then `default_home`, then home (KS-14).
- **Default.** An accepted week still takes extra items, ratings and observations, and goes back to draft only by `undo` (KS-22).
- **Default.** The fake lives in `tests/kitchen/kitchen_fakes.py`, the pattern of `tests/gcp/gcp_fakes.py` and `tests/agents/agent_fakes.py` (KS-5).
- **Default.** The committed seed fixture is an invented household, so the owner's restrictions and presence are never in the repository (KS-26).
- **Default.** `AUTOBOT_KITCHEN_DIR`, after `AUTOBOT_VOICE_DIR`, points the store at a scratch directory (KS-1).

## Changes needed elsewhere

- **docs/context/SCHEMA.md.** Add the kitchen collections (`household.json`, `people.json`, `ingredients.json`, `recipes.json`, `pantry.json`, `weeks/<start-date>.json`, each with `version`) and their fields (KS-7 to KS-12), and the journal line (KS-4). Answer the open question on the storage form of agent memory with its first answer: JSON document files under `data/kitchen/`, written atomically and journalled, behind a `KitchenStore` protocol.
- **docs/context/ARCH.md.** The local store gains `data/kitchen/`, the kitchen store. Add the kitchen seam: `KitchenStore` and the operations of `src/autobot/kitchen/operations.py`, called from the daemon, with the kitchen skill and the kitchen pages as its callers once built.
- **docs/context/CONVENTIONS.md.** "Layout": `data/kitchen/`, the kitchen store, lives beside `data/voice/`, under the same git-ignore and the same "never leaves the NUC".
- **AGENTS.md.** Add `make kitchen-import`, `kitchen-export` and `kitchen-status`, the package `src/autobot/kitchen/`, and `AUTOBOT_KITCHEN_DIR`. Under "What not to touch": agents never commit, copy off the NUC or upload `data/kitchen/`, and never run `make kitchen-import` against the owner's directory with anything but his seed.
- **docs/context/GLOSSARY.md.** Add "household", "person", "pantry observation", "week" and "slot" as KS-7, KS-8, KS-11 and KS-12 use them, and widen "memory" to name the kitchen store as its first instance.
- **docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md.** TK-9 chose Cloud Storage for `ListStore`, under a decision not yet recorded. Record that the kitchen store is local, under this spec, and that the lists skill may adopt the same local store before that decision is written; its open question "Where the lists live" should cite this spec.
- **CHANGELOG.md.** Under Unreleased, record the kitchen store, the domain model, the derived views, the operations and the three `make` targets.

## Open Questions

- **Lists and extra items.** Are the lists skill's shopping list (TK-7) and the week's `extra_items` one thing, so that "add parchment paper to the list" and "add X to the shopping list" land in one place? Recommended: one thing, with the lists skill's "shopping" list reading and writing `extra_items` of the current week, because two lists called "shopping" would be the drift TK-4's reasoning warns of; decide it when the lists skill is built against a store.
- **A second writer.** When the lists skill or a future screen writes the store from outside the daemon, is the version check of KS-2 and the atomic rename of KS-3 enough, or is a lock file needed? Recommended: the version check alone, with every outside writer refused while the daemon runs as `import` is (KS-6), because one writer at a time needs no lock and a lock on the NUC would be one more thing to leave stale after a crash.
- **Where trigger tags are curated.** Is the reflux trigger tag list curated in the seed by hand, or edited in the web application once the kitchen pages exist? Recommended: in the seed first, with the planner editing it later, because the first recipes arrive through `make kitchen-import` before any page exists, and the list should be confirmed with the doctor outside autobot either way.
