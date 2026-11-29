---
run: schiele/0226
at: 2026-11-29T13:16:06.161Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: ee7ebf976be4
template-sha: f7093a112dd1
commit: 0ce0a2e
attachments: []
read:
  - AGENTS.md
outcome: success
usage:
  input: 148754
  output: 9028
  peak: 49580
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 4
  sandbox: true
---

I read the publication's claims against what the repo actually has: the server spec (IS-4, IS-9, IS-10, IS-18/19), the edge control plane spec (EC-3, EC-11, EC-13/14), the console spec (IC-8, IC-12 to IC-18), the agents spec (AG-1, AG-4), `config/autobot.toml`, and the speech path in `src/autobot/agents/core.py`, `speech.py` and `tui/face_voice.py`. Here is where that leaves you.

## What's already in place, and the one thing that blocks you

- **The streaming half is built.** `core.py` already streams Mother's answer from `/v1/chat` as server-sent events and cuts it into sentences, and `Speaker` already speaks sentence by sentence while the reflex listener stays on (EC-13: barge-in works through autobot's speech, the `/v1/stt` stream pauses while she talks, the echo canceller is the reference). So "stream from the model while still listening on tier 1" is mostly a *voice* problem now, not a plumbing one.
- **Voice is one global setting.** `[ack].voice = "en_US-joe-medium"` is the only voice, and FS-13/AG-12 say every agent speaks in it. There is no per-agent or per-tier voice anywhere. That is the gap spec A fills.
- **`/v1/tts` is reserved, not built.** IS-10 says: not in the first version, `/health` reports `tts: false`, Kokoro is the named candidate, piper stays the fallback.
- **CN-2 forbids a server voice today.** "All text-to-speech runs on the local machine." `CONSTRAINTS.md` already recommends amending it the way CN-1 was amended (response text only, over the LAN to `GAMEON1`, never a cloud). A spec that puts Mother's voice on `GAMEON1` while CN-2 reads as it does would have to stop. So the amendment comes **first**, as your decision, before the voice spec is created.

## My recommendation: two specs, in this order, after one constraint change

**Step 0: amend CN-2** (a `revise` run on `docs/context/CONSTRAINTS.md`, owner's decision). Same shape as CN-1: response *text* may go to `/v1/tts` on `GAMEON1` over the LAN; the server holds it in memory only, never logs or writes it; piper on the NUC stays the fallback; no cloud TTS ever. While you're there, note that ADR 0007 ("home models beside Gemini") is still unwritten; the voice decision can be ADR 0008 or ride along in 0007.

**Spec A: Mother, the Tier 2 persona and the control boundary.** NUC side. Names the core agent Mother, gives every tier a voice *identity* (a `voice` field per agent in `[[agents]]`, defaulting from a small `[voices]` table of personas), makes the fall-through audible and visible without slowing it, adds the explicit "ask mother" route, and sets the branding rules for every surface. **This can be built now, with a female piper voice as Mother's interim/fallback voice**, so you get the audible boundary immediately and it keeps working when `GAMEON1` is off (the Gemini fallback of the core agent should also speak as Mother, since Tier 3 utilities have no voice of their own).

**Spec B: Mother's voice, text-to-speech on the inference server.** Server + console + NUC client. `/v1/tts` streaming audio sentence by sentence, Kokoro (or whatever measures best) within IS-10's VRAM budget, the NUC plays the stream while the reflex listener runs, `stop talking`/`cancel` close the connection (EC-11), piper fallback when away, and the **voice selector as a Voices screen of the console on `gameon1`**, installed with the profile (IC-8) and measured in `make server-eval`.

Why not one spec: they are two programs (the NUC package and `server/`), A has no constraint dependency while B is blocked on CN-2, and A delivers the thing you said matters most (the voice change) weeks before B can be measured. Splitting also keeps B's "Changes needed elsewhere" small: it only amends A's `voice` field to accept a server voice.

Branding: I'd put the brand rules in spec A for now, citing the publication as the design reference (a descriptive doc can be a reference even though it isn't an authority). If the brand grows beyond a dozen rules, lift it later into a `docs/context/BRAND.md` context document that both specs cite.

## Prompt for cr2's create agent: Spec A

