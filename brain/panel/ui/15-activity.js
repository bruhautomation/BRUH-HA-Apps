// ------------------------------------------------------------- activity
// What changed, and what changed it.
//
// Everything here is one fetch of Home Assistant's own logbook, mined
// server-side. Nothing is cached and nothing is stored: the window is a
// question somebody is asking now, and a cached copy of a stream is a
// second thing to keep true. Leaving the tab and coming back re-asks,
// which is also what makes "Later" mean now.
const actState = {
  end: null,        // epoch seconds; null means "up to now"
  hours: 24,
  cause: "",
  area: "",         // a room's name, or "-" for the things in none
  kind: "",         // an episodes subject: lights, doors, people…
  q: "",            // words in a device's name
  data: null,
  loading: false,
  seq: 0,           // the last window asked for: an older answer is dropped
  open: "",         // "entity_id|started" of the row whose history is expanded
  night: 0,         // the start of the night whose rows are open
  why: null,
  // The one thing on this tab that spends. Kept per window rather than
  // per visit, and cleared by every window change (`refreshActivity`),
  // because a paragraph about Tuesday under Wednesday's rows is the one
  // answer worse than none.
  summary: null,
  summaryBusy: false,
  summaryError: "",
};

const CAUSE_WORDS = {
  brain: "brAIn",
  automation: "Automation",
  script: "Script",
  scene: "Scene",
  voice: "Voice",
  person: "Person",
  app_account: "From an app",
  unattributed: "No cause recorded",
};

function actTime(ts) {
  return fmtClock(ts);
}

// A row's time with its day when that is not today (#2366): a 24-hour
// window opened at 1:50 AM holds last evening and the minutes since
// midnight, and bare clock times read them all as one day. Today's times
// stay bare; any other day is named ("yesterday 20:50", "Wed 20:50").
function actDayClock(ts) {
  const d = new Date(ts * 1000);
  if (isNaN(d.getTime())) return fmtClock(ts);
  const start = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(new Date()) - start(d)) / 86400000);
  if (diff === 0) return fmtClock(ts);
  return `${diff === 1 ? "yesterday" : WEEKDAY_WORDS[d.getDay()]} ${fmtClock(ts)}`;
}

// A moment in a row as a sentence says it: "at 20:50" today, "yesterday
// at 20:50" or "Wed at 20:50" on another day — never "at yesterday 20:50".
function actAt(ts) {
  const said = actDayClock(ts);
  const clock = fmtClock(ts);
  return said === clock ? `at ${clock}` : `${said.slice(0, said.length - clock.length).trim()} at ${clock}`;
}

// A span in a row: the start with its day when it is not today, and the
// end's own day only when it differs from the start's.
function actDaySpan(a, b) {
  const x = new Date(a * 1000);
  const y = new Date(b * 1000);
  const same = !isNaN(x.getTime()) && !isNaN(y.getTime()) && x.toDateString() === y.toDateString();
  return `${actDayClock(a)}\u2013${same ? fmtClock(b) : actDayClock(b)}`;
}

// The label between Earlier and Later says what the length select beside
// it does not. The current window is "Now" (it was "Last 24 hours", the
// select's own words again); one paged back to is named by its dates, so
// a person three presses back can tell which evening they are reading.
function actAskLabel() {
  if (actState.end) return "Ask about this window";
  const h = actState.hours || 24;
  return `Ask about the last ${h >= 48 ? `${Math.round(h / 24)} days` : `${h} hours`}`;
}

function actDayLabel(end, hours) {
  // The window that ends now says where it starts, with that day's word
  // when it is not today: "Since yesterday 01:50" names both days (#2366),
  // where "Now" under a "Yesterday" band read as yesterday's list.
  if (!end) return `Since ${actDayClock(Date.now() / 1000 - (hours || 24) * 3600)}`;
  const start = end - (hours || 24) * 3600;
  const at = (ts) => weekdayDate(ts) + " " + actTime(ts);
  return `${at(start)} \u2013 ${at(end)}`;
}

async function refreshActivity() {
  const seq = ++actState.seq;
  actState.loading = true;
  // The window is about to change (a day step, a cause filter), so what
  // was said about the old one no longer describes what is on screen.
  // The server caches it against the window, so coming back is free.
  actState.summary = null;
  actState.summaryError = "";
  renderActivity();
  const q = new URLSearchParams({ hours: String(actState.hours) });
  if (actState.end) q.set("end", String(Math.round(actState.end)));
  if (actState.cause) q.set("cause", actState.cause);
  if (actState.area) q.set("area", actState.area);
  if (actState.kind) q.set("kind", actState.kind);
  if (actState.q) q.set("q", actState.q);
  let data;
  try {
    data = await api("api/activity?" + q.toString());
  } catch (e) {
    // A window that could not be fetched is not an empty window, and the
    // difference is the whole design of this tab — so it says which.
    data = { available: false, error: String(e.message || e),
             actions: [], overrides: [], counts: {}, total: 0 };
  }
  if (seq !== actState.seq) return;
  actState.data = data;
  actState.loading = false;
  renderActivity();
}

