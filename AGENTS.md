# Agents Guide for autobot

This file orients the coding agents that work in autobot: what to read first, what to run before they report, and what they must never touch. autobot is a personal always-on voice assistant: a local wake-word listener and local speech-to-text and text-to-speech, a rules layer that validates queries before any AI call, and persistent Gemini ADK agents whose memory lives on the local machine. `AGENTS.md` is prescriptive: when an agent's behaviour and this file disagree, the agent is wrong. It carries no YAML frontmatter because agent tools read it as plain markdown.

## Context map (start here)

Read the context documents in `docs/context/` before searching the codebase. Each one covers one subject:

1. [BRIEF.md](docs/context/BRIEF.md): what autobot is, who it is for, and what it is not.
2. [GLOSSARY.md](docs/context/GLOSSARY.md): the project's vocabulary: wake phrase, rule, agent, session, memory, and the named tools.
3. [CONVENTIONS.md](docs/context/CONVENTIONS.md): coding, naming, layout, and documentation conventions.
4. [CONSTRAINTS.md](docs/context/CONSTRAINTS.md): the rules that must never break. Speech-to-text, wake-word detection and text-to-speech are processed locally, never by a cloud service. They override any plan or spec that disagrees.
5. [SCHEMA.md](docs/context/SCHEMA.md): the shared shapes: the configuration file, wake phrase configuration, the `WakeEvent` and `ScoreEvent`, the voice dataset's manifest line, the model evaluation file, rules, agent definitions, agent state.
6. [ARCH.md](docs/context/ARCH.md): the parts (listener, wake-word training and the voice dataset, speech, rules, agent host, the terminal user interface that is the application, local store, and the Make runtime control layer) and the seams between them.
7. [INFRASTRUCTURE.md](docs/context/INFRASTRUCTURE.md): the Intel NUC and the Google Cloud project.

`docs/decisions/` holds the decisions made so far. ADR 0001 and ADR 0003 still read `proposed` because a decision is never edited in place; ADR 0004 records their acceptance, ADR 0005 records the wake-word engine, and ADR 0006 records that the full-screen terminal user interface is the application and that the wake-word model is trained on the owner's voice first, superseding parts of ADR 0005. `docs/specs/active/` holds the specs for the wake-word listener, the wake-word training studio, rules-first routing, and agent sessions; the last two are stubs. `docs/plans/active/` holds `headless-wake-word-prototype-PLAN.md`, the plan the listener was built from, and `wake-word-training-studio-PLAN.md`, the plan the studio was built from, which supersedes steps 6 and 7 of the first.

The code is one Python package, `autobot`, under `src/`: the listener in `src/autobot/listener/`, the wake-word training, the voice dataset, the evaluation and the install in `src/autobot/wakeword/`, the terminal user interface, which is the application, in `src/autobot/tui/`, the agents (`echo`, `question`, `weather`, `time`, `camera` and `introduce`), their tree, their two-part responses, the confirmations and the shared words in `src/autobot/agents/`, autobot's side of Google Cloud (what it needs there, the checks, the `gcloud` commands it shows) in `src/autobot/gcp/`, the configuration loader in `src/autobot/config.py`, the model fetcher in `src/autobot/fetch_models.py`. Tests are under `tests/`, configuration is `config/autobot.toml`, and the systemd unit template is in `deploy/`.

## What to run before reporting

If you are not running inside cr2, read `.agents/skills/cr2-conformance/SKILL.md` before you write any file in this repository, and run `node .agents/skills/cr2-conformance/scripts/check.mjs` before you report.

Run all three checks, and report only when all three pass:

- `make test` runs the tests with `pytest`.
- `make lint` runs `ruff check` and `ruff format --check`.
- `make typecheck` runs `mypy` in strict mode over `src` and `tests`.

`make setup` creates `.venv` and installs the package with its dev extras; the three checks stop with a one-line message until it has been run.

The tests open no microphone, no speaker and no network connection. They do need the local model files under `models/`, which is not committed. `make fetch-models` downloads the published ones (Silero VAD, faster-whisper `tiny.en`, the acknowledgement's piper voice `en_US-joe-medium`, openWakeWord's feature models, the sherpa-onnx keyword-spotting model of the `sherpa_kws` kind, and the Census zip-code table `models/geo/zcta.tsv`, which the weather agent turns a zip code into coordinates with); the `autobot` wake-word model, `models/wakeword/autobot.onnx`, is not published anywhere and comes from `make train-wakeword`, which takes hours and writes a candidate that only the interface installs. When a model file is missing the run fails with a message naming it. That is a missing file to report, not a test to skip and not a reason to download or train anything from inside a test.

