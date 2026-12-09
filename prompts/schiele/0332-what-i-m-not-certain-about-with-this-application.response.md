---
run: schiele/0332
at: 2026-12-09T16:35:43.868Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: 9a6c6a431491
template-sha: 44af0dfef32e
commit: 6e49b28+
attachments: []
read:
  - AGENTS.md
  - docs/context/ARCH.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - docs/specs/active/tools-and-skills-how-mother-reaches-services-from-the-nuc-SPEC.md
  - docs/plans/active/tools-and-skills-and-the-lists-skill-PLAN.md
  - src/autobot/daemon/kitchen_api.py
  - src/autobot/daemon/service.py
  - docs/plans/active/the-kitchen-pages-PLAN.md
  - src/autobot/daemon/projection.py
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - src/autobot/deck/static/kitchen/kitchen.js
  - config/autobot.toml
  - src/autobot/daemon/sessions.py
outcome: success
usage:
  input: 608281
  output: 8019
  peak: 161415
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 22
  sandbox: false
---

**Short version:** nothing is architecturally missing — the design already has the display as a stateful mirror of the store and the voice going through the daemon's sessions — but the one piece that connects voice to the kitchen data, **the kitchen skill, is specified and not built**. That's why Mother is deaf to the kitchen. The second gap is the one you've put your finger on: the display page was deliberately specified with **no session and no microphone**, so it can't be "the face" today. My recommendation is in three steps at the end; first, here's what actually exists so the steps make sense.

## How it's wired today

**Voice path (built).** Every session runs in the daemon (`src/autobot/daemon/service.py`, DK-3): the `room` session hears the NUC's microphone through the listener, and each approved device is a session keyed by MAC (`sessions.py`, DK-9). A device page (the deck, `src/autobot/deck/static/deck.js` + `capture-worklet.js`) opens `getUserMedia`, sends 80 ms PCM frames over the WebSocket, the daemon relays them to the listener on the NUC (`relay.py`), the listener detects the wake and transcribes, and the session routes the words through the router/cascade to an agent, speaking back over the same WebSocket (DK-13 to DK-15). Audio never leaves the house; CN-1/CN-2 are untouched.

**Data path (built).** The daemon holds the one `KitchenStore`, wrapped as `PublishingKitchenStore` (`kitchen_api.py`), so *any* write — by a page, a tool, or a keyword agent — publishes a `version` event. The display subscribes to `GET /kitchen/events` (server-sent events) and refetches what changed; a write with `source = "voice"` becomes the 8-second toast on Home (KW-18). So your intuition is exactly right: the display is a stateful view, and it updates itself when a voice session changes the store. That part works.

**The display is intentionally voice-free.** KW-24: "The pages add no speech path … capture no audio … The kitchen's voice is the kitchen skill's, through the listener and the deck." The tablet was meant to show; the deck or the room was meant to hear.

## Why Mother doesn't know what a spice list is

Three separate reasons, all visible in the code:

1. **The kitchen skill isn't built.** `docs/specs/active/the-kitchen-skill-...-SPEC.md` (KA-1 to KA-20) specifies the ten kitchen tools, the `kitchen` keyword agent (`dinner` / `pantry` / `kitchen` routes: "what's for dinner", "we're out of cumin", "how much cumin do we have"), Mother's prompt fragment and the "plan my week" workflow. None of it exists: `src/autobot/agents/` has no `kitchen.py`, `src/autobot/agents/tools/` has no `kitchen*.py`, `src/autobot/kitchen/` has no `planning.py`. `kitchen_api.py` literally carries `NOT_BUILT = "the kitchen skill is not built yet"` and answers `501` for alternatives. `POST /kitchen/api/plan` and `/ask` do start a Mother turn (`Sessions.kitchen_turns`), but Mother has no kitchen tools to act with. `config/autobot.toml` has no `kitchen` agent and no `dinner`/`pantry` routes. Nothing in the voice path can read or write the kitchen store except the shopping list.

2. **Named lists are switched off.** The lists skill *is* built (`lists_skill.py`, `lists_agent.py`, `tools/lists_tools.py`), but `[[skills]] name = "lists"` has `bucket = ""`, and by the plan's step 4 every list except `shopping` answers `error: no lists bucket is set; only the shopping list works`. That's because TK-9 puts non-shopping lists in Cloud Storage and takes effect only once the "owner's documents may live in Cloud Storage" ADR is written — it isn't (`docs/decisions/` stops at 0006). So "spice list" is refused by design, not misheard.

3. **Tools only reach Mother on the local model.** TK-13: `Core._ask` strips tools from any Gemini request. If GAMEON1 was away when you asked, Mother fell to Gemini with no tools at all and could only shrug. Also `[server] stt_enabled = false`, so commands are transcribed by `tiny.en` on the NUC — "spice" is an easy miss.

One more thing worth noticing: in the kitchen domain, spices aren't a *list* — they're **pantry items** with levels (KS-11, `observe_pantry`, `pantry_query`, "what are we low on"). The kitchen skill is the natural home for "do we have cumin", not the lists bucket.

## Recommendation

**Step 1 — Build the kitchen skill. Do this first.** Make a plan from `the-kitchen-skill-...-SPEC.md` (same way the tools-and-skills plan was made this session). The pages plan already left the seams for it: `TurnRunner`/`KitchenTurn` in `kitchen_api.py`, `Seams.kitchen_turn` for the tools to report `slot` events, the lazy import of `kitchen.planning`, a skipped end-to-end test. Landing it gives you, at once: "autobot, what's for dinner", "we're out of cumin", "we're eating out Thursday", "undo that" (no model needed, works with the server off), Mother's planning turn from the phone's **Make my week**, Swap's three alternatives, and the display's voice toast. This alone makes the kitchen functional, with the room or your phone's deck page as the microphone.

**Step 2 — Decide where ad-hoc lists live.** Two routes: write the ADR and set a bucket (lists in Cloud Storage, as TK-9 says), or amend TK-9 to keep lists local in the kitchen store, which the kitchen store spec's own open question ("Lists and extra items") already leaned toward. I'd pick local: a kitchen tablet shouldn't need Google to read a list, and agent state stays on the NUC per ADR 0002. Either way, treat spices as pantry, not a list.

**Step 3 — Make the display a face, in parchment.** This is the real new work and needs a spec revision, not just code: amend KW-17/KW-24 (and note DK-9's one-page-per-device) so that `/kitchen/display` on an approved tablet *also* opens a device session over the deck's WebSocket — mic switch, tap-to-wake, speech played by WebAudio in the same page (so Chrome's echo canceller works, DK-13) — and draws the session's `state`, the transcript line, Mother's spoken summary and her `text`/`table` content (KA-16's week table is the first) in the kitchen's design, not `deck.css`. Factor the deck's session client (`capture-worklet.js` and the WebSocket event handling in `deck.js`) into a shared module both pages load; `kitchen.js` keeps the rule that it only draws. Constraints are fine: audio goes to the NUC listener over the LAN exactly as the deck's does. Writes made by voice in that session are journaled `voice`; taps stay `display`. Then approve the tablet on the Deck screen (it isn't in `[[devices]]` yet — only your PC and phone are) and turn on `stt_enabled` once you're happy with CN-1's amendment, because the kitchen's vocabulary is where `tiny.en` will hurt most.

Order matters: Step 3 without Step 1 gives you a beautiful tablet that still can't answer "what's for dinner". Step 1 alone, with your phone's deck page as the microphone, gets the kitchen working this week.
