// --------------------------------------------------------------- upkeep
// Home Assistant's own maintainer: the house book, names and rooms, the
// upgrade advisor and the overnight check. Five GETs read what each has;
// every press STARTS a run and the section polls its own GET until the run
// is no longer `running` — a run is minutes, and ingress will not hold a
// request that long. Drawn from what we have, then again once the fetch
// lands, so opening the tab is never a blank frame.
const upState = {
  tidy: null, upgrades: null, sre: null, book: null, access: null,
  ticked: new Set(), polls: {},
};

async function refreshUpkeep() {
  const get = (path) => api(path).catch((e) => ({ fetch_error: e.message }));
  const [tidy, upgrades, sre, book, access] = await Promise.all([
    get("api/tidy"), get("api/upgrades"), get("api/sre"),
    get("api/house_book"), get("api/access")]);
  Object.assign(upState, { tidy, upgrades, sre, book, access });
  // A new proposal ticks every row by default: the table is a review, and
  // untick-what-you-disagree-with is one press per objection.
  const rows = ((tidy && tidy.proposal) || {}).rows || [];
  const ids = new Set(rows.map((r) => r.id));
  if (![...upState.ticked].every((i) => ids.has(i)) || !upState.ticked.size) {
    upState.ticked = ids;
  }
}

function renderUpkeep(reading) {
  renderUpBook(reading);
}

// Poll one section's GET while its run is in flight.
function upWatch(key, path) {
  clearTimeout(upState.polls[key]);
  const tick = async () => {
    try {
      upState[key] = await api(path);
    } catch (e) { /* keep what we had */ }
    renderUpkeep(true);
    if (upState[key] && upState[key].running
        && currentView === "housebook") {
      upState.polls[key] = setTimeout(tick, 3000);
    } else if (key === "tidy") {
      await refreshUpkeep();
      renderUpkeep();
    }
  };
  upState.polls[key] = setTimeout(tick, 1500);
}

async function upPress(btn, key, path, body, done) {
  btn.disabled = true;
  try {
    const data = await api(path, {
      method: "POST", ...(body ? { body: JSON.stringify(body) } : {}),
    });
    if (data && typeof data === "object" && key) upState[key] = { ...upState[key], ...data };
    if (done) toast(done(data));
    renderUpkeep();
    if (data && data.running) upWatch(key, `api/${{ book: "house_book", pages: "house_pages" }[key] || key}`);
    return data;
  } catch (e) {
    toast(e.message || "that didn't work");
    btn.disabled = false;
    return null;
  }
}

function upLine(text, cls) {
  return el("p", "upline" + (cls ? " " + cls : ""), text);
}

function upStatus(state, runningText) {
  const box = el("div", "upstatus");
  if (!state) return box;
  if (state.fetch_error) box.appendChild(upLine("Could not ask the add-on: " + state.fetch_error, "warn"));
  if (state.running) box.appendChild(upLine(runningText, "busy"));
  if (state.last_error) box.appendChild(upLine("The last run did not finish: " + state.last_error, "warn"));
  if (state.held) box.appendChild(upLine("Not run on its schedule: " + state.held, "muted"));
  return box;
}

function upButton(label, hint, primary) {
  const b = el("button", "btn small" + (primary ? " primary" : ""), label);
  if (hint) tip(b, hint);
  return b;
}

// -- the house book
// How this house works, chapter by chapter. Add info leads — for the whole
// book, or on each chapter — and opens a box where what is typed is handed
// to brAIn to write in (nothing typed asks it to fill the book in by
// itself). Every line can be corrected in place or taken out, and what a
// person wrote survives the run that rewrites the book (the server's
// `house_book.merge`). Sharing a copy is behind ⋯, because it is rarer.
const bookView = { q: "", section: "", room: "", editing: "", draft: null, addFor: "" };

function bookChapters(st) {
  const list = (st && st.sections) || [];
  if (list.length) return list;
  return ((st && st.book && st.book.sections) || []).map((s) => ({ key: s.key, title: s.title }));
}

function bookEntryMatches(e, skip) {
  if (skip !== "room" && bookView.room && !(e.rooms || []).includes(bookView.room)) return false;
  const words = bookView.q.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length) {
    const hay = (e.text + " " + (e.sources || []).map((x) => x.label).join(" ")).toLowerCase();
    if (!words.every((w) => hay.includes(w))) return false;
  }
  return true;
}

