// -------------------------------------------------------- settings modal
// Auto-saves on change (no Save button) — the point is setting a budget in
// two taps. Slider commits on release ("change"), not on every pixel.

// The sentence Model & usage opens on (#1188): what is wrong with brAIn, in
// the status line's own words, then whether its automatic work is running or
// paused, and when it starts again, in words a person acts on. Why a figure is an estimate, the token counts and the breakdown
// are the Details fold's; asking by hand is never paused, so it is said
// only beside a pause.
function usageLeadWords(usage, budgetPct, noLimit, autoOn) {
  const said = usageLeadSentence(usage, budgetPct, noLimit, autoOn);
  // Near the end of the week, the sentence says how much is left and when
  // it comes back whatever else it says (#2082).
  if (usageWeekNear(usage)) {
    return { text: `${said.text} Only ${usageWeekWords(usage).charAt(0).toLowerCase()}`
      + usageWeekWords(usage).slice(1), warn: true };
  }
  return said;
}

function usageLeadSentence(usage, budgetPct, noLimit, autoOn) {
  const paused = usagePausedSentence(usage, budgetPct, noLimit, autoOn);
  if (!statusWrong()) {
    return paused || { text: "brAIn is working normally.", warn: false };
  }
  return { text: `${statusSaid().text}.${paused ? " " + paused.text : ""}`, warn: true };
}

// Null while the automatic work runs.
function usagePausedSentence(usage, budgetPct, noLimit, autoOn) {
  const u = usage || {};
  const at = (t) => (t ? ` They start again at ${fmtClock(t)}.` : "");
  const byHand = " Anything you ask brAIn still runs.";
  if (autoOn === false) {
    return { text: "Automatic insights are switched off." + byHand, warn: false };
  }
  if (noLimit && usageRateLimited({ ...u, no_limit: true })) {
    return { text: "Automatic insights are paused: Claude has asked brAIn to slow down."
      + at(u.rate_limited_until) + byHand, warn: true };
  }
  if (u.blocked) {
    return { text: (noLimit
      ? "Automatic insights are paused: this session of your Claude plan is used up."
      : `Automatic insights are paused: ${usageBudgetWords(u, budgetPct)}.`)
      + at(u.resets_at) + byHand,
      warn: true };
  }
  return null;
}

// What the opening sentence was last drawn from, so the status poll can say
// it again (`syncStatusWords`).
let usageLeadFrom = null;

function renderUsageLead() {
  if (!usageLeadFrom) return;
  const said = usageLeadWords(...usageLeadFrom);
  const lead = $("#usageLead");
  lead.textContent = said.text;
  lead.classList.toggle("calm", !said.warn);
}

function renderUsageMeter(usage, budgetPct, noLimit, autoOn) {
  usageLeadFrom = [usage, budgetPct, noLimit, autoOn];
  renderUsageLead();
  if (!usage) return;
  const pct = Math.min(100, usage.used_percent || 0);
  const fill = $("#usageFill");
  fill.style.width = pct + "%";
  // Each meter says its figure beside it, on the row's own basis: used.
  const est = usage.source !== "account" ? "about " : "";
  const pctSay = $("#usagePct");
  if (pctSay) pctSay.textContent = `${est}${Math.round(usage.used_percent || 0)}% used`;
  fill.classList.toggle("over", noLimit ? !!usage.blocked : pct >= budgetPct);
  // No budget, no mark: a line at 100% would read as a cap that is not there.
  $("#usageMark").style.left = Math.min(100, budgetPct) + "%";
  $("#usageMark").classList.toggle("hidden", !!noLimit);
  const week = usage.week_percent;
  const weekFill = $("#usageWeekFill");
  if (weekFill) {
    weekFill.style.width = (week == null ? 0 : Math.min(100, week)) + "%";
    weekFill.classList.toggle("over", usageWeekNear(usage));
    weekFill.parentElement.classList.toggle("hidden", week == null);
    const weekLabel = weekFill.parentElement.previousElementSibling;
    if (weekLabel) weekLabel.classList.toggle("hidden", week == null);
    const weekSay = $("#usageWeekPct");
    if (weekSay) weekSay.textContent = week == null ? "" : `${Math.round(week)}% used`;
  }
  const spent = usage.window_tokens >= 1000
    ? `${Math.round(usage.window_tokens / 1000)}k` : String(usage.window_tokens || 0);
  const reset = usage.resets_at ? `, resets ${fmtClock(usage.resets_at)}` : "";
  // The weekly window isn't budgeted against, but it is the one that ends a
  // Claude plan's week — so it is stated wherever the session is.
  const weekLine = week == null ? ""
    : ` Week ${Math.round(week)}%`
      + (usage.week_resets_at ? `, resets ${fmtDayClock(usage.week_resets_at)}.` : ".");
  $("#usageText").textContent = (usage.source === "account"
    ? `Session ${Math.round(usage.used_percent || 0)}%${reset}.`
    : `Session about ${Math.round(usage.used_percent || 0)}% (≈${spent} tokens by brAIn, `
      + `an estimate${estimateFor(usage.limits)
        ? ` for ${estimateFor(usage.limits)}` : ""})${reset}.`) + weekLine
    + (noLimit ? " No budget mark." : ` Budget mark at ${budgetPct}%.`);
  // Why the figure is an estimate, when it is one, and what brAIn's own
  // runs spent: the same two blocks the header pill's popover carries.
  const detail = $("#usageDetail");
  if (detail) {
    let html = "";
    try { html = limitsNote(usage) + spendRows(usage); } catch (e) { html = ""; }
    detail.innerHTML = html;
  }
}

