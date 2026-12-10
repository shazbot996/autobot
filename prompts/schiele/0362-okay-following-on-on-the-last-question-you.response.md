---
run: schiele/0362
at: 2026-12-10T17:44:06.317Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: 1cd49a479a34
template-sha: 44af0dfef32e
commit: 70e6bb3
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-the-face-SPEC.md
  - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
  - docs/decisions/0006-full-screen-tui-and-training-on-the-owners-voice-ADR.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - docs/context/BRIEF.md
  - src/autobot/deck/static/kitchen/index.html
  - src/autobot/deck/static/kitchen/kitchen.js
  - docs/context/ARCH.md
  - src/autobot/daemon/device_audio.py
  - src/autobot/daemon/relay.py
  - src/autobot/daemon/sessions.py
  - src/autobot/deck/static/deck.js
  - src/autobot/deck/static/capture-worklet.js
  - src/autobot/listener/sources.py
  - docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
  - CHANGELOG.md
outcome: success
usage:
  input: 740011
  output: 12315
  peak: 191834
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 31
  sandbox: false
---

Reading done; I have the whole picture now, from the constraints down to `kitchen.js`. Here is the thinking and the recommendation.

## First, the correction: it was never the constraints that said no

`CN-1` and `CN-2` forbid *cloud* speech. They say nothing against a microphone on a tablet in your own house. The "display may not listen" rule is KW-24 in the kitchen pages spec, and its reason is a habit guard ("a page with a `getUserMedia` call … is where a habit would break them"), plus KA-19's "text only". Both are spec rules of ours, not constraints, and both are revisable.

Better still: the thing you want is **already built, for the deck.** The deck spec (DK-13 to DK-21, DK-36) does exactly this and is the model for the display:

- The browser captures with `getUserMedia` (echo cancellation, noise suppression, AGC on), `capture-worklet.js` resamples to the listener's 16 kHz/80 ms frames, and `deck.js` sends each frame as a binary WebSocket message.
- `src/autobot/daemon/relay.py` (`SourceLink`) forwards the frames untouched to `run/listener.sources.sock`; `src/autobot/listener/sources.py` (`RemoteSource`) gives the device its own VAD, wake detector, reflex listener and session capture **on the NUC**. The browser recognises nothing; the Web Speech API is forbidden (DK-36).
- `src/autobot/daemon/device_audio.py` (`DeviceAudio`) streams autobot's and Mother's rendered speech back as PCM to be played by WebAudio in the same tab, so Chrome's canceller has the reference. DK-13's reasoning is the key point for your tablet: *Chrome's canceller runs on the device that plays the sound, with the delay known, which is the one arrangement the NUC cannot have.* That is why `make echo-check` keeps failing in the room and why the tablet is likely to do *better*, not worse.
- `src/autobot/daemon/sessions.py` keys one `Session` per device MAC, and that same `Session` already has `kitchen_say()`: the planner's `plan`/`ask` turns already run in it. So the tablet's voice session and its kitchen page session would be **the same object** with no new plumbing. Its writes are already tagged `voice`, `person` = the tablet's `[[devices]]` person, `device` = its MAC (KA-13, `Session.asker()`).

So the gap is not the audio path. It is: (1) the kitchen page doesn't open the WebSocket, (2) two spec rules forbid it, and (3) nobody has designed what a *parchment* page looks like when it listens and speaks.

## What the voice-interactive display should be

Working name: **the kitchen face**. Principles I'd hold to:

**1. It stays parchment. The console stops at the kitchen's door.** The design record is explicit: no bezels, no CRT, no scanlines, no tier colours beyond Mother's one dot. autobot's presence on the display is therefore *quiet*: ink hairlines on cream, not a game console. Concretely:

