/* BRUH Minecraft: the Add-ons tab's Server software. The server itself and the
   crossplay plugins under it. They update by restarting the add-on (that is
   when they are downloaded); moving a world to a newer Minecraft is a
   separate, one-way press with a backup. app.js loads this and hands it the
   helpers it shares with the rest of the page. */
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

  return { typeName, loadSoftware };
};
