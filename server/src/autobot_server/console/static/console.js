// The console's page. It draws what the console's dispatch answers, and
// decides nothing: every refusal, mark and explanation comes from the
// answer (IC-23). Nothing is loaded from outside the console (IC-3), and
// every text is set as text, never as markup.

"use strict";

const token = document.querySelector('meta[name="console-token"]').content;
const screenBox = document.getElementById("screen");
const messageBox = document.getElementById("message");
const nav = document.getElementById("nav");

const SCREENS = [
  ["profiles", "Profiles"],
  ["status", "Status"],
  ["models", "Models"],
  ["service", "Ollama service"],
  ["parameters", "Parameters"],
  ["stt", "Speech-to-text"],
  ["prompts", "Prompts"],
  ["playground", "Playground"],
  ["evaluation", "Evaluation"],
  ["voices", "Mother: voice"],
];
// The Status screen is read again this often while it is open, in ms.
const STATUS_EVERY = 5000;

let current = "";
let statusTimer = null;
let pulling = null;
// The request a trial or an evaluation runs in; aborting it is the Stop.
let running = null;
// The Playground's conversation: in this page's memory, and nowhere else.
let conversation = [];

// --- small helpers ---------------------------------------------------------

function el(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name === "class") node.className = value;
    else if (name === "onclick") node.addEventListener("click", value);
    else if (value === true) node.setAttribute(name, "");
    else node.setAttribute(name, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function say(text, bad) {
  messageBox.textContent = text || "";
  messageBox.className = bad ? "bad" : "";
}

function shown(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (value === true) return "on";
  if (value === false) return "off";
  return String(value);
}

function lines(items, kind) {
  if (!items || !items.length) return null;
  return el("ul", { class: "lines " + (kind || "") }, items.map((item) => el("li", {}, item)));
}

function table(headings, rows) {
  return el(
    "div",
    { class: "scroll" },
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, headings.map((heading) => el("th", {}, heading)))),
      el("tbody", {}, rows)
    )
  );
}

async function read(response) {
  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = { error: "the console answered something that is not JSON" };
  }
  if (!response.ok) throw new Error(data.error || "the console answered " + response.status);
  return data;
}

async function get(path) {
  return read(await fetch(path, { credentials: "same-origin" }));
}

function postRequest(path, body, signal) {
  return fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Console-Token": token },
    body: JSON.stringify(body || {}),
    signal,
  });
}

async function post(path, body) {
  return read(await postRequest(path, body));
}

async function act(work, done) {
  say("working…");
  try {
    const answer = await work();
    say(done || "");
    return answer;
  } catch (error) {
    say(error.message, true);
    return null;
  }
}

// --- navigation ------------------------------------------------------------

const DRAW = {
  profiles: drawProfiles,
  status: drawStatus,
  models: drawModels,
  service: drawService,
  parameters: drawParameters,
  stt: drawSpeech,
  prompts: drawPrompts,
  playground: drawPlayground,
  evaluation: drawEvaluation,
  voices: drawVoices,
};

function drawNav() {
  nav.replaceChildren(
    ...SCREENS.map(([name, title]) =>
      el(
        "button",
        { type: "button", "aria-current": name === current ? "page" : false, onclick: () => open(name) },
        title
      )
    )
  );
}

async function open(name) {
  // Leaving a screen stops what it was running, and gives back a hold.
  if (running) running.abort();
  if (current === "playground" && name !== "playground") {
    post("/api/playground/leave").catch(() => {});
  }
  current = name;
  history.replaceState(null, "", "#" + name);
  if (statusTimer) clearInterval(statusTimer);
  statusTimer = null;
  drawNav();
  const data = await act(() => get("/api/" + name));
  if (data && current === name) DRAW[name](data);
  if (name === "status") {
    statusTimer = setInterval(async () => {
      try {
        const fresh = await get("/api/status");
        if (current === "status") drawStatus(fresh);
      } catch (error) {
        say(error.message, true);
      }
    }, STATUS_EVERY);
  }
}

function draw(title, ...parts) {
  screenBox.replaceChildren(el("h2", {}, title), ...parts.flat().filter(Boolean));
}

// --- Profiles --------------------------------------------------------------

