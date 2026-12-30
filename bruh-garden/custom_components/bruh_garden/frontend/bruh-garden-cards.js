/* BRUH Garden — the garden's cards, for Lovelace and for Morph.
 *
 * Six elements from one file:
 *   custom:bruh-garden-harvest-card    / custom:morph-bruh-garden-harvest
 *   custom:bruh-garden-spray-card      / custom:morph-bruh-garden-spray
 *   custom:bruh-garden-inventory-card  / custom:morph-bruh-garden-inventory
 *
 * The Lovelace ones sit in an <ha-card> and take HA's theme; the Morph ones
 * take Morph's variables and fonts, draw no card chrome, write no empty-state
 * text and carry no hover tooltips (Morph's design rules). The integration
 * serves this file and loads it on every frontend page; the add-on also copies
 * it to /config/morph/cards when Morph is installed.
 *
 * Every number is an attribute of a BRUH Garden sensor, found by its `bruh_garden`
 * attribute rather than its entity id, so a renamed sensor keeps its card.
 * Every press is a bruh_garden.* service, answered over the connection the
 * dashboard already has — a card never reaches the add-on itself. A press that
 * changes the record takes two taps, the second within four seconds, because a
 * dialog would float over the page and one tap on "Mark sprayed" also takes
 * the spray out of the bottle.
 *
 * Plain custom elements, no imports: a card that needs a CDN is a card that
 * is blank the day it is down.
 */

const CARD_VERSION = '0.2.4';
const DOMAIN = 'bruh_garden';

console.info(
  `%c BRUH GARDEN CARDS %c ${CARD_VERSION} `,
  'background:#1f7a4d;color:#fff;font-weight:700;border-radius:3px 0 0 3px',
  'background:#16181d;color:#fff;border-radius:0 3px 3px 0',
);

