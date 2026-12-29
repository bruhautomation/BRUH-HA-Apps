// ===================================================================== Today
// docs/design/ui-redesign-2026-10.md, "The first screen". One screen for
// deciding: a safety banner only while something is urgent, the status
// line, the queue, To Do and the History drawer. Every finding,
// question, suggestion, name tidy and assessed update is the SAME card —
// a meta line with one status chip, a title, at most three lines of body,
// the fix in two, one Details disclosure and one row of presses — because
// a queue whose cards are five different shapes is a queue somebody has
// to learn five times. The presses on a case are still the server's
// (`answers.py`); this file lays them out and holds no table of what a
// verb does.

const CHIP_WORDS = {
  urgent: "Urgent", problem: "Problem", tidy: "Tidy-up", suggestion: "Suggestion",
  question: "Question" };

const todayState = {
  groupOpen: {},           // a group somebody closed (or opened again) this visit
  extras: { tidy: null, updates: [] },  // /api/today: the cards no store owns
  history: null,           // /api/history, fetched when the drawer opens
  histFilter: "snoozed",
  histBusy: false,
  ticked: null,            // tidy rows ticked on the card (null: all of them)
  briefOpen: false,
};

// The row a person reads on a card (#2365): ONE answer, at most two plainly
// different ways to decline or put it off, and the ⋯ for every other press,
// in the same words at every width. A problem used to show Go ahead,
// Respond, Check again, Dismiss, Snooze, Ignore and the ⋯, and a question
// Yes, Respond, No, Snooze, Dismiss — five ways to say "not this" that
// read alike. Decided by each press's verb (the server's wire ids),
// never its words; the routes do not move, only where a press sits.
const POSTPONE_VERBS = ["not_now"];
// In the order one is chosen: the correction first (it is the one that
// teaches), then the softer ways to close a card.
const DECLINE_VERBS = ["wrong", "no", "decline", "drop", "not_applicable", "dismiss"];
// The ⋯'s order: how a household usually ends a card (Done, To Do) first,
// then any other answer, Respond, Check again, the quiet closes, Ask.
const MENU_RANK = { done: 0, complete: 0, ack: 0, todo: 1, respond: 3, recheck: 4,
  not_now: 5, not_applicable: 6, dismiss: 6, wrong: 6, no: 6, decline: 6, drop: 6,
  discuss: 7 };
const menuRank = (verb) => (verb in MENU_RANK ? MENU_RANK[verb] : 2);

// Splits a card's answers into the row and the ⋯: `{shown, hidden}`, each
// in the server's order. The lead is the press marked primary, or the first
// that is neither a decline nor a postpone; then the first postpone and the
// first decline (two declines where nothing postpones). A press that carries
// the person's own words (`answers.one_press`) stands on the row beside them
// and takes nobody's place.
function splitAnswers(answers) {
  const list = (answers || []).filter((a) => !a.words);
  const soft = (a) => POSTPONE_VERBS.includes(a.verb) || DECLINE_VERBS.includes(a.verb);
  const lead = list.find((a) => a.primary) || list.find((a) => !soft(a)) || null;
  const keep = new Set(lead ? [lead] : []);
  const postpone = list.find((a) => !keep.has(a) && POSTPONE_VERBS.includes(a.verb));
  if (postpone) keep.add(postpone);
  for (const verb of DECLINE_VERBS) {
    if (keep.size >= (lead ? 3 : 2)) break;
    const a = list.find((x) => !keep.has(x) && x.verb === verb);
    if (a) keep.add(a);
  }
  return { shown: (answers || []).filter((a) => a.words || keep.has(a)),
    hidden: list.filter((a) => !keep.has(a)) };
}

// "9 min ago", the status line's own words (`brain_status.ago`), worked out
// here against the viewer's clock so the line moves between polls.
function agoWords(epoch) {
  const s = Math.max(0, Date.now() / 1000 - (Number(epoch) || 0));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return `${d} day${d === 1 ? "" : "s"} ago`;
}

// "Wed" inside a week, "12 Oct" past it — a snooze's own words.
function untilWords(epoch) {
  const secs = (Number(epoch) || 0) - Date.now() / 1000;
  const d = new Date(epoch * 1000);
  if (secs < 6 * 86400) return WEEKDAY_WORDS[d.getDay()];
  return shortDate(epoch);
}

// ---- the card --------------------------------------------------------------

function statusChip(kind) {
  const known = Object.prototype.hasOwnProperty.call(CHIP_WORDS, kind);
  const chip = el("span", "chip-status", CHIP_WORDS[known ? kind : "problem"]);
  chip.dataset.kind = known ? kind : "problem";
  return chip;
}

// The shell every card on Today is built from. `meta` is plain text after
// the chip — an item's state is words, never a second chip.
function qCard({ id, chip, meta, title, body, counted = true, who = null }) {
  const card = el("article", "card-x qcard");
  if (id) card.dataset.caseId = id;
  card.dataset.chip = CHIP_WORDS[chip] ? chip : "problem";
  if (counted) card.dataset.counted = "1";
  const line = el("div", "meta");
  line.appendChild(statusChip(chip));
  (meta || []).filter(Boolean).forEach((t) => line.appendChild(el("span", "item-state", t)));
  card.appendChild(line);
  card.appendChild(el("h3", "card-title", prettyText(title || "")));
  const whoLine = qWho(who);
  if (whoLine) card.appendChild(whoLine);
  if (body) card.appendChild(el("p", "card-body", prettyText(body)));
  return card;
}

// A row about several things names only what fits in its sentence; the
// count line says how many, and Show all opens every one by the name a
// person reads (`cases._item_list`, #437). Open/closed survives a repaint.
const itemsOpen = new Set();
function caseItemsNodes(row) {
  const devices = row.devices || [];
  const out = devices.length ? row.left_out || [] : [];
  const labels = devices.length ? devices.map((d) => d.name) : row.item_labels || [];
  if (labels.length + out.length < 2) return [];
  const line = el("p", "qitems");
  const noun = devices.length ? (labels.length === 1 ? "device" : "devices")
    : row.items_noun || "items";
  line.appendChild(el("span", null, `${labels.length} ${noun}`
    + (out.length ? `, ${out.length} left out` : "")));
  const btn = el("button", "btn-secondary qitemsbtn", "Show all");
  line.appendChild(btn);
  const list = el("ul", "qitemlist");
  if (devices.length) deviceRows(list, row, devices, out);
  else labels.forEach((t) => list.appendChild(el("li", null, prettyText(t))));
  const paint = () => {
    const open = itemsOpen.has(row.id);
    list.hidden = !open;
    btn.textContent = open ? "Hide" : "Show all";
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  };
  btn.addEventListener("click", () => {
    if (itemsOpen.has(row.id)) itemsOpen.delete(row.id); else itemsOpen.add(row.id);
    paint();
  });
  paint();
  return [line, list];
}

// Each device of a card about several, with "Leave this one out", and under
// them the ones left out, with the way back (#2900). A safety or protected
// device has no press (`leave_out.presses`), and the server refuses one.
function deviceRows(list, row, devices, out) {
  const press = (name, label, said, path, body) => {
    const li = el("li", "qitems");
    li.appendChild(el("span", null, said));
    if (label) {
      const btn = el("button", "btn-secondary qitemsbtn", label);
      btn.setAttribute("aria-label", `${label}: ${name}`);
      btn.addEventListener("click", () => leaveOutPress(
        list.querySelectorAll("button"), path, body));
      li.appendChild(btn);
    }
    list.appendChild(li);
  };
  devices.forEach((d) => press(d.name, d.can ? "Leave this one out" : "", d.name,
    `api/finding/${(row.origin || {}).key}/leave_out`, { entity: d.entity }));
  out.forEach((d) => press(d.name, "Bring back", `${d.name} (left out)`,
    `api/left_out/${d.id}/bring_back`, {}));
}

