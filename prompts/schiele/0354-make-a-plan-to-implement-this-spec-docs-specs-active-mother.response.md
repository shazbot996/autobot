---
run: schiele/0354
at: 2026-12-10T14:16:54.801Z
mode: create
agent: plan
model: claude:claude-fable-5-1
target: docs/plans/active/mother-s-turn-taking-and-the-session-reflexes-PLAN.md
template: plan
prompt-sha: 4a215c657b74
template-sha: 3ca94ccbd342
commit: 3b453c7+
attachments: []
read:
  - docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
  - AGENTS.md
  - prompts/builtin/examples/plan.md
  - config/autobot.toml
  - src/autobot/agents/core.py
  - src/autobot/daemon/__init__.py
  - src/autobot/daemon/__main__.py
  - src/autobot/daemon/control.py
  - src/autobot/daemon/projection.py
  - DESIGN.md
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tones.py
  - src/autobot/tui/chime.py
  - src/autobot/tui/screens/tones.py
  - src/autobot/tui/screens/reflexes.py
  - src/autobot/config.py
  - src/autobot/tui/face_mother.py
  - src/autobot/daemon/events.py
  - src/autobot/tui/screens/agent_words.py
  - src/autobot/tui/face.py
  - src/autobot/daemon/sessions.py
  - src/autobot/agents/words.py
  - src/autobot/listener/ack.py
  - src/autobot/tui/router.py
  - src/autobot/tui/screens/face.py
  - src/autobot/server/client.py
  - src/autobot/tui/config_edit.py
  - src/autobot/server/contract.py
  - tests/tui/test_tui_reflex_actions.py
outcome: success
usage:
  input: 1396510
  output: 23501
  peak: 256820
  window: 1000000
cost: 0
---

---
parent: docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
type: plan
title: Mother's turn-taking and the session reflexes
authority: prescriptive
status: active
describes:
  - src/autobot/config.py
  - src/autobot/tones.py
  - src/autobot/listener/ack.py
  - src/autobot/tui/chime.py
  - src/autobot/tui/face.py
  - src/autobot/tui/face_mother.py
  - src/autobot/tui/screens/face.py
  - src/autobot/tui/router.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/tui/config_edit.py
  - src/autobot/tui/screens/tones.py
  - src/autobot/tui/screens/reflexes.py
  - src/autobot/tui/screens/agent_words.py
  - src/autobot/agents/core.py
  - src/autobot/daemon/events.py
  - src/autobot/deck/static/deck.js
  - config/autobot.toml
  - tests/test_config_reflexes.py
  - tests/test_tones.py
  - tests/tui/test_tui_reflex_actions.py
  - tests/tui/test_tui_tones_screen.py
  - tests/tui/test_tui_reflexes_screen.py
  - tests/agents/test_agent_core.py
  - tests/agents/test_core_modes.py
provenance:
  - run: schiele/0353
    at: 2026-12-10T14:16:54.801Z
    mode: create
---

# Mother's turn-taking and the session reflexes — Implementation Plan

Implements the Mother's turn-taking and the session reflexes spec (`docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md`), TT-1 to TT-22. Two slices, as the spec's "Changes needed elsewhere" asks: the session reflexes and Mother's tones first (steps 1 to 6), which work with the server off and are useful at once; composing mode and the semantic check second (steps 7 to 10). Every step is tested on the fakes of `tests/agents/agent_fakes.py`, `tests/tui/tui_fakes.py` and `tests/server/server_fakes.py`: no terminal, speaker, microphone or network (TT-21).

## 0. The delta

