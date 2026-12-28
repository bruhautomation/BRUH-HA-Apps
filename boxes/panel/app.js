/* Boxes: the page. The app holds the boxes and every rule about them; the page
   draws what /api/state answers and asks /api/act for each change. */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const main = $('#main');
const dialog = $('#dialog');
const pop = $('#pop');
const toasts = $('#toasts');

let S = null;          // the last state answered
let drag = null;       // what is being dragged
let sliding = null;    // the progress slider that is held
let heldAt = '';       // and what it said when it was taken hold of
let picked = null;     // the ids selected, while several are being selected
let lastPick = null;   // where a Shift click starts from

const store = {
  get: (key, other) => { try { return JSON.parse(localStorage.getItem('boxes.' + key)) ?? other; } catch { return other; } },
  set: (key, value) => { try { localStorage.setItem('boxes.' + key, JSON.stringify(value)); } catch { /* private window */ } },
};
const ui = {
  tab: store.get('tab', 'list'), group: store.get('group', 'date'), sort: store.get('sort', 'own'), show: store.get('show', 'open'),
  folds: store.get('folds', {}), view: store.get('view', false), theme: store.get('theme', 'auto'),
  measure: store.get('measure', 'boxes'), search: '', label: null, month: null, day: null,
};
const keep = (key, value) => { ui[key] = value; store.set(key, value); };

