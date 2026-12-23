/* BRight panel. Relative URLs only — this page is served under the ingress
   prefix and must never anchor a request at "/". */
(function () {
  "use strict";

  // ------------------------------------------------------------------
  // Tab switching. Delegated: the strip is static markup.
  // ------------------------------------------------------------------
  const tabs = document.getElementById("tabs");
  const tabsMore = document.getElementById("tabsMore");
  tabs.addEventListener("click", (event) => {
    if (event.target.closest("#tabsMore")) {
      tabsOpen(!tabs.classList.contains("open"));
      return;
    }
    const button = event.target.closest(".tab[data-tab]");
    if (!button) return;
    for (const tab of tabs.querySelectorAll(".tab[data-tab]")) {
      tab.classList.toggle("active", tab === button);
    }
    const name = button.dataset.tab;
    for (const pane of document.querySelectorAll(".pane")) {
      pane.classList.toggle("active", pane.id === "pane-" + name);
    }
    tabsOpen(false);
    // The open tab is the page's address, so a reload stays on it and a
    // link to #lab opens the Lab.
    try { history.replaceState(null, "", "#" + name); } catch (e) { /* framed */ }
    // Manual sizes its pane to what is left below the top bar, so the
    // page must not be taller than that either: 40px of wrap padding and
    // a version footer under it is 40px the room can be dragged away by,
    // mid-song, by a thumb that missed a pad.
    document.body.classList.toggle("mn-open", name === "manual");
  });

  // On a phone the first tabs are always on the row and the rest sit behind
  // More, which opens them as a row of their own under it (never a floating
  // box). While one of those is the open tab, More carries its name, so
  // the row always says where you are. Wider screens show every tab.
  function tabsOpen(open) {
    tabs.classList.toggle("open", open);
    tabsMore.setAttribute("aria-expanded", String(open));
    const active = tabs.querySelector(".tab.active");
    const extra = active && active.classList.contains("tab-extra");
    const more = tabs.querySelectorAll(".tab-extra").length;
    tabsMore.textContent = (extra ? active.textContent : more + " more") +
      (open ? " ▴" : " ▾");
    tabsMore.classList.toggle("current", Boolean(extra));
  }
  tabsOpen(false);

  const $ = (id) => document.getElementById(id);

  // Every request the panel makes goes through here, and what it throws is
  // shown to a person as written ("failed: …", "Could not …: …"). The
  // server's own sentence wins; without one (a crash answers a bare 500,
  // a proxy a bare 502) the status is said in words, never as a code.
  async function api(path, options) {
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      throw new Error("BRight's panel could not be reached. Check that the " +
        "app is running, then try again.");
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok && !body.job) {
      const error = new Error(body.error || statusWords(response.status));
      error.status = response.status;
      throw error;
    }
    return body;
  }

  function statusWords(status) {
    if (status === 404) {
      return "BRight did not find it; reload the page and try again.";
    }
    if (status === 401 || status === 403) {
      return "BRight refused it; reload the page and try again.";
    }
    if (status === 408 || status === 502 || status === 503 || status === 504) {
      return "BRight did not answer in time; try again in a moment.";
    }
    if (status >= 500) {
      return "something went wrong inside BRight (the app's Log tab says " +
        "what).";
    }
    return "BRight could not do that; try again.";
  }

  function post(path, payload) {
    return api(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  }

  function put(path, payload) {
    return api(path, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  }

  // Fire-and-poll: a POST answers {job: id}; poll until it settles.
  async function awaitJob(jobId, onTick) {
    for (;;) {
      const job = await api("api/job/" + jobId);
      if (job.status !== "running") return job;
      if (onTick) onTick(job);
      await new Promise((resolve) => setTimeout(resolve, 800));
    }
  }

  // Every Claude request is a JOB, not a reply.
  //
  // A show script is one long considered answer and can take minutes;
  // ingress and Nabu Casa cut a request long before that, and what
  // arrives here is not the panel's error but the absence of a reply —
  // Safari renders it "load failed", which is what the compile button
  // reported while the director was still working and about to save a
  // show nobody was told about. So these routes hand back a job id and
  // the outcome is polled, exactly like the Library's analyze pass.
  //
  // `onWait` is called with the seconds elapsed so a slow answer can say
  // it is still going: a spinner that never changes is a spinner people
  // press twice.
  async function claudeJob(path, body, onWait) {
    const started = await post(path, body);
    if (!started.job) return started;          // an older panel/server pair
    const began = Date.now();
    const job = await awaitJob(started.job, () => {
      if (onWait) onWait(Math.round((Date.now() - began) / 1000));
    });
    if (job.status !== "done") {
      throw new Error(job.error || "the run failed with no reason given");
    }
    return job.result || {};
  }

  // Plain words for a probe: how fast, how many ms, whether any replies
  // were lost. The thresholds are a feel, not a spec — a show's cues are
  // timed from the number itself, which is still on the row.
  function fmtRtt(rtt) {
    if (!rtt || rtt.p50_ms === undefined) return "Not checked yet";
    const speed = rtt.p95_ms < 80 ? "Fast" : rtt.p95_ms < 200 ? "Fair" : "Slow";
    const lost = Math.round((rtt.loss || 0) * 100);
    return speed + ", " + Math.round(rtt.p50_ms) + " ms, " +
      (lost ? lost + "% lost" : "no loss");
  }

  // The ⋯ control and its menu. The menu is a row of its own under the row
  // it belongs to, in the flow, never a floating box: a menu laid over the
  // page covers the next row's buttons, which is what it did.
  function moreToggle(label) {
    return '<button class="btn more-toggle" data-more aria-expanded="false" ' +
      'aria-label="' + label + '" title="' + label + '">⋯</button>';
  }
  function closeMoreMenus(scope) {
    for (const menu of (scope || document).querySelectorAll(".more-menu")) {
      menu.hidden = true;
      const toggle = menu.closest(".row").querySelector("[data-more]");
      if (toggle) toggle.setAttribute("aria-expanded", "false");
    }
  }

  // Names in the order a person counts them: "Light 2" before "Light 10",
  // "LR1" to "LR4", case and accents aside. Every list of lights sorts
  // with this, so the Light Map and an effect's ticks agree.
  const naturalOrder = new Intl.Collator(undefined,
    { numeric: true, sensitivity: "base" }).compare;
  function byNaturalName(x, y) {
    return naturalOrder(String(x || ""), String(y || ""));
  }
  // Lights grouped by zone (no zone last), then by name.
  function byZoneThenName(x, y) {
    const zx = String(x.zone || "").trim();
    const zy = String(y.zone || "").trim();
    return (zx === "") - (zy === "") || byNaturalName(zx, zy) ||
      byNaturalName(x.label, y.label);
  }

  function ago(epochSeconds) {
    if (!epochSeconds) return "";
    const s = Math.max(0, Date.now() / 1000 - epochSeconds);
    if (s < 60) return "just now";
    if (s < 3600) return Math.round(s / 60) + " min ago";
    if (s < 86400) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " d ago";
  }

  // Speakers by their friendly name, which the profiles endpoint carries
  // beside the id (a select of ids is a select of strangers).
  //
  // With nothing calibrated the picker says so in words and a button beside
  // it opens the Calibrate tab; the caller disables what needs a speaker.
  // Returns whether there is a speaker to pick.
  // The speaker's own name. A profile with no friendly name (Home Assistant
  // was slow or away when the list was made) has only its entity id, and
  // "media_player.living_room_sp…" in a picker is a name for nobody: the
  // part after the dot, read as words, is the next best thing.
  function speakerName(profile) {
    const id = String(profile.entity_id || "");
    const name = String(profile.name || "").trim();
    if (name && name !== id) return name;
    const bare = id.replace(/^[^.]*\./, "").replace(/_+/g, " ").trim();
    return bare ? bare.charAt(0).toUpperCase() + bare.slice(1) : id;
  }

  // The speakers the last picker was filled from, so anywhere else that
  // names a speaker (a saved set's line) says the same name the picker does.
  let knownSpeakers = [];
  function speakerNameOf(entityId) {
    const profile = knownSpeakers.find((p) => p.entity_id === entityId);
    return speakerName(profile || { entity_id: entityId });
  }

  // `bestDefault` (Shows and Party): the empty choice is the speaker the
  // server falls back to, and it is labelled with that speaker's name
  // alone, so a phone-width select is not cut off mid-reason. The reason
  // goes on a small line under the select, and the speaker is not listed a
  // second time under its own name: picking it by id plays the same
  // speaker, so an id equal to the best one selects the empty choice.
  // A calibration outlives the speaker it measured: a profile the server
  // found missing from Home Assistant (`present: false`) is never offered
  // or preselected. Shows, Party and Test mode then say the best
  // calibrated speaker is gone, in the banner by their Play or Start
  // buttons (`playBlocked`, one banner for all three). When the server found
  // the speaker that most likely replaced it (`replacement`: the same
  // registry entry, device or name) the banner names it and its button
  // moves the calibration onto it, on that tap only; otherwise it asks
  // for another speaker when there is one and for a new calibration when
  // there is not. Either way it names the gone speaker and offers to
  // calibrate another one. `speakers` is the profiles endpoint's answer;
  // why nothing can be played is the server's sentence in it
  // (`cannot_play_reason`), the same one the status sensor carries.
  function fillPlayerSelect(select, speakers, previous, withOffset, bestDefault) {
    const all = speakers.profiles || [];
    const here = all.filter((p) => p.present !== false);
    const have = here.length > 0;
    if (all.length) knownSpeakers = all.slice();
    const newest = bestSpeaker(all);
    const gone = newest && newest.present === false ? newest : null;
    const best = gone || !bestDefault ? null : newest;
    select.innerHTML = "";
    const blank = document.createElement("option");
    blank.value = "";
    blank.textContent = !have
      ? (all.length ? "No calibrated speaker"
        : "No speaker calibrated yet")
      : best ? speakerName(best)
        : bestDefault && !gone ? "Best calibrated speaker" : "Choose a speaker";
    select.appendChild(blank);
    for (const profile of here) {
      if (best && profile.entity_id === best.entity_id) continue;
      const option = document.createElement("option");
      option.value = profile.entity_id;
      option.textContent = speakerName(profile) +
        (withOffset ? " (" + profile.effective_offset_ms + "ms)" : "");
      option.selected = profile.entity_id === previous;
      select.appendChild(option);
    }
    select.disabled = !have;
    const match = gone && gone.replacement ? gone.replacement : null;
    select.dataset.gone = gone ? "1" : "";
    select.dataset.match = match ? speakerName(match) : "";
    if (bestDefault) {
      select.dataset.best = best ? best.entity_id : "";
      speakerWhy(select);
      if (!select.dataset.why) {
        select.dataset.why = "1";
        select.addEventListener("change", () => speakerWhy(select));
      }
    }
    // Why Play (or Start) is off is said in a banner beside the button,
    // which carries the one action (`playBlocked`).
    playBlocked(select, { have, gone, match,
      reason: speakers.cannot_play_reason || "" });
    return have;
  }

  // The one tap that gives a gone speaker's calibration to the speaker the
  // server thinks replaced it; then Shows and Party read the speakers again.
  async function moveCalibration(banner, button) {
    button.disabled = true;
    try {
      await post("api/calibrate/move",
                 { from: button.dataset.from, to: button.dataset.to });
      await Promise.all([loadShows(), loadPartyPlayers(), loadSyncChoices()]);
    } catch (error) {
      button.disabled = false;
      banner.querySelector(".play-blocked-why").textContent =
        "Could not move the calibration: " + error.message;
    }
  }

  function openCalibrate() {
    const tab = document.querySelector('.tab[data-tab="calibrate"]');
    if (tab) tab.click();
  }

  // Where Shows, Party and Test mode say why their button is off: beside
  // it, under the button's own name.
  const PLAY_BANNER = {
    showPlayer: { banner: "showBlocked", button: "Play" },
    partyPlayer: { banner: "partyBlocked", button: "Play" },
    syncPlayer: { banner: "syncBlocked", button: "Start" },
  };

  // A banner by the Play buttons while no speaker can be played on: what
  // is wrong in one line, the reason, and the one thing to press. The
  // Play buttons are off for exactly as long as it shows, and its first
  // line says so, so a faded Play never stands there unexplained. Test
  // mode has no default speaker, and the line under its Start already
  // asks for one, so its banner shows only while there is something to
  // explain: no speaker to pick, or the calibrated one gone.
  function playBlocked(select, why) {
    const place = PLAY_BANNER[select.id];
    const banner = place && $(place.banner);
    if (!banner) return;
    if (why) banner._why = why;
    const state = banner._why || {};
    const gone = select.dataset.gone;
    const blocked = !speakerChosen(select) &&
      (select.dataset.best !== undefined || !state.have || Boolean(gone));
    banner.hidden = !blocked;
    playGate(select);
    if (!blocked) return;
    const match = select.dataset.match;
    const title = state.have
      ? place.button + " is off until you pick a speaker."
      : place.button + " is off: there is no speaker to play on.";
    banner.innerHTML = '<strong class="play-blocked-title"></strong>' +
      '<span class="play-blocked-why"></span>';
    banner.querySelector(".play-blocked-title").textContent = title;
    banner.querySelector(".play-blocked-why").textContent = state.reason || "";
    // The move when there is a likely replacement, and with a gone speaker
    // always a way to calibrate another one: a guess at the replacement is
    // never the only way out. Picking another speaker is the picker itself.
    const button = (words, primary, onClick) => {
      const act = document.createElement("button");
      act.type = "button";
      act.className = primary ? "btn primary" : "btn";
      act.textContent = words;
      act.addEventListener("click", () => onClick(act));
      banner.appendChild(act);
      return act;
    };
    if (match && state.match) {
      const move = button("Use its calibration on " + match, true,
        (act) => moveCalibration(banner, act));
      move.dataset.from = state.gone.entity_id;
      move.dataset.to = state.match.entity_id;
    }
    if (gone) {
      button("Calibrate another speaker →", !(match && state.match),
        openCalibrate);
    } else {
      button("Calibrate a speaker →", true, openCalibrate);
    }
  }

  // The Play buttons a speaker picker controls, on while it names a speaker.
  function playGate(select) {
    const off = !speakerChosen(select);
    if (select.id === "partyPlayer") $("btnPartyStart").disabled = off;
    if (select.id === "showPlayer") {
      for (const play of $("showList").querySelectorAll(
        '[data-act="play"], [data-act="sync"]')) play.disabled = off;
    }
  }

  // Whether a Shows or Party picker names a speaker to play on: one chosen,
  // or a best calibrated one that is still in Home Assistant. An empty
  // choice is sent as no speaker and the server falls back to the newest
  // calibration, which is the gone one when the picker says so.
  function speakerChosen(select) {
    return Boolean(select.value || select.dataset.best);
  }

  // Choose a speaker by id on a picker filled with `bestDefault`: the best
  // one is the empty choice, and an id the list does not hold falls back to
  // it rather than leaving the select showing nothing.
  function pickSpeaker(select, entityId) {
    const id = entityId && entityId !== select.dataset.best ? entityId : "";
    select.value = id;
    if (select.value !== id) select.value = "";
    speakerWhy(select);
  }

  // The small line under a Shows or Party speaker picker: why the empty
  // choice is that speaker. Nothing is said for a speaker somebody chose.
  function speakerWhy(select) {
    // Right under the select, inside whatever holds it (Party's label,
    // Shows' `.player-pick`), so it stays with the select at any width.
    let why = select.parentNode.querySelector(
      ':scope > .player-why[data-for="' + select.id + '"]');
    if (!why) {
      why = document.createElement("span");
      why.className = "muted small player-why";
      why.dataset.for = select.id;
      select.after(why);
    }
    // A missing speaker is said once, in the banner by the Play buttons.
    why.textContent = !select.value && !select.disabled && select.dataset.best
      ? "Best calibrated: the speaker measured most recently." : "";
    why.hidden = !why.textContent;
    playBlocked(select);
  }

  // The speaker the server falls back to on Shows and Party
  // (`calibration.newest`, the one measured most recently).
  function bestSpeaker(profiles) {
    let best = null;
    let at = 0;
    for (const profile of profiles || []) {
      for (const run of profile.runs || []) {
        if ((run.measured_at || 0) > at) { best = profile; at = run.measured_at; }
      }
    }
    return best;
  }

  // ------------------------------------------------------------------
  // Version footer
  // ------------------------------------------------------------------
  api("api/status").then((status) => {
    const el = $("version");
    if (el && status.version) el.textContent = "v" + status.version;
  }).catch(() => {});

  // ------------------------------------------------------------------
  // Lab: LIFX
  // ------------------------------------------------------------------
  // A probe's verdict, kept on the row so the summary can count it.
  function markProbe(row, stats) {
    row.querySelector(".rtt").textContent = fmtRtt(stats);
    const checked = stats && stats.p50_ms !== undefined;
    row.dataset.probed = checked ? "1" : "";
    row.dataset.speed = checked ? fmtRtt(stats).split(",")[0] : "";
  }

  // The list answers "is anything wrong?" in one line before any row:
  // checked bulbs first, with their verdicts, and the ones nobody has
  // checked yet folded under one line rather than twenty rows that all
  // say the same thing.
  function tidyDevices() {
    const list = $("lifxList");
    const rows = Array.from(list.querySelectorAll(".row[data-serial]"));
    if (!rows.length) return;
    const checked = rows.filter((r) => r.dataset.probed);
    const unchecked = rows.filter((r) => !r.dataset.probed);
    const summary = list.querySelector(".lifx-summary");
    const speeds = {};
    for (const row of checked) {
      speeds[row.dataset.speed] = (speeds[row.dataset.speed] || 0) + 1;
    }
    let words;
    if (!checked.length) {
      words = "None of " + rows.length + " checked yet — Check all " +
        "unchecked checks them one by one.";
    } else {
      const verdict = Object.keys(speeds).length === 1
        ? "all " + Object.keys(speeds)[0].toLowerCase()
        : ["Fast", "Fair", "Slow"].filter((k) => speeds[k])
          .map((k) => speeds[k] + " " + k.toLowerCase()).join(", ");
      // With the line about the map in front, the total is already said.
      const total = list.dataset.onMap ? "" : " of " + rows.length;
      words = (checked.length === rows.length ? "All " + rows.length
        : checked.length + total) + " checked, " + verdict + ".";
    }
    // Every bulb that answered is listed here, not only the ones on the
    // Light Map, so the line says how the two counts differ: a house with
    // 14 lights on the map read "2 of 63 checked" and could not tell where
    // the other 49 came from.
    const onMap = list.dataset.onMap;
    if (onMap !== undefined && onMap !== "") {
      const mapped = Number(onMap);
      const rest = rows.length - mapped;
      words = (rest <= 0
        ? "All " + rows.length + " bulbs found on the network are on the " +
          "Light Map. "
        : rows.length + " bulbs answered on the network; " +
          (mapped ? mapped + " of them " + (mapped === 1 ? "is" : "are") +
            " on the Light Map, and the other " + rest
            : "none is on the Light Map yet, so all " + rest) +
          " play in no show until added there (Light Map › Add lights). ") +
        words;
    }
    summary.textContent = words;
    if (!probeAllRunning) probeAllLabel(unchecked.length);
    const fold = list.querySelector(".lifx-unchecked");
    for (const row of checked) list.insertBefore(row, fold);
    for (const row of unchecked) fold.appendChild(row);
    fold.hidden = !unchecked.length;
    // The line says it opens, in words: a bare line of text over a fold was
    // read as the list's end, and the bulbs under it as gone.
    fold.querySelector(".fold-text").textContent = unchecked.length + " not " +
      "checked yet";
    // Nothing checked: there is nothing above to read, so the names are
    // shown rather than hidden behind a line.
    if (!checked.length) fold.open = true;
  }

  function renderDevices(devices) {
    const list = $("lifxList");
    if (!devices.length) {
      list.innerHTML = '<p class="muted">No bulbs answered the broadcast. ' +
        "Are they on this network?</p>";
      if (!probeAllRunning) probeAllLabel(0);
      return;
    }
    list.innerHTML = '<p class="lifx-summary"></p>' +
      '<details class="info-toggle lifx-unchecked"><summary>' +
      '<span class="fold-text"></span><span class="fold-label" ' +
      'data-show="Show them" data-hide="Hide them"></span>' +
      "</summary></details>";
    const fold = list.querySelector(".lifx-unchecked");
    for (const device of devices) {
      const row = document.createElement("div");
      row.className = "row slim";
      row.innerHTML =
        '<div class="row-main"><strong></strong>' +
        '<span class="rtt row-note"></span>' +
        '<span class="muted row-note addr"></span></div>' +
        '<div class="row-actions">' +
        '<button class="btn" data-act="probe">Check</button>' +
        moreToggle("More checks") + "</div>" +
        '<div class="more-menu" hidden>' +
        '<button class="btn" data-act="rate">Find speed limit</button>' +
        '<button class="btn" data-act="demo">Beat-pulse demo</button>' +
        "</div>";
      row.querySelector("strong").textContent = device.label || device.serial;
      row.querySelector(".addr").textContent = device.ip;
      row.dataset.serial = device.serial;
      markProbe(row, device.rtt);
      list.insertBefore(row, fold);
    }
    tidyDevices();
    // How many of them are on the Light Map, for the line above the list.
    api("api/map").then((map) => {
      const found = new Set(devices.map((d) => d.serial));
      list.dataset.onMap = String((map.fixtures || []).filter((f) =>
        f.kind === "lifx" && found.has(f.serial)).length);
      tidyDevices();
    }).catch(() => {});
  }

  $("btnDiscover").addEventListener("click", async () => {
    const button = $("btnDiscover");
    button.disabled = true;
    button.textContent = "Discovering…";
    try {
      const body = await post("api/lifx/discover");
      renderDevices(body.devices || []);
      renderLabReport();
      // The beat test's bulb picker is built from this same list, and
      // discovery is the first thing anybody does on this tab — so a
      // picker loaded before the bulbs were found stayed empty, sent no
      // selection, and the test ran on every light in the house.
      loadSyncChoices();
    } catch (error) {
      $("lifxList").innerHTML =
        '<p class="muted">Discovery failed: ' + error.message + "</p>";
    } finally {
      button.disabled = false;
      button.textContent = "Discover bulbs";
    }
  });

  // Per-row actions, delegated (rows are rebuilt on every discover).
  $("lifxList").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const row = button.closest(".row");
    const serial = row.dataset.serial;
    const out = row.querySelector(".rtt");
    button.disabled = true;
    closeMoreMenus();
    try {
      if (button.dataset.act === "probe") {
        out.textContent = "Checking…";
        const stats = await post("api/lifx/probe", { serial });
        markProbe(row, stats);
        tidyDevices();
        renderLabReport();
      } else if (button.dataset.act === "rate") {
        out.textContent = "rate ramp running (~12s)…";
        const started = await post("api/lifx/rate-test", { serial });
        const job = await awaitJob(started.job);
        if (job.status === "done") {
          out.textContent = job.result
            .map((r) => r.rate_hz + " per second: " +
              (Math.round(r.loss * 100) ? Math.round(r.loss * 100) + "% lost"
                                        : "no loss"))
            .join(" · ");
        } else {
          out.textContent = "rate test failed: " + job.error;
        }
      } else if (button.dataset.act === "demo") {
        const bpm = Number($("demoBpm").value) || 120;
        const seconds = Number($("demoSecs").value) || 10;
        await post("api/lifx/waveform-demo", { serial, bpm, seconds });
        out.textContent = "pulsing at " + bpm + " BPM for " + seconds +
          "s — one packet, the bulb keeps time itself";
      }
    } catch (error) {
      out.textContent = "failed: " + error.message;
    } finally {
      button.disabled = false;
    }
  });

  // One probe per unprobed bulb, in turn — the same call the Check button
  // makes, never several at once (a probe is timing, and parallel ones
  // would time each other).
  let probeAllStop = false;
  let probeAllRunning = false;
  // The rows' own verb and the count the fold says, so the bulk button
  // and the bulb's Check read as one action done many times; with
  // nothing left to check there is no button.
  function probeAllLabel(count) {
    const button = $("btnProbeAll");
    button.textContent = count === 1 ? "Check the 1 unchecked bulb"
      : "Check all " + count + " unchecked";
    button.hidden = !count;
  }
  $("btnProbeAll").addEventListener("click", async () => {
    const button = $("btnProbeAll");
    const status = $("probeAllStatus");
    if (probeAllRunning) {
      probeAllStop = true;
      button.disabled = true;
      status.textContent = "Stopping after this bulb…";
      return;
    }
    const rows = Array.from($("lifxList").querySelectorAll(".row"))
      .filter((r) => r.dataset.serial && !r.dataset.probed);
    if (!rows.length) {
      status.textContent = "Every bulb has been checked.";
      return;
    }
    // A probe is timing; a show playing would time the bulbs against itself.
    try {
      const state = await api("api/show/state");
      if (state && state.active) {
        status.textContent = "A show is playing. Stop it first, then check the bulbs.";
        return;
      }
    } catch (error) { /* cannot tell: go on, the probe itself will say */ }
    probeAllRunning = true;
    probeAllStop = false;
    button.textContent = "Stop";
    let done = 0;
    for (const row of rows) {
      if (probeAllStop) break;
      status.textContent = "Checking " + (done + 1) + " of " + rows.length + "…";
      const out = row.querySelector(".rtt");
      out.textContent = "Checking…";
      try {
        const stats = await post("api/lifx/probe", { serial: row.dataset.serial });
        markProbe(row, stats);
      } catch (error) {
        out.textContent = "Did not answer: " + error.message;
      }
      done += 1;
    }
    for (const row of rows) {
      const out = row.querySelector(".rtt");
      if (out.textContent === "Checking…") out.textContent = "";
    }
    renderLabReport();
    status.textContent = (probeAllStop ? "Stopped after " : "Checked ") + done +
      " bulb" + (done === 1 ? "" : "s") + ".";
    probeAllRunning = false;
    button.disabled = false;
    tidyDevices();
  });

  // Show anything already known (persisted discovery) on load.
  api("api/lifx/devices").then((body) => {
    if ((body.devices || []).length) renderDevices(body.devices);
  }).catch(() => {});
  renderLabReport();

  // ------------------------------------------------------------------
  // Lab: HA service-call latency
  // ------------------------------------------------------------------
  // The picker fills itself when the Lab opens: a Load button nothing said
  // to press first left Measure latency live beside an empty picker. The
  // choice survives a refill, and Measure latency is on only while a
  // switch or light is chosen.
  function haProbeGate() {
    $("btnHaProbe").disabled = !$("haEntity").value;
  }
  async function loadHaEntities() {
    const select = $("haEntity");
    const out = $("haProbeResult");
    const previous = select.value;
    if (!select.value) {
      select.innerHTML = '<option value="">Loading switches and lights…</option>';
    }
    try {
      const [switches, lights, booleans] = await Promise.all([
        api("api/ha/entities?domain=switch"),
        api("api/ha/entities?domain=light"),
        api("api/ha/entities?domain=input_boolean"),
      ]);
      const entities = [].concat(
        switches.entities || [], lights.entities || [], booleans.entities || []);
      select.innerHTML = "";
      const blank = document.createElement("option");
      blank.value = "";
      blank.textContent = entities.length ? "Choose a switch or light"
        : "No switches or lights in Home Assistant";
      select.appendChild(blank);
      for (const entity of entities) {
        const option = document.createElement("option");
        option.value = entity.entity_id;
        option.textContent = entity.name + " (" + entity.entity_id + ")";
        select.appendChild(option);
      }
      select.value = previous;
      if (select.value !== previous) select.value = "";
      if (out.dataset.failed) { out.textContent = ""; out.dataset.failed = ""; }
    } catch (error) {
      select.innerHTML = '<option value="">Could not load the switches and lights</option>';
      out.dataset.failed = "1";
      out.textContent = "Home Assistant's switches and lights could not be " +
        "loaded: " + error.message + " ";
      const again = document.createElement("button");
      again.type = "button";
      again.className = "btn small";
      again.textContent = "Try again";
      again.addEventListener("click", loadHaEntities);
      out.appendChild(again);
    }
    haProbeGate();
  }
  $("haEntity").addEventListener("change", haProbeGate);

  $("btnHaProbe").addEventListener("click", async () => {
    const entityId = $("haEntity").value;
    const out = $("haProbeResult");
    if (!entityId) return;
    out.dataset.failed = "";
    out.textContent = "Toggling " + entityId +
      " a few times and measuring (it ends where it started)…";
    try {
      const started = await post("api/ha/latency-probe", { entity_id: entityId });
      const job = await awaitJob(started.job);
      if (job.status === "done" && !job.result.error) {
        const r = job.result;
        out.textContent = r.entity_id + ": p50 " + r.p50_ms + "ms · max " +
          r.max_ms + "ms · " + r.timeouts + " timeouts (" +
          r.samples_ms.join(", ") + ")";
        renderLabReport();
      } else {
        out.textContent = "probe failed: " +
          (job.error || (job.result && job.result.error));
      }
    } catch (error) {
      out.textContent = "probe failed: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // Light Map
  // ------------------------------------------------------------------
  const ROLE_GLYPH = {
    candle: "🕯", downlight: "▽", lamp: "◉", strip: "▬", party: "✦", laser: "✧",
  };
  let mapData = { fixtures: [], roles: [], switch_roles: [], zones: [] };

  // Which light is selected. A dot used to carry a role glyph and a `title`,
  // which is no name at all on a phone — you dragged an anonymous circle and
  // found out afterwards what you had moved. Selection is what ties the dot,
  // its name, and the row below it together.
  let selectedFixture = null;

  // A dot is 44px wide and hangs half outside its own coordinate, so a light
  // at x=0 rendered half off the floor — clipped, and hard to grab, which is
  // the corner of a room somebody is most likely to have put a light in. The
  // clamp moves the *drawing* inward and never the stored position.
  function placeDot(dot, x, y) {
    dot.style.left = "clamp(24px, " + (x * 100) + "%, calc(100% - 24px))";
    dot.style.top = "clamp(24px, " + (y * 100) + "%, calc(100% - 42px))";
  }

  // A Light Map dot, at its stored place as the floor's view shows it.
  function placeMapDot(dot, x, y) {
    const at = toView(x, y);
    placeDot(dot, at.x, at.y);
  }

  // What part of the home the floor shows. On a phone the whole home is a
  // 350px square, and a room's fourteen lights in one corner of it were
  // two dots and four numbered piles beside a large empty floor that could
  // not be read or checked. So the floor opens zoomed to the lights on the
  // map (all of them, so a light still on the import spot is never off
  // screen), and a button under it shows the whole home or zooms back.
  // A stored place is a fraction of the floor across and down (the floor
  // is as wide as the window and 340px tall, so it was never square), and
  // the view is fitted to the lights on each axis on its own: fitted as a
  // square, lights spread down more than across left a third of a phone's
  // floor empty while they piled up in the rest. It changes only the
  // drawing: a light's stored place is always whole-home.
  const WHOLE_VIEW = { x0: 0, y0: 0, sx: 1, sy: 1 };
  let mapView = WHOLE_VIEW;
  let mapZoomable = false;
  let mapZoomWanted = true;   // false once "Show the whole home" is pressed
  // On top of that view, + and − under the floor zoom in and out (a 350px
  // floor cannot hold a room's lights apart however they are fitted), and
  // a drag on the empty floor moves the zoomed view around. `mapPan` is
  // the zoomed view's centre in map units, kept across redraws.
  const MAP_ZOOM_STEPS = 3;   // each step is 1.5×, so up to about 3.4×
  let mapZoomStep = 0;
  let mapZoom = 1;
  let mapPan = null;
  function chooseMapView() {
    fitMapView();
    if (mapZoom <= 1) {
      mapPan = null;
      return;
    }
    const base = mapView;
    const sx = base.sx / mapZoom;
    const sy = base.sy / mapZoom;
    const centre = mapPan ||
      { x: base.x0 + base.sx / 2, y: base.y0 + base.sy / 2 };
    const fit = (c, span) => Math.min(1 - span, Math.max(0, c - span / 2));
    mapView = { x0: fit(centre.x, sx), y0: fit(centre.y, sy), sx, sy };
    mapPan = { x: mapView.x0 + sx / 2, y: mapView.y0 + sy / 2 };
  }
  // Whether a light is inside the floor as the view shows it.
  function inMapView(fixture) {
    const at = toView(fixture.x, fixture.y);
    return at.x >= -0.01 && at.x <= 1.01 && at.y >= -0.01 && at.y <= 1.01;
  }
  // Room round the lights, in pixels on the floor as drawn: half a dot at
  // each side and over the top, and a dot and its name under the bottom.
  const MAP_PAD_PX = { side: 30, top: 28, bottom: 52 };
  function fitMapView() {
    const fixtures = mapData.fixtures;
    mapZoomable = false;
    mapView = WHOLE_VIEW;
    if (!fixtures.length) return;
    const floor = $("mapFloor");
    // Each axis on its own, or the whole home on an axis the lights
    // nearly fill.
    const axis = (values, px, before, after) => {
      const lo = Math.min(...values);
      const hi = Math.max(...values);
      // A floor not laid out yet (a hidden tab) is fitted as if 400px.
      const size = px > 2 * (before + after) ? px : 400;
      const inner = (size - before - after) / size;
      const fitted = (hi - lo) / inner;
      const span = Math.max(fitted, 0.12);
      if (span >= 0.8) return { start: 0, span: 1 };
      // Lights in a line (or one light) are centred on that axis.
      const start = fitted < span
        ? (lo + hi) / 2 - span / 2 : lo - before / size * span;
      return { start: Math.min(1 - span, Math.max(0, start)), span };
    };
    const across = axis(fixtures.map((f) => f.x), floor.clientWidth,
      MAP_PAD_PX.side, MAP_PAD_PX.side);
    const down = axis(fixtures.map((f) => f.y), floor.clientHeight,
      MAP_PAD_PX.top, MAP_PAD_PX.bottom);
    if (across.span >= 1 && down.span >= 1) return;
    mapZoomable = true;
    if (!mapZoomWanted) return;
    mapView = { x0: across.start, y0: down.start, sx: across.span, sy: down.span };
  }
  function toView(x, y) {
    return { x: (x - mapView.x0) / mapView.sx, y: (y - mapView.y0) / mapView.sy };
  }
  function fromView(x, y) {
    return { x: mapView.x0 + x * mapView.sx, y: mapView.y0 + y * mapView.sy };
  }
  function renderMapZoom() {
    const button = $("btnMapZoom");
    button.hidden = !mapZoomable;
    button.textContent = mapZoomWanted ? "Show the whole home"
      : "Zoom to the lights";
    $("mapZoomRow").hidden = !mapData.fixtures.length;
    $("mapFloor").classList.toggle("zoomed", mapZoom > 1);
    $("btnMapZoomIn").disabled = mapZoomStep >= MAP_ZOOM_STEPS;
    $("btnMapZoomOut").disabled = mapZoomStep <= 0;
  }
  $("btnMapZoom").addEventListener("click", () => {
    mapZoomWanted = !mapZoomWanted;
    mapZoomStep = 0;
    mapZoom = 1;
    mapPan = null;
    renderMap();
  });
  $("btnMapZoomIn").addEventListener("click", () => {
    mapZoomStep = Math.min(MAP_ZOOM_STEPS, mapZoomStep + 1);
    mapZoom = 1.5 ** mapZoomStep;
    renderMap();
  });
  $("btnMapZoomOut").addEventListener("click", () => {
    mapZoomStep = Math.max(0, mapZoomStep - 1);
    mapZoom = 1.5 ** mapZoomStep;
    renderMap();
  });

  function fixtureById(id) {
    return mapData.fixtures.find((f) => f.id === id) || null;
  }

  function selectFixture(id) {
    selectedFixture = id;
    renderSelection();
    for (const dot of $("mapFloor").querySelectorAll(".map-dot")) {
      dot.classList.toggle("selected", dot.dataset.id === id);
    }
    for (const row of $("mapList").querySelectorAll(".row")) {
      row.classList.toggle("selected", row.dataset.id === id);
    }
  }

  function renderSelection() {
    const bar = $("mapSelection");
    const fixture = selectedFixture ? fixtureById(selectedFixture) : null;
    bar.innerHTML = "";
    if (openCluster && !fixture) {
      const ask = document.createElement("strong");
      ask.textContent = openCluster.length + " lights are in this group — " +
        "pick one to move it:";
      const pick = document.createElement("div");
      pick.className = "cluster-pick";
      const members = openCluster.map(fixtureById).filter(Boolean);
      // A role mark only where the roles differ: the same mark on every
      // button tells no two of them apart.
      const mixed = new Set(members.map((m) => m.role)).size > 1;
      for (const member of members) {
        const id = member.id;
        const choose = document.createElement("button");
        choose.className = "btn";
        choose.textContent = (mixed ? (ROLE_GLYPH[member.role] || "") + " " : "") +
          member.label;
        choose.addEventListener("click", () => {
          openCluster = null;
          selectedFixture = id;
          renderMap();
        });
        pick.appendChild(choose);
      }
      bar.appendChild(ask);
      bar.appendChild(pick);
      return;
    }
    if (!fixture) {
      const hint = document.createElement("span");
      hint.className = "muted small";
      // A numbered dot is several lights on one spot, and nothing about a
      // number says it opens, so the line says so while there is one.
      const piled = $("mapFloor").querySelector(".map-dot.cluster");
      hint.textContent = mapData.fixtures.length
        ? "Tap a light to select it, then drag it where it is in the " +
          "room — left ↔ right matters most." + (piled
          ? " A numbered dot is several lights on one spot: tap it to " +
            "list them." : "") + (mapNamesHidden
          ? " A light with no name beside it is named here when you tap it."
          : "")
        : "No lights yet — add discovered bulbs or a switch light.";
      if (mapOffView) {
        hint.textContent += " " + mapOffView + (mapOffView === 1
          ? " light is" : " lights are") + " outside this view: drag the " +
          "empty floor to look around, or zoom out.";
      }
      bar.appendChild(hint);
      return;
    }
    const name = document.createElement("strong");
    name.textContent = fixture.label;
    const where = document.createElement("span");
    where.className = "muted small";
    where.textContent = fixturePlace(fixture);
    const pick = document.createElement("select");
    pick.className = "role-pick";
    for (const role of mapData.roles) {
      if (mapData.switch_roles.includes(role) !== (fixture.kind === "ha")) {
        continue;
      }
      const option = document.createElement("option");
      option.value = role;
      option.textContent = role;
      option.selected = role === fixture.role;
      pick.appendChild(option);
    }
    pick.addEventListener("change", () => {
      fixture.role = pick.value;
      saveFixture(fixture);
    });
    // A zone is a name you give a group of lights — usually a room. It was
    // settable only while ADDING a bulb, which meant the answer to "these
    // four are the kitchen" was to remove them and add them again. It is a
    // free-text field with a datalist rather than a picker because the
    // first light in a new zone has to be able to invent the name, and a
    // picker of existing zones can only ever offer the ones already there.
    const zone = document.createElement("input");
    zone.className = "zone-pick";
    zone.type = "text";
    zone.placeholder = "room / zone";
    zone.value = fixture.zone || "";
    zone.setAttribute("list", "mapZoneNames");
    zone.setAttribute("aria-label", "Room or zone for " + fixture.label);
    const commitZone = () => {
      const wanted = zone.value.trim();
      if (wanted === (fixture.zone || "")) return;
      fixture.zone = wanted;
      saveFixture(fixture);
    };
    zone.addEventListener("change", commitZone);
    zone.addEventListener("blur", commitZone);
    const names = document.createElement("datalist");
    names.id = "mapZoneNames";
    for (const existing of mapData.zones || []) {
      const option = document.createElement("option");
      option.value = existing;
      names.appendChild(option);
    }
    const remove = document.createElement("button");
    remove.className = "btn small btn-remove";
    remove.textContent = "Remove this light";
    remove.addEventListener("click", () => {
      if (armRemove(remove)) removeFixture(fixture.id);
    });
    bar.appendChild(name);
    bar.appendChild(where);
    bar.appendChild(pick);
    bar.appendChild(zone);
    bar.appendChild(names);
    bar.appendChild(remove);
  }

  // Lights that sit within a dot's width of each other cannot be told
  // apart or picked on a phone, so they are drawn as one dot with a count.
  // Tapping it lists them; the one you pick is drawn on its own, beside the
  // pile, where it can be dragged away. Distance is measured in pixels on
  // the floor as drawn, so it is redone whenever the floor changes size.
  const CLUSTER_PX = 44;
  let openCluster = null;   // ids listed in the pick bar, or null
  let mapNamesHidden = 0;   // lights drawn without their name (no room)
  let mapOffView = 0;       // lights outside the zoomed view

  // How far apart two lights are drawn, in pixels on the floor as shown.
  function pxApart(a, b, floor) {
    const w = floor.clientWidth || 340;
    const h = floor.clientHeight || 340;
    return Math.hypot((a.x - b.x) / mapView.sx * w,
      (a.y - b.y) / mapView.sy * h);
  }

  function clusterFixtures(fixtures, radius) {
    const reach = radius || CLUSTER_PX;
    const floor = $("mapFloor");
    const groups = [];
    for (const fixture of fixtures) {
      if (fixture.id === selectedFixture) { groups.push([fixture]); continue; }
      const home = groups.find((g) => g[0].id !== selectedFixture &&
        pxApart(g[0], fixture, floor) < reach);
      if (home) home.push(fixture); else groups.push([fixture]);
    }
    return groups;
  }

  // Names that would print over each other are not left to. Every name on
  // the floor sits on the same side of its dot — under it, or over it when
  // that leaves fewer names off (only a light lifted out of a pile may
  // differ, see below) — because a map where some names hang under
  // their dot and others over theirs reads a name against the wrong circle
  // (a name between two dots belongs to either). Each label tries its full
  // name, then its short name (less the words it shares with other lights,
  // "Kitchen Pendant" read as "Pendant", "Living Room Kit 10" as "Kit 10"),
  // first whole and only then cut short with "…": eight "Living Room …"
  // tags are eight names that say nothing. A name that fits none of those
  // is not drawn: the light keeps its own dot, a tap names it on the bar
  // above (a pile keeps its count and a tap lists its lights), and its row
  // names it in the list. Folding such a light into a pile instead made a
  // room's fourteen lights four numbered dots on a phone, none of them
  // tappable as a light. Answers how many names were left off.
  // Lights read beside each other ("Kit 1" … "Kit 8") are named the same
  // way: once one of them needs its short name, all of them are drawn
  // short, so a full "Living Room Kit 2" never sits beside a bare "Kit 3".
  function placeLabels(floor) {
    const area = floor.getBoundingClientRect();
    if (!area.width) return 0;
    const dots = Array.from(floor.querySelectorAll(".map-dot"));
    const taken = dots.map((d) => d.getBoundingClientRect());
    const clash = (a, b) => a.left < b.right && b.left < a.right &&
      a.top < b.bottom && b.top < a.bottom;
    // The selected light's name first: it is the one being looked at.
    const order = dots.slice().sort((x, y) =>
      y.classList.contains("selected") - x.classList.contains("selected"));
    const place = (shortFamilies, above) => {
      const placed = [];
      let hidden = 0;
      for (const dot of order) {
        const label = dot.querySelector(".dot-name");
        if (!label) continue;
        label.hidden = false;
        const ownIndex = dots.indexOf(dot);
        const full = label.dataset.full;
        const short = label.dataset.short;
        const names = [full];
        if (short && short !== full) {
          if (shortFamilies.has(label.dataset.family)) names.shift();
          names.push(short);
        }
        let fit = false;
        // The light picked out of a pile is drawn lifted over it, so under
        // its dot is usually the pile: its name goes over it when that
        // fits, and under it when only that does.
        for (const side of dot.style.transform ? [true, false] : [above]) {
          label.classList.toggle("above", side);
          for (const whole of [true, false]) {
            for (const name of names) {
              if (full !== undefined) label.textContent = name;
              const cut = full !== undefined &&
                label.scrollWidth > label.clientWidth + 1;
              if (whole && cut) continue;
              const box = label.getBoundingClientRect();
              const inside = box.left >= area.left && box.right <= area.right &&
                box.top >= area.top && box.bottom <= area.bottom;
              const free = !placed.some((o) => clash(box, o)) &&
                !taken.some((o, i) => i !== ownIndex && clash(box, o));
              if (inside && free) { placed.push(box); fit = true; break; }
            }
            if (fit || full === undefined) break;
          }
          if (fit) break;
        }
        if (!fit) {
          if (full !== undefined) label.textContent = full;
          // A pile keeps its count, and a tap lists its lights.
          label.hidden = true;
          hidden += 1;
        }
      }
      return hidden;
    };
    const placeOn = (above) => {
      // A pile led by a light is named the way that light is.
      for (const first of floor.querySelectorAll(".pile-first")) {
        first.textContent = first.dataset.full;
      }
      const hidden = place(new Set(), above);
      const shortened = new Set();
      for (const label of floor.querySelectorAll(".dot-name[data-short]")) {
        if (!label.hidden && label.textContent !== label.dataset.full) {
          shortened.add(label.dataset.family);
        }
      }
      if (!shortened.size) return hidden;
      for (const first of floor.querySelectorAll(".pile-first")) {
        if (shortened.has(first.dataset.family)) {
          first.textContent = first.dataset.short;
        }
      }
      return place(shortened, above);
    };
    const under = placeOn(false);
    if (!under) return 0;
    const over = placeOn(true);
    return over < under ? over : placeOn(false);
  }

  // A light's name less the leading words another light's name also
  // starts with ("Kitchen Pendant" beside "Kitchen Spot" is "Pendant"),
  // but never less the last word that is not a number: "Kit 10" beside
  // "Kit 9" stays "Kit 10", because a bare "10" on a map of forty lights
  // says nothing about which light it is. Answers the short name and the
  // words it left off, which name the lights it is read beside.
  function shortName(fixture, fixtures) {
    const words = (label) => String(label || "").split(/\s+/).filter(Boolean);
    const mine = words(fixture.label);
    let drop = 0;
    for (const other of fixtures) {
      if (other.id === fixture.id) continue;
      const theirs = words(other.label);
      let same = 0;
      while (same < mine.length - 1 && same < theirs.length &&
        mine[same].toLowerCase() === theirs[same].toLowerCase()) same += 1;
      drop = Math.max(drop, same);
    }
    while (drop > 0 && mine.slice(drop).every((word) => /\d/.test(word))) {
      drop -= 1;
    }
    return {
      short: mine.slice(drop).join(" "),
      family: mine.slice(0, drop).join(" ").toLowerCase(),
    };
  }

  // What a pile says under its count: the zone its lights share, or the
  // first light's name and how many more. "2 lights" said nothing about
  // which two, on a map that is all piles.
  // The "+N" is its own piece, so a long first name is what gets cut
  // short and the count of the others never is.
  function pileName(group, into) {
    const zone = group[0].zone;
    if (zone && group.every((f) => f.zone === zone)) {
      into.textContent = zone;
      return;
    }
    const first = document.createElement("span");
    first.className = "pile-first";
    first.textContent = group[0].label;
    const short = shortName(group[0], mapData.fixtures);
    first.dataset.full = group[0].label;
    first.dataset.short = short.short;
    first.dataset.family = short.family;
    const more = document.createElement("span");
    more.className = "pile-more";
    more.textContent = "\u00a0+" + (group.length - 1);
    into.append(first, more);
  }

  // The floor grows taller (up to about one and a half times its width)
  // while that parts lights that pile up or names that cannot be drawn:
  // fitted to the lights, a phone's 340px floor still drew lights a
  // little apart down the room as numbered dots. It keeps the shortest
  // height that does best, and zooming in keeps the height it has.
  const MAP_FLOOR_PX = 340;
  const MAP_FLOOR_STEP_PX = 40;
  function renderMap() {
    const floor = $("mapFloor");
    if (mapZoom > 1 || !mapData.fixtures.length) {
      chooseMapView();
      drawMap(CLUSTER_PX);
      renderMapZoom();
      return;
    }
    const drawAt = (height) => {
      floor.style.height = height === MAP_FLOOR_PX ? "" : height + "px";
      chooseMapView();
      drawMap(CLUSTER_PX);
      // Lights in piles first (a pile is lights nobody can tap), then
      // names left off (a tap still names those).
      let piled = 0;
      for (const pile of floor.querySelectorAll(".map-dot.cluster")) {
        piled += pile.dataset.cluster.split("|").length;
      }
      return piled * 1000 + mapNamesHidden;
    };
    let best = { height: MAP_FLOOR_PX, crowded: drawAt(MAP_FLOOR_PX) };
    const tallest = Math.max(MAP_FLOOR_PX,
      Math.min(640, Math.round(floor.clientWidth * 1.6)));
    let height = MAP_FLOOR_PX;
    while (best.crowded && height + MAP_FLOOR_STEP_PX <= tallest) {
      height += MAP_FLOOR_STEP_PX;
      const now = drawAt(height);
      if (now < best.crowded) best = { height, crowded: now };
    }
    if (height !== best.height) drawAt(best.height);
    renderMapZoom();
  }

  function drawMap(radius) {
    const floor = $("mapFloor");
    floor.innerHTML = "";
    if (selectedFixture && !fixtureById(selectedFixture)) selectedFixture = null;
    // Zoomed in, a light outside the view is not drawn: drawn, it would be
    // pinned to the floor's edge, somewhere it is not.
    const shown = mapData.fixtures.filter(inMapView);
    mapOffView = mapData.fixtures.length - shown.length;
    // A selected light that shares a spot is lifted out of its pile.
    const groups = clusterFixtures(shown, radius);
    for (const group of groups) {
      if (group.length > 1) {
        const first = group[0];
        const pile = document.createElement("div");
        const seen = toView(first.x, first.y);
        pile.className = "map-dot cluster" +
          (seen.x > 0.85 ? " edge-right" : seen.x < 0.15 ? " edge-left" : "");
        placeMapDot(pile, first.x, first.y);
        pile.dataset.cluster = group.map((f) => f.id).join("|");
        if (openCluster && openCluster.join("|") === pile.dataset.cluster) {
          pile.classList.add("open");
        }
        const count = document.createElement("span");
        count.className = "dot-glyph";
        count.textContent = String(group.length);
        const label = document.createElement("span");
        label.className = "dot-name";
        pileName(group, label);
        pile.appendChild(count);
        pile.appendChild(label);
        floor.appendChild(pile);
      }
    }
    for (const fixture of groups.filter((g) => g.length === 1).map((g) => g[0])) {
      const dot = document.createElement("div");
      // The name hangs under the dot and is wider than it. Near an edge it
      // would hang off the floor, which clips — so at the edges it hangs
      // inward instead. A clipped name is a name nobody can read.
      const seen = toView(fixture.x, fixture.y);
      const edge = seen.x > 0.85 ? " edge-right"
        : seen.x < 0.15 ? " edge-left" : "";
      dot.className = "map-dot" + edge +
        (fixture.reachable === false ? " unreachable" : "") +
        (fixture.id === selectedFixture ? " selected" : "");
      const piled = fixture.id === selectedFixture && groups.some(
        (g) => g.length > 1 && pxApart(g[0], fixture, floor) < radius);
      placeMapDot(dot, fixture.x, fixture.y);
      if (piled) dot.style.transform = "translate(0, -52px)";
      dot.dataset.id = fixture.id;
      const glyph = document.createElement("span");
      glyph.className = "dot-glyph";
      glyph.textContent = ROLE_GLYPH[fixture.role] || "?";
      // The name rides ON the map, not in a tooltip: a tooltip is nothing
      // at all on the device most likely to be doing the dragging.
      const name = document.createElement("span");
      name.className = "dot-name";
      name.textContent = fixture.label;
      name.dataset.full = fixture.label;
      const short = shortName(fixture, mapData.fixtures);
      name.dataset.short = short.short;
      name.dataset.family = short.family;
      dot.appendChild(glyph);
      dot.appendChild(name);
      floor.appendChild(dot);
    }
    // The list first: it is what makes the page long enough to change the
    // floor's width (a scrollbar), and names placed before that were
    // measured against dots that then moved, so a name sat on another dot.
    renderMapList();
    mapNamesHidden = placeLabels(floor);
    mapDrawnWidth = floor.clientWidth;
    renderSelection();
  }
  let mapDrawnWidth = 0;
  // Anything else that changes the floor's width redraws it, for the
  // same reason: piles and names are measured in pixels as drawn.
  if (window.ResizeObserver) {
    new ResizeObserver(() => {
      const floor = $("mapFloor");
      if (floor.clientWidth && mapDrawnWidth &&
          floor.clientWidth !== mapDrawnWidth && mapData.fixtures.length) {
        renderMap();
      }
    }).observe($("mapFloor"));
  }

  window.addEventListener("resize", () => {
    if ($("pane-map").classList.contains("active") && mapData.fixtures.length) {
      renderMap();
    }
  });

  // Where a light is, in words: its zone, whether it has been put where it
  // is in the room, and whether it answers. The id is the store's key, not
  // something a person reads.
  function fixturePlace(fixture) {
    const bits = [fixture.zone ? "Zone: " + fixture.zone : "No zone"];
    if (!isPlaced(fixture)) bits.push("not placed yet");
    if (fixture.reachable === false) bits.push("not answering");
    return bits.join(" · ");
  }

  // "Add every discovered bulb" puts each new light on the exact middle of
  // the floor (`light_map.merge_lifx`), and a drag never lands a light on
  // exactly 0.5, 0.5 — so a light still there is one nobody has placed.
  function isPlaced(fixture) {
    return !(fixture.x === 0.5 && fixture.y === 0.5);
  }

  // Every light, grouped by zone, with the lights nobody has placed yet
  // first in each group and a search once the list is long. Each row
  // carries its zone picker; the role picker and Remove live on the
  // selection above the map (tap a row to get there).
  const MAP_SEARCH_FROM = 9;
  function renderMapList() {
    const list = $("mapList");
    const search = $("mapSearch");
    const fixtures = mapData.fixtures;
    const unplaced = fixtures.filter((f) => !isPlaced(f)).length;
    const zoned = fixtures.filter((f) => f.zone).length;
    // One line, and the only place the map's state is said: how many
    // lights are on it, how many are in a zone, and what is left to place.
    // Nothing is said about placing when nothing is left to place ("all
    // placed" beside "14 with no zone" read as a contradiction).
    const verdict = [];
    if (fixtures.length) {
      const n = fixtures.length;
      verdict.push(n + (n === 1 ? " light" : " lights") + " on the map");
      verdict.push(!zoned ? (n === 1 ? "not in a zone yet" : "none in a zone yet")
        : zoned === n ? (n === 1 ? "in a zone" : "all in zones")
          : (n - zoned) + " not in a zone");
      if (unplaced) {
        verdict.push(unplaced + " still to place (the pile in the middle of " +
          "the map)");
      }
    }
    $("mapListSummary").textContent = verdict.join(" · ");
    renderRoleMarks();
    renderZoneSuggestion();
    search.hidden = fixtures.length < MAP_SEARCH_FROM;
    const wanted = search.hidden ? "" : search.value.trim().toLowerCase();
    const shown = fixtures.filter((f) => !wanted ||
      String(f.label).toLowerCase().includes(wanted) ||
      String(f.zone || "").toLowerCase().includes(wanted));
    const groups = new Map();
    for (const fixture of shown) {
      const key = fixture.zone || "";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(fixture);
    }
    const order = Array.from(groups.keys()).sort((x, y) =>
      (x === "") - (y === "") || byNaturalName(x, y));
    list.innerHTML = "";
    if (!shown.length && fixtures.length) {
      const none = document.createElement("p");
      none.className = "muted";
      none.textContent = "No light or zone matches \u201c" + search.value.trim() + "\u201d.";
      list.appendChild(none);
    }
    for (const key of order) {
      const members = groups.get(key).slice().sort((x, y) =>
        isPlaced(x) - isPlaced(y) || byNaturalName(x.label, y.label));
      // One group is the whole list, and the line above already counts it.
      if (order.length > 1) {
        const head = document.createElement("h4");
        head.className = "map-zone-head";
        head.textContent = (key || "No zone") + " · " + members.length;
        list.appendChild(head);
      }
      // A row is the light's name, its role (with the mark it has on the
      // map), and its zone as a picker on the row itself, so "these four
      // are the kitchen" is four picks down the list. A tap anywhere else
      // on the row picks the light out on the map above (the list's intro
      // says so), where its role, its place and Remove are.
      for (const fixture of members) {
        const row = document.createElement("div");
        row.className = "row slim map-row" +
          (fixture.id === selectedFixture ? " selected" : "");
        row.dataset.id = fixture.id;
        row.title = "Show " + fixture.label + " on the map";
        row.innerHTML = '<div class="row-main"><strong></strong>' +
          '<span class="muted small"></span></div>';
        row.querySelector("strong").textContent = fixture.label;
        const bits = [((ROLE_GLYPH[fixture.role] || "") + " " + fixture.role).trim()];
        if (!isPlaced(fixture)) bits.push("not placed yet");
        if (fixture.reachable === false) bits.push("not answering");
        row.querySelector(".muted").textContent = bits.join(" · ");
        row.appendChild(zoneSelect(fixture));
        const go = document.createElement("span");
        go.className = "map-row-go muted";
        go.setAttribute("aria-hidden", "true");
        go.textContent = "›";
        row.appendChild(go);
        list.appendChild(row);
      }
    }
  }

  // A row's zone, set from the row: the zones the map has, no zone, or a
  // new one, which is typed on the selection bar above the map (the first
  // light of a zone has to be able to invent its name).
  const NEW_ZONE = "\u0000new";
  function zoneSelect(fixture) {
    const pick = document.createElement("select");
    pick.className = "map-row-zone";
    pick.setAttribute("aria-label", "Zone for " + fixture.label);
    const add = (value, text) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = text;
      option.selected = value === (fixture.zone || "");
      pick.appendChild(option);
    };
    add("", "No zone");
    const zones = new Set(mapData.zones || []);
    if (fixture.zone) zones.add(fixture.zone);
    for (const zone of Array.from(zones).sort()) add(zone, "Zone: " + zone);
    add(NEW_ZONE, "New zone…");
    pick.addEventListener("change", () => {
      if (pick.value === NEW_ZONE) {
        openCluster = null;
        selectedFixture = fixture.id;
        renderMap();
        $("mapSelection").scrollIntoView({ block: "start" });
        const typed = $("mapSelection").querySelector(".zone-pick");
        if (typed) typed.focus();
        return;
      }
      fixture.zone = pick.value;
      saveFixture(fixture);
    });
    return pick;
  }

  // The marks on the map, said in the "What are roles and zones?" help,
  // from the same table the dots are drawn from.
  function renderRoleMarks() {
    const roles = (mapData.roles && mapData.roles.length) ? mapData.roles
      : Object.keys(ROLE_GLYPH);
    $("mapRoleMarks").textContent = "On the map, each light's mark is its " +
      "role: " + roles.map((role) =>
        ((ROLE_GLYPH[role] || "") + " " + role).trim()).join(", ") + ".";
  }

  $("mapSearch").addEventListener("input", renderMapList);

  // Zones read off the names. A house that names its lights "Kitchen 1",
  // "Kitchen pendant", "Lounge 3" has already said which room each is in;
  // asking for the same word again on forty lights is what left every
  // light on "No zone". Decided from the structure of the names, never a
  // list of room words: the names are split into words, any words that
  // EVERY light's name starts with are skipped (a brand or a house name
  // that tells no two lights apart), and the next word is the zone when at
  // least two lights without a zone share it, or when a zone of that name
  // already exists. A word that is only digits is a number, not a room.
  // Only lights with no zone are offered a zone; nothing is saved until
  // the suggestion is accepted.
  const ZONE_NAME = /^[A-Za-z0-9 _-]{1,32}$/;
  function suggestZones(fixtures, zones, areas) {
    areas = areas || {};
    const words = (label) => String(label || "").split(/[^\p{L}\p{N}]+/u)
      .filter(Boolean);
    const named = fixtures.map((f) => words(f.label));
    let shared = 0;
    if (named.length > 1) {
      while (named.every((w) => w.length > shared + 1 &&
        w[shared].toLowerCase() === named[0][shared].toLowerCase())) shared += 1;
    }
    const existing = new Map((zones || []).map((z) => [z.toLowerCase(), z]));
    const groups = new Map();
    // The word every unzoned bulb's name starts with ("Light 1", "Light 2",
    // a default label) says which bulb, not which room. A numbered word
    // that only SOME lights carry ("Kitchen 1, Kitchen 2, Lounge 1") splits
    // the set into groups and is a room.
    const bulbs = fixtures.map((f, i) => ({ f, w: named[i] }))
      .filter((x) => !x.f.zone && x.f.kind !== "ha");
    const series = (word) => bulbs.length > 1 && bulbs.every(({ w }) =>
      String(w[shared] || "").toLowerCase() === word.toLowerCase() &&
      w.length === shared + 2 && /^\p{N}+$/u.test(w[shared + 1]));
    fixtures.forEach((fixture, index) => {
      if (fixture.zone) return;
      // The room Home Assistant already has for the light wins over a
      // word in its name.
      const area = String(areas[fixture.id] || "").trim();
      if (area && ZONE_NAME.test(area)) {
        const key = area.toLowerCase();
        if (!groups.has(key)) {
          groups.set(key, { zone: existing.get(key) || area, lights: [], area: true });
        }
        groups.get(key).lights.push(fixture);
        return;
      }
      // A number run onto the word ("Lounge2") is the light's number, not
      // part of the room.
      const word = String(named[index][shared] || "")
        .replace(/^(\p{L}[\p{L}\p{N}]*?\p{L})\p{N}+$/u, "$1");
      if (!word || /^\p{N}+$/u.test(word) || !ZONE_NAME.test(word) ||
          series(word)) return;
      const key = word.toLowerCase();
      if (!groups.has(key)) {
        groups.set(key, { zone: existing.get(key) || word, lights: [] });
      }
      groups.get(key).lights.push(fixture);
    });
    return Array.from(groups.entries())
      // A word on every light in the house (all of them still named the
      // same thing) is not a room: it would put the house in one zone.
      .filter(([key, g]) => g.area || existing.has(key) ||
        (g.lights.length > 1 && g.lights.length < fixtures.length))
      .map(([, g]) => g)
      .sort((x, y) => x.zone.localeCompare(y.zone));
  }

  let zonePreview = false;
  function renderZoneSuggestion() {
    const box = $("mapSuggest");
    const offer = suggestZones(mapData.fixtures, mapData.zones, mapAreas);
    // How many lights have a zone is said once, on Every light's line.
    // This box is only the way out: shown when the rooms or names say
    // where some lights are, never a second telling of the count.
    box.innerHTML = "";
    box.hidden = !offer.length;
    if (!offer.length) {
      zonePreview = false;
      return;
    }
    if (!zonePreview) {
      const nudge = document.createElement("p");
      nudge.className = "small";
      nudge.textContent = "A zone lets an effect light one room. " +
        (offer.some((g) => g.area) ? "Home Assistant's rooms and the " +
          "lights' names" : "The lights' names") + " say where some of " +
        "them are.";
      box.appendChild(nudge);
      const ask = document.createElement("button");
      ask.className = "btn";
      ask.type = "button";
      ask.textContent = offer.some((g) => g.area)
        ? "Suggest zones from rooms and names" : "Suggest zones from names";
      ask.addEventListener("click", () => {
        zonePreview = true;
        renderZoneSuggestion();
      });
      box.appendChild(ask);
      return;
    }
    const lead = document.createElement("p");
    lead.className = "small";
    const count = offer.reduce((n, g) => n + g.lights.length, 0);
    lead.textContent = (offer.some((g) => g.area)
      ? "From their rooms and names, " : "From their names, ") + count +
      (count === 1 ? " light" : " lights") + " could go in " + offer.length +
      (offer.length === 1 ? " zone" : " zones") + ". Nothing changes " +
      "until you press Use these zones.";
    box.appendChild(lead);
    const list = document.createElement("ul");
    list.className = "map-suggest-list";
    for (const group of offer) {
      const item = document.createElement("li");
      const zone = document.createElement("strong");
      zone.textContent = group.zone;
      const who = document.createElement("span");
      who.className = "muted small";
      who.textContent = " · " + group.lights.map((f) => f.label).join(", ");
      item.append(zone, who);
      list.appendChild(item);
    }
    box.appendChild(list);
    const actions = document.createElement("div");
    actions.className = "demo-controls";
    const apply = document.createElement("button");
    apply.className = "btn primary";
    apply.type = "button";
    apply.textContent = "Use these zones";
    const cancel = document.createElement("button");
    cancel.className = "btn";
    cancel.type = "button";
    cancel.textContent = "Not now";
    cancel.addEventListener("click", () => {
      zonePreview = false;
      renderZoneSuggestion();
    });
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      cancel.disabled = true;
      let saved = 0;
      try {
        for (const group of offer) {
          for (const fixture of group.lights) {
            await post("api/map/fixture", { ...fixture, zone: group.zone });
            saved += 1;
          }
        }
        $("mapStatus").textContent = saved + (saved === 1 ? " light" : " lights") +
          " given a zone.";
      } catch (error) {
        $("mapStatus").textContent = "Stopped after " + saved + ": " + error.message;
      }
      zonePreview = false;
      loadMap();
    });
    actions.append(apply, cancel);
    box.appendChild(actions);
  }

  // Remove is one slip from the zone field on the selection bar, so the
  // first press only asks: the button says what a second press does, and
  // goes back to itself if nobody presses again.
  function armRemove(button) {
    if (button.dataset.armed) return true;
    const was = button.textContent;
    button.dataset.armed = "1";
    button.textContent = "Tap again to remove";
    setTimeout(() => {
      if (!button.isConnected) return;
      delete button.dataset.armed;
      button.textContent = was;
    }, 4000);
    return false;
  }

  async function removeFixture(id) {
    try {
      await api("api/map/fixture/" + encodeURIComponent(id),
                { method: "DELETE" });
      if (selectedFixture === id) selectedFixture = null;
      loadMap();
    } catch (error) {
      $("mapStatus").textContent = "could not remove it: " + error.message;
    }
  }

  let mapAreas = {};
  let mapAreasAsked = false;
  async function loadMap() {
    try {
      mapData = await api("api/map");
      renderMap();
      // Home Assistant's own rooms for the lights with no zone, asked only
      // when there is something to suggest them for.
      if (mapData.fixtures.some((f) => !f.zone) && !mapAreasAsked) {
        mapAreasAsked = true;
        api("api/map/areas").then((answer) => {
          mapAreas = answer.areas || {};
          if (Object.keys(mapAreas).length) renderMapList();
        }).catch(() => {});
      }
    } catch (error) {
      $("mapStatus").textContent = "failed: " + error.message;
    }
  }

  function saveFixture(fixture) {
    return post("api/map/fixture", fixture).then(loadMap)
      .catch((error) => { $("mapStatus").textContent = error.message; });
  }

  // Dragging dots around the floor — and selecting one, which is the same
  // gesture until it moves. A press that never travels is a tap: it selects
  // and saves nothing, so tapping a light to see what it is cannot nudge it
  // half a pixel and rewrite the map.
  (function () {
    const MOVED_PX = 4;
    let dragging = null;
    let startedAt = null;
    let travelled = false;
    const floor = $("mapFloor");

    function positionIn(event) {
      const rect = floor.getBoundingClientRect();
      const at = fromView(
        Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
        Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)));
      return { x: Math.min(1, Math.max(0, at.x)), y: Math.min(1, Math.max(0, at.y)) };
    }

    // A pile is tapped, not dragged: it is several lights, and the tap
    // lists them. It opens on `click`, not on `pointerdown`: the list
    // appears on the bar ABOVE the floor and pushes the floor down, so a
    // list drawn on pointerdown put one of its own buttons under the finger
    // before the tap ended, and the tap's click chose that light. On a
    // phone tapping "2 lights" selected one of them, never showed both.
    floor.addEventListener("click", (event) => {
      const dot = event.target.closest(".map-dot");
      if (!dot || !dot.dataset.cluster) return;
      openCluster = dot.dataset.cluster.split("|");
      selectedFixture = null;
      renderMap();
      $("mapSelection").scrollIntoView({ block: "nearest" });
    });
    // Zoomed in, a drag on the empty floor moves the view, redrawn at most
    // once a frame.
    let panning = null;
    let panFrame = 0;
    floor.addEventListener("pointerdown", (event) => {
      const dot = event.target.closest(".map-dot");
      if (!dot && mapZoom > 1 && mapPan) {
        panning = { x: event.clientX, y: event.clientY, from: { ...mapPan } };
        floor.setPointerCapture(event.pointerId);
        return;
      }
      if (!dot || dot.dataset.cluster) return;
      openCluster = null;
      dragging = dot;
      startedAt = { x: event.clientX, y: event.clientY };
      travelled = false;
      selectFixture(dot.dataset.id);
      dot.setPointerCapture(event.pointerId);
    });
    floor.addEventListener("pointermove", (event) => {
      if (panning) {
        const rect = floor.getBoundingClientRect();
        mapPan = {
          x: panning.from.x - (event.clientX - panning.x) / rect.width * mapView.sx,
          y: panning.from.y - (event.clientY - panning.y) / rect.height * mapView.sy,
        };
        if (!panFrame) {
          panFrame = requestAnimationFrame(() => { panFrame = 0; renderMap(); });
        }
        return;
      }
      if (!dragging) return;
      if (Math.abs(event.clientX - startedAt.x) > MOVED_PX ||
          Math.abs(event.clientY - startedAt.y) > MOVED_PX) {
        travelled = true;
      }
      if (!travelled) return;
      const at = positionIn(event);
      dragging.style.transform = "";
      placeMapDot(dragging, at.x, at.y);
    });
    const endPan = () => { panning = null; };
    floor.addEventListener("pointercancel", endPan);
    floor.addEventListener("pointerup", (event) => {
      if (panning) { endPan(); return; }
      if (!dragging) return;
      const fixture = fixtureById(dragging.dataset.id);
      const moved = travelled;
      dragging = null;
      travelled = false;
      if (!fixture || !moved) return;
      const at = positionIn(event);
      fixture.x = at.x;
      fixture.y = at.y;
      saveFixture(fixture);
    });
  })();

  // Selecting from the list selects on the map, because they are one thing
  // seen twice — a list disconnected from the picture is what made removing
  // the right light a guess.
  $("mapList").addEventListener("click", (event) => {
    if (event.target.closest("button, select")) return;
    const row = event.target.closest(".row");
    if (row) {
      // Redrawn, not just re-marked: a light picked from the list may be
      // one that was in a pile, and it has to come out of it.
      openCluster = null;
      selectedFixture = row.dataset.id;
      const picked = fixtureById(selectedFixture);
      if (picked && mapZoom > 1) mapPan = { x: picked.x, y: picked.y };
      renderMap();
      // The light's controls (zone, Remove) are on the bar above the map,
      // which on a long list is far off screen from the row just tapped.
      $("mapSelection").scrollIntoView({ block: "start" });
    }
  });


  $("btnAddAux").addEventListener("click", async () => {
    const form = $("auxForm");
    form.hidden = !form.hidden;
    if (form.hidden) return;
    const select = $("auxEntity");
    select.innerHTML = "<option value=''>loading…</option>";
    try {
      const [switches, lights] = await Promise.all([
        api("api/ha/entities?domain=switch"),
        api("api/ha/entities?domain=light"),
      ]);
      select.innerHTML = "<option value=''>— switch/light entity —</option>";
      for (const entity of [].concat(switches.entities || [],
                                     lights.entities || [])) {
        const option = document.createElement("option");
        option.value = entity.entity_id;
        option.textContent = entity.name + " (" + entity.entity_id + ")";
        select.appendChild(option);
      }
    } catch (error) {
      select.innerHTML = "<option value=''>failed</option>";
    }
  });

  $("btnAuxSave").addEventListener("click", () => {
    const entityId = $("auxEntity").value;
    if (!entityId) return;
    saveFixture({
      kind: "ha", entity_id: entityId, role: $("auxRole").value,
      label: entityId.split(".")[1], x: 0.5, y: 0.9,
    });
  });

  // Load the map when its tab first opens.
  tabs.addEventListener("click", (event) => {
    const button = event.target.closest(".tab[data-tab]");
    if (button && button.dataset.tab === "map") loadMap();
    if (button && button.dataset.tab === "shows") loadShows();
  });

  // ------------------------------------------------------------------
  // Shows
  // ------------------------------------------------------------------
  async function loadShows() {
    const list = $("showList");
    try {
      const [lib, profiles] = await Promise.all([
        api("api/library"), api("api/calibrate/profiles"),
      ]);
      // The same default as Party (the best calibrated speaker, which
      // the server picks when none is named), or the speaker this browser
      // last played a show on.
      const playerSelect = $("showPlayer");
      fillPlayerSelect(
        playerSelect, profiles,
        playerSelect.value || showPlayerLastUsed(), false, true);
      const tracks = (lib.tracks || []).filter((t) => t.analyzed);
      if (!tracks.length) {
        list.innerHTML = '<p class="muted">No analyzed tracks — Library first.</p>';
        return;
      }
      list.innerHTML = "";
      const copies = findCopies(tracks);
      showsCount = countSongs(lib.tracks || []);
      const clips = showsCount.clips;
      showsTracks = tracks;
      $("showSummary").textContent = summarizeShows(tracks, showsCount);
      for (const track of songsThenClips(tracks, clips)) {
        if (clips.has(track.hash) && !list.querySelector(".list-group-head")) {
          list.appendChild(clipHeading(clips.size, clips.size < tracks.length));
        }
        const row = document.createElement("div");
        row.className = "row slim";
        row.classList.toggle("selected", track.hash === scriptTrack);
        row.dataset.hash = track.hash;
        const show = track.show;
        row.dataset.played = show && show.last_played ? show.last_played : "";
        // The commonest action stays on the row — play the show if there
        // is one, build it if not — and the rest sit behind one menu.
        // The name is what a tap opens, so it is the part drawn as a link;
        // the note under it is a plain secondary line, as on Party.
        row.innerHTML = '<div class="row-main"><strong class="row-open"></strong>' +
          '<span class="rtt row-note muted"></span></div>' +
          '<div class="row-actions">' +
          (show ? '<button class="btn" data-act="play">▶ Play</button>'
                : '<button class="btn" data-act="compile">Build show</button>') +
          moreToggle("More actions") + "</div>" +
          '<div class="more-menu" hidden>' +
          (show ? '<button class="btn" data-act="compile">Rebuild show</button>'
                : "") +
          '<button class="btn" data-act="claude">✨ Ask Claude to write it</button>' +
          '<button class="btn" data-act="sync" title="Beat pulses ' +
          'and drop flashes, no choreography — proves sync and drop ' +
          'detection">🧪 Test beats and drops</button>' +
          "</div>";
        row.querySelector("strong").textContent = displayName(track);
        // The row says only what sets it apart: the line above the list
        // already says how many are ready, and "Ready · never played" on
        // twenty-three rows was the same words twenty-three times (#1290).
        const note = [show ? describeShow(show) : "No show yet"];
        if (copies.has(track.hash)) {
          note.push(copyNote(track, copies.get(track.hash), lib.folders));
        }
        row.querySelector(".rtt").textContent = note.filter(Boolean).join(" · ");
        if (show) {
          const facts = document.createElement("p");
          facts.className = "muted menu-info";
          facts.textContent = describeBuild(show);
          row.querySelector(".more-menu").prepend(facts);
        }
        // Nothing to play on until a speaker is picked: the button is
        // off, and the banner above the list says why (`playBlocked`).
        for (const play of row.querySelectorAll(
          '[data-act="play"], [data-act="sync"]')) {
          play.disabled = !speakerChosen(playerSelect);
        }
        list.appendChild(row);
      }
      foldShows();
    } catch (error) {
      list.innerHTML = '<p class="muted">failed: ' + error.message + "</p>";
    }
  }

  // A convenience only: the speaker this browser last played a show on.
  const SHOW_PLAYER_KEY = "bright.showPlayer";
  function showPlayerLastUsed() {
    try { return localStorage.getItem(SHOW_PLAYER_KEY) || ""; }
    catch (error) { return ""; }
  }
  function showPlayerRemember(player) {
    try { localStorage.setItem(SHOW_PLAYER_KEY, player || ""); }
    catch (error) { /* the next visit starts from the best speaker */ }
  }

  // The list's verdict, once, above it: how many songs have a show and
  // whether any has been played. Songs and short clips are `countSongs`,
  // the Library's own count, so this tab and the Library never give two
  // different song counts; a song not analyzed yet is listed only there
  // and is said so here, and the clips listed last are said not counted.
  function summarizeShows(tracks, count) {
    const all = count.songs;
    const built = tracks.filter((t) => !count.clips.has(t.hash) && t.show).length;
    const played = tracks.filter((t) => t.show && t.show.last_played).length;
    const bits = [built === all
      ? (built === 1 ? "1 song, its show ready"
        : "All " + built + " songs have a show ready")
      : built + " of " + plural(all, "song has", "songs have") + " a show ready"];
    if (count.waiting) bits.push(waitingWords(count));
    if (count.clips.size) {
      bits.push("not counting the " +
        plural(count.clips.size, "short clip", "short clips") + " listed last");
    }
    if (built) bits.push(played ? played + " played so far" : "none played yet");
    return bits.join(" · ");
  }

  // The first few songs, then one button for the rest: twenty-three rows
  // put the show editor a phone's three screens down. The open song is
  // always shown.
  const SHOWS_PAGE = 8;
  let showsAll = false;
  let showsCount = null;   // countSongs of the list as last loaded
  let showsTracks = [];    // the analyzed tracks in it
  function foldShows() {
    const rows = Array.from($("showList").querySelectorAll(".row"));
    let hidden = 0;
    rows.forEach((row, index) => {
      const later = !showsAll && index >= SHOWS_PAGE &&
        !row.classList.contains("selected");
      row.hidden = later;
      if (later) hidden += 1;
    });
    const more = $("showMore");
    syncGroupHeads($("showList"), (row) => !row.hidden);
    more.hidden = hidden === 0 && !(showsAll && rows.length > SHOWS_PAGE);
    more.textContent = showsAll ? "Show fewer"
      : "Show all " + (showsCount && showsCount.clips.size
        ? plural(rows.length - showsCount.clips.size, "song", "songs") +
          " and " + plural(showsCount.clips.size, "clip", "clips")
        : plural(rows.length, "song", "songs"));
  }
  $("showMore").addEventListener("click", () => {
    showsAll = !showsAll;
    foldShows();
  });

  // A built show in plain words: when it last played. "Ready" is said once
  // above the list, and the age of the build says nothing a person acts on
  // (every show made in one sitting has the same one), so it lives behind
  // the menu.
  function describeShow(show) {
    return show && show.last_played ? "played " + ago(show.last_played) : "";
  }

  // The build details, for the ⋯ menu: who wrote it, how big, how old.
  // Parts that are not known are left out, never printed as "null".
  function describeBuild(show) {
    const who = show.tier === "claude" ? "Written by Claude"
      : show.tier === "edited" ? "Edited by hand"
      : show.tier === "algorithmic" ? "Written by BRight" : "Built";
    const built = ago(show.compiled_at);
    return [who, show.cues ? show.cues + " cues" : "",
            built ? "built " + built : ""].filter(Boolean).join(" · ");
  }

  // Who wrote this show, in a sentence.
  //
  // A show tagged `algorithmic` with nothing beside it is indistinguishable
  // from one nobody asked Claude for — which is how a fortnight of silent
  // fallbacks went unnoticed on a real install. The distinction that
  // matters is not "which tier" but "did the one you asked for actually
  // run", so a fallback always carries its reason.
  function describeDirector(report) {
    if (!report) return "";
    if (report.used === "claude") {
      return "written by Claude" +
        (report.seconds ? " in " + report.seconds + "s" : "");
    }
    if (report.fell_back) {
      return "Claude was asked and could not: " + report.reason +
        " — the algorithmic director wrote this one instead";
    }
    if (report.asked !== "algorithmic" && report.reason) {
      return "algorithmic — " + report.reason;
    }
    return "written by the algorithmic director";
  }

  $("btnShowsRefresh").addEventListener("click", loadShows);

  // "It still fails" is not a diagnosis, and until this button existed
  // there was no way to get one: the Claude director is a file handed to
  // another add-on, run by a shell listener, through a CLI with its own
  // login. Every layer answered "fine" about the part it could see. This
  // walks the links and names the first one that is broken.
  $("btnDirectorCheck").addEventListener("click", async () => {
    const status = $("showStatus");
    const button = $("btnDirectorCheck");
    button.disabled = true;
    status.textContent = "Checking the link to Claude…";
    try {
      const result = await claudeJob("api/director/check", {}, (seconds) => {
        status.textContent = "Checking the link to Claude — " + seconds + "s…";
      });
      const lines = (result.steps || []).map(
        (s) => (s.ok ? "✓ " : "✕ ") + s.step + ": " + s.detail);
      if (result.ok && result.note) lines.push(result.note);
      status.textContent = lines.join("  |  ");
    } catch (error) {
      status.textContent = "Could not run the check: " + error.message;
    } finally {
      button.disabled = false;
    }
  });

  $("showList").addEventListener("click", (event) => {
    // Anywhere but the buttons opens that track's show file. The list and
    // the editor are one thing seen twice, the same way the light map and
    // its rows are.
    if (event.target.closest("button, summary, details, .more-menu")) return;
    const row = event.target.closest(".row");
    if (row) {
      for (const other of $("showList").querySelectorAll(".row")) {
        other.classList.toggle("selected", other === row);
      }
      openScript(row.dataset.hash, row.querySelector("strong").textContent);
      // The editor is below the whole list, so opening it without going
      // there looked like the tap did nothing (#1290).
      $("showEditor").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  // A ⋯ menu closes when you tap anywhere outside it.
  document.addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-more]");
    const keep = toggle ? toggle.closest(".row") : null;
    for (const menu of document.querySelectorAll(".more-menu:not([hidden])")) {
      if (menu.closest(".row") !== keep) closeMoreMenus(menu.closest(".row"));
    }
    if (toggle) {
      const menu = keep.querySelector(".more-menu");
      const open = menu.hidden;
      menu.hidden = !open;
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    }
  });

  $("showList").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const row = button.closest(".row");
    const out = row.querySelector(".rtt");
    const status = $("showStatus");
    button.disabled = true;
    closeMoreMenus();
    try {
      if (button.dataset.act === "compile" ||
          button.dataset.act === "claude") {
        const wantsClaude = button.dataset.act === "claude";
        out.textContent = wantsClaude
          // Named, and with the wait declared: a Claude show is one long
          // considered answer and can take minutes. A spinner that says
          // nothing about how long is a spinner people press twice.
          ? "asking Claude to write this show — this can take a minute or two…"
          : "compiling…";
        const result = await claudeJob("api/show/compile", {
          track_hash: row.dataset.hash,
          director: wantsClaude ? "claude" : undefined,
          // Only on a Claude compile: the algorithmic director has no
          // use for it, and sending it there would put a word in the
          // version note about a run that never read it.
          vibe: wantsClaude ? ($("showVibe").value || undefined) : undefined,
        }, (seconds) => {
          if (wantsClaude) {
            out.textContent = "asking Claude to write this show — " +
              seconds + "s so far, this can take a minute or two…";
          }
        });
        const who = describeDirector(result.director);
        out.textContent = (result.director && result.director.fell_back && who)
          ? who
          : describeShow({ last_played: Number(row.dataset.played) || 0 }) ||
            "Show ready";
        // The song has a show now, so its button plays it and building
        // again moves to the menu. Only this row: another song's show may
        // still be being written.
        const build = row.querySelector('.row-actions [data-act="compile"]');
        if (build) {
          const again = build.cloneNode();
          again.textContent = "Rebuild show";
          again.disabled = false;
          row.querySelector(".more-menu").prepend(again);
          build.dataset.act = "play";
          build.textContent = "▶ Play";
          build.disabled = !speakerChosen($("showPlayer"));
          const song = showsTracks.find((t) => t.hash === row.dataset.hash);
          if (song && !song.show) song.show = {};
          $("showSummary").textContent = summarizeShows(showsTracks, showsCount);
        }
        openScript(row.dataset.hash, row.querySelector("strong").textContent);
      } else if (button.dataset.act === "play"
                 || button.dataset.act === "sync") {
        // Empty is "the best calibrated speaker", which the server picks.
        if (!speakerChosen($("showPlayer"))) {
          status.textContent = "Choose a speaker first.";
          $("showPlayer").focus();
          return;
        }
        const player = $("showPlayer").value;
        showPlayerRemember(player);
        const route = button.dataset.act === "sync"
          ? "api/show/metronome" : "api/show/start_show";
        const result = await post(route, {
          track_hash: row.dataset.hash, media_player: player || undefined,
        });
        status.textContent = "Playing (" + result.cues + " cues, anchored " +
          Math.round(result.offset_ms) + "ms after play).";
        pollRunState();
      }
    } catch (error) {
      out.textContent = "failed: " + error.message;
    } finally {
      button.disabled = button.dataset.act === "play" &&
        !speakerChosen($("showPlayer"));
    }
  });

  $("btnShowStop").addEventListener("click", async () => {
    try {
      const stopped = await post("api/show/stop_show", {});
      pollRunState();
      $("showStatus").textContent = "Stopped; lights restored.";
      if (stopped.scene) {
        $("showStatus").textContent =
          "Stopped; " + stopped.scene + " called.";
      }
    } catch (error) {
      $("showStatus").textContent = "stop failed: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // Party
  // ------------------------------------------------------------------
  async function loadPartyPlayers() {
    try {
      const profiles = await api("api/calibrate/profiles");
      const select = $("partyPlayer");
      // Keep the chosen speaker across a reload — this runs on every
      // visit to the tab, and losing the pick meant the party quietly
      // fell back to whichever player calibrated best, in another room.
      fillPlayerSelect(select, profiles, select.value, false, true);
    } catch (error) {
      $("partyStatus").textContent = "failed: " + error.message;
    }
  }

  $("btnPartyStart").addEventListener("click", async () => {
    const status = $("partyStatus");
    if (!speakerChosen($("partyPlayer"))) {
      status.textContent = "Choose a speaker first.";
      $("partyPlayer").focus();
      return;
    }
    try {
      // What is on screen IS the party. There is no saved-versus-ad-hoc
      // mode any more: a saved party was only ever a NAME on this set of
      // choices, and having two ways to start the same thing is how a
      // field on one of them (the vibe box) could change a show without
      // anybody being told.
      const result = await post("api/show/party_mode", {
        media_player: $("partyPlayer").value || undefined,
        end_scene: $("partyScene").value || undefined,
        shuffle: $("partyShuffle").checked,
        fixtures: partyLights.slice(),
        tracks: partySet.length ? partySet.slice() : partyEverything(),
        versions: partyPinsFor(partySet.length ? partySet : partySongs),
      });
      status.textContent = "Party on: " + result.queue +
        " tracks queued, anchored " + Math.round(result.offset_ms) +
        "ms after each play." +
        ((result.skipped_tracks || []).length
          ? " Skipped (no longer analyzed): " +
            result.skipped_tracks.join(", ") + " — re-analyze from the " +
            "Library tab."
          : "");
      pollRunState();
    } catch (error) {
      status.textContent = "failed: " + error.message;
    }
  });

  $("btnPartyStop").addEventListener("click", async () => {
    try {
      const stopped = await post("api/show/stop_show", {});
      pollRunState();
      $("partyStatus").textContent = "Party over; lights restored.";
      if (stopped.scene) {
        $("partyStatus").textContent =
          "Stopped; " + stopped.scene + " called.";
      }
    } catch (error) {
      $("partyStatus").textContent = "stop failed: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // Lab: sync proof (metronome show)
  // ------------------------------------------------------------------
  // How many bulbs the beat test will actually drive, said out loud
  // beside the buttons that change it.
  function syncCount() {
    const all = Array.from(
      $("syncBulbs").querySelectorAll("input[data-serial]"));
    const on = all.filter((input) => input.checked).length;
    $("syncCount").textContent = all.length
      ? on + " of " + all.length + " selected"
      : "no bulbs discovered yet — press Discover bulbs above";
    countBulbGroups($("syncBulbs"));
    syncReady();
  }

  // Start is on only once there is something to start: a track, a speaker
  // and at least one ticked bulb. The line under it names what is still
  // missing, so an off button is never a puzzle.
  function syncReady() {
    const missing = [];
    if (!$("syncTrack").value) missing.push("a track");
    const player = $("syncPlayer");
    // A speaker that cannot be picked is explained in the banner above.
    if (!player.value && $("syncBlocked").hidden) missing.push("a speaker");
    if (!$("syncBulbs").querySelector("input[data-serial]:checked")) {
      missing.push("at least one bulb");
    }
    $("btnSyncStart").disabled = missing.length > 0 || !player.value;
    const words = missing.length > 1
      ? missing.slice(0, -1).join(", ") + " and " + missing[missing.length - 1]
      : missing[0];
    $("syncHint").textContent = missing.length
      ? "To start, choose " + words + "." : "";
  }
  $("syncTrack").addEventListener("change", syncReady);
  $("syncPlayer").addEventListener("change", () => {
    playBlocked($("syncPlayer"));
    syncReady();
  });

  // The bulbs the last beat test ran on, kept in this browser only: it is
  // a convenience for the next test, never the record of anything, and a
  // browser that cannot store it starts with none ticked.
  const SYNC_LAST_KEY = "bright.syncBulbs";
  function syncLastUsed() {
    try {
      const saved = JSON.parse(localStorage.getItem(SYNC_LAST_KEY) || "[]");
      return new Set(Array.isArray(saved) ? saved : []);
    } catch (error) {
      return new Set();
    }
  }
  function syncRemember(serials) {
    try {
      localStorage.setItem(SYNC_LAST_KEY, JSON.stringify(serials));
    } catch (error) {
      // Nothing to do: the next visit starts with none ticked.
    }
  }

  $("syncBulbs").addEventListener("change", (event) => {
    tickBulbGroup(event);
    syncCount();
  });

  async function loadSyncChoices() {
    try {
      const [lib, profiles, devices, map, found] = await Promise.all([
        api("api/library"),
        api("api/calibrate/profiles"),
        api("api/lifx/devices").catch(() => ({ devices: [] })),
        api("api/map").catch(() => ({ fixtures: [] })),
        api("api/map/candidates").catch(() => ({ candidates: [] })),
      ]);
      const bulbs = $("syncBulbs");
      // Ticks are remembered across a reload of this list, because the
      // list reloads whenever the tab opens or a discovery finishes —
      // and a picker that silently re-ticks the bedroom every time you
      // press Discover is a picker you have to check before every run.
      const was = new Map(
        Array.from(bulbs.querySelectorAll("input[data-serial]"))
          .map((input) => [input.dataset.serial, input.checked]));
      // The first time the list is drawn, it starts from the bulbs this
      // browser last tested with, or from none: every bulb ticked is the
      // whole house pulsing, bedrooms included, from one press of Start.
      const last = was.size ? null : syncLastUsed();
      // The lights on the Light Map first, as one group: they are the
      // ones that play in a show, so they are the test worth running.
      // Every other bulb is under its Home Assistant room, the way Light
      // Map's Add lights lists them, so a tick is a room and never the
      // whole house.
      const onMap = new Map((map.fixtures || [])
        .filter((f) => f.kind === "lifx")
        .map((f) => [f.serial, f.label]));
      const roomOf = new Map((found.candidates || [])
        .map((bulb) => [bulb.serial, bulb.area]));
      const mapped = [];
      const rest = [];
      for (const device of devices.devices || []) {
        const bulb = { serial: device.serial,
          label: onMap.get(device.serial) || device.label || device.serial };
        if (onMap.has(device.serial)) {
          mapped.push(bulb);
        } else {
          rest.push({ ...bulb, area: roomOf.get(device.serial) || "" });
        }
      }
      const groups = (mapped.length
        ? [{ key: "map", name: "Lights on the map", bulbs: mapped }] : [])
        .concat(roomGroups(rest));
      drawBulbGroups(bulbs, groups, (serial) => (was.has(serial)
        ? was.get(serial) : Boolean(last && last.has(serial))), "Every bulb in ");
      syncCount();
      // Same memory as the tick-boxes above, for the same reason: this
      // list reloads on every tab open and every Discover, and a picker
      // that forgets the track you chose because you pressed Discover is
      // a picker you fill in twice.
      const trackSelect = $("syncTrack");
      const hadTrack = trackSelect.value;
      trackSelect.innerHTML = '<option value="">— analyzed track —</option>';
      for (const track of (lib.tracks || []).filter((t) => t.analyzed)) {
        const option = document.createElement("option");
        option.value = track.hash;
        option.textContent = displayName(track);
        option.selected = track.hash === hadTrack;
        trackSelect.appendChild(option);
      }
      const playerSelect = $("syncPlayer");
      fillPlayerSelect(playerSelect, profiles, playerSelect.value, true);
      syncReady();
    } catch (error) {
      $("syncStatus").textContent = "failed: " + error.message;
    }
  }

  $("btnSyncStart").addEventListener("click", async () => {
    const status = $("syncStatus");
    const hash = $("syncTrack").value;
    const player = $("syncPlayer").value;
    // "The picker had nothing to offer" and "I unticked everything" are
    // different answers and only one of them means every bulb. An empty
    // selection used to send no filter at all, so unticking the house ran
    // the test on the house — the exact opposite of the press. Start stays
    // off until a bulb is ticked (`syncReady`), and this refuses too.
    const serials = Array.from(
      $("syncBulbs").querySelectorAll("input[data-serial]:checked"))
      .map((input) => input.dataset.serial);
    if (!hash || !player || !serials.length) {
      syncReady();
      return;
    }
    syncRemember(serials);
    try {
      const result = await post("api/show/metronome", {
        track_hash: hash, media_player: player,
        serials,
      });
      status.textContent = "Running: " + result.cues + " cues, anchored " +
        Math.round(result.offset_ms) + "ms after the play command. " +
        "Watch the pulses against the beat and the flashes against " +
        "the drops.";
      pollRunState();
    } catch (error) {
      status.textContent = "failed: " + error.message;
    }
  });

  $("btnSyncStop").addEventListener("click", async () => {
    try {
      const stopped = await post("api/show/stop_show", {});
      pollRunState();
      $("syncStatus").textContent = "Stopped; lights restored.";
      if (stopped.scene) {
        $("syncStatus").textContent =
          "Stopped; " + stopped.scene + " called.";
      }
    } catch (error) {
      $("syncStatus").textContent = "stop failed: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // Library
  // ------------------------------------------------------------------
  function trackSummary(track) {
    if (!track.analyzed) return "Not analyzed yet";
    const s = track.summary || {};
    // An older analysis is not marked here: the note above the list says
    // once which tracks have one and what analyzing them again adds.
    return (s.duration ? clock(s.duration) + " · " : "") +
      (s.bpm ? Math.round(s.bpm) + " BPM" : "?") +
      " · " + plural(s.sections || 0, "section", "sections") +
      // "0 drops" read as a fact about the song; it is what the detector
      // heard, and a show built on it has no drop moments to check.
      " · " + (s.drops ? plural(s.drops, "drop", "drops")
        : "no drops found, so its show marks none") +
      (s.chords ? " · " + plural(s.chords, "chord change", "chord changes") : "") +
      (s.lyrics ? " · lyrics ✓" : "");
  }

  // Which of the listed folders a track lives in, and where inside it: the
  // longest folder that contains the file, then the way down from there.
  function folderOf(track, folders) {
    let best = null;
    for (const folder of folders) {
      const base = folder.path.replace(/\/$/, "") + "/";
      if (String(track.file).startsWith(base) &&
          (!best || base.length > best.length)) best = base;
    }
    return best;
  }
  function trackPlace(track, folders) {
    const base = folderOf(track, folders);
    const parts = String(track.file).split("/");
    parts.pop();
    if (!base) return parts.pop() || "?";
    const inside = String(track.file).slice(base.length).split("/");
    inside.pop();
    const top = base.split("/").filter(Boolean).pop() || "/";
    return [top].concat(inside).join(" / ");
  }

  // What a song is called on screen: the file's own title tag (with the
  // artist) when it has one, otherwise the file name with its underscores
  // read as spaces. The raw name stays on the row's `title` for anyone who
  // needs to find the file.
  function displayName(track) {
    const s = track.summary || {};
    if (s.title) {
      const artist = s.artist && !s.title.toLowerCase().includes(
        s.artist.toLowerCase()) ? s.artist + " – " : "";
      return artist + s.title;
    }
    return String(track.name).replace(/_+/g, " ").trim() || track.name;
  }

  // A length as a person reads it on a player: 3:41, or 1:02:05.
  function clock(seconds) {
    const total = Math.round(seconds);
    const h = Math.floor(total / 3600);
    const m = Math.floor(total / 60) % 60;
    const s = String(total % 60).padStart(2, "0");
    return h ? h + ":" + String(m).padStart(2, "0") + ":" + s : m + ":" + s;
  }

  // Tracks that are clearly the same song under two files, decided from
  // what the files say about themselves and what the analysis measured.
  // Two tracks are marked when
  //   * their artist and title tags both match (letters and digits only,
  //     any case), or
  //   * either has no such tags, and they are the same length to a quarter
  //     of a second (two encodes of one recording differ by hundredths),
  //     the same tempo to half a percent, and heard with the same number of
  //     sections and drops — tempo and length alone are not enough: real
  //     libraries bunch at 120 and 128 bpm and at three to four minutes; or
  //   * neither has such tags, their file names are the same once tidied,
  //     and the analyzer heard the same tempo (within 1.5%). This is the
  //     short clip of a song kept beside the full song in another folder:
  //     a clip is cut from the recording, so it keeps the tempo and loses
  //     the length. A shared name alone is not enough ("01 Intro" is in
  //     every album); a shared name at a different tempo is another song.
  // The library already merges byte-identical files. Returns hash -> the
  // track it matches.
  function findCopies(tracks) {
    const result = new Map();
    const mark = (a, b) => {
      if (a.hash === b.hash) return;
      if (!result.has(a.hash)) result.set(a.hash, b);
      if (!result.has(b.hash)) result.set(b.hash, a);
    };
    const norm = (text) => String(text).normalize("NFKC").toLowerCase()
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, "");
    const tagKey = (t) => {
      const m = t.summary || {};
      const artist = m.artist ? norm(m.artist) : "";
      const title = m.title ? norm(m.title) : "";
      return artist && title ? artist + "|" + title : "";
    };
    const tagged = new Map();
    for (const t of tracks) {
      const key = tagKey(t);
      if (!key) continue;
      if (tagged.has(key)) mark(tagged.get(key), t); else tagged.set(key, t);
    }
    const timed = tracks.filter((t) => t.summary && t.summary.duration
      && t.summary.bpm).sort((a, b) => a.summary.duration - b.summary.duration);
    for (let i = 0; i < timed.length; i++) {
      for (let j = i + 1; j < timed.length; j++) {
        const x = timed[i].summary;
        const y = timed[j].summary;
        if (y.duration - x.duration > 0.25) break;
        if (tagKey(timed[i]) && tagKey(timed[j])) continue;
        if (Math.abs(x.bpm / y.bpm - 1) < 0.005 &&
            x.sections === y.sections && x.drops === y.drops) {
          mark(timed[i], timed[j]);
        }
      }
    }
    const named = new Map();
    for (const t of timed) {
      if (tagKey(t)) continue;
      const key = norm(t.name);
      if (!key) continue;
      if (!named.has(key)) named.set(key, []);
      named.get(key).push(t);
    }
    for (const group of named.values()) {
      for (let i = 0; i < group.length; i++) {
        for (let j = i + 1; j < group.length; j++) {
          if (Math.abs(group[i].summary.bpm / group[j].summary.bpm - 1) < 0.015) {
            mark(group[i], group[j]);
          }
        }
      }
    }
    // A cut of a song kept under the song's bare title ("animals" beside
    // "Artist - Animals"), tagged or not.
    for (const [clipHash, full] of findNamedCuts(tracks)) {
      mark(tracks.find((t) => t.hash === clipHash), full);
    }
    // Last, so the tag and name matches above keep the pairs they found: a
    // clip heard to be a stretch of one full song, whatever its name.
    for (const [clipHash, full] of findClipSources(tracks)) {
      mark(tracks.find((t) => t.hash === clipHash), full);
    }
    return result;
  }

  // A short cut of a song (a drop, kept in a folder of its own) named by
  // the song's title alone, beside the full song named "Artist - Title" or
  // tagged with that title. Every name a track goes by is tidied (any case,
  // letters and digits only): its file name and its title tag, each also
  // less an "Artist - " prefix, less its artist tag, and less a bracketed
  // part ("(Some Mix)", "[Edit]"). A cut matches a full song when it is
  // under 80% of the song's length, one of its names is one of the song's
  // names (or one letter off, for names of six letters or more), and the
  // tempo agrees within 1.5% (or is heard at double or half, which a beat
  // tracker does on a short cut). A name with its brackets kept is tried
  // first, so a cut that says which mix it is pairs with that mix; two
  // tracks whose brackets both name a mix and name different ones are two
  // mixes and never paired. Two tracks that both name an artist (a tag, or
  // an "Artist - " file name; a "ft. Someone" part is not the artist) and
  // name different ones are never paired: "Home" by one artist is not a
  // cut of "Home" by another. A cut that matches two songs matches
  // neither, so two songs are never merged on a guess.
  // Returns cut hash -> the full track.
  function findNamedCuts(tracks) {
    const norm = (text) => String(text || "").normalize("NFKC").toLowerCase()
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, "");
    const BRACKETS = /\s*[([][^()[\]]*[)\]]/g;
    const DASH = /\s+[-\u2013\u2014]\s+/;
    const words = (text) => String(text || "").replace(/_+/g, " ").trim();
    // The names a track goes by, with its brackets (`full`) and without
    // (`bare`, which holds `full` too).
    const namesOf = (t) => {
      const m = t.summary || {};
      const raw = [];
      for (const name of [words(t.name), words(m.title)]) {
        if (!name) continue;
        raw.push(name);
        const dash = name.split(DASH);
        if (dash.length > 1) raw.push(dash.slice(1).join(" "));
        if (m.artist) {
          const artist = norm(m.artist);
          const bare = norm(name);
          if (artist && bare.startsWith(artist)) raw.push(bare.slice(artist.length));
        }
      }
      const keep = (list) => new Set(list.map(norm).filter((k) => k.length >= 3));
      const full = keep(raw);
      const bare = keep(raw.concat(raw.map((n) => String(n).replace(BRACKETS, ""))));
      return { full, bare };
    };
    // What its brackets say ("somemix"), or empty.
    const mixOf = (t) => {
      const m = t.summary || {};
      const found = (words(t.name) + " " + words(m.title)).match(BRACKETS) || [];
      return new Set(found.map(norm).filter(Boolean));
    };
    // Who a track is by: its artist tag, or else the "Artist - " part of
    // its file name, less any "ft. Someone". Empty when it says neither.
    const artistOf = (t) => {
      const m = t.summary || {};
      const lead = (text) => norm(String(text).split(
        /\s+(?:ft\.?|feat\.?|featuring)\s+/i)[0]);
      if (m.artist) return lead(m.artist);
      const dash = words(t.name).split(DASH);
      return dash.length > 1 ? lead(dash[0]) : "";
    };
    const oneOff = (a, b) => {
      if (Math.abs(a.length - b.length) > 1 || Math.min(a.length, b.length) < 6) {
        return false;
      }
      let i = 0;
      let j = 0;
      let edits = 0;
      while (i < a.length && j < b.length) {
        if (a[i] === b[j]) { i += 1; j += 1; continue; }
        edits += 1;
        if (edits > 1) return false;
        if (a.length > b.length) i += 1;
        else if (b.length > a.length) j += 1;
        else if (a[i] === b[j + 1] && a[i + 1] === b[j]) { i += 2; j += 2; }
        else { i += 1; j += 1; }
      }
      return edits + (a.length - i) + (b.length - j) <= 1;
    };
    const sameTempo = (x, y) => [1, 2, 0.5].some((k) =>
      Math.abs((x * k) / y - 1) < 0.015);
    const heard = tracks.filter((t) => t.summary && t.summary.duration &&
      t.summary.bpm).map((t) => ({ t, names: namesOf(t), by: artistOf(t),
                                     mix: mixOf(t) }));
    const shared = (a, b) => {
      for (const x of a) for (const y of b) if (x === y || oneOff(x, y)) return true;
      return false;
    };
    const result = new Map();
    for (const cut of heard) {
      const fits = heard.filter((full) => {
        const c = cut.t.summary;
        const f = full.t.summary;
        if (full === cut || c.duration >= f.duration * 0.8) return false;
        if (!sameTempo(c.bpm, f.bpm)) return false;
        // Two artists are two songs, whatever the title.
        if (cut.by && full.by && cut.by !== full.by) return false;
        // Two named mixes that differ are two recordings.
        if (cut.mix.size && full.mix.size &&
            !Array.from(cut.mix).some((m) => full.mix.has(m))) return false;
        return true;
      });
      let found = fits.filter((full) => shared(cut.names.full, full.names.full));
      if (!found.length) {
        found = fits.filter((full) => shared(cut.names.bare, full.names.bare));
      }
      if (found.length === 1) result.set(cut.t.hash, found[0].t);
    }
    return result;
  }

  // A clip cut from a song that is also in the library, found from what
  // the analysis heard rather than from either file's name: the clip is
  // shorter, at the same tempo (within 1%) and in the same key, and its
  // chord run, less the first and last chord (a cut lands mid-chord), is a
  // stretch of the full song's chord run. Four chords or more must match,
  // so a loop of two chords at 120 bpm is not "a clip of" every other one.
  // Returns clip hash -> the full track.
  const CLIP_CHORDS = 4;
  function findClipSources(tracks) {
    const result = new Map();
    const heard = tracks.filter((t) => t.summary && t.summary.duration &&
      t.summary.bpm && t.summary.progression)
      .map((t) => ({ t, chords: t.summary.progression.split(" ") }));
    for (const clip of heard) {
      const inner = clip.chords.slice(1, -1);
      if (inner.length < CLIP_CHORDS) continue;
      const wanted = " " + inner.join(" ") + " ";
      const found = [];
      for (const full of heard) {
        const c = clip.t.summary;
        const f = full.t.summary;
        if (full === clip || c.duration >= f.duration * 0.8) continue;
        if (Math.abs(c.bpm / f.bpm - 1) > 0.01) continue;
        if ((c.key || f.key) && c.key !== f.key) continue;
        if (!(" " + full.chords.join(" ") + " ").includes(wanted)) continue;
        found.push(full);
      }
      // Two songs that both hold the run is "cannot tell", not a guess.
      if (found.length === 1) result.set(clip.t.hash, found[0].t);
    }
    return result;
  }

  // What a row says about its twin, so the two rows of a pair read
  // differently: which one is the short clip and which the full song,
  // with the other one's length and folder, never only its name (the two
  // usually share it). `folders` is the library's list when the caller
  // has it; without it the twin's own folder name is used.
  function copyNote(track, twin, folders) {
    const where = trackPlace(twin, folders || []);
    const mine = (track.summary || {}).duration;
    const theirs = (twin.summary || {}).duration;
    if (mine && theirs && mine < theirs * 0.8) {
      const same = displayName(twin) === displayName(track);
      return "Likely a clip of " + (same ? "the full song" :
        "\u201c" + displayName(twin) + "\u201d") + " in " + where +
        " (" + clock(theirs) + ")";
    }
    if (mine && theirs && theirs < mine * 0.8) {
      return "Full song · a " + clock(theirs) + " clip of it is in " + where;
    }
    const same = displayName(twin) === displayName(track);
    return "Likely the same song as " +
      (same ? "the one in " + where : displayName(twin) + " in " + where);
  }

  // Short clips (a drop cut out of a song, kept in a folder of its own)
  // listed apart from the full songs, on Library, Shows and Party alike:
  // in one alphabetical list a clip and its full song read as the same row
  // twice. Decided from what the analysis measured and where the file is,
  // never from its name alone: a track is a clip when it is shorter than
  // CLIP_MAX_S, when it sits in a folder where most analyzed tracks are,
  // or when `findCopies` pairs it with a song it is a short cut of. A
  // track with no measured length is a song.
  const CLIP_MAX_S = 90;
  function findClips(tracks) {
    const dirOf = (t) => String(t.file).replace(/\/[^/]*$/, "");
    const short = (t) => {
      const d = (t.summary || {}).duration;
      return Boolean(d) && d < CLIP_MAX_S;
    };
    const perDir = new Map();
    for (const t of tracks) {
      if (!(t.summary || {}).duration) continue;
      const tally = perDir.get(dirOf(t)) || { all: 0, short: 0 };
      tally.all += 1;
      if (short(t)) tally.short += 1;
      perDir.set(dirOf(t), tally);
    }
    const clipDirs = new Set(Array.from(perDir.entries())
      .filter(([, n]) => n.all > 1 && n.short * 2 > n.all).map(([dir]) => dir));
    // A track found to be a cut of a longer one in the library is a clip
    // at any length: listed twice it is the same song twice.
    const cutOf = (t) => {
      const twin = copies.get(t.hash);
      const d = (t.summary || {}).duration;
      const full = twin && (twin.summary || {}).duration;
      return Boolean(d && full && d < full * 0.8);
    };
    const copies = findCopies(tracks);
    return new Set(tracks.filter((t) => short(t) || cutOf(t) ||
      ((t.summary || {}).duration && clipDirs.has(dirOf(t)))).map((t) => t.hash));
  }

  // What "songs" and "short clips" mean on Library, Shows and Party: one
  // count, from the Library's whole list, so the three tabs add up. A
  // short clip is `findClips`; every other track is a song, analyzed or
  // not (a track not analyzed yet has no measured length, so it is a song
  // until it has one). A library of nothing but clips has no songs to set
  // them apart from, so its clips are its songs.
  function countSongs(allTracks) {
    const analyzed = allTracks.filter((t) => t.analyzed);
    let clips = findClips(analyzed);
    if (clips.size >= analyzed.length) clips = new Set();
    const songs = allTracks.filter((t) => !clips.has(t.hash));
    return {
      clips,
      songs: songs.length,
      waiting: songs.filter((t) => !t.analyzed).length,
      playable: songs.filter((t) => t.analyzed).map((t) => t.hash),
    };
  }
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  // "8 songs and 3 short clips", or just the songs when there are none.
  function songWords(count) {
    return plural(count.songs, "song", "songs") + (count.clips.size
      ? " and " + plural(count.clips.size, "short clip", "short clips") : "");
  }
  // The songs the Library lists that a tab built from analyzed tracks
  // cannot, said where that tab counts.
  function waitingWords(count) {
    return count.waiting ? plural(count.waiting, "song", "songs") +
      " not analyzed yet (Library)" : "";
  }

  // The songs first, then the clips under one heading; the order inside
  // each part is the library's.
  function songsThenClips(tracks, clips) {
    return tracks.filter((t) => !clips.has(t.hash))
      .concat(tracks.filter((t) => clips.has(t.hash)));
  }

  function clipHeading(count, hasSongs) {
    const head = document.createElement("div");
    head.className = "list-group-head";
    const title = document.createElement("h4");
    title.textContent = "Short clips · " + count;
    const note = document.createElement("p");
    note.className = "muted small";
    note.textContent = "Under " + clock(CLIP_MAX_S) + ", in a folder of " +
      "them, or a cut of a song" +
      (hasSongs ? " listed above in full; not counted as songs." : ".");
    head.append(title, note);
    return head;
  }

  // A heading whose rows are all folded away goes with them.
  function syncGroupHeads(list, isShown) {
    let head = null;
    let any = false;
    const settle = () => { if (head) head.hidden = !any; };
    for (const child of list.children) {
      if (child.classList.contains("list-group-head")) {
        settle();
        head = child;
        any = false;
      } else if (isShown(child)) {
        any = true;
      }
    }
    settle();
  }

  // The folders as one line that says whether anything needs doing, with
  // the rows a tap away. A folder that holds music gets a row with its
  // count. A folder that is gone is a warning only while nothing else holds
  // music: once another folder does, BRight plays from that one and the
  // missing folder needs nothing, so it sits on the quiet line with the
  // empty ones (a missing folder ticked here keeps its row, for Remove).
  // The warning names what to do about the missing folder where that
  // folder actually is: Remove for one ticked here, the add-on's
  // Configuration for one set there (the panel cannot take that one off
  // the list).
  const LEGACY_FOLDER = "brigt";
  const isLegacyFolder = (folder) =>
    (folder.path.split("/").filter(Boolean).pop() || "").toLowerCase() ===
      LEGACY_FOLDER;
  const fromOptions = (folder) =>
    folder.source === "main" || folder.source === "option";

  // What Analyze does with this library: new tracks, older analyses
  // heard again, or both (`analyze_folders` always does both).
  function analyzeLabel(tracks) {
    const waiting = tracks.some((t) => !t.analyzed);
    const older = tracks.some((t) => t.analyzed && t.stale);
    if (waiting && older) return "Analyze new and older tracks";
    if (older) return "Analyze older tracks again";
    return "Analyze new tracks";
  }

  // What hearing a track again with the current analyzer adds, by the
  // version that heard it (`ANALYSIS_VERSION` in analyzer/library.py): a
  // track an older BRight analyzed still plays, so the note says what its
  // show would gain, which is the only reason to press the button.
  const ANALYZER_GAINS = [
    { before: 7, hears: "the beat right to the end of the song",
      show: "stay on it" },
    { before: 6, hears: "drops in songs that build up to them",
      show: "flash on the drop" },
    { before: 5, hears: "each kick and snare",
      show: "give the drums their own lights" },
    { before: 3, hears: "the melody and the chords",
      show: "follow the tune" },
  ];
  const listWords = (items) => items.length < 2 ? items.join("")
    : items.slice(0, -1).join(", ") + " and " + items[items.length - 1];

  // The older analyses, said once above the list and never on every row.
  function olderNote(older) {
    const note = $("libraryOlder");
    note.hidden = !older.length;
    if (!older.length) return;
    const oldest = Math.min(...older.map((t) => Number(t.version) || 0));
    const gains = ANALYZER_GAINS.filter((g) => oldest < g.before);
    const named = older.length <= 3
      ? " (" + listWords(older.map(displayName)) + ")" : "";
    note.textContent = (older.length === 1
      ? "1 track" + named + " was analyzed by an earlier version of " +
        "BRight. It plays, but its lights can lose the beat partway. "
      : older.length + " tracks" + named + " were analyzed by an earlier " +
        "version of BRight. They play, but their lights can lose the beat " +
        "partway. ") +
      (gains.length
        ? "Analyzing again hears " + listWords(gains.map((g) => g.hears)) +
          ", so " + (older.length === 1 ? "its show can " : "their shows " +
          "can ") + listWords(gains.map((g) => g.show)) + ". "
        : "") + "A show you already have is built again with the same " +
      "scenes, and the old one stays in its versions.";
  }

  function renderFolders(box, folders, tracks) {
    const waiting = tracks.filter((t) => !t.analyzed).length;
    const older = tracks.filter((t) => t.analyzed && t.stale).length;
    const base = (f) => f.path.replace(/\/$/, "") + "/";
    const counts = new Map(folders.map((f) => [f, tracks.filter(
      (t) => folderOf(t, folders) === base(f)).length]));
    const holding = folders.filter((f) => f.exists && counts.get(f) > 0);
    const missing = folders.filter((f) => !f.exists);
    const unused = folders.filter((f) => f.exists && !counts.get(f));
    const details = document.createElement("details");
    details.className = "info-toggle folder-summary";
    const line = document.createElement("summary");
    const words = document.createElement("span");
    if (!tracks.length) {
      let missingWords = "";
      if (missing.length === 1) {
        missingWords = missing[0].path + " is missing — " +
          (fromOptions(missing[0]) ? "change it in the add-on's Configuration"
                                   : "remove it below");
      } else if (missing.length) {
        missingWords = missing.length + " folders are missing — see below";
      }
      details.open = missing.length > 0;
      words.textContent = "No music found" +
        (missingWords ? " · ⚠ " + missingWords : "");
    } else {
      // The folders counted are the ones the rows below name ("Folder:
      // music / Artist / Album"), not the scanned roots above them: a
      // header saying "1 folder" over rows naming four is a count nobody
      // can check. The roots are what the fold opens.
      const places = new Set(tracks.map((t) => trackPlace(t, folders)));
      // What the tracks are, and how many songs play, in the words Shows
      // and Party count them in (`countSongs`): a song analyzed by an
      // older BRight plays as it is, so it is counted as playing, and
      // analyzing it again is said once, here, as the option it is.
      const count = countSongs(tracks);
      const playing = count.playable.length;
      const bits = [];
      if (count.waiting) {
        bits.push(playing + " of " + plural(count.songs, "song plays",
          "songs play") + ", " + waitingWords(count).replace(" (Library)", "") +
          " — press " + analyzeLabel(tracks));
      }
      // With nothing waiting, still say how many play, or the older
      // analyses (said under this line) read as "not ready".
      if (older && !count.waiting && playing) {
        bits.push(playing === 1 ? "the song plays"
          : "all " + playing + " songs play");
      }
      words.textContent = plural(tracks.length, "track", "tracks") + " in " +
        plural(places.size, "folder", "folders") +
        (count.clips.size ? ": " + songWords(count) : "") +
        (bits.length ? " · " + bits.join(" · ") : " — nothing to do");
    }
    // The button names the work there is, and stands out only while a
    // track is waiting: analyzing an older analysis again is optional.
    $("btnAnalyzeAll").textContent = analyzeLabel(tracks);
    $("btnAnalyzeAll").classList.toggle("primary", waiting > 0);
    olderNote(tracks.filter((t) => t.analyzed && t.stale));
    $("btnScanLibrary").classList.toggle("primary", !waiting);
    // The fold says what it holds in words; an arrow alone is a control
    // nobody can name.
    const more = document.createElement("span");
    more.className = "fold-label";
    line.appendChild(words);
    line.appendChild(more);
    details.appendChild(line);
    const quietMissing = tracks.length ? missing.filter(fromOptions) : [];
    const rows = holding.concat(missing.filter((f) => !quietMissing.includes(f)));
    for (const folder of rows) {
      details.appendChild(folderRow(folder, counts.get(folder)));
    }
    for (const folder of quietMissing) {
      const quiet = document.createElement("p");
      quiet.className = "muted folder-unused";
      quiet.textContent = folder.path + " does not exist. Nothing needs it " +
        "while the folders above hold music; to stop looking there, change " +
        "it in the add-on's Configuration.";
      details.appendChild(quiet);
    }
    if (unused.length) {
      const quiet = document.createElement("p");
      quiet.className = "muted folder-unused";
      const names = unused.map((f) => f.path +
        (isLegacyFolder(f) ? " (made by BRight under its earlier name, " +
          "BRigt, for its calibration sound, which is not listed as a song)"
          : "")).join(", ");
      const them = unused.length === 1 ? "it" : "them";
      const ways = [];
      if (unused.some((f) => !fromOptions(f))) {
        ways.push("untick " + them + " under Folders to scan");
      }
      if (unused.some(fromOptions)) {
        ways.push("take " + them + " out of the add-on's Configuration");
      }
      quiet.textContent = "No music in " + names + ". Nothing to do; to " +
        "stop scanning " + them + ", " + ways.join(" or ") + ".";
      details.appendChild(quiet);
    }
    box.appendChild(details);
  }

  // One folder, one status: found with its track count, or missing with
  // the one way to fix it. Remove edits the same list the Folders-to-scan
  // card edits, so it is offered only on a missing folder ticked here; a
  // folder set in the add-on's options says where to change it instead.
  function folderRow(folder, count) {
    const row = document.createElement("div");
    row.className = "row folder-row";
    const main = document.createElement("div");
    main.className = "row-main";
    const path = document.createElement("strong");
    path.className = "path";
    // textContent: a folder name is whatever someone typed, not markup.
    path.textContent = folder.path;
    const status = document.createElement("span");
    status.className = "row-note";
    if (folder.exists) {
      status.textContent = "Found, " + count + (count === 1 ? " track" : " tracks") +
        (isLegacyFolder(folder) ? " · made by BRight under its earlier " +
          "name (BRigt); the music in it plays as it is" : "") +
        (fromOptions(folder) ? " · set in the add-on's Configuration" : "");
    } else {
      status.textContent = fromOptions(folder)
        ? "Missing · put music in it, or change it in the add-on's Configuration"
        : "Missing · remove it, or put music back in it";
    }
    main.appendChild(path);
    main.appendChild(status);
    row.appendChild(main);
    if (!folder.exists && !fromOptions(folder)) {
      const actions = document.createElement("div");
      actions.className = "row-actions";
      const remove = document.createElement("button");
      remove.className = "btn";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", "Remove " + folder.path);
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          await post("api/media/folder", { path: folder.path, add: false });
          scanLibrary();
        } catch (error) {
          status.textContent = "Could not remove it: " + error.message;
          remove.disabled = false;
        }
      });
      actions.appendChild(remove);
      row.appendChild(actions);
    }
    return row;
  }

  // `keep` leaves the rows up until the new ones are ready: a list emptied
  // under somebody who is halfway down it puts them back at the top.
  async function scanLibrary(keep) {
    const list = $("trackList");
    if (!keep) list.innerHTML = '<p class="muted">Scanning…</p>';
    try {
      const body = await api("api/library");
      // `folders` is the whole list; `folder` is the main one, kept so a
      // page cached from before the option existed still says something.
      const folders = body.folders ||
        [{ path: body.folder, exists: body.exists }];
      const box = $("libraryFolders");
      box.innerHTML = "";
      const tracks = body.tracks || [];
      libraryTracks = tracks;
      renderFolders(box, folders, tracks);
      // An analysis already running (started in another tab, or before a
      // reload) is waited for, with every Analyze button off.
      if (body.analyzing && !analyzeJob) {
        followAnalyze({ id: body.analyzing.job, track: body.analyzing.track,
          progress: body.analyzing.progress, mine: false }, false);
      }
      analyzeLock();
      if (!tracks.length) {
        list.innerHTML = '<p class="muted">No audio files found.</p>';
        return;
      }
      const copies = findCopies(tracks);
      const clips = countSongs(tracks).clips;
      list.innerHTML = "";
      for (const track of songsThenClips(tracks, clips)) {
        if (clips.has(track.hash) && !list.querySelector(".list-group-head")) {
          list.appendChild(clipHeading(clips.size, clips.size < tracks.length));
        }
        const row = document.createElement("div");
        row.className = "row slim";
        row.dataset.hash = track.hash;
        row.innerHTML = '<div class="row-main"><strong></strong>' +
          '<span class="rtt small"></span>' +
          '<span class="muted small track-folder"></span>' +
          '<span class="small track-copy"></span></div>';
        row.querySelector("strong").textContent = displayName(track);
        row.querySelector(".rtt").textContent = trackSummary(track);
        row.querySelector(".track-folder").textContent =
          "Folder: " + trackPlace(track, folders);
        const twin = copies.get(track.hash);
        const mark = row.querySelector(".track-copy");
        if (twin) mark.textContent = copyNote(track, twin, folders);
        else mark.remove();
        analyzeOneButton(row, track);
        list.appendChild(row);
      }
      analyzeLock();
      showLibraryTrack();
    } catch (error) {
      list.innerHTML = '<p class="muted">scan failed: ' + error.message + "</p>";
    }
  }

  // Any track is analyzed on its own from its row, without waiting for (or
  // starting) the whole library. On one not analyzed yet that is the thing
  // to press; on one that is, it is behind the row's ⋯.
  function analyzeOneButton(row, track) {
    const actions = document.createElement("div");
    actions.className = "row-actions";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn analyze-one";
    button.dataset.hash = track.hash;
    button.textContent = track.analyzed ? "Analyze again" : "Analyze";
    button.setAttribute("aria-label",
      button.textContent + ": " + displayName(track));
    button.addEventListener("click", () => {
      closeMoreMenus();
      startAnalyze(track);
    });
    row.appendChild(actions);
    if (!track.analyzed) {
      actions.appendChild(button);
      return;
    }
    actions.innerHTML = moreToggle("More actions");
    const menu = document.createElement("div");
    menu.className = "more-menu";
    menu.hidden = true;
    const why = document.createElement("p");
    why.className = "muted menu-info";
    why.textContent = "BRight listens to the song again" + (track.show
      ? " and builds its show again on the beats and drops it hears. The " +
        "scenes stay the same." : ".");
    menu.append(why, button);
    row.appendChild(menu);
  }

  // Test mode's way to a song's own Analyze again: the Library, at the
  // song's row, with the menu that holds the button open.
  let libraryGoTo = "";
  $("btnSyncAnalyze").addEventListener("click", () => {
    libraryGoTo = $("syncTrack").value;
    document.querySelector('.tab[data-tab="library"]').click();
  });
  function showLibraryTrack() {
    const button = libraryGoTo &&
      document.querySelector('.analyze-one[data-hash="' + libraryGoTo + '"]');
    libraryGoTo = "";
    if (!button) return;
    const row = button.closest(".row");
    const menu = button.closest(".more-menu");
    if (menu && menu.hidden) row.querySelector("[data-more]").click();
    row.scrollIntoView({ block: "center" });
    button.focus({ preventScroll: true });
  }

  // One analysis runs at a time (the server refuses a second). While one
  // runs, every Analyze button is off and the status line says what is
  // running and that the buttons wait for it; a refused start says so and
  // is never reported with the running job's result.
  let analyzeJob = null;   // { id, track (hash or null), mine }
  let libraryTracks = [];

  function analyzeLock() {
    const busy = Boolean(analyzeJob);
    $("btnAnalyzeAll").disabled = busy;
    for (const button of document.querySelectorAll(".analyze-one")) {
      button.disabled = busy;
      const said = button.closest(".row").querySelector(".rtt");
      if (busy && analyzeJob.track === button.dataset.hash) {
        said.textContent = "Analyzing…";
      }
    }
  }

  function analyzeWhat(job, progress) {
    const track = job.track &&
      libraryTracks.find((t) => t.hash === job.track);
    if (track) return "Analyzing " + displayName(track) + "…";
    const p = progress || {};
    return p.total ? "Analyzing " + (p.current || "…") + " (" + p.done + "/" +
      p.total + (p.failed ? ", " + p.failed + " failed" : "") + ")…"
      : "Analyzing…";
  }

  async function followAnalyze(job, refused) {
    const status = $("analyzeStatus");
    analyzeJob = job;
    analyzeLock();
    const wait = " The Analyze buttons are off until it finishes.";
    const lead = refused ? "Another analysis is already running, so this " +
      "one did not start. " : "";
    status.textContent = lead + analyzeWhat(job, job.progress) + wait;
    let done;
    try {
      done = await awaitJob(job.id, (running) => {
        status.textContent = lead + analyzeWhat(job, running.progress) + wait;
      });
    } catch (error) {
      analyzeJob = null;
      status.textContent = "Could not follow the analysis: " + error.message;
      analyzeLock();
      return;
    }
    analyzeJob = null;
    let said = "";   // about the one track asked for
    if (!job.mine) {
      // Somebody else's job (another tab, or the one a press was refused
      // over): its result is not this page's to report.
      status.textContent = refused
        ? "The other analysis has finished; press Analyze again for this one."
        : "";
    } else if (done.status !== "done") {
      status.textContent = "Analysis failed: " + done.error;
    } else if (job.track) {
      const failed = (done.result.failed || [])[0];
      const track = libraryTracks.find((t) => t.hash === job.track);
      const name = track ? displayName(track) : "the track";
      const again = track && track.analyzed;
      said = failed ? "Could not analyze it: " + failed.error
        : (again ? "Analyzed again" : "Analyzed") +
          (!again || !track.show ? "."
            : done.result.rebuilt ? ", and its show is built again on what " +
              "BRight heard."
              : ". Its show could not be built again, so it keeps its old " +
                "timing (the app's Log tab says why).");
      status.textContent = name + " · " + said;
    } else {
      const r = done.result;
      status.textContent = "Done: " + r.analyzed + " analyzed" +
        (r.refreshed ? " (" + r.refreshed + " re-heard by the current " +
          "analyzer" + (r.rebuilt ? ", " + plural(r.rebuilt, "show", "shows") +
            " built again" : "") + ")" : "") + ", " +
        r.skipped + " already up to date" +
        (r.failed.length ? ", " + r.failed.length + " failed (" +
          r.failed.map((f) => f.file.split("/").pop()).join(", ") + ")" : "");
    }
    await scanLibrary(true);
    // Said on the song's own row too: the line above can be a long list away.
    const row = said && $("trackList").querySelector(
      '.row[data-hash="' + job.track + '"] .row-main');
    if (row) {
      const note = document.createElement("span");
      note.className = "row-note";
      note.textContent = said;
      row.appendChild(note);
    }
  }

  async function startAnalyze(track) {
    if (analyzeJob) return;
    const status = $("analyzeStatus");
    try {
      const started = await post("api/library/analyze",
        track ? { hash: track.hash } : {});
      if (started.already) {
        await followAnalyze({ id: started.job, track: started.track || null,
          progress: started.progress, mine: false }, true);
        return;
      }
      await followAnalyze({ id: started.job, track: track ? track.hash : null,
        mine: true }, false);
    } catch (error) {
      status.textContent = "Could not start the analysis: " + error.message;
    }
  }

  // The folder browser. /media as the filesystem, because these have to be
  // folders BRight can read — what Home Assistant will serve out of them is a
  // different question, and Test playback is the one that asks it.
  async function loadTree(path) {
    const tree = $("mediaTree");
    const crumb = $("mediaCrumb");
    tree.innerHTML = '<p class="muted">Reading…</p>';
    try {
      const body = await api("api/media/tree?path=" + encodeURIComponent(path || ""));
      crumb.textContent = body.root + (body.path ? "/" + body.path : "");
      tree.innerHTML = "";
      if (body.parent !== null && body.parent !== undefined) {
        const up = document.createElement("button");
        up.className = "btn small";
        up.textContent = "↑ up a folder";
        up.addEventListener("click", () => loadTree(body.parent));
        tree.appendChild(up);
      }
      if (!body.folders.length) {
        const none = document.createElement("p");
        none.className = "muted";
        none.textContent = "No folders in here.";
        tree.appendChild(none);
      }
      for (const folder of body.folders) {
        const row = document.createElement("div");
        row.className = "row";
        const main = document.createElement("div");
        main.className = "row-main";
        const name = document.createElement("strong");
        name.textContent = folder.name;
        const note = document.createElement("div");
        note.className = "small muted";
        note.textContent = folder.audio_files
          ? folder.audio_files + " track(s) directly inside"
          : "no tracks directly inside";
        if (folder.scanned && !folder.picked) {
          note.textContent += " · already covered by a folder above";
        }
        main.appendChild(name);
        main.appendChild(note);
        const actions = document.createElement("div");
        actions.className = "row-actions";
        const open = document.createElement("button");
        open.className = "btn small";
        open.textContent = "Open";
        open.addEventListener("click", () => loadTree(folder.path));
        const pick = document.createElement("button");
        pick.className = "btn small";
        pick.textContent = folder.picked ? "Stop scanning" : "Scan this";
        pick.addEventListener("click", async () => {
          pick.disabled = true;
          try {
            await post("api/media/folder",
                       { path: folder.path, add: !folder.picked });
            await loadTree(body.path);
            scanLibrary();
          } catch (error) {
            $("mediaCrumb").textContent = "failed: " + error.message;
          }
        });
        actions.appendChild(open);
        actions.appendChild(pick);
        row.appendChild(main);
        row.appendChild(actions);
        tree.appendChild(row);
      }
    } catch (error) {
      tree.innerHTML = '<p class="muted">could not read the media folder: ' +
        error.message + "</p>";
    }
  }

  $("btnBrowseMedia").addEventListener("click", () => loadTree(""));

  $("btnScanLibrary").addEventListener("click", () => scanLibrary());

  $("btnAnalyzeAll").addEventListener("click", () => startAnalyze(null));

  // ------------------------------------------------------------------
  // Calibrate: the phone is the measurement instrument
  // ------------------------------------------------------------------
  const RECORD_SECONDS = 14;

  // "Nothing plays" has half a dozen causes and they live in different
  // machines. The server walks them in order; this renders what it found,
  // marking the one that broke rather than making somebody read six lines
  // to find it.
  const STEP_MARK = { true: "✓", false: "✕", null: "!" };

  function renderPlaybackCheck(report) {
    const box = $("playbackCheck");
    box.innerHTML = "";
    for (const step of report.steps || []) {
      const row = document.createElement("div");
      row.className = "row check-step" +
        (step.ok === false ? " bad" : step.ok === null ? " warn" : " good");
      const mark = document.createElement("span");
      mark.className = "check-mark";
      mark.textContent = STEP_MARK[String(step.ok)];
      const text = document.createElement("div");
      text.className = "row-main";
      const name = document.createElement("strong");
      name.textContent = step.name;
      const detail = document.createElement("div");
      detail.className = "small";
      detail.textContent = step.detail;
      text.appendChild(name);
      text.appendChild(detail);
      if (step.fix) {
        const fix = document.createElement("div");
        fix.className = "small check-fix";
        fix.textContent = step.fix;
        text.appendChild(fix);
      }
      row.appendChild(mark);
      row.appendChild(text);
      box.appendChild(row);
    }
    const verdict = document.createElement("p");
    verdict.className = report.ok ? "muted" : "check-verdict";
    verdict.textContent = report.summary || "";
    box.appendChild(verdict);
  }

  $("btnManualOffset").addEventListener("click", async () => {
    const status = $("manualStatus");
    const entityId = $("calPlayer").value;
    if (!entityId) {
      status.textContent = "Pick a media player first.";
      return;
    }
    try {
      const body = await post("api/calibrate/manual", {
        media_player: entityId,
        offset_ms: Number($("manualOffset").value),
      });
      status.textContent = "Saved: " + entityId + " at " +
        body.profile.effective_offset_ms + "ms (manual). Shows can run now.";
      loadProfiles();
    } catch (error) {
      status.textContent = "failed: " + error.message;
    }
  });

  $("btnTestPlayback").addEventListener("click", async () => {
    const entityId = $("calPlayer").value;
    const box = $("playbackCheck");
    if (!entityId) {
      box.innerHTML = '<p class="muted">Pick a media player first.</p>';
      return;
    }
    box.innerHTML = '<p class="muted">Testing — this plays a few seconds of ' +
      'clicks and watches what the speaker does…</p>';
    try {
      renderPlaybackCheck(await post("api/playback/check",
                                     { media_player: entityId }));
      try {
        renderMediaSource(await api("api/media/source"));
      } catch (error) {
        // The chain report is the answer; this line is a footnote to it.
      }
    } catch (error) {
      box.innerHTML = "";
      const failed = document.createElement("p");
      failed.className = "check-verdict";
      failed.textContent = "could not run the test: " + error.message;
      box.appendChild(failed);
    }
  });

  // Which media source BRight builds ids with. Rendered only when it is
  // NOT the default: on the install where `local` is right, saying so is a
  // line nobody needs, and discovery working is discovery you never see.
  function renderMediaSource(state) {
    const box = $("mediaSource");
    box.innerHTML = "";
    if (!state) return;
    const bits = [];
    if (state.error) {
      const bad = document.createElement("p");
      bad.className = "ms-bad";
      bad.textContent = state.error;
      bits.push(bad);
    } else if (state.discovered && state.source_id !== "local") {
      const note = document.createElement("p");
      note.className = "muted";
      note.textContent = "Home Assistant calls this add-on's " +
        state.media_root + ' folder "' + state.source_id + '", not the ' +
        'usual "local" — BRight found that and is using it.';
      bits.push(note);
    }
    if (!bits.length) return;
    const again = document.createElement("button");
    again.className = "btn small";
    again.textContent = "Look again";
    again.addEventListener("click", async () => {
      again.disabled = true;
      again.textContent = "looking…";
      try {
        renderMediaSource(await post("api/media/source/rediscover", {}));
      } catch (error) {
        again.disabled = false;
        again.textContent = "Look again — " + error.message;
      }
    });
    for (const bit of bits) box.appendChild(bit);
    box.appendChild(again);
  }

  async function loadCalPlayers() {
    const select = $("calPlayer");
    select.innerHTML = '<option value="">loading…</option>';
    try {
      const body = await api("api/ha/entities?domain=media_player");
      const found = body.entities || [];
      // An empty picker used to be the answer to both "you have no
      // speakers" and "I could not ask" — the server tells those apart now,
      // and this says the first one out loud rather than showing a list
      // with nothing in it.
      select.innerHTML = found.length
        ? '<option value="">— pick a media player —</option>'
        : '<option value="">no media players in Home Assistant</option>';
      for (const entity of found) {
        const option = document.createElement("option");
        option.value = entity.entity_id;
        option.textContent = entity.name + " (" + entity.entity_id + ")";
        select.appendChild(option);
      }
    } catch (error) {
      select.innerHTML = '<option value="">failed: ' + error.message + "</option>";
    }
  }

  // Several ping exchanges; the lowest-RTT one carries the least clock
  // ambiguity. Returns (server_epoch - client_epoch) in ms.
  async function clockOffset() {
    let best = { rtt: Infinity, offset: 0 };
    for (let i = 0; i < 5; i++) {
      const t0 = Date.now();
      const body = await post("api/calibrate/ping", {});
      const t1 = Date.now();
      const rtt = t1 - t0;
      if (rtt < best.rtt) {
        best = { rtt, offset: body.server_epoch_ms - (t0 + t1) / 2 };
      }
    }
    return best.offset;
  }

  function floatTo16BitWav(chunks, sampleRate) {
    let length = 0;
    for (const chunk of chunks) length += chunk.length;
    const buffer = new ArrayBuffer(44 + length * 2);
    const view = new DataView(buffer);
    const writeString = (at, s) => {
      for (let i = 0; i < s.length; i++) view.setUint8(at + i, s.charCodeAt(i));
    };
    writeString(0, "RIFF");
    view.setUint32(4, 36 + length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);       // PCM
    view.setUint16(22, 1, true);       // mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, length * 2, true);
    let at = 44;
    for (const chunk of chunks) {
      for (let i = 0; i < chunk.length; i++) {
        const s = Math.max(-1, Math.min(1, chunk[i]));
        view.setInt16(at, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        at += 2;
      }
    }
    return buffer;
  }

  function bufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    const STEP = 0x8000;
    for (let i = 0; i < bytes.length; i += STEP) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + STEP));
    }
    return btoa(binary);
  }

  function describeProfile(profile) {
    const runs = (profile.runs || []).length;
    return profile.entity_id + ": " + profile.effective_offset_ms + "ms" +
      (profile.adjust_ms ? " (measured " + profile.offset_ms +
        " + nudge " + profile.adjust_ms + ")" : "") +
      " · " + runs + " run" + (runs === 1 ? "" : "s") +
      " · spread " + (profile.spread_ms || 0) + "ms" +
      (profile.position_attr && profile.position_attr.reliable
        ? " · position reporting OK" : "");
  }

  $("btnMicWizard").addEventListener("click", async () => {
    const entityId = $("calPlayer").value;
    const status = $("micStatus");
    if (!entityId) { status.textContent = "Pick a media player first."; return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      status.textContent = "This browser won't share the microphone here " +
        "(it usually needs HTTPS). Use the tap method below instead.";
      return;
    }
    const button = $("btnMicWizard");
    button.disabled = true;
    try {
      status.textContent = "Syncing clocks…";
      const offset = await clockOffset();

      status.textContent = "Asking for the microphone…";
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      const context = new (window.AudioContext || window.webkitAudioContext)();
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      let recordStartClient = null;
      processor.onaudioprocess = (event) => {
        if (recordStartClient === null) {
          // First delivered buffer: its audio began one buffer ago.
          recordStartClient = Date.now() -
            (event.inputBuffer.length / context.sampleRate) * 1000;
        }
        chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(context.destination);

      status.textContent = "Recording — starting playback on " + entityId + "…";
      const play = await post("api/calibrate/play", { media_player: entityId });

      for (let s = RECORD_SECONDS; s > 0; s--) {
        status.textContent = "Listening for clicks… " + s + "s";
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      processor.disconnect();
      source.disconnect();
      stream.getTracks().forEach((track) => track.stop());
      context.close();

      status.textContent = "Analyzing…";
      const wav = floatTo16BitWav(chunks, context.sampleRate);
      const result = await post("api/calibrate/analyze", {
        media_player: entityId,
        wav_b64: bufferToBase64(wav),
        record_start_epoch_ms: recordStartClient + offset,
        play_epoch_ms: play.play_epoch_ms,
      });
      status.textContent = "Measured: this speaker starts making sound " +
        Math.round(result.measured_offset_ms) + "ms after the play command. " +
        describeProfile(result.profile);
      loadProfiles();
    } catch (error) {
      status.textContent = "Failed: " + error.message;
    } finally {
      button.disabled = false;
    }
  });

  $("btnTapWizard").addEventListener("click", async () => {
    const entityId = $("calPlayer").value;
    const status = $("tapStatus");
    if (!entityId) { status.textContent = "Pick a media player first."; return; }
    const wizard = $("btnTapWizard");
    const tap = $("btnTap");
    wizard.disabled = true;
    try {
      const offset = await clockOffset();
      const taps = [];
      const onTap = () => taps.push(Date.now() + offset);
      tap.hidden = false;
      tap.addEventListener("pointerdown", onTap);
      status.textContent = "Starting playback — tap on every click you hear.";
      const play = await post("api/calibrate/play", { media_player: entityId });
      for (let s = RECORD_SECONDS; s > 0; s--) {
        status.textContent = "Tap each click… " + s + "s (" + taps.length + " taps)";
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      tap.hidden = true;
      tap.removeEventListener("pointerdown", onTap);
      status.textContent = "Computing…";
      const result = await post("api/calibrate/taps", {
        media_player: entityId,
        play_epoch_ms: play.play_epoch_ms,
        taps_epoch_ms: taps,
      });
      status.textContent = "Measured (taps): " +
        Math.round(result.measured_offset_ms) + "ms. " +
        describeProfile(result.profile);
      loadProfiles();
    } catch (error) {
      status.textContent = "Failed: " + error.message;
      tap.hidden = true;
    } finally {
      wizard.disabled = false;
    }
  });

  async function loadProfiles() {
    const list = $("calProfiles");
    try {
      const body = await api("api/calibrate/profiles");
      const profiles = body.profiles || [];
      if (!profiles.length) {
        list.innerHTML = '<p class="muted">Nothing calibrated yet.</p>';
        return;
      }
      list.innerHTML = "";
      for (const profile of profiles) {
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = '<div class="row-main"><span class="small"></span></div>' +
          '<div class="row-actions"><label class="small">Nudge ms ' +
          '<input type="number" step="10" class="nudge"></label>' +
          '<button class="btn small" data-act="nudge">Save</button>' +
          '<button class="btn small" data-act="forget" ' +
          'aria-label="Delete this calibration">✕</button></div>';
        row.querySelector(".row-main span").textContent = describeProfile(profile) +
          (profile.present === false ? " · no longer in Home Assistant" : "");
        row.querySelector(".nudge").value = profile.adjust_ms || 0;
        row.dataset.entity = profile.entity_id;
        list.appendChild(row);
      }
    } catch (error) {
      list.innerHTML = '<p class="muted">failed: ' + error.message + "</p>";
    }
  }

  $("calProfiles").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const row = button.closest(".row");
    try {
      if (button.dataset.act === "nudge") {
        await post("api/calibrate/adjust", {
          media_player: row.dataset.entity,
          adjust_ms: Number(row.querySelector(".nudge").value) || 0,
        });
      } else if (button.dataset.act === "forget") {
        // One press, no confirm dialog: a calibration is a measurement,
        // and re-taking it is a minute in the wizard — cheaper than the
        // dialog everyone clicks through would ever be worth.
        await api("api/calibrate/profile/" +
          encodeURIComponent(row.dataset.entity), { method: "DELETE" });
      }
      loadProfiles();
    } catch (error) {
      row.querySelector(".row-main span").textContent = "failed: " + error.message;
    }
  });

  $("btnCalStop").addEventListener("click", async () => {
    const entityId = $("calPlayer").value;
    const status = $("calStatus") || $("playbackCheck");
    if (!entityId) return;
    try {
      await post("api/calibrate/stop", { media_player: entityId });
    } catch (error) {
      if (status) status.textContent = "could not stop it: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // Lab: the report
  // ------------------------------------------------------------------
  // Every measurement the Lab holds, as soon as the tab has it: the bulbs
  // that have been checked (with the numbers behind their verdict) and the
  // switch lights timed through Home Assistant. It used to be raw JSON
  // behind a Refresh press and said "Run some probes first" beside a list
  // of bulbs already checked. With nothing of a kind measured, it says
  // which check fills that part in.
  async function renderLabReport() {
    const box = $("labReport");
    let report;
    try {
      report = await api("api/lab/report");
    } catch (error) {
      box.innerHTML = "";
      const failed = document.createElement("p");
      failed.className = "muted";
      failed.textContent = "Could not read the measurements: " + error.message;
      box.appendChild(failed);
      return;
    }
    box.innerHTML = "";
    const line = (text, cls) => {
      const p = document.createElement("p");
      p.className = cls || "small";
      p.textContent = text;
      box.appendChild(p);
      return p;
    };
    const row = (name, numbers) => {
      const r = document.createElement("div");
      r.className = "row slim";
      r.innerHTML = '<div class="row-main"><strong></strong>' +
        '<span class="row-note"></span></div>';
      r.querySelector("strong").textContent = name;
      r.querySelector(".row-note").textContent = numbers;
      box.appendChild(r);
    };
    const bulbs = report.lifx || [];
    const checked = bulbs.filter((b) => b.rtt && b.rtt.p50_ms !== undefined);
    const head = document.createElement("h4");
    head.textContent = "LIFX bulbs";
    box.appendChild(head);
    if (!bulbs.length) {
      line("No bulbs found yet: Discover bulbs above finds them, then Check " +
        "times each one.", "muted small");
    } else if (!checked.length) {
      line("None of " + bulbs.length + " checked yet: Check on a bulb above, " +
        "or Check all unchecked, times the echo every cue is timed from.",
      "muted small");
    } else {
      line(checked.length + " of " + bulbs.length + " checked. Typical and " +
        "slowest echo, and messages lost:", "muted small");
      for (const bulb of checked) {
        const rtt = bulb.rtt;
        const lost = Math.round((rtt.loss || 0) * 100);
        row(bulb.label || bulb.serial, Math.round(rtt.p50_ms) + " ms typical · " +
          Math.round(rtt.p95_ms) + " ms slowest · " +
          (lost ? lost + "% lost" : "none lost"));
      }
    }
    const aux = Object.values(report.ha_service_calls || {})
      .filter((r) => r && r.p50_ms !== undefined);
    const auxHead = document.createElement("h4");
    auxHead.textContent = "Switch lights through Home Assistant";
    box.appendChild(auxHead);
    if (!aux.length) {
      line("None measured yet: Measure latency under Aux lights times one.",
        "muted small");
    }
    for (const result of aux) {
      row(speakerName({ entity_id: result.entity_id }), Math.round(result.p50_ms) + " ms typical · " +
        Math.round(result.max_ms) + " ms slowest" + (result.timeouts
        ? " · " + result.timeouts + " did not answer" : ""));
    }
  }

  // ------------------------------------------------------------------
  // What the lights are doing right now.
  //
  // One poller for the whole panel, because "is a show running" has one
  // answer and three buttons used to guess at it separately. A Stop
  // button that is always there is a button nobody trusts: it renders
  // only while the add-on says a run is actually in progress, which is
  // `active` in the state file — the conductor's own answer, not a
  // string comparison against the words that happen to mean running.
  // ------------------------------------------------------------------
  const showState = { data: { status: "idle", active: false }, timer: null };
  const stopButtons = ["btnShowStop", "btnPartyStop", "btnSyncStop"];

  function renderRunState() {
    const state = showState.data || {};
    const running = Boolean(state.active);
    for (const id of stopButtons) {
      const button = $(id);
      if (button) button.hidden = !running;
    }
    const live = $("partyLive");
    if (live) live.hidden = !running;
    // The Shows tab gets the same trim while anything runs — sync is
    // judged wherever you happen to be standing when you notice it.
    for (const id of ["btnShowNudgeLater", "btnShowNudgeEarlier"]) {
      const button = $(id);
      if (button) button.hidden = !running;
    }
    const showReadout = $("showNudgeReadout");
    if (showReadout) {
      const trim = Number((state.nudge_ms) || 0);
      showReadout.textContent = running && trim
        ? "trim " + (trim > 0 ? "+" : "") + trim + "ms" : "";
    }
    // A run that ended by itself says why, once, where the buttons are.
    const why = running ? "" : state.error || state.playback_warning || "";
    if (why && why !== showState.said) {
      $("partyStatus").textContent = "⚠ " + why;
      $("showStatus").textContent = "⚠ " + why;
    }
    showState.said = why;
    if (!running) {
      partyView.hash = null;
      return;
    }
    const bits = [];
    if (state.party) bits.push(state.party);
    if (state.track) bits.push("♪ " + state.track);
    if (state.queue_left > 1) {
      bits.push((state.queue_left - 1) + " more after this");
    }
    if (state.playback_warning) bits.push("⚠ " + state.playback_warning);
    $("partyNow").textContent = bits.join(" · ");
    const upNext = state.up_next || [];
    $("partyUpNext").textContent = upNext.length
      ? "Up next: " + upNext.join(" · ")
      : "";
    const trimmed = Number(state.nudge_ms || 0);
    $("nudgeReadout").textContent = trimmed
      ? "trimmed " + (trimmed > 0 ? "+" : "") + trimmed + "ms"
      : "";
    $("btnNudgeKeep").hidden = !trimmed;
    // Transport is a queue's, not a show's: a single show has nothing to
    // skip to, so the buttons render only while a party is running.
    const isParty = state.status === "party";
    for (const id of ["btnPartyPrev", "btnPartyNext"]) {
      const button = $(id);
      if (button) button.hidden = !isParty;
    }
    partyFollowLive(state);
  }

  // -- the party's live picture -----------------------------------------
  //
  // The same three ingredients the show editor uses, pointed at whatever
  // is playing right now: the waveform (with the analyser's sections and
  // drops), the floor of dots, and the conductor's own position stamps,
  // advanced locally between polls so the playhead moves through quiet
  // stretches instead of lurching cue to cue. The frames come from the
  // show outline — the compiler's own walk — so the dots on screen are
  // the colours the room is being sent, not a second opinion about them.
  const partyView = { hash: null, wave: null, outline: null, anchor: null,
                      lastStamp: null };

  async function partyFollowLive(state) {
    const hash = state.track_hash;
    if (!hash) return;
    // Re-anchor only when the stamp MOVED. The conductor stamps position
    // as it dispatches cues and not otherwise, so through a quiet stretch
    // or the outro the same number arrives on every poll — re-anchoring
    // to it snaps the playhead backwards to where the last cue was, over
    // and over, which is the exact lurch the local advance exists to
    // avoid.
    if (typeof state.position_s === "number" &&
        state.position_s !== partyView.lastStamp) {
      partyView.lastStamp = state.position_s;
      partyView.anchor = { at: performance.now(), position: state.position_s };
    }
    if (partyView.hash !== hash) {
      partyView.hash = hash;
      partyView.wave = null;
      partyView.outline = null;
      partyView.lastStamp = null;
      // Fetched once per track, not per poll: the song does not change
      // mid-song, and the outline simulates the whole show.
      try {
        partyView.wave = await api("api/track/" + hash + "/waveform");
      } catch (ignored) { /* the floor still works without the song */ }
      try {
        partyView.outline = await post("api/show/" + hash + "/outline", {});
      } catch (ignored) { /* the song still works without the floor */ }
    }
    partyPaint();
  }

  function partyPosition() {
    if (!partyView.anchor) return 0;
    return partyView.anchor.position +
      (performance.now() - partyView.anchor.at) / 1000;
  }

  function partyPaint() {
    const state = showState.data || {};
    if (!state.active || partyView.hash !== state.track_hash) return;
    const position = partyPosition();
    const wave = partyView.wave;
    if (wave && wave.duration_s) {
      paintWave($("partyWave"), wave,
                Math.min(1, Math.max(0, position / wave.duration_s)));
    }
    const outline = partyView.outline;
    if (outline && outline.columns && outline.columns.length) {
      const column = Math.min(outline.columns.length - 1, Math.max(0,
        Math.floor(position / (outline.seconds_per_column || 1))));
      // The outline simulates the WHOLE compiled show; a party may only
      // be driving some of the room (conductor.filter_cues, at dispatch).
      // Excluded lights are dropped from the picture, because a dot
      // dancing on screen while its bulb sits still in the room is a
      // second opinion — the one thing this view promises not to be.
      const allow = state.allow || [];
      let fixtures = outline.fixtures;
      let frame = outline.columns[column];
      let key = "party:" + partyView.hash;
      if (allow.length) {
        const keep = outline.fixtures
          .map((fixture, i) => [fixture, i])
          .filter(([fixture]) => allow.includes(fixture.id));
        fixtures = keep.map(([fixture]) => fixture);
        frame = keep.map(([, i]) => frame[i]);
        key += ":" + allow.length;
      }
      paintFloor($("partyFloor"), fixtures, frame, key);
    }
  }

  // Between polls the playhead keeps moving from the last anchor — same
  // interpolation the editor's live follow does, for the same reason.
  setInterval(() => {
    if (document.hidden) return;
    // The element being un-hidden is not the tab being in front: pane
    // visibility is a class on the pane, and a canvas repaint five times
    // a second behind another tab is heat with no audience.
    if (!document.getElementById("pane-party").classList.contains("active")) {
      return;
    }
    const state = showState.data || {};
    if (state.active && !$("partyLive").hidden) partyPaint();
  }, 200);

  $("btnPartyPrev").addEventListener("click", () => partySkip(-1));
  $("btnPartyNext").addEventListener("click", () => partySkip(1));

  async function partySkip(step) {
    try {
      await post("api/party/skip", { step });
      $("partyStatus").textContent = step > 0
        ? "Skipping to the next track…" : "Going back a track…";
    } catch (error) {
      $("partyStatus").textContent = error.message;
    }
  }

  $("btnNudgeLater").addEventListener("click", () => partyNudge(-25));
  $("btnNudgeEarlier").addEventListener("click", () => partyNudge(25));
  $("btnShowNudgeLater").addEventListener("click", () => partyNudge(-25));
  $("btnShowNudgeEarlier").addEventListener("click", () => partyNudge(25));

  async function partyNudge(ms) {
    try {
      const result = await post("api/show/nudge", { ms });
      $("nudgeReadout").textContent = result.nudge_ms
        ? "trimmed " + (result.nudge_ms > 0 ? "+" : "") + result.nudge_ms + "ms"
        : "";
      $("btnNudgeKeep").hidden = !result.nudge_ms;
    } catch (error) {
      $("partyStatus").textContent = error.message;
    }
  }

  // The nudge, measured instead of guessed. Same recording plumbing as
  // the calibration wizard — clocks mapped via ping, raw mic (no echo
  // cancellation: the music IS the signal), 16-bit wav up — but the
  // reference it is matched against is the playing song itself, so the
  // answer comes back as "the room is Xms off" and is applied whole.
  $("btnAutoSync").addEventListener("click", async () => {
    const status = $("autoSyncStatus");
    const button = $("btnAutoSync");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      status.textContent = "This browser won't share the microphone here " +
        "(it usually needs HTTPS) — use the nudge buttons instead.";
      return;
    }
    button.disabled = true;
    try {
      const offset = await clockOffset();
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      const context = new (window.AudioContext || window.webkitAudioContext)();
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      let recordStartClient = null;
      processor.onaudioprocess = (event) => {
        if (recordStartClient === null) {
          recordStartClient = Date.now() -
            (event.inputBuffer.length / context.sampleRate) * 1000;
        }
        chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(context.destination);
      for (let s = 4; s > 0; s--) {
        status.textContent = "Listening to the room… " + s + "s";
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      processor.disconnect();
      source.disconnect();
      stream.getTracks().forEach((track) => track.stop());
      context.close();
      status.textContent = "Matching against the song…";
      const wav = floatTo16BitWav(chunks, context.sampleRate);
      const result = await post("api/show/autosync", {
        wav_b64: bufferToBase64(wav),
        record_start_epoch_ms: recordStartClient + offset,
      });
      const ms = Math.round(result.delta_ms);
      status.textContent = Math.abs(ms) < 25
        ? "In tune — the room was only " + Math.abs(ms) + "ms off."
        : "Heard the room " + Math.abs(ms) + "ms " +
          (ms > 0 ? "ahead of" : "behind") + " the lights — shifted them " +
          "to match. Keep this trim saves it for every show.";
      $("nudgeReadout").textContent = result.nudge_ms
        ? "trimmed " + (result.nudge_ms > 0 ? "+" : "") +
          result.nudge_ms + "ms"
        : "";
      $("btnNudgeKeep").hidden = !result.nudge_ms;
    } catch (error) {
      status.textContent = "Failed: " + error.message;
    } finally {
      button.disabled = false;
    }
  });

  $("btnNudgeKeep").addEventListener("click", async () => {
    try {
      const result = await post("api/show/nudge/keep", {});
      $("partyStatus").textContent = "Kept: " + result.entity_id +
        " now plays lights at " + result.effective_offset_ms +
        "ms — every future show starts in tune.";
      $("nudgeReadout").textContent = "";
      $("btnNudgeKeep").hidden = true;
    } catch (error) {
      $("partyStatus").textContent = error.message;
    }
  });

  async function pollRunState() {
    try {
      showState.data = await api("api/show/state");
    } catch (error) {
      // A transient failure is not news, and blanking the buttons on one
      // missed poll would make Stop flicker mid-party.
      return;
    }
    renderRunState();
    edFollowLiveShow();
  }

  // While a show is actually playing, the editor's playhead follows the
  // room rather than the preview.
  //
  // The conductor stamps `position_s` as it dispatches, so the value is
  // exact but arrives in steps — every cue during a busy scene, and not at
  // all through a quiet one. Sitting on it would make the playhead lurch
  // and then freeze, so it is treated as an anchor and advanced locally
  // between polls: the same trick the show clock itself uses, for the same
  // reason. A poll that moves the anchor backwards (a restart, a different
  // track) re-anchors instead of interpolating toward it.
  function edFollowLiveShow() {
    const state = showState.data || {};
    const live = state.active && typeof state.position_s === "number" &&
      ed.hash && state.track_hash === ed.hash;
    if (!live) {
      if (ed.following) {
        ed.following = false;
        edPlay(false);
      }
      return;
    }
    if (!ed.following) {
      ed.following = true;
      ed.liveStamp = null;
      edPlay(false);  // the room is the clock now, not the animation loop
    }
    // Re-anchor only when the stamp MOVED — the same guard
    // partyFollowLive has, for the same reason: the conductor stamps
    // position as it dispatches cues and not otherwise, so through a
    // quiet stretch the identical number arrives on every poll, and
    // re-anchoring to it snapped the playhead backwards 2.5 seconds,
    // over and over, exactly where the show goes still.
    if (state.position_s !== ed.liveStamp) {
      ed.liveStamp = state.position_s;
      ed.liveAnchor = { at: performance.now(), position: state.position_s };
      edSeek(state.position_s);
    }
  }

  // Between polls, keep the playhead moving from the last anchor.
  setInterval(() => {
    if (!ed.following || !ed.liveAnchor) return;
    const elapsed = (performance.now() - ed.liveAnchor.at) / 1000;
    edSeek(ed.liveAnchor.position + elapsed, false);
  }, 100);

  function watchRunState() {
    if (showState.timer) return;
    pollRunState();
    showState.timer = setInterval(() => {
      if (!document.hidden) pollRunState();
    }, 2500);
  }
  watchRunState();

  // ------------------------------------------------------------------
  // Light Map: add found bulbs, by room
  //
  // A bulb on the map plays in every show. The press that put all 49
  // found bulbs on it said neither where they were nor that, so the found
  // bulbs are listed by their Home Assistant room (one closed fold each,
  // with a tick for the room, as Test mode's bulbs are) and only what is
  // ticked is added, in its room as its zone. Nothing is ticked to start.
  // ------------------------------------------------------------------
  const NO_ROOM = "No room in Home Assistant";
  async function loadBulbCandidates() {
    const rooms = $("bulbRooms");
    const roles = $("bulbRole");
    let body;
    const lead = $("bulbAddLead");
    try {
      body = await api("api/map/candidates");
    } catch (error) {
      // Said in words, with the way out: nothing can be ticked or added
      // until the list loads, and the next try is one tap away.
      rooms.innerHTML = "";
      $("bulbAddRow").hidden = true;
      lead.textContent = "The found bulbs could not be loaded, so none can " +
        "be added right now. " + error.message.charAt(0).toUpperCase() +
        error.message.slice(1);
      const again = document.createElement("button");
      again.type = "button";
      again.className = "btn small bulb-retry";
      again.textContent = "Try again";
      again.addEventListener("click", () => {
        again.disabled = true;
        again.textContent = "Trying…";
        loadBulbCandidates();
      });
      lead.append(" ", again);
      return;
    }
    const was = new Set(Array.from(
      rooms.querySelectorAll("input[data-serial]:checked"))
      .map((input) => input.dataset.serial));
    const opened = new Set(Array.from(rooms.querySelectorAll(".sync-group[open]"))
      .map((g) => g.dataset.zone));
    const candidates = body.candidates || [];
    if (!roles.options.length) {
      for (const role of body.roles || []) {
        const option = document.createElement("option");
        option.value = role;
        option.textContent = role;
        option.selected = role === "lamp";
        roles.appendChild(option);
      }
    }
    rooms.innerHTML = "";
    $("bulbAddRow").hidden = !candidates.length;
    if (!candidates.length) {
      $("bulbAddLead").textContent = body.discovered
        ? "Every found bulb is on the map."
        : "No bulbs found yet: Lab › Discover bulbs finds them.";
      bulbAddCount();
      return;
    }
    const n = candidates.length;
    $("bulbAddLead").textContent = n + (n === 1 ? " found bulb is" :
      " found bulbs are") + " not on the map and play in no show. Tick a " +
      "room or a bulb to add it; it joins the map in its room.";
    drawBulbGroups(rooms, roomGroups(candidates), (serial) => was.has(serial),
      "Every found bulb in ");
    bulbAddCount();
  }

  // Bulbs by their Home Assistant room (`area`), rooms in order and the
  // bulbs with none last. Light Map's Add lights and Test mode both list
  // bulbs this way, so a tick is a room somebody can name.
  function roomGroups(bulbs) {
    const groups = new Map();
    for (const bulb of bulbs) {
      const room = String(bulb.area || "").trim();
      if (!groups.has(room)) groups.set(room, []);
      groups.get(room).push({ ...bulb, room });
    }
    return Array.from(groups.keys()).sort((x, y) =>
      (x === "") - (y === "") || x.localeCompare(y))
      .map((room) => ({ key: "room:" + room, name: room || NO_ROOM,
        bulbs: groups.get(room) }));
  }

  // Groups of bulbs as closed folds, each with a tick for the whole group
  // in its own 44px label (so a thumb aimed at it ticks the group rather
  // than opening the fold), and a tick per bulb. A fold that was open
  // stays open across a redraw. `ticked(serial)` says which start ticked.
  function drawBulbGroups(box, groups, ticked, everyIn) {
    const opened = new Set(Array.from(box.querySelectorAll(".sync-group[open]"))
      .map((g) => g.dataset.zone));
    box.innerHTML = "";
    for (const entry of groups) {
      const group = document.createElement("details");
      group.className = "sync-group";
      group.dataset.zone = entry.key;
      group.open = opened.has(entry.key);
      const head = document.createElement("summary");
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.className = "sync-group-tick";
      tick.setAttribute("aria-label", everyIn + entry.name);
      const hit = document.createElement("label");
      hit.className = "sync-group-hit";
      hit.appendChild(tick);
      const title = document.createElement("span");
      title.className = "sync-group-name";
      title.textContent = entry.name;
      const count = document.createElement("span");
      count.className = "muted small sync-group-count";
      const fold = document.createElement("span");
      fold.className = "fold-label";
      fold.dataset.show = "Show";
      fold.dataset.hide = "Hide";
      head.append(hit, title, count, fold);
      const list = document.createElement("div");
      list.className = "fx-fixtures";
      group.append(head, list);
      for (const bulb of entry.bulbs) {
        const label = document.createElement("label");
        label.className = "fx-fixture";
        const check = document.createElement("input");
        check.type = "checkbox";
        check.dataset.serial = bulb.serial;
        if (bulb.room !== undefined) check.dataset.room = bulb.room;
        check.checked = ticked(bulb.serial);
        const text = document.createElement("span");
        text.textContent = bulb.label || bulb.serial;
        label.append(check, text);
        list.appendChild(label);
      }
      box.appendChild(group);
    }
  }

  // Each group's tick follows its bulbs (ticked when all are, half-ticked
  // when some are) and its count says how many: "3 of 9 ticked", or how
  // many there are while none is.
  function countBulbGroups(box) {
    for (const group of box.querySelectorAll(".sync-group")) {
      const boxes = Array.from(group.querySelectorAll("input[data-serial]"));
      const ticked = boxes.filter((input) => input.checked).length;
      const tick = group.querySelector(".sync-group-tick");
      tick.checked = ticked === boxes.length;
      tick.indeterminate = ticked > 0 && ticked < boxes.length;
      group.querySelector(".sync-group-count").textContent = ticked
        ? ticked + " of " + boxes.length + " ticked" : String(boxes.length);
    }
  }

  // A group's own tick ticks or unticks every bulb in it.
  function tickBulbGroup(event) {
    const tick = event.target.closest(".sync-group-tick");
    if (!tick) return;
    for (const input of tick.closest(".sync-group")
      .querySelectorAll("input[data-serial]")) {
      input.checked = tick.checked;
    }
  }

  // Each room's count and tick follow its bulbs; the button and the line
  // under it say how many will be added, and that they will play in every
  // show.
  function bulbAddCount() {
    const rooms = $("bulbRooms");
    const all = Array.from(rooms.querySelectorAll("input[data-serial]"));
    countBulbGroups(rooms);
    const on = all.filter((input) => input.checked).length;
    const button = $("btnAddBulbs");
    button.disabled = !on;
    button.textContent = on ? "Add " + on + " to the map" : "Add to the map";
    const note = $("bulbAddNote");
    note.hidden = !on;
    note.textContent = on === all.length && on > 1
      ? "All " + on + " found bulbs will play in every show."
      : on === 1 ? "This light will play in every show."
        : "These " + on + " lights will play in every show.";
  }

  $("bulbRooms").addEventListener("change", (event) => {
    tickBulbGroup(event);
    bulbAddCount();
  });

  $("btnAddBulbs").addEventListener("click", async () => {
    const ticked = Array.from(
      $("bulbRooms").querySelectorAll("input[data-serial]:checked"));
    if (!ticked.length) return;
    const zones = {};
    for (const input of ticked) {
      if (input.dataset.room) zones[input.dataset.serial] = input.dataset.room;
    }
    const button = $("btnAddBulbs");
    button.disabled = true;
    try {
      const result = await post("api/map/import-lifx", {
        serials: ticked.map((input) => input.dataset.serial),
        zones, role: $("bulbRole").value,
      });
      $("mapStatus").textContent = result.added
        ? result.added + (result.added === 1 ? " light" : " lights") +
          " added in the middle of the map: drag each where it is in the room."
        : "Nothing new to add.";
      for (const input of ticked) input.checked = false;
      await Promise.all([loadMap(), loadBulbCandidates()]);
      $("mapStatus").scrollIntoView({ block: "nearest" });
    } catch (error) {
      $("mapStatus").textContent = error.message;
      bulbAddCount();
    }
  });

  // ------------------------------------------------------------------
  // Effects: the builder
  // ------------------------------------------------------------------
  const fxState = {
    catalog: [], byType: {}, fixtures: [], palettes: [], presets: [],
    select: null,
    orders: [], alignments: [], roles: [], zones: [], defaultOrder: "",
    selection: new Set(), params: {}, preview: null, playing: false,
    frame: 0, raf: null, lastTick: 0,
  };

  // HSV (what a bulb takes) to a CSS colour (what a screen takes). The
  // conversion is here rather than server-side because the preview frames
  // ARE bulb colours — turning them into CSS on the way out would mean
  // the picture and the packets stopped being the same numbers.
  function hsvCss(hue, sat, val) {
    const l = val * (1 - sat / 2);
    const s = (l === 0 || l === 1) ? 0 : (val - l) / Math.min(l, 1 - l);
    return "hsl(" + Math.round(hue) + " " + Math.round(s * 100) + "% " +
      Math.round(l * 100) + "%)";
  }

  function fxSpec() {
    return fxState.byType[$("fxType").value] || null;
  }

  // The parameter form, from the catalog. Shared by the Effects tab and
  // the show editor's effect dialog: two places build this form, and a
  // second implementation of "what a strobe's controls are" would drift
  // from the catalog the moment a parameter's range changed.
  // A parameter's key is what the script file says ("step_beats"); the form
  // says what it does, with its unit. A key that is not here yet (a new
  // effect's) still reads as words, its unit taken from its suffix.
  const PARAM_WORDS = {
    attack_ms: ["Rise time", "ms"], background: ["Brightness of the rest"],
    band: ["Listens to"], beats: ["Length", "beats"],
    blackout_before_ms: ["Dark before it", "ms"], bounce: ["Bounce back and forth"],
    brightness: ["Brightness"], ceiling: ["Brightest it gets"],
    colour_step: ["New colour on every step"], count: ["How many"],
    curve: ["Curve"], cycles_per_cue: ["Pulses per message"],
    decay_beats: ["Fade out", "beats"], decay_ms: ["Fade out", "ms"],
    depth: ["How deep it dips"], desaturate: ["Flash in white"],
    duty: ["Time spent on"], every_beats: ["Every", "beats"],
    fade_ms: ["Fade time", "ms"], flash_beats: ["Flash length", "beats"],
    flashes: ["Flashes"], floor: ["Dimmest it gets"], follow: ["Follows"],
    follow_strength: ["Brighter on louder hits"],
    from_brightness: ["Start brightness"], gamma: ["Response curve"],
    groups: ["Groups"], hold: ["Hold the colour between notes"],
    hold_ms: ["Hold", "ms"], hue_shift: ["Colour shift", "degrees"],
    hue_spread: ["Colour spread", "degrees"], hz: ["Flashes per second"],
    level: ["Level"], min_gap_beats: ["Least time between", "beats"],
    min_strength: ["Quietest hit it answers"], minor_shift: ["Shift in a minor key", "degrees"],
    offset_beats: ["Starts late by", "beats"], peak: ["Peak brightness"],
    period_beats: ["One round takes", "beats"], repeats: ["Repeats"],
    rotate: ["Rotate by", "lights"], saturate: ["Deepen the colour as it climbs"],
    saturation: ["Colour strength"], seed: ["Shuffle number"],
    shape: ["Shape"], span: ["Reach"], spread: ["Colours across lights"],
    spread_deg: ["Colour spread", "degrees"], stagger: ["One more light each step"],
    stagger_beats: ["Delay between lights", "beats"], state: ["Switch"],
    step_beats: ["Step length", "beats"], steps: ["Steps"],
    steps_per_period: ["Steps per round"], strength: ["Strength"],
    to_brightness: ["End brightness"], to_saturation: ["End colour strength"],
    voices: ["Notes at once"], white: ["White light"], width: ["Lights lit at once"],
  };
  function paramWords(name) {
    if (PARAM_WORDS[name]) return PARAM_WORDS[name];
    const unit = /_ms$/.test(name) ? "ms" : /_beats$/.test(name) ? "beats" : "";
    const words = name.replace(/_(ms|beats)$/, "").replace(/_/g, " ");
    return [words.charAt(0).toUpperCase() + words.slice(1), unit];
  }

  function renderParamControls(box, spec, values) {
    box.innerHTML = "";
    if (!spec) return;
    for (const param of spec.params) {
      const [words, unit] = paramWords(param.name);
      const label = document.createElement("label");
      label.className = "fx-param";
      const name = document.createElement("span");
      name.textContent = words;
      let input;
      if (param.kind === "bool") {
        // A tick box beside its sentence, like every other switch on the
        // panel — not a sentence with a lone box under it.
        label.classList.add("fx-param-flag");
        input = document.createElement("input");
        input.type = "checkbox";
        input.checked = Boolean(values[param.name] ?? param.default);
      } else if (param.kind === "choice") {
        input = document.createElement("select");
        for (const option of param.options) {
          const el = document.createElement("option");
          el.value = option;
          el.textContent = option.replace(/_/g, " ");
          el.selected = option === (values[param.name] ?? param.default);
          input.appendChild(el);
        }
      } else {
        input = document.createElement("input");
        input.type = "number";
        input.min = param.min;
        input.max = param.max;
        input.step = param.kind === "int" ? 1 : 0.05;
        input.value = values[param.name] ?? param.default;
        const range = document.createElement("span");
        range.className = "muted";
        range.textContent = " (" + param.min + "–" + param.max +
          (unit ? " " + unit : "") + ")";
        name.appendChild(range);
      }
      input.dataset.param = param.name;
      input.dataset.kind = param.kind;
      if (param.kind === "bool") {
        label.appendChild(input);
        label.appendChild(name);
      } else {
        label.appendChild(name);
        label.appendChild(input);
      }
      box.appendChild(label);
    }
  }

  function readParamControls(box) {
    const params = {};
    for (const input of box.querySelectorAll("[data-param]")) {
      if (input.dataset.kind === "bool") {
        params[input.dataset.param] = input.checked;
      } else if (input.dataset.kind === "choice") {
        params[input.dataset.param] = input.value;
      } else {
        params[input.dataset.param] = Number(input.value);
      }
    }
    return params;
  }

  function renderFxParams() {
    const spec = fxSpec();
    if (spec) $("fxBlurb").textContent = spec.blurb;
    renderParamControls($("fxParams"), spec, fxState.params);
  }

  function readFxParams() {
    return readParamControls($("fxParams"));
  }

  function currentEffect() {
    const spec = fxSpec();
    return {
      type: $("fxType").value,
      name: $("fxName").value || (spec ? spec.label.toLowerCase() : "effect"),
      order: $("fxOrder").value,
      align: $("fxAlign").value,
      respect_roles: $("fxRespectRoles").checked,
      // The tick boxes are ids, but an effect's select is not only ids.
      // A generated effect (or a preset) that says "every candle" has to
      // STAY "every candle" — flattening it to the four candles that exist
      // today is wrong the moment a fifth is added, and it is the same
      // quiet rewrite the show editor's dialog was fixed for. Ticking any
      // box is what hands the selection back to the ids.
      select: fxState.select || { ids: Array.from(fxState.selection) },
      params: readFxParams(),
    };
  }

  // A kept select (roles, zones) stops being the answer the moment somebody
  // uses the tick boxes: from then on the ticks ARE the selection, which is
  // what they look like they are.
  function fxTakeSelection() {
    fxState.select = null;
    renderFxFixtures();
    renderFxSelectNote();
  }

  // The lights the effect in the form drives, by the rules the server's
  // `resolve_fixtures` (director/effects.py) uses, from the data the
  // catalog serves: a light effect never drives a switch and a switch
  // effect nothing else; a harsh effect (chase, strobe…) leaves out a role
  // that does not pulse (candles) unless role manners are off; nothing
  // ticked is every light that is left. Kept in step with that function.
  function fxDriven() {
    const effect = currentEffect();
    const spec = fxSpec();
    if (!spec) return null;
    const rules = fxState.roleRules || {};
    const key = (text) => String(text || "").trim().toLowerCase();
    const select = effect.select || {};
    const ids = new Set(select.ids || []);
    const roles = new Set((select.roles || []).map(key));
    const zones = new Set((select.zones || []).map(key));
    const exclude = new Set(select.exclude || []);
    const named = ids.size || roles.size || zones.size;
    const isSwitch = (f) => Boolean((rules[f.role] || {}).switch);
    return fxState.fixtures.filter((f) => {
      if (exclude.has(f.id)) return false;
      if (isSwitch(f) !== (spec.channel === "switch")) return false;
      if (named && !(ids.has(f.id) || roles.has(key(f.role)) ||
                     zones.has(key(f.zone)))) return false;
      if (effect.respect_roles && spec.channel === "light" && spec.harsh &&
          (rules[f.role] || {}).pulses === false) return false;
      return true;
    });
  }

  // Run it on the lights says how many lights it will drive, because on a
  // phone it comes before the card where they are chosen; the line under
  // it says which, and why a ticked light is left out.
  function fxLiveLabel() {
    const driven = fxDriven();
    if (!driven) return;
    const lights = fxState.fixtures.length;
    // A preview of exactly what is in the form counted the lights that got
    // something to do, and Run sends that same render; before one, a
    // melody or harmony effect drives the lights its tune reaches, so the
    // cast is "up to".
    const counted = fxState.previewDriven &&
      fxState.previewDriven.key === JSON.stringify(previewBody())
      ? fxState.previewDriven.count : null;
    const spec0 = fxSpec();
    $("btnFxLive").textContent = "💡 Run it on " + (counted !== null
      ? plural(counted, "light", "lights")
      : (spec0.needs_music && driven.length > 1 ? "up to " : "") +
        plural(driven.length, "light", "lights"));
    $("btnFxLive").disabled = !lights || !driven.length;
    const chosen = fxState.select || fxState.selection.size;
    const spec = fxSpec();
    const which = chosen
      ? "the lights chosen under Which lights, below"
      : "every light on the map it suits, since none is ticked under " +
        "Which lights, below";
    const left = chosen && fxState.selection.size > driven.length
      ? " " + plural(fxState.selection.size - driven.length,
        "ticked light is", "ticked lights are") + " left out: " +
        (spec.channel === "switch"
          ? "this effect switches party lights and lasers only."
          : "this effect does not drive switches" +
            (spec.harsh && $("fxRespectRoles").checked
              ? " or lights whose role keeps them calm (candles)." : "."))
      : "";
    $("fxLiveNote").textContent = driven.length
      ? "Plays it on the real lights now — " + which + " — and they go " +
        "back to how they were when it ends." + left
      : "Nothing to run: none of " + (chosen ? "the ticked lights" :
        "the lights on the map") + " is one this effect drives." + left;
  }

  function renderFxSelectNote() {
    fxLiveLabel();
    const box = $("fxSelectNote");
    if (!box) return;
    if (!fxState.select) {
      // Nothing ticked is not nothing chosen: an empty list drives every
      // light, which is the effect's own rule, so the card says so.
      box.textContent = fxState.fixtures.length && !fxState.selection.size
        ? "None ticked: this effect drives every light on the map it suits." : "";
      return;
    }
    box.textContent = "This effect selects: " +
      edDescribeSelect(fxState.select) +
      " — the ticks below show which lights that is right now. Tick anything " +
      "to replace it with a fixed list.";
  }

  function renderFxFixtures() {
    const box = $("fxFixtures");
    box.innerHTML = "";
    if (!fxState.fixtures.length) {
      box.innerHTML = '<p class="muted">No lights on the map yet — the ' +
        "Light Map tab is where an effect gets something to drive.</p>";
      return;
    }
    // Sorted for reading only: the selection keeps the order it was
    // ticked in, which is what an effect that travels "as listed" follows.
    for (const fixture of fxState.fixtures.slice().sort(byZoneThenName)) {
      const label = document.createElement("label");
      label.className = "fx-fixture" +
        (fixture.reachable === false ? " unreachable" : "");
      const box2 = document.createElement("input");
      box2.type = "checkbox";
      box2.dataset.id = fixture.id;
      box2.checked = fxState.selection.has(fixture.id);
      const text = document.createElement("span");
      text.textContent = fixture.label + " · " + fixture.role +
        (fixture.zone ? " · " + fixture.zone : "") +
        (fixture.reachable === false ? " · unreachable" : "");
      label.appendChild(box2);
      label.appendChild(text);
      box.appendChild(label);
    }
    renderFxSelectNote();
  }

  function renderFxQuick() {
    const box = $("fxRoleQuick");
    box.innerHTML = "";
    const groups = new Map();
    for (const fixture of fxState.fixtures) {
      groups.set(fixture.role, (groups.get(fixture.role) || 0) + 1);
    }
    for (const [role, count] of groups) {
      const button = document.createElement("button");
      button.className = "btn small";
      button.textContent = role + " (" + count + ")";
      button.dataset.role = role;
      box.appendChild(button);
    }
    // The Light Map's zones are groups too: "Kitchen (3)" ticks the
    // kitchen's lights, which is how an effect gets pointed at a room.
    const zones = new Map();
    for (const fixture of fxState.fixtures) {
      const zone = String(fixture.zone || "").trim();
      if (zone) zones.set(zone, (zones.get(zone) || 0) + 1);
    }
    for (const [zone, count] of Array.from(zones).sort()) {
      const button = document.createElement("button");
      button.className = "btn small";
      button.textContent = zone + " (" + count + ")";
      button.dataset.zone = zone;
      box.appendChild(button);
    }
  }

  $("fxRoleQuick").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-role], button[data-zone]");
    if (!button) return;
    const ids = fxState.fixtures.filter((f) => button.dataset.zone !== undefined
      ? String(f.zone || "").trim() === button.dataset.zone
      : f.role === button.dataset.role).map((f) => f.id);
    const allOn = ids.every((id) => fxState.selection.has(id));
    for (const id of ids) {
      if (allOn) fxState.selection.delete(id);
      else fxState.selection.add(id);
    }
    fxTakeSelection();
  });

  $("fxFixtures").addEventListener("change", (event) => {
    const box = event.target.closest("input[data-id]");
    if (!box) return;
    if (box.checked) fxState.selection.add(box.dataset.id);
    else fxState.selection.delete(box.dataset.id);
    fxTakeSelection();
  });

  $("btnFxAll").addEventListener("click", () => {
    for (const fixture of fxState.fixtures) fxState.selection.add(fixture.id);
    fxTakeSelection();
  });
  $("btnFxNone").addEventListener("click", () => {
    fxState.selection.clear();
    fxTakeSelection();
  });

  $("fxType").addEventListener("change", () => {
    fxState.params = {};
    renderFxParams();
    fxLiveLabel();
  });
  // Any change in the Adjust fold (role manners, numbers, palette) can
  // change what Run drives, or make the last preview's count out of date.
  for (const kind of ["input", "change"]) {
    $("fxAdjust").addEventListener(kind, fxLiveLabel);
  }

  async function loadEffects() {
    if (fxState.catalog.length) {
      // Fixtures can change while the tab is open (somebody adds a bulb),
      // and a builder listing lights that are gone is a builder that
      // silently drives nothing.
      await refreshFxFixtures();
      return;
    }
    try {
      const body = await api("api/effects/catalog");
      fxState.catalog = body.catalog || [];
      fxState.byType = {};
      for (const spec of fxState.catalog) fxState.byType[spec.type] = spec;
      fxState.fixtures = body.fixtures || [];
      fxState.palettes = body.palettes || [];
      fxState.orders = body.orders || [];
      fxState.roles = body.roles || [];
      fxState.roleRules = body.role_rules || {};
      fxState.defaultOrder = body.default_order || "x";
      fxState.zones = body.zones || [];
      fxState.alignments = body.alignments || [];
      fxState.presets = body.presets || [];
      fxEmptyState();

      const type = $("fxType");
      type.innerHTML = "";
      for (const spec of fxState.catalog) {
        const option = document.createElement("option");
        option.value = spec.type;
        option.textContent = spec.label + " — " + spec.channel;
        type.appendChild(option);
      }
      fillOptions($("fxOrder"), body.orders || []);
      fillOptions($("fxAlign"), body.alignments || []);
      const palette = $("fxPalette");
      palette.innerHTML = "";
      for (const entry of fxState.palettes) {
        const option = document.createElement("option");
        option.value = entry.name;
        option.textContent = entry.name;
        palette.appendChild(option);
      }
      palette.value = "club";
      type.value = "chase";
      renderFxParams();
      renderFxQuick();
      renderFxFixtures();
      renderPresets();
    } catch (error) {
      $("fxStatus").textContent = "could not load the effect list: " +
        error.message;
    }
  }

  async function refreshFxFixtures() {
    try {
      const body = await api("api/effects/catalog");
      const before = JSON.stringify(fxState.fixtures);
      fxState.fixtures = body.fixtures || [];
      // A preview counted the lights that were on the map then.
      if (JSON.stringify(fxState.fixtures) !== before) fxState.previewDriven = null;
      for (const id of Array.from(fxState.selection)) {
        if (!fxState.fixtures.some((f) => f.id === id)) {
          fxState.selection.delete(id);
        }
      }
      renderFxQuick();
      renderFxFixtures();
      fxEmptyState();
    } catch (error) { /* the builder keeps what it has */ }
  }

  // The preview card before there is a preview: what it needs, in words.
  // With no light on the map there is nothing to light, so it says so and
  // offers the Light Map; with lights, it says what Preview will show.
  // The floor, the strip and the time slider appear with the first preview.
  function fxEmptyState() {
    const have = fxState.preview && fxState.preview.frames &&
      fxState.preview.frames.length;
    const lights = (fxState.fixtures || []).length;
    $("fxEmpty").hidden = Boolean(have);
    $("fxFloor").hidden = !have;
    $("fxTimeline").hidden = !have;
    $("fxScrubRow").hidden = !have;
    // Play replays the preview on this screen, so it is there only once
    // there is a preview to replay.
    $("btnFxPlay").hidden = !have;
    $("btnFxPreview").disabled = !lights;
    $("btnFxLive").disabled = !lights;
    fxLiveLabel();
    $("btnFxToMap").hidden = Boolean(lights);
    $("fxEmptyText").textContent = lights
      ? "Press Preview to see this effect on your " +
        plural(lights, "light", "lights") + " here, before anything is sent " +
        "to them."
      : "No lights are on the Light Map yet, so there is nothing to " +
        "preview. Place your lights on the map first.";
  }
  $("btnFxToMap").addEventListener("click", () => {
    const tab = document.querySelector('.tab[data-tab="map"]');
    if (tab) tab.click();
  });

  // The time slider's readout: where in the preview the frame shown is.
  function fxScrubSay(index) {
    const preview = fxState.preview;
    if (!preview) return;
    const fps = preview.fps || 15;
    $("fxScrubAt").textContent = (index / fps).toFixed(1) + " s of " +
      (preview.frames.length / fps).toFixed(1) + " s";
  }

  function fillOptions(select, values) {
    select.innerHTML = "";
    for (const value of values) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value.replace(/_/g, " ");
      select.appendChild(option);
    }
  }

  function previewBody() {
    return {
      effects: [currentEffect()],
      bpm: Number($("fxBpm").value) || 120,
      duration_s: Number($("fxSeconds").value) || 12,
      palette_name: $("fxPalette").value,
    };
  }

  $("btnFxPreview").addEventListener("click", async () => {
    const status = $("fxStatus");
    status.textContent = "rendering…";
    try {
      const sent = JSON.stringify(previewBody());
      const body = await post("api/effects/preview", JSON.parse(sent));
      fxState.preview = body.preview;
      fxState.frame = 0;
      fxEmptyState();
      drawTimeline();
      drawFrame(0);
      $("fxScrub").max = String(Math.max(0, body.preview.frames.length - 1));
      $("fxScrub").value = "0";
      fxScrubSay(0);
      const cost = $("fxCost");
      cost.textContent = body.cues + " cues · peak " +
        body.peak_per_device_hz + "/s at one bulb (budget " +
        body.budget_hz + "/s)" +
        (body.effects[0] ? " · " + body.effects[0].fixtures + " lights driven"
          : "");
      cost.className = "cal-status" + (body.over_budget ? " warn" : "");
      fxState.previewDriven = body.effects[0]
        ? { key: sent, count: body.effects[0].fixtures } : null;
      fxLiveLabel();
      status.textContent = body.over_budget
        ? "Over the per-bulb message budget — it will not compile into a " +
          "show until it is slowed down or narrowed."
        : "";
      playPreview(true);
    } catch (error) {
      status.textContent = "preview failed: " + error.message;
    }
  });

  // The room, lit. Shared by the Effects bench and the show editor, because
  // they are the same picture of the same house — and because the dots have
  // three fiddly details (the clamp, the ring on a dark bulb, the name) that
  // a second copy would get subtly different.
  //
  // `key` is what tells the painter its dots are stale: the two surfaces
  // hold different casts, and a floor rebuilt only when it is empty would
  // keep the first tab's bulbs forever.
  function paintFloor(floor, fixtures, frame, key) {
    if (floor.dataset.built !== key) {
      floor.innerHTML = "";
      fixtures.forEach((fixture, i) => {
        const dot = document.createElement("div");
        dot.className = "map-dot preview-dot";
        dot.style.left = "clamp(24px, " + (fixture.x * 100) +
          "%, calc(100% - 24px))";
        dot.style.top = "clamp(24px, " + (fixture.y * 100) +
          "%, calc(100% - 42px))";
        dot.dataset.slot = String(i);
        const name = document.createElement("span");
        name.className = "dot-name";
        name.textContent = fixture.label;
        dot.appendChild(name);
        floor.appendChild(dot);
      });
      floor.dataset.built = key;
    }
    if (!frame) return;
    for (const dot of floor.querySelectorAll(".preview-dot")) {
      const colour = frame[Number(dot.dataset.slot)];
      if (!colour) continue;
      dot.style.background = hsvCss(colour[0], colour[1], colour[2]);
      // A bulb at 2% is off, and an unlit dot on a dark floor plan is
      // invisible — the ring is what keeps a dark light legible as a
      // light rather than as nothing.
      dot.style.boxShadow = "0 0 " + Math.round(4 + colour[2] * 26) +
        "px " + hsvCss(colour[0], colour[1], colour[2]);
    }
  }

  function drawFrame(index) {
    const preview = fxState.preview;
    if (!preview) return;
    paintFloor($("fxFloor"), preview.fixtures,
               preview.frames[Math.min(index, preview.frames.length - 1)],
               "bench:" + preview.fixtures.length);
  }

  function drawTimeline() {
    const preview = fxState.preview;
    const canvas = $("fxTimeline");
    if (!preview || !canvas.getContext) return;
    const rows = preview.fixtures.length || 1;
    const width = canvas.clientWidth || 800;
    const rowHeight = Math.max(10, Math.min(28, 220 / rows));
    canvas.width = width;
    canvas.height = Math.round(rows * rowHeight);
    const ctx = canvas.getContext("2d");
    const frames = preview.frames.length;
    const columnWidth = width / frames;
    for (let f = 0; f < frames; f += 1) {
      for (let r = 0; r < rows; r += 1) {
        const colour = preview.frames[f][r];
        ctx.fillStyle = hsvCss(colour[0], colour[1], colour[2]);
        ctx.fillRect(f * columnWidth, r * rowHeight,
                     Math.ceil(columnWidth), rowHeight - 1);
      }
    }
    canvas.dataset.rowHeight = String(rowHeight);
  }

  function drawPlayhead(index) {
    const canvas = $("fxTimeline");
    const preview = fxState.preview;
    if (!preview || !canvas.getContext) return;
    // Redrawing the whole strip every frame is cheap at these sizes and
    // means the playhead never leaves a trail behind it.
    drawTimeline();
    const ctx = canvas.getContext("2d");
    const x = (index / preview.frames.length) * canvas.width;
    ctx.fillStyle = "rgba(255,255,255,0.85)";
    ctx.fillRect(x, 0, 2, canvas.height);
  }

  function playPreview(start) {
    fxState.playing = Boolean(start);
    $("btnFxPlay").textContent = fxState.playing
      ? "⏸ Pause preview" : "▶ Play preview";
    if (fxState.raf) cancelAnimationFrame(fxState.raf);
    if (!fxState.playing || !fxState.preview) return;
    const fps = fxState.preview.fps || 15;
    fxState.lastTick = performance.now();
    const step = (now) => {
      if (!fxState.playing || !fxState.preview) return;
      const advance = Math.floor((now - fxState.lastTick) / (1000 / fps));
      if (advance > 0) {
        fxState.lastTick = now;
        fxState.frame = (fxState.frame + advance) %
          fxState.preview.frames.length;
        drawFrame(fxState.frame);
        drawPlayhead(fxState.frame);
        $("fxScrub").value = String(fxState.frame);
        fxScrubSay(fxState.frame);
      }
      fxState.raf = requestAnimationFrame(step);
    };
    fxState.raf = requestAnimationFrame(step);
  }

  $("btnFxPlay").addEventListener("click", () => playPreview(!fxState.playing));

  $("fxScrub").addEventListener("input", () => {
    if (!fxState.preview) return;
    playPreview(false);
    fxState.frame = Number($("fxScrub").value);
    fxScrubSay(fxState.frame);
    drawFrame(fxState.frame);
    drawPlayhead(fxState.frame);
  });

  $("btnFxLive").addEventListener("click", async () => {
    const status = $("fxStatus");
    status.textContent = "running it on the lights…";
    try {
      const result = await post("api/effects/preview-live", {
        ...previewBody(), label: currentEffect().name,
      });
      status.textContent = "Running on " + result.cues + " cues — the " +
        "lights go back to how they were when it ends.";
      pollRunState();
    } catch (error) {
      status.textContent = "could not run it: " + error.message;
    }
  });

  // -- presets ---------------------------------------------------------
  function renderPresets() {
    const list = $("fxPresets");
    list.innerHTML = "";
    if (!fxState.presets.length) {
      list.innerHTML = '<p class="muted">Nothing saved yet.</p>';
      return;
    }
    for (const preset of fxState.presets) {
      const row = document.createElement("div");
      row.className = "row";
      row.dataset.name = preset.name;
      row.innerHTML = '<div class="row-main"><strong></strong>' +
        '<span class="muted small"></span></div>' +
        '<div class="row-actions">' +
        '<button class="btn small" data-act="load">Load</button>' +
        '<button class="btn small" data-act="drop">Delete</button></div>';
      row.querySelector("strong").textContent = preset.name;
      const effect = preset.effect || {};
      row.querySelector(".muted").textContent = effect.type + " · " +
        ((effect.select && effect.select.ids || []).length || "all") +
        " lights · travels " + effect.order;
      list.appendChild(row);
    }
  }

  $("btnFxSave").addEventListener("click", async () => {
    const name = $("fxPresetName").value.trim() || $("fxName").value.trim();
    if (!name) {
      $("fxStatus").textContent = "Give it a name first.";
      return;
    }
    try {
      const body = await post("api/effects/presets",
                              { name, effect: currentEffect() });
      fxState.presets = body.presets || [];
      renderPresets();
      $("fxStatus").textContent = "Saved as " + name + ".";
    } catch (error) {
      $("fxStatus").textContent = "could not save it: " + error.message;
    }
  });

  $("fxPresets").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const name = button.closest(".row").dataset.name;
    if (button.dataset.act === "drop") {
      try {
        const body = await api("api/effects/presets/" +
          encodeURIComponent(name), { method: "DELETE" });
        fxState.presets = body.presets || [];
        renderPresets();
      } catch (error) {
        $("fxStatus").textContent = error.message;
      }
      return;
    }
    const preset = fxState.presets.find((p) => p.name === name);
    if (!preset) return;
    putEffectInForm(preset.effect || {});
    $("fxPresetName").value = preset.name;
    $("fxStatus").textContent = "Loaded " + preset.name + ".";
  });

  $("btnFxAsk").addEventListener("click", async () => {
    const description = $("fxAsk").value.trim();
    const status = $("fxAskStatus");
    const button = $("btnFxAsk");
    if (!description) {
      status.textContent = "Say what you want the lights to do first.";
      return;
    }
    button.disabled = true;
    status.textContent = "Claude is writing it — this takes a few seconds…";
    try {
      const body = await claudeJob("api/effects/describe", { description },
        (seconds) => {
          status.textContent = "Claude is writing it — " + seconds + "s…";
        });
      putEffectInForm(body.effect || {});
      status.textContent = "Written. Preview it, change anything, then save " +
        "it or drop it into a show — nothing has been saved yet.";
      // Straight to the preview: the whole question about a generated
      // effect is what it looks like, and making somebody find the button
      // is making them ask twice.
      $("btnFxPreview").click();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  // The other half of "Describe it": knowing what to ask for assumes you
  // already know what is possible in your own room, which is the thing
  // somebody with a new light map most reliably does not. The server has
  // answered this since the feature shipped — it simply had no button,
  // which is a feature nobody can reach.
  $("btnFxInvent").addEventListener("click", async () => {
    const status = $("fxAskStatus");
    const list = $("fxIdeas");
    const button = $("btnFxInvent");
    button.disabled = true;
    list.innerHTML = "";
    status.textContent = "Claude is looking at your room…";
    try {
      const body = await claudeJob("api/effects/invent", { count: 4 },
        (seconds) => {
          status.textContent = "Claude is looking at your room — " +
            seconds + "s…";
        });
      const ideas = body.effects || [];
      status.textContent = ideas.length
        ? "Nothing is saved — open one to put it in the form below."
        : "Claude had no ideas for this room.";
      for (const idea of ideas) {
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = '<div class="row-main"><strong></strong>' +
          '<span class="muted small"></span></div>' +
          '<div class="row-actions">' +
          '<button class="btn small" data-act="use">Open it</button></div>';
        row.querySelector("strong").textContent =
          (idea.name || idea.type) + " (" + idea.type + ")";
        row.querySelector(".muted").textContent = idea.why || "";
        row.querySelector('[data-act="use"]').addEventListener(
          "click", () => {
            // `why` is ours, not the catalog's — it must not ride into
            // the form and out again into a saved effect.
            const { why, ...effect } = idea;
            putEffectInForm(effect);
            status.textContent = "Loaded. Preview it, change anything, " +
              "then save it — nothing has been saved yet.";
            $("btnFxPreview").click();
          });
        list.appendChild(row);
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  // A box that wraps, so the whole example shows on a phone; Enter still
  // sends it, and a description is one sentence, never a new line.
  $("fxAsk").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      $("btnFxAsk").click();
    }
  });

  // The one route from an effect object into the builder's form. Two
  // callers — a saved preset, and one Claude has just written — and a
  // second copy of "which control holds which key" is the drift that put
  // three quiet rewrites into the show editor's dialog.
  function putEffectInForm(effect) {
    const select = effect.select || {};
    $("fxType").value = effect.type;
    fxState.params = effect.params || {};
    renderFxParams();
    $("fxName").value = effect.name || "";
    $("fxOrder").value = effect.order || fxState.defaultOrder || "x";
    $("fxAlign").value = effect.align || "beat";
    $("fxRespectRoles").checked = effect.respect_roles !== false;
    // Ticks follow the ids the select resolves to; the select itself is
    // kept whole when it says anything the ticks cannot (a role, a zone,
    // an exclude), so previewing or saving does not quietly narrow it.
    const byRole = (f) => (select.roles || []).includes(f.role);
    const byZone = (f) => (select.zones || []).includes((f.zone || "").trim());
    const byId = (f) => (select.ids || []).includes(f.id);
    const named = (select.ids || []).length || (select.roles || []).length ||
      (select.zones || []).length;
    const idsOnly = !(select.roles || []).length &&
      !(select.zones || []).length && !(select.exclude || []).length;
    // An effect that names no light drives every light it suits, which is
    // what nothing ticked says. Ticking today's lights would leave out the
    // one added next month.
    fxState.selection = new Set(
      fxState.fixtures
        .filter((f) => (named ? (byId(f) || byRole(f) || byZone(f)) : !idsOnly))
        .filter((f) => !(select.exclude || []).includes(f.id))
        .map((f) => f.id));
    fxState.select = idsOnly ? null : select;
    renderFxFixtures();
    renderFxSelectNote();
  }

  // -- putting an effect into a show -----------------------------------
  async function loadFxShowTracks() {
    try {
      const lib = await api("api/library");
      const select = $("fxShowTrack");
      const previous = select.value;
      const withShow = (lib.tracks || []).filter((t) => t.show);
      select.innerHTML = '<option value="">' + (withShow.length
        ? "Choose a song" : "No song has a show yet") + "</option>";
      for (const track of withShow) {
        const option = document.createElement("option");
        option.value = track.hash;
        option.textContent = displayName(track);
        option.selected = track.hash === previous;
        select.appendChild(option);
      }
      if (select.value !== previous) loadFxShowScenes();
    } catch (error) { /* the picker stays as it was */ }
  }

  // Add is on only once a song and one of its scenes are chosen.
  function fxAddReady() {
    $("btnFxAddToShow").disabled =
      !$("fxShowTrack").value || $("fxShowScene").value === "";
  }

  async function loadFxShowScenes() {
    const select = $("fxShowScene");
    const hash = $("fxShowTrack").value;
    select.innerHTML = '<option value="">' +
      (hash ? "Choose a scene" : "Choose a song first") + "</option>";
    select.disabled = !hash;
    fxAddReady();
    if (!hash) return;
    try {
      const body = await api("api/show/" + hash + "/script");
      const scenes = (body.script && body.script.scenes) || [];
      scenes.forEach((scene, index) => {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = (scene.mood || scene.kind) + ", " +
          clock(scene.start) + "–" + clock(scene.end);
        select.appendChild(option);
      });
    } catch (error) {
      $("fxAddStatus").textContent = error.message;
    }
  }

  $("fxShowTrack").addEventListener("change", loadFxShowScenes);
  $("fxShowScene").addEventListener("change", fxAddReady);

  $("btnFxAddToShow").addEventListener("click", async () => {
    const hash = $("fxShowTrack").value;
    const index = $("fxShowScene").value;
    const status = $("fxAddStatus");
    if (!hash || index === "") {
      status.textContent = "Choose a song and one of its scenes.";
      return;
    }
    try {
      const current = await api("api/show/" + hash + "/script");
      const script = current.script;
      if (!script) throw new Error("that track has no show script yet");
      // Open in the show editor too, with or without changes not saved yet.
      const open = hash === scriptTrack;
      const unsaved = open && $("scriptText").value !== scriptSaved;
      const scene = script.scenes[Number(index)];
      scene.effects = (scene.effects || []).concat([currentEffect()]);
      const saved = await put("api/show/" + hash + "/script", { script });
      status.textContent = "Added — recompiled to " + saved.stats.cues +
        " cues (peak " + saved.stats.peak_per_device_hz + "/s per bulb)." +
        (unsaved ? " This song is open on the Shows tab with changes you " +
          "have not saved, and saving those takes this effect out again." : "");
      if (open && !unsaved) openScript(hash);
      loadShows();
    } catch (error) {
      status.textContent = "could not add it: " + error.message;
    }
  });

  // ------------------------------------------------------------------
  // The show editor: the picture IS the interface
  //
  // One document, three views of it. `ed.script` is the show; the scene
  // blocks, the form rows and the Code textarea are all renderings of that
  // one object, and every edit goes through `edTouch()` so none of them can
  // drift from the other two. The preview is a fourth view, and it is the
  // honest one: it comes back from the server's own compiler walking the
  // script currently in hand, unsaved edits and all.
  // ------------------------------------------------------------------
  const ed = {
    hash: null, script: null, outline: null, timeline: null,
    window: null, fixtures: [], duration: 0, t: 0,
    playing: false, raf: null, lastTick: 0,
    fetching: false, wanted: null, outlineTimer: null,
    selected: null, editing: null, editingSelect: {}, editingOrder: false,
    editingKept: {},
  };

  // How close to the end of the loaded window the playhead may get before
  // the next one is asked for. A second of slack is about six frames at
  // preview rate — enough for the request to land before the animation
  // reaches ground it has no frames for.
  const ED_WINDOW_SLACK_S = 1.0;

  // What an effect that names no travel order actually does. It comes off
  // the catalog rather than being written here: a second copy of the
  // compiler's default is a copy that silently rewrites shows once the two
  // disagree. The literal is only the value used before the catalog lands.
  function edDefaultOrder() {
    return fxState.defaultOrder || "x";
  }

  function edClock(seconds) {
    const whole = Math.max(0, Math.floor(seconds));
    return Math.floor(whole / 60) + ":" + String(whole % 60).padStart(2, "0");
  }

  function edHasWindow(t) {
    const w = ed.window;
    return Boolean(w) && t >= w.start_s &&
      t <= w.start_s + w.span_s - ED_WINDOW_SLACK_S;
  }

  function edFrameAt(t) {
    const w = ed.window;
    if (!w || !w.frames.length) return null;
    const index = Math.round((t - w.start_s) * w.fps);
    return w.frames[Math.max(0, Math.min(w.frames.length - 1, index))];
  }

  // The preview body. The script rides along on every request, which is
  // what makes this live: the server previews what is in the editor, not
  // what is on disk. Nothing here writes.
  function edBody(extra) {
    return Object.assign({ script: ed.script }, extra || {});
  }

  async function edFetchWindow(t) {
    if (!ed.hash || !ed.script) return;
    if (ed.fetching) { ed.wanted = t; return; }
    ed.fetching = true;
    try {
      const start = Math.max(0, t - 1);
      ed.window = await post("api/show/" + ed.hash + "/preview",
                             edBody({ start_s: start }));
      edStatus("");
    } catch (error) {
      // A script the compiler refuses is the most useful thing this can
      // say, and it says it here rather than at save — while you are still
      // looking at the effect you just changed.
      ed.window = null;
      edStatus(error.message, true);
    } finally {
      ed.fetching = false;
      const next = ed.wanted;
      ed.wanted = null;
      if (next !== null) await edFetchWindow(next);
      else edPaint();
    }
  }

  function edStatus(text, warn) {
    const box = $("edStatus");
    box.textContent = text || "";
    box.classList.toggle("warn", Boolean(warn));
  }

  function edPaint() {
    const frame = edFrameAt(ed.t);
    paintFloor($("edFloor"), ed.fixtures, frame, "show:" + ed.hash);
    edDrawLanes();
    edDrawFxLanes();
    edNowNext();
    $("edClock").textContent = edClock(ed.t) + " / " + edClock(ed.duration);
    const head = $("edHead");
    if (ed.duration > 0) {
      head.hidden = false;
      head.style.left = (ed.t / ed.duration * 100) + "%";
    } else {
      head.hidden = true;
    }
    const scrub = $("edScrub");
    if (document.activeElement !== scrub) {
      scrub.value = String(Math.round(
        ed.duration ? (ed.t / ed.duration) * 1000 : 0));
    }
  }

  function edSeek(t, fetchIfNeeded) {
    ed.t = Math.max(0, Math.min(t, ed.duration));
    edPaint();
    if (fetchIfNeeded !== false && !edHasWindow(ed.t)) edFetchWindow(ed.t);
  }

  function edPlay(on) {
    ed.playing = Boolean(on) && Boolean(ed.script);
    $("btnEdPlay").textContent = ed.playing ? "⏸ Pause" : "▶ Play";
    if (ed.raf) cancelAnimationFrame(ed.raf);
    if (!ed.playing) return;
    ed.lastTick = performance.now();
    const step = (now) => {
      if (!ed.playing) return;
      const delta = (now - ed.lastTick) / 1000;
      ed.lastTick = now;
      let t = ed.t + delta;
      if (t >= ed.duration) { t = 0; }
      ed.t = t;
      edPaint();
      // Ask for the next window a beat before running out of frames, so
      // the animation crosses the seam without stopping on it.
      if (!edHasWindow(ed.t) && !ed.fetching) edFetchWindow(ed.t);
      ed.raf = requestAnimationFrame(step);
    };
    ed.raf = requestAnimationFrame(step);
  }

  // -- the song: what the show is hung off ------------------------------
  //
  // Nothing in the panel used to show the music at all. A show is a list
  // of times, and the only way to know whether a drop landed on the drop
  // was to play it in a dark room and watch. The waveform is the missing
  // half of the picture: the shape of the track, the sections the analyser
  // found, the drops it marked, and the bar lines — so "why does nothing
  // happen for thirty seconds" is answerable by looking.
  //
  // Downbeats rather than every beat, deliberately. At 120bpm a four
  // minute track has 480 beats; drawn on a 900px canvas that is a grey
  // wash, not a grid. Bar lines are the ones a person can count against.
  async function edLoadWave(hash) {
    ed.wave = null;
    $("edWaveNote").textContent = "";
    edDrawWave();
    try {
      const body = await api("api/track/" + hash + "/waveform");
      ed.wave = body;
      const bits = [];
      if (body.bpm) bits.push(Math.round(body.bpm) + " bpm");
      if (body.key) bits.push(body.key);
      if (body.sections.length) {
        bits.push(plural(body.sections.length, "section", "sections"));
      }
      bits.push(body.drops.length
        ? plural(body.drops.length, "drop", "drops") : "no drops found");
      $("edWaveNote").textContent = bits.join(" · ");
      edDrawWave();
      edDrawLanes();
    } catch (error) {
      // A track analysed before envelopes existed, whose file has since
      // moved, is the honest 409 here — say it rather than drawing a flat
      // line that reads as silence.
      $("edWaveNote").textContent = error.message;
    }
  }

  const SECTION_TINT = {
    intro: "rgba(120,160,255,0.13)", verse: "rgba(120,160,255,0.10)",
    build: "rgba(255,190,90,0.16)", chorus: "rgba(255,140,90,0.16)",
    peak: "rgba(255,110,90,0.20)", break: "rgba(140,140,160,0.10)",
    outro: "rgba(120,160,255,0.10)",
  };

  function edDrawWave() {
    paintWave($("edWave"), ed.wave, null, ed.duration);
  }

  // One painter for every picture of a song. The editor's playhead is a
  // DOM element riding over the canvas (it survives repaints); the party
  // has no overlay, so its playhead is drawn in when `playhead` is given.
  function paintWave(canvas, wave, playhead, fallbackDuration) {
    if (!canvas || !canvas.getContext) return;
    const width = canvas.clientWidth || 800;
    const height = canvas.clientHeight || 72;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (!wave || !wave.envelope || !wave.envelope.length) return;
    const duration = wave.duration_s || fallbackDuration || 1;
    const at = (seconds) => (seconds / duration) * width;

    // Sections first: they are the ground everything else sits on.
    for (const section of wave.sections) {
      ctx.fillStyle = SECTION_TINT[section.kind] || "rgba(140,140,160,0.10)";
      ctx.fillRect(at(section.start), 0,
                   Math.max(1, at(section.end) - at(section.start)), height);
    }

    // Bar lines, under the audio so they never obscure its shape.
    ctx.strokeStyle = "rgba(160,160,180,0.22)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const beat of wave.downbeats) {
      const x = Math.round(at(beat)) + 0.5;
      ctx.moveTo(x, height - 10);
      ctx.lineTo(x, height);
    }
    ctx.stroke();

    // The audio, mirrored about the middle — the shape people recognise.
    const middle = height / 2;
    const columns = wave.envelope.length;
    const columnWidth = width / columns;
    ctx.fillStyle = "rgba(90,170,255,0.75)";
    for (let i = 0; i < columns; i += 1) {
      const peak = wave.envelope[i] * (height * 0.45);
      ctx.fillRect(i * columnWidth, middle - peak,
                   Math.max(1, columnWidth - 0.3), peak * 2);
    }

    // Drops last, over everything, because they are the thing you are
    // looking for when you look at this at all.
    for (const drop of wave.drops) {
      const x = Math.round(at(drop.t)) + 0.5;
      ctx.strokeStyle = "rgba(255,90,90,0.95)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }

    if (typeof playhead === "number") {
      const x = Math.round(playhead * width) + 0.5;
      ctx.strokeStyle = "rgba(255,255,255,0.9)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }
  }

  // Clicking or dragging the song scrubs it, because a picture of a track
  // that you cannot put the playhead on is a picture and not a control.
  (function bindWaveScrub() {
    // Both pictures of the song scrub it. They share one time axis, so a
    // press on the chord lane and a press on the waveform directly above
    // it mean the same instant, and only one of them being a control
    // would be a difference nothing on screen explains.
    ["edWave", "edLanes"].forEach(bindOneScrub);
  })();

  function bindOneScrub(id) {
    const canvas = $(id);
    if (!canvas) return;
    let dragging = false;
    const seekTo = (event) => {
      const box = canvas.getBoundingClientRect();
      if (!box.width || !ed.duration) return;
      const ratio = Math.min(1, Math.max(0,
        (event.clientX - box.left) / box.width));
      edSeek(ratio * ed.duration);
    };
    canvas.addEventListener("pointerdown", (event) => {
      dragging = true;
      canvas.setPointerCapture(event.pointerId);
      seekTo(event);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (dragging) seekTo(event);
    });
    const release = (event) => {
      if (!dragging) return;
      dragging = false;
      try { canvas.releasePointerCapture(event.pointerId); } catch (ignored) {}
    };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
  }

  // -- the song's own lanes: chords, the tune, the drums ----------------
  //
  // The half of the picture that was missing. The editor drew an envelope,
  // the section tints and the bar lines and said `128 bpm · 7 sections ·
  // 2 drops` — so a melody layer that rendered zero notes looked exactly
  // like one that worked, and a stab 200ms off the hit it was meant to
  // answer was invisible. You cannot tune what you cannot see.
  //
  // Three lanes, in the order they are useful: harmony (slow, labelled),
  // the melody (a real pitch contour, so a rising line rises), and the
  // drums split into the kick and everything above it, because those are
  // two instruments and the whole point of `accent` is that they can
  // drive different lights.
  const LANE_ROWS = [
    { key: "chords", label: "chords", height: 22 },
    { key: "notes", label: "melody", height: 46 },
    { key: "hits", label: "drums", height: 36 },
  ];

  function paintLanes(canvas, wave, duration) {
    if (!canvas || !canvas.getContext) return;
    const width = canvas.clientWidth || 800;
    const total = LANE_ROWS.reduce((sum, row) => sum + row.height, 0);
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(total * ratio);
    canvas.style.height = total + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, total);
    const span = (wave && wave.duration_s) || duration || 0;
    if (!span) return;
    const at = (seconds) => (seconds / span) * width;

    let top = 0;
    for (const row of LANE_ROWS) {
      ctx.strokeStyle = "rgba(140,140,160,0.18)";
      ctx.beginPath();
      ctx.moveTo(0, top + 0.5);
      ctx.lineTo(width, top + 0.5);
      ctx.stroke();
      ctx.fillStyle = "rgba(160,160,180,0.55)";
      ctx.font = "10px system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(row.label, 4, top + 11);
      row.top = top;
      top += row.height;
    }

    // Chords: a block per change, running to the next one, with its name
    // written in when there is room for it. A name that does not fit is
    // omitted rather than clipped — half a chord symbol is a different
    // chord.
    const chords = (wave && wave.chords) || [];
    const chordRow = LANE_ROWS[0];
    chords.forEach((chord, index) => {
      const start = at(chord[0]);
      const end = index + 1 < chords.length ? at(chords[index + 1][0]) : width;
      ctx.fillStyle = index % 2 ? "rgba(120,190,255,0.22)"
                                : "rgba(120,190,255,0.13)";
      ctx.fillRect(start, chordRow.top + 4, Math.max(1, end - start - 1),
                   chordRow.height - 6);
      if (end - start > 26) {
        ctx.fillStyle = "rgba(225,235,255,0.85)";
        ctx.font = "10px system-ui, sans-serif";
        ctx.fillText(chord[1], start + 3, chordRow.top + 15);
      }
    });

    // The melody, as pitch: each note a bar whose height in the lane is
    // its place between the lowest and highest note in the song. Drawn
    // against the track's OWN range rather than the full MIDI scale,
    // because a vocal spans an octave and a fixed axis would flatten
    // every song into the same middle stripe.
    const notes = (wave && wave.notes) || [];
    const noteRow = LANE_ROWS[1];
    if (notes.length) {
      let lo = Infinity;
      let hi = -Infinity;
      for (const note of notes) {
        if (note[2] < lo) lo = note[2];
        if (note[2] > hi) hi = note[2];
      }
      const range = Math.max(1, hi - lo);
      for (const note of notes) {
        const y = noteRow.top + noteRow.height - 4 -
          ((note[2] - lo) / range) * (noteRow.height - 10);
        const x = at(note[0]);
        const w = Math.max(1.5, at(note[0] + note[1]) - x);
        ctx.fillStyle = "rgba(255,205,110," +
          (0.35 + 0.6 * Math.min(1, note[3])).toFixed(2) + ")";
        ctx.fillRect(x, y, w, 3);
      }
    } else {
      ctx.fillStyle = "rgba(160,160,180,0.5)";
      ctx.font = "11px system-ui, sans-serif";
      ctx.fillText("no melody in this analysis — re-run Analyze", 52,
                   noteRow.top + 26);
    }

    // The drums. Kick low in the lane, everything above it high, height
    // by the strength the analyzer ranked — so a fill reads as a fill.
    const hits = (wave && wave.hits) || [];
    const hitRow = LANE_ROWS[2];
    for (const hit of hits) {
      const low = hit[2] === "low";
      const x = Math.round(at(hit[0])) + 0.5;
      const size = 6 + 22 * Math.min(1, hit[1]);
      const base = hitRow.top + hitRow.height - 3;
      ctx.strokeStyle = low ? "rgba(255,120,90,0.9)" : "rgba(120,230,200,0.85)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x, low ? base : base - hitRow.height + 6);
      ctx.lineTo(x, low ? base - size : base - hitRow.height + 6 + size);
      ctx.stroke();
    }

    if (ed.duration > 0) {
      const x = Math.round((ed.t / ed.duration) * width) + 0.5;
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, total);
      ctx.stroke();
    }
  }

  function edDrawLanes() {
    paintLanes($("edLanes"), ed.wave, ed.duration);
    const wave = ed.wave || {};
    const bits = [];
    if (wave.key) bits.push(wave.key);
    if ((wave.chords || []).length) {
      bits.push(plural(wave.chords.length, "chord change", "chord changes"));
    }
    if ((wave.notes || []).length) bits.push(wave.notes.length + " notes");
    if ((wave.hits || []).length) {
      const kicks = wave.hits.filter((h) => h[2] === "low").length;
      bits.push(wave.hits.length + " drum hits (" + kicks + " kick)");
    }
    $("edLanesNote").textContent = bits.length ? bits.join(" · ")
      : "This track was analysed before BRight could hear chords, melody " +
        "and drums. Press Analyze on the Library tab and compile again.";
  }

  // -- the effect lanes: what is running, and when ----------------------
  //
  // Drawn from what the COMPILER rendered rather than from the script, so
  // an effect that produced nothing has a visibly empty row. That is the
  // distinction the panel could not make anywhere: a melody effect on a
  // track with no melody looks, in every other view, exactly like one
  // that is working.
  const FX_ROW_H = 16;
  const FX_LANE_COLOURS = {
    accent: "rgba(255,120,90,0.85)", hit: "rgba(255,150,90,0.85)",
    melody: "rgba(255,205,110,0.85)", harmony: "rgba(120,190,255,0.8)",
    wash: "rgba(140,140,170,0.5)", stab: "rgba(255,90,120,0.9)",
    build: "rgba(200,140,255,0.85)", chase: "rgba(120,230,200,0.85)",
  };

  function edDrawFxLanes() {
    const canvas = $("edFxLanes");
    if (!canvas || !canvas.getContext) return;
    const lanes = ((ed.outline || {}).lanes) || [];
    const width = canvas.clientWidth || 800;
    const rows = Math.max(1, lanes.length);
    const height = rows * FX_ROW_H;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    canvas.style.height = height + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (!lanes.length || !ed.duration) return;
    const at = (seconds) => (seconds / ed.duration) * width;

    lanes.forEach((lane, index) => {
      const top = index * FX_ROW_H;
      ctx.fillStyle = index % 2 ? "rgba(255,255,255,0.03)" : "transparent";
      ctx.fillRect(0, top, width, FX_ROW_H);
      if (lane.actions) {
        const x = at(lane.start);
        const w = Math.max(2, at(lane.end) - x);
        ctx.fillStyle = FX_LANE_COLOURS[lane.type] || "rgba(150,170,255,0.7)";
        ctx.fillRect(x, top + 3, w, FX_ROW_H - 6);
      }
      // The name, always — a bar with no name is a bar you cannot act
      // on, and an EMPTY row with no name is indistinguishable from
      // padding. An effect that rendered nothing says so here, which is
      // the whole reason this row exists.
      ctx.font = "10px system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.fillStyle = lane.actions ? "rgba(240,244,255,0.92)"
                                   : "rgba(255,170,170,0.9)";
      const label = lane.actions ? lane.name
        : lane.name + " — renders nothing";
      ctx.fillText(label, 5, top + FX_ROW_H - 5);
    });

    const x = Math.round((ed.t / ed.duration) * width) + 0.5;
    ctx.strokeStyle = "rgba(255,255,255,0.85)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
  }

  // What is happening at the playhead, and what happens next. A picture
  // answers "when"; this answers "what am I looking at", which is the
  // question somebody watching a preview actually has.
  function edNowNext() {
    const box = $("edNow");
    if (!box) return;
    const lanes = ((ed.outline || {}).lanes) || [];
    if (!lanes.length) { box.textContent = ""; return; }
    const running = lanes.filter(
      (lane) => lane.actions && lane.start <= ed.t && lane.end >= ed.t - 0.5);
    const next = lanes
      .filter((lane) => lane.actions && lane.start > ed.t)
      .sort((a, b) => a.start - b.start)[0];
    const parts = [];
    parts.push(running.length
      ? "Now: " + running.map((lane) => lane.name).slice(0, 5).join(", ")
      : "Now: nothing");
    if (next) {
      parts.push("next: " + next.name + " in " +
                 Math.max(0, next.start - ed.t).toFixed(1) + "s");
    }
    box.textContent = parts.join(" · ");
  }

  // -- the strip: the whole show, one row per light --------------------
  function edDrawStrip() {
    const canvas = $("edStrip");
    const outline = ed.outline;
    if (!canvas.getContext) return;
    const width = canvas.clientWidth || 800;
    const rows = (outline && outline.fixtures.length) || 1;
    const rowHeight = Math.max(6, Math.min(22, 132 / rows));
    // The backing store is scaled for the device's pixel ratio, and every
    // measurement of TIME reads the wrapper's CSS width instead — a canvas
    // twice as wide in device pixels is not twice as long a song.
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(rows * rowHeight * ratio);
    canvas.style.height = (rows * rowHeight) + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, rows * rowHeight);
    if (!outline || !outline.columns.length) return;
    const columnWidth = width / outline.columns.length;
    outline.columns.forEach((column, c) => {
      for (let r = 0; r < rows; r += 1) {
        const colour = column[r];
        if (!colour) continue;
        ctx.fillStyle = hsvCss(colour[0], colour[1], colour[2]);
        ctx.fillRect(c * columnWidth, r * rowHeight,
                     Math.ceil(columnWidth), rowHeight - 0.5);
      }
    });
  }

  function edRenderScenes() {
    const box = $("edScenes");
    box.innerHTML = "";
    const timeline = ed.timeline;
    if (!timeline || !ed.duration) return;
    for (const scene of timeline.scenes) {
      const block = document.createElement("button");
      block.type = "button";
      block.className = "ed-scene" +
        (ed.selected === scene.index ? " selected" : "");
      block.style.left = (scene.start / ed.duration * 100) + "%";
      block.style.width = Math.max(
        1, (scene.end - scene.start) / ed.duration * 100) + "%";
      block.textContent = scene.label;
      block.dataset.scene = String(scene.index);
      block.title = scene.label + " · " + edClock(scene.start) + "–" +
        edClock(scene.end);
      box.appendChild(block);
    }
    for (const moment of timeline.moments) {
      const mark = document.createElement("button");
      mark.type = "button";
      mark.className = "ed-moment";
      mark.style.left = (moment.t / ed.duration * 100) + "%";
      mark.textContent = "◆";
      mark.dataset.moment = String(moment.t);
      mark.title = moment.name + " at " + edClock(moment.t);
      box.appendChild(mark);
    }
  }

  // -- the script, as controls -----------------------------------------

  // What an effect owns, in words. The choreographer selects by ROLE for
  // almost everything it writes, so "all lights" was wrong on nearly every
  // row — and a row that misreads a selection is a row you edit by mistake.
  function edDescribeSelect(select) {
    const parts = [];
    const ids = (select || {}).ids || [];
    const roles = (select || {}).roles || [];
    const zones = (select || {}).zones || [];
    const exclude = (select || {}).exclude || [];
    if (ids.length) parts.push(ids.length + (ids.length === 1 ? " light" : " lights"));
    if (roles.length) parts.push(roles.join(", "));
    if (zones.length) parts.push(zones.join(", "));
    if (!parts.length) parts.push("all lights");
    if (exclude.length) parts.push("except " + exclude.length);
    return parts.join(" · ");
  }

  function edEffectsOf(scene) {
    if (!Array.isArray(scene.effects)) scene.effects = [];
    return scene.effects;
  }

  function edRenderScript() {
    const box = $("edScript");
    box.innerHTML = "";
    if (!ed.script) {
      box.innerHTML = '<p class="muted">Pick a track above to open its show.</p>';
      return;
    }
    const scenes = ed.script.scenes || [];
    scenes.forEach((scene, index) => {
      const block = document.createElement("div");
      block.className = "ed-block" + (ed.selected === index ? " selected" : "");
      block.dataset.scene = String(index);

      const head = document.createElement("div");
      head.className = "ed-block-head";
      const name = document.createElement("strong");
      name.textContent = scene.mood || scene.kind || ("scene " + index);
      const when = document.createElement("span");
      when.className = "ed-when";
      when.textContent = edClock(scene.start) + "–" + edClock(scene.end);
      const swatches = document.createElement("span");
      swatches.className = "ed-swatches";
      for (const entry of (scene.palette || []).slice(0, 6)) {
        const chip = document.createElement("span");
        chip.className = "ed-swatch";
        chip.style.background = hsvCss(entry[0], entry[1],
                                       scene.brightness || 0.6);
        swatches.appendChild(chip);
      }
      const jump = document.createElement("button");
      jump.className = "btn small";
      jump.dataset.act = "jump";
      jump.textContent = "Go to";
      const add = document.createElement("button");
      add.className = "btn small";
      add.dataset.act = "add";
      add.textContent = "+ Effect";
      head.append(name, when, swatches, jump, add);
      block.appendChild(head);

      const list = document.createElement("div");
      list.className = "ed-fx";
      const effects = edEffectsOf(scene);
      if (!effects.length) {
        const empty = document.createElement("div");
        empty.className = "ed-fx-row muted";
        empty.textContent = "No effects — this scene is the base wash only.";
        list.appendChild(empty);
      }
      effects.forEach((effect, position) => {
        const row = document.createElement("div");
        row.className = "ed-fx-row";
        row.dataset.fx = String(position);
        const label = document.createElement("span");
        label.textContent = (effect.name || effect.type) + " · " +
          effect.type + " · " + edDescribeSelect(effect.select) +
          (effect.order ? " · " + effect.order : "");
        const edit = document.createElement("button");
        edit.className = "btn small";
        edit.dataset.act = "edit";
        edit.textContent = "Edit";
        // Keeping an effect is how the library grows. An effect that
        // turned out well in one show is worth having in the next one,
        // and without this the only way back to it was to find the show
        // it was in and copy the JSON out by hand.
        const keep = document.createElement("button");
        keep.className = "btn small";
        keep.dataset.act = "keep";
        keep.textContent = "＋ Library";
        keep.setAttribute("aria-label", "Save this effect to the library");
        const drop = document.createElement("button");
        drop.className = "btn small";
        drop.dataset.act = "drop";
        drop.textContent = "✕";
        drop.setAttribute("aria-label", "Remove this effect");
        row.append(label, edit, keep, drop);
        list.appendChild(row);
      });
      block.appendChild(list);
      box.appendChild(block);
    });
  }

  // Every edit lands here: it refreshes the Code view, redraws the forms,
  // and asks the server what the show now looks like. One door, so the
  // three views cannot disagree and the preview is never of a show that
  // has been edited since.
  function edTouch() {
    $("scriptText").value = JSON.stringify(ed.script, null, 2);
    $("btnScriptSave").disabled = !scriptTrack;
    edRenderScript();
    edPaint();
    if (ed.outlineTimer) clearTimeout(ed.outlineTimer);
    ed.outlineTimer = setTimeout(() => {
      ed.outlineTimer = null;
      edRefreshOutline();
      edFetchWindow(ed.t);
    }, 250);
  }

  async function edRefreshOutline() {
    if (!ed.hash || !ed.script) return;
    try {
      const body = await post("api/show/" + ed.hash + "/outline", edBody({}));
      ed.outline = body;
      ed.timeline = body.timeline;
      ed.fixtures = body.fixtures || [];
      ed.duration = body.duration_s || 0;
      edDrawStrip();
      edDrawWave();
      edDrawLanes();
      edDrawFxLanes();
      edNowNext();
      edRenderScenes();
      edStatus("");
    } catch (error) {
      edStatus(error.message, true);
    }
  }

  // -- the effect dialog ------------------------------------------------
  async function edOpenEffect(where, effect) {
    await loadEffects();
    ed.editing = where;
    const spec = fxState.byType[effect.type] || fxState.catalog[0];
    $("edFxTitle").textContent = effect.name || effect.type || "Effect";
    const form = $("edFxForm");
    form.innerHTML = "";

    const grid = document.createElement("div");
    grid.className = "fx-params";
    grid.appendChild(edField("Name", edInput("text", effect.name || "")));
    const type = document.createElement("select");
    for (const entry of fxState.catalog) {
      const option = document.createElement("option");
      option.value = entry.type;
      option.textContent = entry.label;
      option.selected = entry.type === effect.type;
      type.appendChild(option);
    }
    type.id = "edFxType";
    grid.appendChild(edField("Type", type));
    const order = document.createElement("select");
    fillOptions(order, fxState.orders || []);
    // The compiler's own default, not a nice-looking one: an effect with no
    // `order` travels by x, so offering "listed" here would have turned
    // "across the room" into "in map order" on any edit that touched
    // nothing at all.
    order.value = effect.order || edDefaultOrder();
    order.id = "edFxOrder";
    grid.appendChild(edField("Travels", order));
    form.appendChild(grid);

    const blurb = document.createElement("p");
    blurb.className = "muted small";
    blurb.id = "edFxBlurb";
    blurb.textContent = spec ? spec.blurb : "";
    form.appendChild(blurb);

    const lights = document.createElement("div");
    lights.className = "fx-fixtures";
    lights.id = "edFxLights";
    form.appendChild(edLabelled("Lights this effect owns", lights));
    const chosen = new Set((effect.select || {}).ids || []);
    for (const fixture of fxState.fixtures) {
      const label = document.createElement("label");
      label.className = "fx-fixture";
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.dataset.id = fixture.id;
      tick.checked = chosen.has(fixture.id);
      const text = document.createElement("span");
      text.textContent = fixture.label + " · " + fixture.role;
      label.append(tick, text);
      lights.appendChild(label);
    }
    const none = document.createElement("p");
    none.className = "muted small";
    none.textContent = "Nothing ticked anywhere means every light on the " +
      "map. Whatever this effect does not name is left exactly as it is.";
    form.appendChild(none);

    // Roles and zones, because that is how the automatic director selects
    // and an editor that could only tick individual bulbs would rewrite
    // "every candle" as "these four bulbs" the first time you opened it —
    // silently, and wrongly the moment a candle is added to the house.
    form.appendChild(edTickList("Or by role", "edFxRoles", fxState.roles,
                                (effect.select || {}).roles || []));
    form.appendChild(edTickList("Or by room", "edFxZones", fxState.zones,
                                (effect.select || {}).zones || []));
    ed.editingSelect = effect.select || {};
    ed.editingOrder = Boolean(effect.order);
    // What this form has no control for (when it starts and ends, a palette
    // of its own, what it locks to) goes back as it came.
    ed.editingKept = { ...effect };
    for (const key of ["type", "name", "select", "params", "order"]) {
      delete ed.editingKept[key];
    }

    const params = document.createElement("div");
    params.className = "fx-params";
    params.id = "edFxParams";
    form.appendChild(params);
    renderParamControls(params, spec, effect.params || {});

    type.addEventListener("change", () => {
      const next = fxState.byType[type.value];
      $("edFxBlurb").textContent = next ? next.blurb : "";
      renderParamControls(params, next, {});
    });

    $("edFxModal").hidden = false;
  }

  function edField(name, control) {
    const label = document.createElement("label");
    label.className = "fx-param";
    const span = document.createElement("span");
    span.textContent = name;
    label.append(span, control);
    return label;
  }

  function edLabelled(name, node) {
    const wrap = document.createElement("div");
    const heading = document.createElement("p");
    heading.className = "muted small";
    heading.textContent = name;
    wrap.append(heading, node);
    return wrap;
  }

  function edInput(type, value) {
    const input = document.createElement("input");
    input.type = type;
    input.value = value;
    input.id = "edFxName";
    return input;
  }

  function edTicked(id) {
    return Array.from($(id).querySelectorAll("input:checked"))
      .map((input) => input.dataset.id);
  }

  function edTickList(title, id, values, chosen) {
    const box = document.createElement("div");
    box.className = "fx-fixtures";
    box.id = id;
    const picked = new Set(chosen);
    for (const value of values) {
      const label = document.createElement("label");
      label.className = "fx-fixture";
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.dataset.id = value;
      tick.checked = picked.has(value);
      const text = document.createElement("span");
      text.textContent = value;
      label.append(tick, text);
      box.appendChild(label);
    }
    return edLabelled(title, box);
  }

  function edReadEffect() {
    const select = {};
    const ids = edTicked("edFxLights");
    const roles = edTicked("edFxRoles");
    const zones = edTicked("edFxZones");
    if (ids.length) select.ids = ids;
    if (roles.length) select.roles = roles;
    if (zones.length) select.zones = zones;
    // `exclude` has no control yet, so it is carried rather than dropped —
    // an editor may not quietly delete the half of a selection it cannot
    // draw.
    const exclude = (ed.editingSelect || {}).exclude;
    if (exclude && exclude.length) select.exclude = exclude;
    const effect = {
      ...ed.editingKept,
      type: $("edFxType").value,
      name: $("edFxName").value || $("edFxType").value,
      select,
      params: readParamControls($("edFxParams")),
    };
    // Only write `order` when it says something. Opening an effect and
    // pressing Apply must leave the file byte-identical — an editor that
    // sprinkles defaults through a document turns every visit into a diff.
    const order = $("edFxOrder").value;
    if (order !== edDefaultOrder() || ed.editingOrder) effect.order = order;
    return effect;
  }

  function edCloseModal() {
    $("edFxModal").hidden = true;
    ed.editing = null;
  }

  $("btnEdFxClose").addEventListener("click", edCloseModal);
  $("btnEdFxCancel").addEventListener("click", edCloseModal);
  $("edFxModal").addEventListener("click", (event) => {
    if (event.target === $("edFxModal")) edCloseModal();
  });

  $("btnEdFxApply").addEventListener("click", () => {
    const where = ed.editing;
    if (!where || !ed.script) return;
    const effect = edReadEffect();
    const scene = (ed.script.scenes || [])[where.scene];
    if (!scene) { edCloseModal(); return; }
    const effects = edEffectsOf(scene);
    if (where.index === null) effects.push(effect);
    else effects[where.index] = effect;
    edCloseModal();
    edTouch();
  });

  // -- wiring ------------------------------------------------------------
  $("btnEdPlay").addEventListener("click", () => edPlay(!ed.playing));

  $("edScrub").addEventListener("input", () => {
    if (!ed.duration) return;
    edPlay(false);
    edSeek(Number($("edScrub").value) / 1000 * ed.duration);
  });

  $("edScenes").addEventListener("click", (event) => {
    const scene = event.target.closest("[data-scene]");
    if (scene) {
      ed.selected = Number(scene.dataset.scene);
      const found = (ed.timeline.scenes || [])
        .find((s) => s.index === ed.selected);
      edRenderScenes();
      edRenderScript();
      if (found) { edPlay(false); edSeek(found.start); }
      return;
    }
    const moment = event.target.closest("[data-moment]");
    if (moment) { edPlay(false); edSeek(Number(moment.dataset.moment)); }
  });

  $("edScript").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button || !ed.script) return;
    const block = button.closest("[data-scene]");
    if (!block) return;
    const index = Number(block.dataset.scene);
    const scene = (ed.script.scenes || [])[index];
    if (!scene) return;
    const act = button.dataset.act;
    if (act === "jump") { edPlay(false); edSeek(Number(scene.start) || 0); return; }
    if (act === "add") {
      // No `order` on a new effect: it opens at whatever the compiler
      // would do with one that names none, and only carries the key if
      // you pick something else.
      edOpenEffect({ scene: index, index: null },
                   { type: "chase", name: "", params: {} });
      return;
    }
    const row = button.closest("[data-fx]");
    if (!row) return;
    const position = Number(row.dataset.fx);
    if (act === "edit") {
      edOpenEffect({ scene: index, index: position },
                   edEffectsOf(scene)[position] || {});
    } else if (act === "drop") {
      edEffectsOf(scene).splice(position, 1);
      edTouch();
    } else if (act === "keep") {
      edKeepEffect(edEffectsOf(scene)[position] || {});
    }
  });

  // Save one of a show's effects into the library.
  //
  // The name is asked for rather than taken from the effect, because an
  // effect's name is a cue label ("scene chorus") and a library entry is
  // something you will go looking for by name a month later. Saving over
  // an existing name is how you edit one — the same contract the builder's
  // Save has, so the two cannot disagree about what a name means.
  async function edKeepEffect(effect) {
    if (!effect || !effect.type) return;
    const suggested = effect.name || effect.type;
    const name = window.prompt(
      "Save this effect to the library as:", suggested);
    if (name === null) return;
    const status = $("scriptStatus");
    try {
      const body = await post("api/effects/presets", {
        name: name,
        effect: effect,
        note: "kept from " + ($("scriptWhich").textContent || "a show"),
      });
      status.textContent = 'Saved "' + body.preset.name +
        '" to the library — Claude can use it by name in the next show.';
      // The Effects tab's preset list is now out of date, so refresh it.
      // Called directly: it is a function declaration in this same scope,
      // so a `typeof` guard around it can never be false — and a guard
      // that cannot fail reads as "this might not exist", which sends the
      // next person looking for a case there isn't one of.
      loadEffects();
    } catch (error) {
      status.textContent = "could not save it: " + error.message;
    }
  }

  // The Code view is an editor, not a mirror: what is typed there is the
  // show as soon as it parses, and the forms above redraw from it. A
  // half-typed brace leaves the last good script alone and says so, rather
  // than blanking the editor somebody is in the middle of using.
  $("scriptText").addEventListener("change", () => {
    let parsed;
    try {
      parsed = JSON.parse($("scriptText").value);
    } catch (error) {
      edStatus("That is not valid JSON yet — " + error.message, true);
      return;
    }
    ed.script = parsed;
    edStatus("");
    edTouch();
  });

  // The strip is drawn from measured width, so it has to be redrawn when
  // the width changes — including when the tab it lives on is shown, since
  // a hidden pane measures zero.
  window.addEventListener("resize", () => {
    edDrawStrip();
    edDrawWave();
    edDrawLanes();
    edDrawFxLanes();
    edRenderScenes();
  });

  // ------------------------------------------------------------------
  // Shows: the script editor — the whole show, as the file it is
  // ------------------------------------------------------------------
  let scriptTrack = null;
  let scriptSaved = "";    // the Code text as it was opened or last saved

  // Who wrote the show that is open, and what the writer was told.
  //
  // Both are fetched rather than remembered, because the editor opens
  // shows it did not compile — including ones from before any of this
  // existed, which is why a missing record is a sentence and not an error.
  async function loadDirectorReport(hash) {
    const line = $("scriptWho");
    line.textContent = "";
    try {
      line.textContent = describeDirector(await api(
        "api/show/" + hash + "/director"));
    } catch (error) {
      // A 404 here is the ordinary case for an older show, not a fault.
      line.textContent = "";
    }
  }

  async function loadDirectorPrompt(hash) {
    const box = $("promptText");
    box.textContent = "reading the brief…";
    try {
      const body = await api("api/show/" + hash + "/prompt");
      box.textContent = body.prompt;
      const summary = $("promptBox").querySelector("summary");
      summary.textContent = "What Claude is told about this track and your " +
        "room (" + body.fixtures + " lights, " +
        Math.round(body.chars / 1000) + "k characters)" +
        (body.available ? "" : " — brAIn is not installed, so nothing can " +
         "be sent");
    } catch (error) {
      box.textContent = error.message;
    }
  }

  // -- versions: every show this track has had --------------------------
  //
  // A compile used to overwrite the show that was there, so "rewrite it
  // with Claude" was a button you learned not to press on a show you had
  // spent an evening editing. Every save is its own version now and one
  // pointer says which plays.
  //
  // The list is rendered from the server's answer on every mutation
  // rather than patched in place: activate, rename and delete all return
  // the whole list, so there is one shape of "what the versions are" and
  // the panel never holds a second opinion about which one is live.
  let versionRows = [];

  function renderVersions(payload) {
    versionRows = (payload && payload.versions) || [];
    const box = $("versionList");
    const summary = $("versionSummary");
    box.innerHTML = "";
    if (!versionRows.length) {
      summary.textContent = "Versions of this show";
      box.innerHTML = '<p class="muted small">Nothing compiled for this ' +
        "track yet.</p>";
      return;
    }
    summary.textContent = "Versions of this show (" + versionRows.length + ")";
    for (const version of versionRows) {
      const row = document.createElement("div");
      row.className = "row";
      const main = document.createElement("div");
      main.className = "row-main";
      const title = document.createElement("strong");
      title.textContent = version.name ||
        (VERSION_SOURCES[version.source] || version.source);
      main.appendChild(title);
      const note = document.createElement("span");
      note.className = "muted small";
      const bits = [];
      if (version.active) bits.push("playing");
      if (version.name) {
        bits.push(VERSION_SOURCES[version.source] || version.source);
      }
      if (version.created_at) bits.push(whenShort(version.created_at));
      if (version.cues) bits.push(version.cues + " cues");
      if (version.scenes) bits.push(version.scenes + " scenes");
      if (version.note) bits.push(version.note);
      note.textContent = bits.join(" · ");
      main.appendChild(note);
      row.appendChild(main);

      const actions = document.createElement("div");
      actions.className = "row-actions";
      if (!version.active) {
        actions.appendChild(versionButton("Play this one", () =>
          versionAction(version.id, "activate")));
      }
      actions.appendChild(versionButton(version.name ? "Rename" : "Name it",
        () => renameVersion(version)));
      if (!version.active) {
        actions.appendChild(versionButton("Delete", () =>
          versionAction(version.id, "delete")));
      }
      row.appendChild(actions);
      box.appendChild(row);
    }
  }

  const VERSION_SOURCES = {
    claude: "written by Claude",
    algorithmic: "BRight's own director",
    revision: "revised by Claude",
    edit: "your edit",
    import: "read from the file",
  };

  // Only the pins for songs actually in the set. A pin for a song that
  // is not playing is a line that can never do anything, and it would
  // outlive every edit that removed the song it was about.
  function partyPinsFor(hashes) {
    const out = {};
    for (const hash of hashes) {
      if (partyPins[hash]) out[hash] = partyPins[hash];
    }
    return out;
  }

  function versionButton(label, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn small";
    button.textContent = label;
    button.addEventListener("click", onClick);
    return button;
  }

  function whenShort(seconds) {
    try {
      return new Date(seconds * 1000).toLocaleString(undefined,
        { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch (ignored) {
      return "";
    }
  }

  async function versionAction(id, verb, body) {
    if (!scriptTrack) return;
    const status = $("scriptStatus");
    const base = "api/show/" + scriptTrack + "/versions/" + id;
    try {
      const answer = verb === "delete"
        ? await api(base, { method: "DELETE" })
        : await post(base + "/" + verb, body || {});
      renderVersions(answer);
      if (verb === "activate") {
        // The show on disk is a different show now, so the editor has to
        // reopen rather than keep showing the one it had — an editor
        // holding a script the track no longer plays is the worst of the
        // two answers, because Save would write it back.
        await openScript(scriptTrack, "");
      }
      status.textContent = verb === "activate"
        ? "That version is what this track plays now."
        : "";
    } catch (error) {
      status.textContent = "could not do that: " + error.message;
    }
  }

  function renameVersion(version) {
    const name = window.prompt(
      "Name this version — naming it keeps it for good.",
      version.name || "");
    if (name === null) return;
    versionAction(version.id, "rename", { name: name });
  }

  // Save & compile has something to send only once a show is open and its
  // text is not empty.
  function edSaveState() {
    $("btnScriptSave").disabled = !scriptTrack || !$("scriptText").value.trim();
  }
  $("scriptText").addEventListener("input", edSaveState);

  async function openScript(hash, name) {
    scriptTrack = hash;
    $("showEditor").classList.remove("ed-empty");
    const status = $("scriptStatus");
    status.textContent = "loading…";
    try {
      const body = await api("api/show/" + hash + "/script");
      $("scriptWhich").textContent = body.title +
        (body.file ? " · " + body.file : " · not compiled yet");
      loadDirectorReport(hash);
      loadDirectorPrompt(hash);
      edLoadWave(hash);
      $("scriptText").value = body.script
        ? JSON.stringify(body.script, null, 2)
        : "";
      scriptSaved = $("scriptText").value;
      edSaveState();
      renderScriptEffects(body);
      renderVersions(body);
      edPlay(false);
      ed.hash = hash;
      ed.script = body.script || null;
      ed.window = null;
      ed.selected = null;
      ed.t = 0;
      ed.duration = Number(body.duration_s) || 0;
      $("edFloor").dataset.built = "";
      edRenderScript();
      if (ed.script) {
        await edRefreshOutline();
        await edFetchWindow(0);
        edSeek(0, false);
      } else {
        ed.outline = null;
        ed.timeline = null;
        ed.fixtures = [];
        edDrawStrip();
        edDrawWave();
        edDrawLanes();
        edDrawFxLanes();
        edRenderScenes();
        edPaint();
      }
      status.textContent = body.compiled
        ? "Compiled: " + body.stats.cues + " cues, peak " +
          body.stats.peak_per_device_hz + "/s per bulb."
        : "This song has no show yet. Press Build show beside it, above.";
      $("showCues").hidden = true;
    } catch (error) {
      status.textContent = "could not open it: " + error.message;
    }
  }

  // Only the effects with something wrong with them.
  //
  // This listed every effect in the show — name, scene, fixture count,
  // move count, busiest bulb — which on a real show is forty rows of
  // numbers nobody reads, pushing the rest of the page down. The effect
  // lanes above draw the same walk, and they draw it against the song,
  // which is the form that answers a question. What a LIST is still the
  // right shape for is the exceptions, so that is what is left: when the
  // show is fine, this whole block is gone.
  function renderScriptEffects(body) {
    const list = $("scriptEffects");
    list.innerHTML = "";
    const problems = (body.effects || []).filter((entry) => entry.note);
    $("scriptProblemsHead").hidden = !problems.length;
    for (const entry of problems) {
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = '<div class="row-main"><strong></strong>' +
        '<span class="muted small"></span></div>';
      row.querySelector("strong").textContent =
        "⚠ " + (entry.name || entry.type) + " (" + entry.type + ")";
      row.querySelector(".muted").textContent =
        entry.where + " — " + entry.note;
      list.appendChild(row);
    }
  }

  $("btnScriptSave").addEventListener("click", async () => {
    const status = $("scriptStatus");
    if (!scriptTrack) {
      status.textContent = "Open a track's show first.";
      return;
    }
    const text = $("scriptText").value;
    let script;
    try {
      script = JSON.parse(text);
    } catch (error) {
      status.textContent = "That is not valid JSON — " + error.message;
      return;
    }
    // The Code view and the forms are the same document, and `change` has
    // already fired on the textarea by the time a click lands here — so
    // parsing it is both a validity check and the current script.
    ed.script = script;
    status.textContent = "compiling…";
    try {
      const body = await put("api/show/" + scriptTrack + "/script", { script });
      status.textContent = "Saved and compiled: " + body.stats.cues +
        " cues, peak " + body.stats.peak_per_device_hz + "/s per bulb.";
      scriptSaved = text;
      renderScriptEffects(body);
      renderVersions(body);
      loadShows();
    } catch (error) {
      status.textContent = error.message;
    }
  });

  $("btnScriptReload").addEventListener("click", async () => {
    const status = $("scriptStatus");
    if (!scriptTrack) {
      status.textContent = "Open a track's show first.";
      return;
    }
    status.textContent = "reading the file…";
    try {
      const body = await post("api/show/" + scriptTrack + "/script/import", {});
      $("scriptText").value = JSON.stringify(body.script, null, 2);
      renderScriptEffects(body);
      renderVersions(body);
      ed.script = body.script || null;
      edTouch();
      scriptSaved = $("scriptText").value;
      status.textContent = "Read from " + body.file + " and compiled: " +
        body.stats.cues + " cues.";
      loadShows();
    } catch (error) {
      status.textContent = error.message;
    }
  });

  // Notes to the director. The revised show comes back through openScript
  // so the strip, the forms and the Code view are all the new script —
  // a revision that only updated one of them would be three editors
  // disagreeing about which show is open.
  $("btnRevise").addEventListener("click", async () => {
    const status = $("reviseStatus");
    const button = $("btnRevise");
    if (!scriptTrack) {
      status.textContent = "Open a track's show first.";
      return;
    }
    const feedback = $("reviseText").value.trim();
    if (!feedback) {
      status.textContent = "Say what you want changed first.";
      return;
    }
    button.disabled = true;
    status.textContent = "Claude is revising the show — this can take a " +
      "couple of minutes…";
    try {
      const body = await claudeJob("api/show/" + scriptTrack + "/revise",
        { feedback }, (seconds) => {
          status.textContent = "Claude is revising the show — " + seconds +
            "s so far, this can take a couple of minutes…";
        });
      const took = body.director && body.director.seconds
        ? " in " + Math.round(body.director.seconds) + "s" : "";
      $("reviseText").value = "";
      await openScript(scriptTrack);
      status.textContent = "Revised" + took + " — " + body.stats.cues +
        " cues. The preview above is the new show.";
      loadShows();
    } catch (error) {
      status.textContent = "Not revised — " + error.message;
    } finally {
      button.disabled = false;
    }
  });

  $("btnShowCues").addEventListener("click", async () => {
    const pre = $("showCues");
    if (!scriptTrack) {
      $("scriptStatus").textContent = "Open a track's show first.";
      return;
    }
    if (!pre.hidden) {
      pre.hidden = true;
      return;
    }
    try {
      const body = await api("api/show/" + scriptTrack + "/cues?limit=400");
      pre.hidden = false;
      pre.textContent = body.cues.map((cue) =>
        cue.t.toFixed(2).padStart(8) + "s  " + cue.ch.padEnd(4) + " " +
        String(cue.target).padEnd(14) + " " + cue.desc).join("\n") +
        (body.total > body.cues.length
          ? "\n… " + (body.total - body.cues.length) + " more"
          : "");
    } catch (error) {
      $("scriptStatus").textContent = error.message;
    }
  });

  // ------------------------------------------------------------------
  // Party: one screen — pick the shows, press Play
  // ------------------------------------------------------------------
  async function loadParties() {
    try {
      const body = await api("api/parties");
      const list = $("partyList");
      list.innerHTML = "";
      if (!(body.parties || []).length) {
        list.innerHTML = '<p class="muted">No saved sets yet — tick some ' +
          "songs above and press <em>Save as a set</em>.</p>";
      }
      for (const party of body.parties || []) {
        const row = document.createElement("div");
        row.className = "row";
        row.dataset.name = party.name;
        row.innerHTML = '<div class="row-main"><strong></strong>' +
          '<span class="muted small"></span></div>' +
          '<div class="row-actions">' +
          '<button class="btn small" data-act="start">▶ Start</button>' +
          '<button class="btn small" data-act="load">Load</button>' +
          '<button class="btn small" data-act="drop">Delete</button></div>';
        row.querySelector("strong").textContent = party.name;
        const bits = [];
        if (party.media_player) bits.push(speakerNameOf(party.media_player));
        if (party.folder) bits.push(party.folder);
        const songs = (party.tracks || []).length;
        if (songs) bits.push(songs + (songs === 1 ? " song" : " songs"));
        const count = (party.fixtures || []).length;
        bits.push(count ? count + (count === 1 ? " light" : " lights")
          : "all lights");
        if (party.end_scene) bits.push("ends with " + party.end_scene);
        row.querySelector(".muted").textContent = bits.join(" · ");
        list.appendChild(row);
      }
    } catch (error) {
      $("partyStatus").textContent = "could not read the parties: " +
        error.message;
    }
  }

  // -- the set: which shows play, in what order -------------------------
  //
  // Ticked hashes, in tick order, because the order is a choice and a
  // Set would throw it away. Held here rather than read back off the
  // DOM so a repaint (a rescan, a saved set being loaded) cannot lose
  // it.
  let partySet = [];

  // hash -> version id, for the songs that are not simply playing their
  // live show. Absent is the default and it means "the latest one",
  // which is why this is a sparse map rather than a value per song.
  let partyPins = {};

  // What the show picker says for "whatever is live": it names what the
  // picker chooses (a bare "Latest" under a song read as nothing).
  const PARTY_LATEST = "Latest show";

  // The set's songs and short clips (`findClips`, the Library's own rule),
  // in list order. With nothing ticked a party plays the songs and leaves
  // the clips out: a clip is usually a drop cut from a song that is also
  // here in full, and "everything" would play that drop twice. A clip
  // ticked by hand plays like any song.
  let partySongs = [];
  let partyCount = null;   // countSongs of the library as last loaded
  function partyEverything() {
    // No clips set apart: everything plays, which is what an empty list
    // already means to the server.
    return partyCount && partyCount.clips.size ? partySongs.slice() : [];
  }

  // -- which lights may join in -----------------------------------------
  //
  // Light Map ids, none meaning every light. A set can also name a zone,
  // a bare serial or a light that has left the map: those are kept as
  // they are, because dropping the last one would turn "only the lounge"
  // into the whole house.
  let partyLights = [];
  let partyMapLights = [];
  const partyLightNames = (f) => [f.id, f.serial, f.entity_id, f.zone]
    .filter(Boolean).map((name) => String(name).toLowerCase());

  function renderPartyLights() {
    const wanted = new Set(partyLights.map((id) => id.toLowerCase()));
    const zones = new Map();
    for (const light of partyMapLights.slice().sort(byZoneThenName)) {
      const zone = String(light.zone || "").trim();
      if (!zones.has(zone)) zones.set(zone, []);
      zones.get(zone).push({ serial: light.id, label: light.label,
        on: partyLightNames(light).some((name) => wanted.has(name)) });
    }
    const on = new Set(Array.from(zones.values()).flat()
      .filter((light) => light.on).map((light) => light.serial));
    drawBulbGroups($("partyLights"), Array.from(zones, ([zone, bulbs]) =>
      ({ key: "zone:" + zone, name: zone || "No zone", bulbs })),
    (id) => on.has(id), "Every light in ");
    if (!partyMapLights.length) {
      $("partyLights").innerHTML =
        '<p class="muted small">No lights on the Light Map yet.</p>';
    }
    partyLightsCount();
  }

  function partyLightsCount() {
    const box = $("partyLights");
    countBulbGroups(box);
    const ticked = box.querySelectorAll("input[data-serial]:checked").length;
    $("partyLightsCount").textContent = !partyLights.length
      ? "every light on the Light Map"
      : ticked ? "only " + ticked + " of " + partyMapLights.length
        : "only lights that are not on the Light Map any more";
  }

  $("partyLights").addEventListener("change", (event) => {
    tickBulbGroup(event);
    const known = new Set(partyMapLights.flatMap(partyLightNames));
    const ticked = Array.from($("partyLights")
      .querySelectorAll("input[data-serial]:checked"))
      .map((input) => input.dataset.serial);
    partyLights = !ticked.length ? [] : ticked.concat(
      partyLights.filter((id) => !known.has(id.toLowerCase())));
    partyLightsCount();
  });

  async function loadPartyLights() {
    try {
      partyMapLights = (await api("api/map")).fixtures || [];
      renderPartyLights();
    } catch (error) {
      $("partyLightsCount").textContent =
        "could not read the Light Map: " + error.message;
    }
  }

  async function loadPartySet() {
    const box = $("partySet");
    try {
      const lib = await api("api/library");
      const tracks = (lib.tracks || []).filter((t) => t.analyzed);
      box.innerHTML = "";
      if (!tracks.length) {
        box.innerHTML = '<p class="muted small">Nothing analyzed yet — ' +
          "the Library tab does that.</p>";
        return;
      }
      // A hash that has left the library goes with it, or the party
      // starts and reports every one of them as skipped.
      const known = new Set(tracks.map((t) => t.hash));
      partySet = partySet.filter((hash) => known.has(hash));
      for (const hash of Object.keys(partyPins)) {
        if (!known.has(hash)) delete partyPins[hash];
      }
      const copies = findCopies(tracks);
      partyCount = countSongs(lib.tracks || []);
      const clips = partyCount.clips;
      partySongs = partyCount.playable;
      for (const track of songsThenClips(tracks, clips)) {
        if (clips.has(track.hash) && !box.querySelector(".list-group-head")) {
          box.appendChild(clipHeading(clips.size, clips.size < tracks.length));
        }
        const row = document.createElement("label");
        row.className = "row party-pick";
        const check = document.createElement("input");
        check.type = "checkbox";
        check.dataset.hash = track.hash;
        check.checked = partySet.includes(track.hash);
        const main = document.createElement("div");
        main.className = "row-main";
        const title = document.createElement("strong");
        title.textContent = displayName(track);
        main.appendChild(title);
        const note = document.createElement("span");
        note.className = "muted small";
        const bits = [];
        // Only what is out of the ordinary goes on the row: a song with a
        // show starts instantly, which is most of them, so saying so on
        // every row is a second line of the same words twenty times. A
        // song without one says so in its show slot, and the line above
        // the set says what happens to it. An analysis by an older BRight
        // plays as it is; the Library says so once, not here on every row.
        if (copies.has(track.hash)) {
          bits.push(copyNote(track, copies.get(track.hash), lib.folders));
        }
        note.textContent = bits.join(" · ");
        if (bits.length) main.appendChild(note);
        row.appendChild(check);
        row.appendChild(main);

        // Which of this song's shows to play. Filled in when somebody
        // reaches for it, never on load: a library of two hundred songs
        // would otherwise cost two hundred requests to render a list
        // that almost nobody changes. The empty option is the default
        // and it means "whatever is live", so the newest show is what
        // plays without anyone having chosen it.
        const pick = document.createElement("select");
        pick.className = "party-version";
        pick.dataset.hash = track.hash;
        pick.title = "Which of this song's shows to play";
        pick.innerHTML = '<option value="">' + PARTY_LATEST + "</option>";
        if (partyPins[track.hash]) {
          const pinned = document.createElement("option");
          pinned.value = partyPins[track.hash];
          pinned.textContent = "pinned version";
          pinned.selected = true;
          pick.appendChild(pinned);
        }
        // The picker is there only where there is a choice (more than one
        // show, or a pinned one); a song with no show yet says so in the
        // same place in small words, and a song with one show has nothing
        // there. On a phone the slot sits under the name (style.css).
        const shows = track.show ? Number(track.show.versions || 1) : 0;
        if (!(shows > 1 || partyPins[track.hash])) {
          const said = document.createElement("span");
          said.className = "muted small party-show-note";
          said.textContent = shows ? "" : "No show yet";
          row.appendChild(said);
          const order = document.createElement("span");
          order.className = "muted small party-order";
          row.appendChild(order);
          box.appendChild(row);
          continue;
        }
        pick.setAttribute("aria-label", "Which show of " + displayName(track));
        row.appendChild(pick);

        const order = document.createElement("span");
        order.className = "muted small party-order";
        row.appendChild(order);
        box.appendChild(row);
      }
      renderSetOrder();
    } catch (error) {
      box.innerHTML = "";
      box.textContent = "could not read the library: " + error.message;
    }
  }

  // The tick order, written beside each ticked row. Without it "in the
  // order you tick them" is a promise nothing on screen keeps.
  // The set is shown a page at a time instead of in a box that scrolls: a
  // scrolling box keeps every row it has clipped laid out underneath the
  // controls that follow it, so the name box and Save sat "on top of" rows
  // nobody could see. A ticked song is always shown.
  const PARTY_PAGE = 12;
  let partyShown = PARTY_PAGE;
  function pagePartySet() {
    const rows = Array.from($("partySet").querySelectorAll(".party-pick"));
    let hidden = 0;
    rows.forEach((row, index) => {
      const later = index >= partyShown &&
        !row.querySelector("input").checked;
      row.classList.toggle("party-later", later);
      if (later) hidden += 1;
    });
    let more = $("partyMore");
    if (!more) {
      more = document.createElement("button");
      more.id = "partyMore";
      more.type = "button";
      more.className = "btn small";
      more.addEventListener("click", () => {
        partyShown += 24;
        pagePartySet();
      });
      $("partySet").after(more);
    }
    syncGroupHeads($("partySet"), (row) =>
      !row.classList.contains("party-later"));
    more.hidden = hidden === 0;
    more.textContent = "Show " + Math.min(hidden, 24) + " more (" +
      rows.length + " listed)";
  }

  function renderSetOrder() {
    for (const row of $("partySet").querySelectorAll(".party-pick")) {
      const hash = row.querySelector("input").dataset.hash;
      const place = partySet.indexOf(hash);
      row.querySelector(".party-order").textContent =
        place < 0 ? "" : "#" + (place + 1);
    }
    pagePartySet();
    // Counted in the Library's words (`countSongs`): the rows here are
    // the analyzed songs and the short clips, and a song not analyzed yet
    // is not a row, so the line says so rather than counting it silently.
    const count = partySet.length;
    const c = partyCount || countSongs([]);
    const listed = { clips: c.clips, songs: c.songs - c.waiting };
    const songs = partyEverything().length;
    const words = [count
      ? count + " ticked of " + songWords(listed)
      : songs
        ? "None ticked: all " + plural(songs, "song", "songs") + " play, not the " +
          plural(c.clips.size, "short clip", "short clips")
        : "None ticked: everything plays"];
    if (c.waiting) {
      words.push(waitingWords(c) + (c.waiting === 1 ? ", so it does not play"
        : ", so they do not play"));
    }
    $("partySetCount").textContent = words.join(" · ");
    $("btnPartyStart").textContent = count
      ? "🎉 Play " + plural(count, "show", "shows")
      : songs ? "🎉 Play all " + plural(songs, "song", "songs")
        : "🎉 Play everything";
  }

  // Populate a song's version list the first time somebody opens it.
  ["pointerdown", "focus"].forEach((event) =>
    $("partySet").addEventListener(event, async (ev) => {
      const pick = ev.target.closest("select[data-hash]");
      if (!pick || pick.dataset.filled) return;
      pick.dataset.filled = "1";
      try {
        const body = await api("api/show/" + pick.dataset.hash + "/versions");
        const chosen = partyPins[pick.dataset.hash] || "";
        pick.innerHTML = "";
        const latest = document.createElement("option");
        latest.value = "";
        latest.textContent = PARTY_LATEST;
        latest.selected = !chosen;
        pick.appendChild(latest);
        for (const version of body.versions || []) {
          const option = document.createElement("option");
          option.value = version.id;
          option.textContent = (version.name ||
            VERSION_SOURCES[version.source] || version.source) +
            (version.active ? " (live)" : "") +
            (version.created_at ? " · " + whenShort(version.created_at) : "");
          option.selected = version.id === chosen;
          pick.appendChild(option);
        }
      } catch (error) {
        // The song has no versions the panel can read. Leaving the
        // default in place is the honest answer — it still plays.
        pick.dataset.filled = "";
      }
    }, true));

  $("partySet").addEventListener("change", (event) => {
    const pick = event.target.closest("select[data-hash]");
    if (pick) {
      if (pick.value) partyPins[pick.dataset.hash] = pick.value;
      else delete partyPins[pick.dataset.hash];
      return;
    }
    const check = event.target.closest("input[data-hash]");
    if (!check) return;
    const hash = check.dataset.hash;
    if (check.checked) {
      if (!partySet.includes(hash)) partySet.push(hash);
    } else {
      partySet = partySet.filter((other) => other !== hash);
    }
    renderSetOrder();
  });

  $("btnSetAll").addEventListener("click", () => {
    partySet = Array.from($("partySet").querySelectorAll("input[data-hash]"))
      .map((check) => { check.checked = true; return check.dataset.hash; });
    renderSetOrder();
  });

  $("btnSetNone").addEventListener("click", () => {
    partySet = [];
    for (const check of $("partySet").querySelectorAll("input[data-hash]")) {
      check.checked = false;
    }
    renderSetOrder();
  });

  // The scene list is fetched when somebody REACHES for the control, not
  // when the tab opens. Asking Core for its scenes is the one thing on
  // this tab that needs Core at all, and an install where it is not
  // reachable answers 502 — which is correct, and is a failed request in
  // the console on every visit to a tab whose default ("put the room
  // back") needs nothing from Core to work.
  let partyScenesLoaded = false;

  async function loadPartyScenes() {
    if (partyScenesLoaded) return;
    partyScenesLoaded = true;
    try {
      const body = await api("api/ha/entities?domain=scene");
      const select = $("partyScene");
      const previous = select.value;
      select.innerHTML = '<option value="">put the room back</option>';
      for (const entity of body.entities || []) {
        const option = document.createElement("option");
        option.value = entity.entity_id;
        option.textContent = entity.name;
        option.selected = entity.entity_id === previous;
        select.appendChild(option);
      }
      if (previous && select.value !== previous) partyScene(previous);
    } catch (error) {
      // A house with no scenes, or a Core that could not be asked. Say so
      // where the person is looking rather than leaving a control that
      // silently only ever offers its default.
      partyScenesLoaded = false;
      $("partyStatus").textContent =
        "could not read your scenes: " + error.message;
    }
  }

  // A scene the picker has not fetched yet — the one a saved set names.
  // Without this, loading a set would silently drop its end scene,
  // because a `<select>` cannot hold a value it has no option for.
  function partyScene(entityId) {
    const select = $("partyScene");
    if (!entityId) { select.value = ""; return; }
    if (!Array.from(select.options).some((o) => o.value === entityId)) {
      const option = document.createElement("option");
      option.value = entityId;
      option.textContent = entityId;
      select.appendChild(option);
    }
    select.value = entityId;
  }

  ["pointerdown", "focus"].forEach((event) =>
    $("partyScene").addEventListener(event, loadPartyScenes));

  $("btnPartySave").addEventListener("click", async () => {
    const status = $("pfStatus");
    try {
      const body = await post("api/parties", {
        name: $("partySetName").value,
        // The speaker the page shows, by name. Left as "the best one",
        // the set would move to whichever is calibrated next.
        media_player: $("partyPlayer").value ||
          $("partyPlayer").dataset.best || "",
        end_scene: $("partyScene").value,
        shuffle: $("partyShuffle").checked,
        fixtures: partyLights.slice(),
        tracks: partySet.slice(),
        versions: partyPinsFor(partySet),
      });
      status.textContent = 'Saved "' + body.party.name + '".';
      loadParties();
    } catch (error) {
      status.textContent = error.message;
    }
  });

  // Loading a saved set fills the screen with it rather than starting it.
  // The two are different intentions and one button cannot be both — and
  // the screen showing what a Play would do is the whole reason there is
  // only one party surface now.
  function fillPartyFromSaved(party) {
    if (!party) return;
    $("partySetName").value = party.name || "";
    $("partyShuffle").checked = party.shuffle === true;
    if (party.media_player) pickSpeaker($("partyPlayer"), party.media_player);
    partyScene(party.end_scene || "");
    partyLights = (party.fixtures || []).slice();
    renderPartyLights();
    partySet = (party.tracks || []).slice();
    partyPins = { ...(party.versions || {}) };
    for (const check of $("partySet").querySelectorAll("input[data-hash]")) {
      check.checked = partySet.includes(check.dataset.hash);
    }
    renderSetOrder();
  }

  $("partyList").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const name = button.closest(".row").dataset.name;
    const status = $("partyStatus");
    if (button.dataset.act === "start") {
      try {
        const result = await post("api/show/start_party", { party: name });
        status.textContent = "Party on: " + result.queue + " tracks queued." +
          ((result.skipped_tracks || []).length
            ? " Skipped (no longer analyzed): " +
              result.skipped_tracks.join(", ") + " — re-analyze from the " +
              "Library tab."
            : "");
        pollRunState();
      } catch (error) {
        status.textContent = error.message;
      }
    } else if (button.dataset.act === "load") {
      try {
        const body = await api("api/parties");
        fillPartyFromSaved((body.parties || []).find((p) => p.name === name));
        status.textContent = 'Loaded "' + name + '" — press Play to start it.';
      } catch (error) {
        status.textContent = error.message;
      }
    } else if (button.dataset.act === "drop") {
      try {
        await api("api/parties/" + encodeURIComponent(name),
                  { method: "DELETE" });
        loadParties();
      } catch (error) {
        status.textContent = error.message;
      }
    }
  });

  // ------------------------------------------------------------------
  // Manual — the room is the instrument, the grid is the clock
  // ------------------------------------------------------------------
  // v1 was a drum pad with no transport, and every complaint about it was
  // the same complaint: you could tap a figure and ask for it back, but
  // nothing on the screen said how fast, how long, or where in the bar you
  // were — so a loop that drifted and a loop that was fine looked
  // identical, and a melody could not be played into one at all.
  //
  // A DAW answers those before you ask. So:
  //
  //  * there is a TRANSPORT — a tempo, a bar, a beat, and a playhead —
  //    and it is the same grid the server records against.
  //  * you choose the loop's length in BARS before you play it. A length
  //    inferred from when somebody stopped tapping can only ever be
  //    approximately a bar, which is what "the loop doesn't stay with the
  //    music" was.
  //  * arming counts you in on a downbeat and notes snap to a grid.
  //  * every animation on this tab is EXTRAPOLATED LOCALLY from that
  //    grid, at frame rate, with no network traffic — the beat dot, the
  //    bar readout, each clip's sweep, and the dots on the map lighting
  //    where a clip's notes fall. Which means the pattern is visibly
  //    playing even when the bulb is off, unreachable, or the room is
  //    dark. Animating from arriving messages would draw the network.
  //
  // And unchanged from v1, because they were right: you tap the BULBS on
  // the map where they are, feedback is local and immediate, and the whole
  // tab is one screen — scrolling to reach DROP is the same as not having
  // DROP.
  const mn = {
    catalog: [],
    presets: [],
    aux: {},           // role → the state it was last sent
    dots: new Map(),   // fixture id → its dot, so a clip can light one
    recent: [],        // ids tapped lately — what a rack chip aims at
    clips: [],
    heads: new Map(),  // clip id → where its playhead was last frame
    tiles: new Map(),  // clip id → the elements the clock writes into
    socket: null,
    tries: 0,
    retry: null,
    poll: null,
    warned: false,
    statusTimer: null,
    session: "",       // the standing status line a toast returns to
    live: false,
    // The grid, as a position in beats at a moment on THIS page's clock.
    // Null until a transport event has arrived: an invented grid is worse
    // than a blank one, because it looks exactly like a working one.
    anchor: null,      // {at, beat, beatS, barBeats}
    drift: 0,          // beats of correction still being eased out
    kind: null,        // "track" | "tapped" | null
    bpm: 0,
    frame: null,
    lastFrame: 0,
    text: {},          // what each readout already says
    recBars: 4,
    recQuant: 0.5,
    armEcho: 0,        // ms until which REC shows the press it has not been told about
    tempoTaps: 0,
    tempoAt: 0,
  };

  // The one-shot rack, in the order a performance reaches for them.
  // Filtered against the real catalog, so a renamed effect drops out of
  // the strip instead of firing errors from it.
  const MN_SHOTS = ["stab", "strobe", "sparkle", "chase", "rainbow",
                    "colour_cycle", "colour_drift", "saturate", "sweep"];
  const MN_LONG_PRESS_MS = 500;
  const MN_MOVED_PX = 8;
  const MN_STRUCK_MS = 170;
  const MN_RECENT = 6;
  const MN_BARS = [1, 2, 4, 8];
  // Value in beats, then the note it is. 0 is off — a melody nobody wants
  // straightened has to be able to say so.
  const MN_QUANT = [[1, "¼"], [0.5, "⅛"], [0.25, "16"], [0, "—"]];
  // Past this, a difference between the local grid and the server's is a
  // re-phase (a downbeat, a tempo tap, a new session) and is meant to be
  // a jump. Under it, it is a correction and is walked off.
  const MN_EASE_BEATS = 1;
  const MN_ARM_ECHO_MS = 2500;
  const MN_TEMPO_IDLE_MS = 2500;

  function mnActive() {
    return $("pane-manual").classList.contains("active");
  }

  // The pane is exactly as tall as what is left below the top bar, which
  // is not a number this file gets to know: the bar wraps its tabs onto
  // one row or two depending on the width, so a fixed offset in vh is
  // right on one phone and wrong on the rest. Measured, then set.
  function mnFit() {
    const pane = $("pane-manual");
    if (!mnActive()) return;
    const top = pane.getBoundingClientRect().top;
    pane.style.height =
      Math.max(360, Math.round(window.innerHeight - top - 8)) + "px";
  }
  window.addEventListener("resize", mnFit);

  // ---- the clock ---------------------------------------------------
  function mnNow() { return performance.now() / 1000; }

  // Where the grid is, in beats since bar 1 beat 1, at this instant.
  function mnPos(now) {
    const a = mn.anchor;
    if (!a) return null;
    return a.beat + (now - a.at) / a.beatS + mn.drift;
  }

  // A transport event is the ONLY thing that moves the anchor. One clock
  // offset is taken from it and everything after that is arithmetic.
  function mnTransport(ev) {
    mn.kind = ev.kind || null;
    mn.bpm = Number(ev.bpm) || 0;
    // `ready: false` is a transport with no grid — a session on external
    // music that nobody has tapped a tempo into yet. It reports a bar of
    // 0, and drawing that as bar 1 would be a working-looking clock made
    // out of nothing, which is the one failure that cannot be seen.
    if (ev.ready === false) {
      mn.anchor = null;
      mn.drift = 0;
      mnSourceChip();
      mnPaintClock();
      return;
    }
    const barBeats = Math.max(1, Math.round(Number(ev.bar_beats)) || 4);
    const bpm = mn.bpm;
    let beatS = Number(ev.beat_s) || (bpm ? 60 / bpm : 0);
    if (!(beatS > 0.05 && beatS < 6)) beatS = 0.5;
    const now = mnNow();
    const serverNow = Number(ev.server_now) || 0;
    const offset = now - serverNow;
    const bar = Math.max(1, Math.round(Number(ev.bar)) || 1);
    const nextBar = ev.next_bar_at === null || ev.next_bar_at === undefined
      ? NaN : Number(ev.next_bar_at);
    // `next_bar_at` is a phase EDGE; `bar`/`beat` are a rounded reading of
    // where one instant fell between two. The edge is preferred wherever
    // the server sent one that lands inside the bar it says it is in.
    let at, beat;
    if (isFinite(nextBar) && nextBar > serverNow - beatS &&
        nextBar - serverNow <= barBeats * beatS * 1.5) {
      at = nextBar + offset;
      beat = bar * barBeats;          // bar + 1, beat 1
    } else {
      at = serverNow + offset;
      beat = (bar - 1) * barBeats +
        Math.max(0, (Math.round(Number(ev.beat)) || 1) - 1);
    }
    const was = mnPos(now);
    mn.anchor = { at, beat, beatS, barBeats };
    const is = beat + (now - at) / beatS;
    // Never jump the playhead backwards, and never lurch it forwards for
    // a correction small enough to walk off — the heartbeat lands every
    // five seconds, and a visible step on each one reads as the music
    // stuttering rather than as the page catching up.
    mn.drift = (was === null || Math.abs(was - is) > MN_EASE_BEATS)
      ? 0 : was - is;
    mnSourceChip();
    mnPaintClock();
  }

  function mnStartClock() {
    if (mn.frame !== null) return;
    mn.lastFrame = 0;
    const tick = () => {
      mn.frame = requestAnimationFrame(tick);
      mnPaintClock();
    };
    mn.frame = requestAnimationFrame(tick);
  }

  function mnStopClock() {
    if (mn.frame !== null) cancelAnimationFrame(mn.frame);
    mn.frame = null;
  }

  function mnText(id, text) {
    if (mn.text[id] === text) return;
    mn.text[id] = text;
    $(id).textContent = text;
  }

  function mnPaintClock() {
    const now = mnNow();
    const dt = mn.lastFrame ? Math.min(0.25, now - mn.lastFrame) : 0;
    mn.lastFrame = now;
    if (mn.drift && dt) {
      // Spending a correction may never stop the playhead, let alone
      // reverse it: a bar number that ticks backwards is worse than one
      // that is forty milliseconds out.
      const advance = dt / (mn.anchor ? mn.anchor.beatS : 0.5);
      const cap = mn.drift > 0 ? advance * 0.85 : advance * 2;
      const step = Math.min(Math.abs(mn.drift), Math.max(0.002, cap));
      mn.drift -= Math.sign(mn.drift) * step;
      if (Math.abs(mn.drift) < 0.002) mn.drift = 0;
    }
    const pos = mnPos(now);
    mnPaintBeat(pos);
    mnPaintClips(pos);
    mnPaintRec(pos);
    mnPaintTempoTap();
  }

  function mnPaintBeat(pos) {
    const dot = $("mnBeatDot");
    const a = mn.anchor;
    if (pos === null || !a) {
      dot.style.transform = "scale(0.5)";
      dot.style.opacity = "0.3";
      mnText("mnBpm", "— BPM");
      mnText("mnBarBeat", "bar — · beat —");
      return;
    }
    const bar = Math.floor(pos / a.barBeats) + 1;
    const inBar = pos - (bar - 1) * a.barBeats;
    const beat = Math.floor(inBar) + 1;
    const phase = inBar - Math.floor(inBar);
    // A strike, not a sine: brightest ON the beat and gone before the
    // next one. A wave that peaks between beats is the same shape as the
    // bug that inverted every beat pulse BRight ever compiled.
    const env = Math.max(0, 1 - phase * 2.4);
    const down = beat === 1;
    dot.style.transform =
      "scale(" + (0.5 + env * (down ? 0.5 : 0.3)).toFixed(3) + ")";
    dot.style.opacity = (0.25 + env * 0.75).toFixed(3);
    dot.style.background = down ? "var(--ink)" : "var(--azure)";
    mnText("mnBpm", (mn.bpm ? mn.bpm.toFixed(1) : "—") + " BPM");
    mnText("mnBarBeat", "bar " + bar + " · beat " + beat);
  }

  // ---- the clips, drawn from the grid ------------------------------
  function mnClipInk(id) {
    let hue = 0;
    const text = String(id);
    for (let i = 0; i < text.length; i += 1) {
      hue = (hue * 31 + text.charCodeAt(i)) % 360;
    }
    return "hsl(" + hue + ", 78%, 62%)";
  }

  function mnClipAt(clip, pos) {
    const a = mn.anchor;
    if (pos === null || !a) return null;
    const len = Math.max(1, Math.round(Number(clip.bars)) || 1) * a.barBeats;
    // `start_bar` is the transport's own bar NUMBER, and bar N begins at
    // beat (N-1) * bar_beats in the same numbering the anchor was taken
    // in — so the phone's cycle and the server's are the same cycle, not
    // two clocks that happen to agree for a while.
    const startBar = Number(clip.start_bar);
    const start = ((isFinite(startBar) ? startBar : 1) - 1) * a.barBeats;
    let p = (pos - start) % len;
    if (p < 0) p += len;
    return { p, len };
  }

  function mnFlashDots(ids, ink) {
    for (const id of ids || []) {
      const dot = mn.dots && mn.dots.get(id);
      if (!dot) continue;
      dot.style.setProperty("--clip-ink", ink);
      dot.classList.add("fired");
      clearTimeout(dot._mnFired);
      dot._mnFired = setTimeout(() => dot.classList.remove("fired"),
                                MN_STRUCK_MS);
    }
  }

  function mnPaintClips(pos) {
    // No grid, no playheads — and no remembered ones either, or the next
    // frame that has one fires every note between here and there.
    if (pos === null) { mn.heads.clear(); return; }
    for (const clip of mn.clips) {
      const tile = mn.tiles.get(clip.id);
      const at = mnClipAt(clip, pos);
      if (at === null) continue;
      // An armed clip has no cycle yet — its `start_bar` is the bar it
      // will begin on, which is not a position to sweep.
      const frac = clip.state === "armed" ? 0 : at.p / at.len;
      if (tile) {
        tile.arc.style.strokeDashoffset =
          (tile.circumference * (1 - frac)).toFixed(2);
        tile.head.style.left = (frac * 100).toFixed(2) + "%";
      }
      // The notes themselves, on the map, from this page's clock. A clip
      // that is looping shows it on the bulbs whether or not the bulbs
      // are answering.
      const was = mn.heads.get(clip.id);
      mn.heads.set(clip.id, at.p);
      if (was === undefined || clip.muted || clip.state !== "looping") continue;
      const ink = mnClipInk(clip.id);
      for (const event of clip.events || []) {
        let beat = Number(event.beat);
        if (!isFinite(beat)) continue;
        beat = ((beat % at.len) + at.len) % at.len;
        const due = was <= at.p
          ? (beat > was && beat <= at.p)
          : (beat > was || beat <= at.p);
        if (due) mnFlashDots(event.ids, ink);
      }
    }
  }

  function mnPaintRec(pos) {
    const button = $("btnMnRec");
    const a = mn.anchor;
    const recording = mn.clips.find((c) => c.state === "recording");
    const armed = mn.clips.find((c) => c.state === "armed");
    let label = "● REC";
    let state = "";
    let frac = 0;
    if (recording) {
      state = "recording";
      const bars = Math.max(1, Math.round(Number(recording.bars)) || 1);
      const at = mnClipAt(recording, pos);
      if (at && a) {
        const barIn = Math.min(bars, Math.floor(at.p / a.barBeats) + 1);
        label = "REC bar " + barIn + "/" + bars;
        frac = at.p / at.len;
      } else {
        label = "REC · " + bars + " bars";
      }
    } else if (armed) {
      state = "armed";
      let left = null;
      if (a && pos !== null) {
        const startBar = Number(armed.start_bar);
        const start = isFinite(startBar) && startBar > 0
          ? (startBar - 1) * a.barBeats
          : (Math.floor(pos / a.barBeats) + 1) * a.barBeats;
        left = start - pos;
      }
      label = left !== null && left > 0
        ? "ARMED · in " + Math.ceil(left) : "ARMED";
    } else if (performance.now() < mn.armEcho) {
      // The press, before the server has said anything about it. A
      // control that looks unchanged for a round trip is a control that
      // gets pressed twice, and two arms is a lost take.
      state = "armed";
      label = "ARMED…";
    }
    mnText("mnRecLabel", label);
    button.classList.toggle("armed", state === "armed");
    button.classList.toggle("recording", state === "recording");
    $("mnRecFill").style.width = (frac * 100).toFixed(1) + "%";
  }

  function mnPaintTempoTap() {
    if (!mn.tempoTaps) return;
    if (performance.now() - mn.tempoAt > MN_TEMPO_IDLE_MS) mn.tempoTaps = 0;
    mnText("btnMnTempoTap", mn.tempoTaps ? "TAP " + mn.tempoTaps : "TAP");
  }

  // ---- the wire ----------------------------------------------------
  // One socket, opened while the tab is in front. Sends are
  // fire-and-forget: a gesture handler that awaits anything has already
  // cost the latency this whole tab exists to remove.
  function mnWsUrl() {
    // Relative, like every other request here — the panel is served under
    // the ingress prefix and an absolute path escapes it.
    const scheme = location.protocol === "https:" ? "wss://" : "ws://";
    return scheme + location.host +
      new URL("api/live/ws", location.href).pathname;
  }

  function mnConnect() {
    if (!mnActive() || document.visibilityState === "hidden") return;
    mnStartClock();
    const open = mn.socket &&
      (mn.socket.readyState === WebSocket.CONNECTING ||
       mn.socket.readyState === WebSocket.OPEN);
    if (open) return;
    let socket;
    try {
      socket = new WebSocket(mnWsUrl());
    } catch (error) {
      mnWarnOnce(error);
      mnReconnect();
      return;
    }
    mn.socket = socket;
    socket.onopen = () => {
      mn.tries = 0;
      mnStopPoll();
      mnRawSend({ op: "hello" });
    };
    socket.onmessage = (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch (ignored) {
        return;   // an event we cannot read is an event we cannot render
      }
      if (message.ev === "state") {
        mnRenderState(message);
        // A session whose music did not start still starts, and the
        // sentence saying so rides the state it arrived with.
        if (message.warning) mnFlash("⚠ " + message.warning, true);
      } else if (message.ev === "transport") {
        mnTransport(message);
      } else if (message.ev === "error") {
        mnFlash(message.message || "", true);
      }
    };
    // An `error` event on a socket carries nothing worth reporting and is
    // always followed by `close`, which is where the retry lives — so a
    // server without the live socket costs one warning, not one a second.
    socket.onerror = () => { mnWarnOnce("live socket unavailable"); };
    socket.onclose = () => {
      // A route that is not there closes cleanly rather than erroring, so
      // the warning belongs here too — the gestures have quietly changed
      // transport and that is worth exactly one line.
      mnWarnOnce("live socket closed");
      if (mn.socket === socket) mn.socket = null;
      mnStartPoll();
      mnReconnect();
    };
  }

  function mnWarnOnce(reason) {
    if (mn.warned) return;
    mn.warned = true;
    console.warn("BRight: live socket unavailable, falling back to " +
                 "one request per gesture", reason);
  }

  function mnReconnect() {
    if (mn.retry || !mnActive()) return;
    const wait = Math.min(4000, 500 * Math.pow(2, mn.tries));
    mn.tries = Math.min(mn.tries + 1, 3);
    mn.retry = setTimeout(() => { mn.retry = null; mnConnect(); }, wait);
  }

  function mnDisconnect() {
    if (mn.retry) { clearTimeout(mn.retry); mn.retry = null; }
    mnStopPoll();
    mnStopClock();
    const socket = mn.socket;
    mn.socket = null;
    if (socket) {
      socket.onclose = null;
      socket.onerror = null;
      try { socket.close(); } catch (ignored) { /* already gone */ }
    }
  }

  function mnRawSend(message) {
    const socket = mn.socket;
    if (!socket || socket.readyState !== WebSocket.OPEN) return false;
    try {
      socket.send(JSON.stringify(message));
      return true;
    } catch (ignored) {
      return false;   // the socket is dying; the HTTP path takes it
    }
  }

  // The transport ops have no HTTP verb, and cannot have one: they are a
  // conversation with a running grid. Saying so is the point — a REC
  // button that silently did nothing is exactly the ambiguity this
  // rewrite exists to remove.
  const MN_NEEDS_SOCKET = {
    tempo_tap: "Tap tempo needs the live connection — reconnecting.",
    downbeat: "The downbeat needs the live connection — reconnecting.",
    rec: "Recording needs the live connection — reconnecting.",
    clip: "Clips need the live connection — reconnecting.",
  };

  // Every gesture goes through here. The socket if there is one, one POST
  // if there is not — never awaited, so a slow request cannot hold up the
  // next tap, and never queued, because a beat played late is worse than
  // a beat not played.
  function mnDo(message) {
    if (mnRawSend(message)) return;
    let sent = null;
    if (message.op === "pad") {
      sent = post("api/live/pad", { pad: message.pad });
    } else if (message.op === "tap") {
      // No HTTP verb is a tap, so it degrades to what a tap IS — one
      // strike on one bulb, fired once.
      sent = post("api/live/effect", {
        type: "hit", select: { ids: [message.id] },
        bpm: Math.round(mn.bpm) || 120, seconds: 2,
      });
    } else if (message.op === "shot") {
      const body = { bpm: message.bpm, seconds: 8 };
      if (message.effect) body.effect = message.effect;
      else {
        body.type = message.type;
        body.select = message.ids ? { ids: message.ids } : {};
      }
      sent = post("api/live/effect", body);
    } else if (message.op === "aux") {
      sent = post("api/live/aux", { role: message.role,
                                    state: message.state });
    } else if (message.op === "start") {
      sent = post("api/live/start", {
        track_hash: message.track_hash, media_player: message.media_player,
      }).then(mnRefresh);
    } else if (message.op === "stop") {
      sent = post("api/live/stop", {}).then(mnRefresh);
    } else if (MN_NEEDS_SOCKET[message.op]) {
      mnFlash(MN_NEEDS_SOCKET[message.op], true);
    }
    if (sent) sent.catch((error) => mnFlash(error.message, true));
  }

  // Polling exists only for the window in which there is no socket. With
  // one open the server pushes, and a poll beside a push is two answers
  // to one question.
  function mnStartPoll() {
    if (mn.poll || !mnActive()) return;
    mn.poll = setInterval(() => {
      if (mnActive() && !mn.socket) mnRefresh();
      else mnStopPoll();
    }, 5000);
  }

  function mnStopPoll() {
    if (mn.poll) { clearInterval(mn.poll); mn.poll = null; }
  }

  function mnRefresh() {
    return api("api/live/state").then(mnRenderState)
      .catch(() => { /* the next push or poll answers */ });
  }

  // ---- what the server says ----------------------------------------
  function mnRenderState(state) {
    const session = (state && state.session) || {};
    const live = !!session.active && session.status === "manual";
    mn.live = live;
    $("mnSetup").hidden = live;
    $("btnMnStop").hidden = !live;
    const was = mn.session;
    mn.session = live
      ? "Running" +
        (session.track && session.track !== "Manual session"
          ? " · ♪ " + session.track : "") +
        (session.playback_warning ? " · ⚠ " + session.playback_warning : "")
      : "";
    // A session that has just started or stopped outranks whatever the
    // line was saying about it — "Starting…" over a session that has
    // started is the one message guaranteed to be wrong.
    if (mn.session !== was && mn.statusTimer) {
      clearTimeout(mn.statusTimer);
      mn.statusTimer = null;
    }
    if (!mn.statusTimer) mnSetStatus(mn.session, false);
    // The grid belongs to the session, and only the session ENDING takes
    // it away — clearing it on every idle state would fight a transport
    // event that arrived first.
    if (!live && was) {
      mn.anchor = null; mn.kind = null; mn.bpm = 0;
      // Stopping put the switches back, so what each chip last sent is no
      // longer true and the next press is an "on" again.
      mn.aux = {};
      for (const chip of $("mnFx").querySelectorAll("[data-aux-role]")) {
        chip.classList.remove("on");
      }
    }

    // `/api/live/state` answers with a transport beside the clips; the
    // socket sends it as its own event. One reader either way.
    if (state && state.transport) mnTransport(state.transport);
    mn.clips = Array.isArray(state && state.clips) ? state.clips : [];
    // The arm has been acknowledged; the local echo has nothing left to
    // stand in for.
    if (mn.clips.some((c) => c.state === "armed" || c.state === "recording")) {
      mn.armEcho = 0;
    }
    for (const id of Array.from(mn.heads.keys())) {
      if (!mn.clips.some((c) => c.id === id)) mn.heads.delete(id);
    }
    mnPaintRail();
    mnPaintRings();
    mnSourceChip();
  }

  function mnSetStatus(text, warn) {
    const line = $("mnStatus");
    line.textContent = text;
    line.classList.toggle("warn", !!warn);
  }

  // The status line doubles as the toast — there is no room on this
  // screen for a second place to say things, and a refusal about a
  // session belongs beside the session.
  function mnFlash(text, warn, ms) {
    if (!text) return;
    mnSetStatus(text, warn);
    if (mn.statusTimer) clearTimeout(mn.statusTimer);
    mn.statusTimer = setTimeout(() => {
      mn.statusTimer = null;
      mnSetStatus(mn.session, false);
    }, ms || 4000);
  }

  // Which grid is authoritative, and therefore which controls exist. A
  // song carries its own analysed beats; nothing beside it offers to
  // overrule them, because they are the thing the room is meant to match.
  function mnSourceChip() {
    const chip = $("mnSource");
    const track = mn.kind === "track";
    const tapped = mn.kind === "tapped";
    chip.hidden = !mn.kind;
    chip.textContent = track ? "♪ track" : tapped ? "✋ tapped" : "";
    $("btnMnTempoTap").hidden = track || !(mn.live || tapped);
    $("btnMnDownbeat").hidden = !tapped;
  }

  // ---- the floor ---------------------------------------------------
  function mnPaintFloor(fixtures) {
    const floor = $("mnFloor");
    floor.innerHTML = "";
    mn.dots = new Map();
    for (const fixture of fixtures) {
      const dot = document.createElement("div");
      // Same three geometry details the Light Map's dots have: the drawing
      // is clamped inward (a 44px dot hangs half outside its own
      // coordinate), the name rides on the map rather than in a title, and
      // it flips inward at the edges so it is not clipped off the floor.
      const edge = fixture.x > 0.85 ? " edge-right"
        : fixture.x < 0.15 ? " edge-left" : "";
      dot.className = "map-dot mn-dot" + edge;
      placeDot(dot, fixture.x, fixture.y);
      dot.dataset.id = fixture.id;
      const glyph = document.createElement("span");
      glyph.className = "dot-glyph";
      glyph.textContent = ROLE_GLYPH[fixture.role] || "?";
      const name = document.createElement("span");
      name.className = "dot-name";
      name.textContent = fixture.label || fixture.id;
      dot.appendChild(glyph);
      dot.appendChild(name);
      floor.appendChild(dot);
      mn.dots.set(fixture.id, dot);
    }
    mnPaintRings();
  }

  // A bulb any clip is looping on wears that clip's colour, so the map
  // and the rail agree about what is playing without either being read.
  function mnPaintRings() {
    if (!mn.dots) return;
    const ink = new Map();
    for (const clip of mn.clips) {
      if (clip.state !== "looping" || clip.muted) continue;
      for (const id of clip.ids || []) {
        if (!ink.has(id)) ink.set(id, mnClipInk(clip.id));
      }
    }
    for (const [id, dot] of mn.dots) {
      const colour = ink.get(id);
      if (colour) dot.style.setProperty("--clip-ink", colour);
      dot.classList.toggle("looping", !!colour);
    }
  }

  function mnStrike(dot) {
    dot.classList.add("struck");
    clearTimeout(dot._mnStruck);
    dot._mnStruck = setTimeout(() => dot.classList.remove("struck"),
                               MN_STRUCK_MS);
  }

  $("mnFloor").addEventListener("pointerdown", (event) => {
    const dot = event.target.closest(".mn-dot");
    if (!dot) return;
    // The floor is `touch-action: none`, and this is what stops a
    // drummed rhythm from scrolling or zooming the page under it.
    event.preventDefault();
    const id = dot.dataset.id;
    mnStrike(dot);
    mnDo({ op: "tap", id });
    mn.recent = [id].concat(mn.recent.filter((x) => x !== id))
      .slice(0, MN_RECENT);
  });

  // ---- arming ------------------------------------------------------
  (function mnBuildRec() {
    // Built from the two tables above rather than typed into the markup:
    // the label and the value it sends have to be one fact, or a segment
    // arms a length nobody picked.
    const bars = $("mnRecBars");
    for (const count of MN_BARS) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = String(count);
      button.dataset.bars = String(count);
      button.title = count === 1 ? "A one bar loop" : "A " + count + " bar loop";
      bars.appendChild(button);
    }
    const quant = $("mnRecQuant");
    for (const [value, label] of MN_QUANT) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.dataset.quant = String(value);
      button.title = value
        ? "Snap notes to " + label : "Do not straighten what you play";
      quant.appendChild(button);
    }
    mnPaintSeg();
  })();

  function mnPaintSeg() {
    for (const button of $("mnRecBars").querySelectorAll("button")) {
      button.classList.toggle("on",
                              Number(button.dataset.bars) === mn.recBars);
    }
    for (const button of $("mnRecQuant").querySelectorAll("button")) {
      button.classList.toggle("on",
                              Number(button.dataset.quant) === mn.recQuant);
    }
  }

  $("mnRecBars").addEventListener("pointerdown", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    event.preventDefault();
    mn.recBars = Number(button.dataset.bars);
    mnPaintSeg();
  });

  $("mnRecQuant").addEventListener("pointerdown", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    event.preventDefault();
    mn.recQuant = Number(button.dataset.quant);
    mnPaintSeg();
  });

  $("btnMnRec").addEventListener("pointerdown", (event) => {
    event.preventDefault();
    const recording = mn.clips.find((c) => c.state === "recording");
    if (recording) {
      mnFlash("Recording — it closes itself at the end of the loop.", false);
      return;
    }
    // Pressing REC on an armed clip is what "no, not yet" means. There is
    // no cancel verb; deleting the clip that is waiting IS the cancel.
    const armed = mn.clips.find((c) => c.state === "armed");
    if (armed) {
      mn.armEcho = 0;
      mnDo({ op: "clip", id: armed.id, action: "delete" });
      mnFlash("Cancelled.", false, 2000);
      return;
    }
    mn.armEcho = performance.now() + MN_ARM_ECHO_MS;
    mnDo({ op: "rec", bars: mn.recBars, quantize: mn.recQuant });
  });

  // ---- the clip rail -----------------------------------------------
  function mnClipSig() {
    return mn.clips.map((clip) => [clip.id, clip.bars, clip.state,
      clip.muted ? 1 : 0, clip.rec_enabled ? 1 : 0,
      (clip.events || []).length].join(":")).join("|");
  }

  function mnPaintRail() {
    const rail = $("mnClipRail");
    const sig = (mn.live ? "live|" : "idle|") + mnClipSig();
    if (rail.dataset.sig === sig) return;   // the clock owns the rest
    rail.dataset.sig = sig;
    rail.innerHTML = "";
    mn.tiles.clear();
    if (!mn.clips.length) {
      const empty = document.createElement("span");
      empty.className = "mn-empty";
      empty.textContent = mn.live
        ? "No clips yet — pick a length and press REC."
        : "Start a session, then record a loop.";
      rail.appendChild(empty);
      return;
    }
    for (const clip of mn.clips) {
      rail.appendChild(mnClipTile(clip));
    }
  }

  const MN_SVG = "http://www.w3.org/2000/svg";

  function mnClipTile(clip) {
    const ink = mnClipInk(clip.id);
    const bars = Math.max(1, Math.round(Number(clip.bars)) || 1);
    const tile = document.createElement("div");
    tile.className = "mn-clip" + (clip.muted ? " muted" : "");
    tile.dataset.id = clip.id;
    tile.style.setProperty("--clip-ink", ink);

    // The sweep. An arc rather than a bar because a loop is a cycle, and
    // the whole question it answers is "where in the cycle are we".
    const radius = 16;
    const circumference = 2 * Math.PI * radius;
    const svg = document.createElementNS(MN_SVG, "svg");
    svg.setAttribute("class", "mn-clip-ring");
    svg.setAttribute("viewBox", "0 0 42 42");
    const track = document.createElementNS(MN_SVG, "circle");
    const arc = document.createElementNS(MN_SVG, "circle");
    for (const circle of [track, arc]) {
      circle.setAttribute("cx", "21");
      circle.setAttribute("cy", "21");
      circle.setAttribute("r", String(radius));
      circle.setAttribute("fill", "none");
      circle.setAttribute("stroke-width", "4");
    }
    track.setAttribute("stroke", "var(--line)");
    arc.setAttribute("stroke", ink);
    arc.setAttribute("stroke-linecap", "round");
    arc.setAttribute("transform", "rotate(-90 21 21)");
    arc.setAttribute("stroke-dasharray", circumference.toFixed(2));
    arc.setAttribute("stroke-dashoffset", circumference.toFixed(2));
    svg.appendChild(track);
    svg.appendChild(arc);
    tile.appendChild(svg);

    const name = document.createElement("span");
    name.className = "mn-clip-name" +
      (clip.state === "armed" ? " mn-clip-armed" : "");
    name.textContent = clip.state === "armed" ? "armed · " + bars
      : clip.state === "recording" ? "rec · " + bars
      : bars + (bars === 1 ? " bar" : " bars");
    tile.appendChild(name);

    // The pattern. Ticks where the notes are, a hairline where the clip
    // is now — the two together are how "this loop is doing something,
    // and it is doing it in time" stops being a matter of opinion.
    const strip = document.createElement("div");
    strip.className = "mn-clip-strip";
    const a = mn.anchor;
    const span = bars * (a ? a.barBeats : 4);
    for (const event of clip.events || []) {
      const beat = Number(event.beat);
      if (!isFinite(beat)) continue;
      const tick = document.createElement("i");
      tick.className = "mn-clip-tick";
      tick.style.left = (Math.min(1, Math.max(0, (beat % span) / span)) * 100)
        .toFixed(2) + "%";
      strip.appendChild(tick);
    }
    const head = document.createElement("i");
    head.className = "mn-clip-head";
    strip.appendChild(head);
    tile.appendChild(strip);

    const confirm = document.createElement("div");
    confirm.className = "mn-clip-confirm";
    // Record-enable is exclusive server-side — one clip takes the taps —
    // so this is a real state and not a guess at one.
    const dub = clip.rec_enabled
      ? ["rec_disable", "⏹ Dub"] : ["rec_enable", "⏺ Dub"];
    for (const [verb, label, danger] of [dub, ["clear", "Clear"],
                                         ["delete", "Delete", true]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.dataset.clipAct = verb;
      if (danger) button.className = "danger";
      confirm.appendChild(button);
    }
    tile.appendChild(confirm);

    mn.tiles.set(clip.id, { tile, arc, head, circumference });
    return tile;
  }

  (function () {
    // A tap and a hold start as the same press: the tap mutes, the hold
    // opens the two endings. Muting is the one that is reached for
    // mid-song, so it is the one that costs nothing to be wrong about.
    const rail = $("mnClipRail");
    let held = null;
    let timer = null;
    let from = null;

    function release() {
      if (timer) { clearTimeout(timer); timer = null; }
      held = null;
      from = null;
    }

    rail.addEventListener("pointerdown", (event) => {
      const tile = event.target.closest(".mn-clip");
      if (!tile) return;
      const action = event.target.closest("[data-clip-act]");
      const id = tile.dataset.id;
      if (action) {
        // Only the endings cancel the gesture. A press on the tile body
        // must not, or `overflow-x` on the rail stops scrolling and eight
        // clips become four — `touch-action: pan-x` sorts the two out.
        event.preventDefault();
        tile.classList.remove("confirming");
        mnDo({ op: "clip", id, action: action.dataset.clipAct });
        return;
      }
      if (tile.classList.contains("confirming")) {
        tile.classList.remove("confirming");
        return;
      }
      held = tile;
      from = { x: event.clientX, y: event.clientY };
      timer = setTimeout(() => {
        timer = null;
        if (held) held.classList.add("confirming");
        held = null;
      }, MN_LONG_PRESS_MS);
      // Without capture, a press that ends a few pixels outside the tile
      // never gets its `pointerup` — and the hold it started goes on to
      // open a confirm face nobody asked for.
      try { tile.setPointerCapture(event.pointerId); } catch (ignored) {
        /* a mouse without capture still gets pointerup */
      }
    });
    rail.addEventListener("pointermove", (event) => {
      if (!held || !from) return;
      if (Math.abs(event.clientX - from.x) > MN_MOVED_PX ||
          Math.abs(event.clientY - from.y) > MN_MOVED_PX) release();
    });
    rail.addEventListener("pointerup", () => {
      // A press that never became a hold is the mute. Optimistic, because
      // the answer arrives after the bar it was meant for.
      if (held && timer) {
        const id = held.dataset.id;
        const clip = mn.clips.find((c) => c.id === id);
        if (clip) {
          clip.muted = !clip.muted;
          held.classList.toggle("muted", clip.muted);
          mnPaintRings();
          mnDo({ op: "clip", id,
                 action: clip.muted ? "mute" : "unmute" });
        }
      }
      release();
    });
    rail.addEventListener("pointercancel", release);
  })();

  // A confirm face is a question, and pressing anywhere else answers it.
  document.addEventListener("pointerdown", (event) => {
    if (!mnActive()) return;
    for (const tile of $("mnClipRail").querySelectorAll(".confirming")) {
      if (!tile.contains(event.target)) tile.classList.remove("confirming");
    }
  }, true);

  // ---- the rack ----------------------------------------------------
  function mnPaintFx(fixtures) {
    const strip = $("mnFx");
    strip.innerHTML = "";
    const byType = new Map(mn.catalog.map((entry) => [entry.type, entry]));
    for (const type of MN_SHOTS) {
      const spec = byType.get(type);
      if (!spec) continue;
      const chip = document.createElement("button");
      chip.className = "btn";
      chip.textContent = spec.label || type;
      chip.dataset.fx = type;
      chip.title = spec.blurb || "";
      strip.appendChild(chip);
    }
    for (const preset of mn.presets) {
      const chip = document.createElement("button");
      chip.className = "btn";
      chip.textContent = "★ " + preset.name;
      chip.dataset.preset = preset.name;
      chip.title = "Saved effect — fires with the lights it was saved with";
      strip.appendChild(chip);
    }
    // Switch lights are not bulbs and cannot be tapped: they are on or
    // they are off, and the chip says which it will make them.
    const roles = Array.from(new Set(fixtures
      .filter((f) => f.kind !== "lifx").map((f) => f.role).filter(Boolean)));
    for (const role of roles) {
      const chip = document.createElement("button");
      chip.className = "btn" + (mn.aux[role] === "on" ? " on" : "");
      chip.textContent = role + " ⏻";
      chip.dataset.auxRole = role;
      strip.appendChild(chip);
    }
  }

  $("mnFx").addEventListener("pointerdown", (event) => {
    const chip = event.target.closest("button");
    if (!chip) return;
    event.preventDefault();
    // The bulbs you have just tapped are the bulbs the effect lands on:
    // tap two lamps, hit Sparkle, and it sparkles on those two. Nothing
    // tapped means the whole room, which is what a rack chip means when
    // you have not said otherwise.
    const ids = mn.recent.slice();
    const bpm = Math.round(mn.bpm) || 120;
    if (chip.dataset.fx) {
      const message = { op: "shot", type: chip.dataset.fx, bpm };
      if (ids.length) message.ids = ids;
      mnDo(message);
    } else if (chip.dataset.preset) {
      const preset = mn.presets.find((p) => p.name === chip.dataset.preset);
      if (preset) mnDo({ op: "shot", effect: preset.effect, bpm });
    } else if (chip.dataset.auxRole) {
      const role = chip.dataset.auxRole;
      const state = mn.aux[role] === "on" ? "off" : "on";
      mn.aux[role] = state;
      chip.classList.toggle("on", state === "on");
      mnDo({ op: "aux", role, state });
    }
  });

  // ---- loading -----------------------------------------------------
  async function loadManual() {
    mnFit();
    mnStartClock();
    try {
      const [lib, profiles, map, catalog, presets] = await Promise.all([
        api("api/library"), api("api/calibrate/profiles"), api("api/map"),
        api("api/effects/catalog"),
        api("api/effects/presets").catch(() => ({ presets: [] })),
      ]);
      mn.catalog = catalog.catalog || [];
      mn.presets = presets.presets || [];
      const trackSelect = $("mnTrack");
      const hadTrack = trackSelect.value;
      trackSelect.innerHTML = '<option value="">— no music —</option>';
      for (const track of (lib.tracks || []).filter((t) => t.analyzed)) {
        const option = document.createElement("option");
        option.value = track.hash;
        option.textContent = displayName(track);
        option.selected = track.hash === hadTrack;
        trackSelect.appendChild(option);
      }
      const playerSelect = $("mnPlayer");
      const hadPlayer = playerSelect.value;
      playerSelect.innerHTML = '<option value="">— speaker —</option>';
      for (const profile of profiles.profiles || []) {
        const option = document.createElement("option");
        option.value = profile.entity_id;
        option.textContent = profile.entity_id;
        option.selected = profile.entity_id === hadPlayer;
        playerSelect.appendChild(option);
      }
      const fixtures = map.fixtures || [];
      mnPaintFloor(fixtures.filter((f) => f.kind === "lifx"));
      mnPaintFx(fixtures);
      mnPaintRail();
      await mnRefresh();
    } catch (error) {
      mnFlash("failed: " + error.message, true);
    }
    mnFit();
  }

  // ---- the controls ------------------------------------------------
  $("btnMnStart").addEventListener("click", () => {
    const track = $("mnTrack").value;
    const player = $("mnPlayer").value;
    if (track && !player) {
      mnFlash("Pick a speaker to hear the track on — or clear the track " +
              "to perform without music.", true);
      return;
    }
    // Starting takes a snapshot of every mapped bulb, which is seconds
    // of LAN round trips — long enough that a silent button reads as a
    // dead one, and long enough to press twice.
    // Held long, not four seconds: the state event that replaces it is
    // what says it worked, and it cannot arrive until every mapped bulb
    // has been snapshotted.
    mnFlash("Starting…", false, 30000);
    mnDo({ op: "start", track_hash: track || undefined,
           media_player: player || undefined });
  });

  $("btnMnStop").addEventListener("click", () => {
    mnFlash("Stopping…", false, 30000);
    mnDo({ op: "stop" });
    mn.recent = [];
    mn.anchor = null;
    mn.kind = null;
    mn.bpm = 0;
    mnSourceChip();
  });

  // Pads fire on pointerDOWN — the press is the beat, and waiting for the
  // release adds the one latency a hand can feel.
  for (const [id, pad] of [["btnMnDrop", "drop"], ["btnMnFlash", "flash"]]) {
    $(id).addEventListener("pointerdown", (event) => {
      event.preventDefault();
      mnDo({ op: "pad", pad });
    });
  }

  $("btnMnTempoTap").addEventListener("pointerdown", (event) => {
    event.preventDefault();
    // The count is local and immediate; the tempo it produces is the
    // server's, because the server is what the recording is graded
    // against and two answers to "how fast" is one too many.
    if (performance.now() - mn.tempoAt > MN_TEMPO_IDLE_MS) mn.tempoTaps = 0;
    mn.tempoTaps += 1;
    mn.tempoAt = performance.now();
    mnDo({ op: "tempo_tap" });
  });

  $("btnMnDownbeat").addEventListener("pointerdown", (event) => {
    event.preventDefault();
    // The one control whose whole job is to move the playhead, so it is
    // the one place a backwards jump is correct: you pressed it because
    // the bar line is not where the lights think it is.
    const a = mn.anchor;
    const pos = mnPos(mnNow());
    if (a && pos !== null) {
      mn.anchor = { at: mnNow(),
                    beat: Math.round(pos / a.barBeats) * a.barBeats,
                    beatS: a.beatS, barBeats: a.barBeats };
      mn.drift = 0;
    }
    mnDo({ op: "downbeat" });
  });

  document.addEventListener("visibilitychange", () => {
    if (!mnActive()) return;
    if (document.visibilityState === "visible") mnConnect();
    else mnDisconnect();
  });

  // Load each tab's data when it first opens.
  tabs.addEventListener("click", (event) => {
    const button = event.target.closest(".tab[data-tab]");
    if (!button) return;
    // The Library tab used to open empty and wait to be told to scan, so
    // every visit began by pressing a button to be shown the music that
    // was already there — which reads as "it forgot my library again",
    // and after an add-on restart that is exactly what it looks like.
    // Nothing was ever lost: the analysis has always been in /data. It
    // just was not asked for. Affordable to do on every open now that a
    // rescan is a stat per file rather than a megabyte read per file.
    if (button.dataset.tab === "library") scanLibrary();
    if (button.dataset.tab === "map") loadBulbCandidates();
    if (button.dataset.tab === "calibrate") {
      loadCalPlayers();
      loadProfiles();
    }
    if (button.dataset.tab === "lab") {
      loadSyncChoices();
      loadHaEntities();
    }
    if (button.dataset.tab === "effects") {
      loadEffects();
      loadFxShowTracks();
    }
    if (button.dataset.tab === "party") {
      // The players first: a saved set's line names its speaker the way
      // the picker does.
      loadPartyPlayers().then(loadParties);
      loadPartySet();
      loadPartyLights();
    }
    // The live socket is open only while the Manual tab is in front — it
    // is a performance connection, and nothing off that tab has anything
    // to say down it.
    if (button.dataset.tab === "manual") {
      loadManual();
      mnConnect();
    } else {
      mnDisconnect();
    }
  });

  // Open the tab the address names (#lab, #map …), or the one the page
  // is marked to open on, through the same click every tab gets, so its
  // data loads exactly as if it had been pressed.
  {
    const named = decodeURIComponent(location.hash.replace(/^#/, ""));
    const wanted = /^[a-z]+$/.test(named) &&
      tabs.querySelector('.tab[data-tab="' + named + '"]');
    (wanted || tabs.querySelector(".tab.active")).click();
  }
})();
