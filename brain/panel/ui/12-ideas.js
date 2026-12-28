// ---------------------------------------------------------------------------
// Ideas — proposed cards, on their own page
// ---------------------------------------------------------------------------
// The separation from Insights is the whole design and not a layout
// choice: an idea costs nothing until it is taken, where a card costs a
// run every refresh interval for ever. So this page can afford to offer
// eight things nobody wants, and the Insights tab cannot.

const ideasState = { ideas: [], running: false, lastRun: 0, lastError: "",
                     lastCount: 0, runs: 0, open: 0 };

function takeIdeas(data) {
  if (!data) return;
  ideasState.ideas = data.ideas || [];
  ideasState.running = !!data.running;
  ideasState.lastRun = data.last_run || 0;
  ideasState.lastError = data.last_error || "";
  ideasState.lastCount = data.last_count || 0;
  ideasState.runs = data.runs || 0;
  ideasState.open = data.open || 0;
  updateIdeasBadge(ideasState.open);
}

function updateIdeasBadge(n) {
  const badge = $("#ideasBadge");
  if (!badge) return;
  badge.textContent = n ? String(n) : "";
  badge.classList.toggle("hidden", !n);
}

async function refreshIdeas() {
  try {
    takeIdeas(await api("api/ideas"));
  } catch (err) {
    console.warn("could not load the ideas", err);
  }
}

// A pass is minutes of work, so the page polls while one is in flight and
// stops the moment it is not — `h_ideas_run` starts the run and does not
// await it, so this is the only thing that will notice it finished.
let ideasPoll = null;

function ideasWatch() {
  if (ideasPoll) return;
  ideasPoll = setInterval(async () => {
    await refreshIdeas();
    renderIdeas();
    if (!ideasState.running) { clearInterval(ideasPoll); ideasPoll = null; }
  }, 4000);
}

async function ideasRun(btn) {
  if (btn) btn.disabled = true;
  try {
    takeIdeas(await api("api/ideas/run", { method: "POST" }));
    renderIdeas();
    ideasWatch();
  } catch (err) {
    toast(err.message || "that didn't work");
    if (btn) btn.disabled = false;
  }
}

async function ideaAction(idea, verb, message, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/idea/${idea.id}/${verb}`, { method: "POST" });
    takeIdeas(data);
    renderIdeas();
    // Accepting made a card, so the tab that draws cards is now stale.
    if (verb === "accept") {
      refreshInsights().then(render).catch(() => {});
    }
    toast(message);
  } catch (err) {
    btns.forEach((b) => { b.disabled = false; });
    toast(err.message || "that didn't work");
  }
}

// One idea. Three things and then two presses: what it would be called,
// why THIS house, and the question it would answer every run. The last is
// the one that says whether it is worth having — a title tells you the
// subject and only the question tells you what would arrive.
function makeIdea(idea) {
  const card = el("div", "finding idea");
  // `findmeta` and not a class of its own: every card in the panel uses
  // it for this row, and it is what supplies the gap and the caps. The
  // first cut invented `findline`, which matches no rule in the
  // stylesheet, so the pill and the date rendered as one run-on word.
  const line = el("div", "findmeta");
  line.appendChild(el("span", "findstate", "Suggested report"));
  if (idea.added_at) {
    line.appendChild(el("span", "findchecked",
      "suggested " + timeAgo(new Date(idea.added_at * 1000).toISOString())));
  }
  card.appendChild(line);
  card.appendChild(el("h3", "findtitle", idea.title || ""));

  if (idea.why) {
    const box = el("div", "findfix");
    box.appendChild(el("span", "findfixlabel", "Why this house"));
    box.appendChild(el("span", null, idea.why));
    card.appendChild(box);
  }
  if (idea.question) {
    const box = el("div", "findfix");
    box.appendChild(el("span", "findfixlabel", "What it would answer"));
    box.appendChild(el("span", null, idea.question));
    card.appendChild(box);
  }

  const actions = el("div", "findactions");
  const btns = [];
  const add = (node) => { btns.push(node); actions.appendChild(node); return node; };

  const take = add(el("button", "btn small primary", "Save"));
  tip(take, "Keep it as a report. It runs on the ordinary schedule from "
    + "then on, and you can change or delete it like any report.");
  take.addEventListener("click", () => ideaAction(
    idea, "accept", "Saved — it's with your reports now", btns));

  const no = add(el("button", "btn small ghost", "Ignore"));
  tip(no, "brAIn won't suggest it again; say why if you like.");
  no.addEventListener("click", () => ideaReasonBox(idea, card, actions));

  card.appendChild(actions);
  return card;
}

// What the page says when there is nothing on it, which is three
// different things: nobody has asked yet, the last run failed, or brAIn
// looked and had nothing to add. Only the second is a fault, and the
// third is a good answer about a well-covered house — rendering them the
// same way is what teaches somebody to press the button again.
function ideasEmptyText() {
  // Only the fault is said. Nobody having asked yet and a well-covered
  // house are both an empty row with its Run beside it.
  if (ideasState.running || !ideasState.lastError) return "";
  return `The last look didn't finish: ${ideasState.lastError}`;
}

