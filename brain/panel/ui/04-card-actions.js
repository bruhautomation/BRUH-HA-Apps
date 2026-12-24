// ------------------------------------------------------------------ actions

// `inPlace` regenerates an asked card as itself. Without it, handing a
// question over is asking it afresh — which is what the ask bar means,
// and what Regenerate used to do by accident: a second card with the
// same answer, the first left where it was.
async function generate(categoryOrId, question, inPlace = false) {
  try {
    const custom = !!(categoryOrId && categoryOrId.startsWith("custom-"));
    const body = custom && (inPlace || !question)
      ? { id: categoryOrId, question: question || "" }
      : question
        ? { question }
        : { category: categoryOrId };
    const res = await api("api/generate", { method: "POST", body: JSON.stringify(body) });
    // The interpreter read the sentence (`interpret`) and may have sent it
    // more than one way at once. `routes` is what it read; every key below
    // is where each part landed, and each says so in its own words.
    if (res && Array.isArray(res.routes)) {
      showRouted(res);
      if ((res.queued || []).length) { await refreshStatus(); fastPoll(); }
      return;
    }
    // "learn about the boiler" isn't a card — the server routed it to a study
    // session instead, and there is nothing on the dashboard to wait for.
    if (res && "learning" in res) {
      toast(res.learning
        ? `Studying ${res.learning} — it runs in the background; what it finds `
          + "lands in Memory and on Needs you"
        : "Studying whatever brAIn knows least about — check Memory shortly");
      return;
    }
    // "when the guests leave…" is not a question about the house, so it never
    // becomes a card. It goes to the same queue the `brain.intent` service
    // writes to, and what comes back is a card on Proposals — including when
    // brAIn will not arm it, because a sentence somebody typed always gets an
    // answer. Naming where to look is the whole toast: nothing appears here.
    // "design my evening for the living room" is a room, not a question.
    // A refusal comes back on the request (composing is deterministic and
    // costs one fetch) and an offer does not, because naming the four is
    // a Claude run and a request cannot wait on one.
    if (res && ("scenes" in res || (res.refused && "area" in res))) {
      // The server says which it is doing: offering them, or (with brAIn
      // acting without asking) writing them now. "Nothing runs until you
      // accept it" over scenes being written was the toast lying.
      toast(res.refused
        ? res.refused
        : res.say || `Designing four scenes for the ${res.scenes} — ${res.lights} `
          + "lights. They land on Needs you in a moment, with a preview.");
      return;
    }
    if (res && "intent" in res) {
      toast(res.intent_say || ("Working out what that means — it lands on "
        + "Needs you in a moment. Nothing runs until you accept it."));
      return;
    }
    await refreshStatus();
    fastPoll();
  } catch (e) {
    toast(e.message);
  }
}

// What the interpreter did with one sentence, said once. The parts are the
// same toasts the ask bar's patterns always produced, joined, plus the two
// the patterns never had: a fact kept, and a "why" being looked into.
function showRouted(res) {
  const said = [];
  if ((res.queued || []).length) said.push("Making a card for that");
  // A conversation, not a question about the house: it goes to Ask, where
  // its answer is a chat reply and never a card (#1083).
  if (res.chat) askAbout(res.chat, null, res.chat);
  if ("intent" in res) {
    said.push(res.intent_say
      ? res.intent_say.replace(/\.$/, "")
      : "working out the automation — it lands on Needs you, and nothing runs "
        + "until you accept it");
  }
  // On brAIn's timer (⚙ › Scheduled events), or refused: said either way.
  if (res.timed) {
    said.push(String(res.timed.say || `brAIn will not do that: ${res.timed.refused}`)
      .replace(/\.$/, ""));
  }
  if ("learning" in res) {
    said.push(res.learning ? `studying ${res.learning} in the background`
      : "studying what brAIn knows least about");
  }
  if ((res.remembered || []).length) said.push("kept that in memory");
  if ("scenes" in res) {
    said.push(res.say ? res.say.replace(/\.$/, "")
      : `designing four scenes for the ${res.scenes}`);
  }
  if (res.refused) said.push(res.refused);
  if (res.explain) {
    said.push("looking into why");
    watchExplain(res.explain);
  }
  if (said.length) {
    const text = said.join("; ");
    // brAIn's name keeps its own capitals, at the start of a sentence too.
    toast((/^brAIn\b/.test(text) ? text : text.charAt(0).toUpperCase() + text.slice(1)) + ".");
  }
}

