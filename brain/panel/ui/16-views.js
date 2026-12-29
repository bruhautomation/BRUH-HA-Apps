// ---------------------------------------------------------------- views
// Insights / Ask / Memory, and the Guide behind ⚙. The Memory pane reuses the
// knowledge dialog's markup verbatim — it is relocated out of the modal at
// startup rather than duplicated, so every id (and every handler bound to
// one) keeps working untouched. The insight cards are the pane the panel
// lands on.
let currentView = "insights";
// The groups that navigate on the segmented control under the bar, and the
// panes in each, in the order the control shows them.
const SEG_GROUPS = {
  insights: ["insights", "findings", "notes", "archive"],
  memory: ["memory", "people", "activity", "housebook"],
};

// Which of the three tabs a pane lives under: a tab is a group. Read off the
// markup rather than written down twice — `data-group` on each sub-tab is
// the one place the grouping is spelled.
function groupOf(name) {
  const sub = document.querySelector(`.subtab[data-view="${name}"]`);
  if (sub) return sub.dataset.group;
  for (const [g, views] of Object.entries(SEG_GROUPS)) {
    if (views.includes(name)) return g;
  }
  return "insights";
}
// The pane each group was last on, so pressing Ask after Memory brings the
// chat back rather than the group's opening pane; pressing the group you
// are already in goes to that opening pane.
const groupLast = {};

