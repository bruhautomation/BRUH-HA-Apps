// BRUH Bambu Studio panel. Plain script, no build step.
//
// Every URL here is RELATIVE: ingress mounts the panel under
// /api/hassio_ingress/<token>/, so "/api/state" would be a request to Home
// Assistant's own root. BRUH Print shipped that bug once.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const state = { data: null, files: [], fileQuery: "", fileSort: "new", fileShow: "all", view: "studio", busy: new Set(), armed: null };

function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) {
    init.method = init.method || "POST";
    init.body = JSON.stringify(opts.json);
    init.headers["Content-Type"] = "application/json";
  }
  return fetch(path.replace(/^\//, ""), init).then(async (r) => {
    let body = {};
    try { body = await r.json(); } catch (_) { body = {}; }
    if (!r.ok || body.ok === false) throw new Error(body.error || `HTTP ${r.status}`);
    return body;
  });
}

function toast(text, bad = false) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.toggle("bad", bad);
  el.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { el.hidden = true; }, bad ? 7000 : 3500);
}

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

function duration(minutes) {
  if (minutes == null) return "";
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return h ? `${h} h ${m} min` : `${m} min`;
}

// ---------------------------------------------------------------- tabs ---
function show(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.dataset.view !== view; });
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-selected", t.dataset.view === view));
  document.body.classList.toggle("studio-open", view === "studio");
  document.body.classList.toggle("wide", view === "design");
  try { localStorage.setItem("bambu.view", view); } catch (_) { /* storage may be refused in an iframe */ }
  if (view === "files") loadFiles();
  if (view === "printers" && state.data) renderPrinters();
  if (view === "settings") { renderSettings(); loadSlices(); }
  if (view === "studio") connectScreen();
}

