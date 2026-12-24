// -------------------------------------------------------- ⚙ › Features
//
// brAIn's four switches (panel/features.py). Each is saved the moment it is
// pressed and takes effect without a restart; the shell is told, so the
// Home tab comes or goes at once. The development switch is `#setDevloop`,
// the devloop's own `enabled`, whose handler is the Developer section's.

let featState = null;

function featSummary(f) {
  const on = [f.morph && "Morph", f.personality && "Personality",
    f.learning_loop && "Learning", f.development_loop && "Development"].filter(Boolean);
  return on.length ? on.join(" · ") : "Everything off";
}

function paintFeatures() {
  const f = featState || {};
  $("#featMorph").checked = !!f.morph;
  $("#featPersonality").checked = !!f.personality;
  $("#featLearning").checked = !!f.learning_loop;
  $("#setDevloop").checked = !!f.development_loop;
  $("#setNavDashboard").hidden = !f.morph;
  paintPersonalityOn(!!f.personality);
  paintLearned(f.learned);
  paintStudy(f.learning_loop ? f.study : null);
  paintQuiet(f.learning_loop ? f.quiet : []);
  setSummary("setSumFeatures", featSummary(f));
}

// Under the Learning loop: what each learner wrote in the last week, counted
// off its own ledger on the server (panel/learning_report.py). One sentence
// ("Learned 53 things this week"), and what each learner wrote behind a tap:
// the counts as one log-style line were a ledger, not something to read
// (#1124).
const LEARNED_FROM = { chat: "chats", voice: "voice", assistant: "brAIn's own replies",
  study: "study sessions", morph: "the dashboard", service: "automations",
  person: "you", extractor: "chats" };

function learnedPeriod(days) {
  return days === 7 ? "this week" : `in the last ${days} days`;
}

function learnedLines(learned) {
  const rows = (learned && Array.isArray(learned.learners)) ? learned.learners : [];
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  return rows.filter((r) => r && r.count > 0).map((r) => {
    if (r.key === "memory") {
      // Two ledgers' words for one place ("chat", "extractor") are one entry.
      const by = {};
      Object.entries(r.by_source || {}).forEach(([k, n]) => {
        const w = LEARNED_FROM[k] || "elsewhere";
        by[w] = (by[w] || 0) + (Number(n) || 0);
      });
      const from = Object.entries(by).map(([w, n]) => `${w} (${n})`);
      return plural(r.count, "thing to remember", "things to remember")
        + (from.length ? `, from ${from.join(", ")}` : "");
    }
    if (r.key === "reflect") return plural(r.count, "lesson", "lessons") + " from how its reports ended";
    if (r.key === "presence") {
      const self = (r.growth || 0) + (r.revisions || 0);
      return [self && plural(self, "note about itself", "notes about itself"),
        r.notes && plural(r.notes, "note about the people here", "notes about the people here")]
        .filter(Boolean).join(" and ") || plural(r.count, "note", "notes");
    }
    if (r.key === "morph") return plural(r.count, "dashboard change", "dashboard changes") + " from how it is used";
    return `${String(r.label || r.key)}: ${r.count}`;
  });
}

function learnedTotal(learned) {
  const rows = (learned && Array.isArray(learned.learners)) ? learned.learners : [];
  return rows.reduce((n, r) => n + ((r && r.count) || 0), 0);
}

function paintLearned(learned) {
  const box = $("#featLearned");
  if (!box) return;
  box.hidden = !learned;
  if (!learned) return;
  const total = learnedTotal(learned);
  const when = learnedPeriod(learned.days || 7);
  $("#featLearnedSum").textContent = total
    ? `Learned ${total} thing${total === 1 ? "" : "s"} ${when}`
    : `Nothing learned ${when}`;
  const list = $("#featLearnedList");
  list.textContent = "";
  learnedLines(learned).forEach((t) => list.appendChild(el("li", null, t)));
  // Nothing to open: the sentence is the whole of it.
  box.classList.toggle("empty", !total);
  if (!total) box.open = false;
}

// The week's study session (panel/weekly_study.py): when the next one is,
// or why one that is due has not started.
function paintStudy(study) {
  const p = $("#featStudy");
  if (!p) return;
  p.hidden = !(study && study.next_at);
  if (p.hidden) return;
  let next = `next on ${shortDate(study.next_at)}`;
  if (study.held) next = `the next one is waiting: ${study.held}`;
  else if (study.due) next = "the next one is tonight";
  p.textContent = `brAIn studies one part of the house a week, at night; ${next}.`;
}

// A learning loop quiet for a fortnight, under the switch (#1906): stalled,
// or what it is waiting on. Said in the open, never behind a fold.
function paintQuiet(quiet) {
  const list = $("#featQuiet");
  if (!list) return;
  const rows = Array.isArray(quiet) ? quiet : [];
  list.textContent = "";
  list.hidden = !rows.length;
  for (const q of rows) {
    const li = el("li", q.stalled ? "stalled" : null);
    if (q.stalled) li.appendChild(el("b", null, "Stalled. "));
    li.appendChild(document.createTextNode(String(q.text || "")));
    list.appendChild(li);
  }
}

async function loadFeatures() {
  loadConnectorSwitch();
  try {
    featState = await api("api/features");
  } catch (e) {
    $("#featNote").textContent = e.message;
    return;
  }
  paintFeatures();
}

// ⚙ › Features › Claude connector: brAIn's own MCP server at
// /api/brain/mcp for Claude and Claude Duet. The box is the integration's
// switch (`switch.brain_system_claude_connector`), read and pressed through
// `api/claude-connector`, so an automation that drives the entity shows
// here. Under it: the address and how to add it, or what is missing.
async function loadConnectorSwitch() {
  const inp = $("#featConnector");
  const box = $("#featConnectorBox");
  if (!inp || !box) return;
  let out;
  try {
    out = await api("api/claude-connector");
  } catch (e) {
    inp.disabled = true;
    box.textContent = "Home Assistant did not answer. Try again in a moment.";
    return;
  }
  paintConnector(out);
}

