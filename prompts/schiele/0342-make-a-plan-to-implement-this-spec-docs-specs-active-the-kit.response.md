---
run: schiele/0342
at: 2026-12-09T18:29:57.043Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/the-kitchen-skill-PLAN.md
template: plan
prompt-sha: cf019bea63c4
template-sha: 3ca94ccbd342
commit: ed7f92b+
attachments: []
read:
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - config/autobot.toml
  - server/eval/fixtures.jsonl
  - server/eval/sentences.jsonl
  - server/eval/tool_calls.jsonl
  - server/eval/utterances.jsonl
  - DESIGN.md
  - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
  - src/autobot/agents/tools/registry.py
  - src/autobot/agents/tools/lists_tools.py
  - src/autobot/agents/lists_agent.py
  - src/autobot/kitchen/operations.py
  - src/autobot/kitchen/views.py
  - src/autobot/daemon/kitchen_api.py
  - tests/daemon/test_daemon_kitchen_turns.py
  - docs/plans/active/the-kitchen-pages-PLAN.md
  - src/autobot/agents/core.py
  - src/autobot/daemon/sessions.py
  - src/autobot/agents/registry.py
  - src/autobot/agents/base.py
  - src/autobot/agents/response.py
  - src/autobot/agents/lists_skill.py
  - tests/agents/agent_fakes.py
  - tests/kitchen/kitchen_fakes.py
  - src/autobot/kitchen/models.py
  - src/autobot/agents/hearing.py
  - src/autobot/config.py
  - src/autobot/agents/models.py
  - src/autobot/daemon/service.py
  - tests/daemon/daemon_fakes.py
  - src/autobot/tui/face.py
  - src/autobot/agents/words.py
  - src/autobot/agents/tree.py
  - server/src/autobot_server/eval.py
  - tests/agents/test_lists_agent.py
  - server/tests/test_eval_tool_calls.py
  - src/autobot/agents/gemini.py
  - tests/agents/lists_fakes.py
outcome: success
usage:
  input: 1786869
  output: 29571
  peak: 337287
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
type: plan
title: The kitchen skill
authority: prescriptive
status: active
describes:
  - src/autobot/kitchen/planning.py
  - src/autobot/agents/tools/kitchen.py
  - src/autobot/agents/tools/registry.py
  - src/autobot/agents/kitchen.py
  - src/autobot/agents/registry.py
  - src/autobot/agents/core.py
  - src/autobot/config.py
  - src/autobot/tui/face.py
  - src/autobot/tui/app.py
  - src/autobot/daemon/service.py
  - src/autobot/daemon/sessions.py
  - src/autobot/daemon/kitchen_api.py
  - config/autobot.toml
  - server/eval/tool_calls.jsonl
  - server/src/autobot_server/eval.py
  - server/tests/test_eval_tool_calls.py
  - tests/kitchen/test_kitchen_planning.py
  - tests/agents/test_kitchen_tools.py
  - tests/agents/test_kitchen_agent.py
  - tests/agents/test_agent_core.py
  - tests/agents/test_tool_registry.py
  - tests/test_config_agents.py
  - tests/test_config_tools.py
  - tests/daemon/daemon_fakes.py
  - tests/daemon/test_daemon_kitchen_turns.py
  - tests/daemon/test_daemon_kitchen_api.py
provenance:
  - run: schiele/0341
    at: 2026-12-09T18:29:57.043Z
    mode: create
---

# The Kitchen Skill — Implementation Plan

Implements the The kitchen skill: Mother plans the week and keeps the pantry spec (`docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md`).

This is an initial plan: nothing of the skill is built. What exists, and what this plan stands on: the kitchen store with every operation of KS-16 and the views of KS-13 (`src/autobot/kitchen/`), its in-memory fake and the invented seed (`tests/kitchen/kitchen_fakes.py`, `tests/fixtures/kitchen/seed.json`); the tool registry and catalogue (`src/autobot/agents/tools/registry.py`, `[[tools]]`, `ToolContext`, `BuiltTool`, `check_arguments`) with the five list tools as the pattern; the `lists` agent as the pattern of a `model = "none"` keyword door (`src/autobot/agents/lists_agent.py`); Mother's loop in `src/autobot/agents/core.py`, which runs tools from `Seams.tools` for `[server] tool_rounds` rounds and already drops the tools on a `gemini` choice (TK-13); the daemon's `PublishingKitchenStore`, its `KitchenApi` with an `alternatives` route that answers `501` until `autobot.kitchen.planning` exists, its `KitchenTurn`/`KitchenTurns` seam that opens Mother on a device and sets `Seams.kitchen_turn` (the kitchen pages plan, step 6), and one test skipped with the reason "the kitchen skill is not built"; the eval's tool-call measure (`server/src/autobot_server/eval.py`, TK-16) on the lists cases only. What does not exist: `src/autobot/kitchen/planning.py`, `src/autobot/agents/tools/kitchen.py`, `src/autobot/agents/kitchen.py`, the name `kitchen` in `ROUTE_AGENTS`, any kitchen `[[tools]]`, Mother's kitchen fragment, a way for a tool runner to know the session that called it (today `ToolContext.lists()` journals every tool write as `source = "agent", device = "room"`), a code-built `table` in Mother's content, and kitchen cases in `server/eval/`.

