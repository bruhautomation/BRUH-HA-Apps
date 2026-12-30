"""The page brAIn draws the BRUH cards and Morph in, so they can be photographed.

Lovelace cards and Morph's dashboard live inside Home Assistant's frontend,
and a browser on this box cannot sign into that: it has no person's login,
and minting one is what `esphome.py` says a current Supervisor refuses an
add-on. What the cards actually need is small — the object Home Assistant
hands every card, `hass`, with the house's states in it, a way to ask the
WebSocket a question, and an `<ha-card>` to sit in — so this page builds
that object out of the house's real data and nothing else.

**It only reads.** `callService` and `callApi` refuse, and so does every
WebSocket question that is not a read: each goes to `/devloop/harness/ws`,
which asks Core only what `screen_targets.READ_COMMANDS` names, so a card
that would write on load (Morph logs what is used) meets the same answer
a press would. The one thing let through both ways a card may ask for it is
a weather forecast (`callService` with its response, and the subscription,
answered once), because a card told nothing draws a missing forecast.
`hass` carries the entity, device and area registries without the names
people typed into them (`registries`), and a card that asks for a registry
itself is answered with no more (`screen_targets.passed_on`). A custom card
Morph hosts (`loadCardHelpers`) is drawn by
its own code — a house's card from /config/morph/cards, served by name under
`/devloop/harness/morph_cards/` and `/morph_cards/` (the path a card's own
absolute import names) — and a card that throws on its config or on `hass`
is a labelled box saying why. A built-in Lovelace card (a tile, an entities
card) is Home Assistant's own code and is drawn as a labelled box naming
what it shows (each entity with its state) rather than a guess at what Home
Assistant would draw; a grid or a stack lays out its cards, each drawn as it
would be alone.

An icon is Home Assistant's own (`<ha-icon icon="mdi:…">`), drawn from the
files it serves (`icons.py`), so a room's title and a house's card show the
icon the live page shows.

A BRUH card that does not come up is a box with one sentence saying why,
and that sentence is the capture's error too (`window.__harnessFailed`). An
app whose content no picture may hold draws its cards on made-up states
(`_examples`).

The page is served on loopback only and is pure text here: `page(name)`.
"""
from __future__ import annotations

import datetime
import json

BASE = "/devloop/harness"

# Home Assistant's default theme, the variables cards read, in both
# schemes. Not exact: what is measured here is the card's own layout, and
# a card that reads a variable this does not set falls back the way it
# would on a theme that does not set it either.
_THEME = """
:root{--primary-color:#03a9f4;--accent-color:#ff9800;--primary-background-color:#fafafa;
--secondary-background-color:#e5e5e5;--card-background-color:#fff;--ha-card-background:#fff;
--primary-text-color:#212121;--secondary-text-color:#727272;--disabled-text-color:#bdbdbd;
--divider-color:rgba(0,0,0,.12);--error-color:#db4437;--warning-color:#ffa600;
--success-color:#43a047;--info-color:#039be5;--state-icon-color:#44739e;
--ha-card-border-radius:12px;--rgb-primary-text-color:33,33,33;--mdc-theme-primary:#03a9f4}
@media (prefers-color-scheme: dark){:root{--primary-background-color:#111111;
--secondary-background-color:#282828;--card-background-color:#1c1c1c;--ha-card-background:#1c1c1c;
--primary-text-color:#e1e1e1;--secondary-text-color:#9b9b9b;--disabled-text-color:#6f6f6f;
--divider-color:rgba(225,225,225,.12);--state-icon-color:#8fb6d8;--rgb-primary-text-color:225,225,225}}
html,body{margin:0;background:var(--primary-background-color);color:var(--primary-text-color);
font-family:Roboto,system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{box-sizing:border-box;padding:16px;display:grid;grid-template-columns:minmax(0,1fr);gap:16px;max-width:560px;margin:0 auto}
.wrap.full{max-width:none;padding:0;display:block;min-height:100vh}
.missing{padding:16px;border:1px dashed var(--divider-color);border-radius:12px}
"""