// The cause picker, counted under the room, kind and words in force
// (`cause_facets`, from the server). A cause this selection holds nothing
// of is left out, because picking it could only ever empty the list; the
// one somebody picked stays, so a selection that no longer holds it still
// shows what is selected. An older server sends only the window's raw
// change counts, which are read as presence without a number.
function renderActFilters(data) {
  const sel = $("#actCause");
  if (!sel) return;
  const facets = Array.isArray(data.cause_facets) ? data.cause_facets : null;
  const counts = {};
  if (facets) facets.forEach((c) => { counts[c.id] = c.count; });
  else Object.entries(data.counts || {}).forEach(([k, n]) => { if (n) counts[k] = null; });
  sel.textContent = "";
  const all = el("option", null, "Any cause");
  all.value = "";
  sel.appendChild(all);
  Object.keys(CAUSE_WORDS)
    .filter((k) => k in counts || actState.cause === k)
    .forEach((k) => {
      const n = counts[k];
      const opt = el("option", null, CAUSE_WORDS[k] + (Number.isFinite(n) ? ` (${n})` : ""));
      opt.value = k;
      sel.appendChild(opt);
    });
  sel.value = actState.cause;
}

// The room picker and the kind pills, off the window's own facets, which the
// server counts under every OTHER filter — so a picker never offers only
// what is already on screen, and a pill the room holds nothing of is not
// offered at all. A room or kind somebody picked stays listed when the
// selection no longer holds it.
function renderActNarrow(data) {
  const sel = $("#actArea");
  if (sel) {
    const areas = data.areas || [];
    sel.textContent = "";
    const all = el("option", null, "Any room");
    all.value = "";
    sel.appendChild(all);
    areas.forEach((a) => {
      const opt = el("option", null, `${a.label} (${a.count})`);
      opt.value = a.id;
      sel.appendChild(opt);
    });
    if (actState.area && !areas.some((a) => a.id === actState.area)) {
      const opt = el("option", null, actState.area === "-" ? "No room" : actState.area);
      opt.value = actState.area;
      sel.appendChild(opt);
    }
    sel.value = actState.area;
  }
  const host = $("#actKinds");
  if (host) {
    host.textContent = "";
    const kinds = (data.kinds || []).slice();
    if (actState.kind && !kinds.some((k) => k.id === actState.kind)) {
      kinds.push({ id: actState.kind, label: actKindLabel(actState.kind), count: 0 });
    }
    host.hidden = kinds.length < 2 && !actState.kind;
    const total = (data.kinds || []).reduce((a, k) => a + k.count, 0);
    const all = [{ id: "", label: "Everything", count: total }].concat(kinds);
    // On a phone the same choice is one select: nine pills wrapped to five
    // rows, and with the filters above them the first screen of the tab
    // held no events at all.
    const pick = el("select", "sel actkindsel");
    pick.setAttribute("aria-label", "What kind of thing");
    all.forEach((k) => {
      const opt = el("option", null, `${k.label} (${k.count})`);
      opt.value = k.id;
      pick.appendChild(opt);
    });
    pick.value = actState.kind || "";
    pick.addEventListener("change", () => {
      actState.kind = pick.value;
      actState.open = "";
      refreshActivity();
    });
    host.appendChild(pick);
    all.forEach((k) => {
      const on = actState.kind === k.id;
      const b = el("button", "pill" + (on ? " active" : ""));
      b.type = "button";
      b.appendChild(el("span", null, k.label));
      b.appendChild(el("span", "pillcount", String(k.count)));
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.addEventListener("click", () => {
        // Pressing the pill that is on turns it off: a pill is a toggle.
        actState.kind = on && k.id ? "" : k.id;
        actState.open = "";
        refreshActivity();
      });
      host.appendChild(b);
    });
  }
  renderActActive(data);
}

// The kind's own word, remembered off the last payload that named it.
const ACT_KIND_NAMES = {};
function actKindLabel(id) {
  return ACT_KIND_NAMES[id] || id;
}