function paintConnector(out) {
  const inp = $("#featConnector");
  const box = $("#featConnectorBox");
  const known = out.brain_switch === "on" || out.brain_switch === "off";
  inp.checked = out.brain_switch === "on";
  inp.disabled = !known;
  box.textContent = "";
  // How to connect is for somebody who switched it on, or who has to fix
  // something before they can.
  if (known && !inp.checked) return;
  const steps = el("ol", "srcsteps");
  const step = (text) => { steps.appendChild(el("li", null, text)); };
  if (!known) {
    step("Restart Home Assistant once (Settings › System › Restart) to finish updating brAIn. "
      + "This switch works after that.");
  }
  if (out.brain_url) {
    step("In Claude, Settings › Connectors › Add custom connector (in Claude Duet, Plugins or "
      + "Connections). Paste this address.");
    step("For the OAuth client, use Claude's published identity. Sign in to Home Assistant as "
      + "an administrator.");
  } else {
    step("Claude connects from the internet over https, so Home Assistant needs an https "
      + "address from outside: Settings › System › Network, or Home Assistant Cloud.");
  }
  step("Ask Claude to check on something in your home.");
  box.appendChild(steps);
  if (out.brain_url) {
    const row = el("div", "srcaddr");
    row.appendChild(el("code", null, out.brain_url));
    const copy = el("button", "btn small", "Copy");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      toast(await copyText(out.brain_url) ? "Address copied" : out.brain_url);
    });
    row.appendChild(copy);
    box.appendChild(row);
  }
}

$("#featConnector").addEventListener("change", async () => {
  const inp = $("#featConnector");
  const want = inp.checked;
  inp.disabled = true;
  try {
    const out = await api("api/claude-connector", { method: "POST", body: JSON.stringify({ on: want }) });
    paintConnector(out);
    toast(want ? "The Claude connector is on. Claude can use brAIn's tools."
      : "The Claude connector is off. Claude is refused.");
  } catch (e) {
    inp.checked = !want;
    inp.disabled = false;
    toast(e.message);
  }
});

const FEATURE_SAID = {
  morph: ["The Morph UI tab is on. brAIn builds the first dashboard from your floors and rooms.",
    "The Morph dashboard is off. Its files and history are kept."],
  personality: ["brAIn speaks as the personality you gave it.",
    "brAIn is brAIn again. The personality is kept for when you switch it back on."],
  learning_loop: ["The learning loop is on: brAIn learns from this house and improves itself here.",
    "The learning loop is off: brAIn learns and changes nothing on its own."],
};

document.querySelectorAll("input[data-feature]").forEach((inp) =>
  inp.addEventListener("change", async () => {
    const key = inp.dataset.feature;
    const want = inp.checked;
    inp.disabled = true;
    try {
      featState = await api("api/features", { method: "PUT", body: JSON.stringify({ [key]: want }) });
      paintFeatures();
      toast(FEATURE_SAID[key][want ? 0 : 1]);
      shellPost({ features: true });
      refreshStatus().catch(() => {});
    } catch (e) {
      inp.checked = !want;
      toast(e.message);
    } finally {
      inp.disabled = false;
    }
  }));
// The development switch saves through the devloop's route; the switches'
// file follows it, and the summary is read again.
$("#setDevloop").addEventListener("change", () => setTimeout(() => loadFeatures(), 400));
// A section named in a sentence ("switched on in Features") is a link to
// it, not a button: it goes somewhere and does nothing.
document.querySelectorAll("[data-open-sec]").forEach((b) =>
  b.addEventListener("click", (ev) => { ev.preventDefault(); showSettingsSection(b.dataset.openSec); }));

// -------------------------------------------------------- ⚙ › Dashboard
//
// Morph's own Settings page until 4.0. Drawn from Morph's service's mirror
// and changed through its request folder (`api/morph/*`, morph_service.py).
// "This device" is the browser's own: the shell and this page share Home
// Assistant's origin, so Morph reads what is set here as it is set.

let dashState = null;
let dashHist = null;
let dashRegenSure = false;
let dashDrawn = [];       // each part of the section, as it was last drawn

const DASH_PICKS = {
  tell_model: [["", "brAIn's default"], ["sonnet", "Sonnet"], ["opus", "Opus"], ["haiku", "Haiku"]],
  hold_ms: [[400, "Quick"], [540, "Normal"], [800, "Slow"]],
  learning_hours: [[12, "Twice a day"], [24, "Daily"], [72, "Every 3 days"], [168, "Weekly"]],
  learn_model: [["", "brAIn's default"], ["haiku", "Haiku"], ["sonnet", "Sonnet"], ["opus", "Opus"]],
};
const DASH_WHO = { person: "You", brain: "brAIn", learning: "Learning", outside: "Outside", morph: "Morph" };

function dashPick(key, label, value) {
  const opts = DASH_PICKS[key].map(([v, name]) =>
    `<option value="${esc(String(v))}"${String(v) === String(value) ? " selected" : ""}>${esc(name)}</option>`).join("");
  return `<label for="dash_${key}">${esc(label)}</label>`
    + `<select id="dash_${key}" class="sel selin" data-dash-set="${key}" data-num="${typeof DASH_PICKS[key][0][0] === "number"}">${opts}</select>`;
}

function dashSwitch(key, title, body, on) {
  return `<div class="setgroup"><div class="setrow top"><label class="check bigcheck">`
    + `<input class="tog" type="checkbox" id="dash_${key}" data-dash-bool="${key}"${on ? " checked" : ""}>`
    + `<span><b>${esc(title)}</b><span class="subtext">${esc(body)}</span></span></label></div></div>`;
}

// ⚙ › Dashboard › Header tabs: each tab's name and icon (`applyHeaderTabs`).
function dashTabsHtml(own) {
  return Object.keys(TAB_DEFAULTS).map((tab) => {
    const [label, icon] = TAB_DEFAULTS[tab];
    const mine = own[tab] || {};
    const pick = TAB_ICONS[mine.icon] ? mine.icon : icon;
    const opts = Object.keys(TAB_ICONS).map((k) =>
      `<option value="${k}"${k === pick ? " selected" : ""}>${esc(TAB_ICON_WORDS[k])}</option>`).join("");
    return `<div class="setgrid dashtab"><div><label for="dashTab_${tab}">${esc(label)} tab's name</label>`
      + `<input id="dashTab_${tab}" type="text" maxlength="24" autocomplete="off" data-dash-tab="${tab}" data-part="label" value="${esc(mine.label || "")}" placeholder="${esc(label)}"></div>`
      + `<div><label for="dashTabIcon_${tab}">Its icon</label>`
      + `<select id="dashTabIcon_${tab}" class="sel selin" data-dash-tab="${tab}" data-part="icon">${opts}</select></div></div>`;
  }).join("");
}

function dashTabsValue() {
  const out = {};
  Object.keys(TAB_DEFAULTS).forEach((tab) => {
    const label = ($(`#dashTab_${tab}`) || {}).value || "";
    const icon = ($(`#dashTabIcon_${tab}`) || {}).value || "";
    const row = {};
    if (label.trim()) row.label = label.trim();
    if (icon && icon !== TAB_DEFAULTS[tab][1]) row.icon = icon;
    if (Object.keys(row).length) out[tab] = row;
  });
  return out;
}

