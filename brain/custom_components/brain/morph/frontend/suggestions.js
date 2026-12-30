// What Morph asks on the page it would change: its layout-only suggestions
// (a move or a restyle is about how this page looks, not about the house),
// one repair of the cards a phone draws badly (cardrepair.note), and which
// of two household rules holds when nobody could follow both. None sits in
// brAIn's Findings or Needs you; the rest of Morph's suggestions are brAIn's
// cases. The presses are morph-panel's `sug` acts.
import { esc, mix } from './util.js';
import { orderHtml } from './cases.js';

const SHOWN = 3;
const WHO = { you: 'One of your own.', tell: 'brAIn wrote it for a change you asked for.', learned: 'brAIn learned it from how the dashboard is used.' };

const button = (g, v, word, cls = '', more = '') => `<button type="button" class="wd${cls}" data-act="sug" data-v="${v}" data-id="${esc(g.id)}"${more}>${word}</button>`;

// 16px throughout (the text floor): `.note`'s own sizes are smaller.
const note = (lead, body, acts) => `<div class="note" style="margin-bottom:12px;font-size:16px;line-height:1.45;background:${mix('var(--violet)', 7)};box-shadow:inset 0 0 0 1px ${mix('var(--violet)', 22)}"><span style="color:var(--violet);font-weight:700">${lead}</span>${body}<div class="acts">${acts}</div></div>`;

// Both rules whole, each with its own press; keeping both is an answer too.
function rulesNote(g) {
  const rule = (r, i) => `<div style="min-width:0;overflow-wrap:anywhere"><b>“${esc(r.text)}”</b> <span style="color:var(--quiet)">${WHO[r.source] || ''}</span><div class="acts">${button(g, 'keep', 'Keep this one', ' strong', ` data-rule="${i}"`)}</div></div>`;
  return note('Two rules for this dashboard cannot both be followed. Which one holds?', g.rules.map(rule).join(''),
    button(g, 'no', 'Keep both') + button(g, 'not_now', 'Not now'));
}

// `busy`: the presses still on their way; `no`: the one whose No is asking why.
// A rule question goes first: every change made meanwhile is told both. What
// is drawn wrong goes before what could be nicer.
export function suggestionNotes(list, busy, no) {
  const open = (list || []).filter((g) => g && (g.layout || g.repair) && g.status === 'open' && !busy[g.id]);
  const rank = (g) => (g.rules ? 0 : g.repair ? 1 : 2);
  return open.sort((a, b) => rank(a) - rank(b)).slice(0, SHOWN).map((g) => {
    if (g.rules) return rulesNote(g);
    const acts = no === g.id
      ? `<input class="fld" type="text" data-keep="sugno" placeholder="Why not? (optional, it teaches Morph)" aria-label="Why not">${button(g, 'no', "Don't suggest it again", ' strong')}<button type="button" class="wd" data-act="sug-cancel">Cancel</button>`
      : `${button(g, 'do', 'Do it', ' strong')}${button(g, 'not_now', 'Not now')}<button type="button" class="wd" data-act="sug-no" data-id="${esc(g.id)}">No</button>`;
    return note(g.repair ? 'brAIn can repair this' : 'Morph suggests a layout change', `<b>${esc(g.claim || g.title)}</b>${g.why ? `<span style="color:var(--quiet)">${esc(g.why)}</span>` : ''}${orderHtml(g.order)}`, acts);
  }).join('');
}

export const sugSaid = (v, rules) => (v === 'do' ? 'Handed to brAIn.' : v === 'keep' ? 'Kept. The other rule is gone.' : v !== 'no' ? 'Later, then.' : rules ? 'Both rules stay.' : 'Morph will not suggest that again.');
