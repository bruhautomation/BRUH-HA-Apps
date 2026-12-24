// --------------------------------------------------------------- diagnostics
// The ⚙ dialog's read-only half. It renders /api/diagnostics — the same
// payload the integration's Download-diagnostics button serves and `brain
// report` bundles — because a run journal nothing reads back is a run
// journal that only exists in a bug report somebody else has to ask for.
//
// It is fetched when the dialog opens and on ⟳, never on a timer: this is
// something you look at, and a poll behind a dialog nobody has open is a
// request per viewer per interval for an answer that changes hourly.
let diagPayload = null;

// `key` is TEXT and is escaped here; `value` is markup and is the caller's
// to escape. A caller that wants its key indented asks for `sub`, because
// the alternative is what the rehearsal block did: pass `&nbsp;&nbsp;` as
// part of the key, have it escaped exactly as promised, and render the
// six literal characters `&nbsp;` down the middle of the Settings dialog.
// Indentation is presentation and belongs in the stylesheet; a caller
// smuggling markup through an escaped argument can only ever be a bug.
function diagRow(key, value, bad, sub) {
  return `<div class="drow"><div class="dk${sub ? " dsub" : ""}">${esc(key)}</div>`
       + `<div class="dv${bad ? " dbad" : ""}">${value}</div></div>`;
}

function diagCounts(byOutcome) {
  const entries = Object.entries(byOutcome || {})
    .sort((a, b) => b[1] - a[1]);
  if (!entries.length) return "nothing yet";
  return entries.map(([word, n]) => `${n} ${esc(word)}`).join(" · ");
}

// `numfmt.size`, for a figure the server sends as bytes.
function sizeWords(bytes) {
  const mb = Math.abs(Number(bytes) || 0) / (1024 * 1024);
  if (mb < 1) return "under 1 MB";
  if (Math.round(mb) < 1000) return `${Math.round(mb)} MB`;
  return `${(mb / 1024).toFixed(1).replace(/\.0$/, "")} GB`;
}

// What brAIn's own folder and the newest backup take, largest first, with
// how each changed: a cache that grows for months is otherwise only ever
// seen as a bigger backup.
function storageDiagRows(d) {
  const s = d.storage || {};
  if (s.error) return [diagRow("Space brAIn uses", esc(s.error), true)];
  const more = (bytes, tail) => (bytes == null ? "" : Math.abs(bytes) < 1024 * 1024
    ? "" : `, ${sizeWords(bytes)} ${bytes > 0 ? "more" : "less"}${tail || ""}`);
  const ago = (days) => ` than ${days > 1 ? `${days} days ago` : "yesterday"}`;
  const list = (items) => `<ul>${items.map((t) => `<li>${t}</li>`).join("")}</ul>`;
  const when = (ts) => esc(timeAgo(new Date(ts * 1000).toISOString()));
  const said = { "": "Its own records", home: "Saved from the terminal (home)" };
  const rows = [];
  if (s.measured_at) {
    const swept = s.swept || {};
    rows.push(diagRow("Space brAIn uses",
      `${sizeWords(s.total_bytes)}${more(s.change_bytes, ago(s.change_days))}, `
      + `measured ${when(s.measured_at)}`
      + list((s.folders || []).map((f) =>
        `<b>${esc(f.folder in said ? said[f.folder] : f.folder)}</b> — `
        + `${sizeWords(f.bytes)}${more(f.change_bytes)}`))
      + (swept.files ? `<p class="hint">The last daily tidy removed `
        + `${swept.files.toLocaleString()} leftover file${swept.files === 1 ? "" : "s"}, `
        + `${sizeWords(swept.bytes)}.</p>` : "")));
  } else {
    rows.push(diagRow("Space brAIn uses", "not measured yet"));
  }
  const b = s.backup;
  if (b) {
    rows.push(diagRow("Newest backup",
      `${sizeWords(b.total_bytes)}, made ${when(b.made_at)}`
      + list((b.parts || []).slice(0, 5).map((p) =>
        `<b>${esc(p.part.charAt(0).toUpperCase() + p.part.slice(1))}</b> — `
        + `${sizeWords(p.bytes)}${more(p.change_bytes, ago(p.change_days))}`))));
  }
  return rows;
}

// One row of Right now: its title and ONE sentence, and anything more —
// the sentences after the first, the technical words — behind one tap.
// A key/value table of a title beside three sentences and a "Technical
// detail" was a form to read, not a line (#1120).
function faultLine(title, text, moreHtml, calm, pressHtml) {
  const said = String(text || "").trim();
  const m = said.match(/^(.+?[.!?])\s+(\S[\s\S]*)$/);
  const first = m ? m[1] : said;
  const rest = m ? `<p>${esc(m[2])}</p>` : "";
  const extra = rest + (moreHtml || "");
  return `<div class="fline${calm ? "" : " bad"}"><p class="flinesay"><b>${esc(title)}</b>`
    + (first ? `<br>${esc(/[.!?]$/.test(first) ? first : first + ".")}` : "") + `</p>`
    + (extra ? `<details class="techdetails flinemore"><summary>More</summary>`
      + `<div class="detailsbody">${extra}</div></details>` : "")
    + (pressHtml ? `<div class="row">${pressHtml}</div>` : "")
    + `</div>`;
}