function renderUpBook(reading) {
  const host = $("#upBook");
  if (!host) return;
  renderHousePages(reading);
  const st = upState.book || {};
  const book = st.book;
  const chapters = bookChapters(st);
  const titleOf = (key) => (chapters.find((c) => c.key === key) || {}).title || key;

  // Status: a run in flight, a run that failed, a schedule that held.
  const status = $("#bookStatus");
  const fresh = upStatus(st, st.subject
    ? `Writing the house book — ${titleOf(st.subject)}…`
    : "Writing the house book…");
  fresh.id = "bookStatus";
  if (status) status.replaceWith(fresh);
  const add = $("#bookAdd");
  if (add) add.disabled = !!st.running;

  // ⋯: sharing a copy, which is a rarer thing than reading or adding.
  const moreHost = $("#bookMoreHost");
  if (moreHost) {
    moreHost.textContent = "";
    if (book) {
      moreHost.appendChild(cardMenuButton(() => bookMenuItems(upState.book || {})));
    }
  }

  // The meta line: when, what was left out, and the safety sentence a
  // sitter is told too — on screen whether or not the book is shared.
  const meta = $("#bookMeta");
  meta.textContent = "";
  const line = el("p", "upline muted");
  if (book && book.at) {
    line.appendChild(el("span", null, `Updated ${timeAgo(new Date(book.at * 1000).toISOString())}`));
    if (book.uncited) {
      line.appendChild(el("span", null, ` · ${book.uncited} sentence${book.uncited === 1 ? "" : "s"} `
        + "left out for citing nothing brAIn could check"));
    }
    if (st.left_out_off) {
      line.appendChild(el("span", null, " · " + (st.left_out_off === 1
        ? "1 line not shown: its automation is switched off"
        : `${st.left_out_off} lines not shown: their automations are switched off`)));
    }
    line.appendChild(el("span", null, " · "));
  }
  line.appendChild(el("span", "booksafe",
    "Every sentence names what it came from; codes and passwords are left out."));
  meta.appendChild(line);
  if (st.published) {
    const wrap = el("p", "upline muted uplink");
    wrap.appendChild(el("span", null, "Shared at "));
    const url = location.origin + st.published.path;
    const a = el("a", null, url);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener";
    wrap.appendChild(a);
    const revoke = el("button", "btn small ghost", "Stop sharing");
    tip(revoke, "Takes the link down: deletes the copy and changes the address, so "
      + "the old link stops working even for somebody who saved it");
    revoke.addEventListener("click", () => bookRevoke(revoke));
    wrap.appendChild(revoke);
    meta.appendChild(wrap);
  }

  const body = $("#bookBody");
  // A read while a run is going leaves a line being edited alone, or its
  // box would lose the caret (and a phone its keyboard) every few seconds.
  if (reading === true && body.querySelector(".bookedit")) return;
  body.textContent = "";
  const filters = $("#bookFilters");
  const sections = (book && book.sections) || [];
  const total = sections.reduce((n, sec) => n + sec.entries.length, 0);
  if (!book || !total) {
    filters.hidden = true;
    // Written, and every line of it is about something switched off: the
    // line above says so.
    if (!st.running && !st.left_out_off) {
      const empty = el("div", "bookempty");
      empty.appendChild(el("p", null, "No house book yet."));
      empty.appendChild(el("p", "muted",
        "Select Add info and leave the box blank, and brAIn writes one from your "
        + "automations, devices and what it has learned. Or type what you want "
        + "documented, and it writes that in."));
      body.appendChild(empty);
    }
    return;
  }
  filters.hidden = false;
  renderBookFilters(sections, titleOf);

  const filtering = !!(bookView.q || bookView.room || bookView.section);
  let shown = 0;
  for (const section of sections) {
    if (bookView.section && section.key !== bookView.section) continue;
    const entries = section.entries.filter((e) => bookEntryMatches(e));
    if (!entries.length) continue;
    shown += entries.length;
    const sec = el("section", "upbooksec");
    sec.dataset.section = section.key;
    const head = el("div", "booksechead");
    head.appendChild(el("h3", null, section.title));
    head.appendChild(el("span", "bookseccount", String(entries.length)));
    sec.appendChild(head);
    const ul = el("ul", "upbooklist");
    for (const entry of entries) ul.appendChild(bookEntryNode(entry));
    sec.appendChild(ul);
    // The chapter's own press sits under its lines, named for what it
    // does, so the head keeps the whole row for the chapter's title and
    // the press is never squeezed into a wrapped two-word block beside it.
    const more = el("button", "btn small ghost booksecadd", "Add to this section");
    tip(more, `Add to “${section.title}”, or have brAIn fill it in`);
    more.type = "button";
    more.disabled = !!st.running;
    more.addEventListener("click", () => openBookAdd(section.key));
    sec.appendChild(more);
    body.appendChild(sec);
  }
  if (!shown) {
    const none = el("div", "actempty");
    none.appendChild(document.createTextNode("Nothing in the house book matches. "));
    const clear = el("button", "btn-tertiary", "Clear the filters");
    clear.type = "button";
    clear.addEventListener("click", clearBookFilters);
    none.appendChild(clear);
    body.appendChild(none);
  }
  // The chapters nothing is written in yet, as presses: a book that is
  // meant to document the house says what it has not covered.
  if (!filtering) {
    const have = new Set(sections.map((sec) => sec.key));
    const missing = chapters.filter((c) => !have.has(c.key));
    if (missing.length) {
      const box = el("div", "bookgaps");
      box.appendChild(el("h3", null, "Not written yet"));
      const row = el("div", "bookgaprow");
      missing.forEach((c) => {
        const b = el("button", "pill", "＋ " + c.title);
        b.type = "button";
        b.disabled = !!st.running;
        b.addEventListener("click", () => openBookAdd(c.key));
        row.appendChild(b);
      });
      box.appendChild(row);
      body.appendChild(box);
    }
  }
}

function bookMenuItems(st) {
  const items = [];
  if (!st.published) {
    items.push(["↗", "Share a copy",
      "A private address Home Assistant serves, for a sitter's phone",
      () => upPress($("#bookAdd"), "book", "api/house_book/publish", null,
        () => "Shared — the link is under the title")]);
  } else {
    items.push(["⧉", "Copy the link", "The address of the shared copy",
      () => copyText(location.origin + st.published.path)
        .then((ok) => toast(ok ? "Link copied" : "Could not copy — the link is under the title"))]);
    items.push(["✕", "Stop sharing", "Deletes the copy and changes the address",
      () => bookRevoke(null)]);
  }
  items.push(["↻", "Rewrite the whole book",
    "One run over the house; the lines you wrote or corrected stay",
    () => startBookAdd("", "")]);
  return items;
}

function bookRevoke(btn) {
  if (!window.confirm("Delete the shared link? Anybody who has it loses the "
    + "house book; the book itself stays here.")) return;
  upPress(btn || $("#bookAdd"), "book", "api/house_book/revoke", null,
    () => "Link deleted — it no longer works");
}