/* -- icons: 24 by 24, drawn with one stroke ---------------------------------- */
const ICONS = {
  list: 'M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01', calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4', chart: 'M5 20V11M12 20V4M19 20v-6',
  plus: 'M12 5v14M5 12h14', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5', raise: 'M12 19V6M6 12l6-6 6 6', undo: 'M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3', redo: 'M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3',
  more: 'M5 12h.01M12 12h.01M19 12h.01', chevron: 'M9 6l6 6-6 6', left: 'M15 6l-6 6 6 6', sliders: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4', x: 'M6 6l12 12M18 6L6 18',
  play: 'M7 5l12 7-12 7z', pause: 'M8 5v14M16 5v14', trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13', copy: 'M9 9h11v11H9zM5 15H4V4h11v1', tag: 'M4 4h8l8 8-8 8-8-8zM8 8h.01',
  user: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21a8 8 0 0 1 16 0', room: 'M4 11l8-7 8 7v9H4zM10 20v-6h4v6', check: 'M5 12l5 5L20 7', select: 'M4 5h6v6H4zM14 8h6M4 16l2 2 4-4M14 17h6',
  repeat: 'M4 11a5 5 0 0 1 5-5h11M17 3l3 3-3 3M20 13a5 5 0 0 1-5 5H4M7 21l-3-3 3-3', note: 'M6 3h9l4 4v14H6zM9 11h7M9 15h7', history: 'M4 12a8 8 0 1 0 3-6.2M4 4v4h4M12 8v4l3 2',
  down: 'M12 4v11M7 11l5 5 5-5M5 20h14', up: 'M12 16V5M7 9l5-5 5 5M5 20h14', info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 8h.01', eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z', link: 'M10 14l10-10M14 4h6v6M18 14v6H4V6h6',
};
const icon = (name) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`;
$$('[data-icon]').forEach((el) => { el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)); });

/* -- words and numbers ---------------------------------------------------- */
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const day = (iso) => new Date(`${iso}T12:00:00`);
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const fmtDay = (value) => day(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(Math.abs(day(value) - day(S.today)) > 300 * 864e5 && { year: 'numeric' }) });
const monthName = (ym, long = true) => day(`${ym}-01`).toLocaleDateString(undefined, { month: long ? 'long' : 'short' });
const hours = (n) => `${Number(n.toFixed(2)).toLocaleString()} h`;
const money = (n) => new Intl.NumberFormat(undefined, { style: 'currency', currency: S.house.currency || 'USD', minimumFractionDigits: Number.isInteger(n) ? 0 : 2 }).format(n);
const sum = (list, key) => Math.round(list.reduce((a, b) => a + (b[key] || 0), 0) * 100) / 100;
const count = (n, one = 'box', many = 'boxes') => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const doneDay = (b) => b.completed_date || b.date;
const overdue = (b) => !b.completed && b.date && b.date < S.today;
const labelOf = (b) => S.labels.find((l) => l.id === b.label);
const colorOf = (b) => `c-${labelOf(b)?.color || 'none'}`;
const addMonths = (ym, n) => { const d = day(`${ym}-01`); d.setMonth(d.getMonth() + n); return iso(d).slice(0, 7); };
const REPEAT = { day: ['day', 'days'], week: ['week', 'weeks'], month: ['month', 'months'], year: ['year', 'years'] };
const shiftDay = (value, n) => { const d = day(value); d.setDate(d.getDate() + n); return iso(d); };
const weekday = (value, long) => day(value).toLocaleDateString(undefined, { weekday: long ? 'long' : 'short' });
const repeatWords = (r) => (r.every === 1 ? `every ${REPEAT[r.unit][0]}` : `every ${r.every} ${REPEAT[r.unit][1]}`);

/* -- the server ----------------------------------------------------------- */
async function ask(path, body) {
  let answer;
  try {
    answer = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  } catch {
    throw new Error('Boxes did not answer. Check that the app is running.');
  }
  const data = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(data.error || `Boxes answered ${answer.status}.`);
  return data;
}

async function refresh(force) {
  const data = await ask(`api/state${S && !force ? `?seen=${encodeURIComponent(S.seen)}` : ''}`);
  if (!data.unchanged) { S = data; draw(); }
}

/* One change. The page redraws from the answer whether it worked or not, so
   it never goes on showing a change that was refused. */
async function act(action, data = {}, { quiet = false } = {}) {
  try {
    const result = await ask('api/act', { action, ...data });
    if (!quiet && result.message) toast(result.message, result.entry);
    await refresh(true);
    return result;
  } catch (err) {
    toast(err.message, null, true);
    refresh(true).catch(() => {});
    return null;
  }
}

function toast(message, entry, bad = false) {
  const el = document.createElement('div');
  el.className = `toast${bad ? ' err' : ''}`;
  el.innerHTML = `<span>${esc(message)}</span>`;
  if (entry) {
    const button = document.createElement('button');
    button.textContent = 'Undo';
    button.onclick = () => { el.remove(); act('undo', { entry }); };
    el.append(button);
  }
  // An open dialog covers the page, so its messages are shown inside it.
  (dialog.open ? dialog : document.body).append(toasts);
  toasts.append(el);
  // Only the newest one: an older message's Undo would be refused.
  while (toasts.children.length > 1) toasts.firstChild.remove();
  setTimeout(() => el.remove(), bad ? 9000 : 6000);
}

/* -- the small menu -----------------------------------------------------------
   One menu for every button that opens one. An item is [icon, words, what it
   does, class]; a string is a heading; null is a line. */
let popFrom = null;
function openPop(anchor, items) {
  const was = popFrom;
  closePop();
  if (was === anchor) return;
  popFrom = anchor;
  pop.innerHTML = items.map((item, n) => (item === null ? '<hr>' : typeof item === 'string' ? `<div class="pop-h">${esc(item)}</div>`
    : `<button role="menuitem" data-n="${n}" class="${item[3] || ''}">${item[0] ? (item[0].startsWith('<') ? item[0] : icon(item[0])) : '<span class="i"></span>'}<span>${esc(item[1])}</span></button>`)).join('');
  (dialog.open ? dialog : document.body).append(pop);
  pop.hidden = false;
  anchor.setAttribute('aria-expanded', 'true');
  const a = anchor.getBoundingClientRect();
  const { offsetWidth: w, offsetHeight: h } = pop;
  pop.style.left = `${Math.max(8, Math.min(a.right - w, innerWidth - w - 8))}px`;
  pop.style.top = `${a.bottom + 4 + h < innerHeight ? a.bottom + 4 : Math.max(8, a.top - h - 4)}px`;
  pop.onclick = (event) => {
    const button = event.target.closest('[data-n]');
    if (!button) return;
    closePop(); items[button.dataset.n][2]();
  };
  $('button', pop)?.focus({ preventScroll: true });
}
function closePop(refocus) {
  if (!popFrom) return;
  popFrom.setAttribute('aria-expanded', 'false');
  if (refocus) popFrom.focus?.();
  popFrom = null; pop.hidden = true; document.body.append(pop);
}
const tickIf = (on) => (on ? 'check' : '');
const dotIcon = (color) => `<span class="i"><i class="dot c-${color}"></i></span>`;

/* The days people mean when they put something off. */
function dayItems(choose, has) {
  const t = S.today;
  const toMonday = (8 - day(t).getDay()) % 7 || 7;
  const next = `${addMonths(t.slice(0, 7), 1)}-01`;
  return [['calendar', 'Today', () => choose(t)], ['', `Tomorrow, ${weekday(shiftDay(t, 1))}`, () => choose(shiftDay(t, 1))],
    ['', `Next week, ${fmtDay(shiftDay(t, toMonday))}`, () => choose(shiftDay(t, toMonday))], ['', `Next month, ${fmtDay(next)}`, () => choose(next)],
    ['', 'Choose a date…', () => askDay(choose)], ...(has ? [['x', 'No date', () => choose(null)]] : [])];
}
function askDay(choose) {
  show('Choose a date', `<input type="date" name="on" value="${S.today}" required aria-label="Date">`, '<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">Move</button>',
    (f) => { const value = f.elements.on.value; dialog.close(); choose(value); });
}
function askWords(title, list, choose) {
  show(title, `<input name="words" list="wordList" maxlength="80" autocomplete="off" aria-label="${title}"><datalist id="wordList">${list.map((x) => `<option value="${esc(x)}">`).join('')}</datalist><p class="meta">Leave it empty to clear it.</p>`,
    '<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">Set</button>',
    (f) => { const value = f.elements.words.value.trim(); dialog.close(); choose(value); });
}
const areaNames = () => [...new Set([...S.house.areas, ...S.boxes.map((b) => b.area).filter(Boolean)])];
const personNames = () => [...new Set([...(S.house.persons || []), ...S.boxes.map((b) => b.person).filter(Boolean)])];

function boxMenu(anchor, box) {
  if (box.completed) {
    return openPop(anchor, [['undo', 'Reopen', () => act('reopen', { box: box.id })], ['copy', 'Duplicate', () => duplicate(box)], null, ['trash', 'Delete', () => act('delete', { box: box.id }), 'bad']]);
  }
  return openPop(anchor, [
    [box.pinned ? 'pause' : 'play', box.pinned ? 'Set aside' : 'Start', () => act('pin', { box: box.id, pinned: !box.pinned })],
    ['copy', 'Duplicate', () => duplicate(box)], null, 'Move to',
    ...dayItems((date) => act('move', { box: box.id, date }), box.date), null,
    ['trash', 'Delete', () => act('delete', { box: box.id }), 'bad']]);
}
const duplicate = (box) => act('add', { ...Object.fromEntries(['text', 'notes', 'label', 'area', 'person', 'date', 'hours', 'cost', 'repeat'].map((k) => [k, box[k]])), steps: box.steps.map((s) => s.text) });

/* -- adding in one line --------------------------------------------------------
   "Paint the fence Saturday $40 3h #yard". Each part that is understood is
   shown under the line, and selecting it puts the words back. */
let kept = new Set();  // the parts a person asked to keep as words
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
// Only a month's own name or its short one: "2 marine batteries" is not March 2.
const MONTH = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\\.?';
const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
function readQuick(raw) {
  const out = { text: raw, parts: [] };
  const take = (kind, pattern, read) => {
    if (kept.has(kind)) return;
    // The first that means something: "@Sam @kitchen" holds a person and a room.
    let m; let got;
    for (m of out.text.matchAll(new RegExp(pattern, `${pattern.flags}g`))) { got = read(m); if (got) break; }
    if (!got) return;
    out[kind] = got[0]; out.parts.push([kind, got[1]]);
    out.text = `${out.text.slice(0, m.index)} ${out.text.slice(m.index + m[0].length)}`.replace(/\s+/g, ' ').trim();
  };
  const squash = (x) => x.toLowerCase().replace(/\s+/g, '');
  const named = (list, word, of = (x) => x) => list.find((x) => squash(of(x)) === squash(word)) || (word.length > 1 && list.filter((x) => squash(of(x)).startsWith(squash(word))).length === 1 && list.find((x) => squash(of(x)).startsWith(squash(word))));
  take('label', /(?:^|\s)#([^\s#]+)/u, (m) => { const l = named(S.labels, m[1], (x) => x.name); return l && [l.id, l.name]; });
  take('area', /(?:^|\s)@([^\s@]+)/u, (m) => { const a = named(areaNames(), m[1]); return a && [a, a]; });
  take('person', /(?:^|\s)@([^\s@]+)/u, (m) => { const a = named(personNames(), m[1]); return a && [a, a]; });
  take('cost', /(?:^|\s)[$€£]\s?(\d[\d,]*(?:\.\d{1,2})?)(?=\s|$)/, (m) => { const n = Number(m[1].replace(/,/g, '')); return [n, money(n)]; });
  take('hours', /(?:^|\s)(\d+(?:\.\d+)?)\s?(h|hrs?|hours?|min|mins|minutes)(?=\s|$)/i, (m) => { const n = Math.round(Number(m[1]) / (/^m/i.test(m[2]) ? 60 : 1) * 100) / 100; return n && [n, hours(n)]; });
  const lead = '(?:^|\\s)(?:(?:on|by|due)\\s+)?';
  const asDay = (value) => [value, `${weekday(value)}, ${fmtDay(value)}`];
  const thisYear = Number(S.today.slice(0, 4));
  const on = (month, n, said) => {
    const at = (y) => `${y}-${String(month + 1).padStart(2, '0')}-${String(n).padStart(2, '0')}`;
    const year = Number(said) || (at(thisYear) < S.today ? thisYear + 1 : thisYear);
    return n < 1 || n > new Date(year, month + 1, 0).getDate() ? null : asDay(at(year));
  };
  const year = `(?:,?\\s+(${Array.from({ length: 12 }, (_, i) => thisYear - 1 + i).join('|')}))?`;
  const day3 = (x) => MONTHS.indexOf(x.slice(0, 3).toLowerCase());
  for (const [pattern, read] of [
    ['(today|tomorrow)', (m) => asDay(shiftDay(S.today, m[1].toLowerCase() === 'today' ? 0 : 1))],
    ['next\\s+(week|month)', (m) => asDay(m[1].toLowerCase() === 'week' ? shiftDay(S.today, (8 - day(S.today).getDay()) % 7 || 7) : `${addMonths(S.today.slice(0, 7), 1)}-01`)],
    [`(?:next\\s+)?(${DAYS.join('|')})`, (m) => asDay(shiftDay(S.today, (DAYS.indexOf(m[1].toLowerCase()) - day(S.today).getDay() + 7) % 7 || 7))],
    ['(\\d{4}-\\d{2}-\\d{2})', (m) => (Number.isNaN(day(m[1]).getTime()) ? null : asDay(m[1]))],
    [`${MONTH}\\s+(\\d{1,2})(?:st|nd|rd|th)?${year}`, (m) => on(day3(m[1]), Number(m[2]), m[3])],
    [`(\\d{1,2})(?:st|nd|rd|th)?\\s+${MONTH}${year}`, (m) => on(day3(m[2]), Number(m[1]), m[3])],
  ]) { if (!out.date) take('date', new RegExp(`${lead}${pattern}(?=\\s|$)`, 'i'), read); }
  return out;
}
const PART = { date: 'calendar', label: 'tag', area: 'room', person: 'user' };
function drawParts() {
  const input = $('#quick'); const spot = $('#parts');
  if (!input || !spot) return;
  if (!input.value.trim()) kept = new Set();
  const { parts } = readQuick(input.value);
  spot.innerHTML = parts.map(([kind, words]) => `<button type="button" class="part" data-part="${kind}" title="Keep this as words">${PART[kind] ? icon(PART[kind]) : ''}${esc(words)}${icon('x')}</button>`).join('');
  spot.hidden = !parts.length;
}

/* -- drawing --------------------------------------------------------------- */
function draw() {
  if (!S || drag || sliding) return;
  if (ui.label && !S.labels.some((l) => l.id === ui.label)) ui.label = null;  // the label was deleted
  if (picked) { for (const id of picked) if (!S.boxes.some((b) => b.id === id)) picked.delete(id); }
  if (ui.view || ui.tab !== 'list') picked = null;
  document.body.classList.toggle('view', ui.view);
  document.body.classList.toggle('picking', !!picked);
  $('#undo').disabled = !S.can_undo;
  $('#redo').disabled = !S.can_redo;
  for (const tab of $$('.tab')) tab.setAttribute('aria-selected', tab.dataset.tab === ui.tab);
  if (popFrom && main.contains(popFrom)) closePop();
  const at = document.activeElement;
  const held = at?.dataset?.key;
  const typing = at?.id === 'search' || at?.id === 'quick' ? { id: at.id, at: at.selectionStart } : null;
  const quick = $('#quick')?.value || '';
  const scrolled = $$('[data-scroll]', main).map((el) => [el.dataset.scroll, el.scrollLeft, el.scrollTop]);
  const notice = ui.view ? '<div class="notice"><span>View only on this device.</span><button class="btn small" data-do="edit-on">Allow editing</button></div>' : '';
  main.innerHTML = notice + ({ list: drawList, calendar: drawCalendar, totals: drawTotals }[ui.tab] || drawList)();
  if ($('#quick')) { $('#quick').value = quick; drawParts(); }
  for (const [name, x, y] of scrolled) { const el = $(`[data-scroll="${name}"]`, main); if (el) { el.scrollLeft = x; el.scrollTop = y; } }
  if (typing) { const el = $(`#${typing.id}`); el?.focus({ preventScroll: true }); el?.setSelectionRange(typing.at, typing.at); }
  else if (held) $(`[data-key="${CSS.escape(held)}"]`)?.focus({ preventScroll: true });
  drawPickBar();
}

/* What a search changes, and nothing else: a keyboard that is still composing a
   word loses it, or writes it twice, when its field is replaced. */
function drawFound() {
  const next = document.createElement('div');
  next.innerHTML = drawList();
  $('#groups').replaceWith($('#groups', next));
  $('.side', main)?.remove();
  const cols = $('.cols', next); const side = $('.side', next);
  $('.cols', main).className = cols.className;
  if (side) $('.cols', main).append(side);
}

function matches(box) {
  if (ui.label === '' ? box.label : ui.label && box.label !== ui.label) return false;
  const hay = `${box.text} ${box.notes} ${box.area} ${box.person} ${labelOf(box)?.name || ''} ${box.steps.map((s) => s.text).join(' ')}`.toLowerCase();
  return ui.search.toLowerCase().split(/\s+/).every((word) => hay.includes(word));
}

