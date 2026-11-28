---
run: schiele/0206
at: 2026-11-28T20:05:17.925Z
mode: direct
agent: direct:ask
model: claude:claude-opus-5-5
target: null
template: direct/ask
prompt-sha: beab37dba3ad
template-sha: 44af0dfef32e
commit: 0bf3150
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/inference-server-console-PLAN.md
outcome: success
usage:
  input: 52397
  output: 1462
  peak: 30579
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 3
  sandbox: false
---

Mostly yes. Everything the plan builds runs on `GAMEON1`, the GPU inference server. But it doesn't run only there: a few steps change NUC-side code, and some of its "Done when" checks have to pass on the NUC.

**What runs on `GAMEON1`:**
- **Server changes (steps 1–5):** profiles, the per-request sampling and speech settings, the `/admin/hold`, `/admin/release` and `/admin/reload` path with its 10-minute hold, the Ollama model list and pull, and the evaluation by profile. These are all in `server/src/autobot_server/`.
- **The console (steps 6–11):** a separate process in `server/src/autobot_server/console/`. It calls `require_server_host` at startup and binds to `127.0.0.1:8301` only, so it can only be reached from `GAMEON1` itself (step 6, IC-1, IC-2). The plan also rules out any firewall rule, tunnel or LAN access to it (Out of scope).
- **Runtime control (step 12):**
  - The `console-up`, `console-down`, `console-status`, `console-logs` and `console-install` targets. Each one calls `require_server_host`, so it refuses on any other machine. The plan's test checks that `status` exits 1 on another hostname.
  - The `deploy/autobot-console.service` unit, which runs from `.venv-server`.
  - New `make server-test`, `server-lint` and `server-typecheck` targets, which are meant to pass on `GAMEON1`.

**What touches the NUC:**
- **Step 1:** `src/autobot/config.py`, the NUC's config reader, learns the new `[server]` keys (`profile`, `previous_profile`, `candidate_profile`, `console_port`) and the `[[server.profiles]]` tables, and ignores them. Otherwise it would reject the shared `config/autobot.toml`. "Done when" includes `make test` passing on the NUC.
- **Step 3:** `src/autobot/server/contract.py` gets the three new optional `/health` fields (`profile`, `context`, `hold`), so the NUC still accepts the server's replies once the contract is version `1.1`.
- **Step 9:** `tests/test_console_rendering.py` is marked "NUC only, both packages installed". It checks that the console's copies of the prompt and routing logic match what `autobot.agents.core` and `autobot.cascade` produce from the shipped config.
- **Step 12:** "Done when" needs the `server-*` checks to pass on `GAMEON1` and `make test`, `make lint` and `make typecheck` to pass on the NUC.

So the console and the server changes run on `GAMEON1`, but the plan only counts as done once both machines pass their checks. Writing the code doesn't depend on the machine, since both packages are in the same repo. What depends on the machine is running the steps, because the host checks refuse anywhere but `GAMEON1`.
