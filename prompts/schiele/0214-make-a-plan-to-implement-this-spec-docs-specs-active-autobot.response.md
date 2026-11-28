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

---
parent: docs/specs/active/autobot-the-face-SPEC.md
type: plan
title: The face's skills panel
authority: prescriptive
status: active
describes:
  - src/autobot/tui/face.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/router.py
  - src/autobot/tui/screens/face.py
  - tests/tui/test_tui_face.py
  - tests/tui/test_tui_reflex_actions.py
  - tests/tui/test_tui_router.py
  - tests/tui/test_tui_face_screen.py
provenance:
  - run: schiele/0213
    at: 2026-11-28T22:07:31.554Z
    mode: create
---

# The Face's Skills Panel — Implementation Plan

Implements the autobot — The Face spec (`docs/specs/active/autobot-the-face-SPEC.md`).

This is a differential plan. The earlier plan, `docs/plans/active/the-face-and-the-echo-PLAN.md`, has all nine of its steps completed. Later work then added the router, the agent tree game screen and the control plane's reflexes, so FS-1 to FS-15 are built. The 2026-11-28 revision added FS-16, and that is the only change here.

Today `src/autobot/tui/screens/face.py` draws the reflexes and the cancel keyword inside the playing field:

- `draw_detail` puts the global action keywords in the Map panel's top edge as `say [cancel] to go back`.
- `draw_reflexes` with `pack` lists the configured reflexes at the map's foot as `reflexes:   "cancel" -> cancel, asks first   …`, followed by the reflex heard last.
- `draw_level` puts the reflex heard at the foot of an agent's running view.

The model has `FaceModel.reflex_entries` and `FaceModel.reflex_status`. Nothing in `face.py`, `reflex_actions.py`, `router.py` or `config.py` lets an agent or application disable a reflex or the cancel keyword.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| FS-1 Face is a TUI screen | `screens/face.py`, opened by Tab from the main menu, themed, `T` works | Implemented (no change) |
| FS-2 Layout | Header, summary and autobot band, detail panel, ticker row | Implemented (no change) |
| FS-3 Ticker | `face_ticker.Ticker` fed from `run/listener.sock`, wake cells in `theme.wake`, down sentence | Implemented (no change) |
| FS-4 Microphone meter | `MicMeter` in the header with three bands and `NO SIGNAL` | Implemented (no change) |
| FS-5 Eyes | `face_reactions.Eyes`, `draw_eyes` in ASCII and line-drawing forms | Implemented (no change) |
| FS-6 Mouth | `Mouth` follows the clip playing | Implemented (no change) |
| FS-7 Reactions as data | `BUILTIN_REACTIONS`, `reaction_set`; an experience's set falls back to the built-in | Implemented (no change) |
| FS-8 Summary panel | `SummaryPanel`, `FaceContext.say` and `respond` | Implemented (no change) |
| FS-9 Detail panel | `DetailPanel`, which scrolls with the Live monitor's keys in an agent's view | Implemented (no change) |
| FS-10 Experience | `Experience` protocol; `FaceModel._wake` begins one session at a time | Implemented (no change) |
| FS-11 Echo | `tui/echo.py`, reached by its command | Implemented (no change) |
| FS-12 No self-hearing | `control hold`, `FaceContext.hold`, ticker muted | Implemented (no change) |
| FS-13 Local, autobot's voice | `face_voice.synthesise` under the offline guard | Implemented (no change) |
| FS-14 Front, testable, NUC only | Logic in modules that do no drawing; `require_nuc` off the NUC | Implemented (no change) |
| FS-15 Command routing | `tui/router.py` with the cascade and the Agent routing screen | Implemented (no change) |
| FS-16 Skills panel | Reflexes, the reflex heard and `say [cancel] to go back` are drawn in the playing field. No skill can be disabled. | A **Skills** panel on the detail panel's left on both the map and an agent's view, listing each reflex and Cancel and showing disabled skills as disabled. A seam lets an experience disable skills, and a disabled skill does not act. The playing field holds only the tree and the protagonist. |

## 1. The skills model

**Files:** modified `src/autobot/tui/face.py`, `tests/tui/test_tui_face.py`.

- Add a frozen `Skill` dataclass with these fields:
  - `key`: `cancel`, or `reflex:<action>`.
  - `kind`: `reflex` or `cancel`.
  - `label`: the reflex's phrase, or the global action keywords joined by ` / `.
  - `action`.
  - `asks_first`.
  - `disabled`.
  - `heard`: true while that reflex's status is shown.
