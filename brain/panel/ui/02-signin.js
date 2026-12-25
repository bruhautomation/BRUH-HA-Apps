// ------------------------------------------------------------------ auth UI

// Which chip the disclosure popover currently belongs to — also the "is it
// open" flag, so a re-render can refresh it in place instead of leaving a
// stale reading on screen under a live chip. Declared up here because the
// renderers below read it.
let chipPopFor = null;

function renderAuth() {
  const s = state.status;
  const chip = $("#authChip");
  const text = $("#authChipText");
  chip.classList.remove("ok", "warn", "bad", "busy");
  if (!s) return;
  // A working login is not news. The chip is here to say something is wrong
  // (or being checked) — once it's fine it goes away and gives the bar back
  // to usage, where the numbers actually move.
  let settled = false;
  if (!s.authenticated) {
    text.textContent = "Not connected";
    chip.classList.add("warn");
    chip.title = "No Claude credential stored";
  } else if (s.auth_check.state === "checking") {
    text.textContent = "Verifying Claude…";
    chip.classList.add("busy");
    chip.title = "Checking the stored credential";
  } else if (s.auth_check.state === "failed") {
    text.textContent = "Claude auth failed";
    chip.classList.add("bad");
    chip.title = s.auth_check.error || "Claude auth failed";
  } else if (s.auth_check.state === "unreachable") {
    // No answer is not a refusal: the network or Claude, never the sign-in.
    text.textContent = "Can't reach Claude";
    chip.classList.add("warn");
    chip.title = "The last sign-in check got no answer"
      + (s.auth_check.error ? ` (${s.auth_check.error})` : "")
      + ". brAIn checks again by itself.";
  } else {
    settled = true;
    text.textContent = s.auth_source === "shared" ? "Claude · shared login"
      : s.auth_type === "api_key" ? "Claude · API key" : "Claude · subscription";
    chip.classList.add("ok");
    chip.title = text.textContent;
  }
  chip.classList.toggle("hidden", settled);
  // The words are hidden on a phone, so the state has to survive without them.
  chip.setAttribute("aria-label", text.textContent);
  // The chip only ever renders for trouble, and trouble is exactly when
  // there is something to press: it went to the sign-in screen from nowhere
  // before, so the panel could report a failed login and offer no way to
  // answer it.
  chip.title = settled ? chip.title : chip.title + " — press to fix the sign-in";

  // Four states, not three: not connected → connect; asked for the sign-in
  // screen → connect (with a way back); connected but never onboarded → the
  // first-run flow; onboarded → the dashboard.
  const signIn = !s.authenticated || state.showSignIn;
  const ready = s.authenticated && obState.onboarded && !state.showSignIn;
  $("#setup").classList.toggle("hidden", !signIn);
  $("#setupBack").classList.toggle("hidden", !s.authenticated);
  $("#setupTitle").textContent = s.authenticated
    ? "Sign in to Claude again" : "Connect your Claude account";
  $("#onboard").classList.toggle("hidden", signIn || obState.onboarded);
  $("#dash").classList.toggle("hidden", !ready);
  $("#settingsBtn").classList.toggle("hidden", !s.authenticated);
  // `enable_insights: false` takes the one tab only ever filled by a
  // Claude run the scheduler would have queued; Findings stays, since the
  // house checks cost nothing and still file there — and so does
  // Proposals, which the checks pass fills too and which is now the one
  // surface a proposal is offered on.
  const insightsOn = s.insights_enabled !== false;
  document.querySelectorAll('.subtab[data-view="insights"], #segNav .segbtn[data-view="insights"]')
    .forEach((b) => b.classList.toggle("gone", !insightsOn));
  document.querySelectorAll('.viewtab[data-group="insights"]')
    .forEach((b) => { b.dataset.view = insightsOn && ready ? "insights" : "findings"; });
  // Signing in and the first run live where the decisions go (Needs you),
  // so a panel that is not ready yet lands there rather than on an empty
  // grid of cards — from another tab too, where the last pane is remembered.
  // Until it has been ready for a moment: being sent there is not a choice
  // of a pane, so the first press on Insights after signing in opens the cards.
  if (!(ready && renderAuth.was) && groupOf(currentView) !== "insights") delete groupLast.insights;
  renderAuth.was = ready;
  if ((!insightsOn || !ready) && currentView === "insights") {
    switchView("findings");
  } else {
    syncTabs(currentView);
    syncSegNav(currentView);
  }
  renderUsageChip();
  renderPausedChip();
  syncTermMode();
  syncHomeTab();
}

