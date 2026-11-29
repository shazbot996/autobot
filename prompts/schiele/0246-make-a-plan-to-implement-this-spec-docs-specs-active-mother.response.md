---
run: schiele/0246
at: 2026-11-29T15:39:01.848Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/mother-s-voice-on-the-inference-server-PLAN.md
template: plan
prompt-sha: 049f70e3ddec
template-sha: dff9cf5cab05
commit: 399903d
attachments: []
read:
  - docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - config/autobot.toml
  - server/contract/chat-request.json
  - server/contract/chat-response.json
  - server/contract/chat-stream.txt
  - server/contract/contract.json
  - server/contract/health.json
  - server/contract/route-request.json
  - server/contract/route-response.json
  - server/contract/stt-request.json
  - server/contract/stt-response.json
  - server/src/autobot_server/console/__init__.py
  - server/src/autobot_server/console/__main__.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/console/control.py
  - server/src/autobot_server/console/evaluation.py
  - server/src/autobot_server/console/explain.py
  - server/src/autobot_server/console/nuc_config.py
  - server/src/autobot_server/console/playground.py
  - docs/plans/active/mother-the-tier-2-persona-PLAN.md
  - src/autobot/agents/speech.py
  - src/autobot/agents/core.py
  - src/autobot/tui/face_voice.py
  - src/autobot/agents/personas.py
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - src/autobot/tui/face.py
  - src/autobot/tui/audio.py
  - src/autobot/server/client.py
  - src/autobot/server/watch.py
  - src/autobot/server/contract.py
  - server/src/autobot_server/app.py
  - src/autobot/config.py
  - server/src/autobot_server/health.py
  - server/src/autobot_server/job.py
  - server/src/autobot_server/admin.py
  - server/src/autobot_server/stt.py
  - server/src/autobot_server/config.py
  - server/src/autobot_server/profiles.py
  - server/src/autobot_server/__main__.py
  - server/src/autobot_server/gpu.py
  - server/src/autobot_server/contract.py
  - src/autobot/tui/face_meters.py
  - src/autobot/tui/reflex_actions.py
  - server/src/autobot_server/chat.py
  - server/src/autobot_server/console/screens.py
  - server/src/autobot_server/console/server_link.py
  - server/src/autobot_server/eval.py
  - server/src/autobot_server/fetch_models.py
  - server/src/autobot_server/http.py
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - docs/specs/active/autobot-inference-server-console-SPEC.md
  - docs/context/CONSTRAINTS.md
  - src/autobot/echo_check.py
  - tests/fixtures/audio/synthesise.py
  - Makefile
  - src/autobot/tui/face_mother.py
  - src/autobot/tui/app.py
  - server/src/autobot_server/console/static/index.html
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-the-face-SPEC.md
  - tests/agents/agent_fakes.py
  - server/src/autobot_server/ollama.py
  - src/autobot/tui/screens/face.py
outcome: success
usage:
  input: 1284634
  output: 38546
  peak: 410810
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
type: plan
title: Mother's voice on the inference server
authority: prescriptive
status: active
describes:
  - config/autobot.toml
  - src/autobot/config.py
  - src/autobot/server/contract.py
  - src/autobot/server/client.py
  - src/autobot/server/watch.py
  - src/autobot/tui/audio.py
  - src/autobot/tui/face_meters.py
  - src/autobot/tui/face.py
  - src/autobot/tui/face_voice.py
  - src/autobot/tui/server_state.py
  - src/autobot/agents/server_voice.py
  - src/autobot/agents/speech.py
  - src/autobot/agents/core.py
  - src/autobot/echo_check.py
  - tests/fixtures/audio/synthesise.py
  - tests/fixtures/audio/echo-check-mother-server.wav
  - server/contract/contract.json
  - server/contract/health.json
  - server/contract/tts-request.json
  - server/contract/tts-stream.txt
  - server/eval/sentences.jsonl
  - server/pyproject.toml
  - server/src/autobot_server/contract.py
  - server/src/autobot_server/config.py
  - server/src/autobot_server/profiles.py
  - server/src/autobot_server/gpu.py
  - server/src/autobot_server/health.py
  - server/src/autobot_server/tts.py
  - server/src/autobot_server/tts_fixture.py
  - server/src/autobot_server/app.py
  - server/src/autobot_server/admin.py
  - server/src/autobot_server/__main__.py
  - server/src/autobot_server/fetch_models.py
  - server/src/autobot_server/eval.py
  - server/src/autobot_server/check.py
  - server/src/autobot_server/console/server_link.py
  - server/src/autobot_server/console/screens.py
  - server/src/autobot_server/console/evaluation.py
  - server/src/autobot_server/console/voices.py
  - server/src/autobot_server/console/listening.py
  - server/src/autobot_server/console/explain.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/console/__main__.py
  - server/src/autobot_server/console/static/index.html
  - server/src/autobot_server/console/static/console.js
  - server/src/autobot_server/console/static/console.css
  - Makefile
  - tests/test_config_server.py
  - tests/server/test_contract.py
  - tests/server/test_client.py
  - tests/server/test_watch.py
  - tests/server/server_fakes.py
  - tests/tui/test_tui_audio.py
  - tests/tui/test_tui_face_meters.py
  - tests/tui/test_tui_face.py
  - tests/tui/test_tui_server_state.py
  - tests/agents/agent_fakes.py
  - tests/agents/test_agent_server_voice.py
  - tests/agents/test_agent_core.py
  - tests/test_echo_check.py
  - server/tests/server_fakes.py
  - server/tests/test_contract.py
  - server/tests/test_config.py
  - server/tests/test_profiles.py
  - server/tests/test_health.py
  - server/tests/test_tts.py
  - server/tests/test_app.py
  - server/tests/test_admin.py
  - server/tests/test_eval.py
  - server/tests/test_console_screens.py
  - server/tests/test_console_evaluation.py
  - server/tests/test_console_voices.py
  - server/tests/test_console_app.py