// What brAIn has learned, a line each, under a heading per part of the page
// ("# Hall") once a line is about one.
function dashLessonsText(lines) {
  return lines.map((x, i) => (x.startsWith("# ") ? (i ? "\n" : "") + x : "- " + x)).join("\n");
}

function renderDashboard() {
  const body = $("#dashBody");
  if (!body) return;
  const st = dashState || {};
  if (!st.settings) {
    body.innerHTML = `<p class="hint">The dashboard's service has not answered yet. It starts within
      a minute of the Morph dashboard being switched on in
      <a class="linkish" href="#" data-dash-act="features">Features</a>.</p>`;
    return;
  }
  const s = st.settings;
  const L = st.learning || {};
  const sc = L.scorecard || {};
  const learningOn = !!(featState ? featState.learning_loop : s.learning);
  const lessonParts = (L.lessons || []).some((x) => x.startsWith("# "));
  const code = st.code || [];
  const parts = [];
  parts.push((st.version ? `<p class="hint tight">Morph ${esc(st.version)}</p>` : "")
    + (st.brain && st.brain.state && st.brain.state !== "ok" ? `<p class="hint">${esc(st.brain.sentence || "")}</p>` : ""));
  parts.push(`<h4 class="sethead first">Changes</h4>`
    + dashPick("tell_model", "Model for changes", s.tell_model)
    + dashPick("hold_ms", "How long a hold takes", s.hold_ms)
    + `<p class="hint tight">In Edit, hold anything and tell brAIn what to change. Every change is one entry in History below, with an Undo.</p>`);
  // Saved here before the header's switch held the choice: where a screen
  // whose switch was never pressed still starts, and all a screen with no
  // header (not an administrator's) has, so it can be let go here.
  const pin = { dark: "Dark", light: "Light", medium: "Medium" }[s.theme];
  const held = pin || (s.dark_shade === "medium" ? "Medium when it is dark" : "");
  parts.push(`<h4 class="sethead">Appearance</h4><p class="hint tight">Auto, Light, Medium and Dark are the switch in the header. A press changes brAIn and Home Assistant on this screen only.</p>`
    + (held ? `<p class="hint tight">Until its switch is pressed, a screen shows the dashboard ${held}, as it was set here before.</p>`
      + `<div class="row"><button type="button" class="btn" data-dash-act="unhold" data-v="${pin ? "theme" : "dark_shade"}">Stop using ${held}</button></div>` : "")
    + dashSwitch("reduce_motion", "Reduce motion", "Things move straight to where they belong instead of springing there.", s.reduce_motion));
  parts.push(`<h4 class="sethead">Header tabs</h4>` + dashTabsHtml(s.header_tabs || {})
    + `<p class="hint tight">The name and icon of each tab in the header, on every device of the house. A blank name is the tab's own.</p>`
    + `<p class="hint tight">What the top bar's mark shows (the logo, the assistant's name or your own) is set in <a class="linkish" href="#" data-dash-act="header_mark">Personality › Header</a>.</p>`);
  parts.push(`<h4 class="sethead">Learning loop</h4>`
    + (learningOn ? "" : `<p class="hint">The learning loop is off in <a class="linkish" href="#" data-dash-act="features">Features</a>, so nothing below runs on its own.</p>`)
    + dashPick("learning_hours", "How often", s.learning_hours)
    + dashPick("learn_model", "Model for learning", s.learn_model)
    + `<div class="row"><button type="button" class="btn" data-dash-act="learn"${learningOn ? "" : " disabled"}>Learn now</button>`
    + `<span class="hint tight">${esc(L.running ? "A pass is running…" : L.last_note || "No pass has run yet.")}${L.last_pass ? " · " + esc(timeAgo(new Date(L.last_pass * 1000).toISOString())) : ""}</span></div>`
    + `<p class="hint tight">${sc.done || 0} suggestions done · ${sc.declined || 0} declined · ${sc.tells_kept || 0} of ${sc.tells || 0} brAIn changes kept · ${sc.lessons || 0} lessons</p>`
    + `<label for="dashLessons">What brAIn has learned about this household</label>`
    + `<textarea id="dashLessons" rows="${lessonParts ? 12 : 6}" spellcheck="false">${esc(dashLessonsText(L.lessons || []))}</textarea>`
    + `<p class="hint tight">One per line, yours to edit. Every change brAIn makes to the dashboard reads them. ${lessonParts
      ? "The lines under a heading are about that part of the page, and brAIn follows them first when it changes that part."
      : "A line about one room or card goes under a heading with its name, like “# Kitchen”."}</p>`
    + `<div class="row"><button type="button" class="btn" data-dash-act="lessons">Save lessons</button></div>`
    + dashKeepsHtml(L.keeps || []));
  const codeRows = code.length ? code.map((r) => `<div class="drow"><span><b>${esc(r.name)}</b>${r.kind === "new" ? " (new)" : ""} · ${esc(r.status === "paused" ? "paused by an update: Morph's own is running" : "in use")}</span>`
    + `<button type="button" class="btn small" data-dash-act="code_reset" data-v="${esc(r.name)}">Remove my change</button></div>`).join("")
    : `<p class="hint tight">None. brAIn can change any part of the dashboard's own code; ask in Edit.</p>`;
  parts.push(`<h4 class="sethead">Changes to the dashboard's own code</h4>${codeRows}`
    + (code.some((r) => r.status === "paused") ? `<p class="hint tight">A paused change is updated from the note on the dashboard.</p>` : ""));
  const hist = dashHist == null ? `<p class="hint tight">Reading…</p>`
    : dashHist.length ? dashRuns(dashHist).map(dashRunHtml).join("")
      : `<p class="hint tight">No history yet.</p>`;
  parts.push(`<h4 class="sethead">History</h4><p class="hint tight">Every change to the dashboard — yours, brAIn's, or a suggestion you approved. Undo reverts one change; Restore puts the dashboard, its cards and any change to its own code back as they were then. Lessons, and Home Assistant dashboards brAIn keeps, stay as they are now.</p>${hist}`);
  parts.push(`<h4 class="sethead">Rebuild</h4><p class="hint tight">The dashboard is /config/morph/dashboard.yaml. Rebuilding makes a fresh one from your floors and rooms; the current one stays in History.</p>`
    + `<div class="row"><button type="button" class="btn" data-dash-act="regenerate">${dashRegenSure ? "Press again to rebuild" : "Rebuild from the house"}</button></div>`);
  if (body.querySelectorAll(":scope > .dashpart").length !== parts.length) {
    body.innerHTML = '<div class="dashpart"></div>'.repeat(parts.length);
    dashDrawn = [];
  }
  parts.forEach((html, i) => dashDrawPart(body.children[i], html, i));
}

