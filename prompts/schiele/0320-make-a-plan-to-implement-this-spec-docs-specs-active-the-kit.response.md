---
run: schiele/0320
at: 2026-12-08T18:26:16.674Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/the-kitchen-pages-PLAN.md
template: plan
prompt-sha: f3b481a615f9
template-sha: 3ca94ccbd342
commit: f9cacf2+
attachments: []
read:
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - src/autobot/daemon/web.py
  - DESIGN.md
  - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
  - src/autobot/kitchen/operations.py
  - src/autobot/kitchen/store.py
  - src/autobot/kitchen/views.py
  - src/autobot/daemon/events.py
  - src/autobot/daemon/service.py
  - src/autobot/daemon/devices.py
  - tests/daemon/daemon_fakes.py
  - tests/kitchen/kitchen_fakes.py
  - src/autobot/daemon/tls.py
  - tests/daemon/test_daemon_web.py
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - docs/plans/active/the-kitchen-store-PLAN.md
  - src/autobot/kitchen/models.py
  - src/autobot/deck/static/index.html
  - src/autobot/daemon/sessions.py
  - src/autobot/config.py
  - tests/agents/agent_fakes.py
  - Makefile
  - src/autobot/daemon/control.py
  - docs/plans/active/the-deck-and-the-daemon-PLAN.md
  - src/autobot/daemon/projection.py
outcome: success
usage:
  input: 710569
  output: 25659
  peak: 181537
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
type: plan
title: The kitchen pages
authority: prescriptive
status: active
describes:
  - src/autobot/daemon/kitchen_api.py
  - src/autobot/daemon/web.py
  - src/autobot/daemon/tls.py
  - src/autobot/daemon/service.py
  - src/autobot/daemon/sessions.py
  - src/autobot/kitchen/views.py
  - src/autobot/deck/static/index.html
  - src/autobot/deck/static/kitchen/index.html
  - src/autobot/deck/static/kitchen/kitchen.css
  - src/autobot/deck/static/kitchen/kitchen.js
  - src/autobot/deck/static/fonts/fraunces.woff2
  - src/autobot/deck/static/fonts/fraunces-OFL.txt
  - src/autobot/deck/static/fonts/inter.woff2
  - src/autobot/deck/static/fonts/inter-OFL.txt
  - tests/daemon/daemon_fakes.py
  - tests/daemon/test_daemon_kitchen_api.py
  - tests/daemon/test_daemon_kitchen_writes.py
  - tests/daemon/test_daemon_kitchen_events.py
  - tests/daemon/test_daemon_kitchen_turns.py
  - tests/daemon/test_daemon_kitchen_pages.py
  - tests/daemon/test_daemon_web.py
provenance:
  - run: schiele/0319
    at: 2026-12-08T18:26:16.674Z
    mode: create
---

# The Kitchen Pages — Implementation Plan

Implements the The kitchen pages: the planner on a phone and the display on the Pixel Tablet spec (`docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md`), under the kitchen's design (`docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`).

This is an initial plan. What exists: the kitchen store with every operation of KS-16 and the views of KS-13 (`src/autobot/kitchen/`), the in-memory fake and the seed (`tests/kitchen/kitchen_fakes.py`, `tests/fixtures/kitchen/seed.json`); the daemon's pure dispatch `DeckApp.handle` with the Host, Origin and gate checks in DK-37's order, answering every non-`GET` with `405` and never reading a body; the TLS handler that writes one `Content-Length` body per response; `DaemonPublisher` on `run/daemon.sock`; `Sessions` with one session per device and `say()` putting a typed turn to a session; `AgentConfig.pages` and the projection's `page` kind. What does not exist: `src/autobot/daemon/kitchen_api.py`, `src/autobot/deck/static/kitchen/`, a `KitchenStore` held by the daemon (`DaemonServices` has none), a streaming response, the two kitchen faces in `fonts/`, and the whole of the kitchen skill: `src/autobot/kitchen/planning.py` (`propose_alternatives`, KA-6), the kitchen tools and Mother's planning workflow (KA-12), and the `kitchen` agent (`ROUTE_AGENTS` does not admit the name). The alternatives endpoint and the `plan` and `ask` turns stand on that unbuilt work; step 6 builds the daemon's side of them against a seam and says what lands only with the kitchen skill.