function drawProfiles(data) {
  const copyName = el("input", { type: "text", placeholder: "name of the copy", "aria-label": "Name of the copy" });
  const rows = data.profiles.map((profile) =>
    el(
      "tr",
      {},
      el(
        "td",
        {},
        profile.name,
        " ",
        profile.installed && el("span", { class: "tag installed" }, "installed"),
        profile.previous && el("span", { class: "tag previous" }, "previous"),
        profile.candidate && el("span", { class: "tag candidate" }, "candidate")
      ),
      el("td", {}, profile.model),
      el("td", {}, profile.context),
      el("td", {}, profile.stt_model),
      el("td", {}, profile.has_report ? "yes" : "no"),
      el("td", {}, lines(profile.complaints, "bad"), lines(profile.marks, "warn")),
      el(
        "td",
        {},
        el(
          "button",
          {
            type: "button",
            onclick: async () => {
              const answer = await act(
                () => post("/api/profiles/copy", { source: profile.name, name: copyName.value }),
                "copied; the copy is the candidate"
              );
              if (answer) drawProfiles(answer);
            },
          },
          "Copy"
        ),
        " ",
        el(
          "button",
          {
            type: "button",
            disabled: profile.candidate,
            onclick: async () => {
              const answer = await act(() => post("/api/profiles/candidate", { name: profile.name }));
              if (answer) drawProfiles(answer);
            },
          },
          "Make candidate"
        )
      )
    )
  );
  const confirmBox = el("div", {});
  draw(
    "Profiles",
    el("p", { class: "note" }, "The server runs: ", data.running, ". KV cache type: ", data.cache_type, "."),
    data.can_make_first &&
      el(
        "div",
        { class: "row" },
        el(
          "button",
          {
            type: "button",
            class: "primary",
            onclick: async () => {
              const answer = await act(() => post("/api/profiles/new"), "made the first profile, as the candidate");
              if (answer) drawProfiles(answer);
            },
          },
          "New from current settings"
        ),
        el(
          "span",
          { class: "note" },
          "model ",
          shown(data.server_settings.model),
          ", context ",
          data.server_settings.context,
          ", speech ",
          data.server_settings.stt_model
        )
      ),
    data.profiles.length > 0 &&
      table(["Profile", "Model", "Context", "Speech model", "Report", "Refusals and marks", ""], rows),
    data.profiles.length > 0 && el("div", { class: "row" }, el("label", {}, "Copy as ", copyName)),
    el(
      "div",
      { class: "row" },
      el(
        "button",
        { type: "button", disabled: !data.can_install, onclick: () => askConfirm("install", confirmBox) },
        "Install the candidate…"
      ),
      el(
        "button",
        { type: "button", disabled: !data.can_revert, onclick: () => askConfirm("revert", confirmBox) },
        "Revert…"
      )
    ),
    confirmBox
  );
}

function reportCells(report) {
  if (!report) return [el("td", { colspan: "6" }, "no report")];
  const routed = report.route.seconds || {};
  const first = report.chat.first_token_seconds || {};
  return [
    el("td", {}, shown(report.route.accuracy)),
    el("td", {}, shown(report.route.exact)),
    el("td", {}, shown(report.route.json_validity), " / ", shown(report.chat.json_validity)),
    el(
      "td",
      { class: report.route.within_budget ? "good" : "bad" },
      shown(routed.median), " / ", shown(routed.p95), " / ", shown(routed.max), " s"
    ),
    el("td", { class: report.chat.within_budget ? "good" : "bad" }, shown(first.median), " / ", shown(first.p95), " s"),
    el(
      "td",
      {},
      report.stt ? shown(report.stt.word_error_rate) + ", " + shown((report.stt.seconds || {}).median) + " s" : "not measured"
    ),
  ];
}

async function askConfirm(action, box) {
  const data = await act(() => get("/api/profiles/confirmation?action=" + action));
  if (!data) return;
  box.replaceChildren(
    el(
      "div",
      { class: "panel" },
      el("h3", {}, action === "install" ? "Install " + shown(data.target) : "Revert to " + (data.target || "no profile")),
      table(
        ["", "Right agent", "Agent, mode, parameters", "JSON validity (route / chat)", "Route median / p95 / max", "Chat first token median / p95", "Speech: word error rate, median"],
        [
          el("tr", {}, el("th", {}, data.target || "the [server] settings"), reportCells(data.reports.target)),
          el("tr", {}, el("th", {}, "installed: " + (data.installed || "none")), reportCells(data.reports.installed)),
        ]
      ),
      el("p", { class: "note" }, data.criterion),
      lines(data.lines, "warn"),
      lines(data.marks, "warn"),
      lines(data.complaints, "bad"),
      el(
        "div",
        { class: "row" },
        el(
          "button",
          {
            type: "button",
            class: "primary",
            disabled: !data.can_confirm,
            onclick: async () => {
              const answer = await act(() => post("/api/profiles/" + action));
              if (!answer) return;
              await open("profiles");
              say(
                answer.warning ||
                  "done: installed " + (answer.installed || "no profile") + "; reloaded " + (answer.reloaded.join(", ") || "nothing"),
                Boolean(answer.warning)
              );
            },
          },
          "Confirm"
        ),
        el("button", { type: "button", onclick: () => box.replaceChildren() }, "Cancel")
      )
    )
  );
}