// When a result was made, in the words a person says, and whether it is old
// enough that it should be run again ("Checked 2 hours ago." / "Checked 5
// days ago, so it may be out of date."). `staleDays` is how old is old.
function checkedWords(stamp, staleDays) {
  if (!stamp) return "Not checked yet.";
  const when = timeAgo(new Date(stamp * 1000).toISOString());
  const days = (Date.now() / 1000 - stamp) / 86400;
  // A week old or more names its date: "9 days ago" is arithmetic to do.
  const dated = resultIsOld(stamp) ? `${fmtWhen(stamp)}, ${when}` : when;
  return days >= staleDays
    ? `Checked ${dated}, so it may be out of date.` : `Checked ${dated}.`;
}

// "41 days ago" for a result a day or more old, the short words under that.
function resultAge(stamp) {
  const days = Math.floor((Date.now() / 1000 - stamp) / 86400);
  return days >= 2 ? `${days} days ago` : timeAgo(new Date(stamp * 1000).toISOString());
}

// The one sentence a test page opens with: when it was last run and how it
// came out, in the page's own words. A result a week old or more is said
// as old, and the Run button beside it is the way to a fresh one.
// A result a week old or more is history: it says so first, and what it
// found is "then", never the house's state now (#1299: "Last checked 64
// days ago, all good" read as an all-clear).
function lastRunLine(stamp, said) {
  if (resultIsOld(stamp)) {
    return `Out of date: last checked ${resultAge(stamp)}, when ${said}. `
      + "Run it again to see how things stand now.";
  }
  return `Last checked ${resultAge(stamp)}, ${said}.`;
}

// The Run button of a test page, named for what it tests (#1299: two
// buttons that both said "Run", one testing brAIn and one the house's
// checks): `name`, and "`name` again" when what is shown above it is old.
// Never hides the old result.
function paintRunButton(btn, note, stamp, label, name) {
  const old = resultIsOld(stamp);
  btn.textContent = old ? `${name} again` : name;
  btn.classList.toggle("stalerun", old);
  btn.setAttribute("aria-label", old
    ? `${label}: the last result is out of date` : label);
  // No "Out of date" line under it: the sentence above already says how old
  // the result is, and "Run again" is the way to a new one (#1120).
  if (note) note.classList.remove("stalenote");
}

// Technical values behind one closed fold, the form ⚙ allows (read-only text,
// no control inside; see `techDetail`).
function detailsFold(innerHtml, label) {
  if (!innerHtml) return "";
  return `<details class="techdetails detailsfold"><summary>${esc(label || "Details")}</summary>`
    + `<div class="detailsbody">${innerHtml}</div></details>`;
}

function techDetail(text) {
  if (!text) return "";
  return `<details class="techdetails"><summary>Technical detail</summary>`
    + `<span class="techtext">${esc(text)}</span></details>`;
}