The order is: the store in the daemon and its version events; the amendment to the dispatch; the reads; the writes; the stream; the turns; then the pages: the shell and the design's stylesheet, the planner, the display; and the test sweep.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| KW-1 One application at `/kitchen/`, served by the daemon, nothing from outside, the kitchen's design, two faces, a deck link, a `pages` entry | `DeckApp` serves `/`, `/static/*`, `/s/*`, `/ws`, `/status` only; `fonts/` has Michroma, Plex Mono, DSEG7; `index.html` has no kitchen link; no `kitchen` agent exists | Routes `/kitchen/`, `/kitchen/display`, `/kitchen/static/*` (step 2); one `index.html` served for both faces with the surface stamped in (step 7); Fraunces and Inter with OFL files (step 7); the deck's link (step 7); the `pages` entry waits on the kitchen skill (Changes needed elsewhere) |
| KW-2 LAN only, no login, person from the gate | Bind, certificate names and gate are DK-37's and DK-8's today | Implemented (no change) for the bind and the gate; the person is read from `Admitted.device.person` (step 2) |
| KW-3 `POST` on `/kitchen/api/*` only, same check order, store only, 64 KiB JSON, `415`, `400`, fields from the gate | `_dispatch` answers `405` to every non-`GET` after the Origin check; `handle` never reads `body` | The one exception for the prefix after the Origin check and the gate; body parsing; `Asker` built from `Admitted` and the body's three fields discarded (step 2) |
| KW-4 `source` `web` or `display` by header, else `400` | Nothing | `X-Kitchen-Surface` read in step 2 |
| KW-5 The reads and the writes, versions, `409 {"refused"}`, `404`/`405` | Nothing | `kitchen_api.py`: reads (step 3), writes (step 4), alternatives (step 6) |
| KW-6 `plan` and `ask` through Mother, `202` and a turn id, events, one turn per device | Nothing; the kitchen tools and KA-12 are not built | The `TurnRunner` seam, the `202`, the `409`, the `plan`/`ask` events relayed (step 6); Mother's turn itself lands with the kitchen skill |
| KW-7 `GET /kitchen/events` server-sent, `version` at once, pings, `kitchen-version` on `run/daemon.sock`, no logic in the page | Nothing; `Response` has no stream; the daemon holds no `KitchenStore` | `PublishingKitchenStore` and `KitchenEvents` (step 1), `Response.stream` and the handler's streaming write (steps 2 and 5), the review test of the JavaScript (step 10) |
| KW-8 Refusals drawn beside the control, candidates as three buttons, no retry, no rewording | Nothing | The refusal line and candidate row in `kitchen.js` (steps 7 and 8); `409` with `candidates` from the API (step 4) |
| KW-9 No file, no journal but its newest line cut to text and person | Nothing | `/kitchen/api/journal/newest` (step 3); the no-path, no-MAC test (step 10) |
| KW-10 NUC only, store at `data/kitchen/` or `AUTOBOT_KITCHEN_DIR` | The daemon refuses off the NUC (`require_nuc`); `kitchen_dir()` exists | Implemented (no change) for the refusal; `DaemonServices` opens `FileKitchenStore(kitchen_dir())` (step 1) |
| KW-11 Mobile-first planner, 44 px controls, 360 px, no drag, no hover | Nothing | The planner's grid and controls in `kitchen.css` from the design's planner scale (steps 7 and 8) |
| KW-12 Setup forms over the collections, device yes/no beside a person, seed import with one confirmation | Nothing | Setup screens (step 8); `has_device` on `/kitchen/api/people` (step 3); `/kitchen/api/import` (step 4) |
| KW-13 Make my week: four screens, then the turn with progress | Nothing | Step 8 for the screens; progress drawn from `plan` events (steps 6 and 8) |
| KW-14 Review: seven day cards with swap, lock, change kind, ask; lists beneath | Nothing | Step 8 |
| KW-15 Accept freezes; Add to list; Undo accept for the accepting device | Nothing | Step 8 over `/accept`, `/extra`, `/undo` (step 4) |
| KW-16 Edit the week: the review screen with Pick | Nothing | Step 8 |
| KW-17 Display at `/kitchen/display`, 28/48 px type, 64 px controls, Home does not scroll, four views | Nothing | Step 9 from the design's display scale |
| KW-18 Home: tonight, who, servings, week strip, counts, tomorrow after 20:00, voice toast | Nothing | Step 9; `today` and `local_time` in the week response (step 3) |
| KW-19 Recipe mode: scaled ingredients, steps, WebAudio timers in `localStorage` | Nothing | `?servings=` scaling on `/kitchen/api/recipes` (step 3); the Recipe view and timers (step 9) |
| KW-20 Lists with produce check-off keyed to the week's version | Nothing | Step 9 |
| KW-21 Thumbs prompt from 19:30, `add_rating` with empty person as `display` | Nothing | `/recipes/<name>/rating` takes an empty `person` (step 4); the prompt (step 9) |
| KW-22 Reconnect with backoff, reconnecting mark, reload returns to the view | Nothing | Step 9 (shared stream client in step 7) |
| KW-23 The kiosk is the owner's; nothing installs | Nothing installs anything today | Implemented (no change); nothing is added |
| KW-24 No speech path; nothing outside the house | Nothing | The pages call `/kitchen/api/*` and `/kitchen/events` only, play only the timer tone; checked by the review test (step 10) |
| KW-25 Tests drive `DeckApp.handle` with the fake gate and fake store, no port | `tests/daemon/test_daemon_web.py` drives `handle`; `kitchen_fakes.py` has the fake store | Four new test modules and one fixture (steps 1 to 10) |

## 1. The store in the daemon, and its version events

**Files:** new `src/autobot/daemon/kitchen_api.py` (its first part), `tests/daemon/test_daemon_kitchen_events.py`; modified `src/autobot/daemon/service.py`, `src/autobot/kitchen/views.py`, `tests/daemon/daemon_fakes.py`.

