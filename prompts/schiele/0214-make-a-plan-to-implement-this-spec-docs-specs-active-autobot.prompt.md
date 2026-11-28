---
run: schiele/0214
at: 2026-11-28T22:07:31.554Z
mode: create
agent: plan
model: claude:claude-opus-5-5
target: docs/plans/active/the-face-s-skills-panel-PLAN.md
template: plan
prompt-sha: 53dd73bbe7b8
template-sha: dff9cf5cab05
commit: c0b1969
attachments: []
read:
  - docs/specs/active/autobot-the-face-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - src/autobot/tui/screens/face.py
  - docs/plans/active/the-face-and-the-echo-PLAN.md
  - src/autobot/tui/face.py
  - tests/tui/test_tui_face_screen.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/tree_game.py
  - src/autobot/config.py
  - src/autobot/tui/router.py
outcome: success
usage:
  input: 526196
  output: 10208
  peak: 92421
  window: 1000000
cost: 0
---

Make a plan to implement this spec: docs/specs/active/autobot-the-face-SPEC.md

We just made some changes to this spec, implemented a new feature we're calling a skills panel, where we will show all of the global commands to clean them up out of the game and tree player view because they're cluttering up the screen, so let's implement the plan to implement these changes.