// --- Status ----------------------------------------------------------------

function drawStatus(data) {
  const server = data.server;
  draw(
    "Status",
    el(
      "p",
      { class: server.up ? "good" : "bad" },
      server.up
        ? "server up: version " + server.version + ", contract " + server.contract + ", context " + shown(server.context)
        : "server: " + server.error
    ),
    data.hold && el("p", { class: "warn" }, "hold: ", data.hold),
    el(
      "p",
      {},
      "installed: ", shown(data.installed), " · previous: ", shown(data.previous), " · candidate: ", shown(data.candidate)
    ),
    data.jobs.length > 0 &&
      table(
        ["Job", "Ready", "Model", "Reason"],
        data.jobs.map((job) =>
          el(
            "tr",
            {},
            el("td", { class: job.panel || "" }, job.title ? job.title + " (" + job.name + ")" : job.name),
            el("td", { class: job.ready ? "good" : "bad" }, job.ready ? "ready" : "not ready"),
            el("td", {}, job.model),
            el("td", {}, job.reason)
          )
        )
      ),
    el("h3", {}, "Loaded in Ollama"),
    data.runtime_error
      ? el("p", { class: "bad" }, data.runtime_error)
      : data.loaded.length
        ? table(["Model", "VRAM"], data.loaded.map((model) => el("tr", {}, el("td", {}, model.name), el("td", {}, model.vram_mib + " MiB"))))
        : el("p", { class: "note" }, "nothing is loaded"),
    data.gpu && el("h3", {}, "The card"),
    data.gpu && el("p", {}, "used ", data.gpu.used_mib, " MiB · free ", data.gpu.free_mib, " MiB"),
    data.budget.length > 0 &&
      table(["Budget (IS-10)", "MiB"], data.budget.map((part) => el("tr", {}, el("td", {}, part.part), el("td", {}, part.mib)))),
    el("p", { class: "note" }, "Open at ", data.address)
  );
}

// --- Models ----------------------------------------------------------------

function drawModels(data) {
  const tag = el("input", { type: "text", placeholder: "qwen3:8b", "aria-label": "Model tag to pull" });
  const progressBox = el("div", {});
  draw(
    "Models",
    el("p", { class: "note" }, "Judged for ", data.judged_for, ": context ", data.context, " at ", data.cache_type, "."),
    data.error && el("p", { class: "bad" }, data.error),
    data.models.length > 0 &&
      table(
        ["Model", "On disk", "Family", "Parameters", "Quantisation", "Fits the budget", "To remove (run it yourself)"],
        data.models.map((model) =>
          el(
            "tr",
            {},
            el("td", {}, model.name, " ", model.in_use && el("span", { class: "tag candidate" }, "in use")),
            el("td", {}, model.size_mib + " MiB"),
            el("td", {}, shown(model.family)),
            el("td", {}, shown(model.parameter_size)),
            el("td", {}, shown(model.quantization)),
            el("td", { class: model.fits ? "good" : "bad" }, model.fits ? "fits" : "does not fit"),
            el("td", {}, el("code", {}, model.remove_command))
          )
        )
      ),
    el("h3", {}, "Pull a model"),
    el(
      "div",
      { class: "row" },
      el("label", {}, "Tag ", tag),
      el("button", { type: "button", class: "primary", onclick: () => startPull(tag.value.trim(), progressBox) }, "Pull"),
      el(
        "button",
        {
          type: "button",
          onclick: () => {
            if (pulling) pulling.abort();
          },
        },
        "Cancel"
      )
    ),
    progressBox,
    el("p", { class: "note" }, data.note)
  );
}

async function startPull(tag, box) {
  if (pulling) pulling.abort();
  pulling = new AbortController();
  const controller = pulling;
  const head = el("p", {}, tag, ": asking Ollama…");
  const bar = el("progress", { max: "1", value: "0" });
  const state = el("p", { class: "note" }, "");
  box.replaceChildren(head, bar, state);
  say("");
  try {
    const response = await postRequest("/api/models/pull", { tag }, controller.signal);
    if (!response.ok) {
      await read(response);
      return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffered = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffered += decoder.decode(value, { stream: true });
      let end;
      while ((end = buffered.indexOf("\n\n")) >= 0) {
        const block = buffered.slice(0, end);
        buffered = buffered.slice(end + 2);
        const name = (block.match(/^event: (.*)$/m) || [])[1];
        const data = JSON.parse((block.match(/^data: (.*)$/m) || [])[1] || "{}");
        if (name === "progress") {
          const size = data.total_bytes ? Math.round(data.total_bytes / 1048576) + " MiB" : "size not yet known";
          head.textContent = data.tag + ": " + size;
          bar.max = data.total_bytes || 1;
          bar.value = data.completed_bytes || 0;
          state.textContent = data.status;
        } else if (name === "error") {
          say(data.error, true);
        } else if (name === "done") {
          state.textContent = "done";
          open("models");
        }
      }
    }
  } catch (error) {
    if (controller.signal.aborted) state.textContent = "cancelled";
    else say(error.message, true);
  } finally {
    if (pulling === controller) pulling = null;
  }
}