// A why-answer, polled until it lands. One at a time: a second question
// replaces the first, because the block under the bar is one answer.
let explainWatch = null;
async function watchExplain(id) {
  const box = $("#askExplain");
  if (!box) return;
  explainWatch = id;
  box.classList.remove("hidden");
  box.replaceChildren(el("p", "askexplain-wait", "Looking into why…"));
  for (let i = 0; i < 120 && explainWatch === id; i++) {
    let got = null;
    try {
      got = await api(`api/explain/${encodeURIComponent(id)}`);
    } catch (e) {
      got = { state: "error", answer: e.message };
    }
    if (got && got.state !== "running") {
      if (explainWatch === id) renderExplain(box, got);
      return;
    }
    await new Promise((r) => setTimeout(r, 2000));
  }
}

function renderExplain(box, got) {
  const head = el("div", "askexplain-head");
  head.append(el("b", null, got.question || "Why"));
  const close = el("button", "btn small ghost", "✕");
  tip(close, "Close this answer");
  close.type = "button";
  close.addEventListener("click", () => {
    explainWatch = null;
    box.classList.add("hidden");
    box.replaceChildren();
  });
  head.append(close);
  const body = [head, el("p", "askexplain-answer", got.answer || "")];
  if ((got.cited || []).length) {
    const list = el("ul", "askexplain-cited");
    got.cited.forEach((c) => list.append(el("li", null, c)));
    body.push(list);
  }
  if (got.offer) {
    // The change is the NEXT turn, not this one: it fills the bar and the
    // person sends it, which is the card menu's "Make this an automation".
    const next = el("button", "btn small", got.offer);
    next.type = "button";
    tip(next, "Put this in the question bar to ask for it");
    next.addEventListener("click", () => seedAsk(got.offer));
    body.push(next);
  }
  box.replaceChildren(...body);
}

// One ✕ for every kind of card, and it means the same thing for all of them:
// gone. brAIn proposes the cards a given home should have, so the way to get
// one back is to ask for it again — not to fish it out of a graveyard.
async function deleteCard(id, catInfo, name) {
  const label = name || (catInfo && catInfo.title) || "this card";
  if (!window.confirm(
    `Delete “${label}” and its history? This can't be undone — ask for it `
    + "again any time and brAIn will build it fresh.")) return;
  try {
    await api(`api/card/${id}`, { method: "DELETE" });
    delete state.viewing[id];
    delete state.history[id];
    delete state.prevLatest[id];
    await Promise.all([refreshStatus(), refreshInsights()]);
    render();
    toast("Card deleted");
  } catch (e) {
    toast(e.message);
  }
}

// A question the ask bar made a card of that turned out not to be about
// the house is answered in Ask instead (#1135): no card, and one toast
// saying where the answer is. Jobs already handed over when the page
// loaded were said by the page that asked.
const handedToChat = new Set();
let handoffPrimed = false;
// A New insight this page asked for that brAIn could not make from the
// house comes back as a question, kept on the card (`clarify`, drawn on
// it for every page): the page that pressed Create also opens the card's
// edit box at once, with what was typed and the question above it.
const askedHere = new Set();
function noteClarifyQuestions() {
  const cats = (state.status && state.status.categories) || [];
  cats.forEach((cat) => {
    if (!cat.clarify || !askedHere.has(cat.id)) return;
    askedHere.delete(cat.id);
    openUserEdit(cat);
  });
}

