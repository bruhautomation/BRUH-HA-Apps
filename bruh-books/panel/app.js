/* BRUH Books: the shelf.
 *
 * Three files, no build step: app.js (this one: the shelf, the kids' gate,
 * shared helpers), readers.js (the three ways a book is read) and manage.js
 * (adding and fixing books, for grown-ups). They share the BB object.
 *
 * Every URL is relative ("./api/…"), because the same page is served at the
 * root of the house's port and under Home Assistant's ingress path.
 */
'use strict';

const BB = {
  state: { books: [], progress: {}, rev: 0, canManage: false, month: 0, working: 0 },
  mode: 'kids',
};

BB.el = function (tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'html') node.innerHTML = value;           // only ever our own icons
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'style' && typeof value === 'object') Object.assign(node.style, value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
};

BB.api = async function (path, options) {
  const init = Object.assign({ headers: {} }, options || {});
  if (init.json !== undefined) {
    init.method = init.method || 'POST';
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(init.json);
  }
  const response = await fetch('./api/' + path, init);
  let data = null;
  try { data = await response.json(); } catch (_) { /* an empty answer */ }
  if (!response.ok) {
    const error = new Error((data && data.error) || 'Something went wrong.');
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
};

BB.fileUrl = (book, relative) => `./books/${book.id}/${relative}`;

BB.store = {
  get(key, fallback) {
    try {
      const raw = localStorage.getItem('bruhbooks.' + key);
      return raw === null ? fallback : JSON.parse(raw);
    } catch (_) { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem('bruhbooks.' + key, JSON.stringify(value)); } catch (_) { /* private mode */ }
  },
};

BB.icons = {
  back: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  next: '<svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  home: '<svg viewBox="0 0 24 24"><path d="M4 11.5L12 4.5l8 7M6.5 10v9h11v-9" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M10.2 19v-4.8h3.6V19" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></svg>',
  close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l11-6.5a1 1 0 0 0 0-1.72l-11-6.5A1 1 0 0 0 8 5.5z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><rect x="6" y="5" width="4.5" height="14" rx="1.5" fill="currentColor"/><rect x="13.5" y="5" width="4.5" height="14" rx="1.5" fill="currentColor"/></svg>',
  again: '<svg viewBox="0 0 24 24"><path d="M5 12a7 7 0 1 0 2.3-5.2" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><path d="M4 4.5v4.6h4.6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  turn: '<svg viewBox="0 0 48 48"><path d="M8 9h22l10 10v20H8z" fill="#fff"/><path d="M30 9v10h10z" fill="#ffd166"/><path d="M8 9h22l10 10v20H8z" fill="none" stroke="#1b2150" stroke-width="3" stroke-linejoin="round"/><path d="M17 27h11m-4-5l5 5-5 5" fill="none" stroke="#1b2150" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  star: '<svg viewBox="0 0 24 24"><path d="M12 2.6l2.8 6 6.5.8-4.8 4.5 1.3 6.5L12 17.2 6.2 20.4l1.3-6.5L2.7 9.4l6.5-.8z" fill="currentColor"/></svg>',
  gear: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 2.8v2.6m0 13.2v2.6M2.8 12h2.6m13.2 0h2.6M5.5 5.5l1.8 1.8m9.4 9.4l1.8 1.8m0-13l-1.8 1.8M7.3 16.7l-1.8 1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  sound: '<svg viewBox="0 0 24 24"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M15.5 9a4.5 4.5 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  mute: '<svg viewBox="0 0 24 24"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M16 9.5l5 5m0-5l-5 5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  full: '<svg viewBox="0 0 24 24"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  fill: '<svg viewBox="0 0 24 24"><rect x="2.5" y="5" width="19" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M10 12H6m2-2l-2 2 2 2M14 12h4m-2-2l2 2-2 2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  whole: '<svg viewBox="0 0 24 24"><rect x="2.5" y="5" width="19" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><rect x="7.5" y="8.5" width="9" height="7" rx="1" fill="currentColor"/></svg>',
  list: '<svg viewBox="0 0 24 24"><path d="M5 6.5h14M5 12h14M5 17.5h9" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
  loop: '<svg viewBox="0 0 24 24"><path d="M7.5 15.5a4 4 0 1 1 0-7c3 0 6 7 9 7a4 4 0 1 0 0-7c-3 0-6 7-9 7z" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
  one: '<svg viewBox="0 0 24 24"><rect x="6.5" y="4" width="11" height="16" rx="1.5" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
  two: '<svg viewBox="0 0 24 24"><path d="M12 5.5v13M3.5 5h8.5v14H3.5zM12 5h8.5v14H12z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></svg>',
  plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>',
  film: '<svg viewBox="0 0 24 24"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l11-6.5a1 1 0 0 0 0-1.72l-11-6.5A1 1 0 0 0 8 5.5z" fill="currentColor"/></svg>',
  logo: '<svg viewBox="0 0 40 40"><path d="M5 9.5c5-2.5 10-2.5 15 0v22c-5-2.5-10-2.5-15 0z" fill="#ffd166"/><path d="M35 9.5c-5-2.5-10-2.5-15 0v22c5-2.5 10-2.5 15 0z" fill="#ff8fa3"/><path d="M5 9.5c5-2.5 10-2.5 15 0 5-2.5 10-2.5 15 0v22c-5-2.5-10-2.5-15 0-5-2.5-10-2.5-15 0zM20 9.5v22" fill="none" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"/></svg>',
};

BB.icon = (name, cls) => BB.el('span', { class: 'ic ' + (cls || ''), html: BB.icons[name], 'aria-hidden': 'true' });

BB.toast = function (message) {
  const layer = document.getElementById('layer');
  const note = BB.el('div', { class: 'toast', role: 'status' }, message);
  layer.append(note);
  setTimeout(() => note.classList.add('gone'), 3200);
  setTimeout(() => note.remove(), 3700);
};

/* A dialog over everything. Answers a promise with what `close(value)` is given. */
BB.dialog = function (build, options) {
  return new Promise((resolve) => {
    const layer = document.getElementById('layer');
    const scrim = BB.el('div', { class: 'scrim' + ((options && options.wide) ? ' wide' : '') });
    const box = BB.el('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true' });
    const close = (value) => { scrim.remove(); document.removeEventListener('keydown', onKey); resolve(value); };
    const onKey = (event) => { if (event.key === 'Escape') close(null); };
    scrim.addEventListener('pointerdown', (event) => { if (event.target === scrim) close(null); });
    document.addEventListener('keydown', onKey);
    build(box, close);
    scrim.append(box);
    layer.append(scrim);
    const first = box.querySelector('[autofocus], input, button');
    if (first) first.focus();
  });
};