function renderBookFilters(sections, titleOf) {
  const all = sections.flatMap((sec) => sec.entries.map((e) => ({ ...e, _sec: sec.key })));
  // The room picker, counted under the words and the chapter; the chapter
  // pills, counted under the words and the room. Each facet never counts
  // its own filter, so picking one never hides the others.
  const roomSel = $("#bookRoom");
  const rooms = new Map();
  all.filter((e) => (!bookView.section || e._sec === bookView.section)
    && bookEntryMatches(e, "room"))
    .forEach((e) => (e.rooms || []).forEach((r) => rooms.set(r, (rooms.get(r) || 0) + 1)));
  roomSel.textContent = "";
  const anyRoom = el("option", null, "Any room");
  anyRoom.value = "";
  roomSel.appendChild(anyRoom);
  [...rooms.keys()].sort((a, b) => a.localeCompare(b)).forEach((r) => {
    const opt = el("option", null, `${r} (${rooms.get(r)})`);
    opt.value = r;
    roomSel.appendChild(opt);
  });
  if (bookView.room && !rooms.has(bookView.room)) {
    const opt = el("option", null, bookView.room);
    opt.value = bookView.room;
    roomSel.appendChild(opt);
  }
  roomSel.value = bookView.room;
  roomSel.hidden = !rooms.size && !bookView.room;

  const host = $("#bookSecs");
  host.textContent = "";
  const counts = sections.map((sec) => ({
    id: sec.key, label: sec.title,
    count: sec.entries.filter((e) => bookEntryMatches(e)).length,
  })).filter((c) => c.count || c.id === bookView.section);
  const pills = [{ id: "", label: "Everything", count: counts.reduce((n, c) => n + c.count, 0) }]
    .concat(counts);
  const pick = el("select", "sel actkindsel");
  pick.setAttribute("aria-label", "Chapter");
  pills.forEach((k) => {
    const opt = el("option", null, `${k.label} (${k.count})`);
    opt.value = k.id;
    pick.appendChild(opt);
  });
  pick.value = bookView.section;
  pick.addEventListener("change", () => { bookView.section = pick.value; renderUpBook(); });
  host.appendChild(pick);
  pills.forEach((k) => {
    const on = bookView.section === k.id;
    const b = el("button", "pill" + (on ? " active" : ""));
    b.type = "button";
    b.appendChild(el("span", null, k.label));
    b.appendChild(el("span", "pillcount", String(k.count)));
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.addEventListener("click", () => {
      bookView.section = on && k.id ? "" : k.id;
      renderUpBook();
    });
    host.appendChild(b);
  });

  const box = $("#bookActive");
  box.textContent = "";
  const parts = [];
  if (bookView.q) parts.push(["Words", `“${bookView.q}”`, () => {
    bookView.q = ""; $("#bookSearch").value = "";
  }]);
  if (bookView.room) parts.push(["Room", bookView.room, () => { bookView.room = ""; }]);
  if (bookView.section) parts.push(["Chapter", titleOf(bookView.section),
    () => { bookView.section = ""; }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); renderUpBook(); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const clearAll = el("button", "btn-tertiary", "Clear all");
    clearAll.type = "button";
    clearAll.addEventListener("click", clearBookFilters);
    box.appendChild(clearAll);
  }
}

function clearBookFilters() {
  bookView.q = ""; bookView.room = ""; bookView.section = "";
  const i = $("#bookSearch"); if (i) i.value = "";
  renderUpBook();
}

// A household id in the book's prose as the name a person knows it by, or
// failing that the words in its object id ("script.night_lights" → "night
// lights"): an id is never household text (1600). Only a real Home Assistant
// domain is read as an id, so "e.g" or "3.5" are left alone.
const BOOK_DOMAINS = "automation|script|scene|light|switch|sensor|binary_sensor|climate|"
  + "cover|fan|lock|media_player|input_boolean|input_number|input_select|input_text|"
  + "input_datetime|input_button|number|select|button|camera|vacuum|water_heater|"
  + "alarm_control_panel|valve|siren|humidifier|device_tracker|person|zone|update|"
  + "weather|sun|event|todo|calendar|remote|lawn_mower";
const BOOK_ID = new RegExp(`\\b(?:${BOOK_DOMAINS})\\.([a-z0-9_]+)\\b`, "g");
function bookPlain(text) {
  const names = state.names || {};
  return String(text || "").replace(BOOK_ID, (id, obj) =>
    (names[id] && names[id].name) ? names[id].name : obj.replace(/_/g, " "));
}

// What a citation chip says: the name of what the line came from. A fact's
// chip is the word for what it is and the fact's own sentence moves to a
// note under the line; anything else is cited by its name however long it
// is (the chip wraps), because a long automation name printed as a loose
// line under a generic "An automation" chip read as part of the sentence
// (#2285). The kind's word is for a source with no name. `note` is "" unless
// there is a fact's sentence to read.
const BOOK_KIND_WORDS = { automation: "An automation", script: "A script", scene: "A scene",
  area: "A room", entity: "A device", fact: "Something brAIn learned" };
function bookChip(src, entry) {
  let label = bookPlain(src.label || "").trim();
  // An automation or script with no name of its own is cited by its id.
  if (/^[a-z0-9]+(_[a-z0-9]+)+$/.test(label)) label = label.replace(/_/g, " ");
  const kind = String(src.key || "").split(":")[0];
  const kindWord = BOOK_KIND_WORDS[kind] || "";
  if (kind === "fact") {
    const same = String(entry.text || "").replace(/\W+/g, "").toLowerCase()
      === label.replace(/\W+/g, "").toLowerCase();
    return { name: kindWord, note: label && !same ? label : "" };
  }
  return { name: label || kindWord || "A source", note: "" };
}

// What Edit and Delete do to a line of the book. A house page's lines are
// drawn the same way and saved elsewhere (`PAGE_ACTS`).
const BOOK_ACTS = {
  gone: "Takes it out of the house book",
  save: async (entry, text) => {
    upState.book = { ...upState.book, ...await api(
      `api/house_book/entry/${encodeURIComponent(entry.id)}`,
      { method: "POST", body: JSON.stringify({ text }) }) };
  },
  remove: (entry) => bookDeleteEntry(entry),
};

// One line of the book: its words, what they came from, and the two
// presses every line has — correct it, or take it out — behind its ⋯.
function bookEntryNode(entry, acts = BOOK_ACTS) {
  const li = el("li", "bookentry");
  li.dataset.id = entry.id || "";
  if (bookView.editing && bookView.editing === entry.id) {
    const box = el("textarea", "bookedit");
    box.value = bookView.draft == null ? entry.text : bookView.draft;
    box.addEventListener("input", () => { bookView.draft = box.value; });
    box.rows = Math.min(6, Math.max(2, Math.ceil(entry.text.length / 70)));
    box.maxLength = 400;
    box.setAttribute("aria-label", "Edit this line");
    li.appendChild(box);
    const row = el("div", "bookeditrow");
    const save = el("button", "btn small primary", "Save");
    const cancel = el("button", "btn small ghost", "Cancel");
    save.addEventListener("click", async () => {
      const text = box.value.trim();
      if (!text) { toast("Type the line first — or Delete it"); return; }
      save.disabled = true;
      try {
        await acts.save(entry, text);
        bookView.editing = "";
        bookView.draft = null;
        renderUpBook();
        toast("Saved — a rewrite keeps your wording");
      } catch (e) { save.disabled = false; toast(e.message); }
    });
    cancel.addEventListener("click", () => {
      bookView.editing = "";
      bookView.draft = null;
      renderUpBook();
    });
    box.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") cancel.click();
      if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) save.click();
    });
    row.append(save, cancel);
    li.appendChild(row);
    // Caret to the end on open, unless somebody is already in the box: moving
    // their selection would turn a replace into an append.
    setTimeout(() => {
      if (document.activeElement === box) return;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }, 0);
    return li;
  }
  const line = el("span", "booktext", bookPlain(entry.text));
  li.appendChild(entry.edited ? ownWords(line) : line);
  // Under the sentence, one row: where it came from, then ⋯ holding Edit
  // and Delete — so the sentence has the card's whole width and is never
  // squeezed into a column beside two icons.
  const foot = el("div", "bookfoot");
  const chips = el("span", "upchips");
  const notes = [];
  // Every fact's chip reads the same, and what tells two of them apart is
  // each one's own sentence: a chip already on the line is not drawn again.
  const cited = new Set();
  for (const src of entry.sources || []) {
    const chip = bookChip(src, entry);
    if (!cited.has(chip.name)) {
      chips.appendChild(el("span", "upchip" + (src.key === "you" ? " you" : ""), chip.name));
    }
    cited.add(chip.name);
    if (chip.note) notes.push(chip.note);
  }
  // A fact's own sentence is ordinary text under the line.
  notes.forEach((n) => li.appendChild(ownWords(el("p", "booknote", n))));
  if (entry.edited) chips.appendChild(el("span", "upchip you", "Edited by you"));
  if (entry.off) chips.appendChild(el("span", "upchip off", entry.off));
  foot.appendChild(chips);
  const menu = cardMenuButton([
    ["✎", "Edit this line", "Correct the words; a rewrite keeps your wording",
      () => { bookView.editing = entry.id; bookView.draft = null; renderUpBook(); }],
    ["✕", "Delete this line", acts.gone,
      () => acts.remove(entry)],
  ]);
  menu.classList.add("bookact");
  menu.setAttribute("aria-label", "Edit or delete this line");
  foot.appendChild(menu);
  li.appendChild(foot);
  return li;
}