- `kitchen_api.py` begins with two classes that hold no socket and draw nothing:
  - `KitchenEvents`: the fan-out. `subscribe() -> Subscription` gives a queue-backed subscription with `next(timeout) -> dict | None` and `close()`; `publish(event)` puts one event to every open subscription and drops none silently (a full subscription, past 256 events, is closed, as `DaemonPublisher` drops a slow reader). Thread-safe with one lock: the web server's threads subscribe, the daemon's loop publishes.
  - `PublishingKitchenStore(store, events, publisher)`: a `KitchenStore` that delegates every call and, after each successful `write_*`, builds the versions object of KW-7 (`versions(store)`: the five collections' versions, the current week's `start_date` and version) and publishes it as a `version` event to `KitchenEvents` and as `{"event": "kitchen-version", ...}` on the `DaemonPublisher`, under the session key `room`. The journal is not published, and nothing but versions is in the event.
- `views.py` gains `current_week_start(household, today) -> date`: the most recent date on `household.week_start` at or before `today`. It is a derived helper beside `attendance`, takes no store and writes nothing.
- `DaemonServices` gains `kitchen_store: KitchenStore`, built in `__post_init__` as `PublishingKitchenStore(FileKitchenStore(kitchen_dir()), events, publisher)` once the publisher exists: `Daemon.open()` wraps the raw store with the publisher it has just opened. `FakeServices` in `daemon_fakes.py` takes an `InMemoryKitchenStore` seeded from `seeded()`.
- `Sessions` gets the wrapped store from `services`, so that the kitchen tools and the keyword agent, when the kitchen skill is built, write through the one store that publishes (KS-6, KW-7).

**Done when:** `pytest tests/daemon/test_daemon_kitchen_events.py` shows that `set_slot` through the operations on the wrapped fake store produces one `version` event on a subscription, whose keys are the five files and `week`, with no `journal`, `device` or `person`, and one `kitchen-version` line in the `Bench` publisher's kept lines; `current_week_start` on the fixture household's `mon` gives the Monday for each day of a week.

## 2. The amendment to the dispatch

**Files:** modified `src/autobot/daemon/web.py`, `src/autobot/daemon/tls.py`, `tests/daemon/test_daemon_web.py`; new `tests/daemon/test_daemon_kitchen_api.py` (its first part).

- `DeckApp` takes `kitchen: KitchenApi | None` (step 3 defines it). `_dispatch` keeps the order Host, Origin, then: a method other than `GET` that is not `POST` on a path starting `/kitchen/api/` is `405` as today; a `POST` elsewhere is `405` after the Origin check; then the gate; then the routes.
- New routes after the gate: `/kitchen/` and `/kitchen/display` (the page, step 7), `/kitchen/static/<name>` served from `static/kitchen/` with the same `STATIC_TYPES` and `_plain_name` rule, `/kitchen/events` (step 5), and `/kitchen/api/<rest>` handed to `KitchenApi.handle(method, rest, query, headers, body, admitted)`.
- `handle` reads `body` for the kitchen prefix only. The order of body checks, each one line: `Content-Type` not `application/json` (parameters ignored) is `415`; a body over 64 KiB is `400`; not JSON, or JSON that is not an object, is `400`. `X-Kitchen-Surface` absent or `web` means `source = "web"`, `display` means `display`, anything else is `400`.
- `Asker(source, person=admitted.device.person, device=admitted.key)` is built from the gate's `Admitted`; `source`, `person` and `device` in the body are discarded before the endpoint reads its arguments.
- `Response` gains `stream: Iterator[bytes] | None = None` and `_Handler._send` in `tls.py` writes a streamed response as it is produced: headers, then each chunk flushed, no `Content-Length`, `close_connection = True`, stopping on `OSError`. A non-streamed response is written as today.
- `REFUSED_METHOD` reads "the deck answers GET only, and POST on /kitchen/api/".

**Done when:** in `tests/daemon/test_daemon_kitchen_api.py`, `POST /kitchen/api/weeks` without an Origin is `403`; with the Origin and a refused peer it is `403` with the refusal page; `PUT /kitchen/api/weeks` and `POST /status` are `405`; a `text/plain` body is `415`; a 65 KiB body and a non-JSON body are `400`; `X-Kitchen-Surface: phone` is `400`; the existing `test_daemon_web.py` still passes with `405` on every non-kitchen `POST`.

## 3. The reads

**Files:** modified `src/autobot/daemon/kitchen_api.py`, `tests/daemon/test_daemon_kitchen_api.py`.

