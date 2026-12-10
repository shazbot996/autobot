// The deck's page (DK-22). It captures, plays and draws, and decides
// nothing: the session, the routing, the reflexes and the speech are the
// daemon's on the NUC, published as events, and this script holds only what
// it is drawing (DK-29). Nothing is loaded from outside the NUC, every text
// is set as text and never as markup, and no speech is recognised or made
// in the browser (DK-36): the microphone's frames go to the NUC, and the
// NUC's rendered speech comes back to be played.
//
// One WebSocket carries it all (DK-15): listener frames up as binary,
// autobot's speech down as binary, and JSON events both ways. An event this
// script does not know is ignored.

"use strict";

// --- what the page was served ----------------------------------------------

// The listener's sample rate and frame length, from `[audio]`: the daemon
// writes them into the page, and the worklet is given them.
const SAMPLE_RATE = Number(document.body.dataset.sampleRate);
const FRAME_SAMPLES = Number(document.body.dataset.frameSamples);
const SERVED = Number.isInteger(SAMPLE_RATE) && SAMPLE_RATE > 0 && Number.isInteger(FRAME_SAMPLES) && FRAME_SAMPLES > 0;

// The channel change's length in ms, which is the stylesheet's: a static
// burst, a roll and a fade (DK-25). And the shorter burst of a state change.
const CHANGE_MS = 640;
const FLICK_MS = 140;
// How far ahead of the clock the first chunk of a line is scheduled, in s.
const LEAD = 0.05;
// The window the mouth's level is measured over, in s.
const LEVEL_WINDOW = 0.04;
// Frames that may wait in the socket before new ones are dropped: a slow
// wire loses audio and does not fall behind.
const BACKLOG_FRAMES = 12;
// How long the page waits before it opens the socket again, in ms.
const RETRY_FIRST = 1000;
const RETRY_MOST = 10000;
// The lines each list of the calculator keeps: what fits, and no log (DK-26).
const KEEP_DECISIONS = 5;
const KEEP_TURNS = 40;
const KEEP_MEASURES = 6;
const KEEP_WORDS = 40;
const METER_SEGMENTS = 14;
// The meter's floor, in dB below full scale.
const METER_FLOOR = -54;

// Mother's circle, as `face_mother.py` has it (MO-25): the lens as a share
// of the largest radius, and the ring's radius at a level of 0 and of 1.
const LENS_SHARE = 0.38;
const RING_MIN_SHARE = 0.55;
const RING_MAX_SHARE = 1.0;

// The eyes' built-in reactions (FS-7): the data of `BUILTIN_REACTIONS` in
// `face_reactions.py`, which a test holds this block to. A pose is where the
// pupils look, how open the lids are, and how long it is held, in ms.
// reactions:begin
const REACTIONS = {
  "idle": {"loop": true, "random": true, "poses": [
    {"pupil": "center", "hold": [800, 3000]},
    {"pupil": "left", "hold": [800, 3000]},
    {"pupil": "center", "hold": [800, 3000]},
    {"pupil": "right", "hold": [800, 3000]},
    {"pupil": "up", "hold": [800, 3000]},
    {"pupil": "down", "hold": [800, 3000]},
    {"lid": "closed", "hold": [120, 180]}
  ]},
  "notice": {"poses": [
    {"pupil": "up", "lid": "wide", "hold": 500},
    {"pupil": "center", "lid": "wide", "hold": 400},
    {"pupil": "center", "hold": 300}
  ]},
  "wake": {"poses": [
    {"pupil": "center", "lid": "wide", "hold": 1500}
  ]},
  "listening": {"loop": true, "poses": [
    {"pupil": "center", "lid": "half", "hold": [1200, 1800]},
    {"pupil": "left", "lid": "half", "hold": [1500, 2200]},
    {"pupil": "center", "lid": "half", "hold": [1200, 1800]},
    {"pupil": "right", "lid": "half", "hold": [1500, 2200]}
  ]},
  "speaking": {"loop": true, "poses": [
    {"pupil": "center", "hold": [900, 1600]},
    {"pupil": "left", "hold": [300, 500]},
    {"pupil": "center", "hold": [900, 1600]},
    {"pupil": "right", "hold": [300, 500]}
  ]},
  "working": {"loop": true, "poses": [
    {"pupil": "up left", "hold": [600, 900]},
    {"pupil": "up right", "hold": [600, 900]}
  ]},
  "trouble": {"poses": [
    {"pupil": "down", "lid": "half", "hold": 3000}
  ]},
  "done": {"poses": [
    {"pupil": "center", "lid": "closed", "hold": [120, 180]},
    {"pupil": "center", "hold": 1200}
  ]}
};
// reactions:end

// How open each lid word is, as a share of the open eye.
const LIDS = { open: 1, wide: 1.2, half: 0.5, closed: 0.07 };

// The protagonist: a small autobot, a pixel to a character (AG-3).
const HERO = [
  "....#....",
  "..#####..",
  ".#######.",
  ".#.###.#.",
  ".#######.",
  "..#.#.#..",
  ".#######.",
  "#.#####.#",
  "..##.##..",
  ".##...##.",
];

// --- the page's parts --------------------------------------------------------

const $ = (id) => document.getElementById(id);
const deck = $("deck");
const tube = $("tube");
const character = $("character");
const map = $("map");
const projection = $("projection");
const calculator = $("calculator");
const micSwitch = $("mic-switch");
const meter = $("meter");

