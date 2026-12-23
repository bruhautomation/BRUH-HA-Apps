// Design with brAIn: the parts list, the conversation, the 3D view, the
// versions and the print. Loaded after app.js and uses its helpers
// ($, el, api, toast, show, state). Every URL is relative (ingress).
"use strict";

const design = { status: null, parts: [], part: null, viewing: null, viewer: null,
  poll: null, loadedKey: "" };

function fmtSize(size) {
  return size ? size.map((v) => `${Math.round(v * 10) / 10}`).join(" × ") + " mm" : "";
}

async function designStatus() {
  try {
    const [st, list] = await Promise.all([api("api/design/status"), api("api/design/parts")]);
    design.status = st;
    design.parts = list.parts;
    // The tab is there when brAIn is (even with its listener stopped, so the
    // tab can say so), or when there are parts to look at.
    $("#designTab").hidden = !(["ok", "stopped"].includes(st.brain.state) || list.parts.length);
    $("#designNote").textContent = st.brain.state === "ok"
      ? (st.cad ? "Describe a part and shape it with brAIn." : "The CAD tools are missing from this image.")
      : st.brain.sentence;
    $("#newPart").disabled = st.brain.state !== "ok";
    renderParts();
  } catch (_) { /* an older panel without the design routes: no tab */ }
}

function renderParts() {
  const box = $("#parts");
  if (!design.parts.length) {
    box.replaceChildren(el("p", { class: "hint" }, "No parts yet."));
    return;
  }
  box.replaceChildren(...design.parts.map((p) => el("button", {
    type: "button", class: `partrow ${design.part && design.part.id === p.id ? "on" : ""}`,
    onclick: () => openPart(p.id),
  }, p.thumbnail ? el("img", { src: `api/design/parts/${p.id}/thumb?t=${Math.round(p.updated || 0)}`, alt: "" })
    : el("span", { class: "thumb" }),
  el("span", { class: "grow" }, el("b", {}, p.name),
    el("span", { class: "hint" }, [p.versions ? `v${p.current || "–"} of ${p.versions}` : "no version",
      p.prints ? `${p.prints} printed` : null, ago(p.updated)].filter(Boolean).join(" · "))),
  ["thinking", "building", "fixing", "printing"].includes(p.state) ? el("span", { class: "chip live" }, "working") : null)));
}

async function newPart() {
  // brAIn names it from the first description; the name is editable above.
  try {
    const r = await api("api/design/parts", { json: { name: "New part" } });
    await designStatus();
    openPart(r.part.id);
    $("#composerText").focus();
  } catch (e) { toast(e.message, true); }
}

async function openPart(id) {
  try {
    const r = await api(`api/design/parts/${id}`);
    design.part = r.part;
    design.viewing = r.part.current;
    document.querySelector(".design").classList.add("open");
    $("#partView").hidden = false;
    renderPart();
    renderParts();
    pollPart();
  } catch (e) { toast(e.message, true); }
}

function closePart() {
  design.part = null;
  document.querySelector(".design").classList.remove("open");
  $("#partView").hidden = true;
  clearTimeout(design.poll);
  designStatus();
}

function busy(part) {
  return ["thinking", "building", "fixing", "printing"].includes(part.state);
}

function pollPart() {
  clearTimeout(design.poll);
  const part = design.part;
  if (!part) return;
  design.poll = setTimeout(async () => {
    if (!design.part || design.part.id !== part.id) return;
    try {
      const r = await api(`api/design/parts/${part.id}`);
      const moved = r.part.updated !== design.part.updated;
      const follow = design.viewing === design.part.current;
      design.part = r.part;
      if (follow) design.viewing = r.part.current;
      if (moved) {
        renderPart();
        designStatus();
      }
    } catch (_) { /* the next poll tries again */ }
    pollPart();
  }, busy(part) ? 1500 : 6000);
}

function renderPart() {
  const p = design.part;
  if (!p) return;
  if (document.activeElement !== $("#partName")) $("#partName").value = p.name;
  // brAIn's turn holds the part until it answers, so a change made here
  // meanwhile is refused; the controls say so by being off.
  $("#partName").disabled = busy(p);
  $("#partName").title = busy(p) ? "brAIn is working on this part" : "";
  for (const dot of document.querySelectorAll("#bodyList .bodydot")) dot.disabled = busy(p);
  if (busy(p) && !$("#colourPop").hidden) closeColours();
  const v = (p.versions || []).find((x) => x.n === design.viewing);
  const files = v && v.files;
  for (const [id, key] of [["#dl3mf", "3mf"], ["#dlStep", "step"]]) {
    const a = $(id);
    a.hidden = !(files && files[key]);
    if (files && files[key]) {
      a.href = `api/design/parts/${p.id}/file?v=${v.n}&path=${encodeURIComponent(files[key])}`;
      // The name the download is saved under (the server says it too, for
      // the browsers and apps that ignore this attribute inside ingress).
      a.download = `${(p.name || "part").replace(/[\\/:*?"<>|]+/g, " ").trim() || "part"} v${v.n}.${key}`;
    }
  }
  $("#partPrint").disabled = !(v && v.ok);
  renderMessages(p);
  renderVersions(p);
  const status = $("#designStatus");
  status.hidden = !busy(p);
  status.textContent = p.state_detail || "";
  $("#composer").querySelector("button").disabled = busy(p) || design.status?.brain.state !== "ok";
  $("#composerText").placeholder = design.status?.brain.state === "ok"
    ? (p.versions && p.versions.length ? "What should change?" : "Describe the part: what it is for, what it fits, sizes you know…")
    : design.status?.brain.sentence || "";
  loadModel(p, v);
}

