/* BRUH Bambu Studio — one card for 3D printers, in two hosts.
 *
 * This file defines two elements:
 *   custom:bruh-bambu-card     a Lovelace card (an <ha-card>, HA's theme)
 *   custom:morph-bambu-printer the same card for Morph (Morph's variables
 *                              and fonts, no ha-card, nothing floats)
 * run.sh copies it to /config/www/bruh_bambu (the integration registers it
 * with the frontend) and, when Morph is installed, to /config/morph/cards.
 *
 * It reads the `Status` sensor of each printer — every figure the card
 * shows is an attribute there, and `bruh_bambu_printer` is how a printer's
 * sensor is found — and it acts through the bruh_bambu services over the
 * connection the dashboard already has. Plain custom elements, no imports:
 * a card that needs a CDN is a card that is blank the day it is down.
 *
 * The camera is the printer's `camera.*` entity on the same device (the
 * integration makes one per printer), shown through Home Assistant's own
 * camera proxy and refreshed every two seconds while the card is on screen.
 * Its <img> is kept across redraws, or every state change would blank it.
 *
 * Print failure detection is its own sensor on the same device (marked
 * `bruh_bambu_detection`); when it is on the card shows what it is doing
 * and, while an alert is open, what brAIn saw with the buttons that answer
 * it — Ignore and Pause for a warning, Resume and Stop for a paused print.
 *
 * The face of a printer is its name and state, the camera, the progress
 * with the time left, failure detection's line (or its open alert, with
 * the buttons that answer it), the temperatures, and Pause or Resume. Once a
 * print is over, what is left to do is on the face too: take the part off and
 * say that the plate is clear.
 * Everything else (Stop, speed, the light, Refresh, Reconnect and the AMS
 * trays) is behind the printer's ⋯, a drawer that opens in the card's own
 * flow. An open alert brings its own Pause, so the card's goes to the drawer.
 *
 * Stop takes two presses, the second within four seconds. A dialog would
 * float over the page (Morph forbids that), and one press on a ten-hour
 * print is the press nobody can take back.
 */

const CARD_VERSION = '0.3.1';
const DOMAIN = 'bruh_bambu';

console.info(
  `%c BRUH BAMBU CARD %c ${CARD_VERSION} `,
  'background:#00ae42;color:#fff;font-weight:700;border-radius:3px 0 0 3px',
  'background:#16181d;color:#fff;border-radius:0 3px 3px 0',
);

const SPEEDS = ['silent', 'standard', 'sport', 'ludicrous'];
// How long Plate is clear rests after a press that brought no change.
const PLATE_REST_MS = 30000;
// The status sensor's states in the words a person reads.
const STATE_WORDS = { idle: 'Idle', prepare: 'Preparing', running: 'Printing', pause: 'Paused',
  finish: 'Finished', failed: 'Failed', slicing: 'Slicing', offline: 'Offline', unknown: 'Unknown',
  removed: 'Removed', connecting: 'Connecting' };
const cap = (w) => String(w || '').replace(/^./, (c) => c.toUpperCase());
// The state in a word, as the panel's Printers tab says it (stateWord in
// app.js): a finished or failed print whose plate is seen clear is Ready.
function stateWord(p, detection) {
  if (isOver(p) && plateOf(detection) === 'clear') return 'Ready';
  return STATE_WORDS[p.state] || cap(p.state);
}

const isOver = (p) => p.state === 'finish' || p.state === 'failed';
// The plate as the app knows it (the detection sensor has it with detection
// off too): clear, occupied, printing, unknown, or null with no such sensor.
const plateOf = (detection) => (detection && detection.attributes && detection.attributes.plate) || null;
// A print that is over and that nothing has said is off the plate: the panel's
// own rule for its Plate is clear button (jobBlock in app.js).
function onPlate(p, detection) {
  const plate = plateOf(detection);
  return Boolean(isOver(p) && p.attrs.file && plate && plate !== 'clear');
}