/* The kids' shelf is left by answering a sum: a speed bump for a
   four-year-old, not a lock. What a house must keep private is not put here. */
BB.grownUpGate = function () {
  const a = 6 + Math.floor(Math.random() * 4);
  const b = 6 + Math.floor(Math.random() * 4);
  return BB.dialog((box, close) => {
    const input = BB.el('input', { class: 'field gate-answer', inputmode: 'numeric', pattern: '[0-9]*',
      autocomplete: 'off', 'aria-label': `What is ${a} times ${b}?`, autofocus: true });
    const check = () => {
      if (Number(input.value) === a * b) close(true);
      else { input.value = ''; input.classList.add('wrong'); setTimeout(() => input.classList.remove('wrong'), 500); }
    };
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') check(); });
    box.append(
      BB.el('h2', {}, 'Grown-ups only'),
      BB.el('p', { class: 'dim' }, 'To leave the kids’ shelf, answer this:'),
      BB.el('p', { class: 'gate-sum' }, `${a} × ${b} = ?`),
      input,
      BB.el('div', { class: 'row end' },
        BB.el('button', { class: 'btn ghost', onclick: () => close(false) }, 'Never mind'),
        BB.el('button', { class: 'btn primary', onclick: check }, 'OK')));
  });
};

/* A tap you can feel. Android vibrates when asked. An iPhone or iPad will
   not, but it ticks when a switch is flipped, so one is flipped out of
   sight (iOS 18 and later; older ones stay still). */