// The house's one clock (#2282): every time of day the page writes goes
// through here, in the style its sentences are said in — the 12- or 24-hour
// preference Home Assistant holds for this person (the shell's
// `state.clock`), else the house's own (`clock_style` on the status poll,
// `numfmt.house_clock_style`), else the browser's. Never a leading zero on
// a 12-hour time ("4:17 PM", not "04:17 PM" or "4:17 pm"): the spelling
// the server's own sentences use (`numfmt.clock_time`).
function clockText(d, clock) {
  const style = clock || shellState.clock
    || { "12h": 12, "24h": 24 }[(state.status || {}).clock_style] || 0;
  const mm = String(d.getMinutes()).padStart(2, "0");
  if (style === 12) return `${d.getHours() % 12 || 12}:${mm} ${d.getHours() < 12 ? "AM" : "PM"}`;
  if (style === 24) return `${String(d.getHours()).padStart(2, "0")}:${mm}`;
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function fmtClock(epoch) {
  const d = new Date(epoch * 1000);
  return isNaN(d.getTime()) ? "" : clockText(d);
}

// An hour of the day on its own, as a setting holds it.
function fmtHour(hour, minute = 0) {
  return clockText(new Date(2000, 0, 1, Number(hour) || 0, minute));
}

// A time a server sent as data ("21:30", "2026-01-09 14:05"), said as every
// other time on the page. Words that hold none are left as they are.
function stampWords(text) {
  const s = String(text || "");
  const at = /^(\d{4}-\d\d-\d\d)(?:[T ](\d\d:\d\d)(?::\d\d)?)?$/.exec(s.trim());
  if (at) {
    const epoch = new Date(`${at[1]}T${at[2] || "12:00"}`).getTime() / 1000;
    if (epoch) return at[2] ? whenAt(epoch) : shortDate(epoch);
  }
  return s.replace(/(^|[^\d:])([01]\d|2[0-3]):([0-5]\d)(?![\d:]|\s*[AP]M)/g,
    (_, before, h, m) => before + fmtHour(h, Number(m)));
}

// A span of clock times: "4:10 PM–6:05 PM", and with the end's weekday
// when it is on another day than the start ("11:40 PM–Sat 1:05 AM"), so a
// stretch across midnight does not read as running backwards (#2282).
function clockSpan(a, b, sep = "\u2013") {
  const x = new Date(a * 1000);
  const y = new Date(b * 1000);
  const end = fmtClock(b);
  if (isNaN(x.getTime()) || isNaN(y.getTime())) return `${fmtClock(a)}${sep}${end}`;
  const other = x.toDateString() !== y.toDateString();
  return `${fmtClock(a)}${sep}${other ? `${WEEKDAY_WORDS[y.getDay()]} ` : ""}${end}`;
}

// Token counts, the way the panel says them everywhere: 41231 -> "41.2k".
// One decimal under 100k and none above it — "412.3k" is three digits of
// precision on a number nobody reads that closely.
function fmtTokens(n) {
  const v = Number(n) || 0;
  if (v < 1000) return String(Math.round(v));
  return (v / 1000).toFixed(v < 100000 ? 1 : 0) + "k";
}

// A weekly reset is days away, so a bare clock time is ambiguous — say which
// day. Same short form the cards use for dates.
function fmtDayClock(epoch) {
  const d = new Date(epoch * 1000);
  if (isNaN(d.getTime())) return "";
  return weekdayDate(epoch) + " " + fmtClock(epoch);
}

// A time in a results list: the clock for today, the day and the clock for
// anything earlier (a bare "3:12 PM" under a result nine days old reads as
// this afternoon). Past a week the date alone, with its year when it is not
// this one.
const OLD_RESULT_DAYS = 7;
function resultIsOld(stamp) {
  return !!stamp && (Date.now() / 1000 - stamp) / 86400 >= OLD_RESULT_DAYS;
}
function fmtWhen(epoch) {
  const d = new Date(epoch * 1000);
  if (isNaN(d.getTime())) return "";
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return fmtClock(epoch);
  if (resultIsOld(epoch)) return shortDate(epoch);
  return weekdayDate(epoch) + ", " + fmtClock(epoch);
}

// Topbar chip: both usage windows — the 5-hour session that gates automatic
// runs, and the weekly one that a Claude plan really runs you out of. Each
// number sits behind its own word, because "19% · 100%" is two readings with
// nothing on screen saying which window either belongs to.
//
// The reset times are behind a press, not a hover. They were in a `title`,
// which on a phone is a fact that exists and cannot be read — and the phone
// is where this pill is most often the only thing on screen worth reading.
// The dot goes warning-coloured once the budget is reached.
const USAGE_PILL_AT = 80;
// Near the end of the week's allowance (#2082): the dot, the bars and the
// words turn to a warning here. 98% of the week behind a green dot read as
// "all fine" two days before Claude stopped answering for the rest of it.
const USAGE_WEEK_NEAR = 90;

function usageWeekNear(u) {
  return !!u && u.week_percent != null && Number(u.week_percent) >= USAGE_WEEK_NEAR;
}

// How much of the week is left and when it comes back, in words: the
// sentence every surface says it in (the pill's disclosure, ⚙ › Model &
// usage and its row on the list, which is where a phone reads it).
function usageWeekWords(u) {
  if (!u || u.week_percent == null) return "";
  const left = Math.max(0, 100 - Math.round(Number(u.week_percent)));
  return `${left}% of this week's Claude usage is left`
    + (u.week_resets_at ? `; it resets ${fmtDayClock(u.week_resets_at)}` : "") + ".";
}

// Why automatic insights are paused at the budget, for the sentences on
// Cards and in ⚙ › Model & usage. What counts is everything the account used
// this session, chats included, so neither says the insights used it; with no
// figure from the account, it is brAIn's estimate that got there.
function usageBudgetWords(u, budgetPct) {
  return (u.source === "account" ? "this session's total Claude usage"
    : "brAIn's estimate of this session's Claude usage")
    + ` has ${Number(u.used_percent) > budgetPct ? "passed" : "reached"} the `
    + `${Math.round(budgetPct)}% where they stop`;
}

// With "No limit" chosen the rate-limit pause is what stops automatic work,
// so it is news the way a reached budget is.
function usageRateLimited(u) {
  return !!(u && u.no_limit && u.rate_limited_until
    && u.rate_limited_until * 1000 > Date.now());
}

function usagePillWanted(u) {
  if (!u) return false;
  if (u.blocked || usageRateLimited(u)) return true;
  return (Number(u.used_percent) || 0) > USAGE_PILL_AT
    || (Number(u.week_percent) || 0) > USAGE_PILL_AT;
}

function renderUsageChip() {
  const s = state.status;
  const chip = $("#usageChip");
  const u = s && s.authenticated && s.usage;
  // The numbers live in ⚙ → Model & usage. The header carries them only
  // when they are news: past USAGE_PILL_AT in either window, or with
  // automatic insights paused by the budget. A pill reading "Session 3%"
  // on every visit is a reading nobody acts on, beside a status line that
  // already says whether brAIn is working.
  if (!u || u.used_percent == null || !usagePillWanted(u)) {
    chip.classList.add("hidden");
    if (chipPopFor === chip) closeChipPop();
    return;
  }
  const hasWeek = u.week_percent != null;
  // An estimate is a different reading, and the pill has to say so on its
  // face. When the tracker fails the fallback counts brAIn's own insight
  // runs, which on a home that mostly uses the terminal and the chat is 0%
  // that never moves — a live-looking number that is neither live nor the
  // account's. The `~` is the same prefix the spinner's token estimate
  // uses, and the dot carries the trouble so nothing gains a second chip.
  const est = u.source !== "account";
  $("#usageChipPct").textContent = `${est ? "~" : ""}${Math.round(u.used_percent)}%`;
  $("#usageChipWeekPct").textContent = hasWeek ? `${Math.round(u.week_percent)}%` : "";
  $("#usageChipWeek").classList.toggle("hidden", !hasWeek);
  const halted = !!u.blocked || usageRateLimited(u);
  const weekNear = usageWeekNear(u);
  chip.classList.toggle("ok", !halted && !est && !weekNear);
  chip.classList.toggle("warn", halted || est || weekNear);
  chip.removeAttribute("title");
  chip.setAttribute("aria-label",
    `Claude usage — session ${est ? "an estimated " : ""}`
    + `${Math.round(u.used_percent)}%`
    + (hasWeek ? `, week ${Math.round(u.week_percent)}%` : "")
    + (est ? (estimateFor(u.limits)
      ? `. Your account's own usage has been unavailable for ${estimateFor(u.limits)}.`
      : ". Your account's own usage is unavailable.") : "")
    + (halted ? ". Automatic insights are paused until it resets." : "")
    + (weekNear ? `. ${usageWeekWords(u).replace(/\.$/, "")}` : "")
    + ". Press for detail.");
  chip.classList.remove("hidden");
  // Keep an open disclosure honest: usage polls every few seconds.
  if (chipPopFor === chip) fillUsagePop();
}

// Both windows, each with its number and when it rolls over — the two facts
// the pill itself has no room for. A window with no known reset is listed
// with its reading and no time rather than left out: the reading is real
// either way, and a missing row reads as a missing window.
function fillUsagePop() {
  setChipPop($("#usageChip"), "Claude usage", usagePopHtml());
}

// The usage disclosure's body, shared by the pill and the phone's status
// dot, so a phone reads the same two windows and the same notes.
function usagePopHtml() {
  const u = (state.status && state.status.usage) || {};
  const rows = [];
  const row = (name, pct, when) =>
    `<div class="prow"><span class="pname">${esc(name)}`
    + (when ? `<span class="pwhen">${esc(when)}</span>` : "")
    + `</span><span class="pval">${Math.round(pct)}%</span></div>`;
  rows.push(row(u.source === "account" ? "Session · 5 hours"
                                       : "Session · 5 hours (estimated)",
    u.used_percent || 0,
    u.resets_at ? `resets ${fmtClock(u.resets_at)}` : ""));
  if (u.week_percent != null) {
    rows.push(row("This week", u.week_percent,
      u.week_resets_at ? `resets ${fmtDayClock(u.week_resets_at)}` : ""));
  }
  if (usageWeekNear(u)) {
    rows.push(`<p class="pnote"><b>${esc(usageWeekWords(u))}</b> Everything brAIn `
      + `does and everything you ask it draws on the same week.</p>`);
  }
  const trouble = limitsNote(u);
  if (trouble) rows.push(trouble);
  // The budget only ever throttles brAIn's own scheduled work, so it belongs
  // here beside the number it is measured against — not in a separate chip
  // repeating a percentage the pill is already showing. When it has been
  // reached this is the only place that says so, so it says it plainly.
  if (u.no_limit) {
    rows.push(budgetNoLimitNote(u));
  } else if (u.budget_percent != null) {
    rows.push(u.blocked
      ? `<p class="pnote"><b>Automatic insights are paused.</b> The session `
        + `window is past your <b>${Math.round(u.budget_percent)}%</b> budget`
        + (u.resets_at ? `, and resumes when it rolls over at `
                       + `<b>${esc(fmtClock(u.resets_at))}</b>` : "")
        + `. Anything you ask for by hand still runs, and the budget is in `
        + `<b>⚙ Settings</b> if it is set too tight.</p>`
      : `<p class="pnote">Automatic insights pause once the session window `
        + `passes <b>${Math.round(u.budget_percent)}%</b>, leaving the rest of `
        + `your Claude account to you. Asking a question by hand always runs.</p>`);
  }
  rows.push(spendRows(u));
  return rows.join("");
}

// "No limit: run until Anthropic rate-limits": no budget is measured, so
// the note says what does stop automatic work — Anthropic's own limit —
// and, while it has, when it lifts.
function budgetNoLimitNote(u) {
  if (usageRateLimited(u)) {
    return `<p class="pnote"><b>Automatic insights are paused.</b> Anthropic `
      + `rate-limited brAIn; they resume at `
      + `<b>${esc(fmtClock(u.rate_limited_until))}</b>. Anything you ask for `
      + `by hand still runs.</p>`;
  }
  if (u.blocked) {
    return `<p class="pnote"><b>Automatic insights are paused.</b> Your Claude `
      + `account's session is spent`
      + (u.resets_at ? `, and they resume when it rolls over at `
                     + `<b>${esc(fmtClock(u.resets_at))}</b>` : "")
      + `. Anything you ask for by hand still runs.</p>`;
  }
  return `<p class="pnote">Automatic insights have <b>no limit</b>: they keep `
    + `running until Anthropic rate-limits, then pause until the reset. Asking `
    + `a question by hand always runs.</p>`;
}

// Why the percentage above is an estimate rather than the account's own.
//
// When the usage tracker fails, its file goes stale, the panel falls back
// to counting brAIn's own insight runs against a rough plan allowance, and
// the weekly window disappears entirely — so on a home that mostly uses the
// terminal and the chat the pill sits at 0% and never moves. That is
// indistinguishable from a broken sensor, and the only thing this popover
// used to say about it was "sign in with your Claude subscription", which
// sends somebody who IS signed in to redo the one thing that was working.
//
// The tracker knows exactly what stopped it, so its own status is what gets
// said, with the two codes people misread spelled out: a rate limit is the
// endpoint's, not the account's, and an API key has no window to report.
//
// Every case also says how long the figure has been an estimate (1576):
// "an estimate" read the same five minutes in and a day and a half in.
function estimateFor(lim) {
  const since = Number(lim && lim.estimate_since) || 0;
  const s = Date.now() / 1000 - since;
  if (!since || s < 60) return "";
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 2 * 86400) {
    const h = Math.floor(s / 3600);
    return `${h} hour${h === 1 ? "" : "s"}`;
  }
  return `${Math.floor(s / 86400)} days`;
}

