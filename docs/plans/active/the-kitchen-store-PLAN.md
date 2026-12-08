---
parent: docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md
type: plan
title: The kitchen store
authority: prescriptive
status: active
describes:
  - src/autobot/kitchen/__init__.py
  - src/autobot/kitchen/__main__.py
  - src/autobot/kitchen/models.py
  - src/autobot/kitchen/store.py
  - src/autobot/kitchen/views.py
  - src/autobot/kitchen/operations.py
  - tests/kitchen/kitchen_fakes.py
  - tests/kitchen/test_kitchen_models.py
  - tests/kitchen/test_kitchen_store.py
  - tests/kitchen/test_kitchen_views.py
  - tests/kitchen/test_kitchen_operations.py
  - tests/kitchen/test_kitchen_undo.py
  - tests/kitchen/test_kitchen_cli.py
  - tests/kitchen/test_kitchen_boundaries.py
  - tests/fixtures/kitchen/seed.json
  - Makefile
provenance:
  - run: schiele/0303
    at: 2026-12-08T17:40:06.863Z
    mode: create
  - run: schiele/0304
    at: 2026-12-08T17:42:50.763Z
    mode: revise
  - run: schiele/0305
    at: 2026-12-08T17:47:43.149Z
    mode: revise
  - run: schiele/0313
    at: 2026-12-08T18:07:49.011Z
    mode: revise
  - written: schiele/build-the-kitchen-store-plan
    at: 2026-12-08T18:23:22Z
    mode: apply
steps:
  total: 8
  completed: [1, 2, 3, 4, 5, 6, 7, 8]
  status:
    1: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    2: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    3: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    4: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    5: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    6: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    7: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
    8: { state: "completed", written: "schiele/build-the-kitchen-store-plan", at: "2026-12-08T18:23:22Z" }
---

# The Kitchen Store — Implementation Plan

Implements the The kitchen store: household, recipes, pantry and the week, on the NUC spec (`docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md`).