# (element, the file it is defined in) per harness page. Morph's is its
# panel module; the rest are the cards' files under /js/.
PAGES: dict[str, list[tuple[str, str]]] = {
    "print-card": [("bruh-print-card", "bruh-print-card.js")],
    "bambu-card": [("bruh-bambu-card", "bruh-bambu-card.js")],
    "bruh-garden-cards": [("bruh-garden-spray-card", "bruh-garden-cards.js"),
                       ("bruh-garden-harvest-card", "bruh-garden-cards.js"),
                       ("bruh-garden-inventory-card", "bruh-garden-cards.js")],
    "boxes-cards": [("boxes-active-card", "boxes-cards.js"),
                    ("boxes-list-card", "boxes-cards.js")],
    "morph": [("morph-panel", "morph-panel.js")],
    # brAIn's page as the sidebar shows it: framed by the shell (shell.js),
    # its header the one header (`shell_page`).
    "shell": [("brain-shell", "shell.js")],
}


def _examples(name: str) -> list[dict] | None:
    """The states a page is drawn on instead of the house's, or None. Boxes
    holds the household's own plans and what they cost."""
    if name != "boxes-cards":
        return None

    def box(n: int, text: str, label: str, color: str, **more) -> dict:
        return {"id": f"example-{n}", "text": text, "label": label, "color": color,
                "date": None, "progress": 0, "hours": None, "cost": None,
                "overdue": False, **more}

    active = [box(1, "Paint the fence", "Garden", "green", progress=40, steps=[2, 5], hours=6),
              box(2, "Sort the photos", "Home", "blue", progress=75)]
    late = [box(3, "Oil the gate", "Garden", "green", date="2025-03-14", overdue=True)]
    today = [box(4, "Order a new filter", "Home", "blue",
                 date=datetime.date.today().isoformat())]
    later = [box(5, "Build a shelf for the hallway with room for boots and bags",
                 "Workshop", "amber", hours=3)]
    # Longer than a card shows, so its picture has the "6 of 14 open" heading.
    later += [box(n, f"Example job {n}", "Home", "blue", hours=2, cost=15) for n in range(6, 17)]
    return [{"entity_id": f"sensor.boxes_{kind}", "state": str(len(items)),
             "attributes": {"boxes": kind, "items": items}}
            for kind, items in (("active", active), ("overdue", late), ("due_today", today),
                                ("open", [*late, *today, *later]))]


# The shell, the way Home Assistant holds it: a scroller the height of the
# screen, a strip above the panel when the app keeps the status bar's band
# for itself (`?strip=` px, 0 in the app's full screen), and the panel.
# Its `hass` answers only what the shell asks to open brAIn's page — this
# page's own origin is brAIn's, so the frame is `/?shell=1` beside it —
# and the dashboard is off, because Morph draws from Home Assistant's
# live data, which this page does not have. Nothing here writes.
_SHELL_SCRIPT = r"""
const q = new URLSearchParams(location.search);
const strip = Math.max(0, Math.min(80, parseInt(q.get('strip') || '0', 10) || 0));
document.getElementById('strip').style.height = strip + 'px';
const refuse = () => Promise.reject(new Error("brAIn's preview is read-only"));
const dark = !!(window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
await import(__BASE__ + '/morph/shell.js');
const el = document.querySelector('brain-shell');
el.narrow = innerWidth < 870;
el.hass = {
  callWS: async (m) => {
    if (m && m.type === 'brain/shell') return { admin: true, ingress_url: new URL('../../', location.href).pathname, features: { morph: false }, slug: '' };
    if (m && m.type === 'supervisor/api') return { session: 'preview' };
    return refuse();
  },
  callApi: refuse, callService: refuse,
  locale: { time_format: 'language' }, themes: { darkMode: dark },
};
window.__harnessIdle = async () => 0;
"""


def shell_page() -> str:
    """brAIn's page framed by the shell, for a picture of the phone's
    sidebar view (`screens.shell_screen`)."""
    return ("<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
            "<title>brAIn preview</title><style>html,body{margin:0;height:100%;background:#000}"
            "#haouter{height:100vh;height:100dvh;overflow:auto}#strip{background:#000}</style></head>"
            "<body><div id=\"haouter\"><div id=\"strip\"></div><brain-shell></brain-shell></div>"
            f"<script type=\"module\">{_SHELL_SCRIPT.replace('__BASE__', json.dumps(BASE))}</script>"
            "</body></html>")