function renderDiagnostics(d) {
  diagPayload = d;
  const j = d.journal || {};
  const c = d.checks || {};
  const ok = (j.by_outcome || {}).ok || 0;
  const failures = j.failures || [];
  const allFaults = (d && d.faults) || [];
  // A row brAIn is already handling (`note`: an accuracy score it acts on)
  // is a calm line after the faults, and is not counted in "Something needs
  // a look": that line is for what a person has something to do about.
  const faults = allFaults.filter((r) => !r.note);
  const notes = allFaults.filter((r) => r.note);
  // The first row says how many; the lead sentence below says it already.
  // Each fault is one sentence, its title and what is wrong; the rest of
  // what it says and its technical words are one tap under it (#1120).
  const toolsOff = ((d.health || {}).problems || []).find((p) => p.id === "house-tools:off");
  const faultRow = (r, calm) => {
    const said = r.sentence || [r.what, r.detail].filter(Boolean).join(". ");
    return faultLine(r.title || r.where || "Something", said,
      r.technical ? `<p class="hint">${esc(r.technical)}</p>` : "", calm,
      toolsOff && r.what === toolsOff.what
        ? '<button type="button" class="btn primary" data-tools-on>Switch on</button>' : "");
  };
  const rows = faults.map((r) => faultRow(r, false));
  // A pending restart is a fault row of its own ("Home Assistant
  // integration", `reports.faults`), so the health verdict's copy of it is
  // left out of the brAIn row: one item, not two (#1819).
  const h = Object.assign({}, d.health || {});
  const restartRow = faults.some((r) => r.where === "Home Assistant integration");
  if (restartRow && (h.problems || []).some((p) => p.id === "restart")) {
    h.problems = h.problems.filter((p) => p.id !== "restart");
    if (!h.problems.length) { h.state = "ok"; h.reason = ""; h.fix = ""; }
    else { h.reason = h.problems[0].what; h.fix = h.problems[0].fix; }
  }
  const healthOk = !(h.state && h.state !== "ok");
  // The screen opens with one sentence: does everything work, and when was
  // that looked at. Everything under it is the evidence, in one fold.
  const lead = faults.length || !healthOk
    ? `Something needs a look${faults.length ? `: ${faults.length} thing${faults.length > 1 ? "s" : ""} below` : ""}. `
    : "Everything works. ";
  // When the checks behind the verdict last ran (`checks.finished_at`), not
  // when this page was asked for: the payload's own clock is always "now".
  const ranAt = (d.checks || {}).finished_at;
  const when = ranAt ? checkedWords(ranAt, 1).replace(/^Checked/, "The house checks last ran")
    : "No house check has finished a pass yet.";
  const leadWords = !ranAt && !faults.length && healthOk
    ? "Nothing is reported wrong. " : lead;
  const leadHtml = `<p class="testssum${faults.length || !healthOk ? " bad" : ""}">`
    + esc(leadWords + when) + `</p>`;
  // The verdict first, because it is the one line somebody who is not
  // debugging should have to read. Everything below it is the evidence.
  const more = (h.problems || []).slice(1, 5).map(
    (p) => `<li>${esc(p.what)} &mdash; ${esc(p.fix)}</li>`);
  const healthMore = (h.fix ? `<p><b>What to do:</b> ${esc(h.fix)}</p>` : "")
    + (more.length ? `<p><b>Also:</b></p><ul>${more.join("")}</ul>` : "");
  // Every problem the verdict names is already a row of its own ("Health").
  if (!healthOk && faults.some((r) => r.where === "Health")) {
    // said above
  } else if (!healthOk) {
    rows.push(faultLine("brAIn", h.reason || h.state || "unknown", healthMore));
  } else if (h.resting) {
    // The usage limit: not a fault, so not flagged, but said with its end.
    rows.push(faultLine("brAIn", h.resting, healthMore, true));
  } else if (healthMore) {
    rows.push(faultLine("brAIn", "", healthMore));
  }
  // Checks waiting for the next usage window (#1674): calm, not a fault.
  if (h.deferred) rows.push(faultLine("Checks waiting", h.deferred, "", true));
  notes.forEach((r) => rows.push(faultRow(r, true)));
  const upTop = rows.length;
  rows.push(diagRow("Add-on version",
    esc((d.versions || {}).addon || "unknown")));
  // `claude --version` answers "2.1.290 (Claude Code)", which under a row
  // called Claude Code says its own name twice.
  rows.push(diagRow("Claude Code",
    esc(String((d.versions || {}).claude_cli || "not found").replace(/\s*\(Claude Code\)\s*$/, "")),
    !(d.versions || {}).claude_cli));
  // One line a place, because Claude Code can run in any of them without
  // the tools and say nothing: how many it was given, and when that was
  // last looked at.
  const places = Array.isArray(d.house_tools) ? d.house_tools : [];
  if (places.length) {
    const items = places.map((p) => {
      const seen = p.checked_at ? timeAgo(new Date(p.checked_at * 1000).toISOString()) : "";
      const none = ["off", "failed", "missing"].includes(p.state);
      const said = p.state === "connected" ? `${p.tools} tools, checked ${seen}`
        : p.state === "off" ? "switched off"
        : none ? `no tools, checked ${seen}`
        : "not checked yet";
      return `<li${none ? ' class="dbad"' : ""}><b>${esc(p.name)}</b>: ${esc(said)}</li>`;
    });
    rows.push(diagRow("Home Assistant tools", `<ul>${items.join("")}</ul>`));
  }
  rows.push(diagRow("Claude sign-in",
    esc((d.auth || {}).state || "unknown"),
    (d.auth || {}).state !== "ok"));
  // `claude_runs` is the Claude runs; `by_outcome` counts everything brAIn
  // recorded doing (checks passes and summary rows too), so it is its own
  // row rather than read as a breakdown of the runs.
  rows.push(diagRow("Claude runs, last 24h",
    String(j.claude_runs ?? j.runs ?? 0),
    (j.runs || 0) > 0 && ok < (j.runs || 0)));
  rows.push(diagRow("Everything brAIn did, by result", diagCounts(j.by_outcome)));
  {
    // The looks at ordinary changes and what they led to: how often they are
    // made follows it (`look_limits.look_every`). What never waits for that is
    // not counted here.
    const o = (d.resident || {}).ordinary || {};
    const looks = o.looks || 0;
    const of = (n, one, many) => `${(n || 0).toLocaleString()} ${n === 1 ? one : many}`;
    rows.push(diagRow("Looks at everyday changes", looks
      ? `${of(looks, "look", "looks")} in ${of(o.days, "day", "days")}, `
        + `${of(o.cards, "card", "cards")}, ${(o.confirmed || 0).toLocaleString()} you confirmed`
      : "none counted yet"));
    if (looks) {
      const each = Math.round((o.every_s || 0) / 60);
      rows.push(diagRow("Confirmed cards per 100 looks",
        `${Math.round(1000 * (o.confirmed || 0) / looks) / 10}. brAIn waits about ${each} `
        + "minutes between these looks, a time set by how many of them lead to a card "
        + "you confirm. Leaks, smoke, carbon monoxide, locks, doors, food, heat and "
        + "protected things never wait for this.",
        false, true));
    }
  }
  if (c && c.finished_at) {
    const errs = Object.keys(c.errors || {}).length;
    const skipped = Object.keys(c.skipped || {});
    rows.push(diagRow("House checks, last pass",
      `${timeAgo(new Date(c.finished_at * 1000).toISOString())} — `
      + `${(c.ran || []).length} ran, ${skipped.length} skipped, `
      + `${errs} errored`, errs > 0 || !!c.error));
    rows.push(diagRow("Filed by that pass",
      `${(c.created || []).length} new, ${c.refreshed || 0} updated, `
      + `${(c.cleared || []).length} cleared`));
    // A skipped check is not a quiet check: it could not look, and it is
    // also the one that may not clear a row. Saying which, and why, is the
    // difference between "all clear" and "I did not ask".
    if (skipped.length) {
      const why = skipped.slice(0, 5).map((id) =>
        `<li><b>${esc(id)}</b> — ${esc(c.skipped[id])}</li>`);
      rows.push(diagRow("Could not run", `<ul>${why.join("")}</ul>`));
    }
  } else {
    rows.push(diagRow("House checks", "no pass has finished yet"));
  }
  rows.push(...storageDiagRows(d));
  const b = d.baselines || {};
  rows.push(diagRow("What's normal here",
    b.built_at
      ? `${b.measured} sensors measured ${timeAgo(new Date(b.built_at * 1000).toISOString())}`
        + (b.stale ? " — stale" : "")
      : "not measured yet (the first pass runs overnight)",
    !!b.stale && !!b.built_at));
  {
    const fd = d.findings || {};
    rows.push(diagRow("Findings open", String(fd.open ?? 0)
      + (fd.waiting_look ? ` (${fd.waiting_look} still waiting for brAIn's first look)` : "")));
  }
  const n = d.notify || {};
  if (n.service) {
    // A hold queue nobody can see is a queue that silently swallows: this
    // row is what tells "quiet hours are working" from "the flush died".
    const window_ = (n.quiet_start === null || n.quiet_end === null)
      ? "no quiet hours"
      : `quiet ${String(n.quiet_start).padStart(2, "0")}:00–`
        + `${String(n.quiet_end).padStart(2, "0")}:00 ${esc(n.tz || "UTC")}`
        + (n.quiet_now ? " (now)" : "");
    const held = n.held
      ? `, ${n.held} held` + (n.held_since
        ? ` since ${timeAgo(new Date(n.held_since * 1000).toISOString())}`
        : "")
      : "";
    rows.push(diagRow("Notifications",
      `at ${esc(n.min_severity || "serious")} and up — ${window_}${held}`));
  }
  // Overnight self-healing. Three silences look identical from outside —
  // it is off, it is not the window yet, and it does not know when the
  // house is quiet — and only the last one needs anything doing.
  const heal = d.healing || {};
  if (!heal.enabled) {
    rows.push(diagRow("Overnight repairs", "off"));
  } else {
    const tried = heal.attempts || [];
    const worked = tried.filter((a) => a.ok).length;
    let line = tried.length
      ? `${tried.length} tried last night, ${worked} accepted`
        + (heal.last_run
          ? ` — ${timeAgo(new Date(heal.last_run * 1000).toISOString())}`
          : "")
      : "on, nothing repaired yet";
    if ((heal.skips || []).length) line += `, ${heal.skips.length} skipped`;
    rows.push(diagRow("Overnight repairs", esc(line)));
    // The reason it will not run is the row worth having: a self-healer
    // that has never run reads exactly like one with nothing to do.
    if (heal.reason) {
      rows.push(diagRow("Not running because", esc(heal.reason),
        /has not been measured/.test(heal.reason)));
    }
    const bad = tried.filter((a) => !a.ok).slice(0, 3).map((a) =>
      `<li>${esc(a.sentence || a.remedy || "a repair")} — `
      + `${esc(String(a.error || "failed").slice(0, 120))}</li>`);
    if (bad.length) {
      rows.push(diagRow("Repairs that failed", `<ul>${bad.join("")}</ul>`, true));
    }
  }
  // Checks that run and are not on the tab. One line per trialled check,
  // because "14 rows over 9 days, 11 agree with what was filed" is the
  // number somebody reads before moving an id out of `checks.SHADOW` —
  // which is a code change, deliberately: a producer that promoted itself
  // on a threshold would be a threshold nobody can see deciding what a
  // house is told.
  const sh = d.shadow_checks || {};
  const trialled = sh.checks || [];
  if (trialled.length || (sh.total || 0) > 0) {
    const byCheck = sh.by_check || {};
    const items = Object.keys(byCheck).sort().map((id) => {
      const r = byCheck[id] || {};
      if (!r.rows) {
        return `<li><b>${esc(id)}</b> — nothing found yet</li>`;
      }
      return `<li><b>${esc(id)}</b> — ${r.rows} row`
        + `${r.rows === 1 ? "" : "s"} over ${r.days} day`
        + `${r.days === 1 ? "" : "s"}, ${r.agreed} agree with what was `
        + "filed</li>";
    });
    rows.push(diagRow("Checks in shadow", `<ul>${items.join("")}</ul>`));
  }
  // What brAIn has measured about the house, one line each. The payload has
  // carried these since the stores existed and the dialog drew none of them,
  // so a rhythm that never gathered enough days and one that had were the
  // same silence — and this is the screen somebody is on when they are
  // asking exactly that. The Knowledge tab is where the numbers are; these
  // are here because a bug report has to carry them too.
  const rhythm = d.rhythm || {};
  if (rhythm.days != null || rhythm.wake || rhythm.settle) {
    const say = (part) => (part && part.at)
      ? `${esc(part.at)} ±${Math.round(Number(part.spread_min) || 0)}m` : "not yet";
    rows.push(diagRow("When the house wakes",
      `weekdays ${say((rhythm.weekday || {}).wakes || rhythm.wake)}, `
      + `settles ${say((rhythm.weekday || {}).settles || rhythm.settle)}`
      + (rhythm.days != null ? ` — ${rhythm.days} days recorded` : "")));
  }
  const th = d.thermal || {};
  if (th.measured != null || th.built_at) {
    // With no outdoor reference there is no model at all, and that is a
    // sentence rather than a zero: "no climate findings" and "no room could
    // be measured against anything" look identical from everywhere else.
    rows.push(diagRow("How rooms hold heat",
      th.reason ? esc(th.reason)
        // Pluralised on the count it sits beside: "1 of 8 rooms", never
        // "1 of 8 room".
        : `${th.measured ?? 0} of ${th.asked ?? "?"} room`
          + `${(th.asked ?? th.measured) === 1 ? "" : "s"} measured`
          + (th.outdoor ? ` against ${esc(th.outdoor)}` : "")
          + (th.built_at
              ? ` — ${timeAgo(new Date(th.built_at * 1000).toISOString())}` : ""),
      !!th.reason));
  }
  const cl = d.closures || {};
  if (cl.measured != null || cl.built_at) {
    rows.push(diagRow("Doors and windows",
      `${cl.measured ?? 0} of ${cl.asked ?? "?"} watched`
      + (cl.built_at
          ? ` — ${timeAgo(new Date(cl.built_at * 1000).toISOString())}`
          : " — no pass has run")));
  }
  const ap = d.appliances || {};
  if (ap.measured != null || ap.built_at || ap.error) {
    rows.push(diagRow("Machines",
      ap.error ? esc(ap.error)
        : `${ap.measured ?? 0} of ${ap.asked ?? "?"} power sensors have a shape`
          + (ap.chore_capable != null
              ? `, ${ap.chore_capable} look like a chore` : "")
          + (ap.built_at
              ? ` — ${timeAgo(new Date(ap.built_at * 1000).toISOString())}` : ""),
      !!ap.error));
  }
  const rt = d.routines || {};
  if (rt.presses != null || rt.would_propose != null) {
    rows.push(diagRow("Habits",
      `${rt.presses ?? 0} press${(rt.presses === 1) ? "" : "es"} kept across `
      + `${rt.entities ?? 0} entities, ${rt.would_propose ?? 0} look like a habit`
      + (rt.automated_keys != null
          ? `, ${rt.automated_keys} already automated` : "")));
  }
  // Why somebody does what they do, and — far more often — why brAIn is
  // not currently asking. A feature that asks one question a day is quiet
  // nearly all the time, so "nothing it cannot account for", "asked
  // already this morning" and "the loop died in March" are three silences
  // that look identical from every other surface, and this is the only
  // place they are told apart.
  const cu = d.curiosity || {};
  if (cu.error) {
    rows.push(diagRow("Why you did something", esc(cu.error), true));
  } else if (cu.enabled != null) {
    const b = cu.budget || {};
    const counts = cu.counts || {};
    const ev = cu.evidence || {};
    const parts = [];
    if (!cu.enabled) {
      parts.push("<b>off</b> — turn on <i>Ask why you did something</i> in "
        + "the add-on configuration");
    } else if (ev.state === "collecting") {
      // A floor's cost is silence. Say which floor.
      parts.push(`watching — ${esc(ev.note || "not enough days yet")}`);
    } else {
      parts.push(`${cu.manual_actions ?? 0} manual action`
        + `${cu.manual_actions === 1 ? "" : "s"} kept, `
        + `${cu.curious_total ?? 0} brAIn cannot account for`);
      parts.push(`asked ${b.day ?? 0} of ${b.per_day ?? 1} today, `
        + `${b.week ?? 0} of ${b.per_week ?? 3} this week`);
      if (cu.holding) parts.push(esc(cu.holding));
      parts.push(`worked out ${counts.explained ?? 0}, asked you about `
        + `${counts.guessed ?? 0}, could not tell ${counts.unknown ?? 0}`);
    }
    const queue = (cu.curious_about || []).slice(0, 5).map((c) =>
      `<li>${esc(c.why || c.subject || "")}`
      + (c.skip ? ` <i>— ${esc(c.skip)}</i>` : "") + "</li>");
    const learned = (cu.learned || []).slice(0, 4).map((r) =>
      `<li><b>${esc(r.name || r.subject || "")}</b> — ${esc(r.because || "")}`
      + (r.filed ? ` <i>(${esc(r.filed)})</i>` : "") + "</li>");
    rows.push(diagRow("Why you did something",
      `<ul>${parts.map((t) => `<li>${t}</li>`).join("")}</ul>`
      + (queue.length ? `<p class="hint">Curious about:</p><ul>${queue.join("")}</ul>` : "")
      + (learned.length ? `<p class="hint">Lately:</p><ul>${learned.join("")}</ul>` : "")));
  }
  // The roll-call, because "the consolidator is not running" is invisible
  // from every other line in this dialog — and an EMPTY roll-call is /proc
  // unreadable, which is a different claim from seven dead daemons.
  // `{name: {running: bool, …}}`. Each value is an OBJECT, so the truthiness
  // of the value says nothing — every daemon would read as running, which is
  // exactly the reassuring lie this row exists to stop.
  const daemons = d.daemons;
  const names = (daemons && typeof daemons === "object" && !Array.isArray(daemons))
    ? Object.keys(daemons) : [];
  if (names.length) {
    const up = (n) => !!(daemons[n] || {}).running;
    // Every daemon gets a word and, when it is not running, the reason.
    // `not_used` is the server's reason a stopped one was never asked for
    // (`health.not_used_reason`) — "off — fast mode" rather than a bare
    // "not running" beside a verdict that says everything is fine — and
    // `expected` marks the one stopped state that is a fault: asked for,
    // and not there.
    // Named by what it does (`what`, the server's words), never its
    // process name; an option it waits on is "switched off", not its key.
    const items = names.sort().map((n) => {
      const row = daemons[n] || {};
      const why = String(row.not_used || "").replace(/^not used \((.*)\)$/, "$1");
      const said = up(n) ? "running"
        : row.not_used ? "off — " + (/^[a-z_]+ is off$/.test(why) ? "its switch is off" : why)
        : row.expected ? "stopped — it should be running; the add-on log says why"
        : "not running";
      const what = String(row.what || n.replace(/_/g, " "));
      return `<li><b>${esc(what.charAt(0).toUpperCase() + what.slice(1))}</b> — ${esc(said)}</li>`;
    });
    // The roll-call is DESCRIPTIVE — some of these are correctly absent
    // because the option behind them is off — so a stopped one is not
    // painted as a fault here. `health.py` is what interprets it against
    // the options, and its verdict is the row at the top of this dialog.
    rows.push(diagRow("Background jobs", `<ul>${items.join("")}</ul>`));
  } else if (daemons) {
    // An empty roll-call is /proc unreadable, not seven dead daemons.
    rows.push(diagRow("Background jobs", "could not be read"));
  }
  // One-off asks ("when the guests leave, turn the porch light off") are not
  // reports and not proposals: each runs once, when its trigger happens, then
  // switches itself off. Said here because a count of "armed" with no more
  // reads as a job that is stuck rather than one that is waiting.
  const oneoffs = (d.proposals || {}).intents;
  if (oneoffs && !oneoffs.error && (oneoffs.armed || oneoffs.fired || oneoffs.refused || oneoffs.queued)) {
    const bits = [];
    if (oneoffs.queued) bits.push(`${oneoffs.queued} being drafted`);
    if (oneoffs.armed) bits.push(`${oneoffs.armed} armed`);
    if (oneoffs.fired) bits.push(`${oneoffs.fired} fired`);
    if (oneoffs.refused) bits.push(`${oneoffs.refused} not armed`);
    rows.push(diagRow("One-time asks",
      esc(bits.join(", ")) + `<p class="hint">Each runs once, when what you described `
      + "happens, then switches itself off. It is an automation in your "
      + "automations list, with its card on Needs you until you remove it"
      + (oneoffs.ttl_days ? `; one that never fires is flagged after ${oneoffs.ttl_days} days.` : ".") + "</p>"));
  }
  rows.push(...actingDiagRows(d));
  if (failures.length) {
    const items = failures.slice(0, 5).map((f) =>
      `<li><b>${esc(f.source || "?")}</b> · ${esc(f.outcome || "?")}`
      + (f.error ? ` — ${esc(String(f.error).slice(0, 160))}` : "") + "</li>");
    rows.push(diagRow("Recent failures", `<ul>${items.join("")}</ul>`, true));
  }
  $("#diagBody").innerHTML = leadHtml + rows.slice(0, upTop).join("")
    + detailsFold(rows.slice(upTop).join(""), "Details");
}