- `KitchenApi(store, config, events, clock, turns)` with `handle(...)` dispatching by method and path. Every response is JSON with `Content-Type: application/json; charset=utf-8` and `Cache-Control: no-store`.
- The reads, each `{"version": n, ...}` from the store's read:
  - `household`, `people`, `ingredients`, `recipes` (`?name=` for one, `?servings=` scaling each ingredient's `qty` by `servings / servings_base` and adding `servings` to the answer), `pantry` (each item with its `pantry_status` at `clock()`).
  - `people` adds `has_device: true|false` per person: whether any `config.devices` entry's `person` matches by `name_key`. No MAC and no label is in the answer.
  - `weeks`: every `list_weeks()` start with its `status`.
  - `weeks/<start_date>`: the week, its version, `attendance` per date, `shopping_list` as `delivery` and `produce`, the ratings whose `week` is the start date (recipe, thumbs, person, at), and `today` and `local_time` (`HH:MM`) in the household's timezone, so the page never computes a timezone. `current` resolves through `current_week_start`; a missing week is `404` with one line.
  - `journal/newest`: `{"text": <one line built from the newest journal line's operation name and its key>, "person": ..., "source": ...}`, or `{}` when the journal is empty. Never a MAC, a path, a version or `args`.
  - `versions`: the object of step 1.
- An unknown path under `/kitchen/api/` is `404`; a bad `start_date` or `date` is `400` with one line.

**Done when:** every read above answers `200` against the seeded fake store with a fixed clock, `weeks/current` names the fixture's Monday, `pantry` carries an `age_days` for an observed item, `journal/newest` has exactly the keys `text`, `person` and `source` and its text contains no `aa:bb` and no `/`, and `GET /kitchen/api/nothing` is `404`.

## 4. The writes

**Files:** modified `src/autobot/daemon/kitchen_api.py`; new `tests/daemon/test_daemon_kitchen_writes.py`.

- One handler per endpoint of KW-5's write table, each parsing the body's arguments with the domain's own `from_json` (a `KitchenError` from parsing is `400`), calling the one operation with the step 2 `Asker` and `clock`, and answering `200` with the written document and the collection's new version read back.
- `KitchenRefused` is `409 {"refused": "<the line>"}`. When the refusal came from KS-20's resolution (`add_extra_item` with `ingredient`, `observe_pantry`), the handler calls `resolve_ingredient` once more on the same text and adds `"candidates": [names]` to the `409`, so the page can draw KW-8's three buttons. `VersionConflict` is `409` with the store's line.
- A `version` in the body is checked before the operation: when it differs from the collection's current version, the answer is `409` with KS-2's line and nothing is called.
- `undo` calls `undo(store, asker, clock)`; `KitchenRefused` "there is nothing to undo" passes through as `409`.
- `import` parses the body with `parse_seed` (a `KitchenError` is `400` with the first fault) and calls `import_seed`; the journal lines carry `source = "import"` as the operation writes them, and the handler then appends nothing of its own (see choice 4).
- `recipes/<name>/rating` takes `week`, `thumbs` and an optional `person`, which may be empty (KW-21).
- `/kitchen/api/weeks/<start_date>` and every read-only path answer `POST` with `405`.

**Done when:** `pytest tests/daemon/test_daemon_kitchen_writes.py` shows each endpoint writing and returning the new version; `set_slot` on a locked slot answering `409` with "is locked" in the store's words; `observe_pantry` of "garlic s" answering `409` with three `candidates`; a stale `version` answering `409` with no journal line added; `source`, `person` and `device` in the body ignored and the journal line carrying the gate's; the `display` header giving `source = "display"`; a rating with `person: ""` journaled with `person: null`; `POST /kitchen/api/versions` answering `405`.

## 5. The event stream

**Files:** modified `src/autobot/daemon/kitchen_api.py`, `src/autobot/daemon/web.py`, `tests/daemon/test_daemon_kitchen_events.py`.

- `GET /kitchen/events` answers `200` with `Content-Type: text/event-stream`, `Cache-Control: no-store`, and a `stream` built by `KitchenApi.events(admitted)`: a generator that first yields one `event: version` frame with the current versions, then relays the subscription's events, each as `event: <name>\ndata: <json>\n\n`, with `: ping\n\n` whenever 15 s pass with nothing (the subscription's `next(timeout=15)`).
- `plan` and `ask` events are relayed only to the device whose turn they are: the generator filters on the event's `device` field and strips it before sending.
- The generator closes its subscription in `finally`, so a kiosk that drops is forgotten.

**Done when:** `handle("GET", "/kitchen/events", ...)` returns a `Response` whose first streamed frame is `event: version` and, after a write through the operations on the wrapped store, whose next frame is a second `version` frame with the week's version raised, read from the stream in the test with no socket; a `plan` event for another device never appears on this device's stream.

## 6. Alternatives, and the turns through Mother

**Files:** modified `src/autobot/daemon/kitchen_api.py`, `src/autobot/daemon/sessions.py`, `src/autobot/daemon/service.py`; new `tests/daemon/test_daemon_kitchen_turns.py`.

This step stands on the kitchen skill, which is not built. It builds the daemon's side against two seams and tests them with fakes; the two things below that only the kitchen skill can supply are named.