// What is in force, as tags that take themselves off, and Clear all once
// there is more than one — Knowledge's arrangement, so the two tabs filter
// the same way.
function renderActActive(data) {
  (data.kinds || []).forEach((k) => { ACT_KIND_NAMES[k.id] = k.label; });
  const box = $("#actActive");
  if (!box) return;
  box.textContent = "";
  const parts = [];
  if (actState.q) parts.push(["Words", `“${actState.q}”`, () => {
    actState.q = ""; const i = $("#actSearch"); if (i) i.value = "";
  }]);
  if (actState.area) parts.push(["Room", actState.area === "-" ? "No room" : actState.area,
    () => { actState.area = ""; }]);
  if (actState.kind) parts.push(["Kind", actKindLabel(actState.kind), () => { actState.kind = ""; }]);
  if (actState.cause) parts.push(["Caused by", CAUSE_WORDS[actState.cause] || actState.cause,
    () => { actState.cause = ""; }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); actState.open = ""; refreshActivity(); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const all = el("button", "btn-tertiary", "Clear all");
    all.type = "button";
    all.addEventListener("click", clearActFilters);
    box.appendChild(all);
  }
  syncActFilterBtn();
}

// The one Filter press over the room, cause and kind pickers (#1462): it
// says how many of them are in force, and opens or closes their box.
function syncActFilterBtn() {
  const btn = $("#actFilterBtn");
  if (!btn) return;
  const n = [actState.area, actState.kind, actState.cause].filter(Boolean).length;
  const open = !$("#actFilterBox").hidden;
  btn.textContent = n ? `Filter (${n})` : "Filter";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
}
$("#actFilterBtn")?.addEventListener("click", () => {
  const box = $("#actFilterBox");
  box.hidden = !box.hidden;
  syncActFilterBtn();
});

function clearActFilters() {
  actState.q = ""; actState.area = ""; actState.kind = ""; actState.cause = "";
  actState.open = "";
  const i = $("#actSearch"); if (i) i.value = "";
  refreshActivity();
}

// How long an episode covered, in the units a person would say it in.
function epFor(secs) {
  const s = Math.max(0, Math.round(secs || 0));
  if (s < 60) return s + " s";
  const m = Math.round(s / 60);
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  const rest = m % 60;
  return rest ? `${h}h ${rest}m` : `${h}h`;
}

// What one row of this section is ABOUT. The three sentences are three
// different claims about the same shape of record and the SERVER decides
// which (`episodes.SUBJECTS[].reads`), because a renderer guessing would be
// a fourth answer: a momentary motion sensor's "span" is an artefact of
// when it last happened to fire, and reading it as a duration is how a
// hall sensor comes out as "on for 83 minutes".
function epWhen(ep, reads) {
  const at = actDayClock(ep.started);
  // A restart is said by when Home Assistant was back: "restarted at 9:04".
  if (ep.kind === "restart" && ep.last === "started") return actAt(ep.ended);
  // A device that did the same short thing again and again is one row
  // (`episodes._fold_repeats`): over the stretch it kept doing it, or, for
  // one folded over the whole window, when it last did.
  if (ep.since) return `since ${actDayClock(ep.since)}`;
  if (ep.last_at && ep.times === 1) return actAt(ep.last_at);
  if (ep.last_at) {
    const clock = fmtClock(ep.last_at);
    return `last at ${clock} ${actDayClock(ep.last_at).slice(0, -clock.length)}`.trim();
  }
  if (ep.kind === "repeat") return actDaySpan(ep.started, ep.ended);
  if (reads === "moment") {
    return ep.open ? `since ${at}` : actAt(ep.started);
  }
  if (reads === "count") {
    const span = ep.count > 1 ? ` · ${actDaySpan(ep.started, ep.ended)}` : ` · ${at}`;
    return `${ep.count}×${span}`;
  }
  // On since before the window: when it began is not known.
  if (ep.already) return ep.open ? `since before ${at}` : `until ${actDayClock(ep.ended)}`;
  // Offline while it was open: how long that lasted is not known.
  if (ep.unseen) return ep.open ? at : actDaySpan(ep.started, ep.ended);
  if (ep.open) return `since ${at} · ${epFor(ep.duration_s)} so far`;
  if (ep.duration_s < 60) return at;
  return `${actDaySpan(ep.started, ep.ended)} · ${epFor(ep.duration_s)}`;
}

// A stretch open or unlocked shorter than this is not worth a word
// (`episodes.LONG_S`).
const EP_LONG_S = 600;

// The end of a folded row that is not over: "opened 5 times · still open".
function epStill(ep, lock) {
  if (ep.problem) return " · not cleared";
  if (ep.last !== ep.first) return ` · now ${ep.said_last}`;
  return ` · still ${lock ? "unlocked" : ep.subject === "openings" ? "open" : ep.said_last}`;
}

