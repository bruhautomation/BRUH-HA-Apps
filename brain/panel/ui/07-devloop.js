// ------------------------------------------------------- development loop
// ⚙ › Developer › Help develop brAIn (devloop/, DEVLOOP.md).
// Off for everyone. The token is sent once and never comes back: the server
// only says whether one is set. View is the first press on a report for the
// same reason it is on a capture: a Send you could not read is not consent.
const DEV_STATE_WORDS = {
  pending: "waiting for you", sent: "sent", discarded: "never sent",
};

// A `ready` row is one somebody pressed Send on (or review is off), and
// Send sends at once — so one still ready has been HELD, and the row says
// by what and what ends it. It read as a promise of a send, which the owner took
// for brAIn stalling. The day's cap is the commonest holder (`held`, off
// `_devloop_held`), a failed send the next; `capped` is the Send route's
// own count of what the cap held back on that press.
function devHeldReason(r, data, capped) {
  const s = data.settings || {};
  const st = data.status || {};
  const held = data.held || {};
  if (r && r.error) return "held: the send failed — " + r.error;
  if (st.error) return "held: " + st.error;
  if (!s.repo || !data.token_set) return "held: set a repository and a token to send";
  // Pictures, the canary and a comment on a filed issue are not new issues.
  const limited = !r || r.limited !== false;
  if (held.full && limited) {
    const limit = Number(held.limit) || 0;
    let when = "tomorrow";
    if (held.frees_at) {
      const d = new Date(held.frees_at * 1000);
      const time = fmtClock(held.frees_at);
      when = d.toDateString() === new Date().toDateString()
        ? time : `${WEEKDAY_WORDS[d.getDay()]} ${time}`;
    }
    return `held: today's limit of ${limit} new issue${limit === 1 ? "" : "s"} is used`
      + ` — goes out after ${when}, or raise Daily limits`;
  }
  if (capped && limited) return "held: today's limit of new issues is used — raise or clear Daily limits to send";
  if (st.sending) return "being sent now";
  return "queued: goes out on the next pass, within the hour";
}

const DEV_VERDICT_WORDS = {
  fixed: "fixed", declined: "declined", not_brain: "not brAIn's",
  duplicate: "duplicate", closed: "closed",
};

// One line per stream: what it filed and what the cloud said about it.
// Empty until something has been filed, because "0 filed" on every row of
// a loop that was switched on a minute ago says nothing.
function devUsefulness(u) {
  if (!u || !(u.filed || u.fixed || u.declined || u.not_brain || u.duplicate)) {
    return "";
  }
  const parts = [`${u.filed} filed`];
  for (const k of ["fixed", "declined", "not_brain", "duplicate"]) {
    if (u[k]) parts.push(`${u[k]} ${DEV_VERDICT_WORDS[k]}`);
  }
  return parts.join(" · ");
}

// The reports list (report #167: "getting massive… add filters and/or an
// archival system… submit multiple issues at the same time"). Every row
// says its status in words, two pill rows filter it by status and by kind,
// and fixed, closed and archived rows are off the default view. Archive is
// the panel's own note (`devloop_archive`); several rows can be ticked and
// sent in one press (`/api/devloop/send`). What the cloud did about a sent
// report is on its issue — the session that fixed it is not one brAIn can
// read — so the issue link is on the row and a line under the list says so.
const devQ = { status: "active", kind: "all", picked: new Set(), data: null };

const DEV_KINDS = { faults: "fault", ideas: "idea", gaps: "idea", design: "idea",
  look: "request", unmet: "request" };
const DEV_KIND_PILLS = [["all", "All"], ["fault", "Faults"], ["idea", "Ideas"],
  ["request", "Requests"], ["other", "Other"]];
const DEV_STATUS_PILLS = [["active", "Open and sent"], ["open", "Open"],
  ["sent", "Sent"], ["fixed", "Fixed"], ["closed", "Closed"], ["archived", "Archived"]];

function devKind(r) { return DEV_KINDS[r.stream] || "other"; }