function renderIdeas() {
  const list = $("#ideasList");
  if (!list) return;
  const btn = $("#ideasRun");
  if (btn) {
    btn.disabled = ideasState.running;
    btn.textContent = ideasState.running ? "Running…" : "Run";
    tip(btn, "Look for reports this house is missing — one Claude run");
  }

  const note = $("#ideasNote");
  if (note) {
    // The in-flight sentence is on the page and not only in the button,
    // because a run is minutes long and a greyed-out button is the same
    // thing a failed one looks like.
    const words = ideasState.running
      ? "Looking for reports this house is missing — a few minutes." : "";
    note.textContent = words;
    note.hidden = !words;
  }

  list.textContent = "";
  if (!ideasState.ideas.length) {
    const words = ideasEmptyText();
    if (words) list.appendChild(el("p", "findempty", words));
  } else {
    ideasState.ideas.forEach((i) => list.appendChild(makeIdea(i)));
  }
  const row = $("#ideasRow");
  if (row) row.classList.toggle("empty", !ideasState.ideas.length);
  // The folded line says what is inside without opening it.
  const n = ideasState.ideas.length;
  const meta = $("#ideasMeta");
  if (meta) {
    meta.textContent = ideasState.running ? "Looking…"
      : ideasState.lastError ? "The last look didn't finish"
      : n ? `${n} to look at` : "None waiting";
  }
}

// The memory document fold and the context map (both further down, with
// their loaders), declared here because a fold or Knowledge itself can be
// opened before the script has reached them.
const kDoc = { text: "", editing: false, dirty: false };
const ctxState = { data: null, run: "conversation" };

// Memory › Knowledge's folded lines: the name opens what is under it. The
// memory document is read the first time its fold opens, each visit.
document.querySelectorAll(".kfoldname").forEach((b) => b.addEventListener("click", () => {
  const body = document.getElementById(b.getAttribute("aria-controls"));
  const open = b.getAttribute("aria-expanded") !== "true";
  b.setAttribute("aria-expanded", open ? "true" : "false");
  if (body) body.hidden = !open;
  if (open && body && body.id === "kDocBody" && !kDoc.editing) loadKnowledgeDoc();
}));


// ------------------------------------------------------- knowledge modal
// The viewer for everything the analyst has learned: open questions (answer
// or dismiss), learned facts (add/remove), answered Q&A, and the shared
// memory.md the brAIn maintains.

// Where a queued fact came from, in words rather than in the source tag the
// writer stamped on it. An unknown source falls through as itself: a new
// writer showing its own tag is odd, and showing nothing is a lie.
function kSourceLabel(src) {
  const known = {
    insights: "discovered", homeowner: "your answer", confirmed: "you confirmed",
    "hypothesis-confirmed": "you confirmed in the terminal", person: "you told brAIn",
    correction: "your correction", feedback: "feedback", user: "added by you",
    panel: "added by you", assist: "voice", terminal: "terminal",
    "terminal-forget": "removal, from the terminal",
    study: "study session", automation: "automation",
    bruh_minecraft: "Minecraft", minecraft_approval: "Minecraft",
    bruh_garden: "BRUH Garden", gardenrx: "BRUH Garden", house_book: "house book",
  }[src];
  if (known) return known;
  // A writer this list does not name is still said in words, never as its
  // id (#1301: "bruh_minecraft" in the Taught by picker).
  const words = String(src || "").replace(/^bruh_/, "").replace(/[_:.-]+/g, " ").trim();
  return words || String(src || "");
}

// One fact still waiting for the document — a line of the inbox itself, not
// a reconstruction of it, so what is listed here is exactly what the count
// beside the button counts and exactly what the next pass will read.
//
// ✕ drops the line. It does NOT ask the consolidator to strike the text
// from memory.md, which is what the old button did: a queued fact has by
// definition never been filed, so there was nothing there to remove, and
// the request went off to delete a line that in most cases did not exist.
function makeQueuedRow(f) {
  const row = el("div", "fbitem");
  const txt = el("div", "txt");
  txt.appendChild(ownWords(el("div", null, f.text)));
  const when = new Date(f.ts * 1000);
  txt.appendChild(el("div", "when",
    kSourceLabel(f.source) +
    (isNaN(when.getTime()) ? "" :
      " · " + shortDate(f.ts))));
  row.appendChild(txt);
  const del = el("button", "btn icon", "✕");
  tip(del, "Drop it from the queue — it never reaches memory");
  del.addEventListener("click", async () => {
    del.disabled = true;
    try {
      const res = await api(`api/memory/inbox/${f.id}`, { method: "DELETE" });
      takeQueue(res.inbox, res.inbox_pending);
      if (!$("#kDocBody").hidden) { loadKnowledgeDoc(); loadContextMap(); }
      toast("Dropped — it won't be filed");
    } catch (e) {
      toast(e.message);
      del.disabled = false;
    }
  });
  row.appendChild(del);
  return row;
}

