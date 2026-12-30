"use strict";
// BRUH Browser's page: a box to start an errand, the errand in progress with
// every step it took, what is waiting, the setup steps, the live browser and
// a history that opens. Everything an errand reports came from a web page,
// so it is drawn with textContent, never as HTML.

const $ = (sel) => document.querySelector(sel);
const state = { data: null, setupOpen: null, busy: false, drafts: {}, askedOpen: {}, confirmBuy: null, sending: false,
  logOpen: {}, logFree: {}, openHistory: null, openTask: null, oldOpen: null, screenFor: null, screenSet: false,
  stepsOpen: false, wasSet: false };
const ACTIVE = ["queued", "running", "needs_you"];

const STATE_WORDS = {
  queued: "Waiting", running: "Working", needs_you: "Waiting for you",
  done: "Done", failed: "Failed", stopped: "Stopped",
};
const STEP_WORDS = { done: "Done", not_yet: "Not yet", unknown: "Not proved yet", running: "Testing…", optional: "Optional" };
const STEP_ACTIONS = {
  1: { how: "If brAIn is signed in with your Claude account, this step does itself: this app borrows that sign-in. Otherwise, or if you would rather sign in here: a terminal opens on the browser's screen below, running Claude Code. Choose your Claude account (or type /login); its sign-in page opens in this Chrome. When it says you are signed in, run a Test: the terminal closes by itself.",
       buttons: [["Open the sign-in window", "terminal"]] },
  2: { how: "",
       buttons: [["Open the Web Store page", "open", "webstore"], ["Open Chrome's extensions page", "open", "extensions", true]] },
  3: { how: "Open claude.ai below and sign in, then click the puzzle-piece icon in Chrome's toolbar, open Claude, and sign in there too if it asks.",
       buttons: [["Open claude.ai", "open", "claude"]] },
  4: { how: "If the extension still asks before it acts: in the live browser below, click the Claude icon in Chrome's toolbar (or the puzzle-piece icon, then Claude) to open its side panel, and answer its question with Allow, choosing the answer that keeps allowing the site if it offers one. The extension's site permissions page lists the sites it may act on. Then test the extension.",
       buttons: [["Open the extension's site permissions", "open", "permissions"]] },
  5: { how: "Opens example.com and reads its heading: a harmless check that Claude Code can drive this Chrome, and that the extension acts without asking.",
       buttons: [["Test the extension", "test"]] },
};

function el(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") node.textContent = v;
    else if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) {
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { box.hidden = true; }, 5000);
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* an empty answer */ }
  if (!res.ok) throw Object.assign(new Error(data.error || `The panel answered ${res.status}.`), { status: res.status });
  return data;
}

