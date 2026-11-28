---
parent: docs/specs/active/autobot-inference-server-console-SPEC.md
type: plan
title: Inference server console
authority: prescriptive
status: active
steps:
  total: 12
  completed: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
  current: 13
  status:
    1: { state: "completed", written: "schiele/inference-server-console-plan-steps-1-to-5", at: "2026-11-28T20:35:10Z" }
    2: { state: "completed", written: "schiele/inference-server-console-plan-steps-1-to-5", at: "2026-11-28T20:35:10Z" }
    3: { state: "completed", written: "schiele/inference-server-console-plan-steps-1-to-5", at: "2026-11-28T20:35:10Z" }
    4: { state: "completed", written: "schiele/inference-server-console-plan-steps-1-to-5", at: "2026-11-28T20:35:10Z" }
    5: { state: "completed", written: "schiele/inference-server-console-plan-steps-1-to-5", at: "2026-11-28T20:35:10Z" }
    6: { state: "completed", written: "schiele/inference-server-console-plan-steps-6-to-9", at: "2026-11-28T20:59:07Z" }
    7: { state: "completed", written: "schiele/inference-server-console-plan-steps-6-to-9", at: "2026-11-28T20:59:07Z" }
    8: { state: "completed", written: "schiele/inference-server-console-plan-steps-6-to-9", at: "2026-11-28T20:59:07Z" }
    9: { state: "completed", written: "schiele/inference-server-console-plan-steps-6-to-9", at: "2026-11-28T20:59:07Z" }
    10: { state: "completed", written: "schiele/inference-server-console-plan-steps-10-to-12", at: "2026-11-28T21:15:04Z" }
    11: { state: "completed", written: "schiele/inference-server-console-plan-steps-10-to-12", at: "2026-11-28T21:15:04Z" }
    12: { state: "completed", written: "schiele/inference-server-console-plan-steps-10-to-12", at: "2026-11-28T21:15:04Z" }
describes:
  - server/src/autobot_server/config.py
  - server/src/autobot_server/profiles.py
  - server/src/autobot_server/runtime.py
  - server/src/autobot_server/ollama.py
  - server/src/autobot_server/route.py
  - server/src/autobot_server/stt.py
  - server/src/autobot_server/job.py
  - server/src/autobot_server/admin.py
  - server/src/autobot_server/app.py
  - server/src/autobot_server/http.py
  - server/src/autobot_server/health.py
  - server/src/autobot_server/contract.py
  - server/src/autobot_server/__main__.py
  - server/src/autobot_server/eval.py
  - server/src/autobot_server/console/__init__.py
  - server/src/autobot_server/console/__main__.py
  - server/src/autobot_server/console/app.py
  - server/src/autobot_server/console/sessions.py
  - server/src/autobot_server/console/store.py
  - server/src/autobot_server/console/server_link.py
  - server/src/autobot_server/console/explain.py
  - server/src/autobot_server/console/nuc_config.py
  - server/src/autobot_server/console/render.py
  - server/src/autobot_server/console/screens.py
  - server/src/autobot_server/console/playground.py
  - server/src/autobot_server/console/evaluation.py
  - server/src/autobot_server/console/control.py
  - server/src/autobot_server/console/static/index.html
  - server/src/autobot_server/console/static/console.js
  - server/src/autobot_server/console/static/console.css
  - server/contract/health.json
  - server/contract/contract.json
  - server/eval/fixtures.jsonl
  - server/pyproject.toml
  - server/tests/server_fakes.py
  - server/tests/test_profiles.py
  - server/tests/test_admin.py
  - server/tests/test_ollama.py
  - server/tests/test_eval.py
  - server/tests/test_console_app.py
  - server/tests/test_console_store.py
  - server/tests/test_console_render.py
  - server/tests/test_console_screens.py
  - server/tests/test_console_playground.py
  - server/tests/test_console_evaluation.py
  - server/tests/test_console_control.py
  - src/autobot/config.py
  - src/autobot/server/contract.py
  - tests/test_console_rendering.py
  - deploy/autobot-console.service
  - Makefile
  - config/autobot.toml
provenance:
  - run: schiele/0203
    at: 2026-11-28T19:54:25.358Z
    mode: create
  - run: schiele/0204
    at: 2026-11-28T20:01:12.467Z
    mode: revise
  - written: schiele/inference-server-console-plan-steps-1-to-5
    at: 2026-11-28T20:35:10Z
    mode: revise
  - written: schiele/inference-server-console-plan-steps-6-to-9
    at: 2026-11-28T20:59:07Z
    mode: revise
  - written: schiele/inference-server-console-plan-steps-10-to-12
    at: 2026-11-28T21:15:04Z
    mode: revise
---

# Inference Server Console — Implementation Plan

