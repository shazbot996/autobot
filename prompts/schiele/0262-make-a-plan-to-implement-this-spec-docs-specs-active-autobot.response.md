---
run: schiele/0262
at: 2026-11-29T18:21:43.609Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/the-deck-and-the-daemon-PLAN.md
template: plan
prompt-sha: 7df242af212f
template-sha: dff9cf5cab05
commit: b3fd528+
attachments: []
read:
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - docs/context/ARCH.md
  - docs/context/CONVENTIONS.md
  - Makefile
  - deploy/autobot-listener.service
  - config/autobot.toml
  - src/autobot/tui/session.py
  - src/autobot/tui/router.py
  - src/autobot/tui/runner.py
  - src/autobot/listener/fanout.py
  - src/autobot/listener/control.py
  - src/autobot/listener/events.py
  - src/autobot/agents/base.py
  - src/autobot/agents/response.py
  - docs/plans/active/the-face-s-skills-panel-PLAN.md
  - src/autobot/tui/face.py
  - src/autobot/listener/service.py
  - src/autobot/listener/session.py
  - src/autobot/config.py
  - src/autobot/tui/app.py
  - src/autobot/tui/menu.py
  - src/autobot/tui/state.py
  - src/autobot/tui/screens/service.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/http.py
  - src/autobot/agents/speech.py
  - src/autobot/agents/server_voice.py
  - src/autobot/agents/core.py
  - src/autobot/tui/screens/main.py
  - src/autobot/tui/monitor.py
  - tests/tui/tui_fakes.py
  - pyproject.toml
  - .gitignore
  - src/autobot/agents/registry.py
  - src/autobot/tui/screens/face.py
outcome: success
usage:
  input: 744315
  output: 29032
  peak: 277875
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
type: plan
title: The deck and the daemon
authority: prescriptive
status: active
describes:
  - src/autobot/config.py
  - src/autobot/agents/base.py
  - src/autobot/agents/response.py
  - src/autobot/agents/core.py
  - src/autobot/agents/weather.py
  - src/autobot/listener/service.py
  - src/autobot/listener/events.py
  - src/autobot/listener/control.py
  - src/autobot/listener/sources.py
  - src/autobot/listener/vad.py
  - src/autobot/listener/engines/openwakeword.py
  - src/autobot/daemon/__init__.py
  - src/autobot/daemon/__main__.py
  - src/autobot/daemon/service.py
  - src/autobot/daemon/sessions.py
  - src/autobot/daemon/events.py
  - src/autobot/daemon/control.py
  - src/autobot/daemon/devices.py
  - src/autobot/daemon/neighbours.py
  - src/autobot/daemon/web.py
  - src/autobot/daemon/websocket.py
  - src/autobot/daemon/tls.py
  - src/autobot/daemon/relay.py
  - src/autobot/daemon/device_audio.py
  - src/autobot/daemon/projection.py
  - src/autobot/daemon/scratch.py
  - src/autobot/deck/__init__.py
  - src/autobot/deck/cert.py
  - src/autobot/deck/frames.py
  - src/autobot/deck/static/index.html
  - src/autobot/deck/static/deck.css
  - src/autobot/deck/static/deck.js
  - src/autobot/deck/static/capture-worklet.js
  - src/autobot/deck/static/fonts/
  - src/autobot/tui/face.py
  - src/autobot/tui/face_mirror.py
  - src/autobot/tui/state.py
  - src/autobot/tui/runner.py
  - src/autobot/tui/app.py
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/screens/main.py
  - src/autobot/tui/screens/deck.py
  - deploy/autobot-daemon.service
  - config/autobot.toml
  - Makefile
  - tests/test_config_deck.py
  - tests/agents/test_agent_response.py
  - tests/listener/test_sources.py
  - tests/listener/test_service.py
  - tests/listener/test_events.py
  - tests/listener/test_control.py
  - tests/daemon/daemon_fakes.py
  - tests/daemon/test_daemon_sessions.py
  - tests/daemon/test_daemon_events.py
  - tests/daemon/test_daemon_control.py
  - tests/daemon/test_daemon_devices.py
  - tests/daemon/test_daemon_web.py
  - tests/daemon/test_daemon_websocket.py
  - tests/daemon/test_daemon_relay.py
  - tests/daemon/test_daemon_speech.py
  - tests/daemon/test_daemon_projection.py
  - tests/deck/test_deck_frames.py
  - tests/deck/test_deck_cert.py
  - tests/deck/test_deck_page.py
  - tests/tui/test_tui_face_mirror.py
  - tests/tui/test_tui_face_screen.py
  - tests/tui/test_tui_deck_screen.py
  - tests/tui/test_tui_state.py
provenance:
  - run: schiele/0261
    at: 2026-11-29T18:21:43.609Z
    mode: create
---

# The Deck and the Daemon — Implementation Plan

Implements the autobot — the deck: a browser game console on branch.local, and the daemon behind it spec (`docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md`).