function syncTabs(name) {
  const group = groupOf(name);
  groupLast[group] = name;
  document.querySelectorAll(".viewtab").forEach((b) => {
    const on = b.dataset.group === group;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
  let shown = 0;
  document.querySelectorAll(".subtab").forEach((b) => {
    const mine = b.dataset.group === group && !b.classList.contains("gone");
    b.hidden = !mine;
    if (mine) shown++;
    b.classList.toggle("active", b.dataset.view === name);
    b.setAttribute("aria-selected", b.dataset.view === name ? "true" : "false");
  });
  // A strip with one button is a label, not navigation — and the two
  // groups with more than one pane navigate on their own segmented control.
  const strip = $("#subtabs");
  const show = shown >= 2 && !SEG_GROUPS[group];
  strip.hidden = !show;
  document.body.classList.toggle("has-subtabs", show);
}

// A strip of sections wider than the pane scrolls inside its pill. A side
// fades by as much of a name as is hidden there, at most `SEG_FADE_PX`, so
// the row's own few pixels of margin never dim the last name. The section
// you are on is brought clear of both fades when it is chosen (`reveal`) and
// when the row's width changes under it (a turned phone, a count arriving),
// never while somebody is scrolling the row.
const SEG_FADE_PX = 40;
let segSize = "";
function syncSegFade(reveal) {
  const box = document.querySelector("#segNav .segbtns");
  const pills = box ? [...box.querySelectorAll(".segbtn:not([hidden])")] : [];
  if (!pills.length) return;
  const size = `${box.scrollWidth}/${box.clientWidth}`;
  const b = box.getBoundingClientRect();
  const on = box.querySelector(".segbtn.active:not([hidden])");
  if (on && (reveal || size !== segSize) && box.scrollWidth > box.clientWidth) {
    // The browser stops at the row's own ends, where nothing fades.
    const r = on.getBoundingClientRect();
    const past = r.right - (b.right - SEG_FADE_PX);
    const short = b.left + SEG_FADE_PX - r.left;
    if (past > 0) box.scrollLeft += past;
    else if (short > 0) box.scrollLeft -= short;
  }
  segSize = size;
  const pad = parseFloat(getComputedStyle(pills[0]).paddingLeft) || 0;
  const hid = {
    l: b.left - pills[0].getBoundingClientRect().left - pad,
    r: pills[pills.length - 1].getBoundingClientRect().right - pad - b.right,
  };
  Object.entries(hid).forEach(([side, px]) =>
    box.style.setProperty(`--hid-${side}`, `${Math.max(0, Math.min(SEG_FADE_PX, px))}px`));
}
document.querySelector("#segNav .segbtns")?.addEventListener("scroll", () => syncSegFade(false),
  { passive: true });
window.addEventListener("resize", () => syncSegFade(false));

// The segmented control over the tab you are on. Shown on a group's panes
// and nowhere else — and not over the sign-in or first-run screens, which
// are not a place to navigate from.
function syncSegNav(name = currentView) {
  const seg = $("#segNav");
  if (!seg) return;
  const group = groupOf(name);
  const views = SEG_GROUPS[group];
  const gated = name === "findings" && $("#todaySetup") && !$("#todaySetup").hidden;
  const on = !!views && !gated;
  seg.hidden = !on;
  seg.dataset.group = group;
  document.body.classList.toggle("house-view", on && group === "memory");
  document.body.classList.toggle("seg-view", on);
  if (!on) return;
  const sel = $("#segNavSel");
  if (sel) sel.textContent = "";
  seg.querySelectorAll(".segbtn").forEach((b) => {
    const inGroup = b.dataset.group === group;
    const gone = b.classList.contains("gone");
    b.hidden = !inGroup || gone;
    const mine = b.dataset.view === name;
    b.classList.toggle("active", mine);
    b.setAttribute("aria-selected", mine ? "true" : "false");
    if (inGroup && !gone && sel) {
      const opt = el("option", null, viewName(b.dataset.view));
      opt.value = b.dataset.view;
      sel.appendChild(opt);
    }
  });
  if (sel) sel.value = name;
  syncSegFade(true);
}

// What a page is called, read off its own button, so a sentence that sends
// somebody there says what they will find. The label only: the count beside
// "Needs you" is not part of its name.
function viewName(view) {
  const b = document.querySelector(`#segNav .segbtn[data-view="${view}"]`);
  return b ? (b.childNodes[0] || b).textContent.trim() : "";
}

// ---------------------------------------------------------------- notes
// What brAIn has to say at length (#1902; `notes_store.py`): the weekly
// report and any other note, newest first, each body drawn by the page's
// own markdown renderer (everything escaped first). A phone is only told
// that a note is here, and its tap opens this pane (`?open=notes`). The
// Notes segment counts the notes that arrived since the pane was last
// opened; those are open and marked New, the older ones folded to their
// title and day. It is a running list (#2240): the weekly report and every
// note a conversation leaves (`brain note`, `POST /api/notes`) are kept
// side by side, and the heading counts them all. A note may ask one thing
// (`areas/notes.py`): the same question stands in Needs you, and the note
// shows what was answered, wherever that was. The newest few are drawn, with
// anything unread or still asking, and the rest are behind one press: brAIn's
// own list is under them, and years of notes would put it out of reach.
const notesState = { notes: null, unread: 0, seen: 0, error: "", shownSeen: null, at: 0,
  older: false };
const NOTES_POLL_MS = 60000;
const NOTES_SHOWN = 5;

async function refreshNotes(answered) {
  notesState.at = Date.now();
  try {
    const d = await api("api/notes");
    notesState.notes = Array.isArray(d.notes) ? d.notes : [];
    notesState.unread = Number(d.unread) || 0;
    notesState.seen = Number(d.seen) || 0;
    notesState.error = "";
  } catch (e) {
    notesState.error = e.message;
  }
  if (currentView === "notes") {
    // Opened: what was new stays marked New while the pane is up, and the
    // count goes.
    if (notesState.shownSeen === null) notesState.shownSeen = notesState.seen;
    if (notesState.unread) {
      notesState.unread = 0;
      api("api/notes/seen", { method: "POST" }).catch(() => {});
    }
    // Never under somebody typing an answer.
    const at = document.activeElement;
    if (answered === true || !(at && at.closest("#notesList .gapanswer"))) renderNotes();
  }
  syncNotesCount();
  refreshBacklog();
}

function syncNotesCount() {
  const seg = $("#segNotesCount");
  const n = notesState.unread;
  if (seg) { seg.textContent = n ? String(n) : ""; seg.hidden = !n; syncSegFade(false); }
}

function noteQuestion(q) {
  const box = el("div", "notequestion");
  box.appendChild(el("p", "noteasks", q.text));
  if (q.state === "open") {
    box.appendChild(gapAnswerBox(`f:${q.ts}`, `api/question/${q.ts}/answer`,
      { ...ASKED_ANSWER, options: q.options, after: () => refreshNotes(true) }, []));
    return box;
  }
  const said = el("p", "noteanswer", q.answer ? "You answered: "
    : q.state === "answered" ? "You answered this."
      : q.state === "not_applicable" ? "Closed without an answer."
        : "brAIn isn't asking this any more.");
  if (q.answer) said.appendChild(ownWords(el("b", null, q.answer)));
  box.appendChild(said);
  return box;
}

// The day a note put in later was written ("2026-12-14"), at the reader's noon
// so no zone moves it.
function noteDay(written) {
  const [y, m, d] = String(written).split("-").map(Number);
  return dateAt(new Date(y, m - 1, d, 12) / 1000);
}

// The words stay on the house's disk, so the toast's Undo is not the only way
// back (`brain note --restore`).
async function removeNote(n, btn) {
  btn.disabled = true;
  try {
    const d = await api(`api/notes/${n.id}/remove`, { method: "POST" });
    toast("Note removed", d.undo);
    await refreshNotes(true);
    refreshFindings();
  } catch (e) {
    btn.disabled = false;
    toast(e.message);
  }
}

// A note's words, each sentence about something closed since greyed with the
// day it was closed after it. `settled` is [start, end, words] into the note:
// two marks go in before it is drawn and come out of the drawn text, so a
// sentence with bold or a link in it is still found.
function noteBody(body, text, settled) {
  let marked = "", at = 0;
  settled.forEach(([start, end]) => {
    marked += text.slice(at, start) + "\uE000" + text.slice(start, end) + "\uE001";
    at = end;
  });
  body.innerHTML = renderMarkdown(marked + text.slice(at));
  if (!settled.length) return;
  const walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walk.nextNode()) nodes.push(walk.currentNode);
  let inside = false, n = 0;
  nodes.forEach((node) => {
    const parts = node.data.split(/([\uE000\uE001])/);
    if (!inside && parts.length === 1) return;
    const out = document.createDocumentFragment();
    parts.forEach((part) => {
      if (part === "\uE000") inside = true;
      else if (part === "\uE001") {
        inside = false;
        out.append(" ", el("span", "notesettledwhen", settled[n++][2]));
      } else if (part) out.append(inside && part.trim() ? el("span", "notesettled", part) : part);
    });
    node.replaceWith(out);
  });
}

function renderNotes() {
  const list = $("#notesList");
  if (!list) return;
  // What somebody folded or opened stays so while the pane is up.
  const folds = {};
  if (notesState.shownSeen !== null) {
    list.querySelectorAll(".note").forEach((d) => { folds[d.dataset.id] = d.open; });
  }
  list.textContent = "";
  const notes = notesState.notes;
  // The section's heading is the count, over the titles it counts.
  $("#notesTitle").textContent = notes && notes.length
    ? `${notes.length} note${notes.length === 1 ? "" : "s"}` : "Notes";
  if (notes === null) {
    list.appendChild(el("p", "archhint", notesState.error
      ? `The notes could not be read: ${notesState.error}` : "Reading the notes…"));
    return;
  }
  if (!notes.length) {
    const empty = el("div", "emptystate");
    empty.appendChild(el("p", null, "No notes yet. brAIn leaves one when it has "
      + "something longer to say, like the weekly report, and keeps every one here."));
    list.appendChild(empty);
    return;
  }
  const seen = notesState.shownSeen === null ? notesState.seen : notesState.shownSeen;
  const isNew = (n) => Number(n.at) > seen;
  const older = notesState.older ? [] : notes.filter((n, i) => i >= NOTES_SHOWN
    && !isNew(n) && !(n.question && n.question.state === "open"));
  notes.forEach((n, i) => {
    if (older.includes(n)) return;
    const fresh = isNew(n);
    const item = document.createElement("details");
    item.className = "note";
    item.dataset.id = n.id;
    item.open = n.id in folds ? folds[n.id] : i === 0 || fresh;
    const head = el("summary", "notehead");
    head.appendChild(ownWords(el("span", "notetitle", n.title)));
    // Which kind of note it is rides on the date line, so a list of
    // years of them reads at a glance: the weekly report says so.
    const when = el("span", "notewhen", (n.kind === "weekly" ? "Weekly report · " : "")
      + (n.written ? noteDay(n.written) : `${dateAt(n.at)}, ${clockAt(n.at)}`)
      + (n.edited ? ` · Corrected ${dateAt(n.edited)}` : ""));
    if (fresh) when.prepend(el("b", "notenew", "New"));
    head.appendChild(when);
    const body = document.createElement("article");
    body.className = "notebody docsbody";
    ownWords(body);
    noteBody(body, String(n.body || ""), n.settled || []);
    item.append(head, body);
    if (n.question) item.appendChild(noteQuestion(n.question));
    item.appendChild(el("div", "noteacts")).appendChild(
      backlogPress("Remove", "ghost", (btn) => removeNote(n, btn)));
    list.appendChild(item);
  });
  if (!older.length) return;
  const row = el("div", "backlogrow");
  const acts = row.appendChild(el("div", "backlogacts"));
  acts.appendChild(backlogPress(`Show ${older.length} older note${older.length === 1 ? "" : "s"}`,
    "ghost", () => {
      notesState.older = true;
      renderNotes();
      list.querySelector(`[data-id="${CSS.escape(older[0].id)}"] > summary`).focus();
    }));
  list.appendChild(row);
}

// brAIn's own list (#1903; `backlog.py`, `/api/backlog`): what it
// works next, one item a night while the house is quiet; then what waits
// somewhere else, by what it waits for (you, a fix, its time), read-only
// and answered where it lives; and what the nightly step did lately, each
// change undone from History › Changes. Under the notes, which are what
// somebody opens the page to read.
const backlogState = { data: null, error: "" };

async function refreshBacklog() {
  try {
    backlogState.data = await api("api/backlog");
    backlogState.error = "";
  } catch (e) {
    backlogState.error = e.message;
  }
  if (currentView === "notes") renderBacklog();
}

const BACKLOG_DONE = {
  applied: "Done on its own",
  offered: "Offered to you",
  refused: "Left for you",
  failed: "Could not finish",
};

function backlogRow(title, lines, acts, cls) {
  const li = el("li", "backlogrow" + (cls ? " " + cls : ""));
  li.appendChild(el("div", "backlogwhat", title));
  lines.filter(Boolean).forEach((line) => {
    const p = el("p", "backlogline");
    if (Array.isArray(line)) {
      p.appendChild(el("b", null, line[0]));
      p.appendChild(document.createTextNode(" " + line[1]));
    } else {
      p.textContent = line;
    }
    li.appendChild(p);
  });
  if (acts.length) {
    const box = el("div", "backlogacts");
    acts.forEach((a) => box.appendChild(a));
    li.appendChild(box);
  }
  return li;
}

function backlogPress(label, cls, fn) {
  const btn = el("button", "btn small" + (cls ? " " + cls : ""), label);
  btn.type = "button";
  btn.addEventListener("click", () => fn(btn));
  return btn;
}

// The badge's own number and sentence; what each one says is on Needs you.
function backlogNeeds() {
  const { n, words } = needsSummary();
  return n ? [backlogRow(words, [],
    [backlogPress("Open Needs you", "ghost", () => switchView("findings"))])] : [];
}

function openDeveloper() {
  return backlogPress("Open Developer", "ghost", () => openSettingsAt("setsecDeveloper"));
}

function backlogUnsent(upstream) {
  const n = (upstream && upstream.unsent) || 0;
  return n ? [backlogRow(`${reportsOf(n)} for you to read and send`, [], [openDeveloper()])] : [];
}

// The fixes in updates still to install, each app with its own version. Notes
// and Settings › Developer both say it, from the same count.
function fixedInUpdates(n, updates) {
  return `${reportsOf(n)} ${n === 1 ? "is" : "are"} fixed in `
    + `${updates.length === 1 ? "an update" : "updates"} this house does not have yet: `
    + `${actList(updates)}.`;
}

const reportsOf = (n) => `${n} report${n === 1 ? "" : "s"}`;

// What waits for the developer, as one sentence with its count and the press
// to the list. What the reports say is written for whoever fixes them, so it
// stays in ⚙ › Developer; the update that carries a fix is the household's.
function backlogUpstream(up) {
  if (up === null) return [backlogUnread()];
  const { ready = 0, sent = 0, fixed = 0, updates = [] } = up || {};
  const about = `${reportsOf(ready + sent)} about brAIn and its apps`;
  const are = (n) => (n === 1 ? "is" : "are");
  const lines = [
    ready && sent ? `${about} have no answer from the developer yet: ${ready} ${are(ready)} still `
      + `to be sent, ${sent} ${are(sent)} sent.`
      : ready ? `${about} ${are(ready)} still to be sent to the developer.`
        : sent ? `${about} ${sent === 1 ? "has" : "have"} no answer from the developer yet.` : "",
    fixed ? fixedInUpdates(fixed, updates) : "",
  ].filter(Boolean);
  return lines.length ? [backlogRow(lines[0], lines.slice(1), [openDeveloper()])] : [];
}

const backlogUnread = () => el("li", "backlogrow backlogline", "This could not be read just now.");

// A chat request that ended without its answer: only a person picks it up.
function backlogChatRow(it) {
  return backlogRow(it.title, [[`Left unfinished in the chat on ${dateAt(it.at)}.`, it.why]], [
    backlogPress("Pick up in Ask", "primary", () => {
      switchView("terminal");
      resumeConversation({ id: it.session_id });
    }),
    backlogPress("Drop it", "ghost", async (btn) => {
      btn.disabled = true;
      try {
        backlogState.data = await api("api/backlog/drop", {
          method: "POST", body: JSON.stringify({ id: it.id }) });
        renderBacklog();
      } catch (e) { toast(e.message); btn.disabled = false; }
    })]);
}

// What waits somewhere else, read-only: one line each, then how many more.
// `go` is the press to where they are, on the last row it is for. `null` is
// a store that could not be read.
function backlogWaits(group, say, go, isFor = () => true) {
  if (group === null) return [backlogUnread()];
  const rows = (group && group.rows) || [];
  const last = rows.map(isFor).lastIndexOf(true);
  const out = rows.map((r, i) => backlogRow(prettyText(r.title), [say(r)], i === last ? [go] : []));
  if (group && group.more) out.push(el("li", "backlogrow backlogline", `and ${group.more} more`));
  return out;
}

function renderBacklog() {
  const box = $("#backlogBox");
  if (!box) return;
  const d = backlogState.data;
  box.hidden = !d;
  if (!d) return;
  const name = d.name || "brAIn";
  $("#backlogTitle").textContent = `${name}'s own list`;
  const sub = !d.on
    ? `The Learning loop is off in ⚙ › Features, so ${name} keeps this list but works none of it.`
    : d.acts
      ? `${name} works the top item one night at a time while the house is quiet, and every change can be undone from History.`
      : `${name} works the top item one night at a time. It asks first (⚙ › Permissions), so each one is offered to you in Needs you rather than done.`;
  $("#backlogSub").textContent = d.when && d.on ? `${sub} Not tonight yet: ${d.when}.` : sub;
  // By what each thing waits for. A part with nothing in it is left out,
  // less the first, which is what this list is for.
  const list = $("#backlogList");
  list.textContent = "";
  const items = d.items || [];
  const waits = d.waits || {};
  const part = (title, rows) => {
    if (!rows.length) return;
    list.appendChild(el("h3", "backloghead", title));
    const ol = el("ol", "backloglist");
    ol.append(...rows);
    list.appendChild(ol);
  };
  const mine = items.filter((it) => it.workable);
  part("Next", mine.length ? mine.map((it) => backlogRow(it.title, [it.why],
    [backlogPress("See it", "ghost", () => switchView("findings"))],
    it.id === d.next ? "next" : ""))
    : [el("li", "backlogrow backlogline", "Nothing to work on right now. Habits and routines it can add land here.")]);
  part("Waiting for you", [
    ...backlogNeeds(),
    ...backlogUnsent(waits.upstream),
    ...items.filter((it) => it.kind === "chat").map(backlogChatRow)]);
  part("Waiting for a fix or an update", backlogUpstream(waits.upstream));
  part("Scheduled", backlogWaits(waits.scheduled, (r) => {
    const at = r.at * 1000 > Date.now() ? whenAt(r.at) : "Due now";
    return [`${at.charAt(0).toUpperCase()}${at.slice(1)}.`, {
      timed: "A scheduled event.",
      look: `${name} checks that the fix still holds.`,
      trial: "The trial ends, and you decide whether to keep it." }[r.kind]];
  }, backlogPress("Open Scheduled events", "ghost", () => openSettingsAt("setsecScheduled")),
  (r) => r.kind === "timed"));
  const done = d.done || [];
  const doneBox = $("#backlogDoneBox");
  doneBox.hidden = !done.length;
  const dlist = $("#backlogDone");
  dlist.textContent = "";
  done.forEach((r) => {
    const acts = r.outcome === "applied"
      ? [backlogPress("Undo in History", "ghost", () => {
        todayState.histFilter = "changes";
        todayState.histPicked = true;
        switchView("archive");
      })] : [];
    dlist.appendChild(backlogRow(r.title, [
      [BACKLOG_DONE[r.outcome] || "Done", `${dateAt(r.at)}, ${clockAt(r.at)}.`],
      // The reason is a clause in code ("a house rule says …"); a line
      // on its own reads as a sentence.
      r.outcome === "applied" || !r.reason ? ""
        : r.reason.charAt(0).toUpperCase() + r.reason.slice(1).replace(/\.?$/, "."),
    ], acts));
  });
}

function switchView(name) {
  // Home is the Morph dashboard, drawn by brAIn's shell over this page.
  // Outside the shell (this page opened on its own) the press opens the
  // shell, where the dashboard is.
  if (name === "home" && !SHELL) {
    try { window.top.location.assign(shellUrl()); } catch (e) { /* a frame we may not navigate */ }
    return;
  }
  // The To-do, Proposals and Upkeep panes are Needs you's now: a deep link, a
  // toast or an older caller that names either lands on the one screen
  // holding both.
  if (name === "todo" || name === "proposals" || name === "upkeep") name = "findings";
  // Ideas are a row on Insights now, so a link to the old pane lands there.
  if (name === "ideas") name = "insights";
  // History was a drawer on Today; it is a pane of its own now.
  if (name === "history") name = "archive";
  landingOpen = false;
  if (name === currentView) return;
  if (currentView === "memory" && memState.editing && memState.dirty &&
      !window.confirm("Discard your unsaved memory edits?")) return;
  if (currentView === "memory" && memState.editing) setMemEditing(false);

  if (currentView === "settings" && name !== "settings") settingsEntered(false);
  currentView = name;
  if (SHELL) {
    document.documentElement.classList.toggle("shell-home", name === "home");
    shellViewChanged(name);
    syncShellEdit();
    shellPost({ show: name === "home" ? "home" : "panel" });
    shellRaiseCheck();
  }
  if (name === "settings") settingsEntered(true);
  // The terminal takes the viewport, so the page behind it stops scrolling
  // — two scrollers stacked is why a swipe sometimes moved the wrong one.
  document.body.classList.toggle("term-open", name === "terminal");
  syncTabs(name);
  syncSegNav(name);
  syncSearchBtn();
  document.querySelectorAll(".view").forEach((v) =>
    v.classList.toggle("active", v.id === "view" + name[0].toUpperCase() + name.slice(1)));

  if (name === "findings") {
    // Draw what we have, then again once every list the screen reads has
    // landed: the queue, the findings under it, the suggestions, To Do
    // and the two cards no store owns.
    renderFindings();
    refreshToday().then(renderFindings);
  }
  if (name === "terminal") {
    if (chatState.session === "classic") {
      // Lazy: don't start a shell session for someone who never opens the tab.
      loadTerminalFrame();
      refreshChatRail();
    } else {
      chatConnect();
      restoreChatFinding();
      // A phone opens Ask on the list of your chats, never straight into
      // whichever transcript was last on screen.
      askShow("list");
    }
  } else {
    // Leaving the tab: the chat stream goes — an open SSE for a tab nobody
    // is looking at holds a connection and a subscriber for nothing.
    chatDisconnect();
  }
  // Same shape: draw what we have, then again once the fetch lands, so
  // opening the tab is never a blank frame. And pick the poll back up if
  // a pass started before you navigated away — a run outlives the page.
  // Knowledge carries the deep review and the suggested reports, folded at
  // its top, so both are read when it is opened, from what we have and
  // again once they land.
  if (name === "memory") {
    renderKnowledge();
    renderIdeas();
    refreshIdeas().then(() => {
      renderIdeas();
      if (ideasState.running) ideasWatch();
    });
    refreshDeepReview();
  }
  if (name === "archive") {
    renderHistory();
    refreshHistory().then(renderHistory);
  }
  if (name === "housebook") {
    renderUpBook();
    api("api/house_book").catch((e) => ({ fetch_error: e.message }))
      .then((book) => {
        upState.book = book;
        renderUpBook();
        if (book && book.running) upWatch("book", "api/house_book");
      });
    api("api/house_pages").catch((e) => ({ fetch_error: e.message }))
      .then((pages) => {
        upState.pages = pages;
        renderUpBook(true);
        if (pages && pages.running) upWatch("pages", "api/house_pages");
      });
  }
  if (name === "people") loadPeople();
  if (name === "docs") renderDocs();
  if (name === "notes") {
    Object.assign(notesState, { shownSeen: null, older: false });
    renderNotes();
    refreshNotes();
  }
  // Re-fetched on every entry rather than kept: the window ends "now", and
  // a timeline showing the state of the house when you last looked is the
  // one thing a timeline may not do.
  if (name === "activity") {
    actState.end = null; actState.open = ""; refreshActivity(); refreshActNow();
  }
}

document.querySelectorAll(".viewtab").forEach((b) =>
  b.addEventListener("click", () => {
    const group = b.dataset.group;
    const again = groupOf(currentView) === group;
    let target = again ? b.dataset.view : (groupLast[group] || b.dataset.view);
    // A pane switched off (Insights with `enable_insights: false`) hands
    // the press to the first pane of the group that is still there.
    const sub = document.querySelector(`.subtab[data-view="${target}"]`);
    if (sub && sub.classList.contains("gone")) {
      const first = document.querySelector(
        `.subtab[data-group="${group}"]:not(.gone)`);
      if (first) target = first.dataset.view;
    }
    switchView(target);
  }));
document.querySelectorAll(".subtab").forEach((b) =>
  b.addEventListener("click", () => switchView(b.dataset.view)));
document.querySelectorAll("#segNav .segbtn").forEach((b) =>
  b.addEventListener("click", () => switchView(b.dataset.view)));
$("#segNavSel")?.addEventListener("change", (ev) =>
  switchView(ev.currentTarget.value));
syncTabs(currentView);
syncSegNav(currentView);
// A link to one pane (`?open=notes`: the push about a new note, through
// the shell or this page on its own) opens on it, once the whole page has
// been read (a pane switch reaches state declared further down).
if (new URLSearchParams(location.search).get("open") === "notes") setTimeout(() => switchView("notes"), 0);

// Add one by hand. Nothing here is required beyond the sentence: a to-do
// list that made you pick a severity before it would take a note is a form,
// and the whole point of this one is that it takes what brAIn cannot see.
$("#ideasRun").addEventListener("click", (ev) => ideasRun(ev.currentTarget));

$("#todoAdd").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("#todoText");
  const text = input.value.trim();
  if (!text) return;
  const btn = ev.currentTarget.querySelector("button");
  btn.disabled = true;
  try {
    takeTodo(await api("api/todo", {
      method: "POST", body: JSON.stringify({ text }),
    }));
    input.value = "";
    // Whichever filter was showing, what you just added is on the open
    // list — landing on "Done" after adding something would read as the
    // add having failed.
    state.todoFilter = "open";
    renderTodo();
  } catch (err) {
    toast(err.message || "could not add that");
  } finally {
    btn.disabled = false;
  }
});

