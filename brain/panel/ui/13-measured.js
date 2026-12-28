// ------------------------------------------------------ what it has measured
//
// Seven stores brAIn builds on its own, plus what it said this morning. Each
// one was readable from nowhere before this: a rhythm that has not gathered
// enough days, a baseline pass that stopped running and a house with nothing
// odd in it were three silences that looked identical from every screen.
//
// The row is the answer and the drill-down is the evidence. The row is a
// button because pressing it does something, and 44px because a row people
// miss is a row they stop pressing — the same rule `.actrow` carries.

const HOUSE_STORES = [
  ["rhythm", "When the house wakes"],
  ["baselines", "What is normal here"],
  ["thermal", "How rooms hold heat"],
  ["closures", "Doors and windows"],
  ["appliances", "Machines"],
  ["habits", "Habits"],
  ["energy", "Energy this week"],
];

async function refreshHouse() {
  // Two reads, in parallel, because they answer one question between them:
  // how far along each measurement is, and — for the ones that have landed
  // — the card brAIn wrote when it did. A tab that paid for them in series
  // would spinner over the half that had already arrived.
  await Promise.all([
    (async () => {
      try {
        houseState.data = await api("api/knowledge/house");
        houseState.error = "";
      } catch (e) {
        houseState.data = null;
        houseState.error = "Could not read what brAIn has measured: " + e.message;
      }
    })(),
    refreshMilestones(),
    refreshDeepReview(),
  ]);
  renderHouse();
}

// The milestone cards, and what is still being waited for. A card that
// exists and a measurement that has not landed are the same question asked
// at two different times, so they come from one endpoint and are rendered
// against one list of rows — a pending line under a store's own row reads
// as "this arrives when this lands", where a separate list at the bottom
// reads as a card that is missing.
async function refreshMilestones() {
  try {
    const data = await api("api/knowledge/cards");
    houseState.cards = {};
    (data.cards || []).forEach((c) => {
      if (c && c.store) houseState.cards[c.store] = c;
    });
    houseState.pending = data.pending || [];
    houseState.running = data.running || [];
  } catch (e) {
    // A tab that cannot read its cards still has seven measurements to
    // show, so this is not the tab's error — it is the absence of cards.
    houseState.cards = {};
    houseState.pending = [];
    houseState.running = [];
  }
}

const houseState = {
  data: null,      // the /api/knowledge/house payload
  error: "",       // why we could not read it — a sentence, never a blank tab
  open: "",        // which store's drill-down is open; one at a time
  cards: {},       // store id -> its milestone card, when one has been made
  pending: [],     // the milestones with no card yet, as {id, store, title}
  running: [],     // the milestone jobs in flight, as job states
  detail: {},      // store id -> its drill-down payload, fetched once
  entity: "",      // baselines: which entity's week is drawn
  buckets: null,   // baselines: that entity's 168 buckets
  filter: "",      // baselines: the search box
};

// Epoch seconds through the same two formatters everything else uses, so a
// stamp on this tab and a stamp in the ⚙ dialog can never read differently.
function agoAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return timeAgo(new Date(n * 1000).toISOString());
}

// "1:45 PM" — `fmtClock`'s shape, which is the one the rest of the panel
// uses. It was "01:45 PM" (`hour: "2-digit"`) here alone.
function clockAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return fmtClock(n);
}

// A clock time that says which day when it is not today. A bare "02:20 PM"
// read at 1:55 PM is a time that has not happened yet; the stamp was
// yesterday's.
function whenAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  const d = new Date(n * 1000);
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date())) / 86400000);
  const clock = clockAt(n);
  if (diff === 0) return clock;
  if (diff === -1) return `yesterday ${clock}`;
  if (diff === 1) return `tomorrow ${clock}`;
  return `${shortDate(n)}, ${clock}`;
}

function dateAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return shortDate(n);
}

// What each state says, in the store's own units. `collecting` is the one
// that has to carry a number: "not started" and "still going" are the same
// empty row otherwise, and only the second is worth waiting for.
function storeChipText(s) {
  const state = String(s.state || "not_started");
  if (state === "collecting") {
    const have = Number(s.have) || 0;
    const need = Number(s.need) || 0;
    const unit = s.unit || "days";
    let text = need ? `${have} of ${need} ${unit}` : `${have} ${unit}`;
    if (s.ready_at) text += ` · first answer ~${dateAt(s.ready_at)}`;
    return text;
  }
  if (state === "ready") {
    const ago = agoAt(s.updated_at);
    return ago ? `updated ${ago}` : "ready";
  }
  if (state === "stale") {
    const ago = agoAt(s.updated_at);
    return ago ? `stale since ${ago}` : "stale";
  }
  if (state === "unavailable") return "not available";
  return "not started";
}

// One row: the name, what it currently says, and the chip. `reason` sits
// under the summary whenever there is one — it is the "I could not look"
// half, and a state with no explanation under it is a state nobody can act
// on.
function makeStoreRow(id, name, store) {
  const s = store || {};
  const state = String(s.state || "not_started");
  const row = el("button", "krow");
  row.type = "button";
  row.dataset.store = id;
  row.dataset.state = state;
  row.setAttribute("aria-expanded", houseState.open === id ? "true" : "false");

  const txt = el("div", "ktxt");
  txt.appendChild(el("div", "kname", name));
  const summary = String(s.summary || "").trim();
  txt.appendChild(el("div", "ksum", summary
    || (state === "ready" ? "measured" : "nothing to show yet")));
  const reason = String(s.reason || "").trim();
  // Before the first pass the summary says what it waits for, and a reason
  // that only repeats it is the same line twice.
  const bare = (t) => t.toLowerCase().replace(/[.\s]+$/, "");
  if (reason && !(summary && (state === "not_started" || bare(summary).includes(bare(reason))))) {
    txt.appendChild(el("div", "kwhy", reason));
  }
  // A card behind a row nobody presses is a card nobody reads, so the row
  // says it has one. It is a mark on the row rather than the card itself
  // because seven sandboxed frames on one tab is the same "two open at
  // once" problem the drill-downs already answer.
  if (houseState.cards[id]) txt.appendChild(el("span", "kcardmark", "Card"));
  row.appendChild(txt);

  row.appendChild(el("span", "kchip", storeChipText(s)));
  row.addEventListener("click", () => toggleStore(id));
  return row;
}

// What a milestone job is doing, for the pending line. `queued` and
// `generating` are the two the endpoint sends; anything else is a state
// this panel does not know and says nothing about rather than guessing.
function milestoneRunning(store) {
  return (houseState.running || []).some((j) =>
    j && (j.store === store || j.milestone === store || j.id === store));
}

// The one line a measurement gets, under its own row, while its card is
// being written.
// Deliberately not a card-shaped placeholder: nothing has been written, and
// a greyed-out card reads as one that failed to load.
function makePendingLine(store, title) {
  const line = el("div", "kpending");
  line.dataset.store = store;
  line.appendChild(el("span", "kpendmark", "○"));
  line.appendChild(el("span", null, `Writing “${title}” now…`));
  return line;
}

