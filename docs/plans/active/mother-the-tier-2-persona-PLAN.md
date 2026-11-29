---
parent: docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
type: plan
title: Mother, the Tier 2 persona
authority: prescriptive
status: active
steps:
  total: 11
  completed: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
  current: 12
  status:
    1: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:35:22Z" }
    2: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:35:22Z" }
    3: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:40:32Z" }
    5: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:45:00Z" }
    4: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:52:49Z" }
    6: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T14:57:59Z" }
    7: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T15:02:56Z" }
    8: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T15:10:29Z" }
    9: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T15:13:53Z" }
    10: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T15:17:51Z" }
    11: { state: "completed", written: "schiele/mother-the-tier-2-persona-plan-all-eleven-steps", at: "2026-11-29T15:21:59Z" }
describes:
  - config/autobot.toml
  - src/autobot/config.py
  - src/autobot/fetch_models.py
  - src/autobot/listener/ack.py
  - src/autobot/listener/events.py
  - src/autobot/listener/service.py
  - src/autobot/agents/personas.py
  - src/autobot/agents/speech.py
  - src/autobot/agents/core.py
  - src/autobot/agents/registry.py
  - src/autobot/agents/tree.py
  - src/autobot/tui/face.py
  - src/autobot/tui/face_voice.py
  - src/autobot/tui/face_mother.py
  - src/autobot/tui/app.py
  - src/autobot/tui/router.py
  - src/autobot/tui/tree_game.py
  - src/autobot/tui/themes.py
  - src/autobot/tui/ui.py
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/agent_edit.py
  - src/autobot/tui/screens/agent_editor.py
  - src/autobot/tui/config_edit.py
  - src/autobot/echo_check.py
  - tests/fixtures/audio/synthesise.py
  - tests/fixtures/audio/echo-check.wav
  - tests/fixtures/audio/echo-check-mother.wav
  - server/src/autobot_server/console/nuc_config.py
  - server/src/autobot_server/console/render.py
  - server/src/autobot_server/console/playground.py
  - server/src/autobot_server/console/screens.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/console/static/index.html
  - server/src/autobot_server/console/static/console.css
  - server/src/autobot_server/console/static/console.js
  - server/src/autobot_server/console/static/michroma.woff2
  - tests/test_config.py
  - tests/test_config_agents.py
  - tests/test_fetch_models.py
  - tests/test_echo_check.py
  - tests/test_console_rendering.py
  - tests/agents/test_agent_personas.py
  - tests/agents/test_agent_core.py
  - tests/agents/test_agent_tree.py
  - tests/listener/test_events.py
  - tests/tui/test_tui_face_voice.py
  - tests/tui/test_tui_face_mother.py
  - tests/tui/test_tui_router.py
  - tests/tui/test_tui_tree_game.py
  - tests/tui/test_tui_themes.py
  - tests/tui/test_tui_agent_edit.py
provenance:
  - run: schiele/0239
    at: 2026-11-29T14:13:00.602Z
    mode: create
  - run: schiele/0240
    at: 2026-11-29T14:17:40.439Z
    mode: revise
  - run: schiele/0243
    at: 2026-11-29T14:22:01.657Z
    mode: revise
  - written: schiele/mother-the-tier-2-persona-plan-all-eleven-steps
    at: 2026-11-29T14:35:22Z
    mode: revise
---

# Mother, the Tier 2 persona — Implementation Plan

Implements the Mother: the Tier 2 persona and the control boundary spec (`docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md`).

