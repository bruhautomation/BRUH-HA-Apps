// A card Morph did not draw, with nothing in it. At rest a card of no height
// (a conditional or alert card whose condition is false) is a card that is
// gone: nobody can find it, hold it or ask about it. One that has its height
// and nothing in it, most of all under a card that was just opened, is an
// empty box. Either says so in one quiet line (#678).
//
// The line is a guess about somebody else's card, so it only ever adds: it
// waits until the card has settled, anything that cannot be seen into counts
// as drawn, and it goes as soon as the card draws something.

const SETTLE = 5000; // nothing drawn for this long
const LONG = 60000; // still loading after this long is said too
const _seen = new WeakMap(); // the card: when it last drew, or since when it is blank

const NOTHING = 'Nothing to show right now';
const MEDIA = ['canvas', 'video', 'audio', 'iframe', 'object', 'embed', 'input', 'textarea', 'select', 'button', 'progress', 'meter', 'hr'];
const SHAPES = 'path,rect,circle,ellipse,line,polyline,polygon,text,image,use,foreignObject';
const UNSEEN = ['style', 'script', 'template', 'link', 'meta', 'title'];
const boxed = (n) => n.getClientRects().length > 0 && n.getBoundingClientRect().height > 0;
const area = (n) => { const r = n.getBoundingClientRect(); return r.width * r.height; };
const see = (colour) => colour !== 'transparent' && !/[,/]\s*0\)$/.test(colour);

// Does this box put ink on the page: a picture, or a colour, edge or shadow
// on something clearly smaller than the card (which has a surface of its own)?
function inked(cs, size, whole) {
  if (!size || cs.opacity === '0') return false;
  if (cs.backgroundImage !== 'none') return true;
  const edge = ['Top', 'Right', 'Bottom', 'Left'].some((s) => parseFloat(cs[`border${s}Width`]) > 0 && see(cs[`border${s}Color`]));
  return size < whole * 0.6 && (see(cs.backgroundColor) || edge || cs.boxShadow !== 'none');
}

// 'drawn', 'loading' or '' for a node and everything in it, open shadow roots
// included. `at` has the card's size, a budget, and the roots met on the way.
function look(n, at) {
  if (n.nodeType === 3) return n.data.trim() ? 'drawn' : '';
  if (n.nodeType !== 1 || UNSEEN.includes(n.localName)) return '';
  if ((at.left -= 1) < 0) return 'drawn';
  const cs = getComputedStyle(n);
  if (cs.display === 'none') return '';
  const shown = cs.visibility === 'visible';
  if (shown && MEDIA.includes(n.localName) && boxed(n)) return 'drawn';
  if (shown && n.localName === 'img') {
    if (!n.naturalWidth) return !n.complete ? 'loading' : n.getAttribute('alt') === '' ? '' : 'drawn'; // a broken picture shows its own mark
    if (boxed(n)) return 'drawn';
  }
  if (n.localName === 'svg') return shown && boxed(n) && n.querySelector(SHAPES) ? 'drawn' : '';
  if (shown) {
    // An `ha-card` is a surface, whatever the theme paints it with.
    if (n.localName !== 'ha-card' && inked(cs, area(n), at.whole)) return 'drawn';
    for (const p of ['::before', '::after']) {
      const ps = getComputedStyle(n, p);
      if (['none', 'normal'].includes(ps.content)) continue;
      if (ps.content !== '""' || inked(ps, parseFloat(ps.width) * parseFloat(ps.height), at.whole)) return 'drawn';
    }
  }
  const root = n.shadowRoot;
  if (root) at.roots.push(root);
  const kids = [...(root || (n.localName === 'slot' && n.assignedNodes().length ? { childNodes: n.assignedNodes() } : n)).childNodes].filter((k) => shown || k.nodeType === 1);
  const made = n.matches(':defined');
  // A finished element with no open root and nothing in it may draw where nobody can look.
  if (made && !root && n.localName.includes('-') && !kids.length && boxed(n)) return 'drawn';
  let says = !made || n.getAttribute('aria-busy') === 'true' ? 'loading' : '';
  for (const k of kids) {
    const s = look(k, at);
    if (s === 'drawn') return s;
    says = says || s;
  }
  return says;
}

// Is a question to Home Assistant still waiting for its answer? A
// subscription (it has a callback) stays in the list for good.
function asking(hass) {
  if (!hass || hass.connected === false) return true;
  const c = hass.connection && hass.connection.commands;
  return !!c && typeof c.values === 'function' && [...c.values()].some((q) => q && !q.callback);
}

function say(slot, el, text, over) {
  let line = slot.querySelector(':scope > .llnone');
  if (!text) { if (line) line.remove(); return; }
  if (!line) { line = document.createElement('span'); line.appendChild(document.createElement('i')); slot.appendChild(line); }
  if (line.textContent !== text) line.firstChild.textContent = text;
  line.className = over ? 'llnone over' : 'llnone';
  // In the middle of the empty box, taking no room of its own, on Morph's own
  // ground: a card's surface may be any colour in any theme.
  line.style.cssText = '';
  const h = over ? el.offsetHeight : 0; const t = line.offsetHeight; const up = Math.round((h + t) / 2);
  if (h > t * 2) line.style.cssText = `margin-top:${-up}px;padding-bottom:${up - t + 8}px`;
}

// Called whenever a hosted card is drawn, given `hass` or resized; while it is
// blank it is looked at again by itself.
export function quietLine(slot, el, hass) {
  if (!slot || !el || !slot.isConnected || el.parentNode !== slot) return;
  const now = Date.now(); let was = _seen.get(el) || {};
  const settled = (text, s = {}) => { clearTimeout(was.timer); if (was.watch) was.watch.disconnect(); was = s; _seen.set(el, s); say(slot, el, text); };
  // Folded away, or opened anew: it starts over.
  if (!slot.getClientRects().length) { settled(''); return; }
  if (was.slot && was.slot !== slot) settled('');
  const opened = slot.matches('.mcdetail,[data-ll$=":detail"]');
  const kids = [...el.children, ...(el.shadowRoot ? el.shadowRoot.children : [])];
  if (!opened && !boxed(el) && !kids.some(boxed)) { settled(NOTHING); return; }
  if (was.drew && now - was.drew < 3000) return;
  const at = { whole: area(el), left: 600, roots: [] };
  const v = look(el, at);
  if (v === 'drawn') { settled('', { drew: now }); return; }
  const s = { slot, since: now, said: '', ...was, drew: 0 };
  if (v === 'loading') {
    if (s.said === NOTHING) s.since = now;
    s.calm = 0; s.said = now - s.since >= LONG ? 'Still loading' : '';
  } else if (s.said !== NOTHING) {
    // Nothing in it says it is waiting, but an answer on its way may fill it.
    s.calm = asking(hass) && now - s.since < LONG ? 0 : s.calm || now;
    s.said = s.calm && now - s.calm >= 900 && now - s.since >= SETTLE ? NOTHING : '';
  }
  say(slot, el, s.said, true);
  const again = () => quietLine(slot, el, hass);
  s.watch = s.watch || new MutationObserver(again);
  [el, ...at.roots].forEach((r) => s.watch.observe(r, { childList: true, subtree: true, characterData: true }));
  clearTimeout(s.timer); s.timer = setTimeout(again, s.said ? 5000 : 1000);
  _seen.set(el, s);
}
