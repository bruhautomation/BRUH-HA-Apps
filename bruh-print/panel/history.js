/* The History tab: what was printed, and printing it again.
 *
 * A plain script like app.js and loaded before it: everything here runs once
 * app.js's own `$`, `S`, `api` and `el` exist. */

/* A row is told apart by what is ON the label, and a title cannot do that:
 * three prints called "Pantry" were three identical rows (#1171). Every
 * entry already keeps its label document, so the picture is drawn from it
 * by the same renderer as every other preview, the way it reads (`canvas`,
 * so a tube wrap's words are not on their side) — nothing new is stored, and
 * what is kept here is one small image per row on screen, for as long as
 * the page is open. Drawn one at a time, newest first, so opening the tab
 * on a Pi is not thirty renders at once. */
const thumbs = new Map();
let thumbQueue = Promise.resolve();
/* Drawn as they come near the screen: the list is up to two hundred rows,
 * and the ones nobody scrolls to cost the add-on nothing. */
const thumbsNear = new IntersectionObserver((rows) => {
  for (const row of rows) {
    if (!row.isIntersecting) continue;
    thumbsNear.unobserve(row.target);
    drawThumb(row.target, row.target.entry);
  }
}, { rootMargin: '300px' });
function historyThumb(entry) {
  const image = el('img', 'hthumb');
  image.alt = labelWords(entry.label) || entry.title || '';
  const known = thumbs.get(entry.id);
  if (known) { image.src = known; return image; }
  image.entry = entry;
  thumbsNear.observe(image);
  return image;
}
function drawThumb(image, entry) {
  thumbQueue = thumbQueue.then(async () => {
    if (!image.isConnected) return;
    try {
      const response = await api('/api/preview', {
        method: 'POST', body: JSON.stringify({ label: entry.label, scale: 1, view: 'canvas' }) });
      const url = URL.createObjectURL(await response.blob());
      thumbs.set(entry.id, url);
      image.src = url;
    } catch { image.classList.add('none'); }
  });
}
/* Every text box's words, for the picture's alt text and the row's text. */
const labelWords = (label) => ((label && label.elements) || [])
  .filter((e) => e.type === 'text')
  .map((e) => String((e.props || {}).text || '').split(/\s+/).join(' ').trim())
  .filter(Boolean).join(' \u00b7 ');

/* Asked for when the tab is drawn rather than carried in every /api/state,
 * which holds only the newest thirty: everything that is kept is listed. */
let historyAsk = 0;
async function renderHistory() {
  const ask = ++historyAsk;
  try {
    const data = await api('/api/history?limit=200');
    if (ask !== historyAsk) return;
    S.history = data.history;
  } catch (error) { fail(error); return; }
  drawHistory();
}

/* The search box narrows the rows, not the prints, so a row keeps its count
 * and its button prints what it always did. It searches everything that is
 * kept, because everything is what the tab asked for above. A print matches
 * when each word typed is somewhere in what its label says, what a code on
 * it holds, its row's title or its template's name; case and accents do not count. */
const plain = (text) => String(text || '').normalize('NFD')
  .replace(/\p{M}/gu, '').toLowerCase();
