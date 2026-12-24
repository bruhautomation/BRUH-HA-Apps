// ------------------------------------------------------------------ cards

function jobFor(id) {
  return (state.status && state.status.jobs && state.status.jobs[id]) || {};
}

function insightFor(id) {
  return state.insights.find((i) => i.id === id);
}

const ACTIVE_STATES = ["queued", "collecting", "searching", "generating", "parsing", "fixing"];

function phaseLabel(jobState) {
  return {
    queued: "Queued…",
    collecting: "Gathering your home's data…",
    searching: "Looking up what this needs…",
    generating: "Claude is analyzing & designing…",
    parsing: "Rendering visualization…",
    fixing: "Working on the fix…",
  }[jobState] || "Working…";
}

// What the run is spending, while it is spending it.
//
// A generation is minutes of spinner, and the only thing that made it
// visible afterwards was the usage pill moving with nothing on screen
// saying which card moved it. The size is knowable the moment the prompt
// exists, so it is said then: an ad-hoc question posts the WHOLE home
// (every entity, not the category's slice), which is why one costs several
// times what a category card costs, and that is a fact worth reading
// before the answer arrives rather than inferring from a percentage later.
function jobSentNote(job) {
  if (!job || !job.prompt_chars) return "";
  const parts = [];
  // A searching run is given no entities — it is given a map and goes and
  // fetches what it needs — so it must not claim a count the snapshot path
  // would have meant literally.
  if (job.entities) parts.push(`${job.entities} entities`);
  parts.push(`~${fmtTokens(job.prompt_chars / 4)} tokens sent`);
  return parts.join(" · ");
}

// ------------------------------------------------------- insight history

// generated_at ISO → history filename stamp ("2026-07-19T08:30:00" → "…T08-30-00")
function stampOf(iso) {
  return String(iso || "").replace(/:/g, "-");
}

function fmtRun(ts) {
  const d = new Date(ts.slice(0, 10) + "T" + ts.slice(11).replace(/-/g, ":"));
  if (isNaN(d.getTime())) return ts;
  return `${shortDate(d.getTime() / 1000)}, ${fmtClock(d.getTime() / 1000)}`;
}

async function loadHistory(id) {
  if (state.history[id]) return state.history[id];
  const data = await api(`api/insight/${id}/history`).catch(() => ({ runs: [] }));
  const runs = data.runs || [];
  state.history[id] = runs;
  // fetch the run just before "latest" so highlight diffs work on the live card
  const ins = insightFor(id);
  if (ins && !state.prevLatest[id]) {
    const prev = runs.find((r) => r.ts !== stampOf(ins.generated_at));
    if (prev) {
      state.prevLatest[id] =
        await api(`api/insight/${id}/history/${prev.ts}`).catch(() => null);
    }
  }
  return runs;
}

async function viewRun(id, ts) {
  if (!ts) {
    delete state.viewing[id];
    renderIfChanged();
    return;
  }
  try {
    const data = await api(`api/insight/${id}/history/${ts}`);
    const runs = await loadHistory(id);
    const idx = runs.findIndex((r) => r.ts === ts);
    let prev = null;
    if (idx >= 0 && idx + 1 < runs.length) {
      prev = await api(`api/insight/${id}/history/${runs[idx + 1].ts}`).catch(() => null);
    }
    state.viewing[id] = { ts, data, prev };
    renderIfChanged();
  } catch (e) {
    toast(e.message);
  }
}

// ["" (latest), ts, ts, …] oldest last — the latest run's own history copy
// (same stamp as the live card) is folded into "Latest"
function historyEntries(id, insight) {
  const latestStamp = stampOf(insight.generated_at);
  return [""].concat(
    (state.history[id] || []).filter((r) => r.ts !== latestStamp).map((r) => r.ts));
}

// ⋯ › Past versions: every run this report has kept, newest first, in the
// same popover the menu used. Picking one pins the card to it (the card
// then says so, with a way back to the latest).
async function openPastVersions(id, insight, card) {
  const anchor = card && card.querySelector(".card-head .actions .btn.icon");
  if (!anchor) return;
  await loadHistory(id);
  const entries = historyEntries(id, insight);
  const cur = state.viewing[id] ? state.viewing[id].ts : "";
  const rows = entries.map((ts, i) =>
    `<button class="cardmenuitem${ts === cur ? " on" : ""}" data-i="${i}">`
    + `<span class="cmtext"><b>${esc(ts ? fmtRun(ts) : "Latest")}</b></span></button>`)
    .join("");
  setChipPop(anchor, "Past versions", entries.length > 1
    ? `<div class="cardmenu">${rows}</div>`
    : "<p>Only the latest version so far.</p>");
  $("#chipPop").querySelectorAll(".cardmenuitem").forEach((row) =>
    row.addEventListener("click", () => {
      closeChipPop();
      viewRun(id, entries[Number(row.dataset.i)] || null);
    }));
}

async function stepRun(id, insight, dir) {
  await loadHistory(id);
  const entries = historyEntries(id, insight);
  const cur = state.viewing[id] ? state.viewing[id].ts : "";
  let idx = entries.indexOf(cur);
  if (idx === -1) idx = 0;
  const next = Math.min(Math.max(idx + dir, 0), entries.length - 1);
  if (next === idx) return;
  viewRun(id, entries[next] || null);
}