// One fact, with its provenance. The subject chip says what it is about,
// the source says who taught it, and a run id the ledger knows becomes a
// button that opens that run in the reader every other engine-store run
// opens in — provenance a person can follow rather than a hash in a file.
const FACT_SUBJECTS_INLINE = 2;
const FACT_SUBJECT_WORDS = { house: "The house" };
function factSubjectLabel(subject) {
  // A folded facet carries every id it covers ("area:a|area:b"); the first names it.
  const s = String(subject || "house").split("|")[0];
  if (FACT_SUBJECT_WORDS[s]) return FACT_SUBJECT_WORDS[s];
  if (s.startsWith("area:")) {
    const words = s.slice(5).replace(/_/g, " ");
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
  // The server names every subject it can (`facts_store.subject_word`);
  // this is the same reading for one it sent no name for.
  if (s === "person:me") return "Someone, not recorded who";
  if (s.startsWith("person:")) {
    return s.slice(7).replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }
  const app = /^([a-z][a-z0-9_]*):./.exec(s);
  if (app && !["area", "check"].includes(app[1])) {
    const w = app[1].replace(/_/g, " ");
    return w.charAt(0).toUpperCase() + w.slice(1);
  }
  return s;
}

// The subject as a person reads it: the entity's friendly name where the
// last checks pass knew one (with the id kept in the tooltip, because the
// id is what a check and a tool name), an area's word, a person's name.
function factSubjectText(f) {
  const name = String(f.subject_name || "").trim();
  const s = String(f.subject || "house");
  if (name && !s.startsWith("area:")) return name;
  return name || factSubjectLabel(s);
}

const FACT_KIND_WORDS = {
  "": "All", house: "House", area: "Rooms", entity: "Devices",
  person: "People", rule: "Rules you set", unwatched: "Not watched",
  records: "Kept by brAIn",
};
// What a person narrows by. "All" is the chip that clears the others, and a
// kind this house holds nothing of is left out. "Kept by brAIn" are the
// rows brAIn writes by itself (a card's discoveries, a fix, a season's
// totals, a suggestion accepted: `facts_store.is_record`), and "Rules you
// set" and "Not watched" what a Wrong or a Stop watching press set: each is
// left out of every other list, All included (`facts_store.OWN_VIEW_GROUPS`),
// so All opens on what is true about the house (#1565, #1741).
const FACT_OWN_VIEW = new Set(["records", "rule", "unwatched"]);
const FACT_CHIPS = ["", "area", "entity", "house", "rule", "unwatched", "records"];

// The words a fact is listed in: the server's where it has any
// (`fact_words.shown_text`, #1870), a few exact shapes of brAIn's own
// scaffolding said plainly, and as it was written otherwise.
function factShownText(f) {
  return String((f && (f.shown || f.text)) || "");
}

// When a fact was last seen to hold and last told to a run or a
// conversation, for its detail.
function factDates(f) {
  const seen = shortDate(f.ts);
  const used = f.last_used ? shortDate(f.last_used) : "";
  return [seen && `${f.record ? "recorded" : "last confirmed"} ${seen}`,
    used ? `last used ${used}` : "no use recorded yet"];
}

function makeFactRow(f) {
  // The fact, and what it is about. Who taught it, when, and the run it
  // came from are the row's detail — opened by pressing the row — because
  // a list read top to bottom is read for what it says, and the
  // provenance is what you go looking for about one line.
  const row = el("div", "fbitem kfact");
  const txt = el("div", "txt");
  const open = el("button", "kfactopen");
  open.type = "button";
  open.setAttribute("aria-expanded", "false");
  open.appendChild(ownWords(el("span", "kfacttext", factShownText(f))));
  txt.appendChild(open);
  // A fact is stated on its own, with what replaced it in small type under
  // it; the question or report behind it and the words somebody typed are in
  // its detail, one press away.
  const told = (box, lead, words) => {
    if (!words) return;
    const line = el("p", "kfactsource", `${lead}: `);
    line.appendChild(ownWords(el("span", null, words)));
    box.appendChild(line);
  };
  told(txt, "Replaced by", f.superseded_by);
  // What it is about, as plain links that narrow the list to it — the
  // quickest way from one fact to everything else brAIn knows about that
  // thing. At most two are shown, "+N" says there are more (and names them).
  // A subject the rail already has selected is left out where the fact names
  // it, and "The house" beside anything nearer: a row always says what it is
  // about, once.
  const picked = new Set(String(factsView.subject || "").split("|").filter(Boolean));
  let every = [String(f.subject || "house")];
  (Array.isArray(f.subjects) ? f.subjects : []).forEach((s) => {
    if (s && !every.includes(String(s))) every.push(String(s));
  });
  if (every.length > 1) every = every.filter((s) => s !== "house");
  const nameOf = (s) => (s === String(f.subject || "house") ? factSubjectText(f)
    : (f.subject_names && f.subject_names[s]) || factSubjectLabel(s));
  const gone = new Set(Array.isArray(f.subject_gone) ? f.subject_gone : []);
  // A chip whose words the fact already opens with ("Kitchen ceiling light:
  // on a smart switch" over "Kitchen ceiling light") is a copy of its title,
  // not a pointer (#1822): the fact's room is shown in its place, as a link
  // to that room when the browser holds it, and nothing when there is none.
  const shown = factShownText(f).toLocaleLowerCase().replace(/^the\s+/, "");
  const said = (s) => String(nameOf(s) || "").trim().toLocaleLowerCase().replace(/^the\s+/, "");
  const repeats = (s) => said(s).length > 2 && shown.startsWith(said(s));
  const roomId = (room) => {
    const want = String(room || "").trim().toLocaleLowerCase();
    const hit = ((factsView.facets && factsView.facets.subjects) || []).find((x) =>
      x && x.kind === "area" && (x.name || factSubjectLabel(x.id)).toLocaleLowerCase() === want);
    return hit ? hit.id : "";
  };
  const roomOf = {};
  const swapped = every.map((s, i) => {
    if (!repeats(s)) return s;
    if (i !== 0 || !f.subject_room) return null;
    const id = roomId(f.subject_room) || `room:${f.subject_room}`;
    roomOf[id] = f.subject_room;
    return every.includes(id) ? null : id;
  }).filter(Boolean);
  const left = swapped.filter((s) => !picked.has(s)
    || (s === every[0] && !shown.includes(said(s))));
  if (left.length) {
    const line = el("div", "kfactsubs");
    left.slice(0, FACT_SUBJECTS_INLINE).forEach((s) => {
      if (s.startsWith("room:")) {
        // A room the browser has no subject for: said, not a link.
        line.appendChild(el("span", "kfactsubj named", roomOf[s]));
        return;
      }
      const text = roomOf[s] || nameOf(s);
      const link = el("button", "kfactsubj" + (text !== s ? " named" : ""), text);
      link.type = "button";
      tip(link, `Show everything about ${text}`
        + (text !== s ? ` (${s})` : "")
        + (s === every[0] && f.subject_room ? ` · ${f.subject_room}` : ""));
      link.addEventListener("click", () => pickFactSubject(s));
      line.appendChild(link);
      if (gone.has(s)) {
        const tag = el("span", "kfactgone", "removed");
        tip(tag, "The last check of the house did not see this device.");
        line.appendChild(tag);
      }
    });
    const rest = left.slice(FACT_SUBJECTS_INLINE);
    if (rest.length) {
      const more = el("span", "kfactmore", `+${rest.length}`);
      tip(more, rest.map(nameOf).join(", "));
      line.appendChild(more);
    }
    txt.appendChild(line);
  }
  const detail = el("div", "when kfactdetail hidden");
  told(detail, "brAIn asked", f.shown_question);
  told(detail, "brAIn reported", f.shown_report);
  told(detail, "You said", f.shown_source);
  const bits = [kSourceLabel(f.source), ...factDates(f)];
  if (f.curation === "archived" && !f.superseded_by) bits.push("left out of the memory document to save room");
  if (f.subject_room) bits.push(f.subject_room);
  if (String(f.subject || "").includes(".") && factSubjectText(f) !== f.subject) bits.push(f.subject);
  if (f.predicate && String(f.predicate).startsWith("exception:")) {
    const rule = String(f.predicate).slice(10);
    bits.push(rule === "*" ? "no house check looks at it or its device"
      : rule === "room_air" ? "not read as a room's air or for heat"
      : rule === "broken" ? "a broken sensor: no check raises it or reads it"
      : rule === "retired" ? "no longer in use: no check raises it"
      : "stands " + rule + " down");
  }
  detail.appendChild(el("span", null, bits.filter(Boolean).join(" · ")));
  if (f.run_id && f.run_source) {
    const see = el("button", "btn tiny ghost kfactrun", "See the run");
    see.type = "button";
    see.addEventListener("click", () => viewConversation({
      id: f.run_id, source: f.run_source,
      title: kSourceLabel(f.source) + " run", age: f.observed || "",
    }));
    detail.appendChild(see);
  }
  txt.appendChild(detail);
  open.addEventListener("click", () => {
    const shut = detail.classList.toggle("hidden");
    open.setAttribute("aria-expanded", shut ? "false" : "true");
  });
  row.appendChild(txt);
  // A thing brAIn was told to stop watching: the undo is "Watch again",
  // said as what it does, on the row (Knowledge › Not watched).
  // One left out of a card for an outage is brought back instead, by the
  // same press the card has, which looks again at once.
  const unwatched = f.kind === "unwatched";
  const leftOut = String(f.predicate || "").startsWith("left_out:");
  const forget = async () => {
    if (leftOut) {
      await leaveOutPress([del], `api/left_out/${encodeURIComponent(f.id)}/bring_back`, {});
      loadFacts(true);
      return;
    }
    if (!window.confirm(unwatched
      ? `Watch ${factSubjectText(f)} again?\n\nEvery house check looks at it `
        + "and its device again from the next pass."
      : `Delete this fact?\n\n“${f.text}”\n\nbrAIn stops `
      + "using it. Anything already written in the memory document stays "
      + "there until you edit it.")) return;
    try {
      await api(`api/fact/${encodeURIComponent(f.id)}/forget`,
                { method: "POST" });
      factsView.rows = factsView.rows.filter((r) => r.id !== f.id);
      factsView.total = Math.max(0, factsView.total - 1);
      factsView.all = Math.max(0, factsView.all - 1);
      paintFacts();
      toast(unwatched ? "Watching it again" : "Deleted");
    } catch (e) {
      toast(e.message);
    }
  };
  // Delete is on the row, never behind a menu: a fact that is wrong is
  // the commonest reason anybody opens this list.
  const del = el("button", "btn icon factdel");
  del.type = "button";
  del.setAttribute("aria-label", "Delete this fact");
  tip(del, "Delete — brAIn stops using this fact");
  del.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';
  if (unwatched) {
    del.className = "btn small factwatch";
    del.textContent = "Watch again";
    del.setAttribute("aria-label", `Watch ${factSubjectText(f)} again`);
    tip(del, "Every house check looks at it and its device again");
  }
  if (leftOut) {
    del.textContent = "Bring back";
    del.setAttribute("aria-label", `Bring back ${factSubjectText(f)}`);
    tip(del, "Its card lists it again if it still does not answer");
  }
  del.addEventListener("click", forget);
  row.appendChild(del);
  return row;
}

// The browser's state. One request per change of search, filter or sort,
// and "Show more" appends the next page rather than refetching the ones
// already on screen.
const FACTS_PAGE = 20;
const factsView = {
  q: "", kind: "", source: "", sort: "newest", subject: "",
  rows: [], total: 0, all: 0, facets: null, seq: 0, error: "",
  subjectFind: "",
};

function pickFactSubject(subject) {
  factsView.subject = factsView.subject === subject ? "" : subject;
  loadFacts(true);
  const host = $("#kKnown");
  if (host && host.scrollIntoView && window.matchMedia("(max-width: 899.98px)").matches) {
    host.scrollIntoView({ block: "start", behavior: "smooth" });
  }
}

async function loadFacts(reset = true) {
  if (!$("#kKnown")) return;
  const seq = ++factsView.seq;
  const params = new URLSearchParams({
    q: factsView.q, kind: factsView.kind, source: factsView.source,
    subject: factsView.subject,
    sort: factsView.sort, limit: String(FACTS_PAGE),
    offset: String(reset ? 0 : factsView.rows.length),
  });
  let data;
  try {
    data = await api("api/facts/browse?" + params.toString());
  } catch (e) {
    if (seq !== factsView.seq) return;
    factsView.error = "Could not read the facts: " + e.message;
    paintFacts();
    return;
  }
  // A slow answer to an older search must not paint over a newer one.
  if (seq !== factsView.seq) return;
  factsView.error = "";
  factsView.rows = reset ? (data.facts || [])
    : factsView.rows.concat(data.facts || []);
  factsView.total = Number(data.total) || 0;
  factsView.all = Number(data.all) || 0;
  factsView.facets = data.facets || null;
  paintFacts();
}

function paintFactChips() {
  const host = $("#kKnownKinds");
  if (!host) return;
  host.textContent = "";
  // A chip is a filter and the list under it says how many there are; the
  // count on each is how many a press would show.
  const kinds = (factsView.facets || {}).kinds || {};
  const total = Object.entries(kinds).reduce(
    (a, [k, b]) => a + (FACT_OWN_VIEW.has(k) ? 0 : Number(b) || 0), 0);
  FACT_CHIPS.forEach((k) => {
    const n = k ? (Number(kinds[k]) || 0) : total;
    if (k && !n && factsView.kind !== k) return;
    const on = factsView.kind === k;
    const chip = el("button", "pill" + (on ? " active" : ""));
    chip.type = "button";
    chip.dataset.kind = k;
    chip.appendChild(el("span", null, FACT_KIND_WORDS[k]));
    if (k === "records") {
      tip(chip, "What brAIn wrote down by itself: what its insight cards found, what its fixes changed, a season's totals, a suggestion you accepted. Kept out of the other lists.");
    }
    chip.appendChild(el("span", "pillcount", String(n)));
    chip.setAttribute("aria-pressed", on ? "true" : "false");
    chip.addEventListener("click", () => {
      factsView.kind = k;
      loadFacts(true);
    });
    host.appendChild(chip);
  });
}

// "All", not "Anyone": "Taught by: Anyone" was cut at half a phone's row.
const FACT_SOURCE_NONE = "All";
function paintFactSources() {
  const sel = $("#kKnownSource");
  if (!sel) return;
  const sources = (factsView.facets || {}).sources || {};
  sel.textContent = "";
  const all = el("option", null, `Taught by: ${FACT_SOURCE_NONE}`);
  all.value = "";
  sel.appendChild(all);
  Object.entries(sources).forEach(([src, n]) => {
    if (!src) return;
    const opt = el("option", null, `${kSourceLabel(src)} (${n})`);
    opt.value = src;
    sel.appendChild(opt);
  });
  if (factsView.source && !(factsView.source in sources)) {
    const opt = el("option", null, kSourceLabel(factsView.source));
    opt.value = factsView.source;
    sel.appendChild(opt);
  }
  sel.value = factsView.source;
}

function factSubjectName(s) {
  return s.name || factSubjectLabel(s.id);
}

// Every room and device brAIn has said something about, with how many: a
// rail on a wide screen and a select on a phone. Devices sit under the room
// they are in, so "what does it know about the kitchen" is one look.
function paintFactSubjects() {
  const subjects = ((factsView.facets || {}).subjects || []).slice();
  const rail = $("#kSubjects");
  const sel = $("#kSubjectSel");
  const find = (factsView.subjectFind || "").trim().toLowerCase();
  const byName = (a, b) => factSubjectName(a).localeCompare(factSubjectName(b));
  const rooms = subjects.filter((s) => s.kind === "area").sort(byName);
  const house = subjects.filter((s) => s.kind === "house" || s.kind === "person" || s.kind === "check");
  const devices = subjects.filter((s) => s.kind === "entity");
  // A sibling app's world (a game, a garden): after the house, by its name.
  const others = subjects.filter((s) => s.kind === "other").sort(byName);
  const byArea = new Map();
  devices.forEach((d) => {
    const k = d.area || "";
    if (!byArea.has(k)) byArea.set(k, []);
    byArea.get(k).push(d);
  });
  const areaNames = [...byArea.keys()].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b));
  if (sel) {
    sel.textContent = "";
    const all = el("option", null, "About: anything");
    all.value = "";
    sel.appendChild(all);
    const addGroup = (label, rows) => {
      if (!rows.length) return;
      const g = document.createElement("optgroup");
      g.label = label;
      rows.forEach((r) => {
        const opt = el("option", null, `${factSubjectName(r)} (${r.count})`);
        opt.value = r.id;
        g.appendChild(opt);
      });
      sel.appendChild(g);
    };
    addGroup("House", house);
    addGroup("Rooms", rooms);
    areaNames.forEach((a) => addGroup(a ? `Devices · ${a}` : "Devices · no room",
      byArea.get(a).slice().sort(byName)));
    addGroup("Other", others);
    if (factsView.subject && !subjects.some((s) => s.id === factsView.subject)) {
      const opt = el("option", null, factSubjectLabel(factsView.subject));
      opt.value = factsView.subject;
      sel.appendChild(opt);
    }
    sel.value = factsView.subject;
  }
  if (!rail) return;
  rail.textContent = "";
  const match = (s) => !find || factSubjectName(s).toLowerCase().includes(find)
    || String(s.id).toLowerCase().includes(find) || String(s.area || "").toLowerCase().includes(find);
  const item = (s, indent) => {
    const on = factsView.subject === s.id;
    const b = el("button", "ksub" + (on ? " active" : "") + (indent ? " dev" : ""));
    b.type = "button";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.appendChild(el("span", "ksubname", factSubjectName(s)));
    b.appendChild(el("span", "ksubcount", String(s.count)));
    if (s.name && s.name !== s.id) tip(b, s.id);
    b.addEventListener("click", () => pickFactSubject(s.id));
    return b;
  };
  const allBtn = el("button", "ksub" + (factsView.subject ? "" : " active"));
  allBtn.type = "button";
  allBtn.appendChild(el("span", "ksubname", "Everything"));
  allBtn.appendChild(el("span", "ksubcount", String(factsView.total && !factsView.subject
    ? factsView.total : subjects.reduce((a, s) => a + s.count, 0))));
  allBtn.addEventListener("click", () => { factsView.subject = ""; loadFacts(true); });
  rail.appendChild(allBtn);
  let any = false;
  const section = (label, rows, indent) => {
    const shown = rows.filter(match);
    if (!shown.length) return;
    any = true;
    rail.appendChild(el("div", "ksubhead", label));
    shown.forEach((r) => rail.appendChild(item(r, indent)));
  };
  section("House", house, false);
  section("Rooms", rooms, false);
  areaNames.forEach((a) => section(a ? a : "Devices with no room",
    byArea.get(a).slice().sort(byName), true));
  section("Other", others, false);
  if (!any) {
    rail.appendChild(el("div", "kempty small", find ? "No room or device matches."
      : "Nothing is filed under a room or device yet."));
  }
}

