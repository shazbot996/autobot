---
run: schiele/0190
at: 2026-11-28T17:07:28.261Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 528814cd8093
template-sha: bf7cd0cb8062
commit: 1bb5e05+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/tui/face_meters.py
  - src/autobot/tui/face.py
  - src/autobot/tui/echo.py
  - src/autobot/listener/control.py
  - src/autobot/tui/runner.py
  - tests/tui/test_tui_face_meters.py
  - tests/tui/test_tui_echo.py
  - src/autobot/agents/local_model.py
  - server/tests/test_http.py
  - src/autobot/listener/service.py
  - src/autobot/listener/fanout.py
  - src/autobot/tui/audio.py
  - src/autobot/agents/question.py
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
outcome: success
usage:
  input: 1166132
  output: 6537
  peak: 139491
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 16
  sandbox: true
---

## Result

I stopped at step 9 before changing anything. No files changed, and steps 10 to 15 were outside this run's scope.

## Steps

### 1. to 8.: not part of this run

### 9. The face reads the listener's capture: stopped
- **What the plan assumes.** The face's own microphone stream serves only the meter and the echo. The step names `face_meters.py`, `face.py`, `echo.py`, the listener's `control.py` and `service.py`, `runner.py` and their tests. It says that afterwards "`FaceModel.open()` no longer opens an input stream."
- **What the code has.** The question agent (`src/autobot/agents/question.py`) also records the owner's question through that stream. The plan doesn't mention it. After its beep, the agent:
  - checks the stream is open (`face.mic.stream`), and stops with "the microphone is not open" if not;
  - records through the face's capture, which only that stream feeds (`face.capture.start_recording`);
  - stops recording 1.5 s after the owner stops talking, judged from the live level (`capture.level().peak`);
  - draws its REC view from the same capture;
  - takes the finished clip and transcribes it (`take_clip()`, then `Seams.hearing`).

  The face screen opens that stream for both agents (`screens/face.py`, line 146). Its tests depend on it too (`tests/agents/agent_fakes.py`, `tests/agents/test_agent_question.py`).
- **Why I stopped.** As written, step 9 would leave the question agent unable to record a question. The step's own mechanism, `control record --seconds S`, records a fixed length, so it can't stop when the owner stops talking. Making the agent work would mean choosing a new way for it to hear its question. That is a design choice the plan doesn't make, not a small fix. I didn't do half the step either: the `record` request without the face side would be half-made.
- **What I would propose**, for whoever revises the plan:
  1. **Take the question from the next turn** after the beep. The session's capture already sends speech said after the wake to `/v1/stt`, or to `tiny.en` when the server is away (EC-14). The agent would drop its own recording and its `Seams.hearing` path. This fits EC-2 and EC-14 best. *(Recommended.)*
  2. **Record through the listener with an early stop.** Extend the record request with a stop request or an "until quiet" option, and draw the level from `level` events. This keeps today's behaviour but adds a listener request the plan doesn't have.
  3. **Keep the face's stream for the question agent only.** This breaks EC-2's "other processes never open the microphone", so the spec would have to change.

  Whichever is chosen, step 9 (or a new step before it) should name `src/autobot/agents/question.py`, `tests/agents/agent_fakes.py` and `tests/agents/test_agent_question.py`. They should also go into the plan's `describes:` list.

### 10. to 15.: not started
Outside this run's scope.

## For you to do

- Choose how the question agent hears its question once the face no longer opens the microphone (the options above), and revise step 9 of `docs/plans/active/edge-control-plane-PLAN.md` to match. Then run step 9 again.