// The state, in as few words as it takes. A single-change episode is one
// word; a run is where it started and where it ended.
function epStates(ep) {
  // A restart's own states ("stopped → started") say what its name does;
  // what is worth a line is what it took down with it, folded into it on
  // the server (`episodes._fold_dropouts`).
  if (ep.kind === "restart") {
    const n = ep.devices || 0;
    const off = ep.offline || 0;
    return n ? `${n} device${n === 1 ? "" : "s"} went unavailable`
      + (off ? ` · ${off} still offline` : " and came back") : "";
  }
  // A door or a lock used again and again, and a safety sensor or a fault
  // that kept going back to normal, fold into one row
  // (`episodes._mark_safety`): "opened N times · longest open 25 min",
  // "locked and unlocked N times", "reported a problem N times · all cleared".
  // One still in that state says so, and `epWhen` says since when.
  if (ep.kind === "repeat") {
    const lock = String(ep.entity_id || "").startsWith("lock.");
    return `${lock ? "locked and unlocked" : ep.said_first} `
      + (ep.times === 1 ? "once" : `${ep.times} times`)
      + (ep.longest_s >= EP_LONG_S
         ? ` · ${ep.at_least ? "" : "longest "}${lock ? "unlocked" : "open"} `
           + `${ep.at_least ? "at least " : ""}${epFor(ep.longest_s)}` : "")
      + (ep.offline_since ? ` · offline since ${actDayClock(ep.offline_since)}`
         + (ep.offline_in ? `, not seen to ${lock ? "lock"
           : ep.subject === "openings" ? "close" : "clear"}` : "") : "")
      + (ep.open ? epStill(ep, lock) : "")
      + (ep.unseen ? " · offline for part of it" : "")
      + (ep.cleared && !lock ? " · all cleared" : "");
  }
  const off = ep.kind === "mass" && ep.first && ep.offline
    ? ` · ${ep.offline} still offline` : "";
  // In words, never the raw state (`episodes._say`): "reported a problem",
  // not "on".
  const first = ep.said_first;
  const last = ep.said_last;
  const gap = ep.unseen ? " · offline for part of it" : "";
  if (!last || last === first) return (first || "") + off + gap;
  return `${first} → ${last}${off}${gap}`;
}

// Where something played, when the player's own name does not say.
function epRoom(ep) {
  const name = String(ep.called || ep.name || "").toLowerCase();
  return ep.subject === "media" && ep.area && !name.includes(ep.area.toLowerCase())
    ? ` \u00b7 ${ep.area}` : "";
}

function causeSaid(row, between) {
  // An app's own account is where a change came from, not somebody (#3254).
  if (row.cause === "app_account" && row.by_name) return `From ${row.by_name}`;
  return (CAUSE_WORDS[row.cause] || row.cause) + (row.by_name ? between + row.by_name : "");
}

// Empty for a row nothing claims. That was "No cause recorded" on every
// such row — 14,249 of 15,098 on a real house — which is one fact said
// fourteen thousand times; the foot says it once instead. A row nothing
// caused that began around a restart says so, because that IS its cause.
function epCause(ep) {
  if (!ep.cause || ep.cause === "unattributed") {
    return ep.near_restart ? "Around the Home Assistant restart" : "";
  }
  return causeSaid(ep, ": ");
}

// What the house says now, where it disagrees with the logbook. The
// server ends an entity's newest row in its live state (`episodes._fold_live`,
// #1991), so a row says that in its own states, like every other; only a
// row a fold left behind still carries `live`, said as a word.
function epNote(ep) {
  if (ep.live) return `now ${ep.live}`;
  return "";
}

function epKey(ep) {
  return (ep.entity_id || ep.kind || "") + "|" + Math.round(ep.started);
}

// Last night in one sentence, first in the list, and under it the rows that
// began and ended in it, which are not in the sections below (`night`, from
// the server). With a filter on its rows stay below and it is a line.
function renderNight(host, night) {
  if (!night) return;
  const box = el(night.count ? "details" : "div", "actnight");
  const line = night.count ? el("summary") : box;
  line.appendChild(el("b", null, night.label));
  if (night.said) line.append(` ${night.said}`);
  if (night.count) {
    line.appendChild(el("span", "actnightn", `${night.count} thing${
      night.count === 1 ? "" : "s"} happened that night`));
    box.appendChild(line);
    night.sections.forEach((sec) => box.appendChild(actSection(sec)));
    box.open = actState.night === night.start;
    box.addEventListener("toggle", () => { actState.night = box.open ? night.start : 0; });
  }
  host.appendChild(box);
}

