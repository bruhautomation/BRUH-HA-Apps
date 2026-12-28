// The room rail (house change, Oct 2026; rebuilt 29 Oct 2026).
//
// The household, 29 Oct 2026: "I kind of envision this morph scroll bar
// being opened with a left swipe, it stays open. You can swipe up and down to
// jump between cards; if you directly touch one of the cards or icons in the
// morph bar it goes to that spot and the morph bar closes. You can also swipe
// right to close the bar." And before it: the look of the brAIn 3.0 rail
// (floors named beside it), a pull that feels mechanical, with haptics, no
// left/right motion once it is open, labels that never jump, and "highlight
// the header for the active card … subtle and beautiful".
//
// Closed: a slim notched rail at the right edge, one notch per room, floors
// set apart, coloured only for state (amber a light on, rose a door open or
// something that needs you). The room in view is the bright notch. A finger
// on it that moves up or down is an ordinary scroll of the page.
//
// Opening: a pull to the left. The track follows the finger, ticks at a
// third and two thirds, and at ARM clunks open (a heavy haptic). The panel
// slides in once and then holds still.
//
// Open: the notches themselves, wider, with the floors named beside them,
// in the dashboard's own order (never re-sorted from where things happen to
// be on screen, which is what made the old labels jump). Nothing in it moves
// while it is open.
//   * Without lifting, sliding up or down goes room to room: a firm click
//     per room, a double one per floor, and the page glides there on a soft,
//     critically damped spring, once per room crossed.
//   * Letting go lands on that room and closes the rail.
// Revised again the same day ("I wanted to keep the scroll bar look like we
// had before with the vertical rectangles. I don't need the card labels there
// … because you're highlighting the active card"): open, there is no column
// of names; the rail of notches itself widens and stays, the floors named
// beside it in fixed places, and the notches are what is slid along and
// tapped.
// And once more ("I don't like the staying open behavior … go back to the
// swipe left to open and then just scrolling and releasing normally. Keep the
// highlighting"): it is one gesture again. The swipe left opens it, the same
// finger slides up and down the notches, and letting go lands there and
// closes it. No tap targets, no swipe right: lifting the finger is closing.
// The room being gone to is lit in place on the page: a hairline ring and a
// soft inner glow in the room's own colour, its title and icon brought up,
// and the other rooms dimmed a little while the rail is open.
//
// A screen that takes every drag from its side for itself (TECHO5, through
// BRUH Cast) could never be swiped open: Ben, 28 Dec 2026, "the scroll bar
// doesn't work with the drag gesture on techo5". There a tap opens it, wider
// and clear of the edge, and it waits: slide along it and let go, or tap a
// notch. A touch beside it, or a few seconds, puts it away.
//
// It bends design rule 1 (nothing floats) while it is open, at the
// household's request.

import { haptic } from './haptics.js';

const SKIP = /^(__cases|__todo|__now|__new@)/;
const K = 230, ZETA = 1; // the page's glide to a room: soft, no overshoot
const HEAD = 30;       // the room's title sits this far below its top: that is what meets the thumb
const FLOOR_GAP = 12, ROOM_GAP = 3;
const ARM = 12;     // px of leftward pull that opens the rail
const SLOP = 8;     // px of up-or-down movement that makes it an ordinary scroll
const STRETCH = 0.3;
const RAIL_GAP = 12;  // ms: a room's click is never dropped (one room a frame at most), unlike haptics.js's 60 for a heavy detent
const TAP_PX = 8, TAP_MS = 350;
const CLOSE_PX = 36; // a swipe right this far closes it
const WAIT_MS = 6000; // how long a tapped-open rail waits for a finger
const ROW_MAX = 34, ROW_MIN = 17, HEAD_K = 0.75; // row height; a floor heading is 3/4 of a row

// Morph's own page only: the rail takes the scroll bar's place there. A Home
// Assistant view keeps its own scroller as it is.
export const SCRUB_PAGE_CSS = `
.scroll{scrollbar-width:none}.scroll::-webkit-scrollbar{display:none}
/* iOS flashes its own scroll indicator when the page appears, whatever the CSS
   says: the scroller runs 18px past the right edge (padded back, so nothing
   moves) and the indicator is drawn where it is clipped away. */
[data-morph-root]{overflow:hidden}
.scroll{width:calc(100% + 18px)!important;padding-right:18px;box-sizing:border-box}
`;