function ago(ts) {
  if (!ts) return "";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const days = Math.floor(s / 86400);
  if (days < 14) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

function clock(ts) {
  return ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
}

function lasted(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  return s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

const WAYS = { direct: "like a person (screen, mouse, keyboard)", extension: "with the Claude extension" };

// Who asked for an errand, in words, from its recorded `source`: the page,
// or one of brAIn's faces. An errand with none recorded says nothing, and
// one from a face not listed here says only that it came through brAIn.
const ASKED = {
  panel: "Asked here", "brain:chat": "Asked in brAIn's chat", "brain:voice": "Asked by voice",
  "brain:terminal": "Asked in the terminal", "brain:task": "Asked by a brAIn task",
  "brain:connector": "Asked in the Claude app",
  "brain:minecraft": "Asked in Minecraft", "brain:minecraft_trusted": "Asked in Minecraft",
};

function askedWhere(source) {
  const s = String(source || "");
  if (!s) return "";
  return ASKED[s] || (/^brain(:|$)/.test(s) ? "Asked through brAIn" : "Asked by another app");
}

function money(value, currency) {
  if (value === null || value === undefined) return "";
  return `${Number(value).toFixed(2)}${currency ? " " + currency : ""}`;
}

// ------------------------------------------------------------- setup ---
async function stepAction(kind, page) {
  if (state.busy) return;
  state.busy = true;
  try {
    if (kind === "open") { await api("api/setup/open", { page }); toast("Opened in the browser below."); }
    if (kind === "terminal") { await api("api/setup/terminal", {}); toast("The sign-in window is open on the browser's screen below."); }
    if (kind === "test") { await api("api/setup/test", {}); toast("Testing…"); }
    if (kind === "test-direct") { await api("api/setup/test", { control: "direct" }); toast("Testing…"); }
    // With setup open the errand cards are put away; the Test's row says how it went.
    if ((kind === "test" || kind === "test-direct") && !state.setupOpen) $("#errand").scrollIntoView({ behavior: "smooth", block: "start" });
    else if (kind !== "test" && kind !== "test-direct") showScreen();
  } catch (err) {
    toast(err.message);
  } finally {
    state.busy = false;
    refresh();
  }
}

// A Test's row: that it passed and when, with its own report folded away.
function testDetail(test) {
  if (test.status !== "done") return [el("p", { text: test.detail })];
  return [el("p", { text: test.at ? `Passed ${ago(test.at)}.` : test.detail }),
    test.report ? el("details", { class: "asked-as" }, el("summary", { text: "What the Test reported" }),
      el("p", { text: test.report })) : null];
}

function renderSetup(data) {
  const box = $("#setup");
  if (state.setupOpen === null) state.setupOpen = !(data.ready || (data.direct && data.direct.ready));
  const direct = data.direct || { signed_in: false, sign_in_detail: "", test: { status: "not_yet", detail: "" } };
  box.hidden = !state.setupOpen;
  // Setup open is a mode of its own: the steps at the top, the errand cards put away.
  document.querySelector("main").classList.toggle("setting-up", state.setupOpen);
  $("#setupToggle").setAttribute("aria-expanded", String(state.setupOpen));
  $("#setupToggle").textContent = state.setupOpen ? "Hide setup" : "Setup";
  // One row per step, once, numbered in the order shown: Claude Code's
  // sign-in (step 1) is both ways', so it stands above them; each way has
  // its own Test.
  const stepRow = (step, buttons, detail) => {
    const extra = STEP_ACTIONS[step.n] || { how: "", buttons: [] };
    const done = step.status === "done";
    return el("li", { class: `step${done ? " is-step-done" : ""}`, id: step.n ? `step${step.n}` : null },
      el("span", { class: "num", "aria-hidden": "true", text: done ? "✓" : String(step.n || "•") }),
      el("div", { class: "body" },
        el("div", { class: "title" }, step.n ? `${step.n}. ${step.title}` : step.title,
          el("span", { class: `badge is-${step.status}`, text: STEP_WORDS[step.status] || step.status })),
        detail || el("p", { text: step.detail }),
        done || !extra.how ? null : el("p", { class: "how", text: extra.how }),
        el("div", { class: "actions" }, (buttons || extra.buttons).map(([label, kind, page, ghost]) => el("button", {
          type: "button", class: ghost || done ? "ghost" : "", onclick: () => stepAction(kind, page),
        }, label)))));
  };
  const steps = data.setup || [];
  // Every step done: a line that says so and when it was last tested, with
  // the steps folded. A Test started from there keeps the line while it
  // runs; a step that is not done opens the steps, as before.
  const directOk = ["done", "optional"].includes(direct.test.status);
  const allDone = steps.length > 0 && steps.every((s) => s.status === "done") && directOk;
  const testing = steps.some((s) => s.status === "running") || direct.test.status === "running";
  if (allDone) state.wasSet = true;
  else if (!testing) state.wasSet = false;
  const settled = allDone || (testing && state.wasSet);
  const tested = Math.max(0, ...steps.map((s) => Number(s.at) || 0), Number(direct.test.at) || 0);
  $("#setupDone").hidden = !settled;
  $("#setupTitle").textContent = settled ? "Setup" : "Set up, once";
  $("#setupDoneText").textContent = testing ? "All set. Testing again now…"
    : `All set${tested ? `, last tested ${ago(tested)}` : ""}.`;
  $("#setupTestAgain").disabled = testing;
  $("#setupTestAgain").textContent = testing ? "Testing…" : "Test again";
  const listOpen = !settled || state.stepsOpen;
  $("#setupList").hidden = !listOpen;
  $("#setupListToggle").setAttribute("aria-expanded", String(listOpen));
  $("#setupListToggle").textContent = listOpen ? "Hide the steps" : "Show the steps";
  $("#sharedSteps").replaceChildren(...steps.filter((s) => s.n === 1).map((s) => stepRow(s)));
  $("#directSteps").replaceChildren(stepRow({ title: "Test", ...direct.test },
    [["Test like a person", "test-direct", null, direct.test.status !== "not_yet"]], testDetail(direct.test)));
  $("#steps").replaceChildren(...steps.filter((s) => s.n !== 1).map((s) => stepRow(s, null,
    s.n === 5 ? testDetail(s) : null)));
}

// ------------------------------------------------------------ errand ---
async function errandAction(kind, id, body, said) {
  if (state.sending) return;
  state.sending = true;
  try {
    await api(`api/tasks/${encodeURIComponent(id)}/${kind}`, body || {});
    toast(said || (kind === "stop" ? "Stopping the errand." : "Carrying on."));
    if (kind === "answer") delete state.drafts[id];
    if (kind === "follow_up") delete state.drafts[`fu-${id}`];
  } catch (err) {
    toast(err.message);
  } finally {
    state.sending = false;
  }
  refresh();
}

function showStep(n) {
  state.setupOpen = true;
  state.stepsOpen = true;
  refresh();
  setTimeout(() => $(`#step${n}`)?.scrollIntoView({ behavior: "smooth" }), 50);
}

function showScreen() {
  const card = $("#screenCard");
  card.open = true;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
}

const IN_BROWSER = {
  sign_in: "Sign in", captcha: "Prove it's a person", verification: "Enter the code",
  dialog: "Close the dialog", extension: "The Claude extension is asking",
};

// A paused errand, drawn with the controls its question takes. An old
// errand with no question is treated as kind "other".
function questionBox(task) {
  const q = task.question || { kind: "other", text: task.needs_you || "", options: [] };
  const kind = q.kind || "other";
  const id = task.id;
  const kids = [];
  const browserPick = Array.isArray(q.browsers) && q.browsers.length;
  const words = kind === "choice" || kind === "confirm" || kind === "other";
  const inBrowser = kind in IN_BROWSER;
  kids.push(el("strong", { text: browserPick ? "Which browser?" : inBrowser ? `${IN_BROWSER[kind]} in the live browser below`
    : kind === "other" ? "It needs you" : "It's asking you" }));
  kids.push(el("p", { class: "question-text", text: q.text || "Look at the live browser below." }));
  if (q.money) kids.push(el("p", { class: "money-note", text: "Your answer changes what is spent. Nothing is bought until you approve the finished cart." }));
  if (kind === "extension") kids.push(el("p", { text: "To stop it asking on every errand, see setup step 4." }));
  else if (inBrowser) kids.push(el("p", { text: "Do it in the live browser below, then press I've done it, carry on." }));
  const options = browserPick ? q.browsers.map((b) => b.label) : (q.options || []);
  if (options.length) {
    kids.push(el("div", { class: "options", role: "group", "aria-label": "Answers" },
      options.map((label) => el("button", { type: "button", class: "option",
        onclick: () => errandAction("answer", id, { answer: label }, `Answered: ${label}`) }, label))));
  }
  if (words && !browserPick) {
    const boxId = `answer-${id}`;
    const area = el("textarea", { id: boxId, rows: "2", maxlength: "500",
      placeholder: kind === "other" ? "Tell it what to do" : "Or tell it what to do instead",
      oninput: (e) => { state.drafts[id] = e.target.value; } });
    area.value = state.drafts[id] || "";
    const send = () => {
      const text = (state.drafts[id] || "").trim();
      if (!text) { toast("Type what it should do first."); return; }
      errandAction("answer", id, { answer: text }, "Sent. It carries on with your answer.");
    };
    area.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
    kids.push(el("label", { class: "answer-label", for: boxId, text: options.length ? "or tell it what to do" : "Your answer" }),
      el("div", { class: "answer-row" }, area, el("button", { type: "button", onclick: send }, "Send")));
  }
  const row = [];
  if (kind === "captcha" && task.human_check) row.push(el("button", { type: "button",
    onclick: () => errandAction("human-yes", id, {}, "Clicked it. Carrying on.") }, "Yes, I'm here: click it"));
  if (inBrowser || kind === "other") row.push(el("button", { type: "button", class: inBrowser && !task.human_check ? "" : "ghost",
    onclick: () => errandAction("answer", id, { carry_on: true }, "Carrying on.") }, "I've done it, carry on"));
  if (inBrowser) row.push(el("button", { type: "button", class: "ghost",
    onclick: showScreen }, "Go to the live browser"));
  if (kind === "extension") row.push(el("button", { type: "button", class: "ghost", onclick: () => showStep(4) }, "Show setup step 4"));
  row.push(el("button", { type: "button", class: "ghost danger-ink", onclick: () => errandAction("stop", id) }, "Stop this errand"));
  kids.push(el("div", { class: "actions" }, row));
  return el("div", { class: "callout warn question", "data-kind": kind }, kids);
}

function boughtFrom(cartId) {
  return (state.data?.history || []).find((t) => t.approved_from === cartId);
}

// The finished cart's own choice, the same one brAIn offers: Buy this (a
// second press restates the total) or Don't buy.
function cartChoice(task) {
  const cart = task.cart;
  const cur = cart.currency || "";
  const bought = boughtFrom(task.id);
  if (bought) return el("div", { class: "callout good" }, el("p", { text: `Approved: errand ${bought.id} is placing this order (${STATE_WORDS[bought.state] || bought.state}).` }));
  if (task.declined) return el("div", { class: "callout" }, el("p", { text: "You said don't buy this cart. It will not be bought; ask for a new cart if you change your mind." }));
  if (task.browser_own === false) return el("div", { class: "callout warn" }, el("p", { text: `This cart was built in ${task.browser_label || "a Chrome on another computer"}. BRUH Browser buys only in its own Chrome, so it cannot be bought from here.` }));
  const windowMin = state.data?.approval_window_minutes || 30;
  const age = Date.now() / 1000 - (task.finished_at || 0);
  if (age > windowMin * 60) return el("div", { class: "callout" }, el("p", { text: `This cart is more than ${windowMin} minutes old, and prices and stock move. Ask brAIn for the cart again to buy it.` }));
  if (cart.total === null || cart.total === undefined) return null;
  const total = money(cart.total, cur);
  const armed = state.confirmBuy === task.id;
  const buy = el("button", { type: "button", class: armed ? "buy armed" : "buy",
    onclick: () => {
      if (!armed) {
        state.confirmBuy = task.id;
        clearTimeout(cartChoice.timer);
        cartChoice.timer = setTimeout(() => { state.confirmBuy = null; redraw(); }, 10000);
        redraw();
        return;
      }
      state.confirmBuy = null;
      errandAction("buy", task.id, { total: cart.total }, "Approved. A second errand re-reads the checkout and places the order.");
    } }, armed ? `Buy for ${total}?` : "Buy this");
  return el("div", { class: "callout good buybox" },
    el("p", { text: armed ? `Press again to buy this cart for ${total}. The order is placed only if the checkout still shows these items and this total.`
      : "Nothing has been bought. Buy it here, or tell brAIn; either way the order is placed only if the checkout still matches this cart." }),
    el("div", { class: "actions" }, buy,
      armed ? el("button", { type: "button", class: "ghost", onclick: () => {
        state.confirmBuy = null;
        redraw();
      } }, "Not now")
        : el("button", { type: "button", class: "ghost", onclick: () => {
          state.confirmBuy = null;
          errandAction("decline", task.id, {}, "Declined. This cart will not be bought.");
        } }, "Don't buy")));
}

// How old a cart's prices are, when that matters: an errand that failed or
// was stopped, or one finished long ago (`STALE_S`). Read from when the
// errand ended, which is when it last saw them.
function priceAge(task) {
  if (!task) return "";
  const ended = task.finished_at || task.created_at || 0;
  const now = state.data?.now || Date.now() / 1000;
  const unfinished = task.state === "failed" || task.state === "stopped";
  return ended && (unfinished || now - ended > STALE_S) ? `seen ${ago(ended)}` : "";
}

// Whether the last day a cart's delivery or pickup promise names (its typed
// `delivery_date`) is over, in this device's calendar.
function deliveryPassed(cart) {
  const now = new Date((state.data?.now || Date.now() / 1000) * 1000);
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return Boolean(cart.delivery_date && cart.delivery_date < today);
}

// The promise without its own closing "not confirmed at checkout", for a
// card that says so itself. Only that clause at the very end, in brackets or
// after a comma, semicolon, colon, dash or full stop; all other words stay.
function withoutUnconfirmed(words) {
  return words.replace(/\s*(?:\(not confirmed at checkout\.?\)|(?:[,;:.–—]|\s-)\s*not confirmed at checkout)\.?\s*$/i, "") || words;
}

// The delivery or pickup promise. An offer whose days are over is left out:
// nobody can take it. A purchase keeps its own, greyed, with what passed
// said from how many days the add-on read in the words
// (`delivery_dates_named`), else the day itself. `seen` is how old it is,
// where nothing beside it says so; `said` when the card itself says that
// nothing was confirmed at checkout.
function deliveryLine(cart, task, seen, said) {
  if (!cart.delivery) return null;
  const when = seen ? `, ${seen}` : "";
  if (deliveryPassed(cart)) {
    if (!task || !task.purchase) return null;
    const words = /[.!?…]$/.test(cart.delivery) ? cart.delivery : `${cart.delivery}.`;
    return el("p", { class: "muted", text: `Delivery it was offered${when}: ${words} ${passedDays(cart)}` });
  }
  return el("p", { text: `Delivery${when}: ${said ? withoutUnconfirmed(cart.delivery) : cart.delivery}` });
}

function passedDays(cart) {
  const named = cart.delivery_dates_named;
  if (named > 1) return "The dates have passed.";
  if (named === 1) return "That day has passed.";
  const [y, m, d] = cart.delivery_date.split("-").map(Number);
  const day = new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  return `Its last day, ${day}, has passed.`;
}

// The page an errand saw an item on, or null. Only an http(s) address is one.
function itemPage(it) {
  try {
    const u = typeof it.url === "string" ? new URL(it.url) : null;
    return u && (u.protocol === "https:" || u.protocol === "http:") && u.hostname ? u : null;
  } catch { return null; }
}

// An item's name, as a link to its page in a new tab. The address came from
// a web page, so the site it opens is always named beside it, whole. Among
// items that have one, an item without says so (`pagesLine` says it once
// when none has). `count` is the quantity, where no column holds it.
function itemName(it, items, count = "") {
  const page = itemPage(it);
  if (page) {
    return el("span", { class: "item" },
      el("a", { class: "item-link", href: page.href, target: "_blank", rel: "noopener noreferrer",
        referrerpolicy: "no-referrer", text: it.name }), count,
      el("span", { class: "item-site muted", text: `Opens ${page.host.replace(/^www\./, "")}` }));
  }
  return items.some(itemPage) ? el("span", { class: "item" }, el("span", { text: `${it.name}${count}` }),
    el("span", { class: "item-site muted", text: "Its page was not recorded" })) : `${it.name}${count}`;
}

function pagesLine(items) {
  if (items.some(itemPage)) return null;
  return el("p", { class: "muted", text: items.length === 1
    ? "This errand did not record the item's page, so there is no link to open."
    : "This errand did not record the items' pages, so there are no links to open." });
}

// What an errand looked up and never put in a cart: names and prices, with
// no quantity, total or checkout to speak of.
function foundTable(found, task) {
  const seen = priceAge(task);
  const one = found.items.length === 1;
  return el("div", {},
    el("p", { text: `Found${found.store ? ` at ${found.store}` : ""}${seen ? `, ${one ? "price" : "prices"} ${seen}` : ""}:` }),
    el("table", { class: "cart" },
      el("thead", {}, el("tr", {}, el("th", { text: "Item" }), el("th", { class: "n", text: "Price" }))),
      el("tbody", {}, found.items.map((it) => el("tr", {}, el("td", {}, itemName(it, found.items)),
        el("td", { class: "n", text: it.price === null || it.price === undefined ? "No price seen" : money(it.price, found.currency || "") }))))),
    pagesLine(found.items));
}

// Whether the items are in the store's cart is read from the cart itself:
// only a cart read back from the store's cart page is called in the cart.
function cartTable(cart, task) {
  if (!cart || !cart.items || !cart.items.length) return null;
  if (task && !task.cart && task.not_buyable === "only_found") return foundTable(cart, task);
  const cur = cart.currency || "";
  const finished = task && task.state === "done";
  const where = task && task.found_cart === cart ? null
    : cart.on_review_page ? (finished ? "In the cart: read back from the store's cart page."
      : "In the cart when it last checked the store's cart page; it stopped before checking again.")
      : "Found, not confirmed in the cart: it did not read these back from the store's cart page.";
  // An errand that failed or was stopped never reached a checkout it
  // finished reading, so its total and delivery are what it last saw, not
  // confirmed ones.
  const unfinished = task && (task.state === "failed" || task.state === "stopped");
  const seen = priceAge(task);
  const note = [seen, unfinished ? "not confirmed at checkout" : ""].filter(Boolean).join(", ");
  const total = cart.total === null || cart.total === undefined
    ? el("td", { class: "n unconfirmed", colspan: "2", text: seen ? `Not confirmed at checkout; prices ${seen}` : "Not confirmed at checkout" })
    : el("td", { class: note ? "n unconfirmed" : "n", colspan: "2",
      text: note ? `${money(cart.total, cur)}, ${note}` : money(cart.total, cur) });
  const rows = cart.items.map((it) => el("tr", {},
    el("td", {}, itemName(it, cart.items)), el("td", { class: "n", text: `× ${it.quantity}` }),
    el("td", { class: "n", text: money(it.price, cur) })));
  const fees = (cart.fees || []).map((f) => el("tr", {},
    el("td", { text: f.name }), el("td", {}), el("td", { class: "n", text: money(f.amount, cur) })));
  return el("div", {},
    cart.store ? el("p", { class: "muted", text: `At ${cart.store}` }) : null,
    where ? el("p", { text: where }) : null,
    deliveryLine(cart, task, seen, unfinished || cart.total === null || cart.total === undefined),
    el("table", { class: "cart" },
      el("thead", {}, el("tr", {}, el("th", { text: "Item" }), el("th", { class: "n", text: "Qty" }),
        el("th", { class: "n", text: "Price" }))),
      el("tbody", {}, rows, fees),
      el("tfoot", {}, el("tr", {}, el("td", { text: "Total" }), total))),
    pagesLine(cart.items),
    (cart.substitutions || []).length ? el("p", { text: `Substituted: ${cart.substitutions.join("; ")}` }) : null,
    (cart.left_out || []).length ? el("p", { text: `Left out: ${cart.left_out.join("; ")}` }) : null);
}

// Every step the errand took, newest last. It is open while the errand
// works and stays where the person scrolled it.
function activityBox(task, live) {
  const rows = task.activity || [];
  if (!rows.length) return null;
  const id = task.id;
  const open = id in state.logOpen ? state.logOpen[id] : live;
  const list = el("ol", { class: "log", id: `log-${id}`, tabindex: "0", "aria-label": "Steps, oldest first" },
    rows.map((r) => el("li", { class: `log-${r.kind || "step"}` },
      el("time", { text: clock(r.at) }),
      el("span", { text: `${r.kind === "says" ? "“" : ""}${r.text}${r.kind === "says" ? "”" : ""}${r.times > 1 ? ` (× ${r.times})` : ""}` }))));
  list.addEventListener("scroll", () => {
    state.logFree[id] = list.scrollHeight - list.scrollTop - list.clientHeight > 24 ? list.scrollTop : null;
  });
  const box = el("details", { class: "logbox", open },
    el("summary", {}, el("span", { text: "What it did" }),
      el("span", { class: "count", text: `${rows.length} line${rows.length === 1 ? "" : "s"}` })),
    list);
  box.addEventListener("toggle", () => { state.logOpen[id] = box.open; if (box.open) placeLog(id); });
  return box;
}

function placeLog(id) {
  const list = document.getElementById(`log-${id}`);
  if (!list) return;
  const free = state.logFree[id];
  list.scrollTop = free === null || free === undefined ? list.scrollHeight : free;
}

// What a finished errand offers next: more of it, or the same again. The tab
// is still open only with the extension: the browser of an errand driven like
// a person is deleted when it ends.
function afterBox(task) {
  if (ACTIVE.includes(task.state) || task.kind !== "errand" || task.purchase) return null;
  const id = task.id;
  const kids = [];
  const direct = task.control === "direct";
  if (task.can_follow_up && !boughtFrom(id)) {
    const key = `fu-${id}`;
    const area = el("textarea", { id: key, rows: "1", maxlength: "2000",
      placeholder: "For example: also add bananas",
      oninput: (e) => { state.drafts[key] = e.target.value; } });
    area.value = state.drafts[key] || "";
    const send = () => {
      const text = (state.drafts[key] || "").trim();
      if (!text) { toast("Type what it should do next first."); return; }
      errandAction("follow_up", id, { words: text },
        direct ? "Sent. It carries on from what it knows." : "Sent. It carries on in the same tab.");
    };
    area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } });
    kids.push(el("label", { class: "answer-label", for: key, text: direct ? "Follow up" : "Follow up in the same tab" }),
      el("div", { class: "answer-row" }, area, el("button", { type: "button", onclick: send }, "Send")));
  }
  kids.push(el("div", { class: "actions" },
    el("button", { type: "button", class: "ghost", onclick: () => startErrand(false, task.prompt, task.history === true, task.control) }, "Run it again"),
    el("button", { type: "button", class: "ghost", onclick: () => {
      if (state.setupOpen) { state.setupOpen = false; renderSetup(state.data); }
      $("#composeText").focus(); $("#compose").scrollIntoView({ behavior: "smooth", block: "start" });
    } }, "New errand")));
  return el("div", { class: "after" }, kids);
}

