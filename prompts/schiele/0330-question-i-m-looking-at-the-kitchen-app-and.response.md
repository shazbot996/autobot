---
run: schiele/0330
at: 2026-12-09T16:25:49.053Z
mode: direct
agent: direct:ask
model: claude:claude-opus-5-5
target: null
template: direct/ask
prompt-sha: 22b97dea6c58
template-sha: 44af0dfef32e
commit: 273691e+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - src/autobot/deck/static/kitchen/index.html
  - src/autobot/deck/static/kitchen/kitchen.js
outcome: success
usage:
  input: 184052
  output: 1934
  peak: 45813
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 8
  sandbox: false
---

**No. The deck at the root of the URL was never meant to be the kitchen's face.** The tablet has its own page in the kitchen app, at `/kitchen/display`. You haven't seen it because `/kitchen/` opens the phone planner, not the tablet view.

**There are two pages**

The kitchen is one web app, served by the same daemon on the same port as the deck, but it's a separate set of pages. The spec (`docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md`, rule KW-1) gives it two entry points:

- **`/kitchen/`** opens the **planner**, built for a phone held in one hand: one column, buttons at least 44 px tall, setup forms, "Make my week", the review screen and the direct editor (KW-11 to KW-16).
- **`/kitchen/display`** opens the **display**, built for the Pixel Tablet on the counter and readable from two metres. Body text is at least 28 px, headings at least 48 px, controls at least 64 px, and the home view doesn't scroll. A bar at the bottom switches between four views (KW-17 to KW-22):
  - **Home:** tonight's dinner, who's eating, servings, the week strip and the list counts, plus an 8-second note when something was changed by voice.
  - **Recipe:** large type, one step at a time, with one-tap timers that can run at the same time.
  - **Lists:** the delivery list, and the produce list with check boxes.
  - **Timers:** a strip that stays visible on every view.

  After dinner it also shows a thumbs up/down rating prompt.

The kiosk setup in KW-23 points the tablet at `https://branch.local:8443/kitchen/display`, not at `/`.

**How it's built**

Both faces share one page shell, `src/autobot/deck/static/kitchen/index.html`, with `<body data-surface="{{surface}}">`. The daemon fills that in, and `kitchen.js` reads it (`const DISPLAY = document.body.dataset.surface === 'display';`) to choose the tablet layout or the phone layout. Both use the kitchen's own look, "parchment" (`docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`) and `kitchen.css`. The spec says the deck's console look (`deck.css`, rule DK-22) is never used on a kitchen page.

**What the deck at `/` is for**

The page at the root (`src/autobot/deck/static/index.html` with `deck.js` and `deck.css`) is the deck: the household's game-console screen in the browser. Its only tie to the kitchen is a link to `/kitchen/` (KW-1). You're right that it wouldn't work as a kitchen screen, and the spec agrees.

**Where the display stands**

I read the spec, the page shell and the start of `kitchen.js`, but I didn't trace the daemon's route for `/kitchen/display` in `web.py` or check how complete the display views are. If something looks off on the tablet, `/kitchen/display` is the first URL to try. Its design is the "Display" part of the parchment design record.