// What is on the screen now, as the daemon last said it. Nothing here is
// worked out by the page, and nothing of it outlives the page.
const shown = {
  state: "idle",
  persona: "reflex",
  tier: 1,
  tree: null,
  position: { level: "root", node: "", phase: "" },
  decision: null,
  items: [],
  detail: [],
  summary: [],
  mark: "",
  rtt: null,
  words: [],
  turns: [],
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function text(value) {
  return value === null || value === undefined ? "" : String(value);
}

function list(value) {
  return Array.isArray(value) ? value : [];
}

function number(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function lamp(id, kind) {
  const node = $(id);
  node.classList.remove("on", "warn", "bad", "hot");
  if (kind) node.classList.add(kind);
}

// The one line the page says for itself: a takeover, an error, a lost link.
function notice(message, bad, actionLabel, action) {
  const box = $("notice");
  const button = $("notice-action");
  $("notice-text").textContent = message || "";
  box.classList.toggle("bad", Boolean(bad));
  box.hidden = !message;
  button.hidden = !action;
  button.textContent = actionLabel || "";
  button.onclick = action || null;
}

// --- the socket (DK-15) ------------------------------------------------------

let socket = null;
let retry = RETRY_FIRST;
let retryTimer = null;
// Another page of this device has the session: this one stays quiet.
let takenOver = false;

function connect() {
  clearTimeout(retryTimer);
  takenOver = false;
  // The deck's own address, and no other: the scheme and the path are put
  // around the host this page came from.
  const opened = new WebSocket("wss:" + "//" + location.host + "/ws");
  opened.binaryType = "arraybuffer";
  socket = opened;
  opened.onopen = () => {
    retry = RETRY_FIRST;
    lamp("ind-link", "on");
    notice("");
  };
  opened.onmessage = (message) => {
    if (opened !== socket) return;
    if (typeof message.data === "string") hear(message.data);
    else playChunk(message.data);
  };
  opened.onclose = () => {
    if (opened !== socket) return;
    socket = null;
    lamp("ind-link", "bad");
    lamp("ind-listener", "");
    lamp("ind-server", "");
    dropSound(false);
    if (takenOver) return;
    notice("The link to the NUC is down. Trying again.", true);
    retryTimer = setTimeout(connect, retry);
    retry = Math.min(RETRY_MOST, retry * 2);
  };
}

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

function hear(data) {
  let message = null;
  try {
    message = JSON.parse(data);
  } catch (error) {
    return;
  }
  if (!message || typeof message !== "object") return;
  const handler = Object.prototype.hasOwnProperty.call(ON, message.event) ? ON[message.event] : null;
  // An event this page does not know is ignored.
  if (handler) handler(message);
}

// --- playback: the NUC renders, the device plays (DK-19, DK-21) -------------

// One audio context plays the speech and feeds the capture, so that Chrome's
// canceller has what is played as its reference (DK-13).
let context = null;
// The line being received, and the time its next chunk starts at.
let line = null;
let nextTime = 0;
// Every source scheduled and not yet ended: what `stop` cancels.
const sources = new Set();
// The level of the sound scheduled, window by window: what the mouth and
// Mother's ring follow.
let levels = [];
// The hold lamp stays lit until this time on the page's clock, in ms.
let holdUntil = 0;

// The page has asked for a touch, and the notice saying so is up.
let askedForTouch = false;

// Chrome opens no audio without a touch: the first one makes the context.
function wakeAudio() {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return null;
  if (!context) context = new Context();
  if (context.state === "suspended") context.resume().catch(() => {});
  if (askedForTouch) {
    askedForTouch = false;
    notice("");
  }
  return context;
}

function audible() {
  return context !== null && context.state === "running";
}

function openLine(message) {
  line = {
    id: message.id,
    rate: number(message.sample_rate) || 0,
    hold: number(message.hold_seconds) || 0,
    // False once `speech-end` has come or the line was dropped.
    open: true,
    // The sources of this line still to end.
    live: 0,
    // When its first chunk starts, and its last ends, on the context's clock.
    started: null,
    ends: 0,
    // Half a sample, when a chunk ended inside one.
    odd: null,
    reported: false,
  };
  if (!audible()) {
    askedForTouch = true;
    notice("Tap the deck once to let it speak.");
  }
}

// One chunk of 16-bit little-endian mono PCM at the line's rate, scheduled to
// start where the chunk before it ends, so the line plays without a gap.
function playChunk(data) {
  const current = line;
  if (!current || !current.open || !audible() || !current.rate) return;
  let bytes = new Uint8Array(data);
  if (current.odd !== null) {
    const joined = new Uint8Array(bytes.length + 1);
    joined[0] = current.odd;
    joined.set(bytes, 1);
    bytes = joined;
    current.odd = null;
  }
  if (bytes.length % 2 === 1) {
    current.odd = bytes[bytes.length - 1];
    bytes = bytes.subarray(0, bytes.length - 1);
  }
  const count = bytes.length / 2;
  if (count === 0) return;
  let buffer = null;
  try {
    buffer = context.createBuffer(1, count, current.rate);
  } catch (error) {
    notice("This browser cannot play sound at " + current.rate + " Hz.", true);
    return;
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const channel = buffer.getChannelData(0);
  for (let index = 0; index < count; index += 1) channel[index] = view.getInt16(index * 2, true) / 32768;

  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(context.destination);
  const at = Math.max(nextTime, context.currentTime + LEAD);
  source.start(at);
  nextTime = at + buffer.duration;
  if (current.started === null) current.started = at;
  current.ends = nextTime;
  measure(channel, current.rate, at);

  sources.add(source);
  current.live += 1;
  source.onended = () => {
    sources.delete(source);
    source.disconnect();
    current.live -= 1;
    report(current);
  };
}

// The level of a chunk, a window at a time, at the times it will be heard.
function measure(channel, rate, at) {
  const size = Math.max(1, Math.round(rate * LEVEL_WINDOW));
  for (let start = 0; start < channel.length; start += size) {
    const end = Math.min(channel.length, start + size);
    let sum = 0;
    for (let index = start; index < end; index += 1) sum += channel[index] * channel[index];
    const rms = Math.sqrt(sum / (end - start));
    levels.push({ from: at + start / rate, to: at + end / rate, level: Math.min(1, rms * 4) });
  }
}

// The level of what is being heard now, 0 to 1.
function speechLevel() {
  if (!context || levels.length === 0) return 0;
  const now = context.currentTime;
  while (levels.length > 0 && levels[0].to <= now) levels.shift();
  return levels.length > 0 && levels[0].from <= now ? levels[0].level : 0;
}

// A line is played when its end has come and its last source has ended: the
// daemon is told, with how long the playing took, and sends the next (DK-21).
function report(done) {
  if (done.open || done.live > 0 || done.reported) return;
  done.reported = true;
  const seconds = done.started === null ? 0 : Math.max(0, Math.min(context.currentTime, done.ends) - done.started);
  send({ event: "played", id: done.id, seconds: seconds });
  // The ears stay closed a little after the last sample, as the daemon says.
  if (done.started !== null) holdUntil = performance.now() + done.hold * 1000;
  if (line === done) line = null;
}

// Every scheduled and queued sound is dropped at once (DK-20). The chunks
// of the dropped line that are still on the wire are not played: nothing
// plays again until the next `speech`.
function dropSound(tell) {
  for (const source of sources) {
    source.onended = null;
    try {
      source.stop();
    } catch (error) {
      // It had not started, or had already ended.
    }
    source.disconnect();
  }
  sources.clear();
  levels = [];
  nextTime = 0;
  holdUntil = 0;
  const dropped = line;
  line = null;
  if (dropped && !dropped.reported) {
    dropped.open = false;
    dropped.live = 0;
    if (tell) report(dropped);
    else dropped.reported = true;
    holdUntil = 0;
  }
}

function holding() {
  return sources.size > 0 || (line !== null && line.started !== null) || performance.now() < holdUntil;
}

// --- capture: Chrome's microphone, made into listener frames (DK-13, DK-14) -

// The open microphone: its stream and its nodes. Null while it is off.
let capture = null;
let opening = false;
let workletLoaded = null;

async function micOn() {
  if (capture || opening) return;
  if (!SERVED) {
    notice("This page was not served by the daemon: it has no frame to send.", true);
    return;
  }
  if (!navigator.mediaDevices || !window.AudioWorkletNode) {
    notice("This browser gives the deck no microphone.", true);
    return;
  }
  const audio = wakeAudio();
  if (!audio) return;
  opening = true;
  let stream = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    if (!workletLoaded) workletLoaded = audio.audioWorklet.addModule("/static/capture-worklet.js");
    await workletLoaded;
    // The page was hidden while Chrome asked: the microphone stays off.
    if (document.hidden) throw new Error("the page is hidden");
    const track = stream.getAudioTracks()[0];
    const input = audio.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(audio, "capture", {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
      channelCountMode: "explicit",
      processorOptions: { sampleRate: SAMPLE_RATE, frameSamples: FRAME_SAMPLES },
    });
    // The worklet is pulled only while it leads somewhere: a silent gain.
    const silent = audio.createGain();
    silent.gain.value = 0;
    node.port.onmessage = (message) => sendFrame(message.data);
    input.connect(node);
    node.connect(silent);
    silent.connect(audio.destination);
    // Whether Chrome's canceller is on the track: the AEC lamp (DK-41).
    const aec = track.getSettings().echoCancellation === true;
    capture = { stream: stream, input: input, node: node, silent: silent, aec: aec };
    track.onended = () => micOff();
    send({ event: "mic", on: true, aec: aec });
    notice("");
  } catch (error) {
    workletLoaded = null;
    if (stream) for (const track of stream.getTracks()) track.stop();
    notice("The microphone did not open: " + error.message, true);
  } finally {
    opening = false;
    drawMic();
  }
}

function micOff() {
  if (!capture) return;
  const closed = capture;
  capture = null;
  closed.node.port.onmessage = null;
  for (const track of closed.stream.getTracks()) {
    track.onended = null;
    track.stop();
  }
  closed.input.disconnect();
  closed.node.disconnect();
  closed.silent.disconnect();
  send({ event: "mic", on: false, aec: false });
  drawMic();
  drawMeter(0);
}

// One listener frame, one binary message, and nothing else in it.
function sendFrame(buffer) {
  if (!capture || !socket || socket.readyState !== WebSocket.OPEN) return;
  if (socket.bufferedAmount > buffer.byteLength * BACKLOG_FRAMES) return;
  socket.send(buffer);
}

function drawMic() {
  const on = capture !== null;
  micSwitch.setAttribute("aria-pressed", on ? "true" : "false");
  lamp("ind-mic", on ? "on" : "");
  lamp("ind-aec", on ? (capture.aec ? "on" : "bad") : "");
  tube.setAttribute("aria-label", on ? "Tap to wake" : "Turn the microphone on to wake by touch");
}

function drawMeter(peak) {
  let level = number(peak) || 0;
  // A level given as a 16-bit integer is taken as one.
  if (level > 1) level /= 32768;
  const decibels = level > 0 ? 20 * Math.log10(level) : -Infinity;
  const lit = Math.max(0, Math.min(METER_SEGMENTS, Math.round((1 - decibels / METER_FLOOR) * METER_SEGMENTS)));
  const segments = meter.children;
  for (let index = 0; index < segments.length; index += 1) segments[index].classList.toggle("on", index < lit);
}

// --- the events (DK-15) ------------------------------------------------------

const ON = {
  hello(message) {
    $("who").textContent = [text(message.label), text(message.person)].filter(Boolean).join(" / ");
    // A page that comes back inside its lease says again where its microphone stands.
    if (capture) send({ event: "mic", on: true, aec: capture.aec });
  },

  tree(message) {
    shown.tree = {
      root: text(message.root),
      boss: message.boss ? text(message.boss) : "",
      agents: list(message.agents).map((agent) => ({ name: text(agent.name), commands: list(agent.commands).map(text) })),
      edges: list(message.edges).map((edge) => ({ to: text(edge.to), label: text(edge.label) })),
    };
  },

  state(message) {
    const state = text(message.state) || "idle";
    if (state === shown.state) return;
    // Into a session and out of one is a channel change; inside one, a flick.
    if (state === "idle" || shown.state === "idle") change();
    else flick();
    shown.state = state;
    drawState();
  },

  wake(message) {
    word(text(message.phrase), true);
  },

  transcript(message) {
    word(text(message.text), false);
  },

  turn(message) {
    turn("you", text(message.text));
  },

  reflex(message) {
    addLine("decisions", KEEP_DECISIONS, "reflex “" + text(message.phrase) + "” → " + text(message.action), "t1");
  },

  decision(message) {
    const tier = number(message.tier);
    const confidence = number(message.confidence);
    const seconds = number(message.seconds);
    shown.decision = { agent: text(message.agent), tier: tier };
    const parts = [text(message.agent) + (message.mode ? " / " + text(message.mode) : "")];
    if (tier !== null && tier >= 1 && tier <= 3) parts.push("cascade tier " + tier);
    else if (shown.tree && shown.tree.boss && shown.decision.agent === shown.tree.boss) parts.push("fall-through to Mother");
    if (confidence !== null) parts.push(confidence.toFixed(2));
    if (seconds !== null) parts.push(seconds.toFixed(3) + " s");
    addLine("decisions", KEEP_DECISIONS, parts.join(" · "), tier !== null && tier >= 1 && tier <= 3 ? "t" + tier : "");
    $("seg-tier").textContent = tier !== null && tier >= 1 && tier <= 9 ? String(tier) : "-";
    $("seg-confidence").textContent = confidence !== null ? Math.max(0, Math.min(9.99, confidence)).toFixed(2) : "-.--";
    $("seg-seconds").textContent = seconds !== null ? Math.max(0, Math.min(99.99, seconds)).toFixed(2) : "--.--";
    change();
  },

  // The whole summary panel each time, oldest first: what is shown is
  // replaced, and an empty list clears it (FS-8).
  summary(message) {
    shown.summary = spoken(message.lines);
    const last = shown.summary[shown.summary.length - 1] || null;
    $("summary").textContent = last ? last.words : "";
    $("summary").classList.toggle("trouble", last !== null && last.trouble);
    drawTurns();
    drawState();
    drawView();
  },

  // The reflex heard last and its confirmation window (EC-19); none, when empty.
  reflex_status(message) {
    const lines = spoken(message.lines);
    $("reflex-status").replaceChildren(...lines.map((entry) => el("li", entry.trouble ? "trouble" : "", entry.words)));
    $("reflex-status").hidden = lines.length === 0;
  },

  detail(message) {
    shown.detail = list(message.lines).map(text);
    drawView();
  },

  projection(message) {
    shown.items = list(message.items).filter((item) => item && typeof item === "object");
    drawView();
  },

  skills(message) {
    drawSkills(list(message.skills));
  },

  // Whether autobot hears a word said alone in the session now. While he
  // or Mother speaks he does not: the monitor says why, and what to say.
  ears(message) {
    const why = message.active === true && message.on !== true ? text(message.why) : "";
    $("ears").textContent = why;
    $("ears").hidden = !why;
    $("lamp-listening").title = why;
  },

  position(message) {
    const level = text(message.level) || "root";
    // Back at the root the session is over: its turns are cleared (DK-26).
    if (level === "root" && shown.position.level !== "root") {
      shown.turns = [];
      shown.decision = null;
      drawTurns();
    }
    shown.position = { level: level, node: text(message.node), phase: text(message.phase) };
    // The cascade tier that decided the way here, where the position says it (IS-17).
    const tier = number(message.tier);
    const reached = level === "boss" && shown.tree ? shown.tree.boss : shown.position.node;
    if (tier !== null && tier > 0 && reached) shown.decision = { agent: reached, tier: tier };
    drawWhere();
  },

  tier(message) {
    const persona = message.persona === "mother" ? "mother" : "reflex";
    const tier = number(message.tier) || 1;
    if (persona === shown.persona && tier === shown.tier) return;
    shown.persona = persona;
    shown.tier = tier;
    drawPersona();
    change();
  },

  reaction(message) {
    play(text(message.name));
  },

  server(message) {
    const state = text(message.state);
    lamp("ind-server", state === "up" ? "on" : state === "degraded" ? "warn" : state === "down" ? "bad" : "");
    $("ind-server").title = text(message.reason);
  },

  // Not every daemon says how the listener stands; the lamp is lit when one does.
  listener(message) {
    const state = text(message.state);
    lamp("ind-listener", state === "up" ? "on" : state === "down" ? "bad" : "");
  },

  fallback(message) {
    const reason = text(message.reason);
    $("fallback").textContent = reason ? "fall-back: " + reason : "";
    $("fallback").hidden = !reason;
  },

  level(message) {
    if (capture) drawMeter(message.peak);
  },

  mark(message) {
    shown.mark = text(message.mark);
  },

  // A time measured on the NUC, with the device's wire beside it and apart
  // from it (DK-27). The page adds no budget of its own.
  measure(message) {
    const seconds = number(message.seconds);
    const said = text(message.text) || (seconds !== null ? seconds.toFixed(3) + " s" : "");
    const row = addLine("measures", KEEP_MEASURES, text(message.name) + ": " + said, "");
    if (shown.rtt !== null) row.append(el("span", "wire", "  + wire " + Math.round(shown.rtt) + " ms"));
  },

  rtt(message) {
    shown.rtt = number(message.ms);
    lamp("ind-rtt", shown.rtt !== null ? "on" : "");
    $("seg-rtt").textContent = shown.rtt !== null ? String(Math.min(9999, Math.round(shown.rtt))) : "----";
  },

  speech(message) {
    openLine(message);
  },

  "speech-end"(message) {
    if (!line || line.id !== message.id) return;
    line.open = false;
    report(line);
  },

  stop() {
    dropSound(true);
  },

  ping(message) {
    send({ event: "pong", id: message.id });
  },

  "taken-over"() {
    takenOver = true;
    micOff();
    dropSound(false);
    notice("Another page of this device took the session.", false, "TAKE IT BACK", () => {
      wakeAudio();
      notice("");
      if (socket) socket.close();
      connect();
    });
  },

  error(message) {
    notice(text(message.message), true);
  },
};

// --- the calculator (DK-26) ---------------------------------------------------

// One more line at the foot of a list, the oldest leaving at its head.
function addLine(id, keep, words, className) {
  const box = $(id);
  const row = el("li", className, words);
  box.append(row);
  while (box.children.length > keep) box.firstElementChild.remove();
  $("readout").scrollTop = $("readout").scrollHeight;
  return row;
}

// The transcript: the newest words at the right, the wake phrase popped in
// the wake colour (FS-3). It is on the screen and nowhere else.
function word(words, wake) {
  if (!words) return;
  shown.words.push({ words: words, wake: wake });
  while (shown.words.length > KEEP_WORDS) shown.words.shift();
  $("ticker").replaceChildren(...shown.words.map((entry) => el("span", entry.wake ? "wake" : "", entry.words + "  ")));
}

function turn(kind, words) {
  if (!words) return;
  shown.turns.push({ kind: kind, words: words, trouble: false });
  while (shown.turns.length > KEEP_TURNS) shown.turns.shift();
  drawTurns();
}

// Lines of a panel as the daemon sends them: each its words, and whether it is trouble.
function spoken(lines) {
  return list(lines)
    .filter((entry) => entry && typeof entry === "object")
    .map((entry) => ({ kind: "it", words: text(entry.text), trouble: entry.trouble === true }));
}

// The owner's turns and autobot's summary, in the calculator and, in Mother
// mode, down the left of her view.
function drawTurns() {
  const rows = (entries) => entries.map((entry) => el("li", entry.kind + (entry.trouble ? " trouble" : ""), entry.words));
  $("turns").replaceChildren(...rows(shown.turns));
  $("summaries").replaceChildren(...rows(shown.summary));
  $("said").replaceChildren(...rows(shown.turns), ...rows(shown.summary));
  $("readout").scrollTop = $("readout").scrollHeight;
}

// --- the monitor's words, and the channel change (DK-24, DK-25) --------------

let changeTimer = null;

// The channel change. It is started and left to run: nothing waits for it.
function change() {
  animate("changing", CHANGE_MS);
}

function flick() {
  if (!tube.classList.contains("changing")) animate("flick", FLICK_MS);
}

function animate(name, length) {
  clearTimeout(changeTimer);
  tube.classList.remove("changing", "flick");
  // Read back, so that a change on top of a change starts again.
  void tube.offsetWidth;
  tube.classList.add(name);
  changeTimer = setTimeout(() => tube.classList.remove("changing", "flick"), length);
}

function drawState() {
  $("state").textContent = shown.state;
  // Composing is listening too: Mother gathers a long turn until she is told.
  const hearing = shown.state === "listening" || shown.state === "composing";
  lamp("lamp-listening", hearing || shown.state === "confirming" ? "on" : "");
  // The question stands on the monitor while it waits for a yes or a no.
  const question = $("question");
  const asked = shown.summary[shown.summary.length - 1] || null;
  question.textContent = shown.state === "confirming" && asked ? asked.words : "";
  question.hidden = !question.textContent;
}

// Who is on the monitor. The phosphor is Mother's, and is put on for her
// persona and for nothing else (MO-17).
function drawPersona() {
  const mother = shown.persona === "mother";
  tube.classList.toggle("crt", mother);
  deck.classList.toggle("mother", mother);
  for (const tier of [1, 2, 3]) deck.classList.toggle("tier" + tier, shown.tier === tier);
  $("persona").textContent = mother ? "MOTHER" : "AUTOBOT";
  $("tier-mark").textContent = "T" + shown.tier;
  palette = null;
  drawWhere();
  drawView();
}

// --- the projection's words: the running view and the skills (DK-28, DK-33) -

function drawWhere() {
  const position = shown.position;
  let words = "MAP";
  if (shown.persona === "mother") words = "MOTHER";
  else if (position.node) words = position.node + (position.phase ? " · " + position.phase : "");
  else if (position.level !== "root") words = "MAP · " + position.level;
  $("where").textContent = words;
}

// The running agent's view: the items of its content, in order, each drawn
// as its kind says (DK-30). Where there is none, the map shows through.
function drawView() {
  const mother = shown.persona === "mother";
  const items = shown.items.length > 0 ? shown.items : shown.detail.length > 0 ? [{ kind: "text", lines: shown.detail }] : [];
  const box = $("content");
  box.replaceChildren(...items.map(drawItem));
  if (mother && items.length === 0) box.append(el("p", "dropped", "(NO CONTENT)"));
  $("said").hidden = !mother;
  $("view").hidden = !mother && items.length === 0;
  $("summary").hidden = !$("view").hidden || shown.summary.length === 0;
}

function drawItem(item) {
  if (item.kind === "text") {
    const block = el("div", "text");
    for (const words of list(item.lines)) block.append(el("p", "", text(words)));
    return block;
  }
  if (item.kind === "table") {
    const table = el("table");
    if (item.caption) table.append(el("caption", "", text(item.caption)));
    const head = el("tr");
    for (const column of list(item.columns)) head.append(el("th", "", text(column)));
    const body = el("tbody");
    for (const cells of list(item.rows)) {
      const row = el("tr");
      for (const cell of list(cells)) row.append(el("td", "", text(cell)));
      body.append(row);
    }
    const top = el("thead");
    top.append(head);
    table.append(top, body);
    return table;
  }
  // An image is the session's own, served by the daemon from its scratch (DK-31).
  if (item.kind === "image" && text(item.url).startsWith("/s/")) {
    const figure = el("figure");
    const image = el("img");
    image.src = text(item.url);
    image.alt = text(item.alt);
    figure.append(image);
    if (item.caption || item.alt) figure.append(el("figcaption", "", text(item.caption || item.alt)));
    return figure;
  }
  // A page the daemon let through, in a sandboxed frame (DK-32).
  if (item.kind === "page" && secure(text(item.url))) {
    const embedded = el("iframe");
    embedded.setAttribute("sandbox", "allow-scripts allow-forms");
    embedded.setAttribute("referrerpolicy", "no-referrer");
    embedded.title = text(item.title);
    embedded.src = text(item.url);
    return embedded;
  }
  return el("p", "dropped", "[" + text(item.kind) + (item.alt || item.title ? ": " + text(item.alt || item.title) : "") + "]");
}

function secure(address) {
  try {
    return new URL(address, location.href).protocol === "https:";
  } catch (error) {
    return false;
  }
}

// The skills, as the daemon lists them. A tap says the skill's phrase into
// the session, with its key, so it does what the word would do and nothing
// more (DK-33); a tapped reflex does not ask first. A skill that would do
// nothing now (`ready` false, as Cancel with no session) is greyed. A skill
// whose words said alone are not heard now (`spoken` false, as while Mother
// speaks) is greyed too, with why; a tap on it still works.
function drawSkills(skills) {
  $("skills").replaceChildren(
    ...skills.map((skill) => {
      const phrase = text(skill.phrase);
      const idle = skill.ready === false && skill.disabled !== true;
      const unheard = skill.spoken === false && skill.disabled !== true && !idle;
      const button = el(
        "button",
        "skill" + (skill.heard ? " heard" : "") + (idle ? " idle" : "") + (unheard ? " unheard" : "")
      );
      button.type = "button";
      button.disabled = skill.disabled === true || skill.ready === false || !phrase;
      button.append(el("span", "name", text(skill.label) || phrase));
      const tags = [];
      if (phrase && phrase !== text(skill.label)) tags.push("say: " + phrase);
      if (skill.heard) tags.push("heard");
      if (skill.disabled) tags.push("off");
      else if (idle) tags.push("nothing to do");
      else if (unheard) tags.push("not heard now: tap it");
      if (tags.length > 0) button.append(el("span", "tags", tags.join(" · ")));
      if (unheard && text(skill.why)) {
        button.title = text(skill.why);
        button.append(el("span", "tags", text(skill.why)));
      }
      button.addEventListener("click", () => {
        send({ event: "say", text: phrase, key: text(skill.key) });
        drawer(false);
      });
      const row = el("li");
      row.append(button);
      return row;
    })
  );
}

function drawer(open) {
  projection.classList.toggle("hud-open", open);
  $("hud-toggle").setAttribute("aria-expanded", open ? "true" : "false");
}

// --- drawing on the two canvases ----------------------------------------------

// The monitor's colours, read from the stylesheet when the persona changes.
let palette = null;

function colours() {
  if (!palette) {
    const screen = getComputedStyle(tube);
    const body = getComputedStyle(deck);
    const read = (style, name) => style.getPropertyValue(name).trim();
    palette = {
      ink: read(screen, "--screen-ink"),
      dim: read(screen, "--screen-dim"),
      ground: read(screen, "--screen-ground"),
      tier: read(body, "--tier"),
      tiers: ["", read(body, "--t1"), read(body, "--t2"), read(body, "--t3")],
      label: read(body, "--label"),
      quiet: read(body, "--quiet"),
      display: read(body, "--display"),
      mono: read(body, "--mono"),
    };
  }
  return palette;
}

// A canvas as large as it is shown, a device pixel to a pixel.
function fit(canvas) {
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
  const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  return ratio;
}

function rounded(pen, x, y, width, height, radius) {
  const r = Math.max(0, Math.min(radius, width / 2, height / 2));
  pen.beginPath();
  pen.moveTo(x + r, y);
  pen.arcTo(x + width, y, x + width, y + height, r);
  pen.arcTo(x + width, y + height, x, y + height, r);
  pen.arcTo(x, y + height, x, y, r);
  pen.arcTo(x, y, x + width, y, r);
  pen.closePath();
}

// The eyes' player: which reaction, which pose of it, and until when (FS-7).
const eyes = { name: "idle", index: -1, until: 0, pose: REACTIONS.idle.poses[0] };
// Where the pupils and the lids are now, eased toward the pose.
const gaze = { x: 0, y: 0, lid: 1, mouth: 0 };

function play(name) {
  eyes.name = Object.prototype.hasOwnProperty.call(REACTIONS, name) ? name : "idle";
  eyes.index = -1;
  eyes.until = 0;
}

function pose(now) {
  if (now < eyes.until) return eyes.pose;
  const reaction = REACTIONS[eyes.name];
  const count = reaction.poses.length;
  let next = eyes.index + 1;
  if (reaction.random) {
    // Never the same pose twice running.
    do next = Math.floor(Math.random() * count);
    while (count > 1 && next === eyes.index);
  } else if (next >= count) {
    if (!reaction.loop) {
      // A reaction that does not loop hands back to idle.
      play("idle");
      return pose(now);
    }
    next = 0;
  }
  eyes.index = next;
  eyes.pose = reaction.poses[next];
  const hold = eyes.pose.hold;
  eyes.until = now + (Array.isArray(hold) ? hold[0] + Math.random() * (hold[1] - hold[0]) : hold);
  return eyes.pose;
}

function drawCharacter(now, level) {
  const ratio = fit(character);
  const pen = character.getContext("2d");
  const width = character.width;
  const height = character.height;
  const colour = colours();
  pen.clearRect(0, 0, width, height);
  gaze.mouth += (level - gaze.mouth) * 0.35;
  if (shown.persona === "mother") drawMother(pen, width, height, ratio, now, colour);
  else drawEyes(pen, width, height, ratio, now, colour);
}

// autobot's eyes (FS-5), in the tier's colour: two lit eyes with dark
// pupils that look where the pose says, lids that open and close, and under
// them the mouth meter, which moves with the samples being played (FS-6).
function drawEyes(pen, width, height, ratio, now, colour) {
  const current = pose(now);
  const words = (current.pupil || "center").split(" ");
  const across = words.includes("left") ? -1 : words.includes("right") ? 1 : 0;
  const down = words.includes("up") ? -1 : words.includes("down") ? 1 : 0;
  gaze.x += (across - gaze.x) * 0.22;
  gaze.y += (down - gaze.y) * 0.22;
  gaze.lid += (LIDS[current.lid || "open"] - gaze.lid) * 0.4;

  const eyeWidth = width * 0.2;
  const eyeHeight = height * 0.34 * gaze.lid;
  const middle = height * 0.4;
  pen.shadowColor = colour.ink;
  pen.shadowBlur = 14 * ratio;
  for (const side of [-1, 1]) {
    const centre = width / 2 + side * width * 0.17;
    pen.fillStyle = colour.ink;
    rounded(pen, centre - eyeWidth / 2, middle - eyeHeight / 2, eyeWidth, eyeHeight, eyeWidth * 0.28);
    pen.fill();
    if (gaze.lid > 0.25) {
      const pupil = eyeWidth * 0.36;
      const tall = Math.min(pupil, eyeHeight * 0.6);
      pen.shadowBlur = 0;
      pen.fillStyle = colour.ground;
      rounded(
        pen,
        centre - pupil / 2 + gaze.x * eyeWidth * 0.24,
        middle - tall / 2 + gaze.y * eyeHeight * 0.22,
        pupil,
        tall,
        pupil * 0.3
      );
      pen.fill();
      pen.shadowBlur = 14 * ratio;
    }
  }

  // The mouth: a row of bars, the middle ones the tallest.
  const bars = 11;
  const step = (width * 0.44) / bars;
  const base = height * 0.74;
  pen.fillStyle = gaze.mouth > 0.02 ? colour.ink : colour.dim;
  pen.shadowBlur = gaze.mouth > 0.02 ? 10 * ratio : 0;
  for (let index = 0; index < bars; index += 1) {
    const shape = 1 - Math.abs(index - (bars - 1) / 2) / (bars / 2);
    const wobble = 0.75 + 0.25 * Math.sin(now / 55 + index * 1.7);
    const tall = Math.max(2 * ratio, gaze.mouth * shape * wobble * height * 0.2);
    pen.fillRect(width * 0.28 + index * step + step * 0.15, base - tall / 2, step * 0.7, tall);
  }
  pen.shadowBlur = 0;
}

// Mother's character (MO-25): a solid lens, drawn a scan line at a time as a
// picture tube would, and around it, concentric with it, a ring whose radius
// follows her speech as the mouth meter follows every voice. The fainter
// rings are the meter's scale. It is a circle, and never a creature (MO-17).
function drawMother(pen, width, height, ratio, now, colour) {
  const x = width / 2;
  const y = height * 0.45;
  const largest = Math.min(width * 0.5, height * 0.42) * 0.96;
  const lens = largest * LENS_SHARE;
  const least = largest * RING_MIN_SHARE;
  const most = largest * RING_MAX_SHARE;
  const level = Math.max(0, Math.min(1, gaze.mouth));
  const ring = least + (most - least) * level;

  pen.lineWidth = 1 * ratio;
  pen.strokeStyle = colour.dim;
  for (let mark = 0; mark <= 4; mark += 1) {
    const radius = least + ((most - least) * mark) / 4;
    pen.globalAlpha = radius <= ring + 0.5 ? 0.9 : 0.35;
    pen.beginPath();
    pen.arc(x, y, radius, 0, Math.PI * 2);
    pen.stroke();
  }
  pen.globalAlpha = 1;

  pen.shadowColor = colour.ink;
  pen.shadowBlur = 16 * ratio;
  pen.strokeStyle = colour.ink;
  pen.lineWidth = 3 * ratio;
  // While she works the ring turns, broken; otherwise it is whole.
  if (shown.state === "thinking") {
    pen.setLineDash([10 * ratio, 8 * ratio]);
    pen.lineDashOffset = -now / 30;
  }
  pen.beginPath();
  pen.arc(x, y, ring, 0, Math.PI * 2);
  pen.stroke();
  pen.setLineDash([]);

  pen.fillStyle = colour.ink;
  pen.shadowBlur = 10 * ratio;
  const pitch = Math.max(2, Math.round(3 * ratio));
  const hearing = shown.state === "listening" || shown.state === "composing";
  const breath = hearing ? 0.94 + 0.06 * Math.sin(now / 260) : 1;
  const radius = lens * breath;
  for (let row = -radius; row <= radius; row += pitch) {
    const half = Math.sqrt(Math.max(0, radius * radius - row * row));
    pen.fillRect(x - half, y + row, half * 2, pitch * 0.62);
  }
  pen.shadowBlur = 0;
}

// --- the map (DK-28) ----------------------------------------------------------

// Where the map's rows stand, in the map's own units: the root on top, the
// agents in a row under it, the boss at the end (MO-23).
const ROW = { root: 0, bus: 62, agents: 152, merge: 226, boss: 312 };
// Where the protagonist and the view of the map are, eased toward where the
// position says. This is animation, apart from the session (AG-3).
const hero = { x: 0, y: -40, set: false };
const camera = { x: 0, y: 0 };

// The boxes of the tree, in the map's units, centred on the root.
function layout(pen, tree, unit, colour) {
  pen.font = 11 * unit + "px " + colour.display;
  const wide = (name) => pen.measureText(name.toUpperCase()).width / unit + 30;
  const nodes = [];
  nodes.push({ name: tree.root, kind: "root", x: 0, y: ROW.root, width: wide(tree.root), height: 34 });
  const gap = 26;
  const widths = tree.agents.map((agent) => Math.max(76, wide(agent.name)));
  const total = widths.reduce((sum, width) => sum + width, 0) + gap * Math.max(0, widths.length - 1);
  let left = -total / 2;
  tree.agents.forEach((agent, index) => {
    nodes.push({ name: agent.name, kind: "agent", x: left + widths[index] / 2, y: ROW.agents, width: widths[index], height: 34, commands: agent.commands });
    left += widths[index] + gap;
  });
  if (tree.boss) {
    nodes.push({ name: tree.boss, kind: "boss", x: 0, y: ROW.boss, width: wide(tree.boss.split("").join(" ")) + 36, height: 46 });
  }
  return nodes;
}

// The node the position stands on, or null on the way there.
function standing(nodes, tree) {
  const position = shown.position;
  const named = (name) => nodes.find((node) => node.name === name) || null;
  if (tree.boss && (position.level === "boss" || position.node === tree.boss)) return named(tree.boss);
  if (position.node) return named(position.node);
  if (position.level === "root") return named(tree.root);
  return null;
}

function drawMap(now) {
  const ratio = fit(map);
  const pen = map.getContext("2d");
  const width = map.width;
  const height = map.height;
  const colour = colours();
  pen.clearRect(0, 0, width, height);
  const tree = shown.tree;
  if (!tree) {
    pen.fillStyle = colour.quiet;
    pen.font = 11 * ratio + "px " + colour.display;
    pen.textAlign = "center";
    pen.fillText("WAITING FOR THE NUC", width / 2, height / 2);
    return;
  }

  // A map unit is a CSS pixel on a wide projection, and less on a narrow one.
  const unit = ratio * Math.max(0.62, Math.min(1.6, map.clientWidth / 600));
  const nodes = layout(pen, tree, unit, colour);
  const on = standing(nodes, tree);
  const target = on ? { x: on.x, y: on.y - on.height / 2 - 20 } : { x: 0, y: ROW.bus - 18 };
  if (!hero.set) {
    hero.x = target.x;
    hero.y = target.y;
    camera.x = target.x;
    camera.y = target.y + 90;
    hero.set = true;
  }
  hero.x += (target.x - hero.x) * 0.16;
  hero.y += (target.y - hero.y) * 0.16;
  // The map moves under him: the view follows, a little behind.
  camera.x += (hero.x - camera.x) * 0.1;
  camera.y += (hero.y + 70 - camera.y) * 0.1;
  const sx = (x) => width / 2 + (x - camera.x) * unit;
  const sy = (y) => height / 2 + (y - camera.y) * unit;

  const tiers = colour.tiers;
  const decided = shown.decision;
  const stroke = (points, style, thick) => {
    pen.strokeStyle = style;
    pen.lineWidth = thick * unit;
    pen.beginPath();
    points.forEach(([x, y], index) => (index === 0 ? pen.moveTo(sx(x), sy(y)) : pen.lineTo(sx(x), sy(y))));
    pen.stroke();
  };

  // The edges: the root's bus to each agent, and the agents' merge to the boss.
  const root = nodes[0];
  const agents = nodes.filter((node) => node.kind === "agent");
  const boss = nodes.find((node) => node.kind === "boss") || null;
  pen.lineJoin = "round";
  pen.textAlign = "center";
  pen.textBaseline = "middle";
  for (const node of agents) {
    stroke([[root.x, root.y + root.height / 2], [root.x, ROW.bus], [node.x, ROW.bus], [node.x, node.y - node.height / 2]], colour.quiet, 1.2);
    if (boss) stroke([[node.x, node.y + node.height / 2], [node.x, ROW.merge], [boss.x, ROW.merge], [boss.x, boss.y - boss.height / 2]], colour.quiet, 1.2);
    const labels = tree.edges.filter((edge) => edge.to === node.name).map((edge) => edge.label);
    const commands = labels.length > 0 ? labels : node.commands;
    pen.font = 9.5 * unit + "px " + colour.mono;
    pen.fillStyle = colour.quiet;
    commands.slice(0, 2).forEach((command, index) => {
      const words = index === 1 && commands.length > 2 ? command + " +" + (commands.length - 2) : command;
      label(pen, words, sx(node.x), sy(ROW.bus + 14 + index * 13), unit, colour);
    });
  }
  if (boss && agents.length === 0) stroke([[root.x, root.y + root.height / 2], [boss.x, boss.y - boss.height / 2]], colour.quiet, 1.2);
  if (boss) {
    const labels = tree.edges.filter((edge) => edge.to === boss.name).map((edge) => edge.label);
    if (labels.length > 0) {
      pen.font = 9.5 * unit + "px " + colour.mono;
      label(pen, labels[0], sx(boss.x + 96), sy(ROW.merge + 16), unit, colour);
    }
  }

  // The edge the cascade decided, in its tier's colour, with the tier on it (IS-17).
  const chosen = decided ? nodes.find((node) => node.name === decided.agent && node.kind !== "root") : null;
  if (chosen) {
    const tint = decided.tier >= 1 && decided.tier <= 3 ? tiers[decided.tier] : chosen.kind === "boss" ? tiers[2] : colour.label;
    const path =
      chosen.kind === "boss"
        ? [[root.x, ROW.merge], [boss.x, boss.y - boss.height / 2]]
        : [[root.x, root.y + root.height / 2], [root.x, ROW.bus], [chosen.x, ROW.bus], [chosen.x, chosen.y - chosen.height / 2]];
    pen.shadowColor = tint;
    pen.shadowBlur = 8 * unit;
    stroke(path, tint, 2.4);
    pen.shadowBlur = 0;
    if (decided.tier >= 1 && decided.tier <= 3) {
      const at = chosen.kind === "boss" ? [boss.x - 40, ROW.merge + 16] : [root.x, (root.y + root.height / 2 + ROW.bus) / 2];
      pen.fillStyle = tint;
      rounded(pen, sx(at[0]) - 15 * unit, sy(at[1]) - 9 * unit, 30 * unit, 18 * unit, 4 * unit);
      pen.fill();
      pen.fillStyle = "#0b0b0d";
      pen.font = 9 * unit + "px " + colour.display;
      pen.fillText("T" + decided.tier, sx(at[0]), sy(at[1]) + unit);
    }
  }

  // The nodes. The one he stands on is lit; the boss is Mother's, in her colour.
  for (const node of nodes) {
    const lit = node === on;
    const tint = node.kind === "boss" ? tiers[2] : node.kind === "root" ? tiers[1] : colour.label;
    const x = sx(node.x - node.width / 2);
    const y = sy(node.y - node.height / 2);
    pen.shadowColor = tint;
    pen.shadowBlur = lit ? 16 * unit : 0;
    pen.fillStyle = "#0d0e11";
    pen.strokeStyle = lit || node.kind !== "agent" ? tint : colour.quiet;
    pen.lineWidth = (lit ? 2.4 : 1.4) * unit;
    rounded(pen, x, y, node.width * unit, node.height * unit, 6 * unit);
    pen.fill();
    pen.stroke();
    pen.shadowBlur = 0;
    if (node.kind === "boss") {
      rounded(pen, x + 4 * unit, y + 4 * unit, (node.width - 8) * unit, (node.height - 8) * unit, 4 * unit);
      pen.lineWidth = unit;
      pen.stroke();
    }
    pen.fillStyle = lit || node.kind !== "agent" ? tint : colour.label;
    pen.font = 11 * unit + "px " + colour.display;
    const name = node.kind === "boss" ? node.name.split("").join(" ") : node.name;
    pen.fillText(name.toUpperCase(), sx(node.x), sy(node.y) + unit);
  }

  drawHero(pen, sx(hero.x), sy(hero.y), unit, now, colour);
}

// An edge's command, on a patch of the ground so the edge does not run through it.
function label(pen, words, x, y, unit, colour) {
  const wide = pen.measureText(words).width + 8 * unit;
  pen.fillStyle = "#08090b";
  pen.fillRect(x - wide / 2, y - 6.5 * unit, wide, 13 * unit);
  pen.fillStyle = colour.quiet;
  pen.fillText(words, x, y);
}

// The small autobot, and over him the mark of what the control plane just
// did (EC-19) or, while a question waits, its question mark.
function drawHero(pen, x, y, unit, now, colour) {
  const pixel = 3.2 * unit;
  const rows = HERO.length;
  const columns = HERO[0].length;
  const bob = Math.sin(now / 280) * 1.6 * unit;
  const left = x - (columns * pixel) / 2;
  const top = y - (rows * pixel) / 2 + bob;
  pen.fillStyle = colour.tiers[1];
  pen.shadowColor = colour.tiers[1];
  pen.shadowBlur = 8 * unit;
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      if (HERO[row][column] === "#") pen.fillRect(left + column * pixel, top + row * pixel, pixel + 0.5, pixel + 0.5);
    }
  }
  pen.shadowBlur = 0;

  const words = shown.mark ? shown.mark.toUpperCase() : shown.state === "confirming" ? "?" : "";
  if (!words) return;
  pen.font = 9 * unit + "px " + colour.display;
  const wide = pen.measureText(words).width + 14 * unit;
  const tall = 18 * unit;
  const above = top - tall - 6 * unit;
  pen.fillStyle = "#0d0e11";
  pen.strokeStyle = colour.tier;
  pen.lineWidth = 1.4 * unit;
  rounded(pen, x - wide / 2, above, wide, tall, 4 * unit);
  pen.fill();
  pen.stroke();
  pen.fillStyle = colour.tier;
  pen.fillText(words, x, above + tall / 2 + unit);
}

