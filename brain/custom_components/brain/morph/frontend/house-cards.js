// What a card of the house's own is handed as `hass`.
//
// A card in /config/morph/cards or /config/morph/types is the household's
// file, and Morph never rewrites one for an update. Some of them ask brAIn
// with `conversation/process` and an `extra_system_prompt`, a field Home
// Assistant's own command has never had: it refuses the whole message, and
// the card says so to whoever typed it. So such a card gets a `hass` of its
// own, a copy whose `callWS` and `connection.sendMessagePromise` send exactly
// that call as `morph/agent` (websocket.py), which takes the same words and
// answers in the same shape. Everything else goes through as it is, and the
// page's own `hass` and connection are never changed: Home Assistant's cards
// and everybody else's go on using those.
//
// The card's class is what is changed, once, as its file defines it: it holds
// wherever the card is drawn (Morph's page, a dashboard, inside a stack, a
// page Cast draws), because all of them set `hass` on the element.
//
// That `hass` also says when something really changed, `changedAt(entity_id)`:
// the time Morph's own cards say (util.js), in ms, or '' while it is looked
// up and where nobody knows. The card is handed `hass` again once it is known.

import { changedAt, setClock } from './util.js';

export const CARDS_BASE = '/morph_cards/'; // CARDS_URL in const.py
const FIELD = 'extra_system_prompt';
// Every field of Home Assistant's command, and the one it lacks. A message
// with anything else is not the call this knows.
const KNOWN = new Set(['type', 'text', 'conversation_id', 'language', 'agent_id', 'device_id', 'satellite_id', FIELD]);

export function asksWithContext(msg) {
  return !!msg && typeof msg === 'object' && msg.type === 'conversation/process' && FIELD in msg
    && (msg[FIELD] == null || typeof msg[FIELD] === 'string') && Object.keys(msg).every((k) => KNOWN.has(k));
}

// `send` for one message: the call above through `morph/agent`, and once more
// without the field where the integration running has no such command yet.
// Only a call nobody heard is sent again.
export function carrying(send) {
  return (msg, ...rest) => {
    if (!asksWithContext(msg)) return send(msg, ...rest);
    const { type, [FIELD]: context, ...plain } = msg;
    return send({ ...plain, type: 'morph/agent', ...(context ? { context } : {}) }, ...rest).catch((e) => {
      if (!e || !['unknown_command', 'invalid_format'].includes(e.code)) throw e;
      return send({ type, ...plain }, ...rest);
    });
  };
}

const CONNS = new WeakMap(); // the page's connection -> the card's view of it
function connectionFor(conn) {
  if (!CONNS.has(conn)) {
    const own = new Map(); // a method, and the one bound to the real connection
    const send = carrying((...a) => conn.sendMessagePromise(...a));
    CONNS.set(conn, new Proxy(conn, {
      get(target, key) {
        if (key === 'sendMessagePromise') return send;
        const v = Reflect.get(target, key, target);
        if (typeof v !== 'function') return v;
        if (!own.has(v)) own.set(v, v.bind(target));
        return own.get(v);
      },
      set: (target, key, v) => Reflect.set(target, key, v, target),
    }));
  }
  return CONNS.get(conn);
}

const HANDED = new WeakMap(); // the page's hass -> the card's, one each: cards compare them
const OURS = new WeakSet();
export function hassFor(h) {
  if (!h || typeof h !== 'object' || OURS.has(h)) return h;
  if (!HANDED.has(h)) {
    const out = { ...h };
    if (typeof h.callWS === 'function') out.callWS = carrying((...a) => h.callWS(...a));
    if (h.connection && typeof h.connection.sendMessagePromise === 'function') out.connection = connectionFor(h.connection);
    out.changedAt = (eid) => {
      setClock(h);
      const st = h.states && Object.prototype.hasOwnProperty.call(h.states, eid) ? h.states[eid] : null;
      const at = changedAt(st, true);
      if (st && !at) waitFor(eid);
      return at;
    };
    HANDED.set(h, out);
    OURS.add(out);
  }
  return HANDED.get(h);
}