// `live` decides whether this frame is offered live readings. A card
// pinned to a PAST run must not be: paging back is how you see what the
// card said in March, and pushing today's door state into March's
// visualization makes it a hybrid of that run's prose and this
// afternoon's numbers — which is the two-ages confusion in its worst
// form, because nothing on screen could tell you it had happened.
function makeFrame(insight, live = true) {
  const wrapper = el("div", "viz");
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("title", insight.title || "Insight visualization");
  frame.setAttribute("loading", "lazy");
  const frameId = `${insight.id}-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  frame.srcdoc = cardDoc(insight.html, frameId) + SIZE_SNIPPET(frameId);
  wrapper.appendChild(frame);
  if (live) watchLive(frameId, insight);
  return wrapper;
}

function makeHistoryControls(id, insight, view) {
  const wrap = el("span", "hist");
  const entries = state.history[id] ? historyEntries(id, insight) : null;
  const older = el("button", "btn icon hstep", "‹");
  tip(older, "Older run");
  older.addEventListener("click", () => stepRun(id, insight, 1));
  // hide steppers that can't go anywhere: ‹ once history is known to end
  // here, › whenever the latest run is already showing
  if (entries) {
    const idx = Math.max(entries.indexOf(view ? view.ts : ""), 0);
    if (idx >= entries.length - 1) older.classList.add("hidden");
  }
  const sel = document.createElement("select");
  sel.className = "sel histsel";
  sel.title = "View a past run";
  const populate = () => {
    sel.textContent = "";
    historyEntries(id, insight).forEach((ts) => {
      const opt = document.createElement("option");
      opt.value = ts;
      opt.textContent = ts ? fmtRun(ts) : "Latest";
      sel.appendChild(opt);
    });
    sel.value = view ? view.ts : "";
  };
  if (state.history[id]) {
    populate();
  } else {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "Latest";
    sel.appendChild(opt);
    // lazy-load past runs on first interaction
    sel.addEventListener("focus", async () => {
      await loadHistory(id);
      populate();
    }, { once: true });
  }
  sel.addEventListener("change", () => viewRun(id, sel.value || null));
  const newer = el("button", "btn icon hstep", "›");
  tip(newer, "Newer run");
  newer.addEventListener("click", () => stepRun(id, insight, -1));
  if (!view) newer.classList.add("hidden");
  wrap.appendChild(older);
  wrap.appendChild(sel);
  wrap.appendChild(newer);
  return wrap;
}

// catInfo is null for ad-hoc "Ask" cards and insight is null until the
// answer lands, so an in-flight question has neither — `fallbackId` carries
// the job id for that case.
// Everything the card can do that isn't about what's on screen right now.
// Same popover the rest of the panel uses, so it closes the same way and only
// one is ever open — and each item gets its words, which is what six unlabelled
// glyphs never had room for.
function cardMenuButton(items) {
  const btn = el("button", "btn icon", "⋯");
  tip(btn, "More");
  btn.addEventListener("click", (ev) => {
    if (chipPopFor === btn) { closeChipPop(); return; }
    // `items` may be a function, read at the press: a menu whose rows
    // follow a poll (Today's status line) is built once and asked then.
    const list = typeof items === "function" ? items() : items;
    const rows = list.map(([icon, label, hint], i) =>
      `<button class="cardmenuitem" data-i="${i}">`
      + (icon ? `<span class="cmicon">${esc(icon)}</span>` : "")
      + `<span class="cmtext"><b>${esc(label)}</b>`
      + `<small>${esc(hint)}</small></span></button>`).join("");
    setChipPop(btn, "", `<div class="cardmenu">${rows}</div>`);
    $("#chipPop").querySelectorAll(".cardmenuitem").forEach((row) =>
      row.addEventListener("click", () => {
        closeChipPop();
        list[Number(row.dataset.i)][3]();
      }));
    if (ev.detail === 0) focusChipPop(0);   // pressed with a key
  });
  return btn;
}

// "Make this an automation": what a card says the house is missing, from
// its menu. The server already offered what it could on the Proposals tab
// (`_offer_card_opportunities`) — this is the door for the rest: one it did
// not send (paused, the day's cap, a question rather than a rule) goes into
// the ask bar for a person to read and send, and a card with none still
// offers the bar with "When " in it, because a person reading a card is the
// moment they think of the rule. Never sent from here: the ask bar is where
// somebody can read what they are about to ask for.
function cardAutomationItems(shown) {
  const opps = Array.isArray(shown.opportunities) ? shown.opportunities : [];
  const items = opps.slice(0, 2).map((opp) => (opp.queued
    ? ["", "See the automation it suggested",
      `On Needs you: “${opp.text}”`,
      () => switchView("findings")]
    : ["", "Make this an automation",
      `“${opp.text}”${opp.why ? ` — not offered yet: ${opp.why}` : ""}`,
      () => seedAsk(opp.sentence || opp.text)]));
  if (!opps.some((opp) => !opp.queued)) {
    items.push(["", "Make an automation from this",
      "Finish the sentence in Ask, then send it", () => seedAsk("When ")]);
  }
  return items;
}

function seedAsk(text) {
  // Asking is the Ask tab's: the sentence goes into the chat's composer for
  // a person to read and send.
  switchView("terminal");
  const input = $("#chatInput");
  if (!input) return;
  input.value = text;
  input.dispatchEvent(new Event("input"));
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

// ---- a report and a finding about the same thing ----------------------
//
// A card's prose and an open finding used to tell the same story twice
// with nothing joining them: the security report said an automation
// disarmed the alarm at 4:17, and Needs you held a finding about that
// automation, and neither knew the other was there. They are linked by
// what both NAME: a finding's entity (or an entity in its evidence) that
// the card names (`entities`, derived on the server from the card's live
// list and its words), or a finding the card itself filed (its source is
// the card's id). One line each way, never the story a third time.
function caseEntities(row) {
  const out = new Set();
  if (row.entity_id) out.add(row.entity_id);
  (row.evidence || []).forEach((e) => { if (e && e.entity) out.add(e.entity); });
  return out;
}

function casesForInsight(insight) {
  if (!insight || !insight.id) return [];
  const named = new Set(Array.isArray(insight.entities) ? insight.entities : []);
  return (state.cases || []).filter((row) => {
    if (row.kind === "chore" || (row.origin || {}).store !== "findings") return false;
    if (row.source && row.source === insight.id) return true;
    return [...caseEntities(row)].some((e) => named.has(e));
  });
}

function insightForCase(row) {
  return (state.insights || []).find((ins) => casesForInsight(ins).includes(row)) || null;
}

function crossLink(lead, text, go) {
  const line = el("p", "xlink");
  line.appendChild(document.createTextNode(lead));
  const a = el("a", null, text);
  a.href = "#";
  a.addEventListener("click", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    go();
  });
  line.appendChild(a);
  return line;
}

// Land on a node and say which: the panes draw lists, so the one you
// followed a link to is scrolled to and marked for a moment.
function flashNode(node) {
  if (!node) return;
  node.scrollIntoView({ block: "center" });
  node.classList.add("xflash");
  setTimeout(() => node.classList.remove("xflash"), 1600);
}

function openCase(caseId) {
  switchView("findings");
  let node = document.querySelector(`[data-case-id="${CSS.escape(caseId)}"]`);
  if (!node || !node.offsetParent) {
    const entry = todayCards().find((c) => c.id === caseId);
    if (entry) todayState.groupOpen[entry.group] = true;
    renderFindings();
    node = document.querySelector(`[data-case-id="${CSS.escape(caseId)}"]`);
  }
  flashNode(node);
}

function openInsightCard(id) {
  switchView("insights");
  const node = document.querySelector(`#grid .card[data-id="${CSS.escape(id)}"]`);
  // A card folded into its finding (`told_in`) has no node: it opens whole.
  const folded = !node && (state.insights || []).find((i) => i && i.id === id);
  if (folded) { openModal(folded, true); return; }
  flashNode(node);
}

