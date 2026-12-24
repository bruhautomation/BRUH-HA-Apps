// The salience list — docs/design/morph-vision.md §4.
//
// Every card and every room is an ITEM. For each item this module computes
// six numbers in [0, 1] from named sources (brAIn's measurements in
// `feed`, brAIn's cases, the entity's own state) and folds them into one
// score S, then into a band (Now, Lead, Shown, Folded) with hysteresis and
// a dwell, so a page laid out from it never flickers between two answers.
//
// It is PURE over what it is handed: no DOM, no fetches, no clock but
// `ctx.now`. The panel computes the list every ten seconds or on a salient
// event, and applies it to the page only at a quiet moment (§4.4); this
// module only says what the page would be.
//
// Three rules it never breaks:
//   * a missing source contributes 0 and says so — nothing here invents a
//     usual value (§4.7: "A page that said unusual for a Tuesday without a
//     Tuesday behind it would be the one lie that breaks the whole idea");
//   * recency only BOOSTS something that already has a reason.
//
// No habits and no viewer: the page is the same on every device for
// everybody, and nothing here reads who is looking or what anybody usually
// does. Nothing on the page reorders itself either; salience colours and
// words what is there, it never moves it.

import { hourWord, UNAVAILABLE, changedAt, toldAt } from './util.js';

export const BANDS = { now: { enter: 0.75, leave: 0.60 }, lead: { enter: 0.45, leave: 0.35 }, shown: { enter: 0.20, leave: 0.20 } };
export const BAND_ORDER = ['folded', 'shown', 'lead', 'now'];
export const MIN_DWELL_MS = 90000;
export const REARRANGE_SPACING_MS = 8000;
export const QUIET_TOUCH_MS = 1200;
export const QUIET_SCROLL_MS = 600;
export const NOW_MAX = 3;
export const NOW_MAX_PHONE = 2;
export const DECAY_AFTER_MS = 20 * 60000;
export const DECAY_STEP_MS = 10 * 60000;
export const ASKED_MS = 10 * 60000;
export const OCCUPIED_MS = 10 * 60000;
export const FEED_OFFLINE_MS = 7 * 86400000;
// [from, to] in minutes past midnight: armed_home is night inside it until
// brAIn has measured the house's own settle and wake.
export const UNMEASURED_NIGHT = [19 * 60, 9 * 60];

const SEVERITY_U = { critical: 1.0, serious: 0.7, warning: 0.4, info: 0.15 };
const SAFETY = ['smoke', 'gas', 'carbon_monoxide', 'moisture'];
const CLOSURE_DC = ['door', 'window', 'garage_door', 'opening', 'garage', 'gate'];
const TAU_MIN = { door: 10, lock: 10, light: 20, appliance: 60, media: 5, other: 20 };
const RUNNING = ['cleaning', 'returning', 'running', 'printing', 'washing', 'drying', 'active'];

const clamp01 = (v) => Math.max(0, Math.min(1, v));
const domainOf = (eid) => String(eid || '').split('.')[0];
const isSafety = (st) => !!(st && domainOf(st.entity_id) === 'binary_sensor' && SAFETY.includes((st.attributes || {}).device_class));
const isClosure = (st) => {
  if (!st) return false;
  const d = domainOf(st.entity_id); const dc = (st.attributes || {}).device_class;
  return d === 'lock' || (d === 'binary_sensor' && CLOSURE_DC.includes(dc)) || (d === 'cover' && ['garage', 'gate', 'door'].includes(dc));
};
// A sensor in dispute (`disputeDoors`) is not lifted as open: its lock is
// lifted as unlocked instead, which is true either way.
const isOpenState = (st) => !!st && !st.disputed && ['on', 'open', 'opening', 'unlocked', 'unlocking'].includes(st.state);