$("#kAddForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("#kAddInput").value.trim();
  if (!text) return;
  // adding a fact has Claude REWRITE the memory file — unsaved manual edits
  // in the editor below would be overwritten, so make the user choose first
  if (memState.editing && memState.dirty) {
    if (!window.confirm(
      "You have unsaved manual edits to the home memory file below.\n\n"
      + "Adding this fact makes Claude rewrite that file, and your unsaved "
      + "edits would be lost. Press Cancel to go save them first, or OK to "
      + "discard them and continue.")) return;
    setMemEditing(false);
  }
  try {
    const res = await api("api/knowledge/fact", {
      method: "POST", body: JSON.stringify({ text }) });
    $("#kAddInput").value = "";
    toast(res.added ? "Learned — brAIn will remember that" : "Already known");
    if (res.merging && $("#kMemMerging")) {
      $("#kMemMerging").classList.remove("hidden");
      pollMemoryMerge();
    }
    renderKnowledge();
  } catch (e) { toast(e.message); }
});
// Relocate the knowledge dialog's body wherever a `#memoryHost` is mounted
// and retire the dialog shell. House no longer mounts one (the memory
// document is ⚙'s), so with neither present this does nothing.
(function adoptMemoryPane() {
  const modal = $("#kModal");
  const host = $("#memoryHost");
  if (!modal || !host) return;
  const body = modal.querySelector(".edit-body");
  if (body) host.appendChild(body);
  modal.remove();
})();