// The status a row is in, as a filter key and in words.
function devStatus(r) {
  if (r.archived) {
    return { key: "archived", words: r.archived_why === "no longer seen"
      ? "Archived · no longer seen" : "Archived" };
  }
  // First: a Screens issue the cloud closed waits here again with new pictures.
  if (r.state === "pending") return { key: "open", words: "Open · waiting for you" };
  if (r.state === "ready") return { key: "open", words: "Open" };
  if (r.verdict && r.verdict !== "open") {
    const w = DEV_VERDICT_WORDS[r.verdict] || r.verdict;
    return { key: r.verdict === "fixed" ? "fixed" : "closed",
      words: w.charAt(0).toUpperCase() + w.slice(1) };
  }
  if (r.stood_down) return { key: "closed", words: "Not sent · the cloud said " + r.stood_down };
  if (r.state === "discarded") {
    return { key: "closed", words: r.issue ? "Not sent again" : "Never sent" };
  }
  if (r.state === "sent") {
    return { key: "sent", words: r.cleared_noted ? "Sent · no longer seen" : "Sent" };
  }
  return { key: "open", words: "Open" };
}

function devStatusMatch(key, want) {
  return want === "active" ? (key === "open" || key === "sent") : key === want;
}

function devPills(pills, current, counts, attr, label) {
  return `<div class="pillseg devfilter" role="group" aria-label="${esc(label)}">`
    + pills.filter(([k]) => k === "all" || k === current || counts[k])
      .map(([k, name]) => `<button type="button" class="pill${k === current ? " active" : ""}"`
        + ` ${attr}="${k}" aria-pressed="${k === current}">${esc(name)}`
        + ` <span class="pillcount">${counts[k] || 0}</span></button>`).join("")
    + `</div>`;
}

function devQueueRows(data) {
  const all = data.queue || [];
  if (!all.length) {
    return "<p class=\"hint tight\">Nothing queued. The next hourly pass files "
         + "whatever is on the fault list.</p>";
  }
  const rows = all.map((r) => ({ r, st: devStatus(r), kind: devKind(r) }));
  // Each pill row is counted under the other's choice, so a count is how
  // many that press shows.
  const statusCounts = {};
  const kindCounts = { all: 0 };
  rows.forEach(({ st, kind }) => {
    if (devQ.kind === "all" || kind === devQ.kind) {
      statusCounts[st.key] = (statusCounts[st.key] || 0) + 1;
      if (st.key === "open" || st.key === "sent") {
        statusCounts.active = (statusCounts.active || 0) + 1;
      }
    }
    if (devStatusMatch(st.key, devQ.status)) {
      kindCounts.all += 1;
      kindCounts[kind] = (kindCounts[kind] || 0) + 1;
    }
  });
  const shown = rows.filter(({ st, kind }) => devStatusMatch(st.key, devQ.status)
    && (devQ.kind === "all" || kind === devQ.kind));
  const live = new Set(all.map((r) => r.fp));
  devQ.picked.forEach((fp) => { if (!live.has(fp)) devQ.picked.delete(fp); });
  const sendable = (r) => r.state === "pending" || r.state === "ready";
  const picked = [...devQ.picked].filter((fp) => {
    const hit = all.find((r) => r.fp === fp);
    return hit && sendable(hit);
  });
  const canArchive = shown.some(({ st }) => st.key !== "archived");
  const bar = `<div class="row tight devbatch">`
    + `<button type="button" class="btn small primary" data-dev-send-picked`
    + `${picked.length ? "" : " disabled"}>Send ${picked.length || ""} ticked</button>`
    + (canArchive ? `<button type="button" class="btn small" data-dev-archive-shown>`
      + `Archive all shown</button>` : "")
    + `</div>`;
  const list = shown.map(({ r, st }) => {
    const when = r.last_seen
      ? timeAgo(new Date(r.last_seen * 1000).toISOString()) : "";
    const held = r.state === "ready" && st.key === "open"
      ? `<div class="hint tight devheld">${esc(devHeldReason(r, data))}</div>` : "";
    const link = r.issue_url
      ? ` · <a href="${esc(r.issue_url)}" target="_blank" rel="noopener">issue #${esc(String(r.issue))}</a>`
      : "";
    const err = r.error && r.state !== "ready"
      ? `<div class="hint tight">${esc(r.error)}</div>` : "";
    const tick = sendable(r)
      ? `<label class="devpick"><input type="checkbox" data-dev-pick="${esc(r.fp)}"`
        + `${devQ.picked.has(r.fp) ? " checked" : ""} aria-label="Tick to send"></label>` : "";
    return `<div class="drow" data-fp="${esc(r.fp)}"><div class="dk">${tick}`
      + `<span class="devstatus">${esc(st.words)}</span></div>`
      + `<div class="dv">${esc(r.where || "")}: ${esc(r.what || "")}`
      + ` <span class="hint tight">seen ${esc(when)}${link}</span>${held}${err}`
      + `<div class="row tight">`
      + `<button class="btn tiny" data-dev-view="${esc(r.fp)}">View</button>`
      + (r.state === "pending"
        ? `<button class="btn tiny" data-dev-send="${esc(r.fp)}">Send</button>` : "")
      + (st.key === "archived"
        ? `<button class="btn tiny" data-dev-unarchive="${esc(r.fp)}">Unarchive</button>`
        : `<button class="btn tiny" data-dev-archive="${esc(r.fp)}">Archive</button>`)
      + (sendable(r) ? `<button class="btn tiny" data-dev-discard="${esc(r.fp)}"`
        + ` aria-label="Never send this report">Delete</button>` : "")
      + `</div></div></div>`;
  }).join("");
  return devPills(DEV_STATUS_PILLS, devQ.status, statusCounts, "data-dev-status", "Status")
    + devPills(DEV_KIND_PILLS, devQ.kind, kindCounts, "data-dev-kind", "Kind")
    + bar
    + (list || `<p class="hint tight">Nothing here.</p>`)
    + `<p class="hint tight devissuehint">What was done about a sent report is`
    + ` written on its issue. The session that fixes it is not one brAIn can read.</p>`;
}