// A lock's own door sensor that reads open while its door's dedicated
// contact sensor reads closed and the lock is locked is the sensor, not the
// door (#1130). Which sensor and contact are one door is brAIn's to say,
// from the registries (`feed.door_pairs`, `closures.door_pairs`); this is
// the same rule as `closures.outvoted`, read against the live states. The
// states handed back carry that sensor as closed and nothing else changed;
// a contact that reads open is never outvoted.
export function trustDoors(states, pairs) {
  if (!states || !pairs) return states;
  let out = null;
  Object.keys(pairs).forEach((sensor) => {
    const p = pairs[sensor] || {};
    const s = states[sensor]; const c = states[p.contact]; const l = states[p.lock];
    // The partner must say it is a door (`closures.PARTNER_CLASSES`): a
    // window or an opening is another opening, never this door's answer.
    const door = c && (c.attributes || {}).device_class === 'door';
    if (s && s.state === 'on' && door && c.state === 'off' && l && l.state === 'locked') {
      out = out || { ...states };
      out[sensor] = { ...s, state: 'off', outvoted_by: p.contact };
    }
  });
  return out || states;
}

// The same pair with the lock NOT locked: the lock's sensor says open and
// the contact says closed, and #1130 settles nothing (`closures.disputed`).
// The sensor keeps its state and is marked `disputed` (the contact's id),
// so nothing Morph draws states the door as open: the story, a case's
// claim and the list read the mark, and the lock says "unlocked".
export function disputeDoors(states, pairs) {
  if (!states || !pairs) return states;
  let out = null;
  Object.keys(pairs).forEach((sensor) => {
    const p = pairs[sensor] || {};
    const s = states[sensor]; const c = states[p.contact]; const l = states[p.lock];
    const door = c && (c.attributes || {}).device_class === 'door';
    if (s && s.state === 'on' && door && c.state === 'off' && !(l && l.state === 'locked')) {
      out = out || { ...states };
      out[sensor] = { ...s, disputed: p.contact };
    }
  });
  return out || states;
}

// ---------------------------------------------------------------- periods

// Minutes since local midnight.
export function minuteOf(ms) { const d = new Date(ms); return d.getHours() * 60 + d.getMinutes(); }
const weekend = (ms) => { const w = new Date(ms).getDay(); return w === 0 || w === 6; };

// Day, evening, night or away (§4.2), read from the house's own measured
// rhythm and its alarm, never from the clock alone: an unmeasured house has
// no evening and no night but the alarm's and its sleepers'.
//
// "Night: alarm armed" (§4.2). Which panel is the house's alarm is the
// panel's to say (`ctx.alarms`, the alarm panels on the dashboard) — the
// first panel in the states map may be a camera system's, never armed at
// bedtime. `armed_night` is night whatever the clock says; `armed_home` is
// the bedtime arming in a house that has no night mode, so it is night
// inside the measured settle-to-wake window, and — until brAIn has measured
// a rhythm — whenever it is set between 7 PM and 9 AM, because waiting for
// a measurement that may be weeks away meant a house armed for bed never
// got its night page. The window is wide on purpose: it only has to tell a
// bedtime arming from a house armed "stay" at noon, never to place bedtime.
export function alarmStates(ctx) {
  const S = ctx.states || {};
  const named = (ctx.alarms || []).map((e) => S[e]).filter(Boolean);
  if (named.length) return named;
  return Object.values(S).filter((s) => domainOf(s.entity_id) === 'alarm_control_panel');
}

export function period(ctx) {
  const S = ctx.states || {};
  const people = Object.values(S).filter((s) => domainOf(s.entity_id) === 'person');
  const home = people.filter((s) => s.state === 'home');
  // Nobody is home when everybody whose place is known is out. A person with
  // no tracker (Home Assistant makes one for the owner) says nothing either
  // way, and one whose tracker has not answered yet may be home.
  const unsaid = people.filter((s) => ['unknown', 'unavailable'].includes(s.state));
  const waiting = unsaid.some((s) => ((s.attributes || {}).device_trackers || []).length);
  if (people.length > unsaid.length && !home.length && !waiting) return 'away';
  const alarms = alarmStates(ctx);
  const armed = (word) => alarms.some((a) => a.state === word);
  if (armed('armed_night')) return 'night';
  if (armed('armed_away') && !home.length) return 'away';
  const feed = ctx.feed || {};
  const r = feed.rhythm && feed.rhythm[weekend(ctx.now) ? 'weekend' : 'weekday'];
  const m = minuteOf(ctx.now);
  if (r && r.settle != null && r.wake != null) {
    const settle = r.settle, wake = r.wake;
    const inNight = settle > wake ? (m >= settle || m < wake) : (m >= settle && m < wake);
    if (inNight || (armed('armed_home') && (m >= settle - 60 || m < wake))) return 'night';
    if (m >= settle - 150 && m < settle) return 'evening';
  } else if (armed('armed_home') && (m >= UNMEASURED_NIGHT[0] || m < UNMEASURED_NIGHT[1])) return 'night';
  // "Or every tracked person asleep": every room that can say it is asleep
  // says so, and there are at least two of them (one asleep room is a
  // child's bedtime, not the house's).
  if (ctx.allAsleep) return 'night';
  if (ctx.anyAsleep) return 'evening';
  return 'day';
}