This is an initial plan: nothing under `src/autobot/daemon/`, `src/autobot/deck/`, `src/autobot/tui/screens/deck.py` or `deploy/autobot-daemon.service` exists, and no test under `tests/daemon/` or `tests/deck/`. What the spec builds on is built and was read for this plan: the face's model and router (`src/autobot/tui/face.py`, `router.py`, `reflex_actions.py`, `tree_game.py`, which draw nothing), the agents and their two-part `Response`, the speakers (`agents/speech.py`, `agents/server_voice.py`), the listener's one-microphone service with its speaking gate, reflex listener and session capture (`listener/service.py`, `session.py`), its socket publisher (`listener/events.py`) and its control module with the request directory, the console's pure dispatch on the server side (`server/src/autobot_server/console/app.py`, the shape DK-40 cites), and the Service screen (the shape the Deck screen mirrors). The eleven steps go brain first, wire second, face third: the configuration shapes, the listener's remote sources, the daemon and its control, the device gate, the TLS and WebSocket server, the audio relay and device speech, the projection contract, the page, the face as a client, the Deck screen, and the runtime control.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| DK-1 The deck is autobot in use, in a browser; the TUI stays the configuration face | Only the TUI exists; the face runs inside it | A page served by the daemon (steps 5, 8); the TUI gains one screen and loses the brain (steps 9, 10). No setting is edited on the deck |
| DK-2 Not a cloud service, not the console, not a second brain, not a speech processor | Nothing | The daemon binds the LAN address and loopback only (step 5); the page captures, plays and draws (step 8) |
| DK-3 A headless daemon runs every session | The router, agents, speakers and watcher run in the `curses` process (`FaceModel`, `Router`, `Services.connect_server`) | `python -m autobot.daemon` ticks one `FaceModel` per session on its loop, with the watcher, the embedder, the server client and the speakers; `deploy/autobot-daemon.service` (step 3) |
| DK-4 The daemon serves the deck on `[deck] port` 8443, standard library only | Nothing | `[deck]` in the configuration (step 1); `http.server` + `ssl` + a hand-written RFC 6455 WebSocket (step 5) |
| DK-5 The daemon reaches the listener as the face does | `FaceContext.hold`, `keep_session`, `close_session` run `control` as a subprocess; the face reads `run/listener.sock` | Reused unchanged by the daemon's sessions, with `--source` (steps 2, 3); the room's speaker is opened by the daemon (step 3) |
| DK-6 `run/daemon.sock` and `python -m autobot.daemon.control` | Nothing | A publisher with the listener's socket rules, every line carrying `session`; `up`, `down`, `status`, `logs` in both modes with `run/daemon.pid` and `run/daemon.log` (step 3) |
| DK-7 NUC only; the NUC stays the server's only client | `require_nuc` exists in `listener/audio.py` | The daemon refuses off the NUC at start; devices never see the server's address or token (steps 3, 5) |
| DK-8 Devices admitted by MAC from `[[devices]]`, refused with one page, seen devices kept in memory | Nothing | `[[devices]]` (step 1); `neighbours.py` reads `ip -json neigh`; `devices.py` holds the gate and the seen list; the refusal page (step 4) |
| DK-9 One session per device, the room one more; takeover; reconnection within 30 s | `FaceModel` runs one session | `sessions.py` keeps one `FaceModel` per key (`room`, or a MAC), one live page per device, a lease on disconnect (steps 3, 6) |
| DK-10 The person travels in the `Launch` | `Launch` has definition, mode, transcript, parameters, command | `Launch` gains `device` and `person`; the router fills them from the session; Mother's prompt names the person (step 1, step 3) |
| DK-11 Sessions share one server and one Google Cloud identity; busy fall-backs shown | IS-4's fall-backs exist per request (`ServerUnavailable`) | The reason of the last fall-back is published per session and shown on the calculator (steps 3, 8). No cap per person |
| DK-12 No authentication; the deck changes nothing | Nothing | No cookie, no login, no route that writes (step 5) |
| DK-13 Chrome capture with its canceller; the worklet makes listener frames; same-page WebAudio playback | Nothing | `capture-worklet.js` and `deck.js` (step 8); the conversion mirrored in `deck/frames.py` and tested on the fixture (step 8) |
| DK-14 Capture only while visible and switched on; tap to wake | Nothing | The page's switch, `visibilitychange`, `mic` and `tap` messages; the daemon starts a session on `tap` as on a wake and closes the source when `mic` is off (steps 6, 8) |
| DK-15 The WebSocket protocol: binary both ways, JSON both ways, nothing replayed | Nothing | `websocket.py` frames; `relay.py` and `sessions.py` name the messages (steps 5, 6) |
| DK-16 The listener hears every source on `run/listener.sources.sock`; state per source; `source` on every event; `--source` on the controls | One microphone, one pipeline, one speaking gate, one session capture; no `source` field | `listener/sources.py` accepts connections and feeds a `Source` each; `Listening`, `Pipeline`, `ReflexListener`, `SessionCapture`, `Speaking` built per source over shared models; events and requests gain `source` (step 2) |
| DK-17 A device's audio goes to the NUC and no further but as `CN-1` item 3 allows | `SessionCapture` sends post-wake stretches only, under `stt_enabled` | The same `SessionCapture` per source; the relay holds frames in memory only (steps 2, 6) |
| DK-18 Reflexes and confirmations per device | `Reflexes` and `Confirmation` run on the face's one context | Per session, keyed by the event's `source` (step 3) |
| DK-19 The daemon renders, the device plays; hold per source; the scrub; the mouth | `Speaker` and `StreamSpeaker` render and play on the NUC's speaker through `FaceContext.audio` | `device_audio.py`: an `AudioBackend` whose `play` and `play_stream` send PCM chunks over the WebSocket; the hold goes out with `--source` (step 6) |
| DK-20 Barge-in on a device: `stop` drops the page's buffer | `hush` stops the NUC's playback | `hush` on a device session sends `stop`; the page drops its queue (steps 6, 8) |
| DK-21 Streamed, one line in flight, nothing kept | `StreamSpeaker` streams from `/v1/tts`; one request in flight (MV-11) | The device backend forwards chunks as they come and gates the next line on `played` (step 6) |
| DK-22 One page, four zones, tier colours, served fonts, CSP `default-src 'self'` | Nothing | `static/` with the fonts and licences (step 8); the CSP header on every response (step 5) |
| DK-23 Responsive layout | Nothing | CSS grid with one breakpoint (step 8) |
| DK-24 The Character CRT: eyes or Mother's circle, states, switches, lamps | The face draws eyes and Mother's circle in curses | Drawn in canvas/CSS from `state`, `reaction`, `tier` events; the phosphor only for Mother (step 8) |
| DK-25 Channel change that gates nothing | Nothing | A CSS animation on `decision`, `tier`, `state` events (step 8) |
| DK-26 The calculator panel: transcript, decisions, turns, indicators; nothing kept | The face's ticker, detail and summary panels, in curses | Drawn from `transcript`, `turn`, `decision`, `summary`, `server`, `fallback` events (step 8); `decision` published by the router (step 3) |
| DK-27 Measured telemetry: ping/pong RTT, NUC times beside the wire | EC-16, MO-12 and MV-10 timings exist on the face | `ping` every 5 s, RTT shown; the measured rows published as events (steps 6, 8) |
| DK-28 The projection: the map, the running view, Mother mode, confirming | The game screen exists in curses (`tree_game`, `face_mother`) | Drawn from `position`, `projection`, `skills`, `tier` events over the same tree JSON (step 8); the tree published once per connection (step 3) |
| DK-29 One model drawn by two screens; the page holds only what it draws | `autobot.agents.tree`, `tree_game` exist | The daemon publishes positions and panels; `deck.js` keeps no session logic (steps 3, 8) |
| DK-30 Response `content`: `text`, `table`, `image`, `page` | `Response` has `summary` and `detail` (text) | `Response.content` with four kinds; `text` built from `detail` for every agent; the weather agent's `table`; Mother told the kinds; the face reduces non-text kinds to one line (step 7) |
| DK-31 Images from `run/deck/<session>/`, served to that session only | Nothing | `scratch.py`; served under `/s/<session>/<name>` to the owning device; emptied at start and at the root (step 7) |
| DK-32 `page` only from the agent's `pages` list, `https`, private host; no camera on the deck | `AgentConfig` has no `pages`; the camera agent is on the map | `pages` (step 1); `projection.py` refuses others; the camera is left out of a device session's tree, skills and routes (step 7) |
| DK-33 The skills HUD = `FaceModel.skills`, tappable | `skills()` and the skills panel exist | `skills` events; a tap sends `say` of the skill's phrase as a text turn into the session (steps 3, 8) |
| DK-34 The face becomes a view of the room session read from `run/daemon.sock`; *daemon down* | `FaceScreen` runs `FaceModel` with the router | `face_mirror.py` builds the drawn model from events; the screen draws it; `state.py` gains *daemon down* (step 9) |
| DK-35 The Deck screen runs the daemon and keeps the device list | Nothing | `screens/deck.py` (step 10) |
| DK-36 Speech stays in the house on every added path | The listener and the face are offline but for the LAN | No Web Speech API; the daemon's log carries no audio, transcript or conversation (steps 3, 5, 8) |
| DK-37 HTTPS on the LAN only; Host and Origin checks; CSP; no CORS, no cookie; then the device check | The console's `ConsoleApp` has the shape on the server side | `web.py`: a pure `DeckApp.handle(method, path, headers, body, peer)` (step 5) |
| DK-38 `make deck-cert`: a local CA under `secrets/deck/`, names `branch.local`, `branch.lan`, the LAN address | Nothing | `deck/cert.py` runs `openssl`; refuses to overwrite; prints the CA certificate's path (step 5) |
| DK-39 `deck-up`, `deck-down`, `deck-status`, `deck-logs`, `deck-install`, `deck-cert`, NUC only, in the summary | The listener's `up`/`down`/`status`/`logs` exist | Six targets with `## ` comments (step 11) |
| DK-40 Tested without a browser, microphone, speaker or network | The TUI and agents are tested with fakes | `tests/daemon/`, `tests/deck/`, the listener's source tests on the WAV fixtures (every step) |
| DK-41 The real audio path is checked on the deck itself | `make echo-check` checks the room | The AEC, RTT and HOLD indicators and the measured rows (step 8). No new `make` target |
| DK-42 Nothing changes in the room until the face is moved; events keep their shape for readers without `source` | The face runs today | `source` is added, nothing removed (step 2); the face moves in step 9, last among the room's changes |

