// Card types: a card brAIn builds once, used on any dashboard
// (docs/design/morph-on-lovelace.md §2.3; the files are cardtypes.py's).
//
// Each type in /config/morph/types is the custom card
// `custom:morph-type-<slug>`, listed in HA's card picker as "Morph · <name>"
// with HA's own visual editor for its variables. A copy holds only its
// variables; what it draws is the type as it is NOW, so when brAIn changes
// the type every copy on every open dashboard redraws at once (the
// integration says `types` moved on morph/subscribe).
//
//   template  a Lovelace card config with [[variable]] placeholders, drawn by
//             HA's own card helpers: built-in and HACS cards alike
//   element   types/<slug>.js, whose default export is the card's class
//
// This house's own card code (/config/morph/cards/*.js) is loaded here too,
// so a card Morph's panel could draw draws on a Home Assistant dashboard, and
// Home Assistant's card picker lists it. Not on brAIn's own page: there the
// panel fetches the files its dashboard uses.

import { floorFields } from './floor.js';
import { handHass, watchHouseCards } from './house-cards.js';
import { followMorph, setStarted, importKept, importWithRetry, fetchFailed, FETCH_AGAIN_MS } from './util.js';

export const PREFIX = 'morph-type-';
const REG = new Map(); // slug -> type row
const LIVE = new Map(); // slug -> Set of live copies
const ELEMENTS = new Map(); // module url -> inner tag
let LOADED = false;
let SEQ = 0;

// "[[name]]" alone is the value itself (a list stays a list); inside a longer
// string it is the value as text. A variable nobody set leaves its key out.
const WHOLE = /^\[\[\s*([a-z_][a-z0-9_]*)\s*\]\]$/;
const PART = /\[\[\s*([a-z_][a-z0-9_]*)\s*\]\]/g;
export function expand(node, vars) {
  if (typeof node === 'string') {
    const m = node.match(WHOLE);
    if (m) return vars[m[1]];
    return node.replace(PART, (_, k) => (vars[k] == null ? '' : typeof vars[k] === 'object' ? JSON.stringify(vars[k]) : String(vars[k])));
  }
  if (Array.isArray(node)) return node.map((x) => expand(x, vars)).filter((x) => x !== undefined);
  if (node && typeof node === 'object') {
    const out = {};
    Object.keys(node).forEach((k) => { const v = expand(node[k], vars); if (v !== undefined) out[k] = v; });
    return out;
  }
  return node;
}

// A copy's variables over the type's defaults.
export function varsOf(def, config) {
  const vars = {};
  (def.variables || []).forEach((v) => { if (v.default !== undefined) vars[v.name] = v.default; });
  Object.keys(config || {}).forEach((k) => { if (k !== 'type') vars[k] = config[k]; });
  return vars;
}

export function missing(def, config) {
  const vars = varsOf(def, config);
  return (def.variables || []).filter((v) => v.required && (vars[v.name] == null || vars[v.name] === '')).map((v) => v.label || v.name);
}

export function formOf(def) {
  const labels = {}; const helpers = {};
  (def.variables || []).forEach((v) => { labels[v.name] = v.label || v.name; if (v.helper) helpers[v.name] = v.helper; });
  return {
    schema: (def.variables || []).map((v) => ({ name: v.name, required: !!v.required, selector: v.selector || { text: {} } })),
    computeLabel: (s) => labels[s.name] || s.name,
    computeHelper: (s) => helpers[s.name],
  };
}

export function stubOf(def, hass) {
  const cfg = { type: 'custom:' + PREFIX + def.slug };
  const ids = Object.keys((hass && hass.states) || {}).sort();
  (def.variables || []).forEach((v) => {
    if (v.default !== undefined) { cfg[v.name] = v.default; return; }
    const ent = v.selector && v.selector.entity;
    if (!ent || !v.required) return;
    const filt = [].concat(ent.filter || []).concat(ent.domain ? [{ domain: ent.domain }] : []);
    const doms = filt.flatMap((f) => [].concat(f.domain || []));
    const pick = ids.filter((e) => !doms.length || doms.includes(e.split('.')[0]));
    cfg[v.name] = ent.multiple ? pick.slice(0, 3) : pick[0] || '';
  });
  return cfg;
}

const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function helpers() {
  for (let i = 0; i < 100 && typeof window.loadCardHelpers !== 'function'; i++) await new Promise((r) => setTimeout(r, 100));
  return typeof window.loadCardHelpers === 'function' ? window.loadCardHelpers() : null;
}

