const UPDATE_WORDS = { safe_tonight: "Safe tonight", wait: "Wait", unknown: "Can't tell" };

// Update now: install one update on a person's press (#2119). Every update
// card carries it — the owner wants no update on Needs you without one —
// and the press is the approval: the server installs only the version the
// card showed (`latest`), through its typed-op path with the protected
// list, the tripwire and a ledger row, with a backup where the update
// offers one (`/api/upgrades/install`). Nothing unattended ever installs.
function updateNowButton(u, primary, busy) {
  const name = updateName(u);
  const b = qButton("Update now", primary);
  b.setAttribute("aria-label", `Update ${name} to ${u.latest || "the new version"} now`);
  b.addEventListener("click", async () => {
    busy(true);
    try {
      await api("api/upgrades/install", { method: "POST", body: JSON.stringify({
        entity_id: u.entity_id, latest: u.latest || "" }) });
      toast(`Installing ${name} — Home Assistant is updating it`);
      await refreshToday();
      renderFindings();
    } catch (e) {
      toast(e.message || "that didn't work");
      busy(false);
    }
  });
  return b;
}

// What pressing Update now risks, said on the face beside the press, in
// brAIn's own verdict: a Wait sends the person to the reason first.
function updateRiskLine(advice) {
  const after = "Home Assistant backs up first where the update offers it; "
    + "an update cannot be undone from here.";
  if (advice.verdict === "safe_tonight" && advice.checked) {
    return `What could go wrong: a change the notes do not mention. ${after}`;
  }
  if (advice.verdict === "wait") {
    return `brAIn says wait: read why above before you press Update now. ${after}`;
  }
  return `brAIn could not check this one against your house. ${after}`;
}

// An update card. The reason is stored whole (#660) and clamped to three
// lines on the face like every body; Details opens it in full. A verdict
// brAIn CHECKED as safe leads with Update now. Anything else leads with Add
// to To Do and carries Update now beside it, under the verdict's own risk
// line, and Check again asks once more on the chat's model.
function makeUpdateCard(u) {
  const advice = u.advice || {};
  const installable = advice.verdict === "safe_tonight" && !!advice.checked;
  const name = updateName(u);
  const card = qCard({ id: u.key, chip: advice.verdict === "wait" ? "problem" : "tidy",
    meta: [UPDATE_WORDS[advice.verdict] || "Assessed", `${u.installed || "?"} → ${u.latest || "?"}`],
    title: `Update ${name}`, body: advice.reason || "", who: u.who });
  card.appendChild(el("p", "findrisk", updateRiskLine(advice)));
  const more = qDetails();
  qDetailLine(more, "From the release notes", advice.note_quote || "");
  qDetailLine(more, advice.quote_from === "device" ? "From the device"
    : "From your configuration", advice.config_quote || "");
  if (advice.edit) {
    qDetailLine(more, "The change brAIn would make first", " ");
    more.appendChild(el("pre", "qdpre", advice.edit));
  }
  qDetailLine(more, "Note", "brAIn never installs an update by itself; "
    + "Update now installs it when you press it.");
  card.appendChild(more);
  const actions = el("div", "card-actions");
  const btns = [];
  const busy = (on) => btns.forEach((b) => { b.disabled = on; });
  const addToList = async () => {
    busy(true);
    try {
      takeTodo(await api("api/todo", { method: "POST", body: JSON.stringify({
        text: `Update ${name} to ${u.latest || "the new version"}`,
        detail: advice.reason || "" }) }));
      await api("api/today/hide", { method: "POST", body: JSON.stringify({
        key: u.key, how: "listed", title: u.title || "" }) });
      await refreshToday();
      renderFindings();
      toast("Added to To Do");
    } catch (e) {
      toast(e.message || "that didn't work");
      busy(false);
    }
  };
  let menu;
  if (installable) {
    const now = updateNowButton(u, true, busy);
    btns.push(now);
    actions.appendChild(now);
    menu = [["", "Add to To Do", "Install it yourself later; it moves to your list.",
      addToList]];
  } else {
    const list = qButton("Add to To Do", true);
    list.addEventListener("click", addToList);
    const now = updateNowButton(u, false, busy);
    btns.push(list, now);
    actions.appendChild(list);
    actions.appendChild(now);
    menu = [["", "Check again", "brAIn reads the notes and the device once more.",
      async () => {
        try {
          await api("api/upgrades/advise", { method: "POST",
            body: JSON.stringify({ entity_id: u.entity_id }) });
          toast("Checking again — the card changes when brAIn has an answer");
        } catch (e) {
          toast(e.message || "that didn't work");
        }
      }]];
  }
  todayHideButtons(u.key, `Update ${name}`, btns, actions);
  const dots = cardMenuButton(menu);
  btns.push(dots);
  actions.appendChild(dots);
  card.appendChild(actions);
  return card;
}

// A restart Home Assistant owes brAIn's integration (the update put new
// code in /config that Home Assistant loads only when it starts): a card
// of its own, counted like every other thing that needs the person, whose
// press restarts Home Assistant after a confirm. Read off the server's own
// `integration.restart_pending`, so it goes by itself once Home Assistant
// has loaded the new code. The one number it names is the version installed:
// what Home Assistant runs is older CODE, whatever version it calls itself.
function restartPending() {
  const integ = ((state.status || {}).integration) || {};
  return integ.restart_pending === true;
}

// The press goes on being true while Home Assistant is away: how long the
// card says so before it offers the button again.
const RESTART_WAIT_MS = 5 * 60 * 1000;
const haRestart = { at: 0, checking: false, said: "" };

function makeRestartCard() {
  const integ = ((state.status || {}).integration) || {};
  const card = qCard({ id: "restart:integration", chip: "tidy",
    meta: ["Update"],
    title: "Restart Home Assistant to finish updating brAIn",
    body: "Home Assistant is running older brAIn code than the version installed"
      + (integ.required ? ` (${integ.required}).` : "."),
    who: { who: "you", line: "This needs you.", restates: true } });
  const away = Date.now() - haRestart.at < RESTART_WAIT_MS;
  const line = el("p", "findrisk", away
    ? "Home Assistant is restarting. This card goes when it is back."
    : haRestart.said || "Automations, voice and your dashboards stop for a minute or "
      + "two and come back by themselves.");
  line.setAttribute("role", "status");
  card.appendChild(line);
  const actions = el("div", "card-actions");
  const go = qButton(away ? "Restarting…" : haRestart.checking ? "Checking…"
    : "Restart Home Assistant", true);
  go.type = "button";
  go.disabled = away || haRestart.checking;
  go.addEventListener("click", restartHomeAssistant);
  actions.appendChild(go);
  card.appendChild(actions);
  return card;
}

async function restartHomeAssistant() {
  if (!window.confirm("Restart Home Assistant now?\n\nAutomations and connections stop "
    + "for a minute or two. An automation or script that is part way through does not carry on "
    + "afterwards. Other apps keep running.")) return;
  Object.assign(haRestart, { checking: true, said: "" });
  renderFindings();
  try {
    await api("api/restart-home-assistant", { method: "POST" });
    haRestart.at = Date.now();
    setTimeout(renderFindings, RESTART_WAIT_MS + 1000);
  } catch (e) {
    haRestart.said = e.message || "Home Assistant was not restarted.";
  }
  haRestart.checking = false;
  renderFindings();
}