// Why an errand did not finish and what to do about it, from its typed
// ending: a usage limit still to reset with when it does, in this device's
// time; a setup failure in the add-on's own sentence naming the step to redo;
// anything else in `ended_reason`, the add-on's sentence for its `failure`
// code (which also says when a limit has reset since). Never the model's report
// or the CLI's raw words (`details` says whether those are worth a fold).
function endingWhy(task, now) {
  // A purchase that may have pressed the order button says so, never "run it again".
  if (task.purchase && task.ended_reason) return task.ended_reason;
  const at = Number(task.limit_resets_at) || 0;
  if (task.failure === "usage_limit" && at > now) {
    const day = new Date(at * 1000).toDateString() !== new Date(now * 1000).toDateString();
    const when = new Date(at * 1000).toLocaleString([], day ? { weekday: "long", hour: "numeric", minute: "2-digit" }
      : { hour: "numeric", minute: "2-digit" });
    return `The Claude plan was at its usage limit when it ran, so it stopped partway. It can be run again after ${when}, when the limit resets.`;
  }
  if (task.failure === "setup" && task.setup_step && task.error) return task.error;
  return task.ended_reason || (task.state === "stopped" ? "It was stopped." : "It could not finish.");
}

// The recorded words behind a failure, folded under its reason when they
// add to it: the CLI's or the browser's own message. Not for a usage limit
// or setup (the reason is already their sentence), a restart (the same
// sentence), or a reported failure (its report is shown whole below).
const DETAILED = ["timed_out", "no_start", "no_answer", "run_error", "crash", "not_ready", "own_chrome", "failed"];
function details(task) {
  const words = String(task.error || "").trim();
  if (task.state !== "failed" || !words || words === task.ended_reason) return null;
  // The model's own report, copied into `error`, is already shown whole.
  if (String(task.answer || "").includes(words)) return null;
  if (!DETAILED.includes(task.failure || "failed")) return null;
  return el("details", { class: "asked-as" }, el("summary", { text: "Details" }), el("p", { text: words }));
}

