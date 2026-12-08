---
parent: docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
type: plan
title: Tools and skills, and the lists skill
authority: prescriptive
status: active
describes:
  - src/autobot/config.py
  - config/autobot.toml
  - src/autobot/agents/core.py
  - src/autobot/agents/registry.py
  - src/autobot/agents/tools/__init__.py
  - src/autobot/agents/tools/registry.py
  - src/autobot/agents/tools/lists_tools.py
  - src/autobot/agents/lists_names.py
  - src/autobot/agents/lists_store.py
  - src/autobot/agents/lists_gcs.py
  - src/autobot/agents/lists_skill.py
  - src/autobot/agents/lists_agent.py
  - src/autobot/kitchen/operations.py
  - src/autobot/gcp/client.py
  - src/autobot/gcp/needs.py
  - src/autobot/gcp/checks.py
  - src/autobot/gcp/commands.py
  - src/autobot/tui/face.py
  - src/autobot/tui/app.py
  - src/autobot/tui/board.py
  - src/autobot/tui/screens/main.py
  - src/autobot/tui/tool_edit.py
  - src/autobot/tui/screens/tools.py
  - src/autobot/tui/agent_edit.py
  - src/autobot/tui/screens/agent_editor.py
  - server/eval/tool_calls.jsonl
  - server/src/autobot_server/eval.py
  - tests/test_config_tools.py
  - tests/agents/test_tool_registry.py
  - tests/agents/test_lists_names.py
  - tests/agents/test_lists_skill.py
  - tests/agents/test_lists_gcs.py
  - tests/agents/test_lists_agent.py
  - tests/agents/test_core_tools.py
  - tests/agents/lists_fakes.py
  - tests/gcp/gcp_fakes.py
  - tests/kitchen/test_kitchen_lists.py
  - tests/tui/test_tui_tool_edit.py
  - tests/tui/test_tui_board.py
  - server/tests/test_eval_tool_calls.py
provenance:
  - run: schiele/0325
    at: 2026-12-08T18:43:13.252Z
    mode: create
  - run: schiele/0326
    at: 2026-12-08T18:46:07.438Z
    mode: revise
  - run: schiele/0327
    at: 2026-12-08T18:48:10.704Z
    mode: revise
  - written: schiele/build-the-tools-and-skills-and-the-lists-skill-plan
    at: 2026-12-08T19:10:00Z
    mode: apply
steps:
  total: 11
  completed: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
  status:
    1: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    2: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    3: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    4: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    5: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    6: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    7: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    8: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    9: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
    10: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:19:00Z" }
    11: { state: "completed", written: "schiele/build-the-tools-and-skills-and-the-lists-skill-plan", at: "2026-12-08T19:10:00Z" }
---

# Tools and skills — Implementation Plan

Implements the Tools and skills: how Mother reaches services from the NUC spec (`docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md`).