// -------------------------------------------------------------- studio ---
function screenUrl() {
  // noVNC builds its websocket as host + "/" + path, so the path carries
  // the ingress prefix this page was served under.
  const base = location.pathname.replace(/^\//, "").replace(/[^/]*$/, "");
  const q = new URLSearchParams({ autoconnect: "1", resize: "scale", reconnect: "1",
    reconnect_delay: "3000", path: `${base}websockify`, show_dot: "1" });
  return `novnc/vnc.html?${q}`;
}

// A touch screen gets noVNC on this page with zoom, pan and a keyboard
// (touchscreen.js); a mouse keeps the stock noVNC page in the frame.
function touchScreen() {
  return window.TouchScreen && window.TouchScreen.wantedHere() ? window.TouchScreen : null;
}

function connectScreen() {
  const frame = $("#screen");
  const s = state.data && state.data.studio;
  const touch = touchScreen();
  if (touch) {
    frame.hidden = true;
    if (s && s.running) touch.connect();
    return;
  }
  if (s && s.running && !frame.getAttribute("src")) frame.src = screenUrl();
  watchFrame();
}

// The desktop's frame says what the phone says (touchscreen.js): until
// noVNC's own page is connected the frame is hidden, so its error box and
// side tab never show, and the black area says "Connecting…" or, once noVNC
// gave up, the phone's sentence with Retry (and a retry every few seconds
// underneath, keeping the sentence). noVNC's page marks its state on its
// <html> (noVNC_connected, noVNC_connecting, noVNC_reconnecting) and shows
// a failure in its status box or its Connect dialog. A page in the frame
// without noVNC's UI is left alone.
const SCREEN_FAILED = "Bambu Studio is running, but its screen did not connect.";
const frameWatch = { timer: null, retry: null, failed: false };
function frameState(frame) {
  try {
    const doc = frame.contentDocument;
    if (!doc || !doc.documentElement) return "loading";
    if (!doc.getElementById("noVNC_status")) return doc.readyState === "complete" ? "other" : "loading";
    const html = doc.documentElement.classList;
    if (html.contains("noVNC_connected")) return "connected";
    if (html.contains("noVNC_connecting") || html.contains("noVNC_reconnecting")) return "connecting";
    const status = doc.getElementById("noVNC_status");
    const dialog = doc.getElementById("noVNC_connect_dlg");
    if (status.classList.contains("noVNC_status_error") || (dialog && dialog.classList.contains("noVNC_open"))) {
      return "failed";
    }
    return "connecting";
  } catch (_) { return "other"; }
}

function sayScreen(text, retry = false) {
  $("#screenStateText").textContent = text || "";
  $("#screenRetry").hidden = !retry;
  $("#screenState").hidden = !text;
}

function reloadFrame() {
  clearTimeout(frameWatch.retry);
  frameWatch.retry = null;
  const frame = $("#screen");
  if (frame.hidden) return;
  frame.src = screenUrl();
}

function watchFrame() {
  const frame = $("#screen");
  const live = state.view === "studio" && !frame.hidden && frame.getAttribute("src");
  if (!live) {
    clearInterval(frameWatch.timer);
    clearTimeout(frameWatch.retry);
    frameWatch.timer = frameWatch.retry = null;
    frameWatch.failed = false;
    frame.style.visibility = "";
    sayScreen("");
    return;
  }
  if (frameWatch.timer) return;
  const look = () => {
    if (state.view !== "studio" || frame.hidden || !frame.getAttribute("src")) { watchFrame(); return; }
    const now = frameState(frame);
    if (now === "connected" || now === "other") {
      frameWatch.failed = false;
      frame.style.visibility = "";
      sayScreen("");
      return;
    }
    frame.style.visibility = "hidden";
    if (now === "failed" && !frameWatch.retry) {
      frameWatch.failed = true;
      frameWatch.retry = setTimeout(reloadFrame, 3000);
    }
    sayScreen(frameWatch.failed ? SCREEN_FAILED : "Connecting to Bambu Studio…", frameWatch.failed);
  };
  frameWatch.timer = setInterval(look, 500);
  look();
}

// What an install under way is doing, or "" with none.
function installing() {
  const inst = state.data.studio.install || {};
  const pct = inst.progress != null ? ` ${inst.progress}%` : "";
  return { resolving: "Looking up the Bambu Studio release…",
    downloading: `Downloading Bambu Studio ${inst.version || ""}…${pct}`,
    extracting: "Unpacking Bambu Studio…" }[inst.phase] || "";
}

function renderStudio() {
  const s = state.data.studio;
  const box = $("#studioStatus");
  const inst = s.install || {};
  box.replaceChildren();
  let text = "";
  const buttons = [];
  if (installing()) {
    text = installing();
  } else if (!s.installed) {
    text = inst.phase === "failed" ? `Bambu Studio could not be installed: ${inst.error}`
      : "Bambu Studio is not installed yet.";
    buttons.push(el("button", { class: "primary", onclick: () => install(false) }, "Install"));
  } else if (!s.running && s.missing_libraries && s.missing_libraries.length) {
    text = `Bambu Studio ${s.version || ""} needs system libraries this add-on does not have yet: `
      + `${s.missing_libraries.join(", ")}. Update BRUH Bambu Studio, or pin an older Bambu Studio `
      + "version in the add-on's Configuration tab.";
  } else if (!s.running && s.paused_for) {
    text = `Bambu Studio is closed while a print is ${s.paused_for}; it opens again when that is done.`;
  } else if (!s.running) {
    text = s.wanted ? (s.next_start_in ? `Bambu Studio closed; starting it again in ${s.next_start_in} s.`
      : "Starting Bambu Studio…") : "Bambu Studio is stopped.";
    buttons.push(el("button", { class: "primary", onclick: () => studio("restart") }, "Start"));
  }
  if (inst.phase === "failed" && s.installed) text = inst.error;
  box.hidden = !text;
  if (text) {
    box.append(el("p", {}, text));
    if (s.log_tail && s.log_tail.length && !s.running && s.installed) {
      box.append(el("details", {}, el("summary", {}, "What it last printed"),
        el("pre", {}, s.log_tail.join("\n"))));
    }
    if (buttons.length) box.append(el("div", { class: "row" }, buttons));
  }
  // No frame while there is nothing to show: a black rectangle under the
  // install notice reads as a broken screen.
  $("#screen").hidden = !s.running || !!touchScreen();
  if (!s.running) {
    $("#screen").removeAttribute("src");
    watchFrame();
    if (touchScreen()) touchScreen().hide();
  }
  if (state.view === "studio") connectScreen();
}

async function install(force) {
  try {
    await api("api/studio/install", { json: { force } });
    toast("Downloading Bambu Studio — this takes a few minutes.");
    refresh();
  } catch (e) { toast(e.message, true); }
}

async function studio(action, file) {
  try {
    await api(`api/studio/${action}`, { json: file ? { file } : {} });
    $("#screen").removeAttribute("src");
    if (touchScreen()) touchScreen().disconnect();
    if (action === "open") { show("studio"); toast("Opening it in Bambu Studio…"); }
    setTimeout(refresh, 1500);
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------ printers ---
async function command(printer, action, extra = {}) {
  const key = `${printer.id}:${action}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  try {
    const r = await api("api/printer/command", { json: { printer: printer.id, action, ...extra } });
    const said = { refresh: "Asked for a full report.", reconnect: "Reconnecting…",
      ams_refresh: "Reading the tray again…" }[action];
    toast(r.note || said || `${printer.name}: ${action} sent.`, Boolean(r.note));
    refresh();
  } catch (e) { toast(e.message, true); } finally { state.busy.delete(key); }
}

// Icons are Material Design paths (Apache 2.0), drawn inline so the panel
// needs nothing from the internet. Static strings only: nothing a printer
// or a person typed ever reaches innerHTML.
const ICONS = {
  light: "M12,2A7,7 0 0,0 5,9C5,11.38 6.19,13.47 8,14.74V17A1,1 0 0,0 9,18H15A1,1 0 0,0 16,17V14.74C17.81,13.47 19,11.38 19,9A7,7 0 0,0 12,2M9,21A1,1 0 0,0 10,22H14A1,1 0 0,0 15,21V20H9V21Z",
  pause: "M14,19H18V5H14M6,19H10V5H6V19Z",
  play: "M8,5.14V19.14L19,12.14L8,5.14Z",
  full: "M5,5H10V7H7V10H5V5M14,5H19V10H17V7H14V5M17,14H19V19H14V17H17V14M10,17V19H5V14H7V17H10Z",
  refresh: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
  stop: "M18,18H6V6H18V18Z",
  nozzle: "M15 13V5A3 3 0 0 0 9 5V13A5 5 0 1 0 15 13M12 4A1 1 0 0 1 13 5V8H11V5A1 1 0 0 1 12 4Z",
  bed: "M3 17H21V19H3V17M5 5H7V15H5V5M9 5H11V15H9V5M13 5H15V15H13V5M17 5H19V15H17V5Z",
  chamber: "M21,16.5C21,16.88 20.79,17.21 20.47,17.38L12.57,21.82C12.41,21.94 12.21,22 12,22C11.79,22 11.59,21.94 11.43,21.82L3.53,17.38C3.21,17.21 3,16.88 3,16.5V7.5C3,7.12 3.21,6.79 3.53,6.62L11.43,2.18C11.59,2.06 11.79,2 12,2C12.21,2 12.41,2.06 12.57,2.18L20.47,6.62C20.79,6.79 21,7.12 21,7.5V16.5M12,4.15L6.04,7.5L12,10.85L17.96,7.5L12,4.15M5,15.91L11,19.29V12.58L5,9.21V15.91M19,15.91V9.21L13,12.58V19.29L19,15.91Z",
  fan: "M12,11A1,1 0 0,0 11,12A1,1 0 0,0 12,13A1,1 0 0,0 13,12A1,1 0 0,0 12,11M12.5,2C17,2 17.11,5.57 14.75,6.75C13.76,7.24 13.32,8.29 13.13,9.22C13.61,9.42 14.03,9.73 14.35,10.13C18.05,8.13 22.03,8.92 22.03,12.5C22.03,17 18.46,17.1 17.28,14.73C16.78,13.74 15.72,13.3 14.79,13.11C14.59,13.59 14.28,14 13.88,14.34C15.87,18.03 15.08,22 11.5,22C7,22 6.91,18.42 9.27,17.24C10.25,16.75 10.69,15.71 10.89,14.79C10.4,14.59 9.97,14.27 9.65,13.87C5.96,15.85 2,15.07 2,11.5C2,7 5.56,6.89 6.74,9.26C7.24,10.25 8.29,10.68 9.22,10.87C9.41,10.39 9.73,9.97 10.14,9.65C8.15,5.96 8.94,2 12.5,2Z",
  speed: "M12,16A3,3 0 0,1 9,13C9,11.88 9.61,10.9 10.5,10.39L20.21,4.77L14.68,14.35C14.18,15.33 13.17,16 12,16M12,3C13.81,3 15.5,3.5 16.97,4.32L14.87,5.53C14,5.19 13,5 12,5A8,8 0 0,0 4,13C4,15.21 4.89,17.21 6.34,18.65H6.35C6.74,19.04 6.74,19.67 6.35,20.06C5.96,20.45 5.32,20.45 4.93,20.07V20.07C3.12,18.26 2,15.76 2,13A10,10 0 0,1 12,3M22,13C22,15.76 20.88,18.26 19.07,20.07V20.07C18.68,20.45 18.05,20.45 17.66,20.06C17.27,19.67 17.27,19.04 17.66,18.65V18.65C19.11,17.2 20,15.21 20,13C20,12 19.81,11 19.46,10.1L20.67,8C21.5,9.5 22,11.18 22,13Z",
  drop: "M12,20A6,6 0 0,1 6,14C6,10 12,3.25 12,3.25C12,3.25 18,10 18,14A6,6 0 0,1 12,20Z",
  shield: "M12,1L3,5V11C3,16.55 6.84,21.74 12,23C17.16,21.74 21,16.55 21,11V5L12,1M10,17L6,13L7.41,11.59L10,14.17L16.59,7.58L18,9L10,17Z",
  shieldAlert: "M12,1L3,5V11C3,16.55 6.84,21.74 12,23C17.16,21.74 21,16.55 21,11V5L12,1M11,7H13V13H11V7M11,15H13V17H11V15Z",
  eye: "M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17M12,4.5C7,4.5 2.73,7.61 1,12C2.73,16.39 7,19.5 12,19.5C17,19.5 21.27,16.39 23,12C21.27,7.61 17,4.5 12,4.5Z",
  link: "M3.9,12C3.9,10.29 5.29,8.9 7,8.9H11V7H7A5,5 0 0,0 2,12A5,5 0 0,0 7,17H11V15.1H7C5.29,15.1 3.9,13.71 3.9,12M8,13H16V11H8V13M17,7H13V8.9H17C18.71,8.9 20.1,10.29 20.1,12C20.1,13.71 18.71,15.1 17,15.1H13V17H17A5,5 0 0,0 22,12A5,5 0 0,0 17,7Z",
};

// A name written in a script the device has no font for draws as empty boxes.
// Each such character is tested once (a font without it gives the same width
// as a character no font has) and left out of what is drawn; the full name
// stays in the tooltip and everything that sends it. Latin, Greek and
// Cyrillic are drawn by every device; everything past them is tested.
const _glyphs = {};
let _ruler = null;
function drawable(ch) {
  if (ch.charCodeAt(0) < 0x530) return true;
  if (!(ch in _glyphs)) {
    try {
      _ruler = _ruler || document.createElement("canvas").getContext("2d");
      _ruler.font = "16px system-ui, sans-serif";
      const gap = _ruler.measureText("\u{10FFFE}").width;
      _glyphs[ch] = Math.abs(_ruler.measureText(ch).width - gap) > 0.01;
    } catch (_) { _glyphs[ch] = true; }
  }
  return _glyphs[ch];
}

// The drawable part of a text, or "" when none of it can be drawn here.
// Brackets left holding nothing once their characters are dropped ("Clicker
// ()") go with them.
function drawableText(text) {
  if (/^[\u0000-\u052f]*$/.test(text)) return text;
  return [...text].filter(drawable).join("")
    .replace(/[(（[［{【「『〔《〈]\s*[)）\]］}】」』〕》〉]/g, " ")
    .replace(/[\s_\-.·]{2,}/g, " ").replace(/^[\s_\-.·]+|[\s_\-.·]+$/g, "");
}

// The name a print file is shown by, everywhere the panel names one (the
// job, the printer's storage, the Files list): without its folder, its
// extension, a slice's time stamp or a download's " (1)", and with
// underscores as spaces so it wraps between words. The card in Home
// Assistant (lovelace/bruh-bambu-card.js) carries the same function: it
// loads on its own and imports nothing. `fallback` is said when no character
// of the name can be drawn on this device.
function printName(name, fallback = "This print") {
  const plates = repeatedPlates(String(name || ""));
  if (plates) return plates.join(" + ");
  const text = plateLast(repeatedRun(listedAgain(urlDecoded(String(name || "").split(/[\\/]/).pop()
    .replace(/\.(gcode\.3mf|gcode|3mf|stl|step|stp|obj|amf)$/i, ""))
    .replace(/-\d{8}-\d{6}$/, "").replace(/\s*\(\d+\)$/, "")
    .replace(/_+/g, " ").replace(/\s+/g, " ").trim())));
  return drawableText(text) || fallback;
}

// A job of several plates comes back from the printer named by all of them
// joined with "+" ("Box_Lid+Box_Base+Hinge+…"), which printName reads as a
// link's escapes and runs together. Where a job is named (the header, the
// card), a "+"-joined name too long for two lines is said as its first plate
// and how many more, and `full` is every plate, " + " between them, for a
// press. A short one ("M3+M4 spacer", "Lid+Base") stays as printName says it.
const JOB_SHORT = 40;
function jobName(file, fallback) {
  const full = printName(file, fallback);
  const raw = String(file || "").split(/[\\/]/).pop().replace(/\.(gcode\.3mf|gcode|3mf)$/i, "");
  const plates = repeatedPlates(raw) || raw.split(/\s*\+\s*/).map((part) => printName(part, "")).filter(Boolean);
  if (plates.length < 2 || full.length <= JOB_SHORT) return { short: full, full };
  return { short: `${plates[0]} +${plates.length - 1}\u00a0more`, full: plates.join(" + ") };
}

// A job named by the same part over and over ("Assembly+Assembly+Assembly",
// a slicer's object name per plate or copy) is said once with how many:
// "Assembly ×3". Only "+"-joined names holding a letter are counted, in the
// order they come, so "M3+M4 spacer" and "10+10" stay as they are. Null when
// nothing repeats.
function repeatedPlates(name) {
  const raw = String(name || "").split(/[\\/]/).pop().replace(/\.(gcode\.3mf|gcode|3mf|stl|step|stp|obj|amf)$/i, "");
  const parts = raw.split(/\s*\+\s*/);
  if (parts.length < 2) return null;
  const groups = [];
  for (const part of parts) {
    const said = printName(part, "");
    if (!said) continue;
    const seen = groups.find((g) => g.key === said.toLowerCase());
    if (seen) seen.n += 1; else groups.push({ key: said.toLowerCase(), said, n: 1 });
  }
  if (!groups.some((g) => g.n > 1 && /\p{L}/u.test(g.said))) return null;
  return groups.map((g) => (g.n > 1 ? `${g.said} \u00d7${g.n}` : g.said));
}

// A name that came through a link keeps the link's escapes
// ("19i+Reinforced+Blank", "Clip%20v2"): one with no space in it and a "+"
// or a %-escape is read as a link's, for display only. A name with spaces
// keeps its "+" ("M3+M4 spacer").
function urlDecoded(text) {
  if (/\s/.test(text) || !/\+|%[0-9a-f]{2}/i.test(text)) return text;
  try { return decodeURIComponent(text.replace(/\+/g, " ")); } catch (_) { return text.replace(/\+/g, " "); }
}

// A job sent from Bambu Studio can name its parts twice: once bare, as the
// plate's name, and again as a list with how many of each ("Lid Hinge Knob
// Lid, Hinge x2, Knob x2, Spring x4"), the bare names sometimes stopping
// short of the list's end. The bare run is dropped when its words are, in
// order, the first names of the list right after it, ending where a name
// ends; the list is kept as it is. Only a list holding a count ("x2", "×2")
// is read this way, so "Hinge pin 3 mm Hinge pin 5 mm" and names that do
// not repeat stay as they are.
function listedAgain(text) {
  const w = text.split(" ");
  const key = (word) => word.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  const count = (word) => /^[x×]\d+[,;]?$/i.test(word);
  const sep = (word) => /^[-–—·:|,;]+$/.test(word);
  for (let a = 0; a < w.length; a++) {
    for (let b = a + 1; b < w.length; b++) {
      const first = w.slice(a, b);
      if (first.some((word) => count(word) || /[,;.!?]$/.test(word))) break;
      const start = sep(w[b]) ? b + 1 : b;
      const rest = w.slice(start);
      if (count(w[start]) || !rest.some(count) || rest.some((word) => /[.!?]$/.test(word))) continue;
      let i = start;
      let ok = /\p{L}/u.test(first.map(key).join(""));
      for (const word of first) {
        while (i < w.length && count(w[i])) i++;
        if (!ok || i >= w.length || key(word) !== key(w[i])) { ok = false; break; }
        i++;
      }
      // The match ends where a name ends: a comma, a count or the end.
      if (ok && (i === w.length || count(w[i]) || /[,;]$/.test(w[i - 1]))) {
        return [...w.slice(0, a), ...w.slice(start)].join(" ");
      }
    }
  }
  return text;
}

// A run of words said twice in a row is said once. A plate named like the
// end of its project comes back from the printer with it twice ("Box A02 Lid
// Lid", "Box Lid - Lid"), and a job sent from Bambu Studio can carry its
// objects' names twice, once as the plate's name and once as the project's
// ("Plate 1 Hook Clip Hook, Clip x2"). Words are compared without case or
// punctuation; the repeat that says more (its commas) is kept, the first
// when they read alike, and the separator between the two goes with the one
// dropped ("Ring, Ring" is "Ring", never "Ring,"). A run of two words or more
// goes wherever it sits; a single word only at the end, and only a repeat
// holding a letter, so "Spacer 10 10" and "Very very small" stay. Words between the two ("Hinge
// pin 3 mm Hinge pin 5 mm") or a full stop in either leave both.
function repeatedRun(text) {
  const w = text.split(" ");
  const key = (word) => word.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  const sep = (word) => /^[-–—·:|,;]+$/.test(word);
  for (let k = Math.floor(w.length / 2); k >= 1; k--) {
    for (let a = 0; a + 2 * k <= w.length; a++) {
      const gap = sep(w[a + k]) ? 1 : 0;
      const b = a + k + gap;
      if (b + k > w.length || (k === 1 && b + k !== w.length)) continue;
      const first = w.slice(a, a + k);
      const second = w.slice(b, b + k);
      const said = first.map(key).join(" ");
      if (!/\p{L}/u.test(said) || said !== second.map(key).join(" ")) continue;
      // A sentence said again with more after it is prose, not a name.
      if ([...first, ...second].some((word) => /[.!?]$/.test(word))) continue;
      // The separator joining the two ("Ring, Ring") ends the first run.
      const head = [...first.slice(0, -1), first[k - 1].replace(/(\p{L}|\p{N})[-–—·:|,;]+$/u, "$1")];
      const kept = second.join(" ").length > head.join(" ").length
        ? [...w.slice(0, a), ...w.slice(b)] : [...w.slice(0, a), ...head, ...w.slice(b + k)];
      return repeatedRun(kept.join(" "));
    }
  }
  return text;
}

// A slicer's plate label in front of the name ("Plate 1 Hook, Clip") is the
// least telling part of it, so it goes last: "Hook, Clip · Plate 1". The
// label moves whole ("Plate 2 of 3 Lid" is "Lid · Plate 2 of 3"); a name
// that is only the label stays as it is.
function plateLast(text) {
  const m = /^plate\s*(\d+(?:\s+of\s+\d+)?)(?!\s+of\s+\d)[\s\-–—·:|,]+(.*\p{L}.*)$/iu.exec(text);
  return m ? `${m[2]} · Plate ${m[1]}` : text;
}

// A print running from a plate of a project, when its name cannot be shown.
const plateName = (p) => {
  const m = /plate_(\d+)\.gcode$/i.exec(p.gcode_file || "");
  return m ? `Plate ${m[1]}` : p.printing ? "This print" : "Last print";
};

function icon(name) {
  const span = el("span", { class: "ic", "aria-hidden": "true" });
  span.innerHTML = `<svg viewBox="0 0 24 24"><path d="${ICONS[name]}"/></svg>`;
  return span;
}

// Every temperature is the printer's own, in °C (the unit a target is typed
// in), and says so: a bare 22° can be read as either unit.
const celsius = (degrees) => (degrees == null ? "–" : `${Math.round(degrees)}°C`);

function clock(minutes) {
  if (minutes == null || minutes <= 0) return "";
  return new Date(Date.now() + minutes * 60000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

const STATE_WORDS = { idle: "Idle", prepare: "Preparing", running: "Printing", pause: "Paused",
  finish: "Finished", failed: "Failed", slicing: "Slicing", offline: "Offline", connecting: "Connecting" };

// A finished or failed print stays the printer's state until the next one
// starts; once the plate is seen clear (or somebody says so) it is ready.
function plateClear(p) {
  const w = p.failure_detection;
  return Boolean(w && w.plate && w.plate.state === "clear" && (p.state === "finish" || p.state === "failed"));
}

function stateWord(p) {
  if (!p.online) return "Offline";
  if (plateClear(p)) return "Ready";
  return STATE_WORDS[p.state] || p.state || "Connecting";
}

// The header's one line about the job: the file, then its progress, or,
// once it is over, the last print and when it ended. The state pill beside
// it is the one status: "finished" here beside a "Ready" pill read as two.
// A failed print is said here only once the pill has moved on to Ready.
// `short` and `full` differ only in the name (jobName).
function jobLine(p) {
  if (!p.online || !p.file || !(p.printing || p.state === "finish" || p.state === "failed")) return null;
  const name = jobName(p.file, plateName(p));
  const say = (n) => {
    if (p.printing) return p.progress != null ? `${n} · ${p.progress}%` : n;
    const when = [p.state === "failed" && plateClear(p) ? "failed" : null, p.ended_at ? ago(p.ended_at) : null]
      .filter(Boolean).join(" ").replace(/ /g, "\u00a0");
    return `Last print: ${n}${when ? ` · ${when}` : ""}`;
  };
  return { short: say(name.short), full: say(name.full) };
}

// The header's job line: across the card's whole width under the name and
// the pill, two lines at most. A line cut short, or a name jobName said
// short, becomes a press that shows it whole (a 44px summary); one that fits
// stays plain text. The cut is measured before the line is painted. Which
// printers show it whole outlives the four-second redraw.
const jobOpen = new Set();
function jobNode(p) {
  const line = jobLine(p);
  if (!line) return null;
  const key = `${p.id}\n${p.file}`;
  const whole = () => {
    const node = el("details", { class: "pjob long" },
      el("summary", {}, el("span", { class: "short" }, line.short), el("span", { class: "full" }, line.full)));
    node.open = jobOpen.has(key);
    node.addEventListener("toggle", () => { if (node.open) jobOpen.add(key); else jobOpen.delete(key); });
    return node;
  };
  if (line.short !== line.full || jobOpen.has(key)) return whole();
  const shown = el("span", { class: "short" }, line.short);
  const node = el("p", { class: "pjob" }, shown);
  requestAnimationFrame(() => {
    if (node.isConnected && shown.scrollHeight > shown.clientHeight + 1) node.replaceWith(whole());
  });
  return node;
}

function stateTone(p) {
  if (!p.online) return "bad";
  if (plateClear(p)) return "";
  if (p.state === "failed" || p.error_code) return "bad";
  if (p.state === "pause") return "warn";
  if (p.printing) return "live";
  if (p.state === "finish") return "done";
  return "";
}

// The camera: one <img> per printer that outlives every redraw (a redraw
// every four seconds would otherwise restart it). Each frame is fetched and
// decoded off screen, and only a frame that decoded is swapped in: setting
// the visible image's src blanked it while the next frame loaded, which
// flashed the feed every second or two, and a frame that failed showed a
// broken image.
const cams = {};

function cameraNode(p) {
  let cam = cams[p.id];
  if (!cam) {
    // Two pictures, one in front and one behind: a frame is loaded and
    // decoded into the one behind, then the two change places, so the one on
    // screen is never mid-load. Setting src on the visible picture, even to a
    // URL already decoded elsewhere, leaves it incomplete for a moment.
    const img = el("img", { class: "camimg", alt: `${p.name}'s camera`, decoding: "async" });
    const back = el("img", { class: "camback", alt: "", "aria-hidden": "true", decoding: "async" });
    const note = el("p", { class: "camnote" });
    const since = el("b", {});
    const advice = el("p", {});
    const retry = el("button", { type: "button", onclick: () => tryAgain(p.id) }, "Try again");
    const node = el("div", { class: "cam" }, img, back, note,
      el("div", { class: "camfail", role: "status" }, since, advice, retry));
    // `seenAt` is when the last picture came, whoever was looking.
    cam = cams[p.id] = { node, img, back, note, since, advice, retry, on: true, timer: null, loading: false,
      failures: 0, url: null, failed: false, starting: false, again: false, seenAt: lastPicture(p.camera), problem: "" };
  }
  cam.printer = p;
  return cam;
}

const lastPicture = (camera) => (camera && camera.frame_age_s != null ? Date.now() - camera.frame_age_s * 1000 : null);

// When the last picture came: the time, with the day once it is not today's.
function sinceWhen(ms) {
  const at = new Date(ms);
  const time = { hour: "2-digit", minute: "2-digit" };
  return at.toDateString() === new Date().toDateString() ? at.toLocaleTimeString([], time)
    : at.toLocaleString([], { day: "numeric", month: "short", ...time });
}

// What the box shows: the picture, or, once it stops coming, since when, what
// to check and another try. The controls that need a picture go with it.
function paintCamera(cam) {
  const p = cam.printer;
  const seen = cam.node.classList.contains("has-frame");
  // Before this page has asked, the panel may already know there is none.
  const known = !seen && p.camera && p.camera.no_picture;
  const failed = Boolean(p.online && cam.on && (cam.failed || known));
  cam.node.classList.toggle("failed", failed);
  cam.since.textContent = cam.seenAt ? `No picture since ${sinceWhen(cam.seenAt)}` : "No picture yet";
  cam.advice.textContent = cam.problem || (p.camera && p.camera.advice) || "";
  cam.retry.disabled = cam.again;
  cam.retry.textContent = cam.again ? "Trying…" : "Try again";
  cam.note.textContent = !p.online ? "The printer is offline." : cam.on ? "Starting the camera…" : "Camera paused.";
  cam.note.hidden = failed || (p.online && cam.on && seen && !cam.starting);
  const wrap = cam.node.closest(".camwrap");
  if (!wrap) return;
  // The box takes the stream's own shape, so the picture is neither
  // stretched, cropped nor letterboxed (cameras differ: 16:9, 4:3).
  if (cam.ratio) wrap.style.setProperty("--ratio", cam.ratio);
  wrap.classList.toggle("failed", failed);
  wrap.classList.toggle("nopicture", failed || !seen || !p.online);
}

function tryAgain(id) {
  const cam = cams[id];
  cam.again = true;
  cam.failures = 0;
  paintCamera(cam);
  scheduleFrame(id, 0);
}

function scheduleFrame(id, delay) {
  const cam = cams[id];
  if (!cam) return;
  clearTimeout(cam.timer);
  cam.timer = setTimeout(() => nextFrame(id), delay);
}

async function nextFrame(id) {
  const cam = cams[id];
  if (!cam || cam.loading) return;
  const watching = state.view === "printers" && cam.on && document.visibilityState === "visible"
    && cam.node.isConnected && cam.printer && cam.printer.online;
  if (!watching) { scheduleFrame(id, 2000); return; }
  cam.loading = true;
  const again = cam.again;
  let url = null;
  let camera = null;
  try {
    const r = await fetch(`api/printer/camera?printer=${encodeURIComponent(id)}&t=${Date.now()}${again ? "&again=1" : ""}`,
      { cache: "no-store" });
    const type = r.headers.get("content-type") || "";
    if (!r.ok || !type.startsWith("image/")) {
      const body = type.includes("json") ? await r.json().catch(() => ({})) : {};
      camera = body.camera;
      throw new Error(body.error || "The camera is not answering.");
    }
    url = URL.createObjectURL(await r.blob());
    const next = cam.back;
    next.src = url;
    await next.decode();
    const old = cam.url;
    const front = cam.img;
    next.className = "camimg";
    next.alt = front.alt;
    next.removeAttribute("aria-hidden");
    front.className = "camback";
    front.alt = "";
    front.setAttribute("aria-hidden", "true");
    cam.img = next;
    cam.back = front;
    cam.url = url;
    url = null;
    if (old) setTimeout(() => URL.revokeObjectURL(old), 1000);
    cam.failures = 0;
    cam.failed = cam.starting = cam.again = cam.loading = false;
    cam.seenAt = Date.now();
    if (next.naturalWidth && next.naturalHeight) cam.ratio = `${next.naturalWidth} / ${next.naturalHeight}`;
    cam.node.classList.add("has-frame");
    paintCamera(cam);
    scheduleFrame(id, 600);
  } catch (err) {
    if (url) URL.revokeObjectURL(url);
    cam.loading = false;
    cam.failures += 1;
    // Nothing is wrong yet that the panel can name: a stream can take most of
    // a minute to start. And one slow frame over a moving picture is not worth
    // a word.
    cam.starting = Boolean(camera && !camera.advice);
    cam.failed = cam.failed || (!cam.starting && (!cam.node.classList.contains("has-frame") || cam.failures > 1));
    cam.seenAt = lastPicture(camera) || cam.seenAt;
    cam.problem = camera ? camera.advice : err instanceof TypeError ? "BRUH Bambu Studio is not answering." : err.message;
    // Try again pressed while this one was on its way: that one is still owed.
    const owed = cam.again && !again;
    if (!owed) cam.again = false;
    paintCamera(cam);
    scheduleFrame(id, owed ? 0 : Math.min(30000, 3000 * cam.failures));
  }
}

function cameraBlock(p) {
  const cam = cameraNode(p);
  if (p.online && !cam.loading && !cam.timer) scheduleFrame(p.id, 50);
  // The state is the header's and the stage the job's to say, not the
  // picture's: only detection's badge and the controls are drawn over it.
  const overlay = el("div", { class: "camover" },
    watchBadge(p),
    el("span", { class: "grow" }),
    el("button", { type: "button", class: "iconbtn", title: p.chamber_light ? "Light off" : "Light on",
      "aria-label": p.chamber_light ? "Turn the chamber light off" : "Turn the chamber light on",
      "aria-pressed": String(Boolean(p.chamber_light)),
      onclick: () => command(p, "light", { value: !p.chamber_light }) }, icon("light")),
    el("button", { type: "button", class: "iconbtn ofpicture", title: cam.on ? "Pause the camera" : "Show the camera",
      "aria-label": cam.on ? "Pause the camera" : "Show the camera",
      onclick: () => { cam.on = !cam.on; if (cam.on) scheduleFrame(p.id, 0); renderPrinters(true); } },
    icon(cam.on ? "pause" : "play")),
    el("button", { type: "button", class: "iconbtn ofpicture", title: "Full screen", "aria-label": "Show the camera full screen",
      onclick: () => fullScreen(cam.node) }, icon("full")));
  // Progress is the job's ring: nothing but controls is drawn over the
  // picture (a progress line along its bottom read as a green bar in it).
  const wrap = el("div", { class: "camwrap" }, cam.node, overlay);
  paintCamera(cam);
  return wrap;
}

// Full screen on the element, or, where the ingress frame refuses the
// Fullscreen API, the element filling the window until Escape or its own
// Leave button.
function fullScreen(node, onChange) {
  const leave = () => {
    node.classList.remove("filled");
    document.body.classList.remove("has-filled");
    document.removeEventListener("keydown", onKey);
    if (onChange) onChange(false);
  };
  // Escape leaves either way: a browser that hands the key to the page
  // (a kiosk, a test) would otherwise keep the view full screen.
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    if (document.fullscreenElement === node) document.exitFullscreen().catch(() => {});
    else leave();
  };
  if (document.fullscreenElement === node || node.classList.contains("filled")) {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else leave();
    return;
  }
  const fill = () => {
    node.classList.add("filled");
    document.body.classList.add("has-filled");
    document.addEventListener("keydown", onKey);
    if (onChange) onChange(true);
  };
  if (node.requestFullscreen && document.fullscreenEnabled !== false) {
    node.requestFullscreen().then(() => {
      document.addEventListener("keydown", onKey);
      if (onChange) onChange(true);
      const off = () => {
        if (document.fullscreenElement === node) return;
        document.removeEventListener("fullscreenchange", off);
        document.removeEventListener("keydown", onKey);
        if (onChange) onChange(false);
      };
      document.addEventListener("fullscreenchange", off);
    }, fill);
  } else {
    fill();
  }
}

function ring(pct, done = false) {
  const value = Math.max(0, Math.min(100, pct || 0));
  if (done) return el("div", { class: "ring done", style: "--p:100", role: "img", "aria-label": "Finished" }, el("span", {}, "✓"));
  // The figure itself is the header's (jobLine): the ring only draws it.
  return el("div", { class: "ring", style: `--p:${value}`, role: "img", "aria-label": `${value}% done` }, el("span", {}));
}

// The job: what is printing (or what just finished, until the plate is
// cleared), its progress and its two buttons. Nothing once the plate is
// clear: a finished print that is no longer on the plate is not news.
function jobBlock(p) {
  if (!(p.printing || p.state === "finish" || p.state === "failed") || !p.file) return null;
  if (!p.printing && plateClear(p)) return null;
  const facts = [];
  if (p.printing && p.remaining_min != null) {
    facts.push(el("b", {}, duration(p.remaining_min)), " left");
    const at = clock(p.remaining_min);
    if (at) facts.push(` · done ${at}`);
  }
  if (p.layer != null && p.total_layers) facts.push(`${facts.length ? " · " : ""}layer ${p.layer}/${p.total_layers}`);
  const finished = p.state === "finish";
  // Its own step, never the header's word again (the card leaves it out too).
  let stage = p.stage === stateWord(p) ? null : p.stage;
  // One instruction, and the same plate the Failure detection block reads
  // (`failure_detection.plate`): this is drawn only while it is not clear, so
  // it never says the plate will clear itself beside a look that saw the
  // part still on it.
  if (finished) stage = `Take the part off, then ${matchMedia("(pointer: coarse)").matches ? "tap" : "click"} Plate is clear.`;
  else if (!p.printing) stage = "The print failed.";
  const buttons = el("div", { class: "jobbtns" });
  if (p.state === "pause") {
    buttons.append(el("button", { class: "primary", onclick: () => command(p, "resume") }, icon("play"), "Resume"));
  } else if (p.printing) {
    buttons.append(el("button", { class: "iconbtn", title: "Pause", "aria-label": "Pause the print",
      onclick: () => command(p, "pause") }, icon("pause")));
  }
  if (p.printing) {
    const armed = state.armed === p.id;
    buttons.append(el("button", { class: armed ? "danger solid" : "iconbtn danger",
      title: "Stop the print", "aria-label": armed ? "Press again to stop" : "Stop the print", onclick: () => {
        if (state.armed === p.id) { state.armed = null; command(p, "stop"); return; }
        state.armed = p.id;
        renderPrinters(true);
        setTimeout(() => { if (state.armed === p.id) { state.armed = null; renderPrinters(true); } }, 4000);
      } }, icon("stop"), armed ? "Stop?" : null));
  } else {
    buttons.append(el("button", { type: "button", class: finished ? "primary" : "", title: "The part is off the plate",
      onclick: () => watchAct(p, "plate_clear") }, "Plate is clear"));
  }
  return el("div", { class: `job${p.printing ? "" : " over"}` },
    ring(p.progress, finished && !p.printing),
    // The print's name and progress are the header's line (jobLine).
    el("div", { class: "jobtext" },
      stage ? el("p", { class: "hint" }, stage) : null,
      facts.length ? el("div", { class: "facts" }, facts) : null),
    p.job_picture ? el("img", { class: "jobpic", src: p.job_picture, alt: "", loading: "lazy" }) : null,
    buttons);
}

// A print asked for from outside the app that waits for a clear plate (the
// server's own sentence), with its two answers. Drawn in the finished job's
// place: pressing "Plate is clear" there as well would be a second answer.
function waitBlock(p) {
  const w = p.waiting_print;
  const answer = (action) => () => watchAct(p, action, { alert: w.id });
  return el("section", { class: "walert waitprint", "aria-label": "A print is waiting" },
    el("p", { class: "wsummary" }, w.sentence),
    el("div", { class: "row wrap" },
      el("button", { type: "button", class: "primary", onclick: answer("start_waiting") }, "Plate is clear, start it"),
      el("button", { type: "button", onclick: answer("drop_waiting") }, "Don't print it")));
}

// A reading says what it is at every width: a bare "22°C" under an icon
// left a phone guessing which of three it was.
function tile(iconName, label, value, sub) {
  return el("div", { class: "tile" }, el("span", { class: "ticon" }, icon(iconName)),
    el("div", {}, el("span", { class: "tlabel" }, label), el("b", {}, value),
      sub ? el("span", { class: "tsub" }, sub) : null));
}

function readings(p) {
  const fans = p.fans || {};
  const fanText = fans.part != null ? `${fans.part}%` : "–";
  return el("div", { class: "tiles" },
    tile("nozzle", "Nozzle", celsius(p.nozzle_c), p.nozzle_target_c ? `→ ${celsius(p.nozzle_target_c)}` : "heater off"),
    tile("bed", "Bed", celsius(p.bed_c), p.bed_target_c ? `→ ${celsius(p.bed_target_c)}` : "heater off"),
    p.chamber_c != null ? tile("chamber", "Chamber", celsius(p.chamber_c)) : null,
    tile("fan", "Part fan", fanText, fans.aux != null ? `aux ${fans.aux}%` : null));
}

function spool(t, active, p) {
  const level = t.remaining != null ? t.remaining : 100;
  const colour = t.colour || "#c9d2da";
  // The filament's own name, else a colour word from its hex (design.js).
  const words = trayWords(t) || "Empty";
  // On the tile, material and colour are a line each: a "·" between them
  // wrapped in a narrow tile and dangled at a line's end.
  const [mat, hue] = trayParts(t);
  return el("button", { type: "button", class: `spool${active ? " active" : ""}`,
    title: `${words}${t.remaining != null ? ` · ${t.remaining}% left` : ""}. Press to read the tray's tag again.`,
    onclick: () => (t.slot === "external" ? command(p, "refresh") : command(p, "ams_refresh", { value: t.slot })) },
  el("span", { class: "reel", style: `--c:${colour};--l:${level}` }, el("i", {})),
  el("b", {}, t.slot === "external" ? "Ext" : `${(t.slot % 4) + 1}`),
  el("span", { class: "mat" }, mat || "Empty"),
  hue ? el("span", { class: "hue" }, hue) : null,
  t.remaining != null ? el("span", { class: "tsub" }, `${t.remaining}%`) : null,
  active ? el("span", { class: "feeding" }, "in use") : null);
}

// Each look's button is a whole finger wide (40px), so neighbours are spaced
// 40px apart. Only when there are more looks than the track holds do they
// close up, each button narrowed to the spacing so none lies over its
// neighbour, and a tap on the track then picks the nearest.
const TICK_SIZE = 40;

function spaceTicks(track) {
  const width = track.clientWidth;
  const ticks = [...track.querySelectorAll(".wtick")];
  if (!width || !ticks.length) return;
  const gap = ticks.length > 1 ? Math.min(TICK_SIZE, width / (ticks.length - 1)) : TICK_SIZE;
  const x = ticks.map((t) => parseFloat(t.dataset.at) / 100 * width);
  for (let i = 1; i < x.length; i += 1) x[i] = Math.max(x[i], x[i - 1] + gap);
  const over = x[x.length - 1] - width;
  if (over > 0) {
    x[x.length - 1] = width;
    for (let i = x.length - 2; i >= 0; i -= 1) x[i] = Math.min(x[i], x[i + 1] - gap);
  }
  const size = Math.min(TICK_SIZE, gap);
  ticks.forEach((t, i) => {
    t.style.left = `${x[i]}px`;
    t.style.width = `${size}px`;
    t.style.marginLeft = `${-size / 2}px`;
  });
}

// A tray as people count them (protocol.tray_name, and the card). An
// AMS HT holds one spool and its units count from 128; nothing here prints
// from one (the server refuses it), so a choice of it is disabled.
const AMS_HT_SLOT = 512;
const trayName = (slot) => (slot >= AMS_HT_SLOT ? `AMS HT ${Math.floor(slot / 4) - 127}` : `AMS ${slot + 1}`);

function amsBlock(p) {
  const trays = p.ams || [];
  if (!trays.length && !p.external_spool) return null;
  const units = new Map();
  for (const t of trays) {
    const u = Math.floor(t.slot / 4);
    if (!units.has(u)) units.set(u, []);
    units.get(u).push(t);
  }
  const box = el("div", { class: "amsbox" });
  for (const [u, list] of units) {
    const info = (p.ams_units || []).find((x) => x.id === u) || {};
    const humid = info.humidity != null ? el("span", { class: `humid h${info.humidity}`,
      title: "AMS humidity: 1 is dry, 5 is wet" }, icon("drop"), `${info.humidity}/5`) : null;
    box.append(el("div", { class: "amsunit" },
      el("div", { class: "amshead" }, el("b", {}, u >= 128 ? trayName(u * 4) : units.size > 1 ? `AMS ${u + 1}` : "AMS"), humid,
        info.temp_c != null ? el("span", { class: "hint" }, celsius(info.temp_c)) : null),
      el("div", { class: "spools" }, list.map((t) => spool(t, p.active_tray === t.slot, p)))));
  }
  if (p.external_spool) {
    box.append(el("div", { class: "amsunit ext" }, el("div", { class: "amshead" }, el("b", {}, "Spool holder")),
      el("div", { class: "spools" }, spool(p.external_spool, p.active_tray === "external", p))));
  }
  return box;
}

function hmsBlock(p) {
  if (!(p.hms && p.hms.length) && !p.error_code) return null;
  const notes = p.hms_notes || {};
  const items = (p.hms || []).map((code) => el("li", {},
    el("a", { href: `https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/${code}`, target: "_blank",
      rel: "noopener" }, code),
    notes[code] ? el("p", { class: "hint" }, notes[code]) : null));
  return el("div", { class: "alert" },
    el("b", {}, p.error_code ? `Print error ${p.error_code}` : "The printer has messages"),
    items.length ? el("ul", { class: "plain" }, items) : null,
    el("p", { class: "hint" }, "Each code opens Bambu Lab's page on what it means and what to do."));
}

// Speed, while it prints: a select, not four buttons across the card.
function controlsBlock(p) {
  if (!p.printing) return null;
  const sel = el("select", { "aria-label": "Print speed", onchange: (e) => command(p, "speed", { value: e.target.value }) },
    ["silent", "standard", "sport", "ludicrous"].map((v) => el("option", { value: v, selected: v === p.speed },
      v[0].toUpperCase() + v.slice(1))));
  return el("div", { class: "controls" }, el("label", { class: "speed" }, icon("speed"), sel));
}

const storageNodes = {};

function storageBlock(p) {
  let node = storageNodes[p.id];
  if (!node) {
    node = storageNodes[p.id] = el("div", { class: "storage" });
    node.append(el("p", { class: "hint" }, "Open to read what is on the printer."));
  }
  const box = el("details", { class: "more", "data-k": "storage" },
    el("summary", {}, "On the printer"), node);
  box.addEventListener("toggle", () => { if (box.open && !node.dataset.loaded) loadStorage(p); });
  return box;
}

// A size to one decimal; a small file says "<0.1 MB", not "0.0 MB".
function megabytes(bytes) {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  return bytes > 0 && bytes < 1e5 ? "<0.1 MB" : `${(bytes / 1e6).toFixed(1)} MB`;
}

function fileWhen(f) {
  if (!f.mtime) return f.date || "";
  const d = new Date(f.mtime * 1000);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleString([], { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }),
    hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
}

// What is on the printer: a list, newest first (the server sorts it), the
// first few shown and the rest a press away.
const STORAGE_SHOWN = 8;

async function loadStorage(p, all = false) {
  const node = storageNodes[p.id];
  node.dataset.loaded = "1";
  if (!node.childElementCount || node.querySelector(".warn")) {
    node.replaceChildren(el("p", { class: "hint" }, "Reading the printer's storage…"));
  }
  try {
    const r = await api(`api/printer/storage?printer=${encodeURIComponent(p.id)}`);
    const jobs = r.files.filter((f) => f.printable);
    const shown = all ? jobs : jobs.slice(0, STORAGE_SHOWN);
    const list = el("ul", { class: "plist" }, shown.map((f) => {
      const menu = el("details", { class: "pmenu" }, el("summary", { "aria-label": `More for ${f.name}` }, "⋯"),
        el("div", { class: "pmenupop" }, el("button", { type: "button", class: "danger", onclick: async () => {
          if (!confirm(`Delete ${f.name} from ${p.name}?`)) return;
          try {
            await api(`api/printer/storage?printer=${encodeURIComponent(p.id)}&name=${encodeURIComponent(f.name)}`,
              { method: "DELETE" });
            loadStorage(p, all);
          } catch (e) { toast(e.message, true); }
        } }, icon("close"), "Delete from the printer")));
      return el("li", {},
        el("div", { class: "grow" },
          el("b", { title: f.name }, printName(f.name, "Print file")),
          el("span", { class: "hint" }, [fileWhen(f), f.size ? megabytes(f.size) : null].filter(Boolean).join(" · "))),
        el("button", { type: "button", disabled: p.printing, title: p.printing ? "It is printing" : "Print it again",
          onclick: () => printStored(p, f) }, "Print"),
        menu);
    }));
    node.replaceChildren(...[
      el("div", { class: "plisthead" }, el("span", { class: "hint" },
        jobs.length ? `${jobs.length} print job${jobs.length === 1 ? "" : "s"}, newest first` : "No print jobs on the printer's storage."),
      el("button", { type: "button", class: "iconbtn quiet", title: "Read again", "aria-label": "Read the printer's storage again",
        onclick: () => loadStorage(p, all) }, icon("refresh"))),
      jobs.length ? list : null,
      jobs.length > shown.length ? el("button", { type: "button", class: "quiet",
        onclick: () => loadStorage(p, true) }, `Show all ${jobs.length}`) : null].filter(Boolean));
  } catch (e) {
    node.dataset.loaded = "";
    node.replaceChildren(el("p", { class: "warn" }, e.message),
      el("button", { type: "button", onclick: () => loadStorage(p, all) }, "Try again"));
  }
}

// The quiet plate drawn for a file with no picture (the Files tab).
const PLATE_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17l9 4 9-4-9-4-9 4zm9-14L3 7l9 4 9-4-9-4zm-9 9l9 4 9-4-2.2-1L12 13.9 5.2 11 3 12z"/></svg>';

async function printStored(p, f) {
  const dlg = $("#printDialog");
  openPrintDialog({ title: `Print ${f.name}`, printers: [p], stored: f, sliced: true });
  dlg.dataset.stored = f.name;
  dlg.dataset.size = f.size || 0;
}

function manualBlock(p) {
  const box = el("details", { class: "more", "data-k": "manual" }, el("summary", {}, "Temperatures and G-code"));
  const tform = el("form", { class: "row wrap", onsubmit: (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    command(p, "temperature", { target: f.get("target"), value: Number(f.get("value")) });
  } }, el("select", { name: "target", class: "sel" }, el("option", { value: "nozzle" }, "Nozzle"), el("option", { value: "bed" }, "Bed")),
  el("input", { name: "value", type: "number", min: 0, max: 300, placeholder: "°C", required: true }),
  el("button", { type: "submit" }, "Set"),
  el("button", { type: "button", onclick: () => command(p, "home") }, "Home axes"));
  const gform = el("form", { class: "row wrap", onsubmit: (e) => {
    e.preventDefault();
    command(p, "gcode", { value: new FormData(e.target).get("gcode") });
  } }, el("input", { name: "gcode", placeholder: "M106 P1 S255", required: true, class: "grow" }),
  el("button", { type: "submit" }, "Send G-code"));
  box.append(tform, gform, el("p", { class: "hint" }, "Refused while it prints, so nothing here can change a print in progress."));
  return box;
}

// ------------------------------------------------- failure detection ---
// Print failure detection's section of the printer card: whether it is on,
// what it is doing, the open alert with the frame brAIn judged beside the
// picture of what the print should be, the plan of looks over the print's
// layers, and the history. Everything it shows comes from the server's
// summary (`failure_detection`); the history is fetched when opened.
const WATCH_STATUS = {
  off: ["Off", ""], idle: ["", ""], watching: ["Watching", "live"], looking: ["Looking", "live"],
  basic: ["Watching (basic)", "live"], unsure: ["Could not check", ""], warning: ["Warning", "warn"], failure: ["Failure", "bad"],
  covered: ["Camera covered", "warn"], dark: ["Too dark", "warn"], frozen: ["Camera frozen", "warn"],
  no_camera: ["No camera", "warn"],
};
const PROBLEM_WORDS = { none: "Nothing wrong", spaghetti: "Spaghetti", detached: "Part came loose",
  not_sticking: "First layer not sticking", blob: "Blob on the nozzle", no_extrusion: "Nothing extruding",
  layer_shift: "Layer shift", warping: "Warping", knocked_over: "Part knocked over", stringing: "Stringing",
  other: "Problem" };
const DECISION_TONE = { ok: "live", unsure: "", watch: "warn", warning: "warn", failure: "bad", ignored: "", blind: "" };
const DECISION_WORDS = { ok: "Looks fine", unsure: "Could not check", watch: "Unsure — looking again soon", warning: "Warning",
  failure: "Failure", ignored: "Ignored", blind: "Could not see" };
const KIND_WORDS = { first_layer: "First layer", early: "Early adhesion", narrowing: "Narrows",
  bridge: "Bridges", overhang: "Overhangs", support: "Supports", colour: "Colour change", tall: "Tall and thin",
  taller: "Taller", last: "Last layers", fill: "Routine", spread: "Routine", retry: "Looking again" };
// What a look was, from its stored fields: a look whose verdict was
// "cannot_see" was blind whatever decision it was filed under.
const lookDecision = (c) => (c.verdict === "cannot_see" ? "blind" : c.decision);
const watchHist = {};
const watchTargets = { list: null };

// The same words as the card's endedAgo, so the two never tell a print's end
// differently. design.js uses this one too.
function ago(ts) {
  if (!ts) return "";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min ago`;
  const days = Math.floor(s / 86400);
  return `${days} day${days > 1 ? "s" : ""} ago`;
}

function watchBadge(p) {
  const w = p.failure_detection;
  if (!w || !w.enabled) return null;
  const blind = cannotSee(w);
  if (!blind && !["warning", "failure", "covered", "dark", "looking"].includes(w.status)) return null;
  const [word, tone] = blind ? CANNOT_SEE : WATCH_STATUS[w.status];
  return el("span", { class: `pill ${tone} wbadge`, title: w.sentence },
    icon(blind || w.status === "warning" || w.status === "failure" ? "shieldAlert" : "shield"), word);
}

// The planned looks that are done, and how many of them could not see
// (each look's own decision, `blind`).
function blindCounts(w) {
  const done = ((w.plan && w.plan.checkpoints) || []).filter((c) => c.state === "done");
  return { done: done.length, blind: done.filter((c) => c.decision === "blind").length };
}

const mostlyBlind = (w) => {
  const counts = blindCounts(w);
  return counts.done > 0 && counts.blind * 2 > counts.done;
};

// While most looks could not see, a print the detection says it is watching
// is not being watched: the green Watching (or Looking) carries the warning.
const CANNOT_SEE = ["Can't see the plate", "warn"];
const cannotSee = (w) => ["watching", "looking", "basic"].includes(w.status) && mostlyBlind(w);
// The newest look could not see, and nothing louder (an alert, a covered or
// dark camera) has taken the header: it says so, never a green state.
const CANNOT_SEE_ONCE = ["Couldn't see", ""];
const lastBlind = (w) => Boolean(w.last && lookDecision(w.last) === "blind"
  && ["idle", "watching", "looking", "basic"].includes(w.status));

// Once no print runs, the header's sentence is about the last print's blind
// look: what happened and what to check (the watcher's blind_advice).
function blindAfter(p, w) {
  const what = mostlyBlind(w) ? "Most looks at the last print couldn't see the plate"
    : "The camera couldn't see the plate at the last look";
  if (p.chamber_light === false) return `${what}: the light was off.`;
  return `${what}. ${(w.blind && w.blind.advice) || "Nothing is needed."}`;
}

async function watchAct(p, action, extra = {}) {
  const key = `${p.id}:watch:${action}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  try {
    const r = await api("api/watch/action", { json: { printer: p.id, action, ...extra } });
    toast(r.note || "Done.");
    delete watchHist[p.id];
    refresh();
  } catch (e) { toast(e.message, true); } finally { state.busy.delete(key); }
}

async function watchSet(p, changes) {
  // A focused control keeps the card from redrawing (renderPrinters), and
  // the card has to show the setting that was just changed.
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  try {
    await api("api/watch/settings", { json: { printer: p ? p.id : undefined, ...changes } });
    refresh();
  } catch (e) { toast(e.message, true); }
}

// Where it looks: the layers as a track, the printed part filled, "Now" at
// the layer it is on, a dot per planned look in its state, and a key. A dot
// says what it is for when pressed (a phone shows no title).
function watchTimeline(p, w) {
  const points = (w.plan && w.plan.checkpoints) || [];
  // An estimated plan is built from the layer count the printer reported when
  // the print started, which can be a first guess: the printer's own count wins.
  const planned = (w.plan && w.plan.total_layers) || 0;
  const total = (w.plan && w.plan.source === "estimate" && p.printing && p.total_layers) || planned || p.total_layers;
  if (!points.length || !total) return null;
  const at = (layer) => Math.max(0, Math.min(100, (layer / total) * 100));
  const reason = el("p", { class: "wreason hint" });
  const say = (c) => {
    reason.replaceChildren(el("b", {}, `Layer ${c.layer} · ${KIND_WORDS[c.kind] || c.kind}: `), c.reason,
      c.state === "done" ? ` — ${DECISION_WORDS[c.decision] || c.decision}.`
        : c.state === "missed" || c.state === "skipped" ? " — not looked at." : "");
  };
  const line = el("div", { class: "wline" });
  if (p.printing && p.layer) line.append(el("i", { class: "wfill", style: `width:${at(p.layer)}%` }));
  const track = el("div", { class: "wtrack", role: "group",
    "aria-label": `${points.length} planned looks over ${total} layers` }, line);
  for (const c of points) {
    // A look that could not see, or could not tell, is its own state: "" in
    // the tone table once fell through to the green "fine" dot.
    const tone = c.state === "done" ? (["blind", "unsure"].includes(c.decision) ? "blind" : DECISION_TONE[c.decision] || "live") : c.state;
    const tick = el("button", { type: "button", class: `wtick ${tone}`, style: `left:${at(c.layer)}%`, "data-at": String(at(c.layer)),
      "aria-label": `Layer ${c.layer}: ${KIND_WORDS[c.kind] || c.kind}`,
      onclick: () => { track.querySelectorAll(".wtick.on").forEach((t) => t.classList.remove("on")); tick.classList.add("on"); say(c); } });
    track.append(tick);
  }
  // Dots a few layers apart are too close for a finger: the whole track is
  // the control, and a tap on it picks the nearest dot (the dots stay
  // buttons for the keyboard).
  track.addEventListener("click", (e) => {
    if (e.target.closest(".wtick")) return;
    const x = e.clientX - track.getBoundingClientRect().left;
    let best = null;
    let bestD = Infinity;
    for (const t of track.querySelectorAll(".wtick")) {
      const d = Math.abs(t.offsetLeft + t.offsetWidth / 2 - x);
      if (d < bestD) { best = t; bestD = d; }
    }
    if (best) best.click();
  });
  // Looks a few layers apart would sit on top of each other (and their
  // buttons would overlap): once the track has a width, space the dots at
  // least a dot apart and cut each button off where its neighbour starts.
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(() => spaceTicks(track)).observe(track);
  }
  if (p.printing && p.layer) {
    const pos = at(p.layer);
    track.append(el("span", { class: `wnow${pos > 80 ? " right" : ""}`, style: `left:${pos}%` },
      el("span", {}, `Now · ${p.layer}`)));
  }
  const done = points.filter((c) => c.state === "done").length;
  const blinds = points.filter((c) => c.state === "done" && c.decision === "blind").length;
  // The server's answer: what a plan had left of a print that is over is not next.
  const next = w.next && points.find((c) => c.state === "planned" && c.layer === w.next.layer);
  // While detection is watching, its status line above already says the
  // next look and why (the watcher's sentence): this line waits for a dot
  // to be pressed rather than say it a second time.
  const said = ["watching", "looking"].includes(w.status);
  // While the camera cannot be used, no look is coming: the status line
  // says nothing is being checked and why, and a "Next" would promise one.
  const blocked = ["covered", "dark", "frozen", "no_camera"].includes(w.status);
  if (next && !said && !blocked) { say(next); reason.prepend("Next: "); }
  else if (blocked) reason.textContent = "";
  // A plan whose looks mostly could not see was not done in any sense a
  // person means: the notice up front says so, and this line says nothing.
  else if (!points.some((c) => c.state === "planned")) reason.textContent = done && blinds * 2 <= done ? "Every planned look is done." : "";
  // Looks are counted as brAIn runs: the planned ones, and the extra looks a
  // sudden change, the printer's own camera or a doubt asked for.
  const used = (w.looks && w.looks.used) || 0;
  const extra = Math.max(0, used - done);
  const counts = `${done} of ${points.length} planned looks done`
    + (blinds ? ` · ${blinds} could not see` : "")
    + (extra ? ` · ${extra} extra (a doubt or a sudden change)` : "");
  return el("div", { class: "wplan" },
    el("div", { class: "wplanhead" }, el("b", {}, "Where it looks"), el("span", { class: "hint" }, counts)),
    track,
    el("div", { class: "wends" }, el("span", {}, "Layer 1"), el("span", {}, `Layer ${total}`)),
    el("ul", { class: "wkey", "aria-label": "Key" },
      el("li", {}, el("i", {}), "Planned"), el("li", {}, el("i", { class: "k-live" }), "Looked: fine"),
      el("li", {}, el("i", { class: "k-warn" }), "Doubt"), el("li", {}, el("i", { class: "k-bad" }), "Failure"),
      el("li", {}, el("i", { class: "k-blind" }), "Could not see or check"),
      el("li", {}, el("i", { class: "k-missed" }), "Missed")),
    reason,
    w.plan.source === "gcode" ? null : el("p", { class: "hint" }, `The print's file could not be read, so looks are spread evenly over all ${total} layers.`));
}