- Define the keys as `SKILL_CANCEL = "cancel"` and `reflex_skill(action)`.
- `FaceModel.skills()` returns the reflex skills in `[[reflexes]]` order, followed by one Cancel skill. The Cancel skill's label comes from the `[words]` global action keywords, the same list `autobot.agents.tree` reads. When no keyword is configured the Cancel entry is still listed, with the label `cancel`.
- `FaceContext` gains `disable_skill(key)`, `enable_skill(key)` and `skill_disabled(key)`, backed by a set. The face clears the set whenever a session ends or the face closes (`end_session`, `_finish_if_done`, `close`), so a skill is shown disabled only for as long as something keeps it disabled.
- An experience may also have an optional `disabled_skills` property, documented in the `Experience` protocol's docstring the same way as `cancel()` and `quiet()`. `skills()` treats a key as disabled when it is in the context's set or the running experience's property. No built agent disables anything.
- `reflex_entries` is removed, and nothing outside the screen calls it. `reflex_status` stays as it is.
- Update the module docstring's EC-19 bullet to name `skills()` and the skills panel.

**Done when:** tests in `test_tui_face.py` show all of these:

- With the default reflexes, `skills()` gives the five reflex skills in order, then `cancel`. Each reflex skill has `asks_first` true.
- `disable_skill("reflex:quiet")` marks only that skill disabled, and ending the session clears it.
- A fake experience whose `disabled_skills` is `{"cancel"}` makes the Cancel skill disabled while it runs, and not once it is done.
- The skill of a reflex heard has `heard` true while `reflex_status()` is non-empty.

## 2. A disabled skill does not act

**Files:** modified `src/autobot/tui/reflex_actions.py`, `src/autobot/tui/router.py`, `tests/tui/test_tui_reflex_actions.py`, `tests/tui/test_tui_router.py`.

- `Reflexes.take` checks `skill_disabled(reflex_skill(action))` before it confirms or acts.
  - A reflex whose skill is disabled is one detail line: `"<phrase>" is off right now.`
  - Its stretch's turn is still dropped (EC-7), and nothing else happens: no confirmation, no hush, no aside.
- The router's global action keyword check, at the agents' level and while an agent listens (AG-14), skips the keyword while `skill_disabled(SKILL_CANCEL)`. Until the skill is enabled again, the transcript goes on to the rules.
- Update both module docstrings with one sentence each.

**Done when:**

- A test with `reflex:cancel` disabled feeds a `cancel` reflex line. The detail panel holds the off line, the session is still running, and no `Cancelled.` line appears.
- A router test with `cancel` disabled shows that saying `cancel` at the agents' level does not end the session.

## 3. The skills panel on the game screen

**Files:** modified `src/autobot/tui/screens/face.py`, `tests/tui/test_tui_face_screen.py`.

- `draw_detail` splits the detail rect into a **Skills** panel on the left and the playing field on the right, on the map and on an agent's running view alike. The Skills panel is `clamp(width // 4, 20, 28)` columns wide, and the playing field takes the rest:
  - On the map, the playing field is the **Map** panel, drawn by `draw_map` into its own inside rect. The protagonist stays at the playing field's centre.
  - On an agent's view, the playing field is the agent's panel, titled with its name, and `draw_level` draws it as now.
- `draw_skills(canvas, rect)` draws, top to bottom:
  - A `Reflexes` heading in `theme.heading`.
  - One row per reflex skill: a mark, the phrase, and ` ?` when it asks first. The mark is `glyphs.bullet`; a disabled skill's mark is `x`.
  - An `Always` heading.
  - The Cancel row.
  - Below the skills, the reflex heard's status lines from `reflex_status()`, wrapped to the panel's width, with trouble lines in `theme.warning`. These are the recognition time, the open confirmation with its seconds left, and the rows over budget (EC-19).
- Each row is styled by state:
  - Enabled rows use `theme.normal`.
  - The heard skill's row uses `theme.accent`.
  - A disabled row uses `theme.dim` and ends in `off` when the width allows.
- When rows run short, the skills always stay: the headings go first, then the oldest status lines. If even the skill rows do not all fit, the last row reads `+N more`.
- Remove from the playing field:
  - the `say [keywords] to go back` edge note;
  - the `pack` and `draw_reflexes` foot on the map;
  - the reflex foot of `draw_level`.

  Delete `pack`, `REFLEXES`, `ENTRY_GAP`, `PACK_INDENT` and `MAP_CENTRE_ROWS`. An agent's view then gets the whole height of its panel for its lines.