function makeCard(catInfo, insight, fallbackId) {
  const id = (insight && insight.id) || (catInfo && catInfo.id) || fallbackId;
  const job = jobFor(id);
  const view = insight ? state.viewing[id] : null;
  const shown = view && view.data ? view.data : insight;
  const active = !view && ACTIVE_STATES.includes(job.state);
  const disabled = !!(catInfo && catInfo.enabled === false);
  const card = el("article", "card" + (active ? " pending" : "") + (disabled ? " off" : ""));
  card.dataset.id = id;

  // head — name and icon come from the live definition (or, for an ad-hoc
  // Ask card, the live insight), never from the run being viewed: a rename
  // has to show up immediately, including on past runs
  const head = el("div", "card-head");
  head.appendChild(el("span", "cicon",
    (catInfo && catInfo.icon) || (insight && insight.icon) || (shown && shown.icon) || "✨"));
  const titles = el("div", "ctitles");
  // The line over the title says what the card is ABOUT. An asked card
  // used to say CUSTOM there — where it came from, which nobody needs
  // telling — so it is headed by its topics now (`eyebrow`, derived once
  // on the server), and the question it was asked as lives in Refine.
  const catName = catInfo ? catInfo.title
    : ((insight && insight.eyebrow) || "Your question");
  const catRow = el("div", "cat", catName);
  const asked = (shown && shown.question) || (insight && insight.question);
  if (!catInfo && asked) tip(catRow, `You asked: “${asked}”`);
  if (catInfo && catInfo.focus_overridden) {
    catRow.appendChild(el("span", "badge", "custom prompt"));
  }
  if (disabled) catRow.appendChild(el("span", "badge off", "disabled"));
  const headline = shown ? shown.title : (catInfo ? catInfo.title
    : job.clarify ? "One question first" : job.unanswered ? "Not answered yet"
      : "Custom insight");
  // The line over the title says what the card is ABOUT; when that is the
  // title itself (a card with no headline of its own yet) it is said once
  // (1596), not cut in the eyebrow and again in bold under it.
  const sameWords = (a, b) => String(a || "").trim().toLowerCase()
    === String(b || "").trim().toLowerCase();
  if (!sameWords(catName, headline) || catRow.children.length) titles.appendChild(catRow);
  titles.appendChild(el("h3", null, headline));
  head.appendChild(titles);
  const actions = el("div", "actions");
  if (disabled) {
    const enable = el("button", "btn small", "Enable");
    enable.addEventListener("click", async () => {
      const path = catInfo.user ? `api/user_category/${id}` : `api/prompt/${id}`;
      try {
        await api(path, { method: "PUT", body: JSON.stringify({ enabled: true }) });
        await refreshStatus();
        render();
      } catch (e) { toast(e.message); }
    });
    actions.appendChild(enable);
  }
  // Two controls on a report: Ask, and ⋯ for the rest. Ask is a
  // conversation with brAIn about this report, with the report as its first
  // message ("ask should become chat — talk about it with brAIn", the
  // owner): a form asking what should change was a second, narrower way of
  // talking to brAIn. What a card's definition can change (say what should
  // be different next run, its schedule and prompt, making an asked one
  // recurring, turning it into an automation) is ⋯ › Edit.
  // Expanding is the card itself: pressing it opens it full size.
  if ((catInfo || insight) && !view) {
    const ask = el("button", "btn small cardask", "Ask");
    ask.type = "button";
    tip(ask, "Talk about this report with brAIn");
    ask.disabled = active;
    ask.addEventListener("click", (ev) => {
      ev.stopPropagation();
      askAboutReport(id, catInfo, shown || insight, ask);
    });
    actions.appendChild(ask);
  }

  const menu = [];
  if ((catInfo || insight) && !view && !active) {
    menu.push(["", "Edit", "Say what should change next time, or change its schedule and prompt",
      () => openRefine(id, catInfo, insight)]);
  }
  if (shown) {
    menu.push(["", "Share", "Copy it as a picture, or put it on a dashboard",
      () => openShare(shown)]);
  }
  if (insight && (catInfo || String(id).startsWith("custom-"))) {
    menu.push(["", "Past versions", "Read what this report said before",
      () => openPastVersions(id, insight, card)]);
  }
  if (!active && !view && (catInfo || insight)) {
    menu.push(["", "Run", "Make this report again now",
      () => generate(id, (insight && insight.question) || job.question, true)]);
  }
  // Delete is every card's — including one whose only trace is a job, so a
  // failed question can be cleared away instead of sitting there forever.
  // The first run of a question is left alone: its answer is on the way.
  if (catInfo || insight || (fallbackId && !active)) {
    menu.push(["", "Delete", "Delete this report and its history",
      () => deleteCard(id, catInfo, catName)]);
  }
  if (menu.length) actions.appendChild(cardMenuButton(menu));
  head.appendChild(actions);
  card.appendChild(head);
  if (shown) {
    card.classList.add("opens");
    card.addEventListener("click", (ev) => {
      if (ev.target.closest("button, a, input, select, textarea, summary, .histpill")) return;
      openModal(shown, !view);
    });
  }

  if (view) {
    const pill = el("div", "histpill");
    pill.appendChild(el("span", null, `Viewing ${fmtRun(view.ts)}`));
    const back = el("button", "btn small", "Latest");
    back.addEventListener("click", () => viewRun(id, null));
    pill.appendChild(back);
    card.appendChild(pill);
  }

  // the question shows while the answer is still generating too, so an
  // in-flight "Ask" card says what it's working on
  // An answered card does not repeat its question: the title and the
  // answer are what it is for, and the question is one press away in
  // Refine. A card still working, or one that failed, has nothing else to
  // say what it is about, so it shows the question until it does.
  const question = (shown && shown.question) || job.question;
  if (question && (active || !shown)) {
    card.appendChild(el("div", "summary asking", `“${question}”`));
  }
  // brAIn's question back (`clarify` on the card's definition): the run
  // could not answer this focus from the house, so the card says what it
  // needs, in place, on every page, until the focus is edited.
  // And an asked question brAIn could not answer as asked (#2409): no
  // card was made, so its place carries brAIn's question under the one
  // that was asked, and Answer opens New insight with both.
  if (!insight && !catInfo && job.clarify && !active && !view) {
    card.appendChild(el("p", "nextstep clarify", job.clarify));
    const answer = el("button", "btn small clarifyanswer", "Answer");
    answer.type = "button";
    tip(answer, "Ask again with what brAIn needs");
    answer.addEventListener("click", (ev) => {
      ev.stopPropagation();
      // The New insight box, with what was asked and brAIn's question
      // above it: the same box a written card's Answer opens.
      openNewInsight();
      $("#newFocus").value = job.question || "";
      $("#newAsk").textContent = job.clarify;
      $("#newAsk").hidden = false;
    });
    const row = el("div", "clarifyrow");
    row.appendChild(answer);
    card.appendChild(row);
  }
  // An asked question whose run read nothing of the house, and Ask did not
  // open to answer it: no card was made of it, so its place says so
  // and asks it in Ask again.
  if (!insight && !catInfo && job.unanswered && !active && !view) {
    card.appendChild(el("p", "nextstep clarify", job.unanswered));
    const again = el("button", "btn", "Ask it in Ask");
    again.type = "button";
    again.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      // Asked there now, so its place here is done with.
      if (!await askAbout(job.question, again, job.question)) return;
      await api(`api/card/${id}`, { method: "DELETE" }).catch(() => {});
      await refreshStatus();
    });
    const row = el("div", "clarifyrow");
    row.appendChild(again);
    card.appendChild(row);
  }
  if (catInfo && catInfo.user && catInfo.clarify && !active && !view) {
    card.appendChild(el("p", "nextstep clarify", catInfo.clarify));
    const answer = el("button", "btn small clarifyanswer", "Answer");
    answer.type = "button";
    tip(answer, "Change what this card should follow");
    answer.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openUserEdit(catInfo);
    });
    const row = el("div", "clarifyrow");
    row.appendChild(answer);
    card.appendChild(row);
  }

  // body
  if (active) {
    const phase = el("div", "phase");
    phase.appendChild(el("span", "orbit"));
    phase.appendChild(el("span", null, phaseLabel(job.state)));
    const sent = jobSentNote(job);
    if (sent) phase.appendChild(el("span", "phasecost", sent));
    card.appendChild(phase);
    card.appendChild(el("div", "viz-skel"));
  } else if (shown) {
    // The card's one judgement, as one chip. The prose no longer says it
    // (a past run read from history is shown with its verdict sentence
    // taken off the same way the server does for a stored card).
    const chip = verdictChip(shown);
    if (chip) card.appendChild(chip);
    // Why, in brAIn's one sentence (the feed it could not read and since
    // when, or that its last run did not finish).
    if (shown.unchecked) card.appendChild(el("p", "nextstep unchecked", shown.unchecked));
    // The first sentence is what the card means for the household; the
    // figures behind it are one press away under Details (#1298).
    const [lead, rest] = shown.summary
      ? splitLead(view ? withoutVerdictLead(shown.summary) : shown.summary) : ["", ""];
    if (shown.summary) card.appendChild(summaryNode(lead || rest, !!lead));
    // A card that is not all fine says the one thing to do (#793).
    if (shown.next && shown.verdict && shown.verdict !== "all fine") {
      const step = el("p", "nextstep");
      step.appendChild(el("strong", null, "Next: "));
      step.appendChild(document.createTextNode(shown.next));
      card.appendChild(step);
    }
    // An all-fine card is its headline and one sentence: everything else
    // it carries (the rest of the summary, the tiles, the chart) is behind
    // the one Details fold, so the first full card on the page is never a
    // wall of figures about something that needs nobody.
    const allFine = shown.verdict === "all fine";
    let more = null;
    if ((lead && rest) || (allFine && ((shown.highlights || []).length
        || String(shown.html || "").trim()))) {
      more = el("details", "carddetails");
      more.appendChild(el("summary", null, "Details"));
      if (lead && rest) more.appendChild(el("p", null, rest));
      card.appendChild(more);
    }
    const tilesHost = allFine && more ? more : card;
    if (shown.highlights && shown.highlights.length) {
      const prevData = view ? view.prev : state.prevLatest[id];
      const prevHls = (prevData && prevData.highlights) || [];
      tilesHost.appendChild(highlightTiles(shown, prevHls));
    }
    // A card used to end in a yes/no row for every guess the run raised.
    // Those are decisions, and decisions live on the Findings tab — the
    // same three claims were on the card, in the Memory tab, and counted
    // by neither, so answering one left the other two on screen looking
    // unanswered. The card reports; it no longer asks.
    // The finding on Needs you about the same thing, if there is one.
    const twins = view ? [] : casesForInsight(insight);
    if (twins.length) {
      card.appendChild(crossLink("Also on Needs you: ", prettyText(twins[0].claim)
        + (twins.length > 1 ? ` (and ${twins.length - 1} more)` : ""),
        () => openCase(twins[0].id)));
    }
    // An older card about the same device or system, folded under this one
    // rather than read beside it as if it were current.
    (view ? [] : foldedUnder(insight)).forEach((older) => {
      card.appendChild(crossLink(`Earlier report on this (${timeAgo(madeAt(older))}): `,
        older.title || "Report", () => openModal(older, false)));
    });
    // Behind Details on an all-fine card, and only one with a chart.
    if (!allFine) card.appendChild(makeFrame(shown, !view));
    else if (more && String(shown.html || "").trim()) more.appendChild(makeFrame(shown, !view));
    // Tags belong to the card, not to the run being viewed — editing them
    // while pinned to March's run must still change the card's tags.
    // Tags head the card (an asked card's eyebrow IS its topic tags) and
    // filter from the bar above the grid, so the chip row under every card
    // said them a second time. It is back while you edit them.
    if (insight && state.editingTags === id) {
      const tagRow = makeTagRow(insight);
      if (tagRow) card.appendChild(tagRow);
    }
    const foot = el("div", "foot");
    // One age, the one a reader asks about: when brAIn last wrote this.
    // Tokens, the reason it ran and when it runs next are Diagnostics'
    // business, not the report's. A live card still says so when its
    // readings stop arriving — a frozen number under a live chart is the
    // one thing on a report that must not pass in silence.
    const liveEnts = (!view && Array.isArray(shown.live)) ? shown.live : [];
    foot.appendChild(el("span", "cardage",
      view ? `From ${fmtRun(view.ts)}` : `Updated ${timeAgo(madeAt(shown))}`));
    if (liveEnts.length) {
      const live = el("span", "livemark", "");
      live.dataset.liveAge = id;
      live.dataset.liveN = String(liveEnts.length);
      paintLive(live);
      foot.appendChild(live);
    }
    card.appendChild(foot);
  } else if (job.state === "error") {
    const box = el("div", "errbox");
    box.appendChild(el("div", null, "Generation failed"));
    const code = el("code", null, job.error || "unknown error");
    box.appendChild(code);
    const retry = el("button", "btn small", "Try again");
    retry.style.marginTop = "10px";
    retry.addEventListener("click", () => generate(id, question, true));
    box.appendChild(retry);
    card.appendChild(box);
  } else if (!((job.clarify || job.unanswered) && !catInfo && !insight)) {
    const box = el("div", "empty");
    box.appendChild(el("div", "big", catInfo ? catInfo.icon : "✨"));
    box.appendChild(el("div", null, catInfo ? catInfo.description : ""));
    const go = el("button", "btn primary small", "Generate insight");
    go.style.marginTop = "12px";
    go.addEventListener("click", () => generate(id));
    box.appendChild(go);
    card.appendChild(box);
  }
  return card;
}