// The history with each run of edits made outside Morph as one row: somebody
// saving a file as they work is one piece of work, not a commit a minute.
// The same rule as the layer's own History (morph/frontend/util.js, `runsOf`).
function dashRuns(log) {
  const runs = [];
  log.forEach((h) => {
    const run = runs[runs.length - 1];
    if (run && h.who === "outside" && run[0].who === "outside" && run[0].at - h.at <= 3600) run.push(h);
    else runs.push([h]);
  });
  return runs;
}

function dashRunHtml(run) {
  const when = (h) => `${shortDate(h.at)}, ${fmtClock(h.at)}`;
  const rows = run.map((h) => `<div class="drow"><span><b>${esc(DASH_WHO[h.who] || h.who || "")}</b> · ${esc(h.message || "")} · <span class="hint">${esc(when(h))}</span></span>`
    + `<span class="row"><button type="button" class="btn small" data-dash-act="undo_commit" data-v="${esc(h.sha)}">Undo</button>`
    + `<button type="button" class="btn small" data-dash-act="restore" data-v="${esc(h.sha)}">Restore</button></span></div>`).join("");
  if (run.length === 1) return rows;
  const said = [...new Set(run.map((h) => h.message || ""))];
  const last = run[run.length - 1];
  return `<details class="dashrun" id="dashrun-${esc(last.sha)}"><summary><span><b>${esc(DASH_WHO.outside)}</b> · ${run.length} edits · `
    + `${esc(said.length === 1 ? said[0] : `${said[0]}, and ${said.length - 1} other${said.length > 2 ? "s" : ""}`)} · `
    + `<span class="hint">${esc(`${when(last)} to ${fmtClock(run[0].at)}`)}</span></span></summary>${rows}</details>`;
}

// One part, drawn again only when it reads differently, and never under
// somebody typing in it: a box taken away in the middle of a word saves the
// half of it. Lessons not saved yet stay in their box.
function dashDrawPart(box, html, i) {
  const active = box.contains(document.activeElement) ? document.activeElement : null;
  if (dashDrawn[i] === html || (active && active.matches("textarea, input[type=text]"))) return;
  const ta = box.querySelector("#dashLessons");
  const lessons = ta && ta.value !== ta.defaultValue ? ta.value : null;
  const open = [...box.querySelectorAll("details[open][id]")].map((d) => d.id);
  box.innerHTML = html;
  dashDrawn[i] = html;
  open.forEach((id) => document.getElementById(id)?.setAttribute("open", ""));
  if (lessons != null) $("#dashLessons").value = lessons;
  if (active && active.id) $("#" + active.id)?.focus({ preventScroll: true });
}

// What the learning loop will not propose moving, hiding or removing: each
// No, or change put back by Undo or Restore, once, with every card and
// section it keeps, and Forget to let them be proposed again
// (`learning.keeps_listing`).
function dashKeepsHtml(keeps) {
  const rows = keeps.map((k) => `<div class="dashkeep"><span><b>${esc((k.names || [k.name]).join(", "))}</b> · `
    + `${esc(k.how === "undone" ? "you put it back after" : "you said No to")} `
    + `“${esc(k.said)}”</span>`
    + `<button type="button" class="btn small" data-dash-act="keep_clear" data-v="${esc(k.key)}">Forget</button></div>`).join("");
  return `<p class="dashkeephead">Kept as they are</p>`
    + (rows || `<p class="hint tight">Nothing yet. Say No to moving or removing a card, or put one back, and brAIn stops suggesting it.</p>`)
    + (rows ? `<p class="hint tight">brAIn won't suggest moving, hiding or removing these. Forget lets it suggest again.</p>` : "");
}

async function dashRequest(kind, payload) {
  try {
    return await api("api/morph/request", { method: "POST", body: JSON.stringify({ kind, payload: payload || {} }) });
  } catch (e) {
    return { ok: false, error: e.message };
  }
}

async function loadDashboard() {
  try { dashState = await api("api/morph/state"); } catch (e) { dashState = {}; }
  if (dashState && dashState.settings) applyHeaderTabs(dashState.settings.header_tabs || {});
  if (!featState) loadFeatures().then(renderDashboard);
  renderDashboard();
  const h = await dashRequest("history", { limit: 60 });
  dashHist = h && h.ok !== false ? (h.log || []) : [];
  renderDashboard();
}

$("#dashBody").addEventListener("change", async (ev) => {
  const t = ev.target;
  if (t.dataset.dashTab) {
    const tabs = dashTabsValue();
    const r = await dashRequest("settings", { patch: { header_tabs: tabs } });
    if (r.ok) {
      dashState = { ...dashState, settings: r.settings };
      applyHeaderTabs((r.settings || {}).header_tabs || tabs);
      toast("Saved for every device of the house.");
    } else { dashDrawn = []; toast(r.error || "Not saved."); }
    renderDashboard();
    return;
  }
  const key = t.dataset.dashSet || t.dataset.dashBool;
  if (!key) return;
  const value = t.dataset.dashBool ? t.checked : t.dataset.num === "true" ? Number(t.value) : t.value;
  const r = await dashRequest("settings", { patch: { [key]: value } });
  if (r.ok) { dashState = { ...dashState, settings: r.settings }; toast("Saved."); }
  else { dashDrawn = []; toast(r.error || "Not saved."); }   // the control goes back
  renderDashboard();
});