function noteChatHandoffs() {
  const jobs = (state.status && state.status.jobs) || {};
  Object.entries(jobs).forEach(([jid, j]) => {
    // Neither yet, or asked again: the next ending is said in its turn.
    if (!j || !(j.to_chat || j.unanswered)) { handedToChat.delete(jid); return; }
    if (handedToChat.has(jid)) return;
    handedToChat.add(jid);
    if (!handoffPrimed) return;
    if (j.unanswered) {
      // Said in the place of a card there is none of (`makeCard`); a card
      // asked again keeps its place and what it said, so it is said here.
      if (insightFor(jid)) toast(j.unanswered);
      return;
    }
    if (j.to_chat === "from_chat") {
      toast("That was not about the house, so no report was made — it stays in Ask.");
      return;
    }
    toast("That was not about the house, so brAIn answered it in Ask.", null, {
      label: "Open",
      run: () => {
        switchView("terminal");
        chatReconnect(j.to_chat);
        askShow("chat");
      },
    });
  });
  handoffPrimed = true;
}

// `fresh`: the answer must be read now rather than from the server's copy
// (`server._status_read`), for a change made outside this page, such as a
// sign-in finishing.
async function refreshStatus(fresh) {
  state.status = await api(fresh ? "api/status?fresh=1" : "api/status");
  // A new note shows as a count on the Notes segment within a minute.
  if (Date.now() - notesState.at > NOTES_POLL_MS) refreshNotes();
  noteChatHandoffs();
  noteClarifyQuestions();
  renderIfChanged();
  // The folded line's head counts brAIn's own problems, which the render
  // key does not carry either.
  syncQuietHead();
  // The dot reads the status line's own state, which the render key above
  // does not carry, so it is repainted on every poll — one attribute.
  renderStatusDot();
  paintVersion();
  // The empty Cards note says why there are none, and the budget pause it
  // may name starts and ends on this poll.
  const grid = $("#grid");
  const note = grid && grid.children.length === 1 ? grid.firstElementChild : null;
  if (note && note.dataset.plain === "1" && note.dataset.paused !== cardsPausedWords()) {
    paintCardsEmpty(grid, "");
  }
}

// The version under the logo (`#versionChip`): one link to this release's
// entry in the changelog. GitHub's anchor for "## 2.18.5" is "2185", the
// heading with its dots dropped; a version that is not a number ("dev")
// links to the top of the file. It says the number and nothing else: a
// pending restart is Today's status line and one Diagnostics row, and a red
// "restart needed" beside the number repeated it on every ⚙ screen (#1819).
// What's new still says which changes wait for the restart.
const CHANGELOG_URL = "https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/brain/CHANGELOG.md";

function paintVersion() {
  const a = $("#versionChip");
  const text = $("#versionText");
  if (!a || !text) return;
  const s = state.status || {};
  let v = String(s.version || "").trim();
  if (!v) v = text.textContent.trim().replace(/^v/, "").replace(/ ·.*$/, "");
  if (!v || v.includes("{{")) return;
  text.textContent = "v" + v;
  a.href = CHANGELOG_URL + (/^\d+(\.\d+)*$/.test(v) ? "#" + v.replace(/\./g, "") : "");
  a.title = `What changed in brAIn ${v}`;
  a.setAttribute("aria-label", `brAIn ${v}: what's new (the changelog)`);
  const bar = $("#barVersion");
  if (bar) {
    bar.querySelector(".vertext").textContent = "v" + v;
    bar.href = a.href;
    bar.title = a.title;
    bar.setAttribute("aria-label", a.getAttribute("aria-label"));
  }
}