export const SCRUB_CSS = `
/* Where the rail runs (#1849, #1850, #1900): from the top of the page it is
   on to a little above its foot. Inside brAIn's shell the shell says where
   that is (--morph-rail-top, --morph-rail-h, --morph-rail-ease): the page
   starts at brAIn's header, which already covers the top safe area, so the
   rail starts flush under the header, and the height eases with the
   header's slide so the foot never moves.
   Every notch reads against the page (#1900): an unlit room's notch is at
   least 3:1 on Morph's own themes (--mrail-off; a light page needs more of
   the text colour), a lit one is its state's colour, and the room in view
   is brighter still. Drawn at a tenth of the text colour, a house in the
   evening with its upper rooms dark showed a rail that seemed to start at
   the first lit room, far below the header, and to jump as the bright
   notch of the room in view moved down it.
   --morph-rail-inset is a screen that keeps every drag that starts this
   near its side for itself (TECHO5, set by BRUH Cast), and passes on taps:
   there a tap opens the rail (.edge), and open it stands clear of the edge. */
.mrail{--mrail-off:40%;position:absolute;top:var(--morph-rail-top,calc(12px + env(safe-area-inset-top, 0px)));bottom:calc(14px + env(safe-area-inset-bottom, 0px));height:var(--morph-rail-h,auto);transition:var(--morph-rail-ease,none);right:0;width:30px;z-index:30;touch-action:none;cursor:w-resize;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent}
[data-morph-root]:has(input:focus, textarea:focus, .askin:not(:placeholder-shown)) .mrail{pointer-events:none}
.t-light .mrail{--mrail-off:50%}
.mrail-track{position:absolute;top:0;bottom:0;right:6px;width:3px;display:flex;flex-direction:column;transform:translateX(var(--px,0px));transition:width .25s var(--ease),opacity .25s ease,transform .3s var(--ease)}
.mrail.pulling .mrail-track{transition:none;width:calc(3px + var(--pull,0) * 3px)}
.mrail.open .mrail-track{opacity:1;width:9px;right:10px;transform:translateX(var(--cx,0px));transition:width .3s cubic-bezier(.22,1,.36,1),right .3s cubic-bezier(.22,1,.36,1),opacity .2s ease}
.mrail.open.closing .mrail-track{transition:none}
.mrail.open .mrail-seg.here{background:color-mix(in oklab,var(--text) 70%,transparent)}
.mrail.open .mrail-seg.cur{background:var(--rc,var(--text));box-shadow:0 0 10px color-mix(in oklab,var(--rc,var(--text)) 50%,transparent)}
.mrail-fls{position:absolute;inset:0;pointer-events:none}
.mrail-fl{position:absolute;right:26px;transform:translateY(-70%);padding:3px 6px;border-radius:6px;background:color-mix(in oklab,var(--bg) 82%,transparent);-webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px);font:700 12px/1 var(--m-font);letter-spacing:.14em;text-transform:uppercase;color:var(--quiet);white-space:nowrap;opacity:0;transition:opacity .2s ease}
.mrail.open .mrail-fl{opacity:.85}
.mrail-seg{--h:var(--text);flex:1 1 0;min-height:2px;border-radius:2px;background:color-mix(in oklab,var(--text) var(--mrail-off),transparent);transition:background-color .3s ease}
.mrail-seg.fl{margin-top:${FLOOR_GAP}px}.mrail-seg+.mrail-seg:not(.fl){margin-top:${ROOM_GAP}px}
.mrail-seg.st{background:color-mix(in oklab,var(--h) 80%,transparent)}
.mrail-glide{position:absolute;right:6px;width:3px;border-radius:2px;background:color-mix(in oklab,var(--gh,var(--text)) 85%,transparent);opacity:0;pointer-events:none;transition:top .38s cubic-bezier(.22,1,.36,1),height .38s cubic-bezier(.22,1,.36,1),opacity .3s ease,background-color .3s ease}
.mrail-glide.on{opacity:1}.mrail.open .mrail-glide,.mrail.pulling .mrail-glide{opacity:0}
/* The tip beside a finger resting on the closed rail. */
.mrail-tw{position:absolute;right:26px;top:0;pointer-events:none;will-change:transform}
.mrail-tip{display:flex;align-items:center;gap:8px;margin-top:-17px;padding:8px 12px 8px 10px;border-radius:12px;white-space:nowrap;font:600 12px/1.2 var(--m-font);color:var(--text);background:color-mix(in oklab,var(--surface) 94%,transparent);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);box-shadow:0 0 0 1px var(--line2),0 10px 28px rgba(0,0,0,.3);opacity:0;visibility:hidden;transform:translateX(10px) scale(.96);transform-origin:100% 50%;transition:opacity .18s ease,transform .26s var(--ease),visibility 0s .26s}
.mrail-tip.on{opacity:1;visibility:visible;transform:none;transition:opacity .18s ease,transform .26s var(--ease)}
.mrail-tip .tp-ar{position:relative;width:22px;height:4px;border-radius:2px;background:color-mix(in oklab,var(--text) 16%,transparent);overflow:hidden;flex:none}
.mrail-tip .tp-ar::after{content:'';position:absolute;inset:0;border-radius:2px;background:var(--text);transform-origin:100% 50%;transform:scaleX(var(--pull,0))}
.mrail-tip .tp-ch{font:700 14px/1 var(--m-font);color:var(--muted);flex:none}
.mrail-tip.nudge .tp-ch{animation:mrailnudge 1.1s var(--ease) infinite}
@keyframes mrailnudge{0%,100%{transform:none}45%{transform:translateX(-5px)}}
.mrail-tip .tp-sub{display:block;font-weight:500;font-size:12px;color:var(--muted);margin-top:2px}
.mrail.open .mrail-tw{visibility:hidden}
/* Open: the same notches, wider, held still; an invisible surface takes the finger. */
.mrail-pan{position:absolute;inset:0;display:none;touch-action:none;cursor:ns-resize}
.mrail.open{width:46px}
.mrail.edge.open .mrail-pan{display:block}.mrail.edge{cursor:pointer}.mrail.edge .mrail-track,.mrail.edge .mrail-glide{width:5px}
.mrail.edge.open{width:calc(var(--morph-rail-inset,0px) + 120px);background:linear-gradient(to left,var(--bg) 60%,transparent)}
.mrail.edge.open .mrail-track{width:18px;right:calc(var(--morph-rail-inset,0px) + 16px)}
.mrail.edge.open .mrail-fl{right:calc(var(--morph-rail-inset,0px) + 42px)}

/* The room being gone to, lit in place on the page. Morph's engine sets an
   inline opacity on every room, so the dimming has to say !important; a room
   clips its own edges, so the ring is drawn inside it. */
[data-board] section.sec .secbg{transition:box-shadow .35s var(--ease)}
[data-board] section.sec .sechead h2{transition:color .3s ease}
[data-board] section.sec .sechead h2 .secic{transition:opacity .3s ease,color .3s ease}
[data-board].mrail-dim section.sec{transition:opacity .3s var(--ease)}
[data-board].mrail-dim section.sec:not(.mrail-tgt){opacity:.5!important}
[data-board] section.sec.mrail-tgt .secbg{box-shadow:inset 0 0 0 1.5px color-mix(in oklab,var(--rh,var(--text)) 55%,transparent),inset 0 0 42px -6px color-mix(in oklab,var(--rh,var(--text)) 26%,transparent)!important}
[data-board] section.sec.mrail-tgt .sechead h2{color:color-mix(in oklab,var(--rh,var(--text)) 28%,var(--text))}
[data-board] section.sec.mrail-tgt .sechead h2 .secic{opacity:1!important;color:var(--rh,var(--text))!important}
@media (prefers-reduced-motion:reduce){.mrail-track,.mrail-seg,.mrail-tip,.mrail-pan,.mrail-row,[data-board] section.sec,[data-board] section.sec .secbg{transition:none!important}.mrail-tip .tp-ch{animation:none!important}}
`;