// When it looks, and what it does about a moving bed: said by the ⓘ. One
// per printer that outlives the card's redraws (every four seconds), so it
// stays open, and where it was scrolled, until its ✕ or the ⓘ closes it.
const infoNodes = {};

function watchInfo(p) {
  if (infoNodes[p.id]) return infoNodes[p.id];
  const box = el("details", { class: "info" });
  box.append(el("summary", { "aria-label": "How print failure detection works", title: "How it works" }, "i"),
    el("div", { class: "infopop", role: "dialog", "aria-label": "How print failure detection works" },
      el("div", { class: "infohead" }, el("b", {}, "How failure detection works"),
        el("button", { type: "button", class: "iconbtn quiet", "aria-label": "Close", onclick: () => { box.open = false; } }, icon("close"))),
      el("p", {}, el("b", {}, "When brAIn looks. "), "Each look is a brAIn run, so it looks only where prints fail. Before a print starts it reads the print's G-code and plans looks at:"),
      el("ul", {}, el("li", {}, "the first layer, and again a few mm up"), el("li", {}, "a sharp narrowing, bridges, overhangs and supports"),
        el("li", {}, "a colour change, a part getting tall and thin, the last layers"), el("li", {}, "one look in any long quiet stretch")),
      el("p", {}, "It also looks at once when the camera picture changes suddenly or the printer's own camera raises an alert, about 3 minutes after anything doubtful, when you press Check now, and once when the print finishes. Sensitivity sets how many looks a print gets (Settings)."),
      el("p", {}, el("b", {}, "Between looks "), "it checks a small grey copy of the picture every 10 seconds, free: a covered lens, a dark chamber or a frozen feed stand looks down, and it says so."),
      el("p", {}, el("b", {}, "A moving bed. "), "The bed and toolhead move while it prints (an A1's bed slides front to back). So a look takes a burst of four frames about a second apart and sends brAIn the sharpest one, and brAIn is told a smear or a moved plate is not a failure. A look it still could not judge is never called a failure; it looks again later. Keep the chamber light on for the sharpest pictures."),
      el("p", {}, el("b", {}, "After a print "), "it watches the plate (a picture a minute or so, only once the print has finished) and clears the finished print from this page once the part is taken off.")));
  infoNodes[p.id] = box;
  return box;
}