This is an initial plan. `src/autobot/kitchen/`, `tests/kitchen/` and `tests/fixtures/kitchen/` do not exist, and the `Makefile` has no `kitchen-*` target. Three things are already in place: `.gitignore` ignores the whole of `data/`, the terminal user interface has no kitchen screen, and `config/autobot.toml` has no kitchen table. The work goes in dependency order: the model, the store, the views, the operations, the seed, the command line, the `make` targets, and the boundary tests.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| KS-1 Store under `data/kitchen/`, never leaves the NUC | `data/` is git-ignored. There is no kitchen directory and no `AUTOBOT_KITCHEN_DIR` | `kitchen_dir()` resolves `--dir`, then `AUTOBOT_KITCHEN_DIR`, then `data/kitchen/` (steps 2 and 6) |
| KS-2 One versioned file per collection | Nothing | `FileKitchenStore` writes `{version, items}` (`{version, item}` for household and weeks) and refuses a stale write (step 2) |
| KS-3 Atomic writes | Nothing | Write to a temporary file in the same directory, then `os.replace` (step 2) |
| KS-4 Journal line per write | Nothing | `JournalLine` and `append_journal` write to `journal.jsonl`, append-only (steps 1 and 2) |
| KS-5 `KitchenStore` protocol, file implementation, fake | Nothing | Protocol and file store in `store.py`, plus the fake `InMemoryKitchenStore` in `tests/kitchen/kitchen_fakes.py` (step 2) |
| KS-6 Daemon is the writer; the TUI never touches the store | The TUI has no kitchen screen and the configuration has no kitchen table | TUI and configuration: Implemented (no change). New: the command line writes only through `import`, and refuses while the daemon runs (step 6) |
| KS-7 `Household` | Nothing | Dataclass with validation (step 1) |
| KS-8 `Person` | Nothing | Dataclass with presence rules and validation (step 1) |
| KS-9 `Ingredient` | Nothing | Dataclass with the nine categories (step 1) |
| KS-10 `Recipe` | Nothing | Dataclass with ingredients, steps and ratings (step 1) |
| KS-11 `PantryItem` holds observations | Nothing | Dataclass with an observations list and no current-level field (step 1) |
| KS-12 `Week` | Nothing | Dataclass with exactly seven slots and `extra_items` that carry a `category` (step 1) |
| KS-13 Views computed, never stored | Nothing | `views.py` holds pure functions only (step 3) |
| KS-14 `attendance`, `shopping_list`, one list | Nothing | Implemented in `views.py` (step 3) |
| KS-15 `pantry_status` | Nothing | Implemented in `views.py`, with the age in the household's timezone (step 3) |
| KS-16 One operations API | Nothing | `operations.py` with every listed operation (step 4) |
| KS-17 `set_slot` refusals | Nothing | Refuses a locked slot, a restriction clash, a missing recipe and an accepted week (step 4) |
| KS-18 Dislikes go into the rationale | Nothing | A clause is appended to the rationale (step 4) |
| KS-19 `add_experiment_recipe` | Nothing | `upsert_recipe` with `source = "experiment"`, refusing a name that exists (step 4) |
| KS-20 Resolution with a confidence | Nothing | `resolve_ingredient` uses `difflib` with a 0.85 threshold and returns three candidates below it (step 4) |
| KS-21 `low` or `out` puts the item on the list | Nothing | `observe_pantry` creates the item lazily with a `half` target (step 4) |
| KS-22 Accepting freezes the week | Nothing | `accept_week` re-checks every slot against current attendance, and frozen-week refusals in the five planning operations (step 4) |
| KS-23 One-step undo per session | Nothing | `undo(device)` replays the journal's `replaced` (step 4) |
| KS-24 `python -m autobot.kitchen` import, export, status | Nothing | `__main__.py` with `--dir`, the NUC check, the daemon check and the git-ignore check (steps 5 and 6) |
| KS-25 `make kitchen-*` targets | The `Makefile` has no kitchen target | Three targets, each with a `## ` comment (step 7) |
| KS-26 Tests on the fake and a temporary directory | Nothing | A committed invented-household seed, a fake clock, and tests that never use `data/kitchen/` (steps 1 to 8) |
| KS-27 No drawing, network, model or audio | Nothing | An import-boundary test over `src/autobot/kitchen/` (step 8) |

## 1. The domain model

**Files:** new `src/autobot/kitchen/__init__.py`, `src/autobot/kitchen/models.py`, `tests/kitchen/test_kitchen_models.py`.

- Frozen dataclasses for `Household`, `Person` and `PresenceRule`, `Ingredient`, `Recipe` (with `RecipeIngredient`, `Step` and `Rating`), `PantryItem` and `Observation`, and `Week` (with `Goals`, `Override`, `PlanSlot` and `ExtraItem`). The fields are exactly those of KS-7 to KS-12.
- Each class has `from_json(obj)` and `to_json()`. `from_json` validates and raises `KitchenError` with a one-line message naming the first fault. It checks:
  - every enumeration: `week_start`, `category`, `effort`, `source`, `kind`, `status`, the levels and the thumbs;
  - the IANA timezone, through `zoneinfo`;
  - that a week has exactly seven slots on consecutive dates starting at `start_date`;
  - that `recipe` is present for `cook` and absent for `eat_out` and `not_home`;
  - that an extra item's `category` defaults to `other`.
- `JournalLine` dataclass with the fields of KS-4 (see choice 2).
- `Asker` dataclass (`source`, `person`, `device`) and the `Clock` type, a callable returning an aware `datetime`.
- `name_key(text)`, the case-insensitive key used for the uniqueness rules of KS-8, KS-9 and KS-10.

**Done when:** `pytest tests/kitchen/test_kitchen_models.py` passes. The tests round-trip every shape, and each check above refuses with its one line: a bad timezone, a six-slot week, a `cook` slot without a recipe, an unknown category, and a `household` category accepted.

## 2. The store, its fake, and the journal

