/* BRUH Print — a Lovelace card that prints.
 *
 * Three decisions are worth knowing.
 *
 * It reads the SENSORS, never the panel. A custom card runs in whoever's
 * browser is looking at the dashboard, which may be a phone on mobile data
 * through Nabu Casa — it has no route to the add-on's ingress port and no
 * business having one. Everything it shows comes from the entities the
 * integration publishes, and everything it does goes out as a service call
 * over the connection the dashboard already has.
 *
 * Those are two different questions and they are asked separately. CAN THIS
 * CARD PRINT is `hass.services.bruh_print.print_text` and nothing else: the
 * service exists whenever the integration is loaded, whatever the entities
 * happen to be called. CAN THIS CARD SHOW STATUS is the sensors. 0.4.0
 * gated Print on the sensors, so a renamed device, a renamed entity or a
 * second config entry — anything whose id does not end in exactly
 * `printer` / `left_roll` / `right_roll` — produced a card that could not
 * print at all, on a house where printing worked perfectly. A status
 * readout may never take the action away.
 *
 * It is written in plain custom elements with no build step and no imports.
 * A card that needs a bundler is a card that cannot ship inside an add-on
 * image, and one that imports LitElement off a CDN is a card that breaks the
 * day the CDN is unreachable — which, on a Home Assistant box, is a fairly
 * ordinary Tuesday.
 *
 * And it re-renders from `hass` rather than keeping its own copy of the
 * state. Home Assistant sets that property on every state change; a card
 * that caches is a card showing an empty roll five minutes after somebody
 * reloaded it.
 */

const CARD_VERSION = '0.14.10';

/* The integration's domain: the name on the services and the string every
 * entity id this card looks for carries. */
const DOMAIN = 'bruh_print';

/* eslint-disable no-console */
console.info(
  `%c BRUH PRINT CARD %c ${CARD_VERSION} `,
  'background:#0b6bcb;color:#fff;font-weight:700;border-radius:3px 0 0 3px',
  'background:#16181d;color:#fff;border-radius:0 3px 3px 0',
);

const DEFAULTS = {
  title: 'BRUH Print',
  mode: 'text',          // 'text' | 'template'
  template: '',
  stock: '',
  copies: 1,
  show_status: true,
  show_rolls: true,
  quick: [],             // one-press buttons: [{label, text} | {label, template, fields}]
};

/* Whether a card offers the saved templates (`show_templates`): one that
 * prints typed text does unless it is told not to, and one made for a single
 * template does only when it is told to. */
const offersTemplates = (config) => config.show_templates ?? config.mode !== 'template';