Implements the autobot — inference server console spec (`docs/specs/active/autobot-inference-server-console-SPEC.md`). Twelve steps: first the server's side (profiles, per-request options, the admin path, Ollama inspection, the evaluation by profile), then the console itself (its dispatch and page, its store, its screens, the Playground, the Evaluation screen) and last its runtime control. Nothing of the console exists yet: `server/src/autobot_server/console/` is not on disk, `deploy/autobot-console.service` is not, and no test named `test_console*` is.

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| IC-1 host | `hostcheck.require_server_host` exists for the server and `server-*` targets | The console's `__main__` and every `console-*` subcommand call it (step 6, step 12) |
| IC-2 loopback bind, port 8301 | `http.serve` takes an address; nothing binds `127.0.0.1`; no `console_port` key | `[server] console_port` (default 8301) in both readers; console binds `127.0.0.1` fixed in code; one line when the port is taken (steps 1, 6) |
| IC-3 Host, Origin, session, CSP | Nothing | `console/sessions.py` and the checks in `console/app.py` (step 6) |
| IC-4 token stays in the process | `check.loopback` reads the token for `make server-check` | `console/server_link.py` reads it the same way; never sent to the page, never logged (step 6) |
| IC-5 separate process | Nothing | `console/__main__.py`, its own unit and pid file; the server never imports `console` (steps 6, 12) |
| IC-6 admin path, hold lease, reload | Nothing; `Job.start` loads once and cannot reload; `WhisperJob` is fixed at construction | `admin.py` with `/admin/hold`, `/admin/release`, `/admin/reload`; a loopback-and-token check with the peer address; a 10-minute lease; `Job.reload`; `stt` reloaded only when model or compute type changes (step 3) |
| IC-7 standard library, reuses server modules | The server is `http.server`, `urllib`, `tomllib` | The console is the same, inside `autobot_server`, and imports no `autobot` (step 6) |
| IC-8 profile shape | Nothing | `profiles.py`: `Profile` with model tag, context, two `Sampling`s, route prompt, format text, `SttOptions` (step 1) |
| IC-9 install, revert, confirmation, none installed | Nothing | Profiles screen in `console/screens.py`, writing through the store and reloading through the link; server falls back on `[server]` keys when no profile is installed (steps 3, 8) |
| IC-10 `[[server.profiles]]`, three name keys, comments kept | NUC reader rejects unknown `[server]` keys; server reader too; the TUI's comment-keeping editor is in `autobot.tui.config_edit`, which the console cannot import | Both readers learn the keys; `console/store.py` carries the text editor for `[server]` keys and `[[server.profiles]]` blocks (steps 1, 7) |
| IC-11 refusals and safe-range marks | Nothing | `profiles.complaints` (the four refusals) and `explain.marks` (step 1, step 9) |
| IC-12 Status and Models, pull, `ollama rm` shown | `Ollama.check` reads `/api/tags` names only | `Ollama.tags`, `ps`, `show`, `pull` with progress and cancel; Status and Models screens (steps 4, 8) |
| IC-13 Parameters table | Nothing; the server sends no sampling options | `explain.py` holds the table as data; Parameters screen; `Sampling` carried in every request (steps 2, 9) |
| IC-14 Ollama service settings shown, commands never run | Nothing | `systemctl show ollama.service` read through an injected runner; commands shown (step 8) |
| IC-15 Prompts: edit, route preview, core prompt read-only | `ROUTE_SYSTEM`, `describe_agents` on the server; `system_prompt`, `tools_of`, `route_request` on the NUC | `console/nuc_config.py` reads `[[agents]]`/`[[routes]]`; `console/render.py` re-renders them; Prompts screen (step 9) |
| IC-16 Playground, stop by closed connection | `http.HangUpWatch` closes a stream on the NUC's hang-up | `console/playground.py`: installed through `8300`, candidate through `Ollama`; the console's own hang-up watch closes the upstream (step 10) |
| IC-17 hold before a displacing candidate | Nothing | `playground.displaces` and the confirm-then-hold flow; release on end or leaving (step 10) |
| IC-18 Evaluation by profile, STT measurement, side by side | `eval.py` measures a model tag, routing and chat only; report `run/server-eval-<model>.json` without settings | `--profile`, settings in the report, `server/eval/fixtures.jsonl`, word error rate; Evaluation screen with the favoured report (steps 5, 11) |
| IC-19 stateless, log line only | The server logs one line a request | `run/console.log` with method, path, status, duration; conversations only in the page (steps 6, 10) |
| IC-20 home layer only | Nothing | The store writes only the IC-10 keys; `nuc_config.py` is read-only; no NUC address is ever known to the console (steps 7, 9) |
| IC-21 no cloud, credential, audio | Nothing | Only `127.0.0.1:<server port>` and `[server] runtime_url` are opened; no audio route exists (steps 6, 10) |
| IC-22 `console-*` targets | `server-*` targets and `control.py` exist | `console/control.py`, five targets, `deploy/autobot-console.service` (step 12) |
| IC-23 tests on fakes, pure dispatch | `App.handle` is pure; `server_fakes.py` has the card, the clock, the runtime | `ConsoleApp.handle(method, path, headers, body)` pure; new fakes for Ollama's HTTP, the server link, `systemctl`, the subprocess (steps 4–11) |
| IC-24 tests on both hosts, rendering test, `server-*` checks | `make test` runs `server/tests`; no `dev` extra in `server/pyproject.toml`; no `server-test`/`-lint`/`-typecheck` | The `dev` extra and the three targets; `tests/test_console_rendering.py` on the NUC (steps 9, 12) |
| IC-25 no profile changes nothing | True today, trivially | Kept: every new key defaults, the shipped `config/autobot.toml` gains only a commented `console_port` (steps 1, 3) |
| IC-26 Speech-to-text screen and refusals | `stt.py` has `BEAM_SIZE`, `HOTWORDS_FORMAT`, `vad_filter=False` as constants | `SttOptions` on `WhisperJob`; the table in `explain.py`; the four refusals in `profiles.py`; the screen (steps 2, 9) |

