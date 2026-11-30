---
run: schiele/0186
at: 2026-11-28T16:27:55.533Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 1427d21967a0
template-sha: bf7cd0cb8062
commit: e6c2cf3+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/listener/service.py
  - src/autobot/listener/control.py
  - src/autobot/listener/events.py
  - src/autobot/server/client.py
  - src/autobot/tui/router.py
  - tests/listener/test_control.py
  - src/autobot/listener/reflex.py
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - src/autobot/tui/face.py
  - tests/listener/test_service.py
  - src/autobot/tui/runner.py
  - tests/tui/tui_fakes.py
  - tests/tui/test_tui_router.py
outcome: success
usage:
  input: 17438304
  output: 107662
  peak: 284094
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 134
  sandbox: true
  changed:
    - src/autobot/listener/__init__.py
    - src/autobot/listener/control.py
    - src/autobot/listener/events.py
    - src/autobot/listener/reflex.py
    - src/autobot/listener/service.py
    - src/autobot/listener/session.py
    - src/autobot/tui/face.py
    - src/autobot/tui/router.py
    - src/autobot/tui/runner.py
    - tests/agents/test_agent_confirm.py
    - tests/listener/test_control.py
    - tests/listener/test_service.py
    - tests/listener/test_session.py
    - tests/tui/test_tui_face_screen.py
    - tests/tui/test_tui_router.py
    - tests/tui/tui_fakes.py
---

## Result

I applied step 7 only, as scoped. After a wake, the listener now opens a session and publishes what is said in it as `turn` events. A turn is sent to the server's `/v1/stt` when that is switched on and ready, and otherwise uses the NUC's own `tiny.en` transcript. The face keeps that session open and routes on turns, for every wake kind. The type check passes and lint passes on everything the sandbox can read. Every test my change touches passes. I couldn't run the listener's main loop itself, because it needs the microphone and the model files.

One part of the "Done when" is only partly met. Under openwakeword, a command that follows the wake word as its own utterance routes to the echo. "autobot, echo that" said in one breath does not route.

## Steps

### 1. to 6.: not part of this run
Step 3 is still not built, although the plan's frontmatter marks it completed.

### 7. Listener requests and the session's stream: done, verified (except the main loop)
- **Requests.** `hold` and the new `session keep --stt ready|off` and `session close` go through `run/listener.requests/`.
  - Each request is one file, written under a temporary name first. `SIGUSR2` now means "a request waits", and the listener takes waiting requests oldest first and deletes each file once taken.
  - `hold`'s command line and its output are unchanged. `run/hold.request` is gone.
  - A `session keep` while no session is open is logged and changes nothing, so a late keep can't reopen a closed session.
- **The session** (new `listener/session.py`).
  - It opens on any wake, with `stt` treated as not ready until the face says otherwise. It stays open while `session keep` renews its 30 s lease.
  - It closes on `session close` or when the lease lapses. What is waiting is then dropped, and an answer that arrives after the close is thrown away.
- **Which stretches become turns.** The reflex listener hands each stretch it has transcribed to the session. The session skips:
  - a reflex;
  - a stretch a wake fired in;
  - a stretch with any speech heard while the speaking gate was closed. Only its quiet pre-roll is cut off instead.
  - When `stt_enabled` is on and the face says `stt` is ready, the stretch is sent as one WAV with the IS-16 hints, on a thread of its own. Otherwise, or when the server fails, the turn is the local transcript, so each stretch is transcribed once.
  - Turns come out in stretch order, labelled `server:<model>` or `local:tiny.en`.
- **Face side.**
  - The router sends `session keep` on its first frame, every 10 s, and whenever the watcher's `stt` readiness changes. It sends `session close` once when the session ends.
  - `FaceContext.heard` now takes `turn` events, not detector transcripts.
  - The `NO_WORDS` refusal is gone.
- **Checks.**
  - `pytest tests`: 1730 passed, 16 failed. 14 of the failures are the sandbox refusing Unix sockets. The other 2 are the `TuiConfig` theme and `camera` assertions an earlier run reported, which my change doesn't touch.
  - The new `test_session.py` covers the "Done when": a stretch after the wake goes to the fake server and is published as `server:large-v3-turbo`, and the waking stretch never goes there. With `stt` off the turn is `local:tiny.en`, and after `session close` nothing more is sent. Server failure, the lease, ordering and barge-in are covered too.
  - The new router test covers the openwakeword case: with an openwakeword wake phrase, a later turn routes to the echo.
  - `make typecheck` passes. `ruff check` and `ruff format --check` pass. `make lint` itself stops only because the sandbox can't read `.claude/loop.md`.

**Things to know:**
- **Openwakeword in one breath.** "autobot, echo that" said in one breath doesn't route under openwakeword. That stretch stays on the NUC and is never a turn. Its local transcript only arrives after the wake, too late for the face to take the words that follow the wake phrase. Before this step, openwakeword couldn't route at all.
- **A second wake during a session.** It used to carry its command through the detector transcript. To keep that working, the face now takes the words after the wake phrase of a second wake too, as it already did for the first.
- **A narrow race.** If a session ends and the owner wakes again within about half a second, the router's late `session close` can close the new session. Later keeps are then refused, so that session has no turns.
- **`client.py` is unchanged.** The plan names `src/autobot/server/client.py` for this step, but nothing in it needed to change.

### 8. to 15.: not started
Outside the scope of this run.

## Files changed

- `src/autobot/listener/session.py` (new): the session, its lease, which stretches become turns, and the `/v1/stt` worker with its local fallback.
- `src/autobot/listener/service.py`: the request directory replaces the hold file; the session is wired into the frame path and the main loop; the docstring says the listener now sends to `/v1/stt`.
- `src/autobot/listener/control.py`: `hold` goes through the request directory; new `session keep` / `session close` subcommand.
- `src/autobot/listener/events.py`: the new `TurnEvent` and its `turn` line.
- `src/autobot/tui/face.py`: `heard` takes turns; `keep_session` and `close_session`; a second wake's words are heard.
- `src/autobot/tui/router.py`: keeps and closes the listener's session; `NO_WORDS` removed.
- `src/autobot/tui/runner.py`: the session command lines and their timeout.
- `tests/listener/test_session.py` (new): the session tests.
- `tests/listener/test_control.py`: tests for the request directory and the `session` command.

Not named in step 7, each the smallest change the step needed:
- `src/autobot/listener/reflex.py`: hands each transcribed stretch on to the session.
- `src/autobot/listener/__init__.py`: its docstring no longer says the listener is entirely offline.
- `tests/listener/test_service.py`: the hold tests moved to the request directory.
- `tests/tui/tui_fakes.py`: `FakeRunner` keeps session commands apart, as it does the status poll.
- `tests/tui/test_tui_router.py`, `tests/agents/test_agent_confirm.py`, `tests/tui/test_tui_face_screen.py`: commands after a wake are fed as `turn` lines. The router tests also gain the openwakeword and session-keep tests.

## For you to do

- Run `make test` and `make lint` outside the sandbox to confirm the socket tests and the lint run pass.
- On the NUC, with `stt_enabled` still off: `make up`, then `make launch`. Say "autobot", wait for "Yes?", then say "echo that". Check that a `turn` line with `local:tiny.en` appears on `run/listener.sock` and that the echo runs.
- These documents are now out of date. I didn't edit them:
  - `docs/context/ARCH.md` (around line 187) still describes `run/hold.request`.
  - `docs/context/CONVENTIONS.md` ("Local-only speech") still says the listener never opens a network connection.
- Correct the plan's frontmatter, which still marks step 3 completed.
