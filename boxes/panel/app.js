/* Boxes: the page. The app holds the boxes and every rule about them; the page
   draws what /api/state answers and asks /api/act for each change. */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const main = $('#main');
const dialog = $('#dialog');

let S = null;          // the last state answered
let drag = null;       // what is being dragged
let sliding = false;   // a progress slider is held

const store = {
  get: (key, other) => { try { return JSON.parse(localStorage.getItem('boxes.' + key)) ?? other; } catch { return other; } },
  set: (key, value) => { try { localStorage.setItem('boxes.' + key, JSON.stringify(value)); } catch { /* private window */ } },
};
const ui = {
  tab: store.get('tab', 'list'), group: store.get('group', 'date'), done: store.get('done', false),
  folds: store.get('folds', {}), view: store.get('view', false), theme: store.get('theme', 'auto'),
  measure: store.get('measure', 'boxes'), search: '', label: null, month: null, day: null,
};
const keep = (key, value) => { ui[key] = value; store.set(key, value); };

/* -- words and numbers ---------------------------------------------------- */
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const day = (iso) => new Date(`${iso}T12:00:00`);
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const fmtDay = (value) => day(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(value.slice(0, 4) !== S.today.slice(0, 4) && { year: 'numeric' }) });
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
  $('#toasts').append(el);
  while ($('#toasts').children.length > 3) $('#toasts').firstChild.remove();
  setTimeout(() => el.remove(), bad ? 9000 : 6000);
}

/* -- drawing --------------------------------------------------------------- */
function draw() {
  if (!S || drag || sliding) return;
  document.body.classList.toggle('view', ui.view);
  $('#viewItem').textContent = ui.view ? 'Allow editing on this device' : 'View only on this device';
  $('#undo').disabled = !S.can_undo;
  $('#redo').disabled = !S.can_redo;
  for (const tab of $$('.tab')) tab.setAttribute('aria-selected', tab.dataset.tab === ui.tab);
  const held = document.activeElement?.dataset?.key;
  const typing = document.activeElement?.id === 'search' || document.activeElement?.id === 'quick'
    ? { id: document.activeElement.id, at: document.activeElement.selectionStart } : null;
  const quick = $('#quick')?.value || '';
  const notice = ui.view ? '<div class="notice"><span>View only on this device.</span><button class="btn small" data-do="edit-on">Allow editing</button></div>' : '';
  main.innerHTML = notice + ({ list: drawList, calendar: drawCalendar, totals: drawTotals }[ui.tab] || drawList)();
  if ($('#quick')) $('#quick').value = quick;
  if (typing) { const el = $(`#${typing.id}`); el?.focus(); el?.setSelectionRange(typing.at, typing.at); }
  else if (held) $(`[data-key="${CSS.escape(held)}"]`)?.focus({ preventScroll: true });
}

function matches(box) {
  if (ui.label === '' ? box.label : ui.label && box.label !== ui.label) return false;
  const hay = `${box.text} ${box.notes} ${box.area} ${labelOf(box)?.name || ''} ${box.steps.map((s) => s.text).join(' ')}`.toLowerCase();
  return ui.search.toLowerCase().split(/\s+/).every((word) => hay.includes(word));
}

function metaOf(box) {
  const out = [];
  if (box.completed && doneDay(box)) out.push(`Finished ${fmtDay(doneDay(box))}`);
  else if (box.date) out.push(overdue(box) ? `<span class="bad">Overdue, ${fmtDay(box.date)}</span>` : box.date === S.today ? '<strong>Today</strong>' : fmtDay(box.date));
  if (box.steps.length) out.push(`${box.steps.filter((s) => s.done).length} of ${count(box.steps.length, 'step', 'steps')}`);
  if (box.progress > 0 && !box.completed) out.push(`${box.progress}%`);
  if (box.hours) out.push(hours(box.hours));
  if (box.cost) out.push(money(box.cost));
  if (box.area) out.push(esc(box.area));
  if (box.repeat) out.push(`↻ ${repeatWords(box.repeat)}`);
  if (box.notes) out.push('Notes');
  if (labelOf(box)) out.push(esc(labelOf(box).name));
  return out.map((x) => `<span>${x}</span>`).join('');
}