## 1. The shapes: configuration, `Launch` and `Response.content`

**Files:** modified `src/autobot/config.py`, `src/autobot/agents/base.py`, `src/autobot/agents/response.py`, `config/autobot.toml`; new `tests/test_config_deck.py`; modified `tests/agents/test_agent_response.py`.

- `config.py`:
  - `DeckConfig` with `port: int = 8443` and `hostnames: tuple[str, ...] = ("branch.local", "branch.lan")`, from a `[deck]` table; the port must be above 1023 and at most 65535 (a user unit binds no privileged port, DK-4).
  - `DeviceConfig` with `mac`, `label`, `person`, from `[[devices]]`. `normalise_mac(text)` lowers the case and strips `:`, `-` and `.`; two entries with one normalised MAC are a `ConfigError`. `Config.device(mac)` finds one by normalised MAC.
  - `AgentConfig.pages: tuple[str, ...] = ()`; each entry must parse as a URL with scheme `https` and a host that is a private address (`ipaddress.is_private`), a `.local` or `.lan` name, or one of `[deck] hostnames`. `pages` joins `_AGENT_KEYS`.
  - `parse_config` accepts `deck` and `devices` at the top level.
- `base.py`: `Launch` gains `device: str = "room"` and `person: str = ""` (the owner is the empty default, read as "the owner" where it is shown).
- `response.py`: a `Content` dataclass (`kind`, and the fields of DK-30's table as optional members: `lines`, `columns`, `rows`, `caption`, `name`, `alt`, `url`, `title`), `KINDS = ("text", "table", "image", "page")`, and `Response.content: tuple[Content, ...] = ()`. `Response.projection()` answers `content` when it is set and otherwise one `text` item built from `detail`, so every existing agent already produces `text`. `parse_model_response` reads an optional `"content"` list from the model's JSON, keeps items of a known kind with their fields and drops the rest; a `page` item from a model is always dropped (the list comes from the definition, DK-32).
- `config/autobot.toml`: a `[deck]` table with `port = 8443` and a comment on `hostnames`; a commented `[[devices]]` block saying the Deck screen writes these. The camera agent gains no `pages`.

**Done when:** `tests/test_config_deck.py` shows a `[deck]` port of 443 refused with one line, `[[devices]]` with `AA:BB:CC:DD:EE:FF` and `aa-bb-cc-dd-ee-ff` refused as a duplicate, `Config.device("aabbccddeeff")` finding the first, a `pages` entry with `http://` refused and one with `https://192.168.86.10/` accepted; `test_agent_response.py` shows a response with no `content` projecting as one `text` item of its detail lines, and a model answer carrying a `table` and an unknown kind keeping the table only. `make test`, `make lint` and `make typecheck` pass.

## 2. The listener hears every source

**Files:** modified `src/autobot/listener/service.py`, `src/autobot/listener/events.py`, `src/autobot/listener/control.py`, `src/autobot/listener/vad.py`, `src/autobot/listener/engines/openwakeword.py`; new `src/autobot/listener/sources.py`; new `tests/listener/test_sources.py`; modified `tests/listener/test_service.py`, `tests/listener/test_events.py`, `tests/listener/test_control.py`.

- `events.py`: every event dataclass gains `source: str = "room"`, written as `"source"` in every line (`turn` already has a `source` meaning the transcriber: that field is renamed `transcriber` in the line as well as the dataclass, and the face's reader is updated in step 9; until then the face does not read it). `SOURCE_ROOM = "room"`.
- `sources.py`: `SourcesServer` binds `run/listener.sources.sock` (mode 0600, the publisher's bind rules) and accepts connections without blocking. A connection's first line is `{"source": "<normalised mac>"}`; after it, raw frames of `frame_samples` int16 samples. Each connection becomes a `RemoteSource` with `read(timeout)` (the `FrameSource` protocol of `fanout.py`), fed by a reader thread into a bounded `Consumer`; a closed connection ends the source. A second connection naming a live source replaces it.
- `service.py`: `Pipeline`, `RecentAudio`, `Speaking`, `ReflexListener`, `SessionCapture` and `Listening` are gathered into a `Source` dataclass, built by `build_source(config, name, shared)` where `shared` holds the loaded models: the VAD's ONNX session (`SileroVad` gains a `with_shared_session` constructor and keeps its hidden state per instance), the openWakeWord sessions (`openwakeword.py` splits the model load from the per-stream buffers), and `shared_transcriber()`. The room's `Source` is built from the microphone as today; a device's is built when `SourcesServer` accepts it and dropped when it closes. The main loop drains each source's wake queue in turn and calls its `Listening.frame`; the acknowledgement (`AckPlayer`) is the room's only, and a device's `Source` gets none (the daemon speaks the acknowledgement to the device, step 6). Snapshots and `RecentAudio` stay the room's (the live monitor's). The drop report names each source.
- Requests: `hold S [source]`, `session keep ready|off [source]`, `session close [source]`; `answer_request` looks the source up and logs `request refused: no source <name>` when it is gone.
- `control.py`: `hold`, `session keep` and `session close` gain `--source` (default `room`), written as the request's last word.
- Tests: `test_sources.py` drives two `Source`s from the committed WAV fixtures through `Listening.frame`, one named `room` and one a MAC, and asserts every published line carries its `source`, that a hold on one leaves the other's wakes published, and that a reflex on one acts on that source's session only. `test_events.py` checks the `source` key and the `turn` line's `transcriber`. `test_control.py` checks the request text with and without `--source`.

**Done when:** on a fake fan-out of two sources the fixture `autobot.wav` wakes each source separately with `"source"` on each line; a `hold --source aabbccddeeff` request is taken and the room still wakes; the socket `run/listener.sources.sock` is created at mode 0600 in a temporary run directory and removed on stop; every existing listener test passes with `source: "room"` on its lines. `make test`, `make lint` and `make typecheck` pass.

## 3. The daemon: sessions, the socket, the control and the unit

**Files:** new `src/autobot/daemon/__init__.py`, `__main__.py`, `service.py`, `sessions.py`, `events.py`, `control.py`, `deploy/autobot-daemon.service`; modified `src/autobot/tui/face.py`, `src/autobot/tui/router.py`, `src/autobot/tui/runner.py`, `src/autobot/agents/core.py`; new `tests/daemon/daemon_fakes.py`, `tests/daemon/test_daemon_sessions.py`, `tests/daemon/test_daemon_events.py`, `tests/daemon/test_daemon_control.py`.

- `sessions.py`: `Session` wraps one `FaceModel` (built as `FaceModel.from_services` builds it, from a `DaemonServices` dataclass in `service.py` with the same seams the TUI's `Services` builds: the server client and watch, the embedder, the models, the hearing, the weather lookup, the launch) with a `key` (`room`, or a MAC), a `label`, a `person`, and an `audio` backend: the NUC's `SoundDeviceBackend` for the room, a `DeviceAudio` (step 6) for a device. `Sessions` holds them by key, ticks each on the daemon's loop, feeds each the listener's events whose `source` is its key, and ends a device session as idle when its page has been gone for `LEASE_SECONDS` (30 s, the listener's lease).
- `runner.py`: `listener_hold_argv`, `listener_session_keep_argv` and `listener_session_close_argv` take a `source` keyword (default `room`) and add `--source`. `FaceContext` gains `source: str = "room"` and passes it.
- `face.py`: `FaceModel` gains `publish: Callable[[dict], None] | None`; it calls it on every change a page or the face draws: `state`, `wake`, `reaction` (the name played, so the face's eyes play it, step 9), `summary` (the new line), `detail` (the panel's lines), `decision`, `position`, `skills`, `tier`, `projection`, `fallback`, `level`, `mark`, `reflex_status`. The router publishes `decision` with the agent, mode, cascade tier, confidence and the time the decision took. Each event is a plain dict; `events.py` adds `session` and `at` and writes the line.
- `router.py`: the `Launch` gets `device` and `person` from the context. `core.py`: Mother's system prompt gains one sentence naming who she is talking with, from the `Launch`, when `person` is set.
- `events.py`: `DaemonPublisher` with the listener's socket rules on `run/daemon.sock` (mode 0600, no backlog, a slow reader dropped), and `AlreadyRunningError` when the socket answers. `tree` is published to each new reader once: the agent tree as `autobot.agents.tree.build_tree` lays it out, so the page and the face draw one model (DK-29).
- `service.py`: `run(config, stop)`: `require_nuc`; the publisher; the listener's `EventStream` (`autobot.tui.monitor.EventStream`, reading `run/listener.sock`); the room session; the web server (step 5) started on a thread; the loop ticking every 50 ms: poll the listener, feed sessions, tick sessions, tick the watcher, publish. `log()` writes one line per connection and per request, carrying no audio, transcript or conversation (DK-36). Exit statuses as the listener's: 2 for configuration, the wrong host, a socket in use, a missing certificate; 1 for an audio device fault.
- `control.py`: `up`, `down`, `status`, `logs`, `install`, `uninstall`, `enable`, `disable` with the listener's two modes, `run/daemon.pid`, `run/daemon.log`, `UNIT_NAME = "autobot-daemon.service"`, and the ready line `deck: serving https://<hostname>:<port>`. `status` adds the address, the sessions open and the devices connected, read from a `GET /status` on loopback (step 5) when the daemon runs.
- `deploy/autobot-daemon.service`: the listener's template with the daemon's description, `ExecStart=@REPO_ROOT@/.venv/bin/python -m autobot.daemon`, `After=autobot-listener.service`, the log appended to `run/daemon.log`, and the same restart rules.
- `daemon_fakes.py`: a fake listener event source, a fake clock, a fake runner recording the `control` commands, the agents' fakes from `tests/agents/agent_fakes.py`, the server fakes from `tests/server/server_fakes.py`.

**Done when:** a test feeds a `wake` with `source: "aabbccddeeff"` and one with `source: "room"` into `Sessions` and shows two sessions standing at the agents' level at once, each publishing `state` lines naming its own `session`; a `turn` of `time` on the device session starts the time agent with a `Launch` whose `person` is the device's and leaves the room idle; a `reflex` with the device's source cancels the device's session only, and the fake runner saw `session close --source aabbccddeeff`; `DaemonPublisher` in a temporary directory sends `tree` to a new reader and drops a reader whose socket is full; `control up` in foreground mode writes `run/daemon.pid` and waits for the ready line in `run/daemon.log` (tested as the listener's control is). `make test`, `make lint` and `make typecheck` pass.

## 4. The device gate

**Files:** new `src/autobot/daemon/neighbours.py`, `src/autobot/daemon/devices.py`; new `tests/daemon/test_daemon_devices.py`.

- `neighbours.py`: `NeighbourTable` protocol with `mac_of(address) -> str | None`; `IpNeigh` runs `ip -json neigh show` (IPv4 and IPv6 in one call) and parses `lladdr`; a fake in the tests. An address with no entry answers `None`.
- `devices.py`: `DeviceGate(config, neighbours, clock)` with `check(peer_address, user_agent) -> Admitted | Refused`. `Admitted` carries the `DeviceConfig`. `Refused` carries the MAC seen (or `unknown` for no neighbour entry) and is recorded in `seen`, in memory only, with the time and the browser's reported name, newest first, one entry per MAC. `approved()` lists the configured devices. The refusal page is one HTML page: "This device is not approved", the MAC it was seen as, and that the owner approves it on the Deck screen. The gate reads the configuration the daemon holds; `reload(config)` takes a new one (the Deck screen's approval is read at the next connection, step 10).

**Done when:** tests show a peer whose fake neighbour entry is a listed MAC admitted whatever the case or separator of the configured `mac`, an unlisted MAC refused with a page naming it, a peer with no entry refused with `unknown`, and the seen list holding the refused MAC once after two refusals, with the later time. `make test`, `make lint` and `make typecheck` pass.

## 5. HTTPS, the WebSocket and the certificate

**Files:** new `src/autobot/daemon/web.py`, `src/autobot/daemon/websocket.py`, `src/autobot/daemon/tls.py`, `src/autobot/deck/__init__.py`, `src/autobot/deck/cert.py`; new `tests/daemon/test_daemon_web.py`, `tests/daemon/test_daemon_websocket.py`, `tests/deck/test_deck_cert.py`.

- `web.py`: `DeckApp.handle(method, path, headers, body, peer) -> Response`, one pure function as the console's, checking in order: `Host` in `<hostname>:<port>` for each of `[deck] hostnames` and the NUC's LAN address, else `403`; for a WebSocket upgrade or any method but `GET`, `Origin` equal to `https://<one of those>`, else `403`; then the device gate (`403` with the refusal page); then the routes: `GET /` the page, `GET /static/...` the files with their types, `GET /s/<session>/<name>` a scratch image for the owning device only (step 7), `GET /ws` the upgrade (answered as a `Response` with status `101` and the handshake headers; the handler then hands the socket to `websocket.py`), `GET /status` on loopback only (the sessions open and the devices connected, for `control status`). Every response carries `Content-Security-Policy: default-src 'self'`, `Cache-Control: no-store` on the page, no CORS header and no `Set-Cookie`. One log line per request: method, path, status, seconds.
- `websocket.py`: the RFC 6455 handshake (`Sec-WebSocket-Accept`), frame parsing and writing for text, binary, ping, pong and close, masked client frames, fragmentation refused with a close; `WebSocketConnection.send_json`, `send_binary`, `receive() -> Message | None` on a thread per connection, bounded outgoing queue. Pure framing functions (`parse_frame`, `build_frame`, `accept_key`) are what the tests drive.
- `tls.py`: `serve(app, config, bind_addresses)` builds a `ThreadingHTTPServer` on `[deck] port` for each of the NUC's LAN address and `127.0.0.1` (found through `socket.getaddrinfo` on the hostname and the interfaces `ip -json addr` lists; never `0.0.0.0`), wraps it with an `ssl.SSLContext` loading `secrets/deck/server.crt` and `secrets/deck/server.key`, and refuses to start when either is missing with the line `no deck certificate: run 'make deck-cert' first`. The handler reads the body up to a cap, calls `app.handle`, and on `101` hands the socket to the WebSocket connection. No plain HTTP port is opened.
- `deck/cert.py` (`python -m autobot.deck.cert`): refuses off the NUC; refuses when `secrets/deck/ca.crt` exists; makes `secrets/deck/` at mode 0700; runs `openssl` (`genpkey`, `req -x509` for the authority, `req -new` and `x509 -req -CA` with a `subjectAltName` extension file naming `branch.local`, `branch.lan` and the NUC's LAN address) with keys written at mode 0600; prints `ca.crt`'s path and never a key. The `openssl` command lines are built by a pure function the tests check.

**Done when:** `test_daemon_web.py` drives `DeckApp.handle` with a fake gate and shows: a wrong `Host` is `403`; a `GET /` from a listed MAC is `200` with the CSP and no cookie; an unlisted MAC gets the refusal page naming its MAC; an upgrade with a wrong `Origin` is `403`; a `POST` to any path is `405`; `/status` from the LAN address is `404` and from `127.0.0.1` is `200` JSON. `test_daemon_websocket.py` round-trips a masked text frame, a binary frame of 2,560 bytes and a ping. `test_deck_cert.py` checks the command lines name both hostnames and the address and that an existing `ca.crt` is refused with one line, with a fake `openssl`. No test opens a port. `make test`, `make lint` and `make typecheck` pass.

## 6. The audio relay and speech to a device

**Files:** new `src/autobot/daemon/relay.py`, `src/autobot/daemon/device_audio.py`; modified `src/autobot/daemon/sessions.py`, `src/autobot/agents/speech.py`, `src/autobot/agents/server_voice.py`, `src/autobot/tui/face.py`; new `tests/daemon/test_daemon_relay.py`, `tests/daemon/test_daemon_speech.py`.

- `relay.py`: `SourceLink` opens one connection to `run/listener.sources.sock` per capturing device, writes the header line, then each binary WebSocket message as one frame (a message not of `frame_samples * 2` bytes is dropped and counted); it closes the connection on `mic off`, on the page's close, and on takeover. The daemon stamps arrival and keeps nothing: frames are written and forgotten.
- `device_audio.py`: `DeviceAudio` implements the `AudioBackend` protocol the `FaceContext` plays through (`query_devices`, `play`, `play_stream`, `stop_playback`, with a fake device list so `resolve_device` resolves): `play(clip)` sends a `speech` event (line, persona, sample rate, hold seconds) then the clip's PCM in chunks of 4,096 samples, then `speech-end`; `play_stream(buffer)` forwards chunks as the `StreamBuffer` fills, from a thread, then `speech-end`. `playing` stays true until the page's `played` arrives or a timeout of the hold's length passes; `stop_playback` sends `stop`. Only one line is sent at a time: the next `play` waits in the backend's queue until `played` (DK-21). The `Mouth` follows the samples as they are sent, and the page's own mouth follows what it plays.
- `sessions.py`: the device session's `Speaker` holds the listener's source (`hold --source <mac>`, step 3) for the clip's length plus the tail, and releases on `played`. On `tap`, the session begins as on a wake: `FaceModel._wake` is called with the first wake phrase and the room's acknowledgement text is spoken to the device in `reflex`'s voice (WW-8); the acknowledgement clip is rendered once by the daemon's `Voice`. `played` carries the measured duration, kept as the device's last playback figure. `ping` every 5 s and `pong` give the RTT, published as `rtt`. The measured rows of EC-16, MO-12 and MV-10 (`reflex_status`, `FIRST_WORD`, `voice:` lines) are published as `measure` events with the NUC's figure, and the page adds the RTT beside them.
- `speech.py` and `server_voice.py`: no change in behaviour; `held` and the hold calls go through `face.hold`, which now carries the source. A sentence of Mother's streamed from `/v1/tts` is sent to the device at 24,000 Hz, piper's at 22,050 Hz, each named in its `speech` event.
- `face.py`: `hush` on a device session calls `stop_playback` (which sends `stop`) and clears the queue, within the same frame; the page's drop is what lands inside EC-16's 1.0 s.

**Done when:** `test_daemon_relay.py` shows a binary message of 2,560 bytes written to a fake sources socket as one frame after the header line, a 2,000-byte message dropped and counted, and `mic off` closing the connection; `test_daemon_speech.py` shows a `Speaker` on a device session sending `speech`, three PCM chunks and `speech-end`, the fake runner seeing `hold --seconds <n> --source aabbccddeeff`, a second `Speaker` waiting until the fake page answers `played`, and a `quiet` reflex sending `stop` with the queued line never sent. `make test`, `make lint` and `make typecheck` pass.

## 7. The projection contract

**Files:** new `src/autobot/daemon/projection.py`, `src/autobot/daemon/scratch.py`; modified `src/autobot/tui/face.py`, `src/autobot/agents/weather.py`, `src/autobot/agents/core.py`, `src/autobot/agents/tree.py` (a `without` filter), `src/autobot/tui/router.py`; new `tests/daemon/test_daemon_projection.py`.

- `projection.py`: `project(response, definition, session) -> list[dict]` turns `Response.projection()` into the `projection` event's items: `text` and `table` pass through; `image` is admitted only when `run/deck/<session>/<name>` exists and is a regular file, and is given its URL `/s/<session>/<name>`; `page` is admitted only when its URL stands in `definition.pages` (already `https` and private, step 1), else dropped with one detail line `projection: <kind> refused: <reason>`.
- `scratch.py`: `Scratch(run_dir)` makes `run/deck/<session>/` on demand, removes it when the session returns to the root, and empties `run/deck/` when the daemon starts. `FaceContext.scratch_dir` gives an agent the directory to write an image into. The web route serves a file from it to the session's own device only (`web.py`, step 5).
- `face.py`: `respond` publishes `projection` beside laying out the detail. The face (step 9) draws `text` and reduces each other kind to `[image: <alt>]`, `[table: <caption>]` or `[page: <title>]`.
- `weather.py`: the forecast's response carries a `table` item (`columns` day, high, low, condition; `rows` the days) beside its `detail`.
- `core.py`: Mother's prompt is told that `content` may carry `text` and `table` items in the JSON shape; her code passes `parse_model_response`'s content through.
- The camera off the deck: `Sessions` builds a device session's tree, skills and routes with the camera agent filtered out (`tree.build_tree(..., without={"camera"})`, and the router's agents mapping without it), so a device never routes to it; the room session keeps it.

**Done when:** tests show a response with an `image` whose file is in the session's scratch projected with its `/s/<session>/<name>` URL and the same request from another session refused by the web route with `404`; a `page` not in `pages` dropped with the detail line; the scratch directory removed when the session returns to the root; the forecast's response carrying a `table` with one row per day; the device session's `tree` event without the camera node and the room's with it. `make test`, `make lint` and `make typecheck` pass.

## 8. The page: four zones, the worklet and the fonts

**Files:** new `src/autobot/deck/static/index.html`, `deck.css`, `deck.js`, `capture-worklet.js`, `fonts/` (Michroma, IBM Plex Mono, DSEG7 Classic, each `.woff2` with its OFL licence beside it), `src/autobot/deck/frames.py`; new `tests/deck/test_deck_frames.py`, `tests/deck/test_deck_page.py`.

- `index.html`: one page, the four zones as sections (`#crt`, `#calculator`, `#projection`, `#hud`), no inline script, no external reference; a `<noscript>` line.
- `deck.css`: the console's bezel, switches and lamps; tier colours as variables `--t1: #e8501c`, `--t2: #0f9d6b`, `--t3: #1f5fd6`; the `.crt` phosphor class applied only while `persona == mother`; the channel-change keyframes (static, roll, fade, under 700 ms); the layout: a two-column grid above 900 px, a stack below with the calculator folding to its indicator row on tap and the HUD as a drawer.
- `capture-worklet.js`: an `AudioWorkletProcessor` that takes Chrome's float frames at the context rate, resamples by linear interpolation to 16 kHz, converts to int16, and posts one 1,280-sample frame at a time.
- `deck.js`: opens `wss://<host>/ws` after load; the microphone switch calls `getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}})`, reads `getSettings().echoCancellation` for the AEC lamp, and sends `mic`; stops on `visibilitychange` hidden and on the switch; a tap on the CRT sends `tap`; a tap on a skill sends `say` with its phrase; `played` after each line with the measured duration; `pong` for `ping`. Playback: one `AudioContext`, each `speech` event opening a queue, each binary chunk decoded into an `AudioBuffer` at the event's sample rate and scheduled back to back, `speech-end` closing it, `stop` cancelling every scheduled source and clearing the queue. Drawing: the eyes and Mother's circle on a canvas from `state`, `reaction` and `tier`; the calculator from `transcript`, `turn`, `decision`, `summary`, `server`, `fallback`, `rtt`, `measure`; the projection from `tree`, `position`, `projection`, `skills`; the takeover notice on a `taken-over` event. It holds only what it draws. No `SpeechRecognition`, no `speechSynthesis`.
- `frames.py`: the worklet's conversion written once in Python (`resample_linear`, `to_int16`, `frames_of`), the reference the JavaScript follows; its constants (`16000`, `1280`) are the ones `deck.js` reads from a `data-` attribute the page carries from `[audio]`.
- Tests: `test_deck_frames.py` runs the Python conversion on `tests/fixtures/audio/autobot.wav` upsampled to 48 kHz and shows the frames wake the `text_match` detector through `Pipeline.process` as the original does; `test_deck_page.py` reads the static files and asserts no `http://` or `https://` reference to any host, no `SpeechRecognition` or `speechSynthesis`, every font file has a licence beside it, and the files `web.py` serves all exist with the right types.

**Done when:** the two tests pass; on the NUC, with the daemon up and the authority trusted, `https://branch.local:8443` on a desktop shows the CRT above the calculator on the left and the projection with the map on the right, on a phone the stack; tapping the microphone switch lights MIC and AEC, saying the wake phrase pops it in the transcript and the CRT goes to *listening*, "time" moves the protagonist to the time node with a channel change and the device speaks the time; `autobot stop talking` over Mother's speech silences the device. `make test`, `make lint` and `make typecheck` pass.

## 9. The face as a client of the daemon

**Files:** new `src/autobot/tui/face_mirror.py`; modified `src/autobot/tui/screens/face.py`, `src/autobot/tui/state.py`, `src/autobot/tui/app.py`, `src/autobot/tui/screens/main.py`; new `tests/tui/test_tui_face_mirror.py`; modified `tests/tui/test_tui_face_screen.py`, `tests/tui/test_tui_state.py`.

- `face_mirror.py`: `FaceMirror` reads `run/daemon.sock` through an `EventStream` and `run/listener.sock` for `level` lines of source `room`, and builds what the screen draws: the ticker (fed `transcript`, `wake`, `turn` of the room), the eyes (`Eyes` played by `reaction` events), the mouth (following `speech` and `speech-end`), the summary and detail lines, the position, the skills, the reflex status lines, the mark, Mother's narrative and content, the server state, and `daemon_down`. It runs no router, agent, speaker or capture, and opens no audio device. Its microphone meter is a `MicMeter` without a capture, fed `level` lines (FS-4 as EC-2 amends it).
- `screens/face.py`: draws the mirror in place of the model; the header's right says `daemon down` when the daemon's socket is not connected, beside the listener's `down`; the keys and the layout are unchanged. The `prepare` of the echo and `require_nuc` for the voice go: the face opens nothing.
- `state.py`: `State.DAEMON_DOWN = "daemon down"`, after *listener down* in precedence, with its sentence and badge; `listener_state` takes `daemon_running`. `app.py` polls `python -m autobot.daemon.control status` as it polls the listener's (`runner.daemon_status_argv`), and the main screen's state shows *daemon down*.
- The face's reading of a `turn` line uses `transcriber` where it read `source` (step 2).

**Done when:** `test_tui_face_mirror.py` feeds the daemon lines a session publishes (recorded from step 3's tests) and shows the ticker, the summary, the position and the skills matching them, and `daemon_down` true when the fake stream is disconnected; `test_tui_face_screen.py` draws the face at 72×22 and 120×40 from a mirror and shows `daemon down` in the header when the stream is down and the same panels as before when it is up; `test_tui_state.py` shows *daemon down* when a model is installed, the listener runs and the daemon does not. On the NUC, `make launch`, Tab, with `make deck-up` run, shows the room session as before. `make test`, `make lint` and `make typecheck` pass.

## 10. The Deck screen

**Files:** new `src/autobot/tui/screens/deck.py`; modified `src/autobot/tui/screens/main.py`, `src/autobot/tui/runner.py`, `src/autobot/tui/config_edit.py` (array-of-tables append and remove for `[[devices]]`, if `ConfigStore` lacks it); new `tests/tui/test_tui_deck_screen.py`.

- `DeckScreen(MenuView)`, entered from the main menu after Service: facts (daemon running or not, the address `https://<first hostname>:<port>`, the authority certificate's path `secrets/deck/ca.crt` and whether it exists), the menu (Start, Stop, Status, Install the unit, Approve a seen device, Edit a device, Remove a device), and a panel listing the approved devices (`label`, `person`, `mac`) and, under them, the seen devices the daemon has refused (read from `GET /status`'s `seen` list, through `python -m autobot.daemon.control status --json`). Approve asks for the label and the person with `app.prompt` and writes one `[[devices]]` entry; Edit and Remove change or drop one; every write goes through `ConfigStore` to `config/autobot.toml` and nothing else. The daemon is run only through `python -m autobot.daemon.control` (`runner.daemon_control_argv`). The daemon re-reads the device list on `SIGHUP`, which `control reload` sends after a write (a `reload` subcommand added to `control.py`). Nothing here prints a key.
- `main.py`: the menu entry `Deck` with the hint "Run the daemon; approve and label the household's devices".

**Done when:** `test_tui_deck_screen.py` drives the screen with a fake runner answering a status with one seen device and shows Approve writing `[[devices]]` with the typed label and person, the comments of the file kept, Remove dropping it, and the Start entry running `python -m autobot.daemon.control up`; the main menu's frame shows `Deck` under `Service`. `make test`, `make lint` and `make typecheck` pass.

## 11. Runtime control

**Files:** modified `Makefile`.

- `deck-up`, `deck-down`, `deck-status`, `deck-logs` (with `FOLLOW=1`), `deck-install` and `deck-cert`, each a block between `# ---` rules with a `## ` comment, each running `python -m autobot.daemon.control <action>` or `python -m autobot.deck.cert`, each refusing off the NUC through the control module's `require_nuc` with the `make audio-check` wording.
- `make launch`'s comment names the Deck screen among the settings screens.

**Done when:** a bare `make` lists the six targets with their summaries; off the NUC each prints the one-line refusal and exits 1; on the NUC `make deck-cert` prints `secrets/deck/ca.crt`, `make deck-up` prints the ready line with the address, `make deck-status` lists the sessions and devices, `make deck-logs FOLLOW=1` follows `run/daemon.log`. `make test`, `make lint` and `make typecheck` pass.

## 12. Choices the spec leaves open

1. **The face's logic modules stay where they are.** `autobot.tui.face`, `router`, `reflex_actions`, `tree_game` and the speakers draw nothing and are what the daemon runs; the daemon imports them, and the agents keep importing `autobot.tui.face`. Moving them under `autobot.daemon` would touch every agent for a rename and change no behaviour; it can be a later tidy.
2. **The WebSocket is written by hand** (`websocket.py`), as DK-4 allows no framework: a handshake and five frame kinds are a few hundred lines, tested as pure functions.
3. **The certificate is made with the `openssl` command**, run by `python -m autobot.deck.cert`, because the standard library makes no X.509 and the project adds no dependency for a once-only step; Ubuntu ships `openssl`.
4. **The neighbour table is `ip -json neigh show`**, parsed from JSON rather than text, so a format change in `ip` is caught by a parse error, not a wrong MAC.
5. **The bind is each LAN address and loopback by name**, found from `ip -json addr`, never `0.0.0.0` (DK-37).
6. **The sources socket protocol** is one JSON header line, then raw int16 frames of `frame_samples` samples, so the listener hears a device exactly as it hears the AIRHUG and needs no parser beyond the header.
7. **The daemon's publisher is its own small class** rather than an import of `autobot.listener.events`, so the daemon never imports the listener (DK-5); the two share their rules, not their code.
8. **Snapshots and `RecentAudio` stay the room's.** The live monitor is the studio's, which records the owner's voice at the NUC (TS-5); a device's audio is never written, so it is never held for a snapshot either.
9. **A device gets no listener acknowledgement**: the listener's `AckPlayer` plays on the NUC's speaker, which is the room's. The daemon speaks the same `[ack] text` to the device in the `reflex` persona on its wake, so WW-8 holds on the device.
10. **The echo agent on a device** records from the frames the device streams (the relay copies them into the session's `Capture` while the echo records) and plays the recording back to the device; nothing of it is written.
11. **Skill taps are a text turn**: `say` with the skill's phrase is fed to the session as a `turn` line of source `deck`, so a tap goes through the same reflex matching, keyword check and cascade a word does (DK-33) and no second path exists.
12. **The device list reloads on `SIGHUP`**, sent by `control reload` after the Deck screen writes, so an approval takes effect without restarting the daemon.
13. **The segmented face is DSEG7 Classic** (OFL), committed as the console's Michroma was; IBM Plex Mono and Michroma likewise. The CSS names a system monospace after each, so a missing file degrades the look and not the page.
14. **The telemetry's `measure` events** carry the rows the face already measures (`reflex_status`, `FIRST_WORD`, `voice:`), so the deck invents no budget (DK-27).
15. **The TUI keeps its own `/health` poll** for the header badge on every screen; the face's SERVER indicator reads the daemon's `server` events. One more poll every five seconds costs nothing and keeps the settings screens independent of the daemon.
16. **The daemon's loop runs at 50 ms**, the WebSocket connections and the HTTP server on threads feeding queues; the `FaceModel`s are ticked on the loop only, as the TUI ticks one per frame, so no session logic runs on two threads.

## 13. Out of scope

- Authentication, memory per person, per-person spend caps (DK-12, DK-10, DK-11).
- Content kinds beyond the four, maps and diagrams among them (DK-30).
- Typed commands, a keypad, a web manifest (the spec's "Not in this spec").
- Cameras on the deck (DK-32).
- Changes to the inference server or its console.
- Moving the face's logic modules out of `autobot.tui` (choice 1).
- A 443→8443 redirect on the NUC (DK-4).
- The documents the spec lists under its own "Changes needed elsewhere"; they are repeated below where this plan adds to them.

## Settled without asking

- **Derived (DK-4).** The port is 8443 and the unit is a plain user unit; no capability is granted.
- **Derived (DK-5, TS-10).** The daemon reaches the listener only through `python -m autobot.listener.control` and the two sockets; it never imports `autobot.listener.service`.
- **Derived (DK-16, `CN-1`).** No VAD, detector or transcriber runs in the daemon or the page; the relay forwards frames.
- **Derived (DK-32).** The camera agent is filtered out of a device session's tree, skills and router and left in the room's.
- **Derived (DK-38, `AGENTS.md`).** `secrets/deck/` is under the git-ignored `secrets/`; the cert command prints the authority's certificate path only.
- **Derived (DK-42).** The listener gains `source` without removing anything; the face is moved last among the room's changes.
- **Default.** The `turn` line's existing `source` (the transcriber) is renamed `transcriber`, because DK-16 gives `source` to every event with one meaning; the face is the only reader and is updated in the same work.
- **Default.** `Launch.person` is empty for the room and read as the owner, since the owner's name is nowhere in the configuration and `[host]` is the only table about the NUC.
- **Default.** `[deck] hostnames` defaults to `branch.local` and `branch.lan` (DK-38's names), so the Host check and the certificate agree without a second setting.

## Changes needed elsewhere

- **docs/context/SCHEMA.md.** Beside what the spec lists: the `turn` line's `source` becomes `transcriber`; the sources socket's header line; the daemon's `measure`, `rtt`, `reaction`, `tree` and `taken-over` events; `control reload`.
- **docs/specs/active/wake-word-listener-SPEC.md.** The `turn` field rename, and that the acknowledgement plays for the room's source only.
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-14: the `turn` line's transcriber field is `transcriber`.
- **AGENTS.md.** Beside what the spec lists: `make deck-cert` runs `openssl`; `control reload`; the `turn` field rename.
- **CHANGELOG.md.** Under Unreleased, the field rename as a Changed entry beside the spec's Added entries.

## Open Questions

- **Frame rate of the daemon's loop versus the listener's lease.** The listener's lease is 30 s and the router renews it every 10 s per session; with several device sessions the daemon runs several `control session keep` subprocesses every 10 s. Should the daemon batch the keeps into one request file, or is one subprocess per session fine for a handful of devices? Recommended: one per session, because the request directory already takes any number of files and a batch would be a new request shape in the listener for a cost that is a few processes a minute.