$("#dashBody").addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-dash-act]");
  if (!b) return;
  const act = b.dataset.dashAct;
  const v = b.dataset.v || "";
  if (act === "features") { ev.preventDefault(); showSettingsSection("features"); return; }
  if (act === "header_mark") { ev.preventDefault(); showSettingsSection("personality"); return; }
  if (act === "regenerate" && !dashRegenSure) { dashRegenSure = true; renderDashboard(); return; }
  b.disabled = true;
  let r;
  if (act === "learn") r = await dashRequest("learn_now");
  else if (act === "lessons") {
    const ta = $("#dashLessons");
    const typed = ta.value;
    const lessons = typed.split("\n").map((x) => x.replace(/^[-*]\s*/, "").trim()).filter(Boolean);
    r = await dashRequest("lessons", { lessons });
    if (r && r.ok) ta.defaultValue = typed;
  } else if (act === "code_reset") r = await dashRequest("code_reset", { name: v });
  else if (act === "undo_commit" || act === "restore") r = await dashRequest(act, { sha: v });
  else if (act === "keep_clear") r = await dashRequest(act, { key: v });
  else if (act === "unhold") r = await dashRequest("settings", { patch: v === "theme" ? { theme: "auto" } : { dark_shade: "dark" } });
  else if (act === "regenerate") { dashRegenSure = false; r = await dashRequest("regenerate"); }
  b.disabled = false;
  const said = { learn: "Learning pass started. A layout change, or two rules that disagree, is asked on the dashboard; anything else arrives in Needs you.",
    lessons: "Lessons saved.", code_reset: "The dashboard's own copy is back. Reload the dashboard to see it.",
    undo_commit: "Put back.", restore: "Restored that version. Undo is in History.",
    keep_clear: "Forgotten. brAIn may suggest it again.", regenerate: "Rebuilt from the house.",
    unhold: "Every screen follows its own light or dark now." };
  toast(r && r.ok ? said[act] : (r && r.error) || "That did not work.");
  loadDashboard();
});

// ---- ⚙ › Minecraft: brAIn's companion in BRUH Minecraft -------------------
// The faculty runs in the integration (custom_components/brain/minecraft.py);
// this is its settings — on/off, the family, bedtime, the limits (0 is no
// limit, where they all start), the models — and what it did, with Undo
// (BRUH Minecraft's own action log). Shown only while BRUH Minecraft's
// integration answers.
const mcState = { data: null };
const MC_MODEL_WORDS = { "": "Default", haiku: "Haiku (quick)", sonnet: "Sonnet", opus: "Opus (strongest)" };
const MC_BUDGETS = [
  ["daily_turns", "Replies and greetings a day", "Each time brAIn writes words in the game."],
  ["daily_actions", "Things it does in the world a day", "Hellos, visits and anything it puts out on its own."],
  ["per_session", "Things it does for one player in one sitting", "Counted from when they join."],
];

// The row and the section are not in the page until BRUH Minecraft's
// integration answers: a house without it has the same ⚙ as before, row
// for row (tests/manual/measure-settings.mjs counts them).
function ensureMinecraftSection() {
  if ($("#setsecMinecraft")) return $("#setNavMinecraft");
  const after = document.querySelector('#setNav .setnavbtn[data-sec="personality"]');
  const secAfter = $("#setsecPersonality");
  if (!after || !secAfter) return null;
  const nav = document.createElement("button");
  nav.type = "button";
  nav.className = "setnavbtn";
  nav.dataset.sec = "minecraft";
  nav.id = "setNavMinecraft";
  nav.setAttribute("role", "tab");
  nav.setAttribute("aria-controls", "setsecMinecraft");
  nav.innerHTML = '<span class="setnavname">Minecraft</span><span class="setnavsum" id="setSumMinecraft">brAIn, playing with your family</span>';
  nav.addEventListener("click", () => showSettingsSection("minecraft"));
  after.after(nav);
  const sec = document.createElement("section");
  sec.className = "setsec";
  sec.id = "setsecMinecraft";
  sec.dataset.sec = "minecraft";
  sec.setAttribute("role", "tabpanel");
  sec.hidden = true;
  sec.innerHTML = '<header class="setsechead"><button type="button" class="setback" aria-label="All settings">‹ Settings</button>'
    + '<h2 class="setsecname">Minecraft</h2></header>'
    + '<div class="setsecbody"><div id="mcBody">Open this section to load the Minecraft settings.</div></div>';
  sec.querySelector(".setback").addEventListener("click", () => showSettingsIndex());
  secAfter.after(sec);
  return nav;
}

async function syncMinecraftNav() {
  try {
    const d = await api("api/minecraft");
    mcState.data = d;
    if (!d.present) {
      const old = $("#setNavMinecraft");
      if (old) old.hidden = true;
      return;
    }
    const nav = ensureMinecraftSection();
    if (!nav) return;
    nav.hidden = !d.present;
    if (d.present) {
      setSummary("setSumMinecraft", d.settings.enabled
        ? `${d.name} plays with ${d.settings.people.length || "nobody yet"}${d.settings.people.length ? " on the list" : ""}`
        : "Off");
    }
  } catch (e) {
    const nav = $("#setNavMinecraft");
    if (nav) nav.hidden = true;
  }
}

// The rows every other section of ⚙ is built from: a switch, a field with
// its line under it, and something listed with its press on the right.
function mcSwitch(id, title, body, on, more = "") {
  return `<div class="setrow top"><label class="check bigcheck"><input id="${id}" class="tog" type="checkbox"${more}${on ? " checked" : ""}>
    <span><b>${title}</b><span class="subtext">${body}</span></span></label></div>`;
}

function mcField(id, label, control, hint = "") {
  return `<label for="${id}">${label}</label>${control}${hint ? `<p class="hint tight">${hint}</p>` : ""}`;
}

function mcRow(title, lines, button = "") {
  return `<div class="schedrow"><div><b>${title}</b>${lines}</div>${button}</div>`;
}

const mcGroup = (rows, none) => (rows.length ? `<div class="setgroup">${rows.join("")}</div>` : `<p class="hint">${none}</p>`);

// Each box is titled with the person's own name, as it is typed.
const mcWho = (name) => String(name || "").trim() || "New person";
const mcRemoveWords = (name) => `Remove ${String(name || "").trim() || "this person"}`;

// A child's own bedtime: a time in the evening, and the evenings it is for
// (0 is Monday, as `minecraft_rules` counts them).
const MC_BEDTIMES = [...Array(33)].map((_, n) => 17 * 60 + n * 15);
const mcTime = (at) => `${String(Math.floor(at / 60) % 24).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`;
const mcSaid = (time) => fmtHour(...time.split(":").map(Number));

function mcBedtimeRow(p, i) {
  const at = p.bedtime || "";
  const times = MC_BEDTIMES.map(mcTime);
  if (at && !times.includes(at)) times.unshift(at);
  const days = (at && p.bedtime_days) || DAY_NAMES.map((_, d) => d);
  const opt = (value, label) => `<option value="${esc(value)}"${value === at ? " selected" : ""}>${esc(label)}</option>`;
  const day = (word, d) => `<button type="button" class="pill${days.includes(d) ? " active" : ""}" data-mcday="${d}" aria-pressed="${days.includes(d)}">${word}</button>`;
  return `<div class="setgroupfield mcbed">
      ${mcField(`mcBed${i}`, "Bedtime", `<select id="mcBed${i}" class="sel selin" data-k="bedtime">${opt("", "None of their own")}${times.map((t) => opt(t, mcSaid(t))).join("")}</select>`)}
      <div class="pillseg" role="group" aria-label="Evenings with this bedtime"${at ? "" : " hidden"}>${DAY_NAMES.map(day).join("")}</div>
      <p class="hint tight" role="status">${esc(mcOwnBedtimeWords(at, days))}</p>
    </div>`;
}