// Whether one entity says its room is asleep (§6.4). A mode (a select set
// to Sleep), a sleep switch or sensor that is on, or a sensor whose state
// is asleep. A name that says sleep AND names a device is a control used at
// night, not a sleeper: "Sleeping headphones fan" on is a fan running, and
// it used to flip the whole house into its evening.
const SLEEP_WORD = /\b(sleep|sleeping|asleep|bedtime)\b/i;
const DEVICE_WORD = /\b(fan|fans|light|lights|lamp|headphones?|speaker|sound|noise|machine|music|tv|heater|heat|humidifier|purifier|plug|outlet|socket|blind|blinds|shade|curtain|timer|alarm clock)\b/i;
const SLEEP_STATE = /^(sleep|sleeping|asleep|night|in bed|in_bed|light sleep|deep sleep|rem)$/i;
export function sleepSignal(eid, st) {
  if (!st) return false;
  const d = domainOf(eid);
  const name = String(eid).split('.')[1].replace(/_/g, ' ') + ' ' + String((st.attributes || {}).friendly_name || '');
  if ((d === 'input_select' || d === 'select') && /^(sleep|sleeping|asleep|night)$/i.test(st.state)) return true;
  if (d === 'sensor' && SLEEP_WORD.test(name) && SLEEP_STATE.test(String(st.state))) return true;
  if (['input_boolean', 'switch', 'binary_sensor'].includes(d) && st.state === 'on' && SLEEP_WORD.test(name) && !DEVICE_WORD.test(name)) return true;
  return false;
}

// A sensor that tracks somebody's sleep ("… Sleep": In bed / Up) and so
// outranks every other sign in its room: 'asleep', 'awake', or null when the
// entity is not such a tracker or cannot say right now.
const AWAKE_STATE = /^(up|awake|out of bed|out_of_bed|woke|woken)$/i;
export function sleepTracker(eid, st) {
  if (!st || domainOf(eid) !== 'sensor') return null;
  const name = String(eid).split('.')[1].replace(/_/g, ' ') + ' ' + String((st.attributes || {}).friendly_name || '');
  if (!SLEEP_WORD.test(name) || DEVICE_WORD.test(name)) return null;
  const s = String(st.state);
  if (SLEEP_STATE.test(s)) return 'asleep';
  if (AWAKE_STATE.test(s)) return 'awake';
  return null;
}

// ------------------------------------------------------------------ inputs

function deviation(st, feed, now) {
  if (!st) return { d: 0 };
  const eid = st.entity_id;
  const n = feed && feed.normal && feed.normal[eid];
  const v = parseFloat(st.state);
  if (n && n.now && isFinite(v)) {
    const [median, spread] = n.now;
    if (spread > 0 && isFinite(median)) {
      // brAIn's checks say what a person would notice (`move`, in the
      // sensor's unit) and which way is a problem (`harm`: "up" for a
      // fridge or a freezer). A reading inside the move, or off the
      // harmless way, is not unusual here either (#1993): no line, no lift.
      const diff = v - median;
      if (Math.abs(diff) < (Number(n.move) || 0)) return { d: 0 };
      if ((n.harm === 'up' && diff <= 0) || (n.harm === 'down' && diff >= 0)) return { d: 0 };
      const z = Math.abs(diff) / spread;
      return { d: clamp01((z - 2) / 4), usual: median, unit: n.unit || (st.attributes || {}).unit_of_measurement || '', value: v };
    }
  }
  const door = feed && feed.doors && feed.doors[eid];
  if (door && door.now != null && isClosure(st)) {
    const openShare = Number(door.now);
    const p = isOpenState(st) ? openShare : 1 - openShare;
    return { d: clamp01(1 - p), share: openShare };
  }
  return { d: 0, unmeasured: true };
}