function rowHtml(box) {
  const name = esc(box.text);
  return `<div class="boxrow ${colorOf(box)}${box.completed ? ' done' : ''}" data-id="${box.id}" data-drag="${box.completed ? '' : 'row'}">
    ${box.completed ? '' : '<button class="handle" tabindex="-1" aria-hidden="true">⠿</button>'}
    <input type="checkbox" class="edit" data-do="check" data-key="c${box.id}" ${box.completed ? 'checked' : ''} aria-label="Finished: ${name}">
    <button class="open" data-do="open" data-key="o${box.id}"><span class="words">${name}</span><span class="meta num">${metaOf(box)}</span></button>
    ${box.completed ? '' : `<button class="pin" data-do="pin" data-key="p${box.id}" title="Move to Active">${box.pinned ? 'Active' : 'Start'}</button>`}
  </div>`;
}

function activeHtml(box) {
  const name = esc(box.text);
  return `<div class="card ${colorOf(box)}" data-id="${box.id}" data-drag="card">
    <div class="active-top"><button class="handle" tabindex="-1" aria-hidden="true">⠿</button>
      <button class="open" data-do="open" data-key="a${box.id}">${name}</button>
      <button class="pin" data-do="pin" data-key="u${box.id}" title="Back to the list">Set aside</button></div>
    <div class="slide"><input type="range" min="0" max="100" step="5" value="${box.progress}" data-key="s${box.id}" data-slide aria-label="Progress of ${name}" ${ui.view ? 'disabled' : ''}>
      <output class="num">${box.progress}%</output></div>
    <div class="meta num row">${metaOf({ ...box, progress: 0 })}</div>
  </div>`;
}

const totalsOf = (list) => [count(list.length), sum(list, 'hours') && hours(sum(list, 'hours')), sum(list, 'cost') && money(sum(list, 'cost'))].filter(Boolean).join(' · ');

function fold(key, title, list, shut, target = '') {
  const open = !(ui.folds[key] ?? shut);
  return [open, `<button class="fold" data-fold="${esc(key)}" data-key="f${esc(key)}" data-shut="${shut ? 1 : ''}" aria-expanded="${open}" ${target}><span>${esc(title)}</span><span class="meta num">${totalsOf(list)}</span></button>`];
}

function monthHtml(key, title, list, shut, target) {
  const [open, button] = fold(key, title, list, shut, target);
  return `<section class="month"><h3>${button}</h3>${open ? list.map(rowHtml).join('') : ''}</section>`;
}

