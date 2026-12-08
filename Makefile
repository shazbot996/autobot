# autobot runtime control layer (AGENTS.md, "Runtime control and audio checks").
#
# A bare `make` prints the summary. Every target carries a `## ` comment on its
# rule line; the `help` target builds the summary from those comments, so a new
# target appears in the summary as soon as it has one.
#
# Each target lives in its own block between `# ---` rules. Every target here
# is built: none is a stub.

.DEFAULT_GOAL := help
SHELL := /bin/bash

VENV   := .venv
PYTHON := $(VENV)/bin/python

# The inference server's own environment, on GAMEON1 only (IS-25).
SERVER_VENV   := .venv-server
SERVER_PYTHON := $(SERVER_VENV)/bin/python

# Fails with one line when `make setup` has not been run.
.PHONY: venv-check
venv-check:
	@test -x $(PYTHON) || { echo "no $(VENV): run 'make setup' first" >&2; exit 1; }

# Fails with one line off GAMEON1, and when `make server-setup` has not been run.
.PHONY: server-venv-check
server-venv-check:
	@PYTHONPATH=server/src python3 -m autobot_server.hostcheck
	@test -x $(SERVER_PYTHON) || { echo "no $(SERVER_VENV): run 'make server-setup' first" >&2; exit 1; }

# --- help -------------------------------------------------------------------
.PHONY: help
help: ## Print this summary of the available commands
	@echo "autobot: make targets"
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) \
		| awk -F ':.*## ' '{ printf "  %-20s %s\n", $$1, $$2 }'
	@echo "\`make launch\` opens the application: the full-screen terminal user interface."

# --- setup ------------------------------------------------------------------
.PHONY: setup
setup: ## Create .venv and install autobot with its dev extras
	@test -x $(PYTHON) || python3 -m venv $(VENV)
	$(PYTHON) -m pip install --quiet --upgrade pip
	$(PYTHON) -m pip install --quiet --editable '.[dev]'
	# The inference server's package, without its `gpu` extra: on the NUC it
	# is only linted, type-checked and tested, on fakes (IS-12).
	$(PYTHON) -m pip install --quiet --editable ./server

# --- test -------------------------------------------------------------------
.PHONY: test
test: venv-check ## Run the tests (pytest; no microphone, speaker or network)
	$(PYTHON) -m pytest

# --- lint -------------------------------------------------------------------
.PHONY: lint
lint: venv-check ## Check linting and formatting (ruff)
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

# --- typecheck --------------------------------------------------------------
.PHONY: typecheck
typecheck: venv-check ## Run the static type checker (mypy)
	$(PYTHON) -m mypy

# --- up ---------------------------------------------------------------------
.PHONY: up
up: venv-check ## Back end: start the listener (the systemd unit when it is installed)
	@$(PYTHON) -m autobot.listener.control up

# --- backend-up -------------------------------------------------------------
.PHONY: backend-up
backend-up: up ## Back end: alias of `up`

# --- down -------------------------------------------------------------------
.PHONY: down
down: venv-check ## Back end: stop the listener
	@$(PYTHON) -m autobot.listener.control down

# --- backend-down -----------------------------------------------------------
.PHONY: backend-down
backend-down: down ## Back end: alias of `down`

# --- status -----------------------------------------------------------------
.PHONY: status
status: venv-check ## Show whether the listener runs, with uptime, CPU and memory
	@$(PYTHON) -m autobot.listener.control status

# --- logs -------------------------------------------------------------------
# `make logs` prints the end of run/listener.log; `make logs FOLLOW=1` follows it.
.PHONY: logs
logs: venv-check ## Print the end of the listener log (FOLLOW=1 keeps following it)
	@$(PYTHON) -m autobot.listener.control logs $(if $(FOLLOW),--follow)

# --- audio-check ------------------------------------------------------------
.PHONY: audio-check
audio-check: venv-check ## Check the NUC's audio hardware: list devices, record 2 s, play it back (NUC only)
	@$(PYTHON) -m autobot.audio_check