This is an initial plan. The tool loop is already built: `Core._run_tools` and `[server] tool_rounds = 3`. The plan adds everything that fills it: the catalogue, the registry, the lists skill and its two doors, the Google Cloud parts, the Tool editor and the evaluation set. No ADR records that the owner's documents may live in Cloud Storage yet (`docs/decisions/` ends at 0006). TK-9 says the bucket takes effect only once that ADR exists. So the Cloud Storage store is built and tested on fakes, but it ships with no bucket configured until the ADR is written (step 4).

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| TK-1 | `Core._run_tools` runs calls from `Seams.tools` for at most `tool_rounds` rounds and sends `role: tool` messages back. `Seams.tools` ships empty. | The loop is unchanged. `Seams.tools` is filled from the registry (step 2). The lists tools reach Cloud Storage only through `gcp.client.connect` (step 4). |
| TK-2 | Nothing on the NUC listens for tools. | Implemented (no change). No step adds a listener, and the tests in step 2 check that the registry opens no socket. |
| TK-3 | No tool registry. `AGENTS` in `agents/registry.py` is the model to follow. | New `agents/tools/registry.py` with `BuiltTool`. `Seams.tools` is built from it. A catalogue entry with no code is refused (step 2). |
| TK-4 | `ToolConfig` is nested in `AgentConfig.tools` (`[[agents.tools]]`). There is no `[[tools]]` and no `[[skills]]`. `core.tools_of` reads the definition's own tools. | Top-level `[[tools]]` and `[[skills]]`. `AgentConfig.tools` becomes catalogue names. `[[agents.tools]]` is refused. `tools_of` reads the catalogue (steps 1 and 2). |
| TK-5 | Nothing. | One `ListsSkill` behind the `ListStore` seam, called by both the tools and the `lists` agent (steps 3, 5 and 6). |
| TK-6 | `_run_tools` already writes `error: <reason>`, the `tool <name>: <result>` detail line and the MO-12 over-budget line. | The skill's errors are one line and never hold a URL or a token (steps 3 and 4). There is no budget of its own. |
| TK-7 | Nothing. The kitchen store has `add_extra_item` but no operation that removes an extra item. | Five tools (step 5). "shopping" goes to the current week's `extra_items`. A new `remove_extra_item` kitchen operation is added (step 3). |
| TK-8 | Kitchen `name_key` only lower-cases and collapses spaces. | `lists_names.list_key` and `item_key` (step 3). |
| TK-9 | Nothing. `[gcp] buckets = []`. | `ListStore` protocol, an in-memory fake, and a Cloud Storage implementation with generation-conditional writes and a host allow-list (steps 3 and 4). The bucket stays unset until the ADR exists. |
| TK-10 | `needs.ROLES` has `storage.objectViewer` and `storage.objectCreator` on the bucket. The Cloud Storage step exists in `gcp/checks.py`. | `roles/storage.objectAdmin` replaces both. The permissions gain delete and update. The step checks the API, the bucket's region and uniform access, and the role, and shows the commands (step 8). |
| TK-11 | `weather_api.RateControl` serves the weather agent only. | The skill's own count in `run/lists-calls.json`, with its limits in `[[skills]]` (step 3). |
| TK-12 | There is no `lists` agent, route or definition. | `lists` in `ROUTE_AGENTS`, the registry, `[[agents]]` and `[[routes]]` (step 6). |
| TK-13 | Mother has no tools, and her prompt has no lists workflow. `Core._ask` sends the same request, tools included, to every model of the chain. | Mother names the five tools and her prompt carries the workflow. A Gemini choice gets a request without tools (step 7). |
| TK-14 | Panel 4 holds Agent editor, Agent routing, Word lists and "Reflexes, timing". There is no Tool editor. | A **Tools** entry after Agent editor, with `tool_edit.py` (logic) and `screens/tools.py` (drawing) (step 9). |
| TK-15 | The Agent editor edits nested tool tables. The Cloud Storage step checks the narrower roles. The console shows nothing about tools. | The Agent editor offers `tools` as a choice among catalogue names (step 9). The Cloud Storage step changes as in step 8. The console needs no change. |
| TK-16 | `make server-eval` measures routing, JSON validity, latency, speech-to-text and voice. It has no tool-call set. | `server/eval/tool_calls.jsonl` and a tool-call measure in `autobot_server/eval.py` (step 10). |
| TK-17 | The fakes exist: `tests/agents/agent_fakes.py` and `tests/gcp/gcp_fakes.py`. | A fake `ListStore` and fake Cloud Storage object calls. Every module of this plan except the screens does no drawing and is tested on fakes. No new hostname check is added (all steps). |

## 1. The catalogue in the configuration

**Files:** modified `src/autobot/config.py`; new `tests/test_config_tools.py`.