function esc(text) {
  return String(text ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const num = (n, places = 1) => {
  const v = Number(n);
  if (!Number.isFinite(v)) return '–';
  return v.toLocaleString(undefined, { maximumFractionDigits: places, minimumFractionDigits: 0 });
};
/** A bin, drawn inline (no icon font to load); its name is the button's aria-label. */
const TRASH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>';
/* A bar's width in proportion to the largest: anything above zero starts at
   3px so it shows, and the rest of the track is shared in proportion, so a
   small amount is never drawn as long as a larger one. */
const barWidth = (v, top) => (v > 0 ? `calc(3px + (100% - 3px) * ${Math.min(1, v / top).toFixed(4)})` : '0');
const money = (n) => (Number.isFinite(Number(n)) ? `$${Number(n).toFixed(2)}` : '–');

function ago(days) {
  if (days == null) return '';
  if (days <= 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}

function shortDate(iso) {
  if (!iso) return '';
  const d = new Date(String(iso).length <= 10 ? `${iso}T12:00:00Z` : iso);
  if (Number.isNaN(d.getTime())) return '';
  // Noon UTC is how BRUH Garden writes a calendar day: read it as that day, not
  // on this device's clock, where New Zealand would call it the day after.
  const day = d.toISOString().endsWith('T12:00:00.000Z') ? { timeZone: 'UTC' } : {};
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...day });
}

function todayLocal() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** The BRUH Garden sensor carrying `bruh_garden: <kind>`, or one named in config. */
function findSensor(hass, kind, configured) {
  if (!hass) return null;
  if (configured) return hass.states[configured] || null;
  for (const id of Object.keys(hass.states)) {
    if (!id.startsWith('sensor.')) continue;
    const s = hass.states[id];
    if (s.attributes && s.attributes.bruh_garden === kind) return s;
  }
  return null;
}

/* `dark`: Home Assistant's own dark mode (`hass.themes.darkMode`), or null
   when it does not say. The fields' built-in parts (the date's calendar
   button) are drawn by the browser in the page's colour scheme, which HA
   does not set, so on a dark theme they came out black on the dark field.
   Morph's themes set the scheme themselves and the card inherits it. */
const css = (morph, dark) => `
  :host { display: block;${!morph && dark != null ? ` color-scheme: ${dark ? 'dark' : 'light'};` : ''}
    --g-surface: ${morph ? 'var(--surface)' : 'var(--ha-card-background, var(--card-background-color, #fff))'};
    --g-sunk: ${morph ? 'var(--sunk)' : 'var(--secondary-background-color, #f1f3f5)'};
    --g-text: ${morph ? 'var(--text)' : 'var(--primary-text-color, #14202b)'};
    --g-muted: ${morph ? 'var(--muted)' : 'var(--secondary-text-color, #5b6b79)'};
    --g-line: ${morph ? 'var(--line)' : 'var(--divider-color, #d9e0e6)'};
    --g-accent: ${morph ? 'var(--lime)' : 'var(--primary-color, #03a9f4)'};
    /* The filled button: HA's default blue #03a9f4 under a white label is
       2.63:1, so outside Morph the fill is the theme's primary pulled 28%
       toward black (white on it: 5.0:1) and the label is plain white. Text in
       the accent or error colour is pulled toward the reading colour the same
       way. Same formula as the BRUH Print and BRUH Bambu cards. */
    --g-fill: ${morph ? 'var(--lime)' : 'color-mix(in srgb, var(--primary-color, #03a9f4) 72%, #000)'};
    --g-on-accent: ${morph ? 'var(--bg, #111)' : '#fff'};
    --g-accent-text: ${morph ? 'var(--lime)' : 'color-mix(in srgb, var(--primary-color, #03a9f4) 50%, var(--primary-text-color, #14202b))'};
    --g-bad-text: ${morph ? 'var(--rose)' : 'color-mix(in srgb, var(--error-color, #c62828) 70%, var(--primary-text-color, #14202b))'};
    --g-warn: ${morph ? 'var(--amber)' : 'color-mix(in srgb, var(--warning-color, #b7791f) 45%, var(--primary-text-color, #14202b))'};
    --g-bad: ${morph ? 'var(--rose)' : 'var(--error-color, #c62828)'};
    font-family: ${morph ? "'Manrope', sans-serif" : 'inherit'}; color: var(--g-text); }
  .wrap { padding: ${morph ? '4px 2px' : '16px'}; display: grid; gap: 16px; }
  .title { font-weight: 600; font-size: 16px; }
  .hero { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
  .big { font-family: ${morph ? "'Bricolage Grotesque', sans-serif" : 'inherit'};
    font-size: 30px; font-weight: 700; line-height: 1; }
  .muted { color: var(--g-muted); font-size: 12px; }
  .list { display: grid; gap: 8px; }
  .row { display: flex; align-items: center; gap: 10px; justify-content: space-between; min-height: 32px; }
  .row .grow { flex: 1; min-width: 0; }
  /* A name wraps between words; only a single word too long for the whole
     line is broken inside it. */
  .name { font-weight: 600; font-size: 14px; overflow-wrap: break-word; }
  .bar { height: 6px; border-radius: 8px; background: var(--g-sunk); overflow: hidden; margin-top: 4px; }
  .bar > i { display: block; height: 100%; background: var(--g-accent); border-radius: 8px; }
  .bar.low > i { background: var(--g-bad); }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { font-size: 12px; padding: 4px 8px; border-radius: 999px; background: var(--g-sunk); }
  .chip.bad { background: color-mix(in srgb, var(--g-bad) 16%, transparent); color: var(--g-bad-text); }
  .section { display: grid; gap: 8px; }
  .label { font-size: 12px; font-weight: 600; color: var(--g-muted); letter-spacing: .02em; }
  button, select, input { font: inherit; font-size: 14px; color: var(--g-text); }
  button { min-height: 44px; padding: 0 16px; border-radius: 8px; font-weight: 600; border: 1px solid var(--g-line);
    background: var(--g-surface); cursor: pointer; }
  button.primary { background: var(--g-fill); border-color: var(--g-fill); color: var(--g-on-accent); font-weight: 600; }
  button.armed { background: var(--g-bad); border-color: var(--g-bad); color: #fff; }
  /* A quiet per-row control: an icon in a 44px target, no border or fill
     until it is armed, so a list of rows does not read as a list of buttons. */
  button.icon { width: 44px; padding: 0; flex-shrink: 0; display: inline-grid; place-items: center;
    border-color: transparent; background: transparent; color: var(--g-muted); }
  button.icon:hover, button.icon:focus-visible { background: var(--g-sunk); color: var(--g-bad-text); }
  button.icon svg { width: 20px; height: 20px; }
  button:disabled { opacity: .55; cursor: default; }
  /* A filled button that cannot be pressed yet is drawn as a plain grey
     one, not as a faded fill, so it reads as off rather than as washed out. */
  button.primary:disabled { opacity: 1; background: var(--g-sunk); border-color: var(--g-line); color: var(--g-muted); }
  /* Fields drawn by the card, not the browser: the same box, border, radius
     and colours for a list, a number and a date, and the list's arrow in
     the card's own muted colour (the browser's is black on a dark theme). */
  select, input { min-height: 44px; padding: 0 12px; border-radius: 8px; border: 1px solid var(--g-line);
    background: var(--g-surface); min-width: 0; width: 100%; box-sizing: border-box;
    -webkit-appearance: none; appearance: none; }
  select { padding-right: 36px; text-overflow: ellipsis; }
  input::placeholder { color: var(--g-muted); opacity: 1; }
  select:focus-visible, input:focus-visible { outline: 2px solid var(--g-accent); outline-offset: -1px; border-color: var(--g-accent); }
  .field { position: relative; display: grid; min-width: 0; }
  .field.pick::after { content: ''; position: absolute; right: 16px; top: 50%; width: 7px; height: 7px;
    border-right: 2px solid var(--g-muted); border-bottom: 2px solid var(--g-muted);
    transform: translateY(-70%) rotate(45deg); pointer-events: none; }
  @media (pointer: coarse) { select, input { font-size: 16px; } }
  .form { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; }
  .form .wide { grid-column: 1 / -1; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  /* The hint sits beside the button it explains, wrapping in its own column. */
  .actions.log { flex-wrap: nowrap; }
  .actions.log .hint { flex: 1; min-width: 0; font-size: 14px; }
  .err { color: var(--g-bad-text); font-size: 12px; }
  .ok { color: var(--g-accent-text); font-size: 12px; }
  .warn { color: var(--g-warn); font-size: 12px; }
  .empty { color: var(--g-muted); font-size: 12px; }
`;

class GardenCard extends HTMLElement {
  static morph = false;
  static kind = '';

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._armed = null;
    this._key = '';
    this._busy = false;
    this._note = null;
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
  }

  static getStubConfig() { return {}; }

  getCardSize() { return 4; }

  set hass(hass) {
    this._hass = hass;
    const s = findSensor(hass, this.constructor.kind, this._config && this._config.entity);
    this._sensor = s;
    // hass is set on every state change in the house; draw only when what
    // this card shows has moved.
    const key = JSON.stringify([s && s.state, s && s.attributes, this._dark(), this._armed, this._busy, this._note]);
    if (key === this._key) return;
    this._key = key;
    this._paint();
  }

  _dark() {
    const t = this._hass && this._hass.themes;
    return t && typeof t.darkMode === 'boolean' ? t.darkMode : null;
  }

  _redraw() { this._key = ''; if (this._hass) this.hass = this._hass; }

  /** A service call whose response the card reads. */
  async _call(service, data) {
    this._busy = true;
    this._note = null;
    this._redraw();
    try {
      const r = await this._hass.callWS({
        type: 'call_service', domain: DOMAIN, service, service_data: data, return_response: true,
      });
      return (r && r.response) || {};
    } catch (e) {
      this._note = { kind: 'err', text: (e && e.message) || String(e) };
      return null;
    } finally {
      this._busy = false;
      this._redraw();
    }
  }

  /** Two taps within four seconds; returns true on the second. */
  _confirm(id) {
    if (this._armed === id) {
      this._armed = null;
      clearTimeout(this._disarm);
      return true;
    }
    this._armed = id;
    clearTimeout(this._disarm);
    this._disarm = setTimeout(() => { this._armed = null; this._redraw(); }, 4000);
    this._redraw();
    return false;
  }

  _paint() {
    const morph = this.constructor.morph;
    // Keep whatever is being typed, or the two-tap button being pressed from
    // the keyboard, focused across a redraw.
    const active = this.shadowRoot.activeElement;
    const ds = active && active.dataset ? active.dataset : {};
    const focusAttr = ['f', 'del', 'done', 'drop'].find((k) => ds[k] != null);
    const focusVal = focusAttr ? ds[focusAttr] : null;
    const inner = this._render(this._sensor, morph);
    this.shadowRoot.innerHTML = `<style>${css(morph, this._dark())}</style>${morph ? inner : `<ha-card>${inner}</ha-card>`}`;
    this._bind();
    if (focusAttr) {
      const el = this.shadowRoot.querySelector(`[data-${focusAttr}="${CSS.escape(focusVal)}"]`);
      if (el) el.focus();
    }
  }

  _noteHtml() {
    return this._note ? `<div class="${this._note.kind}">${esc(this._note.text)}</div>` : '';
  }

  /** The card's heading: the configured title, or in Lovelace a short name
   *  for what the card is, so a stack of cards says which is which. Morph
   *  labels its own tiles, so a Morph card writes one only when given. */
  _heading(morph, fallback) {
    const t = this._config.title != null ? this._config.title : morph ? '' : fallback;
    return t ? `<div class="title">${esc(t)}</div>` : '';
  }

  _missing(morph, what) {
    return morph ? '' : `<div class="wrap"><div class="empty">No BRUH Garden ${what} sensor yet. Start the BRUH Garden add-on and set up the BRUH Garden integration.</div></div>`;
  }

  _render() { return ''; }
  _bind() {}
}

