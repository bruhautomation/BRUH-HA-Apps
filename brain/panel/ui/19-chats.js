// ------------------------------------------------------- conversations
//
// The list is Claude Code's, not ours: it files every conversation under
// the working directory, and both faces of this tab stand in /config. So a
// session started in the classic terminal is here beside one started in the
// chat, and picking either replays it into this pane and carries on.
//
// It opens on YOUR conversations. The same store holds every run the
// add-on makes there — voice, the automation listener, the memory pass,
// the Resident, card and fix runs — and those are reached from the pills
// under the list's head (`api/chat/conversations?source=…`), one kind at a
// time, so your own chats are never buried under machine prompts and the
// machines' are one press away rather than inside ⚙. The kind you picked
// is remembered; the server only offers kinds that have actually run here.

// What a conversation row says about itself: a word only when the chat is
// doing something or waiting on a person, from its `row_state`, which the
// server derives once for the rail, the composer line and the resume route
// alike. "Answering…" is a background fact and stays quiet; "Needs your OK"
// is the loudest, because the approval card behind it declines itself if
// nobody comes. Every other state draws nothing on the row (#1302): a live
// but idle process, a pause, a pause to make room, lost context and a
// record each said the same word on row after row — five "Live" pills over
// five chats nobody was using told a person nothing — and the composer line
// says the ones worth knowing once the chat is open. An older chat shows
// only its age.
//
// The stream's listing wins over the fetched row: it is refreshed the
// moment anything moves, where the row is as old as the last request.
const CONV_PILLS = {
  answering: "crbusy",
  needs_ok: "crask",
};

function convRowState(row) {
  const pushed = chatState.liveSessions[row.id];
  if (pushed && pushed.row_state) return pushed.row_state;
  if (row.row_state) return row.row_state;
  // A row from before the server said: the three flags it did carry.
  const live = pushed || (row.live ? { busy: row.busy, needs_ok: row.needs_ok } : null);
  if (row.view_only) return { state: "record", label: "Record" };
  if (!live) return { state: "paused", label: "" };
  if (live.needs_ok) return { state: "needs_ok", label: "Needs your OK" };
  if (live.busy) return { state: "answering", label: "Answering…" };
  return { state: "live", label: "Live" };
}

function convMark(row) {
  const rs = convRowState(row);
  const cls = CONV_PILLS[rs.state];
  if (!cls || !rs.label) return null;
  return el("span", cls, rs.label);
}

// Which kind of conversation the list shows: "you" (the default), or one
// of the background faces the server names in `sources`.
const CONV_SOURCE_KEY = "brain.ask.source";
chatState.convSource = prefGet(CONV_SOURCE_KEY) || "you";
chatState.convSources = [];

// A page at a time (#1919): the list opens on the newest 30, and "Show
// older" asks for the next 30 on top, so last month is one press away
// rather than off the end of a list that stopped at 30.
const CONV_PAGE = 30;
chatState.convLimit = CONV_PAGE;
chatState.convMore = false;

function convQuery() {
  return `api/chat/conversations?source=${encodeURIComponent(chatState.convSource || "you")}`
    + `&limit=${chatState.convLimit || CONV_PAGE}`;
}

// A row's ⋯. One item today — Delete — and a menu rather than a ✕ on every
// row: a column of ✕s is a column of the most destructive control in the
// list, each one the width of a thumb from the row it would delete. The
// row itself is a button, so this cannot be its child; the wrapper the
// caller puts both in is what keeps them siblings.
function convRowMenu(c) {
  const more = el("button", "crmore");
  more.type = "button";
  more.setAttribute("aria-label", "More for this chat");
  more.setAttribute("aria-haspopup", "true");
  more.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true">'
    + '<circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/>'
    + '<circle cx="19" cy="12" r="1.6"/></svg>';
  more.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (chipPopFor === more) { closeChipPop(); return; }
    closeChipPop();
    setChipPop(more, "", '<div class="cardmenu">'
      + '<button class="cardmenuitem crmenudel" type="button">'
      + '<span class="cmtext"><b>Delete</b>'
      + '<small>You can undo it for a few minutes</small></span></button></div>');
    $("#chipPop").querySelector(".crmenudel").addEventListener("click", () => {
      closeChipPop();
      deleteConversation(c, more);
    });
  });
  return more;
}