// A milestone card, rendered the way an insight card is: title, summary,
// highlights, then the sandboxed visualization through `makeFrame`, which
// is the one route from an `html` payload to a frame. There is no
// regenerate/edit/feedback/delete menu — a milestone is not a card you
// keep re-running, it is the thing brAIn wrote the day it worked something
// out — so the single control is "make it again from the numbers as they
// are now".
function makeMilestoneCard(card) {
  const box = el("article", "card kcard");
  box.dataset.milestone = card.id;

  const head = el("div", "card-head");
  head.appendChild(el("span", "cicon", "🎓"));
  const titles = el("div", "ctitles");
  titles.appendChild(el("div", "cat", "What brAIn worked out"));
  titles.appendChild(el("h3", null, card.title || "A measurement landed"));
  head.appendChild(titles);
  box.appendChild(head);

  if (card.summary) box.appendChild(el("div", "summary", card.summary));

  const highlights = Array.isArray(card.highlights) ? card.highlights : [];
  if (highlights.length) {
    const hls = el("div", "highlights");
    highlights.forEach((h) => {
      if (!h || !h.label) return;
      const cell = el("div", "hl");
      cell.appendChild(el("div", "l", String(h.label)));
      cell.appendChild(el("div", "v", String(h.value != null ? h.value : "—")));
      hls.appendChild(cell);
    });
    box.appendChild(hls);
  }

  if (card.html) box.appendChild(makeFrame(card));

  const foot = el("div", "foot");
  const when = dateAt(card.made_at);
  if (when) foot.appendChild(el("span", null, `Made ${when}`));
  const because = String(card.made_because || "").trim()
    .replace(/^milestone: \w+ measured$/, "measured for the first time")
    .replace(/^milestone: \w+ changed materially$/, "written again because it changed");
  if (because) foot.appendChild(el("span", "because", `· ${because}`));
  foot.appendChild(el("span", "spacer"));
  const again = el("button", "btn small", "Make this again");
  tip(again, "Write this card again from the numbers as they are now");
  again.addEventListener("click", () => remakeMilestone(card.id, again));
  foot.appendChild(again);
  box.appendChild(foot);
  return box;
}

