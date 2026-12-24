// ----------------------------------------------------------- onboarding
// A fresh install has no cards. brAIn studies the home first, then
// proposes cards grounded in what it found — a generic card about a house
// it has never looked at is noise on every run, so there is deliberately
// no canned fallback.

const obState = { onboarded: true, phase: "learning", learning: null,
                  recommendations: [], shipped: [], sparse: false, missing: "",
                  notify: null,       // the step-0 answers, from onboarding.state()
                  notifyData: null,   // GET /api/onboarding/notify, fetched once
                  notifyManual: null, // the lines to paste, after a save
                  poll: null, busy: false };

async function refreshOnboarding() {
  try {
    const data = await api("api/onboarding");
    Object.assign(obState, data);
  } catch (e) {
    // Older panel against a newer add-on, or a transient error. `onboarded`
    // starts true, so the dashboard is never held hostage by the first read,
    // and a setup already on screen stays through one that failed.
  }
  renderOnboarding();
}

// Step 0's own payload: which notify services this house has, plus whatever
// was answered before. Fetched once, and a failure is not a step nobody can
// get past — the screen renders with an empty list and a Skip, which is the
// same shape the endpoint's own `error` produces.
async function loadNotifyStep() {
  if (obState.notifyData || obState.notifyLoading) return;
  obState.notifyLoading = true;
  try {
    obState.notifyData = await api("api/onboarding/notify");
  } catch (e) {
    obState.notifyData = { candidates: [], error: e.message, writable: false,
                           manual: [] };
  }
  obState.notifyLoading = false;
  renderOnboarding();
}

function hourOptions(sel, value) {
  sel.textContent = "";
  // The empty option is first and it is not a zero: "not set" and "midnight"
  // are different answers, and a picker that cannot say the first turns "no
  // quiet hours" into a silence from 00:00.
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "—";
  sel.appendChild(none);
  for (let h = 0; h < 24; h += 1) {
    const opt = document.createElement("option");
    opt.value = String(h);
    opt.textContent = `${String(h).padStart(2, "0")}:00`;
    sel.appendChild(opt);
  }
  sel.value = value == null || value === "" ? "" : String(Number(value));
}

function renderNotifyStep() {
  const data = obState.notifyData || {};
  const stored = obState.notify || {};
  const candidates = data.candidates || [];
  const list = $("#obNotifyList");
  list.textContent = "";

  const err = $("#obNotifyErr");
  // Two different empties. "Home Assistant did not answer" is something to
  // try again; "this house has no notify service" is a fact about the house
  // that nothing here can change — reporting either as the other sends
  // somebody off to fix the wrong thing.
  const reason = candidates.length ? ""
    : (data.error
      ? `${data.error} — brAIn could not list your notify services.`
      : "This house has no notify service set up, so there is nowhere for "
        + "brAIn to send anything yet. Add one in Home Assistant and you can "
        + "point brAIn at it later under ⚙ Settings.");
  err.textContent = reason;
  err.classList.toggle("hidden", !reason);

  const chosen = data.findings_notify_service
    || stored.findings_notify_service || "";
  candidates.forEach((c) => {
    const row = el("label", "obcard");
    const radio = el("input");
    radio.type = "radio";
    radio.name = "obnotify";
    radio.value = c.service;
    radio.checked = c.service === chosen;
    row.appendChild(radio);
    const body = el("div", "obcardbody");
    body.appendChild(el("div", "obcardtitle", c.label || c.service));
    body.appendChild(el("div", "obcardwhy", c.service));
    // Only a mobile app can carry the answer buttons a finding notification
    // puts on a message, which is the difference between reading about a
    // problem and settling it from the notification.
    body.appendChild(el("div", "obcardfocus", c.buttons
      ? "A phone — can carry answer buttons, so you can settle a finding "
        + "straight from the notification."
      : "Takes a message. No answer buttons on this one."));
    row.appendChild(body);
    list.appendChild(row);
  });

  // "No thanks" is an answer rather than the absence of one — it is what
  // stops the step being asked again, and it is offered even where there is
  // nothing to pick, because saying no is still worth recording.
  const none = el("label", "obcard");
  const noneRadio = el("input");
  noneRadio.type = "radio";
  noneRadio.name = "obnotify";
  noneRadio.value = "";
  noneRadio.checked = !chosen;
  none.appendChild(noneRadio);
  const noneBody = el("div", "obcardbody");
  noneBody.appendChild(el("div", "obcardtitle", "No thanks — don't notify me"));
  noneBody.appendChild(el("div", "obcardfocus",
    "Everything still lands on Needs you. Nothing reaches your phone."));
  none.appendChild(noneBody);
  list.appendChild(none);

  hourOptions($("#obQuietStart"), data.notify_quiet_start != null
    ? data.notify_quiet_start : stored.notify_quiet_start);
  hourOptions($("#obQuietEnd"), data.notify_quiet_end != null
    ? data.notify_quiet_end : stored.notify_quiet_end);
  // On by default whenever a service is picked, because that is the whole
  // point of having asked — a stored `false` is somebody's answer and is
  // kept, which is why the server stores it as an explicit boolean. It
  // follows the PICK and not just the stored value: on a fresh install
  // nothing is chosen when this first renders, so a box read once at render
  // time is a box that is off for everybody who then picks a phone.
  const brief = data.morning_brief;
  $("#obBrief").checked = brief == null ? !!chosen : !!brief;
  obState.briefTouched = brief != null;
  // The quiet hours and the brief are about a service; with none to pick,
  // they are boxes that decide nothing.
  $("#obNotifyOpts").classList.toggle("hidden", !candidates.length);
}