provenance:
  - run: schiele/0245
    at: 2026-11-29T15:39:01.848Z
    mode: create
---

# Mother's voice on the inference server — Implementation Plan

Implements the Mother's voice: text-to-speech on the inference server spec (`docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md`).

Nothing of it is built. The server answers `/v1/tts` with `501` (`app.TTS_RESERVED`), `/health` carries the flag `tts: false`, the budget in `gpu.py` has no text-to-speech line, and the NUC's `watch.JOBS` is `("stt", "route", "chat")`. Every line on the face is a `Speaker` rendered by piper (`face_voice.Voices`), played as one whole `Clip`, and the mouth follows that clip by the clock. `Core.quiet()` drops the sentences still to be said but keeps reading the chat stream, and the whole answer then joins the conversation.

**The spec checked against what the persona plan built.** The persona plan (`docs/plans/active/mother-the-tier-2-persona-PLAN.md`, all eleven steps completed) built what this spec assumes: `[voices] mother` is Mother's piper voice (`VoicesConfig`), every `Speaker` carries a persona and `Core` speaks as `mother` (MV-9's "only Mother"), `SummaryStream` cuts the answer into sentences, the scrub of EC-15 runs in `Voice.prepare` on the text before any render, `Voices.preload` loads both voices when the face opens (MV-17), the hold is one `control hold` per clip (MV-14's starting point), and `make echo-check` plays one fixture per persona (MV-26's starting point). Four places where the spec and the build differ are settled below and listed for the spec under "Changes needed elsewhere": MO-12's budget is now the setting `[timing] first_word_budget_seconds` (MV-10 cites a constant); MO-16's "stop talking drops her remaining sentences, including those still streaming" is what MV-13 amends, and the persona spec's MO-16 is not in the spec's change list; the NUC has no evaluation report to take "the voice's slowest rate" from (MV-14); and MV-18 puts `tts_model` in the server's configuration while MV-19 reads it from the profile, which this plan resolves as it is for `stt_model`: a `[server]` default and a profile override.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| MV-1 `POST /v1/tts` request and refusals | `app.py` answers `501` on `TTS_PATH` | `tts.py` endpoint: `TtsRequest(text, voice, format)`, the 500-character cap, `400` for empty or long text, an unmapped persona, or a format other than `pcm16`; `503` from the job as for every job (steps 1, 3) |
| MV-2 Server-sent audio events, cancel by close | Only chat streams | `audio`, `done` and `error` events, chunks as the engine makes them, `_Held.close` through `HangUpWatch` frees the slot (step 3) |
| MV-3 Text in memory only, IS-5's log line | Not applicable | The endpoint holds the text in one local; the log line is `App.log_request`'s; a test watches for writes and for the text in the log (steps 3, 4) |
| MV-4 No state | Not applicable | Each request stands alone; nothing of a sentence outlives its response (step 3) |
| MV-5 `tts` is a job in `/health`; minor version up | `Jobs` has three fields, `Health.tts: bool`, contract `1.1` | `JobHealth` gains `voice` (omitted when empty), `Jobs` gains `tts`, the flag goes, `contract.json` reads `1.2` (steps 1, 2) |
| MV-6 Budget line, loads last, gives way first, float16 | `STT_MIB = 3072`, no `tts` line | `STT_MIB = 2560`, `TTS_MIB = 512`, `Budget.tts_mib`; `keep_warm` starts `tts` last; an out-of-memory marks `tts` not ready only (steps 1, 2) |
| MV-7 Engine by measurement; `[server] tts_model`; offline | Nothing | `tts_model` in `[server]` and in the profile; the Kokoro-82M engine loaded from local files behind `enforce_offline()`; MV-7's three conditions computed from the report (steps 1, 2, 8, 9) |
| MV-8 `make server-eval` measures text-to-speech; listening check on the console | `eval.py` measures route, chat, stt | `server/eval/sentences.jsonl`; `score_tts` idle and under a streaming chat; `data["tts"]`; the blind check on the Voices screen writes `tts.listening` into the same report (steps 8, 9) |
| MV-9 Mother's sentences to the server when ready and enabled, scrubbed | Every sentence is a piper `Speaker` | `server_voice.choose_voice`; `StreamSpeaker` sends the scrubbed sentence to `/v1/tts`; `[server] tts_enabled` ships `false` (steps 1, 7) |
| MV-10 First audio within the budget; the panel says which voice | `FIRST_WORD` and `OVER_BUDGET` lines exist | A `voice: server` or `voice: piper` line beside them; the first `/v1/tts` request is inside the measured time (step 7) |
| MV-11 One request in flight; audio buffered in memory | Not applicable | `Core` starts sentence n+1's request when sentence n's stream ends; `StreamBuffer` holds the audio (steps 6, 7) |
| MV-12 Control plane holds: echo canceller, reflexes, STT pause, mouth | All hold for piper's whole clips | Streamed audio plays on the same output device, holds the listener as a clip does, and `Mouth.follow(buffer)` reads the samples as they play (steps 6, 7) |
| MV-13 `stop talking` and `cancel` close both connections | `cancel` closes in-flight requests; `quiet` keeps reading the chat stream and the whole answer joins the conversation | `Core.quiet()` closes the chat and `/v1/tts` requests, drops waiting audio, and adds only the sentences already spoken as her turn (step 7) |
| MV-14 One hold per sentence, an upper bound | `Speaker` holds for `clip.seconds` | `StreamSpeaker` holds once, at its first chunk, for `chars × HOLD_SECONDS_PER_CHAR + TAIL`, and releases at playback end (step 7) |
| MV-15 Fallback to piper for the sentence and the rest of the answer | Nothing | `Core` replaces the failed `StreamSpeaker` with a piper `Speaker` of the same text, turns the waiting sentences to piper, and adds one detail line with the reason (step 7) |
| MV-16 The three timeouts in `[server]` | `stt_timeout_*`, `chat_*` only | `tts_timeout_base`, `tts_timeout_per_char`, `tts_chunk_timeout` on the NUC's reader, the server's known-keys list and the shipped file (steps 1, 5) |
| MV-17 The NUC never waits on the server's voice | `Voices.preload` loads both piper voices when the face opens | Implemented for the preload; the per-answer choice follows the watcher and a not-ready `tts` sends the whole answer to piper without asking (steps 5, 7) |
| MV-18 Voice in the profile; the NUC sends the persona | No `tts_voice` anywhere | `Profile.tts` (`tts_model`, `tts_voice`); `[voices]` unchanged; `tts` not ready with "no voice chosen" while the voice is empty (steps 1, 2) |
| MV-19 Voices screen: list, preview, check, choose, install, reload rule | No screen; `Reloader` reloads `stt` on a model change only | `console/voices.py`, `/api/voices*`; `Reloader` reloads `tts` only when `tts_model` changes; refusals for an unoffered voice or a missing model file (steps 4, 9) |
| MV-20 Preview through the admin `speak` op, on `GAMEON1` only | Admin has hold, release, reload | `/admin/speak` answers a WAV in memory; the console relays it to the browser as a blob; nothing written or logged (steps 4, 9) |
| MV-21 The screen is Mother's | `MOTHER_TITLE` and `MOTHER_PANEL` exist in `nuc_config` | The Voices screen answers `title: Mother`, and the voice in use is drawn in the `crt` panel (step 9) |
| MV-22 Server tests with a fake engine; nothing written | `server/tests/` has no tts test | `test_tts.py`, `test_admin.py`, `test_health.py`, contract examples checked from both sides (steps 2, 3, 4) |
| MV-23 NUC tests with fake client and audio backend | `agent_fakes.py` has no tts fake | `FakeTtsTransport`, `RigAudio.play_stream`; `test_agent_server_voice.py` and the core tests cover each trigger (steps 5, 6, 7) |
| MV-24 Committed preview line and sentences | Nothing | `server/eval/sentences.jsonl` and `PREVIEW_LINE` in `tts.py`; never a recording (step 8) |
| MV-25 Tier 1 stays on piper | Every `Speaker` is piper; only `Core` is changed by this plan | Implemented (no change) |
| MV-26 `make echo-check` plays the server voice too | One piper fixture per persona | `echo-check-mother-server.wav`, made on `GAMEON1` by `make server-echo-fixture`, played when `[server] tts_enabled` is on (step 10) |