// An errand that did not finish: why and what to do, and once a usage limit
// has reset, a way to go on.
function endingBox(task, now) {
  const limit = task.failure === "usage_limit" && task.state === "failed";
  const reset = limit && Number(task.limit_resets_at) && now >= Number(task.limit_resets_at);
  const step = task.setup_step;
  const buttons = [];
  if (reset && task.can_follow_up && !boughtFrom(task.id)) buttons.push(el("button", { type: "button",
    onclick: () => errandAction("follow_up", task.id, { words: "Carry on where you stopped." },
      task.control === "direct" ? "Carrying on from what it knows." : "Carrying on in the same tab.") }, "Carry on now"));
  if (step) buttons.push(el("button", { type: "button", class: "ghost",
    onclick: () => showStep(step) }, `Show setup step ${step}`));
  const tone = limit ? (reset ? "callout" : "callout warn") : task.state === "stopped" ? "callout warn" : "callout bad";
  return el("div", { class: tone }, el("p", { text: endingWhy(task, now) }), details(task),
    buttons.length ? el("div", { class: "actions" }, buttons) : null);
}

// What the page calls an errand: the whole request (`asked`), so what Try
// again would send is read without opening anything. The stored `title` is
// cut to what brAIn's sensor takes; here it names a purchase, the Test, and
// a request too long to stand on a card, whose words are then in the fold
// under it (`askedFold`).
const ASKED_SHOWN = 300;
function nameOf(task) {
  return task.asked && task.asked.length <= ASKED_SHOWN ? task.asked : task.title || task.prompt;
}

// The words as asked, folded, when the name does not hold them. An open fold
// stays open when the page draws itself again.
function askedFold(task) {
  const name = nameOf(task);
  if (!task.prompt || name === task.asked || name === task.prompt) return null;
  const box = el("details", { class: "asked-as", open: state.askedOpen[task.id] === true },
    el("summary", { text: "As it was asked" }), el("p", { text: task.prompt }));
  box.addEventListener("toggle", () => { state.askedOpen[task.id] = box.open; });
  return box;
}

// The errand in full. `named` when the row it opened from already shows its name.
function errandNodes(task, named) {
  const live = task.state === "running" || task.state === "queued";
  const now = state.data?.now || Date.now() / 1000;
  const facts = [
    task.kind === "test" ? "Setup test" : task.purchase ? "Purchase (approved)" : task.history ? "Reads order history" : "Cart only, no purchase",
    askedWhere(task.source), WAYS[task.control] || "",
    task.browser_label ? `in ${task.browser_label}` : null,
    ago(task.created_at),
    task.state === "running" && task.run_started_at ? `working for ${lasted(now - task.run_started_at)}` : null,
    task.state === "queued" && task.queue_position ? `${task.queue_position} ahead of it` : null,
    task.steps ? `${task.steps} steps` : null,
  ];
  const kids = [
    named ? null : el("p", { class: "errand-prompt", text: nameOf(task) }),
    askedFold(task),
    (task.follow_ups || []).length ? el("ul", { class: "followups" }, task.follow_ups.map((f) =>
      el("li", { text: `Then: ${f.words}` }))) : null,
    el("div", { class: "meta" }, facts.filter(Boolean).map((text) => el("span", { text }))),
  ];
  if (live) kids.push(el("p", { class: "progress" }, el("span", { class: "spinner", "aria-hidden": "true" }),
    el("span", { text: task.progress || "Working" })));
  if (task.state === "needs_you") kids.push(questionBox(task));
  if (task.state === "failed" || (task.state === "stopped" && (task.ended_reason || task.error))) {
    kids.push(endingBox(task, now));
  }
  if (task.order_placed) kids.push(el("div", { class: "callout good" },
    el("strong", { text: `Order placed${task.order_number ? ` (${task.order_number})` : ""}` })));
  if (task.purchase && task.state === "done" && !task.order_placed && task.summary) {
    kids.push(el("div", { class: "callout warn" }, el("p", { text: task.summary })));
  }
  if (task.answer && !live) kids.push(el("p", { class: "report", text: task.answer }));
  const cart = live ? null : cartTable(task.cart || task.found_cart, task);
  if (cart) kids.push(cart);
  if (cart && task.cart && !task.purchase && task.state === "done") kids.push(cartChoice(task));
  // A cart BRUH Browser cannot buy is findings only: no Buy this, and the
  // page says who buys, unless it was only a search (the same reason brAIn and the approval check read).
  if (cart && !task.cart && task.found_cart && !live && task.not_buyable !== "only_found") kids.push(el("div", { class: "callout warn" },
    el("p", { text: `Nothing was bought, and BRUH Browser cannot buy this: ${task.not_buyable_reason || "it was not signed in"}. Buying it is up to you, or sign in to the shop and run the errand again.` })));
  kids.push(activityBox(task, live || task.state === "needs_you"));
  if (live) kids.push(el("div", { class: "actions" },
    el("button", { type: "button", class: "danger", disabled: task.progress === "Stopping…",
      onclick: () => errandAction("stop", task.id) }, task.progress === "Stopping…" ? "Stopping…" : task.state === "queued" ? "Cancel this errand" : "Stop this errand"),
    el("button", { type: "button", class: "ghost", onclick: showScreen }, "Watch it in the live browser")));
  kids.push(afterBox(task));
  return kids.filter(Boolean);
}

