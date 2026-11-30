---
run: schiele/0202
at: 2026-11-28T18:08:52.356Z
mode: apply
agent: apply
model: claude:claude-opus-5-5
target: docs/plans/active/edge-control-plane-PLAN.md
template: apply
prompt-sha: 9d38220a3fa0
template-sha: bf7cd0cb8062
commit: db48193+
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/edge-control-plane-PLAN.md
  - tests/fixtures/audio/synthesise.py
  - Makefile
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/face.py
  - tests/tui/test_tui_face_screen.py
  - tests/test_echo_check.py
outcome: success
usage:
  input: 2372337
  output: 26940
  peak: 109485
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 30
  sandbox: true
  changed:
    - Makefile
    - src/autobot/echo_check.py
    - tests/fixtures/audio/echo-check.wav
    - tests/fixtures/audio/synthesise.py
    - tests/test_echo_check.py
---

## Result

I applied step 15 only, and it is done and verified. `make echo-check` exists, but it can't measure anything on the NUC yet. Step 3 (the echo canceller) was stopped in an earlier run (schiele/0178), even though the plan's frontmatter marks it completed. So there is still no canceller: `[audio] input_device` is still `"pipewire"`, and `[audio] raw_input_device` is unset. The check does not guess a value for it; it stops at once with this line:

`[audio] raw_input_device is not set in config/autobot.toml: name the microphone before echo cancellation for echo-check to measure against`

## Steps

### 1. to 14.: not part of this run

### 15. `make echo-check`: done, verified

**The measures** (in `src/autobot/echo_check.py`, no audio):
- `attenuation_db(raw, cancelled)` compares the two recordings' RMS levels. A silent cancelled recording counts as infinitely lower; a silent raw recording is refused.
- `heard(transcript, …)` names a reflex (through `match_reflex`) before a wake (through `contains_phrase`).
- `verdict(results)` gives one line for each of EC-4's three conditions and an overall line:
  - every one of the ten plays is at least 20 dB lower;
  - no wake and no reflex in ten plays;
  - at least 9 of 10 double-talk tries recognised.

  **One choice to review:** without `TALK=1` the double-talk condition is reported as "not run" and the check does not pass, because the spec requires all three. If you'd rather a plain run pass on the first two, that's a one-line change in `verdict`.

**The run:**
- It refuses off the NUC with the listener's TS-11 line, and while the listener runs (it names the pid and says to run `make down`).
- It plays the fixture to `output_device` ten times, recording `raw_input_device` and `input_device` at once, in memory only.
- It cuts the cancelled recording into stretches with the reflex listener's speech gate and margins, and transcribes each with `tiny.en`.
- With `TALK=1` it prompts for ten tries, cycling through the reflexes. Each recognition time is the gate's closing quiet run plus the transcription, which is how the listener measures `latency_ms`.
- Nothing is written, and each recording is dropped after its play.

**The fixture:** `synthesise.py --only echo-check` makes `echo-check.wav` (16 s) in `en_US-joe-medium`. It takes the first wake phrase and each reflex from `config/autobot.toml`, with a second of silence between the pairs. I ran it through the check's own gate and `tiny.en` offline: all five stretches were heard as the right reflexes, at about 0.93 s each.

**Checks:**
- **"Done when":**
  - `make` lists `echo-check` with its summary line.
  - `tests/test_echo_check.py` passes (18 tests). A 1 kHz tone 30 dB lower measures 30.0 dB, and 8 of 10 recognitions fail.
  - The off-NUC exit 1 with one line is confirmed by a test, not by a real run: this machine's hostname matches `host.nuc_hostname`, so it can't be shown here directly.
- **`make typecheck`:** passes.
- **Lint:** `ruff check .` and `ruff format --check` over `src`, `tests` and `server` pass. `make lint` itself fails in this sandbox because it can't read `.claude/loop.md`, which is unrelated.
- **`make test`:** 1988 passed, 16 failed. They are the same 16 as in earlier runs: 14 because the sandbox refuses Unix sockets, and 2 because the committed config has `theme = "sun"`. None are in files this step touched.

## Files changed

- `src/autobot/echo_check.py` (new): the measures, the refusals and the run on the NUC's hardware.
- `tests/test_echo_check.py` (new): tests of the measures on synthetic arrays, the refusals and the fixture's format.
- `tests/fixtures/audio/echo-check.wav` (new): the fixture, synthesised locally with piper.
- `tests/fixtures/audio/synthesise.py`: makes the echo-check fixture from the configured wake phrase and reflexes.
- `Makefile`: the `echo-check` target, with its `## ` summary line and `TALK=1`.

## For you to do

- **Step 3 has to be applied first.** Until it is, set `[audio] raw_input_device` in `config/autobot.toml` and run `make down`. Then `make echo-check` can run, but it only measures the uncancelled `pipewire` input.
- **Regenerate the fixture when the reflexes change:** `.venv/bin/python tests/fixtures/audio/synthesise.py --only echo-check`.
- **Two notes outside this step's files:**
  - `tests/fixtures/audio/README.md` doesn't list `echo-check.wav`.
  - `synthesise.py`'s docstring already said "none of them the acknowledgement's voice", although `near_miss_auto` uses `en_US-joe-medium`. I left that sentence alone and added a paragraph about the echo-check fixture after it.
- **The plan's "Changes needed elsewhere" are still to do:** AGENTS.md (list `make echo-check`) and SCHEMA.md (`[audio] raw_input_device`).
