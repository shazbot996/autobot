---
run: schiele/0234
at: 2026-11-29T13:54:15.793Z
mode: revise
agent: revise
model: claude:claude-sonnet-5-5
target: docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
template: revise
prompt-sha: 60ff42413b0a
template-sha: 80089d1722f6
commit: d723154
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
outcome: success
usage:
  input: 32355
  output: 13196
  peak: 32355
  window: 1000000
cost: 0
---

---
type: spec
title: "Mother: the Tier 2 persona and the control boundary"
authority: prescriptive
status: active
describes:
  - src/autobot/agents/core.py
  - src/autobot/agents/speech.py
  - src/autobot/config.py
  - src/autobot/fetch_models.py
  - src/autobot/tui/**/face*
  - src/autobot/tui/**/tree*
  - src/autobot/tui/themes.py
  - server/src/autobot_server/console/**
  - config/autobot.toml
provenance:
  - run: schiele/0229
    at: 2026-11-29T13:26:16.435Z
    mode: create
  - run: schiele/0230
    at: 2026-11-29T13:31:18.897Z
    mode: revise
  - run: schiele/0231
    at: 2026-11-29T13:36:05.996Z
    mode: revise
---

# Mother: the Tier 2 persona and the control boundary

The core agent is the local language model on `GAMEON1` behind autobot's conversation (IS-19). From now on it is named **Mother**, after the ship's computer in *Alien*. The reference design is [Reflex, Mother, and the Fleet](../../publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html), which describes three tiers that each speak in their own voice. Tier 1 is autobot: the wake word, the reflexes, the commands and their confirmations, spoken by piper's Joe Medium. Tier 2 is Mother, spoken by a female piper voice. Tier 3 is the fleet of cloud utilities, which return data and have no voice. This spec covers seven things: the name, a voice for each tier, how the owner can tell he has crossed from Tier 1 to Mother, how he asks for her on purpose, what holds while she speaks, the look and register that go with her on every surface, and how she appears on the face's game screen as the boss at the end of the map. Rules MO-1 to MO-27 govern this. They build on AG-1, AG-2, AG-3, AG-4, AG-10, AG-12, AG-13, AG-14, EC-3, EC-4 and EC-6 to EC-16, IS-4, IS-16, IS-17, IS-18, IS-19, IS-20, FS-6, FS-8, FS-12, FS-13, IC-3, IC-15, IC-21, RR-1, TS-5, `CN-1` and `CN-2`. They amend AG-1, AG-12 and FS-13, as "Changes needed elsewhere" lists. In this spec all speech is synthesised by piper on the NUC.

## Numbered rules, each with its reason

### Naming

1. **MO-1. The core agent is Mother on every surface.**
   - **Where.** Her `[[agents]]` definition has `name = "mother"`. She is named Mother on every surface:
     - the agent tree's node;
     - the Agent editor;
     - the face's detail panel while she runs;
     - the inference server console's screens that show her (MO-18);
     - her system prompt;
     - the log lines that name the agent;
     - the documents.
   - **The term "core agent".** It stays as the name of the role IS-19 defines: the default when no route is admitted, multi-turn, with its conversation kept on the NUC. Mother is the one agent in that role.

   Reason: the owner has named Tier 2 Mother, and a name used on some surfaces and not others would leave two names for one thing. Keeping "core agent" as the role's name lets IS-17 and IS-19 stay true without being rewritten around a proper name.

2. **MO-2. "autobot" is the whole assistant and its Tier 1. "Mother" is its Tier 2.**
   - **autobot** means the project and the assistant as a whole (GLOSSARY "autobot"). When it speaks, it is Tier 1: the wake word `autobot`, the acknowledgement, the reflexes, the keyword commands and the agents they reach, and every confirmation. It is "he" (AG-3's protagonist, the introduce script). autobot is not the language model, and not a name Mother answers to.
   - **Mother** means the core agent (MO-1): the conversation that the owner falls through to, or asks for by name (MO-12), whichever model of her chain is answering (IS-18). She is "she". Mother is not:
     - the wake word;
     - the home model as such: the same model on `GAMEON1` also serves the routing cascade's tier 3, and that is not Mother;
     - the inference server;
     - Gemini;
     - any Tier 3 utility.

   Reason: the owner wants "the wake word and the reflexes" to be autobot and "the model you fall through to" to be Mother. Saying what each word does not cover keeps the home model's routing job from being mistaken for her. It also keeps a Gemini fallback answer from being mistaken for a different persona.

3. **MO-3. Mother introduces herself as Mother.** Her system prompt names her as Mother, a part of autobot that the owner talks with when no command fits. It does not call her autobot. The prompt is her definition's `prompt`, edited in the Agent editor (AG-10, IS-19). Reason: the prompt is where a language model gets its sense of who it is. A Mother who says "I'm autobot" would undo the boundary that MO-8 makes audible.

4. **MO-4. "Tier" with a number names a voice tier, and "cascade tier" names a step of routing.**
   - **Tier 1, Tier 2 and Tier 3**, capitalised and numbered, are the publication's tiers: autobot, Mother and the fleet.
   - **A step of the IS-17 routing cascade** is written "cascade tier 1", "cascade tier 2" or "cascade tier 3".
   - **A tier is not a host.** Mother is Tier 2 whether the home model or her Gemini fallback answers.

   Reason: the owner uses both senses ("Tier 3 utilities", "the cascade's tiers 2 and 3"). The console spec's Terms say that "tier" is only the routing sense, and the publication warns that the two are different. Qualifying one of them is the smallest change that lets both stand.

### A voice per tier

5. **MO-5. A `[voices]` table in `config/autobot.toml` names the personas.** Each key is a persona, and each value is a piper voice, named `<language>-<name>-<quality>`:

   | Persona | Voice | Spoken name |
   | --- | --- | --- |
   | `reflex` | `en_US-joe-medium` | autobot (Tier 1) |
   | `mother` | `en_US-lessac-medium` | Mother (Tier 2) |

   - **Where `[ack] voice` goes.** The acknowledgement is spoken by the `reflex` persona, so `[ack] voice` is removed and its value moves to `[voices] reflex`. One value is kept in one place.
   - **The loader refuses:**
     - a voice that is not named in the piper form;
     - a missing `reflex` or `mother` entry;
     - two personas with the same voice.
   - **Editing.** The table is edited in the file. A changed voice is fetched by `make fetch-models` before it can speak (MO-7).

   Reason: the owner wants an agent to name "a persona, not a file", so that changing Mother's voice is one edit. Two personas with one voice would remove the only signal of the boundary (MO-8). Lessac is a clear, even female voice of US English. Like Joe it is a medium-quality piper voice, so the two cost the same to render on the NUC.

6. **MO-6. An agent definition gains `voice`, the persona it speaks as.**
   - **Values.** `voice` names a key of `[voices]`. It defaults to `reflex`. Mother's is `mother`.
   - **Refusals.** The loader refuses a `voice` that `[voices]` does not name.
   - **Editing.** The Agent editor (AG-10) shows the field as a choice among the personas and writes it to the agent's `[[agents]]` table.

   Reason: AG-1 keeps every agent in one shape, and IS-18 made the model a setting of each agent rather than code. The voice is the same kind of thing. A default of `reflex` keeps every existing agent sounding as it does today.

7. **MO-7. Who speaks in which voice.**

   | Speaker | Persona |
   | --- | --- |
   | The acknowledgement (WW-8) | `reflex` |
   | Every confirmation question (AG-13, EC-9), including a before-request confirmation asked during Mother's handoff | `reflex` |
   | Side-task answers (EC-12), including those spoken in a gap between Mother's sentences | `reflex` |
   | The line a fall-through gives when the server is away ("did not catch that", IS-17) | `reflex` |
   | Every agent whose `voice` is `reflex` | `reflex` |
   | Mother's answers, from any model of her chain: the home model, the Gemini fallback, and her chain's spoken line (IS-18) | `mother` |
   | The line Mother speaks when she hands off, and the answer of the Gemini agent she handed to (IS-20) | `mother` |
   | What her tools return, as she phrases it (IS-21) | `mother` |
   | A Tier 3 utility called by Mother | none: it returns data, and Mother speaks it |

   A handed-off answer is spoken in the voice of the agent that handed off, not in the voice of the agent asked. When the `question` agent is reached by its own keyword it speaks as `reflex`. When Mother hands to it, she speaks its answer.

   No persona is defined for a Tier 3 agent. If a Tier 3 agent ever becomes a conversation the owner talks with directly, rather than a utility that returns data, a persona and voice for it are specified when that agent is; none exists today, and the publication marks it out of scope.

   Reason: the owner put the acknowledgement, the confirmations, the reflex questions and the side-task answers in Tier 1, and Mother "and everything she hands to the fleet" in Tier 2. A confirmation is deterministic control, so it keeps autobot's voice even inside Mother's session: that voice says no model is involved and that "autobot cancel" will work. Tier 3 has no voice in the publication's design.

8. **MO-8. A voice never borrows another persona's voice.**
   - **Fetching.** `make fetch-models` fetches the voice of every persona in `[voices]`.
   - **Tests.** A test that needs a voice file that is missing fails with a message naming the file, as for every other model (AGENTS.md).
   - **At run time.** A line whose persona's voice cannot be rendered is shown and not spoken, with one detail line naming the reason. This is what `Speaker` already does with a failed render. It is never spoken in another persona's voice.

   Reason: the voice is the signal of the tier (MO-9). Joe speaking Mother's answer would tell the owner, wrongly, that no model was involved.

9. **MO-9. Mother's piper voice is also her fallback voice.** In this spec Mother's voice is rendered by piper on the NUC. If a later spec moves her voice to `/v1/tts` on `GAMEON1`, which `CN-2` item 2 allows, `[voices] mother` stays the voice the NUC speaks her in while the server is away, has no voice loaded, or stops mid-answer. Reason: `CN-2` item 1 keeps piper on the NUC as the voice that always works. Tier 2 must stay audible as Tier 2 when `GAMEON1` is away, because her Gemini fallback still answers then (MO-13).

### The boundary is quick but obvious

10. **MO-10. Falling through to Mother adds no spoken preamble and no network call.** When the cascade admits no route and Mother takes the request (IS-17), nothing is said before her first sentence: no "let me think", and no name. No request is added to the cascade's own. Three things mark the change instead:
    - her voice (MO-7);
    - the face's tier mark (MO-11);
    - the console's naming of her (MO-18).

    Reason: the owner wants the boundary "quick but obvious". A spoken preamble would spend the latency budget (MO-12) on words that carry no answer. An extra call would spend it on the network. The change of voice costs nothing and is heard in the first word.

11. **MO-11. The face marks the tier.**
    - **Her running view** (AG-3) is Mother mode (MO-24): her character panel is drawn as a CRT (MO-25) and her agent view as a 70s mainframe response (MO-26). The character panel is the only panel drawn as a CRT.
    - **On the map,** her node and the edge that reached it are drawn in Tier 2's colour. The detail panel says whether the fall-through or the `mother` command brought her.
    - **The answer** names the model of her chain that gave it, as the detail panel already does ("answered by the local model", "answered by the gemini model").

    Reason: the owner wants a cue on the face beside the voice, in the publication's CRT style. The model line is how the owner sees that Mother answered through her fallback while her voice stays the same.

12. **MO-12. Mother's first spoken word comes within IS-4's 2.0 s of the end of the owner's speech.**
    - **The turn that falls through.** The time is counted from the last voiced frame of the owner's utterance. It includes transcription, the whole cascade (IS-17) and the time to her first full sentence.
    - **Later turns.** These go to her directly (MO-14), so the time is counted from the end of the owner's turn.
    - **Measuring.** The detail panel shows the measured time to her first spoken word beside the time to the first token. A turn over budget is one detail line, not an error, as EC-16 treats a slow reflex.
    - **Ready voices.** Both personas' voices are loaded when the face opens, so her first sentence never waits for a voice to load.

    Reason: the owner set the budget and asked for the cascade to be counted in it, because the owner waits through the cascade too. IS-4 lets cascade tier 3 take up to 1.5 s, so a fall-through that reaches cascade tier 3 leaves little time for the first token. Measuring every turn is how the owner finds out whether that holds in practice.

13. **MO-13. No earcon comes before Mother's first sentence.** By default, nothing is played before she speaks. An earcon would be added only at the owner's request, as a setting that is off by default, and it would be counted inside MO-12's budget. Reason: MO-10 makes the voice itself the signal. A sound before every answer costs time on every turn and adds nothing the voice does not already tell him.

### Asking for Mother on purpose

14. **MO-14. The command `mother` routes straight to her.**
    - **The route.** A `[[routes]]` entry with `command = "mother"` and `agent = "mother"`, ordered before the other routes.
    - **How it matches.** As any keyword rule does (FS-15), so "autobot, ask mother why the sky is blue" and "mother" alone after the wake both reach her at cascade tier 1. Cascade tiers 2 and 3 are never asked.
    - **Her first turn** is what was said after the wake phrase, as it was heard.
    - **"Mother" said alone.** She says nothing before she listens: her session opens silently, with the panel cue (MO-11) as the only sign.
    - **What else holds.**
      - RR-1: a rule admits her.
      - EC-6 already refuses `mother` as a reflex phrase.
      - IS-16 already sends it as a hint with each transcription.
      - The tree (AG-2) draws her node under an edge labelled `mother`.
    - **While she runs.** Each further turn of the session is hers (IS-19) and is not routed. A command word said to her is a turn, not a command. To reach another agent the owner says `cancel` (MO-16).

    Reason: the owner wants to ask for Mother by name and skip the cascade. A keyword rule is how every other agent is reached, and it is the cheapest way through the cascade. Passing her the whole utterance loses nothing a language model could use. Routing her turns would undo what makes her conversational. When "mother" is said alone, the "Yes?" has already answered the wake, and MO-10 avoids preambles.

15. **MO-15. When `GAMEON1` is away, `mother` still reaches her, through her fallback.**
    - **Asked for by name.** The command `mother` starts her session as usual. Her chain passes over the home model, and Gemini answers, then her spoken line if Gemini cannot (IS-18). Every answer is in her voice, and the detail panel names the model (MO-11).
    - **A fall-through.** IS-17 is unchanged: with the server away, a fall-through does not start her. autobot says, in his own voice, that he did not catch that.

    Reason: the owner wants her fallback to answer in her voice when she is asked for. IS-17 keeps an unmatched utterance from being sent to Gemini just because nothing matched. Asking for her by name is the owner's deliberate choice to spend that call.

### State and barge-in while Mother speaks

16. **MO-16. What holds while Mother speaks, and what this spec adds.**
    - **Already guaranteed:**
      - Reflexes are heard over her speech, because the reflex listener stays on (EC-5, EC-13).
      - The session's speech-to-text is paused while she speaks and for the tail after (EC-13).
      - Nothing she says can set off a reflex, because the scrub runs on her text as on every other (EC-15).
      - `stop talking` drops her remaining sentences, including those still streaming, and her session goes on listening (EC-8, `quiet` in `core.py`).
      - The reflex `cancel` ends the session within EC-16's budget (EC-10), and it closes her chat stream, which frees the server's slot (EC-11).
      - A side task's answer is spoken in a gap between her sentences (EC-12).
    - **Added by this spec:**
      - The session stays at Mother's level, with every turn hers (MO-14), until either the reflex `cancel` or the spoken keyword `cancel`, or until `[server] core_listen_seconds` pass with nothing said.
      - The spoken keyword `cancel` takes the session back one level, to the agents' level, listening for a command (AG-14).
      - Every reflex question and side-task answer heard during her session is in autobot's voice (MO-7), so the owner hears which layer answered.
    - **`CN-1` is unchanged.** Her turns are transcribed by the paths EC-14 already allows, and nothing here sends more audio anywhere.

    Reason: the owner asked what is already guaranteed and what is new. Barge-in is the edge control plane's, and this spec only places Mother inside it. The voice contrast between her answers and autobot's interruptions is the control boundary heard from the other side.

17. **MO-17. The look: a bright, lit console room in the crisp, structural style of *2001*. The publication is the reference.**
    - **The style:**
      - bright surfaces on a fine grid;
      - spaced capitals in Michroma for display type;
      - thin rules;
      - the tier colours T1 orange `#e8501c`, T2 green `#0f9d6b` and T3 blue `#1f5fd6`.
    - **The CRT panel** is green text on black with scan lines: the publication's `.crt`. It is Mother's own panel and is used for nothing else. On the face it is her character panel (MO-25).
    - **Never** the dark, glossy, dripping xenomorph style of the film.

    Reason: the owner chose the console room where Mother is spoken to, not the creature, as the reference for the brand. The publication already draws it. A single owner for the CRT panel is what lets it mean Mother at a glance.

18. **MO-18. Where Mother appears, surface by surface.**
    - **The terminal user interface.** It has only the eight curses colours, so the tier colours map to them:

      | Tier | Curses colour |
      | --- | --- |
      | T1 | yellow, the nearest to orange |
      | T2 | green |
      | T3 | blue |

      The same mapping holds in all three themes (`light`, `dark`, `sun`). Mother's character panel is green on black in every theme, framed in the theme's line-drawing characters, with her name in spaced capitals as its header. Michroma does not exist in a terminal, and spaced capitals stand in for it.
    - **The inference server console.** The screens that show Mother are titled Mother, and her parts are drawn as the CRT panel:
      - the Prompts screen's read-only core prompt (IC-15);
      - the Playground's chat (IC-16);
      - the `chat` job on Status.

      The rest of the console keeps the bright grid style. The console loads nothing from outside (IC-3, IC-21). Michroma is served by the console itself, and where it is not available the console falls back to a system sans-serif.
    - **Publications in `docs/publish/`.** They follow the reference: Michroma display type, Inter for the body and IBM Plex Mono for code, the grid, the tier colours, and the CRT panel only for Mother.

    Reason: the owner wants the brand on every surface, and each surface has its own limit: the terminal has eight colours, and the console has its no-outside-load rule. The rules say what carries over within each limit.

19. **MO-19. Mother's spoken register is short, calm and plain.**
    - She speaks one to three short sentences a reply, in plain words, with no lists, symbols or markup. Her prompt already asks for this (IS-19).
    - She is calm and level, and never theatrical.
    - She uses no catchphrases from the film and makes no references to it in speech.

    The prompt is where the register is set, and it is edited in the Agent editor (AG-10). Reason: the owner asked for this register. The film reference belongs to the look and the name. A catchphrase would turn a working assistant into a bit, and would wear thin by the tenth day.

### Checks and tests

20. **MO-20. `make echo-check` plays every persona's voice.** The fixture of EC-4 holds the wake phrase and every reflex phrase in each persona's voice, Joe's and Mother's, and the pass conditions of EC-4 hold for both. Reason: EC-4 checks the canceller against exactly the speech that could make autobot hear itself, and Mother's voice is now part of what the speaker plays.

21. **MO-21. The persona logic is tested without a terminal, a speaker or a network.** These parts live in modules that do no drawing:
    - resolving an agent's persona to a voice;
    - the choice of voice for each speaker in MO-7;
    - the `mother` route;
    - the tier mark;
    - the measurement of MO-12.

    They are tested with the fakes of `tests/agents/agent_fakes.py` and a fake voice (AG-12, FS-14). No test plays a voice or asks a model. Reason: AG-12 and `CONVENTIONS.md` "Testing" require it, and `AGENTS.md` keeps the tests off the hardware.

22. **MO-22. Nothing here moves speech or the owner's voice.**
    - Both voices are piper on the NUC (`CN-2` item 1).
    - No new audio leaves the NUC (`CN-1`).
    - The voice dataset is untouched (TS-5).

    Reason: the owner set these constraints for this spec as they are written today. A persona is a choice of voice, not a new path for speech.

### Mother on the face's game screen

23. **MO-23. Mother is the boss at the end of the map.**
    - **Her node.** Beyond the agent tree, the map shows one more node: Mother, drawn as the end boss. It is clean, looks like a final boss, and is on theme, in Tier 2's colour (MO-18).
    - **How it moves.** It animates like any other node on the map.
    - **Her edge.** It is the edge that reaches her (MO-14, MO-11).

    Reason: the map shows everything autobot can do, and Mother is what lies past all of it. Drawing her as a boss makes the owner's fall-through to her read as the last stage of the game, in the same language as the rest of the screen.

24. **MO-24. When Mother runs, the screen shifts into Mother mode.**
    - **The sequence.** When she launches, the small autobot on the map runs to her node. The screen then goes to a full-screen view of Mother.
    - **What changes.** The map view becomes her agent view (MO-26), and the character panel changes to hers (MO-25).
    - **autobot keeps listening.** The wake word, the reflexes and the commands stay on while she runs, and their answers stay in autobot's voice (MO-7, MO-16). Mother mode changes what is drawn, not what is listened for.
    - **When she ends.** The screen returns to the map.

    Reason: the owner wants her to have a dedicated view for the context she responds with, while Joe, who is autobot, stays in charge of control. A full-screen mode is the clearest cue after the voice (MO-10), and it costs no spoken word and no network call.

25. **MO-25. Mother's character panel is a stylised circle on a 70s CRT.**
    - **The character.** While Mother runs, the character panel shows a stylised circle in place of autobot's eyes. It nods to *2001* without copying it, and is never the creature (MO-17).
    - **The bounce meter** is circular and concentric with the circle. It follows her speech as FS-6's mouth meter follows every persona's.
    - **The rendering.** The circle and its meter are drawn as a raster projection, as though they had been rendered on a CRT in the 70s. The panel is the CRT panel of MO-17.

    Reason: the owner wants a character for Mother that is distinct from autobot's, in the console-room look rather than the film's creature. A circle with a circular meter keeps the animation to a single shape that is easy to read from across the room.

26. **MO-26. Her agent view is a 70s mainframe response, drawn by structure and style.**
    - **Not a second CRT.** The character panel already is the CRT (MO-25), so the agent view is not drawn as one.
    - **The register.** The view answers in the manner of a 70s mainframe's printout, in a 70s machine style.
    - **Fonts.** The terminal controls the font and autobot cannot set it, so the machine style is made by structure, layout and the characters used, not by a typeface.
    - **The transcript.** The left side of the screen is Mother's transcript: the written narrative she speaks aloud.
    - **The visual content.** The main area of the view is the content she chooses to show beside her narrative (MO-27).

    Reason: the owner wants the view to be on theme with the 70s machine look without repeating the CRT. A terminal fixes the font, so the style must come from the structure.

27. **MO-27. Mother controls what her view shows.**
    - **Her response.** Her prompt instructs her to answer always with two parts: a written narrative intended to be spoken aloud, and the main visual content for the screen. Only the narrative is spoken, and it keeps MO-19's register. The visual content is not spoken.
    - **The contract.** A contract between her prompt and the display is the intended mechanism: she can be told to answer in certain structures for certain kinds of response, and the display, knowing a structure, formats it. A known set of structures can grow as her back-end tools and prompts are written.
    - **Today.** No structure is defined yet. Mother composes her whole response, and she decides what the panel shows. Each structure is specified when it is built.

    Reason: the owner decided that the right layer for the display is Mother herself. Leaving the contract unwritten until tools exist avoids inventing shapes before anything produces them, and leaves room to add them one by one.

## Settled without asking

- **Derived (MO-16, MO-7).** Joe keeps listening in Mother mode, and his answers stay in his voice (MO-24).
- **Derived (MO-17).** The CRT is Mother's own and is used for nothing else, so with it on her character panel, her agent view is not one (MO-26).
- **Derived (MO-19).** Only the narrative is spoken, so the visual content is outside MO-19's register (MO-27).
- **Resolved.** The transcript on the left and the content in the main area are read as the layout of the full-screen agent view (MO-26).
- **Default.** The screen returns to the map when Mother ends (MO-24).
- **Default.** The circle's meter follows every persona's speech as FS-6's mouth meter does, now concentric with the circle (MO-25).

## Changes needed elsewhere

- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.**
  - AG-1: the definition gains `voice`, the persona it speaks as (MO-6).
  - AG-10: the editor shows `voice` as a choice of personas.
  - AG-12: an agent speaks "through the face's local piper voice" in its persona's voice, not in one voice (MO-7).
  - AG-2: Mother's node is reached by the edge `mother`, and is drawn as the end boss past the tree (MO-23).
  - AG-3: Mother's running view is Mother mode, full screen (MO-24).
- **docs/specs/active/autobot-the-face-SPEC.md.**
  - FS-13: speech is synthesised in the speaking persona's voice from `[voices]`, not in `[ack].voice` alone (MO-5, MO-7).
  - FS-6: the mouth follows every persona's speech. While Mother runs, the meter is circular and her character replaces autobot's eyes (MO-25).
  - The screen shifts into Mother mode and back (MO-24).
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.**
  - IS-19: the core agent is Mother, named `mother`, introduced as Mother (MO-1, MO-3). Her prompt asks for a narrative to speak and the visual content to show (MO-27).
  - IS-4: the 2.0 s row for a local chat reply counts the cascade for a fall-through (MO-12).
  - IS-17: "the core agent takes the request" reads "Mother".
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-4: the fixture holds the wake phrase and the reflexes in every persona's voice, not only `en_US-joe-medium` (MO-20).
- **docs/specs/active/autobot-inference-server-console-SPEC.md.**
  - Terms: "Tier" names a cascade tier when it is written "cascade tier", and "Tier 1, 2 and 3" are the voice tiers (MO-4).
  - IC-15 and IC-16: they show the core agent as Mother, in her CRT panel (MO-18).
  - IC-24: the rendering test uses the agent named `mother`.
- **docs/context/GLOSSARY.md.**
  - Add **Mother**, **persona** and **Tier 1, 2 and 3** as MO-2, MO-4 and MO-5 give them.
  - **autobot**: it is also Tier 1's spoken name.
  - **voice**: a persona's piper voice, one per tier.
  - **acknowledgement**: spoken by the `reflex` persona.
  - Restate **tier** as "cascade tier".
- **docs/context/SCHEMA.md.** Add `[voices]` (`reflex`, `mother`) and its refusals. Add the agent field `voice`. Remove `[ack] voice`.
- **config/autobot.toml.**
  - Add `[voices]` with `reflex = "en_US-joe-medium"` and `mother = "en_US-lessac-medium"`, and remove `[ack] voice`.
  - The core agent's `name` becomes `mother`. Its description and prompt introduce her as Mother, in MO-19's register, and instruct her to answer with a narrative to be spoken and the visual content to show (MO-27). It gains `voice = "mother"`.
  - Add the `[[routes]]` entry `command = "mother"`, `agent = "mother"` first.
  - The comment "The core agent is autobot himself" and the one saying it has no route are updated.
- **docs/decisions/ (new ADR).** "Mother, and a voice per tier": the name, the personas, and the voice as the signal of the boundary. It is numbered after 0008, which the console spec reserves for the web console, unless it rides along in ADR 0007 when that is written.
- **AGENTS.md.**
  - The agents list gains `mother`.
  - `make fetch-models` fetches every persona's piper voice, Mother's `en_US-lessac-medium` beside Joe's.
  - The terminal user interface paragraph gains Mother as the boss on the map and her full-screen mode (MO-23, MO-24).
- **docs/context/ARCH.md.** The spoken-response seam speaks in the persona of the agent whose session it is.
- **docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html.** Once this is built:
  - Mother's voice is `en_US-lessac-medium`.
  - Her prompt introduces her as Mother.
  - Q2 is answered: her Gemini fallback speaks in her voice.
  - The status row for her name and voice changes.
- **CHANGELOG.md.** Record Mother, the personas, the `mother` command, the tier marks and her boss node and full-screen mode under Unreleased.

## Open Questions

None at present.