// A card's tiles, on the card and in the report opened whole.
function highlightTiles(shown, prevHls = []) {
  const hls = el("div", "highlights");
  // Tiles in even rows: four across, three for five or six (a row of
  // four over a lone fifth is the ragged shape this replaced), and two
  // on a narrow card. The count is the markup's; the widths are CSS's.
  const n = shown.highlights.filter((h) => h && h.label).length;
  hls.dataset.n = String(Math.min(n, 6));
  shown.highlights.forEach((h) => {
    if (!h || !h.label) return;
    const box = el("div", "hl" + (h.status ? ` status-${h.status}` : ""));
    const made = madeAt(shown);
    box.appendChild(el("div", "l", tileNow(h.label, made)));
    box.appendChild(el("div", "v", tileNow(h.value != null ? h.value : "—", made)));
    if (h.delta) box.appendChild(el("div", "d", tileNow(h.delta, made)));
    const prev = prevHls.find((p) => p && p.label === h.label);
    if (prev && prev.value != null) {
      box.appendChild(el("div", "prev", `prev: ${prev.value}`));
    }
    hls.appendChild(box);
  });
  return hls;
}

// A named button on a card's head: an icon and a word, and on a narrow
// card the icon alone (the word is hidden by a container query, and the
// tooltip and aria-label still carry it).
function cardActionButton(icon, label, hint, run) {
  const btn = el("button", "btn cardact");
  btn.type = "button";
  const glyph = el("span", "caicon", icon);
  glyph.setAttribute("aria-hidden", "true");
  btn.appendChild(glyph);
  btn.appendChild(el("span", "calabel", label));
  tip(btn, hint);
  btn.addEventListener("click", run);
  return btn;
}

// The card's one judgement (`verdict`, one of three words the server
// keeps) drawn as one chip, in words and colour both.
const VERDICT_CHIPS = {
  "all fine": ["fine", "All fine"],
  "worth a look": ["look", "Worth a look"],
  "needs action": ["act", "Needs action"],
};
function verdictChip(insight) {
  const v = VERDICT_CHIPS[String((insight && insight.verdict) || "")];
  if (v) return el("span", `vchip vchip-${v[0]}`, v[1]);
  // A check brAIn could not make — its run failed, or lacked what the
  // comparison needed — is its own state, never "All quiet" (#1578).
  return insight && insight.unchecked ? el("span", "vchip vchip-unchecked", "Couldn’t check") : null;
}
// A past run's summary as the stored card is shown: a first sentence that
// is only a verdict ("Needs action.", "Verdict: normal.") is the chip's.
const VERDICT_LEAD = /^(?:verdict:\s*[^.!?]{1,30}|needs action|all (?:fine|good|clear|normal)|normal|fine|nothing to (?:fix|do|report)|no action needed|worth a look|this needs (?:one|a) (?:change|fix))[.!]\s+(?=\S)/i;
function withoutVerdictLead(text) {
  return String(text || "").replace(VERDICT_LEAD, "");
}
// Cards the server says a newer card covers (`superseded_by`).
function foldedUnder(insight) {
  if (!insight || !insight.id) return [];
  return (state.insights || []).filter((i) => i && i.superseded_by === insight.id);
}