function devLookOutcome(last) {
  if (!last) return "";
  const asked = "“" + esc(last.topic || "") + "”";
  const filed = last.filed || [];
  if (!filed.length) {
    return asked + ": nothing was filed"
      + (last.error ? " (" + esc(last.error) + ")" : "") + ".";
  }
  return asked + " became " + filed.map((f) => {
    let state = f.state === "ready" ? "held — the queue below says why"
      : (DEV_STATE_WORDS[f.state] || f.state || "");
    if (f.verdict && f.verdict !== "open") {
      state = "closed · " + (DEV_VERDICT_WORDS[f.verdict] || f.verdict);
    }
    const name = esc(String(f.where || "").replace(/^Fix: /, ""));
    const link = f.issue_url
      ? `<a href="${esc(f.issue_url)}" target="_blank" rel="noopener">#${esc(String(f.issue))}</a> `
      : "";
    return `${link}${name} (${esc(state)})`;
  }).join("; ") + "." + (last.note ? " (" + esc(last.note) + ".)" : "");
}

function paintDevloop(data) {
  const s = data.settings || {};
  $("#setDevloop").checked = s.enabled === true;
  $("#devloopBody").hidden = s.enabled !== true;
  $("#devloopOffNote").hidden = s.enabled === true;
  $("#setDevReview").checked = s.review !== false;
  // Autopilot decides the switches below it, so they are shown and greyed
  // rather than hidden: what it turned on is still something to read.
  $("#setDevAutopilot").checked = s.autopilot === true;
  $("#setDevReview").disabled = s.autopilot === true;
  if (document.activeElement !== $("#devRepo")) $("#devRepo").value = s.repo || "";
  // Names typed and not saved yet outlive a repaint another switch caused.
  const names = $("#devNames");
  if (names.value === names.defaultValue) devNamesShow(s.names_out);
  $("#devToken").placeholder = data.token_set ? "saved — paste a new one to replace it"
                                              : "github_pat_…";
  $("#devForget").hidden = !data.token_set;
  const st = data.status || {};
  let line = "";
  if (!s.repo || !data.token_set) line = "Set a private repository and a token to send.";
  else if (st.error) line = st.error;
  else if (st.last_sweep) {
    line = "Last pass " + timeAgo(new Date(st.last_sweep * 1000).toISOString()) + ".";
  }
  // The loop's other end: when the cloud last closed one of this house's
  // reports (a cloud that has stopped answering is a date going stale, not
  // a silence), and the fixes this house has not installed yet — a fix
  // nobody installed is otherwise indistinguishable from one that held.
  if (s.repo && data.token_set && !st.error) {
    if (st.cloud_last_seen) {
      line += " The cloud last closed a report "
        + timeAgo(new Date(st.cloud_last_seen * 1000).toISOString()) + ".";
    }
    if (st.awaiting_update) {
      const n = st.awaiting_update;
      line += ` ${n} fixed report${n === 1 ? " waits" : "s wait"} for an update to brAIn `
        + `${st.awaiting_version || ""}`.trim() + ".";
    }
  }
  // Every place on the list taken by a report waiting to go: what came
  // after them was turned away, and only this line says so.
  if (st.refused) {
    line += ` The list is full: brAIn turned away ${st.refused} new report`
      + `${st.refused === 1 ? "" : "s"}. Send or delete some below to make room.`;
  }
  $("#devStatus").textContent = line.trim();
  $("#devEfficacy").innerHTML = devEfficacy(st.efficacy);
  devQ.data = data;
  $("#devQueue").innerHTML = devQueueRows(data);
  // One row per stream, from the server's own list: a switch, how often it
  // runs, and Run. A stream that is not built has no row rather than a
  // switch that does nothing. "What do you want to fix?" has its own box below.
  const on = s.streams || {};
  const sched = s.schedule || {};
  const hours = data.hours || [0, 1, 3, 6, 12, 24, 168];
  const last = (data.status || {}).last_run || {};
  const useful = (data.status || {}).usefulness || {};
  const slowed = (data.status || {}).slowed || {};
  const notes = data.notes || {};
  $("#devStreams").innerHTML = (data.streams || [])
    .filter((st) => st.name !== "look").map((st) => {
      let when = last[st.name]
        ? "ran " + timeAgo(new Date(last[st.name] * 1000).toISOString()) : "not run yet";
      const tally = devUsefulness(useful[st.name]);
      if (tally) when += " · " + tally;
      // Slowed by the cloud's verdicts: said, never silent, and undoable.
      const slow = slowed[st.name]
        ? `<div class="hint tight devslow">Slowed: ${esc(slowed[st.name].why || "")}.`
          + ` <button class="btn tiny" data-dev-unslow="${esc(st.name)}"`
          + ` aria-label="Put this stream back on its own schedule">Undo</button></div>`
        : "";
      const opts = hours.map((h) => `<option value="${h}"${sched[st.name] === h
        ? " selected" : ""}>${esc(DEV_HOURS[h] || h + " hours")}</option>`).join("");
      // A card: the stream's name and what it is for split at its colon,
      // the switch beside them, and how often and Run along the foot with
      // when it last ran — so a column of seven reads as seven of one thing.
      const colon = String(st.label || "").indexOf(": ");
      const name = colon > 0 ? st.label.slice(0, colon) : st.label;
      const about = colon > 0 ? st.label.slice(colon + 2) : "";
      return `<div class="setrow top devstream"><label class="check bigcheck">`
        + `<input class="tog" type="checkbox" data-dev-stream="${esc(st.name)}"`
        + `${on[st.name] ? " checked" : ""}${s.autopilot ? " disabled" : ""}><span><b>${esc(name)}</b>`
        + (about ? `<span class="subtext">${esc(about)}</span>` : "")
        + `</span></label>`
        + `<div class="devstreamfoot"><span class="devstreamwhen">${esc(when)}</span>`
        + `<select class="sel" data-dev-hours="${esc(st.name)}"`
        + ` aria-label="How often ${esc(name)} runs"${s.autopilot ? " disabled" : ""}>${opts}</select>`
        + `<button class="btn tiny" data-dev-run="${esc(st.name)}"`
        + `>Run ${esc(name)}</button></div>${slow}`
        + (notes[st.name] ? `<div class="hint tight">${esc(notes[st.name])}</div>` : "")
        + `</div>`;
    }).join("");
  $("#devWalks").innerHTML = (data.walks || []).map(devWalkRow).join("");
  const looks = data.looks || {};
  // Where the last request went: each report it became, its issue, and
  // what the cloud said when it closed it. "Sent" alone could not tell a
  // filed request from one that came back empty.
  $("#devLookState").innerHTML = looks.running
    ? "Working on: " + esc(looks.running)
    : devLookOutcome(looks.last);
  $("#devLookRun").disabled = !!looks.running;
  if (document.activeElement !== $("#devCapIssues")) {
    // 0 is no limit (#797), shown as the empty field's "No limit".
    $("#devCapIssues").value = Number(s.max_issues_per_day) > 0 ? s.max_issues_per_day : "";
  }
  if (document.activeElement !== $("#devCapRuns")) {
    $("#devCapRuns").value = s.max_runs_per_day ?? 4;
  }
}