Two things found while reading, which shape the plan: `Seams` has no kitchen field and a tool runner takes only its arguments, so KA-13's per-session tag needs a per-session view of the tool context (step 3); and the confirmation machinery KA-15 cites (AG-13's yes and no words of `[words]`, the confirmation wait) has been taken out of the configuration, which refuses `yes`, `no` and `confirm_seconds` by name, so the keyword door's one question needs words of its own (step 6, and the open question).

The order is: the computations in `autobot.kitchen` first, because both doors and the alternatives route stand on them; then the configuration, because the tools, the agent and the routes must load before anything calls them; then the tool door with the session's tag; then Mother's turn (the Gemini line, the table); then the daemon's planning turn end to end; then the keyword door; then the evaluation cases.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| KA-1 One skill, two doors, both in-process in the daemon | The store, the operations and the views exist; `Seams.tools` and `Seams.kitchen_turn` exist; no kitchen tool, no `kitchen` agent, no `planning.py` | Steps 1, 3 and 6 build the three modules; nothing is served and no request is made between a door and the store |
| KA-2 No hosted planner; Mother on `local`; on the Gemini path one honest line, nothing written; the page's `plan` fails before any model while `GAMEON1` is away | `Core` drops the tools on a `gemini` choice but says nothing of it; `Sessions._put_turn` puts the turn whatever the watcher says | Step 4: the Gemini request's system prompt gains the "tools unavailable" line; step 5: `_put_turn` fails a `plan` turn when `watch.ready("chat")` is false |
| KA-3 Ten `[[tools]]` entries with parameters, a `BuiltTool` each, `error:` lines | Nothing | Step 2 (the catalogue and defaults), step 3 (the runners) |
| KA-4 `get_week_context`, one JSON object within a quarter of `llm_context`, trimmed in order | Nothing | Step 1 (`week_context` in `planning.py`), step 3 (the tool) |
| KA-5 Every write through one operation with the session's tag; the tool checks nothing | The operations check everything; no tool calls them | Step 3: each writing runner calls exactly one operation with `Seams.kitchen_asker` |
| KA-6 `propose_alternatives` in `planning.py`: exclusions, ranking, notes, empty list with a line | Nothing; `kitchen_api._alternatives` imports it lazily and answers `501` | Step 1 builds it and wires the route |
| KA-7 Short results, one-line failures, no journal, path, version or MAC | `Core` writes `error:` for a raised line and `tool <name>: <result>` | Step 3: each result shaped so; tested for the forbidden strings |
| KA-8 Mother carries the ten tools | Her `tools` are the five list tools | Step 2: `LISTS_TOOLS + KITCHEN_TOOLS` in the default and in `config/autobot.toml` |
| KA-9 The `kitchen` agent: `none`, `reflex`, `listening`, three routes with `examples`, one node, IS-4's budget, works with the server away | `ROUTE_AGENTS` does not admit `kitchen`; no routes | Step 2 (constants, defaults, file), step 6 (the agent and its registry entry) |
| KA-10 The nine forms, matching rules, a refusal naming forms, two-part `reflex` answer | Nothing | Step 6 |
| KA-11 Mother's prompt gains the kitchen fragment | `MOTHER_PROMPT` and the file's prompt carry the lists workflow only | Step 2 |
| KA-12 Four-step workflow, batched, within `tool_rounds`, one line first | Nothing | Step 2 writes the order into the prompt; step 5 proves the rounds on the fake model; the budget stays unwritten until KA-18 reports |
| KA-13 The tag is the session's (`voice`, `web`, `display`), person and device; a spoken write is confirmed in one line | `ToolContext.lists()` tags `agent`/`room`; `ListsAgent` tags `voice`; the page's turns carry no source into the session | Step 3: `Seams.kitchen_asker`, set by `Session` and by `_put_turn` from the turn's source; `TurnRunner.start` gains `source`; step 6: the one-line summary |
| KA-14 Undo one step per session, keyword door only | `operations.undo(device)` exists | Step 6: the "undo that" form; no `undo_last` tool |
| KA-15 A low-confidence ingredient: one yes-or-no question in autobot's voice, asked once | Confirmations were removed from the face and the config | Step 6: the door's own question, heard from `face.heard` within `[session] idle_seconds` (see Open Questions) |
| KA-16 The week as a `table` and tonight as `text`, built by code | `Response.content` and `Content(KIND_TABLE)` exist; `Core._show` shows the model's content only | Step 3 (`week_table`), step 4 (`Core` prepends the content a tool produced) |
| KA-17 The "week" is a named structure | Nothing | Step 2's prompt names it; the Mother spec change is listed under Changes needed elsewhere |
| KA-18 Kitchen cases in `server/eval/`, rounds reported | The lists cases only; the test pins every case to the five list tools | Step 7 |
| KA-19 Text only, no audio path | Nothing of the kitchen touches audio | Implemented (no change); step 6's test asserts no model, no voice but the rig's fake |
| KA-20 Tests on the fake store and the agent fakes | The fakes exist | Steps 1 to 7, each with its module |

