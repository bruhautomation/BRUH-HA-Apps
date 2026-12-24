// ------------------------------------------------------------- deep check
// `brain doctor --deep`, as ⚙ › Diagnostics › Run all tests. Fetched when
// pressed and while a run is in flight, and NEVER on a timer once it is
// done: a deep run is a handful of Claude turns, so a poll behind a closed
// page would be a question nobody asked with a bill attached to it.
//
// It used to be a Developer fold at the bottom of Diagnostics, rendered as
// a ✓/✗/– glyph beside each stage's name with the verdict in a line under
// the button. Now the answer is the header — "6 of 6 passed · 2 skipped",
// counted over the stages that RAN, because a stage skipped over a failed
// precondition or a switch that is off did not pass and did not fail — and
// each stage is a row saying which in a word, the reason in a sentence and
// the time it ran (`at`, stamped per stage by doctor.run_deep).
const DEEP_WORD = { ok: "Passed", failed: "Failed", skipped: "Skipped" };
let deepPoll = null;

function deepTime(stamp) {
  return stamp ? fmtWhen(stamp) : "";
}

// What each test is called to a person; the stage's own title is its
// engineering name ("Claude, no tools", "Analyst tools").
const DEEP_TITLES = {
  snapshot_claude: "Asking Claude a plain question",
  analyst_tools: "Reading the house",
  chat: "The chat in Ask",
  automation_task: "Tasks from automations",
  assist: "Voice answers",
  memory: "Remembering things",
  findings_undo: "Ending a problem, and taking it back",
  fixer_dry: "Making a change, and putting it back",
};

function deepRow(state, word, title, reason, detail, time, old) {
  return `<div class="testrow ${state}${old ? " old" : ""}"><span class="testword">${esc(word)}</span>`
    + `<div class="testmain"><div class="testtitle">${esc(title)}</div>`
    + (reason ? `<div class="testreason">${esc(reason)}</div>` : "")
    + (detail ? detailsFold(`<div class="hint tight">${esc(detail)}</div>`) : "")
    + `</div>`
    + (time ? `<span class="testtime">${esc(time)}</span>` : "")
    + `</div>`;
}

// "N of M passed", where M is the stages that ran; the skipped ones are
// said apart, never folded into the failures.
function deepCountLine(stages) {
  const ok = stages.filter((s) => s.state === "ok").length;
  const failed = stages.filter((s) => s.state === "failed").length;
  const skipped = stages.filter((s) => s.state === "skipped").length;
  let line = `${ok} of ${ok + failed} passed`;
  if (skipped) line += ` · ${skipped} skipped`;
  return { line, failed };
}

function renderDeep(d) {
  // The rehearsal and its clear-up take the same seat and are drawn in their
  // own section: here they only hold the button.
  const busy = !!d.running;
  if (d.kind && d.kind !== "deep") d = { ...d, running: false };
  const last = d.last || {};
  const stages = d.running ? (d.stages || []) : (last.stages || d.stages || []);
  const body = $("#deepBody");
  body.hidden = !stages.length && !d.running;
  const rows = stages.map((s) => deepRow(
    s.state || "",
    DEEP_WORD[s.state] || "—",
    DEEP_TITLES[s.name] || s.title || s.name,
    s.sentence || "",
    s.detail || "",
    deepTime(s.at || (d.running ? 0 : last.finished_at)),
    !d.running && resultIsOld(s.at || last.finished_at)));
  if (d.running) {
    // The catalog is what lets a stage that has not started yet be a row
    // rather than nothing: a list that grows from empty reads as a run
    // that is stuck on whatever it is doing.
    (d.stage_catalog || []).slice(stages.length).forEach((s, i) =>
      rows.push(deepRow("waiting", i === 0 && !d.queued ? "Running" : "Waiting",
                        DEEP_TITLES[s.name] || s.title, s.proves, "", "")));
  }
  let deepCounts = "";
  const sum = $("#deepSummary");
  if (sum) {
    if (stages.length && (d.running || last.finished_at)) {
      const c = deepCountLine(stages);
      const failedNames = stages.filter((x) => x.state === "failed")
        .map((x) => DEEP_TITLES[x.name] || x.title || x.name);
      const skipped = stages.filter((x) => x.state === "skipped").length;
      // One plain sentence: when it was last run and how it came out. The
      // count and every test are folded under it, for whoever wants them.
      let said;
      if (failedNames.length) said = `something did not work (${failedNames.join(", ")})`;
      else if (skipped) said = `everything that could be tried worked; ${skipped} part${skipped > 1 ? "s were" : " was"} left out`;
      else said = "everything worked";
      sum.textContent = d.running ? "Running the tests…" : lastRunLine(last.finished_at, said);
      const stale = !d.running && resultIsOld(last.finished_at);
      sum.classList.toggle("bad", c.failed > 0 && !stale);
      sum.classList.toggle("old", stale);
      sum.hidden = false;
      deepCounts = c.line;
    } else {
      sum.hidden = true;
    }
  }
  // A run in flight shows its rows as they come; a finished one folds them
  // under its sentence, so the page opens on the verdict and not on a list
  // of results that may be weeks old.
  const counts = deepCounts ? `<p class="hint tight">${esc(deepCounts)}</p>` : "";
  body.innerHTML = d.running ? rows.join("")
    : detailsFold(rows.join("") + counts, `Each test (${stages.length})`);
  // The summary already says when it last ran; this line is for a run in
  // flight and for an install that has never run one.
  $("#deepLast").textContent = d.running
    ? (d.queued ? "Waiting for brAIn to finish what it is doing. The tests start by themselves."
      : "This takes a few minutes.")
    : (last.finished_at ? "" : "Not run on this install yet.");
  $("#deepLast").hidden = !$("#deepLast").textContent;
  paintRunButton($("#deepRun"), $("#deepLast"), d.running ? 0 : last.finished_at, "Run all tests",
    "Test brAIn");
  $("#deepRun").disabled = busy;
}

