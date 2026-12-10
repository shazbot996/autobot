---
run: schiele/0366
at: 2026-12-10T20:09:43.956Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: 0574a0e5652e
template-sha: 963e2e5821ed
commit: ecdc19b+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
  - src/autobot/deck/static/deck.js
outcome: success
usage:
  input: 388218
  output: 6021
  peak: 45172
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 12
  sandbox: true
  changed:
    - src/autobot/deck/static/deck.js
---

the "game" view in the deck UI doesn't all fit in the rendered game screen.  the outside edges of the outer most flowchart nodes that forms the "map" for the bot display doesn't all fit in the screen. it's like the outside boundaries it is using are the center of the box, not the outside edges, so the outside edges wrap off the screen on both sides when it is horizontally constrained.