## 1. Profiles in the configuration

**Files:** new `server/src/autobot_server/profiles.py`, `server/tests/test_profiles.py`; modified `server/src/autobot_server/config.py`, `server/tests/test_config.py`, `src/autobot/config.py`, `tests/test_config.py`, `config/autobot.toml`.

- `config.py`: `KNOWN_KEYS` gains `profile`, `previous_profile`, `candidate_profile`, `console_port` and `profiles`. `ServerSettings` gains `console_port: int = 8301` (a whole number from 1 to 65535, refused when it equals `port`), the three names (empty by default) and `profiles: tuple[Profile, ...]`. A name that names no profile is a `ServerConfigError`.
- `profiles.py`: `Sampling` (temperature, `top_p`, `top_k`, repeat penalty, max tokens, think), `SttOptions` (model, compute type, beam size, VAD filter, VAD threshold, VAD minimum silence ms, hotwords wording, initial prompt) and `Profile` (name, model tag, context, `route: Sampling`, `chat: Sampling`, route prompt, format text, `stt: SttOptions`), all frozen. `parse_profiles(table)` reads `[[server.profiles]]` with every key named and typed, refusing a duplicate name. `first_profile(settings)` copies the server's current settings (IC-9): `llm_model`, `llm_context`, `ROUTE_SYSTEM`, `FORMAT` with `HANDOFF_FORMAT` copied verbatim into `profiles.py` as `DEFAULT_FORMAT_TEXT`, Ollama's defaults left as `None` so the model's own apply, `stt_model`, `stt_compute_type` and today's speech values. `complaints(profile, settings, cache_type, models_root)` returns the IC-11 and IC-26 refusals as one-line strings: context below `llm_context`, KV cache over 1536 MiB at the cache type (144 KiB a token at `f16`, half at `q8_0`), chat max tokens over 1024, route prompt without exactly one `{agents}` or with another brace, speech directory lacking `model.bin`/`config.json`/`tokenizer.json`, compute type not in `STT_COMPUTE_TYPES`, beam size below 1, hotwords wording without exactly one `{hints}` or with another brace. `effective(settings)` gives the installed profile, or a profile built from `[server]` when none is installed, so the rest of the server has one shape to read.
- `src/autobot/config.py`: `_server` accepts the same five keys and ignores them (IC-10); `ServerConfig` is unchanged.
- `config/autobot.toml`: `console_port = 8301` under `[server]` with a comment; no profile.

**Done when:** `server/tests/test_profiles.py` shows a profile with `context = 4096` refused with a line naming `llm_context`, one at `f16` with `context = 12288` refused naming 1536 MiB, and the shipped `config/autobot.toml` parsing on both readers with `profiles == ()` and `console_port == 8301`; `make test` passes on the NUC.

## 2. Per-request options through the runtime

**Files:** modified `server/src/autobot_server/runtime.py`, `server/src/autobot_server/ollama.py`, `server/src/autobot_server/route.py`, `server/src/autobot_server/chat.py`, `server/src/autobot_server/stt.py`, `server/tests/server_fakes.py`, `server/tests/test_route.py`, `server/tests/test_chat.py`, `server/tests/test_stt.py`.

- `runtime.Request` gains `sampling: Sampling | None = None`; `Runtime.generate` and `FakeRuntime.generate` gain a `sampling` keyword. `Ollama.request_body` puts the set fields into `options` (`temperature`, `top_p`, `top_k`, `repeat_penalty`, `num_predict`) and `think`; a field left `None` is not sent, so the model's own default applies, as today. `keep_alive`, `format`, `tools` and `stream` stay as they are (IC-8).
- `Ollama.__init__` takes the model tag and context as now, plus nothing else; the per-job `Sampling` travels in the `Request`. `route.route_request(request, system=ROUTE_SYSTEM, sampling=None)` formats the given prompt; `route_endpoint(job, prompt, sampling)` and `chat_endpoint(job, model, sampling)` pass theirs.
- `stt.py`: `SttOptions` from `profiles.py` replaces `BEAM_SIZE`, `HOTWORDS_FORMAT` and the fixed `vad_filter`. `Whisper.transcribe(utterance, options)` passes `beam_size`, `vad_filter`, `vad_parameters={"threshold", "min_silence_duration_ms"}` when the filter is on, `hotwords`, `initial_prompt`; `hotwords(hints, wording)`. `WhisperJob` holds `options` and has `set_options(options)` for the per-request settings and `reconfigure(path, compute_type)` which drops the loaded model so the next `start` loads again.