function stopDeepPoll() {
  clearTimeout(deepPoll);
  deepPoll = null;
}

async function loadDeep(poll) {
  try {
    const d = await api("api/doctor/deep");
    renderDeep(d);
    if (d.running && poll) {
      clearTimeout(deepPoll);
      deepPoll = setTimeout(() => loadDeep(true), 3000);
    } else {
      clearTimeout(deepPoll);
      deepPoll = null;
    }
  } catch (e) {
    $("#deepLast").textContent = "Could not read the deep check: " + e.message;
  }
}

$("#deepRun").addEventListener("click", async () => {
  $("#deepRun").disabled = true;
  try {
    // A 409 means one is already going — which is an answer, not an error:
    // both presses are watching the same run.
    await api("api/doctor/deep", { method: "POST" });
    toast("Testing brAIn — it takes a few minutes");
  } catch (e) {
    toast(e.message);
  }
  loadDeep(true);
});

// -------------------------------------------------------------- rehearsal
// The consent step is the server's: a POST with no consent answers 428 with
// the exact list of what would be created, and this renders that list as
// the question. Nothing is created until the second POST.
let rehearsePoll = null;

const REHEARSAL_WORDS = {
  found: "Found, as it should be", missed: "Missed: brAIn did not spot it",
  clean: "Nothing reported, as it should be",
  "false positive": "Reported, though nothing was wrong",
};

