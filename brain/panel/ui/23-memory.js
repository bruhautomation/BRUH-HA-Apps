// ------------------------------------------------- ⚙ → Diagnostics' readings
// What used to be spread over four other screens — how right brAIn has
// been (Findings), what it has measured (Knowledge), the overnight check
// and the access review (Upkeep), and the background runs (the Ask tab's
// chips) — read here, because they inspect brAIn rather than the house.
// Each block is its own fetch and its own sentence when that fetch fails:
// one unreadable reading must not blank the other four.

function diagEmpty(host, text) {
  host.textContent = "";
  host.appendChild(el("p", "hint tight", text));
}

// How right each producer has been, from the endings people gave. A row
// needs SET_SCORE_MIN endings before it is a track record rather than an
// anecdote. A producer that has never been right and has been wrong three
// times is offered Ignore — the mute that stops the rule, where answering
// each card one at a time only stops one wording.
const SET_SCORE_MIN = 3;

async function loadDiagAccuracy() {
  const host = $("#diagAccuracy");
  if (!host) return;
  const quietHost = $("#diagQuiet");
  let data;
  try {
    data = await api("api/findings");
  } catch (e) {
    diagEmpty(host, "Could not read how right it's been: " + e.message);
    if (quietHost) diagEmpty(quietHost, "Could not read which rules are quiet: " + e.message);
    return;
  }
  host.textContent = "";
  const muted = data.muted || [];
  const mutedIds = new Set(muted.map((m) => m.source));
  const scored = (data.scorecard || []).filter((r) => !mutedIds.has(r.source));
  // Quiet rules (#1863): every rule brAIn itself holds back on its record,
  // listed on their own from the first day one goes quiet (no minimum of
  // answers: a rule can be held after two Wrongs), so a silent rule never
  // looks like a healthy house. Listed here, they are not listed again below.
  const quiet = scored.filter((r) => r.source && r.can_lift);
  const quietIds = new Set(quiet.map((r) => r.source));
  // A rule let report again stays listed whatever its count, with its way back.
  const rows = scored.filter((r) => (r.total >= SET_SCORE_MIN || r.lifted_words) && !quietIds.has(r.source));
  const pressRow = (row) => {
    const v = row.querySelector(":scope > .dv");
    let bar = v.querySelector(":scope > .dpresses");
    if (!bar) { bar = el("div", "dpresses"); v.appendChild(bar); }
    return bar;
  };
  const ignoreBtn = (r, row, name) => {
    if (!r.source || scoreVerdict(r) !== "doubtful" || r.mutable === false) return;
    const stop = el("button", "btn small", "Ignore");
    stop.setAttribute("aria-label", `Ignore: stop raising ${name}`);
    stop.addEventListener("click", () => setMute(r.source, true, stop));
    pressRow(row).appendChild(stop);
  };
  if (quietHost) {
    quietHost.textContent = "";
    if (!quiet.length) {
      quietHost.appendChild(el("p", "hint tight", "brAIn is not holding back any rule. "
        + "A rule you keep marking wrong would be listed here, with a way to let it report again."));
    } else {
      // What holding a rule back means is said once, above the rows it is
      // about (#1868); a hold with its own reason says it on its row.
      quietHost.appendChild(el("p", "hint diagheldnote", "Rules you kept marking wrong. "
        + "brAIn shows their new reports only when one carries fresh evidence or gets worse, "
        + "and leaves the rest in History under Set aside by brAIn. Agreeing with one of "
        + "their reports, or Let it report, lifts the hold."));
      quiet.forEach((r) => {
        const name = scoreName(r);
        const row = el("div", "drow");
        row.appendChild(el("div", "dk", name));
        const v = el("div", "dv");
        v.appendChild(el("span", "scoreverdict", "quiet"));
        v.appendChild(document.createTextNode(" · " + scoreCount(r)));
        if (r.held_back && !r.held_by_record) v.appendChild(el("span", "faultsay", r.held_back));
        if (r.last_reason) v.appendChild(el("span", "faultsay", `Last reason given: \u201c${r.last_reason}\u201d`));
        row.appendChild(v);
        const lift = el("button", "btn small", "Let it report");
        lift.setAttribute("aria-label", `Let it report: raise ${name} again`);
        lift.addEventListener("click", () => setHold(r.source, false, lift));
        pressRow(row).appendChild(lift);
        ignoreBtn(r, row, name);
        quietHost.appendChild(row);
      });
    }
  }
  if (!rows.length && !muted.length) {
    diagEmpty(host, "Not enough answers yet. A rule is scored once you have "
      + `answered ${SET_SCORE_MIN} of its cards.`);
    return;
  }
  rows.forEach((r) => {
    const name = scoreName(r);
    const doubtful = scoreVerdict(r) === "doubtful";
    const row = el("div", "drow");
    row.appendChild(el("div", "dk", name));
    const v = el("div", "dv" + (doubtful ? " dbad" : ""));
    v.appendChild(el("span", "scoreverdict", scoreVerdict(r)));
    v.appendChild(document.createTextNode(" · " + scoreCount(r)));
    // A hold brAIn's own reports carry (not a rule, so not a quiet rule).
    if (r.held_back) v.appendChild(el("span", "faultsay", r.held_back));
    row.appendChild(v);
    ignoreBtn(r, row, name);
    // A rule the household let report again says so, and can be held again.
    if (r.source && r.lifted_words) {
      v.appendChild(el("span", "faultsay", r.lifted_words));
      if (r.last_reason) v.appendChild(el("span", "faultsay", `Last reason given: \u201c${r.last_reason}\u201d`));
      const back = el("button", "btn small", "Hold back again");
      back.setAttribute("aria-label", `Hold back again: ${name}`);
      back.addEventListener("click", () => setHold(r.source, true, back));
      pressRow(row).appendChild(back);
    }
    host.appendChild(row);
  });
  const counts = new Map((data.scorecard || []).map((r) => [r.source, r]));
  muted.forEach((m) => {
    const scored = counts.get(m.source);
    const name = (scored && scored.name) || m.title || m.source;
    const row = el("div", "drow");
    row.appendChild(el("div", "dk", name));
    const v = el("div", "dv");
    v.appendChild(el("span", "scoreverdict", "muted"));
    if (scored) v.appendChild(document.createTextNode(" · " + scoreCount(scored)));
    // Since when, by whom, and how many reports it has held back.
    v.appendChild(el("span", "faultsay", m.said || "Not raised any more"));
    row.appendChild(v);
    const again = el("button", "btn small", "Restore");
    again.setAttribute("aria-label", `Restore: raise ${name} again`);
    again.addEventListener("click", () => setMute(m.source, false, again));
    pressRow(row).appendChild(again);
    host.appendChild(row);
  });
}

