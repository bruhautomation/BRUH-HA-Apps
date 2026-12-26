// ------------------------------------------------------------ refine modal
// Editing a card by saying what should be different. A card is a Claude run
// rendered once, so the only honest edit is another run — told the change,
// shown the card as it stands, and asked to keep everything else. What it
// was told stays on the card as standing feedback (the box is ticked by
// default), which is what stops the next scheduled run quietly undoing it;
// the list under the box is those, each with a ✕. This replaced "Give
// feedback", which was the same store behind a second dialog and only for
// recurring cards.

const refineState = { id: null, catInfo: null, insight: null };

// A few changes people actually ask for, one press into the box. They add
// to what is there rather than replacing it, so two can be combined.
const REFINE_IDEAS = [
  "Compare with last week",
  "Look further back",
  "Fewer numbers",
  "Just the chart",
  "Explain it more simply",
];

async function renderRefineKept() {
  const wrapEl = $("#refineKeptWrap");
  const list = $("#refineKept");
  const id = refineState.id;
  let entries = [];
  try {
    entries = (await api(`api/insight/${id}/feedback`)).feedback || [];
  } catch (e) {
    entries = [];
  }
  if (refineState.id !== id) return;
  list.textContent = "";
  wrapEl.classList.toggle("hidden", !entries.length);
  entries.slice().reverse().forEach((f) => {
    const row = el("div", "fbrow");
    const txt = el("div", "fbtext");
    txt.appendChild(ownWords(el("div", null, f.text)));
    txt.appendChild(el("div", "when", fmtWhen(f.ts)));
    row.appendChild(txt);
    const del = el("button", "btn icon", "✕");
    tip(del, "Stop asking this of the card on future runs");
    del.addEventListener("click", async () => {
      try {
        await api(`api/insight/${id}/feedback/${f.ts}`, { method: "DELETE" });
        renderRefineKept();
      } catch (e) {
        toast(e.message);
      }
    });
    row.appendChild(del);
    list.appendChild(row);
  });
}

// Ask on a report: a conversation with brAIn, the report as its first
// message — the same handoff a right-click "Ask brAIn about this" makes
// (`askPrompt`, `openInTerminal`), so there is one way a thing on screen
// becomes a conversation.
function askAboutReport(id, catInfo, insight, btn) {
  const name = (insight && insight.title) || (catInfo && catInfo.title) || "this report";
  const about = (catInfo && catInfo.title) || (insight && insight.eyebrow) || "";
  const text = [about && about !== name ? `${about}: ${name}` : name,
    insight && insight.summary ? String(insight.summary) : ""]
    .filter(Boolean).join("\n").slice(0, ASK_TEXT_MAX);
  askAbout(askPrompt(
    { where: "Insights › Cards", text, ids: [`insight=${id}`] }, ""), btn,
  `About ${name}`);
}

// Ask brAIn about something: ONE rule for every ask-about (a report's Ask,
// the press-and-hold box, Personality's and Instructions' Ask) — it follows
// the SAVED face. The server decides (POST api/ask): on the chat face a new
// chat conversation starts with the prompt and this viewer is moved onto
// it by its key; on the classic face a terminal window opens on it. The
// face is never flipped locally — a local flip is undone by the next
// status refresh, which put people on an empty "New chat" while their
// question ran in a hidden terminal. The button is held while the POST is
// in flight, so a double tap is one conversation.
// `title` names the conversation in the chat list as it opens (the
// person's own words, or what was asked about): the prompt is for the
// model and never a title (#882).
async function askAbout(prompt, btn, title) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    switchView("terminal");
    if (chatState.session === "classic") showTerminalFrame();
    else askShow("chat");
    const out = await chatSwitching(() => api("api/ask", {
      method: "POST", body: JSON.stringify({ prompt, title: title || "", ...chatWho() }) }));
    if (out && out.face === "terminal") {
      if (chatState.session !== "classic") {
        // The server's saved face is the terminal and this page had not
        // caught up: follow the saved one, which is what the next status
        // refresh would do anyway.
        applyTermMode("classic");
      }
      showTerminalFrame();
      if (out.opened === false) toast("Starting the terminal…");
      return out;
    }
    if (out && out.key) {
      setChatFinding(null);
      chatReconnect(out.key, out.session_id);
      askShow("chat");
    }
    return out;
  } catch (e) {
    toast(e.message);
    return null;
  } finally {
    if (btn) btn.disabled = false;
  }
}