// The one control. A 409 here is not a failure: the measurement really has
// no answer at the moment (a store rebuilt from a shorter history, a meter
// removed), and the endpoint says so in a sentence — so it is a toast in
// the ordinary voice rather than a red error about something nobody did
// wrong.
async function remakeMilestone(id, btn) {
  if (btn) btn.disabled = true;
  try {
    const resp = await fetch(`api/knowledge/card/${encodeURIComponent(id)}/refresh`,
      { method: "POST", headers: { "Content-Type": "application/json" } });
    let body = {};
    try { body = await resp.json(); } catch (e) { body = {}; }
    if (!resp.ok) {
      toast(body.error || `Could not make it again (HTTP ${resp.status})`);
      return;
    }
    toast(body.made ? "Written again from the numbers as they are now"
      : body.queued ? "Writing it again — it'll appear here when it lands"
      : "Already being written");
    await refreshMilestones();
    renderHouse();
  } catch (e) {
    toast(e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderHouse() {
  const host = $("#kStores");
  const briefBox = $("#kBrief");
  if (!host || !briefBox) return;
  host.textContent = "";
  briefBox.textContent = "";

  if (houseState.error) {
    briefBox.appendChild(el("div", "kempty", houseState.error));
    host.appendChild(el("div", "kempty", houseState.error));
    return;
  }
  const data = houseState.data || {};
  renderBrief(briefBox, data);

  const stores = data.stores || {};
  const pending = {};
  (houseState.pending || []).forEach((m) => {
    if (m && m.store) pending[m.store] = m;
  });
  HOUSE_STORES.forEach(([id, name]) => {
    host.appendChild(makeStoreRow(id, name, stores[id]));
    // Said only while the card is being written: under every row that has
    // not measured anything yet, it was one more way to say "not yet".
    if (pending[id] && milestoneRunning(id)) {
      host.appendChild(makePendingLine(id, pending[id].title || name));
    }
    // The card opens with the row, above the evidence: the row is the
    // answer, the card is what brAIn wrote about it, and the drill-down
    // is the numbers underneath.
    if (houseState.open === id) {
      if (houseState.cards[id]) {
        host.appendChild(makeMilestoneCard(houseState.cards[id]));
      }
      host.appendChild(makeDrill(id));
    }
  });
  // A card with no measurement row behind it (the garden's season, from
  // BRUH Garden) is drawn after the rows, open: there is no row to press.
  const rowIds = new Set(HOUSE_STORES.map(([id]) => id));
  Object.keys(houseState.cards || {}).forEach((store) => {
    if (!rowIds.has(store)) host.appendChild(makeMilestoneCard(houseState.cards[store]));
  });
}

// How brAIn's last look for a morning brief ended, and the last brief under
// the time it was written: a quiet morning is said as one, and an older
// brief never stands under this morning's time.
function renderBrief(box, data) {
  const brief = data.brief || {};
  if (!brief.enabled) {
    // Off is a choice made in ⚙ › Notifications, not a measurement.
    return;
  }
  const text = String(brief.text || "").trim();
  const ended = briefEnding(brief);
  if (ended) box.appendChild(el("p", "kbrieftext off", ended));
  if (text) {
    const at = brief.written_at;
    box.appendChild(el("div", "kbriefwhen", !at ? "The last brief"
      : isToday(at) ? `This morning, ${clockAt(at)}`
        : `The last brief, ${weekdayDate(at)}, ${clockAt(at)}`));
    box.appendChild(el("p", "kbrieftext", text));
  } else if (!ended) {
    box.appendChild(el("p", "kbrieftext off",
      "No brief yet. brAIn looks each morning, and sends one when there is "
      + "something to say."));
  }
  // The week's report is a note in Insights › Notes (#1902), not here.
}

const isToday = (epoch) =>
  new Date(epoch * 1000).toDateString() === new Date().toDateString();

function briefEnding(brief) {
  const end = brief.outcome || {};
  const looked = `brAIn looked ${isToday(end.at) ? "today" : `on ${weekdayDate(end.at)}`}`
    + ` at ${clockAt(end.at)}`;
  const why = String(end.why || "").replace(/\.$/, "");
  return {
    nothing: `${looked} and had nothing to say${why ? `: ${why}` : ""}.`,
    failed: `${looked}, but no brief went out: ${why}.`,
    unsent: `The last brief may not have reached your phone: ${why}.`,
  }[end.how] || "";
}

// One drill-down at a time: two open at once turns a list of seven answers
// into a page nobody can see the shape of.
async function toggleStore(id) {
  if (houseState.open === id) {
    houseState.open = "";
    renderHouse();
    return;
  }
  houseState.open = id;
  renderHouse();
  if (houseState.detail[id] !== undefined) return;
  try {
    houseState.detail[id] = await api(`api/knowledge/house/${id}`);
  } catch (e) {
    houseState.detail[id] = { error: e.message };
  }
  if (houseState.open === id) renderHouse();
}

// A store's payload holds its rows under whichever name that store calls
// them. Reading several is not laxness — it is the same "I could not tell"
// rule the checks carry: a shape we do not recognise is reported as nothing
// measured, never as an empty house.
function houseRows(payload, keys) {
  // Two of these routes answer with a bare list (`_baselines_rows`,
  // `_closure_rows`) and the rest with an object naming one. Both are the
  // route's own shape and neither is wrong; what would be wrong is a
  // renderer that only knows one and reports the other as an empty house.
  if (Array.isArray(payload)) return payload.slice();
  for (const key of keys) {
    const value = payload && payload[key];
    if (Array.isArray(value)) return value.slice();
    if (value && typeof value === "object") {
      return Object.keys(value).map((k) => ({ id: k, entity_id: k, ...value[k] }));
    }
  }
  return [];
}

function drillEmpty(id, message) {
  const box = el("div", "kdrill");
  box.dataset.store = id;
  box.appendChild(el("div", "kempty", message));
  return box;
}

function num(v, digits) {
  const n = Number(v);
  if (!isFinite(n)) return "";
  return digits ? n.toFixed(digits) : String(Math.round(n));
}

function makeDrill(id) {
  const payload = houseState.detail[id];
  if (payload === undefined) return drillEmpty(id, "Reading…");
  if (payload && payload.error) {
    return drillEmpty(id, `Could not read it: ${payload.error}`);
  }
  const store = ((houseState.data || {}).stores || {})[id] || {};
  const box = el("div", "kdrill");
  box.dataset.store = id;
  const drawn = ({
    rhythm: drillRhythm, baselines: drillBaselines, thermal: drillThermal,
    closures: drillClosures, appliances: drillAppliances, habits: drillHabits,
    energy: drillEnergy,
  }[id] || (() => null))(box, payload || {});
  if (!drawn) {
    // Nothing to draw is the store's own answer, in the store's own words:
    // "no ZHA in this house" and "the pass has not run" are different, and
    // only the store knows which this is.
    box.appendChild(el("div", "kempty", store.reason
      || "Nothing measured yet — it fills in as the house records more."));
  }
  return box;
}

function drillTable(box, head, rows) {
  if (!rows.length) return false;
  const wrap = el("div", "ktablewrap");
  const table = el("table", "ktable");
  const thead = el("thead");
  const hr = el("tr");
  head.forEach((h) => hr.appendChild(el("th", null, h)));
  thead.appendChild(hr);
  table.appendChild(thead);
  const body = el("tbody");
  rows.forEach((cells) => {
    const tr = el("tr");
    cells.forEach((c) => tr.appendChild(el("td", null, c)));
    body.appendChild(tr);
  });
  table.appendChild(body);
  wrap.appendChild(table);
  box.appendChild(wrap);
  return true;
}

// ---- rhythm: when the house gets up and when it settles, weekdays and
// weekends apart, because one number over both is wrong on all seven days.
function drillRhythm(box, payload) {
  const rows = [];
  [["weekday", "Weekdays"], ["weekend", "Weekends"]].forEach(([key, label]) => {
    const part = payload[key] || {};
    const cell = (shape) => {
      if (!shape || !shape.at) return "not measured yet";
      const spread = Number(shape.spread_min) || 0;
      const at = stampWords(shape.at);
      return spread ? `${at} ± ${Math.round(spread)} min` : at;
    };
    const days = (part.wakes || {}).days || (part.settles || {}).days || 0;
    const from = [...new Set([part.wakes, part.settles]
      .map((shape) => (shape || {}).source).filter(Boolean))];
    rows.push([label, cell(part.wakes), cell(part.settles),
               days ? `${days} days of ${from.join(" and ")}` : "—"]);
  });
  return drillTable(box, ["", "Wakes", "Settles", "Measured from"], rows);
}

// ---- baselines: 480-odd entities is a list nobody scrolls, so it is a
// search box, and the week itself is a picture — 168 numbers in a table is
// data rather than an answer.
function drillBaselines(box, payload) {
  const rows = houseRows(payload, ["entities", "rows", "measured"]);
  if (!rows.length) return false;

  const find = el("input", "kfind");
  find.type = "search";
  find.placeholder = "Find a sensor…";
  find.setAttribute("aria-label", "Find a sensor");
  find.value = houseState.filter;
  find.addEventListener("input", () => {
    houseState.filter = find.value;
    paintBaselineList(list, rows);
  });
  box.appendChild(find);

  const list = el("div", "kfindlist");
  box.appendChild(list);
  paintBaselineList(list, rows);

  const chart = el("div", "kchart");
  chart.id = "kBaselineChart";
  box.appendChild(chart);
  paintBaselineChart(chart);
  return true;
}

function paintBaselineList(list, rows) {
  const q = houseState.filter.trim().toLowerCase();
  list.textContent = "";
  const shown = rows.filter((r) => !q
    || String(r.entity_id || "").toLowerCase().includes(q)
    || String(r.name || "").toLowerCase().includes(q)).slice(0, 40);
  if (!shown.length) {
    list.appendChild(el("div", "kempty", "Nothing here by that name."));
    return;
  }
  shown.forEach((r) => {
    const id = String(r.entity_id || r.id || "");
    const btn = el("button", "kpick" + (houseState.entity === id ? " on" : ""),
      r.name || id);
    btn.type = "button";
    if (r.flat) btn.appendChild(el("span", "kflag", "flat"));
    btn.addEventListener("click", () => pickBaseline(id, r.name || id));
    list.appendChild(btn);
  });
}

async function pickBaseline(entityId, name) {
  houseState.entity = entityId;
  houseState.entityName = name || entityId;
  houseState.buckets = null;
  renderHouse();
  let data;
  try {
    const res = await api(`api/baselines?entity_id=${encodeURIComponent(entityId)}`);
    // The route answers with the whole store's progress and the one entity
    // under `baseline`; the entity is what the chart is about.
    data = res.baseline || (res.buckets ? res : null)
      || { empty: true, error: res.error || "" };
  } catch (e) {
    data = { error: e.message };
  }
  if (houseState.entity !== entityId) return;
  houseState.buckets = data;
  const chart = $("#kBaselineChart");
  if (chart) paintBaselineChart(chart);
}

const SVG_NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs) => {
  const node = document.createElementNS(SVG_NS, tag);
  Object.keys(attrs || {}).forEach((k) => node.setAttribute(k, attrs[k]));
  return node;
};
const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// The bucket index Home Assistant's own week uses: hour of the week, Monday
// first. `getDay()` is Sunday-first, so the shift is not cosmetic — an
// unshifted "now" marker points at the wrong day, which is the one thing a
// marker must not do.
function nowBucket() {
  const now = new Date();
  return ((now.getDay() + 6) % 7) * 24 + now.getHours();
}

// A week of one sensor: the median as a line, the spread as a band around
// it, and a mark where we are now. A bucket with no samples breaks the line
// rather than being drawn through — "nothing measured at 3am on a Tuesday"
// is not the same claim as a number.
function paintBaselineChart(chart) {
  chart.textContent = "";
  if (!houseState.entity) {
    chart.appendChild(el("div", "kempty",
      "Pick a sensor to see what it normally reads, hour by hour."));
    return;
  }
  const data = houseState.buckets;
  if (!data) {
    chart.appendChild(el("div", "kempty", "Reading…"));
    return;
  }
  if (data.error) {
    chart.appendChild(el("div", "kempty", `Could not read it: ${data.error}`));
    return;
  }
  if (data.flat) {
    chart.appendChild(el("div", "kempty",
      "This one never moves, so it has no spread and no baseline — which is "
      + "an answer, not a gap."));
    return;
  }
  const buckets = data.buckets || {};
  const points = [];
  for (let i = 0; i < 168; i += 1) {
    const b = buckets[String(i)] || buckets[i];
    if (!b || !isFinite(Number(b.median))) { points.push(null); continue; }
    points.push({ i, m: Number(b.median), s: Math.abs(Number(b.spread) || 0) });
  }
  const real = points.filter(Boolean);
  if (!real.length) {
    chart.appendChild(el("div", "kempty",
      "No hour of the week has enough samples yet."));
    return;
  }

  const W = 700;
  const H = 190;
  const PAD_L = 46;
  const PAD_B = 22;
  const PAD_T = 10;
  let lo = Math.min(...real.map((p) => p.m - p.s));
  let hi = Math.max(...real.map((p) => p.m + p.s));
  if (hi - lo < 1e-6) { hi += 0.5; lo -= 0.5; }
  const x = (i) => PAD_L + (i / 167) * (W - PAD_L - 8);
  const y = (v) => PAD_T + (1 - (v - lo) / (hi - lo)) * (H - PAD_T - PAD_B);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`, class: "kweek",
    role: "img",
    "aria-label": `What ${houseState.entityName || houseState.entity} normally reads, `
      + "per hour of the week",
  });

  // Day boundaries, labelled. A chart of 168 unlabelled columns is a
  // texture; the labels are what make it a week.
  for (let d = 0; d < 7; d += 1) {
    if (d) svg.appendChild(svgEl("line", {
      class: "kgrid", x1: x(d * 24), x2: x(d * 24), y1: PAD_T, y2: H - PAD_B }));
    const tick = svgEl("text", {
      class: "ktick", x: x(d * 24 + 12), y: H - 6, "text-anchor": "middle" });
    tick.textContent = DAY_NAMES[d];
    svg.appendChild(tick);
  }
  // Two value ticks: the top and the bottom of what this sensor does.
  const unit = data.unit ? ` ${data.unit}` : "";
  [[hi, PAD_T + 4], [lo, H - PAD_B]].forEach(([v, ty]) => {
    const t = svgEl("text", { class: "ktick", x: PAD_L - 6, y: ty,
                              "text-anchor": "end" });
    t.textContent = `${num(v, Math.abs(v) < 10 ? 1 : 0)}${unit}`;
    svg.appendChild(t);
  });

  // The band and the line, in segments: a gap in the data is a gap here.
  let run = [];
  const flush = () => {
    if (run.length > 1) {
      const top = run.map((p) => `${x(p.i)},${y(p.m + p.s)}`);
      const bottom = run.slice().reverse().map((p) => `${x(p.i)},${y(p.m - p.s)}`);
      svg.appendChild(svgEl("polygon", {
        class: "kband", points: top.concat(bottom).join(" ") }));
      svg.appendChild(svgEl("polyline", {
        class: "kline", points: run.map((p) => `${x(p.i)},${y(p.m)}`).join(" ") }));
    } else if (run.length === 1) {
      svg.appendChild(svgEl("circle", {
        class: "kline", cx: x(run[0].i), cy: y(run[0].m), r: 1.6 }));
    }
    run = [];
  };
  points.forEach((p) => { if (p) run.push(p); else flush(); });
  flush();

  // Where we are now, so the picture answers "is this hour unusual" without
  // anybody counting columns.
  const nb = nowBucket();
  svg.appendChild(svgEl("line", {
    class: "know", x1: x(nb), x2: x(nb), y1: PAD_T, y2: H - PAD_B }));

  chart.appendChild(svg);
  const foot = el("div", "kchartfoot",
    `${houseState.entityName || houseState.entity} · ${real.length} of 168 hours measured`
    + (data.overall && isFinite(Number(data.overall.median))
        ? ` · usually ${num(data.overall.median, 1)}${unit}` : "")
    + (data.trend && data.trend.per_day
        ? ` · drifting ${num(data.trend.per_day, 2)}${unit} a day` : ""));
  chart.appendChild(foot);
}

// ---- thermal: two numbers per room, sorted by the one people have an
// intuition for. τ is the time constant — how long the room takes to give up
// most of its heat — and it is the reciprocal of the loss rate.
function drillThermal(box, payload) {
  const all = houseRows(payload, ["rooms", "entities", "rows"]);
  if (!all.length) return false;
  // A room the nightly pass could not measure carries its reason
  // (`measured: false`, `why_not_measured`) and is said in words under the
  // table — a row of dashes says nothing anybody can act on.
  const rooms = all.filter((r) => r.measured !== false);
  const left = all.filter((r) => r.measured === false);
  const sorted = rooms.slice().sort((a, b) =>
    (Number(a.tau_h) || 1e9) - (Number(b.tau_h) || 1e9));
  const rows = sorted.map((r) => [
    r.name || r.entity_id || r.id || "",
    num(r.k, 3) || "—",
    num(r.tau_h, 1) || "—",
    r.gain != null ? `${num(r.gain, 2)}°/h` : "—",
    r.hours_to_warm != null ? `${num(r.hours_to_warm, 1)} h` : "—",
  ]);
  const ok = drillTable(box,
    ["Room", "Loss k /h", "τ hours", "Gain", "To warm"], rows);
  if (left.length) {
    const sec = el("div", "kunmeasured");
    sec.appendChild(el("div", "ksubhead", "Not measured"));
    const list = el("ul", "kunmeasuredlist");
    left.forEach((r) => {
      const why = String(r.why_not_measured || "").trim();
      list.appendChild(el("li", null, `${r.name || r.entity_id || r.id || ""}: `
        + (why ? why.replace(/\.$/, "") : "no reason recorded")));
    });
    sec.appendChild(list);
    box.appendChild(sec);
  }
  thermalReference(box, payload);
  return ok || left.length > 0;
}

// Every room above is measured against ONE outdoor thermometer, so which
// one, and why, is said under the table — and the person who knows better
// can change it. A reference nobody can check is one nobody can correct.
// Drawn even when no room was measured, because a wrong reference is the
// likeliest reason none was. The choice is a panel setting
// (`thermal_outdoor`) and takes effect at the next measuring pass, which
// is started on the spot rather than left for tonight.
function thermalReference(box, payload) {
  const cands = Array.isArray(payload.outdoor_candidates)
    ? payload.outdoor_candidates : [];
  if (!payload.outdoor && !cands.length) return;
  const wrap = el("div", "kref");
  wrap.appendChild(el("div", "kfoot", payload.outdoor
    ? `Measured against ${payload.outdoor}${payload.unit ? ` (${payload.unit})` : ""}.`
    : "No outdoor reference yet."));
  if (payload.outdoor_why) wrap.appendChild(el("div", "kfoot", payload.outdoor_why));
  const choice = payload.outdoor_choice || "";
  if (choice && choice !== payload.outdoor) {
    wrap.appendChild(el("div", "kfoot",
      `${choice} was chosen and is measured against from the next measuring pass.`));
  }
  if (cands.length) {
    const label = el("label", "kreflabel", "Outdoor reference ");
    const sel = el("select", "sel");
    sel.appendChild(new Option("Let brAIn choose", ""));
    const listed = new Set();
    cands.forEach((c) => {
      listed.add(c.entity_id);
      sel.appendChild(new Option(
        `${c.name || c.entity_id} (${c.entity_id})`
        + (c.ruled_out ? ` — ${c.ruled_out}` : ""), c.entity_id));
    });
    if (choice && !listed.has(choice)) sel.appendChild(new Option(choice, choice));
    sel.value = choice;
    sel.addEventListener("change", async () => {
      sel.disabled = true;
      try {
        await api("api/settings", {
          method: "PUT", body: JSON.stringify({ thermal_outdoor: sel.value || null }) });
        // A 409 is a pass already running, which will read the choice too.
        await api("api/baselines/run", { method: "POST" }).catch(() => null);
        toast(sel.value
          ? `Re-measuring the rooms against ${sel.value} — a few minutes`
          : "Re-measuring, with brAIn choosing the reference — a few minutes");
      } catch (e) {
        toast(e.message);
      } finally {
        sel.disabled = false;
      }
    });
    label.appendChild(sel);
    wrap.appendChild(label);
  }
  box.appendChild(wrap);
}

// ---- closures: how much of each hour of the week each door is open. A
// number per hour is the measurement; the block is what makes it readable.
function drillClosures(box, payload) {
  const rows = houseRows(payload, ["entities", "closures", "rows"]);
  if (!rows.length) return false;
  rows.slice(0, 12).forEach((r) => {
    const wrap = el("div", "kheat");
    wrap.appendChild(el("div", "kheatname",
      `${r.name || r.entity_id || r.id}`
      + (r.overall != null ? ` — open ${num(Number(r.overall) * 100)}% of the time` : "")));
    const grid = el("div", "kheatgrid");
    const buckets = r.buckets || {};
    for (let d = 0; d < 7; d += 1) {
      const label = el("span", "kheatday", DAY_NAMES[d]);
      grid.appendChild(label);
      for (let h = 0; h < 24; h += 1) {
        const key = String(d * 24 + h);
        // The route sends the open fraction itself; the store it reads keeps
        // `{open, hours}`. Either is a fraction and neither is a missing
        // bucket — which is `null`/absent, and a different claim.
        const raw = key in buckets ? buckets[key] : buckets[d * 24 + h];
        const value = (raw && typeof raw === "object") ? raw.open : raw;
        const cell = el("span", "kcell");
        if (value === undefined || value === null) {
          // An hour nobody watched is a different answer from an hour it was
          // never open in, and both are invisible if they share a colour.
          cell.classList.add("unwatched");
          cell.title = `${DAY_NAMES[d]} ${fmtHour(h)} — not watched`;
        } else {
          const open = Math.max(0, Math.min(1, Number(value) || 0));
          cell.style.opacity = String(0.10 + open * 0.90);
          cell.title = `${DAY_NAMES[d]} ${fmtHour(h)} — open ${num(open * 100)}%`;
        }
        grid.appendChild(cell);
      }
    }
    wrap.appendChild(grid);
    box.appendChild(wrap);
  });
  box.appendChild(el("div", "kfoot",
    "Darker is more often open. A pale square is an hour nothing watched."));
  return true;
}

// ---- appliances: the watts this machine itself runs at, never a number
// somebody typed, plus what it is doing right now.
function drillAppliances(box, payload) {
  const rows = houseRows(payload, ["appliances", "entities", "rows"]);
  if (!rows.length) return false;
  const table = rows.map((r) => [
    r.name || r.entity_id || r.id || "",
    r.idle_w != null ? `${num(r.idle_w)} W` : "—",
    r.busy_w != null ? `${num(r.busy_w)} W` : "—",
    r.threshold_w != null ? `${num(r.threshold_w)} W` : "—",
    r.settle_min != null ? `${num(r.settle_min)} min` : "—",
    // What it is doing NOW is a live fetch and can fail on its own — an
    // empty `now` is the recorder not answering, which is not "idle".
    ((r.now || {}).state || r.state || "—"),
  ]);
  const ok = drillTable(box,
    ["Machine", "Idle", "Running", "Threshold", "Quiet phase", "Now"], table);
  if (ok && payload.live_error) {
    box.appendChild(el("div", "kfoot",
      `What each is doing now could not be read: ${payload.live_error}`));
  }
  return ok;
}

// ---- habits: what you do by hand often enough to be a habit, and the rules
// you keep undoing. Both are counts with denominators — a count on its own
// reports "six times in a fortnight" and "six times in two months" the same.
function drillHabits(box, payload) {
  // `routines` is an object about the ledger with the mined rows inside it,
  // not a list — reading it as one would turn three counts into three rows.
  const habits = houseRows(payload.routines || {}, ["rows"]);
  const patterns = houseRows(payload, ["patterns"]);
  let drew = false;
  if (habits.length) {
    box.appendChild(el("h4", "kdrillhead", "What you do by hand"));
    drew = drillTable(box, ["What", "When", "Days", "Share", "Offer it?"],
      habits.map((r) => [
        `${r.name || r.entity_id || r.id || ""} → ${r.said || ""}`,
        stampWords(r.at) || "—",
        r.days != null ? `${r.days} of ${r.eligible_days ?? "?"}` : "—",
        r.share != null ? `${num(Number(r.share) * 100)}%` : "—",
        r.proposable === false ? "no" : (r.proposable ? "yes" : "—"),
      ])) || drew;
  }
  if (patterns.length) {
    box.appendChild(el("h4", "kdrillhead", "Rules you keep undoing"));
    drew = drillTable(box, ["Automation", "Times", "Days", "When"],
      patterns.map((r) => [
        r.name || r.automation || r.id || "",
        String(r.events ?? r.count ?? "—"),
        String(r.days ?? "—"),
        (r.from_hour != null && r.to_hour != null)
          ? `${fmtHour(r.from_hour)}–${fmtHour(r.to_hour)}`
          : "—",
      ])) || drew;
  }
  return drew;
}

// ---- energy: last week against the week before, both seven complete local
// days, because half of today against seven full days is a fall that is
// nothing but the clock.
function drillEnergy(box, payload) {
  // `available: false` is the store's own answer with its own reason on it —
  // "no energy configuration" and "the recorder had nothing to say" send
  // somebody to two different places, and neither is an empty table.
  if (payload.available === false) return false;
  const halves = [["energy", "Electricity"], ["cost", "Cost"]]
    .map(([key, label]) => [label, payload[key]])
    .filter(([, half]) => half && (half.this != null || half.last != null));
  if (!halves.length) return false;
  const rows = halves.map(([label, half]) => {
    const pct = half.change_pct;
    // The unit rides on each half, because a cost and a consumption are two
    // different units and one `unit` for both quotes the wrong one.
    const unit = half.unit ? ` ${half.unit}` : "";
    return [
      label,
      `${num(half.this, 1)}${unit}`,
      `${num(half.last, 1)}${unit}`,
      pct == null ? "not comparable"
                  : `${pct > 0 ? "+" : ""}${num(pct, 1)}%`,
      half.days != null ? `${half.days} days` : "—",
    ];
  });
  return drillTable(box,
    ["", "This week", "Week before", "Change", "Complete"], rows);
}

// The consolidate button says how much is waiting, so pressing it is an
// informed choice rather than a hopeful one — and it stays "Filing…" for
// as long as a pass is actually in flight, whoever started it. Reading
// that off a local flag meant the button came back to life the instant the
// request returned, inviting a second press onto a pass still running.
function renderPending(n, state) {
  const label = $("#kPending");
  const btn = $("#kConsolidate");
  if (!label || !btn) return;
  const count = Number(n) || 0;
  const busy = memState.consolidating || !!(state && state.merging);
  label.textContent = count
    ? `${count} thing${count === 1 ? "" : "s"} waiting`
    : "nothing waiting";
  label.classList.remove("hidden");
  btn.disabled = busy || !count;
  btn.textContent = busy ? "Filing…" : "File into memory now";
}

// ---- home memory file: formatted view, raw-markdown edit, Claude merge ----

const memState = { editing: false, dirty: false, text: "", pollTimer: null,
                   consolidating: false, lastReported: 0, watching: false,
                   pollFails: 0,
                   // The last consolidation state seen, so dropping one row
                   // from the queue can redraw the button without a second
                   // round trip for something that has not changed.
                   lastState: null };

// How often to ask whether a pass has landed. It was 2.5s against the full
// knowledge payload; the endpoint is now a flag, so this is cheap — but a
// consolidation takes minutes, not seconds, and nothing is gained by
// asking twice a second.
const MEM_POLL_MS = 4000;

const MEM_TEMPLATE = "# Home Memory\n\n## Preferences\n\n## Entity nicknames\n\n"
  + "## Household patterns\n\n## Device notes\n";

// Minimal markdown renderer for the memory document (headings, lists, bold,
// italic, inline code, links). Input is escaped first, so the produced HTML
// contains only tags we emit ourselves.
function mdInline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\*([^*]+)\*/g, "<i>$1</i>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

function mdToHtml(md) {
  // Escape first, strip comments second. Stripping `<!-- -->` out of raw
  // markup is a sanitiser shape — one pass over nested or truncated
  // comments leaves `<!--` behind — and it never needed to be one: the
  // escape below is what makes this safe, and running it first means the
  // comment strip is only ever tidying already-inert text.
  // Quotes too: a link's address is written into an attribute.
  md = esc(md || "");
  md = md.replace(/&lt;!--[\s\S]*?--&gt;/g, "");
  const out = [];
  let list = null;
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  md.split("\n").forEach((raw) => {
    const line = raw.trimEnd();
    const h = line.match(/^(#{1,6})\s+(.*)/);
    const ul = line.match(/^\s*[-*]\s+(.*)/);
    const ol = line.match(/^\s*\d+\.\s+(.*)/);
    if (h) { closeList(); out.push(`<h${h[1].length}>${mdInline(h[2])}</h${h[1].length}>`); }
    else if (ul) {
      if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
      out.push(`<li>${mdInline(ul[1])}</li>`);
    } else if (ol) {
      if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
      out.push(`<li>${mdInline(ol[1])}</li>`);
    } else if (!line.trim()) { closeList(); }
    else { closeList(); out.push(`<p>${mdInline(line)}</p>`); }
  });
  closeList();
  return out.join("\n");
}

// Everything on this tab that depends only on the consolidator's state, so
// the poll can keep it live without re-fetching the document behind it.
// " (2m 10s)" for a pass that has been running `secs`, or "" when we don't
// know — an unknown elapsed is silence, never a confident "(0s)". The server
// does the subtraction, so a phone with a wrong clock still reads right.
function elapsedLabel(secs) {
  const s = Math.max(0, Math.floor(Number(secs) || 0));
  if (!s) return "";
  if (s < 60) return ` (${s}s)`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return rem ? ` (${m}m ${rem}s)` : ` (${m}m)`;
}

function renderMemoryProgress(st) {
  if (!$("#kMemMerging")) return;
  const merging = !!st.merging;
  const running = !!st.running;
  $("#kMemMerging").classList.toggle("hidden", !merging);
  $("#kMemMergingSpin").classList.toggle("hidden", !running);
  // A pass that is running says so, and says whose it is. The daemon's own
  // passes used to be invisible here, so the queue emptied with nothing on
  // screen accounting for it.
  // How long it has been going, not how long it "takes". A pass is one Claude
  // call that rewrites the whole document, so its length depends on the
  // document — "a few minutes" answered a question nobody was asking, while
  // the one they were ("is this still working, or is it stuck?") needs a
  // number that moves.
  const since = elapsedLabel(st.running_for);
  $("#kMemMergingText").textContent = running
    ? (st.by === "you"
        ? `Filing these into the memory document now…${since}`
        : `brAIn is filing memory now — this runs daily, and early when the queue builds up.${since}`)
    : "Queued — it lands at the next consolidation…";

  // A queue that has been waiting far longer than the daily pass is not a
  // busy consolidator, it is one that is not running — and that failed
  // silently for weeks once, with every screen saying everything was fine.
  // Whatever the cause, this is the symptom, so this is what gets said.
  // A pass that failed says what it hit, here, rather than only in a toast
  // that has already gone: this is the screen you come back to.
  const stale = Number(st.stale_hours) || 0;
  const staleBox = $("#kMemStale");
  const trouble = !running && (st.error || stale);
  staleBox.classList.toggle("hidden", !trouble);
  if (st.error) {
    staleBox.textContent = `The last attempt to file memory did not finish: `
      + `${st.error}`;
  } else if (stale) {
    const when = stale >= 48 ? `${Math.round(stale / 24)} days`
                             : `${Math.round(stale)} hours`;
    staleBox.textContent = `Nothing has been filed into memory for ${when}, `
      + `and facts are waiting. Select “File into memory now” — if that doesn't `
      + `clear it, the add-on log shows what the consolidator is hitting.`;
  }
}

function renderMemory(data) {
  const st = data.memory_state || {};
  renderMemoryProgress(st);
  if (st.merging) pollMemoryMerge();
  if (memState.editing) return; // never clobber an edit in progress
  memState.text = data.shared_memory || "";
  if (!$("#kMemView")) return;
  const has = !!memState.text.trim();
  $("#kMemView").innerHTML = has ? mdToHtml(memState.text) : "";
  $("#kMemView").classList.toggle("hidden", !has);
  $("#kMemEmpty").classList.toggle("hidden", has);
}

function setMemEditing(on) {
  memState.editing = on;
  memState.dirty = false;
  if (!$("#kMemTa")) return;
  $("#kMemTa").classList.toggle("hidden", !on);
  $("#kMemView").classList.toggle("hidden", on || !memState.text.trim());
  $("#kMemEmpty").classList.toggle("hidden", on || !!memState.text.trim());
  $("#kMemEdit").classList.toggle("hidden", on);
  $("#kMemSave").classList.toggle("hidden", !on);
  $("#kMemCancel").classList.toggle("hidden", !on);
  $("#kMemDirty").classList.add("hidden");
}

// While a pass is running, poll until it lands and say how it went.
//
// The poll asks for the flag, not the library: /api/memory/state is a
// couple of hundred bytes, where the knowledge payload it used to fetch
// every 2.5s is ~19 KB of facts and the whole memory document. The
// document is only re-read when the pass has actually finished, which is
// the one moment it can have changed.
function pollMemoryMerge() {
  clearTimeout(memState.pollTimer);
  memState.pollTimer = setTimeout(async () => {
    if (currentView !== "memory") return;
    let data;
    try {
      data = await api("api/memory/state");
      memState.pollFails = 0;
    } catch (e) {
      // Transient — a suspended webview aborts in-flight requests, and
      // giving up on the first one leaves the tab frozen on "Filing…".
      // Bounded, because a panel that is genuinely gone should stop being
      // asked every four seconds forever.
      memState.pollFails = (memState.pollFails || 0) + 1;
      if (memState.pollFails <= 10) pollMemoryMerge();
      return;
    }
    const st = data.memory_state || {};
    if (st.merging) {
      // Only a pass this panel started has an outcome we can report: the
      // daemon's own never touch memory_state, so announcing one would
      // announce whatever the last button press did, again.
      if (st.by === "you") memState.watching = true;
      renderMemoryProgress(st);
      pollMemoryMerge();
      return;
    }
    // Landed. Re-read everything once, and report the outcome exactly
    // once — reportMemoryPass keys off done_at, so a pass is never
    // announced twice however many pollers saw it finish.
    reportMemoryPass(st);
    renderKnowledge();
  }, MEM_POLL_MS);
}

// One pass, one message. The error lives on in memory_state so the tab can
// keep showing it, which is exactly why it must not be re-toasted on every
// render — a failing consolidator used to raise a toast per poll.
function reportMemoryPass(st) {
  const stamp = Number(st.done_at) || 0;
  if (!memState.watching) return;
  memState.watching = false;
  if (!stamp || stamp === memState.lastReported) return;
  memState.lastReported = stamp;
  if (st.error) toast("Could not file it: " + st.error);
  else if (memState.editing) return;
  else if (st.filed) toast(`Filed ${st.filed} thing(s) into memory`);
  else toast("Nothing was waiting — memory is up to date");
}

$("#kMemEdit")?.addEventListener("click", () => {
  $("#kMemTa").value = memState.text.trim() ? memState.text : MEM_TEMPLATE;
  setMemEditing(true);
});
$("#kMemTa")?.addEventListener("input", () => {
  memState.dirty = true;
  $("#kMemDirty").classList.remove("hidden");
});
$("#kMemCancel")?.addEventListener("click", () => {
  if (memState.dirty &&
      !window.confirm("Discard your unsaved memory edits?")) return;
  setMemEditing(false);
  renderKnowledge();
});
// Run a consolidation pass now instead of waiting for the daily one. The
// document below is rewritten by it, so unsaved manual edits have to be
// settled first — same rule as teaching it a fact.
$("#kConsolidate")?.addEventListener("click", async () => {
  if (memState.editing && memState.dirty) {
    if (!window.confirm(
      "You have unsaved manual edits to the memory document.\n\n"
      + "Filing rewrites that document and your unsaved edits would be lost. "
      + "Press Cancel to go save them first, or OK to discard them.")) return;
    setMemEditing(false);
  }
  // Started, not awaited: the pass rewrites the whole document with a
  // Claude call behind it and takes minutes. Holding the button's request
  // open for that is what made pressing it look like nothing happening —
  // the request timed out long before the pass did, and the toast said the
  // filing had failed while it was still running.
  memState.consolidating = true;
  $("#kConsolidate").disabled = true;
  $("#kConsolidate").textContent = "Filing…";
  $("#kMemMerging").classList.remove("hidden");
  try {
    const res = await api("api/memory/consolidate", { method: "POST" });
    toast(res.started
      ? "Filing into memory — this takes a few minutes."
      : "A pass is already running — this will land in the same one.");
    memState.watching = true;
    pollMemoryMerge();
  } catch (e) {
    toast("Could not start it: " + e.message);
    $("#kMemMerging").classList.add("hidden");
  } finally {
    memState.consolidating = false;
    renderKnowledge();
  }
});

$("#kMemSave")?.addEventListener("click", async () => {
  const text = $("#kMemTa").value;
  try {
    await api("api/memory", { method: "PUT", body: JSON.stringify({ text }) });
    memState.text = text;
    setMemEditing(false);
    toast("Memory saved");
    renderKnowledge();
  } catch (e) { toast(e.message); }
});


// ----------------------------------------------------------------- docs
// A small markdown subset is enough for the guide, and keeps the page a
// single self-contained file — no bundler, no CDN (the panel runs behind
// ingress with no outbound access anyway).
//
// The content is authored in docs.js and never user-supplied, but the
// renderer escapes first regardless: a docs page is exactly where a lazy
// innerHTML becomes an injection vector later.

const docsState = { section: null, query: "" };

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Inline: `code`, **bold**, [text](url). Applied AFTER escaping.
function inlineMd(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
             '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
}

function renderMarkdown(src) {
  const lines = src.replace(/\r/g, "").split("\n");
  const out = [];
  let i = 0;

  const closeList = (stack) => { while (stack.length) out.push(`</${stack.pop()}>`); };
  const listStack = [];

  while (i < lines.length) {
    const line = lines[i];

    // fenced code, indented too: under a numbered step it usually is. A
    // longer fence holds shorter ones, so it ends at one of its own length.
    const fence = line.match(/^(\s*)(`{3,})([^`]*)$/);
    if (fence) {
      closeList(listStack);
      const lang = fence[3].trim();
      const pad = new RegExp(`^\\s{0,${fence[1].length}}`);
      const end = new RegExp(`^${fence[1] ? "\\s*" : ""}${fence[2]}`);
      const buf = [];
      i++;
      while (i < lines.length && !end.test(lines[i])) buf.push(lines[i++].replace(pad, ""));
      i++;
      out.push(`<pre class="doccode"${lang ? ` data-lang="${esc(lang)}"` : ""}>`
               + `<code>${esc(buf.join("\n"))}</code></pre>`);
      continue;
    }

    // table: a header row followed by a |---| separator
    if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      closeList(listStack);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push('<div class="doctablewrap"><table class="doctable"><thead><tr>'
               + head.map((c) => `<th>${inlineMd(c)}</th>`).join("")
               + "</tr></thead><tbody>"
               + rows.map((r) => "<tr>" + r.map((c) => `<td>${inlineMd(c)}</td>`).join("") + "</tr>").join("")
               + "</tbody></table></div>");
      continue;
    }

    // blockquote
    if (/^>\s?/.test(line)) {
      closeList(listStack);
      const buf = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
      out.push(`<blockquote>${inlineMd(buf.join(" "))}</blockquote>`);
      continue;
    }

    // headings
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) {
      closeList(listStack);
      const level = h[1].length;
      out.push(`<h${level}>${inlineMd(h[2])}</h${level}>`);
      i++;
      continue;
    }

    // lists (one level of nesting is plenty for this guide)
    const li = line.match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);
    if (li) {
      const tag = /\d/.test(li[2]) ? "ol" : "ul";
      const depth = li[1].length >= 2 ? 2 : 1;
      while (listStack.length > depth) out.push(`</${listStack.pop()}>`);
      // A list picked up again after a gap keeps the number it was given.
      const from = tag === "ol" ? parseInt(li[2], 10) : 1;
      if (listStack.length < depth) {
        out.push(from === 1 ? `<${tag}>` : `<ol start="${from}">`);
        listStack.push(tag);
      }
      // continuation lines belong to the item above
      let text = li[3];
      while (i + 1 < lines.length && /^\s{2,}\S/.test(lines[i + 1])
             && !/^\s*([-*]|\d+\.)\s|^\s*`{3,}[^`]*$/.test(lines[i + 1])) {
        text += " " + lines[++i].trim();
      }
      out.push(`<li>${inlineMd(text)}</li>`);
      i++;
      continue;
    }

    if (!line.trim()) { closeList(listStack); i++; continue; }

    // paragraph (join until a blank line)
    const buf = [line];
    while (i + 1 < lines.length && lines[i + 1].trim()
           && !/^(#{1,4}\s|```|\s+`{3,}[^`]*$|>|\s*([-*]|\d+\.)\s|\s*\|)/.test(lines[i + 1])) {
      buf.push(lines[++i]);
    }
    out.push(`<p>${inlineMd(buf.join(" "))}</p>`);
    i++;
  }
  closeList(listStack);
  return out.join("\n");
}