function filterBar() {
  const used = new Set(S.boxes.filter((b) => ui.done || !b.completed).map((b) => b.label));
  const chips = S.labels.filter((l) => used.has(l.id) || ui.label === l.id).map((l) => `<button class="chip c-${l.color}" data-chip="${l.id}" data-key="l${l.id}" aria-pressed="${ui.label === l.id}"><i class="dot"></i>${esc(l.name)}</button>`);
  if (used.has(null)) chips.push(`<button class="chip c-none" data-chip="" data-key="lnone" aria-pressed="${ui.label === ''}"><i class="dot"></i>No label</button>`);
  return `<div class="stack">
    <div class="row"><input id="search" class="grow" type="search" placeholder="Search" aria-label="Search boxes" value="${esc(ui.search)}">
      <label class="toggle">Group by <select id="group">${[['date', 'Date'], ['label', 'Label'], ['area', 'Room']].map(([v, t]) => `<option value="${v}" ${ui.group === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
      <label class="toggle"><input type="checkbox" id="showDone" ${ui.done ? 'checked' : ''}>Show finished</label></div>
    ${chips.length > 1 ? `<div class="chips">${chips.join('')}</div>` : ''}</div>`;
}

const quickAdd = (day_) => `<form class="quick edit" id="quickForm" data-day="${day_ || ''}"><input id="quick" maxlength="500" placeholder="${day_ ? `Add a box for ${fmtDay(day_)}` : 'Add a box'}" aria-label="Add a box" autocomplete="off"><button class="btn primary">Add</button><button class="btn" type="button" data-do="new">Details</button></form>`;

function drawList() {
  const open = S.boxes.filter((b) => !b.completed);
  if (!S.boxes.length) {
    return `${quickAdd()}<div class="empty"><h2>No boxes yet</h2><p>A box is anything you plan to do: a repair, a project, something to buy.<br>Add one above, or bring in a file with ⋯ › Import a file.</p></div>`;
  }
  const late = open.filter(overdue).length;
  const facts = [count(open.length, 'open box', 'open boxes'), sum(open, 'hours') && hours(sum(open, 'hours')), sum(open, 'cost') && money(sum(open, 'cost'))].filter(Boolean).join(' · ');
  const active = open.filter((b) => b.pinned && matches(b)).sort((a, b) => a.pin_order - b.pin_order);
  const rest = S.boxes.filter((b) => !(b.pinned && !b.completed) && (ui.done || !b.completed) && matches(b));
  let body = '';
  if (ui.group === 'date') body = byDate(rest);
  else if (ui.group === 'label') {
    const groups = [...S.labels.map((l) => [l.id, l.name]), [null, 'No label']];
    body = groups.map(([id, name]) => [id, name, rest.filter((b) => b.label === id)]).filter(([, , list]) => list.length)
      .map(([id, name, list]) => monthHtml(`label:${id}`, name, list, false, `data-label="${id || ''}"`)).join('');
  } else {
    const names = [...new Set(rest.map((b) => b.area))].sort((a, b) => (!a) - (!b) || a.localeCompare(b));
    body = names.map((name) => monthHtml(`area:${name}`, name || 'No room', rest.filter((b) => b.area === name), false, `data-area="${esc(name)}"`)).join('');
  }
  if (!rest.length && !active.length) body = `<p class="empty">${ui.search || ui.label !== null ? 'No boxes match.' : 'Everything is finished.'}</p>`;
  return `${quickAdd()}<p class="muted num">${facts}${late ? ` · <span class="bad">${late} overdue</span>` : ''}</p>
    ${active.length ? `<section class="stack"><h2>Active</h2><div class="active" data-active>${active.map(activeHtml).join('')}</div></section>` : ''}
    ${filterBar()}<div class="stack" id="groups">${body}</div>`;
}

function byDate(list) {
  const now = S.today;
  const when = (b) => (b.completed ? doneDay(b) : b.date);
  const dated = list.filter(when).sort((a, b) => when(a).localeCompare(when(b)) || a.sort_order - b.sort_order);
  const undated = list.filter((b) => !when(b)).sort((a, b) => a.completed - b.completed || a.sort_order - b.sort_order);
  const standing = (some) => some.some((b) => !b.completed);
  let out = '';
  for (const year of [...new Set(dated.map((b) => when(b).slice(0, 4)))]) {
    const inYear = dated.filter((b) => when(b).startsWith(year));
    const [open, button] = fold(`y:${year}`, year, inYear, !standing(inYear) && year !== now.slice(0, 4));
    out += `<section class="year"><h2>${button}</h2>`;
    if (open) {
      for (const ym of [...new Set(inYear.map((b) => when(b).slice(0, 7)))]) {
        const inMonth = inYear.filter((b) => when(b).startsWith(ym));
        out += monthHtml(`m:${ym}`, monthName(ym), inMonth, !standing(inMonth) && ym !== now.slice(0, 7), `data-month="${ym}"`);
      }
    }
    out += '</section>';
  }
  if (undated.length) out += monthHtml('none', 'No date', undated, false, 'data-month="none"');
  return out;
}

/* -- the calendar ----------------------------------------------------------- */
function drawCalendar() {
  const ym = ui.month || S.today.slice(0, 7);
  const picked = ui.day || (S.today.startsWith(ym) ? S.today : null);
  const first = day(`${ym}-01`);
  const weekStart = (() => { try { const l = new Intl.Locale(navigator.language); return (l.getWeekInfo?.() || l.weekInfo).firstDay % 7; } catch { return 0; } })();
  const start = new Date(first); start.setDate(1 - ((first.getDay() - weekStart + 7) % 7));
  const byDay = {};
  for (const b of S.boxes) { const d = b.completed ? doneDay(b) : b.date; if (d && matches(b)) (byDay[d] ??= []).push(b); }
  let cells = '';
  for (let i = 0; i < 7; i++) { const d = new Date(start); d.setDate(d.getDate() + i); cells += `<div class="cal-head">${d.toLocaleDateString(undefined, { weekday: 'short' })}</div>`; }
  const weeks = Math.ceil((((first.getDay() - weekStart + 7) % 7) + new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()) / 7);
  for (let i = 0; i < weeks * 7; i++) {
    const d = new Date(start); d.setDate(d.getDate() + i);
    const key = iso(d); const list = byDay[key] || [];
    cells += `<div class="day${key.startsWith(ym) ? '' : ' out'}${key === S.today ? ' today' : ''}${key === picked ? ' sel' : ''}" data-day="${key}">
      <button class="day-n num" data-key="d${key}" aria-label="${fmtDay(key)}, ${count(list.length)}">${d.getDate()}</button>
      ${list.slice(0, 4).map((b) => `<button class="calbox ${colorOf(b)}${b.completed ? ' done' : ''}" data-id="${b.id}" data-drag="${b.completed ? '' : 'cal'}" data-do="open" title="${esc(b.text)}">${esc(b.text)}</button>`).join('')}
      ${list.length > 4 ? `<span class="meta">+${list.length - 4} more</span>` : ''}</div>`;
  }
  const list = picked ? byDay[picked] || [] : [];
  return `<div class="row"><h2 class="grow">${monthName(ym)} ${ym.slice(0, 4)}</h2>
      <button class="btn" data-cal="-1" data-key="cal-" aria-label="Previous month">‹</button><button class="btn" data-cal="0" data-key="cal0">Today</button><button class="btn" data-cal="1" data-key="cal+" aria-label="Next month">›</button></div>
    <div class="cal">${cells}</div>
    ${picked ? `<section class="stack"><h2>${day(picked).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}</h2>${quickAdd(picked)}${list.length ? list.map(rowHtml).join('') : '<p class="muted">Nothing on this day.</p>'}</section>` : ''}`;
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
  const when = (b) => (b.completed ? doneDay(b) : b.date) || '';
  const years = [...new Set(S.boxes.map((b) => when(b).slice(0, 4)))].sort().reverse().map((y) => [y || 'No date', S.boxes.filter((b) => when(b).slice(0, 4) === y)]);
  return `<div class="tiles">${tiles.map(([t, v, s]) => `<div class="card tile"><span class="meta">${t}</span><strong class="num">${v}</strong><span class="meta num">${s}</span></div>`).join('')}</div>
    <section class="card stack"><div class="row"><h3 class="grow">Finished, last 12 months</h3><label class="toggle"><span class="sr">Show</span><select id="measure">${Object.entries(MEASURES).map(([k, [t]]) => `<option value="${k}" ${ui.measure === k ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
      <div class="bars" role="img" aria-label="${name} finished each month: ${months.map(([ym, n]) => `${monthName(ym)} ${words(n)}`).join(', ')}">${months.map(([ym, n]) => `<div tabindex="0"><span class="tip">${monthName(ym)} ${ym.slice(0, 4)}: ${words(n)}</span>${n === top && n ? `<span class="meta num">${words(n)}</span>` : ''}<i style="height:${n ? Math.max(1, (n / top) * 85) : 0}%"></i></div>`).join('')}</div>
      <div class="bar-x meta">${months.map(([ym]) => `<span>${monthName(ym, false).slice(0, 3)}</span>`).join('')}</div></section>
    <section class="card stack"><h3>By label</h3>${table(labels, 'Label')}</section>
    <section class="card stack"><h3>By year</h3>${table(years, 'Year')}<p class="meta">A finished box counts in the year it was finished. One with no finish date counts by its due date.</p></section>`;
}

/* -- the dialogs --------------------------------------------------------------- */
function show(title, body, foot, submit) {
  dialog.innerHTML = `<form method="dialog"><div class="dlg-head"><h2>${title}</h2><button class="icon" type="button" data-close aria-label="Close">×</button></div>
    <div class="dlg-body">${body}</div>${foot ? `<div class="dlg-foot">${foot}</div>` : ''}</form>`;
  const form = $('form', dialog);
  form.onsubmit = (event) => { event.preventDefault(); submit?.(form); };
  $$('[data-close]', dialog).forEach((b) => { b.onclick = () => dialog.close(); });
  if (!dialog.open) dialog.showModal();
  return form;
}
dialog.addEventListener('pointerdown', (event) => { if (event.target === dialog) dialog.close(); });

const stepLine = (step = { id: '', text: '', done: false }) => `<div class="line" data-step="${esc(step.id)}"><input type="checkbox" ${step.done ? 'checked' : ''} aria-label="Step done"><input maxlength="200" value="${esc(step.text)}" placeholder="A step" aria-label="Step"><button class="icon edit" type="button" data-drop-step aria-label="Remove this step">×</button></div>`;

function openBox(box, preset = {}) {
  const b = box || { text: '', notes: '', label: ui.label || null, area: '', date: null, start_date: null, completed_date: null, completed: false, hours: 0, cost: 0, hours_spent: null, cost_spent: null, progress: 0, repeat: null, steps: [], ...preset };
  const field = (name, title, html) => `<label class="field"><span>${title}</span>${html.replace('@', `name="${name}"`)}</label>`;
  const number = (name, title, value, step) => field(name, title, `<input @ type="number" min="0" step="${step}" inputmode="decimal" value="${value || (value === 0 && box && name.endsWith('spent') ? 0 : '')}">`);
  const date = (name, title) => field(name, title, `<input @ type="date" value="${b[name] || ''}">`);
  const r = b.repeat;
  // Sent only when the slider was moved: it rounds to 5, and the steps have their own say.
  let moved = false;
  const form = show(box ? 'Box' : 'New box', `
    ${field('text', 'What', `<input @ required maxlength="500" value="${esc(b.text)}" autocomplete="off">`)}
    <div class="grid2">
      ${field('label', 'Label', `<select @><option value="">No label</option>${S.labels.map((l) => `<option value="${l.id}" ${b.label === l.id ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select>`)}
      ${field('area', 'Room', `<input @ list="areas" maxlength="80" value="${esc(b.area)}" autocomplete="off">`)}
      ${date('date', 'Due')}
      <div class="field"><span>Repeat</span><div class="line"><select name="unit" aria-label="Repeat">${[['', 'Never'], ['day', 'Days'], ['week', 'Weeks'], ['month', 'Months'], ['year', 'Years']].map(([v, t]) => `<option value="${v}" ${(r?.unit || '') === v ? 'selected' : ''}>${t}</option>`).join('')}</select><input class="every" name="every" type="number" min="1" max="365" value="${r?.every || 1}" aria-label="How many"></div></div>
      ${number('hours', 'Hours, planned', b.hours, '0.25')}${number('cost', 'Cost, planned', b.cost, '0.01')}
      ${number('hours_spent', 'Hours, actual', b.hours_spent, '0.25')}${number('cost_spent', 'Cost, actual', b.cost_spent, '0.01')}
    </div>
    <label class="toggle" id="fromDone"><input type="checkbox" name="from" ${r?.from === 'done' ? 'checked' : ''}>Count the next one from the day it is finished</label>
    <datalist id="areas">${[...new Set([...S.house.areas, ...S.boxes.map((x) => x.area).filter(Boolean)])].map((a) => `<option value="${esc(a)}">`).join('')}</datalist>
    <div class="field"><span>Progress</span><div class="slide"><input type="range" name="progress" min="0" max="100" step="5" value="${b.progress}" aria-label="Progress"><output class="num">${b.progress}%</output></div></div>
    <div class="field"><span>Steps</span><div class="stack" id="steps">${b.steps.map(stepLine).join('')}</div><div><button class="btn small edit" type="button" id="addStep">Add a step</button></div></div>
    ${field('notes', 'Notes', `<textarea @ rows="3" maxlength="10000">${esc(b.notes)}</textarea>`)}
    ${box ? `<div class="grid2">${date('start_date', 'Started')}${b.completed ? date('completed_date', 'Finished') : ''}</div><p class="meta">Added ${new Date(b.created_at).toLocaleDateString()}</p>` : ''}
    `,
  ui.view ? '' : `${box ? '<button class="btn danger" type="button" id="del">Delete</button>' : ''}<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">${box ? 'Save' : 'Add'}</button>`,
  async (f) => {
    const v = f.elements;
    const unit = v.unit.value;
    const next = {
      text: v.text.value.trim(), notes: v.notes.value.trim(), label: v.label.value || null, area: v.area.value.trim(),
      date: v.date.value || null, hours: Number(v.hours.value || 0), cost: Number(v.cost.value || 0),
      hours_spent: v.hours_spent.value === '' ? null : Number(v.hours_spent.value), cost_spent: v.cost_spent.value === '' ? null : Number(v.cost_spent.value),
      ...(moved && { progress: Number(v.progress.value) }),
      repeat: unit ? { every: Number(v.every.value || 1), unit, from: v.from.checked ? 'done' : 'due', ...(r?.day && { day: r.day }) } : null,
      steps: $$('[data-step]', f).map((el) => ({ id: el.dataset.step, text: $('input:not([type])', el)?.value.trim() || $$('input', el)[1].value.trim(), done: $('[type="checkbox"]', el).checked })).filter((s) => s.text),
      ...(v.start_date && { start_date: v.start_date.value || null }), ...(v.completed_date && { completed_date: v.completed_date.value || null }),
    };
    // Only what changed is sent, so two people on one box do not undo each other.
    const changed = Object.fromEntries(Object.entries(next).filter(([k, value]) => JSON.stringify(value) !== JSON.stringify(b[k])));
    if (box && !Object.keys(changed).length) { dialog.close(); return; }
    // A refused change leaves the dialog and what was typed in it as they were.
    if (await act(box ? 'update' : 'add', box ? { box: box.id, ...changed } : next)) dialog.close();
  });
  if (ui.view) $$('input, select, textarea', form).forEach((el) => { el.disabled = true; });
  const repeats = () => { const on = !!form.elements.unit.value; form.elements.every.hidden = !on; $('#fromDone').hidden = !on; };
  form.elements.unit.onchange = repeats; repeats();
  const steps = $('#steps');
  const fromSteps = () => {
    const all = $$('[data-step]', steps).filter((el) => $$('input', el)[1].value.trim());
    if (all.length) { const p = Math.round(all.filter((el) => $('input', el).checked).length / all.length * 20) * 5; form.elements.progress.value = p; $('.slide output', form).textContent = `${p}%`; moved = false; }
  };
  const addStep = () => { steps.insertAdjacentHTML('beforeend', stepLine()); $$('input', steps.lastElementChild)[1].focus(); };
  $('#addStep')?.addEventListener('click', addStep);
  steps.onclick = (event) => { if (event.target.closest('[data-drop-step]')) { event.target.closest('[data-step]').remove(); } };
  steps.onchange = (event) => { if (event.target.type === 'checkbox') fromSteps(); };
  steps.onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); addStep(); } };
  form.elements.progress.oninput = (event) => { moved = true; $('.slide output', form).textContent = `${event.target.value}%`; };
  $('#del')?.addEventListener('click', async () => { if (await act('delete', { box: box.id })) dialog.close(); });
  if (!box) form.elements.text.focus();
}