// Deleting hands back an undo token and the toast grows the button, same as
// every other press that takes something away.
async function deleteConversation(c, btn) {
  if (btn) btn.disabled = true;
  const remove = () => api(
    `api/chat/conversation/${encodeURIComponent(c.id)}/delete`,
    { method: "POST" });
  try {
    let out;
    try {
      out = await remove();
    } catch (e) {
      // The server refuses to delete a conversation something is
      // holding open — deleting the ground a live session stands on
      // either kills it or quietly forks it. A refusal with no way to
      // satisfy it is a dead end, so this offers the way: close the
      // session, then delete. Never silently, because closing one that
      // is mid-answer loses the answer.
      if (!/close it first/.test(e.message)) throw e;
      if (!window.confirm(
        "That conversation still has a live Claude session. Close it and "
        + "delete? Anything it is still writing is lost.")) {
        if (btn) btn.disabled = false;
        return;
      }
      await api(`api/chat/session/${encodeURIComponent(c.id)}/close`,
                { method: "POST" });
      // Closing the one on screen lands this viewer on a fresh chat.
      if (c.id === chatState.sessionId) chatReconnect(null, null);
      out = await remove();
    }
    toast("Conversation deleted", out.undo);
    refreshConversationLists();
  } catch (e) {
    if (btn) btn.disabled = false;
    toast(e.message);
  }
}

// The one list, wherever it is on screen.
function refreshConversationLists() {
  refreshChatRail();
  if (convFind.q) convSearch();
}

// The list: a rail beside the transcript on a wide screen, and the page Ask
// opens on below that (`askShow`). A conversation started in the classic
// terminal shows up here too.
//
// Only fetched when the list is actually on screen: in a narrow transcript
// it is `display: none`, and a list nobody can see is not worth a request
// on every tab switch.
function railVisible() {
  const rail = $("#chatRail");
  return !!rail && getComputedStyle(rail).display !== "none";
}

// The list asked for again shortly. `result` asks too, later: a chat's name
// is made after its first reply. A timer for each, or the later one would
// put the sooner one off.
const chatListTimers = {};
function chatListSoon(ms) {
  clearTimeout(chatListTimers[ms]);
  chatListTimers[ms] = setTimeout(refreshChatRail, ms);
}

// A conversation the list has not got yet, started here or on another
// device. Once for each id, or a run the list leaves out would ask for ever.
const chatListAsked = new Set();
function chatListUnknown(rows) {
  if (chatState.convSource !== "you") return;
  const fresh = rows.filter((s) => s.session_id && !chatListAsked.has(s.session_id)
    && !chatState.convs.some((c) => c.id === s.session_id));
  if (!fresh.length) return;
  fresh.forEach((s) => chatListAsked.add(s.session_id));
  chatListSoon(500);
}

async function refreshChatRail() {
  if (!railVisible()) return;
  try {
    const data = await api(convQuery());
    chatState.convLoad = "ok";
    chatState.convs = data.conversations || [];
    chatState.convMore = data.more === true;
    chatState.termWindows = data.terminal || [];
    chatState.convSources = data.sources || [];
  } catch {
    // Transient: the rail keeps whatever it last showed. A list that has
    // never landed says so under the welcome rather than nothing at all,
    // with a Try again, and asks again by itself a few times.
    if (chatState.convLoad !== "ok") {
      chatState.convLoad = "failed";
      renderChatRail();
      convRetryLater();
    }
    return;
  }
  chatState.convRetries = 0;
  // A kind remembered from a visit when it had runs, and none now (the
  // store prunes): back to your chats rather than an empty list with no
  // pill lit to explain it.
  if (chatState.convSource !== "you"
      && !chatState.convSources.some((o) => o.id === chatState.convSource)) {
    pickConvSource("you");
    return;
  }
  renderConvKinds();
  renderChatRail();
  renderChatHead();
  // Nothing anybody has asked yet, and nothing brAIn ran either: on a phone
  // the list page would be "No chats yet." and a press before anybody could
  // type, so Ask opens on the message box instead.
  const empty = chatState.convSource === "you" && !chatState.convs.length
    && !chatState.convSources.some((o) => o.id !== "you" && o.count);
  document.body.classList.toggle("ask-empty", empty);
  if (empty && askOnList()) askShow("chat");
}

function pickConvSource(id) {
  chatState.convSource = id;
  chatState.convFilterOpen = false;
  chatState.convLimit = CONV_PAGE;
  chatState.convMore = false;
  prefSet(CONV_SOURCE_KEY, id);
  chatState.convs = [];
  renderConvKinds();
  renderChatRail();
  refreshChatRail();
}