Nothing of it is built yet. The core agent is still named `core` (`AGENT_CORE` in `config.py`, `nuc_config.py` and `render.py`). Its prompt calls it autobot. There is no `[voices]` table: the face's `Voice` renders every line in `[ack].voice`, its cache is keyed by text alone, and piper is loaded again for each line. The tree draws `core` as an ordinary node on the agents' level, under a default edge labelled `(anything else)`. The game screen marks an edge `tier N`. The steps below run in dependency order: configuration first, then the voices, then Mother's behaviour, then what is drawn.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| MO-1 Mother on every surface | The agent is `core` everywhere: config, registry, tree, editor, console and log lines. | Rename it to `mother` on every surface. "core agent" stays as the name of the role, so `[server] core_listen_seconds` keeps its name (steps 1, 4, 6, 11). |
| MO-2 autobot is Tier 1, Mother is Tier 2 | Prompts and `registry.py` call the core agent "autobot himself". | Rewrite the texts that describe her. Cascade tier 3 keeps its own wording (steps 1, 4). |
| MO-3 She introduces herself as Mother | `CORE_PROMPT` says "You are autobot". | A new prompt in `config.py` and `config/autobot.toml` (step 1). |
| MO-4 Tier vs cascade tier | `Game.tier_mark` writes `tier 2`, the router's detail lines write "tier", and `[server] tier2_threshold` is commented as "tier 2". | The game mark and the router's lines say `cascade tier N`. The config comments are reworded (steps 1, 4). |
| MO-5 `[voices]` table | Only `[ack] voice` exists. | `VoicesConfig`, with its refusals. `[ack] voice` is removed (step 1). |
| MO-6 Agent field `voice` | Not in `_AGENT_KEYS`. | Add the field, default `reflex`, refused when `[voices]` does not name it. The editor shows it as a choice (steps 1, 9). |
| MO-7 Who speaks in which voice | One voice for every line. | A persona on every `Speaker`. `personas.py` decides it for each speaker (steps 3, 4). |
| MO-8 No borrowed voice | Fetch gets `[ack] voice` only. A failed render is already shown and not spoken. | Fetch every persona's voice. A render failure stays per persona, with no fallback to another voice (steps 2, 3). |
| MO-9 Piper is her fallback voice | Not applicable yet. | No change: `[voices] mother` is the only voice she has in this spec (covered by step 1). |
| MO-10 No preamble, no extra call | Core adds a "Thinking..." summary line, which is shown and not spoken, and no extra request. | Implemented (no change) for speech and network. The tier cues are added in steps 4, 8 and 11. |
| MO-11 Face marks the tier | Plain node. The "answered by the … model" line exists. | Draw her in Tier 2's colour, with a CRT character panel and a mainframe view. Add a "reached by" detail line (steps 4, 7, 8). |
| MO-12 First word within 2.0 s | Only the time to the first token is shown. | `latency_ms` on `turn` and `transcript` events. Measure the time to her first spoken word and add an over-budget line. The budget and the pause before a later turn are read from `[timing]`. Preload both voices when the face opens (steps 1, 3, 4, 5). |
| MO-13 No earcon | Nothing plays before she speaks. | Implemented (no change) |
| MO-14 `mother` command | No route. `ROUTE_AGENTS` holds `core`. | A `[[routes]]` entry `mother` placed first. Her first turn is the whole utterance after the wake phrase. Saying "mother" alone opens her session silently (steps 1, 4). |
| MO-15 Server away, `mother` still works | Route launches bypass the fall-through gate. Her chain already passes over `local`. | Add a test that the route launches her with the server away and that Gemini answers in her voice (step 4). |
| MO-16 Barge-in while she speaks | EC-5/8/10–13/15 are already built into `core.py` and the router. Spoken `cancel` already returns to the agents' level. | Only the reflex-voice part is new: reflex questions and asides during her session speak as `reflex` (step 3). |
| MO-17 The look | No tier colours, no CRT anywhere. | Tier and CRT theme roles. The console's grid, tier colours and CRT panel (steps 7, 11). |
| MO-18 Surfaces | No mapping of the tier colours. The console says "core agent". | Curses mapping T1 yellow, T2 green, T3 blue. CRT green-on-black in every theme. The console screens are titled Mother, and Michroma is served by the console (steps 7, 8, 11). |
| MO-19 Her register | The register lives in the prompt only. | The new prompt sets it (step 1). |
| MO-20 Echo check in every voice | `echo-check.wav` is Joe's voice only. | One fixture per persona, played and reported per persona (step 10). |
| MO-21 Logic tested headless | Not applicable yet. | Persona resolution, the per-speaker voice, the route, the tier mark, the timing, the circle raster and the mainframe layout all go in modules that do no drawing, each with tests using fakes (every step). |
| MO-22 Nothing moves speech | Piper runs on the NUC. | Implemented (no change). Each step is checked against `CN-1`, `CN-2` and TS-5. |
| MO-23 Boss at the end of the map | `core` sits on the agents' level. | A boss node on a third level, reached by the `mother` edge and the default edge (step 6). |
| MO-24 Mother mode | `level_view` shows the agent's running view inside the panel. | Full-screen Mother mode after the walk to her node, and back to the map when she ends (step 8). |
| MO-25 CRT circle character | autobot's eyes and mouth meter. | A circle with a concentric circular meter, drawn as a scan-lined raster (step 8). |
| MO-26 Mainframe agent view | Not applicable yet. | Transcript on the left, content in the main area, a printout style made from layout and characters (step 8). |
| MO-27 She controls her view | AG-4 summary and detail. | Her prompt asks for a narrative to speak and content to show, carried in AG-4's two parts (steps 1, 8). |

