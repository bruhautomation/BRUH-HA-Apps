/* BRUH Twinkly — the page.
 *
 * Every URL is relative: ingress serves this under /api/hassio_ingress/<token>/.
 * The server is the one place a look becomes frames (effects.py); this page
 * only draws the frames it is sent, so the preview is what the tree plays.
 */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const el = (tag, attrs = {}, ...kids) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "style") node.setAttribute("style", v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
};

function possessive(name) { return /s$/i.test(name) ? name + "'" : name + "'s"; }

async function api(path, opts = {}) {
  const init = { method: opts.method || (opts.body ? "POST" : "GET"), headers: {} };
  if (opts.body !== undefined) {
    init.body = JSON.stringify(opts.body);
    init.headers["Content-Type"] = "application/json";
  }
  if (opts.keepalive) init.keepalive = true;
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty */ }
  if (!res.ok) {
    const err = new Error((data && data.error) || `The add-on answered ${res.status}.`);
    err.data = data;
    throw err;
  }
  return data;
}

const S = {
  state: null,
  tree: localStorage.getItem("twinkly.tree") || "",
  tab: "looks",
  thumbs: {},
  thumbShape: null,
  shapes: {},
  openVersions: new Set(),  // the groups of versions somebody opened (My looks)
  busyLook: "",
  draft: null,
  preview: null,     // {frames:Uint8Array, n, fps, count}
  cycle: null,       // {of, seconds}: how long one change takes in that preview
  live: false,       // something from this page is streaming to the tree
  liveLook: "",      // ...and it is this saved look, tried from the Looks tab
  liveBefore: "",    // what the tree was playing before the look was tried
  scanTimer: null,
};

// A look's line names these by their names here (`_WHITES` in captions.py):
// change one and change the other.
const WHITES = [
  { name: "Candle", hex: "#FF9227", k: "2200 K" },
  { name: "Warm", hex: "#FFA055", k: "2700 K" },
  { name: "Soft", hex: "#FFB16E", k: "3000 K" },
  { name: "Neutral", hex: "#FFCEA6", k: "4000 K" },
  { name: "Cool", hex: "#FFE4CE", k: "5000 K" },
];
const PALETTES = [
  { name: "Classic", colors: ["#E5262B", "#1FA84F", "#2457D6", "#FF9F1C", "#F2C200"] },
  { name: "Vintage", colors: ["#D8342C", "#2E8B57", "#3A5FCD", "#FF8C1A", "#E0609A"] },
  { name: "Red & green", colors: ["#E5262B", "#1FA84F"] },
  { name: "Red & white", colors: ["#E5262B", "#FFB16E"] },
  { name: "Gold", colors: ["#FF8A1F", "#FFA055", "#FFC46B"] },
  { name: "Icy", colors: ["#CFE6FF", "#FFFFFF", "#8FBFFF"] },
  { name: "Blue & white", colors: ["#2457D6", "#FFE4CE"] },
  { name: "Aurora", colors: ["#16C79A", "#1E90FF", "#7B2FF7", "#13A10E"] },
];
const ACCENTS = [
  { name: "Warm glint", hex: "#FFF4E6" },
  { name: "Bright white", hex: "#FFFFFF" },
  { name: "Icy", hex: "#DDEBFF" },
  { name: "Gold", hex: "#FFD27A" },
];
const SETTINGS = ["style", "colors", "arrange", "speed", "strength", "density", "accent", "brightness", "seed"];
// A described look (style "composed", written as layers, usually by brAIn)
// also carries these; the editor keeps them as they are and never edits them.
const DESCRIBED = ["layers", "loop"];

/* -- small helpers ------------------------------------------------------- */

function currentTree() {
  const trees = (S.state && S.state.trees) || [];
  return trees.find((t) => t.id === S.tree) || trees[0] || null;
}
function lookById(id) {
  return ((S.state && S.state.looks) || []).find((l) => l.id === id) || null;
}
// A colour dot on a chip. One close to the chip's own background (a white
// on the light theme, a near black on the dark) would vanish into it, so it
// gets an edge; the check is redone when the theme changes.
function luminance(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex).trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [16, 8, 0].map((shift) => {
    const c = ((n >> shift) & 255) / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  }).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
}
function edgeDot(dot) {
  const a = luminance(dot.dataset.hex);
  const b = luminance(getComputedStyle(document.documentElement).getPropertyValue("--panel"));
  const ratio = a === null || b === null ? 99 : (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  dot.classList.toggle("edge", ratio < 1.5);
}
function colorDot(hex) {
  const dot = el("i", { style: `background:${hex}`, "data-hex": hex });
  edgeDot(dot);
  return dot;
}
try {
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => $$(".dots i[data-hex]").forEach(edgeDot));
} catch (_) { /* an old browser keeps the edges it was drawn with */ }

