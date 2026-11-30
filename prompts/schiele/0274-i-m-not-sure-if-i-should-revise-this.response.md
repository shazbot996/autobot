---
run: schiele/0274
at: 2026-11-30T01:18:17.282Z
mode: direct
agent: direct:general
model: claude:claude-opus-5-5
target: null
template: direct/general
prompt-sha: d47cb49a7735
template-sha: f7093a112dd1
commit: 0072428+
attachments: []
read:
  - AGENTS.md
outcome: success
usage:
  input: 547979
  output: 18022
  peak: 63963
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
    - docs/specs/active/autobot-configuration-board-SPEC.md
---

I wrote a new spec for the main menu, the **configuration board**, and left the studio spec as it is. That's what I'd recommend. Only the spec file is new; no code changed and nothing was run.

## Why a new spec rather than revising the studio one

The studio spec still describes the studio correctly. What outgrew it is the main menu: it now holds 15 entries, and 9 of them were added by other specs (agents, Google Cloud, deck, edge control plane). Redesigning the menu inside the studio spec would mix two subjects. A small spec that covers only the menu's layout, grouping and keys keeps each screen with its own spec.

While reading the code I found a real gap. The **Reflexes and timing** screen (`screens/reflexes.py`) is built and tested, but nothing on the main menu opens it, so you can't reach it. The edge control plane plan said it would go "on the settings menu", but it never got there. The new spec fixes this by naming the panel every screen belongs to.

## What the spec says (CM-1 to CM-10)

- **Five panels, numbered in the order you'd set up a fresh NUC:**

  | | Panel | Entries |
  |---|---|---|
  | 1 | This NUC | Host, Service |
  | 2 | Sound | Audio, Wake phrase |
  | 3 | Wake word | Recording session → Train the model → Candidate → Live monitor → Dataset (in the order you use them) |
  | 4 | Agents | Agent editor, Agent routing, Word lists, Reflexes, timing |
  | 5 | Connections | Deck, Google Cloud |

- **Layout:** a grid of two rows of three cells. The sixth cell shows the listener's state, the dataset and the server. It fits the minimum 72×22 terminal. The big banner only appears when there's room for it.
- **Keys:**
  - Up and Down move within a panel and carry on into the panel below or above.
  - Left and Right move to the panel beside it, on the same row.
  - Movement stops at the edges rather than wrapping round.
  - The digits 1–5 jump to a panel without opening anything.
  - Tab still opens the face, T still changes the theme, and F10 or Esc still quits.
- **Hints:**
  - Each panel has a title and a one-line purpose.
  - The panel you're in is highlighted.
  - Each entry's description still shows in the message bar.
  - Candidate shows *ready* and Service shows *down* when those apply.
  - A **next** marker sits on your next step, for example Host if the NUC isn't named yet, or Train once a session is complete. The board opens on that entry.
- **The Quit entry goes**, since F10, q and Esc already quit.
- **Every screen opened from the menu must be in exactly one panel**, and a panel holds at most five entries.
- **Only the menu changes.** Every screen it opens works as it does now.

The spec ends with two open questions: whether the inference server should get its own screen under Connections, and what to do when a sixth panel is needed.

## The order to do it in

1. **Read the spec and change it now.** This is the cheap point to change the groupings, the panel names or the order. Answer or drop the two open questions.
2. **Write the plan** from the spec.
3. **Build it** from the plan.
4. **Bring the other documents into line.** Do this after the board works, as the project usually does. The spec's "Changes needed elsewhere" section lists each edit:
   - narrow the studio spec's `describes` from all of `src/autobot/tui/**` down to its own files, and add a revision note;
   - in the other specs, put each screen in its panel: Agents (agents spec, AG-8), Connections (Google Cloud spec, GC-1, and the deck spec), and "Reflexes, timing" (edge control plane spec);
   - update AGENTS.md's list of screens, ARCH.md, GLOSSARY.md and CHANGELOG.md.

   After this step, each spec's `describes` list points only at the code it governs.

## Prompts for steps 2–4

**Plan:**
> Write the plan for `docs/specs/active/autobot-configuration-board-SPEC.md` as `docs/plans/active/configuration-board-PLAN.md`. Each step names its files and has a "Done when". Put the grid model (panels, two-dimensional movement, the next marker, state words) in a module that does no drawing, with its own tests, before touching `screens/main.py`. Include the test changes in `tests/tui/test_tui_main.py` and `test_tui_menu.py` that the loss of numbered entries and the Quit entry causes. Leave the "Changes needed elsewhere" document edits for a final step.

**Build:**
> Build `docs/plans/active/configuration-board-PLAN.md`, steps 1 through the last code step. Run `make test`, `make lint` and `make typecheck`, and try the board in a pseudo-terminal at 72×22 and at a large size, with `AUTOBOT_VOICE_DIR` pointed at a scratch directory.

**Document sync:**
> Apply the "Changes needed elsewhere" list of `autobot-configuration-board-SPEC.md`. Change only the sentences it names, and add a revision note to each spec you touch. Do not edit any decision record.

Files changed:
- `docs/specs/active/autobot-configuration-board-SPEC.md` (new): the configuration board spec, rules CM-1 to CM-10, with what's settled, the follow-up edits for other documents, and two open questions. Something changed the file after I wrote it, probably cr2 adding its record of this run. I took it as current and didn't undo it.
