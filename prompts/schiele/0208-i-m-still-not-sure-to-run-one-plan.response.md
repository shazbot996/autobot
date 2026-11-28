---
run: schiele/0208
at: 2026-11-28T20:09:17.252Z
mode: direct
agent: direct:ask
model: claude:claude-opus-5-5
target: null
template: direct/ask
prompt-sha: 3ce0f6363d1e
template-sha: 44af0dfef32e
commit: a16fbdb
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/inference-server-console-PLAN.md
  - Makefile
  - docs/context/INFRASTRUCTURE.md
  - .git/config
  - docs/plans/active/gpu-inference-server-bring-up-on-gameon1-PLAN.md
  - src/autobot/server/contract.py
outcome: success
usage:
  input: 361485
  output: 5064
  peak: 60641
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 11
  sandbox: false
---

You don't need two plans. Have the NUC agent write and test all twelve steps, then have the GAMEON1 agent install the result and run the checks that need the real machine. The order below follows from how each step is checked.

**Why the NUC does the building**
- On the NUC, `make setup` also installs the server package (`pip install --editable ./server`). So `make test`, `make lint` and `make typecheck` there already cover `server/tests` on fakes.
- Every "Done when" in steps 1–11 is a test on fakes, or a test that needs the NUC.
- GAMEON1 can't do this. It has no `.venv` and no NUC models, so `make test` doesn't run there (INFRASTRUCTURE.md). Step 9's `tests/test_console_rendering.py` is "NUC only, both packages installed".
- The bring-up plan already worked this way: code built on the NUC on fakes, then GAMEON1 ran only what needed it.

## Phase 1: on the NUC, the code (steps 1 → 12, in plan order)

Run the steps in plan order; each builds on the last. Four separate apply runs keep each one manageable:

1. **Steps 1–5, the server side.**
   - Step 1 has to land first. It teaches both config readers the new `[server]` keys. Without it, the NUC's `src/autobot/config.py` rejects the shared `config/autobot.toml` as soon as `console_port` appears.
   - Step 3 also updates the NUC's `src/autobot/server/contract.py`.
2. **Steps 6–8:** the console process, the store, and the Profiles, Status and Models screens.
3. **Steps 9–11:** Parameters, Speech-to-text and Prompts, the Playground and Evaluation. Step 9's `tests/test_console_rendering.py` passes here.
4. **Step 12, the NUC half only.** Tell the agent: "write the code and verify everything except `make server-test`, `server-lint` and `server-typecheck` on GAMEON1; leave those for GAMEON1."
   - The code covers `control.py`, `deploy/autobot-console.service`, the Makefile targets and the `dev` extra in `server/pyproject.toml`.
   - The NUC can check these: the bare `make` listing, `test_console_control.py` (it fakes the hostname `branch`), and `make test`, `make lint` and `make typecheck`.

## Phase 2: you commit and push from the NUC

Agents don't commit unless you ask (AGENTS.md).

Order matters here: **the NUC must run the new code before GAMEON1's server does.** The NUC's contract reader refuses any key it doesn't know. As soon as a profile is installed or the console holds the server, `/health` carries `profile`, `context` or `hold`, and an old NUC would reject every health reply. The version `"1.1"` itself is fine, because the NUC compares only the major part. Since the NUC built the code, it already has it; restart the listener with `make down` then `make up` if it's running.

## Phase 3: on GAMEON1, install and run (this finishes step 12)

Tell the agent there: "finish step 12 of `docs/plans/active/inference-server-console-PLAN.md` on this host." Then, in order:

1. `git pull` in GAMEON1's checkout.
2. `make server-setup`: reinstalls `./server[gpu,dev]`, so pytest, ruff and mypy no longer need installing by hand.
3. `make server-test`, `make server-lint`, `make server-typecheck`. This is step 12's GAMEON1 "Done when".
4. `make server-down`, then `make server-up`: restarts `autobot-server.service` on the new code. With no profile installed it behaves as before (IC-25).
5. `make server-check`: the real models still answer.
6. `make console-install`, or `make console-up` to try it first, then `make console-status`. Open `http://127.0.0.1:8301/` on GAMEON1.
7. Optional, real use: from the console, "New from current settings", then `make server-eval PROFILE=<name>`.

## Phase 4: back on the NUC

Run `make server-ping`. It should still read `up` with all three jobs ready, which shows the NUC accepts the 1.1 health reply.

## Two things to watch
- **The config file will drift.** The console saves profiles into `config/autobot.toml` in GAMEON1's checkout. That's an uncommitted change there, so a later `git pull` on GAMEON1 can conflict. Commit those edits from GAMEON1, or carry them over by hand. Also, the Prompts preview reads `[[agents]]` from GAMEON1's copy, so it's only as current as its last pull.
- **The documentation updates are a separate run.** The plan lists them under "Changes needed elsewhere": ADR 0008, the inference server spec, AGENTS.md and the context docs. They aren't numbered steps, so they don't depend on a machine. Do them on the NUC after phase 1 or after phase 3. Afterwards is better, so INFRASTRUCTURE.md can record the console as it actually runs.