function periodSeconds(speed) { return 24 * Math.pow(0.68, speed - 1); }
function secs(value) {
  if (value >= 10) return `${Math.round(value)} s`;
  return `${value.toFixed(1).replace(/\.0$/, "")} s`;
}
function debounce(fn, ms) {
  let t = 0;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

let toastTimer = 0;
function toast(text, { bad = false, progress = null, stay = false } = {}) {
  const box = $("#toast");
  $("#toastText").textContent = text;
  box.classList.toggle("bad", bad);
  $("#toastBarWrap").hidden = progress === null;
  if (progress !== null) $("#toastBar").style.width = `${Math.round(progress * 100)}%`;
  box.hidden = false;
  clearTimeout(toastTimer);
  if (!stay) toastTimer = setTimeout(() => { box.hidden = true; }, bad ? 7000 : 3500);
}

// Not a submit button: Enter in a box would press it, being the first one.
$("#dialogCancel").addEventListener("click", () => $("#dialog").close("cancel"));
function ask({ title, body, go = "OK", cancel = "Cancel", danger = false, input = null }) {
  const dlg = $("#dialog");
  $("#dialogTitle").textContent = title;
  const holder = $("#dialogBody");
  holder.replaceChildren(...(Array.isArray(body) ? body : [body]).map((b) => (b instanceof Node ? b : el("p", { text: b }))));
  let field = null;
  if (input) {
    field = el("input", { type: "text", value: input.value || "", maxlength: "40", "aria-label": input.label || title });
    holder.append(field);
  }
  $("#dialogGo").textContent = go;
  $("#dialogGo").className = `btn ${danger ? "danger" : "primary"}`;
  $("#dialogCancel").textContent = cancel;
  dlg.returnValue = "";
  dlg.showModal();
  if (field) { field.focus(); field.select(); }
  return new Promise((resolve) => {
    dlg.addEventListener("close", () => {
      if (dlg.returnValue !== "go") resolve(null);
      else resolve(field ? field.value.trim() : true);
    }, { once: true });
  });
}

/* -- state ---------------------------------------------------------------- */

async function refresh(force = false) {
  try {
    S.state = await api(`api/state${force ? "?force=1" : ""}`);
  } catch (err) {
    toast(err.message, { bad: true });
    return;
  }
  const trees = S.state.trees;
  if (trees.length && !trees.some((t) => t.id === S.tree)) S.tree = trees[0].id;
  $("#askBrain").hidden = !S.state.brain;
  renderNow();
  renderLooks();
  if (S.tab === "lights") renderLights();
  if (S.state.scan && S.state.scan.running) watchScan();
}

/* -- now bar ---------------------------------------------------------------- */

function renderNow() {
  const trees = S.state.trees;
  $("#welcome").hidden = trees.length > 0;
  $("#nowbar").hidden = trees.length === 0;
  if (!trees.length) return;
  const tree = currentTree();
  const pick = $("#treePick");
  $("#treePickWrap").hidden = trees.length < 2;
  if (pick.options.length !== trees.length || [...pick.options].some((o, i) => o.value !== trees[i].id || o.textContent !== trees[i].name)) {
    pick.replaceChildren(...trees.map((t) => el("option", { value: t.id, text: t.name })));
  }
  pick.value = tree.id;
  $("#nowTree").replaceChildren(
    el("span", { class: `status-dot ${!tree.online ? "down" : tree.mode === "off" ? "off" : ""}` }),
    trees.length < 2 ? tree.name : "");
  const what = $("#nowWhat");
  if (!tree.online) {
    what.replaceChildren(`Not answering at ${tree.host}. Check its plug and its Wi-Fi. If its address changed, press Find my lights.`);
  } else if (tree.mode === "off") {
    what.replaceChildren("Off");
  } else if (S.liveLook && (tree.mode === "rt" || liveBusy) && lookById(S.liveLook)) {
    what.replaceChildren("Trying ", el("b", { text: lookById(S.liveLook).name }));
  } else if (tree.playing) {
    what.replaceChildren("Playing ", el("b", { text: tree.playing.name }));
  } else {
    what.replaceChildren("On");
  }
  const power = $("#power");
  power.checked = tree.online && tree.mode !== "off";
  power.disabled = !tree.online;
  const b = $("#brightness");
  if (document.activeElement !== b && typeof tree.brightness === "number") {
    b.value = Math.max(1, tree.brightness);
    $("#brightnessVal").textContent = `${tree.brightness}%`;
  }
  b.disabled = !tree.online;
}

$("#treePick").addEventListener("change", (e) => {
  const chosen = e.target.value;
  stopLive();  // on the set it runs on, so before S.tree changes
  S.tree = chosen;
  localStorage.setItem("twinkly.tree", S.tree);
  renderNow();
  renderLooks();
  if (S.tab === "create") { loadShape().then(renderPreview); }
});

$("#power").addEventListener("change", async (e) => {
  const tree = currentTree();
  if (!tree) return;
  dropLive();  // the add-on stops a running preview itself when the power changes
  await runJob(api(`api/trees/${tree.id}/power`, { body: { on: e.target.checked } }));
});

const sendBrightness = debounce(async (value) => {
  const tree = currentTree();
  if (!tree) return;
  try { await api(`api/trees/${tree.id}/brightness`, { body: { value } }); }
  catch (err) { toast(err.message, { bad: true }); }
}, 250);
$("#brightness").addEventListener("input", (e) => {
  $("#brightnessVal").textContent = `${e.target.value}%`;
  sendBrightness(Number(e.target.value));
});

/* -- jobs ---------------------------------------------------------------------- */

async function runJob(started, { lookId = "", retry = null } = {}) {
  let job;
  try { job = await started; } catch (err) { toast(err.message, { bad: true }); return null; }
  S.busyLook = lookId;
  renderLooks();
  toast(job.message || "Working…", { progress: job.progress || 0.05, stay: true });
  while (job.state === "running") {
    await new Promise((r) => setTimeout(r, 600));
    try { job = await api(`api/jobs/${job.id}`); } catch (err) { break; }
    if (job.state === "running") toast(job.message, { progress: Math.max(0.05, job.progress || 0), stay: true });
  }
  S.busyLook = "";
  if (job.state === "done") {
    toast(job.message);
  } else if (job.needs_room && retry) {
    $("#toast").hidden = true;
    const ok = await ask({
      title: "Your lights' memory is full",
      body: [
        "A Twinkly keeps a limited number of looks in its own memory.",
        "BRUH Twinkly can manage that for you: when a new look does not fit, it clears the memory, writes the new look, then writes back the looks you keep.",
        "This also removes effects you added with the Twinkly app.",
      ],
      go: "Manage memory for me",
    });
    if (ok) return runJob(retry(), { lookId });
  } else {
    toast(job.message || "That did not work.", { bad: true });
  }
  await refresh(true);
  return job;
}

async function playLook(lookId) {
  const tree = currentTree();
  if (!tree) { toast("Add your Twinkly first.", { bad: true }); return; }
  // Writing a look stops a preview on the add-on's side, without first
  // putting the old look back; if the write fails, the add-on puts it back.
  if (liveBusy) await liveBusy;
  dropLive();
  const start = (manage = false) => api(`api/trees/${tree.id}/play`, { body: { look: lookId, manage_memory: manage } });
  return runJob(start(), { lookId, retry: () => start(true) });
}

/* -- looks ------------------------------------------------------------------- */

let looksSig = "";
function renderLooks(force = false) {
  const holder = $("#lookSections");
  const looks = S.state.looks;
  const tree = currentTree();
  const playing = tree && tree.mode !== "off" && tree.playing ? tree.playing.look : null;
  // Redrawn only when something on it changed: the poll runs every few
  // seconds, and a redraw restarts every card's animation.
  const stored = new Set(((tree && tree.memory && tree.memory.movies) || []).map((m) => m.look).filter(Boolean));
  const sig = JSON.stringify([looks.map((l) => [l.id, l.name, l.blurb, l.style, l.motion, l.version_of, l.same_as, l.lead, l.about]),
    playing, S.busyLook, S.liveLook, Object.keys(S.thumbs).length, [...stored].sort(), [...S.openVersions]]);
  if (!force && sig === looksSig) return;
  looksSig = sig;
  const sections = [];
  const jumps = [];
  // A person's own looks first: they are the ones they come back for.
  const cats = [...S.state.categories].sort((a, b) => (b.id === "mine") - (a.id === "mine"));
  for (const cat of cats) {
    const inCat = looks.filter((l) => (cat.id === "mine" ? !l.preset : l.preset && l.category === cat.id));
    if (!inCat.length) continue;
    const section = el("section", { class: "section", id: `looks-${cat.id}` },
      el("div", { class: "section-head" }, el("h3", { text: cat.label }),
        el("span", { class: "count", text: String(inCat.length) })),
      el("div", { class: "grid" }, groupVersions(inCat).map((entry) => (entry.versions
        ? versionsCard(entry, playing, stored)
        : lookCard(entry, entry.id === playing && !S.liveLook)))));
    sections.push(section);
    jumps.push(el("button", {
      class: "chip", type: "button",
      onclick: () => section.scrollIntoView({ behavior: "smooth", block: "start" }),
    }, cat.label, el("span", { class: "count", text: String(inCat.length) })));
  }
  holder.replaceChildren(...sections);
  $("#lookJumps").replaceChildren(...jumps);
  observeThumbs();
}

// A browser leaves a button where it is when the keyboard reaches it and any of
// it is on screen, though the rest is cut at the end of the line or under the
// top bar, so it is moved here. Not for a tap, which it would slide out from
// under, nor when the window gets its focus back (no relatedTarget), which
// would pull the page away from the section it was sent to.
$("#lookJumps").addEventListener("focusin", (e) => {
  if (e.relatedTarget && e.target.matches(":focus-visible")) e.target.scrollIntoView({ block: "nearest", inline: "nearest" });
});

/* The numbered versions of one look are one entry, where the newest of them
 * was. Which looks those are is the server's answer (`version_of`). */
function groupVersions(looks) {
  const groups = new Map();
  const out = [];
  for (const look of looks) {
    if (!look.version_of) { out.push(look); continue; }
    let group = groups.get(look.version_of);
    if (!group) {
      group = { name: look.version_of, versions: [] };
      groups.set(look.version_of, group);
      out.push(group);
    }
    group.versions.push(look);
  }
  return out;
}

function versionsCard({ name, versions }, playing, stored) {
  const open = S.openVersions.has(name);
  const trying = versions.find((l) => l.id === S.liveLook);
  const on = S.liveLook ? null : versions.find((l) => l.id === playing);
  const kept = versions.filter((l) => stored.has(l.id) && l !== on);
  const copies = versions.filter((l) => l.same_as).length;
  const says = [
    trying ? el("span", { class: "vs-now azure", text: `Trying ${trying.name}` }) : null,
    on ? el("span", { class: "vs-now gold", text: `Playing ${on.name}` }) : null,
    kept.length ? el("span", { class: "look-blurb", text: `${on ? "Also on" : "On"} your lights: ${kept.length < 3 ? kept.map((l) => l.name).join(" and ") : plural(kept.length, "version")}` }) : null,
  ];
  const toggle = () => {
    if (open) S.openVersions.delete(name); else S.openVersions.add(name);
    renderLooks();
    const again = $$(".vs-toggle").find((b) => b.dataset.of === name);
    if (again) again.focus({ preventScroll: true });
  };
  const words = el("span", { class: "look-body" },
    el("span", { class: "look-name", text: name }),
    el("span", { class: "look-blurb", text: plural(versions.length, "version") + (copies ? `, ${copies} ${copies === 1 ? "a copy" : "copies"}` : "") }),
    says);
  const face = trying || on || versions[0];
  const head = el("button", { class: "look-play vs-toggle", type: "button", "data-of": name, "aria-expanded": String(open), onclick: toggle },
    open ? null : el("canvas", { class: "thumb", "data-look": face.id, width: "240", height: "180" }),
    words,
    el("span", { class: "vs-more", text: open ? "Hide versions" : "Show versions" }));
  if (!open) {
    return el("article", { class: `look versions${on ? " playing" : ""}${trying ? " trying" : ""}` }, head,
      versions.some((l) => l.id === S.busyLook) ? el("div", { class: "busy", text: "Writing to your tree…" }) : null);
  }
  return el("article", { class: "look versions open" }, head,
    el("div", { class: "grid" }, versions.map((l) => lookCard(l, l === on, stored.has(l.id)))));
}

/* A copy draws exactly what the look it copies draws, so where the copy was
 * kept on a set of lights the other is kept there instead. */
async function removeCopy(look) {
  const other = lookById(look.same_as);
  if (!other) return;
  const ok = await ask({
    title: `Remove ${look.name}?`,
    body: `It is the same as ${other.name}, which stays. Nothing changes on your lights.`,
    go: "Remove", danger: true,
  });
  if (!ok) return;
  if (S.liveLook === look.id) stopLive();
  try {
    for (const t of S.state.trees) {
      const ids = keptOn(t).map((l) => l.id);
      if (!ids.includes(look.id)) continue;
      const lineup = [...new Set(ids.map((id) => (id === look.id ? other.id : id)))];
      await api(`api/trees/${t.id}/settings`, { body: { lineup } });
    }
    await api(`api/looks/${encodeURIComponent(look.id)}`, { method: "DELETE" });
    if (S.draft && S.draft.id === look.id) S.draft = null;
    toast(`Removed ${look.name}.`);
  } catch (err) { toast(err.message, { bad: true }); }
  await refresh();
}

function lookCard(look, isPlaying, isStored = false) {
  const canvas = el("canvas", { class: "thumb", "data-look": look.id, width: "240", height: "180" });
  const trying = S.liveLook === look.id;
  const card = el("article", { class: `look${isPlaying ? " playing" : ""}${trying ? " trying" : ""}` },
    el("button", {
      class: "look-play", "aria-label": `Try ${look.name} on your tree`, "aria-pressed": String(trying),
      onclick: () => tryLook(look.id),
    },
      canvas,
      el("div", { class: "look-body" },
        el("span", { class: "look-name", text: look.name }),
        look.lead ? el("span", { class: "look-lead", text: look.lead }) : null,
        el("span", { class: "look-blurb", text: (look.lead && look.about) || look.blurb || "" }))),
    el("div", { class: "look-foot" },
      trying ? el("span", { class: "badge azure", text: "Trying" })
        : isPlaying ? el("span", { class: "badge gold", text: "Playing" })
          : isStored ? el("span", { class: "badge ok", text: "On your lights" })
          : styleLabel(look) ? el("span", { class: "badge", text: styleLabel(look) }) : el("span"),
      el("button", { class: "btn small ghost", onclick: () => editLook(look) }, "Edit"),
      look.same_as ? el("button", { class: "btn small remove-copy", type: "button", "aria-label": `Remove ${look.name}, a copy`, onclick: () => removeCopy(look) }, "Remove copy") : null),
    S.busyLook === look.id ? el("div", { class: "busy", text: "Writing to your tree…" }) : null);
  return card;
}

/* A look's tag is the name of a style on Create. For a described look the
 * server picks the style most of its tree looks like, never "Described". */
function styleLabel(look) {
  if (look.style === "composed") return look.motion || "";
  const st = (S.state.styles || []).find((s) => s.id === look.style);
  return st ? st.label : look.style;
}

async function loadThumbs() {
  try {
    const data = await api("api/thumbs");
    S.thumbShape = data.shape;
    for (const [id, t] of Object.entries(data.thumbs)) {
      S.thumbs[id] = { fps: t.fps, bytes: b64(t.data), n: data.leds };
    }
  } catch (err) { /* cards stay dark; the looks still work */ }
}
function b64(text) {
  const bin = atob(text);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

const visibleThumbs = new Set();
const thumbObserver = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (e.isIntersecting) visibleThumbs.add(e.target); else visibleThumbs.delete(e.target);
  }
}, { rootMargin: "120px" });
function observeThumbs() {
  visibleThumbs.clear();
  thumbObserver.disconnect();
  for (const c of $$("canvas.thumb")) thumbObserver.observe(c);
}