function paintFactActive() {
  const box = $("#kActive");
  if (!box) return;
  box.textContent = "";
  const parts = [];
  if (factsView.subject) {
    const s = ((factsView.facets || {}).subjects || []).find((x) => x.id === factsView.subject);
    parts.push(["About", s ? factSubjectName(s) : factSubjectLabel(factsView.subject),
      () => { factsView.subject = ""; }]);
  }
  if (factsView.kind) parts.push(["Kind", FACT_KIND_WORDS[factsView.kind], () => { factsView.kind = ""; }]);
  if (factsView.source) parts.push(["Taught by", kSourceLabel(factsView.source), () => { factsView.source = ""; }]);
  if (factsView.q) parts.push(["Words", `“${factsView.q}”`, () => {
    factsView.q = ""; const i = $("#kKnownSearch"); if (i) i.value = "";
  }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); loadFacts(true); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const all = el("button", "btn-tertiary", "Clear all");
    all.type = "button";
    all.addEventListener("click", () => {
      factsView.subject = ""; factsView.kind = ""; factsView.source = ""; factsView.q = "";
      const i = $("#kKnownSearch"); if (i) i.value = "";
      loadFacts(true);
    });
    box.appendChild(all);
  }
}

function paintFacts() {
  const host = $("#kKnown");
  if (!host) return;
  host.textContent = "";
  paintFactChips();
  paintFactSources();
  paintFactSubjects();
  paintFactActive();
  const more = $("#kKnownMore");
  if (factsView.error) {
    const pane = host.closest(".kknow");
    if (pane) pane.classList.remove("kbare");
    host.appendChild(el("div", "kempty", factsView.error));
    if (more) more.classList.add("hidden");
    return;
  }
  const rows = factsView.rows;
  const filtered = factsView.q || factsView.kind || factsView.source || factsView.subject;
  // Nothing filed at all: no search, filters or Clean up over an empty
  // list — the teach box and one sentence are the pane.
  const bare = !rows.length && !filtered && !factsView.all;
  const pane = host.closest(".kknow");
  if (pane) pane.classList.toggle("kbare", bare);
  if (!rows.length) {
    host.appendChild(el("div", "kempty", filtered
      ? "No facts match."
      : "Tell brAIn something below — a habit, why a device is set up the "
        + "way it is, who uses which room. It remembers that, and what it "
        + "learns watching the house."));
    if (more) more.classList.add("hidden");
    return;
  }
  if (filtered || factsView.total !== factsView.all) {
    host.appendChild(el("div", "kfsum",
      `${factsView.total} of ${factsView.all} facts`));
  }
  // Grouped by subject when sorted that way: the server sorts by the
  // subject's name, so a group is a run of consecutive rows.
  let group = null;
  rows.forEach((f) => {
    if (factsView.sort === "subject") {
      const key = String(f.subject || "house");
      if (key !== group) {
        group = key;
        const head = el("div", "kfgroup", factSubjectText(f));
        if (factSubjectText(f) !== key) tip(head, key);
        host.appendChild(head);
      }
    }
    host.appendChild(makeFactRow(f));
  });
  const hidden = Math.max(0, factsView.total - rows.length);
  if (hidden) {
    host.appendChild(el("div", "kmore", `…and ${hidden} more.`));
  }
  if (more) {
    more.classList.toggle("hidden", !hidden);
    more.textContent = `Show ${Math.min(FACTS_PAGE, hidden)} more`;
  }
}