**Files:** new `src/autobot/kitchen/store.py`, `tests/kitchen/kitchen_fakes.py`, `tests/kitchen/test_kitchen_store.py`.

- `KitchenStore` protocol. For each collection of KS-2 it has `read_<collection>() -> (version, documents)` and `write_<collection>(documents, expected_version) -> new_version`. Weeks are read and written per `start_date`. It also has `list_weeks()`, `append_journal(line)` and `read_journal()` (newest last).
- `VersionConflict(KitchenError)`: a write whose `expected_version` differs from the file's version refuses with one line naming the file and both versions. A missing file reads as version 0 and empty.
- `FileKitchenStore(directory)` writes each file to a temporary file in the same directory (`tempfile.NamedTemporaryFile(dir=..., delete=False)`), flushes and fsyncs it, then calls `os.replace`. Week files go under `weeks/`. `append_journal` opens `journal.jsonl` in append mode and writes one UTF-8 line ending in a newline. Nothing in the store truncates or rewrites the journal.
- `kitchen_dir(override)` returns `override`, else `AUTOBOT_KITCHEN_DIR`, else `<repo root>/data/kitchen` through `autobot.config.repo_root`.
- `FakeClock` (settable time) and `InMemoryKitchenStore` go in `kitchen_fakes.py`. The fake has the same versions, the same conflicts and the same journal, and touches no disk.

**Done when:** `pytest tests/kitchen/test_kitchen_store.py` passes against both implementations, parametrised. The tests show:
- a missing file reads as version 0;
- each write raises the version by one;
- a stale write refuses and leaves the file unchanged;
- a write whose rename is made to fail (monkeypatched `os.replace`) leaves the old file intact and adds no journal line;
- the journal only grows;
- no temporary file is left behind.

## 3. The derived views

**Files:** new `src/autobot/kitchen/views.py`, `tests/kitchen/test_kitchen_views.py`.

- `Kitchen` is a read-only snapshot of the collections, loaded from a `KitchenStore` by `load_kitchen(store)`. The views take it, and never take the store or a path.
- `attendance(kitchen, week, date) -> set[str]` follows the order of KS-14:
  1. an override for that person and date;
  2. an `away_range` that covers the date;
  3. a `recurring` rule, under which the person is home when `(week.start_date - anchor_date).days // 7` is even;
  4. a `default_home` rule;
  5. otherwise, home.
- `shopping_list(kitchen, week) -> ShoppingList` with `delivery` and `produce` lists.
  - Required ingredients are scaled by `servings / servings_base`, summed by canonical ingredient and unit, and optional ingredients are left off.
  - What is on hand is removed. The rule for "on hand" is KS-14's.
  - Every pantry item below target is added, using the level order `full > 3/4 > half > 1/4 > low > out`. `low` and `out` are below every target.
  - The extra items are added.
  - Each list is sorted by category, then by name.
- `pantry_status(kitchen, item, now) -> PantryStatus` gives the level or count, `at`, `person`, `source` and `age_days`. `age_days` is the difference in calendar days, both dates taken in the household's timezone. With no observation, the status is "never tracked".
- No view writes anything.

**Done when:** `pytest tests/kitchen/test_kitchen_views.py` passes on fixed `FakeClock` dates. It covers each attendance precedence case and alternate weeks on both parities. For the shopping list it covers:
- scaling and summing across two recipes;
- cumin dropped when the pantry says `half`, and listed when it says `low`;
- a pantry item at `1/4` against a `half` target listed even when no recipe needs it;
- an extra item with category `household` in the delivery list;
- produce split out.

For `pantry_status` it covers an age crossing midnight in `America/Chicago` that differs from the UTC answer, and "never tracked".

## 4. The operations

**Files:** new `src/autobot/kitchen/operations.py`, `tests/kitchen/test_kitchen_operations.py`, `tests/kitchen/test_kitchen_undo.py`.