/* ── Harvest ─────────────────────────────────────────────────────────── */

class GardenHarvestCard extends GardenCard {
  static kind = 'harvest';

  setConfig(config) {
    super.setConfig({ show_form: true, crops: 6, recent: 5, ...(config || {}) });
    // `unit` stays empty until the person picks one: until then the box shows
    // the unit last used for the chosen crop, else the last used at all (`_unit`).
    this._form = { crop: '', variety: '', weight: '', unit: '', date: '', datedOn: '' };
  }

  /** The day the form logs on: the one picked, else today. A picked day holds
   *  for the day it was picked on, so a card left open on a wall does not log
   *  tomorrow's pick on it. */
  _date() {
    const f = this._form;
    return f.date && f.datedOn === todayLocal() ? f.date : todayLocal();
  }

  /** The unit the form logs in: the one picked, else the one last used for
   *  the chosen crop, else the last used at all: a house that weighs in grams
   *  logs a new crop in grams too. lb with nothing logged yet. */
  _unit(a) {
    const units = a.units || ['lb'];
    const f = this._form;
    if (f.unit && units.includes(f.unit)) return f.unit;
    const recent = a.recent || [];
    const crop = f.crop && (a.crops || []).find((c) => String(c.id) === String(f.crop));
    const mine = f.crop && recent.find((h) => String(h.crop_id) === String(f.crop));
    return [crop && crop.last_unit, mine && mine.unit, recent[0] && recent[0].unit, 'lb']
      .find((u) => u && units.includes(u)) || units[0];
  }