async function bookDeleteEntry(entry) {
  if (!window.confirm("Take this line out of the house book?")) return;
  try {
    upState.book = { ...upState.book, ...await api(
      `api/house_book/entry/${encodeURIComponent(entry.id)}`,
      { method: "POST", body: JSON.stringify({ delete: true }) }) };
    renderUpBook();
    toast("Taken out");
  } catch (e) { toast(e.message); }
}

// The Add info box, for the whole book or one chapter.
function openBookAdd(section) {
  const st = upState.book || {};
  const chapters = bookChapters(st);
  bookView.addFor = section || "";
  const title = section ? (chapters.find((c) => c.key === section) || {}).title : "";
  $("#bookAddTitle").textContent = title ? `Add to “${title}”` : "Add to the house book";
  const sel = $("#bookAddSec");
  sel.textContent = "";
  const auto = el("option", null, "Let brAIn choose");
  auto.value = "";
  sel.appendChild(auto);
  chapters.forEach((c) => {
    const opt = el("option", null, c.title);
    opt.value = c.key;
    sel.appendChild(opt);
  });
  sel.value = section || "";
  $("#bookAddSecRow").hidden = !!section;
  $("#bookAddText").value = "";
  syncBookAdd();
  openBox("#bookAddModal");
  setTimeout(() => $("#bookAddText").focus(), 50);
}

function syncBookAdd() {
  const text = $("#bookAddText").value.trim();
  const section = bookView.addFor || $("#bookAddSec").value;
  const where = section ? "this chapter" : "the book";
  $("#bookAddGo").textContent = text ? "Add" : (section ? "Fill it in" : "Write the book");
  $("#bookAddAsIs").hidden = !text;
  $("#bookAddHint").textContent = text
    ? "brAIn writes this into the book in plain sentences, cited to you — one Claude run."
    : `Leave it blank and brAIn fills ${where} in from your automations, devices `
      + "and what it has learned — one Claude run. Lines you wrote or corrected stay.";
}

async function startBookAdd(text, section) {
  const btn = $("#bookAdd");
  const data = await upPress(btn, "book", "api/house_book/add", { text, section },
    () => (text ? "Adding it — a minute or so" : "Writing — it takes a minute or two"));
  if (data) closeBox("#bookAddModal");
}

$("#bookAdd")?.addEventListener("click", () => openBookAdd(""));
$("#bookAddClose")?.addEventListener("click", () => closeBox("#bookAddModal"));
$("#bookAddModal")?.addEventListener("click", (ev) => {
  if (ev.target === $("#bookAddModal")) closeBox("#bookAddModal");
});
$("#bookAddText")?.addEventListener("input", syncBookAdd);
$("#bookAddSec")?.addEventListener("change", syncBookAdd);
$("#bookAddGo")?.addEventListener("click", () => startBookAdd(
  $("#bookAddText").value.trim(), bookView.addFor || $("#bookAddSec").value));
$("#bookAddAsIs")?.addEventListener("click", async () => {
  const text = $("#bookAddText").value.trim();
  if (!text) return;
  const section = bookView.addFor || $("#bookAddSec").value || "other";
  try {
    upState.book = { ...upState.book, ...await api("api/house_book/write", {
      method: "POST", body: JSON.stringify({ text, section }) }) };
    closeBox("#bookAddModal");
    renderUpBook();
    toast("Added as written");
  } catch (e) { toast(e.message); }
});
(function wireBookSearch() {
  const input = $("#bookSearch");
  if (!input) return;
  input.addEventListener("input", () => { bookView.q = input.value.trim(); renderUpBook(); });
  $("#bookRoom").addEventListener("change", (ev) => {
    bookView.room = ev.currentTarget.value;
    renderUpBook();
  });
})();

// The names-and-rooms table and the assessed updates are cards in Today's
// queue (makeTidyCard / makeUpdateCard); the overnight check and the access
// review are ⚙ › Diagnostics'. Nothing of the Upkeep pane is left but the
// house book above, which House › House book renders.

// ------------------------------------------------------------ the house now
// The words for what the house is doing (`/api/situation`, built by
// `panel/situation.py`), read by House › What happened's top line. The
// situation panel and calendar picker that sat over the old Findings feed
// are gone: the line is What happened's, the calendars are ⚙ › Sources'.
// The mode is a WORD and never a colour alone.
const HOUSE_MODE_WORDS = {
  home: "Someone's home",
  away: "Nobody's home",
  asleep: "Settled for the night",
  waking: "Waking up",
  guests: "Guests are here",
  unknown: "Not sure what the house is doing",
};
// ---------------------------------------------------------------------------
// Who hears what, when — the household's notification sentence (W2D)
// ---------------------------------------------------------------------------
//
// One sentence in the household's own words, saved on change like every
// other control in ⚙, and under it the lines a learned suggestion added —
// each on its own row with its own Remove, because a clause spliced into
// somebody's sentence is one they cannot find again to take out. The box
// is not overwritten while it has focus: `refreshOpenSettings` already
// skips a dialog with focus inside it, and a save re-renders only after
// the change that triggered it has landed.
// The severity floor the house set, in words: what reaches a phone. A
// function with its own table, so ⚙'s summary row can say it whenever it
// is drawn.
function notifyFloorWords(level) {
  const words = {
    critical: "urgent alerts only",
    serious: "serious problems and urgent alerts",
    warning: "smaller problems, serious problems and urgent alerts",
    info: "everything brAIn finds",
  };
  return words[level] || words.critical;
}