function limitsNote(u) {
  const lim = u && u.limits;
  if (!lim || !lim.code) return "";
  const age = estimateFor(lim);
  const back = (age ? ` The figure has been an estimate for <b>${esc(age)}</b>.`
                    : "")
    + (lim.next_attempt
      ? ` brAIn tries again at <b>${esc(fmtClock(lim.next_attempt))}</b>.` : "");
  const say = (head, body) =>
    `<p class="pnote"><b>${head}</b> ${body}${back}</p>`;
  switch (lim.code) {
    case "no_oauth_token":
      return say("Your account's real usage is not available.",
        `Nothing has signed in with a Claude subscription yet — the figure `
        + `above is an estimate from brAIn's own runs. Sign in from `
        + `<b>⚙ › Account</b>.`);
    case "api_key_has_no_usage_limits":
      return say("An API key has no usage window.",
        `It bills per token instead, so there is no session or weekly `
        + `percentage to report. The figure above is brAIn's own spend `
        + `against a rough allowance.`);
    case "http_401":
      return say("Anthropic refused the saved credential.",
        `The sign-in has expired or been revoked, so the figure above is an `
        + `estimate. Signing in again restores the real numbers.`);
    case "oauth_token_lacks_usage_scope":
      return say("This sign-in cannot read your usage.",
        `The saved token runs Claude perfectly, but <b>ha login</b> is built `
        + `on <b>claude setup-token</b>, which asks Anthropic only for `
        + `permission to run Claude — so running it again will not help. `
        + `Open <b>⚙ › Account › Sign in again</b> and choose `
        + `<b>Sign in to your Claude account</b>: it asks for the permission `
        + `this figure needs, no terminal involved, and the real numbers come `
        + `back on the next poll.`);
    case "oauth_token_awaiting_refresh":
      // Bounded: `usage_store` flips `needs_nothing` off once this has
      // stood for hours, because "wait" is only an answer while waiting
      // can work — and the sentence has to change with it, or a stuck
      // tracker reads exactly like a working one for a day.
      if (lim.stuck) {
        return say("Your sign-in's token has lapsed and brAIn has not "
          + "managed to renew it.",
          `brAIn renews it itself and has been trying for hours without an `
          + `answer it can use, so something is in the way — the add-on log `
          + `says what. The figure above is an estimate meanwhile. If the log `
          + `says the renewal was refused, sign in again from `
          + `<b>⚙ › Account › Sign in again</b>.`);
      }
      return say("Your sign-in is fine — its token is between refreshes.",
        `An access token lives for a few hours and brAIn renews it itself `
        + `on the next poll. Nothing is wrong and <b>signing in again will `
        + `not make it arrive sooner</b>. The figure above is an estimate `
        + `until then.`);
    case "oauth_renewal_rate_limited":
      // Nothing to do at any age, like the endpoint's own 429: the tracker
      // waits on a ladder and asks again by itself.
      return say("Your sign-in is fine — Anthropic is rate limiting its renewal.",
        `The access token lapsed and Anthropic is refusing brAIn's requests `
        + `to renew it for now, so brAIn waits a little longer each time. `
        + `<b>Signing in again will not make it arrive sooner.</b> The figure `
        + `above is an estimate until a renewal goes through.`);
    case "http_403":
      return say("Anthropic refused to show your usage.",
        `It did not say why. The figure above is an estimate; signing in `
        + `again from <b>⚙ › Account › Sign in again</b> is what `
        + `usually fixes it.`);
    case "http_429":
      // Still nothing to do (`needs_nothing` stays true at any age), but
      // past a day the sentence that says it lifts on its own is the one
      // a person stops believing, so it says how long it has stood.
      if (lim.overdue) {
        return say("Anthropic's usage endpoint has refused brAIn for over a day.",
          `Every request has been answered with a rate limit, so the figure `
          + `above is brAIn's own estimate. This is not your account's usage; `
          + `brAIn keeps asking, a little less often each time and at least `
          + `twice a day, and the add-on log says what it was told.`);
      }
      return say("Anthropic is rate-limiting the usage endpoint itself.",
        `This is not your account's usage and no amount of quota clears it. `
        + `The figure above is an estimate until it lifts.`);
    case "network_error":
      return say("brAIn could not reach Anthropic.",
        `The figure above is an estimate from brAIn's own runs until the `
        + `connection comes back.`);
    case "not_running":
      return say("The usage tracker has not reported yet.",
        `It writes its first reading shortly after the add-on starts; until `
        + `then the figure above is an estimate.`);
    case "stale":
      return say("The usage tracker has stopped reporting.",
        `The figure above is an estimate from brAIn's own runs. The add-on `
        + `log says what happened.`);
    default:
      return say("brAIn could not read your account's usage.",
        `The tracker reported <b>${esc(lim.code)}</b>, so the figure above `
        + `is an estimate from brAIn's own runs.`);
  }
}