**Done when:** a test shows `request_body` with a route `Sampling(temperature=0, top_k=20)` carrying `options.temperature == 0`, `options.top_k == 20`, `think == False` and no `top_p`; the fake speech model receives `beam_size=5`, `vad_filter=False` and `hotwords="Glossary: autobot, weather."` by default and `vad_parameters` when the filter is on.

## 3. The server built from a profile, the admin path and the lease

**Files:** new `server/src/autobot_server/admin.py`, `server/tests/test_admin.py`; modified `server/src/autobot_server/job.py`, `server/src/autobot_server/app.py`, `server/src/autobot_server/http.py`, `server/src/autobot_server/health.py`, `server/src/autobot_server/contract.py`, `server/src/autobot_server/__main__.py`, `server/contract/health.json`, `server/contract/contract.json`, `src/autobot/server/contract.py`, `server/tests/test_app.py`, `server/tests/test_health.py`, `server/tests/test_job.py`, `server/tests/test_contract.py`, `tests/server/test_contract.py`.

- `__main__.build` reads `profiles.effective(settings)` and builds the `Ollama` runtime, the route prompt, the two `Sampling`s and the `WhisperJob` from it (IC-9 "no profile installed" is the `[server]` fallback).
- `job.py`: `Job.reload()` sets the state to loading, forgets `_loaded`, and runs `start()` under the running lock. `Gated` wraps a `Readiness` and `Job`: while `gate()` returns a reason, `health()` reports not ready with it and `run`/`stream` raise `NotReady`; `route` and `chat` are gated by the lease, `stt` is not.
- `admin.py`: `Lease` (held-until on the clock, 10 minutes, `renew`, `release`, `reason() -> "held by the console" | ""`); `Reloader` which re-reads the config, computes the new effective profile, replaces the runtime's model and context, the route prompt and samplings, calls `reload()` on `route` and `chat`, and on `stt` only when the model path or compute type differ, otherwise `set_options`. `admin_endpoints(lease, reloader)` gives `POST /admin/hold`, `/admin/release`, `/admin/reload`, each answering `{"held": bool, "held_until_seconds": float, "reloaded": [...]}`.
- `app.py`: `App.handle` and `refuse` take `peer: str = ""`; `http.Handler` passes `self.client_address[0]`. A path under `/admin/` from a peer not in `("127.0.0.1", "::1", "::ffff:127.0.0.1")` is `403` even with the token; the token check stays first (IS-13). Each admin call leaves the same one log line.
- `health.py` and both contracts: `Health` gains `profile: str = ""`, `context: int = 0`, `hold: str = ""`, all `OMIT_EMPTY`; `health.json` shows them; `contract.json` goes to `"1.1"`. The NUC's `autobot.server.contract.Health` mirrors the three fields so its reader accepts the new body.
- `__main__` renews nothing: the lease lapses by itself; `keep_warm` is unchanged.

**Done when:** `test_admin.py` shows `/admin/hold` with the token from peer `127.0.0.1` making `/health` report `route` and `chat` not ready with reason `held by the console` while `stt` stays ready, the same call from peer `192.168.86.50` answered `403`, the hold gone after the fake clock passes 600 s, and a reload that changes only the beam size leaving the fake speech loader's load count unchanged while one that changes the compute type raises it by one; `tests/server/test_contract.py` reads the new `health.json`.

## 4. Ollama inspection and the pull

**Files:** modified `server/src/autobot_server/ollama.py`, `server/tests/server_fakes.py`; new `server/tests/test_ollama.py`.

- `Ollama.tags()` returns `ModelInfo(name, size_bytes, family, parameter_size, quantization)` from `/api/tags`; `ps()` returns `LoadedModel(name, size_vram_bytes)` from `/api/ps`; `show(tag)` returns the model's own default parameters from `/api/show` (`parameters` text parsed into a mapping) for the Parameters screen's "model's own default" column; `pull(tag)` posts `/api/pull` with `stream: true` and yields `PullProgress(status, total, completed)` lines, the total shown as soon as a line carries it; closing the iterator closes the connection, which is the cancel. `fits(info, context, cache_type)` says whether weights plus KV cache fit IS-10's 5120 + 1536 MiB.
- `FakeOllamaHttp` in `server_fakes.py`: an `Opener` that answers each path from canned bodies and records the requests and the closes.

**Done when:** `test_ollama.py` shows `tags()` parsing `qwen3:8b` with its family, parameter count and quantization, `pull()` yielding a progress whose `total` is set from the second line, and closing the iterator closing the fake reply.

## 5. The evaluation by profile, with speech-to-text

**Files:** new `server/eval/fixtures.jsonl`; modified `server/src/autobot_server/eval.py`, `server/tests/test_eval.py`, `Makefile`.

