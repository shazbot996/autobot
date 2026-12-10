---
run: schiele/0364
at: 2026-12-10T18:02:58.296Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: cd09287145ce
template-sha: f7093a112dd1
commit: ee3f5ec+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
  - docs/plans/active/the-kitchen-pages-PLAN.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - src/autobot/daemon/sessions.py
  - src/autobot/daemon/web.py
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - tests/daemon/test_daemon_kitchen_pages.py
  - docs/context/CONVENTIONS.md
  - src/autobot/agents/kitchen.py
  - docs/specs/active/autobot-the-face-SPEC.md
  - src/autobot/tui/face.py
outcome: success
usage:
  input: 2328972
  output: 47627
  peak: 196650
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 61
  sandbox: true
  changed:
    - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
    - docs/plans/active/the-kitchen-face-PLAN.md
    - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
---

That `config/autobot.toml` change is yours from approving the tablet on the Deck screen, not mine; I left it alone. Everything I wrote passes the conformance check (the one warning, a missing "Numbered steps" heading, is shared by every plan in the repository) and the two test modules that read the spec, the design record and the pages still pass (35 passed).

## What I did

**1. Revised the kitchen pages spec** (`the-kitchen-pages-...-SPEC.md`), with a dated revision line under the summary:

- **KW-24 replaced.** It said "the pages add no speech path", which was a habit guard of ours, never the constraints' rule. It now says: the display hears and speaks through the deck's audio path exactly as built (DK-13 to DK-21: Chrome capture, the shared worklet, the `/ws` socket, WebAudio playback, the listener hearing it on the NUC); the display uses the same session client script the deck uses and `kitchen.js` opens no socket or mic of its own; the planner stays silent (a phone's voice face is the deck); the browser recognises and synthesises nothing.
- **Amended in place and marked:** KW-9 and KW-5 (`journal/newest` gains `mine`, still no MAC), KW-17 (the bar's last cell is the autobot cell), KW-18 (no toast for the tablet's own writes), KW-19 (the shown step's timer may be started by voice; timers stay in the page), KW-25 (face tests).
- **New KW-26 to KW-33:** one session per tablet with takeover; the autobot cell (eyes from the face's reaction data, Mother's circle, state word, mouth line, microphone mark, tap-to-wake); the heard line; the response sheet (DK-30 content in the kitchen's look, falls after 20 s); hands-free recipe mode (`view` upstream, five display forms on the offline keyword door, `display` downstream with `step` and `timer`); kiosk mic memory and sound unlock; what the voice never does; the look is the record's.
- Updated "Not in this spec", "Settled without asking", "Changes needed elsewhere" (design record, skill spec KA-10/KA-19, deck spec DK-15, the ADR, the `CN-1`/`CN-2` wording that is yours to make, SCHEMA, GLOSSARY, ARCH, AGENTS, config examples), and three Open Questions, the double-hearing one first with a recommendation.

**2. Lightly revised the design record**, because the spec may not name a look: added the autobot cell, mark, mouth line, microphone mark, heard line and response sheet as components, the bar's fifth cell, Mother as a herb-ink circle, and the motion/reduced-motion and accessibility rules. No new token: autobot in the kitchen is ink on cream.

**3. Wrote the plan**, eight steps: extract the session client out of `deck.js` first (so the deck does not change for you while it moves), the display's session on the daemon, the autobot cell and heard line, the sheet, hands-free recipe mode (a `Seams.kitchen_display` seam, the agent's forms, the page's `view`/`display`), the toast rule and reconnections, the test sweep, and your check on the tablet as the last "Done when". Ten choices, out of scope, and the cross-spec changes are listed.

One thing to say plainly: step 5 builds the display forms under KW-30 before KA-10 in the skill spec is amended; the plan and spec both list that amendment as owed.

## Files changed

- `docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md` — KW-24 replaced, KW-5/9/17/18/19/25 amended, KW-26 to KW-33 added, with the sections below updated.
- `docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md` — components, bar layout, motion and accessibility rules for the kitchen face; no new token.
- `docs/plans/active/the-kitchen-face-PLAN.md` — new: the eight-step build plan for the kitchen face.