// What's new: the version opens the release notes INSIDE the panel, read
// off the Supervisor (`/api/changelog`) — the owner wants to read them
// without leaving Home Assistant. The link's own href (GitHub) stays, so a
// middle-click or a page with no script still reaches the published file,
// and it is the fallback the dialog offers when the notes will not come.
// The releases newer than the one this browser last read are marked "New"
// (in words — a colour alone is the design system's own refusal), and a
// restart Home Assistant still owes is said above them, because some of
// what the notes describe arrives only when it happens.
const WHATS_NEW_SEEN = "brain.whatsnew.seen";
const WHATS_NEW_SHOWN = 12;

function versionNewer(a, b) {
  const pa = String(a || "").split(".").map((n) => parseInt(n, 10) || 0);
  const pb = String(b || "").split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d > 0;
  }
  return false;
}

function whatsNewRelease(sec, seen) {
  const fresh = !!seen && versionNewer(sec.version, seen);
  const box = el("section", "wnrel" + (fresh ? " new" : ""));
  box.dataset.version = sec.version;
  const head = el("h3", "wnhead", "v" + sec.version);
  if (fresh) head.appendChild(el("span", "wnnew", "New"));
  box.appendChild(head);
  const body = el("div", "wntext");
  // `mdToHtml` escapes before it emits anything, so the notes are text.
  body.innerHTML = mdToHtml(sec.text || "");
  box.appendChild(body);
  return box;
}

async function openWhatsNew() {
  const body = $("#whatsNewBody");
  const restart = $("#whatsNewRestart");
  body.textContent = "Loading…";
  const integ = (state.status || {}).integration || {};
  restart.hidden = integ.restart_pending !== true;
  restart.textContent = restart.hidden ? "" :
    "Some of these changes take effect only after Home Assistant restarts. "
    + "The card in Needs you restarts it.";
  openBox("#whatsNewModal");
  let data;
  try {
    data = await api("api/changelog");
  } catch (e) {
    data = { sections: [], error: e.message };
  }
  const sections = data.sections || [];
  body.textContent = "";
  if (!sections.length) {
    body.appendChild(el("p", "wnerror",
      (data.error || "brAIn could not read the release notes.")
      + " They are also published online."));
    const a = el("a", "btn wnfallback", "Open the release notes");
    a.href = $("#versionChip").href || CHANGELOG_URL;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    body.appendChild(a);
    return;
  }
  const seen = prefGet(WHATS_NEW_SEEN) || "";
  let shown = 0;
  const more = () => {
    const next = sections.slice(shown, shown + WHATS_NEW_SHOWN);
    next.forEach((sec) => moreBtn.before(whatsNewRelease(sec, seen)));
    shown += next.length;
    moreBtn.hidden = shown >= sections.length;
  };
  const moreBtn = el("button", "btn wnmore", "Show older releases");
  moreBtn.type = "button";
  moreBtn.addEventListener("click", more);
  body.appendChild(moreBtn);
  more();
  // Read now: what is marked new is what arrived since this moment.
  prefSet(WHATS_NEW_SEEN, sections[0].version);
}

for (const link of [$("#versionChip"), $("#barVersion")]) link.addEventListener("click", (ev) => {
  // A modified press keeps the link's own meaning (a new tab, a window).
  if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || ev.button) return;
  ev.preventDefault();
  openWhatsNew();
});
$("#whatsNewClose").addEventListener("click", () => closeBox("#whatsNewModal"));
$("#whatsNewModal").addEventListener("click", (ev) => {
  if (ev.target === $("#whatsNewModal")) closeBox("#whatsNewModal");
});

async function refreshInsights() {
  const data = await api("api/insights");
  const prev = state.insights;
  state.insights = data.insights || [];
  state.insightsLoaded = true;
  // a regenerated insight invalidates its cached history/diff data
  state.insights.forEach((i) => {
    const old = prev.find((p) => p.id === i.id);
    if (old && old.generated_at !== i.generated_at) {
      delete state.history[i.id];
      delete state.prevLatest[i.id];
    }
  });
}