- `--profile NAME` measures that profile (candidate, installed or any); `--model` stays and measures the `[server]` settings with that tag, as today. The runtime and the requests take the profile's samplings and route prompt (step 2). The report gains `"profile": {<every field of IC-8>}` and is written to `run/server-eval-<profile name>.json`, the name made safe as `report_path` does.
- `server/eval/fixtures.jsonl`: one line per committed speech fixture with its file and the text it was synthesised from, taken from `tests/fixtures/audio/README.md` (`autobot.wav` "Autobot.", `hey_autobot.wav` "Hey, autobot.", `yo_autobot.wav` "Yo, autobot.", `unrelated_speech.wav` "The weather tomorrow looks fine for a walk in the park.", `near_miss_auto.wav` "Auto."). `room_noise.wav` and `echo-check.wav` are not in it.
- `score_stt(model, fixture, options, clock)` decodes the WAV with `decode_wav`, transcribes with the profile's `SttOptions` and the contract example's hints, and gives `word_errors`, `words`, `seconds`. `word_error_rate` is Levenshtein distance over words after lower-casing and stripping punctuation. The report's `"stt"` holds the rate over all fixtures, each fixture's line, and the time spread. `summary_lines` adds one line for it. The speech model is loaded through `WhisperJob` with the profile's model and compute type, only when `--profile` or `--stt` asks for it; `--no-stt` skips it.
- `favoured(reports)` (used by step 11): of the reports within both latency budgets, the best on `route.exact`, then on `route.json_validity` plus `chat.json_validity`; speech figures are not in it.
- `Makefile`: `server-eval` gains `PROFILE=` beside `MODEL=`.

**Done when:** `test_eval.py` shows a report built on `FakeRuntime` and a fake speech model holding the profile's fields, a word error rate of `0.2` for one wrong word in five, and `favoured` preferring the report with higher `exact` among two within budget; `make server-eval PROFILE=x` appears in the Makefile comment.

## 6. The console process and its dispatch

**Files:** new `server/src/autobot_server/console/__init__.py`, `console/__main__.py`, `console/app.py`, `console/sessions.py`, `console/server_link.py`, `console/static/index.html`, `console/static/console.js`, `console/static/console.css`, `server/tests/test_console_app.py`; modified `server/tests/server_fakes.py`, `server/pyproject.toml` (package data for `static/`).

- `__main__`: load settings, `require_server_host`, read the token with `read_token(token_path())`, bind `127.0.0.1:console_port` (the address a module constant, not a setting), print `cannot bind port 8301: <strerror>` and exit 1 when taken, log to `run/console.log`, serve until a signal.
- `sessions.py`: in-memory sessions keyed by a random cookie, each with a random CSRF token; `start()`, `check(cookie, header_token)`.
- `app.py`: `ConsoleApp.handle(method, path, headers, body) -> Response` reuses `app.Response`. Order: Host check (`403` unless `127.0.0.1:<port>` or `localhost:<port>`); for any method but `GET`, Origin check and session token in `X-Console-Token` (`403`); then the route table. `GET /` starts a session when the cookie is absent, sets `Set-Cookie: console=<id>; HttpOnly; SameSite=Strict; Path=/`, and serves `index.html` with the token embedded; every page response carries `Content-Security-Policy: default-src 'self'`; no `Access-Control-*` header is ever set. Static files are served from the package. The log line is `method path status seconds`. Every `GET` is read-only by construction: the route table has no `GET` that writes.
- `server_link.py`: `ServerLink(settings, token, opener)` with `health()`, `hold()`, `release()`, `reload()`, `route(body)`, `chat_stream(body)` to `http://127.0.0.1:<server port>`, the token in the header and nowhere else; a `Renewer` thread that renews a hold every 5 minutes while one is held. `FakeServerLink` in `server_fakes.py` records calls and answers canned health.
- `console.js` keeps the page's conversation in memory, draws what the dispatch answers, and has no logic beyond that (IC-23).

**Done when:** `test_console_app.py` shows `GET /` with `Host: 127.0.0.1:8301` answered `200` with the CSP header and a `Set-Cookie`, the same with `Host: gameon1:8301` answered `403`, a `POST` with the cookie but without `X-Console-Token` answered `403`, a `POST` with `Origin: http://evil.example` answered `403`, and the log list holding `GET / 200 0.000` and nothing of any body; `grep -r autobot_server/console -e "import autobot\b"` finds nothing.

## 7. The store: profiles written back with comments kept

**Files:** new `server/src/autobot_server/console/store.py`, `server/tests/test_console_store.py`.

- A port of `autobot.tui.config_edit`'s text editor into the server package (IC-7 forbids the import): `set_value(text, table, key, value)` for `[server]` keys, plus `set_profile(text, profile)` which replaces the `[[server.profiles]]` block whose `name` matches, or appends one at the end of the file, each key on its own line with the two prompts as multi-line basic strings, and `remove_profile` is not built. Every edit is verified by reparsing with `tomllib`, comparing against the expected mapping, and running `autobot_server.config.parse_settings`; the file is replaced atomically.
- `ProfileStore(path)`: `load()`, `save(profile)`, `set_names(installed, previous, candidate)`, `copy(source, new_name)`, with `complaints` from step 1 refusing a save (IC-11, IC-26).