// A scorecard row's words come from the server (`server._score_words`, on
// `plain_words`): its name, its count and its verdict, worded once so the
// fault list, this list and the queue's question cannot read one record
// two ways. An older server sends only the numbers, and gets the same
// sentence shapes here.
function scoreName(r) {
  return r.name || r.title || "An unnamed rule";
}
function scoreCount(r) {
  if (r.count_words) return r.count_words;
  const ok = Number(r.confirmed) || 0;
  const bad = Number(r.wrong) || 0;
  return `right ${ok} of ${ok + bad}, wrong ${bad}`;
}
function scoreVerdict(r) {
  if (r.verdict) return r.verdict;
  return (Number(r.wrong) || 0) > (Number(r.confirmed) || 0) ? "doubtful" : "trusted";
}

async function setHold(source, held, btn) {
  btn.disabled = true;
  try {
    await api("api/findings/hold", {
      method: "POST", body: JSON.stringify({ source, held }) });
    toast(held ? "Holding this rule's reports back again"
      : "This rule reports again until you mark another one wrong");
  } catch (e) {
    toast(e.message);
  }
  loadDiagAccuracy();
}

async function setMute(source, on, btn) {
  btn.disabled = true;
  try {
    await api(on ? "api/findings/mute" : "api/findings/unmute", {
      method: "POST", body: JSON.stringify({ source }) });
    toast(on ? "Not raising these any more" : "brAIn will raise these again");
  } catch (e) {
    toast(e.message);
  }
  loadDiagAccuracy();
}

// The seven measurements brAIn builds on its own, and this morning's brief:
// House's own renderer (renderHouse), mounted here, so a row still opens its
// drill-down — the thermal one is where the outdoor reference is chosen.
async function loadDiagMeasures() {
  if (!$("#kStores")) return;
  await refreshHouse();
}

// The overnight health check and the access review: what each last found,
// and a Run that starts one now. Both runs take minutes, so the press
// starts it and this reads the outcome back while it is running.
const setUpkeep = { sre: null, access: null, poll: 0 };

function setUpkeepLine(host, text, bad) {
  host.appendChild(el("p", "upline" + (bad ? " warn" : ""), text));
}

function renderDiagUpkeep() {
  const sre = setUpkeep.sre || {};
  const host = $("#diagOvernight");
  if (host) {
    host.textContent = "";
    if (sre.fetch_error) setUpkeepLine(host, "Could not ask the add-on: " + sre.fetch_error, true);
    if (sre.running) setUpkeepLine(host, "Reading the log and the mesh…");
    if (sre.last_error) setUpkeepLine(host, "The last run did not finish: " + sre.last_error, true);
    const last = sre.last;
    if (last) {
      const when = timeAgo(new Date(last.at * 1000).toISOString());
      setUpkeepLine(host, last.note ? `Last run ${when}: ${last.note}.`
        : `Last run ${when}: ${last.records} record${last.records === 1 ? "" : "s"} read, `
          + `${last.causes} cause${last.causes === 1 ? "" : "s"} found, `
          + `${last.filed} new, ${last.cleared} cleared.`);
    } else if (!sre.running && !sre.fetch_error) {
      setUpkeepLine(host, `It runs once a night, after ${fmtHour(3)}, and costs nothing on a quiet night.`);
    }
    $("#diagOvernightRun").disabled = !!sre.running;
  }
  const access = setUpkeep.access || {};
  const box = $("#diagAccess");
  if (box) {
    box.textContent = "";
    if (access.fetch_error) setUpkeepLine(box, "Could not ask the add-on: " + access.fetch_error, true);
    if (access.running) setUpkeepLine(box, "Reviewing…");
    if (access.last_error) setUpkeepLine(box, "The last review did not finish: " + access.last_error, true);
    if (access.sentence) {
      box.appendChild(el("p", "upsentence", access.sentence));
      if (access.at) {
        setUpkeepLine(box, "Reviewed " + timeAgo(new Date(access.at * 1000).toISOString()));
      }
    } else if (!access.running && !access.fetch_error) {
      setUpkeepLine(box, "A sentence once a week about users, what voice can reach and "
        + "add-on privileges.");
    }
    if (access.open) {
      setUpkeepLine(box, `${access.open} security finding${access.open === 1 ? "" : "s"} `
        + "waiting on you.");
    }
    $("#diagAccessRun").disabled = !!access.running;
  }
}

