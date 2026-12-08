---
run: schiele/0316
at: 2026-12-08T18:18:24.840Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
template: answer
prompt-sha: 4f94e072f31e
template-sha: 90976540f104
commit: 9450158+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
outcome: success
usage:
  input: 37685
  output: 17881
  peak: 37685
  window: 1000000
cost: 0
---

---
type: spec
title: "The kitchen pages: the planner on a phone and the display on the Pixel Tablet"
authority: prescriptive
status: active
describes:
  - src/autobot/daemon/kitchen_api.py
  - src/autobot/daemon/web.py
  - src/autobot/deck/static/kitchen/**
  - tests/daemon/test_daemon_kitchen*.py
provenance:
  - run: schiele/0297
    at: 2026-12-08T17:12:30.229Z
    mode: create
  - run: schiele/0298
    at: 2026-12-08T17:19:09.743Z
    mode: revise
---

# The kitchen pages: the planner on a phone and the display on the Pixel Tablet

The kitchen pages are the third of three kitchen specs. The kitchen store (KS-1 to KS-27) is the domain and its JSON store under `data/kitchen/`; the kitchen skill (KA-1 to KA-20) puts it behind Mother's tools and the `kitchen` keyword agent. This spec puts the same domain behind one mobile-first web application at `/kitchen/` on the daemon's port: the **planner**, used on a phone to set the household up, make the week and review it, and the **display**, the Pixel Tablet in kiosk mode on the kitchen counter, showing tonight, the week, the lists and a recipe in large type. It settles that the kitchen is served by the daemon on the house LAN only (DK-2, DK-37), to approved devices (DK-8), with no login (DK-12) and no public hostname, and that it is the first surface of the deck that writes: a narrow amendment to DK-12 lets the daemon accept `POST` on `/kitchen/api/*` only, and such a request changes the kitchen store and nothing else. No logic is copied into JavaScript: every check, every view and every refusal is the store's (KS-13, KS-16), reached through the kitchen API, and the planning turn is Mother's (KA-12), asked for and watched from the page. How the pages look is not settled here: it is the kitchen's design, `docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`, which `DESIGN.md` names for every kitchen interface; this spec gives behaviour and the few measures the design is built around. Rules KW-1 onward govern it. They build on DK-2, DK-3, DK-4, DK-8 to DK-12, DK-22, DK-29, DK-32, DK-36 to DK-38, DK-40, IC-3, GC-4, TS-11, KS-1 to KS-6, KS-10 to KS-16, KS-20 to KS-24, KA-6, KA-12, KA-13, `CN-1` and `CN-2`.

## Numbered rules, each with its reason

### One web application, served by the daemon

1. **KW-1. The kitchen is one mobile-first web application at `/kitchen/` on the daemon's port, built as the deck is.**
   - **Where.** `https://branch.local:8443/kitchen/` (the names of DK-38's certificate, the port of DK-4). It is served by the daemon's dispatch, `DeckApp.handle`, as the deck's page is: standard library, static pages under `src/autobot/deck/static/kitchen/`, a small amount of JavaScript, no framework, no build step, no package manager.
   - **Nothing from outside.** The pages load no script, style, font, image or map tile from any host but the NUC, and every response carries `Content-Security-Policy: default-src 'self'` (DK-22, IC-3). The fonts are the kitchen design's faces, served by the daemon from the deck's `fonts/` directory with their licences beside them.
   - **The look is the kitchen's design.** Every colour, typeface, type size, spacing, corner, elevation, component style and motion of the pages is the one `docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md` gives, drawn from its `--k-` tokens in the kitchen's one stylesheet. The deck's console look (DK-22's style and type, `deck.css`) is not used on a kitchen page. Where this spec names a mark, a disabled control or a refusal beside a control, it says what is shown; the design says how it is drawn.
   - **Two faces of one application.** `/kitchen/` opens the planner (KW-11); `/kitchen/display` opens the display (KW-17). Both are the same pages, the same API and the same design; the display is the planner's shape rearranged for a tablet at two metres.
   - **Reachable from the deck.** The deck's page has a link to `/kitchen/`, and the `kitchen` agent's `[[agents]]` table lists `https://branch.local:8443/kitchen/` as a `pages` entry, so the projection can frame it (DK-32) when the kitchen agent runs in a device session.
   - **Not configuration.** The pages hold no settings and write nothing to `config/autobot.toml`; the Deck screen and the Agent editor stay where a setting is changed (DK-1, DK-35).

   Reason: DK-4 already made the daemon the house's one web server, standard library only, and a second server, a framework or a build step would be a second thing to secure and a dependency autobot does not have. One application at one path is one certificate, one device gate and one place to look. The look is kept in one design record rather than in these rules so that a page's behaviour and its appearance are each written once and cannot drift into two versions. The `pages` entry is how DK-32 lets the projection show a page it did not draw, and the kitchen agent's is the natural owner.

2. **KW-2. The kitchen is on the house LAN only, with no public hostname and no login.** The kitchen binds where the deck binds (DK-37): the NUC's LAN address and loopback, never a WAN side, never behind the `assistant` project's Cloudflare tunnel or any proxy, and no router port is forwarded to it (DK-2). It is reached by the names of the house certificate only. It asks no login, sets no cookie and holds no secret in the page (DK-12). Its person is the admitted device's `person` (DK-8, DK-10). Reason: the kitchen holds the household's medical restrictions and who is away when (KS-1's reasoning); the house LAN, the device list and TLS are the walls around it, and a public hostname would make them the only walls between the internet and a store that accepts writes. DK-12's "a page that can change nothing has little to protect" no longer holds once a page writes; KW-3 is how far the protection goes.

### The writes: a narrow amendment to DK-12

3. **KW-3. The daemon accepts `POST` on `/kitchen/api/*` only, from an admitted device, with the Origin check of DK-37, and such a request changes the kitchen store only.**
   - **The amendment.** DK-12 said the deck changes nothing and `DeckApp.handle` answers every method but `GET` with `405`. This spec amends that to: every non-`GET` request stays `405`, except a `POST` whose path begins `/kitchen/api/`.
   - **The order of checks** is DK-37's, unchanged: Host (`403`), then Origin, which for a `POST` must be `https://<one of the certificate's names>:<port>` (`403`), then the device gate of DK-8 (`403` and the refusal page), then the route. A `POST` to any other path is `405` after the Origin check, as today.
   - **What a write may change.** A `POST` on `/kitchen/api/*` calls one operation of KS-16 and nothing else. It never writes `config/autobot.toml`, never approves, labels or removes a device, never changes a setting of the daemon, the listener or an agent, never starts a command, never reads a credential, and never writes anything under `run/` but its log line (DK-36).
   - **The body** is JSON, at most 64 KiB; a larger body, a body that is not JSON, or JSON that does not match the endpoint's arguments is `400` with one line. A `Content-Type` other than `application/json` is `415`.
   - **Who asked.** Every write is made with `source` = `web` or `display` (KW-4), `person` = the admitted device's `person`, and `device` = the admitted device's MAC (KS-4, DK-10). The page may not set any of the three: the daemon fills them from the gate's `Admitted` and discards whatever the body carries.

   Reason: this is the first surface of the deck that writes, and the amendment must be as narrow as the thing that needs it. Scoping it to one path prefix, one store and the three checks already built keeps DK-12's reason true for everything else on the deck: a tap on a phone can set Tuesday's dinner and cannot approve a tablet, because the second needs a method on a path the daemon still answers `405`. Filling `person` and `device` from the gate, not the body, is what makes KS-4's journal line honest about who asked.

4. **KW-4. Each write carries `source = "web"` or `source = "display"`, and the device's person.** A write from the planner is `web`; a write from the display is `display`. The page says which it is in the request path (`/kitchen/api/...` from the planner, `/kitchen/api/...` with the `X-Kitchen-Surface: display` header from the display) and the daemon writes the journal line (KS-4) with that source, the admitted device's `person` and its MAC. A header value other than the two is `400`. Reason: KS-4 named `web` and `display` as two sources so that the household can tell a tap on the tablet after dinner from an edit on a phone, and KA-13 chose `voice` over `agent` for the same reason. The person comes from DK-8's list, where the owner put it, and from nowhere else.

### The kitchen API

5. **KW-5. The kitchen API is `GET` endpoints for the collections and the derived views, each with its version, and `POST` endpoints that call the operations of KS-16.** It lives in `src/autobot/daemon/kitchen_api.py`, a module that does no drawing and holds no socket, and is dispatched by `DeckApp.handle` after the checks of KW-3. Every response is JSON, `Cache-Control: no-store`.

   **Reads (`GET`):**

   | Endpoint | Returns |
   | --- | --- |
   | `/kitchen/api/household` | The `Household` (KS-7) and `household.json`'s `version`. |
   | `/kitchen/api/people` | The `Person` list (KS-8) and its version. |
   | `/kitchen/api/ingredients` | The `Ingredient` list (KS-9) and its version. |
   | `/kitchen/api/recipes` | The `Recipe` list (KS-10) and its version; `?name=` for one. |
   | `/kitchen/api/pantry` | The `PantryItem` list (KS-11) with each item's `pantry_status` (KS-15) and its version. |
   | `/kitchen/api/weeks` | The `start_date` and `status` of every week that exists. |
   | `/kitchen/api/weeks/<start_date>` | The `Week` (KS-12), its version, the attendance of each night (KS-14), the shopping list split into delivery and produce (KS-14), and the week's ratings. `current` stands for the week that holds today in the household's timezone. |
   | `/kitchen/api/weeks/<start_date>/alternatives/<date>` | The candidates of KA-6 for that night, `?n=` at most 5. Writes nothing. |
   | `/kitchen/api/versions` | Every collection's version and the current week's, in one object (KW-7). |

   **Writes (`POST`),** each calling the operation named with the body's arguments and KW-3's three fields, and returning either the written document with its new version or the operation's one-line refusal as `409` with `{"refused": "<the line>"}`:

   | Endpoint | Operation |
   | --- | --- |
   | `/kitchen/api/household` | `set_household` |
   | `/kitchen/api/people` | `upsert_person` |
   | `/kitchen/api/ingredients` | `upsert_ingredient` |
   | `/kitchen/api/recipes` | `upsert_recipe` |
   | `/kitchen/api/recipes/experiment` | `add_experiment_recipe` |
   | `/kitchen/api/recipes/<name>/rating` | `add_rating` |
   | `/kitchen/api/pantry` | `upsert_pantry_item` |
   | `/kitchen/api/pantry/observe` | `observe_pantry` |
   | `/kitchen/api/weeks` | `get_or_create_week` |
   | `/kitchen/api/weeks/<start_date>/goals` | `set_goals` |
   | `/kitchen/api/weeks/<start_date>/override` | `set_override` |
   | `/kitchen/api/weeks/<start_date>/slot` | `set_slot` |
   | `/kitchen/api/weeks/<start_date>/swap` | `swap_slots` |
   | `/kitchen/api/weeks/<start_date>/lock` | `lock_slot` |
   | `/kitchen/api/weeks/<start_date>/extra` | `add_extra_item` |
   | `/kitchen/api/weeks/<start_date>/accept` | `accept_week` |
   | `/kitchen/api/undo` | `undo(device)` (KS-23) |
   | `/kitchen/api/import` | `import_seed` (KW-12), `source = "import"` is **not** used: the write is `web` with the person, since it is a person's act from a page. |
   | `/kitchen/api/plan` | Starts the planning turn (KW-6). |
   | `/kitchen/api/ask` | One free-text turn to Mother about the week (KW-6). |

   A version the page sends with a write (`version` in the body) is passed to the store's versioned write, so a stale page gets KS-2's refusal and refetches. A `GET` on an unknown path under `/kitchen/api/` is `404`; a `POST` to a read-only endpoint is `405`. Reason: KS-16 is the only way anything changes the store, and the API is a thin door to it, as the tools are (KA-5): one endpoint per operation, the refusal passed through in the operation's own words, no check of the domain added or skipped. The versions are what KS-2 was written for: a page refetches what changed and a write built on a stale view is refused instead of overwriting.

6. **KW-6. "Make my week" and "ask" run through Mother, and the page watches them.**
   - **`POST /kitchen/api/plan`** with the week's `start_date` asks the daemon to run the planning turn of KA-12 in a session of the daemon's own for that device: Mother's `plan my week` workflow, with the device's `person` and MAC as the asker (KA-13), `source = "web"`. The response is `202` with a `turn` id. The turn's progress is published on the event stream (KW-7) as `plan` events: `started`, one `slot` per `set_slot` with the date and the result or refusal, `done` with Mother's `explain_plan` summary, or `failed` with one line.
   - **`POST /kitchen/api/ask`** with the `start_date`, a `date` (optional) and up to 500 characters of `text` asks Mother one turn in the same session, with the week in her context (KA-4); the response is `202` with a `turn` id, and her answer arrives as an `ask` event with her text and the slots she changed, if any. Her writes are KA-5's and KA-13's: through the operations, tagged `web`, refused by code.
   - **One turn at a time per device.** A second `plan` or `ask` while one runs is `409` with one line.
   - **Mother's chain.** The turn runs on Mother's model chain, local then `gemini` (IS-18, KA-2). While `GAMEON1` is away the planning turn still runs, on `gemini`, as Mother does; while neither answers, the turn fails with the one line and the page says so. No hosted planning model is added here either.
   - **The page never plans.** The page sends the request and draws the events; it computes no candidate, chooses no recipe and writes no slot of its own during a turn.

   Reason: the owner wants the assistant to make the week, and the assistant is Mother (KA-2). The page is a second door into the same session machinery the room and the deck already have (DK-9), not a second planner, and KA-12's workflow, with its refusals and its one-line rationale per slot, is what shows up as progress. A typed question to Mother is the "typed command" the deck spec left out (DK "Not in this spec"), admitted here for one agent and one subject, because planning a week is a thing a person does with a thumb, not a wake word.

7. **KW-7. `GET /kitchen/events` is a server-sent event stream of store version changes, so a page refetches instead of polling.**
   - **The stream.** `text/event-stream`, over the same TLS and after the same checks as every `GET` (KW-3). It sends one `version` event whenever any collection's version or any week's version changes, carrying the object of `/kitchen/api/versions`; the `plan` and `ask` events of KW-6 for that device's turns; and a `ping` comment every 15 s so a kiosk's connection stays open. A page that connects gets one `version` event at once.
   - **What it carries.** Versions and turn progress only: no document, no journal line, no MAC, no transcript. The page refetches the endpoint whose version moved.
   - **Where it comes from.** The daemon's `KitchenStore` (KS-6) publishes a version change to the daemon's event publisher after each write, from whichever door wrote (a tool, the keyword agent, a page, `undo`); the stream relays it. The daemon's own `run/daemon.sock` (DK-6) gains the same line, `kitchen-version`, so the face and `make deck-status` can see it.
   - **No second copy of the logic.** The JavaScript draws what the API returns and asks for what the API offers (DK-29). Attendance, the shopping list, candidates, restrictions, aliases and the locked-slot rule are never computed, checked or guessed in the page: a slot the page thinks it may set and the store refuses is drawn as refused, in the store's words.

   Reason: a tablet on the counter must show tonight's dinner changed when the owner said "we're eating out tonight" in the room, without polling a store every second; a version stream costs one line per write. Server-sent events are one `GET` the standard library already serves, and they need none of the WebSocket's binary frames. DK-29 and IC-23 are why the page holds only what it draws: a copy of `attendance` in JavaScript would drift from `views.py`, and a restriction checked only in the browser would be no check at all.

8. **KW-8. Every refusal on a page is the store's one line, drawn where the action was.** A `409` from a write is shown beside the control that asked, in the operation's words ("Tuesday is locked"; "Tacos: Sam's reflux, tag tomato"), and the page refetches what it showed. A KS-20 low-confidence resolution comes back as a `409` carrying `candidates`, and the page draws the three as buttons; tapping one repeats the write with that `ingredient`. The page never retries on its own and never rewords a refusal. Reason: KS-16's reason is that a mistyped page meets the same refusal a confused model does; showing the line as written is how the household learns the rules, and the candidate buttons are the page's form of KA-15's one question.

9. **KW-9. The API serves one household and never a file.** No endpoint returns a path, a journal line, the raw `journal.jsonl`, an export, or the `[[devices]]` list; `import` and `export` of KS-24 are the command line's except KW-12's seed upload. Reason: DK-36's shape for the daemon's log and KS-24's export refusal are both about keeping the house's data from leaking by habit; a page that could download the journal would be the leak.

10. **KW-10. The pages and the API are NUC only, as the daemon is.** They are served by the daemon, which refuses to start off the NUC (DK-7, TS-11), and they read the store at `data/kitchen/` or `AUTOBOT_KITCHEN_DIR` (KS-1). Reason: the store is on the NUC and nowhere else (KS-1), and the daemon is its one writer (KS-6).

### The planner, on a phone

11. **KW-11. The planner is mobile-first: one column, big tap targets, no drag-and-drop, readable with a thumb.** Every control is at least 44 CSS pixels tall; every list is one column; nothing is dragged; nothing needs a hover; every screen works at 360 pixels wide and in Chrome on Android and iOS. It is drawn in the kitchen's design (KW-1), the planner's type scale, grid and components. Reason: the owner plans the week on his phone, standing in the kitchen, and the outside draft's "big tap targets, no drag-and-drop" is the right brief for that. The deck's console chrome would be in the way of a form, so the kitchen has a design of its own, light and plain, and these measures are the ones it is built around.

12. **KW-12. One-time setup is a set of plain forms over the collections.** The planner's **Setup** section has:
    - **Household:** `name`, `timezone`, `week_start`, `produce_source`, `owner` (KS-7).
    - **People:** each `Person` of KS-8 with `display_name`, `restrictions` and `dislikes`/`likes` as tag lists, and presence rules added one at a time by kind (`away_range` with two dates, `recurring` with an anchor date, `default_home`). It shows, beside each person, whether a `[[devices]]` entry names them, read from the API as a yes or no only.
    - **Pantry targets:** each `PantryItem` with its `tracking`, `target`, and its newest observation with its age (KS-15); a level picker of KS-11's six levels writes an observation.
    - **Recipes:** add, edit and rate. A recipe form over KS-10 with ingredients picked from the ingredient list or typed (typed names go through `resolve_ingredient`, and a low confidence is KW-8's three buttons), steps with an optional timer, `cuisine_tags`, `effort`, `trigger_tags`, `source`. Rating is a thumbs up or down with the week.
    - **Import the seed:** a file picker that uploads a seed JSON (KS-24's shape) to `/kitchen/api/import`, which validates it whole and refuses with the first fault before writing anything, as the command line does. It replaces what was there and says so first, in one confirmation.

    Reason: these are the collections of KS-7 to KS-11 and no more; the forms are how the household gets into the store before the first week, and the seed import is the draft's P0 made reachable from a phone. Trigger tags are edited here because the kitchen store spec's open question recommended "in the seed first, with the planner editing it later", and this is the planner.

13. **KW-13. "Make my week" is four screens, then the planning turn.** From the planner's home, **Make my week** opens on the current week (or next week, when the current one is `accepted`) and walks:
    1. **Who's home.** A grid of seven columns (the week's dates) by the people; each cell shows `attendance` as the API computes it and a tap toggles an override (`set_override`). A tap on a date's header sets the slot's `kind` to `not_home` or back to `cook`.
    2. **Cuisines.** One tile per `cuisine_tag` in the recipe library; a tap cycles the tile through three states, *yes*, *no*, *neither*, writing `cuisines_yes` and `cuisines_no` (`set_goals`).
    3. **Chips and effort.** The week's `chips` as toggles, with last week's chips offered first, and an effort picker per night (`effort_by_day`), each defaulting to last week's value for that weekday; a tap writes `set_goals`.
    4. **Free text.** `notes`, one text field, written by `set_goals`.

    Then **Make my week**, one button, posts `/kitchen/api/plan` (KW-6) and shows progress: the seven day cards filling as `plan` `slot` events arrive, each with Mother's one-line rationale, a refused slot marked with the store's line, and *done* opening the review screen (KW-14). "Remembered from last week" means read from the previous week's `goals` through the API, not stored in the page. Reason: the owner's flow, in the owner's words. Three-tap cycling and chips are what a thumb can do in a kitchen; defaults from last week are what make the second week take a minute. The grid writes overrides because KS-14 puts an override first in attendance's order, which is what "tap to override a night" means.

14. **KW-14. The review screen is seven day cards, each offering swap, lock, change kind and ask.** Each card shows the date, the attendees' first names, the slot's `kind`, `recipe`, `servings`, `rationale` and lock state, with:
    - **Swap:** fetches `/alternatives/<date>` (KA-6, three candidates) and shows them as cards with their `notes`; a tap writes `set_slot` with that recipe and a rationale of "chosen on review".
    - **Lock:** `lock_slot` on and off.
    - **Change kind:** `cook`, `leftovers` (with a recipe picked from the week's other slots), `eat_out`, `not_home`, through `set_slot`.
    - **Ask:** a text field posting `/kitchen/api/ask` with that `date`; Mother's answer and any slot she changed arrive as `ask` events and the card refetches.

    A locked slot's swap and change kind are drawn disabled, and the store's refusal is shown if one gets through (KW-8). Beneath the cards, the shopping list's delivery and produce halves as the API computes them. Reason: the review is where the household overrules the assistant, and swap, lock and kind are the three things KS-16 lets a person do to a slot. The three alternatives are KA-6's, computed by code with the restrictions already excluded, so a swap cannot put a trigger on a restricted night. Ask is for everything else, and it is Mother's because she is the one who can hold a conversation (KA-15's reasoning).

15. **KW-15. Accept week freezes the week.** One button posts `/accept`; the week's `status` becomes `accepted` (KS-22), the review screen's controls that the store now refuses are drawn disabled, and the lists stay editable through **Add to list** (`add_extra_item`). An accepted week shows **Undo accept** for the device that accepted it, which posts `/undo` and works only while that acceptance is that device's newest write (KS-23). Reason: KS-22's flow; the lists are what the household shops from, so they must still grow.

16. **KW-16. The direct editor skips the assistant.** From the planner's home, **Edit the week** opens the review screen of KW-14 for any week, with a seventh control per card, **Pick**, which lists the recipe library (filtered by `cuisine_tags` and `effort`, searched by name) and writes `set_slot` with the pick and no rationale. The store's refusals apply unchanged. Reason: the owner said "for anyone who wants to skip the assistant", and a person who knows what Thursday is should not have to plan a week to set it. The restriction check is KS-17's and is not weaker here.

### The display, on the Pixel Tablet

17. **KW-17. The display is `/kitchen/display`, for the Pixel Tablet in kiosk mode, readable at two metres.** Body type is at least 28 CSS pixels and headings at least 48; no control is smaller than 64 CSS pixels; nothing scrolls on the home view. It is drawn in the kitchen's design (KW-1), the display's type scale and layout, in the same light theme as the planner. It has four views, each reached by a tap on a fixed bottom bar: **Home**, **Recipe**, **Lists**, and **Timers** as a strip visible across the other three (KW-19). Reason: the tablet is docked on a counter and read from the stove; the outside draft's "readable at two metres" is the brief, and the measures are this spec's choice.

18. **KW-18. Home is tonight's card, who's eating, servings, the week strip and the list counts.** Tonight's slot of the current week (KS-12) as the API gives it: the recipe or the kind in words, the attendees' first names, `servings`, and the rationale in one line; a strip of the seven days with each night's dish; the counts of the delivery list and the produce list. Tomorrow's dish is named beneath tonight's after 20:00 in the household's timezone. A tap on tonight's card opens Recipe mode for it. Reason: "what's for dinner" is the kitchen's question, and the display answers it without being asked.

19. **KW-19. Recipe mode is large type, ingredients scaled, step by step, with one-tap concurrent timers that run in the page and sound through WebAudio.**
    - **Ingredients** scaled by `servings / servings_base` (the API scales them; the page draws the numbers), with an optional ingredient marked.
    - **Steps** one at a time, large, with *next* and *back*; a step with `timer_seconds` shows one timer button labelled with its length.
    - **Timers.** A tap starts a timer named for its step; several run at once; each is drawn in the timers strip on every view with its remaining time, and at zero it sounds a tone rendered by WebAudio in the page, repeats every 10 s until tapped, and is marked done. Timers are the page's own: they are not written to the store, not sent to the daemon, and not known to voice. They move to the daemon only after the display has been used for a few weeks, because a daemon timer needs a session-to-device route for the sound and a place to live across a daemon restart, and the voice form belongs to the kitchen skill, not here.
    - **Survival.** Running timers are kept in the page's `localStorage` with their end times, so a reload or a kiosk restart within the timer redraws them; `localStorage` holds nothing else of the kitchen.

    Reason: the recipe is read from the stove, where the hands are wet and the eyes are far away. WebAudio is already the deck's playback path (DK-13) and runs offline on the device; a timer that lived on the daemon could be set by voice but would need a round trip to sound and would die with the daemon, so the first build keeps it in the page.

20. **KW-20. Lists is the delivery list and the produce list, with produce check-off.** The shopping list of KS-14 as the API computes it for the current week, in its two halves, sorted by category then name. The produce list has a check box per line; checking one is kept in the page's `localStorage` for that week's version and is cleared when the week's version changes, since the list is derived and is not written. The delivery list has no check box. Reason: the produce list is what someone carries to the store by hand (`produce_source`, KS-7), and a check mark on a derived list is a reading aid, not state (KS-13); writing it to the store would be maintaining what should be derived. The delivery list waits for fulfilment, which is not here (Not in this spec).

21. **KW-21. The after-dinner thumbs prompt writes a `Rating` as `source = "display"`.** From 19:30 in the household's timezone until the end of the day, when tonight's slot is `cook` with a recipe and no rating exists for it this week, Home shows one prompt, "How was <recipe>?", with a thumbs up and a thumbs down. A tap writes `add_rating(recipe, week, thumbs, person)` with `person` left empty (the tablet's `[[devices]]` `person` is the household, not an eater) and `source = "display"` (KW-4), then the prompt is gone for the night. It is never spoken. Reason: KA-6's ranking needs ratings to arrive, and the kitchen skill spec's open question recommended the display ask rather than the voice; a tap after dinner is the cheapest rating there is. The person is left empty because the tablet is everyone's, and a rating attributed to the wrong person would steer KA-6's ranking wrongly.

22. **KW-22. The display reconnects on its own and survives a reload.** When the event stream (KW-7) drops, the page reconnects with a backoff from 1 s to 30 s, refetches the versions and redraws; while disconnected it shows a small *reconnecting* mark and keeps drawing what it had. A reload returns to the view it was on, with its timers (KW-19) and its check marks (KW-20). The page keeps no document in `localStorage`: it refetches on load. Reason: a kiosk is unattended, and the daemon restarts at boot and on `make deck-down`; a display that showed a stale week silently would be worse than one that said it was reconnecting.

### The kiosk: what the owner does, and autobot does not

23. **KW-23. The kiosk is the owner's to set up, and nothing in autobot installs any of it.** For the Pixel Tablet to show the display, the owner:
    - approves it on the Deck screen (DK-8, DK-35) by its hardware MAC or a static per-network MAC on the house Wi-Fi, labelled as the kitchen tablet, with a `person` of his choosing;
    - installs the house certificate authority of DK-38 on it, as an Android user certificate;
    - puts Chrome, or Fully Kiosk Browser, or Android's app pinning, on `https://branch.local:8443/kitchen/display`, and keeps the screen on while docked.

    Nothing in autobot approves the tablet, installs the certificate, installs an app, pins one or changes a tablet setting; no `make` target and no screen does. An agent never does any of it either (`AGENTS.md`). The display works in any browser that meets DK-37 and DK-38, and the kiosk app is the owner's convenience, not a dependency. Reason: DK-8 makes approval the owner's act, DK-38 makes trust the owner's act, and a tablet's settings are outside the repository. A dependency on one kiosk app would be a dependency autobot cannot test or ship.

### Constraints and tests

24. **KW-24. The pages add no speech path and reach nothing outside the house.** They capture no audio, play nothing but KW-19's timer tones, run no speech recognition and no speech synthesis, and call no host but the NUC (`CN-1`, `CN-2`, DK-36). The kitchen's voice is the kitchen skill's (KA-19), through the listener and the deck. Reason: the constraints outrank this spec, and a page with a `getUserMedia` call already in the same application is where a habit would break them.

25. **KW-25. Tests drive `DeckApp.handle` as a pure function with the fake gate and the fake `KitchenStore` for every route, every refusal and the Origin check; no browser, no port (DK-40).**
    - Every `GET` endpoint of KW-5 against the in-memory `KitchenStore` of KS-5 seeded from `tests/fixtures/kitchen/seed.json` (KS-26), with a fixed clock; every `POST` endpoint writing and returning the version; every refusal of KS-17 to KS-23 passing through as `409` in the operation's words; KS-2's stale-version refusal; KW-3's `405` on every other path, `400` and `415` on bad bodies, the Origin `403`, and the device gate's `403` with the fakes of `tests/daemon/daemon_fakes.py`.
    - KW-3's filling of `source`, `person` and `device` from the admitted device, discarding the body's; KW-4's `display` header; KW-21's empty person.
    - KW-6's `plan` and `ask` with the fake language model of `tests/agents/agent_fakes.py` answering scripted tool calls, and the `plan` events in order; the `409` on a second turn.
    - KW-7's stream: the `version` event on a write by a tool, by the keyword agent and by a page, read from the publisher without a socket.
    - The pages' JavaScript holds only what it draws; the review of the page is that no function of it computes attendance, a list, a candidate or a check.
    - No test opens a port, loads a page, needs Chrome, reads `data/kitchen/`, asks a model or plays a sound.

    Reason: DK-40 fixed the shape, `tests/daemon/test_daemon_web.py` already drives `DeckApp.handle` this way, and the two seams this spec stands on, the gate and the store, have fakes made for it.

## Not in this spec

- **Fulfilment:** no ordering, no cart, no grocer integration of any kind, and no particular grocer: the owner shops at Giant Eagle in Columbus, Ohio, and the application may one day serve many grocers, so when fulfilment comes it is a modular part, not built around one store. For now the pages do list-making and gathering only: a list always at hand, and workflows to manage acquiring that list and confirming what has been bought so the household knows what it has. Lists (KW-20) carries a plain mark that a grocer will someday connect, and nothing behind it. Acting as the owner through a grocer's OAuth would cut across GC-4 and needs its own ADR first.
- **Authentication** of people on a page: DK-12 stands for everything but KW-3's writes; a person is the device's `person`.
- **Timers on the daemon or by voice:** not built (KW-19).
- **A toast for voice writes:** wanted, not built. When a write arrives by voice (`source = "voice"`), the display will show a one-line toast for 8 s ("Sam: we're out of eggs"), built from the `version` event plus one refetch of the journal's newest line through a new read endpoint, because the house should see what autobot heard. It waits on KW-9, since that endpoint would be the first to return a journal line (Open Questions).
- **Breakfast, lunch, nutrition:** the kitchen store's non-goals.
- **A kitchen screen in the terminal user interface:** none (KS-6).
- **A new content kind** for the projection: the kitchen page is framed as DK-30's `page`.

## Settled without asking

- **Derived (DK-4, DK-22, IC-3).** One application, standard library, static pages, no framework, no build step, `default-src 'self'`, fonts served by the daemon with their licences (KW-1).
- **Derived (`DESIGN.md`, the kitchen's design).** The pages' look is the kitchen's design record, not DK-22's console; this spec keeps behaviour and measures only, and names no colour, face or component style of its own (KW-1, KW-11, KW-17).
- **Derived (DK-2, DK-37, DK-38).** LAN bind only, no tunnel, no forwarded port, the house certificate's names only (KW-2).
- **Derived (DK-8, DK-10, DK-12).** No login; the person is the admitted device's `person`; `person` and `device` filled from the gate, never from the body (KW-2, KW-3).
- **Derived (DK-37).** The check order Host, Origin, gate, route is unchanged; the Origin check applies to every `POST` (KW-3). `src/autobot/daemon/web.py` already has it in this order.
- **Derived (KS-16, KA-5).** One endpoint per operation, the refusal passed through verbatim; the API adds no check (KW-5, KW-8).
- **Derived (KS-2).** A write carries the page's version so a stale page is refused and refetches (KW-5).
- **Derived (KA-2, KA-12, IS-18).** The planning turn is Mother's workflow on her chain; no hosted planner (KW-6).
- **Derived (KA-6).** Swap's three alternatives are `propose_alternatives`, restrictions already excluded (KW-14).
- **Derived (DK-29, IC-23).** The JavaScript holds only what it draws (KW-7, KW-25).
- **Derived (DK-32).** The kitchen page is framed through the `kitchen` agent's `pages` entry, `https` only (KW-1).
- **Derived (DK-36, KS-24).** No endpoint serves the journal, an export, a path or the device list (KW-9).
- **Derived (DK-7, TS-11, KS-1).** NUC only, store at `data/kitchen/` or `AUTOBOT_KITCHEN_DIR` (KW-10).
- **Derived (KS-22, KS-23).** Accept freezes; undo of the acceptance is one step for the device that accepted (KW-15).
- **Derived (KS-13).** Produce check-off is not written to the store; it is a reading aid in `localStorage` keyed to the week's version (KW-20).
- **Derived (DK-8, DK-35, DK-38, `AGENTS.md`).** Approval and the certificate are the owner's acts; nothing in autobot installs on the tablet (KW-23).
- **Derived (`CN-1`, `CN-2`, DK-36, KA-19).** No audio path but the timer tone (KW-24).
- **Derived (DK-40, KS-5, KS-26).** Tests on `DeckApp.handle`, the fake gate and the fake store, no port (KW-25).
- **Default.** The API module is `src/autobot/daemon/kitchen_api.py` and the pages are under `src/autobot/deck/static/kitchen/`, beside the deck's static files, because the daemon serves both from one dispatch and one static root (KW-1, KW-5).
- **Default.** The display is `/kitchen/display` and the planner is `/kitchen/`, one application with two entry paths (KW-1).
- **Default.** The display's source is signalled by an `X-Kitchen-Surface: display` header, since both faces call the same endpoints (KW-4).
- **Default.** Bodies are JSON at most 64 KiB; `400`, `415`, `409` and `405` as KW-3 and KW-5 give them.
- **Default.** `plan` and `ask` answer `202` with a turn id and report through the event stream, because a planning turn is several model rounds (KA-12) and a `POST` held open across them would time out on a phone (KW-6).
- **Default.** `ask` text is at most 500 characters; one turn at a time per device (KW-6).
- **Default.** The stream pings every 15 s; reconnect backoff is 1 s to 30 s (KW-7, KW-22).
- **Default.** The event line on `run/daemon.sock` is `kitchen-version` (KW-7).
- **Default.** The planner's measures are 44 CSS pixels per control at 360 pixels wide; the display's are 28/48-pixel type and 64-pixel controls (KW-11, KW-17). The kitchen's design builds its type scale and grid around them and may exceed them, never go below.
- **Default.** The seed import from a page is `source = "web"` with the person, because KS-4 reserves `import` for the command line's unattended write (KW-12).
- **Default.** "Make my week" opens on next week when the current one is accepted; tomorrow is named after 20:00; the thumbs prompt runs from 19:30 (KW-13, KW-18, KW-21).
- **Default.** A swap on review writes the rationale "chosen on review"; the direct editor's pick writes none (KW-14, KW-16).
- **Default.** The display's rating carries no `person`, because the tablet is everyone's (KW-21).
- **Default.** Timers survive a reload through `localStorage` end times, and repeat their tone every 10 s until tapped (KW-19).

## Changes needed elsewhere

- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md.** DK-12: amended for the kitchen writes, as KW-3 says: `POST` on `/kitchen/api/*` only, from an admitted device, with the Origin check, changing the kitchen store only; every other non-`GET` stays `405`. DK-4's routes gain `/kitchen/`, `/kitchen/display`, `/kitchen/api/*` and `/kitchen/events`. DK-32's `pages` gains the kitchen page as the `kitchen` agent's entry, the first `page` any agent produces. "Not in this spec" "Typed commands": the kitchen's `ask` is the one typed turn, to Mother, about the week. DK-6's socket gains `kitchen-version`. DK-22: its console style and type govern the deck's page only; the kitchen pages are drawn in the kitchen's design, and the `fonts/` directory also serves that design's two faces (Fraunces and Inter) with their licences.
- **docs/decisions/ (new ADR).** "The kitchen: the first web application that writes, served inside the house": the household's planner and display as pages of the daemon, writes accepted on one path to one store from approved devices, no login, no public hostname, Mother as the planner. It stands beside the still-unwritten deck ADR that supersedes ADR 0006's "no web interface is built", and depends on it. ADR 0006 is not edited.
- **docs/context/BRIEF.md.** "What it is not": "It is not a web application" no longer excludes a web application for the household; it becomes "It is not a web service: its pages, the deck and the kitchen, are served inside the house to approved devices and never from the internet". "Who it is for" names the people of the house on approved devices, the deck spec's change made good.
- **docs/context/INFRASTRUCTURE.md.** The Pixel Tablet as an approved device (its label, its person, that it uses a hardware or static MAC on the house Wi-Fi), its kiosk setup (the house certificate authority installed as a user certificate, Fully Kiosk or app pinning on `/kitchen/display`, screen kept on while docked), all done by the owner by hand.
- **AGENTS.md.** The kitchen pages: `/kitchen/` and `/kitchen/display` on the daemon, `src/autobot/daemon/kitchen_api.py`, the static pages, and that the kitchen API is the one place the deck accepts `POST`. Under "What not to touch": agents never approve the tablet, never install the certificate authority on it, and never install or pin a kiosk app.
- **docs/context/SCHEMA.md.** The kitchen API's shapes: each `GET` response (the collection with its `version`; the week with attendance, lists and ratings; the alternatives), each `POST` body and its `409 {"refused": ...}` with optional `candidates`, the `X-Kitchen-Surface` header, the `202 {"turn": ...}`; and the server-sent events `version`, `plan`, `ask`; the daemon socket line `kitchen-version`; the `kitchen` agent's `pages` entry; the journal's `source` values `web` and `display` with their first writers.
- **docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md.** KS-4's `web` and `display` sources now have their writers (KW-4); KS-6's "the kitchen pages, in their own spec" now has one; the open question "Where trigger tags are curated" is answered by KW-12.
- **docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md.** The open question "Ratings by voice or by display" is answered by KW-21: the display asks. KA-12's workflow is also started from a page (KW-6).
- **config/autobot.toml.** The `kitchen` `[[agents]]` table gains `pages = ["https://branch.local:8443/kitchen/"]`.
- **docs/context/ARCH.md.** The kitchen seam gains its third caller, the kitchen API in the daemon, and the daemon's pages gain the kitchen; `/kitchen/events` is a seam.
- **docs/context/GLOSSARY.md.** Add "planner", "display", "kitchen API", "kiosk", and "parchment", the kitchen design's theme.
- **CHANGELOG.md.** Under Unreleased, record the kitchen pages: the planner, the display, the kitchen API, the event stream and the DK-12 amendment.

## Open Questions

- **Journal lines on the toast.** Should KW-9 admit one read endpoint that returns the newest journal line, cut to its text and its person, with no MAC, no path and no history, so the display can show the voice-write toast? Recommended: yes, for that one line only, because the toast is the reason the endpoint exists and the rest of the journal stays unserved; but KW-9 is not amended until the household has weighed it.
- **Acquiring and confirming the list.** The owner wants workflows that manage the acquisition of the shopping list and its confirmation, so autobot knows what the household has, without any grocer integration. What form do they take? Not settled beyond that intent: today the delivery list has no check box (KW-20) and the produce check-off is only a reading aid in the page. Recommended: a confirm step that writes a pantry observation (`observe_pantry`, KS-21) for each line marked bought, so the list's own arithmetic stays derived; but whether that is a new screen of the planner or a mode of Lists, and whether it covers the delivery list, produce list or both, is not decided.