**Done when:** `test_console_store.py` shows the shipped `config/autobot.toml` with one profile saved and `profile = "default"` set parsing on both readers, every comment line of the original present in the result, and a save of a profile with `beam_size = 0` refused with a line naming it.

## 8. Profiles, Status, Models and the Ollama service

**Files:** new `server/src/autobot_server/console/screens.py`, `server/tests/test_console_screens.py`; modified `console/app.py`, `console/static/*`, `server/tests/server_fakes.py`.

- `screens.py` holds the JSON each screen is drawn from, as functions of the store, the link, the Ollama client and an injected `run_command`. The dispatch exposes them under `/api/`.
- **Profiles** (IC-9): list with installed/previous/candidate marks; `copy`, `set-candidate`, `install`, `revert`. With no profiles, "New from current settings" calls `first_profile`. `install` and `revert` are two steps: `confirmation` answers the candidate's and the installed profile's reports side by side (from step 5's files), the IC-11/IC-26 marks, the plain lines "the candidate has no report", "the candidate's report fails IS-26's criterion", "the report has no speech-to-text measurement", and "this install reloads the speech model: the NUC transcribes with tiny.en until stt is ready" when model or compute type differ; `confirm` writes the names and calls `link.reload()`.
- **Status** (IC-12): `/health` jobs and reasons, `ps()` with VRAM per model, GPU used/free against the budget part by part, the three profile names, and the hold.
- **Models** (IC-12): `tags()` with `fits()` at the candidate's context and the service's cache type; `POST /api/models/pull` with a tag starts `pull()` at once and streams its progress as server-sent events, the tag and size first; closing the request cancels. Removal shows `ollama rm <tag>` and runs nothing.
- **Ollama service** (IC-14): `systemctl show ollama.service --property=Environment,ActiveState,FragmentPath` through `run_command`; shown with `sudo systemctl edit ollama.service` and `sudo systemctl restart ollama.service` as text. The cache type read from `OLLAMA_KV_CACHE_TYPE` there, `f16` when absent, is what steps 1 and 7 use.

**Done when:** `test_console_screens.py` shows an install with a candidate whose model differs from the installed one producing a confirmation that contains the speech-reload line and, after `confirm`, the store's `profile` and `previous_profile` swapped and `FakeServerLink.reloads == 1`; a revert swapping them back; a pull request producing a first event with the tag and the size; and the Models screen never calling a `rm`.

## 9. Parameters, Speech-to-text and Prompts

**Files:** new `server/src/autobot_server/console/explain.py`, `console/nuc_config.py`, `console/render.py`, `server/tests/test_console_render.py`, `tests/test_console_rendering.py`; modified `console/screens.py`, `console/static/*`, `server/tests/test_console_screens.py`.

- `explain.py`: the IC-13 and IC-26 tables as data, one `Explanation(setting, words, safe_range, recommended_route, recommended_chat, takes_effect)` each, the read-only rows (`keep_alive`, `OLLAMA_NUM_PARALLEL`, `format`, `tools`, `stream`, language, temperature) marked so; `marks(profile)` lists each value outside its safe range, used by the editors and the confirmation.
- **Parameters** and **Speech-to-text** screens edit the candidate's fields through the store, with the explanation, the model's own default from `show()`, and the value the server uses today beside each.
- `nuc_config.py`: reads `[[agents]]` and `[[routes]]` of the checkout's `config/autobot.toml` with `tomllib` into small frozen shapes (name, description, prompt, model, parameters, tools, commands, modes); nothing else of the file.
- `render.py`: `core_system_prompt(core, agents, format_text)` as `autobot.agents.core.system_prompt` renders it (personality, format text, handoff list of the agents whose model is `gemini`); `core_tools(core)` as `tools_of`; `route_agents(agents, routes)` as `autobot.cascade.route_request` builds the closed list; `route_preview(prompt, agents)` through `route.describe_agents`.
- **Prompts** screen (IC-15): edits the candidate's route prompt and format text; shows the route preview and the core prompt and tools read-only; a note says the format text does not reach the NUC.
- `tests/test_console_rendering.py` (NUC only, both packages installed): asserts `render.core_system_prompt(...)` equals `autobot.agents.core.system_prompt(config.agent("core"), handoff_agents(config))`, the tools equal `tools_of`, and `route_agents` equals `autobot.cascade.route_request("x", config).agents`, all from the shipped file.

**Done when:** `tests/test_console_rendering.py` passes on the NUC; `test_console_screens.py` shows the Parameters JSON with eleven rows, `temperature` recommended `0` for routing and `0.7` for chat, and a candidate with `chat.temperature = 1.5` marked; the Speech-to-text JSON with ten rows, two read-only.

## 10. The Playground and the hold

**Files:** new `server/src/autobot_server/console/playground.py`, `server/tests/test_console_playground.py`; modified `console/app.py`, `console/server_link.py`, `console/static/*`.

- **Routing**: `POST /api/playground/route` with a transcript; installed profile through `link.route` with `render.route_agents`; candidate through `Ollama.generate` with the candidate's prompt and sampling, read with `route.read_answer`. Answer: agent, mode, confidence, parameters, seconds.
- **Chat**: `POST /api/playground/chat` with the page's messages; the system prompt from `render.core_system_prompt` with the chosen profile's format text and `response_schema` from the core's handoff list, as the NUC builds it. Installed: `link.chat_stream` passed through as server-sent events; candidate: `Ollama.generate(stream=True)` wrapped in `chat.EventStream`. The console adds `event: timing` with the first-token seconds and, at the end, the summary and detail taken apart as AG-4 does (a JSON object's `summary` and `detail`) and the tokens.
- **Dry run**: `POST /api/playground/tools` with the core's tools or a typed schema (`contract.Tool.from_json`), `stream: false`; the answer's `tool_calls` are shown and nothing is run or sent back.
- **Stop**: the dispatch returns a streamed `Response`; `http.HangUpWatch` in the console's own server closes the body on the browser's hang-up, and the body's `close` closes the upstream reply (the server's or Ollama's), which is EC-11's cancel. A stopped answer is not sent to the page's conversation (the page adds only an answer that reached `done`).
- **Hold** (IC-17): `displaces(candidate, installed)` is model tag or context differing. `POST /api/playground/run` with `confirmed: false` on a displacing candidate answers `{"confirm": "the NUC will fall back while this runs"}`; with `confirmed: true` it calls `link.hold()` first, runs, then `link.release()`; `POST /api/playground/leave` releases. The page says a NUC request may wait or time out meanwhile.