async function leaveOutPress(btns, path, body) {
  btns.forEach((b) => { b.disabled = true; });
  toast("Looking at the house again…");
  try {
    const data = await api(path, { method: "POST", body: JSON.stringify(body) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    toast(data.said, data.undo);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// Who acts, in one line straight under the title: "brAIn can fix this.",
// "This needs you." or "brAIn needs an answer." Decided on the server off
// the card's own primary press (`answers.who_acts`), so the line and the
// button under it cannot disagree — the owner's "it's kind of unclear when
// I need to do something vs it". A card with no press carries none, and
// neither does one whose line only says it waits on the person
// (`answers.restates_heading`): Needs you's heading and its section titles
// already say that, and three question cards each saying "brAIn needs an
// answer." under "Questions for you" was one sentence four times.
function qWho(who) {
  if (!who || !who.line || who.restates) return null;
  const p = el("p", "qwho", who.line);
  p.dataset.who = who.who || "";
  return p;
}

// "Fix", then what to do, whole: the step is what a person agrees to, so it
// is never cut behind More (#1739). Who would do it is said by the primary
// button under it (Plan, Apply or Add to To Do), so the heading is one word.
function qFix(text) {
  const box = el("div", "qfix");
  box.appendChild(el("span", "qfixhead", "Fix"));
  box.appendChild(el("p", "qfixtext", prettyText(text)));
  return box;
}

// A card's body ends in an ellipsis past a few lines, so the cause must
// have a way to be read whole (1563). It is the card's one expander: its
// Details, whose summary reads "More" when the body above it is cut (found
// after layout, since a width decides what is cut), and opening it releases
// the clamp. A "More" beside a "Details" was two expanders for one card
// (#1866). Open stays open across a repaint, by the card's id. The Fix is
// never cut.
const cardsExpanded = new Set();
function qMoreRefresh(root) {
  (root || document).querySelectorAll(".qcard").forEach((card) => {
    const id = card.dataset.caseId || "";
    const box = card.querySelector(":scope > details.qdetails");
    if (!box) return;
    const summary = box.querySelector(":scope > summary");
    if (id && cardsExpanded.has(id)) box.open = true;
    if (!box.open) {
      const cut = [...card.querySelectorAll(":scope > .card-body")]
        .some((n) => n.scrollHeight > n.clientHeight + 1);
      if (summary) {
        summary.textContent = cut ? "More" : "Details";
        summary.classList.toggle("qcontinued", cut);
      }
    }
    if (box.dataset.kept) return;
    box.dataset.kept = "1";
    box.addEventListener("toggle", () => {
      if (!id) return;
      if (!box.open) { cardsExpanded.delete(id); return; }
      // Read here counts as an answer to the message about it.
      if (!cardsExpanded.has(id) && id.startsWith("f:")) {
        api(`api/case/${id}/opened`, { method: "POST" }).catch(() => {});
      }
      cardsExpanded.add(id);
    });
  });
}

function qDetails() {
  const box = el("details", "qdetails");
  box.appendChild(el("summary", null, "Details"));
  return box;
}

function qDetailLine(box, label, text) {
  if (!text) return;
  const p = el("p", "qdline");
  p.appendChild(el("span", "qdlabel", label));
  p.appendChild(el("span", null, prettyText(text)));
  box.appendChild(p);
}

function qButton(label, primary) {
  return el("button", primary ? "btn-primary" : "btn-secondary", label);
}

// The words for how sure, and how much it matters. Words and never a
// number: 0.62 and 0.68 are the same claim.
const CASE_STAKES = { high: "matters a lot", medium: "worth knowing", low: "minor" };
function caseConfidence(value) {
  if (typeof value !== "number") return "";
  if (value >= 0.8) return "confident";
  if (value >= 0.5) return "fairly sure";
  return "not sure";
}

// How soon to act, from what is at stake (`answers.act_tier`, #1327): the
// first words after the chip on every finding's card. Not on an Urgent
// card, whose chip already says it.
const ACT_WORDS = { today: "Act today", soon: "Soon", whenever: "When convenient" };
const ACT_RANK = { today: 0, soon: 1, whenever: 2 };
function actWords(row) {
  if (!row || row.urgent || row.chip === "urgent") return "";
  return ACT_WORDS[row.act] || "";
}

// Who says so and how it knows, as the server words it for every screen
// (`known_from.py`). Never the stored `source_title`: that names a rule.
function sourceName(row) {
  return (row && row.source_name) || "";
}

// What a finding costs the household, as one word (`importance.class_of`,
// #1691): Security, Safety, Feature or Cosmetic, first on the meta line.
const IMPORTANCE_WORDS = { security: "Security", safety: "Safety",
  feature: "Feature", cosmetic: "Cosmetic" };
const IMPORTANCE_RANK = { security: 0, safety: 1, feature: 2, cosmetic: 3 };
function importanceWord(row) {
  return IMPORTANCE_WORDS[(row || {}).importance] || "";
}

// The producer's name ("Automations sending an integration's action to
// another's device") is not on the face of a finding's card: as a line over
// the title it read as a rule-check ticket (#1739). It is the card's Source
// in Details.
function caseMeta(row) {
  const out = [];
  const weight = importanceWord(row);
  // "Feature" is nearly every card, and as a word on its own says nothing:
  // the line names what sets a card apart.
  if (weight && row.importance !== "feature") out.push(weight);
  const act = actWords(row);
  if (act) out.push(act);
  const fs = row.finding_status;
  if (fs === "planning") out.push("Planning");
  else if (fs === "planned") out.push("Plan ready");
  else if (fs === "fixing") out.push("Applying");
  else if (fs === "fixed") out.push(row.ended && row.ended.when
    ? `Applied ${shortDate(row.ended.when)}` : "Applied");
  if (row.waiting_look || row.unchecked) out.push("Unchecked");
  if (row.hold && row.hold.said) {
    // "Don't remind me" holds a check's card until its report changes
    // (#602): no date to give, so the meta says what it waits for and the
    // answer that asked for it.
    const said = String(row.hold.said);
    const short = said.length > 80
      ? said.slice(0, 80).replace(/\s+\S*$/, "") + "…" : said;
    out.push(`Muted until it changes: “${short}”`);
  } else if (row.snoozed_until && row.snoozed_until * 1000 > Date.now()) {
    out.push(`Snoozed until ${untilWords(row.snoozed_until)}`);
  }
  if (row.checked_at) {
    out.push("confirmed " + timeAgo(new Date(row.checked_at * 1000).toISOString()));
  }
  // A guess is about the day it was made, so the card says when that was.
  if (row.asked_at) out.push("asked " + agoWords(row.asked_at));
  return out;
}

// The plan a read-only run wrote, on the card that would carry it out.
// "What could go wrong" stays on the face of an Apply card — it is the
// other half of what somebody is consenting to — and a plan that is out of
// date or that brAIn will not carry out says so in one line.
function casePlanNode(row) {
  const plan = row.plan || {};
  const legacy = String(plan.ops_refused || "").startsWith(LEGACY_PLAN_MARK);
  if (row.finding_status === "planned" && legacy) {
    return el("p", "qplanline", "This plan is out of date.");
  }
  if (planRefused(plan)) {
    const box = el("div", "qplanline");
    box.appendChild(el("span", "qfixhead", "brAIn can't apply this"));
    if (plan.summary) box.appendChild(el("p", "qfixtext", prettyText(plan.summary)));
    return box;
  }
  if (row.finding_status !== "planned" && row.finding_status !== "planning") return null;
  const box = el("div", "qplan");
  box.appendChild(el("span", "qfixhead", "What Apply will change"));
  if (plan.summary) box.appendChild(el("p", "qfixtext", prettyText(plan.summary)));
  if ((plan.steps || []).length) {
    const list = el("ol", "findsteps");
    plan.steps.forEach((s) => list.appendChild(el("li", null, prettyText(s))));
    box.appendChild(list);
  }
  if (plan.risk) box.appendChild(el("p", "findrisk", `What could go wrong: ${plan.risk}`));
  return box;
}

// Everything that makes a claim checkable, behind one disclosure: where it
// came from, why, what was read, the full steps and diff of a plan, the
// entity's id, and any rows a run refused.
function caseDetailsBody(box, row) {
  qDetailLine(box, "Source", sourceName(row));
  if (row.detail && row.detail.length > 180) qDetailLine(box, "In full", row.detail);
  const why = [caseConfidence(row.confidence), CASE_STAKES[row.stakes] || ""]
    .filter(Boolean).join(" · ");
  qDetailLine(box, "Why", why);
  if (row.entity_id) {
    qDetailLine(box, "Entity", [row.entity_name, row.area].filter(Boolean).join(" · "));
    box.appendChild(el("code", "qdid", row.entity_id));
  }
  if ((row.evidence || []).length) {
    const list = el("ul", "caseevlist");
    row.evidence.slice(0, 6).forEach((item) => {
      const li = el("li", null);
      const name = el("span", "caseevent", prettyText(item.entity || ""));
      if (item.entity) name.title = item.entity;
      li.appendChild(name);
      li.appendChild(el("span", "caseevval", prettyText(item.value || "")));
      if (item.when) li.appendChild(el("span", "caseevwhen", stampWords(item.when)));
      list.appendChild(li);
    });
    qDetailLine(box, "What it read", " ");
    box.appendChild(list);
  }
  if ((row.actions || []).length) {
    const list = el("ul", "caseactlist");
    row.actions.slice(0, 6).forEach((act) => {
      const li = el("li", null);
      li.appendChild(el("span", "caseactlabel", prettyText(act.label || "")));
      li.appendChild(el("span", "caseactconsent",
        act.consent ? "would ask you first" : "brAIn can do this"));
      list.appendChild(li);
    });
    qDetailLine(box, "What could be done", " ");
    box.appendChild(list);
  }
  const plan = row.plan || {};
  if (plan.ops_refused && !String(plan.ops_refused).startsWith(LEGACY_PLAN_MARK)) {
    qDetailLine(box, "Not in the plan", plan.ops_refused);
  }
  if (plan.can_fix) planContract(box, { ...plan, ops_refused: "" });
  if (row.result) qDetailLine(box, "Last time brAIn looked", row.result);
  if ((row.changed || []).length) {
    const list = el("ul", "findchanged");
    row.changed.slice(0, 8).forEach((c) => list.appendChild(el("li", null, prettyText(c))));
    box.appendChild(list);
  }
  const seen = triageLine(caseTriageRow(row));
  if (seen) box.appendChild(seen);
  qTechnical(box, row.technical);
}

// The paths, tool names and codes a model wrote, taken out of the card's
// sentences and kept here, under Details, for whoever wants them (#563).
function qTechnical(box, items) {
  if (!(items || []).length) return;
  qDetailLine(box, "Technical details", " ");
  const list = el("ul", "qtechlist");
  items.slice(0, 8).forEach((t) => {
    const li = el("li", null);
    li.appendChild(el("code", "qdid", String(t)));
    list.appendChild(li);
  });
  box.appendChild(list);
}

// A case in the shape `triageLine` reads.
function caseTriageRow(row) {
  const look = (row.triage && row.triage.verdict) ? row.triage : (row.investigation
    ? { verdict: "elevated", reason: "", run_id: row.investigation.run_id }
    : null);
  return look ? { triage: look, text: row.claim } : { triage: {} };
}

// The line under a card whose run is in flight: nothing to press, and a
// card with no buttons and no sentence reads as dead.
function phaseLine(text) {
  const busy = el("div", "phase");
  busy.appendChild(el("span", "orbit"));
  busy.appendChild(el("span", null, text));
  return busy;
}

// The answers that are a "no" open the reason box. Ignore's is the one
// with a tick box: "Ignore all like this" mutes the rule that raised it,
// which is what "Stop raising these" used to be a separate press for.
const IGNORE_VERBS = new Set(["wrong", "decline", "drop", "no"]);

// A house-book question reads as a question (1586): no "House book:" lead on
// the title (the chip says Question and the meta says where it came from)
// and no account of what brAIn looked up first on a stored row (new rows are
// written without it), because that narration made it read as a fault.
const isBookRow = (r) => !!r && r.source === "house_book";
// A notice whose card says there is nothing to do: the server's situation on
// a case, and what that is read from on a row no case covers.
const isNotice = (r) => !!r && (r.situation ? r.situation === "acknowledge"
  : r.informational === true && r.status !== "fixed");
// Shown and in no count, because nothing waits on it (1586): the server's
// half is `cases._shown_only`.
const shownOnly = (r) => isBookRow(r) || isNotice(r);
function bookQuestionWords(r, title, body) {
  if (!isBookRow(r)) return { title, body };
  return {
    title: String(title || "").replace(/^House book:\s*/, ""),
    body: String(body || "").replace(/\s*brAIn looked in Home Assistant first:.*$/s, ""),
  };
}

// A Morph suggestion that only reorders: what it moves is the sentence above,
// and both orders are here with every item of each, never shortened.
function caseOrders(order) {
  if (!order || !(order.now || []).length || !(order.after || []).length) return null;
  const at = new Set(order.moved || []);
  const names = new Set([...at].map((i) => order.after[i]));
  const box = el("div", "qorders");
  [["Now", order.now, (n) => names.has(n)], ["After", order.after, (n, i) => at.has(i)]].forEach(([word, rows, moved]) => {
    const col = el("div");
    col.appendChild(el("span", "qfixhead", word));
    const list = el("ol");
    list.setAttribute("aria-label", word);
    rows.forEach((n, i) => list.appendChild(el("li", moved(n, i) ? "moved" : null, n)));
    col.appendChild(list);
    box.appendChild(col);
  });
  return box;
}

function makeCase(row) {
  const said = bookQuestionWords(row, row.claim, row.detail);
  // A fix brAIn already applied is headed by what changed, not by the
  // problem it ended, and its row is Done and Undo with Ask behind the ⋯:
  // read as a problem with Respond beside Undo, it looked like one still
  // open (#1821). Applied is the server's own reading (`answers.situation`
  // says "change" only for a fix it made): an informational note is filed
  // as `kind: change` too, and is "acknowledge", never "Fixed".
  const applied = row.situation === "change";
  const title = applied && !/^fixed\b/i.test(said.title || "")
    ? `Fixed: ${said.title}` : said.title;
  const card = qCard({
    id: row.id, chip: row.chip || (row.urgent ? "urgent" : "problem"),
    meta: caseMeta(row), title, body: said.body, who: row.who,
    counted: !shownOnly(row),
  });
  card.dataset.situation = row.situation || "";
  caseItemsNodes(row).forEach((n) => card.appendChild(n));
  const orders = caseOrders(row.order);
  if (orders) card.appendChild(orders);
  if ((row.checks || []).length) card.appendChild(verifyChecksNode(row));

  const plan = casePlanNode(row);
  const ran = row.finding_status === "fixed" || row.finding_status === "needs_you";
  const gap = row.situation === "gap";
  if (row.fix && !ran && !gap && !(plan && plan.classList.contains("qplan"))) {
    card.appendChild(qFix(row.fix));
  }
  if (plan) card.appendChild(plan);
  if (row.finding_status === "fixed") {
    // What Undo will put back, before anybody presses it: safety-critical,
    // so it is on the face of the card and not behind Details.
    card.appendChild(el("p", "qundoline", fixFootLine(row)));
  } else if (row.finding_status === "needs_you" && row.result) {
    card.appendChild(el("p", "qfixtext", prettyText(String(row.result).split("\n\n")[0])));
  }

  // The report this finding is also on, so the two are one story.
  const from = insightForCase(row);
  if (from) {
    card.appendChild(crossLink("From ", from.title || "a report",
      () => openInsightCard(from.id)));
  }

  const more = qDetails();
  caseDetailsBody(more, row);
  card.appendChild(more);

  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const answers = row.answers || [];
  if (!answers.length) {
    if (row.finding_status === "planning") {
      actions.appendChild(phaseLine("Working out what it would change — nothing is changing yet"));
    } else if (row.finding_status === "fixing") {
      actions.appendChild(phaseLine("Applying — this can take a few minutes"));
    }
  }
  const { shown, hidden } = splitAnswers(answers);
  shown.forEach((answer) => {
    if (gap && answer.verb === "answer") {
      card.appendChild(gapAnswerBox(row.id, answer.route, {
        hint: answer.ask, placeholder: answer.placeholder, prefill: answer.prefill,
        options: answer.options, done: answer.done }, btns));
      return;
    }
    const btn = qButton(answer.label, answer.primary);
    btn.dataset.verb = answer.verb;
    if (answer.words) btn.classList.add("qwords");
    btns.push(btn);
    actions.appendChild(btn);
    btn.addEventListener("click", () => answer.instruct
      ? instructThenFix(row, answer, btns)
      : answer.note
        ? askThenRun(row, answer, btns)
        // `words`: the reason is what they already wrote on this card.
        : runAnswer(row, answer, btns, answer.words));
  });
  card.appendChild(actions);
  const respond = !gap && !applied ? addRespond(card, row.id, row.thread, btns) : null;
  const menu = caseOverflow(row, btns, hidden, respond);
  if (menu) { btns.push(menu); actions.appendChild(menu); }
  if (applied) {
    // No Respond on an applied fix, but what was already said stays read.
    const said = respondThread(row.thread);
    if (said) card.appendChild(said);
  }
  return card;
}

// *Updates to check* (#1944): one line per change a recent update made
// because the owner asked, each with the one thing to try and its own
// answer. An answered line says who answered and what was found — the
// owner, or brAIn's own check when they asked it to check (#1948) — with
// Undo, which opens the line again.
function verifyChecksNode(row) {
  const list = el("ol", "qchecks");
  const key = (row.origin || {}).key;
  row.checks.forEach((c) => {
    const li = el("li", "qcheck");
    li.dataset.line = c.id;
    li.appendChild(el("p", "qcheckchange", c.change));
    if (c.try) {
      li.appendChild(el("p", "qchecktry",
        `Try this: ${c.try[0].toLowerCase()}${c.try.slice(1)}`));
    }
    const acts = el("div", "qcheckacts");
    li.appendChild(acts);
    if (!c.answer) {
      acts.appendChild(el("span", "qcheckask", "Works now?"));
      const yes = qButton("Yes", false);
      const no = qButton("No", false);
      acts.append(yes, no);
      yes.addEventListener("click", () => checkLine(key, c.id, true, "", [yes, no]));
      no.addEventListener("click", () => openNoteForm(li, acts,
        (text, formBtns) => checkLine(key, c.id, false, text, [yes, no, ...formBtns]), {
          hint: "What still happens? (optional)",
          placeholder: "It still does what it did before.", send: "No" }));
    } else {
      const who = c.by === "brain" ? "brAIn checked" : "You said";
      const what = c.answer === "held" ? "it works now." : "it still does not work.";
      const line = el("p", "qcheckanswer", `${who}: ${what}`
        + (c.note ? " " : ""));
      if (c.note) line.appendChild(ownWords(el("span", null, c.note)));
      line.dataset.answer = c.answer;
      acts.appendChild(line);
      const undo = qButton("Undo", false);
      acts.appendChild(undo);
      undo.addEventListener("click", () => checkLineUndo(key, c.id, [undo]));
    }
    list.appendChild(li);
  });
  return list;
}

async function checkLine(key, line, fixed, note, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${key}/check`, {
      method: "POST", body: JSON.stringify({ line, fixed, note }) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    toast(data.said || "Noted", data.undo);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

async function checkLineUndo(key, line, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${key}/check/undo`, {
      method: "POST", body: JSON.stringify({ line }) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    toast(data.said || "Taken back");
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ---- Respond: one line to brAIn under a card ---------------------------
//
// "These buttons don't cover what needs to happen here … maybe the button
// is like Respond and I just type one quick instruction or response to
// brAIn and it either does that to fix it, write it to memory, or
// whatever" — the owner. Respond is the FIRST button in a card's answer
// row, and the box it opens sits under the row: "I don't think I want the
// enter text box all the time. The first button should be Respond, clicking
// that opens the text box." What is typed goes to `/api/case/<id>/respond`,
// which reads it the way Morph's reply line is read (`server._morph_reply`):
// a fix is PLANNED with the words as the change (Apply is still its own
// press), "it's off on purpose, remember that" ends the card as Wrong with
// the reason, done, To Do, snooze, or an answer in words. The answer is a
// held task on the server, so the card polls; what brAIn said is the toast,
// with Undo when an ending was taken, and the last turns stay on the card.
// What is typed survives a repaint of Today and the box closing
// (`respondDrafts`, per case id, in memory), an open box stays open through
// a repaint (`respondOpen`), and a reply still being answered keeps its
// line through one (`respondPending`).
const respondDrafts = {};
const respondPending = {};
const respondOpen = {};
const RESPOND_POLL_MS = 1500;
const RESPOND_WAIT_MS = 5 * 60 * 1000;

function respondThread(thread) {
  const all = (thread || []).filter((t) => t && t.text);
  // The last thing said and its answer, with every reply since brAIn last
  // read one: together they are the reason the card offers (`answers.unread_reply`).
  const read = all.map((t) => t.who === "brain" && !t.unread).lastIndexOf(true);
  // A reply left unanswered stays, with its notice, until it is read again.
  const left = new Set(all.filter((t) => t.unread && t.ref).map((t) => t.ref));
  const turns = all.filter((t, i) => i >= all.length - 2 || (i > read && t.who === "you")
    || left.has(t.ref));
  if (!turns.length) return null;
  const box = el("div", "qthread");
  turns.forEach((t) => {
    const p = el("p", "qturn" + (t.who === "brain" ? " brain" : " you"));
    p.appendChild(el("span", "qturnwho", t.who === "brain" ? "brAIn" : "You"));
    p.appendChild(t.who === "brain" ? el("span", null, prettyText(t.text))
      : ownWords(el("span", null, t.text)));
    box.appendChild(p);
    // Never waiting and not answered: Try again, under the words it sends.
    if (t.unread && !t.waiting) {
      const again = box.appendChild(qButton("Try again", false));
      again.classList.add("qagain");
      again.dataset.ref = t.ref || "";
    }
  });
  return box;
}

function addRespond(card, id, thread, btns) {
  if (!id) return;
  // What was said is read before the presses that answer it (#1990): a
  // reply under the buttons was a reply read after deciding.
  const said = respondThread(thread);
  if (said) {
    if (btns && btns.actions && btns.actions.parentNode === card) card.insertBefore(said, btns.actions);
    else card.appendChild(said);
  }
  const form = el("form", "qrespond");
  form.dataset.caseId = id;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "qrespondin";
  input.maxLength = 500;
  input.placeholder = "A fix, a reason, a question";
  input.setAttribute("aria-label", "Respond to brAIn about this");
  input.setAttribute("enterkeyhint", "send");
  input.value = respondDrafts[id] || "";
  const send = el("button", "btn-secondary qrespondgo", "Send");
  send.type = "submit";
  const empty = () => !input.value.trim();
  send.disabled = empty() || !!respondPending[id];
  input.disabled = !!respondPending[id];
  form.append(input, send);
  card.appendChild(form);
  if (respondPending[id]) form.appendChild(phaseLine("brAIn is reading that…"));
  else if (said && thread[thread.length - 1].who === "you") {
    // Sent from another screen: a reply nobody reads any more has a turn
    // of brAIn's after it that says so.
    said.appendChild(phaseLine("brAIn is reading that…"));
  }

  (said ? said.querySelectorAll(".qagain") : []).forEach((again) => {
    again.disabled = !!respondPending[id];
    if (btns) btns.push(again);
    again.addEventListener("click", () => respondAgain(id, again.dataset.ref, form, btns || [again]));
  });

  // The press that opens it is Respond in the card's ⋯ (#2365): the row
  // carries one answer and the ways to say no; this returns that press.
  const formId = `qrespond-${String(id).replace(/[^A-Za-z0-9_-]/g, "_")}`;
  form.id = formId;
  const show = (on, focus) => {
    const visible = on || !!respondPending[id];
    form.hidden = !visible;
    if (on) respondOpen[id] = true; else delete respondOpen[id];
    if (on && focus) input.focus();
  };
  show(!!respondOpen[id], false);
  form.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !respondPending[id]) {
      ev.preventDefault();
      show(false);
    }
  });
  input.addEventListener("input", () => {
    respondDrafts[id] = input.value;
    send.disabled = empty();
  });
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (!empty() && !respondPending[id]) sendRespond(id, input.value.trim(), form, btns);
  });
  return () => show(form.hidden, true);
}

async function sendRespond(id, text, form, btns) {
  const all = (btns || []).concat([...form.querySelectorAll("input, button")]);
  all.forEach((b) => { b.disabled = true; });
  try {
    await api(`api/case/${encodeURIComponent(id)}/respond`, {
      method: "POST", body: JSON.stringify({ text }) });
  } catch (e) {
    toast(e.message || "brAIn could not take that just now");
    all.forEach((b) => { b.disabled = false; });
    return;
  }
  delete respondDrafts[id];
  delete respondOpen[id];
  await waitForAnswer(id, form);
}

// Try again, under a reply brAIn stopped before answering: the words on the
// card are sent once more, and nobody types them again (`areas/kept_replies`).
async function respondAgain(id, ref, form, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    await api(`api/case/${encodeURIComponent(id)}/respond/again`, {
      method: "POST", body: JSON.stringify({ ref }) });
  } catch (e) {
    toast(e.message || "brAIn could not take that just now");
    btns.forEach((b) => { b.disabled = false; });
    refreshToday().then(renderFindings).catch(() => {});
    return;
  }
  await waitForAnswer(id, form);
}