function renderRehearsal(d) {
  const last = d.last || {};
  const body = $("#rehearseBody");
  const sum = $("#rehearseSum");
  const c = last.checks || {};
  const a = last.analyst || {};
  const clean = last.cleanup || {};
  const rows = [];   // what a person reads: each planted thing, and any problem
  const tech = [];   // the numbers and the housekeeping, behind the fold
  // A result a week old or more is history, not news: no alarm colour.
  const old = resultIsOld(last.finished_at);
  if (last.finished_at) {
    const planted = c.planted || 0;
    const missed = planted - (c.found || 0);
    const leftBehind = last.cleared && last.cleared.at ? !last.cleared.ok : !clean.ok;
    tech.push(diagRow("Checks",
      `${c.found || 0} of ${planted} test problems found`
      + (c.extra ? `, ${c.extra} reported that were not there` : ""),
      missed > 0 || !!c.extra));
    // Each planted thing by what it is, and the verdict in words: the
    // planted ids and the check ids are the record's, not the reader's.
    (c.rows || []).forEach((r) => rows.push(diagRow(
      r.name || "A test problem",
      esc(REHEARSAL_WORDS[r.verdict] || r.verdict || ""),
      !old && (r.verdict === "missed" || r.verdict === "false positive"))));
    tech.push(diagRow("Analyst", a.ran
      ? `found ${a.found || 0} of ${a.planted || 0}`
        + ` — recall ${Math.round((a.recall || 0) * 100)}%,`
        + ` precision ${Math.round((a.precision || 0) * 100)}%`
        + ` on ${esc(a.model || "the default model")}`
        // Which of the two paths produced the number. A card slides from
        // searching to the snapshot when the search runs out of room, so
        // a score with no note on how it was reached is one nobody can
        // compare against last month's.
        + (a.fallback
          ? ` <span class="hint">via the snapshot path — the search run `
            + `did not land${a.searched_error
              ? ` (${esc(a.searched_error)})` : ""}</span>`
          : "")
      : `did not run — ${esc(a.error || "unknown")}`, !a.ran));
    // What an earlier run left behind, and what this one had to take out
    // before it could start. Silent on a clean house — but never silent
    // when it removed something, because that line is the only evidence
    // a previous rehearsal failed to clean up.
    const swept = last.swept || {};
    if (swept.sentence) {
      tech.push(diagRow("Before starting", esc(swept.sentence), !swept.ran));
    }
    // A cleanup that failed is for the reader, in the open; one that worked
    // is housekeeping.
    (leftBehind ? rows : tech).push(diagRow("Cleanup", esc(clean.sentence || "?"), !clean.ok));
    // A sweep that ran afterwards is the newer claim about the house, and
    // it goes UNDER the cleanup rather than over it: the run's own failure
    // is the evidence a cleanup failed, and deleting it would leave the
    // record agreeing with itself about a problem that did happen.
    const cleared = last.cleared || {};
    if (cleared.at) {
      const took = (cleared.removed || []).length
        ? ` <span class="hint">took out ${esc((cleared.removed || []).join(", "))}</span>`
        : "";
      (cleared.ok ? tech : rows).push(diagRow("Cleared up since",
        (cleared.ok ? "nothing the rehearsal added is left"
          : "could not finish — " + esc((cleared.left || []).join(", ") || "?"))
        + took,
        !cleared.ok));
    }
    if (last.error) rows.push(diagRow("Error", esc(last.error), true));
    // One plain sentence first: when it was run and whether the checks did
    // their job.
    const bad = missed > 0 || !!c.extra || leftBehind || !!last.error;
    const said = last.error ? "the rehearsal could not finish"
      : missed > 0 ? `brAIn missed ${missed} of the ${planted} mistakes`
      : c.extra ? "brAIn reported a mistake that was not there"
      : leftBehind ? "brAIn spotted every mistake, but one of the automations it added is still in the house"
      : "brAIn spotted every mistake";
    // A developer's tool every household sees: a quiet "Last rehearsed N
    // days ago", with what it found then said only while it is recent — an
    // old verdict is history, behind the fold (#1299), never a bold warning.
    // An old date alone left somebody asking whether it mattered (#1504):
    // it says what to do about it, as advice, and that an old date is not
    // itself a problem (#1740).
    sum.textContent = old
      ? `Last rehearsed ${resultAge(last.finished_at)}. Nothing is wrong; run it `
        + "again now and then to make sure brAIn still spots mistakes."
      : `Last rehearsed ${resultAge(last.finished_at)}: ${said}.`;
    sum.classList.toggle("bad", bad && !old);
    sum.classList.remove("old");
    sum.classList.toggle("quiet", old);
  }
  sum.hidden = !last.finished_at;
  // "Each result" only over results: housekeeping alone is its own
  // "Details", never a fold whose whole content is another fold (#1120).
  body.innerHTML = rows.length
    ? detailsFold(rows.join("") + detailsFold(tech.join(""), "Details"),
      (c.rows || []).length ? `The ${c.rows.length} automations it added, and what brAIn said` : "What went wrong")
    : detailsFold(tech.join(""), "Details");
  body.hidden = !rows.length && !tech.length;
  const step = (d.progress || {}).step;
  const busy = !!(d.running || d.sweeping);
  $("#rehearseLast").textContent = busy && d.queued
    ? "Waiting for brAIn to finish what it is doing. This starts by itself."
    : d.sweeping
    ? "Clearing up…"
    : (d.running
      ? `Rehearsing — ${step || "starting"}…`
      : (last.finished_at ? "" : "Not rehearsed on this install yet."));
  // One verb, whatever the age: the line above says how old the result is.
  $("#rehearseRun").textContent = "Run";
  $("#rehearseRun").disabled = busy;
  // The button exists only while there is something for it to take out —
  // `leftovers` is the server's derivation, so this and the fault row in
  // the report cannot disagree about whether the house is clean.
  const left = d.leftovers || [];
  const sweep = $("#rehearseSweep");
  sweep.hidden = !left.length;
  sweep.disabled = busy;
  sweep.title = left.length
    ? "Still in the house: " + left.join(", ")
    : "";
}