// `/mcp` › Disable in the terminal takes the house from the chat, voice and
// tasks at once; this is the way back without a restart. It answers once
// every place has been asked again, which a small machine takes a while over.
$("#diagBody").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-tools-on]");
  if (!btn) return;
  btn.disabled = true;
  btn.textContent = "Switching on…";
  try {
    const now = await api("api/house-tools/on", { method: "POST", body: "{}", timeout: 300000 });
    toast((now.house_tools || []).every((p) => p.state === "connected")
      ? "The Home Assistant tools are back. A terminal that is already open needs a new session."
      : "Switched on. The list below says what is still missing.");
  } catch (e) {
    toast(e.message);
  }
  loadDiagnostics();
});

async function loadDiagnostics() {
  $("#diagBody").textContent = "Loading…";
  try {
    renderDiagnostics(await api("api/diagnostics", { timeout: LOAD_TIMEOUT_MS }));
  } catch (e) {
    // An ending, never "Loading…" for good: Recheck, just below, is the
    // way to ask again.
    diagPayload = null;
    const why = String(e.message || "no answer").trim().slice(0, 200).replace(/\.$/, "");
    $("#diagBody").textContent = `Couldn't load this (${why}). Select Recheck to try again.`;
  }
  // The nightly pass may be running right now, in which case the button
  // has to say so rather than offer a press that answers 409.
  measureState(false);
  curiousState(false);
}

