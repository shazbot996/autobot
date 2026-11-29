---
run: schiele/0252
at: 2026-11-29T16:02:50.287Z
mode: direct
agent: direct:ask
model: claude:claude-fable-5-1
target: null
template: direct/ask
prompt-sha: b01f78f2d178
template-sha: 44af0dfef32e
commit: e917c6f
attachments: []
read:
  - AGENTS.md
  - docs/context/BRIEF.md
  - docs/context/ARCH.md
  - src/autobot/listener/session.py
  - src/autobot/tui/router.py
  - server/src/autobot_server/app.py
  - docs/context/INFRASTRUCTURE.md
  - src/autobot/tui/face.py
  - CLAUDE.md
outcome: success
usage:
  input: 296319
  output: 6382
  peak: 81384
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: read
  turns: 12
  sandbox: false
  changed:
    - src/autobot/tui/face_mother.py
    - src/autobot/tui/screens/face.py
    - tests/tui/test_tui_face_mother.py
---

**Short answer: the NUC half is very doable; the Google Home half is where the odds drop, and the real blocker is not code but what Google lets a third party do with "Hey Google" in 2026, plus two of your own constraints.** I'd put it at roughly 80% for "say a fixed phrase to any Google Home and autobot runs an agent", and more like 25–35% for the thing you actually asked for, the *equivalent of your wake word*: free-form "autobot, what's the weather this weekend" from any Nest speaker, answered back on that speaker.

Here is why, grounded in what is in the repo.

## 1. The NUC side: an endpoint is easy, but the "brain" lives in a curses process

What exists today that an endpoint could plug into:

- The listener already has a session machine, `autobot.listener.session.SessionCapture`, and it already publishes what you said as `turn` events on `run/listener.sock`. The router (`src/autobot/tui/router.py`) reads those turns from `FaceContext.heard` (`src/autobot/tui/face.py`, module docstring, bullet "What the listener hears while an experience runs...") and runs the cascade: `decide_fast` (keyword rules), then `decide_slow` (embedder, then `/v1/route` on GAMEON1), then Mother.
- There is already an HTTP server in the codebase with the right shape: `server/src/autobot_server/app.py` (`App.handle`, bearer token first on every path, one log line with no body, IS-5/IS-13). That pattern could be lifted onto the NUC for a `/v1/say`-style endpoint that takes text.

The catch: the router, the agents and the spoken response all run **inside the terminal user interface's process** (ARCH.md, "The rules run inside the interface's process", and its Open Question "Do the agent host and the local store sit in the control plane with the rules layer, or in a third process of their own?"). There is no headless agent host; `make launch` opening a curses screen *is* the application (ADR 0006). So a websocket endpoint on the NUC would have to either (a) run inside the TUI process and inject text into `FaceContext.heard` as if it were a turn, which means autobot only answers while the TUI is open on the NUC's screen, or (b) extract the router + agents into a daemon of their own, which is the ARCH open question above and is a real refactor. (b) is the right answer but it is the expensive part on the NUC side. The wake-word path itself (`woke` → session → turn) would be bypassed entirely: a remote command arrives as text, so there is nothing for the listener to do.

## 2. The Google Home side: this is the hard half

Three facts limit it, independent of autobot:

1. **You cannot give a Google Home a custom wake word.** The wake word will always be "Hey Google" / "OK Google". So the best case is "Hey Google, ask autobot ..." or "Hey Google, autobot weather", never "autobot ...".
2. **Free-form conversational hand-off to a third party is gone.** Conversational Actions ("Hey Google, talk to X") were shut down in 2023. What remains for third parties is the smart-home surface: you expose *devices/scenes/scripts* and Google maps a fixed vocabulary ("turn on", "activate", "set to") onto them. Google's newer Gemini-for-Home speakers may open an extension surface for third parties; I would not bet the design on it until you have read the current developer terms, because I'm not certain what is generally available as of today.
3. **Google's cloud does the wake-word detection and the speech-to-text** before anything reaches you. You receive text (or a device command), never audio.