function mcOwnBedtimeWords(at, days) {
  if (!at) return "";
  if (!days.length) return "Pick an evening, or it never applies.";
  return `${mcState.data.name} says when ten minutes are left, and goodnight by name at ${mcSaid(at)}. Nothing new starts for them after that, until ${fmtHour(5)}.`
    + (at < "05:00" ? " After midnight still counts as the evening before." : "");
}

function mcDaysOf(row) {
  return [...row.querySelectorAll('[data-mcday][aria-pressed="true"]')].map((b) => Number(b.dataset.mcday));
}

function mcSyncBedtime(row) {
  const at = row.querySelector('[data-k="bedtime"]').value;
  row.querySelector(".pillseg").hidden = !at;
  row.querySelector("[role=status]").textContent = mcOwnBedtimeWords(at, mcDaysOf(row));
}

function mcPersonRow(p, i) {
  const role = (r) => `<option value="${r}"${p.role === r ? " selected" : ""}>${r === "child" ? "Child" : "Grown-up"}</option>`;
  const box = (id, k, max, value) => `<input id="${id}${i}" type="text" maxlength="${max}" data-k="${k}"${k === "players" ? ' autocapitalize="off" spellcheck="false"' : ""} value="${esc(value)}">`;
  const fields = [
    mcField(`mcPerson${i}`, "Name", box("mcPerson", "person", 40, p.person || "")),
    mcField(`mcRole${i}`, "Plays as", `<select id="mcRole${i}" class="sel selin" data-k="role">${role("child")}${role("reader")}</select>`),
    mcField(`mcPlayers${i}`, "In-game names", box("mcPlayers", "players", 120, (p.players || []).join(", ")), "Separated by commas. Bedrock names keep their leading dot."),
    mcField(`mcNicks${i}`, "Nicknames in chat", box("mcNicks", "nicknames", 120, (p.nicknames || []).join(", ")), "What a server script shows instead of the in-game name, if anything."),
  ];
  return `<div class="setgroup mcperson" data-i="${i}" role="group" aria-labelledby="mcWho${i}">
    <div class="setgroupfield"><h5 class="sethead first" id="mcWho${i}" data-private>${esc(mcWho(p.person))}</h5>
      <div class="setfields">${fields.map((f) => `<div class="setfield">${f}</div>`).join("")}</div></div>
    ${p.role === "reader" ? mcTrustedToggle(p, i) : mcBedtimeRow(p, i)}
    <div class="setgroupfield"><button type="button" class="btn mcremove" data-i="${i}" data-private>${esc(mcRemoveWords(p.person))}</button></div>
  </div>`;
}

// "Can ask for anything": a grown-up's row only (a child's never shows it,
// and the rules read a child's flag as off). It is used only for a name the
// server checks, so a row that has it on says so when the server does not.
function mcAccountsChecked(p) {
  const acc = (mcState.data && mcState.data.accounts) || null;
  if (!acc || !Object.keys(acc).length) return null;
  const names = p.players || [];
  if (!names.length) return null;
  return names.some((n) => (/^[.*]/.test(n) ? acc.bedrock : acc.java));
}

function mcTrustedToggle(p, i) {
  const checked = mcAccountsChecked(p);
  const warn = p.trusted && checked === false
    ? `<p class="hint setgroupnote warn">Turned on, but the server doesn't check accounts for <span data-private>${esc(p.person || "this person")}</span>'s names, so it isn't used — anyone could type as them. Their requests stay in the game.</p>`
    : "";
  return mcSwitch(`mcTrusted${i}`, "Can ask for anything",
    `The house and full control of the server, like talking to brAIn's chat. A house change follows ⚙ › Permissions: it waits for your Yes in ${esc(viewName("findings"))} (and on your phone) unless brAIn may act without asking.`,
    p.trusted, ' data-k="trusted"') + warn;
}

function mcModelSelect(id, value, defaults) {
  const opts = (mcState.data.model_choices || [""]).map((m) => `<option value="${esc(m)}"${m === (value || "") ? " selected" : ""}>${esc(m ? MC_MODEL_WORDS[m] || m : `Default (${defaults.model})`)}</option>`).join("");
  return `<select id="${id}" class="sel selin">${opts}</select>`;
}

function mcEffortSelect(id, value, defaults) {
  const opts = [""].concat(mcState.data.efforts || []).map((e) => `<option value="${esc(e)}"${e === (value || "") ? " selected" : ""}>${esc(e || `Default (${defaults.effort})`)}</option>`).join("");
  return `<select id="${id}" class="sel selin">${opts}</select>`;
}

function mcActsHtml(d) {
  return mcGroup((d.actions || []).slice(0, 20).map((a) => mcRow(esc(a.text || a.kind),
    `<p class="schedmeta">${esc(fmtWhen(a.t || 0))} · ${esc(a.status)}</p>`,
    a.undoable ? `<button type="button" class="btn" data-mcundo="${esc(a.id)}" aria-label="Undo: ${esc(a.text || a.kind)}">Undo</button>` : "")), "Nothing yet.");
}

function mcApprovalsHtml(d) {
  const words = {
    waiting: "Waiting for an answer", done: "Approved and done", failed: "Approved, didn't work",
    denied: "Not approved", expired: "Nobody answered in time",
  };
  const rows = (d.approvals || []).map((a) => mcRow(esc(a.what || ""),
    `<p class="schedmeta">${esc([a.person, words[a.status] || a.status].filter(Boolean).join(" · "))}</p>`,
    a.status === "waiting" ? `<button type="button" class="btn" data-mcgo="findings">Open ${esc(viewName("findings"))}</button>` : ""));
  return rows.length ? `<h4 class="sethead">Asked to approve</h4><div data-private>${mcGroup(rows)}</div>` : "";
}

function mcTalksHtml(d) {
  return mcGroup((d.talks || []).slice(0, 12).map((t) => mcRow(
    esc(t.person || t.player || "") + (t.trusted ? " (can ask for anything)" : ""),
    (t.said ? `<div>“${esc(t.said)}”</div>` : "") + (t.reply ? `<p class="schedmeta">→ ${esc(t.reply)}</p>` : "")
      + (t.status === "not_shown" ? `<p class="schedmeta">Never showed in the game${t.note ? `: ${esc(t.note)}` : "."}</p>` : ""))),
  "Nobody has talked to it yet.");
}