(function wireFactsBrowser() {
  const search = $("#kKnownSearch");
  if (!search) return;
  let timer = 0;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      factsView.q = search.value.trim();
      loadFacts(true);
    }, 250);
  });
  const sort = $("#kKnownSort");
  if (sort) sort.addEventListener("change", () => {
    factsView.sort = sort.value;
    loadFacts(true);
  });
  const source = $("#kKnownSource");
  if (source) source.addEventListener("change", () => {
    factsView.source = source.value;
    loadFacts(true);
  });
  const more = $("#kKnownMore");
  if (more) more.addEventListener("click", () => loadFacts(false));
  const subjSel = $("#kSubjectSel");
  if (subjSel) subjSel.addEventListener("change", () => {
    factsView.subject = subjSel.value;
    loadFacts(true);
  });
  const find = $("#kSubjectFind");
  if (find) find.addEventListener("input", () => {
    factsView.subjectFind = find.value;
    paintFactSubjects();
  });
})();

// The list and its count, drawn from the one payload that carries both.
function takeQueue(inbox, pending) {
  const items = inbox || [];
  const factsEl = $("#kFacts");
  if (!factsEl) return;
  factsEl.textContent = "";
  if (!items.length) {
    factsEl.appendChild(el("div", "kempty",
      "Nothing waiting — it's all in the memory document."));
  }
  // Newest first: what you just taught it is what you came to check on.
  items.slice().reverse().forEach((f) => factsEl.appendChild(makeQueuedRow(f)));
  // The list is capped and the count is not, so on a very long queue say
  // what is not on screen rather than letting the two numbers disagree
  // again in a quieter way.
  const hidden = Math.max(0, (Number(pending) || 0) - items.length);
  if (hidden) {
    factsEl.appendChild(el("div", "kmore",
      `…and ${hidden} more waiting. They all get filed together.`));
  }
  renderPending(pending, memState.lastState);
}