// Export report (Share) is the one export. With problem files ticked under
// "Report a problem" it copies exactly those, as one text; with none ticked it writes
// a report file first and copies THAT: the same single text file a failure
// would have written (with the full diagnostics appended), so what lands in
// an issue is one readable file rather than raw JSON, and the same file
// `brain report` produces. It replaced four buttons (Copy selected, Copy
// all, Write a report now, Copy for a bug report) that were four spellings
// of one wish. `copyOrSelect` carries the textarea fallback: an ingress
// iframe may be refused the clipboard outright, and there is no way to ask
// in advance.
$("#diagCopy").addEventListener("click", async () => {
  const btn = $("#diagCopy");
  const ticked = [...document.querySelectorAll("#probBody .probcheck:checked")]
    .map((box) => box.value);
  if (ticked.length) {
    btn.disabled = true;
    try { await copyReports(ticked); } finally { btn.disabled = false; }
    return;
  }
  btn.disabled = true;
  try {
    const made = await api("api/reports/run", { method: "POST", body: "{}" });
    const text = await reportText(made.name);
    await copyOrSelect(text, `Report copied — ${made.name} is under `
                             + `/share/brain/reports too`);
    loadReports();
  } catch (e) {
    // The report could not be written (no /share, or the write failed):
    // the raw payload is still the honest thing to hand over.
    if (!diagPayload) { toast("Could not write a report: " + e.message); return; }
    await copyOrSelect(JSON.stringify(diagPayload, null, 2),
                       "Report could not be written; diagnostics copied instead");
  } finally {
    btn.disabled = false;
  }
});
$("#diagRefresh").addEventListener("click", () => {
  advancedLoaded = false;
  loadAdvanced();
});