- The `[mark]` over the protagonist and in the agent panel's edge stays where it is (EC-19). It belongs to the character, not to the skills list.
- Update the screen's docstring: the map's left holds the skills panel, which stays while an agent runs.
- Update the tests:
  - In `test_the_game_screen_shows_the_reflexes_and_the_one_heard`, read the reflexes, the heard line and the window countdown from the Skills panel's columns. Assert that the `┌─ Map ` panel holds none of them.
  - In `test_the_protagonist_walks_the_tree_as_the_session_moves`, assert that `say [cancel] to go back` is gone from the Map row, and that `cancel` stands under `Always` in the Skills panel.
  - Add `test_the_skills_panel_stays_while_an_agent_runs`: `┌─ Skills ` and `┌─ time ` are both in the frame, and no reflex text is inside the time panel.
  - Add `test_a_disabled_skill_is_shown_disabled`: after `disable_skill("reflex:quiet")`, the `stop talking` row is drawn with the dim attribute and the `x` mark. After `enable_skill`, it returns to normal.
  - Keep every existing assertion that rows fit within 72 and 120 columns.

**Done when:**

- At 72×22 and 120×40, the face's frame shows `┌─ Skills ` left of `┌─ Map `, and the Map panel's rows contain only the tree and the protagonist.
- While the time agent runs, `┌─ Skills ` is still there.
- A disabled skill is drawn dim with its mark.
- `make test`, `make lint` and `make typecheck` pass.
- On the NUC, `make launch`, then Tab to the face, shows the five reflexes and Cancel down the map's left side, with the playing field clear of them.

## 4. Choices the spec leaves open

1. **What a skill is.** There is one skill per `[[reflexes]]` entry and one Cancel skill, which stands for the `[words]` global action keywords (AG-14's one level back). The `cancel` reflex is a reflex skill, because it is configured as a reflex.
2. **The reflex heard goes in the skills panel too.** Its status lines are words that go with the reflexes, which FS-16 keeps out of the playing field. The heard skill is lit in `theme.accent` so that it reads as the skill just used.
3. **The marks stay with the protagonist.** `[barge-in]`, `[cancelled]` and `[aside]` are things that happen to the character, not entries in its skills list.
4. **How a skill is disabled.** It is disabled through `FaceContext.disable_skill` or an experience's `disabled_skills`, and it lasts no longer than the session or experience that set it. No configuration key is added, because the face holds no configuration of its own (FS-14).
5. **Asks-first is a ` ?` suffix**, so that each entry fits on one row at 20 columns.
6. **The panel's width** is a quarter of the detail panel, from 20 to 28 columns. That fits the longest default phrase, `check progress ?`, at the 72-column minimum.

## 5. Out of scope

- Any agent or application that actually disables a skill. None does yet; this plan builds the seam and the display.
- Editing reflexes or keywords. That stays on the Reflexes and Word lists screens.
- Changes to the tree's layout, the protagonist's walk, the ticker, the summary or the character panel.
- New reflexes or actions.

## Settled without asking

- **Derived (FS-16).** The panel is called **Skills** and is a separate panel from FS-2's character panel, as the spec's Settled section resolves.
- **Derived (FS-16).** The skills panel stays on screen while an agent's running view replaces the map.
- **Derived (FS-14).** The skills model, the disabled set and the enforcement live in `face.py`, `reflex_actions.py` and `router.py`, which do no drawing, and are tested there.
- **Derived (AG-14).** The Cancel skill's label comes from the `[words]` global action keywords the tree already reads.
- **Default.** A disabled skill does not act. A list that showed a skill as off while it still worked would not show "honestly when one is off", as FS-16's reason asks.
- **Default.** The disabled set is cleared at the end of each session, so a skill can never stay off after the agent that turned it off has ended.

## Changes needed elsewhere

- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-19 places the configured reflexes and the reflex heard at the map's foot and at the foot of an agent's view. It should say they are shown in the face's skills panel (FS-16), with a disabled reflex shown as disabled.
- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** Where AG-14 or AG-3 has the global action keywords standing in the map panel's edge, it should say they are the Cancel skill in the skills panel.
- **AGENTS.md.** The face's detail panel gains the skills panel on its left, holding the reflexes and Cancel. It stays while an agent runs and shows a disabled skill as disabled.
- **CHANGELOG.md.** Under Unreleased, record the skills panel, the move of the reflexes, the reflex heard and the cancel keyword out of the playing field, and that a disabled skill does not act.

## Open Questions

None.