// A terminal window brAIn opened, brought forward on the classic face —
// the saved face, so the next status refresh agrees with it.
async function openTerminalWindow(windowId) {
  if (chatState.session !== "classic") {
    setTermMode("classic", "Ask now opens as the classic terminal");
  }
  switchView("terminal");
  showTerminalFrame();
  try {
    await api("api/terminal/select", {
      method: "POST", body: JSON.stringify({ window_id: windowId }) });
  } catch (e) {
    toast(e.message);
  }
}

function openRefine(id, catInfo, insight) {
  refineState.id = id;
  refineState.catInfo = catInfo;
  refineState.insight = insight;
  const name = catInfo ? catInfo.title
    : ((insight && insight.title) || "this card");
  $("#refineTitle").textContent = `Ask about ${name}`;
  fillRefineMore(id, catInfo, insight);
  $("#refineText").value = "";
  $("#refineKeep").checked = true;
  const chips = $("#refineChips");
  chips.textContent = "";
  REFINE_IDEAS.forEach((idea) => {
    const chip = el("button", "refinechip", idea);
    chip.type = "button";
    chip.addEventListener("click", () => {
      const box = $("#refineText");
      const now = box.value.trim().replace(/[.;,]$/, "");
      box.value = now ? `${now}; ${idea.toLowerCase()}` : idea;
      box.focus();
    });
    chips.appendChild(chip);
  });
  // What the card was built from, so "what should change" has something
  // to be a change TO — the question for an asked card, the focus for a
  // recurring one. This is the one place an asked card's question is shown.
  const from = $("#refineFrom");
  from.textContent = "";
  const basis = insight && insight.question
    ? `“${insight.question}”`
    : (catInfo && catInfo.focus ? catInfo.focus : "");
  if (basis) {
    from.appendChild(el("b", null, insight && insight.question
      ? "You asked: " : "What it looks at: "));
    from.appendChild(document.createTextNode(basis));
  }
  from.classList.toggle("hidden", !basis);
  $("#refineKeptWrap").classList.add("hidden");
  openBox("#refineModal");
  setTimeout(() => $("#refineText").focus(), 50);
  renderRefineKept();
}

async function sendRefine() {
  const note = $("#refineText").value.trim();
  if (!note) { toast("Say what should change first"); return; }
  const btn = $("#refineGo");
  btn.disabled = true;
  try {
    await api(`api/insight/${refineState.id}/refine`, {
      method: "POST",
      body: JSON.stringify({ note, remember: $("#refineKeep").checked }),
    });
    closeBox("#refineModal");
    toast("Regenerating with your change — the old version stays in the "
      + "card's history");
    await refreshStatus();
    fastPoll();
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}

$("#refineGo").addEventListener("click", sendRefine);
$("#refineText").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) sendRefine();
});
$("#refineCancel")?.addEventListener("click", () => closeBox("#refineModal"));
$("#refineChat")?.addEventListener("click", () => {
  const ins = refineState.insight;
  const name = (ins && ins.title) || (refineState.catInfo && refineState.catInfo.title)
    || "this report";
  const note = $("#refineText").value.trim();
  closeBox("#refineModal");
  seedAsk(`About my report “${name}”: ${note}`);
});

// The links under Ask: what a report's DEFINITION can change. A recurring
// card's schedule and prompt, an asked card's name or making it recurring,
// and turning what it found into an automation (drafted in the Ask tab,
// where a person reads it before it is sent).
function fillRefineMore(id, catInfo, insight) {
  const box = $("#refineMore");
  if (!box) return;
  box.textContent = "";
  const links = [];
  const link = (label, run) => {
    const a = el("a", "refinelink", label);
    a.href = "#";
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      closeBox("#refineModal");
      run();
    });
    links.push(a);
  };
  if (catInfo) {
    link("Change its schedule and prompt",
      () => (catInfo.user ? openUserEdit(catInfo) : openEdit(catInfo)));
  } else if (insight) {
    link("Rename it", () => openNameEdit(insight));
    if (insight.category === "custom" && insight.question) {
      link("Make it recurring", () => openNewInsight({
        // Its title, never the question: an asked card's question may be
        // one turn of a chat.
        title: String(insight.title || insight.eyebrow || "Asked report").slice(0, 60),
        icon: insight.icon || "✨",
        focus: "Answer this question about the home, keeping the analysis "
          + `fresh each run: "${insight.question}"`,
      }));
    }
  }
  const shown = (state.viewing[id] && state.viewing[id].data) || insight;
  if (shown) {
    cardAutomationItems(shown).forEach(([, label, , run]) => link(label, run));
  }
  links.forEach((a) => box.appendChild(a));
  box.hidden = !links.length;
}
$("#refineClose").addEventListener("click", () => closeBox("#refineModal"));
$("#refineModal").addEventListener("click", (ev) => {
  if (ev.target === $("#refineModal")) closeBox("#refineModal");
});

