---
run: schiele/0224
at: 2026-11-29T12:56:24.042Z
mode: publish
agent: publish
model: claude:claude-opus-5-5
target: docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html
template: publish
prompt-sha: 5daa1ca8284a
template-sha: 504034559b06
commit: e394ecd
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/publication.md
  - docs/context/GLOSSARY.md
  - docs/context/ARCH.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - config/autobot.toml
  - docs/specs/active/agent-sessions-SPEC.md
outcome: success
usage:
  input: 175208
  output: 31933
  peak: 70133
  window: 1000000
cost: 0
---

<!--
---
type: publication
title: "Reflex, Mother, and the Fleet: a three-tier voice architecture"
summary: "An introduction for customer engineers to autobot's three tiers. Tier 1 is a voice control layer that uses no model. Tier 2 is Mother, a local language model. Tier 3 is a fleet of cloud utilities. The article covers how an utterance falls through the tiers, why each tier has its own voice, where state belongs, and whether this is a pattern worth naming."
format: html
authority: descriptive
describes:
  - docs/context/**
  - docs/specs/**
  - docs/decisions/**
  - config/autobot.toml
  - src/autobot/**
  - server/**
provenance:
  - run: schiele/0223
    at: 2026-11-29T12:56:24.042Z
    mode: publish
---
-->
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reflex, Mother, and the Fleet: a three-tier voice architecture</title>
<script src="https://cdn.tailwindcss.com"></script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Michroma&family=Inter:wght@300;400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<script>
tailwind.config = {
  theme: {
    extend: {
      fontFamily: {
        disp: ['Michroma', 'Inter', 'sans-serif'],
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'monospace']
      },
      colors: {
        t1: '#e8501c',
        t2: '#0f9d6b',
        t3: '#1f5fd6',
        ink: '#0b0d10',
        hull: '#f4f5f6',
        rule: '#d9dcdf'
      }
    }
  }
}
</script>
<style>
  html { scroll-behavior: smooth; }
  body { background: #ffffff; color: #0b0d10; }
  .disp { font-family: 'Michroma', sans-serif; letter-spacing: .14em; text-transform: uppercase; }
  .eyebrow { font-family: 'Michroma', sans-serif; letter-spacing: .28em; text-transform: uppercase; font-size: .66rem; color: #6b7280; }
  .gridbg {
    background-image:
      linear-gradient(to right, rgba(11,13,16,.045) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(11,13,16,.045) 1px, transparent 1px);
    background-size: 32px 32px;
  }
  .panel { background: #fff; border: 1px solid #d9dcdf; border-radius: 2px; }
  .hull { background: #f4f5f6; }
  .crt {
    background: #07110c; color: #5dffa8; font-family: 'IBM Plex Mono', monospace;
    border-radius: 10px; box-shadow: inset 0 0 0 2px #1b2a22, inset 0 0 40px rgba(93,255,168,.07);
    position: relative; overflow: hidden;
  }
  .crt::after {
    content: ""; position: absolute; inset: 0; pointer-events: none;
    background: repeating-linear-gradient(to bottom, rgba(255,255,255,.035) 0 1px, transparent 1px 3px);
  }
  .crt .dim { color: #2fa86a; }
  .blink { animation: blink 1.1s steps(1) infinite; }
  @keyframes blink { 50% { opacity: 0; } }
  .tierbar { border-left-width: 6px; }
  .chip { font-family: 'IBM Plex Mono', monospace; font-size: .78rem; border: 1px solid #d9dcdf; padding: .3rem .6rem; border-radius: 999px; background: #fff; transition: all .15s; }
  .chip:hover { border-color: #0b0d10; }
  .step-in { animation: stepin .35s ease-out both; }
  @keyframes stepin { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
  .node { transition: all .25s; }
  .node.on { box-shadow: 0 0 0 3px currentColor; transform: translateY(-2px); }
  .arrow { transition: opacity .25s; opacity: .25; }
  .arrow.on { opacity: 1; }
  input[type=range] { accent-color: #0b0d10; }
  .tab.active { background: #0b0d10; color: #fff; }
  .pill { font-family: 'Michroma', sans-serif; font-size: .58rem; letter-spacing: .18em; text-transform: uppercase; padding: .2rem .5rem; border-radius: 2px; }
  table.spec td, table.spec th { border-bottom: 1px solid #e5e7eb; padding: .55rem .6rem; vertical-align: top; text-align: left; }
  table.spec th { font-family: 'Michroma', sans-serif; font-size: .6rem; letter-spacing: .18em; text-transform: uppercase; color: #6b7280; font-weight: 400; }
  .monolith { background: linear-gradient(180deg,#0b0d10,#22262b); }
</style>
</head>
<body class="font-sans antialiased">

<!-- ======= Masthead ======= -->
<header class="gridbg border-b border-rule">
  <div class="max-w-5xl mx-auto px-6 pt-14 pb-16">
    <div class="flex items-center justify-between">
      <span class="eyebrow">autobot · field notes · no. 001</span>
      <span class="eyebrow hidden sm:inline">For customer engineers trading agent patterns</span>
    </div>
    <div class="mt-14 grid md:grid-cols-[1fr_auto] gap-10 items-end">
      <div>
        <h1 class="disp text-2xl sm:text-4xl leading-snug">Reflex, Mother,<br>and the Fleet</h1>
        <p class="mt-4 text-lg text-gray-600 font-light">A three-tier voice architecture: a control layer that uses no model, wrapped around a local language model, which in turn manages cloud agents.</p>
      </div>
      <div class="flex gap-3 items-end" aria-hidden="true">
        <div class="w-10 h-24 bg-t1"></div>
        <div class="w-10 h-36 bg-t2"></div>
        <div class="w-10 h-48 monolith"></div>
      </div>
    </div>

    <p class="mt-12 max-w-3xl text-[1.05rem] leading-relaxed text-gray-800">
      autobot is a personal, always-on voice assistant that runs on an Intel NUC in my house. It is organised as three tiers, and each tier speaks in its own voice.
      <b class="text-t1">Tier 1</b> is plain word capture on the NUC. It listens for the wake word followed by a fixed phrase, and it controls the runtime by voice without any model. Most of its actions ask for a spoken confirmation first.
      <b class="text-t2">Tier 2</b> is <b>Mother</b>, a local large language model on a GPU PC on the house LAN. Anything Tier 1 doesn't recognise falls through to her.
      <b class="text-t3">Tier 3</b> is a fleet of cloud utilities. These include Gemini through the Agent Development Kit and Google APIs such as Weather and, next, Maps. Mother hands work to them, along with the context and a pointer to durable storage.
      This article explains each tier, the timing that makes Tier 1 hard to trigger by accident, how an utterance falls from tier to tier, where state should live, and why each tier gets its own personality. It ends by asking whether this is a pattern worth naming.
      Some of what follows is running today and some is still design. Each part is marked.
    </p>

    <div class="mt-8 flex flex-wrap gap-2 text-sm">
      <a href="#picture" class="chip">01 · The picture</a>
      <a href="#tier1" class="chip">02 · Tier 1</a>
      <a href="#tier2" class="chip">03 · Mother</a>
      <a href="#tier3" class="chip">04 · The fleet</a>
      <a href="#sim" class="chip">05 · Try it</a>
      <a href="#state" class="chip">06 · State</a>
      <a href="#personas" class="chip">07 · Personas</a>
      <a href="#pattern" class="chip">08 · Is it a pattern?</a>
      <a href="#status" class="chip">09 · Status</a>
      <a href="#open" class="chip">Open questions</a>
    </div>
  </div>
</header>

<main class="max-w-5xl mx-auto px-6">

<!-- ======= 01 The picture ======= -->
<section id="picture" class="py-16 border-b border-rule">
  <div class="eyebrow">01</div>
  <h2 class="disp text-xl mt-2">The three tiers in one picture</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">
    Everything you say to autobot meets the cheapest, fastest and most predictable tier first. It moves up to the next tier only when the tier below can't handle it. Each step up costs more and can do more, and each tier runs in a different place. Select a tier to see what it does.
  </p>

  <div class="mt-8 grid md:grid-cols-[1.1fr_1fr] gap-6">
    <div class="space-y-3" id="stack">
      <button data-t="3" class="tierbtn w-full text-left panel tierbar border-l-t3 p-5 hover:bg-hull transition">
        <div class="flex items-center justify-between"><span class="pill bg-t3 text-white">Tier 3</span><span class="eyebrow">Google Cloud</span></div>
        <div class="disp text-sm mt-3">The fleet</div>
        <div class="text-sm text-gray-600 mt-1">Gemini and ADK agents, Google APIs. Called with a task and returns data.</div>
      </button>
      <div class="flex justify-center text-gray-400 text-xs font-mono">▲ falls through when Mother needs reach, knowledge or durable work</div>
      <button data-t="2" class="tierbtn w-full text-left panel tierbar border-l-t2 p-5 hover:bg-hull transition">
        <div class="flex items-center justify-between"><span class="pill bg-t2 text-white">Tier 2</span><span class="eyebrow">GPU PC · house LAN</span></div>
        <div class="disp text-sm mt-3">Mother</div>
        <div class="text-sm text-gray-600 mt-1">A local LLM that talks with you, uses its tools and knows which Tier 3 agents exist.</div>
      </button>
      <div class="flex justify-center text-gray-400 text-xs font-mono">▲ falls through when no reflex or command matches</div>
      <button data-t="1" class="tierbtn w-full text-left panel tierbar border-l-t1 p-5 hover:bg-hull transition">
        <div class="flex items-center justify-between"><span class="pill bg-t1 text-white">Tier 1</span><span class="eyebrow">Intel NUC · always on</span></div>
        <div class="disp text-sm mt-3">Reflexes</div>
        <div class="text-sm text-gray-600 mt-1">The wake word plus an exact phrase. No model, no network. Runs even while autobot is talking.</div>
      </button>
    </div>
    <div class="panel p-6" id="tierdetail" aria-live="polite"></div>
  </div>

  <div class="mt-8 grid sm:grid-cols-3 gap-4 text-sm">
    <div class="hull p-4"><div class="eyebrow">Latency</div><div class="mt-2 font-mono">T1 &lt; 1 s · T2 ≈ 2 s to first word · T3 seconds+</div></div>
    <div class="hull p-4"><div class="eyebrow">Cost per call</div><div class="mt-2 font-mono">T1 zero · T2 electricity · T3 billed, capped</div></div>
    <div class="hull p-4"><div class="eyebrow">Fails over to</div><div class="mt-2 font-mono">T1 nothing (it's the floor) · T2 → Gemini → a spoken line</div></div>
  </div>
</section>

<!-- ======= 02 Tier 1 ======= -->
<section id="tier1" class="py-16 border-b border-rule">
  <div class="eyebrow">02 · <span class="text-t1">Tier 1</span> · built</div>
  <h2 class="disp text-xl mt-2">Reflexes: control that doesn't depend on a model</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">
    Tier 1 runs on the NUC. Its speech-to-text is <i>faster-whisper</i> <code class="font-mono text-sm">tiny.en</code> running locally, and it speaks with <i>piper-tts</i> in the voice <b>Joe Medium</b>. It does two jobs, and it uses no language model for either.
  </p>
  <div class="mt-6 grid md:grid-cols-2 gap-6">
    <div class="panel p-6">
      <div class="pill bg-t1 text-white inline-block">Reflexes</div>
      <p class="mt-3 text-sm text-gray-700 leading-relaxed">A short list of exact <b>"autobot + phrase"</b> commands. A <i>reflex listener</i> keeps running through every session, even while autobot is talking (barge-in). Reflexes are checked before anything else, and they work with the GPU PC switched off and with no network at all.</p>
    </div>
    <div class="panel p-6">
      <div class="pill bg-t1 text-white inline-block">Commands</div>
      <p class="mt-3 text-sm text-gray-700 leading-relaxed">Keyword routes that send you to a specific agent: <span class="font-mono">time</span>, <span class="font-mono">weather</span>, <span class="font-mono">forecast</span>, <span class="font-mono">camera</span>, <span class="font-mono">echo</span>, <span class="font-mono">introduce</span>, <span class="font-mono">question</span>. A command can come in the same breath as the wake word or within the idle window after it, which starts at five seconds.</p>
    </div>
  </div>

  <h3 class="disp text-sm mt-12">The reflexes in service today</h3>
  <div class="overflow-x-auto mt-4">
    <table class="spec w-full text-sm">
      <thead><tr><th>Say</th><th>Kind</th><th>Joe asks first</th><th>Effect</th></tr></thead>
      <tbody class="font-light">
        <tr><td class="font-mono">autobot cancel</td><td>control</td><td class="font-mono">"Cancel everything?"</td><td>Stops speech, ends the session, closes every request still in flight and throws away a pending Gemini answer.</td></tr>
        <tr><td class="font-mono">autobot stop talking</td><td>control</td><td class="font-mono">"Stop talking?"</td><td>Silences autobot at once and drops whatever was queued. The session keeps listening.</td></tr>
        <tr><td class="font-mono">autobot check progress</td><td>side task</td><td class="font-mono">"Check progress?"</td><td>Says which agent is running, what stage it's at and what it's waiting on. Doesn't touch the session.</td></tr>
        <tr><td class="font-mono">autobot repeat that</td><td>side task</td><td class="font-mono">"Repeat that?"</td><td>Says the last spoken summary again.</td></tr>
        <tr><td class="font-mono">autobot server status</td><td>side task</td><td class="font-mono">"Check the server?"</td><td>Says the state of the GPU inference server.</td></tr>
      </tbody>
    </table>
  </div>
  <p class="mt-4 text-sm text-gray-600 max-w-3xl">Every reflex confirms by default, and all confirmations share one process and one timing: a five-second window, answered with any word from a configured yes list or no list. A <i>side task</i> reads the session but never changes it, so turning one into a silent one-shot is a single setting (<span class="font-mono">confirm = false</span>). A new kind of action means writing new code, not just editing configuration.</p>

  <!-- Timing lab -->
  <h3 class="disp text-sm mt-14">Why it has to be "back to back": a timing lab</h3>
  <p class="mt-3 max-w-3xl text-gray-700 leading-relaxed">
    The behaviour I noticed was that the command has to follow the wake word almost immediately. That turns out to be deliberate. A voice-activity detector (Silero VAD) cuts the audio into <b>stretches</b> of speech, and it ends a stretch after about half a second of quiet. A reflex only matches when <b>a whole stretch</b> is exactly "autobot" plus the phrase, with nothing before or after it. Pause, and the wake word becomes a stretch on its own: autobot answers "Yes?" and stops listening to the session while it speaks. The word that follows is then ordinary speech in a session, not a reflex. Move the slider to see this.
  </p>
  <div class="panel p-6 mt-6">
    <div class="flex flex-wrap items-center gap-6">
      <label class="text-sm">Gap between words: <b id="gapv" class="font-mono">0.2 s</b></label>
      <input id="gap" type="range" min="0" max="7" step="0.1" value="0.2" class="w-64">
      <div class="flex gap-2 text-sm">
        <span class="text-gray-500">Second word:</span>
        <button class="tab chip active" data-w="cancel">cancel</button>
        <button class="tab chip" data-w="weather">weather</button>
      </div>
    </div>
    <div class="relative mt-8 h-28 hull rounded-sm overflow-hidden" id="tl">
      <!-- built by JS -->
    </div>
    <div class="flex justify-between font-mono text-[10px] text-gray-400 mt-1"><span>0 s</span><span>2 s</span><span>4 s</span><span>6 s</span><span>8 s</span></div>
    <div id="gapresult" class="mt-5 text-sm leading-relaxed"></div>
    <p class="mt-3 text-[11px] text-gray-400">The timings are illustrative. The real values are the VAD's end-of-speech hangover (about 0.5 s), the length of the "Yes?" plus a short tail during which autobot ignores the session, and the configurable idle window (5 s).</p>
  </div>

  <div class="mt-10 grid md:grid-cols-3 gap-4 text-sm">
    <div class="hull p-5"><div class="eyebrow">Can't be triggered by chatter</div><p class="mt-2 text-gray-700">"Hey autobot cancel" and "tell autobot to cancel it" are <i>not</i> reflexes. Only the bare, whole utterance counts.</p></div>
    <div class="hull p-5"><div class="eyebrow">Can't trigger itself</div><p class="mt-2 text-gray-700">An echo canceller removes autobot's own voice from the microphone, and before any text is spoken, the wake word is removed wherever it sits directly before a reflex phrase.</p></div>
    <div class="hull p-5"><div class="eyebrow">Fast enough to be a brake</div><p class="mt-2 text-gray-700">Recognised within 0.9 s and silent within 1.0 s, measured from the end of speech. A stop must be no slower than an answer.</p></div>
  </div>
</section>

<!-- ======= 03 Mother ======= -->
<section id="tier2" class="py-16 border-b border-rule">
  <div class="eyebrow">03 · <span class="text-t2">Tier 2</span> · engine built, persona designed</div>
  <h2 class="disp text-xl mt-2">Mother: the local model in the middle</h2>

  <div class="mt-6 grid md:grid-cols-[1fr_1.05fr] gap-8 items-start">
    <div class="text-gray-700 leading-relaxed space-y-4">
      <p>When nothing in Tier 1 matches, the request falls through to Tier 2. The code calls this the <b>core agent</b>. It is a local language model on a GPU inference server: an RTX 2080 Ti in a Windows PC, running in WSL, with Ollama behind a small HTTP API on the house LAN. The model currently configured is an 8B instruct model at about 4 bits, chosen to share the card's 11 GB with a large Whisper model.</p>
      <p>The persona is new. Tier 2 will be called <b>Mother</b> (a nod to the ship's computer in <i>Alien</i>), and she'll answer in a <b>female voice</b>, so you can hear the moment you've moved past the reflexes and are talking to a model. The voice isn't chosen yet. For now every tier still speaks as Joe, and the core agent's prompt still introduces itself as autobot.</p>
      <p>Her job, as designed, has three parts:</p>
      <ul class="list-none space-y-2 text-sm">
        <li class="flex gap-3"><span class="text-t2 font-mono">01</span><span>Hold the conversation. Within a session she remembers earlier turns. The NUC keeps the conversation and sends all of it with each request, so the server stays stateless.</span></li>
        <li class="flex gap-3"><span class="text-t2 font-mono">02</span><span>Operate as many tools herself as an 8B model realistically can. Tools are declared on the NUC and sent as schemas. The NUC runs the calls, with a cap of three rounds per turn.</span></li>
        <li class="flex gap-3"><span class="text-t2 font-mono">03</span><span>Know the fleet. Her prompt carries a closed list of the Tier 3 agents she can hand work to, and the NUC carries out the hand-off.</span></li>
      </ul>
    </div>
    <div class="crt p-6 text-[13px] leading-6">
      <div class="dim">INTERFACE 2037 · MOTHER · TIER 2</div>
      <div class="dim"─────</div>
      <div>&gt; HOST ........ GPU PC / LAN :8300</div>
      <div>&gt; RUNTIME ..... OLLAMA (LOOPBACK)</div>
      <div>&gt; MODEL ....... 8B INSTRUCT · Q4</div>
      <div>&gt; CONTEXT ..... 8192 TOKENS</div>
      <div>&gt; STATE ....... NONE KEPT ON SERVER</div>
      <div>&gt; TOOL ROUNDS . 3 PER TURN</div>
      <div>&gt; FALLBACK .... GEMINI → "THE SERVER IS AWAY"</div>
      <div class="dim"─────</div>
      <div>READY FOR INQUIRY <span class="blink">█</span></div>
    </div>
  </div>

  <div class="mt-10 panel p-6 border-l-4 border-l-ink">
    <div class="eyebrow">A note on vocabulary</div>
    <p class="mt-2 text-sm text-gray-700 leading-relaxed">The router inside autobot <i>also</i> has three "tiers", and they are not the same thing as the three tiers in this article. Before a request reaches Mother, the rules layer tries: (1) the keyword routes, (2) a semantic match with a small embedding model on the NUC's CPU, and (3) the GPU server's model constrained to a closed list of agents. That model can't name an agent that isn't on the list, and the rules layer admits an answer only if the agent exists, the mode and parameters are valid and the confidence clears a threshold. Only when nothing is admitted does Mother take the request. The router's three tiers all sit at the seam between Tier 1 and Tier 2.</p>
  </div>

  <div class="mt-6 grid sm:grid-cols-2 gap-4 text-sm">
    <div class="hull p-5"><div class="eyebrow">When the GPU PC is off</div><p class="mt-2 text-gray-700">The NUC never depends on it. Speech-to-text falls back to <span class="font-mono">tiny.en</span>, routing keeps its first two tiers, and Mother's definition falls back to Gemini, then to the spoken line "the server is away". Tier 1 doesn't notice.</p></div>
    <div class="hull p-5"><div class="eyebrow">Speech to the GPU</div><p class="mt-2 text-gray-700">Sending a session's speech to the GPU's larger Whisper model is built but switched <b>off</b>, pending a change to the project's constraint that speech is processed locally. The wake word and the reflexes are never sent anywhere.</p></div>
  </div>
</section>

<!-- ======= 04 Fleet ======= -->
<section id="tier3" class="py-16 border-b border-rule">
  <div class="eyebrow">04 · <span class="text-t3">Tier 3</span> · partly built</div>
  <h2 class="disp text-xl mt-2">The fleet: cloud utilities that return data</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">
    Tier 3 is everything that runs in Google Cloud. autobot calls it only as its own service account, never with my login, and every billed API has a quota cap. The agents planned for Tier 3 are <b>utilities</b>: they take a task, do it and return data. Mother passes the result back to you, so <b>Tier 3 has no voice of its own</b>. If a Tier 3 agent ever becomes a conversation you talk to directly, it will get its own persona. That isn't in scope yet.
  </p>
  <div class="mt-8 grid md:grid-cols-2 lg:grid-cols-4 gap-4">
    <div class="panel p-5"><span class="pill bg-t3 text-white">built</span><div class="disp text-xs mt-3">Gemini</div><p class="text-sm text-gray-600 mt-2">Vertex AI, a Flash-Lite model. The <span class="font-mono">question</span> agent asks it for a two-part answer: a short spoken summary and on-screen detail.</p></div>
    <div class="panel p-5"><span class="pill bg-t3 text-white">built</span><div class="disp text-xs mt-3">Weather API</div><p class="text-sm text-gray-600 mt-2">Current conditions and forecast for a zip code. The key sits in Secret Manager. Capped at 100 calls a day and 10 a minute on every endpoint.</p></div>
    <div class="panel p-5"><span class="pill border border-t3 text-t3">planned</span><div class="disp text-xs mt-3">Maps</div><p class="text-sm text-gray-600 mt-2">Place and distance lookups through Google Maps Platform, as a utility Mother can call.</p></div>
    <div class="panel p-5"><span class="pill border border-t3 text-t3">planned</span><div class="disp text-xs mt-3">ADK agents</div><p class="text-sm text-gray-600 mt-2">Persistent Gemini agents built with ADK, possibly on different models, for tasks that last such as lists. The list agent is the first example.</p></div>
  </div>
  <p class="mt-6 text-sm text-gray-600 max-w-3xl">One detail of today's build: <span class="font-mono">weather</span> and <span class="font-mono">question</span> are reached by a <b>Tier 1 keyword</b> that calls a Tier 3 utility directly, with no local model in between. In this design that's a valid shortcut. A known, frequent request doesn't need Mother to route it.</p>
</section>

<!-- ======= 05 Simulator ======= -->
<section id="sim" class="py-16 border-b border-rule">
  <div class="eyebrow">05 · interactive</div>
  <h2 class="disp text-xl mt-2">Try it: follow an utterance down the stack</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">Type a sentence or pick one below, and the trace shows which tier handles it and in whose voice. This is a teaching model of the real decision order, not autobot itself. Steps marked <i>designed</i> describe what is planned rather than what runs today.</p>

  <div class="mt-6 flex flex-wrap gap-2" id="presets"></div>
  <form id="simform" class="mt-4 flex gap-2">
    <input id="simin" class="flex-1 border border-rule px-4 py-3 font-mono text-sm focus:outline-none focus:border-ink" placeholder="autobot add oat milk to the grocery list" autocomplete="off">
    <button class="bg-ink text-white px-5 disp text-xs">Say it</button>
  </form>
  <div id="simout" class="mt-6 space-y-3 min-h-[8rem]"></div>
</section>

<!-- ======= 06 State ======= -->
<section id="state" class="py-16 border-b border-rule">
  <div class="eyebrow">06 · designed, not built</div>
  <h2 class="disp text-xl mt-2">Where state lives: Mother passes pointers, not payloads</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">
    Some agents need state that outlasts a session. The list agent is the example: its list would be a JSON document. The design rule is that <b>Mother manages the state but doesn't hold it</b>. Her registry holds the control-plane metadata: which agent handles which kind of request, and which pre-configured storage resource belongs to that agent. When she hands off, she passes the task, the minimum context and a <b>pointer</b> to the storage. The Tier 3 agent reads and writes the data there, and only a short result comes back. The data itself lives somewhere more durable than any session.
  </p>

  <div class="panel p-6 mt-8">
    <div class="grid grid-cols-5 gap-2 sm:gap-4 items-stretch text-center text-xs sm:text-sm">
      <div class="node hull p-3 text-ink" data-n="0"><div class="eyebrow">You</div><div class="mt-2 font-mono text-[11px]">voice</div></div>
      <div class="node hull p-3 text-t1" data-n="1"><div class="eyebrow">Tier 1</div><div class="mt-2 font-mono text-[11px] text-ink">no match</div></div>
      <div class="node hull p-3 text-t2" data-n="2"><div class="eyebrow">Mother</div><div class="mt-2 font-mono text-[11px] text-ink">registry</div></div>
      <div class="node hull p-3 text-t3" data-n="3"><div class="eyebrow">List agent</div><div class="mt-2 font-mono text-[11px] text-ink">ADK · Gemini</div></div>
      <div class="node hull p-3 text-ink" data-n="4"><div class="eyebrow">Store</div><div class="mt-2 font-mono text-[11px]">lists/grocery.json</div></div>
    </div>
    <div class="grid grid-cols-5 gap-2 sm:gap-4 mt-2 font-mono text-[10px] text-center text-gray-500">
      <div class="arrow" data-a="0">→ utterance</div><div class="arrow" data-a="1">→ falls through</div><div class="arrow" data-a="2">→ task + context + pointer</div><div class="arrow" data-a="3">↔ read / write</div><div></div>
    </div>
    <div id="hcap" class="mt-6 min-h-[4.5rem] text-sm leading-relaxed text-gray-800"></div>
    <div class="mt-4 flex gap-2">
      <button id="hprev" class="chip">◀ back</button>
      <button id="hnext" class="chip bg-ink text-white border-ink">step ▶</button>
      <span id="hcount" class="font-mono text-xs text-gray-500 self-center ml-2"></span>
    </div>
  </div>

  <div class="mt-6 grid md:grid-cols-2 gap-4 text-sm">
    <div class="hull p-5">
      <div class="eyebrow">What Mother sends (illustrative)</div>
<pre class="mt-3 font-mono text-[12px] leading-5 text-gray-800 whitespace-pre-wrap">{
  "agent": "lists",
  "task": "add 'oat milk' to grocery",
  "context": { "speaker": "owner" },
  "store": "gs://&lt;bucket&gt;/lists/grocery.json"
}</pre>
    </div>
    <div class="hull p-5">
      <div class="eyebrow">Why pointers</div>
      <ul class="mt-3 space-y-2 text-gray-700">
        <li>· The middle tier stays small, and a restart or a fallback loses nothing.</li>
        <li>· Every agent can find its own data again without Mother's memory.</li>
        <li>· Moving a store, or giving one to a new agent, is a configuration change.</li>
        <li>· It follows the GPU server's existing rule: <i>stateless, each request carries what it needs.</i></li>
      </ul>
    </div>
  </div>
  <p class="mt-6 text-sm text-gray-600 max-w-3xl"><b>One tension to settle first.</b> autobot's founding decision is that agent memory is <i>persisted locally</i>, and the project's rules forbid moving agent state off the machine. A Cloud Storage bucket as the list's home would need a new decision that changes this. The pointer pattern works with either: the pointer can name a local file just as well as a <span class="font-mono">gs://</span> object.</p>
</section>

<!-- ======= 07 Personas ======= -->
<section id="personas" class="py-16 border-b border-rule">
  <div class="eyebrow">07</div>
  <h2 class="disp text-xl mt-2">Why each tier gets a personality</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">Most assistants hide their layers behind a single voice. autobot does the opposite: the voice tells you which tier you're talking to, and so what that tier can do and how it can fail. People already understand that a receptionist, a manager and a specialist behave differently. Giving each tier its own voice puts that understanding to work.</p>
  <div class="mt-8 grid md:grid-cols-3 gap-5">
    <div class="panel p-6 border-t-4 border-t-t1">
      <div class="disp text-sm">Joe</div>
      <div class="eyebrow mt-1">Tier 1 · piper en_US-joe-medium</div>
      <p class="text-sm text-gray-700 mt-4">Short, literal and predictable. He confirms and acts. If Joe is talking, no model has been involved, and "autobot cancel" will work.</p>
      <div class="mt-4 font-mono text-xs text-gray-500">"Cancel everything?"</div>
    </div>
    <div class="panel p-6 border-t-4 border-t-t2">
      <div class="disp text-sm">Mother</div>
      <div class="eyebrow mt-1">Tier 2 · female voice, to be chosen</div>
      <p class="text-sm text-gray-700 mt-4">Conversational and tool-using, and she knows the fleet. When her voice comes in, you're talking to a model: expect judgement, and expect it to be wrong sometimes.</p>
      <div class="mt-4 font-mono text-xs text-gray-500">"Added. Seven things on the list."</div>
    </div>
    <div class="panel p-6 border-t-4 border-t-t3">
      <div class="disp text-sm">(silent)</div>
      <div class="eyebrow mt-1">Tier 3 · speaks through Mother</div>
      <p class="text-sm text-gray-700 mt-4">Utilities have no voice. If a Tier 3 agent ever opens a direct, multi-turn session, it will get a persona of its own, so you can hear that hand-off too.</p>
      <div class="mt-4 font-mono text-xs text-gray-500">— data only —</div>
    </div>
  </div>
</section>

<!-- ======= 08 Pattern ======= -->
<section id="pattern" class="py-16 border-b border-rule">
  <div class="eyebrow">08 · for discussion</div>
  <h2 class="disp text-xl mt-2">Is this already a pattern? Should it be?</h2>
  <p class="mt-4 max-w-3xl text-gray-700 leading-relaxed">Taken one at a time, the pieces are well known. Combining them seems less common, and the combination is what has held up in daily use: a procedural layer that doesn't depend on any model, wrapped around a local model that manages more capable remote ones.</p>

  <div class="overflow-x-auto mt-6">
    <table class="spec w-full text-sm">
      <thead><tr><th>Prior art</th><th>What it shares</th><th>What autobot adds or changes</th></tr></thead>
      <tbody class="font-light">
        <tr><td class="font-medium">Subsumption architecture (Brooks, robotics)</td><td>Low "reflex" layers can override higher behaviours.</td><td>The reflex layer is reached by voice and preempts every model, including requests already in flight.</td></tr>
        <tr><td class="font-medium">Dialogflow CX flows with generative fallback</td><td>Deterministic intents first, generative handling when nothing matches.</td><td>The fallback is itself an orchestrator that delegates further, and the layers are made audible.</td></tr>
        <tr><td class="font-medium">LLM cascades and model routing</td><td>Cheap model first, expensive model when needed.</td><td>The cheapest tier uses no model at all, and the middle model routes from a closed, validated list.</td></tr>
        <tr><td class="font-medium">Orchestrator–workers, ADK sub-agents</td><td>One agent delegates to specialised agents.</td><td>The orchestrator is local and stateless, and it hands over storage pointers rather than data.</td></tr>
        <tr><td class="font-medium">Smart-speaker on-device intents</td><td>A local wake word, local "stop".</td><td>The local layer is configurable, confirms before acting, and includes its own monitoring commands ("check progress").</td></tr>
        <tr><td class="font-medium">Dual-process ("System 1 / System 2")</td><td>Fast reflex, slow deliberation.</td><td>A third, external tier, with a different identity for each tier.</td></tr>
      </tbody>
    </table>
  </div>

  <div class="mt-10 grid md:grid-cols-[1fr_1fr] gap-6">
    <div class="panel p-6">
      <div class="eyebrow">A working name</div>
      <div class="disp text-base mt-3">Persona-Layered Cascade</div>
      <p class="text-sm text-gray-700 mt-3 leading-relaxed">Its defining properties, as I'd currently put them:</p>
      <ol class="mt-3 text-sm text-gray-700 space-y-2 list-decimal list-inside">
        <li><b>A floor that uses no model.</b> Control commands match exactly and confirm before acting. They work with every model offline, and they can cancel anything above them.</li>
        <li><b>A local steward.</b> A small model owns the conversation and the routing, chooses only from a closed list, and keeps no state of its own.</li>
        <li><b>Remote specialists.</b> Capable, billed and capped. They get a task, context and a storage pointer, and they return data.</li>
        <li><b>Audible layers.</b> Each tier has a persona, so you always know which tier is answering.</li>
      </ol>
    </div>
    <div class="panel p-6">
      <div class="eyebrow">Mapping it to a customer's stack</div>
      <ul class="mt-4 text-sm text-gray-700 space-y-3">
        <li><span class="pill bg-t1 text-white mr-2">T1</span>On-device or edge: keyword and grammar matching, local STT, a kill switch. It never waits on the network.</li>
        <li><span class="pill bg-t2 text-white mr-2">T2</span>A small model near the user: Gemma on a local GPU, or a Flash-Lite-class model, constrained to a schema built from an agent registry.</li>
        <li><span class="pill bg-t3 text-white mr-2">T3</span>ADK agents on Vertex AI, plus Google APIs (Maps, Weather), with state in Cloud Storage or Firestore, addressed by URI and capped by quota.</li>
      </ul>
      <p class="text-sm text-gray-600 mt-4">This structure isn't specific to a home assistant. It suits any voice or chat product that needs a dependable "stop" and predictable cost while still offering a model's flexibility: field-service headsets, kiosks, in-car assistants, contact-centre agents.</p>
    </div>
  </div>
</section>

<!-- ======= 09 Status ======= -->
<section id="status" class="py-16 border-b border-rule">
  <div class="eyebrow">09</div>
  <h2 class="disp text-xl mt-2">What runs today, and what is design</h2>
  <div class="overflow-x-auto mt-6">
    <table class="spec w-full text-sm">
      <thead><tr><th>Piece</th><th>Tier</th><th>Status</th></tr></thead>
      <tbody class="font-light" id="statusrows"></tbody>
    </table>
  </div>
  <p class="mt-6 text-sm text-gray-600 max-w-3xl">Everything audio-related runs on the NUC. Wake-word detection and the reflexes never leave it, and recordings of my voice never leave the house. The terminal interface on the NUC <i>is</i> the application: a full-screen, bulletin-board-style screen with a "face" whose detail panel shows the agent tree as a map, the reflexes and each reflex as it is heard, with its measured time.</p>
</section>

<!-- ======= Open Questions ======= -->
<section id="open" class="py-16">
  <div class="eyebrow">Open questions</div>
  <h2 class="disp text-xl mt-2">Open Questions</h2>
  <ul class="mt-6 space-y-4 max-w-3xl text-gray-700 leading-relaxed">
    <li class="flex gap-4"><span class="font-mono text-t1">Q1</span><span><b>Where does durable agent state live?</b> The design puts the list agent's JSON in a Cloud Storage bucket. The project's founding decision keeps agent memory on the local machine. Which wins, and is the answer the same for every agent? Either way it needs a new decision record.</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q2</span><span><b>Which voice is Mother, and does she keep it when she falls back?</b> When the GPU PC is away, Mother's requests go to Gemini. Does that answer still come in Mother's voice, or should a different voice signal the change?</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q3</span><span><b>Which Tier 1 actions become silent one-shots?</b> Every reflex confirms today. Side tasks could drop the confirmation with one setting, but it isn't yet clear which ones, or which new background one-shots, are worth adding.</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q4</span><span><b>How many tools can an 8B model really operate?</b> The model on the GPU server is still being chosen by measuring route accuracy, JSON validity and latency. Where the line between "Mother does it" and "Mother hands it off" falls depends on that result.</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q5</span><span><b>What does Mother pass besides the pointer?</b> How much conversational context goes with a hand-off, and who decides what each Tier 3 agent is allowed to see?</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q6</span><span><b>Is there already a name for this?</b> "Persona-Layered Cascade" is a working title. If you've seen this combination named, especially audible layers plus a control floor that uses no model, I'd like to hear about it.</span></li>
    <li class="flex gap-4"><span class="font-mono text-t1">Q7</span><span><b>When does session speech go to the GPU?</b> Sending session speech to the GPU's larger Whisper model is built but off, until the constraint on local speech is amended to cover machines inside the house.</span></li>
  </ul>
  <div class="mt-16 flex items-center justify-between border-t border-rule pt-6">
    <span class="eyebrow">autobot · field notes · no. 001</span>
    <span class="flex gap-2" aria-hidden="true"><span class="w-3 h-3 bg-t1"></span><span class="w-3 h-3 bg-t2"></span><span class="w-3 h-3 bg-ink"></span></span>
  </div>
</section>
</main>

<script>
(function () {
  /* ---------- Tier detail ---------- */
  var TIERS = {
    1: { name: 'Tier 1 · Reflexes', color: 'text-t1', where: 'Intel NUC, always on',
      voice: 'Joe (piper, en_US-joe-medium)', model: 'None. Exact phrase matching on local tiny.en transcripts.',
      does: ['Wake word plus an exact phrase: cancel, stop talking, check progress, repeat that, server status', 'Keyword commands to specific agents: time, weather, camera, echo…', 'Confirms in a shared 5-second window with yes and no word lists', 'Keeps listening while autobot speaks (barge-in)'],
      fails: 'It is the floor. It works with no GPU server and no network.' },
    2: { name: 'Tier 2 · Mother', color: 'text-t2', where: 'GPU PC on the house LAN (WSL + Ollama)',
      voice: 'Female voice, to be chosen (today: Joe)', model: 'Local 8B instruct model, ~4-bit, 8k context',
      does: ['Takes any request Tier 1 does not match', 'Multi-turn within a session. The NUC keeps the conversation', 'Calls tools declared on the NUC (≤3 rounds per turn)', 'Knows the Tier 3 fleet and hands work to it'],
      fails: 'Falls back to Gemini, then to the spoken line "the server is away".' },
    3: { name: 'Tier 3 · The fleet', color: 'text-t3', where: 'Google Cloud, as autobot\u2019s own service account',
      voice: 'None. Results are spoken by Mother', model: 'Gemini on Vertex AI, ADK agents, Google APIs',
      does: ['Gemini question answering (built)', 'Weather API, capped per endpoint (built)', 'Maps lookups (planned)', 'Persistent ADK agents such as lists (planned)'],
      fails: 'Billed and capped by quota. A cancel abandons the answer, which is never spoken.' }
  };
  var detail = document.getElementById('tierdetail');
  function showTier(t) {
    var d = TIERS[t];
    document.querySelectorAll('.tierbtn').forEach(function (b) {
      b.classList.toggle('bg-hull', b.getAttribute('data-t') === String(t));
    });
    detail.innerHTML =
      '<div class="eyebrow ' + d.color + '">' + d.name + '</div>' +
      '<dl class="mt-4 text-sm space-y-3">' +
      '<div><dt class="eyebrow">Runs on</dt><dd class="mt-1">' + d.where + '</dd></div>' +
      '<div><dt class="eyebrow">Voice</dt><dd class="mt-1">' + d.voice + '</dd></div>' +
      '<div><dt class="eyebrow">Intelligence</dt><dd class="mt-1">' + d.model + '</dd></div>' +
      '<div><dt class="eyebrow">Does</dt><dd class="mt-1"><ul class="space-y-1">' +
      d.does.map(function (x) { return '<li>· ' + x + '</li>'; }).join('') + '</ul></dd></div>' +
      '<div><dt class="eyebrow">When it fails</dt><dd class="mt-1">' + d.fails + '</dd></div></dl>';
  }
  document.querySelectorAll('.tierbtn').forEach(function (b) {
    b.addEventListener('click', function () { showTier(b.getAttribute('data-t')); });
  });
  showTier(1);

  /* ---------- Timing lab ---------- */
  var gap = document.getElementById('gap'), gapv = document.getElementById('gapv');
  var tl = document.getElementById('tl'), res = document.getElementById('gapresult');
  var word2 = 'cancel';
  var SPAN = 8, W1 = 0.6, W2 = 0.55, HANG = 0.48, PROC = 0.3, ACK = 0.8, TAIL = 0.3, IDLE = 5;
  function pct(t) { return (Math.min(t, SPAN) / SPAN * 100) + '%'; }
  function block(start, len, cls, label, top, h) {
    return '<div class="absolute ' + cls + ' text-[10px] font-mono flex items-center justify-center overflow-hidden" style="left:' + pct(start) +
      ';width:' + (Math.min(len, SPAN - start) / SPAN * 100) + '%;top:' + top + 'px;height:' + h + 'px">' + label + '</div>';
  }
  function renderGap() {
    var g = parseFloat(gap.value);
    gapv.textContent = g.toFixed(1) + ' s';
    var s2 = W1 + g, html = '';
    var one = g < HANG;
    var ackStart = W1 + HANG + PROC, ackEnd = ackStart + ACK, deaf = ackEnd + TAIL;
    var windowEnd = W1 + IDLE;
    // idle window
    if (!one) html += block(W1, IDLE, 'border border-dashed border-gray-400 text-gray-400', 'idle window ≈5 s', 76, 22);
    // words
    html += block(0, W1, 'bg-ink text-white', 'autobot', 10, 26);
    html += block(s2, W2, word2 === 'cancel' ? 'bg-t1 text-white' : 'bg-t3 text-white', word2, 10, 26);
    // stretches
    if (one) {
      html += block(0, s2 + W2 + HANG, 'border-2 border-ink text-ink', 'one stretch', 44, 22);
    } else {
      html += block(0, W1 + HANG, 'border-2 border-ink text-ink', 'stretch 1', 44, 22);
      if (s2 < SPAN) html += block(s2, W2 + HANG, 'border-2 border-ink text-ink', 'stretch 2', 44, 22);
      html += block(ackStart, ACK, 'bg-t1/20 text-t1', '"Yes?"', 76, 22);
      html += block(ackStart, deaf - ackStart, 'bg-t1/10', '', 0, 112);
    }
    tl.innerHTML = html;

    var msg;
    if (one) {
      msg = word2 === 'cancel'
        ? '<b class="text-t1">ONE STRETCH → REFLEX.</b> The transcript reads exactly "autobot cancel". Joe asks "Cancel everything?", and a yes within five seconds stops everything.'
        : '<b class="text-t1">ONE STRETCH → COMMAND.</b> "autobot weather" is routed at once to the weather agent. This is the quickest and most reliable way to give a command.';
    } else if (s2 < deaf) {
      msg = '<b class="text-t1">OVER THE "YES?"</b> The wake word made a stretch of its own, so autobot answered and is ignoring the session while it speaks. "' + word2 + '" said now may be lost' +
        (word2 === 'cancel' ? ', and it can\u2019t be a reflex anyway: a reflex is the whole "autobot cancel" in one stretch.' : '. Try again after the "Yes?".');
    } else if (s2 <= windowEnd) {
      msg = word2 === 'cancel'
        ? '<b>IN THE WINDOW → NOT A REFLEX.</b> "cancel" said alone is the spoken action keyword, which goes back one level. It is not the reflex that ends everything. The reflex needs the wake word in the same breath.'
        : '<b class="text-t3">IN THE WINDOW → COMMAND.</b> The session is still listening, so "weather" routes to the weather agent.';
    } else {
      msg = '<b class="text-gray-500">WINDOW CLOSED.</b> The session ended after the idle window. "' + word2 + '" is just talk, and nothing happens.';
    }
    res.innerHTML = msg;
  }
  gap.addEventListener('input', renderGap);
  document.querySelectorAll('[data-w]').forEach(function (b) {
    b.addEventListener('click', function () {
      word2 = b.getAttribute('data-w');
      document.querySelectorAll('[data-w]').forEach(function (x) { x.classList.toggle('active', x === b); });
      renderGap();
    });
  });
  renderGap();

  /* ---------- Simulator ---------- */
  var REFLEX = {
    'cancel': ['Cancel everything?', 'Speech stops, the session ends, requests in flight are closed. "Cancelled." appears on screen and is not spoken.'],
    'check progress': ['Check progress?', 'Joe says which agent is running and at what stage, or "Nothing is running."'],
    'stop talking': ['Stop talking?', 'autobot goes silent and drops what was queued. The session keeps listening.'],
    'repeat that': ['Repeat that?', 'Joe repeats the last spoken summary.'],
    'server status': ['Check the server?', 'Joe reports the GPU server as up, degraded or down.']
  };
  var ROUTES = [['question', 'question'], ['weather', 'weather'], ['forecast', 'weather'], ['time', 'time'], ['camera', 'camera'], ['cameras', 'camera'], ['introduce', 'introduce'], ['echo', 'echo']];
  var AGENT = {
    time: [1, 'Reads the NUC\u2019s clock and Joe says the time. No model, no network.'],
    echo: [1, 'Records five seconds of your voice and plays it back.'],
    introduce: [1, 'Reads a fixed introduction script aloud.'],
    camera: [1, 'This agent asks first ("Are you sure you want to start this?"), then starts the camera app\u2019s local commands on the NUC.'],
    weather: [3, 'A keyword shortcut to a Tier 3 utility: Google\u2019s Weather API, called as the service account, with the key in Secret Manager. No language model is involved.'],
    question: [3, 'A keyword shortcut straight to Gemini on Vertex AI, which returns a spoken summary and on-screen detail.']
  };
  var PRESETS = ['autobot cancel', 'hey autobot cancel', 'autobot what time is it', 'autobot weather', 'autobot add oat milk to the grocery list', 'autobot how far is the nearest hardware store', 'autobot tell me a joke about robots', 'cancel the order'];
  var pre = document.getElementById('presets');
  PRESETS.forEach(function (p) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'chip'; b.textContent = p;
    b.addEventListener('click', function () { document.getElementById('simin').value = p; run(p); });
    pre.appendChild(b);
  });
  function norm(s) { return s.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim().replace(/^auto bot\b/, 'autobot'); }
  function hasWord(text, w) { return (' ' + text + ' ').indexOf(' ' + w + ' ') !== -1; }
  var TC = { 0: ['bg-gray-200 text-ink', '—'], 1: ['bg-t1 text-white', 'T1'], 2: ['bg-t2 text-white', 'T2'], 3: ['bg-t3 text-white', 'T3'] };
  function trace(raw) {
    var t = norm(raw), s = [];
    if (!t) return [[0, 'Nothing was said.', '']];
    var woke = t.indexOf('autobot') !== -1;
    if (!woke) {
      s.push([1, 'No wake word in what was heard.', 'The listener scores the speech and stays asleep. Nothing reacts, and nothing is sent anywhere.']);
      return s;
    }
    if (t.indexOf('autobot') === 0) {
      var rest = t.slice(7).trim();
      if (REFLEX[rest]) {
        s.push([1, 'Reflex: the whole utterance is "autobot ' + rest + '".', 'Checked before every other rule. Recognised on the NUC within 0.9 s.']);
        s.push([1, 'Joe: "' + REFLEX[rest][0] + '"', 'Answer yes or no within the shared 5-second window.', 'JOE']);
        s.push([1, 'On yes: ' + REFLEX[rest][1], 'On no, or silence, the session carries on where it was.']);
        return s;
      }
      if (!rest) {
        s.push([1, 'Wake word alone. Joe: "Yes?"', 'The session listens for a command for about five seconds.', 'JOE']);
        return s;
      }
    } else {
      s.push([1, 'Wake word heard, but with words in front of it.', 'This can\u2019t be a reflex, because reflexes must be the whole utterance. It is still treated as a wake.']);
    }
    var after = t.slice(t.indexOf('autobot') + 7).trim();
    for (var i = 0; i < ROUTES.length; i++) {
      if (hasWord(after, ROUTES[i][0])) {
        var a = AGENT[ROUTES[i][1]];
        s.push([1, 'Command "' + ROUTES[i][0] + '" → agent ' + ROUTES[i][1] + '.', 'Keyword routes are tried in order, and the first match wins.']);
        s.push([a[0], a[1], a[0] === 3 ? 'Built today. Joe speaks the result.' : 'Built today.', 'JOE']);
        return s;
      }
    }
    s.push([1, 'No reflex and no command matched.', 'Before Mother, the router also tries a semantic match on the NUC and the GPU model constrained to the agent list. Here, none of them is admitted.']);
    if (/\b(list|lists|grocery|groceries|shopping|todo|to do)\b/.test(after)) {
      s.push([2, 'Mother takes it and recognises list work.', 'Her registry maps lists to the list agent and that agent\u2019s pre-configured store. (Designed.)', 'MOTHER']);
      s.push([3, 'Hand-off to the list agent with the task, the context and a pointer to lists/grocery.json.', 'The agent reads and writes the JSON at that pointer and returns a short result. (Designed.)']);
      s.push([2, 'Mother: "Added. Seven things on the grocery list."', 'Tier 3 has no voice. Mother speaks the result.', 'MOTHER']);
    } else if (/\b(far|nearest|near|directions|drive|map|maps|closest|route to)\b/.test(after)) {
      s.push([2, 'Mother takes it: she needs places and distances.', 'Maps is on her list of utilities. (Designed.)', 'MOTHER']);
      s.push([3, 'Maps lookup returns data: names, distances, opening hours.', 'Billed and capped by quota. (Planned.)']);
      s.push([2, 'Mother summarises the answer in a sentence or two.', 'The on-screen detail panel can show more.', 'MOTHER']);
    } else {
      s.push([2, 'Mother answers it herself on the local model.', 'Multi-turn: she remembers this session\u2019s earlier turns. (The engine runs today as the core agent, and the voice and name are designed.)', 'MOTHER']);
      s.push([2, 'If the GPU PC is off: fall back to Gemini, then to "the server is away".', 'Tier 1 is unaffected either way.']);
    }
    return s;
  }
  var out = document.getElementById('simout'), timers = [];
  function run(raw) {
    timers.forEach(clearTimeout); timers = []; out.innerHTML = '';
    var head = document.createElement('div');
    head.className = 'font-mono text-sm text-gray-500 step-in';
    head.textContent = '\u201C' + raw + '\u201D';
    out.appendChild(head);
    trace(raw).forEach(function (st, i) {
      timers.push(setTimeout(function () {
        var c = TC[st[0]], d = document.createElement('div');
        d.className = 'step-in panel p-4 flex gap-4 items-start';
        d.innerHTML = '<span class="pill ' + c[0] + ' shrink-0">' + c[1] + '</span>' +
          '<div class="flex-1"><div class="text-sm font-medium">' + st[1] + '</div>' +
          (st[2] ? '<div class="text-xs text-gray-500 mt-1">' + st[2] + '</div>' : '') + '</div>' +
          (st[3] ? '<span class="eyebrow shrink-0 ' + (st[3] === 'MOTHER' ? 'text-t2' : 'text-t1') + '">' + st[3] + '</span>' : '');
        out.appendChild(d);
      }, 380 * (i + 1)));
    });
  }
  document.getElementById('simform').addEventListener('submit', function (e) {
    e.preventDefault();
    var v = document.getElementById('simin').value || document.getElementById('simin').placeholder;
    run(v);
  });
  run('autobot add oat milk to the grocery list');

  /* ---------- Hand-off stepper ---------- */
  var H = [
    [[0], [0], '<b>You:</b> "autobot, add oat milk to the grocery list."'],
    [[1], [1], '<b class="text-t1">Tier 1</b> checks the reflexes, then the commands. Neither matches, so the request falls through. Joe stays quiet.'],
    [[2], [], '<b class="text-t2">Mother</b> looks in her registry: list requests go to the <i>list agent</i>, whose store is a pre-configured resource. She holds the metadata, not the list.'],
    [[2, 3], [2], 'She calls the list agent with <b>the task, the minimum context, and a pointer</b> to the store. She does not send the list itself.'],
    [[3, 4], [3], 'The <b class="text-t3">list agent</b> reads the JSON at the pointer, adds the item, writes it back and returns a short result.'],
    [[2, 0], [], '<b class="text-t2">Mother</b> speaks: "Added. Seven things on the grocery list." The session ends. The list lives on in the store, so no session has to remember it.']
  ];
  var hi = 0, hcap = document.getElementById('hcap'), hcount = document.getElementById('hcount');
  function renderH() {
    var s = H[hi];
    document.querySelectorAll('.node').forEach(function (n) { n.classList.toggle('on', s[0].indexOf(+n.getAttribute('data-n')) !== -1); });
    document.querySelectorAll('.arrow').forEach(function (a) { a.classList.toggle('on', s[1].indexOf(+a.getAttribute('data-a')) !== -1); });
    hcap.innerHTML = s[2];
    hcount.textContent = (hi + 1) + ' / ' + H.length;
  }
  document.getElementById('hnext').addEventListener('click', function () { hi = (hi + 1) % H.length; renderH(); });
  document.getElementById('hprev').addEventListener('click', function () { hi = (hi - 1 + H.length) % H.length; renderH(); });
  renderH();

  /* ---------- Status table ---------- */
  var ST = [
    ['Wake word "autobot", local detection', 1, 'built'],
    ['Reflexes with spoken confirmation, barge-in, echo cancellation', 1, 'built'],
    ['Keyword commands → time, echo, camera, introduce', 1, 'built'],
    ['Routing cascade: keyword → on-device semantic match → GPU model on a closed list', '1→2', 'built'],
    ['Core agent on the local GPU model, with fallback to Gemini', 2, 'built'],
    ['Session speech to the GPU\u2019s large Whisper model', 2, 'built, switched off'],
    ['The name Mother and her female voice', 2, 'designed'],
    ['Mother\u2019s tools and her registry of Tier 3 agents', 2, 'in progress'],
    ['Gemini question answering, Weather API', 3, 'built'],
    ['Maps utility', 3, 'planned'],
    ['ADK list agent with a durable store reached by pointer', 3, 'designed'],
    ['A separate persona for a conversational Tier 3 session', 3, 'out of scope']
  ];
  var tb = document.getElementById('statusrows');
  ST.forEach(function (r) {
    var col = String(r[1]).charAt(0) === '1' ? (r[1] === 1 ? 'bg-t1' : 'bg-gradient-to-r from-t1 to-t2') : (r[1] === 2 ? 'bg-t2' : 'bg-t3');
    var built = r[2] === 'built';
    var tr = document.createElement('tr');
    tr.innerHTML = '<td>' + r[0] + '</td><td><span class="pill ' + col + ' text-white">T' + r[1] + '</span></td>' +
      '<td><span class="font-mono text-xs ' + (built ? 'text-ink' : 'text-gray-500') + '">' + (built ? '● ' : '○ ') + r[2] + '</span></td>';
    tb.appendChild(tr);
  });
})();
</script>
</body>
</html>