// Where the session went — the half of "you are at 41%" that the pill has
// never been able to answer.
//
// Grouped under the household's names by the server (`usage_store.
// spend_group`, one table), each with its share of what the list adds up to:
// never a run's id, never a token count. Deliberately scoped, and the note
// says what is NOT in it: chats in Ask and the terminal are never booked
// into this ledger, so a list read as exhaustive is how somebody concludes a
// long chat was free.
function spendRows(u) {
  const rows = u && u.breakdown;
  if (!rows || !rows.length) return "";
  const out = [`<div class="psub">What brAIn's own work used, this session</div>`];
  rows.forEach((r) => {
    const share = Number(r.share) || 0;
    out.push(`<div class="prow"><span class="pname">${esc(r.label || "Other brAIn work")}</span>`
      + `<span class="pval">${share < 1 ? "under 1%" : `${share}%`}</span></div>`);
  });
  out.push(`<p class="pnote">`
    + `Shares of brAIn's own work only. Your chats in Ask and the terminal are not in this list`
    + (u.source === "account"
      ? `; they are in the percentage above, which is your whole Anthropic account.`
      : `. The percentage above is brAIn's own work in the last 5 hours against a rough `
        + `<b>${esc(u.plan_label || "plan")}</b> allowance, while your account's own `
        + `usage is unavailable.`)
    + `</p>`);
  return out.join("");
}