// ---------------------------------------------------------------- findings
// The findings store, as Today reads it. Memory is what is TRUE of this
// home, a hypothesis is what brAIn might have wrong about it, and a
// finding is what is BROKEN in it. The cards are drawn by Today's one
// card (`makeCase`); this is the fetch, the presses only a finding has,
// and the reason box every card shares.

async function refreshFindings() {
  try {
    const data = await api("api/findings");
    takeFindings(data);
  } catch (e) {
    // transient — the tab keeps whatever it last showed rather than blanking
  }
}

// Every findings endpoint answers with the same
// {findings, hypotheses, open, settled}, so there is one place that unpacks
// it. `settled` is the ledger and it is NOT a work list: settling writes the
// answer into memory and deletes the row, and memory is where that answer is
// read from afterwards. It is kept here for one press — "let brAIn raise it
// again" — and it is counted by no badge, because nothing on it is waiting.
function takeFindings(data) {
  state.findings = data.findings || [];
  state.hypotheses = data.hypotheses || [];
  state.settled = data.settled || [];
  // Deliberately NOT the badge. That counts CASES — the four stores, one
  // question — and `data.open` here is the findings store's own half, so
  // setting it from both would be two answers to "how much is waiting on
  // me" taking turns. `takeCases` owns it, and `syncFeed` is what every
  // press on this tab calls to keep it true.
}

// THE count on this page: how many of the cards Needs you draws are
// decisions (`todayCards`, each one `counted` unless it says otherwise).
// The tab's badge, the section's count, the line over the insight cards
// and the groups' own counts are all read off that one list, so none of
// them can say 15 over groups that add to 16 (#554). Until the lists
// behind it have arrived it is the server's number (`_queued`,
// the same derivation), so the badge is there before Needs you is opened.
function updateFindBadge(n) {
  state.serverNeeds = n || 0;
  syncNeedsCount();
}

function todayListsLoaded() {
  try {
    return !!(state.casesLoaded && propState.data && todayState.extrasLoaded);
  } catch (e) {
    return false;   // read before the lists' own state exists
  }
}

function needsCountNow() {
  return needsSummary().n;
}

// What needs the person, in words, from the same cards the number counts:
// "5 things need you: 2 problems, a question and 2 suggestions". The tab's badge, the
// banner over the cards and the line Needs you opens on all read this, so
// a banner of 5 over "3 things need you now" (the lead once counted only
// problems and questions) cannot come back (#1122). The armed one-offs are
// counted by nothing, as everywhere.
const NEEDS_WORDS = { problems: ["a problem", "problems"], questions: ["a question", "questions"],
  chores: ["a suggestion", "suggestions"], tidy: ["a tidy-up", "tidy-ups"] };

function needsSummary() {
  if (!todayListsLoaded()) {
    const n = state.serverNeeds || 0;
    return { n, urgent: 0, words: n ? `${n} thing${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} you` : "" };
  }
  const counted = todayCards().filter((c) => c.counted !== false);
  const groups = todayGroups(counted);
  const parts = Object.keys(NEEDS_WORDS).filter((g) => groups[g].length).map((g) => {
    const k = groups[g].length;
    return k === 1 ? NEEDS_WORDS[g][0] : `${k} ${NEEDS_WORDS[g][1]}`;
  });
  const n = counted.length;
  const urgent = groups.problems.filter((c) => c.urgent).length;
  let words = "";
  if (parts.length) {
    const list = parts.length < 2 ? parts[0]
      : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
    // The total leads whenever it is more than one group's, so the number on
    // the badge is the first thing the sentence says.
    words = (parts.length > 1 ? `${n} things need you: ${list}`
      : list.charAt(0).toUpperCase() + list.slice(1) + ` need${n === 1 ? "s" : ""} you`)
      + (urgent ? ` (${urgent} urgent)` : "");
  }
  return { n, urgent, words };
}