// One app the Walkthrough may look at (`_devloop_walk_rows`): its switch,
// what brAIn can open of it, when it was last looked at and what came of
// that, and a button to look at it now. Autopilot does not hold these switches: they are the
// owner's, because a look at an app nobody uses is a run spent on nothing.
// An app that is not installed says so and can be neither switched on nor
// looked at.
const devCap = (s) => String(s || "").replace(/^./, (c) => c.toUpperCase());

function devWalkRow(w) {
  const about = !w.installed ? (w.why === "not installed" ? "Not installed" : devCap(w.why || "Not here"))
    : w.key === "morph" ? "Every card and room of the dashboard"
    : w.screens ? `${w.screens} screen${w.screens === 1 ? "" : "s"} brAIn can open`
    : "No screen brAIn can open: it reads what the app reports instead";
  let when = "Not looked at yet";
  if (w.looked_at) {
    const ago = timeAgo(new Date(w.looked_at * 1000).toISOString());
    when = w.error ? `Tried ${ago}: ${w.error}`
      : `Looked ${ago}${w.looked_version ? " on " + w.looked_version : ""}: `
        + (w.rows ? `${w.rows} report${w.rows === 1 ? "" : "s"}` : "nothing to report");
  }
  const off = w.installed ? "" : " disabled";
  return `<div class="setrow top devstream"><label class="check bigcheck">`
    + `<input class="tog" type="checkbox" data-dev-walk="${esc(w.key)}"`
    + `${w.on ? " checked" : ""}${off}><span><b>${esc(w.name)}</b>`
    + `<span class="subtext">${esc(about)}</span></span></label>`
    + `<div class="devstreamfoot"><span class="devstreamwhen">${esc(when)}</span>`
    + `<span class="devwalkver">${esc(w.installed && w.version ? "Runs " + w.version : "")}</span>`
    + `<button class="btn tiny" data-dev-walk-now="${esc(w.key)}"${off}`
    + `>Look at ${esc(w.name)}</button></div></div>`;
}

