// Update all, on the routine updates' one card (#3223): one press by a
// person installs each update the card lists, one after another, through the
// same `/api/upgrades/install` a row's own Update now asks. The page does the
// asking, so nothing installs with nobody there, and closing the page stops
// it before the next one.
//
// Home Assistant answers a long install late, or not at all when it is the
// thing restarting. So an update counts as installed only when its entity
// says so (`/api/upgrades/state`), and as refused only when Home Assistant
// said no; anything else is said as not confirmed.
const UPDATE_CHECK_MS = 5000;
const UPDATE_LONGEST_MS = 25 * 60 * 1000;   // one install, restart included
const UPDATE_IDLE_MS = 90 * 1000;           // shows the old version, not working on it
// What each one takes down with it (`upgrades.restarts`). brAIn goes after
// the other apps because this page stops answering while it restarts, and
// Home Assistant last of all.
const UPDATE_ORDER = { "": 0, brain: 1, supervisor: 2, os: 3, core: 4 };
const updateRun = { on: false, items: [], said: "", left: [] };

// What the last run ended with, while one it could not finish still waits.
function updateRunSaid(waiting) {
  return waiting.some((u) => updateRun.left.includes(u.entity_id)) ? updateRun.said : "";
}

function inInstallOrder(list) {
  return list.slice().sort((a, b) =>
    (UPDATE_ORDER[a.restarts || ""] || 0) - (UPDATE_ORDER[b.restarts || ""] || 0));
}

// Said before the press: what will stop, and when.
function updateRestartWords(list) {
  const own = list.some((u) => u.restarts === "brain");
  const ha = list.some((u) => u.restarts === "os" || u.restarts === "core");
  if (own && ha) return "Update all does brAIn after the other apps and Home Assistant last, because each one restarts. ";
  if (own) return "Update all does brAIn last, because it restarts. ";
  if (ha) return "Update all does Home Assistant last, because it restarts. ";
  return "";
}

// The words a row shows in place of its button while Update all works.
const UPDATE_ROW_WORDS = { waiting: "Waiting", installing: "Installing…",
  done: "Installed", refused: "Not installed", unsure: "Not confirmed", held: "Not started" };

function updateRunLine() {
  const at = updateRun.items.findIndex((i) => i.how === "installing");
  if (at < 0) return "Finishing…";
  const u = updateRun.items[at].u;
  return `Installing ${at + 1} of ${updateRun.items.length}: ${updateName(u)}. `
    + (u.restarts ? "This page may lose its connection for a while and comes back by itself. " : "")
    + "Keep this page open until it is done.";
}

// Watch one update until its entity says how it ended.
async function watchUpdate(item) {
  const u = item.u;
  const start = Date.now();
  let idleFrom = 0;
  for (;;) {
    let now = null;
    try {
      now = await api(`api/upgrades/state?entity_id=${encodeURIComponent(u.entity_id)}`,
        { timeout: 20000 });
    } catch (e) { /* the panel or Home Assistant is restarting: not an answer */ }
    const readable = !!(now && now.readable);
    if (readable && now.installed && (now.installed === u.latest
        || (!now.waiting && now.installed !== u.installed))) return { how: "done" };
    if (readable && !now.in_progress) idleFrom = idleFrom || Date.now();
    else idleFrom = 0;
    if (idleFrom && Date.now() - idleFrom > UPDATE_IDLE_MS) {
      return { how: "unsure", why: `Home Assistant still shows ${now.installed || "the old version"}` };
    }
    if (Date.now() - start > UPDATE_LONGEST_MS) {
      return { how: "unsure", busy: true, why: readable ? "it was still installing"
        : "Home Assistant could not be asked" };
    }
    await new Promise((r) => setTimeout(r, UPDATE_CHECK_MS));
  }
}

async function installOne(item) {
  try {
    await api("api/upgrades/install", { method: "POST", timeout: 90000,
      body: JSON.stringify({ entity_id: item.u.entity_id, latest: item.u.latest || "" }) });
  } catch (e) {
    // Only the panel's own no is a refusal (`h_upgrades_install`: 400 and
    // 409). No answer, a gateway's error and "not waiting any more" are
    // looked into.
    const no = (e.status === 400 || e.status === 409) && !e.unanswered;
    if (no) return { how: "refused", why: e.message || "Home Assistant did not say why" };
  }
  return watchUpdate(item);
}

function updateRunWords(items) {
  const done = items.filter((i) => i.how === "done").length;
  if (done === items.length) {
    return done === 1 ? `${updateName(items[0].u)} is updated.` : `All ${done} updates are installed.`;
  }
  const said = [`${done} of ${items.length} ${items.length === 1 ? "update is" : "updates are"} installed.`];
  items.forEach((i) => {
    const name = updateName(i.u);
    const why = String(i.why || "").replace(/[\s.]+$/, "");
    if (i.how === "refused") {
      said.push(why.includes(name) ? `${why}.` : `${name} was not installed: ${why}.`);
    } else if (i.how === "unsure") {
      said.push(`${name} is not confirmed: ${why}.`);
    } else if (i.how === "held") {
      said.push(`${name} was not started, because ${why} may still be installing.`);
    }
  });
  return said.join(" ");
}

async function updateAll(list) {
  if (updateRun.on) return;
  const items = inInstallOrder(list).map((u) => ({ u, how: "waiting", why: "" }));
  Object.assign(updateRun, { on: true, items, said: "", left: [] });
  for (const item of items) {
    // Restarting Home Assistant, or the machine, under an install that may
    // still be running could break it.
    const busy = items.find((i) => i.busy);
    if (busy && ["supervisor", "os", "core"].includes(item.u.restarts)) {
      Object.assign(item, { how: "held", why: updateName(busy.u) });
      continue;
    }
    item.how = "installing";
    renderFindings();
    Object.assign(item, await installOne(item));
  }
  // Read what is still waiting before the card is drawn from it.
  try { await api("api/upgrades", { timeout: 45000 }); } catch (e) { /* the next poll reads it */ }
  try { await refreshToday(); } catch (e) { /* the card is drawn from the last read */ }
  const all = items.every((i) => i.how === "done");
  Object.assign(updateRun, { on: false, items: [], said: updateRunWords(items),
    left: items.filter((i) => i.how !== "done").map((i) => i.u.entity_id) });
  renderFindings();
  toast(all ? updateRunWords(items) : "Not every update is installed yet. The card says which and why.");
}