/* The date as people say it: Today, Tomorrow, a weekday this week, a date. */
function dayWords(box) {
  if (box.completed) return doneDay(box) ? fmtDay(doneDay(box)) : '';
  if (!box.date) return '';
  if (overdue(box)) return `<span class="bad">${box.date === shiftDay(S.today, -1) ? 'Yesterday' : fmtDay(box.date)}</span>`;
  if (box.date === S.today) return '<span class="now">Today</span>';
  if (box.date === shiftDay(S.today, 1)) return 'Tomorrow';
  return box.date < shiftDay(S.today, 7) ? weekday(box.date, true) : fmtDay(box.date);
}

function subOf(box, small) {
  const label = labelOf(box); const out = [];
  if (label) out.push(`<span class="lb"><i class="dot"></i>${esc(label.name)}</span>`);
  if (box.area) out.push(`<span>${esc(box.area)}</span>`);
  if (box.person) out.push(`<span>${icon('user')}${esc(box.person)}</span>`);
  if (box.steps.length) out.push(`<span>${icon('check')}${box.steps.filter((s) => s.done).length} of ${box.steps.length}</span>`);
  if (!small && box.progress > 0 && !box.completed) out.push(`<span>${box.progress}% done</span>`);
  if (box.repeat) out.push(`<span>${icon('repeat')}${repeatWords(box.repeat)}</span>`);
  if (box.notes) out.push(`<span aria-label="Has notes">${icon('note')}</span>`);
  if (box.hours) out.push(`<span class="${small ? '' : 'phone'}">${hours(box.hours)}</span>`);
  if (box.cost) out.push(`<span class="${small ? '' : 'phone'}">${money(box.cost)}</span>`);
  if (small && box.date) out.push(`<span>${dayWords(box)}</span>`);
  return out.join('');
}

const tick = (box, key) => `<input type="checkbox" class="tick edit" data-do="check" data-key="${key}${esc(box.id)}" ${box.completed ? 'checked' : ''} aria-label="Finished: ${esc(box.text)}">`;
const moreBtn = (box, key) => `<button class="more edit" data-do="more" data-key="${key}${esc(box.id)}" aria-label="More for ${esc(box.text)}" aria-haspopup="menu" aria-expanded="false">${icon('more')}</button>`;

function rowHtml(box) {
  const chosen = picked?.has(box.id);
  return `<div class="boxrow ${colorOf(box)}${box.completed ? ' done' : ''}${chosen ? ' chosen' : ''}" data-id="${esc(box.id)}" data-drag="${box.completed || picked ? '' : 'row'}">
    ${picked ? `<span class="choice" aria-hidden="true">${icon('check')}</span>` : tick(box, 'c')}
    <button class="open" data-do="${picked ? 'pick' : 'open'}" data-key="o${esc(box.id)}" ${picked ? `aria-pressed="${chosen}"` : ''}>
      <span class="txt"><span class="words">${esc(box.text)}</span><span class="sub num">${subOf(box)}</span></span>
      <span class="figs num"><span>${box.hours ? hours(box.hours) : ''}</span><span>${box.cost ? money(box.cost) : ''}</span><span class="on">${dayWords(box)}</span></span>
    </button>${picked ? '' : moreBtn(box, 'm')}</div>`;
}

function activeHtml(box) {
  return `<div class="card ${colorOf(box)}" data-id="${esc(box.id)}" data-drag="card">
    <div class="active-top">${tick(box, 'ac')}<button class="open" data-do="open" data-key="a${esc(box.id)}">${esc(box.text)}</button>${moreBtn(box, 'am')}</div>
    <div class="sub num">${subOf(box, true)}</div>
    <div class="slide"><input type="range" min="0" max="100" step="5" value="${box.progress}" style="--at:${box.progress}%" data-key="s${esc(box.id)}" data-slide aria-label="Progress of ${esc(box.text)}" ${ui.view ? 'disabled' : ''}><output class="num">${box.progress}%</output></div>
  </div>`;
}

const totalsOf = (list) => [sum(list, 'hours') && hours(sum(list, 'hours')), sum(list, 'cost') && money(sum(list, 'cost'))].filter(Boolean).join(' · ');

function groupHtml(key, title, list, { shut = false, target = '', tool = '', bad = false } = {}) {
  if (!list.length) return '';
  const open = !(ui.folds[key] ?? shut);
  return `<section class="group${bad ? ' late' : ''}"><div class="group-top"><h3><button class="fold" data-fold="${esc(key)}" data-key="f${esc(key)}" aria-expanded="${open}" ${target}>${icon('chevron')}<span>${esc(title)}</span><span class="n num">${list.length}</span></button></h3>${tool}<span class="meta num">${totalsOf(list)}</span></div>${open ? `<div class="rows">${list.map(rowHtml).join('')}</div>` : ''}</section>`;
}

const SORTS = {
  own: ['My order', null], cost: ['Highest cost', (a, b) => b.cost - a.cost], hours: ['Most hours', (a, b) => b.hours - a.hours],
  short: ['Fewest hours', (a, b) => (a.hours || 1e9) - (b.hours || 1e9)], newest: ['Newest', (a, b) => b.created_at.localeCompare(a.created_at)], name: ['Name', (a, b) => a.text.localeCompare(b.text)],
};
const GROUPS = { date: 'When', label: 'Label', area: 'Room', person: 'Person', none: 'One list' };
const when = (b) => (b.completed ? doneDay(b) : b.date) || '';
function sorted(list) {
  const by = SORTS[ui.sort]?.[1];
  if (by) return [...list].sort(by);
  if (ui.show === 'done') return [...list].sort((a, b) => when(b).localeCompare(when(a)));
  return [...list].sort((a, b) => (when(a) || '9').localeCompare(when(b) || '9') || a.sort_order - b.sort_order);
}

function filterBar() {
  const shown = S.boxes.filter((b) => b.completed === (ui.show === 'done'));
  const used = new Set(shown.map((b) => b.label));
  const chips = S.labels.filter((l) => used.has(l.id) || ui.label === l.id).map((l) => `<button class="chip c-${l.color}" data-chip="${l.id}" data-key="l${l.id}" aria-pressed="${ui.label === l.id}"><i class="dot"></i>${esc(l.name)}</button>`);
  if (used.has(null) && chips.length) chips.push(`<button class="chip c-none" data-chip="" data-key="lnone" aria-pressed="${ui.label === ''}"><i class="dot"></i>No label</button>`);
  const n = (done) => S.boxes.filter((b) => b.completed === done).length.toLocaleString();
  return `<div class="bar"><div class="seg" role="group" aria-label="Which boxes">${[['open', 'Open', n(false)], ['done', 'Finished', n(true)]].map(([v, t, c]) => `<button data-show="${v}" data-key="v${v}" aria-pressed="${ui.show === v}">${t}<span class="n num">${c}</span></button>`).join('')}</div>
      <label class="find">${icon('search')}<input id="search" type="search" placeholder="Search" aria-label="Search boxes" value="${esc(ui.search)}"></label>
      <button class="btn quiet" data-do="arrange" data-key="arrange" aria-haspopup="menu" aria-expanded="false" title="Group and sort">${icon('sliders')}<span class="wide">${GROUPS[ui.group] || 'When'}${ui.sort !== 'own' ? `, ${SORTS[ui.sort]?.[0].toLowerCase()}` : ''}</span></button>
      <button class="btn quiet edit" data-do="picking" data-key="picking" aria-pressed="${!!picked}" title="Select several">${icon('select')}<span class="wide">Select</span></button></div>
    ${chips.length > 1 ? `<div class="chips" data-scroll="chips">${chips.join('')}</div>` : ''}`;
}

const quickAdd = (day_) => `<form class="quick edit" id="quickForm" data-day="${day_ || ''}"><div class="quick-in">${icon('plus')}<input id="quick" maxlength="500" placeholder="${day_ ? `Add a box for ${fmtDay(day_)}` : 'Add a box'}" aria-label="Add a box" aria-describedby="quickTip" autocomplete="off" enterkeyhint="done"><button class="btn quiet" type="button" data-do="new">Details</button><button class="btn primary">Add</button></div><div id="parts" hidden></div>${day_ ? '' : '<p class="tip-line meta" id="quickTip">Say it in one line: Paint the fence Saturday $40 3h #yard</p>'}</form>`;