// The updates brAIn has nothing to say about (`server._routine_update`: its
// check could not tell), as ONE entry naming them (#2078). Four full cards
// each saying "This needs you" and that brAIn could not tell were most of
// the badge and said one thing four times; this is one decision, counted
// once. Update all installs the list on one press (#3223,
// `30-update-all.js`), each update is a row with its own Update now (#2119),
// and each one's reason is under Details. A Wait or a checked Safe keeps its
// own card and is never part of Update all; so does one on its own, except
// where Update all has just said why that one is left.
function updateName(u) {
  return u.title || u.entity_id;
}

function makeUpdatesFold(waiting) {
  const running = updateRun.on;
  const list = running ? updateRun.items.map((i) => i.u) : inInstallOrder(waiting);
  const n = list.length;
  const names = list.map((u) => `${updateName(u)} (${u.installed || "?"} → ${u.latest || "?"})`);
  const count = n === 1 ? "1 update" : `${n} updates`;
  const card = qCard({ id: "updates:routine", chip: "tidy",
    title: running ? `Installing ${count}` : `Install ${count} when it suits you`,
    body: running ? "" : `brAIn could not judge ${n === 1 ? "it" : "them"} for this house; the reason`
      + `${n === 1 ? "" : " for each"} is under Details.` });
  const btns = [];
  const busy = (on) => btns.forEach((b) => { b.disabled = on; });
  const rows = el("ul", "qupdrows");
  list.forEach((u, i) => {
    const row = el("li", "qupdrow");
    const what = el("span", "qupdname");
    what.appendChild(el("b", null, updateName(u)));
    what.appendChild(el("span", "qupdver", `${u.installed || "?"} → ${u.latest || "?"}`));
    row.appendChild(what);
    if (running) {
      row.appendChild(el("span", "qupdver", UPDATE_ROW_WORDS[updateRun.items[i].how]));
    } else if (n > 1) {
      const now = updateNowButton(u, false, busy);
      btns.push(now);
      row.appendChild(now);
    }
    rows.appendChild(row);
  });
  card.appendChild(rows);
  const line = el("p", "findrisk", running ? updateRunLine() : updateRunSaid(list)
    || (n > 1 ? updateRestartWords(list) : "")
    + "Home Assistant backs up first where an update offers it; an update cannot be undone from here.");
  line.setAttribute("role", "status");
  card.appendChild(line);
  const more = qDetails();
  list.forEach((u) => qDetailLine(more, updateName(u), (u.advice || {}).reason || ""));
  qDetailLine(more, "Note", "brAIn never installs an update by itself, only when you press.");
  card.appendChild(more);
  if (running) return card;
  const actions = el("div", "card-actions");
  const keys = list.map((u) => u.key);
  const title = card.querySelector(".card-title").textContent;
  const all = qButton(n === 1 ? "Update now" : `Update all ${n}`, true);
  all.addEventListener("click", () => updateAll(list));
  btns.push(all);
  actions.appendChild(all);
  todayHideButtons(keys, title, btns, actions);
  const dots = cardMenuButton([["", "Add to To Do", "Install them yourself later; they move to your list.",
    async () => {
      busy(true);
      try {
        takeTodo(await api("api/todo", { method: "POST", body: JSON.stringify({
          text: `Install ${count}: ${list.map(updateName).join(", ")}`,
          detail: names.join("\n") }) }));
        for (const key of keys) {
          await api("api/today/hide", { method: "POST", body: JSON.stringify({
            key, how: "listed", title }) });
        }
        await refreshToday();
        renderFindings();
        toast("Added to To Do");
      } catch (e) {
        toast(e.message || "that didn't work");
        busy(false);
      }
    }]]);
  btns.push(dots);
  actions.appendChild(dots);
  card.appendChild(actions);
  return card;
}

// Snooze and Ignore on a card no store owns (`today.hide`). `key` may be a
// list: the routine updates' one entry hides every one of them.
function todayHideButtons(key, title, btns, actions) {
  const keys = Array.isArray(key) ? key : [key];
  [["Snooze", "snoozed"], ["Ignore", "ignored"]].forEach(([label, how]) => {
    const b = qButton(label, false);
    b.addEventListener("click", async () => {
      btns.forEach((x) => { x.disabled = true; });
      try {
        let data = null;
        for (const k of keys) {
          data = await api("api/today/hide", { method: "POST",
            body: JSON.stringify({ key: k, how, title }) });
        }
        todayState.extras = { tidy: data.tidy, updates: data.updates || [] };
        updateFindBadge(data.open);
        renderFindings();
        toast(how === "snoozed" ? `Snoozed until ${untilWords(data.snoozed_until)}`
          : "Ignored — it is in History if you want it back");
      } catch (e) {
        toast(e.message || "that didn't work");
        btns.forEach((x) => { x.disabled = false; });
      }
    });
    btns.push(b);
    actions.appendChild(b);
  });
}

// ---- the screen --------------------------------------------------------------

// The groups Needs you is read in, top first (`answers.GROUPS`): what is
// broken or at risk, worst first, then the questions, the chores and
// ideas, and the tidy-ups, each under a heading with its count. The case
// list arrives in that order (`answers.feed_key`); a card no case covers
// is placed by the same rule here, and a group is sorted stably so the
// server's order stands wherever the two agree.
// `waiting` holds what is set and waiting rather than waiting on you — a
// one-off ask that is armed — so its heading carries no count: the counts
// on the headings add up to the badge.
const GROUP_WORDS = { problems: "Problems", questions: "Questions for you",
  chores: "Chores and suggestions", tidy: "Tidy-ups", waiting: "Set to run once" };
const GROUP_ORDER = ["problems", "questions", "chores", "tidy", "waiting"];
const SEVERITY_RANK = { critical: 0, serious: 1, warning: 2, info: 3 };

function caseGroup(c) {
  if (GROUP_WORDS[c.group]) return c.group;
  const chip = c.chip || "problem";
  if (chip === "urgent") return "problems";
  if (chip === "question" || c.kind === "question") return "questions";
  if (chip === "suggestion" || c.kind === "opportunity") return "chores";
  if (chip === "tidy" && !isSecuritySource(c.source)) return "tidy";
  return "problems";
}

// Urgent first, then what it costs the household (#1691: a door lock
// before a dead dashboard card), then how soon to act, then severity.
function todayRank(c) {
  return [c.urgent ? 0 : 1, IMPORTANCE_RANK[c.importance] ?? 2,
    ACT_RANK[c.act] ?? 1, c.security ? 0 : 1, c.change ? 1 : 0,
    SEVERITY_RANK[c.severity] ?? 2];
}

// A loose row the server weighed as at stake (food, water, heat or
// security) is a problem, never a tidy-up, whatever its severity (#1327).
function looseAtStake(f) {
  return f.act === "today" || f.act === "soon";
}

// Safety and security first after the urgent ones (`answers.is_security`):
// a report about who can reach the house is read above a fault that is
// only the house's, whatever its severity.
function isSecuritySource(src) {
  const s = String(src || "");
  return s === "safety" || s === "security" || s.startsWith("check:sec.");
}

