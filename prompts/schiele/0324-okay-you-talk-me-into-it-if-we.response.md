---
run: schiele/0324
at: 2026-12-08T18:40:35.394Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
template: answer
prompt-sha: c932a5c9e158
template-sha: 90976540f104
commit: 2b2ae70+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
outcome: success
usage:
  input: 31199
  output: 10509
  peak: 31199
  window: 1000000
cost: 0
---

---
type: spec
title: "Tools and skills: how Mother reaches services from the NUC"
authority: prescriptive
status: active
describes:
  - src/autobot/agents/tools/**
  - src/autobot/agents/lists*.py
  - src/autobot/agents/core.py
  - src/autobot/tui/**/tool*
  - tests/**/*tool*
  - tests/**/*lists*
  - server/eval/**
  - config/autobot.toml
provenance:
  - run: schiele/0289
    at: 2026-11-30T03:47:53.237Z
    mode: create
  - run: schiele/0290
    at: 2026-11-30T03:52:28.486Z
    mode: revise
  - written: schiele/build-the-kitchen-store-plan
    at: 2026-12-08T18:10:59Z
    mode: revise
---

# Tools and skills: how Mother reaches services from the NUC

Mother's language model runs on `GAMEON1`, but Mother herself runs on the NUC. Her conversation, her decisions and her hands (`Core` in `src/autobot/agents/core.py`) all run there, in the face's process, next to the service account's key. This spec says how she gets her hands. The inference server stays tool-blind and stateless (IS-5, IS-7, IS-21). Every tool runs on the NUC and reaches Google Cloud only through `autobot.gcp.client.connect`, as the service account (GC-4). No API server and no MCP server is added to the NUC, and calls go only one way: NUC → `GAMEON1` and NUC → Google. A **tool** is one named function that Mother's model may call. A **skill** is the code behind a group of tools, written once. The same skill may also be offered as a keyword agent, so that the common case is handled in Tier 1. The **lists skill** is the first instance. Rules TK-1 to TK-17 govern this. They build on AG-1, AG-6, AG-10, AG-11, AG-12, GC-4, GC-5, GC-6, GC-8, GC-10, GC-12, GC-13, IS-4, IS-5, IS-7, IS-17, IS-18, IS-21, IS-26, MO-7, MO-12, MO-14, CM-2, CM-8, `CN-1` and `CN-2`. Three of them depend on a new decision about the owner's documents, listed under "Changes needed elsewhere": TK-9, TK-10 and TK-11.

*Revised 2026-12-08: the kitchen store spec (`the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md`, KS-1 to KS-27) keeps its store on the NUC, and it asks two records of this spec. TK-9 records that the kitchen store is local and that the lists skill may adopt the same local store before the decision on the owner's documents is written. TK-7 records that the lists skill's "shopping" list is the kitchen store's one shopping list (KS-14). The open question "Where the lists live" cites that spec.*

## Numbered rules, each with its reason

### Where tools run

1. **TK-1. The inference server stays tool-blind and stateless. Every tool runs on the NUC.**
   - The server receives tool schemas with a chat request and reports the model's tool calls back. It never runs a tool, never holds a tool list and never keeps a result (IS-5, IS-21).
   - The NUC runs each call from `Seams.tools`, in the face's process, and sends the results back as `role: tool` messages, for at most `[server] tool_rounds` rounds in a turn. This loop is already built in `Core._run_tools`.
   - A tool that reaches Google Cloud does so only through `autobot.gcp.client.connect`, as the service account (GC-4). No tool reads a credential itself, and no tool runs as the owner.

   Reason: IS-7 keeps the one Google Cloud identity on the NUC, and IS-21 keeps the server unchanged when a tool is added. The hands sit beside the key, and the model that decides stays remote and keeps nothing.

2. **TK-2. Calls go one way only: NUC → `GAMEON1` and NUC → Google.**
   - No API server, MCP server or any other listening service is added to the NUC for tools.
   - `GAMEON1` never calls into the NUC.
   - Nothing about tools changes the address filter or the token of IS-13.

   Reason: a server on the NUC for `GAMEON1` to call would reverse the one direction of trust the project has (IS-13). It would also put the service account's identity behind a network surface and contradict IS-7 and IS-21. The tool loop is already a NUC-side loop, so no such service is needed.

### The tool seam

3. **TK-3. The tool registry is the twin of the agent registry.**
   - `src/autobot/agents/tools/registry.py` holds one `BuiltTool` per tool name. It is the twin of `AGENTS` in `src/autobot/agents/registry.py`.
   - Each `BuiltTool` carries:
     - its `name`;
     - an `about`: one paragraph, for the Tool editor (TK-14), saying what the tool's code does and what it reaches;
     - whether it sends a request off the machine;
     - a factory that makes the runner.
   - Each tool's code lives in its own module and is imported only when the tool is first made. Naming a tool loads nothing.
   - The application builds `Seams.tools` from the registry: every catalogued tool (TK-4) becomes a runner that takes its arguments and returns text.
   - A catalogue entry with no `BuiltTool` is refused when the configuration is loaded, with one line naming the entry.

   Reason: the agent registry already shows how a capability is named, described for the editor and loaded lazily. A second shape for tools would have to be learned and tested on its own. Refusing an entry that has no code stops a catalogued tool that does nothing from reaching Mother.

4. **TK-4. A top-level `[[tools]]` catalogue in `config/autobot.toml` replaces `[[agents.tools]]`.**
   - Each entry has:
     - a `name`, unique in the catalogue;
     - a `description`, which is sent to the model as the tool's description;
     - `[[tools.parameters]]` in the existing `Parameter` shape (`name`, `type` of `string`, `integer`, `number` or `boolean`, allowed `values`, `required`);
     - a `skill`, the name of the skill the tool belongs to, when it belongs to one;
     - the tool's own settings.
   - A skill's shared settings are stored once, in a top-level `[[skills]]` table, and not repeated on each of its tools. For the lists skill these are the bucket, the prefix and the two rate limits (TK-11). The `lists` agent names the same skill (TK-12). The loader refuses a `skill` that `[[skills]]` does not hold.
   - An agent's definition has `tools`, a list of names from the catalogue. The loader refuses a name the catalogue does not hold.
   - `core.tools_of` builds the chat request's tool schemas from the catalogue entries that the definition names.
   - `[[agents.tools]]` is no longer read. A file that still has it is refused with one line saying the tool moves to `[[tools]]`.

   Reason: one tool is carried by more than one agent. The lists tools are carried by Mother, and their skill is shared with the `lists` agent (TK-5). A tool declared inside one agent could not be shared, and two copies would drift apart. Settings repeated across five tool entries would drift apart the same way, so they live once in `[[skills]]`. Naming catalogue entries from an agent is how `[[routes]]` already names agents. `CONVENTIONS.md` keeps all configuration in this one file.

5. **TK-5. One skill, two doors.** A skill's code is written once, behind a seam: a protocol with a real implementation and a fake. It may be offered through two doors, and both call the same code:
   - **As tools Mother calls.** This door serves the conversational case, where she asks questions back and the owner answers across turns.
   - **As a `model = "none"` keyword agent.** It is reached by a `[[routes]]` command at cascade tier 1 (IS-17), so the common case needs no model and keeps working while `GAMEON1` is away (IS-4).

   Neither door has logic the other lacks. Each only takes words or arguments in and speaks or returns the result. Reason: a tool round costs at least two passes of the model and the service's round trip, and the keyword door costs neither. The conversational door is what lets Mother run a workflow. Code written twice would give two answers to the same request.

6. **TK-6. A tool's result is short text, and a failure is one line.**
   - A tool returns one short piece of text for the model to read. It may be a small JSON object.
   - A failure is one line beginning `error:`, as `Core._run_tools` already writes it, and it never contains a credential, a token or a request's URL.
   - Mother phrases what a tool returned in her own voice (MO-7). A tool has no voice.
   - Each result is one detail line on the face (`tool <name>: <result>`), as it is today.
   - A turn with a tool round keeps MO-12's 2.0 s first-word budget. A turn that runs over it is one detail line, not an error, as MO-12 already allows. No budget of its own is set for tool rounds, and she says nothing before the tool runs, until `make server-eval` (TK-16) measures how long a tool round takes.

   Reason: the model reads the result, and the owner hears only Mother. `CONVENTIONS.md` makes every failure one line, and the weather lookup already keeps its key out of every error (AG-6). A tool round costs two model passes and a Cloud Storage round trip, and a budget cannot be set sensibly before it is measured.

### The lists skill

7. **TK-7. The lists skill has five tools: `list_lists`, `create_list`, `add_item`, `remove_item` and `read_list`.**

   | Tool | Arguments | Does |
   | --- | --- | --- |
   | `list_lists` | none | gives the names of every list |
   | `create_list` | `name` | makes an empty list; refuses a name that already exists, and says it exists |
   | `add_item` | `list`, `item` | adds the item to the named list; refuses a list that does not exist |
   | `remove_item` | `list`, `item` | removes the item from the named list; says so when it was not there |
   | `read_list` | `list` | gives the list's items, in the order they were added |

   No tool deletes a list. The tools themselves enforce the rule "existing → manage, new → create": `create_list` cannot duplicate a list, and `add_item` cannot invent one. Reason: these are the five the owner named. Putting the refusals in the code rather than in the prompt means a confused model cannot make two lists with one name, or write into a list that was never made.

   The "shopping" list is not a list of this skill's own. It is the kitchen store's one shopping list (KS-14): `add_item` and `remove_item` on it write the current week's `extra_items`, through the kitchen store's operations (KS-16), and `read_list` reads them. "Add parchment paper to the list" and "add X to the shopping list" both add an extra item of the current week. Reason: the household has one shopping list, and two lists called "shopping" would drift apart (TK-4's reasoning).

8. **TK-8. List names are compared as they are spoken.**
   - Two names are the same list when they match after these steps:
     - lower-casing;
     - collapsing spaces;
     - dropping a leading "the" and a trailing "list".

     So "the Shopping List" and "shopping" are one list.
   - A list keeps the name it was created with, for display.
   - Items are compared the same way, without the "list" rule, so "Milk" removes "milk".

   Reason: names arrive through speech-to-text, which drops and changes capitals and articles, and the owner says "the shopping list" as often as "shopping". Comparing names this way stops one spoken list from turning into three written ones.

9. **TK-9. `ListStore` is the skill's seam, and its Cloud Storage implementation keeps the lists in one bucket.**
   - `ListStore` is a protocol with the five operations of TK-7.
   - **The Cloud Storage implementation** speaks to `storage.googleapis.com` over HTTPS, as the service account (GC-4), in one bucket named in `[gcp] buckets` (GC-12).
     - Each list is one object.
     - A write never overwrites a change it did not read: it is conditional on the object's generation. When the condition fails, the write re-reads the list and tries once more, then fails with one line.
     - It refuses any host but `storage.googleapis.com` and Google's sign-in host (GC-13).
   - **A fake implementation**, in memory, serves the tests (TK-17).
   - The object's shape is defined in `SCHEMA.md`.
   - **The bucket is the source of truth.** It is the only copy of the lists the skill owns. No local file is kept beside it, and no change is written to a second place.

   Reason: the owner wants the lists kept in Cloud Storage, which is already configured, and keeping the store behind a protocol is what TK-5 asks for. Two doors and the deck can write the same list close together. A write conditional on the generation is the store's own guard against one of them losing the other's item. This rule takes effect once the decision listed under "Changes needed elsewhere" is recorded.

   The kitchen store is local: JSON documents under `data/kitchen/` on the NUC, behind its own `KitchenStore` protocol, under the kitchen store spec (KS-1, KS-5). It is agent state, so it does not wait for that decision. The "shopping" list lives there (TK-7), and the other lists live in the bucket.

10. **TK-10. The service account holds `roles/storage.objectAdmin` on that bucket only.**
    - The role is granted on the lists bucket, never on the project (GC-6). It replaces `roles/storage.objectViewer` and `roles/storage.objectCreator` on that bucket.
    - The permissions GC-8 tests on the bucket gain `storage.objects.delete` and `storage.objects.update`.
    - The Cloud Storage step checks three things and shows the `gcloud` commands that fix what is missing, for the owner to run (GC-2, GC-12):
      - that `storage.googleapis.com` is enabled;
      - that the bucket exists, in `[gcp] region` with uniform bucket-level access;
      - that the account holds the role.

    Reason: a list is rewritten in place and must be deleted and replaced, which the two narrower roles do not allow. Granting the role on one bucket keeps it from touching any other object in the project. The owner, not autobot, makes every change in Google Cloud (GC-2).

11. **TK-11. The lists skill controls its own rate.**
    - It counts its calls to Cloud Storage in the pattern of `weather_api.RateControl`: the moments of its calls are kept in a file under `run/`, and a call past the minute limit or the daily limit is refused with one line (AG-6).
    - The two limits are settings of the skill, kept once in its `[[skills]]` table (TK-4) and edited in the Tool editor (TK-14).
    - One count serves both doors and all five tools, so the limit holds whichever way the owner asks.
    - The skill's control is the first line of defence. GC-10's caps in Google Cloud are the backstop: a Cloud Storage cap goes in `[[gcp.quotas]]` when the owner wants one, and until then the Rate limits step shows the API as having *no cap*.

    Reason: the owner puts a rate control on every metered service an agent calls (AG-6, GC-10). A model that loops on tool calls is exactly what a per-minute limit stops. Tool rounds are already capped per turn by `[server] tool_rounds`, but nothing caps them across turns.

12. **TK-12. The `lists` agent is the keyword door.**
    - **The agent.** A `[[agents]]` definition `name = "lists"` with `model = "none"`. Its routes are `[[routes]]` `command = "list"` and `command = "lists"`.
    - **The sentence forms.** It understands a small fixed set and calls the skill (TK-5):
      - "add *X* to [the] *Y* list";
      - "remove *X* from [the] *Y* list";
      - "read [me] [the] *Y* list";
      - "what lists" or "my lists";
      - "make a list called *Y*" or "new list *Y*".
    - **A missing list.** It never creates a list it was not asked to make. Adding to a list that does not exist says so and names the "make a list" form.
    - **Anything else.** A sentence outside the forms is answered with one line naming the forms. It is not passed to Mother.
    - **Its answer** is the two parts of AG-4, spoken as `reflex` (MO-7), with the list in the detail panel.
    - **Budget.** It falls under IS-4's 1.0 s budget for a keyword-routed local answer. A slower answer is one detail line, not an error.

    Reason: "autobot, add milk to the shopping list" is the case the owner will say most, and TK-5 keeps it in Tier 1. A misheard name that silently made a new list would be worse than one line asking him to make it. Passing a sentence that did not parse to Mother would spend a model call the owner did not ask for (MO-15).

13. **TK-13. Mother carries the five tools and runs the lists workflow.**
    - Her definition's `tools` names the five tools of TK-7.
    - Her prompt, edited in the Agent editor (AG-10), describes the workflow:
      1. When the owner asks her to keep or manage a list, she asks which list, unless he has already named one.
      2. She calls `list_lists`.
      3. A name that matches an existing list is managed. A name that matches none is created with `create_list`.
      4. When the name is close to an existing one but not the same, or she cannot tell, she asks before she acts.
    - She may also offer the list of lists when asked.
    - Her tool calls are made from the NUC, as TK-1 says, and her answers are in her voice (MO-7).
    - **No tools through the Gemini fallback.** Tools are offered only on the inference server's path. `AdkModel.chat` in `gemini.py` is given none, so with `GAMEON1` away Mother cannot manage lists, though the `lists` agent still can.

    Reason: this is the workflow the owner described: "give me a list of lists", "which list would you like me to maintain", manage it if it exists, make it if it is new, and ask when unsure. TK-7's refusals mean the prompt can guide her without being the only guard. The owner wants to see how much the local model can do before reaching for a cloud model, the keyword door covers the server being away, and a Gemini tool round is a billed call on an uncapped API (GC-10).

### Management

14. **TK-14. The Tool editor is the Tools entry of the configuration board's 4 Agents panel.**
    - **Where.** The **Agents** panel (CM-2) gains a fifth entry, **Tools**, after **Agent editor**. The panel then holds five entries, the most CM-8 allows.
    - **What it shows, for each catalogue entry:**
      - its name, its description and its `about` (TK-3);
      - its parameters;
      - its settings;
      - which agents carry it.
    - **What it edits.** It edits the description and the settings. Each edit is written at once to the entry's `[[tools]]` table, or, for a skill's shared settings, to its `[[skills]]` table (TK-4). Parameters are shown and not edited here, because the code reads them.
    - **Try.** It runs the selected tool with arguments the owner types, each checked against the parameter's type and values. It runs as Mother's call would, against the real store, as the service account. The result, or the one-line failure, is shown on the screen.
    - **No code.** It does not edit a tool's code, as AG-10 does not edit an agent's.

    Reason: the owner wants a management interface for everything, and the tools had none. CM-8 asks every spec that adds a screen to name its panel. A try against the fake would prove nothing about the bucket, and the owner types each argument himself.

15. **TK-15. The other screens show tools where they already show what tools touch.**
    - **Agent editor.** It shows an agent's `tools` as a choice among the catalogue's names and writes the choice to the agent's `[[agents]]` table (AG-10).
    - **Google Cloud, Cloud Storage step.** It checks the bucket, the API and the role, and shows the `gcloud` commands, as TK-10 says. The owner runs them, and autobot never does (GC-2).
    - **The inference server console.** It shows nothing about tools, and nothing about tools is configured on `GAMEON1`.

    Reason: an agent's tools are part of its definition (AG-1). The bucket is part of the Google Cloud setup, which already has a step for it. IS-21 keeps the server tool-blind, so there is nothing there to manage.

### Evaluation and constraints

16. **TK-16. `make server-eval` measures tool calls.**
    - A labelled tool-call set is committed under `server/eval/`. Each case is a typed conversation with the tools offered, and is labelled with the tool call that should follow, or with none.
    - The evaluation measures:
      - whether the right tool was called, or none;
      - whether the arguments validate against the tool's parameters;
      - latency, as IS-26 measures it.
    - Tool results inside a case are written into the set. The server runs no tool even during evaluation.
    - The utterances are typed, with no owner audio (TS-5).

    Reason: IS-26 measures routing JSON, not tool-call validity, and the lists workflow depends on the model calling the right tool with valid arguments. `qwen3:8b` has not been measured at that. Without a measurement, a failing conversation would look like a bug in the NUC's code.

17. **TK-17. No new audio path, tests on fakes, and the NUC-only rules unchanged.**
    - **Speech.** Nothing here sends audio anywhere. Tools take and return text. Mother hears through the listener's transcripts and speaks through the existing voices (`CN-1`, `CN-2`, AG-12).
    - **Tests.** The registry, the catalogue's loading and refusals, the name comparison, the skill, both doors, the rate control and the Tool editor's logic live in modules that do no drawing. They are tested against the fake `ListStore`, the fake Google Cloud of `tests/gcp/gcp_fakes.py` and the fakes of `tests/agents/agent_fakes.py`, with no network and no key (AG-12, GC-13).
    - **Hosts.** The tools run where the face runs, which is the NUC. No new hostname check is added, and every existing one stands as it is (TS-11).

    Reason: the constraints and the testing conventions hold for tools as for every agent, and `AGENTS.md` keeps tests away from Google Cloud and from every credential.

## Settled without asking

- **Derived (IS-21, `core.py`).** The tool loop on the NUC is already built (`Core._run_tools`, `[server] tool_rounds = 3`), and `Seams.tools` ships empty. This spec adds what fills it, not the loop (TK-1, TK-3).
- **Derived (GC-12, GC-5).** `storage.googleapis.com` joins the APIs step once `[gcp] buckets` lists a bucket. GC-5 already says so, so TK-10 needs no new API rule.
- **Derived (CM-8).** Tools is the Agents panel's fifth entry, which CM-8 permits without a revision of the board spec (TK-14).
- **Derived (MO-7).** The keyword door speaks as `reflex` and Mother's tool answers are in her voice (TK-6, TK-12).
- **Default.** `roles/storage.objectAdmin`, which you named, replaces the two narrower bucket roles on the lists bucket. The bucket uses uniform bucket-level access, so the role's object-ACL permissions have no effect there (TK-10).
- **Default.** No tool deletes a list, because the five you named don't include one (TK-7).
- **Default.** List and item names are compared after lower-casing, collapsing spaces, and dropping a leading "the" and a trailing "list" (TK-8), because names arrive through speech.
- **Default.** Writes to Cloud Storage are conditional on the object's generation and retried once (TK-9), because two doors and the deck can write the same list.
- **Default.** The `lists` agent's sentence forms, its refusal to create a list it wasn't asked for, and its not passing unparsed sentences to Mother (TK-12).
- **Default.** The Tool editor edits descriptions and settings, not parameters, and its try runs against the real store (TK-14).
- **Default.** The evaluation set's tool results are written into each case (TK-16), because the server runs no tool.

## Changes needed elsewhere

- **docs/decisions/ (new ADR).** "The owner's documents may live in Cloud Storage; agent memory and state stay on the NUC." It numbers after the ADRs other specs have reserved (0007, 0008 and Mother's). It records that lists are the owner's documents, not agent state, so ADR 0002, AG-11 and AGENTS.md "What not to touch" still hold for memory and state. ADR 0002 itself is not edited.
- **AGENTS.md.** In "What not to touch", the agent-memory line points to the new ADR for the owner's documents. Describe the tool seam: the registry under `src/autobot/agents/tools/`, the `[[tools]]` catalogue, the lists skill and its fake store. Add the `lists` agent, and the Tools entry of the 4 Agents panel.
- **docs/context/SCHEMA.md.** Add the `[[tools]]` entry (`name`, `description`, `[[tools.parameters]]`, `skill`, settings), the `[[skills]]` table (a skill's shared settings, named by its tools and by the `lists` agent), the agent field `tools` as names from the catalogue, and the shape of a list object in the bucket (its name, items and when it changed). Remove `[[agents.tools]]`.
- **docs/context/ARCH.md.** Add the tool seam: the registry, `Seams.tools`, the `ListStore` seam, and the two one-way paths, NUC → `GAMEON1` and NUC → Google.
- **docs/context/GLOSSARY.md.** Add "tool", "skill", "tool catalogue", "Tool editor" and "list".
- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** AG-1: the definition gains `tools`, names from the catalogue. AG-10: the editor shows `tools` as a choice. AG-12: the face's connections gain the lists skill's calls to `storage.googleapis.com`, and configuration mode gains the Tool editor's try. The agent list gains `lists`.
- **docs/specs/active/autobot-configuration-board-SPEC.md.** CM-2: the Agents panel's entries become Agent editor, Tools, Agent routing, Word lists, "Reflexes, timing".
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** IS-26 gains the labelled tool-call set and its measures (TK-16). IS-21 says that tools are declared in the `[[tools]]` catalogue and named by agent definitions.
- **docs/specs/active/autobot-google-cloud-configuration-screen-SPEC.md.** GC-6: `roles/storage.objectAdmin` on the lists bucket replaces the two narrower roles there. The table is also carried by `src/autobot/gcp/needs.py`. GC-8: the bucket's permissions gain `storage.objects.delete` and `storage.objects.update`. GC-12: "Nothing stores state there yet" becomes "the lists skill stores the owner's lists there", citing the new ADR. GC-13: configuration mode's connections gain the Tool editor's try.
- **CHANGELOG.md.** Under Unreleased, record the tool registry, the `[[tools]]` catalogue, the lists skill and agent, the Tool editor and the tool-call evaluation set.

## Open Questions

None at present.