## 1. Configuration: personas, the `voice` field and Mother

**Files:** modified `src/autobot/config.py`, `config/autobot.toml`, `tests/test_config.py`, `tests/test_config_agents.py`.

- Add `VoicesConfig`, a mapping of persona to piper voice, with the constants `PERSONA_REFLEX = "reflex"` and `PERSONA_MOTHER = "mother"`.
  - A voice must match `<ll>_<CC>-<name>-<quality>`.
  - The loader refuses a missing `reflex` or `mother` entry, and two personas with the same voice. Each refusal is one line.
  - With no `[voices]` table, the defaults are `reflex = en_US-joe-medium` and `mother = en_US-lessac-medium`.
- Remove `AckConfig.voice`. A file that still has `[ack] voice` is refused with one line saying to move the value to `[voices] reflex` (MO-5: one value in one place).
- Add `voice` to `_AGENT_KEYS` and to `AgentConfig`. It defaults to `reflex`, and a persona `[voices]` does not name is refused.
- Rename the core agent:
  - `AGENT_CORE = "core"` becomes `AGENT_MOTHER = "mother"`, in `ROUTE_AGENTS` and `DEFAULT_AGENTS`.
  - A definition named `core` is refused with a line saying it is now `mother`.
  - `CORE_PROMPT` becomes `MOTHER_PROMPT`. It introduces her as Mother, a part of autobot the owner talks with when no command fits. It asks for one to three calm, plain sentences, with no film references or catchphrases (MO-19). It asks for every answer in two parts: a narrative to be spoken, and the content to show on her screen (MO-27).
  - Her definition gets `voice = "mother"`.
- `DEFAULT_ROUTES` gains `RouteConfig(command="mother", agent=AGENT_MOTHER)` first.
- Add `TimingConfig`, a `[timing]` table holding the two timing values this plan touches, so they can be tuned after the face is running without a code change:
  - `turn_quiet_seconds`, shipped as `1.2`: the silence Mother waits for before she takes a later turn. It replaces the constant `TURN_QUIET_SECONDS`.
  - `first_word_budget_seconds`, shipped as `2.0`: the budget MO-12 measures against. It replaces the constant `FIRST_WORD_BUDGET_SECONDS`.
  - Each is a positive number. A value that is not is refused in one line. Each carries a one-line comment in `config/autobot.toml` saying what it times.
- In `config/autobot.toml`:
  - Add `[voices]` and remove `[ack] voice`.
  - Add `[timing]`.
  - The `[[agents]]` table `core` becomes `mother`, with the new description, prompt and `voice = "mother"`.
  - Add the `mother` route first.
  - Rewrite the comments: "The core agent is autobot himself" and "has no route", and "tier 2/3" in `[server]`, which becomes "cascade tier 2/3".

**Done when:** `make test` passes the new config tests: a bad voice name, a missing persona, a duplicate voice, `[ack] voice`, an unknown agent `voice` and `name = "core"` are each refused with one line. `load_config()` on the shipped file gives `config.agent("mother").voice == "mother"` and `config.routes[0].command == "mother"`. It also gives `config.timing.turn_quiet_seconds == 1.2` and `config.timing.first_word_budget_seconds == 2.0`, and a zero or negative value is refused with one line.