async function loadRehearsal(poll) {
  try {
    const d = await api("api/doctor/rehearse");
    renderRehearsal(d);
    clearTimeout(rehearsePoll);
    rehearsePoll = (d.running || d.sweeping) && poll
      ? setTimeout(() => loadRehearsal(true), 3000) : null;
  } catch (e) {
    $("#rehearseLast").textContent = "Could not read the rehearsal: " + e.message;
  }
}

function stopRehearsePoll() {
  clearTimeout(rehearsePoll);
  rehearsePoll = null;
}

$("#rehearseRun").addEventListener("click", async () => {
  // The offer comes off the GET rather than off a POST this expects to
  // fail: the 428 is the API's contract for every other caller, and a
  // button that has to provoke an error to read a list is a button that
  // cannot tell a refusal from a network problem.
  let offer;
  try {
    offer = await api("api/doctor/rehearse");
  } catch (e) {
    toast(e.message);
    return;
  }
  if (offer.refused) { toast(offer.refused); return; }
  const lines = (offer.plan || []).map(
    (r) => `• ${r.id}\n    ${r.what}`).join("\n");
  const cannot = (offer.not_rehearsable || []).map(
    (r) => `• ${r.check} — ${r.why}`).join("\n");
  if (!window.confirm(
    "A rehearsal creates these in your Home Assistant, runs the checks and "
    + "the analyst against them, then removes them:\n\n" + lines
    + (cannot ? "\n\nIt cannot rehearse these in one pass:\n" + cannot : "")
    + "\n\nGo ahead?")) return;
  $("#rehearseRun").disabled = true;
  try {
    await api("api/doctor/rehearse",
      { method: "POST", body: JSON.stringify({ consent: true }) });
    toast("Rehearsal started — it writes to automations.yaml and takes it back out");
  } catch (e) {
    toast(e.message);
  }
  loadRehearsal(true);
});

// No confirmation, because nothing is created: this removes what the
// rehearsal's own leftovers scan already sees under `brain_test_*`, which
// is brAIn's own litter and the thing `brain doctor` sent you here about.
// Asking "are you sure you want to delete the thing you were just warned
// about" is the offer nobody can answer usefully.
$("#rehearseSweep").addEventListener("click", async () => {
  $("#rehearseSweep").disabled = true;
  try {
    await api("api/doctor/rehearse/sweep", { method: "POST" });
    toast("Clearing up what the last rehearsal left behind…");
  } catch (e) {
    toast(e.message);
  }
  loadRehearsal(true);
});

// ------------------------------------------------------- Claude account
// The panel could sign you in and could never show you what it had signed
// you in with, nor sign you out, nor share that login with the other BRUH
// add-ons — all three of which the terminal could do. So a login that died
// was answerable only from a command line, and `ha login --status` reported
// a perfectly good panel sign-in as "not set up" because it only ever read
// its own file.

function fmtSaved(epoch) {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  // No seconds: "3:52:44 PM" is precision nobody reads a sign-in date for.
  return isNaN(d.getTime()) ? "" : `${shortDate(epoch)}, ${fmtClock(epoch)}`;
}

// Where the credential in use came from. `source` is the field that makes a
// confusing report diagnosable — "the terminal works and the panel doesn't"
// is two stores answering differently, and nothing used to name them.
const AUTH_SOURCE = {
  local: ["Signed in here", "Stored by this panel, in the add-on's own storage."],
  shared: ["The shared login", "Published to /config for every BRUH add-on to read."],
  cli: ["Claude Code's own login", "From the panel's account sign-in, or `claude auth login` / `ha login` in a terminal."],
};