// The summary opens with the answer ("Yes — dehumidify first.") and the
// contract asks for exactly that, so the first sentence is set in the
// card's ink and the measurements after it go under the card's Details
// fold (#1298). A summary that is one sentence is left as it is: bolding
// the whole of it says nothing. The server splits it the same way for the
// dashboard page.
function splitLead(text) {
  const m = String(text || "").match(/^(.{3,160}?[.!?])\s+(\S[\s\S]*)$/);
  return m ? [m[1], m[2]] : ["", String(text || "")];
}

function summaryNode(text, lead) {
  const node = el("div", "summary");
  if (lead) node.appendChild(el("strong", "lead", String(text || "")));
  else node.textContent = String(text || "");
  return node;
}

// Tags a card can be found under: the model's content tags, the card's own
// category, and any hand edits — all resolved server-side (card_tags.py), so
// there is one answer to "what tags does this card have". One chip can match
// many cards: #batteries surfaces every card that found a battery problem,
// whatever category it belongs to.
function effectiveTags(i) {
  return Array.isArray(i.tags) ? i.tags : [];
}

// The tag row on a card. Read-only chips until you press ✎ — then each grows
// an ✕ and an input appears, because a tag you can delete by mis-tapping is
// worse than one you have to press twice to lose.
function makeTagRow(insight) {
  const id = insight.id;
  const editing = state.editingTags === id;
  const tags = effectiveTags(insight);
  if (!tags.length && !editing) return null;

  const row = el("div", "tagrow" + (editing ? " editing" : ""));

  const save = async (next) => {
    try {
      const res = await api(`api/card/${id}/tags`, {
        method: "PUT", body: JSON.stringify({ tags: next }) });
      insight.tags = res.tags;
      render();
    } catch (e) { toast(e.message); }
  };

  tags.forEach((t) => {
    const chip = el("span", "tagchip", `#${t}`);
    if (editing) {
      const x = el("button", "tagx", "✕");
      x.type = "button";
      tip(x, `Remove #${t} from this card`);
      x.addEventListener("click", () => save(tags.filter((o) => o !== t)));
      chip.appendChild(x);
    } else {
      chip.classList.add("clickable");
      chip.addEventListener("click", () => { state.filter = t; render(); });
    }
    row.appendChild(chip);
  });

  if (editing) {
    const form = el("form", "tagadd");
    const input = el("input", "taginput");
    input.type = "text";
    input.maxLength = 24;
    input.placeholder = "add a tag…";
    input.autocomplete = "off";
    form.appendChild(input);
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const tag = input.value.trim().replace(/^#/, "").toLowerCase();
      if (!tag || tags.includes(tag)) { input.value = ""; return; }
      save(tags.concat(tag));
    });
    row.appendChild(form);
    const done = el("button", "btn small", "Done");
    done.addEventListener("click", () => { state.editingTags = null; render(); });
    row.appendChild(done);
  } else {
    const edit = el("button", "btn icon tagedit", "✎");
    tip(edit, "Edit this card's tags");
    edit.addEventListener("click", () => { state.editingTags = id; render(); });
    row.appendChild(edit);
  }
  return row;
}

// One wrapping line above the cards: what brAIn has done for itself since
// you last looked. Every number is read off the /api/status poll that is
// already running, so it costs no request of its own — and a segment whose
// data is absent is OMITTED rather than rendered as a zero, because "no
// checks pass has finished" and "the pass found nothing" are different
// reports of the same quiet house and only one of them is news.
//
// A pass that is running says so, and says how long it has been going WHEN
// the server has done that subtraction — `elapsedLabel` answers an unknown
// elapsed with silence rather than a confident "(0s)", and the subtraction
// stays the server's so a phone with a wrong clock still reads right.
function renderToday(today) {
  const strip = $("#todayStrip");
  if (!strip) return;
  strip.textContent = "";
  const t = today || {};
  const segs = [];

  const checks = t.checks || {};
  if (checks.running) {
    segs.push(["checks", `Checks running${elapsedLabel(checks.running_for)}`, null]);
  } else if (checks.last_at) {
    const bits = [`Checks ran ${whenAt(checks.last_at)}`];
    const ran = Number(checks.ran) || 0;
    const skipped = Number(checks.skipped) || 0;
    const errored = Number(checks.errored) || 0;
    // "12 ran, 1 could not look" — a skipped check did not find nothing, and
    // it is the same check `clear_resolved` may not clear a row for.
    let part = `${ran} ran`;
    if (skipped) part += `, ${skipped} could not look`;
    if (errored) part += `, ${errored} errored`;
    bits.push(part);
    const created = Number(checks.created) || 0;
    const cleared = Number(checks.cleared) || 0;
    if (created) bits.push(`${created} new finding${created === 1 ? "" : "s"}`);
    if (cleared) bits.push(`${cleared} cleared`);
    if (checks.next_at) bits.push(`next ${whenAt(checks.next_at)}`);
    segs.push(["checks", bits.join(" · "), null]);
  }

  const base = t.baselines || {};
  if (base.running) {
    segs.push(["baselines", `Baselines rebuilding${elapsedLabel(base.running_for)}`, null]);
  } else if (base.error) {
    segs.push(["baselines", `Baselines: ${base.error}`, null]);
  } else if (base.built_at) {
    segs.push(["baselines", `Baselines rebuilt ${whenAt(base.built_at)}`, null]);
  }

  const mem = t.memory || {};
  if (mem.running) {
    segs.push(["memory", `Memory filing now${elapsedLabel(mem.running_for)}`, null]);
  } else if (mem.last_filed_at) {
    const waiting = Number(mem.waiting) || 0;
    segs.push(["memory", `Memory filed ${agoAt(mem.last_filed_at)}`
      + (waiting ? `, ${waiting} waiting` : ""), null]);
  }

  // The one segment that is a press: a problem report is a file somebody has
  // to read, and the place to read it is behind ⚙ — so say where rather than
  // making them go and find it.
  const problems = Number((t.reports || {}).since_yesterday) || 0;
  if (problems) {
    segs.push(["reports",
      `${problems} problem${problems === 1 ? "" : "s"} since yesterday`,
      openProblems]);
  }

  // Claude runs — rows a model ran for, not the checks passes beside them
  // (the checks have their own segment). It is what tells a quiet add-on
  // from a stopped one, which is why the window is said out loud rather
  // than left as "today", and why it says WHAT it counts.
  const runs = Number(t.claude_runs_24h) || 0;
  if (runs) {
    segs.push(["runs",
      `${runs} Claude run${runs === 1 ? "" : "s"} in the last day`, null]);
  }

  strip.classList.toggle("hidden", !segs.length);
  segs.forEach(([id, text, press]) => {
    const node = press ? el("button", "tseg press", text) : el("span", "tseg", text);
    node.dataset.seg = id;
    if (press) {
      node.type = "button";
      node.appendChild(el("span", "tsegwhere", "⚙ › Diagnostics"));
      node.addEventListener("click", press);
    }
    strip.appendChild(node);
  });
  // On a phone the strip is one line until asked: five segments wrapped to
  // five lines above the first card, which is a record of what brAIn did for
  // itself pushing what is waiting on you below the fold. The first segment
  // and any press stay; the rest are behind "+N more" (CSS hides it, and
  // the segments, only under the phone breakpoint — a wide screen has the
  // room for all of them on one line).
  const folded = segs.filter(([, , press], i) => i > 0 && !press).length;
  if (folded) {
    const more = el("button", "tsegmore", `+${folded} more`);
    more.type = "button";
    more.setAttribute("aria-expanded", String(strip.classList.contains("open")));
    more.addEventListener("click", () => {
      const open = strip.classList.toggle("open");
      more.setAttribute("aria-expanded", String(open));
      more.textContent = open ? "Less" : `+${folded} more`;
    });
    if (strip.classList.contains("open")) more.textContent = "Less";
    strip.appendChild(more);
  }
}

