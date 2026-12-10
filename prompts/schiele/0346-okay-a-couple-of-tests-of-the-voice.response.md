---
run: schiele/0346
at: 2026-12-10T13:26:36.164Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: 650477589db5
template-sha: f7093a112dd1
commit: 7887dda+
attachments: []
read:
  - AGENTS.md
outcome: success
usage:
  input: 843807
  output: 18155
  peak: 102641
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 44
  sandbox: true
---

I've finished reading; here is the review. I changed no files — this was a diagnosis and a design read, and the one change I'd make first (below) is yours to decide.

## 1. The reflexes: what each one checks, and whether it works

All five configured reflexes plus the two home words match and are wired to an action (I ran the matcher against sample phrases: `autobot cancel`, `Autobot, check progress.`, `auto bot stop talking`, `autobot repeat that`, `autobot server status`, `autobot go back`, `autobot go home` all match; `autobot, cancel that` and `hey autobot cancel` correctly do not — a reflex must be exactly wake phrase + phrase, nothing else).

| Phrase | What it does | Verdict |
|---|---|---|
| **cancel** (reflex) | `Reflexes._cancel`: hushes speech, closes every request in flight, ends the session from any level, close tone. | Works. Note it is different from the *keyword* `cancel` inside a session, which goes back one level only. |
| **check progress** | `Reflexes._progress`: reads the running experience's `progress()` snapshot and speaks one line ("Mother is thinking, for 4 seconds, waiting on the home model"); "Nothing is running." when idle. Read-only. | Works. |
| **stop talking** | `Reflexes._quiet`: hush + the agent's `quiet()`; Mother drops the rest of the answer, keeps what she had said as her turn, and goes back to listening. | Works. |
| **repeat that** | `Reflexes._repeat`: speaks `face.last_summary`, "Nothing to repeat." otherwise. | Works, but it repeats only the one-line *summary*, never the detail. |
| **server status** | `Reflexes._server`: speaks `server_state.describe(face.seams.watch)` — the daemon's `ServerWatch`, which polls `GET /health` on `http://gameon1.lan:8300` every 5 s with a 1 s timeout and the token at `secrets/server-token`. Two failed polls in a row → `down`. | **Working as designed — and it is telling you the truth.** |
| **go back / go home** | Home words said alone after the wake: end the session at once, no linger, screen to the map. | Works. |

### Why "server status" says the server is down while Mother answers

"Server status" is not about Mother. It is the NUC's view of the GPU inference server on GAMEON1, and that same view gates three other things: Mother's `local` model (`choices()` in `agents/models.py` skips `local` when `watch.ready("chat")` is false), routing tier 3, and server STT. Mother's definition is `model = "local"`, `fallback = ["gemini", "the server is away"]`. So when the watcher says the server is down, Mother silently falls through to **Gemini** — and on the Gemini path her tools are removed (TK-13) and her system prompt gets `TOOLS_UNAVAILABLE`: *"If the owner asks about the kitchen or a list, say in one line that you cannot reach it."*