async function loadDiagUpkeep() {
  const get = (path) => api(path).catch((e) => ({ fetch_error: e.message }));
  const [sre, access] = await Promise.all([get("api/sre"), get("api/access")]);
  setUpkeep.sre = sre;
  setUpkeep.access = access;
  renderDiagUpkeep();
  clearTimeout(setUpkeep.poll);
  if ((sre && sre.running) || (access && access.running)) {
    setUpkeep.poll = setTimeout(() => {
      if ($("#setModal").classList.contains("open")) loadDiagUpkeep();
    }, 3000);
  }
}

async function runDiagUpkeep(btn, path, said) {
  btn.disabled = true;
  try {
    await api(path, { method: "POST" });
    toast(said);
  } catch (e) {
    toast(e.message || "that didn't work");
  }
  loadDiagUpkeep();
}

$("#diagOvernightRun").addEventListener("click", () => runDiagUpkeep(
  $("#diagOvernightRun"), "api/sre/run", "Checking — anything it finds arrives as a card"));
$("#diagAccessRun").addEventListener("click", () => runDiagUpkeep(
  $("#diagAccessRun"), "api/access/run", "Reviewing…"));

// ------------------------------------------ Memory › Knowledge: the document
// The memory document and the queue waiting to be filed into it. They were
// ⚙ › Memory — a second place for what brAIn remembers beside Knowledge,
// and the owner could not tell the two apart — so they are a fold on
// Knowledge now. The queue files itself once a day (sooner when it grows),
// so there is no button to force a pass here — only a read-only list and
// its count, read in one call so the two cannot disagree. The document is
// edited in place: Edit opens it as text and Save writes it back, and a
// pass that lands while you are editing never overwrites the box, nor the
// box the pass: Save says what it was edited from, and what was filed
// meanwhile is put into the box for a look. Read when the fold opens and at
// Edit, never before: it is the whole document.
// `kDoc` is declared with the fold handlers above, which can run first.

async function loadKnowledgeDoc() {
  let data;
  try {
    data = await api("api/knowledge");
  } catch (e) {
    $("#kDocView").textContent = "Could not read memory: " + e.message;
    return false;
  }
  const items = data.inbox || [];
  const pending = Number(data.inbox_pending);
  const count = Number.isFinite(pending) ? pending : items.length;
  $("#kDocCount").textContent = String(count);
  const queue = $("#kDocQueue");
  queue.textContent = "";
  if (!items.length) {
    queue.appendChild(el("p", "hint tight", "Nothing waiting."));
  }
  items.slice().reverse().forEach((f) => queue.appendChild(makeQueuedRow(f)));
  const hidden = Math.max(0, count - items.length);
  if (hidden) queue.appendChild(el("p", "hint tight", `…and ${hidden} more waiting.`));
  if (kDoc.editing) return true;
  kDoc.text = data.shared_memory || "";
  const view = $("#kDocView");
  if (kDoc.text.trim()) {
    view.innerHTML = mdToHtml(kDoc.text);
  } else {
    view.textContent = "Nothing learned yet. Edit starts the document.";
  }
  return true;
}

// The box after a pass changed the document under it: every line the pass
// added, after the line it follows there, and every line it took out that
// you had not touched taken out here too. Your own changes stay.
function mergeMemoryDoc(base, mine, theirs) {
  const was = new Set(base.split("\n"));
  const now = theirs.split("\n");
  const kept = new Set(now);
  const out = mine.split("\n").filter((l) => !l.trim() || !was.has(l) || kept.has(l));
  now.forEach((line, i) => {
    if (!line.trim() || was.has(line) || out.includes(line)) return;
    let at = -1;
    for (let j = i - 1; j >= 0 && at < 0; j--) {
      if (now[j].trim()) at = out.lastIndexOf(now[j]);
    }
    out.splice(at < 0 ? out.length : at + 1, 0, ...(line.startsWith("#") ? ["", line] : [line]));
  });
  return out.join("\n");
}

