"use strict";
/* What a print file is called on the page: the job, the printer's storage and
 * the Files list all name one with `printName`. Loaded before app.js, which
 * uses these. The card in Home Assistant (lovelace/bruh-bambu-card.js) loads
 * on its own and imports nothing, so it carries the same functions: change
 * both, or the two name one print differently. */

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

// A file without its folder and its extension. Only text that ends in a print
// file's extension is a file: anything else is a name somebody gave a part or
// a job, and a slash in it is part of the name ("1/2 inch lid").
const PRINT_FILE = /\.(gcode\.3mf|gcode|3mf|stl|step|stp|obj|amf)$/i;
function fileStem(name) {
  const text = String(name || "");
  return PRINT_FILE.test(text) ? text.split(/[\\/]/).pop().replace(PRINT_FILE, "") : text;
}

// The name a print file is shown by, everywhere the panel names one: without
// its folder, its extension, a slice's time stamp or a download's " (1)", and
// with underscores as spaces so it wraps between words. `fallback` is said
// when no character of the name can be drawn on this device.
function printName(name, fallback = "This print") {
  const plates = repeatedPlates(String(name || ""));
  if (plates) return plates.join(" + ");
  const text = plateLast(repeatedRun(listedAgain(urlDecoded(fileStem(name))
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
  const raw = fileStem(file);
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
  const parts = fileStem(name).split(/\s*\+\s*/);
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