BB.haptic = function (kind) {
  try {
    if (navigator.vibrate) {
      navigator.vibrate(kind === 'big' ? [18, 60, 28] : (kind === 'soft' ? 8 : 14));
      return;
    }
    const label = document.createElement('label');
    label.setAttribute('aria-hidden', 'true');
    label.style.display = 'none';
    const flip = document.createElement('input');
    flip.type = 'checkbox';
    flip.setAttribute('switch', '');
    label.append(flip);
    document.head.append(label);
    label.click();
    if (kind === 'big') setTimeout(() => label.click(), 90);
    setTimeout(() => label.remove(), 200);
  } catch (_) { /* a book is still a book without it */ }
};

/* Say one word out loud, with the tablet's own voice (nothing leaves the
   house). A tablet only speaks after a tap has asked it to once: `wake` is
   called from the button that opens a book. */
BB.voice = {
  wake() {
    try {
      if (!window.speechSynthesis || this.awake) return;
      const hush = new SpeechSynthesisUtterance(' ');
      hush.volume = 0;
      speechSynthesis.speak(hush);
      this.awake = true;
    } catch (_) { /* no voice on this device */ }
  },
  say(text) {
    try {
      if (!window.speechSynthesis) { BB.toast('This device cannot read words out loud.'); return; }
      speechSynthesis.cancel();
      const said = new SpeechSynthesisUtterance(text);
      const voices = speechSynthesis.getVoices().filter((voice) => /^en/i.test(voice.lang));
      said.voice = voices.find((voice) => voice.localService && /en[-_]US/i.test(voice.lang)) || voices[0] || null;
      said.lang = (said.voice && said.voice.lang) || 'en-US';
      said.rate = 0.8;
      speechSynthesis.speak(said);
    } catch (_) { /* no voice on this device */ }
  },
};

/* The word under a finger: lit up where it is, and shown large at the top.
   The light is drawn INSIDE the page it belongs to (`holder`, with its place
   given as fractions of the holder), not on a layer over the screen: it then
   sits on the word whatever the page's zoom or the browser's own scaling,
   which a fixed layer did not on Safari. */
BB.showWord = function (holder, place, word) {
  document.querySelectorAll('.word-lit, .word-bubble').forEach((old) => old.remove());
  const lit = BB.el('i', { class: 'word-lit', style: {
    left: (place.left * 100).toFixed(3) + '%', top: (place.top * 100).toFixed(3) + '%',
    width: (place.width * 100).toFixed(3) + '%', height: (place.height * 100).toFixed(3) + '%' } });
  holder.append(lit);
  const bubble = BB.el('div', { class: 'word-bubble' }, word);
  document.getElementById('layer').append(bubble);
  setTimeout(() => { lit.classList.add('gone'); bubble.classList.add('gone'); }, 1500);
  setTimeout(() => { lit.remove(); bubble.remove(); }, 1900);
  BB.haptic('soft');
  BB.voice.say(word);
};

BB.bookById = (id) => BB.state.books.find((book) => book.id === id);

BB.sortInSeries = (a, b) => ((a.number ?? 1e9) - (b.number ?? 1e9)) || a.title.localeCompare(b.title);

BB.nextInSeries = function (book) {
  if (!book.series) return null;
  const mates = BB.visibleBooks().filter((other) => other.series === book.series).sort(BB.sortInSeries);
  const at = mates.findIndex((other) => other.id === book.id);
  return at >= 0 && at + 1 < mates.length ? mates[at + 1] : null;
};

BB.visibleBooks = () => BB.state.books.filter((book) => BB.mode === 'all' || book.shelf === 'kids');

BB.saveProgress = function (book, progress) {
  BB.state.progress[book.id] = Object.assign({ at: Math.floor(Date.now() / 1000) }, progress);
  // keepalive lets the last position survive the page being closed.
  fetch(`./api/progress/${book.id}`, { method: 'POST', keepalive: true,
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(progress) }).catch(() => {});
};

/* ---------------------------------------------------------------- the shelf */

BB.pages = (count) => (count === 1 ? '1 page' : `${count} pages`);
BB.chapters = (count) => (count === 1 ? '1 chapter' : `${count} chapters`);

const KIND_WORDS = {
  video: (book) => `${book.minutes || 1} min`,
  pages: (book) => BB.pages(book.count),
  novel: (book) => (book.minutes >= 90 ? `${Math.round(book.minutes / 60)} hours` : `${book.minutes || 1} min`) + ' to read',
};