function watchAlert(p, w) {
  const a = w.alert;
  if (!a || !a.open) return null;
  const failure = a.level === "failure";
  const buttons = failure && a.paused
    ? [el("button", { class: "primary", onclick: () => watchAct(p, "resume", { alert: a.id }) }, icon("play"), "Resume — not a failure"),
       el("button", { class: "danger", onclick: () => { if (confirm(`Stop the print on ${p.name}?`)) watchAct(p, "stop", { alert: a.id }); } }, icon("stop"), "Stop print")]
    : [el("button", { class: failure ? "primary" : "", onclick: () => watchAct(p, "pause", { alert: a.id }) }, icon("pause"), "Pause print"),
       el("button", { onclick: () => watchAct(p, "ignore", { alert: a.id }) }, "Ignore")];
  const pics = el("div", { class: "wpics" },
    a.image_url ? el("figure", {}, el("img", { src: a.image_url, alt: "What the camera saw" }), el("figcaption", {}, "What brAIn saw")) : null,
    w.expected_url ? el("figure", {}, el("img", { src: w.expected_url, alt: "What the print should look like" }), el("figcaption", {}, "What it should be")) : null);
  return el("div", { class: `walert ${failure ? "bad" : "warn"}` },
    el("div", { class: "walerthead" }, icon("shieldAlert"),
      el("b", {}, failure ? (a.paused ? "Print paused — it looks failed" : "The print looks failed")
        : "The print may be going wrong"),
      el("span", { class: "grow" }), el("span", { class: "hint" }, ago(a.at))),
    el("p", { class: "wsummary" }, a.summary),
    el("p", { class: "hint" }, [PROBLEM_WORDS[a.problem] || a.problem,
      a.confidence != null ? `${Math.round(a.confidence * 100)}% sure` : null].filter(Boolean).join(" · ")),
    a.pause_error ? el("p", { class: "warn" }, a.pause_error) : null,
    pics.childNodes.length ? pics : null,
    el("div", { class: "row wrap" }, buttons),
    el("p", { class: "hint" }, failure && a.paused
      ? "Resume if it is a false alarm: the same problem will then only be warned about on this print."
      : "Ignore stops warnings about this problem for the rest of the print."));
}

