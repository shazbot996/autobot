---
run: schiele/0280
at: 2026-11-30T01:30:17.879Z
mode: create
agent: plan
model: claude:claude-opus-5-5
target: docs/plans/active/the-configuration-board-PLAN.md
template: plan
prompt-sha: 85c2089050f7
template-sha: dff9cf5cab05
commit: eeac3b1+
attachments: []
read:
  - docs/specs/active/autobot-configuration-board-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - src/autobot/tui/menu.py
  - src/autobot/tui/screens/main.py
  - tests/tui/test_tui_main.py
  - tests/tui/test_tui_menu.py
  - src/autobot/tui/app.py
  - src/autobot/tui/screens/reflexes.py
  - tests/tui/tui_fakes.py
  - src/autobot/tui/ui.py
  - tests/tui/test_tui_reflexes_screen.py
  - tests/tui/test_tui_gcp_screen.py
  - tests/tui/test_tui_app.py
  - tests/tui/test_tui_agent_editor.py
  - tests/tui/test_tui_deck_screen.py
  - tests/tui/test_tui_routing_screen.py
  - tests/tui/test_tui_agent_words.py
  - src/autobot/tui/server_state.py
  - src/autobot/tui/state.py
  - docs/specs/active/autobot-inference-server-console-SPEC.md
outcome: success
usage:
  input: 645486
  output: 15831
  peak: 93349
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/autobot-configuration-board-SPEC.md
type: plan
title: The configuration board
authority: prescriptive
status: active
describes:
  - src/autobot/tui/board.py
  - src/autobot/tui/screens/main.py
  - src/autobot/tui/screens/server.py
  - src/autobot/tui/ui.py
  - tests/tui/test_tui_board.py
  - tests/tui/test_tui_main.py
  - tests/tui/tui_fakes.py
  - tests/tui/test_tui_app.py
  - tests/tui/test_tui_agent_editor.py
  - tests/tui/test_tui_routing_screen.py
  - tests/tui/test_tui_agent_words.py
  - tests/tui/test_tui_gcp_screen.py
  - tests/tui/test_tui_deck_screen.py
  - docs/specs/active/autobot-configuration-board-SPEC.md
  - docs/specs/active/autobot-wake-word-training-studio-SPEC.md
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - docs/specs/active/autobot-google-cloud-configuration-screen-SPEC.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - AGENTS.md
  - docs/context/ARCH.md
  - docs/context/GLOSSARY.md
  - CHANGELOG.md
provenance:
  - run: schiele/0279
    at: 2026-11-30T01:30:17.879Z
    mode: create
---

# The Configuration Board — Implementation Plan

Implements the autobot — The Configuration Board spec (`docs/specs/active/autobot-configuration-board-SPEC.md`).

This plan builds on what is there now. `MainMenu` in `src/autobot/tui/screens/main.py` is a `MenuView` holding one column of fifteen `MenuItem`s, Quit included. The banner sits beside the column, and a state panel sits under it. The `Reflexes and timing` screen (`screens/reflexes.py`, `ReflexesScreen`) is built and tested but is not on the menu. No Inference server screen exists. The work goes in this order: the model with no drawing, then the board's contents, then its drawing, its keys, the next-step marker, the tests that walked the old column, and last the documents the spec asks to be cleaned up.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| CM-1 Main menu is the configuration board | Frame titled "Main Menu". `TAGLINE` reads "wake-word training studio". The studio's five screens lead a single column. | Frame titled "Configuration", tagline "configuration", studio screens become the Wake word panel (steps 2, 3) |
| CM-2 Five panels in setup order | One column of fifteen entries in no grouping. Reflexes and timing is missing. No Inference server screen exists. | Five `Panel`s with titles, purpose lines and the entries in the spec's order. "Reflexes, timing" added. New Inference server screen (step 2) |
| CM-3 Grid of two rows of three, state cell | Menu column beside the banner, with the state panel below. Server line is under the config facts. | Grid of five panels plus a state cell. The banner and facts are drawn only when there are rows to spare. F1 shows what was cut (step 3) |
| CM-4 Four arrows in two dimensions | Up and Down wrap. Home and End are there. Digits open entries 1 to 10. `j` and `k` work. Left and Right do nothing. | Grid movement with no wrap. `h`, `j`, `k` and `l`. Digits 1 to 5 select a panel and do not open it. Key bar shows four arrows as "Move" (steps 1, 4) |
| CM-5 Framed panels, highlighted current panel | Unframed list. The hint is in the message bar. | Each panel framed with its number and title set into the frame and a dim purpose line. The selected panel is drawn in the highlight role. The hint stays (step 3) |
| CM-6 Next-step marker, opening selection | Opens on entry 1. Nothing is marked. | `next_step` decides the marker. The board opens on the marked entry, or on Recording session, and keeps its place when a screen closes (steps 1, 5) |
| CM-7 Short state words | Candidate is relabelled "Candidate (ready)" | Fixed labels. *ready* on Candidate and *down* on Service, right-aligned in the state's colour (steps 1, 3) |
| CM-8 Every screen on the board, at most five per panel, no scroll, no Quit | Quit is an entry. Reflexes and timing cannot be reached. Some entries have no number. | Quit entry removed. Every configuration screen is in exactly one panel. A test checks at most five entries per panel and that the board fits 72×22 without scrolling (steps 1, 2, 3) |
| CM-9 Board logic does no drawing | `Menu` model in `menu.py`, tested in `test_tui_menu.py` | New no-drawing module `src/autobot/tui/board.py` beside `menu.py`, tested in `tests/tui/test_tui_board.py`. `Menu` is unchanged (step 1) |
| CM-10 Only the main menu changes | Other screens are `MenuView`s with their own keys. Esc pops back to the menu (`App.dispatch`). The top status line is drawn by `App.draw`. | Implemented (no change). `MenuView`, `Menu` and `App.draw`'s top line are not touched |