// What the rail needs from the page it is on: Morph's own page
// (`panelHost`) or a Home Assistant sections view (morph-view-layer.js).
//   root        the positioned box the rail is put in; a press in it closes it
//   scroller()  what scrolls (an element, or the window's stand-in)
//   rooms()     [{id, el, title, icon, floor, floorTitle, ents, rc, cases}],
//               in the page's own order
//   hidden()    true while the rail stays out of the way (Edit)
//   board()     what carries `mrail-dim` while a room is lit (may be null)
//   cover()     px of sticky header inside the scroller (default 0)
//   reduce()    reduced motion
//   still()     the page's own glide stops (Morph's engine)
//   hass        for each room's state colour
export function panelHost(P) {
  return {
    root: P.rootEl,
    scroller: () => P.rootEl.querySelector('.scroll'),
    get hass() { return P.hass; },
    hidden: () => !!P.s.edit,
    board: () => P.rootEl.querySelector('[data-board]'),
    reduce: () => !!(P.engine && P.engine.reduce && P.engine.reduce()),
    still: () => { if (P.engine) P.engine.sc = null; },
    cover() {
      let cover = 0; const sc = this.scroller();
      sc.querySelectorAll('[data-region]').forEach((r) => { const c = getComputedStyle(r); if (c.position === 'sticky' && r.offsetHeight) cover = Math.max(cover, r.offsetHeight + (parseFloat(c.top) || 0)); });
      return cover;
    },
    rooms() {
      const els = new Map();
      P.rootEl.querySelectorAll('[data-board] [data-sec]').forEach((s) => els.set(s.getAttribute('data-sec'), s));
      const fls = (P._floorsOrdered || []).map((F) => F.fl.title);
      const model = (P.engine && P.engine.model && P.engine.model.sections) || [];
      const out = [];
      model.forEach((ms) => {
        const s = els.get(ms.id);
        if (!s || SKIP.test(ms.id) || s.offsetParent === null || s.offsetHeight < 40) return;
        const sec = P.sectionById ? P.sectionById(ms.id) : null;
        if (!sec) return;
        let ents = [];
        try { ents = P.sectionEntities(sec).slice(); } catch (e) { /* none */ }
        let rc = '';
        try { rc = P.railColor ? P.railColor(ms.id) : ''; } catch (e) { /* plain */ }
        out.push({ id: ms.id, el: s, title: sec.title || '', icon: sec.icon || '', ents, rc, floor: ms.floor || 0, floorTitle: fls[ms.floor || 0] || '', cases: 0 });
      });
      return out;
    },
  };
}