function kDocEditing(on) {
  kDoc.editing = on;
  kDoc.dirty = false;
  $("#kDocTa").classList.toggle("hidden", !on);
  $("#kDocView").classList.toggle("hidden", on);
  $("#kDocEdit").classList.toggle("hidden", on);
  $("#kDocExport").classList.toggle("hidden", on);
  $("#kDocSave").classList.toggle("hidden", !on);
  $("#kDocCancel").classList.toggle("hidden", !on);
}

$("#kDocEdit").addEventListener("click", async () => {
  const btn = $("#kDocEdit");
  btn.disabled = true;
  const read = await loadKnowledgeDoc();
  btn.disabled = false;
  if (!read) return;
  $("#kDocTa").value = kDoc.text.trim() ? kDoc.text
    : (typeof MEM_TEMPLATE === "string" ? MEM_TEMPLATE : "# Home Memory\n");
  kDocEditing(true);
  $("#kDocTa").focus();
});
$("#kDocTa").addEventListener("input", () => { kDoc.dirty = true; });
$("#kDocCancel").addEventListener("click", () => {
  if (kDoc.dirty && !window.confirm("Discard your unsaved memory edits?")) return;
  kDocEditing(false);
  loadKnowledgeDoc();
});
$("#kDocSave").addEventListener("click", async () => {
  const text = $("#kDocTa").value;
  const btn = $("#kDocSave");
  btn.disabled = true;
  try {
    await api("api/memory", { method: "PUT",
      body: JSON.stringify({ text, base: kDoc.text }) });
    kDoc.text = text;
    kDocEditing(false);
    toast("Memory saved");
    loadKnowledgeDoc();
    loadContextMap();
  } catch (e) {
    if (e.status !== 409) { toast(e.message); return; }
    try {
      const newer = (await api("api/knowledge")).shared_memory || "";
      $("#kDocTa").value = mergeMemoryDoc(kDoc.text, text, newer);
      kDoc.text = newer;
      toast("Not saved yet: brAIn changed the document while you were editing. "
        + "Its changes are in the box with yours. Look it over and Save again.");
    } catch (err) {
      toast(err.message);
    }
  } finally {
    btn.disabled = false;
  }
});

// ------------------------------- Memory › Knowledge: what brAIn brings
// The owner: "It's not clear to me what is imported on each new
// conversation vs what's in knowledge." /api/memory/context answers it from
// the builders that make each run (context_map.py): per kind of run, what it
// is handed at the start, what it is handed with each message, and what it
// may look up. Sizes are what they are right now; "up to" is a cap the
// builder holds to. The page only draws what came back — no sentence here
// names a size or a tool of its own, so nothing drifts from the code.
// `ctxState` is declared with the fold handlers above.

function ctxSize(p) {
  const kb = p.bytes >= 1024 ? `${(p.bytes / 1024).toFixed(1)} KB` : `${p.bytes} bytes`;
  if (!p.bytes && !p.upto) return "nothing";
  return `${p.upto ? "up to " : ""}${kb} · about ${p.tokens.toLocaleString()} tokens`;
}

async function loadContextMap() {
  try {
    ctxState.data = await api("api/memory/context");
  } catch (e) {
    ctxState.data = { error: e.message };
  }
  paintContextMap();
}