- **Alternatives.** `GET weeks/<start_date>/alternatives/<date>?n=` calls `autobot.kitchen.planning.propose_alternatives` (KA-6) when that module exists; until then the handler imports it lazily and answers `501` with one line, "the kitchen skill is not built yet", so the route exists and the page's Swap shows that line as a refusal where it was asked.
- **The turn seam.** `TurnRunner` protocol in `kitchen_api.py`: `start(kind, device, person, start_date, date, text) -> str` (a turn id) raising `TurnBusy` when that device's turn runs. `POST plan` validates `start_date`; `POST ask` validates `start_date`, optional `date`, and `text` of 1 to 500 characters; each calls `turns.start` and answers `202 {"turn": id}`, or `409` with one line on `TurnBusy`.
- **The daemon's runner.** `Sessions.kitchen_turn(...)`, queued like `arrive` and taken on the loop: it finds or makes the device's session (as `connect` does, without a page), opens Mother by name as the `mother` route does, and puts the text as a turn with `transcriber = "kitchen"`: for `plan`, "plan my week starting <start_date>"; for `ask`, the owner's text with the date named. The session's `Seams` gains `kitchen_turn: KitchenTurn | None`, an object with `slot(date, result_or_refusal)`, `done(summary)`, `failed(line)` that publishes `plan`/`ask` events to `KitchenEvents` with the device's key, and marks the device's turn over. `started` is published when the turn is put. The kitchen tools of KA-3, when built, call `seams.kitchen_turn.slot(...)` after each `set_slot` and the `explain_plan` result goes to `done`; Mother's answer text goes to the `ask` event; a model chain that fails ends the turn with `failed`.
- `service.run` passes `turns=sessions.kitchen_turns` into `KitchenApi`.

**Done when:** with a `FakeTurnRunner`, `POST /kitchen/api/plan` is `202` with a `turn` id and a second one is `409`; `ask` with 501 characters is `400`; with the daemon's runner on `Bench`, a `plan` request produces a `started` event on the device's stream and a Mother session on that device whose first turn text names the week. The scripted-tool-call test of KW-25 (the fake model answering `set_slot` calls, `slot` events in order, `done` with the summary) is written in this module and marked to run once `src/autobot/kitchen/planning.py` and the kitchen tools exist; until then it is skipped with the reason "the kitchen skill is not built".

## 7. The shell, the stylesheet and the faces

**Files:** new `src/autobot/deck/static/kitchen/index.html`, `kitchen.css`, `kitchen.js`, `src/autobot/deck/static/fonts/fraunces.woff2`, `fraunces-OFL.txt`, `inter.woff2`, `inter-OFL.txt`; modified `src/autobot/deck/static/index.html`, `src/autobot/daemon/web.py`; new `tests/daemon/test_daemon_kitchen_pages.py` (its first part).

- `web.py` serves `static/kitchen/index.html` for `/kitchen/` and `/kitchen/display`, replacing `{{surface}}` with `planner` or `display` in `<body data-surface>`. It carries `<html lang="en">`, a viewport with no `maximum-scale` or `user-scalable=no`, `<link href="/kitchen/static/kitchen.css">` and `<script src="/kitchen/static/kitchen.js">`, nothing else from anywhere.
- `kitchen.css` is the one stylesheet, built from the design record: `:root` holds every `--k-` token of its colour table at the given values and the spacing scale `--k-s1` to `--k-s12`, `--k-radius: 10px`; `@font-face` for Fraunces and Inter from `/static/fonts/` with `font-display: swap`; `--k-serif` and `--k-sans` stacks; the planner's type steps (28/22/19/17/14) and, under `body[data-surface="display"]`, the display's (64/48/32/28 and the 56px tabular timer); `font-variant-numeric: tabular-nums lining-nums` on counted numbers; transitions `150ms ease` on fill and border only, off under `prefers-reduced-motion: reduce`; `:focus-visible` as a 2px `--k-focus` ring with 2px offset on every control; one light theme, no dark mode.
- The components of the design's component section as classes, each named for the rule it draws: `.k-button-primary`, `.k-button` (secondary, with `[disabled]` at 60% opacity of `--k-ink-soft` and the border kept), `.k-field` with its label above, `.k-refusal` (body size, `--k-refusal` text, 2px left rule, 8px padding, `role="alert"`), `.k-tile[aria-pressed]` with the three states, `.k-day-card` with its `--k-herb-wash` lock band and `--k-apricot-wash` awaiting state, `.k-week-strip`, `.k-attendance` cell, `.k-list-line` with its check box, `.k-timer` chip, `.k-bottom-bar` as a `<nav>`, `.k-thumbs`, `.k-mother` mark, `.k-reconnecting`, `.k-table`, `.k-sheet` with the one shadow.
- `kitchen.js` core, with no framework: `api.get(path)` and `api.post(path, body)` that add `X-Kitchen-Surface: display` on the display, parse JSON, and turn a `409` into a `Refusal` with `refused` and `candidates`; `refuse(control, refusal, retry)` that draws the line beneath the control unchanged and, with candidates, three secondary buttons that call `retry(name)`; `events.connect()` opening `EventSource('/kitchen/events')` with reconnect backoff 1 s doubling to 30 s, a `reconnecting` flag, and `on('version', ...)`, `on('plan', ...)`, `on('ask', ...)`; `router` reading `location.hash` for the screen and keeping it on reload. Nothing in it computes a view: every list and every state is what a response carried.
- The two faces are added as committed woff2 files with their SIL OFL text beside them, as the deck's are. `make fetch-models` does not fetch them.
- The deck's `index.html` gains one link to `/kitchen/` in the projection header, drawn in the deck's own look.