// The pills: Chats first, then every background face that has run here,
// each with its count. A house where nothing but you has driven Claude
// gets no pill row at all — one pill is a label, not a choice.
function renderConvKinds() {
  const host = $("#chatRailKinds");
  if (!host) return;
  const kinds = chatState.convSources.filter((o) => o.id === "you" || o.count);
  const current = kinds.find((o) => o.id === chatState.convSource);
  const title = $("#chatRailTitle");
  if (title) {
    title.textContent = !current || current.id === "you" ? "Your chats" : current.label;
  }
  const hint = $("#chatRailHint");
  if (hint) {
    const blurb = current && current.id !== "you" ? current.blurb || "" : "";
    hint.textContent = blurb ? blurb.charAt(0).toUpperCase() + blurb.slice(1) : "";
    hint.hidden = !blurb;
  }
  host.textContent = "";
  // One "Filter" line stands for the whole row of kinds and their counts:
  // it says which kind is showing, and the pills open under it on a press.
  const filter = $("#chatRailFilter");
  const open = chatState.convFilterOpen === true && kinds.length > 1;
  host.hidden = kinds.length < 2 || !open || !!convFind.q;
  // Your own chats are what is searched, so the box is there with them.
  const find = $("#chatRailSearch");
  if (find) {
    find.hidden = !convFind.q
      && (chatState.convSource !== "you" || !chatState.convs.length);
  }
  if (filter) {
    filter.hidden = kinds.length < 2 || !!convFind.q;
    filter.textContent = "";
    filter.appendChild(el("span", "crfilterlabel", "Filter"));
    filter.appendChild(el("span", "crfiltercur",
      current ? `${current.label} ${current.count}` : ""));
    filter.appendChild(el("span", "crfilterchev", ""));
    filter.setAttribute("aria-expanded", open ? "true" : "false");
    filter.onclick = () => { chatState.convFilterOpen = !open; renderConvKinds(); };
  }
  if (host.hidden) return;
  kinds.forEach((o) => {
    const on = o.id === chatState.convSource;
    const b = el("button", "pill crkind" + (on ? " active" : ""));
    b.type = "button";
    b.dataset.source = o.id;
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.appendChild(document.createTextNode(o.label));
    b.appendChild(el("span", "pillcount", String(o.count)));
    if (o.blurb) b.title = o.blurb;
    b.addEventListener("click", () => { if (!on) pickConvSource(o.id); });
    host.appendChild(b);
  });
  // On a phone the kinds are a strip: bring the chosen one into view,
  // moving the strip only (never the page).
  const on = host.querySelector(".pill.active");
  if (on && host.scrollWidth > host.clientWidth) {
    const hr = host.getBoundingClientRect();
    const r = on.getBoundingClientRect();
    if (r.left < hr.left || r.right > hr.right) host.scrollLeft += r.left - hr.left - 12;
  }
}

// The chats are files on the house (Claude Code's own conversation store);
// only the listing of them failed. Said in one plain sentence with a Try
// again, and asked again by itself on a growing wait: a line with no way
// forward read as chats lost. The reason is never pasted in — the server's
// words are written for whoever reads its log (one named which callers may
// read past conversations), not for the person at the page.
const CONV_RETRY_MS = [4000, 15000, 60000];
function convRetryLater() {
  const n = chatState.convRetries || 0;
  if (n >= CONV_RETRY_MS.length) return;
  chatState.convRetries = n + 1;
  clearTimeout(chatState.convRetryTimer);
  chatState.convRetryTimer = setTimeout(() => {
    if (chatState.convLoad === "failed") refreshChatRail();
  }, CONV_RETRY_MS[n]);
}

function convLoadFailed() {
  const box = el("div", "crempty crfailed");
  box.appendChild(el("p", null,
    "Your earlier chats could not be loaded just now, but they are safe."));
  const again = el("button", "btn small", "Try again");
  again.type = "button";
  again.addEventListener("click", async () => {
    again.disabled = true;
    again.textContent = "Trying…";
    chatState.convRetries = 0;
    await refreshChatRail();
    // An answer either way draws the list or this line afresh; a press
    // that reached nothing gives the button back.
    if (again.isConnected) {
      again.disabled = false;
      again.textContent = "Try again";
    }
  });
  box.appendChild(again);
  return box;
}

// The list's groups, in order: "Live now" (it is answering, waiting on an
// OK, or a terminal window has it; an idle process is not news), then
// Today, Yesterday, This week, and each older month by its name. The server
// sends newest first, so each group keeps that order.
function convIsLive(c) {
  if (c.terminal) return true;
  const st = convRowState(c).state;
  return st === "answering" || st === "needs_ok";
}

function convDay(ts) {
  if (!ts) return "Earlier";
  const d = new Date(ts * 1000);
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const day = 86400 * 1000;
  if (d >= start) return "Today";
  if (d >= new Date(start.getTime() - day)) return "Yesterday";
  if (d >= new Date(start.getTime() - 6 * day)) return "This week";
  const month = MONTH_NAMES[d.getMonth()];
  return d.getFullYear() === start.getFullYear() ? month : `${month} ${d.getFullYear()}`;
}

function convGroups(convs) {
  const out = [];
  const add = (label, c) => {
    const last = out[out.length - 1];
    if (last && last.label === label) last.rows.push(c);
    else out.push({ label, rows: [c] });
  };
  convs.filter(convIsLive).forEach((c) => add("Live now", c));
  convs.filter((c) => !convIsLive(c)).forEach((c) => add(convDay(c.modified), c));
  return out;
}