// The rule as it stands, in plain words: the level, then what is added to
// it (#1598).
function notifyRuleWords(settings) {
  const policy = String(settings.notify_policy || "").trim();
  const extra = Array.isArray(settings.notify_policy_learned)
    ? settings.notify_policy_learned.length : 0;
  let said = "Right now: brAIn notifies you about "
    + `${notifyFloorWords(settings.notify_level || settings.notify_min_severity)}.`;
  if (policy) said += ` It also follows your note, \u201c${policy}\u201d.`;
  if (extra) said += ` ${extra === 1 ? "1 line" : `${extra} lines`} added from your answers also apply.`;
  return said;
}

// What "Say urgent problems aloud" says at this alert level. Only a serious
// problem that is under the most urgent ones is spoken (`household.speakable`),
// so at "Urgent only" nothing is, and with nobody to notify nothing is sent
// or said at all.
let notifySends = true;

function speaksAt(level) {
  return notifySends && ["serious", "warning", "info"].includes(level);
}

function speakWords(level) {
  if (!notifySends) return "Nothing is said aloud while notifications go to nobody. Choose a phone first.";
  if (!speaksAt(level)) {
    return "Nothing is said aloud at \u201cUrgent only\u201d: those alerts ring your phone instead. "
      + "To hear problems aloud, choose \u201cSerious problems too\u201d under What may notify you.";
  }
  return "Serious problems that should not wait, such as an app that crashed or a nearly full disk, on "
    + "the voice satellite in the room somebody is in and on your phone. Never in quiet hours. "
    + (level === "serious" ? "The most urgent alerts" : "The most urgent alerts and smaller problems")
    + " go to your phone only.";
}

function paintSpeakHint() {
  $("#setSpeakHint").textContent = speakWords($("#setNotifyLevel").value);
}

function renderNotifyPolicy(settings) {
  // Speaking first is strictly opt-in, so only an explicit true ticks it:
  // a setting that arrived missing or malformed reads as off.
  const speak = $("#setSpeakFirst");
  if (speak) speak.checked = settings.speak_first === true;
  const box = $("#setNotifyPolicy");
  if (!box) return;
  if (document.activeElement !== box) box.value = settings.notify_policy || "";
  // The level: the one pressed here, else the add-on option's, which is
  // what decides until somebody presses one (#1598).
  const level = $("#setNotifyLevel");
  if (level) {
    const chosen = String(settings.notify_level || "");
    level.value = chosen || String(settings.notify_min_severity || "critical");
    if (!level.value) level.value = "critical";
    paintChoices("setNotifyLevel");
  }
  paintSpeakHint();
  // The rule as it stands, in words, before the box that refines it.
  const now = $("#setNotifyNow");
  if (now) now.textContent = notifyRuleWords(settings);
  const list = $("#setNotifyLearned");
  const learned = Array.isArray(settings.notify_policy_learned)
    ? settings.notify_policy_learned : [];
  list.textContent = "";
  list.classList.toggle("hidden", !learned.length);
  if (!learned.length) return;
  // On the page, not behind a disclosure: these lines change what reaches
  // somebody's phone, and a fold naming how many was one more thing in ⚙
  // nobody opened. Each is its own row with its own Remove.
  list.appendChild(el("p", "setlearnedhead", learned.length === 1
    ? "1 line added from your answers"
    : `${learned.length} lines added from your answers`));
  learned.forEach((item) => {
    const row = el("div", "setlearnedrow");
    row.appendChild(ownWords(el("span", "setlearnedtext", item.clause || "")));
    const remove = ownWords(el("button", "btn ghost", "Remove"));
    remove.type = "button";
    remove.setAttribute("aria-label", "Remove: " + (item.clause || ""));
    remove.addEventListener("click", () => {
      const keep = learned.filter((c) => c.id !== item.id);
      saveSettings({ notify_policy_learned: keep }, "Removed — that line no longer applies");
    });
    row.appendChild(remove);
    list.appendChild(row);
  });
}

$("#setNotifyLevel").addEventListener("change", () => {
  const id = $("#setNotifyLevel").value;
  paintSpeakHint();
  saveSettings({ notify_level: id }, `Saved — brAIn will notify you about ${notifyFloorWords(id)}`);
});

// ⚙ › Notifications: the phone, the quiet hours, the morning brief and the
// weekly report. They are the add-on's own options, so each change is
// written there and the page repaints from what was really stored.
async function loadNotifySetup() {
  const note = $("#setNotifyServiceNote");
  try {
    paintNotifySetup(await api("api/notify/setup"));
  } catch (e) {
    note.textContent = "Could not read where notifications go: " + e.message;
  }
}

let notifyPhones = null;

function paintNotifySetup(d) {
  // A save answers with the stored values only; the list of phones is the
  // one the section opened with.
  if (d.candidates) notifyPhones = d;
  const list = (notifyPhones && notifyPhones.candidates) || [];
  const sel = $("#setNotifyService");
  sel.textContent = "";
  const add = (value, text) => {
    const o = el("option", null, text);
    o.value = value;
    sel.appendChild(o);
  };
  add("", "Nobody");
  list.forEach((c) => add(c.service, c.label || c.service));
  // Set by hand to something Home Assistant does not list right now: shown
  // as it is, never swapped for "Nobody".
  if (d.service && !list.some((c) => c.service === d.service)) add(d.service, d.service);
  sel.value = d.service || "";
  sel.disabled = false;
  const failed = (notifyPhones && notifyPhones.error) || "";
  $("#setNotifyServiceNote").textContent = !list.length
    ? (failed ? `${failed}, so your phones are not listed.`
      : "No phone found. Install the Home Assistant app on a phone and sign in, and it appears here.")
    : d.sends ? "" : "Everything brAIn finds is still in Insights.";
  // A phone named only in the table below is somewhere to send as well.
  $("#setNotifyPhone").hidden = !d.sends;
  notifySends = d.sends === true;
  paintSpeakHint();
  $("#setBriefRow").hidden = !d.info_sends;
  $("#setWeeklyRow").hidden = !d.info_sends;
  hourOptions($("#setQuietStart"), d.notify_quiet_start);
  hourOptions($("#setQuietEnd"), d.notify_quiet_end);
  $("#setBrief").checked = d.morning_brief === true;
  $("#setWeekly").checked = d.weekly_report === true;
  $("#setWeeklyDayRow").hidden = !d.info_sends || d.weekly_report !== true;
  $("#setWeeklyDay").value = d.weekly_report_day || "sunday";
  paintNotifyKinds(d);
}