// A measurement pass, asked for rather than waited for. Every store on the
// rows above is written by one nightly pass, so a fix to any of them was
// invisible for up to a day and could not be checked at all — the route to
// start one has existed since the loop did and had no caller anywhere, which
// is the "a button that exists only in prose" rule with the button missing
// instead of the prose. The pass takes minutes, so this starts it and reads
// the outcome back off `/api/baselines` rather than holding a request open.
//
// A pass that is running is read again until it is not, whoever started it
// (this press, the night, another tab), or the button says "Running…" for
// good. `measureOwed` is whether somebody here is waiting for the answer.
let measurePoll = null;
let measureOwed = false;

async function measureState(poll) {
  try {
    const d = await api("api/baselines");
    const btn = $("#diagMeasure");
    btn.disabled = !!d.running;
    btn.textContent = d.running ? "Running…" : "Measure now";
    clearTimeout(measurePoll);
    if (d.running && poll) measureOwed = true;
    measurePoll = d.running
      ? setTimeout(() => measureState(false), 5000) : null;
    if (!d.running && measureOwed) {
      measureOwed = false;
      // Finished: the rows above are what the press was about, so they
      // have to be the thing that changes on screen when it lands.
      loadDiagnostics();
      loadDiagMeasures();
      const last = d.last || {};
      toast(last.error
        ? `Measured, with something missing — ${last.error}`
        : `Measured: ${last.measured || 0} sensors, ${last.closures || 0} doors `
          + `and windows, ${last.appliances || 0} machines, ${last.rooms || 0} rooms`);
    }
  } catch (e) {
    clearTimeout(measurePoll);
    measurePoll = measureOwed
      ? setTimeout(() => measureState(false), 5000) : null;
    if (measureOwed) return;
    $("#diagMeasure").disabled = false;
    $("#diagMeasure").textContent = "Measure now";
  }
}