function renderOnboarding() {
  if (obState.onboarded) {
    clearInterval(obState.poll);
    obState.poll = null;
    return;
  }

  const learning = obState.learning || { topics: [], done: [], complete: false };
  const box = $("#obTopics");
  box.textContent = "";
  learning.topics.forEach((topic) => {
    const done = learning.done.includes(topic);
    const row = el("div", "obstep" + (done ? " done" : ""));
    row.appendChild(el("span", "obtick", done ? "\u2713" : "\u00b7"));
    row.appendChild(el("span", null, topic));
    box.appendChild(row);
  });

  const ready = learning.complete && learning.memory_ready;
  const chose = obState.phase === "choosing"
    && (obState.recommendations.length || (obState.shipped || []).length
        || obState.sparse);
  // Step 0 comes first and it is RESUMABLE: `onboarding.state()` carries
  // whether it has been asked, so a browser closed on this screen reopens on
  // it rather than skipping the one question the rest of the flow assumes an
  // answer to. The manual block is a state of its own, because refreshing
  // the flow marks the step answered and would take the lines to paste away
  // with it.
  const asked = !!(obState.notify || {}).asked;
  const manual = !!(obState.notifyManual && obState.notifyManual.length);
  const step0 = !manual && !asked && !ready && !chose;
  if (step0) {
    loadNotifyStep();
    if (obState.notifyData) renderNotifyStep();
  }

  $("#obNotify").classList.toggle("hidden", !step0 || !obState.notifyData);
  $("#obManual").classList.toggle("hidden", !manual);
  $("#obLearn").classList.toggle("hidden", step0 || manual || ready || chose);
  $("#obRecommend").classList.toggle("hidden",
    step0 || manual || !ready || chose);
  $("#obChoose").classList.toggle("hidden",
    step0 || manual || !chose || obState.sparse);
  $("#obSparse").classList.toggle("hidden",
    step0 || manual || !chose || !obState.sparse);

  if (learning.complete && !learning.memory_ready) {
    $("#obLearnHint").textContent =
      "Studied everything — waiting for what it found to be filed into memory.";
  }

  // What the sessions have found, as it lands — newest first, a handful.
  // Shown while learning and while the suggestions are one press away,
  // never over the step-0 question or the list of cards to tick.
  const found = Array.isArray(learning.reveals) ? learning.reveals : [];
  const foundList = $("#obFoundList");
  foundList.textContent = "";
  found.forEach((r) => {
    const li = el("li", "obfoundrow");
    if (r.topic) li.appendChild(el("span", "obfoundtopic", r.topic));
    li.appendChild(el("span", "obfoundfact", r.fact));
    foundList.appendChild(li);
  });
  $("#obFound").classList.toggle("hidden",
    step0 || manual || chose || !found.length);

  // The one automation to try, when the recommend pass found a reason.
  const tryRule = obState.try_rule;
  $("#obTryBlock").classList.toggle("hidden", !tryRule || !tryRule.sentence);
  if (tryRule && tryRule.sentence) {
    $("#obTryText").textContent = tryRule.sentence;
    $("#obTryWhy").textContent = tryRule.why || "";
  }

  if (obState.sparse) {
    $("#obSparseText").textContent = obState.missing
      || "There isn't enough here yet for brAIn to suggest anything useful.";
  }

  const list = $("#obList");
  list.textContent = "";
  obState.recommendations.forEach((rec, i) => {
    const row = el("label", "obcard");
    const cb = el("input");
    cb.type = "checkbox";
    cb.checked = true;
    cb.dataset.index = String(i);
    row.appendChild(cb);
    const body = el("div", "obcardbody");
    body.appendChild(el("div", "obcardtitle", `${rec.icon || "\u2728"}  ${rec.title}`));
    if (rec.why) body.appendChild(el("div", "obcardwhy", rec.why));
    body.appendChild(el("div", "obcardfocus", rec.focus));
    row.appendChild(body);
    list.appendChild(row);
  });
  $("#obCustomHead").classList.toggle("hidden",
    !obState.recommendations.length);

  // The shipped half: cards that already exist in the code and that this
  // house has the entities for. Ticked independently of the custom ones,
  // because they are a different kind of thing — one set gets CREATED from
  // what brAIn learned, the other is admitted to this home's set.
  const shipped = obState.shipped || [];
  const shipList = $("#obShipped");
  shipList.textContent = "";
  shipped.forEach((cat) => {
    const row = el("label", "obcard");
    const cb = el("input");
    cb.type = "checkbox";
    cb.checked = true;
    cb.dataset.shipped = cat.id;
    row.appendChild(cb);
    const body = el("div", "obcardbody");
    body.appendChild(el("div", "obcardtitle",
      `${cat.icon || "✨"}  ${cat.title}`));
    if (cat.why) body.appendChild(el("div", "obcardwhy", cat.why));
    body.appendChild(el("div", "obcardfocus", cat.description || ""));
    row.appendChild(body);
    shipList.appendChild(row);
  });
  $("#obShippedBlock").classList.toggle("hidden", !shipped.length);
  obChooseNote();
}