async function saveNotifySetup(change, said) {
  try {
    const stored = await api("api/notify/setup", { method: "POST", body: JSON.stringify(change) });
    paintNotifySetup(stored);
    toast(typeof said === "function" ? said(stored) : said);
    // The section list and the rule in words name the phone too.
    renderSettingsForm(await api("api/settings"));
  } catch (e) {
    toast(e.message);
    loadNotifySetup();
  }
}

$("#setNotifyService").addEventListener("change", (ev) => {
  const sel = ev.target;
  const name = sel.options[sel.selectedIndex].textContent;
  saveNotifySetup({ service: sel.value }, (d) => (sel.value
    ? `Saved: notifications go to ${name}`
    : d.sends ? "Saved: only the kinds with a phone of their own are sent"
      : "Saved: brAIn sends no notifications"));
});
[["setQuietStart", "notify_quiet_start"], ["setQuietEnd", "notify_quiet_end"]].forEach(([id, key]) =>
  $("#" + id).addEventListener("change", (ev) =>
    saveNotifySetup({ [key]: ev.target.value }, "Saved quiet hours")));
$("#setBrief").addEventListener("change", (ev) =>
  saveNotifySetup({ morning_brief: ev.target.checked },
    ev.target.checked ? "The morning brief is on" : "The morning brief is off"));
$("#setWeekly").addEventListener("change", (ev) =>
  saveNotifySetup({ weekly_report: ev.target.checked },
    ev.target.checked ? "The weekly report is on" : "The weekly report is off"));
$("#setWeeklyDay").addEventListener("change", (ev) =>
  saveNotifySetup({ weekly_report_day: ev.target.value }, "Saved the weekly report day"));

$("#setNotifyPolicy").addEventListener("change", async () => {
  const saved = $("#setNotifySaved");
  const data = await saveSettings({ notify_policy: $("#setNotifyPolicy").value.trim() },
    "Saved — brAIn will time and word notifications by it");
  // The page says it too, where the box is: a toast is gone before it is read.
  if (saved) saved.textContent = data
    ? "Saved. brAIn will time and word notifications by it."
    : "Not saved. Press outside the box to try again.";
});

$("#setSpeakFirst").addEventListener("change", () => {
  const on = $("#setSpeakFirst").checked;
  saveSettings({ speak_first: on }, on
    ? speaksAt($("#setNotifyLevel").value)
      ? "On — a serious problem is said aloud where somebody is, and sent to the phone"
      : "On, but nothing is said aloud yet. The switch says why"
    : "Off — problems go to the phone only");
});

// ---------------------------------------------------------------------------
// Every change is a contract: what a plan will do, exactly; the restore a
// fix's calls can be undone with; and what the acting half has done lately.
// ---------------------------------------------------------------------------

// The typed half of a plan, under its steps: why it cannot be applied, what
// will be different, how brAIn will check it held, and — for an edit to an
// automation — the exact bytes it will change and what a replay of the
// old and new config says. Every sentence here is the server's; this only
// lays them out.
function planContract(box, plan) {
  if (plan.ops_refused) box.appendChild(el("p", "findrisk", plan.ops_refused));
  if (!plan.can_fix) return;
  if (plan.expected_effect) {
    box.appendChild(el("p", "planeffect", `Once it works: ${plan.expected_effect}`));
  }
  (plan.preview || []).forEach((p) => {
    if (!p || !p.diff) return;
    const det = el("details", "plandiff");
    det.appendChild(el("summary", null, "The exact change to automations.yaml"));
    det.appendChild(el("pre", null, p.diff));
    box.appendChild(det);
    const line = planReplayLine(p);
    if (line) box.appendChild(el("p", "planreplay", line));
  });
  if (plan.verify_text) box.appendChild(el("p", "planverify", plan.verify_text));
}

function planReplayLine(p) {
  const r = p.replay;
  if (p.replay_note) return p.replay_note;
  if (!r) return "";
  if (r.refused || r.error) return `brAIn could not replay it: ${r.error || "unknown"}`;
  const days = Math.round(r.days ?? 7);
  const after = r.would_run ?? 0;
  const was = p.replay_before;
  const times = (n) => `${n} ${n === 1 ? "time" : "times"}`;
  if (was && !was.refused && !was.error) {
    return `Over the last ${days} days it ran ${times(was.would_run ?? 0)} as it `
      + `is; with this change it would have run ${times(after)}.`;
  }
  return `Over the last ${days} days the changed automation would have run ${times(after)}.`;
}

// A press, never a timer: the server sets each entity back to the state the
// chokepoint recorded before brAIn's call, then reads it again and answers
// per entity. Refusals (protected, less secure, a reading) come back as
// lines too, so the toast is the summary and the card carries the detail.
function addRestoreButton(f, add, btns) {
  const b = add(el("button", "btn small ghost", "⟲  Put them back"));
  tip(b, "Set what brAIn's service calls changed back to how brAIn recorded "
    + "it before. Each entity answers for itself; you press this, brAIn "
    + "never does it on its own.");
  b.addEventListener("click", async () => {
    btns.forEach((x) => { x.disabled = true; });
    try {
      const data = await api(`api/finding/${f.ts}/restore`, { method: "POST" });
      takeFindings(data);
      syncFeed();
      renderFindings();
      const back = (data.restored || []).filter((r) => r.restored).length;
      const total = (data.restored || []).length;
      toast(`Put back ${back} of ${total} — the card says which`);
    } catch (e) {
      toast("Could not put them back: " + e.message);
      btns.forEach((x) => { x.disabled = false; });
    }
  });
}