// Search matches section titles and body text, and reports where it hit so
// a result is worth clicking rather than a bare title.
function docsSearch(query) {
  const q = query.trim().toLowerCase();
  if (!q) return null;
  const hits = [];
  (window.BRAIN_DOCS || []).forEach((sec) => {
    const inTitle = sec.title.toLowerCase().includes(q);
    const lines = sec.body.split("\n")
      .filter((l) => l.trim() && !/^(#{1,4}\s|```)/.test(l))
      .filter((l) => l.toLowerCase().includes(q));
    if (inTitle || lines.length) {
      hits.push({
        sec,
        count: lines.length,
        snippet: lines[0] ? lines[0].replace(/^[>\s*-]+/, "").slice(0, 120) : "",
      });
    }
  });
  return hits;
}

function renderDocsNav() {
  const nav = $("#docsNav");
  const hits = docsSearch(docsState.query);
  nav.innerHTML = "";

  if (hits) {
    if (!hits.length) {
      nav.appendChild(el("p", "docsempty", `No matches for “${docsState.query}”`));
      return;
    }
    hits.forEach(({ sec, count, snippet }) => {
      const b = el("button", "docslink"
        + (sec.id === docsState.section ? " active" : ""));
      b.appendChild(el("span", "docslinktitle", sec.title));
      if (snippet) b.appendChild(el("span", "docssnippet", snippet));
      if (count > 1) b.appendChild(el("span", "docscount", `${count} matches`));
      b.addEventListener("click", () => selectDocs(sec.id));
      nav.appendChild(b);
    });
    return;
  }

  // Eight named groups, each a heading over its pages. No glyph on a row:
  // the title is what a page is called, and sixty emoji in one column were
  // sixty more things to read past.
  docGroups().forEach((g) => {
    nav.appendChild(el("div", "docsgroup", g.name));
    g.sections.forEach((sec) => {
      const b = el("button", "docslink"
        + (sec.id === docsState.section ? " active" : ""));
      b.appendChild(el("span", "docslinktitle", sec.title));
      b.addEventListener("click", () => selectDocs(sec.id));
      nav.appendChild(b);
    });
  });
}

// The guide's sections, grouped as `build-docs.py` emits them (already in
// group order). A section with no group is shown under "More" rather than
// dropped: a missing heading must not be a missing page.
function docGroups() {
  const out = [];
  (window.BRAIN_DOCS || []).forEach((sec) => {
    const name = sec.group || "More";
    let g = out.find((x) => x.name === name);
    if (!g) { g = { name, sections: [] }; out.push(g); }
    g.sections.push(sec);
  });
  return out;
}

// The contents fold. Wherever the nav sits beside the page it is always open
// (its summary is not rendered there); where it stacks above the page it
// starts shut, closes again once a section is picked, and opens while a
// search is typed so the hits are what you see.
const DOCS_NARROW = "(max-width: 899.98px)";
function docsNarrow() {
  return Boolean(window.matchMedia && window.matchMedia(DOCS_NARROW).matches);
}
function setDocsFold(open) {
  const fold = $("#docsNavFold");
  if (fold) fold.open = open || !docsNarrow();
}

function selectDocs(id, opts) {
  const sections = window.BRAIN_DOCS || [];
  const sec = sections.find((s) => s.id === id) || sections[0];
  if (!sec) return;
  const cur = $("#docsNavCurrent");
  if (cur) cur.textContent = sec.title;
  if (!(opts && opts.keepFold)) setDocsFold(false);
  docsState.section = sec.id;
  $("#docsBody").innerHTML = renderMarkdown(sec.body);
  $("#docsBody").scrollTop = 0;

  // Highlight the search term in the rendered body so a hit is findable
  // on the page, not just in the sidebar.
  const q = docsState.query.trim();
  if (q) {
    const walker = document.createTreeWalker($("#docsBody"), NodeFilter.SHOW_TEXT);
    const targets = [];
    while (walker.nextNode()) {
      if (walker.currentNode.nodeValue.toLowerCase().includes(q.toLowerCase())) {
        targets.push(walker.currentNode);
      }
    }
    // Split first and escaped after: escaped text says &#39; for the
    // apostrophe somebody searched with.
    const hit = new RegExp(`(${q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi");
    targets.forEach((node) => {
      const span = document.createElement("span");
      span.innerHTML = node.nodeValue.split(hit).map((part, i) =>
        (i % 2 ? `<mark>${esc(part)}</mark>` : esc(part))).join("");
      node.parentNode.replaceChild(span, node);
    });
    const first = $("#docsBody").querySelector("mark");
    if (first) first.scrollIntoView({ block: "center" });
  }
  renderDocsNav();
}

// The Memory tab used to carry a badge counting pending guesses, and it was
// dropped with them: what is left on that tab is a queue that drains itself
// on a timer and a document. Neither is waiting on anybody, and a badge that
// counts work nobody has to do is a badge people learn to ignore — including
// on the tab next to it, which counts work they do.

function renderDocs() {
  if (!docsState.section) selectDocs((window.BRAIN_DOCS || [{}])[0].id);
  else renderDocsNav();
}

$("#docsSearch").addEventListener("input", (ev) => {
  docsState.query = ev.target.value;
  const hits = docsSearch(docsState.query);
  setDocsFold(Boolean(docsState.query.trim()));
  // Jump straight to the best match so typing feels like it does something.
  if (hits && hits.length) selectDocs(hits[0].sec.id, { keepFold: true });
  else renderDocsNav();
});
if (window.matchMedia) {
  const mq = window.matchMedia(DOCS_NARROW);
  const onChange = () => setDocsFold(false);
  if (mq.addEventListener) mq.addEventListener("change", onChange);
}