async function waitForAnswer(id, form) {
  respondPending[id] = Date.now();
  form.hidden = false;
  form.querySelectorAll("input, button").forEach((b) => { b.disabled = true; });
  form.appendChild(phaseLine("brAIn is reading that…"));
  let result = null;
  while (Date.now() - respondPending[id] < RESPOND_WAIT_MS) {
    await new Promise((r) => setTimeout(r, RESPOND_POLL_MS));
    try {
      result = await api(`api/case/${encodeURIComponent(id)}/respond`);
    } catch (e) {
      result = null;
    }
    if (result && result.state !== "running") break;
  }
  delete respondPending[id];
  await refreshToday();
  renderFindings();
  if (!result || result.state === "running") {
    toast("brAIn is still working on that — the card will show its answer");
  } else {
    toast(result.say, result.undo || undefined);
    if ((result.routes || []).includes("case_ending")) {
      refreshStatus().catch(() => {}); fastPoll();
    }
  }
}

// ---- presses on a case -------------------------------------------------------

function syncFeed() {
  return refreshCases().then(() => {
    if (currentView === "findings") renderFindings();
  });
}

async function refreshCases() {
  try {
    takeCases(await api("api/cases"));
  } catch (e) {
    // Transient: the screen keeps what it last showed rather than blanking.
  }
}