function openLabels() {
  const line = (l) => `<div class="line" data-lb="${l.id || ''}"><i class="dot c-${l.color}"></i><input maxlength="40" value="${esc(l.name)}" placeholder="Name" aria-label="Label name"><select aria-label="Color">${S.colors.map((c) => `<option ${c === l.color ? 'selected' : ''}>${c}</option>`).join('')}</select><button class="icon" type="button" data-up aria-label="Move up">↑</button><button class="icon" type="button" data-rm aria-label="Delete this label">×</button></div>`;
  const form = show('Labels', `<div class="stack" id="labels">${S.labels.map(line).join('')}</div><div><button class="btn small" type="button" id="addLabel">Add a label</button></div><p class="meta">Deleting a label keeps its boxes. They become No label.</p>`,
    '<button class="btn" type="button" data-close>Cancel</button><button class="btn primary">Save</button>',
    async (f) => {
      const labels = $$('[data-lb]', f).map((el) => ({ id: el.dataset.lb, name: $('input', el).value.trim(), color: $('select', el).value })).filter((l) => l.id || l.name);
      if (await act('save_labels', { labels })) dialog.close();
    });
  const list = $('#labels');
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
  show('Export', '<p>JSON holds everything and can be imported again. CSV opens in a spreadsheet.</p><div class="row"><a class="btn primary" style="display:inline-flex;align-items:center;text-decoration:none" href="api/export?format=json" download>Export JSON</a><a class="btn" style="display:inline-flex;align-items:center;text-decoration:none;color:inherit" href="api/export?format=csv" download>Export CSV</a></div>');
}

