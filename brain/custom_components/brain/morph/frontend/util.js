// Small shared helpers: escaping, colour, time, and the icon set.
//
// Icons follow the design's rule: a still outline plus ONE moving part that
// tells the state (a bulb's rays breathe when it is on, fan blades spin at
// speed, a shackle lifts when unlocked). They respect reduced motion through
// the stylesheet.

export const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const attr = esc;

// The household's name for the assistant, as every Morph surface says it
// (`features.name` from morph/load: "brAIn" while Personality is off or before
// the first load). A page that has it calls `setHouseName`; `speakHtml` says
// it over the product's name in what a surface draws.
let HOUSE_NAME = 'brAIn';
export const houseName = () => HOUSE_NAME;
export function setHouseName(load) {
  const n = load && load.features && typeof load.features.name === 'string' ? load.features.name.trim() : '';
  HOUSE_NAME = n || 'brAIn';
  return HOUSE_NAME;
}

// What stands in curly quotes is somebody's exact words, and stays as said;
// so does brAIn where the add-on is meant, its version and settings, a
// restart, an update (`personality._WORD`'s shapes; change them together).
const PRODUCT = new RegExp([
  String.raw`\u201c[^\u201d]*\u201d`,
  String.raw`\x60[^\x60]*\x60`,
  String.raw`\b\w+://[^\s<>\x22\x27\u201c\u201d\x60]+`,
  String.raw`[/\\.:@-]brAIn\b`,
  String.raw`\bbrAIn(?=[/\\@-]|[.:]\w| --\w)`,
  String.raw`\bbrAIn(?:['\u2019]s)? (?:custom |new |latest |own )?(?:add-on|app|integration|panel|version|release|code|settings|options|log)\b`,
  String.raw`\bbrAIn(?= v?\d+\.\d| (?:[\u203a>\u2192]|&gt;) (?:\u2699|[Ss]ettings\b))`,
  String.raw` (?:[\u203a>\u2192]|&gt;) brAIn\b`,
  String.raw`\b(?:[Oo]lder|[Nn]ewer) brAIn\b`,
  String.raw`(?:\b[Ss]ettings|\u2699) in brAIn\b`,
  String.raw`\b[Ii]n brAIn(?=, (?:open )?(?:[Ss]ettings\b|\u2699))`,
  String.raw`\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall(?:ation)?|[Vv]ersion|[Rr]elease)s? (?:of|to|for) brAIn\b(?!['\u2019]s)`,
  String.raw`\b(?:[Aa]n?|[Tt]he|[Tt]his|[Tt]hat|[Ee]ach|[Ee]very|[Ll]ast|[Nn]ext|[Nn]ew|[Rr]ecent) (?:brAIn )?(?:restart|update|upgrade|install)\b(?! (?:of|to|for) brAIn)`,
  String.raw`\b(?:[Rr]estart(?:ed|ing)|[Uu]pdat(?:ed|ing)|[Uu]pgrad(?:ed|ing)|(?:[Rr]e)?[Ii]nstall(?:ed|ing)|[Rr]eload(?:ed|ing)) (?:Home Assistant (?:and|or) )?brAIn\b(?!['\u2019]s)`,
  String.raw`\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall|[Rr]eload|[Ll]oad) (?:Home Assistant (?:and|or) )?brAIn(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b)`,
  String.raw`\bbrAIn (?:is|was|been|has been|had been|gets|got|is being) (?:restarted|updated|upgraded|installed|reinstalled|reloaded)\b`,
  String.raw`\bbrAIn is (?:restarting|updating)(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:itself|now|again|and|to v?\d)\b)`,
  String.raw`(?:^|[.,;:!?(>\u2013\u2014] ?|\b(?:[Ww]hen|[Aa]fter|[Bb]efore|[Bb]ecause|[Ss]ince|[Ww]hile|[Ii]f|[Uu]ntil|[Oo]nce|[Aa]s|and|but|that|time) )brAIn (?:has |had |has to |needs to |will |must )?restart(?:s|ed)?(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b| [a-z]+ly\b)`,
  String.raw`\bbrAIn (?:has )?updated (?=itself\b|to v?\d)`,
  String.raw`\bbrAIn needs (?:a restart|an update|restarting|updating)\b`,
].join('|').replace(/^(.*)$/, '($1)|\\bbrAIn\\b'), 'g');
const speakWith = (t, name) => t.replace(PRODUCT, (m, kept) => (kept ? m : name));
export const speakText = (t, name = HOUSE_NAME) => (!t || !name || name === 'brAIn' ? t : speakWith(String(t), name));

// "brAIn" (that spelling, as a word: `brain` is a path or a command) becomes
// the name in drawn markup, attributes such as a placeholder or aria-label
// included. What is typed in a textarea (its content) is never touched; its
// own opening tag, where the placeholder lives, is spoken like any other.
export function speakHtml(html, name = HOUSE_NAME) {
  if (!html || !name || name === 'brAIn' || String(html).indexOf('brAIn') < 0) return html;
  const safe = esc(name);
  const say = (t) => speakWith(t, safe);
  return String(html).split(/(<textarea[^>]*>[\s\S]*?<\/textarea>)/).map((part, i) => {
    if (!(i % 2)) return say(part);
    const open = part.indexOf('>') + 1;
    return say(part.slice(0, open)) + part.slice(open);
  }).join('');
}
export const mix = (c, p, base) => `color-mix(in oklab, ${c} ${p}%, ${base || 'transparent'})`;
export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const HUES = ['amber', 'sand', 'sky', 'violet', 'teal', 'lime', 'rose', 'peach', 'indigo'];
export const hue = (h) => `var(--${HUES.includes(h) ? h : 'sky'})`;

export const domainOf = (eid) => String(eid || '').split('.')[0];

// The 12- or 24-hour clock chosen in the person's Home Assistant profile;
// 0, nothing chosen there, is the browser's own.
let CLOCK = 0;
export function setClock(hass) {
  const tf = String(((hass || {}).locale || {}).time_format || '');
  CLOCK = tf === '12' ? 12 : tf === '24' ? 24 : 0;
  STARTING = ['NOT_RUNNING', 'STARTING'].includes(((hass || {}).config || {}).state);
  if (hass && hass.callWS) HASS = hass;
}
const cycle = () => (CLOCK ? { hourCycle: CLOCK === 24 ? 'h23' : 'h12' } : {});
export const clock24 = () => (CLOCK ? CLOCK === 24 : new Intl.DateTimeFormat([], { hour: 'numeric' }).resolvedOptions().hour12 === false);

export function clock(d) {
  const dt = d instanceof Date ? d : new Date(d);
  if (isNaN(dt)) return '';
  return dt.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', ...cycle() });
}

// The hour a time is in: "6 PM", or "18:00" on a 24-hour clock.
export function hourWord(d) {
  const dt = d instanceof Date ? d : new Date(d);
  return clock24() ? String(dt.getHours()).padStart(2, '0') + ':00' : dt.toLocaleTimeString([], { hour: 'numeric', ...cycle() });
}

export function ago(iso) {
  const t = new Date(iso).getTime();
  if (!t) return '';
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' d ago';
}

// When something happened, in one style for every card: "9:14 PM", "last
// night 12:44 AM" (before 5 AM today, said from noon), "yesterday 9:10 PM"
// at any hour, as the card rules (AGENTS.md) say it, then "Nov 18, 8:12 PM"
// within the week, "Oct 2" before it ("Oct 2, 2025" in another year). Never
// a bare weekday: "last on Tue 8:12 PM" read as next Tuesday. Takes a
// Date, milliseconds or an ISO string; '' for anything that is not a time.
export function pastWhen(t) {
  const d = t instanceof Date ? t : new Date(typeof t === 'string' ? Date.parse(t) : t);
  if (t == null || t === '' || isNaN(d)) return '';
  const now = new Date();
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const dd = Math.round((day(now) - day(d)) / 86400000);
  const hm = clock(d);
  if (dd <= 0) return now.getHours() >= 12 && d.getHours() < 5 ? 'last night ' + hm : hm;
  if (dd === 1) return 'yesterday ' + hm;
  const date = d.toLocaleDateString([], { month: 'short', day: 'numeric', ...(d.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}) });
  return dd < 7 ? date + ', ' + hm : date;
}

export function since(iso) {
  const w = pastWhen(iso);
  return w ? 'since ' + w : '';
}

// Home Assistant gives every entity a new `last_changed` as it comes back from
// a restart, so a time from its start says when it came back, never when the
// thing happened. The integration says when it last started (`started` in
// morph/load and morph/types: `boot`, and `ready` once it is up, in seconds),
// and devices go on coming back for a while after. Every place that says when
// something changed asks here: for such a time the recorder is asked when it
// really changed (`realSince`), and until it answers, or where it cannot say,
// the time is '' and the state is said without one. With no start known (an
// older integration, or one added while Home Assistant was running) every time
// is read as it stands. While Home Assistant is still starting (its own
// `config.state`, `setClock`) none is told.
// `acrossStart` is a record's rows without the breaks a start put in them, so
// a thing that came back as it was is one stretch, and one that came back
// different changed. With `any`, without every break the thing came back from:
// a device that lost its connection gets a new `last_changed` as it answers
// again too.
const COMING_BACK_MS = 3 * 60000;
let HASS = null;
let START = null; // [boot, the end of coming back, up], in ms
let STARTING = false;
// What lost its connection and came back as it was has such a time too, and
// `BACK` holds when it came back and since when it was so (null: nobody saw).
let BACK = {};
export function setStarted(load) {
  const s = (load && load.started) || null;
  const was = JSON.stringify([START, BACK]); const start = String(START);
  START = s && s.boot > 0 ? [Math.floor(s.boot * 1000), s.ready ? s.ready * 1000 + COMING_BACK_MS : Infinity, s.ready ? s.ready * 1000 : Infinity] : null;
  BACK = (load && load.back) || {};
  if (String(START) !== start) TIMES.clear();
  if (JSON.stringify([START, BACK]) !== was) window.dispatchEvent(new Event('morph-data'));
}
function cameBack(rows) {
  BACK = { ...BACK, ...rows };
  window.dispatchEvent(new Event('morph-data'));
}
export const fromStart = (t) => !!START && t >= START[0] && t <= START[1];
export function toldAt(v) {
  const t = typeof v === 'number' ? v : Date.parse(v || '');
  return t && !STARTING && !fromStart(t) ? t : '';
}
// A state's own time, and that time where it says when the thing changed: ''
// when it is only when it came back.
const stampOf = (st) => Date.parse((st && (st.last_changed || st.last_updated)) || '') || 0;
function sureAt(st) {
  const t = stampOf(st);
  const back = st && own(BACK, st.entity_id);
  return back && Math.abs(back[0] * 1000 - t) < 2 ? (back[1] ? toldAt(back[1] * 1000) : '') : toldAt(t || '');
}
// When it became what it is, in ms, or ''. A measured number is not looked up
// unless `any` asks for it: its week in the recorder is long, and no card says
// since when a number has been what it is.
export function changedAt(st, any) {
  const t = sureAt(st);
  if (t || !st || !stampOf(st) || STARTING || (!any && isFinite(parseFloat(st.state)))) return t;
  return recordAt(st);
}
// Whether `changedAt` had to look past the state's own time.
export const onlyBack = (st) => !!stampOf(st) && sureAt(st) !== stampOf(st);