// What Finish will actually leave behind. Sending no shipped ids means NONE
// of them, and on a fresh install that is an empty Insights tab by design —
// which is a fine thing to choose and a terrible thing to discover, so the
// step says it before the button rather than the tab saying it after.
function obChooseNote() {
  const note = $("#obChooseNote");
  if (!note) return;
  const picked = $("#obChoose").querySelectorAll(
    "input[data-index]:checked, input[data-shipped]:checked").length;
  note.textContent = picked
    ? `${picked} card${picked === 1 ? "" : "s"} will be on your Insights tab. `
      + "You can add, edit or remove cards any time."
    : "Nothing is ticked, so your Insights tab will start empty. That is a "
      + "real choice — you can ask a question or add a card whenever you like.";
}

function obPoll() {
  clearInterval(obState.poll);
  // Studying takes minutes; a slow poll is plenty and keeps this cheap.
  // Only while the studying is what is on screen: every other step holds
  // picks or ticks, and drawing it again would put those back.
  obState.poll = setInterval(() => {
    if (!$("#obLearn").classList.contains("hidden")) refreshOnboarding();
  }, 15000);
}

async function obCall(route, body, btn) {
  if (obState.busy) return null;
  obState.busy = true;
  if (btn) btn.disabled = true;
  try {
    return await api(route, body === undefined
      ? { method: "POST" }
      : { method: "POST", body: JSON.stringify(body) });
  } catch (e) {
    toast(e.message);
    return null;
  } finally {
    obState.busy = false;
    if (btn) btn.disabled = false;
  }
}

// Step 0. `manual` has lines only when the Supervisor would not take the
// answers: brAIn keeps and uses them, and the lines to paste into the
// add-on's Configuration tab are shown.
async function obSaveNotify(service, btn) {
  const body = {
    service,
    quiet_start: $("#obQuietStart").value || null,
    quiet_end: $("#obQuietEnd").value || null,
    brief: $("#obBrief").checked,
  };
  const res = await obCall("api/onboarding/notify", body, btn);
  if (!res) return;   // obCall has already toasted the sentence a 400 sends
  obState.notify = { ...(obState.notify || {}), ...res, asked: true };
  obState.notifyData = null;
  obState.notifyManual = res.manual || [];
  if (obState.notifyManual.length) {
    $("#obManualText").textContent = obState.notifyManual.join("\n");
  }
  renderOnboarding();
}