/* -- drawing a tree ---------------------------------------------------------- */

function cone(n) {
  const pts = [];
  const turns = Math.max(6, n / 36);
  for (let i = 0; i < n; i++) {
    const h = i / Math.max(1, n - 1);
    const a = (2 * Math.PI * turns * h) % (2 * Math.PI);
    const r = 0.48 * (1 - h) + 0.03;
    pts.push([r * Math.cos(a), h * 2 - 1, r * Math.sin(a)]);
  }
  return pts;
}

function drawTree(ctx, w, h, pts, bytes, frame, n, angle, opts = {}) {
  const dpr = opts.dpr || 1;
  ctx.globalCompositeOperation = "source-over";
  ctx.clearRect(0, 0, w, h);
  const scale = Math.min(h * 0.43, w * 0.8);
  const cx = w / 2;
  const cy = h * 0.5;
  // A faint tree behind the bulbs, so a sparse string still reads as a tree.
  if (opts.silhouette !== false) {
    const g = ctx.createLinearGradient(0, cy - scale, 0, cy + scale);
    g.addColorStop(0, "rgba(22, 52, 38, 0.30)");
    g.addColorStop(1, "rgba(12, 32, 24, 0.55)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.moveTo(cx, cy - scale * 1.02);
    ctx.lineTo(cx + scale * 0.56, cy + scale * 0.96);
    ctx.lineTo(cx - scale * 0.56, cy + scale * 0.96);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "rgba(40, 28, 20, 0.6)";
    ctx.fillRect(cx - scale * 0.05, cy + scale * 0.96, scale * 0.1, scale * 0.08);
  }
  const cos = Math.cos(angle), sin = Math.sin(angle);
  const order = new Array(pts.length);
  for (let i = 0; i < pts.length; i++) {
    const [x, y, z] = pts[i];
    order[i] = [i, x * cos - z * sin, y, x * sin + z * cos];
  }
  order.sort((a, b) => a[3] - b[3]);
  const base = (opts.bulb || 2.2) * dpr;
  const offset = frame * n * 3;
  ctx.globalCompositeOperation = "lighter";
  for (const [i, x, y, z] of order) {
    const o = offset + i * 3;
    const r = bytes[o], gr = bytes[o + 1], b = bytes[o + 2];
    if (b === undefined) continue;
    const lum = (0.3 * r + 0.55 * gr + 0.15 * b) / 255;
    if (lum < 0.01) continue;
    const depth = Math.min(1, Math.max(0, (z + 0.55) / 1.1));
    const px = cx + x * scale;
    const py = cy - y * scale;
    const size = base * (0.7 + 0.55 * depth);
    const alpha = 0.3 + 0.7 * depth;
    const glow = size * (opts.glow || 5);
    const grad = ctx.createRadialGradient(px, py, 0, px, py, glow);
    grad.addColorStop(0, `rgba(${r},${gr},${b},${(0.42 * alpha * Math.min(1, lum * 1.6)).toFixed(3)})`);
    grad.addColorStop(1, `rgba(${r},${gr},${b},0)`);
    ctx.fillStyle = grad;
    ctx.fillRect(px - glow, py - glow, glow * 2, glow * 2);
    // A hot centre, nudged toward white as real bulbs are.
    const hr = Math.round(r + (255 - r) * 0.35 * lum), hg = Math.round(gr + (255 - gr) * 0.35 * lum),
      hb = Math.round(b + (255 - b) * 0.35 * lum);
    ctx.fillStyle = `rgba(${hr},${hg},${hb},${alpha.toFixed(3)})`;
    ctx.beginPath();
    ctx.arc(px, py, size, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalCompositeOperation = "source-over";
}

/* -- the editor ---------------------------------------------------------------- */

function settingsOf(look) {
  const out = {};
  for (const k of SETTINGS) out[k] = Array.isArray(look[k]) ? [...look[k]] : look[k];
  if (look.style === "composed") for (const k of DESCRIBED) out[k] = look[k];
  return out;
}

function editLook(look) {
  const own = look && !look.preset;
  S.draft = {
    ...settingsOf(look),
    id: own ? look.id : "",
    from: look.preset ? look.name : "",
    name: own ? look.name : unusedName(`My ${look.name}`),
  };
  switchTab("create");
}

function newDraft() {
  const start = lookById("warm-twinkle") || S.state.looks[0];
  S.draft = { ...settingsOf(start), id: "", from: "", name: unusedName("My look") };
}

// A new design starts with a name no look has and no light's memory carries
// (an older or deleted look is still stored under its name), so it is never
// mistaken for one already saved or on the lights. The server does the same.
function unusedName(base) {
  const taken = new Set(S.state.looks.map((l) => l.name.toLowerCase()));
  for (const t of S.state.trees || []) {
    for (const m of (t.memory && t.memory.movies) || []) taken.add((m.stored_name || m.name).toLowerCase());
  }
  if (!taken.has(base.toLowerCase())) return base;
  for (let n = 2; ; n++) {
    const tail = ` ${n}`;
    const name = base.slice(0, 40 - tail.length).trimEnd() + tail;
    if (!taken.has(name.toLowerCase())) return name;
  }
}

// The look, other than the one being edited, that already has this name.
function lookNamed(name, exceptId) {
  const low = name.trim().replace(/\s+/g, " ").toLowerCase();
  if (!low) return null;
  return S.state.looks.find((l) => l.id !== exceptId && l.name.toLowerCase() === low) || null;
}

function nameNote() {
  const d = S.draft;
  const same = lookNamed(d.name, d.id);
  let note = d.id ? "Editing your look. Save keeps the changes."
    : d.from ? `Starting from ${d.from}. Saving makes it your own; the original stays as it is.` : "";
  // A new look never takes a name (the server numbers it); a saved look keeps
  // what is typed, and asking for that name gets the person's own look.
  if (same && same.preset) {
    note = d.id ? `${same.name} is also a built-in look's name. Asking for ${same.name} by name gets this one.`
      : `${same.name} is a built-in look's name. Saving names this one ${unusedName(same.name)}.`;
  }
  else if (same && d.id) note = `Another of your looks is called ${same.name}. Choose a different name.`;
  else if (same) note = `You already have a look called ${same.name}. Saving replaces it with this one.`;
  const holder = $("#editingNote");
  holder.textContent = note;
  holder.classList.toggle("warn", !!same);
}

function renderEditor() {
  if (!S.draft) newDraft();
  const d = S.draft;
  $("#lookName").value = d.name;
  nameNote();
  $("#deleteLook").hidden = !d.id;
  $("#save").textContent = d.id ? "Save changes" : "Save";

  const styles = S.state.styles;
  $("#styles").replaceChildren(...styles.map((st) => el("button", {
    class: "style-btn", type: "button", "aria-pressed": String(st.id === d.style),
    onclick: () => { d.style = st.id; changed(); },
  }, st.label)));
  const described = d.style === "composed" && Array.isArray(d.layers);
  $("#colorsField").hidden = described;
  if (described) {
    // Made from a description: its layers are kept as written. Name and
    // brightness change here; a style button starts over from its colors.
    $("#styleBlurb").textContent = `Described in words and drawn as ${d.layers.length} layer${d.layers.length === 1 ? "" : "s"}. `
      + "You can rename it and change its brightness here. Choosing a style above starts a new look from its colors instead.";
    for (const f of $$("[data-uses]")) f.hidden = true;
  }
  const style = styles.find((s) => s.id === d.style) || styles[0];
  const tree = currentTree();
  let blurb = style.blurb;
  if (style.spatial && tree && !tree.mapped) {
    blurb += " Map your lights in the Twinkly app so this follows the shape of your tree.";
  }
  if (!described) {
    $("#styleBlurb").textContent = blurb;
    for (const f of $$("[data-uses]")) f.hidden = !style.uses.includes(f.dataset.uses);
  }
  if (!described && d.colors.length < 2) {
    const arr = $('[data-uses="arrange"]');
    if (arr && d.style !== "glow") arr.hidden = true;
  }

  renderPalette();
  $("#whites").replaceChildren(...WHITES.map((w) => el("button", {
    class: "chip", type: "button", title: w.k,
    onclick: () => {
      if (d.colors.length <= 1) d.colors = [w.hex];
      else if (d.colors.length < 8) d.colors.push(w.hex);
      changed();
    },
  }, el("span", { class: "dots" }, colorDot(w.hex)), w.name)));
  $("#palettes").replaceChildren(...PALETTES.map((p) => el("button", {
    class: "chip", type: "button",
    onclick: () => { d.colors = [...p.colors]; if (p.colors.length > 2 && d.arrange === "bands") d.arrange = "mixed"; changed(); },
  }, el("span", { class: "dots" }, p.colors.slice(0, 4).map(colorDot)), p.name)));

  $("#arrange").replaceChildren(...S.state.arrangements.map((a) => el("button", {
    type: "button", "aria-pressed": String(a.id === d.arrange),
    onclick: () => { d.arrange = a.id; changed(); },
  }, a.label)));

  for (const k of ["speed", "strength", "density"]) $(`#${k}`).value = d[k];
  $("#lookBrightness").value = d.brightness;
  describeSliders();

  const accents = ACCENTS.map((a) => el("button", {
    class: "chip", type: "button", "aria-pressed": String(a.hex.toUpperCase() === d.accent.toUpperCase()),
    onclick: () => { d.accent = a.hex; changed(); },
  }, el("span", { class: "dots" }, colorDot(a.hex)), a.name));
  const custom = el("label", { class: "chip", title: "Any color" },
    el("span", { class: "dots" }, colorDot(d.accent)), "Other…");
  const picker = el("input", { type: "color", value: d.accent.toLowerCase(), class: "sr" });
  picker.addEventListener("input", (e) => { d.accent = e.target.value.toUpperCase(); changedSoon(); });
  custom.append(picker);
  $("#accents").replaceChildren(...accents, custom);
}

function renderPalette() {
  const d = S.draft;
  const items = d.colors.map((hex, i) => {
    const input = el("input", { type: "color", value: hex.toLowerCase(), "aria-label": `Color ${i + 1}` });
    input.addEventListener("input", (e) => {
      d.colors[i] = e.target.value.toUpperCase();
      e.target.parentElement.style.background = e.target.value;
      changedSoon();
    });
    return el("span", { class: "swatch", style: `background:${hex}`, title: hex },
      input,
      d.colors.length > 1 ? el("button", {
        class: "x", type: "button", "aria-label": `Remove color ${i + 1}`,
        onclick: () => { d.colors.splice(i, 1); changed(); },
      }, "×") : null);
  });
  if (d.colors.length < 8) {
    items.push(el("button", {
      class: "swatch add", type: "button", "aria-label": "Add a color",
      onclick: () => { d.colors.push(d.colors[d.colors.length - 1]); changed(); },
    }, "+"));
  }
  $("#palette").replaceChildren(...items);
}

const cycleOf = (d) => `${d.style} ${d.speed} ${d.colors.length}`;
function describeSliders() {
  const d = S.draft;
  const p = periodSeconds(d.speed);
  // The preview's answer says how long one change really takes: a loop cut
  // short to fit the lights' memory runs quicker than the speed alone says.
  const real = S.cycle && S.cycle.of === cycleOf(d) ? S.cycle.seconds : 0;
  const per = {
    twinkle: `each bulb dips about every ${secs(real || p)}`,
    sparkle: `each glint fades over about ${secs(Math.min(3, Math.max(0.35, p * 0.22)) * 2)}`,
    breathe: `one breath every ${secs(real || p)}`,
    drift: `a new color every ${secs(real || p)}`,
    candle: d.speed <= 3 ? "a lazy, calm flame" : d.speed <= 6 ? "a gently moving flame" : "a lively flame",
    snowfall: `a flake takes ${secs(Math.min(18, Math.max(2.5, p * 1.1)))} to fall`,
    glow: `a band passes every ${secs(real || p * 2)}`,
  };
  $("#speedText").textContent = per[d.style] || "";
  $("#strengthText").textContent = d.strength < 30 ? "barely there" : d.strength < 60 ? "gentle" : d.strength < 85 ? "noticeable" : "strong";
  $("#densityText").textContent = d.density < 25 ? "a few at a time" : d.density < 60 ? "a scattering" : "lots at once";
  $("#lookBrightnessText").textContent = `${d.brightness}%`;
}

for (const k of ["speed", "strength", "density"]) {
  $(`#${k}`).addEventListener("input", (e) => { S.draft[k] = Number(e.target.value); describeSliders(); changedSoon(); });
}
$("#lookBrightness").addEventListener("input", (e) => { S.draft.brightness = Number(e.target.value); describeSliders(); changedSoon(); });
$("#lookName").addEventListener("input", (e) => { S.draft.name = e.target.value; nameNote(); });
$("#shuffle").addEventListener("click", () => { S.draft.seed = Math.floor(Math.random() * 999999); changed(); });
$("#newLook").addEventListener("click", () => { newDraft(); changed(); });

function changed() { renderEditor(); changedSoon(); }
const changedSoon = debounce(() => { renderPreview(); if (S.live && !S.liveLook) sendLive(); }, 180);

function draftLook() {
  const d = S.draft;
  const look = { name: d.name || "My look" };
  for (const k of SETTINGS) look[k] = d[k];
  if (d.style === "composed") for (const k of DESCRIBED) look[k] = d[k];
  return look;
}

async function loadShape() {
  const tree = currentTree();
  if (!tree) return;
  if (S.shapes[tree.id]) return;
  try {
    const info = await api(`api/trees/${tree.id}`);
    S.shapes[tree.id] = info.shape.points;
  } catch (_) { /* a cone it is */ }
}

let renderSeq = 0;
async function renderPreview() {
  if (!S.draft) return;
  const seq = ++renderSeq;
  const tree = currentTree();
  const of = cycleOf(S.draft);
  try {
    const out = await api("api/render", { body: { look: draftLook(), tree: tree ? tree.id : null } });
    if (seq !== renderSeq) return;
    S.cycle = out.cycle ? { of, seconds: out.cycle } : null;
    describeSliders();
    S.preview = { bytes: b64(out.data), n: out.leds, fps: out.fps, count: out.frames, t0: performance.now() };
    const loop = out.frames > 1 ? `${secs(out.seconds)} loop at ${out.fps} frames a second` : "Still: one frame";
    $("#loopInfo").textContent = loop;
    $("#memInfo").textContent = out.usage !== null && out.usage !== undefined
      ? `Uses about ${out.usage < 1 ? "<1" : Math.round(out.usage)}% of ${tree ? possessive(tree.name) : "the lights'"} memory` : "";
    $("#stageNote").textContent = out.note || "";
  } catch (err) {
    // A failed fetch says "Failed to fetch"; say what failed instead. The
    // add-on's own answer (err.data) is already a sentence.
    if (seq === renderSeq) {
      $("#stageNote").textContent = err.data ? err.message : "The preview could not be drawn.";
    }
  }
}

async function saveDraft() {
  const d = S.draft;
  if (!d.name.trim()) { toast("Give the look a name.", { bad: true }); $("#lookName").focus(); return null; }
  let id = d.id || undefined;
  const same = lookNamed(d.name, d.id);
  if (same && !same.preset) {
    if (d.id) {
      toast(`Another of your looks is called ${same.name}. Choose a different name.`, { bad: true });
      $("#lookName").focus();
      return null;
    }
    const ok = await ask({
      title: `Replace ${same.name}?`,
      body: [`You already have a look called ${same.name}. Saving replaces it with this one.`,
        "If the old version is stored on your lights, it stays there until something replaces it. To keep both, cancel and change the name."],
      go: "Replace",
    });
    if (!ok) { $("#lookName").focus(); return null; }
    id = same.id;
  }
  try {
    const saved = await api("api/looks", { body: { ...draftLook(), id } });
    S.draft = { ...settingsOf(saved), id: saved.id, from: "", name: saved.name };
    toast(`Saved ${saved.name}.`);
    await refresh();
    await loadThumbs();
    renderLooks(true);
    renderEditor();
    return saved;
  } catch (err) {
    toast(err.message, { bad: true });
    return null;
  }
}
$("#save").addEventListener("click", saveDraft);
$("#savePlay").addEventListener("click", async () => {
  const saved = await saveDraft();
  if (saved) await playLook(saved.id);
});
$("#deleteLook").addEventListener("click", async () => {
  const d = S.draft;
  if (!d.id) return;
  const ok = await ask({ title: `Delete ${d.name}?`, body: "The look is removed from BRUH Twinkly. If it is stored on your lights it keeps playing until something replaces it.", go: "Delete", danger: true });
  if (!ok) return;
  try {
    await api(`api/looks/${encodeURIComponent(d.id)}`, { method: "DELETE" });
    toast(`Deleted ${d.name}.`);
    await refresh();
    newDraft();
    renderEditor();
    renderPreview();
  } catch (err) { toast(err.message, { bad: true }); }
});

/* -- live on the tree -----------------------------------------------------------
 * Trying a look (the Looks tab) and the editor's preview both stream frames
 * over real-time mode: nothing is written to the lights' memory, and the
 * add-on puts back what was playing when the preview stops, when the page
 * stops pinging it (45 s) or after 15 minutes. Only Send to my tree and the
 * editor's Save and put on my tree write a look.
 */

let livePing = 0;
let liveBusy = null;   // the request in flight, so a stop or a send waits for it
let liveNext = null;   // the latest thing asked for while one was in flight
function pushLive(body) {
  liveNext = body;
  if (!liveBusy) {
    liveBusy = (async () => {
      while (liveNext) {
        const next = liveNext;
        liveNext = null;
        const tree = currentTree();
        if (!tree || !S.live) break;
        try {
          await api(`api/trees/${tree.id}/live`, { body: next });
        } catch (err) {
          toast(err.message, { bad: true });
          setLive(false);
          break;
        }
      }
      liveBusy = null;
    })();
  }
  return liveBusy;
}
function sendLive() { return pushLive({ look: draftLook() }); }

function setLive(on, lookId = "") {
  const was = S.liveLook;
  S.live = on;
  S.liveLook = on ? lookId : "";
  if (!on) liveNext = null;
  $("#liveBtn").setAttribute("aria-pressed", String(on && !lookId));
  $("#liveLabel").textContent = on && !lookId ? "Showing on my tree — stop" : "Preview on my tree";
  $("#liveNote").textContent = on && !lookId ? "Nothing is saved yet. Your tree goes back to what it was playing when you stop." : "";
  clearInterval(livePing);
  if (on) {
    livePing = setInterval(async () => {
      const tree = currentTree();
      if (!tree) return;
      try {
        const r = await api(`api/trees/${tree.id}/live/ping`, { body: {} });
        if (!r.live && !liveBusy) { setLive(false); refresh(true); }
      } catch (_) { /* next ping */ }
    }, 10000);
  }
  renderTrying();
  if (was !== S.liveLook && S.state) { renderLooks(); renderNow(); }
}
// Forget the preview on this page only: the add-on stops it itself when a
// look is written or the power changes.
function dropLive() { setLive(false); }
function stopLive() {
  if (!S.live) return;
  const tree = currentTree();
  setLive(false);
  if (!tree) return;
  const stop = () => api(`api/trees/${tree.id}/live`, { method: "DELETE", keepalive: true }).catch(() => {});
  stop();
  // A preview request still on its way would start it again after the stop.
  if (liveBusy) liveBusy.then(stop);
}

function tryLook(lookId) {
  const tree = currentTree();
  if (!tree) { toast("Add your Twinkly first.", { bad: true }); return; }
  if (S.busyLook) return;
  if (S.liveLook === lookId) return;
  if (!S.live) {
    S.liveBefore = tree.mode === "off" ? "off" : tree.playing ? tree.playing.name : "";
  }
  setLive(true, lookId);
  // The header says what the tree is doing from the tree's own answer, so ask
  // for it as soon as the preview has started instead of at the next poll.
  pushLive({ look: lookId }).then(() => { if (S.liveLook === lookId) refresh(true); });
}

function renderTrying() {
  const bar = $("#previewBar");
  const look = S.liveLook ? lookById(S.liveLook) : null;
  const tree = currentTree();
  bar.hidden = !look;
  document.body.classList.toggle("trying", !!look);
  if (!look) return;
  const name = tree ? tree.name : "Your tree";
  $("#pvTitle").textContent = `Trying ${look.name}`;
  $("#pvNote").textContent = S.liveBefore === "off"
    ? `Not saved. ${name} turns off again when you stop.`
    : S.liveBefore ? `Not saved. ${name} goes back to ${S.liveBefore} when you stop.`
      : `Not saved. ${name} goes back to what it was playing when you stop.`;
}

async function sendTried() {
  const lookId = S.liveLook;
  if (!lookId) return;
  await playLook(lookId);
}
$("#pvSend").addEventListener("click", sendTried);
$("#pvStop").addEventListener("click", () => { stopLive(); setTimeout(() => refresh(true), 800); });

$("#liveBtn").addEventListener("click", async () => {
  const tree = currentTree();
  if (!tree) { toast("Add your Twinkly first.", { bad: true }); return; }
  if (S.live) { stopLive(); setTimeout(() => refresh(true), 800); return; }
  setLive(true);
  await sendLive();
});
window.addEventListener("pagehide", stopLive);
document.addEventListener("visibilitychange", () => { if (document.hidden) stopLive(); });

/* -- my lights ------------------------------------------------------------------ */

let lightsSig = "";
function renderLights(force = false) {
  const trees = S.state.trees;
  const list = $("#treeList");
  const sig = JSON.stringify([trees, S.state.looks.map((l) => [l.id, l.name])]);
  if (!force && sig === lightsSig) return;
  lightsSig = sig;
  if (!trees.length) {
    list.replaceChildren(el("p", { class: "muted", text: "No lights yet. Press Find my lights below." }));
    return;
  }
  list.replaceChildren(...trees.map((t) => treeCard(t)));
}

const bulbKind = (t) => (t.white_only ? "White only" : t.profile === "RGBW" ? "Color + white" : "Color");

/* A tree's card, in the order a person uses it: the name with Blink and a
 * More menu (Rename, and Remove behind its own confirm, so it never sits
 * beside Blink), then the looks stored on the lights with everything that
 * keeps a look, then the two ways of clearing the memory, then the facts
 * about the lights, folded away. */
function treeCard(t) {
  const menu = el("details", { class: "tree-menu" },
    el("summary", { class: "btn small ghost", "aria-label": `More for ${t.name}` }, "More"),
    el("div", { class: "menu-pop", role: "menu" },
      // Named in Home Assistant: that name wins, so it is changed there.
      t.ha_named ? null : el("button", { class: "btn small ghost", role: "menuitem", type: "button", onclick: () => { menu.open = false; rename(t); } }, "Rename"),
      el("button", { class: "btn small ghost danger", role: "menuitem", type: "button", onclick: () => { menu.open = false; removeTree(t); } }, "Remove these lights…")));
  const kind = [t.product || "Twinkly", `${t.leds} bulbs`, bulbKind(t)].join(" · ");
  const top = el("div", { class: "tree-top" },
    el("div", { class: "tree-title" },
      el("h3", {}, el("span", { class: `status-dot ${!t.online ? "down" : t.mode === "off" ? "off" : ""}` }), t.name),
      el("span", { class: "muted small", text: kind })),
    el("div", { class: "row tree-btns" },
      el("button", { class: "btn small", type: "button", onclick: () => identify(t) }, "Blink"),
      menu));
  const parts = [top];
  if (!t.online) {
    parts.push(el("p", { class: "note warn", text: t.error || "Not answering." }));
    parts.push(aboutLights(t));
    return el("article", { class: "card tree-card" }, parts);
  }
  if (t.white_only) {
    parts.push(el("p", { class: "note", text: "These lights have white bulbs only: amber, warm white and cool white. The looks in Whites suit them best. Colors will not come out as shown." }));
  }
  const mem = t.memory;
  if (!mem) {
    parts.push(el("p", { class: "note", text: "This firmware keeps one look at a time: each new look replaces the last. Updating the firmware in the Twinkly app lets it keep several." }));
  } else {
    parts.push(storedSection(t, mem), memorySection(t));
  }
  parts.push(aboutLights(t));
  return el("article", { class: "card tree-card" }, parts);
}

function aboutLights(t) {
  return el("details", { class: "about" },
    el("summary", {}, el("span", { text: "About these lights" }),
      t.mapped ? null : el("span", { class: "badge warn", text: "Not mapped" })),
    el("div", { class: "facts" },
      el("span", { class: "badge", text: t.product || "Twinkly" }),
      t.device_name && t.device_name !== t.name ? el("span", { class: "badge", text: `Twinkly app name: ${t.device_name}` }) : null,
      el("span", { class: "badge", text: `${t.leds} bulbs` }),
      el("span", { class: "badge", text: bulbKind(t) }),
      t.firmware ? el("span", { class: "badge", text: `Firmware ${t.firmware}` }) : null,
      el("span", { class: "badge", text: t.host }),
      t.mapped ? el("span", { class: "badge ok", text: "Mapped" }) : null),
    t.mapped ? null : el("p", { class: "note", text: "Map these lights in the Twinkly app (its camera step), then press Find my lights, and Snowfall and Glow wave will follow the real shape of your tree. Everything else already looks right." }));
}

/* The looks kept on a tree (its lineup). Keeping or not keeping one only
 * changes the list: nothing is written to the lights until the memory is
 * made room in (Manage the memory for me) or the person presses Write the
 * kept looks to my lights. A stored look is kept from its own row; under the
 * rows are the kept looks that are not stored now, and the looks that could
 * be kept as well. No look has two controls. */
const MAX_KEPT = 15;
function keptOn(t) { return (t.settings.lineup || []).map(lookById).filter(Boolean); }
async function setKept(t, ids, message) {
  try {
    await api(`api/trees/${t.id}/settings`, { body: { lineup: ids } });
    toast(message);
    await refresh();
    renderLights(true);
  } catch (err) { toast(err.message, { bad: true }); }
}
function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }

function storedSection(t, mem) {
  const keptIds = keptOn(t).map((l) => l.id);
  const used = mem.total ? Math.max(0, mem.total - (mem.free || 0)) : null;
  const pct = used !== null && mem.total ? Math.min(100, Math.round((100 * used) / mem.total)) : null;
  const storedLooks = [...new Set(mem.movies.map((m) => m.look).filter(Boolean))].map(lookById).filter(Boolean);
  const unkept = storedLooks.filter((l) => !keptIds.includes(l.id));
  const keptStored = storedLooks.length - unkept.length;

  // A movie written from a look since edited is a leftover copy of it. When
  // the look as it is now is stored too, the copy is folded under that row
  // rather than listed as a second look of the same name: it is counted
  // once, and it says it goes when the memory is cleared.
  const storedIds = new Set(storedLooks.map((l) => l.id));
  const folded = (m) => !m.look && m.older && storedIds.has(m.older);
  const copiesOf = (id) => mem.movies.filter((m) => folded(m) && m.older === id);
  const playingNow = (m) => t.playing && t.mode === "movie" && t.playing.movie === m.id;
  // Play, or that it is playing, in the same place on every row.
  const playBtn = (m, label) => (playingNow(m)
    ? el("span", { class: "play-state now" }, "Playing")
    : el("button", {
      class: "btn small play-state", type: "button", "aria-label": label,
      onclick: () => runJob(api(`api/trees/${t.id}/play`, { body: { movie: m.id } })),
    }, "Play"));
  const copyNote = "From before the look was changed. Not kept.";

  const shown = mem.movies.filter((m) => !folded(m));
  const rows = shown.flatMap((m) => {
    const look = m.look ? lookById(m.look) : null;
    const isKept = !!look && keptIds.includes(look.id);
    const now = playingNow(m);
    // A movie written from a look that has since been edited or deleted is
    // still BRUH Twinkly's, but it is not that look and cannot be kept.
    const older = m.older ? lookById(m.older) : null;
    const origin = look ? (look.preset ? "Built-in look" : "Your look")
      : older ? (older.preset ? "Older copy of a built-in look" : "Older copy of your look")
      : m.ours ? "Your look, since deleted" : "From the Twinkly app";
    // A labelled switch, so the row reads "Keep: on/off" and says nothing
    // twice. A look of the Twinkly app's, or an older version of a look,
    // cannot be kept (BRUH Twinkly cannot write it back), so its state is
    // said, not offered.
    let state;
    if (look && (isKept || keptIds.length < MAX_KEPT)) {
      const box = el("input", { type: "checkbox", role: "switch", "aria-label": `Keep ${look.name} on ${t.name}` });
      box.checked = isKept;
      box.addEventListener("change", () => (isKept
        ? setKept(t, keptIds.filter((id) => id !== look.id), `${look.name} is no longer kept on ${t.name}. Nothing on the lights changed.`)
        : setKept(t, [...keptIds, look.id], `${look.name} will be kept on ${t.name}.`)));
      state = el("label", { class: "switch keep-toggle" }, el("span", { class: "keep-word", text: "Keep" }), box,
        el("span", { class: "track" }, el("span", { class: "knob" })));
    } else {
      state = el("span", { class: "keep-state-text muted small", text: "Not kept" });
    }
    const out = [el("li", {},
      el("span", { class: "keep-name" },
        el("span", { class: now ? "now" : "" }, m.name),
        el("span", { class: "muted small", text: origin })),
      el("span", { class: "row-btns" }, state, playBtn(m, `Play ${m.name}`)))];
    if (look) {
      for (const c of copiesOf(look.id)) {
        out.push(el("li", { class: "older-copy" },
          el("span", { class: "keep-name" },
            el("span", { class: playingNow(c) ? "now" : "" }, "Older copy"),
            el("span", { class: "muted small", text: copyNote })),
          el("span", { class: "row-btns" }, playBtn(c, `Play the older copy of ${look.name}`))));
      }
    }
    return out;
  });
  // Every row but a folded copy is a look; the ones that cannot be kept
  // (the Twinkly app's, older copies, deleted looks) say Not kept on their
  // row, and the Keep button below says it leaves them out.
  const lookCount = shown.length;
  const unkeepable = lookCount - storedLooks.length;
  // What is stored here but saved nowhere else: the Twinkly app's effects,
  // looks since deleted and older copies (folded ones too). Only these are
  // lost when the memory is cleared, so only they get the warning.
  const unsaved = mem.movies.filter((m) => !m.look);
  const lost = [
    unsaved.some((m) => !m.ours && !m.older) ? "effects from the Twinkly app" : "",
    unsaved.some((m) => m.ours && !m.older) ? "looks you deleted" : "",
    unsaved.some((m) => m.older) ? "older copies of looks you changed" : "",
  ].filter(Boolean);
  const lostWords = lost.length > 1 ? `${lost.slice(0, -1).join(", ")} and ${lost[lost.length - 1]}` : lost[0];

  const parts = [
    el("div", { class: "label-row" }, el("strong", { text: "Looks stored on these lights" }),
      el("span", { class: "muted small", text: lookCount ? `${plural(lookCount, "look")} · ${keptStored} kept` : "" })),
    // What keeping a look means, here and nowhere else on the card: first
    // that nothing in Looks is lost, then what Keep decides. That clearing
    // takes every look off is said above the controls that clear.
    el("p", { class: "muted small", text: "Your looks and the built-in ones stay in Looks whatever happens, to send again. Keep only decides which are put back on these lights after the memory is cleared."
      + (storedLooks.length && !keptStored ? " None of these is kept yet." : "") }),
  ];
  if (lost.length) {
    parts.push(el("p", { class: "note warn", text: `Stored here and not saved in Looks: ${lostWords}. Clearing the memory removes them for good.` }));
  }
  if (pct !== null) {
    parts.push(el("div", { class: "membar", role: "img", "aria-label": `Memory: ${pct}% used, ${100 - pct}% free` },
      el("i", { style: `width:${pct}%` })));
    parts.push(el("div", { class: "legend muted small", "aria-hidden": "true" },
      el("span", {}, el("i", { class: "key used" }), `Used ${pct}%`),
      el("span", {}, el("i", { class: "key free" }), `Free ${100 - pct}%`)));
  }
  if (!rows.length) {
    parts.push(el("p", { class: "muted small", text: "Nothing stored yet. Send a look to your tree to put it here." }), ...keepOthers(t, storedIds));
    return el("section", { class: "mem", "aria-label": "Looks stored on these lights" }, parts);
  }
  parts.push(el("ul", { class: "movies" }, rows));
  if (unkept.length && keptIds.length < MAX_KEPT) {
    const add = unkept.slice(0, MAX_KEPT - keptIds.length);
    parts.push(el("div", { class: "row" }, el("button", {
      class: "btn small", type: "button",
      onclick: () => setKept(t, [...keptIds, ...add.map((l) => l.id)],
        `${plural(add.length, "stored look")} will be kept on ${t.name}.`),
    }, (unkept.length === storedLooks.length
      ? (unkeepable ? `Keep the ${plural(add.length, "stored look")}` : `Keep all ${plural(add.length, "stored look")}`)
      : `Keep the other ${plural(add.length, "stored look")}`)
      + (unkeepable ? " that can be kept" : ""))));
  }
  parts.push(...keepOthers(t, storedIds));
  return el("section", { class: "mem", "aria-label": "Looks stored on these lights" }, parts);
}

/* The looks that are not on the lights: the kept ones, and a picker to keep
 * another. */
function keepOthers(t, stored) {
  const kept = keptOn(t);
  const keptIds = kept.map((l) => l.id);
  const parts = [];
  const keptElsewhere = kept.filter((l) => !stored.has(l.id));
  if (keptElsewhere.length) {
    parts.push(el("span", { class: "muted small", text: "Kept, not stored now" }));
    parts.push(el("ul", { class: "movies keep-list" }, keptElsewhere.map((l) => el("li", {},
      el("span", { class: "keep-name" }, el("span", {}, l.name),
        el("span", { class: "muted small", text: l.preset ? "Built-in look" : "Your look" })),
      el("button", {
        class: "btn small ghost", type: "button", "aria-label": `Stop keeping ${l.name}`,
        onclick: () => setKept(t, keptIds.filter((id) => id !== l.id),
          `${l.name} is no longer kept on ${t.name}. Nothing on the lights changed.`),
      }, "Stop keeping")))));
  }

  const choices = S.state.looks.filter((l) => !keptIds.includes(l.id) && !stored.has(l.id));
  if (kept.length < MAX_KEPT && choices.length) {
    const mine = choices.filter((l) => !l.preset);
    const builtIn = choices.filter((l) => l.preset);
    const option = (l) => el("option", { value: l.id }, l.name);
    const pick = el("select", { "aria-label": `Look to keep on ${t.name}` },
      el("option", { value: "" }, stored.size ? "Keep another look…" : "Choose a look to keep…"),
      mine.length ? el("optgroup", { label: "My looks" }, mine.map(option)) : null,
      builtIn.length ? el("optgroup", { label: "Built-in looks" }, builtIn.map(option)) : null);
    const add = el("button", {
      class: "btn small", type: "button",
      onclick: () => {
        const look = lookById(pick.value);
        if (!look) { toast("Choose a look first.", { bad: true }); pick.focus(); return; }
        setKept(t, [...keptIds, look.id], `${look.name} will be kept on ${t.name}.`);
      },
    }, "Keep");
    parts.push(el("div", { class: "row keep-add" }, pick, add));
  } else if (kept.length >= MAX_KEPT) {
    parts.push(el("p", { class: "muted small", text: `A tree keeps at most ${MAX_KEPT} looks. Stop keeping one to keep another.` }));
  }
  return parts;
}

/* The two ways of clearing, under the one place that says what clearing does:
 * switching the first one on asks nothing, so it has to be read before both. */
function memorySection(t) {
  const kept = keptOn(t);
  const parts = [
    el("strong", { text: "Memory" }),
    el("p", { class: "muted small", text: "Clearing takes every look off these lights." }),
  ];

  const manage = el("input", { type: "checkbox", role: "switch", "aria-label": "Manage the memory for me" });
  manage.checked = !!t.settings.manage_memory;
  manage.addEventListener("change", async () => {
    try { await api(`api/trees/${t.id}/settings`, { body: { manage_memory: manage.checked } }); refresh(); }
    catch (err) { toast(err.message, { bad: true }); }
  });
  parts.push(el("div", { class: "switchrow" },
    el("div", { class: "text" }, el("span", { text: "Manage the memory for me" }),
      el("span", { class: "muted small", text: "When a new look does not fit, BRUH Twinkly clears the memory without asking, then writes the new look and the kept ones." })),
    el("label", { class: "switch" }, manage, el("span", { class: "track" }, el("span", { class: "knob" })))));

  parts.push(el("div", { class: "row" },
    kept.length ? el("button", {
      class: "btn primary small", type: "button",
      onclick: async () => {
        const ok = await ask({ title: `Write ${plural(kept.length, "kept look")} to ${t.name}?`, body: ["Everything stored on these lights is replaced, including effects added with the Twinkly app.", "Looks are shortened if they would not all fit, and some then run a little faster."], go: "Write them" });
        if (ok) runJob(api(`api/trees/${t.id}/lineup`, { body: { looks: kept.map((k) => k.id) } }));
      },
    }, "Write the kept looks to my lights") : null,
    el("button", {
      class: "btn small ghost danger", type: "button",
      onclick: async () => {
        const ok = await ask({ title: `Clear ${t.name}'s memory?`, body: ["Every look is taken off these lights. Yours stay in Looks, to send again, and kept ones are written back only with Write the kept looks to my lights.", "Effects from the Twinkly app are not saved here, so they do not come back."], go: "Clear memory", danger: true });
        if (ok) runJob(api(`api/trees/${t.id}/clear`, { body: {} }));
      },
    }, "Clear memory")));
  return el("section", { class: "lineup", "aria-label": "Memory" }, parts);
}

async function identify(t) {
  try { await api(`api/trees/${t.id}/identify`, { body: {} }); toast(`${t.name} is blinking.`); setTimeout(() => refresh(true), 4500); }
  catch (err) { toast(err.message, { bad: true }); }
}
async function rename(t) {
  const name = await ask({ title: "Rename", body: "What should these lights be called here?", go: "Rename", input: { value: t.name } });
  if (!name) return;
  try { await api(`api/trees/${t.id}/settings`, { body: { name } }); refresh(); }
  catch (err) { toast(err.message, { bad: true }); }
}
async function removeTree(t) {
  const ok = await ask({ title: `Remove ${t.name}?`, body: "BRUH Twinkly forgets these lights. Nothing on the lights changes; Find my lights brings them back.", go: "Remove", danger: true });
  if (!ok) return;
  try { await api(`api/trees/${t.id}`, { method: "DELETE" }); delete S.shapes[t.id]; refresh(); }
  catch (err) { toast(err.message, { bad: true }); }
}

// The More menu closes on a tap anywhere else, or on Escape.
document.addEventListener("click", (e) => {
  for (const m of $$(".tree-menu[open]")) if (!m.contains(e.target)) m.open = false;
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  for (const m of $$(".tree-menu[open]")) { m.open = false; m.querySelector("summary").focus(); }
});

async function scan() {
  try {
    await api("api/scan", { body: {} });
    watchScan();
  } catch (err) { toast(err.message, { bad: true }); }
}
function watchScan() {
  const note = (text) => { $("#scanNote").textContent = text; $("#welcomeScan").textContent = text; };
  note("Looking on your network…");
  for (const b of $$('[data-act="scan"]')) b.disabled = true;
  clearInterval(S.scanTimer);
  S.scanTimer = setInterval(async () => {
    let st;
    try { st = await api("api/state"); } catch (_) { return; }
    if (st.scan.running) return;
    clearInterval(S.scanTimer);
    for (const b of $$('[data-act="scan"]')) b.disabled = false;
    const added = st.scan.added || [];
    const found = st.scan.found || [];
    note(added.length ? `Added ${added.join(", ")}.` : found.length ? `Found ${found.length}; all already added.`
      : "None found. Check the lights are on the same network, or type the IP address.");
    S.state = st;
    S.shapes = {};  // a set may have been mapped since
    if (S.tab === "create") loadShape().then(renderPreview);
    refresh(true);
  }, 1200);
}
for (const b of $$('[data-act="scan"]')) b.addEventListener("click", scan);
for (const f of $$('form[data-form="addhost"]')) {
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const host = f.host.value.trim();
    if (!host) return;
    const btn = f.querySelector("button");
    btn.disabled = true;
    try {
      const tree = await api("api/trees", { body: { host } });
      toast(`Added ${tree.name}.`);
      f.host.value = "";
      S.tree = tree.id;
      await refresh(true);
    } catch (err) { toast(err.message, { bad: true }); }
    btn.disabled = false;
  });
}