// Topbar chip that says WHY nothing is auto-generating — and undoes it.
//
// Only for the reason a press can do something about. "Usage budget
// reached" used to get a chip of its own, sitting next to a usage pill
// already reporting the very number it was about — the same fact twice,
// wrapping the bar onto a second row to say it. The pill carries that state
// itself: its dot goes warning-coloured and its popover explains what the
// budget gates and when the window rolls over. What is left here is the one
// thing that is a switch somebody turned off.
function renderPausedChip() {
  const s = state.status;
  const chip = $("#pausedChip");
  const text = $("#pausedChipText");
  let label = "";
  let mode = "";
  if (s && s.authenticated && s.settings && s.settings.auto_enabled === false) {
    label = "Auto insights off";
    mode = "off";
    chip.title = "Turn automatic insights back on";
  }
  text.textContent = label;
  chip.dataset.mode = mode;
  if (label) {
    chip.setAttribute("aria-label",
      "Automatic insights are off — press to turn them on");
  }
  chip.classList.toggle("hidden", !label);
  if (!label && chipPopFor === chip) closeChipPop();
  renderStatusDot();
}

// The phone's header holds the logo, one dot and ⚙ (docs/design/ui-
// redesign-2026-10.md, PR 10): the three chips above are a wider screen's.
// So the dot carries the worst of what they and the status line would say,
// and pressing it opens the same disclosure with each of them in words and
// the press each chip itself is. Nothing the chips report is lost on a
// phone — it is one press further away, which is where a reading that is
// not news belongs anyway. Its colour is never the only signal: the label
// says the state, and the popover says it in a sentence.
const DOT_RANK = { watching: 0, needs_restart: 1, paused: 1, degraded: 2, signed_out: 3 };