/* How far the house is in a book: 'new', 'started' or 'finished'. A place
   on the last page is finished: a child who stops on it has read the book,
   and only a video that plays to its very end, or a page turned past the
   last one, marks it done. A novel is finished only when it says so. */
BB.readState = function (book, progress) {
  if (!progress) return 'new';
  if (progress.done) return 'finished';
  if (!(progress.frac > 0)) return 'new';
  const page = progress.pos && progress.pos.page;
  if (book.kind !== 'novel' && ((page != null && book.count && Math.round(page) >= book.count - 1) || progress.frac >= 0.999)) return 'finished';
  return 'started';
};

/* Where the house is in a book it has started and not finished, or null. */
function placeIn(book) {
  const progress = BB.state.progress[book.id];
  return BB.readState(book, progress) === 'started' ? progress : null;
}

/* The line under a book's name: how far a started one has been read, that a
   finished one is finished, and what kind of book any other is. A video
   says it reads itself whatever else is said, because that is what tells a
   child it needs no grown-up. Those words are held together, so that a
   narrow column breaks the line before them. */
function bookWords(book) {
  const place = placeIn(book);
  let words;
  if (BB.readState(book, BB.state.progress[book.id]) === 'finished') words = 'Finished';
  else if (!place) words = KIND_WORDS[book.kind](book);
  else {
    const page = place.pos && place.pos.page;
    words = book.kind !== 'novel' && page != null && book.count
      ? `Page ${Math.min(book.count, Math.max(1, Math.round(page) + 1))} of ${book.count}`
      : `${Math.min(99, Math.max(1, Math.round(place.frac * 100)))}% read`;
  }
  return book.kind === 'video' ? words + ' · read\u00a0to\u00a0you' : words;
}

const CLOTHS = ['#b23a48', '#2a6f97', '#3d7a4e', '#8a5a9e', '#c2772d', '#33658a'];

function hashOf(text) {
  let total = 0;
  for (const ch of text) total = (total * 31 + ch.charCodeAt(0)) >>> 0;
  return total;
}

BB.cover = function (book, size) {
  const height = size || 220;
  let ratio = book.cover && book.cover_w && book.cover_h ? book.cover_w / book.cover_h : 0.68;
  ratio = Math.min(1.5, Math.max(0.62, ratio));
  // Sized by its height, but never wider than the room it is given: the
  // width is a most, and the height follows it through the ratio. A wide
  // cover at its full height was wider than a phone (#/look/…/cover).
  const width = Math.round(height * ratio);
  const face = BB.el('div', { class: 'cover', style: { width: width + 'px', aspectRatio: width + ' / ' + height } });
  if (book.cover) {
    face.append(BB.el('img', { src: BB.fileUrl(book, book.cover) + `?a=${book.added}-${book.cover_w}x${book.cover_h}`, alt: '', decoding: 'async', draggable: 'false' }));
  } else {
    // No picture: a cloth-bound cover with the title pressed in gold. In the
    // Add books list it is too small for words, and the title is beside it.
    face.classList.add('cloth');
    face.style.background = CLOTHS[hashOf(book.title) % CLOTHS.length];
    if (height > 100) face.append(BB.el('div', { class: 'cloth-title' }, book.title));
    if (height > 100 && book.author) face.append(BB.el('div', { class: 'cloth-author' }, book.author));
  }
  return face;
};

/* Press and hold a book on the shelf to forget where everyone was in it. */
function holdToReset(button, book) {
  let timer = null;
  let from = null;
  let held = false;
  const stop = () => { clearTimeout(timer); timer = null; };
  button.addEventListener('pointerdown', (event) => {
    held = false;
    from = { x: event.clientX, y: event.clientY };
    stop();
    timer = setTimeout(() => { held = true; BB.haptic(); askReset(book); }, 600);
  });
  button.addEventListener('pointermove', (event) => {
    if (from && Math.hypot(event.clientX - from.x, event.clientY - from.y) > 10) stop();   // scrolling the shelf
  });
  for (const name of ['pointerup', 'pointercancel', 'pointerleave']) button.addEventListener(name, stop);
  // The hold must not also open the book, or bring up the browser's own menu.
  button.addEventListener('click', (event) => { if (held) { event.preventDefault(); event.stopImmediatePropagation(); held = false; } }, true);
  button.addEventListener('contextmenu', (event) => event.preventDefault());
}