// ⚙ opens on the Diagnostics/Problems half; the section is already loaded by
// openSettings, so all this owes is putting it in front of somebody.
function openProblems() {
  openSettings();
  setTimeout(() => {
    const box = $("#probBody");
    if (box) box.scrollIntoView({ block: "center" });
  }, 60);
}

// A tile's status is the card's own claim that something deserves
// attention (the contract allows one only then), so a card with none and
// nothing on Needs you beside it is an all-clear. A card not written yet
// keeps its place: it is not a claim about anything.
const ATTENTION_STATUSES = new Set(["warning", "serious", "critical"]);
function cardNeedsSomething(ins, linkedCases) {
  if (!ins) return true;
  if (linkedCases > 0) return true;
  return (Array.isArray(ins.highlights) ? ins.highlights : [])
    .some((h) => h && ATTENTION_STATUSES.has(h.status));
}
// Stable: the cards that need something first, each half in the order it
// came in.
function attentionFirst(items, needs) {
  const loud = [];
  const quiet = [];
  items.forEach((it) => (needs(it) ? loud : quiet).push(it));
  return loud.concat(quiet);
}

// Past this many reports a search field appears above them.
const REPORT_SEARCH_AFTER = 8;

function render() {
  const s = state.status;
  if (!s) return;
  renderAuth();
  renderToday(s.today);
  // Today's status line, banner and setup card follow the poll; the queue
  // under them is repainted by the presses and fetches that move it.
  renderTodayChrome();
  if (currentView === "findings") {
    // The setup card going away is the queue's cue to appear.
    const list = $("#findList");
    if (list && list.hidden !== !$("#todaySetup").hidden) renderFindings();
  }
  syncSegNav();
  if (!s.authenticated) {
    paintCardsEmpty($("#grid"), "", "Insight cards appear here once brAIn is "
      + "signed in to Claude.");
    return;
  }

  // A search field once there are more reports than a screen or two holds.
  // It matches the headline, the summary, the eyebrow and the tags, so the
  // one-tap tag filter it replaced is a word typed instead.
  const search = $("#reportSearch");
  const many = state.insights.length > REPORT_SEARCH_AFTER;
  if (search) {
    search.hidden = !many;
    if (!many && state.query) { state.query = ""; search.value = ""; }
  }
  syncSearchBtn();
  const q = many ? String(state.query || "").trim().toLowerCase() : "";

  // cards
  const grid = $("#grid");
  grid.textContent = "";
  const matches = (i) => !q || [i.title, i.summary, i.eyebrow, i.category_title,
    ...effectiveTags(i)].some((t) => String(t || "").toLowerCase().includes(q));
  const customs = state.insights.filter((i) => i.category === "custom");
  // custom in-flight jobs that have no stored insight yet
  Object.keys(s.jobs || {}).forEach((jid) => {
    if (jid.startsWith("custom-") && !insightFor(jid) &&
        (ACTIVE_STATES.concat("error").includes(s.jobs[jid].state) ||
         s.jobs[jid].clarify || s.jobs[jid].unanswered)) {
      customs.unshift({ id: jid, category: "custom", category_title: "Custom", icon: "✨", virtual: true });
    }
  });
  const shown = [];
  // Folded rather than drawn: an older card a newer one covers (it rides
  // under the newer as a line), and a card that is all fine about nothing
  // changing (one "All quiet" line names them all). Never a card a search
  // found, one still running, one pinned to a past run, or one a finding on
  // Needs you is about.
  const byId = new Set(state.insights.map((i) => i.id));
  const quiet = [];
  const twinned = [];
  const folds = (i) => {
    if (!i || q || state.viewing[i.id] || ACTIVE_STATES.includes(jobFor(i.id).state)) return false;
    if (i.superseded_by && byId.has(i.superseded_by)) return true;
    // A card wholly about one open finding's device is that finding
    // (`told_in`): one item, on Needs you, with this card one press away.
    if (i.told_in && (state.cases || []).some((c) => c.id === i.told_in)) {
      twinned.push(i);
      return true;
    }
    if (i.quiet && !casesForInsight(i).length) { quiet.push(i); return true; }
    return false;
  };
  customs.forEach((i) => {
    if (i.virtual ? !!q : !matches(i)) return;
    if (!i.virtual && folds(i)) return;
    // a virtual card has no insight yet — makeCard works off the job id
    shown.push({ ins: i.virtual ? null : i, virtual: !!i.virtual, make: () => makeCard(null, i.virtual ? null : i, i.id) });
  });
  s.categories.forEach((c) => {
    const ins = insightFor(c.id);
    // not-yet-generated placeholders only clutter a search
    if (q && !(ins && matches(ins)) && !c.title.toLowerCase().includes(q)) return;
    if (ins && c.enabled !== false && folds(ins)) return;
    shown.push({ ins, make: () => makeCard(c, ins) });
  });
  // A card whose answer is "all normal" sorts below the ones that need
  // something, so the slot at the top goes to a card worth reading.
  const needs = (e) => cardNeedsSomething(e.ins, casesForInsight(e.ins).length);
  attentionFirst(shown, needs).forEach((e) => grid.appendChild(e.make()));
  // Open: a card on screen that is not all fine, a finding a card is about,
  // or anything counted on Needs you.
  const cardsOpen = twinned.length > 0
    || shown.some((e) => e.ins && (needs(e)
      || ["worth a look", "needs action"].includes(String(e.ins.verdict || ""))));
  if (quiet.length) grid.appendChild(quietLine(quiet, cardsOpen));
  if (twinned.length) grid.appendChild(twinLine(twinned));
  if (!grid.children.length) paintCardsEmpty(grid, q);
  // A card to land on (`settleLanding`): one being written, or one written
  // since yesterday that is not all quiet.
  state.cardsNews = shown.some(({ ins, virtual }) => (ins
    ? ACTIVE_STATES.includes(jobFor(ins.id).state)
      || (!ins.quiet && Date.now() - new Date(madeAt(ins)).getTime() < CARD_NEWS_MS)
    : virtual));
  renderSchedule();
  settleLanding();
}