function drawList() {
  const open = S.boxes.filter((b) => !b.completed);
  if (!S.boxes.length) {
    return `${quickAdd()}<div class="empty"><img src="favicon.svg" alt="" width="64" height="64"><h2>What would you like to get done?</h2><p>A box is anything you plan to do: a repair, a project, something to buy.</p><button class="btn edit" data-do="import">Import a list you have</button></div>`;
  }
  const done = ui.show === 'done';
  const active = done ? [] : open.filter((b) => b.pinned && matches(b)).sort((a, b) => a.pin_order - b.pin_order);
  const rest = sorted(S.boxes.filter((b) => b.completed === done && !(b.pinned && !done) && matches(b)));
  let body = '';
  if (ui.group === 'label') {
    body = [...S.labels.map((l) => [l.id, l.name]), [null, 'No label']].map(([id, name]) => groupHtml(`label:${id}`, name, rest.filter((b) => b.label === id), { target: `data-label="${id || ''}"` })).join('');
  } else if (ui.group === 'area' || ui.group === 'person') {
    const key = ui.group; const names = [...new Set(rest.map((b) => b[key]))].sort((a, b) => (!a) - (!b) || a.localeCompare(b));
    body = names.map((name) => groupHtml(`${key}:${name}`, name || (key === 'area' ? 'No room' : 'Nobody yet'), rest.filter((b) => b[key] === name), { target: `data-${key}="${esc(name)}"` })).join('');
  } else if (ui.group === 'none') body = groupHtml('all', done ? 'Finished' : 'Open', rest);
  else body = done ? byMonth(rest, true) : byDate(rest);
  if (!rest.length && !active.length) {
    body = ui.search || ui.label !== null ? '<div class="empty"><p>No boxes match.</p><button class="btn" data-do="clear">Clear the search</button></div>'
      : `<div class="empty">${done ? '<p>Nothing is finished yet.</p>' : '<h2>All clear</h2><p>Every box is finished.</p>'}</div>`;
  }
  const facts = [sum(open, 'hours') && hours(sum(open, 'hours')), sum(open, 'cost') && money(sum(open, 'cost'))].filter(Boolean).join(' and ');
  return `<div class="cols${active.length ? ' two' : ''}"><div class="col">${quickAdd()}
      ${filterBar()}<div class="groups" id="groups">${body}</div></div>
    ${active.length ? `<aside class="side"><div class="group-top"><h3>Active<span class="n num">${active.length}</span></h3><span class="meta num">${totalsOf(active)}</span></div><div class="active" data-active data-scroll="active">${active.map(activeHtml).join('')}</div>${facts ? `<p class="meta num">All open boxes: ${facts}.</p>` : ''}</aside>` : ''}</div>`;
}

const monthTitle = (ym) => (ym.slice(0, 4) === S.today.slice(0, 4) ? monthName(ym) : `${monthName(ym)} ${ym.slice(0, 4)}`);
function byMonth(list, done) {
  const months = [...new Set(list.map((b) => when(b).slice(0, 7)))].sort();
  if (done) months.reverse();
  return months.map((ym, n) => groupHtml(`${done ? 'd' : 'm'}:${ym}`, ym ? monthTitle(ym) : 'No finish date', list.filter((b) => when(b).slice(0, 7) === ym),
    { shut: done && n > 2 && !ui.search, target: done ? '' : `data-date="${ym}-01"` })).join('');
}

function byDate(list) {
  const t = S.today; const week = shiftDay(t, 7); const ym = t.slice(0, 7);
  const some = (test) => list.filter((b) => b.date && test(b.date));
  const late = some((d) => d < t);
  return groupHtml('late', 'Overdue', late, { bad: true, tool: '<button class="btn small quiet edit" data-do="late">Move all to today</button>' })
    + groupHtml('today', 'Today', some((d) => d === t), { target: `data-date="${t}"` })
    + groupHtml('week', 'Next 7 days', some((d) => d > t && d <= week), { target: `data-date="${shiftDay(t, 1)}"` })
    + groupHtml('month', `Later in ${monthName(ym)}`, some((d) => d > week && d.startsWith(ym)), { target: `data-date="${shiftDay(t, 8)}"` })
    + byMonth(some((d) => d > week && !d.startsWith(ym)))
    + groupHtml('none', 'No date', list.filter((b) => !b.date), { target: 'data-date="none"' });
}

/* -- several boxes at once ------------------------------------------------------ */
function drawPickBar() {
  const bar = $('#pickbar');
  bar.hidden = !picked;
  if (!picked) return;
  const none = picked.size ? '' : 'disabled';
  bar.innerHTML = `<strong class="num">${picked.size ? `${picked.size} selected` : 'Select boxes'}</strong><button class="btn quiet" data-many="all">All</button><span class="grow"></span>
    ${[...(ui.show === 'done' ? [] : [['complete', 'check', 'Finish'], ['date', 'calendar', 'Move'], ['start', 'play', 'Start']]), ['label', 'tag', 'Label'], ['area', 'room', 'Room'], ['person', 'user', 'Person'], ['delete', 'trash', 'Delete']].map(([v, i, t]) => `<button class="btn quiet${v === 'delete' ? ' danger' : ''}" data-many="${v}" ${none} aria-label="${t}" title="${t}">${icon(i)}<span class="wide">${t}</span></button>`).join('')}
    <button class="btn" data-many="end">Done</button>`;
}
const shownIds = () => $$('#groups .boxrow').map((el) => el.dataset.id);
async function many(data) { if (await act('many', { ids: [...picked], ...data })) { picked = null; draw(); } }
const setMany = (key) => (value) => many({ set: { [key]: value } });
$('#pickbar').onclick = (event) => {
  const button = event.target.closest('[data-many]');
  if (!button) return;
  const what = button.dataset.many;
  if (what === 'end') { picked = null; draw(); }
  if (what === 'all') { const all = shownIds(); picked = all.every((id) => picked.has(id)) ? new Set() : new Set(all); draw(); }
  if (what === 'complete' || what === 'delete') many({ do: what });
  if (what === 'start') many({ set: { pinned: true } });
  if (what === 'date') openPop(button, dayItems(setMany('date'), true));
  if (what === 'label') openPop(button, [...S.labels.map((l) => [dotIcon(l.color), l.name, () => setMany('label')(l.id)]), ['x', 'No label', () => setMany('label')(null)]]);
  if (what === 'area') askWords('Room', areaNames(), setMany('area'));
  if (what === 'person') askWords('Person', personNames(), setMany('person'));
};

/* -- the calendar ----------------------------------------------------------- */
function drawCalendar() {
  const ym = ui.month || S.today.slice(0, 7);
  const chosen = ui.day || (S.today.startsWith(ym) ? S.today : null);
  const first = day(`${ym}-01`);
  const weekStart = (() => { try { const l = new Intl.Locale(navigator.language); return (l.getWeekInfo?.() || l.weekInfo).firstDay % 7; } catch { return 0; } })();
  const lead = (first.getDay() - weekStart + 7) % 7;
  const start = shiftDay(`${ym}-01`, -lead);
  const byDay = {};
  for (const b of S.boxes) { const d = when(b); if (d && matches(b)) (byDay[d] ??= []).push(b); }
  for (const list of Object.values(byDay)) list.sort((a, b) => a.completed - b.completed || a.sort_order - b.sort_order);
  let cells = '';
  for (let i = 0; i < 7; i++) cells += `<div class="cal-head">${weekday(shiftDay(start, i))}</div>`;
  const weeks = Math.ceil((lead + new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()) / 7);
  for (let i = 0; i < weeks * 7; i++) {
    const key = shiftDay(start, i); const list = byDay[key] || [];
    cells += `<div class="day${key.startsWith(ym) ? '' : ' out'}${key === S.today ? ' today' : ''}${key === chosen ? ' sel' : ''}" data-day="${key}">
      <button class="day-n num" data-key="d${key}" aria-label="${fmtDay(key)}, ${count(list.length)}">${Number(key.slice(8))}</button>
      ${list.slice(0, 3).map((b) => `<button class="calbox ${colorOf(b)}${b.completed ? ' done' : ''}${overdue(b) ? ' late' : ''}" data-id="${esc(b.id)}" data-drag="${b.completed ? '' : 'cal'}" data-do="open" title="${esc(b.text)}">${esc(b.text)}</button>`).join('')}
      ${list.length > 3 ? `<span class="meta more-n">+${list.length - 3}</span>` : ''}</div>`;
  }
  const inMonth = S.boxes.filter((b) => !b.completed && b.date?.startsWith(ym) && matches(b));
  const list = chosen ? byDay[chosen] || [] : [];
  const undated = S.boxes.filter((b) => !b.completed && !b.date && matches(b)).sort((a, b) => a.sort_order - b.sort_order);
  const filtered = ui.search || ui.label !== null ? `<div class="notice"><span>Only boxes that match ${esc([ui.search && `“${ui.search}”`, ui.label === '' ? 'No label' : S.labels.find((l) => l.id === ui.label)?.name].filter(Boolean).join(' and '))}.</span><button class="btn small" data-do="clear">Show all</button></div>` : '';
  return `${filtered}<div class="cols two"><div class="col">
      <div class="bar"><div class="grow"><h2>${monthName(ym)} ${ym.slice(0, 4)}</h2><p class="meta num">${[count(inMonth.length, 'open box', 'open boxes'), totalsOf(inMonth)].filter(Boolean).join(' · ')}</p></div>
        <button class="btn" data-cal="0" data-key="cal0">Today</button><div class="seg"><button data-cal="-1" data-key="cal-" aria-label="Previous month">${icon('left')}</button><button data-cal="1" data-key="cal+" aria-label="Next month">${icon('chevron')}</button></div></div>
      <div class="cal">${cells}</div></div>
    <aside class="side">${chosen ? `<section class="group"><h3>${day(chosen).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}</h3>${quickAdd(chosen)}${list.length ? `<div class="rows small">${list.map(rowHtml).join('')}</div>` : '<p class="muted">Nothing on this day.</p>'}</section>` : ''}
      ${undated.length && !ui.view ? `<section class="group"><div class="group-top"><h3>No date<span class="n num">${undated.length}</span></h3></div><p class="meta">Drag one onto a day to plan it.</p><div class="rows small shelf" data-scroll="shelf">${undated.map(rowHtml).join('')}</div></section>` : ''}</aside></div>`;
}

/* -- totals ------------------------------------------------------------------ */
const MEASURES = {
  boxes: ['Boxes', (l) => l.length, (n) => n.toLocaleString()],
  hours: ['Hours', (l) => sum(l, 'hours'), (n) => hours(n)],
  cost: ['Cost', (l) => sum(l, 'cost'), (n) => money(n)],
};

