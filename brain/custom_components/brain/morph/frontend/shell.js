// <brain-shell> — brAIn's one sidebar entry (brAIn 4.0).
//
// brAIn and Morph were two add-ons with two sidebar entries. They are one
// now (docs/design/brain-morph-merge.md), and this panel is the screen that
// holds both:
//
//   * brAIn's own page — Insights, Ask, Memory, Settings — in a frame, from
//     the add-on's ingress address with `?shell=1`. Its top bar is THE
//     header: it gains a Home tab, and tells this panel what is pressed.
//   * Morph — the Home tab — drawn natively, over the frame's content and
//     between its bars, because Morph hosts Lovelace cards with the live
//     `hass`, which no page inside a frame has.
//
// The frame and this panel talk by `postMessage`, `{type: "brain-shell"}`,
// and only with each other (`ev.source` is the frame's window). From the
// frame: `bars` (the header's height; `bottom` is 0 since the tabs moved
// into the header), `show` (home or panel), `raise` (a popover or a dialog
// opened while Home is in front: the frame goes over Morph until it
// closes), `menu` (open Home Assistant's sidebar), `features` (a switch
// changed) and `home` (Morph's Edit, Done or YAML pressed in brAIn's
// header). To the frame: `state` (narrow, whether the dashboard is on,
// which is in front, Morph's theme, the phone's top safe area, the
// person's 12/24-hour clock, and what of Morph's belongs in the header), `scroll` (Morph's scroll position, so the
// header hides as the dashboard scrolls down and returns as it scrolls up;
// the frame then reports the header's new height in `bars`) and `open` (a
// view or a Settings section asked for from Morph). Nothing here lets a
// drag run on into Home Assistant's own window (`overscroll-behavior`).
//
// ONE header (the owner: "there are two headers … merge them"): brAIn's
// bar, drawn in Morph's theme — dark, medium or light, the theme Morph
// renders in (`morph-chrome` from the panel, else the one it last used,
// else Home Assistant's dark mode) — and Morph's own bar is not drawn.
//
// The ingress session is this panel's to keep, the way Home Assistant's own
// ingress view keeps it: made once (`/ingress/session`), checked every
// minute (`/ingress/validate_session`) and made again when it lapses.
//
// Not an administrator, there is no ingress session to have: with the
// dashboard on such a person sees Morph alone, as they always did; with it
// off the panel is administrators only (the integration registers it so).
//
// When brAIn's page does not answer (#1487). With the dashboard on, Home
// is drawn over everything, so a page that never loads — brAIn's add-on
// stopped or restarting, a 502 in the frame, no ingress address yet, no
// ingress session — used to leave Morph alone with no header, no tabs and
// no word why (a message in `.say` lies under Home). Now an administrator
// whose frame has not reported its header (`bars`) within `BARS_WAIT_MS`
// of the frame being set, reloaded or its session renewed, or whose frame
// could not be opened at all, gets a slim bar in the header's place
// (`.stall`): it says brAIn's page is not answering, offers Try again (the
// same `openFrame` path) and Open brAIn (the add-on's own ingress page),
// and goes as soon as `bars` arrives. A page that answers sees nothing new;
// somebody who is not an administrator has no frame and no such bar.

const here = new URL('.', import.meta.url).href;
const TYPE = 'brain-shell';
const VALIDATE_MS = 60000;
// How long a frame that was set, reloaded or renewed may take to report
// its header before Home says brAIn's page is not answering.
const BARS_WAIT_MS = 9000;
const PROPS = ['hass', 'narrow', 'route', 'panel'];
// Morph's three grounds (styles.js), for the shell's own background.
const GROUND = { dark: '#0A0C0E', medium: '#2A2D31', light: '#ECEBE6' };
const INK = { dark: '#EDEFF1', medium: '#F1F2F3', light: '#16181B' };
// The header's theme switch, and where this browser keeps what it chose
// between Dark and Medium (theme.js in brAIn's page reads the same).
const MODES = ['auto', 'light', 'medium', 'dark'];
const SHADE = 'brain.shade';
const MENU_ICON = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';

// The pane of brAIn's page a link names (`/brain?open=notes`): one of the
// panes a link may open, or nothing.
const DEEP_VIEWS = ['notes'];
function deepView() {
  const v = new URLSearchParams(location.search).get('open') || '';
  return DEEP_VIEWS.includes(v) ? v : '';
}

function setCookie(session) {
  document.cookie = `ingress_session=${session};path=/api/hassio_ingress/;SameSite=Strict${location.protocol === 'https:' ? ';Secure' : ''}`;
}

async function supervisor(hass, endpoint, data) {
  try {
    return await hass.callWS({ type: 'supervisor/api', endpoint, method: 'post', ...(data ? { data } : {}) });
  } catch (err) {
    // A core before the websocket command: the REST route.
    const r = await hass.callApi('POST', `hassio${endpoint}`, data);
    return r && r.data ? r.data : r;
  }
}