_SCRIPT = r"""
const H = __BASE__, CARDS = __CARDS__, MORPH = __MORPH__, EXAMPLES = __EXAMPLES__;
const root = document.getElementById('root');
// Every question a card asks is counted while it is out, so the capture can
// wait for the answers a chart draws from (`__harnessIdle`).
let asking = 0, answeredAt = Date.now();
async function ws(msg) {
  asking += 1;
  try {
    const r = await fetch(H + '/ws?msg=' + encodeURIComponent(JSON.stringify(msg)));
    let b = {};
    try { b = await r.json(); } catch (e) { /* the status says it */ }
    if (!r.ok || b.error) throw new Error(b.error || ('HTTP ' + r.status));
    return b.result;
  } finally {
    asking -= 1;
    answeredAt = Date.now();
  }
}
// Resolves once no question is out and none has been answered for a moment
// (an answer redraws a card, which may ask the next), or after `maxMs`.
// Answers how many were still out.
window.__harnessIdle = async (maxMs) => {
  const until = Date.now() + maxMs;
  await new Promise((r) => setTimeout(r, 250));
  while (Date.now() < until) {
    if (asking === 0 && Date.now() - answeredAt >= 400) break;
    await new Promise((r) => setTimeout(r, 100));
  }
  return asking;
};
const refuse = () => Promise.reject(new Error("brAIn's preview is read-only"));
// The forecast is the one service that only reads and answers with what it read.
const forecasts = (service_data, target) => ws({ type: 'call_service', domain: 'weather', service: 'get_forecasts',
  service_data: service_data || {}, ...(target ? { target } : {}), return_response: true });
const callService = (domain, service, data, target, _notify, returnResponse) => (
  domain === 'weather' && service === 'get_forecasts' && returnResponse ? forecasts(data, target) : refuse());
// A picture does not live long enough for a second forecast, so a subscription
// to one is its first answer. Any other subscription stays silent.
async function subscribeMessage(callback, msg) {
  if (!msg || msg.type !== 'weather/subscribe_forecast') return () => {};
  const type = msg.forecast_type; const eid = msg.entity_id;
  const r = await forecasts({ type }, { entity_id: eid });
  let live = true;
  setTimeout(() => { if (live) callback({ type, forecast: ((r && r.response && r.response[eid]) || {}).forecast || null }); });
  return () => { live = false; };
}
// Home Assistant's registries in the shape its frontend hands a card, so one
// can find another entity of its device. The names people typed into them stay
// out, null as Home Assistant has them where nobody typed one: a picture is
// cleaned of the names the states carry, and these are others. A room keeps its
// name while an entity stands in it, which is a name the cleaning knows. The
// answers hold no more than this either, for a card that asks for them itself
// (`screen_targets.passed_on`).
async function registries() {
  const ask = (type) => ws({ type }).catch(() => null);
  const [reg, devs, rooms] = await Promise.all(['config/entity_registry/list_for_display', 'config/device_registry/list', 'config/area_registry/list'].map(ask));
  const entities = {}, devices = {}, areas = {}, used = new Set();
  for (const d of devs || []) devices[d.id] = { id: d.id, area_id: d.area_id, via_device_id: d.via_device_id, entry_type: d.entry_type, manufacturer: d.manufacturer,
    model: d.model, labels: d.labels || [], disabled_by: d.disabled_by, name: null, name_by_user: null, identifiers: [], connections: [], config_entries: [] };
  for (const e of (reg && reg.entities) || []) {
    entities[e.ei] = { entity_id: e.ei, device_id: e.di, area_id: e.ai, labels: e.lb || [], platform: e.pl, translation_key: e.tk, icon: e.ic, hidden: e.hb,
      entity_category: e.ec == null ? undefined : reg.entity_categories[e.ec], display_precision: e.dp };
    used.add(e.ai || (devices[e.di] || {}).area_id);
  }
  for (const a of rooms || []) if (used.has(a.area_id)) areas[a.area_id] = { area_id: a.area_id, name: a.name, floor_id: null, icon: a.icon, labels: [], aliases: [], picture: null };
  return { entities, devices, areas };
}
// A card registers itself once Home Assistant's root element is defined: the
// frontend swaps its element registry while it starts. Nothing is swapped
// here, so the element is there before any card asks.
if (!customElements.get('home-assistant')) customElements.define('home-assistant', class extends HTMLElement {});
if (!customElements.get('ha-card')) customElements.define('ha-card', class extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' }).innerHTML = '<style>:host{display:block;'
      + 'background:var(--ha-card-background,var(--card-background-color));'
      + 'border-radius:var(--ha-card-border-radius,12px);border:1px solid var(--divider-color);'
      + 'color:var(--primary-text-color)}.h{padding:16px 16px 0;font-size:20px}.h:empty{display:none}'
      + '</style><div class="h"></div><slot></slot>';
  }
  static get observedAttributes() { return ['header']; }
  attributeChangedCallback(_n, _o, v) { this.header = v; }
  set header(v) { this.shadowRoot.querySelector('.h').textContent = v || ''; }
});
// Home Assistant's icon elements, drawn from its own icon files (`icons.py`):
// the names asked for in one moment are one question, counted like any other
// so a picture waits for it. An icon Home Assistant does not have stays a gap
// of its size, as it is there; one it did not send is said.
const icons = new Map();
let iconsWanted = null;
function iconPath(name) {
  if (!icons.has(name)) {
    if (!iconsWanted) {
      const batch = iconsWanted = { names: [] };
      asking += 1;
      batch.answer = new Promise((r) => setTimeout(r, 30)).then(() => {
        iconsWanted = null;
        return fetch(H + '/icons?names=' + encodeURIComponent(batch.names.join(',')));
      }).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).catch(() => {
        const why = 'Icons are blank in this picture: Home Assistant did not send them.';
        window.__harnessFailed = window.__harnessFailed || [];
        if (!window.__harnessFailed.includes(why)) window.__harnessFailed.push(why);
        return {};
      }).finally(() => { asking -= 1; answeredAt = Date.now(); });
    }
    iconsWanted.names.push(name);
    icons.set(name, iconsWanted.answer.then((b) => (b.paths || {})[name] || ''));
  }
  return icons.get(name);
}
class Icon extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' }).innerHTML = '<style>:host{display:inline-flex;align-items:center;justify-content:center;'
      + 'position:relative;vertical-align:middle;fill:var(--icon-primary-color,currentcolor);'
      + 'width:var(--mdc-icon-size,24px);height:var(--mdc-icon-size,24px)}svg{width:100%;height:100%;display:block;pointer-events:none}'
      + '</style><svg viewBox="0 0 24 24" preserveAspectRatio="xMidYMid meet" aria-hidden="true"><path></path></svg>';
  }
  draw(d) { this.shadowRoot.querySelector('path').setAttribute('d', d || ''); }
  async named(icon) {
    this.asked = icon;
    const [set, name] = String(icon || '').split(':');
    const d = name && (set === 'mdi' || set === 'hass') ? await iconPath(name) : '';
    if (this.asked === icon) this.draw(d);
  }
}
const define = (tag, El) => { if (!customElements.get(tag)) customElements.define(tag, El); };
define('ha-svg-icon', class extends Icon {
  static get observedAttributes() { return ['path']; }
  attributeChangedCallback(_n, _o, v) { this.path = v; }
  get path() { return this._path; }
  set path(v) { this._path = v; this.draw(v); }
});
define('ha-icon', class extends Icon {
  static get observedAttributes() { return ['icon']; }
  attributeChangedCallback(_n, _o, v) { this.icon = v; }
  get icon() { return this._icon; }
  set icon(v) { this._icon = v; this.named(v); }
});
define('ha-state-icon', class extends Icon {
  static get observedAttributes() { return ['icon']; }
  attributeChangedCallback(_n, _o, v) { this.icon = v; }
  show() { const s = this._state; this.named(this._icon || (s && s.attributes && s.attributes.icon) || ''); }
  set icon(v) { this._icon = v; this.show(); }
  set stateObj(v) { this._state = v; this.show(); }
});
const box = (text) => {
  const el = document.createElement('div');
  el.className = 'missing';
  el.textContent = text;
  return el;
};
// A custom card is drawn by its own code (Morph's cards in /config/morph/
// cards are served from this page's morph_cards route), inside a wrapper
// that turns a card that throws — on its config or on being handed hass —
// into a labelled box. A built-in Lovelace card is Home Assistant's to draw.
function customCard(cfg) {
  const type = String((cfg && cfg.type) || '');
  const tag = type.slice(7);
  const wrap = document.createElement('div');
  wrap.style.display = 'contents';
  const fail = (why) => {
    wrap.textContent = '';
    wrap.appendChild(box(type + ' could not be drawn: ' + why));
  };
  let card = null;
  try {
    if (!customElements.get(tag)) throw new Error('its code did not define ' + tag);
    card = document.createElement(tag);
    if (card.setConfig) card.setConfig(cfg);
    wrap.appendChild(card);
  } catch (e) {
    card = null;
    fail((e && e.message) || String(e));
  }
  let current = null;
  Object.defineProperty(wrap, 'hass', {
    get: () => current,
    set: (v) => {
      current = v;
      if (!card) return;
      try { card.hass = v; } catch (e) { card = null; fail((e && e.message) || String(e)); }
    },
  });
  wrap.getCardSize = () => (card && card.getCardSize ? card.getCardSize() : 1);
  return wrap;
}
// A built-in card is Home Assistant's own code and is not drawn here, but
// it is not a blank either: its box names what it shows — each entity with
// its state, as the house has it — so a picture of a card that hosts one
// says what is in it. A grid or a stack is only a container: its cards are
// laid out and each drawn as it would be on its own (a Morph card in a grid
// by its own code). Read-only like the rest: the box has no controls.
const CONTAINERS = { grid: 1, 'vertical-stack': 1, 'horizontal-stack': 1 };
function entityIds(cfg) {
  const out = [];
  const add = (e) => { const id = typeof e === 'string' ? e : e && typeof e.entity === 'string' ? e.entity : ''; if (id && !out.includes(id)) out.push(id); };
  if (cfg) { add(cfg.entity); (Array.isArray(cfg.entities) ? cfg.entities : []).forEach(add); }
  return out;
}
function builtinBox(cfg, type) {
  const el = box('');
  const ids = entityIds(cfg);
  const paint = (h) => {
    el.textContent = '';
    const head = document.createElement('div');
    // One short label, then a short line per entity: a long sentence above
    // each tile made a card's items read as prose (1567).
    head.textContent = (type || 'card') + ' · Home Assistant\u2019s own card';
    head.style.cssText = 'font-size:12px;opacity:.7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
    el.appendChild(head);
    ids.slice(0, 12).forEach((id) => {
      const st = h && h.states ? h.states[id] : null;
      const row = document.createElement('div');
      row.textContent = ((st && st.attributes && st.attributes.friendly_name) || id) + ' · ' + (st ? st.state : 'missing');
      row.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
      el.appendChild(row);
    });
    if (ids.length > 12) { const more = document.createElement('div'); more.textContent = 'and ' + (ids.length - 12) + ' more'; el.appendChild(more); }
  };
  paint(null);
  let current = null;
  Object.defineProperty(el, 'hass', { get: () => current, set: (v) => { current = v; paint(v); } });
  return el;
}
async function container(cfg, type, make) {
  const el = document.createElement('div');
  const cols = type === 'grid' ? Math.max(1, Math.min(6, parseInt(cfg.columns, 10) || 2)) : 0;
  el.style.cssText = type === 'horizontal-stack' ? 'display:flex;gap:8px' : cols ? `display:grid;gap:8px;grid-template-columns:repeat(${cols},minmax(0,1fr))` : 'display:grid;gap:8px';
  const kids = [];
  for (const c of (Array.isArray(cfg.cards) ? cfg.cards : []).slice(0, 24)) {
    const k = await make(c);
    if (type === 'horizontal-stack') k.style.flex = '1 1 0';
    kids.push(k); el.appendChild(k);
  }
  let current = null;
  Object.defineProperty(el, 'hass', { get: () => current, set: (v) => { current = v; kids.forEach((k) => { try { k.hass = v; } catch (e) { /* drawn as it is */ } }); } });
  return el;
}
window.loadCardHelpers = async () => ({ async createCardElement(cfg) {
  const type = String((cfg && cfg.type) || '');
  if (!type.startsWith('custom:')) {
    if (CONTAINERS[type]) return container(cfg, type, (c) => this.createCardElement(c));
    return builtinBox(cfg, type);
  }
  const tag = type.slice(7);
  if (!customElements.get(tag)) {
    await Promise.race([customElements.whenDefined(tag), new Promise((r) => setTimeout(r, 1500))]);
  }
  return customCard(cfg);
} });
// Morph is drawn once every card it hosts has something in its slot (its
// own code, or a box saying why not), or after a bound.
async function morphSettled(el) {
  const until = Date.now() + 7000;
  await new Promise((r) => setTimeout(r, 1500));
  // The preview has no one at home and nothing on, so the salience list
  // folds most rooms to a line, which draws none of their cards; a picture
  // of the dashboard left those out (the companion's own overview card
  // among them). Every room is unfolded, as a press on its name does, so
  // the picture holds every card the dashboard has.
  try { if (el.eachSection && el.unfoldRoom) el.eachSection((sec) => el.unfoldRoom(sec.id, false)); } catch (e) { /* drawn as it is */ }
  await new Promise((r) => setTimeout(r, 800));
  while (Date.now() < until) {
    const root = el.shadowRoot;
    const slots = root ? [...root.querySelectorAll('[data-ll]')] : [];
    if (root && slots.every((s) => s.firstElementChild)) break;
    await new Promise((r) => setTimeout(r, 200));
  }
  await new Promise((r) => setTimeout(r, 400));
}
// One card or room asked for by id (the capture's focus): the id the page
// keys it with, as dashboard.yaml gave it or with Morph's c_/s_ in front.
// A room the salience list folded to a line draws none of its tiles, so
// the room is unfolded first, the way a press on its name unfolds it.
async function reveal(el, id) {
  const R = el.shadowRoot;
  const ids = [id, 'c_' + id, 's_' + id];
  const drawn = (x) => R && (R.querySelector(`[data-tile="${CSS.escape(x)}"]`) || R.querySelector(`[data-card="${CSS.escape(x)}"]`));
  const hit = ids.find(drawn);
  if (hit) return hit;
  for (const x of ids) {
    const card = el.findCard && el.findCard(x);
    const sec = card ? card.sec : (el.sectionById && el.sectionById(x));
    if (!sec) continue;
    if (el.unfoldRoom) el.unfoldRoom(sec.id, false);
    const until = Date.now() + 4000;
    while (Date.now() < until) {
      await new Promise((r) => setTimeout(r, 150));
      const room = R.querySelector(`[data-sec="${CSS.escape(sec.id)}"]`);
      if ((card ? drawn(x) : room) && !(room && room.classList.contains('folded'))) break;
    }
    await new Promise((r) => setTimeout(r, 600));    // the springs settle
    return x;
  }
  return id;
}
// What a phone cuts off or makes too small on each card asked for, by
// Morph's own measure. What this page lacks is not a fault of the card: a box
// standing in for a card it cannot draw is not measured (a card with nothing
// else on it is left out of the answer), and a picture only Home Assistant
// serves is no broken one.
function measured(el, ids, cardFaults) {
  const out = {};
  const deep = (n, sel) => [...n.querySelectorAll('*')].concat(n.shadowRoot ? [...n.shadowRoot.querySelectorAll('*')] : [])
    .flatMap((x) => [...(x.matches(sel) ? [x] : []), ...(x.shadowRoot ? deep(x.shadowRoot, sel) : [])]);
  for (const id of ids) {
    const tile = el.shadowRoot.querySelector(`[data-tile="${CSS.escape(id)}"]`) || el.shadowRoot.querySelector(`[data-card="${CSS.escape(id)}"]`);
    if (!tile || !cardFaults) continue;
    const boxes = deep(tile, '.missing');
    const was = boxes.map((n) => [n, n.style.cssText]);
    boxes.forEach((b) => { b.style.visibility = 'hidden'; });
    const faults = cardFaults(tile).filter((f) => f.k !== 'broken');
    was.forEach(([n, css]) => { n.style.cssText = css; });
    if (faults.length || !boxes.length) out[id] = faults;
  }
  return out;
}
window.__harnessReady = (async () => {
  const [list, config, reg] = await Promise.all([EXAMPLES || ws({ type: 'get_states' }), ws({ type: 'get_config' }).catch(() => ({})),
    EXAMPLES ? { entities: {}, devices: {}, areas: {} } : registries()]);
  const states = {};
  for (const s of list || []) states[s.entity_id] = s;
  const dark = matchMedia('(prefers-color-scheme: dark)').matches;
  const hass = {
    states, config, themes: { darkMode: dark, themes: {} }, selectedTheme: null,
    user: { id: 'brain-preview', name: 'Preview', is_admin: true, is_owner: false },
    language: 'en', locale: { language: 'en', number_format: 'language', time_format: 'language' },
    ...reg, panels: {},
    callService, callApi: refuse, callWS: ws, hassUrl: (p) => p || '',
    localize: (k) => k, formatEntityState: (s) => (s && s.state) || '',
    connection: { subscribeMessage, subscribeEvents: async () => () => {},
                  sendMessagePromise: ws },
  };
  if (MORPH) {
    root.className = 'wrap full';
    await import(H + '/morph/morph-panel.js');
    const el = document.createElement('morph-panel');
    // No version: Morph offers a Reload when the page's version and the
    // integration's differ, and this page has none of its own to compare.
    el.panel = { config: { version: '', cards_url: H + '/morph_cards' } };
    el.narrow = innerWidth < 870;
    // The Home tab as an administrator sees it: under brAIn's top bar,
    // which carries the brand, the sidebar button and the settings.
    el.shell = true;
    el.hass = hass;
    root.appendChild(el);
    window.__harnessReveal = (id) => reveal(el, id);
    const { cardFaults } = await import(H + '/morph/util.js');
    window.__harnessFaults = (ids) => measured(el, ids, cardFaults);
    await morphSettled(el);
    return;
  }
  const failed = window.__harnessFailed = window.__harnessFailed || [];
  const missing = (tag, why) => {
    failed.push(tag + ' could not be drawn: ' + why + '.');
    return box(failed[failed.length - 1]);
  };
  // One wait for the whole page: past it, what is not defined will not be.
  const until = Date.now() + 12000;
  const drawn = [];
  for (const [tag, file] of CARDS) {
    let el;
    try {
      if (!customElements.get(tag)) {
        try { await import(H + '/js/' + file); } catch (e) { throw new Error('its file did not load'); }
        await Promise.race([customElements.whenDefined(tag), new Promise((r) => setTimeout(r, Math.max(0, until - Date.now())))]);
      }
      const Ctor = customElements.get(tag);
      if (!Ctor) throw new Error('its file does not define it');
      el = document.createElement(tag);
      const cfg = Ctor.getStubConfig ? (Ctor.getStubConfig(hass) || {}) : {};
      if (el.setConfig) el.setConfig({ type: 'custom:' + tag, ...cfg });
      el.hass = hass;
      drawn.push([tag, el]);
    } catch (e) {
      el = missing(tag, String((e && e.message) || e).replace(/\.+$/, ''));
    }
    root.appendChild(el);
  }
  await new Promise((r) => setTimeout(r, 800));
  for (const [tag, el] of drawn) if (el.getBoundingClientRect().height < 8) el.replaceWith(missing(tag, 'it drew nothing'));
})();
"""


def page(name: str) -> str | None:
    """The harness page for ``name``, or None for a name it has none for."""
    entries = PAGES.get(str(name or ""))
    if entries is None:
        return None
    if entries == PAGES["shell"]:
        return shell_page()
    # Nothing off the URL is written into the page: only which catalog
    # entry it named, read back from the catalog.
    morph = entries == PAGES["morph"]
    script = (_SCRIPT.replace("__BASE__", json.dumps(BASE))
              .replace("__CARDS__", json.dumps([] if morph else entries))
              .replace("__MORPH__", "true" if morph else "false")
              .replace("__EXAMPLES__", json.dumps(_examples(name))))
    return ("<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>brAIn preview</title><style>{_THEME}</style></head>"
            "<body><div class=\"wrap\" id=\"root\"></div>"
            f"<script type=\"module\">{script}</script></body></html>")


__all__ = ["BASE", "PAGES", "page", "shell_page"]
