---
run: schiele/0262
at: 2026-11-29T18:21:43.609Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/the-deck-and-the-daemon-PLAN.md
template: plan
prompt-sha: 7df242af212f
template-sha: dff9cf5cab05
commit: b3fd528+
attachments: []
read:
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - docs/context/ARCH.md
  - docs/context/CONVENTIONS.md
  - Makefile
  - deploy/autobot-listener.service
  - config/autobot.toml
  - src/autobot/tui/session.py
  - src/autobot/tui/router.py
  - src/autobot/tui/runner.py
  - src/autobot/listener/fanout.py
  - src/autobot/listener/control.py
  - src/autobot/listener/events.py
  - src/autobot/agents/base.py
  - src/autobot/agents/response.py
  - docs/plans/active/the-face-s-skills-panel-PLAN.md
  - src/autobot/tui/face.py
  - src/autobot/listener/service.py
  - src/autobot/listener/session.py
  - src/autobot/config.py
  - src/autobot/tui/app.py
  - src/autobot/tui/menu.py
  - src/autobot/tui/state.py
  - src/autobot/tui/screens/service.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/http.py
  - src/autobot/agents/speech.py
  - src/autobot/agents/server_voice.py
  - src/autobot/agents/core.py
  - src/autobot/tui/screens/main.py
  - src/autobot/tui/monitor.py
  - tests/tui/tui_fakes.py
  - pyproject.toml
  - .gitignore
  - src/autobot/agents/registry.py
  - src/autobot/tui/screens/face.py
outcome: success
usage:
  input: 744315
  output: 29032
  peak: 277875
  window: 1000000
cost: 0
---

Make a plan to implement this spec: docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