| Spec Rule | Current Implementation | Planned Change |
|---|---|---|
| TT-1 two modes, quick default | `Core._listening` gathers `face.heard` into `_turn` and takes it after `turn_quiet_seconds`; no mode state | A `mode` on `Core` (`quick`/`composing`), a `composing` stage, every session starting quick (step 7) |
| TT-2 mode visible and audible | `face_mother.printout` heads the column `CONTENT`; `face.STATES` has no `composing`; `state_name` maps stages | Header names the mode and count; `STATE_COMPOSING` published; `caught`/`waiting` tones (steps 4, 7, 10) |
| TT-3 quick pause setting | `turn_quiet_seconds = 1.2`, `_timing` takes any positive number; the Reflexes screen edits `[session] idle_seconds` only | Default 0.9, bounds (0, 5], edited on the Reflexes and timing screen (steps 1, 6) |
| TT-4 semantic check | Nothing | `endpoint_check` off by default; one chat-sized request on the home model, budgeted, one extension (step 9) |
| TT-5 entering composing | `[words]` has `actions` and `home`; `Core` has no `compose` | `[words] compose`, the `compose` reflex, the opening line from the configured phrase (steps 1, 2, 7) |
| TT-6 gathering, silence, submit | `_turn` is already a list of stretches; joined on take | Composing keeps gathering, never takes on silence; `submit`; "I have nothing yet." (step 7) |
| TT-7 the waiting prompt | Nothing; `[words] yes`/`no` are refused by the loader (`_CONFIRMATION_WORDS`) | "More?" after `compose_prompt_seconds`, up to `compose_prompts`, then the waiting line; answered by the restored `[words] yes`/`no` lists (steps 1, 8) |
| TT-8 five session reflexes | `REFLEX_ACTIONS` and `Reflexes._actions` hold `cancel`, `progress`, `quiet`, `repeat`, `server` | Five actions in the loader and `reflex_actions`, forwarded by the router to Mother; "nothing to <verb>" outside her (steps 1, 3) |
| TT-9 existing reflexes in composing | `cancel`, `quiet`, `progress` exist; `Progress` has no stretch count | `cancel` drops the gathered turn; `check progress` says the composing line; `compose` during an answer finishes it first (steps 3, 7) |
| TT-10 a reflex carries a verb only | `match_reflex` matches the whole utterance; the loader has no slot | Implemented (no change) |
| TT-11 instructions name the configured phrase | Nothing | Committed strings with a placeholder, read from `[[reflexes]]` at the moment spoken; missing-entry fallback (step 7) |
| TT-12 latency rows | `BUDGETS` has `recognised`, `silent`, `ended`, `spoken`; `reflex_status` shows rows | Rows `taken`, `changed`, `caught` with budgets; `Chime.played_at` for the tone's start (steps 3, 4) |
| TT-13 four tone verbs | `tones.VERBS` is `open`, `close`, `heard`; `sequence` refuses others | `caught`, `taken`, `waiting`, `fallback` with their sequences; reversed `caught` (step 2) |
| TT-14 `[tones.mother]`, distinct, local | `TonesConfig` is one family; `[tones]` rejects an unknown key | `MotherTonesConfig` under `[tones]`, defaults `sine` `C4 G4` 0.3, distinctness refusal (steps 1, 2) |
| TT-15 a tone holds its length, no tail | `Chime` holds `clip.seconds`, adds no tail; renders from `[tones]` only | `Chime` picks the family by verb; volume 0 plays nothing (step 4) |
| TT-16 Tones screen, two columns | One column; `listener.ack` plays `[tones]` verbs only | Mother's column, preview of her verbs, the loader's refusals, writes `[tones.mother]` (step 5) |
| TT-17 `taken` as the request leaves, volume 0 | No earcon (MO-13) | `taken` chimed in `_ask` concurrently with the request; `[tones.mother] volume = 0` allowed (steps 1, 4) |
| TT-18 `[timing]` keys on the screen | `TimingConfig` has two keys; the screen has none | Seven keys with bounds; a *Mother's timing* group on the Reflexes and timing screen (steps 1, 6) |
| TT-19 `[words] compose` on the Word lists screen | `LISTS` has `actions`, `home` | `compose` (and `yes`, `no`) edited there, with the loader's refusals mirrored (steps 1, 6) |
| TT-20 no new audio moves | The listener is not touched by this plan; `listener/ack.py` is the tone CLI, not the listening path | Implemented (no change); checked in review (step 11) |
| TT-21 tests on fakes | Tests exist for the five reflexes, autobot's tones, the loader | New tests per step; `tests/agents/test_core_modes.py` for the modes (every step) |
| TT-22 shown on the face and the deck | Reflex rows shown; nothing for modes, the check or the tones | Detail lines for the mode, each tone, the check's answer; `composing` state on the deck (steps 4, 7, 9, 10) |