function askReset(book) {
  const progress = BB.state.progress[book.id];
  BB.dialog((box, close) => {
    box.append(BB.el('h2', {}, book.title),
      BB.el('p', { class: 'dim' }, progress
        ? (BB.readState(book, progress) === 'finished' ? 'This book is finished. Start it fresh, without its star?' : 'Forget where you were and start this book from the beginning?')
        : 'This book has not been started yet.'),
      BB.el('div', { class: 'row end' },
        BB.el('button', { class: 'btn ghost', autofocus: true, onclick: () => close(false) }, progress ? 'Keep my place' : 'OK'),
        progress ? BB.el('button', { class: 'btn primary', onclick: async () => {
          try {
            await BB.api('progress/' + book.id, { json: { clear: true } });
            delete BB.state.progress[book.id];
            close(true);
            BB.toast('Back to the beginning.');
            BB.renderShelf();
          } catch (error) { BB.toast(error.message); }
        } }, 'Start over') : null));
  });
}

function bookCard(book, options) {
  const progress = BB.state.progress[book.id];
  const height = (options && options.height) || 200;
  const fresh = !progress && book.added && (Date.now() / 1000 - book.added) < 7 * 86400;
  const place = placeIn(book);
  const words = bookWords(book);
  const card = BB.el('button', { class: 'book', 'data-kind': book.kind, 'aria-label': `${book.title}, ${words}`,
    onclick: () => { location.hash = '#/read/' + book.id; } });
  const face = BB.cover(book, height);
  if (book.kind === 'video') face.append(BB.el('span', { class: 'badge-play' }, BB.icon('film')));
  if (BB.readState(book, progress) === 'finished') face.append(BB.el('span', { class: 'sticker', title: 'Finished' }, BB.icon('star')));
  else if (fresh) face.append(BB.el('span', { class: 'ribbon' }, 'New'));
  if (place) {
    face.append(BB.el('span', { class: 'meter' }, BB.el('i', { style: { width: Math.max(4, place.frac * 100) + '%' } })));
  }
  card.style.width = face.style.width;           // or wider: .book keeps room for a name
  holdToReset(card, book);
  card.append(face,
    BB.el('span', { class: 'book-title' }, (book.series && book.number != null ? book.number + '. ' : '') + book.title),
    BB.el('span', { class: 'book-meta' }, words));
  return card;
}

/* The arrows of a shelf with more books than fit: a row that is cut between
   two books looks as if it ended there. Each shows while there are books on
   its side, and keeps its place when there are none, so that pressing on at
   the last book does not come down on the way back. */
function shelfArrows(row) {
  const books = [...row.children];
  // The row's own edge is 16px: a book cut off by no more than that is shown.
  const cutLeft = (book) => book.offsetLeft < row.scrollLeft - 16;
  const cutRight = (book) => book.offsetLeft + book.offsetWidth > row.scrollLeft + row.clientWidth + 16;
  const bring = (book) => {
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    row.scrollTo({ left: book.offsetLeft - 16, behavior: calm ? 'auto' : 'smooth' });
  };
  // On: the first book cut off comes to the front. Back: as many as fit, up
  // to the last one cut off.
  const next = BB.el('button', { class: 'round', 'aria-label': 'More books', onclick: () => {
    bring(books.find((book) => cutRight(book) && book.offsetLeft > row.scrollLeft + 16) || books[books.length - 1]);
  } }, BB.icon('next'));
  const back = BB.el('button', { class: 'round', 'aria-label': 'Books before these', onclick: () => {
    const last = books.filter(cutLeft).pop() || books[0];
    bring(books.find((book) => last.offsetLeft + last.offsetWidth - book.offsetLeft <= row.clientWidth) || last);
  } }, BB.icon('back'));
  const arrows = BB.el('div', { class: 'shelf-arrows', hidden: true }, back, next);
  const look = () => {
    back.disabled = !cutLeft(books[0]);
    next.disabled = !cutRight(books[books.length - 1]);
    arrows.hidden = back.disabled && next.disabled;
  };
  row.addEventListener('scroll', look, { passive: true });
  new ResizeObserver(look).observe(row);         // answers first as soon as the row is laid out
  return arrows;
}

