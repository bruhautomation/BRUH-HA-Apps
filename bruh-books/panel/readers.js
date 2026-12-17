/* BRUH Books: the three ways a book is read.
 *
 *   video  a read-aloud video. It plays one page, stops before the page
 *          turns, and waits for "Turn the page".
 *   pages  a picture book. Its pages are turned by hand, like paper.
 *   novel  chapters of text, set like a printed page and turned one screen
 *          at a time.
 *
 * Each reader is a function given a context ({ book, root, startAt, finish,
 * save }) that builds its screen in `root` and answers { close() }.
 */
'use strict';

(function () {
  const { el, icon } = BB;
  let current = null;

  BB.closeReader = function () {
    if (current) { try { current.close(); } catch (_) { /* already gone */ } }
    current = null;
    const root = document.getElementById('reader');
    root.replaceChildren();
    root.className = '';
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  };

  BB.openReader = async function (summary) {
    BB.closeReader();
    const root = document.getElementById('reader');
    root.className = 'kind-' + summary.kind;
    let book;
    try {
      book = await BB.api('books/' + summary.id);
    } catch (error) {
      BB.toast(error.message);
      location.hash = '#/';
      return;
    }
    const progress = book.progress && !book.progress.done && book.progress.frac > 0 ? book.progress : null;
    const begin = (startAt) => {
      BB.voice.wake();
      BB.haptic();
      root.replaceChildren();
      const context = {
        book, root, startAt,
        save: (data) => BB.saveProgress(book, data),
        finish: () => finish(book, root),
      };
      current = READERS[book.kind](context);
    };
    showStart(book, root, progress, begin);
  };

  function leave() { location.hash = '#/'; }

  /* The opening screen: the cover, and one big button. The tap on it is also
     what lets a tablet play sound, which it will not do unasked. */
  function showStart(book, root, progress, begin) {
    const verb = book.kind === 'video' ? 'Watch and read' : 'Read';
    const backdrop = el('div', { class: 'start-back' });
    if (book.cover) backdrop.style.backgroundImage = `url("${BB.fileUrl(book, book.cover)}?a=${book.added}")`;
    const where = progress && progress.pos ? whereWords(book, progress.pos) : '';
    root.append(el('div', { class: 'start' }, backdrop,
      el('button', { class: 'round close-corner', 'aria-label': 'Back to the shelf', onclick: leave }, icon('close')),
      el('div', { class: 'start-card' },
        el('div', { class: 'start-cover' }, BB.cover(book, Math.min(420, Math.round(window.innerHeight * 0.5)))),
        el('div', { class: 'start-words' },
          book.series ? el('span', { class: 'eyebrow' }, book.series + (book.number != null ? ' · Book ' + book.number : '')) : null,
          el('h1', {}, book.title),
          book.author ? el('p', { class: 'dim' }, 'by ' + book.author) : null,
          el('div', { class: 'start-actions' },
            progress
              ? [el('button', { class: 'btn big primary', autofocus: true, onclick: () => begin(progress.pos || null) }, icon('play'), 'Keep going' + (where ? ' · ' + where : '')),
                el('button', { class: 'btn big ghost', onclick: () => begin(null) }, icon('again'), 'Start again')]
              : el('button', { class: 'btn big primary', autofocus: true, onclick: () => begin(null) }, icon('play'), verb))))));
  }

  function whereWords(book, pos) {
    if (book.kind === 'novel' && pos.chapter != null) return (book.chapters[pos.chapter] || {}).title || '';
    if (pos.page != null) return 'page ' + (Math.round(pos.page) + 1);
    return '';
  }

  /* The End. */
  function finish(book, root) {
    BB.saveProgress(book, { frac: 1, done: true, pos: {} });
    BB.haptic('big');
    if (current) { try { current.close(); } catch (_) { /* gone */ } current = null; }
    const next = BB.nextInSeries(book);
    const stars = [];
    for (let i = 0; i < 26; i++) {
      stars.push(el('i', { class: 'burst', html: BB.icons.star, style: {
        left: (5 + Math.random() * 90).toFixed(1) + '%', top: (5 + Math.random() * 70).toFixed(1) + '%',
        width: (14 + Math.random() * 26).toFixed(0) + 'px', animationDelay: (Math.random() * 1.2).toFixed(2) + 's',
        color: ['#ffd166', '#ff8fa3', '#8ecae6', '#ffffff'][i % 4] } }));
    }
    root.replaceChildren(el('div', { class: 'finish' }, ...stars,
      el('div', { class: 'finish-card' },
        el('h1', {}, 'The End'),
        el('p', { class: 'dim' }, book.title),
        next ? el('button', { class: 'next-book', onclick: () => { location.hash = '#/read/' + next.id; } },
          BB.cover(next, 150), el('span', {}, el('span', { class: 'eyebrow' }, 'Next'), el('strong', {}, next.title), el('span', { class: 'btn primary' }, icon('play'), 'Read it'))) : null,
        el('div', { class: 'row center' },
          el('button', { class: 'btn big ghost', onclick: () => BB.openReader(book) }, icon('again'), 'Again!'),
          el('button', { class: 'btn big ' + (next ? 'ghost' : 'primary'), onclick: leave }, 'Back to the shelf')))));
  }

  /* Bars that step out of the way while a book is being read. */
  function chrome(root, { linger = 2600 } = {}) {
    let timer = null;
    let held = false;
    const show = () => {
      root.classList.remove('quiet');
      clearTimeout(timer);
      if (!held) timer = setTimeout(() => root.classList.add('quiet'), linger);
    };
    return {
      show,
      hide() { clearTimeout(timer); if (!held) root.classList.add('quiet'); },
      toggle() { if (root.classList.contains('quiet')) show(); else this.hide(); },
      hold(on) { held = on; if (on) { clearTimeout(timer); root.classList.remove('quiet'); } else show(); },
      stop() { clearTimeout(timer); },
    };
  }

  function fullscreenButton(root) {
    if (!document.fullscreenEnabled) return null;
    return el('button', { class: 'round', 'aria-label': 'Full screen', onclick: () => {
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else root.requestFullscreen().catch(() => {});
    } }, icon('full'));
  }

  /* Everything a reader listens to outside its own screen (the keyboard, the
     window, the shared #reader element) is tied to one signal and let go
     together when the book is closed: a listener left behind would act on
     the next book. */
  function keys(map, signal) {
    document.addEventListener('keydown', (event) => {
      if (event.target.matches && event.target.matches('input, textarea, select')) return;
      if (document.querySelector('.scrim')) return;          // a dialog is open
      const action = map[event.key];
      if (action) { event.preventDefault(); action(); }
    }, { signal });
  }

  /* Left and right swipes, taps by where they land, and a finger held still
     (`onHold`, given where it is). `onTap`, when given, takes every tap in
     place of the three zones. */
  function gestures(target, { onNext, onPrev, onMiddle, onTap, onHold }) {
    let down = null;
    let holdTimer = null;
    const drop = () => { clearTimeout(holdTimer); down = null; };
    target.addEventListener('pointerdown', (event) => {
      if (event.target.closest('button, input')) return;
      down = { x: event.clientX, y: event.clientY, t: Date.now(), held: false };
      clearTimeout(holdTimer);
      if (onHold) {
        const spot = down;
        holdTimer = setTimeout(() => { if (down === spot) { spot.held = true; onHold(spot.x, spot.y); } }, 480);
      }
    });
    target.addEventListener('pointermove', (event) => {
      if (down && !down.held && Math.hypot(event.clientX - down.x, event.clientY - down.y) > 10) clearTimeout(holdTimer);
    });
    target.addEventListener('pointerup', (event) => {
      if (!down) return;
      const dx = event.clientX - down.x;
      const dy = event.clientY - down.y;
      const quick = Date.now() - down.t < 700;
      const held = down.held;
      drop();
      if (held) return;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.4) { (dx < 0 ? onNext : onPrev)(); return; }
      if (!quick || Math.abs(dx) > 12 || Math.abs(dy) > 12) return;
      if (onTap) { onTap(); return; }
      const box = target.getBoundingClientRect();
      const at = (event.clientX - box.left) / box.width;
      if (at > 0.68) onNext(); else if (at < 0.32) onPrev(); else onMiddle();
    });
    target.addEventListener('pointercancel', drop);
    // A held finger must not bring up the browser's own menu or loupe.
    target.addEventListener('contextmenu', (event) => event.preventDefault());
  }

  /* ---------------------------------------------------------------- video */

  function videoReader({ book, root, startAt, finish, save }) {
    const pages = book.video.pages;
    const last = pages.length - 1;
    let page = startAt && startAt.page != null ? Math.min(last, Math.max(0, Math.round(startAt.page))) : 0;
    let waiting = false;
    let ended = false;
    let frame = 0;
    let auto = BB.store.get('video.auto', false);
    const life = new AbortController();

    const video = el('video', { src: BB.fileUrl(book, book.video.file), playsinline: true, 'webkit-playsinline': true, preload: 'auto' });
    const counter = el('span', { class: 'counter' });
    const pips = el('div', { class: 'pips' }, pages.map((_, index) =>
      el('button', { class: 'pip', 'aria-label': 'Page ' + (index + 1), onclick: (event) => { event.stopPropagation(); go(index); } })));
    const playButton = el('button', { class: 'round big', 'aria-label': 'Pause', onclick: (event) => { event.stopPropagation(); togglePlay(); } }, icon('pause'));
    const autoButton = el('button', { class: 'round' + (auto ? ' on' : ''), 'aria-label': 'Keep reading without stopping', 'aria-pressed': String(auto),
      title: 'Keep reading without stopping', onclick: (event) => {
        event.stopPropagation();
        auto = !auto;
        BB.store.set('video.auto', auto);
        autoButton.classList.toggle('on', auto);
        autoButton.setAttribute('aria-pressed', String(auto));
        BB.toast(auto ? 'It will keep reading without stopping.' : 'It will wait for you to turn each page.');
        if (auto && waiting) turn();
      } }, icon('loop'));
    const turnButton = el('button', { class: 'turn', hidden: true, onclick: turn },
      el('span', { class: 'turn-icon', html: BB.icons.turn }), el('span', {}, 'Turn the page'));
    const stage = el('div', { class: 'vstage' }, video, turnButton);
    const top = el('div', { class: 'rbar top' },
      el('button', { class: 'round', 'aria-label': 'Back to the shelf', onclick: leave }, icon('close')),
      el('span', { class: 'rtitle' }, book.title), counter, fullscreenButton(root));
    const bottom = el('div', { class: 'rbar bottom' },
      el('button', { class: 'round', 'aria-label': 'Page before', onclick: (event) => { event.stopPropagation(); back(); } }, icon('back')),
      el('button', { class: 'round', 'aria-label': 'Read this page again', onclick: (event) => { event.stopPropagation(); go(page); } }, icon('again')),
      playButton, pips, autoButton);
    root.append(stage, top, bottom);
    const bars = chrome(root);

    function paint() {
      counter.textContent = `Page ${page + 1} of ${pages.length}`;
      [...pips.children].forEach((pip, index) => {
        pip.classList.toggle('done', index < page);
        pip.classList.toggle('here', index === page);
      });
      playButton.replaceChildren(icon(video.paused && !waiting ? 'play' : 'pause'));
      playButton.setAttribute('aria-label', video.paused ? 'Play' : 'Pause');
      turnButton.hidden = !waiting;
      root.classList.toggle('waiting', waiting);
    }

    function remember() { save({ frac: page / pages.length, pos: { page } }); }

    function play() {
      video.volume = 1;
      const started = video.play();
      if (started && started.catch) started.catch(() => { bars.hold(true); paint(); });
    }

    function go(index) {
      page = Math.min(last, Math.max(0, index));
      waiting = false;
      ended = false;
      // A page starts where the turn into it starts, so the turn is seen.
      video.currentTime = pages[page].start;
      bars.hold(false);
      play();
      remember();
      paint();
    }

    function back() {
      const into = video.currentTime - pages[page].start;
      go(into > 4 || page === 0 ? page : page - 1);
    }

    function turn() {
      if (!waiting) return;
      BB.haptic();
      waiting = false;
      page = Math.min(last, page + 1);
      bars.hold(false);
      play();
      remember();
      paint();
    }

    function togglePlay() {
      if (waiting) { turn(); return; }
      if (video.paused) { bars.hold(false); play(); } else { video.pause(); bars.hold(true); }
      paint();
    }

    /* Watched every frame while it plays: `timeupdate` comes four times a
       second, which is late enough to show the start of the next page. */
    function watch() {
      frame = requestAnimationFrame(watch);
      if (video.paused || waiting || ended) return;
      const now = video.currentTime;
      if (page < last) {
        const end = pages[page].end;
        // Reached by playing, not by a jump: a jump far past the end is
        // followed below instead of being taken for the end of this page.
        if (now >= end - 0.04 && now < end + 0.6) {
          if (auto) { page += 1; remember(); paint(); return; }
          video.pause();
          video.volume = 1;
          waiting = true;
          BB.haptic('soft');
          bars.hold(true);
          paint();
          return;
        }
        // The music is eased down for the last third of a second, so the stop
        // is not a cut. (An iPad ignores this: its volume is the buttons'.)
        if (!auto && end - now < 0.35) video.volume = Math.max(0, (end - now) / 0.35);
      }
      // Scrubbed or skipped somewhere else: the page follows the picture.
      if (now < pages[page].start - 0.5 || now > pages[page].end + 0.5) {
        const found = pages.findIndex((p) => now >= p.start && now < p.end);
        if (found >= 0 && found !== page) { page = found; paint(); }
      }
    }

    video.addEventListener('ended', () => { ended = true; finish(); });
    video.addEventListener('play', paint);
    video.addEventListener('pause', paint);
    video.addEventListener('error', () => BB.toast('This video would not play.'));
    gestures(stage, {
      // A swipe turns the page like the paper books; a tap is the big button.
      onNext: () => (waiting ? turn() : go(page + 1)),
      onPrev: back,
      onTap: () => {
        if (waiting) { turn(); return; }
        if (video.paused) { togglePlay(); return; }
        if (root.classList.contains('quiet')) bars.show(); else togglePlay();
      },
    });
    root.addEventListener('pointermove', (event) => { if (event.pointerType === 'mouse' && !waiting && !video.paused) bars.show(); }, { signal: life.signal });
    keys({
      ' ': togglePlay, Enter: togglePlay, ArrowRight: () => (waiting ? turn() : go(page + 1)),
      ArrowLeft: back, Escape: leave,
    }, life.signal);

    video.currentTime = pages[page].start;
    play();
    paint();
    bars.show();
    frame = requestAnimationFrame(watch);
    return { close() { cancelAnimationFrame(frame); life.abort(); bars.stop(); video.pause(); video.removeAttribute('src'); video.load(); } };
  }

  /* ---------------------------------------------------------------- pages */

  let audioContext = null;
  function paperSound() {
    try {
      audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)();
      const ctx = audioContext;
      if (ctx.state === 'suspended') ctx.resume();
      const length = Math.floor(ctx.sampleRate * 0.34);
      const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < length; i++) {
        const t = i / length;
        data[i] = (Math.random() * 2 - 1) * Math.sin(Math.PI * t) ** 1.5 * (0.6 + 0.4 * Math.sin(t * 40));
      }
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      const filter = ctx.createBiquadFilter();
      filter.type = 'bandpass';
      filter.Q.value = 0.8;
      filter.frequency.setValueAtTime(900, ctx.currentTime);
      filter.frequency.exponentialRampToValueAtTime(3800, ctx.currentTime + 0.3);
      const gain = ctx.createGain();
      gain.gain.value = 0.16;
      source.connect(filter).connect(gain).connect(ctx.destination);
      source.start();
    } catch (_) { /* a book turns silently where sound is not allowed */ }
  }

  function loaded(src) {
    return new Promise((resolve) => {
      const picture = new Image();
      const done = () => resolve();
      picture.onload = done;
      picture.onerror = done;
      picture.src = src;
      if (picture.decode) picture.decode().then(done, done);
      setTimeout(done, 2500);
    });
  }

  function pagesReader({ book, root, startAt, finish, save }) {
    const pages = book.pages;
    const src = (index) => BB.fileUrl(book, pages[index].image);
    const ratio = pages[0].w / pages[0].h;
    const hasVoice = pages.some((p) => p.audio);
    let sound = BB.store.get('pages.sound', true);
    let wantSpread = BB.store.get('pages.spread', true);
    let spread = false;
    let views = [];
    let at = 0;
    let busy = false;
    let voice = null;
    const life = new AbortController();

    const left = el('div', { class: 'pg left' }, el('img', { alt: '', draggable: 'false' }));
    const right = el('div', { class: 'pg right' }, el('img', { alt: '', draggable: 'false' }));
    const bookEl = el('div', { class: 'pbook' }, left, right);
    const stage = el('div', { class: 'pstage' }, bookEl);
    const counter = el('span', { class: 'counter' });
    const slider = el('input', { type: 'range', class: 'scrub', min: 0, step: 1, 'aria-label': 'Page',
      oninput: () => { counter.textContent = label(Number(slider.value)); }, onchange: () => jump(Number(slider.value)) });
    const soundButton = el('button', { class: 'round', 'aria-label': 'Sound', onclick: () => {
      sound = !sound;
      BB.store.set('pages.sound', sound);
      paintButtons();
      if (!sound && voice) voice.pause(); else speak();
    } });
    const layoutButton = book.layout === 'spread' ? el('button', { class: 'round', 'aria-label': 'One page or two', onclick: () => {
      wantSpread = !wantSpread;
      BB.store.set('pages.spread', wantSpread);
      arrange(firstPageShown());
    } }) : null;
    const top = el('div', { class: 'rbar top' },
      el('button', { class: 'round', 'aria-label': 'Back to the shelf', onclick: leave }, icon('close')),
      el('span', { class: 'rtitle' }, book.title), counter, layoutButton, soundButton, fullscreenButton(root));
    const bottom = el('div', { class: 'rbar bottom' },
      el('button', { class: 'round', 'aria-label': 'Page before', onclick: () => step(-1) }, icon('back')),
      slider,
      el('button', { class: 'round', 'aria-label': 'Next page', onclick: () => step(1) }, icon('next')));
    root.append(stage, top, bottom);
    const bars = chrome(root, { linger: 3200 });

    function paintButtons() {
      soundButton.replaceChildren(icon(sound ? 'sound' : 'mute'));
      if (layoutButton) layoutButton.replaceChildren(icon(spread ? 'one' : 'two'));
    }

    function firstPageShown() {
      const view = views[at] || [0];
      return view.find((index) => index !== null) ?? 0;
    }

    function label(viewIndex) {
      const shown = (views[viewIndex] || []).filter((index) => index !== null).map((index) => index + 1);
      return (shown.length > 1 ? `Pages ${shown[0]}–${shown[1]}` : `Page ${shown[0]}`) + ` of ${pages.length}`;
    }

    /* Lay the book out for the screen: two tall pages side by side when the
       screen is wide enough, otherwise one page at a time. */
    function arrange(keepPage) {
      const box = stage.getBoundingClientRect();
      const wide = box.width / box.height > 1.15;
      spread = book.layout === 'spread' && wantSpread && wide;
      views = [];
      if (spread) {
        views.push([null, 0]);
        for (let index = 1; index < pages.length; index += 2) views.push([index, index + 1 < pages.length ? index + 1 : null]);
      } else {
        for (let index = 0; index < pages.length; index++) views.push([index]);
      }
      const across = spread ? 2 * ratio : ratio;
      const width = Math.floor(Math.min(box.width, box.height * across));
      bookEl.style.width = width + 'px';
      bookEl.style.height = Math.floor(width / across) + 'px';
      bookEl.classList.toggle('spread', spread);
      bookEl.classList.toggle('single', !spread);
      at = Math.max(0, views.findIndex((view) => view.includes(keepPage)));
      slider.max = views.length - 1;
      show();
      paintButtons();
    }

    function put(holder, index) {
      const picture = holder.firstChild;
      if (index === null || index === undefined) { holder.classList.add('none'); picture.removeAttribute('src'); return; }
      holder.classList.remove('none');
      if (picture.getAttribute('src') !== src(index)) picture.src = src(index);
      picture.alt = pages[index].text || `Page ${index + 1}`;
    }

    function settle() {
      const view = views[at];
      bookEl.classList.toggle('closed-front', spread && view[0] === null);
      bookEl.classList.toggle('closed-back', spread && view[1] === null);
    }

    function show() {
      const view = views[at];
      if (spread) { put(left, view[0]); put(right, view[1]); } else { put(left, null); put(right, view[0]); }
      settle();
      slider.value = at;
      counter.textContent = label(at);
      for (const near of [views[at + 1], views[at - 1]]) {
        for (const index of near || []) if (index !== null) new Image().src = src(index);
      }
    }

    function remember() {
      const page = firstPageShown();
      save({ frac: at / Math.max(1, views.length - 1) * 0.999, pos: { page } });
    }

    function speak() {
      if (voice) { voice.pause(); voice = null; }
      if (!hasVoice || !sound) return;
      const queue = (views[at] || []).filter((index) => index !== null && pages[index].audio).map((index) => BB.fileUrl(book, pages[index].audio));
      const playNext = () => {
        const next = queue.shift();
        if (!next) return;
        voice = new Audio(next);
        voice.addEventListener('ended', playNext);
        voice.play().catch(() => {});
      };
      playNext();
    }

    async function turnTo(target) {
      if (busy || target === at) return;
      if (target >= views.length) { finish(); return; }
      if (target < 0) return;
      busy = true;
      const from = views[at];
      const to = views[target];
      const forward = target > at;
      await Promise.all(to.filter((index) => index !== null).map((index) => loaded(src(index))));
      const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (calm || Math.abs(target - at) > 1) {
        bookEl.classList.add('swap');
        await new Promise((resolve) => setTimeout(resolve, 140));
        at = target;
        show();
        bookEl.classList.remove('swap');
      } else {
        if (sound) paperSound();
        BB.haptic();
        const face = (index, side) => el('div', { class: 'face ' + side },
          index === null || index === undefined ? null : el('img', { src: src(index), alt: '', draggable: 'false' }));
        let leaf;
        if (spread) {
          // The leaf is the page being turned: its front is the page leaving,
          // its back the page arriving. What it uncovers is already underneath.
          leaf = el('div', { class: 'leaf ' + (forward ? 'fwd' : 'back') },
            face(forward ? from[1] : from[0], 'front'), face(forward ? to[0] : to[1], 'behind'));
          if (forward) put(right, to[1]); else put(left, to[0]);
        } else if (forward) {
          leaf = el('div', { class: 'leaf solo fwd' }, face(from[0], 'front'));
          put(right, to[0]);
        } else {
          leaf = el('div', { class: 'leaf solo back' }, face(to[0], 'front'));
        }
        bookEl.append(leaf);
        void leaf.offsetWidth;                      // start from the first pose
        at = target;
        settle();
        leaf.classList.add('go');
        await new Promise((resolve) => setTimeout(resolve, spread ? 760 : 560));
        show();
        leaf.remove();
      }
      busy = false;
      remember();
      speak();
    }

    const step = (by) => { bars.hide(); turnTo(at + by); };
    const jump = (target) => turnTo(target);

    /* A finger held on a word says it. The words' places were read from the
       PDF when the book was made; a page that is only a picture has none. */
    const wordCache = new Map();
    async function sayWordAt(x, y) {
      if (busy) return;
      for (const [holder, index] of spread ? [[left, views[at][0]], [right, views[at][1]]] : [[right, views[at][0]]]) {
        if (index === null || index === undefined) continue;
        const picture = holder.firstChild.getBoundingClientRect();
        // The picture is fitted inside its half: find the drawn page within it.
        const scale = Math.min(picture.width / pages[index].w, picture.height / pages[index].h);
        const drawnW = pages[index].w * scale;
        const drawnH = pages[index].h * scale;
        const originX = picture.left + (picture.width - drawnW) / 2;
        const originY = picture.top + (picture.height - drawnH) / 2;
        const px = (x - originX) / drawnW;
        const py = (y - originY) / drawnH;
        if (px < 0 || px > 1 || py < 0 || py > 1) continue;
        if (!pages[index].words) return;
        if (!wordCache.has(index)) {
          try { wordCache.set(index, (await BB.api(`books/${book.id}/words/${index}`)).words); }
          catch (_) { wordCache.set(index, []); }
        }
        let best = null;
        let bestGap = 0.03;                     // a near miss still counts
        for (const word of wordCache.get(index)) {
          const gapX = Math.max(word[0] - px, 0, px - word[2]);
          const gapY = Math.max(word[1] - py, 0, py - word[3]);
          const gap = Math.hypot(gapX, gapY * drawnH / drawnW);
          if (gap < bestGap) { bestGap = gap; best = word; }
        }
        if (!best) return;
        const spoken = best[4].replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
        if (!spoken) return;
        BB.showWord({ left: originX + best[0] * drawnW, top: originY + best[1] * drawnH,
          width: (best[2] - best[0]) * drawnW, height: (best[3] - best[1]) * drawnH }, spoken);
        return;
      }
    }

    gestures(stage, { onNext: () => step(1), onPrev: () => step(-1), onMiddle: () => bars.toggle(), onHold: sayWordAt });
    keys({ ArrowRight: () => step(1), ' ': () => step(1), PageDown: () => step(1), ArrowLeft: () => step(-1), PageUp: () => step(-1), Escape: leave }, life.signal);
    window.addEventListener('resize', () => arrange(firstPageShown()), { signal: life.signal });

    arrange(startAt && startAt.page != null ? Math.round(startAt.page) : 0);
    bars.show();
    speak();
    return { close() { life.abort(); bars.stop(); if (voice) voice.pause(); } };
  }

  /* ---------------------------------------------------------------- novel */

  const THEMES = [['paper', 'Paper'], ['sepia', 'Sepia'], ['night', 'Night']];
  const SIZES = [16, 18, 20, 22, 24, 27, 30];

  function novelReader({ book, root, startAt, finish, save }) {
    const chapters = book.chapters;
    const totalWords = chapters.reduce((sum, chapter) => sum + (chapter.words || 0), 0) || 1;
    const prefs = Object.assign({ theme: 'paper', size: 20, face: 'serif' }, BB.store.get('novel.prefs', {}));
    let chapter = startAt && startAt.chapter != null ? Math.min(chapters.length - 1, Math.max(0, Math.round(startAt.chapter))) : 0;
    let page = 0;
    let pageCount = 1;
    let stepWidth = 0;
    let loading = 0;
    const life = new AbortController();

    const flow = el('div', { class: 'nflow' });
    const frame = el('div', { class: 'nframe' }, flow);
    const foot = el('div', { class: 'nfoot' }, el('span', { class: 'nfoot-chapter' }), el('span', { class: 'nfoot-left' }), el('span', { class: 'nfoot-all' }));
    const line = el('div', { class: 'nline' }, el('i'));
    const stage = el('div', { class: 'nstage' }, frame, foot, line);
    const top = el('div', { class: 'rbar top' },
      el('button', { class: 'round', 'aria-label': 'Back to the shelf', onclick: leave }, icon('close')),
      el('span', { class: 'rtitle' }, book.title),
      el('button', { class: 'round', 'aria-label': 'Chapters', onclick: contents }, icon('list')),
      el('button', { class: 'round letters', 'aria-label': 'How the page looks', onclick: looks }, 'Aa'),
      fullscreenButton(root));
    root.append(stage, top);
    const bars = chrome(root, { linger: 3000 });

    function dress() {
      root.dataset.theme = prefs.theme;
      root.dataset.face = prefs.face;
      flow.style.fontSize = prefs.size + 'px';
    }

    /* Set the chapter in columns one screen wide and count them: the page is
       a window that slides along the row. */
    function layout(keepFraction) {
      const fraction = keepFraction !== undefined ? keepFraction : (pageCount > 1 ? page / pageCount : 0);
      const style = getComputedStyle(frame);
      const width = frame.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const height = frame.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      const columns = width >= 940 && width > height * 1.15 ? 2 : 1;
      // As wide as both side margins together, so the next page starts exactly
      // where the far margin ends and never shows in this one.
      const gap = Math.round(parseFloat(style.paddingLeft) * 2);
      flow.style.transition = 'none';
      flow.style.height = height + 'px';
      flow.style.columnGap = gap + 'px';
      flow.style.columnWidth = Math.floor((width - gap * (columns - 1)) / columns) + 'px';
      stepWidth = width + gap;
      pageCount = Math.max(1, Math.round((flow.scrollWidth + gap) / stepWidth));
      page = Math.min(pageCount - 1, Math.floor(fraction * pageCount + 0.001));
      place(false);
    }

    function place(animate) {
      flow.style.transition = animate ? '' : 'none';
      flow.style.transform = `translateX(${-page * stepWidth}px)`;
      const before = chapters.slice(0, chapter).reduce((sum, item) => sum + (item.words || 0), 0);
      const inChapter = pageCount > 1 ? page / pageCount : 0;
      const words = chapters[chapter].words || 0;
      const overall = (before + inChapter * words) / totalWords;
      const minutes = Math.max(1, Math.round(words * (1 - inChapter) / 250));
      foot.children[0].textContent = chapters[chapter].title;
      foot.children[1].textContent = page + 1 >= pageCount ? 'End of chapter' : `${minutes} min left in chapter`;
      foot.children[2].textContent = Math.round(overall * 100) + '%';
      line.firstChild.style.width = (overall * 100).toFixed(1) + '%';
      return overall;
    }

    function remember() {
      const overall = place(true);
      save({ frac: Math.min(0.999, overall), pos: { chapter, frac: pageCount > 1 ? page / pageCount : 0 } });
    }

    async function open(index, where) {
      const ticket = ++loading;
      stage.classList.add('turning');
      let data;
      try {
        data = await BB.api(`books/${book.id}/chapters/${index}`);
      } catch (error) {
        BB.toast(error.message);
        stage.classList.remove('turning');
        return;
      }
      if (ticket !== loading) return;
      chapter = index;
      // Cleaned on the server when the book was made (texts.py): only plain
      // text tags are left in it.
      flow.innerHTML = data.html;
      const first = flow.firstElementChild;
      if (!first || !/^H[1-3]$/.test(first.tagName)) flow.prepend(el('h1', {}, data.title));
      flow.querySelectorAll('img').forEach((picture) => {
        picture.src = BB.fileUrl(book, picture.getAttribute('src'));
        picture.addEventListener('load', () => layout());
      });
      layout(where === 'end' ? 0.9999 : (typeof where === 'number' ? where : 0));
      stage.classList.remove('turning');
      remember();
    }

    /* A finger held on a word says it. */
    function sayWordAt(x, y) {
      let node = null;
      let offset = 0;
      if (document.caretPositionFromPoint) {
        const caret = document.caretPositionFromPoint(x, y);
        if (caret) { node = caret.offsetNode; offset = caret.offset; }
      } else if (document.caretRangeFromPoint) {
        const caret = document.caretRangeFromPoint(x, y);
        if (caret) { node = caret.startContainer; offset = caret.startOffset; }
      }
      if (!node || node.nodeType !== Node.TEXT_NODE || !flow.contains(node)) return;
      const text = node.textContent;
      const letter = /[\p{L}\p{N}’'-]/u;
      let from = Math.min(offset, text.length - 1);
      if (from > 0 && !letter.test(text[from])) from -= 1;
      if (from < 0 || !letter.test(text[from])) return;
      let to = from;
      while (from > 0 && letter.test(text[from - 1])) from -= 1;
      while (to < text.length - 1 && letter.test(text[to + 1])) to += 1;
      const word = text.slice(from, to + 1).replace(/^[’'-]+|[’'-]+$/g, '');
      if (!word) return;
      const range = document.createRange();
      range.setStart(node, from);
      range.setEnd(node, to + 1);
      const box = range.getBoundingClientRect();
      if (!box.width) return;
      BB.showWord(box, word);
    }

    function step(by) {
      bars.hide();
      BB.haptic('soft');
      if (by > 0) {
        if (page + 1 < pageCount) { page += 1; remember(); }
        else if (chapter + 1 < chapters.length) open(chapter + 1, 0);
        else finish();
      } else if (page > 0) { page -= 1; remember(); }
      else if (chapter > 0) open(chapter - 1, 'end');
    }

    function contents() {
      bars.hold(true);
      BB.dialog((box, close) => {
        box.classList.add('toc');
        box.append(el('h2', {}, 'Chapters'),
          el('div', { class: 'toc-list' }, chapters.map((item, index) =>
            el('button', { class: 'toc-item' + (index === chapter ? ' here' : ''), onclick: () => close(index) },
              el('span', {}, item.title), el('span', { class: 'dim' }, Math.max(1, Math.round((item.words || 0) / 250)) + ' min')))));
        requestAnimationFrame(() => { const here = box.querySelector('.here'); if (here) here.scrollIntoView({ block: 'center' }); });
      }).then((picked) => { bars.hold(false); if (picked !== null && picked !== undefined) open(picked, 0); });
    }

    function looks() {
      bars.hold(true);
      BB.dialog((box) => {
        box.classList.add('looks');
        const refresh = () => {
          BB.store.set('novel.prefs', prefs);
          dress();
          layout();
          box.querySelectorAll('[data-theme-pick]').forEach((b) => b.classList.toggle('on', b.dataset.themePick === prefs.theme));
          box.querySelectorAll('[data-face-pick]').forEach((b) => b.classList.toggle('on', b.dataset.facePick === prefs.face));
        };
        const size = (by) => {
          const index = Math.min(SIZES.length - 1, Math.max(0, SIZES.indexOf(prefs.size) + by));
          prefs.size = SIZES[index < 0 ? 2 : index];
          refresh();
        };
        box.append(el('h2', {}, 'How the page looks'),
          el('div', { class: 'row' }, THEMES.map(([key, name]) =>
            el('button', { class: 'swatch swatch-' + key, 'data-theme-pick': key, onclick: () => { prefs.theme = key; refresh(); } }, name))),
          el('div', { class: 'row' },
            el('button', { class: 'btn ghost grow', 'aria-label': 'Smaller letters', onclick: () => size(-1) }, 'A −'),
            el('button', { class: 'btn ghost grow bigger', 'aria-label': 'Bigger letters', onclick: () => size(1) }, 'A +')),
          el('div', { class: 'row' },
            el('button', { class: 'btn ghost grow face-serif', 'data-face-pick': 'serif', onclick: () => { prefs.face = 'serif'; refresh(); } }, 'Book letters'),
            el('button', { class: 'btn ghost grow', 'data-face-pick': 'sans', onclick: () => { prefs.face = 'sans'; refresh(); } }, 'Plain letters')));
        refresh();
      }).then(() => bars.hold(false));
    }

    gestures(stage, { onNext: () => step(1), onPrev: () => step(-1), onMiddle: () => bars.toggle(), onHold: sayWordAt });
    keys({ ArrowRight: () => step(1), ' ': () => step(1), PageDown: () => step(1), ArrowLeft: () => step(-1), PageUp: () => step(-1), Escape: leave }, life.signal);
    let resizeTimer = null;
    window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => layout(), 120); }, { signal: life.signal });

    dress();
    open(chapter, startAt && startAt.frac != null ? startAt.frac : 0);
    bars.show();
    return { close() { life.abort(); bars.stop(); clearTimeout(resizeTimer); ++loading; } };
  }

  const READERS = { video: videoReader, pages: pagesReader, novel: novelReader };
}());