// The brief follows the pick until somebody touches it, and then it is
// theirs. Delegated, because the radios are rebuilt on every render — and
// on `#obNotify` rather than on the list, since the tick box is outside it.
$("#obNotify").addEventListener("change", (ev) => {
  const t = ev.target;
  if (!t) return;
  if (t.id === "obBrief") { obState.briefTouched = true; return; }
  if (t.name === "obnotify" && !obState.briefTouched) {
    $("#obBrief").checked = !!t.value;
  }
});

$("#obNotifySave").addEventListener("click", (ev) => {
  const picked = $("#obNotifyList").querySelector("input:checked");
  obSaveNotify(picked ? picked.value : "", ev.target);
});

// Skip is an answer too — it records that the step was asked, so a flow
// resumed tomorrow does not open on a question somebody has already
// declined. A server that will not take it must not trap the flow either,
// so the step stands down locally whatever happened.
$("#obNotifySkip").addEventListener("click", async (ev) => {
  await obCall("api/onboarding/notify",
    { skip: true, service: "", quiet_start: null, quiet_end: null, brief: false },
    ev.target);
  obState.notify = { ...(obState.notify || {}), asked: true };
  obState.notifyManual = null;
  renderOnboarding();
});

$("#obManualCopy").addEventListener("click", () =>
  copyOrSelect((obState.notifyManual || []).join("\n"), "Copied"));

$("#obManualNext").addEventListener("click", () => {
  obState.notifyManual = null;
  renderOnboarding();
});

$("#obStart").addEventListener("click", async (ev) => {
  const res = await obCall("api/onboarding/learn", undefined, ev.target);
  if (!res) return;
  // The syllabus takes the better part of half an hour, and for the whole of
  // it the Insights tab used to say nothing at all — indistinguishable, on a
  // first install, from an add-on that does not work. One card is already
  // generating, so say that rather than leaving somebody to find an empty
  // tab and draw the obvious conclusion.
  const first = res.first_card
    ? " Your first card is being written now — it'll be on the Insights tab."
    : "";
  toast((res.queued.length
    ? `Studying ${res.queued.length} topic(s) — this runs in the background`
    : "Already studied — checking what it found") + first);
  await refreshOnboarding();
  obPoll();
});

$("#obGo").addEventListener("click", async (ev) => {
  ev.target.textContent = "Thinking\u2026";
  const res = await obCall("api/onboarding/recommend", undefined, ev.target);
  ev.target.textContent = "See what it suggests";
  if (!res) return;
  Object.assign(obState, res, { phase: "choosing" });
  renderOnboarding();
});

// Two lists, one press. `shipped` is sent explicitly on every accept, so an
// empty array really does mean none of them — the server reads a missing key
// the same way, and the note above the button has already said what that
// leaves behind.
$("#obAccept").addEventListener("click", async (ev) => {
  const picked = Array.from($("#obList").querySelectorAll("input:checked"))
    .map((cb) => Number(cb.dataset.index));
  const shipped = Array.from($("#obShipped").querySelectorAll("input:checked"))
    .map((cb) => cb.dataset.shipped);
  const tryIt = !$("#obTryBlock").classList.contains("hidden")
    && $("#obTry").checked;
  const res = await obCall("api/onboarding/accept",
    { accept: picked, shipped, try_rule: tryIt }, ev.target);
  if (!res) return;
  obState.onboarded = true;
  const total = picked.length + shipped.length;
  const tried = res.tried
    ? " One automation is being simulated — its week starts on Needs you."
    : "";
  toast((total
    ? `${total} card${total === 1 ? "" : "s"} on your Insights tab.`
    : "Done — your Insights tab starts empty.") + tried);
  await Promise.all([refreshStatus(), refreshInsights()]);
  render();
});

// The note counts what is ticked across both lists, so it has to be
// recomputed as they are ticked — delegated, because the rows are rebuilt on
// every render.
$("#obChoose").addEventListener("change", (ev) => {
  if (ev.target && ev.target.type === "checkbox") obChooseNote();
});

