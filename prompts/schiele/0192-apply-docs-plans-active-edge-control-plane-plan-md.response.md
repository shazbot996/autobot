---
run: schiele/0192
at: 2026-11-28T17:10:18.973Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: db8f7cb11388
template-sha: bf7cd0cb8062
commit: d04ca84+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/agents/confirm.py
  - src/autobot/tui/router.py
  - src/autobot/tui/face.py
  - src/autobot/agents/core.py
  - src/autobot/tui/screens/main.py
  - tests/agents/test_agent_confirm.py
  - src/autobot/tui/face_meters.py
  - tests/tui/test_tui_face_meters.py
  - src/autobot/tui/screens/routing.py
  - src/autobot/tui/screens/wake_phrase.py
outcome: success
usage:
  input: 5452242
  output: 37449
  peak: 143654
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 63
  sandbox: true
  changed:
    - src/autobot/agents/confirm.py
    - src/autobot/agents/core.py
    - src/autobot/tui/face.py
    - src/autobot/tui/router.py
    - src/autobot/tui/screens/reflexes.py
    - src/autobot/tui/screens/routing.py
    - tests/agents/test_agent_confirm.py
    - tests/tui/test_tui_reflexes_screen.py
    - tests/tui/test_tui_router.py
---

## Result

I applied step 10 only, and stopped one item short of finishing it. The shared confirmation window, the idle wait, the session clock and the **Reflexes and timing** screen are all built and tested. The screen is not on the main menu yet: adding it there breaks the main menu at the minimum terminal size (72×22), so that placement needs your decision.

Step 9 is marked completed in the plan's frontmatter, but it isn't built: the last run (schiele/0190) stopped on the question agent's recording and changed nothing. Step 10 doesn't depend on it.

## Steps

### 1. to 9.: not part of this run

### 10. One confirmation, one timing, and its settings screen: stopped at the menu entry
- **Confirmation window: done, verified.** Every confirmation now times out after `[session] confirm_seconds`, counted from when its question has been spoken, instead of the router's old fixed 10 s. That covers the router's, an agent's and a reflex's (`confirm.py` no longer imports the router).
  - `test_five_silent_seconds_time_it_out` shows the default 5 s timeout and none before it.
  - A new test sets `confirm_seconds = 3`. An agent's confirmation (through `face.confirm`) and one asking a reflex's question both time out at 3.0 s. The router's confirmation on the way in finishes exactly 2 s sooner than with 5 s.
- **Command wait: done, verified.** The router waits `[session] idle_seconds` for a command. I removed the old `LISTEN_SECONDS` constant. `tests/tui/test_tui_router.py`: 39 passed.
- **Session clock: done, verified.** `FaceContext.session_clock()` is the clock less `aside_seconds`. Nothing adds to `aside_seconds` until step 12, so for now it equals the clock. The router, `Confirmation` and the core agent's wait for the next turn measure their windows with it.
- **The screen: done, verified, not on the menu.** It edits `confirm_seconds` and `idle_seconds` through `config_edit`, keeping the file's comments, and lists each reflex's phrase, action and whether it asks first, read-only. Its tests open it directly. They show `confirm_seconds = 3.0` written to a scratch config with the comments kept, a missing `[session]` table added, out-of-range values refused, and everything fitting at 72×22.
- **Why the menu entry is out.** The main menu has room for 14 entries at 72×22. A 15th takes a row from the state panel, and the second line of the state sentence disappears. `test_a_leftover_model_is_named_as_kept_and_the_state_stays_untrained` then fails. I put the four files the entry touched back as committed. Options:
  1. Raise `MIN_HEIGHT` from 22 to 23.
  2. Add a "Reflexes and timing..." entry inside the Word lists screen, which holds the yes and no words the same confirmations use.
  3. Change the state panel so that at two rows it shows the sentence rather than the dataset line.

  Once you choose, the entry itself is small (an `open_reflexes` helper and a `MenuItem` in `screens/main.py`). Inserting it before Google Cloud also means adding one Up press to the menu navigation in `test_tui_agent_words.py`, `test_tui_routing_screen.py` and `test_tui_app.py::test_tab_in_a_text_field_types_nothing_and_switches_nothing`.

**Checks:**
- `make typecheck` passes.
- `ruff check` and `ruff format` pass on every file I changed. `make lint` still exits non-zero only because the sandbox can't read the untracked `.claude/loop.md`.
- `make test`: 1937 passed, 16 failed, the same 16 as the earlier runs. 14 are the sandbox refusing Unix sockets. The other 2 (`test_the_committed_config_is_a_fresh_install`, `test_the_committed_definitions_seed_what_the_agents_need`) fail because the committed config has `theme = "sun"`, which I didn't touch.

### 11. to 15.: not started
Outside this run's scope.

## Files changed

- `src/autobot/agents/confirm.py`: the timeout is now `config.session.confirm_seconds`, measured on the session clock.
- `src/autobot/tui/router.py`: removed `LISTEN_SECONDS`; the wait for a command uses `idle_seconds` on the session clock.
- `src/autobot/tui/face.py`: added `FaceContext.aside_seconds` and `session_clock()`.
- `src/autobot/agents/core.py`: the core agent's wait for the next turn runs on the session clock.
- `src/autobot/tui/screens/reflexes.py` (new): the Reflexes and timing screen.
- `src/autobot/tui/screens/routing.py` (not named in the plan): it imported the removed constant; it now shows `idle_seconds`.
- `tests/agents/test_agent_confirm.py`: the 5 s timeout test, and the shared 3 s window across router, agent and reflex.
- `tests/tui/test_tui_router.py` (not named in the plan): uses the configured timings instead of the removed constant.
- `tests/tui/test_tui_reflexes_screen.py` (new, not named in the plan): the screen's tests.

## For you to do

- Choose where the Reflexes and timing screen opens from (options above), then add the entry and the navigation updates.
- Correct the plan's frontmatter: step 9 is recorded as completed but was not built.