// The terminal is sized as "the viewport minus the bar", and the phone bar
// is two rows that become three if a trouble chip joins the usage pill. So
// the height is measured rather than assumed: --bar-h is the CSS fallback
// for each layout, and this keeps it exact at whatever the bar actually is.
function syncBarHeight() {
  const bar = document.querySelector(".topbar");
  if (!bar) return;
  const root = document.documentElement;
  // Measure against the STYLESHEET's value for this layout, never against
  // the one we last wrote. `.topbar`'s height *is* --bar-h, so an inline
  // override on <html> feeds the previous measurement back into the thing
  // being measured: a bar measured while it was not drawn would be pinned
  // to height 0 by our own inline value when it came back, render clipped,
  // and the next measurement would latch the clipped height for good.
  root.style.removeProperty("--bar-h");
  const h = Math.round(bar.getBoundingClientRect().height);
  // A bar not drawn (the page not laid out yet) measures 0: never write
  // that, it would outlive the moment that produced it.
  if (h > 0) root.style.setProperty("--bar-h", h + "px");
}

(function trackBarHeight() {
  const bar = document.querySelector(".topbar");
  if (!bar || typeof ResizeObserver === "undefined") return;
  // The border box: the shell's top inset is the bar's padding, so a
  // change of it (`--shell-inset` arriving after the first measure) leaves
  // the content box as it was, and a content-box observer kept the old
  // height — Ask's message box sat that much above the foot (#876).
  new ResizeObserver(() => { syncBarHeight(); shellBars(); }).observe(bar, { box: "border-box" });
  const tabs = document.querySelector(".viewtabs");
  if (tabs) new ResizeObserver(shellBars).observe(tabs);
})();

// ---------------------------------------------------------- brAIn's shell
//
// Since 4.0 this page is usually inside brAIn's shell, the integration's
// custom panel (custom_components/brain/morph/frontend/shell.js), opened
// with `?shell=1`. The shell draws the Morph dashboard — the Home tab —
// over this page and between its bars, so this top bar is the one header.
// The two talk by postMessage, `{type: "brain-shell"}`, with each other
// only: this page tells the shell the bars' heights, which tab is in front,
// when a popover or a dialog needs to come over the dashboard (`raise`),
// and when ☰ is pressed; the shell tells this page whether the dashboard is
// on, whether it is a phone, and what somebody asked to open from Morph.

// `SHELL` and `shellState` are declared at the top of the file, because
// a view switch can happen before this point is reached.

function shellPost(body) {
  if (!SHELL) return;
  try { window.parent.postMessage({ type: "brain-shell", ...body }, location.origin); }
  catch (e) { /* the shell is going away */ }
}

