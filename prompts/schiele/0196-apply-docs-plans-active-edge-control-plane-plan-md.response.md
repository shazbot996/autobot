---
run: schiele/0196
at: 2026-11-28T17:42:49.898Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 31d4c8af8273
template-sha: bf7cd0cb8062
commit: 8ea34b3+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/face.py
  - src/autobot/agents/speech.py
  - src/autobot/tui/router.py
  - src/autobot/agents/core.py
  - src/autobot/listener/ack.py
  - tests/tui/test_tui_reflex_actions.py
outcome: success
usage:
  input: 4020745
  output: 37032
  peak: 149182
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 44
  sandbox: true
  changed:
    - src/autobot/agents/core.py
    - src/autobot/agents/speech.py
    - src/autobot/tui/face.py
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/router.py
    - tests/tui/test_tui_reflex_actions.py
---

I've applied step 12 only, and it's done and verified. The three side-task reflexes now work on the face: `check progress`, `repeat that` and `server status` each answer in one line, spoken without interrupting the session.

## Result

Step 12 of 15 applied. Steps 13 to 15 were outside this run's scope.

## Steps

### 1. to 11.: not part of this run

### 12. Side tasks: done, verified

**What each one says**
- **`check progress`**: the router now gives a `Progress` snapshot that changes nothing. It holds the agent, its stage (the agent's own, such as `Core.stage`, or the router's phase before an agent runs), how long it has been there, and what it waits on. The core agent reports the home model, Gemini, a tool, your answer, or you.
  - Spoken as, for example, "The core agent is thinking, for 2 seconds." or "Autobot is listening for a command, for 1 second, waiting on you."
  - With no session it says "Nothing is running."
- **`repeat that`**: says the summary an agent last gave. That is recorded when an answer is shown (`FaceContext.respond` and `Core._show`).
- **`server status`**: says the watcher's line, such as "server: up (stt, route, chat)".

**How the answer is spoken**
- Each answer is one summary line, spoken as an aside (`FaceContext.aside`).
- Any other line that is ready to play waits while an aside is pending, so the aside plays in the next gap between sentences. If autobot is silent it plays at once.
- When it plays, its length is added to `aside_seconds`. The session clock already leaves that out, so the idle wait, every confirmation and the core agent's listen deadline all move by the aside's length.
- An aside never reaches `messages` and makes no server or cloud call.

**Checks**
- **The step's "Done when"**: `tests/tui/test_tui_reflex_actions.py` shows that `check progress` asked during a streamed core answer:
  - is spoken between the two sentences;
  - leaves `Core.messages` unchanged;
  - makes the core agent stop listening at listen time plus the aside's length.

  Further tests cover `repeat`, `server`, a side task asking first, no session, a `cancel` dropping an aside not yet spoken, and the progress wording. All 25 tests in the file pass.
- **Full checks**:
  - `make typecheck` passes.
  - `ruff check` and `ruff format --check` pass. `make lint` still exits non-zero only because the sandbox can't read `.claude/loop.md`.
  - `make test`: 1966 passed, 16 failed. They are the same 16 as in earlier runs: 14 are the sandbox refusing Unix sockets, and 2 are the committed `theme = "sun"`.

**Where I went beyond the plan**
- I added an EC-16 timing row, *spoken* (budget 1.5 s). It is recorded when a side task's answer starts playing, but only if autobot was silent when the reflex acted. The plan doesn't ask for it, but the spec's budget table has the row, so step 14 can show it.
- An existing test expected `server status` to give "action is not built". I changed it to expect the confirmation that now opens, and moved the "not built" check to a test with an unknown action.

### 13. to 15.: not started
Outside this run's scope.

## Files changed

- `src/autobot/tui/reflex_actions.py`: the `progress`, `repeat` and `server` actions, the progress wording (`progress_line`), and the *spoken* timing row.
- `src/autobot/tui/face.py`: the aside queue (`aside`, `aside_pending`, `may_play`, `tick_asides`), `last_summary`, asides run each frame and cleared on close.
- `src/autobot/agents/speech.py`: `Speaker` takes `aside=`, waits while an aside is pending, records `played_at`, and adds an aside's length to `aside_seconds`.
- `src/autobot/tui/router.py`: the `Progress` snapshot, `Router.progress(face)`, and tracking of when the stage last changed.
- `src/autobot/agents/core.py`: `waiting_on`, which model the worker is asking, and `last_summary` set when an answer is shown.
- `tests/tui/test_tui_reflex_actions.py`: the side-task tests, and the updated "turn of a reflex stretch is dropped" test.
