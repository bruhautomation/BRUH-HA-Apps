/* BRUH Minecraft: the Add-ons tab's Server software. The server itself and the
   crossplay plugins under it. They update by restarting the add-on (that is
   when they are downloaded); moving a world to a newer Minecraft is a
   separate, one-way press with a backup. Also the words of the list above it:
   the update card, and what an add-on complained about in the server's log.
   app.js loads this and hands it the helpers it shares with the page. */
'use strict';

window.bruhSoftware = ({ $, $$, api, esc, fmtWhen, shortDate, listNames, showHeaderUpdate }) => {
  const typeName = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : 'Server');
  // What looking for a newer build came to at the last start (addons.py
  // components(), from what the installers wrote down), never guessed.
  // `canJoin` is whether tablets, phones and consoles can join as it stands.
  function checkText(check, canJoin) {
    if (!check) return 'Not checked yet: this happens when the add-on starts';
    const when = fmtWhen(check.at);
    const why = check.why ? `: ${check.why}` : '';
    if (check.result === 'missing') {
      return `Not installed${why} (${when}). ${canJoin ? '' : 'Tablets, phones and consoles cannot join yet. '}Restart the server to try again.`;
    }
    if (check.result === 'failed') return `Last check failed ${when}${why}. The installed one is still used.`;
    if (check.result === 'kept') return `Not updated${why} · checked ${when}`;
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
        <span class="muted software-when${['failed', 'missing'].includes(c.check?.result) ? ' is-failed' : ''}">${esc(checkText(c.check, sw.bedrock_ready))}</span>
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

  // -- What the world's own list says about its add-ons ------------------
  // One update in words: the two versions, or the two builds when both are of
  // one release ("Spigot build to Paper build").
  function updateText(item, u) {
    if (u.same_release) {
      return u.from_build ? `${typeName(u.from_build)} build to ${typeName(u.build)} build` : 'a better build of the same version for this server';
    }
    return `${item.version ? `${item.version} ` : ''}to ${u.version || 'a newer version'}`;
  }
  // A data pack is reloaded where it is; everything else is read at a start.
  function restartText(pending, running) {
    const at = pending.filter((it) => it.kind !== 'datapack').map((it) => it.title);
    if (!at.length) return 'No restart is needed.';
    if (!running) return 'The server is stopped, so they are used when it starts.';
    if (at.length === pending.length) return 'The server needs a restart afterwards.';
    return `The server needs a restart afterwards for ${listNames(at, at.length)}.`;
  }
  // The card above the list: every add-on the button updates, by name.
  const updateCard = (pending, ups, running) => `<div class="addon-updates-what">
      <strong>${pending.length === 1 ? 'An update is' : `${pending.length} updates are`} available</strong>
      <ul>${pending.map((it) => `<li>${esc(it.title)}: ${esc(updateText(it, ups[it.id]))}</li>`).join('')}</ul>
      <span class="muted">${esc(restartText(pending, running))}</span></div>
    <button class="btn btn-primary" id="addon-update-all" type="button">Update ${pending.length}</button>
    <p class="addon-note" aria-live="polite"></p>`;

  // The build of an add-on that its own log line is about: one that names both
  // the build that is installed and the one Modrinth has for this server.
  const hasWord = (text, word) => new RegExp(`\\b${word}\\b`, 'i').test(text);
  const wrongBuild = (item, u) => !!(u && u.from_build && u.build
    && (item.log_lines || []).some((l) => hasWord(l.text, u.from_build) && hasWord(l.text, u.build)));

  const swapButton = (item, u, cls = '') => `<button type="button" class="btn${cls}" data-world-swap="${esc(item.id)}" aria-label="Use the ${esc(typeName(u.build))} build of ${esc(item.title)}">Use the ${esc(typeName(u.build))} build</button>`;

  // The row says when Modrinth has a newer build than this one; the updates
  // themselves are one "Update N" above the list (#1456).
  function updateState(item, u, { updates, updatesError }) {
    if (!item.updatable) return '';
    const line = (text, cls = '') => `<span class="addon-update${cls}">${esc(text)}</span>`;
    if (!u) {
      if (updatesError) return line('Could not check for updates');
      return updates ? '' : line('Checking for updates…'); // added after the check: it is the newest build
    }
    if (u.state === 'available') {
      return line(u.same_release ? 'A better build for this server is available' : `Update to ${u.version || 'a newer version'} available`, ' is-new');
    }
    if (u.state === 'same_version') return wrongBuild(item, u) ? '' : line(`Same version, ${typeName(u.build)} build available`);
    if (u.state === 'current') return '';
    return line(u.state === 'none' ? 'No build for this server version on Modrinth' : 'Could not check for updates');
  }

  // What an add-on complained about since the server started. What the panel
  // understands is a sentence and what to do about it, with the log's own
  // lines folded under it; the rest is its first line, and the others folded.
  // `clash` is whether the notice above the list already speaks for it.
  function complaint(item, u, clash, isOpen) {
    const says = [];
    if (wrongBuild(item, u)) {
      says.push([`This is the ${typeName(u.from_build)} build, and the ${typeName(u.build)} build is the one made for your server.`, swapButton(item, u)]);
    }
    const unsaved = item.log_unsaved && item.status !== 'off';
    if (unsaved && !clash) {
      const other = item.conflict ? '' : item.instead;
      says.push([`It failed to save some of its records since the server last started, so some may be missing.${other ? ` ${other} does the same job.` : ''}`,
        other ? `<button type="button" class="btn" data-addon-find="${esc(other)}">Find ${esc(other)}</button>` : '']);
    }
    const lines = item.log_lines || [];
    const often = (l) => esc(l.text) + (l.times > 1 ? ` <span class="muted">(${l.times} times)</span>` : '');
    const plain = says.length > 0 || unsaved;
    const rest = plain ? lines : lines.slice(1);
    const count = item.log_count - (plain || !lines.length ? 0 : lines[0].times);
    const unread = count - rest.reduce((n, l) => n + l.times, 0);
    const key = `log:${item.key}`;
    return says.map(([text, button]) => `<span class="addon-update is-bad">${esc(text)}</span>${button}`).join('')
      + (!plain && lines.length ? `<span class="addon-update is-bad">In the server log: ${often(lines[0])}</span>` : '')
      + (rest.length ? `<details class="addon-log" data-pair="${esc(key)}"${isOpen(key) ? ' open' : ''}><summary>${count}${plain ? '' : ' more'} ${count === 1 ? 'line' : 'lines'} in the server log</summary>
          <ul>${rest.map((l) => `<li>${often(l)}</li>`).join('')}${unread > 0 ? `<li class="muted">and ${unread} more</li>` : ''}</ul></details>` : '');
  }

  return { typeName, loadSoftware, updateCard, updateState, wrongBuild, swapButton, complaint };
};