function urgency(st, cases) {
  let u = 0; let c = null;
  (cases || []).forEach((x) => { const v = SEVERITY_U[x.severity] || 0.15; if (v > u) { u = v; c = x; } });
  if (isSafety(st) && st.state === 'on') return { u: 1, safety: true, c };
  return { u, c };
}

function progress(st, feed, now) {
  if (!st) return { g: 0 };
  const a = (feed && feed.appliances && feed.appliances[st.entity_id]) || null;
  if (a && a.state === 'finished') return { g: 0.9, finished: true, since: a.since };
  if (a && a.state === 'running') return { g: 0.5, running: true };
  const d = domainOf(st.entity_id);
  if (d === 'vacuum' && RUNNING.includes(st.state)) return { g: 0.5, running: true };
  if (d === 'timer' && st.state === 'active') return { g: 0.5, running: true };
  if (d === 'media_player' && st.state === 'playing') return { g: 0.5, running: true, media: true };
  if (d === 'sensor' && /print|progress/.test(st.entity_id) && (st.attributes || {}).unit_of_measurement === '%') {
    const p = parseFloat(st.state);
    if (isFinite(p) && p > 0 && p < 100) return { g: 0.5, running: true, pct: p };
  }
  if (d === 'switch' && /irrigat|sprinkler|zone/i.test(st.entity_id) && st.state === 'on') return { g: 0.5, running: true };
  return { g: 0 };
}

const kindForTau = (st) => {
  const d = domainOf(st && st.entity_id);
  if (d === 'lock' || isClosure(st)) return 'door';
  if (d === 'light') return 'light';
  if (d === 'media_player') return 'media';
  if (d === 'vacuum' || d === 'timer' || d === 'sensor') return 'appliance';
  return 'other';
};

// What this page knows of one entity: the state it was last seen in (`s`), when
// it went into it (`at`), and when it last changed at all (`now`), in ms, 0 for
// a time nobody knows. A time from Home Assistant's start (`changedAt`) counts
// only when the page saw the entity in another state before (`was`, from the
// last list): a door somebody opens as the house comes back leads as any other
// does, and one that was open all along is not news.
function look(st, was = {}) {
  const t = changedAt(st);
  if (!st || UNAVAILABLE.includes(st.state)) return { ...was, now: t || 0 };
  const saw = !!was.s && was.s !== st.state;
  const at = t || (saw ? Date.parse(st.last_changed) : was.saw || toldAt(was.at) ? was.at : 0) || 0;
  return { s: st.state, at, now: at, saw: saw || (!t && !!was.saw) };
}

function recency(st, at, now) {
  return at ? Math.exp(-Math.max(0, now - at) / (TAU_MIN[kindForTau(st)] * 60000)) : 0;
}

// The six inputs for one entity, with what they were read from. `at`: when it
// last changed (`look`).
export function inputs(st, ctx, at) {
  const feed = ctx.feed || {};
  const dv = deviation(st, feed, ctx.now);
  const ur = urgency(st, (ctx.casesByEntity || {})[st && st.entity_id]);
  const pr = progress(st, feed, ctx.now);
  const r = recency(st, at, ctx.now);
  return { d: dv.d, u: ur.u, g: pr.g, h: 0, r, v: 1, dv, ur, pr, hb: {} };
}

// ------------------------------------------------------------------ score

// §4.2's reweighting for the house's period.
export function reweight(inp, st, per) {
  const o = { ...inp };
  const d = domainOf(st && st.entity_id);
  if (per === 'evening') {
    if (d === 'media_player') o.g = Math.min(1, o.g * 1.2);
    if (o.asleepRoom) o.d = Math.min(1, o.d * 1.5);
  } else if (per === 'night') {
    if ((d === 'lock' || isClosure(st)) && isOpenState(st)) o.d = 1;
    if (d === 'light') o.d *= 0.5;
  } else if (per === 'away') {
    if (d === 'lock' || isClosure(st) || d === 'camera' || isSafety(st)) o.d = Math.min(1, o.d * 1.5);
  }
  return o;
}