## 1. The board model

**Files:** new `src/autobot/tui/board.py`, new `tests/tui/test_tui_board.py`.

- Add `Panel(number, title, purpose, items: list[MenuItem])` and `Board(panels, grid)`. `grid` is the two-row, three-cell layout: `((1, 2, 3), (4, 5, None))`, where `None` is the state cell. A `Board` raises `ValueError` if a panel holds more than five entries (CM-8).
- `Board` holds one selection as `(panel, row)` and has these operations:
  - `up()` and `down()` move within a panel and cross to the panel above or below at its ends (CM-4).
  - `left()` and `right()` move to the same row of the panel beside, clamped to that panel's last entry.
  - All four stay put at a grid edge or next to the state cell, and never wrap.
  - `home()` and `end()` move to the first and last entry of the selected panel.
  - `select_panel(n)` moves to the first entry of panel `n` and does not run anything.
  - `select_label(label)` selects an entry by its label.
  - `current` gives the selected item, and `activate()` runs its action.
  - `replace(panels)` swaps in fresh items and keeps the `(panel, row)` position.
- `next_step(nuc_hostname, state, sessions_complete) -> str | None` returns the label of the marked entry, using CM-6's precedence list.
- `state_word(label, state) -> tuple[str, str] | None` returns the word and the `Theme` role: `("ready", "ok")` for Candidate in *candidate ready*, `("down", "error")` for Service in *listener down*, and `None` otherwise (CM-7).
- The tests cover:
  - every CM-4 case: Down from Service to Agent editor, Up from Agent editor to Service, Right from Train the model to the same row of Agents' neighbour, Right from Dataset staying put, Down from Dataset staying put (state cell below), Right from Connections staying put, Left at column 1 staying put, and clamping to a shorter panel;
  - Home and End;
  - digits selecting without running;
  - each line of CM-6's list;
  - both state words.

**Done when:** `make test`, `make lint` and `make typecheck` pass with `tests/tui/test_tui_board.py`, whose tests open no terminal.

## 2. The board's contents and the two missing screens

**Files:** `src/autobot/tui/screens/main.py`, new `src/autobot/tui/screens/server.py`.

- `MainMenu` stops being a `MenuView`. It becomes a `View` that owns a `Board`, and its `panels()` builds the five CM-2 panels from the `MenuItem`s that are there today, keeping their actions and hints.
- The labels are fixed: Candidate is always "Candidate". The *ready* state that used to change the label now chooses between the two hints the entry already has.
- Add "Reflexes, timing" to the Agents panel, opening `ReflexesScreen`, with the hint "The confirmation window, the command wait, and the reflexes".
- Add "Inference server" to the Connections panel. It opens the new `ServerScreen` in `screens/server.py`, with the hint "What Mother is and where Mother lives". `ServerScreen` shows, read-only:
  - the watcher's line, `server_state.describe(app.server)`;
  - the address the `[server]` table of the configuration names.

  It has no keys of its own beyond Esc. It is a placeholder until the GPU inference server spec says what the screen shows (see Open Questions).
- Remove the Quit entry.
- Set the title to "Configuration" and `TAGLINE` to "configuration".

**Done when:** a harness test finds every one of the sixteen labels of CM-2's table in exactly one panel, and finds no "Quit" entry. Opening "Reflexes, timing" from the board shows "═ Reflexes and timing ", and opening "Inference server" shows its screen's title. Esc from each returns to "═ Configuration ".

## 3. Drawing the grid

**Files:** `src/autobot/tui/screens/main.py`, `src/autobot/tui/ui.py`.