An agent also reads its changes back against the context documents above, and in particular checks them against `CONSTRAINTS.md`. A change to the listener's speech path keeps it offline: see "Local-only speech" in `CONVENTIONS.md`. One call is built that is not offline: inside a session, after a wake, the listener can send a stretch of speech to the inference server's `/v1/stt`, on the house LAN (EC-14). It does so only while `[server] stt_enabled` is on, which ships `false` because `CN-1` is not yet amended. The wake word and the reflexes are never sent anywhere.

The first wake-word test is built, and its wake phrase is `autobot`. People rarely say the word, so it is the first test wake phrase. The WAV fixtures it runs from, in `tests/fixtures/audio/`, are placeholders synthesised with piper-tts, not yet recordings of a person on the NUC; `tests/fixtures/audio/README.md` says how to replace them: by exporting one chosen clip at a time from the Dataset screen of the interface, never as a side effect of recording.

The tests never read or write the owner's recordings. They build their own small voice dataset from the committed fixtures, in a temporary directory.

The agents are tested with fakes for every way out of the machine: the language model, the weather lookup, the read of a secret, the start of a local command and the wall clock (`tests/agents/agent_fakes.py`). No test asks a model, looks up weather or starts the camera commands. The weather agent's API key is read only through `autobot.gcp.client`, as the service account, and never by an agent or a test.

The tests never reach Google Cloud and never read a key. Everything under `src/autobot/gcp/` is tested against the fake Google Cloud in `tests/gcp/gcp_fakes.py`, and the key file a test needs is an empty stand-in in a temporary directory. A test that needs the real project stops and says so.

## Runtime control and audio checks

The terminal user interface is the application, and the `Makefile` is the runtime control layer beside it. No web interface, PWA or wall UI is built (ADR 0006). An agent builds runtime, platform and hardware controls as a `make` target or as a screen of the terminal user interface, and nowhere else:

- **Make.** The `Makefile` handles runtime control. A bare `make` prints a summary of the available commands. `make up`, `make down`, `make status` and `make logs` control the listener, through `python -m autobot.listener.control`; `backend-up` and `backend-down` are aliases. The only front-end target is `make launch`, which opens the application. `make fetch-models` is the only target that downloads anything. `make train-wakeword` trains a wake-word candidate (`models/wakeword/candidate.onnx` and `candidate.json`), runs for hours the first time, and is resumable, so an agent starts it detached and does not wait for it. It installs nothing: it touches neither the installed model nor `config/autobot.toml`.
- **Terminal user interface.** A full-screen `curses` interface in the manner of a mid-90s bulletin board, with three colour themes; `make launch` opens it. Its first job is the wake-word training studio, and its main screen always shows where the listener stands: *untrained*, *recording*, *candidate ready*, *installed* or *listener down*. The studio screens are Recording session, Train the model, Candidate (compare, install, revert), Live monitor and Dataset; the settings screens are Audio, Wake phrase, Service, Host, Agent editor, Agent routing, Word lists and Google Cloud. The face is not a menu entry: Tab on the main menu opens it, and Tab or Esc leaves it. On the face a wake starts a session, a command routes to an agent, and `cancel` goes back one level. Its detail panel is a game screen: the agent tree as a map with a small autobot walking it, and the running agent's view while one runs. The agents are `echo`, `question`, `weather` (and its mode `forecast`), `time`, `camera` (also `cameras`) and `introduce`. The **Agent editor** walks the same tree and edits an agent's definition, the `[[agents]]` table of `config/autobot.toml`, never its code; **Word lists** edits the yes words, the no words and the global action keywords of `[words]`. The `camera` agent starts the local commands of its definition in `assistant/`, detached, on the NUC only, and their output goes to `run/agents.log`; an agent never starts those commands itself (`CLAUDE.md`). The Google Cloud screen walks the owner through connecting autobot to the Google Cloud project as its own service account, in eight steps (Project, APIs, Service account, Key, Secret Manager, Gemini, Rate limits, Cloud Storage); it shows the `gcloud` commands that fix what is missing and writes them as scripts under `run/gcp/`, and it never runs one: the owner does. It is a front: it holds no configuration of its own, writes every setting to `config/autobot.toml`, reaches the listener only through `python -m autobot.listener.control` as a subprocess and the event stream on `run/listener.sock`, and keeps its logic in modules that do no drawing, which is where its tests run. Later jobs of the application are further screens of this interface. It needs a terminal, so an agent without one uses the `make` targets and `python -m autobot.listener.control` instead, or runs it in a pseudo-terminal.

