---
run: schiele/0198
at: 2026-11-28T17:53:59.088Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 36ade1e7c6b2
template-sha: bf7cd0cb8062
commit: 9dbde10+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/tui/face.py
  - src/autobot/agents/core.py
  - src/autobot/listener/ack.py
  - tests/agents/test_agent_core.py
  - src/autobot/agents/speech.py
outcome: success
usage:
  input: 1425207
  output: 12832
  peak: 81155
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 25
  sandbox: true
  changed:
    - src/autobot/agents/core.py
    - src/autobot/listener/ack.py
    - src/autobot/listener/service.py
    - src/autobot/tui/face.py
    - tests/agents/test_agent_core.py
    - tests/tui/test_tui_face.py
---

## Result

I applied step 13 only, and it is done and verified. autobot now never says a wake phrase straight before a reflex phrase, so it can't set off its own reflexes. The text on screen is unchanged; only what is spoken is scrubbed. Steps 14 and 15 were outside this run's scope.

## Steps

### 1. to 12.: not part of this run

### 13. The scrub on the speech path: done, verified

**What changed**
- **`Voice`**: now takes `wake_phrases=` and `reflexes=`, which the face fills in from its configuration. `prepare(text)` renders `scrub(text)` but files the render under the text as shown. The summary and the speech queue still hold the original line.
  - Every `Speaker`, confirmation, aside, the introduce script and the echo's line already go through `face.voice.prepare` and `clip`, so all of them are scrubbed with no changes to those callers. I checked the callers in `speech.py`, `question.py`, `echo.py`, `reflex_actions.py` and `screens/face.py`.
- **The acknowledgement**: `ack.render` takes `wake_phrases=` and `reflexes=` and synthesises `scrub([ack].text)`. The listener's `service.main` and the ack's own `main` pass them in.
- **Sentence cut**: `SummaryStream` takes the wake phrases. A sentence that ends in a wake phrase is held back until the next one is cut, and the two are given out as one sentence. A sentence still held when the stream ends is given out with whatever text is left. The core agent builds each turn's stream with the configured wake phrases.

**Checks**
- **The step's "Done when"**: a new test in `test_agent_core.py` has the model answer "Say autobot. Cancel to stop.". The render is asked for "Say. Cancel to stop.", and the summary shows "Say autobot. Cancel to stop.".
  - A test of the sentence cut covers holding back, the end of a stream, and no wake phrases.
  - A face test checks that `say` renders the scrubbed line while the summary, the queue and `clip()` keep the shown text.
- **`make typecheck`**: passes.
- **Lint**: `ruff check` and `ruff format --check` over `src` and `tests` pass. I ran ruff directly, because in earlier runs `make lint` failed only because the sandbox can't read `.claude/loop.md`.
- **`make test`**: 1969 passed, 16 failed. They are the same 16 as in earlier runs: 14 fail because the sandbox refuses Unix sockets, and 2 because the committed config has `theme = "sun"`. The agent and face test files pass in full (241 tests).

**Not checked by a test**: that `ack.render` scrubs its text. The only test of that function uses the real piper voice, so I checked the change by reading. It is outside the test files this step names.

**One file the plan did not name**: `src/autobot/listener/service.py` had to change so that it passes the wake phrases and reflexes to `ack.render`.

### 14. to 15.: not started
Outside this run's scope.

## Files changed

- `src/autobot/tui/face.py`: `Voice` takes the wake phrases and reflexes, renders lines scrubbed, and files each render under the shown text; `FaceModel` passes them in.
- `src/autobot/listener/ack.py`: `render` scrubs `[ack].text` before synthesis; `main` passes the wake phrases and reflexes.
- `src/autobot/listener/service.py`: passes the wake phrases and reflexes to `render` (the one file the plan did not name).
- `src/autobot/agents/core.py`: `SummaryStream` holds back a sentence ending in a wake phrase and gives it out with the next; each turn's stream gets the configured wake phrases.
- `tests/agents/test_agent_core.py`: tests for the held sentence and for the streamed "Say autobot. Cancel to stop." pair.
- `tests/tui/test_tui_face.py`: a test that the voice renders the scrubbed line and files it under the shown line.