// Every card Today draws, as {id, group, make, unchecked, …}. `unchecked`
// is a row no look has judged: its card says "Unchecked" and the queue
// counts them once at the top rather than every card printing the same
// stock sentence.
function todayCards() {
  const feed = state.cases || [];
  const covered = new Set(feed.map((c) => c.id));
  const loose = (state.findings || []).filter((f) =>
    ["open", "planning", "planned", "fixing", "fixed", "failed", "needs_you"]
      .includes(f.status) || f.waiting_look)
    .filter((f) => !findings_isSnoozed(f) && !covered.has(`f:${f.ts}`));
  const looseClaims = (state.hypotheses || []).filter((h) => !covered.has(`h:${h.ts}`));
  const props = ((propState.data && propState.data.proposals) || [])
    .filter((r) => !propSnoozed(r));
  const intents = (propState.data && propState.data.intents) || [];
  const extras = todayState.extras || {};
  const out = [];
  feed.forEach((c) => out.push({ id: c.id, group: caseGroup(c), urgent: !!c.urgent,
    act: c.act, importance: c.importance, security: isSecuritySource(c.source),
    change: c.kind === "change" || c.finding_status === "fixed", severity: c.severity,
    unchecked: !!(c.unchecked || c.waiting_look),
    counted: shownOnly(c) ? false : undefined, book: isBookRow(c),
    make: () => makeCase(c) }));
  looseClaims.forEach((h) => out.push({ id: `h:${h.ts}`, group: "questions",
    make: () => makeLooseQuestion(h) }));
  loose.forEach((f) => {
    const t = f.triage || {};
    const security = isSecuritySource(f.source);
    out.push({ id: `f:${f.ts}`,
      group: f.source === "house_book" ? "questions"
        : f.asked === true && f.kind === "question" ? "questions"
        : isNotice(f) || (f.severity === "info" && !security && !looseAtStake(f)) ? "tidy" : "problems",
      counted: shownOnly(f) ? false : undefined, book: isBookRow(f),
      urgent: f.severity === "critical", act: f.act, importance: f.importance,
      severity: f.severity, security,
      unchecked: !!(f.waiting_look || !t.verdict || t.verdict === "untriaged"),
      make: () => makeLooseFinding(f) });
  });
  // A trial still running waits on nobody; one that is over does
  // (`cases._proposal_status`, the server's half of the same count).
  props.forEach((r) => out.push({ id: `p:${r.ts}`, group: "chores",
    counted: r.status === "trialling" && !propTrialOver(r) ? false : undefined,
    make: () => makeSuggestion(r) }));
  intents.forEach((r) => out.push({ id: `i:${r.ts}`, group: "waiting", counted: false,
    make: () => makeIntent(r) }));
  if (restartPending()) out.push({ id: "restart:integration", group: "tidy",
    severity: "info", make: () => makeRestartCard() });
  if (extras.tidy) out.push({ id: extras.tidy.key, group: "tidy",
    make: () => makeTidyCard(extras.tidy) });
  // One update alone is nothing to fold: its own card has the reason on its
  // face and Update now at full size.
  // While Update all works, or has said why one is left, they stay in the fold.
  const unjudged = (extras.updates || []).filter((u) => u.routine);
  const routine = unjudged.length > 1 || updateRun.on || updateRunSaid(unjudged) ? unjudged : [];
  (extras.updates || []).filter((u) => !routine.includes(u)).forEach((u) => out.push({ id: u.key,
    group: (u.advice || {}).verdict === "wait" ? "problems" : "tidy",
    severity: "info", make: () => makeUpdateCard(u) }));
  if (routine.length || updateRun.on) out.push({ id: "updates:routine", group: "tidy",
    severity: "info", make: () => makeUpdatesFold(routine) });
  return out;
}

// The cards by group, each group in its own order.
function todayGroups(cards) {
  const groups = Object.fromEntries(GROUP_ORDER.map((g) => [g, []]));
  cards.forEach((c) => (groups[c.group] || groups.problems).push(c));
  // Every group by how soon to act (#1327), its own order kept for ties;
  // the problems by the whole rank.
  GROUP_ORDER.forEach((g) => groups[g].sort((a, b) =>
    (ACT_RANK[a.act] ?? 2) - (ACT_RANK[b.act] ?? 2)));
  groups.problems.sort((a, b) => {
    const x = todayRank(a);
    const y = todayRank(b);
    for (let i = 0; i < x.length; i += 1) if (x[i] !== y[i]) return x[i] - y[i];
    return 0;
  });
  return groups;
}

// The one line at the top of the queue about rows no look has judged.
function waitingNote(n) {
  return el("p", "qwaiting", n === 1
    ? "1 card is waiting for brAIn's first look."
    : `${n} cards are waiting for brAIn's first look.`);
}

// The first thing the queue says: how many of the cards are for the owner
// now (problems and questions) and that the chores come after them. It
// counts the cards below it and nothing else: a pending restart is one of
// those cards (`makeRestartCard`), said once (#1819: it was said on the
// status line, here and on every ⚙ screen).
function todayLead(groups, chores = 0) {
  const box = el("div", "qlead");
  const counted = GROUP_ORDER.filter((g) => g !== "waiting")
    .reduce((n, g) => n + groups[g].filter((c) => c.counted !== false).length, 0);
  let text;
  if (!counted && chores) {
    text = chores === 1
      ? "Nothing new to decide. The one chore on your To Do list below is waiting for you."
      : `Nothing new to decide. The ${chores} chores on your To Do list below are waiting for you.`;
  } else if (!counted) {
    text = "Nothing needs you.";
  } else {
    // The same sentence as the badge and the banner: one number, named by
    // its groups.
    text = needsSummary().words + ".";
  }
  box.appendChild(el("p", "qleadline" + (!counted ? " empty-line tight" : ""), text));
  return box;
}

// Every group opens by itself and shows every card it holds (#1946: "Show
// all the cards all the time"). A question held behind "N more questions
// after this one", a lead group cut to what fits on a screen, and groups
// that started folded each hid a card the owner had to press to find. The
// heading still folds a group somebody chooses to put away, for this visit.
function groupIsOpen(g) {
  const remembered = todayState.groupOpen[g];
  return remembered === undefined ? true : remembered;
}

function bookNote() {
  return el("p", "qgroupnote", "Answers to house-book questions go into the "
    + "house book: the plain-language guide brAIn writes for anyone looking "
    + "after this house.");
}

// One group: a heading with its count, and all of its cards while it is open.
function todayGroup(g, items) {
  const sec = el("section", "qgroup");
  sec.dataset.group = g;
  const open = groupIsOpen(g);
  const head = el("button", "qgrouphead");
  head.type = "button";
  head.setAttribute("aria-expanded", open ? "true" : "false");
  head.appendChild(el("span", "qgroupname", GROUP_WORDS[g]));
  const counted = items.filter((c) => c.counted !== false).length;
  if (counted) head.appendChild(el("span", "qgroupcount", String(counted)));
  head.appendChild(el("span", "qgroupchev", ""));
  head.addEventListener("click", () => {
    todayState.groupOpen[g] = !groupIsOpen(g);
    const fresh = todayGroup(g, items);
    sec.replaceWith(fresh);
    fresh.querySelector(".qgrouphead").focus();
    qMoreRefresh(fresh);
  });
  sec.appendChild(head);
  if (!open) return sec;
  const body = el("div", "qgroupbody");
  sec.appendChild(body);
  // Where a house-book answer goes, said once over the questions rather
  // than on every one of them (#2496).
  if (g === "questions" && items.some((c) => c.book)) body.appendChild(bookNote());
  items.forEach((c) => body.appendChild(c.make()));
  return sec;
}