**Done when:** `GET /kitchen/` and `/kitchen/display` answer `200` with the surface stamped in the body tag and the CSP header; `/kitchen/static/kitchen.css` is served and `/kitchen/static/../deck.js` is `404`; `/static/fonts/inter.woff2` is served and `inter-OFL.txt` is not; a reading test asserts `kitchen.css` declares every token of the design's table at its value and no colour literal outside `:root`; opened in a browser on the NUC at 360 px, the shell shows the cream page, Fraunces headings and Inter body, and the deck's page shows a link that opens it.

## 8. The planner

**Files:** modified `src/autobot/deck/static/kitchen/kitchen.js`, `kitchen.css`.

- **Home**: three primary-sized entries, *Make my week*, *Edit the week*, *Setup*, and the current week's title; the one primary button per screen rule holds.
- **Setup** (KW-12): Household form over `set_household`; People as cards with `display_name`, tag lists for `restrictions`, `dislikes`, `likes`, presence rules added one at a time by kind with the fields of KS-8, and the device mark from `has_device`; Pantry targets with each item's `tracking`, `target`, its newest observation and age from `pantry_status`, and a six-level picker posting `/pantry/observe`; Recipes with add, edit and rate over KS-10, ingredients picked from `/ingredients` or typed (a typed name is posted as `ingredient` text and a `409` with candidates becomes the three buttons), steps with an optional `timer_seconds`, `cuisine_tags`, `effort`, `trigger_tags`, `source`; Import the seed as a file picker that reads the file as text, shows one confirmation sheet saying it replaces what is there, then posts it to `/import`.
- **Make my week** (KW-13): opens on `weeks/current`, or the next `week_start` date when its `status` is `accepted` (posting `/weeks` to make it). Screen 1 is the attendance `<table>` with dates as column headers, people as row headers, 44px cells drawn from `attendance`, a tap posting `/override` with the opposite of what is shown, a header tap posting `/slot` with `not_home` or `cook`. Screen 2 is tiles from the union of `cuisine_tags` in `/recipes`, cycling yes → no → neither and posting `/goals`. Screen 3 is the chips as toggles, last week's first (read from `weeks/<previous start>`), and an effort picker per night defaulting to last week's; screen 4 is `notes`. Then *Make my week* posts `/plan`, counts *n of 7 nights planned* above the day cards as `slot` events land, draws a refused slot's line, and `done` opens the review.
- **Review** (KW-14): seven `.k-day-card`s from the week response; *Swap* fetches `/alternatives/<date>` and shows the candidates as cards with their `notes` in a sheet, a tap posting `/slot` with `rationale: "chosen on review"`; *Lock* posts `/lock`; *Change kind* offers `cook`, `leftovers` (recipe from the week's other slots), `eat_out`, `not_home` through `/slot`; *Ask* posts `/ask` with the date and draws the `ask` event's text with the Mother mark. Swap and Change kind are `disabled` on a locked slot with the lock mark; a `409` that still comes is the refusal line. Beneath, the `delivery` and `produce` halves as `.k-list-line`s.
- **Accept** (KW-15): *Accept week* posts `/accept`; on `accepted` every control the store refuses is `disabled`, *Add to list* stays and posts `/extra`, and *Undo accept* posts `/undo` and shows its `409` when it is not this device's newest write.
- **Edit the week** (KW-16): the review screen for any week of `/weeks`, with *Pick* listing `/recipes` filtered by `cuisine_tags` and `effort` and searched by name in the page's own field (a filter of what is drawn, not a computation of the domain), posting `/slot` with no rationale.
- Every control is at least 44px, one column, no drag, no hover-only state.

**Done when:** on a phone or a 360 px window against a scratch store (`AUTOBOT_KITCHEN_DIR` seeded with the fixture), the owner can import the seed with one confirmation, see each person's device yes or no, walk the four screens and watch the day cards fill from `slot` events (from the fake runner until the kitchen skill lands), swap a slot from the alternatives, lock it and see Swap drawn disabled with the lock mark, read "is locked" in the store's words when a change is forced, accept the week and undo the acceptance from the same device.

## 9. The display

**Files:** modified `src/autobot/deck/static/kitchen/kitchen.js`, `kitchen.css`.

- **Home** (KW-18): the `grid-template-rows: auto 1fr auto auto` layout from the design; tonight's card from the slot of `today` in `weeks/current` (recipe or kind in words, attendees' first names, `servings`, rationale in one line, with the Mother mark when the rationale came from a `plan` event), the week strip of seven cells with today's in `--k-herb-wash`, the two list counts, and the 88px bottom bar `<nav>` with `aria-current`. Tomorrow's dish is named beneath tonight's when `local_time` is at or after `20:00`. A tap on tonight's card opens Recipe. On a `version` event the page refetches `journal/newest` and, when its `source` is `voice`, shows the toast line for 8 s.
- **Recipe** (KW-19): `recipes?name=&servings=` with the API's scaled quantities, optional ingredients marked *(optional)*; steps one at a time at the display's heading and body sizes with *back* and *next* at 64px; a step with `timer_seconds` shows one timer button labelled with its length. Timers: a `Map` of running timers with end times kept in `localStorage['kitchen.timers']`, drawn in the 72px strip above the bar on every view, counting down from the end time; at zero an `OscillatorNode` through `AudioContext` plays a short tone, repeated every 10 s until the chip is tapped, which marks it *done* and removes it from storage. Nothing of the timers is posted.
- **Lists** (KW-20): the two halves from `weeks/current`, grouped by category, produce lines with a 56px check box whose state is in `localStorage['kitchen.produce.<start_date>.<version>']` and cleared when the key changes; the delivery list has none and carries the one plain mark that a grocer will someday connect, with nothing behind it.
- **Thumbs** (KW-21): when `local_time` is at or after `19:30`, tonight's slot is `cook` with a recipe, and the week response's ratings hold none for it, Home shows "How was <recipe>?" with two 72px round buttons; a tap posts `/recipes/<name>/rating` with `week`, `thumbs` and `person: ""` under the display header, fills the tapped button briefly, and the prompt leaves for the night (kept in `sessionStorage` by date).
- **Reconnect** (KW-22): the step 7 client's `reconnecting` flag draws the 28px `--k-honey` line at the top; on reconnection the page refetches `versions` and what changed. The view name is kept in `location.hash`, so a reload returns to it with its timers and check marks. `localStorage` holds the timers, the produce marks and nothing else.
- No control under 64px; body type 32px, headings 48px, nothing under 28px; Home does not scroll.

