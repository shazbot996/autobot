---
run: schiele/0348
at: 2026-12-10T13:57:26.378Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: 8c8a08b22574
template-sha: f7093a112dd1
commit: d414499+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
outcome: success
usage:
  input: 172626
  output: 4476
  peak: 38370
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 5
  sandbox: true
---

Good — the WSL fix explains the earlier read, and it confirms the watcher was honest. I read the code paths your two questions touch (Mother's turn loop in `agents/core.py`, the reflex actions in `tui/reflex_actions.py`, the VAD gate in `listener/vad.py`, `tones.py` and `[tones]`) so this is grounded in what exists. I changed no files; this is the holistic review you asked for, and my recommendation is that it does warrant a spec.

## Verdict first

The approach has merit, and you're right that the two halves only work together. The reason it is cohesive — and cheap — is that **everything you describe is already a mode of one existing mechanism**, not a new layer:

- Mother already has *one* endpointing knob: `[timing] turn_quiet_seconds = 1.2`. She gathers transcribed stretches into `_turn` and takes the turn when nothing new has arrived for that long (`_listening`). A "long question" mode is that number becoming a *state* instead of a constant, plus a rule that says "don't take the turn at all until told".
- The reflex layer already reaches into the running experience: `_quiet` calls `experience.quiet()` if it has one, `_progress` reads `experience.progress()`. That is exactly the shape of "a reflex that acts as a button press on the session": a new action, say `done`, that calls `experience.submit()` on whatever is running. The listener side needs nothing new — it already recognises `autobot <phrase>` offline, on the NUC, during a session, without interrupting it.
- Tones already exist as a rendered, config-driven thing (`[tones]` with `sound`, `notes`, `volume`; three verbs `open`/`close`/`heard`; the Tones screen edits them). Mother's "audio punctuation" is a second table of the same shape, with her own verbs.

So this is not a reinvention; it's a mode and three or four reflexes.

## 1. Two listening modes inside Mother

I'd name them plainly and keep both as configuration, not code constants:

| Mode | What it is | Endpoint |
|---|---|---|
| **quick** (default) | Task-oriented. Today's behaviour, probably tightened a bit: `turn_quiet_seconds` ≈ 0.8–1.0 instead of 1.2. | Silence. |
| **composing** | Entered by phrase ("I have a longer question", "let me think out loud"). Mother says one short line ("Go ahead — say *autobot, that's all* when you're done"), plays a tone, then gathers every stretch into the turn **and never takes it on silence**. | A reflex, or an explicit closing phrase heard by Mother herself as a fallback. |

Within composing, three things make it a dictation tool rather than a long pause:

1. **Mother stays silent while you talk.** No fillers, no "mm-hm". Just the *heard* tone (a short tick) each time a stretch lands, so you know it was caught. That tick is your audio punctuation and it's what tells you the VAD cut a stretch — very useful feedback you currently don't get.
2. **A long pause gets a *prompt*, not a submission.** After, say, 6–8 s of silence Mother asks one word — "More?" — and a quick tone. You answer "yes/no/that's all" or just keep talking. That is your "are we good?" iteration, and it makes the hangover forgiving without making the quick mode slow. The yes/no words already exist from the kitchen work.
3. **Read-back before submit, optionally.** "Read it back" has Mother speak the assembled turn; "scratch that" drops the last stretch (this is the thing you can't do in dictation, and it's trivial here because the turn is a list of stretches); "start over" clears. Then "that's all" submits.

Where the model is involved: the only place I'd spend a model call is a **semantic endpoint check in quick mode** — when the quiet timer fires, ask GAMEON1 "is this a complete utterance? yes/no" before taking the turn, and extend the wait once if no. It's a ~100 ms call on the home layer, it stays inside the house, and it's what makes quick mode able to be *shorter* without cutting you off. Composing mode never needs it; the human is the endpointer there.

## 2. Reflexes as the session's buttons

Yes, and this is the stronger half of the idea. Reflexes are the only commands that are instant, offline, and work while Mother is mid-stream — exactly the properties a "control plane" wants. The pattern already exists (`quiet`, `progress`); you'd add a few verbs, each dispatching to the running experience if it supports it:

- `done` / "that's all" → `experience.submit()` — the Enter key.
- `more` / "I'm not done" → `experience.hold()` — cancel a pending endpoint, extend the wait.
- `scratch` / "scratch that" → `experience.drop_last()`.
- `read back` → `experience.read_back()`.
- `compose` / "long question" → `experience.compose()` — so you can enter the mode by reflex, not only by asking Mother.

Mother's spoken instruction then says the literal phrase from config ("say *autobot, that's all*"), so the phrase and the instruction can't drift apart — same way the lists door speaks its forms.

Two design rules worth writing down so it stays cohesive:

- **A reflex never carries content.** It is a verb only. Content goes through Mother's turn. That keeps the reflex grammar tiny, exact-match, and offline (CN-1 item 1 stays trivially true).
- **Every reflex that changes the session has a tone, and the tone is distinct from Mother's.** Autobot's `heard` tick says "I, the edge, took your command"; Mother's tones say "she took a stretch / she's waiting / she submitted". Two voices already carry *who is speaking*; two tone families carry *which layer acted*.

## 3. Tones as audio punctuation

Agreed, and I'd make the vocabulary small and fixed, with the sound configurable:

| Mother verb | Means | Default |
|---|---|---|
| `caught` | a stretch landed in the turn | one short tick |
| `taken` | the turn was submitted (quick or composing) | two rising notes |
| `waiting` | long pause in composing; "More?" | one soft low note |
| `thinking` | request in flight (optional, periodic, very quiet) | — |
| `fell back` | answering on Gemini, server away | distinct, so you hear which brain |

Config: a `[mother.tones]` table of the same shape as `[tones]` (`sound`, `notes`, `volume`), one entry per verb, and the existing Tones screen grows a second column. Rendering reuses `tones.render` unchanged. CN-2 is untouched: tones are numbers, made on the NUC.

## 4. Names and metaphors

You've put your finger on it: today the wake word is the *address* of the edge ("autobot, cancel") and "mother" is a *route* into the model. Both are fine, but the mental model users need is **"autobot" = the butler at the door, instant and literal; "Mother" = the conversation.** If that's the metaphor, the reflex phrases should read like instructions to a stenographer, not commands to a computer: "autobot, that's all", "autobot, scratch that", "autobot, read it back", "autobot, hold on". I would not rename either name yet: renaming costs a retrained wake-word model (hours, and your voice dataset is tied to the phrase) and buys nothing until the grammar is settled. Settle the grammar first; if a name still fights it, rename then.

## 5. What I'd avoid

- Don't put the mode logic in the listener. The listener's job is stretches and the wake word; it should stay ignorant of Mother's state (ARCH seam, CN-1).
- Don't make composing the default. The quick mode's whole value is that it's short; composing is opt-in by one phrase.
- Don't create a separate "question-building agent" in the tree. It would make you route *into* it; as a mode of Mother you can enter it mid-conversation and the assembled turn goes to the same session with the same context.

## Recommendation

Write one spec, roughly "Mother's turn-taking and the session reflexes", covering: the two listening modes and their timing settings; the composing workflow (silence prompt, scratch, read back, submit); the new reflex actions and the rule that reflexes carry verbs only; Mother's tone vocabulary and its `[mother.tones]` config and Tones screen; and the optional semantic endpoint check on the home layer. It touches `agents/core.py`, `tui/reflex_actions.py`, `config.py`/`autobot.toml`, `tones.py` and the Tones screen, and amends MO-10/MO-12 and the edge control plane's reflex list (EC-8/EC-12). Then the plan can land in two slices — reflexes + tones first (works with the server off, immediately useful), composing mode second.

If you want, say "write the spec" and I'll draft it under `docs/specs/active/` on that outline.

No files were changed.
