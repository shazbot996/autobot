---
run: schiele/0272
at: 2026-11-30T00:55:53.324Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: 310a78c0dd78
template-sha: 963e2e5821ed
commit: 665e2cd+
attachments: []
read:
  - AGENTS.md
outcome: success
usage:
  input: 2187324
  output: 14789
  peak: 80932
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 39
  sandbox: true
  changed:
    - config/autobot.toml
    - server/src/autobot_server/console/render.py
    - server/tests/test_console_render.py
    - src/autobot/cascade.py
    - tests/agents/test_agent_tree.py
    - tests/test_cascade.py
    - tests/test_config.py
---

The `question` node is gone from the map on both screens, the terminal interface and the web deck. I've only run the tests; I haven't looked at either screen on the NUC or the deck.

**What each screen offers now**
- **Web deck:** weather (and forecast), time, introduce and echo, with Mother at the bottom.
- **Terminal interface:** the same, plus camera. I took camera to be your "one exception": it opens a window on the NUC's own screen, so the deck already left it out.

**What changed**
- **The map:** I removed the `question` route from `config/autobot.toml`. Both screens draw the map from that one tree, so one change covers both.
- **Routing:** with the route gone, the server's model could still have sent a question to `question`, because routing offered it every defined agent. Now only agents with a route can be picked, and `question` comes back as "has no rule, so it is not a route". Anything that isn't weather, time, introduce, echo or camera goes to Mother. Saying "question" now just goes to her too.
- **The `question` agent itself:** its definition stays. It's still the only Gemini agent Mother can hand a hard question to, so she keeps her fallback to Gemini.
- **Server console:** its preview of the routing list now leaves out agents with no route, so it shows what the NUC actually sends.

**Two things to know**
- **The Agent editor no longer shows `question`.** It walks the same tree as the map, so to change that agent's prompt you'd edit its `[[agents]]` entry in `config/autobot.toml` directly.
- **The built-in default routes still include `question`.** They only apply when the config file has no `[[routes]]` at all. Many tests rely on them to reach that agent, so I left them alone.

**Checks**
- **Type check:** `make typecheck` passes.
- **Lint:** `ruff check` and `ruff format --check` both pass. `make lint` still exits with an error, only because the sandbox can't read `.claude/loop.md`.
- **Tests:** 2,809 pass, and 36 fail plus 9 errors, all unrelated to this change. Most are tests that open sockets, which the sandbox blocks. Four others were already failing before I touched anything: the shipped theme is `sun` but the test expects `light`; camera's on-entry confirmation; the devices listed in the config; and the server contract version. The three tests my change broke are updated, and I added two checks that `question` can't be routed to.

Files changed:
- `config/autobot.toml`: removed the `question` route and said in the comment why that agent has none.
- `src/autobot/cascade.py`: routing only offers and accepts agents that have a route.
- `server/src/autobot_server/console/render.py`: the console's routing preview leaves out agents with no route, matching the NUC.
- `server/tests/test_console_render.py`: the shipped routing list no longer has `question`, and Mother can still hand off to it.
- `tests/agents/test_agent_tree.py`: the shipped map's agents are now weather, time, camera, introduce and echo.
- `tests/test_config.py`: the shipped routes are the defaults without `question`.
- `tests/test_cascade.py`: `question` is left off the server's routing list and refused if the server picks it.
