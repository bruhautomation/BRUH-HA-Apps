/* BRUH Photos: the page. The app holds the albums and every rule about them;
   the page draws what /api/state answers and asks for each change. */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const main = $('#main');
const dialog = $('#dialog');

let S = null;
let drawn = '';

/* Everything is made with textContent: an album's title is a stranger's text. */
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== 'list') node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...kids.flat().filter((k) => k != null && k !== false));
  return node;
}

async function ask(path, method = 'GET', body) {
  let answer;
  try {
    answer = await fetch(path, { method, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  } catch {
    throw new Error('Photos did not answer. Check that the app is running.');
  }
  let data = null;
  try { data = await answer.json(); } catch { /* the Supervisor's own error page */ }
  if (!answer.ok || !data) throw new Error(data?.error || `Photos answered with an error (${answer.status}).`);
  return data;
}

function toast(text) {
  const node = el('div', { class: 'toast' }, text);
  $('#toasts').append(node);
  setTimeout(() => node.remove(), 6000);
}

const many = (n, one, more) => `${n.toLocaleString()} ${n === 1 ? one : more}`;
const size = (n) => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(1)} GB` : `${Math.max(n ? 1 : 0, Math.round(n / 1024 ** 2)).toLocaleString()} MB`);
function when(epoch) {
  const past = S.now - epoch;
  const minutes = Math.round(Math.abs(past) / 60);
  if (minutes < 1) return past >= 0 ? 'just now' : 'in a moment';
  const said = minutes < 60 ? many(minutes, 'minute', 'minutes')
    : minutes < 48 * 60 ? many(Math.round(minutes / 60), 'hour', 'hours') : many(Math.round(minutes / 1440), 'day', 'days');
  return past >= 0 ? `${said} ago` : `in ${said}`;
}
const counts = (photos, videos) => [photos || !videos ? many(photos, 'photo', 'photos') : '', videos ? many(videos, 'video', 'videos') : ''].filter(Boolean).join(' and ');

/* -- the albums ------------------------------------------------------------ */

function lastSync(a) {
  if (!a.synced) return '';
  const { added = 0, removed = 0 } = a.last || {};
  const did = [added && `${added.toLocaleString()} added`, removed && `${removed.toLocaleString()} removed`].filter(Boolean).join(', ');
  return `Synced ${when(a.synced)}${did && !a.problem ? ` (${did})` : ''}`;
}

function card(a) {
  const busy = a.doing;
  const act = (fn) => async () => { try { await fn(); await load(); } catch (err) { toast(err.message); } };
  return el('section', { class: 'card', 'aria-label': a.name },
    a.latest.length > 0 && el('div', { class: 'strip', 'aria-hidden': 'true' }, a.latest.map((file) => el('span', {},
      el('img', { src: `api/albums/${a.id}/thumb/${encodeURIComponent(file)}`, alt: '', loading: 'lazy', onerror: (e) => e.target.remove() })))),
    el('div', { class: 'body' },
      el('div', { class: 'row' },
        el('div', {},
          el('h3', {}, a.name),
          el('p', { class: 'muted' }, `${counts(a.photo_count, a.video_count)}, ${size(a.bytes)}, in media/${a.folder}`)),
        el('div', { class: 'buttons' },
          busy ? el('button', { type: 'button', class: 'btn', onclick: act(() => ask(`api/albums/${a.id}/stop`, 'POST', {})) }, 'Stop')
            : el('button', { type: 'button', class: 'btn', onclick: act(() => ask(`api/albums/${a.id}/sync`, 'POST', {})) }, 'Sync now'),
          el('button', { type: 'button', class: 'btn', onclick: () => settings(a) }, 'Settings'))),
      busy && el('div', {},
        el('p', {}, busy.total ? `Saving photos: ${busy.done.toLocaleString()} of ${busy.total.toLocaleString()}` : `${busy.text}…`),
        busy.total && el('div', { class: 'track' }, el('i', { style: `width:${(100 * busy.done) / busy.total}%` }))),
      !busy && a.problem && el('p', { class: 'problem' }, a.problem),
      el('p', { class: 'meta facts' },
        lastSync(a) && el('span', {}, lastSync(a)),
        !busy && el('span', {}, a.every ? `Next sync ${a.next ? (a.next <= S.now ? 'in a moment' : when(a.next)) : 'soon'}` : 'Syncs only when you select Sync now'),
        el('a', { href: a.link, target: '_blank', rel: 'noreferrer noopener' }, a.kind === 'google' ? 'Open in Google Photos' : 'Open in iCloud'))));
}

function linkBox(after) {
  const input = el('input', { type: 'text', name: 'link', inputMode: 'url', autocomplete: 'off', spellcheck: false, placeholder: 'https://photos.app.goo.gl/…' });
  const said = el('p', { class: 'problem', hidden: true, role: 'alert' });
  const go = el('button', { class: 'btn primary' }, 'Look at the album');
  const look = async (event) => {
    event.preventDefault();
    said.hidden = true;
    go.disabled = true;
    go.textContent = 'Looking…';
    try {
      after(await ask('api/check', 'POST', { link: input.value }));
    } catch (err) {
      said.textContent = err.message;
      said.hidden = false;
    }
    go.disabled = false;
    go.textContent = 'Look at the album';
  };
  return { input, said, go, look };
}

const ways = () => el('div', { class: 'ways' },
  el('p', {}, el('b', {}, 'Google Photos: '), 'open the album, select Share, then Create link.'),
  el('p', {}, el('b', {}, 'iCloud: '), 'open the shared album, turn on Public Website, then share its link.'));

function welcome() {
  const { input, said, go, look } = linkBox((found) => settings(null, found));
  return el('form', { class: 'card body welcome', onsubmit: look },
    el('h2', {}, 'Add your first album'),
    el('p', { class: 'muted' }, 'Paste the link to a shared album. Its photos are copied to Home Assistant’s media folder and kept up to date.'),
    el('label', { class: 'field', style: 'width:min(100%,560px);text-align:left' }, el('span', {}, 'Album link'), input),
    said, go, ways());
}

function draw() {
  $('#add').hidden = !S.albums.length;
  const low = S.free != null && S.free < 2 * 1024 ** 3;
  main.replaceChildren(...[
    low && el('p', { class: 'problem' }, `Only ${size(S.free)} is free on Home Assistant’s disk. New photos wait until there is more than 2 GB.`),
    ...(S.albums.length ? S.albums.map(card) : [welcome()])].filter(Boolean));
}

/* -- dialogs --------------------------------------------------------------- */

function open(form) {
  dialog.replaceChildren(form);
  if (!dialog.open) dialog.showModal();
}
const cancel = () => el('button', { type: 'button', class: 'btn', onclick: () => dialog.close() }, 'Cancel');

function addAlbum() {
  const { input, said, go, look } = linkBox((found) => settings(null, found));
  open(el('form', { onsubmit: look }, el('h2', {}, 'Add an album'),
    el('label', { class: 'field' }, el('span', {}, 'Album link'), input), ways(), said,
    el('div', { class: 'under' }, cancel(), go)));
  input.focus();
}

const pick = (name, value, options) => el('select', { name }, options.map(([v, text]) => el('option', { value: v, selected: String(v) === String(value) }, text)));

function settings(album, found) {
  const a = album || { name: found.title || 'Album', folder: found.folder, size: 'original', videos: false, newest: 0, every: 6, leaving: 'remove' };
  const said = el('p', { class: 'problem', hidden: true, role: 'alert' });
  const save = el('button', { class: 'btn primary' }, album ? 'Save' : 'Start syncing');
  const form = el('form', {
    onsubmit: async (event) => {
      event.preventDefault();
      said.hidden = true;
      save.disabled = true;
      const f = form.elements;
      const body = { name: f.name.value, folder: f.folder.value, size: f.size.value, newest: Number(f.newest.value), every: Number(f.every.value), leaving: f.leaving.value, videos: f.videos.checked };
      try {
        await ask(album ? `api/albums/${album.id}` : 'api/albums', 'POST', album ? body : { ...body, link: found.link });
        dialog.close();
        await load();
      } catch (err) {
        said.textContent = err.message;
        said.hidden = false;
      }
      save.disabled = false;
    },
  },
  el('h2', {}, album ? album.name : 'Set up this album'),
  found && el('p', { class: 'muted' }, found.photos || found.videos ? `Found ${counts(found.photos, found.videos)}.` : 'This album is empty for now. Photos added to it later will be synced.'),
  el('label', { class: 'field' }, el('span', {}, 'Name'), el('input', { type: 'text', name: 'name', value: a.name, maxLength: 60, required: true })),
  el('label', { class: 'field' }, el('span', {}, 'Folder'),
    el('span', { class: 'path' }, el('span', {}, 'media/'), el('input', { type: 'text', name: 'folder', value: a.folder, required: true, autocomplete: 'off', spellcheck: false }))),
  el('div', { class: 'pair' },
    el('label', { class: 'field' }, el('span', {}, 'Photo size'), pick('size', a.size, [['original', 'As shared'], ['large', 'Up to 3840 pixels (4K)'], ['medium', 'Up to 1920 pixels (HD)']])),
    el('label', { class: 'field' }, el('span', {}, 'Which photos'), pick('newest', a.newest, [[0, 'All of them'], [50, 'The newest 50'], [100, 'The newest 100'], [250, 'The newest 250'], [500, 'The newest 500'], [1000, 'The newest 1,000']])),
    el('label', { class: 'field' }, el('span', {}, 'Sync'), pick('every', a.every, [[1, 'Every hour'], [6, 'Every 6 hours'], [24, 'Once a day'], [0, 'Only when I ask']])),
    el('label', { class: 'field' }, el('span', {}, 'When a photo leaves the album'), pick('leaving', a.leaving, [['remove', 'Remove it here too'], ['keep', 'Keep it here']]))),
  el('label', { class: 'tick' }, el('input', { type: 'checkbox', name: 'videos', checked: a.videos }), 'Videos too'),
  said,
  el('div', { class: 'under' }, album && el('button', { type: 'button', class: 'btn danger far', onclick: () => remove(album) }, 'Remove album'), cancel(), save));
  open(form);
}

function remove(album) {
  const go = (files) => async () => {
    try {
      await ask(`api/albums/${album.id}?files=${files}`, 'DELETE');
      dialog.close();
      toast(files === 'keep' ? `${album.name} no longer syncs. Its photos are still in media/${album.folder}.` : `${album.name} and its photos are removed.`);
      await load();
    } catch (err) { toast(err.message); }
  };
  const held = album.photo_count + album.video_count;
  open(el('form', { onsubmit: (e) => e.preventDefault() },
    el('h2', {}, `Remove ${album.name}?`),
    el('p', {}, 'It stops syncing. The album itself is not touched.'),
    held > 0 && el('p', { class: 'muted' }, 'Photos you remove here wait 30 days in the hidden folder media/bruh-photos/.removed, then they are deleted.'),
    el('div', { class: 'under' }, cancel(),
      held > 0 && el('button', { type: 'button', class: 'btn danger', onclick: go('remove') }, 'Remove the photos too'),
      el('button', { type: 'button', class: 'btn primary', onclick: go('keep') }, held ? 'Keep the photos' : 'Remove album'))));
}

/* -- keeping up ------------------------------------------------------------ */

async function load() {
  S = await ask('api/state');
  // Redrawn only when something changed, so a button keeps its focus.
  const now = JSON.stringify([S.albums, Math.floor(S.now / 60), Math.floor((S.free || 0) / 1e8)]);
  if (now !== drawn && !(document.activeElement?.name === 'link' && !dialog.open && !S.albums.length)) {
    drawn = now;
    draw();
  }
}

async function keepUp() {
  try {
    if (!document.hidden) await load();
  } catch (err) {
    if (!S) main.replaceChildren(el('p', { class: 'problem' }, err.message));
  }
  setTimeout(keepUp, S?.albums.some((a) => a.doing) ? 1500 : 10000);
}

$('#add').addEventListener('click', addAlbum);
dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) load().catch(() => {}); });
keepUp();