const obFinish = async (ev) => {
  const res = await obCall("api/onboarding/skip", undefined, ev.target);
  if (!res) return;
  obState.onboarded = true;
  await Promise.all([refreshStatus(), refreshInsights()]);
  render();
};
$("#obSkip").addEventListener("click", obFinish);
$("#obSkip2").addEventListener("click", obFinish);
$("#obNone").addEventListener("click", obFinish);

$("#obRetry").addEventListener("click", async (ev) => {
  // Read first: what is stored is still the answer being asked for again.
  await refreshOnboarding();
  obState.sparse = false;
  obState.phase = "learning";
  renderOnboarding();
});

// ------------------------------------------------------------- proposals
//
// The fifth kind of knowledge, and the only list in the panel that is not
// about something being wrong. It gets its own tab rather than a row on
// Findings for the reason the store's own header gives: a list of things
// you might want beside a list of things that are broken makes both
// worse.

const propState = {
  data: null,
  busy: 0,          // ts of the row a press is in flight for
  busyVerb: "",     // and which press, so the card can say "Adding it…"
  noteFor: 0,       // ts of the row whose reason box is open
  errorFor: 0,      // ts of the row whose accept was refused
  error: "",        // and the sentence it was refused with, verbatim
};

// The three verdicts, said the way somebody would say them. "Contradicted"
// is the word the store uses and it is the one nobody would use out loud:
// what it means is that you put the thing back the other way, and the card
// has to say that rather than make somebody learn a vocabulary to read it.
const TRIAL_WORDS = [
  ["agreed", "you did the same on"],
  ["disagreed", "nothing happened on"],
  ["contradicted", "you did the opposite on"],
];

function propTrialOver(row) {
  const ends = Number(row.trial_ends_at) || 0;
  return !!ends && Date.now() / 1000 >= ends;
}

// Which day of the week this is. `trial_result.days` is the server's own
// count of whole elapsed days and is preferred wherever there is one, so
// the card and the store cannot disagree about how far in this is; the
// clock is the fallback for a row nothing has graded yet.
function propTrialDay(row) {
  const started = Number(row.trial_started_at) || 0;
  const ends = Number(row.trial_ends_at) || 0;
  const total = started && ends
    ? Math.max(1, Math.round((ends - started) / 86400))
    : (propState.data?.trial_days || 7);
  const result = row.trial_result;
  const graded = result && !result.refused && result.days != null;
  const elapsed = graded
    ? Number(result.days) || 0
    : (started ? (Date.now() / 1000 - started) / 86400 : 0);
  return { day: Math.min(total, Math.max(1, Math.floor(elapsed))), total };
}

// Every number here comes off the payload. `firings` is capped at 50 and
// the counts are not, so adding the list up on the client would be a
// second answer to the same question that goes quietly wrong in the one
// week busy enough to matter.
function propTrialCounts(result) {
  const fired = Number(result.would_fire) || 0;
  const parts = [
    `would have fired ${fired} ${fired === 1 ? "time" : "times"}`,
  ];
  TRIAL_WORDS.forEach(([key, words]) => {
    const n = Number(result[key]) || 0;
    // The three add up to the firing count, so a zero clause carries
    // nothing and costs the end of a line somebody has to read.
    if (n) parts.push(`${words} ${n}`);
  });
  return parts.join(" · ");
}

function propTrialLine(row) {
  const over = propTrialOver(row);
  const { day, total } = propTrialDay(row);
  const lead = over ? "Trial over:" : `Day ${day} of ${total} ·`;
  const result = row.trial_result;
  // `refused` is branched on FIRST and its sentence is carried whole. A
  // trial brAIn could not replay has no counts at all, and rendering the
  // missing ones as zeros would say "it would never have fired" — a
  // different answer, about the automation rather than about brAIn.
  if (result && result.refused) {
    return `${lead} brAIn could not grade this trial — ${result.error
      || "this automation cannot be replayed"}`;
  }
  // Nothing has graded it yet: a row that started trialling since the
  // last checks pass. Saying so is not the same as showing zeros, which
  // read as a week of the automation never firing.
  if (!result) {
    return over
      ? `${lead} it was never graded — no checks pass ran while it was on trial.`
      : `${lead} replaying in shadow, nothing graded yet — the first report `
        + "lands at the next checks pass.";
  }
  if (!(Number(result.would_fire) || 0)) {
    return `${lead} it would not have fired ${over ? "at all" : "yet"}.`;
  }
  return `${lead} ${propTrialCounts(result)}.`;
}