$("#diagMeasure").addEventListener("click", async () => {
  const btn = $("#diagMeasure");
  btn.disabled = true;
  btn.textContent = "Running…";
  try {
    // A 409 means one is already going, which is an answer rather than an
    // error: both presses are watching the same pass.
    await api("api/baselines/run", { method: "POST" });
    measureOwed = true;
    toast("Measuring — this reads a month of statistics and takes a few minutes");
  } catch (e) {
    toast(e.message);
  }
  measureState(true);
});

// One press, and it spends a Claude run — which is why it says so on the
// button rather than in a tooltip, and why it is worded as a question
// rather than as a refresh. It starts the run and reads the outcome back
// off `/api/curiosity`, `diagMeasure`'s clock: a run is minutes of model
// time and ingress will not hold a request open for it.
//
// It carries its own in-flight state rather than sharing the measure
// button's, BRUH Print's rule about a pair of controls: a button that
// greys itself out while the other one runs is a pair nobody can tell
// apart.
let curiousPoll = null;
let curiousOwed = false;   // as `measureOwed`

async function curiousState(poll) {
  const btn = $("#diagCurious");
  if (!btn) return;
  try {
    const d = await api("api/curiosity");
    btn.disabled = !!d.running;
    btn.textContent = d.running ? "Running…" : "Ask now";
    // Renders only while there is something to ask about — the `Forget`
    // rule: a button that cannot do anything is a control asking to be
    // understood. `curious_total` counts the eligible ones, held or not,
    // because the press deliberately ignores the daily budget.
    btn.hidden = !(d.enabled && (d.curious_total || 0) > 0);
    const row = btn.closest(".row");
    if (row) {
      row.hidden = btn.hidden;
      const intro = row.previousElementSibling;
      const head = intro && intro.previousElementSibling;
      if (intro) intro.hidden = btn.hidden;
      if (head) head.hidden = btn.hidden;
    }
    clearTimeout(curiousPoll);
    if (d.running && poll) curiousOwed = true;
    curiousPoll = d.running
      ? setTimeout(() => curiousState(false), 5000) : null;
    if (!d.running && curiousOwed) {
      curiousOwed = false;
      // The rows above are what the press was about, so they are what has
      // to change on screen when it lands.
      loadDiagnostics();
      const last = (d.learned || [])[0] || {};
      toast(last.because
        ? `${last.status === "explained" ? "Worked it out" :
            last.status === "guessed" ? "A guess, and a question for you" :
            "Could not tell"}: ${last.because}`
        : "Nothing came back — the add-on log says why");
    }
  } catch (e) {
    clearTimeout(curiousPoll);
    curiousPoll = curiousOwed
      ? setTimeout(() => curiousState(false), 5000) : null;
    if (curiousOwed) return;
    btn.disabled = false;
    btn.textContent = "Ask now";
  }
}

$("#diagCurious")?.addEventListener("click", async () => {
  const btn = $("#diagCurious");
  btn.disabled = true;
  btn.textContent = "Running…";
  try {
    const r = await api("api/curiosity/ask", { method: "POST" });
    curiousOwed = true;
    toast(r.why ? `Asking: ${r.why}` : "Asking — this takes a few minutes");
  } catch (e) {
    toast(e.message);
  }
  curiousState(true);
});