// --- Ollama service --------------------------------------------------------

function drawService(data) {
  draw(
    "Ollama service",
    data.error && el("p", { class: "bad" }, data.error),
    el("p", {}, "state: ", shown(data.active_state), " · unit: ", shown(data.fragment_path)),
    el("p", {}, "KV cache type: ", data.cache_type, data.cache_type_set ? "" : " (not set in the unit: Ollama's default)"),
    table(
      ["Environment", "Value"],
      Object.entries(data.environment).map(([name, value]) => el("tr", {}, el("td", {}, name), el("td", {}, value)))
    ),
    el("h3", {}, "To change it (run these yourself)"),
    data.commands.map((command) => el("pre", {}, command)),
    el("p", { class: "note" }, data.note)
  );
}

// --- the editors -----------------------------------------------------------

function editorHead(data) {
  return [
    el("p", {}, "Profile: ", data.profile, data.editable ? "" : " (read-only)"),
    !data.editable && data.why_not && el("p", { class: "warn" }, data.why_not),
    lines(data.complaints, "bad"),
    lines(data.marks, "warn"),
  ];
}

// An input for one value; `fields` collects how to read each back.
function input(fields, field, kind, value, editable, optional, marked) {
  if (!editable || !field) return el("span", { class: marked ? "marked" : "" }, shown(value));
  let node;
  if (kind === "boolean") {
    node = el("input", { type: "checkbox", checked: value === true, "aria-label": field });
    fields[field] = () => node.checked;
  } else if (kind === "long text") {
    node = el("textarea", { "aria-label": field }, value || "");
    fields[field] = () => node.value;
  } else {
    const number = kind === "integer" || kind === "number";
    node = el("input", {
      type: number ? "number" : "text",
      step: kind === "number" ? "any" : kind === "integer" ? "1" : false,
      value: value === null || value === undefined ? "" : String(value),
      class: marked ? "marked" : "",
      "aria-label": field,
    });
    fields[field] = () => {
      const text = node.value.trim();
      if (!number) return text;
      if (text === "") return optional ? null : undefined;
      return kind === "integer" ? parseInt(text, 10) : parseFloat(text);
    };
  }
  return node;
}

function collect(fields) {
  const values = {};
  for (const [field, readValue] of Object.entries(fields)) {
    const value = readValue();
    if (value !== undefined && !Number.isNaN(value)) values[field] = value;
  }
  return values;
}

function saveButton(path, fields, redraw, editable) {
  return el(
    "div",
    { class: "row" },
    el(
      "button",
      {
        type: "button",
        class: "primary",
        disabled: !editable,
        onclick: async () => {
          const answer = await act(() => post(path, { values: collect(fields) }), "saved to the candidate");
          if (answer) redraw(answer);
        },
      },
      "Save to the candidate"
    )
  );
}

function drawParameters(data) {
  const fields = {};
  const rows = data.rows.map((row) => {
    const perJob = !row.shared && !row.read_only && row.key;
    return el(
      "tr",
      {},
      el("th", {}, row.setting),
      el("td", { class: "words" }, row.words),
      el("td", {}, row.safe_range),
      perJob
        ? el("td", {}, input(fields, row.route_field, row.kind, row.route, row.editable, row.optional, row.route_marked))
        : el("td", { colspan: "2" }, input(fields, row.field, row.kind, row.value, row.editable, false, false)),
      perJob && el("td", {}, input(fields, row.chat_field, row.kind, row.chat, row.editable, row.optional, row.chat_marked)),
      el("td", {}, row.recommended_route),
      el("td", {}, row.recommended_chat),
      el("td", {}, shown(row.model_default)),
      el("td", {}, perJob ? shown(row.today_route) + " / " + shown(row.today_chat) : shown(row.today)),
      el("td", {}, row.takes_effect)
    );
  });
  draw(
    "Parameters",
    editorHead(data),
    data.defaults_error && el("p", { class: "bad" }, data.defaults_error),
    table(
      ["Setting", "What it does", "Safe range", "Routing", "Chat", "Recommended for routing", "Recommended for chat", "Model's own default", "Server today (routing / chat)", "Takes effect"],
      rows
    ),
    saveButton("/api/parameters", fields, drawParameters, data.editable),
    el("h3", {}, "Fixed by the contract"),
    table(
      ["Setting", "What it does", ""],
      data.fixed.map((row) => el("tr", {}, el("th", {}, row.setting), el("td", { class: "words" }, row.words), el("td", {}, row.safe_range)))
    ),
    el("p", { class: "note" }, data.note)
  );
}