// The cards given a `hass`, and the times asked for that were not known yet:
// once one is, every such card is handed a new `hass`, which is once or twice
// in a page's life.
const CARDS = new Set(); // WeakRefs
const GIVEN = new WeakMap(); // a card -> the page's hass it was last handed
const WAITS = new Set(); // entity ids
let listening = false;
function waitFor(eid) {
  WAITS.add(eid);
  if (listening || typeof window === 'undefined') return;
  listening = true;
  window.addEventListener('morph-data', () => {
    if (!WAITS.size) return;
    const cards = [];
    CARDS.forEach((ref) => { const el = ref.deref(); if (!el) CARDS.delete(ref); else if (el.isConnected) cards.push(el); });
    const known = new Set();
    cards.forEach((el) => { const S = GIVEN.get(el).states || {}; WAITS.forEach((e) => { if (changedAt(S[e], true)) known.add(e); }); });
    if (!known.size) return;
    known.forEach((e) => WAITS.delete(e));
    cards.forEach((el) => HANDED.delete(GIVEN.get(el)));
    cards.forEach((el) => { try { el.hass = GIVEN.get(el); } catch (e) { console.warn('brAIn: a house card could not draw again', e); } }); // eslint-disable-line no-console
  });
}
function given(el, h) {
  if (h && !OURS.has(h)) { if (!GIVEN.has(el)) CARDS.add(new WeakRef(el)); GIVEN.set(el, h); }
  return hassFor(h);
}

const DONE = new WeakSet();
// Give a card's class a `hass` that arrives through hassFor. After the class
// is defined, because that is when Lit makes its own accessors.
export function handHass(Cls) {
  const proto = Cls && Cls.prototype;
  if (!proto || DONE.has(proto)) return;
  let at = proto;
  while (at && !Object.prototype.hasOwnProperty.call(at, 'hass')) at = Object.getPrototypeOf(at);
  const was = at ? Object.getOwnPropertyDescriptor(at, 'hass') : null;
  if (was && !was.set) return; // read-only: nobody can hand it one
  DONE.add(proto);
  if (was) {
    Object.defineProperty(proto, 'hass', { ...was, configurable: true, set(h) { was.set.call(this, given(this, h)); } });
    return;
  }
  // No accessor: the card reads a plain property when it needs it. A class
  // field puts that on the element itself, over this one, until it is
  // configured, which every card is before it is handed anything.
  const held = new WeakMap();
  Object.defineProperty(proto, 'hass', { configurable: true, get() { return held.get(this); }, set(h) { held.set(this, given(this, h)); } });
  const configure = proto.setConfig;
  if (typeof configure !== 'function') return;
  proto.setConfig = function setConfig(...a) {
    const mine = Object.getOwnPropertyDescriptor(this, 'hass');
    if (mine && 'value' in mine && mine.configurable) { delete this.hass; if (mine.value !== undefined) this.hass = mine.value; }
    return configure.apply(this, a);
  };
}

// Whether the code running now came from the house's card folder.
function fromHouseCard() {
  const limit = Error.stackTraceLimit;
  try {
    if (typeof limit === 'number') Error.stackTraceLimit = 50;
    return String(new Error().stack || '').includes(CARDS_BASE);
  } finally { if (typeof limit === 'number') Error.stackTraceLimit = limit; }
}

// See every element the house's card files define, however and whenever the
// file was loaded. The define itself is the page's, untouched.
export function watchHouseCards(registry = globalThis.customElements) {
  if (!registry || registry.__morphHouse) return;
  registry.__morphHouse = true;
  const define = registry.define;
  registry.define = function defineSeen(name, Cls, ...rest) {
    const house = !registry.get(name) && fromHouseCard();
    const out = define.call(this, name, Cls, ...rest);
    try { if (house) handHass(Cls); } catch (e) { console.warn('brAIn: a house card keeps the page’s own hass', name, e); } // eslint-disable-line no-console
    return out;
  };
}