## 2. Fetch every persona's voice and point the acknowledgement at `reflex`

**Files:** modified `src/autobot/fetch_models.py`, `src/autobot/listener/ack.py`, `tests/test_fetch_models.py`.

- `fetch_models` fetches `models/piper/<voice>.onnx` and `.onnx.json` for every value of `[voices]`, replacing the single `[ack] voice`. Its docstring names Lessac beside Joe.
- `ack.render` takes the `[voices] reflex` voice name in place of `AckConfig.voice`.

**Done when:** a fetch-plan test lists both `en_US-joe-medium` and `en_US-lessac-medium`. `python -m autobot.listener.ack` on the NUC still says "Yes?" in Joe's voice.

## 3. A voice per persona on the face

**Files:** new `src/autobot/agents/personas.py`, `tests/agents/test_agent_personas.py`. Modified `src/autobot/tui/face_voice.py`, `src/autobot/tui/face.py`, `src/autobot/agents/speech.py`, `src/autobot/tui/app.py`, `tests/tui/test_tui_face_voice.py`.

- `personas.py` does no drawing:
  - `voice_of(config, persona)` resolves a persona to its piper voice.
  - `persona_of(definition)` gives an agent's persona.
  - The speaker constants of MO-7 (acknowledgement, confirmation, aside, did-not-catch, agent) map to their personas.
- `face_voice.py`: a `Voices` cache loads each persona's `PiperVoice` once, in the background, when the face opens (MO-12). `synthesise(text, persona)` renders with the loaded voice. A persona whose voice failed to load gives a `VoiceError` naming the file. It never falls back to another persona (MO-8).
- `face.Voice` keys renders by `(persona, text)`.
- `Speaker` gains `persona`, defaulting to `reflex`.
  - `FaceContext.say`, `respond` and `aside` take a persona, defaulting to `reflex`.
  - `confirm` and every reflex question always use `reflex` (MO-7, MO-16).
  - `Reply` takes the persona of the agent whose answer it is.
- `app.py` builds `Voices` from `[voices]` in place of `[ack].voice`.

**Done when:**
- With a fake render, a line said as `mother` and the same line said as `reflex` render twice, each with its own voice name.
- A confirmation asked during a `mother` speaker renders as `reflex`.
- A missing Lessac file leaves Mother's line shown, with the detail line `voice: piper voice file is missing: …/en_US-lessac-medium.onnx`, and no render in Joe's voice.

## 4. Mother's behaviour: voice, route, silent open, reached-by, timing

**Files:** modified `src/autobot/agents/core.py`, `src/autobot/agents/registry.py`, `src/autobot/tui/router.py`, `src/autobot/tui/tree_game.py`, `tests/agents/test_agent_core.py`, `tests/tui/test_tui_router.py`, `tests/tui/test_tui_tree_game.py`.

- `core.py`:
  - The module docstring, class docstring and texts name Mother. `Core` stays the class name, for the role.
  - Every `Speaker` she queues, the line her chain speaks, her handoff line and the handed-off answer use her definition's persona (`mother`).
  - The before-request confirmation still goes through `face.confirm`, so it speaks as `reflex`.
- The `question` agent reached by its own keyword still speaks as `reflex` (MO-7).
- Her session opens silently when the launch transcript holds nothing beyond the command `mother`: she goes straight to listening, with no spoken line and no "Go on" summary line (MO-14). Otherwise her first turn is the whole utterance after the wake phrase, as heard.
- On start, a detail line says what brought her: `reached by the mother command` or `reached by fall-through`, taken from the launch's decision.
- Timing (MO-12):
  - She records the time from the owner's speech end (step 5) to the first sentence's `played_at`.
  - The detail panel shows `first word after X s` beside `first token after …`.
  - When the time exceeds `[timing] first_word_budget_seconds` (shipped as 2.0), she adds one line: `over budget: first word after X s (budget 2.0 s)`, with the configured value in place of `2.0`.
  - She waits `[timing] turn_quiet_seconds` before a later turn.