function anyActive() {
  const jobs = (state.status && state.status.jobs) || {};
  return Object.values(jobs).some((j) =>
    ACTIVE_STATES.includes(j.state));
}

function fastPoll() {
  clearTimeout(state.pollTimer);
  const tick = async () => {
    const hadActive = anyActive();
    await refreshStatus().catch(() => {});
    if (hadActive && !anyActive()) {
      // A run just finished. Both lists can have changed — an insight run
      // rewrites its card AND may have turned up a problem — and neither
      // fetch depends on the other, so don't pay for them in series.
      await Promise.all([
        refreshInsights().catch(() => {}),
        refreshToday(),
      ]);
      if (currentView === "findings") renderFindings();
    } else if (state.status) {
      updateFindBadge(state.status.findings_open);
    }
    renderIfChanged();
    refreshOpenSettings();
    state.pollTimer = setTimeout(tick, anyActive() ? 2500 : 20000);
  };
  state.pollTimer = setTimeout(tick, 2500);
}

// ------------------------------------------------------------------ modal

// The report whole: what the card says, then its chart. An all-fine run
// has no chart, and a card folded into the quiet line or into its finding
// is read only here, so a chart alone would be an empty box.
// `live` for `makeFrame`'s reason: expanding a card pinned to a past run
// must not overlay today's readings on March's visualization.
function openModal(insight, live = true) {
  $("#modalIcon").textContent = insight.icon || "✨";
  $("#modalTitle").textContent = insight.title || "";
  const text = $("#modalText");
  text.textContent = "";
  const chip = verdictChip(insight);
  if (chip) text.appendChild(chip);
  if (insight.unchecked) text.appendChild(el("p", "nextstep unchecked", insight.unchecked));
  if (insight.summary) {
    const [lead, rest] = splitLead(live ? insight.summary : withoutVerdictLead(insight.summary));
    const said = summaryNode(lead || rest, !!lead);
    if (lead && rest) said.appendChild(document.createTextNode(` ${rest}`));
    text.appendChild(said);
  }
  if (insight.next && insight.verdict && insight.verdict !== "all fine") {
    const step = el("p", "nextstep");
    step.appendChild(el("strong", null, "Next: "));
    step.appendChild(document.createTextNode(insight.next));
    text.appendChild(step);
  }
  if ((insight.highlights || []).length) text.appendChild(highlightTiles(insight));
  if (insight.generated_at) {
    text.appendChild(el("p", "cardage",
      `${live ? "Updated" : "From"} ${timeAgo(madeAt(insight))}`));
  }
  $("#modalBody").scrollTop = 0;
  const frame = $("#modalFrame");
  const blank = !String(insight.html || "").trim();
  frame.classList.toggle("hidden", blank);
  const frameId = `modal-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  // A reused element keeps the last card's height until this one reports.
  frame.style.height = "";
  frame.srcdoc = cardDoc(insight.html, frameId) + SIZE_SNIPPET(frameId);
  openBox("#modal");
  // The expanded view is where a live card is most worth being live —
  // it is the one you sit and watch. `#modalFrame` is a reused element
  // rather than a rebuilt one, so it stays in the DOM after the modal
  // closes; `liveTick`'s visibility test is what stops it being polled
  // for the rest of the session.
  if (live && !blank) watchLive(frameId, insight);
}

$("#modalClose").addEventListener("click", () => closeBox("#modal"));
$("#modal").addEventListener("click", (ev) => {
  if (ev.target === $("#modal")) closeBox("#modal");
});
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    closeChipPop();
    closeTermMenu();
    // The record a card run was shown as goes with its dialog.
    if ($("#convViewModal").classList.contains("open")) closeConvView();
    document.querySelectorAll(".modal.open").forEach((m) => closeBox("#" + m.id));
  }
});

// ------------------------------------------------------ prompt edit modal