// Bedtime, by name: the toggles and schedules the server lists, what is
// saved first and as it was written (`_bedtime_choices`), and the typed
// `entity=state` for anything a list cannot say.
const MC_BEDTIME_OTHER = "other";

function mcBedtimeHtml(d) {
  const saved = d.settings.bedtime_entity || "";
  const rows = d.bedtime_choices || [];
  const opt = (value, label) => `<option value="${esc(value)}"${value === saved ? " selected" : ""}>${esc(label)}</option>`;
  return `<div class="setgroup"><div class="setgroupfield">
      ${mcField("mcBedtime", "Bedtime follows", `<select id="mcBedtime" class="sel selin">${opt("", "Nothing")}${rows.map((r) => opt(r.value, r.label)).join("")}${opt(MC_BEDTIME_OTHER, "Something else…")}</select>`)}
      <div id="mcBedtimeOther" hidden>${mcField("mcBedtimeText", "Entity", '<input id="mcBedtimeText" type="text" maxlength="160" autocapitalize="off" spellcheck="false">',
    "Bedtime is while it is on, like switch.night_mode. For another state, add it: binary_sensor.bedroom_door=off.")}</div>
      <p class="hint tight" id="mcBedtimeSays" role="status">${esc(mcBedtimeWords(d, saved))}</p>
    </div></div>`;
}

function mcBedtimeWords(d, value) {
  const row = (d.bedtime_choices || []).find((r) => r.value === value);
  if (row) return `Bedtime is while ${row.when}, for every child. They get a goodnight, and nothing new starts for them.`;
  return value ? "" : "Only a bedtime of a child's own, in the family above, counts.";
}

function mcBedtimeValue() {
  const v = $("#mcBedtime").value;
  return v === MC_BEDTIME_OTHER ? $("#mcBedtimeText").value.trim() : v;
}

