# Build the configuration board plan: what was done

Written outside cr2, in Claude Code, by the model claude-fable-5-2, on 2026-11-30.

All seven steps of `docs/plans/active/the-configuration-board-PLAN.md` are built and stamped `completed`. Three background agents did parts of it: one made the document changes of step 7, and two adapted `tests/tui/test_tui_app.py` and `tests/tui/test_tui_themes.py`. The model, the board, the Inference server screen and the other tests were written in the main session.

## The checks

- `make lint` and `make typecheck` pass.
- `make test`: 2930 pass and 4 fail. The same four failed before the run and are not the plan's: three read the owner's settings in the committed `config/autobot.toml`, and `tests/server/test_client.py::test_ping_prints_up_and_the_contract_version`.
- `node .agents/skills/cr2-conformance/scripts/check.mjs` passes, with warnings about section headings only.
- The real application was opened in a pseudo-terminal at 80 by 24: the board drew its five panels and the state cell, and the Inference server and Reflexes and timing screens opened from it. The face was not opened.

## What differs from the plan

- **The help box scrolls.** `App.message` in `src/autobot/tui/app.py` scrolls when its lines do not fit. At 72 by 22 the board's F1 has 28 lines and the box shows 14; without scrolling the state cell's full texts, which CM-3 says F1 shows, were cut off. The file is not in the plan's list.
- **The selected panel's frame is bold as well as in the heading role.** In the light palette the heading and panel roles share an ink, so the heading role alone did not show which panel is selected.
- **The purpose line uses the gutter at its right.** "Hearing and speaking" is twenty characters and a panel's inside is nineteen at 72 columns.
- **The state cell shortens two lines where they do not fit**: the dataset line becomes `Data 1+ 1- 0m` and the training line `No session complete` or `A session is complete`. F1 has the full sentences.
- **A scripted key may be several keys.** `tui_fakes.Key` gained a tuple form, so `open_entry(label)` is one element of a key script and the tests' digit constants could be replaced without rewriting every script.
- **The header needs 27 rows**, as the plan's text says: five for the header, a blank row, the grid's fifteen, and one to spare.
- `tests/tui/test_tui_session.py` and `tests/tui/test_tui_monitor.py` were changed too; they opened their screens with a main-menu digit.

## Left for the owner

- `AGENTS.md` lists five listener states; the code has a sixth, *daemon down*.
- `docs/context/ARCH.md` "Settled without asking" still says the menu has Face as an item and that `src/autobot/agents/` does not exist.
- Earlier Unreleased lines of `CHANGELOG.md` still describe the menu's thirteenth and fourteenth entries; they were left as history.