// "07:00, 19:00" ⇄ ["07:00","19:00"]. Returns null for empty, undefined
// (after a toast) when a chunk isn't a valid HH:MM time.
function parseTimes(text) {
  const chunks = String(text || "").split(/[,\s]+/).filter(Boolean);
  if (!chunks.length) return null;
  const out = [];
  for (const c of chunks) {
    const m = c.match(/^([01]?\d|2[0-3]):([0-5]\d)$/);
    if (!m) {
      toast(`“${c}” isn't a time — use 24h HH:MM, e.g. 07:00, 19:00`);
      return undefined;
    }
    const norm = `${m[1].padStart(2, "0")}:${m[2]}`;
    if (!out.includes(norm)) out.push(norm);
  }
  return out.sort();
}

function timesToText(schedule) {
  return Array.isArray(schedule) ? schedule.join(", ") : "";
}

// "default" placeholder on interval inputs shows the CURRENT effective
// default (⚙ Settings override, else the add-on configuration).
function defaultHoursPlaceholder(input) {
  const s = state.status;
  const hours = s && s.refresh_hours;
  input.placeholder = hours != null
    ? (hours > 0 ? `default: ${Math.round(hours)}h` : "default: off")
    : "default";
}

let editCatId = null;

function openEdit(cat) {
  editCatId = cat.id;
  $("#editIcon").textContent = cat.icon || "✨";
  $("#editTitle").textContent = `${cat.title} — edit card`;
  $("#editDesc").textContent = cat.description || "";
  $("#editName").value = cat.title || "";
  $("#editName").placeholder = cat.default_title || "Card name";
  $("#editIconIn").value = cat.icon || "";
  $("#editIconIn").placeholder = cat.default_icon || "✨";
  $("#editFocus").value = cat.focus || "";
  $("#editEnabled").checked = cat.enabled !== false;
  $("#editHours").value = cat.refresh_hours == null ? "" : cat.refresh_hours;
  defaultHoursPlaceholder($("#editHours"));
  $("#editTimes").value = timesToText(cat.schedule);
  const overridden = cat.focus_overridden || cat.renamed || cat.enabled === false
    || cat.refresh_hours != null || (cat.schedule && cat.schedule.length);
  $("#editReset").classList.toggle("hidden", !overridden);
  // Closed, and emptied: the dialog is one element reused for every card,
  // so a prompt left open from the last one would greet this card with
  // another card's blocks — the same trap `setChatFinding` clears.
  $("#editPrompt").hidden = true;
  $("#editPromptSections").textContent = "";
  $("#editPromptText").value = "";
  openBox("#editModal");
}

// The whole prompt, rebuilt rather than replayed. Half the blocks in it
// are live — the findings block, what brAIn has measured, what this card
// said last time — so showing a stored copy of what produced the card on
// screen would be showing a house that has moved on. What somebody
// iterating needs is "what goes out if I press Save & regenerate",
// and that is what this asks for.
async function loadPromptView() {
  const box = $("#editPrompt");
  const secs = $("#editPromptSections");
  const text = $("#editPromptText");
  box.hidden = false;
  $("#editShowPrompt").disabled = true;
  secs.textContent = "";
  text.value = "";
  $("#editPromptSize").textContent = "Building it…";
  try {
    const d = await api(`api/prompt/${editCatId}/preview`);
    secs.innerHTML = (d.sections || []).map((sec) =>
      `<div class="psec"><span class="pname${sec.yours ? " pmine" : ""}">`
      + `${esc(sec.name)}</span>`
      + `<span class="pwhat">${esc(sec.what || "")}</span>`
      + `<span class="psize">${sec.chars ? fmtChars(sec.chars) : "—"}</span></div>`
    ).join("");
    text.value = d.system + "\n\n" + d.prompt;
    // `~` on the token figure everywhere it appears: it is derived from a
    // character count, not counted, and a bare number here would be read
    // as the one on the bill.
    $("#editPromptSize").textContent =
      `${fmtChars(d.chars)} · ~${fmtChars(d.tokens)} tokens · `
      + `${d.mode === "search" ? "search mode — the data section is a map and "
        + "the run fetches what it needs" : "snapshot mode — the whole home "
        + "is posted with the prompt"}`;
  } catch (e) {
    $("#editPromptSize").textContent = e.message;
  } finally {
    $("#editShowPrompt").disabled = false;
  }
}