function openImport() {
  let text = '';
  const form = show('Import a file', `<p>A JSON or CSV file: an export from Boxes, or any list whose first row names its columns (name, due, label, cost, hours and so on).</p>
    <input type="file" id="file" accept=".csv,.json,text/csv,application/json" aria-label="File"><div id="found"></div>`,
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
      text = await file.text();
      const p = await ask('api/import', { text });
      $('#found').innerHTML = `<div class="stack"><p><strong>${count(p.boxes)}</strong>: ${p.open} open, ${p.done} finished.${p.labels.length ? ` Labels: ${esc(p.labels.join(', '))}.` : ''}</p>
        <p class="meta">Starts with: ${esc(p.sample.slice(0, 3).join(', '))}</p>
        ${p.already ? `<p>${p.already} of these are here already and will be replaced by the file's copy.</p>` : ''}
        ${p.skipped ? `<p>${p.skipped} rows have no name and will be left out.</p>` : ''}
        ${p.undated ? `<p class="bad">${p.undated} due dates could not be read. Those boxes will have no date.</p>` : ''}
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
  if (what === 'pin') return void act('pin', { box: box.id, pinned: !box.pinned });
  if (what === 'new') { const name = $('#quick').value.trim(); $('#quick').value = ''; return openBox(null, { text: name, date: $('#quickForm').dataset.day || null }); }
  if (what === 'edit-on') { keep('view', false); return draw(); }
  const f = t.closest('[data-fold]');
  if (f) { keep('folds', { ...ui.folds, [f.dataset.fold]: f.getAttribute('aria-expanded') === 'true' }); return draw(); }
  const chip = t.closest('[data-chip]');
  if (chip) { ui.label = ui.label === chip.dataset.chip ? null : chip.dataset.chip; return draw(); }
  const cal = t.closest('[data-cal]');
  if (cal) { const n = Number(cal.dataset.cal); ui.month = n ? addMonths(ui.month || S.today.slice(0, 7), n) : null; ui.day = null; return draw(); }
  const d = t.closest('[data-day]');
  if (d && d.classList.contains('day')) { ui.day = d.dataset.day; return draw(); }
});
main.addEventListener('change', (event) => {
  const t = event.target;
  const id = t.closest('[data-id]')?.dataset.id;
  if (t.dataset.do === 'check') act(t.checked ? 'complete' : 'reopen', { box: id });
  if (t.dataset.slide !== undefined) { sliding = false; act('progress', { box: id, progress: Number(t.value) }, { quiet: Number(t.value) < 100 }); }
  if (t.id === 'group') { keep('group', t.value); draw(); }
  if (t.id === 'showDone') { keep('done', t.checked); draw(); }
  if (t.id === 'measure') { keep('measure', t.value); draw(); }
});
main.addEventListener('input', (event) => {
  if (event.target.id === 'search') { ui.search = event.target.value; draw(); }
  if (event.target.dataset.slide !== undefined) { sliding = true; event.target.nextElementSibling.textContent = `${event.target.value}%`; }
});
main.addEventListener('submit', async (event) => {
  event.preventDefault();
  const input = $('#quick'); const text = input.value.trim();
  if (!text) return input.focus();
  input.value = '';
  const added = await act('add', { text, date: event.target.dataset.day || null, ...(ui.label && { label: ui.label }) });
  if (!added && $('#quick')) $('#quick').value = text;
  $('#quick')?.focus();
});
main.addEventListener('keydown', (event) => {
  // Alt and an arrow move the focused box past its neighbour.
  const row = event.target.closest?.('.boxrow[data-drag="row"]');
  if (!row || !event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key) || ui.view || ui.group !== 'date' || ui.tab !== 'list') return;
  event.preventDefault();
  const up = event.key === 'ArrowUp';
  const rows = $$('.boxrow[data-drag="row"]'); const beside = rows[rows.indexOf(row) + (up ? -1 : 1)];
  if (beside) act('move', { box: row.dataset.id, date: boxById(beside.dataset.id).date, [up ? 'before' : 'after']: beside.dataset.id }, { quiet: true });
});