// When the house was empty — the one thing on this tab that Home Assistant
// holds every fact for and has never said. A quiet time marker at the head
// of the list, one per day it names ("Today: the house was empty from 10:05
// to 12:18."), not a box beside the line about now: under "Sam and Alex
// are home" a boxed "the house was empty" read as a contradiction, when it
// is a when. One sentence, about the house (#1121).
function renderAwayBand(host, away) {
  if (!away || !away.length) return;
  const days = [];
  away.slice(0, 6).forEach((s) => {
    const day = actDayWord(s.start);
    const last = days[days.length - 1];
    if (last && last.day === day) last.spans.push(s);
    else days.push({ day, spans: [s] });
  });
  days.forEach((d) => {
    const line = el("div", "actaway");
    line.appendChild(el("b", "actawayday", d.day));
    line.appendChild(el("span", null, awaySentence(d.spans)));
    host.appendChild(line);
  });
}

// "Today", "Yesterday", or the day's date: what a marker in a list says.
function actDayWord(ts) {
  const day = new Date(ts * 1000);
  const today = new Date();
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diff = Math.round((start(today) - start(day)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return weekdayDate(ts);
}

function awaySentence(spans) {
  const done = spans.filter((s) => !s.ongoing)
    .map((s) => `from ${clockSpan(s.start, s.end, " to ")}`);
  const now = spans.find((s) => s.ongoing);
  const list = (xs) => xs.length < 2 ? xs.join("")
    : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
  // A sentence of its own beside the day's label, so it starts with a
  // capital (#1991): "Today  The house was empty from 10:05 to 12:18."
  if (!done.length) return now ? `The house has been empty since ${actTime(now.start)}.` : "";
  return `The house was empty ${list(done)}`
    + (now ? `, and has been again since ${actTime(now.start)}.` : ".");
}

// The paragraph, and the press that buys it. Rendered as three states,
// because "nobody has asked" and "it could not answer" are different
// things and only one of them is worth pressing again.
function renderSummary(host) {
  const sum = actState.summary;
  if (sum && sum.text) {
    const box = el("div", "actsum");
    box.appendChild(el("p", null, sum.text));
    const foot = el("div", "actsumfoot");
    // With the time it was read up to, so a paragraph that says what was
    // still going on is not read as now an hour later (#2440).
    const upto = sum.end ? ` up to ${actDayClock(sum.end)}` : "";
    foot.appendChild(el("span", null, sum.cached
      ? `brAIn read this window${upto}, earlier` : `brAIn read this window${upto}`));
    const again = el("button", "btn tiny ghost", "Ask again");
    tip(again, "Spends one Claude run on this window. The rest of this tab "
      + "costs nothing and never has.");
    again.addEventListener("click", () => askActivitySummary(true));
    foot.appendChild(again);
    box.appendChild(foot);
    host.appendChild(box);
    return;
  }
  const row = el("div", "actask");
  // Named for what it asks about: the window on screen (#1462).
  const btn = el("button", "btn small",
    actState.summaryBusy ? "Reading the day…" : actAskLabel());
  btn.disabled = !!actState.summaryBusy;
  tip(btn, "What does this add up to? One Claude run over what is on "
    + "this screen; everything else here is read from the logbook.");
  btn.addEventListener("click", () => askActivitySummary(false));
  row.appendChild(btn);
  if (actState.summaryError) {
    row.appendChild(el("span", "actaskerr", actState.summaryError));
  }
  host.appendChild(row);
}

async function askActivitySummary(again) {
  if (actState.summaryBusy) return;
  actState.summaryBusy = true;
  actState.summaryError = "";
  if (again) actState.summary = null;
  renderActivity();
  const { hours, end } = actState;
  const q = new URLSearchParams({ hours: String(hours) });
  if (end) q.set("end", String(Math.round(end)));
  // Said only over the window it was asked about; the server keeps it, so
  // asking again on the way back is free.
  const still = () => hours === actState.hours && end === actState.end;
  try {
    const data = await api("api/activity/summary?" + q.toString(),
                           { method: "POST" });
    if (still()) actState.summary = { text: data.summary || "", cached: !!data.cached,
                         run_id: data.run_id || "", end: Number(data.end) || 0 };
  } catch (e) {
    if (still()) actState.summaryError = e.message || String(e);
  }
  actState.summaryBusy = false;
  renderActivity();
}


// How old the situation's frame may be and still be read as now: the
// server rebuilds it every three minutes (`situation.REFRESH_S`).
const ACT_NOW_LIVE_S = 6 * 60;

// The top line of What happened: the situation reading, in its own words.
// One read per visit, the same `/api/situation` the Resident keeps current.
async function refreshActNow() {
  let d = null;
  try { d = await api("api/situation"); } catch (_err) { d = null; }
  const node = $("#actNow");
  if (!node) return;
  node.textContent = "";
  // The headline and the line under it describe the same moment (#1303).
  // An earlier sentence under a heading about now read as a contradiction
  // ("Someone's home" over "The house is empty"), so a stale sentence is
  // not shown: what stands out now is said from the frame instead.
  let said = "";
  if (d && d.sentence && !d.sentence_stale) {
    const names = d.names || {};
    said = prettyText(String(d.sentence).replace(/\b[a-z_]+\.[a-z0-9_]+\b/g,
      (id) => names[id] || id));
  } else if (d) {
    said = actStandsOut(d);
  }
  // The mode alone is a bold heading over nothing: without a line under
  // it there is nothing to show.
  if (!said) { node.hidden = true; return; }
  node.appendChild(el("b", "actnowmode", actHeadline(d)));
  // Said with its time when the read it rests on is not live (#2440): the
  // frame is rebuilt every few minutes, so one older than that is a
  // picture of the house then, not now.
  const at = Number(d && d.frame_at) || 0;
  if (at && Date.now() / 1000 - at > ACT_NOW_LIVE_S) said += ` (as of ${fmtClock(at)})`;
  node.appendChild(el("span", "actnowsaid", said));
  node.hidden = false;
}

function actList(xs) {
  return xs.length < 2 ? xs.join("")
    : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

// Who is home, from the person entities the reading was built on; a mode
// that says more than who (asleep, waking, guests, empty) is said as itself.
function actHeadline(d) {
  const mode = HOUSE_MODE_WORDS[d.house_mode] ? d.house_mode : "unknown";
  if (["away", "asleep", "waking", "guests"].includes(mode)) return HOUSE_MODE_WORDS[mode];
  const pres = (d.frame && d.frame.presence) || {};
  const home = (pres.available ? pres.people || [] : [])
    .filter((p) => p && p.home === true).map((p) => String(p.name || "").trim())
    .filter(Boolean);
  if (home.length > 3) return `${home.length} people are home`;
  if (home.length) return `${actList(home)} ${home.length === 1 ? "is" : "are"} home`;
  return HOUSE_MODE_WORDS[mode];
}

// What stands out now when there is no current sentence: the rooms in use
// and the machines running, by name, with no reading beside them.
function actStandsOut(d) {
  const parts = [];
  const rooms = (d.rooms_in_use || []).map(String).filter(Boolean).slice(0, 4);
  if (rooms.length) parts.push(`${actList(rooms)} in use`);
  const running = ((d.frame && d.frame.appliances) || [])
    .map((a) => String((a && a.name) || "").trim()).filter(Boolean).slice(0, 3);
  // "The dryer is running": a machine said as the house says it.
  if (running.length) {
    parts.push(`${actList(running)} ${running.length === 1 ? "is" : "are"} running`);
  }
  return parts.join(" · ");
}

function renderActivity() {
  const list = $("#actList");
  if (!list) return;
  const data = actState.data;
  $("#actRange").textContent = actDayLabel(actState.end, actState.hours);
  // "Later" is meaningless on the window that already ends now.
  $("#actNext").disabled = !actState.end;
  const head = $("#actSummary");
  if (head) head.textContent = "";

  if (actState.loading && !data) {
    list.innerHTML = `<div class="actempty">Reading the logbook&hellip;</div>`;
    return;
  }
  if (!data) { list.innerHTML = ""; return; }

  if (!data.available) {
    renderActFilters({});
    renderActActive({});
    // Filters over a tab that cannot read anything are controls with nothing
    // to choose, so they go until the logbook answers.
    document.querySelectorAll("#actArea, #actCause, #actFilterBtn").forEach((n) => { n.hidden = true; });
    $("#actFilterBox").hidden = true;
    list.innerHTML = `<div class="actempty">Home Assistant's logbook could not be `
      + `read, so this tab cannot show what happened. Check that the Logbook is `
      + `turned on in Home Assistant (it should appear in its sidebar).</div>`;
    return;
  }

  document.querySelectorAll("#actArea, #actCause, #actFilterBtn").forEach((n) => { n.hidden = false; });
  renderActFilters(data);
  renderActNarrow(data);
  const sections = data.sections || [];
  if (head && (sections.length || (data.night && data.night.count))) renderSummary(head);

  if (!sections.length && (actState.area || actState.kind || actState.q || actState.cause)) {
    list.innerHTML = `<div class="actempty">Nothing matches in this window. `
      + `Try a longer window, or <button type="button" class="btn-tertiary actclear">`
      + `clear the filters</button>.</div>`;
    const btn = list.querySelector(".actclear");
    if (btn) btn.addEventListener("click", clearActFilters);
    return;
  }
  if (!sections.length && !data.night) {
    list.innerHTML = `<div class="actempty">Nothing happened in this window.`
      + (data.dropped
         ? ` ${data.dropped.toLocaleString()} sensor readings did arrive — `
           + `a reading is not something that happened, so they are not listed.`
         : "")
      + `</div>`;
    return;
  }

  const frag = document.createDocumentFragment();
  renderNight(frag, data.night);
  renderAwayBand(frag, data.away);
  sections.forEach((sec) => frag.appendChild(actSection(sec)));
  // What this list is NOT showing, said out loud. A view that silently
  // drops nine tenths of its input is the one it replaced.
  const foot = el("div", "actfoot");
  const shown = `${data.episodes} thing${data.episodes === 1 ? "" : "s"} `
    + `happened, across ${data.changes.toLocaleString()} changes`;
  foot.textContent = data.dropped
    ? `${shown}. ${data.dropped.toLocaleString()} sensor readings are not `
      + `listed — a reading is not something that happened.`
    : `${shown}.`;
  // Once, here, rather than on every row it is true of.
  const orphans = (data.counts || {}).unattributed || 0;
  if (orphans) {
    foot.textContent += ` ${orphans.toLocaleString()} of the changes have no `
      + `recorded cause: a wall switch and a device's own integration reach `
      + `Home Assistant the same way, so a row with nothing beside it is one `
      + `the logbook could not attribute.`;
  }
  frag.appendChild(foot);
  list.innerHTML = "";
  list.appendChild(frag);
}

function actSection(sec) {
  const box = el("section", "actsec");
  box.dataset.section = sec.id;
  const h = el("div", "actsechead");
  h.appendChild(el("h3", null, sec.label));
  h.appendChild(el("span", "actseccount", sec.total > sec.episodes.length
    ? `${sec.episodes.length} of ${sec.total}`
    : String(sec.total)));
  box.appendChild(h);
  sec.episodes.forEach((ep) => {
    const key = epKey(ep);
    const row = document.createElement("button");
    row.className = "actrow";
    row.dataset.cause = ep.cause;
    row.dataset.key = key;
    // A folded row holds its own changes, so there is nothing to fetch.
    row.dataset.entity = ep.lines ? "" : (ep.entity_id || "");
    if (ep.kind) row.dataset.kind = ep.kind;
    if (ep.problem) row.dataset.problem = "1";
    if (ep.cleared) row.dataset.cleared = "1";
    const cause = epCause(ep);
    const note = epNote(ep);
    // A safety problem is said in words on its row, apart from the routine
    // ones, never by colour alone (#1566). A classed sensor's own words
    // already say it ("reported low battery", "found water"), so the flag
    // is for a row whose state alone does not (a siren "on"), which the
    // server marks (`episodes._say`); both read
    // "<device> — Safety problem — reported a problem" (#1822).
    row.innerHTML = `<span class="what"><b>${esc(ep.called || ep.name)}</b>`
      + (ep.flag ? '<span class="actflag">Safety problem</span>' : "")
      + `<span class="st">${esc(epStates(ep) + epRoom(ep))}</span></span>`
      + `<span class="when">${esc(epWhen(ep, sec.reads))}</span>`
      + (cause ? `<span class="cause">${esc(cause)}</span>` : "")
      + (note ? `<span class="actnote">${esc(note)}</span>` : "")
      + (ep.undid
         ? `<span class="actundid">a person undid ${esc(ep.undid)}</span>` : "");
    // A restart names no entity, so there is no history to open under it —
    // only the devices it took down, when it took any.
    const folded = ep.kind === "mass" || ep.kind === "together"
      || (ep.kind === "restart" && (ep.entities || []).length);
    if (!ep.entity_id && !folded) row.disabled = true;
    box.appendChild(row);
    if (actState.open === key) {
      const why = el("div", "actwhy");
      why.innerHTML = folded ? actMassHtml(ep) : actWhyHtml(ep);
      box.appendChild(why);
    }
  });
  return box;
}

// A collapsed burst opens onto the entities it collapsed — already in the
// payload, so nothing is fetched. The server lists the ones still offline
// first (`offline` of them), so they are read before the ones that returned.
function actMassHtml(ep) {
  // Covers one cause moved at once (`episodes._fold_together`): which ones,
  // by name, and what moved them.
  if (ep.kind === "together") {
    const names = ep.names || ep.entities || [];
    const cause = epCause(ep);
    return `<div>${esc(String(names.length))} moved together`
      + (cause ? ` (${esc(cause)})` : "") + `:</div>`
      + names.map((n) => `<div>${esc(n)}</div>`).join("");
  }
  const ids = ep.entities || [];
  const more = (ep.devices || ids.length) - ids.length;
  const off = Math.min(ep.offline || 0, ids.length);
  const list = (part) => part.map((id) => `<div><code>${esc(id)}</code></div>`).join("");
  const lead = ep.kind === "restart"
    ? `${esc(String(ep.devices || ids.length))} entities went unavailable `
      + `while Home Assistant restarted`
      + (off ? "." : ", and came back with it:")
    : ep.reconnect ? "Offline, then back as before. What one briefly reported "
      + "on its way back is not listed as an opening or a closing:"
    : `${esc(String(ep.devices || ids.length))} entities changed `
      + `together, with nothing recorded as the cause — an integration `
      + `reloading or reconnecting does this` + (off ? "." : ":");
  const body = off
    ? `<div>Still offline:</div>${list(ids.slice(0, off))}`
      + (ids.length > off ? `<div>Came back:</div>${list(ids.slice(off))}` : "")
    : list(ids);
  return `<div>${lead}</div>` + body
    + (more > 0 ? `<div>and ${esc(String(more))} more</div>` : "");
}

// What a row opens onto: every change behind a folded one, which came with
// it, so what is listed is what its line counted; for any other row,
// everything the entity did in the window.
function actWhyHtml(ep) {
  const why = actState.why;
  if (!ep.lines && (!why || why.entity_id !== ep.entity_id)) return "Reading&hellip;";
  const lines = ep.lines || why.lines || [];
  if (!lines.length) {
    return `Nothing else changed <code>${esc(ep.entity_id)}</code> in this window.`;
  }
  return (ep.subject === "media" ? "<div>What it did, newest first:</div>" : ep.lines
    ? `<div>Each time <code>${esc(ep.entity_id)}</code> changed, newest first:</div>`
    : `<div>Everything that changed <code>${esc(ep.entity_id)}</code> `
      + `in this window, newest first:</div>`)
    + lines.map((c) => {
      // Escaped as one string rather than assembled from escaped parts:
      // `causeSaid` falls through to whatever the
      // server called an unknown cause, and that fallback was the one
      // piece of this row reaching innerHTML unescaped — which the
      // sibling renderer above does not do, and the difference between
      // two renderers of the same thing is exactly how that happens.
      // A folded row's list can be long, so there "No cause recorded" is
      // left to the foot of the page, which says it once.
      const cause = c.cause !== "unattributed"
        ? causeSaid(c, " · ")
        : ep.lines ? "" : CAUSE_WORDS.unattributed;
      return `<div><span class="t">${esc(actDayClock(c.ts))}</span> &rarr; `
        + `${esc(c.said)}${cause ? ` &mdash; ${esc(cause)}` : ""}</div>`;
    }).join("");
}

async function actOpenRow(key, entityId) {
  if (actState.open === key) { actState.open = ""; actState.why = null;
                               renderActivity(); return; }
  actState.open = key;
  actState.why = null;
  renderActivity();
  // A collapsed burst carries its own list; there is no one entity to ask.
  if (!entityId) return;
  const q = new URLSearchParams({ hours: String(actState.hours) });
  if (actState.end) q.set("end", String(Math.round(actState.end)));
  try {
    const data = await api(
      `api/activity/entity/${encodeURIComponent(entityId)}?` + q.toString());
    actState.why = data;
  } catch (e) {
    actState.why = { entity_id: entityId, lines: [] };
  }
  // The row may have gone (a filter press, a day step) while this was in
  // flight; renderActivity draws whatever is open now, which may be nothing.
  if (actState.open === key) renderActivity();
}

$("#actArea")?.addEventListener("change", (ev) => {
  actState.area = ev.currentTarget.value;
  actState.open = "";
  refreshActivity();
});
$("#actHours")?.addEventListener("change", (ev) => {
  actState.hours = Number(ev.currentTarget.value) || 24;
  actState.open = "";
  refreshActivity();
});
(function wireActSearch() {
  const input = $("#actSearch");
  if (!input) return;
  let timer = 0;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      actState.q = input.value.trim();
      actState.open = "";
      refreshActivity();
    }, 300);
  });
})();

$("#actCause")?.addEventListener("change", (ev) => {
  actState.cause = ev.currentTarget.value;
  actState.open = "";
  refreshActivity();
});

// Delegated: every row in this list is rebuilt on each render.
document.addEventListener("click", (ev) => {
  const row = ev.target.closest && ev.target.closest(".actrow");
  if (!row) return;
  actOpenRow(row.dataset.key, row.dataset.entity);
});

$("#actPrev").addEventListener("click", () => {
  actState.end = (actState.end || Date.now() / 1000) - actState.hours * 3600;
  actState.open = "";
  refreshActivity();
});
$("#actNext").addEventListener("click", () => {
  if (!actState.end) return;
  const next = actState.end + actState.hours * 3600;
  // Stepping forward past now lands on the live window, which is what
  // "Later" means at the end of the list rather than a window ending in
  // the future with nothing in it.
  actState.end = next >= Date.now() / 1000 - 60 ? null : next;
  actState.open = "";
  refreshActivity();
});

