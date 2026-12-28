/* BRUH Books: adding and fixing books. For grown-ups.
 *
 * Reached from Home Assistant's sidebar (or from anywhere on the house's
 * network when the owner has switched `manage_from_network` on): the server
 * refuses every call here otherwise, whatever this page shows.
 */
'use strict';

(function () {
  const { el, icon } = BB;
  const PIECE = 8 * 1024 * 1024;
  const ACCEPT = '.mp4,.m4v,.mov,.webm,.mkv,.pdf,.epub,.cbz,.zip,.bruhbook,.md,.markdown,.txt';
  const KIND_NAMES = { video: 'Video storybook', pages: 'Picture book', novel: 'Novel' };
  let uploads = [];
  let jobs = [];
  let removed = [];
  let poll = null;
  let seenRev = 0;

  function clock(seconds) {
    const whole = Math.max(0, seconds);
    const minutes = Math.floor(whole / 60);
    return `${minutes}:${(whole - minutes * 60).toFixed(1).padStart(4, '0')}`;
  }

  async function send(file, entry) {
    const id = [...crypto.getRandomValues(new Uint8Array(8))].map((b) => b.toString(16).padStart(2, '0')).join('');
    let offset = 0;
    let stumbles = 0;
    while (offset < file.size) {
      const piece = file.slice(offset, offset + PIECE);
      const query = new URLSearchParams({ id, name: file.name, offset, total: file.size });
      try {
        const response = await fetch('./api/manage/upload?' + query, { method: 'POST', body: piece });
        const data = await response.json().catch(() => ({}));
        if (response.status === 409 && typeof data.have === 'number') { offset = data.have; continue; }
        if (!response.ok) throw Object.assign(new Error(data.error || 'The upload was refused.'), { final: response.status < 500 });
        offset = data.have;
        stumbles = 0;
      } catch (error) {
        if (error.final || ++stumbles > 4) { entry.error = error.message || 'The upload stopped.'; paint(); return; }
        await new Promise((resolve) => setTimeout(resolve, 1500 * stumbles));
      }
      entry.sent = offset / file.size;
      paint();
    }
    entry.done = true;
    watch();
    paint();
  }

  async function addFiles(files) {
    for (const file of files) {
      const entry = { name: file.name, sent: 0, done: false, error: null };
      uploads.unshift(entry);
      paint();
      await send(file, entry);           // one at a time: the house's Wi-Fi is shared
    }
  }

  function watch() {
    if (poll) return;
    const look = async () => {
      try {
        const data = await BB.api('manage/jobs');
        jobs = data.jobs;
        if (data.rev !== seenRev) { seenRev = data.rev; await BB.refresh(); }
        paint();
        if (!jobs.some((job) => job.state === 'waiting' || job.state === 'working')) { clearInterval(poll); poll = null; }
      } catch (_) { /* the next look will do */ }
    };
    poll = setInterval(look, 1500);
    look();
  }

  function activity() {
    const rows = [];
    for (const entry of uploads) {
      if (entry.done) continue;
      rows.push(el('div', { class: 'job' + (entry.error ? ' failed' : '') },
        el('strong', {}, entry.name),
        el('span', { class: 'dim' }, entry.error || `Sending… ${Math.round(entry.sent * 100)}%`),
        entry.error ? null : el('span', { class: 'meter wide' }, el('i', { style: { width: (entry.sent * 100).toFixed(1) + '%' } }))));
    }
    for (const job of jobs) {
      rows.push(el('div', { class: 'job ' + job.state },
        el('strong', {}, job.name),
        el('span', { class: 'dim' }, job.message + (job.state === 'working' ? '…' : '')),
        job.state === 'working' ? el('span', { class: 'meter wide busy' }, el('i')) : null));
    }
    return rows;
  }

  function editDetails(book) {
    return BB.dialog((box, close) => {
      const field = (label, name, value, extra) => el('label', { class: 'form-row' }, el('span', {}, label),
        el('input', Object.assign({ class: 'field', name, value: value ?? '' }, extra || {})));
      const shelf = el('select', { class: 'field', name: 'shelf' },
        el('option', { value: 'kids', selected: book.shelf === 'kids' }, 'The kids’ shelf (everyone sees it)'),
        el('option', { value: 'grownups', selected: book.shelf !== 'kids' }, 'The grown-ups’ shelf (hidden on the kids’ shelf)'));
      const form = el('form', { class: 'form', onsubmit: async (event) => {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(form));
        try {
          await BB.api('manage/books/' + book.id, { json: data });
          await BB.refresh();
          close(true);
        } catch (error) { BB.toast(error.message); }
      } },
      el('h2', {}, 'Book details'),
      field('Title', 'title', book.title, { required: true, autofocus: true }),
      field('Author', 'author', book.author),
      field('Series', 'series', book.series, { placeholder: 'Books with the same series share a shelf' }),
      field('Number in the series', 'number', book.number, { inputmode: 'decimal' }),
      el('label', { class: 'form-row' }, el('span', {}, 'Shelf'), shelf),
      book.music ? [['music_under', 'Music while the story is read', book.music.under || 0.5],
        ['music_waiting', 'Music while the page waits', book.music.waiting || 0.85]].map(([name, label, value]) => {
        const shown = el('span', { class: 'dim' }, Math.round(value * 100) + '%');
        return el('label', { class: 'form-row' }, el('span', { class: 'row' }, el('span', { class: 'grow-word' }, label), shown),
          el('input', { type: 'range', class: 'scrub wide', name, min: 0, max: 1, step: 0.05, value,
            oninput: (event) => { shown.textContent = Math.round(event.target.value * 100) + '%'; } }));
      }) : null,
      book.kind === 'pages' ? el('label', { class: 'form-row' }, el('span', {}, 'The cover is'),
        el('select', { class: 'field', name: 'cover_from' },
          el('option', { value: 'whole', selected: (book.cover_from || 'whole') === 'whole' }, 'The whole first page'),
          el('option', { value: 'right', selected: book.cover_from === 'right' }, 'The right half of the first page (back and front covers side by side)'),
          el('option', { value: 'left', selected: book.cover_from === 'left' }, 'The left half of the first page'))) : null,
      el('div', { class: 'row end' },
        el('button', { type: 'button', class: 'btn ghost', onclick: () => close(false) }, 'Cancel'),
        el('button', { type: 'submit', class: 'btn primary' }, 'Save')));
      box.append(form);
    });
  }

  function removeBook(book) {
    return BB.dialog((box, close) => {
      box.append(el('h2', {}, `Take “${book.title}” off the shelf?`),
        el('p', { class: 'dim' }, 'It is kept for 30 days, in case this was a slip. Put it back from Taken off the shelf, on this page.'),
        el('div', { class: 'row end' },
          el('button', { class: 'btn ghost', autofocus: true, onclick: () => close(false) }, 'Keep it'),
          el('button', { class: 'btn danger', onclick: async () => {
            try { await BB.api('manage/books/' + book.id, { method: 'DELETE' }); await BB.refresh(); await lookForRemoved(); close(true); }
            catch (error) { BB.toast(error.message); }
          } }, 'Take it off')));
    });
  }

  async function lookForRemoved() {
    try { removed = (await BB.api('manage/removed')).removed; } catch (_) { /* the list as it was */ }
  }

  function removedRow(book) {
    return el('div', { class: 'manage-row' },
      el('div', { class: 'manage-words' },
        el('strong', {}, book.title),
        el('span', { class: 'dim' }, `Kept for ${book.days} more ${book.days === 1 ? 'day' : 'days'}`)),
      el('div', { class: 'manage-actions' },
        el('button', { class: 'btn ghost small', onclick: async () => {
          try {
            await BB.api('manage/removed/' + book.name, { method: 'POST' });
            await BB.refresh();
          } catch (error) { BB.toast(error.message); }
          await lookForRemoved();
          paint();
        } }, 'Put back')));
  }

  /* Where a video's pages turn. The app finds them itself; this is for the
     book where it stopped in the wrong place. */
  async function editPages(summary) {
    let book;
    try { book = await BB.api('books/' + summary.id); } catch (error) { BB.toast(error.message); return; }
    let starts = book.video.pages.map((page) => page.start);
    await BB.dialog((box, close) => {
      box.classList.add('pages-editor');
      const video = el('video', { src: BB.fileUrl(book, book.video.file), controls: true, playsinline: true, preload: 'metadata' });
      const list = el('div', { class: 'turns' });
      const status = el('span', { class: 'dim' });
      const draw = () => {
        starts = [...new Set(starts.map((s) => Math.round(s * 100) / 100))].filter((s) => s >= 0).sort((a, b) => a - b);
        if (starts[0] !== 0) starts.unshift(0);
        status.textContent = BB.pages(starts.length);
        list.replaceChildren(...starts.map((start, index) => el('div', { class: 'turn-row' },
          el('button', { class: 'btn ghost small grow', title: 'Play from two seconds before this turn', onclick: () => { video.currentTime = Math.max(0, start - 2); video.play(); } },
            `Page ${index + 1}`, el('span', { class: 'dim' }, clock(start))),
          index === 0 ? null : [
            el('button', { class: 'btn ghost small', 'aria-label': 'A little earlier', onclick: () => { starts[index] = Math.max(0.1, start - 0.2); draw(); } }, '−0.2s'),
            el('button', { class: 'btn ghost small', 'aria-label': 'A little later', onclick: () => { starts[index] = start + 0.2; draw(); } }, '+0.2s'),
            el('button', { class: 'btn ghost small', 'aria-label': 'Remove this page turn', onclick: () => { starts.splice(index, 1); draw(); } }, icon('close'))])));
      };
      const again = async (sensitivity) => {
        status.textContent = 'Looking for the page turns…';
        try {
          const found = await BB.api(`manage/books/${book.id}/redetect`, { json: { sensitivity } });
          starts = found.pages.map((page) => page.start);
        } catch (error) { BB.toast(error.message); }
        draw();
      };
      box.append(
        el('h2', {}, 'Where the pages turn'),
        el('p', { class: 'dim' }, 'The book stops just before each of these moments and waits for “Turn the page”. Pause the video where a page begins to turn and add a turn there.'),
        el('div', { class: 'editor-grid' },
          el('div', { class: 'editor-video' }, video,
            el('div', { class: 'row' },
              el('button', { class: 'btn primary', onclick: () => { starts.push(video.currentTime); draw(); } }, icon('plus'), 'Add a page turn here'),
              status)),
          el('div', { class: 'editor-list' }, list,
            el('div', { class: 'row wrap' }, el('span', { class: 'dim' }, 'Find them again:'),
              el('button', { class: 'btn ghost small', onclick: () => again('low') }, 'Fewer'),
              el('button', { class: 'btn ghost small', onclick: () => again('normal') }, 'Normal'),
              el('button', { class: 'btn ghost small', onclick: () => again('high') }, 'More')))),
        el('div', { class: 'row end' },
          el('button', { class: 'btn ghost', onclick: () => close(false) }, 'Cancel'),
          el('button', { class: 'btn primary', onclick: async () => {
            try { await BB.api(`manage/books/${book.id}/pages`, { json: { starts } }); await BB.refresh(); close(true); }
            catch (error) { BB.toast(error.message); }
          } }, 'Save')));
      draw();
    }, { wide: true });
    paint();
  }

  function bookRow(book) {
    const after = async (work) => { await work; paint(); };
    return el('div', { class: 'manage-row' },
      BB.cover(book, 72),
      el('div', { class: 'manage-words' },
        el('strong', {}, book.title),
        el('span', { class: 'dim' }, [KIND_NAMES[book.kind], book.series && `${book.series}${book.number != null ? ' ' + book.number : ''}`,
          book.kind === 'novel' ? BB.chapters(book.count) : BB.pages(book.count),
          book.shelf === 'kids' ? 'Kids’ shelf' : 'Grown-ups’ shelf'].filter(Boolean).join(' · '))),
      el('div', { class: 'manage-actions' },
        book.kind === 'video' ? el('button', { class: 'btn ghost small', onclick: () => editPages(book) }, 'Page turns') : null,
        el('button', { class: 'btn ghost small', onclick: () => after(editDetails(book)) }, 'Details'),
        el('button', { class: 'btn ghost small', onclick: () => after(removeBook(book)) }, 'Remove')));
  }

  function paint() {
    if (location.hash !== '#/manage' && location.hash !== '#/look/manage') return;
    const app = document.getElementById('app');
    const picker = el('input', { type: 'file', multiple: true, accept: ACCEPT, hidden: true,
      onchange: () => { addFiles([...picker.files]); picker.value = ''; } });
    const drop = el('div', { class: 'drop', tabindex: '0', role: 'button',
      onclick: () => picker.click(),
      onkeydown: (event) => { if (event.key === 'Enter' || event.key === ' ') picker.click(); },
      ondragover: (event) => { event.preventDefault(); drop.classList.add('over'); },
      ondragleave: () => drop.classList.remove('over'),
      ondrop: (event) => { event.preventDefault(); drop.classList.remove('over'); addFiles([...event.dataTransfer.files]); } },
    icon('plus', 'drop-plus'),
    el('strong', {}, 'Drop books here, or tap to choose'),
    el('span', { class: 'dim' }, 'A read-aloud video (MP4), a picture book (PDF), a novel (EPUB or Markdown) or a comic (CBZ)'),
    picker);
    const books = [...BB.state.books].sort((a, b) => (a.series || a.title).localeCompare(b.series || b.title) || BB.sortInSeries(a, b));
    const doing = activity();
    app.replaceChildren(
      el('header', { class: 'top' },
        el('button', { class: 'pill', onclick: () => { location.hash = '#/'; } }, icon('back'), 'The shelf'),
        el('div', { class: 'brand' }, icon('logo', 'brand-mark'), el('span', {}, 'BRUH Books'))),
      el('main', { class: 'manage' },
        el('h1', {}, 'Add books'),
        drop,
        doing.length ? el('section', { class: 'card' }, doing) : null,
        el('section', { class: 'card tips' },
          el('h2', {}, 'Good to know'),
          el('ul', {},
            el('li', {}, 'On a tablet, open ', el('strong', {}, `http://${location.hostname}:8109`), ' and use Share › Add to Home Screen. It opens like an app, full screen.'),
            el('li', {}, 'A video storybook is played one page at a time: the app finds where the pages turn. If it stops in the wrong place, use Page turns below.'),
            el('li', {}, 'You can also copy files into Home Assistant’s ', el('strong', {}, 'media/bruh-books'), ' folder. They turn into books within a minute.'),
            el('li', {}, 'New books go on the kids’ shelf, except novels. Details moves a book between shelves.'))),
        el('section', { class: 'card' },
          el('h2', {}, `On the shelf (${books.length})`),
          books.length ? books.map(bookRow) : el('p', { class: 'dim' }, 'Nothing yet.')),
        removed.length ? el('section', { class: 'card' },
          el('h2', {}, `Taken off the shelf (${removed.length})`),
          removed.map(removedRow)) : null,
        el('p', { class: 'dim' }, 'BRUH Books ',
          el('button', { class: 'version-link', 'data-changelog': '', title: 'What’s new' }, 'v' + document.body.dataset.version))));
  }

  BB.renderManage = function (options) {
    document.body.dataset.mode = 'all';
    paint();
    // A look (#/look/manage) draws the screen from what any reader may
    // know and asks the server nothing only a manager may ask.
    if (!(options && options.look)) { watch(); lookForRemoved().then(paint); }
  };
}());