## 1. The computations: candidates, context and the plan

**Files:** new `src/autobot/kitchen/planning.py`, `tests/kitchen/test_kitchen_planning.py`; modified `src/autobot/daemon/kitchen_api.py`, `tests/daemon/test_daemon_kitchen_api.py`.

- `planning.py` is a derived computation beside `views.py` (KS-13, KS-27): it takes a `Kitchen` snapshot, a `Week` and a clock reading, calls no model, takes no store and writes nothing. Three functions:
  - `propose_alternatives(kitchen, week, on, n=3) -> Proposals` (KA-6). `Proposals` holds `candidates: tuple[Candidate, ...]` and `reason: str`, empty when candidates exist. Exclusions, in order: a recipe whose `trigger_tags` share a tag (by `name_key`) with the `restrictions` of anyone in `attendance(kitchen, week, on)`; a `cuisine_tag` in `week.goals.cuisines_no`; a recipe already the `recipe` of another `cook` slot of the week. Ranking: `effort == goals.effort_by_day[weekday]` first when that day is set; then a `cuisine_tag` in `cuisines_yes`; then thumbs up minus thumbs down from this night's attendees, then from anyone; then `source == "family"` before `experiment`; then `name_key(name)`. Each `Candidate.to_json()` is `name`, `cuisine_tags`, `effort`, `source`, `rating` (`{"up": n, "down": n}`) and `notes`: one clause per attendee's dislike the recipe meets, in `_dislike_clauses`' words (KS-18), and one `use up <ingredient>` per chip of the week whose words match an ingredient of the recipe. `n` is clamped to 1..5. With nothing left the `reason` is one line saying which exclusion emptied the list ("every recipe is tagged for someone eating on 2026-12-09", "every recipe is planned this week").
  - `week_context(kitchen, week, now, budget_chars) -> dict` (KA-4): `goals`, `attendance` by date as `display_name`s, `slots` as `explain_plan` gives them, `people` (each attendee's `restrictions`, `dislikes`, `likes`), `pantry_below_target` with `level` and `age_days` from `pantry_status`, `ratings` of the last four weeks (`recipe`, `thumbs`, `person`, `week`). `json.dumps` of it must be at most `budget_chars`; while it is longer it drops, in order: ratings older than two weeks before `week.start_date`; every `likes`; the people not eating this week; pantry items past the first twenty. Goals, attendance, slots and every attendee's `restrictions` are never dropped. The budget the tool passes is `llm_context // 4 * 4` characters (a quarter of the tokens, four characters a token).
  - `explain_plan(kitchen, week) -> dict`: `start_date`, `status`, and seven `slots`, each `date`, `weekday`, `kind`, `recipe`, `servings`, `locked`, `rationale`, `attendance` (sorted names).
- `kitchen_api._alternatives` drops the lazy import and the `501`: it loads the kitchen and the week (a missing week is `404` as `_week_view` has it), calls `propose_alternatives`, and answers `{"date", "alternatives": [candidate.to_json()...], "reason"}`. `NOT_BUILT` goes.

**Done when:** `pytest tests/kitchen/test_kitchen_planning.py` shows, on the seeded fake store with the fixed clock: a recipe tagged with an attendee's restriction is never a candidate on a night that person is home and is one on a night an override sends them away; a `cuisines_no` tag and a recipe planned on another night are excluded; the effort match, `cuisines_yes`, the attendees' thumbs and `family` order four recipes as KA-6 says; a candidate's `notes` names a dislike and a chip; `n=9` gives five and `n=0` gives one; a week with nothing left gives `[]` and one line; `week_context` at a generous budget holds all six parts and, at a budget that forces each trim, drops ratings, then likes, then absent people, then pantry items past twenty, and never a restriction; and in `tests/daemon/test_daemon_kitchen_api.py` `GET weeks/<start>/alternatives/<date>?n=2` answers `200` with two candidates and `n=6` is `400`.

## 2. The configuration: the agent, the routes, the catalogue, the prompt

**Files:** modified `src/autobot/config.py`, `config/autobot.toml`, `tests/test_config_agents.py`, `tests/test_config_tools.py`.

- `config.py`: `AGENT_KITCHEN = "kitchen"` joins `ROUTE_AGENTS` (last); `AGENT_SETTINGS` gains no entry (the agent owns no setting). Ten `TOOL_*` constants and `KITCHEN_TOOLS`; `DEFAULT_TOOLS` gains the ten `ToolEntry`s of KA-3 with their `description` and parameters: `get_week_context(week)`, `search_recipes(cuisine, effort: values EFFORTS, source: values RECIPE_SOURCES, text)`, `propose_alternatives(date required, n integer)`, `set_slot(date required, kind required values SLOT_KINDS, recipe, rationale, servings integer)`, `swap_slots(date_a, date_b required)`, `add_experiment_recipe(name, cuisine_tags, effort, servings_base integer, ingredients, steps required; trigger_tags)` where the list arguments are strings the tool splits at `;` (a parameter is one of four scalar types, IS-18), `add_extra_item(text required, is_produce boolean)`, `set_pantry_level(ingredient required, level required values LEVELS)`, `pantry_query(ingredient)`, `explain_plan(week)`. None names a `skill`.
- `DEFAULT_ROUTES` gains `dinner`, `pantry` and `kitchen` to `AGENT_KITCHEN`, after the two lists rules and before `echo`, each with `examples` in the shape of KA-10's forms (at least two a route: "what's for dinner", "what are we having tonight"; "we're out of cumin", "how much rice do we have"; "we're eating out friday", "undo that"). `DEFAULT_AGENTS` gains `AgentConfig(name=AGENT_KITCHEN, description=..., listening=True, linger_seconds=5.0, pages=("https://branch.local:8443/kitchen/",))`, the `pages` entry the kitchen pages plan asked of this one (KW-1). Mother's default `tools` becomes `(*LISTS_TOOLS, *KITCHEN_TOOLS)`.
- `MOTHER_PROMPT` gains the kitchen fragment, in her register (KA-11, MO-19), one short paragraph per point: the family library first and `add_experiment_recipe` for a new recipe; never move a locked slot; a one-line rationale with every `set_slot`, made from the candidate's `notes`; on KS-20's candidates ask which and call again, never pick; a pantry answer always carries the age; on a refusal say what and why in one sentence and offer the next candidate or ask; when the tools are unavailable say so in one line and stop, naming no dish, level or slot. Then the workflow of KA-12 as a numbered list: say one short line first ("Let me look at the week."); `get_week_context` once; `propose_alternatives` for each open `cook` slot, as many in one round as there are slots; `set_slot` for each, a refusal answered by the next candidate; `explain_plan` once; a week that needs more rounds is finished next turn, and she says so. One sentence names the structure of KA-17: "When you have planned or been asked about the week, the screen shows the week."
- `config/autobot.toml`: the `[[agents]] name = "kitchen"` table (`model = "none"`, `voice = "reflex"`, `listening = true`, `linger_seconds = 5.0`, `pages = ["https://branch.local:8443/kitchen/"]`), the three `[[routes]]` with `examples`, the ten `[[tools]]` with `[[tools.parameters]]`, Mother's `tools` list of fifteen names, her `prompt` with the fragment and the workflow, her `fallback` unchanged, and the routing comment naming `kitchen`.

**Done when:** `load_config()` on the shipped file loads, Mother's `tools` has fifteen names, `config.agent("kitchen").model == "none"` and `.pages` has the one address, `build_tree(config)` shows one `kitchen` node with three edges labelled `dinner`, `pantry` and `kitchen`; in `tests/test_config_tools.py` a file with no `[[tools]]` still gives the ten kitchen entries by default and `set_pantry_level` refuses `level = "some"` through `check_arguments` naming the six levels; in `tests/test_config_agents.py` `[[agents]] name = "kitchen"` with `zip_code` is refused as not a setting of the kitchen agent, and the shipped `MOTHER_PROMPT` contains "unavailable" and "explain_plan".

## 3. The tool door, and the session's tag

**Files:** new `src/autobot/agents/tools/kitchen.py`, `tests/agents/test_kitchen_tools.py`; modified `src/autobot/agents/tools/registry.py`, `src/autobot/tui/face.py`, `src/autobot/daemon/service.py`, `src/autobot/daemon/sessions.py`, `src/autobot/daemon/kitchen_api.py`, `src/autobot/tui/app.py`, `tests/agents/test_tool_registry.py`, `tests/daemon/daemon_fakes.py`.

- **The session's view of the context.** `ToolContext` gains `asker: Callable[[], Asker] | None` and `turn: Callable[[], Any] | None`, and `for_session(asker, turn) -> ToolContext`: a copy sharing `config`, `repo`, the clock, `connect`, `kitchen`, `lists_store` and the one `_lists`, with those two set. `Seams` gains `kitchen: Callable[[], KitchenStore] | None` and `kitchen_asker: Asker | None`. `DaemonServices.seams()` builds `seams.tools = build_tools(config, self._tool_context.for_session(lambda: seams.kitchen_asker, lambda: seams.kitchen_turn))` and sets `seams.kitchen = self._tool_context.kitchen or self._tool_context._kitchen`; the interface's `Services` in `app.py` does the same where it sets `seams.lists`. `Session.__init__` sets `face.seams.kitchen_asker = Asker("voice", person, key)` (KA-13: the listener and the deck's page both start `voice` sessions). `ToolContext.lists()` keeps its `Asker("agent", device="room")` for a context with no session, and uses `self.asker()` when one is set, so a list write through Mother also carries the session's tag.
- **The turn's source.** `TurnRunner.start` and `KitchenTurns.start` gain `source: str` (`web` or `display`, from the `Asker` `KitchenApi._turn` already built); `_Asked` keeps it; `_put_turn` sets `face.seams.kitchen_asker = Asker(source, person, device)` before `kitchen_say`, and `_kitchen_pass` restores `Asker("voice", session.person, session.key)` when the turn is over, beside clearing `kitchen_turn`. `FakeTurnRunner` keeps the extra argument.
- **The runners** (`tools/kitchen.py`), one per `KITCHEN_TOOLS` name, each: reads the entry at call time (`context.config.tool(name)`), runs `check_arguments`, resolves the asker (`context.asker()`, else `Asker("agent", device="room")`; an empty `person` becomes the household's `owner`, KS-7), resolves `week` to the current week through `current_week_start` in the household's timezone when none is given, and:
  - the reading tools return `json.dumps` of step 1's results (`get_week_context` with the budget from `config.server.llm_context`; `search_recipes` filtering by `name_key` on cuisine, effort, source and a `text` substring of the name, at most ten, each with its rating summary; `propose_alternatives`; `pantry_query` with one item's `pantry_status` as `level`, `age_days`, `person`, or the below-target list with ages; `explain_plan`);
  - the writing tools call exactly one operation of KS-16 (`set_slot`, `swap_slots`, `add_experiment_recipe` from the split lists and `Recipe.from_json`, `add_extra_item` after `get_or_create_week` on the current week as the lists skill does, `observe_pantry`) and return one short line ("Tuesday: tacos, 4 servings", "Garlic powder: half", "Parchment paper, on the list"); a `KitchenRefused` is raised as its line, which `Core` writes as `error: <line>` (TK-6).
  - `set_slot` and `swap_slots`, when `context.turn()` is set, call `turn.slot(date, slot_json)` after the write and `turn.slot(date, None, refusal)` on a refusal, so the planner's day cards fill (KW-6).
  - No result carries `journal`, a path, a `version` or a MAC; the line built from `PlanSlot` and `PantryItem` fields only.
- **The content.** `tools/kitchen.py` exports `week_table(result: str) -> Content | None`: from an `explain_plan` or `get_week_context` result, a `Content(KIND_TABLE, columns=("Day", "Dinner", "Who", "Note"), rows=..., caption=f"week of {start_date} ({status})")`; the Dinner cell is the recipe or the kind in words, Who the attendees' first names, Note the rationale with a leading lock mark on a locked slot. `BuiltTool` gains `content: Callable[[str], Content | None] | None = None`, set on those two tools, and the registry gains `build_content(config) -> dict[str, Callable]`, which the two services put in `Seams.tool_content` (a new field).
- `TOOLS` in the registry gains the ten `BuiltTool`s with their `about` text for the Tool editor (TK-14), `sends_requests=False`.

**Done when:** `pytest tests/agents/test_kitchen_tools.py` shows, on a `ToolContext.for_session` over the seeded fake store: each of the ten runners answering against the catalogue entry, with an argument the entry lacks raising one line; `set_slot` writing one journal line tagged `source = "web", person = "Sam", device = <MAC>` when the session's asker says so and `voice`/`room`/owner when none is set; `set_slot` on a locked slot and on a restricted recipe raising the operation's own line, unchanged, and writing nothing; `set_pantry_level` of "garlic s" raising the candidates line; `get_week_context` within `llm_context` characters; no result or line containing `journal`, `.json`, `version` or the MAC; `week_table` giving four columns and seven rows with the lock mark on the locked slot; `test_tool_registry.py` showing `check_catalogue` accepting the shipped file and a fake turn receiving `slot(date, ...)` after each `set_slot`; `test_daemon_kitchen_api.py` showing `POST plan` passing `web` and the display header passing `display` into the fake runner.

## 4. Mother's turn: the honest line and the week table

**Files:** modified `src/autobot/agents/core.py`, `tests/agents/test_agent_core.py`.

- In `Core._ask`'s worker, a `gemini` choice of a definition that names tools is asked with `tools=()` as today and with `TOOLS_UNAVAILABLE` appended to the request's system prompt: "Your tools are unavailable now. If the owner asks about the kitchen or a list, say in one line that you cannot reach it, and stop." The detail panel gets one line, `tools: unavailable on the gemini path`. The `local` choice is unchanged.
- `Core` keeps, per turn, the `Content` items its tools produced: in `_tools_ran`, for each result whose tool name is in `face.seams.tool_content`, the builder is called and a non-`None` item replaces the turn's kept item of that kind. `_show` prepends the kept items to the response's `content` before `face.show` and `other_kinds`, so the face's detail panel shows `[table: week of ...]` and the deck's projection draws the table, and the model's own content follows (KA-16). The kept items are cleared at `_user`.
- Nothing else of the loop changes: the rounds, the batching and the refusals are the model's and the operations'.

**Done when:** in `tests/agents/test_agent_core.py`, Mother on fakes with the watcher saying `chat` is not ready and a fake Gemini: the request Gemini received has no tools and its system prompt ends with the unavailable line, and the detail shows `tools: unavailable on the gemini path`; with the local fake scripted to call `explain_plan` and `Seams.tool_content` holding a fake builder, her answer's projection has the builder's `table` first and the model's `text` after it, and the detail panel shows `[table: week of 2026-12-07 (draft)]`.

## 5. The planning turn, end to end in the daemon

**Files:** modified `src/autobot/daemon/sessions.py`, `tests/daemon/test_daemon_kitchen_turns.py`, `tests/daemon/daemon_fakes.py`.

- `_put_turn`: before anything is put, a `plan` turn whose session's `seams.watch` is `None` or not `ready("chat")` is failed with `KITCHEN_AWAY = "I cannot reach the kitchen now."` and spends no model call (KA-2); the turn is over, its device free. An `ask` turn is put as today: Mother's Gemini line is its `ask` event.
- The skipped test becomes real: `Daemon` on `Bench` with the local fake scripted as the four rounds of KA-12 (`get_week_context`; two `propose_alternatives` in one round; two `set_slot`, one of them on the seeded locked slot; `explain_plan`; then the two-part answer). The tools are the real runners over `FakeServices.kitchen_store`, so the writes land in the fake store.
- `_kitchen_pass` is unchanged in its ending: `done` carries her narrative; `face.seams.kitchen_turn` and the asker are reset when the turn is over (step 3).

**Done when:** `pytest tests/daemon/test_daemon_kitchen_turns.py` shows the `plan` events in order: `started`, a `slot` with the written slot, a `slot` with `refused` "slot 2026-12-08 is locked", `done` with her summary; the fake model received four chat requests, each after the previous round's tool messages, and the first carries fifteen tool schemas; the written slot's journal line is `source = "web", person = "Sam", device = <MAC>`; with `FakeWatch` saying `chat` is not ready, a `plan` turn produces only `started` then `failed` with "I cannot reach the kitchen now." and the fake model received nothing; the test is no longer marked skipped.

## 6. The keyword door

**Files:** new `src/autobot/agents/kitchen.py`, `tests/agents/test_kitchen_agent.py`; modified `src/autobot/agents/registry.py`.

- `parse(transcript) -> Ask | None` on the lower-cased, space-collapsed, punctuation-stripped transcript, after dropping a leading wake phrase and a leading route command (`dinner`, `pantry`, `kitchen`), with one compiled pattern per form of KA-10: "what's for dinner" / "what is for dinner" / "what are we having"; "we're out of X" (`out`), "we're low on X" (`low`), "halfway through X" (`half`); "how much X do we have"; "what are we low on"; "add X to the list"; "we're eating out DAY"; "undo that". Anything else is `None`.
- `resolve_day(word, household, today) -> date | None`: a weekday name, "tonight"/"today", "tomorrow", or an ISO date, as a date of the current week in the household's timezone; outside it `None`, answered "That's not in this week."
- `answer(store, asker, clock, ask, config) -> Response | Question`: the two parts of AG-4. Tonight's slot: summary the recipe or the kind in words ("Eating out tonight.", "Nothing planned yet."), detail the slot's lines, `content` one `text` item of the dish, the attendees and the rationale (KA-16). `observe_pantry` and `add_extra_item` after `get_or_create_week`: the one-line confirmation of KA-13 from the written document. `pantry_status`: "About a quarter, as of December 1." or "Never tracked." "Low on": up to eight names and "and n more". `set_slot(... "eat_out")`: the line or the operation's refusal. `undo`: `journal_text`-style one line of what was reverted, or "Nothing to undo." A `KitchenRefused` naming KS-20's candidates becomes a `Question(closest, pending_ask)`.
- `KitchenAgent(launch)`: the `lists` agent's shape (`start`, `tick`, `cancel`, `Reply` as `PERSONA_REFLEX`, `BUDGET_SECONDS = 1.0` with the over-budget detail line, `face.spawn` for the store call). The store is `face.seams.kitchen`; absent, one trouble line. The asker is `Asker("voice", launch.person or the household's owner, launch.device)`. The question of KA-15: the agent says "Garlic powder?" and listens on `face.heard` for up to `config.session.idle_seconds` on `face.session_clock()`; a line that `said_alone` one of `YES_WORDS = ("yes", "yeah", "yep", "sure")` writes the closest candidate and speaks the confirmation; a `NO_WORDS = ("no", "nope")` line, a `cancel` (the router's) or the wait passing says "Not written. Say the name again." and ends. It asks once.
- `registry.py`: `AGENTS` gains `BuiltAgent(AGENT_KITCHEN, about=..., uses_model=False, sends_requests=False, factory=_kitchen)`.

**Done when:** `pytest tests/agents/test_kitchen_agent.py` shows every form of KA-10 parsed from a plain sentence, from "autobot, pantry, we're out of cumin" and from "Autobot, we're out of cumin."; "sing me a recipe" and "dinner" alone answered with one line naming forms and no model asked (the fakes' `calls` and `chats` empty); "we're out of cumin" on the seeded store appending an observation with `source = "voice", device = "room"` and the owner's name and speaking "Cumin: out."; "we're eating out tuesday" on the locked slot speaking "Slot 2026-12-08 is locked."; "we're eating out next month" refused in one line; "what's for dinner" speaking the seeded recipe with a `text` content item; "undo that" after the observation reverting it and a second "undo that" saying "Nothing to undo."; "we're out of garlic s" asking "Garlic powder?" once, writing on a heard "yes", and saying "Not written. Say the name again." on "no" and on 5 s of silence with nothing written; every line spoken in the `reflex` voice; `AGENTS["kitchen"]` not using a model and sending no request; `match_route` sending "dinner", "pantry" and "kitchen" sentences to the agent.

## 7. The evaluation cases

**Files:** modified `server/eval/tool_calls.jsonl`, `server/src/autobot_server/eval.py`, `server/tests/test_eval_tool_calls.py`.

- `eval.py`: `TOOL_CALL_SYSTEM` gains the kitchen fragment and the workflow of KA-11 and KA-12, in the same few words as the lists part, so every case is asked under one prompt. A case may carry `"group": "<name>"` beside `messages`, `tools` and `expect`; `expect.arguments` may give a value `{"nonempty": true}`, which `same_arguments` accepts for any non-blank string (the rationale). The report's `tool_calls` part gains `groups`: per group, `cases`, `right`, and `rounds`, the number of its cases in which the model called a tool, which is the planning turn's round count when the group is the four chained cases of KA-18; `summary_lines` adds "planning turn: n rounds, m of k steps right".
- `tool_calls.jsonl` gains cases that offer the fifteen tools of Mother's definition (the five list tools and the ten kitchen tools, as her request carries them): one per form of KA-10 said to Mother ("what's for dinner" → `explain_plan`; "we're out of cumin" → `set_pantry_level {ingredient: cumin, level: out}`; ...; "undo that" → none, with a line in the answer); the planning chain, `group = "plan-week"`: "plan my week" → `get_week_context`; with its result written in → `propose_alternatives` for the first open slot; with the candidates written in → `set_slot` with the first candidate, `kind: cook`, `rationale: {"nonempty": true}`; with the writes in → `explain_plan`; a refusal case with KS-17's line as the tool result → `set_slot` of the next candidate; a low-confidence case with KS-20's candidates as the result → none; "thanks, that's all" → none. Every result is text written into the case from the invented household of `seed.json` (KS-26), and no case names the owner's household.
- `test_eval_tool_calls.py`: the committed-set tests take the two tool sets (five, or fifteen) and the new count; a test asserts every kitchen case's label validates against its tool's parameters, the `plan-week` group has four cases in order and a perfect model scores `rounds == 4`, and a `{"nonempty": true}` label accepts "Tuesday is quick night" and refuses "".

**Done when:** `cd server && pytest tests/test_eval_tool_calls.py` passes with the committed set, a perfect model scoring 1.0 on both rates and `groups["plan-week"] == {"cases": 4, "right": 4, "rounds": 4}`; `python -m autobot_server.eval` on `GAMEON1` writes a report whose `tool_calls.groups["plan-week"].rounds` is a number and whose summary has the planning line, which is the number KA-12 and KA-18 wait for.

## 8. Choices the spec leaves open

1. **The session's tag reaches a tool through a per-session view of the context.** A runner takes only its arguments, so `ToolContext.for_session(asker, turn)` is built once per session in the services' `seams()`, reading `Seams.kitchen_asker` and `Seams.kitchen_turn` at call time. `Session` sets `voice`; a page's turn sets `web` or `display` for its length and the pass restores `voice`. The list tools gain the same tag for free.
2. **The planner's source travels in `TurnRunner.start`.** The API already builds the `Asker` from the gate and the surface header; one more argument carries its `source` to the loop.
3. **The honest line is a system note, not a refusal in code.** On the Gemini path the tools are already dropped; `TOOLS_UNAVAILABLE` tells the model so and the prompt tells her what to say. The page's `plan` is the one turn failed in code, by the watcher's `ready("chat")`, because it is known to be a kitchen turn before any model is asked.
4. **The table is a tool's content, keyed by tool name.** `BuiltTool.content` and `Seams.tool_content` keep `Core` free of kitchen names: it prepends whatever the turn's tools produced. `explain_plan` and `get_week_context` are the first two tools with content.
5. **`week_context`, `explain_plan` and `propose_alternatives` are pure, over a `Kitchen` and a `Week`.** The tool and the API load the store and call them, so they are tested on the fake store with a fixed clock (KA-20) and the alternatives route needs no `type: ignore`.
6. **List arguments of `add_experiment_recipe` are `;`-separated strings.** A tool parameter is one of four scalar types (IS-18); the runner splits and builds `Recipe.from_json`, and the model is told the shape in the description.
7. **The keyword door carries its own yes and no words.** `[words]` refuses `yes` and `no` by name since confirmations were removed; the door's one question is heard with a short built-in list and `[session] idle_seconds` as its wait (see Open Questions).
8. **"add X to the list" reaches the lists agent first at tier 1**, since `list` is its command and that agent exists (TK-12); its shopping list is the same current week's `extra_items`, so the sentence lands in the same place. The kitchen door still parses the form when reached by its own commands, as the spec settled.
9. **The `done` of a planning turn stays Mother's narrative.** `_kitchen_pass` ends the turn when she has answered after `explain_plan`; the tools report slots only.
10. **The planning cases form a `group`, and a `{"nonempty": true}` label stands for the rationale.** The eval runs each case once, so "rounds" is the count of the chain's cases in which a tool was called; the cases offer all fifteen of Mother's tools, as her request does.
11. **The tool and the agent module are named as KA-1 says**, `tools/kitchen.py` and `agents/kitchen.py`, though the lists pattern suffixes `_tools`/`_agent`; the spec's `describes` fixes the names.

## 9. Out of scope

- Ratings by voice, fulfilment, an `undo_last` tool, a new content kind, a budget for the planning turn (written when KA-18 reports a number).
- How the week `table` looks on the face or the deck (TS-13, DK-22): this plan gives its content only.
- Giving Gemini the kitchen tools (a TK-13 amendment and a decision, KA-18).
- Changing `import_seed` to honour a page's asker (the kitchen pages plan's open change).
- The documentation changes the spec lists, which are made in the files below.

## Settled without asking

- **Derived (KA-1, KS-13, KS-27).** `week_context` and `explain_plan` sit beside `propose_alternatives` in `planning.py`, pure over a snapshot, and no door adds a check.
- **Derived (TK-3, TK-4, TK-6).** The ten tools are catalogue entries with defaults in `config.py`, `BuiltTool`s in the registry, results as text or small JSON, refusals raised as one line.
- **Derived (TK-13).** The Gemini choice stays toolless; only the system note is added.
- **Derived (KW-1, the kitchen pages plan).** The `kitchen` agent's `pages` entry is `https://branch.local:8443/kitchen/`.
- **Derived (KW-6).** `set_slot` and `swap_slots` report through `Seams.kitchen_turn.slot(...)`, as the pages plan's step 6 asked.
- **Derived (KS-7, KA-13).** An empty person is the household's owner, as the lists skill already does.
- **Derived (IS-4, TK-12).** The door's budget is 1.0 s, over budget one detail line, as the lists agent has it.
- **Derived (KS-26, TS-5).** The eval cases are the invented household's, text only.
- **Default.** The kitchen routes stand after the lists rules and before `echo`; the `kitchen` agent lingers 5 s, as the lists agent does.
- **Default.** `search_recipes` matches `text` as a substring of the name by `name_key`; the rating summary is `{"up": n, "down": n}`.
- **Default.** The `Proposals.reason` names the exclusion that emptied the list, so the model can say why.
- **Default.** The lock mark in a table's Note is `*`, the one character every terminal and the deck draw alike; the kitchen's design does not apply to Mother's table.
- **Default.** The keyword door's yes words are `yes`, `yeah`, `yep`, `sure` and its no words `no`, `nope`, matched with `said_alone`.

## Changes needed elsewhere

- **docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md.** KA-15 cites AG-13's yes and no words of `[words]` and the confirmation wait, which the configuration now refuses by name (`_CONFIRMATION_WORDS`, `confirm_seconds`): the rule should say the door hears its own yes and no words within `[session] idle_seconds`, or the open question below is decided the other way. KA-13: the tool carries the tag through the session's `Seams`, and the planner's turn passes its `source` through `TurnRunner.start`.
- **docs/plans/active/the-kitchen-pages-PLAN.md.** Its "Changes needed elsewhere" to this plan are met: `planning.py`, `Seams.kitchen_turn.slot(...)`, the `pages` entry; `done` stays Mother's narrative, not `explain_plan`'s result.
- **docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md.** TK-3: a `BuiltTool` may name a `content` builder and `ToolContext` has a per-session view; TK-16: a case may carry `group` and a `{"nonempty": true}` argument label.
- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md.** KW-6's `TurnRunner.start` gains `source`; the alternatives route answers `reason` beside `alternatives`.
- **config/autobot.toml, docs/specs/active/the-kitchen-pages-…-SPEC.md, tools-and-skills-…-SPEC.md, autobot-agents-and-the-agent-tree-SPEC.md, mother-…-SPEC.md, the-kitchen-store-…-SPEC.md, autobot-gpu-inference-server-SPEC.md, docs/context/SCHEMA.md, GLOSSARY.md, ARCH.md, AGENTS.md, CHANGELOG.md.** The spec's own "Changes needed elsewhere", unchanged; SCHEMA.md also records `Seams.kitchen`, `Seams.kitchen_asker`, `Seams.tool_content`, the `group` key of a tool-call case, and the alternatives answer's `reason`.

## Open Questions

- **The yes and no words of KA-15.** Confirmations were removed and `[words]` refuses `yes` and `no`; should the kitchen door's one question hear a built-in list, or should `[words]` take `yes` and `no` back for it? Recommended: a built-in list in `agents/kitchen.py`, because the decision that autobot never asks first stands for the reflexes and the agents, and one door's six words do not need a configuration table reopened for them.