**Done when:** `test_console_playground.py` shows a candidate chat whose fake Ollama reply is closed when the console's response body is closed, nothing appended to the returned conversation, an installed route answered with the server's agent and the seconds, a dry run answering two tool calls and `FakeOllamaHttp` receiving no tool message, and a displacing candidate first answering the confirm line and then `FakeServerLink.holds == 1` and `releases == 1` around the run.

## 11. The Evaluation screen

**Files:** new `server/src/autobot_server/console/evaluation.py`, `server/tests/test_console_evaluation.py`; modified `console/app.py`, `console/static/*`.

- `Runner(spawn)` starts `python -m autobot_server.eval --profile <name>` with `.venv-server`'s interpreter as a subprocess, one at a time (a second request while one runs is `409` with "an evaluation is running"), and streams its stdout lines as server-sent events; a displacing profile goes through the IC-17 confirm-and-hold of step 10 first.
- `reports()` lists `run/server-eval-*.json`, each with its profile's settings; `side_by_side(names)` tabulates right agent, exact, JSON validity for routing and chat, route median/p95/max against 1.5 s, chat first token against 2.0 s, word error rate and transcription time; `favoured` from step 5 marks one; IS-26's criterion is shown in its words.

**Done when:** `test_console_evaluation.py` shows a fake subprocess's three lines arriving as three events, a second run refused `409` while the first is open, and two report files tabulated with the one favoured marked and the speech figures present but outside the mark.

## 12. Runtime control and the checks on `GAMEON1`

**Files:** new `server/src/autobot_server/console/control.py`, `deploy/autobot-console.service`, `server/tests/test_console_control.py`; modified `Makefile`, `server/pyproject.toml`.

- `control.py` mirrors `autobot_server.control`: `up` (unit when installed, else detached with `run/console.pid`, waiting for the `serving` line in `run/console.log`), `down`, `status` (running, `http://127.0.0.1:<port>/`, the installed and candidate names, the hold from `/health`), `logs` (`--follow`), `install` (render `deploy/autobot-console.service` to `~/.config/systemd/user/`, enable, linger, start). Every subcommand calls `require_server_host`.
- `deploy/autobot-console.service`: `ExecStart=@REPO_ROOT@/.venv-server/bin/python -m autobot_server.console`, `After=autobot-server.service` without `Requires`, output appended to `run/console.log`, `Restart=on-failure`, `RestartPreventExitStatus=2`.
- `Makefile`: `console-up`, `console-down`, `console-status`, `console-logs` (`FOLLOW=1`), `console-install`, each on `server-venv-check` with a `## GAMEON1:` summary; `server-test` (`$(SERVER_PYTHON) -m pytest server/tests`), `server-lint` (`ruff check server` and `ruff format --check server`), `server-typecheck` (`mypy --strict server/src server/tests`, paths given so the root `files` list is not used there).
- `server/pyproject.toml`: `dev = ["mypy>=1.10", "pytest>=8", "ruff>=0.5"]`; `make server-setup` installs `'./server[gpu,dev]'`.

**Done when:** a bare `make` lists the five `console-*` targets and the three `server-*` checks; `test_console_control.py` shows `main(["status"])` on hostname `branch` exiting 1 with the IS-25 line, and `render_unit` of the console template holding no `@` placeholder; `make server-test`, `make server-lint` and `make server-typecheck` pass on `GAMEON1`, and `make test`, `make lint`, `make typecheck` pass on the NUC.