**Done when:** on the tablet or a browser at the display's address against the scratch store, Home shows tonight's dish from the week and does not scroll; saying "we're eating out tonight" is not yet possible, so a `set_slot` through `make kitchen-import`-free means (the planner on a phone) changes tonight's card on the display within a second; a timer started from a step counts down in the strip on every view, sounds at zero, repeats until tapped and survives a reload; a produce check mark survives a reload and clears when the week changes; disconnecting the daemon shows *reconnecting* and reconnecting redraws.

## 10. The test sweep and the three checks

**Files:** modified `tests/daemon/test_daemon_kitchen_pages.py`, `tests/daemon/test_daemon_kitchen_api.py`, `tests/daemon/test_daemon_kitchen_writes.py`.

- `test_daemon_kitchen_pages.py` reads `kitchen.js` as text and asserts: no function is defined whose name begins `attendance`, `shoppingList`, `candidates`, `resolve`, `isHome`, `belowTarget` or `clash`; the identifiers `trigger_tags` and `restrictions` appear only in the recipe and person forms' field names, never in a comparison; every `fetch(` names a path under `/kitchen/api/` or `/kitchen/events`; the strings `getUserMedia`, `SpeechRecognition`, `speechSynthesis` and `http://` do not appear; the only `AudioContext` use is the timer tone.
- The remaining KW-25 cases: every `GET` endpoint listed; every refusal of KS-17 to KS-23 driven through its endpoint once (`set_slot` clash, `swap_slots` lock, `set_goals` on an accepted week, `add_experiment_recipe` duplicate, `observe_pantry` candidates, `add_extra_item` empty text, `accept_week` clash, `undo` nothing); the gate's `403` on the kitchen routes; `/kitchen/events` with a write from `Bench`'s session path (a keyword-agent write is added when the kitchen skill lands).
- No test opens a port, reads `data/kitchen/` (the autouse `AUTOBOT_KITCHEN_DIR` fixture of `tests/kitchen/conftest.py` is reused), asks a model or plays a sound.

**Done when:** `make test`, `make lint` and `make typecheck` pass; adding `function attendance()` to `kitchen.js` fails the review test; the daemon started on the NUC with `make deck-up` logs one line per kitchen request and `make deck-status` shows the daemon running while a page is open.

## 11. Choices the spec leaves open

1. **One `index.html` for both faces, stamped with the surface.** KW-1 says both are the same pages; the daemon replaces `{{surface}}` as it replaces the sample rate in the deck's page, and `kitchen.js` branches on `data-surface`. One file, one stylesheet, one script.
2. **The version events are a fan-out in the daemon, not the WebSocket.** `KitchenEvents` is a small subscription list in `kitchen_api.py`, so the stream is a plain `GET` with a generator and the test reads it without a socket; the WebSocket stays the deck's.
3. **The daemon wraps the store once.** `PublishingKitchenStore` is the one `KitchenStore` every door gets, so a write by a tool, the keyword agent, a page or `undo` publishes the same event with no door remembering to.
4. **`import` from a page journals as the operation does.** `import_seed` writes its five lines with `source = "import"` and no person today; changing it to carry the page's `web` and person is a change to `src/autobot/kitchen/operations.py` (an `asker` the operation honours), listed under Changes needed elsewhere, so that the kitchen store spec is amended in the same breath. Until then the request is journaled as an import.
5. **`today` and `local_time` come from the API.** The household's timezone is the store's, so the page is given the date and the clock reading rather than computing them.
6. **Scaling is a query on `/recipes`.** `?servings=` makes the API scale, as KW-19 asks, and the page draws numbers.
7. **The turn is Mother by name.** The daemon opens Mother as the `mother` route does and puts the text as a turn with `transcriber = "kitchen"`, so the planning turn is the same session machinery as a tapped skill, and the kitchen tools report through `Seams.kitchen_turn`.
8. **The alternatives route answers `501` until the kitchen skill exists**, so the page's Swap is built and tested now and gains its candidates when `planning.py` lands.
9. **A body over 64 KiB that the handler never reads stays `413` at the socket.** `tls.py` refuses before `handle` can see the body; `handle` answers `400` to one it is given over the limit, as KW-3 says.
10. **The `kitchen-version` line is published under the session `room`.** It carries versions only; whose write it was is the journal's, not the socket's.