An agent that tries the interface out points it away from the real directories with three environment variables, read only by `python -m autobot.tui`: `AUTOBOT_VOICE_DIR` replaces `data/voice/`, `AUTOBOT_FIXTURE_DIR` replaces `tests/fixtures/audio/`, and `AUTOBOT_MODELS_ROOT` replaces the repository root as the directory the model files are looked for under. `AUTOBOT_CONFIG` loads another configuration file. The listener is not told about the first three.

Build the checks for the local audio hardware on the NUC as a plain `make` target or inside the terminal user interface, so that an agent can test and control the audio hardware itself. The audio hardware check target is `make audio-check`. It lists the audio devices, records two seconds from the microphone, prints the level, and plays the recording back. It runs on the NUC only: this machine's hostname must equal `host.nuc_hostname` in `config/autobot.toml`. On any other machine it fails with a clear message, because the NUC's local audio hardware is what is being checked. The listener, the installer of its systemd unit and, in the interface, the recording session, the live monitor and the install of a model refuse in the same way. Each new target must appear in the bare `make` summary, which is built from the `## ` comment on the target's rule line.

The listener reads the microphone through an echo canceller, so that autobot does not hear itself (edge control plane spec EC-3). It is PipeWire's echo-cancel module, set up by two drop-ins in the repository: `deploy/pipewire/autobot-echo-cancel.conf` makes the nodes `autobot_ec_source` and `autobot_ec_sink`, and `deploy/alsa/autobot-echo-cancel.conf` gives each an ALSA device of the same name, which is what `[audio] input_device` and `output_device` name. Four targets go with it, all on the NUC only:

- `make echo-cancel-status` says whether the nodes and their audio devices are there. It changes nothing.
- `make echo-cancel-install` copies the drop-ins under `~/.config/pipewire/` and `~/.config/alsa/` and restarts PipeWire, which interrupts whatever is playing. It refuses while the listener runs, and takes its change back when the nodes do not appear. `make echo-cancel-uninstall` removes them the same way.
- `make echo-check` measures the canceller: it plays `tests/fixtures/audio/echo-check.wav`, autobot's own voice saying the wake phrase and every reflex, ten times through the speaker, about three minutes of sound, and reports how far the cancelled input is below the raw one and whether a wake or a reflex was heard in it. `TALK=1` adds ten tries in which the owner says a reflex over the playback, so it needs him at the terminal. It refuses while the listener runs, and keeps its recordings in memory only.

The listener refuses to start while either node is missing, and never falls back to the raw microphone (EC-17). An agent never edits the drop-ins' installed copies under `~/.config/`: it changes the files under `deploy/` and the install target copies them.

## What not to touch

- Never read or write secrets: `.env`, `.env.*`, or any credential file. Google Cloud credentials for the Gemini project are secrets. The service account's key at `[gcp] credentials_file` in `config/autobot.toml` (by default `secrets/service-account-autobot-agent.json`) and everything else under `secrets/` are credential files: never read, copy, move or print them, and never create one.
- Never run a `gcloud` command the Google Cloud screen shows, or a script it writes under `run/gcp/`, and never run `gcloud` with the owner's login for any other reason. Those commands change the owner's project with the owner's credentials, and only the owner runs them. An agent that needs something set up in Google Cloud says which step of the screen shows the command.
- Never introduce a cloud service, API or hosted model for speech-to-text, wake-word detection or text-to-speech. `CONSTRAINTS.md` `CN-1` and `CN-2` forbid it. A task that seems to need one stops and says so.
- Never commit, copy off the NUC, upload or send anywhere the owner's recordings in `data/voice/`, or anything computed from them: they are never committed and never leave the NUC (TS-5). An agent that needs a voice dataset works against a scratch directory (`AUTOBOT_VOICE_DIR`, or `--dataset` for the training), not the owner's.
- Never move agent memory or agent state off the local machine. The intake makes local persistence a core purpose of the server; see `docs/decisions/0002-gemini-adk-agents-with-local-state-ADR.md`.
- Never write inside `.git/`, and never commit, push, or rewrite history unless a person asks.
- Never edit CR2's run records under `prompts/<author>/`. They are write-once history.
- Never edit an existing Architectural Decision Record in `docs/decisions/` in place. Record a change of mind as a new, higher-numbered decision.
- Never edit CR2's project configuration under `.cr2/` unless the task is about it.

## Open Questions

- On a fresh checkout `make test` cannot pass until the wake-word model has been trained, which takes hours. Should a trained `autobot.onnx` be kept somewhere a checkout can copy it from?