function syncNeedsCount() {
  const n = needsCountNow();
  const badge = $("#findBadge");
  if (badge) {
    badge.textContent = n ? String(n) : "";
    badge.classList.toggle("hidden", !n);
  }
  const seg = $("#segNeedsCount");
  if (seg) { seg.textContent = n ? String(n) : ""; seg.hidden = !n; syncSegFade(false); }
  // The line over the insight cards: the cards are what the tab opens on,
  // and a decision that only lived one press away would be one nobody saw.
  state.needsCount = n;
  renderNeedsStrip();
  syncQuietHead();
  const grid = $("#grid");
  const note = grid && grid.children.length === 1 ? grid.firstElementChild : null;
  if (note && note.dataset.plain === "1") paintCardsEmpty(grid, "");
  settleLanding();
}

// One signal per place: the count is the tab's badge and the Needs you
// segment's, so the banner over the cards is drawn only for something
// urgent, and it says that thing whole (it wraps; it is never cut). An
// ordinary problem is counted by the badge and one press away, and a
// banner repeating the same "1" beside it was the same news said three
// times.
function renderNeedsStrip() {
  const strip = $("#needsStrip");
  if (!strip) return;
  const urgent = (state.needsCount || 0) > 0
    ? (state.cases || []).filter((c) => c.urgent) : [];
  strip.hidden = !urgent.length;
  if (!urgent.length) return;
  strip.classList.add("urgent");
  $("#needsStripCount").textContent = needsSummary().words;
  $("#needsStripSub").textContent = prettyText(urgent[0].claim || "");
}
$("#needsStrip")?.addEventListener("click", () => switchView("findings"));

// What an insight card is, beside the dashboard. The owner asked for "a
// tooltip clarifying the insights dashboard, what makes those cards
// different than the Morph UI"; a phone has no hover, so it is a line that
// opens on a press, above the pane's title (#695), and the dashboard is
// named by its tab's own label — in the line and in what it opens to.
function renderAboutCards() {
  const btn = $("#aboutCardsBtn");
  const body = $("#aboutCards");
  if (!btn || !body) return;
  const on = !$("#homeTab").hidden;
  const home = tabWords("home").label;
  btn.textContent = on ? `How insight cards differ from the ${home} dashboard`
                       : "How insight cards differ from the dashboard";
  const dash = on ? `The ${home} tab` : "The Morph dashboard (switched on in ⚙ › Features)";
  // Three short paragraphs, each one thing: what the dashboard is, what a
  // card is, and where the rest goes.
  body.textContent = "";
  [`${dash} is the house as it is right now: every light, lock and reading, `
    + "live, to see and to control.",
   "An insight card is what brAIn worked out by studying the house: each one answers "
    + "one question (how the night went, why a room ran warm) from days of history, "
    + "with the evidence and one chart. A card changes only when brAIn looks again, "
    + "and it never controls anything.",
   `Decisions brAIn needs from you go to Needs you; what it learns goes to ${tabWords("memory").label}.`,
  ].forEach((t) => body.appendChild(el("p", null, t)));
  speakAll(btn);
  speakAll(body);
}
$("#aboutCardsBtn")?.addEventListener("click", () => {
  const btn = $("#aboutCardsBtn");
  const open = btn.getAttribute("aria-expanded") !== "true";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
  renderAboutCards();
  $("#aboutCards").hidden = !open;
});

// Every finding button goes through here: all six endpoints answer with the
// same {findings, hypotheses, open}, so there is one place that knows what
// to do with it. `note` is the homeowner's reason, sent with the endings
// that have somewhere to put it.
async function findAction(finding, verb, done, btns, note, extra, chosen) {
  btns.forEach((b) => { b.disabled = true; });
  const del = verb === "forget";
  // `extra` is for a field only one caller has: a resolution pressed in the
  // chat sends the step it named as the to-do item's `fix`, because what the
  // conversation worked out is a better instruction than what the check
  // could say without looking.
  const body = { ...(note ? { note } : {}), ...(extra || {}) };
  try {
    const data = await api(
      del ? `api/finding/${finding.ts}` : `api/finding/${finding.ts}/${verb}`,
      { method: del ? "DELETE" : "POST",
        // `chosen`: the note is an answer brAIn worded and a person pressed.
        ...(chosen ? { headers: { "Content-Type": "application/json",
                                  "X-Brain-Note": "choice" } } : {}),
        ...(Object.keys(body).length ? { body: JSON.stringify(body) } : {}) });
    takeFindings(data);
    syncFeed();
    // Accepting one moves it to the other list, so that tab's count moves
    // with it. Every other verb answers without these keys and leaves the
    // to-do list exactly as it was.
    if (data.todo) updateTodoBadge(data.todo.open);
    if (data.added) { state.todo.unshift(data.added); state.todoOpen += 1; }
    renderFindings();
    // `undo` is present on the presses that took a row away, and absent on
    // Fix it (a Claude run is already touching the house) and on the snooze
    // (it took nothing away, and has "Bring it back now").
    toast(data.said || done, data.undo);
    // Both halves of Fix it start a Claude run, so both want the faster
    // poll that notices it finishing. Cancel and the undo change a row and
    // start nothing, so neither does.
    if (verb === "fix" || verb === "apply") {
      refreshStatus().catch(() => {}); fastPoll();
    }
    return true;
  } catch (e) {
    toast(e.message);
    btns.forEach((b) => { b.disabled = false; });
    return !!e.gone;   // answered somewhere else is answered
  }
}