// brAIn answers in Markdown. It is drawn as DOM nodes, never innerHTML: the
// text is a model's, and markup in it must stay text.
function mdInline(text) {
  const out = [];
  const re = /(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|\[[^\]]+\]\((https?:\/\/[^)\s]+)\))/g;
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("`")) out.push(el("code", {}, t.slice(1, -1)));
    else if (t.startsWith("**") || t.startsWith("__")) out.push(el("strong", {}, mdInline(t.slice(2, -2))));
    else if (t.startsWith("[")) {
      out.push(el("a", { href: m[2], target: "_blank", rel: "noopener noreferrer" }, t.slice(1, t.indexOf("]"))));
    } else out.push(el("em", {}, mdInline(t.slice(1, -1))));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function markdown(text) {
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  const blocks = [];
  let para = [];
  let list = null;
  const flush = () => {
    if (para.length) blocks.push(el("p", {}, mdInline(para.join(" "))));
    para = [];
  };
  const endList = () => { if (list) blocks.push(list); list = null; };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      flush(); endList();
      const code = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
      blocks.push(el("pre", {}, el("code", {}, code.join("\n"))));
      continue;
    }
    const head = line.match(/^\s*(#{1,6})\s+(.*)$/);
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const number = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (!line.trim()) { flush(); endList(); continue; }
    if (head) { flush(); endList(); blocks.push(el("p", { class: "mdh" }, el("strong", {}, mdInline(head[2])))); continue; }
    if (bullet || number) {
      flush();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) { endList(); list = el(tag, {}); }
      list.append(el("li", {}, mdInline((bullet || number)[1])));
      continue;
    }
    endList();
    para.push(line.trim());
  }
  flush(); endList();
  return el("div", { class: "md" }, blocks);
}

function nearBottom(box) {
  return box.scrollHeight - box.scrollTop - box.clientHeight < 40;
}

function renderMessages(p) {
  const box = $("#messages");
  const atBottom = nearBottom(box);
  box.replaceChildren(...(p.messages || []).map((m) => {
    const bubble = el("div", { class: `msg ${m.role}` },
      // A system note (a print's outcome) quotes Bambu Studio's own words,
      // whose setting names have underscores that Markdown would read as
      // italics and drop, so it is drawn as the words it is.
      m.role === "system" ? el("p", {}, m.text) : markdown(m.text));
    if (m.version) {
      bubble.append(el("button", { type: "button", class: "chip", onclick: () => { design.viewing = m.version; renderPart(); } },
        `Version ${m.version}`));
    }
    if (m.build) bubble.append(el("p", { class: "hint" }, m.build));
    if (m.questions && m.questions.length) {
      bubble.append(el("div", { class: "row wrap" }, m.questions.map((q) => el("button", {
        type: "button", class: "chip q", onclick: () => { $("#composerText").value = `${q} — `; $("#composerText").focus(); },
      }, q))));
    }
    return bubble;
  }));
  if (atBottom || busy(p)) box.scrollTop = box.scrollHeight;
  $("#toLatest").hidden = nearBottom(box);
}

