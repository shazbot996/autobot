/* The kitchen pages' one script: the core, the planner on a phone and the
   display on the Pixel Tablet (KW-1). No framework, no build step, no import.

   The page draws what the kitchen API returned and asks for what it offers
   (KW-7). It computes no rule of the domain: who is home, the lists, the
   alternatives, every check, the lock rule and the dates of a week are the
   store's, read from a response. A write the store refuses is drawn as
   refused, in the store's words (KW-8). The page reaches the kitchen API and
   the kitchen's event stream on the NUC and nothing else, and plays nothing
   but the timer tone (KW-24). */
(function () {
  'use strict';

  // ------------------------------------------------------------ the shell

  const DISPLAY = document.body.dataset.surface === 'display';
  const app = document.getElementById('app');
  const bar = document.getElementById('bar');
  const strip = document.getElementById('timers');
  const sheetRoot = document.getElementById('sheet-root');
  const toastLine = document.getElementById('toast');
  const timerAlert = document.getElementById('timer-alert');
  const reconnecting = document.getElementById('reconnecting');

  // The choices of the documents' fields, as the store names them.
  const EFFORTS = ['quick', 'normal', 'project'];
  const LEVELS = ['out', 'low', '1/4', 'half', '3/4', 'full'];
  const TRACKINGS = ['level', 'count'];
  const WEEK_DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
  const DAY_KEYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
  const RECIPE_SOURCES = ['family', 'experiment'];
  const PRESENCE_KINDS = [
    ['away_range', 'Away between two dates'],
    ['recurring', 'Alternate weeks'],
    ['default_home', 'Usually home, or usually away'],
  ];
  const KIND_WORDS = {
    cook: 'Cooking',
    leftovers: 'Leftovers',
    eat_out: 'Eating out',
    not_home: 'Nobody home',
  };

  // ------------------------------------------------------------ DOM helpers

  function append(node, children) {
    children.forEach(function (child) {
      if (child === null || child === undefined || child === false) return;
      if (Array.isArray(child)) append(node, child);
      else if (child instanceof Node) node.appendChild(child);
      else node.appendChild(document.createTextNode(String(child)));
    });
    return node;
  }

  // h('p', {class: 'k-small'}, 'text', node, [nodes]): one element. Text is
  // always a text node; `on<event>` is a listener, never an attribute (CSP).
  function h(tag, attrs) {
    const node = document.createElement(tag);
    const given = attrs || {};
    append(node, Array.prototype.slice.call(arguments, 2));
    Object.keys(given).forEach(function (name) {
      const value = given[name];
      if (value === null || value === undefined || value === false) return;
      if (name === 'class') node.className = value;
      else if (name === 'value') node.value = value;
      else if (name === 'checked') node.checked = true;
      else if (name.slice(0, 2) === 'on') node.addEventListener(name.slice(2), value);
      else node.setAttribute(name, value === true ? '' : String(value));
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  // A secondary button; `tap` is given the button, the control that asked.
  function button(label, attrs, tap) {
    const node = h('button', Object.assign({ type: 'button', class: 'k-button' }, attrs), label);
    if (tap) node.addEventListener('click', function () { tap(node); });
    return node;
  }

  function link(label, href, cls) {
    return h('a', { class: cls || 'k-button', href: href }, label);
  }

  let fieldCount = 0;

  // A field: its label above, tied to the control with `for`.
  function field(label, control) {
    if (!control.id) {
      fieldCount += 1;
      control.id = 'k-field-' + fieldCount;
    }
    return h('div', { class: 'k-field' }, h('label', { for: control.id }, label), control);
  }

  function select(options, value, attrs) {
    const node = h('select', attrs, options.map(function (option) {
      const pair = Array.isArray(option) ? option : [option, option];
      return h('option', { value: pair[0] }, pair[1]);
    }));
    node.value = value === null || value === undefined ? '' : String(value);
    return node;
  }

  // A check box with its words, drawn as a list line.
  function checkLine(label, checked, change) {
    const input = h('input', { type: 'checkbox', checked: checked });
    if (change) input.addEventListener('change', function () { change(input.checked); });
    const node = h('div', { class: 'k-list-line' },
      h('label', null, input, h('span', { class: 'k-list-name' }, label)));
    return { node: node, input: input };
  }

  // The SVG namespace, read from the parser so that no address is written here.
  const SVG_NS = document.createRange().createContextualFragment('<svg></svg>').firstChild.namespaceURI;

  function mark(paths, cls, turned) {
    const node = document.createElementNS(SVG_NS, 'svg');
    node.setAttribute('viewBox', '0 0 24 24');
    node.setAttribute('aria-hidden', 'true');
    if (cls) node.setAttribute('class', cls);
    paths.forEach(function (d) {
      const path = document.createElementNS(SVG_NS, 'path');
      path.setAttribute('d', d);
      if (turned) path.setAttribute('transform', 'rotate(180 12 12)');
      node.appendChild(path);
    });
    return node;
  }

  function lockMark() {
    return mark(['M6 11h12v9H6z', 'M8 11V8a4 4 0 0 1 8 0v3'], 'k-lock');
  }

  function thumbMark(down) {
    return mark(['M7 11v9H4v-9z', 'M7 11l4-7a2 2 0 0 1 3 2l-1 4h5a2 2 0 0 1 2 2l-1 6a2 2 0 0 1-2 2H7'],
      null, down);
  }

  function motherMark() {
    return h('span', { class: 'k-mother' }, 'Mother');
  }

  // ------------------------------------------------------------ words

  function asDate(iso) {
    return new Date(iso + 'T12:00:00');
  }

  function dayLine(iso) {
    return asDate(iso).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
  }

  function longDay(iso) {
    return asDate(iso).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  }

  function weekday(iso, form) {
    return asDate(iso).toLocaleDateString(undefined, { weekday: form || 'short' });
  }

  function dayKey(iso) {
    return DAY_KEYS[asDate(iso).getDay()];
  }

  function num(value) {
    return typeof value === 'number' ? String(Math.round(value * 100) / 100) : String(value);
  }

  function dishWords(slot) {
    if (slot.recipe) return slot.kind === 'leftovers' ? 'Leftovers: ' + slot.recipe : slot.recipe;
    return slot.kind === 'cook' ? 'Not planned yet' : KIND_WORDS[slot.kind] || slot.kind;
  }

  // Who the API says is eating that night, by first name, and the servings.
  function whoLine(view, slot) {
    const names = (view.attendance[slot.date] || []).map(function (name) { return name.split(' ')[0]; });
    const parts = [];
    if (names.length) parts.push(names.join(', '));
    if (slot.servings > 0) parts.push(slot.servings + (slot.servings === 1 ? ' serving' : ' servings'));
    return parts.join(' · ');
  }

  function quantityWords(line) {
    return line.quantities.map(function (quantity) {
      return num(quantity.qty) + (quantity.unit ? ' ' + quantity.unit : '');
    }).join(' + ');
  }

  function lengthWords(seconds) {
    const minutes = Math.floor(seconds / 60);
    const rest = seconds % 60;
    return (minutes ? minutes + ' min' : '') + (minutes && rest ? ' ' : '') + (rest || !minutes ? rest + ' s' : '');
  }

  function clockWords(seconds) {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const two = function (n) { return (n < 10 ? '0' : '') + n; };
    return (hours ? hours + ':' + two(minutes) : String(minutes)) + ':' + two(seconds % 60);
  }

  function unique(words) {
    return words.filter(function (word, index) { return words.indexOf(word) === index; });
  }

  function without(words, word) {
    return words.filter(function (other) { return other !== word; });
  }

  function copy(value) {
    return JSON.parse(JSON.stringify(value));
  }

  // ------------------------------------------------------------ the API

  // What the API answered when it did not do as asked: its one line, the
  // three names of a low-confidence match, and whether the page was stale.
  class Refusal extends Error {
    constructor(status, data) {
      super(data.refused || data.error || 'the kitchen did not answer');
      this.status = status;
      this.refused = this.message;
      this.candidates = Array.isArray(data.candidates) ? data.candidates : null;
      this.stale = data.stale === true;
      this.data = data;
    }
  }

  let writes = 0;

  // The one way out of the page: a path under the kitchen API on the NUC.
  function request(method, path, body) {
    const options = { method: method, headers: {}, cache: 'no-store' };
    if (method === 'POST') {
      options.headers['Content-Type'] = 'application/json';
      // KW-4: the display says which surface it is; who asked is the gate's.
      if (DISPLAY) options.headers['X-Kitchen-Surface'] = 'display';
      options.body = typeof body === 'string' ? body : JSON.stringify(body || {});
    }
    return fetch('/kitchen/api/' + path, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (response.ok) return data;
        throw new Refusal(response.status, data);
      });
    }, function () {
      throw new Refusal(0, {});
    });
  }

  const api = {
    get: function (path) { return request('GET', path); },
    post: function (path, body) {
      writes += 1;
      return request('POST', path, body).then(
        function (data) { wrote(true); return data; },
        function (refusal) { wrote(false); throw refusal; }
      );
    },
  };

  // ------------------------------------------------------------ refusals

  let kept = null; // the refusal to draw again after the screen is redrawn

  function byKey(key) {
    const nodes = document.querySelectorAll('[data-key]');
    for (let i = 0; i < nodes.length; i += 1) {
      if (nodes[i].dataset.key === key) return nodes[i];
    }
    return null;
  }

  // The line goes beneath the control, or beneath the row the control is in.
  function refusalAnchor(control) {
    return control.closest('.k-row, .k-day-card-actions, .k-field-row, .k-step-nav, .k-tiles, ' +
      '.k-attendance-scroll, .k-thumbs, .k-list-line') || control;
  }

  function clearRefusal(control) {
    const anchor = refusalAnchor(control);
    while (anchor.nextElementSibling && anchor.nextElementSibling.dataset.refusal) {
      anchor.nextElementSibling.remove();
    }
  }

  function drawRefusal(control, refusal, retry) {
    let asked = control;
    if (!asked.isConnected && asked.dataset.key) asked = byKey(asked.dataset.key) || asked;
    if (!asked.isConnected) return;
    clearRefusal(asked);
    // KW-8: the store's line, unchanged, where the action was.
    const line = h('p', { class: 'k-refusal', role: 'alert', 'data-refusal': 'line' }, refusal.refused);
    refusalAnchor(asked).after(line);
    if (refusal.candidates && retry) {
      // KW-8: the three names as buttons; a tap repeats the write with one.
      line.after(h('div', { class: 'k-row', 'data-refusal': 'row' },
        refusal.candidates.slice(0, 3).map(function (name) {
          return button(name, null, function () { retry(name); });
        })));
    }
  }

  // Draw a refusal beside the control that asked. The page never retries by
  // itself and never rewords: `retry` runs only on a tap of a candidate.
  function refuse(control, refusal, retry) {
    if (control.dataset.key) kept = { key: control.dataset.key, refusal: refusal, retry: retry };
    drawRefusal(control, refusal, retry);
  }

  // ------------------------------------------------------------ sheet, toast

  let sheet = null;

  function closeSheet() {
    if (!sheet) return;
    const from = sheet.from;
    sheet.node.remove();
    sheet = null;
    if (from && from.isConnected) from.focus();
  }

  function openSheet(title) {
    closeSheet();
    const close = button('Close', null, closeSheet);
    const box = h('div', { class: 'k-sheet', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
      h('h2', { class: 'k-heading' }, title),
      Array.prototype.slice.call(arguments, 1),
      close);
    const node = h('div', { class: 'k-sheet-backdrop' }, box);
    node.addEventListener('click', function (event) {
      if (event.target === node) closeSheet();
    });
    sheet = { node: node, from: document.activeElement };
    sheetRoot.appendChild(node);
    (box.querySelector('button, input, select, textarea') || close).focus();
    return box;
  }

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') closeSheet();
  });

  let toastTimer = null;

  function toast(text, ms) {
    toastLine.textContent = text;
    toastLine.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastLine.hidden = true; }, ms || 4000);
  }

  // ------------------------------------------------------------ the stream

  // KW-7, KW-22: the event stream, reconnecting by itself with a backoff of
  // 1 s doubling to 30 s, and asking for the versions again once it is back.
  const events = (function () {
    const handlers = {};
    let delay = 1000;
    let dropped = false;

    function on(name, handler) {
      (handlers[name] = handlers[name] || []).push(handler);
    }

    function emit(name, data) {
      (handlers[name] || []).forEach(function (handler) { handler(data); });
    }

    function connect() {
      const source = new EventSource('/kitchen/events');
      source.onopen = function () {
        delay = 1000;
        reconnecting.hidden = true;
        if (!dropped) return;
        dropped = false;
        api.get('versions').then(function (versions) { emit('version', versions); }, function () {});
      };
      ['version', 'plan', 'ask'].forEach(function (name) {
        source.addEventListener(name, function (event) {
          let data = null;
          try { data = JSON.parse(event.data); } catch (error) { return; }
          emit(name, data);
        });
      });
      source.onerror = function () {
        source.close();
        dropped = true;
        reconnecting.hidden = false;
        setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30000);
      };
    }

    return { on: on, connect: connect };
  })();

  // ------------------------------------------------------------ screens

  let nav = 0; // raised at every change of screen; a late answer is dropped
  let current = null; // {page, mark}: the open screen and the versions it drew
  let versions = null; // the versions object last received
  let lastVersions = null;
  let held = null; // a version event that came while a write was on its way

  // Put a screen in the application, keeping the focus and a kept refusal.
  function mount(nodes) {
    const active = document.activeElement;
    const key = active && app.contains(active) ? active.dataset.key : null;
    clear(app);
    append(app, [nodes]);
    if (kept) {
      const control = byKey(kept.key);
      if (control) drawRefusal(control, kept.refusal, kept.retry);
    }
    if (key) {
      const again = byKey(key);
      if (again) again.focus();
    }
  }

  function drawFault(error) {
    return h('section', { class: 'k-screen' },
      DISPLAY ? null : header('Kitchen', '#/'),
      h('p', { class: 'k-refusal', role: 'alert' }, error.refused),
      DISPLAY ? null : link('Setup', '#/setup'));
  }

  // Open a screen: `load` reads what it shows, `draw` draws it, and `mark`
  // names the versions it stands on, so that a version event reloads it.
  function open(spec) {
    const token = ++nav;
    const page = { data: null, mark: spec.mark || null };
    page.set = function (data) {
      if (token !== nav) return;
      page.data = data;
      mount(spec.draw(data, page));
    };
    page.reload = function () {
      return spec.load().then(page.set, function (error) {
        if (token === nav) mount(spec.fail ? spec.fail(error, page) : drawFault(error));
      });
    };
    current = { page: page, mark: versions && page.mark ? page.mark(versions) : null };
    page.reload();
    return page;
  }

  // KW-7: on a version event, read again what the open screen shows, when
  // the versions it stands on are not the ones it drew.
  function checkVersions(next) {
    versions = next;
    if (writes) {
      held = next;
      return;
    }
    const page = current && current.page;
    if (!page || !page.mark) return;
    const before = current.mark;
    current.mark = page.mark(next);
    if (before !== null && before !== current.mark) page.reload();
  }

  // After the page's own write: its answer was the fresh document, so the
  // event it caused is taken as drawn and reads nothing a second time.
  function wrote(ok) {
    writes -= 1;
    if (writes) return;
    const seen = held;
    held = null;
    if (!current || !current.page.mark) return;
    if (ok) current.mark = seen ? current.page.mark(seen) : null;
    else if (seen) checkVersions(seen);
  }

  events.on('version', function (next) {
    const text = JSON.stringify(next);
    const first = lastVersions === null;
    if (text === lastVersions) return;
    lastVersions = text;
    checkVersions(next);
    if (DISPLAY && !first) showHeard();
  });

  function collectionsMark(v) {
    return [v.household, v.people, v.ingredients, v.recipes, v.pantry].join('.');
  }

  function weekMark(start) {
    return function (v) {
      return collectionsMark(v) + '.' + (v.weeks ? v.weeks[start] : '');
    };
  }

  function currentMark(v) {
    return collectionsMark(v) + '.' + (v.week ? v.week.start_date + ':' + v.week.version : '');
  }

  // ------------------------------------------------------------ the router

  // The screen is named in the hash, so a reload returns to it (KW-22).
  function hashParts() {
    return location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
  }

  function go(hash) {
    if (location.hash === hash) route();
    else location.hash = hash;
  }

  function route() {
    const parts = hashParts();
    const routes = DISPLAY ? displayRoutes : plannerRoutes;
    const name = Object.prototype.hasOwnProperty.call(routes, parts[0] || '') ? parts[0] || '' : '';
    kept = null;
    closeSheet();
    routes[name](parts.slice(1));
    if (!DISPLAY) window.scrollTo(0, 0);
  }

  // ------------------------------------------------------------ shared drawing

  function header(title, back, small) {
    return h('header', { class: 'k-header' },
      back ? h('a', { class: 'k-back', href: back }, 'Back') : null,
      h('h1', { class: 'k-title' }, title, small ? h('span', { class: 'k-small k-muted' }, ' ' + small) : null));
  }

  function screen() {
    return h('section', { class: 'k-screen' }, Array.prototype.slice.call(arguments));
  }

  const motherDates = new Set(); // slots Mother wrote while this page watched

  // A day card (KW-13, KW-14): the slot as the API gave it.
  function dayCard(view, slot, more) {
    const opts = more || {};
    const mother = opts.mother || motherDates.has(view.start_date + '|' + slot.date);
    return h('article', {
      class: 'k-day-card',
      'data-locked': slot.locked ? 'true' : null,
      'data-awaiting': opts.awaiting ? 'true' : null,
    },
    h('h2', { class: 'k-day-card-head' }, dayLine(slot.date),
      slot.locked ? [lockMark(), h('span', { class: 'k-visually-hidden' }, 'locked')] : null),
    opts.refused
      ? h('p', { class: 'k-refusal', role: 'alert' }, opts.refused)
      : h('p', { class: 'k-day-card-dish' }, opts.awaiting ? '…' : dishWords(slot)),
    h('p', { class: 'k-day-card-meta' }, whoLine(view, slot)),
    slot.rationale && !opts.awaiting
      ? h('p', { class: 'k-day-card-rationale' }, mother ? motherMark() : null, slot.rationale)
      : null,
    opts.lines || null,
    opts.actions ? h('div', { class: 'k-day-card-actions' }, opts.actions) : null);
  }

  // One half of the list, grouped under the categories the API sorted it by.
  function listHalf(title, lines, checks, note) {
    const list = h('div', { class: 'k-list' });
    let category = null;
    lines.forEach(function (line) {
      if (line.category !== category) {
        category = line.category;
        list.appendChild(h('h3', { class: 'k-list-category' }, category));
      }
      list.appendChild(listLine(line, checks));
    });
    return h('section', { class: 'k-card' },
      h('h2', { class: 'k-heading' }, title),
      note ? h('p', { class: 'k-small k-muted' }, note) : null,
      lines.length ? list : h('p', { class: 'k-muted' }, 'Nothing on it.'));
  }

  function listLine(line, checks) {
    const words = [
      h('span', { class: 'k-list-name' }, line.name),
      h('span', { class: 'k-list-qty' }, quantityWords(line)),
    ];
    if (!checks) return h('div', { class: 'k-list-line' }, words);
    // KW-20: a check mark is a reading aid kept in the page, never written.
    const input = h('input', { type: 'checkbox', checked: checks.names.indexOf(line.name) >= 0 });
    input.addEventListener('change', function () {
      checks.names = without(checks.names, line.name);
      if (input.checked) checks.names.push(line.name);
      storeChecks(checks);
    });
    return h('div', { class: 'k-list-line' }, h('label', null, input, words));
  }

  function drawLists(view, checks) {
    return [
      listHalf('Delivery', view.shopping_list.delivery, null,
        DISPLAY ? 'A grocer will connect here someday.' : null),
      listHalf('Produce', view.shopping_list.produce, checks, null),
    ];
  }

  // ------------------------------------------------------------ week writes

  let weekQueue = new Promise(function (ready) { ready(); });

  // One write to the week on the screen. It carries the version the page drew
  // from, so writes go out one after another, each built on the last answer.
  // The answer is the fresh week view; a refusal is drawn and the week read
  // again (KW-8). `body` may be a function of the view, for a write built on it.
  function weekWrite(control, page, action, body, retry) {
    kept = null;
    clearRefusal(control);
    const done = weekQueue.then(function () {
      const view = page.data.view;
      const said = typeof body === 'function' ? body(view) : body;
      return api.post('weeks/' + view.start_date + '/' + action, Object.assign({ version: view.version }, said));
    }).then(function (fresh) {
      page.set(Object.assign({}, page.data, { view: fresh }));
      return fresh;
    }, function (refusal) {
      refuse(control, refusal, retry);
      return page.reload().then(function () { return null; });
    });
    weekQueue = done;
    return done;
  }

  // A write of the week's goals: the whole object, with one change made.
  function goalsWrite(control, page, change) {
    return weekWrite(control, page, 'goals', function (view) {
      const goals = copy(view.week.goals);
      change(goals);
      return { goals: goals };
    });
  }

  // Read a week; one that does not exist yet is made, when that was asked.
  function loadWeek(start, make) {
    return api.get('weeks/' + start).catch(function (error) {
      if (make && error.status === 404 && error.data.start_date) {
        return api.post('weeks', { start_date: error.data.start_date });
      }
      throw error;
    });
  }

  // ============================================================ THE PLANNER

  // ------------------------------------------------------------ home

  function openHome() {
    open({
      load: function () { return api.get('weeks'); },
      draw: function (list) {
        const now = list.weeks.filter(function (week) { return week.start_date === list.current; })[0];
        return screen(
          header('Kitchen'),
          list.current
            ? h('p', { class: 'k-muted' }, 'Week of ' + longDay(list.current) + (now ? ', ' + now.status : ''))
            : null,
          homeEntry('Make my week', 'Who is home, what you fancy, then Mother plans it.', '#/make'),
          homeEntry('Edit the week', 'Set a night yourself, lock it, or change the list.', '#/edit'),
          homeEntry('Setup', 'Household, people, pantry, recipes and the seed.', '#/setup'));
      },
      mark: function (v) { return v.household + '.' + JSON.stringify(v.weeks); },
    });
  }

  function homeEntry(name, line, href) {
    return h('a', { class: 'k-home-entry', href: href }, name, h('span', { class: 'k-small' }, line));
  }

  // ------------------------------------------------------------ setup (KW-12)

  function openSetup(parts) {
    const screens = {
      household: openHousehold,
      people: openPeople,
      person: openPerson,
      pantry: openPantry,
      recipes: openRecipes,
      recipe: openRecipeForm,
      import: openImport,
    };
    if (parts[0] && Object.prototype.hasOwnProperty.call(screens, parts[0])) {
      screens[parts[0]](parts[1]);
      return;
    }
    nav += 1;
    current = null;
    mount(screen(
      header('Setup', '#/'),
      link('Household', '#/setup/household'),
      link('People', '#/setup/people'),
      link('Pantry', '#/setup/pantry'),
      link('Recipes', '#/setup/recipes'),
      link('Import the seed', '#/setup/import')));
  }

  // A save of a form. A refusal is drawn beneath the button; a stale form is
  // read again, as the store asks (KW-5, KW-8).
  function save(control, path, body, page, then, retry) {
    kept = null;
    clearRefusal(control);
    return api.post(path, body).then(then, function (refusal) {
      refuse(control, refusal, retry);
      if (refusal.stale) page.reload();
    });
  }

  function saveButton(label, tap) {
    const node = h('button', { type: 'button', class: 'k-button-primary', 'data-key': 'save' }, label);
    node.addEventListener('click', function () { tap(node); });
    return node;
  }

  // --- household

  function openHousehold() {
    open({ load: function () { return api.get('household'); }, draw: drawHousehold });
  }

  function drawHousehold(data, page) {
    const doc = data.household || { name: '', timezone: '', week_start: 'mon', produce_source: '', owner: '' };
    const name = h('input', { type: 'text', value: doc.name, autocomplete: 'off' });
    const timezone = h('input', { type: 'text', value: doc.timezone, autocomplete: 'off', placeholder: 'America/New_York' });
    const weekStart = select(WEEK_DAYS, doc.week_start);
    const produce = h('input', { type: 'text', value: doc.produce_source, autocomplete: 'off' });
    const owner = h('input', { type: 'text', value: doc.owner, autocomplete: 'off' });
    return screen(
      header('Household', '#/setup'),
      field('Name', name),
      field('Timezone', timezone),
      field('The week starts on', weekStart),
      field('Where the produce comes from', produce),
      field('Owner', owner),
      saveButton('Save', function (control) {
        save(control, 'household', {
          version: data.version,
          household: {
            name: name.value,
            timezone: timezone.value,
            week_start: weekStart.value,
            produce_source: produce.value,
            owner: owner.value,
          },
        }, page, function () {
          toast('Saved');
          page.reload();
        });
      }));
  }

  // --- people

  function openPeople() {
    open({
      load: function () { return api.get('people'); },
      draw: function (data) {
        return screen(
          header('People', '#/setup'),
          data.people.map(function (person) {
            return h('section', { class: 'k-card' },
              h('h2', { class: 'k-lead' }, person.display_name),
              // KW-12: whether a device names them, a yes or a no and no more.
              h('p', { class: 'k-small k-muted' }, 'Has a device: ' + (person.has_device ? 'yes' : 'no')),
              link('Edit', '#/setup/person/' + encodeURIComponent(person.display_name)));
          }),
          link('Add a person', '#/setup/person'));
      },
      mark: function (v) { return String(v.people); },
    });
  }

  function openPerson(name) {
    open({
      load: function () {
        return api.get('people').then(function (data) {
          const found = data.people.filter(function (person) { return person.display_name === name; })[0];
          const draft = found
            ? copy(found)
            : { display_name: '', restrictions: [], dislikes: [], likes: [], presence: [] };
          delete draft.has_device;
          return { version: data.version, draft: draft };
        });
      },
      draw: drawPerson,
    });
  }

  // A tag list of a document: each word with its remove button, and a field
  // that adds one. It reads and writes the list under `key` and nothing else.
  function tagEditor(draft, key, label) {
    const list = h('ul', { class: 'k-tags' });
    const entry = h('input', { type: 'text', autocomplete: 'off' });
    function redraw() {
      clear(list);
      draft[key].forEach(function (word, index) {
        const remove = h('button', { type: 'button', 'aria-label': 'Remove ' + word }, '×');
        remove.addEventListener('click', function () {
          draft[key].splice(index, 1);
          redraw();
        });
        list.appendChild(h('li', null, word, remove));
      });
    }
    function add() {
      const word = entry.value.trim();
      if (!word) return;
      draft[key].push(word);
      entry.value = '';
      redraw();
    }
    entry.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') add();
    });
    redraw();
    return h('div', { class: 'k-stack' },
      h('div', { class: 'k-field-row' }, field(label, entry), button('Add', null, add)),
      list);
  }

  function ruleWords(rule) {
    let words = 'Usually ' + (rule.home ? 'home' : 'away');
    if (rule.kind === 'away_range') words = 'Away from ' + dayLine(rule.from) + ' until ' + dayLine(rule.until);
    if (rule.kind === 'recurring') words = 'Alternate weeks, counted from ' + dayLine(rule.anchor_date);
    return words + (rule.note ? ' (' + rule.note + ')' : '');
  }

  // Presence rules, added one at a time by kind with that kind's fields.
  function presenceEditor(draft) {
    const list = h('div', { class: 'k-list' });
    const fields = h('div', { class: 'k-stack' });
    const kind = select(PRESENCE_KINDS, 'away_range');
    const from = h('input', { type: 'date' });
    const until = h('input', { type: 'date' });
    const anchor = h('input', { type: 'date' });
    const home = select([['true', 'Usually home'], ['false', 'Usually away']], 'true');
    const note = h('input', { type: 'text', autocomplete: 'off' });
    function redrawList() {
      clear(list);
      draft.presence.forEach(function (rule, index) {
        list.appendChild(h('div', { class: 'k-list-line' },
          h('span', { class: 'k-list-name' }, ruleWords(rule)),
          button('Remove', null, function () {
            draft.presence.splice(index, 1);
            redrawList();
          })));
      });
    }
    function redrawFields() {
      clear(fields);
      if (kind.value === 'away_range') append(fields, [field('From', from), field('Until', until)]);
      else if (kind.value === 'recurring') append(fields, [field('A date of a week at home', anchor)]);
      else append(fields, [field('Home', home)]);
      if (kind.value !== 'default_home') fields.appendChild(field('Note (optional)', note));
    }
    function add() {
      const rule = { kind: kind.value };
      if (rule.kind === 'away_range') {
        rule.from = from.value;
        rule.until = until.value;
      } else if (rule.kind === 'recurring') {
        rule.pattern = 'alternate_weeks';
        rule.anchor_date = anchor.value;
      } else {
        rule.home = home.value === 'true';
      }
      if (note.value.trim() && rule.kind !== 'default_home') rule.note = note.value.trim();
      draft.presence.push(rule);
      note.value = '';
      redrawList();
    }
    kind.addEventListener('change', redrawFields);
    redrawList();
    redrawFields();
    return h('section', { class: 'k-card' },
      h('h2', { class: 'k-heading' }, 'Presence'),
      list,
      field('Add a rule', kind),
      fields,
      button('Add rule', null, add));
  }

  function drawPerson(data, page) {
    const draft = data.draft;
    const name = h('input', { type: 'text', value: draft.display_name, autocomplete: 'off' });
    name.addEventListener('input', function () { draft.display_name = name.value; });
    return screen(
      header(draft.display_name || 'Add a person', '#/setup/people'),
      field('Name', name),
      tagEditor(draft, 'restrictions', 'Restrictions'),
      tagEditor(draft, 'dislikes', 'Dislikes'),
      tagEditor(draft, 'likes', 'Likes'),
      presenceEditor(draft),
      saveButton('Save', function (control) {
        save(control, 'people', { version: data.version, person: draft }, page, function () {
          go('#/setup/people');
        });
      }));
  }

  // --- pantry

  function openPantry() {
    open({
      load: function () {
        return Promise.all([api.get('pantry'), api.get('ingredients')]).then(function (answers) {
          return { version: answers[0].version, pantry: answers[0].pantry, ingredients: answers[1].ingredients };
        });
      },
      draw: drawPantry,
      mark: function (v) { return v.pantry + '.' + v.ingredients; },
    });
  }

  function ingredientNames(ingredients) {
    return h('datalist', { id: 'k-ingredient-names' }, ingredients.map(function (item) {
      return h('option', { value: item.canonical_name });
    }));
  }

  // The target's control follows the tracking: a level's name, or a count.
  function targetControls(tracking, target) {
    const choose = select(TRACKINGS, tracking);
    const holder = h('div', { class: 'k-stack' });
    let control = null;
    function redraw(value) {
      control = choose.value === 'count'
        ? h('input', { type: 'number', min: '0', step: '1', inputmode: 'numeric', value: value })
        : select(LEVELS, value);
      clear(holder);
      holder.appendChild(field('Target', control));
    }
    choose.addEventListener('change', function () { redraw(choose.value === 'count' ? '1' : 'half'); });
    redraw(target);
    return {
      nodes: [field('Tracking', choose), holder],
      tracking: function () { return choose.value; },
      target: function () { return choose.value === 'count' ? Number(control.value) : control.value; },
    };
  }

  function observe(control, page, ingredient, level) {
    kept = null;
    clearRefusal(control);
    api.post('pantry/observe', { ingredient: ingredient, level: level }).then(page.reload, function (refusal) {
      // KW-8: a low-confidence name comes back as three; a tap repeats with one.
      refuse(control, refusal, function (name) { observe(control, page, name, level); });
      if (refusal.stale) page.reload();
    });
  }

  function pantryCard(item, data, page) {
    const status = item.status;
    const key = 'pantry:' + item.ingredient + ':';
    let seen = 'Not observed yet';
    if (status.tracked) {
      seen = 'Last seen: ' + status.level;
      if (status.age_days !== null && status.age_days !== undefined) {
        seen += status.age_days === 0 ? ', today' : ', ' + status.age_days + (status.age_days === 1 ? ' day ago' : ' days ago');
      }
      if (status.person) seen += ', by ' + status.person;
    }
    let picker = null;
    if (item.tracking === 'count') {
      const count = h('input', { type: 'number', min: '0', step: '1', inputmode: 'numeric' });
      picker = h('div', { class: 'k-field-row' }, field('How many now', count),
        button('Set', { 'data-key': key + 'count' }, function (control) {
          observe(control, page, item.ingredient, Number(count.value));
        }));
    } else {
      picker = h('div', { class: 'k-row' }, LEVELS.map(function (level) {
        const chip = h('button', {
          type: 'button',
          class: 'k-chip',
          'data-key': key + level,
          'aria-pressed': String(status.level === level),
        }, level);
        chip.addEventListener('click', function () { observe(chip, page, item.ingredient, level); });
        return chip;
      }));
    }
    const target = targetControls(item.tracking, item.target);
    return h('section', { class: 'k-card' },
      h('h2', { class: 'k-lead' }, item.ingredient),
      h('p', { class: 'k-small k-muted' }, seen),
      picker,
      target.nodes,
      button('Save target', { 'data-key': key + 'target' }, function (control) {
        save(control, 'pantry', {
          version: data.version,
          item: {
            ingredient: item.ingredient,
            tracking: target.tracking(),
            target: target.target(),
            observations: item.observations,
          },
        }, page, page.reload);
      }));
  }

  function drawPantry(data, page) {
    const name = h('input', { type: 'text', list: 'k-ingredient-names', autocomplete: 'off' });
    const target = targetControls('level', 'half');
    return screen(
      header('Pantry', '#/setup'),
      ingredientNames(data.ingredients),
      data.pantry.map(function (item) { return pantryCard(item, data, page); }),
      h('section', { class: 'k-card' },
        h('h2', { class: 'k-heading' }, 'Track something new'),
        field('Ingredient', name),
        target.nodes,
        button('Add to the pantry', { 'data-key': 'pantry-add' }, function (control) {
          save(control, 'pantry', {
            version: data.version,
            item: { ingredient: name.value, tracking: target.tracking(), target: target.target() },
          }, page, page.reload);
        })));
  }

  // --- recipes

  function recipeWords(recipe) {
    return [recipe.effort].concat(recipe.cuisine_tags).join(' · ');
  }

  function openRecipes() {
    open({
      load: function () { return api.get('recipes'); },
      draw: function (data) {
        return screen(
          header('Recipes', '#/setup'),
          link('Add a recipe', '#/setup/recipe'),
          data.recipes.map(function (recipe) {
            return h('section', { class: 'k-card' },
              h('h2', { class: 'k-lead' }, recipe.name),
              h('p', { class: 'k-small k-muted' }, recipeWords(recipe)),
              link('Edit and rate', '#/setup/recipe/' + encodeURIComponent(recipe.name)));
          }));
      },
      mark: function (v) { return String(v.recipes); },
    });
  }

  function openRecipeForm(name) {
    open({
      load: function () {
        return Promise.all([api.get('recipes'), api.get('ingredients'), api.get('weeks')]).then(function (answers) {
          const found = answers[0].recipes.filter(function (recipe) { return recipe.name === name; })[0];
          const draft = found ? copy(found) : {
            name: '',
            cuisine_tags: [],
            effort: 'normal',
            servings_base: 4,
            ingredients: [],
            steps: [],
            trigger_tags: [],
            source: 'family',
            ratings: [],
          };
          return {
            version: answers[0].version,
            draft: draft,
            existing: Boolean(found),
            ingredients: answers[1].ingredients,
            week: answers[2].current,
          };
        });
      },
      draw: drawRecipeForm,
    });
  }

  // The rows of a recipe's ingredients: picked from the list, or typed.
  function ingredientRows(draft, state) {
    const rows = h('div', { class: 'k-stack' });
    function redraw() {
      clear(rows);
      draft.ingredients.forEach(function (item, index) {
        const name = h('input', { type: 'text', list: 'k-ingredient-names', value: item.ingredient, autocomplete: 'off' });
        const qty = h('input', { type: 'number', min: '0', step: 'any', inputmode: 'decimal', value: String(item.qty) });
        const unit = h('input', { type: 'text', value: item.unit || '', autocomplete: 'off' });
        name.addEventListener('input', function () {
          item.ingredient = name.value;
          state.typed = item;
        });
        qty.addEventListener('input', function () { item.qty = Number(qty.value); });
        unit.addEventListener('input', function () { item.unit = unit.value; });
        rows.appendChild(h('div', { class: 'k-card' },
          field('Ingredient ' + (index + 1), name),
          h('div', { class: 'k-field-row' }, field('Amount', qty), field('Unit', unit)),
          checkLine('Optional', item.optional, function (checked) { item.optional = checked; }).node,
          button('Remove', null, function () {
            draft.ingredients.splice(index, 1);
            redraw();
          })));
      });
    }
    redraw();
    return [rows, button('Add an ingredient', null, function () {
      draft.ingredients.push({ ingredient: '', qty: 1, unit: '', optional: false });
      redraw();
    })];
  }

  function stepRows(draft) {
    const rows = h('div', { class: 'k-stack' });
    function redraw() {
      clear(rows);
      draft.steps.forEach(function (step, index) {
        const text = h('textarea', { rows: '3', value: step.text });
        const timer = h('input', {
          type: 'number', min: '1', step: '1', inputmode: 'numeric',
          value: step.timer_seconds ? String(step.timer_seconds) : '',
        });
        text.addEventListener('input', function () { step.text = text.value; });
        timer.addEventListener('input', function () {
          if (timer.value === '') delete step.timer_seconds;
          else step.timer_seconds = Number(timer.value);
        });
        rows.appendChild(h('div', { class: 'k-card' },
          field('Step ' + (index + 1), text),
          field('Timer, in seconds (optional)', timer),
          button('Remove', null, function () {
            draft.steps.splice(index, 1);
            redraw();
          })));
      });
    }
    redraw();
    return [rows, button('Add a step', null, function () {
      draft.steps.push({ text: '' });
      redraw();
    })];
  }

  function rate(control, data, page, thumbs) {
    save(control, 'recipes/' + encodeURIComponent(data.draft.name) + '/rating',
      { week: data.week, thumbs: thumbs }, page, function () {
        toast('Rated');
        page.reload();
      });
  }

  function drawRecipeForm(data, page) {
    const draft = data.draft;
    const state = { typed: null };
    const name = h('input', { type: 'text', value: draft.name, autocomplete: 'off' });
    const effort = select(EFFORTS, draft.effort);
    const servings = h('input', { type: 'number', min: '1', step: '1', inputmode: 'numeric', value: String(draft.servings_base) });
    const source = select(RECIPE_SOURCES, draft.source);
    name.addEventListener('input', function () { draft.name = name.value; });
    effort.addEventListener('change', function () { draft.effort = effort.value; });
    servings.addEventListener('input', function () { draft.servings_base = Number(servings.value); });
    source.addEventListener('change', function () { draft.source = source.value; });
    function send(control, path) {
      save(control, path, { version: data.version, recipe: draft }, page, function () {
        go('#/setup/recipes');
      }, function (chosen) {
        // KW-8: the name that was typed becomes the one that was tapped.
        if (state.typed) state.typed.ingredient = chosen;
        send(control, path);
      });
    }
    return screen(
      header(data.existing ? draft.name : 'Add a recipe', '#/setup/recipes'),
      ingredientNames(data.ingredients),
      field('Name', name),
      tagEditor(draft, 'cuisine_tags', 'Cuisine tags'),
      field('Effort', effort),
      field('Serves', servings),
      h('h2', { class: 'k-heading' }, 'Ingredients'),
      ingredientRows(draft, state),
      h('h2', { class: 'k-heading' }, 'Steps'),
      stepRows(draft),
      tagEditor(draft, 'trigger_tags', 'Trigger tags'),
      field('Source', source),
      saveButton('Save', function (control) { send(control, 'recipes'); }),
      data.existing ? null : button('Save as an experiment', { 'data-key': 'experiment' }, function (control) {
        send(control, 'recipes/experiment');
      }),
      data.existing ? h('section', { class: 'k-card' },
        h('h2', { class: 'k-heading' }, 'Rate it'),
        h('p', { class: 'k-small k-muted' }, data.week ? 'For the week of ' + dayLine(data.week) : ''),
        h('div', { class: 'k-row' },
          button('Thumbs up', { 'data-key': 'rate-up' }, function (control) { rate(control, data, page, 'up'); }),
          button('Thumbs down', { 'data-key': 'rate-down' }, function (control) { rate(control, data, page, 'down'); }))) : null);
  }

  // --- import the seed

  function openImport() {
    nav += 1;
    current = null;
    const picker = h('input', { type: 'file', accept: '.json,application/json', 'data-key': 'seed' });
    picker.addEventListener('change', function () {
      const file = picker.files && picker.files[0];
      if (!file) return;
      file.text().then(function (text) { confirmImport(picker, file.name, text); });
    });
    mount(screen(
      header('Import the seed', '#/setup'),
      h('p', null, 'A seed is one JSON file of the household, the people, the ingredients, the recipes and the pantry.'),
      field('The seed file', picker)));
  }

  // KW-12: it replaces what was there, and says so first, in one confirmation.
  function confirmImport(picker, name, text) {
    const yes = h('button', { type: 'button', class: 'k-button-primary' }, 'Replace and import');
    yes.addEventListener('click', function () {
      closeSheet();
      kept = null;
      clearRefusal(picker);
      // The file goes as it was read: the store checks it whole and names
      // the first fault before it writes anything.
      api.post('import', text).then(function () {
        toast('Imported');
        go('#/setup');
      }, function (refusal) {
        refuse(picker, refusal);
      });
    });
    openSheet('Import ' + name + '?',
      h('p', null, 'This replaces everything the kitchen holds now with what is in the file.'),
      yes);
  }

  // ------------------------------------------------------------ make my week (KW-13)

  const WIZARD = ['Who’s home', 'Cuisines', 'Chips, effort', 'Notes'];
  let planRun = null; // the planning turn this page asked for, and what landed
  const planSummaries = {}; // Mother's summary of a planned week, by its start

  function openMake(parts) {
    if (!parts[0]) {
      chooseWeekToMake();
      return;
    }
    const start = parts[0];
    if (parts[1] === 'plan') {
      openPlanRun(start);
      return;
    }
    const step = Math.min(4, Math.max(1, Number(parts[1]) || 1));
    open({
      load: function () { return loadWizard(start); },
      draw: function (data, page) { return drawWizard(data, page, step); },
      mark: weekMark(start),
    });
  }

  // The current week, or the next when the current one is accepted. Both
  // dates are the API's.
  function chooseWeekToMake() {
    const token = ++nav;
    current = null;
    api.get('weeks').then(function (list) {
      const now = list.weeks.filter(function (week) { return week.start_date === list.current; })[0];
      const start = now && now.status === 'accepted' ? list.next : list.current;
      // With no household there is no week: ask, and draw the API's line.
      if (!start) return api.get('weeks/current');
      if (token === nav) location.replace('#/make/' + start + '/1');
      return null;
    }).catch(function (error) {
      if (token === nav) mount(drawFault(error));
    });
  }

  function loadWizard(start) {
    return loadWeek(start, true).then(function (view) {
      return Promise.all([
        api.get('recipes'),
        // "Remembered from last week" is read from last week, when there is one.
        api.get('weeks/' + view.previous).catch(function () { return null; }),
      ]).then(function (answers) {
        return { view: view, recipes: answers[0].recipes, previous: answers[1] };
      });
    });
  }

  function drawWizard(data, page, step) {
    const view = data.view;
    const base = '#/make/' + view.start_date + '/';
    const body = [drawWho, drawCuisines, drawChips, drawNotes][step - 1](data, page, base);
    return screen(
      header('Make my week', step > 1 ? base + (step - 1) : '#/'),
      h('p', { class: 'k-small k-muted' }, 'Week of ' + longDay(view.start_date)),
      h('ol', { class: 'k-steps' }, WIZARD.map(function (name, index) {
        return h('li', {
          'aria-current': index + 1 === step ? 'step' : null,
          'data-done': index + 1 < step ? 'true' : null,
        }, name);
      })),
      body);
  }

  function nextButton(tap) {
    const node = h('button', { type: 'button', class: 'k-button-primary', 'data-key': 'next' }, 'Next');
    node.addEventListener('click', function () { tap(node); });
    return node;
  }

  // Screen 1: who is home, as the API says; a tap asks for the opposite of
  // what is shown, and a date's head asks for nobody home, or for cooking.
  function drawWho(data, page, base) {
    const view = data.view;
    const slots = view.week.slots;
    const head = h('tr', null, h('td', null), slots.map(function (slot) {
      const out = slot.kind === 'not_home';
      const tap = h('button', {
        type: 'button',
        'data-key': 'night:' + slot.date,
        'aria-pressed': String(out),
        'aria-label': longDay(slot.date) + ': ' + (KIND_WORDS[slot.kind] || slot.kind),
      }, h('span', null, weekday(slot.date)), h('span', null, out ? 'out' : String(asDate(slot.date).getDate())));
      tap.addEventListener('click', function () {
        weekWrite(tap, page, 'slot', { date: slot.date, kind: out ? 'cook' : 'not_home' });
      });
      return h('th', { scope: 'col', 'data-kind': slot.kind }, tap);
    }));
    const rows = view.people.map(function (person) {
      return h('tr', null, h('th', { scope: 'row' }, person), slots.map(function (slot) {
        const home = (view.attendance[slot.date] || []).indexOf(person) >= 0;
        const overridden = view.week.overrides.some(function (item) {
          return item.person === person && item.date === slot.date;
        });
        const cell = h('button', {
          type: 'button',
          'data-key': 'home:' + person + ':' + slot.date,
          'data-home': String(home),
          'data-override': overridden ? 'true' : null,
          'aria-pressed': String(home),
          'aria-label': person + ', ' + weekday(slot.date, 'long') + ': ' + (home ? 'home' : 'away') +
            (overridden ? ', changed for this week' : ''),
        });
        cell.addEventListener('click', function () {
          weekWrite(cell, page, 'override', { person: person, date: slot.date, home: !home });
        });
        return h('td', null, cell);
      }));
    });
    return [
      h('section', { class: 'k-card' },
        h('h2', { class: 'k-heading' }, WIZARD[0]),
        h('p', { class: 'k-small k-muted' }, 'A filled dot is home. Tap a night for a person, or a day for nobody home.'),
        h('div', { class: 'k-attendance-scroll' },
          h('table', { class: 'k-attendance' }, h('thead', null, head), h('tbody', null, rows)))),
      nextButton(function () { go(base + 2); }),
    ];
  }

  // Screen 2: one tile per cuisine tag of the library; yes, no, neither.
  function drawCuisines(data, page, base) {
    const goals = data.view.week.goals;
    const tags = unique([].concat.apply([], data.recipes.map(function (recipe) { return recipe.cuisine_tags; }))).sort();
    const after = { yes: 'no', no: 'neither', neither: 'yes' };
    const tiles = tags.map(function (tag) {
      let state = 'neither';
      if (goals.cuisines_yes.indexOf(tag) >= 0) state = 'yes';
      else if (goals.cuisines_no.indexOf(tag) >= 0) state = 'no';
      const tile = h('button', {
        type: 'button',
        class: 'k-tile',
        'data-key': 'tile:' + tag,
        'data-state': state,
        'aria-pressed': String(state === 'yes'),
        'aria-label': tag + ': ' + state,
      }, tag);
      tile.addEventListener('click', function () {
        goalsWrite(tile, page, function (next) {
          next.cuisines_yes = without(next.cuisines_yes, tag);
          next.cuisines_no = without(next.cuisines_no, tag);
          if (after[state] === 'yes') next.cuisines_yes.push(tag);
          if (after[state] === 'no') next.cuisines_no.push(tag);
        });
      });
      return tile;
    });
    return [
      h('h2', { class: 'k-heading' }, WIZARD[1]),
      h('p', { class: 'k-small k-muted' }, 'Tap for yes, again for no, again for neither.'),
      tags.length ? h('div', { class: 'k-tiles' }, tiles) : h('p', { class: 'k-muted' }, 'No recipe has a cuisine tag yet.'),
      nextButton(function () { go(base + 3); }),
    ];
  }

  // Screen 3: the chips, last week's first, and an effort for each night,
  // last week's until this week has its own.
  function drawChips(data, page, base) {
    const goals = data.view.week.goals;
    const last = data.previous ? data.previous.week.goals : { chips: [], effort_by_day: {} };
    const chips = unique(last.chips.concat(goals.chips));
    const efforts = copy(Object.keys(goals.effort_by_day).length ? goals.effort_by_day : last.effort_by_day);
    const entry = h('input', { type: 'text', autocomplete: 'off' });
    function write(control, change) {
      return goalsWrite(control, page, function (next) {
        next.effort_by_day = efforts;
        if (change) change(next);
      });
    }
    const chipRow = h('div', { class: 'k-row' }, chips.map(function (chip) {
      const on = goals.chips.indexOf(chip) >= 0;
      const node = h('button', {
        type: 'button',
        class: 'k-chip',
        'data-key': 'chip:' + chip,
        'aria-pressed': String(on),
        'data-remembered': last.chips.indexOf(chip) >= 0 ? 'true' : null,
      }, chip);
      node.addEventListener('click', function () {
        write(node, function (next) {
          next.chips = without(next.chips, chip);
          if (!on) next.chips.push(chip);
        });
      });
      return node;
    }));
    const nights = data.view.week.slots.map(function (slot) {
      const key = dayKey(slot.date);
      const pick = select([['', 'Any']].concat(EFFORTS), efforts[key] || '', { 'data-key': 'effort:' + key });
      pick.addEventListener('change', function () {
        if (pick.value) efforts[key] = pick.value;
        else delete efforts[key];
        write(pick);
      });
      return field(weekday(slot.date, 'long'), pick);
    });
    return [
      h('h2', { class: 'k-heading' }, 'Chips'),
      h('p', { class: 'k-small k-muted' }, 'A dot marks one from last week.'),
      chipRow,
      h('div', { class: 'k-field-row' }, field('Another chip', entry),
        button('Add', { 'data-key': 'chip-add' }, function (control) {
          const word = entry.value.trim();
          if (word) write(control, function (next) { next.chips = without(next.chips, word).concat([word]); });
        })),
      h('h2', { class: 'k-heading' }, 'Effort'),
      nights,
      nextButton(function (control) {
        write(control).then(function (fresh) {
          if (fresh) go(base + 4);
        });
      }),
    ];
  }

  // Screen 4: the notes, then the one button that asks Mother (KW-6).
  function drawNotes(data, page) {
    const view = data.view;
    const notes = h('textarea', { rows: '4', maxlength: '2000', value: view.week.goals.notes || '' });
    function writeNotes(control) {
      return goalsWrite(control, page, function (next) { next.notes = notes.value; });
    }
    const make = h('button', { type: 'button', class: 'k-button-primary', 'data-key': 'plan' }, 'Make my week');
    make.addEventListener('click', function () {
      writeNotes(make).then(function (fresh) {
        if (!fresh) return;
        // The page never plans: it asks, and draws the events (KW-6).
        planRun = { start: view.start_date, turn: null, landed: {}, failed: null, page: null };
        api.post('plan', { start_date: view.start_date }).then(function (answer) {
          if (planRun) planRun.turn = answer.turn;
          go('#/make/' + view.start_date + '/plan');
        }, function (refusal) {
          planRun = null;
          refuse(make, refusal);
        });
      });
    });
    return [
      field('Anything else for this week', notes),
      make,
      button('Review without planning', { 'data-key': 'skip' }, function (control) {
        writeNotes(control).then(function (fresh) {
          if (fresh) go('#/review/' + view.start_date);
        });
      }),
    ];
  }

  // The planning turn, watched: the day cards fill as its slot events land.
  function openPlanRun(start) {
    if (!planRun || planRun.start !== start) {
      location.replace('#/review/' + start);
      return;
    }
    planRun.page = open({
      load: function () { return api.get('weeks/' + start).then(function (view) { return { view: view }; }); },
      draw: drawPlanRun,
    });
  }

  function drawPlanRun(data) {
    const view = data.view;
    const run = planRun || { landed: {}, failed: null };
    const slots = view.week.slots;
    const planned = slots.filter(function (slot) { return run.landed[slot.date] && run.landed[slot.date].slot; }).length;
    return screen(
      header('Make my week', '#/make/' + view.start_date + '/4'),
      // KW-13: no spinner and no bar; one line that counts.
      h('p', { class: 'k-progress', role: 'status' }, planned + ' of ' + slots.length + ' nights planned'),
      run.failed ? [
        h('p', { class: 'k-refusal', role: 'alert' }, run.failed),
        link('Review the week', '#/review/' + view.start_date),
      ] : null,
      slots.map(function (slot) {
        const landed = run.landed[slot.date];
        if (!landed) return dayCard(view, slot, { awaiting: !run.failed });
        if (landed.refused) return dayCard(view, slot, { refused: landed.refused });
        return dayCard(view, Object.assign({}, slot, landed.slot), { mother: true });
      }));
  }

  events.on('plan', function (event) {
    if (!planRun || (planRun.turn && event.turn !== planRun.turn)) return;
    const run = planRun;
    if (event.state === 'slot' && event.date) {
      run.landed[event.date] = { slot: event.slot || null, refused: event.refused || null };
      if (event.slot) motherDates.add(run.start + '|' + event.date);
    } else if (event.state === 'failed') {
      run.failed = event.refused || 'the planning turn failed';
    } else if (event.state === 'done') {
      planSummaries[run.start] = event.text || '';
      planRun = null;
      if (run.page) go('#/review/' + run.start);
      return;
    }
    if (run.page && run.page.data) run.page.set(run.page.data);
  });

  // ------------------------------------------------------------ review, edit (KW-14 to KW-16)

  const asks = {}; // what was asked of Mother about a night, and her answer
  const askTurns = {};
  let askPending = null;

  function openReview(parts) {
    if (!parts[0]) {
      location.replace('#/make');
      return;
    }
    openWeek(parts[0], false);
  }

  function openEdit(parts) {
    if (parts[0]) {
      openWeek(parts[0], true);
      return;
    }
    // KW-16: any week; the starts of this week and the next are the API's.
    open({
      load: function () { return api.get('weeks'); },
      draw: function (list) {
        const status = {};
        list.weeks.forEach(function (week) { status[week.start_date] = week.status; });
        const starts = unique([list.current, list.next].concat(Object.keys(status).sort().reverse()).filter(Boolean));
        return screen(
          header('Edit the week', '#/'),
          starts.map(function (start) {
            let words = 'Week of ' + dayLine(start);
            if (start === list.current) words += ', this week';
            if (start === list.next) words += ', next week';
            return link(words + (status[start] ? ' (' + status[start] + ')' : ''), '#/edit/' + start);
          }),
          starts.length ? null : link('Set up the household first', '#/setup/household'));
      },
      mark: function (v) { return v.household + '.' + JSON.stringify(v.weeks); },
    });
  }

  function openWeek(start, pick) {
    open({
      load: function () { return api.get('weeks/' + start).then(function (view) { return { view: view }; }); },
      draw: function (data, page) { return drawReview(data, page, pick); },
      mark: weekMark(start),
      fail: function (error, page) {
        // A week that does not exist yet: the API's line, and an offer to make it.
        return screen(
          header(pick ? 'Edit the week' : 'Review the week', pick ? '#/edit' : '#/'),
          h('p', { class: 'k-refusal', role: 'alert' }, error.refused),
          error.status === 404 && error.data.start_date
            ? button('Start this week', { 'data-key': 'start-week' }, function (control) {
              api.post('weeks', { start_date: error.data.start_date }).then(function (view) {
                page.set({ view: view });
              }, function (refusal) { refuse(control, refusal); });
            })
            : null);
      },
    });
  }

  function drawReview(data, page, pick) {
    const view = data.view;
    const accepted = view.week.status === 'accepted';
    const summary = planSummaries[view.start_date];
    const accept = h('button', {
      type: 'button',
      class: 'k-button-primary',
      'data-key': 'accept',
      disabled: accepted,
    }, accepted ? 'Week accepted' : 'Accept week');
    accept.addEventListener('click', function () { weekWrite(accept, page, 'accept', {}); });
    return screen(
      header(pick ? 'Edit the week' : 'Review the week', pick ? '#/edit' : '#/'),
      h('p', { class: 'k-small k-muted' }, 'Week of ' + longDay(view.start_date) + ', ' + view.week.status),
      summary ? h('p', null, motherMark(), summary) : null,
      view.week.slots.map(function (slot) {
        return dayCard(view, slot, {
          actions: slotActions(view, slot, page, pick),
          lines: askLines(view, slot),
        });
      }),
      accept,
      // KW-15: the acceptance is undone by the device that made it; whether
      // this is that device is the store's to say.
      accepted ? button('Undo accept', { 'data-key': 'undo' }, function (control) { undo(control, page); }) : null,
      drawAddToList(page),
      drawLists(view, null));
  }

  function undo(control, page) {
    kept = null;
    clearRefusal(control);
    api.post('undo', {}).then(function (answer) {
      toast('Undone: ' + answer.undone);
      page.reload();
    }, function (refusal) {
      refuse(control, refusal);
      page.reload();
    });
  }

  // The controls of one night. Swap, Change kind and Pick are drawn disabled
  // on a slot the week view says is locked, and on an accepted week; a
  // refusal that still comes is the store's line (KW-14, KW-15).
  function slotActions(view, slot, page, pick) {
    const accepted = view.week.status === 'accepted';
    const off = slot.locked || accepted;
    function action(name, label, disabled, tap) {
      return button([disabled ? lockMark() : null, label],
        { 'data-key': 'slot:' + slot.date + ':' + name, disabled: disabled }, tap);
    }
    const lock = action('lock', slot.locked ? 'Unlock' : 'Lock', accepted, function (control) {
      weekWrite(control, page, 'lock', { date: slot.date, locked: !slot.locked });
    });
    lock.setAttribute('aria-pressed', String(slot.locked));
    return [
      action('swap', 'Swap', off, function (control) { showAlternatives(control, slot, page); }),
      lock,
      action('kind', 'Change kind', off, function () { showKinds(view, slot, page); }),
      action('ask', 'Ask', false, function (control) { showAsk(control, view, slot); }),
      pick ? action('pick', 'Pick', off, function (control) { showPick(control, slot, page); }) : null,
    ];
  }

  function slotWrite(control, page, body) {
    return weekWrite(control, page, 'slot', body).then(function (fresh) {
      if (fresh) closeSheet();
    });
  }

  // Swap: the alternatives are the API's; a tap writes the slot (KW-14).
  function showAlternatives(control, slot, page) {
    kept = null;
    clearRefusal(control);
    const start = page.data.view.start_date;
    api.get('weeks/' + start + '/alternatives/' + slot.date + '?n=3').then(function (answer) {
      // With nothing to offer, the API's one line says why.
      const none = answer.alternatives.length ? [] : [h('p', { class: 'k-small k-muted' }, answer.reason)];
      openSheet('Swap ' + dayLine(slot.date), none.concat(answer.alternatives.map(function (option) {
        const notes = Array.isArray(option.notes) ? option.notes.join(' · ') : option.notes;
        return h('section', { class: 'k-card' },
          h('h3', { class: 'k-lead' }, option.name),
          notes ? h('p', { class: 'k-small k-muted' }, notes) : null,
          button('Choose', null, function (chosen) {
            slotWrite(chosen, page, { date: slot.date, kind: 'cook', recipe: option.name, rationale: 'chosen on review' });
          }));
      })));
    }, function (refusal) {
      refuse(control, refusal);
    });
  }

  function showKinds(view, slot, page) {
    // Leftovers are of a dish the week's other nights already name.
    const others = unique(view.week.slots.filter(function (other) {
      return other.date !== slot.date && other.recipe;
    }).map(function (other) { return other.recipe; }));
    const left = select(others, others[0] || '');
    function write(kind, recipe) {
      return function (control) {
        slotWrite(control, page, { date: slot.date, kind: kind, recipe: recipe ? recipe() : undefined });
      };
    }
    openSheet('Change ' + dayLine(slot.date),
      button(KIND_WORDS.cook, null, write('cook', function () { return slot.recipe || undefined; })),
      field('Leftovers of', left),
      button(KIND_WORDS.leftovers, null, write('leftovers', function () { return left.value || undefined; })),
      button(KIND_WORDS.eat_out, null, write('eat_out')),
      button(KIND_WORDS.not_home, null, write('not_home')));
  }

  // Pick (KW-16): the library, narrowed by what is typed and tapped. It is a
  // filter of what is drawn; whether a night may have the dish is the store's.
  function showPick(control, slot, page) {
    kept = null;
    clearRefusal(control);
    api.get('recipes').then(function (answer) {
      const recipes = answer.recipes;
      const chosen = { text: '', tag: null, effort: null };
      const list = h('div', { class: 'k-stack' });
      const search = h('input', { type: 'search', autocomplete: 'off' });
      function redraw() {
        clear(list);
        recipes.filter(function (recipe) {
          return (!chosen.tag || recipe.cuisine_tags.indexOf(chosen.tag) >= 0) &&
            (!chosen.effort || recipe.effort === chosen.effort) &&
            recipe.name.toLowerCase().indexOf(chosen.text) >= 0;
        }).forEach(function (recipe) {
          list.appendChild(button([recipe.name, h('span', { class: 'k-small k-muted' }, recipeWords(recipe))], null,
            function (tapped) {
              // KW-16: the pick is written with no rationale.
              slotWrite(tapped, page, { date: slot.date, kind: 'cook', recipe: recipe.name });
            }));
        });
      }
      function chipRow(words, name) {
        const chips = words.map(function (word) {
          const chip = h('button', { type: 'button', class: 'k-chip', 'aria-pressed': 'false' }, word);
          chip.addEventListener('click', function () {
            chosen[name] = chosen[name] === word ? null : word;
            chips.forEach(function (other) {
              other.setAttribute('aria-pressed', String(other === chip && chosen[name] === word));
            });
            redraw();
          });
          return chip;
        });
        return h('div', { class: 'k-row' }, chips);
      }
      search.addEventListener('input', function () {
        chosen.text = search.value.trim().toLowerCase();
        redraw();
      });
      const tags = unique([].concat.apply([], recipes.map(function (recipe) { return recipe.cuisine_tags; }))).sort();
      redraw();
      openSheet('Pick for ' + dayLine(slot.date), field('Search by name', search),
        chipRow(tags, 'tag'), chipRow(EFFORTS, 'effort'), list);
    }, function (refusal) {
      refuse(control, refusal);
    });
  }

  // Ask (KW-14): one typed turn to Mother about this night.
  function showAsk(control, view, slot) {
    const key = view.start_date + '|' + slot.date;
    const text = h('textarea', { rows: '3', maxlength: '500' });
    const send = h('button', { type: 'button', class: 'k-button-primary' }, 'Ask Mother');
    send.addEventListener('click', function () {
      clearRefusal(send);
      askPending = key;
      api.post('ask', { start_date: view.start_date, date: slot.date, text: text.value }).then(function (answer) {
        askTurns[answer.turn] = key;
        if (!asks[key] || asks[key].state !== 'done') asks[key] = { state: 'asked' };
        closeSheet();
        if (current && current.page.data) current.page.set(current.page.data);
      }, function (refusal) {
        askPending = null;
        refuse(send, refusal);
      });
    });
    openSheet('Ask about ' + dayLine(slot.date), field('Your question', text), send);
  }

  function askLines(view, slot) {
    const asked = asks[view.start_date + '|' + slot.date];
    if (!asked) return null;
    if (asked.state === 'failed') return h('p', { class: 'k-refusal', role: 'alert' }, asked.text);
    if (asked.state === 'done') return h('p', { class: 'k-day-card-rationale' }, motherMark(), asked.text);
    return h('p', { class: 'k-progress', role: 'status' }, 'Asked. Mother is answering.');
  }

  events.on('ask', function (event) {
    const key = askTurns[event.turn] || askPending;
    if (!key || event.state === 'started' || event.state === 'slot') return;
    if (event.state === 'failed') asks[key] = { state: 'failed', text: event.refused || '' };
    else asks[key] = { state: 'done', text: event.text || '' };
    (event.slots || []).forEach(function (date) { motherDates.add(key.split('|')[0] + '|' + date); });
    askPending = null;
    if (current && current.page.mark) current.page.reload();
  });

  // Add to list (KW-15): it stays on an accepted week.
  function drawAddToList(page) {
    const text = h('input', { type: 'text', autocomplete: 'off' });
    const produce = checkLine('It is produce', false);
    const known = checkLine('Match it to an ingredient', false);
    function send(control, ingredient) {
      const body = { text: text.value };
      if (produce.input.checked) body.is_produce = true;
      if (ingredient) body.ingredient = ingredient;
      // KW-8: three names may come back; a tap repeats the write with one.
      weekWrite(control, page, 'extra', body, function (name) { send(control, name); });
    }
    return h('section', { class: 'k-card' },
      h('h2', { class: 'k-heading' }, 'Add to list'),
      h('div', { class: 'k-field-row' }, field('What to add', text),
        button('Add to list', { 'data-key': 'extra' }, function (control) {
          send(control, known.input.checked ? text.value : null);
        })),
      produce.node,
      known.node);
  }

  const plannerRoutes = {
    '': openHome,
    setup: openSetup,
    make: openMake,
    review: openReview,
    edit: openEdit,
  };

  // ============================================================ THE DISPLAY

  function drawBar(active) {
    bar.hidden = false;
    bar.setAttribute('aria-label', 'Views');
    clear(bar);
    [['home', 'Home'], ['recipe', 'Recipe'], ['lists', 'Lists']].forEach(function (view) {
      bar.appendChild(h('a', { href: '#/' + view[0], 'aria-current': view[0] === active ? 'page' : null }, view[1]));
    });
  }

  function loadTonight() {
    return api.get('weeks/current').then(function (view) { return { view: view }; });
  }

  // Tonight's slot is the one whose date is the API's today.
  function tonightOf(view) {
    const slots = view.week.slots;
    for (let i = 0; i < slots.length; i += 1) {
      if (slots[i].date === view.today) return { slot: slots[i], tomorrow: slots[i + 1] || null };
    }
    return { slot: null, tomorrow: null };
  }

  // ------------------------------------------------------------ home (KW-18)

  function openDisplayHome() {
    drawBar('home');
    const page = open({ load: loadTonight, draw: drawDisplayHome, mark: currentMark });
    page.minute = true;
  }

  function drawDisplayHome(data, page) {
    const view = data.view;
    const night = tonightOf(view);
    const slot = night.slot;
    const mother = slot && motherDates.has(view.start_date + '|' + slot.date);
    const card = slot ? h('a', { class: 'k-tonight', href: '#/recipe' },
      h('span', { class: 'k-tonight-dish' }, dishWords(slot)),
      h('span', { class: 'k-tonight-meta' }, whoLine(view, slot)),
      slot.rationale ? h('span', { class: 'k-tonight-rationale' }, mother ? motherMark() : null, slot.rationale) : null,
      // KW-18: tomorrow is named after 20:00, by the API's clock.
      night.tomorrow && view.local_time >= '20:00'
        ? h('span', { class: 'k-tonight-tomorrow' }, 'Tomorrow: ' + dishWords(night.tomorrow))
        : null)
      : h('p', { class: 'k-muted' }, 'This week has no dinner for today.');
    return h('section', { class: 'k-display-home' },
      h('div', { class: 'k-stack' },
        h('h1', { class: 'k-title' }, longDay(view.today)),
        slot ? drawThumbs(view, slot, page) : null),
      card,
      h('div', { class: 'k-week-strip' }, view.week.slots.map(function (each) {
        const today = each.date === view.today;
        return h('div', { class: 'k-week-cell', 'data-today': today ? 'true' : null, 'aria-current': today ? 'date' : null },
          h('span', { class: 'k-week-day' }, weekday(each.date)),
          h('span', { class: 'k-week-dish' }, dishWords(each)));
      })),
      h('p', { class: 'k-counts' },
        h('span', null, 'Delivery ', h('span', { class: 'k-num' }, view.shopping_list.delivery.length)),
        h('span', null, 'Produce ', h('span', { class: 'k-num' }, view.shopping_list.produce.length))));
  }

  // KW-21: from 19:30, when tonight was cooked and the week holds no rating
  // of it, one prompt; a tap writes the rating with nobody's name on it.
  function drawThumbs(view, slot, page) {
    const gone = 'kitchen.thumbs.' + view.today;
    if (!(view.local_time >= '19:30') || slot.kind !== 'cook' || !slot.recipe) return null;
    if (view.ratings.some(function (rating) { return rating.recipe === slot.recipe; })) return null;
    if (sessionStorage.getItem(gone)) return null;
    function thumb(thumbs, label) {
      const node = h('button', { type: 'button', 'aria-label': label, 'data-key': 'thumbs:' + thumbs }, thumbMark(thumbs === 'down'));
      node.addEventListener('click', function () {
        kept = null;
        clearRefusal(node);
        api.post('recipes/' + encodeURIComponent(slot.recipe) + '/rating',
          { week: view.start_date, thumbs: thumbs, person: '' }).then(function () {
          node.dataset.tapped = 'true';
          sessionStorage.setItem(gone, thumbs);
          setTimeout(page.reload, 600);
        }, function (refusal) {
          refuse(node, refusal);
        });
      });
      return node;
    }
    return h('div', { class: 'k-thumbs' },
      h('p', null, 'How was ' + slot.recipe + '?'),
      thumb('up', 'Thumbs up'),
      thumb('down', 'Thumbs down'));
  }

  // KW-18: after a write, the newest journal line; one that came by voice is
  // shown for 8 s, so the house sees what autobot heard.
  function showHeard() {
    api.get('journal/newest').then(function (line) {
      if (line.source === 'voice' && line.text) {
        toast((line.person ? line.person + ': ' : '') + line.text, 8000);
      }
    }, function () {});
  }

  // The clock is the API's, so Home asks again each minute to see 19:30,
  // 20:00 and midnight pass.
  setInterval(function () {
    if (DISPLAY && current && current.page.minute) current.page.reload();
  }, 60000);

  // ------------------------------------------------------------ recipe mode (KW-19)

  function openDisplayRecipe(parts) {
    drawBar('recipe');
    const page = open({
      load: function () {
        return loadTonight().then(function (data) {
          const slot = tonightOf(data.view).slot;
          if (!slot || !slot.recipe) return { view: data.view, slot: slot, recipe: null };
          // The API scales the quantities; the page draws the numbers.
          const servings = slot.servings > 0 ? '&servings=' + slot.servings : '';
          return api.get('recipes?name=' + encodeURIComponent(slot.recipe) + servings).then(function (answer) {
            return { view: data.view, slot: slot, recipe: answer.recipe };
          });
        });
      },
      draw: drawDisplayRecipe,
      mark: currentMark,
    });
    page.step = Math.max(1, Number(parts[0]) || 1);
  }

  function drawDisplayRecipe(data, page) {
    const recipe = data.recipe;
    if (!recipe) {
      return screen(
        h('h1', { class: 'k-title' }, data.slot ? dishWords(data.slot) : 'Recipe'),
        h('p', { class: 'k-muted' }, 'There is no recipe to cook tonight.'));
    }
    const steps = recipe.steps;
    const number = Math.min(page.step, Math.max(1, steps.length));
    const step = steps[number - 1];
    function turn(to) {
      return function () {
        page.step = to;
        // The step is kept in the hash, so a reload returns to it (KW-22).
        history.replaceState(null, '', '#/recipe/' + to);
        page.set(page.data);
      };
    }
    return screen(
      h('h1', { class: 'k-title' }, recipe.name),
      h('p', { class: 'k-muted' }, 'Serves ' + (recipe.servings || recipe.servings_base)),
      h('table', { class: 'k-table' },
        h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Ingredient'), h('th', { scope: 'col' }, 'Amount'))),
        h('tbody', null, recipe.ingredients.map(function (item) {
          return h('tr', null,
            h('th', { scope: 'row' }, item.ingredient,
              item.optional ? h('span', { class: 'k-optional' }, ' (optional)') : null),
            h('td', null, num(item.qty) + (item.unit ? ' ' + item.unit : '')));
        }))),
      step ? h('section', { class: 'k-recipe-step' },
        h('h2', { class: 'k-recipe-step-number' }, 'Step ' + number + ' of ' + steps.length),
        h('p', null, step.text),
        step.timer_seconds
          ? button('Start a timer: ' + lengthWords(step.timer_seconds), { 'data-key': 'timer' }, function () {
            startTimer('Step ' + number + ': ' + step.text.split(/\s+/).slice(0, 4).join(' '), step.timer_seconds);
          })
          : null) : null,
      steps.length ? h('div', { class: 'k-step-nav' },
        button('Back', { 'data-key': 'step-back', disabled: number <= 1 }, turn(number - 1)),
        button('Next', { 'data-key': 'step-next', disabled: number >= steps.length }, turn(number + 1))) : null);
  }

  // ------------------------------------------------------------ timers (KW-19)

  // The timers are the page's own: end times in this device's storage, never
  // posted. They are drawn in the strip on every view.
  const timers = new Map();
  let timerCount = 0;
  let toneContext = null;

  function loadTimers() {
    let stored = [];
    try { stored = JSON.parse(localStorage.getItem('kitchen.timers') || '[]'); } catch (error) { stored = []; }
    stored.forEach(function (timer) {
      timers.set(timer.id, { id: timer.id, name: timer.name, end: timer.end });
    });
  }

  function storeTimers() {
    const running = [];
    timers.forEach(function (timer) {
      if (!timer.done) running.push({ id: timer.id, name: timer.name, end: timer.end });
    });
    try { localStorage.setItem('kitchen.timers', JSON.stringify(running)); } catch (error) { /* kept in the page only */ }
  }

  // The one sound of the kitchen pages: three short notes of an oscillator.
  // `quiet` only wakes the output, on the tap that starts a timer.
  function tone(quiet) {
    try {
      if (!toneContext) toneContext = new (window.AudioContext || window.webkitAudioContext)();
      if (toneContext.state === 'suspended') toneContext.resume();
      if (quiet) return;
      const at = toneContext.currentTime;
      [0, 0.35, 0.7].forEach(function (offset) {
        const oscillator = toneContext.createOscillator();
        const gain = toneContext.createGain();
        oscillator.type = 'sine';
        oscillator.frequency.value = 880;
        gain.gain.setValueAtTime(0.0001, at + offset);
        gain.gain.exponentialRampToValueAtTime(0.4, at + offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + offset + 0.25);
        oscillator.connect(gain);
        gain.connect(toneContext.destination);
        oscillator.start(at + offset);
        oscillator.stop(at + offset + 0.3);
      });
    } catch (error) { /* no sound here: the strip and the alert still say it */ }
  }

  function startTimer(name, seconds) {
    timerCount += 1;
    const id = Date.now() + '-' + timerCount;
    timers.set(id, { id: id, name: name, end: Date.now() + seconds * 1000 });
    storeTimers();
    tone(true);
    tick();
  }

  function dropTimer(timer) {
    if (timer.node) timer.node.remove();
    timers.delete(timer.id);
    storeTimers();
    tick();
  }

  function tapTimer(timer) {
    if (timer.done) return;
    if (timer.zero) {
      // Tapped at zero: marked done, silent, and gone from the storage.
      timer.done = true;
      timer.node.removeAttribute('data-zero');
      timer.node.dataset.done = 'true';
      timer.time.textContent = 'done';
      timerAlert.textContent = '';
      storeTimers();
      setTimeout(function () { dropTimer(timer); }, 3000);
      return;
    }
    openSheet('Stop this timer?', h('p', null, timer.name),
      button('Stop the timer', null, function () {
        closeSheet();
        dropTimer(timer);
      }));
  }

  function tick() {
    const now = Date.now();
    strip.hidden = timers.size === 0;
    timers.forEach(function (timer) {
      if (!timer.node) {
        timer.time = h('span', { class: 'k-timer-time' });
        timer.node = h('button', { type: 'button', class: 'k-timer' },
          h('span', { class: 'k-timer-name' }, timer.name), timer.time);
        timer.node.addEventListener('click', function () { tapTimer(timer); });
        strip.appendChild(timer.node);
      }
      if (timer.done) return;
      const left = Math.max(0, Math.ceil((timer.end - now) / 1000));
      timer.time.textContent = clockWords(left);
      if (left > 0) return;
      if (!timer.zero) {
        timer.zero = true;
        timer.nextTone = 0;
        timer.node.dataset.zero = 'true';
        timerAlert.textContent = 'Timer finished: ' + timer.name;
      }
      // At zero the tone sounds, and again every 10 s until the chip is tapped.
      if (now >= timer.nextTone) {
        timer.nextTone = now + 10000;
        tone(false);
      }
    });
  }

  // ------------------------------------------------------------ lists (KW-20)

  // The produce check marks of one version of one week. A mark kept for
  // another week or another version is removed: the list is derived.
  function readChecks(view) {
    const key = 'kitchen.produce.' + view.start_date + '.' + view.version;
    const checks = { key: key, names: [] };
    try {
      for (let i = localStorage.length - 1; i >= 0; i -= 1) {
        const name = localStorage.key(i);
        if (name.indexOf('kitchen.produce.') === 0 && name !== key) localStorage.removeItem(name);
      }
      checks.names = JSON.parse(localStorage.getItem(key) || '[]');
    } catch (error) { checks.names = []; }
    return checks;
  }

  function storeChecks(checks) {
    try { localStorage.setItem(checks.key, JSON.stringify(checks.names)); } catch (error) { /* kept in the page only */ }
  }

  function openDisplayLists() {
    drawBar('lists');
    open({
      load: loadTonight,
      draw: function (data) {
        return screen(h('h1', { class: 'k-title' }, 'Lists'), drawLists(data.view, readChecks(data.view)));
      },
      mark: currentMark,
    });
  }

  const displayRoutes = {
    '': openDisplayHome,
    home: openDisplayHome,
    recipe: openDisplayRecipe,
    lists: openDisplayLists,
  };

  // ------------------------------------------------------------ start

  window.addEventListener('hashchange', route);
  if (DISPLAY) {
    loadTimers();
    setInterval(tick, 500);
    tick();
  }
  route();
  events.connect();
})();
