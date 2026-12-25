/* BRUH Task Manager panel.
 *
 * Every URL is relative (ingress mounts the page under a prefix). Process
 * names and command lines are text from other programs, so nothing from the
 * server is ever written with innerHTML — every node is built with
 * textContent.
 */
"use strict";

const state = {
  view: "apps",
  snap: null,
  procs: null,
  openGroups: new Set(),
  showAll: new Set(),
  lastApps: "",
  lastProcs: "",
  timer: null,
};

function el(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

const $ = (id) => document.getElementById(id);

async function api(path, opts) {
  const res = await fetch(path.replace(/^\//, ""), {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  let body = null;
  try { body = await res.json(); } catch (_) { body = null; }
  if (!res.ok && !(body && "outcome" in body)) {
    throw new Error((body && (body.error || body.message)) || `HTTP ${res.status}`);
  }
  return body;
}

/* -- formatting ------------------------------------------------------------ */

function pct(v) { return v === null || v === undefined ? "–" : `${v < 10 ? v.toFixed(1) : Math.round(v)}%`; }
function bytes(v) {
  if (v === null || v === undefined) return "–";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0; let n = v;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n < 10 && i > 0 ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}
function rate(v) { return v === null || v === undefined ? "–" : `${bytes(v)}/s`; }
function kb(v) { return v === null || v === undefined ? "–" : bytes(v * 1024); }
function duration(s) {
  if (s === null || s === undefined) return "–";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}
function minutesAgo(ts) {
  const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
  return m < 1 ? "under a minute" : `${m} min`;
}

function spark(svg, values) {
  while (svg.firstChild) svg.firstChild.remove();
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => v !== null && v !== undefined);
  if (pts.length < 2) return;
  const max = Math.max(5, ...pts.map(([, v]) => v));
  const n = Math.max(values.length - 1, 1);
  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("points", pts.map(([i, v]) => `${(i / n) * 60},${20 - (v / max) * 19}`).join(" "));
  svg.append(line);
}

function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 6000);
}

/* A list is drawn again with every reading. What had the keyboard's focus
   keeps it, and nothing is drawn over a press that has not been let go. Only
   for a while: a menu can take the letting go away. */
let pressedAt = 0;
const pressed = () => Date.now() - pressedAt < 3000;
addEventListener("pointerdown", (e) => { pressedAt = e.target.closest(".list") ? Date.now() : 0; });
for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => setTimeout(() => { pressedAt = 0; }, 300));
addEventListener("click", () => { pressedAt = 0; }, true);