// ------------------------------------------------------------ problem reports
// One row per file under /share/brain/reports, newest first, with a
// checkbox so the two or three about the thing being reported can be
// copied as one text. Fetched when the dialog opens and on Refresh, never
// on a timer: nothing here changes unless something fails.
function reportRows(data) {
  const rows = data.reports || [];
  if (!rows.length) {
    return "<p class=\"hint tight probempty\">No problems recorded. When a run fails "
         + "or brAIn's health changes, one text file appears here.</p>";
  }
  return rows.map((r) => {
    const when = r.ts ? timeAgo(new Date(r.ts * 1000).toISOString()) : "";
    const count = r.count > 1 ? ` <span class="probcount">×${r.count}</span>` : "";
    return `<div class="prow" data-report="${esc(r.name)}">`
      + `<label class="probpick"><input type="checkbox" class="probcheck" `
      + `value="${esc(r.name)}" aria-label="Select ${esc(r.name)}">`
      + `<span class="probwhen">${esc(when)}</span>`
      + `<span class="probhead">${esc(r.headline || r.name)}${count}</span></label>`
      + `<button class="btn tiny probdel" data-prob-del="${esc(r.name)}" `
      + `aria-label="Delete ${esc(r.name)}">Delete</button>`
      + `</div>`;
  }).join("");
}

async function loadReports() {
  const box = $("#probBody");
  if (!box) return;
  box.textContent = "Loading…";
  try {
    box.innerHTML = reportRows(await api("api/reports"));
  } catch (e) {
    box.textContent = "Could not list problem reports: " + e.message;
  }
}

async function reportText(name) {
  const resp = await fetch(`api/reports/${encodeURIComponent(name)}`);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  return resp.text();
}

async function copyReports(names) {
  if (!names.length) { toast("Nothing to copy"); return; }
  const resp = await fetch("api/reports/copy", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ names }),
  });
  if (!resp.ok) { toast(`Could not read the reports (HTTP ${resp.status})`); return; }
  const text = await resp.text();
  await copyOrSelect(text, `${names.length} report${names.length === 1 ? "" : "s"} `
                           + "copied — paste into the issue");
}

$("#probBody").addEventListener("click", async (ev) => {
  const del = ev.target.closest("[data-prob-del]");
  if (!del) return;
  const name = del.dataset.probDel;
  try {
    await api(`api/reports/${encodeURIComponent(name)}`, { method: "DELETE" });
    del.closest(".prow")?.remove();
    if (!$("#probBody").querySelector(".prow")) loadReports();
  } catch (e) {
    toast("Could not delete: " + e.message);
  }
});

// ------------------------------------------------------------- captured runs
// The list under the capture switch: what has been recorded, and the three
// things a person may do with one. Fetched when the dialog opens and after
// every press, never on a timer — nothing here changes unless a card runs.
//
// View is deliberately the first control. Everything else about capture is
// designed so nothing leaves the add-on without a press, and a press you
// make without being able to read what you are sending is not consent.
function capRows(data) {
  const rows = data.captures || [];
  if (!data.enabled && !rows.length) {
    return "<p class=\"hint tight\">Nothing recorded. Switch capture on above "
         + "and the next card run writes the first one.</p>";
  }
  if (!rows.length) {
    return "<p class=\"hint tight\">Capture is on; the next card run writes "
         + "the first file. Nothing has run yet.</p>";
  }
  return rows.map((r) => {
    const when = r.captured_at
      ? timeAgo(new Date(r.captured_at * 1000).toISOString()) : "just now";
    const what = r.question
      ? `“${esc(r.question.slice(0, 70))}”`
      : esc(r.category || r.source || "a card");
    // The labels count is the number that says whether an entry is worth
    // contributing: a capture with no ending on it is a prompt and a reply
    // and nothing to score them against.
    const labels = r.labels
      ? `${r.labels} ending${r.labels === 1 ? "" : "s"} recorded`
      : "no endings yet";
    return `<div class="drow"><div class="dk">${esc(when)}</div>`
      + `<div class="dv">${what} — ${r.findings} finding`
      + `${r.findings === 1 ? "" : "s"}, ${esc(labels)}`
      + `<div class="row tight">`
      + `<button class="btn tiny" data-cap-view="${esc(r.run_id)}">View</button>`
      + `<button class="btn tiny" data-cap-export="${esc(r.run_id)}">Export</button>`
      + `<button class="btn tiny" data-cap-del="${esc(r.run_id)}">Delete</button>`
      + `</div></div></div>`;
  }).join("");
}

async function loadCaptures() {
  const box = $("#capBody");
  if (!box) return;
  box.textContent = "Loading…";
  try {
    const data = await api("api/capture");
    $("#capMax").textContent = String(data.max_files || 50);
    box.innerHTML = capRows(data);
  } catch (e) {
    box.textContent = "Could not list captured runs: " + e.message;
  }
}

// The same fallback `diagCopy` uses, and for the same reason: an ingress
// iframe may be refused the clipboard outright, and a failure that only
// says so leaves the text nowhere a person can reach it.
async function copyOrSelect(text, okMessage) {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMessage);
    return;
  } catch (e) { /* fall through to the textarea */ }
  const box = document.createElement("textarea");
  box.value = text;
  box.style.cssText = "position:fixed;left:0;top:0;width:100%;height:60vh;z-index:99";
  document.body.appendChild(box);
  box.select();
  let copied = false;
  try { copied = document.execCommand("copy"); } catch (e2) { copied = false; }
  if (copied) { box.remove(); toast(okMessage); return; }
  toast("This browser will not let the panel copy — the text is selected, "
        + "press Ctrl/Cmd+C, then Esc");
  box.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") box.remove();
  });
  box.addEventListener("blur", () => box.remove());
}

