/* Boxes: two dashboard cards, for Lovelace and for Morph.
 *
 *   custom:boxes-active-card  / custom:morph-boxes-active   what is under way,
 *       each with a progress slider
 *   custom:boxes-list-card    / custom:morph-boxes-list     what is next, each
 *       with a tick, and a field that adds a box
 *
 * The Lovelace ones sit in an <ha-card> and take Home Assistant's theme. The
 * Morph ones take Morph's variables, draw no card chrome and write no
 * empty-state text (Morph's design rules). The integration serves this file
 * and loads it on every page; the app also copies it to /config/morph/cards
 * when Morph is there.
 *
 * What a card draws is an attribute of a Boxes sensor, found by its `boxes`
 * attribute rather than its entity id, so a renamed sensor keeps its card.
 * Every press is a boxes.* action. Plain custom elements, no imports.
 */
(() => {
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const COLORS = { blue: '#0ea5e9', green: '#22c55e', purple: '#a855f7', amber: '#f59e0b', rose: '#f43f5e', lime: '#84cc16', teal: '#14b8a6', orange: '#f97316', pink: '#ec4899', gray: '#94a3b8' };
  // Written the way the app writes them (panel/app.js).
  const hours = (n) => `${Number(Number(n).toFixed(2)).toLocaleString()} h`;
  const money = (n, currency) => new Intl.NumberFormat(undefined, { style: 'currency', currency, minimumFractionDigits: Number.isInteger(n) ? 0 : 2 }).format(n);

  const css = (morph) => `
    :host { display: block;
      --b-text: ${morph ? 'var(--text)' : 'var(--primary-text-color, #14202b)'};
      --b-muted: ${morph ? 'var(--muted)' : 'var(--secondary-text-color, #5b6b79)'};
      --b-line: ${morph ? 'var(--line)' : 'var(--divider-color, #d9e0e6)'};
      --b-accent: ${morph ? 'var(--lime)' : 'var(--primary-color, #03a9f4)'};
      --b-on: ${morph ? 'var(--ink)' : 'var(--text-primary-color, #fff)'};
      --b-track: color-mix(in srgb, var(--b-text) 16%, transparent);
      --b-bad: ${morph ? 'var(--rose)' : 'color-mix(in srgb, var(--error-color, #c62828) 70%, var(--primary-text-color, #14202b))'};
      font-family: ${morph ? "'Manrope', sans-serif" : 'inherit'}; color: var(--b-text); }
    .wrap { padding: ${morph ? '4px 2px' : '16px'}; display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
    .head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; }
    .title { font-size: 16px; font-weight: 600; min-width: 0; overflow-wrap: anywhere; }
    .sum { font-variant-numeric: tabular-nums; }
    .list { display: grid; gap: 4px; }
    .active .list { gap: 12px; }
    /* The slider's touch height holds its detail line away from it, so a line, not space alone, says where a box ends. */
    .active .list > div + div { border-top: 1px solid var(--b-line); padding-top: 12px; }
    .row { display: flex; align-items: center; gap: 12px; min-height: 44px; min-width: 0; }
    .grow { flex: 1; min-width: 0; }
    .name { font-size: 14px; font-weight: 600; }
    .name, .meta { overflow-wrap: anywhere; }
    .top { display: flex; align-items: baseline; gap: 8px; }
    .meta { font-size: 12px; color: var(--b-muted); }
    .bad { color: var(--b-bad); font-weight: 600; }
    .dot { width: 10px; height: 10px; border-radius: 999px; flex: none; display: inline-block; }
    .pct { margin-left: auto; font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; }
    input[type=range] { width: 100%; height: 32px; margin: 0; cursor: pointer; display: block; appearance: none; background: none; --b-fill: linear-gradient(to right, var(--b-accent) var(--b-at, 0%), var(--b-track) var(--b-at, 0%)); }
    input[type=range]::-webkit-slider-runnable-track { height: 6px; border-radius: 999px; background: var(--b-fill); }
    input[type=range]::-moz-range-track { height: 6px; border-radius: 999px; background: var(--b-fill); }
    input[type=range]::-webkit-slider-thumb { appearance: none; width: 16px; height: 16px; margin-top: -5px; border-radius: 50%; background: var(--b-accent); }
    input[type=range]::-moz-range-thumb { width: 16px; height: 16px; border: 0; border-radius: 50%; background: var(--b-accent); }
    .tick { width: 44px; height: 44px; margin: 0 -8px 0 -12px; display: grid; place-items: center; flex: none; cursor: pointer; }
    /* Drawn here: a browser's own box takes the page's colors, not the card's. */
    .tick input { appearance: none; -webkit-appearance: none; box-sizing: border-box; width: 20px; height: 20px; margin: 0; display: grid; place-content: center;
      background: none; border: 1.5px solid var(--b-muted); border-radius: 4px; cursor: pointer; }
    .tick input:checked { background: var(--b-accent); border-color: var(--b-accent); }
    .tick input:checked::after { content: ''; width: 10px; height: 5px; border: solid var(--b-on); border-width: 0 0 2px 2px; transform: translateY(-1px) rotate(-45deg); }
    form { display: flex; gap: 8px; }
    form input { flex: 1; min-width: 0; min-height: 44px; box-sizing: border-box; padding: 0 12px; font: inherit; font-size: 14px;
      color: inherit; background: transparent; border: 1px solid var(--b-line); border-radius: 8px; }
    form input::placeholder { color: var(--b-muted); opacity: 1; }
    form button { min-height: 44px; padding: 0 16px; font: inherit; font-size: 14px; font-weight: 600; color: inherit;
      background: transparent; border: 1px solid var(--b-line); border-radius: 8px; cursor: pointer; }
    :focus-visible { outline: 2px solid var(--b-accent); outline-offset: 1px; }
    @media (pointer: coarse) { form input { font-size: 16px; } input[type=range] { height: 44px; } }
    .err { font-size: 12px; color: var(--b-bad); }`;

  class BoxesCard extends HTMLElement {
    static morph = false;
    static kinds = [];

    setConfig(config) {
      this._config = { ...(config || {}) };
      this._key = '';
      if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    }

    static getStubConfig() { return {}; }
    getCardSize() { return 4; }
    getGridOptions() { return { columns: 12, min_columns: 6 }; }

    static getConfigForm() {
      return {
        schema: [
          { name: 'title', selector: { text: {} } },
          { name: 'label', selector: { text: {} } },
          { name: 'max', selector: { number: { min: 1, max: 30, mode: 'box' } } },
        ],
        computeLabel: (field) => ({ title: 'Title', label: 'Only this label', max: 'How many to show' }[field.name]),
      };
    }

    set hass(hass) {
      this._hass = hass;
      // hass is set on every state change in the house. Redraw only for this
      // card's own, and never under a slider that is being held.
      const found = this.constructor.kinds.map((kind) => Object.values(hass.states)
        .find((s) => s.entity_id.startsWith('sensor.') && s.attributes.boxes === kind));
      const key = JSON.stringify([found.map((s) => s && [s.state, s.attributes.items, s.attributes.label_counts, s.attributes.totals, s.attributes.label_totals]), this._error]);
      if (key === this._key || this._held) return;
      this._key = key;
      this._sensors = found;
      this._paint();
    }

    /* The boxes of these sensors, each once, in the order the sensors come. */
    _all() {
      const seen = new Map();
      for (const s of this._sensors) for (const box of s?.attributes.items || []) if (!seen.has(box.id)) seen.set(box.id, box);
      const label = String(this._config.label || '').toLowerCase();
      return [...seen.values()].filter((b) => !label || b.label.toLowerCase() === label);
    }

    /* The ones there is room for, and how many there are. */
    _boxes() {
      const all = this._all();
      return [all.slice(0, Number(this._config.max) || this.constructor.shown), all.length];
    }

    async _call(service, data) {
      this._error = '';
      try { await this._hass.callService('boxes', service, data); return true; } catch (err) {
        this._error = err?.message || String(err);
        return false;
      } finally { this._key = ''; this.hass = this._hass; }
    }

    _paint() {
      const morph = this.constructor.morph;
      const root = this.shadowRoot;
      const typed = root.querySelector('form input')?.value || '';
      const focus = root.activeElement?.dataset.k;
      const ready = this._sensors.some(Boolean);
      const title = this._config.title ?? (morph ? '' : this.constructor.heading);
      const inner = `<div class="wrap ${this.constructor.kinds[0]}">${title ? `<div class="head"><div class="title">${esc(title)}</div>${this._summary()}</div>` : ''}${
        ready ? this._body(morph) : morph ? '' : '<div class="meta">No Boxes sensors yet. Start the Boxes app and set up the Boxes integration.</div>'}${
        this._error ? `<div class="err" role="alert">${esc(this._error)}</div>` : ''}</div>`;
      root.innerHTML = `<style>${css(morph)}</style>${morph ? inner : `<ha-card>${inner}</ha-card>`}`;
      const field = root.querySelector('form input');
      if (field) field.value = typed;
      if (focus) root.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus();
      this._bind(root);
    }

    /* What a sensor says about this card's label, by the label's name. */
    _ofLabel(by) {
      return Object.entries(by || {}).find(([l]) => l.toLowerCase() === String(this._config.label).toLowerCase())?.[1];
    }

    /* How many open boxes there are for this card, listed or not. */
    _open() {
      const open = this._sensors[2];
      return Number(this._config.label ? this._ofLabel(open?.attributes.label_counts) : open?.state) || 0;
    }

    /* What stands beside the title. */
    _summary() { return ''; }

    _due(box) {
      if (!box.date) return '';
      const d = new Date(`${box.date}T12:00:00`);
      const now = new Date();
      if (d.toDateString() === now.toDateString()) return 'Today';
      const day = d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(d.getFullYear() !== now.getFullYear() && { year: 'numeric' }) });
      return box.overdue ? `<span class="bad">Overdue, ${day}</span>` : day;
    }

    _meta(box) {
      return [this._due(box), box.steps ? `${box.steps[0]} of ${box.steps[1]} steps` : '', box.hours ? hours(box.hours) : '', esc(box.label)].filter(Boolean).join(' · ');
    }

    _dot(box) { return `<i class="dot" style="background:${COLORS[box.color] || COLORS.gray}"></i>`; }

    _more(shown, all) { return all > shown ? `<div class="meta">${all - shown} more in Boxes</div>` : ''; }
  }

  class ActiveCard extends BoxesCard {
    static kinds = ['active'];
    static heading = 'Active boxes';
    static shown = 8;

    _body(morph) {
      const [list, all] = this._boxes();
      if (!list.length) return morph ? '' : '<div class="meta">Nothing under way. A box is Active once it has some progress.</div>';
      return `<div class="list">${list.map((b) => `<div data-id="${esc(b.id)}">
          <div class="top">${this._dot(b)}<span class="name">${esc(b.text)}</span><span class="pct">${b.progress}%</span></div>
          <input type="range" min="0" max="100" step="5" value="${b.progress}" style="--b-at: ${b.progress}%" data-k="${esc(b.id)}" aria-label="Progress of ${esc(b.text)}">
          <div class="meta">${this._meta(b)}</div></div>`).join('')}</div>${this._more(list.length, all)}`;
    }

    _bind(root) {
      root.querySelectorAll('input[type=range]').forEach((el) => {
        el.oninput = () => { this._held = true; el.style.setProperty('--b-at', `${el.value}%`); el.parentElement.querySelector('.pct').textContent = `${el.value}%`; };
        // Let go where it was taken hold of, a slider sends no `change`.
        el.onpointerdown = () => {
          const from = el.value;
          const end = (event) => {
            removeEventListener('pointerup', end); removeEventListener('pointercancel', end);
            setTimeout(() => {
              if (this._held && event.type === 'pointercancel') el.value = from;
              if (this._held && el.value === from) { this._held = false; this._key = ''; this.hass = this._hass; }
            });
          };
          addEventListener('pointerup', end); addEventListener('pointercancel', end);
        };
        el.onchange = () => { this._held = false; this._call('set_progress', { box: el.dataset.k, progress: Number(el.value) }); };
      });
    }
  }

  class ListCard extends BoxesCard {
    static kinds = ['overdue', 'due_today', 'open'];
    static heading = 'Boxes';
    static shown = 6;

    /* Every open box's planned hours and cost, or null. The sensor adds them up,
     * because a long list does not send every box. Without its figures, they are
     * known only when every box is here. */
    _totals() {
      const { totals, label_totals: byLabel } = this._sensors[2]?.attributes || {};
      if (totals) return this._config.label ? this._ofLabel(byLabel) : totals;
      const all = this._all();
      const sum = (key) => Math.round(all.reduce((a, b) => a + (b[key] || 0), 0) * 100) / 100;
      return all.length >= this._open() ? { hours: sum('hours'), cost: sum('cost') } : null;
    }

    _summary() {
      const open = this._open();
      if (!open) return '';
      const shown = this._boxes()[0].length;
      const total = this._totals();
      const currency = this._hass.config?.currency;
      const facts = [`${shown < open ? `${shown.toLocaleString()} of ` : ''}${open.toLocaleString()} open`,
        total?.hours ? hours(total.hours) : '', total?.cost && currency ? money(total.cost, currency) : ''];
      return `<div class="meta sum">${esc(facts.filter(Boolean).join(' · '))}</div>`;
    }

    _body(morph) {
      const [list, all] = this._boxes();
      const rows = list.map((b) => `<div class="row"><label class="tick"><input type="checkbox" data-k="${esc(b.id)}" aria-label="Finish ${esc(b.text)}"></label>
        <div class="grow"><div class="name">${esc(b.text)}</div><div class="meta">${this._meta(b)}</div></div>${this._dot(b)}</div>`).join('');
      return `${rows ? `<div class="list">${rows}</div>` : morph ? '' : '<div class="meta">Nothing to do.</div>'}${this._more(list.length, Math.max(all, this._open()))}
        <form><input data-k="add" maxlength="500" placeholder="Add a box" aria-label="Add a box" autocomplete="off"><button>Add</button></form>`;
    }

    _bind(root) {
      root.querySelectorAll('input[type=checkbox]').forEach((el) => {
        el.onchange = () => { el.disabled = true; this._call('complete_box', { box: el.dataset.k }); };
      });
      root.querySelector('form').onsubmit = async (event) => {
        event.preventDefault();
        const field = root.querySelector('form input');
        const text = field.value.trim();
        if (!text) return;
        field.value = '';
        const added = await this._call('add_box', { text, ...(this._config.label && { label: this._config.label }) });
        if (!added) root.querySelector('form input').value = text;
      };
    }
  }

  class MorphActive extends ActiveCard { static morph = true; }
  class MorphList extends ListCard { static morph = true; }

  // Home Assistant swaps window.customElements for its own registry while it
  // starts, and a card registered before the swap is never found again. So wait
  // for its root element. The timer is for a page that has none.
  const register = () => {
    // Guarded: Morph loads this file too, and a page may define a name once.
    for (const [name, cls] of [['boxes-active-card', ActiveCard], ['boxes-list-card', ListCard], ['morph-boxes-active', MorphActive], ['morph-boxes-list', MorphList]]) {
      if (!customElements.get(name)) customElements.define(name, cls);
    }
  };
  Promise.race([customElements.whenDefined('home-assistant'), new Promise((r) => { setTimeout(r, 10000); })]).then(register);
  window.customCards = window.customCards || [];
  for (const [type, name, description] of [
    ['boxes-active-card', 'Boxes: active', 'What is under way, each with a progress slider.'],
    ['boxes-list-card', 'Boxes: list', 'What is next, with a tick for each and a field to add one.'],
  ]) {
    if (!window.customCards.some((c) => c.type === type)) window.customCards.push({ type, name, description, preview: true, documentationURL: 'https://www.bruhautomation.com/boxes/' });
  }
})();
