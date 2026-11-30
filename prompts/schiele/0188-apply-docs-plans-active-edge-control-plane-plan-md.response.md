---
run: schiele/0188
at: 2026-11-28T16:55:33.626Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 4b9ee069387a
template-sha: bf7cd0cb8062
commit: 84a7162+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - src/autobot/server/client.py
  - src/autobot/agents/local_model.py
  - src/autobot/agents/core.py
  - server/src/autobot_server/http.py
  - tests/server/test_client.py
  - tests/agents/test_agent_core.py
  - src/autobot/listener/session.py
  - tests/listener/test_session.py
  - server/src/autobot_server/chat.py
  - server/src/autobot_server/job.py
  - tests/server/server_fakes.py
  - src/autobot/tui/app.py
  - src/autobot/tui/face.py
outcome: success
usage:
  input: 5930522
  output: 62902
  peak: 187602
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 60
  sandbox: true
  changed:
    - server/src/autobot_server/chat.py
    - server/src/autobot_server/http.py
    - server/tests/test_http.py
    - src/autobot/agents/core.py
    - src/autobot/agents/local_model.py
    - src/autobot/agents/models.py
    - src/autobot/listener/service.py
    - src/autobot/listener/session.py
    - src/autobot/server/client.py
    - src/autobot/tui/app.py
    - src/autobot/tui/face.py
    - tests/agents/test_agent_core.py
    - tests/listener/test_session.py
    - tests/server/server_fakes.py
    - tests/server/test_client.py
---

## Result

I applied step 8 only, as scoped. A request to the inference server can now be closed mid-flight from any thread. The cancelled call ends as `cancelled`, and no other model is asked in its place. The core agent drops anything that arrives after a cancel. When the NUC hangs up, the server frees the chat job well under 0.5 s.

Type check, lint and formatting pass. The full suite has 1929 passed and 16 failed, the same 16 the earlier run reported: 14 are the sandbox refusing Unix sockets, and 2 are config tests this step doesn't touch. Steps 9 to 15 are not started.

## Steps

### 1. to 7.: not part of this run

### 8. Closing requests in flight: done, verified
- **Client.** Each request registers its open socket with a shared `InFlight` registry as soon as the socket opens, before anything is sent.
  - `close_all()` shuts every registered socket down and returns how many there were.
  - A request that hasn't opened its socket yet is shut the moment it does. One that starts after the close is left alone.
  - A closed request ends in `ServerUnavailable("cancelled")` and is not tried again.
  - The transport moved from `urllib` to `http.client`, still with no proxy and no retry.
  - **Beyond the plan:** `chat` (the non-streamed call) is closed too, not just `stt`, `route` and `stream_chat`. The watcher's `health` poll never is.
- **Local model.** A cancelled request raises `Cancelled`, a kind of `ModelError`. `first_answer` stops on it instead of moving on to Gemini.
- **Core agent.** `cancel()` moves a per-turn generation number on, and every worker checks it: the chat worker, the tools worker and the handoff's ask. After a cancel, a token, answer or Gemini reply is dropped. It is never spoken, never added to `messages`, and no other model is asked. A stream still arriving is closed.
- **Face.** `FaceContext.in_flight` is the registry its seams' client uses, carried in a new `Seams.in_flight`. **This runs the other way from the plan's wording**, because the client is built before the face. So the face takes the client's registry; it doesn't create one and hand it out.
- **Listener.** `session close` now also closes a `/v1/stt` request in flight; `session.py` had left this to step 8. A closed request doesn't fall back to the local transcript.
- **Server.** While a stream waits for its next token, a watcher thread looks at the request socket for the NUC hanging up. When it sees one, it closes the stream and the job slot is freed at once.
  - **Part of the plan's text isn't met:** the Ollama reply isn't closed at once. Its generator is busy on the handler thread, so it can't be closed from the watcher. It closes once its next piece arrives and the handler lets the stream go. Until then Ollama keeps generating, beside any new request it has admitted.
- **Checks.**
  - **Client:** `close_all()` shuts the fake connection and `stream_chat` then raises "cancelled". A test on the real `http.client` transport (over a socket pair) shows a read blocked on the socket interrupted by `close_all()`.
  - **Core:** a cancel mid-stream leaves `messages` holding only the owner's turn, says nothing, stops reading the stream and asks no fallback model.
  - **Server:** after the NUC hangs up before the first token, `job.admitted` drops to 0 in under 0.5 s and a new request is answered. I confirmed the test fails with the watcher disabled.
  - The threaded tests passed 8 runs out of 8.
  - Not done: `ServerHearing` still falls back to the local `tiny.en` when its request is cancelled. That's a fallback rather than a retry, so I left it.
  - Not wired yet: `Core.cancel()` doesn't call `close_all()` itself. Step 11's cancel does that, so nothing in the app triggers it until then.

### 9. to 15.: not started
Outside the scope of this run.

## Files changed

- `src/autobot/server/client.py`: the `InFlight` registry, the `http.client` transport, registration on each session request, and the `cancelled` failure.
- `src/autobot/agents/local_model.py`: the new `Cancelled` error for a closed request.
- `src/autobot/agents/core.py`: the per-turn generation number, checked by every worker; a stream is closed once it's no longer read.
- `server/src/autobot_server/http.py`: the hang-up watcher, which closes the stream at once.
- `tests/server/test_client.py`: tests for closing, threads, the registry, and the real transport over a socket pair.
- `tests/agents/test_agent_core.py`: tests for a cancel mid-stream, no fallback after a cancel, and `Cancelled` ending the chain.
- `server/tests/test_http.py` (new; the plan calls it modified, but it didn't exist): a whole stream, and a hang-up freeing the job.

Not named in step 8, each the smallest change it needed:
- `server/src/autobot_server/chat.py`: `EventStream.close` can now be called from the watcher's thread while the handler waits on a token.
- `src/autobot/agents/models.py`: `first_answer` stops on `Cancelled`.
- `src/autobot/tui/face.py`: `Seams.in_flight` and `FaceContext.in_flight`.
- `src/autobot/tui/app.py`: `seams()` passes the client's registry.
- `src/autobot/listener/session.py`: `close()` also closes what is in flight.
- `src/autobot/listener/service.py`: `build_session` gives the session the client's `close_all`.
- `tests/server/server_fakes.py`: `FakeTransport` takes `opened` and keeps a fake connection for each request.
- `tests/listener/test_session.py`: the rig takes a `cancel` callback; a test shows `session close` closing the `/v1/stt` connection.

## For you to do

- Run `make test` and `make lint` outside the sandbox to confirm the socket tests pass there.
- On `GAMEON1`, check that the hang-up watcher works on a real TCP connection: start a streamed chat from the NUC, kill the client before its first token, and check that a new chat is admitted at once.