class BrainShell extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._v = {};
    this.info = null;
    this.view = 'home';
    this.raised = false;
    this.bars = { top: 0, bottom: 0, hidden: false };
    this._onMessage = (ev) => this.message(ev);
    this._onOpen = (ev) => this.openInFrame((ev.detail && ev.detail.view) || 'insights', ev.detail && ev.detail.sec);
    this.chrome = null;
    this._onChrome = (ev) => { this.chrome = ev.detail || null; this.sync(); };
    // Morph's scroll, passed to brAIn's page: the one header hides while
    // the dashboard scrolls down and comes back as it scrolls up.
    this._onScroll = (ev) => {
      if (this.view !== 'home') return;
      const d = ev.detail || {};
      const max = Number(d.max);
      this.post({ scroll: Math.max(0, Number(d.y) || 0), ...(Number.isFinite(max) ? { max: Math.max(0, max) } : {}), ...(d.hold ? { hold: true } : {}) });
    };
    this._onResize = () => { this.fit(); if (this.info) this.sync(); };
    // A link to one of brAIn's panes (`?open=notes`, the push about a new
    // note, #1902) while the panel is already open: the pane is shown.
    this._onLocation = () => { const v = deepView(); if (v && this.hasFrame()) this.openInFrame(v); };
    // Home Assistant's own page never scrolls under this panel (#689): a
    // scroll of the window or of anything holding the panel goes straight
    // back. Passive, and only on what is above the panel, never inside it.
    this._held = [];
    this._onOuterScroll = (ev) => {
      const t = ev.currentTarget;
      if (t === window) { const se = document.scrollingElement; if (se && se.scrollTop) se.scrollTop = 0; return; }
      if (t.scrollTop) t.scrollTop = 0;
    };
    // The keyboard is the other way Home Assistant's page moves: iOS
    // shifts the whole page up to show a focused field and, closing the
    // keyboard, does not always shift it back — a shift of the visual
    // viewport that is no element's scroll, so the guard above never hears
    // it, and the header stays under the island with no way back. Once the
    // screen has its height again, the page goes back to the top.
    this._onViewport = () => { clearTimeout(this._vvT); this._vvT = setTimeout(() => this.settleOuter(), 250); this.remeasure(); };
    // Home Assistant moves the panel without resizing the window: its
    // toolbar comes or goes, the app's full-screen setting changes, the
    // safe area arrives after the first paint. Each is a change of size of
    // something holding the panel, or of the panel itself, so those are
    // watched (`watchPlace`), and a new `hass` (Home Assistant redrawing)
    // asks once per frame at most. Nothing polls (a house had to look every
    // 1.5 s from inside the frame to catch it).
    this._place = '';
    this._placeRaf = 0;
    this._onVisible = () => { if (!document.hidden) this.remeasure(); };
    // brAIn's page answering (#1487): every `bars` counts one; a wait
    // armed when the frame is set, reloaded or renewed ends in `stalled`
    // if none came in the meantime.
    this.stalled = false;
    this._heard = 0;
    this._barsDoc = null;
    this._waitT = 0;
    this._stallH = 0;
    // Another tab of this browser chose a shade in its header.
    this._onStorage = (ev) => { if (ev.key === SHADE && this.info) this.sync(); };
  }

  // Where the panel is and how much of the safe areas lies over it; when
  // any of it moved, the panel is fitted again and brAIn's page told.
  remeasure() {
    if (this._placeRaf || !this.isConnected) return;
    this._placeRaf = requestAnimationFrame(() => {
      this._placeRaf = 0;
      if (!this.isConnected) return;
      const r = this.getBoundingClientRect();
      const key = `${Math.round(r.top)}|${Math.round(r.bottom)}|${this.inset()}|${this.insetBottom()}|${window.innerHeight}`;
      if (key === this._place) return;
      this._place = key;
      this.fit();
      if (this.info) this.sync();
    });
  }

  watchPlace() {
    this.unwatchPlace();
    if (typeof ResizeObserver === 'undefined') return;
    this._placeRo = new ResizeObserver(() => this.remeasure());
    for (const n of [this, ...this.ancestors()]) {
      try { this._placeRo.observe(n); } catch (e) { /* not an element we may watch */ }
    }
    for (const n of [this.insetEl, this.footEl]) if (n) this._placeRo.observe(n);
  }

  unwatchPlace() {
    if (this._placeRo) this._placeRo.disconnect();
    this._placeRo = null;
    if (this._placeRaf) cancelAnimationFrame(this._placeRaf);
    this._placeRaf = 0;
  }

  // The panel is as tall as the space Home Assistant gives it: the screen
  // below the panel's own top, never the whole screen (#689). Sized to
  // 100dvh, anything above it — the app's safe-area strip, a toolbar — made
  // Home Assistant's scroller overflow by that much, and a drag on brAIn's
  // header scrolled Home Assistant's page with nothing inside to scroll it
  // back.
  fit() {
    if (!this.isConnected) return;
    let top = this.getBoundingClientRect().top;
    for (const n of this.ancestors()) if (n.scrollTop) top += n.scrollTop;
    const se = document.scrollingElement;
    if (se && se.scrollTop) top += se.scrollTop;
    const px = `${Math.max(0, Math.round(top))}px`;
    if (this.style.getPropertyValue('--brain-shell-top') !== px) this.style.setProperty('--brain-shell-top', px);
  }

  // Every element holding this panel, through shadow roots to the page.
  ancestors() {
    const out = [];
    let n = this;
    while (n) {
      let up = n.parentNode;
      if (up && up.nodeType === 11) up = up.host;
      n = up && up.nodeType === 1 ? up : null;
      if (n) out.push(n);
    }
    return out;
  }

  holdOuter() {
    this.releaseOuter();
    this._held = [window, ...this.ancestors()];
    for (const t of this._held) t.addEventListener('scroll', this._onOuterScroll, { passive: true });
    const vv = window.visualViewport;
    if (vv) { vv.addEventListener('resize', this._onViewport); vv.addEventListener('scroll', this._onViewport); }
    this._onOuterScroll({ currentTarget: window });
    for (const t of this._held) if (t !== window && t.scrollTop) t.scrollTop = 0;
  }

  releaseOuter() {
    for (const t of this._held) t.removeEventListener('scroll', this._onOuterScroll);
    this._held = [];
    const vv = window.visualViewport;
    if (vv) { vv.removeEventListener('resize', this._onViewport); vv.removeEventListener('scroll', this._onViewport); }
    clearTimeout(this._vvT);
  }

  // Home Assistant's page back at the top once no keyboard is up: the
  // window, every element holding the panel, and the visual viewport.
  settleOuter() {
    if (!this.isConnected) return;
    const vv = window.visualViewport;
    if (vv && vv.height < window.innerHeight - 40) return; // a keyboard is still up
    const se = document.scrollingElement;
    if ((se && se.scrollTop) || window.scrollY || (vv && vv.offsetTop > 0.5)) window.scrollTo(0, 0);
    for (const t of this._held) if (t !== window && t.scrollTop) t.scrollTop = 0;
    this.fit();
  }

  // The theme the one header is drawn in: Morph's, as it renders; until it
  // has, the one this browser last drew; Home Assistant's dark mode.
  theme() {
    const t = this.morph && this.chrome && this.chrome.theme;
    if (GROUND[t]) return t;
    const last = this.ownDark() ? '' : this.lastTheme();
    if (last) return last;
    const h = this._v.hass;
    const dark = h && h.themes && typeof h.themes.darkMode === 'boolean' ? h.themes.darkMode
      : !(window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches);
    return dark ? this.dark() : 'light';
  }

  // The theme this browser last drew (`paint`), only while what the house
  // saved may still decide: with the dashboard off nothing of Morph's does.
  lastTheme() {
    if (this.info && !this.morphOn()) return '';
    try { const t = localStorage.getItem('morph.theme'); return GROUND[t] ? t : ''; } catch (e) { return ''; }
  }

  // Said before anything is drawn in it: the ground, and the theme brAIn's
  // page and Morph's outline (boot.js) open in.
  paint() {
    const theme = this.theme();
    this.style.setProperty('--brain-ground', GROUND[theme]);
    this.style.setProperty('--brain-ink', INK[theme]);
    try { if (localStorage.getItem('morph.theme') !== theme) localStorage.setItem('morph.theme', theme); } catch (e) { /* storage refused */ }
    return theme;
  }

  // The header's theme switch (#2120): what it shows, and a press. Light,
  // dark or auto is Home Assistant's own setting for this browser
  // (`hass.selectedTheme.dark`: true, false or unset), the one the
  // Profile page's Dark mode sets, and Morph follows it. Which dark is this
  // browser's too, never the house's, so a press on a phone changes no other
  // screen: 'dark' or 'medium'; 'house' once the switch was pressed without
  // choosing between them; '' before any press.
  shade() {
    try { return localStorage.getItem(SHADE) || ''; } catch (e) { return this._shade || ''; }
  }

  ownDark() { const s = this.shade(); return s === 'dark' || s === 'medium' ? s : ''; }

  // Dark or Medium: this browser's choice, else what the house saved
  // (`dark_shade`, which Morph passes on once it has read it).
  dark() {
    const own = this.ownDark();
    const saved = (this.morph && this.chrome && this.chrome.shade) || this.lastTheme();
    return own || (saved === 'medium' ? 'medium' : 'dark');
  }

  // A `dark`, `medium` or `light` the dashboard was given before the switch
  // existed holds every screen whose own switch was never pressed.
  pin() {
    const p = this.morph && this.chrome && this.chrome.pin;
    return GROUND[p] && !this.shade() ? p : '';
  }

  mode() {
    const pin = this.pin();
    if (pin) return pin;
    const sel = (this._v.hass || {}).selectedTheme;
    const dark = sel ? sel.dark : undefined;
    return dark === true ? this.dark() : dark === false ? 'light' : 'auto';
  }

  themeKey() {
    const h = this._v.hass || {};
    return `${this.mode()}|${h.themes ? h.themes.darkMode : ''}`;
  }

  // Home Assistant's frontend applies and keeps the choice itself: its
  // root element listens for `settheme` ({dark}: true, false, or undefined
  // for auto), merges it into `selectedTheme`, repaints every screen and
  // stores it in this browser — the event its own Profile page fires.
  // Light and Auto keep the dark this browser had, a held Medium included.
  setMode(mode) {
    if (!MODES.includes(mode)) return;
    const own = mode === 'dark' || mode === 'medium' ? mode : this.shade() || (this.pin() === 'medium' ? 'medium' : 'house');
    this._shade = own;
    try { localStorage.setItem(SHADE, own); } catch (e) { /* storage refused: kept for this visit */ }
    this.dispatchEvent(new CustomEvent('settheme', { bubbles: true, composed: true, detail: { dark: mode === 'auto' ? undefined : mode !== 'light' } }));
    this.sync();
  }

  connectedCallback() {
    window.addEventListener('message', this._onMessage);
    this.addEventListener('brain-open', this._onOpen);
    this.addEventListener('morph-chrome', this._onChrome);
    this.addEventListener('morph-scroll', this._onScroll);
    window.addEventListener('resize', this._onResize);
    window.addEventListener('location-changed', this._onLocation);
    window.addEventListener('storage', this._onStorage);
    if (!this._drawn) this.draw();
    this.paint();
    this.holdOuter();
    this.fit();
    requestAnimationFrame(() => this.fit());
    this.watchPlace();
    document.addEventListener('visibilitychange', this._onVisible);
    window.addEventListener('orientationchange', this._onVisible);
    if (this._v.hass && !this.info) this.start();
  }

  disconnectedCallback() {
    window.removeEventListener('message', this._onMessage);
    this.removeEventListener('brain-open', this._onOpen);
    this.removeEventListener('morph-chrome', this._onChrome);
    this.removeEventListener('morph-scroll', this._onScroll);
    window.removeEventListener('resize', this._onResize);
    window.removeEventListener('location-changed', this._onLocation);
    window.removeEventListener('storage', this._onStorage);
    document.removeEventListener('visibilitychange', this._onVisible);
    window.removeEventListener('orientationchange', this._onVisible);
    this.unwatchPlace();
    this.releaseOuter();
    clearInterval(this._validate);
    this._validate = null;
    clearTimeout(this._waitT);
    this._waitT = 0;
    if (this._stallRo) this._stallRo.disconnect();
    this._stallRo = null;
  }

  draw() {
    this._drawn = true;
    this.shadowRoot.innerHTML = `<style>
:host{display:block;position:relative;height:calc(100vh - var(--brain-shell-top,0px));height:calc(100dvh - var(--brain-shell-top,0px));overflow:hidden;overscroll-behavior:none;background:var(--brain-ground,var(--primary-background-color,#0A0C0E))}
.inset{position:absolute;top:0;left:0;width:0;height:env(safe-area-inset-top,0px);visibility:hidden;pointer-events:none}
.inset.foot{height:env(safe-area-inset-bottom,0px)}
iframe{position:absolute;inset:0;width:100%;height:100%;border:0;display:block;background:transparent;z-index:1}
iframe[hidden]{display:none}
.home{position:absolute;left:0;right:0;top:var(--brain-top,0px);bottom:var(--brain-bottom,0px);z-index:2;overflow:hidden;overscroll-behavior:none;--morph-h:calc(100vh - var(--brain-shell-top,0px) - var(--brain-top,0px) - var(--brain-bottom,0px));--morph-h:calc(100dvh - var(--brain-shell-top,0px) - var(--brain-top,0px) - var(--brain-bottom,0px));--morph-rail-h:calc(var(--morph-h) - var(--morph-rail-top,0px) - var(--morph-rail-foot,14px));--morph-rail-ease:none}
.home[hidden]{display:none}
.home.slide{transition:top .22s ease;--morph-rail-ease:height .22s ease}
@media (prefers-reduced-motion:reduce){.home.slide{transition:none;--morph-rail-ease:none}}
:host(.raised) iframe{z-index:3}
.say{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:24px;text-align:center;font:16px/1.5 system-ui,sans-serif;color:var(--brain-ink,var(--primary-text-color,#e6e6e6))}
.say[hidden]{display:none}
.say a{color:var(--primary-color,#4fb3ff)}
.stall{position:absolute;top:0;left:0;right:0;z-index:4;box-sizing:border-box;display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;padding:calc(var(--brain-inset,0px) + 8px) 16px 8px;font:16px/1.4 system-ui,-apple-system,sans-serif;background:#0a0c0e;color:#edeff1;border-bottom:1px solid rgba(255,255,255,.08);--stall-accent:#4db6ec;--stall-on:#0a0c0e;--stall-line:rgba(255,255,255,.22)}
.stall[hidden]{display:none}
.stall[data-theme="medium"]{background:#2a2d31;color:#f1f2f3;border-bottom-color:rgba(255,255,255,.1);--stall-accent:#7cc9f0;--stall-on:#16181b}
.stall[data-theme="light"]{background:#ecebe6;color:#16181b;border-bottom-color:rgba(22,24,27,.1);--stall-accent:#0a6ba3;--stall-on:#fff;--stall-line:rgba(22,24,27,.25)}
.stall p{margin:0;flex:1 1 220px;min-width:0}
.stall .acts{display:flex;flex-wrap:wrap;gap:8px}
.stall button,.stall a{box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;min-height:40px;padding:0 14px;border-radius:8px;font:inherit;text-decoration:none;cursor:pointer;color:inherit;background:transparent;border:1px solid var(--stall-line)}
.stall .retry{background:var(--stall-accent);color:var(--stall-on);border-color:var(--stall-accent)}
.stall .retry:disabled{opacity:.6;cursor:default}
.stall .menu{min-width:40px;padding:0;border:0}
.stall .menu[hidden],.stall a[hidden]{display:none}
@media (pointer:coarse){.stall button,.stall a{min-height:44px}.stall .menu{min-width:44px}}
</style><iframe title="brAIn" allow="clipboard-read; clipboard-write; microphone; fullscreen" hidden></iframe><div class="home" hidden></div><div class="say" role="status">Opening brAIn…</div><div class="stall" role="status" hidden><button type="button" class="menu" aria-label="Open Home Assistant's menu" hidden>${MENU_ICON}</button><p></p><div class="acts"><button type="button" class="retry">Try again</button><a class="open" target="_top">Open brAIn</a></div></div><div class="inset" aria-hidden="true"></div><div class="inset foot" aria-hidden="true"></div>`;
    this.frame = this.shadowRoot.querySelector('iframe');
    this.homeEl = this.shadowRoot.querySelector('.home');
    this.sayEl = this.shadowRoot.querySelector('.say');
    this.insetEl = this.shadowRoot.querySelector('.inset');
    this.footEl = this.shadowRoot.querySelector('.inset.foot');
    this.stallEl = this.shadowRoot.querySelector('.stall');
    this.stallText = this.stallEl.querySelector('p');
    this.stallRetry = this.stallEl.querySelector('.retry');
    this.stallRetry.addEventListener('click', () => this.retry());
    this.stallEl.querySelector('.menu').addEventListener('click', () => this.dispatchEvent(new Event('hass-toggle-menu', { bubbles: true, composed: true })));
    // A new document in the frame (brAIn's page reloading itself, or a
    // 502 in its place) has to report its header again.
    this.frame.addEventListener('load', () => {
      if (!this.hasFrame()) return;
      const doc = this.frameDoc();
      if (doc && doc !== this._barsDoc) this.armWait();
    });
    if (typeof ResizeObserver !== 'undefined') {
      this._stallRo = new ResizeObserver(() => {
        if (!this.stallEl.hidden && Math.round(this.stallEl.getBoundingClientRect().height) !== this._stallH) this.sync();
      });
      this._stallRo.observe(this.stallEl);
    }
  }

  frameDoc() {
    try { return this.frame.contentDocument; } catch (e) { return null; }
  }

  // Wait for brAIn's page to report its header; if it does not, Home says so.
  armWait() {
    clearTimeout(this._waitT);
    const heard = this._heard;
    this._waitT = setTimeout(() => {
      this._waitT = 0;
      this._trying = false;
      if (this._heard === heard) this.stalled = true;
      this.sync();
    }, BARS_WAIT_MS);
  }

  // Try again: ask where brAIn's page is if it had not said, and open it
  // again the way it was opened the first time.
  async retry() {
    if (this._trying) return;
    this._trying = true;
    this.sync();
    if (!this.info || !this.info.ingress_url) {
      try { this.info = { ...(this.info || {}), ...(await this._v.hass.callWS({ type: 'brain/shell' })) }; } catch (e) { /* said below */ }
    }
    if (this.info && this.info.admin && this.info.ingress_url) {
      await this.openFrame();
    } else {
      this._trying = false;
    }
    this.sync();
  }

  // How much of the phone's top safe area (the status bar's and the
  // island's strip) this panel actually lies under, as Home Assistant's
  // page has it: a framed page is not promised env() values, so brAIn's
  // page is told (`state.inset`) and starts its header's rows below it.
  // Only the part over the panel counts: when Home Assistant's own layout
  // already starts the panel below the strip (its toolbar, or the app not
  // in full screen), the strip is above the panel and padding for it again
  // was a doubled gap; when the panel starts at the top of the screen, the
  // whole strip is over it, whether the app shows its status bar there or
  // not, and nothing may be drawn in it (the owner: the name and the time
  // were "behind my Apple header bar").
  inset() {
    if (!this.insetEl) return 0;
    const env = this.insetEl.getBoundingClientRect().height;
    const top = this.getBoundingClientRect().top;
    return Math.max(0, Math.round(env - Math.max(0, top)));
  }

  // The same for the bottom safe area (the home indicator's strip), for
  // Ask's message boxes (`state.insetBottom`, #876): only the part of it
  // the panel's foot lies over, so an app that already stops its page
  // above the indicator is not padded for it twice.
  insetBottom() {
    if (!this.footEl) return 0;
    const env = this.footEl.getBoundingClientRect().height;
    const below = window.innerHeight - this.getBoundingClientRect().bottom;
    return Math.max(0, Math.round(env - Math.max(0, below)));
  }

  say(html) {
    this.sayEl.innerHTML = html;
    this.sayEl.hidden = !html;
  }

  async start() {
    if (this._starting) return;
    this._starting = true;
    try {
      this.info = await this._v.hass.callWS({ type: 'brain/shell' });
    } catch (err) {
      this._starting = false;
      this.say(`brAIn could not load: ${String((err && err.message) || err)}. Reload the page to try again.`);
      return;
    }
    this._starting = false;
    this.view = this.morphOn() && !deepView() ? 'home' : 'panel';
    if (this.info.admin && this.info.ingress_url) {
      await this.openFrame();
    } else if (this.info.admin) {
      // No address for brAIn's page yet: with the dashboard on, Home says
      // so in the header's place; with it off, the message below does.
      this.stalled = true;
      if (!this.morphOn()) this.say('brAIn has not said where its page is yet. It does within a minute of starting; reload this page then.');
    } else if (!this.morphOn()) {
      this.say(this.info.admin
        ? 'brAIn has not said where its page is yet. It does within a minute of starting; reload this page then.'
        : 'Only an administrator can open brAIn.');
    }
    this.sync();
  }

  morphOn() { return !!(this.info && this.info.features && this.info.features.morph); }
  hasFrame() { return !!(this.frame && this.frame.getAttribute('src')); }

  async openFrame() {
    const hass = this._v.hass;
    try {
      const r = await supervisor(hass, '/ingress/session');
      this.session = r && r.session;
      if (!this.session) throw new Error('the Supervisor gave no session');
      setCookie(this.session);
    } catch (err) {
      const slug = this.info.slug;
      this.stalled = true;
      this._trying = false;
      this.say(`brAIn's page could not be opened here (${String((err && err.message) || err)}).${slug ? ` <a href="/hassio/ingress/${slug}" target="_top">Open it directly</a>.` : ''}`);
      return;
    }
    clearInterval(this._validate);
    this._validate = setInterval(() => this.validate(), VALIDATE_MS);
    // ?nohouse=1 on brAIn's sidebar address is the page's safe mode: the
    // house's own layer (/config/.brain/ui) is skipped inside the frame too.
    const nohouse = /[?&]nohouse=1(?:&|$)/.test(location.search) ? '&nohouse=1' : '';
    const open = deepView();
    this.paint();
    this.frame.src = `${this.info.ingress_url}?shell=1${nohouse}${open ? `&open=${open}` : ''}`;
    this.frame.hidden = false;
    this.say('');
    this.armWait();
  }

  async validate() {
    const hass = this._v.hass;
    if (!hass || !this.session) return;
    try {
      await supervisor(hass, '/ingress/validate_session', { session: this.session });
      setCookie(this.session);
    } catch (err) {
      try {
        const r = await supervisor(hass, '/ingress/session');
        if (r && r.session) {
          this.session = r.session;
          setCookie(r.session);
          if (this._waitT) this.armWait();
        }
      } catch (e) { /* the next minute tries again */ }
    }
  }

  // Morph is mounted the first time Home is shown, and taken down when the
  // dashboard is switched off.
  async mountMorph() {
    if (this.morph || this._mounting) return;
    this._mounting = true;
    try {
      await import(here + 'boot.js');
      const el = document.createElement('morph-boot');
      this.morph = el;
      el.shell = this.hasFrame();
      el.shade = this.shade();
      this.homeEl.appendChild(el);
      for (const k of PROPS) if (this._v[k] !== undefined) el[k] = this._v[k];
    } finally {
      this._mounting = false;
    }
  }

  unmountMorph() {
    if (!this.morph) return;
    this.morph.remove();
    this.morph = null;
    this.chrome = null;
  }

  // Home's slide and the section rail's eased height start when the
  // header's did (#1900). The header's slide is already under way when its
  // report arrives (`at`, when it started, on the clock both pages share),
  // and a transition begun now would trail it by a frame or more through
  // the whole 0.22 s: the rail's top would part from the header's foot and
  // close again. So each transition the report just started (Home's top,
  // the rail's height inside Morph) is set to have begun at `at`. Without
  // `at`, or past the slide's end, they run from now.
  slideFrom(at) {
    if (!(at > 0) || typeof this.homeEl.getAnimations !== 'function' || !document.timeline) return;
    const start = at - performance.timeOrigin;
    const now = Number(document.timeline.currentTime);
    if (!(start <= now && now - start < 220)) return;
    // The rail is inside Morph's shadow roots, which getAnimations({subtree})
    // does not enter, so each shadow root under Home is asked as well.
    const found = this.homeEl.getAnimations({ subtree: true });
    const roots = [...this.homeEl.querySelectorAll('*')].filter((n) => n.shadowRoot).map((n) => n.shadowRoot);
    while (roots.length) {
      const r = roots.pop();
      found.push(...r.getAnimations());
      r.querySelectorAll('*').forEach((n) => { if (n.shadowRoot) roots.push(n.shadowRoot); });
    }
    // Only what this report started (still pending): a card of Morph's
    // already folding or opening is left where it is.
    for (const a of found) {
      if (typeof CSSTransition === 'function' && a instanceof CSSTransition && a.pending
        && (a.transitionProperty === 'top' || a.transitionProperty === 'height')) a.startTime = start;
    }
  }

  sync() {
    const morph = this.morphOn();
    if (!morph && this.view === 'home') this.view = 'panel';
    const framed = this.hasFrame();
    const home = morph && (this.view === 'home' || !framed);
    if (morph) this.mountMorph(); else this.unmountMorph();
    if (this.morph) { this.morph.shell = framed; this.morph.shade = this.shade(); }
    this.homeEl.hidden = !home;
    // brAIn's page not answering: the slim bar takes the header's place and
    // Home starts below it; the header's last report no longer counts.
    const info = this.info || {};
    const stall = !!(home && info.admin && this.stalled);
    this.stallEl.hidden = !stall;
    let top = framed ? this.bars.top : 0;
    if (stall) {
      const slug = info.slug;
      const open = this.stallEl.querySelector('.open');
      open.hidden = !slug;
      if (slug) open.setAttribute('href', `/hassio/ingress/${encodeURIComponent(slug)}`);
      this.stallEl.querySelector('.menu').hidden = !this._v.narrow;
      this.stallEl.dataset.theme = this.theme();
      this.style.setProperty('--brain-inset', `${this.inset()}px`);
      this.stallText.textContent = this._trying ? 'Opening brAIn\'s page again…' : 'brAIn\'s page is not answering right now, so its tabs are not shown.';
      this.stallRetry.disabled = !!this._trying;
      this._stallH = Math.round(this.stallEl.getBoundingClientRect().height);
      top = this._stallH;
    }
    this.style.setProperty('--brain-top', `${top}px`);
    // Morph's section rail (scrub.js) runs from flush under the header
    // (#1900) to 14px over the foot of the screen (#1849, #1850). Home
    // starts at the header, so with a header the top safe area is already
    // covered and the rail starts at Home's own top; without one it starts
    // 12px under the safe area. The home indicator's strip is not covered,
    // unless brAIn's own bar lies along the bottom. These are the header's real values, never a position read
    // while it slides: as the tab row hides or comes back, Home's top
    // slides (.home.slide) and the rail's height eases by as much over the
    // same 0.22 s, so the rail's top follows the header and its foot stays.
    const bottomBar = framed && !stall && this.bars.bottom > 0;
    this.style.setProperty('--morph-rail-top', `${top > 0 ? 0 : 12 + this.inset()}px`);
    this.style.setProperty('--morph-rail-foot', `${14 + (bottomBar ? 0 : this.insetBottom())}px`);
    this.style.setProperty('--brain-bottom', `${framed && !stall ? this.bars.bottom : 0}px`);
    this.classList.toggle('raised', !!(home && framed && !stall && this.raised));
    if (home || framed) this.say('');
    const theme = this.paint();
    const c = this.chrome || {};
    // Morph's Edit belongs in the header while Morph is mounted and the
    // person may edit it (or is editing it).
    const edit = !!(morph && this.morph && (c.admin || c.edit));
    this._themeKey = this.themeKey();
    this.post({ state: { narrow: !!this._v.narrow, morph, view: home ? 'home' : 'panel', theme, mode: this.mode(), dark: this.dark(), inset: this.inset(), insetBottom: this.insetBottom(),
                         clock: this.clock(), home: { edit, editing: !!c.edit, yaml: !!c.yaml } } });
  }

  // The person's 12- or 24-hour preference in Home Assistant, for the clock
  // in brAIn's header; 0 is "the language's own".
  clock() {
    const tf = String(((this._v.hass || {}).locale || {}).time_format || '');
    return tf === '12' ? 12 : tf === '24' ? 24 : 0;
  }

  post(body) {
    if (!this.hasFrame() || !this.frame.contentWindow) return;
    try { this.frame.contentWindow.postMessage({ type: TYPE, ...body }, location.origin); } catch (e) { /* the frame is loading */ }
  }

  openInFrame(view, sec) {
    if (!this.hasFrame()) return;
    this.view = 'panel';
    this.post({ open: { view, sec: sec || '' } });
    this.sync();
  }

  async message(ev) {
    if (!this.frame || ev.source !== this.frame.contentWindow) return;
    const d = ev.data;
    if (!d || d.type !== TYPE) return;
    if (d.ready) { this.sync(); return; }
    if (typeof d.theme === 'string') { this.setMode(d.theme); return; }
    if (d.bars) {
      const top = Math.max(0, Math.round(Number(d.bars.top) || 0));
      const bottom = Math.max(0, Math.round(Number(d.bars.bottom) || 0));
      const hidden = !!d.bars.hidden;
      // brAIn's page answered: the wait is over and any stall bar goes.
      this._heard++;
      this._barsDoc = this.frameDoc();
      clearTimeout(this._waitT);
      this._waitT = 0;
      if (this.stalled || this._trying) { this.stalled = false; this._trying = false; this.bars = { top, bottom, hidden }; this.sync(); return; }
      // Home slides with the header as it hides or comes back; any other
      // change of height (a second row, a chip) it simply follows. The same
      // report again (brAIn's page reports on every resize of its bar) is
      // no change and leaves a slide running: taking the class off cut the
      // section rail's eased height short, and its foot jumped (#1850).
      const slide = hidden !== !!this.bars.hidden;
      if (slide) {
        this.homeEl.classList.add('slide');
        clearTimeout(this._slideT);
        this._slideT = setTimeout(() => this.homeEl.classList.remove('slide'), 300);
      } else if (top !== this.bars.top || bottom !== this.bars.bottom) {
        clearTimeout(this._slideT);
        this.homeEl.classList.remove('slide');
      }
      if (top !== this.bars.top || bottom !== this.bars.bottom || slide) { this.bars = { top, bottom, hidden }; this.sync(); }
      if (slide) this.slideFrom(Number(d.bars.at));
      return;
    }
    if (d.show === 'home' || d.show === 'panel') {
      this.view = d.show === 'home' && this.morphOn() ? 'home' : 'panel';
      this.raised = false;
      this.sync();
      return;
    }
    if (typeof d.raise === 'boolean') {
      if (d.raise !== this.raised) { this.raised = d.raise; this.sync(); }
      return;
    }
    if (d.home === 'edit' || d.home === 'yaml-toggle') {
      const panel = this.morph && this.morph.shadowRoot && this.morph.shadowRoot.querySelector('morph-panel');
      if (panel && typeof panel.chromeAct === 'function') panel.chromeAct(d.home);
      return;
    }
    if (d.menu) { this.dispatchEvent(new Event('hass-toggle-menu', { bubbles: true, composed: true })); return; }
    if (d.features) {
      try { this.info = { ...this.info, ...(await this._v.hass.callWS({ type: 'brain/shell' })) }; } catch (e) { /* the next press asks again */ }
      this.sync();
    }
  }
}

for (const k of PROPS) {
  Object.defineProperty(BrainShell.prototype, k, {
    configurable: true,
    get() { return this._v[k]; },
    set(v) {
      const first = k === 'hass' && !this._v.hass;
      this._v[k] = v;
      if (this.morph) this.morph[k] = v;
      if (first && this.isConnected && !this.info) this.start();
      if (k === 'narrow' && this.info) this.sync();
      else if (k === 'hass' && this.info) {
        this.remeasure();
        // Light or dark changed (the switch, or Home Assistant's Profile):
        // the header and brAIn's page follow at once, Morph or no Morph.
        if (this.themeKey() !== this._themeKey) this.sync();
      }
    },
  });
}

if (!customElements.get('brain-shell')) customElements.define('brain-shell', BrainShell);
