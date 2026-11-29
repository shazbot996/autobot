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

This was writtten by an outside agent, Gemini - so review the recommendations below, and adapt the request to the conventions and existing state of the application and specs.  I love this idea, and I think we can really write a great interface, and solve some audio challenges at the same time by using the chrome audio interface - all users will use chrome.  I want each user to be a unique session - that is new - so it can be multi-user internally to my network, and I will control the whitelist probaly by mac address - I'll write an application to label each persons device and whitelist only approved devices.  then each device is a unique session, so I can handle stuff like memory automatically once  I build it.  This is a critical link.  Eventually I will add authentication, but this is a fast way to do it now.  

This agen't didn't have a deep knowledge of this application, so it may be off base somewhere - challenge it's thinking, but let's get right to a good spec for a fun new application.  

everything else follows below from the other agent: 

"""

I want you to write a comprehensive feature specification (and any required ADR / constraint amendment proposals, without modifying existing ADRs 0001–0006) for a major architectural and interface upgrade to `autobot`: moving audio I/O and the primary user interface into a local web application hosted on the NUC (`branch.local`).

Before drafting the spec, inspect the repository (`ARCH.md`, `BRIEF.md`, `docs/context/CONSTRAINTS.md`, `src/autobot/tui/`, and `server/src/autobot_server/app.py`) so the new spec aligns with our existing architecture, naming conventions, and security/privacy constraints.

### 1. Core Architectural Goal: Unified Browser Audio & Headless Agent Host
- **Solve Split-Hardware Echo Cancellation:** Currently, audio capture (USB mic) and playback (routed through a second PC's line-out to separate USB speakers) suffer from cross-machine latency and clock drift, making reliable Acoustic Echo Cancellation (AEC) impossible.
- **Browser-First Audio Layer:** Move microphone capture and TTS playback into a Chromium-based web client using `navigator.mediaDevices.getUserMedia` (`echoCancellation: true`, `noiseSuppression: true`, `autoGainControl: true`) and WebAudio/HTML5 audio playback in the same browser context, streaming PCM audio chunks and receiving TTS audio streams over a local WebSocket (or WebRTC) connection to the NUC.
- **Decouple the Brain from `curses`:** Address the `ARCH.md` open question by separating the router, session state, embedder, and agent host into a standalone headless daemon on the NUC. The new web frontend becomes the primary client of this daemon (while keeping `curses` compatibility or documenting its deprecation/client status).
- **Local Network & Constraints Alignment:**
  - Served locally on the LAN via `https://branch.local` (mDNS via Avahi + local TLS cert, since Chromium requires a secure context for `getUserMedia` and WebRTC AEC).
  - Keep `CN-1` and `CN-2` intact: all audio capture, wake-word detection, STT, and Piper/Kokoro TTS remain strictly local on-premises—no cloud speech services. Propose an update to `BRIEF.md` ("It is not a web application") to reflect a local-only hardware/console web interface.

### 2. Interface Vision: Reimagined 1980s Multi-Level AI Game Console
Design the spec around a cohesive, tactile, retro-futuristic 1980s game console / tactical cyberdeck aesthetic—built as a responsive web interface (usable on both desktop monitors and mobile/tablet screens around the house):

- **The Character CRT Screen (Active Agent / Persona Viewport):**
  - Styled as a curved, scanline-textured 1980s CRT monitor displaying the currently active agent/character (e.g., Mother, Weather, Camera, etc.).
  - Switching between agents triggers an authentic CRT channel-change animation (static burst, horizontal hold roll, phosphor glow/fade-in) synced with agent routing transitions.
  - Visualizes live audio/session state (idle, listening/wake-triggered, thinking, speaking).
- **The Calculator / Telemetry Transcript Panel:**
  - Styled like an advanced 1980s scientific/programmable calculator (segmented LCD/VFD typography, tactile bezel framing, status indicators, and crisp monospace readouts).
  - Displays live streaming STT transcripts, routing decisions (`decide_fast` / `decide_slow` / Mother), and concise conversational turn history.
- **The Main "Projected" App / Map / Content Viewport:**
  - Styled as a high-contrast retro holographic/overhead projection screen where the active agent renders rich output dynamically based on the task.
  - Supports rich agent deliverables: rendered images (when requested or generated), structured data tables, interactive maps/diagrams, code/command outputs, and rich text—going far beyond terminal text limits.
- **Agent-Scoped Skills Overlay / Panel (Part of the Projection):**
  - Integrated directly into the projected viewport as a diegetic HUD/drawer.
  - Dynamically reflects the **active agent's available skills and capabilities**.
  - Must account for **agent-level skill overrides**: when an agent is active, its specific skill bindings and behavioral overrides determine what is displayed, enabled, or triggered in the UI.

### 3. Deliverables Expected in the Spec
Please organize the specification clearly for downstream implementation:
1. **System Architecture & Process Topology:** How the headless `autobot` daemon, listener/wake-word pipeline, TTS engine, and web server (`branch.local`) communicate (Unix sockets, local WebSockets, auth/session model).
2. **Audio Pipeline & Full-Duplex Protocol:** Exact audio formats, sample rates, framing over WebSocket/WebRTC, barge-in handling (interrupting TTS playback when user speaks), and Chromium secure-origin (`HTTPS`) requirements.
3. **UI Component & Visual System Spec:** Layout grid (desktop vs. mobile), the four core visual zones (CRT Character Monitor, Calculator Transcript Panel, Projected Main Viewport, Agent-Scoped Skills HUD), animation states (CRT channel switching), and rich-media rendering contract between agents and the frontend.
4. **Agent-to-Projection & Skill Override Contract:** Schema/payload format allowing agents to push rich content (images, structured cards, maps) and declare/override active skills in the projection panel.
5. **Constraint & ADR Impact:** Draft text for a new ADR and `BRIEF.md` amendment covering the local web console shift.

"""