const css = `
  :host { display: block;
    /* Home Assistant's own greys and its default blue are tuned for a
       large heading, not for 11-15px text: the grey on its grey tile is
       3.8:1 and white on its blue is 2.6:1. Text here is pulled toward the
       theme's reading colour until it clears 4.5:1, and follows the theme,
       light or dark. The sizes are the shared BRUH card spec: 16px content
       padding, a 16/600 title, 14px body, 12px secondary text, 44px buttons
       at 14/600 with an 8px radius, and the theme's primary colour for the
       one filled button. */
    --bp-muted: color-mix(in srgb, var(--secondary-text-color) 45%, var(--primary-text-color));
    --bp-accent: color-mix(in srgb, var(--primary-color) 50%, var(--primary-text-color));
    /* The filled button's fill: the theme's primary pulled 28% toward
       black, so the white label on it clears 4.5:1 (white on HA's #03a9f4
       is 2.63:1; at 72% it is 5.0:1) and a custom theme's colour is still
       the colour. */
    --bp-fill: color-mix(in srgb, var(--primary-color, #03a9f4) 72%, #000);
    --bp-bad: color-mix(in srgb, var(--error-color, #c0392b) 70%, var(--primary-text-color));
    }
  ha-card { padding: 16px; }
  .head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
  .head h2 { margin: 0; font-size: 16px; line-height: 24px; font-weight: 600; flex: 1 1 auto;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pill { display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 8px; border-radius: 999px; font-size: 12px;
    background: var(--secondary-background-color);
    color: var(--bp-muted); white-space: nowrap; }
  .pill .dot { width: 8px; height: 8px; border-radius: 50%;
    background: var(--success-color, #1f9254); }
  .pill.bad { background: color-mix(in srgb, var(--error-color, #c0392b) 16%, transparent);
    color: var(--bp-bad); }
  .pill.bad .dot { background: var(--error-color, #c0392b); }
  /* Nothing is wrong at the printer — this card just cannot find the
     entities that would say. A green dot beside "no status" is the
     contradiction; a red one is a fault that is not happening. */
  .pill.unknown .dot { background: var(--bp-muted); }

  /* Every tile is the same height, side by side or stacked, and lays out
     the same lines from the top: a button centres its content and a div
     does not, which is how two tiles of one card came out two heights. */
  .rolls { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    grid-auto-rows: 1fr; margin-bottom: 12px; }
  .roll { padding: 8px 12px; border-radius: 8px; box-sizing: border-box;
    display: flex; flex-direction: column; justify-content: flex-start;
    background: var(--secondary-background-color); }
  .roll .who { font-size: 12px; line-height: 16px; color: var(--bp-muted); }
  /* Which roll typed text goes to is a sentence on the last line of BOTH
     tiles, pinned to the bottom: a badge beside the bay's name wrapped
     under it on a phone and made that one tile taller, and "prints text"
     did not say whose text. The other tile says what pressing it does. */
  .roll .dest { font-size: 13px; line-height: 18px; color: var(--bp-muted);
    margin-top: auto; padding-top: 4px; overflow-wrap: anywhere; }
  .roll.on .dest { color: var(--bp-accent); font-weight: 700; }
  .roll .low { color: var(--warning-color, #b26a00); font-weight: 600; }
  /* A roll's name wraps: the one that tells two rolls apart is the end of it. */
  .roll .what { font-size: 14px; font-weight: 600; margin: 4px 0;
    overflow-wrap: anywhere; }
  .roll .bar { height: 4px; border-radius: 999px; overflow: hidden;
    background: var(--divider-color); }
  .roll .bar > i { display: block; height: 100%;
    background: var(--primary-color); }
  .roll .est { font-size: 12px; color: var(--bp-muted); margin-top: 4px; }
  .roll .bar.low > i { background: var(--warning-color, #b26a00); }

  /* What to print: typed text or one of the saved templates. One line
     however many there are, so the form under it never moves down. */
  .choose { display: flex; gap: 8px; margin-bottom: 12px; position: relative;
    overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: thin;
    scrollbar-color: var(--scrollbar-thumb-color, var(--divider-color)) transparent; }
  .choose button { flex: none; max-width: 240px; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; }
  .choose button.on { border-color: var(--primary-color);
    box-shadow: 0 0 0 1px var(--primary-color) inset; }
  .choose button:focus-visible { outline: 2px solid var(--primary-color);
    outline-offset: -2px; }
  /* A roll box is a button when there is a choice to make, and a readout
     when there is not — one loaded roll is not a selection. Both draw the
     same, so the card does not change shape when a second roll is set. */
  button.roll { width: 100%; text-align: left; font: inherit; cursor: pointer;
    min-height: 44px; border: 1px solid var(--divider-color, #0002);
    background: var(--card-background-color, #fff); }
  .roll.on { border: 1px solid var(--primary-color);
    background: var(--card-background-color, #fff);
    box-shadow: 0 0 0 1px var(--primary-color) inset; }
  .roll.on .who { color: var(--bp-accent); font-weight: 700; }
  button.roll { justify-content: flex-start; }
  button.roll:focus-visible { outline: 2px solid var(--primary-color);
    outline-offset: 2px; }

  .field { display: block; margin-bottom: 12px; }
  .field > span { display: block; font-size: 12px; font-weight: 600;
    color: var(--bp-muted); margin-bottom: 4px; }
  input, select, textarea {
    width: 100%; box-sizing: border-box; padding: 8px 12px; min-height: 44px;
    font: inherit; font-size: 16px; border-radius: 8px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  textarea { resize: vertical; min-height: 60px; }
  .row { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; }
  .row .field { flex: 1 1 120px; margin-bottom: 0; }
  .row .field.narrow { flex: 0 0 96px; }

  .quick { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
  button {
    font: inherit; font-size: 14px; font-weight: 600; cursor: pointer;
    min-height: 44px; padding: 0 16px; border-radius: 8px;
    border: 1px solid var(--divider-color);
    background: var(--secondary-background-color);
    color: var(--primary-text-color);
  }
  button.primary { background: var(--bp-fill);
    border-color: var(--bp-fill); color: #fff; }
  button[disabled] { opacity: .5; cursor: progress; }
  button.waiting { opacity: .5; cursor: default; }
  .actions { display: flex; gap: 8px; align-items: center; margin-top: 12px;
    flex-wrap: wrap; }
  .msg { margin-top: 12px; padding: 8px 12px; border-radius: 8px;
    font-size: 14px; line-height: 20px; }
  .msg.ok { background: color-mix(in srgb, var(--success-color, #1f9254) 14%, transparent); }
  .msg.err { background: color-mix(in srgb, var(--error-color, #c0392b) 14%, transparent);
    color: var(--bp-bad); }
  .empty { color: var(--bp-muted); font-size: 14px; }

  /* The card cannot work. Not styled as an error — nothing has gone
     wrong at the printer — but it has to be read before the form under
     it, which is why it sits directly under the title. */
  .trouble { margin-bottom: 12px; padding: 12px; border-radius: 8px;
    background: var(--secondary-background-color);
    border-left: 4px solid var(--warning-color, #e0a30c); }
  .trouble p { margin: 0 0 8px; font-size: 14px; line-height: 20px; }
  .trouble p:last-child { margin-bottom: 0; }
  .trouble .what { font-weight: 600; }
  .trouble .who { font-size: 12px; color: var(--bp-muted); }
`;

class BruhPrintCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._config = { ...DEFAULTS };
    this._busy = false;
    this._message = null;
    /* The form's own values live here, not in the DOM, because `hass` is set
     * on every state change in the house — several times a second on a busy
     * install — and a re-render that read the inputs back would fight
     * whoever is typing. So the DOM is rebuilt only when something the card
     * actually shows has changed, and the fields are restored from here.
     *
     * `pick` is the saved template chosen on the card, '' for the card's own
     * form, and `kept` holds what was typed for each of them: five copies of
     * a word are not five copies of the template picked next. */
    this._form = { text: '', stock: '', pick: '', kept: new Map() };
    /* A roll pressed on this card that the sensor does not show yet, and the
     * call that tells the add-on about it. */
    this._pressed = '';
    this._choosing = null;
    /* Numbers printed from this card that the sensor does not show yet. */
    this._runs = new Map();
    this._signature = '';
  }

  static getConfigElement() { return document.createElement('bruh-print-card-editor'); }

  static getStubConfig(hass) {
    const found = Object.keys(hass?.states || {})
      .find((id) => id.startsWith('sensor.') && id.includes(DOMAIN) && id.includes('printer'));
    return { type: 'custom:bruh-print-card', title: 'BRUH Print', mode: 'text',
             show_status: !!found };
  }

  setConfig(config) {
    if (config.mode && !['text', 'template'].includes(config.mode))
      throw new Error('mode must be "text" or "template"');
    if (config.mode === 'template' && !config.template)
      throw new Error('a template card needs a template name');
    this._config = { ...DEFAULTS, ...config, show_templates: offersTemplates(config) };
    for (const kept of this._form.kept.values()) kept.copies = null;
    this._form.stock = '';
    this._signature = '';
    this._render();
  }

  getCardSize() {
    return 3 + (this._config.show_rolls ? 1 : 0) + (this._config.quick.length ? 1 : 0)
      + (this._offered().length ? 1 : 0);
  }

  set hass(hass) {
    this._hass = hass;
    /* The label text prints on is one setting in the add-on, shared with
     * the panel's Quick tab. When it moves — somebody picked a label there,
     * or on another dashboard — a press made here earlier is history, and
     * the shared answer is what this card shows from then on. */
    const shared = this._sharedStock();
    if (shared !== this._lastShared) {
      if (this._lastShared !== undefined) this._form.stock = '';
      this._lastShared = shared;
      this._pressed = '';
    }
    if (shared === this._pressed) this._pressed = '';
    this._settleRuns();
    /* Re-render only when what the card displays has moved. Without this the
     * card rebuilds its DOM on every state change in the house and the
     * cursor jumps out of the text box mid-word. */
    const next = JSON.stringify([this._state('printer'), this._state('problem'),
      this._rollState('left'), this._rollState('right'), this._busy, this._message,
      shared,
      this._templates(),
      /* An integration that finishes loading after this card was built
       * changes what the card says and touches no entity it reads, so the
       * signature has to carry it or the block stays up until something
       * unrelated in the house moves. */
      this._missingService()]);
    if (next !== this._signature) {
      this._signature = next;
      this._render();
    }
  }

  /* ── Entity lookup ──────────────────────────────────────────────────
   * By suffix rather than by a configured entity id. The integration is
   * single-instance and names its entities itself, so asking a person to
   * paste five entity ids into a card config is five chances to paste the
   * wrong one — and a card that silently shows nothing because one is a typo
   * is worse than one that finds them. An explicit id in the config still
   * wins, for the house that has renamed them. */
  _find(suffix) {
    const configured = this._config[`${suffix}_entity`];
    if (configured) return this._hass?.states?.[configured] || null;
    const states = this._hass?.states || {};
    const id = Object.keys(states).find((key) =>
      /^(sensor|binary_sensor)\./.test(key)
      && key.includes(DOMAIN)
      /* A second BRUH Print gets `_2` on the end of every id it publishes,
       * and there is nothing else different about it. Stripping the counter
       * before the match is the difference between a second printer having
       * a readout and having none; which of two entries answers is
       * arbitrary, and `<suffix>_entity` is how you say which. */
      && key.replace(/_\d+$/, '').endsWith(suffix));
    return id ? states[id] : null;
  }

  _state(suffix) { return this._find(suffix)?.state ?? null; }

  _rollState(side) {
    const entity = this._find(`${side}_roll`);
    if (!entity) return null;
    return `${entity.state}|${entity.attributes.stock_name || ''}|${entity.attributes.loaded}`
      + `|${entity.attributes.size || ''}|${entity.attributes.low ? 1 : 0}`;
  }

  /* ── Render ─────────────────────────────────────────────────────────── */
  _render() {
    if (!this.shadowRoot) return;
    const config = this._config;
    const problem = this._find('problem');
    const printer = this._find('printer');

    /* Worked out once per render and read by every Print button. Only the
     * missing SERVICE blocks: a button that cannot work is worse than no
     * button, because pressing it produces a failure about a service call
     * rather than the sentence above it — but missing sensors are a
     * readout this card cannot draw, and a card that will not print
     * because it cannot draw a readout is the bug this split exists to
     * end. */
    const missingService = this._missingService();
    const missingSensors = this._missingSensors();
    this._blocked = !!missingService;

    const root = document.createElement('div');
    const style = document.createElement('style');
    style.textContent = css;

    const card = document.createElement('ha-card');

    const head = document.createElement('div');
    head.className = 'head';
    const title = document.createElement('h2');
    title.textContent = config.title;
    head.append(title);

    if (config.show_status) {
      const pill = document.createElement('span');
      /* `ready` is what an absent printer sensor falls back to, so a card
       * that found nothing at all used to say ready in the same breath as
       * the block below it says it cannot find anything. The pill reports
       * the missing setup first, because that is what is wrong. */
      const bad = this._blocked || problem?.state === 'on';
      /* Three states, not two. "Not set up" and "the printer is jammed"
       * are both faults; "there is no sensor to read" is neither, and a
       * red pill about a printer that is fine sends somebody to the
       * hardware. */
      const unknown = !bad && !printer;
      pill.className = 'pill' + (bad ? ' bad' : (unknown ? ' unknown' : ''));
      const dot = document.createElement('span');
      dot.className = 'dot';
      const text = document.createElement('span');
      if (this._blocked) text.textContent = 'not set up';
      else if (problem?.state === 'on')
        text.textContent = problem?.attributes?.reason || 'not ready';
      else text.textContent = printer?.state || 'no status';
      pill.append(dot, text);
      pill.title = bad ? (problem?.attributes?.reason || '') : '';
      head.append(pill);
    }
    card.append(head);

    /* Shown whatever `show_rolls` and `show_status` say. The one line
     * the card used to have about this lived inside the rolls block, so
     * turning the rolls off turned off the only thing that could explain
     * an empty card. */
    if (missingService || missingSensors.length)
      card.append(this._trouble(missingService, missingSensors));

    if (config.show_rolls) card.append(this._rolls());
    if (config.quick.length) card.append(this._quickRow());
    if (this._offered().length) card.append(this._chooser());
    const template = this._printing();
    card.append(template ? this._templateForm(template) : this._textForm());

    if (this._message) {
      const message = document.createElement('div');
      message.className = 'msg ' + (this._message.bad ? 'err' : 'ok');
      message.textContent = this._message.text;
      card.append(message);
    }

    root.append(style, card);
    /* A rebuild throws the box somebody is typing in away with everything
     * else, and the roll count moves a few seconds after every print, which
     * is exactly when the next label is being typed. So the box they were in
     * is found again in the new card, with the cursor where it stood; what it
     * says is what `_form` kept, so a number that has moved on after a print
     * is not put back. */
    const was = this.shadowRoot.activeElement;
    const slid = this.shadowRoot.querySelector('.choose')?.scrollLeft || 0;
    this.shadowRoot.replaceChildren(root);
    this._slide(root.querySelector('.choose'), slid);
    const key = was?.dataset?.key;
    const now = key && [...root.querySelectorAll('[data-key]')]
      .find((input) => input.dataset.key === key);
    if (!now) return;
    now.focus({ preventScroll: true });
    // A number box has no selection to read or to set, nor has a button.
    if (was.selectionStart != null)
      now.setSelectionRange(was.selectionStart, was.selectionEnd);
  }

  /* The row of templates stays where it was scrolled to, and moves only to
   * bring the chosen one into view when that one has changed or moved. */
  _slide(row, slid) {
    if (!row) return;
    const on = row.querySelector('.on');
    const spot = `${this._form.pick}|${on.offsetLeft}`;
    if (spot !== this._spot)
      slid = Math.min(on.offsetLeft,
        Math.max(slid, on.offsetLeft + on.offsetWidth - row.clientWidth));
    this._spot = spot;
    row.scrollLeft = slid;
  }

  /* ── When something is not there ────────────────────────────────────
   * Two questions, asked of the two different things that answer them.
   *
   * `_missingService` is the only one that may stop a print. Printing is a
   * service call and nothing else: `bruh_print.print_text` is registered
   * the moment the integration loads, whatever the entities are named, and
   * it is gone only when the integration is not set up — or has not
   * finished loading, which is the same screen a few seconds earlier.
   *
   * `_missingSensors` is the readout, and its absence is worth saying and
   * must never take Print away. It is nearly always an entity this card
   * does not recognise rather than an entity that is not there: the ids
   * are matched by suffix, so a renamed device or a renamed entity leaves
   * a working printer with a card that cannot describe it — which is what
   * `<suffix>_entity` in the card's config is for, and why the block names
   * those options rather than sending somebody to set up an integration
   * they already have.
   *
   * The version rides along because a screenshot of a broken dashboard
   * should answer "which card is this" without anybody having to ask —
   * and a browser holding a month-old cached copy is one of the answers.
   */
  _serviceName() {
    return this._printing() ? 'print_template' : 'print_text';
  }

  _missingService() {
    const services = this._hass?.services;
    /* Fails open, on purpose and on every path. `hass.services` is the
     * frontend's domain -> service map and is always there on a real
     * dashboard; handed anything else, the honest answer is that this
     * cannot tell — and a card that refuses to print because it could not
     * answer a question about itself is worse than one that tries and
     * reports what came back. Same rule as the integration's /local
     * check: a diagnosis may never become a gate. */
    if (!services || typeof services !== 'object') return null;
    const service = this._serviceName();
    if (services[DOMAIN] && services[DOMAIN][service]) return null;
    return `${DOMAIN}.${service}`;
  }

  _missingSensors() {
    const out = [];
    if (!this._find('printer')) out.push('the printer sensor');
    if (!this._find('left_roll') && !this._find('right_roll'))
      out.push('the roll sensors');
    return out;
  }

  _trouble(missingService, missingSensors) {
    const box = document.createElement('div');
    box.className = 'trouble';
    const what = document.createElement('p');
    what.className = 'what';
    const todo = document.createElement('p');
    if (missingService) {
      what.textContent = `This card cannot print: Home Assistant has no `
        + `${missingService} service.`;
      if (missingSensors.length)
        what.textContent += ` It cannot find ${missingSensors.join(' or ')} `
          + 'either.';
      todo.textContent = 'Check that the BRUH Print add-on is running, and that '
        + 'BRUH Print is set up under Settings \u2192 Devices & services. '
        + 'The add-on is what talks to the printer; the integration is what '
        + 'puts it in here. If Home Assistant has just restarted, give it a '
        + 'moment and reload this page.';
    } else {
      what.textContent = `Printing works from here, but this card cannot find `
        + `${missingSensors.join(' or ')}, so it cannot show what is loaded.`;
      /* Named in full, because nothing else in this card or its docs ever
       * told anybody these options exist. */
      todo.textContent = 'That usually means the entities are called '
        + 'something this card does not recognise \u2014 a renamed device, a '
        + 'renamed entity, or a second BRUH Print. Point it at them in this '
        + 'card\u2019s configuration: printer_entity, left_roll_entity, '
        + 'right_roll_entity, problem_entity.';
    }
    const who = document.createElement('p');
    who.className = 'who';
    who.textContent = `BRUH Print card ${CARD_VERSION}`;
    box.append(what, todo, who);
    return box;
  }

  /* The loaded rolls ARE the label picker.
   *
   * A roll is not a thing anybody wants to choose — it is where the label
   * happens to be, which the add-on already knows. What a person wants to
   * choose is which label they are printing, and on a Twin Turbo that is
   * exactly a choice between the two things on this card. So the boxes are
   * the selector: press one, and that is what prints. A separate "Roll"
   * dropdown under them was the same decision asked twice, in the harder
   * of the two vocabularies.
   *
   * A single-roll printer draws one box and it is simply what is loaded —
   * a selector offering one choice is a readout, and it is styled as one. */
  _selectedStock() {
    /* The config's stock wins until somebody presses a box, so a dashboard
     * pinned to one label keeps printing that label. After that it is the
     * add-on's own answer — the same one the panel's Quick tab shows — and
     * only when that label is in neither roll, the left roll's. Taking the
     * first roll listed here instead is how the card said "left" while
     * Quick said "right" for the same word (#1174). */
    if (this._form.stock) return this._form.stock;
    if (this._config.stock) return this._config.stock;
    const rolls = this._loadedRolls();
    const shared = this._sharedStock();
    if (shared && rolls.some((roll) => roll.stock === shared)) return shared;
    return rolls[0] ? rolls[0].stock : '';
  }

  _sharedStock() {
    return this._find('printer')?.attributes?.text_prints_on || '';
  }

  /* A press on a roll is a choice for the whole house, not this card: the
   * add-on keeps it, and the Quick tab shows it. An older integration
   * without the service still gets the press on this card. */
  _choose(stock) {
    const template = this._printing();
    this._form.stock = stock;
    if (this._tellsAddon()) {
      this._pressed = stock;
      const sent = Promise.resolve().then(() =>
        this._hass.callService(DOMAIN, 'choose_label', { stock }, undefined, false));
      this._choosing = sent;
      sent.catch((error) => {
        this._pressed = '';
        this._message = {
          text: (template ? 'BRUH Print could not change the label: '
            : 'This card will print on that label, but BRUH Print could not '
              + 'remember the choice: ')
            + ((typeof error === 'string' && error) || error?.message
               || 'no answer'),
          bad: true,
        };
        this._signature = '';
        this._render();
      }).finally(() => { if (this._choosing === sent) this._choosing = null; });
    }
    this._signature = '';
    this._render();
  }

  _tellsAddon() { return !!this._hass?.services?.[DOMAIN]?.choose_label; }

  _loadedRolls() {
    const printer = this._find('printer');
    const sides = printer?.attributes?.two_rolls === false ? ['left'] : ['left', 'right'];
    const out = [];
    for (const side of sides) {
      const entity = this._find(`${side}_roll`);
      if (!entity || !entity.attributes.loaded) continue;
      out.push({ side, entity, stock: entity.attributes.stock || '' });
    }
    return out;
  }

  _rolls() {
    const wrap = document.createElement('div');
    wrap.className = 'rolls';
    const printer = this._find('printer');
    const sides = printer?.attributes?.two_rolls === false ? ['left'] : ['left', 'right'];
    /* A roll box is a selector only while there is something for the
     * selection to lead to. On a card that cannot print, picking a label
     * is a control that goes nowhere — the same reason one loaded roll
     * draws as a readout rather than a choice of one.
     *
     * Where a template prints is the add-on's answer and not this card's,
     * because its print names no stock: on the label it was made for, or,
     * for one that fits any label, where text does. Only the second is a
     * choice, and only when the add-on can be told of it. */
    const template = this._printing();
    const rolls = this._loadedRolls();
    const several = !this._blocked && rolls.length > 1;
    const choosable = several && (!template || (!!template.any_label
      && this._tellsAddon() && new Set(rolls.map((roll) => roll.stock)).size > 1));
    const chosen = template ? this._templateStock(template, rolls) : this._selectedStock();
    const lands = template && several && rolls.find((roll) => roll.stock && roll.stock === chosen);
    for (const side of sides) {
      const entity = this._find(`${side}_roll`);
      if (!entity) continue;
      const loaded = !!entity.attributes.loaded;
      const box = document.createElement(choosable && loaded ? 'button' : 'div');
      box.className = 'roll';
      const here = template ? lands?.side === side
        : choosable && loaded && entity.attributes.stock === chosen;
      if (here) box.classList.add('on');
      if (choosable && loaded) {
        box.classList.add('pick');
        box.setAttribute('aria-pressed', String(here));
        box.addEventListener('click', () => this._choose(entity.attributes.stock));
      }
      const who = document.createElement('div');
      who.className = 'who';
      /* A tile is named by its bay, the way the panel's bar names it; the
       * chosen one is also told by its outline, and says so in the panel's
       * words. */
      who.append(side === 'left' ? 'Left roll' : 'Right roll');
      const what = document.createElement('div');
      what.className = 'what';
      what.textContent = loaded
        ? (entity.attributes.stock_name || entity.attributes.stock)
        : 'not set';
      box.append(who, what);
      if (entity.attributes.loaded) {
        /* The sensor is `unknown` while the add-on is not counting, or for a
         * roll nobody has counted. That is not an empty roll, so there is no
         * bar, no zero and no word about counting: the tile says only what is
         * loaded. A 0 is a counted roll that has run out. */
        const counted = entity.state !== '' && Number.isFinite(Number(entity.state))
          && !['unknown', 'unavailable'].includes(entity.state);
        const low = counted && !!entity.attributes.low;
        const remaining = counted ? Number(entity.state) : 0;
        const bar = document.createElement('div');
        bar.className = 'bar' + (low ? ' low' : '');
        const fill = document.createElement('i');
        /* No per-roll capacity reaches the card, so the bar is scaled
         * against the highest count this roll has been set to since the
         * dashboard loaded. It is a shape, not a measurement — which is why
         * the number underneath says "about". */
        this._peak = this._peak || {};
        this._peak[side] = Math.max(this._peak[side] || 0, remaining);
        fill.style.width = `${Math.min(100, remaining / (this._peak[side] || 1) * 100)}%`;
        bar.append(fill);
        const est = document.createElement('div');
        est.className = 'est';
        /* Running low is said in the tile's own words, in the warning
         * colour — the add-on decides it, so this card and the panel name
         * the same roll. */
        if (low) {
          const warn = document.createElement('span');
          warn.className = 'low';
          warn.textContent = `about ${remaining} remaining · running low`;
          est.append(warn);
        } else if (counted) est.append(`about ${remaining} remaining`);
        /* The size on a line of its own: on a narrow tile, run on after the
         * count it broke mid-measurement. */
        if (entity.attributes.size) {
          const size = document.createElement('div');
          size.textContent = entity.attributes.size;
          est.append(size);
        }
        if (counted) box.append(bar);
        if (est.textContent) box.append(est);
      }
      /* One phrase on both tiles, so they read as one choice: the chosen
       * roll says what prints there, the other what tapping it does.
       * "Typed text goes here" beside "Tap to print text here" was two
       * wordings for one idea, and neither said a tap picks the roll. */
      if (here || (choosable && loaded)) {
        const dest = document.createElement('div');
        dest.className = 'dest';
        dest.textContent = !here ? 'Tap to print here instead'
          : `${template ? template.name : 'Your text'} prints here`;
        box.append(dest);
      }
      wrap.append(box);
    }
    /* Nothing to draw is not explained here: `_trouble` above has
     * already said what is missing, and it says it whether or not the
     * rolls are switched on. */
    return wrap;
  }

  /* ── Saved templates ────────────────────────────────────────────────
   * They come off the printer sensor, which the add-on keeps in step with
   * the panel. A Home Assistant that has not restarted since an update sends
   * less about each of them (no copies, stock or last number), and what is
   * not known is left out rather than guessed. */
  _templates() {
    const list = this._find('printer')?.attributes?.templates;
    return Array.isArray(list) ? list.filter((t) => t && t.name) : [];
  }

  // Found the way the add-on finds one: by name, in any case.
  _saved(name) {
    const wanted = String(name || '').trim().toLowerCase();
    return this._templates().find((t) => t.name.toLowerCase() === wanted) || null;
  }

  /* The ones to choose between, beside the card's own form. */
  _offered() {
    if (!this._config.show_templates) return [];
    const own = this._config.mode === 'template' ? this._saved(this._config.template) : null;
    return this._templates().filter((t) => t !== own);
  }

  _picked() { return this._offered().find((t) => t.name === this._form.pick) || null; }

  /* The template Print prints now, or null when that is typed text. */
  _printing() {
    const { mode, template } = this._config;
    return this._picked()
      || (mode === 'template' ? { ...this._saved(template), name: template } : null);
  }

  /* What has been typed for the form on show. */
  _kept() {
    const pick = this._picked()?.name || '';
    if (!this._form.kept.has(pick)) this._form.kept.set(pick, { fields: {}, copies: null });
    return this._form.kept.get(pick);
  }

  _templateStock(template, rolls) {
    const pressed = template.any_label && this._pressed
      && rolls.some((roll) => roll.stock === this._pressed);
    return pressed ? this._pressed : template.stock || '';
  }

  /* The boxes of the form on show: the picked template's own, or the ones
   * this card's `fields:` asks for. `start` is what a box opens with. */
  _fields() {
    const picked = this._picked();
    return ((picked ? picked.fields : this._config.fields) || [])
      .map((field) => (typeof field === 'string' ? { key: field } : field))
      .filter((field) => field?.key)
      .map((field) => {
        const numbered = !!picked && field.key === 'number';
        return { ...field, numbered,
          start: (numbered && this._nextNumber(picked)) || field.default || '' };
      });
  }

  /* A numbered template opens at the number after the last one printed, as it
   * does in the panel, and keeps leading zeros ("007"). */
  _nextNumber(template) {
    const last = String(this._runs.get(template.name)?.number ?? template.last_number ?? '');
    return /^\d+$/.test(last) ? String(Number(last) + 1).padStart(last.length, '0') : '';
  }

  /* The sensor hears of a print a few seconds late, so until it does the
   * last number is the one this card sent. `before` is every number the
   * sensor may still show from earlier; any other one is news. */
  _ran({ template: name, fields }) {
    const template = this._saved(name);
    const field = template?.fields?.find((f) => f?.key === 'number');
    const number = String(fields.number || field?.default || '').trim();
    if (!field || !/^\d+$/.test(number)) return;
    const run = this._runs.get(template.name);
    this._runs.set(template.name, { number,
      before: run ? [...run.before, run.number] : [template.last_number] });
    const typed = this._form.kept.get(template.name)?.fields;
    if (typed && (typed.number || number).trim() === number) delete typed.number;
  }

  _settleRuns() {
    for (const [name, run] of this._runs) {
      const last = this._saved(name)?.last_number;
      if (last === run.number || !run.before.includes(last)) this._runs.delete(name);
    }
  }

  /* One row above the form: the card's own form first, then each template in
   * the panel's order. */
  _chooser() {
    const row = document.createElement('div');
    row.className = 'choose';
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', 'What to print');
    const picked = this._picked()?.name || '';
    const add = (name, words) => {
      const button = document.createElement('button');
      button.textContent = words;
      button.title = words;
      button.dataset.key = `choose:${name}`;
      button.setAttribute('aria-pressed', String(name === picked));
      if (name === picked) button.classList.add('on');
      button.addEventListener('click', () => {
        this._form.pick = name;
        this._message = null;
        this._signature = '';
        this._render();
      });
      row.append(button);
    };
    add('', this._config.mode === 'template' ? this._config.template : 'Text');
    for (const template of this._offered()) add(template.name, template.name);
    return row;
  }

  _quickRow() {
    const wrap = document.createElement('div');
    wrap.className = 'quick';
    for (const item of this._config.quick) {
      const button = document.createElement('button');
      button.textContent = item.label || item.text || item.template || 'Print';
      button.disabled = this._busy || this._blocked;
      button.addEventListener('click', () => this._quickPrint(item));
      wrap.append(button);
    }
    return wrap;
  }

  _textForm() {
    const wrap = document.createElement('div');

    const field = document.createElement('label');
    field.className = 'field';
    const label = document.createElement('span');
    label.textContent = 'What should it say?';
    const input = document.createElement('textarea');
    input.dataset.key = 'text';
    input.rows = 2;
    /* The panel's own box says the same thing, for the same reason: a
     * greyed-out example in an empty field reads as content, not as a
     * demonstration. Both are changed together or the dashboard and the
     * panel prompt for different things. */
    input.placeholder = 'Enter label text here...';
    input.value = this._form.text;
    input.addEventListener('input', () => {
      this._form.text = input.value;
      syncPrint();
    });
    input.addEventListener('keydown', (event) => {
      /* Enter prints; shift+enter is a line break. This card exists to be
       * one gesture at a bench, and reaching for a button after typing is
       * the gesture it is meant to remove. */
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        this._print();
      }
    });
    field.append(label, input);
    wrap.append(field, this._commonRow());

    const actions = document.createElement('div');
    actions.className = 'actions';
    const print = document.createElement('button');
    print.className = 'primary';
    /* An empty box has nothing to print, so Print is dimmed and says what
     * it is waiting for, in the panel's Quick tab's words (#1970: a solid
     * Print under an empty box read as ready). It stays pressable and
     * says "Type something first." rather than going `disabled`: that
     * property is this card's "cannot print at all" (busy, or no service),
     * and a press on an empty box is answered, not swallowed. Typing wakes
     * it without a re-render, which would take the focus out of the box. */
    const syncPrint = () => {
      const waiting = !this._busy && !(this._form.text || '').trim();
      print.textContent = this._busy ? 'Printing…'
        : (waiting ? 'Type something to print' : 'Print');
      print.classList.toggle('waiting', waiting);
      print.setAttribute('aria-disabled', String(waiting));
    };
    print.disabled = this._busy || this._blocked;
    syncPrint();
    print.addEventListener('click', () => this._print());
    actions.append(print);
    wrap.append(actions);
    return wrap;
  }

  _templateForm(template) {
    const wrap = document.createElement('div');
    const picked = this._picked();
    const kept = this._kept();

    const fields = this._fields();
    if (!fields.length && !picked) {
      const note = document.createElement('p');
      note.className = 'empty';
      note.textContent =
        `Printing "${template.name}" with whatever it fills in for itself. `
        + `Add a "fields:" list to this card to ask for values.`;
      wrap.append(note);
    }
    for (const field of fields) {
      const holder = document.createElement('label');
      holder.className = 'field';
      const label = document.createElement('span');
      const words = String(field.label || field.key.replace(/_/g, ' '));
      label.textContent = field.optional && !words.toLowerCase().includes('(optional)')
        ? `${words} (optional)` : words;
      const input = document.createElement(field.multiline ? 'textarea' : 'input');
      if (field.numbered) input.inputMode = 'numeric';
      if (field.days) { input.type = 'number'; input.min = '0'; input.step = '1'; }
      input.dataset.key = `field:${picked?.name || ''}:${field.key}`;
      input.value = kept.fields[field.key] ?? field.start;
      if (field.hint) input.placeholder = field.hint;
      input.addEventListener('input', () => { kept.fields[field.key] = input.value; });
      input.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' || (field.multiline && event.shiftKey)) return;
        event.preventDefault();
        this._print();
      });
      holder.append(label, input);
      wrap.append(holder);
    }

    wrap.append(this._commonRow());

    const actions = document.createElement('div');
    actions.className = 'actions';
    const print = document.createElement('button');
    print.className = 'primary';
    print.textContent = this._busy ? 'Printing…' : `Print ${template.name}`;
    print.disabled = this._busy || this._blocked;
    print.addEventListener('click', () => this._print());
    actions.append(print);
    /* Appended whether or not the sensors are there, disabled when they
     * are not: a form that loses its button reads as a card still
     * loading, and `_trouble` above has already said which it is. */
    wrap.append(actions);
    return wrap;
  }

  _commonRow() {
    const row = document.createElement('div');
    row.className = 'row';

    const copiesField = document.createElement('label');
    copiesField.className = 'field narrow';
    const copiesLabel = document.createElement('span');
    copiesLabel.textContent = 'Copies';
    const copies = document.createElement('input');
    copies.type = 'number';
    const kept = this._kept();
    const start = String(this._startCopies());
    copies.dataset.key = `copies:${this._picked()?.name || ''}`;
    copies.min = '1';
    copies.max = '500';
    copies.value = kept.copies ?? start;
    // A template's box somebody empties still says how many come out.
    if (this._printing()) copies.placeholder = start;
    copies.addEventListener('input', () => { kept.copies = copies.value; });
    copiesField.append(copiesLabel, copies);
    row.append(copiesField);

    /* No roll picker. The rolls above are the selector — pressing one is
     * how you say which label this prints on, in the vocabulary of the
     * thing you are actually choosing. */
    return row;
  }

  /* ── Printing ───────────────────────────────────────────────────────── */
  async _call(service, data) {
    this._busy = true;
    this._message = null;
    this._signature = '';
    this._render();
    try {
      /* A template's print names no stock, so a roll pressed a moment ago
       * has to have reached the add-on first; one it refused stops here. */
      if (service === 'print_template') await this._choosing;
      /* The argument list is Home Assistant's:
       * (domain, service, serviceData, target, notifyOnError, returnResponse).
       * `notifyOnError: false` because this card renders the add-on's own
       * sentence itself and a red toast saying the same thing over the top
       * of it is one message twice. `returnResponse: true` so the card can
       * say which roll it landed on — a "printed" that cannot name the
       * roll does not answer the one thing a Twin Turbo user is checking. */
      const result = await this._hass.callService(DOMAIN, service, data,
        undefined, false, true);
      this._message = this._outcome(result);
      if (service === 'print_template' && !this._message.bad) this._ran(data);
    } catch (error) {
      /* The add-on's own sentence — "the left roll holds Cryogenic Labels
       * and this label is for Chemical-Resistant Cryo Labels" — arrives as
       * the error's message. Replacing it with "print failed" is how a
       * fixable mistake becomes a mystery. Home Assistant throws a plain
       * object over the websocket rather than an Error, and something in
       * the chain may throw a bare string, so all three shapes are read. */
      this._message = {
        text: (typeof error === 'string' && error)
          || error?.message || error?.error
          || 'BRUH Print could not print that.',
        bad: true,
      };
    } finally {
      this._busy = false;
      this._signature = '';
      this._render();
      clearTimeout(this._messageTimer);
      this._messageTimer = setTimeout(() => {
        this._message = null;
        this._signature = '';
        this._render();
      }, 8000);
    }
  }

  /* What actually came back, and nothing else.
   *
   * `Printed 1` used to be printed unconditionally: an empty object stood
   * in for a missing response, and the count fell back to the copies on the
   * REQUEST and then to 1. So a call that resolved with no response data at
   * all — an older frontend that ignores the `returnResponse` argument, a
   * service registered without response support, an add-on that answered
   * `{}` — announced a label the card had never been told about. A card
   * that claims a print it cannot confirm is exactly what "it doesn't
   * print anything" looks like from the other side, so the three cases are
   * three sentences: it printed, it printed nothing, or nobody said. */
  _outcome(result) {
    const answer = (result && typeof result === 'object' && result.response
      && typeof result.response === 'object') ? result.response : null;
    const printed = Number(answer?.printed);
    if (!answer || !Number.isFinite(printed)) {
      return {
        text: 'BRUH Print took the job, but sent nothing back to say a label '
          + 'came out. Check the printer.',
        bad: true,
      };
    }
    const notes = Array.isArray(answer.notes) && answer.notes.length
      ? ` ${answer.notes[0]}` : '';
    /* The add-on answered, and what it said was that no label came out.
     * Reported as the failure it is rather than as `Printed 0`, which
     * reads as a working card that happened to print a zero. */
    if (printed < 1)
      return { text: `BRUH Print took the job and printed nothing.${notes}`,
               bad: true };
    const side = answer.side ? ` on the ${answer.side} roll` : '';
    return { text: `Printed ${printed}${side}.${notes}`, bad: false };
  }

  /* Copies before anybody types. A template keeps a number of its own, and
   * the card's `copies` outranks it only above 1, because the visual editor
   * used to write a 1 nobody chose. '' is a template whose number the sensor
   * does not give: none is sent, and the add-on prints its own. */
  _startCopies() {
    const template = this._printing();
    const set = this._config.copies;
    if (!template) return set ?? 1;
    return set > 1 ? set : template.copies ?? '';
  }

  /* A template is always sent the number its box shows: left out, the
   * template's own number prints under a box that says 1. */
  _copies() {
    const typed = this._kept().copies;
    if (this._printing()) {
      const copies = typed || this._startCopies();
      return copies ? { copies: Number(copies) } : {};
    }
    const copies = Number(typed ?? this._startCopies()) || 1;
    return copies > 1 ? { copies } : {};
  }

  _print() {
    /* Enter in the text box prints, so the guard cannot live on the
     * button alone. */
    if (this._busy || this._blocked) return;
    const template = this._printing();
    if (template) {
      const typed = this._kept().fields;
      const fields = {};
      for (const { key, start, default: usual } of this._fields()) {
        const value = (typed[key] ?? start) || usual;
        if (value) fields[key] = value;
      }
      this._call('print_template', { template: template.name, fields, ...this._copies() });
      return;
    }
    const text = (this._form.text || '').trim();
    if (!text) {
      this._message = { text: 'Type something first.', bad: true };
      this._signature = '';
      this._render();
      return;
    }
    /* `stock`, never `side`: the add-on remembers which bay holds which
     * label, so naming the label has already named the bay — and a card
     * that sent a side would be the one place able to contradict it. Typed
     * text only: a template prints on the label it was made for, and the
     * print_template action refuses a `stock`. */
    const stock = this._selectedStock();
    this._call('print_text', { text, ...this._copies(), ...(stock ? { stock } : {}) });
  }

  _quickPrint(item) {
    if (this._busy || this._blocked) return;
    const extra = item.copies ? { copies: item.copies } : {};
    if (item.template) {
      this._call('print_template', {
        template: item.template, fields: item.fields || {}, ...extra,
      });
      return;
    }
    /* A stock is sent only when there is one to send. With no roll sensors
     * `_selectedStock()` is the empty string, and `stock: ""` is a
     * different thing from an absent `stock` — the add-on's own default is
     * the right answer there, and it is what `_print` has always done. */
    const stock = item.stock || this._selectedStock();
    this._call('print_text', { text: item.text || item.label, ...extra,
      ...(stock ? { stock } : {}) });
  }
}