// The recorder's answers, by entity and the time that says nothing: a state
// that changes again has a time of its own and is not looked up. All that one
// drawing asks for goes out together, a moment later, so no drawing waits for
// it. A change is in the record some seconds after it happens, so a time that
// fresh waits that long, and a record that does not hold the state as it is
// now is read again. Each time is asked for three times at the most, whatever
// comes of it, and the rounds after the first few wait, each twice as long as
// the last up to ten minutes, until it has been quiet: devices that keep
// dropping out would otherwise ask as often as they do.
const TIMES = new Map(); // entity id -> { stamp, at, tries, next }: `next` null once nothing more is asked
const RECORD_MS = 10 * 86400000; // what Home Assistant keeps unless told otherwise
const RECORD_LAG_MS = 10000;
const RECORD_WAIT_MS = 60000; // a request with no answer by then has failed
const RECORD_AT_ONCE = 50;
const RECORD_REST_MS = 600000;
let asking = false; let timer = 0; let timerAt = 0; let rounds = 0; let restUntil = 0;
function planRecord() {
  const next = [...TIMES.values()].filter((h) => h.next != null).map((h) => h.next);
  if (asking || !next.length || !HASS) return;
  const at = Math.max(Date.now() + 30, restUntil, Math.min(...next));
  if (timer && timerAt <= at) return;
  clearTimeout(timer); timerAt = at; timer = setTimeout(askRecord, at - Date.now());
}
function recordAt(st) {
  const stamp = stampOf(st); let hit = TIMES.get(st.entity_id);
  if (!hit || hit.stamp !== stamp) {
    const now = Date.now();
    TIMES.set(st.entity_id, hit = { stamp, at: '', tries: 0, next: now + (Math.abs(now - stamp) < RECORD_LAG_MS ? RECORD_LAG_MS : 0) });
  }
  if (hit.next != null) planRecord();
  return hit.at;
}
// Home Assistant's own start puts `sun.sun` back as it was, a row that says no
// change, so its rows tell the starts the record holds.
const WITNESS = 'sun.sun';
const rowsOf = (list) => (list || []).map((x) => ({ s: x.s, t: ((x.lc != null ? x.lc : x.lu) || 0) * 1000 }));
const startsIn = (rows) => rows.filter((r, i) => i && r.s === rows[i - 1].s).map((r) => r.t);
async function askRecord() {
  const H = HASS; const now = Date.now(); let news = false; let failed = false;
  timer = 0; asking = true;
  if (now > restUntil + RECORD_REST_MS) rounds = 0;
  // One that changed again, or is gone from Home Assistant, is nothing to ask.
  TIMES.forEach((h, e) => { if (!H.states[e] || stampOf(H.states[e]) !== h.stamp) TIMES.delete(e); });
  const due = [...TIMES].filter(([, h]) => h.next != null && h.next <= now);
  for (let i = 0; i < due.length && !failed; i += RECORD_AT_ONCE) {
    const part = due.slice(i, i + RECORD_AT_ONCE); let got = null; let late = 0;
    // Counted before it is sent, so nothing that happens meanwhile sends it again.
    part.forEach(([, h]) => { h.tries += 1; h.next = null; });
    const ids = part.map(([e]) => e);
    try {
      got = await Promise.race([
        H.callWS({ type: 'history/history_during_period', start_time: new Date(now - RECORD_MS).toISOString(), end_time: new Date(now).toISOString(), entity_ids: H.states[WITNESS] && !ids.includes(WITNESS) ? [...ids, WITNESS] : ids, minimal_response: false, no_attributes: true, significant_changes_only: true }),
        new Promise((_, no) => { late = setTimeout(() => no(new Error('no answer')), RECORD_WAIT_MS); }),
      ]);
    } catch (e) { failed = true; } // the recorder is not up yet, or not here: asked again below
    clearTimeout(late);
    const starts = got ? startsIn(rowsOf(got[WITNESS])) : [];
    part.forEach(([eid, hit]) => {
      if (TIMES.get(eid) !== hit) return; // asked for another time meanwhile, or not at all
      const st = HASS.states[eid];
      if (!st || stampOf(st) !== hit.stamp) { TIMES.delete(eid); return; }
      const at = got ? realSince(rowsOf(got[eid]), st.state, starts) : null;
      hit.at = at || '';
      if (at == null && hit.tries < 3) hit.next = Date.now() + (got ? RECORD_LAG_MS : RECORD_WAIT_MS);
      news = news || !!at;
    });
  }
  asking = false;
  if (due.length) rounds += 1;
  restUntil = Date.now() + Math.max(failed ? RECORD_WAIT_MS : 0, rounds < 4 ? 0 : Math.min(RECORD_REST_MS, RECORD_LAG_MS * 2 ** (rounds - 4)));
  planRecord();
  if (news) window.dispatchEvent(new Event('morph-data'));
}
// When a thing became `state`, from its rows in the record ({s, t}, oldest
// first), for one whose own time is only when it came back. What was not
// answering is no change, and nor is what Home Assistant puts back as it
// starts; what changed once it was up changed then. '' where the record cannot
// say: it does not go back far enough, or the thing answered as something else
// after a silence or a start, and changed at some time while nobody listened.
// `starts` are the starts before this one the record knows of. null when the
// record does not hold the state yet.
export function realSince(rows, state, starts = []) {
  const blank = (r) => UNAVAILABLE.includes(String(r.s));
  const known = rows.map((r, i) => ({ s: r.s, t: r.t, i })).filter((r) => !blank(r));
  // Not answering now: since the first row of the silence, unless Home
  // Assistant was starting and it never came back.
  if (blank({ s: state })) {
    if (!rows.length || !blank(rows[rows.length - 1])) return null;
    const first = known.length ? rows[known[known.length - 1].i + 1] : null;
    return first && !fromStart(first.t) ? first.t : '';
  }
  if (!known.length || known[known.length - 1].s !== state) return rows.length ? null : '';
  const [boot, , up] = START || [Infinity, 0, Infinity];
  const b = known.findIndex((r) => r.t >= boot);
  // A state worked out from others passes through another one while they come
  // back. As before by the time Home Assistant is up: it never changed.
  if (b > 0 && known[b].s !== known[b - 1].s) {
    const again = known.findIndex((r, k) => k > b && r.s === known[b - 1].s && r.t <= up);
    if (again > 0) known.splice(b, again - b);
  }
  let i = known.length - 1;
  while (i > 0 && known[i].s === known[i - 1].s) i -= 1;
  const r = known[i];
  if (i < 1) return '';
  if (r.t > up) return r.t;
  if (r.t >= boot) {
    // While it was starting: only a change from what it had put back is one.
    const was = known[i - 1];
    return was.t >= boot && known.slice(0, i).filter((x) => x.t < boot).pop()?.s !== r.s && !blank(rows[r.i - 1]) ? r.t : '';
  }
  return blank(rows[r.i - 1]) || starts.some((t) => t < boot && r.t > t - 60000 && r.t < t + COMING_BACK_MS) ? '' : r.t;
}
export function acrossStart(rows, any) {
  const blank = (r) => UNAVAILABLE.includes(String(r.s));
  let last = rows.length - 1; while (last >= 0 && blank(rows[last])) last--;
  return rows.filter((r, i) => i > last || !blank(r) || !(any || fromStart(r.t)));
}

export function dur(ms) {
  const m = Math.round(ms / 60000);
  if (m < 60) return m + ' min';
  const h = Math.floor(m / 60), r = m % 60;
  return h + ' h' + (r ? ' ' + r + ' min' : '');
}

export function num(v, digits) {
  const n = Number(v);
  if (!isFinite(n)) return null;
  return digits == null ? n : Number(n.toFixed(digits));
}

// A span of time in seconds, minutes or hours, said the way `dur` says
// one once it reaches an hour ("1 h 25 min", never "85 min" or "5100 s",
// #2090). Anything shorter, and every other unit (a rate such as "L/min"
// included), answers null and is formatted as before.
const SPAN_S = { s: 1, min: 60, h: 3600 };
export function spanWords(v, unit) {
  const n = Number(v); const per = own(SPAN_S, unit);
  return per && isFinite(n) && n * per >= 3600 ? dur(n * per * 1000) : null;
}

// One decimal is enough for a temperature, and none from 100 up. Under 1 the
// first two digits that mean something are kept (a price of 0.14, a leak of
// 0.04; one below 0.01, for the room), and under 10 the second decimal a
// device sends (a pH of 7.36).
// `of` is the unit when the caller writes it somewhere else.
export function fmt(v, unit, of = unit) {
  const n = Number(v);
  if (!isFinite(n)) return String(v);
  const span = spanWords(n, unit);
  if (span) return span;
  const a = Math.abs(n); const deg = String(of || '').startsWith('°');
  const d = a >= 100 ? 0 : a >= 10 || deg || !a ? 1 : a < 1 ? Math.min(6, (a < 0.01 ? 0 : 1) - Math.floor(Math.log10(a))) : of !== '%' && typeof v === 'string' ? 2 : 1;
  return String(Number(n.toFixed(d))) + (unit ? (unit === '%' || unit.startsWith('°') ? unit : ' ' + unit) : '');
}

// The colour a light is giving off, as a CSS colour: its own colour when
// it has one, otherwise its white read as warm, soft or daylight.
export function lightColor(st) {
  const a = (st && st.attributes) || {};
  if (a.color_mode && !['color_temp', 'brightness', 'onoff', 'white'].includes(a.color_mode) && Array.isArray(a.rgb_color)) {
    const [r, g, b] = a.rgb_color;
    return `rgb(${r}, ${g}, ${b})`;
  }
  const k = a.color_temp_kelvin || (a.color_temp ? 1e6 / a.color_temp : 0);
  if (k && k >= 4800) return 'var(--sky)';
  if (k && k >= 3400) return 'var(--sand)';
  return 'var(--amber)';
}

// `hide`: the moving part is only there while the thing is on (a bulb's rays).
// The words for a light's colour, the same split lightColor draws.
export function lightTone(st) {
  const c = lightColor(st);
  return c.startsWith('rgb') ? 'Color' : c === 'var(--sky)' ? 'Daylight' : c === 'var(--sand)' ? 'Soft' : 'Warm';
}

// What a thermostat is doing, as a floor reads it: "cooling to 72°".
export function climateDoing(st) {
  const a = (st && st.attributes) || {};
  const t = a.temperature, lo = a.target_temp_low, hi = a.target_temp_high;
  const to = t != null ? fmt(t, '°') : lo != null && hi != null ? `${fmt(lo, '', '°')}–${fmt(hi, '°')}` : '';
  if (!st || st.state === 'off') return st ? 'HVAC off' : '';
  if (st.state === 'cool') return to ? 'cooling to ' + to : 'cooling';
  if (st.state === 'heat') return to ? 'heating to ' + to : 'heating';
  if (['heat_cool', 'auto'].includes(st.state)) return to ? 'keeping ' + to : 'auto';
  return st.state.replace('_', ' ');
}