function drawSpeech(data) {
  const fields = {};
  draw(
    "Speech-to-text",
    editorHead(data),
    table(
      ["Setting", "What it does", "Safe range", "Value", "Recommended", "Server today", "Takes effect"],
      data.rows.map((row) =>
        el(
          "tr",
          {},
          el("th", {}, row.setting),
          el("td", { class: "words" }, row.words),
          el("td", {}, row.safe_range),
          el("td", {}, input(fields, row.field, row.kind, row.value, row.editable, false, row.marked)),
          el("td", {}, row.recommended),
          el("td", {}, shown(row.today)),
          el("td", {}, row.takes_effect)
        )
      )
    ),
    saveButton("/api/stt", fields, drawSpeech, data.editable),
    el("p", { class: "note" }, data.note)
  );
}

function drawPrompts(data) {
  const routePrompt = el("textarea", { "aria-label": "Route prompt", readonly: !data.editable }, data.route_prompt);
  const formatText = el("textarea", { "aria-label": "Chat format text", readonly: !data.editable }, data.format_text);
  const fields = { route_prompt: () => routePrompt.value, format_text: () => formatText.value };
  draw(
    "Prompts",
    editorHead(data),
    el("h3", {}, "Route prompt"),
    routePrompt,
    el("h3", {}, "Chat format text"),
    formatText,
    el("p", { class: "note" }, data.note),
    saveButton("/api/prompts", fields, drawPrompts, data.editable),
    data.nuc_error && el("p", { class: "bad" }, data.nuc_error),
    el("h3", {}, "The route prompt as the model reads it (read-only)"),
    el("pre", {}, data.route_preview),
    el("h3", { class: "display" }, data.core.title),
    el("p", { class: "note" }, data.core.title + "'s system prompt, as the NUC sends it (read-only)"),
    // Her panel is drawn as the answer says, and only where it says so.
    el("pre", { class: data.core.panel || "" }, data.core_prompt),
    el("h3", {}, data.core.title + "'s tools (read-only)"),
    data.core_tools.length ? el("pre", {}, JSON.stringify(data.core_tools, null, 2)) : el("p", { class: "note" }, data.core.title + " has no tools")
  );
}

// --- streams ---------------------------------------------------------------

// Send a request whose answer may be a stream of events. Each event is given
// to `onEvent`; an answer that is not a stream is returned as its JSON.
async function stream(path, body, onEvent) {
  if (running) running.abort();
  const controller = new AbortController();
  running = controller;
  try {
    const response = await postRequest(path, body, controller.signal);
    const type = response.headers.get("Content-Type") || "";
    if (!response.ok || !type.startsWith("text/event-stream")) return await read(response);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffered = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffered += decoder.decode(value, { stream: true });
      let end;
      while ((end = buffered.indexOf("\n\n")) >= 0) {
        const block = buffered.slice(0, end);
        buffered = buffered.slice(end + 2);
        const name = (block.match(/^event: (.*)$/m) || [])[1];
        let data = {};
        try {
          data = JSON.parse((block.match(/^data: (.*)$/m) || [])[1] || "{}");
        } catch (error) {
          data = {};
        }
        onEvent(name, data);
      }
    }
    return null;
  } finally {
    if (running === controller) running = null;
  }
}

// Run a trial; when the answer asks for a confirmation, show its line and a
// button that runs it again, confirmed.
async function confirmed(box, path, body, onEvent, onAnswer) {
  say("working…");
  try {
    const answer = await stream(path, body, onEvent);
    say("");
    if (answer && answer.confirm) {
      box.replaceChildren(
        el(
          "div",
          { class: "panel" },
          el("p", { class: "warn" }, answer.confirm),
          el(
            "div",
            { class: "row" },
            el(
              "button",
              {
                type: "button",
                class: "primary",
                onclick: () => {
                  box.replaceChildren();
                  confirmed(box, path, { ...body, confirmed: true }, onEvent, onAnswer);
                },
              },
              "Run it"
            ),
            el("button", { type: "button", onclick: () => box.replaceChildren() }, "Cancel")
          )
        )
      );
    } else if (answer && onAnswer) {
      onAnswer(answer);
    }
  } catch (error) {
    if (error.name === "AbortError") say("stopped");
    else say(error.message, true);
  }
}