function actingDiagRows(d) {
  const a = (d && d.acting) || null;
  if (!a) return [];
  if (a.error) return [diagRow("Changes and the action gate", esc(a.error), true)];
  const iv = a.interventions || {};
  // Kept across restarts and updates, for up to 30 days.
  const counted = (d && d.counted) || {};
  const g = counted.gate || a.gate || {};
  const t = a.tripwire || {};
  const fu = { ...(a.followup || {}), ...(counted.followup || {}) };
  const since = counted.since
    ? ` since ${esc(shortDate(new Date(`${counted.since}T12:00:00`).getTime() / 1000))}` : "";
  const items = [
    `<li>${iv.rows ?? 0} change${iv.rows === 1 ? "" : "s"} brAIn made: `
      + `${iv.watching ?? 0} being watched, ${iv.held ?? 0} held, `
      + `${iv.regressed ?? 0} came back, ${iv.could_not_check ?? 0} could not be checked`
      + (iv.next_look_at ? ` — next look ${esc(timeUntil(iv.next_look_at))}` : "")
      + "</li>",
    `<li>Follow-up looks${since}: ${fu.looks ?? 0} taken, ${fu.deferred ?? 0} held by a gate`
      + (fu.last_error ? ` — <i>${esc(fu.last_error)}</i>` : "") + "</li>",
    `<li>Action gate${since}: ${g.asked ?? 0} asked — ${g.allow ?? 0} let through, `
      + `${g.ask ?? 0} asked you, ${g.deny ?? 0} refused (${g.fast_path ?? 0} with no `
      + `model, ${g.undecided ?? 0} undecided)</li>`,
    `<li>Tripwire: ${t.entities ? `${t.entities} guarded` : "none set up"}`
      + (t.tripped ? `, tripped ${t.tripped} time${t.tripped === 1 ? "" : "s"}` : "")
      + (t.file_error ? ` — <i>${esc(t.file_error)}</i>` : "") + "</li>",
  ];
  const hr = a.house_rules || {};
  items.push(`<li>House rules: ${hr.rules ? `${hr.compiled ?? 0} of ${hr.rules} `
    + "checked on every action" : "none written"}`
    + ((hr.not_compiled || []).length ? ` — <i>not understood: `
      + `${(hr.not_compiled || []).map(esc).join("; ")}</i>` : "")
    + (hr.error ? ` — <i>${esc(hr.error)}</i>` : "") + "</li>");
  const button = t.entities ? "" : '<button class="btn small" id="tripwireMake">'
    + 'Make a tripwire entity</button> '
    + '<span class="hint">Nothing should ever act on it.</span>';
  return [diagRow("Changes and the action gate",
    `<ul>${items.join("")}</ul>${button}`,
    !!(iv.error || t.file_error || hr.error))];
}

// House rules, in ⚙ → Permissions. Read when that section opens; saved by
// a press, because a rule is compiled once (one Claude run) on the save.
async function loadSetHouseRules() {
  const box = $("#setHouseRules");
  if (!box || document.activeElement === box) return;
  try {
    const data = await api("api/house-rules");
    box.value = (data.rules || []).map((r) => r.text).join("\n");
    const missed = (data.rules || []).filter((r) => r.compiled === false);
    $("#setHouseRulesNote").textContent = missed.length
      ? `${missed.length} not understood: ${missed[0].error || missed[0].text}` : "";
  } catch (err) { /* the box stays as it was; saving still works */ }
}

