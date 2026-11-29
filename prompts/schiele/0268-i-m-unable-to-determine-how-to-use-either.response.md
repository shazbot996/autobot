---
run: schiele/0268
at: 2026-11-29T20:30:32.149Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: b94b383cf085
template-sha: 963e2e5821ed
commit: f624539+
attachments: []
read:
  - AGENTS.md
  - src/autobot/tui/router.py
  - src/autobot/agents/core.py
  - src/autobot/tui/face.py
  - src/autobot/listener/service.py
  - src/autobot/deck/static/deck.js
  - src/autobot/deck/static/index.html
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/face_mirror.py
  - src/autobot/deck/static/deck.css
  - tests/tui/test_tui_face.py
  - tests/tui/test_tui_face_mirror.py
outcome: success
usage:
  input: 6597917
  output: 39017
  peak: 161467
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 72
  sandbox: true
  changed:
    - config/autobot.toml
    - src/autobot/daemon/events.py
    - src/autobot/deck/static/deck.css
    - src/autobot/deck/static/deck.js
    - src/autobot/deck/static/index.html
    - src/autobot/reflexes.py
    - src/autobot/tui/face.py
    - src/autobot/tui/face_mirror.py
    - src/autobot/tui/screens/face.py
    - tests/test_reflexes.py
    - tests/tui/test_tui_face.py
    - tests/tui/test_tui_face_mirror.py
---

You're right that you say the wake word first. "autobot" opens a session, and inside it, Mother included, you say commands without the wake word: "cancel" or "go back". Joe (autobot) checks every sentence before Mother gets it. Joe does stop listening in a few places, and I've fixed the worst one and made the screen show when he can't hear. I haven't tried this on the real deck or the NUC; only the tests have run it.

## Where Joe can't hear
- **While anyone is speaking, Joe or Mother.** The microphone ignores normal speech so autobot doesn't hear himself. Plain "cancel" or "go back" said during an answer was dropped, which is most likely what you ran into. Only the wake word plus a reflex got through, like "autobot, cancel", and that one asks "Cancel everything?" first.
- **While a reflex's question is waiting.** Only yes or no is heard then.
- **In an agent whose `listening` setting is off.** It doesn't hear "cancel", but it does hear "go back".

Joe can't simply listen to everything all the time. Without that muting he would hear his own voice and Mother's as commands.

## What I changed
- **"autobot, go back" now always works.** It's heard while Joe or Mother is speaking, at any step, and goes home at once with no question. It uses the same always-on listener the reflexes use. Said at home, it does nothing and doesn't start a session.
- **Plain "go back" or "cancel" still work only when nobody is speaking.**
- **Autobot never says "autobot, go back" out loud.** If Mother's answer contains it, the wake word is left out of what's spoken, so he can't send himself home. The reflex phrases are already handled this way.
- **The screen shows when Joe isn't hearing.** On the deck, a warning line appears at the top of the map during a session, for example: *Not hearing commands while Mother speaks. Say "autobot, go back" or "autobot, cancel".* The terminal face shows the same line in its skills panel.
- **Skills that won't be heard are greyed, with the reason.** That's Cancel and Go back while someone is speaking, and Cancel in an agent that isn't listening. On the deck they show "not heard now: tap it" and the reason. Tapping them still works, so only saying them aloud is blocked. The reflex skills are never greyed for this, because they're heard over speech.
- **The config file explains this** in the comment above `[words]`.

## Checks
- **Type check and lint:** pass.
- **Tests:** 2809 pass, including 14 new ones for the above. The 36 failures and 9 errors are the same ones as last time, none from this change. Most are socket tests the sandbox refuses. One is the contract-version test. Three come from your uncommitted config, which was already like that.

## Files changed
- `src/autobot/reflexes.py`: new `match_call`, which recognises the wake word plus one word said alone, like "autobot, go back".
- `src/autobot/tui/face.py`: "autobot, go back" goes home from the always-on listener and starts no session; new `ears()` reading of whether Joe hears now and why not; skills carry `spoken` and `why`; home words are left out of autobot's speech.
- `src/autobot/tui/face_mirror.py`: the terminal's copy of the daemon's session reads the new fields.
- `src/autobot/tui/screens/face.py`: the terminal skills panel shows the reason line and greys skills that won't be heard.
- `src/autobot/deck/static/index.html`, `deck.js`, `deck.css`: the deck's warning line, and greyed but still tappable skills with the reason.
- `src/autobot/daemon/events.py`: documents the new `ears` event and the skill fields.
- `config/autobot.toml`: the `[words]` comment explains when to say the wake word first.
- `tests/test_reflexes.py`, `tests/tui/test_tui_face.py`, `tests/tui/test_tui_face_mirror.py`: new tests.