## 1. The configuration

**Files:** modified `src/autobot/config.py`, `config/autobot.toml`, `tests/test_config_reflexes.py`.

- `REFLEX_SUBMIT = "submit"`, `REFLEX_HOLD = "hold"`, `REFLEX_DROP_LAST = "drop_last"`, `REFLEX_READ_BACK = "read_back"`, `REFLEX_COMPOSE = "compose"`, added to `REFLEX_ACTIONS` and to `DEFAULT_REFLEXES` with the phrases of TT-8. `SESSION_REFLEX_ACTIONS` names the five.
- `TimingConfig` gains `quick_caught_tone: bool = True`, `endpoint_check: bool = False`, `endpoint_check_seconds: float = 0.25`, `compose_prompt_seconds: float = 8.0`, `compose_prompts: int = 3`; `turn_quiet_seconds` defaults to `0.9`. `TURN_QUIET_SECONDS_MAX = 5.0`, `COMPOSE_PROMPTS_MAX = 10`. `_timing` refuses `turn_quiet_seconds` outside (0, 5], the other seconds outside (0, 60], `compose_prompts` outside 1 to 10, and a non-boolean for the two flags, each with one line naming the key (TT-18).
- `MotherTonesConfig(sound="sine", notes=("C4", "G4"), volume=0.3)`; `TonesConfig.mother: MotherTonesConfig`. `_tones` admits the key `mother` as a sub-table with the keys of `[tones]`, each defaulting as `[tones]` does; its `volume` is from 0 to 1 inclusive (TT-17); it refuses a `[tones.mother]` whose `sound` and `notes` both equal `[tones]`'s with `[tones.mother] must differ from [tones] in its sound or its notes` (TT-14).
- `WordsConfig` gains `compose: tuple[str, ...] = ("I have a longer question", "long question", "let me think out loud")`, `yes: tuple[str, ...] = ("yes", "yeah", "yep")` and `no: tuple[str, ...] = ("no", "nope", "that's it")`. `_words` reads the five lists; `_CONFIRMATION_WORDS` is emptied, so `yes` and `no` are no longer refused. `compose` is refused empty, and a phrase of it that equals (by `_phrase_key`) a reflex phrase, a `[[routes]]` command, an action word or a home word is refused with the list it clashes with (TT-19). `_reflexes` gets the words and refuses a reflex phrase that is a `compose` phrase (TT-8). Since `_words` runs after `_reflexes` today, `parse_config` passes the parsed words into `_reflexes`, or checks the pair once after both.
- `config/autobot.toml`: the five `[[reflexes]]` entries, `[words] compose`, `yes` and `no`, `[tones.mother]`, the `[timing]` keys with `turn_quiet_seconds = 0.9`, and the comments on `[[reflexes]]`, `[words]`, `[tones]` and `[timing]` updated.
- Tests: every refusal above, the defaults when a table is absent, and that the committed `config/autobot.toml` loads.

**Done when:** `parse_config` on the committed file gives ten reflexes, `timing.turn_quiet_seconds == 0.9`, `tones.mother.notes == ("C4", "G4")` and `words.compose` of three phrases; each refusal of TT-14, TT-18 and TT-19 raises `ConfigError` with its one line; `make lint` and `make typecheck` pass.

## 2. Mother's tone verbs and the tone CLI

**Files:** modified `src/autobot/tones.py`, `src/autobot/listener/ack.py`, `tests/test_tones.py`.