function renderVersions(p) {
  const vs = p.versions || [];
  $("#versions").replaceChildren(...vs.map((v) => el("button", {
    type: "button", class: `chip ${v.n === design.viewing ? "on" : ""} ${v.ok ? "" : "bad"}`,
    title: v.summary || "", onclick: () => { design.viewing = v.n; renderPart(); },
  }, `v${v.n}${v.n === p.current ? " ●" : ""}`)));
  // One version is no choice: the row shows once there are two.
  $("#versions").hidden = vs.length < 2;
  const v = vs.find((x) => x.n === design.viewing);
  const info = $("#versionInfo");
  info.replaceChildren();
  // Everything about the version is one line under the view, and the rest
  // (what changed, the warnings, the dimensions, the other versions) opens
  // from it: the conversation keeps the room.
  const box = $("#partInfo");
  box.hidden = !v;
  if (!v) return;
  const warnings = (v.warnings || []).length;
  $("#partInfoLine").replaceChildren(
    el("b", {}, `v${v.n}${vs.length > 1 ? ` of ${vs.length}` : ""}`),
    v.n !== p.current ? " (not the current one)" : "",
    v.ok ? "" : " · did not build",
    v.size_mm ? ` · ${fmtSize(v.size_mm)}` : "",
    v.grams ? ` · ≈ ${v.grams} g` : "",
    warnings ? el("span", { class: "pill warn" }, el("i", { class: "dot" }), `${warnings} warning${warnings === 1 ? "" : "s"}`) : "");
  if (v.summary) info.append(el("p", {}, v.summary));
  if (v.warnings && v.warnings.length) info.append(el("ul", { class: "warnlist" }, v.warnings.map((w) => el("li", {}, w))));
  if (v.dims) info.append(el("p", {}, Object.entries(v.dims).map(([k, val]) => `${k}: ${val}`).join(" · ")));
  if (v.ok && v.n !== p.current) {
    info.append(el("button", { type: "button", disabled: busy(p), onclick: () => makeCurrent(v.n) }, `Keep working from v${v.n}`));
  }
}

async function makeCurrent(n) {
  try {
    const r = await api(`api/design/parts/${design.part.id}`, { json: { current: n } });
    design.part = r.part;
    renderPart();
  } catch (e) { toast(e.message, true); }
}

async function loadModel(p, v) {
  const holder = $("#viewer");
  const note = $("#viewerNote");
  const key = v && v.ok ? `${p.id}:${v.n}` : "";
  if (key === design.loadedKey) return;
  design.loadedKey = key;
  // A body hidden to look inside stays hidden in the next version, not in another part.
  if (design.bodiesOf !== p.id) { design.bodiesOf = p.id; $("#bodyList").replaceChildren(); }
  if (!key) {
    note.hidden = false;
    note.textContent = v ? "This version did not build." : "No version yet — describe the part to brAIn.";
    if (design.viewer) design.viewer.group.clear();
    $("#bodyList").replaceChildren();
    return;
  }
  if (!window.BambuViewer) {
    note.hidden = false;
    note.textContent = design.status && !design.status.viewer
      ? "The 3D view is not available in this image; download the 3MF to look at it."
      : "Loading the 3D view…";
    window.addEventListener("bambu-viewer-ready", () => { design.loadedKey = ""; renderPart(); }, { once: true });
    return;
  }
  note.hidden = true;
  if (!design.viewer) {
    design.viewer = new window.BambuViewer(holder);
    design.viewer.setInvertY(invertY());
    design.viewer.onMeasure = showMeasure;
  }
  // Each body in the colour it prints in: one the person chose from its
  // dot first, then the script's own COLORS, then the filament brAIn
  // suggested for the whole part (versions built before COLORS existed),
  // and only then the palette that tells bodies apart.
  const bodies = Object.keys((v.files && v.files.bodies) || {}).map((name) => ({
    name, url: `api/design/parts/${p.id}/file?v=${v.n}&path=${encodeURIComponent(v.files.bodies[name])}`,
    color: bodyColour(p, v, name), chosen: chosenColour(p, name) }));
  try {
    await design.viewer.load(bodies);
    renderBodies(bodies);
    for (const c of document.querySelectorAll("#bodyList .chip.body.off")) design.viewer.setVisible(c.dataset.body, false);
    design.viewer.setWireframe($("#wireBtn").getAttribute("aria-pressed") === "true");
    firstHelp();
    if (v.n === p.current) saveThumb(p);
  } catch (e) { note.hidden = false; note.textContent = `Could not show it: ${e.message}`; }
}

function chosenColour(p, name) {
  const row = (p.body_colours || {})[name];
  return (row && row.colour) || "";
}

function bodyColour(p, v, name) {
  return chosenColour(p, name) || (v.colors || {})[name] || (p.print_settings && p.print_settings.colour) || "";
}