- `registry.py`: the `mother` entry, with an `about` text naming Mother.
- `router.py`:
  - `TO_CORE` becomes `no cascade tier matched -> Mother`.
  - The decision's tier is written `cascade tier N`.
  - The `DID_NOT_CATCH` line is spoken as `reflex`.
  - A launch through the `mother` route is not gated on the server's chat being ready (MO-15).
- `tree_game.tier_mark` writes `cascade tier N`.

**Done when:** `make test` covers each of these with the fakes of `tests/agents/agent_fakes.py`:
- "autobot, ask mother why the sky is blue" reaches her at cascade tier 1, with that whole text as her first message.
- "mother" alone opens her session with no speaker started.
- With the server watch fake reporting away, `mother` still starts her, the fake Gemini answers, and the speaker's persona is `mother`.
- A fall-through with the server away says "I didn't catch that." as `reflex`.
- A fake clock putting her first word at 2.3 s adds the over-budget line.

## 5. When the owner stopped speaking

**Files:** modified `src/autobot/listener/events.py`, `src/autobot/listener/service.py`, `src/autobot/tui/face.py`, `tests/listener/test_events.py`.

- `turn` and `transcript` events gain `latency_ms`: from the stretch's last voiced frame to the publish, as `reflex` already carries it.
- `FaceContext` keeps `speech_ended_at`, on the face's clock: the arrival time less `latency_ms` of the line it last put in `heard`. Mother reads it when she takes a turn.

**Done when:** an event test shows a `turn` line with `latency_ms`. A face test with a fake clock puts `speech_ended_at` exactly `latency_ms` before arrival.

## 6. The boss at the end of the map

**Files:** modified `src/autobot/agents/tree.py`, `src/autobot/tui/tree_game.py`, `tests/agents/test_agent_tree.py`, `tests/tui/test_tui_tree_game.py`.

- `Tree` gains `boss: Node | None`.
  - `build_tree` takes `mother` off the agents' level and makes it the boss.
  - The boss's edges are the `mother` route's edge and the default edge `(anything else)`.
  - `LEVELS` gains `LEVEL_BOSS`.
- `layout` draws the boss below the agents. It is a larger, double-framed box in the theme's glyphs, headed `M O T H E R`, with her edges running down past the agents' row. `Picture.paths` and `Picture.centre` cover it, so `Game` walks there as it walks to any node.
- `Game._target_of` resolves the boss.

**Done when:**
- A tree test shows the boss row under the agents in both Unicode and ASCII glyphs, with both edges labelled.
- A game test with a fake clock moves the protagonist cell by cell to the boss's centre in `TRAVEL_SECONDS`.

## 7. Tier colours and the CRT role in every theme

**Files:** modified `src/autobot/tui/themes.py`, `src/autobot/tui/ui.py`, `tests/tui/test_tui_themes.py`.

- `ui.theme_roles()` gains `tier1`, `tier2`, `tier3` and `crt`.
- Every palette (`light`, `dark`, `sun`) maps:
  - `tier1` to yellow, `tier2` to green and `tier3` to blue, on the theme's page background;
  - `crt` to green on black.

**Done when:** a themes test asserts the four roles, with these colours, in all three palettes.

## 8. Mother mode on the face

**Files:** new `src/autobot/tui/face_mother.py`, `tests/tui/test_tui_face_mother.py`. Modified `src/autobot/tui/tree_game.py`, `src/autobot/tui/screens/face.py`.

- `face_mother.py` does no drawing:
  - `circle(rows, cols, level)` gives the character panel's cells: a stylised circle, a concentric ring meter whose radius follows the mouth level (FS-6), and alternate dim rows as scan lines. It uses only characters the theme's glyph set has, with an ASCII fallback.
  - `printout(transcript, content, rows, cols)` lays out the mainframe view:
    - on the left, her spoken narratives so far, newest last;
    - in the main area, her latest content, which is her answer's detail lines;
    - upper-case headers, a job/time banner line, rules of `-`, and a left margin of line numbers.