- Split the inside of the frame into three columns, with any remainder going to the last column (23, 23 and 24 at 72 wide). Make each grid row as tall as its tallest panel: 3 rows plus its entries, so 8 for the first row and 7 for the second. That is 15 of the 17 rows at 72×22.
- Draw each panel with `Canvas.panel`:
  - Set the number and title into the frame ("1 This NUC").
  - Put the purpose line on the first inside row in `theme.dim`.
  - Put one entry per row below it. The selected entry's row is drawn in `theme.selected`.
  - Draw a state word, if the entry has one, right-aligned in its role.
  - Draw the panel holding the selection with `attr` and `title_attr` set to `theme.heading` (CM-5).
- Draw the state cell as an unselectable panel titled "State". Its rows are:
  1. the badge, as `BADGE_ROLES` draws it;
  2. the state's sentence, folded into the rows left;
  3. the dataset line;
  4. the training line;
  5. the line `server_summary(app.server)` gives, in `SERVER_LINE_ROLES`.

  Each row is cut with `fit`. Keep the full texts on the view for F1.
- When the inside has 5 rows to spare above the grid (a terminal of at least 27 rows), draw a 5-row header: the banner box on the left and the five config facts (NUC, Audio, Phrase, Theme, Config) on the right. Otherwise leave the header out (CM-3).
- Add a `Glyphs.arrows` field (unicode "←↑↓→", ascii "Arrows") for the key bar.

**Done when:**
- A harness test at 72×22 draws all five panel titles, all sixteen entries and the state badge. No row is longer than 72 and no frame has "~" in place of a whole label.
- At 72×22 and 80×24 the header is absent, and at 120×40 it is present with the block letters and "NUC".
- With the colour theme, the selected panel's frame cells carry `theme.heading` and the other panels' frames carry `theme.panel`.

## 4. The board's keys and help

**Files:** `src/autobot/tui/screens/main.py`.

- `MainMenu.key` handles the following and returns `False` for everything else, so that Tab, `T`, F1, F10, `q` and Esc keep their `App.dispatch` behaviour:
  - Up, Down, Left and Right, and `k`, `j`, `h` and `l`, call the matching `Board` moves;
  - Home and End;
  - Enter calls `activate()`;
  - `1` to `5` call `select_panel`.
- Set `menu_keys = False`, so the old "1 to 9, 0 choose an entry" lines are not shown. Make `help_lines` a property that lists, each line at most 60 characters:
  - the board's keys;
  - what the left-gutter marker means;
  - the config facts;
  - the state cell's full texts, folded with `wrap`.
- The key bar is F1 Help, then `glyphs.arrows` Move, Enter Open, Tab Face and F10 Quit.
- `App.switch_mode` keeps recognising the board by `isinstance(view, MainMenu)`.

**Done when:**
- Harness tests show that Right then Enter from Host opens "═ Audio ". `5` followed by no Enter still shows "═ Configuration ", with Deck highlighted. Then Enter opens "═ Deck ".
- `l` and `h` move like Right and Left.
- F1 lists "Up, Down, Left, Right", the config file path and the full server line.
- `q` and Esc quit, and Tab opens the face.

## 5. The next-step marker and where the board opens

**Files:** `src/autobot/tui/screens/main.py`.

- On every draw, take `next_step(...)` from `config.host.nuc_hostname`, `app.state()` and `self.complete`. Draw `glyphs.bullet` in `theme.ok`, in the gutter column between the frame and the label of the marked entry.
- On `enter`, select the marked entry, or Recording session when nothing is marked. Until the first key is pressed, the selection follows the marker on each tick, because the listener's state arrives a poll after the board opens. After a key, the selection is the owner's alone.
- The board's `View` instance stays on the stack while a screen is open, so closing that screen returns to the entry it was opened from.

**Done when:** harness tests show each of these:
- an empty `nuc_hostname` opens with Host selected and marked;
- the fake runner's "not running" with an installed model marks Service, which also shows *down*;
- a fresh checkout opens on Recording session;
- a candidate file marks Candidate, which also shows *ready*;
- Esc from Dataset leaves Dataset selected.

## 6. The tests that walked the old column

**Files:** `tests/tui/tui_fakes.py`, `tests/tui/test_tui_app.py`, `tests/tui/test_tui_main.py`, `tests/tui/test_tui_agent_editor.py`, `tests/tui/test_tui_routing_screen.py`, `tests/tui/test_tui_agent_words.py`, `tests/tui/test_tui_gcp_screen.py`, `tests/tui/test_tui_deck_screen.py`, and any other test under `tests/tui/` that opens a screen with main-menu digits or with Up-wraps-to-Quit.