// The budget slider's last position: "No limit", the setting
// `budget_no_limit` rather than a percentage. 5-100 mean what they always did.
const BUDGET_NO_LIMIT = 105;

// What the slider is set to, in words, and what that means for automatic
// work: a percentage stops it at that point; "No limit" lets it run until
// Anthropic itself rate-limits, and while it has, says when it comes back.
function renderBudgetWords(value, usage) {
  const v = Number(value);
  const noLimit = v > 100;
  const pct = Math.round(v);
  const said = noLimit ? "No limit: run until Anthropic rate-limits"
    : `${pct}% of a 5-hour session`;
  const note = $("#setBudgetNote");
  $("#setBudgetFor").textContent = noLimit ? "Automatic insights may use"
    : "Automatic insights stop when your total Claude usage reaches";
  $("#setBudgetVal").textContent = said;
  $("#setBudget").setAttribute("aria-valuetext", said);
  // The line says what happens at the limit the label above names, never
  // the limit again; "Asking by hand always runs" is the switch's own line,
  // and a pause in force is the section's opening sentence (`usageLead`).
  note.textContent = noLimit
    ? "Past 100% they keep going, then pause until the session resets."
    : "Past that they wait for the session to reset.";
  note.classList.remove("warn");
}

// Generation-defaults fields: ⚙ number input id → settings key. These are
// the add-on's own Configuration options — the panel shows their live value
// and writes back to them, so both screens always agree.
const OPTION_FIELDS = {
  setRefresh: "refresh_hours",
  setHistoryDays: "history_days",
  setTimeout: "timeout_minutes",
  setKeepRuns: "history_keep_runs",
  setKeepDays: "history_keep_days",
};

// A closed <select> shows one line and cuts a longer option off with an
// ellipsis on a phone, and nothing makes it wrap (#880). The two ⚙ menus
// whose options are sentences (the model with its hint, how hard brAIn
// thinks) are drawn as wrapping radio rows instead — the card menus' short
// options fit a phone's select, and as rows they cost the section a screen;
// the <select> stays, hidden, as the one place the value, the disabled state
// and the `change` live, so every handler bound to it is unchanged.
function paintChoices(id) {
  const sel = $("#" + id);
  if (!sel) return;
  sel.classList.add("choicesrc");
  let list = sel.nextElementSibling;
  if (!list || !list.classList.contains("choicelist")) {
    list = el("div", "choicelist");
    list.setAttribute("role", "radiogroup");
    sel.after(list);
  }
  const lab = document.querySelector(`label[for="${id}"]`);
  if (lab) list.setAttribute("aria-label", lab.textContent.trim());
  list.textContent = "";
  list.classList.toggle("off", sel.disabled);
  const add = (opt, host) => {
    const row = el("label", "choice");
    const input = el("input");
    input.type = "radio";
    input.name = "choice-" + id;
    input.checked = opt.value === sel.value;
    input.disabled = sel.disabled;
    input.addEventListener("change", () => {
      if (!input.checked) return;
      sel.value = opt.value;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
      paintChoices(id);
    });
    row.appendChild(input);
    row.appendChild(el("span", "choicetext", opt.textContent));
    host.appendChild(row);
  };
  // Options marked data-more fold under one "More versions" line, open
  // when the chosen value lives in it, so a long catalog is one short list.
  let more = null;
  const hostFor = (c) => {
    if (!c.dataset.more) return list;
    if (!more) {
      more = el("details", "choicemore");
      more.appendChild(el("summary", "", "More versions"));
      list.appendChild(more);
    }
    return more;
  };
  [...sel.children].forEach((c) => {
    const host = hostFor(c);
    if (c.tagName === "OPTGROUP") {
      if (host !== list) host.appendChild(el("div", "choicegroup", c.label));
      [...c.children].forEach((o) => add(o, host));
    } else add(c, host);
  });
  if (more && more.querySelector("input:checked")) more.open = true;
}
const CHOICE_SELECTS = ["setModel", "setThinking", "setPermLevel"];

// sentinel option value; no real model id can collide with it
const CUSTOM_MODEL = "__custom__";