function propReplayLine(row) {
  const r = row.replay;
  if (!r) return "";
  if (r.refused || r.error) return `Not replayable: ${r.error || "unknown"}`;
  // A proposal that EDITS an automation has two numbers and its whole
  // case is the pair: what the rule does today, and what it would do with
  // the condition on it. One of those on its own is a fact about an
  // automation rather than an argument for changing it.
  const was = row.replay_before;
  if (was && !was.refused && !was.error) {
    const before = was.would_run ?? 0;
    const after = r.would_run ?? 0;
    const days = Math.round(r.days ?? was.days ?? 30);
    const head = `Over the last ${days} days it ran ${before} `
      + `${before === 1 ? "time" : "times"}. With this condition it would `
      + `have run ${after}`;
    if (after === before) {
      // Worth saying out loud rather than dressing up: over the window
      // the recorder can answer for, the change would have made no
      // difference, and that is something to know before saying yes.
      return head + " — the same. Nothing it did in that window fell "
        + "inside those hours.";
    }
    const fewer = before - after;
    return head + ` — ${fewer} fewer, in the hours you keep putting it back.`;
  }
  const ran = r.would_run ?? 0;
  const blocked = r.blocked_by_conditions ?? 0;
  let line = `Over the last ${r.days ?? 30} days it would have run `
    + `${ran} ${ran === 1 ? "time" : "times"}`;
  if (blocked) line += `, with ${blocked} blocked by its conditions`;
  return line + ".";
}