function renderMinecraft() {
  const d = mcState.data;
  const body = $("#mcBody");
  if (!d || !d.present) {
    body.innerHTML = `<p class="hint">Install BRUH Minecraft and its Home Assistant integration to have ${esc((d && d.name) || "brAIn")} play in the world with your family.</p>`;
    return;
  }
  const s = d.settings;
  const today = d.today || {};
  const name = esc(d.name);
  const call = esc(d.name.toLowerCase());
  const pick = (id, all, value, word) => `<select id="${id}" class="sel selin">${all.map((n) => `<option value="${n}"${n === value ? " selected" : ""}>${n}${word}</option>`).join("")}</select>`;
  const field = (...f) => `<div class="setgroupfield">${mcField(...f)}</div>`;
  const pair = (...fields) => `<div class="setgroupfield"><div class="setfields">${fields.map((f) => `<div class="setfield">${f}</div>`).join("")}</div></div>`;
  const spent = { daily_turns: today.turns, daily_actions: today.actions };
  body.innerHTML = `
    <p class="hint">${name} plays in the world under this name (⚙ › Personality). Anyone on the list can talk to it in the game's chat; a grown-up's commands start with “${name}” — “${call} help” lists them.</p>
    ${d.paused ? `<p class="hint featwarn">Paused in the game by <span data-private>${esc(d.paused_by || "a grown-up")}</span>. Saying “${call} start” there brings it back.</p>` : ""}
    <div class="setgroup">
      ${mcSwitch("mcEnabled", "Play in the Minecraft world", "Off: it says and does nothing in the game.", s.enabled)}
      ${mcSwitch("mcGreet", "Say hello when someone joins", "A short visit and a chime; a line in chat for a grown-up.", s.greet)}
      ${mcSwitch("mcEveryLine", "Answer every line from the family", `On: everything the family types in chat is for ${name}, and it stays quiet when a line isn't. Off: only lines that start with “${name}”.`, s.every_line !== false)}
      ${mcSwitch("mcSpyglass", "Give everyone a spyglass", `“${name}'s Spyglass” when they join. Point it at something and ${name} offers ideas to pick from.`, s.spyglass !== false)}
      ${mcSwitch("mcThoughts", `Show what ${name} is thinking`, `${name}'s allay stays by what it's building, with a small bubble over it saying what it's doing now and how each job is going. Everyone can see everyone's. Everyone gets “${name}'s Thoughts”, a book that opens the whole stream. Never in chat. Needs a Paper or Purpur server.`, s.thoughts !== false)}
    </div>
    <h4 class="sethead">Jobs</h4>
    <div class="setgroup">
      ${field("mcWorkers", "Jobs at once", pick("mcWorkers", [1, 2, 3, 4, 5], s.workers || 5, ""), "Bigger requests — a build, a room made over — become jobs that run while you keep playing. More than this wait their turn, and so does one in the same place as a job already going.")}
      ${field("mcJobMinutes", "Time for one job", pick("mcJobMinutes", d.job_minutes || [15, 30, 60, 90, 120], s.job_minutes || 60, " minutes"), `A job stops when this runs out, keeping what it built — say “${call} continue” in the game to pick it up. Saying stop, or cancelling it, ends it within seconds.`)}
    </div>
    <h4 class="sethead">The family</h4>
    <p class="hint">Only people on this list play with ${name}; anybody else is left alone. Everyone on it can ask for anything in the game — build, change, undo — and nothing new starts for a child at bedtime. The house is only ever a grown-up's with “Can ask for anything” on.</p>
    <div id="mcPeople">${mcPeopleHtml(s.people)}</div>
    <button type="button" class="btn" id="mcAddPerson">Add person</button>
    <h4 class="sethead">Bedtime for every child</h4>
    ${mcBedtimeHtml(d)}
    <h4 class="sethead">Limits</h4>
    <p class="hint">0 means no limit. ${name} answers one person's lines one at a time, and a line that comes in meanwhile is answered next.</p>
    <div class="setgroup">
      ${MC_BUDGETS.map(([k, label, hint]) => field(`mcBudget_${k}`, esc(label), `<input id="mcBudget_${k}" type="number" inputmode="numeric" min="0" step="1" value="${esc(s.budgets[k] || 0)}">`,
    `${esc(hint)}${k in spent ? ` So far today: ${esc(spent[k] || 0)}.` : ""}`)).join("")}
    </div>
    <h4 class="sethead">Models</h4>
    <div class="setgroup">
      ${pair(mcField("mcChatModel", "For answering in chat", mcModelSelect("mcChatModel", s.chat_model, d.defaults.chat)),
    mcField("mcChatEffort", "Effort for answering", mcEffortSelect("mcChatEffort", s.chat_effort, d.defaults.chat)))}
      ${pair(mcField("mcBuildModel", "For building", mcModelSelect("mcBuildModel", s.build_model, d.defaults.build)),
    mcField("mcBuildEffort", "Effort for building", mcEffortSelect("mcBuildEffort", s.build_effort, d.defaults.build)))}
    </div>
    <p class="hint">Default answers with the quick model, so a child is not kept waiting, and builds with the chat's own model.</p>
    <div class="row"><button type="button" class="btn primary" id="mcSave">Save</button>
      <span id="mcMsg" class="hint tight" role="status" aria-live="polite"></span></div>
    <h4 class="sethead">What it did</h4>
    <div id="mcActs" data-private>${mcActsHtml(d)}</div>
    ${mcApprovalsHtml(d)}
    <h4 class="sethead">Talked with</h4>
    <div data-private>${mcTalksHtml(d)}</div>`;
}

const mcPeopleHtml = (people) => people.map(mcPersonRow).join("") || '<p class="hint">Nobody yet.</p>';

function mcReadPeople() {
  return [...document.querySelectorAll("#mcPeople .mcperson")].map((f) => {
    const v = (k) => (f.querySelector(`[data-k="${k}"]`) || {}).value || "";
    const trusted = f.querySelector('[data-k="trusted"]');
    const bed = f.querySelector(".mcbed");
    return { person: v("person").trim(), role: v("role"),
             players: v("players").split(/[,\s]+/).filter(Boolean),
             nicknames: v("nicknames").split(",").map((n) => n.trim()).filter(Boolean),
             trusted: v("role") === "reader" && !!(trusted && trusted.checked),
             bedtime: v("bedtime"), bedtime_days: bed ? mcDaysOf(bed) : [] };
  });
}

async function loadMinecraft() {
  $("#mcBody").textContent = "Loading…";
  try {
    mcState.data = await api("api/minecraft");
  } catch (e) {
    $("#mcBody").textContent = "The Minecraft settings could not be read: " + e.message;
    return;
  }
  renderMinecraft();
}

document.addEventListener("click", async (ev) => {
  const t = ev.target;
  if (!(t instanceof Element) || !t.closest("#mcBody")) return;
  if (t.id === "mcAddPerson") {
    const people = mcReadPeople();
    people.push({ person: "", role: "child", players: [], nicknames: [] });
    $("#mcPeople").innerHTML = mcPeopleHtml(people);
    const last = document.querySelector(`#mcPerson${people.length - 1}`);
    if (last) last.focus();
  } else if (t.classList.contains("mcremove")) {
    const people = mcReadPeople().filter((_, i) => String(i) !== t.dataset.i);
    $("#mcPeople").innerHTML = mcPeopleHtml(people);
  } else if (t.dataset.mcday) {
    const on = t.getAttribute("aria-pressed") !== "true";
    t.setAttribute("aria-pressed", String(on));
    t.classList.toggle("active", on);
    mcSyncBedtime(t.closest(".mcbed"));
  } else if (t.dataset.mcgo) {
    switchView(t.dataset.mcgo);
  } else if (t.id === "mcSave") {
    const budgets = {};
    MC_BUDGETS.forEach(([k]) => { budgets[k] = Math.max(0, parseInt($(`#mcBudget_${k}`).value, 10) || 0); });
    const body = {
      enabled: $("#mcEnabled").checked, greet: $("#mcGreet").checked,
      every_line: $("#mcEveryLine").checked, spyglass: $("#mcSpyglass").checked,
      thoughts: $("#mcThoughts").checked,
      workers: parseInt($("#mcWorkers").value, 10) || 5,
      job_minutes: parseInt($("#mcJobMinutes").value, 10) || 60,
      people: mcReadPeople().filter((p) => p.person || p.players.length),
      bedtime_entity: mcBedtimeValue(), budgets,
      chat_model: $("#mcChatModel").value, chat_effort: $("#mcChatEffort").value,
      build_model: $("#mcBuildModel").value, build_effort: $("#mcBuildEffort").value,
    };
    t.disabled = true;
    try {
      // Drawn from the answer, so the page neither empties nor jumps and
      // the line under Save is still there to read.
      const out = await api("api/minecraft", { method: "PUT", body: JSON.stringify(body) });
      mcState.data = { ...mcState.data, present: true, ...out };
      renderMinecraft();
      $("#mcMsg").textContent = "Saved. It takes effect in the game within a minute.";
      $("#mcSave").focus({ preventScroll: true });
      syncMinecraftNav();
    } catch (e) {
      $("#mcMsg").textContent = "Not saved: " + e.message.replace(/^Not saved\. /, "");
      t.disabled = false;
    }
  } else if (t.dataset.mcundo) {
    t.disabled = true;
    try {
      await api("api/minecraft/undo", { method: "POST", body: JSON.stringify({ id: t.dataset.mcundo }) });
    } catch (e) {
      toast("Not undone: " + e.message);
      t.disabled = false;
      return;
    }
    toast("Undone in the game.");
    // Only this list: the form above it may hold changes not saved yet.
    try {
      const d = await api("api/minecraft");
      if (d.present) $("#mcActs").innerHTML = mcActsHtml(d);
    } catch (e) { /* it was undone; the list is read again on the next visit */ }
  }
});
// A row's role decides whether it has "Can ask for anything": redrawn on a
// change, so a child's row never carries the toggle.
document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (!(t instanceof Element) || !t.closest("#mcBody")) return;
  if (t.id === "mcBedtime") {
    const other = t.value === MC_BEDTIME_OTHER;
    $("#mcBedtimeOther").hidden = !other;
    $("#mcBedtimeSays").textContent = other ? "" : mcBedtimeWords(mcState.data, t.value);
    if (other) $("#mcBedtimeText").focus();
  } else if (t.dataset.k === "bedtime") {
    mcSyncBedtime(t.closest(".mcbed"));
  } else if (t.dataset.k === "role") {
    $("#mcPeople").innerHTML = mcPeopleHtml(mcReadPeople());
    $("#" + t.id).focus({ preventScroll: true });
  }
});
document.addEventListener("input", (ev) => {
  const t = ev.target;
  const box = t instanceof Element && t.dataset.k === "person" && t.closest("#mcPeople .mcperson");
  if (!box) return;
  box.querySelector(".sethead").textContent = mcWho(t.value);
  box.querySelector(".mcremove").textContent = mcRemoveWords(t.value);
});
setTimeout(syncMinecraftNav, 2500);


