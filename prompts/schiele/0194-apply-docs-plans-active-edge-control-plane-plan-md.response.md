---
run: schiele/0194
at: 2026-11-28T17:27:29.680Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 6c69c6a1016c
template-sha: bf7cd0cb8062
commit: 2730802+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/tui/face.py
  - src/autobot/tui/router.py
  - src/autobot/agents/speech.py
  - tests/tui/test_tui_face.py
  - src/autobot/agents/confirm.py
  - src/autobot/agents/core.py
  - src/autobot/tui/screens/main.py
  - src/autobot/reflexes.py
outcome: success
usage:
  input: 5045582
  output: 74839
  peak: 208496
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 47
  sandbox: true
  changed:
    - src/autobot/agents/core.py
    - src/autobot/agents/speech.py
    - src/autobot/tui/face.py
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/router.py
    - tests/tui/test_tui_face.py
    - tests/tui/test_tui_reflex_actions.py
---

I've applied step 11 only, and it's done and verified. Reflexes now work on the face: `cancel` ends the session and everything in flight, `stop talking` cuts autobot's speech and the session goes on listening, and a reflex that asks first pauses speech until it is answered.

## Result

Step 11 of 15 applied. Steps 12 to 15 were outside this run's scope.

## Steps

### 1. to 10.: not part of this run

### 11. Reflexes on the face: the control reflexes and cancel: done, verified

**What happens when a reflex arrives**
- The face handles a reflex event before anything else in the same batch, even while autobot is speaking. It drops the turn of that stretch, and the words of a reflex that woke the listener are never treated as a command.
- If the reflex's own wake began the session, the face ends that session before any command is routed.

**Asking first**
- A reflex with `confirm` on asks its question through the shared `Confirmation`.
- Until the question has been answered, the sentence being spoken finishes and the following ones wait.
- The question is asked once that sentence has ended. While it is asked and answered, the running agent is paused, and that time is left out of the session clock, so the router's idle wait doesn't run out meanwhile.
- The answer comes only from the listener's local `reflex` transcripts, so it works with `GAMEON1` off. A transcript that is itself a reflex never counts as an answer.
- A no, or a timeout, adds one summary line and the session carries on, speech included.

**`cancel`** runs in the plan's order:
1. `FaceContext.hush()`: stops playback, clears queued speech, discards renders not yet played (`Voice.discard_pending`).
2. `in_flight.close_all()`.
3. The experience's `cancel()`. The new `Router.cancel()` moves the session to the root and cancels the running agent.
4. `session close`.
5. "Cancelled." in the summary, not spoken, and the eyes play *done*.

The spoken keyword `cancel` still goes back one level, as before.

**`quiet`** hushes the face and calls the new `Router.quiet()`, which tells the running agent to drop what it still had to say.

**Timings:** each reflex is timed from its stretch end (face clock minus `latency_ms`). The *recognised*, *silent* and *ended* rows are kept with their budgets in `FaceModel.reflexes.timings`, ready for step 14 to show.

**Checks**
- **Tests:** `tests/tui/test_tui_reflex_actions.py` and the new tests in `test_tui_face.py` cover the step's "Done when" (36 passed in the two files):
  - **Cancel:** a confirmed `cancel` with a yes during a real core turn stops playback and closes the fake connection. The router ends at the root, the summary's last line is "Cancelled.", no speech is queued, and nothing is added to `Core.messages`.
  - **Quiet:** after a confirmed `quiet`, the core agent ends up listening and the rest of the answer is never played.
- **Full checks:**
  - `make typecheck` passes.
  - `ruff check` and `ruff format` pass on `src` and `tests`. `make lint` still exits non-zero only because the sandbox can't read `.claude/loop.md`.
  - `make test`: 1954 passed, 16 failed. They are the same 16 as in earlier runs: 14 are the sandbox refusing Unix sockets, and 2 are the committed `theme = "sun"`.

**Where I went beyond or short of the plan:**
- **`src/autobot/agents/core.py` (not named in step 11).** I added `Core.quiet()`. Without it, `stop talking` would only cut the current sentence and the core agent would go on to speak the rest of its answer. The answer still arriving isn't spoken, but it is still added to `messages`.
- **Side-task reflexes.** `progress`, `repeat` and `server` are recognised, and their turn is dropped, but each gives only one detail line ("…the server action is not built") until step 12.
- **Timing a reflex that asks first.** Its rows run from when the answer reached the face, not from the answer's last voiced frame. A `transcript` line carries no latency, so the spec's starting point can't be measured. EC-16's "confirmation answered" row isn't measured for the same reason.
- **A reflex during another reflex's question.** It takes the place of the open one.
- **`Speaker` queue fix.** A spoken line now leaves `face.speech` wherever it sits in the queue. Before, a reflex's question spoken ahead of a waiting line stayed in the queue for good.

### 12. to 15.: not started
Outside this run's scope.

## Files changed

- `src/autobot/tui/reflex_actions.py` (new): `Reflexes` takes reflex events, runs the confirmation, carries out `cancel` and `quiet`, and keeps the timings.
- `src/autobot/tui/face.py`: reflex-first `feed`; waking-session end; `end_session`, `hush`, `speech_waits`, `held_seconds`; `Voice.discard_pending`; `tick` pauses the experience while a reflex question is open.
- `src/autobot/tui/router.py`: `cancel()` (to the root, done) and `quiet()` (passed on to the agent).
- `src/autobot/agents/speech.py`: a line waits while a reflex's confirmation is open, a line started before a hush ends unsaid, and a spoken line leaves the queue wherever it stands.
- `src/autobot/agents/core.py` (not named): `quiet()` drops the sentences still to be said.
- `tests/tui/test_tui_reflex_actions.py` (new): cancel, quiet, no/timeout, paused session, waking-session end, dropped turn, timings.
- `tests/tui/test_tui_face.py`: discarding renders, reflex taken while the face holds the listener, the speech gate, the hush.

## For you to do

- Decide whether a transcript should carry a latency, so EC-16's "confirmation answered" row and the confirmed actions' rows can be timed from the answer's last voiced frame as the spec says.
- The plan's frontmatter still lists step 9 as completed, though the earlier run (schiele/0190) stopped and built nothing.