// Model dropdown: the served catalog, grouped, plus whatever is configured
// now (so a hand-typed id survives a round trip) and a Custom… escape hatch
// for models newer than this build.
function renderModelField(data) {
  const sel = $("#setModel");
  const custom = $("#setModelCustom");
  const models = data.models || [];
  const current = data.settings.model || "";
  sel.textContent = "";
  let group = null;
  let parent = sel;
  models.forEach((m) => {
    if (m.group !== group) {
      group = m.group;
      parent = document.createElement("optgroup");
      parent.label = group;
      if (m.id && !/^(opus|sonnet|haiku)$/.test(m.id)) parent.dataset.more = "1";
      sel.appendChild(parent);
    }
    const opt = document.createElement("option");
    opt.value = m.id;
    opt.textContent = m.hint ? `${m.label} — ${m.hint}` : m.label;
    parent.appendChild(opt);
  });
  const known = models.some((m) => m.id === current);
  if (!known) {
    const opt = document.createElement("option");
    opt.value = current;
    opt.textContent = `Custom: ${current}`;
    opt.dataset.more = "1";
    sel.appendChild(opt);
  }
  const other = document.createElement("option");
  other.value = CUSTOM_MODEL;
  other.textContent = "Custom model id…";
  other.dataset.more = "1";
  sel.appendChild(other);
  sel.value = current;
  custom.value = known ? "" : current;
  custom.classList.add("hidden");
  renderModelNote(data.investigations_a_day || []);
  syncThinking(current);
}

// What the choice above buys in a day, off the server's own allowances: a
// stronger model does fewer of these, and nothing else said so.
function renderModelNote(rows) {
  const note = $("#setModelNote");
  const name = (r) => r.tier.charAt(0).toUpperCase() + r.tier.slice(1);
  const total = rows.reduce((n, r) => n + (r.runs || 0), 0);
  note.hidden = !rows.length;
  note.textContent = !rows.length ? ""
    : rows.some((r) => r.runs == null)
      ? "On its own, brAIn looks closely into as many things a day as it needs."
      : `On its own, brAIn looks closely into up to ${total} things a day`
        + (rows.length > 1
          ? `: ${rows.map((r) => `${r.runs} on ${name(r)}`).join(", then ")}.` : ".");
}

// "How hard brAIn thinks" shifts the tiers each job runs on, and a model
// chosen above replaces the tiers for every run, so with one chosen the
// group changes nothing and is hidden rather than shown greyed out
// (#1599). The saved value is kept, so choosing Automatic again brings it
// back as it was.
function syncThinking(model) {
  const group = $("#setThinkingGroup");
  if (group) group.hidden = Boolean(model) && model !== CUSTOM_MODEL;
  paintChoices("setThinking");
}

let settingsShown = null;   // the answer the form was last drawn from

// The panel's own switches. `api/status` carries them too, and it has always
// answered before ⚙ can be pressed: the page opens on them as they are saved,
// never on an "off" that is only an answer still on its way.
function renderOwnSettings(st, usage) {
  $("#setEnabled").checked = st.auto_enabled !== false;
  $("#setCapture").checked = st.capture === true;
  $("#setTerminalUi").value = st.terminal_ui || "chat";
  {
    // Null is "No limit", the default. A number somebody set by hand that
    // the list does not offer still shows as itself rather than as blank.
    const cap = st.chat_max_sessions;
    const sel = $("#setChatSessions");
    const want = cap ? String(cap) : "";
    if (want && ![...sel.options].some((o) => o.value === want)) {
      sel.add(new Option(want, want));
    }
    sel.value = want;
  }
  $("#setTalkFirst").checked = st.talk_first === true;
  $("#setGatherMode").value = st.gather_mode || "search";
  $("#setRefreshMode").value = st.refresh_mode || "changed";
  $("#setThinking").value = st.thinking || "normal";
  $("#setPlan").value = st.plan || "pro";
  const noLimit = st.budget_no_limit === true;
  $("#setBudget").value = noLimit ? BUDGET_NO_LIMIT : st.budget_percent;
  renderBudgetWords(noLimit ? BUDGET_NO_LIMIT : st.budget_percent, usage);
  renderUsageMeter(usage, st.budget_percent, noLimit, st.auto_enabled);
}

function renderSettingsForm(data) {
  settingsShown = data;
  renderOwnSettings(data.settings, data.usage);
  // Only an explicit true ticks it: a value that arrived missing or
  // malformed is asking, which is what the terminal and the chat will do.
  $("#setPermLevel").disabled = false;
  $("#setPermLevel").value = permLevelOf(data.settings);
  $("#setPermLevel").dataset.level = $("#setPermLevel").value;
  paintChoices("setPermLevel");
  renderSkipPermsNote(data);
  renderPermsCaptions(data.settings);
  Object.entries(OPTION_FIELDS).forEach(([id, key]) => {
    const val = data.settings[key];
    $("#" + id).value = val == null ? "" : String(val);
  });
  renderModelField(data);
  CHOICE_SELECTS.forEach(paintChoices);
  renderNotifyPolicy(data.settings || {});
  renderSetSummaries(data);
  $("#setSyncNote").textContent = data.options_synced
    ? "The same settings as the add-on's Configuration tab."
    : "Saved in the panel only until the Supervisor answers.";
}