$('.tabs').onclick = (event) => { const tab = event.target.closest('.tab'); if (tab) { keep('tab', tab.dataset.tab); draw(); } };
$('#undo').onclick = () => act('undo');
$('#redo').onclick = () => act('redo');
const menu = $('#menu');
const setMenu = (on) => { menu.hidden = !on; $('#menuBtn').setAttribute('aria-expanded', on); };
$('#menuBtn').onclick = () => setMenu(menu.hidden);
document.addEventListener('click', (event) => { if (!event.target.closest('.tools')) setMenu(false); });
menu.onclick = (event) => {
  const what = event.target.dataset.menu;
  if (!what || !S) return;
  setMenu(false);
  if (what === 'view') { keep('view', !ui.view); draw(); return; }
  ({ labels: openLabels, history: openHistory, import: openImport, export: openExport })[what]();
};
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') { setMenu(false); endDrag(false); }
  if (dialog.open || ui.view || !(event.ctrlKey || event.metaKey) || event.target.matches('input:not([type="checkbox"]):not([type="range"]), textarea')) return;
  const key = event.key.toLowerCase();
  if (key === 'z' || key === 'y') { event.preventDefault(); act(key === 'y' || event.shiftKey ? 'redo' : 'undo'); }
});

/* -- dragging -------------------------------------------------------------------
   Pointer events, so a finger works like a mouse. A mouse may take a box
   anywhere on it; a finger takes the handle, because a finger on the box
   itself is scrolling. */