# --- echo-check -------------------------------------------------------------
# Plays tests/fixtures/audio/echo-check.wav ten times and measures the echo
# canceller (edge control plane spec EC-4): how far the cancelled input is
# below the raw one ([audio] raw_input_device), and whether tiny.en hears a
# wake or a reflex in it. `make echo-check TALK=1` adds ten double-talk tries,
# a reflex said over the playback. It refuses while the listener runs, and
# keeps the recordings in memory only.
.PHONY: echo-check
echo-check: venv-check ## Measure the echo canceller on the NUC: attenuation, self-triggers, double-talk (TALK=1; NUC only)
	@$(PYTHON) -m autobot.echo_check $(if $(TALK),--talk)

# --- echo-cancel-install ----------------------------------------------------
# The echo canceller the listener needs (edge control plane spec EC-3):
# PipeWire's echo-cancel module with the WebRTC backend, as the two nodes
# [audio] input_device and output_device name. It copies
# deploy/pipewire/autobot-echo-cancel.conf to ~/.config/pipewire/pipewire.conf.d/
# and deploy/alsa/autobot-echo-cancel.conf to ~/.config/alsa/, and restarts
# PipeWire, which interrupts whatever is playing. It refuses while the
# listener runs, and takes its change back when the nodes do not appear.
.PHONY: echo-cancel-install
echo-cancel-install: venv-check ## Install the echo canceller's PipeWire and ALSA drop-ins and restart PipeWire (NUC only)
	@$(PYTHON) -m autobot.listener.echo_cancel install

# --- echo-cancel-uninstall --------------------------------------------------
.PHONY: echo-cancel-uninstall
echo-cancel-uninstall: venv-check ## Remove the echo canceller's drop-ins and restart PipeWire (NUC only)
	@$(PYTHON) -m autobot.listener.echo_cancel uninstall

# --- echo-cancel-status -----------------------------------------------------
.PHONY: echo-cancel-status
echo-cancel-status: venv-check ## Say whether the echo canceller's nodes and audio devices are there (NUC only)
	@$(PYTHON) -m autobot.listener.echo_cancel status

# --- deck-up ----------------------------------------------------------------
# The daemon serves the deck, the browser console, over HTTPS on [deck] port
# of the NUC's LAN address (deck spec DK-39). The deck-* targets mirror `up`,
# `down`, `status` and `logs`; all but `deck-status` and `deck-logs`, which
# only read, refuse off the NUC with one line.
.PHONY: deck-up
deck-up: venv-check ## Deck: start the daemon and print the deck's address (the systemd unit when it is installed; NUC only)
	@$(PYTHON) -m autobot.daemon.control up

# --- deck-down --------------------------------------------------------------
.PHONY: deck-down
deck-down: venv-check ## Deck: stop the daemon (NUC only)
	@$(PYTHON) -m autobot.daemon.control down

# --- deck-status ------------------------------------------------------------
.PHONY: deck-status
deck-status: venv-check ## Deck: show whether the daemon runs, its address, the sessions open and the devices connected
	@$(PYTHON) -m autobot.daemon.control status

# --- deck-logs --------------------------------------------------------------
# `make deck-logs` prints the end of run/daemon.log; FOLLOW=1 follows it.
.PHONY: deck-logs
deck-logs: venv-check ## Deck: print the end of the daemon log (FOLLOW=1 keeps following it)
	@$(PYTHON) -m autobot.daemon.control logs $(if $(FOLLOW),--follow)

# --- deck-install -----------------------------------------------------------
# Installs the unit and nothing more: it neither starts nor enables it.
# `python -m autobot.daemon.control enable` starts it at boot.
.PHONY: deck-install
deck-install: venv-check ## Deck: install the daemon's systemd user unit (NUC only)
	@$(PYTHON) -m autobot.daemon.control install

# --- deck-cert --------------------------------------------------------------
# Makes the deck's own certificate authority and server certificate under
# secrets/deck/ with openssl (DK-38), and prints the path of the authority's
# certificate, the one file a device is given to trust. It refuses to
# overwrite an authority that is already there.
.PHONY: deck-cert
deck-cert: venv-check ## Deck: make the deck's certificate authority and certificate under secrets/deck/ (NUC only)
	@$(PYTHON) -m autobot.deck.cert

# --- launch -----------------------------------------------------------------
.PHONY: launch
launch: venv-check ## Open the application: the wake-word training studio and the settings screens, the Deck screen among them
	@$(PYTHON) -m autobot.tui