function takeCases(data) {
  if (!data) return;
  state.cases = data.cases || [];
  state.names = data.names || {};
  state.casesLoaded = true;
  updateFindBadge(data.open);
  renderIfChanged();
}

function absorbAnswer(data) {
  if (!data) return;
  if (Array.isArray(data.cases)) takeCases(data);
  if (Array.isArray(data.findings)) takeFindings(data);
}

// Everything a press can have moved, read together before the screen is
// painted: the queue, the findings it is derived from, To Do and the
// suggestions — a row moved by a press must not be drawn off a stale copy
// of the list it left.
async function refreshToday() {
  await Promise.all([refreshCases(), refreshFindings(), refreshTodo(),
                     refreshProposalData(), refreshTodayExtras()]);
}

// What the server did with a press that put the card off (an Ignore whose
// reason was only "for now"), or "" where it ended it.
function putOffWords(data) {
  if (data && data.held) return "Muted until something about it changes";
  return data && data.snoozed_until ? `Snoozed until ${untilWords(data.snoozed_until)}` : "";
}

async function runAnswer(row, answer, btns, note, ignoreAll, change, stopWatching,
                         stopRaising, notRoomAir) {
  const finding = caseAsFinding(row);
  if (answer.verb === "recheck" && finding) {
    return recheckFinding(finding, btns, btns.find((b) => b.dataset.verb === "recheck"));
  }
  if (answer.verb === "discuss" && finding) return discussFinding(finding, btns);
  btns.forEach((b) => { b.disabled = true; });
  try {
    // "Stop watching <it>" first: the rule is written against the report,
    // which the Ignore below takes off the list. A refusal stops the press
    // before anything is ended, so nothing is half done.
    let watched = "";
    if (stopWatching && finding) {
      const got = await api(`api/finding/${finding.ts}/stop_watching`, { method: "POST" });
      watched = ` — and brAIn has stopped watching ${got.name || "it"}`;
    } else if (stopRaising && finding) {
      // This rule about this thing, for good: written before the Ignore,
      // which then carries it instead of reading the note as "not now".
      await api(`api/finding/${finding.ts}/stop_raising`, {
        method: "POST", body: JSON.stringify({ note: note || "" }) });
    }
    // The thermometer's placement: written before the Ignore too, so the
    // Ignore's Undo takes it back with the report it was written under.
    if (notRoomAir && finding) {
      const got = await api(`api/finding/${finding.ts}/not_room_air`, { method: "POST" });
      watched += ` — and brAIn no longer reads ${got.name || "it"} as a room's air`;
    }
    const data = await api(answer.route.replace(/^\//, ""), {
      method: answer.method || "POST",
      // A Fix box sends the change and never a note, so at most one of
      // these is set.
      ...(change ? { body: JSON.stringify({ change }) } : {}),
      ...(note ? { body: JSON.stringify({ note }) } : {}),
    });
    absorbAnswer(data);
    // "Ignore all like this": the rule that raised it stops raising
    // anything, through the same route the mute always had.
    let muted = "";
    if (ignoreAll && row.source && row.mutable) {
      try {
        await api("api/findings/mute", {
          method: "POST",
          body: JSON.stringify({ source: row.source, ...(note ? { note } : {}) }) });
        muted = " — and everything like it";
      } catch (e) {
        muted = ` — but could not stop the rest: ${e.message}`;
      }
    }
    await refreshToday();
    renderFindings();
    toast(putOffWords(data)
          || ((data && data.said) || answer.done || answer.label) + muted + watched,
          data && data.undo);
    if (answer.verb === "fix" || answer.verb === "apply") {
      refreshStatus().catch(() => {}); fastPoll();
    }
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// What a card is about, by the house's name: the entity's, else "this".
function caseThingName(row) {
  return String(row.entity_name || "").trim() || "this";
}

function askThenRun(row, answer, btns) {
  const ignore = IGNORE_VERBS.has(answer.verb) && answer.verb !== "no";
  openNoteForm(btns.card, btns.actions,
    (text, formBtns, all, watch, pair, air) => runAnswer(row, answer, btns.concat(formBtns),
      text, all, undefined, watch, pair, air), {
      hint: answer.ask || (ignore ? "Why? (helps brAIn learn)"
        : answer.verb === "no" ? "Why not? (helps brAIn learn)" : "Optional."),
      placeholder: answer.placeholder || answer.prefill
        || "That sensor always reads on — it's not stuck.",
      send: answer.label,
      prefill: answer.prefill || "",
      check: ignore && answer.verb === "wrong" && row.mutable
        ? "Ignore all like this" : "",
      // Absent on safety, security and protected things (`watch_off`).
      pair: ignore && answer.verb === "wrong" && row.watch_off
        ? `Stop raising this about ${caseThingName(row)}` : "",
      watch: ignore && answer.verb === "wrong" && row.watch_off
        ? `Stop watching ${caseThingName(row)}: no check looks at it again` : "",
      // On a report that judged a room by one thermometer (`room_air_off`).
      air: ignore && answer.verb === "wrong" && row.room_air_off
        ? `${caseThingName(row)} doesn't measure the room's air: leave it out of room and heat checks` : "",
      chips: ignore ? answer.chips || [] : [],
    });
}

// Fix: a short box holding the card's own suggested change, by name, which
// the person may edit or replace. What they send rides to the plan route as
// `{change}` — the agreed change `_run_plan` drafts from — and the card then
// shows exactly what Apply will change. An empty box is a plain plan run.
function fixBoxOptions(answer, suggestion) {
  return {
    hint: answer.ask || "What should brAIn change? Edit its suggestion or write your own.",
    placeholder: answer.placeholder || `Turn the hall light off at ${fmtHour(23)} instead.`,
    send: "Fix",
    prefill: prettyText(suggestion || ""),
  };
}

function instructThenFix(row, answer, btns) {
  openNoteForm(btns.card, btns.actions,
    (change, formBtns) => runAnswer(row, answer, btns.concat(formBtns), "", false, change),
    fixBoxOptions(answer, answer.prefill || row.fix));
}

// "Report to brAIn": a card or a reply that says brAIn cannot do
// something, filed in one press through the development loop's own "What
// do you want to fix?" box (`/api/devloop/look`) — the same run, the same
// issue, the same caps. Offered only while the loop is on (`devloop` on
// /api/status), and only where the words say brAIn could not: offered on
// every card it would be a press beside every decision that most cards are
// not about, and the owner's ask was for the "can't do" ones.
const CANT_RE = /\b(?:can(?:'|\u2019)?t|cannot|can not|unable to|not able to|isn(?:'|\u2019)?t able to)\b/i;

function devloopOn() {
  return !!(state.status && state.status.devloop);
}

function saysBrainCannot(...texts) {
  return texts.some((t) => CANT_RE.test(String(t || "")));
}

async function reportToBrain(title, text) {
  const topic = (`brAIn said it cannot do this: "${String(title || "").trim()}"`
    + (text ? ` — ${String(text).replace(/\s+/g, " ").trim()}` : "")).slice(0, 500);
  try {
    await api("api/devloop/look", { method: "POST", body: JSON.stringify({ topic }) });
    toast("Reported. The development loop files it when it is ready");
    return true;
  } catch (e) {
    let msg = e.message;
    try { msg = JSON.parse(msg).error || msg; } catch (_) { /* plain text */ }
    toast("Could not report it: " + msg);
    return false;
  }
}

function reportMenuItem(title, text) {
  return ["", "Report to brAIn", "File this as something brAIn should be able to "
    + "do. It goes to the development loop.", () => reportToBrain(title, text)];
}

// The ⋯: every press the row leaves out, as words with no glyph in front
// of them.
function caseOverflow(row, btns, hidden = [], respond = null) {
  // Every press the row does not show (`splitAnswers`), the server's own ⋯
  // (`answers.more`) and Respond, ordered so Done and To Do come first.
  // Nothing is cut: a press that is not on the row is here.
  const seen = new Set();
  const all = hidden.concat(row.more || []).filter((item) => {
    if (seen.has(item.verb)) return false;
    seen.add(item.verb);
    return true;
  });
  const ranked = all.map((item) => [menuRank(item.verb), item, () => runCaseOverflow(row, item, btns)]);
  if (respond) {
    ranked.push([menuRank("respond"), { label: "Respond",
      hint: "Tell brAIn a fix, a reason or a question about this card." }, respond]);
  }
  ranked.sort((a, b) => a[0] - b[0]);
  const items = ranked.map(([, item, fn]) => ["", item.label, item.hint || "", fn]);
  // A change brAIn made with service calls can have them put back, one
  // entity at a time — the before-state the chokepoint recorded.
  const f = caseAsFinding(row);
  if (f && row.finding_status === "fixed" && (row.fix_calls || 0) > 0) {
    items.push(["", "Restore", "Set what brAIn's service calls changed back to "
      + "how it was before. You press this; brAIn never does it on its own.",
      () => restoreCalls(f, btns)]);
  }
  const shown = items;
  if (devloopOn() && (planRefused(row.plan) || saysBrainCannot(
    row.claim, row.detail, row.fix, row.result, (row.plan || {}).reason))) {
    shown.push(reportMenuItem(row.claim, row.detail || row.result
      || (row.plan || {}).reason || ""));
  }
  return shown.length ? cardMenuButton(shown) : null;
}

async function runCaseOverflow(row, item, btns) {
  const finding = caseAsFinding(row);
  if (item.verb === "discuss" && finding) return discussFinding(finding, btns);
  if (item.verb === "recheck" && finding) return recheckFinding(finding, btns);
  if (item.instruct && btns.card && btns.actions) return instructThenFix(row, item, btns);
  // A press that opens the reason box on the row opens it from here too:
  // moving it into the ⋯ (`splitAnswers`) must not drop its box.
  if (item.note && btns.card && btns.actions) return askThenRun(row, item, btns);
  return runAnswer(row, item, btns, item.words);
}

async function restoreCalls(f, btns) {
  btns.forEach((x) => { x.disabled = true; });
  try {
    const data = await api(`api/finding/${f.ts}/restore`, { method: "POST" });
    takeFindings(data);
    await refreshToday();
    renderFindings();
    const back = (data.restored || []).filter((r) => r.restored).length;
    toast(`Restored ${back} of ${(data.restored || []).length}`);
  } catch (e) {
    toast("Could not restore them: " + e.message);
    btns.forEach((x) => { x.disabled = false; });
  }
}

function caseAsFinding(row) {
  const origin = row.origin || {};
  if (origin.store !== "findings") return null;
  return {
    ts: origin.key, text: row.claim, detail: row.detail, fix: row.fix,
    severity: row.severity, source: row.source,
    source_title: row.source_title, source_name: row.source_name,
    entity_id: row.entity_id, status: "open", triage: {},
  };
}

// Every entity id in a sentence, as the name a person knows it by. Ids
// the last checks pass never saw stay ids, which is honest.
function prettyText(text) {
  const names = state.names || {};
  return String(text || "").replace(/\b[a-z_]+\.[a-z0-9_]+\b/g, (id) =>
    (names[id] && names[id].name) ? names[id].name : id);
}

// A house-book gap question is answered in words, so the box and Send are
// on the card's face (report #166: "I can't actually answer it, there's no
// send"). Its Send was a button that opened a box, and on a row still
// waiting for a look there was no Send at all. What is typed survives a
// re-render of Today (`gapDrafts`), because a poll repaints the list.
const gapDrafts = {};

function gapAnswerBox(id, route, opts, btns) {
  const form = el("div", "findnote gapanswer");
  // What to type, from the question's own hint; what the house book is
  // is said once, over the questions (`bookNote`, #2496).
  form.appendChild(el("p", "findnotehint", opts.hint
    || "Reply in a few words with what you know. Never type a code or a password here."));
  const ta = document.createElement("textarea");
  ta.className = "findnotebox";
  ta.rows = 2;
  ta.maxLength = 400;
  ta.placeholder = opts.placeholder || "Behind the boiler, the red lever.";
  ta.setAttribute("aria-label", "Your answer");
  // A draft somebody started wins; else what brAIn already holds for it,
  // to confirm or change.
  ta.value = gapDrafts[id] || opts.prefill || "";
  // The answers the question offers, each sent as it reads (a reason's
  // chips write into the box: these are the whole answer).
  const offered = (opts.options || []).map((words) => {
    const chip = el("button", "findnotechip", words);
    chip.type = "button";
    chip.addEventListener("click", () => answer(words));
    return chip;
  });
  if (offered.length) {
    const chips = el("div", "findnotechips");
    chips.setAttribute("role", "group");
    chips.setAttribute("aria-label", "Answers");
    chips.append(...offered);
    form.appendChild(chips);
  }
  form.appendChild(ta);
  const row = el("div", "findnoteactions");
  const send = el("button", "btn small primary", "Send");
  // Unlike the reason box, an answer IS required: "where is the stopcock"
  // with nothing typed is not an answer, and the route refuses one.
  const unanswered = () => !ta.value.trim();
  send.dataset.verb = "answer";
  send.disabled = unanswered();
  row.appendChild(send);
  form.appendChild(row);
  ta.addEventListener("input", () => {
    gapDrafts[id] = ta.value;
    send.disabled = unanswered();
  });
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); if (!send.disabled) send.click(); }
  });
  send.addEventListener("click", () => answer(ta.value.trim()));
  async function answer(note) {
    if (!note) return;
    const all = btns.concat(offered, [send]);
    all.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(route.replace(/^\//, ""), {
        method: "POST", body: JSON.stringify({ note }) });
      delete gapDrafts[id];
      absorbAnswer(data);
      await refreshToday();
      renderFindings();
      if (opts.after) await opts.after();
      toast(opts.done || "Filed into memory and the house book", data && data.undo);
    } catch (e) {
      toast(e.message || "that didn't work");
      all.forEach((b) => { b.disabled = false; });
      send.disabled = unanswered();
      if (opts.after) opts.after();
    }
  }
  return form;
}

