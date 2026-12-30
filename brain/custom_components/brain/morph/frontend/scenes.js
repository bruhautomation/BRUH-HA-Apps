// The scenes a house can press, one rule for the four places that draw them:
// a scenes card (cards.js, and on a Home Assistant dashboard through
// morph-cards.js), a room's and a floor's title row and the house-wide row
// (morph-panel.js).
//
// A card's `options` say how: `names` (a scene's own word), `variant`
// (`chips` or `rows`) and `groups` ({label, entities}). Without them a list
// is one segmented control (`segmented`); the house-wide row is words.

import { esc, domainOf, own, friendly, shortName, changedAt, sceneSets, UNAVAILABLE } from './util.js';

// Scene words without the prefix they all share: "Den - Bright", "Den - Dim"
// read Bright, Dim. Scenes from different areas (a house-wide row) keep their
// whole names, since there the prefix is what tells them apart.
export function sceneWords(names) {
  const parts = names.map((n) => /^(.+?)\s+[-–]\s+(.+)$/.exec(String(n)));
  const p0 = parts[0] && parts[0][1].toLowerCase();
  const shared = parts.length > 0 && parts.every((m) => m && m[1].toLowerCase() === p0);
  return names.map((n, i) => (shared ? parts[i][2] : n));
}
// A title row's words: the room's own name never repeats in its scenes
// ("Downstairs - Bright", or "Kitchen Bright" in the Kitchen, reads Bright),
// the tiles' rule, and a scene on its own reads without whatever is before
// its dash ("Den - Bright" → "Bright") (house change).
export function rowWords(hass, ids, title) {
  const full = (e) => { const n = friendly(hass, e); return title ? shortName(n, title) : n; };
  if (ids.length !== 1) return sceneWords(ids.map(full));
  const w = sceneWords([full(ids[0])])[0];
  if (w !== full(ids[0])) return [w];
  const n = friendly(hass, ids[0]); const r = n.replace(/^.*?\s[-–—]\s+/, '').trim();
  return [r ? r[0].toUpperCase() + r.slice(1) : n];
}
// The scene a row shows as current, one rule for a scenes card, a room's
// and a floor's title-row scenes and the house-wide row: the one applied
// last (a scene's state is when it was applied) within 12 hours, while its
// lights are still as it set them. A lamp that is not answering says nothing
// either way, and with nothing left to go by no scene is current.
//
// What a scene sets is known for Home Assistant's own (`sceneSets`): every
// light, switch and fan of it is on or off as it says, at the brightness it
// says give or take SCENE_DIM (a lamp rounds what it is sent). For any other
// scene only the lights' own times can say: one that changed after the scene
// had settled is somebody's doing. A lamp may take SCENE_SETTLE_MS to fade
// out; one that comes ON is there at once, so later than SCENE_ON_MS is not
// the scene's.
const SCENE_SETTLE_MS = 15000;
const SCENE_ON_MS = 3000;
const SCENE_DIM = 13; // of 255
const SCENE_SETS = new Set(['light', 'switch', 'fan']);
function sceneHolds(hass, st, at) {
  const sets = sceneSets(st.entity_id);
  const ids = sets ? Object.keys(sets) : [].concat((st.attributes || {}).entity_id || []);
  const lit = ids.filter((e) => SCENE_SETS.has(domainOf(e))).map((e) => hass.states[e]).filter((x) => x && !UNAVAILABLE.includes(x.state));
  if (!lit.length) return false;
  if (sets) {
    return lit.every((x) => {
      const [state, dim] = sets[x.entity_id]; const now = (x.attributes || {}).brightness;
      return x.state === state && (state !== 'on' || dim == null || now == null || Math.abs(now - dim) <= SCENE_DIM);
    });
  }
  return lit.every((x) => { const t = changedAt(x); return !!t && t <= at + (x.state === 'off' ? SCENE_SETTLE_MS : SCENE_ON_MS); });
}
export function currentScene(hass, ids) {
  let best = null, bt = 0;
  (ids || []).forEach((e) => { const st = hass.states[e]; const t = st ? Date.parse(st.state) : 0; if (t > bt) { bt = t; best = e; } });
  if (!best || Date.now() - bt > 12 * 3600000) return null;
  return sceneHolds(hass, hass.states[best], bt) ? best : null;
}

const VARIANTS = ['chips', 'rows'];
const listOf = (v) => (Array.isArray(v) ? v : v ? [v] : []);
const idOf = (r) => String((r && typeof r === 'object' ? r.entity : r) || '');

// A scenes card (or anything with its `entities` and `options`) as what is
// drawn: every scene once in `ids`, the word the house gave one in `names`,
// and `sets`, a list each. A scene under no heading comes first, on its own;
// one only a group names is drawn there.
export function sceneView(card) {
  const o = (card && card.options) || {};
  const names = new Map(); const ids = [];
  const take = (rows) => listOf(rows).map((r) => {
    const e = idOf(r); if (!e) return '';
    if (!ids.includes(e)) ids.push(e);
    if (r && r.name) names.set(e, String(r.name));
    return e;
  }).filter(Boolean);
  const listed = take(card && card.entities);
  const groups = listOf(o.groups).filter((g) => g && typeof g === 'object')
    .map((g) => ({ label: String(g.label || '').trim(), ids: take(g.entities) })).filter((g) => g.label && g.ids.length);
  const rest = [...listed, ...ids.filter((e) => !listed.includes(e))].filter((e) => !groups.some((g) => g.ids.includes(e)));
  ids.forEach((e) => { const w = own(o.names, e); if (w) names.set(e, String(w)); });
  return { ids, names, variant: VARIANTS.includes(o.variant) ? o.variant : '', sets: rest.length || !groups.length ? [{ label: '', ids: rest }, ...groups] : groups };
}
// Whether it is one plain list, drawn as each place always drew it.
export const isPlain = (view) => !view.variant && view.sets.length === 1 && !view.sets[0].label;

// A list that asked for no variant, everywhere: one segmented control. `cls`,
// `attrs` and `thumb` are the page's own (its floor heading, the card it is,
// the highlight that glides).
export const segmented = (buttons, n, who, { cls = '', attrs = '', style = '', thumb = '' } = {}) => `<span class="secscenes${n > 4 ? ' many' : ''}${cls}"${attrs} role="group" aria-label="${esc(who)}" style="--n:${n}${style}">${thumb}${buttons}</span>`;

// The markup. `words` are the place's own for `view.ids`, for a scene the
// house gave no name; `plain(buttons, set)` is how the place draws a list
// that asked for no variant; `ctl` marks a button inside a tile, and `attrs`
// go on what holds the sets.
export function drawScenes(hass, view, words, plain, attrs = ' class="scset"', ctl = '') {
  const cur = currentScene(hass, view.ids);
  const said = new Map(view.ids.map((e, i) => [e, view.names.get(e) || words[i]]));
  const drawn = view.sets.map((s) => {
    const buttons = s.ids.map((e) => `<button type="button" class="wd"${ctl} data-act="scene" data-v="${esc(e)}" aria-pressed="${cur === e}">${esc(said.get(e))}</button>`).join('');
    const body = view.variant ? `<div class="sc${view.variant}">${buttons}</div>` : plain(buttons, s);
    return s.label ? `<div class="scgroup" role="group" aria-label="${esc(s.label)}"><span class="label" aria-hidden="true">${esc(s.label)}</span>${body}</div>` : body;
  });
  return isPlain(view) ? drawn[0] : `<div${attrs}>${drawn.join('')}</div>`;
}