// Where the shell lives, for a Home press from this page on its own.
function shellUrl() {
  const f = (state.status && state.status.features) || {};
  return f.shell_url || "/brain";
}

// `slide`: the header's slide as it starts; the shell is told when, on the
// clock both pages share, so Home's slide starts that far in.
function shellBars(slide) {
  if (!SHELL) return;
  const bar = document.querySelector(".topbar");
  const tabs = document.querySelector(".viewtabs");
  // With the tab row slid away the header is its first row (the name, the
  // clock, ⚙), and Home takes the rest.
  const full = bar ? Math.round(bar.getBoundingClientRect().height) : 0;
  const top = shellBar.hidden ? Math.max(0, full - shellBar.cut) : full;
  // On a phone the tabs are a bar fixed along the bottom; the dashboard
  // ends above it.
  const fixed = tabs && getComputedStyle(tabs).position === "fixed";
  const bottom = fixed ? Math.round(tabs.getBoundingClientRect().height) : 0;
  const at = slide && typeof slide.startTime === "number" ? performance.timeOrigin + slide.startTime : 0;
  shellPost({ bars: { top, bottom, hidden: shellBar.hidden, ...(at ? { at } : {}) } });
}

// A popover or a dialog opened while Home is in front has to come over the
// dashboard; the page behind it is see-through (`html.shell-home`).
function shellRaiseCheck() {
  if (!SHELL) return;
  const pop = $("#chipPop");
  const open = currentView === "home" && !!(
    (pop && !pop.classList.contains("hidden"))
    || document.querySelector(".modal.open"));
  if (open === shellState.raised) return;
  shellState.raised = open;
  document.documentElement.classList.toggle("shell-raised", open);
  shellPost({ raise: open });
}

// Morph's Done and YAML in the one header, on the dashboard's tab while it
// is being edited. At rest the header carries no Edit: Morph draws a quiet
// ✎ Edit on its own first line, under the header.
function syncShellEdit() {
  const edit = $("#shellEdit");
  const yaml = $("#shellYaml");
  if (!edit || !yaml) return;
  const h = shellState.home || {};
  const on = SHELL && currentView === "home" && !!h.edit && !!h.editing;
  edit.hidden = !on;
  yaml.hidden = !on;
  yaml.textContent = h.yaml ? "Hide YAML" : "YAML";
}

// ⚙ › Personality while the switch in Features is off: one line saying so,
// and the header's own choice, which works either way.
function paintPersonalityOn(on) {
  $("#persOff").hidden = on;
  $("#persOn").hidden = !on;
}

// The Home tab: there while the dashboard is switched on. Inside the shell
// the shell says so; on its own, this page reads it off the status poll.
function syncHomeTab() {
  const tab = $("#homeTab");
  if (!tab) return;
  const f = (state.status && state.status.features) || {};
  const on = SHELL ? shellState.morph : !!(f.morph && f.shell);
  if (tab.hidden !== !on) { tab.hidden = !on; renderAboutCards(); }
  const nav = $("#setNavDashboard");
  if (nav) nav.hidden = !f.morph;
  const persOff = $("#persOff");
  if (persOff && typeof f.personality === "boolean") paintPersonalityOn(f.personality);
  if (typeof f.morph === "boolean") setSummary("setSumFeatures", featSummary(f));
  if (!on && currentView === "home") switchView("insights");
  applyName();
  applyHeader();
}

// ---- the header's tabs, named and drawn the way the house chose ---------
// The owner: "I don't like the home menu button. I think that should be the
// dashboard name by default — you can call it Morph UI — but that should be
// adjustable including the icons." Every tab's name and icon is a setting
// of the dashboard's (⚙ › Dashboard › Header tabs), kept by Morph's service
// so every device of the house agrees, and read here when the page opens.
const TAB_ICONS = {
  dashboard: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z",
  home: "M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.5 1.1 1.3 1.1 2.2h5c0-.9.4-1.7 1.1-2.2A6 6 0 0 0 12 3z",
  chat: "M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-5 4v-4H5.5A1.5 1.5 0 0 1 4 14.5zM8 8.5h8M8 12h5",
  brain: "M12 5.5a3 3 0 0 0-5.7-1.3A2.8 2.8 0 0 0 4 9.4a3 3 0 0 0 .4 4.8A2.9 2.9 0 0 0 7 19a3 3 0 0 0 5-1.2zM12 5.5a3 3 0 0 1 5.7-1.3A2.8 2.8 0 0 1 20 9.4a3 3 0 0 1-.4 4.8A2.9 2.9 0 0 1 17 19a3 3 0 0 1-5-1.2z",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
  chart: "M4 20h16M7 16v-5M12 16V6M17 16v-8",
  book: "M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5zM5 19.5A1.5 1.5 0 0 0 6.5 21H19",
};
const TAB_ICON_WORDS = { dashboard: "Dashboard", home: "House", bulb: "Light bulb",
  chat: "Speech bubble", brain: "Brain", sparkle: "Sparkle", chart: "Chart", book: "Book" };
const TAB_DEFAULTS = { home: ["Morph UI", "dashboard"], insights: ["Insights", "bulb"],
  ask: ["Ask", "chat"], memory: ["Memory", "brain"] };
let headerTabs = {};

function tabWords(tab) {
  const own = headerTabs[tab] || {};
  const [label, icon] = TAB_DEFAULTS[tab] || ["", "dashboard"];
  return { label: own.label || label, icon: TAB_ICONS[own.icon] ? own.icon : icon };
}

function applyHeaderTabs(tabs) {
  if (tabs && typeof tabs === "object" && !Array.isArray(tabs)) headerTabs = tabs;
  document.querySelectorAll(".viewtab[data-tab]").forEach((b) => {
    const w = tabWords(b.dataset.tab);
    const label = b.querySelector(".tablabel");
    if (label) label.textContent = w.label;
    const path = b.querySelector("svg.ico path");
    if (path) path.setAttribute("d", TAB_ICONS[w.icon]);
  });
  renderAboutCards();
}

async function loadHeaderTabs() {
  try {
    const st = await api("api/morph/state");
    applyHeaderTabs(((st && st.settings) || {}).header_tabs || {});
  } catch (e) {
    applyHeaderTabs(null);
  }
}
setTimeout(loadHeaderTabs, 0);

// ---- the theme switch (#2120) ---------------------------------------------
// The owner: "a theme selection slider in the header like websites have
// (auto, dark, light) that sets the theme for the page I'm on and HA".
// The one theme control, for this browser and never the house: a press sets
// Home Assistant's light, dark or auto here, and which dark (Dark or Medium)
// beside it (theme.js) — through the shell inside it (`setMode` in shell.js
// fires the frontend's own `settheme`), else on Home Assistant's root element
// when this page is framed by it, else in the stored setting itself — and the
// page follows.
const themeSw = { mode: storedThemeMode(), dark: storedShade(), pressedAt: 0 };

function paintThemeSwitch() {
  const box = $("#themeSwitch");
  if (!box) return;
  box.style.setProperty("--ts-i", String(Math.max(0, THEME_MODES.indexOf(themeSw.mode))));
  box.querySelectorAll(".tsopt").forEach((b) => {
    const on = b.dataset.mode === themeSw.mode;
    b.setAttribute("aria-checked", on ? "true" : "false");
    b.tabIndex = on ? 0 : -1;
  });
  const auto = box.querySelector('.tsopt[data-mode="auto"]');
  if (auto) tip(auto, "Auto: follow this device" + (themeSw.dark === "medium" ? ", Medium when it is dark" : ""));
}

// The page's colours cross-fade while the theme changes (`html.theming`).
let themeFadeT = 0;
function themeFade() {
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.documentElement.classList.add("theming");
  clearTimeout(themeFadeT);
  themeFadeT = setTimeout(() => document.documentElement.classList.remove("theming"), 700);
}

// What the shell says the choice is, and which dark Auto draws. A press wins
// over a report that left before Home Assistant had taken it.
function takeShellThemeMode(mode, dark) {
  if (!THEME_MODES.includes(mode)) return;
  if (mode !== themeSw.mode && Date.now() - themeSw.pressedAt < 1500) return;
  themeSw.mode = mode;
  themeSw.dark = dark;
  paintThemeSwitch();
}