$("#devWalks").addEventListener("change", (ev) => {
  const box = ev.target.closest("[data-dev-walk]");
  if (!box) return;
  devloopCall("api/devloop", { method: "PUT", body: JSON.stringify(
    { walks: { [box.getAttribute("data-dev-walk")]: box.checked } }) })
    .then((out) => { if (!out) box.checked = !box.checked; });
});
$("#devWalks").addEventListener("click", async (ev) => {
  const now = ev.target.closest("[data-dev-walk-now]");
  if (!now) return;
  const key = now.getAttribute("data-dev-walk-now");
  // A look is a Claude run and takes minutes: the button says so while it
  // runs, and the row says what came of it when the list is painted again.
  const label = now.textContent;
  now.disabled = true;
  now.textContent = "Looking…";
  const out = await devloopCall("api/devloop/walk", { method: "POST",
    body: JSON.stringify({ app: key }) });
  if (!out) { now.disabled = false; now.textContent = label; return; }
  const r = out.walked || {};
  toast(r.error || r.skipped ? devCap(r.error || r.skipped)
    : r.rows ? `${r.rows} report${r.rows === 1 ? "" : "s"} filed` : "Nothing to report");
});

// Whether the cloud's fixes held on this house, as the server counted them
// (`upstream.efficacy`): the share still silent seven days after install,
// the share seen again, what waits for an update, and each new release's
// canary verdict. Numbers only; a share with nothing under it says so.
const DEV_CANARY_WORDS = { pending: "watching", healthy: "healthy",
  regressed: "regressed — the cloud reverts it" };