- Every operation has the signature `(store, asker, clock, ...)`. Each loads what it needs, checks it, and either raises `KitchenRefused(KitchenError)` with one line, or makes exactly one `write_*` and then one `append_journal`, using the version the write returned. They are written against `KitchenStore` only.
- `set_household` and the four `upsert_*` operations validate through step 1. They also check cross-references: a recipe's ingredients and a pantry item's ingredient must exist, and the household's `owner` must be a person.
- `get_or_create_week` refuses a date that is not on `week_start`. A new week is written with seven unlocked `cook` slots, no recipes, and status `draft`.
- `set_slot`:
  - refuses an accepted week, a locked slot, `cook` with no recipe, and an unknown recipe;
  - refuses a recipe whose `trigger_tags` meet the restrictions of someone in `attendance`, naming the recipe, the person and the tag;
  - appends one clause per dislike clash of an attendee to the rationale. The clash is checked against `cuisine_tags`, `trigger_tags` and ingredient names;
  - defaults `servings` to `len(attendance)`.
- `swap_slots` refuses an accepted week and a locked slot, and runs the KS-17 restriction check for each recipe on its new date.
- `set_goals` and `lock_slot` refuse an accepted week (KS-22).
- `set_override` refuses an accepted week. It also refuses an override that would seat a person at a planned dinner whose recipe's `trigger_tags` meet that person's restrictions, with one line naming the slot's date, its recipe, the person and the tag.
- `add_experiment_recipe` is `upsert_recipe` with `source = "experiment"`, and refuses a name that already exists.
- `resolve_ingredient`:
  - normalises the text by lower-casing it and collapsing spaces;
  - returns an exact match on a name or alias with confidence 1.0;
  - otherwise takes the best `difflib.SequenceMatcher` ratio, and returns the ingredient when that ratio is at least 0.85;
  - below 0.85, returns the three best candidates and no ingredient;
  - never creates an ingredient.
- `observe_pantry` resolves the ingredient or refuses naming the candidates. It creates a missing pantry item with `level` tracking and a `half` target, then appends the observation, stamped with `clock()`, `asker.source` and `asker.person`.
- `add_extra_item(week, text, is_produce, ingredient=None, category=None)`:
  - when `ingredient` is given, resolves it with KS-20's refusal, and the category and `is_produce` default to the ingredient's;
  - the category otherwise defaults to `other`.

  It applies to an accepted week.
- `add_rating` appends a rating to the recipe and applies to an accepted week.
- `accept_week` re-checks all seven slots against current attendance before it sets anything. A presence edit, or an edit to a recipe's `trigger_tags`, can seat a person at a planned dinner that meets their restrictions without passing through `set_slot` or `set_override`. On any clash it refuses with one line naming the slot's date, its recipe, the person and the tag, and writes nothing. Otherwise it sets `status = "accepted"`.
- `undo(device)` finds the newest journal line that matches all of these:
  - its `device` is the session's;
  - its operation is not `undo`;
  - no `undo` line names it.

  It then restores `replaced` by the line's key, or removes the document the line made, as a new write at the current version, journalled as `{"name": "undo", "args": {"line": n}}`. With nothing to undo it raises one line. Undoing `accept_week` brings the week back to `draft`.

**Done when:** `pytest tests/kitchen/test_kitchen_operations.py tests/kitchen/test_kitchen_undo.py` passes on the fake. The tests show each refusal of KS-17 to KS-22 with its one line and no write. They also show:
- a dislike clause present only when the person eats that night;
- "garlic powdr" resolving at or above 0.85, while "garlic s" returns candidates and `observe_pantry` refuses;
- `observe_pantry(..., "low")` putting the item on `shopping_list`;
- extra items and ratings accepted on an accepted week;
- `set_override` refusing, with one line and no write, an override that seats a person with the `reflux` restriction at a night whose planned recipe is tagged `reflux`, and accepting the same override on a night with another recipe;
- `accept_week` refusing, with one line and no write, a draft week whose attendance was changed by a presence edit, or whose recipe gained a `trigger_tags` entry, after the slot was planned, and accepting it once the clash is gone;
- `undo` reverting only the asking session's newest write, never undoing an `undo`, and saying so when there is nothing left;
- each successful operation adding exactly one journal line.