function renderAuthBox(a) {
  authState = a;
  const rows = [];
  const c = a.auth_check || {};
  if (!a.authenticated) {
    rows.push('<p class="authbad"><b>Not connected.</b> brAIn cannot analyze anything, '
      + "answer questions, or run the chat until it has a Claude credential.</p>");
  } else {
    // The answer first, in one line: signed in, and when a real Claude
    // turn last said so. Where the credential came from and the three
    // stores are the evidence, so they sit behind Details.
    const checked = c.checked_at ? ` · checked ${esc(fmtWhen(c.checked_at))}` : "";
    rows.push(`<p class="authline"><b>Signed in</b>${checked}</p>`);
  }

  // The verdict, in its own words. A credential that is *shaped* right is
  // not one that works, and the only liveness signal a pasted token has is
  // a 401 when something uses it — so what a real `claude -p` turn last
  // answered is the only honest line here.
  const verdict = {
    ok: ["ok", "Verified with Claude."],
    failed: ["bad", "Claude rejected it: " + (c.error || "no reason given")],
    unreachable: ["warn", "Couldn't reach Claude to check it"
      + (c.error ? ` (${c.error})` : "") + ". This is the network, not the "
      + "sign-in; brAIn checks again by itself."],
    checking: ["busy", "Verifying with Claude…"],
    unchecked: ["", "Not verified yet. Recheck asks Claude now."],
  }[c.state] || ["", "Not verified yet."];
  rows.push(`<p class="authverdict ${verdict[0]}">${esc(verdict[1])}</p>`);

  // Every store, not only the one that answered — the same reason
  // `ha login --status` reports three lines. A panel that can see only its
  // own file says "not signed in" to somebody who is.
  const st = a.stores || {};
  const store = (on, name, note) =>
    `<li class="${on ? "on" : "off"}">${on ? "✓" : "—"} ${esc(name)}`
    + (note ? ` <span class="subtext">${esc(note)}</span>` : "") + "</li>";
  const detail = [];
  if (a.authenticated) {
    const [where, why] = AUTH_SOURCE[a.source] || ["Signed in", ""];
    const kind = a.type === "api_key" ? "an Anthropic API key"
      : a.type === "cli_login" ? "a Claude Code session login"
      : "a Claude subscription token";
    const saved = fmtSaved(a.saved_at);
    detail.push(`<p><b>${esc(where)}</b>, using ${esc(kind)}.`
      + (saved ? ` Saved ${esc(saved)}.` : "")
      + `<br><span class="subtext">${esc(why)}</span></p>`);
  }
  detail.push("<ul class=\"authstores\">"
    + store(st.local && st.local.present, "This panel's own store", "/data/secrets")
    + store(st.cli && st.cli.present, "Claude Code's login",
            (st.cli && st.cli.present) ? "live (it refreshes itself)" : "none, or expired")
    + store(st.shared && st.shared.present, "Shared with other add-ons", "/config/.brain/secrets")
    + "</ul>");
  const wasOpen = !!document.querySelector("#authBody .authdetails[open]");
  rows.push(`<details class="authdetails"${wasOpen ? " open" : ""}>`
    + `<summary>Details</summary>${detail.join("")}</details>`);
  $("#authBody").innerHTML = rows.join("");

  // -- the sharing half: one switch, and a line that changes with it --
  const shared = !!(st.shared && st.shared.present);
  const tog = $("#authShareTog");
  tog.checked = shared;
  tog.disabled = !shared && !a.can_share;
  $("#authShareNote").textContent = shared
    ? "Other BRUH add-ons are using this login. The token stays valid until you "
      + "revoke it at claude.ai."
    : a.can_share
      ? "One sign-in for the whole family of add-ons."
      // The refusal that has to be a sentence: a Claude Code session token
      // is live, useful, and unshareable, and a switch that failed on press
      // would read as a broken feature rather than as a real distinction.
      : a.authenticated
        ? "This is Claude Code's own session login, which refreshes itself and cannot "
          + "be shared. Sign in again with a token to share one."
        : "Sign in first.";
  $("#authSignout").classList.toggle("hidden", !a.authenticated);
  renderSetSummaries();
}

let authState = null;

async function loadAuth() {
  $("#authBody").textContent = "Loading…";
  try {
    renderAuthBox(await api("api/auth"));
  } catch (e) {
    authState = null;
    $("#authBody").textContent = "Could not read the credential state: " + e.message;
  }
}

$("#authSignin").addEventListener("click", () => {
  closeBox("#setModal");
  openSignIn();
});

$("#authRecheck").addEventListener("click", async () => {
  try {
    await api("api/auth/recheck", { method: "POST" });
    toast("Asking Claude…");
    // The check is a real run and takes a moment; the verdict lands on the
    // status poll, so read it back rather than claiming an answer we do not
    // have yet.
    setTimeout(() => { loadAuth(); refreshStatus().catch(() => {}); }, 2500);
  } catch (e) { toast(e.message); }
});