## 1. The contract and the configuration on both hosts

**Files:** modified `src/autobot/server/contract.py`, `server/src/autobot_server/contract.py`, `server/contract/contract.json`, `server/contract/health.json`, `src/autobot/config.py`, `server/src/autobot_server/config.py`, `server/src/autobot_server/profiles.py`, `server/src/autobot_server/gpu.py`, `config/autobot.toml`, `tests/server/test_contract.py`, `tests/test_config_server.py`, `server/tests/test_contract.py`, `server/tests/test_config.py`, `server/tests/test_profiles.py`. New `server/contract/tts-request.json`, `server/contract/tts-stream.txt`.

- Both `contract.py` files, kept equal as they are today:
  - `TtsRequest(text, voice, format)` with `FORMAT_PCM16 = "pcm16"`, `PERSONA_MOTHER = "mother"` and `TTS_TEXT_CHARS = 500`.
  - The stream's shapes: `TtsAudio(samples_base64, sample_rate = 0 OMIT_EMPTY)`, `TtsDone(duration_seconds, first_chunk_seconds, model, voice)`, `TtsError(error)`, under the event names `audio`, `done`, `error`. `iter_stream` takes a shapes map, so `iter_tts_stream` reads these and the chat reader is unchanged.
  - `JobHealth` gains `voice: str = ""` (OMIT_EMPTY). `Jobs` gains `tts: JobHealth`. `Health.tts` goes. `Budget` gains `tts_mib`.
- `contract.json` reads `"1.2"`. `health.json` carries the `tts` job (`ready: false`, `model: "kokoro-82m"`, `reason: "no voice chosen"`) and the new budget line, and no `tts` flag. `tts-request.json` holds one sentence; `tts-stream.txt` two `audio` events (the first with `sample_rate`) and a `done`.
- `gpu.py`: `STT_MIB = 2560`, `TTS_MIB = 512`, the total still `10752`.
- `autobot.config.ServerConfig`: `tts_enabled: bool = False`, `tts_timeout_base = 0.5`, `tts_timeout_per_char = 0.01`, `tts_chunk_timeout = 0.5` (in `_SERVER_SECONDS`), `tts_model = "models/kokoro/v1.0"` (in `_SERVER_STRINGS`). `autobot_server.config` reads `tts_model` as a string and knows the three timeouts and the flag as NUC keys.
- `profiles.py`: `TtsOptions(model, voice = "")`, keys `tts_model` and `tts_voice` in `PROFILE_KEYS`, `Profile.tts`, `to_table`, and `first_profile` copying `[server] tts_model` with an empty voice. `complaints` refuses a `tts_model` directory missing `config.json` or `kokoro-v1_0.pth`, and a `tts_voice` that the directory's `voices/` holds no `.pt` for (read from the file names, no model loaded).
- `config/autobot.toml`: the `[server]` keys with one comment each, `tts_enabled = false`, and the budget note that half a gigabyte moved from speech-to-text.