function stopButton() {
  return el(
    "button",
    {
      type: "button",
      onclick: () => {
        if (running) running.abort();
      },
    },
    "Stop"
  );
}

// --- Playground ------------------------------------------------------------

function drawPlayground(data) {
  const which = el(
    "select",
    { "aria-label": "Profile to try" },
    el("option", { value: "installed" }, "installed: " + data.installed + " (" + shown(data.installed_model) + ")"),
    data.candidate && el("option", { value: "candidate" }, "candidate: " + data.candidate + " (" + data.candidate_model + ")")
  );
  const confirmBox = el("div", {});

  // Routing.
  const transcript = el("input", { type: "text", placeholder: "what's the weather tomorrow", "aria-label": "Transcript" });
  const routed = el("div", {});
  const route = () =>
    confirmed(confirmBox, "/api/playground/route", { profile: which.value, transcript: transcript.value }, null, (answer) => {
      routed.replaceChildren(
        table(
          ["Agent", "Mode", "Confidence", "Parameters", "Seconds", "Through"],
          [
            el(
              "tr",
              {},
              el("td", {}, shown(answer.agent)),
              el("td", {}, shown(answer.mode)),
              el("td", {}, shown(answer.confidence)),
              el("td", {}, el("code", {}, JSON.stringify(answer.parameters || {}))),
              el("td", {}, shown(answer.seconds)),
              el("td", {}, shown(answer.through))
            ),
          ]
        )
      );
    });

  // Chat.
  // The chat is with Mother: her panel, as the answer says.
  const said = el("div", { class: data.chat.panel || "" });
  const answering = el("pre", { class: data.chat.panel || "" }, "");
  const figures = el("p", { class: "note" }, "");
  const message = el("textarea", { "aria-label": "Your message", placeholder: "Say something to autobot" });
  const drawConversation = () =>
    said.replaceChildren(
      ...conversation.map((entry) => el("p", {}, el("strong", {}, entry.role + ": "), entry.shown || entry.content))
    );
  const send = () => {
    const text = message.value.trim();
    if (!text) return;
    const messages = conversation.map((entry) => ({ role: entry.role, content: entry.content }));
    messages.push({ role: "user", content: text });
    answering.textContent = "";
    figures.textContent = "";
    confirmed(confirmBox, "/api/playground/chat", { profile: which.value, messages }, (name, event) => {
      if (name === "token") answering.textContent += event.text;
      else if (name === "timing") figures.textContent = "first token after " + event.first_token_seconds + " s";
      else if (name === "error") say(event.error, true);
      else if (name === "result") {
        // Only an answer that reached its end joins the conversation.
        conversation.push({ role: "user", content: text });
        conversation.push({
          role: "assistant",
          content: event.content,
          shown: event.summary + (event.detail.length ? " — " + event.detail.join(" / ") : ""),
        });
        message.value = "";
        answering.textContent = "";
        const tokens = event.tokens || {};
        figures.textContent =
          "first token after " + event.first_token_seconds + " s, done in " + event.total_seconds + " s; tokens: " +
          shown(tokens.prompt) + " prompt, " + shown(tokens.completion) + " completion";
        drawConversation();
      }
    });
  };

  // Dry run.
  const request = el("input", { type: "text", placeholder: "set a timer for ten minutes", "aria-label": "Request" });
  const schema = el("textarea", { "aria-label": "Tool schema", placeholder: "A tool schema as JSON, or empty for Mother's own tools" });
  const calls = el("div", {});
  const dryRun = () => {
    let tools = null;
    if (schema.value.trim()) {
      try {
        tools = JSON.parse(schema.value);
      } catch (error) {
        say("the tool schema is not JSON", true);
        return;
      }
    }
    confirmed(confirmBox, "/api/playground/tools", { profile: which.value, text: request.value, tools }, null, (answer) => {
      calls.replaceChildren(
        el("p", {}, "tools sent: ", answer.tools_sent.join(", ") || "none", " · ", answer.seconds, " s"),
        answer.tool_calls.length
          ? el("pre", {}, JSON.stringify(answer.tool_calls, null, 2))
          : el("p", { class: "note" }, "the model asked for no tool", answer.content ? ": " + answer.content : ""),
        el("p", { class: "note" }, answer.note)
      );
    });
  };

  draw(
    "Playground",
    data.nuc_error && el("p", { class: "bad" }, data.nuc_error),
    el("div", { class: "row" }, el("label", {}, "Try ", which)),
    el("p", { class: "note" }, data.note),
    data.displaces && el("p", { class: "warn" }, "The candidate displaces the installed model: ", data.confirm, "."),
    confirmBox,
    el("h3", {}, "Routing"),
    el("div", { class: "row" }, transcript, el("button", { type: "button", class: "primary", onclick: route }, "Route")),
    routed,
    el("h3", { class: "display" }, data.chat.title),
    el("p", { class: "note" }, "A chat with " + data.chat.title + ", as the NUC would ask her."),
    said,
    answering,
    figures,
    message,
    el(
      "div",
      { class: "row" },
      el("button", { type: "button", class: "primary", onclick: send }, "Send"),
      stopButton(),
      el(
        "button",
        {
          type: "button",
          onclick: () => {
            conversation = [];
            drawConversation();
          },
        },
        "Clear the conversation"
      )
    ),
    el("h3", {}, "Tool-call dry run"),
    el("div", { class: "row" }, request, el("button", { type: "button", class: "primary", onclick: dryRun }, "Dry run"), stopButton()),
    schema,
    el("p", { class: "note" }, data.dry_run_note),
    calls
  );
  drawConversation();
}