// ⚙ is a page of sections: a list naming each one and what it is set to,
// beside the section in front on a wide screen, and as the first thing a
// phone shows (a section there carries "‹ Settings" back to the list). It
// was eight panes on a segmented control, and on a phone the control was a
// select hiding seven of its eight names — so every section was two taps
// away and nothing on screen said what any of them held. The page
// remembers the section in front for a wide screen — somebody who lives in
// Diagnostics should land there every visit; `prefGet` can throw or
// answer null (an ingress iframe may be refused storage), so Account is the
// fallback.
const SET_SECTIONS = ["features", "dashboard", "account", "usage", "permissions", "chat", "notifications",
                      "scheduled", "sources", "personality", "minecraft", "instructions",
                      "diagnostics", "developer", "guide"];
const SET_SECTION_KEY = "brain.set.section";
// Where the list sits beside the section rather than in front of it. The
// stylesheet's breakpoint for `.setlayout` is the same number.
const SET_WIDE = window.matchMedia ? window.matchMedia("(min-width: 900px)") : null;
const setWide = () => !SET_WIDE || SET_WIDE.matches;

// What showing a section has to fetch. Nothing here runs for a section
// that has not been shown: a dozen reads for somebody who came to change
// the model is the cost this arrangement is about. Once per visit to the
// page, not once ever — a reading on screen is the reading, and a second
// visit asks again.
const SET_LOADERS = {
  features: () => loadFeatures(),
  dashboard: () => loadDashboard(),
  permissions: () => loadSetHouseRules(),
  chat: () => loadVoiceBackup(),
  notifications: () => loadNotifySetup(),
  scheduled: () => loadScheduled(),
  sources: () => { loadCameras(); loadSetCalendars(); loadClaudeSource(); loadClaudeConnector(); },
  personality: () => loadPersonality(),
  minecraft: () => loadMinecraft(),
  instructions: () => loadInstructions(),
  diagnostics: () => loadAdvanced(),
  developer: () => loadDeveloper(),
  guide: () => renderSetGuide(),
};

let setSection = "";
const setShown = new Set();
// The view the page was opened from, so leaving Settings goes back there.
let settingsReturn = "insights";

function savedSettingsSection() {
  const saved = prefGet(SET_SECTION_KEY);
  return SET_SECTIONS.includes(saved) ? saved : "account";
}