$("#authShareTog").addEventListener("change", async () => {
  const tog = $("#authShareTog");
  const on = tog.checked;
  tog.disabled = true;
  try {
    renderAuthBox(await api(on ? "api/auth/share" : "api/auth/unshare", { method: "POST" }));
    toast(on ? "Shared — other BRUH add-ons will pick this login up" : "Stopped sharing");
  } catch (e) {
    tog.checked = !on;
    tog.disabled = false;
    toast(e.message);
  }
});

// Signing out while a shared copy exists and NOT removing it is a sign-out
// that does nothing: the server reads that file two branches below its own,
// so the next request reports you signed in again. The box is ticked and
// the sentence says what each choice leaves behind, rather than the panel
// deciding on somebody's behalf about the one file other add-ons read.
$("#authSignout").addEventListener("click", async () => {
  const shared = !!(authState && authState.stores
    && authState.stores.shared && authState.stores.shared.present);
  const msg = shared
    ? "Sign out of Claude?\n\nA copy of this login is shared with the other BRUH "
      + "add-ons. Press OK to remove that too (otherwise brAIn will simply read it "
      + "back and you will still be signed in).\n\nThe token stays valid at "
      + "claude.ai either way — revoke it there to end it for good."
    : "Sign out of Claude?\n\nThe token stays valid at claude.ai — revoke it there "
      + "to end it for good.";
  if (!confirm(msg)) return;
  try {
    await api("api/auth/logout", { method: "POST", body: JSON.stringify({ shared }) });
    closeBox("#setModal");
    state.showSignIn = false;
    await refreshStatus();
    render();
    toast("Signed out");
  } catch (e) { toast(e.message); }
});

// Opening the sign-in screen from anywhere: the chip, ⚙, or the gate.
//
// Through `renderIfChanged`, never a bare `renderAuth()`. A direct render
// paints the screen but leaves `lastRenderKey` holding the state from
// BEFORE it opened — so the poll that follows the sign-in computes a key
// equal to the stale one, skips the render, and the screen stays up over a
// credential that has just been accepted. The flag is in the key precisely
// so this bookkeeping is the render's job and not each caller's.
function openSignIn() {
  state.showSignIn = true;
  switchView("findings");
  resetSetupUI();
  renderIfChanged();
  window.scrollTo(0, 0);
}

$("#setupBack").addEventListener("click", async () => {
  state.showSignIn = false;
  // Same reason as openSignIn: the key has to move with the flag, or the
  // next poll reads a state the screen is no longer in.
  renderIfChanged();
  await refreshStatus().catch(() => {});
});

// The chip renders only for trouble (see renderAuth), so a press on it is
// always somebody answering that trouble.
$("#authChip").addEventListener("click", openSignIn);

$("#setEnabled").addEventListener("change", () =>
  saveSettings({ auto_enabled: $("#setEnabled").checked }));
// Switching it on records nothing that has already happened: the next card
// run is the first one captured, so the list is refreshed rather than
// expected to change.
$("#setCapture").addEventListener("change", async () => {
  await saveSettings({ capture: $("#setCapture").checked });
  loadCaptures();
});
$("#setPlan").addEventListener("change", () =>
  saveSettings({ plan: $("#setPlan").value }));
$("#setGatherMode").addEventListener("change", () =>
  saveSettings({ gather_mode: $("#setGatherMode").value }));
// A card's foot reads this back as either a countdown or a hold, so the
// status poll has to be told: switching to "always" clears every hold and
// leaving it on "changed" is what puts them there.
$("#setRefreshMode").addEventListener("change", async () => {
  await saveSettings({ refresh_mode: $("#setRefreshMode").value });
  await refreshStatus();
  render();
});
// Applies to the next switch rather than immediately: lowering it does not
// go round shutting conversations down, it means the next one you open
// closes the oldest idle one to make room. "" is No limit (null).
$("#setChatSessions").addEventListener("change", () => {
  const v = $("#setChatSessions").value;
  saveSettings({ chat_max_sessions: v ? Number(v) : null });
});
// One switch with two doors: saving it writes the add-on's own
// `dangerously_skip_permissions` option, so the Configuration tab moves with
// it, and the server republishes it to the file a terminal session reads
// when it starts. The chat picks it up on its next message. The toast says
// what changed and what did NOT: a terminal session already open keeps the
// setting it started with, in both directions, and "off" is the direction
// where saying otherwise would be a lie about something still acting.
function skipPermsToast(on, data) {
  const parts = [on
    ? "On — new terminal sessions and the chat's next message act without asking."
    : "Off — new terminal sessions and the chat's next message ask first."];
  const stale = skipPermsStale(data);
  if (stale) parts.push(stale);
  else parts.push("A chat answer already being written finishes first.");
  if ((data.saved_locally || []).includes("dangerously_skip_permissions")) {
    parts.push("Saved in brAIn only: the add-on's Configuration tab could not be updated.");
  }
  return parts.join(" ");
}

