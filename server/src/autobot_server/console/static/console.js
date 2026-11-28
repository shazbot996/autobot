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
];
// The Status screen is read again this often while it is open, in ms.
const STATUS_EVERY = 5000;

let current = "";
let statusTimer = null;
let pulling = null;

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
            el("td", {}, job.name),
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
    el("h3", {}, "The core agent's system prompt, as the NUC sends it (read-only)"),
    el("pre", {}, data.core_prompt),
    el("h3", {}, "The core agent's tools (read-only)"),
    data.core_tools.length ? el("pre", {}, JSON.stringify(data.core_tools, null, 2)) : el("p", { class: "note" }, "the core agent has no tools")
  );
}

// The screen named after the `#` is opened, so a screen can be bookmarked.
const named = location.hash.slice(1);
open(Object.hasOwn(DRAW, named) ? named : "profiles");
