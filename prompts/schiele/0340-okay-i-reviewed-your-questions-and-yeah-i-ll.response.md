---
run: schiele/0340
at: 2026-12-09T18:27:24.164Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
template: answer
prompt-sha: ff6ddb335d45
template-sha: 90976540f104
commit: 6d93a23+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
outcome: success
usage:
  input: 32316
  output: 16805
  peak: 32316
  window: 1000000
cost: 0
---

---
type: spec
title: "The kitchen skill: Mother plans the week and keeps the pantry"
authority: prescriptive
status: active
describes:
  - src/autobot/agents/kitchen.py
  - src/autobot/agents/tools/kitchen*.py
  - src/autobot/kitchen/planning.py
  - tests/agents/*kitchen*
  - tests/kitchen/*planning*
  - server/eval/**
  - config/autobot.toml
provenance:
  - run: schiele/0295
    at: 2026-12-08T16:56:20.092Z
    mode: create
  - run: schiele/0296
    at: 2026-12-08T17:11:50.662Z
    mode: revise
  - written: schiele/revise-the-kitchen-skill-spec
    at: 2026-12-09T17:16:34Z
    mode: revise
---

# The kitchen skill: Mother plans the week and keeps the pantry

The kitchen skill is the second of three kitchen specs. The first, the kitchen store (KS-1 to KS-27), is the domain and its store under `data/kitchen/`; this one puts that domain behind two doors (TK-5): a set of tools Mother calls, and a `model = "none"` keyword agent named `kitchen` that answers the common sentences with no model at all. Both doors call `autobot.kitchen` in-process in the daemon (DK-3), and every write goes through the domain operations of KS-16, so a restriction is refused by code and never by a prompt alone. It settles that no hosted planning model is added: Mother on the home model (`local`, IS-18) is the planner, planning does not fall back to `gemini` (KA-2), and the code makes planning tractable for an 8B model by computing the candidates so that the model chooses and explains rather than searches. It depends on the kitchen store spec and on the tools spec's registry and catalogue (TK-1 to TK-6), which are built. The third kitchen spec, the kitchen pages (KW-1 to KW-25), is built too and starts Mother's turns from a page; it is not this one. Rules KA-1 onward govern it. They build on AG-2, AG-4, AG-10, AG-12, AG-13, DK-3, DK-10, DK-30, IS-4, IS-17, IS-18, IS-21, IS-26, MO-7, MO-12, MO-27, TK-1 to TK-6, TK-12, TK-13, TK-16, KS-4 to KS-6, KS-10, KS-13 to KS-23, KW-4, KW-6, KW-18, `CN-1` and `CN-2`.

*Revised 2026-12-09, before the plan is made from it. Two rules were brought in line with what has been built since: KA-2 no longer has planning fall back to `gemini`, because TK-13 as built offers tools on the inference server's path only, so with `GAMEON1` away Mother says she cannot reach the kitchen rather than plan without tools; and KA-13 no longer tags every write through Mother `voice`, because the kitchen pages (KW-4, KW-6) start turns of hers that are `web` or `display`: the tag is the session's, named by the client that started it.*

## Numbered rules, each with its reason

### One skill, two doors, in the daemon

1. **KA-1. The kitchen skill is one skill with two doors, and both call `autobot.kitchen` in-process.**
   - **The skill's code** is the operations of KS-16 and the views of KS-13, plus the candidate computation of KA-6, all in `src/autobot/kitchen/`. Neither door adds a check, a write or a rule of its own: each only takes words or arguments in and returns or speaks the result (TK-5).
   - **The tool door** is the catalogue entries of KA-3, backed by `src/autobot/agents/tools/kitchen.py`, one `BuiltTool` per tool in the registry (TK-3).
   - **The keyword door** is the `kitchen` agent of KA-9, in `src/autobot/agents/kitchen.py`.
   - **Where they run.** Both run in the daemon (DK-3), which holds the one open `KitchenStore` (KS-6). A tool is run by `Core._run_tools` from `Seams.tools` (TK-1); the keyword agent runs as any agent of the daemon's sessions does.
   - **No HTTP between Mother and the store.** Nothing of the kitchen is served, and no request is made, between the model's turn and the store: the tool call arrives from `GAMEON1` as a message in the chat response (IS-21), and the daemon runs it as a Python call (TK-2).

   Reason: TK-5 asks that a skill be written once and offered twice, so that "what's for dinner" needs no model and keeps working while `GAMEON1` is away (IS-4), while Mother can run the planning workflow across turns. TK-2 keeps the one direction of trust, NUC → `GAMEON1`; a kitchen API on the NUC for a model to call would reverse it and would put the house's data behind a network surface. The daemon is where the store is open and where every session already runs (DK-3, KS-6).

2. **KA-2. No hosted planning model is added. Mother on the home model is the planner, planning does not fall back to `gemini`, and the code computes what the model chooses from.**
   - The planner is Mother, whose `model` is `local` (IS-18). No new agent, model, API or endpoint is added for planning, and her definition is not changed for it: her `fallback` stays as it is for conversation.
   - **The kitchen needs `GAMEON1`.** The kitchen tools, like every tool, are offered on the inference server's path only (TK-13): a `gemini` choice in Mother's chain is asked without them. So a kitchen request of Mother's, planning, a pantry question or a change to a slot, is answered only while the home model answers. While `GAMEON1` is away, has no model loaded or stops answering, Mother says in one line that she cannot reach the kitchen now, writes nothing, and names no dish, level or slot from memory: her Gemini turn is told that her tools are unavailable, and her prompt (KA-11) tells her to say so and stop. A turn that is known to be a kitchen turn before any model is asked, the page's `plan` of KW-6, is failed by the daemon with the same one line and spends no model call at all. The keyword door (KA-9) keeps working through it, as a `none` agent does.
   - Every search over the recipe library is done by code (KA-6): filtering by restrictions, cuisine, effort and ratings is not asked of the model. The model is given a short list of candidates for one slot and asked to choose one and say why in one line.
   - The model never sees the whole library, the whole pantry history or the whole journal: it sees the context of KA-4, sized to fit.

   Reason: `qwen3:8b` at 8k tokens of context (`[server] llm_context`) cannot be asked to hold fifteen recipes, five people's restrictions and seven nights' attendance and search them without error, and a wrong recipe on a restricted night is a medical matter. A candidate-first design makes the model's job a choice among a handful that the code has already made safe, which an 8B model does well, and keeps the one Google Cloud identity and the one local model as the only models autobot has (IS-7, GC-4). The owner's call on the fallback is that Gemini is not used for the kitchen yet: a model with no tools that answered "what's for dinner" or "plan my week" would be guessing at the house's data, and a guess that sounds like Mother is worse than one honest line. Giving Gemini the kitchen tools would amend TK-13 and bill an uncapped API (GC-10) for every refusal round; that door is left shut until the home model has been measured (KA-18). Whether `qwen3:8b` plans a whole week acceptably this way is measured, not assumed.

### The tools

3. **KA-3. The kitchen tools are entries of the `[[tools]]` catalogue, run by `Core._run_tools`.** Each is a `[[tools]]` entry (TK-4) with its `description` and `[[tools.parameters]]`, and a `BuiltTool` in the registry (TK-3). Each result is short text or a small JSON object, and a failure is one line beginning `error:` (TK-6).

   | Tool | Arguments | Does | Writes |
   | --- | --- | --- | --- |
   | `get_week_context` | optional `week` (a `start_date`; default the current week) | The context of KA-4. | no |
   | `search_recipes` | optional `cuisine`, `effort`, `source`, `text` | Recipes matching every given filter, by name, with `cuisine_tags`, `effort`, `source` and a rating summary. At most ten. | no |
   | `propose_alternatives` | `date`, optional `n` (default 3, at most 5) | The candidates of KA-6 for that night. | no |
   | `set_slot` | `date`, `kind`, optional `recipe`, `rationale`, optional `servings` | `set_slot` of KS-16, with KS-17 and KS-18. | yes |
   | `swap_slots` | `date_a`, `date_b` | `swap_slots` of KS-16. | yes |
   | `add_experiment_recipe` | `name`, `cuisine_tags`, `effort`, `servings_base`, `ingredients`, `steps`, optional `trigger_tags` | `add_experiment_recipe` of KS-19. | yes |
   | `add_extra_item` | `text`, optional `is_produce` | `add_extra_item` of KS-16 on the current week. | yes |
   | `set_pantry_level` | `ingredient`, `level` | `observe_pantry` of KS-21, through resolution (KS-20). | yes |
   | `pantry_query` | optional `ingredient` | With an ingredient: `pantry_status` of KS-15, with its age. Without: every item whose newest observation is below target (KS-14), with each one's age. | no |
   | `explain_plan` | optional `week` | The seven slots with `kind`, `recipe`, `servings`, `locked` and `rationale`, the attendance of each night, and the week's `status`. | no |

   Every argument is validated against the entry's parameters before the operation is called, as `Core._run_tools` already does, and a `level` is one of KS-11's six. Reason: TK-4 makes the catalogue the one place a tool is declared, so that Mother's definition names them and the Tool editor (TK-14) shows them. The split between tools that write and tools that do not is what KA-7 and KA-13 lean on: a tool that writes is journaled and confirmed; one that reads costs nothing to call again.

4. **KA-4. `get_week_context` is one compact view, sized to fit `[server] llm_context`.** It gathers, for the week named:
   - the week's `goals` (KS-12);
   - the attendance of each night (KS-14), by `display_name`;
   - the seven slots as `explain_plan` gives them;
   - for each person eating that week: `restrictions`, `dislikes` and `likes` (KS-8);
   - the pantry items below target, each with its level and age (KS-14, KS-15);
   - the ratings of the last four weeks, as recipe, `thumbs` and `person` (KS-10).

   It is returned as one JSON object no longer than a quarter of `[server] llm_context` in tokens, counted as four characters a token. When it would be longer, it is trimmed in this order until it fits: ratings older than two weeks, then `likes`, then the people not eating that week, then the pantry list beyond its first twenty items; the goals, the attendance, the slots and the `restrictions` of every attendee are never trimmed. Reason: a model with 8k tokens of context must read the context, the tools' schemas, the conversation and its own answer in that budget (IS-19 trims the conversation already). Restrictions are what KS-17 guards and attendance is what decides them, so those are the last things to go; ratings and likes are what the model can do without.

5. **KA-5. Every write goes through the operations of KS-16, and the prompt is never the only guard.** A kitchen tool that writes calls exactly one operation, with the session's `source`, `person` and `device` (KA-13), and returns the operation's result or its one-line refusal. The tool itself checks nothing of the domain and bypasses nothing: a locked slot (KS-17), a restriction (KS-17), an accepted week (KS-22), a low-confidence ingredient (KS-20) are refused by the operation, and the refusal, which names the slot, or the recipe, the person and the tag, or the candidates, is what the model reads. Mother's prompt tells her the rules (KA-11) so that she rarely meets a refusal, and when she does she reads it and acts: another candidate, a question to the owner, or an admission. Reason: the outside draft's "validation is enforced server-side, not by prompt" is the right line, and KS-16's reason already says why: a confused model, a mistyped page and a misheard sentence all meet the same refusal. A refusal with a reason the model can act on is what turns a guard into a step of the workflow instead of a dead end.

6. **KA-6. `propose_alternatives(date, n)` is computed by code, returns candidates and writes nothing.** It lives in `src/autobot/kitchen/planning.py`, a derived computation in the sense of KS-13, and:
   - takes the recipes of KS-10 and, in order, **excludes** any recipe whose `trigger_tags` share a tag with the `restrictions` of anyone in `attendance(week, date)`; any recipe with a `cuisine_tag` in the week's `cuisines_no`; any recipe already planned in another `cook` slot of the same week;
   - **ranks** the rest: first those whose `effort` matches `effort_by_day` for that day (when set), then those with a `cuisine_tag` in `cuisines_yes`, then by rating (thumbs up minus thumbs down from this week's attendees, then from anyone), then `family` before `experiment`, then by name;
   - **returns** the first `n` as a JSON list, each with `name`, `cuisine_tags`, `effort`, `source`, its rating summary, and a `notes` list naming any dislike of an attendee the recipe meets (KS-18) and any `chips` of the week it answers to ("use up chicken" when an ingredient matches);
   - returns an empty list with one line saying why when nothing passes the exclusions.

   It never writes, never calls a model and never chooses: the choice is the model's (KA-11) and the write is `set_slot`'s. Reason: this is the computation that makes KA-2 true. The exclusions are the hard rules, done once in code where they are tested; the ranking is advice the model may weigh against what the owner said this week; the `notes` are what lets the model's one-line rationale say something true ("Sam's not keen on fish, but he's away Tuesday"). Keeping it in `autobot.kitchen` keeps it free of the model and the daemon (KS-27), so it is tested on the fake store with a fixed clock.

7. **KA-7. A tool's result is short, and a failure is one line.** A reading tool returns at most the sizes KA-3 and KA-4 give. A writing tool returns one short line saying what was written ("Tuesday: tacos, 4 servings") or the operation's refusal. No result carries a journal line, a file path, a version number or a person's `[[devices]]` MAC. Each is one detail line on the face (`tool <name>: <result>`), as TK-6 has it. Reason: the model reads the result and the owner hears only Mother; a result that carried the journal would spend the context budget on what the model cannot use.

8. **KA-8. Mother carries the kitchen tools.** Her definition's `tools` names the ten tools of KA-3, beside the lists tools of TK-13. Reason: TK-4 makes an agent's tools a list of catalogue names, and Mother is the conversational door.

### The keyword door

9. **KA-9. The `kitchen` agent is the keyword door.**
   - **The agent.** A `[[agents]]` definition `name = "kitchen"`, `model = "none"`, `voice = "reflex"` (the default, MO-6), `listening = true`.
   - **The routes.** Three `[[routes]]` entries, `command = "dinner"`, `command = "pantry"` and `command = "kitchen"`, each `agent = "kitchen"`. Each carries `examples`, phrases in the shape of KA-10's forms, for cascade tier 2 (IS-17), so that "we're out of cumin", which contains no command, still reaches the door on the NUC's embedding model.
   - **On the tree.** One node under the root, reached by three edges labelled with the three commands (AG-2).
   - **Budget.** It falls under IS-4's 1.0 s for a keyword-routed local answer; a slower answer is one detail line.
   - **While `GAMEON1` is away.** It works unchanged: cascade tiers 1 and 2 are the NUC's (IS-4, IS-17), and the agent calls no model.

   Reason: TK-5's keyword door is for the common case, and "what's for dinner" and "we're out of milk" are the sentences the kitchen will hear most. Three commands, not one, because a person says "dinner" or "pantry" far more readily than "kitchen", and tier 2 examples catch the sentences that say neither. A `none` agent is what IS-4 promises keeps working with the server off.

10. **KA-10. The keyword door understands a small fixed set of forms, and passes nothing it cannot parse to Mother.**

    | Form | Calls | Answer |
    | --- | --- | --- |
    | "what's for dinner" (also "what is for dinner", "what are we having") | tonight's slot of the current week | The recipe, or the slot's kind in words ("eating out tonight", "nothing planned yet"). |
    | "we're out of *X*" | `observe_pantry(X, "out")` | KA-13's one line. |
    | "we're low on *X*" | `observe_pantry(X, "low")` | KA-13's one line. |
    | "halfway through *X*" | `observe_pantry(X, "half")` | KA-13's one line. |
    | "how much *X* do we have" | `pantry_status` of the resolved *X* | The level and the age ("about a quarter, as of October 12", KS-15), or "never tracked". |
    | "what are we low on" | items below target (KS-14) | The names, up to eight, with "and *n* more" past that. |
    | "add *X* to the list" | `add_extra_item(current week, X)` | KA-13's one line. |
    | "we're eating out *day*" | `set_slot(date of day, "eat_out")` | KA-13's one line; the refusal when the slot is locked. |
    | "undo that" | `undo(device)` (KS-23) | What was reverted, in one line, or "nothing to undo". |

    - *X* and *day* are taken from the words that follow the form's fixed part; a *day* is a weekday name, "tonight", "tomorrow" or a date, resolved in the household's timezone (KS-7) to a date of the current week; a date outside the current week is refused in one line.
    - **Matching** is on the transcript lower-cased with spaces collapsed, allowing the wake phrase and a route command before the form ("autobot, pantry, we're out of cumin" and "autobot, we're out of cumin" both work).
    - **Anything else** is answered with one line naming two or three of the forms. It is not passed to Mother, and it spends no model call.
    - **Its answer** is the two parts of AG-4, spoken as `reflex` (MO-7): the summary is the one line, and the detail is the item or the slot as text (DK-30 `text`), tonight's dinner being the full slot with its rationale.

    Reason: a fixed set is what a `none` agent can honour and what a test can cover whole. TK-12's `lists` agent set the pattern: a sentence that did not parse must not be passed on, because that would spend a model call the owner did not ask for (MO-15's reasoning), and "I didn't follow; try 'we're out of' or 'how much do we have'" tells him what will work. "undo that" is here because a misheard pantry word is the most likely mistake, and the fix should cost one sentence.

### Mother's prompt fragment and workflow

11. **KA-11. Mother's prompt gains a kitchen fragment, edited in the Agent editor.** Her `prompt`, in her `[[agents]]` table (AG-10), gains a part on the kitchen that says, in her register (MO-19):
    - plan from the family library first: prefer `source = "family"` recipes, and a recipe not in the library is added with `add_experiment_recipe` and planned as an experiment, never written into a slot as if it were known;
    - never move a locked slot, and never ask to;
    - give a one-line rationale with every `set_slot`, in plain words, saying why that night got that dish (the candidate's `notes` are what the line is made from);
    - when `set_pantry_level` or `add_extra_item` returns KS-20's candidates instead of writing, ask the owner which he meant ("garlic powder or garlic salt?") and call again with his answer; never pick one;
    - answer a pantry question with the observation's level and its age, as `pantry_query` gives them, and never state a level without saying how old it is;
    - when a tool refuses, say what was refused and why in one sentence, and offer the next candidate or ask;
    - when her tools are unavailable (KA-2), say so in one line and stop: never plan, name a dish or state a pantry level without the tools.

    The fragment is text in the definition, as TK-13's lists workflow is; the rules it states are KS-17 to KS-21's, which hold whether or not the prompt says them (KA-5). Reason: the prompt is where the model learns the house's habits and the order of its work, and the Agent editor is where the owner tunes it (AG-10). The restriction and lock rules are in the code; the prompt's job is to keep Mother from meeting the refusals, and to make her rationale and her pantry answers say true things in the owner's words.

12. **KA-12. "Plan my week" is one workflow of four steps.** When the owner asks Mother to plan the week, the days ahead or the open nights, by voice or from the planner's Make my week (KW-6), her prompt directs this order, on the home model only (KA-2):
    1. `get_week_context`, once;
    2. for each slot that is `cook` with no `recipe` and not `locked`, `propose_alternatives(date)`, once per slot;
    3. for each such slot, `set_slot(date, "cook", <the chosen candidate>, <one-line rationale>)`;
    4. `explain_plan`, once, which is what she speaks from (KA-16).

    A slot that is locked, or already has a recipe, or is `leftovers`, `eat_out` or `not_home`, is left alone unless the owner names it. A `set_slot` refusal is answered by the next candidate of that slot's list, and after the list is exhausted the slot is left open and she says so. The workflow fits within `[server] tool_rounds` rounds a turn by batching: the model may call several tools in one round, and a week with seven open slots is at most four rounds (context, proposals, writes, explanation); a week that needs more is finished in a following turn, which the prompt tells her to say. `[server] tool_rounds` is 3 today, so the round count is a budget the plan must measure (KA-18).

    **The first word.** A planning turn is up to four tool rounds, each two model passes, which will not meet MO-12's 2.0 s to Mother's first word. So her prompt has her speak one short line before the tools run ("Let me look at the week."), and the rest of the turn is counted as detail lines over budget, as MO-12 already allows. The planning turn has no budget of its own until `make server-eval` reports the rounds and the time; a budget is written when there is a number to write.

    Reason: this is the owner's flow, and it is the shape that makes an 8B model's planning tractable: the model never searches, it chooses from a short list per night and writes one slot at a time, so a wrong choice is one refused call and not a rewritten week.

### Confirmation and undo

13. **KA-13. Every write is tagged with its session's `source`, person and device, and a write in a spoken session is confirmed aloud in one short line.**
    - **The tag is the session's.** Every session has one `source` for its life, named by the client that started it, the parent of whatever happens in it: `voice` for a session the listener started, in the room or on a device the deck admitted; `web` for a session the planner started with Make my week or Ask (KW-6); `display` for a write from the display (KW-4). A write through either door calls its operation with that `source`, `person` = the session's person (the `[[devices]]` entry's `person` for a device, the household's `owner` for the room; DK-10, KS-7) and `device` = the session's key (`room`, or the device's MAC; KS-4). A write through Mother's tools carries the same three: Mother is the asker's voice, not an `agent` source of her own, and which model answered changes nothing. The channel does not choose the tag: a sentence spoken into a `web` session's turn, were there one, would still be `web`, and a line Mother speaks in a `voice` session is still `voice`. KS-4's five values are not added to here.
    - **The face.** The face (`python -m autobot.tui`) and the room both start sessions through the listener, so both are `voice`, and the journal line's `device` key tells them apart. A value of its own for the face is added to KS-4's list, and to `SOURCES`, when a write made from the face needs to be told from one made in the room.
    - **The confirmation.** In a spoken session, after the operation returns, the door speaks one short line naming what was written and no more: "Garlic powder, half." "Tuesday: tacos." "Parchment paper, on the list." From the keyword door it is the summary of AG-4 in autobot's voice; from Mother it is her phrasing, in hers (MO-7), still one short line. In a page's session the receipt is the `plan` or `ask` event of KW-6, and nothing is spoken.
    - **A refusal** is given the same way as a confirmation: spoken in one line, in the operation's words, or carried by the event.

    Reason: a write the owner cannot hear happen is one he cannot catch, and a write he cannot trace to a person and a session is one he cannot undo (KS-23 keys the undo on the device). The journal line of KS-4 is where the tag lands; the spoken line is the house's receipt. The tag follows the client, not the channel, because one client's session may use several channels (the pages speak through the same Mother the room does) and the household wants to tell who acted through what: the display's toast of KW-18 shows a `voice` write because it means "the house heard someone", and a planner's turn, even one that runs the same workflow, is a thumb on a phone. The owner settled it this way on 2026-12-09: the client is the parent, and the audio service a child of whichever client holds it.

14. **KA-14. Undo is one step per session, through the journal.** "undo that" (KA-10) and nothing else calls `undo(device)` of KS-23 for the session that said it. It reverts that session's newest write that is not itself an undo, says what it reverted in one line, and a second "undo that" in a row reverts the next newest, since KS-23 skips what is already undone. A device's undo never touches the room's writes or another device's. Only the keyword door undoes: a turn inside Mother's session is hers and not routed (MO-14), so undoing a write she made means `cancel`, then "autobot, undo that". No `undo_last` tool is in the catalogue; one is added when the first week of use shows Mother's writes being undone often. Reason: KS-23 gives one step per session for exactly this: the kitchen hears several people, and the owner saying "undo that" after his wife said "we're out of eggs" from her phone must undo his write, not hers. A model-callable undo would be a write the model could make on its own reading of the owner, and KS-23's one step would be spent on it.

15. **KA-15. A low-confidence ingredient asks once, in autobot's voice, and otherwise drops the write and says so.** When `observe_pantry` or `add_extra_item` returns KS-20's candidates instead of writing, from the keyword door:
    - autobot asks one yes-or-no question in the `reflex` voice (MO-7), naming the closest candidate: "Garlic powder?";
    - the answer is heard as a confirmation is (AG-13): a yes word of `[words]` writes the closest candidate and speaks KA-13's line; a no word, `cancel`, or the confirmation wait passing without an answer drops the write and says so in one line ("Not written. Say the name again.");
    - it asks once: the no answer is never followed by the second candidate.

    From Mother's door, the question is hers and conversational (KA-11): she may name two candidates in her voice and wait for the owner's next turn, since a session with her is multi-turn (IS-19). Reason: KS-20's reason is that a guess written into the pantry is a wrong jar on the list for a week. The keyword door has no conversation, so one yes-or-no question is all it can ask, and the shared yes and no words of AG-13 are what it has to hear the answer with; asking twice would be a dialogue the `none` agent is not built to hold. Mother can ask properly because asking is what she is for (TK-5).

### What Mother shows

16. **KA-16. The week is a `table` content item and tonight's dinner is `text`, built by code.** When a turn of Mother's called `explain_plan` or `get_week_context`, her response's `content` (DK-30) gains one `table` with `columns` Day, Dinner, Who, Note and one `rows` entry per slot (the date's weekday, the recipe or the kind in words, the attendees' first names, the rationale), with the week's `start_date` and `status` as its `caption`; a locked slot's Note begins with a mark. When a turn answered "what's for dinner" through either door, the content is `text`: the dish, the attendees and the rationale, in a few lines. The table is built by the daemon's code from the tool's result, never written by the model, as DK-30 has it; the model's own content, if it gives any, follows the table. The face reduces the table to one line as DK-30 says, and the deck's projection draws it, each in its own look; this rule says what the table holds, not how it is drawn. Reason: the owner asked that both the face's detail panel and the deck's projection draw the week, and DK-30's `table` is the kind for it; MO-27 said each structure Mother shows is specified when a tool produces it, and `explain_plan` is the first tool that produces one. A model asked to lay out a table in markup would spend tokens and get it wrong; code built from the slots cannot.

17. **KA-17. The "week" is a named structure of MO-27.** The pairing of KA-16, a turn that reads the week and a `table` built from it, is the first named structure of Mother's display contract: her prompt may be told "when you have planned or been asked about the week, the screen shows the week", and the display knows what that means. Reason: MO-27 left the contract unwritten until something produced a structure; this spec produces one, so it is named here and recorded in Mother's spec ("Changes needed elsewhere").

### Evaluation

18. **KA-18. The kitchen tools join the labelled tool-call set of `make server-eval`.** Under `server/eval/`, the set of TK-16 gains cases with the ten kitchen tools offered, each a typed conversation labelled with the tool call that should follow or with none:
    - one case per form of KA-10, said to Mother in her session (where the keyword door is not in front of her), labelled with the matching tool and arguments;
    - a planning turn: "plan my week", with `get_week_context`'s result written into the case, labelled `propose_alternatives` for the first open slot; then a case with the candidates written in, labelled `set_slot` with one of them and a non-empty `rationale`; then a case labelled `explain_plan`;
    - a refusal case: a `set_slot` that returned KS-17's one line, labelled with `set_slot` of the next candidate;
    - a low-confidence case: `set_pantry_level` returning KS-20's candidates, labelled with no tool call and a question in the answer;
    - a case that needs no tool ("thanks, that's all"), labelled none.

    The evaluation measures the right tool or none, argument validity, and latency (TK-16, IS-26), and the report says how many rounds the planning turn took. Tool results are written into the cases; the server runs no tool (TK-16). The household in the cases is the invented one of `tests/fixtures/kitchen/seed.json` (KS-26).

    **If the home model does not plan acceptably.** The planning cases are measured first, because the design was shaped so that an 8B model only chooses from a short safe list. If `qwen3:8b` does not choose and explain seven slots well enough, the next step is not a fallback but a decision: give Gemini the kitchen tools, which amends TK-13 and bills an uncapped API (GC-10) for every planning round, or improve the candidates and the prompt until the home model does. Until then Gemini is not used for the kitchen (KA-2).

    Reason: the candidate-first design (KA-2) rests on `qwen3:8b` choosing from a short list and writing a rationale, and that is not yet measured; the labelled set is what turns that from a guess into a number. The invented household keeps the owner's restrictions out of the repository.

### Constraints and tests

19. **KA-19. Text only: no audio path is added.** Both doors hear through the listener's transcripts and speak through the existing personas (MO-7); the tools take and return text, and nothing of the kitchen sends or receives audio (`CN-1`, `CN-2`, AG-12). Reason: the constraints outrank this spec, and a skill that only reads and writes a local store has no business near the speech path.

20. **KA-20. Tests on the fake `KitchenStore` and the fakes of `tests/agents/agent_fakes.py`, no model, no network.**
    - The tools' argument handling and results, KA-4's sizing and trimming, KA-6's exclusions and ranking, the keyword door's parsing of every form of KA-10 and its refusal of what it cannot parse, KA-13's tagging and one-line confirmations, KA-14's undo per session, KA-15's one question, and KA-16's table are tested in modules that do no drawing.
    - The store is the in-memory fake of KS-5 seeded from `tests/fixtures/kitchen/seed.json`, the clock is fixed, and the model, when a test needs Mother's loop, is the fake language model of `tests/agents/agent_fakes.py` answering a scripted tool call.
    - No test reads `data/kitchen/`, opens a network connection, asks a model or plays a voice (AG-12, KS-26, TK-17).

    Reason: `AGENTS.md` and `CONVENTIONS.md` "Testing" keep the tests off hardware, network and the house's data, and the two seams this spec stands on, `KitchenStore` and the model seam, already have fakes for this purpose.

## Not in this spec

- **Pages, the API and the display:** the kitchen pages spec (the planner on a phone, the display on the Pixel Tablet), drawn in the kitchen's design (`docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`).
- **How the week's `table` looks:** KA-16 gives its content only. The face and the deck's projection draw it in their own looks (the terminal's themes, TS-13; the deck's console, DK-22); the kitchen's design does not apply to them.
- **Ratings by voice:** no form asks "how was dinner", and no form such as "that was good" writes a rating. Ratings are left to the kitchen display's thumbs, in the kitchen pages spec, because a question asked unprompted is the one thing the house will tire of, and KA-6's ranking only needs ratings to arrive, not to arrive by voice.
- **Fulfilment:** no Kroger, no ordering (KS "Not in this spec").
- **A tool for undo through Mother:** only the keyword door undoes (KA-14).
- **A new content kind:** DK-30's `table` and `text` are used; none is added.

## Settled without asking

- **Derived (TK-1, TK-3, TK-4, IS-21).** The tools are catalogue entries with `BuiltTool`s, run by `Core._run_tools` from `Seams.tools`, declared in configuration and sent as schemas with each chat request (KA-3). The registry under `src/autobot/agents/tools/` does not exist yet, which is why this spec depends on TK-1 to TK-6 being built first.
- **Derived (DK-3, KS-6).** Both doors run in the daemon, where the store is open and every session runs; `src/autobot/daemon/` exists today, and the tools spec's "in the face's process" predates it (KA-1).
- **Derived (TK-2, IS-7).** No HTTP, API or MCP server between Mother and the store (KA-1).
- **Derived (IS-18, MO-2, TK-13).** The planner is Mother on `model = "local"`; her `fallback = ["gemini", …]` in `config/autobot.toml` stays for conversation, but since TK-13 as built offers tools on the server's path only, a kitchen request on the Gemini path gets one honest line and no plan (KA-2). The owner settled on 2026-12-09 that Gemini is not used for the kitchen yet.
- **Default.** On the Gemini path Mother is told her tools are unavailable and her prompt tells her to say so; the page's `plan` turn is failed by the daemon before any model is asked, because it is the one kitchen turn known to be one in advance (KA-2). How the daemon tells "the home model is away" is the plan's choice, from what `Core` already knows of the chain.
- **Derived (KS-16 to KS-23).** Every refusal a tool returns is the operation's own; the tools add no check (KA-5).
- **Derived (TK-6).** Results are short text or small JSON, failures one line beginning `error:`, one detail line each (KA-7).
- **Derived (TK-5, TK-12, IS-4, IS-17).** The keyword door is a `model = "none"` agent at cascade tier 1 with tier 2 `examples`, which `[[routes]]` already carries, working while `GAMEON1` is away, passing nothing unparsed to Mother (KA-9, KA-10).
- **Derived (MO-7, AG-4).** The keyword door speaks as `reflex` in two parts; Mother phrases her tool results in her voice (KA-10, KA-13).
- **Derived (AG-10, TK-13).** The prompt fragment is text in Mother's `[[agents]]` table, edited in the Agent editor (KA-11).
- **Derived (KS-4, DK-10, KS-7, KW-4, KW-6).** The tag is the session's `source`, `voice`, `web` or `display`, named by the client that started the session; `person` from the `[[devices]]` entry or the household's `owner`; `device` as `room` or the MAC (KA-13). No value is added to KS-4's five.
- **Derived (KS-23).** One step per session, through the journal (KA-14).
- **Derived (AG-13, MO-7).** The one question is a yes-or-no in autobot's voice, answered with the shared yes and no words of `[words]` and the confirmation wait (KA-15).
- **Derived (DK-30, MO-27).** The week is a `table`, tonight is `text`, built by code; the "week" is a named structure (KA-16, KA-17).
- **Derived (TK-16, IS-26, KS-26).** The cases join `server/eval/`, with results written in and the invented household (KA-18).
- **Derived (KS-6).** `config/autobot.toml` gains no kitchen *store* table; the `kitchen` agent, its routes and the `[[tools]]` entries are agent and tool configuration, which KS-6 does not forbid.
- **Default.** `propose_alternatives` lives in `src/autobot/kitchen/planning.py`, a derived computation beside KS-13's views, because it reads the domain, calls no model and must be tested on the fake store (KA-6). The kitchen store spec should note the new module ("Changes needed elsewhere").
- **Default.** `get_week_context` is capped at a quarter of `[server] llm_context` (2,048 tokens at today's 8192), four characters a token, with the trimming order of KA-4, because the conversation, the schemas and the answer share the rest.
- **Default.** `propose_alternatives` excludes recipes already planned in the same week and ranks effort match, then `cuisines_yes`, then ratings, then `family` first (KA-6); `n` defaults to 3 and is capped at 5.
- **Default.** `search_recipes` returns at most ten (KA-3).
- **Default.** The three commands are `dinner`, `pantry` and `kitchen` as you named them, each with `examples`; a day word resolves within the current week only (KA-9, KA-10).
- **Default.** "add *X* to the list" writes the current week's `extra_items`. It reaches the kitchen door only until the `lists` agent of TK-12 is built with `list` as its command, after which cascade tier 1 routes any sentence containing "list" there first; the kitchen store spec's open question "Lists and extra items" recommends the two become one thing, which resolves it, and the tools spec is told so below.
- **Default.** The "plan my week" workflow batches calls per round and finishes a long week in a following turn (KA-12), because `[server] tool_rounds` is 3.
- **Default.** The low-confidence question names the closest candidate and is asked once (KA-15).
- **Default.** The `table` has the columns Day, Dinner, Who, Note (KA-16).
- **Default.** A planning turn has Mother speak one short line first and counts the rest as detail lines over MO-12's budget, until the evaluation reports a number (KA-12).
- **Default.** The face stays `voice` until a write from it must be told from one made in the room (KA-13).

## Changes needed elsewhere

- **config/autobot.toml.** Add the `kitchen` `[[agents]]` definition (`model = "none"`, `voice = "reflex"`, `listening = true`); the three `[[routes]]` entries `dinner`, `pantry`, `kitchen` with `examples`; the ten `[[tools]]` entries of KA-3 with their parameters; Mother's `tools` list gains the ten names; her `prompt` gains the kitchen fragment of KA-11, with its line for when her tools are unavailable, and the workflow of KA-12. Her `fallback` is not changed (KA-2). The comment naming the agents gains `kitchen`.
- **docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md.** KW-6's "Mother's chain" bullet: the planning turn no longer "still runs, on `gemini`" while `GAMEON1` is away; it fails with one line before any model is asked, and the page says so (KA-2). KW-6's `ask` on the Gemini path gets Mother's one line as its `ask` event. KW-18's toast: a `voice` write is one from a spoken session, which is what KA-13 now says `voice` means; the toast's rule is unchanged.
- **docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md.** TK-1 and its summary: "in the face's process" now reads "in the daemon" (DK-3). TK-12: "add *X* to the list" with no list name is the kitchen door's form until the `lists` agent exists, and the two should resolve as the kitchen store spec's open question recommends. The kitchen skill is the second skill with two doors. TK-13's "No tools through the Gemini fallback" gains the kitchen as its second case, and the one line Mother says there (KA-2) applies to the lists too.
- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** AG-2 and the agent list: the `kitchen` agent is on the tree, reached by `dinner`, `pantry` and `kitchen`. AG-12: the kitchen agent opens no network connection.
- **docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md.** MO-27: the "week" is the first named structure (KA-17): a turn that read the week shows a `table` of it, built by code. MO-19's register applies to the one-line confirmations and rationales. MO-12: a planning turn has Mother speak one short line first, and the rest counts as detail lines over budget (KA-12).
- **docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md.** KS-13: `propose_alternatives` in `src/autobot/kitchen/planning.py` is a fourth derived computation, never stored. KS-4's `source = "voice"` now has its first writer, and KS-4 should say that `source` names the client that started the session, as KA-13 has it, and that the face is `voice` until a write from it needs a value of its own.
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** IS-26: the tool-call set gains the kitchen cases and reports rounds per planning turn (KA-18).
- **docs/context/SCHEMA.md.** The `kitchen` agent definition and its three routes; the ten `[[tools]]` entries and their parameters; the `table` content item's columns for the week; the journal line's `source`, named by the client that started the session (`voice`, `web` or `display`), with `person` and `device` as KA-13 fills them.
- **docs/context/GLOSSARY.md.** Add "kitchen skill", "keyword door", "candidate" and "planning turn".
- **docs/context/ARCH.md.** The kitchen seam gains its first two callers: the kitchen tools and the `kitchen` agent, in the daemon.
- **AGENTS.md.** The agent list gains `kitchen` (reached by `dinner`, `pantry` and `kitchen`); the tools paragraph names the kitchen tools; the tests paragraph says the kitchen skill is tested on the fake `KitchenStore`.
- **CHANGELOG.md.** Under Unreleased, record the kitchen skill: the ten tools, the `kitchen` agent, Mother's kitchen workflow, the week table and the evaluation cases.

## Open Questions

None at present.