- `tree_game.Game.mother_mode(now)` is true once Mother runs and the protagonist has reached the boss. When she ends, the screen returns to the map.
- `screens/face.py`:
  - In Mother mode it draws the whole screen: her character panel in the `crt` role, framed, headed `M O T H E R`, and the printout in `normal`.
  - On the map, her node and its edges are drawn in `tier2`. The skills panel and the reflex lines stay visible, so the face keeps listening and showing reflexes.

**Done when:**
- `test_tui_face_mother.py` checks that a level of 0 and a level of 1 give different ring radii around the same centre, and that the printout puts the narrative in the left column and the content in the main area at 80×24.
- `make launch` in a pseudo-terminal, with fakes, shows the walk to the boss, then the full-screen green-on-black panel, then the map again after `cancel`.

## 9. The `voice` field in the Agent editor

**Files:** modified `src/autobot/tui/agent_edit.py`, `src/autobot/tui/screens/agent_editor.py`, `src/autobot/tui/config_edit.py`, `tests/tui/test_tui_agent_edit.py`.

- The editor shows `voice` as a choice among the keys of `[voices]` and writes it to the agent's `[[agents]]` table, keeping the comments.

**Done when:** an edit test sets the `time` agent's voice to `mother`. Writing gives `voice = "mother"` in its table, and reloading accepts it.

## 10. The echo check in both voices

**Files:** modified `tests/fixtures/audio/synthesise.py`, `src/autobot/echo_check.py`, `tests/test_echo_check.py`. Regenerated `tests/fixtures/audio/echo-check.wav`. New `tests/fixtures/audio/echo-check-mother.wav`.

- `synthesise.py` writes one echo-check clip per persona of `[voices]`: the wake phrase and each reflex phrase, in that persona's voice.
- `echo_check.py` plays each clip ten times. It reports, for each persona, the cancellation depth and whether a wake or a reflex was heard. It passes only when EC-4's conditions hold for both.

**Done when:** `test_echo_check.py`, with a fake device, reports two persona blocks and fails when either has a heard reflex. `make echo-check` on the NUC prints a `reflex` and a `mother` result.

## 11. Mother on the inference server console

**Files:** modified `server/src/autobot_server/console/nuc_config.py`, `render.py`, `playground.py`, `screens.py`, `app.py`, `static/index.html`, `static/console.css`, `static/console.js`, `tests/test_console_rendering.py`. New `static/michroma.woff2`.

- `nuc_config.AGENT_CORE` becomes `AGENT_MOTHER = "mother"`. A file with no `mother` agent gives `the config file defines no Mother agent`.
- The docstrings and answers of `render`, `playground` and `screens` name Mother. The Prompts core prompt, the Playground chat and the Status `chat` job carry `"title": "Mother"` and `"panel": "crt"`.
- `console.css`:
  - the bright grid page with thin rules;
  - the tier colours `#e8501c`, `#0f9d6b` and `#1f5fd6`;
  - a `.crt` class, green on black with scan lines, used only for Mother's panels;
  - `@font-face` for Michroma from `/static/michroma.woff2`, falling back to `system-ui, sans-serif`.
- `app.STATIC_FILES` serves the font under the existing `default-src 'self'` policy.
- `console.js` puts the CRT class only where an answer says `"panel": "crt"`.

**Done when:**
- `test_console_rendering.py` holds the console's rendering equal to the NUC's for the agent `mother` (IC-24).
- A console test shows `GET /static/michroma.woff2` answering 200 with the CSP header.
- The Prompts page in a browser on `GAMEON1` shows the Mother panel in green on black, and makes no request off loopback.
- `make test`, `make lint` and `make typecheck` pass.

## 12. Choices the spec leaves open

