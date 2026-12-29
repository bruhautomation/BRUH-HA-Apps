"use strict";
/* The list on the Files tab: what each row says and which buttons it has.
 * Loaded before app.js, whose helpers (el, api, state, studio) it uses once
 * the page is up. */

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
// A file with no figures at all says so in one sentence, wherever it comes
// from, and offers to work them out (`work`) without printing.
const NO_FIGURES = "Not sliced yet, so no time or weight";
const slicing = (f) => ((state.data && state.data.jobs) || []).some((j) => j.state === "running"
  && (j.kind === "slice" ? j.source === f.path : Boolean(j.part) && j.part === f.design));
// A file whose last slice failed says why in one sentence, with Bambu Studio's
// own words behind Details, and its button is the way to fix it (`fix`).
// Slicing it again as it is comes second.
function sliceState(f) {
  if (f.slice_problem && !slicing(f)) {
    return { line: f.slice_problem.short, detail: f.slice_problem.detail, tone: "bad", button: "Slice & print",
      fix: f.design ? { word: "Open the design", go: () => openDesign(f) }
        : { word: "Open in Studio", go: () => studio("open", f.path) } };
  }
  const said = (seconds, grams) => [seconds ? duration(Math.round(seconds / 60)) : null,
    grams ? `${grams}\u00a0g` : null].filter(Boolean).join(" · ");
  if (f.design) {
    // A designed part is sliced for the printer and its trays each time it
    // prints (the Design tab's Slice and print): it never has a slice to
    // wait for, so it is not "not sliced yet". What an earlier slice of this
    // version came to (a slice made from its file, else its newest print,
    // `last_slice`) is said as the estimate it is.
    // A version's figures are worked out when it is saved (estimates.py),
    // so a part waits for them only briefly.
    const last = f.last_slice || {};
    const known = said(f.seconds, f.grams) || said(last.seconds, last.grams);
    if (known) return { line: `Estimate ${known} · sliced again when it prints`, tone: "none", button: "Slice & print" };
    if (f.estimating) return { line: "Working out the time and weight…", tone: "none", button: "Slice & print" };
    return { line: NO_FIGURES, tone: "none", button: "Slice & print", work: () => estimatePart(f),
      problem: f.estimate_problem };
  }
  const figures = said(f.seconds, f.grams);
  if (isSliced(f)) {
    const what = f.sliced ? "Sliced" : "Slice ready";
    // Print sends one plate, so the figures of several say that they are.
    const plates = ((f.sliced ? f.plates : f.slice_plates) || []).length;
    return { line: figures ? `${what} · ${plates > 1 ? `all ${plates} plates ` : ""}${figures}` : `${what} · time and weight not known`, tone: "", button: "Print" };
  }
  if (figures) return { line: `Not sliced yet · estimate ${figures}`, tone: "none", button: "Slice & print" };
  if (slicing(f)) return { line: "Slicing — the time and weight follow", tone: "none", button: "Slice & print" };
  return { line: NO_FIGURES, tone: "none", button: "Slice & print", work: () => slice(f) };
}

// A designed part's figures, worked out next in the background: a slice for
// them alone, which is never sent to a printer.
async function estimatePart(f) {
  try {
    await api(`api/design/parts/${encodeURIComponent(f.design)}/estimate`, { json: {} });
    f.estimating = true;
    delete f.estimate_problem;
    delete f.slice_problem;
    loadFiles();
  } catch (e) { toast(e.message, true); }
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
// is not its file's name: the list adds the ".3mf" to it.
const fileTitle = (f) => (f.design ? printName(f.name.replace(/\.3mf$/i, ""), "Designed part")
  : printName(f.path, `${fileKind(f)} file`));
const fileBase = (f) => String(f.path || f.name || "").split("/").pop();

// Two titles that differ only in case, spaces, underscores or dashes ("NUC
// rack", "nuc-rack") are the same part in the list.
const sameKey = (title) => title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

// The day of a file's last print and how it ended, for the files the app has
// seen printed ("Printed Dec 25 · finished").
function printedLine(f) {
  const last = f.printed;
  if (!last) return null;
  if (last.result === "running") return "Printing now";
  const at = new Date(last.at * 1000);
  const day = at.toLocaleDateString([], { month: "short", day: "numeric",
    ...(at.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) });
  const version = f.design && last.version && last.version !== f.version ? ` (version ${last.version})` : "";
  return `${last.result ? "Printed" : "Print started"} ${day}${version}${last.result ? ` · ${last.result}` : ""}`;
}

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
    // While no printer is free the row's own button is Slice already.
    const work = sliced.work && !sliceInstead(f, block) ? sliced.work : null;
    const sibling = i > 0 && !designed && sameKey(fileTitle(all[i - 1])) === sameKey(name);
    const menu = el("details", { class: "pmenu" }, el("summary", { "aria-label": `More for ${f.name}` }, "⋯"),
      el("div", { class: "pmenupop" },
        sliceable(f) && !sliceInstead(f, block) && !work && !(sliced.fix && block) ? el("button", { type: "button", onclick: () => slice(f) }, "Slice") : null,
        sliced.fix && !designed ? null
          : el("button", { type: "button", onclick: () => studio("open", f.path) }, "Open in Bambu Studio"),
        designed ? (designInstead(f, block) || sliced.fix ? null : el("button", { type: "button", onclick: () => openDesign(f) },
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
        sliced.detail ? failureDetails(f.path, sliced.detail) : null,
        sliced.problem ? el("p", { class: "hint" }, sliced.problem) : null,
        work ? el("button", { type: "button", class: "fwork", onclick: work }, "Work out time and weight") : null,
        printedLine(f) ? el("p", { class: "fprinted" }, printedLine(f)) : null,
        el("p", { class: "hint" }, facts), filamentChips(f)),
      el("div", { class: `factions${sliced.fix ? " two" : ""}` }, rowAction(f, sliced, block), sliced.fix ? againAction(f, sliced, block) : null, menu));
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
  if (sliced.fix) return el("button", { class: "primary", onclick: sliced.fix.go }, sliced.fix.word);
  if (!block) return el("button", { class: "primary", onclick: () => openPrint(f) }, sliced.button);
  if (sliceInstead(f, block)) return el("button", { class: "primary", onclick: () => slice(f) }, "Slice");
  if (designInstead(f, block)) return el("button", { class: "primary", onclick: () => openDesign(f) }, "Open the design");
  return el("button", { class: "primary", disabled: true,
    title: block.free ? `No printer is free until about ${block.free}` : "No printer is free" },
  block.free ? `Print · free ${block.free}` : "Print");
}

// Another try at a file whose last slice failed: the print dialog, where the
// printer and the settings can be changed, or a slice alone while no printer
// is free.
function againAction(f, sliced, block) {
  if (!block) return el("button", { onclick: () => openPrint(f) }, sliced.button);
  return el("button", { onclick: () => (f.design ? estimatePart(f) : slice(f)) }, "Slice again");
}

// Bambu Studio's own words, behind a press; one left open stays open when the
// list is drawn again.
const detailsOpen = new Set();
function failureDetails(of, text) {
  const key = `${of}\n${text}`;
  const node = el("details", { class: "fdetails" }, el("summary", {}, "Details"), el("p", {}, text));
  node.open = detailsOpen.has(key);
  node.addEventListener("toggle", () => { if (node.open) detailsOpen.add(key); else detailsOpen.delete(key); });
  return node;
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