function statusDotState() {
  const s = state.status || {};
  let kind = statusSaid().kind;
  const raise = (k) => {
    if ((DOT_RANK[k] || 0) > (DOT_RANK[kind] || 0)) kind = k;
  };
  if (!$("#authChip").classList.contains("hidden")) {
    raise($("#authChip").classList.contains("busy") ? "paused" : "signed_out");
  }
  if (!$("#pausedChip").classList.contains("hidden")) raise("paused");
  const u = s.usage || {};
  if (!$("#usageChip").classList.contains("hidden") && u.blocked) raise("paused");
  return kind;
}

// brAIn's one status, as every line of the page says it: the dot, the line
// on Needs you, Model & usage's first sentence and Diagnostics' row. The
// state and the words are the server's (`brain_status.derive`). A pending
// restart is a card of its own, so with something else wrong the something
// else is what gets said (`also`).
function statusSaid() {
  const st = (state.status && state.status.status) || {};
  const kind = st.state || "watching";
  const text = (t) => String(t).replace(/\.$/, "");
  if (kind === "needs_restart" && st.also) return { kind: "degraded", text: text(st.also) };
  if (kind === "watching") return { kind, text: watchingWords() };
  return { kind, text: text(st.sentence || st.label || "Watching") };
}

function watchingWords() {
  const look = ((state.status || {}).status || {}).last_look_at;
  return look ? `Watching · last look ${agoWords(look)}` : "Watching";
}

// Whether brAIn has something wrong with it, by the state above.
function statusWrong() {
  return ["degraded", "signed_out"].includes(statusSaid().kind);
}

function renderStatusDot() {
  const dot = $("#statusDot");
  if (!dot) return;
  const kind = statusDotState();
  dot.dataset.state = kind;
  // A phone shows the dot only when there is something to do: sign in, or
  // put back a part of brAIn that has stopped.
  dot.toggleAttribute("data-due", kind === "signed_out"
    || !!((state.status || {}).status || {}).stopped);
  dot.setAttribute("aria-label", `brAIn: ${statusSaid().text}. Press for detail.`);
  if (chipPopFor === dot) fillStatusPop();
}

function fillStatusPop() {
  const dot = $("#statusDot");
  const rows = [`<p class="pnote">${esc(statusSaid().text)}</p>`];
  const press = (id, text) =>
    `<button type="button" class="chip clickable dotpress" data-press="${id}">`
    + `<span class="dot"></span><span>${esc(text)}</span></button>`;
  if (!$("#authChip").classList.contains("hidden")) {
    rows.push(press("authChip", $("#authChipText").textContent));
  }
  if (!$("#pausedChip").classList.contains("hidden")) {
    rows.push(press("pausedChip", $("#pausedChipText").textContent));
  }
  if (!$("#usageChip").classList.contains("hidden")) rows.push(usagePopHtml());
  setChipPop(dot, "brAIn", rows.join(""));
}

$("#statusDot").addEventListener("click", () =>
  toggleChipPop($("#statusDot"), fillStatusPop));
// A press inside the dot's disclosure is the chip's own press, so the two
// routes cannot come to mean different things.
$("#chipPop").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-press]");
  if (!b) return;
  const chip = document.getElementById(b.dataset.press);
  closeChipPop();
  if (chip) chip.click();
});

// ------------------------------------------------------- chip disclosures

function setChipPop(anchor, title, bodyHtml) {
  const pop = $("#chipPop");
  $("#chipPopTitle").textContent = title;
  $("#chipPopBody").innerHTML = bodyHtml;
  pop.classList.remove("hidden");
  chipPopFor = anchor;
  anchor.setAttribute("aria-expanded", "true");
  positionChipPop();
}

// Under the chip and right-aligned with it, then pulled back inside the
// viewport — the chips live at the right-hand end of the bar, and on a phone
// that end is the screen edge.
function positionChipPop() {
  if (!chipPopFor) return;
  const pop = $("#chipPop");
  const a = chipPopFor.getBoundingClientRect();
  // An anchor with no box is an anchor that has gone: ⋯ → Model opens this
  // from a menu item, and the same press closes the menu behind it. There
  // is nothing left to measure against, so the next reposition would put
  // the popover in the top-left corner of the screen — measured at (8, 6)
  // after a resize. Same call as `scroll` makes: a popover that has lost
  // the thing it points at is dismissed, not relocated.
  if (!a.width && !a.height) { closeChipPop(); return; }
  // Height is bounded to what is left on the side it opens, and the
  // overflow scrolls. It never mattered while this held two rows and a
  // sentence; the spend breakdown is up to seven more, and a popover whose
  // last rows are under the bottom of the screen is a list with no end —
  // the same failure the tooltips had sideways, for the same reason: CSS
  // cannot see the edge. Measured before the width, because a scrollbar
  // appearing changes it.
  //
  // Below the anchor by default — every chip lives in the top bar — but
  // flipped above when below cannot hold it and above holds more: the chat
  // meta line's model button anchors one of these from the bottom edge of
  // the screen, where "below" is no room at all.
  const below = window.innerHeight - a.bottom - 14;
  const above = a.top - 14;
  const flip = below < 180 && above > below;
  pop.style.maxHeight = Math.max(180, flip ? above : below) + "px";
  const w = pop.offsetWidth;
  const left = Math.max(8, Math.min(a.right - w, window.innerWidth - w - 8));
  pop.style.left = Math.round(left) + "px";
  pop.style.top = flip
    ? Math.round(Math.max(8, a.top - 6 - pop.offsetHeight)) + "px"
    : Math.round(a.bottom + 6) + "px";
}