const I = (base, part, cls, origin, hide) => ({ base, part, cls: cls || '', origin: origin || '50% 50%', hide: !!hide });
export const ICONS = {
  bulb: I('M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2v.2h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z', 'M4.6 4.6l1 1M19.4 4.6l-1 1M2.4 10h1.4M20.2 10h1.4', 'breathe', '12px 9px', true),
  group: I('M4 5h4v3H4zM10 5h4v3h-4zM16 5h4v3h-4z', 'M5 10.5l-1 4M7 10.5l1 4M11 10.5l-1 4M13 10.5l1 4M17 10.5l-1 4M19 10.5l1 4', 'breathe', '12px 9px', true),
  led: I('M3 18h18', 'M3 12.5c3-4 6-4 9 0s6 4 9 0', 'wave', '12px 12px'),
  fan: I('M13.6 12a1.6 1.6 0 1 1-3.2 0 1.6 1.6 0 0 1 3.2 0z', 'M12 10.4C11 6 12 3 15 3c2 0 2 3-1.5 7.5M13.6 12.6c4 1.6 6.4 4 5 6.5-1 1.8-3.6.6-5.6-4.4M10.6 13c-2.8 3.4-6 4.2-7.2 1.8-.9-1.8 1.4-3.3 6.6-3.6', 'spin', '12px 12px'),
  blinds: I('M3 4h18M12 4v1.5', 'M5 7h14M5 10h14M5 13h14M5 16h14M5 19h14', '', '12px 6px'),
  lock: I('M6 11h12v10H6zM12 15v2', 'M8 11V7a4 4 0 0 1 8 0v4'),
  power: I('M12 3v8', 'M7 6.5a7 7 0 1 0 10 0'),
  thermo: I('M14 14.76V4.5a2 2 0 0 0-4 0v10.26a4 4 0 1 0 4 0z', 'M12 9v8', '', '50% 100%'),
  humid: I('M12 3s6 7 6 11.2a6 6 0 0 1-12 0C6 10 12 3 12 3z', 'M9.5 14.5a2.6 2.6 0 0 0 2.5 2.5', 'breathe'),
  tv: I('M3 6h18v12H3zM8 21h8', 'M10 9.5l4.5 2.5-4.5 2.5z'),
  speaker: I('M7 3h10v18H7z', 'M12 16a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM12 7h.01'),
  camera: I('M3 7h4l2-3h6l2 3h4v13H3z', 'M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'breathe'),
  door: I('M5 21h14M7 21V3h10v18', 'M14 12.5h.01'),
  person: I('M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M4 21a8 8 0 0 1 16 0'),
  sun: I('M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z', 'M12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4', 'spin'),
  cloud: I('M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z', 'M8 21h.01M12 21h.01M16 21h.01', 'bob'),
  vacuum: I('M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M12 7v5l3 2', 'spin'),
  bolt: I('M13 2L4 14h7l-1 8 9-12h-7z', 'M13 2L4 14h7l-1 8 9-12h-7z', 'breathe'),
  water: I('M12 3s6 7 6 11.2a6 6 0 0 1-12 0C6 10 12 3 12 3z', 'M8 15h8', 'bob'),
  shield: I('M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z', 'M9 12l2 2 4-4'),
  garage: I('M3 21V9l9-6 9 6v12', 'M6 12h12M6 15h12M6 18h12', '', '50% 40%'),
  play: I('M5 4l14 8-14 8z', 'M5 4l14 8-14 8z', 'breathe'),
  dot: I('M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z'),
  // A 3D printer (its frame, the head on its rail, what it is making) and one that prints on paper.
  printer3d: I('M5 21V4h14v17M2.5 21h19M5 8.5h14', 'M10 7h4v4h-4zM12 11v2.2M9 21v-3.5h6V21', 'breathe'),
  printer: I('M7 9V3h10v6M7 18H4v-7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v7h-3', 'M7 14h10v7H7z', 'breathe'),
  // A plain appliance: a body, its control row and a door. The picture for anything the board has no picture for.
  appliance: I('M5 3h14v18H5zM5 8h14', 'M8.5 5.5h.01M12 5.5h.01M15.5 5.5h.01M8 12h8v6H8z', 'breathe'),
  brain: I('M12 3c.7 4.4 2.3 6.1 6.8 6.8-4.5.7-6.1 2.4-6.8 6.8-.7-4.4-2.3-6.1-6.8-6.8C9.7 9.1 11.3 7.4 12 3z', 'M19 14.5c.3 1.9 1 2.6 2.9 2.9-1.9.3-2.6 1-2.9 2.9-.3-1.9-1-2.6-2.9-2.9 1.9-.3 2.6-1 2.9-2.9z'),
};

// An icon: the still outline, then the part that moves.
export function icon(kind, opts) {
  const o = opts || {};
  const ic = ICONS[kind] || ICONS.dot;
  const size = o.size || 18;
  const color = o.color || 'currentColor';
  const cls = o.active ? ic.cls : '';
  const dur = o.dur ? `animation-duration:${o.dur};` : '';
  const tf = o.transform ? `transform:${o.transform};` : '';
  const op = o.partOpacity != null ? `opacity:${o.partOpacity};` : ic.hide && !o.active ? 'opacity:0;' : '';
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="color:${color}"><path d="${ic.base}"></path><g class="${cls}" style="transform-box:view-box;transform-origin:${ic.origin};${tf}${dur}${op}transition:transform .6s cubic-bezier(.25,1,.3,1),opacity .4s ease"><path d="${ic.part}"></path></g></svg>`;
}

// Morph's mark, light and minimal: a tile with three square corners and one
// rounded all the way into the arc of a circle, with a dot at that circle's
// centre (branding/morph/). It is the press in an opened card that says
// "change this", so it is drawn in the current colour and stays quiet.
export const MARK = (size = 18) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" style="flex-shrink:0"><path d="M4 5.2A1.2 1.2 0 0 1 5.2 4H18.8A1.2 1.2 0 0 1 20 5.2V12A8 8 0 0 1 12 20H5.2A1.2 1.2 0 0 1 4 18.8Z"/><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/></svg>`;

export const SPARK = '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" style="flex-shrink:0"><path d="M12 3c.7 4.4 2.3 6.1 6.8 6.8-4.5.7-6.1 2.4-6.8 6.8-.7-4.4-2.3-6.1-6.8-6.8C9.7 9.1 11.3 7.4 12 3z" fill="var(--violet)"></path><path d="M19 14.5c.3 1.9 1 2.6 2.9 2.9-1.9.3-2.6 1-2.9 2.9-.3-1.9-1-2.6-2.9-2.9 1.9-.3 2.6-1 2.9-2.9z" fill="var(--teal)"></path></svg>';

export function friendly(hass, eid, fallback) {
  const st = hass && hass.states[eid];
  return (st && st.attributes && st.attributes.friendly_name) || fallback || String(eid || '').split('.').pop().replace(/_/g, ' ');
}

// What may sit between a room's name and the rest: spaces and the separators
// people type ("Kitchen - Bread Stretch"). generator.py strips the same set.
const SEPARATORS = ' \t-\u2013\u2014:|/\u00b7,';
const isSep = (ch) => SEPARATORS.includes(ch);

// "Kitchen Cans" in the Kitchen reads "Cans", and "Kitchen - Bread Stretch"
// reads "Bread Stretch": the separator goes with the room. The room has to end
// at a separator, so "Kitchenette Lamp" stays whole.
export function shortName(name, room) {
  const n = String(name || '');
  const r = String(room || '');
  if (!r || n.length <= r.length || n.slice(0, r.length).toLowerCase() !== r.toLowerCase() || !isSep(n[r.length])) return n;
  let i = r.length;
  while (i < n.length && isSep(n[i])) i += 1;
  let j = n.length;
  while (j > i && isSep(n[j - 1])) j -= 1;
  const rest = n.slice(i, j);
  return rest ? rest[0].toUpperCase() + rest.slice(1) : n;
}

export const UNAVAILABLE = ['unavailable', 'unknown'];

// #764: a freezer whose entity had stopped answering showed its last
// temperature, its target and a running timer under an "unavailable" badge,
// as if they were live. Home Assistant sets `last_changed` when an entity goes
// unavailable, so that is when it was last heard from, and it is all a tile
// can honestly say about it now: "last seen 4:02 PM", "last seen Nov 18,
// 4:02 PM", "last seen Oct 30" (pastWhen). Empty for anything that is answering.
export function lastSeen(st) {
  if (!st || !UNAVAILABLE.includes(st.state)) return '';
  const t = changedAt(st);
  if (!t) return 'not answering';
  return 'last seen ' + pastWhen(t);
}

// A module whose FETCH failed (a request dropped on the way through the
// cloud link, a restart mid-load) is a different thing from one whose code
// threw: the first is worth one more try, the second would only run its
// side effects twice. These are the three browsers' words for the first.
const FETCH_FAILED = /failed to fetch dynamically imported module|importing a module script failed|error loading dynamically imported module/i;
export const fetchFailed = (e) => FETCH_FAILED.test(String((e && e.message) || e || ''));

// Import a module, trying a failed fetch once more on a fresh URL (a failed
// module fetch may be remembered by its URL). `load` is the importer, so the
// caller's own `import()` resolves relative to the caller.
export function importWithRetry(url, opts) {
  const load = (opts && opts.load) || ((u) => import(u));
  const delay = opts && opts.delay != null ? opts.delay : 1500;
  return load(url).catch((e) => {
    if (!fetchFailed(e)) throw e;
    const again = url + (url.includes('?') ? '&' : '?') + 'retry=' + Date.now().toString(36);
    return new Promise((r) => setTimeout(r, delay)).then(() => load(again));
  });
}

// How long after a card file could not be fetched, that retry included, it is
// asked for again: an app restarting or a phone changing networks is back by
// then. One that is still missing after the last of these is a fault.
export const FETCH_AGAIN_MS = [8000, 40000];
export function importKept(url, opts) {
  const waits = (opts && opts.waits) || FETCH_AGAIN_MS; let n = 0;
  const go = () => importWithRetry(url, opts).catch((e) => {
    if (!fetchFailed(e) || n >= waits.length) throw e;
    return new Promise((r) => setTimeout(r, waits[n++])).then(go);
  });
  return go();
}

// ------------------------------------------------------------- card files

// What this PAGE has loaded, kept on the window rather than in a module:
// an update serves Morph's modules from a new URL, which runs them again
// without a reload, and a module-level record starts empty while the
// browser still holds every element the old one defined. Reading that as
// "never loaded" is how one card file defined twice was filed as a fault
// once per card.
export function cardPage(root = globalThis) {
  if (!root.__morphCardPage) {
    root.__morphCardPage = { versions: new Map(), inflight: new Map(), redefined: new Set(), reported: new Set(), guarded: false };
  }
  return root.__morphCardPage;
}

// A custom element is defined once per page, and a card file that runs
// again (a new version, or Morph's own modules loaded again) asks again.
// The browser answers that by throwing, which stops the rest of the file:
// so a second define of a name that is already there is skipped and
// remembered, and the element already registered goes on drawing.
export function guardDefine(registry = globalThis.customElements, page = cardPage()) {
  if (!registry || page.guarded || registry.__morphGuarded) return;
  const define = registry.define.bind(registry);
  registry.define = (name, cls, opts) => {
    if (registry.get(name)) { page.redefined.add(String(name)); return; }
    return define(name, cls, opts);
  };
  registry.__morphGuarded = true;
  page.guarded = true;
}

export const REDEFINED = /already been (used|defined)|already defined/i;

// Load one card file (`start()` imports it): once per version per page, sharing an import that is
// already in flight, and trying a dropped fetch once more. Answers what
// happened — 'loaded', 'changed' (a newer file whose elements this page
// already has: it shows after a reload) or 'same' — and throws only for a
// file that really failed.
// A registry row by id, read only off the object's OWN keys: an id is
// somebody's text, and "constructor" or "toString" otherwise reads one of
// Object.prototype's functions back as the row (#332).
export function own(obj, key) {
  return obj && key != null && Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : undefined;
}

export function cardUrl(base, name, v) {
  return `${base}/${encodeURIComponent(name)}?v=${v}`;
}

// The custom elements a card's config draws, wherever in it they are named (a
// card in a stack, a card opened under another).
export function customTags(node, out = new Set()) {
  if (typeof node === 'string') { if (node.startsWith('custom:')) out.add(node.slice(7).trim()); }
  else if (node && typeof node === 'object') Object.values(node).forEach((v) => customTags(v, out));
  return out;
}

// Whether a page that draws `tags` needs this card file (the service's
// cardfiles.py says what each is there for). One it could not read is always
// needed, and so is every one a service from before it lists; `late` is one
// whose names it had to guess, asked for once an element stays undefined.
export function cardNeeded(m, tags, late) {
  return !Array.isArray(m.tags) || m.always === true || (late && m.guess === true) || m.tags.some((t) => tags.has(t));
}

export function loadCard(name, v, url, start, page = cardPage()) {
  if (page.inflight.has(url)) return page.inflight.get(url);
  const before = page.versions.get(name);
  if (before === v) return Promise.resolve('same');
  const seen = page.redefined.size;
  const job = Promise.resolve().then(start).then(
    () => (before != null && page.redefined.size > seen ? 'changed' : 'loaded'),
    (e) => {
      if (REDEFINED.test(String((e && e.message) || e))) return before != null ? 'changed' : 'loaded';
      throw e;
    }).then((r) => { page.versions.set(name, v); return r; })
    .finally(() => page.inflight.delete(url));
  page.inflight.set(url, job);
  return job;
}

// What a failed card file is reported as: the cause, with the file's own
// name and address taken out, so five cards failing for one reason are
// one fault rather than five.
export function cardFailure(e) {
  if (fetchFailed(e)) return 'Card code could not be fetched';
  const said = String((e && e.message) || e || '').replace(/\S*\/morph_cards\/\S*/g, '').replace(/\s+/g, ' ').trim();
  return `Card code failed to load: ${said || 'unknown error'}`;
}

// What a house's own card breaks as it is drawn on a phone (#2085-#2090).
// The card rules in AGENTS.md shape the next card brAIn writes, and the
// walkthroughs kept finding cards already written breaking them: names cut
// with "…", a Lock button 30px tall, a "Tune" word 33×20px, a diagram's
// labels drawn at 5px over its ducts. Read from the drawn page alone
// (computed styles, boxes, an SVG's own scale and strokes), never from
// words. Answers at most `max` of [{k, t, ...}]:
//   cut    text cut with an ellipsis, a line clamp or a hidden overflow
//   small  something to press under PHONE_TARGET px  {w, h}
//   tiny   a diagram label under 12px as drawn       {px}
//   over   a diagram label drawn on one of its lines, or inside one of its
//          marks (a bar, a dot: a filled shape smaller than half the
//          drawing), as a reference line's label sunk in a chart's bars
//   overlap  words drawn over other words (a summary over its title, an
//          axis label over the next, in HTML or SVG), or over an icon
//   broken   a picture that did not load, drawn as a broken image
//   edge     words that touch or pass the card's right edge while its left
//            side keeps a margin, or a row's line that runs out past it
// Text pushed past the edge of a box that hides its overflow (a Reset whose
// label its row clips by 4px) is `cut` too; text wholly outside it (a
// carousel's other slides) is hidden, not cut.
export const PHONE_TARGET = 44;
const PRESS = 'button, a[href], [role=button], [role=tab], select, summary, input:not([type=hidden])';
export function cardFaults(el, max = 12) {
  const out = []; const seen = new Set();
  const add = (k, text, extra) => {
    const t = String(text || '').replace(/\s+/g, ' ').trim().slice(0, 60); const key = k + '|' + t;
    if (t && out.length < max && !seen.has(key)) { seen.add(key); out.push({ k, t, ...extra }); }
  };
  const nodes = [];
  const walk = (root) => { for (const n of root.querySelectorAll('*')) { nodes.push(n); if (n.shadowRoot) walk(n.shadowRoot); } };
  if (el.shadowRoot) walk(el.shadowRoot);
  walk(el);
  const up = (n) => n.parentElement || (n.parentNode && n.parentNode.host) || null;
  // A label on a line: sample the middle of its box against every stroked
  // shape in its drawing, in that shape's own coordinates.
  const lines = nodes.filter((n) => typeof n.isPointInStroke === 'function' && !n.closest('text')
    && getComputedStyle(n).stroke !== 'none' && parseFloat(getComputedStyle(n).strokeWidth) > 0);
  const onLine = (n, r) => lines.some((g) => {
    if (g.ownerSVGElement !== n.ownerSVGElement) return false;
    const b = g.getBoundingClientRect(); const m = g.getScreenCTM();
    if (!m || b.right < r.left || b.left > r.right || b.bottom < r.top || b.top > r.bottom) return false;
    const inv = m.inverse();
    for (const fx of [0.2, 0.35, 0.5, 0.65, 0.8]) for (const fy of [0.3, 0.5, 0.7]) {
      const p = new DOMPoint(r.left + fx * r.width, r.top + fy * r.height).matrixTransform(inv);
      if (g.isPointInStroke(p)) return true;
    }
    return false;
  });
  // A label inside a mark: a filled shape that is not the drawing's
  // background (under half its box), sampled the same way (#2371).
  const area = (b) => b.width * b.height;
  const marks = nodes.filter((n) => typeof n.isPointInFill === 'function' && n.ownerSVGElement && !n.closest('text')
    && getComputedStyle(n).fill !== 'none' && +getComputedStyle(n).fillOpacity > 0.05 && +getComputedStyle(n).opacity > 0.05
    && area(n.getBoundingClientRect()) < area(n.ownerSVGElement.getBoundingClientRect()) / 2);
  const inMark = (n, r) => marks.some((g) => {
    if (g.ownerSVGElement !== n.ownerSVGElement) return false;
    const b = g.getBoundingClientRect(); const m = g.getScreenCTM();
    if (!m || b.right < r.left || b.left > r.right || b.bottom < r.top || b.top > r.bottom) return false;
    const inv = m.inverse(); let hit = 0;
    for (const fx of [0.2, 0.5, 0.8]) for (const fy of [0.3, 0.5, 0.7]) if (g.isPointInFill(new DOMPoint(r.left + fx * r.width, r.top + fy * r.height).matrixTransform(inv))) hit++;
    return hit >= 3;
  });
  // Icons, for words drawn over one: an outer svg, an <img> or ha-icon of
  // icon size (a chart or a photo is not one).
  const icons = nodes.filter((n) => (n.localName === 'svg' && !n.ownerSVGElement) || n.localName === 'img' || n.localName === 'ha-icon')
    .map((n) => ({ n, b: n.getBoundingClientRect() })).filter((x) => x.b.width >= 8 && x.b.height >= 8 && x.b.width <= 64 && x.b.height <= 64);
  // Where each run of words is drawn, for `overlap`: the text node's own
  // line boxes, not its element's (a block's box spans its width).
  const runs = [];
  const clipped = (n, r) => {
    for (let a = up(n); a && a !== el; a = up(a)) {
      if (!(a instanceof Element)) break;
      const acs = getComputedStyle(a);
      if (!/hidden|clip/.test(acs.overflowX + acs.overflowY)) continue;
      const b = a.getBoundingClientRect();
      const inside = r.left < b.right && r.right > b.left && r.top < b.bottom && r.bottom > b.top;
      if (inside && (r.left < b.left - 1 || r.right > b.right + 1 || r.top < b.top - 1 || r.bottom > b.bottom + 1)) return true;
    }
    return false;
  };
  for (const n of nodes) {
    const r = n.getBoundingClientRect();
    // A visually hidden label (a 1px screen-reader box) is not drawn text.
    if (r.width < 2 || r.height < 2) continue;
    const cs = getComputedStyle(n);
    if (cs.visibility === 'hidden' || +cs.opacity < 0.05) continue;
    if (n.localName === 'img' && n.complete && n.getAttribute('src') && !n.naturalWidth) add('broken', n.getAttribute('alt') || 'a picture');
    if (n instanceof SVGElement) {
      if (n.localName !== 'text') continue;
      const m = n.getScreenCTM(); const px = m ? parseFloat(cs.fontSize) * Math.hypot(m.a, m.b) : 0;
      if (px && px < 12) add('tiny', n.textContent, { px: Math.round(px * 10) / 10 });
      if (onLine(n, r) || inMark(n, r)) add('over', n.textContent);
      // An SVG label's box is its run: two axis labels printed on each
      // other are `overlap` like any words (#2371).
      if (n.textContent.trim() && runs.length < 400) runs.push({ n, b: r });
      continue;
    }
    const texts = [...n.childNodes].filter((c) => c.nodeType === 3 && c.nodeValue.trim());
    const text = texts.length > 0;
    const cut = text && (((cs.textOverflow === 'ellipsis' || cs.overflowX === 'hidden' || cs.overflowX === 'clip') && n.scrollWidth > n.clientWidth + 1)
      || (cs.webkitLineClamp && cs.webkitLineClamp !== 'none' && n.scrollHeight > n.clientHeight + 1)
      || clipped(n, r));
    if (cut) add('cut', n.textContent);
    // Words already cut are measured as cut: their runs reach past the box
    // that hides them, and would read as drawn over their neighbours.
    if (text && !cut && runs.length < 400) {
      texts.forEach((c) => {
        const g = document.createRange(); g.selectNodeContents(c);
        [...g.getClientRects()].forEach((b) => { if (b.width >= 2 && b.height >= 2) runs.push({ n, b }); });
      });
    }
    // A press is a control, or where a pointer cursor starts (a span with
    // a click handler draws one; its children only inherit it).
    const parent = up(n);
    const press = n.matches(PRESS) || (cs.cursor === 'pointer' && !(parent && getComputedStyle(parent).cursor === 'pointer'));
    if (press && cs.pointerEvents !== 'none' && !n.matches('p a, li a')) {
      const box = n.matches('input[type=checkbox], input[type=radio]') ? (n.closest('label') || n).getBoundingClientRect() : r;
      if (Math.min(box.width, box.height) < PHONE_TARGET) {
        add('small', n.innerText || n.getAttribute('aria-label') || n.getAttribute('title') || n.localName, { w: Math.round(box.width), h: Math.round(box.height) });
      }
    }
  }
  // Two runs of words from different elements drawn on each other by more
  // than a sliver (a third of the shorter line's height and 4px across).
  for (let i = 0; i < runs.length; i++) {
    for (let j = i + 1; j < runs.length; j++) {
      const A = runs[i], B = runs[j];
      if (A.n === B.n || A.n.contains(B.n) || B.n.contains(A.n)) continue;
      const w = Math.min(A.b.right, B.b.right) - Math.max(A.b.left, B.b.left);
      const h = Math.min(A.b.bottom, B.b.bottom) - Math.max(A.b.top, B.b.top);
      if (w > 4 && h > Math.min(A.b.height, B.b.height) / 3) add('overlap', `${A.n.textContent.trim().slice(0, 28)} / ${B.n.textContent.trim().slice(0, 28)}`);
    }
  }
  // Words over an icon they do not belong to (a wrapped summary over its
  // section's label and icon, #2370). A badge's figure sits wholly inside
  // its icon and is left alone.
  runs.forEach((A) => icons.forEach((I) => {
    if (I.n.contains(A.n) || A.n.contains(I.n)) return;
    const w = Math.min(A.b.right, I.b.right) - Math.max(A.b.left, I.b.left);
    const h = Math.min(A.b.bottom, I.b.bottom) - Math.max(A.b.top, I.b.top);
    const inside = A.b.left >= I.b.left && A.b.right <= I.b.right && A.b.top >= I.b.top && A.b.bottom <= I.b.bottom;
    if (!inside && w > 4 && h > Math.min(A.b.height, I.b.height) / 3) add('overlap', `${A.n.textContent.trim().slice(0, 28)} / an icon`);
  }));
  // The right side of the card (3012). A card that starts at its own left
  // edge has no margin to keep, and what a box between hides or scrolls is
  // not drawn past anything.
  const side = el.getBoundingClientRect();
  const shown = (n, right) => {
    for (let a = n; a && a !== el; a = up(a)) {
      if (!(a instanceof Element)) continue;
      const cs = getComputedStyle(a);
      if (+cs.opacity < 0.05) return false; // a chart's tooltip, parked until it is asked for
      if (a !== n && cs.overflowX !== 'visible' && a.getBoundingClientRect().right < right - 1) return false;
    }
    return true;
  };
  // A small box pinned to a corner (a map's attribution) is where it was put
  // while it stays inside the card. One that spans the card is its layout.
  const pinned = (n) => { for (let a = n; a && a !== el; a = up(a)) if (a instanceof Element && /absolute|fixed/.test(getComputedStyle(a).position)) { const b = a.getBoundingClientRect(); if (b.left - side.left >= 6 && b.right <= side.right + 1) return true; } return false; };
  const words = runs.filter((x) => !(x.n instanceof SVGElement) && shown(x.n, x.b.right) && !pinned(x.n));
  if (words.length && Math.min(...words.map((x) => x.b.left)) - side.left >= 6) {
    words.forEach((x) => { if (x.b.right > side.right - 2) add('edge', x.n.textContent); });
    nodes.forEach((n) => {
      if (n instanceof SVGElement) return;
      const r = n.getBoundingClientRect(); if (r.width < 2 || r.right <= side.right + 1) return;
      const cs = getComputedStyle(n);
      if (cs.visibility !== 'hidden' && parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth) > 0 && shown(n, r.right)) add('edge', n.textContent);
    });
  }
  return out;
}

// The entity ids a card names (in its config, or quoted in its file: the
// service lists those) that Home Assistant has neither as a state nor in
// its registry: renamed or removed (#2085). Only an id in a domain the
// house has that is not one of its services, so a file name or an action
// ("light.turn_on") is never read as one.
export function missingIds(hass, ids) {
  const states = (hass && hass.states) || {}; const domains = new Set(Object.keys(states).map(domainOf));
  return [...new Set(ids)].filter((id) => typeof id === 'string' && /^[a-z_][a-z0-9_]*\.[a-z0-9_]+$/.test(id)
    && domains.has(domainOf(id)) && !own(states, id) && !own(hass.entities, id)
    && !own(own(hass.services, domainOf(id)), id.slice(id.indexOf('.') + 1)));
}

// Every string in a card's config, for missingIds.
export function configStrings(v, depth = 0, out = []) {
  if (depth > 6 || v == null) return out;
  if (typeof v === 'string') out.push(v);
  else if (Array.isArray(v)) v.forEach((x) => configStrings(x, depth + 1, out));
  else if (typeof v === 'object') Object.keys(v).forEach((k) => { if (k !== 'type') configStrings(v[k], depth + 1, out); });
  return out;
}

// ------------------------------------------------------------- the Ask bar

// Words that ask for a change to the DASHBOARD rather than a question or a
// command for the house: a change verb, then something the page is made
// of. Two narrowings, because the house's own devices share the page's
// nouns: a noun used as the name of a thing ("the card table lamp", "the
// chart room light") is not the page; and a device command ("turn on…",
// "dim…", "open…") is the house's unless it names the page outright.
const CHANGE_VERB = /\b(add|remove|delete|hide|show(?! me\b)|move|put|rename|make|change|resize|swap|replace|get rid of|bring back|restore|reorder|group|split|merge|drop|take (?:out|off|away))\b/i;
const PAGE_NOUN = /\b(card|cards|tile|tiles|section|sections|dashboard|greeting|header|story|coming up|timeline|scenes? line|layout|column|columns|widget|chart|graph|morph|this page|the page|screen)\b(?!\s+(?:table|tables|room|rooms|reader|readers|game|games|lamp|lamps|light|lights|shelf|desk|player|printer)\b)/i;
const DEVICE_COMMAND = /^\s*(?:please\s+)?(?:turn\s+(?:on|off|up|down)|switch\s+(?:on|off)|dim|brighten|open|close|lock|unlock|start|stop|play|pause|set|run|arm|disarm)\b/i;
const LOVELACE = /\blovelace\b/i;
const PAGE_ITSELF = /\b(dashboard|morph|this page|the page|layout)\b/i;

export function isDashChange(q) {
  q = String(q || '');
  const verb = CHANGE_VERB.exec(q);
  if (!verb) return false;
  if (!PAGE_NOUN.test(q.slice(verb.index))) return false;
  if (DEVICE_COMMAND.test(q) && !PAGE_ITSELF.test(q)) return false;
  // A Lovelace dashboard is Home Assistant's, not Morph's page: the
  // request goes to brAIn, which changes it with brain.update_dashboard,
  // rather than to a Tell about /config/morph.
  if (LOVELACE.test(q)) return false;
  return true;
}

// The context the house's conversation agent is given with an Ask: it
// cannot write Morph's files, so it must never say it changed Morph's page
// (house report: "it says it's making changes, but none of them are
// applied"). A Lovelace dashboard is a different thing it CAN change, and
// a sentence that said "you cannot change the dashboard" was read as
// "brAIn can't change config" about Lovelace too.
export const ASK_CONTEXT = 'This question comes from the Ask bar on Morph, the house’s dashboard. Morph’s own page is changed with Morph’s Tell, not from here: if the person asks for a change to Morph’s page, say so (hold the thing in Edit, or press “Change the dashboard instead”) and do not claim to have changed it. A Lovelace dashboard is different: when you can act, change it with get_dashboard and call_service brain.update_dashboard (backed up first).';

// ---------------------------------------------------------------- claims
// A sentence brAIn wrote about a door, lock or garage (the situation line, a
// case's claim) was written before the state it describes moved: it said a
// lock was unlocked beside a lock that read locked, and told the owner to
// close a garage that was closed (#719, #734). Each sentence is checked
// against the entities as they are NOW, every time the story is drawn.
//
// Only what a sentence ASSERTS about now is checked: "is unlocked", "is
// still open", "left open", "close the garage", "all doors are locked". A
// noun is not a claim ("the front door lock battery is low" says nothing
// about whether it is locked), a battery, offline or health sentence is never
// one, a request or a question is not one, and a sentence that tells the
// past ("was unlocked at 3 pm, now locked") is judged only by where it ends.
// "Locked"/"unlocked" is judged by locks only and "open"/"closed" by door,
// window and garage contacts and covers only: they are two facts.
//
// The two directions are not alike. A warning ("is unlocked", "close the
// garage") goes only when EVERYTHING it could be about says otherwise; an
// ambiguous one, or one about nothing the house can see, stays, because a
// true warning is never hidden. A reassurance ("is locked", "everything is
// shut") goes when ANYTHING it covers is unlocked or open, because that is
// the direction that protects the house. A sentence of two claims loses only
// the clause that no longer holds.
const CLAIM_GENERIC = new Set(['lock', 'locks', 'door', 'doors', 'sensor', 'contact', 'opening', 'cover', 'window', 'windows', 'the', 'a', 'an', 'garage', 'gate', 'deadbolt', 'smart', 'entry']);
const CLAIM_NOUNS = [['garage', /\bgarages?\b/i], ['window', /\bwindows?\b/i], ['gate', /\bgates?\b/i], ['door', /\bdoors?\b/i]];
// What makes a clause no claim about now at all.
const NOT_STATE = /\b(?:batter(?:y|ies)|offline|unavailable|unreachable|not\s+responding|signal|firmware|update|health|disconnected|connection|jammed|stuck)\b/i;
const NOT_ASSERTED = /\?|\b(?:if|whether|check|make\s+sure|ensure|confirm|verify|remember)\b/i;
const PAST = /\b(?:was|were|had)\b(?!\s+(?:left|still)\b)|\b(?:earlier|ago|yesterday|last\s+(?:night|evening|week))\b|\bat\s+\d{1,2}(?::\d\d)?\s*(?:am|pm|a\.m\.|p\.m\.)|\bat\s+\d{1,2}:\d\d\b/i;
// A state asserted now: a present verb, then the state.
const ASSERT = /\b(?:is|are|isn['’]t|aren['’]t|remains?|stays?|still|now|left|been|sits?|stands?)\b\s+(?:(?:still|now|currently|wide|all|both|fully)\s+)*(not\s+)?(unlocked|locked|open|ajar|closed|shut|secured?)\b|['’]s\s+(?:(?:still|now|wide)\s+)*(not\s+)?(unlocked|locked|open|ajar|closed|shut|secured?)\b/gi;
const IMPERATIVE = /\b(close|shut|lock)\s+(?:the|your|that|this|up)\b/gi;
const UNIVERSAL = /\b(?:all|every|everything|each|both|the\s+house|the\s+home|whole\s+house)\b/i;
const NONE_OF = /\b(?:no|nothing|none|neither)\b/i;
const VERB = /\b(?:is|are|was|were|isn['’]t|aren['’]t|has|have|had|remains?|stays?|left|close|shut|lock|unlock|opened|detects?|detected|found|needs?|should|must|will|can|running|playing|done)\b|['’]s\b/i;
const CONTINUES = /^(?:it|they|this|that|which|who|so|then|should|must|needs?|is|are|was|were|has|have|had|now|still|please)\b/i;
const DETERMINER = /^(?:the|a|an|your|my|our|every|all|nothing|no|each|both|it)\b/i;
const SPLIT = /(\s*[,;]\s*(?:and|but|while|whereas|yet)?\s*|\s+(?:and|but|while|whereas|yet)\s+)/i;

function claimEntities(states) {
  const out = [];
  Object.values(states || {}).forEach((st) => {
    // A lock's sensor the door's contact contradicts (`disputeDoors`) is no
    // witness either way: the contact answers for the door.
    if (!st || !st.entity_id || st.disputed) return;
    const d = domainOf(st.entity_id); const a = st.attributes || {}; const dc = a.device_class || '';
    const name = String(a.friendly_name || st.entity_id.split('.')[1].replace(/_/g, ' '));
    const tokens = name.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w && !CLAIM_GENERIC.has(w));
    if (d === 'lock') {
      out.push({ kind: 'lock', classes: ['door'], tokens, safe: st.state === 'locked', bad: ['unlocked', 'unlocking', 'open', 'opening', 'jammed'].includes(st.state) });
    } else if (d === 'cover' || (d === 'binary_sensor' && ['door', 'garage_door', 'window', 'opening'].includes(dc))) {
      const text = `${dc} ${name}`; let classes = [];
      if (/garage/i.test(text)) classes = ['garage', 'door'];
      else if (/window/i.test(text)) classes = ['window'];
      else if (/gate/i.test(text)) classes = ['gate'];
      else if (/door|opening/i.test(text)) classes = ['door'];
      if (!classes.length) return;
      const cover = d === 'cover';
      out.push({ kind: 'open', classes, tokens, safe: cover ? st.state === 'closed' : st.state === 'off', bad: cover ? ['open', 'opening', 'closing'].includes(st.state) : st.state === 'on' });
    }
  });
  return out;
}

// The claims one clause makes about now: [{kind, unsafe, all, at}].
function claimsOf(g) {
  if (NOT_STATE.test(g) || /\?/.test(g)) return [];
  // "If", "check", "make sure"… make what FOLLOWS them no claim ("check
  // whether the door is locked"); after a claim they are its advice ("the
  // back door is open, so check it before bed" still says it is open).
  const asked = (at) => NOT_ASSERTED.test(g.slice(0, at));
  const out = [];
  const add = (word, neg, at) => {
    if (asked(at)) return;
    const w = word.toLowerCase();
    if (/^secured?$/.test(w)) { if (!neg) out.push({ kind: 'lock', unsafe: false, at }, { kind: 'open', unsafe: false, at }); return; }
    const kind = /lock/.test(w) ? 'lock' : 'open';
    let unsafe = ['unlocked', 'open', 'ajar'].includes(w);
    if (neg) unsafe = !unsafe;
    out.push({ kind, unsafe, at });
  };
  let m;
  ASSERT.lastIndex = 0;
  while ((m = ASSERT.exec(g))) {
    const verb = m[0].toLowerCase();
    const neg = !!(m[1] || m[3]) || /n['’]t\b/.test(verb);
    add(m[2] || m[4], neg, m.index);
  }
  IMPERATIVE.lastIndex = 0;
  while ((m = IMPERATIVE.exec(g))) { if (!asked(m.index)) out.push({ kind: m[1].toLowerCase() === 'lock' ? 'lock' : 'open', unsafe: true, at: m.index }); }
  const all = UNIVERSAL.test(g);
  const none = NONE_OF.test(g);
  out.forEach((c) => {
    // "Nothing is open", "no door is unlocked": a reassurance about all.
    if (none && c.unsafe) { c.unsafe = false; c.all = true; } else c.all = all && !c.unsafe;
  });
  out.sort((x, y) => x.at - y.at);
  // A clause that tells the past is judged by where it ends.
  return PAST.test(g) ? out.slice(-1) : out;
}

// What a claim could be about, among the house's entities.
function covered(c, g, ents) {
  const nouns = CLAIM_NOUNS.filter(([, re]) => re.test(g)).map(([n]) => n);
  let pool = ents.filter((e) => e.kind === c.kind);
  if (c.kind === 'open' && nouns.length) {
    const want = nouns.includes('garage') ? ['garage', ...nouns.filter((n) => n !== 'door')] : nouns;
    pool = pool.filter((e) => e.classes.some((k) => want.includes(k)));
  }
  if (c.all) return pool;
  const w = new Set(g.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean));
  const named = pool.filter((e) => e.tokens.length && e.tokens.every((t) => w.has(t)));
  if (named.length) return named;
  const some = pool.filter((e) => e.tokens.some((t) => w.has(t)));
  if (some.length) return some;
  const about = c.kind === 'lock' ? /\b(?:doors?|locks?|deadbolts?)\b/i.test(g) : nouns.length > 0;
  return about ? pool : [];
}

function holds(c, g, ents) {
  const of = covered(c, g, ents);
  if (!of.length) return true;
  return c.unsafe ? !of.every((e) => e.safe) : !of.some((e) => e.bad);
}

// One sentence as clauses: split at "and", "but", commas and semicolons,
// then a clause that continues the one before ("it should be closed", "now
// locked") goes with it, and a fragment with no verb ("The front" of "the
// front and back doors") goes with the clause after it.
function clausesOf(body) {
  const bits = body.split(SPLIT);
  let parts = [{ sep: '', text: bits[0] }];
  for (let i = 1; i < bits.length; i += 2) parts.push({ sep: bits[i], text: bits[i + 1] || '' });
  const back = [];
  parts.forEach((p) => {
    const prev = back[back.length - 1];
    if (prev && CONTINUES.test(p.text.trim())) prev.text += p.sep + p.text;
    else back.push({ ...p });
  });
  const out = [];
  for (let i = 0; i < back.length; i++) {
    const p = back[i]; const next = back[i + 1];
    if (next && !VERB.test(p.text) && (p.text.trim().split(/\s+/).length <= 3 || !DETERMINER.test(next.text.trim()))) {
      next.text = p.text + next.sep + next.text; next.sep = p.sep; continue;
    }
    out.push(p);
  }
  return out;
}

const EID_SHAPE = /^[a-z_]+\.[a-z0-9_]+$/;
// Every string in a card's config that names an entity Home Assistant has.
export function entityIdsIn(v, states, out, depth) {
  if (depth > 6 || v == null) return;
  if (typeof v === 'string') { if (EID_SHAPE.test(v) && states[v] && !out.includes(v)) out.push(v); return; }
  if (Array.isArray(v)) { v.forEach((x) => entityIdsIn(x, states, out, depth + 1)); return; }
  if (typeof v === 'object') Object.keys(v).forEach((k) => { if (k !== 'id') entityIdsIn(v[k], states, out, depth + 1); });
}

// Whether brAIn's situation sentence (feed `brain.situation`) is still one
// brAIn stands behind, from its typed marks alone: not `sentence_stale`
// (brAIn sets it once the house moves on from the frame the sentence
// described), written within the hour (`generated_at`), and its file still
// being written (`file_at` within `stale_after_s`, twenty minutes when the
// file does not say). A reading from before these marks (`at` only) is
// judged by that.
export const SITUATION_MAX_AGE_S = 3600;
export function situationCurrent(sit, nowS) {
  if (!sit || !sit.sentence || sit.sentence_stale) return false;
  const at = Number(sit.generated_at || sit.at || 0);
  if (at && nowS - at >= SITUATION_MAX_AGE_S) return false;
  const win = Number(sit.stale_after_s) > 0 ? Number(sit.stale_after_s) : 1200;
  if (sit.file_at && nowS - Number(sit.file_at) > win) return false;
  return true;
}

export function checkDoorClaims(text, hass) {
  const ents = claimEntities(hass && hass.states);
  const sentences = String(text || '').trim().split(/(?<=[.!?])\s+/).filter(Boolean);
  const kept = [];
  sentences.forEach((s) => {
    const m = s.match(/^([\s\S]*?)([.!?]*)$/); const body = m[1]; const end = m[2];
    const parts = clausesOf(body);
    const keep = parts.filter((p) => claimsOf(p.text).every((c) => holds(c, p.text, ents)));
    if (keep.length === parts.length) { kept.push(s); return; }
    if (!keep.length) return;
    let out = keep.map((p, i) => (i ? p.sep : '') + p.text).join('').trim();
    out = out.charAt(0).toUpperCase() + out.slice(1);
    kept.push(out + (end || '.'));
  });
  return kept.join(' ');
}

// The locks that are unlocked now, as clauses, for a line that would
// otherwise say everything is locked.
export function unlockedLocks(hass) {
  return Object.values((hass && hass.states) || {}).filter((st) => st && domainOf(st.entity_id) === 'lock' && ['unlocked', 'unlocking', 'open', 'jammed'].includes(st.state))
    .map((st) => `${friendly(hass, st.entity_id)} is ${st.state === 'jammed' ? 'jammed' : st.state === 'open' ? 'open' : 'unlocked'}`);
}

// The locks that cannot be read, the same way: one is not known to be locked.
export function unreadLocks(hass) {
  return Object.values((hass && hass.states) || {}).filter((st) => st && domainOf(st.entity_id) === 'lock' && UNAVAILABLE.includes(st.state))
    .map((st) => `${friendly(hass, st.entity_id)} is not answering`);
}

// ----------------------------------------------------- hearing about changes
// A Home Assistant page stays open across Home Assistant's own restarts. Its
// connection asks for each subscription again once when it is back, and gives
// up on one that is refused, which is every time brAIn's integration loads
// after the frontend does. So this one asks for itself, at the start and each
// time the connection is ready, until it is taken; then `load` reads what
// moved meanwhile. `load` answers whether it could read. ``signal`` ends it.
export async function followMorph(conn, load, heard, signal) {
  let run = 0; let fresh = false; let off = null;
  const leave = (un) => { if (un) Promise.resolve().then(un).catch(() => {}); };
  const follow = async () => {
    const mine = ++run;
    for (let wait = 2000; mine === run; wait = Math.min(60000, wait * 2)) {
      try {
        const un = await conn.subscribeMessage((ev) => { if (ev && ev.back) cameBack(ev.back); if (ev && ev.scenes) setScenes(ev.scenes); heard(ev); }, { type: 'morph/subscribe' }, { resubscribe: false });
        if (mine !== run) { leave(un); return; }
        off = un;
        if (!fresh) load();
        fresh = false;
        return;
      } catch (e) { fresh = false; }
      await new Promise((r) => setTimeout(r, wait));
    }
  };
  if (signal) signal.addEventListener('abort', () => { run += 1; if (conn.removeEventListener) conn.removeEventListener('ready', follow); leave(off); });
  fresh = await load();
  if (signal && signal.aborted) return;
  if (conn.addEventListener) conn.addEventListener('ready', follow);
  await follow();
}

// A history with each run of edits made outside Morph as one row, the newest
// first in each: an hour of saves is one piece of work. brAIn's ⚙ › Dashboard
// draws its History by the same rule (panel/ui/25-features.js, `dashRuns`).
export function runsOf(log) {
  const runs = [];
  log.forEach((c) => {
    const run = runs[runs.length - 1];
    if (run && c.who === 'outside' && run[0].who === 'outside' && run[0].at - c.at <= 3600) run.push(c); else runs.push([c]);
  });
  return runs;
}

// What a page draws from (`morph/load`): everything, or only the ``parts``
// that moved. This code can be newer than the integration Home Assistant is
// running, until its next restart, and Home Assistant refuses, and logs as an
// error, a request with a key it does not know (3046). So `parts` is sent
// only to an integration that knows them. Which one is running: its answers
// say (`integration`), and before the first one the address this file came
// from does, which is the running integration's own (`/morph_static/<version>/`).
const PARTS_SINCE = [5, 9, 2];
let running = (/\/morph_static\/([^/]+)\//.exec(import.meta.url) || [])[1] || '';
const knowsParts = () => {
  const v = String(running).split('.').map(Number);
  const i = PARTS_SINCE.findIndex((n, k) => v[k] !== n);
  return i < 0 || v[i] > PARTS_SINCE[i];
};
export async function loadMorph(hass, parts) {
  const got = await hass.callWS({ type: 'morph/load', ...(parts && knowsParts() ? { parts } : {}) });
  if (got && got.integration) running = got.integration;
  if (got && got.scenes) setScenes(got.scenes);
  return got;
}

// What each scene sets, {scene: {entity: [state, brightness]}}, where Home
// Assistant knows it (scene_sets.py); null for any other scene, and while the
// integration running is older than this.
let SCENES = {};
function setScenes(sets) {
  if (JSON.stringify(sets) === JSON.stringify(SCENES)) return;
  SCENES = sets;
  window.dispatchEvent(new Event('morph-data'));
}
export const sceneSets = (eid) => own(SCENES, eid) || null;

// ---------------------------------------------------------------- old readings
// #688: the weather card said 57° while the outdoor chip beside it said
// 62.6°, drawn like a live reading. Home Assistant's frontend states carry
// `last_changed` and `last_updated` only, and a
// steady reading's `last_updated` is as old as a dead sensor's, so age alone
// says nothing. The panel marks an outdoor reading only when two things it
// has disagree: the reading is more than a degree off the weather entity's
// temperature AND its value has not changed for STALE_MIN minutes. It then
// says what was measured — the value has not changed since a time — and is
// dimmed; it does not claim the sensor is dead.
export const STALE_MIN = 30;
const OUTDOOR = /\b(?:outside|outdoors?|exterior|external|garden|yard|porch|patio|deck|balcony|driveway|weather)\b/i;
// A figure worked out from the air (dew point, feels like, a forecast, a
// day's high) is a temperature too, but not how warm it is outside now.
const DERIVED = /\b(?:dew|feels?|apparent|chill|heat index|wet bulb|forecast|high|low|min|max|minimum|maximum|average|mean|tomorrow|today)\b/i;
const tempWords = (st) => { const a = st.attributes || {}; return `${a.friendly_name || ''} ${st.entity_id.split('.')[1].replace(/_/g, ' ')}`; };
const isTemp = (st) => { const a = st.attributes || {}; return a.device_class === 'temperature' || /°/.test(a.unit_of_measurement || ''); };

// Whether a sensor is a reading of the outdoor air now (by its name): a
// candidate for the house's one outside figure (`outsideTemp`).
function isOutdoorTemp(hass, eid) {
  const st = ((hass && hass.states) || {})[eid];
  return !!st && domainOf(eid) === 'sensor' && isTemp(st) && OUTDOOR.test(tempWords(st)) && !DERIVED.test(tempWords(st));
}

// The weather entity Morph reads "now" from: the first with a temperature.
export function weatherNow(hass) {
  return Object.values((hass && hass.states) || {}).find((x) => x && domainOf(x.entity_id) === 'weather' && !UNAVAILABLE.includes(x.state) && x.attributes && isFinite(parseFloat(x.attributes.temperature))) || null;
}

export function outdoorStale(hass, eid, now) {
  const S = (hass && hass.states) || {}; const st = S[eid];
  if (!st || domainOf(eid) !== 'sensor') return '';
  if (!isTemp(st)) return '';
  if (!OUTDOOR.test(tempWords(st))) return '';
  const v = parseFloat(st.state);
  const w = weatherNow(hass);
  if (!isFinite(v) || !w) return '';
  if (Math.abs(v - parseFloat(w.attributes.temperature)) <= 1) return '';
  const t = Date.parse(st.last_changed || st.last_updated || '');
  if (!t || ((now || Date.now()) - t) / 60000 < STALE_MIN) return '';
  const at = changedAt(st);
  return at ? `unchanged since ${clock(at)}` : 'unchanged for a while';
}

// ------------------------------------------------- a device gone quiet
// A sensor whose battery died keeps its last reading in Home Assistant, which
// looks like a live one: `last_updated` of a steady reading is as old, and a
// restart makes it new again. brAIn asks each device's own radio, so which
// readings are only the last thing a silent device said, and when it was last
// heard, come from its feed (`quiet`), never from an age read here. An entity
// Home Assistant has updated since brAIn looked has spoken, and is live.
let QUIET = { at: 0, heard: {} };
export function setQuiet(feed) {
  const q = (feed && feed.quiet) || {};
  QUIET = { at: (q.at || 0) * 1000, heard: q.heard || {} };
}
export function heardWords(st) {
  const t = st ? own(QUIET.heard, st.entity_id) : 0;
  if (!t || UNAVAILABLE.includes(st.state) || Date.parse(st.last_updated || '') > QUIET.at) return '';
  const d = Math.round((Date.now() - t * 1000) / 86400000);
  return `last heard ${d < 1 ? ago(t * 1000) : d === 1 ? '1 day ago' : `${d} days ago`}`;
}
// Why a reading is drawn dimmed, or '' for one that is current.
export const staleWords = (hass, eid) => heardWords(((hass && hass.states) || {})[eid]) || outdoorStale(hass, eid);

// ------------------------------------------------- what a plug feeds
// The switches that carry one machine's power (a computer, a washer), as
// brAIn understands the house (its feed's `machines`): never guessed here
// from a word in a name, so without its word a switch is an ordinary one.
// What a switch feeds does not go out of date the way a reading does, so a
// feed too old for the rest still answers this.
let MACHINES = [];
export function setMachines(feed) { MACHINES = (feed && feed.machines) || []; }
export const feedsMachine = (eid) => MACHINES.includes(eid);
// A power sensor's reading in watts, or NaN for one that says nothing now.
const PER_WATT = { mW: 0.001, W: 1, kW: 1000 };
export const watts = (st) => (st && !UNAVAILABLE.includes(st.state) && !heardWords(st) ? parseFloat(st.state) * (PER_WATT[st.attributes.unit_of_measurement] || 1) : NaN);
// The entities of each device, read once per registry: Home Assistant hands a new one over when it changes.
const MATES = new WeakMap();
function deviceMates(hass, eid) {
  const reg = hass && hass.entities; const at = reg && (own(reg, eid) || {}).device_id;
  if (!at) return [];
  if (!MATES.has(reg)) {
    const by = new Map();
    Object.keys(reg).forEach((e) => { const d = reg[e].device_id; if (d) by.set(d, (by.get(d) || []).concat(e)); });
    MATES.set(reg, by);
  }
  return MATES.get(reg).get(at).filter((e) => e !== eid && hass.states[e]);
}
// What a plug's own device measures of the machine on it: its draw, and
// whether it runs. `shared` is a device with another outlet, whose draw it may be.
function machineParts(hass, eid) {
  const S = hass.states; const mates = deviceMates(hass, eid);
  const of = (d, dc) => mates.filter((e) => domainOf(e) === d && S[e].attributes.device_class === dc);
  return { meters: of('sensor', 'power'), runs: of('binary_sensor', 'running'), shared: mates.some((e) => domainOf(e) === 'switch' && !hass.entities[e].entity_category) };
}
// Whether turning this switch off now may stop a machine that is running: it
// is on, it feeds one, and what it draws is not known to be nothing. The draw
// is the card's own `options.power`, else what the same device measures.
export function cutsPower(hass, eid, card) {
  const S = hass.states; const st = S[eid];
  if (!st || st.state !== 'on' || !feedsMachine(eid)) return false;
  const named = card && card.options && card.options.power;
  const meters = named ? [named] : machineParts(hass, eid).meters;
  return !meters.length || meters.some((e) => !(Math.abs(watts(S[e])) < 1));
}
// A plug that is on is not a machine that is running. What the machine on a
// switch that is on is doing: the word, whether it is `going`, and since when
// (`st`, null for a draw, which moves without anything having happened). Null
// where nothing says, for a switch that is off, and for an ordinary switch,
// which are what the switch reads. It is said from the card's own
// `options.power`, else the device's running sensor, else its meter.
const IDLE_W = 5;
export function machineDoing(hass, eid, card) {
  const S = (hass && hass.states) || {}; const st = S[eid]; const named = card && card.options && card.options.power;
  if (!st || st.state !== 'on' || !(named || feedsMachine(eid))) return null;
  const draw = (w) => (Math.abs(w) < IDLE_W ? { word: 'Standby', going: false, st: null } : { word: `${Math.round(w)} W`, going: true, st: null });
  if (named && isFinite(watts(S[named]))) return draw(watts(S[named]));
  if (!feedsMachine(eid)) return null;
  const { meters, runs, shared } = machineParts(hass, eid);
  if (runs.length && runs.every((e) => ['on', 'off'].includes(S[e].state) && !heardWords(S[e]))) {
    if (runs.every((e) => S[e].state === 'off')) return { word: 'Idle', going: false, st: runs.length === 1 ? S[runs[0]] : null };
    if (runs.length === 1 && !shared) return { word: 'Running', going: true, st: S[runs[0]] };
  }
  const ws = meters.map((e) => watts(S[e]));
  const quiet = ws.length > 0 && ws.every((w) => Math.abs(w) < IDLE_W);
  const sole = ws.length === 1 && isFinite(ws[0]) && !shared;
  return quiet || sole ? draw(ws[0]) : null;
}

// ------------------------------------------------------------------- players
// Some players are a second name for a screen that has its own: a cast player
// (not a speaker) and a music system's player for a room. "On" there is an app
// left open with nothing playing, and says nothing about the screen.
const MUSIC_SYSTEMS = ['music_assistant'];
const inRegistry = (hass, eid) => own((hass && hass.entities) || {}, eid) || {};
function secondPlayer(hass, eid) {
  const by = inRegistry(hass, eid).platform; const st = own((hass && hass.states) || {}, eid);
  return MUSIC_SYSTEMS.includes(by) || (by === 'cast' && !(st && st.attributes.device_class === 'speaker'));
}
// What a player is doing, `[word, on]`: On is only a thing's own player saying
// so, or something playing or paused there. An idle one is Idle, and not on.
// Null for one that is not answering, whose own state is the word.
export function playerSays(hass, st) {
  if (!st || domainOf(st.entity_id) !== 'media_player' || UNAVAILABLE.includes(st.state)) return null;
  const plays = { playing: 'Playing', buffering: 'Playing', paused: 'Paused' }[st.state];
  if (plays) return [plays, true];
  if (st.state === 'on' && !secondPlayer(hass, st.entity_id)) return ['On', true];
  return ['off', 'standby'].includes(st.state) ? ['Off', false] : ['Idle', false];
}
// The players among `ids` that a screen among them already stands for, as
// {second: its own}: on its device, or a cast player with a device of its own
// whose name says no more than the screen's does ("Living Room Cast" beside
// "Living Room TV"; never "Living Room Projector", which is a screen of its
// own in the same room). A music system's has the same name. With nothing it
// can be a second name for, it is the only player that screen has.
export function secondPlayers(hass, ids) {
  const S = (hass && hass.states) || {}; const list = [...new Set(ids)].filter((e) => domainOf(e) === 'media_player' && S[e]);
  const dev = (e) => inRegistry(hass, e).device_id || e;
  const room = (e) => inRegistry(hass, e).area_id || (own((hass && hass.devices) || {}, dev(e)) || {}).area_id || inName(e);
  const nm = (e) => String(S[e].attributes.friendly_name || '').toLowerCase();
  // One in no room is in the room its name says ("Living Room TV").
  const areas = Object.values((hass && hass.areas) || {}).filter((a) => a && a.name).sort((a, b) => b.name.length - a.name.length);
  const inName = (e) => (areas.find((a) => ` ${nm(e)} `.includes(` ${a.name.toLowerCase()} `)) || {}).area_id || '';
  const said = (text) => String(text).toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
  // The words of a cast player's name that are not about casting, and those the screen answers to.
  const CASTING = ['cast', 'chromecast', 'google'];
  const roomWords = (e) => said((areas.find((a) => a.area_id === room(e)) || {}).name || '');
  const sameName = (o, e) => { const has = new Set([...said(nm(o)), ...roomWords(o), 'tv']); const words = said(nm(e)).filter((w) => !CASTING.includes(w)); return words.length > 0 && words.every((w) => has.has(w)); };
  const sound = (e) => ['speaker', 'receiver'].includes(S[e].attributes.device_class);
  const first = list.filter((e) => !secondPlayer(hass, e)); const out = {};
  list.filter((e) => secondPlayer(hass, e)).forEach((e) => {
    const cast = inRegistry(hass, e).platform === 'cast';
    const its = first.filter((o) => dev(o) === dev(e) || (!sound(o) && !(room(o) && room(e) && room(o) !== room(e)) && (cast ? sameName(o, e) : nm(o) === nm(e))));
    if (its.length) out[e] = its.find((o) => dev(o) === dev(e)) || its.find((o) => (playerSays(hass, S[o]) || [])[1]) || its[0];
  });
  return out;
}

// ---------------------------------------------------------------- outside now
// One answer to "how warm is it outside" for every figure Morph says about
// the outside (the night clock, the weather tile, an outdoor room's line).
// A walk found four on one page — the clock and the weather tile from the
// weather service, the yard's line from the outdoor sensor to a tenth, a
// chip from the sensor — each true of its own source. The rule: a live
// outdoor sensor, measured at the house, else the weather service's current
// temperature; whole degrees. "Live" is `staleWords`' rule, so a sensor the
// page already dims is not the figure. A sensor named
// outside/outdoor/exterior is preferred over one named for a place (a porch,
// a yard), then by entity id, so every surface lands on the same one. A
// tile for a named sensor still shows that sensor's own reading.
const OUTSIDE = /\b(?:outside|outdoors?|exterior|external)\b/i;
// A sensor named for the outside itself (not for a place, a porch or a
// yard, whose line keeps its own reading): its room's line says the one
// outside figure.
export const isOutsideTemp = (hass, eid) => isOutdoorTemp(hass, eid) && OUTSIDE.test(tempWords(hass.states[eid]));
export function outsideTemp(hass, now) {
  const S = (hass && hass.states) || {};
  const live = Object.values(S).filter((st) => st && isOutdoorTemp(hass, st.entity_id) && !UNAVAILABLE.includes(st.state) && isFinite(parseFloat(st.state)) && !heardWords(st) && !outdoorStale(hass, st.entity_id, now))
    .sort((a, b) => (OUTSIDE.test(tempWords(b)) - OUTSIDE.test(tempWords(a))) || (a.entity_id < b.entity_id ? -1 : a.entity_id > b.entity_id ? 1 : 0));
  if (live.length) { const v = parseFloat(live[0].state); return { value: v, text: `${Math.round(v)}°`, eid: live[0].entity_id, from: 'sensor' }; }
  const w = weatherNow(hass);
  if (!w) return null;
  const v = parseFloat(w.attributes.temperature);
  return { value: v, text: `${Math.round(v)}°`, eid: w.entity_id, from: 'weather' };
}

// ---------------------------------------------------------------- Minecraft
// What a tile for the BRUH Minecraft server says: whether it answers, and
// who is playing. Only the Online sensor and the Players online sensor stand
// for the server; every other entity of it (version, last backup, buttons)
// keeps its own value. The siblings are found through the entity registry's
// device, else by the integration's own prefix.
export function minecraftStatus(hass, eid) {
  const reg = (hass && hass.entities) || {}; const own = reg[eid];
  const role = /^binary_sensor\..*_online$/.test(eid || '') ? 'online' : /^sensor\..*_players_online$/.test(eid || '') ? 'players' : '';
  if (!role) return null;
  const S = hass.states; let sib;
  if (own) {
    if (own.platform !== 'bruh_minecraft') return null;
    const same = Object.keys(reg).filter((e) => reg[e].device_id && reg[e].device_id === own.device_id);
    sib = (dom, suffix) => same.find((e) => e.startsWith(dom + '.') && e.endsWith(suffix));
  } else {
    if (!/^(binary_sensor|sensor)\.bruh_minecraft_server_/.test(eid)) return null;
    sib = (dom, suffix) => `${dom}.bruh_minecraft_server${suffix}`;
  }
  const on = S[sib('binary_sensor', '_online')];
  if (!on || on.state !== 'on') return 'Offline';
  const pl = S[sib('sensor', '_players_online')];
  const n = pl ? parseInt(pl.state, 10) : NaN;
  const names = pl && Array.isArray(pl.attributes.players) ? pl.attributes.players.map((p) => (p && p.name) || p).filter(Boolean) : [];
  const tps = S[sib('sensor', '_tps_1m')]; const t = tps ? parseFloat(tps.state) : NaN;
  const who = !pl || isNaN(n) ? 'Online' : n <= 0 ? 'Online · nobody playing' : `${n} playing${names.length ? ': ' + names.join(', ') : ''}`;
  return who + (isFinite(t) ? ` · ${Math.round(t)} TPS` : '');
}

// ---------------------------------------------------------------- a printer
// What a tile for a printer of BRUH Bambu Studio says. The integration says
// it in parts: its Status sensor has the state and the figures, two yes-or-no
// sensors say whether the print has a problem and whether the plate is clear.
// Under the printer's own name the resting word of either ("OK", "Off") says
// nothing about the printer, so those two and Status say what it is doing.
// Which entity is which comes from the registry (`translation_key`), so a
// renamed one is still found, and every other entity keeps its own value.
const PRINTER_WORDS = { idle: 'Idle', prepare: 'Preparing', slicing: 'Slicing', running: 'Printing', pause: 'Paused', finish: 'Finished', failed: 'Failed' };
const PRINTER_SAYS = ['status', 'print_problem', 'plate_clear'];
// The printer's entities by what the integration calls them, or null for an
// entity that does not stand for its printer.
function printerParts(hass, eid) {
  const reg = (hass && hass.entities) || {}; const me = own(reg, eid);
  if (!me || me.platform !== 'bruh_bambu' || !me.device_id || !PRINTER_SAYS.includes(me.translation_key)) return null;
  const parts = {};
  Object.keys(reg).forEach((e) => { const r = reg[e]; if (r.platform === me.platform && r.device_id === me.device_id && r.translation_key) parts[r.translation_key] = e; });
  return parts;
}
// The picture for an entity of a printer, by the integration that made it, or '' for anything else.
const PRINTERS = { bruh_bambu: 'printer3d', bambu_lab: 'printer3d', moonraker: 'printer3d', octoprint: 'printer3d', prusalink: 'printer3d', bruh_print: 'printer', brother: 'printer', ipp: 'printer' };
export const printerIcon = (hass, eid) => own(PRINTERS, (own((hass && hass.entities) || {}, eid) || {}).platform) || '';
// `label` is the name the words stand under: a yes-or-no sensor under a name
// that says what it asks ("Print problem") keeps its answer.
function printerStatus(hass, eid, label) {
  const by = printerParts(hass, eid);
  if (!by) return null;
  const S = hass.states; const me = hass.entities[eid]; const pr = S[by.status];
  if (!pr || UNAVAILABLE.includes(S[eid].state)) return null;
  if (eid !== by.status && String(label || '').toLowerCase().includes(me.translation_key.replace(/_/g, ' '))) return null;
  // An open problem is what the problem sensor says itself, and leads what the other two say.
  const alert = !!S[by.print_problem] && S[by.print_problem].state === 'on';
  if (alert && eid === by.print_problem) return null;
  const say = (...parts) => ({ parts: (alert ? ['Print problem'] : []).concat(parts.filter(Boolean)), alert: alert && by.print_problem, from: by.status });
  if (pr.state === 'offline') return eid === by.status ? null : say(offlineWords(hass, by.status) || 'Offline');
  const word = own(PRINTER_WORDS, pr.state); const a = pr.attributes || {};
  if (!word) return null;
  if (pr.state === 'running' || pr.state === 'pause') {
    const pct = typeof a.progress === 'number' ? `${pr.state === 'pause' ? ' at' : ''} ${Math.round(a.progress)}%` : '';
    return say(word + pct, a.remaining_min > 0 && `${dur(a.remaining_min * 60000)} left`);
  }
  // A finished print stays the printer's state until the next one starts, so
  // what is still to do comes from the plate: seen clear, or a print on it.
  const over = pr.state === 'finish' || pr.state === 'failed';
  const pc = S[by.plate_clear]; const watch = S[by.failure_detection];
  const plate = pc ? (UNAVAILABLE.includes(pc.state) ? '' : pc.state === 'on' ? 'clear' : (pc.attributes || {}).state || 'occupied') : watch && (watch.attributes || {}).plate;
  // A failed one says so until then: a clear plate is no answer to it.
  if (pr.state === 'finish' && plate === 'clear') return say('Ready');
  return say(word + ((over || pr.state === 'idle') && plate === 'occupied' || (over && plate === 'printing') ? ' \u00b7 take the print off' : ''));
}

// A device whose tile says what the device is doing rather than the one
// entity's own word: `parts`, the first of which is always shown whole, `from`
// the entity they are read from, and `alert` the entity whose problem needs
// somebody, or false: two rows with the same one are one thing to see to.
export function deviceStatus(hass, eid, label) {
  if (!hass || !hass.states[eid]) return null;
  const mc = minecraftStatus(hass, eid);
  return mc ? { parts: [mc], alert: false, from: eid } : printerStatus(hass, eid, label);
}
// The other entities a tile's words are read from (`machineDoing` too): it changes when they do.
export function statusKin(hass, eid) {
  const { meters, runs } = feedsMachine(eid) ? machineParts(hass, eid) : { meters: [], runs: [] };
  return Object.values(printerParts(hass, eid) || {}).concat(meters, runs);
}

// ---------------------------------------------------------------- dead probes
// #787: a soil probe fell from 47% to a flat 0% and was drawn as bone-dry
// soil. Soil dries over hours; a moisture reading that lands on exactly 0
// straight from 10 or more (the reading before it, or any within the 15
// minutes before it) is a probe that stopped answering, was pulled out of the
// soil or lost its battery. Soil that dried down through the low numbers to 0
// is a real 0% and is left alone. `pts` is [time, value] in time order, the
// last one now.
export const CLIFF_FROM = 10;
const CLIFF_MS = 15 * 60000;
export function isMoisture(st) {
  if (!st || domainOf(st.entity_id) !== 'sensor') return false;
  const a = st.attributes || {};
  if (a.unit_of_measurement && a.unit_of_measurement !== '%') return false;
  return a.device_class === 'moisture' || /\b(soil|moisture)\b/i.test(`${a.friendly_name || ''} ${String(st.entity_id).replace(/_/g, ' ')}`);
}
export function fellToZero(pts) {
  const v = (pts || []).filter((p) => p && isFinite(p[1]));
  if (!v.length || v[v.length - 1][1] !== 0) return false;
  let i = v.length - 1;
  while (i > 0 && v[i - 1][1] === 0) i -= 1;
  if (i === 0) return false;
  const t0 = v[i][0];
  for (let j = i - 1; j >= 0; j -= 1) {
    if (j < i - 1 && t0 - v[j][0] > CLIFF_MS) break;
    if (v[j][1] >= CLIFF_FROM) return true;
  }
  return false;
}
// The probe's battery, as its own sensor says it (a voltage or a percentage),
// from the same device, else from an entity named like it, else its own
// battery_level attribute: "battery 1.6 V".
function batterySensors(hass, eid) {
  const S = (hass && hass.states) || {}; const reg = (hass && hass.entities) || {};
  const own = reg[eid]; const stem = String(eid).split('.')[1].replace(/_?(soil_)?moisture$/, '');
  const ids = own && own.device_id ? Object.keys(reg).filter((e) => e !== eid && reg[e].device_id === own.device_id)
    : stem ? Object.keys(S).filter((e) => e !== eid && domainOf(e) === 'sensor' && e.split('.')[1].startsWith(stem)) : [];
  return ids.map((e) => S[e]).filter((s) => s && (isFinite(parseFloat(s.state)) || domainOf(s.entity_id) === 'binary_sensor') && /battery/i.test(`${s.entity_id} ${s.attributes.friendly_name || ''} ${s.attributes.device_class || ''}`));
}
export function batteryOf(hass, eid) {
  const b = batterySensors(hass, eid).find((s) => isFinite(parseFloat(s.state)));
  if (b) return 'battery ' + fmt(b.state, b.attributes.unit_of_measurement || '');
  const lvl = hass && hass.states && hass.states[eid] && hass.states[eid].attributes && hass.states[eid].attributes.battery_level;
  return lvl != null && isFinite(Number(lvl)) ? `battery ${lvl}%` : '';
}
// 1568: a probe that has sat at exactly 0 for FLAT_MS, or is at an end of its
// range with a flat battery, has nothing to say: it is not bone-dry soil.
// Decided from the registry's device and the readings, never from the
// entity's name. brAIn doubts a reading by the same rule when a card asks it
// for a sentence (service/readings.py `doubts`): change both or neither.
const FLAT_MS = 12 * 3600000;
function lowBattery(hass, eid) {
  const own = batterySensors(hass, eid);
  if (own.some((s) => (domainOf(s.entity_id) === 'binary_sensor' ? s.state === 'on' : (s.attributes.unit_of_measurement || '%') === '%' && parseFloat(s.state) <= 15))) return true;
  const lvl = Number(hass && hass.states && hass.states[eid] && hass.states[eid].attributes && hass.states[eid].attributes.battery_level);
  return isFinite(lvl) && lvl <= 15;
}
function isPercentProbe(st) {
  const a = (st && st.attributes) || {};
  if (!st || domainOf(st.entity_id) !== 'sensor' || a.unit_of_measurement !== '%') return false;
  return (a.device_class === 'humidity' || a.device_class === 'moisture') && a.entity_category !== 'diagnostic';
}
// What a moisture tile says instead of 0% when its probe went dead, or ''.
export function probeOffline(hass, eid, pts) {
  const st = hass && hass.states && hass.states[eid];
  const zero = pts && pts.length && pts[pts.length - 1][1] === 0;
  const probe = isMoisture(st) || isPercentProbe(st);
  if (!probe || !zero || !fellToZero(pts)) return '';
  const bat = batteryOf(hass, eid);
  return 'Sensor offline · check the probe' + (bat ? ' · ' + bat : '');
}
// #2288: a probe that has sat at exactly 0 (for 12 hours, or with a flat
// battery) without falling there is still answering: Home Assistant holds
// its 0% readings. It was called offline, its zeros were cut from its line,
// and the chart then said Home Assistant had recorded nothing for it. It
// reads 0%, says for how long, and asks for the probe to be checked: "at 0%
// for 24 h · check the probe · battery 78%" as `text`, and as `tile` the same
// without the "at 0%" a tile's own figure already says; or ''. One at 100
// only with a flat battery: soaked soil and a wet night hold 100 for hours.
export function probeStuck(hass, eid, pts) {
  const st = hass && hass.states && hass.states[eid];
  const v = (pts || []).filter((p) => p && isFinite(p[1]));
  const end = v.length ? v[v.length - 1][1] : NaN;
  if (![0, 100].includes(end) || !(isMoisture(st) || isPercentProbe(st)) || fellToZero(v)) return '';
  let i = v.length - 1; while (i > 0 && v[i - 1][1] === end) i -= 1;
  const span = v[v.length - 1][0] - v[i][0];
  if (!((end === 0 && span >= FLAT_MS) || lowBattery(hass, eid)) || (st.attributes || {}).entity_category === 'diagnostic') return '';
  const bat = batteryOf(hass, eid);
  const how = span >= 3 * 3600000 ? `for ${Math.round(span / 3600000)} h` : span >= 3600000 ? `for ${dur(span)}` : '';
  return { how, text: [`at ${end}%` + (how ? ' ' + how : ''), 'check the probe', bat].filter(Boolean).join(' · '), tile: [how, 'check the probe', bat].filter(Boolean).join(' · ') };
}

// #1827, #1867: a line that does not fit is shortened by whole words, never
// cut mid-word by the browser. Every element drawn with `data-fit` (the mark
// to end a shortened line with: "" or "…"; "" also leaves out one word that
// cannot fit) and `data-full` (its whole text)
// is fitted to its own box after a render; a box that fits is left whole.
export function fitWords(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll('[data-fit][data-full]').forEach((el) => {
    const full = el.getAttribute('data-full'); const mark = el.getAttribute('data-fit') || '';
    // A redraw that put the whole text back (morph-dom) is fitted again.
    const keyOf = () => `${full}|${el.clientWidth}|${el.clientHeight}|${el.textContent}`;
    if (el._fitKey === keyOf()) return;
    if (el.textContent !== full) el.textContent = full;
    const over = () => el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
    if (el.clientWidth && over()) {
      const words = full.split(/\s+/).filter(Boolean);
      for (let n = words.length - 1; n >= 1; n--) {
        el.textContent = words.slice(0, n).join(' ').replace(/[\s,;:(\u2014\u2013-]+$/, '') + mark;
        if (!over()) break;
      }
      // One word that still does not fit is left out rather than cut where
      // the line has nothing to end on ("" marks a label whose colour says
      // the same, as an overlay chart's legend does beside its chips).
      if (!mark && over()) el.textContent = '';
    }
    el._fitKey = keyOf();
  });
}

// #1825: an appliance that dropped off the network said only "Not
// connected", which reads the same whether that is a fault or just the
// machine switched off at the wall. When it went offline, in ms (1 when that
// is not known), or 0. Read
// from structure, never from a name: the entity itself is a connectivity
// binary sensor that is off, or its own state is one of the connection
// values an integration's enum reports, or the device it belongs to (the
// entity registry) has exactly ONE connectivity sensor and that one is off.
// #1885: a device with several (a router's WAN beside its LAN, a hub's
// radios) has none that speaks for the whole device, so none of them decides
// for its siblings. `unavailable` is `lastSeen`'s.
const OFFLINE_STATES = ['offline', 'disconnected', 'not_connected'];
const isConn = (st) => !!st && domainOf(st.entity_id || '') === 'binary_sensor' && (st.attributes || {}).device_class === 'connectivity';
const connOff = (st) => isConn(st) && st.state === 'off';
export function offlineSince(hass, eid) {
  const S = (hass && hass.states) || {}; const st = S[eid];
  if (!st) return 0;
  const at = (s) => changedAt(s) || 0;
  if (connOff(st) || OFFLINE_STATES.includes(String(st.state).toLowerCase())) return at(st) || 1;
  const reg = (hass && hass.entities) || {}; const own = reg[eid];
  if (!own || !own.device_id) return 0;
  const links = Object.keys(reg).filter((e) => e !== eid && reg[e].device_id === own.device_id && isConn(S[e]));
  // Offline only when every link the device has is off: one link of several
  // (a router's WAN while its LAN is up) does not speak for the device.
  if (!links.length || !links.every((e) => connOff(S[e]))) return 0;
  return Math.max(...links.map((e) => at(S[e]))) || 1;
}
// #1885: a reading about harm (smoke, carbon monoxide, gas, a leak) keeps
// showing its own state when its device is offline, with the offline note
// beside it: "Offline" in its place hid a detector's Clear or Detected.
const SAFETY_CLASSES = ['smoke', 'carbon_monoxide', 'gas', 'moisture'];
export function safetyReading(st) {
  const dc = st && (st.attributes || {}).device_class;
  const d = st ? domainOf(st.entity_id || '') : '';
  return (d === 'binary_sensor' && SAFETY_CLASSES.includes(dc)) || (d === 'sensor' && dc === 'carbon_monoxide');
}
// "Offline since 6:50 PM", "Offline since yesterday 9:10 PM" (pastWhen), or ''.
export function offlineWords(hass, eid) {
  const t = offlineSince(hass, eid);
  if (!t) return '';
  return t > 1 ? 'Offline ' + since(t) : 'Offline';
}