// The welcome a new chat opens on (`#chatEmpty`), at the top of the list
// page too (#1989): below the rail's breakpoint Ask opens on the list, and
// a list of nothing over the message box said neither what Ask is for nor
// whether the chats had failed to load. One copy of the words, cloned; a
// starter question here starts a new chat the way the box under it does.
let chatRailWelcome = null;
function railWelcome() {
  if (chatRailWelcome) return chatRailWelcome;
  const src = $("#chatEmpty");
  if (!src) return null;
  const w = src.cloneNode(true);
  w.removeAttribute("id");
  w.className = "chatempty crwelcome";
  // The composer's own hint (its slash commands) belongs under the box
  // that takes them, not on the page that opens Ask.
  w.querySelectorAll(".chattip").forEach((n) => n.remove());
  w.querySelectorAll(".seed").forEach((btn) => btn.addEventListener("click", () => {
    const box = $("#chatRailInput");
    box.value = btn.dataset.fill || btn.textContent;
    if (btn.dataset.fill) {
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
      return;
    }
    $("#chatRailForm").requestSubmit();
  }));
  chatRailWelcome = w;
  return w;
}

// One conversation in the list, or among a search's results (`hits`: the
// lines that matched, and the words to mark in them).
function convRow(c, hits, words) {
  // The one you are in is marked rather than hidden: a list that silently
  // omits the current item makes you wonder where it went. On the list
  // page it is also the way back into it.
  const here = !!chatState.sessionId && c.id === chatState.sessionId;
  const row = el("div", "crrow");
  const btn = el("button", "critem" + (here ? " active" : ""));
  btn.type = "button";
  btn.appendChild(ownWords(el("span", "ctitle", c.title)));
  (hits || []).forEach((h) => {
    const line = el("span", "crhit", h.who === "you" ? "You: " : "brAIn: ");
    markWords(line.appendChild(ownWords(el("span"))), convHitText(h.text, words), words);
    btn.appendChild(line);
  });
  const foot = el("div", "crfoot");
  const mark = c.terminal ? el("span", "crlive", "In the terminal") : convMark(c);
  if (mark) foot.appendChild(mark);
  foot.appendChild(el("span", "cwhen", c.age));
  btn.appendChild(foot);
  if (here) btn.setAttribute("aria-current", "true");
  if (c.view_only) {
    // A card or fix run: a record to read, never a place to type.
    btn.addEventListener("click", () => viewConversation(c));
  } else if (c.terminal && chatState.session !== "classic") {
    // A terminal window is running it: a second process would fork it,
    // so the row takes you to that window instead.
    btn.addEventListener("click", () => openTerminalWindow(c.terminal.window_id));
  } else if (chatState.session === "classic") {
    // Claude Code's own terminal: the conversation opens in a new window
    // there, resumed, and whatever the terminal was doing stays put.
    btn.addEventListener("click", () => openInTerminal({ session_id: c.id }));
  } else if (here) {
    btn.addEventListener("click", () => askShow("chat"));
  } else {
    btn.addEventListener("click", () => resumeConversation(c));
  }
  row.appendChild(btn);
  // Card and fix runs live in the engine's own store, which this list's
  // delete cannot reach.
  if (!c.view_only) row.appendChild(convRowMenu(c));
  return row;
}

// ------------------------------------------------- searching your chats
//
// The box over the list asks the search Claude itself uses
// (`conversation_digest.search`): every word, anywhere in what you typed or
// brAIn wrote back, the terminal's conversations included. It reads files
// on the house and runs no model. Results take the list's place until the
// box is cleared, and a chat opened from one leaves them there to go back to.
const convFind = { q: "", rows: null, failed: false, timer: 0, gen: 0 };
const CONV_FIND_MAX = 20;   // the route's own ceiling

function convWords(q) {
  return q.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
}

// A match can sit anywhere in the server's snippet; a row shows about two
// lines of it, so the line starts just before the word.
function convHitText(text, words) {
  const low = text.toLowerCase();
  const at = Math.min(...words.map((w) => low.indexOf(w)).filter((i) => i >= 0));
  if (!Number.isFinite(at)) return clipWords(text, 110);
  const cut = at > 40 ? text.lastIndexOf(" ", at - 24) + 1 : 0;
  return (cut ? "…" : "") + clipWords(text.slice(cut), 110);
}

function markWords(node, text, words) {
  const low = text.toLowerCase();
  let at = 0;
  while (at < text.length) {
    let next = -1;
    let len = 0;
    words.forEach((w) => {
      const i = low.indexOf(w, at);
      if (i >= 0 && (next < 0 || i < next || (i === next && w.length > len))) {
        next = i;
        len = w.length;
      }
    });
    if (next < 0) break;
    node.appendChild(document.createTextNode(text.slice(at, next)));
    node.appendChild(el("mark", null, text.slice(next, next + len)));
    at = next + len;
  }
  node.appendChild(document.createTextNode(text.slice(at)));
}