async function elementTag(def) {
  if (ELEMENTS.has(def.module)) return ELEMENTS.get(def.module);
  const mod = await importWithRetry(def.module, { load: (u) => import(u) });
  const Cls = mod && mod.default;
  if (typeof Cls !== 'function') throw new Error(`types/${def.slug}.js has no default export (the card's class).`);
  // A new version of the code is a new tag: a page defines a name once.
  const tag = `${PREFIX}${def.slug}-v${(SEQ += 1)}`;
  const Own = class extends Cls {};
  customElements.define(tag, Own);
  handHass(Own); // the house's code, as a card file is
  ELEMENTS.set(def.module, tag);
  return tag;
}

export class MorphTypeCard extends HTMLElement {
  static get slug() { return ''; }

  constructor() {
    super();
    this._n = 0;
  }

  get slug() { return this.constructor.slug; }

  setConfig(config) {
    if (!config || typeof config !== 'object') throw new Error('Invalid configuration');
    this._config = { ...config };
    this.build();
  }

  set hass(h) {
    this._hass = h;
    if (this._inner) this._inner.hass = h;
  }

  get hass() { return this._hass; }

  connectedCallback() {
    // A card brAIn built is held to the width it is given: a diagram's label,
    // a long sum or a wide row cannot run out over its neighbours, and a
    // word breaks only when it is longer than the card.
    Object.assign(this.style, { display: 'block', minWidth: '0', maxWidth: '100%', overflow: 'hidden', overflowWrap: 'break-word' });
    if (!LIVE.has(this.slug)) LIVE.set(this.slug, new Set());
    LIVE.get(this.slug).add(this);
    if (!this._inner && !this._note) this.build();
  }

  disconnectedCallback() {
    const s = LIVE.get(this.slug); if (s) s.delete(this);
  }

  getCardSize() {
    try { return (this._inner && this._inner.getCardSize && this._inner.getCardSize()) || 2; } catch (e) { return 2; }
  }

  getGridOptions() {
    try { if (this._inner && this._inner.getGridOptions) return this._inner.getGridOptions(); } catch (e) { /* the type's own */ }
    const def = REG.get(this.slug);
    return (def && def.grid) || { columns: 12, rows: 'auto' };
  }

  static getConfigForm() { const def = REG.get(this.slug); return def ? formOf(def) : { schema: [] }; }

  static getStubConfig(hass) { const def = REG.get(this.slug); return def ? stubOf(def, hass) : { type: 'custom:' + PREFIX + this.slug }; }

  note(text) {
    this._inner = null;
    this._note = text;
    this.innerHTML = `<ha-card><div style="padding:14px 16px;color:var(--secondary-text-color)">${esc(text)}</div></ha-card>`;
  }

  // Draw the type as it is now. Called again whenever the type changes.
  async build() {
    if (!this._config) return;
    const n = (this._n += 1);
    const def = REG.get(this.slug);
    if (!def) { this.note(LOADED ? `brAIn has no card type “${this.slug}” any more.` : 'Loading…'); return; }
    if (def.error) { this.note(`The card type “${def.name || this.slug}” does not read: ${def.error}`); return; }
    const want = missing(def, this._config);
    if (want.length) { this.note(`Choose ${want.join(', ')}.`); return; }
    let el;
    try {
      const vars = varsOf(def, this._config);
      if (def.kind === 'element') {
        el = document.createElement(await elementTag(def));
        if (el.setConfig) el.setConfig({ ...vars, type: this._config.type });
      } else {
        const h = await helpers();
        const cfg = expand(def.card, vars);
        const ctag = String((cfg && cfg.type) || '');
        const undefinedAtMake = ctag.startsWith('custom:') && !customElements.get(ctag.slice(7));
        el = h ? h.createCardElement(cfg) : null;
        if (!el) throw new Error('Home Assistant’s card helpers did not load.');
        // Only a card made before its code was defined (a stand-in, or one of
        // Home Assistant's own still loading) has anything to rebuild;
        // anything else would redraw this card on every mount.
        const madeEarly = undefinedAtMake || !customElements.get(el.localName);
        el.addEventListener('ll-rebuild', (e) => { e.stopPropagation(); if (madeEarly && this._inner === el) this.build(); });
      }
    } catch (e) {
      if (n !== this._n) return;
      this.note(`The card type “${def.name}” could not be drawn: ${(e && e.message) || e}`);
      // Code that could not be fetched is asked for again, as a card file is.
      const wait = fetchFailed(e) && FETCH_AGAIN_MS[this._fetches || 0];
      if (wait) setTimeout(() => { if (n === this._n && this.isConnected) { this._fetches = (this._fetches || 0) + 1; this.build(); } }, wait);
      return;
    }
    if (n !== this._n) return; // a newer build is on its way
    if (this._hass) el.hass = this._hass;
    this._fetches = 0;
    this._note = null;
    this._inner = el;
    this.replaceChildren(el);
    // The 16px field floor, in the card's own shadow roots.
    [0, 400, 1500].forEach((ms) => setTimeout(() => { if (this._inner === el) floorFields(el); }, ms));
    this.dispatchEvent(new Event('iron-resize', { bubbles: true, composed: true }));
  }
}