**Done when:** `make test` on the NUC passes the contract tests reading the new examples from both packages, `load_config()` gives `config.server.tts_enabled is False` and the three timeouts, `load_settings()` gives `tts_model`, and a profile with `tts_voice = "af_heart"` round-trips through `to_table` and `parse_profile`.

## 2. The engine and the `tts` job on the server

**Files:** new `server/src/autobot_server/tts.py`. Modified `server/src/autobot_server/health.py`, `server/src/autobot_server/__main__.py`, `server/src/autobot_server/fetch_models.py`, `server/pyproject.toml`, `server/tests/server_fakes.py`, `server/tests/test_health.py`, `server/tests/test_tts.py`.

- `tts.py`:
  - `Chunk(samples: bytes, sample_rate: int)` and the `TtsEngine` protocol: `model`, `sample_rate`, `voices() -> tuple[str, ...]`, `load()`, `warm_up()`, `run(Utterance) -> Iterator[Chunk]`, where `Utterance(text, voice)`.
  - `KokoroEngine`: the `kokoro` package's `KModel` built from `config.json` and `kokoro-v1_0.pth` under the profile's `tts_model` directory, in float16 on CUDA, behind the module's own `enforce_offline()` (copied from `stt.py`, as the server does not import `autobot`); voices are the `.pt` files of `voices/`, loaded once each. `run` cuts the sentence at clause ends (`,;:` and sentence punctuation) and yields one chunk per clause, so the first chunk is out before the rest is synthesised; a closed iterator stops between clauses.
  - `PREVIEW_LINE`, the committed preview sentence (MV-24), is the warm-up text.
  - `TtsJob` is `Job("tts", engine)` with the voice read from `Running.profile.tts.voice` at each request. While the voice is empty the job's `health()` reports not ready with `NO_VOICE = "no voice chosen"`; `health()` carries `voice`.
- `health.py` fills `Jobs.tts` and drops the flag. `__main__.py` builds the job from the profile's `tts_model`, puts it last in `jobs`, and the budget check refuses nothing new: an out-of-memory in `tts`'s load or warm-up marks only `tts` not ready (what `Job._fail` already does).
- `fetch_models.py` fetches `config.json`, `kokoro-v1_0.pth` and the `voices/*.pt` of `hexgrad/Kokoro-82M` into `[server] tts_model`, and `models/piper/en_US-lessac-medium.onnx` and `.onnx.json` for the listening check (step 9). `pyproject.toml`'s `gpu` extra gains `kokoro` (which brings torch) and `piper-tts`.
- `server_fakes.py` gains `FakeTtsEngine`: scripted chunks, a scripted failure, a `closed` count.

**Done when:** `server/tests/test_health.py` shows `/health` with the `tts` job not ready, reason `no voice chosen`, and no `tts` flag; with a voice set and the fake engine warmed it is ready with `voice`; a fake engine whose load raises "CUDA out of memory" leaves `stt`, `route` and `chat` ready and `tts` not ready with that reason.

## 3. `POST /v1/tts`

**Files:** modified `server/src/autobot_server/tts.py`, `server/src/autobot_server/app.py`, `server/src/autobot_server/__main__.py`, `server/src/autobot_server/check.py`, `server/tests/test_tts.py`, `server/tests/test_app.py`.

- `tts_endpoint(job, voice_source, model_source, clock)`: reads `TtsRequest`, refuses with `ContractError` (`400`) an empty text, one over `TTS_TEXT_CHARS`, a `voice` that is not `mother` or that the profile maps to no engine voice, and a `format` other than `pcm16`; then `job.stream(Utterance(text, voice))` and a `TtsStream` body: an `audio` event per chunk, the sample rate in the first, then `done` with the duration, the time to the first chunk, the engine's model and the voice; an engine failure after the headers is one `error` event. The text lives in the endpoint's locals and the stream's closure and is never logged: the log line stays `App.log_request`'s.
- `app.py` drops `TTS_PATH` and `TTS_RESERVED`; `/v1/tts` is an ordinary endpoint.
- `check.py` adds `/v1/tts` to the loopback smoke test with the contract example, and refuses nothing when `tts` is not ready: it reports the `503`.

**Done when:** `server/tests/test_tts.py` drives `/v1/tts` through `App.handle` with the fake engine and shows: the events of `tts-stream.txt`'s shape; `400` for each refusal; `503` with `Retry-After` beyond one running and one waiting; closing the body iterator before its end calls the fake engine's `close` and `job.admitted` is back to `0`; with the test's working directory a fresh `tmp_path`, no file exists in it after the request and the captured log lines hold none of the request's text.

## 4. The admin `speak` operation and the reload rule

**Files:** modified `server/src/autobot_server/admin.py`, `server/src/autobot_server/__main__.py`, `server/tests/test_admin.py`.

- `/admin/speak` (loopback only, as the others): body `{text, voice}` where `voice` is any engine voice; it runs the `tts` job's engine directly (through the job, so it shares the slot) and answers `audio/wav` built in memory with `wave` on `io.BytesIO`. The text is capped as `/v1/tts` caps it. `/admin/voices` answers the engine's voice names and the running profile's voice, so the console lists them without loading a model.
- `Reloader` gains `tts`: `set_options(profile.tts)` always; `reconfigure(path)` and `tts.reload()` only when `tts_model` changed, which `reloaded` then names. A voice change takes effect at the next request through `Running.profile`.

