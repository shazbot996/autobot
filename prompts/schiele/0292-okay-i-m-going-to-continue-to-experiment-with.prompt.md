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

Okay, I'm going to continue to experiment with new endpoint interfaces to improve this assistant experience and explore new ways to integrate interactive applications using a mixture of voice and visual web applications. So I spent some time thinking through some notion of a kitchen assistant using a pixel tablet as the client and put it in kiosk mode and plug it into power and leave it sitting there to service this agent. It has all the hardware it needs and it could be a really good way to surface a couple of new applications that form a fully functional kitchen assistant. So I had it create a spec that it would recommend you consider building. I'm going to paste it here in the prompt and then I want you to review the spec, and recommend a spec strategy that captures this application as we have it envisioned, but adapts it into what we have built here already.

the other agent wouldn't know exactly what we built, I told that we had these basic layers but that's all it would know so I'm functionally looking for mother to gain as much or all of this functionality within that large language model as I can and if I can build this into her and not need a cloud layer then that is absolutely ideal.  this kind of functionality is mostly planning and web application so there should be one mobile-friendly web application that you use to set everything up one time to configure the household, to set the static preferences and all those sorts of things and it can always be used to manage the schedules and directly edit the weak schedule and that kind of thing but the assistant does most of the work at least that's the intention.

and we're not relational database territory yet, I don't think. This should be fairly simple to keep in some kind of a flat-file database or document local database or just even a JSON tree that we can eventually put somewhere. So I want a recommendation on how to store the state, but the state should exist on the NUC. So we'll have a service on the NUC that services this. And mother needs to be grounded in that data so that we can build an agent that's properly scaffolded with an awareness of that structure so that she can manage it.

So I'll paste the spec that the other agent recommended below. I'm putting this in the ask agent, so since you can't write files, just give me in your response. The one or more specs that you want me to build, because most likely we're going to build a spec or two. I'm just not sure if it's one or two specs, if I need to make the services set with specs and deploy them in a certain order. So, for instance, get the NUC service up and running, and then I can configure the agent on mother and test. And so if that's a one-two sequence, maybe that spec one and spec two. But that's the level I wanted to ask you to think through first, and then write me the prompts for each of those. The one or more specs you want me to write. And it can be more than two if it needs to be, but I don't want to go crazy there. So let me know your thoughts.

The spec:

"""---
title: Kitchen Assistant — Product & System Spec (recommended)
id: SPEC-kitchen-assistant
status: draft
type: spec
owner: Charles Schiele
target_repo: shazbot996/autobot
provenance:
  origin: Claude chat session, 2026-12-08 (design conversation with Charles)
  authored_by: Claude (recommended spec, pre-refinement)
lineage:
  parent: none
  intended_children:
    - kitchen-app spec (web planner, kitchen display, data model, agent, grocery adapter)
    - assistant-services delta spec (Mother voice intents + shared tool layer changes)
notes: Frontmatter is a best guess — conform to the CR2 frontmatter standard during refinement.
---

# Kitchen Assistant — Recommended Spec

> Build from context. Refine well. This document is the *input* to refinement, not the final plan.

## 0. Instructions for the managing agent

This spec describes the whole thing as if from scratch. Your job:

1. **Gap analysis.** Compare this spec against the current autobot codebase (wake-word engine, the Mother/Ollama
   integration, any existing service, data or tool layers). For each section below, mark: *exists*, *partially exists
   (adapt)*, or *new*.
2. **Produce two child specs:**
   - **Kitchen app spec**: everything in §3–§9 that is new: data model, planner UI, kitchen display, planning agent,
     grocery adapter.
   - **Assistant services delta spec**: the changes the existing voice stack needs (§10): new intents, the shared tool
     layer, confirmation and undo behavior, and how Mother reaches the kitchen domain.
3. Keep **one domain and tool layer** shared by every surface (web, display, voice, agent). Don't build a second path
   for voice.
4. Flag any decision in §13 (Open questions) that blocks the plan instead of guessing.

---

## 1. Problem & goals

The household leans on DoorDash because nobody has time to decide what's for dinner or keep groceries stocked. Delivery
costs far more than cooking at home and works against the household's health goals (reflux-friendly eating matters).

**Goals**
- Make deciding the week's dinners take **under 3 minutes on a phone**, mostly by tapping.
- **Derive** the shopping list automatically, with no hand-maintained lists.
- Keep staples and spices stocked using low-effort ("lazy") tracking, including offhand voice updates.
- Put the plan, recipes, timers and the list on a **kitchen display** anyone can glance at.
- Be usable by a **non-technical spouse** without help.

**Non-goals (v1)**
- Planning breakfast and lunch. These are handled as staples with target stock levels.
- Nutrition or calorie tracking.
- Fulfilling orders for other households. The data model should allow it later (§12), but v1 doesn't build it.
- Automated checkout. A human always reviews and pays.

## 2. Users & surfaces

| Surface | Device | Role |
|---|---|---|
| **Planner** | Phones (web, mobile-first, PWA) | Weekly goals questionnaire, plan review and edits, people and pantry admin |
| **Kitchen display** | Pixel Tablet in kiosk mode (Fully Kiosk Browser or app pinning), docked | Mostly read-only: today's dinner, the week, recipe view with timers, shopping list, thumbs-up/down feedback |
| **Voice** | Existing wake-word engine → Mother (Ollama, local GPU) | Pantry and spice level updates, quick queries, light plan changes |
| **Planning agent** | Backend service (LLM, pluggable) | Generates the week's plan from goals and maintains it through Q&A edits |

## 3. Core principles (non-negotiable rules)

1. **Derive, don't maintain.** The shopping list is always *computed* from plan + recipes + pantry. Users edit the plan
   or the pantry, never the computed list directly (manual "extra" items are a separate, explicit list).
2. **Restrictions are hard; preferences are soft.** Restrictions (medical triggers, allergies) are constraints the
   agent may never violate. Preferences (dislikes and likes) apply only when that person is eating that night.
3. **Store observations, not state.** Pantry levels are timestamped observations. The system reports the last known
   level and how old it is. It never pretends to know more than it was told.
4. **Plan from the family library first.** The agent picks from rated household recipes first. Anything new is marked
   as an experiment.
5. **The agent edits through tools only.** The plan is structured data changed only by typed tool calls, so it's always
   valid.
6. **Dinners only** in the plan. Everything else is handled by staple target levels.
7. **One tool layer, many surfaces.** Web, display, voice and agent all call the same domain API.

## 4. Domain model

```
Household
├─ id, name, address/delivery notes, timezone
├─ fulfillment: { provider: "kroger", store_location_id, loyalty_linked: bool, oauth_ref }
├─ produce_source: free text (bought by hand at a local produce grocery; produce goes on a separate list)
├─ PantryItem[]
├─ Recipe[]
├─ Person[]
└─ Week[]

Person
├─ id, display_name, avatar/emoji
├─ restrictions: Tag[]          # HARD (e.g., reflux triggers, allergies)
├─ dislikes: Tag[] | Ingredient[]   # SOFT, applied only when the person is eating that night
├─ likes: Tag[]
└─ presence: PresenceRule[]

PresenceRule
├─ kind: "away_range" | "recurring" | "default_home"
├─ away_range: { from, until }                 # e.g., at college until Jan 10
├─ recurring: { pattern: "alternate_weeks" | rrule, anchor_date }   # e.g., stepson every other week
└─ note

Recipe
├─ id, name, cuisine_tags[], effort: "quick" | "normal" | "project"
├─ servings_base, ingredients: RecipeIngredient[] (ingredient_ref, qty, unit, optional: bool)
├─ steps: Step[] (text, timer_seconds?)
├─ trigger_tags[]   # computed/curated; checked against restrictions
├─ source: "family" | "experiment"
└─ ratings: Rating[] (person_id?, week_id, thumbs: up|down, at)

Ingredient
├─ id, canonical_name, aliases[]   # "granulated garlic" ↔ "garlic powder"
├─ category: "produce" | "protein" | "dairy" | "pantry" | "spice" | "frozen" | ...
├─ is_produce: bool                # routes to the hand-shopped produce list
└─ product_mapping: { kroger_upc?, preferred_size? }

PantryItem
├─ ingredient_ref
├─ tracking: "level" | "count"
├─ target: level or count (the target stock level)
└─ observations: LevelObservation[]

LevelObservation
├─ level: "full" | "3/4" | "half" | "1/4" | "low" | "out"   (or count)
├─ at, source: "voice" | "web" | "display" | "order_delivered" | "agent"
└─ by_person_id?

Week
├─ id, start_date (week starts on a configurable day)
├─ goals: WeekGoals
├─ attendance: derived from Person.presence, plus AttendanceOverride[] (person, date, home|away)
├─ plan: PlanSlot[7]          # one dinner slot per day
├─ extra_items: ListItem[]    # explicit manual additions
└─ status: "draft" | "accepted"

WeekGoals
├─ cuisines_yes: Tag[], cuisines_no: Tag[]
├─ chips: Tag[]               # "no peas", "grill night", "use up chicken"
├─ effort_by_day: { mon: "quick", ... }
└─ notes: free text

PlanSlot
├─ date
├─ kind: "cook" | "leftovers" | "eat_out" | "not_home"
├─ recipe_ref? , servings (from attendance)
├─ rationale: short text from the agent ("skipped peas — daughter home")
└─ locked: bool               # user pinned it; the agent may not change it
```

**Derived views (computed, never stored as truth):**
- `attendance(week, date)` → the people eating that night.
- `shopping_list(week)` = Σ(plan recipe ingredients, scaled by servings) − pantry on hand, plus pantry items below target,
  plus `extra_items`. Split into **delivery list** (non-produce) and **produce list** (hand-shopped).
- `pantry_status(item)` → last observation + age ("half, as of Oct 12").

## 5. Weekly planning flow (Planner UI)

Kiosk or point-of-sale style: big tap targets, no drag-and-drop, at most 4 screens, every screen skippable with
sensible defaults.

1. **Who's home.** Grid of people × days, prefilled from presence rules. Tap to override a night.
2. **What sounds good.** Cuisine tiles with icons (Mexican, Indian, Italian, American comfort, Asian, grill, soups,
   sheet-pan…). Tap once = yes, tap twice = not this week, tap three times = neutral.
3. **Tweaks.** Quick chips (ingredient exclusions, "use up X", grill night, leftovers night) plus effort per night
   (quick / normal / project). Defaults remembered from last week.
4. **Anything else?** One optional free-text box → **Make my week**.

**Then:** a plan review screen shows 7 day cards. Each card supports: *swap* (agent suggests 3 alternatives), *lock*,
*change kind* (eat out / not home / leftovers), and *ask* (free-text change to the agent). **Accept week** freezes the
draft, computes the lists and offers **Send to cart**.

**Admin screens (low traffic):** people and presence, restrictions and preferences, recipe library (add, import, rate),
pantry targets.

## 6. Planning agent

**Responsibilities:** generate a draft plan from `WeekGoals` + attendance + library + pantry; then *maintain* it
through conversational edits for the rest of the week.

**Tool contract (shared domain API; the agent has no other write path):**

| Tool | Purpose |
|---|---|
| `get_week_context(week_id)` | Goals, attendance, current plan, restrictions, preferences of attendees, pantry status, recent ratings |
| `search_recipes(filters)` | Library search by cuisine, effort, ingredients, excluding trigger tags |
| `set_slot(date, kind, recipe_id?, rationale)` | Write one dinner slot (refused if locked or if it violates a restriction) |
| `swap_slots(date_a, date_b)` | Reorder |
| `propose_alternatives(date, n)` | Return candidates without writing |
| `add_experiment_recipe(recipe)` | Add a new recipe flagged `experiment` (must pass the restriction check) |
| `add_extra_item(item)` | Explicit manual list addition |
| `explain_plan()` | Summarize the plan and why |

**Validation is enforced server-side, not by prompt:** every `set_slot` checks restrictions against the attendees for
that date and rejects violations with a reason the agent can act on.

**Model backend:** pluggable via one interface.
- *Planning* (multi-constraint, weekly, low frequency) → start with a hosted frontier model (e.g., Claude via API) for
  quality.
- *Voice intents and quick queries* (§7) → local **Mother** on Ollama (RTX 2080 Ti class GPU).
- Product direction: evaluate whether Mother can take over planning later. Keep prompts and tool schemas
  model-agnostic so it's a config change.

## 7. Pantry & spice tracking ("lazy" tracking)

- Items are created automatically on first mention. Aliases resolve to a canonical ingredient (fuzzy match + confirm on
  low confidence).
- Levels are coarse buckets: full / ¾ / half / ¼ / low / out (or counts for countable staples).
- **"low" or "out" → added to the next shopping list automatically.**
- **Delivery of an ordered item → automatic `full` observation** (source `order_delivered`). Users report decline only,
  never restocks.
- **Planning awareness:** when a planned recipe needs an item last seen "low" or "out" (or never tracked), add it to the
  list or flag it on the plan card.
- Queries always answer with the observation's age: "Coriander: about a quarter, as of Oct 12."
- Applies to all pantry staples, not only spices.

## 8. Kitchen display (Pixel Tablet)

- **Home:** tonight's dinner card (recipe, who's eating, servings) + the week strip + list counts.
- **Recipe mode:** large type, ingredients scaled to servings, step-by-step, one-tap timers (multiple concurrent, audible,
  visible across views).
- **Lists:** delivery list and produce list (read-only, with check-off for produce shopping).
- **After dinner:** a single thumbs-up/down prompt for tonight's recipe → `Rating`.
- **Kiosk requirements:** auto-reconnect, survives reload, no login prompt on the device (device token), readable at 2 m,
  stays on while docked.
- v1 is display-first; editing stays on phones and voice.

## 9. Grocery fulfillment adapter (Kroger)

- Interface: `FulfillmentProvider` with `search_products`, `map_ingredient`, `add_to_cart(items)`. Kroger is the first
  implementation.
- Uses the Kroger **Public API**: product search (store-specific), location lookup, OAuth (authorization-code) user
  consent, **cart add**.
- Known limitation: the public API can **add** to cart but cannot **read** the cart (partner-only). Therefore:
  - keep a local record of what was sent and when;
  - "order delivered" is confirmed by the user (one tap) or inferred later; don't depend on reading the cart.
- Ingredient → UPC mapping is learned once and remembered per household (`product_mapping`). Ask on first unmapped
  item and offer 3 candidates.
- Checkout and payment stay entirely with the human in the Kroger app.
- Produce is excluded from cart sends by default (`is_produce`).

## 10. Voice integration (assistant services delta)

Existing pieces: wake-word engine → Mother (Ollama LLM). Required changes:

**Intents (v1):**
| Intent | Example | Action |
|---|---|---|
| `pantry.set_level` | "We're halfway through the garlic powder." | add observation |
| `pantry.out` | "We're out of cumin." | observation `out` → list |
| `pantry.query` | "How much coriander do we have?" | last observation + age |
| `pantry.low_report` | "What are we low on?" | list low/out items |
| `plan.today` | "What's for dinner?" | read tonight's slot |
| `list.add` | "Add parchment paper to the list." | extra item |
| `plan.change` (v1.1) | "We're eating out Thursday." | `set_slot(kind=eat_out)` |
| `undo` | "Undo that." | revert last voice write |

**Behavior:**
- Mother resolves the intent and calls the **same domain tool layer** as the web and the agent (HTTP/RPC). No direct DB
  writes from the voice service.
- **Short spoken confirmation for every write** ("Garlic powder, half."), loud enough to catch a misheard wake word.
- A **one-step undo** per speaker session.
- Low-confidence item resolution → ask once ("Garlic powder or garlic salt?"), else drop it silently.
- Voice writes are tagged `source: voice` for auditing.
- Optional: voice writes show as a brief toast on the kitchen display.

## 11. Architecture sketch

```
[Phone planner PWA]   [Pixel Tablet display]   [Wake word → Mother (Ollama)]
          \                    |                         /
           \                   |                        /
            +------ Kitchen Domain API (tools) --------+
                    |          |            |
              [DB: household,  [Planning    [Fulfillment
               people, recipes, agent]      adapter: Kroger]
               pantry, weeks]     |
                              [LLM router: hosted model | Mother]
```

- Runs on the existing NUC alongside autobot services. Public hostname on one of the owned domains, behind auth.
  GCP is optional later.
- Auth: household members log in on phones (simple magic link or Google sign-in). The display uses a long-lived device
  token with read and feedback scope only.
- Realtime: the display subscribes to plan, list and timer changes (SSE or WebSocket).

## 12. Future (designed for, not built)

- **Multi-household / service mode:** Household is already the tenant boundary. Fulfillment adapters keep
  provider-specific code isolated. Note that a real fulfillment service needs partner-level grocer API access.
- Local-only operation: Mother handles planning, so no hosted model is required.
- Additional grocers (Instacart, Walmart) via `FulfillmentProvider`.
- Recipe import from URLs and photos.
- Smart scale integration (weights).

## 13. Open questions

1. Which day does the planning week start, and when is "Make my week" usually done (e.g., Sunday morning)?
2. Hosted model for v1 planning: confirm Claude API as the planning backend, or try Mother first?
3. Auth for phones: Google sign-in vs. magic link?
4. How are reflux trigger foods curated? A household-maintained tag list is recommended. Confirm the list with the GI
   doctor or dietitian.
5. Seed library: start from 10–15 known family dinners entered by hand?
6. Does autobot already have a tool and intent registry that the kitchen tools should plug into, or does this spec
   introduce it?

## 14. Phasing

| Phase | Scope | Done when |
|---|---|---|
| **P0 — Domain** | DB schema (§4), domain API and tools, seed people, presence, restrictions, 10–15 recipes, pantry targets | Shopping list derives correctly from a hand-entered plan |
| **P1 — Planner + agent** | 4-screen questionnaire, plan review, agent with tool contract and server-side validation | A full week is planned on a phone in < 3 minutes; restriction violations impossible |
| **P2 — Kitchen display** | Pixel Tablet kiosk views, recipe mode, timers, ratings | Display runs a week unattended without a reload |
| **P3 — Voice** | Mother intents (§10) via the shared tools, confirmation and undo | "Halfway through the garlic powder" → observation; "out of cumin" → on the list |
| **P4 — Kroger** | OAuth, product mapping, cart add, delivered → full | Accepted week → cart populated with non-produce items in one tap |

## 15. Acceptance criteria (v1)

- [ ] Spouse can plan a week unaided on her phone using only taps + optional text.
- [ ] Away people (date-range or recurring) are excluded automatically. A single-night override works.
- [ ] No plan slot can contain a recipe that violates an attendee's restriction (enforced server-side).
- [ ] A dislike affects only nights the person is home, and the rationale says so.
- [ ] Shopping list = plan − pantry + below-target staples + extras, split into delivery and produce.
- [ ] Pantry queries report level and age. "low" or "out" auto-adds to the list.
- [ ] Voice writes confirm aloud and support one-step undo.
- [ ] Kitchen display shows tonight, the week, recipe mode with concurrent timers, and lists. It stays up docked.
- [ ] Accepting a week can push non-produce items to the Kroger cart. Checkout stays manual."""