function shelfRow(title, books, note) {
  const row = BB.el('div', { class: 'shelf-row' }, books.map((book) => bookCard(book)));
  return BB.el('section', { class: 'shelf' },
    BB.el('div', { class: 'shelf-head' },
      BB.el('div', { class: 'shelf-name' }, BB.el('h2', {}, title), note ? BB.el('span', { class: 'dim' }, note) : null),
      shelfArrows(row)),
    BB.el('div', { class: 'shelf-stand' }, row, BB.el('div', { class: 'plank', 'aria-hidden': 'true' })));
}

function heroFor(pick) {
  const progress = BB.state.progress[pick.id];
  const going = placeIn(pick);
  const heroCover = BB.el('button', { class: 'hero-cover', 'aria-label': pick.title, onclick: () => { location.hash = '#/read/' + pick.id; } }, BB.cover(pick, 240));
  holdToReset(heroCover, pick);
  return BB.el('section', { class: 'hero' },
    heroCover,
    BB.el('div', { class: 'hero-words' },
      BB.el('span', { class: 'eyebrow' }, going ? 'Keep reading' : (BB.readState(pick, progress) === 'finished' ? 'Read it again' : 'New on the shelf')),
      BB.el('h1', {}, pick.title),
      BB.el('p', { class: 'dim' }, [pick.series && (pick.series + (pick.number != null ? ' · Book ' + pick.number : '')), pick.author, bookWords(pick)].filter(Boolean).join(' · ')),
      going ? BB.el('div', { class: 'hero-meter' }, BB.el('i', { style: { width: Math.round(progress.frac * 100) + '%' } })) : null,
      BB.el('button', { class: 'btn big primary', onclick: () => { location.hash = '#/read/' + pick.id; } },
        BB.icon('play'), going ? 'Keep going' : (pick.kind === 'video' ? 'Watch and read' : 'Read'))));
}

function greeting() {
  const hour = new Date().getHours();
  if (hour >= 19 || hour < 5) return 'Time for a bedtime story?';
  if (hour < 12) return 'Good morning! What shall we read?';
  return 'What shall we read?';
}

BB.brand = () => BB.el('div', { class: 'app-brand' },
  BB.el('img', { class: 'app-icon', src: './favicon.svg', alt: '' }),
  BB.el('span', { class: 'app-name' }, 'BRUH Books'),
  BB.el('button', { class: 'version-link', 'data-changelog': '', title: 'What’s new' }, 'v' + document.body.dataset.version));

BB.renderShelf = function () {
  const app = document.getElementById('app');
  const books = BB.visibleBooks();
  const kids = BB.mode === 'kids';
  document.body.dataset.mode = BB.mode;
  const choice = (mode, words) => BB.el('button', { 'aria-pressed': String(BB.mode === mode), onclick: () => showShelf(mode) }, words);
  const header = BB.el('header', { class: 'top' },
    BB.brand(),
    BB.el('div', { class: 'top-actions' },
      BB.state.canManage || !kids ? BB.el('button', { class: 'pill', onclick: openManage }, BB.icon('plus'), 'Add books') : null,
      BB.el('div', { class: 'switch', role: 'group', 'aria-label': 'Which books to show' },
        choice('kids', 'Kids’ shelf'), choice('all', 'Everything'))));
  const main = BB.el('main', { class: 'shelves' });
  if (!books.length) {
    main.append(emptyShelf(kids));
  } else {
    main.append(BB.el('p', { class: 'greeting' }, greeting()));
    // Everything then shows what Kids' shelf shows, and looks as if it did nothing.
    if (!kids && books.every((book) => book.shelf === 'kids')) {
      main.append(BB.el('p', { class: 'dim' }, 'Every book is on the kids’ shelf. Novels, and books moved off it, will show here.'));
    }
    // The banner is the book read last, and the row under it the others.
    const [last, ...others] = books.filter(placeIn).sort((a, b) => placeIn(b).at - placeIn(a).at);
    main.append(heroFor(last || [...books].sort((a, b) => b.added - a.added)[0]));
    if (others.length) main.append(shelfRow('Also started', others));
    const used = new Set();
    const series = new Map();
    for (const book of books) {
      if (!book.series) continue;
      if (!series.has(book.series)) series.set(book.series, []);
      series.get(book.series).push(book);
    }
    for (const [name, members] of [...series].sort((a, b) => a[0].localeCompare(b[0]))) {
      if (members.length < 2) continue;
      members.sort(BB.sortInSeries).forEach((book) => used.add(book.id));
      main.append(shelfRow(name, members, `${members.length} books`));
    }
    const rest = books.filter((book) => !used.has(book.id));
    const byTitle = (a, b) => a.title.localeCompare(b.title);
    const groups = [
      ['Stories that read themselves', rest.filter((b) => b.kind === 'video' && b.shelf === 'kids')],
      ['Picture books', rest.filter((b) => b.kind === 'pages' && b.shelf === 'kids')],
      ['Chapter books', rest.filter((b) => b.kind === 'novel' && b.shelf === 'kids')],
      ['The grown-ups’ shelf', rest.filter((b) => b.shelf !== 'kids')],
    ];
    for (const [title, members] of groups) if (members.length) main.append(shelfRow(title, members.sort(byTitle)));
  }
  if (BB.state.working) main.append(BB.el('p', { class: 'dim center' }, 'A new book is being put on the shelf…'));
  app.replaceChildren(header, main);
};