// Ask the producer to look again. Unlike every other press on a finding
// this asserts nothing — it is not an ending, it takes no note, and it
// hands back no undo token, because there is nothing to undo: either the
// check still reports the problem or it does not.
//
// Three answers, and the third is the one worth being careful about. It
// cleared; it is still there (and the detail is now current, which is
// often the actual answer — "9 days left" becoming "2 days left" is the
// row telling you something); or the check COULD NOT LOOK, in which case
// nothing changes and the row stays exactly as it was. "I could not look"
// and "it went away" are different claims and only the second may take a
// row off the list — `clear_resolved`'s rule, reached by a press.
async function recheckFinding(f, btns, button) {
  btns.forEach((b) => { b.disabled = true; });
  // A checks pass is seconds, not milliseconds — long enough that a row
  // of greyed-out buttons is the only thing on screen and reads as
  // nothing happening. The control that was pressed says what it is
  // doing, which is the one place somebody is already looking.
  const was = button ? button.textContent : "";
  if (button) button.textContent = "Checking…";
  else toast("Checking…");   // chosen from a ⋯, which has closed
  try {
    const data = await api(`api/finding/${f.ts}/recheck`, { method: "POST" });
    takeFindings(data);
    await refreshToday();
    renderFindings();
    if (!data.checked) {
      toast(`Could not check that again — ${data.why}`);
      return;
    }
    if (data.cleared) {
      // Said in the words of what happened rather than "cleared": the
      // problem going away on its own is the good outcome and worth
      // naming as one.
      toast(data.left_out
        ? "Off the list: you left out what it still reports"
        : data.also_cleared
        ? `Gone — and ${data.also_cleared} other${data.also_cleared > 1 ? "s" : ""}`
          + " that check found are gone too"
        : "Gone — that check doesn't see it any more");
      return;
    }
    // "Still there" is the commonest answer and the one that has to say
    // that it looked: the card now carries `confirmed just now`, so the
    // toast does not repeat the row.
    // A new row is not on the tab yet — everything a producer files waits
    // for a look first — so the toast says where it went rather than
    // sending somebody to a list that has not got it.
    toast(data.created
      ? "Still there — and it found something new, which brAIn is looking "
        + "at before showing you"
      : "Still there — brAIn looked again just now and reported it");
  } catch (e) {
    toast(e.message);
  } finally {
    btns.forEach((b) => { b.disabled = false; });
    if (button) button.textContent = was;
  }
}