- Add `open_entry(label) -> list[Key]` to `tui_fakes`. It returns the panel's digit, the Downs to the entry, and Enter, taken from the same panel table `main.py` uses, so that tests do not count positions by hand.
- In `test_tui_app.py`:
  - Replace the `SESSION` … `HOST` digit constants with `open_entry`.
  - Replace `test_the_menu_moves_with_the_arrows_and_quit_is_an_entry` and `test_zero_chooses_the_tenth_entry` with tests of the board.
  - Change the assertions on "Main Menu" and "► 1  Recording session" to "Configuration" and the board's drawing.
- In the other files, replace each `OPEN = [UP, …, ENTER]` with `open_entry(...)`.
- In `test_tui_main.py`, change the server-line assertions to the state cell's cut line, and assert the full line through F1.

**Done when:** `make test`, `make lint` and `make typecheck` all pass. No test under `tests/tui/` still presses a digit expecting an entry to open, or names a "Quit" entry.

## 7. Clean up the documents the board overrides

**Files:** `docs/specs/active/autobot-configuration-board-SPEC.md`, `docs/specs/active/autobot-wake-word-training-studio-SPEC.md`, `docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md`, `docs/specs/active/autobot-google-cloud-configuration-screen-SPEC.md`, `docs/specs/active/autobot-edge-control-plane-SPEC.md`, `docs/plans/active/edge-control-plane-PLAN.md`, `docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md`, `docs/specs/active/autobot-gpu-inference-server-SPEC.md`, `AGENTS.md`, `docs/context/ARCH.md`, `docs/context/GLOSSARY.md`, `CHANGELOG.md`.

- Make each change the board spec lists under its "Changes needed elsewhere", once steps 1 to 6 pass. In the board spec itself, add `src/autobot/tui/board.py`, `src/autobot/tui/screens/server.py` and `tests/tui/test_tui_board.py` to its `describes`.
- Do not edit any ADR.

**Done when:**
- AG-8 names the board's panels.
- GC-1 places Google Cloud in Connections.
- AGENTS.md lists the screens as the five panels, including Reflexes and timing and the Inference server.
- GLOSSARY.md defines "configuration board", "panel", "state cell" and "next step marker".
- CHANGELOG.md's Unreleased section has the Changed, Added and Fixed lines.
- `node .agents/skills/cr2-conformance/scripts/check.mjs` passes.

## 8. Choices the spec leaves open

1. **The model is a new module, `board.py`, beside `menu.py`.** `Menu` and `test_tui_menu.py` stay as they are for the other screens (CM-9, CM-10).
2. **The selection is a highlighted row, with no pointer column.** At 72 wide a panel's inside is 19 columns, exactly CM-7's label-plus-word budget, which leaves no room for a pointer.
3. **The next-step marker sits in the gutter column between the frame and the label.** It uses `glyphs.bullet` in `theme.ok`, so it never competes with a state word. Service in *listener down* is both marked and shows *down*.
4. **"Highlight colour" is the theme's `heading` role.** `Theme` has no role named highlight, and `heading` is bold in mono and coloured in every palette.
5. **The header is 5 rows: the banner box with the facts beside it.** It is drawn only when the inside has those 5 rows spare beyond the grid's 15.
6. **The selection follows the marker until the first key.** The listener's state is not known when the board opens.
7. **The state cell is framed and titled "State"**, so that the sixth cell reads as part of the grid without being selectable.

## 9. Out of scope

- Anything the Inference server screen shows beyond the watcher's line and the configured address.
- Any change to the screens the board opens, to `MenuView`, or to the top status line (CM-10).
- A layout for a sixth panel (CM-8).
- Any change to the face or its Tab behaviour.

## Settled without asking

- **Derived (CM-10).** `MenuView`, `Menu` and the top status line are left untouched, and Esc from any opened screen returns to the board through the existing `App.dispatch`.
- **Derived (CM-8).** The board raises on a sixth entry rather than scrolling, and a test checks the 72×22 fit.
- **Default.** The board's model tests go in a new `tests/tui/test_tui_board.py`, because `test_tui_menu.py` tests the `Menu` that stays.
- **Default.** Tests open board entries through a `tui_fakes.open_entry` helper built from the same panel table, so that a future reshuffle changes one place.
- **Default.** The "Reflexes, timing" hint is taken from what `screens/reflexes.py` says the screen holds.

## Open Questions

- **Inference server screen content.** No spec says yet what the Inference server screen shows, and CM-2 leaves that to the GPU inference server spec. Recommended: build the minimal read-only screen of step 2 (the watcher's line and the `[server]` address) now, because CM-2 needs the entry to open a screen of its own and CM-8 forbids an entry that leads nowhere.
- **Marker in the *daemon down* state.** `State.DAEMON_DOWN` exists, but CM-6's list does not mention it, so as written nothing is marked and the board opens on Recording session. Recommended: no marker, as CM-6 reads, because marking Deck would add a rule the spec does not have. A later revision can add one.