```
Create a spec: "Mother: the Tier 2 persona and the control boundary", in docs/specs/active/.

Context. The core agent (IS-19, config/autobot.toml [[agents]] name = "core") is the local
language model on GAMEON1. It is now named Mother, a nod to the ship's computer in Alien.
Read docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html
first: it is the design reference for the three tiers and for how they are shown, and it
says each tier speaks in its own voice. Then the agents spec (AG-1, AG-4, AG-10, AG-12,
AG-13, AG-14), the edge control plane spec (EC-3, EC-8 to EC-14), the server spec (IS-4,
IS-17, IS-18, IS-19, IS-20), the face spec (FS-6, FS-8, FS-12, FS-13), ADR 0006, and
src/autobot/agents/core.py and speech.py, which already stream and speak sentence by
sentence. Today there is one voice for everything, [ack].voice, piper's en_US-joe-medium.

What the spec must settle, as numbered rules with reasons:

1. Naming. The core agent is Mother on every surface: the agent tree, the Agent editor,
   the face's detail panel, the inference server console, its system prompt (it introduces
   itself as Mother, not autobot), the logs, and the docs. Tier 1 keeps the name autobot:
   the wake word and the reflexes are autobot, the model you fall through to is Mother.
   Say what "autobot" and "Mother" each mean and do not mean, for GLOSSARY.md.

2. A voice per tier. Add a voice field to the agent definition (AG-1) and a small [voices]
   table in config/autobot.toml that names the personas (reflex: Joe Medium today; mother:
   a female voice) so an agent names a persona, not a file. Tier 1 (acknowledgement,
   confirmations, reflex questions, side-task answers) speaks as autobot. Mother, and
   everything she hands to the fleet (IS-20, the Gemini handoff and fallback), speaks as
   Mother: Tier 3 utilities return data and have no voice. Choose a female piper voice as
   Mother's voice in this spec; it is also her fallback when a later spec moves her voice
   to the server, so the tier stays audible when GAMEON1 is away. Edited in the Agent
   editor (AG-10); voice files fetched by make fetch-models.

3. The boundary is quick but obvious. The fall-through from the rules layer to Mother
   (IS-17, no route admitted) adds no spoken preamble and no extra network call: the voice
   change is the signal, plus a cue on the face (the detail panel marks the tier; Mother
   gets the CRT panel style of the publication) and the inference server console. Set the
   budget: first spoken word within IS-4's 2.0 s, counted from the end of the owner's
   speech, including the cascade. Decide whether a short earcon precedes her first sentence
   (recommend: no, unless the owner asks; leave as a choice with a default).

4. Asking for Mother on purpose. A command keyword, "mother" (as in "autobot, ask mother
   …", or "mother" alone after the wake), routes straight to Mother and skips the cascade's
   tiers 2 and 3, as a [[routes]] entry (RR-1 still holds: a rule admits it). Say what
   happens when GAMEON1 is away: her fallback (IS-18) answers, in her voice.

5. State and barge-in while Mother speaks. Say what EC-8 to EC-13 already guarantee and
   what this spec adds: reflexes are heard through her speech, "stop talking" drops her
   remaining sentences (core.py's quiet), "cancel" closes the stream (EC-11), and the
   session stays at Mother's level until cancel or idle. Nothing here changes CN-1.

6. Brand on all surfaces. The look is the lit console room where Mother is spoken to and
   the crisp structural style of 2001: bright, grid, Michroma display type, the small green
   CRT only as Mother's own panel; the tier colours of the publication (T1 orange, T2
   green, T3 blue). Never the dark, glossy, drippy xenomorph style. Rules for: the TUI
   (where Mother appears in the three themes), the console's Mother screens, future
   publications in docs/publish/, and her spoken register (short, calm, plain words, no
   catchphrases from the film). Cite the publication as the reference.

Constraints to respect: CN-1 and CN-2 as written today (speech stays on the NUC's piper in
this spec), TS-5, AG-12 (logic in modules that do no drawing, tested without a terminal).

Changes needed elsewhere: AG-1 (voice field), FS-13 and AG-12 (no longer one voice),
GLOSSARY.md (Mother, voice, persona), SCHEMA.md ([voices], the voice field), the core
agent's prompt and name in config/autobot.toml, the console's Prompts screen (IC-15)
showing Mother's name, make fetch-models for the new piper voice, ADR 0007 (unwritten)
or a new ADR for the naming. Leave open: whether Tier 3 chat agents (not utilities) will
one day get their own persona.
```

## Prompt for cr2's create agent: Spec B

```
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
```

## In short

Do these in order: (1) amend CN-2 as you amended CN-1; (2) create spec A and build it: you'll hear Mother as a different voice within days, on piper, with the explicit "ask mother" route and the branding settled; (3) create spec B once CN-2 is amended, and let `make server-eval` and your ears decide whether Kokoro earns the card.

I changed no files; this run was advice and the two prompts above.