function focusOn(key) {
  if (key) document.querySelector(`.list [data-k="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}

function redraw(list, nodes) {
  const at = document.activeElement;
  const key = list.contains(at) ? at.dataset.k : null;
  list.replaceChildren(...nodes);
  focusOn(key);
}

/* -- top bar --------------------------------------------------------------- */

const machineHistory = [];
// The verdict in a few words; opened, the line says why (machine.py's words,
// the same ones the Home Assistant sensor carries).
const SWAP_SHORT = {
  short: "short of memory", full: "nothing needs doing", fine: "nothing needs doing",
  none: "nothing needs doing", unknown: "not known",
};

function renderMachine(m) {
  if (!m) return;
  $("mCpu").textContent = pct(m.cpu);
  machineHistory.push(m.cpu);
  machineHistory.splice(0, Math.max(0, machineHistory.length - 60));
  spark($("mCpuSpark"), machineHistory);
  $("mMem").textContent = pct(m.mem_percent);
  $("mMemSub").textContent = m.mem_total ? `${bytes(m.mem_used)} of ${bytes(m.mem_total)}` : "";
  $("swapNote").hidden = !m.swap_says;
  $("mSwap").textContent = `${m.swap_total ? `Swap ${bytes(m.swap_used)} of ${bytes(m.swap_total)}` : "No swap"}: ${SWAP_SHORT[m.swap_state]}`;
  // Short of memory, the banner says it, on every tab.
  $("swapSays").textContent = m.swap_state === "short" ? "" : m.swap_says || "";
  $("swapHeldBy").textContent = m.swap_held_by || "";
  $("mLoad").textContent = m.load ? m.load[0].toFixed(2) : "–";
  $("mCpus").textContent = m.cpus ? `${m.cpus} CPU${m.cpus === 1 ? "" : "s"}` : "";
  $("mUp").textContent = duration(m.uptime_s);
}

function renderBanners(snap) {
  const run = (snap.runaway && snap.runaway.apps) || [];
  const banner = $("runawayBanner");
  if (run.length) {
    banner.hidden = false;
    banner.textContent = run.map((r) => `${r.name}: ${r.reason}`).join(" ");
  } else {
    banner.hidden = true;
  }
  const machine = snap.machine || {};
  $("swapBanner").hidden = machine.swap_state !== "short";
  $("swapBanner").textContent = machine.swap_says || "";
  const err = $("errorBanner");
  err.hidden = !snap.apps_error;
  err.textContent = snap.apps_error || "";
  const badge = $("levelBadge");
  const l2 = snap.level2 || {};
  badge.textContent = l2.active ? "Level 2 · every process" : "Level 1 · apps";
  badge.classList.toggle("l2", !!l2.active);
}

/* -- apps ------------------------------------------------------------------ */

const KIND_LABEL = { core: "Home Assistant", supervisor: "Supervisor", plugin: "Supervisor plugin", addon: "App" };

function sortedApps(apps) {
  const q = $("appSearch").value.trim().toLowerCase();
  const by = $("appSort").value;
  const list = apps.filter((a) => !q || a.name.toLowerCase().includes(q) || (a.slug || "").toLowerCase().includes(q));
  const cmp = {
    cpu: (a, b) => (b.cpu || 0) - (a.cpu || 0),
    mem: (a, b) => (b.mem_bytes || 0) - (a.mem_bytes || 0),
    name: (a, b) => a.name.localeCompare(b.name),
  }[by];
  return list.sort((a, b) => cmp(a, b) || a.name.localeCompare(b.name));
}

function appRow(app, snap) {
  const chips = [el("span", { class: "chip", text: KIND_LABEL[app.kind] || app.kind })];
  if (app.state !== "started") chips.push(el("span", { class: "chip", text: app.state }));
  if (app.is_self) chips.push(el("span", { class: "chip", text: "this app" }));
  if (app.runaway) chips.push(el("span", { class: "chip warn", text: "running away" }));
  else if (app.above_since) chips.push(el("span", { class: "chip warn", text: `high CPU for ${minutesAgo(app.above_since)}` }));

  const width = Math.min(100, app.cpu || 0);
  const sp = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  sp.setAttribute("class", "spark");
  sp.setAttribute("viewBox", "0 0 60 20");
  sp.setAttribute("preserveAspectRatio", "none");
  spark(sp, app.history || []);

  const acts = el("div", { class: "acts" });
  if ((snap.process_keys || []).includes(app.key)) {
    acts.append(el("button", { class: "btn small", text: "Processes", "data-k": `${app.key}:processes`, onclick: () => showProcessesOf(app.key) }));
  }
  for (const action of app.actions || []) {
    const label = { restart: "Restart", stop: "Stop", start: "Start" }[action];
    acts.append(el("button", {
      class: `btn small${action === "stop" ? " danger" : ""}`,
      text: label,
      "data-k": `${app.key}:${action}`,
      onclick: () => confirmAction(app, action),
    }));
  }

  return el("div", { class: `app${app.runaway ? " runaway" : ""}${app.state !== "started" ? " stopped" : ""}` },
    el("div", { class: "appname" }, el("strong", { text: app.name, title: app.slug || app.name }), el("div", { class: "chips" }, chips)),
    el("div", { class: "cpu" },
      el("div", { class: "cpuline" }, el("span", { class: "numlabel", text: "CPU" }), el("span", { class: "num", text: pct(app.cpu) })),
      el("div", { class: "barwrap" }, el("i", { style: `width:${width}%` })),
      sp),
    el("div", { class: "mem" }, el("span", { class: "numlabel", text: "Memory" }), el("span", { class: "num", text: bytes(app.mem_bytes) })),
    el("div", { class: "io" },
      el("div", { text: `Net ↓ ${rate(app.net_rx_rate)} ↑ ${rate(app.net_tx_rate)}` }),
      el("div", { text: `Disk r ${rate(app.disk_read_rate)} w ${rate(app.disk_write_rate)}` })),
    acts);
}

function renderApps(snap) {
  const key = JSON.stringify([snap.generated_at, $("appSearch").value, $("appSort").value]);
  if (key === state.lastApps || pressed()) return;
  state.lastApps = key;
  const list = $("appList");
  const apps = sortedApps([...(snap.apps || [])]);
  redraw(list, apps.map((a) => appRow(a, snap)));
  if (!apps.length) {
    list.append(el("p", { class: "hint", text: snap.apps_error ? "" : "Measuring… the first figures arrive after two readings." }));
  }
}

async function confirmAction(app, action) {
  let lines;
  try {
    const info = await api(`api/app/${encodeURIComponent(app.key)}/impact?action=${action}`);
    lines = info.lines;
  } catch (e) {
    toast(e.message);
    return;
  }
  const label = { restart: "Restart", stop: "Stop", start: "Start" }[action];
  const ok = await ask(`${label} ${app.name}?`, lines, label, action === "stop");
  if (!ok) return;
  try {
    const job = await api(`api/app/${encodeURIComponent(app.key)}/${action}`, { method: "POST" });
    toast(job.message);
    followJob(job.id);
  } catch (e) {
    toast(e.message);
  }
}

async function followJob(id) {
  for (let i = 0; i < 400; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    let job;
    try { job = await api(`api/job/${id}`); } catch (_) { continue; }
    if (job.status !== "running") {
      toast(job.message);
      poll(true);
      return;
    }
  }
}

function ask(title, lines, goLabel, danger) {
  const dlg = $("confirm");
  $("confirmTitle").textContent = title;
  $("confirmLines").replaceChildren(...(lines || []).map((l) => el("li", { text: l })));
  const go = $("confirmGo");
  go.textContent = goLabel;
  go.className = `btn ${danger ? "danger" : "primary"}`;
  const from = document.activeElement?.dataset.k;
  return new Promise((resolve) => {
    dlg.onclose = () => { focusOn(from); resolve(dlg.returnValue === "go"); };
    dlg.returnValue = "";
    dlg.showModal();
  });
}

/* -- processes ------------------------------------------------------------- */

const GROUP_LABEL = {
  addon: "App", core: "Home Assistant", supervisor: "Supervisor", plugin: "Supervisor plugin",
  self: "This app", os: "Operating system", kernel: "Kernel", container: "Unknown container",
};
const PER_GROUP = 25;

function showProcessesOf(key) {
  state.openGroups.add(key);
  switchView("processes");
  setTimeout(() => {
    const node = document.querySelector(`[data-group="${CSS.escape(key)}"]`);
    if (node) node.scrollIntoView({ block: "start" });
  }, 400);
}

function procRow(p, group) {
  const acts = el("div", { class: "acts" });
  if (p.can_end) {
    if (p.force_in === null || p.force_in === undefined) {
      acts.append(el("button", { class: "btn small danger", text: "End", "data-k": `${p.pid}:${p.start}`, onclick: () => endProcess(p, group, false) }));
    } else if (p.force_in > 0) {
      acts.append(el("button", { class: "btn small", text: `Force end in ${Math.ceil(p.force_in)}s`, disabled: true }));
    } else {
      acts.append(el("button", { class: "btn small danger", text: "Force end", "data-k": `${p.pid}:${p.start}`, onclick: () => endProcess(p, group, true) }));
    }
  }
  const sameWhy = group._sameWhy;
  return el("div", { class: "proc" },
    el("div", { class: "pname" },
      el("strong", { text: p.name }),
      el("span", { class: "pid", text: `pid ${p.pid}${p.unit ? ` · ${p.unit}` : ""}` }),
      el("span", { class: "cmd", text: p.cmd, title: p.cmd }),
      !p.can_end && p.why_not && p.why_not !== sameWhy ? el("span", { class: "why", text: p.why_not }) : null),
    el("span", { class: "num", text: pct(p.cpu), title: "Share of the whole machine" }),
    el("span", { class: "num", text: kb(p.pss_kb !== null && p.pss_kb !== undefined ? p.pss_kb : p.rss_kb),
      title: p.pss_kb !== null && p.pss_kb !== undefined ? "Proportional memory (shared pages split between their users)" : "Resident memory" }),
    acts);
}

function groupNode(group, query) {
  let procs = group.procs;
  if (query) {
    const groupHit = group.name.toLowerCase().includes(query) || (group.slug || "").toLowerCase().includes(query);
    if (!groupHit) procs = procs.filter((p) => p.name.toLowerCase().includes(query) || p.cmd.toLowerCase().includes(query));
    if (!procs.length) return null;
  }
  const whys = new Set(group.procs.map((p) => (p.can_end ? "" : p.why_not || "")));
  group._sameWhy = whys.size === 1 ? [...whys][0] : null;
  const all = state.showAll.has(group.key);
  const shown = all ? procs : procs.slice(0, PER_GROUP);
  const details = el("details", { class: "group", "data-group": group.key, open: state.openGroups.has(group.key) || !!query });
  details.addEventListener("toggle", () => {
    if (query) return;  // the search opened it
    if (details.open) state.openGroups.add(group.key); else state.openGroups.delete(group.key);
  });
  details.append(
    el("summary", { "data-k": group.key },
      el("span", { class: "gname" },
        el("span", { class: "caret", "aria-hidden": "true" }),
        el("strong", { text: group.name }),
        el("span", { class: "sub", text: GROUP_LABEL[group.kind] || group.kind })),
      el("span", { class: "num", text: pct(group.cpu) }),
      el("span", { class: "num", text: kb(group.rss_kb) }),
      el("span", { class: "num gcount", text: `${group.count} proc${group.count === 1 ? "" : "s"}` })));
  if (group._sameWhy) details.append(el("div", { class: "gwhy", text: group._sameWhy }));
  const body = el("div", { class: "procs" }, shown.map((p) => procRow(p, group)));
  if (procs.length > shown.length) {
    body.append(el("div", { class: "proc" },
      el("button", { class: "btn small", text: `Show all ${procs.length}`, "data-k": `${group.key}:all`, onclick: () => { state.showAll.add(group.key); state.lastProcs = ""; renderProcesses(); } })));
  }
  details.append(body);
  return details;
}

function renderProcesses() {
  const snap = state.snap;
  if (!snap) return;
  const l2 = snap.level2 || {};
  $("procOff").hidden = !!l2.active;
  $("procOn").hidden = !l2.active;
  if (!l2.active) {
    $("procOffSentence").textContent = l2.sentence || "";
    return;
  }
  const view = state.procs;
  if (!view) { $("procHint").textContent = "Measuring…"; return; }
  const query = $("procSearch").value.trim().toLowerCase();
  const kernel = $("showKernel").checked;
  const key = JSON.stringify([snap.generated_at, query, kernel, [...state.showAll]]);
  if (key === state.lastProcs || pressed()) return;
  state.lastProcs = key;
  $("procHint").textContent = `${view.count} processes. CPU is a share of the whole machine; memory is resident memory unless it says otherwise.`
    + (view.measured ? "" : " The first CPU figures arrive after two readings.");
  const groups = view.groups.filter((g) => kernel || g.kind !== "kernel");
  redraw($("procList"), groups.map((g) => groupNode(g, query)).filter(Boolean));
}

async function endProcess(p, group, force) {
  const title = force ? `Force end ${p.name}?` : `End ${p.name}?`;
  const lines = force
    ? [`${p.name} (pid ${p.pid}) in ${group.name} did not stop when asked.`,
       "Force end stops it immediately, without letting it save anything."]
    : [`${p.name} (pid ${p.pid}) in ${group.name} is asked to stop, and can save and exit cleanly.`,
       `If it is the main process of ${group.name}, the app may stop or restart.`,
       "If it is still running a few seconds later, Force end is offered."];
  if (!(await ask(title, lines, force ? "Force end" : "End", true))) return;
  try {
    const res = await api(`api/process/${p.pid}/end`, {
      method: "POST", body: JSON.stringify({ start: p.start, force }),
    });
    toast(res.message);
  } catch (e) {
    toast(e.message);
  }
  poll(true);
}

/* -- settings -------------------------------------------------------------- */

const TYPED = {
  protected_processes: "optProtected", runaway_cpu_percent: "optThreshold",
  runaway_minutes: "optMinutes", sample_seconds: "optSample",
};
let settingsFilled = false;

// All of them at first, then the ones just saved: the rest keep what is typed.
function fillIn(keys, values) {
  for (const key of keys) {
    if (key in TYPED) $(TYPED[key]).value = Array.isArray(values[key]) ? values[key].join("\n") : values[key];
  }
}
// Where an add-on's page is: under /config/app since Home Assistant 2026.2,
// which is also when a page at /app came. Older versions answer 404 there.
let addonPath = "/config/app/";
fetch("/app/").then((r) => { if (r.status === 404) addonPath = "/hassio/addon/"; }).catch(() => {});

function when(ts, from) {
  const at = new Date(ts * 1000);
  const time = { hour: "2-digit", minute: "2-digit" };
  return from && at.toDateString() === new Date(from * 1000).toDateString()
    ? at.toLocaleTimeString([], time) : at.toLocaleString([], { day: "numeric", month: "short", ...time });
}

function renderRunawayPast(run) {
  const week = Date.now() / 1000 - run.recent_since > 7 * 86400 - 3600;
  const since = week ? "In the last 7 days" : `Since ${when(run.recent_since)}`;
  const times = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);
  const apps = (run.by_app || []).map((a) => `${a.name} ${times(a.episodes)}`);
  const lines = [apps.length ? `${since}: ${apps.join(", ")}.` : `${since} no app has run away.`];
  if (run.last) lines.push(`Last: ${run.last.name}, ${when(run.last.start)} to ${when(run.last.end, run.last.start)}. ${run.last.reason || ""}`);
  $("runawayPast").replaceChildren(...lines.map((text) => el("p", { text })));
}

function renderSettings(snap) {
  const s = snap.settings || {};
  const v = s.values || {};
  const l2 = snap.level2 || {};
  $("l2Sentence").textContent = l2.sentence || "";
  for (const li of $("l2Steps").children) {
    li.classList.toggle("done", !!(l2.steps || {})[li.dataset.step]);
  }
  if (snap.runaway) renderRunawayPast(snap.runaway);
  const link = $("infoLink");
  if (s.slug) link.href = `${addonPath}${encodeURIComponent(s.slug)}/info`;
  link.hidden = !s.slug;
  $("optProcessView").checked = !!v.process_view;
  $("optProcessView").disabled = !s.can_save;
  $("optEnding").checked = !!v.allow_ending_processes;
  $("optEnding").disabled = !s.can_save || !v.process_view;
  $("endRow").classList.toggle("disabled", !v.process_view);
  if (!settingsFilled) {
    fillIn(Object.keys(TYPED), v);
    settingsFilled = true;
  }
  $("settingsSource").textContent = s.can_save
    ? "These are the add-on's options: the Configuration tab shows the same values."
    : "The Supervisor cannot be reached, so settings cannot be saved from here.";
}

async function saveSettings(changes, done) {
  try {
    const saved = await api("api/settings", { method: "POST", body: JSON.stringify(changes) });
    fillIn(Object.keys(changes), saved.values);
    toast(done);
  } catch (e) {
    toast(e.message);
  }
  poll(true);
}

/* -- loop ------------------------------------------------------------------ */

function switchView(view) {
  state.view = view;
  for (const tab of document.querySelectorAll(".tab")) tab.setAttribute("aria-selected", String(tab.dataset.view === view));
  $("viewApps").hidden = view !== "apps";
  $("viewProcesses").hidden = view !== "processes";
  $("viewSettings").hidden = view !== "settings";
  state.lastProcs = "";
  poll(true);
}

async function poll(now) {
  clearTimeout(state.timer);
  try {
    const wantProcs = state.view === "processes";
    const snap = await api(`api/snapshot${wantProcs ? "?processes=1" : ""}`);
    if (snap && snap.generated_at) {
      const fresh = !state.snap || snap.generated_at !== state.snap.generated_at;
      state.snap = snap;
      if (wantProcs) state.procs = snap.processes || null;
      if (fresh) renderMachine(snap.machine);
      renderBanners(snap);
      renderApps(snap);
      renderProcesses();
      renderSettings(snap);
    }
  } catch (e) {
    $("errorBanner").hidden = false;
    $("errorBanner").textContent = `The panel did not answer: ${e.message}`;
  }
  const every = ((state.snap && state.snap.sample_seconds) || 5) * 1000;
  state.timer = setTimeout(poll, every);
}

function wire() {
  for (const tab of document.querySelectorAll(".tab")) tab.addEventListener("click", () => switchView(tab.dataset.view));
  for (const b of document.querySelectorAll("[data-goto]")) b.addEventListener("click", () => switchView(b.dataset.goto));
  $("appSearch").addEventListener("input", () => state.snap && renderApps(state.snap));
  $("appSort").addEventListener("change", () => state.snap && renderApps(state.snap));
  $("procSearch").addEventListener("input", renderProcesses);
  $("showKernel").addEventListener("change", renderProcesses);
  $("optProcessView").addEventListener("change", async (e) => {
    const on = e.target.checked;
    if (on) {
      const ok = await ask("Turn on Level 2?", [
        "BRUH Task Manager will read the list of every process on this machine and show each one's CPU and memory.",
        "It only takes effect once you also turn Protection mode off on the add-on's Info page and restart the add-on.",
        "Turning Protection mode off lets this add-on see every process and its command line, and send signals to other apps' processes. It still cannot read their passwords or tokens.",
        "Switch it off and turn Protection mode back on when you are finished.",
      ], "Turn on", false);
      if (!ok) { e.target.checked = false; return; }
    }
    saveSettings({ process_view: on, ...(on ? {} : { allow_ending_processes: false }) },
      on ? "Level 2 is switched on. Next: turn Protection mode off and restart the add-on."
        : "Level 2 is off. Turn Protection mode back on from the add-on's Info page.");
  });
  $("optEnding").addEventListener("change", async (e) => {
    const on = e.target.checked;
    if (on) {
      const ok = await ask("Allow ending processes?", [
        "End process is offered only for processes inside apps, never for Home Assistant, the Supervisor or the operating system.",
        "Each process is asked to stop first; Force end is offered only if it is still running a few seconds later.",
        "Ending part of an app can stop the app. Restart on the Apps tab is the gentler answer when you are not sure.",
      ], "Allow", true);
      if (!ok) { e.target.checked = false; return; }
    }
    saveSettings({ allow_ending_processes: on }, on ? "Ending processes is allowed." : "Ending processes is switched off.");
  });
  $("saveProtected").addEventListener("click", () => {
    const list = $("optProtected").value.split("\n").map((s) => s.trim()).filter(Boolean);
    saveSettings({ protected_processes: list }, "Saved.");
  });
  $("saveRunaway").addEventListener("click", () => {
    for (const [id, name, unit] of [["optThreshold", "Threshold", "%"], ["optMinutes", "For at least", " minutes"], ["optSample", "Measure every", " seconds"]]) {
      const field = $(id);
      if (!field.value || !field.checkValidity()) {
        toast(`"${name}" takes a whole number from ${field.min} to ${field.max}${unit}. Nothing was saved.`);
        field.focus();
        return;
      }
    }
    saveSettings({
      runaway_cpu_percent: Number($("optThreshold").value),
      runaway_minutes: Number($("optMinutes").value),
      sample_seconds: Number($("optSample").value),
    }, "Saved.");
  });
}

wire();
poll(true);