  getCardSize() { return 6; }

  _render(s, morph) {
    if (!s) return this._missing(morph, 'harvest');
    const a = s.attributes || {};
    const cfg = this._config;
    const allCrops = a.by_crop || [];
    const byCrop = allCrops.slice(0, cfg.crops);
    // The crops past the shown rows are counted under them, so the rows never
    // pass for the whole season.
    const rest = allCrops.slice(byCrop.length);
    const restLb = rest.reduce((t, c) => t + (Number(c.lb) || 0), 0);
    const top = byCrop.reduce((m, c) => Math.max(m, Number(c.lb) || 0), 0) || 1;
    const crops = a.crops || [];
    const f = this._form;
    const chosen = crops.find((c) => String(c.id) === String(f.crop));
    const varieties = chosen ? chosen.varieties || [] : [];
    const recent = (a.recent || []).slice(0, cfg.recent);
    const needCrop = !f.crop;
    const needWeight = !(Number(f.weight) > 0);
    const unit = this._unit(a);
    // The default Lovelace heading already names the year.
    const yearInHeading = !morph && cfg.title == null && !!a.year;

    const totals = `<div class="hero"><span class="big">${num(s.state)} ${esc(a.unit_of_measurement || 'lb')}</span>
      <span class="muted">${money(a.total_value)} · ${a.picks || 0} pick${a.picks === 1 ? '' : 's'}${yearInHeading ? '' : ` in ${esc(a.year || '')}`}</span></div>`;

    const bars = byCrop.length ? `<div class="list">${byCrop.map((c) => `<div>
        <div class="row"><span class="name">${esc(c.crop)}</span>
          <span class="muted">${num(c.lb)} lb${c.value ? ` · ${money(c.value)}` : ''}</span></div>
        <div class="bar"><i style="width:${barWidth(Number(c.lb) || 0, top)}"></i></div></div>`).join('')}${rest.length
          ? `<div class="muted">${rest.length} more crop${rest.length === 1 ? '' : 's'}${restLb > 0 ? ` · ${num(restLb)} lb` : ''}</div>`
          : ''}</div>`
      : morph ? '' : '<div class="empty">Nothing picked yet this year.</div>';

    const form = cfg.show_form && crops.length ? `<div class="section"><div class="label">Log a harvest</div>
      <div class="form">
        <span class="field pick"><select data-f="crop" aria-label="Crop"><option value="">Crop…</option>
          ${crops.map((c) => `<option value="${c.id}" ${String(c.id) === String(f.crop) ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></span>
        ${varieties.length ? `<span class="field pick"><select data-f="variety" aria-label="Variety"><option value="">Any variety</option>
          ${varieties.map((v) => `<option value="${v.id}" ${String(v.id) === String(f.variety) ? 'selected' : ''}>${esc(v.name)}</option>`).join('')}</select></span>` : ''}
        <span class="field"><input data-f="weight" type="number" inputmode="decimal" min="0" step="any" placeholder="Amount" aria-label="Amount" value="${esc(f.weight)}"></span>
        <span class="field pick"><select data-f="unit" aria-label="Unit">${(a.units || ['lb']).map((u) => `<option ${u === unit ? 'selected' : ''}>${esc(u)}</option>`).join('')}</select></span>
        <span class="field"><input data-f="date" type="date" aria-label="Date" value="${esc(this._date())}"></span>
        <div class="actions log wide"><button class="primary" data-act="log" ${this._busy || needCrop || needWeight ? 'disabled' : ''}>Log harvest</button>
          <span class="muted hint" data-hint>${esc(this._logHint())}</span></div>
      </div></div>` : '';

    const picks = recent.length ? `<div class="section"><div class="label">Recent picks</div><div class="list">
      ${recent.map((h) => {
        const armed = this._armed === `h${h.id}`;
        const what = `${h.crop || 'Unknown crop'}${h.variety ? ` · ${h.variety}` : ''}`;
        const when = shortDate(h.harvested_at);
        const named = `${what}${when ? `, ${when}` : ''}`;
        return `<div class="row"><div class="grow"><div class="name">${esc(what)}</div>
          <div class="muted">${esc(h.amount || `${num(h.weight, 2)} ${h.unit}`)} · ${esc(when)}${h.value ? ` · ${money(h.value)}` : ''}</div></div>
          ${armed
            ? `<button class="armed" data-del="${h.id}" aria-label="Tap again to delete the pick ${esc(named)}" ${this._busy ? 'disabled' : ''}>Tap again</button>`
            : `<button class="icon" data-del="${h.id}" aria-label="Delete the pick ${esc(named)}" ${this._busy ? 'disabled' : ''}>${TRASH}</button>`}</div>`;
      }).join('')}</div></div>` : '';

    return `<div class="wrap">${this._heading(morph, a.year ? `Harvest ${a.year}` : 'Harvest')}
      ${totals}${bars}${form}${this._noteHtml()}${picks}</div>`;
  }

  /** What Log harvest still needs, said beside it while it cannot be pressed. */
  _logHint() {
    const f = this._form;
    if (!f.crop) return Number(f.weight) > 0 ? 'Choose a crop to log.' : 'Choose a crop and enter an amount to log.';
    return Number(f.weight) > 0 ? '' : 'Enter an amount to log.';
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll('[data-f]').forEach((el) => {
      const ev = el.tagName === 'SELECT' || el.type === 'date' ? 'change' : 'input';
      el.addEventListener(ev, () => {
        // A unit picked for another crop is not this one's.
        if (el.dataset.f === 'crop' && this._form.crop) this._form.unit = '';
        this._form[el.dataset.f] = el.value;
        if (el.dataset.f === 'crop') this._form.variety = '';
        if (el.dataset.f === 'date') this._form.datedOn = todayLocal();
        // Typing in the amount box only toggles the button; a full redraw
        // per keystroke would be wasted work.
        if (el.dataset.f === 'weight') {
          const date = root.querySelector('[data-f="date"]');
          if (date) date.value = this._date();
          const btn = root.querySelector('[data-act="log"]');
          const needWeight = !(Number(this._form.weight) > 0);
          if (btn) btn.disabled = this._busy || !this._form.crop || needWeight;
          const hint = root.querySelector('[data-hint]');
          if (hint) hint.textContent = this._logHint();
          return;
        }
        this._redraw();
      });
    });
    const log = root.querySelector('[data-act="log"]');
    if (log) log.addEventListener('click', () => this._log());
    root.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => {
      if (!this._confirm(`h${b.dataset.del}`)) return;
      const r = await this._call('delete_harvest', { id: Number(b.dataset.del) });
      if (r) this._note = { kind: 'ok', text: 'Pick deleted.' };
      this._redraw();
    }));
  }

  async _log() {
    const f = this._form;
    const unit = this._unit((this._sensor && this._sensor.attributes) || {});
    const data = { crop: Number(f.crop), weight: Number(f.weight), unit, date: this._date() };
    if (f.variety) data.variety = Number(f.variety);
    const r = await this._call('log_harvest', data);
    if (!r) return;
    this._form = { ...f, weight: '' };
    this._note = r.phi_warning
      ? { kind: 'warn', text: `Logged. ${r.phi_warning}` }
      : { kind: 'ok', text: `Logged ${num(r.weight, 2)} ${r.unit} of ${r.crop}${r.value ? ` (${money(r.value)})` : ''}.` };
    this._redraw();
  }
}

/* ── Sprays ──────────────────────────────────────────────────────────── */

class GardenSprayCard extends GardenCard {
  static kind = 'sprays';

  setConfig(config) {
    super.setConfig({ show_queue: true, show_phi: true, ...(config || {}) });
  }

  getCardSize() { return 5; }

  _render(s, morph) {
    if (!s) return this._missing(morph, 'spray');
    const a = s.attributes || {};
    const cfg = this._config;
    const heading = this._heading(morph, 'Last spray');
    const last = s.state && s.state !== 'unknown' && s.state !== 'unavailable'
      ? `<div class="hero"><span class="big">${esc(ago(a.days_ago))}</span>
          <span class="muted">${heading ? '' : 'last spray · '}${esc(shortDate(s.state))}${a.this_year ? ` · ${esc(a.this_year_text || `${a.this_year} spray${a.this_year === 1 ? '' : 's'} this year`)}` : ''}</span></div>
        ${a.summary ? `<div class="muted">${esc(a.summary)}</div>` : ''}`
      : morph ? '' : '<div class="empty">No sprays logged yet.</div>';

    const phi = cfg.show_phi && (a.phi || []).length ? `<div class="section"><div class="label">Don't harvest yet</div>
      <div class="chips">${a.phi.map((p) => `<span class="chip bad">${esc(p.crop)} · ${p.days_left} day${p.days_left === 1 ? '' : 's'}${p.clear_date ? ` (from ${esc(shortDate(p.clear_date))})` : ''}</span>`).join('')}</div></div>` : '';

    const queued = cfg.show_queue && (a.queued || []).length ? `<div class="section"><div class="label">Queued</div><div class="list">
      ${a.queued.map((q) => {
        const done = this._armed === `d${q.id}`;
        const drop = this._armed === `r${q.id}`;
        return `<div class="section"><div class="row"><div class="grow">
            <div class="name">${esc((q.products || []).map((p) => p.brand).join(' + ') || 'Spray')}</div>
            <div class="muted">${esc((q.crops || []).map((c) => c.name).join(', '))}${q.planned_date ? ` · planned ${esc(shortDate(q.planned_date))}` : ''}</div>
            ${q.notes ? `<div class="muted">${esc(q.notes)}</div>` : ''}</div></div>
          <div class="actions">
            <button class="${done ? 'armed' : 'primary'}" data-done="${q.id}" ${this._busy ? 'disabled' : ''}>${done ? 'Tap again to log it' : 'Mark sprayed'}</button>
            <button class="${drop ? 'armed' : ''}" data-drop="${q.id}" ${this._busy ? 'disabled' : ''}>${drop ? 'Tap again' : 'Remove'}</button>
          </div></div>`;
      }).join('')}</div></div>` : '';

    return `<div class="wrap">${heading}
      ${last}${phi}${this._noteHtml()}${queued}</div>`;
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll('[data-done]').forEach((b) => b.addEventListener('click', async () => {
      if (!this._confirm(`d${b.dataset.done}`)) return;
      const data = { id: Number(b.dataset.done) };
      if (this._config.volume_gallons) data.volume_gallons = Number(this._config.volume_gallons);
      const r = await this._call('complete_queued_spray', data);
      if (r) this._note = { kind: 'ok', text: `Spray logged${r.deducted && r.deducted.length ? `; ${r.deducted.join(', ')} taken from stock` : ''}.` };
      this._redraw();
    }));
    root.querySelectorAll('[data-drop]').forEach((b) => b.addEventListener('click', async () => {
      if (!this._confirm(`r${b.dataset.drop}`)) return;
      const r = await this._call('delete_queued_spray', { id: Number(b.dataset.drop) });
      if (r) this._note = { kind: 'ok', text: 'Queued spray removed.' };
      this._redraw();
    }));
  }
}

/* ── Inventory ───────────────────────────────────────────────────────── */

class GardenInventoryCard extends GardenCard {
  static kind = 'inventory';

  setConfig(config) {
    super.setConfig({ max_items: 8, low_only: false, ...(config || {}) });
  }

  _render(s, morph) {
    if (!s) return this._missing(morph, 'stock');
    const a = s.attributes || {};
    const cfg = this._config;
    const all = a.items || [];
    const low = Number(s.state) || 0;
    // Red is exactly what the count counts (the summary's low flag), and the
    // line says where that line is drawn: no second, unexplained amber band.
    const lowPct = Number(a.low_pct) || 20;
    // Nothing low: one line, and the lowest few under their own label (the
    // items come lowest first), not a big 0 over the whole shelf.
    const calm = low === 0 && all.length > 0;
    // A level a logged spray used and nobody set since: its amount and its bar
    // are not to be trusted, so its row says so and is shown, after the low ones.
    const unsure = all.filter((i) => i.level_unsure_since);
    const listed = cfg.low_only ? all.filter((i) => i.low) : calm ? all.slice(0, 3) : all;
    const first = new Set([...all.filter((i) => i.low), ...unsure, ...listed].slice(0, cfg.max_items));
    const items = all.filter((i) => first.has(i));
    const check = unsure.length
      ? `<div class="warn">${unsure.length === 1 ? '1 level needs' : `${unsure.length} levels need`} checking: used in a spray and not updated since.</div>`
      : '';
    const head = calm
      ? `<div class="muted">Nothing at ${lowPct}% or less.</div>`
      : `<div class="hero"><span class="big">${low}</span>
      <span class="muted">running low (${lowPct}% or less)${all.length ? ` of ${all.length} in stock` : ''}</span></div>`;
    const label = unsure.length ? `To check, and the lowest of ${all.length} in stock` : `Lowest of ${all.length} in stock`;
    const rows = items.map((i) => {
      const cls = i.low ? 'low' : '';
      // The name has the row to itself and the amount goes beneath it, so a
      // long amount never squeezes the name into a sliver at phone width.
      return `<div><div class="name">${esc(i.product)}</div>
          <div class="muted">${esc(i.amount || `${num(i.quantity)} ${i.unit}`)}${i.pct != null ? ` · ${i.pct}%` : ''}</div>
        ${i.level_unsure_since ? `<div class="warn">Level not updated since a spray on ${esc(shortDate(i.level_unsure_since))}</div>` : ''}
        ${i.pct != null ? `<div class="bar ${cls}"><i style="width:${Math.max(2, i.pct)}%"></i></div>` : ''}</div>`;
    }).join('');
    const list = items.length
      ? `<div class="section">${calm ? `<div class="label">${label}</div>` : ''}<div class="list">${rows}</div></div>`
      : morph || calm ? '' : '<div class="empty">Nothing in stock yet. Add products in BRUH Garden under Products › Your stock.</div>';
    return `<div class="wrap">${this._heading(morph, 'Stock')}${head}${check}${list}</div>`;
  }
}

/* ── Morph flavours ──────────────────────────────────────────────────── */

class MorphGardenHarvest extends GardenHarvestCard { static morph = true; }
class MorphGardenSpray extends GardenSprayCard { static morph = true; }
class MorphGardenInventory extends GardenInventoryCard { static morph = true; }

// Guarded: Morph loads a changed card file again, and a page may define a
// name only once (and the integration loads this file too).
const ELEMENTS = [
  ['bruh-garden-harvest-card', GardenHarvestCard],
  ['bruh-garden-spray-card', GardenSprayCard],
  ['bruh-garden-inventory-card', GardenInventoryCard],
  ['morph-bruh-garden-harvest', MorphGardenHarvest],
  ['morph-bruh-garden-spray', MorphGardenSpray],
  ['morph-bruh-garden-inventory', MorphGardenInventory],
];
// The cards' names before 0.4.0, so a dashboard that has them keeps working.
// They are not offered in the card picker.
for (const [name, cls] of [...ELEMENTS]) {
  ELEMENTS.push([name.replace('bruh-garden', 'gardenrx'), class extends cls {}]);
}
// Only once Home Assistant's root element exists: the frontend swaps in its own
// element registry while it starts, and a card defined before that is lost
// ("Custom element doesn't exist"). The timer is for a page that has no root.
Promise.race([
  customElements.whenDefined('home-assistant'),
  new Promise((done) => { setTimeout(done, 10000); }),
]).then(() => {
  for (const [name, cls] of ELEMENTS) {
    if (!customElements.get(name)) customElements.define(name, cls);
  }
});

window.customCards = window.customCards || [];
for (const [type, name, description] of [
  ['bruh-garden-harvest-card', 'BRUH Garden harvest', "This year's harvest by crop, recent picks, and a form to log one."],
  ['bruh-garden-spray-card', 'BRUH Garden sprays', 'The last spray, crops in a pre-harvest interval, and queued sprays to mark done.'],
  ['bruh-garden-inventory-card', 'BRUH Garden stock', 'Treatment stock, lowest first.'],
]) {
  if (!window.customCards.some((c) => c.type === type)) {
    window.customCards.push({ type, name, description, preview: true });
  }
}