async function convSearch() {
  clearTimeout(convFind.timer);
  const gen = ++convFind.gen;
  const q = convFind.q;
  if (!q) return;
  let rows = null;
  try {
    const out = await api(`api/conversations/search?where=here&limit=${CONV_FIND_MAX}`
      + `&q=${encodeURIComponent(q)}`, { timeout: 60000 });
    rows = out.conversations || [];
  } catch { /* said in the list */ }
  if (gen !== convFind.gen) return;   // a later search, or the box was cleared
  convFind.rows = rows;
  convFind.failed = !rows;
  renderChatRail();
}

function renderConvFound(list) {
  const { rows, failed, q } = convFind;
  if (failed) {
    const box = el("div", "crempty");
    box.appendChild(el("p", null, "The search did not finish."));
    const again = el("button", "btn small", "Try again");
    again.type = "button";
    again.addEventListener("click", () => {
      convFind.failed = false;
      renderChatRail();
      convSearch();
    });
    box.appendChild(again);
    list.appendChild(box);
    return;
  }
  if (!rows) { list.appendChild(el("div", "crempty", "Searching…")); return; }
  if (!rows.length) {
    list.appendChild(el("div", "crempty", "Nothing you or brAIn said has all of those words."));
    return;
  }
  list.appendChild(el("h3", "crday", rows.length >= CONV_FIND_MAX
    ? `The newest ${rows.length}` : rows.length === 1 ? "1 chat" : `${rows.length} chats`));
  const words = convWords(q);
  rows.forEach((r) => {
    // The list's own row where it has one, for what the chat is doing now.
    const known = chatState.convs.find((c) => c.id === r.id);
    list.appendChild(convRow(known || { id: r.id, title: r.title, modified: r.ended,
      age: shortDate(r.ended) }, r.matches, words));
  });
}

function convFindSet(value) {
  let q = value.trim().replace(/\s+/g, " ");
  if (q.length < 2) q = "";   // one letter is in every chat
  if (q === convFind.q) return;
  clearTimeout(convFind.timer);
  convFind.gen += 1;
  convFind.q = q;
  convFind.failed = false;
  convFind.rows = null;
  renderConvKinds();
  renderChatRail();
  if (q) convFind.timer = setTimeout(convSearch, 450);
}

$("#chatRailSearch").addEventListener("input", (ev) => convFindSet(ev.target.value));
$("#chatRailSearch").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); convSearch(); }
  if (ev.key === "Escape" && ev.target.value) {
    ev.preventDefault();
    ev.stopPropagation();
    ev.target.value = "";
    convFindSet("");
  }
});

function renderChatRail() {
  const list = $("#chatRailList");
  if (!list) return;
  list.textContent = "";
  if (convFind.q) { renderConvFound(list); return; }
  // The list could not be read: said first, over the welcome, so its Try
  // again is on screen above the message box on a phone rather than under
  // it at the foot of the starters.
  const failed = !chatState.convs.length && chatState.convLoad === "failed";
  if (failed) list.appendChild(convLoadFailed());
  // The welcome is for a list with nothing in it. Over chats it filled a
  // phone's whole screen, and the heading and its count had none under them.
  const welcome = chatState.convSource === "you" && !chatState.convs.length
    ? railWelcome() : null;
  if (welcome) list.appendChild(welcome);
  // The list has not landed yet (a large house takes a while to list), or
  // could not be read: the welcome and its starters are the page (#2077),
  // never a heading over an empty screen, and never "No chats yet" before
  // anybody knows that.
  if (!chatState.convs.length && chatState.convLoad !== "ok") return;
  if (!chatState.convs.length && chatState.convSource !== "you") {
    list.appendChild(el("div", "crempty", "None kept."));
    return;
  }
  if (!chatState.convs.length) {
    // The welcome above is the way to start one, starters and all; a second
    // "Ask" under it would be the same press twice.
    if (welcome) return;
    const empty = el("div", "crempty");
    empty.appendChild(el("p", null, "No chats yet."));
    // On the list page this is the whole screen, so the way to start one
    // is on it rather than only in the corner.
    const start = el("button", "btn small primary", "Ask");
    start.type = "button";
    start.addEventListener("click", () => $("#chatNew").click());
    empty.appendChild(start);
    list.appendChild(empty);
    return;
  }
  // Live chats first, under their own heading, then the rest under the day
  // they were last spoken in (#1119): a flat list of forty titles had no
  // sense of which were going and which were last month's.
  let heading = null;
  convGroups(chatState.convs).forEach(({ label, rows }) => rows.forEach((c) => {
    if (label !== heading) {
      heading = label;
      list.appendChild(el("h3", "crday", label));
    }
    list.appendChild(convRow(c));
  }));
  // brAIn's terminal windows on a conversation the list has no row for
  // yet (one a card's Ask started there): Claude processes too, so they
  // are listed rather than running out of sight.
  const listed = new Set(chatState.convs.map((c) => c.id));
  (chatState.termWindows || [])
    .filter((w) => !w.session_id || !listed.has(w.session_id))
    .forEach((w) => {
      const row = el("div", "crrow");
      const btn = el("button", "critem");
      btn.type = "button";
      btn.appendChild(el("span", "ctitle", "A conversation in the terminal"));
      const foot = el("div", "crfoot");
      foot.appendChild(el("span", "crlive", "In the terminal"));
      btn.appendChild(foot);
      btn.addEventListener("click", () => openTerminalWindow(w.window_id));
      row.appendChild(btn);
      list.appendChild(row);
    });
  // Older conversations, a page more per press; the list keeps its place
  // because the new rows arrive under the ones already read.
  if (chatState.convMore) {
    const older = el("button", "btn ghost crolder", "Show older chats");
    older.type = "button";
    older.addEventListener("click", () => {
      older.disabled = true;
      chatState.convLimit = (chatState.convLimit || CONV_PAGE) + CONV_PAGE;
      refreshChatRail();
    });
    list.appendChild(older);
  }
}