function esc(text) {
  return String(text ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// A tray's material as a person reads it: Bambu's "TPU-AMS" (its TPU made
// for the AMS) is TPU. The same function as the panel's (design.js).
function filamentType(type) {
  return String(type || '').replace(/-AMS$/i, '');
}

function duration(min) {
  if (min == null) return '';
  const h = Math.floor(min / 60);
  const m = Math.round(min % 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

// How long ago a print ended, from the panel's own stamp (`ended_at`,
// seconds; none when it did not see the end), in the words the panel uses
// (`ago`). Never from when the sensor last changed: a printer that drops off
// the network for a moment changes it.
function endedAgo(endedAt) {
  const s = Math.max(0, Date.now() / 1000 - endedAt);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min ago`;
  const days = Math.floor(s / 86400);
  return `${days} day${days > 1 ? 's' : ''} ago`;
}

// The language, clock, day order and time zone the person looking has chosen
// on their Home Assistant profile, as Intl takes them.
function haTime(hass) {
  const l = (hass && hass.locale) || {};
  // "system" is the device's own; "language" (and none) the chosen language's.
  const clock = l.time_format === '12' ? 'h12' : l.time_format === '24' ? 'h23'
    : new Intl.DateTimeFormat(l.time_format === 'system' ? [] : l.language || [], { hour: 'numeric' })
      .resolvedOptions().hourCycle;
  return { lang: l.language || [], order: l.date_format,
    opts: { hourCycle: clock, ...(l.time_zone === 'server' && hass.config && hass.config.time_zone
      ? { timeZone: hass.config.time_zone } : {}) } };
}

function clockTime(at, hass) {
  const { lang, opts } = haTime(hass);
  return at.toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit', ...opts });
}

// A moment as the panel's Printers tab says it (sinceWhen in app.js): the
// time, with the day in front once it is not today's ("Dec 26, 12:22 AM").
function sinceWhen(iso, hass) {
  const at = new Date(iso);
  const { lang, order, opts } = haTime(hass);
  const zone = opts.timeZone ? { timeZone: opts.timeZone } : {};
  const full = (d) => d.toLocaleDateString('en-CA', zone);
  if (full(at) === full(new Date())) return clockTime(at, hass);
  if (order !== 'DMY' && order !== 'MDY' && order !== 'YMD') {
    return at.toLocaleString(lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', ...opts });
  }
  const month = at.toLocaleDateString(lang, { month: 'short', ...zone });
  const day = at.toLocaleDateString(lang, { day: 'numeric', ...zone });
  return `${order === 'DMY' ? `${day} ${month}` : `${month} ${day}`}, ${clockTime(at, hass)}`;
}

function finishAt(min, hass) {
  if (min == null || min <= 0) return '';
  return clockTime(new Date(Date.now() + min * 60000), hass);
}

// Why there is no picture: since when, in the reader's way, and behind it
// what to check. An older integration sends one sentence with both in it.
function cameraProblem(a, hass) {
  const since = a.camera_problem_since;
  return { line: `Camera off${since ? ` since ${sinceWhen(since, hass)}` : ''}`,
    more: a.camera_advice ? `The camera is not sending pictures. ${a.camera_advice}` : a.camera_problem };
}

// A name written in a script the device has no font for draws as empty
// boxes: such a character is tested once (a font without it measures the
// same as a character no font has) and left out of what is drawn.
const glyphs = {};
let ruler = null;
function drawable(ch) {
  if (ch.charCodeAt(0) < 0x530) return true;
  if (!(ch in glyphs)) {
    try {
      ruler = ruler || document.createElement('canvas').getContext('2d');
      ruler.font = '16px system-ui, sans-serif';
      glyphs[ch] = Math.abs(ruler.measureText(ch).width - ruler.measureText('\u{10FFFE}').width) > 0.01;
    } catch (_) { glyphs[ch] = true; }
  }
  return glyphs[ch];
}

// A file without its folder and its extension. Only text that ends in a print
// file's extension is a file: a slash in any other name ("1/2 inch lid") is
// part of the name.
const PRINT_FILE = /\.(gcode\.3mf|gcode|3mf|stl|step|stp|obj|amf)$/i;
function fileStem(name) {
  const text = String(name || '');
  return PRINT_FILE.test(text) ? text.split(/[\\/]/).pop().replace(PRINT_FILE, '') : text;
}

// The name a print file is shown by: without its folder, its extension, a
// slice's time stamp or a download's " (1)", with underscores as spaces so it
// wraps between words, and only what this device can draw (brackets left
// holding nothing go with what they held). The panel's
// names.js has the same function (this file loads on its own and imports
// nothing); `fallback` is said when nothing of the name can be drawn.
function printName(name, fallback) {
  const plates = repeatedPlates(String(name || ''));
  if (plates) return plates.join(' + ');
  const text = plateLast(repeatedRun(listedAgain(urlDecoded(fileStem(name))
    .replace(/-\d{8}-\d{6}$/, '').replace(/\s*\(\d+\)$/, '')
    .replace(/_+/g, ' ').replace(/\s+/g, ' ').trim())));
  const shown = /^[\u0000-\u052f]*$/.test(text) ? text : [...text].filter(drawable).join('')
    .replace(/[(（[［{【「『〔《〈]\s*[)）\]］}】」』〕》〉]/g, ' ')
    .replace(/[\s_\-.·]{2,}/g, ' ').replace(/^[\s_\-.·]+|[\s_\-.·]+$/g, '');
  return shown || fallback;
}

// A job of several plates is named by all of them joined with "+": one too
// long for two lines is said as its first plate and how many more, every
// plate's name a press away (names.js has the same jobName).
const JOB_SHORT = 40;
function jobName(file, fallback) {
  const full = printName(file, fallback);
  const raw = fileStem(file);
  const plates = repeatedPlates(raw) || raw.split(/\s*\+\s*/).map((part) => printName(part, '')).filter(Boolean);
  if (plates.length < 2 || full.length <= JOB_SHORT) return { short: full, full };
  return { short: `${plates[0]} +${plates.length - 1}\u00a0more`, full: plates.join(' + ') };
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
    const said = printName(part, '');
    if (!said) continue;
    const seen = groups.find((g) => g.key === said.toLowerCase());
    if (seen) seen.n += 1; else groups.push({ key: said.toLowerCase(), said, n: 1 });
  }
  if (!groups.some((g) => g.n > 1 && /\p{L}/u.test(g.said))) return null;
  return groups.map((g) => (g.n > 1 ? `${g.said} \u00d7${g.n}` : g.said));
}

// A link's escapes ("19i+Reinforced+Blank") read as the name, for display
// only: a name with no space and a "+" or a %-escape (names.js has the same).
function urlDecoded(text) {
  if (/\s/.test(text) || !/\+|%[0-9a-f]{2}/i.test(text)) return text;
  try { return decodeURIComponent(text.replace(/\+/g, ' ')); } catch (_) { return text.replace(/\+/g, ' '); }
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
  const w = text.split(' ');
  const key = (word) => word.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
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
      let ok = /\p{L}/u.test(first.map(key).join(''));
      for (const word of first) {
        while (i < w.length && count(w[i])) i++;
        if (!ok || i >= w.length || key(word) !== key(w[i])) { ok = false; break; }
        i++;
      }
      // The match ends where a name ends: a comma, a count or the end.
      if (ok && (i === w.length || count(w[i]) || /[,;]$/.test(w[i - 1]))) {
        return [...w.slice(0, a), ...w.slice(start)].join(' ');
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
  const w = text.split(' ');
  const key = (word) => word.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
  const sep = (word) => /^[-–—·:|,;]+$/.test(word);
  for (let k = Math.floor(w.length / 2); k >= 1; k--) {
    for (let a = 0; a + 2 * k <= w.length; a++) {
      const gap = sep(w[a + k]) ? 1 : 0;
      const b = a + k + gap;
      if (b + k > w.length || (k === 1 && b + k !== w.length)) continue;
      const first = w.slice(a, a + k);
      const second = w.slice(b, b + k);
      const said = first.map(key).join(' ');
      if (!/\p{L}/u.test(said) || said !== second.map(key).join(' ')) continue;
      // A sentence said again with more after it is prose, not a name.
      if ([...first, ...second].some((word) => /[.!?]$/.test(word))) continue;
      // The separator joining the two ("Ring, Ring") ends the first run.
      const head = [...first.slice(0, -1), first[k - 1].replace(/(\p{L}|\p{N})[-–—·:|,;]+$/u, '$1')];
      const kept = second.join(' ').length > head.join(' ').length
        ? [...w.slice(0, a), ...w.slice(b)] : [...w.slice(0, a), ...head, ...w.slice(b + k)];
      return repeatedRun(kept.join(' '));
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

// Every temperature is the printer's own, in °C, and says so whatever unit
// Home Assistant is set to (the panel does the same).
function temp(now, target) {
  if (now == null) return '–';
  return `${Math.round(now)}${target ? `/${Math.round(target)}` : ''}°C`;
}

const css = (morph) => `
  :host { display: block;
    --b-surface: ${morph ? 'var(--surface)' : 'var(--ha-card-background, var(--card-background-color, #fff))'};
    --b-sunk: ${morph ? 'var(--sunk)' : 'var(--secondary-background-color, #f1f3f5)'};
    --b-text: ${morph ? 'var(--text)' : 'var(--primary-text-color, #14202b)'};
    --b-muted: ${morph ? 'var(--muted)' : 'color-mix(in srgb, var(--secondary-text-color, #5b6b79) 45%, var(--primary-text-color, #14202b))'};
    --b-line: ${morph ? 'var(--line)' : 'var(--divider-color, #d9e0e6)'};
    --b-accent: ${morph ? 'var(--sky)' : 'var(--primary-color, #1e9fe0)'};
    --b-live: ${morph ? 'var(--lime)' : 'var(--success-color, #1f9d55)'};
    --b-bad: ${morph ? 'var(--rose)' : 'var(--error-color, #c62828)'};
    /* Text in the error colour, and the filled button's fill. HA's own grey
       and red are tuned for large headings, not 12-14px text, and white on
       its default blue #03a9f4 is 2.63:1. The fill is the theme's primary
       pulled 28% toward black (white on it: 5.0:1); the text is the error
       colour pulled toward the reading colour. Same formula as the BRUH
       Print and GardenRX cards. */
    --b-fill: ${morph ? 'var(--sky)' : 'color-mix(in srgb, var(--primary-color, #03a9f4) 72%, #000)'};
    --b-bad-text: ${morph ? 'var(--rose)' : 'color-mix(in srgb, var(--error-color, #c62828) 70%, var(--primary-text-color, #14202b))'};
    --b-warn: #c77700;
    /* Amber as text, pulled toward the reading colour the same way (on a
       light card 5.5:1; on a dark one it lightens). */
    --b-warn-text: color-mix(in srgb, #c77700 70%, var(--b-text));
    font-family: ${morph ? "'Manrope', sans-serif" : 'inherit'}; color: var(--b-text); }
  .wrap { padding: ${morph ? '4px 2px' : '16px'}; display: grid; gap: 12px; }
  .printer { display: grid; gap: 6px; min-width: 0; }
  .printer + .printer { border-top: 1px solid var(--b-line); padding-top: 12px; }
  .head { display: flex; align-items: center; gap: 8px; min-height: 44px; }
  .name { font-weight: 600; font-size: 16px; flex: 1; min-width: 0;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .state { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--b-muted); white-space: nowrap; }
  .state i { width: 8px; height: 8px; border-radius: 50%; background: var(--b-muted); }
  .state.live i { background: var(--b-live); }
  .state.warn i { background: var(--b-warn); }
  .state.bad { color: var(--b-bad-text); }
  .state.bad i { background: var(--b-bad); }
  /* The picture at a size a dashboard can carry, in the stream's own shape. */
  .cam { position: relative; aspect-ratio: 16 / 9; width: min(100%, 320px); justify-self: center;
    border-radius: 8px; overflow: hidden; background: var(--b-sunk); }
  .cam img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; display: block; }
  .job { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; column-gap: 10px; row-gap: 0; }
  .pct { font-family: ${morph ? "'Bricolage Grotesque', sans-serif" : 'inherit'};
    font-size: 22px; font-weight: 700; line-height: 1.1; font-variant-numeric: tabular-nums; }
  .pct small { font-size: 14px; font-weight: 500; color: var(--b-muted); margin-left: 6px; }
  /* The print's name: the first line, across the whole card (beside Pause
     a long name took four lines on a phone), wrapping between words; the
     percentage and the layer line under it, with Pause beside them. */
  .job .title { grid-row: 1; grid-column: 1 / -1; }
  .job .pct { grid-row: 2; grid-column: 1; }
  .job .muted { grid-row: 3; grid-column: 1; }
  .title { font-size: 14px; font-weight: 600; overflow-wrap: break-word; }
  /* Two lines at most: a name cut short opens on a press, a finger's height
     to press. */
  .title.long summary { list-style: none; cursor: pointer; min-height: 44px; display: flex; align-items: center; }
  .title.long summary::-webkit-details-marker { display: none; }
  .title.long .full, .title.long[open] .short { display: none; }
  .title.long[open] .full { display: inline; }
  .title .short { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
  .job > button { grid-row: 2 / span 2; grid-column: 2; }
  .muted { color: var(--b-muted); font-size: 12px; overflow-wrap: anywhere; }
  .bar { height: 4px; border-radius: 2px; background: var(--b-sunk); overflow: hidden; }
  .bar > i { display: block; height: 100%; background: var(--b-accent); }
  .stats { display: flex; gap: 4px 16px; flex-wrap: wrap; font-size: 12px; color: var(--b-muted); }
  .stats b { font-weight: 600; color: var(--b-text); }
  .ams { display: flex; gap: 6px; flex-wrap: wrap; }
  .tray { display: inline-flex; align-items: center; gap: 4px; font-size: 12px;
    padding: 2px 8px; border: 1px solid var(--b-line); border-radius: 999px; }
  /* A filament's dot is ringed in the faded text colour, so a black one
     shows on a dark card and a white one on a light card. */
  .tray i { width: 10px; height: 10px; border-radius: 50%; border: 1px solid color-mix(in srgb, var(--b-text) 60%, transparent); }
  .tray.active { border-color: var(--b-live); box-shadow: 0 0 0 1px var(--b-live); }
  .controls { display: flex; gap: 6px; flex-wrap: wrap; }
  button, select { font: inherit; font-size: 14px; font-weight: 600; min-height: 44px; padding: 0 16px;
    border-radius: 8px; border: 1px solid var(--b-line); background: var(--b-surface);
    color: var(--b-text); cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
  button.primary { background: var(--b-fill); border-color: var(--b-fill); color: #fff; }
  button.danger { color: var(--b-bad-text); }
  button.armed { background: var(--b-bad); border-color: var(--b-bad); color: #fff; }
  button.more { width: 44px; padding: 0; border-color: transparent; background: transparent;
    font-size: 20px; line-height: 1; color: var(--b-muted); }
  button.more[aria-expanded="true"] { background: var(--b-sunk); color: var(--b-text); }
  /* Everything else, in the card's own flow (nothing floats over a
     dashboard): shut, it takes no room and nothing in it can be reached. */
  .drawer { display: grid; grid-template-rows: 0fr; }
  .drawer > div { min-height: 0; overflow: hidden; display: grid; gap: 8px; }
  .drawer.shut > div { visibility: hidden; }
  .drawer:not(.shut) { grid-template-rows: 1fr; padding: 8px 0 2px; border-top: 1px solid var(--b-line); }
  .err { color: var(--b-bad-text); font-size: 12px; }
  .empty { color: var(--b-muted); }
  .watch { display: grid; gap: 6px; padding: 8px 12px; border-radius: 8px; background: var(--b-sunk); font-size: 14px; }
  .watch.quiet { padding: 0; background: none; color: var(--b-muted); }
  .watch.warn { background: color-mix(in srgb, #f0a63c 20%, var(--b-surface)); }
  .watch.bad { background: color-mix(in srgb, var(--b-bad) 18%, var(--b-surface)); }
  .watch .line { display: flex; align-items: center; gap: 6px; }
  .watch svg { width: 16px; height: 16px; fill: currentColor; flex: none; }
  .watch.bad svg { color: var(--b-bad); }
  .watch.quiet.warn { background: none; }
  .watch.quiet.warn svg { color: var(--b-warn); }
  .watch.quiet.warn .warnword { color: var(--b-warn-text); font-weight: 600; }
  .watch.quiet .line { min-width: 0; align-items: flex-start; }
  .watch.quiet .line svg { margin-top: 2px; }
  .watch.quiet .text { min-width: 0; overflow-wrap: break-word; }
  .watch.quiet .text b { white-space: nowrap; margin-right: 4px; }
  .watch b { font-weight: 700; }
  .watch .say { font-size: 14px; font-weight: 600; }
  .watch.wait { font-size: 16px; }
  .watch.wait .say { font-size: 16px; overflow-wrap: anywhere; }
  .watch.wait button { flex: 1 1 auto; font-size: 16px; }
  .watch .answer { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .watch .answer .muted { flex: 1 1 120px; }
  /* A blind look, or no picture at all: one line, a press opens the rest. */
  .watch.quiet.why summary.line { min-height: 44px; align-items: center; cursor: pointer; list-style: none; }
  .watch.why summary::-webkit-details-marker { display: none; }
  .watch.why summary .text { flex: 1; }
  .watch.quiet.why summary.line svg { margin-top: 0; }
  .watch.why .chev { flex: none; width: 24px; text-align: center; font-size: 20px; line-height: 1; transition: transform .15s; }
  .watch.why[open] .chev { transform: rotate(90deg); }
  .watch.why p, .watch p.after { margin: 0 0 4px 22px; overflow-wrap: break-word; }
  /* Time left and the finish time each stay whole: a line breaks between them. */
  .nw { white-space: nowrap; }
`;

// The shield with a mark while all is well, with "!" when something is wrong
// or the camera could not see: the icon says what the words say.
const SHIELD_ALERT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12,1L3,5V11C3,16.55 6.84,21.74 12,23C17.16,21.74 21,16.55 21,11V5L12,1M11,7H13V13H11V7M11,15H13V17H11V15Z"/></svg>';
const SHIELD_OK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12,1L3,5V11C3,16.55 6.84,21.74 12,23C17.16,21.74 21,16.55 21,11V5L12,1M10,17L6,13L7.41,11.59L10,14.17L16.59,7.58L18,9L10,17Z"/></svg>';
const CAMERA_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.27,2L2,3.27L4.73,6H4A1,1 0 0,0 3,7V17A1,1 0 0,0 4,18H16C16.2,18 16.39,17.92 16.54,17.82L19.73,21L21,19.73M21,6.5L17,10.5V7A1,1 0 0,0 16,6H9.82L21,17.18V6.5Z"/></svg>';
const WATCH_WORDS = { idle: 'On · waiting for a print', watching: 'Watching', looking: 'brAIn is looking', unsure: 'Could not check',
  basic: 'Watching (without brAIn)', warning: 'Warning', failure: 'Print failed', covered: 'Camera covered — not checking',
  dark: 'Too dark to see — not checking', frozen: 'Camera frozen — not checking', no_camera: 'No camera — not checking' };

class BruhBambuCard extends HTMLElement {
  static morph = false;

  setConfig(config) {
    this._config = { show_ams: true, show_controls: true, show_camera: true, ...(config || {}) };
    this._cams = this._cams || {};
    this._armed = null;
    this._open = this._open || new Set();
    this._why = this._why || new Set();
    this._names = this._names || new Set();
    this._key = '';
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
  }

  static getStubConfig() { return {}; }

  getCardSize() { return 3; }

  set hass(hass) {
    this._hass = hass;
    const printers = this._printers();
    const key = JSON.stringify(printers.map((p) => {
      const d = this._detectionOf(p);
      return [p.entity, p.state, p.attrs, d && d.state, d && d.attributes];
    })) + this._armed + [...this._open].join() + JSON.stringify(hass.locale || null) + new Date().toDateString();
    if (key === this._key) return;
    this._key = key;
    this._render(printers);
  }

  _printers() {
    const hass = this._hass;
    if (!hass) return [];
    const wanted = this._config.entity || this._config.entities;
    const ids = wanted ? [].concat(wanted)
      : Object.keys(hass.states).filter((id) => id.startsWith('sensor.')
        && hass.states[id].attributes && hass.states[id].attributes.bruh_bambu_printer
        && hass.states[id].state !== 'removed');
    return ids.map((id) => hass.states[id]).filter(Boolean)
      .map((s) => ({ entity: s.entity_id, state: s.state, attrs: s.attributes }));
  }

  _detectionOf(p) {
    const hass = this._hass;
    const pid = p.attrs.bruh_bambu_printer;
    const id = Object.keys(hass.states).find((e) => e.startsWith('sensor.')
      && hass.states[e].attributes && hass.states[e].attributes.bruh_bambu_detection === pid);
    return id ? hass.states[id] : null;
  }

  _watchHtml(p, id) {
    const d = this._detectionOf(p);
    if (!d || ['off', 'unknown', 'unavailable'].includes(d.state) || this._config.show_detection === false) return '';
    const a = d.attributes;
    const tone = d.state === 'failure' ? 'bad' : ['warning', 'covered', 'dark', 'frozen', 'no_camera'].includes(d.state) ? 'warn' : '';
    if (a.alert_id) {
      const buttons = d.state === 'failure' && a.alert_paused
        ? `<button class="primary" data-alert="resume" data-id="${id}" data-a="${esc(a.alert_id)}">Resume — not a failure</button>
           <button class="${this._armed === `alert:${a.alert_id}` ? 'armed' : 'danger'}" data-alert="stop" data-id="${id}" data-a="${esc(a.alert_id)}">${this._armed === `alert:${a.alert_id}` ? 'Tap again to stop' : 'Stop print'}</button>`
        : `<button data-alert="pause" data-id="${id}" data-a="${esc(a.alert_id)}">Pause print</button>
           <button data-alert="ignore" data-id="${id}" data-a="${esc(a.alert_id)}">Ignore</button>`;
      // What brAIn saw first, then the answers beside the detection's state.
      return `<div class="watch ${tone}"><div class="line">${SHIELD_ALERT}<div class="say">${esc(a.alert)}</div></div><div class="answer"><span class="muted">Failure detection · ${esc(WATCH_WORDS[d.state] || d.state)}</span>${buttons}</div></div>`;
    }
    // No picture comes: nothing is watched, whatever else it would say.
    if (p.attrs.camera_problem) {
      return `<div class="watch quiet warn"><div class="line">${SHIELD_ALERT}<span class="text"><b>Failure detection</b> <span>Can't watch a print until the camera works</span></span></div></div>`;
    }
    // Nothing to answer: one quiet line, and the next look where it is known.
    // The line wraps between words rather than cutting the reason off.
    // A look that could not see (the detector's own decision, `blind`) is a
    // print nobody is watching at that moment, so it warns: "saw nothing"
    // read as all clear. The light being off says so; any other cause says
    // the camera could not see, and the rest (what the camera showed, the
    // look's own summary, and what to do, in the panel's own words:
    // `blind_advice`, watcher.blind_advice) opens under it on a press.
    // Only a print being watched has a last look that is news.
    // After the print (idle) the last look is still news until the next one.
    const blind = a.last_look_decision === 'blind' && ['watching', 'looking', 'basic', 'idle'].includes(d.state);
    const dark = blind || d.state === 'dark';
    const lightOff = dark && p.attrs.chamber_light === false;
    const next = a.next_look_layer ? `the next look is at layer ${a.next_look_layer}` : 'it looks again later in the print';
    const why = String(a.last_look || '').trim().replace(/[.\s]+$/, '');
    // A look that saw the print but could not tell (a bed seen edge-on) is
    // calm the same way, and says which look it was.
    const unsure = d.state === 'unsure';
    // The "!" shield for any look that could not see; its colour says how much it matters.
    const shield = tone || lightOff || blind || unsure ? SHIELD_ALERT : SHIELD_OK;
    if (blind && !lightOff) {
      // A glance card says it in one line; what the camera showed and what
      // to do (the panel's words) open under it on a press.
      const more = `${why ? `${why}. ` : ''}${a.blind_advice || `Nothing is needed; ${next}.`}`;
      // Once the print is over the card has the room (no progress, no
      // Pause), so what to check is said outright, not behind a press.
      if (d.state === 'idle') {
        return `<div class="watch quiet warn"><div class="line">${shield}<span class="text"><b>Failure detection</b> <span class="warnword">Camera couldn't see the last print</span></span></div><p class="after">${esc(more)}</p></div>`;
      }
      const key = p.attrs.bruh_bambu_printer;
      return `<details class="watch quiet warn why" data-why="${esc(key)}"${this._why.has(key) ? ' open' : ''}><summary class="line">${shield}<span class="text"><b>Failure detection</b> <span class="warnword">Camera can't see the plate</span></span><span class="chev" aria-hidden="true">›</span></summary><p>${esc(more)}</p></details>`;
    }
    const words = lightOff ? "Couldn't see the print — light is off"
      // The last part is still on the plate: that is what it waits for, and
      // the line above says so (_plateHtml).
      : d.state === 'idle' && onPlate(p, d) ? 'On'
      : unsure ? `The look${a.last_look_layer ? ` at layer ${a.last_look_layer}` : ''} couldn't check the print; ${next}.`
        : `${WATCH_WORDS[d.state] || d.state}${d.state === 'watching' && a.next_look_layer ? ` · next look at layer ${a.next_look_layer}` : ''}`;
    return `<div class="watch quiet ${tone || (lightOff ? 'warn' : '')}"><div class="line" title="${esc(a.sentence || words)}">${shield}<span class="text"><b>Failure detection</b> <span>${esc(words)}</span></span></div></div>`;
  }

  // A print asked for from outside the app that waits for a clear plate (the
  // app's own sentence), and its two answers. Whether detection is on has
  // nothing to do with it.
  _waitHtml(a, id) {
    const w = a.waiting_print;
    if (!w || a.printing) return '';
    const off = this._answered === w.id ? ' disabled' : '';
    return `<div class="watch warn wait"><div class="say">${esc(w.sentence)}</div><div class="answer">
      <button class="primary" data-alert="start_waiting" data-id="${id}" data-a="${esc(w.id)}" data-once="${esc(w.id)}"${off}>Plate is clear, start it</button>
      <button data-alert="drop_waiting" data-id="${id}" data-a="${esc(w.id)}" data-once="${esc(w.id)}"${off}>Don't print it</button></div></div>`;
  }

  // A print that is over and still on the plate: the panel's one instruction
  // and its button. Not beside a print that waits for the plate: that one asks
  // the same question, and its answer starts it. Whether detection is on, or
  // shown on this card, has nothing to do with it.
  _plateHtml(p, detection, id) {
    const a = p.attrs;
    const key = `plate:${a.bruh_bambu_printer}:${a.ended_at || a.file}`;
    if (!onPlate(p, detection)) {
      if (this._answered === key) this._answered = null;
      return '';
    }
    if (a.waiting_print) return '';
    const press = window.matchMedia('(pointer: coarse)').matches ? 'tap' : 'click';
    return `<div class="watch wait"><div class="say">Take the part off, then ${press} Plate is clear.</div><div class="answer">
      <button class="primary" data-alert="plate_clear" data-id="${id}" data-once="${esc(key)}"${this._answered === key ? ' disabled' : ''}>Plate is clear</button></div></div>`;
  }

  // The camera sends nothing: one line, and a press opens what to check.
  _noCameraHtml(a) {
    const { line, more } = cameraProblem(a, this._hass);
    const key = `camera:${a.bruh_bambu_printer}`;
    return `<details class="watch quiet warn why" data-why="${esc(key)}"${this._why.has(key) ? ' open' : ''}><summary class="line">${CAMERA_OFF}<span class="text warnword">${esc(line)}</span><span class="chev" aria-hidden="true">›</span></summary><p>${esc(more)}</p></details>`;
  }

  _cameraOf(p) {
    const hass = this._hass;
    const reg = hass.entities || {};
    const device = reg[p.entity] && reg[p.entity].device_id;
    if (!device) return null;
    // The live camera, not the Last print check one on the same device.
    const id = Object.keys(reg).find((e) => e.startsWith('camera.') && reg[e].device_id === device
      && !(reg[e].translation_key === 'last_check' || /_last_print_check$/.test(e)));
    return id && hass.states[id] ? id : null;
  }

  _camImg(id) {
    let cam = this._cams[id];
    if (!cam) {
      const img = document.createElement('img');
      img.alt = '';
      cam = this._cams[id] = { img, timer: null };
    }
    if (!cam.timer) {
      // The proxy's token rotates, so the address is read fresh each time.
      const tick = () => {
        const state = this._hass && this._hass.states[id];
        const base = state && state.attributes.entity_picture;
        if (!(this.isConnected && base && document.visibilityState === 'visible')) {
          cam.timer = setTimeout(tick, 2000);
          return;
        }
        // Decoded off screen and swapped in whole: setting the visible
        // image's src blanked it while each frame loaded, so the feed flashed.
        const next = new Image();
        next.src = `${base}${base.includes('?') ? '&' : '?'}t=${Date.now()}`;
        next.decode().then(() => {
          next.alt = cam.img.alt;
          next.className = cam.img.className;
          if (cam.img.isConnected) cam.img.replaceWith(next);
          cam.img = next;
          // The box keeps the stream's own shape (16:9 or 4:3).
          if (next.naturalWidth && next.naturalHeight) {
            cam.ratio = `${next.naturalWidth} / ${next.naturalHeight}`;
            const box = next.parentElement;
            if (box) box.style.aspectRatio = cam.ratio;
          }
        }, () => {})
          .finally(() => { cam.timer = setTimeout(tick, 2000); });
      };
      tick();
    }
    return cam.img;
  }

  disconnectedCallback() {
    for (const cam of Object.values(this._cams || {})) { clearTimeout(cam.timer); cam.timer = null; }
  }

  connectedCallback() {
    if (this._hass) { this._key = ''; this.hass = this._hass; }
  }

  _call(service, data) {
    return this._hass.callService(DOMAIN, service, data).catch((e) => {
      this._error = e.message || String(e);
      this._answered = null;
      this._key = '';
      this.hass = this._hass;
    });
  }

  _stop(p) {
    const id = p.attrs.bruh_bambu_printer;
    if (this._armed === id) {
      this._armed = null;
      this._call('stop_print', { printer: id });
      return;
    }
    this._armed = id;
    this._key = '';
    this.hass = this._hass;
    clearTimeout(this._disarm);
    this._disarm = setTimeout(() => { this._armed = null; this._key = ''; this.hass = this._hass; }, 4000);
  }

  // The job's name: two lines at most. A name cut short, or a job of many
  // plates said as its first plate "+N more", is a press that opens it
  // whole (kept open across redraws); one that fits stays plain text. The
  // cut is measured once the card is drawn (_render).
  _titleHtml(a, live, whole = false) {
    const name = jobName(a.file, live ? 'This print' : 'Last print');
    const key = `${a.bruh_bambu_printer}\n${a.file}`;
    if (!whole && name.short === name.full && !this._names.has(key)) {
      return `<span class="title" data-clip="${esc(a.bruh_bambu_printer)}"><span class="short">${esc(name.full)}</span></span>`;
    }
    return `<details class="title long" data-name="${esc(key)}"${this._names.has(key) ? ' open' : ''}><summary><span class="short">${esc(name.short)}</span><span class="full">${esc(name.full)}</span></summary></details>`;
  }

  _render(printers) {
    const morph = this.constructor.morph;
    const cfg = this._config;
    const body = printers.length ? printers.map((p) => {
      const a = p.attrs;
      const live = a.printing;
      const id = esc(a.bruh_bambu_printer);
      const offline = p.state === 'offline';
      const tone = ['offline', 'unknown', 'removed', 'failed'].includes(p.state) ? 'bad'
        : p.state === 'pause' ? 'warn' : live ? 'live' : '';
      const open = this._open.has(a.bruh_bambu_printer);
      const trays = [...(Array.isArray(a.ams) ? a.ams : []), ...(a.external_spool ? [a.external_spool] : [])];
      const ams = cfg.show_ams && trays.length
        ? `<div class="ams">${trays.map((t) => `<span class="tray${a.active_tray === t.slot ? ' active' : ''}" title="${esc(t.name || t.type)}"><i style="background:${esc(t.colour || 'transparent')}"></i>${t.slot === 'external' ? 'Ext' : t.slot >= 512 ? `HT ${Math.floor(t.slot / 4) - 127}` : t.slot + 1} ${esc(filamentType(t.type))}${t.remaining != null ? ` ${t.remaining}%` : ''}</span>`).join('')}</div>` : '';
      const camId = cfg.show_camera && !offline ? this._cameraOf(p) : null;
      // No picture comes: a line under the print says so, never an old one.
      const cam = camId && !a.camera_problem ? `<div class="cam" data-cam="${esc(camId)}"></div>` : '';
      const noCam = camId && a.camera_problem ? this._noCameraHtml(a) : '';
      const detection = this._detectionOf(p);
      // An open alert brings its own Pause: the card's moves to the drawer.
      const alertPause = detection && detection.attributes.alert_id && !(detection.state === 'failure' && detection.attributes.alert_paused);
      const pauseBtn = cfg.show_controls && !offline ? (p.state === 'pause'
        ? `<button class="primary" data-act="resume_print" data-id="${id}">Resume</button>`
        : live ? `<button data-act="pause_print" data-id="${id}">Pause</button>` : '') : '';
      const armed = this._armed === a.bruh_bambu_printer;
      const drawerControls = cfg.show_controls ? (offline
        ? `<div class="controls"><button data-act="reconnect" data-id="${id}">Reconnect</button></div>`
        : `<div class="controls">
          ${alertPause ? pauseBtn : ''}
          ${live ? `<button class="${armed ? 'armed' : 'danger'}" data-stop="${id}">${armed ? 'Tap again to stop' : 'Stop'}</button>` : ''}
          ${live ? `<select data-speed="${id}" aria-label="Speed">${SPEEDS.map((sp) => `<option value="${sp}" ${sp === a.speed ? 'selected' : ''}>${cap(sp)}</option>`).join('')}</select>` : ''}
          <button data-light="${id}" data-on="${a.chamber_light ? '0' : '1'}">${a.chamber_light ? 'Light off' : 'Light on'}</button>
          <button data-act="refresh" data-id="${id}" title="Ask for a full report (after changing a spool)">Refresh</button>
          ${a.connection_error ? `<button data-act="reconnect" data-id="${id}">Reconnect</button>` : ''}
        </div>`) : '';
      const pct = a.progress != null && live ? a.progress : null;
      // A print that is over is said as over, with when: a big 100%, the
      // last layer and a full bar read as a print still at its end. The pill
      // says Finished, Failed or Ready, so this line does not say it again.
      const ended = !live && (p.state === 'finish' || p.state === 'failed') && a.file;
      // The time left beside the percentage, the finish time on the layer
      // line: both short, so neither wraps in the column Pause leaves.
      const left = a.remaining_min != null && live ? `${duration(a.remaining_min)} left` : '';
      const done = a.remaining_min != null && live ? finishAt(a.remaining_min, this._hass) : '';
      const job = ended ? `<div class="job">
          ${this._titleHtml(a, live)}
          <span class="muted"><span class="nw">Last print</span>${a.ended_at ? ` · <span class="nw">ended ${esc(endedAgo(a.ended_at))}</span>` : ''}</span>
        </div>`
        : live || pct != null ? `<div class="job">
          <span class="pct">${pct != null ? `${pct}%` : ''}${left ? `<small class="nw">${esc(left)}</small>` : ''}</span>
          ${a.file ? this._titleHtml(a, live) : ''}
          <span class="muted">${[a.layer != null && a.total_layers ? `layer ${a.layer}/${a.total_layers}` : '', done ? `done ${done}` : '', live && a.stage !== stateWord(p, detection) ? a.stage : ''].filter(Boolean).map((t) => `<span class="nw">${esc(t)}</span>`).join(' · ')}</span>
          ${alertPause ? '' : pauseBtn}
        </div>
        <div class="bar"><i style="width:${Math.max(0, Math.min(100, a.progress || 0))}%"></i></div>`
        : pauseBtn ? `<div class="controls">${pauseBtn}</div>` : '';
      const drawer = ams || drawerControls;
      return `<div class="printer">
        <div class="head"><span class="name">${esc(a.printer_name || a.friendly_name)}</span>
          <span class="state ${tone}"><i></i>${esc(stateWord(p, detection))}</span>
          ${drawer ? `<button class="more" data-more="${id}" aria-expanded="${open}" aria-label="More for ${esc(a.printer_name || a.friendly_name)}">⋯</button>` : ''}</div>
        ${cam}
        ${job}
        ${this._waitHtml(a, id)}
        ${this._plateHtml(p, detection, id)}
        ${noCam}
        ${this._watchHtml(p, id)}
        <div class="stats"><span>Nozzle <b>${temp(a.nozzle_c, a.nozzle_target_c)}</b></span>
          <span>Bed <b>${temp(a.bed_c, a.bed_target_c)}</b></span>
          ${a.chamber_c != null ? `<span>Chamber <b>${temp(a.chamber_c)}</b></span>` : ''}
          ${a.hms_count ? `<span class="err">${a.hms_count} printer message${a.hms_count > 1 ? 's' : ''}</span>` : ''}</div>
        ${a.connection_error ? `<div class="err">${esc(a.connection_error)}</div>` : ''}
        ${drawer ? `<div class="drawer${open ? '' : ' shut'}"${open ? '' : ' aria-hidden="true"'}><div>${drawerControls}${ams}</div></div>` : ''}
      </div>`;
    }).join('') : `<div class="empty">No printers yet. Add one on the BRUH Bambu Studio panel's Printers tab.</div>`;
    const inner = `<div class="wrap">${cfg.title ? `<div class="name">${esc(cfg.title)}</div>` : ''}${body}
      ${this._error ? `<div class="err">${esc(this._error)}</div>` : ''}</div>`;
    this.shadowRoot.innerHTML = `<style>${css(morph)}</style>${morph ? inner : `<ha-card>${inner}</ha-card>`}`;
    this.shadowRoot.querySelectorAll('[data-cam]').forEach((box) => {
      box.prepend(this._camImg(box.dataset.cam));
      const ratio = this._cams[box.dataset.cam] && this._cams[box.dataset.cam].ratio;
      if (ratio) box.style.aspectRatio = ratio;
    });
    this.shadowRoot.querySelectorAll('[data-clip]').forEach((t) => {
      const shown = t.firstElementChild;
      if (shown.scrollHeight <= shown.clientHeight + 1) return;
      const p = printers.find((x) => String(x.attrs.bruh_bambu_printer) === t.dataset.clip);
      if (p) t.outerHTML = this._titleHtml(p.attrs, p.attrs.printing, true);
    });
    this.shadowRoot.querySelectorAll('[data-name]').forEach((d) => d.addEventListener('toggle', () => {
      if (d.open) this._names.add(d.dataset.name); else this._names.delete(d.dataset.name);
    }));
    this.shadowRoot.querySelectorAll('[data-why]').forEach((d) => d.addEventListener('toggle', () => {
      // Kept across redraws, so a new reading does not shut it.
      if (d.open) this._why.add(d.dataset.why); else this._why.delete(d.dataset.why);
    }));
    this.shadowRoot.querySelectorAll('[data-more]').forEach((b) => b.addEventListener('click', () => {
      const key = printers.find((p) => esc(p.attrs.bruh_bambu_printer) === b.dataset.more).attrs.bruh_bambu_printer;
      if (this._open.has(key)) this._open.delete(key); else this._open.add(key);
      this._key = '';
      this.hass = this._hass;
    }));
    this.shadowRoot.querySelectorAll('[data-act]').forEach((b) => b.addEventListener('click', () =>
      this._call(b.dataset.act, { printer: b.dataset.id })));
    this.shadowRoot.querySelectorAll('[data-alert]').forEach((b) => b.addEventListener('click', () => {
      // Stop takes two presses here too (no dialog: Morph forbids floating ones).
      if (b.dataset.alert === 'stop' && this._armed !== `alert:${b.dataset.a}`) {
        this._armed = `alert:${b.dataset.a}`;
        this._key = '';
        this.hass = this._hass;
        clearTimeout(this._disarm);
        this._disarm = setTimeout(() => { this._armed = null; this._key = ''; this.hass = this._hass; }, 4000);
        return;
      }
      this._armed = null;
      if (b.dataset.once) {
        // Answered once: the buttons rest until the app has taken it.
        this._answered = b.dataset.once;
        this._key = '';
        this.hass = this._hass;
      }
      const sent = this._call('print_alert_action', { printer: b.dataset.id, action: b.dataset.alert, alert: b.dataset.a });
      // The plate can be seen to hold a print again before this card heard that
      // it was clear, and then there is something to press again.
      if (b.dataset.alert === 'plate_clear') {
        const once = b.dataset.once;
        sent.then(() => setTimeout(() => {
          if (this._answered !== once) return;
          this._answered = null;
          this._key = '';
          this.hass = this._hass;
        }, PLATE_REST_MS));
      }
    }));
    this.shadowRoot.querySelectorAll('[data-stop]').forEach((b) => b.addEventListener('click', () =>
      this._stop(printers.find((p) => p.attrs.bruh_bambu_printer === b.dataset.stop))));
    this.shadowRoot.querySelectorAll('[data-speed]').forEach((s) => s.addEventListener('change', () =>
      this._call('set_speed', { printer: s.dataset.speed, speed: s.value })));
    this.shadowRoot.querySelectorAll('[data-light]').forEach((b) => b.addEventListener('click', () =>
      this._call('set_light', { printer: b.dataset.light, on: b.dataset.on === '1' })));
    this._error = '';
  }
}

class MorphBambuPrinter extends BruhBambuCard {
  static morph = true;
}

// Only once Home Assistant's root element exists: the frontend swaps in its own
// element registry while it starts, and a card defined before that is lost
// ("Custom element doesn't exist"). The timer is for a page that has no root.
// Guarded: a file loaded twice may define a name only once.
Promise.race([
  customElements.whenDefined('home-assistant'),
  new Promise((done) => { setTimeout(done, 10000); }),
]).then(() => {
  for (const [name, cls] of [['bruh-bambu-card', BruhBambuCard], ['morph-bambu-printer', MorphBambuPrinter]]) {
    if (!customElements.get(name)) customElements.define(name, cls);
  }
});

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === 'bruh-bambu-card')) {
  window.customCards.push({
    type: 'bruh-bambu-card',
    name: 'BRUH Bambu printers',
    description: 'Camera, progress, time left, temperatures, AMS and print failure detection for your Bambu Lab printers, with pause, resume, stop, speed, light and refresh.',
    preview: true,
  });
}