- `VERB_CAUGHT`, `VERB_TAKEN`, `VERB_WAITING`, `VERB_FALLBACK`; `MOTHER_VERBS` as the four; `MOTHER_VERB_USES` in words. `sequence` plays them on whatever pair it is given: `caught` (A), `taken` (A, B), `waiting` (B), `fallback` (B, A, A) (TT-13). `VERBS` stays autobot's three; `ALL_VERBS` is the seven.
- `render(..., reverse=False)`: with `reverse`, the mix is flipped in time before the tail is added, so `caught` reversed is the same note with its envelope backwards; nothing is a fifth verb (TT-13). `render` admits `volume == 0` and answers silence of the tone's length, so a volume-zero tone still holds its slot without being heard (TT-17).
- `listener/ack.py`: `python -m autobot.listener.ack <verb>` takes any of `ALL_VERBS`, and renders a verb of `MOTHER_VERBS` from `[tones.mother]`; the printed line names the family. The listener's own use (`render(config.tones)` on a wake) is untouched (TT-20).
- Tests: the four sequences on a pair, the reversed `caught` equals the forward note flipped, volume 0 is all zeros of the right length, a verb outside the seven raises.

**Done when:** `render("sine", ("C4", "G4"), "fallback")` is three notes long on rendered arrays, `render(..., "caught", reverse=True)` is `np.flip` of the forward note, and `python -m autobot.listener.ack taken` on the NUC prints `taken tone played: sine, C4 G4 ...`.

## 3. The five session reflexes

**Files:** modified `src/autobot/tui/reflex_actions.py`, `src/autobot/tui/router.py`, `src/autobot/tui/face.py`, `src/autobot/agents/core.py`, `tests/tui/test_tui_reflex_actions.py`.

- `reflex_actions.Reflexes._actions` gains the five. One handler `_session_verb(model, since, action)`: `method = getattr(model.experience, action, None)`; a missing method is `NOT_BUILT`; the call returns whether the running agent took it; `False` is the detail line `NOTHING_TO = "nothing to {verb}"` with the verb from `VERBS_SAID = {"submit": "submit", "hold": "hold", "drop_last": "scratch", "read_back": "read back", "compose": "compose"}` and the heard tone (TT-8). `submit`, `hold`, `drop_last` and `compose` are controls: `hush` is not called (the turn is kept, TT-9) and the heard tone is not played, since Mother's own tone says it; `read_back` is a side task and is timed as `_spoken` times the others.
- Rows: `ROW_TAKEN = "taken"` (1.0), `ROW_CHANGED = "changed"` (1.0), `ROW_CAUGHT = "caught"` (0.5) in `BUDGETS`; `submit` is timed `taken` and the others `changed` when the method returns; the tone's start is timed from `Chime.played_at` (step 4), kept in a `_chimed` list as `_spoken` is (TT-12).
- `Router` gains `submit()`, `hold()`, `drop_last()`, `read_back(face)` and `compose(face)`, each forwarding to `self.agent` when it has the method and answering `False` otherwise, as `quiet` forwards. `Progress` gains `stretches: int = 0`, read from the agent's `stretches` attribute; `progress_line` says `Mother is composing, N stretches, for S seconds, waiting on you.` for the `composing` stage (TT-9).
- `face.FaceModel._reflex_ready`: the five are ready only while the running agent is Mother, so the deck greys them otherwise (DK-33); the `Experience` docstring lists the eight duck-typed methods.
- `Core` gets the five methods as stubs that return `True` in quick mode where the spec gives them a quick-mode meaning: `submit` takes a turn still waiting on the pause now; `hold` gives it one more `turn_quiet_seconds`, once; `drop_last` drops the last stretch and chimes the reversed `caught`, or chimes `heard` with nothing gathered; `read_back` speaks the gathered turn in her voice through `face.aside(text, persona=self._persona)` or "Nothing yet."; `compose` is step 7's.
- Tests: dispatch to a fake experience with the methods; `NOT_BUILT` for one without; `nothing to submit` with the echo running and with no session, with the heard tone; a reflex said on the stretch that woke the listener ends that session first (EC-7); the rows and their budgets.

**Done when:** on the fake face with Mother listening, a `reflex` event `{"action": "submit"}` ends her pause at once and the timings hold a `taken` row; with the echo running the same event adds `nothing to submit` to the detail and plays the heard tone; `make test` passes.

## 4. Mother's tones on the face

**Files:** modified `src/autobot/tui/chime.py`, `src/autobot/tui/face.py`, `src/autobot/agents/core.py`, `tests/tui/test_tui_reflex_actions.py`, `tests/agents/test_agent_core.py`.

