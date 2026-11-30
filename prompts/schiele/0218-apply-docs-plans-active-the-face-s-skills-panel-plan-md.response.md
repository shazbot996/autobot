---
run: schiele/0218
at: 2026-11-28T22:16:22.254Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/the-face-s-skills-panel-PLAN.md
template: apply
prompt-sha: d9b229c6528e
template-sha: bf7cd0cb8062
commit: 720aeec+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/the-face-s-skills-panel-PLAN.md
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/router.py
  - tests/tui/test_tui_reflex_actions.py
  - tests/tui/test_tui_router.py
  - tests/tui/test_tui_face.py
  - src/autobot/tui/face.py
outcome: success
usage:
  input: 1315585
  output: 12859
  peak: 78098
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 31
  sandbox: true
  changed:
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/router.py
    - tests/tui/test_tui_reflex_actions.py
    - tests/tui/test_tui_router.py
---

## Result

I applied Step 2, "A disabled skill does not act", and verified it. Step 1 was already done, and Step 3 was outside this run's scope, so I did not start it.

## Steps

### 1. The skills model: done in an earlier run (schiele/0216)
I did not change anything here, apart from using what it added.

### 2. A disabled skill does not act: done, verified
- **`reflex_actions.py`:**
  - `Reflexes.take` now checks whether the reflex's skill is disabled before it ends the session, asks or acts. The check has to come first because ending a session empties the disabled set, so a reflex that ended its own wake's session would otherwise turn itself back on.
  - A disabled reflex still has its turn dropped (EC-7). It adds one detail line, `"<phrase>" is off right now.` (the new `SKILL_OFF`), and does nothing else: no confirmation, no hush, no summary line, no timing row. It also does not count as the reflex heard last.
  - The docstring has one new sentence about this.
- **One change beyond the plan's wording:** the plan says to check `skill_disabled(...)`. That reads only the face's own disabled set, so a reflex turned off through an experience's `disabled_skills` would show as off but still work (I flagged this in the last report). The new helper `_skill_off` checks the face's set and also what `FaceModel.skills()` shows as disabled. What the panel shows as off is then exactly what does not act.
- **`router.py`:** a new helper `_keyword(text, face)` returns nothing while `skill_disabled(SKILL_CANCEL)` is true. The two keyword checks now use it: at the agents' level, and while an agent is listening (AG-14). A transcript then goes on to the routing rules as usual. The docstring has one new sentence about this.
- **Tests:**
  - `test_tui_reflex_actions.py`:
    - with the `cancel` reflex disabled, a `cancel` reflex line leaves the off line in the detail panel, the session is still running, its turn is dropped, and no `Cancelled.` line, confirmation or hush happens. Once it is enabled again, it cancels.
    - a second test shows that a reflex disabled through the experience's `disabled_skills` does not ask either.
  - `test_tui_router.py`:
    - with Cancel disabled, saying `cancel` at the agents' level does not end the session (it reaches the rules as `no rule matched`), and once it is enabled again it does.
    - with Cancel disabled, `okay, cancel` while an agent listens does not cancel the agent.
- **Checks:**
  - The reflex, router and face test files pass (97 tests), and `make typecheck` passes.
  - `ruff check` and `ruff format --check` over `src` and `tests` pass.
  - `make lint` still fails, but only because the sandbox will not let ruff read `.claude/loop.md`.
  - `make test`: 2259 pass and 16 fail. These are the same 16 failures as in the last run (14 socket tests the sandbox blocks, plus the two tests on the committed `config/autobot.toml`). The four new tests all pass.

### 3. The skills panel on the game screen: not started
This run was limited to Step 2.

## Files changed

- `src/autobot/tui/reflex_actions.py`: a disabled reflex adds the off line and does nothing else; adds `SKILL_OFF`, `_skill_off` and a docstring sentence.
- `src/autobot/tui/router.py`: the global action keyword is skipped at both levels while the Cancel skill is disabled; adds `_keyword` and a docstring sentence.
- `tests/tui/test_tui_reflex_actions.py`: two tests for disabled reflexes.
- `tests/tui/test_tui_router.py`: two tests for a disabled Cancel.

## For you to do

- **An agent's own `disabled_skills` has no effect yet.** Under the router, the face's running experience is the router itself, not the agent it started, and the router has no `disabled_skills` of its own. So when such an agent lists skills there, `skills()` will not show them as off and nothing enforces them. Only `FaceContext.disable_skill` works end to end today. No built agent disables anything yet, but if this is meant to work, the router would need to pass its running agent's `disabled_skills` on. The plan does not cover that.
- **Small display side effect:** the face notes a reflex line as active before `take` runs, so a disabled reflex briefly shows the previous reflex's status lines again. Fixing that would mean changing `face.py`, which this step does not name.
- Run `make lint` and `make test` outside the sandbox to confirm the socket tests and the `.claude/loop.md` read pass there.