// What ⚙ › Personality has to ask (`personality_questions` on the status
// poll: "brAIn has questions about how to talk to you"), as a line on Needs
// you with the press that opens them (#2283). It is about how brAIn should
// be, not about the house, so it is said, with no number of its own beside
// the page's, and never counted.
function personalityQuestions() {
  return String(((state.status || {}).personality_questions) || "");
}

function personalityQuestionsLine(words) {
  const row = el("div", "qpersq");
  row.appendChild(el("p", "qpersqtext", `${words}. This can wait.`));
  const go = el("button", "btn small", "Answer");
  go.type = "button";
  go.setAttribute("aria-label", `Answer: ${words}`);
  go.addEventListener("click", async () => {
    await openSettings();
    showSettingsSection("personality");
  });
  row.appendChild(go);
  return row;
}

function renderFindings() {
  todayState.restartShown = restartPending();
  todayState.persQShown = personalityQuestions();
  renderTodayChrome();
  const list = $("#findList");
  if (!list) return;
  list.textContent = "";
  const setupShown = !$("#todaySetup").hidden;
  list.hidden = setupShown;
  if (!setupShown) {
    const cards = todayCards();
    if (!cards.length) {
      // The To Do list under the queue is the person's too: chores that
      // need their hands. An empty queue over a full list said two things.
      // The lead line (and a pending restart) is still the first thing said.
      list.appendChild(todayLead(todayGroups(cards), todoRows().length));
      if (todayState.persQShown) list.appendChild(personalityQuestionsLine(todayState.persQShown));
    } else {
      const groups = todayGroups(cards);
      list.appendChild(todayLead(groups));
      if (todayState.persQShown) list.appendChild(personalityQuestionsLine(todayState.persQShown));
      const waiting = cards.filter((c) => c.unchecked).length;
      if (waiting) list.appendChild(waitingNote(waiting));
      GROUP_ORDER.forEach((g) => {
        if (groups[g].length) list.appendChild(todayGroup(g, groups[g]));
      });
    }
  }
  renderTodo();
  renderHistory();
  qMoreRefresh(list);
}

// The parts of Today that follow the status poll: the banner, the status
// line and the setup card. Cheap, and safe to repaint on every poll —
// nothing in them holds a half-typed reason the way a card can.
function renderTodayChrome() {
  renderTodayBanner();
  renderPushBanner();
  renderTodayStatus();
  renderTodaySetup();
  // The restart card comes and goes with the status poll, not the lists'.
  if (restartPending() !== !!todayState.restartShown
      || personalityQuestions() !== (todayState.persQShown || "")) {
    renderFindings();
  }
}