// A key under the view: each body in its colour. Its name hides or shows it
// (how somebody looks inside a print-in-place part or at one colour); its
// dot changes the colour it prints in.
function renderBodies(bodies) {
  const box = $("#bodyList");
  const colourOf = window.bambuFilamentColour || (() => null);
  const named = bodies.filter((b) => b.color);
  design.bodies = bodies;
  if (bodies.length < 2 && !named.length) { box.replaceChildren(); return; }
  const hidden = new Set([...box.querySelectorAll(".chip.body.off")].map((c) => c.dataset.body));
  box.replaceChildren(...bodies.map((b) => {
    const off = hidden.has(b.name);
    const dot = el("button", { type: "button", class: "bodydot", "aria-label": `Change the colour of ${b.name}`,
      title: `Change the colour ${b.name} prints in`, disabled: Boolean(design.part && busy(design.part)) },
    el("i", { style: `background:${colourOf(b.color) || "transparent"}` }));
    const name = el("button", { type: "button", class: "bodyname", "aria-pressed": String(!off),
      title: `Hide or show ${b.name}` },
    b.color && !b.color.startsWith("#") ? `${b.name} · ${b.color}` : b.name);
    const chip = el("span", { class: `chip body${off ? " off" : ""}`, "data-body": b.name }, dot, name);
    dot.addEventListener("click", (e) => { e.stopPropagation(); openColours(b, dot); });
    name.addEventListener("click", () => {
      const on = name.getAttribute("aria-pressed") !== "true";
      name.setAttribute("aria-pressed", String(on));
      chip.classList.toggle("off", !on);
      if (design.viewer) design.viewer.setVisible(b.name, on);
    });
    return chip;
  }));
}

// The colour a body prints in, chosen from its dot: the AMS trays' colours
// first (the filament that is really loaded), then any colour. It is saved
// on the part: Print offers the tray closest to it, Open in Bambu Studio
// names it, and brAIn is told it on the next message.
function trayColours() {
  const out = new Map();
  for (const printer of (state.data && state.data.printers) || []) {
    for (const t of printer.ams || []) {
      const m = /^#?([0-9a-f]{6})/i.exec(String(t.colour || ""));
      if (!m) continue;
      const hex = `#${m[1].toUpperCase()}`;
      if (!out.has(hex)) out.set(hex, `${printer.name} ${trayName(t.slot)}: ${trayWords(t) || colourName(hex)}`);
    }
  }
  return out;
}

function closeColours() {
  $("#colourPop").hidden = true;
  design.colourFor = null;
}

function openColours(body, dot) {
  const pop = $("#colourPop");
  if (!pop.hidden && design.colourFor === body.name) { closeColours(); return; }
  design.colourFor = body.name;
  const p = design.part;
  const current = (window.bambuFilamentColour && window.bambuFilamentColour(body.color)) || "#cccccc";
  const swatches = [...trayColours()].map(([hex, words]) => {
    const b = el("button", { type: "button", class: "swatch", "data-colour": hex, title: words,
      "aria-label": words, style: `--c:${hex}` });
    b.addEventListener("click", () => chooseColour(body.name, hex));
    return b;
  });
  const pick = el("input", { type: "color", id: "colourPick", value: current.slice(0, 7), "aria-label": "Any colour" });
  pick.addEventListener("input", () => design.viewer && design.viewer.setColour(body.name, pick.value));
  pick.addEventListener("change", () => chooseColour(body.name, pick.value));
  const reset = el("button", { type: "button", id: "colourReset" }, "Back to brAIn's colour");
  reset.addEventListener("click", () => chooseColour(body.name, null));
  reset.hidden = !chosenColour(p, body.name);
  const close = el("button", { type: "button", id: "colourClose" }, "Close");
  close.addEventListener("click", closeColours);
  pop.replaceChildren(
    el("b", {}, `${body.name}'s colour`),
    el("p", {}, `What ${body.name} prints in: Print starts from the AMS tray closest to it, and brAIn is told on your next message.`),
    swatches.length ? el("div", { class: "swatches", role: "group", "aria-label": "Colours in the AMS" }, ...swatches)
      : el("p", { class: "hint" }, "No AMS trays to offer — pick any colour."),
    el("label", { class: "anycolour" }, pick, " Any colour"),
    el("div", { class: "row" }, reset, close));
  pop.hidden = false;
  const wrap = $("#viewerWrap").getBoundingClientRect();
  const d = dot.getBoundingClientRect();
  pop.style.left = `${Math.max(8, Math.min(d.left - wrap.left, wrap.width - pop.offsetWidth - 8))}px`;
  pop.style.top = `${Math.max(8, d.top - wrap.top - pop.offsetHeight - 8)}px`;
}

async function chooseColour(name, colour) {
  const p = design.part;
  if (!p) return;
  closeColours();
  if (colour) colour = colour.toUpperCase();
  try {
    const r = await api(`api/design/parts/${p.id}`, { json: { body_colours: { [name]: colour } } });
    design.part = r.part;
  } catch (e) { toast(e.message, true); }
  const v = (design.part.versions || []).find((x) => x.n === design.viewing) || {};
  const shown = bodyColour(design.part, v, name);
  if (design.viewer) design.viewer.setColour(name, shown || "#cccccc");
  renderBodies((design.bodies || []).map((b) => (b.name === name ? { ...b, color: shown, chosen: chosenColour(design.part, name) } : b)));
}

// -- Measure: what was picked, the last few, and Clear ----------------------
const SNAP_WORDS = { vertex: "corner", midpoint: "midpoint", centre: "face centre", edge: "edge", face: "face" };