// The looks, newest first; once no print runs, the plan of looks (the strip
// and its key) is here too rather than up front, where it crowded the one
// line about the last print.
function watchHistory(p, plan = null) {
  const box = el("details", { class: "more", "data-k": "watchhist" }, el("summary", {}, "Looks this print"));
  const list = el("div", { class: "whist" }, el("p", { class: "hint" }, "Loading…"));
  if (plan) box.append(plan);
  box.append(list);
  const fill = (h) => {
    if (!h.checks.length) { list.replaceChildren(el("p", { class: "hint" }, "No looks yet this print.")); return; }
    list.replaceChildren(...h.checks.map((c) => el("div", { class: "wcheck" },
      c.image_url ? el("a", { href: c.image_url, target: "_blank", rel: "noopener" },
        el("img", { src: c.image_url, alt: "", loading: "lazy" })) : el("div", { class: "nopic" }),
      el("div", { class: "grow" },
        el("div", { class: "row wcheckhead" },
          el("span", { class: `pill ${DECISION_TONE[lookDecision(c)] || ""}` }, el("i", { class: "dot" }), DECISION_WORDS[lookDecision(c)] || lookDecision(c)),
          el("b", {}, c.layer != null ? `Layer ${c.layer}` : "Finished"),
          el("span", { class: "hint" }, ago(c.at))),
        el("p", {}, c.summary),
        el("p", { class: "hint" }, [c.why, c.confidence != null ? `${Math.round(c.confidence * 100)}% sure` : null,
          c.expected ? "compared with the plate's picture" : null].filter(Boolean).join(" · "))))));
  };
  const load = async () => {
    try {
      const h = await api(`api/watch?printer=${encodeURIComponent(p.id)}`);
      watchHist[p.id] = h;
      fill(h);
    } catch (e) { list.replaceChildren(el("p", { class: "warn" }, e.message)); }
  };
  if (watchHist[p.id]) fill(watchHist[p.id]);
  box.addEventListener("toggle", () => { if (box.open) load(); });
  return box;
}

// Detection's settings for one printer (the Settings tab).
function watchSettings(p) {
  const w = p.failure_detection || {};
  const seg = (label, key, options) => el("div", { class: "wset" }, el("span", { class: "wsetlabel" }, label),
    el("div", { class: "seg", role: "group", "aria-label": `${label} for ${p.name}` }, options.map(([value, word, title]) =>
      el("button", { type: "button", title, "aria-pressed": String(w[key] === value),
        onclick: () => watchSet(p, { [key]: value }) }, word))));
  const toggle = (label, key, hint) => el("label", { class: "check wcheckbox" },
    el("input", { type: "checkbox", checked: Boolean(w[key === "plate" ? "plate_watch" : key]),
      onchange: (e) => watchSet(p, { [key]: e.target.checked }) }),
    el("span", {}, label, el("small", { class: "hint" }, hint)));
  return el("div", { class: "wprinter grid" }, el("h3", {}, p.name),
    toggle("Print failure detection", "enabled", "brAIn looks at the print at the moments it is most likely to fail."),
    seg("When a print fails", "mode", [["pause", "Warn and pause", "Pause a print brAIn is sure has failed"],
      ["warn", "Only warn", "Never pause; only tell you"]]),
    seg("Sensitivity", "sensitivity", [["low", "Relaxed", "Fewer looks, and only sure things"],
      ["medium", "Balanced", ""], ["high", "Careful", "More looks, and doubts raised sooner"]]),
    toggle("Turn the chamber light on to see", "light", "Only when it is too dark, once per print."),
    toggle("Notice when the plate is cleared", "plate", "After a print finishes, a picture a minute or so until the part is off the plate — detection on or off."));
}

function watchBlock(p) {
  const w = p.failure_detection;
  if (!w) return null;
  // "Ready" beside a finished part still on the plate read as a second,
  // contradicting state: until the plate is clear it is waiting for that.
  const onPlate = w.status === "idle" && (p.state === "finish" || p.state === "failed") && !plateClear(p);
  const blindRun = w.enabled && cannotSee(w);
  // A blind look is said in the header (pill and, after the print, its
  // sentence); a named cause or the light off makes it a warning.
  const after = w.enabled && w.status === "idle" && mostlyBlind(w);
  const blindOnce = w.enabled && !blindRun && (lastBlind(w) || after);
  const blindTone = blindOnce && (after || p.chamber_light === false || (w.blind && w.blind.cause)) ? "warn" : "";
  // Watching for the next print has no pill: the switch says it is on, and
  // a green "Ready" here read as the printer's own state.
  const [word, tone] = blindRun ? CANNOT_SEE : blindOnce ? [CANNOT_SEE_ONCE[0], blindTone]
    : onPlate ? ["Waiting", ""] : WATCH_STATUS[w.status] || [w.status, ""];
  // While most looks so far were blind the watcher's own sentence says this
  // print is not being checked and the one thing to do (watcher.summary).
  const sentence = blindOnce && w.status === "idle" ? blindAfter(p, w) : w.sentence;
  // The heading, ⓘ and switch are one row; the state pill and the sentence
  // are the next, across the section's whole width, at every width. Beside
  // the heading the pill broke "Failure detection" over two lines and left
  // the sentence a narrow column, and a phone had no room for it at all.
  const head = el("div", { class: "whead" },
    el("span", { class: "wicon" }, icon(blindRun || blindOnce || w.status === "warning" || w.status === "failure" ? "shieldAlert" : "shield")),
    el("b", { class: "grow" }, "Failure detection"),
    watchInfo(p),
    el("label", { class: "switch", title: w.enabled ? "Turn print failure detection off" : "Turn print failure detection on" },
      el("input", { type: "checkbox", role: "switch", checked: w.enabled, "aria-label": "Print failure detection",
        onchange: (e) => watchSet(p, { enabled: e.target.checked }) }), el("i", {})));
  if (!w.enabled) {
    return el("section", { class: "watch off" }, head,
      el("p", { class: "hint wstate" }, "brAIn watches the camera at the moments a print is most likely to fail, warns you, and pauses a print that has failed."));
  }
  const said = el("p", { class: "wstate" },
    word ? el("span", { class: `pill ${tone}` }, el("i", { class: "dot" }), word) : null,
    sentence ? el("span", { class: "hint" }, sentence) : null);
  const last = w.last;
  // The last look is the alert's own while one is open: said once, not twice.
  const repeats = last && w.alert && w.alert.open && w.alert.check === last.n;
  const lastDecision = last ? lookDecision(last) : null;
  const check = el("button", { type: "button", disabled: !(p.printing || p.state === "finish") || w.status === "looking",
    title: "Have brAIn look at the print now", onclick: () => watchAct(p, "check") }, icon("eye"), "Check now");
  const blind = watchBlind(p, w, last, lastDecision, check);
  const plan = watchTimeline(p, w);
  const lastRow = last && !repeats && !blind ? el("div", { class: "wlast" },
    last.image_url ? el("img", { src: last.image_url, alt: "", loading: "lazy" }) : null,
    el("div", { class: "grow" },
      el("div", { class: "row wcheckhead" },
        el("span", { class: `pill ${DECISION_TONE[lastDecision] || ""}` }, el("i", { class: "dot" }), DECISION_WORDS[lastDecision] || lastDecision),
        el("span", { class: "hint" }, [last.layer != null ? `layer ${last.layer}` : null, ago(last.at)].filter(Boolean).join(" · "))),
      el("p", {}, last.summary))) : null;
  return el("section", { class: `watch ${tone}` }, head,
    said,
    blind,
    watchAlert(p, w),
    p.printing ? plan : null,
    lastRow,
    // A blind notice carries its own one action (the light, or Check now).
    blind ? null : el("div", { class: "row wrap" }, check),
    watchHistory(p, p.printing ? null : plan));
}


// When the camera could not see: said once, up front, in one compact box —
// what happened, why (brAIn's own words, and the light when it is off), and
// the light and Check now side by side. With the light off the watcher holds
// its looks until it is on (it turns it on itself when the detection setting
// lets it), so the box says detection cannot see and offers the light as the
// one press that fixes it. Before the first look, a print starting in the
// dark with that setting off is warned about the same way. Once no print
// runs it is one short line about the last print and one action: the light
// for the next print when the light was why, else Check now.
function watchBlind(p, w, last, lastDecision, check) {
  const counts = blindCounts(w);
  const mostly = mostlyBlind(w);
  const off = p.chamber_light === false;
  // The light is the usual reason, so it is offered here, through the same
  // printer command as the camera's light button.
  const light = (words, cls = "") => (p.online && off
    ? el("button", { type: "button", class: cls, onclick: () => command(p, "light", { value: true }) }, icon("light"), words) : null);
  const starting = p.printing && !last && off && !w.light;
  if (!(lastDecision === "blind" || mostly || starting)) return null;
  // What to do about it is the watcher's (watcher.blind_advice), the same
  // words the card says; a blocked or turned camera stays blind until its
  // view changes, so Check now is not offered for it.
  const advice = (w.blind && w.blind.advice) || "Nothing is needed.";
  const again = !w.blind || w.blind.check_now !== false ? check : null;
  // The frame brAIn judged, beside the words: a blank or grey picture is the
  // evidence, and a person decides from it whether the lens needs a look.
  const frame = lastDecision === "blind" && last.image_url
    ? el("a", { class: "wblindpic", href: last.image_url, target: "_blank", rel: "noopener",
      title: "Open the picture the camera sent" },
      el("img", { src: last.image_url, alt: "The picture the camera sent at the last look", loading: "lazy" })) : null;
  const box = (cls, ...kids) => el("div", { class: `wblind${cls}`, role: "status" },
    frame ? el("div", { class: "wblindbody" }, frame, el("div", { class: "grow" }, ...kids.slice(0, -1))) : kids.slice(0, -1),
    kids[kids.length - 1]);
  if (!p.printing) {
    // What happened and what to check is the header's sentence (blindAfter):
    // here only the picture and the one action.
    const act = off ? light("Turn on the light for the next print") : again;
    const acts = act ? el("div", { class: "wblindacts" }, act) : null;
    if (!frame && !acts) return el("div", { hidden: true });
    return el("div", { class: "wblind quiet", role: "status" },
      frame ? el("div", { class: "wblindbody" }, frame, acts) : acts);
  }
  if (starting) {
    return el("div", { class: "wblind", role: "status" },
      el("b", {}, "Failure detection can't see in the dark: the chamber light is off."),
      el("p", {}, "Turn it on before the first look, or this print is not watched."),
      el("div", { class: "wblindacts" }, light("Turn the light on", "primary")));
  }
  let headline;
  let why;
  if (off) {
    // Detection's own line above says it cannot see; this says why.
    headline = mostly && counts.blind > 1 ? `Nothing seen at ${counts.blind} of ${counts.done} looks: the chamber light is off.`
      : "The chamber light is off, so the camera can't see the print.";
    why = "No more looks until the light is on; then brAIn looks again straight away.";
  } else if (cannotSee(w)) {
    // Detection's sentence above says this print is not being checked and
    // what to do; this is the evidence: how many looks, and what was seen.
    headline = lastDecision === "blind" && last.trigger === "manual" ? "Check now: the camera showed nothing usable."
      : `The camera saw nothing at ${counts.blind} of ${counts.done} looks so far.`;
    why = lastDecision === "blind" && last.note ? `${last.note} brAIn looks again shortly.` : null;
  } else if (lastDecision !== "blind") {
    headline = `The camera saw nothing at ${counts.blind} of ${counts.done} looks so far.`;
    why = advice;
  } else {
    // Said as what was seen, not why: one blank picture is not evidence of
    // a dirty lens (watcher.LENS_AFTER), and a look asked for with Check now
    // says it was that look.
    headline = last.trigger === "manual" ? "Check now: the camera showed nothing usable."
      : "The camera showed nothing usable at the last look.";
    // The watcher's own note says when it turned the light on for this.
    why = last.note ? `${last.note} brAIn looks again shortly.` : advice;
  }
  const said = [lastDecision === "blind" && last.summary ? last.summary : null, why,
    lastDecision === "blind" && last.at ? `Last look ${ago(last.at)}.` : null].filter(Boolean).join(" ");
  const acts = [light("Turn the light on", "primary"), off ? check : again].filter(Boolean);
  // One blind look with nothing named to do is calm, like the card's line
  // the light, most looks blind, or a cause the watcher names warn.
  const calm = !off && !mostly && !(w.blind && w.blind.cause);
  return box(calm ? " quiet" : "", el("b", {}, headline), el("p", {}, said),
    acts.length ? el("div", { class: "wblindacts" }, acts) : null);
}

// The printer reports its Wi-Fi as a signal level ("-48dBm"); a person reads
// a word. The level itself stays in the tooltip.
function wifiWord(signal) {
  const dbm = parseInt(String(signal), 10);
  if (Number.isNaN(dbm)) return String(signal);
  return dbm >= -55 ? "strong" : dbm >= -67 ? "good" : dbm >= -75 ? "fair" : "weak";
}