export function score(i) {
  const core = 1 - (1 - i.u) * (1 - i.d) * (1 - 0.8 * i.g) * (1 - 0.7 * i.h * i.v);
  const boost = i.d + i.u + i.g > 0 ? 0.15 * i.r : 0;
  return Math.max(0, Math.min(1, core + boost));
}

// The band S enters, given where it was (hysteresis): entering a band
// needs its enter threshold, staying needs only its leave threshold.
export function bandFor(S, was) {
  const wasI = BAND_ORDER.indexOf(was || 'folded');
  for (let i = BAND_ORDER.length - 1; i >= 1; i--) {
    const name = BAND_ORDER[i]; const b = BANDS[name];
    if (S >= b.enter) return name;
    if (wasI >= i && S >= b.leave) return name;
  }
  return 'folded';
}

// ----------------------------------------------------------- the reasons

// The because line (§11): one sentence out of a closed set, in the item's
// meaning colour. Never a reason without a measurement behind it.
export function because(x, ctx) {
  if (x.pinned) return { text: x.pinned === 'active' ? 'kept here while it is on' : 'kept here', color: 'var(--violet)', kind: 'pinned' };
  if (x.asked) return { text: 'because you asked', color: 'var(--violet)', kind: 'asked' };
  const i = x.inp;
  if (!i) return null;
  if (i.ur.safety) return { text: 'tripped', color: 'var(--rose)', kind: 'urgency' };
  if (i.ur.c && i.u >= i.d && i.u >= i.g) return { text: i.ur.c.claim || i.ur.c.text || 'brAIn noticed this', color: i.u >= 0.7 ? 'var(--rose)' : 'var(--amber)', kind: 'urgency' };
  if (i.pr.finished) return { text: i.pr.since ? `finished ${agoWords(ctx.now - i.pr.since * 1000)}` : 'finished', color: 'var(--amber)', kind: 'progress' };
  if (i.pr.running && i.g >= i.d) return { text: i.pr.pct != null ? `in progress · ${Math.round(i.pr.pct)}%` : 'in progress', color: 'var(--amber)', kind: 'progress' };
  if (i.d > 0) {
    if (i.dv.usual != null) return { text: `${fmtv(i.dv.value, i.dv.unit)}, usually about ${fmtv(i.dv.usual, i.dv.unit)} at this hour`, color: i.d >= 0.7 ? 'var(--rose)' : 'var(--amber)', kind: 'deviation' };
    if (i.dv.share != null) return { text: x.night && x.open ? 'open at night' : `unusual for ${hourWord(ctx.now)}`, color: x.night ? 'var(--rose)' : 'var(--amber)', kind: 'deviation' };
    if (x.night) return { text: 'open at night', color: 'var(--rose)', kind: 'deviation' };
  }
  if (i.dv.unmeasured && x.S >= BANDS.shown.enter) return { text: 'no usual yet', color: 'var(--quiet)', kind: 'none' };
  return null;
}

function fmtv(v, unit) {
  const n = Number(v);
  if (!isFinite(n)) return String(v);
  const s = Math.abs(n) >= 100 ? n.toFixed(0) : n.toFixed(1).replace(/\.0$/, '');
  return s + (unit ? (unit.startsWith('°') || unit === '%' ? unit : ' ' + unit) : '');
}
function agoWords(ms) {
  const m = Math.max(0, Math.round(ms / 60000));
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60); return `${h} h ago`;
}

// ----------------------------------------------------------- the whole list