**Done when:** `test_admin.py` shows `/admin/speak` answering a WAV whose frame count matches the fake engine's chunks, `403` off loopback, a reload with only `tts_voice` changed returning `reloaded: ["route", "chat"]`, and one with another `tts_model` returning `["tts", "route", "chat"]`.

## 5. The NUC's client and watcher

**Files:** modified `src/autobot/server/client.py`, `src/autobot/server/watch.py`, `src/autobot/tui/server_state.py`, `tests/server/server_fakes.py`, `tests/server/test_client.py`, `tests/server/test_watch.py`, `tests/tui/test_tui_server_state.py`.

- `ServerClient.stream_tts(text, persona) -> Iterator[TtsEvent]`: `POST /v1/tts` registered in `InFlight`; the socket timeout is `tts_chunk_timeout`; on the clock, the first chunk must come within `tts_timeout_base` and the whole stream within `tts_timeout_base + tts_timeout_per_char × len(text)`; a timeout, a status other than `200`, an `error` event, a stream that ends without `done`, or `cancelled` each end in one `ServerUnavailable`. The client's docstring table gains the row.
- `watch.JOBS` gains `tts`; `ready("tts")`, `model("tts")` and a new `voice("tts")` read the job. The `up`/`degraded` state is computed over `("stt", "route", "chat")` and `tts` not ready is appended to `reason` only (see Open Questions).
- `server_state.describe` says the server voice's state in the `server status` line when `tts` is ready ("Mother's server voice is ready").

**Done when:** `test_client.py`, with a fake transport, shows the three timeouts firing as MV-16 says (the first chunk late; a gap over `tts_chunk_timeout`; the whole over the per-character budget), each as one `ServerUnavailable` with the connection closed; `test_watch.py` shows `ready("tts")` false with "no voice chosen" and the state still `up`.

## 6. Streamed playback on the NUC

**Files:** modified `src/autobot/tui/audio.py`, `src/autobot/tui/face_meters.py`, `src/autobot/tui/face.py`, `tests/agents/agent_fakes.py`, `tests/tui/test_tui_audio.py`, `tests/tui/test_tui_face_meters.py`, `tests/tui/test_tui_face.py`.

- `audio.StreamBuffer(sample_rate)`: a lock, a growing int16 array fed by `append(samples)` from the client's thread, `finish()`, `seconds`, `finished`, `take(frames)` for the output callback (zeros while starved, `ended` once finished and drained), and `level_at(elapsed)` as `mouth_level` computes it. Nothing is written to disk.
- `AudioBackend.play_stream(buffer, index)`; `SoundDeviceBackend` opens an `sd.OutputStream` whose callback pulls from the buffer and closes itself when `ended`; `stop_playback` stops it too.
- `Mouth.follow(buffer)`: `playing` is true until `buffer.ended`, `level()` is `buffer.level_at(elapsed)`.
- `FaceContext.play_stream(buffer)`, `stop` and `hush` cover the stream; `playing` is unchanged in meaning (EC-13: server audio counts as speaking).
- `RigAudio.play_stream` keeps the buffers it was given.

**Done when:** `test_tui_audio.py` shows a buffer fed in three pieces giving silence while starved and `ended` after `finish`; `test_tui_face_meters.py` shows the mouth's level following the samples of a buffer fed after `follow` began and flat once it ended.

## 7. Mother's sentences through the server voice, with the fallback

**Files:** new `src/autobot/agents/server_voice.py`, `tests/agents/test_agent_server_voice.py`. Modified `src/autobot/agents/speech.py`, `src/autobot/agents/core.py`, `src/autobot/tui/face_voice.py`, `tests/agents/agent_fakes.py`, `tests/agents/test_agent_core.py`.

- `server_voice.py`, no drawing:
  - `SERVER`, `PIPER`; `choose_voice(config, watch, persona)` is `SERVER` only when the persona is `mother`, `[server] tts_enabled` is on and `watch.ready("tts")`.
  - `StreamSpeaker(Speaker)`: `start` scrubs the text as `Voice.prepare` does (`autobot.reflexes.scrub` with the wake phrases and reflexes) and, when `release_request` is called, spawns the request on `face.spawn` through `face.seams.server.stream_tts`, appending chunks to a `StreamBuffer`; `tick` waits as `Speaker` waits (asides, `speech_waits`, `may_play`, a hush), holds the listener once at the first chunk for `len(text) × HOLD_SECONDS_PER_CHAR + TAIL_SECONDS`, plays with `face.play_stream`, sets `played_at`, releases at the end. `stream_done` is true once `done`, an error or a close came. A failure before or during playback sets `fallback_reason` and ends the speaker.
  - `HOLD_SECONDS_PER_CHAR = 0.1` and `TAIL_SECONDS` as constants with a comment naming the evaluation's slowest rate as what they stand for.