- **The autobot mark.** A small pair of eyes drawn in `--k-ink` hairlines, playing the same `REACTIONS` data (FS-7; the block `deck.js` copies from `face_reactions.py` and a test holds it to). Mother's concentric circle (MO-25) in `--k-herb-ink` when she's on, with a `--k-mother` dot. It lives in the bottom bar, in a fifth cell, or at the top right of Home. Tapping it is tap-to-wake (DK-14's `tap`), which matters in a kitchen with a range hood running.
- **The state word, in sentence case** beside the mark: *Listening*, *Composing (3)* (TT-2 already publishes `composing` in `state`), *Thinking*, *Speaking*. A thin `--k-herb` line as the mouth meter while speaking, flat otherwise. Colour never the only signal: the word is always there.
- **The heard line.** One line of `--k-ink-soft` small type above the bottom bar: what the tablet heard (`turn`) and the one-line spoken summary (`summary`). Ephemeral, as FS-3 and DK-26 insist. This replaces, for the tablet itself, the voice-write toast of KW-18: you shouldn't get a toast for what you just said to the thing you're standing in front of. Keep the toast only for writes from *other* sources (the room, a phone).

**2. The display is already the kitchen's projection.** When a spoken turn writes a slot or a pantry level, the `version` event redraws Home; nothing new is needed for the kitchen agent's effects. What's new is the answer to anything *else* said to it ("autobot, what's the weather", a chat with Mother, "what are we low on"): a **sheet** rising from the bottom edge (the design's one *over the paper* elevation) holding the response's `content` (DK-30 `text`/`table`) in the display's type scale, with the week `table` of KA-16 drawn as the design's table component. It falls after ~20 s (the face's rule for a finished agent view) or on tap. That's the kitchen reading of the deck's Projected Main Viewport, without the overhead-projector look.

**3. Hands-free recipe mode is the point of the whole thing.** Wet hands, eyes far away. The display should take: "autobot, next step", "back", "start the timer", "how much garlic", "read the step". The first four are small additions to the `kitchen` keyword door (`src/autobot/agents/kitchen.py`, KA-10): `model = "none"`, offline, under a second, exactly where a kitchen command belongs. The one piece of new mechanism: the daemon must be able to tell *that device's page* to turn the step or start the page's own timer. A `display` event on the existing WebSocket (`{"event":"display","action":"next_step"}`) handled by `kitchen.js` is still "drawing what the daemon said" (KW-7, KW-25). KW-19 deliberately kept timers in the page and deferred voice timers; this keeps that choice and still gives you "start the timer" for the *current step's* timer, which is the one you actually want at the stove.

**4. Mic policy for a kiosk.** DK-14's "off at first, tap to turn on" was written for phones in pockets. For a docked tablet: the mic state persists in `localStorage` and re-arms on load. Chrome keeps the `getUserMedia` grant per origin; what needs a gesture after a reload is unlocking audio *playback* (autoplay policy). Fully Kiosk Browser can waive both, which is one more reason it's the right kiosk app (KW-23 already names it). Keep the microphone meter (DK-24's lamp) as a small mark so a dead mic is visible.

**5. Nothing changes about who speaks.** Reflexes, barge-in, `cancel`, `stop talking`, composing mode all work per source today (DK-18, DK-20). The thumbs prompt stays a tap (KW-21, "never spoken") and KA-13's confirmation lines are the spoken receipt.

**6. One thing to think about: double hearing.** Every source is its own session (DK-9). If the NUC's microphone and the tablet can both hear you in the kitchen, one "autobot, we're out of eggs" becomes two wakes and possibly two writes. If the NUC is in another room this is a non-issue; if it's in the kitchen, the fix is a policy (a source can be marked as the room's "ears" and the room's wake suppressed) and belongs in the spec revision.

## What to do: my recommendation

**Step 0, before writing anything: try the tablet on the deck today.** Approve the Pixel Tablet on the Deck screen, install the house CA, open `https://branch.local:8443/`, flip the mic switch, say the wake word from across the kitchen, then let autobot speak and say "autobot, stop talking" over it. The calculator's AEC/HOLD/RTT indicators (DK-26, DK-41) tell you whether the tablet's canceller and its docked speaker are good enough. This is zero code and it's the question everything else depends on.

**Step 1: write the decisions that are already owed.** `docs/decisions/` stops at 0006, yet the deck spec, the inference server, and Mother's voice each list an ADR as "Changes needed elsewhere" that was never written (the deck's "supersedes ADR 0006's no web interface", 0007 "Home models beside Gemini", 0008 "Mother's voice"). The kitchen face is a decision that *depends* on the deck ADR. One run to write that backlog, then a new ADR: "The kitchen display is a voice face: the deck's audio path, in the kitchen's design."

**Step 2: amend the constraints' wording, as the deck spec asked.** `CN-1`/`CN-2` should say in words that a device's microphone audio may cross the house LAN to the NUC inside TLS and that rendered speech may cross back. The deck already does it; a constraint that has to be interpreted isn't one a build can be checked against. That's your amendment to make.

**Step 3: revise the kitchen pages spec** (and lightly the skill spec and design record):
- Replace KW-24 with: the display hears and speaks as a device of the deck does (DK-13 to DK-21, DK-36); the browser captures, plays and draws; no Web Speech API, no cloud. The planner on a phone can stay silent, or share it; I'd give both faces the same client and let the planner default to mic off.
- Add KW-26 onward for the kitchen face: the autobot mark and state word, the heard line, the response sheet, hands-free recipe forms and the `display` event, kiosk mic persistence, tap-to-wake, the toast rule change, the double-hearing policy.
- KA-10 gains the display forms; KA-19 becomes "no audio path of its own: the kitchen hears and speaks through the daemon".
- The design record gains the components (the mark, state word, heard line, sheet-as-response, mouth line) and a motion note: the eyes and the mouth are the one thing that moves on its own, and `prefers-reduced-motion` stills them.

**Step 4: build from a plan, in this order:**
1. Extract the audio client out of `deck.js` (socket, worklet wiring, playback scheduler, `played`, `stop`, mic switch) into a shared script the daemon serves to both pages. `capture-worklet.js` is already shared, and its arithmetic is held to `autobot/deck/frames.py` by tests. `kitchen.js` then keeps only drawing, and the KW-25 review test stays honest.
2. `web.py` serves `/kitchen/display` with `data-sample-rate`/`data-frame-samples` and lets its page attach to the device's `Session` via `/ws`. Because `Session` is keyed by MAC, `plan`/`ask` and voice share one session for free; the DK-9 takeover rule means opening the display page takes the session from any deck tab on the tablet, which is right for a kiosk.
3. `kitchen.js` draws the session events (`state`, `wake`, `turn`, `summary`, `speech`/`speech-end`/`stop`, `projection`, `tier`) in `--k-` tokens.
4. Kitchen agent display forms + the `display` event.
5. Tests: `DeckApp.handle` with the fake gate and a fake page, as `tests/daemon/` already does; no browser, no port.

**Step 5: judge it in use for a few weeks**, then revisit the two things deliberately deferred: daemon-owned timers settable by voice from anywhere (KW-19's reasoning still holds until the display has been lived with), and whether the room's microphone should defer to the tablet's.

The short version: you don't need a new audio architecture, you need to let the parchment page open the door the console already walked through, and design how autobot looks when he's standing quietly in a kitchen rather than on a game console.