// The scale writes what the two switches wrote: "ask" turns both off, "act"
// turns skipping on and No limits off, and "free" turns No limits on and
// leaves skipping as it was. No limits is confirmed once in words; stepping
// back down is never asked about.
$("#setPermLevel").addEventListener("change", async () => {
  const sel = $("#setPermLevel");
  const was = sel.dataset.level || "ask";
  const level = sel.value;
  if (level === was) return;
  // After a refusal, show what is actually stored: ask the server, and fall
  // back to the previous value only if it cannot be read.
  const revert = async () => {
    try { renderSettingsForm(await api("api/settings")); return; } catch (e) { /* offline */ }
    sel.value = was;
    paintChoices("setPermLevel");
  };
  if (level === "free" && !window.confirm(
      "Turn on No limits? brAIn will be able to do " +
      "anything in your home and Home Assistant without asking, protected " +
      "entities and house rules included.")) {
    await revert();
    return;
  }
  const change = level === "ask" ? { dangerously_skip_permissions: false, yolo_mode: false }
    : level === "act" ? { dangerously_skip_permissions: true, yolo_mode: false }
    : { yolo_mode: true };
  const data = await saveSettings(change, (saved) => level === "free"
    ? "No limits is on: brAIn may do anything"
    : skipPermsToast(level === "act", saved));
  if (!data) { await revert(); return; }
});
$("#setTalkFirst").addEventListener("change", async () => {
  const box = $("#setTalkFirst");
  const on = box.checked;
  const data = await saveSettings({ talk_first: on },
    on ? "Requests that would be drafts go to the chat now" : "Requests become drafts to approve again");
  if (!data) box.checked = !on;
});
// Applied straight away rather than on the next status poll, so the Terminal
// tab has already changed by the time the dialog is closed — and through the
// same path as the tab's own switch, so changing it here carries the
// conversation too rather than being the one route that abandons it.
$("#setTerminalUi").addEventListener("change", async () => {
  const box = $("#setTerminalUi");
  await switchTermMode(box.value);
  // Asked first and answered no, or refused: the choice is what Ask opens as.
  box.value = chatState.session === "classic" ? "classic" : "chat";
});
$("#setBudget").addEventListener("input", () => {
  const v = Number($("#setBudget").value);
  renderBudgetWords(v, state.status && state.status.usage);
  $("#usageMark").style.left = Math.min(100, v) + "%";
  $("#usageMark").classList.toggle("hidden", v > 100);
});
$("#setBudget").addEventListener("change", () => {
  const v = Math.round(Number($("#setBudget").value));
  saveSettings(v > 100 ? { budget_no_limit: true }
                       : { budget_percent: v, budget_no_limit: false });
});
Object.entries(OPTION_FIELDS).forEach(([id, key]) => {
  $("#" + id).addEventListener("change", () => {
    const raw = $("#" + id).value.trim();
    let value = null;
    if (raw !== "") {
      value = Math.round(Number(raw));
      if (!isFinite(value)) { toast("Enter a number"); return; }
    }
    saveSettings({ [key]: value });
  });
});
$("#setModel").addEventListener("change", () => {
  const sel = $("#setModel");
  const custom = $("#setModelCustom");
  if (sel.value === CUSTOM_MODEL) {
    // reveal the free-text box; nothing is saved until it's filled in
    custom.classList.remove("hidden");
    custom.focus();
    return;
  }
  custom.classList.add("hidden");
  syncThinking(sel.value);
  saveSettings({ model: sel.value });
});
$("#setModelCustom").addEventListener("change", () =>
  saveSettings({ model: $("#setModelCustom").value.trim() }));
$("#setThinking").addEventListener("change", () =>
  saveSettings({ thinking: $("#setThinking").value }));

