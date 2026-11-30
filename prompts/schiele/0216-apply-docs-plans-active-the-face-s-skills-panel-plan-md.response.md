---
run: schiele/0216
at: 2026-11-28T22:11:34.878Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/the-face-s-skills-panel-PLAN.md
template: apply
prompt-sha: e5dd66c596e8
template-sha: bf7cd0cb8062
commit: "0554143"
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/the-face-s-skills-panel-PLAN.md
  - src/autobot/tui/face.py
  - tests/tui/test_tui_face.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/router.py
outcome: success
usage:
  input: 1252065
  output: 14366
  peak: 81864
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 27
  sandbox: true
  changed:
    - src/autobot/tui/face.py
    - tests/tui/test_tui_face.py
---

## Result

I applied Step 1 (the skills model) and verified it, with one part held back: `reflex_entries` is still in the code (explained below). Steps 2 and 3 were outside this run's scope, so I did not start them.

## Steps

### 1. The skills model: done, verified (one item deferred)
- **`face.py`:**
  - New frozen `Skill` dataclass with the fields `key`, `kind`, `label`, `action`, `asks_first`, `disabled` and `heard`.
  - New constants `SKILL_REFLEX`, `SKILL_CANCEL`, `CANCEL_LABEL`, and a `reflex_skill(action)` helper.
  - `FaceContext` has `disable_skill`, `enable_skill` and `skill_disabled`, backed by `_disabled_skills`. That set is emptied in `close`, `end_session` and `_finish_if_done`.
  - `FaceModel.skills()` gives the reflexes in `[[reflexes]]` order, then Cancel. Cancel's label is the `[words] actions` keywords joined by ` / `, or `cancel` when there are none.
  - A skill counts as disabled when its key is in the context's set or in the running experience's optional `disabled_skills`. The reflex heard is marked `heard` while `reflex_status()` is not empty.
  - The `Experience` docstring now describes `disabled_skills`, and the EC-19 bullet in the module docstring now names `skills()` and the skills panel.
- **`test_tui_face.py`:** five new tests cover each "Done when" item:
  - the default order is five reflexes, each asking first, then `cancel`, and Cancel's label follows the keywords (or reads `cancel` when there are none);
  - `disable_skill("reflex:quiet")` disables only that skill, and the end of a session, a session finishing on its own, and the face closing each clear it;
  - an experience with `disabled_skills={"cancel"}` disables Cancel while it runs, and not once it is done;
  - the heard skill is marked while its status shows, and not after.
- **Checks:**
  - `pytest tests/tui/test_tui_face.py` passes (29 tests), and `make typecheck` passes.
  - `ruff check` and `ruff format --check` over `src` and `tests` pass.
  - `make lint` itself fails only because the sandbox will not let ruff read `.claude/loop.md`.
  - `make test`: 2255 pass and 16 fail. None of the failures come from this change:
    - 14 are socket tests (`tests/listener/test_events.py`, `test_service.py`, `tests/tui/test_tui_monitor.py`) that the sandbox stops from opening a Unix socket.
    - `test_the_committed_config_is_a_fresh_install` fails because the committed `config/autobot.toml` has theme `sun` where the test expects `light`.
    - `test_the_committed_definitions_seed_what_the_agents_need` fails because the committed `camera` agent has its confirmations turned on.
- **Deferred:** the plan says to remove `reflex_entries` in this step. But `src/autobot/tui/screens/face.py` (line 406, through `pack`) still calls it, and that screen only changes in Step 3. Removing it now would break the face screen, the type check and its tests. So `reflex_entries` and its constants `REFLEX_ENTRY` and `ASKS_FIRST` stay, and should be removed in Step 3 along with `pack`.

### 2. A disabled skill does not act: not started
This run was limited to Step 1. One thing for whoever does it: as the plan describes it, `FaceContext.skill_disabled` reads only the context's own set. Only `FaceModel.skills()` also reads an experience's `disabled_skills`. If Step 2 uses `face.skill_disabled` for enforcement, a skill switched off through an experience's `disabled_skills` would show as off but still work. Step 2 will need a check that covers both, and the plan does not say where that goes.

### 3. The skills panel on the game screen: not started
This run was limited to Step 1.

## Files changed

- `src/autobot/tui/face.py`: adds `Skill`, the skill keys, the disabled set with its methods and clearing, `FaceModel.skills()`, and the docstring updates.
- `tests/tui/test_tui_face.py`: adds five tests for the skills model.

## For you to do

- Remove `reflex_entries`, `REFLEX_ENTRY` and `ASKS_FIRST` from `face.py` in Step 3, once the screen no longer calls them.
- Decide where Step 2 checks an experience's `disabled_skills`, so that a skill shown as off really does nothing.
- Run `make lint` and `make test` outside the sandbox to confirm the socket tests and the `.claude/loop.md` read pass there. The two config tests that fail on the committed `config/autobot.toml` are worth a look on their own.