// `api()` throws the response *text* on anything but a 2xx, which is the
// right shape everywhere else and the wrong one here: an accept that is
// refused answers 409 with a sentence AND the whole list, the row still
// on it. Losing that payload to an exception would mean refetching to
// find out nothing had changed.
async function propPost(ts, path, body) {
  const resp = await fetch(`api/proposal/${ts}/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  return { ok: resp.ok, status: resp.status, data };
}

async function propAct(ts, path, body) {
  if (propState.busy) return;
  propState.busy = ts;
  propState.busyVerb = path;
  propState.errorFor = 0;
  propState.error = "";
  renderProposals();
  try {
    const { ok, status, data } = await propPost(ts, path, body);
    if (!ok) {
      // A refused yes is not a failure to mention in passing. The row is
      // still open and still in `proposals`, so the list re-renders from
      // the payload and the sentence goes ON THE CARD, where the buttons
      // were — a toast is gone in three seconds and this is the thing
      // somebody has to read before they can decide what to do instead.
      if (data && data.proposals) propState.data = data;
      const why = (data && data.error) || `HTTP ${status}`;
      if (data && (data.proposals || []).some((r) => r.ts === ts)) {
        propState.errorFor = ts;
        propState.error = why;
      } else {
        toast(why);
        if (!data || !data.proposals) await refreshProposals();
      }
      return;
    }
    propState.data = data;
    if (data.undo) {
      // The one press in the panel that changes /config, so the one that
      // owes a way back: the same toast-and-token contract every ending
      // on the Findings tab uses, and the same Undo button. The alias is
      // the proposal's own title by construction — `automation_writer`
      // writes it as the alias — so the toast names what somebody will
      // now find in their automations list.
      const alias = data.alias || data.proposal?.title || "the automation";
      // An edit did not add anything, and a toast saying it did would
      // send somebody looking for a second automation that is not there.
      toast(data.proposal?.edits
        ? `Changed “${alias}” in your automations`
        : `Added “${alias}” to your automations`, data.undo);
    } else if (data.learned) {
      toast("Noted — brAIn has written that down.");
    }
  } catch (err) {
    toast(String(err && err.message ? err.message : err));
    await refreshProposals();
  } finally {
    propState.busy = 0;
    propState.busyVerb = "";
    propState.noteFor = 0;
    renderProposals();
  }
}

// ---- playbooks -----------------------------------------------------------
//
// An emergency playbook's evidence is not a replay — there is no week
// with a smoke alarm in it — it is the LIST of what the automation would
// act on. So the card renders that list, grouped by what happens to each
// group, with anything protected shown as skipped rather than silently
// dropped: seeing that brAIn knows the valve is there and knows it may
// not touch it is the whole point of showing it.

// The config is never capped and this list is, so an over-long group says
// what it is not showing rather than disagreeing with the count quietly —
// the same rule the memory queue's list and count follow.
function propTargetLine(group, cap) {
  const targets = group.targets || [];
  const names = targets.slice(0, cap).map((t) => t.name || t.entity_id);
  const rest = targets.length - names.length;
  return names.join(", ") + (rest > 0 ? `, and ${rest} more` : "");
}

function propPlaybookBlock(row) {
  const book = row.playbook;
  if (!book) return null;
  const wrap = el("div", "propbook");
  const cap = book.card_max || 12;

  const sensors = book.sensors || [];
  if (sensors.length) {
    const where = [...new Set(sensors.map((s) => s.area).filter(Boolean))];
    wrap.appendChild(el("p", "propbookset",
      `Runs when any of ${sensors.length} sensor`
      + `${sensors.length === 1 ? "" : "s"} goes off`
      + (where.length ? ` — ${where.slice(0, 4).join(", ")}` : "") + "."));
  }

  (book.groups || []).forEach((group) => {
    const line = el("div", "propgroup");
    line.appendChild(el("span", "propverb",
      `${group.verb} (${(group.targets || []).length})`));
    line.appendChild(el("span", "propnames", propTargetLine(group, cap)));
    wrap.appendChild(line);
  });

  if ((book.notify || []).length) {
    const line = el("div", "propgroup");
    line.appendChild(el("span", "propverb", "Tells you"));
    line.appendChild(el("span", "propnames",
      `${book.notify.join(", ")} — naming the room it happened in`));
    wrap.appendChild(line);
  }

  (book.skipped || []).slice(0, cap).forEach((skip) => {
    const line = el("div", "propgroup skipped");
    line.appendChild(el("span", "propverb",
      skip.reason === "no_off" ? "Skipped: cannot be switched off" : "Skipped: protected"));
    line.appendChild(el("span", "propnames", skip.name || skip.entity_id));
    wrap.appendChild(line);
  });

  // The sentence that says what this will never do. It is on the card
  // rather than only in the docs because this is where somebody decides.
  if (book.note) wrap.appendChild(el("p", "propbooknote", book.note));
  return wrap;
}

// The rehearsal is fetched when the disclosure opens, never with the
// card: it reads every state in the house, and a tab of five playbooks
// would ask for that five times before anybody looked at one.
async function propRehearse(ts, body) {
  body.textContent = "";
  body.appendChild(el("p", "propbookset", "Reading the house…"));
  let data = null;
  try {
    data = await api(`api/playbook/${ts}/rehearsal`);
  } catch (err) {
    body.textContent = "";
    body.appendChild(el("p", "propbookset",
      `Could not read the current states: ${err && err.message ? err.message : err}`));
    return;
  }
  body.textContent = "";
  (data.groups || []).forEach((group) => {
    const line = el("div", "propgroup");
    const already = group.already
      ? ` (${group.already} already ${group.to || "there"})` : "";
    line.appendChild(el("span", "propverb",
      `${group.count} → ${group.to || "changed"}${already}`));
    line.appendChild(el("span", "propnames",
      (group.targets || []).map((t) => `${t.name || t.entity_id} — ${t.state}`)
        .join(", ")));
    body.appendChild(line);
  });
  if (!(data.groups || []).length) {
    body.appendChild(el("p", "propbookset",
      "This one only sends a notification."));
  }
  body.appendChild(el("p", "propbooknote", data.note || ""));
}

function propRehearsal(row) {
  const box = el("details", "propreh");
  const sum = el("summary", null, "Rehearse it — show me what it would do");
  box.appendChild(sum);
  const body = el("div", "propbookrows");
  box.appendChild(body);
  let loaded = false;
  box.addEventListener("toggle", () => {
    if (!box.open || loaded) return;
    loaded = true;
    propRehearse(row.ts, body);
  });
  return box;
}

// ---- scene swatches ------------------------------------------------------
//
// The payload carries HSV, because that is what a bulb holds — the frames
// ARE the colours the room will be. This is the only conversion the panel
// does, and it is here rather than on the server for the same reason
// BRight's preview does it here: a picture converted from something the
// house does not use is a picture of the conversion.

function propSwatchCss(light) {
  if (!light.on) return "transparent";
  const h = Number(light.h) || 0;
  const s = Math.max(0, Math.min(1, Number(light.s) || 0));
  const v = Math.max(0, Math.min(1, Number(light.v) || 0));
  // A dark swatch on a dark panel is invisible, so the LEVEL is drawn as
  // the swatch's own lightness floor rather than as its only signal: a
  // 10% night scene has to be readable as "on and very low", not as an
  // empty square that looks like "off".
  const l = 0.28 + 0.55 * v;
  return `hsl(${h} ${Math.round(s * 100)}% ${Math.round(l * 100)}%)`;
}

const SCENE_CAP_WORDS = {
  colour_temp: "colour temperature",
  colour: "colour only",
  brightness: "brightness only",
  onoff: "on/off only",
};

function propSceneBlock(row) {
  const scene = row.scene;
  if (!scene) return null;
  const wrap = el("div", "propscenes");
  (scene.preview || []).forEach((mood) => {
    const line = el("div", "propmood");
    line.appendChild(el("span", "propmoodname", mood.name));
    const strip = el("div", "propswatches");
    (mood.lights || []).forEach((light) => {
      const dot = el("span", `propswatch${light.on ? "" : " off"}`);
      dot.style.background = propSwatchCss(light);
      // The name and what the bulb can be told, because a swatch with no
      // label is a colour nobody can act on — and "on/off only" is why
      // one of them is a plain square.
      dot.dataset.tip = `${light.name} — ${
        light.on ? SCENE_CAP_WORDS[light.capability] || light.capability
                 : "off in this scene"}`;
      strip.appendChild(dot);
    });
    line.appendChild(strip);
    wrap.appendChild(line);
  });
  // Named under the swatches rather than in a tooltip: on a phone there
  // is no hover, and which bulb is which is the whole reading.
  const names = (scene.lights || []).map((l) => l.name).join(" · ");
  if (names) wrap.appendChild(el("p", "propscenelights", names));
  (scene.skipped || []).forEach((skip) => {
    const line = el("div", "propgroup skipped");
    line.appendChild(el("span", "propverb", "Skipped: protected"));
    line.appendChild(el("span", "propnames", skip.name || skip.entity_id));
    wrap.appendChild(line);
  });
  return wrap;
}

// ---- one-off intents -----------------------------------------------------
//
// Not proposals: a proposal is waiting on an answer and these are waiting on
// the HOUSE (or, for a refusal, on being read once). So they are counted
// apart and the badge never moves for them — but they share the card, because
// what somebody wants from both is the same: what it is, what it did, and one
// press.

function propIntentWhen(ts) {
  return ts ? whenAt(ts) : "";
}

function propIntentLine(row) {
  if (row.status === "refused") return row.refused || "brAIn will not arm this.";
  if (row.status === "fired") {
    const when = propIntentWhen(row.fired_at);
    if (row.still_on) {
      return `It fired${when ? ` at ${when}` : ""} but is still switched on, so it `
        + "will run again. Remove it if once was enough.";
    }
    return `It fired${when ? ` at ${when}` : ""} and switched itself off. It `
      + "is still in your automations until you remove it.";
  }
  if (row.overdue) {
    // A label, never a deletion. A fortnight of silence almost always means
    // the thing already happened and nobody told the house — and the answer
    // to that is a sentence with a press on it, not a file that changed
    // while somebody was not looking.
    return "It has been waiting a fortnight and has never fired. Remove it if "
      + "what you were waiting for already happened.";
  }
  return "Armed and waiting. It runs once, then switches itself off.";
}

async function propRemoveIntent(ts, refused) {
  if (propState.busy) return;
  propState.busy = ts;
  propState.busyVerb = "remove";
  renderProposals();
  try {
    const resp = await fetch(`api/intent/${ts}/remove`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    let data = null;
    try { data = await resp.json(); } catch { data = null; }
    if (!resp.ok) {
      // The same contract an accept's refusal has: the row is still there and
      // the sentence goes on it, because this one reaches /config too.
      if (data && data.proposals) propState.data = data;
      propState.errorFor = ts;
      propState.error = (data && data.error) || `HTTP ${resp.status}`;
      return;
    }
    propState.data = data;
    if (data.undo) {
      toast(refused ? "Ignored" : "Removed it from your automations",
        data.undo);
    }
  } catch (err) {
    toast(String(err && err.message ? err.message : err));
    await refreshProposals();
  } finally {
    propState.busy = 0;
    propState.busyVerb = "";
    renderProposals();
  }
}