function tellHomeAssistantTheme(mode) {
  const dark = mode === "auto" ? undefined : mode !== "light";
  let root = null;
  try { root = window.top !== window ? window.top.document.querySelector("home-assistant") : null; } catch (e) { /* another origin */ }
  if (root) {
    root.dispatchEvent(new CustomEvent("settheme", { bubbles: true, composed: true, detail: { dark } }));
    return;
  }
  try {
    const sel = JSON.parse(localStorage.getItem("selectedTheme") || "null") || {};
    if (dark === undefined) delete sel.dark; else sel.dark = dark;
    localStorage.setItem("selectedTheme", JSON.stringify(sel));
  } catch (e) { /* storage refused: this page still changed */ }
}

function setThemeMode(mode) {
  if (!THEME_MODES.includes(mode)) return;
  themeFade();
  themeSw.pressedAt = Date.now();
  if (SHELL) {
    themeSw.mode = mode;
    paintThemeSwitch();
    shellPost({ theme: mode });
    return;
  }
  keepShade(mode);
  tellHomeAssistantTheme(mode);
  followTheme(mode);
}

// Outside the shell: the page takes the choice. The cards carry the page's
// own theme (`cardDoc`), so a new one redraws them.
function followTheme(mode) {
  const drawn = () => JSON.stringify([document.documentElement.dataset.scheme, document.documentElement.dataset.theme]);
  const was = drawn();
  themeSw.mode = mode;
  themeSw.dark = storedShade();
  applyScheme(mode);
  paintThemeSwitch();
  if (was !== drawn()) render();
}

const themeCompact = () => window.matchMedia && matchMedia("(max-width: 1199.98px)").matches;
function openThemeSwitch(on) {
  const box = $("#themeSwitch");
  if (!box) return;
  box.classList.toggle("open", on);
}

(() => {
  const box = $("#themeSwitch");
  if (!box) return;
  paintThemeSwitch();
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest(".tsopt");
    if (!b) return;
    // Below 1200px the folded pill opens first; a keyboard's press (no
    // pointer, `detail` 0) chooses at once.
    if (themeCompact() && !box.classList.contains("open") && ev.detail !== 0) {
      openThemeSwitch(true);
      return;
    }
    setThemeMode(b.dataset.mode);
    if (themeCompact()) setTimeout(() => openThemeSwitch(false), 450);
  });
  box.addEventListener("keydown", (ev) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
    if (ev.key === "Escape") { openThemeSwitch(false); return; }
    if (!step) return;
    ev.preventDefault();
    const next = THEME_MODES[(THEME_MODES.indexOf(themeSw.mode) + step + THEME_MODES.length) % THEME_MODES.length];
    setThemeMode(next);
    const b = box.querySelector(`.tsopt[data-mode="${next}"]`);
    if (b) b.focus();
  });
  document.addEventListener("pointerdown", (ev) => {
    if (box.classList.contains("open") && !box.contains(ev.target)) openThemeSwitch(false);
  }, true);
  if (SHELL) return;
  // Another tab, or Home Assistant's Profile, changed it; or, on Auto, the
  // device went dark or light.
  window.addEventListener("storage", (ev) => {
    if (ev.key === "selectedTheme" || ev.key === SHADE_KEY) followTheme(storedThemeMode());
  });
  if (darkDevice && darkDevice.addEventListener) darkDevice.addEventListener("change", () => followTheme(themeSw.mode));
})();

// ---- the clock beside ⚙ ---------------------------------------------------
// The owner: "I think a clock should be visible all the time." The time, in the
// 12- or 24-hour preference Home Assistant holds for this person when it
// holds one (the shell sends it as `state.clock`), else the browser's, with
// AM/PM when it is 12-hour and the date ("Fri, Oct 30") beside it, stacked
// over the time on a phone (style.css).
function shellClockParts(now, clock) {
  const time = clockText(now, clock);
  const date = weekdayDate(now.getTime() / 1000);
  return { date, time };
}

function syncShellClock() {
  const c = $("#shellClock");
  if (!c) return;
  c.hidden = !SHELL;
  if (!SHELL) return;
  const now = new Date();
  const { date, time } = shellClockParts(now, shellState.clock);
  const d = c.querySelector(".shdate");
  const t = c.querySelector(".shtime");
  if (d && d.textContent !== date) d.textContent = date;
  if (t && t.textContent !== time) t.textContent = time;
  c.setAttribute("datetime", `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}T${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`);
}

// ---- the header on a phone, and a tab row that gets out of the way ------
// The owner: the header "clashes with the Dynamic Island", "I don't like
// those menu buttons up there all the time; maybe collapsible and goes away
// when you're not at the top", and then "the collapsing menu was supposed
// to be just for the home insights ask memory buttons". So inside the
// shell on a phone: the header's first row sits just below the safe-area
// strip (style.css, `--safe-top`; never in it, full screen or not) and
// always stays — the name, the clock, ⚙;
// the tabs are the second row, and scrolling down slides only that row
// away while scrolling up or reaching the top brings it back
// (`shellScrolled`), for this page's scroll and for Morph's on Home, which
// the shell passes in. A wider screen has one row and nothing to slide.
// Insights' and Memory's sections are a row of segments at the top of the
// pane, and the search is an icon (`syncSearchBtn`).

// The top safe area as this page draws it (`--safe-top`), in pixels.
function shellInset() {
  const probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;pointer-events:none;height:var(--safe-top,0px)";
  document.body.appendChild(probe);
  const h = probe.getBoundingClientRect().height;
  probe.remove();
  return Math.round(h);
}

// Two rows: a phone inside the shell, where the tabs are the second row.
function shellTwoRows() {
  return SHELL && window.matchMedia("(max-width: 639.98px)").matches;
}

// How far the header slides to leave its first row: everything under the
// foot of ⚙ (or the name), read before it moves.
function shellRowCut() {
  const bar = document.querySelector(".topbar");
  const gear = $("#settingsBtn");
  if (!bar) return 0;
  const top = bar.getBoundingClientRect().top;
  const row1 = [gear, document.querySelector(".topbar .brandlink")]
    .filter((n) => n && n.getClientRects().length)
    .reduce((m, n) => Math.max(m, n.getBoundingClientRect().bottom - top), 0);
  // Never above the safe-area strip's foot: the first row is below it.
  const keep = Math.max(row1 + 2, shellInset());
  return Math.max(0, Math.round(bar.getBoundingClientRect().height - keep));
}

function setBarHidden(hidden) {
  if (!SHELL || hidden === shellBar.hidden) return;
  if (hidden) {
    shellBar.cut = shellRowCut();
    document.documentElement.style.setProperty("--bar-cut", shellBar.cut + "px");
  }
  shellBar.hidden = hidden;
  // The slide moves the pane under the finger (on Home, Morph grows or
  // shrinks by the tab row), and the scroll that causes is not a direction:
  // until the slide (0.22 s) is over, a position only becomes the new
  // starting point (`shellScrolled`), or the row fed itself in and out.
  shellBar.calm = performance.now() + 450;
  document.documentElement.classList.toggle("bar-hidden", hidden);
  // Home slides with the header, so the shell hears of it only once the
  // header's slide has really started (#1900). The browser starts that
  // slide a frame or two after the class changes; told at once, Home led
  // the header by up to 18px through the slide, under it going up and
  // short of it coming back.
  const bar = document.querySelector(".topbar");
  const slide = bar && typeof bar.getAnimations === "function"
    ? bar.getAnimations().find((a) => a.transitionProperty === "transform") : null;
  if (slide && slide.ready) slide.ready.then(() => shellBars(slide), () => shellBars());
  else shellBars();
}

