---
run: schiele/0200
at: 2026-11-28T18:00:43.563Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: d293342cf402
template-sha: bf7cd0cb8062
commit: 698470c+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/face.py
  - tests/tui/test_tui_face_screen.py
  - src/autobot/agents/core.py
  - src/autobot/listener/ack.py
  - src/autobot/tui/reflex_actions.py
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
outcome: success
usage:
  input: 4132644
  output: 40093
  peak: 144164
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 49
  sandbox: true
  changed:
    - src/autobot/tui/face.py
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/screens/face.py
    - tests/tui/test_tui_face_screen.py
---

## Result

I applied step 14 only, and it is done and verified. The face's game screen now shows the reflexes: the configured list, the reflex heard last with its recognition time, a countdown while its confirmation is open, and a line for each step that went over its EC-16 budget. A barge-in, a cancel and an aside each leave a mark on screen. Step 15 was outside this run's scope.

## Steps

### 1. to 13.: not part of this run

### 14. The game screen shows the control plane: done, verified

**What the screen shows**
- **The reflex list:** at the foot of the map, each configured reflex with its action and whether it asks first, for example `"stop talking" -> quiet, asks first`. Whole entries are packed onto each row.
- **The reflex heard:** under the list, and also at the foot of an agent's view while one runs, it reads `reflex "cancel" (cancel): recognised in 0.3 s`.
  - While its question is being spoken: `asking: "Cancel everything?"`.
  - Once it has been spoken, a countdown: `"Cancel everything?" yes or no: 4 s left`. It is measured the same way the confirmation itself measures it.
  - Each step over its EC-16 budget is one line, for example `cancel: recognised after 1.3 s (budget 0.9 s)`.
  - These lines stay while the confirmation is open and for 20 s after.
- **The marks:** they stay up for 3 s.
  - **Barge-in:** a reflex heard while autobot is speaking adds the summary line `Heard "…" over my speech.` and the mark `[barge-in]`.
  - **Cancel:** the mark `[cancelled]`, beside the existing "Cancelled." summary line.
  - **Aside:** the mark `[aside]`, beside its summary line.
  - On the map the mark sits over the protagonist's head. While an agent's view is shown it sits in that panel's top edge, since the protagonist isn't drawn there.

**Two behaviours you might not expect**
- **A cancel returns to the map at once.** Before, the agent's answer view stayed on screen for 20 s after a cancel, which hid the `[cancelled]` mark. The spoken keyword `cancel` already returned to the map at once; the reflex now does the same.
- **The reflex lines cover the map's lower rows.** So that the protagonist stays centred, they are drawn over the bottom of the map. They stop short of his box and of a confirmation's question written under it. At the smallest terminal size (22 × 72) that leaves one row, which shows the newest line (the countdown, for example) and drops the list.

**Checks**
- **"Done when":** two new tests in `test_tui_face_screen.py` pass on a 40 × 120 fake screen.
  - The first finds all five reflex phrases with their actions, then the heard line and a countdown that starts at 5 s and goes down, then the budget line after a cancel reported 1.3 s after it was said.
  - The second checks the barge-in line and mark during the time agent's answer, the `[cancelled]` mark on the map, that mark going away, and the `[aside]` mark.
- **The other screen tests**, including those at the smallest size, still pass (15 in the file).
- **`make typecheck`:** passes.
- **Lint:** `ruff check` and `ruff format --check` over `src` and `tests` pass. I ran ruff directly because `make lint` fails in this sandbox for an unrelated reason (it can't read `.claude/loop.md`).
- **`make test`:** 1971 passed, 16 failed. They are the same 16 as in earlier runs: 14 because the sandbox refuses Unix sockets, and 2 because the committed config has `theme = "sun"`. None are in files this step touched.

**One file the plan did not name:** `src/autobot/tui/reflex_actions.py` gained one line so that the cancel sets its mark. Doing it without that file would have meant inferring the cancel from the timing records, which is worse code.

### 15. `make echo-check`: not started
Outside this run's scope.

## Files changed

- `src/autobot/tui/face.py`: marks on `FaceContext` (an aside sets one), the barge-in line in `FaceModel`, tracking of the confirmation window, and the `reflex_entries()` and `reflex_status()` lines the screen draws.
- `src/autobot/tui/screens/face.py`: draws the reflex lines on the map and the agent's view, and the mark over the protagonist or in the panel edge; a cancel returns to the map at once.
- `src/autobot/tui/reflex_actions.py`: the cancel sets the `[cancelled]` mark (one line; the file the plan did not name).
- `tests/tui/test_tui_face_screen.py`: the two tests for this step.