function historyFound(groups, typed) {
  const wanted = plain(typed).split(/\s+/).filter(Boolean);
  if (!wanted.length) return groups;
  const says = (e, title) => plain([title, e.title, e.template,
    ...((e.label && e.label.elements) || []).flatMap(
      ({ props = {} }) => [props.text, props.data])].join('\n'));
  return groups.filter((group) => {
    const title = historyTitle(group);
    return group.some((e) => {
      const said = says(e, title);
      return wanted.every((word) => said.includes(word));
    });
  });
}
function drawHistory() {
  const list = $('historyList');
  const typed = $('historySearch').value.trim();
  list.innerHTML = '';
  $('historySearch').hidden = !S.history.length;
  if (!S.history.length) {
    list.append(el('p', 'lede', 'Nothing printed yet.'));
    return;
  }
  const groups = historyFound(historyGroups(S.history), typed);
  if (!groups.length)
    list.append(el('p', 'lede', `No label here says \u201c${typed}\u201d.`));
  const shown = new Map();
  for (const group of groups) {
    const entry = group[0];
    /* A repeat row prints the newest print once; a batch row every one. */
    const spends = group.repeat ? entry.copies : group.reduce((n, e) => n + e.copies, 0);
    const count = group.reduce((n, e) => n + e.copies, 0);
    const row = el('div', 'hrow');
    const text = el('div', 'htext');
    /* A row is told from its near-twin by its words, so they are shown
     * whole. The stored title is the label's first words cut at a fixed
     * length, and anything chosen by it (the title, or the rest after it
     * cut again) made two prints that begin alike into identical rows; a
     * template's name in place of the rest did the same to every print of
     * one template. When the title came from the words, the row's heading
     * IS the words, every text box, wrapping; a label named something else
     * keeps its name and has its words under it. */
    const title = historyTitle(group);
    const batch = group.length > 1 && !group.repeat;
    const words = labelWords(entry.label);
    /* A batch of different labels ("Freezer bag", three labels) is told from
     * the next batch of the same template by what was on its labels, so it
     * lists each one's words, oldest first and a repeat once. A numbered
     * run's title already says which labels it was ("Lessons 32–57"). */
    if (batch && !runRange(group)) {
      text.append(el('span', 'what', title));
      const seen = new Map();
      for (const e of [...group].reverse()) {
        const said = labelWords(e.label) || e.title;
        seen.set(said, (seen.get(said) || 0) + e.copies);
      }
      for (const [said, n] of seen)
        if (said !== title)
          text.append(el('span', 'from', n > 1 ? `${said} (${n} labels)` : said));
        else if (n > 1) text.append(el('span', 'from', `${n} labels`));
    } else {
      const head = words && words.startsWith(title) ? words : title;
      text.append(el('span', 'what', head));
      if (words && head !== words && words !== entry.title)
        text.append(el('span', 'from', words));
      const extra = batch ? runExtras(group) : '';
      if (extra) text.append(el('span', 'from', extra));
    }
    /* What the label was made from (#1281). */
    if (entry.template && entry.template !== text.firstChild.textContent)
      text.append(el('span', 'from', `${entry.template} template`));
    /* Two rows that still read the same are two labels with the same words
     * that are not the same label (#1803): a code's contents, the stock, or
     * the layout differ, and prints from older releases stored the same
     * label in another shape. A line under each says what differs; it is
     * filled in once every row is drawn. */
    const differs = el('span', 'from hdiff');
    differs.hidden = true;
    const said = text.textContent;
    if (!shown.has(said)) shown.set(said, []);
    shown.get(said).push({ entry, differs });
    text.append(differs);
    const when = (e) => new Date(e.at * 1000).toLocaleString([],
      { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
    /* When, how many and which roll: the side alone while that side still
     * holds this label, and the label's name once it does not. */
    const meta = el('span', 'meta', (group.repeat
      ? `${group.length} prints, last ${when(entry)}`
        + (count > group.length ? ` \u00b7 ${count} labels` : '')
      : `${when(entry)} \u00b7 ${count === 1 ? '1 label' : `${count} labels`}`)
      + ` \u00b7 ${printedOn(entry)}`);
    text.append(meta);
    const buttons = el('div', 'hbtns');
    /* Says how many it will spend, because a batch row spends every label
     * in the batch. */
    const again = el('button', 'btn tiny', batch
      ? `Print all ${count} again`
      : (spends === 1 ? 'Print this again' : `Print these ${spends} again`));
    /* The Printed tab's lede used to say this and nothing else. A sentence
     * that describes a button belongs on the button. */
    again.setAttribute('data-tip', (batch
      ? 'Prints every label of this batch again'
      : 'Prints exactly this label again')
      + ` \u2014 same words, on ${stockName(entry)}.`);
    again.onclick = () => printAgain(batch ? group : [entry], batch, count);
    /* A label that carries the day it was printed can have today's instead
     * (`history_rows.py` decides which labels). A folded row's prints are one
     * label, so the print that says which day that was stands for them all. */
    const dated = batch ? group.filter((e) => e.own_date)
      : group.filter((e) => e.own_date).slice(0, 1);
    let today = null;
    if (dated.length === (batch ? group.length : 1)) {
      const { printed, today: now } = dated[0].own_date;
      text.append(el('span', 'from', `Dated ${printed}, the day it was printed. `
        + `With today\u2019s date it says ${now} and nothing else changes.`));
      today = el('button', 'btn tiny', batch ? `Print all ${count} with today\u2019s date`
        : `Print ${spends === 1 ? '' : `${spends} `}with today\u2019s date`);
      today.onclick = () => printAgain(
        batch ? group : [{ ...dated[0], copies: entry.copies }], batch, count, true);
    }
    /* "Open" did not say what it opened, or for what (#1281's household
     * asked). It edits a copy in the designer; the print stays here. */
    const edit = el('button', 'btn tiny', 'Edit');
    edit.setAttribute('data-tip', (batch
      ? 'Opens the first label of this batch in the designer to change it.'
      : 'Opens this label in the designer to change it, words already filled in.')
      + ' What was printed stays in History.');
    const first = group[group.length - 1];
    edit.onclick = () => { loadLabel(structuredClone(first.label)); show('design'); };
    buttons.append(again, ...(today ? [today] : []), edit);
    row.append(historyThumb(group[group.length - 1]), text, buttons);
    list.append(row);
  }
  for (const rows of shown.values())
    if (rows.length > 1) for (const { entry, differs } of rows) {
      differs.textContent = historyDifference(entry, rows.map((r) => r.entry));
      differs.hidden = !differs.textContent;
    }
}

/* Prints these again, the oldest first, so a batch comes out in the order it
 * went in. `today` puts today's date where each has the day it was printed. */
async function printAgain(entries, batch, count, today = false) {
  if (batch && !confirm(`Print these ${count} labels again${today ? ' with today\u2019s date' : ''}?`)) return;
  try {
    let data = null, done = 0;
    try {
      for (const e of [...entries].reverse()) {
        data = await post(`/api/history/${e.id}/reprint`, today ? { today, copies: e.copies } : {});
        done += e.copies;
      }
    } catch (error) {
      if (done) error.message = `${error.message} (${done} of ${count} labels printed before it stopped.)`;
      throw error;
    }
    toast((batch ? `Printed ${count} labels` : `Printed ${data.printed} on the ${data.side} roll`)
      + (data.dated ? `, dated ${data.dated}.` : '.'), 'good');
    await loadState(); renderHistory();
  } catch (error) { fail(error); }
}

/* The roll a row was printed on, said so that it still points at the right
 * label after a roll change. A side means a label only while it holds the
 * one this was printed on, so a row whose side holds another (or nothing)
 * names its label. A reprint goes by the label and not by the side
 * (`h_reprint`), so when it would come out of the other side the row says
 * that too, before anything is pressed. */
const stockName = (entry) => (stockById(entry.stock)
  || S.hiddenStocks.find((s) => s.id === entry.stock) || {}).name || 'a label since removed';
function sideHolds(entry) {
  const twin = !S.printer || S.printer.twin;
  const roll = S.rolls.find((r) => r.side === entry.side);
  return Boolean(roll && roll.loaded && roll.stock === entry.stock
    && (entry.side === 'left' || twin));
}
function printedOn(entry) {
  const side = `${entry.side} roll`;
  const now = (stockById(entry.stock) || {}).loaded_side;
  if (sideHolds(entry))
    return now === entry.side ? side : `${side}, prints again on the ${now} roll`;
  return `on ${stockName(entry)}, ${now ? `prints again on the ${now} roll` : 'not in the printer now'}`;
}

/* What tells one label from others with the same words, in the order a
 * person would check: what a code holds, then the roll's stock, then the
 * first thing about the drawing that differs, named ("Text 8 mm tall",
 * "Left-aligned"). A line that only said the layout differed gave every
 * such row the same subtitle, which told nobody which one to print again.
 * Two rows are two labels only when something on them differs
 * (`history_rows.look`), so the last cues, every setting of every element,
 * name whatever the ones before them did not. */
const labelCodes = (label) => ((label && label.elements) || [])
  .filter((e) => e.type === 'barcode' || e.type === 'qr')
  .map((e) => `${e.type === 'qr' ? 'QR code' : 'Barcode'}: ${String((e.props || {}).data || '').trim()}`)
  .join(' \u00b7 ');
/* Only boxes with words of their own: an empty box prints nothing, so its
 * size or font is no difference anybody can see on the label (#2271). */
const textBoxes = (label) => ((label && label.elements) || [])
  .filter((e) => e.type === 'text' && String((e.props || {}).text || '').trim());
/* Each text box's value of one setting, with the defaults the renderer
 * applies to a document that left it out, joined for a label with more
 * than one box. */
const perBox = (label, said) => textBoxes(label).map((e) => said(e.props || {}, e)).join(', ');
const tenth = (value) => Math.round((Number(value) || 0) * 10) / 10;
const ALIGNED = { left: 'Left-aligned', center: 'Centred', right: 'Right-aligned' };
const PLACED = { top: 'at the top', middle: 'in the middle', bottom: 'at the bottom' };
const LAYOUT_CUES = [
  (l) => (Number(l.rotate) ? `Turned ${Number(l.rotate)}\u00b0` : 'Not turned'),
  (l) => (l.invert ? 'White on black' : 'Black on white'),
  (l) => { const n = textBoxes(l).length; return n === 1 ? 'One text box' : `${n} text boxes`; },
  (l) => `Text ${perBox(l, (p) => (Number(p.size_mm) ? `${tenth(p.size_mm)} mm tall` : 'sized to fit'))}`,
  (l) => perBox(l, (p) => fontName(p.font || 'sans-bold')),
  (l) => perBox(l, (p) => ALIGNED[p.align || 'center'] || p.align),
  (l) => `Text ${perBox(l, (p) => PLACED[p.valign || 'middle'] || p.valign)}`,
  (l) => { const n = drawn(l).filter((e) => e.type === 'box' || e.type === 'line');
    return n.length ? `With ${n.map((e) => `a ${elementName(e).toLowerCase()}`).join(' and ')}` : 'No boxes or lines'; },
  (l) => `Lines: ${perBox(l, (p) => String(p.text).trim().split(/\s*\n\s*/).join(' / '))}`,
  (l) => (Number(l.length_mm) ? `${tenth(l.length_mm)} mm long` : 'As long as its words'),
];
const drawn = (label) => ((label && label.elements) || [])
  .filter((e) => e.type !== 'text' || textBoxes({ elements: [e] }).length);
const elementName = (e) => ((S.catalog.elements || {})[e.type] || {}).name || e.type;
const placeName = (e) => (e.type === 'text' ? 'Text box' : elementName(e));
/* Every element's place, size and settings, in the designer's own words. */
function settingCues(labels) {
  const cues = [];
  for (let i = 0; i < Math.max(...labels.map((l) => drawn(l).length)); i++) {
    const at = (said) => (l) => { const e = drawn(l)[i]; return e ? said(e) : 'Fewer things on it'; };
    cues.push(at(elementName),
      at((e) => `${placeName(e)} ${tenth(e.w_mm ?? 10)} \u00d7 ${tenth(e.h_mm ?? 5)} mm`),
      at((e) => `${placeName(e)} ${tenth(e.x_mm)} mm from the left, ${tenth(e.y_mm)} mm from the top`));
    const fields = new Map(labels.flatMap((l) => (drawn(l)[i]
      ? Object.entries((S.catalog.elements[drawn(l)[i].type] || {}).fields || {}) : [])));
    for (const [key, field] of fields) cues.push(at((e) => {
      const value = (e.props || {})[key] ?? field.default;
      return `${elementName(e)}, ${field.label.toLowerCase()}: ${typeof value === 'boolean' ? (value ? 'on' : 'off')
        : field.type === 'number' ? Math.round(value * 100) / 100 : value}`;
    }));
  }
  return cues;
}
function historyDifference(entry, alike) {
  const parts = [];
  let left = alike;
  const codes = (e) => labelCodes(e.label);
  if (new Set(left.map(codes)).size > 1) {
    parts.push(codes(entry) || 'No code');
    left = left.filter((e) => codes(e) === codes(entry));
  }
  if (new Set(left.map((e) => e.stock)).size > 1) {
    /* The line below names the label of a row whose side no longer holds it. */
    if (sideHolds(entry)) parts.push(`On ${stockName(entry)}, ${(stockById(entry.stock) || {}).label}`);
    left = left.filter((e) => e.stock === entry.stock);
  }
  const cues = [...LAYOUT_CUES, ...settingCues(left.map((e) => e.label || {}))];
  /* One thing only this label has says it all. */
  const only = left.length > 1 && cues.find((cue) => {
    const mine = cue(entry.label || {});
    return left.filter((e) => cue(e.label || {}) === mine).length === 1;
  });
  if (only) return [...parts, only(entry.label || {})].join(' \u00b7 ');
  for (const cue of cues) {
    if (left.length < 2) break;
    const says = (e) => cue(e.label || {});
    if (new Set(left.map(says)).size < 2) continue;
    parts.push(says(entry));
    left = left.filter((e) => says(e) === says(entry));
  }
  return parts.join(' \u00b7 ');
}

/* Prints made in one go are one row, but only where that is certain from
 * what the entry itself says: the history stores no batch id, so a batch is
 * a run of prints of the same template, or of labels whose titles differ
 * only in a trailing number ("Lesson 32", "Lesson 33"), on the same stock
 * and roll and from the same source, each within ten minutes of the one
 * before it. A reprint is never grouped, and nothing is grouped on its
 * text alone, because a grouped row's Print again spends labels for every
 * member. (The first version asked for source === "template", which is
 * what the panel's own Print sends and no automation ever does: Home
 * Assistant tags a print "ha:print_template" or "ha:print_text", so the
 * lessons printed from an automation never grouped.) Newest first, as the
 * store keeps them. */
const BATCH_GAP_S = 600;
const numbered = (e) => /^(.*?)(\d+)\s*$/.exec(String(e.title));
function batchKey(e) {
  if (e.source === 'reprint') return null;
  const where = `${e.stock}|${e.side}|${e.source}`;
  if (e.template) return `t|${e.template}|${where}`;
  const m = numbered(e);
  return m ? `n|${m[1]}|${where}` : null;
}
/* The same label printed again is one row (#1281): "Pantry · 3 prints,
 * last Nov 13", whether the prints were in a row or days apart with other
 * labels between them — three days of one label was three identical rows.
 * Identical is decided by the add-on from what the label looks like
 * (`history_rows.look`), never from the title, and not from the side it came
 * out of, because Print again goes to whichever side holds that label. Such
 * a row's Print again prints the newest one once, so folding it spends
 * nothing extra. A batch keeps its
 * own row, because its Print again prints every member. */
const labelKey = (e) => e.look;
const sameLabel = (a, b) => labelKey(a) === labelKey(b);
function historyGroups(entries) {
  const folded = [], home = new Map();
  for (const group of runs(entries)) {
    if (group.length > 1 && !group.repeat) { folded.push(group); continue; }
    const key = labelKey(group[0]);
    const into = home.get(key);
    if (into) { into.push(...group); into.repeat = true; }
    else { home.set(key, group); folded.push(group); }
  }
  return folded;
}
function runs(entries) {
  const groups = [];
  for (const entry of entries) {
    const last = groups[groups.length - 1];
    const prev = last && last[last.length - 1];
    const key = batchKey(entry);
    if (prev && (last.repeat || last.length === 1) && sameLabel(prev, entry)) {
      last.push(entry);
      last.repeat = true;
    } else if (prev && !last.repeat && key && key === batchKey(prev)
               && prev.at - entry.at <= BATCH_GAP_S)
      last.push(entry);
    else groups.push([entry]);
  }
  return groups;
}

/* "Lessons 32\u201357" when the titles differ only in a trailing number, the
 * template's name otherwise. */
function historyTitle(group) {
  const entry = group[0];
  if (group.length < 2 || group.repeat) return entry.title;
  return runRange(group) || entry.template || entry.title;
}
/* The numbers a batch printed and no others ("Lessons 4\u20135, 9"), or ''
 * when its titles are not one name with a number after it. Only numbers next
 * to each other join into a range, one printed twice is named once, and each
 * is written as its label has it ("007"). BigInt, because two long serials
 * can be one Number. */
function runRange(group) {
  const parts = group.map(numbered);
  if (!parts.every((m) => m && m[1] === parts[0][1])) return '';
  const written = new Map(parts.map((m) => [BigInt(m[2]), m[2]]));
  if (written.size === 1) return group[0].title;
  const spans = [];
  for (const n of [...written.keys()].sort((a, b) => (a < b ? -1 : 1))) {
    const span = spans[spans.length - 1];
    if (span && n === span[1] + 1n) span[1] = n;
    else spans.push([n, n]);
  }
  const stem = /^(.*\p{L})\s*$/u.exec(parts[0][1]);
  const head = stem ? `${stem[1]}${/s$/i.test(stem[1]) ? '' : 's'} ` : parts[0][1];
  return head + spans.map(([low, high]) => written.get(low)
    + (low === high ? '' : `\u2013${written.get(high)}`)).join(', ');
}
/* Why a numbered batch holds more labels than its title has numbers
 * ("29 lessons, 41 labels: 12 printed twice"), or '' when it does not. */
function runExtras(group) {
  const byNumber = new Map();
  for (const e of group) {
    const n = String(BigInt(numbered(e)[2]));
    const row = byNumber.get(n) || { labels: 0, looks: new Set() };
    row.labels += e.copies;
    row.looks.add(e.look);
    byNumber.set(n, row);
  }
  const rows = [...byNumber.values()];
  const labels = rows.reduce((n, r) => n + r.labels, 0);
  if (labels === rows.length) return '';
  /* One number on labels that are not the same was not printed twice. */
  const same = rows.every((r) => r.looks.size === 1);
  const said = (n) => (same ? `printed ${n === 2 ? 'twice' : `${n} times`}` : `on ${n} labels`);
  const times = new Map();
  for (const r of rows) if (r.labels > 1) times.set(r.labels, (times.get(r.labels) || 0) + 1);
  const counts = [...times].sort((a, b) => a[0] - b[0]);
  const how = counts.length === 1 && counts[0][1] === rows.length
    ? `${rows.length === 1 ? '' : 'each '}${said(counts[0][0])}`
    : counts.map(([n, many]) => `${many} ${said(n)}`).join(', ');
  /* The title's own word for them, when it is one word. */
  const word = /^\s*(\p{L}+)\s*$/u.exec(numbered(group[0])[1]);
  const one = word ? word[1].replace(/^\p{Lu}(?=\p{Ll})/u, (c) => c.toLowerCase()) : 'number';
  const noun = rows.length === 1 || /s$/i.test(one) ? one : `${one}s`;
  return `${rows.length} ${noun}, ${labels} labels: ${how}`;
}