$("#setHouseRulesSave").addEventListener("click", async () => {
  const btn = $("#setHouseRulesSave");
  const rules = $("#setHouseRules").value.split("\n").map((t) => t.trim())
    .filter(Boolean);
  btn.disabled = true;
  try {
    const data = await api("api/house-rules", {
      method: "POST", body: JSON.stringify({ rules }) });
    const missed = (data.rules || []).filter((r) => !r.compiled);
    $("#setHouseRulesNote").textContent = missed.length
      ? `${missed.length} not understood: ${missed[0].error}` : "";
    toast(missed.length
      ? `Saved — ${missed.length} not understood: ${missed[0].error}`
      : "House rules saved");
    if (advancedLoaded) loadDiagnostics();
  } catch (err) {
    toast("Could not save the rules: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------- ⚙ › Scheduled events
//
// Everything that is set to happen (`areas/scheduled.py`): the timed actions,
// and beside them the holds, held messages, snoozed cards and brAIn's own
// nightly jobs. `GET api/scheduled` is the whole screen, and a Stop answers
// with it again. It is read every few seconds only while it is the section on
// screen, and the rows are redrawn only when what they say has changed, so
// a refresh never takes a press or the focus from under somebody.

let schedTimer = null;
const SCHED_POLL_MS = 5000;
const SCHED_VIA = { voice: "by voice", chat: "in the chat", terminal: "in the terminal",
                    panel: "in brAIn", morph: "on the dashboard", reply: "in a reply",
                    connector: "from the Claude app", service: "from Home Assistant" };

// "9:05 PM" today, the day in front of it on any other.
function schedClock(epoch) {
  const today = new Date(epoch * 1000).toDateString() === new Date().toDateString();
  return today ? fmtClock(epoch) : fmtDayClock(epoch);
}

function schedIn(epoch) {
  const s = Math.round(epoch - Date.now() / 1000);
  if (s <= 0) return "now";
  if (s < 60) return "in less than a minute";
  const m = Math.round(s / 60);
  if (m < 60) return `in ${m} minute${m === 1 ? "" : "s"}`;
  const h = Math.floor(m / 60);
  if (h >= 24) return `in ${Math.round(h / 24)} day${h < 36 ? "" : "s"}`;
  return `in ${h} hour${h === 1 ? "" : "s"}${m % 60 ? ` ${m % 60} min` : ""}`;
}

function paintSchedSummary(waiting, nextAt) {
  setSummary("setSumScheduled", !waiting ? "No timed actions"
    : `${waiting} timed action${waiting === 1 ? "" : "s"}`
      + (nextAt ? ` · next at ${schedClock(nextAt)}` : ""));
}

const SCHED_STEP = { done: "done", failed: "could not be done", skipped: "not done",
                     missed: "missed", stopped: "cancelled" };

// Where a step has got to. One that did not work says why (once, where the
// whole task failed of it), and when brAIn tries it again.
function schedStep(s, t) {
  const why = s.error && s.error !== t.error ? `: ${String(s.error).replace(/\.$/, "")}` : "";
  if (s.status !== "pending") return `${SCHED_STEP[s.status] || s.status}${why}`;
  return s.next_try ? `not yet${why}. Trying again ${schedIn(s.next_try)}` : schedIn(s.at);
}

function schedSteps(t) {
  return "<ul>" + t.steps.map((s) => `<li>${esc(schedClock(s.at))}: ${esc(s.does)}`
    + ` (${esc(schedStep(s, t))})</li>`).join("") + "</ul>";
}

function schedAsked(t) {
  return t.created ? `Asked ${SCHED_VIA[t.via] ? SCHED_VIA[t.via] + " " : ""}at ${
    schedClock(t.created)}` : "";
}

// How one ended, in a sentence, with the reason when it did not go to plan.
function schedEnding(t) {
  const at = t.ended_at ? ` at ${schedClock(t.ended_at)}` : "";
  const why = t.error ? `: ${String(t.error).replace(/\.$/, "")}` : "";
  if (t.status === "failed") return { bad: true, text: `Failed${at}${why}.` };
  if (t.status === "missed") return { bad: true, text: `Missed${why}.` };
  // A stop whose ending did not work left something on: that is a failure.
  if (t.status === "stopped") return { bad: !!t.error, text: `Stopped${at}${why}.` };
  return { bad: false, text: `Done${at}.` };
}

// What somebody wrote themselves, a message or what they asked for, is left
// out of the development loop's pictures (`data-private`).
const SCHED_OWN = ["message", "one_off", "card"];
const SCHED_AT = { message: "Goes out", card: "Comes back", job: "Starts" };

// One that brAIn does not time itself: what, when, and the words its own
// store uses for ending it.
function schedOther(r) {
  const word = SCHED_AT[r.kind] ? `${SCHED_AT[r.kind]} ` : "";
  const when = !r.at ? (r.kind === "message" ? "Goes out when the house is up." : "")
    : r.at * 1000 <= Date.now() ? "Due now." : `${word}${schedClock(r.at)} (${schedIn(r.at)}).`;
  const since = r.since ? `Held since ${schedClock(r.since)}.` : "";
  const own = SCHED_OWN.includes(r.kind) ? " data-private" : "";
  return `<div class="schedrow"><div><b${own}>${esc(r.title)}</b>`
    + (when && !r.skipped ? `<div>${esc(when)}</div>` : "")
    + `<p class="schedmeta"${own}>${esc([r.note, since].filter(Boolean).join(" "))}</p>`
    + `</div><button type="button" class="btn" data-sched-stop="${esc(r.id)}"`
    + ` aria-label="${esc(r.stop)}: ${esc(r.title)}">${esc(r.stop)}</button></div>`;
}

function schedRow(t) {
  if (t.kind) return schedOther(t);
  const asked = schedAsked(t);
  if (t.can_stop) {
    const after = t.status === "running" && t.stop_runs
      ? `Stopping it does this at once: ${t.stop_runs}.` : "";
    return `<div class="schedrow"><div><b>${esc(t.title)}</b>${schedSteps(t)}`
      + [after, asked].filter(Boolean).map((w) => `<p class="schedmeta">${esc(w)}</p>`).join("")
      + `</div><button type="button" class="btn" data-sched-stop="${Number(t.id)}"`
      + ` aria-label="${t.trying ? "Stop trying" : "Stop"}: ${esc(t.title)}">${
        t.trying ? "Stop trying" : "Stop"}</button></div>`;
  }
  const end = schedEnding(t);
  return `<div class="schedrow"><div><b>${esc(t.title)}</b>`
    + `<div${end.bad ? ' class="schedbad"' : ""}>${esc(end.text)}</div>`
    + (t.steps.length > 1 ? schedSteps(t) : "")
    + (asked ? `<p class="schedmeta">${esc(asked)}</p>` : "") + "</div></div>";
}

function schedPut(host, html) {
  if (!host || host.dataset.drawn === html) return;
  const held = host.contains(document.activeElement)
    ? document.activeElement.dataset.schedStop : "";
  host.innerHTML = html;
  host.dataset.drawn = html;
  const again = held && host.querySelector(`[data-sched-stop="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function paintScheduled(data) {
  const tasks = data.tasks || [];
  const done = data.finished || [];
  const others = data.rows || [];
  const jobs = others.filter((r) => r.kind === "job");
  // Soonest first, whoever keeps it; one with no known time comes last.
  const when = (r) => (r.kind ? r.at : r.next_at) || Infinity;
  const waiting = [...tasks, ...others.filter((r) => r.kind !== "job")]
    .sort((a, b) => (when(a) === when(b) ? 0 : when(a) - when(b)));
  const group = (rows) => `<div class="setgroup">${rows.map(schedRow).join("")}</div>`;
  schedPut($("#schedWaiting"), waiting.length ? group(waiting)
    : '<p class="hint">Nothing is waiting. Say or type something like “turn off the '
      + "lamp in five minutes” and it is listed here until it is done.</p>");
  schedPut($("#schedJobs"), jobs.length ? group(jobs) : "");
  $("#schedJobsHead").hidden = !jobs.length;
  schedPut($("#schedDone"), done.length ? group(done) : "");
  $("#schedDoneHead").hidden = !done.length;
  $("#schedNote").textContent = data.missing || "";
  paintSchedSummary(tasks.length, tasks.length ? tasks[0].next_at : 0);
}

const schedShown = () => currentView === "settings" && !$("#setsecScheduled").hidden;

async function loadScheduled() {
  clearTimeout(schedTimer);
  if (!document.hidden) {
    try {
      paintScheduled(await api("api/scheduled"));
    } catch (e) {
      // What is drawn stays, and says that it may be behind.
      $("#schedNote").textContent = "brAIn could not read this list just now. Trying again.";
      const first = $("#schedWaiting");
      if (!first.dataset.drawn) first.textContent = "";
    }
  }
  clearTimeout(schedTimer);
  // Leaving the section is the end of the refresh; coming back starts it.
  schedTimer = setTimeout(() => { if (schedShown()) loadScheduled(); }, SCHED_POLL_MS);
}

$("#setsecScheduled").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-sched-stop]");
  if (!btn) return;
  btn.disabled = true;
  try {
    const out = await api("api/scheduled/stop", {
      method: "POST", body: JSON.stringify({ id: btn.dataset.schedStop }) });
    toast(out.say || "Stopped.", out.undo);
    paintScheduled(out);
  } catch (e) {
    let why = e.message;
    try { why = JSON.parse(e.message).error || why; } catch (x) { /* plain words already */ }
    toast(`Could not stop it: ${why}`);
    loadScheduled();
  } finally {
    btn.disabled = false;
  }
});

