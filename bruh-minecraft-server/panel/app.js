/* BRUH Minecraft Server — ingress panel frontend */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  // Escape anything server-provided before it goes into innerHTML. Player
  // names, MOTD/property values, plugin filenames, etc. are user-controlled
  // and must not be able to inject markup or break out of an attribute.
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
  // "Alex", "Alex and Sam", "Alex, Sam and Kaz", "Alex, Sam and 4 others".
  const listNames = (names, most = 3) => {
    if (names.length <= 1) return names.join('');
    if (names.length > most + 1) return `${names.slice(0, most).join(', ')} and ${names.length - most} others`;
    return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
  };

  // Every date and time on the page, from epoch seconds: "3 Oct" (with its
  // year when it is not this one), "Sat 3 Oct" and "4:07 PM" or "16:07". The
  // browser decides only between the 12- and the 24-hour clock; its language
  // never decides the order or the words, which are English like the rest.
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const HOUR12 = new Intl.DateTimeFormat([], { hour: 'numeric' }).resolvedOptions().hour12;
  const weekday = (t) => WEEKDAYS[new Date(t * 1000).getDay()] || '';
  const shortDate = (t) => {
    const d = new Date(t * 1000);
    if (Number.isNaN(d.getTime())) return '';
    const said = `${d.getDate()} ${MONTHS[d.getMonth()]}`;
    return d.getFullYear() === new Date().getFullYear() ? said : `${said} ${d.getFullYear()}`;
  };
  const weekdayDate = (t) => `${weekday(t).slice(0, 3)} ${shortDate(t)}`;
  const clockText = (t, seconds = false) => {
    const d = new Date(t * 1000);
    const two = (n) => String(n).padStart(2, '0');
    const past = `:${two(d.getMinutes())}${seconds ? `:${two(d.getSeconds())}` : ''}`;
    if (!HOUR12) return two(d.getHours()) + past;
    return `${d.getHours() % 12 || 12}${past} ${d.getHours() < 12 ? 'AM' : 'PM'}`;
  };
  const fmtWhen = (t) => (t ? `${weekdayDate(t)}, ${clockText(t)}` : '');

  // Relative API paths work with HA ingress proxy automatically.
  const api = async (path, opts = {}) => {
    const headers = { 'Accept': 'application/json' };
    if (opts.body && !(opts.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
    }
    const resp = await fetch(path, { credentials: 'same-origin', headers, ...opts });
    if (resp.status === 204) return null;
    const text = await resp.text();
    try { return JSON.parse(text); } catch { return { _raw: text }; }
  };

  // What an upload answered, as `{ ok, … }` or `{ error }`. Home Assistant or
  // a proxy on the way can answer with a plain page of its own, and a
  // connection cut in the middle gives no answer at all (`resp` is null).
  const uploadAnswer = async (resp) => {
    if (!resp) return { error: 'the connection was cut before the file was up.' };
    const text = await resp.text().catch(() => '');
    try {
      const out = JSON.parse(text);
      return out.ok ? out : { error: out.error || `the answer was ${resp.status}.` };
    } catch {
      return { error: resp.status === 413
        ? 'the file is larger than Home Assistant, or a proxy in front of it, lets through.'
        : `the answer was ${resp.status}: ${text.slice(0, 200) || resp.statusText}` };
    }
  };

  // ------------------------------------------------------------------
  // What's new (#594): the header's "Add-on 1.2.3 · changelog" opens the
  // release notes in the panel (/api/changelog, newest first). After an
  // update the header says "Updated since you last looked" until the notes
  // are opened; which version was last read is this browser's memory
  // (localStorage), and a browser that keeps none simply never says it.
  // ------------------------------------------------------------------
  const CHANGELOG_SEEN = 'bruh-minecraft.changelog.seen';
  const versionLink = $('#version-link');
  const panelVersion = (((versionLink && versionLink.textContent) || '').match(/\d[\w.+-]*/) || [''])[0];
  const versionNewer = (a, b) => {
    const pa = String(a || '').split('.').map((n) => parseInt(n, 10) || 0);
    const pb = String(b || '').split('.').map((n) => parseInt(n, 10) || 0);
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
      const d = (pa[i] || 0) - (pb[i] || 0);
      if (d) return d > 0;
    }
    return false;
  };
  const seenGet = () => { try { return localStorage.getItem(CHANGELOG_SEEN) || ''; } catch { return ''; } };
  const seenSet = (v) => { try { localStorage.setItem(CHANGELOG_SEEN, v); } catch { /* private window */ } };
  function markUpdated() {
    const seen = seenGet();
    if (!seen && /^\d/.test(panelVersion)) {
      // The first look in this browser: nothing to compare with yet.
      seenSet(panelVersion);
      return;
    }
    const fresh = /^\d/.test(panelVersion) && versionNewer(panelVersion, seen);
    $('#version-new').hidden = !fresh;
  }
  // The notes are Markdown; this renders only what CHANGELOG.md uses, and
  // escapes everything before it adds a tag.
  function notesHtml(md) {
    const inline = (t) => esc(t)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    const out = [];
    let list = false;
    const close = () => { if (list) { out.push('</ul>'); list = false; } };
    for (const raw of String(md || '').split('\n')) {
      const line = raw.trimEnd();
      if (/^###\s+/.test(line)) { close(); out.push(`<h4>${inline(line.replace(/^###\s+/, ''))}</h4>`); continue; }
      if (/^\s*[-*]\s+/.test(line)) {
        if (!list) { out.push('<ul>'); list = true; }
        out.push(`<li>${inline(line.replace(/^\s*[-*]\s+/, ''))}</li>`);
        continue;
      }
      if (/^\s{2,}\S/.test(line) && list) {
        out[out.length - 1] = out[out.length - 1].replace(/<\/li>$/, ` ${inline(line.trim())}</li>`);
        continue;
      }
      close();
      if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
    close();
    return out.join('');
  }
  async function openChangelog() {
    const dlg = $('#changelog-dialog');
    const body = $('#changelog-body');
    const seen = seenGet();
    body.textContent = 'Loading…';
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
    let data;
    try { data = await api('api/changelog'); } catch { data = null; }
    const releases = (data && data.releases) || [];
    if (!releases.length) {
      body.innerHTML = `<p>${esc((data && data.error) || 'The release notes could not be read.')} They are also <a href="${esc(versionLink.href)}" target="_blank" rel="noopener noreferrer">published online</a>.</p>`;
      return;
    }
    body.innerHTML = releases.map((r) => `<section><h3>v${esc(r.version)}${r.date ? ` <span class="muted">${esc(r.date)}</span>` : ''}${seen && versionNewer(r.version, seen) ? ' <span class="changelog-new">New</span>' : ''}</h3>${notesHtml(r.body)}</section>`).join('');
    seenSet(releases[0].version);
    $('#version-new').hidden = true;
  }
  versionLink?.addEventListener('click', (ev) => {
    // A modified press keeps the link's own meaning (a new tab).
    if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || ev.button) return;
    ev.preventDefault();
    openChangelog();
  });
  $('#changelog-close')?.addEventListener('click', () => {
    const dlg = $('#changelog-dialog');
    if (dlg.close) dlg.close(); else dlg.removeAttribute('open');
  });
  markUpdated();

  // The confirmation for a press that loses something (Remove on Add-ons,
  // Restore on Backups): a dialog in the page, so it names the thing in its
  // title, says in full what is lost, and its red button repeats the press.
  // Resolves true only for that button; Cancel, Escape and the backdrop are
  // all no.
  function askConfirm({ title, body, ok }) {
    const dlg = $('#confirm-dialog');
    if (!dlg || !dlg.showModal) return Promise.resolve(window.confirm([title, ...body].join('\n\n')));
    $('#confirm-title').textContent = title;
    $('#confirm-body').innerHTML = body.map((p) => `<p>${esc(p)}</p>`).join('');
    $('#confirm-ok').textContent = ok;
    dlg.returnValue = '';
    return new Promise((resolve) => {
      dlg.addEventListener('close', () => resolve(dlg.returnValue === 'ok'), { once: true });
      dlg.showModal();
    });
  }
  $('#confirm-dialog')?.addEventListener('click', (ev) => { if (ev.target === ev.currentTarget) ev.currentTarget.close(); });
  // A row's More menu (Players, Worlds) closes on a press anywhere else, or Escape.
  const closeRowMenus = (except) => document.querySelectorAll('details.row-menu[open]').forEach((d) => { if (d !== except) d.removeAttribute('open'); });
  document.addEventListener('click', (ev) => closeRowMenus(ev.target.closest && ev.target.closest('details.row-menu')));
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') closeRowMenus(null); });

  // ------------------------------------------------------------------
  // The header on a phone (#1457): the server actions fold behind one
  // "Server" button, and the status footer is the end of the page rather
  // than a strip pinned under it. From 640px both are as they were.
  // ------------------------------------------------------------------
  const phone = window.matchMedia('(max-width: 639.98px)');
  const serverMenu = $('#btn-server-menu');
  const serverActions = $('#server-actions');
  const setServerMenu = (open) => {
    serverActions.classList.toggle('open', open);
    serverMenu.setAttribute('aria-expanded', open ? 'true' : 'false');
  };
  serverMenu.addEventListener('click', (ev) => {
    ev.stopPropagation();
    setServerMenu(!serverActions.classList.contains('open'));
  });
  // A press on an action, or anywhere else, closes the menu.
  document.addEventListener('click', (ev) => {
    if (serverActions.classList.contains('open') && !serverMenu.contains(ev.target)) setServerMenu(false);
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape' || !serverActions.classList.contains('open')) return;
    setServerMenu(false);
    serverMenu.focus();
  });
  const pageFooter = document.querySelector('body > footer');
  const placeFooter = () => {
    if (!pageFooter) return;
    if (phone.matches) $('main').appendChild(pageFooter);
    else document.body.insertBefore(pageFooter, document.querySelector('body > script'));
    if (!phone.matches) setServerMenu(false);
  };
  placeFooter();
  phone.addEventListener?.('change', placeFooter);

  // ------------------------------------------------------------------
  // Tabs
  // ------------------------------------------------------------------
  // Every tab is in sight at every width: on a phone the strip wraps into
  // two rows (style.css, 1633), so nothing scrolls sideways to find one.
  $$('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      $$('.tab').forEach((t) => t.classList.remove('active'));
      $$('.tab-panel').forEach((p) => p.classList.remove('active'));
      tab.classList.add('active');
      $(`#tab-${tab.dataset.tab}`).classList.add('active');
      if (tab.dataset.tab === 'players')    refreshPlayersTab();
      if (tab.dataset.tab === 'properties') loadProperties();
      if (tab.dataset.tab === 'addons')     loadAddons();
      if (tab.dataset.tab === 'backups')    loadBackups();
      if (tab.dataset.tab === 'worlds')     { loadWorlds(); loadCuratedWorlds(); }
      // Reset main's scroll position when switching tabs so the user
      // lands at the top of the new content. main is the page's single
      // scroll container (see style.css for why); a plain
      // window.scrollTo(0) wouldn't do anything because <body> doesn't
      // scroll under this layout.
      const m = document.querySelector('main');
      if (m) m.scrollTop = 0;
    });
  });


  // ------------------------------------------------------------------
  // Dashboard refresh loop
  // ------------------------------------------------------------------
  const fmtDuration = (s) => {
    if (!s && s !== 0) return '—';
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    const parts = [];
    if (d) parts.push(`${d}d`);
    if (h || d) parts.push(`${h}h`);
    if (m || h || d) parts.push(`${m}m`);
    parts.push(`${sec}s`);
    return parts.join(' ');
  };

  const fmtSize = (n) => {
    const units = ['B', 'KB', 'MB', 'GB'];
    let i = 0;
    let v = n;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v.toFixed(i ? 1 : 0)} ${units[i]}`;
  };

  // The mark of a section that opens (`summary.fold`), before its title. The
  // sections in index.html get theirs here; one drawn later brings its own.
  const chevron = '<svg class="chev" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
  $$('summary.fold').forEach((s) => s.insertAdjacentHTML('afterbegin', chevron));

  // How many are online, for the chat box's answer (refreshStatus keeps it).
  let sayOnline = 0;

  async function refreshStatus() {
    try {
      const data = await api('api/status');
      const { running, state, stats, server_meta } = data;

      const statusDot = $('#m-status');
      const statusText = $('#m-status-text');
      statusDot.className = `dot ${running ? 'running' : 'stopped'}`;
      statusText.textContent = running
        ? (stats.reachable ? 'Online' : 'Starting…')
        : 'Stopped';

      // The version once, with the software's name in front when the version
      // does not already carry it ("Paper 1.21.4", never "paper Paper 1.21.4").
      const rawVersion = stats.version || server_meta.version || '';
      const software = typeName(state.server_type || 'paper');
      const versionText = !rawVersion ? software
        : rawVersion.toLowerCase().startsWith(software.toLowerCase()) ? rawVersion : `${software} ${rawVersion}`;
      $('#m-version').textContent = rawVersion ? versionText : '—';
      $('#m-uptime').textContent = stats.uptime_seconds
        ? fmtDuration(stats.uptime_seconds) : '—';
      // First what the server holds on this machine (`memory_held_mb`): Java
      // takes its whole allowance at start, whatever the game uses inside it.
      // Then what the game uses of that allowance, when BRUH Sight reports it
      // (`memory`); without it only the allowance is known.
      const allowed = state.memory_mb || (data.memory && data.memory.max_mb) || 0;
      const used = data.memory && running ? data.memory.used_mb : null;
      const inGb = allowed >= 1024;
      const amount = (mb) => (inGb ? `${Math.round(mb / 102.4) / 10}` : `${Math.round(mb)}`);
      const unit = inGb ? 'GB' : 'MB';
      const held = running ? data.memory_held_mb : null;
      const ofIt = used == null ? `${amount(allowed)} ${unit} allocated`
        : `${held ? 'the game uses ' : ''}${amount(used)} of ${amount(allowed)} ${unit}${held ? '' : ' in use'}`;
      $('#m-memory').innerHTML = !allowed ? '—'
        : `${held ? `${amount(held)} ${unit} held on this machine · ` : ''}<span>${ofIt}</span>`;
      // TPS health colors. 20 is perfect; under ~17 sustained means the
      // server can't keep up. Apply per-cell so the eye can tell which
      // window slipped first.
      const tpsClass = (v) => {
        if (v == null) return 'tps-unknown';
        if (v >= 19.5) return 'tps-good';
        if (v >= 17.0) return 'tps-warn';
        return 'tps-bad';
      };
      const setTps = (id, v) => {
        const el = $(id);
        el.textContent = v ?? '—';
        el.className = `tps ${tpsClass(v)}`;
      };
      setTps('#m-tps1', stats.tps_1m);
      setTps('#m-tps5', stats.tps_5m);
      setTps('#m-tps15', stats.tps_15m);
      const badge = $('#m-tps-badge');
      const cls = tpsClass(stats.tps_5m);
      // Never "healthy" above the warning that the server may be stopped for
      // lack of memory: it runs smoothly, and its memory is set too high.
      const tooMuch = cls === 'tps-good' && !!data.memory_warning;
      badge.className = `tps-badge ${tooMuch ? 'tps-warn' : cls}`;
      badge.textContent = tooMuch ? '● smooth · memory set too high' : ({
        'tps-good': '● healthy',
        'tps-warn': '● degraded',
        'tps-bad': '● struggling',
        'tps-unknown': '',
      })[cls];
      $('#m-latency').textContent = stats.latency_ms != null ? `${stats.latency_ms} ms` : '—';

      // Smart perf hint: when the 5-minute TPS is degraded or worse, the
      // user benefits from a one-liner action. Pick the most impactful one
      // based on what's actually configured.
      const hint = $('#perf-hint');
      if (cls === 'tps-warn' || cls === 'tps-bad') {
        const tip = (cls === 'tps-bad' ? 'TPS is struggling — ' : 'TPS is degraded — ')
          + 'try lowering simulation-distance (the biggest TPS lever) on the Properties tab.'
          + (data.memory_warning ? '' : ' If you have spare RAM, click Tune for my hardware above for a sized recommendation.');
        hint.textContent = tip;
        hint.hidden = false;
      } else {
        hint.hidden = true;
      }

      // First-run wizard: show the welcome overlay when the add-on is idling
      // for setup (EULA not yet accepted). Hide it as soon as setup is done.
      const wizard = $('#setup-wizard');
      if (wizard) wizard.hidden = !data.setup_required;

      // Crash banner: surface the last few error lines when the JVM exited
      // unexpectedly. Respect a dismissal until the crash signature changes.
      renderCrashBanner(data.crash);
      // memory_mb against what this machine has room for now (looked at again
      // every few minutes): a hint only, Tune for my hardware changes it.
      const memHint = $('#memory-hint');
      if (memHint) {
        memHint.textContent = data.memory_warning ? data.memory_warning.message : '';
        memHint.hidden = !data.memory_warning;
      }
      const online = stats.online ?? 0;
      const max = stats.max_players ?? state.max_players;
      // The chat box says when nobody would read a message (#1816).
      $('#say-input').placeholder = !running ? 'The server is stopped'
        : online ? 'Message everyone' : 'Nobody is online right now';
      sayOnline = running ? online : 0;
      // Nobody to read it: the box and Send are off until someone joins
      // (#2435). Quick command is the server's, so it stays.
      $('#say-input').disabled = !sayOnline;
      $('#say-send').disabled = !sayOnline;
      $('#m-online-text').textContent = !running ? '—'
        : `${online}${max ? ` of ${max}` : ''} online`;

      const ml = $('#m-players');
      ml.innerHTML = '';
      (stats.players || []).forEach((name) => {
        const li = document.createElement('li');
        li.textContent = name;
        ml.appendChild(li);
      });

      $('#brand-subtitle').textContent = `${versionText} · ${running ? 'online' : 'offline'}`;
      $('#last-refresh').textContent = `Updated ${clockText(Date.now() / 1000, true)}`;
    } catch (err) {
      console.warn('refresh failed', err);
    }
  }

  setInterval(refreshStatus, 5000);
  refreshStatus();

  // ------------------------------------------------------------------
  // The companion (companion.py): brAIn's, when brAIn is installed. This
  // card shows who it is and what it did (with Undo), and keeps the two
  // things that belong to the world: protected places and a question on
  // the pads. Who is family, bedtime, limits and the model are brAIn's
  // (⚙ › Minecraft). Without brAIn the card is hidden and one line says why.
  // ------------------------------------------------------------------
  // The choice pads' pictures. Each is set on a fence post with setblock,
  // so only full blocks that stay put: nothing that falls (sand), decays
  // (leaves), needs ground (flowers) or is an entity (pig). Every id must
  // pass companion.block_id (tests/test_minecraft_companion_card.py checks).
  const PAD_PICTURES = [
    ['', 'Plain colour (the pad\'s own)'],
    ['minecraft:stone_bricks', 'Castle (stone bricks)'],
    ['minecraft:oak_planks', 'House (wood planks)'],
    ['minecraft:hay_block', 'Farm (hay bale)'],
    ['minecraft:oak_log', 'Tree (oak log)'],
    ['minecraft:pumpkin', 'Pumpkin'],
    ['minecraft:melon', 'Melon'],
    ['minecraft:snow_block', 'Snow'],
    ['minecraft:packed_ice', 'Ice'],
    ['minecraft:prismarine', 'Sea (prismarine)'],
    ['minecraft:gold_block', 'Gold'],
    ['minecraft:diamond_block', 'Diamond'],
    ['minecraft:bookshelf', 'Books'],
    ['minecraft:jukebox', 'Music (jukebox)'],
    ['minecraft:crafting_table', 'Making things (crafting table)'],
    ['minecraft:honey_block', 'Sweet (honey)'],
    ['minecraft:slime_block', 'Bouncy (slime)'],
    ['minecraft:glowstone', 'Light (glowstone)'],
    ['minecraft:lime_wool', 'Yes (green wool)'],
    ['minecraft:red_wool', 'No (red wool)'],
  ];
  const Q_STATUS = {
    queued: 'waiting to be asked', open: 'being asked now', answered: 'answered',
    expired: 'no answer', cancelled: 'cancelled',
  };
  const cs = { c: null, world: null };

  const cSay = (sel, text, ok) => {
    const el = $(sel);
    if (!el) return;
    el.textContent = text || '';
    el.classList.toggle('good', ok === true);
    el.classList.toggle('bad', ok === false);
  };
  async function cSend(path, method, body) {
    try {
      const r = await api(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
      if (r && r._raw !== undefined) return { error: 'The panel did not answer. Try again in a moment.' };
      return r || {};
    } catch {
      return { error: 'The panel could not be reached. Try again in a moment.' };
    }
  }
  const companionName = () => (cs.c && cs.c.identity && cs.c.identity.name) || 'the companion';

  // -- 1. Protected places --------------------------------------------------
  const DIM_NAMES = { 'minecraft:overworld': 'Overworld', 'minecraft:the_nether': 'The Nether', 'minecraft:the_end': 'The End' };
  function renderZones(zones) {
    $('#companion-zones').innerHTML = zones.map((z) => `
      <li><span><strong>${esc(z.name)}</strong> · x ${esc(Math.round(z.x))}, z ${esc(Math.round(z.z))} · within ${esc(z.radius)} blocks · ${esc(DIM_NAMES[z.dimension] || z.dimension)}
        ${z.protect ? '' : '· <span class="muted">a named place, not protected</span>'}</span>
        <button type="button" class="btn btn-ghost" data-zone-del="${esc(z.name)}" aria-label="Remove ${esc(z.name)}">Remove</button></li>`).join('')
      || '<li class="muted">No protected places yet. Add your house, or anything you do not want built near.</li>';
    const here = ((cs.world && cs.world.players) || []).filter((p) => p.x != null && p.z != null);
    $('#companion-here').innerHTML = here.length
      ? `<span class="muted">Fill in where someone is standing:</span>${here.map((p) =>
        `<button type="button" class="chip" data-here="${esc(p.name)}">Use ${esc(p.name)}’s spot (x ${esc(p.x)}, z ${esc(p.z)})</button>`).join('')}`
      : '';
  }
  $('#companion-here')?.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-here]');
    if (!b) return;
    const p = ((cs.world && cs.world.players) || []).find((x) => x.name === b.dataset.here);
    if (!p) return;
    $('#companion-zone-x').value = p.x;
    $('#companion-zone-z').value = p.z;
    const dim = $('#companion-zone-dim');
    if ([...dim.options].some((o) => o.value === p.dimension)) dim.value = p.dimension;
    if (!$('#companion-zone-name').value.trim()) $('#companion-zone-name').focus();
  });
  $('#companion-zones')?.addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-zone-del]');
    if (!b) return;
    if (!confirm(`Remove ${b.dataset.zoneDel}? Things may be built there again.`)) return;
    const r = await cSend(`api/companion/zones/${encodeURIComponent(b.dataset.zoneDel)}`, 'DELETE');
    if (r.error) { cSay('#companion-zone-msg', r.error, false); return; }
    cSay('#companion-zone-msg', `Removed ${b.dataset.zoneDel}.`, true);
    refreshCompanion();
  });
  $('#f-companion-zone')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = $('#companion-zone-name').value.trim();
    const x = $('#companion-zone-x').value.trim();
    const z = $('#companion-zone-z').value.trim();
    if (!name) { cSay('#companion-zone-msg', 'Give the place a name, like Our house.', false); return; }
    if (x === '' || z === '') { cSay('#companion-zone-msg', 'Fill in x and z (or tap someone’s spot above).', false); return; }
    const r = await cSend('api/companion/zones', 'POST', {
      name, x: Number(x), z: Number(z), radius: Number($('#companion-zone-radius').value || 16),
      dimension: $('#companion-zone-dim').value, protect: true,
    });
    if (r.error) { cSay('#companion-zone-msg', r.error, false); return; }
    cSay('#companion-zone-msg', `Added ${name}. ${companionName()} won’t build within ${r.zone ? r.zone.radius : ''} blocks of it.`, true);
    $('#companion-zone-name').value = '';
    refreshCompanion();
  });

  // -- 2. A question on the pads ------------------------------------------------
  $$('.companion-pictures').forEach((sel) => {
    sel.innerHTML = PAD_PICTURES.map(([id, label]) => `<option value="${esc(id)}">${esc(label)}</option>`).join('');
  });
  [['#companion-ask-a', '#companion-ask-a-pic'], ['#companion-ask-b', '#companion-ask-b-pic']].forEach(([inp, sel]) => {
    $(inp)?.addEventListener('change', () => {
      // An answer that names a picture picks it ("castle" → stone bricks).
      if ($(sel).value) return;
      const word = $(inp).value.trim().toLowerCase();
      const hit = PAD_PICTURES.find(([id, label]) => id && word && label.toLowerCase().split(/[ (]/)[0] === word);
      if (hit) $(sel).value = hit[0];
    });
  });
  function askReason(c) {
    const who = $('#companion-ask-who').value;
    if (!(c.online || []).length) return 'Nobody is in the game right now. You can ask when somebody is playing.';
    if (!who) return 'Pick who to ask.';
    return '';
  }
  function renderAsk(c) {
    const sel = $('#companion-ask-who');
    const online = c.online || [];
    const opts = online.map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
    if (sel.dataset.opts !== opts) {
      const keep = sel.value;
      sel.innerHTML = opts || '<option value="">Nobody is playing</option>';
      sel.dataset.opts = opts;
      if (online.includes(keep)) sel.value = keep;
    }
    const why = askReason(c);
    $('#companion-ask-go').disabled = !!why;
    cSay('#companion-ask-why', why);
  }
  $('#companion-ask-who')?.addEventListener('change', () => { if (cs.c) renderAsk(cs.c); });
  $('#f-companion-ask')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (cs.c && askReason(cs.c)) return;
    const text = $('#companion-ask-text').value.trim();
    if (!text) { cSay('#companion-ask-msg', 'Write the question first, so you know what the answer means.', false); return; }
    const opt = (inp, sel) => ({ label: $(inp).value.trim(), ...($(sel).value ? { picture: $(sel).value } : {}) });
    const r = await cSend('api/companion/ask', 'POST', {
      player: $('#companion-ask-who').value, question: text, by: 'a parent',
      options: [opt('#companion-ask-a', '#companion-ask-a-pic'), opt('#companion-ask-b', '#companion-ask-b-pic')],
    });
    if (r.error) { cSay('#companion-ask-msg', r.error, false); return; }
    cSay('#companion-ask-msg', r.note || 'Asked.', true);
    $('#companion-ask-text').value = '';
    refreshCompanion();
  });

  // -- What it did, the answers, and what it said ---------------------------------
  // Newest first, the newest few in view and the rest under "Earlier"
  // (#2074). Entries that say the same thing again (every greeting, the same
  // failed try) are one line with a count; anything that can still be
  // undone keeps its own line and its Undo.
  const LOG_SHOWN = 3;
  const foldRuns = (items, keyOf) => {
    const runs = [];
    const at = new Map();
    for (const it of items) {
      const key = keyOf(it);
      if (key !== null && at.has(key)) { at.get(key).push(it); continue; }
      const run = [it];
      if (key !== null) at.set(key, run);
      runs.push(run);
    }
    return runs;
  };
  const times = (n) => (n > 1 ? ` · ${n} times` : '');
  const namesIn = (items, field) => [...new Set(items.flatMap((x) => [].concat(x[field] || [])))].join(', ');
  // The newest LOG_SHOWN lines, and the rest folded; the fold stays as it
  // was left across the 15-second refresh.
  const openFolds = new Set();
  const withEarlier = (id, lines, empty) => {
    if (!lines.length) return empty;
    const shown = lines.slice(0, LOG_SHOWN).join('');
    const rest = lines.slice(LOG_SHOWN);
    if (!rest.length) return shown;
    return `${shown}<li class="companion-earlier"><details data-fold="${id}"${openFolds.has(id) ? ' open' : ''}>
      <summary>Earlier (${rest.length})</summary><ul class="companion-list">${rest.join('')}</ul></details></li>`;
  };
  $('#companion-card')?.addEventListener('toggle', (e) => {
    const id = e.target.dataset && e.target.dataset.fold;
    if (!id) return;
    if (e.target.open) openFolds.add(id); else openFolds.delete(id);
  }, true);
  // A question that could not be put to them was never seen, so it is
  // "Not asked" with why, never "no answer" (#2072): it ran out of tries
  // without ever being put to them (no asked_at). The same refusal for the
  // same person is one short line with a count that opens to each question
  // and its choices (#2434).
  const notAsked = (q) => q.status === 'expired' && !q.asked_at;
  const choicesOf = (q) => (q.options || []).map((o) => esc(o.label)).join(' · ');
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  // Pads put a few steps away because there was no room beside the child
  // (#2433): said on the question's line.
  const awayOf = (q, who) => (q.away && q.away.blocks
    ? ` · pads put ${plural(q.away.blocks, 'block')} ${esc(q.away.toward || '')} of ${esc(who)}, as there was no room beside them`
    : '');
  function questionLine(run) {
    const q = run[0];
    const who = q.person || q.player;
    if (notAsked(q)) {
      const why = q.note ? ` ${esc(q.note)}` : '';
      const each = run.map((x) => `<li><span>${esc(x.text)}</span>
        <span class="muted">Choices: ${choicesOf(x)}${x.created_at ? ` · ${esc(fmtWhen(x.created_at))}` : ''}</span></li>`).join('');
      return `<li class="companion-group"><details>
        <summary>${esc(who)}: ${plural(run.length, 'question')} not asked
          <span class="muted">${esc(companionName())} could not ask ${esc(who)}.${why}</span></summary>
        <ul class="companion-list">${each}</ul></details></li>`;
    }
    return `<li><span>${esc(who)}: ${esc(q.text)}</span>
        <span class="muted">Choices: ${choicesOf(q)} · ${q.answer ? `answered <strong>${esc(q.answer)}</strong>` : esc(Q_STATUS[q.status] || q.status)}${awayOf(q, who)}${q.note ? ` · ${esc(q.note)}` : ''}</span></li>`;
  }
  // Who asked for an entry, from the `by` and `kind` the add-on recorded
  // with it, said as the server's feed says it. A change to the world (a
  // build or an edit) names whoever asked, brAIn included: its feed line
  // reads "… (asked by brAIn)". Anything else brAIn signs (the greeting when
  // someone joins, pads, an unprompted line such as goodnight) is brAIn
  // deciding by itself, and its feed line names nobody: "on its own". A
  // player or a parent is always named.
  const ASKED_KINDS = new Set(['build', 'edit']);
  const byLine = (by, kind) => (by && (by !== 'brAIn' || ASKED_KINDS.has(kind))
    ? `asked by ${esc(by)}` : 'on its own');
  const ACT_STATUS = { active: 'still there', failed: 'did not work', undone: 'undone' };
  // What an action did, in plain words. A build or a change says what was
  // built or changed (its title); an older one without a title keeps the
  // words it was logged with, less the "(asked by …)" the log added, which
  // the line now says itself.
  function actionWhat(a) {
    const name = a.name || companionName();
    const beside = a.player ? ` beside ${a.player}` : '';
    if ((a.kind === 'build' || a.kind === 'edit') && a.title) {
      return `${name} ${a.kind === 'build' ? 'built' : 'changed'} ${a.title}${beside}`;
    }
    const tail = a.by ? ` (asked by ${a.by})` : '';
    const text = a.text || a.kind;
    return tail && text.endsWith(tail) ? text.slice(0, -tail.length) : text;
  }
  function actionLine(run) {
    const a = run[0];
    if (run.length > 1 && a.kind === 'greet') {
      const who = namesIn(run, 'player');
      return `<li><span>${esc(fmtWhen(a.t))} · ${esc(a.name || companionName())} said hello${who ? ` to ${esc(who)}` : ''}${times(run.length)} <span class="muted">· ${byLine(a.by, a.kind)}</span></span></li>`;
    }
    const status = ACT_STATUS[a.status];
    const why = a.status === 'failed' && a.note ? `: ${a.note}` : '';
    return `<li><span>${esc(fmtWhen(a.t))} · ${esc(actionWhat(a))} <span class="muted">· ${byLine(a.by, a.kind)}${status ? ` · ${esc(status + why)}` : ''}${times(run.length)}</span>
        ${a.undo_note ? `<span class="muted">${esc(a.undo_note)}</span>` : ''}</span>
        ${a.undoable ? `<button type="button" class="btn btn-ghost" data-companion-undo="${esc(a.id)}">Undo</button>` : ''}</li>`;
  }
  function renderLog(c) {
    const acts = foldRuns(c.actions || [], (a) => (a.undoable ? null
      : a.kind === 'greet' ? `greet|${a.by || ''}` : `${a.kind}|${a.status}|${a.text}|${a.by || ''}`));
    $('#companion-actions').innerHTML = withEarlier('actions', acts.map(actionLine),
      `<li class="muted">Nothing yet — ${esc(companionName())} will say hello here the next time someone from the family joins the game.</li>`);
    const qs = foldRuns(c.questions || [], (q) => (notAsked(q) ? `${q.person || q.player}|${q.note || ''}` : null));
    $('#companion-questions').innerHTML = withEarlier('questions', qs.map(questionLine),
      '<li class="muted">No questions yet. Ask one below; the answer shows up here.</li>');
    const said = foldRuns(c.said || [], (t) => `${t.name || ''}|${(t.to || []).join(',')}|${t.text}|${t.by || ''}`);
    $('#companion-said').innerHTML = withEarlier('said', said.map((run) => {
      const t = run[0];
      return `
      <li><span>${esc(fmtWhen(t.t))} · ${esc(t.name || companionName())} said to ${esc((t.to || []).join(', '))} <span class="muted">· ${byLine(t.by)}</span></span>
        <span class="muted">“${esc(t.text)}”${times(run.length)}</span></li>`;
    }), `<li class="muted">Nothing said yet. A grown-up on brAIn's family list can start a chat message with “${esc(companionName())}” in the game.</li>`);
  }
  $('#companion-actions')?.addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-companion-undo]');
    if (!b) return;
    if (!confirm('Undo this? Blocks that changed since are left alone.')) return;
    b.disabled = true;
    const r = await cSend(`api/companion/actions/${encodeURIComponent(b.dataset.companionUndo)}/undo`, 'POST');
    if (r.error) cSay('#companion-did-msg', r.error, false);
    else cSay('#companion-did-msg', r.note || 'Undone.', true);
    refreshCompanion();
  });

  async function refreshCompanion() {
    const [c, world] = await Promise.all([cSend('api/companion', 'GET'), cSend('api/world', 'GET')]);
    cs.world = world && !world.error ? world : null;
    renderListening(cs.world);
    if (!c || c.error) {
      if (c && c.error) cSay('#companion-status', c.error, false);
      return;
    }
    cs.c = c;
    const head = c.headline || { code: 'no_brain', show: false, text: '' };
    // No brAIn: no companion. The card goes and one line says why.
    $('#companion-card').hidden = !head.show;
    $('#companion-absent').hidden = !!head.show;
    if (!head.show) return;
    const ident = c.identity || {};
    $('#companion-title').textContent = ident.name || 'Companion';
    $$('.companion-name').forEach((el) => { el.textContent = ident.name || 'Companion'; });
    $('#companion-who').textContent = [ident.active ? 'on' : 'off', ident.by ? `run by ${ident.by}` : '',
      ident.model ? `model ${ident.model}` : ''].filter(Boolean).join(' · ');
    const status = $('#companion-status');
    status.textContent = head.text;
    status.dataset.code = head.code;
    status.classList.remove('bad');
    renderZones(c.zones || []);
    renderAsk(c);
    renderLog(c);
  }
  setInterval(refreshCompanion, 15000);
  refreshCompanion();

  // The feed's hearing (#588): a script that rewrote the join or chat lines
  // leaves the feed quiet while people play. Said at the top of the page,
  // whether or not a companion is listening.
  function renderListening(world) {
    const el = $('#feed-warning');
    if (!el) return;
    const heard = (world && world.listening) || { ok: true };
    el.hidden = !!heard.ok;
    el.textContent = heard.ok ? '' : heard.why || 'The server\'s log is not being read.';
  }

  // ------------------------------------------------------------------
  // Quick chat / command
  // ------------------------------------------------------------------
  $('#f-say').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#say-input');
    const msg = input.value.trim();
    if (!msg) return;
    let data;
    try { data = await api('api/say', { method: 'POST', body: JSON.stringify({ message: msg }) }); } catch { data = { error: 'the panel could not reach the server' }; }
    const reply = $('#say-reply');
    if (data && data.error) {
      reply.textContent = `Not sent: ${data.error}`;
      reply.classList.add('bad');
      return;
    }
    reply.classList.remove('bad');
    reply.textContent = sayOnline
      ? `Sent to ${sayOnline === 1 ? 'the 1 player' : `all ${sayOnline} players`} online.`
      : 'Sent, but nobody is online to read it.';
    input.value = '';
  });

  $('#f-cmd').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#cmd-input');
    const cmd = input.value.trim();
    if (!cmd) return;
    const data = await api('api/command', {
      method: 'POST', body: JSON.stringify({ command: cmd }),
    });
    $('#cmd-reply').textContent = data.reply ?? data.error ?? '';
    input.value = '';
  });

  // ------------------------------------------------------------------
  // Server lifecycle buttons
  // ------------------------------------------------------------------
  const confirmAction = (msg) => window.confirm(msg);

  $('#btn-backup').addEventListener('click', async () => {
    const data = await api('api/backup', { method: 'POST' });
    alert(data.ok ? 'Backup completed.' : `Backup failed:\n${data.output || data.error}`);
    loadBackups();
  });

  // Update is only offered when the check found something newer, and its
  // label says what it updates (#1293). A new build of this world's
  // Minecraft is downloaded here; a newer Minecraft is a one-way change to
  // the world, so the button opens Add-ons, where that upgrade takes a
  // backup first.
  let headerUpdate = null;
  function showHeaderUpdate(sw) {
    const b = $('#btn-update');
    const ok = !!(sw && !sw.upgrade_pending);
    headerUpdate = !ok ? null
      : sw.build_update_available ? { kind: 'build', name: typeName(sw.server_type), build: sw.newest_build }
        : sw.upgrade_available ? { kind: 'upgrade', version: sw.newest_version } : null;
    b.hidden = !headerUpdate;
    if (!headerUpdate) return;
    b.textContent = headerUpdate.kind === 'build' ? `Update ${headerUpdate.name}` : `Minecraft ${headerUpdate.version}`;
    b.title = headerUpdate.kind === 'build'
      ? `Download ${headerUpdate.name} build ${headerUpdate.build}`
      : `Minecraft ${headerUpdate.version} is out: open Add-ons to upgrade this world`;
  }
  api('api/server/software').then((sw) => { if (!sw.error) showHeaderUpdate(sw); }).catch(() => {});
  setInterval(() => {
    if (!document.hidden) api('api/server/software').then((sw) => { if (!sw.error) showHeaderUpdate(sw); }).catch(() => {});
  }, 600000);

  $('#btn-update').addEventListener('click', async () => {
    if (!headerUpdate) return;
    if (headerUpdate.kind === 'upgrade') {
      $('.tab[data-tab="addons"]').click();
      $('#software-sec')?.scrollIntoView({ block: 'start' });
      return;
    }
    const { name, build } = headerUpdate;
    if (!confirmAction(`Download ${name} build ${build}? The server keeps running the old build until it restarts.`)) return;
    const data = await api('api/server/update', { method: 'POST' });
    alert(data.ok ? `${name} build ${build} is downloaded. Restart the server to load it.` : `Update failed:\n${data.output || data.error}`);
  });

  // Saving can take a busy server most of a minute, so the button says what it
  // is doing until the server answers, and a refusal is said.
  async function lifecycle(id, path, doing, failed) {
    const b = $(id);
    const label = b.textContent;
    b.disabled = true;
    b.textContent = doing;
    const data = await api(path, { method: 'POST' }).catch(() => ({ error: 'The panel did not answer.' }));
    b.disabled = false;
    b.textContent = label;
    if (!data?.ok) alert(`${failed}\n${data?.error || 'The panel did not answer.'}`);
  }

  $('#btn-restart').addEventListener('click', async () => {
    if (!confirmAction('Restart the Minecraft server? Players will be disconnected.')) return;
    await lifecycle('#btn-restart', 'api/restart', 'Restarting…', 'The server was not restarted.');
  });

  $('#btn-stop').addEventListener('click', async () => {
    if (!confirmAction('Stop the Minecraft server? The add-on stops with it and this panel closes. To play again, start the add-on in Home Assistant (Settings › Add-ons › BRUH Minecraft › Start).')) return;
    await lifecycle('#btn-stop', 'api/stop', 'Stopping…', 'The server was not stopped.');
  });

  // Tune-for-my-hardware. Fetches the recommendation, shows what would be
  // applied + the rationale, then writes memory_mb to the add-on options and
  // view/sim distance to the active world's server.properties on confirm.
  // The dialog now shows BOTH the current effective values and the
  // recommended ones, highlights the delta, and short-circuits with "no
  // changes needed" when everything already matches.
  $('#btn-tune').addEventListener('click', async () => {
    const r = await api('api/recommend');
    if (r._raw || !r.memory_mb) { alert('Could not read recommendation:\n' + (r._raw || 'unknown')); return; }
    const cur = r.current || {};
    if (!r.any_change) {
      alert(
        'Your current settings already match the recommendation for this host:\n' +
        `  memory_mb: ${cur.memory_mb} MB\n` +
        `  view-distance: ${cur.view_distance}\n` +
        `  simulation-distance: ${cur.simulation_distance}\n\n` +
        'Nothing to apply.'
      );
      return;
    }
    const row = (label, c, rec, changed) => {
      const cdisp = (c == null ? 'unset' : String(c));
      return changed
        ? `  ${label}: ${cdisp} → ${rec}    ← CHANGE`
        : `  ${label}: ${rec} (already correct)`;
    };
    const msg =
      `Host: ${r.host_total_mb} MB RAM, ${r.cpu_count} CPU(s).\n\n` +
      'Proposed changes:\n' +
      row('memory_mb (global)',         cur.memory_mb,         r.memory_mb,         r.delta.memory_mb) + '\n' +
      row('view-distance (active world)', cur.view_distance,   r.view_distance,     r.delta.view_distance) + '\n' +
      row('simulation-distance (active)', cur.simulation_distance, r.simulation_distance, r.delta.simulation_distance) + '\n\n' +
      'Why:\n' +
      `  • ${r.rationale.memory}\n` +
      `  • ${r.rationale.distances}\n\n` +
      'Apply the changes? (Takes effect on the next restart.)';
    if (!confirmAction(msg)) return;
    const out = await api('api/recommend/apply', { method: 'POST' });
    if (out.error) { alert('Apply failed: ' + out.error); return; }
    let summary = 'Applied:\n';
    for (const [k, v] of Object.entries(out.applied || {})) summary += `  ${k} = ${v}\n`;
    if (out.warnings && out.warnings.length) {
      summary += '\nWarnings (these did NOT save permanently):\n' + out.warnings.map(w => '  ' + w).join('\n');
    }
    if (out.note) summary += '\n' + out.note;
    alert(summary);
  });

  // ------------------------------------------------------------------
  // Console streaming (SSE)
  // ------------------------------------------------------------------
  const consoleEl = $('#console');
  let autoscroll = true;
  $('#console-autoscroll').addEventListener('change', (e) => {
    autoscroll = e.target.checked;
  });
  $('#console-clear').addEventListener('click', () => { consoleEl.textContent = ''; });

  const classify = (line) => {
    if (/\b(ERROR|SEVERE|Exception)\b/.test(line)) return 'error';
    if (/\bWARN(ING)?\b/.test(line)) return 'warn';
    if (/\bINFO\b/.test(line)) return 'info';
    return '';
  };

  const appendConsole = (line) => {
    const span = document.createElement('span');
    const cls = classify(line);
    if (cls) span.className = cls;
    span.textContent = line + '\n';
    consoleEl.appendChild(span);
    // Keep DOM size bounded (last ~2000 lines)
    while (consoleEl.childNodes.length > 2000) {
      consoleEl.removeChild(consoleEl.firstChild);
    }
    if (autoscroll) consoleEl.scrollTop = consoleEl.scrollHeight;
  };

  const startLogStream = () => {
    try {
      const es = new EventSource('api/logs/tail');
      es.onmessage = (ev) => {
        try {
          const { line } = JSON.parse(ev.data);
          if (line !== undefined) appendConsole(line);
        } catch {}
      };
      es.onerror = () => {
        es.close();
        // Retry after 3s
        setTimeout(startLogStream, 3000);
      };
    } catch (err) {
      console.warn('log stream failed', err);
      setTimeout(startLogStream, 5000);
    }
  };
  startLogStream();

  $('#console-cmd-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#console-cmd-input');
    const cmd = input.value.trim();
    if (!cmd) return;
    const data = await api('api/command', {
      method: 'POST', body: JSON.stringify({ command: cmd }),
    });
    if (data.reply) appendConsole(`> ${cmd}\n${data.reply}`);
    else if (data.error) appendConsole(`> ${cmd}\n[error] ${data.error}`);
    input.value = '';
  });

  // ------------------------------------------------------------------
  // Players tab
  // ------------------------------------------------------------------
  // Each row shows its everyday actions as buttons: operator, and the
  // whitelist while it is enforced. The rest (Kick, Ban or Pardon) are in its
  // More menu at the row's end (#1814), Ban last and set apart; while the
  // whitelist is off, listing someone changes nothing yet, so it waits
  // there too. Each offers only what makes sense for that person's roles.
  const PLAYER_LIST = (p) => (p.whitelisted ? ['whitelist_remove', 'Unwhitelist'] : ['whitelist_add', 'Whitelist']);
  const PLAYER_MAIN = (p, wl) => [
    ...(wl ? [PLAYER_LIST(p)] : []),
    p.op ? ['deop', 'Remove operator'] : ['op', 'Make operator'],
  ];
  const PLAYER_MORE = (p, wl) => [
    ...(wl ? [] : [PLAYER_LIST(p)]),
    ...(p.online ? [['kick', 'Kick']] : []),
    p.banned ? ['pardon', 'Pardon (unban)'] : ['ban', 'Ban…'],
  ];
  const PLAYER_ASK = {
    op: (n) => ({ title: `Make ${n} an operator?`, body: ['An operator can use any command in the game: change game mode, give items, teleport, change the time and weather, and kick or ban players.'], ok: `Make ${n} an operator` }),
    ban: (n) => ({ title: `Ban ${n}?`, body: [`${n} will not be able to join until pardoned.`], ok: `Ban ${n}` }),
    kick: (n) => ({ title: `Kick ${n}?`, body: [`${n} is disconnected now and can join again.`], ok: `Kick ${n}` }),
  };
  // What each action did, when the server's own reply says nothing.
  const PLAYER_DONE = {
    op: (n) => `${n} is now an operator.`,
    deop: (n) => `${n} is no longer an operator.`,
    whitelist_add: (n) => `${n} is on the whitelist.`,
    whitelist_remove: (n) => `${n} is off the whitelist.`,
    kick: (n) => `${n} was kicked.`,
    ban: (n) => `${n} is banned.`,
    pardon: (n) => `${n} is pardoned.`,
  };
  // The last thing done to each person, shown on their row for a while; the
  // list refreshes every few seconds, so it is kept here, not in the row.
  const playerSaid = new Map();
  const lastOn = (t) => {
    if (!t) return '';
    const today = new Date(t * 1000).toDateString() === new Date().toDateString();
    return `Last on ${today ? `today, ${clockText(t)}` : shortDate(t)}`;
  };

  // What was asked for a player who was off (the services' "Wait until they
  // join"), kept by the add-on until they join. Redrawn only when it
  // changed, so a button is never replaced under a finger.
  let waitingShown = '';
  function renderWaiting(waiting) {
    const rows = waiting || [];
    $('#waiting-sec').hidden = rows.length === 0;
    const now = JSON.stringify(rows);
    if (now === waitingShown) return;
    waitingShown = now;
    $('#waiting-list').innerHTML = rows.map((w) => `<li class="player-row">
        <div class="player-who"><strong>${esc(w.player)}</strong><span>${esc(w.what)}</span>
          <span class="pstate">Asked ${w.by ? `by ${esc(w.by)} · ` : ''}${esc(fmtWhen(w.created_at))}</span></div>
        <div class="player-actions"><button type="button" class="btn btn-ghost" data-waiting="${esc(w.id)}" aria-label="Cancel ${esc(w.what)} for ${esc(w.player)}">Cancel</button></div>
        ${w.note ? `<p class="player-said bad">The last time they joined: ${esc(w.note)}</p>` : ''}</li>`).join('');
  }
  $('#waiting-list').addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-waiting]');
    if (!b) return;
    b.disabled = true;
    const r = await cSend(`api/next-join/${encodeURIComponent(b.dataset.waiting)}`, 'DELETE');
    $('#waiting-msg').textContent = r.error || '';
    waitingShown = '';
    refreshPlayersTab();
  });

  async function refreshPlayersTab() {
    const data = await api('api/players');
    renderWaiting(data.waiting);
    const list = $('#players-list');
    // Don't rebuild under a finger that has a menu open or a confirm up.
    if (list.querySelector('details[open]') || $('#confirm-dialog')?.open) return;
    const known = data.known || (data.players || []).map((name) => ({ name, online: true }));
    renderWhitelist(data.whitelist_on, known);
    $('#players-empty').hidden = known.length > 0;
    list.hidden = known.length === 0;
    $('#players-bedrock').hidden = !known.some((p) => p.name.startsWith('.'));
    const now = Date.now();
    list.innerHTML = known.map((p) => {
      // A name on no list still gets a word: with the whitelist on it cannot
      // join, otherwise it is an ordinary player.
      const role = p.op || p.whitelisted || p.banned ? ''
        : (data.whitelist_on ? '<span class="ptag ptag-bad">Not whitelisted</span>' : '<span class="ptag">Player</span>');
      const tags = [
        p.op ? '<span class="ptag">Operator</span>' : '',
        p.whitelisted ? '<span class="ptag">Whitelisted</span>' : '',
        p.banned ? '<span class="ptag ptag-bad">Banned</span>' : '',
        role,
      ].join('');
      const state = p.online ? 'Online' : 'Offline';
      const seen = p.online ? 'Online' : (lastOn(p.last_seen) || 'Offline');
      const nm = esc(p.name);
      const btn = ([v, t], cls) => `<button type="button" class="btn ${cls}" data-player="${nm}" data-act="${v}">${t}</button>`;
      const said = playerSaid.get(p.name);
      const note = said && now - said.at < 20000 ? said : null;
      return `<li class="player-row"><div class="player-who"><span class="pdot${p.online ? ' on' : ''}" role="img" aria-label="${state}" title="${state}"></span><strong>${nm}</strong><span class="pstate${p.online ? ' on' : ''}">${esc(seen)}</span>${tags}</div>
        <div class="player-actions">${PLAYER_MAIN(p, data.whitelist_on).map((a) => btn(a, 'btn-ghost')).join('')}
          <details class="row-menu"><summary class="btn btn-ghost" aria-label="More for ${nm}">More</summary>
            <div class="row-menu-list" role="menu">${PLAYER_MORE(p, data.whitelist_on).map((a) => btn(a, `btn-ghost${a[0] === 'ban' ? ' row-menu-danger' : ''}`)).join('')}</div></details></div>
        <p class="player-said${note && note.bad ? ' bad' : ''}" aria-live="polite">${note ? esc(note.text) : ''}</p></li>`;
    }).join('');
    list.querySelectorAll('button[data-act]').forEach((b) => {
      b.addEventListener('click', async () => {
        const name = b.dataset.player;
        const action = b.dataset.act;
        b.closest('details')?.removeAttribute('open');
        const ask = PLAYER_ASK[action];
        if (ask && !(await askConfirm(ask(name)))) return;
        b.disabled = true;
        await runPlayerAction(name, action);
      });
    });
  }

  // Whether the whitelist is enforced, at the top of Players, with the one
  // button that changes it (#1983): this world's server.properties, applied
  // to the running server at once (api/properties, RCON `whitelist on|off`).
  // While it is off, the bar names who turning it on would lock out
  // (#2358): a known player on no list (an operator joins either way, and
  // a banned one cannot join at all).
  let whitelistOn = null;
  let lockedOut = [];
  const lockedLine = (names, most) => `${listNames(names, most)} ${names.length === 1 ? 'is' : 'are'} not on the whitelist, so turning it on would lock them out.`;
  function renderWhitelist(on, known) {
    if (typeof on !== 'boolean') return;
    whitelistOn = on;
    if (known) lockedOut = known.filter((p) => !p.whitelisted && !p.op && !p.banned).map((p) => p.name);
    $('#whitelist-bar').hidden = false;
    $('#whitelist-bar').classList.toggle('is-on', on);
    $('#whitelist-state').innerHTML = on
      ? '<strong>Whitelist is on:</strong> only listed players can join.'
      : `<strong>Whitelist is off:</strong> anyone who can reach the server can join.${lockedOut.length ? ` ${esc(lockedLine(lockedOut))}` : ''}`;
    const btn = $('#whitelist-toggle');
    btn.textContent = on ? 'Turn whitelist off' : 'Turn whitelist on';
    btn.className = on ? 'btn btn-ghost' : 'btn btn-primary';
  }
  $('#whitelist-toggle').addEventListener('click', async () => {
    if (whitelistOn === null) return;
    const next = !whitelistOn;
    const ok = await askConfirm(next
      ? { title: 'Turn the whitelist on?', body: ['From now on only players on the whitelist can join this world.', lockedOut.length ? `${lockedLine(lockedOut, 30)} To keep someone, choose Whitelist under More on their row first.` : 'Everyone who has joined is on the whitelist or an operator.'], ok: 'Turn whitelist on' }
      : { title: 'Turn the whitelist off?', body: ['Anyone who can reach the server can join this world, whether they are listed or not.'], ok: 'Turn whitelist off' });
    if (!ok) return;
    const btn = $('#whitelist-toggle');
    btn.disabled = true;
    let resp;
    try {
      resp = await api('api/properties', { method: 'POST', body: JSON.stringify({ key: 'white-list', value: next ? 'true' : 'false' }) });
    } catch {
      resp = { error: 'The panel could not reach the server.' };
    }
    btn.disabled = false;
    if (resp.error) {
      $('#whitelist-state').textContent = `That did not change: ${resp.error}`;
      return;
    }
    renderWhitelist(next);
    refreshPlayersTab();
  });

  async function runPlayerAction(name, action) {
    let data;
    try {
      data = await api(`api/player/${encodeURIComponent(name)}/${encodeURIComponent(action)}`, { method: 'POST' });
    } catch {
      data = { error: 'The panel could not reach the server.' };
    }
    const text = data.error ? `That did not work: ${data.error}` : (String(data.reply || '').trim() || PLAYER_DONE[action](name));
    playerSaid.set(name, { text, bad: !!data.error, at: Date.now() });
    $('#player-reply').textContent = text;
    refreshPlayersTab();
  }

  $('#f-player-action').addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = $('#player-name').value.trim();
    const action = $('#player-action').value;
    if (!name) return;
    if (!action) { $('#player-reply').textContent = 'Choose what to do first.'; return; }
    const ask = PLAYER_ASK[action];
    if (ask && !(await askConfirm(ask(name)))) return;
    await runPlayerAction(name, action);
  });
  setInterval(() => {
    if ($('#tab-players').classList.contains('active')) refreshPlayersTab();
  }, 5000);

  // ------------------------------------------------------------------
  // Properties tab
  // ------------------------------------------------------------------
  // Render an editor for a server.properties key based on the type metadata
  // the API surfaces in /api/properties. Picking the right widget per key
  // means the user doesn't have to guess "what shape goes here" — enums
  // become dropdowns, bools become true/false selects, ints become number
  // inputs with the schema bounds, and the rest stay as plain text.
  function renderPropEditor(k, v, types, enums, ranges) {
    const t = types[k];
    const safeKey = esc(k);
    const safeVal = esc(v == null ? '' : String(v));
    if (t === 'bool') {
      const isTrue = String(v).toLowerCase() === 'true';
      return `<select data-key="${safeKey}">` +
        `<option value="true"${isTrue ? ' selected' : ''}>true</option>` +
        `<option value="false"${!isTrue ? ' selected' : ''}>false</option>` +
        `</select>`;
    }
    if (t === 'enum' && enums[k]) {
      return `<select data-key="${safeKey}">` +
        enums[k].map((opt) =>
          `<option value="${esc(opt)}"${opt === v ? ' selected' : ''}>${esc(opt)}</option>`
        ).join('') +
        `</select>`;
    }
    if (t === 'int') {
      const r = ranges[k];
      const attrs = r ? `min="${r[0]}" max="${r[1]}"` : '';
      return `<input type="number" ${attrs} value="${safeVal}" data-key="${safeKey}" />`;
    }
    return `<input type="text" value="${safeVal}" data-key="${safeKey}" />`;
  }

  $('#props-worlds').addEventListener('click', () => $('.tab[data-tab="worlds"]').click());

  async function loadProperties() {
    const data = await api('api/properties');
    // Surface which world the user is currently configuring. Per-world is
    // the whole point — without this label the table looks the same
    // regardless of which world is active, which has confused users.
    try {
      const w = await api('api/worlds');
      const active = (w && w.active) || 'default';
      const ctx = $('#props-active-world');
      if (ctx) ctx.textContent = active;
    } catch { /* non-fatal cosmetic */ }
    const tbody = $('#props-table tbody');
    tbody.innerHTML = '';
    const editable = new Set(data.editable);
    const types = data.types || {};
    const enums = data.enums || {};
    const ranges = data.int_ranges || {};
    // Pull the headline gameplay settings to the top so the user sees them
    // without scrolling. Everything else stays in alphabetical order below
    // this priority list, and last come the keys that only count when a world
    // is made: the rows above them all change this one.
    const PROP_PRIORITY = [
      'motd', 'gamemode', 'force-gamemode', 'difficulty',
      'max-players', 'pvp', 'hardcore', 'online-mode', 'white-list',
      'view-distance', 'simulation-distance',
    ];
    const worldGenOnly = new Set(data.world_gen_only || []);
    const rank = (k) => (worldGenOnly.has(k) ? PROP_PRIORITY.length + 1
      : PROP_PRIORITY.includes(k) ? PROP_PRIORITY.indexOf(k) : PROP_PRIORITY.length);
    const sortedEntries = Object.entries(data.properties)
      .sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
    const live = new Set(data.live || []);
    const labels = data.labels || {};
    // A plain name over the key; a key the server names nothing is said as
    // its words ("server-port" reads "Server port").
    const labelOf = (k) => labels[k] || (k.charAt(0).toUpperCase() + k.slice(1)).replace(/[-_.]/g, ' ');
    // When a change takes effect, in words on every editable row (#1455):
    // straight away for the keys the server applies over RCON on Save, after
    // a restart for the rest. A key read only when a world is generated does
    // nothing to this one.
    const whenOf = (k) => (worldGenOnly.has(k)
      ? 'Used only when a new world is created; changing it does not change this world.'
      : live.has(k) ? 'Applies straight away while the server is running.' : 'Takes effect after a restart.');
    sortedEntries.forEach(([k, v]) => {
      const isEditable = editable.has(k);
      const tr = document.createElement('tr');
      const when = isEditable ? whenOf(k) : 'Set by the add-on.';
      const valCell = isEditable
        ? renderPropEditor(k, v, types, enums, ranges)
        : `<code>${esc(v)}</code>`;
      // Save is there only while the row holds a change.
      const actionCell = isEditable
        ? `<button class="btn btn-primary" data-save-key="${esc(k)}" hidden>Save</button>`
        : '';
      tr.innerHTML = `<td><span class="prop-label">${esc(labelOf(k))}</span><code class="prop-key">${esc(k)}</code>${when ? `<span class="prop-when">${esc(when)}</span>` : ''}</td><td>${valCell}</td><td>${actionCell}</td>`;
      tbody.appendChild(tr);
    });
    tbody.querySelectorAll('[data-key]').forEach((input) => {
      input.dataset.saved = input.value;
      const show = () => {
        const b = tbody.querySelector(`button[data-save-key="${CSS.escape(input.dataset.key)}"]`);
        if (b && !b.disabled) {
          b.hidden = input.value === input.dataset.saved;
          b.textContent = 'Save';
        }
      };
      input.addEventListener('input', show);
      input.addEventListener('change', show);
    });
    tbody.querySelectorAll('button[data-save-key]').forEach((b) => {
      b.addEventListener('click', async () => {
        const key = b.dataset.saveKey;
        // input OR select — both expose .value
        const input = tbody.querySelector(`[data-key="${CSS.escape(key)}"]`);
        if (!input) return;
        b.disabled = true;
        b.textContent = 'Saving…';
        const resp = await api('api/properties', {
          method: 'POST',
          body: JSON.stringify({ key, value: input.value }),
        });
        b.disabled = false;
        if (resp.error) {
          alert(resp.error);
          b.textContent = 'Save';
        } else {
          // Saved to this world's server.properties (the source of truth).
          // Some keys apply live via RCON; the rest take effect on restart.
          input.dataset.saved = input.value;
          b.textContent = resp.applied ? 'Saved ✓' : 'Saved — restart to apply';
          setTimeout(() => { if (input.value === input.dataset.saved) b.hidden = true; b.textContent = 'Save'; }, 2500);
        }
      });
    });
  }

  // ------------------------------------------------------------------
  // Backups tab
  // ------------------------------------------------------------------
  // ------------------------------------------------------------------
  // Worlds (switchable server profiles, new in 1.3.0)
  // ------------------------------------------------------------------
  // The world's own size (world, nether and end) is the figure the Backups
  // tab shows too; the whole folder, server and plugins included, is said
  // under it as what it is (#1982).
  const sizeCell = (w) => (w.world_bytes == null
    ? `${fmtSize(w.size_bytes)}<span class="muted world-played">with the server and its plugins</span>`
    : `World ${fmtSize(w.world_bytes)}<span class="muted world-played">${fmtSize(w.size_bytes)} with the server and its plugins</span>`);

  async function loadWorlds() {
    const data = await api('api/worlds');
    const tbody = document.querySelector('#worlds-table tbody');
    tbody.innerHTML = '';
    (data.worlds || []).forEach((w) => {
      const tr = document.createElement('tr');
      const activeBadge = w.active
        ? '<span class="world-active">Active</span>'
        : '';
      // Surface each world's per-world gameplay settings so the user can see
      // at a glance that switching loads THAT world's mode — not whatever
      // they last edited on a different world. This is the "settings don't
      // appear to move with me" UX hint.
      // Each value says what it is: the game mode, the difficulty and the
      // world type are all "normal"-ish words, and bare they read as a stutter.
      const s = w.settings || {};
      const cap = (v) => { const t = String(v).replace(/^minecraft:/, '').replace(/_/g, ' '); return t.charAt(0).toUpperCase() + t.slice(1); };
      const meta = [
        s.gamemode ? cap(s.gamemode) : '',
        s.difficulty ? `${cap(s.difficulty)} difficulty` : '',
        s['level-type'] ? `${cap(s['level-type'])} world` : '',
        s['white-list'] === 'true' ? 'Whitelist on' : '',
        s['online-mode'] === 'false' ? 'Offline mode' : '',
      ].filter(Boolean);
      // When someone was last on in it (#1815), from its players' data, the
      // date the Players tab gives as "Last on", not the autosave's (#2071);
      // a world nobody has joined says so.
      const played = w.last_played
        ? `Last played ${shortDate(w.last_played)}`
        : 'Not played yet';
      const settingsCell = `${meta.length
        ? `<span class="world-settings">${esc(meta.join(' · '))}</span>`
        : '<span class="muted">(no settings yet)</span>'}<span class="muted world-played">${esc(played)}</span>`;
      // Every card has the same button row (#1815): Switch to, Rename and
      // Download, and Delete only inside "…", which asks before anything is
      // deleted. The running world has its Active badge instead of a Switch
      // to it cannot use, cannot be deleted, and its menu says why.
      const nm = esc(w.name);
      const switchBtn = w.active
        ? ''
        : `<button class="btn btn-primary" type="button" data-switch="${nm}">Switch to</button>`;
      const exportBtn = `<a class="btn btn-ghost" href="api/worlds/${encodeURIComponent(w.name)}/export" download title="Download this world's save as a .zip for sharing or off-host backup">Download</a>`;
      const renameBtn = `<button class="btn btn-ghost" type="button" data-rename="${nm}" data-active="${w.active ? '1' : ''}" title="Give this world a new name">Rename</button>`;
      const menu = `<details class="row-menu"><summary class="btn btn-ghost" aria-label="More for ${nm}" title="More">…</summary>
        <div class="row-menu-list" role="menu">${w.active
          ? '<button class="btn btn-ghost" type="button" disabled>Delete…</button><p class="muted row-menu-why">Switch to another world to delete this one.</p>'
          : `<button class="btn btn-ghost row-menu-danger" type="button" data-delete="${nm}">Delete…</button>`}</div></details>`;
      const actions = `<div class="world-actions${w.active ? ' is-active' : ''}">${switchBtn}${renameBtn}${exportBtn}${menu}</div>`;
      const curatedBadge = w.curated
        ? ` <span class="curated-badge" title="Installed from the Featured Worlds catalog">${esc(w.curated.name || w.curated.id)}${w.curated.version ? ' v' + esc(w.curated.version) : ''}</span>`
        : '';
      tr.innerHTML = `
        <td><code>${esc(w.name)}</code>${curatedBadge}</td>
        <td>${sizeCell(w)}</td>
        <td>${settingsCell}</td>
        <td>${activeBadge}</td>
        <td>${actions}</td>
      `;
      tbody.appendChild(tr);
    });
    tbody.querySelectorAll('button[data-switch]').forEach((b) => {
      b.addEventListener('click', async () => {
        const name = b.dataset.switch;
        if (!confirm(`Switch active world to "${name}"? The add-on will restart itself to load it — this panel is unreachable for ~30s while it comes back.`)) return;
        // The switch endpoint already restarts the whole add-on via the
        // Supervisor (which re-points the world symlink). Do NOT also fire an
        // RCON restart here — that races against the container teardown and
        // was part of why switching felt broken.
        const resp = await api(`api/worlds/${encodeURIComponent(name)}/switch`, { method: 'POST' });
        alert(resp.message || resp.warning || resp.error || 'unknown error');
        loadWorlds();
      });
    });
    tbody.querySelectorAll('button[data-rename]').forEach((b) => {
      b.addEventListener('click', async () => {
        const name = b.dataset.rename;
        const next = (prompt(`New name for "${name}" (letters, digits, _ and -, up to 32):`, name) || '').trim();
        if (!next || next === name) return;
        if (b.dataset.active && !confirm(`"${name}" is the running world. The server will stop, the world will be renamed to "${next}" and the add-on will restart (the panel is unreachable for ~30s). Continue?`)) return;
        const resp = await api(`api/worlds/${encodeURIComponent(name)}/rename`, {
          method: 'POST', body: JSON.stringify({ new_name: next }),
        });
        alert(resp.message || resp.warning || resp.error || 'unknown error');
        loadWorlds();
      });
    });
    tbody.querySelectorAll('button[data-delete]').forEach((b) => {
      b.addEventListener('click', async () => {
        const name = b.dataset.delete;
        b.closest('details')?.removeAttribute('open');
        const ok = await askConfirm({
          title: `Delete the world ${name}?`,
          body: ['Its world files, plugins and backup history are removed for good. This cannot be undone.'],
          ok: `Delete ${name}`,
        });
        if (!ok) return;
        const resp = await api(`api/worlds/${encodeURIComponent(name)}`, { method: 'DELETE' });
        if (resp.error) alert(resp.error);
        loadWorlds();
      });
    });
  }

  // ------------------------------------------------------------------
  // Featured worlds (curated one-click installs, e.g. Drehmal) — new in 1.14.0
  // ------------------------------------------------------------------
  let curatedPollTimer = null;

  async function loadCuratedWorlds() {
    const root = $('#curated-list');
    if (!root) return;
    let data;
    try {
      data = await api('api/curated-worlds');
    } catch (e) {
      root.innerHTML = '<p class="muted">Could not load the featured-worlds catalog.</p>';
      return;
    }
    const inst = data.install || {};
    const running = inst.status === 'running';
    root.innerHTML = '';
    (data.worlds || []).forEach((w) => {
      const card = document.createElement('div');
      card.className = 'curated-card';
      const installed = w.installed_as;
      const busyThis = running && inst.id === w.id;
      const btn = installed
        ? `<span class="curated-installed">✓ Installed as <code>${esc(installed)}</code> — switch to it in the table above</span>`
        : `<button class="btn btn-primary" data-curated-install="${esc(w.id)}" ${running ? 'disabled' : ''}>${busyThis ? 'Installing…' : 'Install'}</button>`;
      card.innerHTML = `
        <div class="curated-head">
          <strong>${esc(w.name)}</strong>
          ${w.version ? `<span class="muted">v${esc(w.version)}</span>` : ''}
          ${w.minecraft_version ? `<span class="curated-pill">${esc(w.server_type)} ${esc(w.minecraft_version)}</span>` : ''}
          ${w.size_estimate_mb ? `<span class="curated-pill">~${Math.round(w.size_estimate_mb / 1024 * 10) / 10} GB</span>` : ''}
        </div>
        ${w.tagline ? `<div class="curated-tagline">${esc(w.tagline)}</div>` : ''}
        ${w.description ? `<p class="muted">${esc(w.description)}</p>` : ''}
        ${w.notes ? `<p class="muted curated-notes">${esc(w.notes)}</p>` : ''}
        ${w.homepage ? `<p class="muted"><a href="${esc(w.homepage)}" target="_blank" rel="noopener">${esc(w.homepage)}</a></p>` : ''}
        <div class="curated-actions">${btn}</div>
      `;
      root.appendChild(card);
    });

    // Progress / log box while an install is running (or just finished).
    const box = $('#curated-progress');
    if (box) {
      if (inst.status === 'idle') {
        box.hidden = true;
      } else {
        box.hidden = false;
        const tail = (inst.log || []).slice(-12).map(esc).join('\n');
        box.innerHTML =
          `<div class="curated-status curated-status-${esc(inst.status)}">` +
          (inst.status === 'running' ? '⏳ ' : inst.status === 'done' ? '✓ ' : '✗ ') +
          esc(inst.message || inst.status) + '</div>' +
          (tail ? `<pre class="reply">${tail}</pre>` : '') +
          (inst.error ? `<div class="curated-status curated-status-error">${esc(inst.error)}</div>` : '');
      }
    }

    root.querySelectorAll('button[data-curated-install]').forEach((b) => {
      b.addEventListener('click', async () => {
        const id = b.dataset.curatedInstall;
        const { name } = data.worlds.find((w) => w.id === id);
        if (!confirm(`Install ${name}? The world and its resource pack are downloaded, which can take several minutes and a lot of disk space. Your world stays as it is until you switch.`)) return;
        const resp = await api(`api/curated-worlds/${encodeURIComponent(id)}/install`, { method: 'POST', body: JSON.stringify({}) });
        if (resp.error) { alert(resp.error); }
        loadCuratedWorlds();
        startCuratedPolling();
      });
    });

    // Keep polling while an install is in flight; stop once it settles.
    if (running) {
      startCuratedPolling();
    } else if (curatedPollTimer) {
      clearInterval(curatedPollTimer);
      curatedPollTimer = null;
      if (inst.status === 'done') loadWorlds();  // surface the new world above
    }
  }

  function startCuratedPolling() {
    if (curatedPollTimer) return;
    curatedPollTimer = setInterval(loadCuratedWorlds, 2500);
  }

  // ------------------------------------------------------------------
  // New-world wizard (1.13.0) — opened from the Worlds-tab Create button.
  // Same shape as the first-run wizard but only covers per-world settings
  // (no EULA / server type / plugins / memory). 5 steps: name+seed,
  // gameplay, rules, players & access, review.
  // ------------------------------------------------------------------
  const newworldRoot = $('#newworld-wizard');
  if (newworldRoot) {
    const steps = Array.from(document.querySelectorAll('.setup-step[data-newworld-step]'));
    const total = steps.length;
    $('#newworld-step-total').textContent = String(total);
    let current = 1;

    const nwBtn = {
      back: $('#newworld-back'),
      next: $('#newworld-next'),
      submit: $('#newworld-submit'),
      cancel: $('#newworld-cancel'),
      status: $('#newworld-status'),
    };
    const nwRadio = (name, fallback) =>
      document.querySelector(`input[name="${name}"]:checked`)?.value || fallback;

    function nwShow(n) {
      current = Math.max(1, Math.min(total, n));
      steps.forEach((el) => { el.hidden = Number(el.dataset.newworldStep) !== current; });
      $('#newworld-step-num').textContent = String(current);
      $('#newworld-progress-fill').style.width = `${(current / total) * 100}%`;
      nwBtn.back.disabled = current === 1;
      nwBtn.next.hidden = current === total;
      nwBtn.submit.hidden = current !== total;
      nwBtn.status.textContent = '';
      if (current === total) nwRenderReview();
    }

    function nwValidate() {
      if (current === 1) {
        const name = $('#newworld-name').value.trim();
        if (!/^[A-Za-z0-9_-]{1,32}$/.test(name)) {
          return 'World name must be 1-32 letters, digits, _ or -.';
        }
      }
      if (current === 4) {
        const mp = Number($('#newworld-max-players').value);
        if (!Number.isInteger(mp) || mp < 1 || mp > 1000) return 'Max players must be between 1 and 1000.';
        const sp = Number($('#newworld-spawn-protection').value);
        if (!Number.isInteger(sp) || sp < 0 || sp > 10000) return 'Spawn protection must be between 0 and 10000.';
      }
      return null;
    }

    function nwCollect() {
      return {
        name: $('#newworld-name').value.trim(),
        seed: $('#newworld-seed').value.trim(),
        gamemode: nwRadio('newworld-gamemode', 'survival'),
        force_gamemode: $('#newworld-force-gamemode').checked,
        difficulty: nwRadio('newworld-difficulty', 'normal'),
        level_type: nwRadio('newworld-level-type', 'minecraft:normal'),
        pvp: $('#newworld-pvp').checked,
        hardcore: $('#newworld-hardcore').checked,
        max_players: Number($('#newworld-max-players').value) || 20,
        white_list: $('#newworld-whitelist').checked,
        spawn_protection: Number($('#newworld-spawn-protection').value || 16),
      };
    }

    function nwRenderReview() {
      const b = nwCollect();
      const rows = [
        ['Name', b.name],
        ['Seed', b.seed || '(random)'],
        ['Gamemode', `${b.gamemode}${b.force_gamemode ? ' (forced on every join)' : ''}${b.hardcore ? ' — HARDCORE' : ''}`],
        ['Difficulty', b.difficulty],
        ['Terrain', b.level_type.replace(/^minecraft:/, '')],
        ['PvP', b.pvp ? 'enabled' : 'disabled'],
        ['Max players', String(b.max_players)],
        ['Whitelist', b.white_list ? 'on — only listed players may join' : 'off (open)'],
        ['Spawn protection', `${b.spawn_protection} blocks`],
      ];
      $('#newworld-review').innerHTML = rows
        .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(String(v))}</dd>`).join('');
    }

    function nwClose() {
      newworldRoot.hidden = true;
      // Reset fields for next open.
      $('#newworld-name').value = '';
      $('#newworld-seed').value = '';
      $('#newworld-force-gamemode').checked = true;
      $('#newworld-pvp').checked = true;
      $('#newworld-hardcore').checked = false;
      $('#newworld-whitelist').checked = false;
      $('#newworld-max-players').value = '20';
      $('#newworld-spawn-protection').value = '16';
      document.querySelector('input[name="newworld-gamemode"][value="survival"]').checked = true;
      document.querySelector('input[name="newworld-difficulty"][value="normal"]').checked = true;
      document.querySelector('input[name="newworld-level-type"][value="minecraft:normal"]').checked = true;
      nwShow(1);
    }

    nwBtn.next.addEventListener('click', () => {
      const err = nwValidate();
      if (err) { nwBtn.status.textContent = err; return; }
      nwShow(current + 1);
    });
    nwBtn.back.addEventListener('click', () => nwShow(current - 1));
    nwBtn.cancel.addEventListener('click', nwClose);

    nwBtn.submit.addEventListener('click', async () => {
      const err = nwValidate();
      if (err) { nwBtn.status.textContent = err; return; }
      nwBtn.submit.disabled = true;
      nwBtn.back.disabled = true;
      nwBtn.status.textContent = 'Staging the world…';
      const body = nwCollect();
      const resp = await api('api/worlds', { method: 'POST', body: JSON.stringify(body) });
      nwBtn.submit.disabled = false;
      nwBtn.back.disabled = false;
      if (resp.error) {
        nwBtn.status.textContent = `Error: ${resp.error}`;
        return;
      }
      $('#world-reply').textContent =
        `Staged "${body.name}". Switch to it from the table above and the add-on will restart to boot it.`;
      nwClose();
      loadWorlds();
      // Offer to switch right away so the user doesn't end up editing the
      // OLD active world's settings under the impression they're tuning
      // the world they just created.
      if (confirm(`Switch to "${body.name}" now? The add-on will restart and the new world will boot.`)) {
        const sw = await api(`api/worlds/${encodeURIComponent(body.name)}/switch`, { method: 'POST' });
        alert(sw.message || sw.warning || sw.error || 'unknown error');
        loadWorlds();
      }
    });

    $('#btn-newworld').addEventListener('click', () => {
      newworldRoot.hidden = false;
      nwShow(1);
      // Focus the name field for keyboard-first users.
      setTimeout(() => $('#newworld-name').focus(), 50);
    });
  }

  async function loadBackups() {
    // The viewer's time zone, so a folded quiet stretch is one row per THEIR day.
    const data = await api(`api/backups?tz=${new Date().getTimezoneOffset()}`);
    const host = $('#backups-panel');
    const git = data.git || [];
    const arc = data.archives || [];

    // One short row per snapshot: when (local time) and what it is. The
    // commit's subject is "backup <UTC stamp>", which only repeats the time in
    // another zone; what it is comes from the kind the add-on writes beside it.
    // Every row is the same two parts (#1813): the time over what it holds
    // (the world's size and who was online, or that the snapshot did not
    // record them), and on the right its own Restore.
    // A backup someone asked for (and one taken before a world change or a
    // restore) says so in a tag beside its time and a bar down its edge,
    // from the kind the add-on writes into the commit; a scheduled one has
    // neither (1732).
    const TAGS = {
      manual: ['Manual', 'manual'],
      'before a world change': ['Before a world change', 'change'],
      'before a companion change': ['Before a companion change', 'change'],
      'before a restore': ['Before a restore', 'change'],
    };
    const tagOf = (kind) => TAGS[kind] || null;
    const snapText = (head, sub, tag) => `<div class="snap-text"><span class="snap-head"><strong>${esc(head)}</strong>${tag ? `<span class="snap-tag snap-tag-${tag[1]}">${esc(tag[0])}</span>` : ''}</span><span class="muted">${esc(sub)}</span></div>`;
    // Every Restore names the time it goes back to (#1459), so a button is
    // never read as belonging to the row above or below it.
    const row = (ts, sub, ref, short, tag, alone) => `
      <li class="snap${tag ? ` snap-${tag[1]}` : ''}">
        ${snapText(short ? clockText(ts) : fmtWhen(ts), sub, tag)}
        <button class="btn btn-ghost snap-restore" data-restore="${esc(ref)}" data-when="${esc(fmtWhen(ts))}" data-clock="${esc(clockText(ts))}"${alone ? ' data-alone="1"' : ''}>Restore ${esc(clockText(ts))}</button>
      </li>`;
    // What a snapshot holds, as far as it recorded it; never a guess.
    const whoOf = (c) => {
      if (Array.isArray(c.online)) return c.online.length ? `${c.online.join(', ')} online` : 'Nobody online';
      if (c.players) return `${c.players} online, names not recorded`;
      if (c.players === 0) return 'Nobody online';
      return null;
    };
    const holds = (size, who) => {
      if (size == null && who == null) return 'Size and who was online not recorded';
      return [size == null ? 'Size not recorded' : `World ${fmtSize(size)}`,
        who == null ? 'who was online not recorded' : who].join(' · ');
    };
    // One from before backups held settings, scripts and characters too.
    const worldOnly = (c) => (c.world_only ? ' · Only the world' : '');
    // A stretch with nobody on is one row a day (snapshots.py): it says
    // when the stretch began and how many snapshots it stands for (#1981),
    // and that nobody changed the world in it (#2360). Its Restore is the
    // newest of them, the world as the stretch left it.
    const span = (c) => `${c.around === 'after' ? 'Nobody on since the last play: the world is as they left it' : `Nobody on from ${clockText(c.folded_from)}: nobody changed the world`} · ${plural(c.folded + 1, 'snapshot')} in one row`;
    const gitSub = (c) => {
      if (c.folded) return [span(c), c.size == null ? '' : `World ${fmtSize(c.size)}`].filter(Boolean).join(' · ') + worldOnly(c);
      return holds(c.size, whoOf(c)) + worldOnly(c);
    };
    // Play stands out: a snapshot taken while somebody was on, and the ones
    // just before and after a stretch of play, carry a tag and a bar.
    const AROUND = { before: ['Before playing', 'around'], after: ['After playing', 'around'] };
    const gitTag = (c) => tagOf(c.kind) || (c.players ? ['Playing', 'play'] : AROUND[c.around] || null);
    const rows = (items) => items.map((c) => row(c.ts, gitSub(c), c.sha, true, gitTag(c), c.world_only)).join('');
    const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? '' : 's'}`;
    // How many there are and how far back they go, above the list.
    const countLine = (items, word, capped) => (items.length
      ? `<p class="muted snap-count">${esc(`${capped ? `The newest ${plural(items.length, word)}` : plural(items.length, word)} · oldest ${shortDate(items[items.length - 1].ts)}`)}</p>`
      : '');
    const renderGit = () => {
      if (!git.length) return '<p class="muted">No snapshots yet.</p>';
      // Grouped by day, newest first: the newest day is open, older days are
      // folded, and a day somebody played names who.
      const days = new Map();
      git.forEach((c) => {
        const d = `${weekday(c.ts)} ${shortDate(c.ts)}`;
        if (!days.has(d)) days.set(d, []);
        days.get(d).push(c);
      });
      const total = data.git_total || git.length;
      const oldest = data.git_oldest || git[git.length - 1].ts;
      const head = `<p class="muted snap-count">${esc(`${data.git_capped ? `The newest ${plural(total, 'snapshot')}` : plural(total, 'snapshot')} back to ${shortDate(oldest)}${data.git_bytes ? `, ${fmtSize(data.git_bytes)} on disk` : ''}. Older ones are thinned to one a day, and after 30 days to one a week.`)}</p>`;
      // Who played: the names snapshots recorded, and every join or leave
      // the world's journal recorded that day (#2361), which an hourly
      // snapshot can miss.
      const plays = (data.plays || []).filter((p) => p && typeof p.t === 'number');
      const playedIn = (from, to) => plays.filter((p) => p.t >= from && p.t < to).map((p) => p.player);
      const dayStart = (ts) => { const t = new Date(ts * 1000); t.setHours(0, 0, 0, 0); return t.getTime() / 1000; };
      const nextDay = (start) => { const t = new Date(start * 1000); t.setDate(t.getDate() + 1); return t.getTime() / 1000; };
      const players = (items) => {
        const names = new Set();
        items.forEach((c) => (Array.isArray(c.online) ? c.online : []).forEach((n) => names.add(n)));
        const start = dayStart(items[0].ts);
        playedIn(start, nextDay(start)).forEach((n) => names.add(n));
        if (names.size) return ` · played: ${[...names].join(', ')}`;
        return items.some((c) => c.players) ? ' · played' : '';
      };
      const count = (items) => items.reduce((n, c) => n + 1 + (c.folded || 0), 0);
      // Days between two listed days have no snapshot (#2277): after 30 days
      // one a week is kept, the backup skips an hour when the world did not
      // change, and none is made while the server is off. Said once, where
      // they would be, so a day is never silently missing. Whether anybody
      // played in them is the journal's joins and leaves, never the missing
      // snapshots (#2361), and before the journal began nobody can say.
      const noon = (ts) => { const t = new Date(ts * 1000); t.setHours(12, 0, 0, 0); return t; };
      const gapDay = (t) => weekdayDate(t.getTime() / 1000);
      const gap = (newer, older) => {
        const from = noon(older.ts);
        from.setDate(from.getDate() + 1);
        const to = noon(newer.ts);
        to.setDate(to.getDate() - 1);
        if (from > to) return '';
        const span = from.toDateString() === to.toDateString() ? gapDay(from) : `${gapDay(from)} – ${gapDay(to)}`;
        const end = new Date(to); end.setHours(0, 0, 0, 0); end.setDate(end.getDate() + 1);
        const start = new Date(from); start.setHours(0, 0, 0, 0);
        const who = [...new Set(playedIn(start.getTime() / 1000, end.getTime() / 1000))];
        if (who.length) {
          return `<p class="snap-gap muted"><strong>${esc(span)}</strong> · no snapshots, but ${esc(listNames(who))} played. What they did is not in the day below, so restoring it loses that play.</p>`;
        }
        if (start.getTime() / 1000 < (data.plays_from ?? 0)) {
          return `<p class="snap-gap muted"><strong>${esc(span)}</strong> · no snapshots. Whether anybody played is not known.</p>`;
        }
        return `<p class="snap-gap muted"><strong>${esc(span)}</strong> · no snapshots. Nobody played, so restoring the day below brings back the world as it was.</p>`;
      };
      const list = [...days];
      return head
        + list.map(([d, items], i) => (i ? gap(list[i - 1][1][list[i - 1][1].length - 1], items[0]) : '')
          + `<details class="snap-day"${i === 0 ? ' open' : ''}><summary class="fold">${chevron}<span>${esc(d)} <span class="muted">· ${esc(plural(count(items), 'snapshot'))}${esc(players(items))}</span></span></summary><ul class="snap-list">${rows(items)}</ul></details>`).join('');
    };

    const renderArchives = () => {
      if (!arc.length) return '<p class="muted">No archive backups yet.</p>';
      return `${countLine(arc, 'archive', false)}<ul class="snap-list">${arc.map((a) => row(a.ts, `Archive ${fmtSize(a.size)} · who was online not recorded${worldOnly(a)}`, a.name, false, null, a.world_only)).join('')}</ul>`;
    };

    host.innerHTML = `
      <section class="sec"><h2>Snapshots</h2>${renderGit()}</section>
      <section class="sec"><h2>Archives</h2>${renderArchives()}</section>
    `;
    host.querySelectorAll('button[data-restore]').forEach((b) => {
      b.addEventListener('click', async () => {
        const ref = b.dataset.restore;
        const ok = await askConfirm({
          title: `Go back to ${b.dataset.when}?`,
          body: [
            `The world goes back to how it was at ${b.dataset.when}, the nether and the end too.`,
            b.dataset.alone
              ? 'This backup holds only the world, so plugin settings, scripts, characters and the build log stay as they are now.'
              : 'Plugin settings, scripts, characters and the build log go back with it.',
            'What is there now is saved as a backup first, so you can come back to it from this list.',
            'The server restarts to load it. Players are disconnected while it does.',
          ],
          ok: `Restore ${b.dataset.clock}`,
        });
        if (!ok) return;
        b.disabled = true;
        b.textContent = 'Saving, then restoring…';
        const data = await api(`api/restore/${encodeURIComponent(ref)}`, { method: 'POST' });
        alert(data.ok
          ? `The world as it was is saved as a backup, and the world is going back to ${b.dataset.when}. The server is restarting.`
          : `Nothing was restored:\n${data.error || data.output || 'the restore did not finish.'}`);
        loadBackups();
      });
    });
  }

  // ------------------------------------------------------------------
  // First-run setup wizard (1.11.0 — multi-step)
  // ------------------------------------------------------------------
  // The wizard is a stateful 9-step walkthrough. Each step is a
  // `<section class="setup-step" data-step="N">` element; we toggle the
  // `hidden` attribute to swap between them. Step 6 fetches a hardware
  // recommendation + draws the perf preview, step 7 hides the plugin
  // list for non-Bukkit server types, and step 9 renders a review
  // summary built from the same body
  // that gets POSTed to /api/setup.
  const wizardRoot = $('#setup-wizard');
  if (wizardRoot) {
    // Scoped to this wizard: the new-world wizard's steps are .setup-step too.
    const steps = Array.from(wizardRoot.querySelectorAll('.setup-step[data-step]'));
    const totalSteps = steps.length;
    $('#setup-step-total').textContent = String(totalSteps);
    let current = 1;
    let recommendation = null;

    const $$btn = {
      back: $('#setup-back'),
      next: $('#setup-next'),
      submit: $('#setup-submit'),
      status: $('#setup-status'),
    };

    const isBukkit = () => ['paper', 'purpur', 'folia'].includes(serverType());
    const serverType = () => document.querySelector('input[name="setup-server-type"]:checked')?.value || 'paper';
    const audience = () => document.querySelector('input[name="setup-audience"]:checked')?.value || 'online';
    const radio = (name, fallback) => document.querySelector(`input[name="${name}"]:checked`)?.value || fallback;

    function showStep(n) {
      current = Math.max(1, Math.min(totalSteps, n));
      steps.forEach((el) => {
        el.hidden = Number(el.dataset.step) !== current;
      });
      $('#setup-step-num').textContent = String(current);
      $('#setup-progress-fill').style.width = `${(current / totalSteps) * 100}%`;
      $$btn.back.disabled = current === 1;
      $$btn.next.hidden = current === totalSteps;
      $$btn.submit.hidden = current !== totalSteps;
      $$btn.status.textContent = '';

      // Step-entry hooks. Step numbers track the data-step values in
      // index.html: 1 EULA, 2 server software, 3 connectivity, 4 world
      // basics, 5 players & access, 6 performance, 7 plugins,
      // 8 maintenance, 9 review.
      if (current === 6 && !recommendation) loadRecommendation();
      if (current === 6) renderPerfPreview();
      if (current === 7) updatePluginsVisibility();
      if (current === totalSteps) renderReview();
    }

    function validateStep() {
      if (current === 1 && !$('#setup-eula').checked) {
        return 'Please tick the EULA box to continue.';
      }
      if (current === 4) {
        const name = $('#setup-world-name').value.trim();
        if (!/^[A-Za-z0-9_-]{1,32}$/.test(name)) {
          return 'World name must be 1-32 letters, digits, _ or -.';
        }
      }
      if (current === 5) {
        const maxP = Number($('#setup-max-players').value);
        if (!Number.isInteger(maxP) || maxP < 1 || maxP > 1000) {
          return 'Max players must be between 1 and 1000.';
        }
        const sp = Number($('#setup-spawn-protection').value);
        if (!Number.isInteger(sp) || sp < 0 || sp > 10000) {
          return 'Spawn protection must be between 0 and 10000.';
        }
      }
      if (current === 6 && radio('setup-perf') === 'manual') {
        const mem = Number($('#setup-memory').value);
        if (!Number.isInteger(mem) || mem < 512 || mem > 65536) {
          return 'Memory must be a whole number between 512 and 65536.';
        }
      }
      if (current === 8) {
        const iv = Number($('#setup-backup-interval').value);
        if (!Number.isInteger(iv) || iv < 5 || iv > 1440) {
          return 'Backup interval must be 5-1440 minutes.';
        }
        const keep = Number($('#setup-backup-keep').value);
        if (!Number.isInteger(keep) || keep < 1 || keep > 500) {
          return 'Backup keep count must be 1-500.';
        }
      }
      return null;
    }

    // Performance preview: capacity estimate + sanity warnings, recomputed
    // every time step 6 is shown or the perf inputs change. Heuristic but
    // grounded — the numbers come from running real Paper servers and
    // observing where TPS starts dropping.
    function renderPerfPreview() {
      const host = document.querySelector('input[name="setup-perf"]:checked')?.value || 'auto';
      let mem, view, sim;
      if (host === 'auto' && recommendation) {
        mem = recommendation.memory_mb;
        view = recommendation.view_distance;
        sim = recommendation.simulation_distance;
      } else {
        mem = Number($('#setup-memory').value) || 2048;
        view = Number($('#setup-view').value) || 10;
        sim = Number($('#setup-sim').value) || 10;
      }
      // Heuristic capacity range. Players-per-MB scales linearly; sim
      // distance squared-ish penalty because tick cost grows with the
      // number of ticked chunks per player.
      const base = mem / 480;
      const simPenalty = Math.max(1, Math.pow(sim / 10, 1.6));
      const center = Math.max(1, Math.round(base / simPenalty));
      const low = Math.max(1, Math.round(center * 0.6));
      const high = Math.round(center * 1.4);

      const warnings = [];
      if (sim > view) warnings.push(
        `Your simulation-distance (${sim}) exceeds view-distance (${view}). ` +
        `Minecraft caps the effective sim-distance at the view-distance, so the higher value is wasted CPU. Lower sim-distance or raise view-distance.`
      );
      if (recommendation && recommendation.host_total_mb && mem > Math.max(1024, recommendation.room_mb)) warnings.push(
        `${mem} MB is more than fits beside Home Assistant and everything else that runs here. ` +
        `Use ${recommendation.memory_mb} MB or less.`
      );
      if (sim >= 16) warnings.push(
        `simulation-distance ≥ 16 is heavy — expect TPS dips on anything but a top-tier host with few players.`
      );
      if (mem < 1024) warnings.push(
        `Heap under 1 GB is uncomfortable for modern Paper; expect frequent GC pauses. Bump to at least 1024 MB.`
      );

      const html =
        `<div class="setup-preview-row"><strong>Expected capacity</strong>: <span class="setup-preview-emph">${low}–${high} players</span> ` +
        `<span class="muted">(comfortable; assumes mostly-survival gameplay with a few plugins)</span></div>` +
        (warnings.length
          ? '<ul class="setup-preview-warn">' + warnings.map((w) => `<li>${esc(w)}</li>`).join('') + '</ul>'
          : '<p class="setup-preview-ok">No warnings — this looks like a healthy combination.</p>');
      $('#setup-perf-preview').innerHTML = html;
    }
    // Keep the preview live as the user edits manual values.
    ['#setup-memory', '#setup-view', '#setup-sim'].forEach((sel) => {
      const el = $(sel); if (el) el.addEventListener('input', renderPerfPreview);
    });

    async function loadRecommendation() {
      const summary = $('#setup-rec-summary');
      summary.textContent = 'Detecting host hardware…';
      try {
        recommendation = await api('api/recommend');
        if (!recommendation || !recommendation.memory_mb) throw new Error('no recommendation');
        summary.innerHTML =
          `<strong>Detected:</strong> ${recommendation.host_total_mb} MB RAM, ${recommendation.cpu_count} CPU(s). ` +
          `<strong>Recommended:</strong> memory ${recommendation.memory_mb} MB, view-distance ${recommendation.view_distance}, ` +
          `simulation-distance ${recommendation.simulation_distance}. ${esc(recommendation.rationale.memory)}`;
        $('#setup-memory').value = recommendation.memory_mb;
        $('#setup-view').value = recommendation.view_distance;
        $('#setup-sim').value = recommendation.simulation_distance;
      } catch {
        summary.textContent = 'Could not detect host hardware; defaulting to 2048 MB heap. You can adjust manually.';
      }
    }

    function updatePluginsVisibility() {
      const note = $('#setup-plugins-note');
      const grid = $('#setup-plugins-grid');
      if (isBukkit()) {
        note.textContent = `Plugins install into the active world's plugins/ folder on every boot.`;
        grid.hidden = false;
      } else {
        note.textContent = `Your chosen server (${serverType()}) doesn't load Bukkit plugins — this step is a no-op for you.`;
        grid.hidden = true;
      }
    }

    document.querySelectorAll('input[name="setup-perf"]').forEach((el) => {
      el.addEventListener('change', () => {
        $('#setup-perf-manual').hidden = radio('setup-perf') !== 'manual';
      });
    });

    function collect() {
      const body = {
        eula: true,
        server_type: serverType(),
        online_mode: audience() === 'online',
        enable_bedrock_support: radio('setup-bedrock', 'on') === 'on',
        active_world: $('#setup-world-name').value.trim(),
        gamemode: radio('setup-gamemode', 'survival'),
        force_gamemode: $('#setup-force-gamemode').checked,
        difficulty: radio('setup-difficulty', 'normal'),
        level_type: radio('setup-level-type', 'minecraft:normal'),
        level_seed: $('#setup-seed').value.trim(),
        pvp: $('#setup-pvp').checked,
        hardcore: $('#setup-hardcore').checked,
        max_players: Number($('#setup-max-players').value) || 20,
        white_list: $('#setup-whitelist').checked,
        spawn_protection: Number($('#setup-spawn-protection').value || 16),
        backup_interval_minutes: Number($('#setup-backup-interval').value) || 60,
        backup_keep_count: Number($('#setup-backup-keep').value) || 48,
      };
      if ($('#setup-nightly-restart').checked) {
        // Cron expression — 4 AM daily. Documented in config.yaml.
        body.auto_restart_schedule = '0 4 * * *';
      }
      const perf = radio('setup-perf', 'auto');
      if (perf === 'auto' && recommendation) {
        body.memory_mb = recommendation.memory_mb;
        body.view_distance = recommendation.view_distance;
        body.simulation_distance = recommendation.simulation_distance;
      } else if (perf === 'manual') {
        body.memory_mb = Number($('#setup-memory').value);
        body.view_distance = Number($('#setup-view').value);
        body.simulation_distance = Number($('#setup-sim').value);
      }
      if (isBukkit()) {
        document.querySelectorAll('#setup-plugins-grid input[data-plugin]').forEach((cb) => {
          body[cb.dataset.plugin] = cb.checked;
        });
      }
      return body;
    }

    function renderReview() {
      const b = collect();
      const dl = $('#setup-review');
      const rows = [
        ['Server software', b.server_type],
        ['Mode', b.online_mode ? 'Online (Mojang auth)' : 'Offline / LAN'],
        ['Bedrock cross-play', b.enable_bedrock_support ? 'enabled (Geyser + Floodgate)' : 'disabled'],
        ['World name', b.active_world],
        ['Gamemode', `${b.gamemode}${b.force_gamemode ? ' (forced on every join)' : ''}${b.hardcore ? ' — HARDCORE' : ''}`],
        ['Difficulty', b.difficulty],
        ['Terrain', b.level_type.replace(/^minecraft:/, '')],
        ['Seed', b.level_seed || '(random)'],
        ['PVP', b.pvp ? 'enabled' : 'disabled'],
        ['Max players', String(b.max_players)],
        ['Whitelist', b.white_list ? 'on — only listed players may join' : 'off (open)'],
        ['Spawn protection', `${b.spawn_protection} blocks`],
      ];
      if (b.memory_mb) {
        rows.push(['Memory', `${b.memory_mb} MB`]);
        rows.push(['View / sim distance', `${b.view_distance} / ${b.simulation_distance}`]);
      }
      rows.push(['Backups', `every ${b.backup_interval_minutes} min, keep ${b.backup_keep_count}`]);
      if (b.auto_restart_schedule) rows.push(['Nightly restart', `${b.auto_restart_schedule} (4 AM)`]);
      if (isBukkit()) {
        const plugins = Object.entries(b)
          .filter(([k, v]) => k.startsWith('install_') && v)
          .map(([k]) => k.replace(/^install_/, ''));
        rows.push(['Plugins', plugins.length ? plugins.join(', ') : '(none)']);
      }
      dl.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(String(v))}</dd>`).join('');
    }

    $$btn.next.addEventListener('click', () => {
      const err = validateStep();
      if (err) { $$btn.status.textContent = err; return; }
      showStep(current + 1);
    });
    $$btn.back.addEventListener('click', () => showStep(current - 1));

    $$btn.submit.addEventListener('click', async () => {
      const err = validateStep();
      if (err) { $$btn.status.textContent = err; return; }
      $$btn.submit.disabled = true;
      $$btn.back.disabled = true;
      $$btn.status.textContent = 'Saving and restarting the add-on…';
      const resp = await api('api/setup', {
        method: 'POST',
        body: JSON.stringify(collect()),
      });
      if (resp.error) {
        $$btn.status.textContent = `Error: ${resp.error}`;
        $$btn.submit.disabled = false;
        $$btn.back.disabled = current === 1;
        return;
      }
      $$btn.status.textContent = resp.message || 'Restarting — the panel will be unreachable for ~30s.';
      // The Supervisor tears us down on restart; nothing more to do here.
    });

    showStep(1);
  }

  // ------------------------------------------------------------------
  // Crash banner — surfaces the last few error lines when the JVM
  // exited unexpectedly. Dismissal is "until the signature changes" so
  // a fresh crash brings the banner back.
  // ------------------------------------------------------------------
  let lastCrashSig = null;
  let crashDismissed = false;
  $('#crash-dismiss')?.addEventListener('click', () => {
    crashDismissed = true;
    $('#crash-banner').hidden = true;
  });
  function renderCrashBanner(crash) {
    const banner = $('#crash-banner');
    if (!banner) return;
    if (!crash || !crash.excerpt || !crash.excerpt.length) {
      banner.hidden = true;
      lastCrashSig = null;
      crashDismissed = false;
      return;
    }
    const sig = `${crash.log_size}:${crash.excerpt[crash.excerpt.length - 1]}`;
    if (sig !== lastCrashSig) {
      crashDismissed = false;
      lastCrashSig = sig;
    }
    if (crashDismissed) return;
    $('#crash-excerpt').textContent = crash.excerpt.join('\n');
    $('#crash-summary').textContent =
      `Showing the last ${crash.excerpt.length} interesting log lines.`;
    banner.hidden = false;
  }

  // ------------------------------------------------------------------
  // World import
  // ------------------------------------------------------------------
  $('#f-world-import')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = $('#world-import-name').value.trim();
    const file = $('#world-import-file').files[0];
    if (!name || !file) return;
    const reply = $('#world-import-reply');
    reply.textContent = `Uploading ${file.name} (${fmtSize(file.size)})…`;
    const fd = new FormData();
    fd.append('name', name);
    fd.append('file', file);
    const resp = await fetch('api/worlds/import', { method: 'POST', body: fd, credentials: 'same-origin' }).catch(() => null);
    const out = await uploadAnswer(resp);
    if (out.ok) {
      reply.textContent = out.message || `Imported '${name}'.`;
      $('#world-import-name').value = '';
      $('#world-import-file').value = '';
      loadWorlds();
    } else {
      reply.textContent = `Import failed: ${out.error}`;
    }
  });

  // ------------------------------------------------------------------
  // Add-ons: one screen for everything in this world. The list at the top
  // is read off the world's folders (plugins, mods, data packs, resource
  // packs) so it holds what was added by hand too; every row says whether
  // it is working or waiting on a restart, and the banner above it says
  // what a restart would finish. The browser below adds more.
  // ------------------------------------------------------------------
  // updates: per project id, whether Modrinth has a newer build (null until
  // asked; asked when the pane opens, never on the 5-second refresh).
  const addonState = { kind: 'all', q: '', offset: 0, info: null, world: null, restarting: false, updates: null, updatesError: '', closed: new Set(), moreOpen: new Set() };
  // A conflicting pair the owner chose to keep (#1812): this browser's
  // memory, keyed by the two names; a browser that keeps none asks again.
  const KEPT_PAIRS = 'bruh-minecraft.conflicts.kept';
  const keptPairs = () => { try { return new Set(JSON.parse(localStorage.getItem(KEPT_PAIRS) || '[]')); } catch { return new Set(); } };
  const keepPair = (key) => {
    const all = keptPairs();
    all.add(key);
    try { localStorage.setItem(KEPT_PAIRS, JSON.stringify([...all])); } catch { /* private window */ }
  };
  const pairKey = (c) => `${c.remove}|${c.keep}`;
  // Kept, whichever of the two the notice would turn off now.
  const pairKept = (c) => [pairKey(c), `${c.keep}|${c.remove}`].some((k) => keptPairs().has(k));
  // What has been picked for "Add all to world", across searches and kinds:
  // key `${kind}:${id}` -> { id, kind, title }.
  const addonPicked = new Map();
  const pickKey = (item) => `${item.kind}:${item.id}`;
  const KIND_HEADINGS = { plugin: 'Plugins', mod: 'Server mods', datapack: 'Data packs', resourcepack: 'Resource packs' };
  // Who put it here, from the records (addons.py): the browser's own, the
  // add-on's (its plugin, its companion pack), or a pack whose record names
  // who made it (scripts written through Home Assistant, a pack's own marker).
  // With no record at all it came from outside the panel: that is all it says.
  const SOURCE_TEXT = {
    browser: 'Added from the browser',
    manual: 'Added outside the panel',
  };
  const sourceText = (item) => {
    if (item.made_by) return `Made by ${item.made_by}`;
    if (item.source === 'scripts') return 'Written through Home Assistant';
    return SOURCE_TEXT[item.source] || '';
  };

  const fmtCount = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n));

  // A compact mark for the kind, for the items that have no art of their own.
  const svg = (d) => `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const KIND_ICON = {
    plugin: svg('<path d="M9 3v5M15 3v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v3"/>'),
    mod: svg('<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>'),
    datapack: svg('<path d="M12 3l8 4-8 4-8-4zM4 12l8 4 8-4M4 16.5l8 4 8-4"/>'),
    resourcepack: svg('<rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="M4 17l5-4 4 3 3-2 4 3"/>'),
  };

  function iconHtml(item) {
    return item.icon
      ? `<img class="addon-icon" src="${esc(item.icon)}" alt="" loading="lazy" referrerpolicy="no-referrer" />`
      : `<div class="addon-icon addon-icon-kind" aria-hidden="true">${KIND_ICON[item.kind] || KIND_ICON.plugin}</div>`;
  }

  // --- the world list ---------------------------------------------------
  function worldRow(item) {
    const row = document.createElement('div');
    row.className = 'addon-row';
    const meta = [item.version, sourceText(item), item.runs,
      item.data_bytes ? `${fmtSize(item.data_bytes)} of data` : ''];
    if (item.required_by) meta.push(`needed by ${item.required_by}`);
    const actions = [];
    if (item.status === 'unused') {
      actions.push(`<button class="btn btn-primary" data-world-use="${esc(item.file)}">Use in this world</button>`);
    }
    if (item.status === 'off') {
      actions.push(`<button class="btn" data-world-turn="${esc(item.file)}" data-kind="${esc(item.kind)}" data-on="1">Turn on</button>`);
    } else if (item.can_turn_off && item.status !== 'unused') {
      // Off keeps the file and can be undone with Turn on (#1980).
      actions.push(`<button class="btn btn-ghost" data-world-turn="${esc(item.file)}" data-kind="${esc(item.kind)}" aria-label="Turn off ${esc(item.title)}">Turn off</button>`);
    }
    // The row says when Modrinth has a newer build than this one; the updates
    // themselves are one "Update N" above the list (#1456). A better build of
    // the same version is no update: the row's "…" puts it in.
    let updateLine = '';
    let swap = '';
    if (item.updatable) {
      const u = addonState.updates && addonState.updates[item.id];
      if (u && u.state === 'available') {
        updateLine = `<span class="addon-update is-new">${u.same_release
          ? 'A better build for this server is available' : `Update to ${esc(u.version || 'a newer version')} available`}</span>`;
      } else if (u && u.state === 'same_version') {
        updateLine = `<span class="addon-update">Same version, ${esc(typeName(u.build))} build available</span>`;
        swap = `<button type="button" class="btn btn-ghost" data-world-swap="${esc(item.id)}" aria-label="Use the ${esc(typeName(u.build))} build of ${esc(item.title)}">Use the ${esc(typeName(u.build))} build</button>`;
      } else if (u && u.state === 'current') {
        updateLine = '';
      } else if (u && u.state === 'none') {
        updateLine = '<span class="addon-update">No build for this server version on Modrinth</span>';
      } else if (u || addonState.updatesError) {
        updateLine = '<span class="addon-update">Could not check for updates</span>';
      } else if (addonState.updates) {
        updateLine = ''; // added after the check: it is the newest build
      } else {
        updateLine = '<span class="addon-update">Checking for updates…</span>';
      }
    }
    // Remove is the quieter control: it lives under the row's "…", the way a
    // world's Delete does, so the reversible Turn off is the one button beside
    // the name and a row stays two lines on a phone. A conflicting pair is
    // said once, at the top of the list (conflictBanner); each of its rows
    // only names the other.
    const clash = item.conflict && !pairKept(item.conflict)
      ? `<span class="addon-update is-bad">${item.conflict.both ? 'Does the same job as' : 'Clashes with'} ${esc(item.conflict.with)}</span>` : '';
    const remove = item.removable
      ? `<details class="row-menu addon-row-more"><summary class="btn btn-ghost" aria-label="More for ${esc(item.title)}" title="More">…</summary>
          <div class="row-menu-list" role="menu">${swap}<button type="button" class="btn btn-ghost row-menu-danger" data-world-remove="${esc(item.file)}" data-kind="${esc(item.kind)}" data-title="${esc(item.title)}" data-stops="${esc(item.stops || '')}" aria-label="Remove ${esc(item.title)}">Remove…</button></div></details>`
      : '';
    // What this plugin complained about since the server started, in its words.
    const logged = item.log_line
      ? `<span class="addon-update is-bad">In the server log: ${esc(item.log_line)}${item.log_count > 1 ? ` (and ${item.log_count - 1} more)` : ''}</span>` : '';
    // What the add-on keeps in the world says why it has no Turn off or Remove.
    const kept = item.keep_why ? `<span class="addon-update">${esc(item.keep_why)}</span>` : '';
    row.innerHTML = `
      ${iconHtml(item)}
      <div class="addon-row-main">
        <strong>${esc(item.title)}</strong>
        <span class="muted">${meta.filter(Boolean).map(esc).join(' · ')}</span>
        ${updateLine}${clash}${logged}${kept}
      </div>
      <span class="addon-status addon-status-${esc(item.status)}">${esc(item.status_text)}</span>
      <div class="addon-row-actions">${actions.join('')}${remove}</div>
      <div class="addon-note" aria-live="polite"></div>`;
    return row;
  }

  // A known-conflicting pair (addons.CONFLICTS) is one short notice at the
  // top of the list (#1812): it names both, offers turning off the one that
  // addons.py marks (the other already does its job) or keeping both, and
  // only behind "Other choices" the red Remove, which still asks first.
  // Nothing is changed for the owner.
  function conflictBanner(item) {
    const c = item.conflict;
    const key = pairKey(c);
    const turnOff = item.can_turn_off
      ? `<button class="btn btn-primary" type="button" data-world-turn="${esc(item.file)}" data-kind="${esc(item.kind)}">Turn off ${esc(c.remove)}</button>` : '';
    const remove = item.removable
      ? `<details class="addon-conflict-more" data-pair="${esc(key)}"${addonState.moreOpen.has(key) ? ' open' : ''}><summary class="fold">${chevron}Other choices</summary>
          <button class="btn btn-danger" type="button" data-world-remove="${esc(item.file)}" data-kind="${esc(item.kind)}" data-title="${esc(item.title)}">Remove ${esc(item.title)}</button></details>` : '';
    const box = document.createElement('div');
    box.className = 'addon-conflict';
    box.setAttribute('role', 'note');
    // A clash, or two that work side by side and do one job twice (c.both),
    // unless one of them says it could not save what it writes down.
    const head = c.both ? `${c.keep} and ${c.remove} do the same job.` : `${c.remove} and ${c.keep} clash.`;
    const [who, their] = c.unsaved.length > 1 ? ['Both', 'their'] : [c.unsaved[0], 'its'];
    const why = c.unsaved.length ? `${who} failed to save some of ${their} records since the server last started, so ${their} history may have gaps. One is enough.`
      : c.both ? `Both ${c.both}, which is twice the work and twice the disk space. One is enough.`
        : `${c.keep} already does what ${c.remove} does, so only one should run.`;
    box.innerHTML = `<p><strong>${esc(head)}</strong> ${esc(why)}</p>
      <div class="addon-conflict-actions">${turnOff}<button class="btn" type="button" data-keep-pair="${esc(key)}">Keep both</button></div>
      ${remove}
      <p class="addon-note" aria-live="polite"></p>`;
    return box;
  }

  // Every update Modrinth has for this world, as one action (#1456).
  function pendingUpdates(world) {
    const ups = addonState.updates || {};
    return (world.items || []).filter((it) => it.updatable && ups[it.id] && ups[it.id].state === 'available');
  }

  function describeChanges(world) {
    const parts = (world.changes || []).map((c) => (c.action === 'switched to'
      ? `switched the resource pack to ${c.title}`
      : `${c.action} ${c.title}`));
    // Something newer than the launch that the panel did not do (a jar
    // dropped in by hand) still needs the restart; name it too.
    const named = new Set((world.changes || []).map((c) => c.title));
    (world.items || []).forEach((it) => {
      if (it.status === 'restart' && !named.has(it.title)) parts.push(`added ${it.title}`);
    });
    if (!parts.length) return '';
    const text = parts.join(', ');
    return text.charAt(0).toUpperCase() + text.slice(1) + '.';
  }

  function renderRestartBanner(world) {
    const box = $('#addon-restart');
    const btn = $('#addon-restart-btn');
    if (addonState.restarting) {
      box.hidden = false;
      box.className = 'addon-restart is-busy';
      $('#addon-restart-title').textContent = 'Restarting…';
      $('#addon-restart-detail').textContent = 'Players are disconnected for about 30 seconds. This list updates when the server is back.';
      btn.hidden = true;
      return;
    }
    if (world.restart_needed) {
      box.hidden = false;
      box.className = 'addon-restart';
      $('#addon-restart-title').textContent = 'Restart the server to finish';
      $('#addon-restart-detail').textContent = describeChanges(world);
      btn.hidden = false;
      btn.disabled = false;
      return;
    }
    if (!world.running && (world.items || []).length) {
      box.hidden = false;
      box.className = 'addon-restart is-info';
      $('#addon-restart-title').textContent = 'The server is stopped';
      $('#addon-restart-detail').textContent = 'Everything below turns on when it starts.';
      btn.hidden = true;
      return;
    }
    box.hidden = true;
  }

  function renderWorld(world) {
    addonState.world = world;
    if (addonState.restarting && world.running && !world.restart_needed) addonState.restarting = false;
    renderRestartBanner(world);
    const box = $('#addon-world');
    box.innerHTML = '';
    const items = world.items || [];
    const pending = pendingUpdates(world);
    if (pending.length) {
      const bar = document.createElement('div');
      bar.className = 'addon-updates';
      bar.innerHTML = `<span>${esc(pending.length === 1 ? `An update is available for ${pending[0].title}.` : `Updates are available for ${pending.length} add-ons.`)}</span>
        <button class="btn btn-primary" id="addon-update-all" type="button">Update ${pending.length}</button>
        <p class="addon-note" aria-live="polite"></p>`;
      box.appendChild(bar);
    }
    items.filter((it) => it.conflict && it.conflict.remove_this && !pairKept(it.conflict))
      .forEach((it) => box.appendChild(conflictBanner(it)));
    const groups = {};
    items.forEach((it) => { (groups[it.kind] = groups[it.kind] || []).push(it); });
    const kinds = Object.keys(KIND_HEADINGS).filter((kind) => groups[kind]);
    // With more than one kind, a row of links to each (#1812); every kind
    // folds, and stays as it was left while the list refreshes.
    if (kinds.length > 1) {
      const jump = document.createElement('nav');
      jump.className = 'addon-jump';
      jump.setAttribute('aria-label', 'Go to');
      jump.innerHTML = kinds.map((kind) => `<button type="button" class="chip" data-jump="${kind}">${KIND_HEADINGS[kind]} <span class="muted">${groups[kind].length}</span></button>`).join('');
      box.appendChild(jump);
    }
    kinds.forEach((kind) => {
      const rows = groups[kind];
      const group = document.createElement('details');
      group.className = 'addon-group';
      group.id = `addon-group-${kind}`;
      group.dataset.kind = kind;
      group.open = !addonState.closed.has(kind);
      // One card per kind, its rows divided by hairlines (1634).
      group.innerHTML = `<summary class="fold">${chevron}<h3>${KIND_HEADINGS[kind]} <span class="muted">${rows.length}</span></h3></summary><div class="addon-group-rows"></div>`;
      const list = group.querySelector('.addon-group-rows');
      rows.forEach((it) => list.appendChild(worldRow(it)));
      group.addEventListener('toggle', () => {
        if (group.open) addonState.closed.delete(kind); else addonState.closed.add(kind);
      });
      box.appendChild(group);
    });
    $('#addon-world-empty').hidden = items.length > 0;
    bindWorldButtons(box);
    // What the last install could not do stays said, by the button that asked.
    const f = addonState.failed;
    const asked = f && [...box.querySelectorAll('#addon-update-all, button[data-world-swap]')].find((x) => x.dataset.worldSwap === f.one);
    if (asked) rowNote(asked, f.text, true);
  }

  function rowNote(btn, text, bad) {
    const note = btn.closest('.addon-row, .addon-conflict, .addon-updates').querySelector('.addon-note');
    note.textContent = text;
    note.classList.toggle('bad', !!bad);
  }

  function bindWorldButtons(root) {
    root.querySelectorAll('button[data-world-remove]').forEach((b) => {
      b.addEventListener('click', async () => {
        const title = b.dataset.title;
        b.closest('details.row-menu')?.removeAttribute('open');
        // What stops working, when its record says (#1979), before the file.
        const ok = await askConfirm({
          title: `Remove ${title}?`,
          body: [b.dataset.stops,
            b.dataset.kind === 'resourcepack'
              ? 'Its file is deleted from the folder of packs all your worlds share.'
              : `Its file is deleted from this world's ${(KIND_HEADINGS[b.dataset.kind] || 'add-ons').toLowerCase()}.`].filter(Boolean),
          ok: `Remove ${title}`,
        });
        if (!ok) return;
        b.disabled = true;
        let resp = await api('api/addons/remove-file', {
          method: 'POST', body: JSON.stringify({ kind: b.dataset.kind, file: b.dataset.worldRemove }),
        });
        if (resp.error && /needed by/.test(resp.error) && await askConfirm({
          title: `Remove ${title} anyway?`, body: [resp.error], ok: `Remove ${title} anyway`,
        })) {
          resp = await api('api/addons/remove-file', {
            method: 'POST', body: JSON.stringify({ kind: b.dataset.kind, file: b.dataset.worldRemove, force: true }),
          });
        }
        if (resp.ok) {
          renderWorld(resp.world);
          searchAddons(false);
        } else {
          rowNote(b, resp.error || 'That did not remove.', true);
          b.disabled = false;
        }
      });
    });
    root.querySelectorAll('button[data-world-turn]').forEach((b) => {
      b.addEventListener('click', async () => {
        b.disabled = true;
        const on = !!b.dataset.on;
        const resp = await api('api/addons/turn', {
          method: 'POST', body: JSON.stringify({ kind: b.dataset.kind, file: b.dataset.worldTurn, on }),
        });
        if (resp.ok) renderWorld(resp.world);
        else { rowNote(b, resp.error || (on ? 'That did not turn on.' : 'That did not turn off.'), true); b.disabled = false; }
      });
    });
    root.querySelectorAll('button[data-keep-pair]').forEach((b) => {
      b.addEventListener('click', () => {
        keepPair(b.dataset.keepPair);
        renderWorld(addonState.world || {});
      });
    });
    root.querySelectorAll('details[data-pair]').forEach((d) => {
      d.addEventListener('toggle', () => {
        if (d.open) addonState.moreOpen.add(d.dataset.pair); else addonState.moreOpen.delete(d.dataset.pair);
      });
    });
    root.querySelectorAll('button[data-jump]').forEach((b) => {
      b.addEventListener('click', () => {
        const g = root.querySelector(`#addon-group-${b.dataset.jump}`);
        if (!g) return;
        g.open = true;
        g.scrollIntoView({ block: 'start', behavior: 'smooth' });
        g.querySelector('summary')?.focus({ preventScroll: true });
      });
    });
    root.querySelectorAll('button[data-world-use]').forEach((b) => {
      b.addEventListener('click', async () => {
        b.disabled = true;
        const resp = await api('api/addons/use-pack', {
          method: 'POST', body: JSON.stringify({ file: b.dataset.worldUse }),
        });
        if (resp.ok) renderWorld(resp.world);
        else { rowNote(b, resp.error || 'That did not apply.', true); b.disabled = false; }
      });
    });
    // "Update N", or the build that one row's "…" offers: one at a time,
    // through the same install (and its checks) as adding one.
    root.querySelectorAll('#addon-update-all, button[data-world-swap]').forEach((b) => b.addEventListener('click', async () => {
      const one = b.dataset.worldSwap;
      const todo = one ? addonState.world.items.filter((it) => it.id === one) : pendingUpdates(addonState.world || {});
      root.querySelectorAll('#addon-update-all, button[data-world-swap]').forEach((x) => { x.disabled = true; });
      if (one) b.closest('details').open = false;
      addonState.installing = true;
      const failed = [];
      let world = null;
      for (let i = 0; i < todo.length; i++) {
        if (one) rowNote(b, 'Getting that build…'); else b.textContent = `Updating ${i + 1} of ${todo.length}…`;
        // eslint-disable-next-line no-await-in-loop
        const resp = await api('api/addons/install', {
          method: 'POST', body: JSON.stringify({ id: todo[i].id, kind: todo[i].kind }),
        }).catch(() => ({ error: 'the panel did not answer' }));
        if (resp.ok) {
          // What was just installed is the newest build, so it is up to date.
          (resp.installed || []).forEach((r) => {
            if (addonState.updates && r.id) addonState.updates[r.id] = { state: 'current', version: r.version };
          });
          world = resp.world || world;
        } else {
          failed.push(`${todo[i].title}: ${resp.error || 'that did not update'}`);
        }
      }
      addonState.installing = false;
      addonState.failed = failed.length ? { one, text: failed.join(' · ') } : null;
      renderWorld(world || addonState.world || {});
    }));
  }

  $('#addon-restart-btn')?.addEventListener('click', async () => {
    const online = (addonState.info && addonState.info.players_online) || 0;
    if (!confirm(online
      ? `Restart now? ${online} player(s) online will be disconnected for about 30 seconds.`
      : 'Restart the server now? It takes about 30 seconds.')) return;
    $('#addon-restart-btn').disabled = true;
    const resp = await api('api/restart', { method: 'POST' });
    if (resp.error) {
      $('#addon-restart-detail').textContent = `The restart did not start: ${resp.error}`;
      $('#addon-restart-btn').disabled = false;
      return;
    }
    addonState.restarting = true;
    renderRestartBanner(addonState.world || {});
  });

  // --- the browser ------------------------------------------------------
  function resultStatus(item) {
    // What happened to a result, read off the world list rather than
    // guessed: "added" alone does not say whether it is working yet.
    const w = addonState.world;
    if (!w) return null;
    return (w.items || []).find((it) => it.id === item.id && it.kind === item.kind) || null;
  }

  function addonCard(item) {
    const card = document.createElement('article');
    card.className = 'addon-card';
    const meta = `${esc(item.author || '')}${item.downloads ? ` · ${fmtCount(item.downloads)} downloads` : ''}`;
    let action;
    const there = resultStatus(item);
    if (item.installed || there) {
      action = `<span class="addon-added">In this world ✓</span>${there ? `<span class="addon-status addon-status-${esc(there.status)}">${esc(there.status_text)}</span>` : ''}`;
    } else {
      const picked = addonPicked.has(pickKey(item));
      action = `<button class="btn btn-primary" data-addon-add="${esc(item.id)}" data-kind="${esc(item.kind)}">Add to world</button>
        <button class="btn${picked ? ' is-selected' : ''}" type="button" aria-pressed="${picked}" data-addon-pick="${esc(item.id)}" data-kind="${esc(item.kind)}" data-title="${esc(item.title)}">${picked ? 'Selected ✓' : 'Select'}</button>`;
      if (picked) card.classList.add('selected');
    }
    card.innerHTML = `
      <div class="addon-head">${iconHtml(item)}
        <div class="addon-title"><strong>${esc(item.title)}</strong>
          <span class="muted"><span class="addon-kind">${esc(item.kind_label || '')}</span> ${meta}</span></div></div>
      ${item.description ? `<p class="addon-desc">${esc(item.description)}</p>` : ''}
      <div class="addon-actions">${action}</div>
      <div class="addon-note" aria-live="polite"></div>`;
    return card;
  }

  function outcomeSentence(titles, world) {
    const items = (world && world.items) || [];
    const pending = titles.filter((t) => items.some((it) => it.title === t && it.status === 'restart'));
    if (pending.length) return 'Restart the server to turn it on — the button is at the top of this tab.';
    if (world && !world.running) return 'It turns on when the server starts.';
    return 'It is working now.';
  }

  async function addonInstall(btn) {
    const card = btn.closest('.addon-card');
    const note = card.querySelector('.addon-note');
    btn.disabled = true;
    const label = btn.textContent;
    btn.textContent = 'Adding…';
    note.textContent = '';
    const resp = await api('api/addons/install', {
      method: 'POST', body: JSON.stringify({ id: btn.dataset.addonAdd, kind: btn.dataset.kind }),
    });
    if (resp.ok) {
      const titles = (resp.installed || []).map((r) => r.title);
      const names = (resp.installed || []).map((r) => `${r.title} ${r.version || ''}`.trim()).join(', ');
      if (resp.world) renderWorld(resp.world);
      note.textContent = `Added ${names}. ${outcomeSentence(titles, resp.world)}`;
      const pick = card.querySelector('button[data-addon-pick]');
      if (pick) pick.remove();
      btn.replaceWith(Object.assign(document.createElement('span'), { className: 'addon-added', textContent: 'In this world ✓' }));
      card.classList.remove('selected');
      if (addonPicked.delete(`${btn.dataset.kind}:${btn.dataset.addonAdd}`)) renderAddonTray();
    } else {
      note.textContent = resp.error || 'That did not install.';
      note.classList.add('bad');
      btn.disabled = false;
      btn.textContent = label;
    }
  }

  function renderAddonTray() {
    const tray = $('#addon-tray');
    const n = addonPicked.size;
    tray.hidden = n === 0 && !$('#addon-tray-note').textContent;
    const names = [...addonPicked.values()].map((p) => p.title);
    $('#addon-tray-text').textContent = n
      ? `${n} selected: ${names.slice(0, 4).join(', ')}${n > 4 ? ` and ${n - 4} more` : ''}`
      : '';
    $('#addon-tray-add').hidden = n === 0;
    $('#addon-tray-clear').hidden = n === 0;
    $('#addon-tray-add').textContent = n > 1 ? `Add all ${n} to world` : 'Add to world';
  }

  function addonPick(btn) {
    const item = { id: btn.dataset.addonPick, kind: btn.dataset.kind, title: btn.dataset.title };
    const key = pickKey(item);
    const card = btn.closest('.addon-card');
    if (addonPicked.has(key)) addonPicked.delete(key); else addonPicked.set(key, item);
    const on = addonPicked.has(key);
    btn.classList.toggle('is-selected', on);
    btn.setAttribute('aria-pressed', String(on));
    btn.textContent = on ? 'Selected ✓' : 'Select';
    card.classList.toggle('selected', on);
    $('#addon-tray-note').textContent = '';
    $('#addon-tray-note').classList.remove('bad');
    renderAddonTray();
  }

  async function addonInstallPicked() {
    const btn = $('#addon-tray-add');
    const note = $('#addon-tray-note');
    const items = [...addonPicked.values()];
    if (!items.length) return;
    btn.disabled = true;
    $('#addon-tray-clear').disabled = true;
    btn.textContent = `Adding ${items.length}…`;
    note.textContent = '';
    note.classList.remove('bad');
    const resp = await api('api/addons/install', {
      method: 'POST', body: JSON.stringify({ items: items.map(({ id, kind }) => ({ id, kind })) }),
    });
    btn.disabled = false;
    $('#addon-tray-clear').disabled = false;
    if (!resp.results) {
      note.textContent = resp.error || 'Those did not install.';
      note.classList.add('bad');
      renderAddonTray();
      return;
    }
    const added = [];
    const failed = [];
    resp.results.forEach((r) => {
      const picked = addonPicked.get(`${r.kind}:${r.id}`);
      const title = picked ? picked.title : r.id;
      if (r.ok) {
        added.push(title);
        addonPicked.delete(`${r.kind}:${r.id}`);
      } else {
        failed.push(`${title}: ${r.error}`);
      }
    });
    if (resp.world) renderWorld(resp.world);
    const parts = [];
    if (added.length) parts.push(`Added ${added.join(', ')}. ${outcomeSentence(added, resp.world)}`);
    if (failed.length) parts.push(`Not added — ${failed.join(' ')}`);
    note.textContent = parts.join(' ');
    note.classList.toggle('bad', failed.length > 0 && !added.length);
    renderAddonTray();
    searchAddons(false);
  }

  function bindAddonButtons(root) {
    root.querySelectorAll('button[data-addon-pick]').forEach((b) => {
      b.addEventListener('click', () => addonPick(b));
    });
    root.querySelectorAll('button[data-addon-add]').forEach((b) => {
      b.addEventListener('click', () => addonInstall(b));
    });
  }

  function renderAddonKinds() {
    const bar = $('#addon-kinds');
    bar.innerHTML = '';
    const kinds = [{ kind: 'all', label: 'Everything', reach: '' }, ...((addonState.info && addonState.info.kinds) || [])];
    kinds.forEach((k) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `chip${k.kind === addonState.kind ? ' active' : ''}`;
      b.textContent = k.label;
      b.setAttribute('aria-pressed', k.kind === addonState.kind ? 'true' : 'false');
      b.addEventListener('click', () => { addonState.kind = k.kind; addonState.offset = 0; renderAddonKinds(); searchAddons(false); });
      bar.appendChild(b);
    });
    const k = kinds.find((x) => x.kind === addonState.kind);
    $('#addon-reach').textContent = k ? k.reach : '';
  }

  const addonMenuOpen = () => !!addonState.installing || !!document.querySelector('#addon-world details.row-menu[open]') || !!$('#confirm-dialog')?.open;

  async function loadAddonsInstalled() {
    const info = await api('api/addons');
    if (info.error) return;
    addonState.info = info;
    // Don't rebuild under an open "…" or a confirm, or while a build is put in.
    if (info.world && !addonMenuOpen()) renderWorld(info.world);
  }

  async function searchAddons(append) {
    const box = $('#addon-results');
    if (!append) { addonState.offset = 0; box.innerHTML = '<p class="muted">Searching…</p>'; }
    const q = encodeURIComponent(addonState.q);
    const data = await api(`api/addons/search?kind=${encodeURIComponent(addonState.kind)}&q=${q}&offset=${addonState.offset}`);
    if (!append) box.innerHTML = '';
    if (data.error) {
      box.innerHTML = `<p class="muted bad">${esc(data.error)}</p>`;
      $('#addon-more').hidden = true;
      return;
    }
    (data.hits || []).forEach((h) => box.appendChild(addonCard(h)));
    if (!box.children.length) box.innerHTML = '<p class="muted">Nothing matches for this server’s version.</p>';
    bindAddonButtons(box);
    if (data.kind === 'all') {
      addonState.offset = data.next_offset;
      $('#addon-more').hidden = !data.has_more;
    } else {
      addonState.offset = (data.offset || 0) + (data.hits || []).length;
      $('#addon-more').hidden = addonState.offset >= (data.total || 0);
    }
  }

  // One Modrinth question per browser-added add-on, asked when the pane opens.
  async function loadAddonUpdates() {
    addonState.updatesError = '';
    let data;
    try { data = await api('api/addons/updates'); } catch { data = { error: 'offline' }; }
    if (data && data.updates) addonState.updates = data.updates;
    else addonState.updatesError = (data && data.error) || 'unknown';
    if (addonState.world && !addonMenuOpen()) renderWorld(addonState.world);
  }

  async function loadAddons() {
    Object.assign(addonState, { updates: null, failed: null });
    await loadAddonsInstalled();
    loadAddonUpdates();
    if (!addonState.info) return;
    const kinds = addonState.info.kinds || [];
    if (addonState.kind !== 'all' && !kinds.find((k) => k.kind === addonState.kind)) addonState.kind = 'all';
    const v = addonState.info.game_version;
    // The world by its name and the software as it is called ("Fun_world,
    // on Paper 26.3"), never "the active world on paper".
    const software = `${typeName(addonState.info.server_type)}${v ? ` ${v}` : ''}`;
    const world = addonState.info.world_name;
    $('#addons-lede').textContent = `${world ? `${world}, on ${software}` : `On ${software}`}. Everything here runs on the server, so every player gets it — iPads, phones and consoles through Geyser included.`;
    renderAddonKinds();
    searchAddons(false);
    loadSoftware(false);
  }

  // Keep the list honest while the tab is open: a restart finishing, or a
  // jar dropped in by hand, changes what it should say.
  setInterval(() => {
    const panel = $('#tab-addons');
    if (panel && panel.classList.contains('active') && !document.hidden) loadAddonsInstalled();
  }, 5000);

  $('#f-addon-search')?.addEventListener('submit', (e) => {
    e.preventDefault();
    addonState.q = $('#addon-q').value.trim();
    searchAddons(false);
  });
  $('#addon-more')?.addEventListener('click', () => searchAddons(true));
  $('#addon-tray-add')?.addEventListener('click', addonInstallPicked);
  $('#addon-tray-clear')?.addEventListener('click', () => {
    addonPicked.clear();
    $('#addon-tray-note').textContent = '';
    document.querySelectorAll('#addon-results button[data-addon-pick]').forEach((b) => {
      b.classList.remove('is-selected');
      b.setAttribute('aria-pressed', 'false');
      b.textContent = 'Select';
      b.closest('.addon-card').classList.remove('selected');
    });
    renderAddonTray();
  });

  // --- server software --------------------------------------------------
  // The server itself and the crossplay plugins under it. They update by
  // restarting the add-on (that is when they are downloaded); moving a
  // world to a newer Minecraft is a separate, one-way press with a backup.
  const typeName = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : 'Server');
  // What looking for a newer build came to at the last start (addons.py
  // components(), from what the installers wrote down), never guessed.
  function checkText(check) {
    if (!check) return 'Not checked yet: this happens when the add-on starts';
    const when = fmtWhen(check.at);
    if (check.result === 'failed') return `Last check failed ${when}${check.why ? `: ${check.why}` : ''}`;
    if (check.result === 'kept') return `Not updated${check.why ? `: ${check.why}` : ''} · checked ${when}`;
    return check.result === 'updated' ? `Updated ${when}` : `Up to date · checked ${when}`;
  }
  // What a restart of the add-on updates: the server and the plugins under it,
  // less what is left as it is.
  const updatedParts = (sw) => [...(sw.auto_update === false ? [] : ['the server']),
    ...(sw.components || []).filter((c) => c.check?.result !== 'kept').map((c) => c.title)];
  let softwareShown = null;

  function renderSoftware(sw) {
    softwareShown = sw;
    const rows = [];
    const server = [`Minecraft ${sw.version || '?'}`];
    if (sw.build) server.push(`build ${sw.build}`);
    let status = '<span class="addon-status addon-status-active">Up to date</span>';
    let action = '';
    if (sw.upgrade_pending) {
      status = `<span class="addon-status addon-status-restart">Upgrading to ${esc(sw.upgrade_pending)} on the next add-on start</span>`;
    } else if (sw.upgrade_available) {
      status = `<span class="addon-status addon-status-restart">Minecraft ${esc(sw.newest_version)} is out</span>`;
      action = `<button class="btn btn-primary" id="software-upgrade" data-version="${esc(sw.newest_version)}">Upgrade this world to ${esc(sw.newest_version)}</button>`;
    } else if (sw.build_update_available) {
      // Says what to do, not only what exists (#1294).
      status = `<span class="addon-status addon-status-restart">${esc(typeName(sw.server_type))} build ${esc(sw.newest_build)} is ready — press Update everything now; the add-on restarts</span>`;
    } else if (!sw.checked) {
      status = `<span class="addon-status addon-status-next_start">${esc(sw.check_error || 'Not checked for this server type')}</span>`;
    }
    rows.push(`<div class="software-row">
      <div class="addon-row-main"><strong>${esc(typeName(sw.server_type))}</strong>
        <span class="muted">${esc(server.join(' · '))}${sw.version_option && sw.version_option.toUpperCase() !== 'LATEST' ? ` · pinned to ${esc(sw.version_option)} in Configuration` : ''}</span></div>
      ${status}
      ${action ? `<div class="addon-row-actions">${action}</div>` : ''}
    </div>`);
    (sw.components || []).forEach((c) => {
      rows.push(`<div class="software-row">
        <div class="addon-row-main"><strong>${esc(c.title)}</strong>
          <span class="muted">${esc([c.version, c.built_at ? `build from ${shortDate(c.built_at)}` : '', c.note].filter(Boolean).join(' · '))}</span></div>
        <span class="muted software-when${c.check?.result === 'failed' ? ' is-failed' : ''}">${esc(checkText(c.check))}</span>
      </div>`);
    });
    $('#software-rows').innerHTML = rows.join('');
    $('#software-update').classList.toggle('btn-primary', !!sw.build_update_available && !sw.upgrade_pending);
    const parts = updatedParts(sw);
    const kept = (sw.components || []).filter((c) => c.check?.result === 'kept').map((c) => c.title);
    $('#software-foot').textContent = `${sw.bedrock_support ? '' : 'Bedrock support is off in Configuration. '}`
      + (parts.length ? `The add-on looks for the newest build of ${listNames(parts, parts.length)} every time it starts. ` : '')
      + (kept.length ? `${listNames(kept, kept.length)} ${kept.length === 1 ? 'stays' : 'stay'} as ${kept.length === 1 ? 'it is' : 'they are'}. ` : '')
      + '"Update everything now" restarts it to do that now; players are disconnected for about a minute.';
    $('#software-upgrade')?.addEventListener('click', (e) => softwareUpdate(e.currentTarget.dataset.version));
  }

  async function loadSoftware(force) {
    const sw = await api(`api/server/software${force ? '?refresh=1' : ''}`);
    if (sw.error) { $('#software-rows').innerHTML = `<p class="muted bad">${esc(sw.error)}</p>`; return; }
    renderSoftware(sw);
    showHeaderUpdate(sw);
  }

  async function softwareUpdate(version) {
    const note = $('#software-note');
    const ask = version
      ? `Upgrade this world to Minecraft ${version}?\n\nA backup is taken first. Worlds cannot be moved back to an older version, and a plugin made only for the old version may stop loading. Players are disconnected for a minute or two.`
      : `Restart the add-on now to download the newest build of ${listNames(updatedParts(softwareShown || {}), 9) || 'the server'}? Players are disconnected for about a minute.`;
    if (!confirm(ask)) return;
    note.classList.remove('bad');
    note.textContent = version ? 'Taking a backup…' : 'Restarting the add-on…';
    $$('#software button').forEach((b) => { b.disabled = true; });
    const resp = await api('api/server/software/update', {
      method: 'POST', body: JSON.stringify(version ? { upgrade_to: version } : {}),
    });
    if (resp.ok) {
      note.textContent = `${(resp.notes || []).join(' ')} The add-on is restarting — this panel comes back in a minute or two.`.trim();
    } else {
      note.textContent = resp.error || 'That did not start.';
      note.classList.add('bad');
      $$('#software button').forEach((b) => { b.disabled = false; });
    }
  }

  $('#software-check')?.addEventListener('click', () => { $('#software-rows').innerHTML = '<p class="muted">Checking…</p>'; loadSoftware(true); });
  $('#software-update')?.addEventListener('click', () => softwareUpdate(''));

  // --- your own file or link -------------------------------------------
  $('#f-plugin-install')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const url = $('#plugin-url').value.trim();
    const name = $('#plugin-name').value.trim();
    $('#plugin-reply').textContent = 'Downloading…';
    const data = await api('api/plugins', { method: 'POST', body: JSON.stringify({ url, name }) });
    $('#plugin-reply').textContent = data.ok
      ? 'Added. It is in the list above — restart the server to turn it on.'
      : (data.output || data.error || 'That did not install.');
    if (data.ok) { $('#plugin-url').value = ''; $('#plugin-name').value = ''; loadAddonsInstalled(); }
  });

  $('#f-pack-upload')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const file = $('#pack-file').files[0];
    const name = $('#pack-name').value.trim();
    if (!file) return;
    const reply = $('#pack-upload-reply');
    reply.textContent = `Uploading ${file.name} (${fmtSize(file.size)})…`;
    const fd = new FormData();
    if (name) fd.append('name', name);
    fd.append('file', file);
    const resp = await fetch('api/resource-packs', { method: 'POST', body: fd, credentials: 'same-origin' }).catch(() => null);
    const out = await uploadAnswer(resp);
    if (out.ok) {
      reply.textContent = `Uploaded ${out.name}. It is in the list above — press Use in this world to offer it to players.`;
      $('#pack-file').value = '';
      $('#pack-name').value = '';
      loadAddonsInstalled();
    } else {
      reply.textContent = `Upload failed: ${out.error}`;
    }
  });
})();