- `Chime(verb, *, reverse=False)`: `start` renders from `face.config.tones.mother` when the verb is in `MOTHER_VERBS`, else from `[tones]`; with Mother's `volume == 0` it is done at once with no clip and no hold (TT-17). `played_at` is the clock when playback began (TT-12). The hold stays `clip.seconds`, no tail (TT-15).
- `FaceContext.chime(verb, *, reverse=False, why="")` appends the detail line `tone: {verb}` with `why` when given (`tone: caught (stretch 3)`, `tone: taken`, `tone: fallback (gemini)`), so every tone is on the face and the deck (TT-22).
- `Core`: `_listening` chimes `caught` for each stretch it gathers while `timing.quick_caught_tone` is on, and appends `caught tone after {seconds:.2f} s` measured from `face.speech_ended_at` to the chime's start on a later frame, with one `over budget` line past 0.5 s (TT-12, TT-13). `_ask` chimes `taken` just before `face.spawn(run)` (TT-17). The worker puts a `_Fallback` marker on `pieces` as it passes to a Gemini choice; the frame chimes `fallback` once per answer before the first sentence (TT-13).
- Tests: the four verbs render from `[tones.mother]` and `open` from `[tones]`; volume 0 ends the chime with no clip; `caught` plays per stretch with `quick_caught_tone` on and not with it off; `taken` is in the detail before the first token; the hold's length equals the clip's with no tail.

**Done when:** with Mother listening on the fake face, feeding one `turn` adds `tone: caught (stretch 1)` to the detail while `quick_caught_tone` is on and nothing while off, and the fake audio received a clip of `caught`'s length; the first request of a turn is preceded by `tone: taken`.

## 5. The Tones screen's second column

**Files:** modified `src/autobot/tui/screens/tones.py`, `src/autobot/tui/config_edit.py`, `tests/tui/test_tui_tones_screen.py`.

- `config_edit._expected` and `Change.describe` take a dotted table (`tones.mother`): the expected mapping is walked by the dots, so `Change("tones.mother", "sound", "chirp")` verifies against `after["tones"]["mother"]`. `_table_span` already matches the header `[tones.mother]` by its full name.
- The screen shows two columns: *autobot* (`[tones]`) and *Mother* (`[tones.mother]`), each with Sound, Note A, Note B, Volume and a Play item per verb, with `VERB_USES` and `MOTHER_VERB_USES` in the facts panel (TT-16). Mother's volume accepts 0 (`parse_mother_volume`). A pick or a typed value that would make the pair identical is refused in the prompt with the loader's line (TT-14, TT-16). `play(verb)` runs `listener_ack_argv(verb)` for all seven verbs. `PANEL_ROWS` grows to the seven verbs and a line.
- Tests: the items list both columns, the distinctness complaint, a volume of 0 accepted for Mother and refused for autobot, and the saved `Change` names `tones.mother`.

**Done when:** on the Tones screen Mother's column shows `caught: C4 on sine` beside autobot's `open: E5 A5 on tick`, picking Mother's sound `tick` and notes `E5 A5` is refused with the loader's line, and `Play taken` plays it on the NUC.

## 6. The Reflexes and timing screen and the Word lists screen

**Files:** modified `src/autobot/tui/screens/reflexes.py`, `src/autobot/tui/screens/agent_words.py`, `tests/tui/test_tui_reflexes_screen.py`.

- The Reflexes and timing screen gains a *Mother's timing* group under *Command wait*: the seven `[timing]` keys, seconds edited with a bound per key (`turn_quiet_seconds` at most 5), `compose_prompts` as a whole number 1 to 10, `quick_caught_tone` and `endpoint_check` as toggles that write `true`/`false` (TT-3, TT-18). The reflex list panel shows all ten reflexes; `PANEL_ROWS` is 11.
- The Word lists screen's `LISTS` gains `compose` ("Composing phrases"), `yes` and `no`; `complaint` also refuses a `compose` phrase that is a reflex phrase or a `[[routes]]` command, with the same wording as the loader (TT-19); `describe` says when a sentence is a composing phrase said alone. The docstring no longer says there are no yes or no words.
- Tests: the items, each bound's complaint, the toggle's written value, the `compose` complaint against `that's all`.