// The reason box. It opens in place of the card's buttons rather than in a
// popover, because it is the only control on this tab you type into and a
// floating box anchored to a button is a bad place to type a sentence on a
// phone — and because what you are correcting has to stay on screen while
// you write about it.
//
// Sending nothing is a first-class answer. "Not a problem here" needs no
// explanation, so Send is never disabled: the note is offered, not demanded,
// and a required field here would turn a one-press dismissal into a chore
// and get filled with "no" forever after.
function openNoteForm(card, actions, onSend, opts) {
  const form = el("div", "findnote");
  form.appendChild(el("p", "findnotehint", opts.hint));
  const ta = document.createElement("textarea");
  ta.className = "findnotebox";
  ta.rows = 2;
  ta.maxLength = 400;
  ta.placeholder = opts.placeholder;
  // A situation's own commonest reason, offered as text rather than as a
  // hint: it is one tap to send and still edits, where a placeholder is
  // the thing somebody has to retype.
  if (opts.prefill) ta.value = opts.prefill;
  // Short reasons as chips (`answers.reason_chips`, the Resident's own
  // reports). A chip writes its words into the box and sends nothing: the
  // reason is still the box's, so a chip and a typed reason are one path,
  // and the words still edit before Send.
  if (opts.chips && opts.chips.length) {
    const chips = el("div", "findnotechips");
    chips.setAttribute("role", "group");
    chips.setAttribute("aria-label", "Quick reasons");
    opts.chips.forEach((words) => {
      const chip = el("button", "findnotechip", words);
      chip.type = "button";
      chip.setAttribute("aria-pressed", "false");
      chip.addEventListener("click", () => {
        ta.value = words;
        chips.querySelectorAll(".findnotechip").forEach((c) =>
          c.setAttribute("aria-pressed", c === chip ? "true" : "false"));
      });
      chips.appendChild(chip);
    });
    form.appendChild(chips);
  }
  form.appendChild(ta);
  // Optional boxes beside the note, for the one ending that has more to
  // say: "Stop raising this about <it>" (this rule, this thing — chosen by
  // the press, never read off the words typed above it), "Stop watching
  // <it>" (the thing, for every rule), "Ignore all like this" (the rule,
  // for every thing) and "<It> doesn't read the room's air" (a
  // thermometer's placement, for every room and heat judgment). `opts.pair`,
  // `opts.watch`, `opts.check` and `opts.air` are their labels; what they
  // send ride back to `onSend` as the third to sixth arguments.
  const tick = (label) => {
    if (!label) return null;
    const line = el("label", "findnotecheck");
    const box = document.createElement("input");
    box.type = "checkbox";
    line.appendChild(box);
    line.appendChild(el("span", null, label));
    form.appendChild(line);
    return box;
  };
  const pair = tick(opts.pair);
  const air = tick(opts.air);
  const watch = tick(opts.watch);
  const check = tick(opts.check);
  const row = el("div", "findnoteactions");
  const send = el("button", "btn small primary", opts.send);
  const cancel = el("button", "btn small ghost", "Cancel");
  row.appendChild(send);
  row.appendChild(cancel);
  form.appendChild(row);

  actions.classList.add("hidden");
  card.appendChild(form);
  ta.focus();

  send.addEventListener("click", () => {
    send.disabled = cancel.disabled = true;
    onSend(ta.value.trim(), [send, cancel], !!(check && check.checked),
      !!(watch && watch.checked), !!(pair && pair.checked),
      !!(air && air.checked));
  });
  cancel.addEventListener("click", () => {
    form.remove();
    actions.classList.remove("hidden");
  });
  // Enter sends, Shift+Enter breaks the line — a two-row box is for one
  // sentence, and reaching for a button after typing one is the friction
  // that stops people typing them.
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); send.click(); }
  });
}

function findings_isSnoozed(f) {
  return !!f.snoozed_until && f.snoozed_until * 1000 > Date.now();
}

// "Back tomorrow" beats "back 2026-08-01 14:03" for a thing you chose in
// those words a moment ago.
function remindIn(epoch) {
  const secs = epoch - Date.now() / 1000;
  if (secs <= 0) return "now";
  if (secs < 5400) return "in an hour";
  if (secs < 172800) return "tomorrow";
  if (secs < 1209600) return `in ${Math.round(secs / 86400)} days`;
  return `on ${shortDate(epoch)}`;
}

const SNOOZE_OPTIONS = [
  ["hour", "In an hour"],
  ["tomorrow", "Tomorrow"],
  ["week", "Next week"],
  ["month", "Next month"],
];