function drawTotals() {
  const open = S.boxes.filter((b) => !b.completed);
  const done = S.boxes.filter((b) => b.completed);
  const year = S.today.slice(0, 4);
  const thisYear = done.filter((b) => (doneDay(b) || '').startsWith(year));
  const togo = Math.round(open.reduce((a, b) => a + b.hours * (100 - b.progress) / 100, 0) * 10) / 10;
  const tiles = [['Open', count(open.length), `${open.filter((b) => b.pinned).length} active`], ['Hours to go', hours(togo), 'after progress so far'],
    ['Cost to go', money(sum(open, 'cost')), 'every open box'], [`Finished in ${year}`, count(thisYear.length), `${hours(sum(thisYear, 'hours'))} · ${money(sum(thisYear, 'cost'))}`]];
  const spent = done.filter((b) => b.cost_spent !== null);
  if (spent.length) tiles.push(['Spent against planned', money(sum(spent, 'cost_spent')), `planned ${money(sum(spent, 'cost'))}, ${count(spent.length)}`]);
  const [name, of, words] = MEASURES[ui.measure] || MEASURES.boxes;
  const months = Array.from({ length: 12 }, (_, i) => addMonths(S.today.slice(0, 7), i - 11))
    .map((ym) => [ym, of(done.filter((b) => (doneDay(b) || '').startsWith(ym)))]);
  const top = Math.max(...months.map(([, n]) => n), 1);
  const table = (rows, first) => `<div class="scroll"><table class="num"><thead><tr><th>${first}</th><th>Open</th><th>Hours</th><th>Cost</th><th>Finished</th><th>Hours</th><th>Cost</th></tr></thead><tbody>${rows.map(([title, list]) => {
    const [o, d] = [list.filter((b) => !b.completed), list.filter((b) => b.completed)];
    return `<tr><td>${title}</td>${[o, d].map((l) => `<td>${l.length.toLocaleString()}</td><td>${hours(sum(l, 'hours'))}</td><td>${money(sum(l, 'cost'))}</td>`).join('')}</tr>`;
  }).join('')}</tbody></table></div>`;
  const labels = [...S.labels.map((l) => [`<i class="dot c-${l.color}"></i> ${esc(l.name)}`, S.boxes.filter((b) => b.label === l.id)]),
    ['<i class="dot c-none"></i> No label', S.boxes.filter((b) => !b.label)]].filter(([, l]) => l.length);
  const years = [...new Set(S.boxes.map((b) => when(b).slice(0, 4)))].sort().reverse().map((y) => [y || 'No date', S.boxes.filter((b) => when(b).slice(0, 4) === y)]);
  const people = [...personNames(), ''].map((p) => [esc(p || 'Nobody yet'), S.boxes.filter((b) => b.person === p)]).filter(([, l]) => l.length);
  return `<div class="tiles">${tiles.map(([t, v, s]) => `<div class="card tile"><span class="meta">${t}</span><strong class="num">${v}</strong><span class="meta num">${s}</span></div>`).join('')}</div>
    <section class="card stack"><div class="row"><h3 class="grow">Finished, last 12 months</h3><div class="seg" role="group" aria-label="Show">${Object.entries(MEASURES).map(([k, [t]]) => `<button data-measure="${k}" data-key="me${k}" aria-pressed="${ui.measure === k}">${t}</button>`).join('')}</div></div>
      <div class="bars" role="img" aria-label="${name} finished each month: ${months.map(([ym, n]) => `${monthName(ym)} ${words(n)}`).join(', ')}">${months.map(([ym, n]) => `<div tabindex="0"><span class="tip">${monthName(ym)} ${ym.slice(0, 4)}: ${words(n)}</span>${n === top && n ? `<span class="meta num">${words(n)}</span>` : ''}<i style="height:${n ? Math.max(1, (n / top) * 85) : 0}%"></i></div>`).join('')}</div>
      <div class="bar-x meta">${months.map(([ym]) => `<span>${monthName(ym, false).slice(0, 3)}</span>`).join('')}</div></section>
    <section class="card stack"><h3>By label</h3>${table(labels, 'Label')}</section>
    ${people.length > 1 ? `<section class="card stack"><h3>By person</h3>${table(people, 'Person')}</section>` : ''}
    <section class="card stack"><h3>By year</h3>${table(years, 'Year')}<p class="meta">A finished box counts in the year it was finished. One with no finish date counts by its due date.</p></section>`;
}

/* -- the dialogs --------------------------------------------------------------- */
function show(title, body, foot, submit, { top = `<h2>${title}</h2>`, sheet = false } = {}) {
  document.body.append(toasts); closePop();
  dialog.className = sheet ? 'sheet' : '';
  dialog.innerHTML = `<form method="dialog" aria-label="${title}"><div class="dlg-head">${top}<button class="icon" type="button" data-close aria-label="Close">${icon('x')}</button></div>
    <div class="dlg-body">${body}</div>${foot ? `<div class="dlg-foot">${foot}</div>` : ''}</form>`;
  const form = $('form', dialog);
  form.onsubmit = (event) => { event.preventDefault(); submit?.(form); };
  $$('[data-close]', dialog).forEach((b) => { b.onclick = tryClose; });
  dialog.unsaved = null;
  if (!dialog.open) dialog.showModal();
  return form;
}
/* Closing never throws typing away: with changes in it, the dialog asks. */
function tryClose() {
  if (!dialog.unsaved?.()) return dialog.close();
  if ($('.ask', dialog)) return;
  const form = $('form', dialog);
  form.insertAdjacentHTML('beforeend', '<div class="ask" role="alert"><span>Discard your changes?</span><button class="btn" type="button" data-stay>Keep editing</button><button class="btn danger" type="button" data-drop>Discard</button></div>');
  $('[data-stay]', form).onclick = () => $('.ask', form).remove();
  $('[data-drop]', form).onclick = () => dialog.close();
  $('[data-stay]', form).focus();
}
dialog.addEventListener('pointerdown', (event) => { if (event.target === dialog) tryClose(); });
dialog.addEventListener('cancel', (event) => { event.preventDefault(); if (popFrom) closePop(true); else tryClose(); });
dialog.addEventListener('close', () => { document.body.append(toasts, pop); dialog.innerHTML = ''; });