function closeChipPop() {
  if (!chipPopFor) return;
  chipPopFor.setAttribute("aria-expanded", "false");
  // Back to the button it came from, for somebody on a keyboard only: after
  // a mouse press the next Space is a scroll, not that button again.
  if (chipPopKeyed && $("#chipPop").contains(document.activeElement)) {
    chipPopFor.focus({ preventScroll: true });
  }
  chipPopKeyed = false;
  chipPopFor = null;
  $("#chipPop").classList.add("hidden");
}

// On a keyboard. The popover is at the end of the document, so Tab from its
// button went on to the page, which scrolled, which closed it. Tab and the
// arrows go into it instead, and past its last press Tab carries on from
// the button.
let chipPopKeyed = false;
function focusChipPop(i) {
  const pop = $("#chipPop");
  const row = pop.querySelectorAll("button:enabled, a[href]")[i];
  if (!row) return;
  chipPopKeyed = true;
  row.focus({ preventScroll: true });
  const r = row.getBoundingClientRect();
  const box = pop.getBoundingClientRect();
  if (r.bottom > box.bottom) pop.scrollTop += r.bottom - box.bottom + 8;
  else if (r.top < box.top) pop.scrollTop -= box.top - r.top + 8;
}
document.addEventListener("keydown", (ev) => {
  const step = { Tab: ev.shiftKey ? -1 : 1, ArrowDown: 1, ArrowUp: -1 }[ev.key];
  if (!chipPopFor || !step || ev.altKey || ev.ctrlKey || ev.metaKey) return;
  const rows = [...$("#chipPop").querySelectorAll("button:enabled, a[href]")];
  const at = rows.indexOf(document.activeElement);
  if (!rows.length || (at < 0 && (document.activeElement !== chipPopFor || step < 0))) return;
  const next = at + step;
  if (ev.key === "Tab" && (next < 0 || next >= rows.length)) {
    closeChipPop();
    if (next < 0) ev.preventDefault();
    return;
  }
  ev.preventDefault();
  focusChipPop((next + rows.length) % rows.length);
});

// A press on the chip toggles its own disclosure; a press anywhere else
// dismisses it. Nothing here traps focus or locks the page — it is a label
// that got too long, not a dialog.
function toggleChipPop(anchor, fill) {
  if (chipPopFor === anchor) closeChipPop();
  else { closeChipPop(); fill(); }
}

document.addEventListener("click", (ev) => {
  if (!chipPopFor) return;
  // Inside the popover, or on the control that owns it. The second is not a
  // nicety: this listener runs after the handler that opened the popover, so
  // without it every press would open and immediately close again. It used
  // to name `.chip.clickable` specifically, which meant any OTHER control
  // that opened one — a finding's "Remind me later", say — could never show
  // it at all.
  // The path, not `closest`: a press in the popover that fills it again
  // (Past versions, once read) has taken its own row off the page by now.
  if (ev.composedPath().includes($("#chipPop"))) return;
  if (chipPopFor.contains(ev.target)) return;
  closeChipPop();
});
window.addEventListener("resize", () => positionChipPop());
window.addEventListener("scroll", (ev) => {
  // A long one scrolls inside itself; only the page moving loses its place.
  if (ev.target !== $("#chipPop")) closeChipPop();
}, true);

function bindSetup() {
  document.querySelectorAll(".setup .tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".setup .tab").forEach((t) => t.classList.toggle("active", t === tab));
      document.querySelectorAll(".setup .pane").forEach((p) =>
        p.classList.toggle("active", p.dataset.pane === tab.dataset.pane));
    });
  });

  // Two sign-ins, and the difference is an OAuth SCOPE rather than a style.
  // `account` is `claude auth login`, which asks Anthropic for `user:profile`
  // among others and so can read the usage figures; `token` is
  // `claude setup-token`, which asks for `user:inference` alone and is the
  // only one of the two that can be copied into the file the other BRUH
  // add-ons read. Neither replaces the other — see `engine.FLOW_MODES`.
  const startSetup = async (mode) => {
    const btns = [$("#setupStart"), $("#setupStartToken")];
    btns.forEach((b) => { if (b) b.disabled = true; });
    $("#setupErr").classList.add("hidden");
    try {
      await api("api/auth/setup/start", {
        method: "POST", body: JSON.stringify({ mode }),
      });
      pollSetup();
    } catch (e) {
      showSetupError(e.message);
      btns.forEach((b) => { if (b) b.disabled = false; });
    }
  };

  $("#setupStart").addEventListener("click", () => startSetup("account"));
  $("#setupStartToken").addEventListener("click", () => startSetup("token"));

  $("#setupSubmit").addEventListener("click", async () => {
    const code = $("#setupCode").value.trim();
    if (!code) return;
    $("#setupSubmit").disabled = true;
    try {
      await api("api/auth/setup/code", { method: "POST", body: JSON.stringify({ code }) });
    } catch (e) {
      showSetupError(e.message);
      $("#setupSubmit").disabled = false;
    }
  });

  $("#setupCancel").addEventListener("click", async () => {
    await api("api/auth/setup/cancel", { method: "POST" }).catch(() => {});
    resetSetupUI();
  });

  $("#pasteSave").addEventListener("click", () => saveToken($("#pasteToken").value));
  $("#apiSave").addEventListener("click", () => saveToken($("#apiKey").value));
}