function printerCard(p) {
  // Each fact is kept whole (no space to break at), so on a phone the line
  // wraps between facts rather than inside one, and nothing is cut off.
  const meta = [p.model, p.nozzle_diameter ? `${p.nozzle_diameter} mm nozzle` : null, p.host,
    p.wifi ? `Wi-Fi ${wifiWord(p.wifi)}` : null].filter(Boolean).map((t) => t.replace(/ /g, "\u00a0")).join(" · ");
  // Refresh, Reconnect and Remove are rare: the card's ⋯ menu, not a row.
  const menu = el("details", { class: "pmenu", "data-k": "menu" },
    el("summary", { "aria-label": `More for ${p.name}` }, "⋯"),
    el("div", { class: "pmenupop" },
      el("button", { type: "button", title: "Ask for a full report (after changing a spool)",
        onclick: () => command(p, "refresh") }, icon("refresh"), "Refresh"),
      el("button", { type: "button", title: "Drop the connection and open a new one",
        onclick: () => command(p, "reconnect") }, icon("link"), "Reconnect"),
      el("button", { type: "button", class: "danger", onclick: async () => {
        if (!confirm(`Remove ${p.name} from BRUH Bambu Studio?`)) return;
        await api(`api/printers/${encodeURIComponent(p.id)}`, { method: "DELETE" }).catch((e) => toast(e.message, true));
        refresh();
      } }, icon("close"), "Remove printer")));
  // The state, and what it is printing (or last printed) and how far, under
  // the name: the same state the Status sensor and the card show, said
  // without the camera, which may be off or still starting.
  const head = el("header", { class: "phead" },
    el("div", { class: "grow" }, el("h2", {}, p.name)),
    el("span", { class: `pill ${stateTone(p)}` }, el("i", { class: "dot" }), stateWord(p)),
    menu, jobNode(p),
    el("p", { class: "hint", title: p.wifi ? `Wi-Fi signal ${p.wifi}` : "" }, meta));
  // What the printer is doing now on the left (the picture, the job and its
  // controls, the temperatures and the filament); what watches it and what
  // is stored on it on the right. One column on a phone, in that order.
  const now = el("div", { class: "pnow" }, cameraBlock(p),
    el("div", { class: "pnowbody" },
      p.connection_error ? el("p", { class: "warn" }, p.connection_error, " ",
        el("button", { type: "button", onclick: () => command(p, "reconnect") }, "Reconnect")) : null,
      p.waiting_print && !p.printing ? waitBlock(p) : jobBlock(p), hmsBlock(p), controlsBlock(p), readings(p), amsBlock(p)));
  const more = el("div", { class: "pmore" }, watchBlock(p), storageBlock(p), manualBlock(p));
  return el("article", { class: `printer ${stateTone(p)}`, "data-id": p.id }, head, now, more);
}

function renderPrinters(force = false) {
  const list = $("#printerList");
  const printers = state.data.printers;
  renderHaBanner();
  if (state.view === "settings") renderSettings();
  if (!printers.length) {
    list.replaceChildren(el("div", { class: "card empty" },
      el("p", {}, "No printers yet."),
      el("button", { type: "button", class: "primary", onclick: () => {
        show("settings");
        if (!renderPrinters.scanned) { renderPrinters.scanned = true; scanPrinters(); }
      } }, "Find printers")));
    return;
  }
  // Rebuilt only when nothing in it has focus, so a half-typed G-code line
  // is not wiped by the next poll; the camera and storage nodes are moved
  // into the new card rather than built again.
  const active = document.activeElement;
  if (!force && active && list.contains(active) && active.matches("input, select, textarea")) return;
  const open = new Set([...list.querySelectorAll("details[open]")].map(
    (d) => `${d.closest(".printer")?.dataset.id}:${d.dataset.k}`));
  list.replaceChildren(...printers.map((p) => {
    const card = printerCard(p);
    card.querySelectorAll("details[data-k]").forEach((d) => { if (open.has(`${p.id}:${d.dataset.k}`)) d.open = true; });
    return card;
  }));
}

// --------------------------------------------------------------- settings ---
// Printers, detection, brAIn, the 3D view and Home Assistant: everything a
// person sets once, out of the way of the printers themselves.
function renderSettings() {
  if (!state.data) return;
  const active = document.activeElement;
  const view = $("#viewSettings");
  const typing = active && view.contains(active) && active.matches("input, select, textarea");
  if (!typing) {
    renderSavedPrinters();
    renderWatchSettings();
  }
  renderStudioVersion();
  renderHa();
  loadBrainSettings();
}

function renderSavedPrinters() {
  const printers = state.data.printers || [];
  $("#savedPrinters").replaceChildren(...(printers.length ? printers.map((p) => el("div", { class: "srow" },
    el("div", { class: "grow" }, el("b", {}, p.name),
      el("span", { class: "hint" }, [p.model || "No model set", p.host, p.serial].filter(Boolean).join(" · "))),
    el("span", { class: `pill ${stateTone(p)}` }, el("i", { class: "dot" }), stateWord(p)),
    el("button", { type: "button", onclick: () => editPrinter(p) }, "Edit"),
    el("button", { type: "button", class: "quiet danger", onclick: async () => {
      if (!confirm(`Remove ${p.name} from BRUH Bambu Studio?`)) return;
      await api(`api/printers/${encodeURIComponent(p.id)}`, { method: "DELETE" }).catch((e) => toast(e.message, true));
      refresh();
    } }, "Remove"))) : [el("p", { class: "hint" }, "No printers yet — find them below, or add one by hand.")]));
}

// Bambu Studio itself: a new release is fetched when somebody asks for it,
// because its window closes for it.
function renderStudioVersion() {
  const s = state.data.studio;
  const inst = s.install || {};
  const note = installing() || (inst.phase === "failed" ? inst.error
    : !s.installed ? "Not installed yet."
      : s.pinned ? "Kept at the version set in the app's Configuration tab."
        : "Update gets the newest release, for new printers and filaments.");
  $("#studioVersion").replaceChildren(
    el("div", { class: "grow" }, el("b", {}, s.installed ? `Bambu Studio ${s.version || ""}` : "Bambu Studio"),
      el("span", { class: "hint", "aria-live": "polite" }, note)),
    el("button", { type: "button", disabled: Boolean(installing()), onclick: updateStudio },
      s.installed ? "Update" : "Install"));
}

async function updateStudio() {
  if (state.data.studio.installed && !confirm("Look for another Bambu Studio and install it? It is about 220 MB. "
    + "The Studio tab closes and opens again once it is in, so save your work there first.")) return;
  try {
    await api("api/studio/install", { json: {} });
  } catch (e) { toast(e.message, true); return; }
  await refresh();
  while (installing()) {
    await new Promise((r) => setTimeout(r, 2000));
    await refresh();
  }
  const { version, pinned, install: inst } = state.data.studio;
  if (inst.phase === "failed") toast(inst.error, true);
  else if (inst.phase === "ready") {
    toast(inst.changed ? `Bambu Studio ${version} is installed.`
      : `Bambu Studio ${version} is ${pinned ? "the version set in the Configuration tab" : "the newest version"}.`);
  }
}

// The slices Files leaves out: how much room they take, and the old ones.
async function loadSlices() {
  const row = $("#sliceSpace");
  let r;
  try { r = await api("api/slices"); } catch (e) { row.hidden = true; return; }
  row.hidden = !r.files;
  const old = r.old;
  row.replaceChildren(
    el("div", { class: "grow" }, el("b", {}, `Slices: ${r.files} file${r.files === 1 ? "" : "s"}, ${megabytes(r.bytes)}`),
      el("span", { class: "hint" }, "Kept in /share/bambu/sliced, so printing a file again needs no second slice.")),
    ...(old.files ? [el("button", { type: "button", onclick: () => deleteSlices(old) }, `Delete ${old.files} old`)] : []));
}

async function deleteSlices(old) {
  if (!confirm(`Delete ${old.files} slice${old.files === 1 ? "" : "s"} older than ${old.days} days (${megabytes(old.bytes)})? `
    + "The models they were made from stay, and are sliced again when you print them. "
    + "An automation that prints one of these slices by its name stops working.")) return;
  try {
    const r = await api("api/slices", { method: "DELETE" });
    toast(r.left ? `${r.left} could not be deleted. Delete them over Samba, in /share/bambu/sliced.`
      : `Deleted ${r.deleted} slice${r.deleted === 1 ? "" : "s"}.`, Boolean(r.left));
  } catch (e) { toast(e.message, true); }
  loadSlices();
}

function renderWatchSettings() {
  const box = $("#watchSettings");
  const printers = state.data.printers || [];
  const notify = el("select", { "aria-label": "Phone for alerts", onchange: (e) => watchSet(null, { notify: e.target.value }) });
  const fillTargets = () => {
    const current = state.data.watch_notify || "";
    const list = watchTargets.list || [];
    notify.replaceChildren(el("option", { value: "" }, "Home Assistant notifications only"),
      ...[...new Set([...list, ...(current ? [current] : [])])].map((t) => el("option", { value: t, selected: t === current }, t.replace(/^notify\./, ""))));
  };
  fillTargets();
  if (watchTargets.list === null) {
    watchTargets.list = [];
    api("api/watch/targets").then((r) => { watchTargets.list = r.targets || []; fillTargets(); }).catch(() => {});
  }
  box.replaceChildren(
    el("div", { class: "srow" }, el("div", { class: "grow" }, el("b", {}, "Alerts go to"),
      el("span", { class: "hint" }, "A phone gets the picture brAIn saw, with Pause or Ignore on the notification.")), notify),
    ...printers.map((p) => watchSettings(p)),
    el("p", { class: "hint" }, "Each look is a brAIn run, so it looks only where a print is likely to fail and after anything doubtful, not every few seconds."));
}

let BRAIN_SETTINGS = null;

async function loadBrainSettings(force = false) {
  if (BRAIN_SETTINGS && !force) return;
  try {
    BRAIN_SETTINGS = await api("api/settings");
  } catch (e) { $("#brainNote").textContent = e.message; return; }
  const { preferences: pr, models } = BRAIN_SETTINGS;
  for (const [id, key] of [["#designModel", "design_model"], ["#lookModel", "look_model"]]) {
    $(id).replaceChildren(...models.map((m) => el("option", { value: m.value, selected: m.value === pr[key] }, m.label)));
  }
  $("#designNotes").value = pr.design_notes || "";
  $("#printNotes").value = pr.print_notes || "";
  $("#designNotes").maxLength = BRAIN_SETTINGS.notes_max;
  $("#printNotes").maxLength = BRAIN_SETTINGS.notes_max;
  $("#designBrief").textContent = BRAIN_SETTINGS.design_brief || "";
}

async function saveBrainSettings(e) {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    const r = await api("api/settings", { json: { design_model: f.get("design_model"), look_model: f.get("look_model"),
      design_notes: f.get("design_notes"), print_notes: f.get("print_notes") } });
    if (BRAIN_SETTINGS) BRAIN_SETTINGS.preferences = r.preferences;
    $("#brainSaved").textContent = "Saved — used from brAIn's next message.";
    setTimeout(() => { $("#brainSaved").textContent = ""; }, 4000);
  } catch (err) { toast(err.message, true); }
}

// ------------------------------------------------------- home assistant ---
function renderHa() {
  const ha = state.data.ha || {};
  const box = $("#haCard");
  if (!box || !state.data) return;
  const rows = [];
  let tone = "";
  if (ha.reason === "disabled") {
    rows.push(el("p", {}, "The Home Assistant integration is switched off in the add-on's Configuration tab."));
  } else if (ha.restart_needed) {
    tone = "warn";
    rows.push(el("p", {}, ha.reason === "update"
      ? `Home Assistant is running integration ${ha.running}; ${ha.deployed} is installed. Restart Home Assistant to load it.`
      : "Home Assistant loads the BRUH Bambu Studio integration when it starts. Restart it once and the "
        + "sensors, the camera, the services and the dashboard card appear — the add-on sets the integration up by itself."),
    el("div", { class: "row" }, el("button", { class: "primary", onclick: restartHa }, "Restart Home Assistant")));
  } else if (ha.entry) {
    tone = "ok";
    rows.push(el("p", {}, `Set up in Home Assistant (integration ${ha.running || ha.deployed || ""}): a device per printer with `
      + "its status, stage, progress, temperatures and camera, and the bruh_bambu services."));
  } else if (ha.error) {
    rows.push(el("p", { class: "warn" }, ha.error));
  } else {
    rows.push(el("p", { class: "hint" }, "Checking Home Assistant…"));
  }
  const cards = el("div", { class: "cardlist" },
    el("div", {}, el("b", {}, "Dashboard card"), " ", ha.lovelace_card
      ? el("span", { class: "pill done" }, "installed") : el("span", { class: "pill" }, "not installed"),
    el("p", { class: "hint" }, "Edit a dashboard, Add card, and search for “BRUH Bambu printers”, or paste:"),
    el("pre", { class: "snippet" }, "type: custom:bruh-bambu-card")),
    el("div", {}, el("b", {}, "Morph card"), " ", ha.morph_card
      ? el("span", { class: "pill done" }, "installed")
      : el("span", { class: "pill" }, ha.morph_installed ? "copying…" : "Morph is not installed"),
    el("p", { class: "hint" }, ha.morph_installed ? "In Morph, hold Edit and ask for the Bambu printer card, or add:"
      : "Morph is part of brAIn. With its Morph dashboard on, the card is copied in within two minutes."),
    ha.morph_installed ? el("pre", { class: "snippet" }, "type: custom:morph-bambu-printer") : null));
  if (ha.entry && !ha.lovelace_card) {
    cards.prepend(el("p", { class: "hint" }, "To have the dashboard card, switch install_lovelace_card on in the app's Configuration tab."));
  }
  box.className = `card ha ${tone}`;
  box.replaceChildren(el("div", { class: "cardhead" }, el("h3", { class: "grow" }, "Integration"),
    el("button", { type: "button", onclick: checkHa }, "Check again")), ...rows, cards);
}

// The one Home Assistant thing worth the Printers tab: a restart it owes.
function renderHaBanner() {
  const ha = (state.data && state.data.ha) || {};
  const box = $("#haBanner");
  if (!ha.restart_needed) { box.replaceChildren(); return; }
  box.replaceChildren(el("div", { class: "banner" },
    el("p", {}, ha.reason === "update" ? "Restart Home Assistant to load the updated BRUH Bambu Studio integration."
      : "Restart Home Assistant once to add the printers' sensors, camera and dashboard card."),
    el("button", { type: "button", class: "primary", onclick: restartHa }, "Restart Home Assistant")));
}

async function checkHa() {
  try {
    const r = await api("api/ha/check", { json: {} });
    state.data.ha = r.ha;
    renderHa();
    renderHaBanner();
  } catch (e) { toast(e.message, true); }
}

async function restartHa() {
  if (!confirm("Restart Home Assistant now? Dashboards reconnect by themselves in a minute or two.")) return;
  try {
    await api("api/ha/restart", { json: {} });
    toast("Home Assistant is restarting.");
  } catch (e) { toast(e.message, true); }
}

// The one form adds a printer and edits a saved one: empty, or holding `p`.
// A saved printer keeps its serial number, and its access code when none is typed.
function printerForm(p = null) {
  const form = $("#printerForm");
  form.reset();
  form.dataset.editing = p ? p.id : "";
  form.serial.readOnly = Boolean(p);
  form.access_code.required = !p;
  form.access_code.placeholder = p ? "Leave empty to keep the saved one" : "";
  $("#codeHint").hidden = true;
  $("#addTitle").textContent = p ? `Edit ${p.name}` : "Add a printer by hand";
  if (p) for (const key of ["name", "model", "host", "serial"]) form[key].value = p[key] || "";
  return form;
}

function editPrinter(p) {
  const form = printerForm(p);
  $("#addPrinter").open = true;
  $("#addPrinter").scrollIntoView({ behavior: "smooth", block: "center" });
  form.name.focus({ preventScroll: true });
}

async function savePrinter(e) {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target));
  try {
    const r = await api("api/printers", { json: data });
    printerForm();
    $("#addPrinter").open = false;
    toast("Printer saved; connecting…");
    refresh();
    confirmConnected(r.printer);
  } catch (err) { toast(err.message, true); }
}

// Saving is not connecting: the access code, LAN mode and Developer mode are
// only proven by the printer answering, so say which happened.
async function confirmConnected(row) {
  for (let i = 0; i < 10; i++) {
    await new Promise((res) => setTimeout(res, 2000));
    await refresh();
    const p = (state.data.printers || []).find((x) => x.id === row.id);
    if (p && p.online) { toast(`Connected to ${p.name}.`); return; }
    if (i === 9) {
      toast(p && p.connection_error ? `${row.name}: ${p.connection_error}`
        : `${row.name} has not answered. Check the access code, and that LAN mode and Developer mode are on.`, true);
    }
  }
}

// --------------------------------------------------------- find printers ---
const CODE_WHERE = "On the printer's screen, the 8-character access code is in its network "
  + "settings (LAN Only, or WLAN on the A1 and P1). Turn on LAN-only mode and Developer mode "
  + "there too, so it takes commands from Home Assistant.";