function paintContextMap() {
  const d = ctxState.data;
  const meta = $("#kDocMeta");
  if (d && d.memory && meta) {
    const m = d.memory;
    meta.textContent = m.waiting
      ? `${m.waiting} fact${m.waiting === 1 ? "" : "s"} waiting to be written in`
      : (m.document_bytes ? "Up to date" : "Nothing yet");
  }
  const box = $("#kCtxRun");
  const kinds = $("#kCtxKinds");
  if (!box || !kinds) return;
  box.textContent = "";
  kinds.textContent = "";
  if (!d) { box.appendChild(el("p", "hint", "Reading…")); return; }
  if (d.error) { box.appendChild(el("p", "hint", "Could not read it: " + d.error)); return; }
  const runs = d.runs || [];
  if (!runs.some((r) => r.key === ctxState.run)) ctxState.run = (runs[0] || {}).key;
  runs.forEach((r) => {
    const b = el("button", "pill", r.title);
    b.type = "button";
    b.setAttribute("role", "tab");
    b.dataset.run = r.key;
    b.setAttribute("aria-selected", r.key === ctxState.run ? "true" : "false");
    b.classList.toggle("active", r.key === ctxState.run);
    b.addEventListener("click", () => { ctxState.run = r.key; paintContextMap(); });
    kinds.appendChild(b);
  });
  const run = runs.find((r) => r.key === ctxState.run);
  if (!run) return;
  box.appendChild(el("p", "kctxwhen", run.when));
  const list = (title, parts) => {
    if (!parts.length) return;
    box.appendChild(el("h4", "kctxhead", title));
    const ul = el("ul", "kctxparts");
    parts.forEach((p) => {
      const li = el("li", "kctxpart");
      li.dataset.part = p.key;
      const top = el("div", "kctxtop");
      top.appendChild(el("span", "kctxlabel", p.label));
      top.appendChild(el("span", "kctxsize", ctxSize(p)));
      li.appendChild(top);
      const line = el("p", "kctxabout", p.about || "");
      if (p.sec === "knowledge") {
        line.appendChild(document.createTextNode(" "));
        const a = el("a", "linkish", "Open the document");
        a.href = "#";
        a.addEventListener("click", (ev) => { ev.preventDefault(); openKnowledgeFold("kDocFold"); });
        line.appendChild(a);
      } else if (p.sec && p.change) {
        line.appendChild(document.createTextNode(" Changed in "));
        const a = el("a", "linkish", p.change);
        a.href = "#";
        a.addEventListener("click", (ev) => {
          ev.preventDefault();
          openSettings().then(() => showSettingsSection(p.sec)).catch(() => {});
        });
        line.appendChild(a);
        line.appendChild(document.createTextNode("."));
      }
      li.appendChild(line);
      ul.appendChild(li);
    });
    box.appendChild(ul);
  };
  list("Given at the start", run.given || []);
  list(run.key === "voice" ? "With each request" : "With each message", run.each_time || []);
  box.appendChild(el("h4", "kctxhead", "Looks up while it works"));
  box.appendChild(el("p", "kctxabout", run.looks_up.summary));
  if ((run.looks_up.groups || []).length) {
    const tools = el("ul", "kctxtools");
    run.looks_up.groups.forEach((g) => {
      const li = el("li", "kctxtool", `${g.label} (${g.count})`);
      li.title = g.tools.join(", ");
      tools.appendChild(li);
    });
    box.appendChild(tools);
  }
  const m = d.memory || {};
  const facts = $("#kCtxFacts");
  if (facts) {
    facts.textContent = `The ${Number(m.facts || 0).toLocaleString()} facts below are what `
      + "brAIn looks things up in: a card, a first look and an investigation are handed "
      + "the facts about what they are about, the chat is handed the ones that match each "
      + "message, and every run with tools can search them with recall. What brAIn "
      + "learns waits to be filed, is written into the memory document once a day and "
      + "is kept as a fact; a fact whose line you delete from the document is forgotten.";
  }
}

// Open one of Knowledge's folds and bring it into view — the way in from a
// link elsewhere (⚙ › Memory's old address, Ask's ⋯).
function openKnowledgeFold(id, run) {
  if (run) ctxState.run = run;
  if (currentView !== "memory") switchView("memory");
  const fold = document.getElementById(id);
  const name = fold && fold.querySelector(".kfoldname");
  if (!name) return;
  // The upkeep folds sit inside Tools: it opens first so the one asked for shows.
  const tools = fold.closest("#kToolsBody");
  if (tools && tools.hidden) document.querySelector("#kToolsFold .kfoldname").click();
  if (name.getAttribute("aria-expanded") !== "true") name.click();
  if (id === "kCtxFold") paintContextMap();
  fold.scrollIntoView({ block: "start" });
}

$("#chatBrings")?.addEventListener("click", () => openKnowledgeFold("kCtxFold", "conversation"));

// ------------------------------------------------- ⚙ → Sources: calendars
// Which calendars brAIn may read for what is coming up. Off until somebody
// ticks one: a calendar is the most personal thing a house holds. Its
// safety note is on the page beside the list, never behind anything.
const setCalendarsState = { data: null, saving: false, want: null };

async function loadSetCalendars() {
  const host = $("#setCalendars");
  if (!host) return;
  if (setCalendarsState.data) { renderSetCalendars(); return; }
  try {
    setCalendarsState.data = await api("api/occasions");
  } catch (e) {
    host.textContent = "Could not read the calendars: " + e.message;
    return;
  }
  renderSetCalendars();
}

function renderSetCalendars() {
  const host = $("#setCalendars");
  const data = setCalendarsState.data || {};
  const chosen = new Set(data.calendars || []);
  // One that is ticked and not in the house just now keeps its box, or the
  // next save would drop it.
  const there = (data.available || []).map((c) => c.entity_id);
  const available = (data.available || []).concat([...chosen]
    .filter((id) => !there.includes(id)).map((id) => ({ entity_id: id })));
  host.textContent = "";
  if (!available.length) {
    host.appendChild(el("p", "hint tight", "No calendars found in Home Assistant."));
    return;
  }
  available.forEach((cal) => {
    const label = el("label", "setcam");
    const tick = document.createElement("input");
    tick.type = "checkbox";
    tick.className = "tog";
    tick.checked = chosen.has(cal.entity_id);
    tick.dataset.cal = cal.entity_id;
    tick.addEventListener("change", saveSetCalendars);
    label.appendChild(tick);
    label.appendChild(el("span", null, cal.name || cal.entity_id));
    host.appendChild(label);
  });
}