1. **Narrative and visual content are AG-4's summary and detail.** MO-27 defines no structure yet, so the existing two-part schema carries them. Her prompt says what each part is for.
2. **Speech end comes from the listener.** It is taken from a new `latency_ms` on `turn` and `transcript` events, mirroring `reflex`'s, because the face has no other knowledge of the last voiced frame.
3. **Later turns keep the 1.2 s pause.** `[timing] turn_quiet_seconds` is part of "the end of the owner's turn" as measured. This plan ships it at 1.2 s and does not shorten it: MO-12's new measurement shows real numbers first, and over-budget is a detail line, not an error. Both timing values this plan touches are in the `[timing]` table (step 1), so tuning them later is a change to `config/autobot.toml`.
4. **One echo-check clip per persona**, each played ten times, rather than one file with blocks. This keeps a per-persona report free of segment bookkeeping.
5. **The boss is a third level** under the agents, reached by both the `mother` edge and the default edge.
6. **Michroma is committed** as a woff2 under the console's `static/` with its SIL OFL licence beside it, so the console loads nothing from outside (IC-3, IC-21).
7. **A file still using `name = "core"` or `[ack] voice` is refused**, with a one-line hint, rather than read silently.

## 13. Out of scope

- Moving Mother's voice to `/v1/tts`, which is the separate "Mother's voice" spec.
- Any earcon.
- Any defined display structure for her content.
- A persona for Tier 3.
- Changes to the voice dataset or the wake word.
- Editing `[voices]` from the interface.
- Rewriting `docs/publish/`, beyond what is listed below.

## Settled without asking

- **Derived (MO-5).** `[ack] voice` is refused, not ignored: "one value is kept in one place".
- **Derived (MO-1).** The role keeps the name "core agent", so `[server] core_listen_seconds` and the class `Core` keep theirs.
- **Derived (MO-14).** The `mother` route is first in `DEFAULT_ROUTES` and in the shipped file.
- **Derived (MO-7).** The before-request confirmation inside her handoff goes through `face.confirm` and speaks as `reflex`.
- **Derived (MO-27, AG-4).** Narrative is the summary and content is the detail, until a structure is specified.
- **Derived (MO-21).** The persona, layout and timing logic live in `personas.py`, `face_mother.py`, `tree.py` and `tree_game.py`, which do no drawing.
- **Default.** One echo-check fixture per persona. It keeps the per-persona pass condition simple.
- **Default.** Michroma is committed under OFL. The console must serve it itself.
- **Default.** "mother" said alone shows no "Go on" summary line either, since the panel cue is the only sign.

## Changes needed elsewhere

- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** AG-1, AG-2, AG-3, AG-10 and AG-12, as the spec lists.
- **docs/specs/active/autobot-the-face-SPEC.md.** FS-6, FS-13 and Mother mode, as the spec lists.
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** IS-4, IS-17 and IS-19, as the spec lists.
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.**
  - EC-4: one fixture per persona, each played ten times.
  - EC-14: `turn` gains `latency_ms`.
- **docs/specs/active/autobot-inference-server-console-SPEC.md.** Terms, IC-15, IC-16 and IC-24, as the spec lists. IC-3 or IC-21 should also note the served Michroma font.
- **docs/context/GLOSSARY.md.** Add Mother, persona and Tier 1, 2 and 3. Restate tier as "cascade tier".
- **docs/context/SCHEMA.md.** Add `[voices]` and the agent field `voice`. Remove `[ack] voice`. Add `[timing]` with `turn_quiet_seconds` and `first_word_budget_seconds`. Add `latency_ms` on `turn` and `transcript`.
- **docs/context/ARCH.md.** The spoken-response seam speaks in the persona of the agent whose session it is.
- **docs/decisions/ (new ADR).** "Mother, and a voice per tier", numbered after 0008.
- **AGENTS.md.** The agents list gains `mother`. Fetch-models fetches Lessac. Describe the boss node and Mother mode.
- **tests/fixtures/audio/README.md.** Describe `echo-check-mother.wav`.
- **docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html.** Once this is built: her voice, her prompt, Q2, and the status row.
- **CHANGELOG.md.** Record Mother, the personas, the `mother` command, the tier marks, the boss node, Mother mode and the `[timing]` table under Unreleased.

## Open Questions

- **Other timing variables.** Only `turn_quiet_seconds` and `first_word_budget_seconds` are in `[timing]`. Which other timing values in the listener and the face should move there so they can be tuned once it is running?