// Redraw `body` and keep the person's place: the box they are typing in,
// and where they scrolled the steps.
function fill(body, kids, ids) {
  const active = document.activeElement;
  const keep = active && active.id && body.contains(active) ? [active.id, active.selectionStart, active.selectionEnd] : null;
  body.replaceChildren(...kids);
  for (const id of ids) placeLog(id);
  if (keep) {
    const again = document.getElementById(keep[0]);
    if (again) { again.focus(); try { again.setSelectionRange(keep[1], keep[2]); } catch (_) { /* not a text box */ } }
  }
}

const ERRAND_TITLES = { running: "Working on it now", queued: "Waiting to start", needs_you: "Waiting for you" };
// A finished errand older than this is not the page's main card: it is one
// line with its ending and age, and opens on a tap.
const STALE_S = 12 * 3600;

// What a folded old errand that did not finish says under its row: why, in
// one plain line (the add-on's own sentence, never the model's report), the
// part of a cart it had found, and a way to go again. Try again is a new
// errand through the same route and gates as New errand: it builds a cart at
// most, and a purchase or the setup Test is never offered it.
// The part of a cart a folded errand had found before it stopped, readable
// without opening it: each item's name and price as the errand recorded
// them (the first few, then how many more), a delivery offer still open, and
// that none of it was confirmed at checkout. An ordinary errand never buys,
// so nothing was.
const PARTIAL_SHOWN = 3;
function partialCart(cart, task) {
  const items = cart.items;
  const cur = cart.currency || "";
  const shown = items.length > PARTIAL_SHOWN + 1 ? items.slice(0, PARTIAL_SHOWN) : items;
  const rows = shown.map((it) => el("li", {},
    el("span", { class: "what" }, itemName(it, items, it.quantity > 1 ? ` × ${it.quantity}` : "")),
    el("span", { class: "n", text: it.price === null || it.price === undefined ? "No price seen" : money(it.price, cur) })));
  const more = items.length - shown.length;
  if (more) rows.push(el("li", { class: "muted" }, el("span", { text: `+${more} more` })));
  const n = items.length;
  const what = cart.delivery && !deliveryPassed(cart) ? `${n === 1 ? "The price" : "Prices"} and delivery were` : n === 1 ? "Price" : "Prices";
  return el("div", { class: "stale-found" },
    el("p", { text: `Before it stopped it had found ${n === 1 ? "this" : `these ${n} items`}${cart.store ? ` at ${cart.store}` : ""}:` }),
    el("ul", { class: "partial" }, rows),
    pagesLine(items),
    deliveryLine(cart, task, "", true),
    el("p", { class: "muted", text: `${what} ${priceAge(task)}, not confirmed at checkout. Nothing was bought.` }));
}

function staleEnding(task) {
  if (task.state !== "failed" && task.state !== "stopped") return [];
  const now = state.data?.now || Date.now() / 1000;
  const why = endingWhy(task, now);
  // What became of the cart is said only where it is known: an ordinary
  // errand never buys, so its partial cart was not bought; a purchase's
  // `ended_reason` says to check the shop; the Test has no cart.
  const ordinary = task.kind === "errand" && !task.purchase;
  const cart = task.cart || task.found_cart;
  const n = cart && Array.isArray(cart.items) ? cart.items.length : 0;
  const partial = ordinary && n && task.order_placed !== true ? partialCart(cart, task) : null;
  const buttons = [];
  if (ordinary) buttons.push(el("button", { type: "button",
    onclick: () => startErrand(false, task.prompt, task.history === true, task.control) }, "Try again"));
  if (ordinary && task.can_follow_up) buttons.push(el("button", { type: "button", class: "ghost",
    onclick: () => { state.oldOpen = task.id; renderErrand(state.data?.current);
      setTimeout(() => document.getElementById(`fu-${task.id}`)?.focus(), 50); } }, "Follow up"));
  if (task.setup_step) buttons.push(el("button", { type: "button", class: "ghost",
    onclick: () => showStep(task.setup_step) }, `Show setup step ${task.setup_step}`));
  return [el("p", { class: "stale-why", text: why }), partial,
    buttons.length ? el("div", { class: "actions" }, buttons) : null].filter(Boolean);
}

function renderErrand(task) {
  const body = $("#errandBody");
  const badge = $("#errandState");
  $("#errandTitle").textContent = task ? ERRAND_TITLES[task.state] || "Last errand" : "Errand";
  if (!task) {
    badge.hidden = true;
    body.replaceChildren(el("p", { class: "muted",
      text: "No errands yet. Type one above or ask brAIn, for example: “add my usual Walmart order plus oat milk to the cart”." }));
    return;
  }
  const now = state.data?.now || Date.now() / 1000;
  const ended = task.finished_at || task.created_at || 0;
  const stale = !ACTIVE.includes(task.state) && ended && now - ended > STALE_S;
  $("#errand").classList.toggle("is-stale", Boolean(stale));
  if (stale) {
    const open = state.oldOpen === task.id;
    const asked = open ? "" : askedWhere(task.source);   // opened, the facts say it
    const row = el("button", { type: "button", class: "rowbtn", "aria-expanded": String(open),
      onclick: () => { state.oldOpen = open ? null : task.id; renderErrand(state.data?.current); } },
    el("span", { class: "how-ended" },
      el("span", { class: `badge is-${task.state}`, text: `${STATE_WORDS[task.state] || task.state} ${ago(ended)}` }),
      asked ? el("span", { class: "asked-where", text: asked }) : null),
    el("span", { class: "what" }, el("span", { text: nameOf(task) })));
    badge.hidden = true;
    if (!open) {
      const fold = task.asked ? askedFold(task) : null;
      body.replaceChildren(...[row, fold, ...staleEnding(task)].filter(Boolean));
      return;
    }
    fill(body, [row, el("div", { class: "detail" }, errandNodes(task, true))], [task.id]);
    return;
  }
  badge.hidden = false;
  badge.className = `badge is-${task.state}`;
  badge.textContent = STATE_WORDS[task.state] || task.state;
  fill(body, errandNodes(task), [task.id]);
}

// ----------------------------------------------------------- compose ---
// Start an errand from the page. One runs at a time: a second one waits,
// or takes the place of what is there.
async function startErrand(replace, words, history, control) {
  if (state.sending) return;
  const box = $("#composeText");
  const typed = words === undefined;
  const text = (typed ? box.value : words).trim();
  if (!text) { toast("Type what it should do first."); box.focus(); return; }
  const cur = state.data && state.data.current;
  const busy = cur && (cur.state === "running" || cur.state === "queued");
  state.sending = true;
  try {
    await api("api/tasks", { prompt: text, replace: replace === true,
      control: WAYS[control] ? control : chosenControl(state.data),
      history: typed ? $("#composeHistory").checked : history === true });
    if (typed) { box.value = ""; $("#composeHistory").checked = false; sizeCompose(); }
    toast(replace ? "Stopped what was there. Yours is next." : busy ? "Added. It starts when the current errand ends." : "Started.");
    $("#errand").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    toast(err.message);
  } finally {
    state.sending = false;
  }
  refresh();
}

// Which way the next errand drives the browser: what was last picked here,
// else the add-on's default.
function chosenControl(data) {
  let kept = "";
  try { kept = localStorage.getItem("bruh-browser-control") || ""; } catch (_) { /* no storage */ }
  return WAYS[kept] ? kept : (data && WAYS[data.default_control] ? data.default_control : "direct");
}