function define(def) {
  const tag = PREFIX + def.slug;
  if (!customElements.get(tag)) {
    customElements.define(tag, class extends MorphTypeCard { static get slug() { return def.slug; } });
  }
  window.customCards = window.customCards || [];
  const entry = window.customCards.find((c) => c && c.type === tag);
  const row = { type: tag, name: `Morph · ${def.name || def.slug}`, description: def.description || 'A card type brAIn built for this house.', preview: true };
  if (entry) Object.assign(entry, row); else window.customCards.push(row);
}

const LOADED_MODULES = new Set();
let MODULES = [];
const BRAIN_PAGE = 'brain'; // PANEL_URL in const.py

export function loadHouseCards(path = window.location.pathname) {
  if (String(path).split('/').filter(Boolean)[0] === BRAIN_PAGE) return;
  MODULES.forEach((url) => {
    if (LOADED_MODULES.has(url)) return;
    LOADED_MODULES.add(url);
    importKept(url, { load: (u) => import(u) }).catch((e) => console.warn('brAIn: a house card did not load', url, e)); // eslint-disable-line no-console
  });
}

// Take a new list of types: define the new ones, redraw every copy of a type
// that changed, and say on the copies of a type that went.
export function apply(list) {
  const seen = new Set();
  (list.types || []).forEach((def) => {
    if (!def || !def.slug) return;
    seen.add(def.slug);
    const before = REG.get(def.slug);
    REG.set(def.slug, def);
    define(def);
    if (!before || JSON.stringify(before) !== JSON.stringify(def)) (LIVE.get(def.slug) || new Set()).forEach((c) => c.build());
  });
  // A variant's bench type is not in /config/morph/types and never goes with it.
  [...REG.keys()].filter((k) => !seen.has(k) && !k.startsWith(BENCH_PREFIX)).forEach((k) => { REG.delete(k); (LIVE.get(k) || new Set()).forEach((c) => c.build()); });
  MODULES = list.modules || [];
  loadHouseCards();
  LOADED = true;
}

export function registry() { return REG; }

// A card type a variant carries (Morph's variants, service/versions.py),
// drawn on the bench from the variant itself before anything is written to
// /config/morph/types: a tag of its own per definition, never listed in
// Home Assistant's card picker. The type's name the variant will be
// promoted under is the variant's; this one is only the bench's.
const BENCH = new Map(); // definition -> {slug, def}
const BENCH_PREFIX = 'bench-';
export function benchType(code) {
  const sig = JSON.stringify(code || {});
  let hit = BENCH.get(sig);
  if (!hit) {
    let h = 0;
    for (let i = 0; i < sig.length; i++) h = (h * 31 + sig.charCodeAt(i)) | 0;
    const slug = `${BENCH_PREFIX}${(h >>> 0).toString(36)}-${BENCH.size + 1}`;
    const def = { slug, name: code.name || code.slug, description: code.description || '', kind: code.kind, variables: code.variables || [] };
    if (code.kind === 'element') def.module = URL.createObjectURL(new Blob([String(code.js || '')], { type: 'text/javascript' }));
    else def.card = code.card;
    hit = { slug, def };
    BENCH.set(sig, hit);
  }
  // Registered again whenever it is missing (a types list from before this
  // release's apply() could still drop it), and every copy drawn meanwhile
  // with "no card type" is drawn again.
  if (REG.get(hit.slug) !== hit.def) {
    REG.set(hit.slug, hit.def);
    (LIVE.get(hit.slug) || new Set()).forEach((c) => c.build());
  }
  const tag = PREFIX + hit.slug;
  if (!customElements.get(tag)) customElements.define(tag, class extends MorphTypeCard { static get slug() { return hit.slug; } });
  return hit.slug;
}

// The connection is the page's own: Home Assistant's root element holds hass.
async function connection() {
  for (let i = 0; i < 300; i++) {
    const root = document.querySelector('home-assistant');
    const conn = root && root.hass && root.hass.connection;
    if (conn) return conn;
    await new Promise((r) => setTimeout(r, 100));
  }
  return null;
}

export async function start() {
  const conn = await connection();
  if (!conn) return;
  const load = async () => {
    try { const list = await conn.sendMessagePromise({ type: 'morph/types' }); setStarted(list); apply(list); return true; } catch (e) { LOADED = true; return false; }
  };
  await followMorph(conn, load, (ev) => { if (ev && (ev.parts || []).includes('types')) load(); });
}

if (typeof window !== 'undefined' && window.customElements && !window.__morphTypes) {
  window.__morphTypes = true;
  watchHouseCards(); // before the first card file is loaded
  // Home Assistant goes from brAIn's page to a dashboard without a reload.
  ['location-changed', 'popstate'].forEach((ev) => window.addEventListener(ev, () => loadHouseCards()));
  start();
}