function measureWords(m) {
  const parts = [`${m.distance.toFixed(2)} mm`];
  if (m.perpendicular != null) parts.push(`square to the face ${m.perpendicular.toFixed(2)} mm`);
  if (m.angle != null) parts.push(`angle ${m.angle.toFixed(1)}°`);
  return parts.join(" · ");
}

function showMeasure(m) {
  const out = $("#measureOut");
  const touch = (design.viewer && design.viewer._downType === "touch")
    || (window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
  if (!m) {
    out.textContent = design.viewer && design.viewer.measuring ? `${touch ? "Tap" : "Click"} two points on the part.` : "";
  } else if (m.first) {
    out.textContent = `First point on a ${SNAP_WORDS[m.kind] || "point"}. Pick the second.`;
  } else {
    out.replaceChildren(el("b", {}, measureWords(m)), " ",
      el("span", { class: "ax x" }, `ΔX ${m.dx.toFixed(2)}`), " ",
      el("span", { class: "ax y" }, `ΔY ${m.dy.toFixed(2)}`), " ",
      el("span", { class: "ax z" }, `ΔZ ${m.dz.toFixed(2)}`));
  }
  const history = (design.viewer && design.viewer.history) || [];
  $("#measureList").replaceChildren(...history.slice().reverse().map((h) => el("li", {},
    `${measureWords(h)} (${h.kinds.map((k) => SNAP_WORDS[k]).join(" to ")})`)));
  $("#measureClear").hidden = !history.length;
}

// Inverted is the default (a drag down raises the view); Settings turns it
// to Fusion 360's way round, and only that choice is remembered as "0".
function invertY() {
  try { return localStorage.getItem("bambu.invertY") !== "0"; } catch (_) { return true; }
}

// The controls, said once: the first time a part is shown on this browser
// the help opens by itself, and the ? brings it back.
function setHelp(open) {
  $("#viewHelp").hidden = !open;
  $("#viewHelpBtn").setAttribute("aria-expanded", String(open));
}

function firstHelp() {
  let seen = true;
  try { seen = localStorage.getItem("bambu.viewHelp") === "1"; } catch (_) { /* storage refused */ }
  if (seen) return;
  setHelp(true);
  try { localStorage.setItem("bambu.viewHelp", "1"); } catch (_) { /* storage refused */ }
}

(function orderHelp() {
  // The gestures for the device in hand come first; the other set stays,
  // because a laptop with a touch screen has both.
  const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  const pop = $("#viewHelp");
  const first = pop.querySelector(`[data-input="${touch ? "touch" : "mouse"}"]`);
  if (first) pop.prepend(first);
})();

$("#viewHelpBtn").addEventListener("click", (e) => {
  e.stopPropagation();
  setHelp($("#viewHelp").hidden);
});
document.addEventListener("pointerdown", (e) => {
  if (!$("#viewHelp").hidden && !e.target.closest("#viewHelp, #viewHelpBtn")) setHelp(false);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setHelp(false); });

async function saveThumb(p) {
  if (design.thumbFor === `${p.id}:${p.current}`) return;
  design.thumbFor = `${p.id}:${p.current}`;
  await new Promise((r) => setTimeout(r, 300));
  const blob = await design.viewer.snapshot();
  if (blob) fetch(`api/design/parts/${p.id}/thumb`, { method: "POST", body: blob }).catch(() => {});
}

async function send(e) {
  e.preventDefault();
  const box = $("#composerText");
  const text = box.value.trim();
  if (!text || !design.part) return;
  try {
    const r = await api(`api/design/parts/${design.part.id}/message`, { json: { text } });
    box.value = "";
    design.part = r.part;
    design.viewing = r.part.current;
    renderPart();
    pollPart();
  } catch (err) { toast(err.message, true); }
}

// --------------------------------------------------------------- print ---
// "#8671CB" → "purple": a tray read by the colour a person would call it,
// from the hue (what the eye names) and lightness/saturation, not the nearest
// of a few RGB points, which called a pale purple "grey". From red-orange to
// yellow the hue alone names only a strong colour: a weak one is beige when
// light and brown when dark.
function colourName(colour) {
  const m = /^#?([0-9a-f]{6})/i.exec(String(colour || ""));
  if (!m) return String(colour || "");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16) / 255);
  const hi = Math.max(r, g, b), lo = Math.min(r, g, b), d = hi - lo;
  const l = (hi + lo) / 2;
  const sat = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
  if (l < 0.12) return "black";
  if (l > 0.92) return "white";
  if (sat < 0.14) return l > 0.75 ? "silver" : "grey";
  let h = hi === r ? ((g - b) / d) % 6 : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  // Weak: little colour in it, and not because it is a pastel (a pale yellow).
  const weak = d < 0.35 && sat < 0.7;
  if (weak && h >= 15 && h < 70 && l >= 0.6) return "beige";
  if (weak && h >= 10 && h < 70 && l < 0.6) return "brown";
  if (h >= 10 && h < 40 && sat < 0.6 && l < 0.45) return "brown";
  if (h < 15 || h >= 345) return l > (weak ? 0.6 : 0.72) ? "pink" : "red";
  if (h < 40) return l < 0.4 ? "brown" : l > 0.8 ? "beige" : "orange";
  if (h < 55) return l < 0.3 ? "brown" : l < 0.5 ? "gold" : "yellow";
  if (h < 70) return "yellow";
  if (h < 165) return "green";
  if (h < 200) return "cyan";
  if (h < 245) return "blue";
  if (h < 290) return "purple";
  return l > 0.65 ? "pink" : "purple";
}