- Add `ToolEntry` for one `[[tools]]` table. It has `name` (matching `_SLOT_NAME`, unique), `description`, `parameters` (the existing `ParameterConfig` shape and its checks), `skill` (empty or a `[[skills]]` name) and `settings` (a mapping of the tool's own keys, which is empty for the five list tools).
- Add `SkillConfig` for one `[[skills]]` table. It has `name` and, for `lists`: `bucket` (empty, or a name listed in `[gcp] buckets`), `prefix` (default `lists/`), `daily_limit` (default 500) and `minute_limit` (default 30), both positive integers. The loader refuses a key that does not belong to the named skill, as `AGENT_SETTINGS` does for agents.
- `Config` gains `tools: tuple[ToolEntry, ...]` and `skills: tuple[SkillConfig, ...]`, plus `tool(name)` and `skill(name)` lookups.
- `AgentConfig.tools` becomes `tuple[str, ...]`. A name the catalogue does not hold is refused with one line naming the agent and the tool.
- A `tools` entry that is a table, which is the old `[[agents.tools]]`, is refused with: `agent '<name>': [[agents.tools]] is no longer read; move tool '<tool>' to [[tools]]`.
- A `[[tools]]` `skill` that `[[skills]]` does not hold is refused.
- Add `AGENT_LISTS = "lists"` to `ROUTE_AGENTS`. Add `AGENT_SETTINGS["lists"] = ("skill",)`, so the agent names its skill (TK-4).
- The TK-3 refusal of an entry with no code is not made here: `config.py` must not import the registry. It is made in step 2.

**Done when:** `make test` passes `tests/test_config_tools.py`. That test loads a file with five `[[tools]]` and one `[[skills]]`, and gets a one-line `ConfigError` for each of these: a duplicate tool name, an unknown parameter type, an unknown `skill`, an agent naming an uncatalogued tool, an old `[[agents.tools]]` table, and a skill bucket missing from `[gcp] buckets`.

## 2. The tool registry and `Seams.tools`

**Files:** new `src/autobot/agents/tools/__init__.py`, `src/autobot/agents/tools/registry.py`; modified `src/autobot/agents/core.py`, `src/autobot/tui/face.py`, `src/autobot/tui/app.py`; new `tests/agents/test_tool_registry.py`.

- `BuiltTool` has `name`, `about`, `sends_requests` and `factory: Callable[[ToolContext], ToolRunner]`. `ToolContext` carries the `Config`, the repository root, the clock and the skill instance seam. `TOOLS: Mapping[str, BuiltTool]` follows the order of `AGENTS`. Each factory imports its module only when it is called.
- `check_catalogue(config)` raises `ConfigError` with one line, `tool '<name>' has no code in the tool registry`, for an uncatalogued name. The application calls it right after `load_config`, wherever it builds its services. A test asserts that every entry in the committed `config/autobot.toml` passes.
- `build_tools(config, context)` gives `{name: runner}` for every catalogue entry. `app.py` puts the result in `Seams.tools` where it now leaves it empty.
- `core.tools_of(definition, config)` builds `Tool` schemas from the catalogue entries the definition names, in the definition's order. `Core.request` passes `config`.

**Done when:** the registry tests show three things:
- naming `TOOLS` imports none of the tool modules (checked with `sys.modules`);
- a catalogue entry with no `BuiltTool` gives the one-line refusal;
- `Core.request` for a definition naming two catalogue tools carries exactly those two schemas, with the catalogue descriptions.

## 3. Names, the `ListStore` seam, the skill, the rate and the shopping list

**Files:** new `src/autobot/agents/lists_names.py`, `src/autobot/agents/lists_store.py`, `src/autobot/agents/lists_skill.py`, `tests/agents/lists_fakes.py`, `tests/agents/test_lists_names.py`, `tests/agents/test_lists_skill.py`, `tests/kitchen/test_kitchen_lists.py`; modified `src/autobot/kitchen/operations.py`.

- **Names (TK-8).** `list_key(name)` lower-cases, collapses spaces, and drops a leading `the` and a trailing `list`. `item_key(text)` does the same without the `list` rule. `SHOPPING = "shopping"`.
- **The seam (TK-9).** `ListStore` is a protocol with the five operations of TK-7: `names()`, `create(name)`, `add(list, item)`, `remove(list, item)` and `items(list)`. Each refusal raises `ListError`, a one-line message that the runners turn into `error: …`. `FakeListStore` in `tests/agents/lists_fakes.py` keeps the lists in a dict and can count its calls.
- **The skill (TK-5).** `ListsSkill(store, kitchen, rate, clock, asker)` holds all the logic both doors call. It routes a name whose `list_key` is `shopping` to the kitchen. `list_lists` always includes `shopping` and never lists a bucket object by that name. `create_list("shopping")` says the list exists. Results are short text: `list_lists` and `read_list` give a small JSON object, and the other three give one sentence.
- **Shopping (TK-7).** The skill works out the current week: the newest `week_start` day on or before today, in the household's timezone.
  - `add_item` calls `get_or_create_week`, then `add_extra_item(text=item)`.
  - `read_list` reads that week's `extra_items` in order. It writes nothing when the week does not exist and gives an empty list.
  - `remove_item` calls a new operation, `remove_extra_item(store, asker, clock, week, text)`. It removes the first extra item whose `item_key` matches, journals it like every write (KS-16), and refuses with one line when nothing matched.
  - The `asker` source is `voice` for the keyword door and `agent` for Mother's tools (`kitchen.models.SOURCES`).
- **Rate (TK-11).** The skill uses `weather_api.RateControl` with its own file, `run/lists-calls.json`, and the two limits of its `[[skills]]` table. A call is counted once per call to `ListStore`. A shopping call is not counted, because it never leaves the NUC. A refused call is one line.

**Done when:** on `FakeListStore` and the kitchen fake store with its fake clock:
- "the Shopping List" and "shopping" are one key;
- `create_list` twice gives "already exists";
- `add_item` to an unmade list is refused;
- "Milk" removes "milk";
- the eleventh call within a minute, with `minute_limit = 10`, is refused with one line and the store sees no eleventh call;
- `add_item("shopping", "parchment paper")` puts an extra item in the current week of the seed in `tests/fixtures/kitchen/seed.json`, and `remove_item` takes it out with one journal line each.

## 4. The Cloud Storage store

**Files:** new `src/autobot/agents/lists_gcs.py`, `tests/agents/test_lists_gcs.py`; modified `src/autobot/gcp/client.py`, `tests/gcp/gcp_fakes.py`.

- The `GoogleCloud` protocol gains `list_objects(bucket, prefix)`, `get_object(bucket, name) -> (bytes, generation)` and `put_object(bucket, name, data, if_generation_match)`, where generation 0 means "must not exist". `RestGoogleCloud` implements them on `storage.googleapis.com` JSON and upload endpoints. Its existing host allow-list (`needs.allowed_hosts`) already admits only that host and the token host once a bucket is listed (GC-13). A precondition failure raises a distinct `GcpConflict`.
- `GcsListStore(cloud, bucket, prefix)` stores one object per list at `<prefix><list_key>.json`. The object holds `{"name", "items": [{"text", "added"}], "changed"}`.
  - A write reads the object's generation and writes with `if_generation_match`. On `GcpConflict` it reads again and retries once, then fails with `the list '<name>' changed while it was written; try again`.
  - `create` writes with generation 0.
  - Error lines never contain a URL, a token or a key; a test checks this against the fake's recorded URLs.
- The skill gets its `GcsListStore` from `gcp.client.connect` (GC-4) when the store is first used, not when the face starts.
- Bucket gate: while the `lists` skill's `bucket` is empty, every non-shopping operation answers `error: no lists bucket is set; only the shopping list works`. The shopping list keeps working. No local store stands in for the bucket: non-shopping lists live only in Cloud Storage (TK-9), so until the ADR is recorded they refuse with this one line. `config/autobot.toml` ships with `bucket = ""` until the ADR is recorded.

**Done when:** `test_lists_gcs.py`, run against the fake in `tests/gcp/gcp_fakes.py`, shows four things:
- a write that loses one generation race succeeds on its retry;
- one that loses twice fails with the one line;
- a host other than `storage.googleapis.com` or `oauth2.googleapis.com` is refused;
- with an empty bucket, `list_lists` gives only `shopping`.

## 5. The five tools

**Files:** new `src/autobot/agents/tools/lists_tools.py`; modified `src/autobot/agents/tools/registry.py`; extended `tests/agents/test_tool_registry.py`.

- `list_lists`, `create_list`, `add_item`, `remove_item` and `read_list` are each a `BuiltTool` with `sends_requests=True` and an `about` saying it reaches Cloud Storage as the service account, or the kitchen store for "shopping". Each factory makes a runner that checks its arguments against the catalogue parameters and calls the one `ListsSkill` that both doors share.
- One `ListsSkill` instance per face process, made lazily in `ToolContext`, so one count serves both doors and all five tools (TK-11).

**Done when:** `Core`, driven through the existing fakes with a fake local model that answers with an `add_item` tool call, shows `tool add_item: …` in the detail panel. The next request then carries the `role: tool` result, and the fake store holds the item.

## 6. The `lists` agent, the keyword door

**Files:** new `src/autobot/agents/lists_agent.py`, `tests/agents/test_lists_agent.py`; modified `src/autobot/agents/registry.py`.

- `ListsAgent(launch)` is an `Experience` with no model. It parses the forms of TK-12 with fixed patterns over the words after the command. It calls the same `ListsSkill` and responds with the two parts of AG-4: the summary in the `reflex` persona, and the list as the detail.
- A missing list gets one line naming the form "make a list called *Y*". A sentence outside the forms gets one line naming the forms. Nothing is passed to Mother.
- It measures from the start of the launch to the response. Over 1.0 s it adds one detail line (IS-4).
- Add a `BuiltAgent` named `lists` to `AGENTS` (`uses_model=False`, `sends_requests=True`).

**Done when:**
- "add milk to the shopping list" adds an extra item of the current week and speaks a one-sentence summary in the `reflex` persona;
- "add eggs to the camping list" with no such list says so and names the make form;
- "sing me a song" gives the forms line;
- in each case, the fake model records no call.

## 7. Mother carries the tools

**Files:** modified `src/autobot/config.py` (`MOTHER_PROMPT`, default `tools`), `src/autobot/agents/core.py`, `src/autobot/agents/registry.py` (Mother's `about`); new `tests/agents/test_core_tools.py`.

- Mother's default definition names the five tools. `MOTHER_PROMPT` gains the four-step lists workflow of TK-13.
- In `Core._ask`, the request given to a choice whose kind is `gemini` is `dataclasses.replace(request, tools=())`. Mother's `about` says tools are offered only on the inference server.

**Done when:** `test_core_tools.py` shows two things. With the local model up, the request carries five tool schemas. With the local model away and the chain falling to the fake Gemini, the recorded Gemini request carries none, and the `lists` agent still answers.

## 8. Google Cloud: the bucket role and the Cloud Storage step

**Files:** modified `src/autobot/gcp/needs.py`, `src/autobot/gcp/checks.py`, `src/autobot/gcp/commands.py`; extended tests under `tests/gcp/`.

- In `ROLES`, `storage.objectViewer` and `storage.objectCreator` are replaced by `roles/storage.objectAdmin` `ON_BUCKET`, with the permissions `storage.objects.get`, `list`, `create`, `delete` and `update` (TK-10, GC-8).
- The Cloud Storage step checks three things: that `storage.googleapis.com` is enabled; that each listed bucket exists, in `[gcp] region` and with uniform bucket-level access; and that the account holds the role's permissions on it. For what is missing it shows `gcloud storage buckets create gs://<b> --location=<region> --uniform-bucket-level-access` and `gcloud storage buckets add-iam-policy-binding gs://<b> --member=serviceAccount:<sa> --role=roles/storage.objectAdmin`, and writes them under `run/gcp/` as today. Nothing is run.
- The Rate limits step lists `storage.googleapis.com` as *no cap* while `[[gcp.quotas]]` holds none for it (TK-11).

**Done when:** against the fake Google Cloud with a bucket listed, a bucket with no uniform access, or one in the wrong region, or with the role missing, shows those two commands. A bucket set up in full passes the step.

## 9. The Tool editor and the Agent editor's choice

**Files:** modified `src/autobot/tui/board.py`, `src/autobot/tui/screens/main.py`, `src/autobot/tui/agent_edit.py`, `src/autobot/tui/screens/agent_editor.py`; new `src/autobot/tui/tool_edit.py`, `src/autobot/tui/screens/tools.py`, `tests/tui/test_tui_tool_edit.py`; extended `tests/tui/test_tui_board.py`.

- `board.TOOLS = "Tools"`. Panel 4 becomes (Agent editor, Tools, Agent routing, Word lists, "Reflexes, timing"), five entries, the most `MAX_ENTRIES` allows. `main.py` binds Tools to the new screen.
- `tool_edit.py`, which does no drawing, does five things:
  - lists the catalogue;
  - for one tool, gives its name, description, `about`, parameters, own settings, its skill's settings, and the agents whose `tools` name it;
  - writes a description edit to its `[[tools]]` table, and a skill setting to its `[[skills]]` table, through `config_edit` at once;
  - checks each typed argument against the parameter's type and `values`;
  - runs the tool through `build_tools` and returns the result or the one-line failure.
- `screens/tools.py` draws this in the current theme, as the Agent editor screen does (TS-13).
- `agent_edit.py` shows an agent's `tools` as a multiple choice among catalogue names and writes the list of names to that agent's `[[agents]]` table.

**Done when:** in a pseudo-terminal run with `AUTOBOT_CONFIG` pointed at a scratch copy, panel 4 shows five entries with Tools second. Opening `add_item` shows its parameters and "carried by: mother". Editing its description changes only that `[[tools]]` table in the scratch file. A try with `list = ""` against a required parameter is refused before anything runs. The logic tests cover each of these on fakes.

## 10. Tool calls in `make server-eval`

**Files:** new `server/eval/tool_calls.jsonl`, `server/tests/test_eval_tool_calls.py`; modified `server/src/autobot_server/eval.py`.

- Each line holds `messages` (typed turns; a `role: tool` result is written in where the case needs one), `tools` (the five schemas, as the catalogue gives them) and `expect`, which is `{"tool": name, "arguments": {...}}` or `{"tool": "none"}`. About 30 cases cover:
  - naming a list;
  - asking which lists exist;
  - a new list;
  - a near-miss name, where she should ask (none);
  - small talk (none);
  - a follow-up after a `list_lists` result.
- `eval.py` sends each case through `autobot_server.chat` with the tools offered. It reports the right-tool rate, the argument-validity rate against the schema, and latency as IS-26 does, in a `tool_calls` part of `run/server-eval-<model>.json`. The server runs no tool.

**Done when:** the server test, run on its fake runtime, scores a scripted perfect model at 1.0 on both rates and a model that calls `create_list` for an existing list below 1.0. `make server-eval` on `GAMEON1` prints a tool-call line.

## 11. The shipped configuration and the checks

**Files:** modified `config/autobot.toml`.

- Rewrite the `[[agents]]` comment so it no longer mentions `[[agents.tools]]`.
- Add five `[[tools]]` with `skill = "lists"`, and one `[[skills]]` `name = "lists"` with `bucket = ""`, `prefix = "lists/"`, `daily_limit = 500` and `minute_limit = 30`.
- Add the `lists` `[[agents]]` (`model = "none"`, `skill = "lists"`, `linger_seconds = 5.0`) and the `list` and `lists` `[[routes]]`, placed before `echo`.
- Add Mother's `tools`.

**Done when:** `make test`, `make lint` and `make typecheck` all pass, and `python -m autobot.listener.control status` loads the committed file without a `ConfigError`.

## 12. Choices the spec leaves open

1. **The fake `ListStore` lives in `tests/agents/lists_fakes.py`**, beside `agent_fakes.py`, as the kitchen's fakes do.
2. **Default limits are 500 a day and 30 a minute.** That covers a long conversation of tool rounds and stops a loop within a minute.
3. **Object names come from `list_key`**, so two spellings of one list cannot become two objects. The display name is kept inside the object.
4. **The rate counts only Cloud Storage calls.** The shopping list is local and costs nothing metered.
5. **The current week is made on first add.** `read_list` never writes.
6. **The `list` and `lists` routes stand before `echo`.** The new rules then win over the catch-all ones, and "lists" is never shadowed.
7. **`RateControl` is reused as it is** with its own file. It is not copied.
8. **Before the ADR, non-shopping lists refuse with one line.** They do not live temporarily in a local store under `data/`. TK-9 keeps every non-shopping list in the bucket with no local copy beside it, and a temporary local store would need migrating later.

## 13. Out of scope

- The deck writing lists. TK-9 names it only as a reason for the generation guard.
- Deleting a list.
- Tools through Gemini (TK-13).
- Any tool beyond the five lists tools.
- Writing the ADR and the documentation changes the spec lists.
- Creating the bucket or granting the role. The owner does both from the Cloud Storage step.

## Settled without asking

- **Derived (TK-1, IS-21).** The loop in `Core._run_tools` is kept as it is. Only `Seams.tools` and the request's schemas change.
- **Derived (TK-7, KS-16).** Removing a shopping item needs a kitchen operation, because only operations write the store. `remove_extra_item` is added with one journal line.
- **Derived (KS-4, `kitchen.models.SOURCES`).** A keyword-door write is journaled as `voice` and a tool write as `agent`.
- **Derived (TK-9, GC-12, GC-13).** The skill's bucket must stand in `[gcp] buckets`. Listing it is what admits `storage.googleapis.com` to the host allow-list.
- **Derived (TK-3).** The "entry with no code" refusal runs after loading, in the application, because `config.py` must not import tool code.
- **Default.** The bucket ships empty, and until it is set the non-shopping lists answer one line, because TK-9 takes effect only with the ADR.
- **Default.** `read_list` on "shopping" gives the week's `extra_items` only, not the whole derived list, as TK-7 says literally.

## Changes needed elsewhere

- **docs/decisions/0007-or-next (new ADR).** "The owner's documents may live in Cloud Storage; agent memory and state stay on the NUC", as the spec describes it. Step 4's bucket is not configured until it exists.
- **docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md.** KS-16's table gains `remove_extra_item(week, text)`, which removes the first extra item whose text matches as TK-8 compares items. KS-22 lists it among the operations that still apply to an accepted week.
- **docs/context/SCHEMA.md.** The `[[tools]]` and `[[skills]]` shapes, `tools` as names, and the list object (`name`, `items[].text`, `items[].added`, `changed`), as the spec lists.
- **AGENTS.md, ARCH.md, GLOSSARY.md, the agents, board, inference server and Google Cloud specs, CHANGELOG.md.** As the spec's own "Changes needed elsewhere" lists them.

## Open Questions

None.