- `core.py`:
  - `_ask` chooses the answer's voice once, through `choose_voice`. `_queue` makes `StreamSpeaker`s or `Speaker`s accordingly.
  - One request in flight: `_speak` calls `release_request` on the first waiting `StreamSpeaker` only when no other stream is open (the speaking one's `stream_done`), so sentence n+1 is fetched while n plays.
  - Fallback: when the speaking `StreamSpeaker` ends with `fallback_reason`, `_speak` puts a piper `Speaker` of the same text first, turns every waiting `StreamSpeaker` into a piper `Speaker`, sets the answer's voice to `PIPER`, and appends `voice: fell back to piper: <reason>`.
  - `_first_word` appends `voice: server` or `voice: piper` beside `FIRST_WORD`; `_show` repeats it.
  - The handed-off answer: `_handing_off` queues the handed answer's summary through `SummaryStream.finish` and `_queue`, so it takes the same path (MV-9); `Reply` is no longer used here.
  - `quiet()`: `self._generation += 1`, `face.in_flight.close_all()`, drops the waiting speakers and their buffers, and once the worker has ended adds `Message(assistant, '{"summary": "<the sentences whose playback ended>", "detail": []}')` when any was spoken, then `_listen`. `cancel()` is unchanged: `close_all` already runs in the reflex, and nothing is added.
- `speech.py` and `face_voice.py` docstrings: piper is the fallback and Tier 1's voice; the server path is `server_voice.py`.
- `agent_fakes.py`: `FakeTtsTransport` scripting chunks, a `503`, an `error` event, no first chunk, and a stop part-way; `fake_server(...)` building a `ServerClient` on it with short timeouts, and a `FakeWatch` whose `ready("tts")` the test sets.

**Done when:** `test_agent_core.py` and `test_agent_server_voice.py`, on `AgentRig` with the fakes, show each of MV-23's cases: with `tts_enabled` and `tts` ready, a two-sentence answer makes two `/v1/tts` requests whose texts are the scrubbed sentences, the second sent only after the first's `done`, and the detail panel holds `voice: server`; with `tts_enabled` off, or `tts` not ready, no request is made and the rig's piper voice renders both; a `503`, an `error` event, no chunk within `tts_timeout_base`, a gap over `tts_chunk_timeout` and a stream cut after one chunk each give one `voice: fell back to piper: …` line, the struck sentence rendered whole by piper, the next sentence by piper with no further request, and the model asked once; a `quiet` after the first sentence played leaves `in_flight` empty and the conversation holding that sentence as her turn; a `cancel` leaves it empty and adds nothing; a confirmation during her session still renders in Joe's voice.

## 8. The evaluation measures text-to-speech

**Files:** new `server/eval/sentences.jsonl`. Modified `server/src/autobot_server/eval.py`, `server/src/autobot_server/console/evaluation.py`, `server/src/autobot_server/console/screens.py`, `Makefile`, `server/tests/test_eval.py`, `server/tests/test_console_evaluation.py`.

- `sentences.jsonl`: five committed sentences of at most 120 characters, text only (MV-24).
- `eval.py`: `load_sentences`, `score_tts(engine, sentence, voice, clock)` giving the time to the first chunk and the real-time factor; `evaluate` measures them idle, then again while `score_chat` streams on a thread, and once per other offered voice with `PREVIEW_LINE` for its time to first audio. `report` adds `tts`: `model`, `voice`, `first_audio_seconds` (spread), `real_time_factor`, `under_load` (both again), `budget` (`0.3` and `0.25`), `within_budget` (p95 under load within both), `voices: {name: first_audio_seconds}`. `summary_lines` prints one line. `favoured` is unchanged (MV-8: not part of the criterion). `main` loads the engine as `load_speech` loads whisper, and only for a profile with a voice.
- `console/evaluation.side_by_side` gains the tts columns; `screens.report_summary` gains `tts`; the Evaluation screen's note says the figures are beside the criterion.
- `Makefile`: the `server-eval` comment names text-to-speech.

**Done when:** `test_eval.py` with the fake engine writes a report whose `tts.within_budget` is true at a scripted 0.1 s and false at 0.4 s, and `test_console_evaluation.py` shows the tts columns in `side_by_side`.

## 9. The Voices screen, the listening check and the install path

**Files:** new `server/src/autobot_server/console/voices.py`, `server/src/autobot_server/console/listening.py`, `server/tests/test_console_voices.py`. Modified `server/src/autobot_server/console/server_link.py`, `server/src/autobot_server/console/screens.py`, `server/src/autobot_server/console/explain.py`, `server/src/autobot_server/console/app.py`, `server/src/autobot_server/console/__main__.py`, `server/src/autobot_server/console/static/index.html`, `server/src/autobot_server/console/static/console.js`, `server/src/autobot_server/console/static/console.css`, `server/tests/test_console_screens.py`, `server/tests/test_console_app.py`.

- `server_link.py`: `voices()` and `speak(text, voice) -> bytes` on the admin path.
- `voices.py`, the screen as JSON: `title: Mother`, `panel: crt` for the installed voice and the candidate's; the engine's voices with each one's time to first audio from the candidate's report (`tts.voices`, or `tts.first_audio_seconds` for the measured one) or "not measured"; the candidate's `tts_model` and whether it is what the server runs (a candidate naming another engine is listed from its directory and says preview needs the install, see Choices); the shared-card note of IC-16. Routes: `GET /api/voices`; `POST /api/voices/preview` `{voice, text?}` answering `audio/wav` relayed from `speak`, the typed line held only in that request; `POST /api/voices/choose` `{voice}` through `edit_candidate` with `VOICE_KEYS = {"tts_model", "tts_voice"}`.
- `listening.py`, no HTTP: `Check` holds five pairs for the candidate's voice against `en_US-lessac-medium`, each pair's order from a seeded `random.Random`, ids that say nothing of the side; `answer(pair, id)`; `result()` gives the count preferring the candidate and `passed` (at least four). The Lessac audio is rendered in the console process with `piper` from `models/piper/en_US-lessac-medium.onnx` (fetched by step 2) into memory. Routes: `POST /api/voices/check/start`, `POST /api/voices/check/audio` `{id}` answering `audio/wav`, `POST /api/voices/check/answer`; the last answer writes `tts.listening` (`pairs`, `preferred`, `passed`, `at`) into `run/server-eval-<candidate>.json`, refused with one line when the candidate has no report yet.
- `screens.py`: `confirmation` adds `NO_TTS_MEASURE`, `NO_LISTENING_CHECK`, `VOICE_FAILS_MV7` lines, shows `tts` and `tts.listening` in `report_summary`, says when the install reloads the engine (`tts_model` changed), and refuses (`can_confirm` false, and `confirm` raising) an install whose target has a `tts_voice` set without a report in which `tts.within_budget` and `tts.listening.passed` both hold; a revert is never refused on this. `status` adds the `tts` job and the budget row "text-to-speech". `explain.py` gains a `VOICE` table of two rows (`tts_model`, `tts_voice`) in plain words.
- `app.py`: `CSP` becomes `default-src 'self'; media-src 'self' blob:` so the page can play a WAV it received, and still loads nothing from outside. `__main__.build` registers the Voices routes.
- The page: a "Mother: voice" entry in the nav; the script draws the list, a Preview button and a text field, a Listen button that plays each pair's two clips from blobs with two unlabelled "prefer this" buttons, and the chosen voice in the `.crt` panel; it decides nothing (IC-23).

**Done when:** `test_console_voices.py` drives the screen with a fake link and a fake Lessac renderer: the list carries the fake engine's voices and the report's times; a preview answers `audio/wav` and the typed text is in no log line and no file under `tmp_path`; a check of five pairs answered four for the candidate writes `tts.listening.passed: true` into the report, and the install confirmation then shows the figures and `can_confirm: true`; with three it shows `VOICE_FAILS_MV7` and `can_confirm: false`. `test_console_app.py` shows the CSP header with `media-src`. In a browser on `GAMEON1`, the Mother: voice screen plays a preview and makes no request off loopback.

## 10. The echo check plays the server voice

**Files:** new `server/src/autobot_server/tts_fixture.py`, `tests/fixtures/audio/echo-check-mother-server.wav`. Modified `Makefile`, `src/autobot/echo_check.py`, `tests/fixtures/audio/synthesise.py`, `tests/test_echo_check.py`.

- `tts_fixture.py` (`make server-echo-fixture`, `GAMEON1` only): synthesises the first wake phrase followed by each reflex phrase of `config/autobot.toml`, a second apart, in the installed profile's engine voice, resampled to 16 kHz mono, padded and mixed as `synthesise.py` does, and writes `tests/fixtures/audio/echo-check-mother-server.wav`. It is the one deliberate write of synthesised audio on that host and is committed like the other fixtures. `synthesise.py`'s docstring names it as the clip it does not make.
- `echo_check.py`: with `[server] tts_enabled` on, a third clip, `mother-server`, is played ten times and reported in its own block; a missing file is one line naming `make server-echo-fixture`. The verdict holds EC-4's first two conditions for it as for the others.

**Done when:** `test_echo_check.py`, with a fake recorder, reports three blocks when `tts_enabled` is on and two when off, and fails on a heard reflex in the server voice's block. `make echo-check` on the NUC with `tts_enabled = true` prints a `mother-server` result.

## 11. Choices the spec leaves open

1. **The engine runtime is the `kokoro` PyTorch package, in float16.** It loads `KModel` from local files and voices from `.pt` files, so it runs behind `enforce_offline()`, and it leaves `onnxruntime` to `piper-tts`, which the listening check needs on the same host. The `onnx` port would put `onnxruntime-gpu` and piper's `onnxruntime` in one virtual environment.
2. **Chunks are clauses.** Kokoro synthesises a segment whole, so the engine cuts a sentence at clause ends and yields each as it is made, which is how the first chunk leaves before the sentence is finished (MV-2).
3. **`tts_model` is a `[server]` default and a profile override**, as `stt_model` is. MV-18 and MV-19 then both hold, and `Reloader` compares the profile's directory with the loaded one.
4. **A `voice` field on `JobHealth`**, omitted when empty, rather than a fourth shape: the console's Status renders every job the same way (MV-5).
5. **`StreamSpeaker` is a `Speaker`** that replaces the render and the play step, so the waits of EC-8 to EC-12 are inherited and not copied.
6. **The hold's upper bound is a constant per character**, released by playback's end. The NUC has no evaluation report; the constant is set from the measured slowest rate when there is one.
7. **After `stop talking`, her turn is the spoken sentences as a two-part answer** with an empty detail, so the conversation keeps one shape (AG-4).
8. **The preview uses the engine the server has loaded.** A candidate naming another `tts_model` is listed from its directory, and the screen says that hearing it needs the install, which IC-6 holds the server for. A second engine in the console process would fight the card.
9. **An install of a voice that has not passed MV-7 is refused**, not only marked, so that "until a candidate passes, `tts` is not ready" is a fact of the installed profile and the server needs no reading of reports. See Open Questions.
10. **The server-voice fixture is made on `GAMEON1`** by a target of its own and committed from there, as the piper fixtures are made on the NUC and committed.
11. **The page plays audio from a blob**, which needs `media-src blob:` in the CSP; it still loads nothing from outside.
12. **The listening check's state lives in the console's memory** for one run and only its result is written, into the report under `run/` (IC-19).

## 12. Out of scope

- Tier 1, the acknowledgement, the confirmations, the asides and the "did not catch that" line (MV-25).
- Opus or any second audio format; a WebSocket; a cancel endpoint.
- A persona other than `mother` on the server; a voice for Tier 3.
- Editing `[voices]` from either interface; editing the NUC's agents from the console.
- Streaming speech-to-text, the format text's move to the NUC, and the earcon.
- Measuring the real card: `make server-eval` and the listening check do that, not `make test`.
- The documents listed below.

## Settled without asking

- **Derived (`CN-2`).** The prerequisite holds: `CONSTRAINTS.md` carries the 2026-11-29 amendment.
- **Derived (IS-2, MV-2).** The stream is server-sent events on `8300`, read with the chat reader's code given new shapes.
- **Derived (EC-11, IS-5).** Closing the connection is the cancel; `HangUpWatch` and `_Held.close` already free a slot on a hang-up, and the engine's iterator stops between clauses.
- **Derived (EC-15, MV-9).** `StreamSpeaker` scrubs with the same `scrub` call `Voice.prepare` uses, before the request.
- **Derived (IS-24, MV-11).** One request in flight never meets the `503` limit, so the client does not retry on one.
- **Derived (MO-7, MO-16, MV-25).** Only `Core` makes `StreamSpeaker`s; every other line stays a piper `Speaker`.
- **Derived (IC-20, MV-20).** The console calls `/admin/speak` on loopback and never `/v1/tts`.
- **Derived (IS-12, MV-22).** The server's tests run on `FakeTtsEngine`; nothing of them needs torch, and the NUC's `make test` runs them.
- **Derived (TS-5, MV-24, MV-26).** The sentences, the preview line and the fixture are committed text or synthesised audio, never a recording.
- **Derived (MO-12 as built).** MV-10's budget is `[timing] first_word_budget_seconds`, which `Core` already reads.
- **Default.** `tts_model` defaults to `models/kokoro/v1.0`; the directory holds `config.json`, `kokoro-v1_0.pth` and `voices/`.
- **Default.** `HOLD_SECONDS_PER_CHAR = 0.1`, released early.
- **Default.** The evaluation measures every other offered voice with the one preview line only, so the Voices screen can show a time beside each.
- **Default.** The `server status` reflex line names the server voice when `tts` is ready.

## Changes needed elsewhere

- **docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md.** MV-10: the budget is `[timing] first_word_budget_seconds`, shipped 2.0. MV-13: list MO-16 among the persona rules it amends. MV-14: the NUC has no report; the bound is a constant per character until one is read in. MV-18 and MV-19: `tts_model` is a `[server]` default and a profile override. MV-26: the fixture is made on `GAMEON1` by `make server-echo-fixture`. "Changes needed elsewhere": the console's CSP gains `media-src blob:` (IC-3).
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** As the spec lists: IS-2, IS-4, IS-6, IS-10 (the budget line, no reservation), IS-11, IS-26, the summary. Also IS-25: the target `server-echo-fixture`, and `server-check` covers `/v1/tts`. The persona plan's entries for IS-4, IS-17 and IS-19 are still outstanding.
- **docs/specs/active/autobot-inference-server-console-SPEC.md.** As the spec lists: IC-6, IC-8, IC-9, IC-12, IC-18, IC-21, IC-26, the Voices screen, "Not in this spec". Also IC-3: the CSP adds `media-src 'self' blob:`; IC-9: an install of a voice that has not passed MV-7 is refused.
- **docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md.** MO-5, MO-9, MO-22 and the summary as the spec lists; MO-16: `stop talking` now closes the chat stream and keeps what was spoken as her turn.
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-4, EC-8, EC-10, EC-13 as the spec lists.
- **docs/specs/active/autobot-the-face-SPEC.md.** FS-6, FS-12, FS-13 as the spec lists.
- **docs/context/SCHEMA.md.** The `[server]` keys, the profile's `tts_model` and `tts_voice`, the `/v1/tts` request and stream, the `tts` job with `voice`, `budget.tts_mib`, the report's `tts` and `tts.listening`.
- **docs/context/GLOSSARY.md, docs/context/ARCH.md.** As the spec lists.
- **docs/context/INFRASTRUCTURE.md.** The `gpu` extra now installs torch; the Kokoro and Lessac files under `models/` on `GAMEON1`.
- **docs/decisions/ (new ADR).** Mother's server voice, numbered after 0007, 0008 and the persona's ADR, unless it rides along in 0007; none of the three is written yet.
- **AGENTS.md.** `/v1/tts`, `[server] tts_enabled`, the Voices screen, `make server-echo-fixture`, and that an agent never commits a recording as the fixture.
- **tests/fixtures/audio/README.md.** Describe `echo-check-mother-server.wav` and where it is made.
- **CHANGELOG.md.** Record the server voice under Unreleased.

## Open Questions

- **`tts` and the watcher's state.** MV-5 says the watcher needs no special case, but a `tts` that is not ready for weeks would show `DEGRADED` on every screen while everything the NUC depends on works. Recommended: `up` and `degraded` are computed over `stt`, `route` and `chat`, and `tts` not ready is appended to the reason only, because the NUC never depends on the voice (IS-4, `CN-2` item 1).
- **Refusing an unpassed voice at install.** MV-7 says `tts` is not ready until a candidate passes, and IC-9 says the install is the owner's choice. Recommended: refuse the install of a `tts_voice` without a passing report, as IC-26 refuses a broken speech setup, because it is the one way the server can keep MV-7 without reading reports.
- **The engine runtime.** The `kokoro` PyTorch package puts torch into `.venv-server`; the ONNX port is lighter but its GPU runtime collides with the `onnxruntime` that piper, needed for the listening check, installs. Recommended: the PyTorch package, because the measurement decides the engine and a clean environment matters more than disk.
