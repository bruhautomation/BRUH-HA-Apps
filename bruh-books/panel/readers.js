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

  /* Full screen, where a browser has it (an iPad does, an iPhone does not).
     Safari kept its own names for these for years. The whole page is asked
     for, not #reader: only what is inside the full-screen element is drawn,
     and dialogs, toasts and a held word are in #layer, beside it. */
  const fullScreen = {
    can: () => Boolean(document.fullscreenEnabled || document.webkitFullscreenEnabled),
    on: () => Boolean(document.fullscreenElement || document.webkitFullscreenElement),
    enter() {
      try {
        const node = document.documentElement;
        const ask = node.requestFullscreen || node.webkitRequestFullscreen;
        const asked = ask && ask.call(node);
        if (asked && asked.catch) asked.catch(() => {});
      } catch (_) { /* the browser said no: the book is read in its window */ }
    },
    leave() {
      try {
        const ask = document.exitFullscreen || document.webkitExitFullscreen;
        const asked = this.on() && ask && ask.call(document);
        if (asked && asked.catch) asked.catch(() => {});
      } catch (_) { /* already out */ }
    },
  };

  /* Stop the book (its sound, its listeners) but leave its last picture up. */
  BB.stopReader = function () {
    if (current) { try { current.close(); } catch (_) { /* already gone */ } }
    current = null;
    fullScreen.leave();
  };

  BB.closeReader = function () {
    BB.stopReader();
    const root = document.getElementById('reader');
    root.replaceChildren();
    root.className = '';
  };

  BB.openReader = async function (summary, options) {
    const look = Boolean(options && options.look);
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
    // The shelf's own count of pages and its word for how far the house is.
    const state = BB.readState(summary, book.progress);
    const begin = (startAt) => {
      BB.voice.wake();
      BB.haptic();
      // A book takes the whole screen, browser bars and all, where the
      // browser allows it. This tap is what lets it ask.
      if (!fullScreen.on()) fullScreen.enter();
      root.replaceChildren();
      const context = {
        book, root, startAt,
        // A look is not a reading: nobody's place is moved by it.
        save: look ? () => {} : (data) => BB.saveProgress(book, data),
        finish: () => finish(book, root),
      };
      current = READERS[book.kind](context);
    };
    if (look && options.begin) {
      // Straight to a page inside the book, which is what there is to see.
      begin(book.kind === 'novel' ? { chapter: Math.min(1, book.chapters.length - 1), frac: 0 }
        : { page: Math.min(2, (book.kind === 'video' ? book.video.pages : book.pages).length - 1) });
      return;
    }
    // A look shows the opening screen as the house's child would see it; its
    // begin saves nothing, so the place shown is never moved.
    showStart(book, root, state, book.progress, begin);
  };

  function leave() { location.hash = '#/'; }

  /* Safari on an iPhone keeps its own bars up, and only the Home Screen icon
     is without them. Said on the opening screen, where there is room. */
  function homeScreenTip() {
    const iphone = /iPhone|iPod/.test(navigator.userAgent);
    if (!iphone || window.top !== window || fullScreen.can() || document.documentElement.classList.contains('standalone')) return null;
    return el('p', { class: 'dim small' }, 'For the whole screen, choose Share › Add to Home Screen and open Books from its icon.');
  }

  /* What fills the screen where a book of another shape does not reach: the
     book's own picture, spread out to the edges and dimmed. It is drawn a
     few dots wide and stretched, which blurs it: a CSS filter over a moving
     picture is what Safari draws badly. `draw(source, w, h)` once a page, or
     a few times a second for a video. */
  function surround() {
    const canvas = el('canvas', { class: 'surround', width: 24, height: 14, 'aria-hidden': 'true' });
    const pen = canvas.getContext('2d');
    return {
      node: canvas,
      draw(source, w, h) {
        if (!w || !h) return;
        // Cut to the screen's shape, so it is spread evenly both ways.
        const wide = canvas.clientWidth / Math.max(1, canvas.clientHeight) || 1;
        const cutW = Math.min(w, h * wide);
        const cutH = Math.min(h, w / wide);
        try {
          pen.imageSmoothingQuality = 'high';
          pen.drawImage(source, (w - cutW) / 2, (h - cutH) / 2, cutW, cutH, 0, 0, canvas.width, canvas.height);
        } catch (_) { /* not ready yet: the next draw will do */ }
      },
    };
  }

  /* The opening screen: the cover, and one big button. The tap on it is also
     what lets a tablet play sound, which it will not do unasked. */
  function showStart(book, root, state, progress, begin) {
    const verb = book.kind === 'video' ? 'Watch and read' : 'Read';
    const backdrop = el('div', { class: 'start-back' });
    if (book.cover) backdrop.style.backgroundImage = `url("${BB.fileUrl(book, book.cover)}?a=${book.added}-${book.cover_w}x${book.cover_h}")`;
    const where = state === 'started' && progress.pos ? whereWords(book, progress.pos) : '';
    let actions;
    if (state === 'started') {
      actions = [el('button', { class: 'btn big primary', autofocus: true, onclick: () => begin(progress.pos || null) }, icon('play'), 'Keep going'),
        el('button', { class: 'btn ghost', onclick: () => begin(null) }, icon('again'), 'Start again')];
    } else {
      actions = el('button', { class: 'btn big primary', autofocus: true, onclick: () => begin(null) }, icon(state === 'finished' ? 'again' : 'play'), state === 'finished' ? 'Read again' : verb);
    }
    root.append(el('div', { class: 'start' }, backdrop,
      el('button', { class: 'round close-corner', 'aria-label': 'Back to the shelf', onclick: leave }, icon('close')),
      el('div', { class: 'start-card' },
        el('div', { class: 'start-cover' }, BB.cover(book, Math.min(420, Math.round(window.innerHeight * 0.5)))),
        el('div', { class: 'start-words' },
          book.series ? el('span', { class: 'eyebrow' }, book.series + (book.number != null ? ' · Book ' + book.number : '')) : null,
          el('h1', {}, book.title),
          book.author ? el('p', { class: 'dim' }, 'by ' + book.author) : null,
          state === 'finished' ? el('p', { class: 'start-where' }, icon('star'), 'Finished') : null,
          where ? el('p', { class: 'start-where' }, 'Opens at ' + where) : null,
          homeScreenTip(),
          el('div', { class: 'start-actions' }, actions)))));
  }

  function whereWords(book, pos) {
    if (book.kind === 'novel' && pos.chapter != null) return (book.chapters[pos.chapter] || {}).title || '';
    const total = ((book.kind === 'video' ? (book.video || {}).pages : book.pages) || []).length;
    if (pos.page != null) return 'page ' + (Math.round(pos.page) + 1) + (total ? ' of ' + total : '');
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

  /* The way home. It steps away with the bars while a book is read, and a
     tap on the page brings both back. */
  function homeButton() {
    return el('button', { class: 'home', 'aria-label': 'Back to the shelf', title: 'Back to the shelf',
      onclick: (event) => { event.stopPropagation(); BB.haptic('soft'); leave(); } }, icon('home'));
  }

  function fullscreenButton() {
    if (!fullScreen.can()) return null;
    return el('button', { class: 'round', 'aria-label': 'Full screen', onclick: () => {
      if (fullScreen.on()) fullScreen.leave(); else fullScreen.enter();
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
     place of the three zones. Two fingers down are a pinch, never a tap or a
     swipe; and while `zoomed()` says the page is enlarged, a drag moves the
     page and a tap only brings the bars, so neither can turn it. */
  function gestures(target, { onNext, onPrev, onSwipe, onMiddle, onTap, onHold, zoomed }) {
    let down = null;
    let holdTimer = null;
    const fingers = new Set();
    let pinched = false;
    const drop = () => { clearTimeout(holdTimer); down = null; };
    target.addEventListener('pointerdown', (event) => {
      if (event.target.closest('button, input')) return;
      fingers.add(event.pointerId);
      if (fingers.size > 1) { pinched = true; drop(); return; }
      pinched = false;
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
      fingers.delete(event.pointerId);
      if (!down || pinched) { drop(); return; }
      const dx = event.clientX - down.x;
      const dy = event.clientY - down.y;
      const quick = Date.now() - down.t < 700;
      const held = down.held;
      drop();
      if (held) return;
      const enlarged = zoomed ? zoomed() : false;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.4) {
        if (enlarged) return;
        if (onSwipe) onSwipe(dx < 0 ? 1 : -1); else (dx < 0 ? onNext : onPrev)();
        return;
      }
      if (!quick || Math.abs(dx) > 12 || Math.abs(dy) > 12) return;
      if (enlarged) { if (onMiddle) onMiddle(); return; }
      if (onTap) { onTap(); return; }
      const box = target.getBoundingClientRect();
      const at = (event.clientX - box.left) / box.width;
      if (at > 0.68) onNext(); else if (at < 0.32) onPrev(); else onMiddle();
    });
    target.addEventListener('pointercancel', (event) => { fingers.delete(event.pointerId); drop(); });
    // A held finger must not bring up the browser's own menu or loupe.
    target.addEventListener('contextmenu', (event) => event.preventDefault());
  }

  /* Pinch to enlarge a page, drag to move it, double-tap to put it back.
     The browser's own zoom is not used: it enlarges the whole app, moves
     everything drawn over the page, and springs back on the next tap. This
     enlarges `sheet` alone and stays until it is put back.
     A page laid out taller than the screen (`tall()` is its height) starts
     at its top and is dragged, or moved on by `slide`, without being
     enlarged. */
  function zoomer(stage, sheet, signal, tall) {
    let scale = 1;
    let x = 0;
    let y = 0;
    let lastTap = 0;
    let travelled = 0;
    const touches = new Map();
    let grip = null;
    const centre = () => { const box = stage.getBoundingClientRect(); return { x: box.left + box.width / 2, y: box.top + box.height / 2, w: box.width, h: box.height }; };
    const apply = (smooth) => {
      const box = centre();
      scale = Math.min(5, Math.max(1, scale));
      const reachX = (scale - 1) * box.w / 2;
      const reachY = Math.max(0, scale * Math.max(box.h, tall()) - box.h) / 2;
      x = Math.min(reachX, Math.max(-reachX, x));
      y = Math.min(reachY, Math.max(-reachY, y));
      sheet.style.transition = smooth ? 'transform 0.25s ease' : 'none';
      sheet.style.transform = scale === 1 && !y ? '' : `translate3d(${x}px, ${y}px, 0) scale(${scale})`;
      stage.classList.toggle('zoomed', scale > 1.01);
    };
    const reset = (smooth) => { scale = 1; x = 0; y = Infinity; apply(smooth); };   // its top, if it is tall
    /* On by most of a screen; false when that end is already showing. */
    const slide = (by) => {
      if (scale > 1.01) return false;
      const was = y;
      y -= by * centre().h * 0.8;
      apply(true);
      return Math.abs(y - was) > 8;
    };
    const hold = () => {
      const points = [...touches.values()];
      if (points.length < 2) { grip = points.length ? { one: { ...points[0] }, x, y } : null; return; }
      const box = centre();
      const mid = { x: (points[0].x + points[1].x) / 2 - box.x, y: (points[0].y + points[1].y) / 2 - box.y };
      grip = { span: Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y) || 1, scale,
        // The spot of the page under the fingers: it stays under them.
        spot: { x: (mid.x - x) / scale, y: (mid.y - y) / scale } };
    };
    stage.addEventListener('pointerdown', (event) => {
      if (event.target.closest('button, input')) return;
      touches.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (touches.size === 1) travelled = 0;
      hold();
    }, { signal });
    stage.addEventListener('pointermove', (event) => {
      const was = touches.get(event.pointerId);
      if (!was || !grip) return;
      travelled += Math.hypot(event.clientX - was.x, event.clientY - was.y);
      touches.set(event.pointerId, { x: event.clientX, y: event.clientY });
      const points = [...touches.values()];
      if (points.length >= 2 && grip.span) {
        const box = centre();
        const mid = { x: (points[0].x + points[1].x) / 2 - box.x, y: (points[0].y + points[1].y) / 2 - box.y };
        scale = Math.min(5, Math.max(1, grip.scale * Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y) / grip.span));
        x = mid.x - grip.spot.x * scale;
        y = mid.y - grip.spot.y * scale;
        apply(false);
      } else if (points.length === 1 && grip.one && (scale > 1.01 || tall() > stage.clientHeight + 1)) {
        x = grip.x + (points[0].x - grip.one.x);
        y = grip.y + (points[0].y - grip.one.y);
        apply(false);
      }
    }, { signal });
    const lift = (event) => {
      if (!touches.delete(event.pointerId)) return;
      hold();
      if (touches.size) return;
      if (scale < 1.08) { if (scale !== 1) { scale = 1; apply(true); } return; }
      if (travelled < 12) {
        const now = Date.now();
        if (now - lastTap < 320) { reset(true); BB.haptic('soft'); lastTap = 0; } else lastTap = now;
      }
    };
    stage.addEventListener('pointerup', lift, { signal });
    stage.addEventListener('pointercancel', lift, { signal });
    // Safari's own pinch, which would enlarge the whole app instead.
    for (const name of ['gesturestart', 'gesturechange', 'gestureend']) {
      document.addEventListener(name, (event) => event.preventDefault(), { signal });
    }
    return { zoomed: () => scale > 1.01, reset, slide };
  }

  /* The score, as its own track. It plays on while the page waits, which
     music baked into the video cannot: that stops with the picture. Played
     through Web Audio so it loops without a gap and can be turned down under
     the reading voice, which an iPad will not do for an <audio> element. */
  function musicBed(url, stopsAt, under, waiting) {
    // How much of the music plays under the reading voice, and how much
    // while a page waits. A book may say (Details has a slider for each);
    // left to itself the music sits at half under the voice and a little
    // short of full while waiting. Full was too loud beside the voice.
    const UNDER = under || 0.5;
    const WAITING = waiting || 0.85;
    let level = UNDER;
    let silenced = false;
    let closed = false;
    let ctx = null;
    let gain = null;
    let source = null;
    let plain = null;
    const ramp = (to, seconds) => {
      if (gain) {
        const now = ctx.currentTime;
        gain.gain.cancelScheduledValues(now);
        gain.gain.setValueAtTime(gain.gain.value, now);
        gain.gain.linearRampToValueAtTime(to, now + seconds);
      } else if (plain) plain.volume = to;
    };
    const fallBack = () => {
      if (closed) return;
      plain = new Audio(url);
      plain.loop = true;
      plain.volume = level;
      plain.play().catch(() => {});
    };
    try {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      gain = ctx.createGain();
      gain.gain.value = 0;
      gain.connect(ctx.destination);
      if (ctx.state === 'suspended') ctx.resume();
      fetch(url).then((response) => response.arrayBuffer())
        .then((bytes) => new Promise((resolve, reject) => ctx.decodeAudioData(bytes, resolve, reject)))
        .then((buffer) => {
          if (closed) return;
          source = ctx.createBufferSource();
          source.buffer = buffer;
          source.loop = true;
          source.connect(gain);
          source.start();
          ramp(silenced ? 0 : level, 1.2);
        })
        .catch(() => { gain = null; fallBack(); });
    } catch (_) { gain = null; fallBack(); }
    return {
      /* Up when the page waits, down under the voice. */
      lift(on) { level = on ? WAITING : UNDER; if (!silenced) ramp(level, 0.9); },
      /* The book's own ending is in the video: the bed bows out for it. */
      follow(time) {
        if (stopsAt === null || stopsAt === undefined) return;
        const should = time >= stopsAt;
        if (should !== silenced) { silenced = should; ramp(should ? 0 : level, should ? 2 : 0.6); }
      },
      pause() { if (gain && ctx.state === 'running') ctx.suspend(); if (plain) plain.pause(); },
      resume() { if (gain && ctx.state === 'suspended') ctx.resume(); if (plain) plain.play().catch(() => {}); },
      close() {
        closed = true;
        try { if (source) source.stop(); } catch (_) { /* never started */ }
        try { if (ctx) ctx.close(); } catch (_) { /* already closed */ }
        if (plain) plain.pause();
      },
    };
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
    const music = book.video.music ? musicBed(BB.fileUrl(book, book.video.music), book.video.music_stops_at, book.video.music_under, book.video.music_waiting) : null;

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
    // Where the painting is inside the frame the video draws round it, as
    // keys [seconds, x, y, w, h] (pictureframe.py). None: shown whole.
    const picture = book.video.picture && book.video.picture.length ? book.video.picture : null;
    let fill = BB.store.get('video.fill', true);
    const fillButton = picture ? el('button', { class: 'round', onclick: (event) => {
      event.stopPropagation();
      fill = !fill;
      BB.store.set('video.fill', fill);
      placed = '';
      paintFill();
    } }) : null;
    function paintFill() {
      if (!fillButton) return;
      const says = fill ? 'Show the whole video' : 'Fill the screen';
      fillButton.replaceChildren(icon(fill ? 'whole' : 'fill'));
      fillButton.setAttribute('aria-label', says);
      fillButton.title = says;
    }
    paintFill();
    const around = surround();
    let placed = '';
    let covered = false;
    let spread = 0;
    let shown = null;                 // the time of the frame on the screen
    const stage = el('div', { class: 'vstage' }, around.node, video, turnButton);
    const top = el('div', { class: 'rbar top' },
      el('span', { class: 'home-gap' }),
      el('span', { class: 'rtitle' }, book.title), counter, fillButton, fullscreenButton());
    const bottom = el('div', { class: 'rbar bottom vbar' },
      el('button', { class: 'round', 'aria-label': 'Page before', onclick: (event) => { event.stopPropagation(); back(); } }, icon('back')),
      el('button', { class: 'round', 'aria-label': 'Read this page again', onclick: (event) => { event.stopPropagation(); go(page); } }, icon('again')),
      playButton, pips, autoButton);
    root.append(stage, top, bottom, homeButton());
    const bars = chrome(root);

    function paint() {
      counter.textContent = `Page ${page + 1} of ${pages.length}`;
      [...pips.children].forEach((pip, index) => {
        pip.classList.toggle('done', index < page);
        pip.classList.toggle('here', index === page);
      });
      playButton.replaceChildren(icon(video.paused && !waiting ? 'play' : 'pause'));
      playButton.setAttribute('aria-label', video.paused && !waiting ? 'Play' : 'Pause');
      turnButton.hidden = !waiting;
      root.classList.toggle('waiting', waiting);
    }

    function remember() { save({ frac: page / pages.length, pos: { page } }); }

    function play() {
      video.volume = 1;
      if (music) music.resume();
      const started = video.play();
      if (started && started.catch) started.catch(() => { bars.hold(true); paint(); });
    }

    function go(index) {
      page = Math.min(last, Math.max(0, index));
      waiting = false;
      ended = false;
      if (music) music.lift(false);
      // A page starts where the turn into it starts, so the turn is seen.
      video.currentTime = pages[page].start;
      bars.hold(false);
      play();
      remember();
      paint();
    }

    /* The page after this one, for a swipe or an arrow in the middle of a
       page. After the last page there is none: go() would start it again. */
    function on() {
      if (waiting) turn(); else if (page < last) go(page + 1);
    }

    function back() {
      const into = video.currentTime - pages[page].start;
      go(into > 4 || page === 0 ? page : page - 1);
    }

    function turn() {
      if (!waiting) return;
      BB.haptic();
      waiting = false;
      // Out of this page's held loop, if it has one, and into the turn.
      if (pages[page].hold) video.currentTime = pages[page].end;
      page = Math.min(last, page + 1);
      if (music) music.lift(false);
      bars.hold(false);
      play();
      remember();
      paint();
    }

    function togglePlay() {
      if (waiting) { turn(); return; }
      if (video.paused) { bars.hold(false); play(); } else { video.pause(); if (music) music.pause(); bars.hold(true); }
      paint();
    }

    /* How much of the screen's shape is the painting's at a moment: 0 shows
       the whole video, 1 the painting. It eases in as the book opens and out
       as it closes, where there is no painting to show. */
    function painting(time) {
      const first = picture[0];
      const end = picture[picture.length - 1];
      const ease = (part) => { const p = Math.min(1, Math.max(0, part)); return p * p * (3 - 2 * p); };
      // A book that is open from the first frame to the last has no covers.
      const opened = first[0] < 1 ? 1 : ease((time - first[0]) / 1.2);
      const closed = end[0] > video.duration - 1 ? 1 : ease((end[0] - time) / 1.2);
      let index = picture.findIndex((key) => key[0] > time);
      if (index < 0) index = picture.length;
      const a = picture[Math.max(0, index - 1)];
      const b = picture[Math.min(picture.length - 1, index)];
      const part = b[0] > a[0] ? Math.min(1, Math.max(0, (time - a[0]) / (b[0] - a[0]))) : 0;
      return { much: Math.min(opened, closed), box: [1, 2, 3, 4].map((n) => a[n] + (b[n] - a[n]) * part) };
    }

    /* Put the video so the painting is as large as the screen allows. The
       video's own frame then runs out past the edges, where the bars were. */
    function place(now) {
      const w = stage.clientWidth;
      const h = stage.clientHeight;
      const vw = video.videoWidth;
      const vh = video.videoHeight;
      if (!w || !h || !vw || !vh) return;
      let scale = Math.min(w / vw, h / vh);
      let midX = 0.5;
      let midY = 0.5;
      if (picture && fill) {
        const { much, box } = painting(shown === null ? video.currentTime : shown);
        const full = Math.min(w / (box[2] * vw), h / (box[3] * vh));
        scale *= Math.pow(full / scale, much);
        midX += (box[0] + box[2] / 2 - 0.5) * much;
        midY += (box[1] + box[3] / 2 - 0.5) * much;
      }
      const left = w / 2 - midX * vw * scale;
      const top = h / 2 - midY * vh * scale;
      const next = `translate(${left.toFixed(2)}px, ${top.toFixed(2)}px) scale(${(scale * vw / w).toFixed(5)})`;
      if (next !== placed) {
        placed = next;
        video.style.height = (w * vh / vw).toFixed(2) + 'px';
        video.style.transform = next;
        covered = left <= 1 && top <= 1 && left + vw * scale >= w - 1 && top + vh * scale >= h - 1;
        around.node.hidden = covered;
      }
      if (!covered && now - spread > 250) { spread = now; around.draw(video, vw, vh); }
    }

    /* The time of the frame that is on the screen, where the browser tells:
       `currentTime` runs a frame or so ahead, and the page would shiver as
       the camera moves. */
    function follow(_, frameInfo) {
      shown = frameInfo.mediaTime;
      video.requestVideoFrameCallback(follow);
    }
    if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(follow);

    /* Watched every frame while it plays: `timeupdate` comes four times a
       second, which is late enough to show the start of the next page. */
    function watch(clock) {
      frame = requestAnimationFrame(watch);
      place(clock);
      if (ended) return;
      const now = video.currentTime;
      if (music) music.follow(now);
      if (waiting) {
        // A page made with a `hold` keeps moving while it waits: its last
        // seconds are a loop (the snow falls, the dog breathes).
        const hold = pages[page].hold;
        if (hold && !video.paused && now >= hold[1] - 0.05) video.currentTime = hold[0];
        return;
      }
      if (video.paused) return;
      if (page < last) {
        const hold = pages[page].hold;
        const end = pages[page].end;
        const stop = hold ? hold[0] : end;
        // Reached by playing, not by a jump: a jump far past the stop is
        // followed below instead of being taken for the end of this page.
        if (now >= stop - 0.04 && now < stop + 0.6) {
          if (auto) {
            if (hold) video.currentTime = end;
            page += 1;
            remember();
            paint();
            return;
          }
          if (!hold) video.pause();           // no loop: the picture holds still
          video.volume = 1;
          waiting = true;
          if (music) music.lift(true);
          BB.haptic('soft');
          bars.hold(true);
          paint();
          return;
        }
        // With the music baked into the video it is eased down for the last
        // third of a second, so the stop is not a cut. (An iPad ignores this:
        // its volume is the buttons'.) A book with its own music track needs
        // none of it: the music never stops.
        if (!auto && !music && !hold && end - now < 0.35) video.volume = Math.max(0, (end - now) / 0.35);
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
      onNext: on,
      onPrev: back,
      onTap: () => {
        if (waiting) { turn(); return; }
        if (video.paused) { togglePlay(); return; }
        if (root.classList.contains('quiet')) bars.show(); else togglePlay();
      },
    });
    root.addEventListener('pointermove', (event) => { if (event.pointerType === 'mouse' && !waiting && !video.paused) bars.show(); }, { signal: life.signal });
    keys({
      ' ': togglePlay, Enter: togglePlay, ArrowRight: on,
      ArrowLeft: back, Escape: leave,
    }, life.signal);

    video.currentTime = pages[page].start;
    play();
    paint();
    bars.show();
    frame = requestAnimationFrame(watch);
    return { close() { cancelAnimationFrame(frame); life.abort(); bars.stop(); if (music) music.close(); video.pause(); video.removeAttribute('src'); video.load(); } };
  }

  /* ---------------------------------------------------------------- pages */

  /* The sound of a page turning: a recording of one (page-turn.wav, with the
     silence before the turn cut off so it lands with the finger), or a
     house's own recording from its library folder. Fetched once, on the first
     turn. Until it has arrived, and where it cannot be decoded, a soft
     rustle is made here in its place. */
  let audioContext = null;
  let ownTurn;                                   // undefined: not asked yet; null: none
  /* Fetched when a picture book is opened, so the very first turn has it. */
  function readyPaperSound() {
    try {
      audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)();
      const ctx = audioContext;
      if (ctx.state === 'suspended') ctx.resume();
      if (ownTurn !== undefined) return ctx;
      ownTurn = null;
      fetch('./sounds/page-turn').then((response) => (response.status === 200 ? response.arrayBuffer() : Promise.reject(new Error('none'))))
        .then((bytes) => new Promise((resolve, reject) => ctx.decodeAudioData(bytes, resolve, reject)))
        .then((buffer) => { ownTurn = buffer; })
        .catch(() => { ownTurn = null; });
      return ctx;
    } catch (_) { return null; }
  }

  function paperSound() {
    try {
      const ctx = readyPaperSound();
      if (!ctx) return;
      const out = ctx.createGain();
      out.connect(ctx.destination);
      const source = ctx.createBufferSource();
      if (ownTurn) {
        out.gain.value = 0.8;
        source.buffer = ownTurn;
        source.connect(out);
        source.start();
        return;
      }
      const rate = ctx.sampleRate;
      const length = Math.floor(rate * 0.5);
      const buffer = ctx.createBuffer(1, length, rate);
      const data = buffer.getChannelData(0);
      // Paper is many small crackles, not a steady hiss: the loudness wanders.
      let wander = 0.6;
      let low = 0;
      for (let i = 0; i < length; i++) {
        const t = i / length;
        if (i % 180 === 0) wander = 0.35 + Math.random() * 0.65;
        const swell = t < 0.3 ? (t / 0.3) ** 2 : Math.max(0, 1 - (t - 0.3) / 0.5) ** 2;
        low += ((Math.random() * 2 - 1) - low) * 0.35;          // a first, gentle low-pass
        data[i] = low * swell * wander;
      }
      // The page landing: one soft, low pat near the end.
      const pat = Math.floor(rate * 0.36);
      let thud = 0;
      for (let i = 0; i < Math.floor(rate * 0.07) && pat + i < length; i++) {
        thud += ((Math.random() * 2 - 1) - thud) * 0.04;
        data[pat + i] += thud * 2.2 * (1 - i / (rate * 0.07)) ** 2;
      }
      source.buffer = buffer;
      const soften = ctx.createBiquadFilter();
      soften.type = 'lowpass';
      soften.frequency.value = 2600;
      soften.Q.value = 0.3;
      const thin = ctx.createBiquadFilter();
      thin.type = 'highpass';
      thin.frequency.value = 180;
      out.gain.value = 0.22;
      source.connect(soften).connect(thin).connect(out);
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
    const sheet = el('div', { class: 'pzoom' }, bookEl);
    const stage = el('div', { class: 'pstage' }, sheet);
    let bookHeight = 0;
    const zoom = zoomer(stage, sheet, life.signal, () => bookHeight);
    const around = surround();
    // Fill the width and move down the page, or show all of it at once.
    // Until someone chooses, a phone held sideways fills: a whole page there
    // is too small to read.
    let wantFill = BB.store.get('pages.fill', null);
    let filled = false;
    const fillButton = el('button', { class: 'round', onclick: () => {
      wantFill = !filled;
      BB.store.set('pages.fill', wantFill);
      refit();
    } });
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
      refit();
    } }) : null;
    const top = el('div', { class: 'rbar top' },
      el('span', { class: 'home-gap' }),
      el('span', { class: 'rtitle' }, book.title), counter, layoutButton, fillButton, soundButton, fullscreenButton());
    const bottom = el('div', { class: 'rbar bottom' },
      el('button', { class: 'round', 'aria-label': 'Page before', onclick: () => step(-1) }, icon('back')),
      slider,
      el('button', { class: 'round', 'aria-label': 'Next page', onclick: () => step(1) }, icon('next')));
    root.append(around.node, stage, top, bottom, homeButton());
    const bars = chrome(root, { linger: 3200 });

    function paintButtons() {
      soundButton.replaceChildren(icon(sound ? 'sound' : 'mute'));
      if (layoutButton) layoutButton.replaceChildren(icon(spread ? 'one' : 'two'));
      const says = filled ? 'Show the whole page' : 'Fill the screen';
      fillButton.replaceChildren(icon(filled ? 'whole' : 'fill'));
      fillButton.setAttribute('aria-label', says);
      fillButton.title = says;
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
      const whole = Math.min(box.width, box.height * across);
      // Worth offering only where the whole book leaves the sides empty.
      const room = whole < box.width * 0.92;
      filled = room && (wantFill === null ? box.height < 500 : wantFill);
      const width = Math.floor(filled ? box.width : whole);
      bookHeight = Math.floor(width / across);
      bookEl.style.width = width + 'px';
      bookEl.style.height = bookHeight + 'px';
      fillButton.hidden = !room;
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

    /* Painted, not merely fetched: Safari shows a blank page for a frame when
       a picture it has in its cache is first put on the screen. */
    function painted(holder) {
      const picture = holder.firstChild;
      if (holder.classList.contains('none') || !picture.getAttribute('src') || !picture.decode) return Promise.resolve();
      return Promise.race([picture.decode().catch(() => {}), new Promise((resolve) => setTimeout(resolve, 1500))]);
    }
    const nextFrame = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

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
      spreadOut();
      for (const near of [views[at + 1], views[at - 1]]) {
        for (const index of near || []) if (index !== null) new Image().src = src(index);
      }
    }

    /* The page on the screen, spread out behind the book. */
    function spreadOut() {
      const pictures = [left, right].filter((holder) => !holder.classList.contains('none')).map((holder) => holder.firstChild);
      const source = pictures[pictures.length - 1];
      if (!source) return;
      const draw = () => around.draw(source, source.naturalWidth, source.naturalHeight);
      if (source.decode) source.decode().then(draw, () => {}); else source.addEventListener('load', draw, { once: true });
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
      zoom.reset(true);
      await Promise.all(to.filter((index) => index !== null).map((index) => loaded(src(index))));
      const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (calm || Math.abs(target - at) > 1) {
        bookEl.classList.add('swap');
        await new Promise((resolve) => setTimeout(resolve, 140));
        at = target;
        show();
        await Promise.all([painted(left), painted(right)]);
        bookEl.classList.remove('swap');
      } else {
        if (sound) paperSound();
        BB.haptic();
        const face = (index, side) => el('div', { class: 'face ' + side },
          index === null || index === undefined ? null : el('img', { src: src(index), alt: '', draggable: 'false' }));
        let leaf;
        if (spread) {
          // The leaf is the page being turned: its front is the page leaving,
          // its back the page arriving. What it uncovers is put underneath
          // while the leaf still lies over it.
          leaf = el('div', { class: 'leaf ' + (forward ? 'fwd' : 'back') },
            face(forward ? from[1] : from[0], 'front'), face(forward ? to[0] : to[1], 'behind'));
        } else {
          leaf = el('div', { class: 'leaf solo ' + (forward ? 'fwd' : 'back') }, face(forward ? from[0] : to[0], 'front'));
        }
        bookEl.append(leaf);
        await Promise.all([...leaf.querySelectorAll('img')].map((picture) => (picture.decode ? picture.decode().catch(() => {}) : null)));
        if (spread) { if (forward) put(right, to[1]); else put(left, to[0]); } else if (forward) put(right, to[0]);
        // Nothing moves until both the leaf and what is under it are on the
        // screen: starting earlier is the flash of white Safari showed.
        await Promise.all([painted(left), painted(right)]);
        await nextFrame();
        at = target;
        settle();
        leaf.classList.add('go');
        await new Promise((resolve) => setTimeout(resolve, spread ? 760 : 560));
        show();
        // The leaf stays until the page under it has been painted too.
        await Promise.all([painted(left), painted(right)]);
        await nextFrame();
        leaf.remove();
      }
      busy = false;
      remember();
      speak();
    }

    /* Down a page that is taller than the screen first, then on to the next. */
    const step = (by) => { bars.hide(); if (busy || !zoom.slide(by)) turnTo(at + by); };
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
        // As fractions of the page's own box, so it holds at any zoom.
        const pad = 0.004;
        BB.showWord(holder, {
          left: (originX - picture.left + best[0] * drawnW) / picture.width - pad,
          top: (originY - picture.top + best[1] * drawnH) / picture.height - pad / 2,
          width: (best[2] - best[0]) * drawnW / picture.width + pad * 2,
          height: (best[3] - best[1]) * drawnH / picture.height + pad }, spoken);
        return;
      }
    }

    const turnBy = (by) => { bars.hide(); turnTo(at + by); };
    // A swipe always turns the page; a tap at the side goes down it first.
    gestures(stage, { onNext: () => step(1), onPrev: () => step(-1), onSwipe: turnBy, onMiddle: () => bars.toggle(), onHold: sayWordAt, zoomed: zoom.zoomed });
    keys({ ArrowRight: () => step(1), ' ': () => step(1), PageDown: () => step(1), ArrowLeft: () => step(-1), PageUp: () => step(-1), Escape: leave }, life.signal);
    function refit() { arrange(firstPageShown()); zoom.reset(false); }
    window.addEventListener('resize', refit, { signal: life.signal });
    // A tablet's browser bars sliding away change the room without a `resize`.
    if (window.visualViewport) window.visualViewport.addEventListener('resize', refit, { signal: life.signal });

    readyPaperSound();
    arrange(startAt && startAt.page != null ? Math.round(startAt.page) : 0);
    zoom.reset(false);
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
      el('span', { class: 'home-gap' }),
      el('span', { class: 'rtitle' }, book.title),
      el('button', { class: 'round', 'aria-label': 'Chapters', onclick: contents }, icon('list')),
      el('button', { class: 'round letters', 'aria-label': 'How the page looks', onclick: looks }, 'Aa'),
      fullscreenButton());
    root.append(stage, top, homeButton());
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
      // The chapter's name, unless the book prints it itself: a heading with
      // no words before it, however many boxes it sits in (Calibre's do), or
      // one that says the name under a line like "Chapter 1".
      const heading = flow.querySelector('h1, h2, h3');
      const before = document.createRange();
      before.setStart(flow, 0);
      if (heading) before.setEndBefore(heading);
      if (!heading || (before.toString().trim() && heading.textContent.trim() !== data.title)) flow.prepend(el('h1', {}, data.title));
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
      // The first box of the word (a word broken over two lines has two).
      const box = range.getClientRects()[0] || range.getBoundingClientRect();
      const within = flow.getBoundingClientRect();
      if (!box.width || !within.width) return;
      // Drawn inside the text itself, as fractions of its box.
      BB.showWord(flow, { left: (box.left - within.left - 3) / within.width, top: (box.top - within.top - 1) / within.height,
        width: (box.width + 6) / within.width, height: (box.height + 2) / within.height }, word);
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