// ---- cards no case covers --------------------------------------------------

// A finding the case list does not cover — a row still waiting for a first
// look, or every row when the list could not be built. Shown as the same
// card with the three presses every finding has, because "I could not
// build the queue" must never render a house with problems as a house
// with none.
// The words of the answer box under a question brAIn asked (the server's
// own, `answers.answers` for an `asked` row, when a case covers it).
const ASKED_ANSWER = {
  hint: "Your answer goes into memory exactly as you write it — never type "
    + "a code or a password here.",
  placeholder: "The dog goes out then.",
  done: "Filed into memory",
};

// A house-book question's box off its own typed hint and prefill, the
// way the server words it for a case (`answers.book_step`, #2496).
function bookAnswer(f) {
  const hint = String(f.answer_hint || "");
  if (!hint) return { prefill: f.answer_prefill || "" };
  return { hint: `Reply with ${hint}. Never type a code or a password here.`,
    placeholder: hint[0].toUpperCase() + hint.slice(1), prefill: f.answer_prefill || "" };
}

function makeLooseFinding(f) {
  // A house-book gap is a question, never a Tidy-up (#502).
  // So is a question brAIn asked about the house (`findings_store.as_asked`).
  const asked = f.asked === true && f.kind === "question";
  const card = qCard({
    id: `f:${f.ts}`, chip: f.source === "house_book" ? "question" : asked ? "question"
      : f.severity === "critical" ? "urgent"
      : isNotice(f) || (f.severity === "info" && !looseAtStake(f)) ? "tidy" : "problem",
    meta: [importanceWord(f), f.severity === "critical" ? "" : actWords(f), f.waiting_look || !(f.triage || {}).verdict
      || (f.triage || {}).verdict === "untriaged" ? "Unchecked" : ""],
    title: bookQuestionWords(f, f.text, f.detail).title,
    body: bookQuestionWords(f, f.text, f.detail).body, who: f.who,
    counted: !shownOnly(f),
  });
  const gap = f.source === "house_book" || asked;
  if (f.fix && !gap) card.appendChild(qFix(f.fix));
  const more = qDetails();
  qDetailLine(more, "Source", sourceName(f));
  if (f.entity_id) more.appendChild(el("code", "qdid", f.entity_id));
  const seen = triageLine(f);
  if (seen) more.appendChild(seen);
  qTechnical(more, f.technical);
  card.appendChild(more);
  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const press = (label, primary, fn) => {
    const b = qButton(label, primary);
    btns.push(b);
    actions.appendChild(b);
    b.addEventListener("click", fn);
  };
  if (gap) {
    // A house-book question an older release left waiting for a look is
    // still a question: the box, not the to-do list.
    card.insertBefore(gapAnswerBox(`f:${f.ts}`, asked
      ? `api/question/${f.ts}/answer` : `api/house_book/question/${f.ts}/answer`,
      asked ? { ...ASKED_ANSWER, options: f.answer_options } : bookAnswer(f), btns), more.nextSibling);
  } else {
    press("Add to To Do", true, () => looseAction(`api/finding/${f.ts}/todo`, null,
      "Added to To Do", btns));
    // Nobody read their reply: its words are the reason, in one press or, on
    // a serious card, already in Ignore's box (`answers.one_press`).
    if (f.one_press) {
      press("Ignore for that reason", false, () => ignore(f.unread_reply, btns));
      btns[btns.length - 1].classList.add("qwords");
    }
  }
  const secondary = [];
  if (String(f.source || "").startsWith("check:")) {
    secondary.push(["Check again", "Look again: the check runs for this row now.",
      (ev) => recheckFinding(f, btns, ev && ev.currentTarget)]);
  }
  secondary.push(["Dismiss", f.kind === "question"
    ? "Close this question without answering it. Nothing is recorded, and brAIn won't ask it again."
    : "Take the card away. It comes back only if it is seen again.",
    () => looseAction(`api/finding/${f.ts}`, null, "Dismissed", btns, "DELETE")]);
  press("Snooze", false, () => looseAction(`api/finding/${f.ts}/snooze`,
    { for: "week" }, "Snoozed", btns));
  const ignore = (note, pressed) => looseAction(`api/finding/${f.ts}/wrong`,
    note ? { note } : null, "Ignored — brAIn won't raise this again", pressed);
  const askWhy = () => openNoteForm(card, actions,
    (note, formBtns) => ignore(note, btns.concat(formBtns)), {
      hint: "Why? (helps brAIn learn)",
      placeholder: "That sensor always reads on — it's not stuck.",
      send: "Ignore",
      prefill: f.one_press ? "" : f.unread_reply || "",
      chips: f.reason_chips || [],
    });
  press("Ignore", false, askWhy);
  // The row is the answer and the ways to say no; the rest is the ⋯, at
  // every width (`splitAnswers`' rule, #2365).
  card.appendChild(actions);
  const respond = !gap ? addRespond(card, `f:${f.ts}`, f.thread, btns) : null;
  if (respond) secondary.unshift(["Respond", "Tell brAIn a fix, a reason or a question about this card.", respond]);
  const menu = cardMenuButton(secondary.map(([label, hint, fn]) => ["", label, hint, fn]));
  btns.push(menu);
  actions.appendChild(menu);
  return card;
}