// The Cards tab never opens on nothing (#1641): with no card to draw, one
// sentence says what will appear here and when, and points at Needs you
// when something is waiting there. Also what shows before the first poll
// and while signed out, so the line about how cards differ from the
// dashboard is never the whole page.
function paintCardsEmpty(grid, query, why) {
  if (!grid) return;
  grid.textContent = "";
  const box = el("div", "cardsempty");
  // The plain "no cards yet" note follows the Needs you count, which can
  // arrive after it is drawn (`syncNeedsCount` repaints it).
  if (!why && !query) box.dataset.plain = "1";
  // While the usage budget holds automatic work, that is why there are no
  // cards, and saying "brAIn writes one when something is worth a look"
  // instead hid the reason (#1820).
  const paused = !why && !query ? cardsPausedWords() : "";
  box.dataset.paused = paused;
  box.appendChild(el("p", null, why || (query
    ? "No insight card matches that search."
    : paused || "No insight cards yet. brAIn writes one when something in the house is "
      + "worth a closer look, and each card refreshes on its own schedule.")));
  if (paused) {
    const go = el("button", "btn small", "Open Model & usage");
    go.type = "button";
    go.addEventListener("click", async () => {
      await openSettings();
      showSettingsSection("usage");
    });
    box.appendChild(go);
  }
  const n = houseOpenCount(false);
  if (!why && !query && n > 0) {
    // The one open thing by its own words, where the lists have it.
    const claim = n === 1 ? openClaim() : "";
    if (claim) box.appendChild(el("p", "cardsopen", `Open on Needs you: ${prettyText(claim)}`));
    const go = el("button", "btn small",
      claim ? "See it on Needs you"
        : n === 1 ? "See the one thing on Needs you" : `See the ${n} things on Needs you`);
    go.type = "button";
    go.addEventListener("click", () => switchView("findings"));
    box.appendChild(go);
  }
  grid.appendChild(box);
}

// The words of the one counted thing on Needs you, when it is a case or a
// finding with a claim of its own; "" otherwise.
function openClaim() {
  if (!todayListsLoaded()) return "";
  const counted = todayCards().filter((c) => c.counted !== false && c.group !== "waiting");
  if (counted.length !== 1) return "";
  const id = counted[0].id;
  const kase = (state.cases || []).find((c) => c.id === id);
  if (kase && kase.claim) return String(kase.claim).replace(/\.$/, "") + ".";
  const f = (state.findings || []).find((x) => `f:${x.ts}` === id);
  return f && f.text ? String(f.text).replace(/\.$/, "") + "." : "";
}

// The Cards empty state's sentence while automatic insights are paused for
// usage — the budget the owner set, or Claude's own limit in "No limit" mode
// — with when they start again; "" when nothing holds them.
function cardsPausedWords() {
  const u = (state.status && state.status.usage) || {};
  const limited = usageRateLimited(u);
  if (!u.blocked && !limited) return "";
  const until = limited ? u.rate_limited_until : u.resets_at;
  const at = until && until * 1000 > Date.now() ? ` until ${fmtClock(until)}` : "";
  return (u.no_limit
    ? `No insight cards yet: automatic insights are paused${at} because Claude's usage limit is reached.`
    : `No insight cards yet: automatic insights are paused${at} because they have used `
      + "the share of your Claude usage you gave them.");
}

// The panel lands on the insight cards when one of them is news, and
// otherwise on Needs you while something waits there: with no card, or only
// quiet and older ones, the first thing on screen is what needs the person.
// Decided once, when both answers are in (the cards and the Needs you
// lists), and only while nobody has pressed anything: a person who opens
// Cards themselves stays there.
const CARD_NEWS_MS = 24 * 3600 * 1000;
function settleLanding() {
  if (!landingOpen || currentView !== "insights") return;
  const s = state.status;
  if (!s || !s.authenticated || !$("#grid") || !state.insightsLoaded) return;
  if (state.cardsNews) { landingOpen = false; return; }
  const n = state.needsCount || 0;
  if (!n && !todayListsLoaded()) return;
  landingOpen = false;
  if (n) switchView("findings");
}
["pointerdown", "keydown"].forEach((ev) =>
  document.addEventListener(ev, () => { landingOpen = false; }, { once: true, capture: true }));

// Every card that is all fine about nothing changing, as one short list:
// each name opens that card. A card about nothing is still the house's
// answer, but four of them took the screen from the one that needed action.
// "All quiet" is said only when nothing is open — no card here that is
// worth a look and nothing on Needs you — or the line under a "Worth a look"
// card and a "2 things need you" banner contradicts both (#1189). Each card
// is named by what it is about (its label, the question asked, the report's
// name), never by its headline: a headline here is "Nothing unusual",
// which as a link says nothing about what it opens.
//
// A row is named by where its name came from, never by what somebody typed:
// a recurring card by its label (a person named it), an asked card by the
// title its own run wrote. An asked card's `question` is the words that
// asked it — from Ask's "Save as report" that is one turn of a chat ("ok
// and the plug", half a sentence about an earlier one), which as a name
// says nothing. Under the name, one line saying why it is quiet: the
// card's own first sentence, its answer.
function quietName(c) {
  const label = String(c.category_title || "").trim();
  if (label && label !== "Custom" && c.category !== "custom") return label;
  return String(c.title || "").trim() || String(c.eyebrow || "").trim() || "Report";
}

function insightLinkList(head, cards, name, open) {
  const box = el("div", "quietline");
  box.appendChild(el("strong", null, head));
  const list = el("ul", "quietlist");
  cards.forEach((c) => {
    const li = el("li");
    const a = el("button", "quietname", prettyText(name(c)));
    a.type = "button";
    a.dataset.id = c.id;
    a.addEventListener("click", () => open(c));
    li.appendChild(a);
    list.appendChild(li);
  });
  box.appendChild(list);
  return box;
}

// The head is the fold's whole summary, and it is made of the house's own
// state and nothing a run wrote: how many reports it folds, when brAIn
// last looked, and how many things are open on Needs you. A card's summary
// sentence once stood under each name, and a card saved from a chat could
// carry a note about how the reply was put together there, under "All
// quiet" while a fault was open; the names alone open the cards.
// "All quiet" only while nothing is open by any count: the lists' own
// (`needsCount`), the server's (`serverNeeds`), so the line drawn before
// the lists land never says it over an open finding, and the problems the
// health verdict found with brAIn itself (`faults_open`, #2238).
function houseOpenCount(cardsOpen) {
  return Math.max(state.needsCount || 0, state.serverNeeds || 0, cardsOpen ? 1 : 0);
}

// null until the first health verdict exists: nothing is known about
// brAIn itself yet, so the line does not say "All quiet" over it.
function faultsOpen() {
  const n = (state.status || {}).faults_open;
  return n == null ? null : Number(n) || 0;
}

function quietHead(n, cardsOpen) {
  const count = `${n} report${n === 1 ? "" : "s"}`;
  const open = houseOpenCount(cardsOpen);
  const faults = faultsOpen();
  const look = ((state.status || {}).status || {}).last_look_at;
  if (!open && faults === 0) {
    return "All quiet: nothing open" + (look ? `, last checked ${agoWords(look)}` : "") + ` (${count})`;
  }
  const counted = [];
  if (state.needsCount || state.serverNeeds) {
    counted.push(`${open === 1 ? "1 thing is" : `${open} things are`} open on Needs you`);
  }
  if (faults) {
    counted.push(`${faults === 1 ? "1 problem" : `${faults} problems`} with brAIn itself`);
  }
  return `Also checked, nothing new: ${count}` + (counted.length ? `; ${counted.join(", ")}` : "");
}

function quietLine(cards, cardsOpen) {
  const box = insightLinkList(quietHead(cards.length, cardsOpen),
    cards, quietName, (c) => openModal(c, true));
  box.dataset.quiet = String(cards.length);
  box.dataset.cardsOpen = cardsOpen ? "1" : "";
  return box;
}