function sizeCompose() {
  const box = $("#composeText");
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight + 2, 200)}px`;
  renderCompose(state.data);
}

function renderCompose(data) {
  if (!data) return;
  const cur = data.current;
  const busy = cur && (cur.state === "running" || cur.state === "queued");
  const taken = cur && ACTIVE.includes(cur.state);
  const waiting = (data.waiting || []).length;
  const typing = $("#composeText").value.trim() !== "" || document.activeElement === $("#composeText");
  $("#composeHint").textContent = busy ? "One runs at a time; yours waits its turn" : "";
  $("#composeStart").textContent = busy ? "Add to the line" : "Start";
  $("#composeMore").hidden = !typing;
  $("#composeActions").hidden = !taken;
  const way = chosenControl(data);
  document.querySelectorAll("#composeControl input").forEach((input) => { input.checked = input.value === way; });
  // The extension's way names the first step that is not done, from the
  // same steps Setup draws (nothing is said when all of them are).
  const missing = (data.setup || []).filter((s) => s.status !== "done");
  const extBox = $("#composeExtSetup");
  extBox.hidden = !missing.length;
  if (missing.length) {
    const first = missing[0];
    $("#composeExtSetupText").textContent = `Not set up yet: step ${first.n}, “${first.title}”`
      + `${missing.length > 1 ? `, and ${missing.length - 1} more` : ""}.`;
    $("#composeExtSetupBtn").onclick = () => showStep(first.n);
  }
  const set = way === "direct" ? Boolean(data.direct && data.direct.signed_in) : !missing.length;
  $("#composeNote").textContent = !set
    ? (way === "direct"
      ? "Claude Code is not signed in yet, so an errand will stop and say so. Press Setup at the top."
      : "An errand this way will probably stop at that step. Or choose Like a person.")
    : busy ? `An errand is ${cur.state === "running" ? "running" : "about to start"}${waiting > (cur.state === "queued" ? 1 : 0) ? `, with more waiting (at most ${data.max_waiting || 3})` : ""}. Add yours to the line, or stop the current one and start yours now.`
      : cur && cur.state === "needs_you" ? "The last errand is waiting for you. A new one starts straight away and leaves that one waiting, unless you stop it."
        : "It builds a cart at most. Buying is a separate step that you approve.";
}

// Errands stopped on a question while another one is the current errand:
// each still shows its question and its answers.
function others(data) {
  const cur = data.current;
  return (data.asking || []).filter((t) => !cur || t.id !== cur.id);
}

function renderAsking(data) {
  const rows = others(data);
  $("#asking").hidden = !rows.length;
  $("#askingCount").textContent = rows.length > 1 ? `${rows.length} errands` : "";
  if (!rows.length) { $("#askingBody").replaceChildren(); return; }
  fill($("#askingBody"), rows.map((t) => el("div", { class: "asked" }, errandNodes(t))), rows.map((t) => t.id));
}

function renderWaiting(data) {
  const cur = data.current;
  const rows = (data.waiting || []).filter((t) => !cur || t.id !== cur.id);
  $("#waiting").hidden = !rows.length;
  $("#waitingCount").textContent = `${rows.length} waiting`;
  $("#waitingList").replaceChildren(...rows.map((t, i) => el("li", {},
    el("div", { class: "what" }, el("span", { text: nameOf(t) }), t.asked ? askedFold(t) : null,
      el("span", { class: "sub", text: [i === 0 ? "Next" : `Then, number ${i + 1}`, askedWhere(t.source), t.started_at ? "carries on" : ""].filter(Boolean).join(" · ") })),
    el("button", { type: "button", class: "ghost danger-ink", "aria-label": `Cancel: ${nameOf(t)}`,
      onclick: () => errandAction("stop", t.id, {}, "Taken out of the line.") }, "Cancel"))));
}

// ---------------------------------------------------------- browsers ---
async function browserAction(path, body, said) {
  try {
    await api(path, body);
    if (said) toast(said);
  } catch (err) {
    toast(err.message);
  }
  refresh();
}

async function listBrowsers() {
  toast("Asking Claude which browsers are connected…");
  try {
    const view = await api("api/browsers?refresh=1");
    if (view.busy) toast("An errand is running; the list refreshes when it ends.");
  } catch (err) {
    toast(err.message);
  }
  refresh();
}

function renderBrowsers(view) {
  const box = $("#browsersBody");
  $("#browsersCount").textContent = !view ? "Not available"
    : view.native ? "This app's Chrome only"
      : view.browsers.length ? `${view.browsers.length} connected` : "None connected";
  if (!view) { box.replaceChildren(el("p", { class: "muted", text: "Not available." })); return; }
  const kids = [];
  if (view.native) {
    kids.push(el("p", { text: "This Claude Code reaches only the Chrome in this app, so every errand runs here." }));
  } else if (!view.browsers.length) {
    kids.push(el("p", { class: "muted", text: view.list_error || (view.listed_at ? "No browsers are connected to this Claude account right now." : "Not listed yet.") }));
  } else {
    kids.push(el("ul", { class: "browsers" }, view.browsers.map((b) => el("li", {},
      el("div", { class: "who" },
        el("strong", { text: b.label.charAt(0).toUpperCase() + b.label.slice(1) }),
        el("span", { class: "muted", text: [b.name && b.label !== `Chrome on ${b.name}` ? `named “${b.name}”` : "", b.osPlatform].filter(Boolean).join(" · ") })),
      el("div", { class: "tags" },
        b.own ? el("span", { class: "badge is-done", text: "This app's Chrome" }) : null,
        b.default ? el("span", { class: "badge is-running", text: "Default" }) : null),
      el("div", { class: "actions" },
        b.default ? null : el("button", { type: "button", class: "ghost",
          onclick: () => browserAction("api/browsers/default", { browser: b.own ? "own" : b.deviceId }, `Errands now use ${b.label} unless told otherwise.`) }, "Use by default"),
        view.own_device ? null : el("button", { type: "button", class: "ghost",
          onclick: () => browserAction("api/browsers/own", { browser: b.deviceId }, "Marked as this app's Chrome.") }, "This is the BRUH Browser"))))));
    if (!view.own_device) kids.push(el("p", { class: "note", text: "It is not clear which of these is this app's own Chrome. Press This is the BRUH Browser on the right one; until then an errand stops and asks which to use." }));
  }
  kids.push(el("p", { class: "muted", text: view.default === "own"
    ? "Errands use this app's own Chrome unless you or brAIn pick another. Another computer's Chrome keeps asking its person before it acts, and nothing is ever bought there."
    : `Errands use ${view.default_label || "another browser"} unless told otherwise. Nothing is ever bought there; purchases happen only in this app's own Chrome.` }));
  kids.push(el("div", { class: "actions" }, el("button", { type: "button", class: "ghost", onclick: listBrowsers }, "Check again"),
    view.default === "own" ? null : el("button", { type: "button", class: "ghost",
      onclick: () => browserAction("api/browsers/default", { browser: "own" }, "Errands use this app's Chrome again.") }, "Use this app's Chrome by default")));
  box.replaceChildren(...kids);
}

// -------------------------------------------------------- profiles ---
// What an order-history errand read off a store's own site, kept in this
// add-on: items, brands and things to avoid, each removable, and a store's
// profile can be cleared. Everything in it came from a web page (textContent).
async function profileAction(path, body, said) {
  try { await api(path, body); if (said) toast(said); } catch (err) { toast(err.message); }
  state.clearing = null;
  refresh();
}

function profileItemRow(p, kind, key, label, sub) {
  return el("li", {},
    el("div", { class: "what" }, el("span", { text: label }), sub ? el("span", { class: "sub", text: sub }) : null),
    el("button", { type: "button", class: "ghost", "aria-label": `Remove ${label}`,
      onclick: () => profileAction("api/profiles/remove", { profile: p.id, kind, key },
        "Removed. A later order-history errand will not add it back.") }, "Remove"));
}