main.addEventListener('pointerdown', (event) => {
  const el = event.target.closest('[data-drag]');
  dragged = false;
  if (!el?.dataset.drag || ui.view || event.button || event.target.matches('input, .pin')) return;
  if (event.pointerType !== 'mouse' && !event.target.closest('.handle')) return;
  drag = null;
  const start = { el, id: el.dataset.id, x: event.clientX, y: event.clientY, pointer: event.pointerId };
  const move = (e) => {
    if (e.pointerId !== start.pointer) return;
    if (!drag && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 5) beginDrag(start);
    if (drag) { drag.x = e.clientX; drag.y = e.clientY; aim(); }
  };
  const stop = (e) => { if (e.pointerId === start.pointer) { off(); endDrag(e.type === 'pointerup'); } };
  const off = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', stop); removeEventListener('pointercancel', stop); };
  addEventListener('pointermove', move); addEventListener('pointerup', stop); addEventListener('pointercancel', stop);
});
main.addEventListener('dragstart', (event) => event.preventDefault());

function beginDrag({ el, id, x, y }) {
  const at = el.getBoundingClientRect();
  const ghost = el.cloneNode(true);
  ghost.classList.add('ghost'); ghost.style.width = `${at.width}px`; ghost.style.height = `${at.height}px`;
  document.body.append(ghost);
  el.classList.add('dragging'); document.body.classList.add('drags');
  dragged = true;
  drag = { el, id, ghost, dx: x - at.left, dy: y - at.top, x, y, box: boxById(id), target: null };
  if (ui.tab === 'list') {
    const ym = S.today.slice(0, 7);
    const spots = [...(drag.box.pinned ? [] : [['active', 'Active']]), [S.today, 'Today'], [`${addMonths(ym, 1)}-01`, monthName(addMonths(ym, 1))], [`${addMonths(ym, 2)}-01`, monthName(addMonths(ym, 2))], ['none', 'No date']];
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
    const first = half(over, true);
    return mark(over, first ? 'drop-before' : 'drop-after', () => {
      const ids = S.boxes.filter((b) => b.pinned && !b.completed && b.id !== box.id).sort((a, b) => a.pin_order - b.pin_order).map((b) => b.id);
      ids.splice(ids.indexOf(over.dataset.id) + (first ? 0 : 1), 0, box.id);
      act('order_active', { ids, ...(!box.pinned && { pin: box.id }) }, { quiet: true });
    });
  }
  if (ui.tab !== 'list') return;
  const row = hit('#groups .boxrow'); const head = hit('#groups [data-fold]');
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
    return mark(row, first ? 'drop-before' : 'drop-after', place({ date: over.date, [first ? 'before' : 'after']: over.id }));
  }
  if (head?.dataset.month) {
    const ym = head.dataset.month;
    const date = ym === 'none' ? null : ym === S.today.slice(0, 7) ? S.today : `${ym}-01`;
    mark(head, 'drop-on', place({ date, first: true }));
  }
}

function endDrag(drop) {
  if (!drag) return;
  const { ghost, el, target } = drag;
  ghost.remove(); el.classList.remove('dragging'); document.body.classList.remove('drags'); $('#dropbar').hidden = true;
  $$('.drop-before, .drop-after, .drop-on').forEach((x) => x.classList.remove('drop-before', 'drop-after', 'drop-on'));
  drag = null;
  setTimeout(() => { dragged = false; });
  if (drop && target) target(); else draw();
}

/* -- the theme, and starting ------------------------------------------------------ */
const darkDevice = matchMedia('(prefers-color-scheme: dark)');
const paint = () => { document.documentElement.dataset.theme = ui.theme === 'auto' ? (darkDevice.matches ? 'dark' : 'light') : ui.theme; };
darkDevice.addEventListener('change', paint);
$('#theme').value = ui.theme;
$('#theme').onchange = (event) => { keep('theme', event.target.value); paint(); };
paint();

async function poll() {
  if (!document.hidden) {
    try { await refresh(); } catch (err) { if (!S) $('#loading').textContent = err.message; }
  }
}
poll();
setInterval(poll, 5000);
document.addEventListener('visibilitychange', poll);
