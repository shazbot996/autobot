---
run: schiele/0366
at: 2026-12-10T20:09:43.956Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: 0574a0e5652e
template-sha: 963e2e5821ed
commit: ecdc19b+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
  - src/autobot/deck/static/deck.js
outcome: success
usage:
  input: 388218
  output: 6021
  peak: 45172
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 12
  sandbox: true
  changed:
    - src/autobot/deck/static/deck.js
---

I fixed the deck's game map so its outermost boxes fit on screen. I haven't watched it on a narrow screen; the checks below pass, but none of them draw the map.

**The cause.** You were close: nothing in `drawMap` in `src/autobot/deck/static/deck.js` measured the map's edges at all, not even the box centres. The scale came only from the canvas width (`clientWidth / 600`), with a floor of 0.62. The row of agents is about 1,000 map units across, far wider than a narrow screen allows at that floor. On top of that, the view stays centred on the little autobot, so both ends of the row ran off the left and right sides.

**The fix.**
- **New measurement.** A new `reach()` function works out how far the map goes left and right of the root. It measures the outer edges of every box, plus the command labels under the agents and the label beside Mother, since a label can be wider than its box.
- **Scale.** The scale is now the smaller of the old one and whatever fits that full width into the canvas, with 12 CSS pixels to spare on each side. Wide screens look the same as before; narrow ones shrink until the whole row fits.
- **Following the robot.** The view still follows the autobot left and right, but it now stops before an outer edge would leave the screen. Up-and-down movement is unchanged.

**Checks.**
- **Syntax and the deck's own tests:** `node --check` on `deck.js` passes, and the deck and web page tests pass (72 of 72).
- **Type check:** `make typecheck` passes.
- **Full test run:** `make test` has 36 failures and 9 errors, none from this change. Most are listener, daemon-socket and monitor tests that can't open sockets inside my sandbox. Three in `tests/test_config.py` and `tests/test_config_deck.py` fail because your uncommitted `config/autobot.toml` (approved devices, tones, theme `sun`) no longer matches what they expect.
- **Lint:** `ruff check` passes. `ruff format --check` stopped on a permission error reading `.claude/loop.md`, a new untracked file I'm not allowed to read here, not on any code.

Files changed:
- `src/autobot/deck/static/deck.js`: added `reach()`, sized the map so its outer edges fit the screen, and kept the following view from carrying an edge off screen.