async function scanPrinters(subnet = "") {
  const btn = $("#scanBtn");
  btn.disabled = true;
  btn.textContent = "Looking…";
  $("#scanNote").textContent = subnet ? `Looking on ${subnet}…` : "Looking on Home Assistant's network…";
  try {
    const r = await api("api/printers/scan", { json: { subnet, wait: 90 } });
    renderScan(r.job);
  } catch (err) {
    $("#scanNote").textContent = err.message;
    $("#scanResults").replaceChildren();
  } finally {
    btn.disabled = false;
    btn.textContent = "Find printers on my network";
  }
}

function renderScan(job) {
  const found = job.found || [];
  const where = (job.networks || []).join(", ");
  $("#scanNote").textContent = found.length
    ? `Found ${found.length} on ${where}.`
    : `No Bambu Lab printer answered on ${where}. Check it is switched on and on this network, `
      + "or add it below by its IP address.";
  $("#scanResults").replaceChildren(...found.map((f) => {
    const what = `${f.model || "Bambu Lab printer"} · ${f.serial}`;
    let action;
    if (f.known && !f.moved) {
      action = el("span", { class: "chip" }, `Added as ${f.name}`);
    } else if (f.known) {
      action = el("button", { type: "button", onclick: () => moveP(f) }, "Update address");
    } else {
      action = el("button", { type: "button", class: "primary", onclick: () => startAdd(f) }, "Add");
    }
    return el("div", { class: "file" },
      el("div", { class: "grow" }, el("b", {}, what),
        el("p", { class: "hint" }, f.known && f.moved ? `${f.name} moved from ${f.saved_host} to ${f.host}` : f.host)),
      action);
  }));
}

function startAdd(f) {
  const form = printerForm();
  // Two printers of one name cannot be told apart by it, in a service call or by voice.
  const name = f.model ? `Bambu ${f.model}` : "";
  const taken = ((state.data && state.data.printers) || []).some((p) => p.name.toLowerCase() === name.toLowerCase());
  form.name.value = taken ? `${name} ${f.serial.slice(-4)}` : name;
  form.model.value = f.model || "";
  form.host.value = f.host;
  form.serial.value = f.serial;
  $("#codeHint").textContent = CODE_WHERE;
  $("#codeHint").hidden = false;
  $("#addPrinter").open = true;
  $("#addPrinter").scrollIntoView({ behavior: "smooth", block: "center" });
  form.access_code.focus();
}

async function moveP(f) {
  try {
    await api("api/printers", { json: { name: f.name, model: f.model, host: f.host, serial: f.serial } });
    toast(`${f.name} is at ${f.host} now; reconnecting…`);
    f.moved = false;
    refresh();
    confirmConnected({ id: f.known, name: f.name });
  } catch (err) { toast(err.message, true); }
}

// --------------------------------------------------------------- files ---
async function loadFiles() {
  try {
    const r = await api("api/files");
    state.files = r.files;
    $("#libraryRoot").textContent = `${r.root} — also reachable over Samba and from Bambu Studio's Open dialog.`;
    renderFiles();
  } catch (e) { toast(e.message, true); }
}

const JOB_VERB = { print: "Print", slice: "Slice", import: "Import" };

function jobDone(j) {
  if (j.kind === "import" && j.files) {
    return `${j.files.length} file${j.files.length === 1 ? "" : "s"} added`
      + (j.skipped ? ` (${j.skipped} more on the page were not)` : "");
  }
  return j.note || j.phase || "done";
}

// While every printer that is online is busy, a print sent now would be
// refused once it reached the printer ("… is already printing"): the busy
// printers, and when the first is free if a printing one says (a paused
// print has no end to tell), or null while one is free. Only what the rows
// offer follows it; the server's own refusal is unchanged.
function printBlock() {
  const online = ((state.data && state.data.printers) || []).filter((p) => p.online);
  const busy = online.filter((p) => p.printing || p.state === "pause");
  if (!online.length || busy.length < online.length) return null;
  const known = busy.filter((p) => p.state !== "pause" && p.remaining_min != null).map((p) => p.remaining_min);
  return { busy, free: known.length ? clock(Math.min(...known)) : null };
}

// Files says so above the list.
function busyLine() {
  const block = printBlock();
  if (!block) return "";
  const { busy } = block;
  const says = busy.map((p) => p.state === "pause" ? `${p.name} has a paused print`
    : p.remaining_min ? `${p.name} is printing, free about ${clock(p.remaining_min)}` : `${p.name} is printing`);
  const list = says.length > 1 ? `${says.slice(0, -1).join(", ")} and ${says[says.length - 1]}` : says[0];
  return `${list}. A print sent now is refused; start it once ${busy.length > 1 ? "one is" : "it is"} free.`;
}

function renderJobs() {
  const line = busyLine();
  const busyBox = $("#printerBusy");
  if (busyBox) { busyBox.textContent = line; busyBox.hidden = !line; }
  const jobs = ((state.data && state.data.jobs) || []).filter((j) => j.kind !== "scan");
  $("#jobList").replaceChildren(...jobs.slice(0, 5).map((j) => el("p", { class: `jobline ${j.state}` },
    el("b", {}, `${JOB_VERB[j.kind] || "Job"} `),
    `${j.file || j.source && j.kind !== "import" && j.source || j.title || j.url || ""}: `,
    j.state === "running" ? `${j.phase || "working"}${j.progress != null ? ` ${j.progress}%` : ""}…`
      : j.state === "failed" ? j.error : jobDone(j))));
}

async function importLink(e) {
  e.preventDefault();
  const box = $("#importUrl");
  const url = box.value.trim();
  if (!url) return;
  try {
    await api("api/import", { json: { url } });
    box.value = "";
    toast("Importing — it shows up in the list when it is done.");
    refresh();
  } catch (err) { toast(err.message, true); }
}

// A file with no picture says what kind of file it is: its extension in a
// quiet plate, which tells an STL from a STEP from a project at a glance.
function fileKind(f) {
  if (f.design) return "PART";
  const m = /\.(gcode\.3mf|3mf|stl|step|stp|obj|amf)$/i.exec(f.name || f.path || "");
  return m ? m[1].replace(/^gcode\./i, "").toUpperCase() : "FILE";
}

function filePicture(f) {
  // A source with a slice shows the slice's plate (the real preview of what
  // prints); its own picture is the next try, then its kind.
  const own = f.design ? `api/design/parts/${encodeURIComponent(f.design)}/thumb`
    : `api/thumb?path=${encodeURIComponent(f.path)}`;
  const slice = f.sliced_path ? `api/thumb?path=${encodeURIComponent(f.sliced_path)}` : null;
  const none = () => el("div", { class: "fthumb nopic kind", "aria-hidden": "true" }, icon("chamber"), fileKind(f));
  const img = el("img", { class: "fthumb", src: slice || own, alt: "", loading: "lazy" });
  let tried = slice ? 0 : 1;
  img.onerror = () => {
    if (tried === 0) { tried = 1; img.src = own; return; }
    img.replaceWith(none());
  };
  return img;
}

function filamentChips(f) {
  const use = (f.filament_use || []).filter((u) => u.colour || u.type);
  if (!use.length) return null;
  return el("div", { class: "fchips" }, use.map((u) => el("span", { class: "fchip",
    title: `${filamentType(u.type)}${u.grams ? ` · ${u.grams} g` : ""}` },
  el("i", { style: `background:${u.colour || "transparent"}` }), `${filamentType(u.type)}${u.grams ? ` ${u.grams} g` : ""}`)));
}

function visibleFiles() {
  const q = state.fileQuery.trim().toLowerCase();
  const show = state.fileShow;
  const list = state.files.filter((f) => (!q || `${f.name} ${f.path}`.toLowerCase().includes(q))
    && (show === "all" || isSliced(f) === (show === "sliced")));
  const byName = (f) => (f.design ? f.name : f.path).toLowerCase();
  return state.fileSort === "name"
    ? list.sort((a, b) => byName(a).localeCompare(byName(b), undefined, { numeric: true }))
    : list.sort((a, b) => b.modified - a.modified);
}

// Sliced: a 3MF with a plate's G-code inside (`sliced`, threemf.inspect), or
// a source with a slice made from it (`sliced_path`, library.link_slices),
// which Print sends as it is. The list's filter and every row read this.
const isSliced = (f) => Boolean(f.sliced || f.sliced_path);

// What Print will do with the file, on the same line of every row, and the
// button's word: one answer, so the line, the button and the figures never
// disagree. Sliced (its own G-code, or a slice made from it, whose figures
// the server puts on the row): the time and weight, and Print. Not sliced:
// Slice & print, and any time and weight are the estimate a project was
// saved with, said as one. The same line on every row, so Print never moves.
function sliceState(f) {
  const said = (seconds, grams) => [seconds ? duration(Math.round(seconds / 60)) : null,
    grams ? `${grams}\u00a0g` : null].filter(Boolean).join(" · ");
  if (f.design) {
    // A designed part is sliced for the printer and its trays each time it
    // prints (the Design tab's Slice and print): it never has a slice to
    // wait for, so it is not "not sliced yet". What an earlier slice of this
    // version came to (a slice made from its file, else its newest print,
    // `last_slice`) is said as the estimate it is.
    const last = f.last_slice || {};
    const known = said(f.seconds, f.grams) || said(last.seconds, last.grams);
    return { line: known ? `Estimate ${known} · sliced again when it prints` : "Sliced for the printer when it prints",
      tone: "none", button: "Slice & print" };
  }
  const figures = said(f.seconds, f.grams);
  if (isSliced(f)) {
    const what = f.sliced ? "Sliced" : "Slice ready";
    // Print sends one plate, so the figures of several say that they are.
    const plates = ((f.sliced ? f.plates : f.slice_plates) || []).length;
    return { line: figures ? `${what} · ${plates > 1 ? `all ${plates} plates ` : ""}${figures}` : `${what} · time and weight not known`, tone: "", button: "Print" };
  }
  return { line: `Not sliced yet · estimate ${figures || "after slicing"}`,
    tone: "none", button: "Slice & print" };
}

// The file's type, as its badge. Every 3MF says what it holds, in the same
// shape: a project saved with its printer and settings ("3MF · with print
// settings"), the model alone ("3MF · model only") or a plate's G-code with
// no project. A "3MF" beside a "3MF project" read as two kinds with no reason
// given. Where the title already says the format (rows that share a title)
// the badge says only what the file holds, so every row keeps its badge line
// and Print stays in one place.
function typeBadge(f, kindInTitle) {
  const kind = fileKind(f);
  const holds = kind !== "3MF" ? "model only" : f.project ? "with print settings" : f.sliced ? "G-code" : "model only";
  return kindInTitle ? holds : kind === "3MF" ? `${kind} · ${holds}` : kind;
}

// A row's title is the file's name as a person reads it (printName); its
// folder is said under it. A designed part's title is its design name, which
// is not its file's name.
const fileTitle = (f) => printName(f.design ? f.name : f.path, f.design ? "Designed part" : `${fileKind(f)} file`);
const fileBase = (f) => String(f.path || f.name || "").split("/").pop();

// Two titles that differ only in case, spaces, underscores or dashes ("NUC
// rack", "nuc-rack") are the same part in the list.
const sameKey = (title) => title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

function renderFiles() {
  const shown = visibleFiles();
  const block = printBlock();
  refresh.block = block ? `busy ${block.free || ""}` : "free";
  // Files that read the same once their extensions are gone (a part's STL
  // beside its 3MF and STEP, a download's " (1)") sit together, at the place
  // of the first of them in the order chosen.
  const groups = new Map();
  for (const f of shown) {
    const key = sameKey(fileTitle(f));
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(f);
  }
  const rows = [...groups.values()].flat().map((f, i, all) => {
    const designed = Boolean(f.design);
    const name = fileTitle(f);
    // Rows that share a title (a part's STL beside its 3MF) say their format
    // in the title line, "Rotor · STL": a chip with the format beside the
    // same bold title was too small to tell them apart, and two bold titles
    // alike read as one file listed twice.
    const group = groups.get(sameKey(name));
    const shared = group.length > 1;
    const kind = fileKind(f);
    const title = shared && !designed ? `${name} · ${kind}` : name;
    const badge = designed ? null : typeBadge(f, shared);
    const badges = badge ? [el("span", { class: "pill" }, badge)] : [];
    // The file's own name under the title wherever the title alone does not
    // name it: rows alike even with their format (two STLs of one name), a
    // title that reads differently from the file's name (a slice's time
    // stamp, a download's " (1)", a designed part's design name), said as the
    // bare file name.
    const twin = shared && (designed || group.filter((g) => !g.design && fileKind(g) === kind).length > 1);
    // Only the characters this device can draw, as the title (printName).
    const base = drawableText(fileBase(f));
    // A name read from a link's escapes ("19i+Reinforced+Blank") is not the
    // file's own name either, so the file's name stays under it.
    const stem = base.replace(/\.(gcode\.3mf|gcode|3mf|stl|step|stp|obj|amf)$/i, "");
    const named = sameKey(stem) === sameKey(name) && urlDecoded(stem) === stem;
    const sub = !base ? null : twin || !named ? base : null;
    if (f.plates && f.plates.length > 1) badges.push(el("span", { class: "pill" }, `${f.plates.length} plates`));
    if (designed) badges.push(el("span", { class: "pill ghost" }, `Designed with brAIn · v${f.version}`));
    const folder = !designed && f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : null;
    const facts = [folder, megabytes(f.size), new Date(f.modified * 1000).toLocaleDateString()].filter(Boolean).join(" · ");
    // Not named `slice`: that is the function the menu's Slice calls.
    const sliced = sliceState(f);
    const sibling = i > 0 && !designed && sameKey(fileTitle(all[i - 1])) === sameKey(name);
    const menu = el("details", { class: "pmenu" }, el("summary", { "aria-label": `More for ${f.name}` }, "⋯"),
      el("div", { class: "pmenupop" },
        sliceable(f) && !sliceInstead(f, block) ? el("button", { type: "button", onclick: () => slice(f) }, "Slice") : null,
        el("button", { type: "button", onclick: () => studio("open", f.path) }, "Open in Bambu Studio"),
        designed ? (designInstead(f, block) ? null : el("button", { type: "button", onclick: () => openDesign(f) },
          "Open the design")) : el("button", { type: "button", class: "danger", onclick: async () => {
          if (!confirm(`Delete ${f.path}?`)) return;
          await api(`api/files?path=${encodeURIComponent(f.path)}`, { method: "DELETE" }).catch((e) => toast(e.message, true));
          loadFiles();
        } }, icon("close"), "Delete")));
    return el("div", { class: `frow${sibling ? " fsame" : ""}` }, filePicture(f),
      el("div", { class: "grow" }, el("b", { class: "fname", title: f.path }, title),
        sub ? el("p", { class: "fsub" }, sub) : null,
        el("div", { class: "badges" }, badges),
        el("p", { class: `fslice ${sliced.tone}` }, sliced.line),
        el("p", { class: "hint" }, facts), filamentChips(f)),
      el("div", { class: "factions" }, rowAction(f, sliced, block), menu));
  });
  $("#fileList").replaceChildren(...(rows.length ? rows : [el("p", { class: "hint" },
    state.files.length ? "No file matches that." : "No models yet. Upload one, or save a project from Bambu Studio into this folder.")]));
  renderJobs();
}

// Every model file that is not G-code can be sliced on its own: a project
// with its own settings at once, a bare model (an STL, a STEP, a 3MF with
// no project) with Bambu Studio's profiles for the printer and the filament
// picked in the dialog, the way a print of it would be.
const sliceable = (f) => !f.design && !f.sliced;
// Slice takes Print's place while no printer is free, on a file not sliced yet.
const sliceInstead = (f, block) => Boolean(block) && sliceable(f) && !isSliced(f);
// A designed part opens its design instead: it is sliced as it prints.
const designInstead = (f, block) => Boolean(block) && Boolean(f.design);

// A row's one button. While no printer is free a print would be refused, so
// a file with a slice ready shows Print disabled with when a printer is free,
// a file not sliced yet offers Slice, and a designed part its design (each
// out of the ⋯ menu then, said once).
function rowAction(f, sliced, block) {
  if (!block) return el("button", { class: "primary", onclick: () => openPrint(f) }, sliced.button);
  if (sliceInstead(f, block)) return el("button", { class: "primary", onclick: () => slice(f) }, "Slice");
  if (designInstead(f, block)) return el("button", { class: "primary", onclick: () => openDesign(f) }, "Open the design");
  return el("button", { class: "primary", disabled: true,
    title: block.free ? `No printer is free until about ${block.free}` : "No printer is free" },
  block.free ? `Print · free ${block.free}` : "Print");
}

