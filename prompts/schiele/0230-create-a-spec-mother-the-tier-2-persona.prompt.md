---
run: schiele/0230
at: 2026-11-29T13:26:16.435Z
mode: create
agent: create
model: claude:claude-opus-5-5
target: docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
template: create
prompt-sha: 8798e415b1cb
template-sha: d7922285ccf1
commit: 107390c
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - src/autobot/agents/core.py
  - config/autobot.toml
  - docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html
  - docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - docs/specs/active/autobot-the-face-SPEC.md
  - src/autobot/agents/speech.py
  - src/autobot/fetch_models.py
  - docs/specs/active/autobot-inference-server-console-SPEC.md
  - docs/specs/active/rules-first-routing-SPEC.md
  - docs/context/GLOSSARY.md
  - src/autobot/tui/themes.py
outcome: success
usage:
  input: 816661
  output: 24426
  peak: 153103
  window: 1000000
cost: 0
---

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