// A tray's label: the filament's own name ("PLA Basic" names a product line,
// not a colour) with the colour word beside it unless the name already says
// one; without a name, colour + type.
const COLOUR_WORDS = /\b(black|white|grey|gray|silver|red|orange|yellow|green|blue|cyan|purple|pink|brown|beige|gold)\b/i;
function trayWords(t) {
  const [mat, hue] = trayParts(t);
  if (t.name && t.name !== t.type) return hue ? `${mat} · ${hue}` : mat;
  return [hue, mat].filter(Boolean).join(" ");
}

// The same label as [material, colour], for a tray tile that gives each its
// own line; the colour is "" when the name already says one.
function trayParts(t) {
  const own = t.name && t.name !== t.type ? t.name : "";
  const named = t.colour ? colourName(t.colour).replace(/^./, (c) => c.toUpperCase()) : "";
  if (own) return [own, named && !COLOUR_WORDS.test(own) ? named : ""];
  return [filamentType(t.type), named];
}

// A tray's material as a person reads it. Bambu's type for its TPU made to
// feed through an AMS is "TPU-AMS"; the material is TPU. The printer's own
// type stays what profiles and prints are matched by: this is words only
// (the card has the same function).
function filamentType(type) {
  return String(type || "").replace(/-AMS$/i, "");
}

// Print offers three ways: brAIn does it all, the person does it here, or
// the person does it in Bambu Studio.
function openPrintChoice() {
  const ready = design.status?.brain.state === "ok";
  $("#pcAuto").disabled = !ready || busy(design.part);
  $("#pcAuto").title = ready ? "" : (design.status?.brain.sentence || "brAIn is not available.");
  $("#printChoice").showModal();
}

const AUTO_PRINT = "Print this part now. Pick the printer, the filament for each body and the "
  + "settings yourself, and ask me only if something critical is unknown.";

async function autoPrint() {
  $("#printChoice").close();
  if (design.viewing !== design.part.current) {
    toast(`brAIn prints the current version, v${design.part.current}.`);
  }
  try {
    const r = await api(`api/design/parts/${design.part.id}/message`, { json: { text: AUTO_PRINT } });
    design.part = r.part;
    renderPart();
    pollPart();
  } catch (err) { toast(err.message, true); }
}

async function openInStudio() {
  $("#printChoice").close();
  try {
    const r = await api(`api/design/parts/${design.part.id}/studio`, { json: { version: design.viewing } });
    show("studio");
    toast(`Opening it in Bambu Studio. ${r.note || ""}`.trim());
  } catch (err) { toast(err.message, true); }
}

async function openDesignPrint() {
  $("#printChoice").close();
  const printers = (state.data && state.data.printers) || [];
  if (!printers.length) { toast("Add a printer under Settings first.", true); return; }
  $("#dpPrinter").replaceChildren(...printers.map((p) => el("option", { value: p.id },
    `${p.name}${p.online ? "" : " (offline)"}`)));
  const s = design.part.print_settings || {};
  // The version on screen now is what this dialog prints, also when brAIn
  // finishes another while it is open.
  design.printing = design.viewing;
  try {
    buildOptions($("#dpOptions"), await optionCatalog(), s, { slice: true });
  } catch (e) { $("#dpOptions").replaceChildren(el("p", { class: "warn" }, e.message)); }
  $("#designPrint").showModal();
  await loadPlan();
}