const WHERE_TO_ADD = 'A grown-up adds and removes books in Home Assistant: open Books in its sidebar and choose Add books.';

function emptyShelf(kids) {
  const port = `http://${location.hostname}:8109`;
  return BB.el('section', { class: 'empty' },
    BB.el('div', { class: 'empty-art', 'aria-hidden': 'true' }, BB.el('i'), BB.el('i'), BB.el('i')),
    BB.el('h1', {}, kids && BB.state.books.length ? 'No kids’ books yet' : 'The shelf is empty'),
    BB.state.canManage
      ? BB.el('p', { class: 'dim' }, 'Add a video storybook, a PDF picture book, an EPUB or a comic, and it appears here.')
      : BB.el('p', { class: 'dim' }, WHERE_TO_ADD),
    BB.state.canManage ? BB.el('button', { class: 'btn big primary', onclick: openManage }, BB.icon('plus'), 'Add books') : null,
    BB.state.canManage ? BB.el('p', { class: 'dim small' }, `Then read on any tablet in the house at ${port}`) : null);
}

async function showShelf(mode) {
  if (mode === BB.mode) return;
  if (mode === 'all' && !(await BB.grownUpGate())) return;
  BB.mode = mode;
  BB.store.set('mode', BB.mode);
  BB.renderShelf();
}

async function openManage() {
  if (!BB.state.canManage) {
    BB.dialog((box, close) => box.append(
      BB.el('h2', {}, 'Add books'),
      BB.el('p', { class: 'dim' }, WHERE_TO_ADD),
      BB.el('div', { class: 'row end' }, BB.el('button', { class: 'btn primary', onclick: () => close(true) }, 'OK'))));
    return;
  }
  if (BB.mode === 'kids' && !(await BB.grownUpGate())) return;
  location.hash = '#/manage';
}

/* ------------------------------------------------------------------- the sky */

function drawSky() {
  const sky = document.getElementById('sky');
  const stars = [];
  for (let i = 0; i < 70; i++) {
    stars.push(BB.el('i', { class: 'star', style: {
      left: (Math.random() * 100).toFixed(2) + '%', top: (Math.random() * 70).toFixed(2) + '%',
      animationDelay: (-Math.random() * 6).toFixed(2) + 's', opacity: (0.25 + Math.random() * 0.6).toFixed(2),
      transform: `scale(${(0.5 + Math.random()).toFixed(2)})` } }));
  }
  sky.replaceChildren(...stars);
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  // December and January: it snows on the shelf.
  if (!calm && (BB.state.month === 12 || BB.state.month === 1)) {
    for (let i = 0; i < 36; i++) {
      const size = 3 + Math.random() * 5;
      sky.append(BB.el('i', { class: 'flake', style: {
        left: (Math.random() * 100).toFixed(2) + '%', width: size.toFixed(1) + 'px', height: size.toFixed(1) + 'px',
        animationDuration: (9 + Math.random() * 12).toFixed(1) + 's', animationDelay: (-Math.random() * 20).toFixed(1) + 's',
        opacity: (0.35 + Math.random() * 0.5).toFixed(2) } }));
    }
  }
}

