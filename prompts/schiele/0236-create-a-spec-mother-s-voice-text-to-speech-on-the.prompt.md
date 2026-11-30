---
run: schiele/0236
at: 2026-11-29T13:56:59.090Z
mode: create
agent: create
model: claude:claude-opus-5-5
target: docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
template: create
prompt-sha: d01a2f016b96
template-sha: d7922285ccf1
commit: 5bdb650
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/context/CONSTRAINTS.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - docs/specs/active/autobot-inference-server-console-SPEC.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - src/autobot/agents/speech.py
  - src/autobot/tui/face_voice.py
  - server/contract/health.json
  - server/contract/contract.json
  - src/autobot/agents/core.py
  - docs/specs/active/autobot-the-face-SPEC.md
  - src/autobot/agents/local_model.py
  - config/autobot.toml
  - docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html
outcome: success
usage:
  input: 1114926
  output: 23034
  peak: 123945
  window: 1000000
cost: 0
---

Create a spec: "Mother's voice: text-to-speech on the inference server", in
docs/specs/active/. Prerequisite: CONSTRAINTS.md CN-2 must already carry the amendment
that lets response text go to /v1/tts on GAMEON1 over the LAN. If it does not, stop and
say so. Also depends on the spec "Mother: the Tier 2 persona and the control boundary"
(the voice field and the [voices] personas), which this spec amends.

Read first: the server spec (IS-4, IS-5, IS-6, IS-9, IS-10 where /v1/tts is reserved and
Kokoro named, IS-11, IS-12, IS-24, IS-26), the console spec (IC-6 to IC-8 profiles,
IC-12, IC-13, IC-16, IC-18, IC-26), the edge control plane spec (EC-3, EC-11, EC-13),
src/autobot/agents/core.py, speech.py, local_model.py, src/autobot/tui/face_voice.py,
and server/contract. Then the publication for the design reference.

What the spec must settle:

1. The endpoint. POST /v1/tts: request carries text (one sentence or a short run of
   them), a voice name and a format; the response streams PCM or Opus/WAV chunks on the
   same port, in the server's contract style (IS-9). The server holds the text in memory
   only, never logs or writes it (mirror IS-6 for text), keeps no state (IS-5), reports
   tts readiness and the loaded voice in /health (IS-11), and fits IS-10's VRAM budget
   beside the chat and STT models (state the budget line for the TTS model). Name the
   engine by measurement, not by choice: Kokoro-82M is the candidate; the spec says what
   "measured to sound better" means (IS-10's own condition) and how make server-eval
   measures it (time to first audio, real-time factor, a listening check the owner does).

2. The NUC's playback while still listening. Mother's answer streams from /v1/chat as
   today; each sentence core.py cuts is sent to /v1/tts and the audio is played as it
   arrives, so speech starts at the first sentence, not the last token. Set the budget:
   first audio within IS-4's 2.0 s. The echo canceller (EC-3) takes the speaker as its
   reference as it does for piper; the reflex listener runs throughout; "stop talking"
   and "cancel" close both the chat and the tts connections (EC-11); the /v1/stt stream
   pauses while she speaks (EC-13); the mouth meter (FS-6) follows the streamed samples.
   The listener holds its ears per chunk or per sentence, say which (FS-12).

3. Fallback. Server away, tts: false in /health, a timeout, or a chunk that stops
   arriving: that sentence and the rest of the answer fall to the NUC's piper in Mother's
   fallback voice from the [voices] table, mid-answer, without re-asking the model. Set
   the tts timeouts in [server] like stt_timeout_base and _per_second. IS-4 holds: the
   NUC never waits on the server.

4. The voice selector in the console on gameon1. A Voices screen of the inference server
   console: lists the voices the engine offers, plays a fixed preview line in each (the
   owner types another if he wants), shows each voice's time to first audio on this card,
   and sets Mother's server voice in the candidate profile (IC-8), installed like every
   other setting with IC-6's hold and revert. Decide and state where the chosen voice
   lives: recommend the profile on the server (the NUC asks for the persona "mother" and
   the server maps it), so the NUC's [voices] keeps only the piper fallback; or the NUC
   sends a voice name it read from /health. Pick one and give the reason. The screen is
   branded as Mother's (the persona spec's rules) and never plays anything on the NUC.

5. Tests and privacy. Server tests use a fake engine and check nothing is written (IS-6
   style). NUC tests use fakes for the client and the audio backend; no network, no
   speaker. The preview line and eval text are committed strings, never the owner's
   recordings (TS-5). Say whether Tier 1 (autobot's own voice, the acknowledgement)
   stays on piper for good: recommend yes, because the acknowledgement must never wait
   on the network (IS-15).

Changes needed elsewhere: IS-10 (/v1/tts no longer reserved), IS-11 (tts in /health),
IS-4 (a tts fallback line again), IC-8 (profile gains a voice), IC-12, IC-18, IC-26
(eval measures tts), SCHEMA.md ([server] tts fields, the profile), the persona spec's
[voices] table (server voice beside the piper fallback), server/contract, GLOSSARY.md
(TTS no longer "always local": inside the house), ARCH.md's spoken-response seam, and a
new ADR recording the server voice. Leave open: Opus vs raw PCM over the LAN, and whether
a game taking the card (IS-24) should drop Mother to piper for the whole session or per
sentence.