function renderProfiles(rows) {
  const box = $("#profilesBody");
  $("#profilesCount").textContent = rows.length ? `${rows.length} store${rows.length === 1 ? "" : "s"}` : "None yet";
  if (!rows.length) {
    box.replaceChildren(el("p", { class: "muted",
      text: "None yet. Ask brAIn to look at your old orders at a store, for example “look at my old Walmart orders and learn what I usually buy”. What it reads is kept here, on this add-on only, and used the next time you ask for your usual order. It never lets an errand buy anything." }));
    return;
  }
  box.replaceChildren(...rows.map((p) => {
    const armed = state.clearing === p.id;
    const kids = [el("h3", { text: p.store }),
      el("p", { class: "cap", text: `${p.items.length} item${p.items.length === 1 ? "" : "s"} · updated ${ago(p.updated_at)}` })];
    if (p.items.length) kids.push(el("ul", {}, p.items.map((it) => profileItemRow(p, "item", it.key, it.name,
      [it.variant, it.quantity ? `usually ${it.quantity}` : "", it.every ? (typeof it.every === "number" ? `about every ${it.every} days` : it.every) : "", it.last_bought ? `last bought ${it.last_bought}` : ""]
        .filter(Boolean).join(" · ")))));
    for (const [kind, title, list] of [["brand", "Brands you prefer", p.brands], ["avoid", "Things to avoid", p.avoid]]) {
      if (list.length) kids.push(el("div", { class: "group" }, el("strong", { text: title }),
        el("ul", {}, list.map((w) => profileItemRow(p, kind, w, w, ""))))); 
    }
    kids.push(el("div", { class: "actions" }, el("button", { type: "button", class: armed ? "danger" : "ghost danger-ink",
      onclick: () => {
        if (!armed) { state.clearing = p.id; renderProfiles(state.data.profiles || []); return; }
        profileAction("api/profiles/clear", { profile: p.id }, `Cleared the ${p.store} profile.`);
      } }, armed ? `Clear ${p.store}? Press again` : "Clear profile"),
      armed ? el("button", { type: "button", class: "ghost", onclick: () => { state.clearing = null; renderProfiles(state.data.profiles || []); } }, "Not now") : null));
    return el("div", { class: "profile" }, kids);
  }));
}

// Recent errands. A row opens to the whole errand: its report, cart, steps,
// and a way to follow it up or run it again.
async function openHistory(id) {
  const shown = state.data?.current?.id === id ? "#errand"
    : state.data && others(state.data).some((t) => t.id === id) ? "#asking" : "";
  if (shown) {
    $(shown).scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  state.openHistory = state.openHistory === id ? null : id;
  state.openTask = null;
  renderHistory(state.data?.history || []);
  await loadOpen();
}

async function loadOpen() {
  const id = state.openHistory;
  if (!id) return;
  try {
    const data = await api(`api/tasks/${encodeURIComponent(id)}`);
    if (state.openHistory !== id) return;
    state.openTask = data.task;
  } catch (err) {
    if (state.openHistory !== id) return;
    state.openHistory = null;
    toast(err.message);
  }
  renderHistory(state.data?.history || []);
}

function renderHistory(rows) {
  const list = $("#history");
  $("#historyCount").textContent = rows.length ? `${rows.length} errand${rows.length === 1 ? "" : "s"}` : "Nothing yet";
  if (!rows.length) {
    list.replaceChildren(el("li", { class: "muted", text: "Nothing yet." }));
    return;
  }
  const currentId = state.data?.current?.id;
  const above = new Set([currentId, ...(state.data ? others(state.data).map((t) => t.id) : [])]);
  const kids = rows.map((t) => {
    const open = state.openHistory === t.id && !above.has(t.id);
    const detail = open ? el("div", { class: "detail", id: `detail-${t.id}` }) : null;
    return el("li", { class: open ? "is-open" : "" },
      el("button", { type: "button", class: "rowbtn", "aria-expanded": String(open), onclick: () => openHistory(t.id) },
        el("span", { class: `badge is-${t.state}`, text: STATE_WORDS[t.state] || t.state }),
        el("span", { class: "what" }, el("span", { text: nameOf(t) }),
          el("span", { class: "sub", text: [above.has(t.id) ? "shown above" : "", ago(t.created_at), askedWhere(t.source),
            t.cart && t.cart.total != null ? money(t.cart.total, t.cart.currency) : "", t.order_placed ? "ordered" : ""].filter(Boolean).join(" · ") }))),
      detail);
  });
  // Keep the open errand's drawn detail (and the box being typed in) in place.
  const old = state.openHistory ? document.getElementById(`detail-${state.openHistory}`) : null;
  const active = document.activeElement;
  const typing = old && active && old.contains(active);
  if (typing) {
    for (const li of kids) {
      const fresh = li.querySelector(".detail");
      if (fresh) fresh.replaceWith(old);
    }
  }
  list.replaceChildren(...kids);
  const slot = state.openHistory ? document.getElementById(`detail-${state.openHistory}`) : null;
  if (!slot) return;
  if (!state.openTask) { if (!typing) slot.replaceChildren(el("p", { class: "muted", text: "Loading…" })); return; }
  fill(slot, errandNodes(state.openTask, true), [state.openTask.id]);
}

// ------------------------------------------------------------ screen ---
function screenUrl() {
  // noVNC builds its websocket as host + "/" + path, so the path carries the
  // ingress prefix this page was served under.
  const base = location.pathname.replace(/^\//, "").replace(/[^/]*$/, "");
  const q = new URLSearchParams({ autoconnect: "1", resize: "scale", reconnect: "1",
    reconnect_delay: "3000", path: `${base}websockify`, show_dot: "1" });
  return `novnc/vnc.html?${q}`;
}

// The live picture is only fetched while its fold is open: shut, a phone on
// mobile data is not streaming a screen nobody is looking at.
// It opens by itself when an errand starts running or stops to ask, and
// folds again once nothing runs or waits on a person; a fold by hand holds
// for that errand.
function screenErrand(data) {
  const cur = data.current;
  if (cur && ACTIVE.includes(cur.state)) return cur.id;
  const asking = others(data);
  return asking.length ? asking[0].id : "";
}

function renderScreen(data) {
  const frame = $("#screen");
  const note = $("#screenNote");
  const card = $("#screenCard");
  const key = screenErrand(data);
  if (key !== state.screenFor) {
    state.screenFor = key;
    let shut = "";
    try { shut = localStorage.getItem("bruh-browser-screen-shut") || ""; } catch (_) { /* no storage */ }
    state.screenSet = Boolean(key) && shut !== key;
    card.open = state.screenSet;
  }
  const open = card.open;
  if (open && !frame.getAttribute("src")) frame.src = screenUrl();
  if (!open && frame.getAttribute("src")) frame.removeAttribute("src");
  $("#screenCount").textContent = open ? "" : "Hidden: open to watch";
  $("#fullLink").href = screenUrl();
  const shape = (data.options && data.options.screen) || [];
  if (shape[0] > 0 && shape[1] > 0) frame.style.aspectRatio = `${shape[0]} / ${shape[1]}`;
  const c = data.chrome;
  const words = [];
  if (!c.running) words.push(`Chrome is starting${c.restarts ? ` (restarted ${c.restarts} times)` : ""}…`);
  if (c.terminal_open) words.push("The Claude Code sign-in window is open on this screen.");
  note.hidden = !words.length;
  note.textContent = words.join(" ");
}

function renderPill(data) {
  const pill = $("#pill");
  const cur = data.current;
  // Ready when either way of driving can run an errand.
  const ready = data.ready || Boolean(data.direct && data.direct.ready);
  let text = ready ? "Ready" : "Setup needed";
  let cls = ready ? "is-done" : "is-not_yet";
  if (cur && (cur.state === "running" || cur.state === "queued")) { text = "Working"; cls = "is-running"; }
  if ((cur && cur.state === "needs_you") || others(data).length) { text = "Needs you"; cls = "is-needs_you"; }
  pill.textContent = text;
  pill.className = `pill ${cls}`;
  // Stop is always in the same place while there is something to stop.
  const stop = $("#stopNow");
  const stoppable = cur && ACTIVE.includes(cur.state);
  stop.hidden = !stoppable;
  stop.disabled = Boolean(cur && cur.progress === "Stopping…");
  stop.textContent = stop.disabled ? "Stopping…" : "Stop";
  stop.dataset.task = stoppable ? cur.id : "";
}

// ------------------------------------------------------- what's new ---
// CHANGELOG.md as the panel serves it; **bold** and `code` drawn as such,
// everything else as text.
function inline(text) {
  const out = [];
  for (const [i, part] of String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/).entries()) {
    if (!part) continue;
    if (i % 2 && part.startsWith("**")) out.push(el("strong", { text: part.slice(2, -2) }));
    else if (i % 2) out.push(el("code", { text: part.slice(1, -1) }));
    else out.push(part);
  }
  return out;
}

async function openChanges() {
  const box = $("#changesBody");
  const dialog = $("#changes");
  box.replaceChildren(el("p", { class: "muted", text: "Loading…" }));
  if (!dialog.open) dialog.showModal();
  try {
    const data = await api("api/changelog");
    $("#changesVersion").textContent = data.version && data.version !== "dev" ? `Installed ${data.version}` : "";
    box.replaceChildren(...(data.releases || []).map((r) => el("section", { class: "release" },
      el("h3", { text: r.version }),
      r.groups.flatMap((g) => [g.kind ? el("h4", { text: g.kind }) : null,
        el("ul", {}, g.items.map((item) => el("li", {}, inline(item))))]))));
    if (!box.children.length) box.replaceChildren(el("p", { class: "muted", text: "No changes are listed." }));
  } catch (err) {
    box.replaceChildren(el("p", { text: err.message }));
  }
}

// ---------------------------------------------------------- sign-ins ---
// Passwords go in through the form and never come back: the list shows the
// site, label and username, and whether a password is saved. The closed row
// always says something: a read that failed says so there too, and a 403 (this
// page read with the token, which reaches no sign-in) says where they are shown.
async function loadSignIns() {
  try {
    renderSignIns((await api("api/sign-ins")).sign_ins || []);
  } catch (err) {
    $("#signInsCount").textContent = err.status === 403 ? "Shown only in the sidebar" : "Could not be read";
    $("#signInsList").replaceChildren(el("li", {}, el("span", { class: "muted", text: err.message })));
  }
}

function renderSignIns(rows) {
  state.signIns = rows;
  $("#signInsCount").textContent = rows.length ? `${rows.length} saved` : "None yet";
  $("#signInsList").replaceChildren(...rows.map((r) => {
    const armed = state.removingSignIn === r.id;
    return el("li", {},
      el("div", { class: "what" },
        el("strong", { text: r.site }),
        el("span", { class: "sub", text: [r.username, r.label, r.has_password ? "password saved" : "no password"].filter(Boolean).join(" · ") })),
      el("div", { class: "actions" },
        armed ? null : el("button", { type: "button", class: "ghost small", onclick: () => editSignIn(r) }, "Change"),
        el("button", { type: "button", class: "ghost small danger-ink", onclick: () => removeSignIn(r, armed) },
          armed ? `Remove ${r.site}` : "Remove"),
        armed ? el("button", { type: "button", class: "ghost small", onclick: () => { state.removingSignIn = null; renderSignIns(state.signIns); } }, "Not now") : null));
  }));
}

function editSignIn(row) {
  const form = $("#signInForm");
  state.editingSignIn = row ? row.id : null;
  form.reset();
  if (row) {
    form.site.value = row.site;
    form.username.value = row.username;
    form.label.value = row.label || "";
  }
  $("#signInFormTitle").textContent = row ? `Change the sign-in for ${row.site}` : "Add a sign-in";
  $("#signInPasswordLabel").textContent = row ? "New password (leave empty to keep the saved one)" : "Password";
  $("#signInCancel").hidden = !row;
  if (row) form.site.focus();
}

async function removeSignIn(row, armed) {
  if (!armed) { state.removingSignIn = row.id; renderSignIns(state.signIns); return; }
  state.removingSignIn = null;
  try {
    await api("api/sign-ins/remove", { id: row.id });
    toast(`Removed the sign-in for ${row.site}.`);
    if (state.editingSignIn === row.id) editSignIn(null);
  } catch (err) { toast(err.message); }
  loadSignIns();
}

$("#signInForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  $("#signInSave").disabled = true;
  try {
    const saved = (await api("api/sign-ins", {
      id: state.editingSignIn || "", site: form.site.value, username: form.username.value,
      password: form.password.value, label: form.label.value })).sign_in;
    toast(saved.old_list_kept
      ? `Saved the sign-in for ${saved.site} in a new list. The old one could not be read; its file is kept.`
      : `Saved the sign-in for ${saved.site}.`);
    editSignIn(null);
    loadSignIns();
  } catch (err) {
    toast(err.message);
  } finally {
    form.password.value = "";
    $("#signInSave").disabled = false;
  }
});
$("#signInCancel").addEventListener("click", () => editSignIn(null));
$("#signInsCard").addEventListener("toggle", () => { if ($("#signInsCard").open) loadSignIns(); });
$("#versionBtn").addEventListener("click", openChanges);
$("#changesClose").addEventListener("click", () => $("#changes").close());
$("#changes").addEventListener("click", (e) => { if (e.target === $("#changes")) $("#changes").close(); });