const stepLine = (step = { id: '', text: '', done: false }) => `<div class="step" data-step="${esc(step.id)}"><input type="checkbox" class="tick" ${step.done ? 'checked' : ''} aria-label="Step done"><input type="text" maxlength="200" value="${esc(step.text)}" placeholder="A step" aria-label="Step"><button class="icon edit" type="button" data-drop-step aria-label="Remove this step">${icon('x')}</button></div>`;
const linksIn = (text) => [...new Set(text.match(/https?:\/\/[^\s<>"')\]]+/g) || [])].slice(0, 8);

function openBox(box, preset = {}, added = null) {
  const b = box || { text: '', notes: '', label: ui.label || null, area: '', person: '', date: null, start_date: null, completed_date: null, completed: false, hours: 0, cost: 0, hours_spent: null, cost_spent: null, progress: 0, repeat: null, steps: [], ...preset };
  const field = (name, title, html) => `<label class="field"><span>${title}</span>${html.replace('@', `name="${name}"`)}</label>`;
  const number = (name, title, value, step) => `<input name="${name}" type="number" min="0" step="${step}" inputmode="decimal" placeholder="–" aria-label="${title}" value="${value || (value === 0 && box && name.endsWith('spent') ? 0 : '')}">`;
  const date = (name, title) => field(name, title, `<input @ type="date" value="${b[name] || ''}">`);
  const r = b.repeat;
  // Sent only when the slider was moved: it rounds to 5, and the steps have their own say.
  let moved = false;
  const read = (f) => {
    const v = f.elements; const unit = v.unit.value;
    return {
      text: v.text.value.replace(/\s+/g, ' ').trim(), notes: v.notes.value.trim(), label: v.label.value || null, area: v.area.value.trim(), person: v.person.value.trim(),
      date: v.date.value || null, hours: Number(v.hours.value || 0), cost: Number(v.cost.value || 0),
      hours_spent: v.hours_spent.value === '' ? null : Number(v.hours_spent.value), cost_spent: v.cost_spent.value === '' ? null : Number(v.cost_spent.value),
      ...(moved && { progress: Number(v.progress.value) }),
      repeat: unit ? { every: Number(v.every.value || 1), unit, from: v.from.checked ? 'done' : 'due', ...(r?.day && { day: r.day }) } : null,
      steps: $$('[data-step]', f).map((el) => ({ id: el.dataset.step, text: $('[type="text"]', el).value.trim(), done: $('[type="checkbox"]', el).checked })).filter((s) => s.text),
      ...(v.start_date && { start_date: v.start_date.value || null }), ...(v.completed_date && { completed_date: v.completed_date.value || null }),
    };
  };
  const form = show(box ? 'Box' : 'New box', `
    <div class="title-row">${box ? `<input type="checkbox" class="tick big edit" id="finish" ${b.completed ? 'checked' : ''} aria-label="Finished" title="${b.completed ? 'Reopen' : 'Finish'}">` : ''}<textarea name="text" class="title-in" rows="1" required maxlength="500" placeholder="What needs doing?" aria-label="What" enterkeyhint="done">${esc(b.text)}</textarea></div>
    <div class="slide" ${box ? '' : 'hidden'}><input type="range" name="progress" min="0" max="100" step="5" value="${b.progress}" style="--at:${b.progress}%" aria-label="Progress"><output class="num">${b.progress}%</output></div>
    <div class="grid2">
      ${date('date', 'Due')}
      <div class="field"><span>Repeat</span><div class="line"><select name="unit" aria-label="Repeat">${[['', 'Never'], ['day', 'Days'], ['week', 'Weeks'], ['month', 'Months'], ['year', 'Years']].map(([v, t]) => `<option value="${v}" ${(r?.unit || '') === v ? 'selected' : ''}>${t}</option>`).join('')}</select><input class="every" name="every" type="number" min="1" max="365" value="${r?.every || 1}" aria-label="How many"></div></div>
      <label class="toggle span2" id="fromDone"><input type="checkbox" name="from" ${r?.from === 'done' ? 'checked' : ''}>Count the next one from the day it is finished</label>
      ${field('label', 'Label', `<select @><option value="">No label</option>${S.labels.map((l) => `<option value="${l.id}" ${b.label === l.id ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select>`)}
      ${field('area', 'Room', `<input @ list="areas" maxlength="80" value="${esc(b.area)}" autocomplete="off">`)}
      ${field('person', 'Who', `<input @ list="persons" maxlength="60" value="${esc(b.person)}" autocomplete="off">`)}
    </div>
    <div class="plan"><span></span><span>Planned</span><span>Actual</span>
      <span>Hours</span>${number('hours', 'Hours, planned', b.hours, 'any')}${number('hours_spent', 'Hours, actual', b.hours_spent, 'any')}
      <span>Cost</span>${number('cost', 'Cost, planned', b.cost, '0.01')}${number('cost_spent', 'Cost, actual', b.cost_spent, '0.01')}</div>
    <datalist id="areas">${areaNames().map((a) => `<option value="${esc(a)}">`).join('')}</datalist><datalist id="persons">${personNames().map((a) => `<option value="${esc(a)}">`).join('')}</datalist>
    <div class="field"><span>Steps</span><div id="steps">${b.steps.map(stepLine).join('')}</div><button class="btn small quiet edit add-step" type="button" id="addStep">${icon('plus')}Add a step</button></div>
    ${field('notes', 'Notes', `<textarea @ rows="3" maxlength="10000" placeholder="Measurements, part numbers, links">${esc(b.notes)}</textarea>`)}<div class="links" id="links"></div>
    ${box ? `<div class="grid2">${date('start_date', 'Started')}${b.completed ? date('completed_date', 'Finished') : ''}</div><p class="meta">Added ${new Date(b.created_at).toLocaleDateString(undefined, { dateStyle: 'medium' })}</p>` : ''}
    `,
  ui.view ? '' : `<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">${box ? 'Save' : 'Add'}</button>`,
  async () => {
    // A refused change leaves the dialog and what was typed in it as they were.
    const next = typed();
    if (next && (box ? await save() : await act('add', next))) { dialog.close(); added?.(); }
  }, { sheet: true, top: `<span class="muted grow">${box ? (b.completed ? 'Finished' : b.pinned ? 'Active' : 'Open') : 'New box'}</span>${box && !ui.view ? `<button class="icon" type="button" id="boxMore" aria-label="More" aria-haspopup="menu" aria-expanded="false">${icon('more')}</button>` : ''}` });
  const was = JSON.stringify(read(form));
  dialog.unsaved = () => !ui.view && JSON.stringify(read(form)) !== was;
  if (ui.view) $$('input, select, textarea', form).forEach((el) => { el.disabled = true; });
  // What is in the form, or null (and the field shown) when it cannot be saved.
  const typed = () => {
    if (!form.reportValidity()) return null;
    const next = read(form);
    if (!next.text) form.elements.text.focus();
    return next.text ? next : null;
  };
  // Only what changed is sent, so two people on one box do not undo each other.
  const save = async () => {
    const next = typed();
    if (!next) return false;
    const changed = Object.fromEntries(Object.entries(next).filter(([k, value]) => JSON.stringify(value) !== JSON.stringify(b[k])));
    return !Object.keys(changed).length || !!(await act('update', { box: box.id, ...changed }));
  };
  // The other ways out save what was typed first.
  const leave = async (then) => {
    const left = await save() && !!(await then());
    if (left) dialog.close();
    return left;
  };
  $('#finish')?.addEventListener('change', async ({ target }) => {
    // Ticking its last step may have finished it already.
    const done = () => boxById(box.id)?.completed === target.checked || act(target.checked ? 'complete' : 'reopen', { box: box.id });
    if (!(await leave(done))) target.checked = b.completed;
  });
  $('#boxMore')?.addEventListener('click', (event) => openPop(event.currentTarget, [
    ...(b.completed ? [] : [[b.pinned ? 'pause' : 'play', b.pinned ? 'Set aside' : 'Start', () => leave(() => act('pin', { box: box.id, pinned: !b.pinned }))]]),
    ['copy', 'Duplicate', () => leave(() => duplicate(boxById(box.id)))], null, ['trash', 'Delete', async () => { if (await act('delete', { box: box.id })) dialog.close(); }, 'bad']]));
  const grow = (el) => { el.style.height = 'auto'; el.style.height = `${el.scrollHeight + 2}px`; };
  const { text, notes, progress } = form.elements;
  const links = () => { $('#links').innerHTML = linksIn(notes.value).map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${icon('link')}${esc(u.replace(/^https?:\/\/(www\.)?/, '').slice(0, 48))}</a>`).join(''); };
  text.oninput = () => grow(text); notes.oninput = () => { grow(notes); links(); };
  text.onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); form.requestSubmit(); } };
  grow(text); if (b.notes) grow(notes); links();
  const setProgress = (n) => { progress.value = n; progress.style.setProperty('--at', `${n}%`); $('.slide output', form).textContent = `${n}%`; };
  const repeats = () => { const on = !!form.elements.unit.value; form.elements.every.hidden = !on; form.elements.every.disabled = !on || ui.view; $('#fromDone').hidden = !on; };
  form.elements.unit.onchange = repeats; repeats();
  const steps = $('#steps');
  const fromSteps = () => {
    const all = $$('[data-step]', steps).filter((el) => $('[type="text"]', el).value.trim());
    if (all.length) { setProgress(Math.round(all.filter((el) => $('input', el).checked).length / all.length * 20) * 5); moved = false; }
  };
  const addStep = () => { steps.insertAdjacentHTML('beforeend', stepLine()); $('[type="text"]', steps.lastElementChild).focus(); };
  $('#addStep')?.addEventListener('click', addStep);
  steps.onclick = (event) => { if (event.target.closest('[data-drop-step]')) { event.target.closest('[data-step]').remove(); } };
  steps.onchange = (event) => { if (event.target.type === 'checkbox') fromSteps(); };
  steps.onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); addStep(); } };
  progress.oninput = () => { moved = true; setProgress(progress.value); };
  if (!box) text.focus(); else dialog.focus();
}

function openLabels() {
  const line = (l) => `<div class="line" data-lb="${l.id || ''}"><i class="dot c-${l.color}"></i><input maxlength="40" value="${esc(l.name)}" placeholder="Name" aria-label="Label name"><select aria-label="Color">${S.colors.map((c) => `<option ${c === l.color ? 'selected' : ''}>${c}</option>`).join('')}</select><button class="icon" type="button" data-up aria-label="Move up">${icon('raise')}</button><button class="icon" type="button" data-rm aria-label="Delete this label">${icon('x')}</button></div>`;
  const form = show('Labels', `<div class="stack" id="labels">${S.labels.map(line).join('')}</div><div><button class="btn small quiet" type="button" id="addLabel">${icon('plus')}Add a label</button></div><p class="meta">Deleting a label keeps its boxes. They become No label.</p>`,
    '<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">Save</button>',
    async (f) => {
      const labels = $$('[data-lb]', f).map((el) => ({ id: el.dataset.lb, name: $('input', el).value.trim(), color: $('select', el).value })).filter((l) => l.id || l.name);
      if (await act('save_labels', { labels })) dialog.close();
    });
  const list = $('#labels');
  const now = () => $$('[data-lb]', list).map((el) => `${el.dataset.lb}|${$('input', el).value}|${$('select', el).value}`).join();
  const was = now(); dialog.unsaved = () => now() !== was;
  $('#addLabel').onclick = () => {
    const taken = $$('select', list).map((s) => s.value);
    list.insertAdjacentHTML('beforeend', line({ name: '', color: S.colors.find((c) => !taken.includes(c)) || 'gray' }));
    $('input', list.lastElementChild).focus();
  };
  list.onclick = (event) => {
    const el = event.target.closest('[data-lb]');
    if (event.target.closest('[data-rm]')) el.remove();
    if (event.target.closest('[data-up]')) el.previousElementSibling?.before(el);
  };
  list.onchange = (event) => { if (event.target.tagName === 'SELECT') $('.dot', event.target.closest('[data-lb]')).className = `dot c-${event.target.value}`; };
  return form;
}

function openHistory() {
  show('History', S.history.length ? `<ul class="hist">${S.history.map((h) => `<li class="${h.undone ? 'undone' : ''}">${esc(h.what)}<div class="meta">${esc(h.who)}, ${new Date(h.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}${h.undone ? ', undone' : ''}</div></li>`).join('')}</ul>` : '<p class="muted">No changes yet.</p>',
    ui.view ? '' : `<button class="btn" type="button" id="hRedo" ${S.can_redo ? '' : 'disabled'}>Redo</button><button class="btn" type="button" id="hUndo" ${S.can_undo ? '' : 'disabled'}>Undo the newest</button>`);
  for (const [id, action] of [['#hUndo', 'undo'], ['#hRedo', 'redo']]) $(id)?.addEventListener('click', async () => { await act(action, {}, { quiet: true }); openHistory(); });
}

function openExport() {
  show('Export', '<p>JSON holds everything and can be imported again. CSV opens in a spreadsheet.</p><div class="row"><a class="btn primary" href="api/export?format=json" download>Export JSON</a><a class="btn" href="api/export?format=csv" download>Export CSV</a></div>');
}

/* Excel saves a CSV in the computer's own character set rather than UTF-8, and
   its "Unicode text" in UTF-16. */
function decoded(bytes) {
  const [a, b] = new Uint8Array(bytes);
  try { return new TextDecoder(a === 0xFF && b === 0xFE ? 'utf-16le' : 'utf-8', { fatal: true }).decode(bytes); } catch { return new TextDecoder('windows-1252').decode(bytes); }
}

function openImport() {
  let text = '';
  const form = show('Import a file', `<p>A JSON or CSV file: an export from Boxes, or any list whose first row names its columns (name, due, label, cost, hours and so on).</p>
    <input type="file" id="file" accept=".csv,.tsv,.txt,.json,text/csv,text/plain,application/json" aria-label="File"><div id="found"></div>`,
  '<button class="btn" type="button" data-close>Cancel</button><button class="btn primary" id="go" disabled>Import</button>',
  async (f) => {
    $('#go').disabled = true;
    try {
      const result = await ask('api/import', { text, go: true, replace: !!f.elements.replace?.checked });
      dialog.close(); toast(result.message, result.entry); await refresh(true);
    } catch (err) { $('#found').innerHTML = `<p class="bad">${esc(err.message)}</p>`; }
  });
  $('#file', form).onchange = async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    $('#go').disabled = true;
    try {
      text = decoded(await file.arrayBuffer());
      const p = await ask('api/import', { text });
      $('#found').innerHTML = `<div class="stack"><p><strong>${count(p.boxes)}</strong>: ${p.open} open, ${p.done} finished.${p.labels.length ? ` Labels: ${esc(p.labels.join(', '))}.` : ''}</p>
        <p class="meta">Starts with: ${esc(p.sample.slice(0, 3).join(', '))}</p>
        ${p.already ? `<p>${p.already} of these are here already and will be replaced by the file's copy.</p>` : ''}
        ${p.skipped ? `<p>${p.skipped} rows have no name and will be left out.</p>` : ''}
        ${p.undated ? `<p class="bad">${p.undated} due dates could not be read. Those boxes will have no date.</p>` : ''}
        ${p.unread ? `<p class="bad">${p.unread} costs or hours could not be read and will be left out.</p>` : ''}
        ${S.boxes.length ? '<label class="toggle"><input type="checkbox" name="replace">Delete the boxes here first</label>' : ''}</div>`;
      $('#go').disabled = false;
    } catch (err) { $('#found').innerHTML = `<p class="bad">${esc(err.message)}</p>`; }
  };
}

/* -- clicks ------------------------------------------------------------------- */
const boxById = (id) => S.boxes.find((b) => b.id === id);
let dragged = false;   // the click that ends a drag is not a click

main.addEventListener('click', (event) => {
  if (dragged) return;
  const t = event.target;
  const box = boxById(t.closest('[data-id]')?.dataset.id);
  const what = t.closest('[data-do]')?.dataset.do;
  if (what === 'open') return openBox(box);
  if (what === 'more') return boxMenu(t.closest('.more'), box);
  if (what === 'pick') {
    const all = shownIds();
    if (event.shiftKey && all.includes(lastPick)) { const [x, y] = [all.indexOf(lastPick), all.indexOf(box.id)].sort((m, n) => m - n); all.slice(x, y + 1).forEach((id) => picked.add(id)); }
    else if (!picked.delete(box.id)) picked.add(box.id);
    lastPick = box.id; return draw();
  }
  if (what === 'picking') { picked = picked ? null : new Set(); lastPick = null; return draw(); }
  if (what === 'late') return void act('many', { ids: S.boxes.filter((b) => overdue(b) && !b.pinned && matches(b)).map((b) => b.id), set: { date: S.today } });
  if (what === 'arrange') {
    return openPop(t.closest('button'), ['Group by', ...Object.entries(GROUPS).map(([v, w]) => [tickIf(ui.group === v), w, () => { keep('group', v); draw(); }]),
      null, 'Sort by', ...Object.entries(SORTS).map(([v, [w]]) => [tickIf(ui.sort === v), w, () => { keep('sort', v); draw(); }])]);
  }
  if (what === 'new') {
    const line = $('#quick').value;
    const { parts, ...found } = readQuick(line.trim()); const date = found.date || $('#quickForm').dataset.day || null;
    return openBox(null, { ...found, date }, () => { if ($('#quick')?.value === line) { $('#quick').value = ''; drawParts(); } });
  }
  if (what === 'import') return openImport();
  if (what === 'clear') { ui.search = ''; ui.label = null; return draw(); }
  if (what === 'edit-on') { keep('view', false); return draw(); }
  const part = t.closest('[data-part]');
  if (part) { kept.add(part.dataset.part); drawParts(); $('#quick').focus(); return; }
  const f = t.closest('[data-fold]');
  if (f) { keep('folds', { ...ui.folds, [f.dataset.fold]: f.getAttribute('aria-expanded') === 'true' }); return draw(); }
  const chip = t.closest('[data-chip]');
  if (chip) { ui.label = ui.label === chip.dataset.chip ? null : chip.dataset.chip; return draw(); }
  const which = t.closest('[data-show]');
  if (which) { keep('show', which.dataset.show); if (picked) picked = new Set(); return draw(); }
  const measure = t.closest('[data-measure]');
  if (measure) { keep('measure', measure.dataset.measure); return draw(); }
  const cal = t.closest('[data-cal]');
  if (cal) { const n = Number(cal.dataset.cal); ui.month = n ? addMonths(ui.month || S.today.slice(0, 7), n) : null; ui.day = null; return draw(); }
  const d = t.closest('[data-day]');
  if (d && d.classList.contains('day')) { ui.day = d.dataset.day; return draw(); }
});
main.addEventListener('change', (event) => {
  const t = event.target;
  const id = t.closest('[data-id]')?.dataset.id;
  if (t.dataset.do === 'check') { t.closest('[data-id]').classList.toggle('done', t.checked); act(t.checked ? 'complete' : 'reopen', { box: id }); }
  if (t.dataset.slide !== undefined) { sliding = null; act('progress', { box: id, progress: Number(t.value) }, { quiet: Number(t.value) < 100 }); }
});
main.addEventListener('input', (event) => {
  if (event.target.id === 'search') { ui.search = event.target.value; drawFound(); }
  if (event.target.dataset.slide !== undefined) { sliding = event.target; event.target.nextElementSibling.textContent = `${event.target.value}%`; event.target.style.setProperty('--at', `${event.target.value}%`); }
  if (event.target.id === 'quick') drawParts();
});
// A slider let go where it was taken hold of sends no `change`, so nothing else
// says it is no longer held. One the browser took over goes back to there.
main.addEventListener('pointerdown', (event) => { if (event.target.dataset.slide !== undefined) heldAt = event.target.value; });
for (const end of ['pointerup', 'pointercancel']) {
  addEventListener(end, () => setTimeout(() => {
    if (sliding && end === 'pointercancel') sliding.value = heldAt;
    if (sliding?.value === heldAt) { sliding = null; draw(); }
  }));
}
main.addEventListener('submit', async (event) => {
  event.preventDefault();
  const input = $('#quick'); const text = input.value.trim();
  if (!text) return input.focus();
  const { parts, ...found } = readQuick(text);
  if (!found.text) return toast('Add a few words to say what it is.', null, true);
  input.value = ''; drawParts();
  const added = await act('add', { date: event.target.dataset.day || null, ...(ui.label && { label: ui.label }), ...found });
  if (!added && $('#quick')) { $('#quick').value = text; drawParts(); }
  $('#quick')?.focus();
});
main.addEventListener('keydown', (event) => {
  // Alt and an arrow move the focused box past its neighbour.
  const row = event.target.closest?.('.boxrow[data-drag="row"]');
  if (!row || !event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key) || ui.view || ui.group !== 'date' || ui.sort !== 'own' || ui.tab !== 'list') return;
  event.preventDefault();
  const up = event.key === 'ArrowUp';
  const rows = $$('.boxrow[data-drag="row"]'); const beside = rows[rows.indexOf(row) + (up ? -1 : 1)];
  if (beside) act('move', { box: row.dataset.id, date: boxById(beside.dataset.id).date, [up ? 'before' : 'after']: beside.dataset.id }, { quiet: true });
});

for (const nav of $$('.tabs')) nav.onclick = (event) => { const tab = event.target.closest('.tab'); if (tab && S) { keep('tab', tab.dataset.tab); draw(); scrollTo(0, 0); } };
$('#fab').onclick = () => { if (S) openBox(null, { date: ui.tab === 'calendar' ? ui.day || S.today : null }); };
$('#undo').onclick = () => act('undo');
$('#redo').onclick = () => act('redo');
$('#menuBtn').onclick = (event) => {
  if (!S) return;
  const edits = ui.view ? [] : [['tag', 'Labels', openLabels], ['down', 'Import a file', openImport]];
  openPop(event.currentTarget, [...edits, ['up', 'Export', openExport], ['history', 'History', openHistory],
    ['info', `What's new in v${S.version}`, () => bruhChangelog.open()], null,
    ['eye', ui.view ? 'Allow editing on this device' : 'View only on this device', () => { keep('view', !ui.view); draw(); }], null, 'Theme',
    ...[['auto', 'Same as this device'], ['light', 'Light'], ['dark', 'Dark']].map(([v, t]) => [tickIf(ui.theme === v), t, () => { keep('theme', v); paint(); }])]);
};
document.addEventListener('pointerdown', (event) => { if (popFrom && !pop.contains(event.target) && !popFrom.contains(event.target)) closePop(); });
addEventListener('scroll', () => closePop(), { passive: true });
addEventListener('resize', () => closePop());
pop.addEventListener('keydown', (event) => {
  if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  event.preventDefault();
  const all = $$('button', pop); const n = all.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
  all[(n + all.length) % all.length].focus();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') { if (popFrom) closePop(true); else if (picked && !dialog.open) { picked = null; draw(); } endDrag(false); }
  if (!S || dialog.open || popFrom || event.target.matches('input:not([type="checkbox"]):not([type="range"]), textarea, select')) return;
  const key = event.key.toLowerCase();
  if (event.ctrlKey || event.metaKey) {
    if (!ui.view && (key === 'z' || key === 'y')) { event.preventDefault(); act(key === 'y' || event.shiftKey ? 'redo' : 'undo'); }
    return;
  }
  if (event.altKey) return;
  if (key === 'n' && !ui.view) { event.preventDefault(); if ($('#quick')) $('#quick').focus(); else openBox(null); }
  if (key === '/') { event.preventDefault(); if (ui.tab !== 'list') { keep('tab', 'list'); draw(); } $('#search')?.focus(); }
  const tab = { 1: 'list', 2: 'calendar', 3: 'totals' }[key];
  if (tab) { keep('tab', tab); draw(); }
});

/* -- dragging -------------------------------------------------------------------
   Pointer events, so a finger works like a mouse. A mouse drags at once; a
   finger holds the box for a moment first, because a finger that moves
   straight away is scrolling. */
const HOLD_MS = 350;
main.addEventListener('pointerdown', (event) => {
  const el = event.target.closest('[data-drag]');
  dragged = false;
  if (!el?.dataset.drag || ui.view || event.button || drag || event.target.closest('input, .more')) return;
  const start = { el, id: el.dataset.id, x: event.clientX, y: event.clientY, pointer: event.pointerId };
  const mouse = event.pointerType === 'mouse';
  const hold = mouse ? 0 : setTimeout(() => { if (el.isConnected) { beginDrag(start); navigator.vibrate?.(10); } }, HOLD_MS);
  const move = (e) => {
    if (e.pointerId !== start.pointer) return;
    if (!drag && dragged) return;  // Escape ended it, with the button still down
    if (!drag && Math.hypot(e.clientX - start.x, e.clientY - start.y) > (mouse ? 5 : 10)) { if (mouse) beginDrag(start); else return off(); }
    if (drag) { drag.x = e.clientX; drag.y = e.clientY; aim(); }
  };
  const stop = (e) => { if (e.pointerId === start.pointer) { off(); endDrag(e.type === 'pointerup'); setTimeout(() => { dragged = false; }); } };
  const off = () => { clearTimeout(hold); removeEventListener('pointermove', move); removeEventListener('pointerup', stop); removeEventListener('pointercancel', stop); };
  addEventListener('pointermove', move); addEventListener('pointerup', stop); addEventListener('pointercancel', stop);
});
main.addEventListener('dragstart', (event) => event.preventDefault());
// While a finger holds a box, the page must not scroll and no menu may open.
document.addEventListener('touchmove', (event) => { if (drag) event.preventDefault(); }, { passive: false });
main.addEventListener('contextmenu', (event) => { if (event.pointerType === 'touch' && event.target.closest('[data-drag]')) event.preventDefault(); });

function beginDrag({ el, id, x, y }) {
  const at = el.getBoundingClientRect();
  const ghost = el.cloneNode(true);
  ghost.classList.add('ghost'); ghost.style.width = `${at.width}px`; ghost.style.height = `${at.height}px`;
  document.body.append(ghost);
  el.classList.add('dragging'); document.body.classList.add('drags');
  dragged = true;
  closePop();
  drag = { el, id, ghost, dx: x - at.left, dy: y - at.top, x, y, box: boxById(id), target: null };
  if (ui.tab === 'list') {
    const ym = S.today.slice(0, 7);
    const spots = [...(drag.box.pinned ? [] : [['active', 'Active']]), [S.today, 'Today'], [`${addMonths(ym, 1)}-01`, monthName(addMonths(ym, 1))], [`${addMonths(ym, 2)}-01`, monthName(addMonths(ym, 2))], ...(drag.box.date ? [['none', 'No date']] : [])];
    $('#dropbar').innerHTML = spots.map(([v, t]) => `<span data-spot="${v}">${t}</span>`).join('');
    $('#dropbar').hidden = false;
  }
  const scroll = () => {
    if (!drag) return;
    const edge = 72;
    if (drag.y < edge) scrollBy(0, (drag.y - edge) / 5);
    if (drag.y > innerHeight - edge && !$('#dropbar').contains(document.elementFromPoint(drag.x, drag.y))) scrollBy(0, (drag.y - innerHeight + edge) / 5);
    aim(); requestAnimationFrame(scroll);
  };
  requestAnimationFrame(scroll);
}

/* What is under the pointer, as the change that dropping there would make. */
function aim() {
  drag.ghost.style.left = `${drag.x - drag.dx}px`; drag.ghost.style.top = `${drag.y - drag.dy}px`;
  $$('.drop-before, .drop-after, .drop-on').forEach((el) => el.classList.remove('drop-before', 'drop-after', 'drop-on'));
  drag.target = null;
  const under = document.elementFromPoint(drag.x, drag.y);
  const box = drag.box;
  const hit = (sel) => under?.closest(sel);
  const mark = (el, cls, target) => { el.classList.add(cls); drag.target = target; };
  const beside = (el, all) => all.clientWidth > el.offsetWidth * 1.5;
  const half = (el, across) => { const r = el.getBoundingClientRect(); return across ? drag.x < r.left + r.width / 2 : drag.y < r.top + r.height / 2; };
  // An Active box dropped in the list is set aside there.
  const place = (to) => () => act('move', { box: box.id, pinned: false, ...to });
  let el;
  if ((el = hit('[data-spot]'))) {
    const v = el.dataset.spot;
    return mark(el, 'drop-on', v === 'active' ? () => act('pin', { box: box.id }) : place({ date: v === 'none' ? null : v }));
  }
  if ((el = hit('.day[data-day]'))) return mark(el, 'drop-on', () => act('move', { box: box.id, date: el.dataset.day }));
  if ((el = hit('[data-active]'))) {
    const over = hit('.card[data-id]');
    if (!over || over.dataset.id === box.id) { if (!box.pinned) mark(el, 'drop-on', () => act('pin', { box: box.id })); return; }
    const first = half(over, beside(over, el));
    return mark(over, first ? 'drop-before' : 'drop-after', () => {
      const ids = S.boxes.filter((b) => b.pinned && !b.completed && b.id !== box.id).sort((a, b) => a.pin_order - b.pin_order).map((b) => b.id);
      ids.splice(ids.indexOf(over.dataset.id) + (first ? 0 : 1), 0, box.id);
      act('order_active', { ids, ...(!box.pinned && { pin: box.id }) }, { quiet: true });
    });
  }
  if (ui.tab !== 'list') return;
  const row = hit('#groups .boxrow'); const head = hit('#groups [data-fold]');
  if (ui.show === 'done' || ui.group === 'none') return;
  if (ui.group !== 'date') {
    const field = ui.group; const over = row && boxById(row.dataset.id);
    if (!over && !head) return;
    const value = over ? over[field] : head.dataset[field] || (field === 'label' ? null : '');
    if (value !== box[field]) mark(row || head, 'drop-on', () => act('update', { box: box.id, [field]: value }));
    return;
  }
  if (row && row.dataset.id !== box.id) {
    const over = boxById(row.dataset.id);
    if (over.completed) return;
    const first = half(row);
    if (ui.sort !== 'own') { if (over.date !== box.date || box.pinned) mark(row, 'drop-on', place({ date: over.date })); return; }
    return mark(row, first ? 'drop-before' : 'drop-after', place({ date: over.date, [first ? 'before' : 'after']: over.id }));
  }
  if (head?.dataset.date) mark(head, 'drop-on', place({ date: head.dataset.date === 'none' ? null : head.dataset.date, first: true }));
}

function endDrag(drop) {
  if (!drag) return;
  const { ghost, el, target } = drag;
  ghost.remove(); el.classList.remove('dragging'); document.body.classList.remove('drags'); $('#dropbar').hidden = true;
  $$('.drop-before, .drop-after, .drop-on').forEach((x) => x.classList.remove('drop-before', 'drop-after', 'drop-on'));
  drag = null;
  if (drop && target) target(); else draw();
}

/* -- the theme, and starting ------------------------------------------------------ */
const darkDevice = matchMedia('(prefers-color-scheme: dark)');
const paint = () => { document.documentElement.dataset.theme = ui.theme === 'auto' ? (darkDevice.matches ? 'dark' : 'light') : ui.theme; $('#themeColor').content = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(); };
darkDevice.addEventListener('change', paint);
paint();

async function poll() {
  if (!document.hidden) {
    try { await refresh(); } catch (err) { if (!S) $('#loading').textContent = err.message; }
  }
}
poll();
setInterval(poll, 5000);
document.addEventListener('visibilitychange', poll);