// `items`: [{id, sec, entities: [eid], primary: eid, caseIds?: [], case?: case}]
// `prev`:  the previous result: its `state` ({id: {band, since, liftedAt}}) and `seen` ({eid: look()})
// Returns {items: {id: {...}}, rooms: {sec: {S, occupied}}, now: [ids], top: [ids], state, seen, period}.
export function compute(items, ctx, prev) {
  const per = ctx.period || period(ctx);
  const now = ctx.now;
  const P = (prev && prev.state) || {};
  const out = {};
  const S = ctx.states || {};
  const before = (prev && prev.seen) || {}; const seen = {};
  const changed = (eid) => (seen[eid] || (seen[eid] = look(S[eid], before[eid]))).now;
  items.forEach((it) => {
    let best = null;
    const ents = it.entities && it.entities.length ? it.entities : [it.primary];
    ents.forEach((eid) => {
      const st = S[eid];
      if (!st && !it.case) return;
      let inp = inputs(st, ctx, changed(eid));
      inp.asleepRoom = !!(ctx.asleepRooms && ctx.asleepRooms[it.sec]);
      inp = reweight(inp, st, per);
      const sc = score(inp);
      if (!best || sc > best.S) best = { S: sc, inp, eid, st };
    });
    if (it.case) {
      const u = SEVERITY_U[it.case.severity] || 0.15;
      const inp = { d: 0, u, g: 0, h: 0, r: 0, v: 1, dv: { d: 0 }, ur: { u, c: it.case }, pr: {}, hb: {} };
      const sc = score(inp);
      if (!best || sc > best.S) best = { S: sc, inp, eid: it.case.entity_id || '', st: null, isCase: true };
    }
    if (!best) { out[it.id] = { id: it.id, sec: it.sec, S: 0, band: 'folded' }; return; }
    let Sx = best.S;
    const was = P[it.id] || {};
    // A pin keeps a card in Now; a pin "while it is on" only while it is.
    const pin = ctx.pins && ctx.pins[it.id];
    const pinnedNow = pin === true || (pin === 'active' && best.st && (isOpenState(best.st) || ['playing', 'cleaning', 'heating', 'cooling'].includes(best.st.state) || best.inp.g > 0));
    const asked = ctx.asked && ctx.asked[it.id] && ctx.asked[it.id] > now;
    if (pinnedNow || asked) Sx = Math.max(Sx, 0.8);
    // Not this: suppressed for today, whatever lifted it.
    if (ctx.suppressed && ctx.suppressed[it.id]) Sx = Math.min(Sx, BANDS.lead.enter - 0.01);
    // Decay: in Now and untouched past its window.
    if (was.band === 'now' && was.liftedAt && !pinnedNow && !asked && !best.inp.ur.safety) {
      const touched = (ctx.touched && ctx.touched[it.id]) || 0;
      const from = Math.max(was.liftedAt, touched);
      const win = DECAY_AFTER_MS;
      const over = now - from - win;
      if (over > 0) Sx *= Math.pow(0.5, over / DECAY_STEP_MS);
    }
    let band = bandFor(Sx, was.band);
    // Dwell: a band entered stays at least MIN_DWELL_MS before a lower one takes it.
    const wasI = BAND_ORDER.indexOf(was.band || 'folded');
    if (was.band && BAND_ORDER.indexOf(band) < wasI && was.since && now - was.since < MIN_DWELL_MS) band = was.band;
    // Urgent goes at once (§4.4): a safety trip, a serious case, and a
    // door or lock that just opened at night — the 3 AM moment, a cut.
    const at = best.st ? changed(best.eid) : 0;
    const just = !!at && now - at < 120000;
    // A cut is the one change that goes even under a hand (a safety trip,
    // a door opening at night); everything else urgent only skips the
    // spacing between rearrangements (§4.4), as does a door open at night
    // when nobody knows since when.
    const night = per === 'night' && best.st && (domainOf(best.st.entity_id) === 'lock' || isClosure(best.st));
    const open = best.st && isOpenState(best.st);
    const cut = !!(best.inp.ur.safety || (night && open && just));
    const urgent = cut || best.inp.u >= 0.7 || !!(night && open && !changedAt(best.st));
    const x = { id: it.id, sec: it.sec, S: Sx, band, eid: best.eid, inp: best.inp, urgent, cut, just, isCase: !!best.isCase, pinned: pinnedNow ? pin : null, asked, night, open };
    x.why = because(x, ctx);
    x.color = colorOf(x);
    out[it.id] = x;
  });
  // Now: at most N, highest first; the rest wait at the top of their room.
  const max = ctx.nowMax || NOW_MAX;
  const nowIds = Object.values(out).filter((x) => x.band === 'now').sort((a, b) => b.S - a.S || String(a.id).localeCompare(String(b.id)));
  // One thing is lifted once: two cards for the same lock (the Entry and
  // the Security room both carry it) are one card in Now, the first.
  const seenE = new Set(); const kept = [];
  // At night the page is the one thing that is wrong (§11): Now holds only
  // what the night floors lift (an open closure, an unlocked lock), an
  // urgent trip, a rose case or a pin. A warm room waits for the morning.
  const nightOk = (x) => x.urgent || (x.night && x.open) || x.pinned || (x.isCase && x.color === 'var(--rose)');
  nowIds.forEach((x) => {
    const k = x.eid || x.id;
    if (per === 'night' && !nightOk(x)) { x.band = 'lead'; return; }
    if (seenE.has(k) || kept.length >= max) { x.band = 'lead'; x.waiting = !seenE.has(k); x.twin = seenE.has(k); return; }
    seenE.add(k); kept.push(x);
  });
  const now_ = kept.map((x) => x.id);
  const state = {};
  Object.values(out).forEach((x) => {
    const was = P[x.id] || {};
    state[x.id] = { band: x.band, since: was.band === x.band ? was.since || now : now, liftedAt: x.band === 'now' ? (was.band === 'now' ? was.liftedAt || now : now) : 0 };
  });
  // Rooms: the max of their items, plus 0.1 when occupied.
  const rooms = {};
  Object.values(out).forEach((x) => {
    const r = rooms[x.sec] || (rooms[x.sec] = { S: 0, top: null });
    if (x.S > r.S) { r.S = x.S; r.top = x.id; }
  });
  Object.keys(ctx.occupied || {}).forEach((sec) => {
    if (ctx.occupied[sec]) { const r = rooms[sec] || (rooms[sec] = { S: 0, top: null }); r.S = Math.min(1, r.S + 0.1); r.occupied = true; }
  });
  const top = Object.values(out).filter((x) => x.S >= BANDS.lead.enter && x.why && x.why.kind !== 'none').sort((a, b) => b.S - a.S).map((x) => x.id);
  return { items: out, rooms, now: now_, top, state, seen, period: per, at: now };
}