/* ------------------------------------------------------------------- routing */

BB.refresh = async function () {
  const data = await BB.api('library');
  const changed = data.rev !== BB.state.rev || data.working !== BB.state.working;
  BB.state = { books: data.books, progress: data.progress, rev: data.rev, canManage: data.can_manage,
    month: data.month, working: data.working, version: data.version };
  return changed;
};

async function route() {
  const hash = location.hash || '#/';
  const reader = document.getElementById('reader');
  const read = hash.match(/^#\/read\/([a-z0-9-]+)$/);
  // Pages for looking at the app without knowing a house's books: brAIn
  // photographs these to review the screens (#/look/shelf, #/look/manage,
  // #/look/video|pages|novel, and the same with /cover for the opening
  // screen). They show; they save nothing and can change nothing.
  const look = hash.match(/^#\/look\/(shelf|manage|video|pages|novel)(\/cover)?$/);
  if (look && ['video', 'pages', 'novel'].includes(look[1])) {
    const book = [...BB.state.books].sort((a, b) => a.title.localeCompare(b.title)).find((item) => item.kind === look[1]);
    if (!book) {
      if (BB.closeReader) BB.closeReader();
      reader.hidden = true;
      document.body.classList.remove('reading');
      document.getElementById('app').replaceChildren(BB.el('section', { class: 'empty' },
        BB.el('h1', {}, 'Nothing to show'), BB.el('p', { class: 'dim' }, `There is no ${look[1] === 'pages' ? 'picture book' : look[1] === 'video' ? 'video book' : 'novel'} on the shelf yet.`)));
      return;
    }
    reader.hidden = false;
    document.body.classList.add('reading');
    BB.openReader(book, { look: true, begin: !look[2] });
    return;
  }
  if (read) {
    const book = BB.bookById(read[1]);
    if (!book) { location.hash = '#/'; return; }
    reader.hidden = false;
    document.body.classList.add('reading');
    BB.openReader(book);
    return;
  }
  // Back from a book: its sound stops at once, but its last picture stays up
  // until the shelf behind it is drawn and its covers are painted. Emptying
  // the reader first showed a black screen, then a shelf with no covers.
  if (BB.stopReader) BB.stopReader();
  if (hash === '#/manage' && BB.state.canManage) BB.renderManage();
  else if (look && look[1] === 'manage') BB.renderManage({ look: true });
  else {
    if (look && look[1] === 'shelf') BB.mode = 'all';       // every shelf, for this look only
    BB.renderShelf();
    if (!reader.hidden) {
      const covers = [...document.querySelectorAll('#app img')].slice(0, 12);
      await Promise.race([
        Promise.all(covers.map((cover) => (cover.decode ? cover.decode().catch(() => {}) : null))),
        new Promise((resolve) => setTimeout(resolve, 600))]);
    }
  }
  if (!/^#\/(read\/|look\/(video|pages|novel))/.test(location.hash)) {
    reader.hidden = true;
    document.body.classList.remove('reading');
    if (BB.closeReader) BB.closeReader();
  }
}

async function start() {
  try {
    await BB.refresh();
  } catch (error) {
    document.getElementById('app').replaceChildren(BB.el('section', { class: 'empty' },
      BB.el('h1', {}, 'BRUH Books is not answering'), BB.el('p', { class: 'dim' }, error.message),
      BB.el('button', { class: 'btn primary', onclick: () => location.reload() }, 'Try again')));
    return;
  }
  // The sidebar is a signed-in grown-up; the house's port is whoever picked up the tablet.
  BB.mode = BB.store.get('mode', BB.state.canManage ? 'all' : 'kids');
  drawSky();
  window.addEventListener('hashchange', route);
  await route();
  setInterval(async () => {
    if (document.hidden || document.body.classList.contains('reading')) return;
    try {
      if (await BB.refresh() && (location.hash || '#/') === '#/') BB.renderShelf();
    } catch (_) { /* the next look will do */ }
  }, 15000);
}

/* Opened from the Home Screen icon: the app has the whole screen. */
if (window.navigator.standalone || window.matchMedia('(display-mode: standalone)').matches) {
  document.documentElement.classList.add('standalone');
}

document.addEventListener('DOMContentLoaded', start);