// Show one section: its pane, its row marked on the list, remembered, and
// its readings fetched the first time it is shown this visit.
function showSettingsSection(name, load = true) {
  // ⚙ › Memory moved to Memory › Knowledge: a link or a shell message that
  // still names it opens the document there.
  if (name === "memory") { openKnowledgeFold("kDocFold"); return; }
  if (!SET_SECTIONS.includes(name)) name = "account";
  // Remembered from a visit while BRUH Minecraft was there, and it is not now.
  if (name === "minecraft" && !$("#setsecMinecraft")) name = "account";
  setSection = name;
  const root = $("#setModal");
  if (root) root.classList.remove("setindex");
  document.querySelectorAll("#setModal .setsec").forEach((sec) => {
    sec.hidden = sec.dataset.sec !== name;
  });
  document.querySelectorAll("#setNav .setnavbtn").forEach((b) => {
    const on = b.dataset.sec === name;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
  prefSet(SET_SECTION_KEY, name);
  // Scheduled events is the one section that is about the next few minutes:
  // coming back to it reads it, and starts its own refresh, again.
  if (load && (name === "scheduled" || !setShown.has(name))) {
    setShown.add(name);
    if (SET_LOADERS[name]) SET_LOADERS[name]();
  }
}

// The list on its own: what a phone shows when Settings opens and what
// "‹ Settings" goes back to. A wide screen always has a section beside the
// list, so there it shows the remembered one instead.
function showSettingsIndex() {
  if (setWide()) { showSettingsSection(setSection || savedSettingsSection()); return; }
  const root = $("#setModal");
  if (root) root.classList.add("setindex");
  document.querySelectorAll("#setModal .setsec").forEach((sec) => { sec.hidden = true; });
  document.querySelectorAll("#setNav .setnavbtn").forEach((b) => {
    b.classList.remove("active");
    b.setAttribute("aria-selected", "false");
  });
  window.scrollTo(0, 0);
}

// ⚙'s search. The index is the page's own markup, read at the moment of
// asking: every switch's name and the line under it, every field label and
// the hint after it, every group heading and the section names. A setting
// inside something hidden (the development loop's controls while it is off)
// is not offered, because a press that opens a section on nothing is a
// press that seems to do nothing.
function buildSettingsIndex() {
  const out = [];
  const seen = new Set();
  const clean = (t) => String(t || "").replace(/\s+/g, " ").trim();
  // The line that explains a label: the hint straight after it, or after
  // the control it names.
  const hintAfter = (el) => {
    let n = el.nextElementSibling;
    if (n && n.matches("select, input, textarea")) n = n.nextElementSibling;
    return n && n.matches(".hint") ? clean(n.textContent) : "";
  };
  document.querySelectorAll("#setModal .setsec").forEach((sec) => {
    const where = clean((sec.querySelector(".setsecname") || {}).textContent);
    const add = (name, about, target) => {
      name = clean(name);
      if (!name || !target) return;
      const hiddenBy = target.closest("[hidden]");
      if (hiddenBy && hiddenBy !== sec) return;
      const key = sec.dataset.sec + "|" + name;
      if (seen.has(key)) return;
      seen.add(key);
      out.push({ sec: sec.dataset.sec, where, name, about: clean(about), target });
    };
    add(where, "", sec.querySelector(".setsechead"));
    sec.querySelectorAll(".setsecbody label").forEach((l) => {
      if (l.closest(".setcams, .diag")) return;
      if (l.classList.contains("bigcheck") || l.classList.contains("check")) {
        add((l.querySelector("b") || l).textContent,
            (l.querySelector(".subtext") || {}).textContent,
            l.querySelector("input") || l);
        return;
      }
      const target = (l.htmlFor && document.getElementById(l.htmlFor))
        || l.querySelector("input, select, textarea") || l;
      add(l.textContent, hintAfter(l), target);
    });
    sec.querySelectorAll(".sethead, .setsubhead, .testsname").forEach((h) => {
      if (h.querySelector("label")) return;
      add(h.textContent, hintAfter(h), h);
    });
  });
  return out;
}

function searchSettings(q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const scored = [];
  buildSettingsIndex().forEach((e, i) => {
    const name = e.name.toLowerCase();
    const all = `${name} ${e.about.toLowerCase()} ${e.where.toLowerCase()}`;
    if (!words.every((w) => all.includes(w))) return;
    const inName = words.filter((w) => name.includes(w)).length;
    scored.push({ e, score: inName * 10 + (name.startsWith(words[0]) ? 5 : 0), i });
  });
  scored.sort((a, b) => b.score - a.score || a.i - b.i);
  return scored.slice(0, 12).map((x) => x.e);
}

let setSearchHits = [];

function paintSettingsSearch() {
  const box = $("#setSearch");
  const list = $("#setSearchResults");
  const nav = $("#setNav");
  if (!box || !list || !nav) return;
  const q = box.value.trim();
  nav.classList.toggle("searching", !!q);
  list.hidden = !q;
  if (!q) { list.innerHTML = ""; setSearchHits = []; return; }
  setSearchHits = searchSettings(q);
  list.innerHTML = setSearchHits.length
    ? setSearchHits.map((e, i) => `<button type="button" class="setresult" role="listitem"`
        + ` data-sec="${esc(e.sec)}" data-hit="${i}"><span class="setresultname">${esc(e.name)}</span>`
        + `<span class="setresultwhere">${esc(e.where)}${e.about && e.name !== e.where
          ? " · " + esc(e.about.length > 70 ? e.about.slice(0, 68) + "…" : e.about) : ""}</span></button>`)
      .join("")
    : `<p class="setresultsnone">No setting matches “${esc(q)}”.</p>`;
}

// Open a setting where it lives: its section in front, the setting scrolled
// into view, focused and marked for a moment — `openSettingsAt`'s landing.
function jumpToSetting(target) {
  if (!target) return;
  const sec = target.closest(".setsec");
  if (sec) showSettingsSection(sec.dataset.sec);
  const row = target.closest(".setrow, .setfield, .setgroupfield") || target;
  row.scrollIntoView({ block: "center" });
  try { target.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
  document.querySelectorAll("#setModal .setflash").forEach((n) => n.classList.remove("setflash"));
  row.classList.add("setflash");
  setTimeout(() => row.classList.remove("setflash"), 2400);
}

if ($("#setSearch")) {
  $("#setSearch").addEventListener("input", paintSettingsSearch);
  $("#setSearch").addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { ev.target.value = ""; paintSettingsSearch(); }
    if (ev.key === "Enter" && !ev.isComposing && setSearchHits[0]) {
      ev.preventDefault();
      jumpToSetting(setSearchHits[0].target);
    }
  });
  $("#setSearchResults").addEventListener("click", (ev) => {
    const b = ev.target.closest(".setresult");
    if (!b) return;
    const hit = setSearchHits[Number(b.dataset.hit)];
    if (hit) jumpToSetting(hit.target);
  });
}

function restoreSettingsSections() {
  document.querySelectorAll("#setNav .setnavbtn").forEach((b) =>
    b.addEventListener("click", () => {
      showSettingsSection(b.dataset.sec);
      if (!setWide()) window.scrollTo(0, 0);
    }));
  document.querySelectorAll("#setModal .setback").forEach((b) =>
    b.addEventListener("click", showSettingsIndex));
  // A window widened past the breakpoint while the list stands alone has
  // nothing beside it; put the remembered section there.
  if (SET_WIDE && SET_WIDE.addEventListener) {
    SET_WIDE.addEventListener("change", () => {
      const root = $("#setModal");
      if (setWide() && root && root.classList.contains("setindex")
          && root.classList.contains("open")) {
        showSettingsSection(setSection || savedSettingsSection());
      }
    });
  }
  // The markup ships every section hidden; the first paint shows one (or
  // the list, on a phone), and fetches nothing — that waits for somebody
  // to open the page.
  if (setWide()) showSettingsSection(savedSettingsSection(), false);
  else showSettingsIndex();
}

// The second line of each row on the list: what the section is set to
// now, from the settings payload and the credential state. A row whose
// answer is not known yet keeps the sentence the markup ships, which says
// what the section is for.
let setSummaryData = null;
const SUM_DIAGNOSTICS = $("#setSumDiagnostics").textContent;

function setSummary(id, text, flag) {
  const node = document.getElementById(id);
  if (node && text) {
    node.textContent = text; node.title = text;
    node.classList.toggle("flag", !!flag);
  }
}

// Every line that says how brAIn is, each time the status is read: the dot,
// Model & usage's first sentence and Diagnostics' row in the list. The line
// on Needs you is in the page's own render key.
function syncStatusWords() {
  renderStatusDot();
  renderUsageLead();
  const wrong = statusWrong();
  setSummary("setSumDiagnostics", wrong ? statusSaid().text : SUM_DIAGNOSTICS, wrong);
}

function renderSetSummaries(data) {
  if (data) setSummaryData = data;
  const d = setSummaryData || {};
  const st = d.settings || {};
  if (authState) {
    const c = authState.auth_check || {};
    setSummary("setSumAccount", !authState.authenticated ? "Not signed in"
      : c.state === "failed" ? "Signed in, but Claude rejected it" : "Signed in");
  }
  if (d.settings) {
    const usage = d.usage || {};
    const used = Number(usage.used_percent);
    const model = st.model ? (d.model_label || st.model) : "Chosen per job";
    const weekNear = usageWeekNear(usage);
    // Both figures on one basis, each with its word (#2364): "8% of this
    // session · 2% of the week left" read as two of the same kind of number.
    setSummary("setSumUsage", model
      + (Number.isFinite(used) ? ` · ${Math.round(used)}% of this session used` : "")
      + (weekNear ? ` · ${Math.round(Number(usage.week_percent))}% of the week used`
        + (usage.week_resets_at
          ? `, resets ${fmtDayClock(usage.week_resets_at)}` : "") : ""), weekNear);
    setSummary("setSumPermissions", st.yolo_mode === true
      ? "No limits"
      : st.dangerously_skip_permissions === true
        ? "Acts without asking" : "Asks before it acts",
      st.yolo_mode === true || st.dangerously_skip_permissions === true);
    const policy = String(st.notify_policy || "").trim();
    const floor = notifyFloorWords(st.notify_level || st.notify_min_severity);
    const kinds = Object.keys(st.notify_kinds || {}).length;
    setSummary("setSumNotify", (st.notify_service === "" && !kinds
      ? "No phone chosen"
      : floor.charAt(0).toUpperCase() + floor.slice(1) + (policy ? " · your note" : ""))
      + (st.speak_first === true && speaksAt(st.notify_level || st.notify_min_severity) ? " · said aloud" : ""));
    setSummary("setSumChat", st.terminal_ui === "classic" ? "Opens as the terminal" : "Opens as the chat");
    setSummary("setSumInstructions", ...instrSummary(d.instructions_behind || 0));
    if (typeof d.personality_summary === "string") {
      setSummary("setSumPersonality", d.personality_summary);
    }
    if (d.scheduled) paintSchedSummary(d.scheduled.waiting, d.scheduled.next_at);
    // The ones there are to look at: one disabled in Home Assistant is none.
    const cams = Number.isInteger(d.cameras_on) ? d.cameras_on
      : Array.isArray(st.camera_confirm) ? st.camera_confirm.length : null;
    const cals = Array.isArray(st.occasion_calendars) ? st.occasion_calendars.length : null;
    if (cams !== null || cals !== null) {
      const n = (k, one) => `${k || "No"} ${one}${k === 1 ? "" : "s"}`;
      setSummary("setSumSources", `${n(cams || 0, "camera")}, ${n(cals || 0, "calendar")}`);
    }
  }
}

// Entering and leaving the page. `open` on the root is what every guard
// reads ("is Settings showing"); leaving stops the polls only Settings
// reads, because a poll behind a page nobody has open is a request per
// viewer per interval for an answer nobody is reading.
function settingsEntered(on) {
  const root = $("#setModal");
  if (root) root.classList.toggle("open", on);
  const gear = $("#settingsBtn");
  if (gear) {
    gear.classList.toggle("active", on);
    gear.setAttribute("aria-pressed", on ? "true" : "false");
  }
  if (!on && typeof stopDeepPoll === "function") {
    stopDeepPoll();
    stopRehearsePoll();
    if (!measureOwed) clearTimeout(measurePoll);
  }
}

function leaveSettings() {
  if (currentView === "settings") switchView(settingsReturn || "insights");
}

// The readings behind Diagnostics, fetched the first time that section is
// opened and never on the way into the dialog. Two of them start a 3s poll,
// so loading them eagerly paid for a request every three seconds behind a
// section nobody had looked at. `openSettings` is what resets this, not
// the section closing: a reading already on screen is still the reading.
// Opening the dialog again DOES reset it — `closeBox` stops the deep-check
// and rehearsal polls, so a second visit with Diagnostics already open has
// to ask again or a run in flight goes quiet on the one screen that
// reports it.
let advancedLoaded = false;

function loadAdvanced() {
  if (advancedLoaded) return;
  advancedLoaded = true;
  loadDiagnostics();
  loadReports();
  loadDeep(true);
  loadDiagAccuracy();
  loadDiagMeasures();
  loadDiagUpkeep();
}

// The Developer section's readings: the rehearsal (which may start a 3s
// poll while one runs), the captures and the development loop. Run the first time the section is shown each
// visit, like every other section's.
function loadDeveloper() {
  loadRehearsal(true);
  loadCaptures();
  loadDevloop();
}

// The line under "Let brAIn act without asking". The switch reaches a
// terminal session only when it STARTS — ttyd re-attaches to the same tmux
// session on every visit — so a flip leaves any open one as it began: still
// acting after "off", still asking after "on". The server counts what is
// running (`permission_sessions`, null when it could not look) and this
// says which open session did not get the current value, and how to end
// it. Nothing here ends one: a terminal is somebody's work.
// The caveat (protected entities are refused through brAIn's own tools,
// not every shell command) is its own line under this one and is never
// replaced: it is the half of the switch that is about safety. When no
// session is stale this line is hidden: when a change applies is a
// terminal detail, said in the section's "For developers" fold (#1187).

function skipPermsStale(data) {
  const on = data.settings && data.settings.dangerously_skip_permissions === true;
  const live = data.permission_sessions || null;
  if (!live) return "";
  const acting = Number(live.acting) || 0;
  const asking = Number(live.asking) || 0;
  if (!on && acting > 0) {
    return acting > 1
      ? `${acting} terminal sessions started while this was on are still open and still act without asking. End them with /exit; the next one asks.`
      : "A terminal session started while this was on is still open and still acts without asking. End it with /exit; the next one asks.";
  }
  if (on && asking > 0) {
    return asking > 1
      ? `${asking} terminal sessions already open still ask. End them with /exit and the next one won't.`
      : "The terminal session already open still asks. End it with /exit and the next one won't.";
  }
  return "";
}

// The one scale over the two stored settings: no limits when `yolo_mode` is
// on (whatever the other says, as the gate reads it), else acting when
// `dangerously_skip_permissions` is on, else ask first.
function permLevelOf(st) {
  st = st || {};
  return st.yolo_mode === true ? "free"
    : st.dangerously_skip_permissions === true ? "act" : "ask";
}

// The sentence the page opens on: what brAIn may do alone right now, in
// words. Amber only when it is acting without asking.
const PERM_SENTENCES = {
  ask: "brAIn asks you first whenever it wants to change something in your house: a "
    + "light, an automation, a setting or a file.",
  act: "brAIn changes things in your house on its own, without asking, but keeps to your "
    + "house rules and never touches what you have put off limits.",
  free: "brAIn changes anything in your house on its own, without asking. Your house rules "
    + "and off-limits list do not stop it.",
};

// Until the settings have been read, no level is the one in force: the
// choices stand with none picked and cannot be pressed, and nothing is said
// about what brAIn may do. A read that failed is said in words.
function renderPermsUnknown(failed) {
  const sel = $("#setPermLevel");
  sel.selectedIndex = -1;
  sel.disabled = true;
  paintChoices("setPermLevel");
  const warn = $("#setPermWarn");
  warn.textContent = failed ? "brAIn could not read what is chosen here. "
    + "Open Settings again to try once more." : "";
  warn.classList.add("calm");
  warn.hidden = !failed;
}

function renderPermsCaptions(st) {
  const level = permLevelOf(st);
  const warn = $("#setPermWarn");
  if (warn) {
    warn.textContent = PERM_SENTENCES[level];
    warn.classList.toggle("calm", level === "ask");
    warn.hidden = false;
  }
  // With No limits the gate lets everything through, so nothing further down
  // the page may say that a house rule or the off-limits list holds.
  const free = level === "free";
  $("#setSkipPermsCaveat").textContent = free
    ? "Undo cannot take back a change brAIn makes by running a command directly."
    : "Your off-limits list blocks brAIn's usual ways of changing the house, not every way. "
      + "A change it makes by running a command directly can get past it, and Undo cannot "
      + "take that back.";
  $("#setOffLimitsReach").hidden = free;
  $("#setHouseRulesHint").textContent = "One per line, in your own words. " + (free
    ? "They do not stop brAIn while No limits is chosen above."
    : "They can only make brAIn more careful.");
}

function renderSkipPermsNote(data) {
  const note = $("#setSkipPermsNote");
  if (!note) return;
  const stale = skipPermsStale(data);
  note.textContent = stale;
  note.hidden = !stale;
}

// Open ⚙ at one control: the section it lives in opened, the control
// scrolled into view, focused and briefly marked. What "Stop asking" on a
// chat approval card does — the switch is found where the asking happens,
// and flipped where its consequences are written down.
async function openSettingsAt(id) {
  await openSettings();
  const target = document.getElementById(id);
  if (!target) return;
  const sec = target.closest(".setsec");
  if (sec) showSettingsSection(sec.dataset.sec);
  const sub = target.closest("details");
  if (sub && !sub.open) sub.open = true;
  const row = target.closest(".setrow, .setfield, .setgroupfield") || target;
  row.scrollIntoView({ block: "center" });
  try { target.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
  row.classList.add("setflash");
  setTimeout(() => row.classList.remove("setflash"), 2400);
}

async function openSettings() {
  if (currentView !== "settings") {
    settingsReturn = currentView;
    switchView("settings");
  }
  window.scrollTo(0, 0);
  loadAuth();
  syncMinecraftNav();
  advancedLoaded = false;
  camerasLoaded = false;
  setCalendarsState.data = null;
  // Every visit asks again for the section in front: the page being open
  // is not the same claim as its rows being current.
  setShown.clear();
  // A phone lands on the list, where every section is one press away and
  // each row already says what it is set to; a wide screen shows the
  // remembered section beside it.
  if (setWide()) showSettingsSection(setSection || savedSettingsSection());
  else showSettingsIndex();
  if (!settingsShown && state.status && state.status.settings) {
    renderOwnSettings(state.status.settings, state.status.usage);
    paintChoices("setThinking");
  }
  if (!settingsShown) renderPermsUnknown(false);
  try {
    renderSettingsForm(await api("api/settings"));
  } catch (e) {
    if (!settingsShown) renderPermsUnknown(true);
    toast("Could not load settings: " + e.message);
  }
}

// Someone editing the add-on's Configuration tab while this dialog is open
// should see it here too. Skipped while a field has focus so a poll can't
// overwrite what's being typed.
async function refreshOpenSettings() {
  const modal = $("#setModal");
  if (!modal.classList.contains("open") || modal.contains(document.activeElement)) return;
  try {
    renderSettingsForm(await api("api/settings"));
  } catch (e) { /* transient — the next tick tries again */ }
}

// `note` is what to say when the save came from somewhere that isn't the
// Settings dialog — "Saved" is only meaningful next to the field you just
// changed, and the topbar chip is nowhere near one.
// `note` may be a function of the saved payload, for a toast whose words
// depend on what the server found (the permission switch's). Answers the
// payload, or null when the save failed, so a control can put itself back.
async function saveSettings(fields, note) {
  try {
    const data = await api("api/settings", {
      method: "PUT", body: JSON.stringify(fields) });
    renderSettingsForm(data);
    if (state.status) {
      state.status.settings = data.settings;
      state.status.usage = data.usage;
    }
    // ⚙ is reachable from the Terminal tab, and the chat's picker names the
    // global model on its Default row. That row only ever came from the
    // stream's opening snapshot, so changing the model here left the
    // *highlighted* row naming the model you had just replaced — which
    // reads as a save that did not take.
    chatState.defaultModel = data.settings.model || "";
    chatState.defaultModelLabel = data.model_label || "";
    renderUsageChip();
    renderPausedChip();
    toast((typeof note === "function" ? note(data) : note) || "Saved");
    return data;
  } catch (e) {
    toast(e.message);
    // The control goes back to what is stored. The notification rule keeps
    // its words, to be sent again.
    if (settingsShown) {
      const words = $("#setNotifyPolicy").value;
      renderSettingsForm(settingsShown);
      $("#setNotifyPolicy").value = words;
    }
    return null;
  }
}

// ⚙ is a press both ways: it opens Settings, and on Settings it goes back.
$("#settingsBtn").addEventListener("click", () => {
  if (currentView === "settings") leaveSettings();
  else openSettings();
});
// Once, at load: the sections are static markup, so their listeners are not
// something a render can leak.
restoreSettingsSections();

// The pill answers the question it raises: two readings, and when each one
// starts over. It used to open Settings, where neither number appears.
$("#usageChip").addEventListener("click", () =>
  toggleChipPop($("#usageChip"), fillUsagePop));

// The chip undoes what it reports. "Auto insights off" is a switch, so
// pressing it is the switch — one press, no dialog, and the chip goes away
// because the thing it was reporting is no longer true. A budget that has
// been reached is not a switch, so that one explains itself instead.
$("#pausedChip").addEventListener("click", async () => {
  closeChipPop();
  await saveSettings({ auto_enabled: true },
    "Automatic insights on — recurring cards will refresh again");
});