function devEfficacy(e) {
  if (!e) return "";
  const share = (part) => (part && part.of
    ? `${part.rate}% (${part.held ?? part.count} of ${part.of})` : "none decided yet");
  let html = diagRow("Held for 7 days", esc(share(e.held_7d)))
    + diagRow("Came back after the fix", esc(share(e.came_back)),
      !!(e.came_back && e.came_back.count))
    + diagRow("Inside their 7 days", esc(String(e.watching || 0)))
    + diagRow("Waiting for an update", esc(String(e.awaiting_update || 0)));
  (e.canaries || []).forEach((c, i) => {
    html += diagRow(i ? "" : "New releases",
      esc(`${c.product} ${c.release}: ${DEV_CANARY_WORDS[c.verdict] || c.verdict}`),
      c.verdict === "regressed");
  });
  return html;
}

const DEV_HOURS = { 0: "Only when asked", 1: "Every hour", 3: "Every 3 hours",
  6: "Every 6 hours", 12: "Every 12 hours", 24: "Daily", 168: "Weekly" };

$("#devStreams").addEventListener("click", async (ev) => {
  const unslow = ev.target.closest("[data-dev-unslow]");
  if (unslow) {
    ev.preventDefault();
    await devloopCall("api/devloop/stream/"
      + encodeURIComponent(unslow.getAttribute("data-dev-unslow")) + "/unslow",
      { method: "POST" }, "Back on its own schedule");
    return;
  }
  const run = ev.target.closest("[data-dev-run]");
  if (!run) return;
  run.disabled = true;
  const name = run.getAttribute("data-dev-run");
  const called = run.closest(".devstream").querySelector("b").textContent;
  const out = await devloopCall("api/devloop/run", { method: "POST",
    body: JSON.stringify({ stream: name }) });
  run.disabled = false;
  if (!out) return;
  const r = (out.ran || {})[name] || {};
  const found = r.rows ?? 0;
  toast(r.error || r.skipped || `${called}: ${found} report${found === 1 ? "" : "s"}, `
        + `${(out.sent || {}).sent ?? 0} sent`);
});
$("#devStreams").addEventListener("change", (ev) => {
  const sel = ev.target.closest("[data-dev-hours]");
  if (!sel) return;
  devloopCall("api/devloop", { method: "PUT", body: JSON.stringify(
    { schedule: { [sel.getAttribute("data-dev-hours")]: Number(sel.value) } }) });
});
$("#devLookRun").addEventListener("click", async () => {
  const topic = $("#devLook").value.trim();
  if (!topic) { toast("Say what you want fixed"); return; }
  const out = await devloopCall("api/devloop/look", { method: "POST",
    body: JSON.stringify({ topic }) }, "Working on it. The issue is filed when it is ready");
  if (out) {
    $("#devLook").value = "";
    // The look runs for minutes; read the line back once it has had time.
    setTimeout(loadDevloop, 60000);
  }
});
$("#devCapSave").addEventListener("click", () =>
  devloopCall("api/devloop", { method: "PUT", body: JSON.stringify({
    // Empty is no limit, which the server stores as 0.
    max_issues_per_day: Math.max(0, Math.floor(Number($("#devCapIssues").value) || 0)),
    max_runs_per_day: Number($("#devCapRuns").value) }) }, "Saved"));

$("#devStreams").addEventListener("change", (ev) => {
  const box = ev.target.closest("[data-dev-stream]");
  if (!box) return;
  devloopCall("api/devloop", { method: "PUT", body: JSON.stringify(
    { streams: { [box.getAttribute("data-dev-stream")]: box.checked } }) });
});

function devNamesShow(list) {
  const box = $("#devNames");
  box.defaultValue = box.value = (list || []).join("\n");
}
$("#devNamesSave").addEventListener("click", async () => {
  const out = await devloopCall("api/devloop", { method: "PUT", body: JSON.stringify(
    { names_out: $("#devNames").value.split(/[\n,;]/) }) }, "Saved");
  if (out) devNamesShow(out.settings.names_out);
});

async function loadDevloop() {
  if (!$("#devQueue")) return;
  try {
    paintDevloop(await api("api/devloop"));
  } catch (e) {
    $("#devStatus").textContent = "Could not read the development loop: " + e.message;
  }
}