async function snoozeFinding(f, choice, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${f.ts}/snooze`, {
      method: "POST", body: JSON.stringify({ for: choice }) });
    takeFindings(data);
    await refreshToday();
    renderFindings();
    if (chatState.finding && chatState.finding.ts === f.ts && choice !== "now") {
      setChatFinding(null);
    }
    toast(choice === "now" ? "Back on the list"
                           : `Reminding you ${remindIn(
                               Math.floor(Date.now() / 1000)
                               + { hour: 3600, tomorrow: 86400, week: 604800,
                                   month: 2592000 }[choice])}`);
  } catch (e) {
    toast(e.message);
    btns.forEach((b) => { b.disabled = false; });
  }
}

function openSnoozePop(anchor, f, btns) {
  const rows = SNOOZE_OPTIONS.map(([id, label]) =>
    `<button class="btn small snoozeopt" data-for="${id}">${esc(label)}</button>`
  ).join("");
  setChipPop(anchor, "Remind me", `<div class="snoozeopts">${rows}</div>`
    + `<p class="pnote">It stays exactly as it is — still open, still yours to
       decide. This only stops it asking until then.</p>`);
  $("#chipPop").querySelectorAll(".snoozeopt").forEach((btn) =>
    btn.addEventListener("click", () => {
      closeChipPop();
      snoozeFinding(f, btn.dataset.for, btns);
    }));
}

// Discuss: hand the finding to the chat and go there. The action bar that
// appears above the composer is what makes it a discussion you can end
// rather than a detour — Fix it, I've fixed it and Remind me later are one
// press away without coming back to this tab.
async function discussFinding(f, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    switchView("terminal");
    // Ask on a card opens the conversation about it, not the list.
    askShow("chat");
    const out = await chatSwitching(() => api(`api/finding/${f.ts}/discuss`, {
      method: "POST", body: JSON.stringify(chatWho()) }));
    if (out && out.face === "terminal") {
      // Claude Code's own terminal: the server opened a window whose first
      // message is the card. The card's presses stay on the card.
      showTerminalFrame();
      toast("Opened in the terminal");
    } else {
      // The new conversation is this viewer's by its key, not by whichever
      // conversation another device attached last.
      if (out && out.key) chatReconnect(out.key, out.session_id);
      setChatFinding(f);
    }
  } catch (e) {
    toast(e.message);
  } finally {
    btns.forEach((b) => { b.disabled = false; });
  }
}

// Whether there is a window to undo out of. The server refuses the press
// without one, so this is the card holding the same rule rather than a
// second answer to it.
function findCanUndo(f) {
  return !!(f.fix_started && f.fix_ended);
}

// What the fix actually did, on a card that is offering to undo it. The
// two numbers are separate because the undo treats them differently and
// the difference is the thing worth knowing BEFORE pressing: files come
// back, service calls are listed. A run that changed neither says so, or
// the button looks like it is offering something it is not.
function fixFootLine(f) {
  const files = f.fix_files || 0;
  const calls = f.fix_calls || 0;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  // A run from before the window was recorded. "I could not tell" and
  // "nothing changed" are different claims, and only the second may sit
  // under a button offering to put it back — so this one says which, and
  // `findCanUndo` takes the button away rather than offering a press that
  // would answer "there was nothing to do" about a house that was changed.
  if (!findCanUndo(f)) {
    return "brAIn did not record what this fix changed — it ran before the "
      + "panel kept that window. `brain undo` in the terminal lists every "
      + "file Claude has edited.";
  }
  if (!files && !calls) {
    return "It changed no files and called no services — undoing it would "
      + "put nothing back.";
  }
  const parts = [];
  if (files) parts.push(`changed ${plural(files, "file")}`);
  if (calls) parts.push(`made ${plural(calls, "service call")}`);
  return `brAIn ${parts.join(" and ")}. Undo puts the files back`
    + (calls ? "; the service calls are listed, not reversed." : ".");
}

// One line about whether anything looked at this finding before it
// reached the tab, plus the way into the conversation that did.
//
// Absent entirely for a row from a producer that never needed triaging
// (an insight run had already read the house) — a badge on every card
// saying nothing happened is a badge people stop reading.
function triageLine(f) {
  const t = f.triage || {};
  // Nothing has judged it (still waiting, or a look that did not finish):
  // the card says "Unchecked" and the queue counts these once at the top,
  // so a stock sentence under every such card would say it twice.
  if (!t.verdict) return null;
  const untriaged = t.verdict === "untriaged";
  const reason = stripSignalRefs(t.reason || "");
  if (untriaged && !reason) return null;
  // A look whose reason said nothing about the house (an echo, a
  // paraphrase of the card, or where the row is listed — blanked by the
  // server) is no conclusion: no "brAIn checked" heading over nothing
  // (#1671). The record stays one press away under Ask.
  if (!reason && !t.elevated_by_person) return null;
  const box = el("p", "findtriage");
  if (untriaged) {
    box.classList.add("unchecked");
    box.appendChild(el("span", "findtriagelabel", "Not checked first"));
    if (reason) box.appendChild(el("span", null, reason));
  } else if (t.elevated_by_person) {
    // Two speakers, so two labels. The person's press heads the line, and
    // the sentence under it is brAIn's — said as brAIn's, or it reads as
    // if the person had written "this is not a fault".
    const when = t.elevated_at ? ` on ${shortDate(t.elevated_at)}` : "";
    box.appendChild(el("span", "findtriagelabel", `You brought this back${when}`));
    if (reason) {
      box.appendChild(el("span", "findtriagesaid",
        `${t.verdict === "held" ? "brAIn had said" : "brAIn checked"}: ${reason}`));
    }
  } else {
    box.appendChild(el("span", "findtriagelabel", "brAIn checked"));
    if (reason) box.appendChild(el("span", null, reason));
  }
  // Only a run that looked has a record to open. An untriaged row's run
  // id, where it has one, is the look that FAILED — and a button promising
  // "what it checked" beside "Not checked first" contradicts the label.
  if (t.run_id && !untriaged) box.appendChild(triageLink(f));
  return box;
}

// "signal 7": the first look's own numbering, which an older reply cites.
// The server takes it out of new reasons (`resident.strip_signal_refs`);
// this is the same rule for a reason stored before that.
const SIGNAL_LIST = String.raw`#?\s*\d+(?:\s*(?:,|and|&|or|-|–)\s*#?\s*\d+)*`;
const SIGNAL_PAREN = new RegExp(
  String.raw`\s*\(\s*(?:signals?|rows?|items?)\s*` + SIGNAL_LIST + String.raw`\s*\)`, "gi");
const SIGNAL_REF = new RegExp(
  String.raw`\b(signals?|rows?|items?)\s*` + SIGNAL_LIST + String.raw`\b`, "gi");
function stripSignalRefs(text) {
  const s = String(text || "");
  if (!/\d/.test(s)) return s;
  const out = s.replace(SIGNAL_PAREN, "").replace(SIGNAL_REF, (m, noun) => {
    const plural = /s$/i.test(noun);
    const base = noun.replace(/s$/i, "").toLowerCase();
    const word = plural ? `other ${base}s` : `another ${base}`;
    return /^[A-Z]/.test(noun) ? word[0].toUpperCase() + word.slice(1) : word;
  }).replace(/\s{2,}/g, " ").trim();
  return out || s;
}

// "3 Oct", with the year only when it is not this year ("3 Oct 2025"): the
// one short date every card, finding and history line says (#1332). Fixed
// English words, never the browser's locale order ("Oct 3").
const MONTH_WORDS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
  "Sep", "Oct", "Nov", "Dec"];
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];
const WEEKDAY_WORDS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
function shortDate(epoch) {
  const d = new Date(Number(epoch) * 1000);
  if (isNaN(d.getTime())) return "";
  const said = `${d.getDate()} ${MONTH_WORDS[d.getMonth()]}`;
  return d.getFullYear() === new Date().getFullYear() ? said : `${said} ${d.getFullYear()}`;
}
// "Tue 3 Oct": the weekday before the one short date.
function weekdayDate(epoch) {
  const d = new Date(Number(epoch) * 1000);
  if (isNaN(d.getTime())) return "";
  return `${WEEKDAY_WORDS[d.getDay()]} ${shortDate(epoch)}`;
}