async function saveToken(value) {
  value = (value || "").trim();
  if (!value) return;
  try {
    await api("api/auth/token", { method: "POST", body: JSON.stringify({ token: value }) });
    toast("Connected! Verifying with Claude…");
    state.showSignIn = false;   // same reason as the guided flow's `done`
    await refreshStatus();
  } catch (e) {
    toast(e.message);
  }
}

function showSetupError(msg) {
  const box = $("#setupErr");
  box.textContent = msg;
  box.classList.remove("hidden");
}

function resetSetupUI() {
  clearTimeout(state.setupTimer);
  $("#setupStart").disabled = false;
  if ($("#setupStartToken")) $("#setupStartToken").disabled = false;
  $("#setupUrlBox").classList.add("hidden");
  $("#setupCodeRow").classList.add("hidden");
  $("#setupPhase").classList.add("hidden");
  $("#setupSubmit").disabled = false;
}

async function pollSetup() {
  clearTimeout(state.setupTimer);
  let st;
  try {
    st = await api("api/auth/setup/status");
    pollSetup.failures = 0;
  } catch (e) {
    // NEVER let a transient fetch failure kill the poll loop (mobile apps
    // suspend the webview in the background and abort in-flight requests —
    // previously that left the UI frozen on "Exchanging code…" even after
    // the backend had finished). Keep retrying quietly.
    pollSetup.failures = (pollSetup.failures || 0) + 1;
    if (pollSetup.failures > 5) showSetupError("Connection to the add-on lost — retrying…");
    state.setupTimer = setTimeout(pollSetup, 3000);
    return;
  }
  const phaseChip = $("#setupPhase");
  const phaseText = $("#setupPhaseText");
  phaseChip.classList.remove("hidden");
  phaseChip.classList.add("busy");
  // Surface flow errors whatever the phase — a failed code exchange loops
  // back to awaiting_code with a fresh link, and the error explains that.
  if (st.error) showSetupError(st.error);
  else $("#setupErr").classList.add("hidden");
  const detail = $("#setupDetail");
  if (st.phase === "working" && st.detail) {
    detail.textContent = st.detail;
    detail.classList.remove("hidden");
  } else {
    detail.classList.add("hidden");
  }
  if (st.phase === "starting") {
    phaseText.textContent = st.error ? "Getting a fresh link…" : "Preparing sign-in…";
    $("#setupUrlBox").classList.add("hidden");
    $("#setupSubmit").disabled = true;
  }
  if (st.phase === "awaiting_code") {
    phaseText.textContent = "Waiting for your code";
    if (st.url) {
      $("#setupUrlBox").classList.remove("hidden");
      const a = $("#setupUrl");
      a.href = st.url;
      a.textContent = st.url;
    }
    $("#setupCodeRow").classList.remove("hidden");
    $("#setupSubmit").disabled = false;
    if (st.error && pollSetup.lastPhase !== "awaiting_code") {
      // fresh link after a failed attempt — the old code is dead
      $("#setupCode").value = "";
    }
  }
  if (st.phase === "working") {
    if (pollSetup.lastPhase !== "working") pollSetup.workingSince = Date.now();
    const secs = Math.round((Date.now() - (pollSetup.workingSince || Date.now())) / 1000);
    phaseText.textContent = secs > 15
      ? `Exchanging code… ${secs}s (can take a minute — we'll keep nudging it)`
      : "Exchanging code…";
    $("#setupCodeRow").classList.remove("hidden"); // keep Cancel reachable
    $("#setupSubmit").disabled = true;
  }
  const was = pollSetup.lastPhase;
  pollSetup.lastPhase = st.phase;
  // "done" is a state the server keeps reporting for as long as the
  // credential lives, so the toast is for ARRIVING there — from a phase
  // this page watched — never for finding it there on a tab switch.
  if (st.phase === "done"
      && !["starting", "awaiting_code", "working"].includes(was)) return;
  if (st.phase === "done") {
    phaseChip.classList.remove("busy");
    phaseChip.classList.add("ok");
    phaseText.textContent = "Connected!";
    toast("Claude account connected");
    resetSetupUI();
    // A sign-in that succeeded is the end of asking for the sign-in screen.
    // Without this the screen is sticky in exactly the case it was added
    // for — signing in AGAIN over a credential that had stopped working —
    // because `authenticated` was already true and so nothing else here
    // would ever take it down.
    state.showSignIn = false;
    await refreshStatus(true);
    return;
  }
  if (st.phase === "error") {
    showSetupError(st.error || "Sign-in failed — try again or use the token tab.");
    resetSetupUI();
    return;
  }
  state.setupTimer = setTimeout(pollSetup, 1500);
}