async function loadPlan() {
  const printer = $("#dpPrinter").value;
  const trays = $("#dpTrays");
  trays.replaceChildren(el("legend", {}, "Filament"), el("p", { class: "hint" }, "Reading the printer…"));
  try {
    const plan = await api(`api/design/parts/${design.part.id}/plan?printer=${encodeURIComponent(printer)}&version=${design.printing}`);
    const s = plan.settings || {};
    $("#dpAdvice").textContent = [
      s.material || s.colour ? `brAIn suggests ${[s.colour, s.material].filter(Boolean).join(" ")}.` : "",
      s.why || ""].filter(Boolean).join(" ");
    $("#dpProfiles").textContent = plan.problem ? plan.problem
      : `Slicing with ${plan.machine} · ${plan.process} · ${plan.filament} (filament profile follows the tray you pick).`;
    const options = plan.trays.map((t) => el("label", { class: "check tray" },
      el("input", { type: "radio", name: "slot", value: String(t.slot), checked: t.slot === plan.recommended_slot, disabled: t.slot >= AMS_HT_SLOT }),
      el("i", { style: `background:${t.colour || "transparent"}` }),
      `${trayName(t.slot)}: ${filamentType(t.type)}${t.remaining != null ? ` · ${t.remaining}%` : ""}`,
      t.slot === plan.recommended_slot ? el("span", { class: "chip" }, "best match") : null));
    options.push(el("label", { class: "check tray" },
      el("input", { type: "radio", name: "slot", value: "external", checked: plan.recommended_slot == null }),
      `External spool${s.material ? ` (load ${[s.colour, s.material].filter(Boolean).join(" ")})` : ""}`));
    if (plan.bodies && plan.bodies.length > 1) {
      // A part in several bodies: a tray for each, starting from its colour.
      const rows = plan.bodies.map((b) => el("label", { class: "bodytray" },
        el("span", {}, el("i", { style: `background:${b.colour || "transparent"}` }), ` ${b.name}`),
        el("select", { name: `body:${b.name}` },
          ...plan.trays.map((t) => el("option", { value: String(t.slot), selected: t.slot === b.recommended_slot, disabled: t.slot >= AMS_HT_SLOT },
            `${trayName(t.slot)}: ${trayWords(t)}${t.remaining != null ? ` · ${t.remaining}%` : ""}`)),
          el("option", { value: "external", selected: b.recommended_slot == null || !plan.trays.length },
            "External spool"))));
      const missing = plan.bodies.filter((b) => b.recommended_slot == null)
        .map((b) => `${colourName(b.colour) || "its colour"} for ${b.name}`);
      trays.replaceChildren(el("legend", {}, "Filament for each body"), ...rows,
        missing.length ? el("p", { class: "warn" }, `Not loaded: ${missing.join(", ")}. Load it into the AMS, or pick another tray.`) : null,
        el("p", { class: "hint" }, "Bodies on different trays print in those colours; the external spool suits a one-colour print."));
      return;
    }
    trays.replaceChildren(el("legend", {}, "Filament"), ...options);
    if (plan.trays.length && plan.recommended_slot == null && s.material) {
      $("#dpAdvice").textContent += ` No ${s.material} is loaded in the AMS — load it, or pick another tray.`;
    }
  } catch (e) { trays.replaceChildren(el("legend", {}, "Filament"), el("p", { class: "warn" }, e.message)); }
}

async function submitDesignPrint(e) {
  if (e.submitter && e.submitter.value !== "go") return;
  const f = new FormData(e.target);
  const chosen = readOptions(e.target);
  const settings = { ...chosen.settings, ...chosen.start };
  // The dialog is the whole answer: a field emptied or a box unticked here
  // takes back what brAIn had set, which the panel would otherwise fill in.
  const own = design.part.print_settings || {};
  for (const o of [...OPTION_CATALOG.start, ...OPTION_CATALOG.slice]) {
    const shown = e.target.elements[`s:${o.key}`] || e.target.elements[`o:${o.key}`];
    if (shown && !(o.key in settings)) settings[o.key] = o.kind === "bool" && o.key in own ? false : null;
  }
  const slot = f.get("slot");
  const slots = {};
  for (const [key, value] of f.entries()) {
    if (key.startsWith("body:")) slots[key.slice(5)] = value === "external" ? "external" : Number(value);
  }
  try {
    await api(`api/design/parts/${design.part.id}/print`, { json: {
      printer: f.get("printer"), version: design.printing, print_settings: settings,
      ...(Object.keys(slots).length ? { slots }
        : { slot: slot === "external" || slot == null ? "external" : Number(slot) }),
      timelapse: Boolean(chosen.start.timelapse) } });
    toast("Slicing and sending it to the printer — follow it on the Printers tab.");
    pollPart();
  } catch (err) { toast(err.message, true); }
}

async function rename() {
  const name = $("#partName").value.trim();
  if (!design.part || !name || name === design.part.name) return;
  try {
    design.part = (await api(`api/design/parts/${design.part.id}`, { json: { name } })).part;
    designStatus();
  } catch (e) { toast(e.message, true); }
}

async function removePart() {
  if (!design.part || !confirm(`Delete ${design.part.name} and every version of it?`)) return;
  try {
    await api(`api/design/parts/${design.part.id}`, { method: "DELETE" });
    closePart();
  } catch (e) { toast(e.message, true); }
}