// The count can land after the line was drawn: its head follows it.
function syncQuietHead() {
  const box = document.querySelector("#grid > .quietline[data-quiet]");
  const head = box && box.querySelector(":scope > strong");
  if (head) head.textContent = quietHead(Number(box.dataset.quiet) || 0, box.dataset.cardsOpen === "1");
}

// Every card that is one open finding's story, as one list: each name
// opens the finding on Needs you, where the card is linked from.
function twinLine(cards) {
  return insightLinkList("On Needs you", cards,
    (c) => c.title || c.category_title || "Report", (c) => openCase(c.told_in));
}

// One compact list of every recurring card: when it runs, when it last did,
// when it next will, and a switch. All of it is the category status the poll
// already carries (`next_due` is the scheduler's own readback and
// `refresh_hold` its reason for waiting), so nothing here is a second
// derivation of when a card is due.
function schedCadence(c) {
  if (Array.isArray(c.schedule) && c.schedule.length) return `at ${stampWords(c.schedule.join(", "))}`;
  const hours = c.refresh_hours != null ? c.refresh_hours : (state.status || {}).refresh_hours;
  return hours > 0 ? `every ${Math.round(hours)} h` : "by hand";
}
function schedLast(c) {
  const job = c.job || {};
  if (ACTIVE_STATES.includes(job.state)) return "running now";
  if (job.state === "error") return "failed" + (c.generated_at ? ` (last good ${timeAgo(madeAt(c))})` : "");
  return c.generated_at ? timeAgo(madeAt(c)) : "not yet";
}
function schedNext(c) {
  if (c.enabled === false) return "off";
  if (c.refresh_hold && c.refresh_hold.why) return `waiting — ${c.refresh_hold.why}`;
  return c.next_due ? timeUntil(c.next_due) : "by hand";
}
// What the schedule runs, in words: "Two daily cards are on", "One card is
// on, two are off", "Every card is off" — never a bare "2 of 2 on".
const SCHED_NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven",
  "Eight", "Nine", "Ten", "Eleven", "Twelve"];
function schedRhythm(c) {
  if (Array.isArray(c.schedule) && c.schedule.length) return "";
  const hours = c.refresh_hours != null ? c.refresh_hours : (state.status || {}).refresh_hours;
  if (Math.round(hours) === 24) return "daily";
  if (Math.round(hours) === 168) return "weekly";
  return "";
}
function schedSummary(cats) {
  if (!cats.length) return "";
  const on = cats.filter((c) => c.enabled !== false);
  const off = cats.length - on.length;
  if (!on.length) return off === 1 ? "The one card is off" : "Every card is off";
  const word = (n) => SCHED_NUMBERS[n] || String(n);
  const rhythms = new Set(on.map(schedRhythm));
  const kind = rhythms.size === 1 ? [...rhythms][0] : "";
  const lead = `${word(on.length)} ${kind ? kind + " " : ""}card${on.length === 1 ? " is" : "s are"} on`;
  if (!off) return lead;
  return `${lead}, ${word(off).toLowerCase()} ${off === 1 ? "is" : "are"} off`;
}
function renderSchedule() {
  const row = $("#schedRow");
  const list = $("#schedList");
  if (!row || !list) return;
  const cats = ((state.status || {}).categories || []);
  row.hidden = !cats.length;
  $("#schedCount").textContent = schedSummary(cats);
  list.textContent = "";
  cats.forEach((c) => {
    const item = el("div", "scheditem" + (c.enabled === false ? " off" : ""));
    const name = el("button", "schedname", `${c.icon || "✨"} ${c.title}`);
    name.type = "button";
    tip(name, "Edit this card");
    name.addEventListener("click", () => openEdit(c));
    item.appendChild(name);
    [["Runs", schedCadence(c)], ["Last", schedLast(c)], ["Next", schedNext(c)]].forEach(([k, v]) => {
      const cell = el("span", "schedcell");
      cell.appendChild(el("span", "schedkey", k));
      cell.appendChild(el("span", null, v));
      item.appendChild(cell);
    });
    const label = el("label", "schedtog");
    const box = el("input", "tog");
    box.type = "checkbox";
    box.checked = c.enabled !== false;
    box.setAttribute("aria-label", `${c.title} on or off`);
    box.addEventListener("change", async () => {
      box.disabled = true;
      try {
        await api(c.user ? `api/user_category/${c.id}` : `api/prompt/${c.id}`,
          { method: "PUT", body: JSON.stringify({ enabled: box.checked }) });
        await refreshStatus();
        render();
      } catch (e) {
        box.checked = !box.checked;
        box.disabled = false;
        toast(e.message);
      }
    });
    label.appendChild(box);
    item.appendChild(label);
    list.appendChild(item);
  });
}

// Rebuild only when something meaningful changed (avoid iframe reloads)
let lastRenderKey = "";
function renderIfChanged() {
  const s = state.status;
  const key = JSON.stringify({
    auth: s && [s.authenticated, s.auth_check.state, s.auth_source],
    // Asking for the sign-in screen is state this render reads, so it has
    // to be in the key. Without it, opening the screen over a credential
    // that already exists changes none of the three auth fields above —
    // and neither does signing in again successfully, so the screen went
    // up and never came down. Which is the failure in the one case the
    // screen was added for.
    signIn: state.showSignIn,
    jobs: s && s.jobs,
    // a card pinned to a past run keys on that run, not generated_at — the
    // poll loop must not clobber it when the latest regenerates elsewhere
    gen: state.insights.map((i) => i.id
      + (state.viewing[i.id] ? "@" + state.viewing[i.id].ts : i.generated_at)
      + ":t" + effectiveTags(i).join(",")),
    view: Object.keys(state.viewing).map((k) => k + state.viewing[k].ts),
    cats: s && s.categories.map((c) =>
      [c.id, c.title, c.icon, c.enabled, c.focus_overridden, c.refresh_hours,
       c.schedule,
       // The hold is rendered in the foot, so it has to be in the key or a
       // card that started waiting says "next in 3 h" until something
       // unrelated repaints. Its REASON only — the store re-stamps `at` on
       // every scheduler pass that holds, and keying on that would reload
       // every card's iframe every few minutes.
       c.refresh_hold ? c.refresh_hold.why : ""]),
    tagEdit: state.editingTags,
    // A card's "Also on Needs you" line reads the cases, which arrive on
    // their own fetch — often after the cards are drawn.
    twins: state.insights.map((i) => casesForInsight(i).map((c) => c.id + c.claim).join(",")),
    // What is folded: the "All quiet" line and the older cards under a newer.
    folds: state.insights.map((i) => [i.id, i.quiet, i.superseded_by, i.verdict]),
    paused: s && [s.settings && s.settings.auto_enabled, s.usage && s.usage.blocked],
    usage: s && s.usage && [s.usage.used_percent, s.usage.resets_at],
    // The Today strip is rendered by `render`, so what it reads has to be in
    // the key — otherwise a checks pass finishing while somebody is looking
    // changes nothing on screen until the next unrelated repaint.
    today: s && s.today,
    // Today's status line, brief link and setup card.
    status: s && [s.status, s.brief, s.first_look_done, obState.onboarded],
    query: state.query,
  });
  if (key !== lastRenderKey) {
    lastRenderKey = key;
    render();
  }
}