# --- fetch-models -----------------------------------------------------------
# The only target that downloads. `make fetch-models` fetches what the listener
# and the tests need; `make fetch-models TRAIN=1` adds the voices and data sets
# `make train-wakeword` needs (ACAV_GB gigabytes of openWakeWord's negative
# features, of 17, and about 3 GB besides). Resumable.
ACAV_GB ?= 12
.PHONY: fetch-models
fetch-models: venv-check ## Fetch the model files into models/ (TRAIN=1 adds the training voices and data)
	@$(PYTHON) -m autobot.fetch_models $(if $(TRAIN),--training --acav-gb $(ACAV_GB))

# --- train-wakeword ---------------------------------------------------------
# Trains the wake-word model on the CPU and writes it as a candidate
# (models/wakeword/candidate.onnx and candidate.json), which the interface
# (`make launch`) compares and installs: the installed model and
# config/autobot.toml are never touched here. The recordings in data/voice/ are
# trained on beside the synthetic speech, with the held-out share kept for the
# evaluation; with no recordings it trains on synthetic speech alone. The first
# run takes hours and is resumable: run it again and it carries on. Once the
# synthetic speech is cached a run takes about half an hour. Variables:
#   SCALE    how much speech to synthesise (1 is about 23,000 clips and takes
#            about 25 minutes; a larger SCALE keeps what a smaller one made)
#   STEPS    training steps
#   THREADS  worker processes
#   ACAV_GB  gigabytes of openWakeWord's negative features to fetch and use
#   PHRASE   the wake phrase (default: the first one in config/autobot.toml)
#   TRAIN_ARGS  anything else for `python -m autobot.wakeword.train`, such as
#            --no-exclude-near-homophones (train on the sound-alikes that are
#            left out by default) or --dataset DIR (another voice dataset)
# The first run installs the `train` extra into .venv (the CPU build of torch)
# and fetches the training data; after that nothing is downloaded.
SCALE   ?= 10
STEPS   ?= 50000
THREADS ?= 8
TORCH_INDEX := https://download.pytorch.org/whl/cpu
.PHONY: train-wakeword
train-wakeword: venv-check ## Train a wake-word candidate for the interface to install; hours, resumable (SCALE=10 STEPS=50000 THREADS=8 ACAV_GB=12)
	@$(PYTHON) -c "import onnx, scipy, soundfile, torch" 2>/dev/null || { \
		echo "installing the training extras into $(VENV) (CPU torch)"; \
		$(PYTHON) -m pip install --quiet --index-url $(TORCH_INDEX) torch \
		&& $(PYTHON) -m pip install --quiet --editable '.[train]'; }
	@$(PYTHON) -m autobot.fetch_models --training --acav-gb $(ACAV_GB)
	@$(PYTHON) -m autobot.wakeword.train --scale $(SCALE) --steps $(STEPS) \
		--threads $(THREADS) $(if $(PHRASE),--phrase "$(PHRASE)") $(TRAIN_ARGS)

# --- the inference server (GAMEON1) -------------------------------------------
# The targets below run on GAMEON1, the GPU inference server, inside its WSL
# distribution; each refuses on any other host (IS-25). `server-ping` is the
# NUC's, and `server-token` runs on both. The Windows, router and `apt` steps
# that come first are the owner's: docs/context/INFRASTRUCTURE.md lists them.

# --- server-setup -----------------------------------------------------------
.PHONY: server-setup
server-setup: ## GAMEON1: create .venv-server and install the server with its GPU extras and its checks
	@PYTHONPATH=server/src python3 -m autobot_server.hostcheck
	@test -x $(SERVER_PYTHON) || python3 -m venv $(SERVER_VENV)
	$(SERVER_PYTHON) -m pip install --quiet --upgrade pip
	$(SERVER_PYTHON) -m pip install --quiet --editable './server[gpu,dev]'

# --- server-fetch-models ----------------------------------------------------
# The only target that downloads on GAMEON1. It fetches the speech-to-text
# model and prints the `ollama pull` for the language model, which the owner
# runs himself.
.PHONY: server-fetch-models
server-fetch-models: server-venv-check ## GAMEON1: fetch the speech-to-text model into models/; print the ollama pull to run
	@$(SERVER_PYTHON) -m autobot_server.fetch_models