$("#newPart").addEventListener("click", newPart);
$("#partBack").addEventListener("click", closePart);
$("#composer").addEventListener("submit", send);
$("#composerText").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); }
});
$("#partName").addEventListener("change", rename);
$("#partDelete").addEventListener("click", removePart);
// On a phone the body pills ride in the view tools' row (one scrolling row,
// not two), so the conversation under the view keeps the height.
const narrow = window.matchMedia("(max-width: 900px)");
function placeBodies() {
  const tools = document.querySelector(".viewtools");
  const list = $("#bodyList");
  if (narrow.matches && list.parentElement !== tools) tools.append(list);
  else if (!narrow.matches && list.parentElement === tools) tools.after(list);
}
placeBodies();
narrow.addEventListener("change", placeBodies);
// The message box starts one line tall and grows with what is typed.
function fitComposer() {
  const box = $("#composerText");
  box.style.height = "auto";
  box.style.height = `${Math.min(160, box.scrollHeight + 2)}px`;
}
$("#composerText").addEventListener("input", fitComposer);
$("#composer").addEventListener("submit", () => setTimeout(fitComposer, 0));
// The version's details stay as they were left, on this browser.
try { $("#partInfo").open = localStorage.getItem("bambu.partInfo") === "1"; } catch (_) { /* storage refused */ }
$("#partInfo").addEventListener("toggle", (e) => {
  try { localStorage.setItem("bambu.partInfo", e.currentTarget.open ? "1" : "0"); } catch (_) { /* storage refused */ }
});
// The conversation scrolls inside itself; ↓ Latest is there whenever the
// newest message is out of sight.
$("#messages").addEventListener("scroll", () => { $("#toLatest").hidden = nearBottom($("#messages")); }, { passive: true });
$("#toLatest").addEventListener("click", () => {
  const box = $("#messages");
  box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
});
// On a phone ▾ folds the 3D view away for a long conversation, and back.
$("#stageToggle").addEventListener("click", (e) => {
  const shown = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", String(shown));
  e.currentTarget.setAttribute("aria-label", shown ? "Hide the 3D view" : "Show the 3D view");
  $("#partView").classList.toggle("noview", !shown);
  if (shown && design.viewer && design.viewer.resize) design.viewer.resize();
});
$("#partPrint").addEventListener("click", openPrintChoice);
$("#pcAuto").addEventListener("click", autoPrint);
$("#pcManual").addEventListener("click", openDesignPrint);
$("#pcStudio").addEventListener("click", openInStudio);
$("#pcCancel").addEventListener("click", () => $("#printChoice").close());
$("#dpPrinter").addEventListener("change", loadPlan);
$("#designPrintForm").addEventListener("submit", submitDesignPrint);
$("#dpCancel").addEventListener("click", () => $("#designPrint").close());
document.querySelectorAll("[data-view3d]").forEach((b) => b.addEventListener("click", () => design.viewer && design.viewer.view(b.dataset.view3d)));
// Full screen for the view and its tools (Escape, or the same button, to
// leave); app.js's fullScreen falls back to filling the window when an
// ingress frame refuses the Fullscreen API.
$("#viewFull").addEventListener("click", () => fullScreen($("#viewerWrap"), (on) => {
  $("#viewFull").setAttribute("aria-pressed", String(on));
  $("#viewFull").textContent = on ? "‹ Leave full screen" : "Full screen";
}));
$("#measureBtn").addEventListener("click", (e) => {
  const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", String(on));
  if (design.viewer) design.viewer.setMeasuring(on);
  const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  $("#measureOut").textContent = on ? `${touch ? "Tap" : "Click"} two points on the part; it snaps to corners, edges and faces.` : "";
});
$("#measureClear").addEventListener("click", () => {
  if (design.viewer) design.viewer.clearMeasure(true);
});
$("#invertY").checked = invertY();
$("#invertY").addEventListener("change", (e) => {
  try { localStorage.setItem("bambu.invertY", e.target.checked ? "1" : "0"); } catch (_) { /* storage refused */ }
  if (design.viewer) design.viewer.setInvertY(e.target.checked);
});
document.addEventListener("pointerdown", (e) => {
  if (!$("#colourPop").hidden && !e.target.closest("#colourPop, .bodydot")) closeColours();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#colourPop").hidden) closeColours(); });
$("#wireBtn").addEventListener("click", (e) => {
  const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", String(on));
  if (design.viewer) design.viewer.setWireframe(on);
});
// The 3D view is a module; it loads only when there is a part to show, and
// a panel without the vendored three.js simply never gets one.
if (!document.querySelector('script[src="viewer.js"]')) {
  const s = document.createElement("script");
  s.type = "module";
  s.src = "viewer.js";
  document.head.append(s);
}
designStatus();
setInterval(() => { if (!design.part) designStatus(); }, 15000);