// --- the frame ------------------------------------------------------------------

let wasHolding = false;

function frame(now) {
  const level = speechLevel();
  const hold = holding();
  if (hold !== wasHolding) {
    wasHolding = hold;
    // The hold: autobot is speaking, and the ears are closed (DK-24).
    lamp("lamp-hold", hold ? "on" : "");
    lamp("ind-hold", hold ? "hot" : "");
  }
  drawCharacter(now, level);
  if ($("view").hidden) drawMap(now);
  requestAnimationFrame(frame);
}

// --- the switches ---------------------------------------------------------------

function wakeByTouch() {
  // A tap on the monitor is a wake without the word, while the microphone is on (DK-14).
  if (capture) send({ event: "tap" });
  else notice("Turn the microphone on first: the switch under the screen.");
}

function start() {
  for (let index = 0; index < METER_SEGMENTS; index += 1) {
    meter.append(el("span", index >= METER_SEGMENTS - 2 ? "peak" : index >= METER_SEGMENTS - 5 ? "high" : ""));
  }

  // Any touch lets the deck speak: Chrome plays nothing before one.
  document.addEventListener("pointerdown", wakeAudio, { capture: true, passive: true });
  document.addEventListener("keydown", wakeAudio, { capture: true, passive: true });

  micSwitch.addEventListener("click", () => (capture ? micOff() : micOn()));
  tube.addEventListener("click", wakeByTouch);
  tube.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    wakeByTouch();
  });

  // The calculator folds to its indicator row, on a phone (DK-23).
  $("indicators").addEventListener("click", () => {
    const folded = calculator.classList.toggle("folded");
    $("fold").setAttribute("aria-expanded", folded ? "false" : "true");
  });
  $("hud-toggle").addEventListener("click", () => drawer(!projection.classList.contains("hud-open")));
  // Home: whatever runs ends, and the projection goes back to the map.
  $("home").addEventListener("click", () => {
    send({ event: "home" });
    drawer(false);
  });
  $("stage").addEventListener("click", () => drawer(false));

  // Capture runs only while the page is visible (DK-14).
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) micOff();
  });
  window.addEventListener("pagehide", micOff);

  drawMic();
  drawState();
  drawPersona();
  lamp("ind-link", "bad");
  connect();
  requestAnimationFrame(frame);
}

start();