function renderTodayBanner() {
  syncNeedsCount();
  const box = $("#todayBanner");
  if (!box) return;
  box.textContent = "";
  // The card already says "Urgent" and names the problem, so a banner
  // repeating its title above it is the same thing twice before anybody can
  // act. It speaks only when it adds something the queue does not: more
  // than one urgent case (a count, and a press to them), or an urgent case
  // that is not the card on screen.
  const groups = todayGroups(todayCards());
  const urgent = groups.problems.filter((c) => c.urgent);
  const quiet = urgent.length === 1 && groupIsOpen("problems");
  box.hidden = !urgent.length || quiet;
  if (box.hidden) return;
  box.appendChild(statusChip("urgent"));
  const first = urgent[0];
  const claim = ((state.cases || []).find((c) => c.id === first.id) || {}).claim;
  box.appendChild(el("span", null, urgent.length > 1
    ? `${urgent.length} urgent`
    : (claim ? prettyText(claim) : "Something urgent")));
  const go = el("button", "btn small ghost", "Show");
  go.type = "button";
  go.addEventListener("click", () => {
    todayState.groupOpen.problems = true;
    renderFindings();
    const node = document.querySelector(`[data-case-id="${CSS.escape(first.id)}"]`);
    if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  box.appendChild(go);
}

// Alerts that stopped reaching the notify target (#1837): `push_failing` on
// the status poll, null once a send works again. The card it opens carries
// what did not arrive; this says it where nobody has to scroll for it.
function renderPushBanner() {
  const box = $("#todayPushBanner");
  if (!box) return;
  const pf = (state.status || {}).push_failing;
  box.textContent = "";
  box.hidden = !(pf && pf.sentence);
  if (box.hidden) return;
  box.appendChild(statusChip("problem"));
  box.appendChild(el("span", "pushsaid", pf.sentence));
  const card = (state.cases || []).find((c) => c.source === "notify_failing");
  if (!card) return;
  const go = el("button", "btn small ghost", "Show what did not arrive");
  go.type = "button";
  go.addEventListener("click", () => {
    todayState.groupOpen.problems = true;
    renderFindings();
    const node = document.querySelector(`[data-case-id="${CSS.escape(card.id)}"]`);
    if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  box.appendChild(go);
}

function renderTodayStatus() {
  const line = $("#todayStatus");
  if (!line) return;
  const said = statusSaid();
  // A pending restart is a card in the queue below (`makeRestartCard`),
  // counted there; the line says what brAIn is doing, not the same thing.
  const calm = said.kind === "watching" || said.kind === "needs_restart";
  line.dataset.state = calm ? "watching" : said.kind;
  $("#todayStatusText").textContent = calm ? watchingWords() : said.text;
  // Built once and asked at the press, so a poll repainting the line never
  // pulls the menu out from under somebody reading it.
  const host = $("#todayStatusMenuHost");
  if (!host.firstChild) host.appendChild(cardMenuButton(todayStatusItems));
  renderTodayBrief();
}

function todayStatusItems() {
  const s = state.status || {};
  const items = [["", "Recheck", "Run the house checks now. Nothing changes in the "
    + "house; new problems land in the queue.", () => todayRecheck()]];
  if (s.brief && s.brief.text) {
    items.push(["", "Read this morning's brief", s.brief.sent_at
      ? "What brAIn sent at " + fmtClock(s.brief.sent_at)
      : "It may not have reached your phone", () => {
        todayState.briefOpen = !todayState.briefOpen;
        renderTodayBrief();
      }]);
  }
  return items;
}

function renderTodayBrief() {
  const box = $("#todayBrief");
  const brief = (state.status || {}).brief;
  if (!box) return;
  box.hidden = !(todayState.briefOpen && brief && brief.text);
  box.textContent = box.hidden ? "" : brief.text;
}

async function todayRecheck() {
  toast("Checking the house…");
  try {
    const res = await api("api/checks/run", { method: "POST" });
    if (res.error) toast(res.error);
    else {
      const fresh = (res.created || []).length;
      const gone = (res.cleared || []).length;
      toast(`Checked: ${fresh} new, ${gone} cleared`);
    }
    await refreshToday();
    renderFindings();
  } catch (e) {
    toast(e.message);
  }
}

// The first-run card: three steps in place of the queue until the first
// look has finished. The sign-in and onboarding screens are the steps'
// own bodies (`adoptSetupScreens` moved them here), so there is still one
// copy of each.
const SETUP_STEPS = ["Sign in", "Choose what brAIn may change", "First look"];

function renderTodaySetup() {
  const card = $("#todaySetup");
  const s = state.status;
  if (!card || !s) return;
  const signedIn = !!s.authenticated && !state.showSignIn;
  const onboarded = !!obState.onboarded;
  // An older server says nothing about the first look; nothing said is
  // read as done, because a setup card over an established house's queue
  // is the one wrong answer here.
  const looked = s.first_look_done !== false;
  const step = !signedIn ? 0 : !onboarded ? 1 : !looked ? 2 : 3;
  card.hidden = step === 3;
  if (step === 3) return;
  const steps = $("#todaySetupSteps");
  steps.textContent = "";
  SETUP_STEPS.forEach((name, i) => {
    const li = el("li", "todaystep" + (i === step ? " now" : i < step ? " done" : ""));
    li.appendChild(el("span", null, name));
    li.appendChild(el("span", "item-state",
      i < step ? "Done" : i === step ? (i === 2 ? "Running" : "Now") : "Next"));
    steps.appendChild(li);
  });
  const wait = $("#todaySetupWait");
  if (wait) wait.hidden = step !== 2;
}

// Moved, not copied: every handler is bound to these ids, so the setup
// card's body IS the sign-in and onboarding screens.
function adoptSetupScreens() {
  const body = $("#todaySetupBody");
  if (!body) return;
  ["#setup", "#onboard"].forEach((sel) => {
    const node = $(sel);
    if (node && node.parentElement !== body) body.appendChild(node);
  });
  if (!$("#todaySetupWait")) {
    const wait = el("p", "item-state", "brAIn is taking its first look at the "
      + "house. The queue appears here when it finishes.");
    wait.id = "todaySetupWait";
    wait.hidden = true;
    body.appendChild(wait);
  }
}

// ---- To Do -----------------------------------------------------------

async function refreshTodo() {
  try {
    takeTodo(await api("api/todo"));
  } catch (err) {
    console.warn("could not load To Do", err);
  }
}

function takeTodo(data) {
  if (!data) return;
  state.todo = data.items || [];
  state.todoDone = data.done || [];
  state.todoOpen = data.open || 0;
  if (data.findings) state.findings = data.findings;
}

// The tab badge is the queue's; To Do carries no badge of its own.
function updateTodoBadge() {}

async function todoAction(item, path, method, message, btns, body) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(path, {
      method,
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    takeTodo(data);
    await refreshToday();
    renderFindings();
    if (message) toast(message, data.undo);
  } catch (err) {
    btns.forEach((b) => { b.disabled = false; });
    toast(err.message || "that didn't work");
  }
}

// The list as a person uses it (the owner, moving To Do off Morph's Feed
// onto this tab): the box at the left ticks a task off at once — it
// fills, strikes through and goes — with no form in between; tapping the
// task opens it in place with its whole story (what is wrong, what to try,
// where it came from and when) and its options; and a line under the story
// takes words about the task to brAIn with the task itself (the case's
// Respond, `api/case/t:<id>/respond`, so the interpreter reads them against
// this task), with brAIn's answer drawn under it. What is open, ticked,
// typed and answered is kept here, because Today repaints on every poll.
const todoUi = { open: null, ticked: {}, gone: {}, talk: {}, drafts: {} };
const TODO_TICK_MS = 650;

function todoRows() {
  const now = Date.now();
  return (state.todo || []).filter((i) =>
    !((Number(i.snoozed_until) || 0) * 1000 > now)
    && !((todoUi.gone[i.id] || 0) > now));
}

function renderTodo() {
  const list = $("#todoList");
  if (!list) return;
  // A repaint must not take the line somebody is typing in away from them.
  const typing = document.activeElement && document.activeElement.closest
    && document.activeElement.closest(".todotell") ? document.activeElement : null;
  const typingId = typing ? typing.closest(".todorow").dataset.todoId : null;
  const caret = typing ? [typing.selectionStart, typing.selectionEnd] : null;
  list.textContent = "";
  const rows = todoRows();
  const count = $("#todoCount");
  if (count) {
    count.textContent = rows.length ? String(rows.length) : "";
    count.setAttribute("aria-label", rows.length === 1 ? "1 thing to do" : `${rows.length} things to do`);
  }
  if (todoUi.open != null && !rows.some((i) => String(i.id) === String(todoUi.open))) todoUi.open = null;
  if (!rows.length) {
    list.appendChild(el("p", "empty-line", "Nothing to do."));
    return;
  }
  rows.forEach((i) => list.appendChild(makeTodo(i)));
  if (typingId != null) {
    const box = list.querySelector(`.todorow[data-todo-id="${CSS.escape(String(typingId))}"] .todotellin`);
    if (box) {
      box.focus({ preventScroll: true });
      try { box.setSelectionRange(caret[0], caret[1]); } catch (e) { /* not a text box */ }
    }
  }
}

function todoTime(t) {
  return t ? timeAgo(new Date(t * 1000).toISOString()) : "";
}

// What a red tick means, in words: only the two severities that colour it.
const TODO_SEVERITY_WORDS = { critical: "Urgent", serious: "Matters a lot" };

// Where a task came from and when: the row's one grey line when it has no
// fix line, and the first line of its story when opened.
function todoMeta(item) {
  const meta = [item.origin === "finding" ? (sourceName(item) || "From a finding") : "Added by you"];
  if (item.added_at) meta.push("added " + todoTime(item.added_at));
  // The house reported this chore's problem again while it waited, and the
  // report was held here rather than filed as a second card.
  if (item.seen_again_at) meta.push("seen again " + todoTime(item.seen_again_at));
  if (item.came_back) meta.push("came back " + todoTime(item.came_back));
  return meta;
}

function makeTodo(item) {
  const id = String(item.id);
  const open = todoUi.open != null && String(todoUi.open) === id;
  const ticked = !!todoUi.ticked[id];
  const row = el("div", "todorow" + (open ? " open" : "") + (ticked ? " done" : ""));
  row.dataset.todoId = id;
  row.dataset.severity = item.working_since ? "info" : item.severity || "warning";
  // One headline and one short line, worded by the server
  // (`findings_store.todo_item_parts`): the item's fix under its text said
  // the same advice twice.
  const headline = prettyText(item.headline || item.text);

  const tick = el("button", "todotick");
  tick.type = "button";
  tick.setAttribute("role", "checkbox");
  tick.setAttribute("aria-checked", ticked ? "true" : "false");
  tick.setAttribute("aria-label", `Tick off: ${headline}`);
  if (item.origin !== "finding") ownWords(tick);
  tick.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  tick.disabled = ticked;
  tick.addEventListener("click", () => tickTodo(item, row, tick));
  row.appendChild(tick);

  const head = el("button", "todohead");
  head.type = "button";
  head.setAttribute("aria-expanded", open ? "true" : "false");
  const title = el("span", "todotitle", headline);
  head.appendChild(item.origin === "finding" ? title : ownWords(title));
  // ONE secondary line (1597): a row said its fix line and then where it
  // came from and when, two or three lines of small grey text under every
  // item. The line, or without one where it came from, leads; the rest is in
  // the story when the row opens. A red tick is named here in words.
  const sevWord = item.working_since ? "" : TODO_SEVERITY_WORDS[item.severity] || "";
  const meta = todoMeta(item);
  const second = el("span", "todofix");
  if (sevWord) second.appendChild(el("span", "todosev", sevWord));
  const secondText = item.line && !open ? prettyText(item.line) : open ? "" : meta.join(" \u00b7 ");
  if (sevWord && secondText) second.appendChild(document.createTextNode(" \u00b7 "));
  if (secondText) second.appendChild(document.createTextNode(secondText));
  if (sevWord || secondText) head.appendChild(second);
  head.addEventListener("click", () => {
    todoUi.open = open ? null : id;
    renderTodo();
    if (!open) {
      const again = $(`#todoList .todorow[data-todo-id="${CSS.escape(id)}"] .todohead`);
      if (again) again.focus({ preventScroll: true });
    }
  });
  row.appendChild(head);
  // Its device came back by itself (`todo_store.note_working`): the row says
  // so, and this takes it off without saying anybody did the job.
  if (item.working_since && !ticked) {
    const clear = el("button", "btn-secondary todoclear", "Clear");
    clear.type = "button";
    clear.setAttribute("aria-label", `Clear: ${headline}`);
    clear.addEventListener("click", () => todoAction(item, `api/todo/${item.id}/done`,
      "POST", "Cleared", [clear, tick], { cleared: true }));
    row.appendChild(clear);
  }
  if (open) row.appendChild(todoStory(item, row));
  return row;
}

// The whole story of one task, its line to brAIn and its options.
function todoStory(item, row) {
  const id = String(item.id);
  const more = el("div", "todomore");
  const seen = new Set([String(item.headline || item.text || "").trim()]);
  const say = (label, text) => {
    const t = String(text || "").trim();
    if (!t || seen.has(t)) return;
    seen.add(t);
    const p = el("p", "qdline");
    if (label) p.appendChild(el("span", "qdlabel", label));
    p.appendChild(el("span", null, prettyText(t)));
    more.appendChild(p);
  };
  say("", item.claim);
  say("", item.detail);
  // Why it is on the list again (`todo_store.came_back`).
  say("", item.note);
  say("", todoMeta(item).join(" \u00b7 "));
  if (!item.working_since) say("Try", item.fix || item.line);
  // Reports about the same device, folded into this one chore (#1824).
  // Each with everything it said, as it would have on a row of its own.
  (item.also || []).forEach((a) => {
    say("Also", a.text);
    say("", a.detail);
    say("", a.note);
    if (!item.working_since) say("Try", a.fix);
    if (a.seen_again_text) say("Last reported as", a.seen_again_text);
    if (!a.finding_key) return;
    // Joined to this one because it is about the same device
    // (`todo_store.upkeep`): this is that join's Undo.
    if (a.joined_at) say("", `Joined ${todoTime(a.joined_at)}: it is about the same device.`);
    const own = qButton("Make it its own item", false);
    own.classList.add("todosplit");
    own.setAttribute("aria-label", `Make it its own item: ${prettyText(a.text)}`);
    own.addEventListener("click", () => todoAction(item, `api/todo/${item.id}/split`,
      "POST", "It is its own item again", [own], { finding_key: a.finding_key }));
    more.appendChild(own);
  });
  if (item.seen_again_text) say("Last reported as", item.seen_again_text);

  const talk = todoUi.talk[id];
  if (talk) {
    const box = el("div", "qthread todotalk");
    const you = el("p", "qturn you");
    you.appendChild(el("span", "qturnwho", "You"));
    you.appendChild(ownWords(el("span", null, talk.q)));
    box.appendChild(you);
    if (talk.busy) {
      box.appendChild(phaseLine("brAIn is working on it…"));
    } else {
      const ans = el("p", "qturn brain");
      ans.appendChild(el("span", "qturnwho", "brAIn"));
      ans.appendChild(el("span", null, prettyText(talk.answer || "")));
      box.appendChild(ans);
    }
    more.appendChild(box);
  }

  const form = el("form", "todotell qrespond");
  const input = document.createElement("input");
  input.type = "text";
  input.className = "todotellin qrespondin";
  input.maxLength = 500;
  input.placeholder = "Tell brAIn what to do with this…";
  input.setAttribute("aria-label", "Tell brAIn what to do with this");
  input.setAttribute("enterkeyhint", "send");
  input.value = todoUi.drafts[id] || "";
  const busy = !!(talk && talk.busy);
  input.disabled = busy;
  const send = el("button", "btn-secondary qrespondgo", "Send");
  send.type = "submit";
  send.disabled = busy || !input.value.trim();
  input.addEventListener("input", () => {
    todoUi.drafts[id] = input.value;
    send.disabled = !input.value.trim();
  });
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const text = input.value.trim();
    if (text && !(todoUi.talk[id] || {}).busy) tellTodo(item, text);
  });
  form.append(input, send);
  more.appendChild(form);

  const actions = el("div", "todoactions");
  const btns = [];
  const done = qButton("Done, with a note", false);
  btns.push(done);
  actions.appendChild(done);
  done.addEventListener("click", () => openNoteForm(row, actions,
    (note, formBtns) => todoAction(item, `api/todo/${item.id}/done`, "POST",
      "Done — written into memory", btns.concat(formBtns), note ? { note } : null), {
      hint: "What did you do? Optional — it goes into memory.",
      placeholder: "Replaced the CR2032 — it's a 3-monthly job on that one.",
      send: "Done",
    }));
  // Delete takes it off the list and writes nothing anywhere: no memory
  // line, no settled answer. A moved finding's report is released, so it
  // comes back only if brAIn sees it again — Dismiss's rule, on a chore.
  const del = qButton("Delete", false);
  btns.push(del);
  actions.appendChild(del);
  del.addEventListener("click", () => todoAction(item, `api/todo/${item.id}`, "DELETE",
    "Deleted — nothing written to memory", btns));
  const menu = cardMenuButton([
    ["", "Snooze", "Off the list for a week; it comes back by itself.",
      () => todoAction(item, `api/case/t:${item.id}/not_now`, "POST", "Snoozed", btns)],
    ["", "Ignore", item.origin === "finding"
      ? "Off the list, and brAIn will not raise it again."
      : "Off the list for good.",
      () => todoAction(item, `api/todo/${item.id}/ignore`, "POST", "Ignored", btns)],
  ]);
  btns.push(menu);
  actions.appendChild(menu);
  more.appendChild(actions);
  return more;
}

// Ticked: the box fills and the words strike through at once, and the row
// goes once that has been seen; the list's own Done says it to the server
// (and through it to Home Assistant's To-do list). A refusal puts it back.
async function tickTodo(item, row, tick) {
  const id = String(item.id);
  if (todoUi.ticked[id]) return;
  todoUi.ticked[id] = true;
  row.classList.add("done");
  tick.setAttribute("aria-checked", "true");
  tick.disabled = true;
  const shown = new Promise((r) => setTimeout(r, TODO_TICK_MS));
  let data = null;
  let err = null;
  try {
    data = await api(`api/todo/${item.id}/done`, { method: "POST" });
  } catch (e) {
    err = e;
  }
  await shown;
  delete todoUi.ticked[id];
  if (err) {
    renderTodo();
    toast(err.message || "that didn't work");
    return;
  }
  todoUi.gone[id] = Date.now() + 5 * 60 * 1000;
  if (String(todoUi.open) === id) todoUi.open = null;
  takeTodo(data);
  renderTodo();
  toast("Ticked off", data && data.undo);
  refreshToday().then(renderFindings).catch(() => {});
}

// Words about one task, read against the task (the case's Respond): an
// ending ("done", "not now", "it's not a problem") ends it, a question is
// answered by a run that can read the house, and either way the answer is
// drawn under the task while it is still on the list.
async function tellTodo(item, text) {
  const id = String(item.id);
  const caseId = `t:${item.id}`;
  todoUi.talk[id] = { q: text, busy: true };
  delete todoUi.drafts[id];
  renderTodo();
  const finish = (answer) => {
    todoUi.talk[id] = { q: text, answer };
    renderTodo();
  };
  try {
    await api(`api/case/${encodeURIComponent(caseId)}/respond`, {
      method: "POST", body: JSON.stringify({ text }) });
  } catch (e) {
    todoUi.drafts[id] = text;
    delete todoUi.talk[id];
    renderTodo();
    toast(e.message || "brAIn could not take that just now");
    return;
  }
  const started = Date.now();
  let result = null;
  while (Date.now() - started < RESPOND_WAIT_MS) {
    await new Promise((r) => setTimeout(r, RESPOND_POLL_MS));
    try {
      result = await api(`api/case/${encodeURIComponent(caseId)}/respond`);
    } catch (e) {
      result = null;
    }
    if (result && result.state !== "running") break;
  }
  if (!result || result.state === "running") {
    finish("brAIn is still working on that; the answer will be on Needs you.");
    return;
  }
  finish(result.say);
  await refreshToday().catch(() => {});
  renderFindings();
  // An ending took the task off the list, so its answer is said where it
  // can still be read.
  if (result.ended) toast(result.say, result.undo || undefined);
}

// ---- History ---------------------------------------------------------------

async function refreshHistory() {
  const [history, changes] = await Promise.all([
    api("api/history", { timeout: LOAD_TIMEOUT_MS }).catch((e) => ({ __error: e.message })),
    api(changesUrl(), { timeout: LOAD_TIMEOUT_MS }).catch(() => null),
  ]);
  // A failed read keeps what is already on screen; with nothing on screen
  // it is the error, which `renderHistory` says with a Try again.
  if (history && !history.__error) todayState.history = history;
  else if (!todayState.history || todayState.history.error) {
    todayState.history = { filters: [], rows: {}, error: (history || {}).__error || "no answer" };
  }
  // Changes brAIn made (#453): one route serves the list (`/api/changes`),
  // newest first, each row with its own Undo or the reason it has none.
  if (changes) todayState.changes = changes;
}

// The list, or only the changes in it that can still be put back.
function changesUrl(before) {
  const q = new URLSearchParams();
  if (todayState.histUndoable) q.set("undoable", "1");
  if (before) q.set("before", before);
  return `api/changes?${q}`;
}

// The History filters, with "Changes brAIn made" as the fifth.
function histFilters() {
  const data = todayState.history || {};
  const filters = (data.filters || []).slice();
  const ch = todayState.changes;
  if (ch) filters.push({ id: "changes", label: ch.label || "Changes brAIn made",
                         count: ch.total || 0 });
  return filters;
}

// What each filter holds, said once above its rows, so the list explains
// itself rather than being a pile of titles under a word. It is the pane's
// ONE intro line: a paragraph under the heading said what History is and
// what Restore does, and this line said it again a few pixels lower.
const HIST_HINTS = {
  snoozed: "Put off for now — each comes back by itself on the date shown. Restore brings it back now.",
  ignored: "Things you told brAIn aren't a problem. It won't raise them again unless you restore them; Delete clears the record, not your answer.",
  done: "Things you finished, or brAIn fixed or closed. Restore or Undo puts one back; Delete clears the record, not your answer.",
  aside: "Things brAIn looked at and decided weren't worth your time. Restore if you disagree.",
  changes: "Everything brAIn changed in the house, newest first. Undo puts one back; a change that can't be put back says why.",
};

function histRowsShown() {
  const data = todayState.history;
  if (!data) return [];
  const rows = todayState.histFilter === "changes"
    ? ((todayState.changes || {}).rows || [])
    : (data.rows || {})[todayState.histFilter] || [];
  const q = (todayState.histQuery || "").trim().toLowerCase();
  if (!q) return rows;
  const words = q.split(/\s+/).filter(Boolean);
  const hit = (r) => {
    const hay = `${r.title || ""} ${r.meta || ""} ${r.where || ""} ${r.said || ""}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  };
  // A folded row ("Updates you ignored") is searched by what it holds, and
  // shows only the ones that match.
  return rows.map((r) => {
    if (!r.members) return hit(r) ? r : null;
    const members = r.members.filter(hit);
    return members.length ? { ...r, members } : null;
  }).filter(Boolean);
}

// Every row a Delete would clear: a folded row is the rows it holds.
function histLeaves(rows) {
  return rows.flatMap((r) => r.members || [r]);
}

function renderHistory() {
  const chips = $("#histFilters");
  const list = $("#histList");
  if (!chips || !list) return;
  const data = todayState.history;
  chips.textContent = "";
  list.textContent = "";
  const hint = $("#histHint");
  const clearBtn = $("#histClear");
  if (!data || data.error) {
    if (clearBtn) clearBtn.hidden = true;
    if (!data) {
      list.appendChild(el("p", "empty-line", "Loading…"));
      return;
    }
    // The read failed or never answered: say so, with the one way on.
    const line = el("p", "empty-line", "Couldn't load your history.");
    const again = qButton("Try again", false);
    again.type = "button";
    again.addEventListener("click", () => {
      todayState.history = null;
      renderHistory();
      refreshHistory().then(renderHistory);
    });
    line.appendChild(again);
    list.appendChild(line);
    return;
  }
  // Land on the first filter that holds something, rather than an empty
  // one, until somebody picks.
  const filters = histFilters();
  if (!todayState.histPicked) {
    const first = filters.find((f) => f.count > 0);
    if (first) todayState.histFilter = first.id;
  }
  // The decisions are the filters. The log of what brAIn changed is a count
  // in the thousands on a long-running house and is not a decision: it has
  // its own line under them.
  const logBox = $("#histChanges");
  if (logBox) {
    logBox.textContent = "";
    const log = filters.find((f) => f.id === "changes");
    logBox.hidden = !log;
    if (log) {
      const on = todayState.histFilter === "changes";
      // What the page behind it shows, not how long the log has grown: a
      // running house's count is in the thousands and says nothing (#1300).
      const open = el("button", "btn-tertiary histlogbtn", on
        ? "\u2039 Back to what you decided"
        : `${log.label} \u203a`);
      open.type = "button";
      open.setAttribute("aria-pressed", on ? "true" : "false");
      open.addEventListener("click", () => {
        todayState.histFilter = on
          ? ((filters.find((f) => f.id !== "changes" && f.count > 0)
              || filters.find((f) => f.id !== "changes") || {}).id || "snoozed")
          : "changes";
        todayState.histPicked = true;
        renderHistory();
      });
      logBox.appendChild(open);
      if (on) logBox.appendChild(undoableToggle());
    }
  }
  // A filter holding nothing is not offered as a choice (#1463): an
  // emptied one in front says "Nothing here." under the others.
  filters.filter((f) => f.id !== "changes" && f.count > 0).forEach((f) => {
    const on = todayState.histFilter === f.id;
    const b = el("button", "pill" + (on ? " active" : ""));
    b.type = "button";
    b.appendChild(el("span", null, f.label));
    b.appendChild(el("span", "pillcount", String(f.count)));
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", on ? "true" : "false");
    b.dataset.filter = f.id;
    b.addEventListener("click", () => {
      todayState.histFilter = f.id;
      todayState.histPicked = true;
      renderHistory();
    });
    chips.appendChild(b);
  });
  if (hint) hint.textContent = HIST_HINTS[todayState.histFilter] || "";
  const rows = histRowsShown();
  const deletable = histLeaves(rows).filter((r) => r.deletable);
  if (clearBtn) {
    clearBtn.hidden = !deletable.length;
    clearBtn.textContent = todayState.histQuery
      ? `Delete ${deletable.length} shown` : `Delete all ${deletable.length}`;
  }
  if (!rows.length) {
    const empty = el("div", "emptystate");
    empty.appendChild(el("div", "emptyico", "✓"));
    empty.appendChild(el("p", null, todayState.histQuery
      ? "Nothing here matches."
      : todayState.histFilter === "changes" && todayState.histUndoable
        ? "Nothing here can be put back." : "Nothing here."));
    list.appendChild(empty);
    return;
  }
  rows.forEach((r) => list.appendChild(r.members ? makeHistoryFold(r) : makeHistoryRow(r)));
  const ch = todayState.changes;
  if (todayState.histFilter === "changes" && ch && ch.more && !todayState.histQuery) {
    const older = qButton("Show older", false);
    older.classList.add("histmore");
    older.addEventListener("click", async () => {
      older.disabled = true;
      const last = (ch.rows || [])[ch.rows.length - 1];
      try {
        const next = await api(changesUrl(last ? last.at : 0));
        ch.rows = (ch.rows || []).concat(next.rows || []);
        ch.more = !!next.more;
        renderHistory();
      } catch (e) {
        toast(e.message || "that didn't work");
        older.disabled = false;
      }
    });
    list.appendChild(older);
  }
}

// Asked of the server, because the changes that can be put back may be
// pages below the newest.
function undoableToggle() {
  const on = !!todayState.histUndoable;
  const b = el("button", "pill" + (on ? " active" : ""), "Can be undone");
  b.type = "button";
  b.setAttribute("aria-pressed", on ? "true" : "false");
  b.addEventListener("click", async () => {
    b.disabled = true;
    todayState.histUndoable = !on;
    try {
      todayState.changes = await api(changesUrl(), { timeout: LOAD_TIMEOUT_MS });
    } catch (e) {
      todayState.histUndoable = on;
      toast(e.message || "that didn't work");
    }
    renderHistory();
  });
  return b;
}

async function deleteHistory(rows, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    todayState.history = await api("api/history/clear", {
      method: "POST",
      body: JSON.stringify({ items: rows.map((r) => ({ id: r.id, at: r.at || 0 })) }),
    });
    renderHistory();
    toast(rows.length === 1 ? "Deleted from history" : `Deleted ${rows.length} from history`);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

const HIST_ICONS = { snoozed: "◷", ignored: "⊘", done: "✓", aside: "↘", changes: "↺" };

// A change's line under its title: when, and where it came from.
function changeMeta(r) {
  return [agoWords(r.at), r.where].filter(Boolean).join(" · ");
}

function makeHistoryRow(r) {
  const row = el("div", "histrow");
  row.dataset.filter = todayState.histFilter;
  row.appendChild(el("span", "histico", HIST_ICONS[todayState.histFilter] || "•"));
  const text = el("div", "histtext");
  const title = el("span", "histtitle", prettyText(r.title));
  text.appendChild(r.own ? ownWords(title) : title);
  text.appendChild(el("span", "item-state", r.meta || (r.kind ? changeMeta(r) : "")));
  if (r.said) text.appendChild(el("span", "item-state", r.said));
  row.appendChild(text);
  const actions = el("div", "histactions");
  if (r.kind && !r.press) {
    // A change that cannot be put back says why, in place of the button.
    actions.appendChild(el("p", "histreason", r.reason || "This can't be put back."));
    row.appendChild(actions);
    return row;
  }
  const press = r.press || {};
  const btn = qButton(press.label || "Restore", false);
  const btns = [btn];
  btn.addEventListener("click", async () => {
    const confirmText = (press.steps || []).map((s) => s.confirm).find(Boolean);
    if (confirmText && !window.confirm(confirmText)) return;
    btns.forEach((b) => { b.disabled = true; });
    try {
      let said = "";
      for (const step of press.steps || []) {
        const out = await api(step.route.replace(/^\//, ""), {
          method: "POST",
          ...(step.body && Object.keys(step.body).length
            ? { body: JSON.stringify(step.body) } : {}),
        });
        if (out && typeof out.text === "string") said = out.text;
      }
      todoUi.gone = {};
      await Promise.all([refreshToday(), refreshHistory()]);
      renderFindings();
      renderHistory();
      toast(said ? said.split("\n")[0] : press.label === "Undo" ? "Put back" : "Restored");
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  actions.appendChild(btn);
  if (r.deletable) {
    const del = el("button", "btn icon histdel");
    del.type = "button";
    del.setAttribute("aria-label", "Delete from history");
    tip(del, "Delete from history — your answer stands");
    del.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';
    btns.push(del);
    del.addEventListener("click", () => deleteHistory([r], btns));
    actions.appendChild(del);
  }
  row.appendChild(actions);
  return row;
}

// Rows of one kind that come in numbers ("Updates you ignored (42)",
// `today.FOLDS`), as one closed row that opens on its own rows, each with
// its Restore and Delete (#1300).
function makeHistoryFold(r) {
  const fold = el("details", "histfold");
  if (todayState.histQuery) fold.open = true;
  const head = el("summary", "histrow histfoldhead");
  head.dataset.filter = todayState.histFilter;
  head.appendChild(el("span", "histico", HIST_ICONS[todayState.histFilter] || "•"));
  const text = el("div", "histtext");
  text.appendChild(el("span", "histtitle", r.title));
  if (r.meta) text.appendChild(el("span", "item-state", r.meta));
  head.appendChild(text);
  head.appendChild(el("span", "histfoldchev"));
  fold.appendChild(head);
  const body = el("div", "histfoldbody");
  r.members.forEach((m) => body.appendChild(makeHistoryRow(m)));
  fold.appendChild(body);
  return fold;
}

(function wireHistory() {
  const search = $("#histSearch");
  if (search) {
    search.addEventListener("input", () => {
      todayState.histQuery = search.value;
      renderHistory();
    });
  }
  const clearBtn = $("#histClear");
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      const rows = histLeaves(histRowsShown()).filter((r) => r.deletable);
      if (!rows.length) return;
      if (!window.confirm(`Delete ${rows.length} item${rows.length === 1 ? "" : "s"} `
        + "from history?\n\nYour answers stand — brAIn won't raise them again. "
        + "This only clears the record.")) return;
      deleteHistory(rows, [clearBtn]);
    });
  }
})();

