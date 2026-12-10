---
run: schiele/0360
at: 2026-12-10T17:41:08.510Z
mode: direct
agent: direct:ask
model: claude:claude-opus-5-5
target: null
template: direct/ask
prompt-sha: b14135f73aea
template-sha: 44af0dfef32e
commit: 88e3dee
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
outcome: success
usage:
  input: 167598
  output: 1898
  peak: 53805
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 6
  sandbox: false
---

That's by design: the kitchen display has no microphone or speech of its own. Voice goes in through the room, and the display only shows what the voice changed. This is in the specs; I didn't read through `kitchen.js` to check how it's built.

**1. The display is not allowed to listen or speak.** KW-24 in the kitchen pages spec (`docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md`) says the pages:

> "capture no audio, play nothing but KW-19's timer tones, run no speech recognition and no speech synthesis, and call no host but the NUC (`CN-1`, `CN-2`, DK-36). The kitchen's voice is the kitchen skill's (KA-19), through the listener and the deck."

The reason given is that a `getUserMedia` (microphone) call in a page "is where a habit would break" the speech constraints (`CN-1`, `CN-2`). The only sound the page makes is the timer alarm (KW-19). It's generated in the browser with WebAudio and repeats every 10 s until you tap it. Those timers live only in the page and voice can't see them. Voice timers are deferred ("Not in this spec": "Timers on the daemon or by voice: not built").

**2. Voice happens in the room, and the store sits in the middle.** The kitchen skill spec (`docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md`) gives voice two ways in. Both run in the daemon and both write to the same kitchen store the display reads:
- **The `kitchen` agent** (no model), reached by `dinner`, `pantry` or `kitchen` (KA-9 and KA-10, `src/autobot/agents/kitchen.py`). It handles "what's for dinner", "we're out of X", "we're low on X", "add X to the list", "we're eating out Tuesday" and "undo that".
- **Mother's ten kitchen tools** (KA-3, `src/autobot/agents/tools/kitchen.py`) for "plan my week" and other open-ended requests. They work only while `GAMEON1` answers (KA-2).

KA-19 adds: "Text only: no audio path is added." Spoken confirmations come out of the NUC through the usual voices (KA-13), not out of the tablet.

**3. The display shows what voice did.** The store publishes a version change after every write, whichever way it came in. The display is subscribed to `GET /kitchen/events` (KW-7), so it reloads and redraws without polling. If you say "autobot, we're eating out tonight", tonight's card on the tablet changes. For writes that came in by voice, Home also shows an 8-second toast such as "Sam: we're out of eggs" (KW-18). It builds this from the `version` event plus one fetch of `GET /kitchen/api/journal/newest` (KW-9), "because the house should see what autobot heard."

**So the flow is:** you speak to the NUC's mic → the listener → the `kitchen` agent or Mother in the daemon → the kitchen store → a version event → the tablet redraws and shows the toast.

**Two things to check if you're not seeing that:**
- **Is the daemon running?** Without it nothing updates. Both the pages and the voice agents depend on it, and it refuses to start off the NUC (KW-10).
- **Do the toasts appear?** They should after a spoken pantry or slot change. If they don't, the place to look is the voice-write toast (KW-18) or the event stream (KW-7) in `kitchen.js` / `src/autobot/daemon/kitchen_api.py`.

If you'd like the tablet itself to take voice (a mic button, say), that would mean amending KW-24 and KA-19. A page can only reach the mic through `getUserMedia`, which runs into `CN-1`.