The practical bridge you already own, and it's a big lever: `CLAUDE.md` records that `../assistant` runs **Home Assistant on the NUC at `localhost:8123`** with the REST API on, plus a **Cloudflare tunnel** (`tunnel-up`/`tunnel-down`). Home Assistant has a mature Google Assistant / Google Home cloud-to-cloud integration. So the shortest path with the highest odds is:

- expose one HA `script` per autobot agent (or per agent+mode: `autobot_weather`, `autobot_weather_forecast`, `autobot_time`, `autobot_camera`, ...) to Google Home through HA's Google Assistant integration;
- each script POSTs to a small NUC endpoint (the `App`-style one above) with the agent name and a fixed transcript;
- the NUC runs the agent and speaks on the NUC's own speaker via piper/Mother, exactly as a local wake would.

That gets you "Hey Google, activate autobot weather" from every Nest device in the house, with no public port on the NUC (the tunnel/HA cloud handles ingress) and zero changes to the listener. It does **not** get you free-form text: Google will not pass "what's it doing this weekend" through a script activation. For free-form you would be looking at Gemini-for-Home extensions (uncertain availability) or an HA Assist-based route, both of which still run Google's STT in the cloud.

## 3. What it collides with in your own documents

This is the part to decide before anyone writes a line:

- **CN-1** (`docs/context/CONSTRAINTS.md`): "All speech-to-text and all wake-word detection ... never on a cloud service," with "no audio ... ever sent to a cloud service." A Nest speaker *is* cloud wake-word detection and cloud STT of the sound of your house. One can argue autobot isn't doing it, Google's product is, and autobot only receives text; but the "Why it holds" paragraph (cost model and privacy model, "would stream the sound of the house off the premises") is exactly what a Google Home does. You amended CN-1 and CN-2 for GAMEON1 by stating the amendment; this would need the same: an owner's amendment and a new ADR (never an edit to 0001–0006). CONSTRAINTS.md's own open question, "Does CN-1 permit sending the finished text transcript to the cloud for agent reasoning?", is the adjacent question and is still open.
- **CN-2**: if the answer is to be spoken *by the Google Home* rather than the NUC speaker, that is Google's cloud TTS speaking autobot's response text, which CN-2 forbids outright. If the answer comes out of the NUC speaker only, CN-2 is untouched, but then "ask from the bedroom, hear it in the office" is the experience, which may not be what you want. Pushing audio rendered by piper/Kokoro to a Nest speaker as a cast stream is possible (HA can cast media) and would keep CN-2 intact; it's another step.
- **BRIEF.md "What it is not"**: "It is not a cloud speech product" and "It is not a web application." An authenticated API is not a web UI, so ADR 0006 is not strictly broken, but the brief's first bullet would need rewording.
- **Security posture**: today the NUC accepts nothing inbound from outside the house; the server's own rule is "only the NUC's address is let in" (IS-13). A Google-reachable path means an internet-facing route (via HA/tunnel) to something that can start the `camera` agent's local commands and spend Gemini quota. That wants the bearer-token-first pattern of `App._dispatch` and a narrow allow-list of agents reachable remotely, settled in a spec.

## 4. My recommendation

Treat it as two decisions, not one project:

1. **Owner decision first** (an ADR plus a CN-1 amendment, and a sentence on CN-2): is a Google-cloud-transcribed *command* an acceptable second front door, given that the house audio reaching Google is already the case the moment a Nest speaker is in the room? If no, the project stops here; if yes, the constraint says so in words so builds can check it.
2. **Then build the bounded version**: a headless command endpoint on the NUC (which also resolves ARCH.md's "third process" open question and makes the face a client of it), bridged through the Home Assistant you already run. Fixed-phrase agent launches from any Google Home: high odds, modest work. Free-form "equivalent of the wake word": low odds today, revisit when you've confirmed what Gemini for Home offers third parties.

So: groundbreaking for the fixed-command version, yes, and most of the plumbing is already in the house. The wake-word-equivalent free-form version is gated by Google, not by you.