// ----------------------------------------------------------- refresh ---
async function refresh() {
  clearTimeout(refresh.timer);
  try {
    const data = await api("api/state");
    state.data = data;
    if (data.version && data.version !== "dev") $("#versionBtn").textContent = `v${data.version}`;
    redraw();
    renderBrowsers(data.browsers);
    renderProfiles(data.profiles || []);
    if (state.openHistory) loadOpen();
  } catch (err) {
    $("#pill").textContent = "Not answering";
    $("#pill").className = "pill is-failed";
  }
  const cur = state.data && state.data.current;
  const busy = cur && (cur.state === "running" || cur.state === "queued");
  refresh.timer = setTimeout(refresh, busy ? 2000 : 5000);
}

// Everything drawn from the state already held (no request).
function redraw() {
  const data = state.data;
  if (!data) return;
  renderPill(data);
  renderCompose(data);
  renderSetup(data);
  renderAsking(data);
  renderErrand(data.current);
  renderWaiting(data);
  renderScreen(data);
  renderHistory(data.history || []);
}

$("#stopNow").addEventListener("click", () => {
  const id = $("#stopNow").dataset.task;
  if (id) errandAction("stop", id);
});
document.querySelectorAll("#composeControl input").forEach((input) => input.addEventListener("change", () => {
  try { localStorage.setItem("bruh-browser-control", input.value); } catch (_) { /* no storage */ }
  renderCompose(state.data);
}));
$("#composeStart").addEventListener("click", () => startErrand(false));
$("#composeReplace").addEventListener("click", () => startErrand(true));
$("#composeText").addEventListener("input", sizeCompose);
$("#composeText").addEventListener("focus", () => renderCompose(state.data));
$("#composeText").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); startErrand(false); }
});
$("#screenCard").addEventListener("toggle", () => {
  const open = $("#screenCard").open;
  // A fold by hand while an errand is on the screen holds for that errand.
  if (open !== state.screenSet) {
    state.screenSet = open;
    try {
      if (!open && state.screenFor) localStorage.setItem("bruh-browser-screen-shut", state.screenFor);
      else if (open) localStorage.removeItem("bruh-browser-screen-shut");
    } catch (_) { /* no storage */ }
  }
  if (state.data) renderScreen(state.data);
});

// Test again: each way's Test that has been run before (the extension's
// always), one after the other in the queue.
$("#setupTestAgain").addEventListener("click", async () => {
  if (state.busy) return;
  state.busy = true;
  try {
    await api("api/setup/test", {});
    if (state.data?.direct?.test?.status === "done") await api("api/setup/test", { control: "direct" });
    toast("Testing…");
  } catch (err) {
    toast(err.message);
  } finally {
    state.busy = false;
    refresh();
  }
});
$("#setupListToggle").addEventListener("click", () => {
  state.stepsOpen = $("#setupList").hidden;
  if (state.data) renderSetup(state.data);
});
$("#setupToggle").addEventListener("click", () => {
  state.setupOpen = !state.setupOpen;
  if (state.data) renderSetup(state.data);
  window.scrollTo({ top: 0, behavior: "smooth" });
});
refresh();
loadSignIns();