async function saveSetCalendars() {
  const st = setCalendarsState;
  let stored = (st.data && st.data.calendars) || [];
  st.want = [...document.querySelectorAll("#setCalendars input[data-cal]")]
    .filter((t) => t.checked).map((t) => t.dataset.cal);
  if (st.data) st.data.calendars = st.want;
  // A tick made while one is being saved is saved right after it.
  if (st.saving) return;
  st.saving = true;
  try {
    while (st.want) {
      const picked = st.want;
      st.want = null;
      await api("api/settings", { method: "PUT",
        body: JSON.stringify({ occasion_calendars: picked }) });
      stored = picked;
    }
    toast(stored.length ? "brAIn will read those calendars tonight."
      : "brAIn will not read any calendar.");
  } catch (err) {
    toast("Could not save: " + err.message);
    st.want = null;
    // The boxes go back to what is stored: an unticked one that is still
    // read is the one thing this list may not show.
    if (st.data) {
      st.data.calendars = stored;
      renderSetCalendars();
    }
  } finally {
    st.saving = false;
  }
}

// ---------------------------------------------------------- ⚙ → Guide
// The docs, by group. Help left the tab bar (it is not a daily job), so
// this is the way in: each group opens the docs pane at its first page.
function renderSetGuide() {
  const nav = $("#setGuide");
  if (!nav || nav.childElementCount) return;
  docGroups().forEach((g) => {
    const link = el("a", "setguidelink", g.name);
    link.href = "#";
    link.appendChild(el("span", "setguidesub", g.sections.map((x) => x.title)
      .slice(0, 3).join(" · ") + (g.sections.length > 3 ? " …" : "")));
    link.addEventListener("click", (ev) => {
      ev.preventDefault();
      openGuide(g.sections[0].id);
    });
    nav.appendChild(link);
  });
}

function openGuide(sectionId) {
  closeBox("#setModal");
  switchView("docs");
  if (sectionId) selectDocs(sectionId);
  window.scrollTo(0, 0);
}

// Delegated, because the diagnostics body is rebuilt on every open.
document.addEventListener("click", async (e) => {
  const btn = e.target.closest && e.target.closest("#tripwireMake");
  if (!btn) return;
  btn.disabled = true;
  try {
    const r = await api("api/security/honeytoken", { method: "POST" });
    toast(r.created ? "Tripwire made — nothing should ever act on it"
                    : "The tripwire is already there");
    loadDiagnostics();
  } catch (err) {
    toast("Could not make the tripwire: " + err.message);
    btn.disabled = false;
  }
});


// ---------------------------------------------- ideas: the reason a no
//
// "Not for this house" took nothing but the title, so the next pass was
// told only that ONE wording had been turned down and could offer the
// same kind of card under another — "we don't care about standby power"
// is a sentence that rules out a family of ideas, and nothing on the page
// could carry it. The route always took a reason (`ideas.dismiss`); this
// is the box. It opens IN PLACE of the buttons, inside the card, for the
// reason every other reason box in the panel does — you are explaining
// this card and it has to stay on screen while you write — and it is never
// required: an empty box is a plain dismissal, because a mandatory field
// fills with "no".
function ideaReasonBox(idea, card, actions) {
  if (card.querySelector(".propnote")) return;
  actions.classList.add("hidden");
  const box = el("div", "propnote ideanote");
  const area = el("textarea");
  area.placeholder = "Why not? (optional — it rules out cards like this one, "
    + "not just this title)";
  area.rows = 2;
  area.maxLength = 200;
  box.appendChild(area);
  const row = el("div", "propbtns");
  const send = el("button", "btn small", "Ignore");
  const back = el("button", "btn small ghost", "Back");
  send.addEventListener("click", async () => {
    send.disabled = true;
    back.disabled = true;
    const reason = area.value.trim();
    try {
      takeIdeas(await api(`api/idea/${idea.id}/dismiss`, {
        method: "POST", body: JSON.stringify({ reason }) }));
      renderIdeas();
      toast(reason ? "Won't suggest that, or anything like it"
        : "Won't suggest that again");
    } catch (err) {
      send.disabled = false;
      back.disabled = false;
      toast(err.message || "that didn't work");
    }
  });
  back.addEventListener("click", () => {
    box.remove();
    actions.classList.remove("hidden");
  });
  row.append(send, back);
  box.appendChild(row);
  card.appendChild(box);
  area.focus();
}


// ---------------------------------------------------------------------------
// The deep review (House → Knowledge). The one run on the top tier, and only
// by a press: the button says what it will roughly cost before it is
// pressed (an estimate read off the reviews this house has already paid
// for, and a first guess before there are any), and what the review said
// stays here to be read. It files nothing on any other tab.
// ---------------------------------------------------------------------------
const reviewState = { data: null, error: "", timer: null, pressing: false };

async function refreshDeepReview() {
  try {
    reviewState.data = await api("api/deep-review");
    reviewState.error = "";
  } catch (e) {
    reviewState.error = "Could not read the deep review: " + e.message;
  }
  renderDeepReview();
  // While one is running the tab watches for it landing — and only while
  // the tab is the one on screen: a poll behind a pane nobody is looking at
  // is a request per minute for an answer nobody will read.
  clearTimeout(reviewState.timer);
  if (reviewState.data && reviewState.data.running && currentView === "memory") {
    reviewState.timer = setTimeout(refreshDeepReview, 8000);
  }
}