// Where a finding came from, on one line. A long title ends in an
// ellipsis, so the whole of it rides in the element's title.
function srcChip(text) {
  const chip = el("span", "findsrc", text);
  chip.title = text;
  return chip;
}

// The record of the run that judged it. Opened through the same reader
// every other engine-store run uses: those turns ran under the analyst's
// read-only scoping, so they are read and never resumed.
function triageLink(f) {
  const t = f.triage || {};
  const btn = el("button", "btn tiny ghost", "See what it checked");
  tip(btn, "Opens the conversation brAIn had about this finding. It is a "
    + "record — you can read it and ask a new chat about it, not continue it.");
  btn.addEventListener("click", () => viewConversation({
    id: t.run_id,
    source: "triage",
    title: f.text || "",
    age: t.at ? timeAgo(new Date(t.at * 1000).toISOString()) : "",
  }));
  return btn;
}

const LEGACY_PLAN_MARK = "this plan was written before brAIn checked";
function planRefused(plan) {
  if (!plan || typeof plan !== "object" || !Object.keys(plan).length) return false;
  if (plan.can_fix && (plan.ops || []).length) return false;
  if (!(plan.summary || (plan.steps || []).length || plan.at
        || plan.ops_refused || plan.needs_you)) return false;
  return !String(plan.ops_refused || "").startsWith(LEGACY_PLAN_MARK);
}