**Done when:** the Reflexes and timing screen shows `Quick pause: 0.9 s` and `Caught tone in quick mode: on`, typing `6` for the quick pause is refused with `at most 5`, and the Word lists screen refuses `that's all` as a composing phrase naming the reflex.

## 7. Composing mode

**Files:** modified `src/autobot/agents/core.py`, `src/autobot/tui/face.py`, `src/autobot/tui/face_mother.py`, `src/autobot/tui/screens/face.py`, `src/autobot/daemon/events.py`, `src/autobot/deck/static/deck.js`, new `tests/agents/test_core_modes.py`.

- `Core.mode` (`MODE_QUICK`/`MODE_COMPOSING`), starting quick on every `Core` (TT-1); `Stage` gains `"composing"`; `stretches` is `len(self._turn)`; `waiting_on` is the owner.
- Entering: `_user` checks `said_alone(text, config.words.compose)` before it appends a message, so a composing phrase on the first fall-through turn or a later quick turn enters composing and is not sent (TT-5). `compose(face)` from `listening` enters at once; from `thinking`, `tools` or `handoff` it sets `_compose_after`, and `_listen` honours it once the answer has been spoken (TT-9); in composing it does nothing and says nothing. Entering says `OPENING_LINE = "Go ahead. Say {wake}, {submit} when you're done."` through `_say_line` (step 7's own helper that queues one `Speaker` in her persona and shows it) and clears `_turn`; no `waiting` tone (TT-2).
- `_composing(face)` each frame: drains `face.heard` into `_turn`, chimes `caught` per stretch, resets the prompt timer; never takes the turn on silence; `_listen_until` and `core_listen_seconds` are not consulted (TT-6, TT-7). `submit()` with stretches joins them with spaces, sets `_speech_ended_at`, returns to quick and calls `_user`; empty, it says `NOTHING_YET_LINE = "I have nothing yet."` and stays (TT-6). `drop_last()` pops and chimes reversed `caught`; `read_back(face)` speaks the join as an aside in her voice; `hold()` cancels a pending prompt and restarts its timer. `cancel()` clears `_turn` (TT-9).
- The instructions: `phrase_of(config, action)` reads the `[[reflexes]]` entry for `submit` at the moment spoken; with none, the opening line is `"Go ahead."` and the exit line names `{wake}, {cancel phrase}` alone, and one detail line `reflex action submit is not configured` is appended (TT-11). The scrub of EC-15 drops the wake phrase from the spoken line, as it does from every line, so no change is needed for that.
- The face: `STATE_COMPOSING = "composing"` in `STATES`; `state_name` returns it when the agent's stage is `composing`; `face_mother.printout(..., mode="")` heads the column `LISTENING` in quick mode and `COMPOSING (3)` in composing, from `FaceContext.mode_header`, which `Core` sets each frame and the mirror publishes under the `mother` event (TT-2). `events.py`'s docstring lists `composing`; `deck.js` labels the `composing` state where it labels `listening`.
- Tests on the fixed clock: entering by phrase and by reflex, the phrase sent to no model, gathering three stretches with three `caught` tones, `drop_last` on a list, `submit` joining with spaces and going to the fake model, `submit` on an empty turn, `cancel` dropping the turn, `compose` during an answer waiting for the end, the opening line carrying a renamed `submit` phrase, and the missing-entry fallback.

**Done when:** on the fake face a turn "long question" adds `Go ahead. Say autobot, that's all when you're done.` to the summary, the published `state` becomes `composing`, three turns add three `tone: caught` lines and the header reads `COMPOSING (3)`, and the `submit` reflex sends `"<one> <two> <three>"` to the fake model as one user message.

## 8. The waiting prompt

**Files:** modified `src/autobot/agents/core.py`, `tests/agents/test_core_modes.py`.

- In `_composing`, when nothing has arrived for `compose_prompt_seconds` on the session clock and fewer than `compose_prompts` prompts have been given, Mother chimes `waiting` and says `MORE_LINE = "More?"`; a pending prompt is noted with its count (TT-7).
- Answers: a stretch that is a `[words] yes` word said alone keeps composing and is not added; a `[words] no` word said alone takes the turn as `submit` does; any other stretch is gathered as usual and clears the prompt. After the last prompt she says `KEEP_LINE = "I'll keep what you said. Say {wake}, {submit} to send it, or {wake}, {cancel}."` once and waits without prompting again until the owner speaks (TT-7, TT-11).
- Tests: the prompt after 8 s, a yes not gathered, a no submitting, the count stopping at three, the last line, and `hold` restarting the timer.

**Done when:** with the clock advanced 8 s in composing the summary gains `More?` and the detail `tone: waiting`; "yes" keeps composing with the count unchanged; "no" takes the turn; after the third prompt the summary gains the keep line and a further 8 s adds nothing.

## 9. The semantic check

**Files:** modified `src/autobot/agents/core.py`, `tests/agents/test_core_modes.py`.

- `ENDPOINT_PROMPT`, a committed string asking whether the owner's utterance is a complete request, answered `yes` or `no`; `LIKELY_UNFINISHED` as the committed heuristic: the turn ends in a comma or a word of `CONTINUATION_WORDS` (`and`, `or`, `but`, `the`, `a`, `to`, `of`, `with`, `in`, `on`, `for`, `that`, `so`, `because`, `if`, `when`) and not in `.?!` (TT-4).
- In `_listening`, when the pause has passed, `timing.endpoint_check` is on, `server.stt_enabled` is on, the watcher's `chat` is ready, the turn is more than one word and likely unfinished, the turn is not taken yet: a worker asks the local model's `chat` with a non-streaming `ChatRequest(system=ENDPOINT_PROMPT, messages=[one user message], stream=False)`, registered in `in_flight` so a cancel closes it; the frame waits up to `endpoint_check_seconds`. An answer starting `no` within the budget extends the pause by one `turn_quiet_seconds`, once (`_extended = True`), and the turn is then taken whatever the text; `yes`, no answer in the budget, or any error takes the turn at once and the request is closed. Never in composing, never on one word. The detail says `endpoint check: complete` / `not complete: pause extended` / `no answer in 0.25 s` (TT-22).
- Tests with the fake model scripted: the extension, the timeout, `yes`, the check off, `stt_enabled` off, a one-word turn, and that no request is made in composing.

**Done when:** with `endpoint_check = true` and the fake model answering `no`, a turn "turn the kitchen lights" is taken 1.8 s after its last stretch and the detail holds `endpoint check: not complete: pause extended`; with the fake model silent it is taken at 0.9 s plus 0.25 s with `endpoint check: no answer in 0.25 s`.

## 10. The face and the deck show the rest

**Files:** modified `src/autobot/tui/face.py`, `src/autobot/tui/reflex_actions.py`, `tests/tui/test_tui_reflex_actions.py`.

- `MEASURED_PREFIXES` gains `"caught tone after"`, `"endpoint check:"` and `"tone: "` so the deck's `measure` event carries them (DK-26, TT-22); `reflex_status` already shows the new rows since they follow a `recognised` row.
- `FaceModel.skills` marks the five session reflexes `ready` only while Mother runs (step 3) and the deck's HUD greys them otherwise (DK-33).
- Tests: the published `measure` lines hold a `tone:` line and the `caught tone after` line; `skills` shows `submit` not ready with the echo running.

**Done when:** the `current()` events of a session in composing hold `state: composing`, a `measure` line `tone: caught (stretch 2)` and the skill `submit` ready; with the echo running `submit` is not ready.

## 11. Review against the constraints

**Files:** none changed; `make test`, `make lint`, `make typecheck`.

- Read the diff back against `CONSTRAINTS.md`: `src/autobot/listener/` changes only in `ack.py`'s CLI, which renders and plays tones; the listener's service, its VAD, its wake and reflex paths are untouched; the only new request is text to the home model on the LAN, under `stt_enabled` (TT-20). The gathered turn is held in `Core._turn` only and never written (TT-20). `node .agents/skills/cr2-conformance/scripts/check.mjs` when outside cr2.

**Done when:** `git diff --stat` shows no file under `src/autobot/listener/` but `ack.py`, no test opens a device or a socket, and the three checks pass.

## 12. Choices the spec leaves open

1. **The yes and no words are restored as `[words] yes` and `[words] no`.** TT-7 answers "More?" with the `[words]` yes and no words, but the loader refuses those keys today (`_CONFIRMATION_WORDS`, "autobot no longer asks for a confirmation"). The plan restores them as plain word lists, used only by the composing prompt, and the Word lists screen edits them. See the open question.
2. **The semantic check asks `chat`, not `/v1/route`.** TT-4 asks for a `/v1/route`-sized request; `/v1/route` takes a transcript and a closed list of agents, not a yes/no question. A one-message non-streaming `chat` is the same size and reaches the same model.
3. **The router forwards the five verbs**, as it forwards `quiet`: the running experience the reflex reaches is the router, and Mother is its agent.
4. **The `caught` row is timed by `Core`** as a detail line, since the row starts at a stretch's end rather than at a reflex, and `Core` has the stretch's `speech_ended_at`; the reflex rows stay in `Reflexes.timings`.
5. **The mode header is a field of `FaceContext`** (`mode_header`), set by `Core` each frame and published with the `mother` event, so the screen draws it and computes nothing (DK-34).
6. **The tone CLI picks the family by verb**: the seven verb names are disjoint, so `python -m autobot.listener.ack taken` needs no flag.
7. **`[tones.mother]` is a sub-table of `[tones]`** parsed into `TonesConfig.mother`, as the spec's "Settled without asking" says, and `config_edit` learns a dotted table name for it.
8. **A control reflex of Mother's plays no heard tone**: `submit` and the rest are answered by her own tones (`taken`, reversed `caught`) or by the state change; only "nothing to <verb>" plays `heard`, as TT-8 says.

## 13. Out of scope

- Any change to the listener's service, its VAD gate, its wake or reflex detection (TT-20).
- The spec amendments listed under its "Changes needed elsewhere"; this plan writes code and tests only.
- Composing for any agent but Mother; a `thinking` tone; renaming the wake word or Mother.
- A design record for the deck or the terminal user interface.

## Settled without asking

- **Derived (TT-10, EC-7).** No reflex takes a slot; nothing is added to `match_reflex` or the loader for one.
- **Derived (TT-15, FS-12).** `Chime` already holds the clip's length with no tail; Mother's tones reuse it.
- **Derived (TT-17).** `taken` is chimed in `_ask` as the request leaves, and `[tones.mother] volume = 0` is admitted by the loader and ends the chime without a clip.
- **Derived (TT-11).** The instruction lines are committed strings with placeholders filled from `config.reflexes` when spoken.
- **Derived (DK-33, FS-16).** The session reflexes are skills in `FaceModel.skills` with no new code, since every configured reflex is listed; only `_reflex_ready` learns them.
- **Default.** `tests/agents/test_core_modes.py` is a new file beside `test_agent_core.py`, so the mode tests do not swell the existing one.
- **Default.** The continuation-word heuristic of TT-4 is a committed tuple in `core.py`, tuned in the code like the prompt.
- **Default.** The restored `[words] yes`/`no` ship as `["yes", "yeah", "yep"]` and `["no", "nope", "that's it"]`.

## Changes needed elsewhere

- **docs/specs/active/autobot-edge-control-plane-SPEC.md.** EC-9: `[words] yes` and `no` are back, used only by the composing prompt; the rest as the spec's own list says.
- **docs/context/SCHEMA.md.** `[words] yes` and `no` beside `compose`, with the rest of the spec's list.
- **AGENTS.md.** The Word lists entry edits `compose`, `yes` and `no`; the rest as the spec's list says.
- **config/autobot.toml.** The `[words]` comment no longer says there are no yes or no words (written in step 1).

## Open Questions

- **The yes and no words.** TT-7 reuses `[words] yes`/`no`, which the project removed when confirmations went (the loader refuses the keys by name). Restore them as word lists, or answer "More?" with a committed pair in `core.py`? Recommended: restore them, because the spec says so and TT-19 already treats `[words]` as the one home of spoken switches the owner renames on the Word lists screen.