// A scroll position, from this page or from Morph's: down past the header
// hides it, up shows it, and near the top it is always there. A few pixels
// either way are a thumb resting, not a direction. Near the bottom (`max`,
// how far the pane can scroll) a move up is not a direction either: the
// bounce at the end of a scroll comes back up by itself, and on Home the
// pane grows by the tab row as it hides, so the furthest it can scroll
// shrinks by as much and the position is pulled up with it — each read as
// "scrolling up" brought the row back, which shrank the pane again: the
// tab row flickered at the bottom of the dashboard.
const BAR_SLACK = 8;
// `hold`: Morph's section rail is moving the page (#1847). The header stays
// as it is until the scrub is over, and the position only becomes the new
// starting point, so the rail and the page under the finger hold still.
function shellScrolled(y, max, hold) {
  if (!SHELL) return;
  if (!shellTwoRows()) { setBarHidden(false); return; }
  if (hold) { shellBar.y = y; return; }
  const bar = document.querySelector(".topbar");
  const full = bar ? bar.getBoundingClientRect().height : 0;
  if (shellBar.y === null) { shellBar.y = y; return; }
  if (y > full && performance.now() < shellBar.calm) { shellBar.y = y; return; }
  const dy = y - shellBar.y;
  const busy = document.documentElement.classList.contains("searching")
    || (bar && bar.contains(document.activeElement) && document.activeElement.tagName === "INPUT");
  const band = (shellBar.cut || full) + BAR_SLACK * 2;
  const atEnd = typeof max === "number" && max > full && y >= max - band;
  if (y <= full) setBarHidden(false);
  else if (dy > BAR_SLACK && !busy) setBarHidden(true);
  else if (dy < -BAR_SLACK && !atEnd) setBarHidden(false);
  if (Math.abs(dy) > BAR_SLACK || y <= full) shellBar.y = y;
}

// A new pane starts with the header shown, and the scroll it reads starts
// over (Morph's own scroll is passed in on Home).
function shellViewChanged(name) {
  shellBar.y = name === "home" ? null : window.scrollY;
  if (name !== "insights") setSearchOpen(false);
  setBarHidden(false);
}

// Insights' search behind an icon: shown while the pane offers a search,
// opening the field at the top of the pane; pressed again it closes the
// field and the words in it go with it, so nothing is filtered unseen.
function syncSearchBtn() {
  const btn = $("#searchBtn");
  const search = $("#reportSearch");
  if (!btn || !search) return;
  const on = SHELL && currentView === "insights" && !search.hidden;
  btn.hidden = !on;
  if (!on) setSearchOpen(false);
}
function setSearchOpen(open) {
  const root = document.documentElement;
  const was = root.classList.contains("searching");
  root.classList.toggle("searching", !!open);
  const btn = $("#searchBtn");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  const search = $("#reportSearch");
  if (open && search) {
    window.scrollTo(0, 0);
    setBarHidden(false);
    search.focus();
  } else if (!open && was && search && search.value) {
    search.value = "";
    state.query = "";
    render();
  }
}

if (SHELL) {
  document.documentElement.classList.add("in-shell");
  window.addEventListener("scroll", () => {
    if (currentView !== "home") {
      const se = document.scrollingElement || document.documentElement;
      shellScrolled(window.scrollY, se.scrollHeight - window.innerHeight);
    }
  }, { passive: true });
  // A drag that starts on the header is never a scroll: there is nothing in
  // it to scroll, and passed on it moved Home Assistant's window around
  // this page (the owner: "dragging brAIn's header scrolls the outer window
  // and cuts content off"). `touch-action: none` says the same in CSS.
  document.querySelector(".topbar").addEventListener("touchmove", (ev) => {
    if (ev.cancelable) ev.preventDefault();
  }, { passive: false });
  $("#searchBtn").addEventListener("click", () =>
    setSearchOpen(!document.documentElement.classList.contains("searching")));
  $("#reportSearch")?.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { setSearchOpen(false); $("#searchBtn").focus(); }
  });
  // Turning a phone into a wider screen leaves one row: nothing slid away.
  window.matchMedia("(max-width: 639.98px)").addEventListener?.("change", () => setBarHidden(false));
  setInterval(shellRaiseCheck, 250);
  syncShellClock();
  setInterval(syncShellClock, 10000);
  $("#shellMenu").addEventListener("click", () => shellPost({ menu: true }));
  $("#shellEdit").addEventListener("click", () => shellPost({ home: "edit" }));
  $("#shellYaml").addEventListener("click", () => shellPost({ home: "yaml-toggle" }));
  window.addEventListener("message", (ev) => {
    if (ev.source !== window.parent || ev.origin !== location.origin) return;
    const d = ev.data;
    if (!d || d.type !== "brain-shell") return;
    if (typeof d.scroll === "number") {
      if (currentView === "home") shellScrolled(d.scroll, typeof d.max === "number" ? d.max : undefined, d.hold === true);
      return;
    }
    if (d.state) {
      // The part of the safe area over the panel, as Home Assistant's page
      // has it, which a framed page is not promised (`--shell-inset`; once
      // said, style.css takes it over this frame's own env()).
      if (typeof d.state.inset === "number") {
        document.documentElement.style.setProperty("--shell-inset", Math.max(0, Math.round(d.state.inset)) + "px");
      }
      // And the bottom one, the home indicator's strip under Ask's message
      // boxes (`--shell-inset-bottom`, style.css's `--safe-bottom`, #876).
      if (typeof d.state.insetBottom === "number") {
        document.documentElement.style.setProperty("--shell-inset-bottom", Math.max(0, Math.round(d.state.insetBottom)) + "px");
      }
      shellState.morph = !!d.state.morph;
      shellState.narrow = !!d.state.narrow;
      shellState.home = d.state.home || {};
      shellState.clock = d.state.clock === 12 || d.state.clock === 24 ? d.state.clock : 0;
      const themeWas = document.documentElement.dataset.theme;
      applyShellTheme(d.state.theme);
      takeShellThemeMode(d.state.mode, d.state.dark);
      // The cards are drawn in the shell's theme: a new one redraws them.
      if (themeWas && themeWas !== document.documentElement.dataset.theme) render();
      syncShellClock();
      $("#shellMenu").hidden = !shellState.narrow;
      syncHomeTab();
      syncShellEdit();
      if (d.state.view === "home" && shellState.morph && currentView !== "home") switchView("home");
      if (d.state.view === "panel" && currentView === "home") switchView("insights");
      shellBars();
    }
    if (d.open && typeof d.open.view === "string") {
      if (d.open.view === "settings") {
        openSettings().then(() => { if (d.open.sec) showSettingsSection(d.open.sec); }).catch(() => {});
      } else {
        switchView(d.open.view);
      }
    }
  });
  window.addEventListener("load", () => { shellPost({ ready: true }); shellBars(); });
  shellPost({ ready: true });
}

// With Personality on, the page calls brAIn by the household's name: the
// wordmark gives way to the name, the title says it, and every "brAIn" in
// the page's words (never in a box being typed in, <code> or <pre>) is the
// name as it is drawn. The product's name in exactly that spelling;
// `brain` in lower case is a command or a path and is never touched.
// `pageName` is declared at the top of the file, beside `SHELL`.

function applyName() {
  const f = (state.status && state.status.features) || {};
  const name = f.personality && f.name ? String(f.name) : "brAIn";
  if (name === pageName) return;
  pageName = name;
  document.documentElement.classList.toggle("named", name !== "brAIn");
  const nameEl = $("#brandName");
  if (nameEl) nameEl.textContent = name === "brAIn" ? "" : name;
  document.title = name;
  speakAll(document.body);
}

// The top bar's mark (⚙ › Personality › Header): the wordmark, the
// assistant's name, or the house's own text and/or picture. Unset means what
// the page always did: the name while Personality is on, else the logo. This
// changes the mark only; how the page refers to brAIn is `applyName`'s.
function headerMark() {
  const st = state.status || {};
  const f = st.features || {};
  const h = st.header || {};
  const named = !!(f.personality && f.name);
  let mode = h.brand || (named ? "name" : "logo");
  if (mode === "name" && !named) mode = "logo";
  const text = String(h.text || "").trim();
  if (mode === "custom") {
    if (h.image && text) return { cls: "hb-both", text, image: h.image };
    if (h.image) return { cls: "hb-img", text: "", image: h.image };
    if (text) return { cls: "hb-text", text, image: null };
    mode = named && !h.brand ? "name" : "logo";
  }
  if (mode === "name") return { cls: "hb-text", text: f.name, image: null, isName: true };
  return { cls: "hb-logo", text: "", image: null };
}