That is exactly the sentence you heard: **"I cannot reach the lists right now, Charles"** is Mother on Gemini with no tools. You did not hit the `lists` keyword door (that door's lines are different: "I can do these: add something to a list…"). Both symptoms are one fault: the NUC thinks GAMEON1 is unreachable.

The logs agree. The listener logs `session: stt ready` whenever the daemon's watcher hands it a ready server. There are 40 such lines ever; the last is **2026-12-08 21:18**. Nothing on Dec 9 or this morning. The daemon itself never logs the server's state (only the face's ticker shows "server away"), which is why you had no way to see this.

The watcher marks `down` for exactly four reasons: no answer twice in a row (DNS for `gameon1.lan`, firewall, the server process not bound on 8300, or `/health` slower than `health_timeout = 1.0`); the token file missing / empty / not mode 0600 (yours is 0600 and 44 bytes, so that's fine); or a **contract major version mismatch** — the NUC's checkout is at contract `1.2`; if GAMEON1 is running an older server package, the first health answer is rejected with "contract X is not 1". I could not run the check from the sandbox (no network), so please run on the NUC:

```
make server-ping
```

It prints `up`/`degraded`/`down` with the one-line reason, which will say which of the four it is. If it says `up`, the daemon has a stale state and `make down && make up` (daemon restart) is the next test.

**The change I'd make first:** have the daemon write one log line per server state change (`daemon: server up` / `server down: <reason>`) in `run/daemon.log`. `ServerNotice.changed()` already computes it for the ticker; it's a two-line addition in `service.py`'s pass. Also worth considering: when Mother falls back to Gemini, the panel says `FELL_BACK`, but nothing is *spoken* — you can't tell by ear which brain answered. One short spoken aside ("on Gemini; the server is away") or a distinct tone would have made this obvious on the spot.

## 2. The keyword layer — what's right, what isn't

**Rules are matched by prefix at a word start** (`routing.contains_command`): `list` matches *listen*, *listed*; `time` matches *timer*, *times*; `dinner` matches *dinnertime*. Real collisions I checked against the shipped config:

- `"what time is dinner"` → **time agent** (rule 4 beats rule 10)
- `"set a timer for ten minutes"` → **time agent**
- `"autobot listen to this"` / `"listen, what are we having tonight"` → **lists agent** (rule 8)
- `"add eggs to the list"` → **lists agent**, never the kitchen's `add X to the list` form (same words; the lists rule fires first on `list`). KA-10 lists that form for the kitchen door, so today it's unreachable by keyword.
- `"we're out of cumin"`, `"we're low on rice"`, `"how much rice do we have"`, `"undo that"`, `"we're eating out friday"` → **no rule**. These rely on tier 2 (semantic, threshold 0.6) matching the `examples`. With the server down and tier 2 below threshold, they fall to "I didn't catch that" — because Mother as the catch-all also requires `watch.ready("chat")` (`router._unmatched`). So right now, with the server seen as down, *most of the kitchen's spoken forms are unreachable*, and the catch-all is dead too.

**The two keyword doors (`lists`, `kitchen`) are dead ends by design**: a sentence outside their forms gets "I can do these…" and is *not* passed to Mother. That is the spec (TK-12, KA-10), but it is the main reason the layer feels confusing: you must know the magic phrasing or get bounced, and the phrasing overlaps between the two doors (`list`).

**How to invoke the kitchen today**, for the record: wake, then a sentence containing `dinner`, `pantry` or `kitchen` ("what's for dinner", "plan dinner for the week"); or `mother` + anything, and Mother uses the ten kitchen tools — *only when the server is up*. "Autobot, mother, plan this week's dinners" is the sentence that will work once GAMEON1 is reachable again.

Recommended fixes, cheapest first:
1. **Whole-word match for short commands** (`time`, `list`, `echo`): require the keyword to end at a word end (as `words.stands_in` already does for the action/home words), or accept `lists` via its own rule, which already exists. `contains_command` is one function; `tests/test_routing.py` pins the prefix behaviour, so this is a spec-level change to RR/FS-15 — small but deliberate.
2. **Order the kitchen rules before the lists rules**, or drop the `list` rule's prefix reach, so "add eggs to the list" goes where KA-10 says.
3. **Let the doors fall through** on an unrecognised sentence: when `parse()` returns None, hand the transcript to Mother instead of refusing (when chat is ready; refuse with the forms line when it is not). That keeps the door's instant answers and removes the dead end.
4. **Make the catch-all honest when the server is away**: "I didn't catch that" is misleading when the real reason is "the home model is away". Say that, once per session.

## 3. The two-step ("autobot" … "mother") and endpointing

Your instinct is right on both counts, and I'd keep the layering:

- **Keep the reflex/keyword layer separate and first.** It's the only path that works with every model away, it's instant, and `cancel`/`go back` always get you out. Nothing I'd change in that principle.
- **You don't need a new listener to lose the extra "mother" step.** The pieces already exist: with `kind = "text_match"` on the wake phrase the listener already takes words said in one breath after the wake (`"autobot, echo"` routes at once from the waking stretch — `router` step 1). And `router._unmatched` already hands anything no rule matched to Mother as the default. So **"Autobot, what are we having tonight?"** is *already designed* to reach Mother without saying her name — it only looked broken because (a) the server is down so the catch-all refuses, and (b) prefix collisions and the dead-end doors intercept sentences before they get there. Fix §1 and §2 and the one-breath path works; saying "mother" explicitly remains available as the crisp override.
- **Endpointing is already in two places, and that's the problem to tune, not rebuild.** The listener cuts a *stretch* with Silero VAD + a hangover (that's the "hold: 1.55 s" lines in `run/listener.log`); then Mother's `_listening` waits `[timing] turn_quiet_seconds = 1.2` after the last stretch before she treats what she has as a turn, and at the agents' level the router waits `[session] idle_seconds = 5` for a command. The "doesn't know when to stop listening" feeling is the VAD hangover + 1.2 s stacking, with no end-of-turn cue to you. Two cheap improvements: play the `heard` tone when Mother accepts a turn (today only non-Mother agents chime, MO-10), so you know the pause was taken as "done"; and treat a falling pitch/full stop — or simply the stretch ending with a question mark in the transcript — as an early endpoint. A proper semantic endpointer (ask the home model "is this utterance complete?") is a GAMEON1 job, and it's the one place where a tiny model call would buy real fluidity; I would not put it on the NUC.

So: not a reinvention. Get the server watcher's reason (`make server-ping`), add the daemon log line and a spoken fallback cue, fix the three keyword collisions and let the doors fall through to Mother. After that "autobot, <sentence>" reaches Mother in one breath, "autobot, mother" still works as the explicit door, and `cancel`/`go back` keep their job.

**What I could not do:** run `make server-ping` from here (the sandbox has no network), and read the daemon's live server state (it isn't logged). No files were changed.