## 13. Choices the spec leaves open

1. **The admin path is `/admin/hold`, `/admin/release`, `/admin/reload`, `POST` only**, under `/admin/` so that it is outside `/v1` and cannot be mistaken for a job endpoint (IC-6).
2. **The peer address reaches `App.handle` as a keyword argument**, filled by `http.Handler` from the socket, so the loopback check stays inside the pure dispatch and is tested there.
3. **The hold is a gate on the `route` and `chat` jobs**, a wrapper that reports not ready while the lease stands, rather than a state inside `Job`; `stt` is not gated, since a hold is about the card the language model uses.
4. **`/health` gains three optional fields and the contract goes to `1.1`**, both contract copies updated in the same step, because the NUC's reader refuses an unknown key.
5. **The comment-keeping TOML editor is copied into the server package** rather than shared, because the console cannot import `autobot` (IC-7); the NUC's rendering test is the same pattern the two configuration readers already follow.
6. **A profile has no delete**; the spec names copy, install and revert only, and the owner can remove a block from the file by hand.
7. **The sampling options travel in `Request`**, so `eval.py`, the Playground and the server send exactly the same body for a profile (IC-7).
8. **The speech fixtures' texts live in `server/eval/fixtures.jsonl`**, a committed label file like `utterances.jsonl`, rather than being parsed out of the fixtures' README.
9. **The CSRF token header is `X-Console-Token`**, and sessions are a dictionary in the console process.
10. **The console polls `/health` and `/api/ps` only when the Status screen is open**, every 5 s, the server's own `poll_up_seconds`.

## 14. Out of scope

- Moving agents to tools, or any change to `[[routes]]` or the agents' modes.
- Cancel, the reflexes and barge-in on the NUC (the edge control plane spec).
- Text-to-speech on `GAMEON1` and any `CN-2` question.
- Carrying a profile's format text to the NUC; the NUC keeps sending its own `FORMAT`.
- Deleting a profile, or editing a profile other than the candidate.
- Any firewall rule, tunnel or LAN reach for the console.
- The documentation changes the spec lists, which are recorded below for the files that need them.

## Settled without asking

- **Derived (IC-7).** The console cannot import `autobot`, so it carries its own TOML text editor and its own reader of `[[agents]]`/`[[routes]]`, and the NUC-side test of IC-24 keeps them equal.
- **Derived (IC-9).** With no profile installed the server builds its jobs from `[server] llm_model`, `llm_context`, `stt_model`, `stt_compute_type` and the built-in speech values, through one `effective()` shape, so IC-25 holds by construction.
- **Derived (IC-6, EC-11).** The console's Stop is a closed connection, carried upstream by closing the response body under the console's own `HangUpWatch`; no cancel endpoint is added.
- **Derived (IC-21).** The console's only openers point at `127.0.0.1:<server port>` and `[server] runtime_url`; no audio route exists, and the evaluation reads the fixtures in a subprocess.
- **Derived (IS-13, IC-4).** The console reads the token with the server's own `read_token(token_path())` and holds it in the process only; the fake token in tests is a stand-in in a temporary directory.
- **Default.** The KV cache type the refusals use is read from `ollama.service`'s `OLLAMA_KV_CACHE_TYPE`, `f16` when absent, because the console already reads the unit for IC-14.
- **Default.** `make server-eval` keeps `MODEL=` beside `PROFILE=`, so the existing way of measuring a tag still works while no profile exists.
- **Default.** The word error rate is Levenshtein over lower-cased words without punctuation, the usual measure and simple to test.

## Changes needed elsewhere

- **docs/decisions/0008-web-console-on-gameon1-ADR.md.** New: a loopback-only web console on `GAMEON1`, superseding ADR 0006's "no web interface" for that host only.
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** IS-1, IS-7, IS-8, IS-9, IS-10, IS-11, IS-16, IS-25, IS-26 as the console spec's "Changes needed elsewhere" lists; IS-22 to note the contract is `1.1` with three optional `/health` fields.
- **AGENTS.md.** Describe the console, its targets and tests, how checks run on `GAMEON1`, and the new prohibitions (token file, shown commands, pulls, off-loopback binds, firewall rules, playground text).
- **docs/context/CONVENTIONS.md.** "Control layers" and "Layout" as the spec lists.
- **docs/context/ARCH.md.** The console as a part on `GAMEON1` with its three seams.
- **docs/context/SCHEMA.md.** `[[server.profiles]]` and its fields, the four new `[server]` keys, the report's `profile` and `stt` parts, the `/health` fields.
- **docs/context/GLOSSARY.md.** The terms the spec lists.
- **docs/context/INFRASTRUCTURE.md.** The console's unit, port, bind and log under "The server as it runs on `GAMEON1`".
- **tests/fixtures/audio/README.md.** Note that `server/eval/fixtures.jsonl` carries the clips' texts for the speech-to-text evaluation and must change with them.

## Open Questions

None.