async function devloopCall(path, opts, okMessage) {
  try {
    const data = await api(path, opts);
    if (data.settings) paintDevloop(data);
    if (okMessage) toast(okMessage);
    return data;
  } catch (e) {
    let msg = e.message;
    try { msg = JSON.parse(msg).error || msg; } catch (_) { /* plain text */ }
    toast(msg);
    return null;
  }
}

$("#setDevloop").addEventListener("change", () =>
  devloopCall("api/devloop", { method: "PUT",
    body: JSON.stringify({ enabled: $("#setDevloop").checked }) }));
$("#setDevAutopilot").addEventListener("change", () =>
  devloopCall("api/devloop", { method: "PUT",
    body: JSON.stringify({ autopilot: $("#setDevAutopilot").checked }) }));
$("#setDevReview").addEventListener("change", () =>
  devloopCall("api/devloop", { method: "PUT",
    body: JSON.stringify({ review: $("#setDevReview").checked }) }));
$("#devSave").addEventListener("click", async () => {
  const saved = await devloopCall("api/devloop", { method: "PUT",
    body: JSON.stringify({ repo: $("#devRepo").value.trim() }) });
  if (!saved) return;
  const token = $("#devToken").value.trim();
  if (token) {
    const ok = await devloopCall("api/devloop/token", { method: "PUT",
      body: JSON.stringify({ token }) });
    if (!ok) return;
    $("#devToken").value = "";
  }
  toast("Saved");
});
$("#devForget").addEventListener("click", () =>
  devloopCall("api/devloop/token", { method: "DELETE" }, "Token removed"));
$("#devTest").addEventListener("click", async () => {
  const out = await devloopCall("api/devloop/test", { method: "POST" });
  if (out) $("#devStatus").textContent = out.ok
    ? "The token can file issues in that private repository."
    : out.error;
});
$("#devRun").addEventListener("click", () =>
  devloopCall("api/devloop/run", { method: "POST" }, "Pass finished"));

function repaintDevQueue() {
  if (devQ.data) $("#devQueue").innerHTML = devQueueRows(devQ.data);
}

async function devArchive(fps, archived) {
  if (!fps.length) return;
  const out = await devloopCall("api/devloop/archive", { method: "POST",
    body: JSON.stringify({ fps, archived }) });
  if (!out) return;
  toast(archived ? (fps.length === 1 ? "Archived" : `Archived ${fps.length}`)
    : "Back on the list");
}

$("#devQueue").addEventListener("change", (ev) => {
  const box = ev.target.closest("[data-dev-pick]");
  if (!box) return;
  const fp = box.getAttribute("data-dev-pick");
  if (box.checked) devQ.picked.add(fp); else devQ.picked.delete(fp);
  repaintDevQueue();
});

