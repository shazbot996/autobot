---
run: schiele/0220
at: 2026-11-28T22:19:34.830Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/the-face-s-skills-panel-PLAN.md
template: apply
prompt-sha: c9a054e33d2b
template-sha: bf7cd0cb8062
commit: f9d1d2a+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/the-face-s-skills-panel-PLAN.md
  - src/autobot/tui/screens/face.py
  - tests/tui/test_tui_face_screen.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/router.py
  - tests/tui/test_tui_reflex_actions.py
  - src/autobot/tui/face.py
  - src/autobot/tui/ui.py
outcome: success
usage:
  input: 2182378
  output: 28097
  peak: 102134
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 36
  sandbox: true
  changed:
    - src/autobot/tui/face.py
    - src/autobot/tui/screens/face.py
    - tests/tui/test_tui_face_screen.py
---

## Result

I applied Step 3, the last step of the plan, and verified it. The new tests pass, and so do lint and the type check. Steps 1 and 2 were done in earlier runs. I could not try the NUC check (`make launch`, then Tab to the face) from here.

## Steps

### 1. The skills model: done in an earlier run (schiele/0216)
That run left one item undone: removing `reflex_entries` from `face.py`. Its last caller was the screen code this step removed, so I deleted it here, with its two constants `REFLEX_ENTRY` and `ASKS_FIRST`. Nothing else in `src` or `tests` used them.

### 2. A disabled skill does not act: done in an earlier run (schiele/0218)
Not changed.

### 3. The skills panel on the game screen: done, verified
- **Layout:** `draw_detail` now splits the detail panel in two. On the left is a **Skills** panel, `clamp(width // 4, 20, 28)` columns wide. On the right is the playing field: the **Map** (drawn by `draw_map`, with the protagonist at its centre) or the running agent's panel, drawn by `draw_level`.
- **`draw_skills`** shows, top to bottom:
  - a `Reflexes` heading, then one row per reflex: a `●` mark, the phrase, and ` ?` when it asks first;
  - an `Always` heading, then the Cancel row;
  - the status lines of the reflex just heard.
- **Row styles:** an enabled row is normal. The reflex just heard is in the accent colour. A disabled row is dim, has an `x` for its mark and ends in `off` when there is room.
- **When space is short:** the skills always stay, and a `+N more` row appears if even they don't all fit. The `Reflexes` heading is dropped first, then `Always`, then the oldest status lines.
- **Removed:** the `say [cancel] to go back` edge note, the reflex list at the map's foot, the reflex lines at the foot of an agent's view, and `pack`, `draw_reflexes`, `REFLEXES`, `ENTRY_GAP`, `PACK_INDENT` and `MAP_CENTRE_ROWS`. An agent's view now uses its panel's full height.
- **Kept:** the `[mark]` over the protagonist and in the agent panel's edge.
- **Docstring:** the screen's docstring now describes the Skills panel and says it stays while an agent runs.
- **Tests:**
  - The reflexes test reads everything from the Skills panel. It also checks that the `cancel ?` row turns from normal to the accent colour once heard, and that the Map holds none of it.
  - The protagonist test checks, at both sizes, that the edge note is gone, that Skills is left of Map, that `● cancel` stands under `Always`, and that the Map holds no skill text.
  - New: `test_the_skills_panel_stays_while_an_agent_runs`, at both sizes, and `test_a_disabled_skill_is_shown_disabled` (dim, `x`, `off`, then back to normal).
  - The checks that rows fit within 72 and 120 columns are kept.
- **Checks:**
  - `pytest tests/tui/test_tui_face_screen.py`: 18 passed.
  - `make typecheck`: passed.
  - `ruff check` and `ruff format --check` over `src` and `tests`: passed.
  - `make lint` fails only because the sandbox won't let ruff read `.claude/loop.md`.
  - `make test`: 2262 passed, 16 failed. These are the same 16 as in the last two runs (14 socket tests the sandbox blocks, plus the two tests on the committed `config/autobot.toml`).

**Where the result differs from the plan:**
- **The panel is too narrow at 72 columns.** The plan says the longest default phrase, `check progress ?`, fits at 72 columns. It doesn't. The panel is 20 columns wide but only 16 inside, and the row with its mark is 18. So `check progres~` and `server status~` are cut at 72 columns, and a disabled row has no room for `off` there. At 120 columns everything fits.
- **Status lines are kept or dropped whole.** Otherwise a stray fragment like `s left` could show on its own. The headings give way only to a status line that then fits whole. At 72×22 the panel has 7 rows, which the five reflexes, `Always` and Cancel fill, so no status line shows at that size.
- **`[cancel]` labels still appear on the Map.** They sit beside each level of the tree and are drawn by the tree's own picture (`autobot.agents.tree.layout`), not by the screen. The plan puts changes to the tree's layout out of scope, so they are still there.

## Files changed

- `src/autobot/tui/screens/face.py`: Skills panel on the detail panel's left, the playing field beside it, the reflex text removed from the playing field, docstring updated.
- `src/autobot/tui/face.py`: removed `reflex_entries`, `REFLEX_ENTRY` and `ASKS_FIRST` (the item Step 1 left undone).
- `tests/tui/test_tui_face_screen.py`: panel helpers, the reflexes and protagonist tests updated, two new tests.

## For you to do

- On the NUC: run `make launch`, press Tab to the face, and check that the five reflexes and Cancel run down the left with the playing field clear.
- Decide whether to make the panel fit `check progress ?` at 72 columns, by widening it or changing the 20-column minimum. Either way, choice 6 of the plan is wrong as written.
- Decide whether the tree's own `[cancel]` labels should leave the Map too. That would be a change to `autobot.agents.tree`, which this plan doesn't cover.
- Run `make lint` and `make test` outside the sandbox to confirm the `.claude/loop.md` read and the socket tests pass there.
- The plan's "Changes needed elsewhere" are still to do: EC-19 in the edge control plane spec, AG-14/AG-3 in the agents spec, `AGENTS.md` and `CHANGELOG.md`.