function applyHeader() {
  const m = headerMark();
  const root = document.documentElement;
  for (const c of ["hb-logo", "hb-text", "hb-img", "hb-both"]) root.classList.toggle(c, c === m.cls);
  const nameEl = $("#brandName");
  if (nameEl && m.text) nameEl.textContent = m.text;
  else if (nameEl && !root.classList.contains("named")) nameEl.textContent = "";
  const img = $("#brandImg");
  if (img) {
    if (m.image) { if (img.getAttribute("src") !== m.image) img.setAttribute("src", m.image); } else img.removeAttribute("src");
    img.hidden = !m.image;
  }
}

const SPEAK_SKIP = new Set(["TEXTAREA", "INPUT", "CODE", "PRE", "SCRIPT", "STYLE"]);
// What the page never speaks over: the product's own mark, and words
// somebody saved or typed (`ownWords`).
const SPEAK_NEVER = ".wordmark, .brandlink, [data-product], [data-own-words]";

// Whether an element's text is the page's own to speak. An option without a
// value of its own is its text, so speaking it would change what is saved.
function speaksIn(el) {
  return !!el && !SPEAK_SKIP.has(el.tagName) && !el.isContentEditable
    && !(el.tagName === "OPTION" && !el.hasAttribute("value"))
    && !el.closest(`code, pre, textarea, ${SPEAK_NEVER}`);
}

// Words somebody saved or typed, drawn exactly as they said them: a fact, a
// note, a reply, a chat bubble. The mark goes on the element holding only
// those words, so a label or a button beside them is still the page's.
function ownWords(node) {
  node.setAttribute("data-own-words", "");
  return node;
}
const SPEAK_ATTRS = ["placeholder", "aria-label", "title", "data-tip", "alt"];

// The word as a word, as `personality.speak` has it (`\bbrAIn\b`): "brAIns"
// is not the name. What stands in curly quotes is somebody's or something's
// exact words, and is left as it was said, and so is brAIn where the add-on
// is meant: its version and settings, a restart, an update (the same shapes
// as `personality._WORD`; change them together).
const PRODUCT = new RegExp([
  String.raw`\u201c[^\u201d]*\u201d`,
  String.raw`\x60[^\x60]*\x60`,
  String.raw`\b\w+://[^\s<>\x22\x27\u201c\u201d\x60]+`,
  String.raw`[/\\.:@-]brAIn\b`,
  String.raw`\bbrAIn(?=[/\\@-]|[.:]\w| --\w)`,
  String.raw`\bbrAIn(?:['\u2019]s)? (?:custom |new |latest |own )?(?:add-on|app|integration|panel|version|release|code|settings|options|log)\b`,
  String.raw`\bbrAIn(?= v?\d+\.\d| (?:[\u203a>\u2192]|&gt;) (?:\u2699|[Ss]ettings\b))`,
  String.raw` (?:[\u203a>\u2192]|&gt;) brAIn\b`,
  String.raw`\b(?:[Oo]lder|[Nn]ewer) brAIn\b`,
  String.raw`(?:\b[Ss]ettings|\u2699) in brAIn\b`,
  String.raw`\b[Ii]n brAIn(?=, (?:open )?(?:[Ss]ettings\b|\u2699))`,
  String.raw`\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall(?:ation)?|[Vv]ersion|[Rr]elease)s? (?:of|to|for) brAIn\b(?!['\u2019]s)`,
  String.raw`\b(?:[Aa]n?|[Tt]he|[Tt]his|[Tt]hat|[Ee]ach|[Ee]very|[Ll]ast|[Nn]ext|[Nn]ew|[Rr]ecent) (?:brAIn )?(?:restart|update|upgrade|install)\b(?! (?:of|to|for) brAIn)`,
  String.raw`\b(?:[Rr]estart(?:ed|ing)|[Uu]pdat(?:ed|ing)|[Uu]pgrad(?:ed|ing)|(?:[Rr]e)?[Ii]nstall(?:ed|ing)|[Rr]eload(?:ed|ing)) (?:Home Assistant (?:and|or) )?brAIn\b(?!['\u2019]s)`,
  String.raw`\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall|[Rr]eload|[Ll]oad) (?:Home Assistant (?:and|or) )?brAIn(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b)`,
  String.raw`\bbrAIn (?:is|was|been|has been|had been|gets|got|is being) (?:restarted|updated|upgraded|installed|reinstalled|reloaded)\b`,
  String.raw`\bbrAIn is (?:restarting|updating)(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:itself|now|again|and|to v?\d)\b)`,
  String.raw`(?:^|[.,;:!?(>\u2013\u2014] ?|\b(?:[Ww]hen|[Aa]fter|[Bb]efore|[Bb]ecause|[Ss]ince|[Ww]hile|[Ii]f|[Uu]ntil|[Oo]nce|[Aa]s|and|but|that|time) )brAIn (?:has |had |has to |needs to |will |must )?restart(?:s|ed)?(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b| [a-z]+ly\b)`,
  String.raw`\bbrAIn (?:has )?updated (?=itself\b|to v?\d)`,
  String.raw`\bbrAIn needs (?:a restart|an update|restarting|updating)\b`,
].join("|").replace(/^(.*)$/, "($1)|\\bbrAIn\\b"), "g");
// What each text and attribute said before the page spoke it, and what it
// wrote: a new name is said over brAIn's own words from what they were, so a
// member of the household who shares the old name keeps theirs.
const SPOKEN = new WeakMap();

function speakText(s) {
  return s.replace(PRODUCT, (m, kept) => (kept ? m : pageName));
}

function speakNode(node) {
  const was = SPOKEN.get(node);
  if (was && was.wrote === node.nodeValue) {
    const now = speakText(was.orig);
    if (now !== node.nodeValue) { was.wrote = now; node.nodeValue = now; }
    return;
  }
  const orig = node.nodeValue;
  if (pageName === "brAIn" || !orig.includes("brAIn")) return;
  const now = speakText(orig);
  if (now === orig) return;
  SPOKEN.set(node, { orig, wrote: now });
  node.nodeValue = now;
}

function speakAttr(el, a) {
  const v = el.getAttribute && el.getAttribute(a);
  if (!v) return;
  let map = SPOKEN.get(el);
  const was = map && map[a];
  if (was && was.wrote === v) {
    const now = speakText(was.orig);
    if (now !== v) { was.wrote = now; el.setAttribute(a, now); }
    return;
  }
  if (pageName === "brAIn" || !v.includes("brAIn")) return;
  const now = speakText(v);
  if (now === v) return;
  if (!map) { map = {}; SPOKEN.set(el, map); }
  map[a] = { orig: v, wrote: now };
  el.setAttribute(a, now);
}

function speakAll(root) {
  if (!root) return;
  const walk = (node) => {
    if (node.nodeType === 3) { speakNode(node); return; }
    if (node.nodeType !== 1) return;
    if (node.closest(SPEAK_NEVER)) return;
    // A box's placeholder, label and tooltip are the page's words even though
    // what is typed in it (its value and its text) never is: the attributes
    // are spoken for every element, the children only where they are page text.
    for (const a of SPEAK_ATTRS) speakAttr(node, a);
    if (!speaksIn(node)) return;
    for (const c of node.childNodes) walk(c);
  };
  walk(root);
}

(function speakAsDrawn() {
  if (typeof MutationObserver === "undefined") return;
  new MutationObserver((records) => {
    if (pageName === "brAIn") return;
    for (const rec of records) {
      if (rec.type === "characterData") {
        if (speaksIn(rec.target.parentElement)) speakNode(rec.target);
      } else if (rec.type === "attributes") {
        if (!rec.target.closest(SPEAK_NEVER)) speakAttr(rec.target, rec.attributeName);
      } else {
        rec.addedNodes.forEach((n) => {
          if (!n.parentElement || speaksIn(n.parentElement)) speakAll(n);
        });
      }
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true,
    attributes: true, attributeFilter: SPEAK_ATTRS });
})();

