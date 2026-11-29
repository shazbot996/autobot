---
run: schiele/0254
at: 2026-11-29T17:50:33.140Z
mode: create
agent: create
model: claude:claude-fable-5-1
target: docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
template: create
prompt-sha: e13637e1be01
template-sha: d7922285ccf1
commit: 901416d+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/context/ARCH.md
  - docs/context/BRIEF.md
  - docs/context/CONSTRAINTS.md
  - docs/context/GLOSSARY.md
  - docs/context/CONVENTIONS.md
  - docs/context/INFRASTRUCTURE.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-the-face-SPEC.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - docs/specs/active/autobot-inference-server-console-SPEC.md
  - docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
  - docs/decisions/0006-full-screen-tui-and-training-on-the-owners-voice-ADR.md
  - config/autobot.toml
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - server/src/autobot_server/app.py
  - src/autobot/tui/face.py
  - src/autobot/tui/router.py
  - docs/context/SCHEMA.md
  - CLAUDE.md
  - src/autobot/tui/app.py
  - src/autobot/agents/response.py
  - src/autobot/agents/base.py
  - src/autobot/listener/session.py
  - Makefile
outcome: success
usage:
  input: 608891
  output: 41532
  peak: 209207
  window: 1000000
cost: 0
---

---
type: spec
title: "autobot — the deck: a browser game console on branch.local, and the daemon behind it"
authority: prescriptive
status: active
describes:
  - src/autobot/daemon/**
  - src/autobot/deck/**
  - src/autobot/tui/screens/deck.py
  - deploy/autobot-daemon.service
  - tests/daemon/**
  - tests/deck/**
provenance:
  - run: schiele/0253
    at: 2026-11-29T17:50:33.140Z
    mode: create
---

# autobot — the deck: a browser game console on branch.local, and the daemon behind it

The **deck** is a second face of autobot: a local web application served by the NUC at `https://branch.local`, opened in Chrome on any approved device in the house, drawn as a 1980s multi-level AI game console. Its microphone and its speaker are the device's own, through Chrome's audio interface (`getUserMedia` with echo cancellation, noise suppression and automatic gain control, and WebAudio playback in the same page), so autobot is heard and heard from on a phone in the kitchen as it is in the room the NUC stands in. Behind it, the router, the cascade, the agents, the speakers and the inference-server watcher move out of the `curses` process into a headless **daemon** on the NUC, which answers the `ARCH.md` question of where the agent host lives. The listener stays the ears: every device's audio reaches it over the house LAN and is heard on the NUC, so the wake word, the reflexes and barge-in work on a device exactly as they do in the room. Each approved device is its own session, so several people can use autobot at once and, when memory is built, each is remembered apart. Devices are approved by MAC address, labelled with a person's name, and nothing else is asked of them yet; authentication comes later. The deck has four zones: the **Character CRT Screen**, the **Calculator / Telemetry Transcript Panel**, the **Projected Main Viewport**, and the **Agent-Scoped Skills HUD** inside it. Rules DK-1 to DK-42 govern it. They build on `CN-1` and `CN-2`, WW-4, WW-6, WW-8, TS-5, TS-10, TS-11, FS-3, FS-5 to FS-10, FS-12, FS-15, FS-16, AG-1 to AG-4, AG-7, AG-11 to AG-15, EC-1 to EC-3, EC-5 to EC-19, IS-1, IS-4, IS-5, IS-13, IS-17 to IS-20, IS-23, IS-24, IC-3, IC-7, IC-23, MO-7, MO-10, MO-11, MO-17, MO-18, MO-24 to MO-27, MV-9, MV-12 to MV-15 and GC-10. They amend ADR 0006's "no web interface is built", `BRIEF.md`, FS-1, FS-13, FS-14, AG-3, AG-4, AG-11, EC-2, EC-3, EC-13 and EC-19, as "Changes needed elsewhere" lists. The transcript that asked for this was drafted by an outside agent that had not read the repository; where its picture of autobot was wrong, this spec says what is true instead and builds on that.

## Numbered rules, each with its reason

### What the deck is, and what it is not

1. **DK-1. The deck is autobot in use, in a browser, inside the house.** It is the application the people of the house use to talk to autobot from a device. It is served by the NUC only, reachable on the house LAN only, and opened in Chrome. The terminal user interface stays autobot's configuration and training application (TS-1, ADR 0006): the studio, the settings, the Agent editor, the Agent routing, Word lists and Google Cloud screens are not rebuilt in the deck, and the deck holds no configuration of its own. The two are one application with two faces: the keyboard face for setting autobot up, the game console for using it. Reason: the owner wants "a fun new application" for use, and already has the setup application. Building the settings twice would make two stores of one configuration (`CONVENTIONS.md` "Layout"). ADR 0006 withdrew the wall UI because interface complexity beyond a terminal was waste then; the deck is wanted now for two reasons that did not exist then: Chrome's audio stack, and several people on several devices.

2. **DK-2. What the deck is not.**
   - Not a cloud service, a hosted page or a tunnel: it is never put behind the `assistant` project's Cloudflare tunnel or any proxy, and no port of it is opened on the router's WAN side (IS-13's posture).
   - Not the inference server console: that stays on `GAMEON1`, on loopback (IC-1, IC-2), and configures the home layer. The deck configures nothing.
   - Not a second brain: every session, on a device or in the room, runs in the one daemon (DK-3).
   - Not a speech processor: no wake-word detection, speech-to-text or text-to-speech runs in the browser. The browser captures, plays and draws (DK-13, DK-36).

   Reason: `CN-1` item 1 keeps wake detection on the NUC. IC-2 keeps the console off the LAN for the owner's own reasons. One brain keeps one implementation of the router (TS-10's reasoning).

### The daemon: one headless brain on the NUC

3. **DK-3. The daemon is a headless process on the NUC that runs every session.** `python -m autobot.daemon`, installed as the systemd user unit `autobot-daemon.service` from the template `deploy/autobot-daemon.service`, with lingering on, as the listener is. It holds what the terminal user interface's face process holds today: the router and the cascade (`decide_fast`, `decide_slow`, the fall-through to Mother; IS-17), the agents and their experiences, the embedder, the inference server's client and its watcher (IS-23), the speakers (piper on the NUC, and Mother's server voice when it is on; MO-7, MV-9), the session clocks, the reflex handling (EC-7 to EC-12) and the skills (FS-16). It needs no terminal and starts at boot with nobody logged in. Reason: today the rules and the agents run inside the `curses` process, so autobot answers only while the owner has the face open on the NUC's screen (`ARCH.md`, "The rules run inside the interface's process", and its open question on a third process). A device in another room needs a brain that is up whether or not a terminal is. The outside agent's draft called this "decoupling the brain from `curses`", and that is the right reading of the open question.

4. **DK-4. The daemon serves the deck itself.** The daemon is the HTTPS server of `https://branch.local` and its WebSocket. There is no separate web server process, no reverse proxy and no web framework: it is built from the standard library, as the inference server and its console are (IC-7), with static pages and a small amount of JavaScript and no build step. Reason: one process is one unit, one log and one `make` target to run; the console on `GAMEON1` already shows that the standard library carries a page with a live connection. A proxy would be a second thing to secure.

5. **DK-5. The daemon reaches the listener as the face does: control commands and the socket.** It runs `python -m autobot.listener.control` as a subprocess (`hold`, `session keep`, `session close`, `status`) and reads `run/listener.sock`. It never imports the listener and never opens the NUC's microphone (EC-2). It opens the NUC's speaker, `[audio] output_device`, for the room session's speech, as the face does today (EC-3). Reason: TS-10 and EC-2. The one new thing the daemon sends the listener is audio from devices (DK-16), and that goes through a socket of the listener's, not through an import.

6. **DK-6. The daemon publishes what every session does on `run/daemon.sock`, and takes its commands through `python -m autobot.daemon.control`.** The socket is a Unix domain stream socket, mode 0600, with the listener's socket's rules: one JSON line per event, broadcast to the readers connected, no backlog, a slow reader dropped. Every line names its session (DK-9). The control module has `up`, `down`, `status` and `logs`, and drives the unit when it is installed and a background process with `run/daemon.pid` when it is not; its log is `run/daemon.log`. Reason: the terminal user interface's face becomes a reader of this socket (DK-34), and `AGENTS.md` makes `make` and a control module the way an agent without a terminal runs things.

7. **DK-7. The daemon is NUC only, and the NUC is still the inference server's only client.** It refuses to start on a machine whose hostname is not `host.nuc_hostname`, with the one-line message of the other NUC-only paths (TS-11). Every request to `GAMEON1`, for every session, goes from the daemon on the NUC with the NUC's token, so IS-1 and IS-13 hold unchanged: a device never speaks to `GAMEON1`, never holds the token, and never knows the server's address. Reason: the agents' state, the one Google Cloud credential and the server token all live on the NUC (ADR 0002, GC-4, IS-13), and a process anywhere else could reach none of them.

### Devices, the whitelist and sessions

8. **DK-8. A device is admitted by its MAC address, from a list the owner keeps, and refused otherwise.**
   - **The list.** `[[devices]]` tables in `config/autobot.toml`, each with `mac`, `label` (the device, "Charles's phone") and `person` (who holds it). A `mac` stands once, compared without regard to case or separator.
   - **The check.** When a connection arrives, the daemon finds the peer's address in the NUC's neighbour table (`ip neigh`, IPv4 and IPv6) and takes the MAC there. It is checked on every connection, the page's and the WebSocket's, not once per visit.
   - **Refused.** A peer whose MAC is not listed, or whose address has no neighbour entry (a peer not on the NUC's own network segment), gets one page: that this device is not approved, and the MAC it was seen as, so the owner can find it on the Deck screen (DK-35). Nothing else is served to it.
   - **Seen devices.** The daemon keeps, in memory only, the devices it has refused, with the MAC, the time and the browser's reported name, for the Deck screen to approve from. Nothing is written until the owner approves one, which writes the `[[devices]]` entry.
   - **Approval is the owner's act.** The Deck screen of the terminal user interface is where a device is approved, labelled and removed. The deck itself never shows that list and never approves anything. An agent never approves a device.

   Reason: the owner wants to "whitelist only approved devices" by MAC and label each person's device, as the fast way before authentication. Two facts the outside agent's draft did not weigh: a web server never sees a MAC, only an address, so the NUC's neighbour table is the one honest source, and it answers only for peers on the same segment, which is what the house LAN is. And modern phones randomise their MAC per Wi-Fi network: the address is stable for the house network unless the phone is set to change it per connection, in which case the owner sets that phone to its device MAC, or re-approves it. A device that fails the check must be told why in one line, or the owner will not know which phone to approve.

9. **DK-9. Each approved device is one session of its own, and the room is one more.**
   - **Device sessions.** A device's session is keyed by its MAC. It runs the same session as the face runs today, from a wake through the router to an agent and back to the root (FS-10, FS-15, AG-3), on its own clocks (EC-9), with its own conversation with Mother (IS-19, AG-11) and its own skills (FS-16). Sessions run at the same time, independently.
   - **One page per device.** A second page opened on the same device joins the same session and takes it over: the newer page has the microphone and the speaker, the older one shows the session and says it has been taken over.
   - **The room.** The NUC's own microphone and speaker, through the listener and `[audio] output_device`, are the session named `room`. It is always admitted, needs no `[[devices]]` entry, and is the one session the terminal user interface's face shows (DK-34). It still runs one session at a time (FS-10).
   - **Reconnection.** A device that drops and reconnects within the listener's session lease (30 s) rejoins its session where it stood; after that the session has ended as if idle (FS-15).

   Reason: the owner wants "each device a unique session" so that autobot "can be multi-user internally to my network" and later handle memory per person. Keying on the device rather than the page keeps a refresh from losing a conversation. The room stays what it is today so that nothing the face does changes for the owner at the NUC.

10. **DK-10. The person travels with the session, so an agent knows who it serves.** A `Launch` (AG-1) gains the session's device `label` and `person`, the room's being `room` and the owner. An agent may use them now (Mother's prompt is told who she is talking with) and, when state is built, state is kept per person beside the agent's definition on the NUC (AG-11, ADR 0002). Nothing is stored per person in this spec. Reason: the owner calls the session-per-device link "critical" because memory will hang on it. Naming the person at the point where every agent is started is what lets memory be added later without touching the router.

11. **DK-11. Several sessions share one home model and one Google Cloud identity.** The inference server runs one request per job at a time and holds one waiting (IS-24). When two sessions ask at once, the second gets `503` and falls back on its own as IS-4 says: routing to cascade tiers 1 and 2, Mother to her chain (IS-18), speech-to-text to `tiny.en`, Mother's voice to piper (MV-15). The telemetry panel says when a fall-back was because the server was busy (DK-26). Every Gemini call is made as the service account (GC-4), under GC-10's caps and each agent's `confirm_request` (AG-13), from every session alike. Reason: IS-4's promise that the NUC never waits on the server now covers several askers. The owner should see that a slow or odd answer came from a busy card and not from a broken deck.

12. **DK-12. No authentication yet, and the deck does nothing that would need it.** Beyond DK-8 the deck asks nothing of a person: no login, no cookie of identity, no secret in the page. Nothing in the deck changes autobot's configuration, approves a device, runs a command the camera agent would not run from the room, or shows a credential. When authentication is added, it is a spec of its own and this one does not pre-build for it. Reason: the owner says authentication comes "eventually" and the MAC list is the fast way now. A page that can change nothing has little to protect beyond the house LAN itself.

### Audio: the device's microphone and speaker through Chrome

13. **DK-13. The device captures with Chrome's audio interface, and Chrome's canceller is the device's echo canceller.**
    - **Capture.** `navigator.mediaDevices.getUserMedia` with `echoCancellation: true`, `noiseSuppression: true`, `autoGainControl: true` and one channel. An AudioWorklet in the page converts what Chrome gives to the listener's frame: 16 kHz, mono, 16-bit, `[audio] frame_ms` long (80 ms, 1,280 samples), and sends each frame as one binary WebSocket message.
    - **Playback.** autobot's speech is played by WebAudio in the same page, so Chrome's canceller has it as its reference and takes it out of the capture. No other playback path (a separate audio element, another tab) is used for speech.
    - **The PipeWire canceller is the room's.** EC-3's canceller cancels the NUC's speaker from the NUC's microphone and nothing else. A device's echo is Chrome's to cancel; the NUC never cancels a device's echo, and a device's audio never passes through PipeWire.
    - **Nothing of this is tuned on the NUC.** The deck has no delay, filter or gain setting for a device: Chrome owns them.

    Reason: the owner wants to "solve some audio challenges by using the chrome audio interface". The outside agent's draft said the NUC's trouble was a microphone on one machine and speakers on another; that is not so (`INFRASTRUCTURE.md`: the AIRHUG 21 and the built-in output are both on the NUC). The trouble is real all the same: the canceller takes 18 to 22 dB off and still lets the wake phrase through now and then, failing EC-4, because of the room's 135 ms path and the microphone's own processing. Chrome's canceller runs on the same device that plays the sound, with the reference in hand and the delay known, which is the one arrangement the NUC cannot have. Phones add hardware cancellation under it.

14. **DK-14. Capture runs only while the page is visible and the person has turned the microphone on.**
    - **Off at first.** The page opens with the microphone off, and a tap on the CRT's microphone switch turns it on. Chrome asks the person's permission the first time.
    - **While on.** Frames stream to the NUC continuously, so the wake word is heard as in the room. The CRT shows that the microphone is live, with a level meter fed by the frames (FS-4).
    - **Stops.** When the page is hidden, the tab is closed or the switch is tapped again, capture stops at once and the daemon tells the listener the source is gone.
    - **Tap to wake.** A tap on the CRT while the microphone is on is a wake without the word: the session begins as on a wake, listening for a command. The acknowledgement is spoken (WW-8).

    Reason: Chrome will not open a microphone without a gesture, and a phone's microphone running in a pocket is not what anyone wants. Streaming while on is what gives a device the wake-word experience; tap-to-wake is for a noisy room or a quiet voice, and costs nothing because the session machinery is the same.

15. **DK-15. The WebSocket carries binary audio both ways and JSON events both ways.**
    - **One connection** per page, `wss://` on the deck's port, opened after the page loads, checked as DK-37 says.
    - **Upstream binary.** One listener frame per message (DK-13), nothing else: no header, no timestamp. The daemon stamps arrival.
    - **Downstream binary.** autobot's speech as 16-bit mono PCM at the voice's own rate (piper's medium voices 22,050 Hz, Mother's server voice 24,000 Hz, MV-1), in chunks as they are rendered or as they arrive from `/v1/tts` (MV-2), each spoken line opened by a JSON `speech` event that names the line, the persona, the sample rate and the hold (DK-19), and closed by a `speech-end` event.
    - **Upstream JSON.** `mic` (on or off), `tap` (wake by touch), `played` (a spoken line's playback has ended, with its measured duration), `pong`.
    - **Downstream JSON.** The session as the daemon publishes it (DK-6): `state` (idle, listening, thinking, confirming, speaking), `wake`, `transcript`, `turn`, `reflex`, `decision` (the agent, mode, cascade tier, confidence and time), `summary` (a line spoken and shown, FS-8), `projection` (DK-30), `skills` (DK-33), `position` (the protagonist's place on the map, AG-3), `tier` (MO-11), `server` (IS-23's state), `level` (the device's own level, echoed), `stop` (drop any buffered speech, DK-20), `ping`, `error`.
    - **Nothing is replayed.** A page that connects gets the session's current state and nothing of its past beyond what the panels show (DK-26).

    Reason: the audio needs a bidirectional stream with low overhead, and a WebSocket is that; IS-2's ban on WebSockets is a rule about the inference server's one port and firewall rule, not about the NUC, and the deck opens no port on `GAMEON1`. WebRTC would add signalling and a media stack for a benefit, Chrome's canceller, that `getUserMedia` plus same-page playback already gives. Plain PCM frames at the listener's own shape mean the listener hears a device exactly as it hears the AIRHUG.

### Hearing: the listener hears every device, on the NUC

16. **DK-16. The listener is the ears of every source, the room and each device.**
    - **Sources.** The listener gains remote sources: a Unix domain socket of its own, `run/listener.sources.sock`, mode 0600, on which the daemon opens one connection per capturing device and writes that device's frames. The room's source is the NUC's microphone as today.
    - **Per source.** For each source the listener runs its own speech gate (Silero VAD), its own detector per wake phrase, its own reflex listener (EC-5), its own speaking gate (EC-13) and its own session capture (EC-14). The models are loaded once and shared; the state is per source.
    - **Events name the source.** Every line on `run/listener.sock` (`wake`, `score`, `transcript`, `reflex`, `turn`, `level`) carries `source`: `room`, or the device's MAC. A reader that knows no `source` field reads the room as before.
    - **Controls name the source.** `control hold`, `session keep` and `session close` take `--source`, defaulting to `room`.
    - **No other process hears.** The daemon does not run a VAD, a detector or a transcriber; it relays frames and reads events (EC-2's rule, widened from one microphone to every source).

    Reason: `CN-1` item 1 says wake detection runs on the NUC only, and EC-2's reason is one implementation of hearing. Running the gate, the detectors, the reflexes and the post-wake stream once, in the process that already does them for the room, means barge-in, the reflexes, the waking-stretch rule and the server fall-back hold for a phone because they hold for the room, with no second copy to drift. The cost is one more `tiny.en` pass per stretch per device on the NUC's CPU, which the owner accepts for a handful of devices.

17. **DK-17. A device's audio goes to the NUC and no further, except as `CN-1` already allows.**
    - **To the NUC.** A device's frames cross the house LAN inside TLS to the daemon, and from the daemon to the listener on the same machine. They are held in memory and never written.
    - **Before a wake.** Nothing of a device's audio from before its wake leaves the NUC. It is scored and transcribed on the NUC and dropped, as the room's is (`CN-1` item 2, read for every source).
    - **After a wake.** A device's session utterances go to `/v1/stt` on `GAMEON1` under exactly EC-14's conditions, `[server] stt_enabled` among them, and otherwise stay on `tiny.en`. The waking stretch is never sent.
    - **Never a cloud service.** No audio, from any source, goes to any host outside the house (`CN-1`).

    Reason: `CN-1` was written for a microphone on the NUC. A microphone on a phone in the same house is the same case in its reasons, cost and privacy, and the rule should be read that way; `CONSTRAINTS.md` should say so in words (Changes needed elsewhere), since a constraint that has to be interpreted is not one a build can be checked against.

18. **DK-18. Reflexes, confirmations and the waking stretch work on a device as in the room.** A device's reflex is matched on the device's whole utterance (EC-7), checked before the keywords and the cascade, and acts on that device's session only: `cancel` ends that session and closes its requests (EC-10), `stop talking` silences that device, `check progress` reads that session (EC-12). Confirmations are answered from that device's reflex-listener transcripts with the shared `[words]` lists and `[session] confirm_seconds` (EC-9, AG-13). Reason: EC-1's control "outside the language model" is per person now. A `cancel` from the kitchen must not stop the owner's answer in the office.

### Speaking and barge-in on a device

19. **DK-19. The daemon speaks to a device in the session's persona, and the device plays it.**
    - **Who renders.** Tier 1 lines are rendered by piper on the NUC in `[voices] reflex` (MV-25). Mother's lines are rendered by `/v1/tts` when `[server] tts_enabled` is on and `tts` is ready, with piper in `[voices] mother` as the fallback (MV-9, MV-15). A device changes nothing about who renders: only where the samples are played.
    - **The hold.** When a spoken line's first chunk is sent, the daemon asks the listener to hold that device's source for an upper bound of the line's length plus the tail (FS-12, MV-14, `control hold --source`), and releases it when the device reports `played`. The listener's speaking gate for that source publishes no wake and no turn meanwhile, and its reflex listener stays on (EC-13).
    - **The scrub.** EC-15's scrub runs on every line before it is rendered, for every session.
    - **The mouth.** The CRT's mouth meter follows the samples as the page plays them (FS-6, MO-25).

    Reason: `CN-2` is kept because the rendering does not move: piper on the NUC and `GAMEON1` are the only voices, and the device is a speaker on a longer wire. The hold must be per source because the room's gate must not close while a phone speaks.

20. **DK-20. Barge-in on a device.** While a device plays autobot's speech, the device's reflex listener on the NUC keeps hearing its cancelled capture, so `autobot stop talking` and `autobot cancel` are recognised over the playback (EC-13). On `quiet` or `cancel` the daemon sends `stop`, and the page drops every buffered chunk and silences within EC-16's 1.0 s, measured on the NUC and shown on the telemetry panel with the round trip added (DK-27). Reason: the owner's barge-in is EC-13's, and the device adds only the wire. Dropping the buffer in the page, not just at the daemon, is what makes the stop land in the budget.

21. **DK-21. Speech is streamed, one line in flight, nothing kept.** Chunks are sent as rendered, so a line starts playing before it is fully rendered. Lines play in order; the next line's chunks wait in the daemon until the device has reported the last one played, as MV-11 keeps one `/v1/tts` request in flight. No rendered audio is written to disk on the NUC, and the page keeps none beyond the chunk it is playing. Reason: MO-12's and MV-10's budgets need the first sentence to start early; one line in flight keeps a cancel cheap.

### The interface: a 1980s multi-level AI game console

22. **DK-22. The deck is one page with four zones, drawn as a tactile, retro-futuristic 1980s game console, and nothing on it comes from outside the NUC.**
    - **The zones:** the Character CRT Screen (DK-24), the Calculator / Telemetry Transcript Panel (DK-26), the Projected Main Viewport (DK-28) and, inside the projection, the Agent-Scoped Skills HUD (DK-33).
    - **The style.** Bezels, switches and indicators in the manner of 1980s consumer electronics; the publication's tier colours, T1 orange `#e8501c`, T2 green `#0f9d6b`, T3 blue `#1f5fd6` (MO-17), carry the meaning they carry everywhere: who is speaking and which cascade tier decided.
    - **Type.** Michroma for display type and IBM Plex Mono for readouts, as the publications and the console use (MO-18), and one segmented-display face for the calculator's readouts. Every font is served by the deck itself, with its licence beside it, as the console serves Michroma (IC-3).
    - **Nothing from outside.** The page loads no script, style, font, image or map tile from any host but the NUC, and its `Content-Security-Policy` is `default-src 'self'` (IC-3). An image an agent shows is served by the daemon (DK-31).

    Reason: the owner loves the console idea and wants it fun; MO-17 already fixed the colours that mean something, and a console drawn in them reads as one brand with the terminal and the publications. A page that loads nothing from outside is what keeps the deck a thing inside the house.

23. **DK-23. The layout is responsive: two columns on a desktop, one on a phone, and the projection is always the largest zone.**
    - **Desktop (wide).** Left column: the CRT above the calculator. Right, taking most of the width: the projection with the skills HUD as a drawer along its left edge.
    - **Phone and tablet (narrow).** Stacked: a small CRT on top, the projection filling the middle, the calculator along the bottom and folding to its indicator row on a tap, and the skills HUD as a drawer pulled from the projection's edge.
    - **Always visible:** the CRT's state and microphone switch, the calculator's indicator row, and the projection.

    Reason: the owner wants it usable on desktop monitors and on phones around the house. The projection is where the agent's answer appears, so it takes the room; the rest is glance-and-tap.

24. **DK-24. The Character CRT Screen shows who is active and what state the session is in.**
    - **The monitor.** A curved, scanline-textured 1980s monitor bezel. It shows the persona on the air: autobot's eyes (FS-5) in T1 orange when autobot or any `reflex`-persona agent is active, and Mother's stylised circle with its concentric meter (MO-25) when Mother runs.
    - **The CRT treatment is Mother's.** The green-phosphor-on-black `.crt` rendering (MO-17) appears only while Mother is on the monitor. For every other agent the monitor is a monitor: bezel and scanlines, in the tier's colour, without her phosphor. The reference publication's CRT stays hers alone.
    - **States.** *idle* (the eyes look around), *listening* (wake heard, the eyes and a listening lamp), *thinking* (working), *confirming* (the question shown), *speaking* (the mouth meter moving with the samples), *trouble*, *done*: FS-7's reactions, played from the same reaction data the face plays, so an agent's own reaction set (FS-7) plays here too.
    - **Switches and lamps.** The microphone switch (DK-14), a level meter of the device's capture, and a lamp for the hold (autobot is speaking, the ears are closed).

    Reason: the outside agent's draft put every agent on a CRT; MO-17 and MO-25 give the CRT to Mother and to nothing else, so that it means her at a glance, and this spec keeps that. The monitor's bezel and the channel change (DK-25) carry the 1980s look for everyone; the phosphor is her signal.

25. **DK-25. Switching agents is a channel change, and the animation never holds the session up.** When the router's decision names an agent, when a session falls through to Mother (MO-10), and when an experience ends and the map returns, the monitor plays a channel change: a static burst, a horizontal-hold roll, and a phosphor fade-in to the new persona, in well under a second. The animation follows the `decision`, `tier` and `state` events and gates nothing: speech, listening and the projection do not wait for it (AG-3's rule for the map's movement). Reason: the owner wants the change of agent to be felt, in the way MO-10 makes it heard; AG-3 already settled that animation runs apart from the session's logic.

26. **DK-26. The Calculator / Telemetry Transcript Panel is the session's readout, and it keeps nothing.**
    - **The look.** A 1980s programmable calculator: segmented readouts, a tactile bezel, an indicator row, monospace lines beneath.
    - **The transcript.** What the device's source hears, as the listener publishes it (`transcript`, `turn`), scrolling as FS-3's ticker does, with the wake phrase popped in the wake colour. It is ephemeral: nothing is written, and a reconnecting page does not get it back.
    - **The decision.** Each routing decision as one line: the agent, its mode, the cascade tier that decided (cascade tier 1, 2 or 3, or the fall-through to Mother; IS-17, MO-4) with its confidence, and the time it took. The owner's names `decide_fast` and `decide_slow` are what the code calls the first two steps and the third; the panel says "cascade tier n".
    - **The turns.** The current session's turns, the owner's and autobot's summaries (FS-8), newest at the bottom, cleared when the session returns to the root; Mother's conversation is shown while her session lasts and no longer (AG-11).
    - **The indicators:** LISTENER (up or down), SERVER (IS-23's `unknown`, `up`, `degraded`, `down`), MIC (on or off), AEC (whether Chrome reports echo cancellation on the track), RTT (DK-27), HOLD, and the fall-back reason of the last request when there was one (DK-11).

    Reason: the owner wants to watch "live streaming STT transcripts, routing decisions and concise conversational turn history". Nothing is kept because FS-3 and AG-11 keep transcripts and conversations off disk, and the panel is a readout, not a log.

27. **DK-27. The telemetry is measured, and the device's wire is shown apart from the NUC's budgets.** The daemon sends `ping` every five seconds and the page answers `pong`; the round trip is the RTT indicator. Each reflex (EC-16), each of Mother's first words (MO-12) and each first audio (MV-10) is shown with the NUC's measured time and the device's round trip beside it. A figure over its budget is one line, not an error. The deck adds no budget of its own: the budgets are EC-16's, IS-4's, MO-12's and MV-10's, measured on the NUC, and the wire is reported, not budgeted. Reason: the owner tunes by reading the numbers (EC-16, MO-12). A phone on bad Wi-Fi should show as a slow wire, not as a slow autobot.

28. **DK-28. The Projected Main Viewport is the game screen, and the running agent's view.**
    - **The look.** A high-contrast retro projection: an overhead-projector or holographic frame, in the tier colours on dark.
    - **No agent running.** It is AG-3's game screen: the agent tree as the map, the small autobot protagonist at the centre, the map moving under him as the session goes from the root to the agents' level to a node, Mother's node as the boss at the end of the map (MO-23), the edge marked with the cascade tier that decided (IS-17), and the marks of EC-19 (barge-in, cancelled, aside) over the protagonist. It follows the `position` events; it is the same tree model the face and the Agent editor draw (AG-2).
    - **An agent running.** It becomes that agent's running view, full-screen in the projection, as a level (AG-3): the agent's content as the projection contract gives it (DK-30).
    - **Mother running.** Mother mode (MO-24): the projection is her view, her transcript down the left and her content in the main area (MO-26), with no second CRT.
    - **Confirming.** The question stands at the agent's node, and the yes and no words of `[words]` are shown.

    Reason: the game screen is the owner's design and already built for the face (AG-3, FS-16, MO-23); the projection is where it has the room it never had in a terminal. The outside agent's draft wanted rich deliverables "beyond terminal text limits", and the projection contract (DK-30) is how an agent gets them.

29. **DK-29. The map and the running view are the same model the face draws, not a second one.** The tree (`autobot.agents.tree`), the protagonist's position over time (`tree_game`), the reactions, the skills and the panels are the daemon's models, published as events; the page draws them and the face draws them (DK-34). Nothing of the session's logic lives in the page's JavaScript, which holds only what it is drawing, as the console's does (IC-23). Reason: AG-2's "one model, drawn by two screens" and IC-23's testability. A map that the page computed for itself would drift from the face's.

### The projection contract and the skills HUD

30. **DK-30. An agent's response gains content for the projection, beside its spoken summary and its text detail.** AG-4 holds: a response is a spoken summary, which the calculator shows and the device speaks, and a detail that fits the panel. A response may now also carry **content**: an ordered list of items for the projection, each with a `kind` and the fields of that kind:

    | Kind | Fields | What it is |
    | --- | --- | --- |
    | `text` | `lines` | Lines of plain text: today's detail visual, so every existing agent already produces it. |
    | `table` | `columns`, `rows`, optional `caption` | A structured table, such as the forecast's days. |
    | `image` | `name`, `alt`, optional `caption` | An image the agent produced or fetched, served by the daemon (DK-31). |
    | `page` | `url`, `title` | A page on the house LAN embedded in the projection (DK-32). |

    - **Where it is built.** By the agent's own code on the NUC, as AG-4 has it build the summary and the detail. For an agent with a language model, the prompt asks the model for the structure and the code takes it apart; the model never writes markup for the page.
    - **Mother.** MO-27 stands: her visual content is hers to compose, and today it is `text`. The kinds above are the first structures her prompt can be told to use, each added when a tool of hers produces it.
    - **Growth.** A new kind is a new spec rule here, with the agent that produces it. Nothing drawn in the projection is undeclared.
    - **The face.** The terminal face draws `text`, and reduces every other kind to one line naming what it cannot show (`[image: tonight's radar]`).

    Reason: the owner called the visual tied to every request the most important thing (AG-4), and the projection can show what a terminal cannot. MO-27 chose not to invent structures before anything produces them; four kinds that existing agents or configured tools can fill today is where that line falls. The outside agent's draft listed maps and diagrams: none of autobot's agents produces one yet, so none is a kind yet.

31. **DK-31. An image is served from the session's own scratch, and is gone with the session.** An agent that shows an image writes it under `run/deck/<session>/`, and the daemon serves it to that session's device only, at a path that names the session. The directory is removed when the session returns to the root, and `run/deck/` is emptied when the daemon starts. No image is written anywhere else, kept, or served to another session. Reason: an image is the one piece of a response that must touch disk to be served; a scratch that dies with the session keeps TS-5's and AG-11's shape of keeping nothing.

32. **DK-32. A `page` is a LAN address named in the agent's definition, and only that.** The daemon embeds a page only when its URL is listed in that agent's `[[agents]]` table (a `pages` list), its host is a private address on the house LAN or the NUC's own, and the scheme is `http` or `https`. The page is shown in a sandboxed frame. The camera application's view is the first such page, when the camera agent is given it (Open Questions). Reason: an embedded page is the one place the deck would show something it did not draw, and a list in the definition, edited in the Agent editor (AG-10), keeps that an owner's choice, not a model's.

33. **DK-33. The Agent-Scoped Skills HUD is FS-16's skills panel, drawn as a diegetic drawer in the projection.**
    - **What it shows.** Exactly what the daemon publishes as the session's skills (`FaceModel.skills`): each configured reflex with its phrase and whether it asks first, Cancel as the skill the character always has, and, at the agents' level, the commands that reach each agent with their modes (AG-2, AG-7), and, inside an agent, that agent's modes and its own listening state (AG-15).
    - **Overrides.** A skill an experience has disabled (`disable_skill`, `disabled_skills`, FS-16) is drawn disabled for as long as it is; an agent whose `listening` is off shows every voice skill but the confirmation's as disabled (AG-15). A reflex heard is marked heard with its measured time (EC-19).
    - **Tapping a skill.** A tap on a skill does what saying it would do: a command routes, a reflex runs (with its confirmation if it asks), Cancel goes back one level (AG-14). A disabled skill does not respond.

    Reason: the outside agent's draft asked for the active agent's skills with agent-level overrides; FS-16 already defines that panel and the override, and EC-19 asks that everything the control plane does be shown. A tap is the keyboard the deck has: it adds no behaviour a word does not already have.

### The terminal user interface as a client of the daemon

34. **DK-34. The face becomes a view of the room session, read from the daemon.** The Face screen (Tab from the main menu, AG-8) keeps its layout and its look (FS-1, FS-2) and draws the room session as `run/daemon.sock` publishes it: the ticker, the eyes and their reactions, the mouth, the summary and the detail panels, the game screen, the skills panel, Mother mode. It runs no router, no agent, no speaker and no capture of its own, and its microphone meter reads the listener's `level` lines (FS-4 as EC-2 amends it). With the daemon down it says so in the header, as it says the listener is down, and the main screen's state gains *daemon down*. The rest of the terminal user interface is unchanged and gains one screen (DK-35). Reason: the brain cannot be in two processes, and the owner at the NUC must still see what the room is doing. TS-10's "a front" now names two back ends, the listener and the daemon, reached the same way.

35. **DK-35. The Deck screen of the configuration menu runs the daemon and keeps the device list.** It shows: whether the daemon runs, the address to open (`https://branch.local:<port>`), where the certificate the devices must trust is (DK-38), the approved devices (`label`, `person`, `mac`) with edit and remove, and the devices the daemon has seen and refused (DK-8) with approve, which asks for the label and the person and writes the `[[devices]]` entry. It writes `[deck]` and `[[devices]]` to `config/autobot.toml` and nothing else, and runs the daemon only through `python -m autobot.daemon.control` (TS-10). Reason: the owner said he would "write an application to label each person's device"; `AGENTS.md` places such a control in the terminal user interface or in `make`, and the device list is configuration, which has one store.

### Constraints and privacy

36. **DK-36. Speech stays inside the house on every path the deck adds.**
    - Wake-word detection, the reflex listener, the speech gate and the `tiny.en` fall-back run on the NUC for every source (`CN-1` item 1, DK-16).
    - A device's audio crosses the house LAN to the NUC inside TLS, and goes further only as `CN-1` item 3 allows (DK-17).
    - Every voice is rendered on the NUC or on `GAMEON1` (`CN-2`), and the audio crosses the house LAN to the device inside TLS (DK-19).
    - The browser runs no speech recognition and no speech synthesis: the Web Speech API and every cloud speech service are never used (`CN-1`, `CN-2`). A dependency or a script that calls one is a violation.
    - The daemon writes no audio, no transcript and no conversation to disk. Its log is one line per connection and per request, carrying none of them (IS-5's shape).
    - The owner's recordings and anything computed from them are untouched (TS-5).

    Reason: `CONSTRAINTS.md` outranks this spec, and a web page is the easiest place to break it by habit, since Chrome offers speech recognition in one call that goes to Google. Saying what the browser never does is how a review of the page's JavaScript checks it.

37. **DK-37. The deck is reached over HTTPS on the house LAN only, and every connection is checked as the console's are.**
    - **Bind.** The daemon binds the deck's port on the NUC's LAN address and loopback, never on a WAN side, and no router port is forwarded to it.
    - **TLS.** Every page and the WebSocket are served over TLS with the certificate of DK-38; plain HTTP is not served, except that a request on the plain port, if one is opened, gets only a redirect to the HTTPS address.
    - **Host and Origin.** A request whose `Host` is not one of the certificate's names on the deck's port is answered `403`; a WebSocket upgrade or any method but `GET` whose `Origin` is not `https://<one of those names>:<port>` is answered `403` (IC-3).
    - **Nothing from outside.** `Content-Security-Policy: default-src 'self'`, no CORS header, no cookie (DK-12).
    - **Then the device check** of DK-8, on every connection.

    Reason: Chrome allows `getUserMedia` and its canceller only in a secure context, so TLS is not optional. The Host and Origin checks are what keep another page open in the same browser from driving the deck (IC-3's reasoning). The deck changes nothing, but it can start an agent that spends money and open the room's speaker, which is enough to guard.

38. **DK-38. The certificate is the house's own, made on the NUC, and trusted on each device by the owner.**
    - **`make deck-cert`** makes, once, a local certificate authority and a server certificate signed by it, under the git-ignored `secrets/deck/`, keys at mode `0600`. The server certificate names `branch.local`, `branch.lan` and the NUC's LAN address. The target refuses to overwrite an authority that exists and prints the authority certificate's path, never a key.
    - **Trust.** The owner installs the authority's certificate on each device himself (Chrome on a desktop trusts the system store; Android takes a user certificate in its settings). Nothing in autobot installs it, and the deck is never opened with a browser flag that disables certificate checks.
    - **Names.** The NUC answers `branch.local` by mDNS (Avahi, on by default on Ubuntu) and `branch.lan` through the router's DNS (`INFRASTRUCTURE.md`); a device opens whichever its network resolves. Both are in the certificate so either works.
    - **Keys are secrets.** Everything under `secrets/deck/` but the authority's certificate is a credential: never read, printed or copied by an agent (`AGENTS.md`).

    Reason: a public certificate authority will not sign a `.local` name, and the deck must not reach outside the house to be trusted. One authority installed once per device is the honest cost of a secure context on a LAN; a disabled check would be a habit that outlives this spec. `branch.local` is the owner's name for the host; `branch.lan` is what the LAN's DNS already answers, and phones differ in which they resolve.

### Runtime control, checks and tests

39. **DK-39. Runtime control is `make`, NUC only, each target in the bare summary.**

    | Target | What it does |
    | --- | --- |
    | `deck-up` | Starts the daemon: the systemd unit when it is installed, otherwise in the background with `run/daemon.pid`. |
    | `deck-down` | Stops it. |
    | `deck-status` | Whether it runs, the address to open, the sessions open and the devices connected. |
    | `deck-logs` | The end of `run/daemon.log`; `FOLLOW=1` follows it. |
    | `deck-install` | Renders `deploy/autobot-daemon.service` into `~/.config/systemd/user/`, enables it, makes sure lingering is on, starts it. |
    | `deck-cert` | DK-38. |

    Each refuses off the NUC with the one-line message of `make audio-check` (TS-11). Reason: `AGENTS.md` makes the `Makefile` the runtime control layer, and these mirror `up`, `down`, `status`, `logs` and `install` for the listener.

40. **DK-40. The daemon's logic is tested without a browser, a microphone, a speaker or a network.**
    - The HTTP and WebSocket dispatch is one pure function of method, path, headers, body and peer, as the server's `App.handle` is (IS-12, IC-23), driven by the tests with fakes for the neighbour table, the clock, the listener's sockets, the server client and the audio backend.
    - The frame relay, the per-source hold, the speech streaming with one line in flight, `stop` on `quiet` and `cancel`, the device gate and its refusal page, the session keyed by device, the takeover by a second page, the person in the `Launch`, and the projection contract's kinds and refusals are each tested with fakes (`tests/agents/agent_fakes.py`, EC-18, MV-23).
    - The listener's remote sources are tested through the same frame path as the room, from the committed WAV fixtures (`CONVENTIONS.md` "Testing"), with the source named on every event.
    - The page's JavaScript holds only what it draws and the worklet's conversion of sample rate and format; the conversion is tested on arrays in Python against the same fixture, so the two agree.
    - No test opens a port, loads a page, or needs Chrome.

    Reason: `AGENTS.md` and `CONVENTIONS.md` keep the tests off hardware and network, and IC-23 showed the shape for a page.

41. **DK-41. The real audio path is checked by the owner on the deck, and the deck says what it measures.** No `make` target opens a browser. The calculator's indicators (AEC on the track, RTT, the hold lamp) and the measured times of DK-27 are the check: a device whose AEC indicator is off, or whose wake is heard in its own playback, is reported there. `make echo-check` stays the room's check (EC-4) and measures nothing about a device. Reason: Chrome's canceller cannot be measured from the NUC, and a check that needs a person holding a phone belongs on the screen that person is looking at.

42. **DK-42. A checkout without the daemon running changes nothing in the room until the face is moved.** Until DK-34 lands, the face runs as it does today; once it lands, the face needs the daemon as it needs the listener, and says so when it is down. The listener's events keep their shape for readers that know no `source`. `make launch`, the studio and every settings screen are unchanged. Reason: the owner uses the room every day, and adopting the deck must not be the change that breaks it (IC-25's reasoning).

## Not in this spec

- **Authentication** of people: a later spec (DK-12).
- **Memory per person:** named where it goes (DK-10, AG-11), not built.
- **New content kinds** beyond DK-30's four, maps and diagrams among them: each with the agent that produces it.
- **Changes to the inference server or its console:** none. The NUC stays the only client (IS-1).
- **The wake-word studio and the voice dataset:** untouched; a device never records into `data/voice/` (TS-5).

## Settled without asking

- **Derived (`CN-1` item 1, EC-2).** Wake detection, the reflex listener and the speech gate for every device run in the listener on the NUC, as remote sources; the daemon relays frames and hears nothing itself (DK-16).
- **Derived (`CN-1` item 3, EC-14).** A device's post-wake utterances go to `/v1/stt` under the same flag and conditions as the room's, and its waking stretch never does (DK-17).
- **Derived (`CN-2`, MV-9, MV-15, MV-25).** Rendering stays on the NUC and `GAMEON1`; a device is a speaker on a longer wire (DK-19).
- **Derived (MO-17, MO-25).** The `.crt` phosphor treatment is Mother's alone, so the Character CRT Screen is a 1980s monitor for everyone and a CRT in her sense only when she is on it (DK-24).
- **Derived (AG-3, AG-2, FS-16, MO-23, MO-24).** The projection is the existing game screen, running view, Mother mode and skills panel, drawn from the same models (DK-28, DK-29, DK-33).
- **Derived (AG-4, MO-27).** The projection contract keeps the two-part response and adds content kinds only where an agent already produces or can be told to produce them (DK-30).
- **Derived (IS-1, IS-13, GC-4, ADR 0002).** Every call to `GAMEON1` and to Google Cloud is made from the daemon on the NUC; devices hold no token, key or address (DK-7).
- **Derived (IS-4, IS-24).** Concurrent sessions fall back on their own when the home model is busy, and nothing queues (DK-11).
- **Derived (IC-3, IC-7, IC-23).** Standard library, no framework, no build step, Host and Origin checks, `default-src 'self'`, a pure dispatch, tests without a browser (DK-4, DK-37, DK-40).
- **Derived (TS-10, TS-11, `AGENTS.md`).** The daemon is NUC only, reached by control commands and a socket; the device list is a screen of the terminal user interface, and runtime control is `make` (DK-5, DK-35, DK-39).
- **Resolved.** The transcript's draft said the NUC's microphone and speakers were on different machines. They are both on the NUC (`INFRASTRUCTURE.md`); the canceller's trouble is the room's delay and the microphone's processing. The reason for Chrome's canceller stands anyway (DK-13).
- **Resolved.** The transcript's draft offered "WebSocket (or WebRTC)". A WebSocket carrying PCM frames is chosen; IS-2's ban on WebSockets concerns `GAMEON1`'s port only (DK-15).
- **Resolved.** `ARCH.md`'s open question on whether the agent host is a third process is answered: it is the daemon (DK-3).
- **Default.** The browser application is called the **deck**, from the transcript's "tactical cyberdeck"; "console" is taken by the inference server console (IC-1), and "face" by the terminal screen.
- **Default.** The rule prefix is `DK-`. The prefixes in use are `CN`, `WW`, `TS`, `RR`, `AS`, `FS`, `AG`, `GC`, `IS`, `EC`, `IC`, `MO` and `MV`.
- **Default.** The daemon serves the deck itself, as one process (DK-4).
- **Default.** The device list is `[[devices]]` with `mac`, `label` and `person`; seen-but-refused devices live in the daemon's memory until approved (DK-8).
- **Default.** A session is keyed by the device, a second page takes it over, and a dropped page rejoins within the listener's 30 s lease (DK-9).
- **Default.** The microphone is off when the page opens, streams while on and visible, and a tap on the CRT is a wake (DK-14).
- **Default.** The certificate names `branch.local`, `branch.lan` and the NUC's address; the authority is made by `make deck-cert` under `secrets/deck/` (DK-38).
- **Default.** The deck adds no latency budget; it reports the wire's round trip beside the NUC's measured times (DK-27).
- **Default.** Supported browsers are Chrome on desktop and on Android, which the owner says everyone uses. Chrome on an iPhone is WebKit under Chrome's name; it is tried, not promised.
- **Default.** No new theme switch: the deck has the one console look, and `[tui] theme` stays the terminal's (TS-13).
- **Default.** The ADR this needs is numbered after those already reserved (0007 home models, 0008 the console on `GAMEON1`, the persona's and Mother's voice's), none of which is yet written in `docs/decisions/`.

## Changes needed elsewhere

- **docs/decisions/ (new ADR).** "The deck and the daemon": a browser application on the NUC for use, the terminal user interface kept for configuration, the brain moved to a headless daemon, sessions per approved device, Chrome's canceller for devices. It supersedes ADR 0006's "no web interface, progressive web application or wall UI is built" for the NUC, and leaves ADR 0006's two decisions otherwise standing. ADR 0006 is not edited.
- **docs/context/BRIEF.md.** "What it is": the application has two faces, the terminal user interface for setting up and training, and the deck, a browser game console on the house LAN, for use. "Who it is for": the owner first, and the people of his house on devices he approves. "What it is not": "It is not a web application" becomes "It is not a web service: the deck is served inside the house, to approved devices, and never from the internet"; "It is not a multi-tenant or multi-user service" becomes "It is not a multi-tenant service: it serves the people of one house, with no accounts yet".
- **docs/context/CONSTRAINTS.md.** `CN-1`: say in words that a device's microphone audio may cross the house LAN to the NUC inside TLS, that its wake detection runs on the NUC, that nothing of it from before the wake leaves the NUC, and that its post-wake utterances fall under item 3. `CN-2`: say that rendered speech may cross the house LAN to a device inside TLS, and that the browser runs no speech synthesis. Both are the owner's amendments to make, with a revision line.
- **docs/context/ARCH.md.** Add the daemon as a part and the deck as its client; the terminal face as a client of the daemon; the listener's remote sources; the seams `run/daemon.sock`, `run/listener.sources.sock` and the deck's WebSocket. Close the open question on the third process. The rules layer and the agent host are built and live in the daemon.
- **docs/context/GLOSSARY.md.** Add "deck", "daemon", "device", "room", "person", "source", "projection", "channel change", "skills HUD". The **PWA** and **wall UI** entries say that the deck is neither: a page served inside the house, not installed and not on a wall. The **terminal user interface** entry says it is the configuration and training face, and that the Face screen is a view of the room session.
- **docs/context/SCHEMA.md.** Add `[deck]` (`port`, `hostnames`), `[[devices]]` (`mac`, `label`, `person`), the agent field `pages`, the `source` field on every listener event and the `--source` option of the controls, the daemon's socket events, the WebSocket's messages, the `Launch` fields `device` and `person`, and the response's `content` kinds.
- **docs/context/CONVENTIONS.md.** "Control layers": the terminal user interface is the configuration and training face; the deck is the face in use; no web interface is built on the NUC *but the deck*, served by the daemon; the Face screen reads the daemon. "Local-only speech": the browser never runs speech recognition or synthesis.
- **docs/context/INFRASTRUCTURE.md.** Record the daemon's unit, port and log, the deck's address, Avahi and `branch.local`, the certificate authority under `secrets/deck/`, and the devices approved.
- **docs/specs/active/autobot-the-face-SPEC.md.** FS-1: the face is a view of the room session read from the daemon. FS-4: the meter reads the listener's `level` lines. FS-13: speech is rendered by the daemon; the face itself opens no audio device. FS-14: the face's logic (router, echo, reactions, panels) lives in the daemon's modules, still drawing nothing.
- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** AG-1 and AG-10: the definition gains `pages`. AG-3: the game screen is also the deck's projection. AG-4: a response may carry content for the projection. AG-11: state, when built, is per person. AG-12: the face's network connections are the daemon's, and the deck's connection to devices is on the house LAN.
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-2: the listener hears every source, the room and each device, and the daemon is a consumer of its events, not of its frames. EC-3: Chrome's canceller is a device's canceller; PipeWire's is the room's. EC-13 and EC-16: the speaking gate, the holds and the budgets are per source. EC-19: everything the control plane does is shown on the deck as well.
- **docs/specs/active/wake-word-listener-SPEC.md.** Add remote sources, `run/listener.sources.sock`, the `source` field, and `--source` on `hold` and `session`.
- **docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md.** MO-11, MO-17, MO-18, MO-24, MO-25, MO-26: Mother's tier mark, her CRT, her mode, her circle and her view appear on the deck as DK-24 and DK-28 say; the deck joins the list of surfaces.
- **docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md.** MV-9, MV-12, MV-14: Mother's server voice is played on a device as well, with the hold per source and Chrome's canceller as that device's reference.
- **docs/specs/active/agent-sessions-SPEC.md and rules-first-routing-SPEC.md.** A session belongs to a device or to the room; the router runs in the daemon.
- **config/autobot.toml.** Add `[deck]` and an empty `[[devices]]` comment block; the camera agent gains `pages` when the owner answers the question below.
- **AGENTS.md.** Add the daemon, the deck, the `deck-*` targets, the Deck screen and the `source` field. Add to what agents never touch: `secrets/deck/` (all but the authority's certificate), approving a device, installing the authority on a device, and opening Chrome with a flag that disables certificate checks. The sentence "No web interface, PWA or wall UI is built (ADR 0006)" names the deck as the one exception, on the NUC, by the new ADR.
- **README.md and CHANGELOG.md.** "Running it" gains `make deck-up`, the address, trusting the certificate and approving a device. Record the deck, the daemon, per-device sessions and the move of the face under Unreleased.

## Open Questions

- **Port 443 or 8443.** The owner wrote `https://branch.local` with no port, which means 443, and a user unit cannot bind 443 without a capability granted outside the repository. Recommended: `[deck] port = 8443` and the address `https://branch.local:8443`, because it keeps the daemon a user unit like the listener; a port-443 redirect can be added by the owner on the NUC later if typing the port annoys.
- **The camera agent from a device.** Today it opens Firefox on the NUC's desktop (AG-6), which a person in another room cannot see. Recommended: in a device session the agent starts only `make fourway-server` and shows the camera application as a `page` (DK-32), with its URL in the agent's `pages` using the NUC's LAN name rather than `localhost`; in the room it keeps opening Firefox, because that is what the owner built it to do.
- **A keypad for typed commands.** The calculator's bezel invites a keypad, and typing would help in a noisy room. Recommended: not now, because the brief is voice-first and every path into the router today is a transcript; it can be added as a `text` upstream message later without changing anything else.
- **Home-screen install.** A web manifest would let a phone open the deck full-screen like an app. ADR 0006 named the PWA as withdrawn. Recommended: not in this spec; a manifest is one file and can follow once the deck is in use, and it would want the new ADR to mention it.
- **Spend with several people.** Gemini on Vertex AI is uncapped by the owner's decision (`INFRASTRUCTURE.md`), and every device can reach the `question` agent and Mother's Gemini fallback. Recommended: leave the caps as they are and watch the first month's bill on the Rate limits step, because the house is a handful of people; a per-person daily cap would be an agent setting to add if the bill says so.
- **Randomised MAC addresses.** A phone set to a new MAC per connection will be refused after every reconnect. Recommended: the owner sets each approved phone to its device MAC, or to a per-network address, for the house Wi-Fi; the refusal page says which MAC it saw so he can tell.