// --- Evaluation ------------------------------------------------------------

function spread(values) {
  return shown(values.median) + " / " + shown(values.p95) + " / " + shown(values.max);
}

function drawEvaluation(data) {
  const which = el(
    "select",
    { "aria-label": "Profile to measure" },
    data.profiles.map((profile) =>
      el(
        "option",
        { value: profile.name },
        profile.name + (profile.installed ? " (installed)" : "") + (profile.candidate ? " (candidate)" : "") + (profile.displaces ? " — displaces the installed model" : "")
      )
    )
  );
  const confirmBox = el("div", {});
  const output = el("pre", {}, "");
  const run = () => {
    output.textContent = "";
    confirmed(confirmBox, "/api/evaluation/run", { profile: which.value }, (name, event) => {
      if (name === "line") output.textContent += event.text + "\n";
      else if (name === "done") {
        output.textContent += "(ended with exit status " + event.exit_status + ")\n";
        get("/api/evaluation").then((fresh) => {
          if (current === "evaluation") drawReports(reportsBox, fresh);
        });
      }
    });
  };
  const reportsBox = el("div", {});
  draw(
    "Evaluation",
    data.profiles.length
      ? el(
          "div",
          { class: "row" },
          el("label", {}, "Measure ", which),
          el("button", { type: "button", class: "primary", disabled: data.running, onclick: run }, "Run the evaluation"),
          stopButton()
        )
      : el("p", { class: "note" }, "There is no profile to measure yet: make one on the Profiles screen."),
    data.running && el("p", { class: "warn" }, "An evaluation is running."),
    confirmBox,
    output,
    el("p", { class: "note" }, data.note),
    reportsBox
  );
  drawReports(reportsBox, data);
}

function drawReports(box, data) {
  box.replaceChildren(
    el("h3", {}, "Reports, side by side"),
    el("p", { class: "note" }, data.criterion),
    data.reports.length
      ? table(
          [
            "Report",
            "Right agent",
            "Agent, mode, parameters",
            "JSON validity (route / chat)",
            "Route median / p95 / max (" + data.budgets.route_seconds + " s)",
            "Chat first token median / p95 / max (" + data.budgets.chat_first_token_seconds + " s)",
            "Speech: word error rate",
            "Speech: seconds median / p95 / max",
          ],
          data.reports.map((report) =>
            el(
              "tr",
              { class: report.favoured ? "marked" : "" },
              el(
                "th",
                {},
                report.profile || report.model,
                " ",
                report.favoured && el("span", { class: "tag installed" }, "favoured"),
                el("div", { class: "note" }, report.at)
              ),
              el("td", {}, shown(report.right_agent)),
              el("td", {}, shown(report.exact)),
              el("td", {}, shown(report.route_json_validity), " / ", shown(report.chat_json_validity)),
              el("td", { class: report.route_within_budget ? "good" : "bad" }, spread(report.route_seconds)),
              el("td", { class: report.chat_within_budget ? "good" : "bad" }, spread(report.chat_first_token_seconds)),
              el("td", {}, report.word_error_rate === null ? "not measured" : shown(report.word_error_rate)),
              el("td", {}, report.word_error_rate === null ? "—" : spread(report.stt_seconds))
            )
          )
        )
      : el("p", { class: "note" }, "No report yet.")
  );
}

// --- Mother: voice -----------------------------------------------------------