## 5. The seed and `import_seed`

**Files:** new `tests/fixtures/kitchen/seed.json`; modified `src/autobot/kitchen/operations.py`, `tests/kitchen/test_kitchen_operations.py`.

- The seed is one JSON object with `household`, `people`, `ingredients`, `recipes` and `pantry`.
- `parse_seed(obj)` validates the whole seed, including uniqueness and cross-references, and raises a one-line message naming the first fault before anything is written.
- `import_seed(store, asker, clock, seed)` writes the five collections, each against the version it read at the start. Each write gets its own journal line with `source = "import"`, empty `person` and `device`, and `replaced` set to the collection's previous contents. Weeks are left untouched.
- The committed fixture is an invented household with three people. It has these rules and these features:
  - one `away_range` presence rule;
  - one `recurring` rule;
  - one `default_home` rule;
  - one restriction, the tag `reflux`;
  - dislikes;
  - about 20 ingredients, with aliases, and at least one ingredient in each of `produce` and `household`;
  - 12 recipes, some tagged `reflux`;
  - several pantry items with targets.

**Done when:** importing the fixture into a fresh fake gives version 1 for each of the five collections and five journal lines. A seed with a recipe that names an unknown ingredient refuses with one line naming it, and nothing is written.

## 6. The command line

**Files:** new `src/autobot/kitchen/__main__.py`, `tests/kitchen/test_kitchen_cli.py`.

- `python -m autobot.kitchen {import <seed>, export <directory>, status} [--dir DIR]`. A failure is one line on stderr and exit status 1.
- `import` and `export` refuse off the NUC when the resolved directory is the default `data/kitchen/`. They compare the hostname with `[host] nuc_hostname` from `autobot.config` and use the wording `kitchen <subcommand> runs on the NUC only; this host is <hostname>`.
- `import` refuses while the daemon runs (choice 3), then calls `import_seed` on a `FileKitchenStore`.
- `export` refuses a directory inside the repository unless `git check-ignore -q` says it is ignored. Otherwise it copies the collection files, `weeks/` and `journal.jsonl` byte for byte.
- `status` prints, for each collection, its version and document count, then the weeks with their status and the newest journal line. It writes nothing.
- The NUC check, the daemon check and the git check are injectable, so the tests run with no hostname, process or git dependency.

**Done when:** `pytest tests/kitchen/test_kitchen_cli.py` passes on a `tmp_path`:
- `import` of the fixture followed by `status` prints version 1 for five collections;
- `import` with the daemon check returning true refuses and writes nothing;
- `import` on the default directory, with a host that is not the NUC, refuses with the one line;
- `export` to `tmp_path/out` copies every file;
- `export` to a path inside the repository that is not git-ignored refuses.

## 7. The `make` targets

**Files:** modified `Makefile`.

- `kitchen-import` runs `python -m autobot.kitchen import $(SEED)` and stops with a one-line usage message when `SEED` is empty.
- `kitchen-export` runs `export $(DIR)`, with the same usage guard for `DIR`.
- `kitchen-status` runs `status`.
- Each target has its own `# ---` block, depends on `venv-check`, and has a `## ` comment on its rule line.

**Done when:** a bare `make` lists `kitchen-import`, `kitchen-export` and `kitchen-status`, and `make kitchen-status` with `AUTOBOT_KITCHEN_DIR` pointing at an empty temporary directory prints version 0 for every collection.

## 8. Boundary tests and the three checks

**Files:** new `tests/kitchen/test_kitchen_boundaries.py`.

- The test walks the AST of every module under `src/autobot/kitchen/`. It fails on any import of `autobot.tui`, `autobot.daemon`, `autobot.agents`, `autobot.gcp`, `autobot.server`, `socket`, `http`, `urllib`, `requests`, `sounddevice` or `curses`.
- An autouse fixture in the kitchen tests sets `AUTOBOT_KITCHEN_DIR` to `tmp_path`, and fails any test that creates the repository's own `data/kitchen/`.