$("#chatRailNew").addEventListener("click", () => $("#chatNew").click());

// The list page's message box: what was typed opens a new chat and is its
// first message. The text stays in the box if the chat could not be made —
// and a chat that came back without a key was not made: sending then would
// put the message into the chat being left. A second press while the first
// is still making its chat is the same message, so it makes nothing.
let chatRailSending = false;
$("#chatRailForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (chatRailSending) return;
  const box = $("#chatRailInput");
  const text = box.value.trim();
  if (!text) return;
  const btn = $("#chatRailForm").querySelector('button[type="submit"]');
  chatRailSending = true;
  if (btn) btn.disabled = true;
  let out;
  try { out = await chatNewHere(); }
  catch (e) { toast(e.message); return; }
  finally {
    chatRailSending = false;
    if (btn) btn.disabled = false;
  }
  if (!out || !out.key) { toast("Could not start a new chat. Your message is still in the box."); return; }
  box.value = "";
  box.style.height = "auto";
  askShow("chat");
  refreshChatRail();
  if (chatState.runState === "busy") {
    // Nothing may throw the message away: if it cannot go yet, it waits in
    // the chat's own box.
    const input = $("#chatInput");
    input.value = text;
    chatGrow();
    input.focus();
    return;
  }
  chatSend(text);
});
$("#chatRailInput").addEventListener("keydown", (ev) => {
  if (!enterSends(ev)) return;
  ev.preventDefault();
  $("#chatRailForm").requestSubmit();
});
$("#chatRailInput").addEventListener("input", (ev) => {
  const box = ev.target;
  box.style.height = "auto";
  box.style.height = Math.min(box.scrollHeight, window.innerHeight * 0.3) + "px";
});

// ------------------------------------------------- the list page (narrow)
//
// Below the rail's breakpoint there is no room for a list beside a
// transcript, and the tab used to open straight into the last transcript
// with the list two presses deep in ⋯ — the reported "no way back to the
// list". So Ask opens on the list there, picking a row (or starting a chat)
// opens the transcript, and the transcript's head carries the way back.
// On a wide screen none of this applies: the rail is the list.
const ASK_WIDE = "(min-width: 900px)";

function askNarrow() {
  return !window.matchMedia(ASK_WIDE).matches;
}

function askOnList() {
  return document.body.classList.contains("ask-list");
}

function askShow(page) {
  const list = page === "list" && askNarrow();
  document.body.classList.toggle("ask-list", list);
  // Draw what is known now, then again once the list lands: the page Ask
  // opens on is never blank while it is being fetched.
  if (list) { renderChatRail(); refreshChatRail(); }
  renderChatHead();
}

// The transcript's head on a narrow screen: what this conversation is. A
// discussion is called by its card, which is the link back to it.
function renderChatHead() {
  const title = $("#chatHeadTitle");
  if (!title) return;
  const f = chatState.finding;
  const row = chatState.sessionId
    && (chatState.convs || []).find((c) => c.id === chatState.sessionId);
  title.toggleAttribute("data-own-words", !f && !!row);
  title.textContent = f ? cardTitleOf(f)
    : row ? row.title
    : chatLog().childElementCount ? "Chat" : "New chat";
}

$("#chatBack").addEventListener("click", () => askShow("list"));
$("#chatOpen").addEventListener("click", () => askShow("list"));
window.matchMedia(ASK_WIDE).addEventListener("change", () => {
  if (!askNarrow()) document.body.classList.remove("ask-list");
  refreshChatRail();
});