/* ── Visual editor ───────────────────────────────────────────────────── */
/* Deliberately small: the fields anybody sets from the UI, and YAML for the
 * rest. An editor that tries to render every option ends up being the place
 * bugs live, and this card's interesting options (quick buttons, per-field
 * hints) are lists that a YAML editor already handles better than a form. */
class BruhPrintCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._config = {};
  }

  setConfig(config) {
    /* Home Assistant answers every config-changed by handing the same config
     * straight back here. Redrawing for that threw away the box being typed
     * in after its first letter, so only a config from somewhere else, or a
     * mode that swaps a field, redraws. */
    const drawn = (c) => JSON.stringify({ ...DEFAULTS, ...c });
    const same = drawn(config) === drawn(this._config);
    this._config = { ...config };
    if (same && this._drawnMode === this._config.mode) return;
    this._render();
  }
  set hass(hass) { this._hass = hass; }

  /* What the card was given plus the one thing changed: a default written
   * into somebody's card is a choice they never made, and keeps the card on
   * the old default for good. */
  _emit(patch) {
    this._config = { ...this._config, ...patch };
    this.dispatchEvent(new CustomEvent('config-changed', {
      detail: { config: this._config }, bubbles: true, composed: true,
    }));
  }

  _render() {
    this._drawnMode = this._config.mode;
    const config = { ...DEFAULTS, ...this._config, show_templates: offersTemplates(this._config) };
    const template = config.mode === 'template';
    /* The template's own number of copies stands unless the card asks for
     * more than one, so that is what an unset box says. */
    if (template && !(config.copies > 1)) config.copies = '';
    const style = document.createElement('style');
    style.textContent = css + '.wrap{padding:8px 0}';
    const wrap = document.createElement('div');
    wrap.className = 'wrap';

    const add = (label, key, kind = 'text', options = null, hint = '') => {
      const field = document.createElement('label');
      field.className = 'field';
      const name = document.createElement('span');
      name.textContent = label;
      let input;
      if (options) {
        input = document.createElement('select');
        for (const [value, text] of options) {
          const option = document.createElement('option');
          option.value = value;
          option.textContent = text;
          input.append(option);
        }
        input.value = String(config[key] ?? '');
        input.addEventListener('change', () => this._emit({ [key]: input.value }));
      } else if (kind === 'boolean') {
        input = document.createElement('input');
        input.type = 'checkbox';
        input.style.width = '22px';
        input.style.minHeight = '22px';
        input.checked = !!config[key];
        input.addEventListener('change', () => this._emit({ [key]: input.checked }));
      } else {
        input = document.createElement('input');
        if (kind === 'number') input.type = 'number';
        if (hint) input.placeholder = hint;
        input.value = config[key] ?? '';
        input.addEventListener('input', () => this._emit({
          [key]: kind === 'number' ? Number(input.value) || 1 : input.value,
        }));
      }
      field.append(name, input);
      wrap.append(field);
    };

    add('Title', 'title');
    add('Mode', 'mode', 'text', [['text', 'Type any text'], ['template', 'Fill in a template']]);
    if (template) add('Template name', 'template');
    else add('Label stock (optional)', 'stock');
    if (template) add('Copies (2 or more)', 'copies', 'number', null, 'The template\u2019s own number');
    else add('Copies', 'copies', 'number');
    add('Show the status pill', 'show_status', 'boolean');
    add('Show the rolls', 'show_rolls', 'boolean');
    add('Offer the saved templates', 'show_templates', 'boolean');

    this.shadowRoot.replaceChildren(style, wrap);
  }
}

// Only once Home Assistant's root element exists: the frontend swaps in its own
// element registry while it starts, and a card defined before that is lost
// ("Custom element doesn't exist"). The timer is for a page that has no root.
// Guarded: a file loaded twice may define a name only once.
Promise.race([
  customElements.whenDefined('home-assistant'),
  new Promise((done) => { setTimeout(done, 10000); }),
]).then(() => {
  for (const [name, cls] of [['bruh-print-card', BruhPrintCard], ['bruh-print-card-editor', BruhPrintCardEditor]]) {
    if (!customElements.get(name)) customElements.define(name, cls);
  }
});

window.customCards = window.customCards || [];
window.customCards.push({
  type: 'bruh-print-card',
  name: 'BRUH Print',
  preview: true,
  description: 'Type a word and print it on a DYMO LabelWriter, or fill in a saved template.',
  documentationURL: 'https://github.com/bruhautomation/BRUH-HA-Apps/tree/main/bruh-print',
});