// ---- Memory clean-up -------------------------------------------------------
//
// brAIn reads its memory document and its stored facts and proposes what to
// remove — wrong, of no value, an error, said twice, out of date — each with
// the sentence that says why. Nothing is removed until a line is ticked and
// Apply pressed; document lines are removed by the consolidator (a FORGET
// request), facts straight from the store.
const cleanupState = { data: null, ticked: null, tickedAt: 0, poll: 0 };

async function loadCleanup() {
  try {
    cleanupState.data = await api("api/memory/cleanup");
  } catch (e) {
    // One read that failed while a clean-up runs is not its end: what was
    // known stays, and a running one is asked about again.
    if (!cleanupState.data || cleanupState.data.error) cleanupState.data = { error: e.message };
  }
  renderCleanup();
}

function cleanupPoll() {
  clearTimeout(cleanupState.poll);
  const d = cleanupState.data || {};
  if (d.running) cleanupState.poll = setTimeout(loadCleanup, 3000);
}

function renderCleanup() {
  const box = $("#kCleanupBox");
  const btn = $("#kCleanup");
  if (!box) return;
  const d = cleanupState.data || {};
  box.textContent = "";
  if (btn) {
    btn.disabled = !!d.running;
    btn.textContent = d.running ? "Reading memory…" : "Clean up";
  }
  const p = d.proposal;
  const rows = (p && p.rows) || [];
  if (d.running) {
    box.hidden = false;
    box.appendChild(el("p", "empty-line",
      "brAIn is reading its memory and checking it against the house. This takes a minute or two."));
    cleanupPoll();
    return;
  }
  if (d.error) {
    box.hidden = false;
    box.appendChild(el("p", "qerror", `Could not read the clean-up: ${d.error}`));
    return;
  }
  if (d.last_error) {
    box.hidden = false;
    box.appendChild(el("p", "qerror", `The last clean-up could not finish: ${d.last_error}`));
  }
  if (!rows.length) {
    if (p && !d.last_error) {
      box.hidden = false;
      box.appendChild(el("p", "empty-line",
        d.last_note || "Nothing in memory looks wrong or useless."));
    } else if (!d.last_error) {
      box.hidden = true;
    }
    return;
  }
  box.hidden = false;
  if (!cleanupState.ticked || cleanupState.tickedAt !== p.at) {
    cleanupState.ticked = new Set(rows.map((r) => r.id));
    cleanupState.tickedAt = p.at;
  }
  box.appendChild(el("h2", "t-card", rows.length === 1
    ? "1 line to remove" : `${rows.length} lines to remove`));
  box.appendChild(el("p", "panesub",
    "Untick anything you want kept. Apply removes the rest from brAIn's memory."));
  const words = d.reasons || {};
  const list = el("div", "kcleanlist");
  rows.forEach((r) => {
    const label = el("label", "kcleanrow");
    const box2 = document.createElement("input");
    box2.type = "checkbox";
    box2.checked = cleanupState.ticked.has(r.id);
    box2.addEventListener("change", () => {
      if (box2.checked) cleanupState.ticked.add(r.id); else cleanupState.ticked.delete(r.id);
      apply.disabled = !cleanupState.ticked.size;
    });
    label.appendChild(box2);
    const body = el("span", "kcleanbody");
    const head = el("span", "kcleanhead");
    head.appendChild(el("span", "chip-status", words[r.reason] || r.reason));
    head.appendChild(ownWords(el("span", "kcleantext", prettyText(r.text))));
    body.appendChild(head);
    body.appendChild(el("span", "item-state", r.why));
    label.appendChild(body);
    list.appendChild(label);
  });
  box.appendChild(list);
  const actions = el("div", "card-actions");
  const apply = qButton("Apply", true);
  apply.disabled = !cleanupState.ticked.size;
  const discard = qButton("Discard", false);
  apply.addEventListener("click", async () => {
    apply.disabled = discard.disabled = true;
    try {
      const out = await api("api/memory/cleanup/apply", {
        method: "POST", body: JSON.stringify({ ids: [...cleanupState.ticked] }) });
      cleanupState.data = out;
      cleanupState.ticked = null;
      const res = out.result || {};
      const n = (res.facts || 0) + (res.lines || 0);
      toast(n === 1 ? "Removed 1 line from memory" : `Removed ${n} lines from memory`);
      renderCleanup();
      loadFacts(true);
    } catch (e) {
      toast(e.message || "that didn't work");
      apply.disabled = discard.disabled = false;
    }
  });
  discard.addEventListener("click", async () => {
    try {
      cleanupState.data = await api("api/memory/cleanup/discard", { method: "POST" });
      cleanupState.ticked = null;
      renderCleanup();
    } catch (e) { toast(e.message || "that didn't work"); }
  });
  actions.appendChild(apply);
  actions.appendChild(discard);
  box.appendChild(actions);
}

if ($("#kCleanup")) {
  $("#kCleanup").addEventListener("click", async () => {
    try {
      cleanupState.data = await api("api/memory/cleanup/run", { method: "POST" });
      cleanupState.ticked = null;
      renderCleanup();
    } catch (e) { toast(e.message || "could not start the clean-up"); }
  });
}

async function renderKnowledge() {
  // What it knows is one list: the facts, searched and filtered on the
  // server. The memory document and its filing queue are a
  // fold on Knowledge, read when it is opened (`loadKnowledgeDoc`); the
  // folds' lines are filled from the context map, which is names and sizes.
  loadFacts(true);
  loadCleanup();
  loadContextMap();
  if (!$("#kDocBody").hidden && !kDoc.editing) loadKnowledgeDoc();
  if (!$("#kMemView") && !$("#kFacts")) return;
  let data;
  try {
    data = await api("api/knowledge");
  } catch (e) {
    toast("Could not load knowledge: " + e.message);
    return;
  }
  memState.lastState = data.memory_state;
  takeQueue(data.inbox, data.inbox_pending);
  renderMemory(data);
}