function reviewCostText(est) {
  // The price, in the one unit a person can weigh: a share of the session
  // window it spends. Tokens, the model and how the estimate was made are
  // in the button's tooltip, for whoever wants them.
  if (!est || !Number(est.tokens)) return "";
  if (est.percent !== null && est.percent !== undefined) {
    return `~${est.percent}% of a session`;
  }
  return `~${Math.max(1, Math.round(Number(est.tokens) / 1000))}k tokens`;
}

function reviewDate(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return shortDate(n);
}

const REVIEW_KIND_WORD = {
  problem: "Problem", opportunity: "Could be better",
  question: "Worth asking", working: "Working well",
};

function renderDeepReview() {
  const box = $("#kReview");
  if (!box) return;
  box.textContent = "";
  if (reviewState.error) {
    box.appendChild(el("p", "kbrieftext off", reviewState.error));
    return;
  }
  const d = reviewState.data;
  if (!d) return;

  // Run sits on the folded line, beside the name; the price and when it
  // last ran are the line's own words, so it is weighed before the press.
  const runHost = $("#kReviewRun");
  if (runHost) runHost.textContent = "";
  const meta = $("#kReviewMeta");
  if (meta) {
    const last = d.latest ? `Last ${reviewDate(d.latest.at)}` : "Not run yet";
    const cost = d.running ? `started ${agoAt(d.started_at)}` : reviewCostText(d.estimate);
    meta.textContent = d.authenticated ? [last, cost].filter(Boolean).join(" · ")
      : "Sign in to Claude in Settings › Account first";
  }
  const run = el("div", "kreviewrun");
  const btn = el("button", "btn small", d.running ? "Running…" : "Run");
  btn.type = "button";
  btn.disabled = Boolean(d.running) || reviewState.pressing || !d.authenticated;
  const est = d.estimate || {};
  tip(btn, "Claude's top model reads the whole house with read-only tools and "
    + "says what it adds up to. It changes nothing and files nothing."
    + (Number(est.tokens) ? ` About ${Math.round(Number(est.tokens) / 1000)}k `
      + `tokens — an estimate: ${est.basis}.` : ""));
  btn.addEventListener("click", () => runDeepReview(btn));
  run.appendChild(btn);
  (runHost || box).appendChild(run);

  if (!d.authenticated) {
    // A press to where the sign-in is, not a path to go and find it.
    const line = el("p", "kbrieftext off kreviewsignin");
    line.appendChild(el("span", null, "Connect your Claude account first."));
    const go = el("button", "btn small", "Sign in");
    go.type = "button";
    go.addEventListener("click", () => openSettingsAt("setsecAccount"));
    line.appendChild(go);
    box.appendChild(line);
  }
  if (d.last_error) {
    box.appendChild(el("p", "kbrieftext off",
      `The last review did not finish: ${d.last_error}`));
  }
  if (d.error) box.appendChild(el("p", "kbrieftext off", d.error));

  const r = d.latest;
  if (!r) return;
  box.appendChild(el("div", "kbriefwhen", reviewDate(r.at)));
  if (r.note) box.appendChild(el("p", "kbrieftext off", String(r.note)));
  if (r.summary) box.appendChild(el("p", "kbrieftext", r.summary));
  if (r.one_thing) {
    const one = el("div", "kreviewone");
    one.appendChild(el("div", "kreviewlabel", "The one thing this month"));
    one.appendChild(el("p", "kbrieftext", r.one_thing));
    box.appendChild(one);
  }
  const obs = Array.isArray(r.observations) ? r.observations : [];
  if (obs.length) {
    const list = el("ul", "kreviewobs");
    obs.forEach((o) => {
      const li = el("li", "kreviewob");
      li.appendChild(el("div", "kreviewlabel",
        REVIEW_KIND_WORD[o.kind] || "Problem"));
      li.appendChild(el("div", "kreviewtitle", prettyText(String(o.title || ""))));
      if (o.detail) li.appendChild(el("p", "kreviewdetail", prettyText(String(o.detail))));
      list.appendChild(li);
    });
    box.appendChild(list);
  }
  const older = Array.isArray(d.history) ? d.history : [];
  if (older.length) {
    box.appendChild(el("p", "kreviewcost",
      "Earlier: " + older.map((h) => reviewDate(h.at)).filter(Boolean).join(", ")));
  }
}