async function resumeConversation(conv) {
  askShow("chat");
  // Nothing to wait for when the process is already there — the switch is
  // a change of attachment. A "one moment" toast over something instant is
  // a toast that teaches people to expect a wait.
  const held = chatState.liveSessions[conv.id];
  if (!held) toast("Opening that conversation…");
  try {
    // `spawn: false`: opening a conversation is reading it. Its transcript
    // comes over now and the Claude process starts with the first message
    // you send — not one per conversation you happened to look at.
    const out = await chatSwitching(() => api("api/chat/resume", {
      method: "POST",
      body: JSON.stringify({ session_id: conv.id, spawn: false }) }));
    if (out && out.in_terminal) {
      // A terminal window is running it: that is where it carries on.
      await openTerminalWindow(out.window_id);
      return;
    }
    if (out && out.key) chatReconnect(out.key, out.session_id);
    // The row's state rides back so the composer line is right before the
    // reconnect's snapshot lands — and a fallback is a state on the line
    // ("Context lost") rather than only the toast below, which vanishes.
    if (out && out.row_state) {
      chatState.composer = out.row_state;
      renderComposerState();
    }
    // The server verified the spawn: `resumed: false` means Claude Code no
    // longer holds this conversation (its store prunes old sessions) and a
    // fresh session opened instead. The transcript is on screen either
    // way; what differs is whether Claude remembers it, and that is worth
    // saying out loud rather than letting the next answer reveal it.
    if (out && out.resumed === false) {
      toast("Claude Code no longer has that conversation — the transcript "
        + "is shown, but the next message starts fresh without its context.");
    }
  } catch (e) {
    toast(e.message);
  }
}

// A card or fix run opens as a record, not a conversation. Its turns ran
// under the analyst's read-only scoping (or the fixer's), so the chat never
// resumes one — what you get is exactly what brAIn sent to Claude about the
// house and what came back, tool calls and all.
async function viewConversation(conv) {
  openBox("#convViewModal");
  $("#convViewTitle").textContent = { fix: "Fix run", triage: "Checking a finding" }[conv.source]
    || "Card run";
  $("#convViewMeta").replaceChildren(
    ownWords(el("span", null, conv.title || "")), ` · ${conv.age}`);
  const log = $("#convViewLog");
  log.textContent = "Loading…";
  // While a record is open the composer says so and offers the one thing
  // that fits: asking a new chat about it. Set before the fetch, so the
  // line is right even if the replay is slow or fails.
  chatState.record = { id: conv.id, title: conv.title || "", text: "" };
  renderComposerState();
  let data;
  try {
    data = await api(`api/chat/conversation/${encodeURIComponent(conv.id)}/view`);
  } catch (e) {
    log.textContent = e.message;
    return;
  }
  log.textContent = "";
  const events = data.events || [];
  renderReplayInto(log, events);
  // What "Ask about it" quotes: the run's last words, bounded — a card
  // run's final text is its verdict, and 600 characters of it is context
  // for a question, not a second copy of the transcript.
  const last = events.filter((ev) => ev.type === "text" && ev.text).pop();
  if (chatState.record && chatState.record.id === conv.id) {
    chatState.record.text = last ? String(last.text).slice(0, 600) : "";
  }
}

// A machine run's opening turn is the prompt brAIn built — a card run's is
// pages of focus, measurements and data — and drawn as a bubble it buried
// the answer several screens down. A long one is its first line with the
// rest one press away, `chatUserNode`'s shape for a Discuss opener.
const REPLAY_PROMPT_FOLD = 400;

// A line cut to `max` characters at a word, with an ellipsis that says it
// was cut. Slicing mid-word ("Every sensor it builds t") reads as a typo.
function clipWords(text, max) {
  const t = String(text || "");
  if (t.length <= max) return t;
  const cut = t.slice(0, max - 1);
  const space = cut.lastIndexOf(" ");
  return (space > max * 0.6 ? cut.slice(0, space) : cut).replace(/[\s,;:.—-]+$/, "") + "…";
}

function replayUserNode(text) {
  const t = String(text || "");
  if (t.length <= REPLAY_PROMPT_FOLD) {
    const row = el("div", "msg user");
    row.appendChild(ownWords(el("div", "bubble", t)));
    return row;
  }
  const row = el("div", "msg user");
  const bubble = el("div", "bubble discuss");
  const first = t.split("\n").find((line) => line.trim()) || t;
  bubble.appendChild(ownWords(el("div", "dtitle", clipWords(first.trim(), 160))));
  const more = el("details", "dmore");
  more.appendChild(el("summary", null, "What brAIn asked Claude"));
  more.appendChild(ownWords(el("div", "dbody", t)));
  bubble.appendChild(more);
  row.appendChild(bubble);
  return row;
}