**Done when:** `make test`, `make lint` and `make typecheck` all pass, and adding `import socket` to `views.py` makes the boundary test fail.

## 9. Choices the spec leaves open

1. **Weeks are versioned files of their own.** `weeks/<start_date>.json` holds `{version, item}`, like `household.json`. Undoing the creation of a week writes `item: null` at the next version, rather than deleting the file. This keeps versions rising, and `list_weeks` skips null weeks.
2. **The journal's compound fields.**
   - `operation` is `{"name", "args"}`.
   - `collection` is `{"file", "version", "key"}`. `key` is the document's name, ingredient or `start_date`, which is what `undo` uses to find the document again.
   - An `undo` names the line it reverted by its 1-based line number in `journal.jsonl`.
3. **How the command line tells that the daemon runs.** KS-27 forbids importing `autobot.daemon`, so `import` runs `python -m autobot.daemon.control status --json` as a subprocess and reads `running`. This is the same way the TUI reaches the listener. If that check cannot be run, `import` refuses.
4. **Quantities are summed by ingredient and unit.** The store does not convert between units. An ingredient needed in two units shows both quantities on one line.
5. **One shopping line per ingredient.** An ingredient that is both needed by a recipe and below target appears once, with the recipe quantity.
6. **`import_seed` writes one journal line for each collection it writes.** Each line's `replaced` holds that collection's previous contents. KS-4's one line per write applies to each of the five files.
7. **The 10-to-15-recipe count is not enforced.** The seed may hold any number of recipes, and the fixture holds 12.

## 10. Out of scope

- Mother's tools, the keyword agent and the kitchen pages, along with the API and the daemon wiring that hold the store open. Those belong to the kitchen skill and kitchen pages specs.
- Fulfilment and Kroger.
- Unit conversion.
- Breakfast and lunch.
- Authentication.
- Any TUI screen or configuration table.
- Moving the lists skill's `ListStore` onto this store.

## Settled without asking

- **Derived (KS-27).** The daemon check runs `autobot.daemon.control` as a subprocess instead of importing it.
- **Derived (KS-8, "never planned for a night they eat").** `swap_slots` runs the same restriction check as `set_slot` on both dates.
- **Derived (KS-22).** `set_goals`, `set_override`, `set_slot`, `swap_slots` and `lock_slot` refuse an accepted week, and `add_extra_item`, `add_rating`, `observe_pantry` and `undo` do not.
- **Derived (KS-8, "never planned for a night they eat").** An attendance change after a dinner is planned is refused at `set_override`, and `accept_week` re-checks all seven slots against current attendance and refuses on a clash. The week is what the household shops from, so a clash that got past an edit to presence or to a recipe's `trigger_tags` is caught before the week freezes.
- **Derived (KS-20).** `add_extra_item` takes an optional `ingredient` beyond the table's three arguments, because KS-20 names "`add_extra_item` with an `ingredient`" as an operation that refuses when resolution is uncertain.
- **Default.** The NUC check uses the daemon control's wording, "runs on the NUC only; this host is …", because every NUC-only path already uses it.
- **Default.** A seed carries no weeks, and `import` leaves existing weeks in place, because the seed's contents in KS-24 list no weeks.
- **Default.** Choices 1, 2 and 4 to 7 above, because each is the reading that fits KS-2 and KS-4 with the least added.

## Changes needed elsewhere

- **AGENTS.md.** Add the package `src/autobot/kitchen/`, the targets `make kitchen-import`, `kitchen-export` and `kitchen-status`, and `AUTOBOT_KITCHEN_DIR`. Add `data/kitchen/` to "What not to touch", as the spec lists.
- **CHANGELOG.md.** Under Unreleased, record the kitchen store, the domain model, the views, the operations and the three `make` targets.
- **docs/context/SCHEMA.md, ARCH.md, CONVENTIONS.md, GLOSSARY.md, and the tools-and-skills spec.** The changes the spec's own "Changes needed elsewhere" lists, unchanged.

## Open Questions

None at present.
