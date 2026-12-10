---
run: schiele/0352
at: 2026-12-10T14:11:33.908Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
template: answer
prompt-sha: 35f79876b6a0
template-sha: 90976540f104
commit: a982791+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
outcome: success
usage:
  input: 28701
  output: 14800
  peak: 28701
  window: 1000000
cost: 0
---

---
type: spec
title: "Mother's turn-taking and the session reflexes"
authority: prescriptive
status: active
describes:
  - src/autobot/agents/core.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/face.py
  - src/autobot/tui/chime.py
  - src/autobot/tui/screens/tones.py
  - src/autobot/tui/screens/reflexes.py
  - src/autobot/tones.py
  - src/autobot/config.py
  - src/autobot/daemon/**
  - config/autobot.toml
provenance:
  - written: schiele/mother-s-turn-taking-and-the-session-reflexes
    at: 2026-12-10T14:02:12Z
    mode: create
---

# Mother's turn-taking and the session reflexes

Mother takes a turn today when the owner has been quiet for `[timing] turn_quiet_seconds`, and that one number is the whole of her endpointing: too short and she cuts a sentence in half, too long and every quick question waits. This spec gives her two listening modes. **Quick** is today's behaviour, tightened: a short pause ends the turn, and a semantic check on the home model may extend it once. **Composing** is entered by a phrase: Mother falls silent, gathers every stretch the listener hears into one turn, never takes it on silence, and waits for the owner to say he is done. The owner says so with a reflex. Reflexes are already autobot's instant, offline, model-free commands that work while Mother speaks, and this spec adds five that act on the running session as buttons act on a form: *that's all* submits, *hold on* keeps listening, *scratch that* drops the last stretch, *read it back* speaks what has been gathered, and *long question* opens composing without asking Mother. A reflex carries a verb and never content. Mother gets a tone vocabulary of her own, four short verbs made on the NUC as autobot's are, so the owner hears a stretch land, a turn leave, a question wait and an answer come from her fallback, each from a sound that is distinct from autobot's and is the owner's to pick on the Tones screen. Nothing here sends new audio anywhere: the listener still cuts stretches and hears the wake phrase and nothing more; the modes, the reflexes and the tones live in the daemon and the face.

Rules TT-1 to TT-22 govern this. They build on `CN-1` and `CN-2`, EC-1, EC-5, EC-6, EC-7, EC-8, EC-10, EC-12, EC-13, EC-15, EC-16, EC-19, MO-7, MO-10, MO-12, MO-13, MO-14, MO-16, MO-19, MV-9, MV-12, MV-25, FS-12, FS-16, DK-18, DK-20, DK-33, IS-4, IS-15, IS-19 and TS-5. They amend EC-8, EC-12, MO-12, MO-13, MO-16 and the Tones screen, as "Changes needed elsewhere" lists.

## Numbered rules, each with its reason

### Two listening modes

1. **TT-1. Mother listens in one of two modes, quick or composing, and quick is the default.**
   - **Quick.** Her listening stage as it is today (`_listening` in `core.py`): the stretches the listener transcribes are gathered into the turn, and the turn is taken when nothing new has arrived for `[timing] turn_quiet_seconds` (TT-3).
   - **Composing.** The stretches are gathered the same way, and the turn is never taken on silence. It is taken only when the owner says he is done (TT-6), or when he answers the waiting question with a yes (TT-7).
   - **Where the mode lives.** The mode is a state of Mother's experience in the daemon, not of the listener. The listener cuts stretches and hears the wake phrase and the reflexes as it does today, and is not told which mode she is in.
   - **Every session starts quick.** A new session is quick, whatever mode the last one ended in. Composing is entered on purpose, every time (TT-5).

   Reason: the owner finds her task-oriented by default and wants her to stay so; most of what he says to her is a sentence. He also wants to be able to think aloud for a long question without being cut off, which today he cannot. One state with two values is the smallest change that gives both, and keeping it out of the listener keeps the `CN-1` seam where it is: the listener's job is audio, and it knows nothing of what Mother is doing with the words (ARCH, "The seams").

2. **TT-2. The mode is visible and audible.**
   - **The face.** Mother's agent view (MO-26) names the mode in its transcript column's header while she listens: *listening* for quick, *composing* for composing, and in composing the count of stretches gathered so far.
   - **The deck.** The daemon publishes the mode in the session's `state` (DK-6): `listening` stays the quick mode's state, and `composing` is added.
   - **The sound.** Entering composing is one spoken line in Mother's voice and the `waiting` tone is not played; each stretch gathered in composing plays the `caught` tone (TT-13). In quick mode each stretch gathered plays `caught` too while `[timing] quick_caught_tone` is on (TT-13, TT-18); with it off, quick mode plays no tone until the turn is taken.

   Reason: EC-19 wants no hidden behaviour, and a mode the owner cannot see is one he will forget he is in. A count of stretches is what he needs to know that his last phrase landed before he goes on.

### Quick mode

3. **TT-3. The quick pause is a setting, and it starts shorter than today.**
   - **The setting.** `[timing] turn_quiet_seconds` keeps its name and meaning. Its default becomes `0.9`.
   - **Bounds.** The loader refuses a value at or below 0 or above 5.
   - **Where it is edited.** On the Reflexes and timing screen (EC-9, CM-2), beside the session's idle time and the confirmation window, as an obvious setting the owner can change without the file.

   Reason: the owner called 1.2 s slow for a quick answer. The listener's own speech gate already closes a stretch about half a second after the voice stops (EC-16's reason), so a further 0.9 s is enough to join two stretches of one sentence and short enough to feel like a reply. It is a setting because the right number depends on how the owner speaks, and he will tune it by ear.

4. **TT-4. In quick mode, a semantic check on the home model may extend the pause once.**
   - **When.** When the quick pause has passed and the gathered turn ends in a way that is unlikely to be the end of a sentence, Mother asks the home model, before she takes the turn, whether the turn reads as complete.
   - **The request.** One short `/v1/route`-sized request to the home model on `GAMEON1`: the text of the turn and a question that takes a yes or a no. It carries the transcript and nothing else: no audio, no earlier turn. The question's prompt is a string committed in `core.py` and tuned in the code; it is not a field of Mother's `[[agents]]` definition and the Agent editor does not edit it.
   - **The budget.** `[timing] endpoint_check_seconds`, default `0.25`. If the answer is "not complete", the pause is extended by one more `turn_quiet_seconds`, once, and the turn is taken when that passes whatever the text says. If the answer is "complete", or does not come within the budget, or the server is away or `[server] stt_enabled` is off, the turn is taken at once.
   - **When it does not run.** It never runs in composing mode, and never on a turn that is one word long, where a yes or a no is the likely meaning.
   - **Off by default.** `[timing] endpoint_check = false` ships, and the owner turns it on once he has heard quick mode without it.

   Reason: a shorter pause cuts more sentences in half, and a model can tell "turn the kitchen lights" from "turn the kitchen lights off" where a timer cannot. The home layer answers a short question in well under the budget (IS-4), and the check stays inside the house: it is text, to the server already allowed to see Mother's turns (IS-19). It is one extension, not a loop, so the worst case is one pause longer than today's. It ships off because it adds a request to every turn and the owner has not measured whether he needs it. The prompt is a committed string because it is the smaller change and the owner tunes it in the code.

### Composing mode

5. **TT-5. Composing is entered by a phrase said to Mother, or by the `compose` reflex.**
   - **The phrases.** `[words] compose` is a list of phrases. It ships with `"I have a longer question"`, `"long question"` and `"let me think out loud"`. A turn whose normalised text is exactly one of them, in quick mode, enters composing and is not sent to the model.
   - **The reflex.** `autobot long question` enters composing at once, from quick mode, whatever Mother is doing: speaking, thinking or listening. An answer under way is finished first, as `stop talking` is not (TT-9).
   - **What Mother says.** One line in her voice, from a committed string that names the closing reflex's configured phrase: "Go ahead. Say *autobot, that's all* when you're done." The phrase is read from the `[[reflexes]]` entry whose action is `submit` (TT-8), so the instruction and the reflex cannot drift apart. The scrub of EC-15 drops the wake phrase from the spoken line, as it does from every line, so she is heard to say "say *that's all* when you're done" and the screen shows the whole.
   - **Not from outside her.** The phrases work only inside Mother's session. Said as a command after a wake, "long question" reaches her through the fall-through as any unrouted utterance does, and she enters composing on that first turn.
   - **Already composing.** The phrases and the reflex do nothing in composing mode, and nothing is said.

   Reason: the owner wants to tell her "I have a longer question" and have her say "okay" and change her waiting. A phrase to Mother is the natural way when he is already talking to her; a reflex is the way when she is mid-answer and he does not want to wait. Naming the configured closing phrase in her line means the instruction is always true, as the lists door speaks its forms from its configuration. The lists door's precedent is why the phrases are a `[words]` list and not code.

6. **TT-6. In composing, Mother gathers and says nothing until she is told.**
   - **Gathering.** Each stretch the listener transcribes while she listens is appended to the turn, as today. The turn is a list of stretches, not one string, until it is taken.
   - **Silence.** She speaks no filler, no "mm-hm" and no question while the owner talks. The `caught` tone (TT-13) is the only sound she makes for a stretch.
   - **No model call.** Nothing is sent to any model while she gathers. The semantic check (TT-4) never runs in composing.
   - **Taking the turn.** The turn is taken by the `submit` reflex (TT-8), or by a yes to the waiting question (TT-7). The stretches are joined with spaces, and the turn goes to her chain as any turn does (IS-19).
   - **Empty.** A submit with nothing gathered says one line in her voice, "I have nothing yet.", and goes on composing.
   - **Leaving.** Once the turn is taken, she is back in quick mode for her next turn (TT-1). `cancel`, either reflex or keyword, ends composing with the session (TT-9).

   Reason: the owner's point is that dictation has no order and no undo, and he wants to assemble a question in full before it is sent. A Mother who stays silent and ticks is the stenographer that makes that work; one that says "mm-hm" would be heard by the canceller's leftovers and would pause the session's stream (EC-13) in the middle of his sentence. Keeping the stretches as a list is what makes *scratch that* (TT-8) trivial.

7. **TT-7. A long silence in composing is a prompt, not a submission.**
   - **When.** When nothing has arrived for `[timing] compose_prompt_seconds`, default `8.0`, Mother plays the `waiting` tone and says one word in her voice: "More?"
   - **Answers.** The reflex listener's local transcripts answer it with the `[words]` yes and no words (EC-9): a yes, or any further speech, keeps composing and the stretch of a yes is not added to the turn; a no takes the turn as `submit` does. The `submit` reflex also takes it.
   - **Repeating.** Silence after the prompt prompts again after another `compose_prompt_seconds`, up to `[timing] compose_prompts`, default `3`. After the last, she says one line, "I'll keep what you said. Say *autobot, that's all* to send it, or *autobot, cancel*.", and goes on waiting without prompting again until the owner speaks.
   - **Not an end.** No silence ends composing. The session's idle time (`[session] idle_seconds`) and `[server] core_listen_seconds` are not counted while she composes.

   Reason: the owner asked for the iterative "are we good?" and for patient waiting at the end of an utterance. A prompt that cannot submit on its own is the only one that is safe while he is thinking. The yes and no words are the house's one way of answering a question (EC-9), so they are reused rather than a second pair invented. Bounding the prompts keeps her from asking the room every eight seconds after he has walked away, and the last line tells him how to get out.

### The session reflexes

8. **TT-8. Five reflexes act on the running session.** They are `[[reflexes]]` entries (EC-6) with new built-in actions:

   | Phrase | Action | Kind | Effect |
   | --- | --- | --- | --- |
   | `that's all` | `submit` | control | Composing: the turn is taken now (TT-6). Quick: a turn still waiting on the pause is taken now. |
   | `hold on` | `hold` | control | Composing: the waiting prompt (TT-7) is cancelled and its timer restarts. Quick: a turn waiting on the pause gets one more `turn_quiet_seconds`, once. |
   | `scratch that` | `drop_last` | control | The last stretch gathered is dropped from the turn, in either mode. Mother says nothing; the `caught` tone plays in reverse order (TT-13). With nothing gathered, nothing happens and the heard tone plays. |
   | `read it back` | `read_back` | side task | Mother speaks the gathered turn in her voice, joined as it would be sent, and goes on gathering. With nothing gathered she says "Nothing yet." |
   | `long question` | `compose` | control | Enters composing (TT-5). |

   - **How they reach her.** `reflex_actions.py` dispatches each to the running experience when it has the method of that name (`submit()`, `hold()`, `drop_last()`, `read_back(face)`, `compose(face)`), as `quiet()` and `progress(face)` already are. An experience without the method is one detail line, as for an action the face does not have.
   - **Outside Mother.** Said while another agent runs, or with no session, each is one detail line, "nothing to <verb>", and the heard tone plays. They never start a session of their own: the session their own wake began is ended as EC-7 says.
   - **Never asked first.** Like every reflex today, they act at once. There is no confirmation.
   - **The loader** refuses them as it refuses any reflex: a phrase that equals a `[[routes]]` command, stands twice, or is empty (EC-6). `that's all` and `hold on` are also refused as `[words] compose` phrases, so one phrase cannot be both.

   Reason: the owner wants the first layer to act as "verbal keyword commands to control the session and the runtime", as if he had pressed Enter. Reflexes already have the three properties that needs: they are heard on the NUC with `GAMEON1` off (EC-1), they are heard while Mother speaks (EC-13), and they act before anything else reads the words (EC-7). `quiet` and `progress` already reach into the experience by duck typing; five more verbs of the same shape are the whole mechanism. `read it back` is a side task because it changes nothing (EC-12); the others change the session's state, so they are controls. The phrases read like instructions to a stenographer, which is the metaphor the owner is after.

9. **TT-9. What the existing reflexes and keywords do in composing.**
   - **`cancel`** (reflex or keyword): ends the session as it does today (EC-10, AG-14), and the gathered turn is dropped, never sent and never added to the conversation.
   - **`stop talking`**: during *read it back* or the waiting line, it cuts the speech; the turn is kept and composing goes on (EC-8).
   - **`check progress`**: says "Mother is composing, N stretches, for S seconds, waiting on you." (EC-12).
   - **`repeat that`** and **`server status`**: unchanged.
   - **The home words** (`go back`, `go home`): as today, they end her session; the gathered turn is dropped.
   - **The `compose` reflex during an answer.** Mother finishes the sentence she is speaking, drops nothing, and enters composing when her answer ends. The owner who wants her quiet first says `stop talking`.

   Reason: the owner asked what the first layer can do without interrupting the session. The answer is that every reflex keeps its meaning, and the one thing composing changes is that `cancel` has more to throw away. Finishing the sentence on `compose` keeps the two verbs apart: `stop talking` is for silence, `long question` is for mode.

10. **TT-10. A reflex carries a verb and never content.**
    - **Exact phrases only.** Every reflex, these included, matches the whole utterance exactly (EC-7). There is no reflex with a slot: no "autobot, scratch *the last two*", no "autobot, add *the bit about Tuesday*".
    - **Content goes to Mother.** Anything the owner wants in the turn is said to Mother, in either mode, as a stretch.
    - **The grammar stays small.** A new reflex is a new row of EC-8's table or TT-8's, and a new built-in action (EC-6). There is no way to configure a reflex that takes words.

    Reason: the reflex listener is `tiny.en` on the NUC, exact-matching a short list, and that is why it is fast and why `CN-1` item 1 is trivially true of it. A reflex with a slot would need the slot's words transcribed well, which `tiny.en` does not do, and parsed, which is a model's job. Keeping verbs and content on two paths keeps the fast path fast, and keeps the grammar one the owner can hold in his head.

11. **TT-11. Mother's spoken instructions name the configured phrases.** Every line in which Mother tells the owner what to say (TT-5's opening line, TT-7's last line, and the "nothing yet" answers) reads the phrase from the `[[reflexes]]` entry of the action it names, at the moment it is spoken. The strings are committed with a placeholder for the phrase. When the entry for an action is missing from `[[reflexes]]`, the line says "say *autobot, cancel*" alone for the exit and omits the submit instruction, and the face shows one detail line naming the missing action. Reason: the owner can rename a phrase on the Reflexes and timing screen, and a Mother who then told him to say the old one would be wrong in the one place she must be right.

12. **TT-12. The latency budget of a session reflex.** EC-16's rows hold, measured the same way, from the last voiced frame of the reflex utterance on the NUC with `GAMEON1` off:

    | What | Budget |
    | --- | --- |
    | The reflex is recognised and its event published | within 0.9 s (EC-16) |
    | `submit`: the turn has left for Mother's chain, and the `taken` tone has started | within 1.0 s |
    | `drop_last`, `hold`, `compose`: the state has changed and the tone has started | within 1.0 s |
    | `read_back`: Mother starts speaking, when she was silent | within 1.5 s |
    | The `caught` tone starts, from the end of the stretch it answers | within 0.5 s |

    The face shows each row in the detail panel as it does for the other reflexes; over budget is one detail line, not an error. Reason: a session reflex is a button, and a button that lands a second late is one the owner presses twice. The figures are EC-16's for the same kinds of effect. The `caught` tick must be fast or it falls on the start of his next phrase.

### Mother's tones

13. **TT-13. Mother has four tone verbs of her own.**

    | Verb | Means | Sequence on her two notes |
    | --- | --- | --- |
    | `caught` | a stretch landed in the turn (composing; and quick mode while `[timing] quick_caught_tone` is on) | the first note alone |
    | `taken` | the turn was sent to her chain, in either mode | first, then second (rising) |
    | `waiting` | the composing prompt of TT-7 | the second note alone |
    | `fallback` | her answer is coming from her Gemini fallback, not the home model | second, then first, then first |

    - **Where the verbs live.** `autobot.tones` gains the four verbs and their sequences beside autobot's three, and `sequence(verb, notes)` plays each on whatever pair it is given. The rendering is `tones.render`, unchanged.
    - **`drop_last`** plays `caught` with its sequence reversed in time: the same note, with its envelope played backwards. It is not a fifth verb.
    - **`caught` in quick mode.** It plays in quick mode when `[timing] quick_caught_tone` is on, and not when it is off (TT-18). The setting ships `true`, as a tuning aid: while the owner tunes `turn_quiet_seconds` by ear, the tick tells him where the speech gate cut each stretch and so which stretches the pause joined. He turns it off once the pause is tuned, and quick mode's only tone is then `taken`.
    - **`fallback`** plays once per answer, as the chain passes to Gemini, before her first sentence. It replaces nothing the detail panel says (MO-11).

    Reason: the owner wants tones as "audio punctuation", with the sounds themselves mattering. Four verbs is the most he can learn as a vocabulary and the fewest that cover the states he cannot otherwise hear: that his phrase landed, that his question left, that she is waiting on him, and which brain is answering. Two notes in different orders is how autobot's own verbs are told apart, and the same scheme lets him learn hers the same way. `caught` in quick mode is a setting, on while he is in development, because a tick before every one-sentence answer is noise once the pause is tuned, but while he tunes it the tick is the one way he can hear the speech gate cut his stretches.

14. **TT-14. Her tones are made on the NUC and are distinct from autobot's.**
    - **Configuration.** A `[tones.mother]` table with the keys of `[tones]`: `sound`, `notes` (two note names) and `volume`. It ships with `sound = "sine"`, `notes = ["C4", "G4"]` and `volume = 0.3`. Each key defaults as `[tones]` does when absent.
    - **Distinct.** The loader refuses a `[tones.mother]` whose `sound` and `notes` both equal `[tones]`'s. One of the two must differ.
    - **Local.** The tones are numbers made by `tones.render` on the NUC, never a recording and never a service (`CN-2`). On the deck, the daemon sends the rendered samples as it sends autobot's (DK-20); the device changes where they play, not who makes them.
    - **Who plays them.** They are Mother's, so they play only inside her session, and never for another agent or for Tier 1.

    Reason: the owner asked that every sound be a configurable item on the appropriate configuration dashboard, as autobot's already are. Two tone families carry *which layer acted*, as two voices carry *who is speaking* (MO-8): autobot's tick says the edge took a command, Mother's says she took a stretch. A pair that could be configured identical would lose that, so the loader refuses it. Lower notes and a plain sine are a default that is plainly not autobot's `tick` on `E5 A5`.

15. **TT-15. A tone of Mother's holds the ears for its own length only.**
    - **The hold.** A tone asks the listener to hold its ears for the tone's length (FS-12, `chime.py`), as autobot's do, so the tone is never taken for speech.
    - **No tail.** Unlike speech, a tone adds no `ACK_TAIL_SECONDS` after it, because its length is known to the sample before it plays and the canceller has no reverberant voice to chase.
    - **Never over the owner.** `caught` is played only when the stretch that caused it has ended, which is the start of his pause. A `caught` whose stretch is followed by voice within its length is still played; a hold of a quarter of a second at most is the cost.
    - **Ordering.** Tones go through `FaceContext.chime`, so a tone waits for the clip playing and a line not yet started waits for it.

    Reason: a hold is what keeps the session's stream (EC-13) from sending the tone to `/v1/stt` as the owner's words. A quarter-second hold in a pause is harmless; a half-second one, with a tail, on every stretch of a long question would eat the start of his next phrase. The tail exists for speech because the canceller leaves a little of a voice behind, and a clean sine blip leaves nothing worth waiting for.

16. **TT-16. The Tones screen gains Mother's column.**
    - **Layout.** The Tones screen (CM-2's Sound panel) shows two columns, autobot's and Mother's, each with its sound, its two notes and its volume, and each verb's use in words (as `VERB_USES` gives autobot's).
    - **Preview.** Each verb of either column can be played on the NUC from the screen, as autobot's can today.
    - **Refusals.** The screen refuses the same values the loader refuses (TT-14), with the loader's one-line reason.
    - **Writing.** It writes `[tones.mother]` to `config/autobot.toml` and nothing else. It is a front, like every screen (AGENTS.md).

    Reason: the owner said the Tones screen "works great" and wants Mother's sounds in the same place. One screen for all tones is where he will compare the two families by ear, which is how he will keep them distinct.

17. **TT-17. MO-13 is amended: Mother's `taken` tone is the earcon it reserved, and it costs no time.**
    - **When it plays.** `taken` plays as the request leaves for her chain, concurrently with the request, not before it.
    - **The budget.** MO-12's 2.0 s is unchanged and counts as it did. The tone runs inside the network wait and takes nothing from it.
    - **Off.** `[tones.mother] volume = 0` turns her tones off; the loader allows 0 here where `[tones]` does not, because autobot's open tone is his acknowledgement and hers are punctuation.

    Reason: MO-13 kept an earcon off because it would spend the latency budget and because the owner had not asked. He has now asked, and a tone that starts as the request leaves is heard while the answer is on its way, so the reason about time no longer applies. The volume-zero door keeps MO-13's spirit for an owner who finds he does not want it.

### Settings and the screen

18. **TT-18. The timing settings are in `[timing]`, and are edited on the Reflexes and timing screen.**

    | Key | Default | Meaning |
    | --- | --- | --- |
    | `turn_quiet_seconds` | 0.9 (was 1.2) | the quick pause (TT-3) |
    | `quick_caught_tone` | `true` | whether `caught` plays in quick mode (TT-13); a tuning aid, turned off once the pause is tuned |
    | `endpoint_check` | `false` | whether the semantic check runs (TT-4) |
    | `endpoint_check_seconds` | 0.25 | the check's budget (TT-4) |
    | `compose_prompt_seconds` | 8.0 | silence before "More?" (TT-7) |
    | `compose_prompts` | 3 | prompts before she waits quietly (TT-7) |
    | `first_word_budget_seconds` | 2.0 | unchanged (MO-12) |

    - **Bounds.** Seconds are above 0 and at most 60; `compose_prompts` is from 1 to 10; `quick_caught_tone` is a boolean. The loader refuses the rest with a one-line reason.
    - **The screen.** The Reflexes and timing screen (EC-9) shows them in a *Mother's timing* group under the session's settings, and shows the five session reflexes in its reflex list as it shows the others (EC-19).

    Reason: EC-9 put the session's timing on one screen so that every window can be shaped in one place, and these are more windows of the same session. A setting the owner tunes by ear belongs where he can change it without the file.

19. **TT-19. `[words] compose` is a word list, edited on the Word lists screen.** It sits beside `actions` and `home` in `[words]`, is normalised and matched as they are, and is edited on the Word lists screen (CM-2). The loader refuses an empty list, a phrase that equals a reflex phrase, a `[[routes]]` command, an action word or a home word. Reason: the three word lists are already the house's spoken switches, and the Word lists screen is where the owner has learnt to find them. The refusals keep one phrase from meaning two things.

### Tests and privacy

20. **TT-20. Nothing here moves audio or changes what the listener sends.**
    - **The listener** is unchanged: it cuts stretches, hears the wake phrase and the reflexes on the NUC, and sends post-wake utterances to `/v1/stt` under EC-14 exactly as before. The waking stretch is still never sent (`CN-1` item 2).
    - **The semantic check** (TT-4) sends text already allowed to reach the home model, to the same host, and no audio.
    - **The tones** are made on the NUC (`CN-2`).
    - **The gathered turn** is held in the daemon's memory until it is sent or dropped, and is never written to disk. `cancel` drops it (TT-9).
    - **The owner's recordings** are untouched (TS-5).

    Reason: the owner wants the first layer to stay the instant, offline layer, and the whole design depends on it. Saying in words that the listener does not change is what lets a reviewer check that it did not.

21. **TT-21. The modes, the reflexes and the tones are tested without a terminal, a speaker, a microphone or a network.**
    - **Mother's modes** are tested on `tests/agents/agent_fakes.py`'s fakes with a fixed clock: the quick pause, the one extension of the semantic check and its timeout, entering composing by phrase and by reflex, gathering, `drop_last` on a list of stretches, the waiting prompt and its yes, no and count, and `submit` on an empty turn.
    - **The session reflexes** are tested as the existing ones are in `tests/tui/`: dispatch to an experience with the method, the detail line for one without, the ordering against EC-7, and EC-16's rows.
    - **The tones** are tested as autobot's are: the four sequences, the reversed `caught`, `caught` in quick mode with `quick_caught_tone` on and off, the distinctness refusal, the volume-zero door, and the hold length without a tail, on rendered arrays with no device.
    - **The spoken instruction** is tested to carry the configured phrase, and the missing-entry fallback (TT-11).
    - **The loader** is tested on every refusal of TT-14, TT-18 and TT-19.
    - **No test** asks a model: the semantic check's answer comes from the fake model.

    Reason: `AGENTS.md` and EC-18 keep the tests off the hardware and the network, and the logic here all lives in modules that do no drawing.

22. **TT-22. Everything here is shown on the face and the deck.** The mode and the count of stretches (TT-2), each session reflex heard with its measured rows (TT-12), the semantic check's answer and whether it extended the pause (TT-4), and which tone played and for what, are detail lines on the face's game screen and on the deck's telemetry panel (EC-19, DK-26). Reason: EC-19 says a behaviour the owner could observe has a visible effect on the screen, and the modes add several he would otherwise only hear.

## Out of scope

- Renaming the wake word or Mother. The owner raised it, and this spec settles the grammar first: the phrases are chosen to read as instructions to a stenographer, and a rename, which costs a retrained wake-word model and the dataset tied to the phrase, is decided after the grammar has been used.
- A separate question-building agent in the tree. Composing is a mode of Mother so that it can be entered mid-conversation and the assembled turn goes to the same session with the same context.
- Mode logic in the listener.
- Composing for any agent but Mother.
- A `thinking` tone that repeats while a request is in flight. It would play over the owner's barge-in and over the server's first sentence, and `check progress` already answers the question.

## Settled without asking

- **Derived (EC-7, `CN-1` item 1).** A reflex carries a verb and never content (TT-10): the reflex listener is exact-match `tiny.en` on the NUC, and a slot would need a model.
- **Derived (EC-13, FS-12).** A tone holds the ears for its length, and it adds no tail because its length is known and it leaves no reverberant voice (TT-15).
- **Derived (EC-9).** The waiting prompt is answered with the `[words]` yes and no words, as every question is (TT-7).
- **Derived (EC-12).** `read it back` is a side task; the other four change the session and are controls (TT-8).
- **Derived (`reflex_actions.py`).** No reflex asks first. EC-9's confirmation-by-default was withdrawn when the reflexes were built, and the configuration comment records it; the five new ones follow suit (TT-8).
- **Derived (the lists door).** Mother's instruction speaks the configured phrase (TT-11), as the lists door speaks its forms.
- **Default.** `TT-` is a free rule prefix. The prefixes in use are `CN`, `WW`, `TS`, `RR`, `AS`, `FS`, `AG`, `GC`, `IS`, `EC`, `IC`, `MO`, `MV`, `CM`, `DK`, `KS`, `KA`, `KW` and `TK`.
- **Default.** The quick pause starts at 0.9 s, the composing prompt at 8 s, three prompts, the check budget at 0.25 s (TT-18).
- **Default.** The semantic check ships off (TT-4).
- **Default.** The phrases are `that's all`, `hold on`, `scratch that`, `read it back` and `long question` (TT-8), and the compose words are "I have a longer question", "long question" and "let me think out loud" (TT-5). All are the owner's to rename on the screens.
- **Default.** Mother's tones ship as `sine` on `C4 G4` at 0.3 (TT-14), and the table is `[tones.mother]`, a subtable of `[tones]`, so the Tones screen stays one screen.
- **Default.** `caught` plays in composing always, and in quick mode while `[timing] quick_caught_tone` is on, which ships `true` during development so the owner can hear the speech gate cut his stretches while he tunes the pause (TT-13).
- **Default.** `fallback` is a verb of hers, so the owner hears which brain answers (TT-13); the detail panel keeps naming the model (MO-11).
- **Default.** The `compose` reflex during an answer lets the sentence finish (TT-9).
- **Default.** No silence ends composing; after the last prompt she waits quietly (TT-7).
- **Default.** The semantic check's prompt is a string committed in `core.py` and tuned in the code (TT-4).
- **Owner's decision.** Two modes inside Mother, entered by phrase, with the first layer's reflexes as the session's buttons, and tones as audio punctuation configurable on the Tones screen. Names are not changed yet.

## Changes needed elsewhere

- **docs/specs/active/autobot-edge-control-plane-SPEC.md.**
  - EC-8: add TT-8's five reflexes to the table, marked control or side task.
  - EC-9: record that reflexes no longer ask first, as the built `reflex_actions.py` and the configuration comment already say, and that `[timing]`'s keys are on the Reflexes and timing screen (TT-18).
  - EC-12: `check progress` says the composing state (TT-9).
  - EC-16: add TT-12's rows.
  - "Owner's decision. The owner has no further reflexes to add yet" no longer holds.
- **docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md.**
  - MO-12: the time to her first word is counted from `submit` in composing, and from the end of the pause, extended or not, in quick mode.
  - MO-13: amended by TT-17: the `taken` tone plays as the request leaves, concurrent with it, and `[tones.mother] volume = 0` turns her tones off.
  - MO-16: add the composing mode, and that `cancel` drops the gathered turn.
  - MO-26: the transcript column's header names the mode (TT-2).
- **docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md.** MV-9: *read it back*, the composing lines and "More?" are Mother's sentences and go to `/v1/tts` as any do, with piper as the fallback. MV-25 is unchanged: tones are not speech and are made on the NUC.
- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md.** DK-6: `state` gains `composing`. DK-18: the five session reflexes act on the device's own session. DK-20: Mother's tones are sent as rendered samples like autobot's. DK-26: the telemetry panel shows TT-22's lines. DK-33: the skills HUD shows the session reflexes while Mother runs.
- **docs/specs/active/autobot-configuration-board-SPEC.md.** CM-2: the Tones entry edits both families; the Word lists entry edits `[words] compose`; the Reflexes, timing entry edits `[timing]`, `quick_caught_tone` included.
- **docs/specs/active/autobot-the-face-SPEC.md.** FS-12: a tone's hold has no tail (TT-15). FS-16: the session reflexes are skills that can be switched off while Mother runs.
- **docs/context/SCHEMA.md.** Add `[tones.mother]` (`sound`, `notes`, `volume`, with volume 0 allowed) and its distinctness refusal; `[words] compose`; the `[timing]` keys of TT-18 with their bounds, `quick_caught_tone` included; the five new reflex actions; `composing` as a session state on `run/daemon.sock`.
- **docs/context/GLOSSARY.md.** Add **quick mode**, **composing mode**, **session reflex** (a reflex that acts on the running session as a button would, carrying a verb and no content) and **Mother's tones**. The **reflex** entry: reflexes do not ask first.
- **docs/context/ARCH.md.** The listener-to-daemon seam is unchanged; Mother's modes are a state of her experience in the daemon. The reflex event may now reach the running experience through five more methods.
- **docs/context/CONVENTIONS.md.** Record the duck-typed experience methods a reflex may call (`cancel`, `quiet`, `progress`, `submit`, `hold`, `drop_last`, `read_back`, `compose`) as the one way a reflex reaches an agent.
- **config/autobot.toml.** Add the five `[[reflexes]]` entries, `[words] compose`, `[tones.mother]`, and the `[timing]` keys, `quick_caught_tone = true` included; change `turn_quiet_seconds` to `0.9`; update the comments on `[[reflexes]]` and `[timing]`.
- **AGENTS.md.** The reflex list in the terminal user interface paragraph gains the five; Tones edits both families; Word lists edits `compose`.
- **CHANGELOG.md.** Record the two modes, the session reflexes and Mother's tones under Unreleased.
- **docs/plans/active/ (new).** A plan in two slices: the session reflexes and Mother's tones first, which work with the server off and are useful at once; composing mode and the semantic check second.

## Open Questions

None at present.