// Play a WAV the console answers, from this page's memory: nothing is loaded
// from outside, and nothing is kept once it has played.
async function playWav(path, body) {
  const response = await postRequest(path, body);
  if (!response.ok) {
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {};
    }
    throw new Error(data.error || "the console answered " + response.status);
  }
  const url = URL.createObjectURL(await response.blob());
  const audio = new Audio(url);
  audio.addEventListener("ended", () => URL.revokeObjectURL(url));
  await audio.play();
}

function drawVoices(data) {
  const text = el("input", {
    type: "text",
    maxlength: String(data.text_chars),
    placeholder: data.preview_line,
    "aria-label": "Line to speak",
  });
  const redraw = async (work, done) => {
    const fresh = await act(work, done);
    if (fresh && current === "voices") drawVoices(fresh);
  };
  const installed = data.installed;
  const candidate = data.candidate;
  draw(
    data.title + ": voice",
    // The voice in use and the candidate's are hers: her panel, as the answer says.
    el(
      "div",
      { class: installed.panel || "" },
      el("p", {}, "In use: ", installed.voice || "no voice chosen (the NUC speaks with piper)"),
      el("p", {}, "Engine: ", installed.engine || installed.model, " — profile: ", installed.profile)
    ),
    candidate &&
      el(
        "div",
        { class: candidate.panel || "" },
        el("p", {}, "Candidate ", candidate.profile, ": ", candidate.voice || "no voice chosen"),
        el("p", {}, "Engine: ", candidate.model)
      ),
    data.server_error && el("p", { class: "bad" }, data.server_error),
    !data.editable && data.why_not && el("p", { class: "warn" }, data.why_not),
    data.needs_install && el("p", { class: "warn" }, data.needs_install),
    lines(data.complaints, "bad"),
    el("h3", {}, "Voices"),
    el("div", { class: "row" }, el("label", {}, "Line to speak: ", text)),
    table(
      ["Voice", "Time to first audio", "", ""],
      data.voices.map((row) =>
        el(
          "tr",
          {},
          el("td", {}, row.voice, row.installed ? " (in use)" : "", row.chosen ? " (candidate)" : ""),
          el("td", {}, row.measured),
          el(
            "td",
            {},
            el(
              "button",
              {
                type: "button",
                disabled: !row.can_preview,
                onclick: () => act(() => playWav("/api/voices/preview", { voice: row.voice, text: text.value })),
              },
              "Preview"
            )
          ),
          el(
            "td",
            {},
            el(
              "button",
              {
                type: "button",
                disabled: !data.editable || row.chosen,
                onclick: () => redraw(() => post("/api/voices/choose", { voice: row.voice }), "chosen for the candidate"),
              },
              "Choose"
            )
          )
        )
      )
    ),
    el("h3", {}, "Listening check"),
    el("p", { class: "note" }, data.check_rule),
    data.listening &&
      el(
        "p",
        { class: data.listening.passed ? "good" : "bad" },
        "Last check: preferred in ", data.listening.preferred, " of ", data.listening.pairs,
        data.listening.passed ? ": passed" : ": not passed"
      ),
    el(
      "div",
      { class: "row" },
      el(
        "button",
        { type: "button", onclick: () => redraw(() => post("/api/voices/check/start")) },
        data.check ? "Start again" : "Start the check"
      )
    ),
    data.check &&
      table(
        ["Pair", "Sentence", "First", "Second"],
        data.check.pairs.map((pair) =>
          el(
            "tr",
            {},
            el("td", {}, pair.pair, pair.answered ? " (answered)" : ""),
            el("td", {}, pair.text),
            // Two unlabelled clips: the page is not told which voice is which.
            pair.clips.map((id) =>
              el(
                "td",
                {},
                el(
                  "button",
                  { type: "button", onclick: () => act(() => playWav("/api/voices/check/audio", { id })) },
                  "Listen"
                ),
                " ",
                el(
                  "button",
                  {
                    type: "button",
                    onclick: () => redraw(() => post("/api/voices/check/answer", { pair: pair.pair, id })),
                  },
                  "Prefer this"
                )
              )
            )
          )
        )
      ),
    el("h3", {}, "The two settings"),
    table(
      ["Setting", "What it does", "Safe range", "Recommended", "Takes effect"],
      data.explanations.map((row) =>
        el(
          "tr",
          {},
          el("td", {}, row.setting),
          el("td", {}, row.words),
          el("td", {}, row.safe_range),
          el("td", {}, row.recommended_route),
          el("td", {}, row.takes_effect)
        )
      )
    ),
    el("p", { class: "note" }, data.note)
  );
}

// The screen named after the `#` is opened, so a screen can be bookmarked.
const named = location.hash.slice(1);
open(Object.hasOwn(DRAW, named) ? named : "profiles");