# --- server-up --------------------------------------------------------------
.PHONY: server-up
server-up: server-venv-check ## GAMEON1: start the inference server (the systemd unit when it is installed)
	@$(SERVER_PYTHON) -m autobot_server.control up

# --- server-down ------------------------------------------------------------
.PHONY: server-down
server-down: server-venv-check ## GAMEON1: stop the inference server
	@$(SERVER_PYTHON) -m autobot_server.control down

# --- server-status ----------------------------------------------------------
.PHONY: server-status
server-status: server-venv-check ## GAMEON1: show whether the server runs and which jobs are ready
	@$(SERVER_PYTHON) -m autobot_server.control status

# --- server-logs ------------------------------------------------------------
# `make server-logs` prints the end of run/server.log; FOLLOW=1 follows it.
.PHONY: server-logs
server-logs: server-venv-check ## GAMEON1: print the end of the server log (FOLLOW=1 keeps following it)
	@$(SERVER_PYTHON) -m autobot_server.control logs $(if $(FOLLOW),--follow)

# --- server-install ---------------------------------------------------------
.PHONY: server-install
server-install: server-venv-check ## GAMEON1: install the server's systemd user unit, enable it with lingering, start it
	@$(SERVER_PYTHON) -m autobot_server.control install

# --- server-check -----------------------------------------------------------
.PHONY: server-check
server-check: server-venv-check ## GAMEON1: loopback smoke test of /health, /v1/stt, /v1/route, /v1/chat and /v1/tts
	@$(SERVER_PYTHON) -m autobot_server.check

# --- server-echo-fixture ----------------------------------------------------
# Makes tests/fixtures/audio/echo-check-mother-server.wav: the wake phrase
# and every reflex phrase in the installed profile's voice, for the NUC's
# `make echo-check` to play (MV-26). It is the one deliberate write of
# synthesised audio on GAMEON1, and is committed from there like the other
# fixtures. It is never a recording.
.PHONY: server-echo-fixture
server-echo-fixture: server-venv-check ## GAMEON1: make the echo check's clip of Mother's server voice (tests/fixtures/audio/echo-check-mother-server.wav)
	@$(SERVER_PYTHON) -m autobot_server.tts_fixture

# --- server-eval ------------------------------------------------------------
# Measures one language model against the real runtime and writes
# run/server-eval-<model>.json: route accuracy, JSON validity and latency
# (IS-26). MODEL= names the candidate; the default is [server] llm_model.
# PROFILE= measures a profile of [[server.profiles]] instead, with its
# prompt, its samplings and its speech-to-text settings, and writes
# run/server-eval-<profile>.json (IC-18): make server-eval PROFILE=x.
# Speech-to-text is measured for a profile, from the committed fixtures in
# server/eval/fixtures.jsonl; STT=1 measures it for a model too, and
# NO_STT=1 skips it. Text-to-speech, Mother's voice, is measured for a
# profile that names a voice, from the committed sentences in
# server/eval/sentences.jsonl, idle and while a chat streams (MV-8).
.PHONY: server-eval
server-eval: server-venv-check ## GAMEON1: measure a model (MODEL=name) or a profile (PROFILE=name) and write run/server-eval-<name>.json
	@$(SERVER_PYTHON) -m autobot_server.eval $(if $(MODEL),--model "$(MODEL)") $(if $(PROFILE),--profile "$(PROFILE)") $(if $(STT),--stt) $(if $(NO_STT),--no-stt)

# --- server-test, server-lint, server-typecheck -----------------------------
# The three checks over server/, on GAMEON1, where only .venv-server exists
# (IC-24). `make server-setup` installs pytest, ruff and mypy there. On the
# NUC, `make test`, `make lint` and `make typecheck` cover the whole tree.
# mypy is given its paths, so that the root list of files is not used.
.PHONY: server-test
server-test: server-venv-check ## GAMEON1: run the server's and the console's tests
	$(SERVER_PYTHON) -m pytest server/tests

.PHONY: server-lint
server-lint: server-venv-check ## GAMEON1: run ruff check and ruff format --check over server/
	$(SERVER_PYTHON) -m ruff check server
	$(SERVER_PYTHON) -m ruff format --check server

