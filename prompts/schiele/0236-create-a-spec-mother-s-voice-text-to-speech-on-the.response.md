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

---
type: spec
title: "Mother's voice: text-to-speech on the inference server"
authority: prescriptive
status: active
describes:
  - src/autobot/agents/core.py
  - src/autobot/agents/speech.py
  - src/autobot/tui/face_voice.py
  - src/autobot/server/client.py
  - src/autobot/config.py
  - server/src/autobot_server/**/tts*
  - server/src/autobot_server/console/**
  - server/contract/**
  - config/autobot.toml
provenance:
  - run: schiele/0235
    at: 2026-11-29T13:56:59.090Z
    mode: create
---

# Mother's voice: text-to-speech on the inference server

This spec moves Mother's voice from piper on the NUC to a neural voice on the inference server on `GAMEON1`, which `CN-2` item 2 now allows. The NUC keeps streaming her answer from `/v1/chat`. Each sentence that `core.py` cuts from it goes to a new endpoint, `POST /v1/tts`. The audio that comes back is played as it arrives, through the echo canceller, while the reflex listener keeps listening. When the server is away, says `tts: false`, times out, or stops part-way through a sentence, that sentence and the rest of the answer fall back to Mother's own piper voice, `[voices] mother`, without asking the model again.

The engine is chosen by measurement, and Kokoro-82M is the first candidate. The owner chooses Mother's server voice on a Voices screen of the inference server console, and it is installed with the rest of a profile. Tier 1, autobot's own voice, stays on piper for good.

Rules MV-1 to MV-26 govern this. They build on:
- the server spec: IS-2, IS-4, IS-5, IS-6, IS-7, IS-9, IS-10, IS-11, IS-12, IS-15, IS-22, IS-23, IS-24, IS-26;
- the console spec: IC-6, IC-8, IC-9, IC-12, IC-13, IC-18, IC-19, IC-21, IC-26;
- the edge control plane spec: EC-3, EC-4, EC-8, EC-10, EC-11, EC-13, EC-15, EC-16;
- the face spec: FS-6, FS-12, FS-13;
- the persona spec: MO-5, MO-7, MO-8, MO-9, MO-12, MO-18, MO-22;
- TS-5, `CN-1` and `CN-2` as amended on 2026-11-29.

It amends the persona spec (MO-5, MO-9 and MO-22) and the specs listed under "Changes needed elsewhere".

## Numbered rules, each with its reason

### The endpoint

1. **MV-1. `POST /v1/tts` takes one sentence, or a short run of them, for one persona.**
   - **The request** is JSON with three fields:
     - `text`: plain text, at most 500 characters;
     - `voice`: the persona to speak as, today only `mother` (MV-18);
     - `format`: the audio format, today only `pcm16` (16-bit mono PCM at the voice's own sample rate).
   - **Refusals.** The server answers `400` to:
     - empty text, or text over the limit;
     - a persona that the installed profile does not map to a voice;
     - a format it does not offer.

     It answers `503` with `Retry-After` while `tts` is not ready or busy (IS-24).
   - **Authorisation.** The bearer token and the address filter apply as they do to every endpoint (IS-13). The request goes under `/v1`, on port `8300` (IS-2).

   Reason: `core.py` already cuts the answer into sentences, so one sentence is the natural unit. A length cap keeps one request from holding the card for a whole paragraph. Naming a persona, not an engine voice, keeps the NUC independent of the engine (MV-18). A `format` field lets a second format be added without breaking the contract (IS-22).

2. **MV-2. The audio streams back as server-sent events on the same port.**
   - **Events.** Each `audio` event carries one chunk: base64 samples, with the sample rate in the first one. A `done` event closes the stream with:
     - the audio's duration;
     - the time to the first chunk;
     - the engine and the voice that spoke it.

     An `error` event carries a one-line reason and ends the stream.
   - **Chunks** come as the engine makes them. The server never waits for the whole sentence before it sends the first one.
   - **Cancel.** A closed connection is the cancel, as for chat (EC-11). The server stops synthesising, and its `tts` slot is free within 0.5 s of the close.

   Reason: IS-2 allows no WebSocket and already streams chat as server-sent events. A second stream of the same kind needs nothing new on either side. Base64 costs a third more bytes, which is nothing on the house LAN. A closed connection is the only cancel a stateless server has (IS-5).

3. **MV-3. The server holds response text in memory only.** Text sent to `/v1/tts` is held only while it is synthesised. The server never writes the text or the audio to disk, never puts either in a log line, and never forwards them anywhere. The log line is IS-5's: method, endpoint, size, duration and status. Reason: `CN-2` item 3 says this in words. It mirrors IS-6 for audio: a server that keeps nothing cannot leak what the house heard.

4. **MV-4. `/v1/tts` keeps no state.** Every request stands alone. The server remembers no answer, no earlier sentence and no session. Which sentence comes next, and where the answer stands, are known only on the NUC. Reason: IS-5. A stateless server can fall away mid-answer with nothing to lose, which is what makes the fallback of MV-15 a clean switch.

5. **MV-5. `/health` reports `tts` as a job, like `stt`, `route` and `chat`.**
   - **Fields.** The `tts` job has `ready`, `model` (the engine), `voice` (the engine voice that `mother` maps to) and `reason`. The top-level `tts: false` flag goes.
   - **Readiness.** As for every job (IS-11, IS-23), `tts` is ready only after its model has loaded and answered one warm-up sentence. It is not ready with the reason "no voice chosen" while the installed profile names no voice.
   - **Contract version.** The contract's minor version goes up, because the change only adds fields (IS-22).

   Reason: the NUC needs to know whether to ask, before it asks (IS-23). Reporting `tts` in the same shape as the other jobs means the NUC's watcher and the console's Status screen need no special case.

6. **MV-6. The text-to-speech model gets a line of IS-10's VRAM budget, and it is the first to give way.**

   | Part | Budget |
   | --- | --- |
   | Speech-to-text | at most 2.5 GB (was 3 GB) |
   | Text-to-speech, weights and working memory | at most 0.5 GB |
   | Language model weights | about 5 GB |
   | Language model KV cache | at most 1.5 GB |
   | CUDA contexts, the text-to-speech engine's included | about 1 GB |
   | **Total** | **at most 10.5 GB**, unchanged |

   - **Loading order.** The text-to-speech model loads last.
   - **Not enough room.** When the budget check at start, or an out-of-memory error later, finds no room, `tts` reports not ready with the reason. Speech-to-text, routing and chat are never given up for it.
   - **Turing.** The engine runs in float16 or float32, since Turing has no bfloat16 (IS-10).

   Reason: the total cannot grow. The card has 11,264 MiB and the desktop takes about 0.3 GB. The speech-to-text cap was set before `large-v3-turbo` was measured, and `/health` shows about 7.6 GB in use with all three jobs loaded, so half a gigabyte moves from that line. An 82-million-parameter model needs well under that. `tts` gives way first because piper covers it on the NUC (`CN-2` item 1), and nothing covers the other jobs as well.

7. **MV-7. The engine is named by measurement. Kokoro-82M is the first candidate.**
   - **"Measured to sound better" (IS-10's condition) means three things together:**
     - the owner prefers the candidate voice to Mother's piper voice, `en_US-lessac-medium`, in at least four of five blind pairs (MV-8);
     - its time to first audio is at most 0.3 s at p95, for a sentence of up to 120 characters, on this card, while a chat answer is generating;
     - its real-time factor is at most 0.25 under the same load.
   - **Until then.** Until a candidate passes, `tts` is not ready and Mother speaks with piper.
   - **The engine is a setting.** It is `[server] tts_model`, a directory under `models/` that `make server-fetch-models` fills. Changing it needs no code change.
   - **Offline.** It is loaded from local files behind `enforce_offline()`, and nothing is downloaded at run time (IS-7).

   Reason: IS-10 set the condition but did not define it. A preference heard blind is the only honest test of "sounds better". The latency figures are what MV-10's budget needs. Synthesis runs beside chat generation on the same card, so it is measured under that load.

8. **MV-8. `make server-eval` measures text-to-speech, and the console holds the listening check.**
   - **What the evaluation measures.** On `GAMEON1` it synthesises a committed list of sentences (MV-24) with the profile's engine and voice. For each it measures:
     - the time to first audio, median, p95 and maximum;
     - the real-time factor;
     - the same two again while a committed chat request is streaming.

     It writes them into `run/server-eval-<profile>.json` beside the other measurements (IC-18).
   - **The listening check** runs on the Voices screen (MV-19). Five pairs are played: each committed sentence, in the candidate voice and in `en_US-lessac-medium`, in random order and unlabelled. The owner picks the one he prefers each time. The result is written into the same report.
   - **Lessac in the check.** The console renders the Lessac sentences on `GAMEON1` from the voice file that `make server-fetch-models` fetches.
   - **Not part of the routing criterion.** The text-to-speech figures are shown beside IS-26's criterion and are not part of it.

   Reason: IS-26 makes measurement the way a model is chosen. A listening check needs a browser and the owner, which a `make` subprocess cannot provide. Putting both in one report lets the install confirmation show them together (IC-9).

### Playback on the NUC while still listening

9. **MV-9. Mother's sentences are spoken by the server's voice when it is ready.**
   - **Only Mother.** Only the `mother` persona (MO-7) is sent to the server. That covers every model of her chain, her handoff line, and the handed-off answer she speaks.
   - **When.** It is sent only while `[server] tts_enabled` is `true` and the watcher says `tts` is ready (IS-23). The flag ships `false`, as `stt_enabled` does.
   - **How.** Each sentence that `SummaryStream` gives out goes to `/v1/tts` as it is cut, after the scrub of EC-15 has run on it. The face plays the audio as it arrives, so she starts speaking at the first sentence, not at the last token.
   - **Only text is sent.** No other host is asked (`CN-2` item 2).

   Reason: the owner wants a better voice for Mother, and `CN-2` now allows it. The scrub runs first because the server's voice must no more be able to say "autobot cancel" than piper can. A flag that ships off lets the owner turn it on once he has heard it.

10. **MV-10. Her first audio comes within IS-4's 2.0 s, and the server's share is 0.3 s.**
    - **The whole budget.** MO-12's 2.0 s, counted as MO-12 counts it, now includes the `/v1/tts` request for the first sentence.
    - **The server's share.** From the request to the first chunk, at most 0.3 s (MV-7).
    - **Measuring.** The detail panel shows the time to first audio beside the time to the first token, and says which voice spoke: the server's, or piper.
    - **Over budget.** A turn over budget is one detail line, as in MO-12.

    Reason: the owner set 2.0 s for a streamed local reply. A fall-through spends up to 1.5 s in the cascade, so the server's voice has to cost little. Showing which voice spoke lets the owner see a fallback.

11. **MV-11. One `/v1/tts` request is in flight at a time.**
    - **Sending.** Sentence n+1 is sent when sentence n's stream ends, which is while sentence n is still playing.
    - **Buffering.** Audio that has arrived waits in memory on the NUC until the sentence before it has finished playing.
    - **Nothing kept.** Nothing is written to disk.

    Reason: with a real-time factor of at most 0.25, a sentence finishes synthesising long before it finishes playing, so one request at a time leaves no gap. IS-24 gives a busy job one waiting request and then answers `503`, and one request in flight never reaches that limit.

12. **MV-12. The control plane holds as it does for piper.**
    - **The echo canceller.** The server's audio is played on `autobot_ec_sink`, so the canceller takes it as its reference, as it does for piper (EC-3).
    - **Reflexes.** The reflex listener runs the whole time (EC-5, EC-13).
    - **Speech-to-text.** The session's `/v1/stt` stream pauses while she speaks and for the tail after (EC-13). Playing server audio counts as speaking.
    - **The mouth.** The mouth meter, and in Mother mode her circular meter (FS-6, MO-25), follows the streamed samples as they are played.

    Reason: the owner asked for these, and each one already holds for piper. Where the audio was rendered must change nothing that the control plane relies on.

13. **MV-13. `stop talking` and `cancel` close both the chat and the text-to-speech connections.**
    - **The reflex `cancel`** closes the chat stream and the `/v1/tts` stream, and drops the audio waiting on the NUC, within EC-16's budget (EC-10, EC-11).
    - **`stop talking`** also closes both connections and drops the waiting audio. The session goes on listening (EC-8).
    - **The conversation after `stop talking`.** The part of her summary that she had already spoken is added to the conversation as her turn, because that is what the owner heard. With `cancel`, nothing is added (EC-10).

    Reason: the owner asked for both connections to close on both reflexes. Closing the chat stream on `stop talking` frees the card instead of generating words nobody will hear.

14. **MV-14. The listener holds its ears once per sentence, not once per chunk (FS-12).**
    - **When.** The hold is asked when a sentence's first chunk is ready to play.
    - **How long.** It is an upper bound: the sentence's characters, at the voice's slowest rate measured by the evaluation, plus the tail.
    - **Release.** It is released when the sentence's playback ends, as `Speaker` already releases it.

    Reason: a hold is a call to `python -m autobot.listener.control`, and a call for every chunk would be dozens per sentence. An upper bound that is released early covers a sentence whose length is not yet known when it starts to play.

### Fallback

15. **MV-15. When the server's voice fails, that sentence and the rest of the answer go to piper.**
    - **What triggers it.** Any of these:
      - the server is away;
      - `tts` is not ready in `/health`;
      - a `503`, a `400` or an `error` event;
      - no first chunk within the timeout;
      - a gap between chunks longer than its timeout (MV-16).
    - **What happens.** The sentence it struck, and every later sentence of the same answer, is spoken by piper on the NUC in `[voices] mother` (MO-9). The model is not asked again.
    - **A sentence already playing** when its stream stopped is spoken again from its start in piper.
    - **The detail panel** gets one line naming the reason.

    Reason: `CN-2` item 1 and IS-4 make piper the voice that always works. Not asking the model again keeps the answer the same and costs nothing. Saying the broken sentence again whole means no part of the answer is lost. Staying on piper for the rest of the answer keeps one voice inside one answer.

16. **MV-16. The text-to-speech timeouts are in `[server]`, shaped like the speech-to-text ones.**

    | Key | Starting value | Meaning |
    | --- | --- | --- |
    | `tts_timeout_base` | 0.5 s | longest wait for the first chunk |
    | `tts_timeout_per_char` | 0.01 s | added per character of the text, for the whole stream |
    | `tts_chunk_timeout` | 0.5 s | longest gap between two chunks |

    On a timeout the NUC closes the connection, falls back at once, and does not try again (IS-4). Reason: the owner asked for timeouts in the style of `stt_timeout_base` and `stt_timeout_per_second`. The length of the text is known before the request and the length of the audio is not, so the per-unit term counts characters.

17. **MV-17. The NUC never waits on the server's voice.** Piper loads both personas' voices when the face opens (MO-12), so a fallback never waits for a voice to load. The next answer asks the server again only if the watcher says `tts` is ready. A watcher that says it is not ready sends the whole answer to piper without asking. Reason: IS-4 holds. A server that is away costs at most one timeout per answer, never one per sentence.

### Choosing the voice on `GAMEON1`

18. **MV-18. Mother's server voice lives in the profile on the server. The NUC asks for the persona `mother`.**
    - **The profile.** It gains `tts_voice`, the engine voice that `mother` maps to (IC-8).
    - **The server's configuration.** It gains `tts_model` (MV-7).
    - **The NUC.** Its `[voices]` keeps only the piper voices. `[voices] mother` is Mother's piper fallback (MO-5, MO-9).
    - **Without a profile.** With no installed profile, or a profile with no voice, `tts` is not ready (MV-5), and Mother speaks with piper.

    Reason: the voice is heard and chosen on the console, installed and reverted with the profile (IC-9), and measured with it (MV-8). If the NUC sent an engine voice name read from `/health`, the NUC would need to know the engine's voice names, and a voice change would need an edit on both hosts. Keeping it on the server makes a voice change one install, in the place where the voice was heard.

19. **MV-19. The console gains a Voices screen.**
    - **The list.** It shows the voices the installed or candidate engine offers, with each voice's measured time to first audio on this card.
    - **Preview.** It plays a fixed, committed preview line in any voice. The owner can type another line, which is held only for that preview.
    - **The listening check.** The screen runs the blind check of MV-8.
    - **Choosing.** It sets `tts_voice` in the candidate profile. It is installed like every other setting: with IC-9's confirmation, which shows the text-to-speech measurement and the listening check or says plainly that there is none, and with IC-6's hold where the engine changes, and revert.
    - **Reload.** IC-6's reload loads and warms `tts` again only when the profile's `tts_model` changes. A voice change takes effect on the next request.
    - **Refusals.** The screen refuses a voice that the engine does not offer, and a `tts_model` directory with a missing model file.

    Reason: the owner wants to choose Mother's voice by ear, on the card that will speak it, with its speed beside it. This uses the console's candidate, install and revert pattern rather than adding a second one.

20. **MV-20. The preview plays on `GAMEON1` only, and the NUC is never involved.**
    - **The path.** The console asks for a preview through a new `speak` operation of the loopback-only admin path (IC-6), not through `/v1/tts`.
    - **The audio.** It is held in memory, relayed to the browser on `GAMEON1`'s Windows side, and played there.
    - **Nothing kept.** The audio and any typed line are never written or logged (IC-19).
    - **The NUC.** Nothing on the NUC plays a preview, and the console never connects to it (IC-20).
    - **Shared card.** A preview shares the card with the NUC's requests, as the Playground does, and the screen says so (IC-16).

    Reason: the NUC's contract stays persona-only (MV-18), so a voice that is not installed can only be heard through a loopback path. IC-20 keeps the console off the NUC. IC-21 is amended so that the console may play synthesised audio. It still accepts and stores none.

21. **MV-21. The Voices screen is Mother's.** It is titled Mother, and the voice that is installed or being tried is shown in her CRT panel. The rest of the screen keeps the console's bright grid style (MO-17, MO-18). Reason: the persona spec puts Mother's brand on every console screen that shows her, and this screen is where her voice is chosen.

### Tests and privacy

22. **MV-22. The server's tests use a fake engine and check that nothing is written.**
    - **What they drive.** `/v1/tts`, the admin `speak` operation and the `/health` job, all with a fake engine (IS-12).
    - **What they check:**
      - no file is created;
      - no log line carries the text or the audio (MV-3);
      - a closed connection frees the slot (MV-2);
      - the budget refusal of MV-6 happens.
    - **Contract.** The examples are checked against `server/contract/` from both sides.

    Reason: IS-12 and IS-6. A promise not to write is only kept if a test watches for writes.

23. **MV-23. The NUC's tests use fakes for the client and the audio backend.** No network and no speaker. They cover:
    - the choice between server and piper;
    - each fallback trigger of MV-15, including a stream that stops part-way;
    - one request in flight;
    - the hold per sentence;
    - closing both connections on `cancel` and `stop talking`;
    - the scrub running before the request.

    Reason: `AGENTS.md` and EC-18 keep the tests off the hardware and the network.

24. **MV-24. The preview line and the evaluation sentences are committed strings.** They are text in the repository. They are never the owner's recordings and never anything computed from them (TS-5). Reason: TS-5. Text that is committed can be measured again on any day with the same result.

25. **MV-25. Tier 1 stays on piper for good.** These are always spoken by piper on the NUC in `[voices] reflex`, and never by the server:
    - the acknowledgement;
    - every confirmation;
    - side-task answers;
    - the "did not catch that" line;
    - every agent whose persona is `reflex`.

    Reason: the acknowledgement must never wait on the network (IS-15, `CN-2` item 1). Keeping all of Tier 1 local also keeps the two tiers' voices apart (MO-8), and keeps control working with `GAMEON1` off (EC-1).

26. **MV-26. `make echo-check` plays the server's voice too.** The EC-4 fixture holds the wake phrase and every reflex phrase in every voice the speaker can play. While a server voice is installed, that includes Mother's server voice. The fixture is synthesised text, not the owner's voice, and is committed like the others. Reason: EC-4 tests the canceller against exactly what autobot could say, and the server's voice is now one of those things.

## Settled without asking

- **Derived (`CN-2`).** The prerequisite holds: `CONSTRAINTS.md` carries the 2026-11-29 amendment that lets response text go to `/v1/tts` on `GAMEON1`.
- **Derived (IS-2, IS-9).** The audio stream is server-sent events on port 8300, because no WebSocket is allowed (MV-2).
- **Derived (EC-11, IS-5).** A closed connection cancels a `/v1/tts` stream, and there is no cancel endpoint (MV-2).
- **Derived (EC-15).** The scrub runs on the text before it is sent (MV-9).
- **Derived (IS-24).** One request in flight never meets the `503` limit (MV-11).
- **Derived (IS-15, `CN-2` item 1).** Tier 1 stays on piper for good (MV-25).
- **Derived (IC-20).** The preview never plays on the NUC, and it goes through the loopback admin path (MV-20).
- **Default.** `MV-` is a free rule prefix. The prefixes in use are `CN`, `WW`, `TS`, `RR`, `AS`, `FS`, `AG`, `GC`, `IS`, `EC`, `IC` and `MO`.
- **Default.** Mother's voice lives in the profile, and the NUC sends the persona (MV-18), as the transcript recommended.
- **Default.** The text-to-speech line is 0.5 GB, taken from the speech-to-text line so the total stays 10.5 GB (MV-6).
- **Default.** The listening check is five blind pairs, of which the server voice must win four. The limits are 0.3 s to first audio at p95 and a real-time factor of 0.25 (MV-7).
- **Default.** `[server] tts_enabled` ships `false`, like `stt_enabled` (MV-9).
- **Default.** The timeouts start at 0.5 s base, 0.01 s per character and a 0.5 s gap between chunks (MV-16).
- **Default.** A sentence cut off part-way is said again whole in piper, and the rest of the answer stays on piper (MV-15).
- **Default.** After `stop talking`, what she had already said is kept as her turn (MV-13).
- **Default.** The text limit is 500 characters, and `pcm16` is the only format for now (MV-1).

## Changes needed elsewhere

- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.**
  - IS-10: `/v1/tts` is no longer reserved; add MV-6's budget line and MV-7's condition.
  - IS-11: `tts` becomes a job in `/health` (MV-5).
  - IS-4: add a text-to-speech line again, with piper as the fallback and the timeouts of MV-16.
  - IS-2: chat tokens and text-to-speech audio are the two server-sent-event streams.
  - IS-6: text sent to `/v1/tts` is held in memory only (MV-3).
  - IS-26: the evaluation measures text-to-speech (MV-8).
  - The summary: drop "Text-to-speech is reserved for a later revision."
- **docs/specs/active/autobot-inference-server-console-SPEC.md.**
  - IC-6: add the `speak` operation; reload `tts` only when `tts_model` changes.
  - IC-8: the profile gains `tts_voice`.
  - IC-9: the install confirmation shows the text-to-speech measurement and the listening check.
  - IC-12: Status shows the `tts` job and its share of the VRAM budget.
  - IC-18 and IC-26: the evaluation measures text-to-speech, and the reports show its figures side by side.
  - IC-21: the console may play synthesised audio in the browser, and still accepts and stores none.
  - Add the Voices screen (MV-19 to MV-21).
  - "Not in this spec": remove "Text-to-speech".
- **docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md.**
  - MO-5: `[voices] mother` is Mother's piper fallback whenever the server's voice is on. The server voice lives in the profile, not beside it in `[voices]`.
  - MO-9: the later spec is this one.
  - MO-22 and the summary: "all speech is synthesised by piper on the NUC" no longer holds for Mother.
- **docs/specs/active/autobot-edge-control-plane-SPEC.md.**
  - EC-4: the fixture includes the server voice (MV-26).
  - EC-8: `stop talking` closes the chat and text-to-speech connections (MV-13).
  - EC-10: the connections closed include `/v1/tts`.
  - EC-13: server audio counts as speaking.
- **docs/specs/active/autobot-the-face-SPEC.md.**
  - FS-6: the meter follows streamed samples.
  - FS-12: one hold per sentence, as an upper bound released early (MV-14).
  - FS-13: Mother's speech may be synthesised on `GAMEON1`, and the face opens a connection to the server for it.
- **docs/context/SCHEMA.md.**
  - `[server]` gains `tts_enabled`, `tts_timeout_base`, `tts_timeout_per_char`, `tts_chunk_timeout` and `tts_model`.
  - The profile gains `tts_voice`.
  - Add the `/v1/tts` request and stream, the `tts` job in `/health`, and the text-to-speech measurement in the evaluation report.
- **server/contract/.** Add `tts-request.json` and `tts-stream.txt`. In `health.json`, add the `tts` job and remove the `tts` flag. Raise the minor version in `contract.json`.
- **config/autobot.toml.** Add the `[server]` text-to-speech keys, with `tts_enabled = false`.
- **docs/context/GLOSSARY.md.** TTS is no longer "always local" but inside the house. Add "server voice" and "Voices screen".
- **docs/context/ARCH.md.** The spoken-response seam may send Mother's sentences to `/v1/tts` and falls back to piper.
- **docs/decisions/ (new ADR).** Record Mother's server voice:
  - Kokoro-82M as the candidate, chosen by measurement;
  - the voice kept in the server's profile;
  - piper as the fallback, and Tier 1 on piper for good.

  Number it after the ADRs already reserved (0007, 0008 and the persona's), unless it rides along in ADR 0007 as `CONSTRAINTS.md` allows.
- **AGENTS.md.** Mention `/v1/tts`, `[server] tts_enabled`, and the Voices screen on `GAMEON1`.

## Open Questions

- **Opus or raw PCM over the LAN.** Should the stream carry Opus rather than `pcm16`? Recommended: `pcm16`, because 24 kHz mono is under 50 kB/s on the house LAN, and Opus would add an encoder on the server and a decoder on the NUC without any gain the owner would hear.
- **A game taking the card.** When a game takes the GPU (IS-24) and `tts` is not ready, should Mother fall to piper for the rest of the session, or only for the sentence or answer it struck? Recommended: the rest of the answer as MV-15 says, then for each later answer follow the watcher's readiness, because the watcher already stops asking a server that is not ready and this switches back as soon as the card is free.