async function runDeepReview(btn) {
  reviewState.pressing = true;
  if (btn) btn.disabled = true;
  try {
    const resp = await fetch("api/deep-review/run", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    let body = {};
    try { body = await resp.json(); } catch (e) { body = {}; }
    if (!resp.ok) {
      toast(body.error || `Could not start a review (HTTP ${resp.status})`);
    } else {
      reviewState.data = body;
      toast("Reviewing the house — it lands under Memory in a few minutes");
    }
  } catch (e) {
    toast(e.message);
  } finally {
    reviewState.pressing = false;
    refreshDeepReview();
  }
}


// ---------------------------------------------------------------------------
// ⚙ → Cameras. One tick per camera brAIn may look at
// on its own; empty until somebody ticks one. Read when the section opens,
// never on the way into the dialog, and saved through the ordinary
// settings PUT, so there is one route that changes a setting.
// ---------------------------------------------------------------------------
let camerasLoaded = false;

async function loadCameras() {
  if (camerasLoaded) return;
  camerasLoaded = true;
  const box = $("#setCameras");
  if (!box) return;
  try {
    renderCameras(await api("api/cameras"));
  } catch (e) {
    camerasLoaded = false;
    box.textContent = "Could not read your cameras: " + e.message;
  }
}

function renderCameras(data) {
  const box = $("#setCameras");
  if (!box) return;
  box.textContent = "";
  const every = Array.isArray(data.cameras) ? data.cameras : [];
  // Turned off in Home Assistant, a camera has no picture and gets no switch.
  // One that is allowed is said apart, because it may be looked at again when
  // it is turned back on; any other is only counted.
  const all = every.filter((c) => c.there !== false);
  const off = every.filter((c) => c.there === false && c.allowed);
  const gone = every.filter((c) => c.there === false && !c.allowed && !isMapCamera(c)).length;
  // A robot vacuum publishes its floor map as a camera entity, and a house
  // with a few of them had nine "cameras" here that show no room at all.
  // Left out unless one is already ticked, because a tick nobody can see is
  // a tick nobody can take back.
  const cams = all.filter((c) => c.allowed || !isMapCamera(c));
  const maps = all.length - cams.length;
  if (!cams.length && !maps && !off.length && !gone) {
    box.appendChild(el("p", "hint tight", data.registry_read
      ? "This house has no cameras brAIn can see."
      : "brAIn has not read your devices yet — this list fills in after the first house check."));
    return;
  }
  cams.forEach((cam) => {
    const label = el("label", "check setcam");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = Boolean(cam.allowed);
    input.dataset.entity = cam.entity_id;
    input.addEventListener("change", saveCameras);
    label.appendChild(input);
    const words = el("span", null, cam.name || cam.entity_id);
    // Which device it is on and the room, so two cameras with one name are
    // told apart; what the name already says is not said again.
    const about = [];
    [cam.device, cam.area, cam.entity_id].forEach((part) => {
      const said = ` ${[cam.name, ...about].join(" ")} `.toLowerCase();
      if (part && !said.includes(` ${part} `.toLowerCase())) about.push(part);
    });
    if (about.length) words.appendChild(el("span", "subtext", about.join(" · ")));
    label.appendChild(words);
    box.appendChild(label);
  });
  if (maps) {
    box.appendChild(el("p", "hint tight", maps === 1
      ? "1 vacuum map is left out — it is published as a camera but shows no room."
      : `${maps} vacuum maps are left out — they are published as cameras but show no room.`));
  }
  off.forEach((cam) => {
    const row = el("div", "setcam camoff");
    row.dataset.entity = cam.entity_id;
    const words = el("span", null, cam.name || cam.entity_id);
    words.appendChild(el("span", "subtext", "Turned off or missing in Home Assistant, "
      + "so brAIn cannot look at it. Still allowed if it comes back."));
    const drop = el("button", "btn small", "Remove");
    drop.type = "button";
    drop.setAttribute("aria-label", `Stop allowing ${cam.name || cam.entity_id}`);
    drop.addEventListener("click", async () => {
      row.remove();
      await saveCameras();
    });
    row.append(words, drop);
    box.appendChild(row);
  });
  if (gone) {
    box.appendChild(el("p", "hint tight", gone === 1
      ? "1 camera turned off in Home Assistant is left out."
      : `${gone} cameras turned off in Home Assistant are left out.`));
  }
  const used = Number(data.used_today) || 0;
  const cap = Number(data.per_day) || 0;
  box.appendChild(el("p", "hint tight", data.error
    ? `brAIn will not look at any camera until it can count again: ${data.error}`
    : `Looked ${used} of ${cap} times today.`));
}

// A map, not a view: the object id says so (`camera.roborock_s7_map`,
// `camera.downstairs_map_2`), which is how vacuum integrations name them.
function isMapCamera(cam) {
  const object = String(cam.entity_id || "").split(".").pop();
  return /(^|_)map(_|$)/.test(object);
}

async function saveCameras() {
  const picked = [...document.querySelectorAll("#setCameras input[data-entity]")]
    .filter((i) => i.checked).map((i) => i.dataset.entity);
  // The allowed ones that are disabled have no switch, and stay allowed.
  const off = [...document.querySelectorAll("#setCameras .camoff")]
    .map((n) => n.dataset.entity);
  const saved = await saveSettings({ camera_confirm: [...picked, ...off] },
    picked.length ? `brAIn may look at ${picked.length} camera${picked.length > 1 ? "s" : ""}`
      : "brAIn will not look at any camera on its own");
  // Not saved: the ticks go back to the cameras brAIn may still look at.
  if (!saved) {
    camerasLoaded = false;
    loadCameras();
  }
}