.PHONY: server-typecheck
server-typecheck: server-venv-check ## GAMEON1: run mypy in strict mode over server/
	$(SERVER_PYTHON) -m mypy --strict server/src server/tests

# --- console ----------------------------------------------------------------
# The inference server's console: a web page on GAMEON1, bound to 127.0.0.1
# only, on [server] console_port. It is opened from a browser on the PC
# itself and is never reachable from the LAN (IC-2). These mirror the
# server-* targets (IC-22); each refuses off GAMEON1.
.PHONY: console-up
console-up: server-venv-check ## GAMEON1: start the console (the systemd unit when it is installed)
	@$(SERVER_PYTHON) -m autobot_server.console.control up

.PHONY: console-down
console-down: server-venv-check ## GAMEON1: stop the console
	@$(SERVER_PYTHON) -m autobot_server.console.control down

.PHONY: console-status
console-status: server-venv-check ## GAMEON1: show whether the console runs, its address, the profiles and the hold
	@$(SERVER_PYTHON) -m autobot_server.console.control status

# `make console-logs` prints the end of run/console.log; FOLLOW=1 follows it.
.PHONY: console-logs
console-logs: server-venv-check ## GAMEON1: print the end of the console log (FOLLOW=1 keeps following it)
	@$(SERVER_PYTHON) -m autobot_server.console.control logs $(if $(FOLLOW),--follow)

.PHONY: console-install
console-install: server-venv-check ## GAMEON1: install the console's systemd user unit, enable it with lingering, start it
	@$(SERVER_PYTHON) -m autobot_server.console.control install

# --- server-token -----------------------------------------------------------
# The shared bearer token (IS-13). On GAMEON1 it makes the token file, when
# there is none, and prints its path. On the NUC it asks for the token at a
# hidden prompt and writes secrets/server-token. Both files are mode 0600 and
# the token is never printed. The owner runs this himself, on each host, and
# carries the value between them; nothing copies it over the LAN.
.PHONY: server-token
server-token: ## Make the server's token (on GAMEON1) or enter it at a hidden prompt (on the NUC)
	@if PYTHONPATH=server/src python3 -m autobot_server.hostcheck 2>/dev/null; then \
		PYTHONPATH=server/src python3 -m autobot_server.token; \
	else \
		test -x $(PYTHON) || { echo "no $(VENV): run 'make setup' first" >&2; exit 1; }; \
		$(PYTHON) -m autobot.server.token; \
	fi

# --- server-ping ------------------------------------------------------------
.PHONY: server-ping
server-ping: venv-check ## NUC: ask the inference server's /health once and print its state
	@$(PYTHON) -m autobot.server.ping

# --- kitchen-import ---------------------------------------------------------
# The kitchen store's command line (KS-24, KS-25). The store is data/kitchen/,
# or AUTOBOT_KITCHEN_DIR. `make kitchen-import SEED=<path>` validates a
# hand-written JSON seed and writes every collection from it, replacing what
# was there. It refuses while the daemon runs, and off the NUC on the default
# directory.
.PHONY: kitchen-import
kitchen-import: venv-check ## Kitchen: write the kitchen store from a JSON seed, replacing what was there (SEED=<path>)
	@test -n "$(SEED)" || { echo "usage: make kitchen-import SEED=<path to a seed.json>" >&2; exit 1; }
	@$(PYTHON) -m autobot.kitchen import "$(SEED)"

# --- kitchen-export ---------------------------------------------------------
# `make kitchen-export DIR=<path>` copies the collection files, the weeks and
# the journal, as they are, into a directory. It refuses one inside the
# repository that is not git-ignored.
.PHONY: kitchen-export
kitchen-export: venv-check ## Kitchen: copy the kitchen store's files and journal into a directory (DIR=<path>)
	@test -n "$(DIR)" || { echo "usage: make kitchen-export DIR=<path to a directory>" >&2; exit 1; }
	@$(PYTHON) -m autobot.kitchen export "$(DIR)"

# --- kitchen-status ---------------------------------------------------------
# Prints each collection's version and document count, the weeks and the
# newest journal line. It writes nothing and runs anywhere.
.PHONY: kitchen-status
kitchen-status: venv-check ## Kitchen: print each collection's version and count, the weeks and the newest journal line
	@$(PYTHON) -m autobot.kitchen status