function fmtChars(n) {
  return n >= 1000 ? `${Math.round(n / 1000)}k` : String(n);
}

$("#editShowPrompt").addEventListener("click", loadPromptView);
$("#editPromptHide").addEventListener("click", () => {
  $("#editPrompt").hidden = true;
});
$("#editPromptCopy").addEventListener("click", () =>
  copyOrSelect($("#editPromptText").value, "Prompt copied"));


async function saveEdit(regen) {
  const hours = $("#editHours").value.trim();
  const schedule = parseTimes($("#editTimes").value);
  if (schedule === undefined) return;
  const body = {
    // blank name/icon fall back to the shipped ones rather than erroring —
    // the placeholder already shows what emptying the field gives you
    title: $("#editName").value.trim(),
    icon: $("#editIconIn").value.trim(),
    focus: $("#editFocus").value,
    enabled: $("#editEnabled").checked,
    refresh_hours: hours === "" ? null : Math.round(Number(hours)),
    schedule,
  };
  try {
    await api(`api/prompt/${editCatId}`, { method: "PUT", body: JSON.stringify(body) });
    closeBox("#editModal");
    await refreshStatus();
    render();
    if (regen) {
      generate(editCatId);
    } else {
      toast("Prompt saved");
    }
  } catch (e) {
    toast(e.message);
  }
}

$("#editSave").addEventListener("click", () => saveEdit(false));
$("#editSaveRegen").addEventListener("click", () => saveEdit(true));
$("#editReset").addEventListener("click", async () => {
  try {
    await api(`api/prompt/${editCatId}`, { method: "DELETE" });
    closeBox("#editModal");
    toast("Restored this card's shipped name, icon and prompt");
    await refreshStatus();
    render();
  } catch (e) {
    toast(e.message);
  }
});
$("#editDelete").addEventListener("click", async () => {
  const cat = (state.status.categories || []).find((c) => c.id === editCatId);
  closeBox("#editModal");
  await deleteCard(editCatId, cat || { id: editCatId },
    cat ? cat.title : editCatId);
});
$("#editClose").addEventListener("click", () => closeBox("#editModal"));
$("#editModal").addEventListener("click", (ev) => {
  if (ev.target === $("#editModal")) closeBox("#editModal");
});

// ------------------------------------------------- ad-hoc card name modal
// Cards born from an Ask question have no recurring definition to edit —
// only the label and icon they carry on the dashboard.

let nameInsightId = null;

function openNameEdit(insight) {
  nameInsightId = insight.id;
  $("#nameIcon").textContent = insight.icon || "✨";
  $("#nameTitleBar").textContent = `${insight.category_title || "Custom"} — rename card`;
  $("#nameName").value = insight.category_title || "";
  $("#nameIconIn").value = insight.icon || "";
  openBox("#nameModal");
}

$("#nameSave").addEventListener("click", async () => {
  const name = $("#nameName").value.trim();
  if (!name) { toast("Give the card a name"); return; }
  try {
    await api(`api/insight/${nameInsightId}`, {
      method: "PUT",
      body: JSON.stringify({ name, icon: $("#nameIconIn").value.trim() }),
    });
    closeBox("#nameModal");
    await refreshInsights();
    render();
    toast("Card renamed");
  } catch (e) {
    toast(e.message);
  }
});
$("#nameDelete").addEventListener("click", async () => {
  const id = nameInsightId;
  closeBox("#nameModal");
  await deleteCard(id, null, $("#nameName").value.trim());
});
$("#nameClose").addEventListener("click", () => closeBox("#nameModal"));
$("#nameModal").addEventListener("click", (ev) => {
  if (ev.target === $("#nameModal")) closeBox("#nameModal");
});

