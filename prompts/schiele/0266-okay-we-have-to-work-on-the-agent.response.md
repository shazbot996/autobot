---
run: schiele/0266
at: 2026-11-29T19:56:12.704Z
mode: direct
agent: direct:fix
model: claude:claude-opus-5-5
target: null
template: direct/fix
prompt-sha: b9e8c0c34eca
template-sha: 963e2e5821ed
commit: 4059311+
attachments: []
read:
  - AGENTS.md
  - prompts/schiele/0265-okay-we-have-to-work-on-the-agent.prompt.md
  - src/autobot/tui/face.py
  - src/autobot/tui/router.py
  - src/autobot/daemon/sessions.py
  - src/autobot/agents/core.py
  - src/autobot/config.py
  - src/autobot/deck/static/deck.js
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/agent_edit.py
  - src/autobot/agents/words.py
  - src/autobot/tui/screens/face.py
outcome: success
usage:
  input: 23804188
  output: 82081
  peak: 280496
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 129
  sandbox: true
  changed:
    - config/autobot.toml
    - src/autobot/agents/core.py
    - src/autobot/agents/words.py
    - src/autobot/config.py
    - src/autobot/daemon/sessions.py
    - src/autobot/deck/static/deck.css
    - src/autobot/deck/static/deck.js
    - src/autobot/deck/static/index.html
    - src/autobot/server/hints.py
    - src/autobot/tui/agent_edit.py
    - src/autobot/tui/face.py
    - src/autobot/tui/face_mirror.py
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/router.py
    - src/autobot/tui/screens/agent_words.py
    - src/autobot/tui/screens/face.py
    - tests/agents/test_agent_core.py
    - tests/daemon/test_daemon_sessions.py
    - tests/server/test_hints.py
    - tests/test_config_agents.py
    - tests/tui/test_tui_agent_edit.py
    - tests/tui/test_tui_agent_words.py
    - tests/tui/test_tui_face.py
    - tests/tui/test_tui_face_screen.py
    - tests/tui/test_tui_reflex_actions.py
    - tests/tui/test_tui_router.py
---

The deck now goes home on its own, there's a HOME button that always works, "go back" ends the session from anywhere, and Mother stays until you leave her. Each agent's on-screen time is now a setting you can edit in the Agent editor. I haven't tried any of it on the real deck or the NUC; it's checked by the tests only.

## Why it never went home, and why cancel did nothing
- **Nothing ever cleared the screen.** When an agent finished, the session ended, but its answer stayed on the deck until the next wake. That's why the time "hung on" and Mother's view never left.
- **Tapping cancel needed a spoken "yes".** Tapping either Cancel button ran the cancel reflex, which asks "Cancel everything?" and waits 5 s for a spoken yes. With no yes heard, nothing happened.
- **Taps were dropped while autobot was talking.** The microphone is muted while he speaks, and tapped words were thrown away the same way.
- **Mother timed out** after `core_listen_seconds` (10 s) of silence.

## What changed
- **Home after a timer.** When a session ends, its answer stays for that agent's `linger_seconds`, then the deck goes back to the map with only "Say autobot to wake me". A wake during that time starts a new session straight away. The terminal face follows the same timer instead of its old fixed 20 s.
- **Starting values:**

| Agent | Stays on screen |
|---|---|
| time, echo, camera, introduce | 2 s |
| weather | 8 s |
| question | 10 s |
| mother | 3 s, and she stays |

  A session that ends with no agent (nothing heard, cancelled) goes home after 3 s.
- **Mother stays.** A new `stays` setting, on by default, keeps her listening until you go back or cancel. Turn it off and she times out as before.
- **"Go back" / "go home".** These are new home words under `[words]`. Said in a session, at any step, they end it and go home at once, Mother included. They only count when said on their own, so "go back to what you said" still goes to Mother.
- **The deck:**
  - A **HOME** button that always works, even with nothing running.
  - A **Go back** skill in the skills list.
  - A tapped reflex acts at once, with no spoken yes.
  - Tapped Cancel goes back one level, and gets through even while autobot is talking.
  - Skills that would do nothing right now are greyed, not removed. For example, Cancel and "check progress" with no session, or "repeat that" with nothing said yet. Spoken, they still work as before.
- **Editing.** The Agent editor has "Linger seconds" on every agent and "Stays until sent home" on Mother. The Word lists screen has the home words.

## Passing your question on to Mother
This already works, and I didn't change it. "Autobot, mother, why is the sky blue" hands her the whole sentence as her first question. Anything the commands don't match falls through to her with what you said. "Mother" alone opens her silently and she waits for you.

## Limits
- While autobot is speaking, the microphone is muted, so a spoken "go back" isn't heard until he stops. HOME and the cancel reflex ("autobot, cancel") still work mid-speech.
- The lingers are measured from when the speech finishes, not from when it starts.

## Checks
- **Type check:** passes.
- **Lint:** passes. `make lint` stops on one file the sandbox can't read, `.claude/loop.md`, which isn't mine. Formatting of `src` and `tests` passes.
- **Tests:** 2795 pass. The 36 failures and 9 errors aren't from these changes:
  - Most are tests that open Unix sockets, which the sandbox refuses.
  - Three come from your configuration file: the theme is `sun`, camera has `confirm_entry = true`, and the `[[devices]]` entries were already uncommitted.
  - `test_client` expects contract version 1.1 but gets 1.2.

  The socket tests need to be run outside the sandbox.

## Files changed
- `src/autobot/config.py` — `linger_seconds` for every agent, Mother's `stays`, the `[words] home` list, and the starting values.
- `src/autobot/agents/words.py` — matches a home word said on its own.
- `src/autobot/agents/core.py` — Mother doesn't time out while `stays` is on.
- `src/autobot/tui/face.py` — goes home after the linger, the go-home action, the Go back skill, and the greying of skills.
- `src/autobot/tui/router.py` — home words at every step, and passes on the agent's linger.
- `src/autobot/tui/reflex_actions.py` — a tapped reflex acts without asking.
- `src/autobot/daemon/sessions.py` — the HOME message, taps that carry the skill's name, and taps heard while autobot speaks.
- `src/autobot/deck/static/index.html`, `deck.js`, `deck.css` — HOME button, keyed and greyed skills.
- `src/autobot/tui/face_mirror.py`, `src/autobot/tui/screens/face.py` — the terminal face follows the linger instead of 20 s.
- `src/autobot/tui/agent_edit.py` — Linger seconds and Stays fields, written to the file as numbers.
- `src/autobot/tui/screens/agent_words.py` — the home words list, and "Try a word" recognises them.
- `src/autobot/server/hints.py` — home words added to the speech-to-text hints.
- `config/autobot.toml` — home words, each agent's linger, Mother's `stays = true`, and comments.
- Tests: `tests/test_config_agents.py`, `tests/server/test_hints.py`, `tests/agents/test_agent_core.py`, `tests/tui/test_tui_router.py`, `test_tui_face.py`, `test_tui_face_screen.py`, `test_tui_reflex_actions.py`, `test_tui_agent_edit.py`, `test_tui_agent_words.py`, `tests/daemon/test_daemon_sessions.py` — updated for the new behaviour, with new tests for home words, HOME, tapped skills, the lingers and Mother staying.