$("#devQueue").addEventListener("click", async (ev) => {
  const statusPill = ev.target.closest("[data-dev-status]");
  const kindPill = ev.target.closest("[data-dev-kind]");
  if (statusPill || kindPill) {
    if (statusPill) devQ.status = statusPill.getAttribute("data-dev-status");
    if (kindPill) devQ.kind = kindPill.getAttribute("data-dev-kind");
    repaintDevQueue();
    return;
  }
  const arch = ev.target.closest("[data-dev-archive]");
  const unarch = ev.target.closest("[data-dev-unarchive]");
  if (arch || unarch) {
    await devArchive([(arch || unarch).getAttribute(arch ? "data-dev-archive"
      : "data-dev-unarchive")], !!arch);
    return;
  }
  if (ev.target.closest("[data-dev-archive-shown]")) {
    const fps = [...$("#devQueue").querySelectorAll("[data-dev-archive]")]
      .map((b) => b.getAttribute("data-dev-archive"));
    await devArchive(fps, true);
    return;
  }
  const many = ev.target.closest("[data-dev-send-picked]");
  if (many) {
    const fps = [...devQ.picked];
    if (!fps.length) return;
    many.disabled = true;
    const out = await devloopCall("api/devloop/send", { method: "POST",
      body: JSON.stringify({ fps }) });
    if (!out) { many.disabled = false; return; }
    devQ.picked.clear();
    repaintDevQueue();
    const rows = (out.queue || []).filter((r) => fps.includes(r.fp));
    const sent = rows.filter((r) => r.state === "sent").length;
    const held = rows.filter((r) => r.state !== "sent");
    let msg = `Sent ${sent} of ${fps.length}`;
    if (held.length) {
      const why = devHeldReason(held[0], { ...out, status: { ...(out.status || {}),
        error: out.error || (out.status || {}).error } }, out.capped);
      msg += ` — the rest ${why}`;
    }
    toast(msg);
    return;
  }
  const view = ev.target.closest("[data-dev-view]");
  const send = ev.target.closest("[data-dev-send]");
  const drop = ev.target.closest("[data-dev-discard]");
  if (view) {
    const holder = view.closest(".drow");
    const already = holder.querySelectorAll(".capview");
    if (already.length) { already.forEach((el) => el.remove()); return; }
    const doc = await devloopCall("api/devloop/item/"
      + encodeURIComponent(view.getAttribute("data-dev-view")));
    if (!doc) return;
    const pre = document.createElement("pre");
    pre.className = "capview";
    pre.textContent = doc.title + "\n\n" + doc.body;
    holder.appendChild(pre);
    // The pictures a Screens report would upload, as this box redacted
    // them: what is reviewed is the file that is sent.
    if ((doc.images || []).length) {
      const grid = document.createElement("div");
      grid.className = "capview devshots";
      grid.innerHTML = doc.images.map((im) => `<a href="${esc(im.src)}" target="_blank"`
        + ` rel="noopener"><img loading="lazy" src="${esc(im.src)}" alt="${esc(im.label)}">`
        + `<span>${esc(im.label)}</span></a>`).join("");
      holder.appendChild(grid);
    }
    return;
  }
  if (send) {
    const fp = send.getAttribute("data-dev-send");
    const out = await devloopCall("api/devloop/item/"
      + encodeURIComponent(fp) + "/send", { method: "POST" });
    if (!out) return;
    // The press is accepted before GitHub is asked, so the toast reads the
    // row afterwards rather than claiming a send that may not have happened.
    // A press the day's cap held back says so, with when it goes and the
    // setting that ends the wait, rather than a vague "queued".
    const row = (out.queue || []).find((r) => r.fp === fp);
    if (row && row.state === "sent") toast("Sent");
    else if (out.skipped && !(row && row.error)) toast("Not sent: " + out.skipped);
    else {
      const why = devHeldReason(row || {}, { ...out, status: { ...(out.status || {}),
        error: out.error || (out.status || {}).error } }, out.capped);
      toast(why.charAt(0).toUpperCase() + why.slice(1));
    }
    return;
  }
  if (drop) {
    await devloopCall("api/devloop/item/"
      + encodeURIComponent(drop.getAttribute("data-dev-discard")) + "/discard",
      { method: "POST" }, "This report will not be sent");
  }
});

// Delegated, because these rows are rebuilt on every load.
$("#capBody").addEventListener("click", async (ev) => {
  const view = ev.target.closest("[data-cap-view]");
  const exp = ev.target.closest("[data-cap-export]");
  const del = ev.target.closest("[data-cap-del]");
  try {
    if (view) {
      const id = view.getAttribute("data-cap-view");
      const entry = await api("api/capture/" + encodeURIComponent(id));
      const text = JSON.stringify(entry, null, 2);
      const pre = document.createElement("pre");
      pre.className = "capview";
      pre.textContent = text;
      const holder = view.closest(".drow");
      const already = holder.querySelector(".capview");
      if (already) { already.remove(); return; }
      holder.appendChild(pre);
      const copy = document.createElement("button");
      copy.className = "btn tiny";
      copy.textContent = "Copy this run";
      copy.addEventListener("click", () => copyOrSelect(text, "Capture copied"));
      holder.appendChild(copy);
      return;
    }
    if (exp) {
      const id = exp.getAttribute("data-cap-export");
      const out = await api("api/capture/" + encodeURIComponent(id) + "/export",
                            { method: "POST" });
      toast("Exported to " + out.path);
      return;
    }
    if (del) {
      const id = del.getAttribute("data-cap-del");
      await api("api/capture/" + encodeURIComponent(id), { method: "DELETE" });
      loadCaptures();
    }
  } catch (e) {
    toast("That did not work: " + e.message);
  }
});