function openDesign(f) {
  show("design");
  if (window.openPart) window.openPart(f.design);
}

async function slice(f) {
  if (bareModel(f)) {
    // Which printer's profiles and which filament: the print dialog, saying Slice.
    const printers = state.data.printers;
    if (!printers.length) { toast("Add a printer first.", true); show("settings"); return; }
    openPrintDialog({ title: `Slice ${f.name}`, printers, file: f, sliceOnly: true });
    return;
  }
  try {
    await api("api/slice", { json: { file: f.path } });
    toast("Slicing — it shows up here when it is done.");
    refresh();
  } catch (e) { toast(e.message, true); }
}

// ----------------------------------------------------- print options ---
// One form, built from the panel's own list of options (/api/print/options),
// used by every print dialog: what brAIn can set, a person can set too.
let OPTION_CATALOG = null;

async function optionCatalog() {
  if (!OPTION_CATALOG) OPTION_CATALOG = await api("api/print/options");
  return OPTION_CATALOG;
}

function optionInput(o, value, prefix) {
  const name = `${prefix}${o.key}`;
  if (o.kind === "bool") {
    return el("label", { class: "check", title: o.help || "" },
      el("input", { type: "checkbox", name, checked: value === true || (value == null && o.default === true) }), o.label);
  }
  let input;
  if (o.kind === "enum") {
    const labels = o.key === "plate_type" ? (OPTION_CATALOG && OPTION_CATALOG.plates) || {} : {};
    input = el("select", { name },
      prefix === "s:" ? el("option", { value: "" }, "Profile's own") : null,
      ...o.choices.map((c) => el("option", { value: c, selected: c === (value ?? o.default) },
        labels[c] || c[0].toUpperCase() + c.slice(1))));
  } else {
    const [lo, hi, step] = o.range;
    input = el("input", { name, type: "number", min: lo, max: hi, step: step || 1,
      value: value ?? (prefix === "s:" ? "" : o.default ?? ""), placeholder: prefix === "s:" ? "profile" : "" });
  }
  return el("label", { title: o.help || "" }, o.label, input);
}

// `values` is what is set already (a part's print settings). `slice` false
// leaves the slicer options out (a file already sliced keeps its own).
function buildOptions(box, catalog, values = {}, { slice = true, start: starting = true, copies = true } = {}) {
  const start = el("div", { class: "optgrid" },
    catalog.start.filter((o) => o.kind !== "bool" && (copies || o.key !== "copies")).map((o) => optionInput(o, values[o.key], "o:")));
  const toggles = el("div", { class: "opttoggles" },
    catalog.start.filter((o) => o.kind === "bool").map((o) => optionInput(o, values[o.key], "o:")));
  // Slicing alone starts nothing, so the start options are left out.
  box.replaceChildren(...(starting ? [start, toggles] : []));
  if (!slice) return;
  const groups = new Map();
  for (const o of catalog.slice) {
    if (!groups.has(o.group)) groups.set(o.group, []);
    groups.get(o.group).push(o);
  }
  const set = catalog.slice.filter((o) => values[o.key] != null && values[o.key] !== "").length;
  const more = el("details", { class: "optmore" },
    el("summary", {}, "Slicer settings", set ? el("span", { class: "pill" }, `${set} set`) : null,
      el("span", { class: "hint" }, " — empty fields keep Bambu Studio's profile")));
  for (const [group, list] of groups) {
    more.append(el("fieldset", { class: "optgroup" }, el("legend", {}, group),
      el("div", { class: "optgrid" }, list.map((o) => optionInput(o, values[o.key], "s:")))));
  }
  box.append(more);
}

// What a form holds: {start: {...}, settings: {...}}, empty fields left out.
function readOptions(form) {
  const start = {}, settings = {};
  const catalog = OPTION_CATALOG || { start: [], slice: [] };
  for (const o of catalog.start) {
    const field = form.elements[`o:${o.key}`];
    if (!field) continue;
    if (o.kind === "bool") start[o.key] = field.checked;
    else if (field.value !== "") start[o.key] = o.kind === "int" ? Number(field.value) : field.value;
  }
  for (const o of catalog.slice) {
    const field = form.elements[`s:${o.key}`];
    if (!field) continue;
    if (o.kind === "bool") { if (field.checked) settings[o.key] = true; continue; }
    if (field.value === "") continue;
    settings[o.key] = o.kind === "enum" ? field.value : Number(field.value);
  }
  return { start, settings };
}

// A model with no project settings (an STL, a STEP, a 3MF from Printables)
// is sliced with Bambu Studio's own profiles for the printer, and the
// filament profile follows the tray picked here.
function bareModel(f) { return !f.sliced && !f.project; }

// The slice made earlier from this file (`sliced_path`), offered as it is so
// a reprint is not a second slice. It is for one kind of printer, one
// material and the plates it holds, so what does not suit what is picked
// says why and the file is sliced again. "" when it suits.
function sliceMisfit(f) {
  const form = $("#printForm");
  if (!(f.slice_printers || []).includes(form.printer.value)) return "for another printer or nozzle";
  if (!(f.slice_plates || []).includes(Number(form.plate.value))) return "of another plate";
  const copies = form.elements["o:copies"];
  if (copies && Number(copies.value) > 1) return "one copy";
  const use = f.filament_use || [];
  if (bareModel(f) && use.length === 1 && use[0].type) {
    const printer = state.data.printers.find((p) => p.id === form.printer.value) || {};
    const tray = form.slot.value === "external" ? printer.external_spool
      : (printer.ams || []).find((t) => String(t.slot) === form.slot.value);
    const type = (tray && tray.type) || "PLA";
    if (type.toUpperCase() !== use[0].type.toUpperCase()) return `for ${filamentType(use[0].type)}`;
  }
  return "";
}

// Draws the tick for that slice, and leaves out what it makes no use of.
function offerSlice(f) {
  const form = $("#printForm"), row = $("#printSliceRow"), box = form.use_slice;
  const offered = Boolean(f && f.sliced_path && !$("#printDialog").dataset.sliceOnly);
  const misfit = offered ? sliceMisfit(f) : "";
  row.hidden = !offered;
  box.disabled = Boolean(misfit);
  box.checked = offered && !misfit && row.dataset.off !== "1";
  if (offered) {
    const use = (f.plate_use || {})[Number(form.plate.value)] || f;
    const known = [use.seconds ? duration(Math.round(use.seconds / 60)) : null, use.grams ? `${use.grams}\u00a0g` : null]
      .filter(Boolean).join(" · ");
    $("span", row).textContent = `Print the slice made earlier${known ? ` (${known})` : ""}`
      + (misfit ? `: it is ${misfit}, so this is sliced again` : "");
    $("#printNote").textContent = box.checked ? "It prints as it was sliced. Untick the slice to choose other settings."
      : bareModel(f) ? SLICED_FIRST.bare : SLICED_FIRST.project;
  }
  const more = $(".optmore", $("#printOptions"));
  if (more) more.hidden = box.checked;
}

const SLICED_FIRST = {
  bare: "It is sliced first with Bambu Studio's profiles for this printer, the filament you pick and the settings below.",
  project: "It is sliced first with the settings saved in the project.",
};

function fillFilaments(f) {
  const bare = f && bareModel(f);
  $("#printFilamentRow").hidden = !bare;
  $("#printAmsRow").hidden = Boolean(bare);
  if (!bare) return;
  const printer = state.data.printers.find((p) => p.id === $("#printPrinter").value) || {};
  const trays = printer.ams || [];
  $("#printFilament").replaceChildren(
    ...trays.map((t) => el("option", { value: String(t.slot), selected: printer.active_tray === t.slot, disabled: t.slot >= AMS_HT_SLOT },
      `${trayName(t.slot)}: ${[t.name || filamentType(t.type)].filter(Boolean).join(" ")}${t.remaining != null ? ` · ${t.remaining}%` : ""}`)),
    el("option", { value: "external" }, printer.external_spool
      ? `External spool: ${filamentType(printer.external_spool.type)}` : "External spool (PLA)"));
}

async function openPrintDialog({ title, printers, file, stored, sliced, sliceOnly = false }) {
  const dlg = $("#printDialog");
  delete dlg.dataset.stored;
  delete dlg.dataset.file;
  dlg.dataset.sliceOnly = sliceOnly ? "1" : "";
  $("#printGo").textContent = sliceOnly ? "Slice" : "Print";
  $("#printTitle").textContent = title;
  $("#printPrinter").replaceChildren(...printers.map((p) => el("option", { value: p.id },
    `${p.name} (${p.online ? STATE_WORDS[p.state] || p.state || "online" : "offline"})`)));
  $("#printPrinter").onchange = () => fillFilaments(file);
  $("#printSliceRow").dataset.off = "";
  $("#printForm").onchange = (e) => {
    if (e.target.name === "use_slice") $("#printSliceRow").dataset.off = e.target.checked ? "" : "1";
    offerSlice(file);
  };
  fillFilaments(file);
  const plates = file && ((file.plates || []).length ? file.plates : file.slice_plates);
  $("#printForm").plate.value = (plates && plates[0]) || 1;
  $("#printPicture").replaceChildren(file ? filePicture(file)
    : stored && stored.picture ? el("img", { class: "fthumb", src: stored.picture, alt: "" }) : "");
  $("#printNote").textContent = sliceOnly
    ? "It is sliced with Bambu Studio's profiles for this printer, the filament you pick and the settings below, and waits here with its slice until you print it."
    : stored ? "It is sliced already, so it prints as it was sliced."
    : sliced ? "It is sliced already, so it prints as it was sliced (more than one copy slices it again)."
    : file && bareModel(file) ? SLICED_FIRST.bare : SLICED_FIRST.project;
  try {
    buildOptions($("#printOptions"), await optionCatalog(), {},
      { slice: Boolean(file && bareModel(file)), start: !sliceOnly, copies: !stored });
  } catch (e) { $("#printOptions").replaceChildren(el("p", { class: "warn" }, e.message)); }
  if (file) dlg.dataset.file = file.path;
  dlg.dataset.bare = file && bareModel(file) ? "1" : "";
  offerSlice(file);
  dlg.showModal();
}

async function openPrint(f) {
  if (f.design) {
    // A designed part prints with brAIn's settings and its own tray choice.
    show("design");
    await window.openPart(f.design);
    window.openDesignPrint();
    return;
  }
  const printers = state.data.printers;
  if (!printers.length) { toast("Add a printer first.", true); show("settings"); return; }
  openPrintDialog({ title: `Print ${f.name}`, printers, file: f, sliced: f.sliced });
}

async function submitPrint(e) {
  const dlg = $("#printDialog");
  if (e.submitter && e.submitter.value !== "go") return;
  const f = new FormData(e.target);
  const { start, settings } = readOptions(e.target);
  if (dlg.dataset.stored) {
    try {
      await api("api/printer/storage/print", { json: { printer: f.get("printer"), name: dlg.dataset.stored,
        size: Number(dlg.dataset.size || 0), plate: Number(f.get("plate")),
        use_ams: f.get("use_ams") === "on", ...start } });
      toast("Started from the printer's own storage.");
      refresh();
    } catch (err) { toast(err.message, true); }
    return;
  }
  if (dlg.dataset.sliceOnly) {
    const body = { file: dlg.dataset.file, printer: f.get("printer"),
      slot: f.get("slot") === "external" ? "external" : Number(f.get("slot")) };
    if (Object.keys(settings).length) body.settings = settings;
    try {
      await api("api/slice", { json: body });
      toast("Slicing — it shows up here when it is done.");
      refresh();
    } catch (err) { toast(err.message, true); }
    return;
  }
  const job = { file: dlg.dataset.file, printer: f.get("printer"),
    plate: Number(f.get("plate")), use_ams: f.get("use_ams") === "on", ...start };
  if (f.get("use_slice") === "on") job.use_slice = true;
  else if (Object.keys(settings).length) job.settings = settings;
  if (dlg.dataset.bare) {
    delete job.use_ams;
    job.slot = f.get("slot") === "external" ? "external" : Number(f.get("slot"));
  }
  try {
    await api("api/print", { json: job });
    toast("Sending it to the printer — follow it on the Printers tab.");
    refresh();
  } catch (err) { toast(err.message, true); }
}

async function upload(e) {
  const file = e.target.files[0];
  if (!file) return;
  // No `accept` on the input: the Home Assistant app's Android picker makes
  // its first entry the intent's type, and a phone knows no type for .3mf,
  // so a filter greyed out every file. The name is checked here instead
  // (the server checks it again, and takes a phone's "part.3mf.zip").
  if (!/\.(3mf|stl|step|stp|obj|amf)(\.zip)?$/i.test(file.name)) {
    toast(`${file.name} is not a model. Upload a .3mf, .stl, .step, .obj or .amf file.`, true);
    e.target.value = "";
    return;
  }
  const form = new FormData();
  form.append("file", file);
  toast(`Uploading ${file.name}…`);
  try {
    await api("api/files", { method: "POST", body: form });
    toast(`${file.name} uploaded.`);
    loadFiles();
  } catch (err) { toast(err.message, true); }
  e.target.value = "";
}

// ---------------------------------------------------------------- poll ---
async function refresh() {
  try {
    state.data = await api("api/state");
    renderStudio();
    renderPrinters();
    if (state.view === "files") {
      // The rows' buttons follow whether a printer is free (printBlock):
      // redrawn when that changes, not on every poll (an open ⋯ would close).
      const block = printBlock();
      const key = block ? `busy ${block.free || ""}` : "free";
      if (key !== refresh.block && state.files.length) renderFiles(); else renderJobs();
      refresh.block = key;
    }
    // A slice or an import that has just finished put a file in the library.
    const busy = new Set(state.data.jobs.filter((j) => j.state === "running" && j.kind !== "print").map((j) => j.id));
    const finished = [...(refresh.busy || [])].some((id) => !busy.has(id));
    refresh.busy = busy;
    if ((busy.size || finished) && state.view === "files") {
      clearTimeout(refresh.f);
      refresh.f = setTimeout(loadFiles, finished ? 0 : 4000);
    }
  } catch (e) { $("#studioStatus").hidden = false; $("#studioStatus").textContent = `The panel is not answering: ${e.message}`; }
}

document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.view)));
$("#printerForm").addEventListener("submit", savePrinter);
$("#addPrinter").addEventListener("toggle", (e) => { if (!e.target.open && $("#printerForm").dataset.editing) printerForm(); });
$("#scanBtn").addEventListener("click", () => scanPrinters());
$("#screenRetry").addEventListener("click", reloadFrame);
$("#scanForm").addEventListener("submit", (e) => { e.preventDefault(); scanPrinters($("#scanSubnet").value.trim()); });
$("#printForm").addEventListener("submit", submitPrint);
$("#printCancel").addEventListener("click", () => $("#printDialog").close());
$("#upload").addEventListener("change", upload);
$("#importForm").addEventListener("submit", importLink);
$("#fileSearch").addEventListener("input", (e) => { state.fileQuery = e.target.value; renderFiles(); });
$("#fileSort").addEventListener("change", (e) => { state.fileSort = e.target.value; renderFiles(); });
$("#fileShow").addEventListener("change", (e) => { state.fileShow = e.target.value; renderFiles(); });
$("#brainSettings").addEventListener("submit", saveBrainSettings);
api("api/printers").then((r) => {
  $("#modelSelect").replaceChildren(el("option", { value: "" }, "Not sure"), ...r.models.map((m) => el("option", { value: m }, m)));
}).catch(() => {});
let first = "studio";
try { first = localStorage.getItem("bambu.view") || "studio"; } catch (_) { /* storage refused */ }
refresh().then(() => show(first));
setInterval(refresh, 4000);

// A ⋯ menu closes on a press anywhere else, and after a choice. An ⓘ is
// something to read, so it stays open until its ✕ or the ⓘ again (or Escape).
document.addEventListener("click", (e) => {
  document.querySelectorAll("details.pmenu[open]").forEach((d) => {
    if (!d.contains(e.target) || e.target.closest(".pmenupop button, .pmenupop a")) d.open = false;
  });
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.querySelectorAll("details.info[open]").forEach((d) => { d.open = false; });
});