function makeLooseQuestion(h) {
  const card = qCard({ id: `h:${h.ts}`, chip: "question",
    meta: ["A guess to confirm"], title: h.text || h.claim || "", body: h.why || "",
    who: h.who });
  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const yes = qButton("Yes", true);
  const no = qButton("No", false);
  // Closes the question and records no answer (`answers._dismiss_question`,
  // through the case route).
  const na = qButton("Dismiss", false);
  na.dataset.verb = "not_applicable";
  btns.push(yes, no, na);
  actions.append(yes, no, na);
  na.addEventListener("click", () => looseAction(`api/case/h:${h.ts}/not_applicable`,
    null, "Dismissed", btns));
  yes.addEventListener("click", () => looseAction(`api/hypothesis/${h.ts}/confirm`,
    null, "Filed into memory", btns));
  no.addEventListener("click", () => openNoteForm(card, actions, (note, formBtns) =>
    looseAction(`api/hypothesis/${h.ts}/reject`, note ? { note } : null, "Noted",
      btns.concat(formBtns)), {
    hint: "Why not? (helps brAIn learn)", placeholder: "", send: "No" }));
  card.appendChild(actions);
  return card;
}

async function looseAction(path, body, done, btns, method = "POST") {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(path, {
      method, ...(body ? { body: JSON.stringify(body) } : {}) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    // A Wrong says back what it understood, by the thing's name (#1479).
    toast(putOffWords(data) || (data && data.said) || done, data && data.undo);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ---- suggestions (the proposals store) --------------------------------------

async function refreshProposalData() {
  try {
    propState.data = await api("api/proposals");
  } catch (err) {
    propState.data = propState.data
      || { proposals: [], intents: [], counts: { open: 0 }, error: String(err) };
  }
}

async function refreshProposals() {
  await refreshProposalData();
  renderProposals();
}

// The proposals store has no tab of its own any more: its cards are in
// Today's queue, so a change to it repaints Today.
function renderProposals() {
  if (currentView === "findings") renderFindings();
}

function propSnoozed(row) {
  return (Number(row.snoozed_until) || 0) * 1000 > Date.now();
}

function makeSuggestion(row) {
  const trial = row.status === "trialling";
  const over = trial && propTrialOver(row);
  const meta = [];
  if (row.playbook) meta.push("Playbook");
  if (row.scene) meta.push("Scenes");
  if (row.edits) meta.push("Edits your rule");
  if (trial) meta.push(over ? "Trial over" : "On trial");
  const spoken = row.spoken && typeof row.spoken === "object" ? row.spoken : null;
  const replay = (row.playbook || row.scene) ? ""
    : (spoken && spoken.case ? spoken.case : propReplayLine(row));
  const card = qCard({ id: `p:${row.ts}`, chip: "suggestion", meta,
    title: row.title || "A suggestion", body: row.why || replay, who: row.who });
  if (trial) card.appendChild(el("p", "qfixtext", propTrialLine(row)));

  const more = qDetails();
  if (row.why && replay) qDetailLine(more, "Replay", replay);
  if (row.playbook) {
    const block = propPlaybookBlock(row);
    if (block) more.appendChild(block);
    if (row.playbook.no_trial) qDetailLine(more, "No trial", row.playbook.no_trial);
    more.appendChild(propRehearsal(row));
  }
  if (row.scene) {
    const block = propSceneBlock(row);
    if (block) more.appendChild(block);
    if (!row.config) qDetailLine(more, "Not offered", row.refused || "");
  }
  card.appendChild(more);

  if (propState.errorFor === row.ts) {
    const box = el("p", "qerror", propState.error);
    box.setAttribute("role", "alert");
    card.appendChild(box);
  }

  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const add = (b) => { btns.push(b); actions.appendChild(b); return b; };
  const busy = !!propState.busy;
  if (!row.scene || row.config) {
    const yes = add(qButton(propState.busy === row.ts && propState.busyVerb === "accept"
      ? "Applying…" : "Apply", true));
    yes.addEventListener("click", () => propAct(row.ts, "accept"));
  }
  const later = add(qButton("Snooze", false));
  later.addEventListener("click", async () => {
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(`api/case/p:${row.ts}/not_now`, { method: "POST" });
      await refreshProposalData();
      renderFindings();
      toast(data && data.snoozed_until
        ? `Snoozed until ${untilWords(data.snoozed_until)}` : "Snoozed");
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  const no = add(qButton("Ignore", false));
  no.addEventListener("click", () => openNoteForm(card, actions,
    (note) => propAct(row.ts, "decline", { note }), {
      hint: "Why? (helps brAIn learn)",
      placeholder: "We already turn that off by hand on purpose.",
      send: "Ignore",
    }));
  if (row.status === "proposed" && !row.playbook && !row.scene && !row.intent) {
    const menu = cardMenuButton([["", "Run", "Try it for a week first: replay it "
      + "over the days since and grade each firing against what you did. "
      + "Nothing is switched on.", () => propAct(row.ts, "trial")]]);
    add(menu);
  }
  btns.forEach((b) => { b.disabled = busy; });
  card.appendChild(actions);
  return card;
}

// A one-off sentence brAIn armed (or refused to). Not a decision — it is
// waiting on the house — so it is drawn as a card and counted by nothing.
function makeIntent(row) {
  const word = { armed: "Armed", fired: "It fired", refused: "Not armed" }[row.status]
    || row.status;
  const card = qCard({ id: `i:${row.ts}`, chip: "suggestion", counted: false,
    meta: [word, row.overdue ? "Waiting a fortnight" : ""],
    title: row.title || row.sentence || "A one-off", body: propIntentLine(row) });
  // Its name is the sentence somebody typed.
  ownWords(card.querySelector(".card-title"));
  const more = qDetails();
  if (row.sentence) qDetailLine(more, "You asked", `“${row.sentence}”`);
  if (row.plain) qDetailLine(more, "brAIn understood", row.plain);
  card.appendChild(more);
  if (propState.errorFor === row.ts) {
    const box = el("p", "qerror", propState.error);
    box.setAttribute("role", "alert");
    card.appendChild(box);
  }
  const actions = el("div", "card-actions");
  const refused = row.status === "refused";
  const go = qButton(refused ? "Done" : "Delete", row.status === "fired" || refused);
  go.disabled = !!propState.busy;
  go.addEventListener("click", () => {
    if (!refused && !window.confirm("Delete this automation from automations.yaml? "
      + "It is snapshotted first, and the toast can put it back.")) return;
    propRemoveIntent(row.ts, refused);
  });
  actions.appendChild(go);
  card.appendChild(actions);
  return card;
}

// ---- the two cards no store owns: a name tidy, an assessed update -----------

async function refreshTodayExtras() {
  try {
    todayState.extras = await api("api/today");
    todayState.extrasLoaded = true;
  } catch (e) {
    // Keep what we had: an empty extras list is "nothing to tidy", and a
    // fetch that failed is not that.
  }
}

const TIDY_KIND_WORDS = { name: "Rename", area: "Room", alias: "Alias" };

function tidyRowText(row) {
  const after = row.kind === "area" ? row.area_name : row.value;
  if (row.kind === "alias") return `${row.label}: also answer to “${after}”`;
  // A room row says WHICH thing moves: "no room → Garage" on its own is a
  // move with nothing named, which is how somebody ticks a row they could
  // not read.
  if (row.kind === "area") return `${row.label}: ${row.from_area || "no room"} → ${after}`;
  return `${row.label} → ${after}`;
}

// What the table holds, said in words: "Room 1." read as a fragment.
function tidyTitle(counts, total) {
  const kinds = Object.keys(counts);
  if (kinds.length === 1 && kinds[0] === "area") {
    return total === 1 ? "Put 1 thing in a room" : `Put ${total} things in rooms`;
  }
  if (kinds.length === 1 && kinds[0] === "name") {
    return total === 1 ? "Rename 1 thing" : `Rename ${total} things`;
  }
  if (kinds.length === 1 && kinds[0] === "alias") {
    return total === 1 ? "Add 1 voice alias" : `Add ${total} voice aliases`;
  }
  return `Tidy ${total} names and rooms`;
}

// "No, do this instead": the row's value changed in place. The server runs
// it through every rule the proposal itself had to pass, so a room that
// does not exist or a name something else already answers to is refused
// with the reason on the row.
function tidyEditRow(t, row, holder, onDone) {
  holder.textContent = "";
  const form = el("div", "qtidyedit");
  let input;
  if (row.kind === "area" && (t.areas || []).length) {
    input = document.createElement("select");
    input.className = "sel";
    (t.areas || []).forEach((a) => {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = a.name || a.id;
      if (a.id === row.value) o.selected = true;
      input.appendChild(o);
    });
  } else {
    input = document.createElement("input");
    input.type = "text";
    input.value = row.kind === "area" ? (row.area_name || "") : (row.value || "");
    input.placeholder = row.kind === "area" ? "Room name" : "What it should be called";
  }
  input.setAttribute("aria-label", `Instead of ${tidyRowText(row)}`);
  form.appendChild(input);
  const err = el("p", "qtidyerr");
  err.hidden = true;
  const save = qButton("Save", true);
  const cancel = qButton("Cancel", false);
  save.addEventListener("click", async () => {
    save.disabled = cancel.disabled = true;
    try {
      await api(`api/tidy/row/${row.id}`, {
        method: "POST", body: JSON.stringify({ value: input.value }) });
      await refreshToday();
      renderFindings();
      toast("Changed — Apply when you're ready");
    } catch (e) {
      err.textContent = e.message || "that didn't work";
      err.hidden = false;
      save.disabled = cancel.disabled = false;
    }
  });
  cancel.addEventListener("click", onDone);
  const btns = el("div", "card-actions");
  btns.appendChild(save);
  btns.appendChild(cancel);
  form.appendChild(btns);
  form.appendChild(err);
  holder.appendChild(form);
  input.focus();
}

function makeTidyCard(t) {
  const rows = t.rows || [];
  // The ticks belong to THIS table: a new run is a new key, and a set kept
  // from the last one ticks ids that now name different rows.
  if (!todayState.ticked || todayState.tickedKey !== t.key) {
    todayState.ticked = new Set(rows.map((r) => r.id));
    todayState.tickedKey = t.key;
  }
  const counts = {};
  rows.forEach((r) => { counts[r.kind] = (counts[r.kind] || 0) + 1; });
  const card = qCard({ id: t.key, chip: "tidy", meta: ["Change ready"],
    title: tidyTitle(counts, rows.length),
    body: "Change any you'd do differently, or untick it, under Details.", who: t.who });
  const reach = rows.filter((r) => (r.reach || []).length).length;
  if (reach) {
    card.appendChild(el("p", "qfixtext", reach === 1
      ? "1 room move changes what an automation reaches — it is listed under Details."
      : `${reach} room moves change what an automation reaches — they are listed under Details.`));
  }
  const more = qDetails();
  const list = el("div", "qtidylist");
  rows.forEach((row) => {
    const line = el("div", "qtidyline");
    const label = el("label", "qtidyrow");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = todayState.ticked.has(row.id);
    box.addEventListener("change", () => {
      if (box.checked) todayState.ticked.add(row.id); else todayState.ticked.delete(row.id);
      apply.textContent = "Apply";
      apply.disabled = !todayState.ticked.size;
    });
    label.appendChild(box);
    const text = el("span", null, `${TIDY_KIND_WORDS[row.kind] || row.kind}: ${tidyRowText(row)}`);
    text.title = row.subject || "";
    label.appendChild(text);
    if (row.edited) label.appendChild(el("span", "item-state", " · your change"));
    line.appendChild(label);
    const change = el("button", "linkish qtidychange", "Change");
    change.type = "button";
    const editHolder = el("div", "qtidyeditwrap");
    change.addEventListener("click", () => {
      change.hidden = true;
      tidyEditRow(t, row, editHolder, () => {
        editHolder.textContent = "";
        change.hidden = false;
      });
    });
    line.appendChild(change);
    list.appendChild(line);
    list.appendChild(editHolder);
    (row.reach || []).forEach((r) => list.appendChild(el("p", "qdline",
      `Changes what “${r.alias}” reaches: it ${r.change} (${r.area}).`)));
  });
  more.appendChild(list);
  // The same sentence about the same proposal is one line with a count:
  // two entities sharing a device's name read as one refusal twice.
  const refused = new Map();
  (t.refused || []).forEach((r) => {
    const textLine = `${r.label || r.subject} → ${r.value}: ${r.refused}`;
    const got = refused.get(textLine) || { n: 0, ids: [] };
    got.n += 1;
    if (r.subject) got.ids.push(r.subject);
    refused.set(textLine, got);
  });
  refused.forEach((v, textLine) => {
    qDetailLine(more, "Refused", v.n > 1 ? `${textLine} (${v.n} entities)` : textLine);
  });
  qDetailLine(more, "Undo", `For ${t.undo_days || 30} days, from History › Done. `
    + "It puts back each field that still holds what brAIn wrote.");
  card.appendChild(more);

  const actions = el("div", "card-actions");
  const btns = [];
  const apply = qButton("Apply", true);
  apply.disabled = !todayState.ticked.size;
  apply.addEventListener("click", async () => {
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api("api/tidy/apply", {
        method: "POST", body: JSON.stringify({ ids: [...todayState.ticked] }) });
      todayState.ticked = null;
      const n = ((data && data.result && data.result.applied) || []).length;
      await refreshToday();
      renderFindings();
      toast(`Applied ${n} — Undo is in History for ${t.undo_days || 30} days`);
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  btns.push(apply);
  actions.appendChild(apply);
  todayHideButtons(t.key, card.querySelector(".card-title").textContent, btns, actions);
  card.appendChild(actions);
  return card;
}