## 12. Out of scope

- The kitchen skill: `propose_alternatives`, the ten tools, the `kitchen` agent, Mother's prompt fragment and workflow, and the `kitchen` agent's `pages` entry.
- Fulfilment, grocers, acquiring or confirming the list, pantry from a receipt.
- Timers on the daemon or by voice.
- Authentication of people on a page.
- A kitchen screen in the terminal user interface.
- Approving the tablet, installing the certificate authority, pinning a kiosk app.
- A dark mode or a night mode for the display.

## Settled without asking

- **Derived (KW-1, KW-5).** The API is `src/autobot/daemon/kitchen_api.py` and the pages are under `src/autobot/deck/static/kitchen/`, served through `DeckApp` at `/kitchen/static/*` so `_plain_name` keeps refusing a path with a slash.
- **Derived (KW-3, DK-37).** The check order is unchanged; the `POST` exception is tested after the Origin check, as `_dispatch` is laid out today.
- **Derived (KW-4).** The surface header's two values and the `400` on any other.
- **Derived (KW-7).** The daemon's `KitchenStore` publishes after each write; `DaemonServices` gains the store because KS-6 makes the daemon its one writer and it holds none today.
- **Derived (KW-10, KS-1).** `FileKitchenStore(kitchen_dir())` honours `AUTOBOT_KITCHEN_DIR`.
- **Derived (the design record, "Color System", "Typography", "Components").** Every token, step, radius, shadow and component class in `kitchen.css` is the record's; the spec's 44/64 px and 28/48 px are floors it meets.
- **Derived (the design record, "Accessibility").** `<button>`, `<label for>`, `<nav aria-current>`, `aria-pressed` tiles, the attendance `<table>`, `role="alert"` on the refusal line, `aria-live="assertive"` for a timer at zero.
- **Derived (KW-9).** The newest journal line is cut to text, person and source; the `source` is needed for KW-18's `voice` test and is not a MAC or a path.
- **Derived (KW-25, DK-40).** Tests on `handle` with `FakeGate`, the seeded `InMemoryKitchenStore` and `FakeClock`; the fonts and the real page are not read by a test except the two reading tests of the stylesheet and the script.
- **Default.** `KitchenEvents` closes a subscription past 256 unread events, as the publisher drops a slow reader.
- **Default.** The deck's link to `/kitchen/` sits in the projection header beside HOME, in the deck's look.
- **Default.** The thumbs prompt's "gone for the night" is kept in `sessionStorage` by date, because `localStorage` holds only the timers and the produce marks (KW-19, KW-22).
- **Default.** The faces are committed woff2 files obtained by the developer, as the deck's three were; nothing downloads them at run time.
- **Default.** Choices 1 to 10 above.

## Changes needed elsewhere

- **src/autobot/kitchen/operations.py.** `import_seed` should honour the `asker` it is given when it is not the command line's `import`, so a page's import journals as `web` with the person (KW-5, choice 4); the kitchen store spec's KS-24 then says so.
- **docs/plans/ (the kitchen skill plan, when written).** The kitchen tools call `Seams.kitchen_turn.slot(...)` after each `set_slot`, `explain_plan`'s result goes to `done`, and a chain failure to `failed` (step 6); `propose_alternatives` lands in `src/autobot/kitchen/planning.py` for the alternatives route; the `kitchen` agent's `[[agents]]` table gains `pages = ["https://branch.local:8443/kitchen/"]` once `ROUTE_AGENTS` admits the name.
- **config/autobot.toml.** The `pages` entry above, with the `kitchen` agent.
- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md, docs/decisions/ (new ADR), docs/context/BRIEF.md, INFRASTRUCTURE.md, SCHEMA.md, ARCH.md, GLOSSARY.md, AGENTS.md, CHANGELOG.md.** The changes the spec's own "Changes needed elsewhere" lists, unchanged; SCHEMA.md also records `today`, `local_time` and `has_device` in the read responses and `Response.stream`.

## Open Questions

- **Build before the kitchen skill?** The alternatives route, the planning turn and the `slot` events cannot work until KA-6 and the kitchen tools exist; everything else of the spec stands on KS-16, which does. Recommended: build this plan now with step 6's seam and the skipped end-to-end test, because the store, the API, the stream and both faces are usable at once through the direct editor (KW-16), and the seam gives the skill plan one named thing to call.
- **A seed over 64 KiB.** KW-3 caps every body at 64 KiB, and a household's hand-written seed with a full recipe library may pass it. Recommended: keep the cap as the spec says and let `make kitchen-import` carry a larger seed, because the page's import is the first-run convenience and the command line already exists; raise it in a spec revision if the owner's seed turns out to need it.