function closeConvView() {
  closeBox("#convViewModal");
  chatState.record = null;
  renderComposerState();
}

// The replay's five event shapes, drawn with the same nodes the chat uses —
// but into a given host, with the call→result pairing held locally, because
// this renderer must never touch the live chat's state.
function renderReplayInto(host, events) {
  const tools = new Map();
  events.forEach((ev) => {
    if (ev.type === "user") {
      host.appendChild(chatWithPictures(replayUserNode(ev.text), ev.pictures));
    } else if (ev.type === "text") {
      host.appendChild(chatMarkdown(ev.text));
    } else if (ev.type === "background") {
      host.appendChild(chatBackgroundNode(ev));
    } else if (ev.type === "thinking") {
      const box = el("details", "think");
      box.appendChild(el("summary", null, "Thinking"));
      const body = el("div", "tbody");
      body.innerHTML = renderMarkdown(ev.text || "");
      box.appendChild(body);
      host.appendChild(box);
    } else if (ev.type === "tool") {
      const node = chatToolNode(ev);
      node.classList.remove("running");   // a record has no spinner to earn
      host.appendChild(node);
      if (ev.id) tools.set(ev.id, node);
    } else if (ev.type === "tool_result") {
      const box = tools.get(ev.id);
      if (!box) return;
      box.classList.add(ev.ok ? "ok" : "bad");
      const body = box.querySelector(".tbody");
      body.appendChild(el("div", "tlabel", ev.ok ? "Result" : "Error"));
      const pre = el("pre");
      pre.appendChild(el("code", null, ev.text || "(no output)"));
      body.appendChild(pre);
    }
  });
  if (!host.childElementCount) {
    host.appendChild(el("div", "crempty",
      "Nothing to show — this run left no readable transcript."));
  }
}

$("#convViewClose").addEventListener("click", closeConvView);
$("#convViewModal").addEventListener("click", (ev) => {
  if (ev.target === $("#convViewModal")) closeConvView();
});

// ------------------------------------------------------- session details
//
// Claude Code files every conversation under
// ~/.claude/projects/<escaped working directory>/ and `claude --resume`
// only lists the ones belonging to the directory you are standing in. Both
// faces of this tab run in /config so they share that directory — but the
// id is still the thing you need to type, and nothing was showing it.

$("#chatInfo").addEventListener("click", async () => {
  closeChipPop();
  // Read it fresh: the id changes with every "New chat", and a popover is
  // exactly where a stale one would go unnoticed.
  try {
    const snap = await api("api/chat/state" + chatWhoQuery());
    chatState.sessionId = snap.session_id || null;
    chatState.info = snap.info || {};
  } catch (e) { /* fall back to what the stream last told us */ }

  const info = chatState.info || {};
  const rows = [];
  const row = (name, value) =>
    `<div class="prow"><span class="pname">${esc(name)}</span>`
    + `<span class="pval mono">${esc(value)}</span></div>`;
  if (info.model) rows.push(row("Model", info.model));
  if (info.cwd) rows.push(row("Project", info.cwd));
  rows.push(row("Billing", chatBilledPerToken()
    ? "API key — charged per token" : "Your Claude subscription"));
  if (chatState.sessionId) {
    // No "continue in the terminal" button here: switching the tab's face
    // already carries the conversation across, and a second control for the
    // same act is how you end up unsure which one actually moves you. The
    // id and the command are still here, for a shell that isn't this one.
    rows.push(`<p class="pnote">This conversation lives in Claude Code, not in
      brAIn — which is why switching to the terminal carries it with you. In
      another shell inside this app, resume it by id. Another machine does
      not have it.</p>
      <p class="pnote">One thing the chat can't do: appear in the Claude app
      on your phone. Remote Control only supports interactive sessions, and
      the chat drives Claude Code headlessly — switch to the classic
      terminal and this same conversation can register there.</p>`
      + `<div class="psid mono">${esc(chatState.sessionId)}</div>`
      + `<div class="prow pacts">`
      + `<button class="btn small" id="chatCopyResume">Copy the command</button>`
      + `</div>`);
  } else {
    rows.push(`<p class="pnote">No conversation yet — send a message and this
      is where its id will be.</p>`);
  }
  // Under the ⋯: its own row went with the menu, and a popover with nothing
  // to stand under closes itself.
  setChipPop($("#termMenu"), "Chat session", rows.join(""));

  const copyBtn = $("#chatCopyResume");
  if (copyBtn) {
    copyBtn.addEventListener("click", () => {
      copyText(`claude --resume ${chatState.sessionId}`).then((ok) =>
        toast(ok ? "Copied — paste it in the terminal"
                 : `Run: claude --resume ${chatState.sessionId}`));
    });
  }
});