// ------------------------------------------------ user-defined insights UI

let userEditId = null; // null = create mode

function openNewInsight(prefill) {
  userEditId = null;
  $("#newTitleBar").textContent =
    prefill && prefill.focus ? "Save as recurring insight" : "New insight";
  $("#newName").value = (prefill && prefill.title) || "";
  $("#newIcon").value = (prefill && prefill.icon) || "";
  $("#newFocus").value = (prefill && prefill.focus) || "";
  $("#newAsk").hidden = true;
  $("#newHours").value = "";
  defaultHoursPlaceholder($("#newHours"));
  $("#newTimes").value = "";
  $("#newEnabledRow").classList.add("hidden");
  $("#newDelete").classList.add("hidden");
  $("#newSave").textContent = "Create & generate";
  openBox("#newModal");
}

function openUserEdit(cat) {
  userEditId = cat.id;
  $("#newAsk").textContent = cat.clarify || "";
  $("#newAsk").hidden = !cat.clarify;
  $("#newTitleBar").textContent = `${cat.title} — edit insight`;
  $("#newName").value = cat.title || "";
  $("#newIcon").value = cat.icon || "";
  $("#newFocus").value = cat.focus || "";
  $("#newHours").value = cat.refresh_hours == null ? "" : cat.refresh_hours;
  defaultHoursPlaceholder($("#newHours"));
  $("#newTimes").value = timesToText(cat.schedule);
  $("#newEnabled").checked = cat.enabled !== false;
  $("#newEnabledRow").classList.remove("hidden");
  $("#newDelete").classList.remove("hidden");
  $("#newSave").textContent = "Save";
  openBox("#newModal");
}

async function saveUserInsight() {
  const hours = $("#newHours").value.trim();
  const schedule = parseTimes($("#newTimes").value);
  if (schedule === undefined) return;
  const body = {
    title: $("#newName").value.trim(),
    icon: $("#newIcon").value.trim(),
    focus: $("#newFocus").value.trim(),
    refresh_hours: hours === "" ? null : Math.round(Number(hours)),
    schedule,
  };
  if (!body.title) { toast("Give the insight a name"); return; }
  if (!body.focus) { toast("Describe what Claude should analyze"); return; }
  try {
    if (userEditId) {
      body.enabled = $("#newEnabled").checked;
      await api(`api/user_category/${userEditId}`, {
        method: "PUT", body: JSON.stringify(body) });
      toast("Insight updated");
    } else {
      const made = await api("api/user_category", { method: "POST", body: JSON.stringify(body) });
      if (made && made.id) askedHere.add(made.id);
      toast("Making the card — brAIn asks here if it needs more to go on");
    }
    closeBox("#newModal");
    await refreshStatus();
    render();
    fastPoll();
  } catch (e) {
    toast(e.message);
  }
}

$("#newSave").addEventListener("click", saveUserInsight);
$("#newDelete").addEventListener("click", async () => {
  if (!userEditId) return;
  const id = userEditId;
  const name = $("#newName").value.trim();
  closeBox("#newModal");
  await deleteCard(id, { id, user: true, title: name }, name);
});
$("#newClose").addEventListener("click", () => closeBox("#newModal"));
$("#newModal").addEventListener("click", (ev) => {
  if (ev.target === $("#newModal")) closeBox("#newModal");
});
// Insights › Cards' New insight opens it (#1923, #1945): asking a question still makes
// a card and "＋ Make recurring" still schedules it, but an owner looking for
// how to add a card looks on the cards, not in Ask.
$("#newCardBtn").addEventListener("click", () => openNewInsight());