/* -- tabs and the animation loop --------------------------------------------------- */

function switchTab(tab) {
  if (tab !== S.tab) stopLive();
  S.tab = tab;
  for (const b of $$(".tab")) b.setAttribute("aria-selected", String(b.dataset.tab === tab));
  $("#pane-looks").hidden = tab !== "looks";
  $("#pane-create").hidden = tab !== "create";
  $("#pane-lights").hidden = tab !== "lights";
  if (tab === "create" && S.state) {
    renderEditor();
    loadShape().then(renderPreview);
  }
  if (tab === "lights" && S.state) renderLights(true);
  window.scrollTo({ top: 0 });
}
for (const b of $$(".tab")) b.addEventListener("click", () => switchTab(b.dataset.tab));

let lastThumb = 0;
function frameLoop(now) {
  requestAnimationFrame(frameLoop);
  if (document.hidden) return;
  if (S.tab === "create" && S.preview) {
    const canvas = $("#stageCanvas");
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
    if (w && h) {
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      const p = S.preview;
      const tree = currentTree();
      let pts = (tree && S.shapes[tree.id]) || null;
      if (!pts || pts.length !== p.n) pts = cone(p.n);
      const frame = p.count > 1 ? Math.floor(((now - p.t0) / 1000) * p.fps) % p.count : 0;
      const angle = (now / 1000) * ((2 * Math.PI) / 90);
      const bulb = Math.max(1.6, Math.min(3.4, 900 / Math.max(50, p.n)));
      drawTree(canvas.getContext("2d"), w, h, pts, p.bytes, frame, p.n, angle, { dpr, bulb });
    }
  }
  if (S.tab === "looks" && now - lastThumb > 66 && S.thumbShape) {
    lastThumb = now;
    for (const c of visibleThumbs) {
      const t = S.thumbs[c.dataset.look];
      if (!t) continue;
      const count = t.bytes.length / (t.n * 3);
      const frame = count > 1 ? Math.floor((now / 1000) * t.fps) % count : 0;
      drawTree(c.getContext("2d"), c.width, c.height, S.thumbShape, t.bytes, frame, t.n, 0.6, { bulb: 2.2, glow: 4 });
    }
  }
}

// The top bar is sticky and wraps on a phone; the pinned tree in Create sits
// right under it, so its height is kept as a CSS variable.
(function trackTopbar() {
  const bar = document.querySelector(".topbar");
  const set = () => document.documentElement.style.setProperty("--topbar-h", `${bar.offsetHeight}px`);
  set();
  if (window.ResizeObserver) new ResizeObserver(set).observe(bar);
})();

(async function start() {
  await refresh();
  while (!S.state) {  // the app may still be starting
    await new Promise((r) => setTimeout(r, 3000));
    await refresh();
  }
  if (S.tab !== "looks") switchTab(S.tab);  // opened before there was anything to show
  requestAnimationFrame(frameLoop);
  setInterval(() => { if (!document.hidden) refresh(); }, 5000);
  await loadThumbs();
  renderLooks(true);
})();