const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export class Scrub {
  constructor(panel, host) {
    const h = (this.h = host || panelHost(panel));
    this.rooms = []; this.sig = ''; this.isOpen = false; this.cur = -1;
    const el = (this.el = document.createElement('div'));
    el.className = 'mrail'; el.setAttribute('aria-hidden', 'true');
    el.innerHTML = '<div class="mrail-track"></div><i class="mrail-glide"></i><div class="mrail-tw"><div class="mrail-tip"><span class="tp-ch">‹</span><span class="tp-tx"></span><span class="tp-ar"></span></div></div><div class="mrail-fls"></div><div class="mrail-pan"></div>';
    this.track = el.children[0]; this.glide = el.children[1]; this.tw = el.children[2]; this.tip = this.tw.firstChild;
    this.fls = el.children[3]; this.pan = el.children[4];
    if (getComputedStyle(h.root).position === 'static') h.root.style.position = 'relative';
    h.root.appendChild(el);
    this.sc = h.scroller();
    // The closed rail: a pull left opens it, up or down scrolls the page.
    this.track.parentNode.addEventListener('pointerdown', (e) => { if (!this.isOpen) this.press(e); });
    el.addEventListener('pointermove', (e) => this.drag(e));
    el.addEventListener('pointerup', (e) => this.lift(e));
    el.addEventListener('pointercancel', (e) => this.lift(e, true));
    // The open column.
    this.pan.addEventListener('pointerdown', (e) => this.panDown(e));
    this.pan.addEventListener('pointermove', (e) => this.panMove(e));
    this.pan.addEventListener('pointerup', (e) => this.panUp(e));
    this.pan.addEventListener('pointercancel', (e) => this.panUp(e, true));
    // Morph's own press handling (hold, tap outside) never sees the rail.
    ['pointerdown', 'pointerup', 'click'].forEach((t) => el.addEventListener(t, (e) => e.stopPropagation()));
    // A touch anywhere else closes it.
    this._outside = (e) => { if (this.isOpen && !el.contains(e.target)) this.close(); };
    h.root.addEventListener('pointerdown', this._outside, true);
    this._onScroll = () => this.onScroll();
    this.sc.addEventListener('scroll', this._onScroll, { passive: true });
    // Where the rail runs is CSS alone (SCRUB_CSS), never measured: inside
    // brAIn's shell a position read partway through the header's slide put
    // the rail far below the header and made it jump while the page
    // scrolled (#1850). Only the floor names are placed here, again
    // whenever the rail's height changes (the tab row hiding or coming
    // back, in step with the header's own slide).
    try { this._ro = new ResizeObserver(() => { if (this.rooms.length) this.layout(); }); this._ro.observe(el); } catch (e) { /* placed on the next refresh */ }
  }

  // Taken off the page (a Home Assistant view the rail was on went away).
  destroy() {
    this.unwait();
    try { this._ro && this._ro.disconnect(); } catch (e) { /* gone */ }
    try { this.h.root.removeEventListener('pointerdown', this._outside, true); } catch (e) { /* gone */ }
    cancelAnimationFrame(this._raf); cancelAnimationFrame(this._fling); this._raf = null; clearTimeout(this._floorT);
    try { this.sc.removeEventListener('scroll', this._onScroll); } catch (e) { /* gone */ }
    this.unlight(true);
    this.rooms = [];
    this.el.remove();
  }

  // ── The rooms ──────────────────────────────────────────────────────
  // In the dashboard's own order (floors, then rooms), never re-sorted by
  // where they happen to be on screen while the layout is moving.
  read() {
    let rooms = [];
    try { rooms = this.h.rooms() || []; } catch (e) { rooms = []; }
    rooms = rooms.map((r) => ({ ...r, hue: this.state(r) }));
    rooms.unshift({ id: '__top', el: null, top: true, title: 'Top', icon: 'mdi:arrow-collapse-up', hue: '', rc: '', floor: -99, floorTitle: '' });
    return rooms;
  }

  // A room's state: its notch colour.
  state(room) {
    const H = this.h.hass; if (!H) return '';
    let lit = 0; let open = 0;
    (room.ents || []).forEach((e) => {
      const st = H.states[e]; if (!st) return;
      const d = e.split('.')[0]; const dc = st.attributes.device_class;
      if (d === 'binary_sensor' && ['door', 'garage_door', 'window', 'opening'].includes(dc) && st.state === 'on') open += 1;
      if (d === 'cover' && dc === 'garage' && st.state === 'open') open += 1;
      if (d === 'light' && st.state === 'on' && !(st.attributes.entity_id || []).length && !/indicator|\bled\b/i.test(e + ' ' + (st.attributes.friendly_name || ''))) lit += 1;
    });
    return open || room.cases ? 'var(--rose)' : lit ? 'var(--amber)' : '';
  }

  // Morph's panel calls paint() on scroll and after a render.
  paint() { clearTimeout(this._paintT); this._paintT = setTimeout(() => this.refresh(), 160); }

  refresh() {
    const hide = this.h.hidden();
    this.el.style.display = hide ? 'none' : '';
    this.edge = !!getComputedStyle(this.el).getPropertyValue('--morph-rail-inset').trim();
    this.el.classList.toggle('edge', this.edge);
    if (hide) { if (this.isOpen) this.close(true); return; }
    const rooms = this.read();
    const sig = rooms.map((r) => r.id + ':' + r.floor).join('|');
    // The column is never rebuilt while it is open: it holds still.
    if (this.isOpen && sig === this.sig) { this.rooms.forEach((r, i) => { if (rooms[i]) { r.el = rooms[i].el; r.hue = rooms[i].hue; } }); this.paintState(); return; }
    this.rooms = rooms;
    if (sig !== this.sig) {
      this.sig = sig;
      this.track.innerHTML = rooms.map((r, i) => `<div class="mrail-seg${i && r.floor !== rooms[i - 1].floor ? ' fl' : ''}"></div>`).join('');
      [...this.track.children].forEach((seg, i) => { if (rooms[i] && rooms[i].rc) seg.style.setProperty('--rc', rooms[i].rc); });
      this.fls.innerHTML = rooms.map((r, i) => (r.floorTitle && (!i || r.floor !== rooms[i - 1].floor) ? `<span class="mrail-fl" data-i="${i}">${esc(r.floorTitle)}</span>` : '')).join('');
      this.layout();
    }
    this.paintState();
    this.onScroll();
  }

  paintState() {
    [...this.track.children].forEach((seg, i) => { const h = this.rooms[i] && this.rooms[i].hue; seg.classList.toggle('st', !!h); if (h) seg.style.setProperty('--h', h); else seg.style.removeProperty('--h'); });
  }

  // The floor names sit just above their first notch, placed once per
  // layout: nothing moves while the rail is open.
  layout() {
    const segs = this.track.children; const t0 = this.el.getBoundingClientRect().top;
    [...this.fls.children].forEach((f) => { const sg = segs[Number(f.dataset.i)]; if (sg) f.style.top = (sg.getBoundingClientRect().top - t0 - 1).toFixed(1) + 'px'; });
  }

  // The notch under a y on the screen; across a gap, the nearer one.
  rowAt(clientY) {
    const segs = [...this.track.children];
    for (let i = 0; i < segs.length; i++) {
      const r = segs[i].getBoundingClientRect();
      const next = segs[i + 1] && segs[i + 1].getBoundingClientRect();
      if (clientY < (next ? (r.bottom + next.top) / 2 : Infinity)) return i;
    }
    return segs.length - 1;
  }

  // The room in view: the bright notch while closed, the marked row while open.
  inView() {
    const line = this.sc.getBoundingClientRect().top + this.sc.clientHeight * 0.3;
    let k = 0; this.rooms.forEach((r, i) => { if (r.el && r.el.getBoundingClientRect().top <= line) k = i; });
    return k;
  }

  // The room in view is the bright notch. The rail itself looks the same
  // whether or not the page is moving: it used to brighten while scrolling
  // and fade after, which read as the rail jumping (#1900).
  onScroll() {
    if (!this.rooms.length) return;
    const k = this.inView();
    if (this.isOpen) {
      if (k !== this._here) { this._here = k; [...this.track.children].forEach((sg, i) => sg.classList.toggle('here', i === k)); }
      return;
    }
    const seg = this.track.children[k];
    if (seg && seg.offsetHeight) {
      this.glide.style.top = (this.track.offsetTop + seg.offsetTop) + 'px'; this.glide.style.height = seg.offsetHeight + 'px';
      const h = this.rooms[k] && this.rooms[k].hue; if (h) this.glide.style.setProperty('--gh', h); else this.glide.style.removeProperty('--gh');
      this.glide.classList.add('on');
    }
  }

  // ── Closed: the pull that opens it ─────────────────────────────────
  press(e) {
    if (e.button != null && e.button !== 0) return;
    try { this.el.setPointerCapture(e.pointerId); } catch (er) { /* fine */ }
    cancelAnimationFrame(this._fling); this._fling = null;
    this.g = { x: e.clientX, y: e.clientY, mode: 'wait', lastY: e.clientY, lastT: performance.now(), v: 0, notch: 0 };
    this.placeTip(e.clientY);
    clearTimeout(this._tipT); clearTimeout(this._restT);
    this._restT = setTimeout(() => { if (this.g && this.g.mode === 'wait' && !this.edge) this.showTip('Swipe left to open the rooms', true); }, 220);
  }

  drag(e) {
    const g = this.g; if (!g) return;
    e.preventDefault();
    // Open: the same finger goes room to room.
    if (g.mode === 'scrub') { this.thumbY = e.clientY; this.goTo(this.rowAt(e.clientY), false); return; }
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (g.mode === 'wait') {
      if (Math.abs(dy) > SLOP && Math.abs(dy) > Math.abs(dx) * 1.2) { g.mode = 'pass'; this.hideTip(); this.setPull(0); clearTimeout(this._restT); }
      else if (dx < -2) { g.mode = 'pull'; clearTimeout(this._restT); }
    }
    if (g.mode === 'pull') {
      const f = Math.max(0, Math.min(1, -dx / ARM));
      const notch = Math.floor(f * 3);
      if (notch > g.notch && notch < 3) haptic('selection');
      g.notch = Math.max(g.notch, notch);
      this.setPull(f, Math.min(-dx, ARM) + Math.max(0, -dx - ARM) * STRETCH);
      this.placeTip(e.clientY);
      this.showTip(f < 1 ? 'Keep swiping left' : 'Open', false);
      if (f >= 1) { g.mode = 'scrub'; this.thumbY = e.clientY; this.open(); this.goTo(this.rowAt(e.clientY), false); return; }
      if (Math.abs(dy) > SLOP * 2 && Math.abs(dy) > -dx * 2) { g.mode = 'pass'; this.hideTip(); this.setPull(0); }
    }
    if (g.mode === 'pass') {
      const now = performance.now(); const d = e.clientY - g.lastY;
      const dt = Math.max(1, now - g.lastT);
      g.v = 0.8 * (d / dt) + 0.2 * g.v; g.lastY = e.clientY; g.lastT = now;
      this.h.still();
      this.sc.scrollTop -= d;
    }
  }

  lift(e, cancelled) {
    const g = this.g; this.g = null;
    clearTimeout(this._restT); this.setPull(0);
    if (!g) return;
    if (this.edge && g.mode === 'wait' && !cancelled) { this.wait(); return; }
    // Letting go lands on the room under the finger and closes the rail;
    // the glide finishes on its own.
    if (g.mode === 'scrub') { this.close(); return; }
    if (g.mode === 'pass') { if (!cancelled && performance.now() - g.lastT < 80) this.fling(-g.v * 16); return; }
    if (cancelled) { this.hideTip(); return; }
    this.placeTip(g.y);
    this.showTip(g.mode === 'pull' ? 'A little further left' : 'Swipe left to open the rooms', true, 'then slide to a room and let go');
    haptic('selection');
    this._tipT = setTimeout(() => this.hideTip(), 2200);
  }

  fling(v) {
    let last = performance.now();
    const step = (now) => {
      const dt = Math.min(32, now - last); last = now;
      v *= Math.pow(0.95, dt / 16.7);
      const before = this.sc.scrollTop; this.sc.scrollTop += v * dt / 16.7;
      if (Math.abs(v) < 0.3 || this.sc.scrollTop === before) { this._fling = null; return; }
      this._fling = requestAnimationFrame(step);
    };
    if (Math.abs(v) > 1) this._fling = requestAnimationFrame(step);
  }

  setPull(f, px = f * ARM) {
    this.el.style.setProperty('--pull', f.toFixed(3));
    this.el.style.setProperty('--px', (-px).toFixed(1) + 'px');
    this.el.classList.toggle('pulling', f > 0);
  }

  placeTip(clientY) {
    const er = this.el.getBoundingClientRect();
    this.tw.style.transform = `translate3d(0,${Math.max(24, Math.min(er.height - 24, clientY - er.top)).toFixed(1)}px,0)`;
  }

  showTip(text, nudge, sub) {
    clearTimeout(this._tipT);
    const tx = this.tip.querySelector('.tp-tx');
    const html = esc(text) + (sub ? `<span class="tp-sub">${esc(sub)}</span>` : '');
    if (tx.innerHTML !== html) tx.innerHTML = html;
    this.tip.classList.toggle('nudge', !!nudge);
    this.tip.classList.add('on');
  }

  hideTip() { clearTimeout(this._tipT); this.tip.classList.remove('on', 'nudge'); }

  // Opened by a tap, with no finger on it. A touch beside it only puts it
  // away: it must not also press the card that was under it.
  wait() {
    this.open();
    if (!this.isOpen) return;
    this._beside = (e) => {
      if (e.type === 'pointerdown') {
        if (e.composedPath().includes(this.el)) return;
        this._eat = true;
        this.close();
      } else if (!this._eat) return;
      e.stopImmediatePropagation(); e.preventDefault();
      if (e.type === 'click') this.unwait();
    };
    ['pointerdown', 'pointerup', 'click'].forEach((t) => window.addEventListener(t, this._beside, true));
    this._waitT = setTimeout(() => this.close(true), WAIT_MS);
  }

  unwait() {
    clearTimeout(this._waitT); clearTimeout(this._eatT);
    if (this._beside) ['pointerdown', 'pointerup', 'click'].forEach((t) => window.removeEventListener(t, this._beside, true));
    this._beside = null; this._eat = false;
  }

  // ── Open ───────────────────────────────────────────────────────────
  open() {
    this.hideTip(); this.setPull(0);
    this.refresh();
    if (this.rooms.length < 2) return;
    this.isOpen = true; this._here = -1;
    this.el.classList.add('open');
    this.el.style.setProperty('--cx', '0px');
    requestAnimationFrame(() => { this.layout(); this.onScroll(); });
    haptic('heavy');
    this.cur = -1;
  }

  close(quiet) {
    if (!this.isOpen) return;
    this.isOpen = false; this.pg = null;
    clearTimeout(this._waitT);
    if (this._eat) this._eatT = setTimeout(() => this.unwait(), 600); else this.unwait();   // the rest of that touch
    this.el.classList.remove('open', 'closing');
    this.el.style.setProperty('--cx', '0px');
    [...this.track.children].forEach((sg) => sg.classList.remove('cur', 'here'));
    this.cur = -1;
    this.unlight();
    if (!quiet) haptic('light');
    this.onScroll();
  }

  panDown(e) {
    if (!this.isOpen) return;
    e.preventDefault();
    clearTimeout(this._waitT);
    try { this.pan.setPointerCapture(e.pointerId); } catch (er) { /* fine */ }
    this.pg = { x: e.clientX, y: e.clientY, t: performance.now(), mode: 'wait', start: this.rowAt(e.clientY) };
  }

  panMove(e) {
    const g = this.pg; if (!g || !this.isOpen) return;
    e.preventDefault();
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (g.mode === 'wait') {
      if (dx > TAP_PX && dx > Math.abs(dy) * 1.2) { g.mode = 'shut'; this.el.classList.add('closing'); }
      else if (Math.abs(dy) > TAP_PX / 2) g.mode = 'sweep';
    }
    if (g.mode === 'shut') {
      // The panel follows the finger out; far enough, it is gone.
      this.el.style.setProperty('--cx', Math.min(24, Math.max(0, dx) * 0.5).toFixed(1) + 'px');
      return;
    }
    if (g.mode === 'sweep') { this.thumbY = e.clientY; this.goTo(this.rowAt(e.clientY), false); }
  }

  panUp(e, cancelled) {
    const g = this.pg; this.pg = null; if (!g || !this.isOpen) return;
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (g.mode === 'shut') {
      this.el.classList.remove('closing');
      if (!cancelled && dx > CLOSE_PX) this.close();
      else { this.el.style.setProperty('--cx', '0px'); this._waitT = setTimeout(() => this.close(true), WAIT_MS); }
      return;
    }
    if (cancelled) { this.close(); return; }
    if (g.mode === 'sweep') { this.close(); return; }
    if (g.mode === 'wait' && Math.abs(dx) < TAP_PX && Math.abs(dy) < TAP_PX && performance.now() - g.t < TAP_MS * 2) {
      // A tap: go there, and close once the page is on its way.
      this.goTo(this.rowAt(e.clientY), true);
      setTimeout(() => this.close(true), 120);
      haptic('light');
    } else this._waitT = setTimeout(() => this.close(true), WAIT_MS);
  }

  goTo(k, tapped) {
    if (k == null || k < 0 || k >= this.rooms.length) return;
    if (k !== this.cur) {
      const prev = this.cur; this.cur = k;
      const room = this.rooms[k];
      // The first room is the open clunk itself; after that a firm click
      // per room, the strongest Home Assistant's haptic event has (#1847:
      // the selection tick was too faint to feel), and a second one right
      // after it on a new floor.
      // A floor's second click still waiting gives way to the next room's.
      clearTimeout(this._floorT);
      if (!tapped && prev >= 0) {
        haptic('heavy', RAIL_GAP);
        if (this.rooms[prev].floor !== room.floor) this._floorT = setTimeout(() => haptic('heavy', RAIL_GAP), 70);
      }
      // Where the finger crossed onto this room is where its title is
      // aimed, until the next room: moving within a room never moves the
      // page, so it steps once per notch (#1847).
      this._thumb = this.thumbY;
      [...this.track.children].forEach((sg, i) => sg.classList.toggle('cur', i === k));
      this.light(room);
    }
    const room = this.rooms[k];
    this.targetEl = room.el; this.targetTop = !!room.top;
    this.spring();
  }

  // The room being gone to, lit in place; the rest dimmed while it is open.
  light(room) {
    clearTimeout(this._litT);
    const board = this.h.board();
    if (this._litEl && (!room || this._litEl !== room.el)) this._litEl.classList.remove('mrail-tgt');
    if (board) board.classList.toggle('mrail-dim', !!(room && room.el));
    this._litEl = room && room.el ? room.el : null;
    if (!this._litEl) return;
    if (room.rc) room.el.style.setProperty('--rh', room.rc); else room.el.style.removeProperty('--rh');
    room.el.classList.add('mrail-tgt');
  }

  // Closing: the others come back at once, the lit room fades a moment later.
  unlight(now) {
    const board = this.h.board();
    if (board) board.classList.remove('mrail-dim');
    clearTimeout(this._litT);
    const off = () => { if (this._litEl) this._litEl.classList.remove('mrail-tgt'); this._litEl = null; };
    if (now === true) off(); else this._litT = setTimeout(off, 900);
  }

  // True while the rail is moving the page: open, or its glide still
  // landing after the finger lifted. brAIn's header holds still meanwhile.
  steering() { return this.isOpen || !!this._raf; }

  // ── The page's glide ───────────────────────────────────────────────
  // Read fresh each frame, so a room that resizes while the page moves is
  // still landed on exactly.
  targetY() {
    if (this.targetTop) return 0;
    const el = this.targetEl; if (!el || !el.isConnected) return this.pos;
    let cover = 0;
    try { cover = this.h.cover ? this.h.cover() : 0; } catch (e) { cover = 0; }
    // The room's title lines up with the thumb (house change, 29 Oct 2026:
    // "the card isn't where my thumb is, it's staying at the top of the
    // window"), held a little in from the top and bottom of the window so the
    // room stays readable when the thumb is near an edge.
    const scTop = this.sc.getBoundingClientRect().top;
    let anchor = cover + 12;
    if (this._thumb != null) anchor = Math.max(cover + 12, Math.min(this.sc.clientHeight - 160, this._thumb - scTop - HEAD));
    const y = el.getBoundingClientRect().top - scTop + this.sc.scrollTop - anchor;
    return Math.max(0, Math.min(this.sc.scrollHeight - this.sc.clientHeight, y));
  }

  spring() {
    if (this._raf) return;
    this.pos = this.sc.scrollTop; this.vel = this.vel || 0;
    let last = performance.now();
    const reduce = this.h.reduce();
    const step = (now) => {
      // Real time, in small steps: a dropped frame never slows the glide down.
      let dt = Math.min(0.12, (now - last) / 1000); last = now;
      const t = this.targetY();
      if (reduce) { this.pos = t; this.vel = 0; }
      else {
        const c = 2 * ZETA * Math.sqrt(K);
        while (dt > 0) { const h = Math.min(0.008, dt); dt -= h; this.vel += (K * (t - this.pos) - c * this.vel) * h; this.pos += this.vel * h; }
      }
      this.h.still();
      this.sc.scrollTop = this.pos;
      if (Math.abs(t - this.pos) < 0.5 && Math.abs(this.vel) < 5) { this.sc.scrollTop = this.pos = t; this.vel = 0; this._raf = null; if (!this.isOpen) { this.thumbY = null; this._thumb = null; } return; }
      this._raf = requestAnimationFrame(step);
    };
    this._raf = requestAnimationFrame(step);
  }
}