// The meaning colour (§9.2) for an item.
export function colorOf(x) {
  if (!x || !x.inp) return 'var(--text)';
  if (x.urgent || (x.night && x.open)) return 'var(--rose)';
  if (x.asked || x.pinned) return 'var(--violet)';
  if (x.inp.d > 0 || x.inp.u > 0 || x.inp.pr.finished) return 'var(--amber)';
  return 'var(--text)';
}

// Whether the page may rearrange now (§4.4). `ui`: {lastTouch, pointerDown,
// open, lastScroll, lastArrange}; `urgent`: true for an item entering Now
// with u ≥ 0.7, 'cut' for a safety trip or a door opening at night.
export function quietMoment(ui, now, urgent) {
  // A cut (a safety trip, a door opening at night) goes at once, whatever
  // hands are on the page: that is the one moment speed beats grace.
  if (urgent === 'cut') return true;
  if (ui.pointerDown) return false;
  if (ui.open) return false;
  if (now - (ui.lastTouch || 0) < QUIET_TOUCH_MS) return false;
  if (now - (ui.lastScroll || 0) < QUIET_SCROLL_MS) return false;
  // Anything else urgent (a case at u ≥ 0.7 entering Now) is exempt from
  // the spacing and nothing else (§4.4).
  if (!urgent && now - (ui.lastArrange || 0) < REARRANGE_SPACING_MS) return false;
  return true;
}

// A feed older than its own stale_after_s is brAIn offline (said, and still
// used); past a week it is not used at all (state-only salience).
export function feedHealth(feed, nowMs, mtimeMs) {
  if (!feed || !feed.v) return { state: 'none', usable: false };
  const at = (mtimeMs || (feed.at || 0) * 1000);
  const age = nowMs - at;
  if (age > FEED_OFFLINE_MS) return { state: 'expired', usable: false };
  if (age > (feed.stale_after_s || 7200) * 1000) return { state: 'offline', usable: true };
  return { state: 'ok', usable: true };
}
