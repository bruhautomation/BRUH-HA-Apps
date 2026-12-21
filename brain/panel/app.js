/* brAIn — panel logic.
   All URLs are relative: the HA Supervisor proxies us under
   /api/hassio_ingress/<token>/, so absolute paths would escape the ingress. */
"use strict";

// Inside brAIn's shell (`?shell=1`, framed by the integration's custom
// panel): see "brAIn's shell" further down. Up here because any view switch
// reads it, and one can run before that part of the file has.
const SHELL = new URLSearchParams(location.search).get("shell") === "1"
  && window.parent !== window;
const shellState = { morph: false, narrow: false, raised: false, home: {}, clock: 0 };
// The header that gets out of the way (`shellScrolled`): whether it is
// hidden, and the scroll position the last decision was made at.
const shellBar = { hidden: false, y: null, cut: 0, calm: 0 };
// Inside the shell the page is drawn in Morph's theme (dark, medium,
// light). The shell says which on every state message; until the first,
// the one Morph last rendered in — the frame shares Home Assistant's origin
// and so Morph's localStorage — so the page does not flash another.
const SHELL_THEMES = ["dark", "medium", "light"];
function applyShellTheme(theme) {
  if (!SHELL || !SHELL_THEMES.includes(theme)) return;
  document.documentElement.dataset.theme = theme;
}
if (SHELL) {
  let saved = "";
  try { saved = localStorage.getItem("morph.theme") || ""; } catch (e) { /* storage refused */ }
  applyShellTheme(SHELL_THEMES.includes(saved) ? saved : "dark");
}
// The header's theme switch (#2120): auto, light or dark, for this page and
// Home Assistant in this browser. One state, Home Assistant's own: its
// frontend keeps the browser's choice in localStorage `selectedTheme`
// (`{theme, dark}`, dark unset for auto), and through ingress this page
// shares Home Assistant's origin, so it reads what Home Assistant reads.
// Inside the shell the page's theme comes from the shell (Morph's
// palette); outside it `data-scheme` holds a light or dark choice over
// the device's own (`applyScheme`), set here before anything is drawn.
const THEME_MODES = ["auto", "light", "dark"];
function storedThemeMode() {
  try {
    const sel = JSON.parse(localStorage.getItem("selectedTheme") || "null");
    if (sel && sel.dark === true) return "dark";
    if (sel && sel.dark === false) return "light";
  } catch (e) { /* storage refused or unreadable: auto */ }
  return "auto";
}
function applyScheme(mode) {
  if (SHELL) return;
  const root = document.documentElement;
  if (mode === "light" || mode === "dark") root.dataset.scheme = mode;
  else delete root.dataset.scheme;
}
applyScheme(storedThemeMode());
// What the page calls brAIn (Personality: `applyName`).
let pageName = "brAIn";
// Whether the page is still deciding where it lands (`settleLanding`): true
// until the first view switch, by a press or by code. Up here for the same
// reason as SHELL: a view switch can run before the views' part of the file.
let landingOpen = true;

const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};
// Controls get an instant styled tooltip instead of the browser's sluggish
// native title bubble, plus a matching aria-label.
const tip = (node, text) => {
  node.dataset.tip = text;
  node.setAttribute("aria-label", text);
  return node;
};

// ---------------------------------------------------------------- tooltips
// One element for the lot, positioned in JS and clamped to the viewport.
//
// It was a `::after` per control, absolutely positioned at `right: -4px` and
// up to 240px wide — so it hung leftward from the control's right edge and
// fell off the screen for anything sitting in the first ~236px. On a phone
// that was four of the six buttons under a finding; on a desktop it was
// still two, because the findings list starts at the left margin. Nothing in
// CSS can see the viewport edge, so nothing in CSS could fix it.
//
// One element also means one thing on screen at a time, which is what you
// want from a tooltip and what per-control pseudo-elements can't promise.
const TIP_DELAY_MS = 150;
const TIP_GAP = 7;
const TIP_MARGIN = 8;
const tipState = { node: null, timer: null, box: null };

function tipBox() {
  if (!tipState.box) {
    tipState.box = el("div", "tipbox");
    // The text is already on the control as aria-label, so a screen reader
    // must not meet it twice.
    tipState.box.setAttribute("aria-hidden", "true");
    document.body.appendChild(tipState.box);
  }
  return tipState.box;
}

function placeTip(node) {
  const box = tipBox();
  box.textContent = node.dataset.tip || "";
  // Measure before deciding: max-width is a clamp, so the rendered width is
  // whatever the text needed and guessing it is how this broke the first time.
  box.style.left = "0px";
  box.style.top = "0px";
  const a = node.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  const vw = document.documentElement.clientWidth;
  const vh = document.documentElement.clientHeight;
  // Centred on the control, then pulled inside the viewport. Centring rather
  // than edge-anchoring means the clamp only has to act near the very edges.
  const left = Math.max(TIP_MARGIN,
    Math.min(a.left + a.width / 2 - b.width / 2, vw - b.width - TIP_MARGIN));
  // Below by default so the pointer never covers it; above when below would
  // not fit, which is what the old `.card .foot` override was for.
  let top = a.bottom + TIP_GAP;
  if (top + b.height > vh - TIP_MARGIN) top = a.top - b.height - TIP_GAP;
  box.style.left = Math.round(Math.max(TIP_MARGIN, left)) + "px";
  box.style.top = Math.round(Math.max(TIP_MARGIN, top)) + "px";
  box.classList.add("on");
}

function hideTip() {
  clearTimeout(tipState.timer);
  tipState.node = null;
  if (tipState.box) tipState.box.classList.remove("on");
}

// Take down what is SHOWING without cancelling what is pending. A tooltip is
// fixed to where its control was, so a scroll makes a visible one a label
// pointing at nothing — but one still inside its open delay is measured when
// it opens, after the scroll, so it is already correct. Cancelling that one
// too is what made a tooltip vanish for good whenever the page happened to
// settle a scroll in the 150ms after the pointer arrived.
function dismissTip() {
  if (tipState.box) tipState.box.classList.remove("on");
}

// A tooltip that repeats what the control already says is a box over the
// screen for nothing — the bottom tabs carried their own labels as tips.
function namedAlready(node) {
  const said = (node.innerText || "").replace(/\s+/g, " ").trim().toLowerCase();
  return !!said && said === String(node.dataset.tip).replace(/\s+/g, " ").trim().toLowerCase();
}

function showTip(node) {
  if (!node || !node.dataset.tip || node.disabled || namedAlready(node)) return;
  clearTimeout(tipState.timer);
  tipState.node = node;
  tipState.timer = setTimeout(() => {
    if (tipState.node === node && node.isConnected) placeTip(node);
  }, TIP_DELAY_MS);
}

// Delegated, because most of these controls are built and rebuilt as the
// lists redraw — binding per control would leak a listener per render.
// `pointerover` rather than `mouseenter`: it bubbles, and a touch that
// becomes a press should not leave a bubble behind, which is why the
// pointerdown handler below closes it.
// A finger has no hover: a tap fires pointerover and then focuses the
// button, and either one opened a bubble that stayed pinned over the
// content after the tap — the bottom tab bar's labels, every time. So a
// touch pointer opens nothing, and focus opens a tip only when it is
// keyboard focus (`:focus-visible`, which a tap does not set).
document.addEventListener("pointerover", (ev) => {
  if (ev.pointerType === "touch") return;
  const node = ev.target.closest && ev.target.closest("[data-tip]");
  if (node !== tipState.node) { hideTip(); showTip(node); }
});
document.addEventListener("pointerout", (ev) => {
  const node = ev.target.closest && ev.target.closest("[data-tip]");
  if (node && node === tipState.node) hideTip();
});
document.addEventListener("pointerdown", hideTip);
document.addEventListener("focusin", (ev) => {
  const node = ev.target.closest && ev.target.closest("[data-tip]");
  let keyboard;
  try { keyboard = ev.target.matches(":focus-visible"); } catch (_e) { keyboard = true; }
  if (node && keyboard) showTip(node);
});
document.addEventListener("focusout", hideTip);
// A tooltip is fixed to where the control WAS, so a scroll makes a visible
// one a label pointing at nothing — it goes rather than chasing. A resize
// reflows everything, and the pointer is very unlikely to still be over what
// it was, so that one takes the pending tooltip with it.
window.addEventListener("scroll", dismissTip, true);
window.addEventListener("resize", hideTip);
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") hideTip();
});

const state = {
  status: null,
  // Show the sign-in screen even though a credential exists. Without it the
  // screen was reachable only while `authenticated` was false, so the one
  // state that most needs it — a stored credential that has stopped working
  // — was the one state with no way in.
  showSignIn: false,
  insights: [],
  findings: [],
  // Guesses waiting to be confirmed. They come down the findings endpoint
  // because they are the same job as a finding — something only the person
  // who lives here can answer — and one list is what makes "nothing waiting"
  // a thing the tab can ever say.
  hypotheses: [],
  // What has been answered. The ledger is a dedup index the server reads and
  // NOT a second list of work — which is why it is offered behind a filter
  // that appears only once there is something in it, and why the only thing
  // you can do to a row is stop it suppressing the report. It is the one
  // route to `POST /api/findings/unsettle`, which had no caller at all.
  settled: [],
  // The feed. One object over the four stores, derived server-side — never
  // a fifth list held here, because a second copy of "is this still open"
  // is a second answer and the one time they disagree is the one time
  // somebody is looking.
  cases: [],
  // What the Resident did today, the state of its queue and of the event
  // subscription. It rides the same payload as the cases because it is read
  // in exactly one place, which is the line under them.
  caseMeta: {},
  findFilter: "live",
  // The to-do list: work you have accepted. A separate store from findings
  // on purpose — an item outlives the card that raised it, which is the
  // whole feature — so it is a separate fetch and a separate count.
  todo: [],
  todoDone: [],
  todoOpen: 0,
  todoFilter: "open",
  filter: "all",
  editingTags: null, // card id whose tag row is in edit mode
  pollTimer: null,
  setupTimer: null,
  frameSeq: 0,
  history: {},    // id -> [{ts, generated_at, title}] newest first (lazy)
  prevLatest: {}, // id -> full previous-run object (for "prev:" diffs)
  viewing: {},    // id -> {ts, data, prev} when a card is pinned to a past run
  // id -> {at, n, ok} — when live readings last ARRIVED for a card, how
  // many, and whether the last attempt got through. A live card has TWO
  // ages and the foot used to report one of them; see `liveAgeText`.
  liveSeen: {},
};

// ---------------------------------------------------------------- helpers

// How long a screen's first read may take before it says it could not
// load. A request on a flaky network can hang without ever failing, and a
// screen waiting on it said "Loading…" for good.
const LOAD_TIMEOUT_MS = 15000;

async function api(path, opts = {}) {
  // `timeout` (ms) is opt-in: the request is abandoned when it runs out,
  // waits for the starting gate included, and the error says so — so the
  // screen waiting on it reaches an ending instead of "Loading…" forever,
  // and the browser's few connections to the panel are not held by it.
  const { timeout, ...init } = opts;
  const ctrl = timeout ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeout) : 0;
  try {
    // A 503 carrying `starting` is the panel's own starting gate: the route
    // never ran, so the request is simply asked again a moment later —
    // a POST included — rather than shown to somebody as an error.
    for (let attempt = 0, wait = 1000; ; attempt++, wait *= 2) {
      const resp = await fetch(path.replace(/^\//, ""), {
        headers: { "Content-Type": "application/json" },
        ...init,
        ...(ctrl ? { signal: ctrl.signal } : {}),
      });
      if (resp.status === 503 && attempt < 5) {
        let starting = false;
        try { starting = !!(await resp.clone().json()).starting; } catch (e) { /* not ours */ }
        if (starting) {
          await new Promise((r) => setTimeout(r, wait));
          continue;
        }
      }
      if (!resp.ok) {
        const text = await resp.text();
        const gone = goneAnswer(resp.status, text);
        if (gone) {
          // A card's case went somewhere else meanwhile (#1947): the card
          // leaves the screen now, and every caller's toast says the
          // server's plain sentence instead of the route's 404.
          cardGone(path);
          const err = new Error(gone);
          err.gone = true;
          throw err;
        }
        throw new Error(text || `HTTP ${resp.status}`);
      }
      return await resp.json();
    }
  } catch (e) {
    if (ctrl && ctrl.signal.aborted) throw new Error("It took too long to answer.");
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

// The server's typed "that card's case is gone" answer (`server._gone`):
// a 404 whose JSON says `gone`. Its sentence, or "" for any other failure.
function goneAnswer(status, text) {
  if (status !== 404) return "";
  try {
    const body = JSON.parse(text);
    return body && body.gone === true ? String(body.error || "That was already "
      + "dealt with somewhere else, so it is off the list now.") : "";
  } catch (e) {
    return "";
  }
}

// The card a gone answer was about, off the screen at once and the lists
// read again behind it: the page had drawn it from its last read, and the
// case was ended meanwhile (in a chat, on a phone, in another tab).
function cardGone(path) {
  const m = String(path).match(/api\/(case|finding|todo)\/([^/?]+)/);
  if (m && typeof state !== "undefined") {
    const key = decodeURIComponent(m[2]);
    const id = m[1] === "case" ? key : (m[1] === "finding" ? `f:${key}` : `t:${key}`);
    if (Array.isArray(state.cases)) {
      state.cases = state.cases.filter((c) => c.id !== id);
    }
    if (m[1] === "finding" && Array.isArray(state.findings)) {
      state.findings = state.findings.filter((f) => String(f.ts) !== key);
    }
  }
  try { renderFindings(); } catch (e) { /* drawn again below */ }
  refreshToday().then(renderFindings).catch(() => {});
}

// ------------------------------------------------------- modal scroll lock
// Freezing the body while a modal is open stops the page behind the overlay
// from scrolling along with it (double-scroll bug, esp. iOS/ingress webview).
const modalLock = { y: 0 };

function syncModalLock() {
  const anyOpen = !!document.querySelector(".modal.open");
  const locked = document.body.classList.contains("modal-open");
  if (anyOpen && !locked) {
    modalLock.y = window.scrollY || document.documentElement.scrollTop || 0;
    document.body.style.top = `-${modalLock.y}px`;
    document.body.classList.add("modal-open");
  } else if (!anyOpen && locked) {
    document.body.classList.remove("modal-open");
    document.body.style.top = "";
    window.scrollTo(0, modalLock.y);
  }
}

function openBox(sel) {
  $(sel).classList.add("open");
  syncModalLock();
}

function closeBox(sel) {
  // Settings is a page, not a dialog: "closing" it is going back to the
  // view it was opened from.
  if (sel === "#setModal") { leaveSettings(); return; }
  $(sel).classList.remove("open");
  syncModalLock();
}

// How long an undoable toast stays up. Longer than a plain one, because a
// plain toast is something you read and this is something you might act on
// — and 3.2s is not enough to notice you pressed the wrong button, look at
// the message, and reach the control.
const TOAST_MS = 3200;
const TOAST_UNDO_MS = 8000;

// `undo` is a token from the server; when there is one the toast grows a
// button. Every ending on the Findings tab deletes its row — that is what
// makes the list a list — so a mis-tap has nothing to put back by hand, and
// the two endings sit beside each other meaning opposite things.
// `action` is the other kind of button a toast can carry: a label and
// something to do, for a message that is not about undoing anything —
// "that chat needs your OK", whose whole point is being one press from the
// conversation asking. Same lifetime as Undo's, for the same reason.
function toast(msg, undo, action) {
  const t = $("#toast");
  t.textContent = "";
  t.appendChild(el("span", null, msg));
  // Only while the toast is up: the button is the offer, and the offer
  // expires with it. The token expires server-side too, so a stale one is
  // refused rather than acting on a decision made five minutes ago.
  t.classList.toggle("undoable", !!undo || !!action);
  if (action && !undo) {
    const btn = el("button", "toastundo", action.label);
    btn.addEventListener("click", () => {
      t.classList.remove("show");
      action.run();
    });
    t.appendChild(btn);
  }
  if (undo) {
    const btn = el("button", "toastundo", "Undo");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const data = await api(`api/undo/${undo}`, { method: "POST" });
        // A conversation restore answers without the findings payload —
        // feeding its response to takeFindings would blank the Findings
        // tab and its badge over an undo that had nothing to do with them.
        if (data.findings) {
          takeFindings(data);
          renderFindings();
        }
        if (data.restored_conversation) refreshConversationLists();
        // An accepted proposal's undo answers with the whole proposals
        // payload, the row back on it — the same "re-render from what
        // came back" the accept itself does.
        if (data.proposals) {
          propState.data = data;
          renderProposals();
        }
        t.classList.remove("show");
        // `undone: false` means the row could not go back — the analyst
        // re-reported it while the toast was up, so the list already holds
        // a newer version and overwriting it would lose what happened
        // since. Say which, rather than claiming a success. A batch restore
        // reports its count, and a partial one says both numbers — "put
        // back" over a half-restored list would lie about the other half.
        toast(data.undone ? "Put back"
                          // Undoing an accept reverses three things —
                          // the file, the reload, the row — and says
                          // which one it could not. The automation may
                          // still be running, and "It's already back on
                          // the list" would be a lie about that.
                          : data.error ? data.error
                          : data.restore_total
                            ? `Put back ${data.restored_count} of ${data.restore_total}`
                            : data.restored_conversation
                              ? "It couldn't be restored"
                              : "It's already back on the list — nothing to undo");
      } catch (e) {
        btn.disabled = false;
        toast(e.message);
      }
    });
    t.appendChild(btn);
  }
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"),
                        undo ? TOAST_UNDO_MS : TOAST_MS);
}

function timeAgo(iso) {
  if (!iso) return "";
  const secs = (Date.now() - new Date(iso).getTime()) / 1000;
  if (secs < 90) return "just now";
  if (secs < 3600) return `${Math.round(secs / 60)} min ago`;
  if (secs < 86400) return `${Math.round(secs / 3600)} h ago`;
  return `${Math.round(secs / 86400)} d ago`;
}

// A tile is a reading taken when the card was written, so a tile that
// says "now" stops being true as the card ages: an hour on, the word is
// the reading's age instead ("9 h ago"). The prompt already asks for the
// time a reading was taken; this is a card that said "now" anyway, and
// every card stored before.
const TILE_NOW = /\b(?:right\s+|just\s+)?now\b/gi;
const TILE_NOW_AFTER_MS = 60 * 60 * 1000;
function tileNow(text, madeIso) {
  const s = String(text);
  const made = madeIso ? new Date(madeIso).getTime() : NaN;
  if (isNaN(made) || Date.now() - made < TILE_NOW_AFTER_MS) return s;
  return s.replace(TILE_NOW, timeAgo(madeIso));
}

// The other direction, for the scheduler's next_due (epoch seconds).
function timeUntil(epochS) {
  const mins = Math.round((epochS * 1000 - Date.now()) / 60000);
  if (mins < 2) return "due now";
  if (mins < 60) return `in ${mins} min`;
  if (mins < 48 * 60) return `in ${Math.round(mins / 60)} h`;
  return `in ${Math.round(mins / 1440)} d`;
}

// Height auto-sizing: a script appended to every srcdoc posts its content
// height; sandboxed frames can't be measured from outside. It measures the
// body's CHILDREN, not the body: a chart that styles `html,body{height:100%}`
// reports the frame's own height back, the frame never grows, and the
// chart below the fold sat behind a scrollbar inside the card.

// A page that draws NOTHING reports 0 too (`last` starts below it so the
// first answer is always sent), because a report needing words and tiles
// and no picture is a real card, and its frame used to keep the 320px it
// was born with — a blank band above the foot on every screen size.

// JSON is not script-safe on its own: `JSON.stringify` leaves `<` alone, so
// an id containing `</script>` would close the tag it is embedded in and the
// rest would be parsed as markup. Escaping `<` covers `</script`, `<script`
// and `<!--` in one go, and `<` is still the same string to the parser.
const jsonInScript = (v) => JSON.stringify(v).replace(/</g, "\\u003c");

// A card in the dashboard's look: inside brAIn's shell the card's own
// <html> carries the shell's theme as `data-theme` before anything in it
// is drawn, and the card stylesheet (categories.CARD_STYLES) restates its
// colours and font for that theme. Outside the shell the header switch's
// light or dark is written as `data-scheme`, and with Auto nothing is
// written and the card follows prefers-color-scheme, as it always did. Written
// just inside <head> (or <html>, or after the doctype), never before a
// doctype, which would put the card in quirks mode.
function cardDoc(html) {
  const text = String(html || "");
  const theme = document.documentElement.dataset.theme;
  const scheme = document.documentElement.dataset.scheme;
  // Outside the shell, the header switch's light or dark (`data-scheme`).
  const [attr, value] = SHELL ? ["data-theme", theme] : ["data-scheme", scheme];
  if (SHELL ? !SHELL_THEMES.includes(theme) : !THEME_MODES.includes(scheme)) return text;
  const tag = `<script>document.documentElement.setAttribute(${jsonInScript(attr)},${jsonInScript(value)});<\/script>`;
  for (const re of [/<head[^>]*>/i, /<html[^>]*>/i, /<!doctype[^>]*>/i]) {
    const m = text.match(re);
    if (m) return text.slice(0, m.index + m[0].length) + tag + text.slice(m.index + m[0].length);
  }
  return tag + text;
}

const SIZE_SNIPPET = (id) => `<script>(function(){var last=-9;function post(){var b=document.body;if(!b)return;var bottom=0,kids=b.children;for(var i=0;i<kids.length;i++){var r=kids[i].getBoundingClientRect();if(!r.width&&!r.height)continue;bottom=Math.max(bottom,Math.max(r.bottom,r.top+kids[i].scrollHeight)+(parseFloat(getComputedStyle(kids[i]).marginBottom)||0));}var cs=getComputedStyle(b);var h=bottom>0?bottom+window.scrollY+(parseFloat(cs.paddingBottom)||0):Math.max(b.offsetHeight,b.getBoundingClientRect().height);h=Math.ceil(h);if(h>=0&&Math.abs(h-last)>2){last=h;parent.postMessage({type:"bruh-size",id:${jsonInScript(id)},h:h},"*");}}try{var ro=new ResizeObserver(post);ro.observe(document.body);window.addEventListener("load",function(){for(var i=0;i<document.body.children.length;i++)ro.observe(document.body.children[i]);});}catch(e){}window.addEventListener("load",post);setTimeout(post,400);setTimeout(post,1200);})();<\/script>`;

// The other direction, and the reason issue #300 asked for one: a card is
// one Claude run rendered to a document, written once — so a card about
// something happening NOW is frozen at the moment it was made. A card may
// declare `live` entities in its JSON; the panel fetches their current
// states while the card is on screen and posts them in here.
//
// The frame has no network of its own (the contract says so, and the
// sandbox enforces it), so this IS the channel. `window.brainLive(cb)`
// hands the callback whatever has arrived already and then every refresh
// after, which is what lets a visualization register at any point during
// its own load without racing the first message.
//
// It is deliberately a one-way push. A frame that could ASK for an
// entity would be model-authored script choosing what to read out of the
// house through the panel's credential; what it gets is what its own
// author declared, fixed when the card was written.
const LIVE_SNIPPET = (id) => `<script>(function(){var cbs=[],last=null;window.brainLive=function(fn){if(typeof fn!=="function")return;cbs.push(fn);if(last){try{fn(last);}catch(e){}}};window.addEventListener("message",function(ev){var d=ev.data;if(!d||d.type!=="bruh-live"||d.id!==${jsonInScript(id)}||!d.states)return;last=d.states;for(var i=0;i<cbs.length;i++){try{cbs[i](last);}catch(e){}}});})();<\/script>`;

// Which frames want live data, and the one timer that serves all of them.
// One timer rather than one per card: a dashboard with six live cards
// would otherwise be six independent polls drifting against each other,
// and the whole point of the interval is that it is gentle.
const liveFrames = new Map();   // frameId -> {insightId, entities}
let livePoll = null;
let livePollS = 15;

function watchLive(frameId, insight) {
  const ents = Array.isArray(insight.live) ? insight.live : [];
  if (!ents.length) return;
  liveFrames.set(frameId, { insightId: insight.id, entities: ents });
  if (!livePoll) livePoll = setTimeout(liveTick, 300);
}

// Frames are rebuilt on every render, so the map would grow without
// bound; a frame whose element has gone is dropped as it is noticed
// rather than tracked separately, which keeps the bookkeeping in one
// place and cannot leak a card the user has navigated away from.
async function liveTick() {
  livePoll = null;
  const wanted = new Map();
  liveFrames.forEach((v, frameId) => {
    const frame = document.querySelector(
      `iframe[data-frame="${CSS.escape(String(frameId))}"]`);
    // Gone from the DOM, or holding a different card now: a re-render
    // built a new frame and this id names nothing. Dropped, or the map
    // grows for the life of the session.
    if (!frame || !frame.isConnected) { liveFrames.delete(frameId); return; }
    // Rendered nowhere — a closed modal, a tab you are not on. SKIPPED
    // rather than dropped: nobody is looking, so it must not cost a
    // request, but `renderIfChanged` deliberately does not rebuild an
    // iframe it does not have to, so a dropped entry would never be
    // registered again and the card would come back permanently frozen.
    if (frame.offsetParent === null && !frame.getClientRects().length) return;
    if (!wanted.has(v.insightId)) wanted.set(v.insightId, []);
    wanted.get(v.insightId).push({ frameId, frame });
  });
  for (const [insightId, frames] of wanted) {
    try {
      const d = await api(`api/insight/${insightId}/live`);
      if (d.poll_s) livePollS = d.poll_s;
      const states = d.states || {};
      frames.forEach(({ frameId, frame }) => {
        if (!frame.contentWindow) return;
        frame.contentWindow.postMessage(
          { type: "bruh-live", id: frameId, states }, "*");
      });
      // When readings last ARRIVED, which is the one age the card could
      // not report: `generated_at` is when Claude wrote the prose, and on
      // a live card the numbers beside it are seconds old.
      state.liveSeen[insightId] = {
        at: Date.now(), n: Object.keys(states).length, ok: true,
      };
    } catch (e) {
      // A refresh that did not arrive leaves the card showing what it
      // last had, which is the same thing a card with no live entities
      // shows and is never worse than blanking it — but it must not go on
      // claiming the readings are current. The arrival stamp is KEPT so
      // the foot can age from the last real one rather than resetting.
      const prev = state.liveSeen[insightId] || {};
      state.liveSeen[insightId] = { ...prev, ok: false };
    }
  }
  // Painted from the tick rather than by re-rendering the card:
  // `renderIfChanged` deliberately does not rebuild an iframe it does not
  // have to, and a re-render every 15s to move one word would rebuild
  // every visualization on the page.
  paintLiveAge();
  if (liveFrames.size) livePoll = setTimeout(liveTick, livePollS * 1000);
}

// How old the live half of a card is, in the foot's own voice. Three
// states and they are three different claims: nothing has arrived yet,
// readings are current, and the last fetch did not get through — the
// third is the one that must not read as the second, because a frozen
// number under a "live" label is the reading nothing can correct.
// A report says one age, "Updated", and the readings a live card keeps
// current say nothing while they are arriving — they are as current as the
// screen. What is never silent is the fault: readings that have stopped
// arriving say so, from the last one that did, because a frozen number
// under a live chart is the reading nothing can correct.
function liveAgeText(insightId, declared) {
  const seen = state.liveSeen[insightId];
  if (!seen || !seen.at || seen.ok) return "";
  const n = seen.n || declared || 0;
  return `· ${n} live reading${n === 1 ? "" : "s"} not updating since `
    + timeAgo(new Date(seen.at).toISOString());
}

// Text AND the class, from one function, so the two can never disagree
// about whether this card's readings are arriving. The words carry the
// state on their own and the colour only reinforces it — status by colour
// alone is what the design system forbids, and this line is read at
// 11.5px in a muted row.
function paintLive(span) {
  const id = span.dataset.liveAge;
  const seen = state.liveSeen[id];
  span.textContent = liveAgeText(id, Number(span.dataset.liveN) || 0);
  span.classList.toggle("stale", !!(seen && seen.at && !seen.ok));
}

function paintLiveAge() {
  document.querySelectorAll("[data-live-age]").forEach(paintLive);
}

window.addEventListener("message", (ev) => {
  const d = ev.data;
  if (!d || d.type !== "bruh-size" || typeof d.h !== "number") return;
  const frame = document.querySelector(`iframe[data-frame="${CSS.escape(String(d.id))}"]`);
  // The sender has to be the frame it says it is. These frames are
  // sandboxed srcdoc, so every one of them reports `ev.origin` as the
  // string "null" — an origin check cannot tell one from another, or from
  // any other opaque-origin window that happens to post at us. Window
  // identity can, and it is the same rule the keyboard message follows.
  if (!frame || ev.source !== frame.contentWindow) return;
  // The expanded view may be as tall as the screen allows; a card in the
  // grid stops at 760 so one tall chart cannot push the rest off the page.
  const modal = frame.id === "modalFrame";
  const cap = modal ? Math.max(320, window.innerHeight - 160) : 760;
  // On a card the frame is exactly what the page drew. It used to be held
  // at 120px at least, so a one-line page sat on 100px of nothing, and a
  // page that drew nothing kept its 320px: a card is as tall as what it
  // holds. Collapsed rather than hidden — a frame in a `display: none`
  // subtree stops laying out, and could never report the chart that
  // arrives after a slow load.
  const blank = !modal && d.h < 4;
  if (frame.parentElement) frame.parentElement.classList.toggle("blank", blank);
  frame.style.height = (blank ? 0 : Math.min(Math.max(d.h, modal ? 120 : 16), cap)) + "px";
});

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
    .forEach((b) => { b.dataset.view = insightsOn ? "insights" : "findings"; });
  // Signing in and the first run live where the decisions go (Needs you),
  // so a panel that is not ready yet lands there rather than on an empty
  // grid of cards.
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
  let kind = (s.status && s.status.state) || "watching";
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

function statusDotSentence() {
  const st = (state.status && state.status.status) || {};
  if (st.state === "watching" || !st.state) {
    return st.last_look_at ? `Watching · last look ${agoWords(st.last_look_at)}` : "Watching";
  }
  return (st.sentence || st.label || "Watching").replace(/\.$/, "");
}

function renderStatusDot() {
  const dot = $("#statusDot");
  if (!dot) return;
  const kind = statusDotState();
  dot.dataset.state = kind;
  dot.setAttribute("aria-label", `brAIn: ${statusDotSentence()}. Press for detail.`);
  if (chipPopFor === dot) fillStatusPop();
}

function fillStatusPop() {
  const dot = $("#statusDot");
  const rows = [`<p class="pnote">${esc(statusDotSentence())}</p>`];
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
  chipPopFor = null;
  $("#chipPop").classList.add("hidden");
}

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
  if (ev.target.closest("#chipPop")) return;
  if (chipPopFor.contains(ev.target)) return;
  closeChipPop();
});
window.addEventListener("resize", () => positionChipPop());
window.addEventListener("scroll", () => closeChipPop(), true);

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

// ------------------------------------------------------------------ cards

function jobFor(id) {
  return (state.status && state.status.jobs && state.status.jobs[id]) || {};
}

function insightFor(id) {
  return state.insights.find((i) => i.id === id);
}

const ACTIVE_STATES = ["queued", "collecting", "searching", "generating", "parsing", "fixing"];

function phaseLabel(jobState) {
  return {
    queued: "Queued…",
    collecting: "Gathering your home's data…",
    searching: "Looking up what this needs…",
    generating: "Claude is analyzing & designing…",
    parsing: "Rendering visualization…",
    fixing: "Working on the fix…",
  }[jobState] || "Working…";
}

// What the run is spending, while it is spending it.
//
// A generation is minutes of spinner, and the only thing that made it
// visible afterwards was the usage pill moving with nothing on screen
// saying which card moved it. The size is knowable the moment the prompt
// exists, so it is said then: an ad-hoc question posts the WHOLE home
// (every entity, not the category's slice), which is why one costs several
// times what a category card costs, and that is a fact worth reading
// before the answer arrives rather than inferring from a percentage later.
function jobSentNote(job) {
  if (!job || !job.prompt_chars) return "";
  const parts = [];
  // A searching run is given no entities — it is given a map and goes and
  // fetches what it needs — so it must not claim a count the snapshot path
  // would have meant literally.
  if (job.entities) parts.push(`${job.entities} entities`);
  parts.push(`~${fmtTokens(job.prompt_chars / 4)} tokens sent`);
  return parts.join(" · ");
}

// ------------------------------------------------------- insight history

// generated_at ISO → history filename stamp ("2026-07-19T08:30:00" → "…T08-30-00")
function stampOf(iso) {
  return String(iso || "").replace(/:/g, "-");
}

function fmtRun(ts) {
  const d = new Date(ts.slice(0, 10) + "T" + ts.slice(11).replace(/-/g, ":"));
  if (isNaN(d.getTime())) return ts;
  return `${shortDate(d.getTime() / 1000)}, ${fmtClock(d.getTime() / 1000)}`;
}

async function loadHistory(id) {
  if (state.history[id]) return state.history[id];
  const data = await api(`api/insight/${id}/history`).catch(() => ({ runs: [] }));
  const runs = data.runs || [];
  state.history[id] = runs;
  // fetch the run just before "latest" so highlight diffs work on the live card
  const ins = insightFor(id);
  if (ins && !state.prevLatest[id]) {
    const prev = runs.find((r) => r.ts !== stampOf(ins.generated_at));
    if (prev) {
      state.prevLatest[id] =
        await api(`api/insight/${id}/history/${prev.ts}`).catch(() => null);
    }
  }
  return runs;
}

async function viewRun(id, ts) {
  if (!ts) {
    delete state.viewing[id];
    renderIfChanged();
    return;
  }
  try {
    const data = await api(`api/insight/${id}/history/${ts}`);
    const runs = await loadHistory(id);
    const idx = runs.findIndex((r) => r.ts === ts);
    let prev = null;
    if (idx >= 0 && idx + 1 < runs.length) {
      prev = await api(`api/insight/${id}/history/${runs[idx + 1].ts}`).catch(() => null);
    }
    state.viewing[id] = { ts, data, prev };
    renderIfChanged();
  } catch (e) {
    toast(e.message);
  }
}

// ["" (latest), ts, ts, …] oldest last — the latest run's own history copy
// (same stamp as the live card) is folded into "Latest"
function historyEntries(id, insight) {
  const latestStamp = stampOf(insight.generated_at);
  return [""].concat(
    (state.history[id] || []).filter((r) => r.ts !== latestStamp).map((r) => r.ts));
}

// ⋯ › Past versions: every run this report has kept, newest first, in the
// same popover the menu used. Picking one pins the card to it (the card
// then says so, with a way back to the latest).
async function openPastVersions(id, insight, card) {
  const anchor = card && card.querySelector(".card-head .actions .btn.icon");
  if (!anchor) return;
  await loadHistory(id);
  const entries = historyEntries(id, insight);
  const cur = state.viewing[id] ? state.viewing[id].ts : "";
  const rows = entries.map((ts, i) =>
    `<button class="cardmenuitem${ts === cur ? " on" : ""}" data-i="${i}">`
    + `<span class="cmtext"><b>${esc(ts ? fmtRun(ts) : "Latest")}</b></span></button>`)
    .join("");
  setChipPop(anchor, "Past versions", entries.length > 1
    ? `<div class="cardmenu">${rows}</div>`
    : "<p>Only the latest version so far.</p>");
  $("#chipPop").querySelectorAll(".cardmenuitem").forEach((row) =>
    row.addEventListener("click", () => {
      closeChipPop();
      viewRun(id, entries[Number(row.dataset.i)] || null);
    }));
}

async function stepRun(id, insight, dir) {
  await loadHistory(id);
  const entries = historyEntries(id, insight);
  const cur = state.viewing[id] ? state.viewing[id].ts : "";
  let idx = entries.indexOf(cur);
  if (idx === -1) idx = 0;
  const next = Math.min(Math.max(idx + dir, 0), entries.length - 1);
  if (next === idx) return;
  viewRun(id, entries[next] || null);
}

// `live` decides whether this frame is offered live readings. A card
// pinned to a PAST run must not be: paging back is how you see what the
// card said in March, and pushing today's door state into March's
// visualization makes it a hybrid of that run's prose and this
// afternoon's numbers — which is the two-ages confusion in its worst
// form, because nothing on screen could tell you it had happened.
function makeFrame(insight, live = true) {
  const wrapper = el("div", "viz");
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("title", insight.title || "Insight visualization");
  frame.setAttribute("loading", "lazy");
  const frameId = `${insight.id}-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  frame.srcdoc = cardDoc(insight.html) + SIZE_SNIPPET(frameId) + LIVE_SNIPPET(frameId);
  wrapper.appendChild(frame);
  if (live) watchLive(frameId, insight);
  return wrapper;
}

function makeHistoryControls(id, insight, view) {
  const wrap = el("span", "hist");
  const entries = state.history[id] ? historyEntries(id, insight) : null;
  const older = el("button", "btn icon hstep", "‹");
  tip(older, "Older run");
  older.addEventListener("click", () => stepRun(id, insight, 1));
  // hide steppers that can't go anywhere: ‹ once history is known to end
  // here, › whenever the latest run is already showing
  if (entries) {
    const idx = Math.max(entries.indexOf(view ? view.ts : ""), 0);
    if (idx >= entries.length - 1) older.classList.add("hidden");
  }
  const sel = document.createElement("select");
  sel.className = "sel histsel";
  sel.title = "View a past run";
  const populate = () => {
    sel.textContent = "";
    historyEntries(id, insight).forEach((ts) => {
      const opt = document.createElement("option");
      opt.value = ts;
      opt.textContent = ts ? fmtRun(ts) : "Latest";
      sel.appendChild(opt);
    });
    sel.value = view ? view.ts : "";
  };
  if (state.history[id]) {
    populate();
  } else {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "Latest";
    sel.appendChild(opt);
    // lazy-load past runs on first interaction
    sel.addEventListener("focus", async () => {
      await loadHistory(id);
      populate();
    }, { once: true });
  }
  sel.addEventListener("change", () => viewRun(id, sel.value || null));
  const newer = el("button", "btn icon hstep", "›");
  tip(newer, "Newer run");
  newer.addEventListener("click", () => stepRun(id, insight, -1));
  if (!view) newer.classList.add("hidden");
  wrap.appendChild(older);
  wrap.appendChild(sel);
  wrap.appendChild(newer);
  return wrap;
}

// catInfo is null for ad-hoc "Ask" cards and insight is null until the
// answer lands, so an in-flight question has neither — `fallbackId` carries
// the job id for that case.
// Everything the card can do that isn't about what's on screen right now.
// Same popover the rest of the panel uses, so it closes the same way and only
// one is ever open — and each item gets its words, which is what six unlabelled
// glyphs never had room for.
function cardMenuButton(items) {
  const btn = el("button", "btn icon", "⋯");
  tip(btn, "More");
  btn.addEventListener("click", () => {
    if (chipPopFor === btn) { closeChipPop(); return; }
    // `items` may be a function, read at the press: a menu whose rows
    // follow a poll (Today's status line) is built once and asked then.
    const list = typeof items === "function" ? items() : items;
    const rows = list.map(([icon, label, hint], i) =>
      `<button class="cardmenuitem" data-i="${i}">`
      + (icon ? `<span class="cmicon">${esc(icon)}</span>` : "")
      + `<span class="cmtext"><b>${esc(label)}</b>`
      + `<small>${esc(hint)}</small></span></button>`).join("");
    setChipPop(btn, "", `<div class="cardmenu">${rows}</div>`);
    $("#chipPop").querySelectorAll(".cardmenuitem").forEach((row) =>
      row.addEventListener("click", () => {
        closeChipPop();
        list[Number(row.dataset.i)][3]();
      }));
  });
  return btn;
}

// "Make this an automation": what a card says the house is missing, from
// its menu. The server already offered what it could on the Proposals tab
// (`_offer_card_opportunities`) — this is the door for the rest: one it did
// not send (paused, the day's cap, a question rather than a rule) goes into
// the ask bar for a person to read and send, and a card with none still
// offers the bar with "When " in it, because a person reading a card is the
// moment they think of the rule. Never sent from here: the ask bar is where
// somebody can read what they are about to ask for.
function cardAutomationItems(shown) {
  const opps = Array.isArray(shown.opportunities) ? shown.opportunities : [];
  const items = opps.slice(0, 2).map((opp) => (opp.queued
    ? ["", "See the automation it suggested",
      `On Today: “${opp.text}”`,
      () => switchView("findings")]
    : ["", "Make this an automation",
      `“${opp.text}”${opp.why ? ` — not offered yet: ${opp.why}` : ""}`,
      () => seedAsk(opp.sentence || opp.text)]));
  if (!opps.some((opp) => !opp.queued)) {
    items.push(["", "Make an automation from this",
      "Describe it in the ask bar — brAIn replays it over your history "
      + "before it offers it", () => seedAsk("When ")]);
  }
  return items;
}

function seedAsk(text) {
  // Asking is the Ask tab's: the sentence goes into the chat's composer for
  // a person to read and send.
  switchView("terminal");
  const input = $("#chatInput");
  if (!input) return;
  input.value = text;
  input.dispatchEvent(new Event("input"));
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

// ---- a report and a finding about the same thing ----------------------
//
// A card's prose and an open finding used to tell the same story twice
// with nothing joining them: the security report said an automation
// disarmed the alarm at 4:17, and Needs you held a finding about that
// automation, and neither knew the other was there. They are linked by
// what both NAME: a finding's entity (or an entity in its evidence) that
// the card names (`entities`, derived on the server from the card's live
// list and its words), or a finding the card itself filed (its source is
// the card's id). One line each way, never the story a third time.
function caseEntities(row) {
  const out = new Set();
  if (row.entity_id) out.add(row.entity_id);
  (row.evidence || []).forEach((e) => { if (e && e.entity) out.add(e.entity); });
  return out;
}

function casesForInsight(insight) {
  if (!insight || !insight.id) return [];
  const named = new Set(Array.isArray(insight.entities) ? insight.entities : []);
  return (state.cases || []).filter((row) => {
    if (row.kind === "chore" || (row.origin || {}).store !== "findings") return false;
    if (row.source && row.source === insight.id) return true;
    return [...caseEntities(row)].some((e) => named.has(e));
  });
}

function insightForCase(row) {
  return (state.insights || []).find((ins) => casesForInsight(ins).includes(row)) || null;
}

function crossLink(lead, text, go) {
  const line = el("p", "xlink");
  line.appendChild(document.createTextNode(lead));
  const a = el("a", null, text);
  a.href = "#";
  a.addEventListener("click", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    go();
  });
  line.appendChild(a);
  return line;
}

// Land on a node and say which: the panes draw lists, so the one you
// followed a link to is scrolled to and marked for a moment.
function flashNode(node) {
  if (!node) return;
  node.scrollIntoView({ block: "center" });
  node.classList.add("xflash");
  setTimeout(() => node.classList.remove("xflash"), 1600);
}

function openCase(caseId) {
  switchView("findings");
  let node = document.querySelector(`[data-case-id="${CSS.escape(caseId)}"]`);
  if (!node || !node.offsetParent) {
    const entry = todayCards().find((c) => c.id === caseId);
    if (entry) todayState.groupOpen[entry.group] = true;
    renderFindings();
    node = document.querySelector(`[data-case-id="${CSS.escape(caseId)}"]`);
  }
  flashNode(node);
}

function openInsightCard(id) {
  switchView("insights");
  const node = document.querySelector(`#grid .card[data-id="${CSS.escape(id)}"]`);
  // A card folded into its finding (`told_in`) has no node: it opens whole.
  const folded = !node && (state.insights || []).find((i) => i && i.id === id);
  if (folded) { openModal(folded, true); return; }
  flashNode(node);
}

function makeCard(catInfo, insight, fallbackId) {
  const id = (insight && insight.id) || (catInfo && catInfo.id) || fallbackId;
  const job = jobFor(id);
  const view = insight ? state.viewing[id] : null;
  const shown = view && view.data ? view.data : insight;
  const active = !view && ACTIVE_STATES.includes(job.state);
  const disabled = !!(catInfo && catInfo.enabled === false);
  const card = el("article", "card" + (active ? " pending" : "") + (disabled ? " off" : ""));
  card.dataset.id = id;

  // head — name and icon come from the live definition (or, for an ad-hoc
  // Ask card, the live insight), never from the run being viewed: a rename
  // has to show up immediately, including on past runs
  const head = el("div", "card-head");
  head.appendChild(el("span", "cicon",
    (catInfo && catInfo.icon) || (insight && insight.icon) || (shown && shown.icon) || "✨"));
  const titles = el("div", "ctitles");
  // The line over the title says what the card is ABOUT. An asked card
  // used to say CUSTOM there — where it came from, which nobody needs
  // telling — so it is headed by its topics now (`eyebrow`, derived once
  // on the server), and the question it was asked as lives in Refine.
  const catName = catInfo ? catInfo.title
    : ((insight && insight.eyebrow) || "Your question");
  const catRow = el("div", "cat", catName);
  const asked = (shown && shown.question) || (insight && insight.question);
  if (!catInfo && asked) tip(catRow, `You asked: “${asked}”`);
  if (catInfo && catInfo.focus_overridden) {
    catRow.appendChild(el("span", "badge", "custom prompt"));
  }
  if (disabled) catRow.appendChild(el("span", "badge off", "disabled"));
  const headline = shown ? shown.title : (catInfo ? catInfo.title
    : job.clarify ? "One question first" : "Custom insight");
  // The line over the title says what the card is ABOUT; when that is the
  // title itself (a card with no headline of its own yet) it is said once
  // (1596), not cut in the eyebrow and again in bold under it.
  const sameWords = (a, b) => String(a || "").trim().toLowerCase()
    === String(b || "").trim().toLowerCase();
  if (!sameWords(catName, headline) || catRow.children.length) titles.appendChild(catRow);
  titles.appendChild(el("h3", null, headline));
  head.appendChild(titles);
  const actions = el("div", "actions");
  if (disabled) {
    const enable = el("button", "btn small", "Enable");
    enable.addEventListener("click", async () => {
      const path = catInfo.user ? `api/user_category/${id}` : `api/prompt/${id}`;
      try {
        await api(path, { method: "PUT", body: JSON.stringify({ enabled: true }) });
        await refreshStatus();
        render();
      } catch (e) { toast(e.message); }
    });
    actions.appendChild(enable);
  }
  // Two controls on a report: Ask, and ⋯ for the rest. Ask is a
  // conversation with brAIn about this report, with the report as its first
  // message ("ask should become chat — talk about it with brAIn", the
  // owner): a form asking what should change was a second, narrower way of
  // talking to brAIn. What a card's definition can change (say what should
  // be different next run, its schedule and prompt, making an asked one
  // recurring, turning it into an automation) is ⋯ › Edit.
  // Expanding is the card itself: pressing it opens it full size.
  if ((catInfo || insight) && !view) {
    const ask = el("button", "btn small cardask", "Ask");
    ask.type = "button";
    tip(ask, "Talk about this report with brAIn");
    ask.disabled = active;
    ask.addEventListener("click", (ev) => {
      ev.stopPropagation();
      askAboutReport(id, catInfo, shown || insight, ask);
    });
    actions.appendChild(ask);
  }

  const menu = [];
  if ((catInfo || insight) && !view && !active) {
    menu.push(["", "Edit", "Say what should change next time, or change its schedule and prompt",
      () => openRefine(id, catInfo, insight)]);
  }
  if (shown) {
    menu.push(["", "Share", "Copy it as a picture, or put it on a dashboard",
      () => openShare(shown)]);
  }
  if (insight && (catInfo || String(id).startsWith("custom-"))) {
    menu.push(["", "Past versions", "Read what this report said before",
      () => openPastVersions(id, insight, card)]);
  }
  if (!active && !view && (catInfo || insight)) {
    menu.push(["", "Run", "Make this report again now",
      () => generate(id, (insight && insight.question) || job.question, true)]);
  }
  // Delete is every card's — including one whose only trace is a job, so a
  // failed question can be cleared away instead of sitting there forever.
  // A still-running job is left alone: the worker would just re-register it.
  if (catInfo || insight || (fallbackId && !active)) {
    menu.push(["", "Delete", "Delete this report and its history",
      () => deleteCard(id, catInfo, catName)]);
  }
  if (menu.length) actions.appendChild(cardMenuButton(menu));
  head.appendChild(actions);
  card.appendChild(head);
  if (shown) {
    card.classList.add("opens");
    card.addEventListener("click", (ev) => {
      if (ev.target.closest("button, a, input, select, textarea, summary, .histpill")) return;
      openModal(shown, !view);
    });
  }

  if (view) {
    const pill = el("div", "histpill");
    pill.appendChild(el("span", null, `Viewing ${fmtRun(view.ts)}`));
    const back = el("button", "btn small", "Latest");
    back.addEventListener("click", () => viewRun(id, null));
    pill.appendChild(back);
    card.appendChild(pill);
  }

  // the question shows while the answer is still generating too, so an
  // in-flight "Ask" card says what it's working on
  // An answered card does not repeat its question: the title and the
  // answer are what it is for, and the question is one press away in
  // Refine. A card still working, or one that failed, has nothing else to
  // say what it is about, so it shows the question until it does.
  const question = (shown && shown.question) || job.question;
  if (question && (active || !shown)) {
    card.appendChild(el("div", "summary asking", `“${question}”`));
  }
  // brAIn's question back (`clarify` on the card's definition): the run
  // could not answer this focus from the house, so the card says what it
  // needs, in place, on every page, until the focus is edited.
  // And an asked question brAIn could not answer as asked (#2409): no
  // card was made, so its place carries brAIn's question under the one
  // that was asked, and Answer opens New insight with both.
  if (!insight && !catInfo && job.clarify && !active && !view) {
    card.appendChild(el("p", "nextstep clarify", job.clarify));
    const answer = el("button", "btn small clarifyanswer", "Answer");
    answer.type = "button";
    tip(answer, "Ask again with what brAIn needs");
    answer.addEventListener("click", (ev) => {
      ev.stopPropagation();
      // The New insight box, with what was asked and brAIn's question
      // above it: the same box a written card's Answer opens.
      openNewInsight();
      $("#newFocus").value = job.question || "";
      $("#newAsk").textContent = job.clarify;
      $("#newAsk").hidden = false;
    });
    const row = el("div", "clarifyrow");
    row.appendChild(answer);
    card.appendChild(row);
  }
  if (catInfo && catInfo.user && catInfo.clarify && !active && !view) {
    card.appendChild(el("p", "nextstep clarify", catInfo.clarify));
    const answer = el("button", "btn small clarifyanswer", "Answer");
    answer.type = "button";
    tip(answer, "Change what this card should follow");
    answer.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openUserEdit(catInfo);
    });
    const row = el("div", "clarifyrow");
    row.appendChild(answer);
    card.appendChild(row);
  }

  // body
  if (active) {
    const phase = el("div", "phase");
    phase.appendChild(el("span", "orbit"));
    phase.appendChild(el("span", null, phaseLabel(job.state)));
    const sent = jobSentNote(job);
    if (sent) phase.appendChild(el("span", "phasecost", sent));
    card.appendChild(phase);
    card.appendChild(el("div", "viz-skel"));
  } else if (shown) {
    // The card's one judgement, as one chip. The prose no longer says it
    // (a past run read from history is shown with its verdict sentence
    // taken off the same way the server does for a stored card).
    const chip = verdictChip(shown);
    if (chip) card.appendChild(chip);
    // Why, in brAIn's one sentence (the feed it could not read and since
    // when, or that its last run did not finish).
    if (shown.unchecked) card.appendChild(el("p", "nextstep unchecked", shown.unchecked));
    // The first sentence is what the card means for the household; the
    // figures behind it are one press away under Details (#1298).
    const [lead, rest] = shown.summary
      ? splitLead(view ? withoutVerdictLead(shown.summary) : shown.summary) : ["", ""];
    if (shown.summary) card.appendChild(summaryNode(lead || rest, !!lead));
    // A card that is not all fine says the one thing to do (#793).
    if (shown.next && shown.verdict && shown.verdict !== "all fine") {
      const step = el("p", "nextstep");
      step.appendChild(el("strong", null, "Next: "));
      step.appendChild(document.createTextNode(shown.next));
      card.appendChild(step);
    }
    // An all-fine card is its headline and one sentence: everything else
    // it carries (the rest of the summary, the tiles, the chart) is behind
    // the one Details fold, so the first full card on the page is never a
    // wall of figures about something that needs nobody.
    const allFine = shown.verdict === "all fine";
    let more = null;
    if ((lead && rest) || (allFine && ((shown.highlights || []).length
        || String(shown.html || "").trim()))) {
      more = el("details", "carddetails");
      more.appendChild(el("summary", null, "Details"));
      if (lead && rest) more.appendChild(el("p", null, rest));
      card.appendChild(more);
    }
    const tilesHost = allFine && more ? more : card;
    if (shown.highlights && shown.highlights.length) {
      const prevData = view ? view.prev : state.prevLatest[id];
      const prevHls = (prevData && prevData.highlights) || [];
      const hls = el("div", "highlights");
      // Tiles in even rows: four across, three for five or six (a row of
      // four over a lone fifth is the ragged shape this replaced), and two
      // on a narrow card. The count is the markup's; the widths are CSS's.
      const n = shown.highlights.filter((h) => h && h.label).length;
      hls.dataset.n = String(Math.min(n, 6));
      shown.highlights.forEach((h) => {
        if (!h || !h.label) return;
        const box = el("div", "hl" + (h.status ? ` status-${h.status}` : ""));
        const made = shown.generated_at;
        box.appendChild(el("div", "l", tileNow(h.label, made)));
        box.appendChild(el("div", "v", tileNow(h.value != null ? h.value : "—", made)));
        if (h.delta) box.appendChild(el("div", "d", tileNow(h.delta, made)));
        const prev = prevHls.find((p) => p && p.label === h.label);
        if (prev && prev.value != null) {
          box.appendChild(el("div", "prev", `prev: ${prev.value}`));
        }
        hls.appendChild(box);
      });
      tilesHost.appendChild(hls);
    }
    // A card used to end in a yes/no row for every guess the run raised.
    // Those are decisions, and decisions live on the Findings tab — the
    // same three claims were on the card, in the Memory tab, and counted
    // by neither, so answering one left the other two on screen looking
    // unanswered. The card reports; it no longer asks.
    // The finding on Needs you about the same thing, if there is one.
    const twins = view ? [] : casesForInsight(insight);
    if (twins.length) {
      card.appendChild(crossLink("Also on Needs you: ", prettyText(twins[0].claim)
        + (twins.length > 1 ? ` (and ${twins.length - 1} more)` : ""),
        () => openCase(twins[0].id)));
    }
    // An older card about the same device or system, folded under this one
    // rather than read beside it as if it were current.
    (view ? [] : foldedUnder(insight)).forEach((older) => {
      card.appendChild(crossLink(`Earlier report on this (${timeAgo(older.generated_at)}): `,
        older.title || "Report", () => openModal(older, false)));
    });
    // Behind Details on an all-fine card, and only one with a chart.
    if (!allFine) card.appendChild(makeFrame(shown, !view));
    else if (more && String(shown.html || "").trim()) more.appendChild(makeFrame(shown, !view));
    // Tags belong to the card, not to the run being viewed — editing them
    // while pinned to March's run must still change the card's tags.
    // Tags head the card (an asked card's eyebrow IS its topic tags) and
    // filter from the bar above the grid, so the chip row under every card
    // said them a second time. It is back while you edit them.
    if (insight && state.editingTags === id) {
      const tagRow = makeTagRow(insight);
      if (tagRow) card.appendChild(tagRow);
    }
    const foot = el("div", "foot");
    // One age, the one a reader asks about: when brAIn last wrote this.
    // Tokens, the reason it ran and when it runs next are Diagnostics'
    // business, not the report's. A live card still says so when its
    // readings stop arriving — a frozen number under a live chart is the
    // one thing on a report that must not pass in silence.
    const liveEnts = (!view && Array.isArray(shown.live)) ? shown.live : [];
    foot.appendChild(el("span", "cardage",
      view ? `From ${fmtRun(view.ts)}` : `Updated ${timeAgo(shown.generated_at)}`));
    if (liveEnts.length) {
      const live = el("span", "livemark", "");
      live.dataset.liveAge = id;
      live.dataset.liveN = String(liveEnts.length);
      paintLive(live);
      foot.appendChild(live);
    }
    card.appendChild(foot);
  } else if (job.state === "error") {
    const box = el("div", "errbox");
    box.appendChild(el("div", null, "Generation failed"));
    const code = el("code", null, job.error || "unknown error");
    box.appendChild(code);
    const retry = el("button", "btn small", "Try again");
    retry.style.marginTop = "10px";
    retry.addEventListener("click", () => generate(id, question, true));
    box.appendChild(retry);
    card.appendChild(box);
  } else if (!(job.clarify && !catInfo && !insight)) {
    const box = el("div", "empty");
    box.appendChild(el("div", "big", catInfo ? catInfo.icon : "✨"));
    box.appendChild(el("div", null, catInfo ? catInfo.description : ""));
    const go = el("button", "btn primary small", "Generate insight");
    go.style.marginTop = "12px";
    go.addEventListener("click", () => generate(id));
    box.appendChild(go);
    card.appendChild(box);
  }
  return card;
}

// A named button on a card's head: an icon and a word, and on a narrow
// card the icon alone (the word is hidden by a container query, and the
// tooltip and aria-label still carry it).
function cardActionButton(icon, label, hint, run) {
  const btn = el("button", "btn cardact");
  btn.type = "button";
  const glyph = el("span", "caicon", icon);
  glyph.setAttribute("aria-hidden", "true");
  btn.appendChild(glyph);
  btn.appendChild(el("span", "calabel", label));
  tip(btn, hint);
  btn.addEventListener("click", run);
  return btn;
}

// The card's one judgement (`verdict`, one of three words the server
// keeps) drawn as one chip, in words and colour both.
const VERDICT_CHIPS = {
  "all fine": ["fine", "All fine"],
  "worth a look": ["look", "Worth a look"],
  "needs action": ["act", "Needs action"],
};
function verdictChip(insight) {
  const v = VERDICT_CHIPS[String((insight && insight.verdict) || "")];
  if (v) return el("span", `vchip vchip-${v[0]}`, v[1]);
  // A check brAIn could not make — its run failed, or lacked what the
  // comparison needed — is its own state, never "All quiet" (#1578).
  return insight && insight.unchecked ? el("span", "vchip vchip-unchecked", "Couldn’t check") : null;
}
// A past run's summary as the stored card is shown: a first sentence that
// is only a verdict ("Needs action.", "Verdict: normal.") is the chip's.
const VERDICT_LEAD = /^(?:verdict:\s*[^.!?]{1,30}|needs action|all (?:fine|good|clear|normal)|normal|fine|nothing to (?:fix|do|report)|no action needed|worth a look|this needs (?:one|a) (?:change|fix))[.!]\s+(?=\S)/i;
function withoutVerdictLead(text) {
  return String(text || "").replace(VERDICT_LEAD, "");
}
// Cards the server says a newer card covers (`superseded_by`).
function foldedUnder(insight) {
  if (!insight || !insight.id) return [];
  return (state.insights || []).filter((i) => i && i.superseded_by === insight.id);
}

// The summary opens with the answer ("Yes — dehumidify first.") and the
// contract asks for exactly that, so the first sentence is set in the
// card's ink and the measurements after it go under the card's Details
// fold (#1298). A summary that is one sentence is left as it is: bolding
// the whole of it says nothing. The server splits it the same way for the
// dashboard page.
function splitLead(text) {
  const m = String(text || "").match(/^(.{3,160}?[.!?])\s+(\S[\s\S]*)$/);
  return m ? [m[1], m[2]] : ["", String(text || "")];
}

function summaryNode(text, lead) {
  const node = el("div", "summary");
  if (lead) node.appendChild(el("strong", "lead", String(text || "")));
  else node.textContent = String(text || "");
  return node;
}

// Tags a card can be found under: the model's content tags, the card's own
// category, and any hand edits — all resolved server-side (card_tags.py), so
// there is one answer to "what tags does this card have". One chip can match
// many cards: #batteries surfaces every card that found a battery problem,
// whatever category it belongs to.
function effectiveTags(i) {
  return Array.isArray(i.tags) ? i.tags : [];
}

// The tag row on a card. Read-only chips until you press ✎ — then each grows
// an ✕ and an input appears, because a tag you can delete by mis-tapping is
// worse than one you have to press twice to lose.
function makeTagRow(insight) {
  const id = insight.id;
  const editing = state.editingTags === id;
  const tags = effectiveTags(insight);
  if (!tags.length && !editing) return null;

  const row = el("div", "tagrow" + (editing ? " editing" : ""));

  const save = async (next) => {
    try {
      const res = await api(`api/card/${id}/tags`, {
        method: "PUT", body: JSON.stringify({ tags: next }) });
      insight.tags = res.tags;
      render();
    } catch (e) { toast(e.message); }
  };

  tags.forEach((t) => {
    const chip = el("span", "tagchip", `#${t}`);
    if (editing) {
      const x = el("button", "tagx", "✕");
      x.type = "button";
      tip(x, `Remove #${t} from this card`);
      x.addEventListener("click", () => save(tags.filter((o) => o !== t)));
      chip.appendChild(x);
    } else {
      chip.classList.add("clickable");
      chip.addEventListener("click", () => { state.filter = t; render(); });
    }
    row.appendChild(chip);
  });

  if (editing) {
    const form = el("form", "tagadd");
    const input = el("input", "taginput");
    input.type = "text";
    input.maxLength = 24;
    input.placeholder = "add a tag…";
    input.autocomplete = "off";
    form.appendChild(input);
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const tag = input.value.trim().replace(/^#/, "").toLowerCase();
      if (!tag || tags.includes(tag)) { input.value = ""; return; }
      save(tags.concat(tag));
    });
    row.appendChild(form);
    const done = el("button", "btn small", "Done");
    done.addEventListener("click", () => { state.editingTags = null; render(); });
    row.appendChild(done);
  } else {
    const edit = el("button", "btn icon tagedit", "✎");
    tip(edit, "Edit this card's tags");
    edit.addEventListener("click", () => { state.editingTags = id; render(); });
    row.appendChild(edit);
  }
  return row;
}

// One wrapping line above the cards: what brAIn has done for itself since
// you last looked. Every number is read off the /api/status poll that is
// already running, so it costs no request of its own — and a segment whose
// data is absent is OMITTED rather than rendered as a zero, because "no
// checks pass has finished" and "the pass found nothing" are different
// reports of the same quiet house and only one of them is news.
//
// A pass that is running says so, and says how long it has been going WHEN
// the server has done that subtraction — `elapsedLabel` answers an unknown
// elapsed with silence rather than a confident "(0s)", and the subtraction
// stays the server's so a phone with a wrong clock still reads right.
function renderToday(today) {
  const strip = $("#todayStrip");
  if (!strip) return;
  strip.textContent = "";
  const t = today || {};
  const segs = [];

  const checks = t.checks || {};
  if (checks.running) {
    segs.push(["checks", `Checks running${elapsedLabel(checks.running_for)}`, null]);
  } else if (checks.last_at) {
    const bits = [`Checks ran ${whenAt(checks.last_at)}`];
    const ran = Number(checks.ran) || 0;
    const skipped = Number(checks.skipped) || 0;
    const errored = Number(checks.errored) || 0;
    // "12 ran, 1 could not look" — a skipped check did not find nothing, and
    // it is the same check `clear_resolved` may not clear a row for.
    let part = `${ran} ran`;
    if (skipped) part += `, ${skipped} could not look`;
    if (errored) part += `, ${errored} errored`;
    bits.push(part);
    const created = Number(checks.created) || 0;
    const cleared = Number(checks.cleared) || 0;
    if (created) bits.push(`${created} new finding${created === 1 ? "" : "s"}`);
    if (cleared) bits.push(`${cleared} cleared`);
    if (checks.next_at) bits.push(`next ${whenAt(checks.next_at)}`);
    segs.push(["checks", bits.join(" · "), null]);
  }

  const base = t.baselines || {};
  if (base.running) {
    segs.push(["baselines", `Baselines rebuilding${elapsedLabel(base.running_for)}`, null]);
  } else if (base.error) {
    segs.push(["baselines", `Baselines: ${base.error}`, null]);
  } else if (base.built_at) {
    segs.push(["baselines", `Baselines rebuilt ${whenAt(base.built_at)}`, null]);
  }

  const mem = t.memory || {};
  if (mem.running) {
    segs.push(["memory", `Memory filing now${elapsedLabel(mem.running_for)}`, null]);
  } else if (mem.last_filed_at) {
    const waiting = Number(mem.waiting) || 0;
    segs.push(["memory", `Memory filed ${agoAt(mem.last_filed_at)}`
      + (waiting ? `, ${waiting} waiting` : ""), null]);
  }

  // The one segment that is a press: a problem report is a file somebody has
  // to read, and the place to read it is behind ⚙ — so say where rather than
  // making them go and find it.
  const problems = Number((t.reports || {}).since_yesterday) || 0;
  if (problems) {
    segs.push(["reports",
      `${problems} problem${problems === 1 ? "" : "s"} since yesterday`,
      openProblems]);
  }

  // Claude runs — rows a model ran for, not the checks passes beside them
  // (the checks have their own segment). It is what tells a quiet add-on
  // from a stopped one, which is why the window is said out loud rather
  // than left as "today", and why it says WHAT it counts.
  const runs = Number(t.claude_runs_24h) || 0;
  if (runs) {
    segs.push(["runs",
      `${runs} Claude run${runs === 1 ? "" : "s"} in the last day`, null]);
  }

  strip.classList.toggle("hidden", !segs.length);
  segs.forEach(([id, text, press]) => {
    const node = press ? el("button", "tseg press", text) : el("span", "tseg", text);
    node.dataset.seg = id;
    if (press) {
      node.type = "button";
      node.appendChild(el("span", "tsegwhere", "⚙ › Diagnostics"));
      node.addEventListener("click", press);
    }
    strip.appendChild(node);
  });
  // On a phone the strip is one line until asked: five segments wrapped to
  // five lines above the first card, which is a record of what brAIn did for
  // itself pushing what is waiting on you below the fold. The first segment
  // and any press stay; the rest are behind "+N more" (CSS hides it, and
  // the segments, only under the phone breakpoint — a wide screen has the
  // room for all of them on one line).
  const folded = segs.filter(([, , press], i) => i > 0 && !press).length;
  if (folded) {
    const more = el("button", "tsegmore", `+${folded} more`);
    more.type = "button";
    more.setAttribute("aria-expanded", String(strip.classList.contains("open")));
    more.addEventListener("click", () => {
      const open = strip.classList.toggle("open");
      more.setAttribute("aria-expanded", String(open));
      more.textContent = open ? "Less" : `+${folded} more`;
    });
    if (strip.classList.contains("open")) more.textContent = "Less";
    strip.appendChild(more);
  }
}

// ⚙ opens on the Diagnostics/Problems half; the section is already loaded by
// openSettings, so all this owes is putting it in front of somebody.
function openProblems() {
  openSettings();
  setTimeout(() => {
    const box = $("#probBody");
    if (box) box.scrollIntoView({ block: "center" });
  }, 60);
}

// A tile's status is the card's own claim that something deserves
// attention (the contract allows one only then), so a card with none and
// nothing on Needs you beside it is an all-clear. A card not written yet
// keeps its place: it is not a claim about anything.
const ATTENTION_STATUSES = new Set(["warning", "serious", "critical"]);
function cardNeedsSomething(ins, linkedCases) {
  if (!ins) return true;
  if (linkedCases > 0) return true;
  return (Array.isArray(ins.highlights) ? ins.highlights : [])
    .some((h) => h && ATTENTION_STATUSES.has(h.status));
}
// Stable: the cards that need something first, each half in the order it
// came in.
function attentionFirst(items, needs) {
  const loud = [];
  const quiet = [];
  items.forEach((it) => (needs(it) ? loud : quiet).push(it));
  return loud.concat(quiet);
}

// Past this many reports a search field appears above them.
const REPORT_SEARCH_AFTER = 8;

function render() {
  const s = state.status;
  if (!s) return;
  renderAuth();
  renderToday(s.today);
  // Today's status line, banner and setup card follow the poll; the queue
  // under them is repainted by the presses and fetches that move it.
  renderTodayChrome();
  if (currentView === "findings") {
    // The setup card going away is the queue's cue to appear.
    const list = $("#findList");
    if (list && list.hidden !== !$("#todaySetup").hidden) renderFindings();
  }
  syncSegNav();
  if (!s.authenticated) {
    paintCardsEmpty($("#grid"), "", "Insight cards appear here once brAIn is "
      + "signed in to Claude.");
    return;
  }

  // A search field once there are more reports than a screen or two holds.
  // It matches the headline, the summary, the eyebrow and the tags, so the
  // one-tap tag filter it replaced is a word typed instead.
  const search = $("#reportSearch");
  const many = state.insights.length > REPORT_SEARCH_AFTER;
  if (search) {
    search.hidden = !many;
    if (!many && state.query) { state.query = ""; search.value = ""; }
  }
  syncSearchBtn();
  const q = many ? String(state.query || "").trim().toLowerCase() : "";

  // cards
  const grid = $("#grid");
  grid.textContent = "";
  const matches = (i) => !q || [i.title, i.summary, i.eyebrow, i.category_title,
    ...effectiveTags(i)].some((t) => String(t || "").toLowerCase().includes(q));
  const customs = state.insights.filter((i) => i.category === "custom");
  // custom in-flight jobs that have no stored insight yet
  Object.keys(s.jobs || {}).forEach((jid) => {
    if (jid.startsWith("custom-") && !insightFor(jid) &&
        (ACTIVE_STATES.concat("error").includes(s.jobs[jid].state) ||
         s.jobs[jid].clarify)) {
      customs.unshift({ id: jid, category: "custom", category_title: "Custom", icon: "✨", virtual: true });
    }
  });
  const shown = [];
  // Folded rather than drawn: an older card a newer one covers (it rides
  // under the newer as a line), and a card that is all fine about nothing
  // changing (one "All quiet" line names them all). Never a card a search
  // found, one still running, one pinned to a past run, or one a finding on
  // Needs you is about.
  const byId = new Set(state.insights.map((i) => i.id));
  const quiet = [];
  const twinned = [];
  const folds = (i) => {
    if (!i || q || state.viewing[i.id] || ACTIVE_STATES.includes(jobFor(i.id).state)) return false;
    if (i.superseded_by && byId.has(i.superseded_by)) return true;
    // A card wholly about one open finding's device is that finding
    // (`told_in`): one item, on Needs you, with this card one press away.
    if (i.told_in && (state.cases || []).some((c) => c.id === i.told_in)) {
      twinned.push(i);
      return true;
    }
    if (i.quiet && !casesForInsight(i).length) { quiet.push(i); return true; }
    return false;
  };
  customs.forEach((i) => {
    if (i.virtual ? !!q : !matches(i)) return;
    if (!i.virtual && folds(i)) return;
    // a virtual card has no insight yet — makeCard works off the job id
    shown.push({ ins: i.virtual ? null : i, make: () => makeCard(null, i.virtual ? null : i, i.id) });
  });
  s.categories.forEach((c) => {
    const ins = insightFor(c.id);
    // not-yet-generated placeholders only clutter a search
    if (q && !(ins && matches(ins)) && !c.title.toLowerCase().includes(q)) return;
    if (ins && c.enabled !== false && folds(ins)) return;
    shown.push({ ins, make: () => makeCard(c, ins) });
  });
  // A card whose answer is "all normal" sorts below the ones that need
  // something, so the slot at the top goes to a card worth reading.
  const needs = (e) => cardNeedsSomething(e.ins, casesForInsight(e.ins).length);
  attentionFirst(shown, needs).forEach((e) => grid.appendChild(e.make()));
  // Open: a card on screen that is not all fine, a finding a card is about,
  // or anything counted on Needs you.
  const cardsOpen = twinned.length > 0
    || shown.some((e) => e.ins && (needs(e)
      || ["worth a look", "needs action"].includes(String(e.ins.verdict || ""))));
  if (quiet.length) grid.appendChild(quietLine(quiet, cardsOpen));
  if (twinned.length) grid.appendChild(twinLine(twinned));
  if (!grid.children.length) paintCardsEmpty(grid, q);
  renderSchedule();
  settleLanding();
}

// The Cards tab never opens on nothing (#1641): with no card to draw, one
// sentence says what will appear here and when, and points at Needs you
// when something is waiting there. Also what shows before the first poll
// and while signed out, so the line about how cards differ from the
// dashboard is never the whole page.
function paintCardsEmpty(grid, query, why) {
  if (!grid) return;
  grid.textContent = "";
  const box = el("div", "cardsempty");
  // The plain "no cards yet" note follows the Needs you count, which can
  // arrive after it is drawn (`syncNeedsCount` repaints it).
  if (!why && !query) box.dataset.plain = "1";
  // While the usage budget holds automatic work, that is why there are no
  // cards, and saying "brAIn writes one when something is worth a look"
  // instead hid the reason (#1820).
  const paused = !why && !query ? cardsPausedWords() : "";
  box.dataset.paused = paused;
  box.appendChild(el("p", null, why || (query
    ? "No insight card matches that search."
    : paused || "No insight cards yet. brAIn writes one when something in the house is "
      + "worth a closer look, and each card refreshes on its own schedule.")));
  if (paused) {
    const go = el("button", "btn small", "Open Model & usage");
    go.type = "button";
    go.addEventListener("click", async () => {
      await openSettings();
      showSettingsSection("usage");
    });
    box.appendChild(go);
  }
  const n = houseOpenCount(false);
  if (!why && !query && n > 0) {
    // The one open thing by its own words, where the lists have it.
    const claim = n === 1 ? openClaim() : "";
    if (claim) box.appendChild(el("p", "cardsopen", `Open on Needs you: ${prettyText(claim)}`));
    const go = el("button", "btn small",
      claim ? "See it on Needs you"
        : n === 1 ? "See the one thing on Needs you" : `See the ${n} things on Needs you`);
    go.type = "button";
    go.addEventListener("click", () => switchView("findings"));
    box.appendChild(go);
  }
  grid.appendChild(box);
}

// The words of the one counted thing on Needs you, when it is a case or a
// finding with a claim of its own; "" otherwise.
function openClaim() {
  if (!todayListsLoaded()) return "";
  const counted = todayCards().filter((c) => c.counted !== false && c.group !== "waiting");
  if (counted.length !== 1) return "";
  const id = counted[0].id;
  const kase = (state.cases || []).find((c) => c.id === id);
  if (kase && kase.claim) return String(kase.claim).replace(/\.$/, "") + ".";
  const f = (state.findings || []).find((x) => `f:${x.ts}` === id);
  return f && f.text ? String(f.text).replace(/\.$/, "") + "." : "";
}

// The Cards empty state's sentence while automatic insights are paused for
// usage — the budget the owner set, or Claude's own limit in "No limit" mode
// — with when they start again; "" when nothing holds them.
function cardsPausedWords() {
  const u = (state.status && state.status.usage) || {};
  const limited = usageRateLimited(u);
  if (!u.blocked && !limited) return "";
  const until = limited ? u.rate_limited_until : u.resets_at;
  const at = until && until * 1000 > Date.now() ? ` until ${fmtClock(until)}` : "";
  return (u.no_limit
    ? `No insight cards yet: automatic insights are paused${at} because Claude's usage limit is reached.`
    : `No insight cards yet: automatic insights are paused${at} because they have used `
      + "the share of your Claude usage you gave them.");
}

// The panel lands on the insight cards, but never on "No insight cards yet"
// while something waits on Needs you (#1742): the first thing on screen is
// what needs the person. Decided once, when both answers are in (the cards
// and the Needs you lists), and only while nobody has switched view: a
// person who opens Cards themselves stays there, with the note's press to
// Needs you under it.
function settleLanding() {
  if (!landingOpen || currentView !== "insights") return;
  const s = state.status;
  const grid = $("#grid");
  if (!s || !s.authenticated || !grid || !state.insightsLoaded) return;
  const only = grid.children.length === 1 ? grid.firstElementChild : null;
  if (!only || only.dataset.plain !== "1") {
    // A card on screen is a landing; "Loading insight cards…" is not yet.
    if (grid.querySelector(":scope > :not(.cardsempty)")) landingOpen = false;
    return;
  }
  const n = state.needsCount || 0;
  if (!n && !todayListsLoaded()) return;
  landingOpen = false;
  if (n) switchView("findings");
}

// Every card that is all fine about nothing changing, as one short list:
// each name opens that card. A card about nothing is still the house's
// answer, but four of them took the screen from the one that needed action.
// "All quiet" is said only when nothing is open — no card here that is
// worth a look and nothing on Needs you — or the line under a "Worth a look"
// card and a "2 things need you" banner contradicts both (#1189). Each card
// is named by what it is about (its label, the question asked, the report's
// name), never by its headline: a headline here is "Nothing unusual",
// which as a link says nothing about what it opens.
//
// A row is named by where its name came from, never by what somebody typed:
// a recurring card by its label (a person named it), an asked card by the
// title its own run wrote. An asked card's `question` is the words that
// asked it — from Ask's "Save as report" that is one turn of a chat ("ok
// and the plug", half a sentence about an earlier one), which as a name
// says nothing. Under the name, one line saying why it is quiet: the
// card's own first sentence, its answer.
function quietName(c) {
  const label = String(c.category_title || "").trim();
  if (label && label !== "Custom" && c.category !== "custom") return label;
  return String(c.title || "").trim() || String(c.eyebrow || "").trim() || "Report";
}

function insightLinkList(head, cards, name, open) {
  const box = el("div", "quietline");
  box.appendChild(el("strong", null, head));
  const list = el("ul", "quietlist");
  cards.forEach((c) => {
    const li = el("li");
    const a = el("button", "quietname", prettyText(name(c)));
    a.type = "button";
    a.dataset.id = c.id;
    a.addEventListener("click", () => open(c));
    li.appendChild(a);
    list.appendChild(li);
  });
  box.appendChild(list);
  return box;
}

// The head is the fold's whole summary, and it is made of the house's own
// state and nothing a run wrote: how many reports it folds, when brAIn
// last looked, and how many things are open on Needs you. A card's summary
// sentence once stood under each name, and a card saved from a chat could
// carry a note about how the reply was put together there, under "All
// quiet" while a fault was open; the names alone open the cards.
// "All quiet" only while nothing is open by any count: the lists' own
// (`needsCount`), the server's (`serverNeeds`), so the line drawn before
// the lists land never says it over an open finding, and the problems the
// health verdict found with brAIn itself (`faults_open`, #2238).
function houseOpenCount(cardsOpen) {
  return Math.max(state.needsCount || 0, state.serverNeeds || 0, cardsOpen ? 1 : 0);
}

// null until the first health verdict exists: nothing is known about
// brAIn itself yet, so the line does not say "All quiet" over it.
function faultsOpen() {
  const n = (state.status || {}).faults_open;
  return n == null ? null : Number(n) || 0;
}

function quietHead(n, cardsOpen) {
  const count = `${n} report${n === 1 ? "" : "s"}`;
  const open = houseOpenCount(cardsOpen);
  const faults = faultsOpen();
  const look = ((state.status || {}).status || {}).last_look_at;
  if (!open && faults === 0) {
    return "All quiet: nothing open" + (look ? `, last checked ${agoWords(look)}` : "") + ` (${count})`;
  }
  const counted = [];
  if (state.needsCount || state.serverNeeds) {
    counted.push(`${open === 1 ? "1 thing is" : `${open} things are`} open on Needs you`);
  }
  if (faults) {
    counted.push(`${faults === 1 ? "1 problem" : `${faults} problems`} with brAIn itself`);
  }
  return `Also checked, nothing new: ${count}` + (counted.length ? `; ${counted.join(", ")}` : "");
}

function quietLine(cards, cardsOpen) {
  const box = insightLinkList(quietHead(cards.length, cardsOpen),
    cards, quietName, (c) => openModal(c, true));
  box.dataset.quiet = String(cards.length);
  box.dataset.cardsOpen = cardsOpen ? "1" : "";
  return box;
}

// The count can land after the line was drawn: its head follows it.
function syncQuietHead() {
  const box = document.querySelector("#grid > .quietline[data-quiet]");
  const head = box && box.querySelector(":scope > strong");
  if (head) head.textContent = quietHead(Number(box.dataset.quiet) || 0, box.dataset.cardsOpen === "1");
}

// Every card that is one open finding's story, as one list: each name
// opens the finding on Needs you, where the card is linked from.
function twinLine(cards) {
  return insightLinkList("On Needs you", cards,
    (c) => c.title || c.category_title || "Report", (c) => openCase(c.told_in));
}

// One compact list of every recurring card: when it runs, when it last did,
// when it next will, and a switch. All of it is the category status the poll
// already carries (`next_due` is the scheduler's own readback and
// `refresh_hold` its reason for waiting), so nothing here is a second
// derivation of when a card is due.
function schedCadence(c) {
  if (Array.isArray(c.schedule) && c.schedule.length) return `at ${c.schedule.join(", ")}`;
  const hours = c.refresh_hours != null ? c.refresh_hours : (state.status || {}).refresh_hours;
  return hours > 0 ? `every ${Math.round(hours)} h` : "by hand";
}
function schedLast(c) {
  const job = c.job || {};
  if (ACTIVE_STATES.includes(job.state)) return "running now";
  if (job.state === "error") return "failed" + (c.generated_at ? ` (last good ${timeAgo(c.generated_at)})` : "");
  return c.generated_at ? timeAgo(c.generated_at) : "not yet";
}
// Not `timeUntil`: a second function of that name further down is the one that
// wins, and it speaks in "tomorrow" — a list of next runs wants the hour.
function schedIn(epochS) {
  const mins = Math.round((epochS * 1000 - Date.now()) / 60000);
  if (mins < 2) return "due now";
  if (mins < 60) return `in ${mins} min`;
  if (mins < 48 * 60) return `in ${Math.round(mins / 60)} h`;
  return `in ${Math.round(mins / 1440)} d`;
}
function schedNext(c) {
  if (c.enabled === false) return "off";
  if (c.refresh_hold && c.refresh_hold.why) return `waiting — ${c.refresh_hold.why}`;
  return c.next_due ? schedIn(c.next_due) : "by hand";
}
// What the schedule runs, in words: "Two daily cards are on", "One card is
// on, two are off", "Every card is off" — never a bare "2 of 2 on".
const SCHED_NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven",
  "Eight", "Nine", "Ten", "Eleven", "Twelve"];
function schedRhythm(c) {
  if (Array.isArray(c.schedule) && c.schedule.length) return "";
  const hours = c.refresh_hours != null ? c.refresh_hours : (state.status || {}).refresh_hours;
  if (Math.round(hours) === 24) return "daily";
  if (Math.round(hours) === 168) return "weekly";
  return "";
}
function schedSummary(cats) {
  if (!cats.length) return "";
  const on = cats.filter((c) => c.enabled !== false);
  const off = cats.length - on.length;
  if (!on.length) return off === 1 ? "The one card is off" : "Every card is off";
  const word = (n) => SCHED_NUMBERS[n] || String(n);
  const rhythms = new Set(on.map(schedRhythm));
  const kind = rhythms.size === 1 ? [...rhythms][0] : "";
  const lead = `${word(on.length)} ${kind ? kind + " " : ""}card${on.length === 1 ? " is" : "s are"} on`;
  if (!off) return lead;
  return `${lead}, ${word(off).toLowerCase()} ${off === 1 ? "is" : "are"} off`;
}
function renderSchedule() {
  const row = $("#schedRow");
  const list = $("#schedList");
  if (!row || !list) return;
  const cats = ((state.status || {}).categories || []);
  row.hidden = !cats.length;
  $("#schedCount").textContent = schedSummary(cats);
  list.textContent = "";
  cats.forEach((c) => {
    const item = el("div", "scheditem" + (c.enabled === false ? " off" : ""));
    const name = el("button", "schedname", `${c.icon || "✨"} ${c.title}`);
    name.type = "button";
    tip(name, "Edit this card");
    name.addEventListener("click", () => openEdit(c));
    item.appendChild(name);
    [["Runs", schedCadence(c)], ["Last", schedLast(c)], ["Next", schedNext(c)]].forEach(([k, v]) => {
      const cell = el("span", "schedcell");
      cell.appendChild(el("span", "schedkey", k));
      cell.appendChild(el("span", null, v));
      item.appendChild(cell);
    });
    const label = el("label", "schedtog");
    const box = el("input", "tog");
    box.type = "checkbox";
    box.checked = c.enabled !== false;
    box.setAttribute("aria-label", `${c.title} on or off`);
    box.addEventListener("change", async () => {
      box.disabled = true;
      try {
        await api(c.user ? `api/user_category/${c.id}` : `api/prompt/${c.id}`,
          { method: "PUT", body: JSON.stringify({ enabled: box.checked }) });
        await refreshStatus();
        render();
      } catch (e) {
        box.checked = !box.checked;
        box.disabled = false;
        toast(e.message);
      }
    });
    label.appendChild(box);
    item.appendChild(label);
    list.appendChild(item);
  });
}

// Rebuild only when something meaningful changed (avoid iframe reloads)
let lastRenderKey = "";
function renderIfChanged() {
  const s = state.status;
  const key = JSON.stringify({
    auth: s && [s.authenticated, s.auth_check.state, s.auth_source],
    // Asking for the sign-in screen is state this render reads, so it has
    // to be in the key. Without it, opening the screen over a credential
    // that already exists changes none of the three auth fields above —
    // and neither does signing in again successfully, so the screen went
    // up and never came down. Which is the failure in the one case the
    // screen was added for.
    signIn: state.showSignIn,
    jobs: s && s.jobs,
    // a card pinned to a past run keys on that run, not generated_at — the
    // poll loop must not clobber it when the latest regenerates elsewhere
    gen: state.insights.map((i) => i.id
      + (state.viewing[i.id] ? "@" + state.viewing[i.id].ts : i.generated_at)
      + ":t" + effectiveTags(i).join(",")),
    view: Object.keys(state.viewing).map((k) => k + state.viewing[k].ts),
    cats: s && s.categories.map((c) =>
      [c.id, c.title, c.icon, c.enabled, c.focus_overridden, c.refresh_hours,
       c.schedule,
       // The hold is rendered in the foot, so it has to be in the key or a
       // card that started waiting says "next in 3 h" until something
       // unrelated repaints. Its REASON only — the store re-stamps `at` on
       // every scheduler pass that holds, and keying on that would reload
       // every card's iframe every few minutes.
       c.refresh_hold ? c.refresh_hold.why : ""]),
    tagEdit: state.editingTags,
    // A card's "Also on Needs you" line reads the cases, which arrive on
    // their own fetch — often after the cards are drawn.
    twins: state.insights.map((i) => casesForInsight(i).map((c) => c.id + c.claim).join(",")),
    // What is folded: the "All quiet" line and the older cards under a newer.
    folds: state.insights.map((i) => [i.id, i.quiet, i.superseded_by, i.verdict]),
    paused: s && [s.settings && s.settings.auto_enabled, s.usage && s.usage.blocked],
    usage: s && s.usage && [s.usage.used_percent, s.usage.resets_at],
    // The Today strip is rendered by `render`, so what it reads has to be in
    // the key — otherwise a checks pass finishing while somebody is looking
    // changes nothing on screen until the next unrelated repaint.
    today: s && s.today,
    // Today's status line, brief link and setup card.
    status: s && [s.status, s.brief, s.first_look_done, obState.onboarded],
    query: state.query,
  });
  if (key !== lastRenderKey) {
    lastRenderKey = key;
    render();
  }
}

// ------------------------------------------------------------------ actions

// `inPlace` regenerates an asked card as itself. Without it, handing a
// question over is asking it afresh — which is what the ask bar means,
// and what Regenerate used to do by accident: a second card with the
// same answer, the first left where it was.
async function generate(categoryOrId, question, inPlace = false) {
  try {
    const custom = !!(categoryOrId && categoryOrId.startsWith("custom-"));
    const body = custom && (inPlace || !question)
      ? { id: categoryOrId, question: question || "" }
      : question
        ? { question }
        : { category: categoryOrId };
    const res = await api("api/generate", { method: "POST", body: JSON.stringify(body) });
    // The interpreter read the sentence (`interpret`) and may have sent it
    // more than one way at once. `routes` is what it read; every key below
    // is where each part landed, and each says so in its own words.
    if (res && Array.isArray(res.routes)) {
      showRouted(res);
      if ((res.queued || []).length) { await refreshStatus(); fastPoll(); }
      return;
    }
    // "learn about the boiler" isn't a card — the server routed it to a study
    // session instead, and there is nothing on the dashboard to wait for.
    if (res && "learning" in res) {
      toast(res.learning
        ? `Studying ${res.learning} — it runs in the background; what it finds `
          + "lands in Memory and Findings"
        : "Studying whatever brAIn knows least about — check Memory shortly");
      return;
    }
    // "when the guests leave…" is not a question about the house, so it never
    // becomes a card. It goes to the same queue the `brain.intent` service
    // writes to, and what comes back is a card on Proposals — including when
    // brAIn will not arm it, because a sentence somebody typed always gets an
    // answer. Naming where to look is the whole toast: nothing appears here.
    // "design my evening for the living room" is a room, not a question.
    // A refusal comes back on the request (composing is deterministic and
    // costs one fetch) and an offer does not, because naming the four is
    // a Claude run and a request cannot wait on one.
    if (res && ("scenes" in res || (res.refused && "area" in res))) {
      // The server says which it is doing: offering them, or (with brAIn
      // acting without asking) writing them now. "Nothing runs until you
      // accept it" over scenes being written was the toast lying.
      toast(res.refused
        ? res.refused
        : res.say || `Designing four scenes for the ${res.scenes} — ${res.lights} `
          + "lights. They land on Today in a moment, with a preview.");
      return;
    }
    if (res && "intent" in res) {
      toast(res.intent_say || ("Working out what that means — it lands on "
        + "Today in a moment. Nothing runs until you accept it."));
      return;
    }
    await refreshStatus();
    fastPoll();
  } catch (e) {
    toast(e.message);
  }
}

// What the interpreter did with one sentence, said once. The parts are the
// same toasts the ask bar's patterns always produced, joined, plus the two
// the patterns never had: a fact kept, and a "why" being looked into.
function showRouted(res) {
  const said = [];
  if ((res.queued || []).length) said.push("Making a card for that");
  // A conversation, not a question about the house: it goes to Ask, where
  // its answer is a chat reply and never a card (#1083).
  if (res.chat) askAbout(res.chat, null, res.chat);
  if ("intent" in res) {
    said.push(res.intent_say
      ? res.intent_say.replace(/\.$/, "")
      : "working out the automation — it lands on Today, and nothing runs "
        + "until you accept it");
  }
  if ("learning" in res) {
    said.push(res.learning ? `studying ${res.learning} in the background`
      : "studying what brAIn knows least about");
  }
  if ((res.remembered || []).length) said.push("kept that in memory");
  if ("scenes" in res) {
    said.push(res.say ? res.say.replace(/\.$/, "")
      : `designing four scenes for the ${res.scenes}`);
  }
  if (res.refused) said.push(res.refused);
  if (res.explain) {
    said.push("looking into why");
    watchExplain(res.explain);
  }
  if (said.length) {
    const text = said.join("; ");
    toast(text.charAt(0).toUpperCase() + text.slice(1) + ".");
  }
}

// A why-answer, polled until it lands. One at a time: a second question
// replaces the first, because the block under the bar is one answer.
let explainWatch = null;
async function watchExplain(id) {
  const box = $("#askExplain");
  if (!box) return;
  explainWatch = id;
  box.classList.remove("hidden");
  box.replaceChildren(el("p", "askexplain-wait", "Looking into why…"));
  for (let i = 0; i < 120 && explainWatch === id; i++) {
    let got = null;
    try {
      got = await api(`api/explain/${encodeURIComponent(id)}`);
    } catch (e) {
      got = { state: "error", answer: e.message };
    }
    if (got && got.state !== "running") {
      if (explainWatch === id) renderExplain(box, got);
      return;
    }
    await new Promise((r) => setTimeout(r, 2000));
  }
}

function renderExplain(box, got) {
  const head = el("div", "askexplain-head");
  head.append(el("b", null, got.question || "Why"));
  const close = el("button", "btn small ghost", "✕");
  tip(close, "Close this answer");
  close.type = "button";
  close.addEventListener("click", () => {
    explainWatch = null;
    box.classList.add("hidden");
    box.replaceChildren();
  });
  head.append(close);
  const body = [head, el("p", "askexplain-answer", got.answer || "")];
  if ((got.cited || []).length) {
    const list = el("ul", "askexplain-cited");
    got.cited.forEach((c) => list.append(el("li", null, c)));
    body.push(list);
  }
  if (got.offer) {
    // The change is the NEXT turn, not this one: it fills the bar and the
    // person sends it, which is the card menu's "Make this an automation".
    const next = el("button", "btn small", got.offer);
    next.type = "button";
    tip(next, "Put this in the question bar to ask for it");
    next.addEventListener("click", () => seedAsk(got.offer));
    body.push(next);
  }
  box.replaceChildren(...body);
}

// One ✕ for every kind of card, and it means the same thing for all of them:
// gone. brAIn proposes the cards a given home should have, so the way to get
// one back is to ask for it again — not to fish it out of a graveyard.
async function deleteCard(id, catInfo, name) {
  const label = name || (catInfo && catInfo.title) || "this card";
  if (!window.confirm(
    `Delete “${label}” and its history? This can't be undone — ask for it `
    + "again any time and brAIn will build it fresh.")) return;
  try {
    await api(`api/card/${id}`, { method: "DELETE" });
    delete state.viewing[id];
    delete state.history[id];
    delete state.prevLatest[id];
    await Promise.all([refreshStatus(), refreshInsights()]);
    render();
    toast("Card deleted");
  } catch (e) {
    toast(e.message);
  }
}

// A question the ask bar made a card of that turned out not to be about
// the house is answered in Ask instead (#1135): no card, and one toast
// saying where the answer is. Jobs already handed over when the page
// loaded were said by the page that asked.
const handedToChat = new Set();
let handoffPrimed = false;
// A New insight this page asked for that brAIn could not make from the
// house comes back as a question, kept on the card (`clarify`, drawn on
// it for every page): the page that pressed Create also opens the card's
// edit box at once, with what was typed and the question above it.
const askedHere = new Set();
function noteClarifyQuestions() {
  const cats = (state.status && state.status.categories) || [];
  cats.forEach((cat) => {
    if (!cat.clarify || !askedHere.has(cat.id)) return;
    askedHere.delete(cat.id);
    openUserEdit(cat);
  });
}

function noteChatHandoffs() {
  const jobs = (state.status && state.status.jobs) || {};
  Object.entries(jobs).forEach(([jid, j]) => {
    if (!j || !j.to_chat || handedToChat.has(jid)) return;
    handedToChat.add(jid);
    if (!handoffPrimed) return;
    if (j.to_chat === "from_chat") {
      toast("That was not about the house, so no report was made — it stays in Ask.");
      return;
    }
    toast("That was not about the house, so brAIn answered it in Ask.", null, {
      label: "Open",
      run: () => {
        switchView("terminal");
        chatReconnect(j.to_chat);
        askShow("chat");
      },
    });
  });
  handoffPrimed = true;
}

// `fresh`: the answer must be read now rather than from the server's copy
// (`server._status_read`), for a change made outside this page, such as a
// sign-in finishing.
async function refreshStatus(fresh) {
  state.status = await api(fresh ? "api/status?fresh=1" : "api/status");
  // A new note shows as a count on the Notes segment within a minute.
  if (Date.now() - notesState.at > NOTES_POLL_MS) refreshNotes();
  noteChatHandoffs();
  noteClarifyQuestions();
  renderIfChanged();
  // The folded line's head counts brAIn's own problems, which the render
  // key does not carry either.
  syncQuietHead();
  // The dot reads the status line's own state, which the render key above
  // does not carry, so it is repainted on every poll — one attribute.
  renderStatusDot();
  paintVersion();
  // The empty Cards note says why there are none, and the budget pause it
  // may name starts and ends on this poll.
  const grid = $("#grid");
  const note = grid && grid.children.length === 1 ? grid.firstElementChild : null;
  if (note && note.dataset.plain === "1" && note.dataset.paused !== cardsPausedWords()) {
    paintCardsEmpty(grid, "");
  }
}

// The version under the logo (`#versionChip`): one link to this release's
// entry in the changelog. GitHub's anchor for "## 2.18.5" is "2185", the
// heading with its dots dropped; a version that is not a number ("dev")
// links to the top of the file. It says the number and nothing else: a
// pending restart is Today's status line and one Diagnostics row, and a red
// "restart needed" beside the number repeated it on every ⚙ screen (#1819).
// What's new still says which changes wait for the restart.
const CHANGELOG_URL = "https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/brain/CHANGELOG.md";

function paintVersion() {
  const a = $("#versionChip");
  const text = $("#versionText");
  if (!a || !text) return;
  const s = state.status || {};
  let v = String(s.version || "").trim();
  if (!v) v = text.textContent.trim().replace(/^v/, "").replace(/ ·.*$/, "");
  if (!v || v.includes("{{")) return;
  text.textContent = "v" + v;
  a.href = CHANGELOG_URL + (/^\d+(\.\d+)*$/.test(v) ? "#" + v.replace(/\./g, "") : "");
  a.title = `What changed in brAIn ${v}`;
  a.setAttribute("aria-label", `brAIn ${v}: what's new (the changelog)`);
  const bar = $("#barVersion");
  if (bar) {
    bar.querySelector(".vertext").textContent = "v" + v;
    bar.href = a.href;
    bar.title = a.title;
    bar.setAttribute("aria-label", a.getAttribute("aria-label"));
  }
}

// What's new: the version opens the release notes INSIDE the panel, read
// off the Supervisor (`/api/changelog`) — the owner wants to read them
// without leaving Home Assistant. The link's own href (GitHub) stays, so a
// middle-click or a page with no script still reaches the published file,
// and it is the fallback the dialog offers when the notes will not come.
// The releases newer than the one this browser last read are marked "New"
// (in words — a colour alone is the design system's own refusal), and a
// restart Home Assistant still owes is said above them, because some of
// what the notes describe arrives only when it happens.
const WHATS_NEW_SEEN = "brain.whatsnew.seen";
const WHATS_NEW_SHOWN = 12;

function versionNewer(a, b) {
  const pa = String(a || "").split(".").map((n) => parseInt(n, 10) || 0);
  const pb = String(b || "").split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d > 0;
  }
  return false;
}

function whatsNewRelease(sec, seen) {
  const fresh = !!seen && versionNewer(sec.version, seen);
  const box = el("section", "wnrel" + (fresh ? " new" : ""));
  box.dataset.version = sec.version;
  const head = el("h3", "wnhead", "v" + sec.version);
  if (fresh) head.appendChild(el("span", "wnnew", "New"));
  box.appendChild(head);
  const body = el("div", "wntext");
  // `mdToHtml` escapes before it emits anything, so the notes are text.
  body.innerHTML = mdToHtml(sec.text || "");
  box.appendChild(body);
  return box;
}

async function openWhatsNew() {
  const body = $("#whatsNewBody");
  const restart = $("#whatsNewRestart");
  body.textContent = "Loading…";
  const integ = (state.status || {}).integration || {};
  restart.hidden = integ.restart_pending !== true;
  restart.textContent = restart.hidden ? "" :
    "Some of these changes take effect only after Home Assistant restarts "
    + "(Settings › System › Restart)"
    + (integ.loaded ? `; it is still running ${integ.loaded}.` : ".");
  openBox("#whatsNewModal");
  let data;
  try {
    data = await api("api/changelog");
  } catch (e) {
    data = { sections: [], error: e.message };
  }
  const sections = data.sections || [];
  body.textContent = "";
  if (!sections.length) {
    body.appendChild(el("p", "wnerror",
      (data.error || "brAIn could not read the release notes.")
      + " They are also published online."));
    const a = el("a", "btn wnfallback", "Open the release notes");
    a.href = $("#versionChip").href || CHANGELOG_URL;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    body.appendChild(a);
    return;
  }
  const seen = prefGet(WHATS_NEW_SEEN) || "";
  let shown = 0;
  const more = () => {
    const next = sections.slice(shown, shown + WHATS_NEW_SHOWN);
    next.forEach((sec) => moreBtn.before(whatsNewRelease(sec, seen)));
    shown += next.length;
    moreBtn.hidden = shown >= sections.length;
  };
  const moreBtn = el("button", "btn wnmore", "Show older releases");
  moreBtn.type = "button";
  moreBtn.addEventListener("click", more);
  body.appendChild(moreBtn);
  more();
  // Read now: what is marked new is what arrived since this moment.
  prefSet(WHATS_NEW_SEEN, sections[0].version);
}

for (const link of [$("#versionChip"), $("#barVersion")]) link.addEventListener("click", (ev) => {
  // A modified press keeps the link's own meaning (a new tab, a window).
  if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || ev.button) return;
  ev.preventDefault();
  openWhatsNew();
});
$("#whatsNewClose").addEventListener("click", () => closeBox("#whatsNewModal"));
$("#whatsNewModal").addEventListener("click", (ev) => {
  if (ev.target === $("#whatsNewModal")) closeBox("#whatsNewModal");
});

async function refreshInsights() {
  const data = await api("api/insights");
  const prev = state.insights;
  state.insights = data.insights || [];
  state.insightsLoaded = true;
  // a regenerated insight invalidates its cached history/diff data
  state.insights.forEach((i) => {
    const old = prev.find((p) => p.id === i.id);
    if (old && old.generated_at !== i.generated_at) {
      delete state.history[i.id];
      delete state.prevLatest[i.id];
    }
  });
}

function anyActive() {
  const jobs = (state.status && state.status.jobs) || {};
  return Object.values(jobs).some((j) =>
    ACTIVE_STATES.includes(j.state));
}

function fastPoll() {
  clearTimeout(state.pollTimer);
  const tick = async () => {
    const hadActive = anyActive();
    await refreshStatus().catch(() => {});
    if (hadActive && !anyActive()) {
      // A run just finished. Both lists can have changed — an insight run
      // rewrites its card AND may have turned up a problem — and neither
      // fetch depends on the other, so don't pay for them in series.
      await Promise.all([
        refreshInsights().catch(() => {}),
        refreshToday(),
      ]);
      if (currentView === "findings") renderFindings();
    } else if (state.status) {
      updateFindBadge(state.status.findings_open);
    }
    renderIfChanged();
    refreshOpenSettings();
    state.pollTimer = setTimeout(tick, anyActive() ? 2500 : 20000);
  };
  state.pollTimer = setTimeout(tick, 2500);
}

// ------------------------------------------------------------------ modal

// `live` for `makeFrame`'s reason: expanding a card pinned to a past run
// must not overlay today's readings on March's visualization.
function openModal(insight, live = true) {
  $("#modalIcon").textContent = insight.icon || "✨";
  $("#modalTitle").textContent = insight.title || "";
  const frame = $("#modalFrame");
  const frameId = `modal-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  // A reused element keeps the last card's height until this one reports.
  frame.style.height = "";
  frame.srcdoc = cardDoc(insight.html) + SIZE_SNIPPET(frameId) + LIVE_SNIPPET(frameId);
  openBox("#modal");
  // The expanded view is where a live card is most worth being live —
  // it is the one you sit and watch. `#modalFrame` is a reused element
  // rather than a rebuilt one, so it stays in the DOM after the modal
  // closes; `liveTick`'s visibility test is what stops it being polled
  // for the rest of the session.
  if (live) watchLive(frameId, insight);
}

$("#modalClose").addEventListener("click", () => closeBox("#modal"));
$("#modal").addEventListener("click", (ev) => {
  if (ev.target === $("#modal")) closeBox("#modal");
});
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    closeChipPop();
    document.querySelectorAll(".modal.open").forEach((m) => m.classList.remove("open"));
    syncModalLock();
  }
});

// ------------------------------------------------------ prompt edit modal

// "07:00, 19:00" ⇄ ["07:00","19:00"]. Returns null for empty, undefined
// (after a toast) when a chunk isn't a valid HH:MM time.
function parseTimes(text) {
  const chunks = String(text || "").split(/[,\s]+/).filter(Boolean);
  if (!chunks.length) return null;
  const out = [];
  for (const c of chunks) {
    const m = c.match(/^([01]?\d|2[0-3]):([0-5]\d)$/);
    if (!m) {
      toast(`“${c}” isn't a time — use 24h HH:MM, e.g. 07:00, 19:00`);
      return undefined;
    }
    const norm = `${m[1].padStart(2, "0")}:${m[2]}`;
    if (!out.includes(norm)) out.push(norm);
  }
  return out.sort();
}

function timesToText(schedule) {
  return Array.isArray(schedule) ? schedule.join(", ") : "";
}

// "default" placeholder on interval inputs shows the CURRENT effective
// default (⚙ Settings override, else the add-on configuration).
function defaultHoursPlaceholder(input) {
  const s = state.status;
  const hours = s && s.refresh_hours;
  input.placeholder = hours != null
    ? (hours > 0 ? `default: ${Math.round(hours)}h` : "default: off")
    : "default";
}

let editCatId = null;

function openEdit(cat) {
  editCatId = cat.id;
  $("#editIcon").textContent = cat.icon || "✨";
  $("#editTitle").textContent = `${cat.title} — edit card`;
  $("#editDesc").textContent = cat.description || "";
  $("#editName").value = cat.title || "";
  $("#editName").placeholder = cat.default_title || "Card name";
  $("#editIconIn").value = cat.icon || "";
  $("#editIconIn").placeholder = cat.default_icon || "✨";
  $("#editFocus").value = cat.focus || "";
  $("#editEnabled").checked = cat.enabled !== false;
  $("#editHours").value = cat.refresh_hours == null ? "" : cat.refresh_hours;
  defaultHoursPlaceholder($("#editHours"));
  $("#editTimes").value = timesToText(cat.schedule);
  const overridden = cat.focus_overridden || cat.renamed || cat.enabled === false
    || cat.refresh_hours != null || (cat.schedule && cat.schedule.length);
  $("#editReset").classList.toggle("hidden", !overridden);
  // Closed, and emptied: the dialog is one element reused for every card,
  // so a prompt left open from the last one would greet this card with
  // another card's blocks — the same trap `setChatFinding` clears.
  $("#editPrompt").hidden = true;
  $("#editPromptSections").textContent = "";
  $("#editPromptText").value = "";
  openBox("#editModal");
}

// The whole prompt, rebuilt rather than replayed. Half the blocks in it
// are live — the findings block, what brAIn has measured, what this card
// said last time — so showing a stored copy of what produced the card on
// screen would be showing a house that has moved on. What somebody
// iterating needs is "what goes out if I press Save & regenerate",
// and that is what this asks for.
async function loadPromptView() {
  const box = $("#editPrompt");
  const secs = $("#editPromptSections");
  const text = $("#editPromptText");
  box.hidden = false;
  $("#editShowPrompt").disabled = true;
  secs.textContent = "";
  text.value = "";
  $("#editPromptSize").textContent = "Building it…";
  try {
    const d = await api(`api/prompt/${editCatId}/preview`);
    secs.innerHTML = (d.sections || []).map((sec) =>
      `<div class="psec"><span class="pname${sec.yours ? " pmine" : ""}">`
      + `${esc(sec.name)}</span>`
      + `<span class="pwhat">${esc(sec.what || "")}</span>`
      + `<span class="psize">${sec.chars ? fmtChars(sec.chars) : "—"}</span></div>`
    ).join("");
    text.value = d.system + "\n\n" + d.prompt;
    // `~` on the token figure everywhere it appears: it is derived from a
    // character count, not counted, and a bare number here would be read
    // as the one on the bill.
    $("#editPromptSize").textContent =
      `${fmtChars(d.chars)} · ~${fmtChars(d.tokens)} tokens · `
      + `${d.mode === "search" ? "search mode — the data section is a map and "
        + "the run fetches what it needs" : "snapshot mode — the whole home "
        + "is posted with the prompt"}`;
  } catch (e) {
    $("#editPromptSize").textContent = e.message;
  } finally {
    $("#editShowPrompt").disabled = false;
  }
}

function fmtChars(n) {
  return n >= 1000 ? `${Math.round(n / 1000)}k` : String(n);
}

$("#editShowPrompt").addEventListener("click", loadPromptView);
$("#editPromptHide").addEventListener("click", () => {
  $("#editPrompt").hidden = true;
});
$("#editPromptCopy").addEventListener("click", () =>
  copyOrSelect($("#editPromptText").value, "Prompt copied"));


async function saveEdit(regen) {
  const hours = $("#editHours").value.trim();
  const schedule = parseTimes($("#editTimes").value);
  if (schedule === undefined) return;
  const body = {
    // blank name/icon fall back to the shipped ones rather than erroring —
    // the placeholder already shows what emptying the field gives you
    title: $("#editName").value.trim(),
    icon: $("#editIconIn").value.trim(),
    focus: $("#editFocus").value,
    enabled: $("#editEnabled").checked,
    refresh_hours: hours === "" ? null : Math.round(Number(hours)),
    schedule,
  };
  try {
    await api(`api/prompt/${editCatId}`, { method: "PUT", body: JSON.stringify(body) });
    closeBox("#editModal");
    await refreshStatus();
    render();
    if (regen) {
      generate(editCatId);
    } else {
      toast("Prompt saved");
    }
  } catch (e) {
    toast(e.message);
  }
}

$("#editSave").addEventListener("click", () => saveEdit(false));
$("#editSaveRegen").addEventListener("click", () => saveEdit(true));
$("#editReset").addEventListener("click", async () => {
  try {
    await api(`api/prompt/${editCatId}`, { method: "DELETE" });
    closeBox("#editModal");
    toast("Restored this card's shipped name, icon and prompt");
    await refreshStatus();
    render();
  } catch (e) {
    toast(e.message);
  }
});
$("#editDelete").addEventListener("click", async () => {
  const cat = (state.status.categories || []).find((c) => c.id === editCatId);
  closeBox("#editModal");
  await deleteCard(editCatId, cat || { id: editCatId },
    cat ? cat.title : editCatId);
});
$("#editClose").addEventListener("click", () => closeBox("#editModal"));
$("#editModal").addEventListener("click", (ev) => {
  if (ev.target === $("#editModal")) closeBox("#editModal");
});

// ------------------------------------------------- ad-hoc card name modal
// Cards born from an Ask question have no recurring definition to edit —
// only the label and icon they carry on the dashboard.

let nameInsightId = null;

function openNameEdit(insight) {
  nameInsightId = insight.id;
  $("#nameIcon").textContent = insight.icon || "✨";
  $("#nameTitleBar").textContent = `${insight.category_title || "Custom"} — rename card`;
  $("#nameName").value = insight.category_title || "";
  $("#nameIconIn").value = insight.icon || "";
  openBox("#nameModal");
}

$("#nameSave").addEventListener("click", async () => {
  const name = $("#nameName").value.trim();
  if (!name) { toast("Give the card a name"); return; }
  try {
    await api(`api/insight/${nameInsightId}`, {
      method: "PUT",
      body: JSON.stringify({ name, icon: $("#nameIconIn").value.trim() }),
    });
    closeBox("#nameModal");
    await refreshInsights();
    render();
    toast("Card renamed");
  } catch (e) {
    toast(e.message);
  }
});
$("#nameDelete").addEventListener("click", async () => {
  const id = nameInsightId;
  closeBox("#nameModal");
  await deleteCard(id, null, $("#nameName").value.trim());
});
$("#nameClose").addEventListener("click", () => closeBox("#nameModal"));
$("#nameModal").addEventListener("click", (ev) => {
  if (ev.target === $("#nameModal")) closeBox("#nameModal");
});

// ------------------------------------------------ user-defined insights UI

let userEditId = null; // null = create mode

function openNewInsight(prefill) {
  userEditId = null;
  $("#newTitleBar").textContent =
    prefill && prefill.focus ? "Save as recurring insight" : "New insight";
  $("#newName").value = (prefill && prefill.title) || "";
  $("#newIcon").value = (prefill && prefill.icon) || "";
  $("#newFocus").value = (prefill && prefill.focus) || "";
  $("#newAsk").hidden = true;
  $("#newHours").value = "";
  defaultHoursPlaceholder($("#newHours"));
  $("#newTimes").value = "";
  $("#newEnabledRow").classList.add("hidden");
  $("#newDelete").classList.add("hidden");
  $("#newSave").textContent = "Create & generate";
  openBox("#newModal");
}

function openUserEdit(cat) {
  userEditId = cat.id;
  $("#newAsk").textContent = cat.clarify || "";
  $("#newAsk").hidden = !cat.clarify;
  $("#newTitleBar").textContent = `${cat.title} — edit insight`;
  $("#newName").value = cat.title || "";
  $("#newIcon").value = cat.icon || "";
  $("#newFocus").value = cat.focus || "";
  $("#newHours").value = cat.refresh_hours == null ? "" : cat.refresh_hours;
  defaultHoursPlaceholder($("#newHours"));
  $("#newTimes").value = timesToText(cat.schedule);
  $("#newEnabled").checked = cat.enabled !== false;
  $("#newEnabledRow").classList.remove("hidden");
  $("#newDelete").classList.remove("hidden");
  $("#newSave").textContent = "Save";
  openBox("#newModal");
}

async function saveUserInsight() {
  const hours = $("#newHours").value.trim();
  const schedule = parseTimes($("#newTimes").value);
  if (schedule === undefined) return;
  const body = {
    title: $("#newName").value.trim(),
    icon: $("#newIcon").value.trim(),
    focus: $("#newFocus").value.trim(),
    refresh_hours: hours === "" ? null : Math.round(Number(hours)),
    schedule,
  };
  if (!body.title) { toast("Give the insight a name"); return; }
  if (!body.focus) { toast("Describe what Claude should analyze"); return; }
  try {
    if (userEditId) {
      body.enabled = $("#newEnabled").checked;
      await api(`api/user_category/${userEditId}`, {
        method: "PUT", body: JSON.stringify(body) });
      toast("Insight updated");
    } else {
      const made = await api("api/user_category", { method: "POST", body: JSON.stringify(body) });
      if (made && made.id) askedHere.add(made.id);
      toast("Making the card — brAIn asks here if it needs more to go on");
    }
    closeBox("#newModal");
    await refreshStatus();
    render();
    fastPoll();
  } catch (e) {
    toast(e.message);
  }
}

$("#newSave").addEventListener("click", saveUserInsight);
$("#newDelete").addEventListener("click", async () => {
  if (!userEditId) return;
  const id = userEditId;
  const name = $("#newName").value.trim();
  closeBox("#newModal");
  await deleteCard(id, { id, user: true, title: name }, name);
});
$("#newClose").addEventListener("click", () => closeBox("#newModal"));
$("#newModal").addEventListener("click", (ev) => {
  if (ev.target === $("#newModal")) closeBox("#newModal");
});
// Insights › Cards' New insight opens it (#1923, #1945): asking a question still makes
// a card and "＋ Make recurring" still schedules it, but an owner looking for
// how to add a card looks on the cards, not in Ask.
$("#newCardBtn").addEventListener("click", () => openNewInsight());

// -------------------------------------------------------- settings modal
// Auto-saves on change (no Save button) — the point is setting a budget in
// two taps. Slider commits on release ("change"), not on every pixel.

// The sentence Model & usage opens on (#1188): whether brAIn's automatic
// work is running or paused, and when it starts again, in words a person
// acts on. Why a figure is an estimate, the token counts and the breakdown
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
      : `Automatic insights are paused: they have used ${Math.round(budgetPct)}% of `
        + "this session, which is as much as you allow them.") + at(u.resets_at) + byHand,
      warn: true };
  }
  return { text: "brAIn is working normally.", warn: false };
}

function renderUsageMeter(usage, budgetPct, noLimit, autoOn) {
  const lead = $("#usageLead");
  if (lead) {
    const said = usageLeadWords(usage, budgetPct, noLimit, autoOn);
    lead.textContent = said.text;
    lead.classList.toggle("calm", !said.warn);
  }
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
  const slider = $("#setBudget");
  const val = $("#setBudgetVal");
  const note = $("#setBudgetNote");
  val.textContent = noLimit ? "No limit: run until Anthropic rate-limits"
    : `up to ${pct}% of each 5-hour session`;
  slider.setAttribute("aria-valuetext", noLimit
    ? "No limit: run until Anthropic rate-limits" : `${pct}% of each 5-hour session`);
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
  syncThinking(current);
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

function renderSettingsForm(data) {
  $("#setEnabled").checked = data.settings.auto_enabled !== false;
  $("#setCapture").checked = data.settings.capture === true;
  $("#setTerminalUi").value = data.settings.terminal_ui || "chat";
  {
    // Null is "No limit", the default. A number somebody set by hand that
    // the list does not offer still shows as itself rather than as blank.
    const cap = data.settings.chat_max_sessions;
    const sel = $("#setChatSessions");
    const want = cap ? String(cap) : "";
    if (want && ![...sel.options].some((o) => o.value === want)) {
      sel.add(new Option(want, want));
    }
    sel.value = want;
  }
  // Only an explicit true ticks it: a value that arrived missing or
  // malformed is asking, which is what the terminal and the chat will do.
  $("#setPermLevel").value = permLevelOf(data.settings);
  $("#setPermLevel").dataset.level = $("#setPermLevel").value;
  paintChoices("setPermLevel");
  $("#setTalkFirst").checked = data.settings.talk_first === true;
  renderSkipPermsNote(data);
  renderPermsCaptions(data.settings);
  $("#setGatherMode").value = data.settings.gather_mode || "search";
  $("#setRefreshMode").value = data.settings.refresh_mode || "changed";
  $("#setThinking").value = data.settings.thinking || "normal";
  $("#setPlan").value = data.settings.plan || "pro";
  const noLimit = data.settings.budget_no_limit === true;
  $("#setBudget").value = noLimit ? BUDGET_NO_LIMIT : data.settings.budget_percent;
  renderBudgetWords(noLimit ? BUDGET_NO_LIMIT : data.settings.budget_percent, data.usage);
  renderUsageMeter(data.usage, data.settings.budget_percent, noLimit,
    data.settings.auto_enabled);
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
const SET_SECTIONS = ["features", "dashboard", "account", "usage", "permissions", "notifications",
                      "sources", "personality", "minecraft", "instructions",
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
  if (load && !setShown.has(name)) {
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
    if (ev.key === "Enter" && setSearchHits[0]) {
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

function setSummary(id, text, flag) {
  const node = document.getElementById(id);
  if (node && text) {
    node.textContent = text; node.title = text;
    node.classList.toggle("flag", !!flag);
  }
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
    setSummary("setSumNotify", floor.charAt(0).toUpperCase() + floor.slice(1)
      + (policy ? " · your note" : "")
      + (st.speak_first === true ? " · said aloud" : ""));
    if (typeof d.personality_summary === "string") {
      setSummary("setSumPersonality", d.personality_summary);
    }
    const cams = Array.isArray(st.camera_confirm) ? st.camera_confirm.length : null;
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
// poll while one runs), the captures, the development loop and whether
// there is a "why" to ask. Run the first time the section is shown each
// visit, like every other section's.
function loadDeveloper() {
  loadRehearsal(true);
  loadCaptures();
  loadDevloop();
  curiousState(false);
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

function renderPermsCaptions(st) {
  const level = permLevelOf(st);
  const warn = $("#setPermWarn");
  if (warn) {
    warn.textContent = PERM_SENTENCES[level];
    warn.classList.toggle("calm", level === "ask");
  }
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
  try {
    renderSettingsForm(await api("api/settings"));
  } catch (e) {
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

// One row of Right now: its title and ONE sentence, and anything more —
// the sentences after the first, the technical words — behind one tap.
// A key/value table of a title beside three sentences and a "Technical
// detail" was a form to read, not a line (#1120).
function faultLine(title, text, moreHtml, calm) {
  const said = String(text || "").trim();
  const m = said.match(/^(.+?[.!?])\s+(\S[\s\S]*)$/);
  const first = m ? m[1] : said;
  const rest = m ? `<p>${esc(m[2])}</p>` : "";
  const extra = rest + (moreHtml || "");
  return `<div class="fline${calm ? "" : " bad"}"><p class="flinesay"><b>${esc(title)}</b>`
    + (first ? `<br>${esc(/[.!?]$/.test(first) ? first : first + ".")}` : "") + `</p>`
    + (extra ? `<details class="techdetails flinemore"><summary>More</summary>`
      + `<div class="detailsbody">${extra}</div></details>` : "")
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
  const faultRow = (r, calm) => {
    const said = r.sentence || [r.what, r.detail].filter(Boolean).join(". ");
    return faultLine(r.title || r.where || "Something", said,
      r.technical ? `<p class="hint">${esc(r.technical)}</p>` : "", calm);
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
  if (!healthOk) {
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
      + "automations list, with its card on Today until you remove it"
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

async function loadDiagnostics() {
  $("#diagBody").textContent = "Loading…";
  try {
    renderDiagnostics(await api("api/diagnostics", { timeout: LOAD_TIMEOUT_MS }));
  } catch (e) {
    // An ending, never "Loading…" for good: Recheck, just below, is the
    // way to ask again.
    diagPayload = null;
    const why = String(e.message || "no answer").trim().slice(0, 200).replace(/\.$/, "");
    $("#diagBody").textContent = `Couldn't load this (${why}). Press Recheck to try again.`;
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
let measurePoll = null;

async function measureState(poll) {
  try {
    const d = await api("api/baselines");
    const btn = $("#diagMeasure");
    btn.disabled = !!d.running;
    btn.textContent = d.running ? "Running…" : "Ask now";
    clearTimeout(measurePoll);
    measurePoll = d.running && poll
      ? setTimeout(() => measureState(true), 5000) : null;
    if (!d.running && poll) {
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
    measurePoll = null;
    $("#diagMeasure").disabled = false;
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
    curiousPoll = d.running && poll
      ? setTimeout(() => curiousState(true), 5000) : null;
    if (!d.running && poll) {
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
    curiousPoll = null;
    btn.disabled = false;
  }
}

$("#diagCurious")?.addEventListener("click", async () => {
  const btn = $("#diagCurious");
  btn.disabled = true;
  btn.textContent = "Running…";
  try {
    const r = await api("api/curiosity/ask", { method: "POST" });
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
  if (held.full) {
    const limit = Number(held.limit) || 0;
    let when = "tomorrow";
    if (held.frees_at) {
      const d = new Date(held.frees_at * 1000);
      const time = fmtClock(held.frees_at);
      when = d.toDateString() === new Date().toDateString()
        ? time : d.toLocaleDateString([], { weekday: "short" }) + " " + time;
    }
    return `held: today's limit of ${limit} new issue${limit === 1 ? "" : "s"} is used`
      + ` — goes out after ${when}, or raise Daily limits`;
  }
  if (capped) return "held: today's limit of new issues is used — raise or clear Daily limits to send";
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
  if (r.verdict && r.verdict !== "open") {
    const w = DEV_VERDICT_WORDS[r.verdict] || r.verdict;
    return { key: r.verdict === "fixed" ? "fixed" : "closed",
      words: w.charAt(0).toUpperCase() + w.slice(1) };
  }
  if (r.stood_down) return { key: "closed", words: "Not sent · the cloud said " + r.stood_down };
  if (r.state === "discarded") return { key: "closed", words: "Never sent" };
  if (r.state === "sent") {
    return { key: "sent", words: r.cleared_noted ? "Sent · no longer seen" : "Sent" };
  }
  if (r.state === "pending") return { key: "open", words: "Open · waiting for you" };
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
  $("#devStatus").textContent = line;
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
        + ` aria-label="How often ${esc(name)} runs">${opts}</select>`
        + `<button class="btn tiny" data-dev-run="${esc(st.name)}"`
        + ` aria-label="Run ${esc(name)} now">Run</button></div>${slow}`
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
// that, and Look now. Autopilot does not hold these switches: they are the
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
    + ` aria-label="Look at ${esc(w.name)} now">Look now</button></div></div>`;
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
  now.disabled = true;
  now.textContent = "Looking…";
  const out = await devloopCall("api/devloop/walk", { method: "POST",
    body: JSON.stringify({ app: key }) });
  if (!out) { now.disabled = false; now.textContent = "Look now"; return; }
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
  const out = await devloopCall("api/devloop/run", { method: "POST",
    body: JSON.stringify({ stream: name }) });
  run.disabled = false;
  if (!out) return;
  const r = (out.ran || {})[name] || {};
  toast(r.error || r.skipped || `Ran ${name}: ${r.rows ?? 0} rows, `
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
      rows.push(deepRow("waiting", i === 0 ? "Running" : "Waiting",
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
    ? "This takes a few minutes."
    : (last.finished_at ? "" : "Not run on this install yet.");
  $("#deepLast").hidden = !$("#deepLast").textContent;
  paintRunButton($("#deepRun"), $("#deepLast"), d.running ? 0 : last.finished_at, "Run all tests",
    "Test brAIn");
  $("#deepRun").disabled = !!d.running;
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
  $("#rehearseLast").textContent = d.sweeping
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
$("#setTerminalUi").addEventListener("change", () => {
  switchTermMode($("#setTerminalUi").value);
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

// ------------------------------------------------------------ refine modal
// Editing a card by saying what should be different. A card is a Claude run
// rendered once, so the only honest edit is another run — told the change,
// shown the card as it stands, and asked to keep everything else. What it
// was told stays on the card as standing feedback (the box is ticked by
// default), which is what stops the next scheduled run quietly undoing it;
// the list under the box is those, each with a ✕. This replaced "Give
// feedback", which was the same store behind a second dialog and only for
// recurring cards.

const refineState = { id: null, catInfo: null, insight: null };

// A few changes people actually ask for, one press into the box. They add
// to what is there rather than replacing it, so two can be combined.
const REFINE_IDEAS = [
  "Compare with last week",
  "Look further back",
  "Fewer numbers",
  "Just the chart",
  "Explain it more simply",
];

function fmtWhen(ts) {
  const d = new Date(ts * 1000);
  return isNaN(d.getTime()) ? "" : shortDate(ts);
}

async function renderRefineKept() {
  const wrapEl = $("#refineKeptWrap");
  const list = $("#refineKept");
  const id = refineState.id;
  let entries = [];
  try {
    entries = (await api(`api/insight/${id}/feedback`)).feedback || [];
  } catch (e) {
    entries = [];
  }
  if (refineState.id !== id) return;
  list.textContent = "";
  wrapEl.classList.toggle("hidden", !entries.length);
  entries.slice().reverse().forEach((f) => {
    const row = el("div", "fbrow");
    const txt = el("div", "fbtext");
    txt.appendChild(el("div", null, f.text));
    txt.appendChild(el("div", "when", fmtWhen(f.ts)));
    row.appendChild(txt);
    const del = el("button", "btn icon", "✕");
    tip(del, "Stop asking this of the card on future runs");
    del.addEventListener("click", async () => {
      try {
        await api(`api/insight/${id}/feedback/${f.ts}`, { method: "DELETE" });
        renderRefineKept();
      } catch (e) {
        toast(e.message);
      }
    });
    row.appendChild(del);
    list.appendChild(row);
  });
}

// Ask on a report: a conversation with brAIn, the report as its first
// message — the same handoff a right-click "Ask brAIn about this" makes
// (`askPrompt`, `openInTerminal`), so there is one way a thing on screen
// becomes a conversation.
function askAboutReport(id, catInfo, insight, btn) {
  const name = (insight && insight.title) || (catInfo && catInfo.title) || "this report";
  const about = (catInfo && catInfo.title) || (insight && insight.eyebrow) || "";
  const text = [about && about !== name ? `${about}: ${name}` : name,
    insight && insight.summary ? String(insight.summary) : ""]
    .filter(Boolean).join("\n").slice(0, ASK_TEXT_MAX);
  askAbout(askPrompt(
    { where: "Insights › Reports", text, ids: [`insight=${id}`] }, ""), btn,
  `About ${name}`);
}

// Ask brAIn about something: ONE rule for every ask-about (a report's Ask,
// the press-and-hold box, Personality's and Instructions' Ask) — it follows
// the SAVED face. The server decides (POST api/ask): on the chat face a new
// chat conversation starts with the prompt and this viewer is moved onto
// it by its key; on the classic face a terminal window opens on it. The
// face is never flipped locally — a local flip is undone by the next
// status refresh, which put people on an empty "New chat" while their
// question ran in a hidden terminal. The button is held while the POST is
// in flight, so a double tap is one conversation.
// `title` names the conversation in the chat list as it opens (the
// person's own words, or what was asked about): the prompt is for the
// model and never a title (#882).
async function askAbout(prompt, btn, title) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    switchView("terminal");
    if (chatState.session === "classic") showTerminalFrame();
    else askShow("chat");
    const out = await chatSwitching(() => api("api/ask", {
      method: "POST", body: JSON.stringify({ prompt, title: title || "", ...chatWho() }) }));
    if (out && out.face === "terminal") {
      if (chatState.session !== "classic") {
        // The server's saved face is the terminal and this page had not
        // caught up: follow the saved one, which is what the next status
        // refresh would do anyway.
        applyTermMode("classic");
      }
      showTerminalFrame();
      if (out.opened === false) toast("Starting the terminal…");
      return out;
    }
    if (out && out.key) {
      setChatFinding(null);
      chatReconnect(out.key, out.session_id);
      askShow("chat");
    }
    return out;
  } catch (e) {
    toast(e.message);
    return null;
  } finally {
    if (btn) btn.disabled = false;
  }
}

// A terminal window brAIn opened, brought forward on the classic face —
// the saved face, so the next status refresh agrees with it.
async function openTerminalWindow(windowId) {
  if (chatState.session !== "classic") {
    setTermMode("classic", "Ask now opens as the classic terminal");
  }
  switchView("terminal");
  showTerminalFrame();
  try {
    await api("api/terminal/select", {
      method: "POST", body: JSON.stringify({ window_id: windowId }) });
  } catch (e) {
    toast(e.message);
  }
}

function openRefine(id, catInfo, insight) {
  refineState.id = id;
  refineState.catInfo = catInfo;
  refineState.insight = insight;
  const name = catInfo ? catInfo.title
    : ((insight && insight.title) || "this card");
  $("#refineTitle").textContent = `Ask about ${name}`;
  fillRefineMore(id, catInfo, insight);
  $("#refineText").value = "";
  $("#refineKeep").checked = true;
  const chips = $("#refineChips");
  chips.textContent = "";
  REFINE_IDEAS.forEach((idea) => {
    const chip = el("button", "refinechip", idea);
    chip.type = "button";
    chip.addEventListener("click", () => {
      const box = $("#refineText");
      const now = box.value.trim().replace(/[.;,]$/, "");
      box.value = now ? `${now}; ${idea.toLowerCase()}` : idea;
      box.focus();
    });
    chips.appendChild(chip);
  });
  // What the card was built from, so "what should change" has something
  // to be a change TO — the question for an asked card, the focus for a
  // recurring one. This is the one place an asked card's question is shown.
  const from = $("#refineFrom");
  from.textContent = "";
  const basis = insight && insight.question
    ? `“${insight.question}”`
    : (catInfo && catInfo.focus ? catInfo.focus : "");
  if (basis) {
    from.appendChild(el("b", null, insight && insight.question
      ? "You asked: " : "What it looks at: "));
    from.appendChild(document.createTextNode(basis));
  }
  from.classList.toggle("hidden", !basis);
  $("#refineKeptWrap").classList.add("hidden");
  openBox("#refineModal");
  setTimeout(() => $("#refineText").focus(), 50);
  renderRefineKept();
}

async function sendRefine() {
  const note = $("#refineText").value.trim();
  if (!note) { toast("Say what should change first"); return; }
  const btn = $("#refineGo");
  btn.disabled = true;
  try {
    await api(`api/insight/${refineState.id}/refine`, {
      method: "POST",
      body: JSON.stringify({ note, remember: $("#refineKeep").checked }),
    });
    closeBox("#refineModal");
    toast("Regenerating with your change — the old version stays in the "
      + "card's history");
    await refreshStatus();
    fastPoll();
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}

$("#refineGo").addEventListener("click", sendRefine);
$("#refineText").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) sendRefine();
});
$("#refineCancel")?.addEventListener("click", () => closeBox("#refineModal"));
$("#refineChat")?.addEventListener("click", () => {
  const ins = refineState.insight;
  const name = (ins && ins.title) || (refineState.catInfo && refineState.catInfo.title)
    || "this report";
  const note = $("#refineText").value.trim();
  closeBox("#refineModal");
  seedAsk(`About my report “${name}”: ${note}`);
});

// The links under Ask: what a report's DEFINITION can change. A recurring
// card's schedule and prompt, an asked card's name or making it recurring,
// and turning what it found into an automation (drafted in the Ask tab,
// where a person reads it before it is sent).
function fillRefineMore(id, catInfo, insight) {
  const box = $("#refineMore");
  if (!box) return;
  box.textContent = "";
  const links = [];
  const link = (label, run) => {
    const a = el("a", "refinelink", label);
    a.href = "#";
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      closeBox("#refineModal");
      run();
    });
    links.push(a);
  };
  if (catInfo) {
    link("Change its schedule and prompt",
      () => (catInfo.user ? openUserEdit(catInfo) : openEdit(catInfo)));
  } else if (insight) {
    link("Rename it", () => openNameEdit(insight));
    if (insight.category === "custom" && insight.question) {
      link("Make it recurring", () => openNewInsight({
        // Its title, never the question: an asked card's question may be
        // one turn of a chat.
        title: String(insight.title || insight.eyebrow || "Asked report").slice(0, 60),
        icon: insight.icon || "✨",
        focus: "Answer this question about the home, keeping the analysis "
          + `fresh each run: "${insight.question}"`,
      }));
    }
  }
  const shown = (state.viewing[id] && state.viewing[id].data) || insight;
  if (shown) {
    cardAutomationItems(shown).forEach(([, label, , run]) => link(label, run));
  }
  links.forEach((a) => box.appendChild(a));
  box.hidden = !links.length;
}
$("#refineClose").addEventListener("click", () => closeBox("#refineModal"));
$("#refineModal").addEventListener("click", (ev) => {
  if (ev.target === $("#refineModal")) closeBox("#refineModal");
});

// ---------------------------------------------------------------- findings
// The findings store, as Today reads it. Memory is what is TRUE of this
// home, a hypothesis is what brAIn might have wrong about it, and a
// finding is what is BROKEN in it. The cards are drawn by Today's one
// card (`makeCase`); this is the fetch, the presses only a finding has,
// and the reason box every card shares.

async function refreshFindings() {
  try {
    const data = await api("api/findings");
    takeFindings(data);
  } catch (e) {
    // transient — the tab keeps whatever it last showed rather than blanking
  }
}

// Every findings endpoint answers with the same
// {findings, hypotheses, open, settled}, so there is one place that unpacks
// it. `settled` is the ledger and it is NOT a work list: settling writes the
// answer into memory and deletes the row, and memory is where that answer is
// read from afterwards. It is kept here for one press — "let brAIn raise it
// again" — and it is counted by no badge, because nothing on it is waiting.
function takeFindings(data) {
  state.findings = data.findings || [];
  state.hypotheses = data.hypotheses || [];
  state.settled = data.settled || [];
  // Deliberately NOT the badge. That counts CASES — the four stores, one
  // question — and `data.open` here is the findings store's own half, so
  // setting it from both would be two answers to "how much is waiting on
  // me" taking turns. `takeCases` owns it, and `syncFeed` is what every
  // press on this tab calls to keep it true.
}

// THE count on this page: how many of the cards Needs you draws are
// decisions (`todayCards`, each one `counted` unless it says otherwise).
// The tab's badge, the section's count, the line over the insight cards
// and the groups' own counts are all read off that one list, so none of
// them can say 15 over groups that add to 16 (#554). Until the lists
// behind it have arrived it is the server's number (`cases.queue_count`,
// the same derivation), so the badge is there before Needs you is opened.
function updateFindBadge(n) {
  state.serverNeeds = n || 0;
  syncNeedsCount();
}

function todayListsLoaded() {
  try {
    return !!(state.casesLoaded && propState.data && todayState.extrasLoaded);
  } catch (e) {
    return false;   // read before the lists' own state exists
  }
}

function needsCountNow() {
  return needsSummary().n;
}

// What needs the person, in words, from the same cards the number counts:
// "5 things need you: 2 problems, a question and 2 suggestions". The tab's badge, the
// banner over the cards and the line Needs you opens on all read this, so
// a banner of 5 over "3 things need you now" (the lead once counted only
// problems and questions) cannot come back (#1122). The armed one-offs are
// counted by nothing, as everywhere.
const NEEDS_WORDS = { problems: ["a problem", "problems"], questions: ["a question", "questions"],
  chores: ["a suggestion", "suggestions"], tidy: ["a tidy-up", "tidy-ups"] };

function needsSummary() {
  if (!todayListsLoaded()) {
    const n = state.serverNeeds || 0;
    return { n, urgent: 0, words: n ? `${n} thing${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} you` : "" };
  }
  const counted = todayCards().filter((c) => c.counted !== false);
  const groups = todayGroups(counted);
  const parts = Object.keys(NEEDS_WORDS).filter((g) => groups[g].length).map((g) => {
    const k = groups[g].length;
    return k === 1 ? NEEDS_WORDS[g][0] : `${k} ${NEEDS_WORDS[g][1]}`;
  });
  const n = counted.length;
  const urgent = groups.problems.filter((c) => c.urgent).length;
  let words = "";
  if (parts.length) {
    const list = parts.length < 2 ? parts[0]
      : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
    // The total leads whenever it is more than one group's, so the number on
    // the badge is the first thing the sentence says.
    words = (parts.length > 1 ? `${n} things need you: ${list}`
      : list.charAt(0).toUpperCase() + list.slice(1) + ` need${n === 1 ? "s" : ""} you`)
      + (urgent ? ` (${urgent} urgent)` : "");
  }
  return { n, urgent, words };
}

function syncNeedsCount() {
  const n = needsCountNow();
  const badge = $("#findBadge");
  if (badge) {
    badge.textContent = n ? String(n) : "";
    badge.classList.toggle("hidden", !n);
  }
  const seg = $("#segNeedsCount");
  if (seg) { seg.textContent = n ? String(n) : ""; seg.hidden = !n; syncSegFade(false); }
  // The line over the insight cards: the cards are what the tab opens on,
  // and a decision that only lived one press away would be one nobody saw.
  state.needsCount = n;
  renderNeedsStrip();
  syncQuietHead();
  const grid = $("#grid");
  const note = grid && grid.children.length === 1 ? grid.firstElementChild : null;
  if (note && note.dataset.plain === "1") paintCardsEmpty(grid, "");
  settleLanding();
}

// One signal per place: the count is the tab's badge and the Needs you
// segment's, so the banner over the cards is drawn only for something
// urgent, and it says that thing whole (it wraps; it is never cut). An
// ordinary problem is counted by the badge and one press away, and a
// banner repeating the same "1" beside it was the same news said three
// times.
function renderNeedsStrip() {
  const strip = $("#needsStrip");
  if (!strip) return;
  const urgent = (state.needsCount || 0) > 0
    ? (state.cases || []).filter((c) => c.urgent) : [];
  strip.hidden = !urgent.length;
  if (!urgent.length) return;
  strip.classList.add("urgent");
  $("#needsStripCount").textContent = needsSummary().words;
  $("#needsStripSub").textContent = prettyText(urgent[0].claim || "");
}
$("#needsStrip")?.addEventListener("click", () => switchView("findings"));

// What an insight card is, beside the dashboard. The owner asked for "a
// tooltip clarifying the insights dashboard, what makes those cards
// different than the Morph UI"; a phone has no hover, so it is a line that
// opens on a press, above the pane's title (#695), and the dashboard is
// named by its tab's own label — in the line and in what it opens to.
function renderAboutCards() {
  const btn = $("#aboutCardsBtn");
  const body = $("#aboutCards");
  if (!btn || !body) return;
  const on = !$("#homeTab").hidden;
  const home = tabWords("home").label;
  btn.textContent = on ? `How insight cards differ from the ${home} dashboard`
                       : "How insight cards differ from the dashboard";
  const dash = on ? `The ${home} tab` : "The Morph dashboard (switched on in ⚙ › Features)";
  // Three short paragraphs, each one thing: what the dashboard is, what a
  // card is, and where the rest goes.
  body.textContent = "";
  [`${dash} is the house as it is right now: every light, lock and reading, `
    + "live, to see and to control.",
   "An insight card is what brAIn worked out by studying the house: each one answers "
    + "one question (how the night went, why a room ran warm) from days of history, "
    + "with the evidence and one chart. A card changes only when brAIn looks again, "
    + "and it never controls anything.",
   `Decisions brAIn needs from you go to Needs you; what it learns goes to ${tabWords("memory").label}.`,
  ].forEach((t) => body.appendChild(el("p", null, t)));
  speakAll(btn);
  speakAll(body);
}
$("#aboutCardsBtn")?.addEventListener("click", () => {
  const btn = $("#aboutCardsBtn");
  const open = btn.getAttribute("aria-expanded") !== "true";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
  renderAboutCards();
  $("#aboutCards").hidden = !open;
});

// Every finding button goes through here: all six endpoints answer with the
// same {findings, hypotheses, open}, so there is one place that knows what
// to do with it. `note` is the homeowner's reason, sent with the endings
// that have somewhere to put it.
async function findAction(finding, verb, done, btns, note, extra) {
  btns.forEach((b) => { b.disabled = true; });
  const del = verb === "forget";
  // `extra` is for a field only one caller has: a resolution pressed in the
  // chat sends the step it named as the to-do item's `fix`, because what the
  // conversation worked out is a better instruction than what the check
  // could say without looking.
  const body = { ...(note ? { note } : {}), ...(extra || {}) };
  try {
    const data = await api(
      del ? `api/finding/${finding.ts}` : `api/finding/${finding.ts}/${verb}`,
      { method: del ? "DELETE" : "POST",
        ...(Object.keys(body).length ? { body: JSON.stringify(body) } : {}) });
    takeFindings(data);
    syncFeed();
    // Accepting one moves it to the other list, so that tab's count moves
    // with it. Every other verb answers without these keys and leaves the
    // to-do list exactly as it was.
    if (data.todo) updateTodoBadge(data.todo.open);
    if (data.added) { state.todo.unshift(data.added); state.todoOpen += 1; }
    renderFindings();
    // `undo` is present on the presses that took a row away, and absent on
    // Fix it (a Claude run is already touching the house) and on the snooze
    // (it took nothing away, and has "Bring it back now").
    toast(data.said || done, data.undo);
    // Both halves of Fix it start a Claude run, so both want the faster
    // poll that notices it finishing. Cancel and the undo change a row and
    // start nothing, so neither does.
    if (verb === "fix" || verb === "apply") {
      refreshStatus().catch(() => {}); fastPoll();
    }
  } catch (e) {
    toast(e.message);
    btns.forEach((b) => { b.disabled = false; });
  }
}

// Ask the producer to look again. Unlike every other press on a finding
// this asserts nothing — it is not an ending, it takes no note, and it
// hands back no undo token, because there is nothing to undo: either the
// check still reports the problem or it does not.
//
// Three answers, and the third is the one worth being careful about. It
// cleared; it is still there (and the detail is now current, which is
// often the actual answer — "9 days left" becoming "2 days left" is the
// row telling you something); or the check COULD NOT LOOK, in which case
// nothing changes and the row stays exactly as it was. "I could not look"
// and "it went away" are different claims and only the second may take a
// row off the list — `clear_resolved`'s rule, reached by a press.
async function recheckFinding(f, btns, button) {
  btns.forEach((b) => { b.disabled = true; });
  // A checks pass is seconds, not milliseconds — long enough that a row
  // of greyed-out buttons is the only thing on screen and reads as
  // nothing happening. The control that was pressed says what it is
  // doing, which is the one place somebody is already looking.
  const was = button ? button.textContent : "";
  if (button) button.textContent = "Checking…";
  try {
    const data = await api(`api/finding/${f.ts}/recheck`, { method: "POST" });
    takeFindings(data);
    renderFindings();
    if (!data.checked) {
      toast(`Could not check that again — ${data.why}`);
      return;
    }
    if (data.cleared) {
      // Said in the words of what happened rather than "cleared": the
      // problem going away on its own is the good outcome and worth
      // naming as one.
      toast(data.also_cleared
        ? `Gone — and ${data.also_cleared} other${data.also_cleared > 1 ? "s" : ""}`
          + " that check found are gone too"
        : "Gone — that check doesn't see it any more");
      return;
    }
    // "Still there" is the commonest answer and the one that has to say
    // what it checked: the card now carries `confirmed just now`, so the
    // toast names the check rather than repeating the row.
    // A new row is not on the tab yet — everything a producer files waits
    // for a look first — so the toast says where it went rather than
    // sending somebody to a list that has not got it.
    toast(data.created
      ? "Still there — and it found something new, which brAIn is looking "
        + "at before showing you"
      : `Still there — ${esc(sourceName(f) || "that check")} looked again `
        + "just now and reported it");
  } catch (e) {
    toast(e.message);
  } finally {
    btns.forEach((b) => { b.disabled = false; });
    if (button) button.textContent = was;
  }
}

// The reason box. It opens in place of the card's buttons rather than in a
// popover, because it is the only control on this tab you type into and a
// floating box anchored to a button is a bad place to type a sentence on a
// phone — and because what you are correcting has to stay on screen while
// you write about it.
//
// Sending nothing is a first-class answer. "Not a problem here" needs no
// explanation, so Send is never disabled: the note is offered, not demanded,
// and a required field here would turn a one-press dismissal into a chore
// and get filled with "no" forever after.
function openNoteForm(card, actions, onSend, opts) {
  const form = el("div", "findnote");
  form.appendChild(el("p", "findnotehint", opts.hint));
  const ta = document.createElement("textarea");
  ta.className = "findnotebox";
  ta.rows = 2;
  ta.maxLength = 400;
  ta.placeholder = opts.placeholder;
  // A situation's own commonest reason, offered as text rather than as a
  // hint: it is one tap to send and still edits, where a placeholder is
  // the thing somebody has to retype.
  if (opts.prefill) ta.value = opts.prefill;
  // Short reasons as chips (`answers.reason_chips`, the Resident's own
  // reports). A chip writes its words into the box and sends nothing: the
  // reason is still the box's, so a chip and a typed reason are one path,
  // and the words still edit before Send.
  if (opts.chips && opts.chips.length) {
    const chips = el("div", "findnotechips");
    chips.setAttribute("role", "group");
    chips.setAttribute("aria-label", "Quick reasons");
    opts.chips.forEach((words) => {
      const chip = el("button", "findnotechip", words);
      chip.type = "button";
      chip.setAttribute("aria-pressed", "false");
      chip.addEventListener("click", () => {
        ta.value = words;
        chips.querySelectorAll(".findnotechip").forEach((c) =>
          c.setAttribute("aria-pressed", c === chip ? "true" : "false"));
      });
      chips.appendChild(chip);
    });
    form.appendChild(chips);
  }
  form.appendChild(ta);
  // Optional boxes beside the note, for the one ending that has more to
  // say: "Stop raising this about <it>" (this rule, this thing — chosen by
  // the press, never read off the words typed above it), "Stop watching
  // <it>" (the thing, for every rule), "Ignore all like this" (the rule,
  // for every thing) and "<It> doesn't read the room's air" (a
  // thermometer's placement, for every room and heat judgment). `opts.pair`,
  // `opts.watch`, `opts.check` and `opts.air` are their labels; what they
  // send ride back to `onSend` as the third to sixth arguments.
  const tick = (label) => {
    if (!label) return null;
    const line = el("label", "findnotecheck");
    const box = document.createElement("input");
    box.type = "checkbox";
    line.appendChild(box);
    line.appendChild(el("span", null, label));
    form.appendChild(line);
    return box;
  };
  const pair = tick(opts.pair);
  const air = tick(opts.air);
  const watch = tick(opts.watch);
  const check = tick(opts.check);
  const row = el("div", "findnoteactions");
  const send = el("button", "btn small primary", opts.send);
  const cancel = el("button", "btn small ghost", "Cancel");
  row.appendChild(send);
  row.appendChild(cancel);
  form.appendChild(row);

  actions.classList.add("hidden");
  card.appendChild(form);
  ta.focus();

  send.addEventListener("click", () => {
    send.disabled = cancel.disabled = true;
    onSend(ta.value.trim(), [send, cancel], !!(check && check.checked),
      !!(watch && watch.checked), !!(pair && pair.checked),
      !!(air && air.checked));
  });
  cancel.addEventListener("click", () => {
    form.remove();
    actions.classList.remove("hidden");
  });
  // Enter sends, Shift+Enter breaks the line — a two-row box is for one
  // sentence, and reaching for a button after typing one is the friction
  // that stops people typing them.
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); send.click(); }
  });
}

function findings_isSnoozed(f) {
  return !!f.snoozed_until && f.snoozed_until * 1000 > Date.now();
}

// "Back tomorrow" beats "back 2026-08-01 14:03" for a thing you chose in
// those words a moment ago.
function timeUntil(epoch) {
  const secs = epoch - Date.now() / 1000;
  if (secs <= 0) return "now";
  if (secs < 5400) return "in an hour";
  if (secs < 172800) return "tomorrow";
  if (secs < 1209600) return `in ${Math.round(secs / 86400)} days`;
  return `on ${shortDate(epoch)}`;
}

const SNOOZE_OPTIONS = [
  ["hour", "In an hour"],
  ["tomorrow", "Tomorrow"],
  ["week", "Next week"],
  ["month", "Next month"],
];

async function snoozeFinding(f, choice, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${f.ts}/snooze`, {
      method: "POST", body: JSON.stringify({ for: choice }) });
    takeFindings(data);
    renderFindings();
    if (chatState.finding && chatState.finding.ts === f.ts && choice !== "now") {
      setChatFinding(null);
    }
    toast(choice === "now" ? "Back on the list"
                           : `Reminding you ${timeUntil(
                               Math.floor(Date.now() / 1000)
                               + { hour: 3600, tomorrow: 86400, week: 604800,
                                   month: 2592000 }[choice])}`);
  } catch (e) {
    toast(e.message);
    btns.forEach((b) => { b.disabled = false; });
  }
}

function openSnoozePop(anchor, f, btns) {
  const rows = SNOOZE_OPTIONS.map(([id, label]) =>
    `<button class="btn small snoozeopt" data-for="${id}">${esc(label)}</button>`
  ).join("");
  setChipPop(anchor, "Remind me", `<div class="snoozeopts">${rows}</div>`
    + `<p class="pnote">It stays exactly as it is — still open, still yours to
       decide. This only stops it asking until then.</p>`);
  $("#chipPop").querySelectorAll(".snoozeopt").forEach((btn) =>
    btn.addEventListener("click", () => {
      closeChipPop();
      snoozeFinding(f, btn.dataset.for, btns);
    }));
}

// Discuss: hand the finding to the chat and go there. The action bar that
// appears above the composer is what makes it a discussion you can end
// rather than a detour — Fix it, I've fixed it and Remind me later are one
// press away without coming back to this tab.
async function discussFinding(f, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    switchView("terminal");
    // Ask on a card opens the conversation about it, not the list.
    askShow("chat");
    const out = await chatSwitching(() => api(`api/finding/${f.ts}/discuss`, {
      method: "POST", body: JSON.stringify(chatWho()) }));
    if (out && out.face === "terminal") {
      // Claude Code's own terminal: the server opened a window whose first
      // message is the card. The card's presses stay on the card.
      showTerminalFrame();
      toast("Opened in the terminal");
    } else {
      // The new conversation is this viewer's by its key, not by whichever
      // conversation another device attached last.
      if (out && out.key) chatReconnect(out.key, out.session_id);
      setChatFinding(f);
    }
  } catch (e) {
    toast(e.message);
  } finally {
    btns.forEach((b) => { b.disabled = false; });
  }
}

// Whether there is a window to undo out of. The server refuses the press
// without one, so this is the card holding the same rule rather than a
// second answer to it.
function findCanUndo(f) {
  return !!(f.fix_started && f.fix_ended);
}

// What the fix actually did, on a card that is offering to undo it. The
// two numbers are separate because the undo treats them differently and
// the difference is the thing worth knowing BEFORE pressing: files come
// back, service calls are listed. A run that changed neither says so, or
// the button looks like it is offering something it is not.
function fixFootLine(f) {
  const files = f.fix_files || 0;
  const calls = f.fix_calls || 0;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  // A run from before the window was recorded. "I could not tell" and
  // "nothing changed" are different claims, and only the second may sit
  // under a button offering to put it back — so this one says which, and
  // `findCanUndo` takes the button away rather than offering a press that
  // would answer "there was nothing to do" about a house that was changed.
  if (!findCanUndo(f)) {
    return "brAIn did not record what this fix changed — it ran before the "
      + "panel kept that window. `brain undo` in the terminal lists every "
      + "file Claude has edited.";
  }
  if (!files && !calls) {
    return "It changed no files and called no services — undoing it would "
      + "put nothing back.";
  }
  const parts = [];
  if (files) parts.push(`changed ${plural(files, "file")}`);
  if (calls) parts.push(`made ${plural(calls, "service call")}`);
  return `brAIn ${parts.join(" and ")}. Undo puts the files back`
    + (calls ? "; the service calls are listed, not reversed." : ".");
}

// One line about whether anything looked at this finding before it
// reached the tab, plus the way into the conversation that did.
//
// Absent entirely for a row from a producer that never needed triaging
// (an insight run had already read the house) — a badge on every card
// saying nothing happened is a badge people stop reading.
function triageLine(f) {
  const t = f.triage || {};
  // Nothing has judged it (still waiting, or a look that did not finish):
  // the card says "Unchecked" and the queue counts these once at the top,
  // so a stock sentence under every such card would say it twice.
  if (!t.verdict) return null;
  const untriaged = t.verdict === "untriaged";
  const reason = stripSignalRefs(t.reason || "");
  if (untriaged && !reason) return null;
  // A look whose reason said nothing about the house (an echo, a
  // paraphrase of the card, or where the row is listed — blanked by the
  // server) is no conclusion: no "brAIn checked" heading over nothing
  // (#1671). The record stays one press away under Ask.
  if (!reason && !t.elevated_by_person) return null;
  const box = el("p", "findtriage");
  if (untriaged) {
    box.classList.add("unchecked");
    box.appendChild(el("span", "findtriagelabel", "Not checked first"));
    if (reason) box.appendChild(el("span", null, reason));
  } else if (t.elevated_by_person) {
    // Two speakers, so two labels. The person's press heads the line, and
    // the sentence under it is brAIn's — said as brAIn's, or it reads as
    // if the person had written "this is not a fault".
    const when = t.elevated_at ? ` on ${shortDate(t.elevated_at)}` : "";
    box.appendChild(el("span", "findtriagelabel", `You brought this back${when}`));
    if (reason) {
      box.appendChild(el("span", "findtriagesaid",
        `${t.verdict === "held" ? "brAIn had said" : "brAIn checked"}: ${reason}`));
    }
  } else {
    box.appendChild(el("span", "findtriagelabel", "brAIn checked"));
    if (reason) box.appendChild(el("span", null, reason));
  }
  // Only a run that looked has a record to open. An untriaged row's run
  // id, where it has one, is the look that FAILED — and a button promising
  // "what it checked" beside "Not checked first" contradicts the label.
  if (t.run_id && !untriaged) box.appendChild(triageLink(f));
  return box;
}

// "signal 7": the first look's own numbering, which an older reply cites.
// The server takes it out of new reasons (`resident.strip_signal_refs`);
// this is the same rule for a reason stored before that.
const SIGNAL_LIST = String.raw`#?\s*\d+(?:\s*(?:,|and|&|or|-|–)\s*#?\s*\d+)*`;
const SIGNAL_PAREN = new RegExp(
  String.raw`\s*\(\s*(?:signals?|rows?|items?)\s*` + SIGNAL_LIST + String.raw`\s*\)`, "gi");
const SIGNAL_REF = new RegExp(
  String.raw`\b(signals?|rows?|items?)\s*` + SIGNAL_LIST + String.raw`\b`, "gi");
function stripSignalRefs(text) {
  const s = String(text || "");
  if (!/\d/.test(s)) return s;
  const out = s.replace(SIGNAL_PAREN, "").replace(SIGNAL_REF, (m, noun) => {
    const plural = /s$/i.test(noun);
    const base = noun.replace(/s$/i, "").toLowerCase();
    const word = plural ? `other ${base}s` : `another ${base}`;
    return /^[A-Z]/.test(noun) ? word[0].toUpperCase() + word.slice(1) : word;
  }).replace(/\s{2,}/g, " ").trim();
  return out || s;
}

// "3 Oct", with the year only when it is not this year ("3 Oct 2025"): the
// one short date every card, finding and history line says (#1332). Fixed
// English words, never the browser's locale order ("Oct 3").
const MONTH_WORDS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
  "Sep", "Oct", "Nov", "Dec"];
const WEEKDAY_WORDS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
function shortDate(epoch) {
  const d = new Date(Number(epoch) * 1000);
  if (isNaN(d.getTime())) return "";
  const said = `${d.getDate()} ${MONTH_WORDS[d.getMonth()]}`;
  return d.getFullYear() === new Date().getFullYear() ? said : `${said} ${d.getFullYear()}`;
}
// "Tue 3 Oct": the weekday before the one short date.
function weekdayDate(epoch) {
  const d = new Date(Number(epoch) * 1000);
  if (isNaN(d.getTime())) return "";
  return `${WEEKDAY_WORDS[d.getDay()]} ${shortDate(epoch)}`;
}

// Where a finding came from, on one line. A long title ends in an
// ellipsis, so the whole of it rides in the element's title.
function srcChip(text) {
  const chip = el("span", "findsrc", text);
  chip.title = text;
  return chip;
}

// The record of the run that judged it. Opened through the same reader
// every other engine-store run uses: those turns ran under the analyst's
// read-only scoping, so they are read and never resumed.
function triageLink(f) {
  const t = f.triage || {};
  const btn = el("button", "btn tiny ghost", "See what it checked");
  tip(btn, "Opens the conversation brAIn had about this finding. It is a "
    + "record — you can read it and ask a new chat about it, not continue it.");
  btn.addEventListener("click", () => viewConversation({
    id: t.run_id,
    source: "triage",
    title: f.text || "",
    age: t.at ? timeAgo(new Date(t.at * 1000).toISOString()) : "",
  }));
  return btn;
}

const LEGACY_PLAN_MARK = "this plan was written before brAIn checked";
function planRefused(plan) {
  if (!plan || typeof plan !== "object" || !Object.keys(plan).length) return false;
  if (plan.can_fix && (plan.ops || []).length) return false;
  if (!(plan.summary || (plan.steps || []).length || plan.at
        || plan.ops_refused || plan.needs_you)) return false;
  return !String(plan.ops_refused || "").startsWith(LEGACY_PLAN_MARK);
}

// ===================================================================== Today
// docs/design/ui-redesign-2026-10.md, "The first screen". One screen for
// deciding: a safety banner only while something is urgent, the status
// line, the queue, To Do and the History drawer. Every finding,
// question, suggestion, name tidy and assessed update is the SAME card —
// a meta line with one status chip, a title, at most three lines of body,
// the fix in two, one Details disclosure and one row of presses — because
// a queue whose cards are five different shapes is a queue somebody has
// to learn five times. The presses on a case are still the server's
// (`answers.py`); this file lays them out and holds no table of what a
// verb does.

const CHIP_WORDS = {
  urgent: "Urgent", problem: "Problem", tidy: "Tidy-up", suggestion: "Suggestion",
  question: "Question" };

const todayState = {
  groupOpen: {},           // a group somebody closed (or opened again) this visit
  extras: { tidy: null, updates: [] },  // /api/today: the cards no store owns
  history: null,           // /api/history, fetched when the drawer opens
  histFilter: "snoozed",
  histBusy: false,
  ticked: null,            // tidy rows ticked on the card (null: all of them)
  briefOpen: false,
};

// The row a person reads on a card (#2365): ONE answer, at most two plainly
// different ways to decline or put it off, and the ⋯ for every other press,
// in the same words at every width. A problem used to show Go ahead,
// Respond, Check again, Dismiss, Snooze, Ignore and the ⋯, and a question
// Yes, Respond, No, Snooze, Doesn't apply — five ways to say "not this"
// that read alike. Decided by each press's verb (the server's wire ids),
// never its words; the routes do not move, only where a press sits.
const POSTPONE_VERBS = ["not_now"];
// In the order one is chosen: the correction first (it is the one that
// teaches), then the softer ways to close a card.
const DECLINE_VERBS = ["wrong", "no", "decline", "drop", "not_applicable", "dismiss"];
// The ⋯'s order: how a household usually ends a card (Done, To Do) first,
// then any other answer, Respond, Check again, the quiet closes, Ask.
const MENU_RANK = { done: 0, complete: 0, ack: 0, todo: 1, respond: 3, recheck: 4,
  not_now: 5, not_applicable: 6, dismiss: 6, wrong: 6, no: 6, decline: 6, drop: 6,
  discuss: 7 };
const menuRank = (verb) => (verb in MENU_RANK ? MENU_RANK[verb] : 2);

// Splits a card's answers into the row and the ⋯: `{shown, hidden}`, each
// in the server's order. The lead is the press marked primary, or the first
// that is neither a decline nor a postpone; then the first postpone and the
// first decline (two declines where nothing postpones).
function splitAnswers(answers) {
  const list = answers || [];
  const soft = (a) => POSTPONE_VERBS.includes(a.verb) || DECLINE_VERBS.includes(a.verb);
  const lead = list.find((a) => a.primary) || list.find((a) => !soft(a)) || null;
  const keep = new Set(lead ? [lead] : []);
  const postpone = list.find((a) => !keep.has(a) && POSTPONE_VERBS.includes(a.verb));
  if (postpone) keep.add(postpone);
  for (const verb of DECLINE_VERBS) {
    if (keep.size >= (lead ? 3 : 2)) break;
    const a = list.find((x) => !keep.has(x) && x.verb === verb);
    if (a) keep.add(a);
  }
  return { shown: list.filter((a) => keep.has(a)), hidden: list.filter((a) => !keep.has(a)) };
}

// "9 min ago", the status line's own words (`brain_status.ago`), worked out
// here against the viewer's clock so the line moves between polls.
function agoWords(epoch) {
  const s = Math.max(0, Date.now() / 1000 - (Number(epoch) || 0));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return `${d} day${d === 1 ? "" : "s"} ago`;
}

// "Wed" inside a week, "12 Oct" past it — a snooze's own words.
function untilWords(epoch) {
  const secs = (Number(epoch) || 0) - Date.now() / 1000;
  const d = new Date(epoch * 1000);
  if (secs < 6 * 86400) return WEEKDAY_WORDS[d.getDay()];
  return shortDate(epoch);
}

// ---- the card --------------------------------------------------------------

function statusChip(kind) {
  const known = Object.prototype.hasOwnProperty.call(CHIP_WORDS, kind);
  const chip = el("span", "chip-status", CHIP_WORDS[known ? kind : "problem"]);
  chip.dataset.kind = known ? kind : "problem";
  return chip;
}

// The shell every card on Today is built from. `meta` is plain text after
// the chip — an item's state is words, never a second chip.
function qCard({ id, chip, meta, title, body, counted = true, who = null }) {
  const card = el("article", "card-x qcard");
  if (id) card.dataset.caseId = id;
  card.dataset.chip = CHIP_WORDS[chip] ? chip : "problem";
  if (counted) card.dataset.counted = "1";
  const line = el("div", "meta");
  line.appendChild(statusChip(chip));
  (meta || []).filter(Boolean).forEach((t) => line.appendChild(el("span", "item-state", t)));
  card.appendChild(line);
  card.appendChild(el("h3", "card-title", prettyText(title || "")));
  const whoLine = qWho(who);
  if (whoLine) card.appendChild(whoLine);
  if (body) card.appendChild(el("p", "card-body", prettyText(body)));
  return card;
}

// A row about several things names only what fits in its sentence; the
// count line says how many, and Show all opens every one by the name a
// person reads (`cases._item_list`, #437). Open/closed survives a repaint.
const itemsOpen = new Set();
function caseItemsNodes(row) {
  const labels = row.item_labels || [];
  if (labels.length < 2) return [];
  const line = el("p", "qitems");
  line.appendChild(el("span", null, `${labels.length} ${row.items_noun || "items"}`));
  const btn = el("button", "btn-secondary qitemsbtn", "Show all");
  line.appendChild(btn);
  const list = el("ul", "qitemlist");
  labels.forEach((t) => list.appendChild(el("li", null, prettyText(t))));
  const paint = () => {
    const open = itemsOpen.has(row.id);
    list.hidden = !open;
    btn.textContent = open ? "Hide" : "Show all";
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  };
  btn.addEventListener("click", () => {
    if (itemsOpen.has(row.id)) itemsOpen.delete(row.id); else itemsOpen.add(row.id);
    paint();
  });
  paint();
  return [line, list];
}

// Who acts, in one line straight under the title: "brAIn can fix this.",
// "This needs you." or "brAIn needs an answer." Decided on the server off
// the card's own primary press (`answers.who_acts`), so the line and the
// button under it cannot disagree — the owner's "it's kind of unclear when
// I need to do something vs it". A card with no press carries none, and
// neither does one whose line only says it waits on the person
// (`answers.restates_heading`): Needs you's heading and its section titles
// already say that, and three question cards each saying "brAIn needs an
// answer." under "Questions for you" was one sentence four times.
function qWho(who) {
  if (!who || !who.line || who.restates) return null;
  const p = el("p", "qwho", who.line);
  p.dataset.who = who.who || "";
  return p;
}

// "Fix", then what to do, whole: the step is what a person agrees to, so it
// is never cut behind More (#1739). Who would do it is said by the primary
// button under it (Plan, Apply or Add to To Do), so the heading is one word.
function qFix(text) {
  const box = el("div", "qfix");
  box.appendChild(el("span", "qfixhead", "Fix"));
  box.appendChild(el("p", "qfixtext", prettyText(text)));
  return box;
}

// A card's body ends in an ellipsis past a few lines, so the cause must
// have a way to be read whole (1563). It is the card's one expander: its
// Details, whose summary reads "More" when the body above it is cut (found
// after layout, since a width decides what is cut), and opening it releases
// the clamp. A "More" beside a "Details" was two expanders for one card
// (#1866). Open stays open across a repaint, by the card's id. The Fix is
// never cut.
const cardsExpanded = new Set();
function qMoreRefresh(root) {
  (root || document).querySelectorAll(".qcard").forEach((card) => {
    const id = card.dataset.caseId || "";
    const box = card.querySelector(":scope > details.qdetails");
    if (!box) return;
    const summary = box.querySelector(":scope > summary");
    if (id && cardsExpanded.has(id)) box.open = true;
    if (!box.open) {
      const cut = [...card.querySelectorAll(":scope > .card-body")]
        .some((n) => n.scrollHeight > n.clientHeight + 1);
      if (summary) {
        summary.textContent = cut ? "More" : "Details";
        summary.classList.toggle("qcontinued", cut);
      }
    }
    if (box.dataset.kept) return;
    box.dataset.kept = "1";
    box.addEventListener("toggle", () => {
      if (!id) return;
      if (box.open) cardsExpanded.add(id); else cardsExpanded.delete(id);
    });
  });
}

function qDetails() {
  const box = el("details", "qdetails");
  box.appendChild(el("summary", null, "Details"));
  return box;
}

function qDetailLine(box, label, text) {
  if (!text) return;
  const p = el("p", "qdline");
  p.appendChild(el("span", "qdlabel", label));
  p.appendChild(el("span", null, prettyText(text)));
  box.appendChild(p);
}

function qButton(label, primary) {
  return el("button", primary ? "btn-primary" : "btn-secondary", label);
}

// The words for how sure, and how much it matters. Words and never a
// number: 0.62 and 0.68 are the same claim.
const CASE_STAKES = { high: "matters a lot", medium: "worth knowing", low: "minor" };
function caseConfidence(value) {
  if (typeof value !== "number") return "";
  if (value >= 0.8) return "confident";
  if (value >= 0.5) return "fairly sure";
  return "not sure";
}

// How soon to act, from what is at stake (`answers.act_tier`, #1327): the
// first words after the chip on every finding's card. Not on an Urgent
// card, whose chip already says it.
const ACT_WORDS = { today: "Act today", soon: "Soon", whenever: "When convenient" };
const ACT_RANK = { today: 0, soon: 1, whenever: 2 };
function actWords(row) {
  if (!row || row.urgent || row.chip === "urgent") return "";
  return ACT_WORDS[row.act] || "";
}

// What the meta line says after the chip: where it came from, and the
// item's state as words — "Snoozed until Wed", "Unchecked", "Applying".
// A guess's topic is the id of the card it came out of ("user-1790086617"
// for one you asked), which is what the store keeps and nothing a person
// has ever seen. The card it names is on the Insights tab, by its title.
function sourceTitleText(title) {
  const t = String(title || "");
  if (!t) return "";
  const card = state.insights.find((i) => i.id === t || i.category === t);
  if (card) return card.eyebrow || card.category_title || card.title || t;
  if (/^user-\d+$/.test(t)) return "Your question";
  return t;
}

// What a row names its producer as: the server's one wording
// (`source_name`, `server._producer_label`), and the stored title only for
// a payload from before it — never a raw `check:`/`user-`/`custom-` id.
function sourceName(row) {
  if (!row) return "";
  if (row.source_name) return row.source_name;
  const t = sourceTitleText(row.source_title || "");
  return /^(check:|custom-|user-\d)/.test(t) ? "" : t;
}

// What a finding costs the household, as one word (`importance.class_of`,
// #1691): Security, Safety, Feature or Cosmetic, first on the meta line.
const IMPORTANCE_WORDS = { security: "Security", safety: "Safety",
  feature: "Feature", cosmetic: "Cosmetic" };
const IMPORTANCE_RANK = { security: 0, safety: 1, feature: 2, cosmetic: 3 };
function importanceWord(row) {
  return IMPORTANCE_WORDS[(row || {}).importance] || "";
}

// The producer's name ("Automations sending an integration's action to
// another's device") is not on the face of a finding's card: as a line over
// the title it read as a rule-check ticket (#1739). It is the card's Source
// in Details.
function caseMeta(row) {
  const out = [];
  const weight = importanceWord(row);
  if (weight) out.push(weight);
  const act = actWords(row);
  if (act) out.push(act);
  const fs = row.finding_status;
  if (fs === "planning") out.push("Planning");
  else if (fs === "planned") out.push("Plan ready");
  else if (fs === "fixing") out.push("Applying");
  else if (fs === "fixed") out.push(row.ended && row.ended.when
    ? `Applied ${shortDate(row.ended.when)}` : "Applied");
  if (row.waiting_look || row.unchecked) out.push("Unchecked");
  if (row.hold && row.hold.said) {
    // "Don't remind me" holds a check's card until its report changes
    // (#602): no date to give, so the meta says what it waits for and the
    // answer that asked for it.
    const said = String(row.hold.said);
    const short = said.length > 80
      ? said.slice(0, 80).replace(/\s+\S*$/, "") + "…" : said;
    out.push(`Muted until it changes — you said “${short}”`);
  } else if (row.snoozed_until && row.snoozed_until * 1000 > Date.now()) {
    out.push(`Snoozed until ${untilWords(row.snoozed_until)}`);
  }
  if (row.checked_at) {
    out.push("confirmed " + timeAgo(new Date(row.checked_at * 1000).toISOString()));
  }
  // A guess is about the day it was made, so the card says when that was.
  if (row.asked_at) out.push("asked " + agoWords(row.asked_at));
  return out;
}

// The plan a read-only run wrote, on the card that would carry it out.
// "What could go wrong" stays on the face of an Apply card — it is the
// other half of what somebody is consenting to — and a plan that is out of
// date or that brAIn will not carry out says so in one line.
function casePlanNode(row) {
  const plan = row.plan || {};
  const legacy = String(plan.ops_refused || "").startsWith(LEGACY_PLAN_MARK);
  if (row.finding_status === "planned" && legacy) {
    return el("p", "qplanline", "This plan is out of date.");
  }
  if (planRefused(plan)) {
    const box = el("div", "qplanline");
    box.appendChild(el("span", "qfixhead", "brAIn can't apply this"));
    if (plan.summary) box.appendChild(el("p", "qfixtext", prettyText(plan.summary)));
    return box;
  }
  if (row.finding_status !== "planned" && row.finding_status !== "planning") return null;
  const box = el("div", "qplan");
  box.appendChild(el("span", "qfixhead", "What Apply will change"));
  if (plan.summary) box.appendChild(el("p", "qfixtext", prettyText(plan.summary)));
  if ((plan.steps || []).length) {
    const list = el("ol", "findsteps");
    plan.steps.forEach((s) => list.appendChild(el("li", null, prettyText(s))));
    box.appendChild(list);
  }
  if (plan.risk) box.appendChild(el("p", "findrisk", `What could go wrong: ${plan.risk}`));
  return box;
}

// Everything that makes a claim checkable, behind one disclosure: where it
// came from, why, what was read, the full steps and diff of a plan, the
// entity's id, and any rows a run refused.
function caseDetailsBody(box, row) {
  qDetailLine(box, "Source", sourceName(row));
  if (row.detail && row.detail.length > 180) qDetailLine(box, "In full", row.detail);
  const why = [caseConfidence(row.confidence), CASE_STAKES[row.stakes] || ""]
    .filter(Boolean).join(" · ");
  qDetailLine(box, "Why", why);
  if (row.entity_id) {
    qDetailLine(box, "Entity", [row.entity_name, row.area].filter(Boolean).join(" · "));
    box.appendChild(el("code", "qdid", row.entity_id));
  }
  if ((row.evidence || []).length) {
    const list = el("ul", "caseevlist");
    row.evidence.slice(0, 6).forEach((item) => {
      const li = el("li", null);
      const name = el("span", "caseevent", prettyText(item.entity || ""));
      if (item.entity) name.title = item.entity;
      li.appendChild(name);
      li.appendChild(el("span", "caseevval", prettyText(item.value || "")));
      if (item.when) li.appendChild(el("span", "caseevwhen", item.when));
      list.appendChild(li);
    });
    qDetailLine(box, "What it read", " ");
    box.appendChild(list);
  }
  if ((row.actions || []).length) {
    const list = el("ul", "caseactlist");
    row.actions.slice(0, 6).forEach((act) => {
      const li = el("li", null);
      li.appendChild(el("span", "caseactlabel", prettyText(act.label || "")));
      li.appendChild(el("span", "caseactconsent",
        act.consent ? "would ask you first" : "brAIn can do this"));
      list.appendChild(li);
    });
    qDetailLine(box, "What could be done", " ");
    box.appendChild(list);
  }
  const plan = row.plan || {};
  if (plan.ops_refused && !String(plan.ops_refused).startsWith(LEGACY_PLAN_MARK)) {
    qDetailLine(box, "Not in the plan", plan.ops_refused);
  }
  if (plan.can_fix) planContract(box, { ...plan, ops_refused: "" });
  if (row.result) qDetailLine(box, "Last time brAIn looked", row.result);
  if ((row.changed || []).length) {
    const list = el("ul", "findchanged");
    row.changed.slice(0, 8).forEach((c) => list.appendChild(el("li", null, prettyText(c))));
    box.appendChild(list);
  }
  const seen = triageLine(caseTriageRow(row));
  if (seen) box.appendChild(seen);
  qTechnical(box, row.technical);
}

// The paths, tool names and codes a model wrote, taken out of the card's
// sentences and kept here, under Details, for whoever wants them (#563).
function qTechnical(box, items) {
  if (!(items || []).length) return;
  qDetailLine(box, "Technical details", " ");
  const list = el("ul", "qtechlist");
  items.slice(0, 8).forEach((t) => {
    const li = el("li", null);
    li.appendChild(el("code", "qdid", String(t)));
    list.appendChild(li);
  });
  box.appendChild(list);
}

// A case in the shape `triageLine` reads.
function caseTriageRow(row) {
  const look = (row.triage && row.triage.verdict) ? row.triage : (row.investigation
    ? { verdict: "elevated", reason: "", run_id: row.investigation.run_id }
    : null);
  return look ? { triage: look, text: row.claim } : { triage: {} };
}

// The line under a card whose run is in flight: nothing to press, and a
// card with no buttons and no sentence reads as dead.
function phaseLine(text) {
  const busy = el("div", "phase");
  busy.appendChild(el("span", "orbit"));
  busy.appendChild(el("span", null, text));
  return busy;
}

// The answers that are a "no" open the reason box. Ignore's is the one
// with a tick box: "Ignore all like this" mutes the rule that raised it,
// which is what "Stop raising these" used to be a separate press for.
const IGNORE_VERBS = new Set(["wrong", "decline", "drop", "no"]);

// A house-book question reads as a question (1586): no "House book:" lead on
// the title (the chip says Question and the meta says where it came from)
// and no account of what brAIn looked up first on a stored row (new rows are
// written without it), because that narration made it read as a fault.
const isBookRow = (r) => !!r && r.source === "house_book";
function bookQuestionWords(r, title, body) {
  if (!isBookRow(r)) return { title, body };
  return {
    title: String(title || "").replace(/^House book:\s*/, ""),
    body: String(body || "").replace(/\s*brAIn looked in Home Assistant first:.*$/s, ""),
  };
}

function makeCase(row) {
  const said = bookQuestionWords(row, row.claim, row.detail);
  // A fix brAIn already applied is headed by what changed, not by the
  // problem it ended, and its row is Done and Undo with Ask behind the ⋯:
  // read as a problem with Respond beside Undo, it looked like one still
  // open (#1821). Applied is the server's own reading (`answers.situation`
  // says "change" only for a fix it made): an informational note is filed
  // as `kind: change` too, and is "acknowledge", never "Fixed".
  const applied = row.situation === "change";
  const title = applied && !/^fixed\b/i.test(said.title || "")
    ? `Fixed: ${said.title}` : said.title;
  const card = qCard({
    id: row.id, chip: row.chip || (row.urgent ? "urgent" : "problem"),
    meta: caseMeta(row), title, body: said.body, who: row.who,
    counted: !isBookRow(row),
  });
  card.dataset.situation = row.situation || "";
  caseItemsNodes(row).forEach((n) => card.appendChild(n));
  if ((row.checks || []).length) card.appendChild(verifyChecksNode(row));

  const plan = casePlanNode(row);
  const ran = row.finding_status === "fixed" || row.finding_status === "needs_you";
  const gap = row.situation === "gap";
  if (row.fix && !ran && !gap && !(plan && plan.classList.contains("qplan"))) {
    card.appendChild(qFix(row.fix));
  }
  if (plan) card.appendChild(plan);
  if (row.finding_status === "fixed") {
    // What Undo will put back, before anybody presses it: safety-critical,
    // so it is on the face of the card and not behind Details.
    card.appendChild(el("p", "qundoline", fixFootLine(row)));
  } else if (row.finding_status === "needs_you" && row.result) {
    card.appendChild(el("p", "qfixtext", prettyText(String(row.result).split("\n\n")[0])));
  }

  // The report this finding is also on, so the two are one story.
  const from = insightForCase(row);
  if (from) {
    card.appendChild(crossLink("From ", from.title || "a report",
      () => openInsightCard(from.id)));
  }

  const more = qDetails();
  caseDetailsBody(more, row);
  card.appendChild(more);

  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const answers = row.answers || [];
  if (!answers.length) {
    if (row.finding_status === "planning") {
      actions.appendChild(phaseLine("Working out what it would change — nothing is changing yet"));
    } else if (row.finding_status === "fixing") {
      actions.appendChild(phaseLine("Applying — this can take a few minutes"));
    }
  }
  const { shown, hidden } = splitAnswers(answers);
  shown.forEach((answer) => {
    if (gap && answer.verb === "answer") {
      card.appendChild(gapAnswerBox(row.id, answer.route, {
        hint: answer.ask, placeholder: answer.placeholder, prefill: answer.prefill,
        done: answer.done }, btns));
      return;
    }
    const btn = qButton(answer.label, answer.primary);
    btn.dataset.verb = answer.verb;
    btns.push(btn);
    actions.appendChild(btn);
    btn.addEventListener("click", () => answer.instruct
      ? instructThenFix(row, answer, btns)
      : answer.note
        ? askThenRun(row, answer, btns)
        : runAnswer(row, answer, btns));
  });
  card.appendChild(actions);
  const respond = !gap && !applied ? addRespond(card, row.id, row.thread, btns) : null;
  const menu = caseOverflow(row, btns, hidden, respond);
  if (menu) { btns.push(menu); actions.appendChild(menu); }
  if (applied) {
    // No Respond on an applied fix, but what was already said stays read.
    const said = respondThread(row.thread);
    if (said) card.appendChild(said);
  }
  return card;
}

// *Updates to check* (#1944): one line per change a recent update made
// because the owner asked, each with the one thing to try and its own
// answer. An answered line says who answered and what was found — the
// owner, or brAIn's own check when they asked it to check (#1948) — with
// Undo, which opens the line again.
function verifyChecksNode(row) {
  const list = el("ol", "qchecks");
  const key = (row.origin || {}).key;
  row.checks.forEach((c) => {
    const li = el("li", "qcheck");
    li.dataset.line = c.id;
    li.appendChild(el("p", "qcheckchange", c.change));
    if (c.try) {
      li.appendChild(el("p", "qchecktry",
        `Try this: ${c.try[0].toLowerCase()}${c.try.slice(1)}`));
    }
    const acts = el("div", "qcheckacts");
    li.appendChild(acts);
    if (!c.answer) {
      acts.appendChild(el("span", "qcheckask", "Works now?"));
      const yes = qButton("Yes", false);
      const no = qButton("No", false);
      acts.append(yes, no);
      yes.addEventListener("click", () => checkLine(key, c.id, true, "", [yes, no]));
      no.addEventListener("click", () => openNoteForm(li, acts,
        (text, formBtns) => checkLine(key, c.id, false, text, [yes, no, ...formBtns]), {
          hint: "What still happens? (optional)",
          placeholder: "It still does what it did before.", send: "No" }));
    } else {
      const who = c.by === "brain" ? "brAIn checked" : "You said";
      const what = c.answer === "held" ? "it works now." : "it still does not work.";
      const line = el("p", "qcheckanswer", `${who}: ${what}`
        + (c.note ? ` ${prettyText(c.note)}` : ""));
      line.dataset.answer = c.answer;
      acts.appendChild(line);
      const undo = qButton("Undo", false);
      acts.appendChild(undo);
      undo.addEventListener("click", () => checkLineUndo(key, c.id, [undo]));
    }
    list.appendChild(li);
  });
  return list;
}

async function checkLine(key, line, fixed, note, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${key}/check`, {
      method: "POST", body: JSON.stringify({ line, fixed, note }) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    toast(data.said || "Noted", data.undo);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

async function checkLineUndo(key, line, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/finding/${key}/check/undo`, {
      method: "POST", body: JSON.stringify({ line }) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    toast(data.said || "Taken back");
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ---- Respond: one line to brAIn under a card ---------------------------
//
// "These buttons don't cover what needs to happen here … maybe the button
// is like Respond and I just type one quick instruction or response to
// brAIn and it either does that to fix it, write it to memory, or
// whatever" — the owner. Respond is the FIRST button in a card's answer
// row, and the box it opens sits under the row: "I don't think I want the
// enter text box all the time. The first button should be Respond, clicking
// that opens the text box." What is typed goes to `/api/case/<id>/respond`,
// which reads it the way Morph's reply line is read (`server._morph_reply`):
// a fix is PLANNED with the words as the change (Apply is still its own
// press), "it's off on purpose, remember that" ends the card as Wrong with
// the reason, done, To Do, snooze, or an answer in words. The answer is a
// held task on the server, so the card polls; what brAIn said is the toast,
// with Undo when an ending was taken, and the last turns stay on the card.
// What is typed survives a repaint of Today and the box closing
// (`respondDrafts`, per case id, in memory), an open box stays open through
// a repaint (`respondOpen`), and a reply still being answered keeps its
// line through one (`respondPending`).
const respondDrafts = {};
const respondPending = {};
const respondOpen = {};
const RESPOND_POLL_MS = 1500;
const RESPOND_WAIT_MS = 5 * 60 * 1000;

function respondThread(thread) {
  const turns = (thread || []).filter((t) => t && t.text).slice(-2);
  if (!turns.length) return null;
  const box = el("div", "qthread");
  turns.forEach((t) => {
    const p = el("p", "qturn" + (t.who === "brain" ? " brain" : " you"));
    p.appendChild(el("span", "qturnwho", t.who === "brain" ? "brAIn" : "You"));
    p.appendChild(el("span", null, prettyText(t.text)));
    box.appendChild(p);
  });
  return box;
}

function addRespond(card, id, thread, btns) {
  if (!id) return;
  // What was said is read before the presses that answer it (#1990): a
  // reply under the buttons was a reply read after deciding.
  const said = respondThread(thread);
  if (said) {
    if (btns && btns.actions && btns.actions.parentNode === card) card.insertBefore(said, btns.actions);
    else card.appendChild(said);
  }
  const form = el("form", "qrespond");
  form.dataset.caseId = id;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "qrespondin";
  input.maxLength = 500;
  input.placeholder = "A fix, a reason, a question";
  input.setAttribute("aria-label", "Respond to brAIn about this");
  input.setAttribute("enterkeyhint", "send");
  input.value = respondDrafts[id] || "";
  const send = el("button", "btn-secondary qrespondgo", "Send");
  send.type = "submit";
  const empty = () => !input.value.trim();
  send.disabled = empty() || !!respondPending[id];
  input.disabled = !!respondPending[id];
  form.append(input, send);
  card.appendChild(form);
  if (respondPending[id]) form.appendChild(phaseLine("brAIn is reading that…"));

  // The press that opens it is Respond in the card's ⋯ (#2365): the row
  // carries one answer and the ways to say no; this returns that press.
  const formId = `qrespond-${String(id).replace(/[^A-Za-z0-9_-]/g, "_")}`;
  form.id = formId;
  const show = (on, focus) => {
    const visible = on || !!respondPending[id];
    form.hidden = !visible;
    if (on) respondOpen[id] = true; else delete respondOpen[id];
    if (on && focus) input.focus();
  };
  show(!!respondOpen[id], false);
  form.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !respondPending[id]) {
      ev.preventDefault();
      show(false);
    }
  });
  input.addEventListener("input", () => {
    respondDrafts[id] = input.value;
    send.disabled = empty();
  });
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (!empty() && !respondPending[id]) sendRespond(id, input.value.trim(), form, btns);
  });
  return () => show(form.hidden, true);
}

async function sendRespond(id, text, form, btns) {
  const all = (btns || []).concat([...form.querySelectorAll("input, button")]);
  all.forEach((b) => { b.disabled = true; });
  try {
    await api(`api/case/${encodeURIComponent(id)}/respond`, {
      method: "POST", body: JSON.stringify({ text }) });
  } catch (e) {
    toast(e.message || "brAIn could not take that just now");
    all.forEach((b) => { b.disabled = false; });
    return;
  }
  delete respondDrafts[id];
  delete respondOpen[id];
  respondPending[id] = Date.now();
  form.appendChild(phaseLine("brAIn is reading that…"));
  let result = null;
  while (Date.now() - respondPending[id] < RESPOND_WAIT_MS) {
    await new Promise((r) => setTimeout(r, RESPOND_POLL_MS));
    try {
      result = await api(`api/case/${encodeURIComponent(id)}/respond`);
    } catch (e) {
      result = null;
    }
    if (result && result.state !== "running") break;
  }
  delete respondPending[id];
  await refreshToday();
  renderFindings();
  if (!result || result.state === "running") {
    toast("brAIn is still working on that — the card will show its answer");
  } else {
    toast(result.say || "Done", result.undo || undefined);
    if ((result.routes || []).includes("case_ending")) {
      refreshStatus().catch(() => {}); fastPoll();
    }
  }
}

// ---- presses on a case -------------------------------------------------------

function syncFeed() {
  return refreshCases().then(() => {
    if (currentView === "findings") renderFindings();
  });
}

async function refreshCases() {
  try {
    takeCases(await api("api/cases"));
  } catch (e) {
    // Transient: the screen keeps what it last showed rather than blanking.
  }
}

function takeCases(data) {
  if (!data) return;
  state.cases = data.cases || [];
  state.names = data.names || {};
  state.casesLoaded = true;
  updateFindBadge(data.open);
  renderIfChanged();
}

function absorbAnswer(data) {
  if (!data) return;
  if (Array.isArray(data.cases)) takeCases(data);
  if (Array.isArray(data.findings)) takeFindings(data);
}

// Everything a press can have moved, read together before the screen is
// painted: the queue, the findings it is derived from, To Do and the
// suggestions — a row moved by a press must not be drawn off a stale copy
// of the list it left.
async function refreshToday() {
  await Promise.all([refreshCases(), refreshFindings(), refreshTodo(),
                     refreshProposalData(), refreshTodayExtras()]);
}

async function runAnswer(row, answer, btns, note, ignoreAll, change, stopWatching,
                         stopRaising, notRoomAir) {
  const finding = caseAsFinding(row);
  if (answer.verb === "recheck" && finding) {
    return recheckFinding(finding, btns, btns.find((b) => b.dataset.verb === "recheck"));
  }
  if (answer.verb === "discuss" && finding) return discussFinding(finding, btns);
  btns.forEach((b) => { b.disabled = true; });
  try {
    // "Stop watching <it>" first: the rule is written against the report,
    // which the Ignore below takes off the list. A refusal stops the press
    // before anything is ended, so nothing is half done.
    let watched = "";
    if (stopWatching && finding) {
      const got = await api(`api/finding/${finding.ts}/stop_watching`, { method: "POST" });
      watched = ` — and brAIn has stopped watching ${got.name || "it"}`;
    } else if (stopRaising && finding) {
      // This rule about this thing, for good: written before the Ignore,
      // which then carries it instead of reading the note as "not now".
      await api(`api/finding/${finding.ts}/stop_raising`, {
        method: "POST", body: JSON.stringify({ note: note || "" }) });
    }
    // The thermometer's placement: written before the Ignore too, so the
    // Ignore's Undo takes it back with the report it was written under.
    if (notRoomAir && finding) {
      const got = await api(`api/finding/${finding.ts}/not_room_air`, { method: "POST" });
      watched += ` — and brAIn no longer reads ${got.name || "it"} as a room's air`;
    }
    const data = await api(answer.route.replace(/^\//, ""), {
      method: answer.method || "POST",
      // A Fix box sends the change and never a note, so at most one of
      // these is set.
      ...(change ? { body: JSON.stringify({ change }) } : {}),
      ...(note ? { body: JSON.stringify({ note }) } : {}),
    });
    absorbAnswer(data);
    // "Ignore all like this": the rule that raised it stops raising
    // anything, through the same route the mute always had.
    let muted = "";
    if (ignoreAll && row.source && row.mutable) {
      try {
        await api("api/findings/mute", {
          method: "POST", body: JSON.stringify({ source: row.source }) });
        muted = " — and everything like it";
      } catch (e) {
        muted = ` — but could not stop the rest: ${e.message}`;
      }
    }
    await refreshToday();
    renderFindings();
    const when = data && data.snoozed_until;
    toast(data && data.held ? "Muted until something about it changes"
          : when ? `Snoozed until ${untilWords(when)}`
               : ((data && data.said) || answer.done || answer.label) + muted + watched,
          data && data.undo);
    if (answer.verb === "fix" || answer.verb === "apply") {
      refreshStatus().catch(() => {}); fastPoll();
    }
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// What a card is about, by the house's name: the entity's, else "this".
function caseThingName(row) {
  return String(row.entity_name || "").trim() || "this";
}

function askThenRun(row, answer, btns) {
  const ignore = IGNORE_VERBS.has(answer.verb) && answer.verb !== "no";
  openNoteForm(btns.card, btns.actions,
    (text, formBtns, all, watch, pair, air) => runAnswer(row, answer, btns.concat(formBtns),
      text, all, undefined, watch, pair, air), {
      hint: answer.ask || (ignore ? "Why? (helps brAIn learn)"
        : answer.verb === "no" ? "Why not? (helps brAIn learn)" : "Optional."),
      placeholder: answer.placeholder || answer.prefill
        || "That sensor always reads on — it's not stuck.",
      send: answer.label,
      prefill: answer.prefill || "",
      check: ignore && answer.verb === "wrong" && row.mutable
        ? "Ignore all like this" : "",
      // Absent on safety, security and protected things (`watch_off`).
      pair: ignore && answer.verb === "wrong" && row.watch_off
        ? `Stop raising this about ${caseThingName(row)}` : "",
      watch: ignore && answer.verb === "wrong" && row.watch_off
        ? `Stop watching ${caseThingName(row)}: no check looks at it again` : "",
      // On a report that judged a room by one thermometer (`room_air_off`).
      air: ignore && answer.verb === "wrong" && row.room_air_off
        ? `${caseThingName(row)} doesn't measure the room's air: leave it out of room and heat checks` : "",
      chips: ignore ? answer.chips || [] : [],
    });
}

// Fix: a short box holding the card's own suggested change, by name, which
// the person may edit or replace. What they send rides to the plan route as
// `{change}` — the agreed change `_run_plan` drafts from — and the card then
// shows exactly what Apply will change. An empty box is a plain plan run.
function fixBoxOptions(answer, suggestion) {
  return {
    hint: answer.ask || "What should brAIn change? Edit its suggestion or write your own.",
    placeholder: answer.placeholder || "Turn the hall light off at 23:00 instead.",
    send: "Fix",
    prefill: prettyText(suggestion || ""),
  };
}

function instructThenFix(row, answer, btns) {
  openNoteForm(btns.card, btns.actions,
    (change, formBtns) => runAnswer(row, answer, btns.concat(formBtns), "", false, change),
    fixBoxOptions(answer, answer.prefill || row.fix));
}

// "Report to brAIn": a card or a reply that says brAIn cannot do
// something, filed in one press through the development loop's own "What
// do you want to fix?" box (`/api/devloop/look`) — the same run, the same
// issue, the same caps. Offered only while the loop is on (`devloop` on
// /api/status), and only where the words say brAIn could not: offered on
// every card it would be a press beside every decision that most cards are
// not about, and the owner's ask was for the "can't do" ones.
const CANT_RE = /\b(?:can(?:'|\u2019)?t|cannot|can not|unable to|not able to|isn(?:'|\u2019)?t able to)\b/i;

function devloopOn() {
  return !!(state.status && state.status.devloop);
}

function saysBrainCannot(...texts) {
  return texts.some((t) => CANT_RE.test(String(t || "")));
}

async function reportToBrain(title, text) {
  const topic = (`brAIn said it cannot do this: "${String(title || "").trim()}"`
    + (text ? ` — ${String(text).replace(/\s+/g, " ").trim()}` : "")).slice(0, 500);
  try {
    await api("api/devloop/look", { method: "POST", body: JSON.stringify({ topic }) });
    toast("Reported. The development loop files it when it is ready");
    return true;
  } catch (e) {
    let msg = e.message;
    try { msg = JSON.parse(msg).error || msg; } catch (_) { /* plain text */ }
    toast("Could not report it: " + msg);
    return false;
  }
}

function reportMenuItem(title, text) {
  return ["", "Report to brAIn", "File this as something brAIn should be able to "
    + "do. It goes to the development loop.", () => reportToBrain(title, text)];
}

// The ⋯: every press the row leaves out, as words with no glyph in front
// of them.
function caseOverflow(row, btns, hidden = [], respond = null) {
  // Every press the row does not show (`splitAnswers`), the server's own ⋯
  // (`answers.more`) and Respond, ordered so Done and To Do come first.
  // Nothing is cut: a press that is not on the row is here.
  const seen = new Set();
  const all = hidden.concat(row.more || []).filter((item) => {
    if (seen.has(item.verb)) return false;
    seen.add(item.verb);
    return true;
  });
  const ranked = all.map((item) => [menuRank(item.verb), item, () => runCaseOverflow(row, item, btns)]);
  if (respond) {
    ranked.push([menuRank("respond"), { label: "Respond",
      hint: "Tell brAIn a fix, a reason or a question about this card." }, respond]);
  }
  ranked.sort((a, b) => a[0] - b[0]);
  const items = ranked.map(([, item, fn]) => ["", item.label, item.hint || "", fn]);
  // A change brAIn made with service calls can have them put back, one
  // entity at a time — the before-state the chokepoint recorded.
  const f = caseAsFinding(row);
  if (f && row.finding_status === "fixed" && (row.fix_calls || 0) > 0) {
    items.push(["", "Restore", "Set what brAIn's service calls changed back to "
      + "how it was before. You press this; brAIn never does it on its own.",
      () => restoreCalls(f, btns)]);
  }
  const shown = items;
  if (devloopOn() && (planRefused(row.plan) || saysBrainCannot(
    row.claim, row.detail, row.fix, row.result, (row.plan || {}).reason))) {
    shown.push(reportMenuItem(row.claim, row.detail || row.result
      || (row.plan || {}).reason || ""));
  }
  return shown.length ? cardMenuButton(shown) : null;
}

async function runCaseOverflow(row, item, btns) {
  const finding = caseAsFinding(row);
  if (item.verb === "discuss" && finding) return discussFinding(finding, btns);
  if (item.verb === "recheck" && finding) return recheckFinding(finding, btns);
  if (item.instruct && btns.card && btns.actions) return instructThenFix(row, item, btns);
  // A press that opens the reason box on the row opens it from here too:
  // moving it into the ⋯ (`splitAnswers`) must not drop its box.
  if (item.note && btns.card && btns.actions) return askThenRun(row, item, btns);
  return runAnswer(row, item, btns);
}

async function restoreCalls(f, btns) {
  btns.forEach((x) => { x.disabled = true; });
  try {
    const data = await api(`api/finding/${f.ts}/restore`, { method: "POST" });
    takeFindings(data);
    await refreshToday();
    renderFindings();
    const back = (data.restored || []).filter((r) => r.restored).length;
    toast(`Restored ${back} of ${(data.restored || []).length}`);
  } catch (e) {
    toast("Could not restore them: " + e.message);
    btns.forEach((x) => { x.disabled = false; });
  }
}

function caseAsFinding(row) {
  const origin = row.origin || {};
  if (origin.store !== "findings") return null;
  return {
    ts: origin.key, text: row.claim, detail: row.detail, fix: row.fix,
    severity: row.severity, source: row.source,
    source_title: row.source_title, source_name: row.source_name,
    entity_id: row.entity_id, status: "open", triage: {},
  };
}

// Every entity id in a sentence, as the name a person knows it by. Ids
// the last checks pass never saw stay ids, which is honest.
function prettyText(text) {
  const names = state.names || {};
  return String(text || "").replace(/\b[a-z_]+\.[a-z0-9_]+\b/g, (id) =>
    (names[id] && names[id].name) ? names[id].name : id);
}

// A house-book gap question is answered in words, so the box and Send are
// on the card's face (report #166: "I can't actually answer it, there's no
// send"). Its Send was a button that opened a box, and on a row still
// waiting for a look there was no Send at all. What is typed survives a
// re-render of Today (`gapDrafts`), because a poll repaints the list.
const gapDrafts = {};

function gapAnswerBox(id, route, opts, btns) {
  const form = el("div", "findnote gapanswer");
  // What to type, from the question's own hint; what the house book is
  // is said once, over the questions (`bookNote`, #2496).
  form.appendChild(el("p", "findnotehint", opts.hint
    || "Reply in a few words with what you know. Never type a code or a password here."));
  const ta = document.createElement("textarea");
  ta.className = "findnotebox";
  ta.rows = 2;
  ta.maxLength = 400;
  ta.placeholder = opts.placeholder || "Behind the boiler, the red lever.";
  ta.setAttribute("aria-label", "Your answer");
  // A draft somebody started wins; else what brAIn already holds for it,
  // to confirm or change.
  ta.value = gapDrafts[id] || opts.prefill || "";
  form.appendChild(ta);
  const row = el("div", "findnoteactions");
  const send = el("button", "btn small primary", "Send");
  // Unlike the reason box, an answer IS required: "where is the stopcock"
  // with nothing typed is not an answer, and the route refuses one.
  const unanswered = () => !ta.value.trim();
  send.dataset.verb = "answer";
  send.disabled = unanswered();
  row.appendChild(send);
  form.appendChild(row);
  ta.addEventListener("input", () => {
    gapDrafts[id] = ta.value;
    send.disabled = unanswered();
  });
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); if (!send.disabled) send.click(); }
  });
  send.addEventListener("click", async () => {
    const note = ta.value.trim();
    if (!note) return;
    const all = btns.concat([send]);
    all.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(route.replace(/^\//, ""), {
        method: "POST", body: JSON.stringify({ note }) });
      delete gapDrafts[id];
      absorbAnswer(data);
      await refreshToday();
      renderFindings();
      toast(opts.done || "Filed into memory and the house book", data && data.undo);
    } catch (e) {
      toast(e.message || "that didn't work");
      all.forEach((b) => { b.disabled = false; });
      send.disabled = unanswered();
    }
  });
  return form;
}

// ---- cards no case covers --------------------------------------------------

// A finding the case list does not cover — a row still waiting for a first
// look, or every row when the list could not be built. Shown as the same
// card with the three presses every finding has, because "I could not
// build the queue" must never render a house with problems as a house
// with none.
// The words of the answer box under a question brAIn asked (the server's
// own, `answers.answers` for an `asked` row, when a case covers it).
const ASKED_ANSWER = {
  hint: "Your answer goes into memory exactly as you write it — never type "
    + "a code or a password here.",
  placeholder: "The dog goes out then.",
  done: "Filed into memory",
};

// A house-book question's box off its own typed hint and prefill, the
// way the server words it for a case (`answers.book_step`, #2496).
function bookAnswer(f) {
  const hint = String(f.answer_hint || "");
  if (!hint) return { prefill: f.answer_prefill || "" };
  return { hint: `Reply with ${hint}. Never type a code or a password here.`,
    placeholder: hint[0].toUpperCase() + hint.slice(1), prefill: f.answer_prefill || "" };
}

function makeLooseFinding(f) {
  // A house-book gap is a question, never a Tidy-up (#502).
  // So is a question brAIn asked about the house (`findings_store.as_asked`).
  const asked = f.asked === true && f.kind === "question";
  const card = qCard({
    id: `f:${f.ts}`, chip: f.source === "house_book" ? "question" : asked ? "question"
      : f.severity === "critical" ? "urgent"
      : f.severity === "info" && !looseAtStake(f) ? "tidy" : "problem",
    meta: [importanceWord(f), f.severity === "critical" ? "" : actWords(f), f.waiting_look || !(f.triage || {}).verdict
      || (f.triage || {}).verdict === "untriaged" ? "Unchecked" : ""],
    title: bookQuestionWords(f, f.text, f.detail).title,
    body: bookQuestionWords(f, f.text, f.detail).body, who: f.who,
    counted: !isBookRow(f),
  });
  const gap = f.source === "house_book" || asked;
  if (f.fix && !gap) card.appendChild(qFix(f.fix));
  const more = qDetails();
  qDetailLine(more, "Source", sourceName(f));
  if (f.entity_id) more.appendChild(el("code", "qdid", f.entity_id));
  const seen = triageLine(f);
  if (seen) more.appendChild(seen);
  qTechnical(more, f.technical);
  card.appendChild(more);
  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const press = (label, primary, fn) => {
    const b = qButton(label, primary);
    btns.push(b);
    actions.appendChild(b);
    b.addEventListener("click", fn);
  };
  if (gap) {
    // A house-book question an older release left waiting for a look is
    // still a question: the box, not the to-do list.
    card.insertBefore(gapAnswerBox(`f:${f.ts}`, asked
      ? `api/question/${f.ts}/answer` : `api/house_book/question/${f.ts}/answer`,
      asked ? ASKED_ANSWER : bookAnswer(f), btns), more.nextSibling);
  } else {
    press("Add to To Do", true, () => looseAction(`api/finding/${f.ts}/todo`, null,
      "Added to To Do", btns));
  }
  const secondary = [];
  if (String(f.source || "").startsWith("check:")) {
    secondary.push(["Check again", "Look again: the check runs for this row now.",
      (ev) => recheckFinding(f, btns, ev && ev.currentTarget)]);
  }
  secondary.push(["Dismiss", "Take the card away. It comes back only if it is seen again.",
    () => looseAction(`api/finding/${f.ts}`, null, "Dismissed", btns, "DELETE")]);
  press("Snooze", false, () => looseAction(`api/finding/${f.ts}/snooze`,
    { for: "week" }, "Snoozed", btns));
  press("Ignore", false, () => openNoteForm(card, actions, (note, formBtns) =>
    looseAction(`api/finding/${f.ts}/wrong`, note ? { note } : null,
      "Ignored — brAIn won't raise this again", btns.concat(formBtns)), {
    hint: "Why? (helps brAIn learn)",
    placeholder: "That sensor always reads on — it's not stuck.",
    send: "Ignore",
    chips: f.reason_chips || [],
  }));
  // The row is the answer and the ways to say no; the rest is the ⋯, at
  // every width (`splitAnswers`' rule, #2365).
  card.appendChild(actions);
  const respond = !gap ? addRespond(card, `f:${f.ts}`, f.thread, btns) : null;
  if (respond) secondary.unshift(["Respond", "Tell brAIn a fix, a reason or a question about this card.", respond]);
  const menu = cardMenuButton(secondary.map(([label, hint, fn]) => ["", label, hint, fn]));
  btns.push(menu);
  actions.appendChild(menu);
  return card;
}

function makeLooseQuestion(h) {
  const card = qCard({ id: `h:${h.ts}`, chip: "question",
    meta: ["A guess to confirm"], title: h.text || h.claim || "", body: h.why || "",
    who: h.who });
  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const yes = qButton("Yes", true);
  const no = qButton("No", false);
  // "Sometimes the question it asks is irrelevant": closes the card and
  // records no answer (`answers._not_applicable`, through the case route).
  const na = qButton("Doesn't apply", false);
  na.dataset.verb = "not_applicable";
  btns.push(yes, no, na);
  actions.append(yes, no, na);
  na.addEventListener("click", () => looseAction(`api/case/h:${h.ts}/not_applicable`,
    null, "Closed — brAIn won't ask that again", btns));
  yes.addEventListener("click", () => looseAction(`api/hypothesis/${h.ts}/confirm`,
    null, "Filed into memory", btns));
  no.addEventListener("click", () => openNoteForm(card, actions, (note, formBtns) =>
    looseAction(`api/hypothesis/${h.ts}/reject`, note ? { note } : null, "Noted",
      btns.concat(formBtns)), {
    hint: "Why not? (helps brAIn learn)", placeholder: "", send: "No" }));
  card.appendChild(actions);
  return card;
}

async function looseAction(path, body, done, btns, method = "POST") {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(path, {
      method, ...(body ? { body: JSON.stringify(body) } : {}) });
    absorbAnswer(data);
    await refreshToday();
    renderFindings();
    // A Wrong says back what it understood, by the thing's name (#1479).
    toast((data && data.said) || done, data && data.undo);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ---- suggestions (the proposals store) --------------------------------------

async function refreshProposalData() {
  try {
    propState.data = await api("api/proposals");
  } catch (err) {
    propState.data = propState.data
      || { proposals: [], intents: [], counts: { open: 0 }, error: String(err) };
  }
}

async function refreshProposals() {
  await refreshProposalData();
  renderProposals();
}

// The proposals store has no tab of its own any more: its cards are in
// Today's queue, so a change to it repaints Today.
function renderProposals() {
  if (currentView === "findings") renderFindings();
}

function propSnoozed(row) {
  return (Number(row.snoozed_until) || 0) * 1000 > Date.now();
}

function makeSuggestion(row) {
  const trial = row.status === "trialling";
  const over = trial && propTrialOver(row);
  const meta = [];
  if (row.playbook) meta.push("Playbook");
  if (row.scene) meta.push("Scenes");
  if (row.edits) meta.push("Edits your rule");
  if (trial) meta.push(over ? "Trial over" : "On trial");
  const spoken = row.spoken && typeof row.spoken === "object" ? row.spoken : null;
  const replay = (row.playbook || row.scene) ? ""
    : (spoken && spoken.case ? spoken.case : propReplayLine(row));
  const card = qCard({ id: `p:${row.ts}`, chip: "suggestion", meta,
    title: row.title || "A suggestion", body: row.why || replay, who: row.who });
  if (trial) card.appendChild(el("p", "qfixtext", propTrialLine(row)));

  const more = qDetails();
  if (row.why && replay) qDetailLine(more, "Replay", replay);
  if (row.playbook) {
    const block = propPlaybookBlock(row);
    if (block) more.appendChild(block);
    if (row.playbook.no_trial) qDetailLine(more, "No trial", row.playbook.no_trial);
    more.appendChild(propRehearsal(row));
  }
  if (row.scene) {
    const block = propSceneBlock(row);
    if (block) more.appendChild(block);
    if (!row.config) qDetailLine(more, "Not offered", row.refused || "");
  }
  card.appendChild(more);

  if (propState.errorFor === row.ts) {
    const box = el("p", "qerror", propState.error);
    box.setAttribute("role", "alert");
    card.appendChild(box);
  }

  const actions = el("div", "card-actions");
  const btns = [];
  btns.card = card;
  btns.actions = actions;
  const add = (b) => { btns.push(b); actions.appendChild(b); return b; };
  const busy = !!propState.busy;
  if (!row.scene || row.config) {
    const yes = add(qButton(propState.busy === row.ts && propState.busyVerb === "accept"
      ? "Applying…" : "Apply", true));
    yes.addEventListener("click", () => propAct(row.ts, "accept"));
  }
  const later = add(qButton("Snooze", false));
  later.addEventListener("click", async () => {
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(`api/case/p:${row.ts}/not_now`, { method: "POST" });
      await refreshProposalData();
      renderFindings();
      toast(data && data.snoozed_until
        ? `Snoozed until ${untilWords(data.snoozed_until)}` : "Snoozed");
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  const no = add(qButton("Ignore", false));
  no.addEventListener("click", () => openNoteForm(card, actions,
    (note) => propAct(row.ts, "decline", { note }), {
      hint: "Why? (helps brAIn learn)",
      placeholder: "We already turn that off by hand on purpose.",
      send: "Ignore",
    }));
  if (row.status === "proposed" && !row.playbook && !row.scene && !row.intent) {
    const menu = cardMenuButton([["", "Run", "Try it for a week first: replay it "
      + "over the days since and grade each firing against what you did. "
      + "Nothing is switched on.", () => propAct(row.ts, "trial")]]);
    add(menu);
  }
  btns.forEach((b) => { b.disabled = busy; });
  card.appendChild(actions);
  return card;
}

// A one-off sentence brAIn armed (or refused to). Not a decision — it is
// waiting on the house — so it is drawn as a card and counted by nothing.
function makeIntent(row) {
  const word = { armed: "Armed", fired: "It fired", refused: "Not armed" }[row.status]
    || row.status;
  const card = qCard({ id: `i:${row.ts}`, chip: "suggestion", counted: false,
    meta: [word, row.overdue ? "Waiting a fortnight" : ""],
    title: row.title || row.sentence || "A one-off", body: propIntentLine(row) });
  const more = qDetails();
  if (row.sentence) qDetailLine(more, "You asked", `“${row.sentence}”`);
  if (row.plain) qDetailLine(more, "brAIn understood", row.plain);
  card.appendChild(more);
  if (propState.errorFor === row.ts) {
    const box = el("p", "qerror", propState.error);
    box.setAttribute("role", "alert");
    card.appendChild(box);
  }
  const actions = el("div", "card-actions");
  const refused = row.status === "refused";
  const go = qButton(refused ? "Done" : "Delete", row.status === "fired" || refused);
  go.disabled = !!propState.busy;
  go.addEventListener("click", () => {
    if (!refused && !window.confirm("Delete this automation from automations.yaml? "
      + "It is snapshotted first, and the toast can put it back.")) return;
    propRemoveIntent(row.ts, refused);
  });
  actions.appendChild(go);
  card.appendChild(actions);
  return card;
}

// ---- the two cards no store owns: a name tidy, an assessed update -----------

async function refreshTodayExtras() {
  try {
    todayState.extras = await api("api/today");
    todayState.extrasLoaded = true;
  } catch (e) {
    // Keep what we had: an empty extras list is "nothing to tidy", and a
    // fetch that failed is not that.
  }
}

const TIDY_KIND_WORDS = { name: "Rename", area: "Room", alias: "Alias" };

function tidyRowText(row) {
  const after = row.kind === "area" ? row.area_name : row.value;
  if (row.kind === "alias") return `${row.label}: also answer to “${after}”`;
  // A room row says WHICH thing moves: "no room → Garage" on its own is a
  // move with nothing named, which is how somebody ticks a row they could
  // not read.
  if (row.kind === "area") return `${row.label}: ${row.from_area || "no room"} → ${after}`;
  return `${row.label} → ${after}`;
}

// What the table holds, said in words: "Room 1." read as a fragment.
function tidyTitle(counts, total) {
  const kinds = Object.keys(counts);
  if (kinds.length === 1 && kinds[0] === "area") {
    return total === 1 ? "Put 1 thing in a room" : `Put ${total} things in rooms`;
  }
  if (kinds.length === 1 && kinds[0] === "name") {
    return total === 1 ? "Rename 1 thing" : `Rename ${total} things`;
  }
  if (kinds.length === 1 && kinds[0] === "alias") {
    return total === 1 ? "Add 1 voice alias" : `Add ${total} voice aliases`;
  }
  return `Tidy ${total} names and rooms`;
}

// "No, do this instead": the row's value changed in place. The server runs
// it through every rule the proposal itself had to pass, so a room that
// does not exist or a name something else already answers to is refused
// with the reason on the row.
function tidyEditRow(t, row, holder, onDone) {
  holder.textContent = "";
  const form = el("div", "qtidyedit");
  let input;
  if (row.kind === "area" && (t.areas || []).length) {
    input = document.createElement("select");
    input.className = "sel";
    (t.areas || []).forEach((a) => {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = a.name || a.id;
      if (a.id === row.value) o.selected = true;
      input.appendChild(o);
    });
  } else {
    input = document.createElement("input");
    input.type = "text";
    input.value = row.kind === "area" ? (row.area_name || "") : (row.value || "");
    input.placeholder = row.kind === "area" ? "Room name" : "What it should be called";
  }
  input.setAttribute("aria-label", `Instead of ${tidyRowText(row)}`);
  form.appendChild(input);
  const err = el("p", "qtidyerr");
  err.hidden = true;
  const save = qButton("Save", true);
  const cancel = qButton("Cancel", false);
  save.addEventListener("click", async () => {
    save.disabled = cancel.disabled = true;
    try {
      await api(`api/tidy/row/${row.id}`, {
        method: "POST", body: JSON.stringify({ value: input.value }) });
      await refreshToday();
      renderFindings();
      toast("Changed — Apply when you're ready");
    } catch (e) {
      err.textContent = e.message || "that didn't work";
      err.hidden = false;
      save.disabled = cancel.disabled = false;
    }
  });
  cancel.addEventListener("click", onDone);
  const btns = el("div", "card-actions");
  btns.appendChild(save);
  btns.appendChild(cancel);
  form.appendChild(btns);
  form.appendChild(err);
  holder.appendChild(form);
  input.focus();
}

function makeTidyCard(t) {
  const rows = t.rows || [];
  // The ticks belong to THIS table: a new run is a new key, and a set kept
  // from the last one ticks ids that now name different rows.
  if (!todayState.ticked || todayState.tickedKey !== t.key) {
    todayState.ticked = new Set(rows.map((r) => r.id));
    todayState.tickedKey = t.key;
  }
  const counts = {};
  rows.forEach((r) => { counts[r.kind] = (counts[r.kind] || 0) + 1; });
  const card = qCard({ id: t.key, chip: "tidy", meta: ["Change ready"],
    title: tidyTitle(counts, rows.length),
    body: "Change any you'd do differently, or untick it, under Details.", who: t.who });
  const reach = rows.filter((r) => (r.reach || []).length).length;
  if (reach) {
    card.appendChild(el("p", "qfixtext", reach === 1
      ? "1 room move changes what an automation reaches — it is listed under Details."
      : `${reach} room moves change what an automation reaches — they are listed under Details.`));
  }
  const more = qDetails();
  const list = el("div", "qtidylist");
  rows.forEach((row) => {
    const line = el("div", "qtidyline");
    const label = el("label", "qtidyrow");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = todayState.ticked.has(row.id);
    box.addEventListener("change", () => {
      if (box.checked) todayState.ticked.add(row.id); else todayState.ticked.delete(row.id);
      apply.textContent = "Apply";
      apply.disabled = !todayState.ticked.size;
    });
    label.appendChild(box);
    const text = el("span", null, `${TIDY_KIND_WORDS[row.kind] || row.kind}: ${tidyRowText(row)}`);
    text.title = row.subject || "";
    label.appendChild(text);
    if (row.edited) label.appendChild(el("span", "item-state", " · your change"));
    line.appendChild(label);
    const change = el("button", "linkish qtidychange", "Change");
    change.type = "button";
    const editHolder = el("div", "qtidyeditwrap");
    change.addEventListener("click", () => {
      change.hidden = true;
      tidyEditRow(t, row, editHolder, () => {
        editHolder.textContent = "";
        change.hidden = false;
      });
    });
    line.appendChild(change);
    list.appendChild(line);
    list.appendChild(editHolder);
    (row.reach || []).forEach((r) => list.appendChild(el("p", "qdline",
      `Changes what “${r.alias}” reaches: it ${r.change} (${r.area}).`)));
  });
  more.appendChild(list);
  // The same sentence about the same proposal is one line with a count:
  // two entities sharing a device's name read as one refusal twice.
  const refused = new Map();
  (t.refused || []).forEach((r) => {
    const textLine = `${r.label || r.subject} → ${r.value}: ${r.refused}`;
    const got = refused.get(textLine) || { n: 0, ids: [] };
    got.n += 1;
    if (r.subject) got.ids.push(r.subject);
    refused.set(textLine, got);
  });
  refused.forEach((v, textLine) => {
    qDetailLine(more, "Refused", v.n > 1 ? `${textLine} (${v.n} entities)` : textLine);
  });
  qDetailLine(more, "Undo", `For ${t.undo_days || 30} days, from History › Done. `
    + "It puts back each field that still holds what brAIn wrote.");
  card.appendChild(more);

  const actions = el("div", "card-actions");
  const btns = [];
  const apply = qButton("Apply", true);
  apply.disabled = !todayState.ticked.size;
  apply.addEventListener("click", async () => {
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api("api/tidy/apply", {
        method: "POST", body: JSON.stringify({ ids: [...todayState.ticked] }) });
      todayState.ticked = null;
      const n = ((data && data.result && data.result.applied) || []).length;
      await refreshToday();
      renderFindings();
      toast(`Applied ${n} — Undo is in History for ${t.undo_days || 30} days`);
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  btns.push(apply);
  actions.appendChild(apply);
  todayHideButtons(t.key, card.querySelector(".card-title").textContent, btns, actions);
  card.appendChild(actions);
  return card;
}

const UPDATE_WORDS = { safe_tonight: "Safe tonight", wait: "Wait", unknown: "Can't tell" };

// Update now: install one update on a person's press (#2119). Every update
// card carries it — the owner wants no update on Needs you without one —
// and the press is the approval: the server installs only the version the
// card showed (`latest`), through its typed-op path with the protected
// list, the tripwire and a ledger row, with a backup where the update
// offers one (`/api/upgrades/install`). Nothing unattended ever installs.
function updateNowButton(u, primary, busy) {
  const name = updateName(u);
  const b = qButton("Update now", primary);
  b.setAttribute("aria-label", `Update ${name} to ${u.latest || "the new version"} now`);
  b.addEventListener("click", async () => {
    busy(true);
    try {
      await api("api/upgrades/install", { method: "POST", body: JSON.stringify({
        entity_id: u.entity_id, latest: u.latest || "" }) });
      toast(`Installing ${name} — Home Assistant is updating it`);
      await refreshToday();
      renderFindings();
    } catch (e) {
      toast(e.message || "that didn't work");
      busy(false);
    }
  });
  return b;
}

// What pressing Update now risks, said on the face beside the press, in
// brAIn's own verdict: a Wait sends the person to the reason first.
function updateRiskLine(advice) {
  const after = "Home Assistant backs up first where the update offers it; "
    + "an update cannot be undone from here.";
  if (advice.verdict === "safe_tonight" && advice.checked) {
    return `What could go wrong: a change the notes do not mention. ${after}`;
  }
  if (advice.verdict === "wait") {
    return `brAIn says wait: read why above before you press Update now. ${after}`;
  }
  return `brAIn could not check this one against your house. ${after}`;
}

// An update card. The reason is stored whole (#660) and clamped to three
// lines on the face like every body; Details opens it in full. A verdict
// brAIn CHECKED as safe leads with Update now. Anything else leads with Add
// to To Do and carries Update now beside it, under the verdict's own risk
// line, and Check again asks once more on the chat's model.
function makeUpdateCard(u) {
  const advice = u.advice || {};
  const installable = advice.verdict === "safe_tonight" && !!advice.checked;
  const name = updateName(u);
  const card = qCard({ id: u.key, chip: advice.verdict === "wait" ? "problem" : "tidy",
    meta: [UPDATE_WORDS[advice.verdict] || "Assessed", `${u.installed || "?"} → ${u.latest || "?"}`],
    title: `Update ${name}`, body: advice.reason || "", who: u.who });
  card.appendChild(el("p", "findrisk", updateRiskLine(advice)));
  const more = qDetails();
  qDetailLine(more, "From the release notes", advice.note_quote || "");
  qDetailLine(more, advice.quote_from === "device" ? "From the device"
    : "From your configuration", advice.config_quote || "");
  if (advice.edit) {
    qDetailLine(more, "The change brAIn would make first", " ");
    more.appendChild(el("pre", "qdpre", advice.edit));
  }
  qDetailLine(more, "Note", "brAIn never installs an update by itself; "
    + "Update now installs it when you press it.");
  card.appendChild(more);
  const actions = el("div", "card-actions");
  const btns = [];
  const busy = (on) => btns.forEach((b) => { b.disabled = on; });
  const addToList = async () => {
    busy(true);
    try {
      takeTodo(await api("api/todo", { method: "POST", body: JSON.stringify({
        text: `Update ${name} to ${u.latest || "the new version"}`,
        detail: advice.reason || "" }) }));
      await api("api/today/hide", { method: "POST", body: JSON.stringify({
        key: u.key, how: "listed", title: u.title || "" }) });
      await refreshToday();
      renderFindings();
      toast("Added to To Do");
    } catch (e) {
      toast(e.message || "that didn't work");
      busy(false);
    }
  };
  let menu;
  if (installable) {
    const now = updateNowButton(u, true, busy);
    btns.push(now);
    actions.appendChild(now);
    menu = [["", "Add to To Do", "Install it yourself later; it moves to your list.",
      addToList]];
  } else {
    const list = qButton("Add to To Do", true);
    list.addEventListener("click", addToList);
    const now = updateNowButton(u, false, busy);
    btns.push(list, now);
    actions.appendChild(list);
    actions.appendChild(now);
    menu = [["", "Check again", "brAIn reads the notes and the device once more.",
      async () => {
        try {
          await api("api/upgrades/advise", { method: "POST",
            body: JSON.stringify({ entity_id: u.entity_id }) });
          toast("Checking again — the card changes when brAIn has an answer");
        } catch (e) {
          toast(e.message || "that didn't work");
        }
      }]];
  }
  todayHideButtons(u.key, `Update ${name}`, btns, actions);
  const dots = cardMenuButton(menu);
  btns.push(dots);
  actions.appendChild(dots);
  card.appendChild(actions);
  return card;
}

// A restart Home Assistant owes brAIn's integration (the update put new
// code in /config that Home Assistant loads only when it starts): a card
// of its own, counted like every other thing that needs the person, with
// the press to where Home Assistant restarts and the steps in words. It
// was a small line over the queue that neither the badge nor the heading
// counted. Read off the server's own `integration.restart_pending`, so it
// goes by itself once Home Assistant has loaded the new code.
function restartPending() {
  const integ = ((state.status || {}).integration) || {};
  return integ.restart_pending === true;
}

function makeRestartCard() {
  const integ = ((state.status || {}).integration) || {};
  const body = integ.loaded && integ.required && integ.loaded !== integ.required
    ? `Home Assistant runs brAIn's integration ${integ.loaded} until it restarts; `
      + `the update brought ${integ.required}.`
    : "Home Assistant runs brAIn's integration from before the update until it restarts.";
  const card = qCard({ id: "restart:integration", chip: "tidy",
    meta: ["Update"],
    title: "Restart Home Assistant to finish updating brAIn",
    body, who: { who: "you", line: "This needs you.", restates: true } });
  // The steps whole, never behind a clamp: they are what the press opens.
  card.appendChild(qFix("In Settings › System, press Restart in the top corner. "
    + "Lights and automations come back by themselves within a minute or two."));
  const actions = el("div", "card-actions");
  const go = qButton("Open System settings", true);
  go.type = "button";
  go.addEventListener("click", () => window.open("/config/system", "_top"));
  actions.appendChild(go);
  card.appendChild(actions);
  return card;
}

// The updates brAIn has nothing to say about (`server._routine_update`: its
// check could not tell), as ONE entry naming them (#2078). Four full cards
// each saying "This needs you" and that brAIn could not tell were most of
// the badge and said one thing four times; this is one decision, counted
// once. Each update is a row with its own Update now (#2119) — never one
// press installing them all — and each one's reason is under Details. A
// Wait or a checked Safe keeps its own card.
function updateName(u) {
  return u.title || u.entity_id;
}

function makeUpdatesFold(list) {
  const n = list.length;
  const names = list.map((u) => `${updateName(u)} (${u.installed || "?"} → ${u.latest || "?"})`);
  const card = qCard({ id: "updates:routine", chip: "tidy",
    meta: [n === 1 ? "1 update" : `${n} updates`],
    title: n === 1 ? `Install the update for ${updateName(list[0])}`
      : `Install ${n} updates when it suits you`,
    body: `brAIn could not judge ${n === 1 ? "it" : "them"} for this house; `
      + "the reason for each is under Details." });
  const btns = [];
  const busy = (on) => btns.forEach((b) => { b.disabled = on; });
  const rows = el("ul", "qupdrows");
  list.forEach((u) => {
    const row = el("li", "qupdrow");
    const what = el("span", "qupdname");
    what.appendChild(el("b", null, updateName(u)));
    what.appendChild(el("span", "qupdver", `${u.installed || "?"} → ${u.latest || "?"}`));
    row.appendChild(what);
    const now = updateNowButton(u, false, busy);
    btns.push(now);
    row.appendChild(now);
    rows.appendChild(row);
  });
  card.appendChild(rows);
  card.appendChild(el("p", "findrisk", "Home Assistant backs up first where an "
    + "update offers it; an update cannot be undone from here."));
  const more = qDetails();
  list.forEach((u) => qDetailLine(more, updateName(u), (u.advice || {}).reason || ""));
  qDetailLine(more, "Note", "brAIn never installs an update by itself; "
    + "Update now installs that one when you press it.");
  card.appendChild(more);
  const actions = el("div", "card-actions");
  const keys = list.map((u) => u.key);
  const title = card.querySelector(".card-title").textContent;
  const add = qButton("Add to To Do", true);
  add.addEventListener("click", async () => {
    busy(true);
    try {
      takeTodo(await api("api/todo", { method: "POST", body: JSON.stringify({
        text: n === 1 ? `Install the update for ${updateName(list[0])}`
          : `Install ${n} updates: ${list.map(updateName).join(", ")}`,
        detail: names.join("\n") }) }));
      for (const key of keys) {
        await api("api/today/hide", { method: "POST", body: JSON.stringify({
          key, how: "listed", title }) });
      }
      await refreshToday();
      renderFindings();
      toast("Added to To Do");
    } catch (e) {
      toast(e.message || "that didn't work");
      busy(false);
    }
  });
  btns.push(add);
  actions.appendChild(add);
  todayHideButtons(keys, title, btns, actions);
  card.appendChild(actions);
  return card;
}

// Snooze and Ignore on a card no store owns (`today.hide`). `key` may be a
// list: the routine updates' one entry hides every one of them.
function todayHideButtons(key, title, btns, actions) {
  const keys = Array.isArray(key) ? key : [key];
  [["Snooze", "snoozed"], ["Ignore", "ignored"]].forEach(([label, how]) => {
    const b = qButton(label, false);
    b.addEventListener("click", async () => {
      btns.forEach((x) => { x.disabled = true; });
      try {
        let data = null;
        for (const k of keys) {
          data = await api("api/today/hide", { method: "POST",
            body: JSON.stringify({ key: k, how, title }) });
        }
        todayState.extras = { tidy: data.tidy, updates: data.updates || [] };
        updateFindBadge(data.open);
        renderFindings();
        toast(how === "snoozed" ? `Snoozed until ${untilWords(data.snoozed_until)}`
          : "Ignored — it is in History if you want it back");
      } catch (e) {
        toast(e.message || "that didn't work");
        btns.forEach((x) => { x.disabled = false; });
      }
    });
    btns.push(b);
    actions.appendChild(b);
  });
}

// ---- the screen --------------------------------------------------------------

// The groups Needs you is read in, top first (`answers.GROUPS`): what is
// broken or at risk, worst first, then the questions, the chores and
// ideas, and the tidy-ups, each under a heading with its count. The case
// list arrives in that order (`answers.feed_key`); a card no case covers
// is placed by the same rule here, and a group is sorted stably so the
// server's order stands wherever the two agree.
// `waiting` holds what is set and waiting rather than waiting on you — a
// one-off ask that is armed — so its heading carries no count: the counts
// on the headings add up to the badge.
const GROUP_WORDS = { problems: "Problems", questions: "Questions for you",
  chores: "Chores and suggestions", tidy: "Tidy-ups", waiting: "Set to run once" };
const GROUP_ORDER = ["problems", "questions", "chores", "tidy", "waiting"];
const SEVERITY_RANK = { critical: 0, serious: 1, warning: 2, info: 3 };

function caseGroup(c) {
  if (GROUP_WORDS[c.group]) return c.group;
  const chip = c.chip || "problem";
  if (chip === "urgent") return "problems";
  if (chip === "question" || c.kind === "question") return "questions";
  if (chip === "suggestion" || c.kind === "opportunity") return "chores";
  if (chip === "tidy" && !isSecuritySource(c.source)) return "tidy";
  return "problems";
}

// Urgent first, then what it costs the household (#1691: a door lock
// before a dead dashboard card), then how soon to act, then severity.
function todayRank(c) {
  return [c.urgent ? 0 : 1, IMPORTANCE_RANK[c.importance] ?? 2,
    ACT_RANK[c.act] ?? 1, c.security ? 0 : 1, c.change ? 1 : 0,
    SEVERITY_RANK[c.severity] ?? 2];
}

// A loose row the server weighed as at stake (food, water, heat or
// security) is a problem, never a tidy-up, whatever its severity (#1327).
function looseAtStake(f) {
  return f.act === "today" || f.act === "soon";
}

// Safety and security first after the urgent ones (`answers.is_security`):
// a report about who can reach the house is read above a fault that is
// only the house's, whatever its severity.
function isSecuritySource(src) {
  const s = String(src || "");
  return s === "safety" || s === "security" || s.startsWith("check:sec.");
}

// Every card Today draws, as {id, group, make, unchecked, …}. `unchecked`
// is a row no look has judged: its card says "Unchecked" and the queue
// counts them once at the top rather than every card printing the same
// stock sentence.
function todayCards() {
  const feed = state.cases || [];
  const covered = new Set(feed.map((c) => c.id));
  const loose = (state.findings || []).filter((f) =>
    ["open", "planning", "planned", "fixing", "fixed", "failed", "needs_you"]
      .includes(f.status) || f.waiting_look)
    .filter((f) => !findings_isSnoozed(f) && !covered.has(`f:${f.ts}`));
  const looseClaims = (state.hypotheses || []).filter((h) => !covered.has(`h:${h.ts}`));
  const props = ((propState.data && propState.data.proposals) || [])
    .filter((r) => !propSnoozed(r));
  const intents = (propState.data && propState.data.intents) || [];
  const extras = todayState.extras || {};
  const out = [];
  feed.forEach((c) => out.push({ id: c.id, group: caseGroup(c), urgent: !!c.urgent,
    act: c.act, importance: c.importance, security: isSecuritySource(c.source),
    change: c.kind === "change" || c.finding_status === "fixed", severity: c.severity,
    unchecked: !!(c.unchecked || c.waiting_look),
    // A house-book question is asked, not a fault: shown, never counted (1586).
    counted: isBookRow(c) ? false : undefined, book: isBookRow(c),
    make: () => makeCase(c) }));
  looseClaims.forEach((h) => out.push({ id: `h:${h.ts}`, group: "questions",
    make: () => makeLooseQuestion(h) }));
  loose.forEach((f) => {
    const t = f.triage || {};
    const security = isSecuritySource(f.source);
    out.push({ id: `f:${f.ts}`,
      group: f.source === "house_book" ? "questions"
        : f.asked === true && f.kind === "question" ? "questions"
        : f.severity === "info" && !security && !looseAtStake(f) ? "tidy" : "problems",
      counted: isBookRow(f) ? false : undefined, book: isBookRow(f),
      urgent: f.severity === "critical", act: f.act, importance: f.importance,
      severity: f.severity, security,
      unchecked: !!(f.waiting_look || !t.verdict || t.verdict === "untriaged"),
      make: () => makeLooseFinding(f) });
  });
  props.forEach((r) => out.push({ id: `p:${r.ts}`, group: "chores",
    make: () => makeSuggestion(r) }));
  intents.forEach((r) => out.push({ id: `i:${r.ts}`, group: "waiting", counted: false,
    make: () => makeIntent(r) }));
  if (restartPending()) out.push({ id: "restart:integration", group: "tidy",
    severity: "info", make: () => makeRestartCard() });
  if (extras.tidy) out.push({ id: extras.tidy.key, group: "tidy",
    make: () => makeTidyCard(extras.tidy) });
  const routine = (extras.updates || []).filter((u) => u.routine);
  (extras.updates || []).filter((u) => !u.routine).forEach((u) => out.push({ id: u.key,
    group: (u.advice || {}).verdict === "wait" ? "problems" : "tidy",
    severity: "info", make: () => makeUpdateCard(u) }));
  if (routine.length) out.push({ id: "updates:routine", group: "tidy",
    severity: "info", make: () => makeUpdatesFold(routine) });
  return out;
}

// The cards by group, each group in its own order.
function todayGroups(cards) {
  const groups = Object.fromEntries(GROUP_ORDER.map((g) => [g, []]));
  cards.forEach((c) => (groups[c.group] || groups.problems).push(c));
  // Every group by how soon to act (#1327), its own order kept for ties;
  // the problems by the whole rank.
  GROUP_ORDER.forEach((g) => groups[g].sort((a, b) =>
    (ACT_RANK[a.act] ?? 2) - (ACT_RANK[b.act] ?? 2)));
  groups.problems.sort((a, b) => {
    const x = todayRank(a);
    const y = todayRank(b);
    for (let i = 0; i < x.length; i += 1) if (x[i] !== y[i]) return x[i] - y[i];
    return 0;
  });
  return groups;
}

// The one line at the top of the queue about rows no look has judged.
function waitingNote(n) {
  return el("p", "qwaiting", n === 1
    ? "1 card is waiting for brAIn's first look."
    : `${n} cards are waiting for brAIn's first look.`);
}

// The first thing the queue says: how many of the cards are for the owner
// now (problems and questions) and that the chores come after them. It
// counts the cards below it and nothing else: a pending restart is one of
// those cards (`makeRestartCard`), said once (#1819: it was said on the
// status line, here and on every ⚙ screen).
function todayLead(groups, chores = 0) {
  const box = el("div", "qlead");
  const counted = GROUP_ORDER.filter((g) => g !== "waiting")
    .reduce((n, g) => n + groups[g].filter((c) => c.counted !== false).length, 0);
  let text;
  if (!counted && chores) {
    text = chores === 1
      ? "Nothing new to decide. The one chore on your To Do list below is waiting for you."
      : `Nothing new to decide. The ${chores} chores on your To Do list below are waiting for you.`;
  } else if (!counted) {
    text = "Nothing needs you.";
  } else {
    // The same sentence as the badge and the banner: one number, named by
    // its groups.
    text = needsSummary().words + ".";
  }
  box.appendChild(el("p", "qleadline" + (!counted ? " empty-line tight" : ""), text));
  return box;
}

// Every group opens by itself and shows every card it holds (#1946: "Show
// all the cards all the time"). A question held behind "N more questions
// after this one", a lead group cut to what fits on a screen, and groups
// that started folded each hid a card the owner had to press to find. The
// heading still folds a group somebody chooses to put away, for this visit.
function groupIsOpen(g) {
  const remembered = todayState.groupOpen[g];
  return remembered === undefined ? true : remembered;
}

function bookNote() {
  return el("p", "qgroupnote", "Answers to house-book questions go into the "
    + "house book: the plain-language guide brAIn writes for anyone looking "
    + "after this house.");
}

// One group: a heading with its count, and all of its cards while it is open.
function todayGroup(g, items) {
  const sec = el("section", "qgroup");
  sec.dataset.group = g;
  const open = groupIsOpen(g);
  const head = el("button", "qgrouphead");
  head.type = "button";
  head.setAttribute("aria-expanded", open ? "true" : "false");
  head.appendChild(el("span", "qgroupname", GROUP_WORDS[g]));
  const counted = items.filter((c) => c.counted !== false).length;
  if (counted) head.appendChild(el("span", "qgroupcount", String(counted)));
  head.appendChild(el("span", "qgroupchev", ""));
  head.addEventListener("click", () => {
    todayState.groupOpen[g] = !groupIsOpen(g);
    const fresh = todayGroup(g, items);
    sec.replaceWith(fresh);
    fresh.querySelector(".qgrouphead").focus();
    qMoreRefresh(fresh);
  });
  sec.appendChild(head);
  if (!open) return sec;
  const body = el("div", "qgroupbody");
  sec.appendChild(body);
  // Where a house-book answer goes, said once over the questions rather
  // than on every one of them (#2496).
  if (g === "questions" && items.some((c) => c.book)) body.appendChild(bookNote());
  items.forEach((c) => body.appendChild(c.make()));
  return sec;
}

// What ⚙ › Personality has to ask (`personality_questions` on the status
// poll: "brAIn has 2 questions for you"), as a line on Needs you with the
// press that opens them (#2283). It is about how brAIn should be, not
// about the house, so it is said and never counted.
function personalityQuestions() {
  return String(((state.status || {}).personality_questions) || "");
}

function personalityQuestionsLine(words) {
  const row = el("div", "qpersq");
  row.appendChild(el("p", "qpersqtext", `${words}.`));
  const go = el("button", "btn small", "Answer");
  go.type = "button";
  go.setAttribute("aria-label", `Answer: ${words}`);
  go.addEventListener("click", async () => {
    await openSettings();
    showSettingsSection("personality");
  });
  row.appendChild(go);
  return row;
}

function renderFindings() {
  todayState.restartShown = restartPending();
  todayState.persQShown = personalityQuestions();
  renderTodayChrome();
  const list = $("#findList");
  if (!list) return;
  list.textContent = "";
  const setupShown = !$("#todaySetup").hidden;
  list.hidden = setupShown;
  if (!setupShown) {
    const cards = todayCards();
    if (!cards.length) {
      // The To Do list under the queue is the person's too: chores that
      // need their hands. An empty queue over a full list said two things.
      // The lead line (and a pending restart) is still the first thing said.
      list.appendChild(todayLead(todayGroups(cards), todoRows().length));
      if (todayState.persQShown) list.appendChild(personalityQuestionsLine(todayState.persQShown));
    } else {
      const groups = todayGroups(cards);
      list.appendChild(todayLead(groups));
      if (todayState.persQShown) list.appendChild(personalityQuestionsLine(todayState.persQShown));
      const waiting = cards.filter((c) => c.unchecked).length;
      if (waiting) list.appendChild(waitingNote(waiting));
      GROUP_ORDER.forEach((g) => {
        if (groups[g].length) list.appendChild(todayGroup(g, groups[g]));
      });
    }
  }
  renderTodo();
  renderHistory();
  qMoreRefresh(list);
}

// The parts of Today that follow the status poll: the banner, the status
// line and the setup card. Cheap, and safe to repaint on every poll —
// nothing in them holds a half-typed reason the way a card can.
function renderTodayChrome() {
  renderTodayBanner();
  renderPushBanner();
  renderTodayStatus();
  renderTodaySetup();
  // The restart card comes and goes with the status poll, not the lists'.
  if (restartPending() !== !!todayState.restartShown
      || personalityQuestions() !== (todayState.persQShown || "")) {
    renderFindings();
  }
}

function renderTodayBanner() {
  syncNeedsCount();
  const box = $("#todayBanner");
  if (!box) return;
  box.textContent = "";
  // The card already says "Urgent" and names the problem, so a banner
  // repeating its title above it is the same thing twice before anybody can
  // act. It speaks only when it adds something the queue does not: more
  // than one urgent case (a count, and a press to them), or an urgent case
  // that is not the card on screen.
  const groups = todayGroups(todayCards());
  const urgent = groups.problems.filter((c) => c.urgent);
  const quiet = urgent.length === 1 && groupIsOpen("problems");
  box.hidden = !urgent.length || quiet;
  if (box.hidden) return;
  box.appendChild(statusChip("urgent"));
  const first = urgent[0];
  const claim = ((state.cases || []).find((c) => c.id === first.id) || {}).claim;
  box.appendChild(el("span", null, urgent.length > 1
    ? `${urgent.length} urgent`
    : (claim ? prettyText(claim) : "Something urgent")));
  const go = el("button", "btn small ghost", "Show");
  go.type = "button";
  go.addEventListener("click", () => {
    todayState.groupOpen.problems = true;
    renderFindings();
    const node = document.querySelector(`[data-case-id="${CSS.escape(first.id)}"]`);
    if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  box.appendChild(go);
}

// Alerts that stopped reaching the notify target (#1837): `push_failing` on
// the status poll, null once a send works again. The card it opens carries
// what did not arrive; this says it where nobody has to scroll for it.
function renderPushBanner() {
  const box = $("#todayPushBanner");
  if (!box) return;
  const pf = (state.status || {}).push_failing;
  box.textContent = "";
  box.hidden = !(pf && pf.sentence);
  if (box.hidden) return;
  box.appendChild(statusChip("problem"));
  box.appendChild(el("span", "pushsaid", pf.sentence));
  const card = (state.cases || []).find((c) => c.source === "notify_failing");
  if (!card) return;
  const go = el("button", "btn small ghost", "Show what did not arrive");
  go.type = "button";
  go.addEventListener("click", () => {
    todayState.groupOpen.problems = true;
    renderFindings();
    const node = document.querySelector(`[data-case-id="${CSS.escape(card.id)}"]`);
    if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  box.appendChild(go);
}

function renderTodayStatus() {
  const s = state.status || {};
  const st = s.status || {};
  const line = $("#todayStatus");
  if (!line) return;
  const kind = st.state || "watching";
  line.dataset.state = kind === "needs_restart" ? "watching" : kind;
  let text = st.sentence || st.label || "Watching";
  // A pending restart is a card in the queue below (`makeRestartCard`),
  // counted there; the line says what brAIn is doing, not the same thing.
  if (kind === "watching" || kind === "needs_restart") {
    text = st.last_look_at ? `Watching · last look ${agoWords(st.last_look_at)}` : "Watching";
  }
  $("#todayStatusText").textContent = text.replace(/\.$/, "");
  // Built once and asked at the press, so a poll repainting the line never
  // pulls the menu out from under somebody reading it.
  const host = $("#todayStatusMenuHost");
  if (!host.firstChild) host.appendChild(cardMenuButton(todayStatusItems));
  renderTodayBrief();
}

function todayStatusItems() {
  const s = state.status || {};
  const items = [["", "Recheck", "Run the house checks now. Nothing changes in the "
    + "house; new problems land in the queue.", () => todayRecheck()]];
  if (s.brief && s.brief.text) {
    items.push(["", "Read this morning's brief", "What brAIn sent at "
      + fmtClock(s.brief.sent_at), () => {
        todayState.briefOpen = !todayState.briefOpen;
        renderTodayBrief();
      }]);
  }
  return items;
}

function renderTodayBrief() {
  const box = $("#todayBrief");
  const brief = (state.status || {}).brief;
  if (!box) return;
  box.hidden = !(todayState.briefOpen && brief && brief.text);
  box.textContent = box.hidden ? "" : brief.text;
}

async function todayRecheck() {
  toast("Checking the house…");
  try {
    const res = await api("api/checks/run", { method: "POST" });
    if (res.error) toast(res.error);
    else {
      const fresh = (res.created || []).length;
      const gone = (res.cleared || []).length;
      toast(`Checked: ${fresh} new, ${gone} cleared`);
    }
    await refreshToday();
    renderFindings();
  } catch (e) {
    toast(e.message);
  }
}

// The first-run card: three steps in place of the queue until the first
// look has finished. The sign-in and onboarding screens are the steps'
// own bodies (`adoptSetupScreens` moved them here), so there is still one
// copy of each.
const SETUP_STEPS = ["Sign in", "Choose what brAIn may change", "First look"];

function renderTodaySetup() {
  const card = $("#todaySetup");
  const s = state.status;
  if (!card || !s) return;
  const signedIn = !!s.authenticated && !state.showSignIn;
  const onboarded = !!obState.onboarded;
  // An older server says nothing about the first look; nothing said is
  // read as done, because a setup card over an established house's queue
  // is the one wrong answer here.
  const looked = s.first_look_done !== false;
  const step = !signedIn ? 0 : !onboarded ? 1 : !looked ? 2 : 3;
  card.hidden = step === 3;
  if (step === 3) return;
  const steps = $("#todaySetupSteps");
  steps.textContent = "";
  SETUP_STEPS.forEach((name, i) => {
    const li = el("li", "todaystep" + (i === step ? " now" : i < step ? " done" : ""));
    li.appendChild(el("span", null, name));
    li.appendChild(el("span", "item-state",
      i < step ? "Done" : i === step ? (i === 2 ? "Running" : "Now") : "Next"));
    steps.appendChild(li);
  });
  const wait = $("#todaySetupWait");
  if (wait) wait.hidden = step !== 2;
}

// Moved, not copied: every handler is bound to these ids, so the setup
// card's body IS the sign-in and onboarding screens.
function adoptSetupScreens() {
  const body = $("#todaySetupBody");
  if (!body) return;
  ["#setup", "#onboard"].forEach((sel) => {
    const node = $(sel);
    if (node && node.parentElement !== body) body.appendChild(node);
  });
  if (!$("#todaySetupWait")) {
    const wait = el("p", "item-state", "brAIn is taking its first look at the "
      + "house. The queue appears here when it finishes.");
    wait.id = "todaySetupWait";
    wait.hidden = true;
    body.appendChild(wait);
  }
}

// ---- To Do -----------------------------------------------------------

async function refreshTodo() {
  try {
    takeTodo(await api("api/todo"));
  } catch (err) {
    console.warn("could not load To Do", err);
  }
}

function takeTodo(data) {
  if (!data) return;
  state.todo = data.items || [];
  state.todoDone = data.done || [];
  state.todoOpen = data.open || 0;
  if (data.findings) state.findings = data.findings;
}

// The tab badge is the queue's; To Do carries no badge of its own.
function updateTodoBadge() {}

async function todoAction(item, path, method, message, btns, body) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(path, {
      method,
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    takeTodo(data);
    await refreshToday();
    renderFindings();
    if (message) toast(message, data.undo);
  } catch (err) {
    btns.forEach((b) => { b.disabled = false; });
    toast(err.message || "that didn't work");
  }
}

// The list as a person uses it (the owner, moving To Do off Morph's Feed
// onto this tab): the box at the left ticks a task off at once — it
// fills, strikes through and goes — with no form in between; tapping the
// task opens it in place with its whole story (what is wrong, what to try,
// where it came from and when) and its options; and a line under the story
// takes words about the task to brAIn with the task itself (the case's
// Respond, `api/case/t:<id>/respond`, so the interpreter reads them against
// this task), with brAIn's answer drawn under it. What is open, ticked,
// typed and answered is kept here, because Today repaints on every poll.
const todoUi = { open: null, ticked: {}, gone: {}, talk: {}, drafts: {} };
const TODO_TICK_MS = 650;

function todoRows() {
  const now = Date.now();
  return (state.todo || []).filter((i) =>
    !((Number(i.snoozed_until) || 0) * 1000 > now)
    && !((todoUi.gone[i.id] || 0) > now));
}

function renderTodo() {
  const list = $("#todoList");
  if (!list) return;
  // A repaint must not take the line somebody is typing in away from them.
  const typing = document.activeElement && document.activeElement.closest
    && document.activeElement.closest(".todotell") ? document.activeElement : null;
  const typingId = typing ? typing.closest(".todorow").dataset.todoId : null;
  const caret = typing ? [typing.selectionStart, typing.selectionEnd] : null;
  list.textContent = "";
  const rows = todoRows();
  const count = $("#todoCount");
  if (count) {
    count.textContent = rows.length ? String(rows.length) : "";
    count.setAttribute("aria-label", rows.length === 1 ? "1 thing to do" : `${rows.length} things to do`);
  }
  if (todoUi.open != null && !rows.some((i) => String(i.id) === String(todoUi.open))) todoUi.open = null;
  if (!rows.length) {
    list.appendChild(el("p", "empty-line", "Nothing to do."));
    return;
  }
  rows.forEach((i) => list.appendChild(makeTodo(i)));
  if (typingId != null) {
    const box = list.querySelector(`.todorow[data-todo-id="${CSS.escape(String(typingId))}"] .todotellin`);
    if (box) {
      box.focus({ preventScroll: true });
      try { box.setSelectionRange(caret[0], caret[1]); } catch (e) { /* not a text box */ }
    }
  }
}

function todoTime(t) {
  return t ? timeAgo(new Date(t * 1000).toISOString()) : "";
}

// What a red tick means, in words: only the two severities that colour it.
const TODO_SEVERITY_WORDS = { critical: "Urgent", serious: "Matters a lot" };

// Where a task came from and when: the row's one grey line when it has no
// fix line, and the first line of its story when opened.
function todoMeta(item) {
  const meta = [item.origin === "finding" ? (sourceName(item) || "From a finding") : "Added by you"];
  if (item.added_at) meta.push("added " + todoTime(item.added_at));
  // The house reported this chore's problem again while it waited, and the
  // report was held here rather than filed as a second card.
  if (item.seen_again_at) meta.push("seen again " + todoTime(item.seen_again_at));
  return meta;
}

function makeTodo(item) {
  const id = String(item.id);
  const open = todoUi.open != null && String(todoUi.open) === id;
  const ticked = !!todoUi.ticked[id];
  const row = el("div", "todorow" + (open ? " open" : "") + (ticked ? " done" : ""));
  row.dataset.todoId = id;
  row.dataset.severity = item.severity || "warning";
  // One headline and one short line, worded by the server
  // (`findings_store.todo_item_parts`): the item's fix under its text said
  // the same advice twice.
  const headline = prettyText(item.headline || item.text);

  const tick = el("button", "todotick");
  tick.type = "button";
  tick.setAttribute("role", "checkbox");
  tick.setAttribute("aria-checked", ticked ? "true" : "false");
  tick.setAttribute("aria-label", `Tick off: ${headline}`);
  tick.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  tick.disabled = ticked;
  tick.addEventListener("click", () => tickTodo(item, row, tick));
  row.appendChild(tick);

  const head = el("button", "todohead");
  head.type = "button";
  head.setAttribute("aria-expanded", open ? "true" : "false");
  head.appendChild(el("span", "todotitle", headline));
  // ONE secondary line (1597): a row said its fix line and then where it
  // came from and when, two or three lines of small grey text under every
  // item. The line, or without one where it came from, leads; the rest is in
  // the story when the row opens. A red tick is named here in words.
  const sevWord = TODO_SEVERITY_WORDS[item.severity] || "";
  const meta = todoMeta(item);
  const second = el("span", "todofix");
  if (sevWord) second.appendChild(el("span", "todosev", sevWord));
  const secondText = item.line && !open ? prettyText(item.line) : open ? "" : meta.join(" \u00b7 ");
  if (sevWord && secondText) second.appendChild(document.createTextNode(" \u00b7 "));
  if (secondText) second.appendChild(document.createTextNode(secondText));
  if (sevWord || secondText) head.appendChild(second);
  head.addEventListener("click", () => {
    todoUi.open = open ? null : id;
    renderTodo();
    if (!open) {
      const again = $(`#todoList .todorow[data-todo-id="${CSS.escape(id)}"] .todohead`);
      if (again) again.focus({ preventScroll: true });
    }
  });
  row.appendChild(head);
  if (open) row.appendChild(todoStory(item, row));
  return row;
}

// The whole story of one task, its line to brAIn and its options.
function todoStory(item, row) {
  const id = String(item.id);
  const more = el("div", "todomore");
  const seen = new Set([String(item.headline || item.text || "").trim()]);
  const say = (label, text) => {
    const t = String(text || "").trim();
    if (!t || seen.has(t)) return;
    seen.add(t);
    const p = el("p", "qdline");
    if (label) p.appendChild(el("span", "qdlabel", label));
    p.appendChild(el("span", null, prettyText(t)));
    more.appendChild(p);
  };
  say("", item.claim);
  say("", item.detail);
  say("", todoMeta(item).join(" \u00b7 "));
  say("Try", item.fix || item.line);
  // Reports about the same device, folded into this one chore (#1824).
  (item.also || []).forEach((a) => say("Also", a && a.text));
  if (item.seen_again_text) say("Last reported as", item.seen_again_text);

  const talk = todoUi.talk[id];
  if (talk) {
    const box = el("div", "qthread todotalk");
    const you = el("p", "qturn you");
    you.appendChild(el("span", "qturnwho", "You"));
    you.appendChild(el("span", null, talk.q));
    box.appendChild(you);
    if (talk.busy) {
      box.appendChild(phaseLine("brAIn is working on it…"));
    } else {
      const ans = el("p", "qturn brain");
      ans.appendChild(el("span", "qturnwho", "brAIn"));
      ans.appendChild(el("span", null, prettyText(talk.answer || "")));
      box.appendChild(ans);
    }
    more.appendChild(box);
  }

  const form = el("form", "todotell qrespond");
  const input = document.createElement("input");
  input.type = "text";
  input.className = "todotellin qrespondin";
  input.maxLength = 500;
  input.placeholder = "Tell brAIn what to do with this…";
  input.setAttribute("aria-label", "Tell brAIn what to do with this");
  input.setAttribute("enterkeyhint", "send");
  input.value = todoUi.drafts[id] || "";
  const busy = !!(talk && talk.busy);
  input.disabled = busy;
  const send = el("button", "btn-secondary qrespondgo", "Send");
  send.type = "submit";
  send.disabled = busy || !input.value.trim();
  input.addEventListener("input", () => {
    todoUi.drafts[id] = input.value;
    send.disabled = !input.value.trim();
  });
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const text = input.value.trim();
    if (text && !(todoUi.talk[id] || {}).busy) tellTodo(item, text);
  });
  form.append(input, send);
  more.appendChild(form);

  const actions = el("div", "todoactions");
  const btns = [];
  const done = qButton("Done, with a note", false);
  btns.push(done);
  actions.appendChild(done);
  done.addEventListener("click", () => openNoteForm(row, actions,
    (note, formBtns) => todoAction(item, `api/todo/${item.id}/done`, "POST",
      "Done — written into memory", btns.concat(formBtns), note ? { note } : null), {
      hint: "What did you do? Optional — it goes into memory.",
      placeholder: "Replaced the CR2032 — it's a 3-monthly job on that one.",
      send: "Done",
    }));
  // Delete takes it off the list and writes nothing anywhere: no memory
  // line, no settled answer. A moved finding's report is released, so it
  // comes back only if brAIn sees it again — Dismiss's rule, on a chore.
  const del = qButton("Delete", false);
  btns.push(del);
  actions.appendChild(del);
  del.addEventListener("click", () => todoAction(item, `api/todo/${item.id}`, "DELETE",
    "Deleted — nothing written to memory", btns));
  const menu = cardMenuButton([
    ["", "Snooze", "Off the list for a week; it comes back by itself.",
      () => todoAction(item, `api/case/t:${item.id}/not_now`, "POST", "Snoozed", btns)],
    ["", "Ignore", item.origin === "finding"
      ? "Off the list, and brAIn will not raise it again."
      : "Off the list for good.",
      () => todoAction(item, `api/todo/${item.id}/ignore`, "POST", "Ignored", btns)],
  ]);
  btns.push(menu);
  actions.appendChild(menu);
  more.appendChild(actions);
  return more;
}

// Ticked: the box fills and the words strike through at once, and the row
// goes once that has been seen; the list's own Done says it to the server
// (and through it to Home Assistant's To-do list). A refusal puts it back.
async function tickTodo(item, row, tick) {
  const id = String(item.id);
  if (todoUi.ticked[id]) return;
  todoUi.ticked[id] = true;
  row.classList.add("done");
  tick.setAttribute("aria-checked", "true");
  tick.disabled = true;
  const shown = new Promise((r) => setTimeout(r, TODO_TICK_MS));
  let data = null;
  let err = null;
  try {
    data = await api(`api/todo/${item.id}/done`, { method: "POST" });
  } catch (e) {
    err = e;
  }
  await shown;
  delete todoUi.ticked[id];
  if (err) {
    renderTodo();
    toast(err.message || "that didn't work");
    return;
  }
  todoUi.gone[id] = Date.now() + 5 * 60 * 1000;
  if (String(todoUi.open) === id) todoUi.open = null;
  takeTodo(data);
  renderTodo();
  toast("Ticked off", data && data.undo);
  refreshToday().then(renderFindings).catch(() => {});
}

// Words about one task, read against the task (the case's Respond): an
// ending ("done", "not now", "it's not a problem") ends it, a question is
// answered by a run that can read the house, and either way the answer is
// drawn under the task while it is still on the list.
async function tellTodo(item, text) {
  const id = String(item.id);
  const caseId = `t:${item.id}`;
  todoUi.talk[id] = { q: text, busy: true };
  delete todoUi.drafts[id];
  renderTodo();
  const finish = (answer) => {
    todoUi.talk[id] = { q: text, answer };
    renderTodo();
  };
  try {
    await api(`api/case/${encodeURIComponent(caseId)}/respond`, {
      method: "POST", body: JSON.stringify({ text }) });
  } catch (e) {
    todoUi.drafts[id] = text;
    delete todoUi.talk[id];
    renderTodo();
    toast(e.message || "brAIn could not take that just now");
    return;
  }
  const started = Date.now();
  let result = null;
  while (Date.now() - started < RESPOND_WAIT_MS) {
    await new Promise((r) => setTimeout(r, RESPOND_POLL_MS));
    try {
      result = await api(`api/case/${encodeURIComponent(caseId)}/respond`);
    } catch (e) {
      result = null;
    }
    if (result && result.state !== "running") break;
  }
  if (!result || result.state === "running") {
    finish("brAIn is still working on that; the answer will be on Today.");
    return;
  }
  finish(result.say || "Done.");
  await refreshToday().catch(() => {});
  renderFindings();
  // An ending took the task off the list, so its answer is said where it
  // can still be read.
  if (result.ended) toast(result.say || "Done", result.undo || undefined);
}

// ---- History ---------------------------------------------------------------

async function refreshHistory() {
  const [history, changes] = await Promise.all([
    api("api/history", { timeout: LOAD_TIMEOUT_MS }).catch((e) => ({ __error: e.message })),
    api("api/changes", { timeout: LOAD_TIMEOUT_MS }).catch(() => null),
  ]);
  // A failed read keeps what is already on screen; with nothing on screen
  // it is the error, which `renderHistory` says with a Try again.
  if (history && !history.__error) todayState.history = history;
  else if (!todayState.history || todayState.history.error) {
    todayState.history = { filters: [], rows: {}, error: (history || {}).__error || "no answer" };
  }
  // Changes brAIn made (#453): one route serves the list (`/api/changes`),
  // newest first, each row with its own Undo or the reason it has none.
  if (changes) todayState.changes = changes;
}

// The History filters, with "Changes brAIn made" as the fifth.
function histFilters() {
  const data = todayState.history || {};
  const filters = (data.filters || []).slice();
  const ch = todayState.changes;
  if (ch) filters.push({ id: "changes", label: ch.label || "Changes brAIn made",
                         count: ch.total || 0 });
  return filters;
}

// What each filter holds, said once above its rows, so the list explains
// itself rather than being a pile of titles under a word. It is the pane's
// ONE intro line: a paragraph under the heading said what History is and
// what Restore does, and this line said it again a few pixels lower.
const HIST_HINTS = {
  snoozed: "Put off for now — each comes back by itself on the date shown. Restore brings it back now.",
  ignored: "Things you told brAIn aren't a problem. It won't raise them again unless you restore them; Delete clears the record, not your answer.",
  done: "Things you finished or brAIn fixed. Restore puts one back on To Do; Delete clears the record, not your answer.",
  aside: "Things brAIn looked at and decided weren't worth your time. Restore if you disagree.",
  changes: "Everything brAIn changed in the house, newest first. Undo puts one back; a change that can't be put back says why.",
};

function histRowsShown() {
  const data = todayState.history;
  if (!data) return [];
  const rows = todayState.histFilter === "changes"
    ? ((todayState.changes || {}).rows || [])
    : (data.rows || {})[todayState.histFilter] || [];
  const q = (todayState.histQuery || "").trim().toLowerCase();
  if (!q) return rows;
  const words = q.split(/\s+/).filter(Boolean);
  const hit = (r) => {
    const hay = `${r.title || ""} ${r.meta || ""} ${r.where || ""}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  };
  // A folded row ("Updates you ignored") is searched by what it holds, and
  // shows only the ones that match.
  return rows.map((r) => {
    if (!r.members) return hit(r) ? r : null;
    const members = r.members.filter(hit);
    return members.length ? { ...r, members } : null;
  }).filter(Boolean);
}

// Every row a Delete would clear: a folded row is the rows it holds.
function histLeaves(rows) {
  return rows.flatMap((r) => r.members || [r]);
}

function renderHistory() {
  const chips = $("#histFilters");
  const list = $("#histList");
  if (!chips || !list) return;
  const data = todayState.history;
  chips.textContent = "";
  list.textContent = "";
  const hint = $("#histHint");
  const clearBtn = $("#histClear");
  if (!data || data.error) {
    if (clearBtn) clearBtn.hidden = true;
    if (!data) {
      list.appendChild(el("p", "empty-line", "Loading…"));
      return;
    }
    // The read failed or never answered: say so, with the one way on.
    const line = el("p", "empty-line", "Couldn't load your history.");
    const again = qButton("Try again", false);
    again.type = "button";
    again.addEventListener("click", () => {
      todayState.history = null;
      renderHistory();
      refreshHistory().then(renderHistory);
    });
    line.appendChild(again);
    list.appendChild(line);
    return;
  }
  // Land on the first filter that holds something, rather than an empty
  // one, until somebody picks.
  const filters = histFilters();
  if (!todayState.histPicked) {
    const first = filters.find((f) => f.count > 0);
    if (first) todayState.histFilter = first.id;
  }
  // The decisions are the filters. The log of what brAIn changed is a count
  // in the thousands on a long-running house and is not a decision: it has
  // its own line under them.
  const logBox = $("#histChanges");
  if (logBox) {
    logBox.textContent = "";
    const log = filters.find((f) => f.id === "changes");
    logBox.hidden = !log;
    if (log) {
      const on = todayState.histFilter === "changes";
      // What the page behind it shows, not how long the log has grown: a
      // running house's count is in the thousands and says nothing (#1300).
      const open = el("button", "btn-tertiary histlogbtn", on
        ? "\u2039 Back to what you decided"
        : `${log.label} \u203a`);
      open.type = "button";
      open.setAttribute("aria-pressed", on ? "true" : "false");
      open.addEventListener("click", () => {
        todayState.histFilter = on
          ? ((filters.find((f) => f.id !== "changes" && f.count > 0)
              || filters.find((f) => f.id !== "changes") || {}).id || "snoozed")
          : "changes";
        todayState.histPicked = true;
        renderHistory();
      });
      logBox.appendChild(open);
    }
  }
  // A filter holding nothing is not offered as a choice (#1463): an
  // emptied one in front says "Nothing here." under the others.
  filters.filter((f) => f.id !== "changes" && f.count > 0).forEach((f) => {
    const on = todayState.histFilter === f.id;
    const b = el("button", "pill" + (on ? " active" : ""));
    b.type = "button";
    b.appendChild(el("span", null, f.label));
    b.appendChild(el("span", "pillcount", String(f.count)));
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", on ? "true" : "false");
    b.dataset.filter = f.id;
    b.addEventListener("click", () => {
      todayState.histFilter = f.id;
      todayState.histPicked = true;
      renderHistory();
    });
    chips.appendChild(b);
  });
  if (hint) hint.textContent = HIST_HINTS[todayState.histFilter] || "";
  const rows = histRowsShown();
  const deletable = histLeaves(rows).filter((r) => r.deletable);
  if (clearBtn) {
    clearBtn.hidden = !deletable.length;
    clearBtn.textContent = todayState.histQuery
      ? `Delete ${deletable.length} shown` : `Delete all ${deletable.length}`;
  }
  if (!rows.length) {
    const empty = el("div", "emptystate");
    empty.appendChild(el("div", "emptyico", "✓"));
    empty.appendChild(el("p", null, todayState.histQuery
      ? "Nothing here matches." : "Nothing here."));
    list.appendChild(empty);
    return;
  }
  rows.forEach((r) => list.appendChild(r.members ? makeHistoryFold(r) : makeHistoryRow(r)));
  const ch = todayState.changes;
  if (todayState.histFilter === "changes" && ch && ch.more && !todayState.histQuery) {
    const older = qButton("Show older", false);
    older.classList.add("histmore");
    older.addEventListener("click", async () => {
      older.disabled = true;
      const last = (ch.rows || [])[ch.rows.length - 1];
      try {
        const next = await api(`api/changes?before=${last ? last.at : 0}`);
        ch.rows = (ch.rows || []).concat(next.rows || []);
        ch.more = !!next.more;
        renderHistory();
      } catch (e) {
        toast(e.message || "that didn't work");
        older.disabled = false;
      }
    });
    list.appendChild(older);
  }
}

async function deleteHistory(rows, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    todayState.history = await api("api/history/clear", {
      method: "POST",
      body: JSON.stringify({ items: rows.map((r) => ({ id: r.id, at: r.at || 0 })) }),
    });
    renderHistory();
    toast(rows.length === 1 ? "Deleted from history" : `Deleted ${rows.length} from history`);
  } catch (e) {
    toast(e.message || "that didn't work");
    btns.forEach((b) => { b.disabled = false; });
  }
}

const HIST_ICONS = { snoozed: "◷", ignored: "⊘", done: "✓", aside: "↘", changes: "↺" };

// A change's line under its title: when, and where it came from.
function changeMeta(r) {
  return [agoWords(r.at), r.where].filter(Boolean).join(" · ");
}

function makeHistoryRow(r) {
  const row = el("div", "histrow");
  row.dataset.filter = todayState.histFilter;
  row.appendChild(el("span", "histico", HIST_ICONS[todayState.histFilter] || "•"));
  const text = el("div", "histtext");
  text.appendChild(el("span", "histtitle", prettyText(r.title)));
  text.appendChild(el("span", "item-state", r.meta || (r.kind ? changeMeta(r) : "")));
  row.appendChild(text);
  const actions = el("div", "histactions");
  if (r.kind && !r.press) {
    // A change that cannot be put back says why, in place of the button.
    actions.appendChild(el("p", "histreason", r.reason || "This can't be put back."));
    row.appendChild(actions);
    return row;
  }
  const press = r.press || {};
  const btn = qButton(press.label || "Restore", false);
  const btns = [btn];
  btn.addEventListener("click", async () => {
    const confirmText = (press.steps || []).map((s) => s.confirm).find(Boolean);
    if (confirmText && !window.confirm(confirmText)) return;
    btns.forEach((b) => { b.disabled = true; });
    try {
      let said = "";
      for (const step of press.steps || []) {
        const out = await api(step.route.replace(/^\//, ""), {
          method: "POST",
          ...(step.body && Object.keys(step.body).length
            ? { body: JSON.stringify(step.body) } : {}),
        });
        if (out && typeof out.text === "string") said = out.text;
      }
      await Promise.all([refreshToday(), refreshHistory()]);
      renderFindings();
      renderHistory();
      toast(said ? said.split("\n")[0] : press.label === "Undo" ? "Put back" : "Restored");
    } catch (e) {
      toast(e.message || "that didn't work");
      btns.forEach((b) => { b.disabled = false; });
    }
  });
  actions.appendChild(btn);
  if (r.deletable) {
    const del = el("button", "btn icon histdel");
    del.type = "button";
    del.setAttribute("aria-label", "Delete from history");
    tip(del, "Delete from history — your answer stands");
    del.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';
    btns.push(del);
    del.addEventListener("click", () => deleteHistory([r], btns));
    actions.appendChild(del);
  }
  row.appendChild(actions);
  return row;
}

// Rows of one kind that come in numbers ("Updates you ignored (42)",
// `today.FOLDS`), as one closed row that opens on its own rows, each with
// its Restore and Delete (#1300).
function makeHistoryFold(r) {
  const fold = el("details", "histfold");
  if (todayState.histQuery) fold.open = true;
  const head = el("summary", "histrow histfoldhead");
  head.dataset.filter = todayState.histFilter;
  head.appendChild(el("span", "histico", HIST_ICONS[todayState.histFilter] || "•"));
  const text = el("div", "histtext");
  text.appendChild(el("span", "histtitle", r.title));
  if (r.meta) text.appendChild(el("span", "item-state", r.meta));
  head.appendChild(text);
  head.appendChild(el("span", "histfoldchev"));
  fold.appendChild(head);
  const body = el("div", "histfoldbody");
  r.members.forEach((m) => body.appendChild(makeHistoryRow(m)));
  fold.appendChild(body);
  return fold;
}

(function wireHistory() {
  const search = $("#histSearch");
  if (search) {
    search.addEventListener("input", () => {
      todayState.histQuery = search.value;
      renderHistory();
    });
  }
  const clearBtn = $("#histClear");
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      const rows = histLeaves(histRowsShown()).filter((r) => r.deletable);
      if (!rows.length) return;
      if (!window.confirm(`Delete ${rows.length} item${rows.length === 1 ? "" : "s"} `
        + "from history?\n\nYour answers stand — brAIn won't raise them again. "
        + "This only clears the record.")) return;
      deleteHistory(rows, [clearBtn]);
    });
  }
})();

// ---------------------------------------------------------------------------
// Ideas — proposed cards, on their own page
// ---------------------------------------------------------------------------
// The separation from Insights is the whole design and not a layout
// choice: an idea costs nothing until it is taken, where a card costs a
// run every refresh interval for ever. So this page can afford to offer
// eight things nobody wants, and the Insights tab cannot.

const ideasState = { ideas: [], running: false, lastRun: 0, lastError: "",
                     lastCount: 0, runs: 0, open: 0 };

function takeIdeas(data) {
  if (!data) return;
  ideasState.ideas = data.ideas || [];
  ideasState.running = !!data.running;
  ideasState.lastRun = data.last_run || 0;
  ideasState.lastError = data.last_error || "";
  ideasState.lastCount = data.last_count || 0;
  ideasState.runs = data.runs || 0;
  ideasState.open = data.open || 0;
  updateIdeasBadge(ideasState.open);
}

function updateIdeasBadge(n) {
  const badge = $("#ideasBadge");
  if (!badge) return;
  badge.textContent = n ? String(n) : "";
  badge.classList.toggle("hidden", !n);
}

async function refreshIdeas() {
  try {
    takeIdeas(await api("api/ideas"));
  } catch (err) {
    console.warn("could not load the ideas", err);
  }
}

// A pass is minutes of work, so the page polls while one is in flight and
// stops the moment it is not — `h_ideas_run` starts the run and does not
// await it, so this is the only thing that will notice it finished.
let ideasPoll = null;

function ideasWatch() {
  if (ideasPoll) return;
  ideasPoll = setInterval(async () => {
    await refreshIdeas();
    renderIdeas();
    if (!ideasState.running) { clearInterval(ideasPoll); ideasPoll = null; }
  }, 4000);
}

async function ideasRun(btn) {
  if (btn) btn.disabled = true;
  try {
    takeIdeas(await api("api/ideas/run", { method: "POST" }));
    renderIdeas();
    ideasWatch();
  } catch (err) {
    toast(err.message || "that didn't work");
    if (btn) btn.disabled = false;
  }
}

async function ideaAction(idea, verb, message, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const data = await api(`api/idea/${idea.id}/${verb}`, { method: "POST" });
    takeIdeas(data);
    renderIdeas();
    // Accepting made a card, so the tab that draws cards is now stale.
    if (verb === "accept") {
      refreshInsights().then(render).catch(() => {});
    }
    toast(message);
  } catch (err) {
    btns.forEach((b) => { b.disabled = false; });
    toast(err.message || "that didn't work");
  }
}

// One idea. Three things and then two presses: what it would be called,
// why THIS house, and the question it would answer every run. The last is
// the one that says whether it is worth having — a title tells you the
// subject and only the question tells you what would arrive.
function makeIdea(idea) {
  const card = el("div", "finding idea");
  // `findmeta` and not a class of its own: every card in the panel uses
  // it for this row, and it is what supplies the gap and the caps. The
  // first cut invented `findline`, which matches no rule in the
  // stylesheet, so the pill and the date rendered as one run-on word.
  const line = el("div", "findmeta");
  line.appendChild(el("span", "findstate", "Suggested report"));
  if (idea.added_at) {
    line.appendChild(el("span", "findchecked",
      "suggested " + timeAgo(new Date(idea.added_at * 1000).toISOString())));
  }
  card.appendChild(line);
  card.appendChild(el("h3", "findtitle", idea.title || ""));

  if (idea.why) {
    const box = el("div", "findfix");
    box.appendChild(el("span", "findfixlabel", "Why this house"));
    box.appendChild(el("span", null, idea.why));
    card.appendChild(box);
  }
  if (idea.question) {
    const box = el("div", "findfix");
    box.appendChild(el("span", "findfixlabel", "What it would answer"));
    box.appendChild(el("span", null, idea.question));
    card.appendChild(box);
  }

  const actions = el("div", "findactions");
  const btns = [];
  const add = (node) => { btns.push(node); actions.appendChild(node); return node; };

  const take = add(el("button", "btn small primary", "Save"));
  tip(take, "Keep it as a report. It runs on the ordinary schedule from "
    + "then on, and you can change or delete it like any report.");
  take.addEventListener("click", () => ideaAction(
    idea, "accept", "Saved — it's with your reports now", btns));

  const no = add(el("button", "btn small ghost", "Ignore"));
  tip(no, "brAIn won't suggest it again; say why if you like.");
  no.addEventListener("click", () => ideaReasonBox(idea, card, actions));

  card.appendChild(actions);
  return card;
}

// What the page says when there is nothing on it, which is three
// different things: nobody has asked yet, the last run failed, or brAIn
// looked and had nothing to add. Only the second is a fault, and the
// third is a good answer about a well-covered house — rendering them the
// same way is what teaches somebody to press the button again.
function ideasEmptyText() {
  // Only the fault is said. Nobody having asked yet and a well-covered
  // house are both an empty row with its Run beside it.
  if (ideasState.running || !ideasState.lastError) return "";
  return `The last look didn't finish: ${ideasState.lastError}`;
}

function renderIdeas() {
  const list = $("#ideasList");
  if (!list) return;
  const btn = $("#ideasRun");
  if (btn) {
    btn.disabled = ideasState.running;
    btn.textContent = ideasState.running ? "Running…" : "Run";
    tip(btn, "Look for reports this house is missing — one Claude run");
  }

  const note = $("#ideasNote");
  if (note) {
    // The in-flight sentence is on the page and not only in the button,
    // because a run is minutes long and a greyed-out button is the same
    // thing a failed one looks like.
    const words = ideasState.running
      ? "Looking for reports this house is missing — a few minutes." : "";
    note.textContent = words;
    note.hidden = !words;
  }

  list.textContent = "";
  if (!ideasState.ideas.length) {
    const words = ideasEmptyText();
    if (words) list.appendChild(el("p", "findempty", words));
  } else {
    ideasState.ideas.forEach((i) => list.appendChild(makeIdea(i)));
  }
  const row = $("#ideasRow");
  if (row) row.classList.toggle("empty", !ideasState.ideas.length);
  // The folded line says what is inside without opening it.
  const n = ideasState.ideas.length;
  const meta = $("#ideasMeta");
  if (meta) {
    meta.textContent = ideasState.running ? "Looking…"
      : ideasState.lastError ? "The last look didn't finish"
      : n ? `${n} to look at` : "None waiting";
  }
}

// The memory document fold and the context map (both further down, with
// their loaders), declared here because a fold or Knowledge itself can be
// opened before the script has reached them.
const kDoc = { text: "", editing: false, dirty: false };
const ctxState = { data: null, run: "conversation" };

// Memory › Knowledge's folded lines: the name opens what is under it. The
// memory document is read the first time its fold opens, each visit.
document.querySelectorAll(".kfoldname").forEach((b) => b.addEventListener("click", () => {
  const body = document.getElementById(b.getAttribute("aria-controls"));
  const open = b.getAttribute("aria-expanded") !== "true";
  b.setAttribute("aria-expanded", open ? "true" : "false");
  if (body) body.hidden = !open;
  if (open && body && body.id === "kDocBody" && !kDoc.editing) loadKnowledgeDoc();
}));


// ------------------------------------------------------- knowledge modal
// The viewer for everything the analyst has learned: open questions (answer
// or dismiss), learned facts (add/remove), answered Q&A, and the shared
// memory.md the brAIn maintains.

// Where a queued fact came from, in words rather than in the source tag the
// writer stamped on it. An unknown source falls through as itself: a new
// writer showing its own tag is odd, and showing nothing is a lie.
function kSourceLabel(src) {
  const known = {
    insights: "discovered", homeowner: "your answer", confirmed: "you confirmed",
    correction: "your correction", feedback: "feedback", user: "added by you",
    panel: "added by you", assist: "voice", terminal: "terminal",
    "terminal-forget": "removal, from the terminal",
    study: "study session", automation: "automation",
    bruh_minecraft: "Minecraft", minecraft_approval: "Minecraft",
    gardenrx: "GardenRX", house_book: "house book",
  }[src];
  if (known) return known;
  // A writer this list does not name is still said in words, never as its
  // id (#1301: "bruh_minecraft" in the Taught by picker).
  const words = String(src || "").replace(/^bruh_/, "").replace(/[_:.-]+/g, " ").trim();
  return words || String(src || "");
}

// One fact still waiting for the document — a line of the inbox itself, not
// a reconstruction of it, so what is listed here is exactly what the count
// beside the button counts and exactly what the next pass will read.
//
// ✕ drops the line. It does NOT ask the consolidator to strike the text
// from memory.md, which is what the old button did: a queued fact has by
// definition never been filed, so there was nothing there to remove, and
// the request went off to delete a line that in most cases did not exist.
function makeQueuedRow(f) {
  const row = el("div", "fbitem");
  const txt = el("div", "txt");
  txt.appendChild(el("div", null, f.text));
  const when = new Date(f.ts * 1000);
  txt.appendChild(el("div", "when",
    kSourceLabel(f.source) +
    (isNaN(when.getTime()) ? "" :
      " · " + shortDate(f.ts))));
  row.appendChild(txt);
  const del = el("button", "btn icon", "✕");
  tip(del, "Drop it from the queue — it never reaches memory");
  del.addEventListener("click", async () => {
    del.disabled = true;
    try {
      const res = await api(`api/memory/inbox/${f.id}`, { method: "DELETE" });
      takeQueue(res.inbox, res.inbox_pending);
      toast("Dropped — it won't be filed");
    } catch (e) {
      toast(e.message);
      del.disabled = false;
    }
  });
  row.appendChild(del);
  return row;
}

// One fact, with its provenance. The subject chip says what it is about,
// the source says who taught it, and a run id the ledger knows becomes a
// button that opens that run in the reader every other engine-store run
// opens in — provenance a person can follow rather than a hash in a file.
const FACT_SUBJECTS_INLINE = 2;
const FACT_SUBJECT_WORDS = { house: "The house" };
function factSubjectLabel(subject) {
  const s = String(subject || "house");
  if (FACT_SUBJECT_WORDS[s]) return FACT_SUBJECT_WORDS[s];
  if (s.startsWith("area:")) {
    // A folded facet carries every id it covers ("area:a|area:b"); the first names it.
    const words = s.split("|")[0].slice(5).replace(/_/g, " ");
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
  // The server names every subject it can (`facts_store.subject_word`);
  // this is the same reading for one it sent no name for.
  if (s === "person:me") return "Someone, not recorded who";
  if (s.startsWith("person:")) {
    return s.slice(7).replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }
  const app = /^([a-z][a-z0-9_]*):./.exec(s);
  if (app && !["area", "check"].includes(app[1])) {
    const w = app[1].replace(/_/g, " ");
    return w.charAt(0).toUpperCase() + w.slice(1);
  }
  return s;
}

// The subject as a person reads it: the entity's friendly name where the
// last checks pass knew one (with the id kept in the tooltip, because the
// id is what a check and a tool name), an area's word, a person's name.
function factSubjectText(f) {
  const name = String(f.subject_name || "").trim();
  const s = String(f.subject || "house");
  if (name && !s.startsWith("area:")) return name;
  return name || factSubjectLabel(s);
}

const FACT_KIND_WORDS = {
  "": "All", house: "House", area: "Rooms", entity: "Devices",
  person: "People", rule: "Rules you set", unwatched: "Not watched",
  records: "Kept by brAIn",
};
// What a person narrows by. "All" is the chip that clears the others, and a
// kind this house holds nothing of is left out. "Kept by brAIn" are the
// rows brAIn writes by itself (a card's discoveries, a fix, a season's
// totals, a suggestion accepted: `facts_store.is_record`), and "Rules you
// set" and "Not watched" what a Wrong or a Stop watching press set: each is
// left out of every other list, All included (`facts_store.OWN_VIEW_GROUPS`),
// so All opens on what is true about the house (#1565, #1741).
const FACT_OWN_VIEW = new Set(["records", "rule", "unwatched"]);
const FACT_CHIPS = ["", "area", "entity", "house", "rule", "unwatched", "records"];

// The words a fact is listed in. One shape is rewritten, and only from the
// writer that makes it: the "confirm" ending files "Confirmed by the
// homeowner: <the fact>" (`server` ending specs), and the list shows the
// fact itself, since who confirmed it is the row's detail ("you confirmed").
// Every other row is listed as it was written (#1565).
const FACT_CONFIRMED_LEAD = "Confirmed by the homeowner: ";
function factShownText(f) {
  // The server's display words where it has them (`facts_store.shown_text`,
  // #1870): a few exact shapes of brAIn's own scaffolding said plainly.
  if (f && f.shown) return String(f.shown);
  const text = String((f && f.text) || "");
  if (f && f.source === "homeowner" && text.startsWith(FACT_CONFIRMED_LEAD)) {
    const rest = text.slice(FACT_CONFIRMED_LEAD.length).trim();
    if (rest) return rest;
  }
  return text;
}

function makeFactRow(f) {
  // The fact, and what it is about. Who taught it, when, and the run it
  // came from are the row's detail — opened by pressing the row — because
  // a list read top to bottom is read for what it says, and the
  // provenance is what you go looking for about one line.
  const row = el("div", "fbitem kfact");
  const txt = el("div", "txt");
  const open = el("button", "kfactopen");
  open.type = "button";
  open.setAttribute("aria-expanded", "false");
  open.appendChild(el("span", "kfacttext", factShownText(f)));
  txt.appendChild(open);
  // A fact made from a Wrong is stated on its own; what the person typed
  // with it is its source, in small type under it (`shown_source`).
  if (f && f.shown_source) {
    txt.appendChild(el("p", "kfactsource", `You said: ${f.shown_source}`));
  }
  // What it is about, as plain links that narrow the list to it — the
  // quickest way from one fact to everything else brAIn knows about that
  // thing. At most two are shown, "+N" says there are more (and names them),
  // and a subject the rail already has selected is left out: the list is
  // already about it, and repeating it is how a short fact became a row of
  // chips.
  const picked = new Set(String(factsView.subject || "").split("|").filter(Boolean));
  const every = [String(f.subject || "house")];
  (Array.isArray(f.subjects) ? f.subjects : []).forEach((s) => {
    if (s && !every.includes(String(s))) every.push(String(s));
  });
  const nameOf = (s) => (s === String(f.subject || "house") ? factSubjectText(f)
    : (f.subject_names && f.subject_names[s]) || factSubjectLabel(s));
  const gone = new Set(Array.isArray(f.subject_gone) ? f.subject_gone : []);
  // A chip whose words the fact already opens with ("Kitchen ceiling light:
  // on a smart switch" over "Kitchen ceiling light") is a copy of its title,
  // not a pointer (#1822): the fact's room is shown in its place, as a link
  // to that room when the browser holds it, and nothing when there is none.
  const shown = factShownText(f).toLocaleLowerCase().replace(/^the\s+/, "");
  const repeats = (s) => {
    const w = String(nameOf(s) || "").trim().toLocaleLowerCase().replace(/^the\s+/, "");
    return w.length > 2 && shown.startsWith(w);
  };
  const roomId = (room) => {
    const want = String(room || "").trim().toLocaleLowerCase();
    const hit = ((factsView.facets && factsView.facets.subjects) || []).find((x) =>
      x && x.kind === "area" && (x.name || factSubjectLabel(x.id)).toLocaleLowerCase() === want);
    return hit ? hit.id : "";
  };
  const roomOf = {};
  const swapped = every.map((s, i) => {
    if (!repeats(s)) return s;
    if (i !== 0 || !f.subject_room) return null;
    const id = roomId(f.subject_room) || `room:${f.subject_room}`;
    roomOf[id] = f.subject_room;
    return every.includes(id) ? null : id;
  }).filter(Boolean);
  const left = swapped.filter((s) => !picked.has(s));
  if (left.length) {
    const line = el("div", "kfactsubs");
    left.slice(0, FACT_SUBJECTS_INLINE).forEach((s) => {
      if (s.startsWith("room:")) {
        // A room the browser has no subject for: said, not a link.
        line.appendChild(el("span", "kfactsubj named", roomOf[s]));
        return;
      }
      const text = roomOf[s] || nameOf(s);
      const link = el("button", "kfactsubj" + (text !== s ? " named" : ""), text);
      link.type = "button";
      tip(link, `Show everything about ${text}`
        + (text !== s ? ` (${s})` : "")
        + (s === every[0] && f.subject_room ? ` · ${f.subject_room}` : ""));
      link.addEventListener("click", () => pickFactSubject(s));
      line.appendChild(link);
      if (gone.has(s)) {
        const tag = el("span", "kfactgone", "removed");
        tip(tag, "The last check of the house did not see this device.");
        line.appendChild(tag);
      }
    });
    const rest = left.slice(FACT_SUBJECTS_INLINE);
    if (rest.length) {
      const more = el("span", "kfactmore", `+${rest.length}`);
      tip(more, rest.map(nameOf).join(", "));
      line.appendChild(more);
    }
    txt.appendChild(line);
  }
  const detail = el("div", "when kfactdetail hidden");
  const bits = [kSourceLabel(f.source)];
  if (f.observed) bits.push(f.observed);
  if (f.subject && factSubjectText(f) !== f.subject) bits.push(f.subject);
  if (f.subject_room) bits.push(f.subject_room);
  if (f.predicate && String(f.predicate).startsWith("exception:")) {
    const rule = String(f.predicate).slice(10);
    bits.push(rule === "*" ? "no house check looks at it or its device"
      : rule === "room_air" ? "not read as a room's air or for heat"
      : rule === "broken" ? "a broken sensor: no check raises it or reads it"
      : rule === "retired" ? "no longer in use: no check raises it"
      : "stands " + rule + " down");
  }
  detail.appendChild(el("span", null, bits.filter(Boolean).join(" · ")));
  if (f.run_id && f.run_source) {
    const see = el("button", "btn tiny ghost kfactrun", "See the run");
    see.type = "button";
    see.addEventListener("click", () => viewConversation({
      id: f.run_id, source: f.run_source,
      title: kSourceLabel(f.source) + " run", age: f.observed || "",
    }));
    detail.appendChild(see);
  }
  txt.appendChild(detail);
  open.addEventListener("click", () => {
    const shut = detail.classList.toggle("hidden");
    open.setAttribute("aria-expanded", shut ? "false" : "true");
  });
  row.appendChild(txt);
  // A thing brAIn was told to stop watching: the undo is "Watch again",
  // said as what it does, on the row (Knowledge › Not watched).
  const unwatched = f.kind === "unwatched";
  const forget = async () => {
    if (!window.confirm(unwatched
      ? `Watch ${factSubjectText(f)} again?\n\nEvery house check looks at it `
        + "and its device again from the next pass."
      : `Delete this fact?\n\n“${f.text}”\n\nbrAIn stops `
      + "using it. Anything already written in the memory document stays "
      + "there until you edit it.")) return;
    try {
      await api(`api/fact/${encodeURIComponent(f.id)}/forget`,
                { method: "POST" });
      factsView.rows = factsView.rows.filter((r) => r.id !== f.id);
      factsView.total = Math.max(0, factsView.total - 1);
      factsView.all = Math.max(0, factsView.all - 1);
      paintFacts();
      toast(unwatched ? "Watching it again" : "Deleted");
    } catch (e) {
      toast(e.message);
    }
  };
  // Delete is on the row, never behind a menu: a fact that is wrong is
  // the commonest reason anybody opens this list.
  const del = el("button", "btn icon factdel");
  del.type = "button";
  del.setAttribute("aria-label", "Delete this fact");
  tip(del, "Delete — brAIn stops using this fact");
  del.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';
  if (unwatched) {
    del.className = "btn small factwatch";
    del.textContent = "Watch again";
    del.setAttribute("aria-label", `Watch ${factSubjectText(f)} again`);
    tip(del, "Every house check looks at it and its device again");
  }
  del.addEventListener("click", forget);
  row.appendChild(del);
  return row;
}

// The browser's state. One request per change of search, filter or sort,
// and "Show more" appends the next page rather than refetching the ones
// already on screen.
const FACTS_PAGE = 20;
const factsView = {
  q: "", kind: "", source: "", sort: "newest", subject: "",
  rows: [], total: 0, all: 0, facets: null, seq: 0, error: "",
  subjectFind: "",
};

function pickFactSubject(subject) {
  factsView.subject = factsView.subject === subject ? "" : subject;
  loadFacts(true);
  const host = $("#kKnown");
  if (host && host.scrollIntoView && window.matchMedia("(max-width: 899.98px)").matches) {
    host.scrollIntoView({ block: "start", behavior: "smooth" });
  }
}

async function loadFacts(reset = true) {
  if (!$("#kKnown")) return;
  const seq = ++factsView.seq;
  const params = new URLSearchParams({
    q: factsView.q, kind: factsView.kind, source: factsView.source,
    subject: factsView.subject,
    sort: factsView.sort, limit: String(FACTS_PAGE),
    offset: String(reset ? 0 : factsView.rows.length),
  });
  let data;
  try {
    data = await api("api/facts/browse?" + params.toString());
  } catch (e) {
    if (seq !== factsView.seq) return;
    factsView.error = "Could not read the facts: " + e.message;
    paintFacts();
    return;
  }
  // A slow answer to an older search must not paint over a newer one.
  if (seq !== factsView.seq) return;
  factsView.error = "";
  factsView.rows = reset ? (data.facts || [])
    : factsView.rows.concat(data.facts || []);
  factsView.total = Number(data.total) || 0;
  factsView.all = Number(data.all) || 0;
  factsView.facets = data.facets || null;
  paintFacts();
}

function paintFactChips() {
  const host = $("#kKnownKinds");
  if (!host) return;
  host.textContent = "";
  // A chip is a filter and the list under it says how many there are; the
  // count on each is how many a press would show.
  const kinds = (factsView.facets || {}).kinds || {};
  const total = Object.entries(kinds).reduce(
    (a, [k, b]) => a + (FACT_OWN_VIEW.has(k) ? 0 : Number(b) || 0), 0);
  FACT_CHIPS.forEach((k) => {
    const n = k ? (Number(kinds[k]) || 0) : total;
    if (k && !n && factsView.kind !== k) return;
    const on = factsView.kind === k;
    const chip = el("button", "pill" + (on ? " active" : ""));
    chip.type = "button";
    chip.dataset.kind = k;
    chip.appendChild(el("span", null, FACT_KIND_WORDS[k]));
    if (k === "records") {
      tip(chip, "What brAIn wrote down by itself: what its insight cards found, what its fixes changed, a season's totals, a suggestion you accepted. Kept out of the other lists.");
    }
    chip.appendChild(el("span", "pillcount", String(n)));
    chip.setAttribute("aria-pressed", on ? "true" : "false");
    chip.addEventListener("click", () => {
      factsView.kind = k;
      loadFacts(true);
    });
    host.appendChild(chip);
  });
}

// "All", not "Anyone": "Taught by: Anyone" was cut at half a phone's row.
const FACT_SOURCE_NONE = "All";
function paintFactSources() {
  const sel = $("#kKnownSource");
  if (!sel) return;
  const sources = (factsView.facets || {}).sources || {};
  sel.textContent = "";
  const all = el("option", null, `Taught by: ${FACT_SOURCE_NONE}`);
  all.value = "";
  sel.appendChild(all);
  Object.entries(sources).forEach(([src, n]) => {
    if (!src) return;
    const opt = el("option", null, `${kSourceLabel(src)} (${n})`);
    opt.value = src;
    sel.appendChild(opt);
  });
  if (factsView.source && !(factsView.source in sources)) {
    const opt = el("option", null, kSourceLabel(factsView.source));
    opt.value = factsView.source;
    sel.appendChild(opt);
  }
  sel.value = factsView.source;
}

function factSubjectName(s) {
  return s.name || factSubjectLabel(s.id);
}

// Every room and device brAIn has said something about, with how many: a
// rail on a wide screen and a select on a phone. Devices sit under the room
// they are in, so "what does it know about the kitchen" is one look.
function paintFactSubjects() {
  const subjects = ((factsView.facets || {}).subjects || []).slice();
  const rail = $("#kSubjects");
  const sel = $("#kSubjectSel");
  const find = (factsView.subjectFind || "").trim().toLowerCase();
  const byName = (a, b) => factSubjectName(a).localeCompare(factSubjectName(b));
  const rooms = subjects.filter((s) => s.kind === "area").sort(byName);
  const house = subjects.filter((s) => s.kind === "house" || s.kind === "person" || s.kind === "check");
  const devices = subjects.filter((s) => s.kind === "entity");
  // A sibling app's world (a game, a garden): after the house, by its name.
  const others = subjects.filter((s) => s.kind === "other").sort(byName);
  const byArea = new Map();
  devices.forEach((d) => {
    const k = d.area || "";
    if (!byArea.has(k)) byArea.set(k, []);
    byArea.get(k).push(d);
  });
  const areaNames = [...byArea.keys()].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b));
  if (sel) {
    sel.textContent = "";
    const all = el("option", null, "About: anything");
    all.value = "";
    sel.appendChild(all);
    const addGroup = (label, rows) => {
      if (!rows.length) return;
      const g = document.createElement("optgroup");
      g.label = label;
      rows.forEach((r) => {
        const opt = el("option", null, `${factSubjectName(r)} (${r.count})`);
        opt.value = r.id;
        g.appendChild(opt);
      });
      sel.appendChild(g);
    };
    addGroup("House", house);
    addGroup("Rooms", rooms);
    areaNames.forEach((a) => addGroup(a ? `Devices · ${a}` : "Devices · no room",
      byArea.get(a).slice().sort(byName)));
    addGroup("Other", others);
    if (factsView.subject && !subjects.some((s) => s.id === factsView.subject)) {
      const opt = el("option", null, factSubjectLabel(factsView.subject));
      opt.value = factsView.subject;
      sel.appendChild(opt);
    }
    sel.value = factsView.subject;
  }
  if (!rail) return;
  rail.textContent = "";
  const match = (s) => !find || factSubjectName(s).toLowerCase().includes(find)
    || String(s.id).toLowerCase().includes(find) || String(s.area || "").toLowerCase().includes(find);
  const item = (s, indent) => {
    const on = factsView.subject === s.id;
    const b = el("button", "ksub" + (on ? " active" : "") + (indent ? " dev" : ""));
    b.type = "button";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.appendChild(el("span", "ksubname", factSubjectName(s)));
    b.appendChild(el("span", "ksubcount", String(s.count)));
    if (s.name && s.name !== s.id) tip(b, s.id);
    b.addEventListener("click", () => pickFactSubject(s.id));
    return b;
  };
  const allBtn = el("button", "ksub" + (factsView.subject ? "" : " active"));
  allBtn.type = "button";
  allBtn.appendChild(el("span", "ksubname", "Everything"));
  allBtn.appendChild(el("span", "ksubcount", String(factsView.total && !factsView.subject
    ? factsView.total : subjects.reduce((a, s) => a + s.count, 0))));
  allBtn.addEventListener("click", () => { factsView.subject = ""; loadFacts(true); });
  rail.appendChild(allBtn);
  let any = false;
  const section = (label, rows, indent) => {
    const shown = rows.filter(match);
    if (!shown.length) return;
    any = true;
    rail.appendChild(el("div", "ksubhead", label));
    shown.forEach((r) => rail.appendChild(item(r, indent)));
  };
  section("House", house, false);
  section("Rooms", rooms, false);
  areaNames.forEach((a) => section(a ? a : "Devices with no room",
    byArea.get(a).slice().sort(byName), true));
  section("Other", others, false);
  if (!any) {
    rail.appendChild(el("div", "kempty small", find ? "No room or device matches."
      : "Nothing is filed under a room or device yet."));
  }
}

function paintFactActive() {
  const box = $("#kActive");
  if (!box) return;
  box.textContent = "";
  const parts = [];
  if (factsView.subject) {
    const s = ((factsView.facets || {}).subjects || []).find((x) => x.id === factsView.subject);
    parts.push(["About", s ? factSubjectName(s) : factSubjectLabel(factsView.subject),
      () => { factsView.subject = ""; }]);
  }
  if (factsView.kind) parts.push(["Kind", FACT_KIND_WORDS[factsView.kind], () => { factsView.kind = ""; }]);
  if (factsView.source) parts.push(["Taught by", kSourceLabel(factsView.source), () => { factsView.source = ""; }]);
  if (factsView.q) parts.push(["Words", `“${factsView.q}”`, () => {
    factsView.q = ""; const i = $("#kKnownSearch"); if (i) i.value = "";
  }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); loadFacts(true); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const all = el("button", "btn-tertiary", "Clear all");
    all.type = "button";
    all.addEventListener("click", () => {
      factsView.subject = ""; factsView.kind = ""; factsView.source = ""; factsView.q = "";
      const i = $("#kKnownSearch"); if (i) i.value = "";
      loadFacts(true);
    });
    box.appendChild(all);
  }
}

function paintFacts() {
  const host = $("#kKnown");
  if (!host) return;
  host.textContent = "";
  paintFactChips();
  paintFactSources();
  paintFactSubjects();
  paintFactActive();
  const more = $("#kKnownMore");
  if (factsView.error) {
    const pane = host.closest(".kknow");
    if (pane) pane.classList.remove("kbare");
    host.appendChild(el("div", "kempty", factsView.error));
    if (more) more.classList.add("hidden");
    return;
  }
  const rows = factsView.rows;
  const filtered = factsView.q || factsView.kind || factsView.source || factsView.subject;
  // Nothing filed at all: no search, filters or Clean up over an empty
  // list — the teach box and one sentence are the pane.
  const bare = !rows.length && !filtered && !factsView.all;
  const pane = host.closest(".kknow");
  if (pane) pane.classList.toggle("kbare", bare);
  if (!rows.length) {
    host.appendChild(el("div", "kempty", filtered
      ? "No facts match."
      : "Tell brAIn something below — a habit, why a device is set up the "
        + "way it is, who uses which room. It remembers that, and what it "
        + "learns watching the house."));
    if (more) more.classList.add("hidden");
    return;
  }
  if (filtered || factsView.total !== factsView.all) {
    host.appendChild(el("div", "kfsum",
      `${factsView.total} of ${factsView.all} facts`));
  }
  // Grouped by subject when sorted that way: the server sorts by the
  // subject's name, so a group is a run of consecutive rows.
  let group = null;
  rows.forEach((f) => {
    if (factsView.sort === "subject") {
      const key = String(f.subject || "house");
      if (key !== group) {
        group = key;
        const head = el("div", "kfgroup", factSubjectText(f));
        if (factSubjectText(f) !== key) tip(head, key);
        host.appendChild(head);
      }
    }
    host.appendChild(makeFactRow(f));
  });
  const hidden = Math.max(0, factsView.total - rows.length);
  if (hidden) {
    host.appendChild(el("div", "kmore", `…and ${hidden} more.`));
  }
  if (more) {
    more.classList.toggle("hidden", !hidden);
    more.textContent = `Show ${Math.min(FACTS_PAGE, hidden)} more`;
  }
}

(function wireFactsBrowser() {
  const search = $("#kKnownSearch");
  if (!search) return;
  let timer = 0;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      factsView.q = search.value.trim();
      loadFacts(true);
    }, 250);
  });
  const sort = $("#kKnownSort");
  if (sort) sort.addEventListener("change", () => {
    factsView.sort = sort.value;
    loadFacts(true);
  });
  const source = $("#kKnownSource");
  if (source) source.addEventListener("change", () => {
    factsView.source = source.value;
    loadFacts(true);
  });
  const more = $("#kKnownMore");
  if (more) more.addEventListener("click", () => loadFacts(false));
  const subjSel = $("#kSubjectSel");
  if (subjSel) subjSel.addEventListener("change", () => {
    factsView.subject = subjSel.value;
    loadFacts(true);
  });
  const find = $("#kSubjectFind");
  if (find) find.addEventListener("input", () => {
    factsView.subjectFind = find.value;
    paintFactSubjects();
  });
})();

// The list and its count, drawn from the one payload that carries both.
function takeQueue(inbox, pending) {
  const items = inbox || [];
  const factsEl = $("#kFacts");
  if (!factsEl) return;
  factsEl.textContent = "";
  if (!items.length) {
    factsEl.appendChild(el("div", "kempty",
      "Nothing waiting — it's all in the memory document."));
  }
  // Newest first: what you just taught it is what you came to check on.
  items.slice().reverse().forEach((f) => factsEl.appendChild(makeQueuedRow(f)));
  // The list is capped and the count is not, so on a very long queue say
  // what is not on screen rather than letting the two numbers disagree
  // again in a quieter way.
  const hidden = Math.max(0, (Number(pending) || 0) - items.length);
  if (hidden) {
    factsEl.appendChild(el("div", "kmore",
      `…and ${hidden} more waiting. They all get filed together.`));
  }
  renderPending(pending, memState.lastState);
}

// ---- Memory clean-up -------------------------------------------------------
//
// brAIn reads its memory document and its stored facts and proposes what to
// remove — wrong, of no value, an error, said twice, out of date — each with
// the sentence that says why. Nothing is removed until a line is ticked and
// Apply pressed; document lines are removed by the consolidator (a FORGET
// request), facts straight from the store.
const cleanupState = { data: null, ticked: null, tickedAt: 0, poll: 0 };

async function loadCleanup() {
  try {
    cleanupState.data = await api("api/memory/cleanup");
  } catch (e) {
    cleanupState.data = { error: e.message };
  }
  renderCleanup();
}

function cleanupPoll() {
  clearTimeout(cleanupState.poll);
  const d = cleanupState.data || {};
  if (d.running) cleanupState.poll = setTimeout(loadCleanup, 3000);
}

function renderCleanup() {
  const box = $("#kCleanupBox");
  const btn = $("#kCleanup");
  if (!box) return;
  const d = cleanupState.data || {};
  box.textContent = "";
  if (btn) {
    btn.disabled = !!d.running;
    btn.textContent = d.running ? "Reading memory…" : "Clean up";
  }
  const p = d.proposal;
  const rows = (p && p.rows) || [];
  if (d.running) {
    box.hidden = false;
    box.appendChild(el("p", "empty-line",
      "brAIn is reading its memory and checking it against the house. This takes a minute or two."));
    cleanupPoll();
    return;
  }
  if (d.last_error) {
    box.hidden = false;
    box.appendChild(el("p", "qerror", `The last clean-up could not finish: ${d.last_error}`));
  }
  if (!rows.length) {
    if (p && !d.last_error) {
      box.hidden = false;
      box.appendChild(el("p", "empty-line",
        d.last_note || "Nothing in memory looks wrong or useless."));
    } else if (!d.last_error) {
      box.hidden = true;
    }
    return;
  }
  box.hidden = false;
  if (!cleanupState.ticked || cleanupState.tickedAt !== p.at) {
    cleanupState.ticked = new Set(rows.map((r) => r.id));
    cleanupState.tickedAt = p.at;
  }
  box.appendChild(el("h2", "t-card", rows.length === 1
    ? "1 line to remove" : `${rows.length} lines to remove`));
  box.appendChild(el("p", "panesub",
    "Untick anything you want kept. Apply removes the rest from brAIn's memory."));
  const words = d.reasons || {};
  const list = el("div", "kcleanlist");
  rows.forEach((r) => {
    const label = el("label", "kcleanrow");
    const box2 = document.createElement("input");
    box2.type = "checkbox";
    box2.checked = cleanupState.ticked.has(r.id);
    box2.addEventListener("change", () => {
      if (box2.checked) cleanupState.ticked.add(r.id); else cleanupState.ticked.delete(r.id);
      apply.disabled = !cleanupState.ticked.size;
    });
    label.appendChild(box2);
    const body = el("span", "kcleanbody");
    const head = el("span", "kcleanhead");
    head.appendChild(el("span", "chip-status", words[r.reason] || r.reason));
    head.appendChild(el("span", "kcleantext", prettyText(r.text)));
    body.appendChild(head);
    body.appendChild(el("span", "item-state", r.why));
    label.appendChild(body);
    list.appendChild(label);
  });
  box.appendChild(list);
  const actions = el("div", "card-actions");
  const apply = qButton("Apply", true);
  apply.disabled = !cleanupState.ticked.size;
  const discard = qButton("Discard", false);
  apply.addEventListener("click", async () => {
    apply.disabled = discard.disabled = true;
    try {
      const out = await api("api/memory/cleanup/apply", {
        method: "POST", body: JSON.stringify({ ids: [...cleanupState.ticked] }) });
      cleanupState.data = out;
      cleanupState.ticked = null;
      const res = out.result || {};
      const n = (res.facts || 0) + (res.lines || 0);
      toast(n === 1 ? "Removed 1 line from memory" : `Removed ${n} lines from memory`);
      renderCleanup();
      loadFacts(true);
    } catch (e) {
      toast(e.message || "that didn't work");
      apply.disabled = discard.disabled = false;
    }
  });
  discard.addEventListener("click", async () => {
    try {
      cleanupState.data = await api("api/memory/cleanup/discard", { method: "POST" });
      cleanupState.ticked = null;
      renderCleanup();
    } catch (e) { toast(e.message || "that didn't work"); }
  });
  actions.appendChild(apply);
  actions.appendChild(discard);
  box.appendChild(actions);
}

if ($("#kCleanup")) {
  $("#kCleanup").addEventListener("click", async () => {
    try {
      cleanupState.data = await api("api/memory/cleanup/run", { method: "POST" });
      cleanupState.ticked = null;
      renderCleanup();
    } catch (e) { toast(e.message || "could not start the clean-up"); }
  });
}

async function renderKnowledge() {
  // What it knows is one list: the facts, searched and filtered on the
  // server. The memory document and its filing queue are a
  // fold on Knowledge, read when it is opened (`loadKnowledgeDoc`); the
  // folds' lines are filled from the context map, which is names and sizes.
  loadFacts(true);
  loadCleanup();
  loadContextMap();
  if (!$("#kDocBody").hidden && !kDoc.editing) loadKnowledgeDoc();
  if (!$("#kMemView") && !$("#kFacts")) return;
  let data;
  try {
    data = await api("api/knowledge");
  } catch (e) {
    toast("Could not load knowledge: " + e.message);
    return;
  }
  memState.lastState = data.memory_state;
  takeQueue(data.inbox, data.inbox_pending);
  renderMemory(data);
}

// ------------------------------------------------------ what it has measured
//
// Seven stores brAIn builds on its own, plus what it said this morning. Each
// one was readable from nowhere before this: a rhythm that has not gathered
// enough days, a baseline pass that stopped running and a house with nothing
// odd in it were three silences that looked identical from every screen.
//
// The row is the answer and the drill-down is the evidence. The row is a
// button because pressing it does something, and 44px because a row people
// miss is a row they stop pressing — the same rule `.actrow` carries.

const HOUSE_STORES = [
  ["rhythm", "When the house wakes"],
  ["baselines", "What is normal here"],
  ["thermal", "How rooms hold heat"],
  ["closures", "Doors and windows"],
  ["appliances", "Machines"],
  ["habits", "Habits"],
  ["energy", "Energy this week"],
];

async function refreshHouse() {
  // Two reads, in parallel, because they answer one question between them:
  // how far along each measurement is, and — for the ones that have landed
  // — the card brAIn wrote when it did. A tab that paid for them in series
  // would spinner over the half that had already arrived.
  await Promise.all([
    (async () => {
      try {
        houseState.data = await api("api/knowledge/house");
        houseState.error = "";
      } catch (e) {
        houseState.data = null;
        houseState.error = "Could not read what brAIn has measured: " + e.message;
      }
    })(),
    refreshMilestones(),
    refreshDeepReview(),
  ]);
  renderHouse();
}

// The milestone cards, and what is still being waited for. A card that
// exists and a measurement that has not landed are the same question asked
// at two different times, so they come from one endpoint and are rendered
// against one list of rows — a pending line under a store's own row reads
// as "this arrives when this lands", where a separate list at the bottom
// reads as a card that is missing.
async function refreshMilestones() {
  try {
    const data = await api("api/knowledge/cards");
    houseState.cards = {};
    (data.cards || []).forEach((c) => {
      if (c && c.store) houseState.cards[c.store] = c;
    });
    houseState.pending = data.pending || [];
    houseState.running = data.running || [];
  } catch (e) {
    // A tab that cannot read its cards still has seven measurements to
    // show, so this is not the tab's error — it is the absence of cards.
    houseState.cards = {};
    houseState.pending = [];
    houseState.running = [];
  }
}

const houseState = {
  data: null,      // the /api/knowledge/house payload
  error: "",       // why we could not read it — a sentence, never a blank tab
  open: "",        // which store's drill-down is open; one at a time
  cards: {},       // store id -> its milestone card, when one has been made
  pending: [],     // the milestones with no card yet, as {id, store, title}
  running: [],     // the milestone jobs in flight, as job states
  detail: {},      // store id -> its drill-down payload, fetched once
  entity: "",      // baselines: which entity's week is drawn
  buckets: null,   // baselines: that entity's 168 buckets
  filter: "",      // baselines: the search box
};

// Epoch seconds through the same two formatters everything else uses, so a
// stamp on this tab and a stamp in the ⚙ dialog can never read differently.
function agoAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return timeAgo(new Date(n * 1000).toISOString());
}

// "1:45 PM" — `fmtClock`'s shape, which is the one the rest of the panel
// uses. It was "01:45 PM" (`hour: "2-digit"`) here alone.
function clockAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return fmtClock(n);
}

// A clock time that says which day when it is not today. A bare "02:20 PM"
// read at 1:55 PM is a time that has not happened yet; the stamp was
// yesterday's.
function whenAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  const d = new Date(n * 1000);
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date())) / 86400000);
  const clock = clockAt(n);
  if (diff === 0) return clock;
  if (diff === -1) return `yesterday ${clock}`;
  if (diff === 1) return `tomorrow ${clock}`;
  return `${shortDate(n)}, ${clock}`;
}

function dateAt(epoch) {
  const n = Number(epoch) || 0;
  if (!n) return "";
  return shortDate(n);
}

// What each state says, in the store's own units. `collecting` is the one
// that has to carry a number: "not started" and "still going" are the same
// empty row otherwise, and only the second is worth waiting for.
function storeChipText(s) {
  const state = String(s.state || "not_started");
  if (state === "collecting") {
    const have = Number(s.have) || 0;
    const need = Number(s.need) || 0;
    const unit = s.unit || "days";
    let text = need ? `${have} of ${need} ${unit}` : `${have} ${unit}`;
    if (s.ready_at) text += ` · first answer ~${dateAt(s.ready_at)}`;
    return text;
  }
  if (state === "ready") {
    const ago = agoAt(s.updated_at);
    return ago ? `updated ${ago}` : "ready";
  }
  if (state === "stale") {
    const ago = agoAt(s.updated_at);
    return ago ? `stale since ${ago}` : "stale";
  }
  if (state === "unavailable") return "not available";
  return "not started";
}

// One row: the name, what it currently says, and the chip. `reason` sits
// under the summary whenever there is one — it is the "I could not look"
// half, and a state with no explanation under it is a state nobody can act
// on.
function makeStoreRow(id, name, store) {
  const s = store || {};
  const state = String(s.state || "not_started");
  const row = el("button", "krow");
  row.type = "button";
  row.dataset.store = id;
  row.dataset.state = state;
  row.setAttribute("aria-expanded", houseState.open === id ? "true" : "false");

  const txt = el("div", "ktxt");
  txt.appendChild(el("div", "kname", name));
  const summary = String(s.summary || "").trim();
  txt.appendChild(el("div", "ksum", summary
    || (state === "ready" ? "measured" : "nothing to show yet")));
  const reason = String(s.reason || "").trim();
  if (reason) txt.appendChild(el("div", "kwhy", reason));
  // A card behind a row nobody presses is a card nobody reads, so the row
  // says it has one. It is a mark on the row rather than the card itself
  // because seven sandboxed frames on one tab is the same "two open at
  // once" problem the drill-downs already answer.
  if (houseState.cards[id]) txt.appendChild(el("span", "kcardmark", "Card"));
  row.appendChild(txt);

  row.appendChild(el("span", "kchip", storeChipText(s)));
  row.addEventListener("click", () => toggleStore(id));
  return row;
}

// What a milestone job is doing, for the pending line. `queued` and
// `generating` are the two the endpoint sends; anything else is a state
// this panel does not know and says nothing about rather than guessing.
function milestoneRunning(store) {
  return (houseState.running || []).some((j) =>
    j && (j.store === store || j.milestone === store || j.id === store));
}

// The one line a measurement with no card yet gets, under its own row.
// Deliberately not a card-shaped placeholder: nothing has been written, and
// a greyed-out card reads as one that failed to load.
function makePendingLine(store, title) {
  const line = el("div", "kpending");
  line.dataset.store = store;
  line.appendChild(el("span", "kpendmark", "○"));
  line.appendChild(el("span", null, milestoneRunning(store)
    ? `Writing “${title}” now…`
    : `“${title}” — this card arrives when this measurement lands.`));
  return line;
}

// A milestone card, rendered the way an insight card is: title, summary,
// highlights, then the sandboxed visualization through `makeFrame`, which
// is the one route from an `html` payload to a frame. There is no
// regenerate/edit/feedback/delete menu — a milestone is not a card you
// keep re-running, it is the thing brAIn wrote the day it worked something
// out — so the single control is "make it again from the numbers as they
// are now".
function makeMilestoneCard(card) {
  const box = el("article", "card kcard");
  box.dataset.milestone = card.id;

  const head = el("div", "card-head");
  head.appendChild(el("span", "cicon", "🎓"));
  const titles = el("div", "ctitles");
  titles.appendChild(el("div", "cat", "What brAIn worked out"));
  titles.appendChild(el("h3", null, card.title || "A measurement landed"));
  head.appendChild(titles);
  box.appendChild(head);

  if (card.summary) box.appendChild(el("div", "summary", card.summary));

  const highlights = Array.isArray(card.highlights) ? card.highlights : [];
  if (highlights.length) {
    const hls = el("div", "highlights");
    highlights.forEach((h) => {
      if (!h || !h.label) return;
      const cell = el("div", "hl");
      cell.appendChild(el("div", "l", String(h.label)));
      cell.appendChild(el("div", "v", String(h.value != null ? h.value : "—")));
      hls.appendChild(cell);
    });
    box.appendChild(hls);
  }

  if (card.html) box.appendChild(makeFrame(card));

  const foot = el("div", "foot");
  const when = dateAt(card.made_at);
  if (when) foot.appendChild(el("span", null, `Made ${when}`));
  const because = String(card.made_because || "").trim();
  if (because) foot.appendChild(el("span", "because", `· ${because}`));
  foot.appendChild(el("span", "spacer"));
  const again = el("button", "btn small", "Make this again");
  tip(again, "Write this card again from the numbers as they are now");
  again.addEventListener("click", () => remakeMilestone(card.id, again));
  foot.appendChild(again);
  box.appendChild(foot);
  return box;
}

// The one control. A 409 here is not a failure: the measurement really has
// no answer at the moment (a store rebuilt from a shorter history, a meter
// removed), and the endpoint says so in a sentence — so it is a toast in
// the ordinary voice rather than a red error about something nobody did
// wrong.
async function remakeMilestone(id, btn) {
  if (btn) btn.disabled = true;
  try {
    const resp = await fetch(`api/knowledge/card/${encodeURIComponent(id)}/refresh`,
      { method: "POST", headers: { "Content-Type": "application/json" } });
    let body = {};
    try { body = await resp.json(); } catch (e) { body = {}; }
    if (!resp.ok) {
      toast(body.error || `Could not make it again (HTTP ${resp.status})`);
      return;
    }
    toast(body.made ? "Written again from the numbers as they are now"
      : body.queued ? "Writing it again — it'll appear here when it lands"
      : "Already being written");
    await refreshMilestones();
    renderHouse();
  } catch (e) {
    toast(e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderHouse() {
  const host = $("#kStores");
  const briefBox = $("#kBrief");
  if (!host || !briefBox) return;
  host.textContent = "";
  briefBox.textContent = "";

  if (houseState.error) {
    briefBox.appendChild(el("div", "kempty", houseState.error));
    host.appendChild(el("div", "kempty", houseState.error));
    return;
  }
  const data = houseState.data || {};
  renderBrief(briefBox, data);

  const stores = data.stores || {};
  const pending = {};
  (houseState.pending || []).forEach((m) => {
    if (m && m.store) pending[m.store] = m;
  });
  HOUSE_STORES.forEach(([id, name]) => {
    host.appendChild(makeStoreRow(id, name, stores[id]));
    // The pending line rides with its row, always — it is one muted
    // sentence, and what it says is about this measurement.
    if (pending[id]) {
      host.appendChild(makePendingLine(id, pending[id].title || name));
    }
    // The card opens with the row, above the evidence: the row is the
    // answer, the card is what brAIn wrote about it, and the drill-down
    // is the numbers underneath.
    if (houseState.open === id) {
      if (houseState.cards[id]) {
        host.appendChild(makeMilestoneCard(houseState.cards[id]));
      }
      host.appendChild(makeDrill(id));
    }
  });
  // A card with no measurement row behind it (the garden's season, from
  // GardenRX) is drawn after the rows, open: there is no row to press.
  const rowIds = new Set(HOUSE_STORES.map(([id]) => id));
  Object.keys(houseState.cards || {}).forEach((store) => {
    if (!rowIds.has(store)) host.appendChild(makeMilestoneCard(houseState.cards[store]));
  });
}

// What brAIn said this morning, or the one sentence explaining why it said
// nothing. "Off" and "nothing was worth saying" are different answers and
// only the first has something to do about it — which is why the off case
// names the tab the switch is on rather than saying "no brief today".
function renderBrief(box, data) {
  const brief = data.brief || {};
  if (!brief.enabled) {
    box.appendChild(el("p", "kbrieftext off",
      "The morning brief is off. It is switched on in Home Assistant, under "
      + "Settings › Add-ons › brAIn › Configuration, once a phone to send it to is set."));
    return;
  }
  const text = String(brief.text || "").trim();
  if (text) {
    const when = new Date((Number(brief.last_sent) || 0) * 1000);
    const today = new Date();
    const sameDay = when.toDateString() === today.toDateString();
    box.appendChild(el("div", "kbriefwhen", brief.last_sent
      ? (sameDay ? `This morning, ${clockAt(brief.last_sent)}`
                 : `${dateAt(brief.last_sent)}, ${clockAt(brief.last_sent)}`)
      : "The last brief"));
    box.appendChild(el("p", "kbrieftext", text));
  } else if (brief.error) {
    box.appendChild(el("p", "kbrieftext off",
      `The last brief did not go out: ${brief.error}`));
  } else {
    // The brief's whole design is a refusal — it is silent most mornings on
    // purpose — so silence is reported as the working state it is.
    box.appendChild(el("p", "kbrieftext off",
      "Nothing was worth saying this morning. The brief only goes out when "
      + "something has changed."));
  }
  // The week's report is a note in Insights › Notes (#1902), not here.
}

// One drill-down at a time: two open at once turns a list of seven answers
// into a page nobody can see the shape of.
async function toggleStore(id) {
  if (houseState.open === id) {
    houseState.open = "";
    renderHouse();
    return;
  }
  houseState.open = id;
  renderHouse();
  if (houseState.detail[id] !== undefined) return;
  try {
    houseState.detail[id] = await api(`api/knowledge/house/${id}`);
  } catch (e) {
    houseState.detail[id] = { error: e.message };
  }
  if (houseState.open === id) renderHouse();
}

// A store's payload holds its rows under whichever name that store calls
// them. Reading several is not laxness — it is the same "I could not tell"
// rule the checks carry: a shape we do not recognise is reported as nothing
// measured, never as an empty house.
function houseRows(payload, keys) {
  // Two of these routes answer with a bare list (`_baselines_rows`,
  // `_closure_rows`) and the rest with an object naming one. Both are the
  // route's own shape and neither is wrong; what would be wrong is a
  // renderer that only knows one and reports the other as an empty house.
  if (Array.isArray(payload)) return payload.slice();
  for (const key of keys) {
    const value = payload && payload[key];
    if (Array.isArray(value)) return value.slice();
    if (value && typeof value === "object") {
      return Object.keys(value).map((k) => ({ id: k, entity_id: k, ...value[k] }));
    }
  }
  return [];
}

function drillEmpty(id, message) {
  const box = el("div", "kdrill");
  box.dataset.store = id;
  box.appendChild(el("div", "kempty", message));
  return box;
}

function num(v, digits) {
  const n = Number(v);
  if (!isFinite(n)) return "";
  return digits ? n.toFixed(digits) : String(Math.round(n));
}

function makeDrill(id) {
  const payload = houseState.detail[id];
  if (payload === undefined) return drillEmpty(id, "Reading…");
  if (payload && payload.error) {
    return drillEmpty(id, `Could not read it: ${payload.error}`);
  }
  const store = ((houseState.data || {}).stores || {})[id] || {};
  const box = el("div", "kdrill");
  box.dataset.store = id;
  const drawn = ({
    rhythm: drillRhythm, baselines: drillBaselines, thermal: drillThermal,
    closures: drillClosures, appliances: drillAppliances, habits: drillHabits,
    energy: drillEnergy,
  }[id] || (() => null))(box, payload || {});
  if (!drawn) {
    // Nothing to draw is the store's own answer, in the store's own words:
    // "no ZHA in this house" and "the pass has not run" are different, and
    // only the store knows which this is.
    box.appendChild(el("div", "kempty", store.reason
      || "Nothing measured yet — it fills in as the house records more."));
  }
  return box;
}

function drillTable(box, head, rows) {
  if (!rows.length) return false;
  const wrap = el("div", "ktablewrap");
  const table = el("table", "ktable");
  const thead = el("thead");
  const hr = el("tr");
  head.forEach((h) => hr.appendChild(el("th", null, h)));
  thead.appendChild(hr);
  table.appendChild(thead);
  const body = el("tbody");
  rows.forEach((cells) => {
    const tr = el("tr");
    cells.forEach((c) => tr.appendChild(el("td", null, c)));
    body.appendChild(tr);
  });
  table.appendChild(body);
  wrap.appendChild(table);
  box.appendChild(wrap);
  return true;
}

// ---- rhythm: when the house gets up and when it settles, weekdays and
// weekends apart, because one number over both is wrong on all seven days.
function drillRhythm(box, payload) {
  const rows = [];
  [["weekday", "Weekdays"], ["weekend", "Weekends"]].forEach(([key, label]) => {
    const part = payload[key] || {};
    const cell = (shape) => {
      if (!shape || !shape.at) return "not measured yet";
      const spread = Number(shape.spread_min) || 0;
      return spread ? `${shape.at} ± ${Math.round(spread)} min` : shape.at;
    };
    const days = (part.wakes || {}).days || (part.settles || {}).days || 0;
    rows.push([label, cell(part.wakes), cell(part.settles),
               days ? `${days} days` : "—"]);
  });
  return drillTable(box, ["", "Wakes", "Settles", "Measured over"], rows);
}

// ---- baselines: 480-odd entities is a list nobody scrolls, so it is a
// search box, and the week itself is a picture — 168 numbers in a table is
// data rather than an answer.
function drillBaselines(box, payload) {
  const rows = houseRows(payload, ["entities", "rows", "measured"]);
  if (!rows.length) return false;

  const find = el("input", "kfind");
  find.type = "search";
  find.placeholder = "Find a sensor…";
  find.setAttribute("aria-label", "Find a sensor");
  find.value = houseState.filter;
  find.addEventListener("input", () => {
    houseState.filter = find.value;
    paintBaselineList(list, rows);
  });
  box.appendChild(find);

  const list = el("div", "kfindlist");
  box.appendChild(list);
  paintBaselineList(list, rows);

  const chart = el("div", "kchart");
  chart.id = "kBaselineChart";
  box.appendChild(chart);
  paintBaselineChart(chart);
  return true;
}

function paintBaselineList(list, rows) {
  const q = houseState.filter.trim().toLowerCase();
  list.textContent = "";
  const shown = rows.filter((r) => !q
    || String(r.entity_id || "").toLowerCase().includes(q)
    || String(r.name || "").toLowerCase().includes(q)).slice(0, 40);
  if (!shown.length) {
    list.appendChild(el("div", "kempty", "Nothing here by that name."));
    return;
  }
  shown.forEach((r) => {
    const id = String(r.entity_id || r.id || "");
    const btn = el("button", "kpick" + (houseState.entity === id ? " on" : ""),
      r.name || id);
    btn.type = "button";
    if (r.flat) btn.appendChild(el("span", "kflag", "flat"));
    btn.addEventListener("click", () => pickBaseline(id, r.name || id));
    list.appendChild(btn);
  });
}

async function pickBaseline(entityId, name) {
  houseState.entity = entityId;
  houseState.entityName = name || entityId;
  houseState.buckets = null;
  renderHouse();
  let data;
  try {
    const res = await api(`api/baselines?entity_id=${encodeURIComponent(entityId)}`);
    // The route answers with the whole store's progress and the one entity
    // under `baseline`; the entity is what the chart is about.
    data = res.baseline || (res.buckets ? res : null)
      || { empty: true, error: res.error || "" };
  } catch (e) {
    data = { error: e.message };
  }
  if (houseState.entity !== entityId) return;
  houseState.buckets = data;
  const chart = $("#kBaselineChart");
  if (chart) paintBaselineChart(chart);
}

const SVG_NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs) => {
  const node = document.createElementNS(SVG_NS, tag);
  Object.keys(attrs || {}).forEach((k) => node.setAttribute(k, attrs[k]));
  return node;
};
const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// The bucket index Home Assistant's own week uses: hour of the week, Monday
// first. `getDay()` is Sunday-first, so the shift is not cosmetic — an
// unshifted "now" marker points at the wrong day, which is the one thing a
// marker must not do.
function nowBucket() {
  const now = new Date();
  return ((now.getDay() + 6) % 7) * 24 + now.getHours();
}

// A week of one sensor: the median as a line, the spread as a band around
// it, and a mark where we are now. A bucket with no samples breaks the line
// rather than being drawn through — "nothing measured at 3am on a Tuesday"
// is not the same claim as a number.
function paintBaselineChart(chart) {
  chart.textContent = "";
  if (!houseState.entity) {
    chart.appendChild(el("div", "kempty",
      "Pick a sensor to see what it normally reads, hour by hour."));
    return;
  }
  const data = houseState.buckets;
  if (!data) {
    chart.appendChild(el("div", "kempty", "Reading…"));
    return;
  }
  if (data.error) {
    chart.appendChild(el("div", "kempty", `Could not read it: ${data.error}`));
    return;
  }
  if (data.flat) {
    chart.appendChild(el("div", "kempty",
      "This one never moves, so it has no spread and no baseline — which is "
      + "an answer, not a gap."));
    return;
  }
  const buckets = data.buckets || {};
  const points = [];
  for (let i = 0; i < 168; i += 1) {
    const b = buckets[String(i)] || buckets[i];
    if (!b || !isFinite(Number(b.median))) { points.push(null); continue; }
    points.push({ i, m: Number(b.median), s: Math.abs(Number(b.spread) || 0) });
  }
  const real = points.filter(Boolean);
  if (!real.length) {
    chart.appendChild(el("div", "kempty",
      "No hour of the week has enough samples yet."));
    return;
  }

  const W = 700;
  const H = 190;
  const PAD_L = 46;
  const PAD_B = 22;
  const PAD_T = 10;
  let lo = Math.min(...real.map((p) => p.m - p.s));
  let hi = Math.max(...real.map((p) => p.m + p.s));
  if (hi - lo < 1e-6) { hi += 0.5; lo -= 0.5; }
  const x = (i) => PAD_L + (i / 167) * (W - PAD_L - 8);
  const y = (v) => PAD_T + (1 - (v - lo) / (hi - lo)) * (H - PAD_T - PAD_B);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`, class: "kweek",
    role: "img",
    "aria-label": `What ${houseState.entityName || houseState.entity} normally reads, `
      + "per hour of the week",
  });

  // Day boundaries, labelled. A chart of 168 unlabelled columns is a
  // texture; the labels are what make it a week.
  for (let d = 0; d < 7; d += 1) {
    if (d) svg.appendChild(svgEl("line", {
      class: "kgrid", x1: x(d * 24), x2: x(d * 24), y1: PAD_T, y2: H - PAD_B }));
    const tick = svgEl("text", {
      class: "ktick", x: x(d * 24 + 12), y: H - 6, "text-anchor": "middle" });
    tick.textContent = DAY_NAMES[d];
    svg.appendChild(tick);
  }
  // Two value ticks: the top and the bottom of what this sensor does.
  const unit = data.unit ? ` ${data.unit}` : "";
  [[hi, PAD_T + 4], [lo, H - PAD_B]].forEach(([v, ty]) => {
    const t = svgEl("text", { class: "ktick", x: PAD_L - 6, y: ty,
                              "text-anchor": "end" });
    t.textContent = `${num(v, Math.abs(v) < 10 ? 1 : 0)}${unit}`;
    svg.appendChild(t);
  });

  // The band and the line, in segments: a gap in the data is a gap here.
  let run = [];
  const flush = () => {
    if (run.length > 1) {
      const top = run.map((p) => `${x(p.i)},${y(p.m + p.s)}`);
      const bottom = run.slice().reverse().map((p) => `${x(p.i)},${y(p.m - p.s)}`);
      svg.appendChild(svgEl("polygon", {
        class: "kband", points: top.concat(bottom).join(" ") }));
      svg.appendChild(svgEl("polyline", {
        class: "kline", points: run.map((p) => `${x(p.i)},${y(p.m)}`).join(" ") }));
    } else if (run.length === 1) {
      svg.appendChild(svgEl("circle", {
        class: "kline", cx: x(run[0].i), cy: y(run[0].m), r: 1.6 }));
    }
    run = [];
  };
  points.forEach((p) => { if (p) run.push(p); else flush(); });
  flush();

  // Where we are now, so the picture answers "is this hour unusual" without
  // anybody counting columns.
  const nb = nowBucket();
  svg.appendChild(svgEl("line", {
    class: "know", x1: x(nb), x2: x(nb), y1: PAD_T, y2: H - PAD_B }));

  chart.appendChild(svg);
  const foot = el("div", "kchartfoot",
    `${houseState.entityName || houseState.entity} · ${real.length} of 168 hours measured`
    + (data.overall && isFinite(Number(data.overall.median))
        ? ` · usually ${num(data.overall.median, 1)}${unit}` : "")
    + (data.trend && data.trend.per_day
        ? ` · drifting ${num(data.trend.per_day, 2)}${unit} a day` : ""));
  chart.appendChild(foot);
}

// ---- thermal: two numbers per room, sorted by the one people have an
// intuition for. τ is the time constant — how long the room takes to give up
// most of its heat — and it is the reciprocal of the loss rate.
function drillThermal(box, payload) {
  const all = houseRows(payload, ["rooms", "entities", "rows"]);
  if (!all.length) return false;
  // A room the nightly pass could not measure carries its reason
  // (`measured: false`, `why_not_measured`) and is said in words under the
  // table — a row of dashes says nothing anybody can act on.
  const rooms = all.filter((r) => r.measured !== false);
  const left = all.filter((r) => r.measured === false);
  const sorted = rooms.slice().sort((a, b) =>
    (Number(a.tau_h) || 1e9) - (Number(b.tau_h) || 1e9));
  const rows = sorted.map((r) => [
    r.name || r.entity_id || r.id || "",
    num(r.k, 3) || "—",
    num(r.tau_h, 1) || "—",
    r.gain != null ? `${num(r.gain, 2)}°/h` : "—",
    r.hours_to_warm != null ? `${num(r.hours_to_warm, 1)} h` : "—",
  ]);
  const ok = drillTable(box,
    ["Room", "Loss k /h", "τ hours", "Gain", "To warm"], rows);
  if (left.length) {
    const sec = el("div", "kunmeasured");
    sec.appendChild(el("div", "ksubhead", "Not measured"));
    const list = el("ul", "kunmeasuredlist");
    left.forEach((r) => {
      const why = String(r.why_not_measured || "").trim();
      list.appendChild(el("li", null, `${r.name || r.entity_id || r.id || ""}: `
        + (why ? why.replace(/\.$/, "") : "no reason recorded")));
    });
    sec.appendChild(list);
    box.appendChild(sec);
  }
  thermalReference(box, payload);
  return ok || left.length > 0;
}

// Every room above is measured against ONE outdoor thermometer, so which
// one, and why, is said under the table — and the person who knows better
// can change it. A reference nobody can check is one nobody can correct.
// Drawn even when no room was measured, because a wrong reference is the
// likeliest reason none was. The choice is a panel setting
// (`thermal_outdoor`) and takes effect at the next measuring pass, which
// is started on the spot rather than left for tonight.
function thermalReference(box, payload) {
  const cands = Array.isArray(payload.outdoor_candidates)
    ? payload.outdoor_candidates : [];
  if (!payload.outdoor && !cands.length) return;
  const wrap = el("div", "kref");
  wrap.appendChild(el("div", "kfoot", payload.outdoor
    ? `Measured against ${payload.outdoor}${payload.unit ? ` (${payload.unit})` : ""}.`
    : "No outdoor reference yet."));
  if (payload.outdoor_why) wrap.appendChild(el("div", "kfoot", payload.outdoor_why));
  const choice = payload.outdoor_choice || "";
  if (choice && choice !== payload.outdoor) {
    wrap.appendChild(el("div", "kfoot",
      `${choice} was chosen and is measured against from the next measuring pass.`));
  }
  if (cands.length) {
    const label = el("label", "kreflabel", "Outdoor reference ");
    const sel = el("select", "sel");
    sel.appendChild(new Option("Let brAIn choose", ""));
    const listed = new Set();
    cands.forEach((c) => {
      listed.add(c.entity_id);
      sel.appendChild(new Option(
        `${c.name || c.entity_id} (${c.entity_id})`
        + (c.ruled_out ? ` — ${c.ruled_out}` : ""), c.entity_id));
    });
    if (choice && !listed.has(choice)) sel.appendChild(new Option(choice, choice));
    sel.value = choice;
    sel.addEventListener("change", async () => {
      sel.disabled = true;
      try {
        await api("api/settings", {
          method: "PUT", body: JSON.stringify({ thermal_outdoor: sel.value || null }) });
        // A 409 is a pass already running, which will read the choice too.
        await api("api/baselines/run", { method: "POST" }).catch(() => null);
        toast(sel.value
          ? `Re-measuring the rooms against ${sel.value} — a few minutes`
          : "Re-measuring, with brAIn choosing the reference — a few minutes");
      } catch (e) {
        toast(e.message);
      } finally {
        sel.disabled = false;
      }
    });
    label.appendChild(sel);
    wrap.appendChild(label);
  }
  box.appendChild(wrap);
}

// ---- closures: how much of each hour of the week each door is open. A
// number per hour is the measurement; the block is what makes it readable.
function drillClosures(box, payload) {
  const rows = houseRows(payload, ["entities", "closures", "rows"]);
  if (!rows.length) return false;
  rows.slice(0, 12).forEach((r) => {
    const wrap = el("div", "kheat");
    wrap.appendChild(el("div", "kheatname",
      `${r.name || r.entity_id || r.id}`
      + (r.overall != null ? ` — open ${num(Number(r.overall) * 100)}% of the time` : "")));
    const grid = el("div", "kheatgrid");
    const buckets = r.buckets || {};
    for (let d = 0; d < 7; d += 1) {
      const label = el("span", "kheatday", DAY_NAMES[d]);
      grid.appendChild(label);
      for (let h = 0; h < 24; h += 1) {
        const key = String(d * 24 + h);
        // The route sends the open fraction itself; the store it reads keeps
        // `{open, hours}`. Either is a fraction and neither is a missing
        // bucket — which is `null`/absent, and a different claim.
        const raw = key in buckets ? buckets[key] : buckets[d * 24 + h];
        const value = (raw && typeof raw === "object") ? raw.open : raw;
        const cell = el("span", "kcell");
        if (value === undefined || value === null) {
          // An hour nobody watched is a different answer from an hour it was
          // never open in, and both are invisible if they share a colour.
          cell.classList.add("unwatched");
          cell.title = `${DAY_NAMES[d]} ${h}:00 — not watched`;
        } else {
          const open = Math.max(0, Math.min(1, Number(value) || 0));
          cell.style.opacity = String(0.10 + open * 0.90);
          cell.title = `${DAY_NAMES[d]} ${h}:00 — open ${num(open * 100)}%`;
        }
        grid.appendChild(cell);
      }
    }
    wrap.appendChild(grid);
    box.appendChild(wrap);
  });
  box.appendChild(el("div", "kfoot",
    "Darker is more often open. A pale square is an hour nothing watched."));
  return true;
}

// ---- appliances: the watts this machine itself runs at, never a number
// somebody typed, plus what it is doing right now.
function drillAppliances(box, payload) {
  const rows = houseRows(payload, ["appliances", "entities", "rows"]);
  if (!rows.length) return false;
  const table = rows.map((r) => [
    r.name || r.entity_id || r.id || "",
    r.idle_w != null ? `${num(r.idle_w)} W` : "—",
    r.busy_w != null ? `${num(r.busy_w)} W` : "—",
    r.threshold_w != null ? `${num(r.threshold_w)} W` : "—",
    r.settle_min != null ? `${num(r.settle_min)} min` : "—",
    // What it is doing NOW is a live fetch and can fail on its own — an
    // empty `now` is the recorder not answering, which is not "idle".
    ((r.now || {}).state || r.state || "—"),
  ]);
  const ok = drillTable(box,
    ["Machine", "Idle", "Running", "Threshold", "Quiet phase", "Now"], table);
  if (ok && payload.live_error) {
    box.appendChild(el("div", "kfoot",
      `What each is doing now could not be read: ${payload.live_error}`));
  }
  return ok;
}

// ---- habits: what you do by hand often enough to be a habit, and the rules
// you keep undoing. Both are counts with denominators — a count on its own
// reports "six times in a fortnight" and "six times in two months" the same.
function drillHabits(box, payload) {
  // `routines` is an object about the ledger with the mined rows inside it,
  // not a list — reading it as one would turn three counts into three rows.
  const habits = houseRows(payload.routines || {}, ["rows"]);
  const patterns = houseRows(payload, ["patterns"]);
  let drew = false;
  if (habits.length) {
    box.appendChild(el("h4", "kdrillhead", "What you do by hand"));
    drew = drillTable(box, ["What", "When", "Days", "Share", "Offer it?"],
      habits.map((r) => [
        `${r.name || r.entity_id || r.id || ""} → ${r.state || ""}`,
        r.at || "—",
        r.days != null ? `${r.days} of ${r.eligible_days ?? "?"}` : "—",
        r.share != null ? `${num(Number(r.share) * 100)}%` : "—",
        r.proposable === false ? "no" : (r.proposable ? "yes" : "—"),
      ])) || drew;
  }
  if (patterns.length) {
    box.appendChild(el("h4", "kdrillhead", "Rules you keep undoing"));
    drew = drillTable(box, ["Automation", "Times", "Days", "When"],
      patterns.map((r) => [
        r.name || r.automation || r.id || "",
        String(r.events ?? r.count ?? "—"),
        String(r.days ?? "—"),
        (r.from_hour != null && r.to_hour != null)
          ? `${String(r.from_hour).padStart(2, "0")}:00–${String(r.to_hour).padStart(2, "0")}:00`
          : "—",
      ])) || drew;
  }
  return drew;
}

// ---- energy: last week against the week before, both seven complete local
// days, because half of today against seven full days is a fall that is
// nothing but the clock.
function drillEnergy(box, payload) {
  // `available: false` is the store's own answer with its own reason on it —
  // "no energy configuration" and "the recorder had nothing to say" send
  // somebody to two different places, and neither is an empty table.
  if (payload.available === false) return false;
  const halves = [["energy", "Electricity"], ["cost", "Cost"]]
    .map(([key, label]) => [label, payload[key]])
    .filter(([, half]) => half && (half.this != null || half.last != null));
  if (!halves.length) return false;
  const rows = halves.map(([label, half]) => {
    const pct = half.change_pct;
    // The unit rides on each half, because a cost and a consumption are two
    // different units and one `unit` for both quotes the wrong one.
    const unit = half.unit ? ` ${half.unit}` : "";
    return [
      label,
      `${num(half.this, 1)}${unit}`,
      `${num(half.last, 1)}${unit}`,
      pct == null ? "not comparable"
                  : `${pct > 0 ? "+" : ""}${num(pct, 1)}%`,
      half.days != null ? `${half.days} days` : "—",
    ];
  });
  return drillTable(box,
    ["", "This week", "Week before", "Change", "Complete"], rows);
}

// The consolidate button says how much is waiting, so pressing it is an
// informed choice rather than a hopeful one — and it stays "Filing…" for
// as long as a pass is actually in flight, whoever started it. Reading
// that off a local flag meant the button came back to life the instant the
// request returned, inviting a second press onto a pass still running.
function renderPending(n, state) {
  const label = $("#kPending");
  const btn = $("#kConsolidate");
  if (!label || !btn) return;
  const count = Number(n) || 0;
  const busy = memState.consolidating || !!(state && state.merging);
  label.textContent = count
    ? `${count} thing${count === 1 ? "" : "s"} waiting`
    : "nothing waiting";
  label.classList.remove("hidden");
  btn.disabled = busy || !count;
  btn.textContent = busy ? "Filing…" : "File into memory now";
}

// ---- home memory file: formatted view, raw-markdown edit, Claude merge ----

const memState = { editing: false, dirty: false, text: "", pollTimer: null,
                   consolidating: false, lastReported: 0, watching: false,
                   pollFails: 0,
                   // The last consolidation state seen, so dropping one row
                   // from the queue can redraw the button without a second
                   // round trip for something that has not changed.
                   lastState: null };

// How often to ask whether a pass has landed. It was 2.5s against the full
// knowledge payload; the endpoint is now a flag, so this is cheap — but a
// consolidation takes minutes, not seconds, and nothing is gained by
// asking twice a second.
const MEM_POLL_MS = 4000;

const MEM_TEMPLATE = "# Home Memory\n\n## Preferences\n\n## Entity nicknames\n\n"
  + "## Household patterns\n\n## Device notes\n";

// Minimal markdown renderer for the memory document (headings, lists, bold,
// italic, inline code, links). Input is escaped first, so the produced HTML
// contains only tags we emit ourselves.
function mdInline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\*([^*]+)\*/g, "<i>$1</i>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

function mdToHtml(md) {
  // Escape first, strip comments second. Stripping `<!-- -->` out of raw
  // markup is a sanitiser shape — one pass over nested or truncated
  // comments leaves `<!--` behind — and it never needed to be one: the
  // escape below is what makes this safe, and running it first means the
  // comment strip is only ever tidying already-inert text.
  md = String(md || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  md = md.replace(/&lt;!--[\s\S]*?--&gt;/g, "");
  const out = [];
  let list = null;
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  md.split("\n").forEach((raw) => {
    const line = raw.trimEnd();
    const h = line.match(/^(#{1,6})\s+(.*)/);
    const ul = line.match(/^\s*[-*]\s+(.*)/);
    const ol = line.match(/^\s*\d+\.\s+(.*)/);
    if (h) { closeList(); out.push(`<h${h[1].length}>${mdInline(h[2])}</h${h[1].length}>`); }
    else if (ul) {
      if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
      out.push(`<li>${mdInline(ul[1])}</li>`);
    } else if (ol) {
      if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
      out.push(`<li>${mdInline(ol[1])}</li>`);
    } else if (!line.trim()) { closeList(); }
    else { closeList(); out.push(`<p>${mdInline(line)}</p>`); }
  });
  closeList();
  return out.join("\n");
}

// Everything on this tab that depends only on the consolidator's state, so
// the poll can keep it live without re-fetching the document behind it.
// " (2m 10s)" for a pass that has been running `secs`, or "" when we don't
// know — an unknown elapsed is silence, never a confident "(0s)". The server
// does the subtraction, so a phone with a wrong clock still reads right.
function elapsedLabel(secs) {
  const s = Math.max(0, Math.floor(Number(secs) || 0));
  if (!s) return "";
  if (s < 60) return ` (${s}s)`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return rem ? ` (${m}m ${rem}s)` : ` (${m}m)`;
}

function renderMemoryProgress(st) {
  if (!$("#kMemMerging")) return;
  const merging = !!st.merging;
  const running = !!st.running;
  $("#kMemMerging").classList.toggle("hidden", !merging);
  $("#kMemMergingSpin").classList.toggle("hidden", !running);
  // A pass that is running says so, and says whose it is. The daemon's own
  // passes used to be invisible here, so the queue emptied with nothing on
  // screen accounting for it.
  // How long it has been going, not how long it "takes". A pass is one Claude
  // call that rewrites the whole document, so its length depends on the
  // document — "a few minutes" answered a question nobody was asking, while
  // the one they were ("is this still working, or is it stuck?") needs a
  // number that moves.
  const since = elapsedLabel(st.running_for);
  $("#kMemMergingText").textContent = running
    ? (st.by === "you"
        ? `Filing these into the memory document now…${since}`
        : `brAIn is filing memory now — this runs daily, and early when the queue builds up.${since}`)
    : "Queued — it lands at the next consolidation…";

  // A queue that has been waiting far longer than the daily pass is not a
  // busy consolidator, it is one that is not running — and that failed
  // silently for weeks once, with every screen saying everything was fine.
  // Whatever the cause, this is the symptom, so this is what gets said.
  // A pass that failed says what it hit, here, rather than only in a toast
  // that has already gone: this is the screen you come back to.
  const stale = Number(st.stale_hours) || 0;
  const staleBox = $("#kMemStale");
  const trouble = !running && (st.error || stale);
  staleBox.classList.toggle("hidden", !trouble);
  if (st.error) {
    staleBox.textContent = `The last attempt to file memory did not finish: `
      + `${st.error}`;
  } else if (stale) {
    const when = stale >= 48 ? `${Math.round(stale / 24)} days`
                             : `${Math.round(stale)} hours`;
    staleBox.textContent = `Nothing has been filed into memory for ${when}, `
      + `and facts are waiting. Press “File into memory now” — if that doesn't `
      + `clear it, the add-on log shows what the consolidator is hitting.`;
  }
}

function renderMemory(data) {
  const st = data.memory_state || {};
  renderMemoryProgress(st);
  if (st.merging) pollMemoryMerge();
  if (memState.editing) return; // never clobber an edit in progress
  memState.text = data.shared_memory || "";
  if (!$("#kMemView")) return;
  const has = !!memState.text.trim();
  $("#kMemView").innerHTML = has ? mdToHtml(memState.text) : "";
  $("#kMemView").classList.toggle("hidden", !has);
  $("#kMemEmpty").classList.toggle("hidden", has);
}

function setMemEditing(on) {
  memState.editing = on;
  memState.dirty = false;
  if (!$("#kMemTa")) return;
  $("#kMemTa").classList.toggle("hidden", !on);
  $("#kMemView").classList.toggle("hidden", on || !memState.text.trim());
  $("#kMemEmpty").classList.toggle("hidden", on || !!memState.text.trim());
  $("#kMemEdit").classList.toggle("hidden", on);
  $("#kMemSave").classList.toggle("hidden", !on);
  $("#kMemCancel").classList.toggle("hidden", !on);
  $("#kMemDirty").classList.add("hidden");
}

// While a pass is running, poll until it lands and say how it went.
//
// The poll asks for the flag, not the library: /api/memory/state is a
// couple of hundred bytes, where the knowledge payload it used to fetch
// every 2.5s is ~19 KB of facts and the whole memory document. The
// document is only re-read when the pass has actually finished, which is
// the one moment it can have changed.
function pollMemoryMerge() {
  clearTimeout(memState.pollTimer);
  memState.pollTimer = setTimeout(async () => {
    if (currentView !== "memory") return;
    let data;
    try {
      data = await api("api/memory/state");
      memState.pollFails = 0;
    } catch (e) {
      // Transient — a suspended webview aborts in-flight requests, and
      // giving up on the first one leaves the tab frozen on "Filing…".
      // Bounded, because a panel that is genuinely gone should stop being
      // asked every four seconds forever.
      memState.pollFails = (memState.pollFails || 0) + 1;
      if (memState.pollFails <= 10) pollMemoryMerge();
      return;
    }
    const st = data.memory_state || {};
    if (st.merging) {
      // Only a pass this panel started has an outcome we can report: the
      // daemon's own never touch memory_state, so announcing one would
      // announce whatever the last button press did, again.
      if (st.by === "you") memState.watching = true;
      renderMemoryProgress(st);
      pollMemoryMerge();
      return;
    }
    // Landed. Re-read everything once, and report the outcome exactly
    // once — reportMemoryPass keys off done_at, so a pass is never
    // announced twice however many pollers saw it finish.
    reportMemoryPass(st);
    renderKnowledge();
  }, MEM_POLL_MS);
}

// One pass, one message. The error lives on in memory_state so the tab can
// keep showing it, which is exactly why it must not be re-toasted on every
// render — a failing consolidator used to raise a toast per poll.
function reportMemoryPass(st) {
  const stamp = Number(st.done_at) || 0;
  if (!memState.watching) return;
  memState.watching = false;
  if (!stamp || stamp === memState.lastReported) return;
  memState.lastReported = stamp;
  if (st.error) toast("Could not file it: " + st.error);
  else if (memState.editing) return;
  else if (st.filed) toast(`Filed ${st.filed} thing(s) into memory`);
  else toast("Nothing was waiting — memory is up to date");
}

$("#kMemEdit")?.addEventListener("click", () => {
  $("#kMemTa").value = memState.text.trim() ? memState.text : MEM_TEMPLATE;
  setMemEditing(true);
});
$("#kMemTa")?.addEventListener("input", () => {
  memState.dirty = true;
  $("#kMemDirty").classList.remove("hidden");
});
$("#kMemCancel")?.addEventListener("click", () => {
  if (memState.dirty &&
      !window.confirm("Discard your unsaved memory edits?")) return;
  setMemEditing(false);
  renderKnowledge();
});
// Run a consolidation pass now instead of waiting for the daily one. The
// document below is rewritten by it, so unsaved manual edits have to be
// settled first — same rule as teaching it a fact.
$("#kConsolidate")?.addEventListener("click", async () => {
  if (memState.editing && memState.dirty) {
    if (!window.confirm(
      "You have unsaved manual edits to the memory document.\n\n"
      + "Filing rewrites that document and your unsaved edits would be lost. "
      + "Press Cancel to go save them first, or OK to discard them.")) return;
    setMemEditing(false);
  }
  // Started, not awaited: the pass rewrites the whole document with a
  // Claude call behind it and takes minutes. Holding the button's request
  // open for that is what made pressing it look like nothing happening —
  // the request timed out long before the pass did, and the toast said the
  // filing had failed while it was still running.
  memState.consolidating = true;
  $("#kConsolidate").disabled = true;
  $("#kConsolidate").textContent = "Filing…";
  $("#kMemMerging").classList.remove("hidden");
  try {
    const res = await api("api/memory/consolidate", { method: "POST" });
    toast(res.started
      ? "Filing into memory — this takes a few minutes."
      : "A pass is already running — this will land in the same one.");
    memState.watching = true;
    pollMemoryMerge();
  } catch (e) {
    toast("Could not start it: " + e.message);
    $("#kMemMerging").classList.add("hidden");
  } finally {
    memState.consolidating = false;
    renderKnowledge();
  }
});

$("#kMemSave")?.addEventListener("click", async () => {
  const text = $("#kMemTa").value;
  try {
    await api("api/memory", { method: "PUT", body: JSON.stringify({ text }) });
    memState.text = text;
    setMemEditing(false);
    toast("Memory saved");
    renderKnowledge();
  } catch (e) { toast(e.message); }
});


// ----------------------------------------------------------------- docs
// A small markdown subset is enough for the guide, and keeps the page a
// single self-contained file — no bundler, no CDN (the panel runs behind
// ingress with no outbound access anyway).
//
// The content is authored in docs.js and never user-supplied, but the
// renderer escapes first regardless: a docs page is exactly where a lazy
// innerHTML becomes an injection vector later.

const docsState = { section: null, query: "" };

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Inline: `code`, **bold**, [text](url). Applied AFTER escaping.
function inlineMd(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
             '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
}

function renderMarkdown(src) {
  const lines = src.replace(/\r/g, "").split("\n");
  const out = [];
  let i = 0;

  const closeList = (stack) => { while (stack.length) out.push(`</${stack.pop()}>`); };
  const listStack = [];

  while (i < lines.length) {
    const line = lines[i];

    // fenced code
    if (/^```/.test(line)) {
      closeList(listStack);
      const lang = line.slice(3).trim();
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre class="doccode"${lang ? ` data-lang="${esc(lang)}"` : ""}>`
               + `<code>${esc(buf.join("\n"))}</code></pre>`);
      continue;
    }

    // table: a header row followed by a |---| separator
    if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      closeList(listStack);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push('<div class="doctablewrap"><table class="doctable"><thead><tr>'
               + head.map((c) => `<th>${inlineMd(c)}</th>`).join("")
               + "</tr></thead><tbody>"
               + rows.map((r) => "<tr>" + r.map((c) => `<td>${inlineMd(c)}</td>`).join("") + "</tr>").join("")
               + "</tbody></table></div>");
      continue;
    }

    // blockquote
    if (/^>\s?/.test(line)) {
      closeList(listStack);
      const buf = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
      out.push(`<blockquote>${inlineMd(buf.join(" "))}</blockquote>`);
      continue;
    }

    // headings
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) {
      closeList(listStack);
      const level = h[1].length;
      out.push(`<h${level}>${inlineMd(h[2])}</h${level}>`);
      i++;
      continue;
    }

    // lists (one level of nesting is plenty for this guide)
    const li = line.match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);
    if (li) {
      const tag = /\d/.test(li[2]) ? "ol" : "ul";
      const depth = li[1].length >= 2 ? 2 : 1;
      while (listStack.length > depth) out.push(`</${listStack.pop()}>`);
      if (listStack.length < depth) { out.push(`<${tag}>`); listStack.push(tag); }
      // continuation lines belong to the item above
      let text = li[3];
      while (i + 1 < lines.length && /^\s{2,}\S/.test(lines[i + 1])
             && !/^\s*([-*]|\d+\.)\s/.test(lines[i + 1])) {
        text += " " + lines[++i].trim();
      }
      out.push(`<li>${inlineMd(text)}</li>`);
      i++;
      continue;
    }

    if (!line.trim()) { closeList(listStack); i++; continue; }

    // paragraph (join until a blank line)
    const buf = [line];
    while (i + 1 < lines.length && lines[i + 1].trim()
           && !/^(#{1,4}\s|```|>|\s*([-*]|\d+\.)\s|\s*\|)/.test(lines[i + 1])) {
      buf.push(lines[++i]);
    }
    out.push(`<p>${inlineMd(buf.join(" "))}</p>`);
    i++;
  }
  closeList(listStack);
  return out.join("\n");
}

// Search matches section titles and body text, and reports where it hit so
// a result is worth clicking rather than a bare title.
function docsSearch(query) {
  const q = query.trim().toLowerCase();
  if (!q) return null;
  const hits = [];
  (window.BRAIN_DOCS || []).forEach((sec) => {
    const inTitle = sec.title.toLowerCase().includes(q);
    const lines = sec.body.split("\n")
      .filter((l) => l.trim() && !/^(#{1,4}\s|```)/.test(l))
      .filter((l) => l.toLowerCase().includes(q));
    if (inTitle || lines.length) {
      hits.push({
        sec,
        count: lines.length,
        snippet: lines[0] ? lines[0].replace(/^[>\s*-]+/, "").slice(0, 120) : "",
      });
    }
  });
  return hits;
}

function renderDocsNav() {
  const nav = $("#docsNav");
  const hits = docsSearch(docsState.query);
  nav.innerHTML = "";

  if (hits) {
    if (!hits.length) {
      nav.appendChild(el("p", "docsempty", `No matches for “${docsState.query}”`));
      return;
    }
    hits.forEach(({ sec, count, snippet }) => {
      const b = el("button", "docslink"
        + (sec.id === docsState.section ? " active" : ""));
      b.appendChild(el("span", "docslinktitle", sec.title));
      if (snippet) b.appendChild(el("span", "docssnippet", snippet));
      if (count > 1) b.appendChild(el("span", "docscount", `${count} matches`));
      b.addEventListener("click", () => selectDocs(sec.id));
      nav.appendChild(b);
    });
    return;
  }

  // Eight named groups, each a heading over its pages. No glyph on a row:
  // the title is what a page is called, and sixty emoji in one column were
  // sixty more things to read past.
  docGroups().forEach((g) => {
    nav.appendChild(el("div", "docsgroup", g.name));
    g.sections.forEach((sec) => {
      const b = el("button", "docslink"
        + (sec.id === docsState.section ? " active" : ""));
      b.appendChild(el("span", "docslinktitle", sec.title));
      b.addEventListener("click", () => selectDocs(sec.id));
      nav.appendChild(b);
    });
  });
}

// The guide's sections, grouped as `build-docs.py` emits them (already in
// group order). A section with no group is shown under "More" rather than
// dropped: a missing heading must not be a missing page.
function docGroups() {
  const out = [];
  (window.BRAIN_DOCS || []).forEach((sec) => {
    const name = sec.group || "More";
    let g = out.find((x) => x.name === name);
    if (!g) { g = { name, sections: [] }; out.push(g); }
    g.sections.push(sec);
  });
  return out;
}

// The contents fold. Wherever the nav sits beside the page it is always open
// (its summary is not rendered there); where it stacks above the page it
// starts shut, closes again once a section is picked, and opens while a
// search is typed so the hits are what you see.
const DOCS_NARROW = "(max-width: 899.98px)";
function docsNarrow() {
  return Boolean(window.matchMedia && window.matchMedia(DOCS_NARROW).matches);
}
function setDocsFold(open) {
  const fold = $("#docsNavFold");
  if (fold) fold.open = open || !docsNarrow();
}

function selectDocs(id, opts) {
  const sections = window.BRAIN_DOCS || [];
  const sec = sections.find((s) => s.id === id) || sections[0];
  if (!sec) return;
  const cur = $("#docsNavCurrent");
  if (cur) cur.textContent = sec.title;
  if (!(opts && opts.keepFold)) setDocsFold(false);
  docsState.section = sec.id;
  $("#docsBody").innerHTML = renderMarkdown(sec.body);
  $("#docsBody").scrollTop = 0;

  // Highlight the search term in the rendered body so a hit is findable
  // on the page, not just in the sidebar.
  const q = docsState.query.trim();
  if (q) {
    const walker = document.createTreeWalker($("#docsBody"), NodeFilter.SHOW_TEXT);
    const targets = [];
    while (walker.nextNode()) {
      if (walker.currentNode.nodeValue.toLowerCase().includes(q.toLowerCase())) {
        targets.push(walker.currentNode);
      }
    }
    targets.forEach((node) => {
      const span = document.createElement("span");
      span.innerHTML = esc(node.nodeValue).replace(
        new RegExp(`(${q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi"),
        '<mark>$1</mark>');
      node.parentNode.replaceChild(span, node);
    });
    const first = $("#docsBody").querySelector("mark");
    if (first) first.scrollIntoView({ block: "center" });
  }
  renderDocsNav();
}

// The Memory tab used to carry a badge counting pending guesses, and it was
// dropped with them: what is left on that tab is a queue that drains itself
// on a timer and a document. Neither is waiting on anybody, and a badge that
// counts work nobody has to do is a badge people learn to ignore — including
// on the tab next to it, which counts work they do.

function renderDocs() {
  if (!docsState.section) selectDocs((window.BRAIN_DOCS || [{}])[0].id);
  else renderDocsNav();
}

$("#docsSearch").addEventListener("input", (ev) => {
  docsState.query = ev.target.value;
  const hits = docsSearch(docsState.query);
  setDocsFold(Boolean(docsState.query.trim()));
  // Jump straight to the best match so typing feels like it does something.
  if (hits && hits.length) selectDocs(hits[0].sec.id, { keepFold: true });
  else renderDocsNav();
});
if (window.matchMedia) {
  const mq = window.matchMedia(DOCS_NARROW);
  const onChange = () => setDocsFold(false);
  if (mq.addEventListener) mq.addEventListener("change", onChange);
}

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
    // Older panel against a newer add-on, or a transient error — treat as
    // onboarded so the dashboard is never held hostage by this call.
    obState.onboarded = true;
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
    "Everything still lands on Today. Nothing reaches your phone."));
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
  obState.poll = setInterval(refreshOnboarding, 15000);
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

// Step 0. `writable: false` on the payload is the whole reason there is a
// second screen after this one: the answers are stored and used, and the
// add-on's Configuration tab will not show them, so the lines to paste are
// handed over rather than implied.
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
    { service: "", quiet_start: null, quiet_end: null, brief: false },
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
    ? " One automation is being simulated — its week starts on Today."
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
  obState.sparse = false;
  obState.phase = "learning";
  renderOnboarding();
  await refreshOnboarding();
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
    line.appendChild(el("span", "propverb", "Skipped: protected"));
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

// ------------------------------------------------------------- activity
// What changed, and what changed it.
//
// Everything here is one fetch of Home Assistant's own logbook, mined
// server-side. Nothing is cached and nothing is stored: the window is a
// question somebody is asking now, and a cached copy of a stream is a
// second thing to keep true. Leaving the tab and coming back re-asks,
// which is also what makes "Later" mean now.
const actState = {
  end: null,        // epoch seconds; null means "up to now"
  hours: 24,
  cause: "",
  area: "",         // a room's name, or "-" for the things in none
  kind: "",         // an episodes subject: lights, doors, people…
  q: "",            // words in a device's name
  data: null,
  loading: false,
  open: "",         // "entity_id|started" of the row whose history is expanded
  why: null,
  // The one thing on this tab that spends. Kept per window rather than
  // per visit, and cleared by every window change (`refreshActivity`),
  // because a paragraph about Tuesday under Wednesday's rows is the one
  // answer worse than none.
  summary: null,
  summaryBusy: false,
  summaryError: "",
};

const CAUSE_WORDS = {
  brain: "brAIn",
  automation: "Automation",
  script: "Script",
  scene: "Scene",
  voice: "Voice",
  person: "Person",
  unattributed: "No cause recorded",
};

function actTime(ts) {
  return fmtClock(ts);
}

// A row's time with its day when that is not today (#2366): a 24-hour
// window opened at 1:50 AM holds last evening and the minutes since
// midnight, and bare clock times read them all as one day. Today's times
// stay bare; any other day is named ("yesterday 20:50", "Wed 20:50").
function actDayClock(ts) {
  const d = new Date(ts * 1000);
  if (isNaN(d.getTime())) return fmtClock(ts);
  const start = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(new Date()) - start(d)) / 86400000);
  if (diff === 0) return fmtClock(ts);
  return `${diff === 1 ? "yesterday" : WEEKDAY_WORDS[d.getDay()]} ${fmtClock(ts)}`;
}

// A moment in a row as a sentence says it: "at 20:50" today, "yesterday
// at 20:50" or "Wed at 20:50" on another day — never "at yesterday 20:50".
function actAt(ts) {
  const said = actDayClock(ts);
  const clock = fmtClock(ts);
  return said === clock ? `at ${clock}` : `${said.slice(0, said.length - clock.length).trim()} at ${clock}`;
}

// A span in a row: the start with its day when it is not today, and the
// end's own day only when it differs from the start's.
function actDaySpan(a, b) {
  const x = new Date(a * 1000);
  const y = new Date(b * 1000);
  const same = !isNaN(x.getTime()) && !isNaN(y.getTime()) && x.toDateString() === y.toDateString();
  return `${actDayClock(a)}\u2013${same ? fmtClock(b) : actDayClock(b)}`;
}

// The label between Earlier and Later says what the length select beside
// it does not. The current window is "Now" (it was "Last 24 hours", the
// select's own words again); one paged back to is named by its dates, so
// a person three presses back can tell which evening they are reading.
function actAskLabel() {
  if (actState.end) return "Ask about this window";
  const h = actState.hours || 24;
  return `Ask about the last ${h >= 48 ? `${Math.round(h / 24)} days` : `${h} hours`}`;
}

function actDayLabel(end, hours) {
  // The window that ends now says where it starts, with that day's word
  // when it is not today: "Since yesterday 01:50" names both days (#2366),
  // where "Now" under a "Yesterday" band read as yesterday's list.
  if (!end) return `Since ${actDayClock(Date.now() / 1000 - (hours || 24) * 3600)}`;
  const start = end - (hours || 24) * 3600;
  const at = (ts) => weekdayDate(ts) + " " + actTime(ts);
  return `${at(start)} \u2013 ${at(end)}`;
}

async function refreshActivity() {
  actState.loading = true;
  // The window is about to change (a day step, a cause filter), so what
  // was said about the old one no longer describes what is on screen.
  // The server caches it against the window, so coming back is free.
  actState.summary = null;
  actState.summaryError = "";
  renderActivity();
  const q = new URLSearchParams({ hours: String(actState.hours) });
  if (actState.end) q.set("end", String(Math.round(actState.end)));
  if (actState.cause) q.set("cause", actState.cause);
  if (actState.area) q.set("area", actState.area);
  if (actState.kind) q.set("kind", actState.kind);
  if (actState.q) q.set("q", actState.q);
  try {
    actState.data = await api("api/activity?" + q.toString());
  } catch (e) {
    // A window that could not be fetched is not an empty window, and the
    // difference is the whole design of this tab — so it says which.
    actState.data = { available: false, error: String(e.message || e),
                      actions: [], overrides: [], counts: {}, total: 0 };
  }
  actState.loading = false;
  renderActivity();
}

// The cause picker, counted under the room, kind and words in force
// (`cause_facets`, from the server). A cause this selection holds nothing
// of is left out, because picking it could only ever empty the list; the
// one somebody picked stays, so a selection that no longer holds it still
// shows what is selected. An older server sends only the window's raw
// change counts, which are read as presence without a number.
function renderActFilters(data) {
  const sel = $("#actCause");
  if (!sel) return;
  const facets = Array.isArray(data.cause_facets) ? data.cause_facets : null;
  const counts = {};
  if (facets) facets.forEach((c) => { counts[c.id] = c.count; });
  else Object.entries(data.counts || {}).forEach(([k, n]) => { if (n) counts[k] = null; });
  sel.textContent = "";
  const all = el("option", null, "Any cause");
  all.value = "";
  sel.appendChild(all);
  Object.keys(CAUSE_WORDS)
    .filter((k) => k in counts || actState.cause === k)
    .forEach((k) => {
      const n = counts[k];
      const opt = el("option", null, CAUSE_WORDS[k] + (Number.isFinite(n) ? ` (${n})` : ""));
      opt.value = k;
      sel.appendChild(opt);
    });
  sel.value = actState.cause;
}

// The room picker and the kind pills, off the window's own facets, which the
// server counts under every OTHER filter — so a picker never offers only
// what is already on screen, and a pill the room holds nothing of is not
// offered at all. A room or kind somebody picked stays listed when the
// selection no longer holds it.
function renderActNarrow(data) {
  const sel = $("#actArea");
  if (sel) {
    const areas = data.areas || [];
    sel.textContent = "";
    const all = el("option", null, "Any room");
    all.value = "";
    sel.appendChild(all);
    areas.forEach((a) => {
      const opt = el("option", null, `${a.label} (${a.count})`);
      opt.value = a.id;
      sel.appendChild(opt);
    });
    if (actState.area && !areas.some((a) => a.id === actState.area)) {
      const opt = el("option", null, actState.area === "-" ? "No room" : actState.area);
      opt.value = actState.area;
      sel.appendChild(opt);
    }
    sel.value = actState.area;
  }
  const host = $("#actKinds");
  if (host) {
    host.textContent = "";
    const kinds = (data.kinds || []).slice();
    if (actState.kind && !kinds.some((k) => k.id === actState.kind)) {
      kinds.push({ id: actState.kind, label: actKindLabel(actState.kind), count: 0 });
    }
    host.hidden = kinds.length < 2 && !actState.kind;
    const total = (data.kinds || []).reduce((a, k) => a + k.count, 0);
    const all = [{ id: "", label: "Everything", count: total }].concat(kinds);
    // On a phone the same choice is one select: nine pills wrapped to five
    // rows, and with the filters above them the first screen of the tab
    // held no events at all.
    const pick = el("select", "sel actkindsel");
    pick.setAttribute("aria-label", "What kind of thing");
    all.forEach((k) => {
      const opt = el("option", null, `${k.label} (${k.count})`);
      opt.value = k.id;
      pick.appendChild(opt);
    });
    pick.value = actState.kind || "";
    pick.addEventListener("change", () => {
      actState.kind = pick.value;
      actState.open = "";
      refreshActivity();
    });
    host.appendChild(pick);
    all.forEach((k) => {
      const on = actState.kind === k.id;
      const b = el("button", "pill" + (on ? " active" : ""));
      b.type = "button";
      b.appendChild(el("span", null, k.label));
      b.appendChild(el("span", "pillcount", String(k.count)));
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.addEventListener("click", () => {
        // Pressing the pill that is on turns it off: a pill is a toggle.
        actState.kind = on && k.id ? "" : k.id;
        actState.open = "";
        refreshActivity();
      });
      host.appendChild(b);
    });
  }
  renderActActive(data);
}

// The kind's own word, remembered off the last payload that named it.
const ACT_KIND_NAMES = {};
function actKindLabel(id) {
  return ACT_KIND_NAMES[id] || id;
}

// What is in force, as tags that take themselves off, and Clear all once
// there is more than one — Knowledge's arrangement, so the two tabs filter
// the same way.
function renderActActive(data) {
  (data.kinds || []).forEach((k) => { ACT_KIND_NAMES[k.id] = k.label; });
  const box = $("#actActive");
  if (!box) return;
  box.textContent = "";
  const parts = [];
  if (actState.q) parts.push(["Words", `“${actState.q}”`, () => {
    actState.q = ""; const i = $("#actSearch"); if (i) i.value = "";
  }]);
  if (actState.area) parts.push(["Room", actState.area === "-" ? "No room" : actState.area,
    () => { actState.area = ""; }]);
  if (actState.kind) parts.push(["Kind", actKindLabel(actState.kind), () => { actState.kind = ""; }]);
  if (actState.cause) parts.push(["Caused by", CAUSE_WORDS[actState.cause] || actState.cause,
    () => { actState.cause = ""; }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); actState.open = ""; refreshActivity(); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const all = el("button", "btn-tertiary", "Clear all");
    all.type = "button";
    all.addEventListener("click", clearActFilters);
    box.appendChild(all);
  }
  syncActFilterBtn();
}

// The one Filter press over the room, cause and kind pickers (#1462): it
// says how many of them are in force, and opens or closes their box.
function syncActFilterBtn() {
  const btn = $("#actFilterBtn");
  if (!btn) return;
  const n = [actState.area, actState.kind, actState.cause].filter(Boolean).length;
  const open = !$("#actFilterBox").hidden;
  btn.textContent = n ? `Filter (${n})` : "Filter";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
}
$("#actFilterBtn")?.addEventListener("click", () => {
  const box = $("#actFilterBox");
  box.hidden = !box.hidden;
  syncActFilterBtn();
});

function clearActFilters() {
  actState.q = ""; actState.area = ""; actState.kind = ""; actState.cause = "";
  actState.open = "";
  const i = $("#actSearch"); if (i) i.value = "";
  refreshActivity();
}

// How long an episode covered, in the units a person would say it in.
function epFor(secs) {
  const s = Math.max(0, Math.round(secs || 0));
  if (s < 60) return s + " s";
  const m = Math.round(s / 60);
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  const rest = m % 60;
  return rest ? `${h}h ${rest}m` : `${h}h`;
}

// What one row of this section is ABOUT. The three sentences are three
// different claims about the same shape of record and the SERVER decides
// which (`episodes.SUBJECTS[].reads`), because a renderer guessing would be
// a fourth answer: a momentary motion sensor's "span" is an artefact of
// when it last happened to fire, and reading it as a duration is how a
// hall sensor comes out as "on for 83 minutes".
function epWhen(ep, reads) {
  const at = actDayClock(ep.started);
  // A restart is said by when Home Assistant was back: "restarted at 9:04".
  if (ep.kind === "restart" && ep.last === "started") return actAt(ep.ended);
  // A device that did the same short thing again and again is one row
  // over the stretch it kept doing it (`episodes._fold_repeats`).
  if (ep.kind === "repeat") return actDaySpan(ep.started, ep.ended);
  if (reads === "moment") {
    return ep.open ? `since ${at}` : actAt(ep.started);
  }
  if (reads === "count") {
    const span = ep.count > 1 ? ` · ${actDaySpan(ep.started, ep.ended)}` : ` · ${at}`;
    return `${ep.count}×${span}`;
  }
  if (ep.open) return `since ${at} · ${epFor(ep.duration_s)} so far`;
  if (ep.duration_s < 60) return at;
  return `${actDaySpan(ep.started, ep.ended)} · ${epFor(ep.duration_s)}`;
}

// The state, in as few words as it takes. A single-change episode is one
// word; a run is where it started and where it ended.
function epStates(ep) {
  // A restart's own states ("stopped → started") say what its name does;
  // what is worth a line is what it took down with it, folded into it on
  // the server (`episodes._fold_dropouts`).
  if (ep.kind === "restart") {
    const n = ep.devices || 0;
    const off = ep.offline || 0;
    return n ? `${n} device${n === 1 ? "" : "s"} went unavailable`
      + (off ? ` · ${off} still offline` : " and came back") : "";
  }
  // A lock's routine cycles and a safety sensor that kept going back to
  // normal fold into one row (`episodes._mark_safety`, #1566): "locked and
  // unlocked N times", "reported a problem N times · all cleared".
  if (ep.kind === "repeat" && String(ep.entity_id || "").startsWith("lock.")) {
    return `locked and unlocked ${ep.times} times`;
  }
  if (ep.kind === "repeat") {
    return `${ep.said_first || ep.first} ${ep.times} times`
      + (ep.cleared ? " · all cleared" : "");
  }
  const off = ep.kind === "mass" && ep.first && ep.offline
    ? ` · ${ep.offline} still offline` : "";
  // A classed sensor's on/off in its class's words (`episodes.said_words`):
  // "reported a problem", never "on".
  const first = ep.said_first || ep.first;
  const last = ep.said_last || ep.last;
  if (!last || last === first) return (first || "") + off;
  return `${first} → ${last}${off}`;
}

// Empty for a row nothing claims. That was "No cause recorded" on every
// such row — 14,249 of 15,098 on a real house — which is one fact said
// fourteen thousand times; the foot says it once instead. A row nothing
// caused that began around a restart says so, because that IS its cause.
function epCause(ep) {
  if (!ep.cause || ep.cause === "unattributed") {
    return ep.near_restart ? "Around the Home Assistant restart" : "";
  }
  return (CAUSE_WORDS[ep.cause] || ep.cause) + (ep.by_name ? ": " + ep.by_name : "");
}

// What the house says now, where it disagrees with the logbook. The
// server ends an entity's newest row in its live state (`episodes._fold_live`,
// #1991), so a row says that in its own states, like every other; only a
// row a fold left behind still carries `live`, said as a word.
function epNote(ep) {
  if (ep.live) return `now ${String(ep.live).replace(/_/g, " ")}`;
  return "";
}

function epKey(ep) {
  return (ep.entity_id || ep.kind || "") + "|" + Math.round(ep.started);
}

// When the house was empty — the one thing on this tab that Home Assistant
// holds every fact for and has never said. A quiet time marker at the head
// of the list, one per day it names ("Today: the house was empty from 10:05
// to 12:18."), not a box beside the line about now: under "Sam and Alex
// are home" a boxed "the house was empty" read as a contradiction, when it
// is a when. One sentence, about the house (#1121).
function renderAwayBand(host, away) {
  if (!away || !away.length) return;
  const days = [];
  away.slice(0, 6).forEach((s) => {
    const day = actDayWord(s.start);
    const last = days[days.length - 1];
    if (last && last.day === day) last.spans.push(s);
    else days.push({ day, spans: [s] });
  });
  days.forEach((d) => {
    const line = el("div", "actaway");
    line.appendChild(el("b", "actawayday", d.day));
    line.appendChild(el("span", null, awaySentence(d.spans)));
    host.appendChild(line);
  });
}

// "Today", "Yesterday", or the day's date: what a marker in a list says.
function actDayWord(ts) {
  const day = new Date(ts * 1000);
  const today = new Date();
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diff = Math.round((start(today) - start(day)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return weekdayDate(ts);
}

function awaySentence(spans) {
  const done = spans.filter((s) => !s.ongoing)
    .map((s) => `from ${clockSpan(s.start, s.end, " to ")}`);
  const now = spans.find((s) => s.ongoing);
  const list = (xs) => xs.length < 2 ? xs.join("")
    : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
  // A sentence of its own beside the day's label, so it starts with a
  // capital (#1991): "Today  The house was empty from 10:05 to 12:18."
  if (!done.length) return now ? `The house has been empty since ${actTime(now.start)}.` : "";
  return `The house was empty ${list(done)}`
    + (now ? `, and has been again since ${actTime(now.start)}.` : ".");
}

// The paragraph, and the press that buys it. Rendered as three states,
// because "nobody has asked" and "it could not answer" are different
// things and only one of them is worth pressing again.
function renderSummary(host) {
  const sum = actState.summary;
  if (sum && sum.text) {
    const box = el("div", "actsum");
    box.appendChild(el("p", null, sum.text));
    const foot = el("div", "actsumfoot");
    // With the time it was read up to, so a paragraph that says what was
    // still going on is not read as now an hour later (#2440).
    const upto = sum.end ? ` up to ${actDayClock(sum.end)}` : "";
    foot.appendChild(el("span", null, sum.cached
      ? `brAIn read this window${upto}, earlier` : `brAIn read this window${upto}`));
    const again = el("button", "btn tiny ghost", "Ask again");
    tip(again, "Spends one Claude run on this window. The rest of this tab "
      + "costs nothing and never has.");
    again.addEventListener("click", () => askActivitySummary(true));
    foot.appendChild(again);
    box.appendChild(foot);
    host.appendChild(box);
    return;
  }
  const row = el("div", "actask");
  // Named for what it asks about: the window on screen (#1462).
  const btn = el("button", "btn small",
    actState.summaryBusy ? "Reading the day…" : actAskLabel());
  btn.disabled = !!actState.summaryBusy;
  tip(btn, "What does this add up to? One Claude run over what is on "
    + "this screen; everything else here is read from the logbook.");
  btn.addEventListener("click", () => askActivitySummary(false));
  row.appendChild(btn);
  if (actState.summaryError) {
    row.appendChild(el("span", "actaskerr", actState.summaryError));
  }
  host.appendChild(row);
}

async function askActivitySummary(again) {
  if (actState.summaryBusy) return;
  actState.summaryBusy = true;
  actState.summaryError = "";
  if (again) actState.summary = null;
  renderActivity();
  const q = new URLSearchParams({ hours: String(actState.hours) });
  if (actState.end) q.set("end", String(Math.round(actState.end)));
  try {
    const data = await api("api/activity/summary?" + q.toString(),
                           { method: "POST" });
    actState.summary = { text: data.summary || "", cached: !!data.cached,
                         run_id: data.run_id || "", end: Number(data.end) || 0 };
  } catch (e) {
    actState.summaryError = e.message || String(e);
  }
  actState.summaryBusy = false;
  renderActivity();
}


// How old the situation's frame may be and still be read as now: the
// server rebuilds it every three minutes (`situation.REFRESH_S`).
const ACT_NOW_LIVE_S = 6 * 60;

// The top line of What happened: the situation reading, in its own words.
// One read per visit, the same `/api/situation` the Resident keeps current.
async function refreshActNow() {
  let d = null;
  try { d = await api("api/situation"); } catch (_err) { d = null; }
  const node = $("#actNow");
  if (!node) return;
  node.textContent = "";
  // The headline and the line under it describe the same moment (#1303).
  // An earlier sentence under a heading about now read as a contradiction
  // ("Someone's home" over "The house is empty"), so a stale sentence is
  // not shown: what stands out now is said from the frame instead.
  let said = "";
  if (d && d.sentence && !d.sentence_stale) {
    const names = d.names || {};
    said = prettyText(String(d.sentence).replace(/\b[a-z_]+\.[a-z0-9_]+\b/g,
      (id) => names[id] || id));
  } else if (d) {
    said = actStandsOut(d);
  }
  // The mode alone is a bold heading over nothing: without a line under
  // it there is nothing to show.
  if (!said) { node.hidden = true; return; }
  node.appendChild(el("b", "actnowmode", actHeadline(d)));
  // Said with its time when the read it rests on is not live (#2440): the
  // frame is rebuilt every few minutes, so one older than that is a
  // picture of the house then, not now.
  const at = Number(d && d.frame_at) || 0;
  if (at && Date.now() / 1000 - at > ACT_NOW_LIVE_S) said += ` (as of ${fmtClock(at)})`;
  node.appendChild(el("span", "actnowsaid", said));
  node.hidden = false;
}

function actList(xs) {
  return xs.length < 2 ? xs.join("")
    : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

// Who is home, from the person entities the reading was built on; a mode
// that says more than who (asleep, waking, guests, empty) is said as itself.
function actHeadline(d) {
  const mode = HOUSE_MODE_WORDS[d.house_mode] ? d.house_mode : "unknown";
  if (["away", "asleep", "waking", "guests"].includes(mode)) return HOUSE_MODE_WORDS[mode];
  const pres = (d.frame && d.frame.presence) || {};
  const home = (pres.available ? pres.people || [] : [])
    .filter((p) => p && p.home === true).map((p) => String(p.name || "").trim())
    .filter(Boolean);
  if (home.length > 3) return `${home.length} people are home`;
  if (home.length) return `${actList(home)} ${home.length === 1 ? "is" : "are"} home`;
  return HOUSE_MODE_WORDS[mode];
}

// What stands out now when there is no current sentence: the rooms in use
// and the machines running, by name, with no reading beside them.
function actStandsOut(d) {
  const parts = [];
  const rooms = (d.rooms_in_use || []).map(String).filter(Boolean).slice(0, 4);
  if (rooms.length) parts.push(`${actList(rooms)} in use`);
  const running = ((d.frame && d.frame.appliances) || [])
    .map((a) => String((a && a.name) || "").trim()).filter(Boolean).slice(0, 3);
  // "The dryer is running": a machine said as the house says it.
  if (running.length) {
    parts.push(`${actList(running)} ${running.length === 1 ? "is" : "are"} running`);
  }
  return parts.join(" · ");
}

function renderActivity() {
  const list = $("#actList");
  if (!list) return;
  const data = actState.data;
  $("#actRange").textContent = actDayLabel(actState.end, actState.hours);
  // "Later" is meaningless on the window that already ends now.
  $("#actNext").disabled = !actState.end;
  const head = $("#actSummary");
  if (head) head.textContent = "";

  if (actState.loading && !data) {
    list.innerHTML = `<div class="actempty">Reading the logbook&hellip;</div>`;
    return;
  }
  if (!data) { list.innerHTML = ""; return; }

  if (!data.available) {
    renderActFilters({});
    renderActActive({});
    // Filters over a tab that cannot read anything are controls with nothing
    // to choose, so they go until the logbook answers.
    document.querySelectorAll("#actArea, #actCause, #actFilterBtn").forEach((n) => { n.hidden = true; });
    $("#actFilterBox").hidden = true;
    list.innerHTML = `<div class="actempty">Home Assistant's logbook could not be `
      + `read, so this tab cannot show what happened. Check that the Logbook is `
      + `turned on in Home Assistant (it should appear in its sidebar).</div>`;
    return;
  }

  document.querySelectorAll("#actArea, #actCause, #actFilterBtn").forEach((n) => { n.hidden = false; });
  renderActFilters(data);
  renderActNarrow(data);
  const sections = data.sections || [];
  if (head && sections.length) renderSummary(head);

  if (!sections.length && (actState.area || actState.kind || actState.q || actState.cause)) {
    list.innerHTML = `<div class="actempty">Nothing matches in this window. `
      + `Try a longer window, or <button type="button" class="btn-tertiary actclear">`
      + `clear the filters</button>.</div>`;
    const btn = list.querySelector(".actclear");
    if (btn) btn.addEventListener("click", clearActFilters);
    return;
  }
  if (!sections.length) {
    list.innerHTML = `<div class="actempty">Nothing happened in this window.`
      + (data.dropped
         ? ` ${data.dropped.toLocaleString()} sensor readings did arrive — `
           + `a reading is not something that happened, so they are not listed.`
         : "")
      + `</div>`;
    return;
  }

  const frag = document.createDocumentFragment();
  renderAwayBand(frag, data.away);
  sections.forEach((sec) => frag.appendChild(actSection(sec)));
  // What this list is NOT showing, said out loud. A view that silently
  // drops nine tenths of its input is the one it replaced.
  const foot = el("div", "actfoot");
  const shown = `${data.episodes} thing${data.episodes === 1 ? "" : "s"} `
    + `happened, across ${data.changes.toLocaleString()} changes`;
  foot.textContent = data.dropped
    ? `${shown}. ${data.dropped.toLocaleString()} sensor readings are not `
      + `listed — a reading is not something that happened.`
    : `${shown}.`;
  // Once, here, rather than on every row it is true of.
  const orphans = (data.counts || {}).unattributed || 0;
  if (orphans) {
    foot.textContent += ` ${orphans.toLocaleString()} of the changes have no `
      + `recorded cause: a wall switch and a device's own integration reach `
      + `Home Assistant the same way, so a row with nothing beside it is one `
      + `the logbook could not attribute.`;
  }
  frag.appendChild(foot);
  list.innerHTML = "";
  list.appendChild(frag);
}

function actSection(sec) {
  const box = el("section", "actsec");
  box.dataset.section = sec.id;
  const h = el("div", "actsechead");
  h.appendChild(el("h3", null, sec.label));
  h.appendChild(el("span", "actseccount", sec.total > sec.episodes.length
    ? `${sec.episodes.length} of ${sec.total}`
    : String(sec.total)));
  box.appendChild(h);
  sec.episodes.forEach((ep) => {
    const key = epKey(ep);
    const row = document.createElement("button");
    row.className = "actrow";
    row.dataset.cause = ep.cause;
    row.dataset.key = key;
    row.dataset.entity = ep.entity_id || "";
    if (ep.kind) row.dataset.kind = ep.kind;
    if (ep.problem) row.dataset.problem = "1";
    if (ep.cleared) row.dataset.cleared = "1";
    const cause = epCause(ep);
    const note = epNote(ep);
    // A safety problem is said in words on its row, apart from the routine
    // ones, never by colour alone (#1566). A classed sensor's own words
    // already say it ("reported low battery", "found water"), so the flag
    // is for a row whose state alone does not (a siren "on"); both read
    // "<device> — Safety problem — reported a problem" (#1822).
    row.innerHTML = `<span class="what"><b>${esc(ep.called || ep.name)}</b>`
      + (ep.problem && !ep.said_first ? '<span class="actflag">Safety problem</span>' : "")
      + `<span class="st">${esc(epStates(ep))}</span></span>`
      + `<span class="when">${esc(epWhen(ep, sec.reads))}</span>`
      + (cause ? `<span class="cause">${esc(cause)}</span>` : "")
      + (note ? `<span class="actnote">${esc(note)}</span>` : "")
      + (ep.undid
         ? `<span class="actundid">a person undid ${esc(ep.undid)}</span>` : "");
    // A restart names no entity, so there is no history to open under it —
    // only the devices it took down, when it took any.
    const folded = ep.kind === "mass" || ep.kind === "together"
      || (ep.kind === "restart" && (ep.entities || []).length);
    if (!ep.entity_id && !folded) row.disabled = true;
    box.appendChild(row);
    if (actState.open === key) {
      const why = el("div", "actwhy");
      why.innerHTML = folded ? actMassHtml(ep) : actWhyHtml(ep);
      box.appendChild(why);
    }
  });
  return box;
}

// A collapsed burst opens onto the entities it collapsed — already in the
// payload, so nothing is fetched. The server lists the ones still offline
// first (`offline` of them), so they are read before the ones that returned.
function actMassHtml(ep) {
  // Covers one cause moved at once (`episodes._fold_together`): which ones,
  // by name, and what moved them.
  if (ep.kind === "together") {
    const names = ep.names || ep.entities || [];
    const cause = epCause(ep);
    return `<div>${esc(String(names.length))} moved together`
      + (cause ? ` (${esc(cause)})` : "") + `:</div>`
      + names.map((n) => `<div>${esc(n)}</div>`).join("");
  }
  const ids = ep.entities || [];
  const more = (ep.devices || ids.length) - ids.length;
  const off = Math.min(ep.offline || 0, ids.length);
  const list = (part) => part.map((id) => `<div><code>${esc(id)}</code></div>`).join("");
  const lead = ep.kind === "restart"
    ? `${esc(String(ep.devices || ids.length))} entities went unavailable `
      + `while Home Assistant restarted`
      + (off ? "." : ", and came back with it:")
    : `${esc(String(ep.devices || ids.length))} entities changed `
      + `together, with nothing recorded as the cause — an integration `
      + `reloading or reconnecting does this` + (off ? "." : ":");
  const body = off
    ? `<div>Still offline:</div>${list(ids.slice(0, off))}`
      + (ids.length > off ? `<div>Came back:</div>${list(ids.slice(off))}` : "")
    : list(ids);
  return `<div>${lead}</div>` + body
    + (more > 0 ? `<div>and ${esc(String(more))} more</div>` : "");
}

function actWhyHtml(ep) {
  const why = actState.why;
  if (!why || why.entity_id !== ep.entity_id) return "Reading&hellip;";
  if (!why.changes.length) {
    return `Nothing else changed <code>${esc(ep.entity_id)}</code> in this window.`;
  }
  return `<div>Everything that changed <code>${esc(ep.entity_id)}</code> `
    + `in this window, newest first:</div>`
    + why.changes.map((c) => {
      // Escaped as one string rather than assembled from escaped parts:
      // `CAUSE_WORDS[c.cause] || c.cause` falls through to whatever the
      // server called an unknown cause, and that fallback was the one
      // piece of this row reaching innerHTML unescaped — which the
      // sibling renderer above does not do, and the difference between
      // two renderers of the same thing is exactly how that happens.
      const cause = c.cause === "unattributed"
        ? CAUSE_WORDS.unattributed
        : `${CAUSE_WORDS[c.cause] || c.cause}${c.by_name ? " · " + c.by_name : ""}`;
      return `<div><span class="t">${esc(actDayClock(c.ts))}</span> &rarr; `
        + `${esc(c.state)} &mdash; ${esc(cause)}</div>`;
    }).join("");
}

async function actOpenRow(key, entityId) {
  if (actState.open === key) { actState.open = ""; actState.why = null;
                               renderActivity(); return; }
  actState.open = key;
  actState.why = null;
  renderActivity();
  // A collapsed burst carries its own list; there is no one entity to ask.
  if (!entityId) return;
  const q = new URLSearchParams({ hours: String(actState.hours) });
  if (actState.end) q.set("end", String(Math.round(actState.end)));
  try {
    const data = await api(
      `api/activity/entity/${encodeURIComponent(entityId)}?` + q.toString());
    actState.why = data;
  } catch (e) {
    actState.why = { entity_id: entityId, changes: [] };
  }
  // The row may have gone (a filter press, a day step) while this was in
  // flight; renderActivity draws whatever is open now, which may be nothing.
  if (actState.open === key) renderActivity();
}

$("#actArea")?.addEventListener("change", (ev) => {
  actState.area = ev.currentTarget.value;
  actState.open = "";
  refreshActivity();
});
$("#actHours")?.addEventListener("change", (ev) => {
  actState.hours = Number(ev.currentTarget.value) || 24;
  actState.open = "";
  refreshActivity();
});
(function wireActSearch() {
  const input = $("#actSearch");
  if (!input) return;
  let timer = 0;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      actState.q = input.value.trim();
      actState.open = "";
      refreshActivity();
    }, 300);
  });
})();

$("#actCause")?.addEventListener("change", (ev) => {
  actState.cause = ev.currentTarget.value;
  actState.open = "";
  refreshActivity();
});

// Delegated: every row in this list is rebuilt on each render.
document.addEventListener("click", (ev) => {
  const row = ev.target.closest && ev.target.closest(".actrow");
  if (!row) return;
  actOpenRow(row.dataset.key, row.dataset.entity);
});

$("#actPrev").addEventListener("click", () => {
  actState.end = (actState.end || Date.now() / 1000) - actState.hours * 3600;
  actState.open = "";
  refreshActivity();
});
$("#actNext").addEventListener("click", () => {
  if (!actState.end) return;
  const next = actState.end + actState.hours * 3600;
  // Stepping forward past now lands on the live window, which is what
  // "Later" means at the end of the list rather than a window ending in
  // the future with nothing in it.
  actState.end = next >= Date.now() / 1000 - 60 ? null : next;
  actState.open = "";
  refreshActivity();
});

// ---------------------------------------------------------------- views
// Insights / Ask / Memory, and the Guide behind ⚙. The Memory pane reuses the
// knowledge dialog's markup verbatim — it is relocated out of the modal at
// startup rather than duplicated, so every id (and every handler bound to
// one) keeps working untouched. The insight cards are the pane the panel
// lands on.
let currentView = "insights";
// The groups that navigate on the segmented control under the bar, and the
// panes in each, in the order the control shows them.
const SEG_GROUPS = {
  insights: ["insights", "findings", "notes", "archive"],
  memory: ["memory", "people", "activity", "housebook"],
};

// Which of the three tabs a pane lives under: a tab is a group. Read off the
// markup rather than written down twice — `data-group` on each sub-tab is
// the one place the grouping is spelled.
function groupOf(name) {
  const sub = document.querySelector(`.subtab[data-view="${name}"]`);
  if (sub) return sub.dataset.group;
  for (const [g, views] of Object.entries(SEG_GROUPS)) {
    if (views.includes(name)) return g;
  }
  return "insights";
}
// The pane each group was last on, so pressing Ask after Memory brings the
// chat back rather than the group's opening pane; pressing the group you
// are already in goes to that opening pane.
const groupLast = {};

function syncTabs(name) {
  const group = groupOf(name);
  groupLast[group] = name;
  document.querySelectorAll(".viewtab").forEach((b) => {
    const on = b.dataset.group === group;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
  let shown = 0;
  document.querySelectorAll(".subtab").forEach((b) => {
    const mine = b.dataset.group === group && !b.classList.contains("gone");
    b.hidden = !mine;
    if (mine) shown++;
    b.classList.toggle("active", b.dataset.view === name);
    b.setAttribute("aria-selected", b.dataset.view === name ? "true" : "false");
  });
  // A strip with one button is a label, not navigation — and the two
  // groups with more than one pane navigate on their own segmented control.
  const strip = $("#subtabs");
  const show = shown >= 2 && !SEG_GROUPS[group];
  strip.hidden = !show;
  document.body.classList.toggle("has-subtabs", show);
}

// A strip of sections wider than the pane scrolls inside its pill: the
// side that has more fades, and the section you are on is scrolled into
// view (`reveal`). Nothing is cut in the middle of a name.
function syncSegFade(reveal) {
  const box = document.querySelector("#segNav .segbtns");
  if (!box) return;
  if (reveal) {
    const on = box.querySelector(".segbtn.active");
    if (on && box.scrollWidth > box.clientWidth + 1) {
      const b = box.getBoundingClientRect();
      const r = on.getBoundingClientRect();
      if (r.left < b.left || r.right > b.right) box.scrollLeft += r.left - b.left - 24;
    }
  }
  const over = box.scrollWidth - box.clientWidth;
  box.classList.toggle("more-l", over > 1 && box.scrollLeft > 1);
  box.classList.toggle("more-r", over > 1 && box.scrollLeft < over - 1);
}
document.querySelector("#segNav .segbtns")?.addEventListener("scroll", () => syncSegFade(false),
  { passive: true });
window.addEventListener("resize", () => syncSegFade(false));

// The segmented control over the tab you are on. Shown on a group's panes
// and nowhere else — and not over the sign-in or first-run screens, which
// are not a place to navigate from.
function syncSegNav(name = currentView) {
  const seg = $("#segNav");
  if (!seg) return;
  const group = groupOf(name);
  const views = SEG_GROUPS[group];
  const gated = name === "findings" && $("#todaySetup") && !$("#todaySetup").hidden;
  const on = !!views && !gated;
  seg.hidden = !on;
  seg.dataset.group = group;
  document.body.classList.toggle("house-view", on && group === "memory");
  document.body.classList.toggle("seg-view", on);
  if (!on) return;
  const sel = $("#segNavSel");
  if (sel) sel.textContent = "";
  seg.querySelectorAll(".segbtn").forEach((b) => {
    const inGroup = b.dataset.group === group;
    const gone = b.classList.contains("gone");
    b.hidden = !inGroup || gone;
    const mine = b.dataset.view === name;
    b.classList.toggle("active", mine);
    b.setAttribute("aria-selected", mine ? "true" : "false");
    if (inGroup && !gone && sel) {
      // The label only: the count beside "Needs you" is not part of its name.
      const opt = el("option", null, (b.childNodes[0] || b).textContent.trim());
      opt.value = b.dataset.view;
      sel.appendChild(opt);
    }
  });
  if (sel) sel.value = name;
  syncSegFade(true);
}
// ---------------------------------------------------------------- notes
// What brAIn has to say at length (#1902; `notes_store.py`): the weekly
// report and any other note, newest first, each body drawn by the page's
// own markdown renderer (everything escaped first). A phone is only told
// that a note is here, and its tap opens this pane (`?open=notes`). The
// Notes segment counts the notes that arrived since the pane was last
// opened; those are open and marked New, the older ones folded to their
// title and day. It is a running list (#2240): the weekly report and every
// note a conversation leaves (`brain note`, `POST /api/notes`) are kept
// side by side, and the heading counts them all.
const notesState = { notes: null, unread: 0, seen: 0, error: "", shownSeen: null, at: 0 };
const NOTES_POLL_MS = 60000;

async function refreshNotes() {
  notesState.at = Date.now();
  try {
    const d = await api("api/notes");
    notesState.notes = Array.isArray(d.notes) ? d.notes : [];
    notesState.unread = Number(d.unread) || 0;
    notesState.seen = Number(d.seen) || 0;
    notesState.error = "";
  } catch (e) {
    notesState.error = e.message;
  }
  if (currentView === "notes") {
    // Opened: what was new stays marked New while the pane is up, and the
    // count goes.
    if (notesState.shownSeen === null) notesState.shownSeen = notesState.seen;
    if (notesState.unread) {
      notesState.unread = 0;
      api("api/notes/seen", { method: "POST" }).catch(() => {});
    }
    renderNotes();
  }
  syncNotesCount();
  refreshBacklog();
}

function syncNotesCount() {
  const seg = $("#segNotesCount");
  const n = notesState.unread;
  if (seg) { seg.textContent = n ? String(n) : ""; seg.hidden = !n; syncSegFade(false); }
}

function renderNotes() {
  const list = $("#notesList");
  if (!list) return;
  list.textContent = "";
  const notes = notesState.notes;
  const count = $("#notesCount");
  if (count) {
    count.textContent = notes && notes.length ? String(notes.length) : "";
    count.hidden = !(notes && notes.length);
  }
  if (notes === null) {
    list.appendChild(el("p", "archhint", notesState.error
      ? `The notes could not be read: ${notesState.error}` : "Reading the notes…"));
    return;
  }
  if (!notes.length) {
    const empty = el("div", "emptystate");
    empty.appendChild(el("p", null, "No notes yet. brAIn leaves one when it has "
      + "something longer to say, like the weekly report, and keeps every one here."));
    list.appendChild(empty);
    return;
  }
  const seen = notesState.shownSeen === null ? notesState.seen : notesState.shownSeen;
  notes.forEach((n, i) => {
    const fresh = Number(n.at) > seen;
    const item = document.createElement("details");
    item.className = "note";
    item.open = i === 0 || fresh;
    const head = el("summary", "notehead");
    head.appendChild(el("span", "notetitle", n.title));
    // Which kind of note it is rides on the date line, so a list of
    // years of them reads at a glance: the weekly report says so.
    const when = el("span", "notewhen", (n.kind === "weekly" ? "Weekly report · " : "")
      + `${dateAt(n.at)}, ${clockAt(n.at)}`);
    if (fresh) when.prepend(el("b", "notenew", "New"));
    head.appendChild(when);
    const body = document.createElement("article");
    body.className = "notebody docsbody";
    body.innerHTML = renderMarkdown(String(n.body || ""));
    item.append(head, body);
    list.appendChild(item);
  });
}

// brAIn's own list (#1903; `backlog.py`, `/api/backlog`): what it works
// next, one item a night while the house is quiet; what only the household
// can pick up (a chat request left unfinished, found from the conversation's
// shape); and what the nightly step did lately, each change undone from
// History › Changes. Drawn above the notes because the weekly note lists
// what shipped from it.
const backlogState = { data: null, error: "" };

async function refreshBacklog() {
  try {
    backlogState.data = await api("api/backlog");
    backlogState.error = "";
  } catch (e) {
    backlogState.error = e.message;
  }
  if (currentView === "notes") renderBacklog();
}

const BACKLOG_DONE = {
  applied: "Done on its own",
  offered: "Offered to you",
  refused: "Left for you",
  failed: "Could not finish",
};

function backlogRow(title, lines, acts, cls) {
  const li = el("li", "backlogrow" + (cls ? " " + cls : ""));
  li.appendChild(el("div", "backlogwhat", title));
  lines.filter(Boolean).forEach((line) => {
    const p = el("p", "backlogline");
    if (Array.isArray(line)) {
      p.appendChild(el("b", null, line[0]));
      p.appendChild(document.createTextNode(" " + line[1]));
    } else {
      p.textContent = line;
    }
    li.appendChild(p);
  });
  if (acts.length) {
    const box = el("div", "backlogacts");
    acts.forEach((a) => box.appendChild(a));
    li.appendChild(box);
  }
  return li;
}

function backlogPress(label, cls, fn) {
  const btn = el("button", "btn small" + (cls ? " " + cls : ""), label);
  btn.type = "button";
  btn.addEventListener("click", () => fn(btn));
  return btn;
}

function renderBacklog() {
  const box = $("#backlogBox");
  if (!box) return;
  const d = backlogState.data;
  box.hidden = !d;
  if (!d) return;
  const name = d.name || "brAIn";
  $("#backlogTitle").textContent = `${name}'s own list`;
  const sub = !d.on
    ? `The Learning loop is off in ⚙ › Features, so ${name} keeps this list but works none of it.`
    : d.acts
      ? `${name} works the top item one night at a time while the house is quiet, and every change can be undone from History.`
      : `${name} works the top item one night at a time. “Let ${name} act without asking” is off, so each one is offered to you rather than done.`;
  $("#backlogSub").textContent = d.when && d.on ? `${sub} Not tonight yet: ${d.when}.` : sub;
  const list = $("#backlogList");
  list.textContent = "";
  const items = d.items || [];
  if (!items.length) {
    list.appendChild(el("li", "backlogrow backlogline", "Nothing on it right now. Habits, routines and anything left unfinished in the chat land here."));
  }
  items.forEach((it) => {
    const acts = [];
    const lines = [];
    if (it.kind === "chat") {
      lines.push(["Left unfinished in the chat.", it.why]);
      acts.push(backlogPress("Pick up in Ask", "primary", () => {
        switchView("terminal");
        resumeConversation({ id: it.session_id });
      }));
      acts.push(backlogPress("Drop it", "ghost", async (btn) => {
        btn.disabled = true;
        try {
          backlogState.data = await api("api/backlog/drop", {
            method: "POST", body: JSON.stringify({ id: it.id }) });
          renderBacklog();
        } catch (e) { toast(e.message); btn.disabled = false; }
      }));
    } else {
      lines.push(it.id === d.next ? ["Next.", it.why] : it.why);
      if (!it.workable && it.needs) lines.push(it.needs);
      acts.push(backlogPress("See it", "ghost", () => switchView("findings")));
    }
    list.appendChild(backlogRow(it.title, lines, acts, it.id === d.next ? "next" : ""));
  });
  const done = d.done || [];
  const doneBox = $("#backlogDoneBox");
  doneBox.hidden = !done.length;
  const dlist = $("#backlogDone");
  dlist.textContent = "";
  done.forEach((r) => {
    const acts = r.outcome === "applied"
      ? [backlogPress("Undo in History", "ghost", () => {
        todayState.histFilter = "changes";
        todayState.histPicked = true;
        switchView("archive");
      })] : [];
    dlist.appendChild(backlogRow(r.title, [
      [BACKLOG_DONE[r.outcome] || "Done", `${dateAt(r.at)}, ${clockAt(r.at)}.`],
      // The reason is a clause in code ("a house rule says …"); a line
      // on its own reads as a sentence.
      r.outcome === "applied" || !r.reason ? ""
        : r.reason.charAt(0).toUpperCase() + r.reason.slice(1).replace(/\.?$/, "."),
    ], acts));
  });
}

function switchView(name) {
  // Home is the Morph dashboard, drawn by brAIn's shell over this page.
  // Outside the shell (this page opened on its own) the press opens the
  // shell, where the dashboard is.
  if (name === "home" && !SHELL) {
    try { window.top.location.assign(shellUrl()); } catch (e) { /* a frame we may not navigate */ }
    return;
  }
  // The To-do, Proposals and Upkeep panes are Needs you's now: a deep link, a
  // toast or an older caller that names either lands on the one screen
  // holding both.
  if (name === "todo" || name === "proposals" || name === "upkeep") name = "findings";
  // Ideas are a row on Insights now, so a link to the old pane lands there.
  if (name === "ideas") name = "insights";
  // History was a drawer on Today; it is a pane of its own now.
  if (name === "history") name = "archive";
  if (name === currentView) return;
  landingOpen = false;
  if (currentView === "memory" && memState.editing && memState.dirty &&
      !window.confirm("Discard your unsaved memory edits?")) return;
  if (currentView === "memory" && memState.editing) setMemEditing(false);

  if (currentView === "settings" && name !== "settings") settingsEntered(false);
  currentView = name;
  if (SHELL) {
    document.documentElement.classList.toggle("shell-home", name === "home");
    shellViewChanged(name);
    syncShellEdit();
    shellPost({ show: name === "home" ? "home" : "panel" });
    shellRaiseCheck();
  }
  if (name === "settings") settingsEntered(true);
  // The terminal takes the viewport, so the page behind it stops scrolling
  // — two scrollers stacked is why a swipe sometimes moved the wrong one.
  document.body.classList.toggle("term-open", name === "terminal");
  syncTabs(name);
  syncSegNav(name);
  syncSearchBtn();
  document.querySelectorAll(".view").forEach((v) =>
    v.classList.toggle("active", v.id === "view" + name[0].toUpperCase() + name.slice(1)));

  if (name === "findings") {
    // Draw what we have, then again once every list the screen reads has
    // landed: the queue, the findings under it, the suggestions, To Do
    // and the two cards no store owns.
    renderFindings();
    refreshToday().then(renderFindings);
  }
  if (name === "terminal") {
    if (chatState.session === "classic") {
      // Lazy: don't start a shell session for someone who never opens the tab.
      loadTerminalFrame();
      refreshChatRail();
    } else {
      chatConnect();
      restoreChatFinding();
      // A phone opens Ask on the list of your chats, never straight into
      // whichever transcript was last on screen.
      askShow("list");
    }
  } else {
    // Leaving the tab: the chat stream goes — an open SSE for a tab nobody
    // is looking at holds a connection and a subscriber for nothing.
    chatDisconnect();
  }
  // Same shape: draw what we have, then again once the fetch lands, so
  // opening the tab is never a blank frame. And pick the poll back up if
  // a pass started before you navigated away — a run outlives the page.
  // Knowledge carries the deep review and the suggested reports, folded at
  // its top, so both are read when it is opened, from what we have and
  // again once they land.
  if (name === "memory") {
    renderKnowledge();
    renderIdeas();
    refreshIdeas().then(() => {
      renderIdeas();
      if (ideasState.running) ideasWatch();
    });
    refreshDeepReview();
  }
  if (name === "archive") {
    renderHistory();
    refreshHistory().then(renderHistory);
  }
  if (name === "housebook") {
    renderUpBook();
    api("api/house_book").catch((e) => ({ fetch_error: e.message }))
      .then((book) => {
        upState.book = book;
        renderUpBook();
        if (book && book.running) upWatch("book", "api/house_book");
      });
  }
  if (name === "people") loadPeople();
  if (name === "docs") renderDocs();
  if (name === "notes") { notesState.shownSeen = null; renderNotes(); refreshNotes(); }
  // Re-fetched on every entry rather than kept: the window ends "now", and
  // a timeline showing the state of the house when you last looked is the
  // one thing a timeline may not do.
  if (name === "activity") {
    actState.end = null; actState.open = ""; refreshActivity(); refreshActNow();
  }
}

document.querySelectorAll(".viewtab").forEach((b) =>
  b.addEventListener("click", () => {
    const group = b.dataset.group;
    const again = groupOf(currentView) === group;
    let target = again ? b.dataset.view : (groupLast[group] || b.dataset.view);
    // A pane switched off (Insights with `enable_insights: false`) hands
    // the press to the first pane of the group that is still there.
    const sub = document.querySelector(`.subtab[data-view="${target}"]`);
    if (sub && sub.classList.contains("gone")) {
      const first = document.querySelector(
        `.subtab[data-group="${group}"]:not(.gone)`);
      if (first) target = first.dataset.view;
    }
    switchView(target);
  }));
document.querySelectorAll(".subtab").forEach((b) =>
  b.addEventListener("click", () => switchView(b.dataset.view)));
document.querySelectorAll("#segNav .segbtn").forEach((b) =>
  b.addEventListener("click", () => switchView(b.dataset.view)));
$("#segNavSel")?.addEventListener("change", (ev) =>
  switchView(ev.currentTarget.value));
syncTabs(currentView);
syncSegNav(currentView);
// A link to one pane (`?open=notes`: the push about a new note, through
// the shell or this page on its own) opens on it, once the whole page has
// been read (a pane switch reaches state declared further down).
if (new URLSearchParams(location.search).get("open") === "notes") setTimeout(() => switchView("notes"), 0);

// Add one by hand. Nothing here is required beyond the sentence: a to-do
// list that made you pick a severity before it would take a note is a form,
// and the whole point of this one is that it takes what brAIn cannot see.
$("#ideasRun").addEventListener("click", (ev) => ideasRun(ev.currentTarget));

$("#todoAdd").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("#todoText");
  const text = input.value.trim();
  if (!text) return;
  const btn = ev.currentTarget.querySelector("button");
  btn.disabled = true;
  try {
    takeTodo(await api("api/todo", {
      method: "POST", body: JSON.stringify({ text }),
    }));
    input.value = "";
    // Whichever filter was showing, what you just added is on the open
    // list — landing on "Done" after adding something would read as the
    // add having failed.
    state.todoFilter = "open";
    renderTodo();
  } catch (err) {
    toast(err.message || "could not add that");
  } finally {
    btn.disabled = false;
  }
});

$("#kAddForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("#kAddInput").value.trim();
  if (!text) return;
  // adding a fact has Claude REWRITE the memory file — unsaved manual edits
  // in the editor below would be overwritten, so make the user choose first
  if (memState.editing && memState.dirty) {
    if (!window.confirm(
      "You have unsaved manual edits to the home memory file below.\n\n"
      + "Adding this fact makes Claude rewrite that file, and your unsaved "
      + "edits would be lost. Press Cancel to go save them first, or OK to "
      + "discard them and continue.")) return;
    setMemEditing(false);
  }
  try {
    const res = await api("api/knowledge/fact", {
      method: "POST", body: JSON.stringify({ text }) });
    $("#kAddInput").value = "";
    toast(res.added ? "Learned — brAIn will remember that" : "Already known");
    if (res.merging && $("#kMemMerging")) {
      $("#kMemMerging").classList.remove("hidden");
      pollMemoryMerge();
    }
    renderKnowledge();
  } catch (e) { toast(e.message); }
});
// Relocate the knowledge dialog's body wherever a `#memoryHost` is mounted
// and retire the dialog shell. House no longer mounts one (the memory
// document is ⚙'s), so with neither present this does nothing.
(function adoptMemoryPane() {
  const modal = $("#kModal");
  const host = $("#memoryHost");
  if (!modal || !host) return;
  const body = modal.querySelector(".edit-body");
  if (body) host.appendChild(body);
  modal.remove();
})();

// The terminal is sized as "the viewport minus the bar", and the phone bar
// is two rows that become three if a trouble chip joins the usage pill. So
// the height is measured rather than assumed: --bar-h is the CSS fallback
// for each layout, and this keeps it exact at whatever the bar actually is.
function syncBarHeight() {
  const bar = document.querySelector(".topbar");
  if (!bar) return;
  const root = document.documentElement;
  // Measure against the STYLESHEET's value for this layout, never against
  // the one we last wrote. `.topbar`'s height *is* --bar-h, so an inline
  // override on <html> feeds the previous measurement back into the thing
  // being measured: a bar measured while it was not drawn would be pinned
  // to height 0 by our own inline value when it came back, render clipped,
  // and the next measurement would latch the clipped height for good.
  root.style.removeProperty("--bar-h");
  const h = Math.round(bar.getBoundingClientRect().height);
  // A bar not drawn (the page not laid out yet) measures 0: never write
  // that, it would outlive the moment that produced it.
  if (h > 0) root.style.setProperty("--bar-h", h + "px");
}

(function trackBarHeight() {
  const bar = document.querySelector(".topbar");
  if (!bar || typeof ResizeObserver === "undefined") return;
  // The border box: the shell's top inset is the bar's padding, so a
  // change of it (`--shell-inset` arriving after the first measure) leaves
  // the content box as it was, and a content-box observer kept the old
  // height — Ask's message box sat that much above the foot (#876).
  new ResizeObserver(() => { syncBarHeight(); shellBars(); }).observe(bar, { box: "border-box" });
  const tabs = document.querySelector(".viewtabs");
  if (tabs) new ResizeObserver(shellBars).observe(tabs);
})();

// ---------------------------------------------------------- brAIn's shell
//
// Since 4.0 this page is usually inside brAIn's shell, the integration's
// custom panel (custom_components/brain/morph/frontend/shell.js), opened
// with `?shell=1`. The shell draws the Morph dashboard — the Home tab —
// over this page and between its bars, so this top bar is the one header.
// The two talk by postMessage, `{type: "brain-shell"}`, with each other
// only: this page tells the shell the bars' heights, which tab is in front,
// when a popover or a dialog needs to come over the dashboard (`raise`),
// and when ☰ is pressed; the shell tells this page whether the dashboard is
// on, whether it is a phone, and what somebody asked to open from Morph.

// `SHELL` and `shellState` are declared at the top of the file, because
// a view switch can happen before this point is reached.

function shellPost(body) {
  if (!SHELL) return;
  try { window.parent.postMessage({ type: "brain-shell", ...body }, location.origin); }
  catch (e) { /* the shell is going away */ }
}

// Where the shell lives, for a Home press from this page on its own.
function shellUrl() {
  const f = (state.status && state.status.features) || {};
  return f.shell_url || "/brain";
}

// `slide`: the header's slide as it starts; the shell is told when, on the
// clock both pages share, so Home's slide starts that far in.
function shellBars(slide) {
  if (!SHELL) return;
  const bar = document.querySelector(".topbar");
  const tabs = document.querySelector(".viewtabs");
  // With the tab row slid away the header is its first row (the name, the
  // clock, ⚙), and Home takes the rest.
  const full = bar ? Math.round(bar.getBoundingClientRect().height) : 0;
  const top = shellBar.hidden ? Math.max(0, full - shellBar.cut) : full;
  // On a phone the tabs are a bar fixed along the bottom; the dashboard
  // ends above it.
  const fixed = tabs && getComputedStyle(tabs).position === "fixed";
  const bottom = fixed ? Math.round(tabs.getBoundingClientRect().height) : 0;
  const at = slide && typeof slide.startTime === "number" ? performance.timeOrigin + slide.startTime : 0;
  shellPost({ bars: { top, bottom, hidden: shellBar.hidden, ...(at ? { at } : {}) } });
}

// A popover or a dialog opened while Home is in front has to come over the
// dashboard; the page behind it is see-through (`html.shell-home`).
function shellRaiseCheck() {
  if (!SHELL) return;
  const pop = $("#chipPop");
  const open = currentView === "home" && !!(
    (pop && !pop.classList.contains("hidden"))
    || document.querySelector(".modal.open"));
  if (open === shellState.raised) return;
  shellState.raised = open;
  document.documentElement.classList.toggle("shell-raised", open);
  shellPost({ raise: open });
}

// Morph's Done and YAML in the one header, on the dashboard's tab while it
// is being edited. At rest the header carries no Edit: Morph draws a quiet
// ✎ Edit on its own first line, under the header.
function syncShellEdit() {
  const edit = $("#shellEdit");
  const yaml = $("#shellYaml");
  if (!edit || !yaml) return;
  const h = shellState.home || {};
  const on = SHELL && currentView === "home" && !!h.edit && !!h.editing;
  edit.hidden = !on;
  yaml.hidden = !on;
  yaml.textContent = h.yaml ? "Hide YAML" : "YAML";
}

// The Home tab: there while the dashboard is switched on. Inside the shell
// the shell says so; on its own, this page reads it off the status poll.
function syncHomeTab() {
  const tab = $("#homeTab");
  if (!tab) return;
  const f = (state.status && state.status.features) || {};
  const on = SHELL ? shellState.morph : !!(f.morph && f.shell);
  if (tab.hidden !== !on) { tab.hidden = !on; renderAboutCards(); }
  const nav = $("#setNavDashboard");
  if (nav) nav.hidden = !f.morph;
  const persOff = $("#persOff");
  if (persOff && typeof f.personality === "boolean") persOff.hidden = f.personality;
  if (typeof f.morph === "boolean") setSummary("setSumFeatures", featSummary(f));
  if (!on && currentView === "home") switchView("insights");
  applyName();
  applyHeader();
}

// ---- the header's tabs, named and drawn the way the house chose ---------
// The owner: "I don't like the home menu button. I think that should be the
// dashboard name by default — you can call it Morph UI — but that should be
// adjustable including the icons." Every tab's name and icon is a setting
// of the dashboard's (⚙ › Dashboard › Header tabs), kept by Morph's service
// so every device of the house agrees, and read here when the page opens.
const TAB_ICONS = {
  dashboard: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z",
  home: "M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.5 1.1 1.3 1.1 2.2h5c0-.9.4-1.7 1.1-2.2A6 6 0 0 0 12 3z",
  chat: "M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-5 4v-4H5.5A1.5 1.5 0 0 1 4 14.5zM8 8.5h8M8 12h5",
  brain: "M12 5.5a3 3 0 0 0-5.7-1.3A2.8 2.8 0 0 0 4 9.4a3 3 0 0 0 .4 4.8A2.9 2.9 0 0 0 7 19a3 3 0 0 0 5-1.2zM12 5.5a3 3 0 0 1 5.7-1.3A2.8 2.8 0 0 1 20 9.4a3 3 0 0 1-.4 4.8A2.9 2.9 0 0 1 17 19a3 3 0 0 1-5-1.2z",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
  chart: "M4 20h16M7 16v-5M12 16V6M17 16v-8",
  book: "M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5zM5 19.5A1.5 1.5 0 0 0 6.5 21H19",
};
const TAB_ICON_WORDS = { dashboard: "Dashboard", home: "House", bulb: "Light bulb",
  chat: "Speech bubble", brain: "Brain", sparkle: "Sparkle", chart: "Chart", book: "Book" };
const TAB_DEFAULTS = { home: ["Morph UI", "dashboard"], insights: ["Insights", "bulb"],
  ask: ["Ask", "chat"], memory: ["Memory", "brain"] };
let headerTabs = {};

function tabWords(tab) {
  const own = headerTabs[tab] || {};
  const [label, icon] = TAB_DEFAULTS[tab] || ["", "dashboard"];
  return { label: own.label || label, icon: TAB_ICONS[own.icon] ? own.icon : icon };
}

function applyHeaderTabs(tabs) {
  if (tabs && typeof tabs === "object" && !Array.isArray(tabs)) headerTabs = tabs;
  document.querySelectorAll(".viewtab[data-tab]").forEach((b) => {
    const w = tabWords(b.dataset.tab);
    const label = b.querySelector(".tablabel");
    if (label) label.textContent = w.label;
    const path = b.querySelector("svg.ico path");
    if (path) path.setAttribute("d", TAB_ICONS[w.icon]);
  });
  renderAboutCards();
}

async function loadHeaderTabs() {
  try {
    const st = await api("api/morph/state");
    applyHeaderTabs(((st && st.settings) || {}).header_tabs || {});
  } catch (e) {
    applyHeaderTabs(null);
  }
}
setTimeout(loadHeaderTabs, 0);

// ---- the theme switch (#2120) ---------------------------------------------
// The owner: "a theme selection slider in the header like websites have
// (auto, dark, light) that sets the theme for the page I'm on and HA".
// The one theme control: ⚙ › Dashboard keeps only Morph's shade for dark.
// A press sets Home Assistant's dark mode for this browser — through the
// shell inside it (`setMode` in shell.js fires the frontend's own
// `settheme`), else on Home Assistant's root element when this page is
// framed by it, else in the stored setting itself — and the page follows.
const themeSw = { mode: storedThemeMode(), pin: "", pressedAt: 0 };

function paintThemeSwitch() {
  const box = $("#themeSwitch");
  if (!box) return;
  box.style.setProperty("--ts-i", String(Math.max(0, THEME_MODES.indexOf(themeSw.mode))));
  box.querySelectorAll(".tsopt").forEach((b) => {
    const on = b.dataset.mode === themeSw.mode;
    b.setAttribute("aria-checked", on ? "true" : "false");
    b.tabIndex = on ? 0 : -1;
  });
}

// The page's colours cross-fade while the theme changes (`html.theming`).
let themeFadeT = 0;
function themeFade() {
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.documentElement.classList.add("theming");
  clearTimeout(themeFadeT);
  themeFadeT = setTimeout(() => document.documentElement.classList.remove("theming"), 700);
}

// What the shell says the choice is: Home Assistant's, or a Morph theme
// saved before the switch existed. A press wins over a report that left
// before Home Assistant had taken it.
function takeShellThemeMode(mode, pin) {
  if (!THEME_MODES.includes(mode)) return;
  themeSw.pin = pin === "dark" || pin === "light" || pin === "medium" ? pin : "";
  if (mode !== themeSw.mode && Date.now() - themeSw.pressedAt < 1500) return;
  themeSw.mode = mode;
  paintThemeSwitch();
}

function tellHomeAssistantTheme(mode) {
  const dark = mode === "dark" ? true : mode === "light" ? false : undefined;
  let root = null;
  try { root = window.top !== window ? window.top.document.querySelector("home-assistant") : null; } catch (e) { /* another origin */ }
  if (root) {
    root.dispatchEvent(new CustomEvent("settheme", { bubbles: true, composed: true, detail: { dark } }));
    return;
  }
  try {
    const sel = JSON.parse(localStorage.getItem("selectedTheme") || "null") || {};
    if (dark === undefined) delete sel.dark; else sel.dark = dark;
    localStorage.setItem("selectedTheme", JSON.stringify(sel));
  } catch (e) { /* storage refused: this page still changed */ }
}

function setThemeMode(mode) {
  if (!THEME_MODES.includes(mode)) return;
  themeFade();
  themeSw.mode = mode;
  themeSw.pressedAt = Date.now();
  paintThemeSwitch();
  if (SHELL) {
    shellPost({ theme: mode });
    // A Morph theme saved before the switch held every device whatever
    // this said; the switch is the one control now, so it lets go.
    // A medium pin keeps its Medium as the dark shade (#2121).
    if (themeSw.pin) {
      const patch = { theme: "auto" };
      if (themeSw.pin === "medium") patch.dark_shade = "medium";
      themeSw.pin = "";
      dashRequest("settings", { patch });
    }
  } else {
    const was = document.documentElement.dataset.scheme;
    applyScheme(mode);
    tellHomeAssistantTheme(mode);
    // The cards carry the page's light or dark (`cardDoc`): a new one
    // redraws them.
    if (was !== document.documentElement.dataset.scheme) render();
  }
}

const themeCompact = () => window.matchMedia && matchMedia("(max-width: 1199.98px)").matches;
function openThemeSwitch(on) {
  const box = $("#themeSwitch");
  if (!box) return;
  box.classList.toggle("open", on);
}

(() => {
  const box = $("#themeSwitch");
  if (!box) return;
  paintThemeSwitch();
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest(".tsopt");
    if (!b) return;
    // Below 1200px the folded pill opens first; a keyboard's press (no
    // pointer, `detail` 0) chooses at once.
    if (themeCompact() && !box.classList.contains("open") && ev.detail !== 0) {
      openThemeSwitch(true);
      return;
    }
    setThemeMode(b.dataset.mode);
    if (themeCompact()) setTimeout(() => openThemeSwitch(false), 450);
  });
  box.addEventListener("keydown", (ev) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
    if (ev.key === "Escape") { openThemeSwitch(false); return; }
    if (!step) return;
    ev.preventDefault();
    const next = THEME_MODES[(THEME_MODES.indexOf(themeSw.mode) + step + THEME_MODES.length) % THEME_MODES.length];
    setThemeMode(next);
    const b = box.querySelector(`.tsopt[data-mode="${next}"]`);
    if (b) b.focus();
  });
  document.addEventListener("pointerdown", (ev) => {
    if (box.classList.contains("open") && !box.contains(ev.target)) openThemeSwitch(false);
  }, true);
  // Another tab, or Home Assistant's Profile, changed it.
  window.addEventListener("storage", (ev) => {
    if (ev.key !== "selectedTheme" || SHELL) return;
    themeSw.mode = storedThemeMode();
    applyScheme(themeSw.mode);
    paintThemeSwitch();
  });
})();

// ---- the clock beside ⚙ ---------------------------------------------------
// The owner: "I think a clock should be visible all the time." The time, in the
// 12- or 24-hour preference Home Assistant holds for this person when it
// holds one (the shell sends it as `state.clock`), else the browser's, with
// AM/PM when it is 12-hour and the date ("Fri, Oct 30") beside it, stacked
// over the time on a phone (style.css).
function shellClockParts(now, clock) {
  const time = clockText(now, clock);
  const date = weekdayDate(now.getTime() / 1000);
  return { date, time };
}

function syncShellClock() {
  const c = $("#shellClock");
  if (!c) return;
  c.hidden = !SHELL;
  if (!SHELL) return;
  const now = new Date();
  const { date, time } = shellClockParts(now, shellState.clock);
  const d = c.querySelector(".shdate");
  const t = c.querySelector(".shtime");
  if (d && d.textContent !== date) d.textContent = date;
  if (t && t.textContent !== time) t.textContent = time;
  c.setAttribute("datetime", `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}T${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`);
}

// ---- the header on a phone, and a tab row that gets out of the way ------
// The owner: the header "clashes with the Dynamic Island", "I don't like
// those menu buttons up there all the time; maybe collapsible and goes away
// when you're not at the top", and then "the collapsing menu was supposed
// to be just for the home insights ask memory buttons". So inside the
// shell on a phone: the header's first row sits just below the safe-area
// strip (style.css, `--safe-top`; never in it, full screen or not) and
// always stays — the name, the clock, ⚙;
// the tabs are the second row, and scrolling down slides only that row
// away while scrolling up or reaching the top brings it back
// (`shellScrolled`), for this page's scroll and for Morph's on Home, which
// the shell passes in. A wider screen has one row and nothing to slide.
// Insights' and Memory's sections are a row of segments at the top of the
// pane, and the search is an icon (`syncSearchBtn`).

// The top safe area as this page draws it (`--safe-top`), in pixels.
function shellInset() {
  const probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;pointer-events:none;height:var(--safe-top,0px)";
  document.body.appendChild(probe);
  const h = probe.getBoundingClientRect().height;
  probe.remove();
  return Math.round(h);
}

// Two rows: a phone inside the shell, where the tabs are the second row.
function shellTwoRows() {
  return SHELL && window.matchMedia("(max-width: 639.98px)").matches;
}

// How far the header slides to leave its first row: everything under the
// foot of ⚙ (or the name), read before it moves.
function shellRowCut() {
  const bar = document.querySelector(".topbar");
  const gear = $("#settingsBtn");
  if (!bar) return 0;
  const top = bar.getBoundingClientRect().top;
  const row1 = [gear, document.querySelector(".topbar .brandlink")]
    .filter((n) => n && n.getClientRects().length)
    .reduce((m, n) => Math.max(m, n.getBoundingClientRect().bottom - top), 0);
  // Never above the safe-area strip's foot: the first row is below it.
  const keep = Math.max(row1 + 2, shellInset());
  return Math.max(0, Math.round(bar.getBoundingClientRect().height - keep));
}

function setBarHidden(hidden) {
  if (!SHELL || hidden === shellBar.hidden) return;
  if (hidden) {
    shellBar.cut = shellRowCut();
    document.documentElement.style.setProperty("--bar-cut", shellBar.cut + "px");
  }
  shellBar.hidden = hidden;
  // The slide moves the pane under the finger (on Home, Morph grows or
  // shrinks by the tab row), and the scroll that causes is not a direction:
  // until the slide (0.22 s) is over, a position only becomes the new
  // starting point (`shellScrolled`), or the row fed itself in and out.
  shellBar.calm = performance.now() + 450;
  document.documentElement.classList.toggle("bar-hidden", hidden);
  // Home slides with the header, so the shell hears of it only once the
  // header's slide has really started (#1900). The browser starts that
  // slide a frame or two after the class changes; told at once, Home led
  // the header by up to 18px through the slide, under it going up and
  // short of it coming back.
  const bar = document.querySelector(".topbar");
  const slide = bar && typeof bar.getAnimations === "function"
    ? bar.getAnimations().find((a) => a.transitionProperty === "transform") : null;
  if (slide && slide.ready) slide.ready.then(() => shellBars(slide), () => shellBars());
  else shellBars();
}

// A scroll position, from this page or from Morph's: down past the header
// hides it, up shows it, and near the top it is always there. A few pixels
// either way are a thumb resting, not a direction. Near the bottom (`max`,
// how far the pane can scroll) a move up is not a direction either: the
// bounce at the end of a scroll comes back up by itself, and on Home the
// pane grows by the tab row as it hides, so the furthest it can scroll
// shrinks by as much and the position is pulled up with it — each read as
// "scrolling up" brought the row back, which shrank the pane again: the
// tab row flickered at the bottom of the dashboard.
const BAR_SLACK = 8;
// `hold`: Morph's section rail is moving the page (#1847). The header stays
// as it is until the scrub is over, and the position only becomes the new
// starting point, so the rail and the page under the finger hold still.
function shellScrolled(y, max, hold) {
  if (!SHELL) return;
  if (!shellTwoRows()) { setBarHidden(false); return; }
  if (hold) { shellBar.y = y; return; }
  const bar = document.querySelector(".topbar");
  const full = bar ? bar.getBoundingClientRect().height : 0;
  if (shellBar.y === null) { shellBar.y = y; return; }
  if (y > full && performance.now() < shellBar.calm) { shellBar.y = y; return; }
  const dy = y - shellBar.y;
  const busy = document.documentElement.classList.contains("searching")
    || (bar && bar.contains(document.activeElement) && document.activeElement.tagName === "INPUT");
  const band = (shellBar.cut || full) + BAR_SLACK * 2;
  const atEnd = typeof max === "number" && max > full && y >= max - band;
  if (y <= full) setBarHidden(false);
  else if (dy > BAR_SLACK && !busy) setBarHidden(true);
  else if (dy < -BAR_SLACK && !atEnd) setBarHidden(false);
  if (Math.abs(dy) > BAR_SLACK || y <= full) shellBar.y = y;
}

// A new pane starts with the header shown, and the scroll it reads starts
// over (Morph's own scroll is passed in on Home).
function shellViewChanged(name) {
  shellBar.y = name === "home" ? null : window.scrollY;
  if (name !== "insights") setSearchOpen(false);
  setBarHidden(false);
}

// Insights' search behind an icon: shown while the pane offers a search,
// opening the field at the top of the pane; pressed again it closes the
// field and the words in it go with it, so nothing is filtered unseen.
function syncSearchBtn() {
  const btn = $("#searchBtn");
  const search = $("#reportSearch");
  if (!btn || !search) return;
  const on = SHELL && currentView === "insights" && !search.hidden;
  btn.hidden = !on;
  if (!on) setSearchOpen(false);
}
function setSearchOpen(open) {
  const root = document.documentElement;
  const was = root.classList.contains("searching");
  root.classList.toggle("searching", !!open);
  const btn = $("#searchBtn");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  const search = $("#reportSearch");
  if (open && search) {
    window.scrollTo(0, 0);
    setBarHidden(false);
    search.focus();
  } else if (!open && was && search && search.value) {
    search.value = "";
    state.query = "";
    render();
  }
}

if (SHELL) {
  document.documentElement.classList.add("in-shell");
  window.addEventListener("scroll", () => {
    if (currentView !== "home") {
      const se = document.scrollingElement || document.documentElement;
      shellScrolled(window.scrollY, se.scrollHeight - window.innerHeight);
    }
  }, { passive: true });
  // A drag that starts on the header is never a scroll: there is nothing in
  // it to scroll, and passed on it moved Home Assistant's window around
  // this page (the owner: "dragging brAIn's header scrolls the outer window
  // and cuts content off"). `touch-action: none` says the same in CSS.
  document.querySelector(".topbar").addEventListener("touchmove", (ev) => {
    if (ev.cancelable) ev.preventDefault();
  }, { passive: false });
  $("#searchBtn").addEventListener("click", () =>
    setSearchOpen(!document.documentElement.classList.contains("searching")));
  $("#reportSearch")?.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { setSearchOpen(false); $("#searchBtn").focus(); }
  });
  // Turning a phone into a wider screen leaves one row: nothing slid away.
  window.matchMedia("(max-width: 639.98px)").addEventListener?.("change", () => setBarHidden(false));
  setInterval(shellRaiseCheck, 250);
  syncShellClock();
  setInterval(syncShellClock, 10000);
  $("#shellMenu").addEventListener("click", () => shellPost({ menu: true }));
  $("#shellEdit").addEventListener("click", () => shellPost({ home: "edit" }));
  $("#shellYaml").addEventListener("click", () => shellPost({ home: "yaml-toggle" }));
  window.addEventListener("message", (ev) => {
    if (ev.source !== window.parent || ev.origin !== location.origin) return;
    const d = ev.data;
    if (!d || d.type !== "brain-shell") return;
    if (typeof d.scroll === "number") {
      if (currentView === "home") shellScrolled(d.scroll, typeof d.max === "number" ? d.max : undefined, d.hold === true);
      return;
    }
    if (d.state) {
      // The part of the safe area over the panel, as Home Assistant's page
      // has it, which a framed page is not promised (`--shell-inset`; once
      // said, style.css takes it over this frame's own env()).
      if (typeof d.state.inset === "number") {
        document.documentElement.style.setProperty("--shell-inset", Math.max(0, Math.round(d.state.inset)) + "px");
      }
      // And the bottom one, the home indicator's strip under Ask's message
      // boxes (`--shell-inset-bottom`, style.css's `--safe-bottom`, #876).
      if (typeof d.state.insetBottom === "number") {
        document.documentElement.style.setProperty("--shell-inset-bottom", Math.max(0, Math.round(d.state.insetBottom)) + "px");
      }
      shellState.morph = !!d.state.morph;
      shellState.narrow = !!d.state.narrow;
      shellState.home = d.state.home || {};
      shellState.clock = d.state.clock === 12 || d.state.clock === 24 ? d.state.clock : 0;
      const themeWas = document.documentElement.dataset.theme;
      applyShellTheme(d.state.theme);
      takeShellThemeMode(d.state.mode, d.state.pin);
      // The cards are drawn in the shell's theme: a new one redraws them.
      if (themeWas && themeWas !== document.documentElement.dataset.theme) render();
      syncShellClock();
      $("#shellMenu").hidden = !shellState.narrow;
      syncHomeTab();
      syncShellEdit();
      if (d.state.view === "home" && shellState.morph && currentView !== "home") switchView("home");
      if (d.state.view === "panel" && currentView === "home") switchView("insights");
      shellBars();
    }
    if (d.open && typeof d.open.view === "string") {
      if (d.open.view === "settings") {
        openSettings().then(() => { if (d.open.sec) showSettingsSection(d.open.sec); }).catch(() => {});
      } else {
        switchView(d.open.view);
      }
    }
  });
  window.addEventListener("load", () => { shellPost({ ready: true }); shellBars(); });
  shellPost({ ready: true });
}

// With Personality on, the page calls brAIn by the household's name: the
// wordmark gives way to the name, the title says it, and every "brAIn" in
// the page's words (never in a box being typed in, <code> or <pre>) is the
// name as it is drawn. The product's name in exactly that spelling;
// `brain` in lower case is a command or a path and is never touched.
// `pageName` is declared at the top of the file, beside `SHELL`.

function applyName() {
  const f = (state.status && state.status.features) || {};
  const name = f.personality && f.name ? String(f.name) : "brAIn";
  if (name === pageName) return;
  pageName = name;
  document.documentElement.classList.toggle("named", name !== "brAIn");
  const nameEl = $("#brandName");
  if (nameEl) nameEl.textContent = name === "brAIn" ? "" : name;
  document.title = name;
  speakAll(document.body);
}

// The top bar's mark (⚙ › Personality › Header): the wordmark, the
// assistant's name, or the house's own text and/or picture. Unset means what
// the page always did: the name while Personality is on, else the logo. This
// changes the mark only; how the page refers to brAIn is `applyName`'s.
function headerMark() {
  const st = state.status || {};
  const f = st.features || {};
  const h = st.header || {};
  const named = !!(f.personality && f.name);
  let mode = h.brand || (named ? "name" : "logo");
  if (mode === "name" && !named) mode = "logo";
  const text = String(h.text || "").trim();
  if (mode === "custom") {
    if (h.image && text) return { cls: "hb-both", text, image: h.image };
    if (h.image) return { cls: "hb-img", text: "", image: h.image };
    if (text) return { cls: "hb-text", text, image: null };
    mode = named && !h.brand ? "name" : "logo";
  }
  if (mode === "name") return { cls: "hb-text", text: f.name, image: null, isName: true };
  return { cls: "hb-logo", text: "", image: null };
}

function applyHeader() {
  const m = headerMark();
  const root = document.documentElement;
  for (const c of ["hb-logo", "hb-text", "hb-img", "hb-both"]) root.classList.toggle(c, c === m.cls);
  const nameEl = $("#brandName");
  if (nameEl && m.text) nameEl.textContent = m.text;
  else if (nameEl && !root.classList.contains("named")) nameEl.textContent = "";
  const img = $("#brandImg");
  if (img) {
    if (m.image) { if (img.getAttribute("src") !== m.image) img.setAttribute("src", m.image); } else img.removeAttribute("src");
    img.hidden = !m.image;
  }
}

const SPEAK_SKIP = new Set(["TEXTAREA", "INPUT", "CODE", "PRE", "SCRIPT", "STYLE", "SELECT"]);
const SPEAK_ATTRS = ["placeholder", "aria-label", "title", "data-tip", "alt"];

// The word as a word, as `personality.speak` has it (`\bbrAIn\b`): "brAIns"
// is not the name.
const BRAIN_WORD = /\bbrAIn\b/g;
// What each text and attribute said before the page spoke it, and what it
// wrote: a new name is said over brAIn's own words from what they were, so a
// member of the household who shares the old name keeps theirs.
const SPOKEN = new WeakMap();

function speakText(s) {
  return s.replace(BRAIN_WORD, () => pageName);
}

function speakNode(node) {
  const was = SPOKEN.get(node);
  if (was && was.wrote === node.nodeValue) {
    const now = speakText(was.orig);
    if (now !== node.nodeValue) { was.wrote = now; node.nodeValue = now; }
    return;
  }
  const orig = node.nodeValue;
  if (pageName === "brAIn" || !orig.includes("brAIn")) return;
  const now = speakText(orig);
  if (now === orig) return;
  SPOKEN.set(node, { orig, wrote: now });
  node.nodeValue = now;
}

function speakAttr(el, a) {
  const v = el.getAttribute && el.getAttribute(a);
  if (!v) return;
  let map = SPOKEN.get(el);
  const was = map && map[a];
  if (was && was.wrote === v) {
    const now = speakText(was.orig);
    if (now !== v) { was.wrote = now; el.setAttribute(a, now); }
    return;
  }
  if (pageName === "brAIn" || !v.includes("brAIn")) return;
  const now = speakText(v);
  if (now === v) return;
  if (!map) { map = {}; SPOKEN.set(el, map); }
  map[a] = { orig: v, wrote: now };
  el.setAttribute(a, now);
}

function speakAll(root) {
  if (!root) return;
  const walk = (node) => {
    if (node.nodeType === 3) { speakNode(node); return; }
    if (node.nodeType !== 1) return;
    if (node.closest && node.closest(".wordmark, .brandlink, [data-product], [data-own-words]")) return;
    // A box's placeholder, label and tooltip are the page's words even though
    // what is typed in it (its value and its text) never is: the attributes
    // are spoken for every element, the children only where they are page text.
    for (const a of SPEAK_ATTRS) speakAttr(node, a);
    if (SPEAK_SKIP.has(node.tagName) || node.isContentEditable) return;
    for (const c of node.childNodes) walk(c);
  };
  walk(root);
}

(function speakAsDrawn() {
  if (typeof MutationObserver === "undefined") return;
  new MutationObserver((records) => {
    if (pageName === "brAIn") return;
    for (const rec of records) {
      if (rec.type === "characterData") {
        const n = rec.target;
        const p = n.parentElement;
        if (p && !SPEAK_SKIP.has(p.tagName) && !p.closest("code, pre, textarea, .brandlink, [data-own-words]")) speakNode(n);
      } else if (rec.type === "attributes") {
        if (!rec.target.closest(".wordmark, [data-product]")) speakAttr(rec.target, rec.attributeName);
      } else {
        rec.addedNodes.forEach((n) => {
          const p = n.parentElement;
          if (p && (SPEAK_SKIP.has(p.tagName) || p.closest("code, pre, textarea, [data-own-words]"))) return;
          speakAll(n);
        });
      }
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true,
    attributes: true, attributeFilter: SPEAK_ATTRS });
})();

// ---------------------------------------------------------- chat terminal
//
// The same Claude Code the classic tab runs, rendered as DOM instead of
// drawn into a character grid. Everything that knows the CLI's wire format
// lives in chat_session.py; what arrives here is a short list of event
// types — user, text, text_delta, thinking, tool, tool_result, notice,
// result, state, cleared — and this file only has to draw them.

const chatState = {
  es: null,          // EventSource, or null when the stream is down
  live: null,        // the message node partial text is streaming into
  liveText: "",
  tools: new Map(),  // tool_use id -> its <details>, so a result can find it
  working: null,     // the status line shown for as long as the turn runs
  statusVerb: "",    // what the status line says it is doing
  statusTimer: null, // the 1s tick that keeps its elapsed seconds honest
  busyStart: 0,      // when this turn started, for those seconds
  pendingSend: 0,    // a send is in flight but the busy state hasn't landed
  liveThink: null,   // the think box thinking deltas are streaming into
  thinkBoxes: [],    // streamed think boxes awaiting their final block
  permCard: null,    // the approval card currently on screen, if any
  chosen: {},        // resolutions card id -> the option pressed, this session
  ready: false,      // has a snapshot been drawn
  session: "chat",   // "chat" | "classic"
  runState: "idle",
  sessionId: null,   // the CLI's id for this conversation — what `--resume` takes
  key: null,         // the server's handle on THIS viewer's session (ChatSession.key)
  switching: 0,      // this viewer is moving itself; a `switched` now is ours
  info: {},          // model, cwd, version, api_key_source, from the CLI itself
  context: {},       // {tokens, window} — how full the conversation is
  models: [],        // the same choices ⚙ offers, for the chat's own picker
  chatModel: "",     // the stored chat override; "" = follow the global model
  defaultModel: "",  // the global model the chat defers to when unset
  defaultModelLabel: "",  // …written out, for the picker's Default row
  convs: [],       // past conversations, for the wide-screen sidebar
  convLoad: "",    // "" until the list first lands, "ok", or "failed"
  convRetries: 0,  // the automatic asks since it last landed
  convRetryTimer: 0,
  liveSessions: {},  // session id -> {live, busy, needs_ok} for the rail's marks
  maxSessions: 0,    // how many may hold a process at once (chat_max_sessions)
  composer: null,    // {state, label, hint}: what sending into this chat will do
  record: null,      // {id, title, text} while a card/fix run is open to be read
  commands: [],      // its slash commands, as it advertises them
  cli: [],           // the brain/ha dispatchers, parsed from their own help
  cmdIndex: 0,       // highlighted row in the command palette
  finding: null,     // the finding this conversation is about, if any
  findingTs: 0,      // …as the conversation itself says (the snapshot's)
  steps: null,       // this reply's "Worked through N steps" fold
  question: "",      // what this reply answers, for "Save as report"
  answerNode: null,  // the reply's last answer, which carries that button
  queue: [],         // [{id, key, text}]: sent while answering, not gone yet (#2241)
};

// While older events are drawn behind the last screen (`chatBackfill`),
// they go into a detached box rather than the page.
function chatLog() { return chatState.logOverride || $("#chatLog"); }

// Sticky-bottom, but only if you were already there — nothing is ruder than
// yanking someone back down while they are reading what scrolled past.
function chatAtBottom() {
  // While a snapshot is replayed nothing is measured: each measure forced a
  // layout of the whole log, once per event, so a long conversation was
  // laid out hundreds of times before its first paint (#1684). The replay
  // scrolls once, to the bottom, when it is done.
  if (chatState.replaying) return false;
  const log = chatLog();
  return log.scrollHeight - log.scrollTop - log.clientHeight < 90;
}

function chatScroll(force) {
  if (chatState.replaying) return;
  const log = chatLog();
  if (force || chatAtBottom()) log.scrollTop = log.scrollHeight;
}

function chatAppend(node, stick) {
  const wasBottom = stick !== false && chatAtBottom();
  chatLog().appendChild(node);
  $("#chatEmpty").classList.toggle("hidden", chatLog().childElementCount > 0);
  if (wasBottom) chatScroll(true);
  return node;
}

// The panel already has an escaping markdown renderer for the guide, and
// this is exactly the content that needs one: it escapes first, so a model
// that echoes a <script> back at you renders it as text.
function chatMarkdown(text) {
  const node = el("div", "msg bot");
  node.innerHTML = renderMarkdown(String(text || ""));
  return node;
}

// One reply's working, folded into one line.
//
// A reply that reads three things and runs a search used to be four rows of
// tool names above the answer, and a long one was a screen of them — the
// working, at the same weight as what it was for. Every tool call, its
// result, the thinking and a backgrounded task finishing go into ONE
// disclosure per reply, "Worked through N steps", closed. What is never in
// it: the answer, an approval card, a question card and the endings a
// discussion offers. Those are where somebody decides something, and a
// decision folded away is a decision nobody makes — the CLI is blocked on
// the first two.
function chatStepsFold() {
  const have = chatState.steps;
  if (have && (have.isConnected
      || (chatState.logOverride && chatState.logOverride.contains(have)))) return have;
  const box = el("details", "steps");
  const sum = el("summary");
  sum.appendChild(el("span", "tdot"));
  sum.appendChild(el("span", "steplabel", ""));
  box.appendChild(sum);
  box.appendChild(el("div", "stepsbody"));
  chatState.steps = box;
  // Above an answer that is still streaming, never under it: the working
  // came first.
  const wasBottom = chatAtBottom();
  if (chatState.live && chatState.live.parentNode === chatLog()) {
    chatLog().insertBefore(box, chatState.live);
  } else {
    chatLog().appendChild(box);
  }
  $("#chatEmpty").classList.add("hidden");
  if (wasBottom) chatScroll(true);
  return box;
}

function chatStepAdd(node) {
  const box = chatStepsFold();
  box.querySelector(".stepsbody").appendChild(node);
  chatStepsLabel(box);
  return node;
}

// The count, and the two things worth knowing without opening it: that
// something failed, and that something was not permitted. A step still
// running keeps the dot pulsing, which is the fold's whole liveness.
function chatStepsLabel(box) {
  if (!box) return;
  const body = box.querySelector(".stepsbody");
  const n = body.childElementCount;
  const failed = body.querySelectorAll(".toolcall.bad").length;
  const denied = body.querySelectorAll(".toolcall.denied").length;
  let text = `Worked through ${n} step${n === 1 ? "" : "s"}`;
  if (failed) text += ` · ${failed} failed`;
  if (denied) text += ` · ${denied} not permitted`;
  box.querySelector(".steplabel").textContent = text;
  box.classList.toggle("running", !!body.querySelector(".toolcall.running, .think.live"));
  box.classList.toggle("bad", !!failed);
}

// A reply ends where the next message starts (or the turn's result lands);
// the next reply's working gets a fold of its own.
function chatEndReply() {
  chatState.steps = null;
}

// "Save as report" under a reply's answer: the question the person typed,
// asked again as a card under House, so an answer worth keeping outlives
// the conversation it was given in. One button per reply, on its LAST
// answer — a reply that says "let me look" before the real answer would
// otherwise offer to save the preamble.
function chatOfferReport(node, text) {
  if (!node || !chatState.question) return;
  const prev = chatState.answerNode;
  if (prev && prev !== node) {
    const old = prev.querySelector(".msgacts");
    if (old) old.remove();
  }
  chatState.answerNode = node;
  if (node.querySelector(".msgacts")) return;
  const question = chatState.question;
  const row = el("div", "msgacts");
  const save = el("button", "btn tiny ghost savereport", "Save as report");
  save.type = "button";
  save.title = "Ask this again as a report card under House";
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await api("api/generate", {
        method: "POST", body: JSON.stringify({ question, report: true }) });
      row.textContent = "";
      row.appendChild(el("span", "msgsaved", "Saving as a report under House"));
      toast("Saving as a report — it will be under House when it is ready");
    } catch (e) {
      save.disabled = false;
      toast(e.message);
    }
  });
  row.appendChild(save);
  if (devloopOn() && saysBrainCannot(text)) {
    const rep = el("button", "btn tiny ghost reportbrain", "Report to brAIn");
    rep.type = "button";
    rep.title = "File this as something brAIn should be able to do";
    rep.addEventListener("click", async () => {
      rep.disabled = true;
      if (await reportToBrain(question, text)) rep.textContent = "Reported";
      else rep.disabled = false;
    });
    row.appendChild(rep);
  }
  node.appendChild(row);
}

const DISCUSS_PREFIX = "Discussing: ";

// Whether a message is a question worth saving: not a slash command, and
// not the opener Discuss sends on a card's behalf.
function chatReportable(text) {
  const t = String(text || "").trim();
  return !!t && !t.startsWith("/") && !t.startsWith(DISCUSS_PREFIX);
}

// The Discuss opener is a page of context brAIn handed Claude about the
// card — evidence rows, what the first look said, the run that raised it.
// In the transcript it is the card's title, with the rest one press down:
// that context is what the answer was written against, so it stays
// readable, but it is not something the person said.
// Past this a turn is folded behind Show all — never cut. The server sends
// a conversation's own words whole (`conversations._speech`); a request
// another add-on wrote for somebody runs to tens of thousands of characters
// with their words at the very end, and a page of it in the log buried the
// reply under it.
const LONG_TURN = 1500;

function chatUserNode(text) {
  const row = el("div", "msg user");
  const t = String(text || "");
  if (!t.startsWith(DISCUSS_PREFIX)) {
    const bubble = el("div", "bubble", t);
    row.appendChild(bubble);
    if (t.length > LONG_TURN) {
      row.classList.add("long");
      bubble.classList.add("folded");
      const more = el("button", "bubblemore",
        `Show all (${t.length.toLocaleString()} characters)`);
      more.type = "button";
      more.setAttribute("aria-expanded", "false");
      more.addEventListener("click", () => {
        const open = bubble.classList.toggle("folded") === false;
        more.textContent = open ? "Show less"
          : `Show all (${t.length.toLocaleString()} characters)`;
        more.setAttribute("aria-expanded", String(open));
      });
      row.appendChild(more);
    }
    return row;
  }
  const nl = t.indexOf("\n");
  const title = (nl < 0 ? t : t.slice(0, nl)).slice(DISCUSS_PREFIX.length).trim();
  const rest = nl < 0 ? "" : t.slice(nl + 1).trim();
  const bubble = el("div", "bubble discuss");
  bubble.appendChild(el("div", "dtitle", title));
  if (rest) {
    const more = el("details", "dmore");
    more.appendChild(el("summary", null, "What brAIn told Claude about this card"));
    more.appendChild(el("div", "dbody", rest));
    bubble.appendChild(more);
  }
  row.appendChild(bubble);
  return row;
}

// What a tool call is called on screen. The CLI names a Home Assistant
// read `mcp__home-assistant__get_all_states`, which is a wire name — the
// person reading the steps wants "Get all states". The raw name stays in
// the tooltip, because it is what a log, a permission rule and a bug
// report all key on.
const TOOL_WORDS = {
  Bash: "Command", Read: "Read file", Write: "Write file", Edit: "Edit file",
  MultiEdit: "Edit file", NotebookEdit: "Edit notebook", Glob: "Find files",
  Grep: "Search files", LS: "List folder", WebFetch: "Fetch page",
  WebSearch: "Web search", TodoWrite: "Plan", Task: "Sub-task",
  Agent: "Sub-task", ToolSearch: "Load tools", AskUserQuestion: "Question",
};

function toolDisplayName(name) {
  const raw = String(name || "tool");
  if (TOOL_WORDS[raw]) return TOOL_WORDS[raw];
  const m = raw.match(/^mcp__[^_].*?__(.+)$/);
  const bare = (m ? m[1] : raw).replace(/[_-]+/g, " ").trim();
  if (!m && !/[_-]/.test(raw)) return raw;
  return bare ? bare.charAt(0).toUpperCase() + bare.slice(1) : raw;
}

function toolDisplaySummary(name, summary) {
  const s = String(summary || "");
  if (name !== "ToolSearch") return s;
  const sel = s.match(/^select:(.*)$/);
  if (!sel) return s;
  return sel[1].split(",").map((t) => toolDisplayName(t.trim()).toLowerCase())
    .filter(Boolean).join(", ");
}

function chatToolNode(ev) {
  const box = el("details", "toolcall running");
  const sum = el("summary");
  sum.appendChild(el("span", "tdot"));
  const tname = el("span", "tname", toolDisplayName(ev.name));
  if (ev.name && toolDisplayName(ev.name) !== ev.name) tname.title = ev.name;
  sum.appendChild(tname);
  sum.appendChild(el("span", "tsum", toolDisplaySummary(ev.name, ev.summary)));
  box.appendChild(sum);
  const body = el("div", "tbody");
  if (ev.input && ev.input !== "{}") {
    body.appendChild(el("div", "tlabel", "Input"));
    const pre = el("pre");
    pre.appendChild(el("code", null, ev.input));
    body.appendChild(pre);
  }
  box.appendChild(body);
  return box;
}

// A turn Claude Code injected itself — a backgrounded task finishing. It
// lives in the person's half of the conversation, which is why it used to
// render as a bubble of raw XML "they" had typed; the server classifies it
// (conversations.injected_event) and this draws it as one collapsed row in
// the tool calls' shape, with the task's own report as markdown inside.
function chatBackgroundNode(ev) {
  const failed = /fail|error|kill/i.test(ev.status || "");
  const box = el("details", "toolcall bgtask " + (failed ? "bad" : "ok"));
  const sum = el("summary");
  sum.appendChild(el("span", "tdot"));
  sum.appendChild(el("span", "tname",
                     failed ? "Background task failed" : "Background task finished"));
  sum.appendChild(el("span", "tsum", ev.summary || ""));
  box.appendChild(sum);
  const body = el("div", "tbody");
  body.innerHTML = renderMarkdown(String(ev.text || ""));
  box.appendChild(body);
  return box;
}

function chatToolResult(ev) {
  const box = chatState.tools.get(ev.id);
  if (!box) return;
  box.classList.remove("running");
  box.classList.add(ev.denied ? "denied" : ev.ok ? "ok" : "bad");
  const body = box.querySelector(".tbody");
  body.appendChild(el("div", "tlabel",
                      ev.denied ? "Not permitted" : ev.ok ? "Result" : "Error"));
  const pre = el("pre");
  pre.appendChild(el("code", null, ev.text || "(no output)"));
  body.appendChild(pre);
  // A refusal needs the sentence as well as the label. Without it the box
  // says a thing failed and leaves you to work out that nothing was broken,
  // that retrying cannot help, and that the fix is somewhere else entirely.
  if (ev.denied) {
    body.appendChild(el("div", "tnote",
      "This call was declined — by a permission rule, or on the approval "
      + "card — so it never ran. Nothing is broken, and asking again "
      + "without allowing it will not change the answer."));
  }
  // A failure is the one case worth opening unasked — it is the reason the
  // next thing Claude says will look strange. Inside its fold, whose line
  // says so ("· 1 failed") without opening it.
  if (!ev.ok) box.open = true;
  chatStepsLabel(box.closest("details.steps"));
}

// The status line: a verb, the elapsed seconds, and the pulse that says
// something is alive — the same bottom line the native CLI keeps for a whole
// turn. Its predecessor was three dots that vanished on the first token, so
// a tool-heavy minute looked hung with the only motion inside a collapsed
// chip. It lives under the newest content for as long as the turn runs, and
// each rendered event retells it what Claude is doing right now.
function chatStatus(verb) {
  // Replayed transcripts render the same events a live turn does; a status
  // line for last Tuesday's tool call is a spinner that never stops.
  if (chatState.logOverride) return;
  if (chatState.runState !== "busy" && !chatState.pendingSend) return;
  chatState.statusVerb = verb || chatState.statusVerb || "Working…";
  let node = chatState.working;
  if (!node) {
    node = el("div", "chatwork");
    node.append(el("i"), el("i"), el("i"));
    node.appendChild(el("span", "chatverb"));
    node.appendChild(el("span", "chatelapsed"));
    chatState.working = chatAppend(node);
    if (!chatState.busyStart) chatState.busyStart = Date.now();
    if (!chatState.statusTimer) {
      chatState.statusTimer = setInterval(chatStatusTick, 1000);
    }
  } else if (node !== chatLog().lastElementChild) {
    const stick = chatAtBottom();
    chatLog().appendChild(node);
    if (stick) chatScroll(true);
  }
  node.querySelector(".chatverb").textContent = chatState.statusVerb;
  chatStatusTick();
}

function chatStatusTick() {
  chatComposerTick();
  const node = chatState.working;
  if (!node) return;
  const s = Math.round((Date.now() - chatState.busyStart) / 1000);
  node.querySelector(".chatelapsed").textContent = s >= 1 ? `${s}s` : "";
}

function chatStatusClear() {
  if (chatState.statusTimer) {
    clearInterval(chatState.statusTimer);
    chatState.statusTimer = null;
  }
  if (chatState.working) {
    chatState.working.remove();
    chatState.working = null;
  }
  chatState.busyStart = 0;
  chatState.statusVerb = "";
}

// Thinking streams into an open box as it happens — the native CLI shows
// its reasoning live, and a chat that sits on dots for a minute and then
// deals the reasoning out after its conclusion reads as a different, and
// worse, model. The streamed box is kept in a queue: the assistant event
// that closes the message repeats the block whole, and replaces the
// streamed copy in place rather than adding a twin above it.
function chatThinkDelta(text) {
  let entry = chatState.liveThink;
  if (!entry) {
    const box = el("details", "think live");
    box.open = true;
    box.appendChild(el("summary", null, "Thinking…"));
    const body = el("div", "tbody");
    box.appendChild(body);
    entry = { box, body, text: "" };
    chatState.liveThink = entry;
    chatState.thinkBoxes.push(entry);
    chatStepAdd(box);
  }
  entry.text += text;
  entry.body.innerHTML = renderMarkdown(entry.text);
  chatScroll();
}

// The thinking ended — text or a tool call started. Fold the box up the way
// the CLI folds its own, but keep it queued for the final block.
function chatCloseLiveThink() {
  const entry = chatState.liveThink;
  if (!entry) return;
  entry.box.classList.remove("live");
  entry.box.open = false;
  entry.box.querySelector("summary").textContent = "Thinking";
  chatState.liveThink = null;
  chatStepsLabel(entry.box.closest("details.steps"));
}

// The approval card: the chat's version of the TUI's permission prompt.
// The CLI is blocked on this answer, so it renders where the eye already
// is — under the tool chip that provoked it — with the two words that are
// actually the decision. AskUserQuestion gets its own shape: the CLI is
// not asking "may I", it is asking the questions themselves, and a generic
// Allow would send them back an empty answer sheet.
function chatPermission(ev) {
  chatPermissionGone();
  const card = (ev.kind === "question" && (ev.questions || []).length)
    ? chatQuestionCard(ev)
    : chatApprovalCard(ev);
  chatState.permCard = chatAppend(card);
}

function chatStatusForPermission(ev) {
  return ev.kind === "question"
    ? "Waiting for your answer" : "Waiting for your approval";
}

// One POST, shared by both cards. On failure the buttons come back —
// except a 404, which means the question is no longer waiting (timed out,
// withdrawn, or answered from another tab) and re-arming would invite a
// second answer to a question nobody is asking.
function chatPermissionPost(body, buttons, rearm) {
  buttons.forEach((b) => { b.disabled = true; });
  api("api/chat/permission", { method: "POST",
    body: JSON.stringify({ ...body, ...chatWho() }) })
    .catch((e) => {
      toast(e.message);
      if (rearm) rearm(); else buttons.forEach((b) => { b.disabled = false; });
    });
}

function chatApprovalCard(ev) {
  const card = el("div", "permcard");
  card.dataset.id = ev.id || "";
  card.appendChild(el("div", "permhead",
    `Claude wants to use ${ev.tool || "a tool"}`));
  if (ev.summary) card.appendChild(el("div", "permsum", ev.summary));
  if (ev.input && ev.input !== "{}") {
    const pre = el("pre");
    pre.appendChild(el("code", null, ev.input));
    card.appendChild(pre);
  }
  const row = el("div", "permrow");
  const allow = el("button", "btn small primary", "Allow once");
  const deny = el("button", "btn small", "Don't allow");
  const buttons = [allow, deny];
  // "Always allow" only where the CLI itself suggested a rule — the server
  // hands back exactly that suggestion, and says how long it lasts, so the
  // line under the row is the whole of what the press adds.
  let always = null;
  if (ev.always) {
    always = el("button", "btn small", "Always allow");
    buttons.push(always);
  }
  allow.addEventListener("click", () =>
    chatPermissionPost({ id: ev.id, allow: true }, buttons));
  deny.addEventListener("click", () =>
    chatPermissionPost({ id: ev.id, allow: false }, buttons));
  if (always) {
    always.addEventListener("click", () =>
      chatPermissionPost({ id: ev.id, allow: true, always: true }, buttons));
  }
  row.append(allow, deny);
  if (always) row.appendChild(always);
  card.appendChild(row);
  if (ev.always) {
    const until = ev.always_until === "conversation"
      ? "for the rest of this conversation"
      : "in the terminal and every chat, until the add-on restarts";
    card.appendChild(el("div", "permscope",
      `Always allow adds ${ev.always} — ${until}.`));
  }
  // The switch that stops the asking altogether, found where the asking
  // happens. It opens ⚙ at the switch rather than flipping it: the dialog
  // is where what stays guarded is written down, and a one-press "never ask
  // again" on a card about one command is a bigger answer than the
  // question. This card still wants its own answer either way.
  if (ev.stop_asking) {
    const foot = el("div", "permfoot");
    const stop = el("button", "btn small ghost permstop", "Stop asking…");
    stop.type = "button";
    stop.title = "Open the switch that lets brAIn act without asking";
    stop.addEventListener("click", () => openSettingsAt("setPermLevel"));
    foot.appendChild(stop);
    card.appendChild(foot);
  }
  return card;
}

// The question card: the questions, their options, and a free-text "other"
// per question — the same three affordances the CLI's own picker draws on
// a TTY. Answers go back keyed by question text (multi-select joined with
// commas), which is the wire shape the CLI's permission component uses.
function chatQuestionCard(ev) {
  const card = el("div", "permcard qcard");
  card.dataset.id = ev.id || "";
  card.dataset.kind = "question";
  const qs = ev.questions || [];
  card.appendChild(el("div", "permhead",
    qs.length > 1 ? "Claude has some questions" : "Claude has a question"));

  const picks = qs.map(() => ({ chosen: new Set(), other: "" }));
  const row = el("div", "permrow");
  const send = el("button", "btn small primary", "Send answers");
  const skip = el("button", "btn small", "Don't answer");
  send.disabled = true;
  const arm = () => {
    // Every question answered — by a pick or typed text — or the send
    // stays down: a half-filled sheet is the empty sheet with extra steps.
    send.disabled = !picks.every((p) => p.chosen.size || p.other.trim());
    skip.disabled = false;
  };

  qs.forEach((q, i) => {
    const box = el("div", "qbox");
    const head = el("div", "qhead");
    if (q.header) head.appendChild(el("span", "qchip", q.header));
    head.appendChild(el("span", "qtext", q.question));
    box.appendChild(head);
    const opts = el("div", "qopts");
    const other = el("input", "qother");
    (q.options || []).forEach((o) => {
      const b = el("button", "qopt");
      b.type = "button";
      b.appendChild(el("span", "qlabel", o.label));
      if (o.description) b.appendChild(el("span", "qdesc", o.description));
      b.addEventListener("click", () => {
        const p = picks[i];
        if (q.multi) {
          if (p.chosen.has(o.label)) p.chosen.delete(o.label);
          else p.chosen.add(o.label);
          b.classList.toggle("on", p.chosen.has(o.label));
        } else {
          // Single-select: one option, and it displaces any typed answer —
          // two answers to a pick-one question is not a thing to send.
          p.chosen.clear();
          p.chosen.add(o.label);
          p.other = "";
          other.value = "";
          [...opts.children].forEach((c) =>
            c.classList.toggle("on", c === b));
        }
        arm();
      });
      opts.appendChild(b);
    });
    box.appendChild(opts);
    other.type = "text";
    other.placeholder = q.multi
      ? "Anything else? (optional)" : "Or type your own answer…";
    other.addEventListener("input", () => {
      const p = picks[i];
      p.other = other.value;
      if (!q.multi && other.value.trim()) {
        p.chosen.clear();
        [...opts.children].forEach((c) => c.classList.remove("on"));
      }
      arm();
    });
    box.appendChild(other);
    card.appendChild(box);
  });

  send.addEventListener("click", () => {
    const answers = {};
    qs.forEach((q, i) => {
      const p = picks[i];
      const parts = [...p.chosen];
      const typed = p.other.trim();
      if (typed) parts.push(typed);
      answers[q.question] = parts.join(", ");
    });
    chatPermissionPost({ id: ev.id, allow: true, answers }, [send, skip], arm);
  });
  skip.addEventListener("click", () =>
    chatPermissionPost({ id: ev.id, allow: false }, [send, skip], arm));
  row.append(send, skip);
  card.appendChild(row);
  return card;
}

function chatPermissionDone(ev) {
  const card = chatState.permCard;
  if (!card || (ev.id && card.dataset.id !== ev.id)) return;
  const row = card.querySelector(".permrow");
  if (row) {
    const q = card.dataset.kind === "question";
    row.replaceWith(el("div", "permnote",
      ev.answered ? (ev.allow ? (q ? "Answered" : (ev.always ? "Always allowed" : "Allowed"))
                              : (q ? "Skipped" : "Not allowed"))
                  : "Withdrawn"));
  }
  // What the buttons offered goes with them: a line about what "Always
  // allow" would add, under a card already answered, reads as still on offer.
  card.querySelectorAll(".permscope, .permfoot").forEach((n) => n.remove());
  chatState.permCard = null;
}

function chatPermissionGone() {
  if (chatState.permCard) {
    chatState.permCard.remove();
    chatState.permCard = null;
  }
}

// Partial text streams into a live node; the assistant event that follows
// carries the same block whole, and replaces it. That is why deltas are not
// kept in the transcript — otherwise every answer would appear twice on the
// next reload.
function chatDelta(text) {
  if (!chatState.live) {
    chatState.liveText = "";
    chatState.live = chatAppend(el("div", "msg bot"));
  }
  chatState.liveText += text;
  chatState.live.innerHTML = renderMarkdown(chatState.liveText);
  chatScroll();
}

function chatSealLive(finalText) {
  if (chatState.live) {
    chatState.live.innerHTML = renderMarkdown(String(finalText || chatState.liveText));
    chatState.live = null;
    chatState.liveText = "";
    chatScroll();
    return true;
  }
  return false;
}

function chatRender(ev) {
  switch (ev.type) {
    case "user": {
      chatEndReply();
      chatState.question = chatReportable(ev.text)
        ? String(ev.text).trim().slice(0, 500) : "";
      chatState.answerNode = null;
      chatAppend(chatUserNode(ev.text), true);
      chatScroll(true);
      chatStatus();
      break;
    }
    case "text_delta":
      chatCloseLiveThink();
      chatDelta(ev.text);
      chatStatus("Writing…");
      break;
    case "thinking_delta":
      chatThinkDelta(ev.text);
      chatStatus("Thinking…");
      break;
    case "text": {
      const streamed = chatState.live;
      const node = chatSealLive(ev.text) ? streamed : chatAppend(chatMarkdown(ev.text));
      chatOfferReport(node, ev.text);
      chatStatus();
      break;
    }
    case "thinking": {
      chatCloseLiveThink();
      // The whole block, at message close. If it streamed in live it is
      // already on screen — replace that copy in place rather than dealing
      // a twin; the retro-insert is for replays and models that stream no
      // thinking deltas.
      const streamed = chatState.thinkBoxes.shift();
      if (streamed) {
        streamed.body.innerHTML = renderMarkdown(ev.text || "");
        break;
      }
      const box = el("details", "think");
      box.appendChild(el("summary", null, "Thinking"));
      const body = el("div", "tbody");
      body.innerHTML = renderMarkdown(ev.text || "");
      box.appendChild(body);
      chatStepAdd(box);
      break;
    }
    case "tool": {
      chatCloseLiveThink();
      chatSealLive();
      const node = chatStepAdd(chatToolNode(ev));
      if (ev.id) chatState.tools.set(ev.id, node);
      chatStatus(`Running ${ev.name || "a tool"}…`);
      break;
    }
    case "tool_result":
      chatToolResult(ev);
      chatStatus("Working…");
      break;
    case "background":
      chatSealLive();
      chatStepAdd(chatBackgroundNode(ev));
      break;
    case "resolutions":
      chatCloseLiveThink();
      chatSealLive();
      chatAppend(chatResolutionsNode(ev));
      chatStatus();
      break;
    case "permission":
      chatPermission(ev);
      chatStatus(chatStatusForPermission(ev));
      break;
    case "permission_done":
      chatPermissionDone(ev);
      chatStatus("Working…");
      break;
    case "notice":
      chatSealLive();
      chatAppend(el("div", "chatnotice" + (ev.level === "error" ? " error" : ""),
                    ev.text || ""));
      chatStatus();
      break;
    case "result": {
      chatSealLive();
      chatEndReply();
      const bits = [];
      if (ev.duration_ms) bits.push((ev.duration_ms / 1000).toFixed(1) + "s");
      if (ev.turns) bits.push(ev.turns + (ev.turns === 1 ? " turn" : " turns"));
      // The dollar figure only when dollars are actually involved. On a
      // subscription the CLI still reports `total_cost_usd` — the list price
      // of those tokens had you bought them — and printing that after every
      // message is a number that looks like a charge and isn't one. The CLI
      // tells us which it is: apiKeySource is "none" on a subscription.
      if (ev.cost_usd && chatBilledPerToken()) {
        bits.push("$" + Number(ev.cost_usd).toFixed(3));
      }
      if (bits.length) chatAppend(el("div", "chatstat", bits.join(" · ")));
      break;
    }
    case "info":
      chatState.info = ev;
      chatMeta();
      break;
    case "context":
      chatState.context = { tokens: ev.tokens, window: ev.window };
      chatMeta();
      break;
    case "commands":
      chatState.commands = ev.commands || [];
      break;
    case "cleared":
      chatReset();
      break;
    case "sessions":
      // Which conversations are holding a process, and which of those are
      // answering or waiting on somebody. Pushed rather than polled: it
      // only ever changes when something else already had an event to send.
      chatState.liveSessions = {};
      (ev.sessions || []).forEach((s) => { chatState.liveSessions[s.session_id] = s; });
      chatComposerFromSessions(ev.sessions || []);
      renderChatRail();
      break;
    case "switched":
      // The shared "attached" conversation moved. Followed only when this
      // viewer moved it (or has no conversation of its own yet): another
      // device opening a chat must not pull this one's view — that is how
      // a phone's message ended up in a desktop's newer conversation.
      // Reconnect rather than patching this stream: the first frame of the
      // new one is the new session's snapshot.
      if (chatState.switching || !chatState.key) {
        chatReconnect(ev.key || null, ev.session_id || null);
      }
      break;
    case "send_failed":
      // A message accepted while Claude was starting did not get through:
      // put the words back rather than losing them.
      chatState.pendingSend = 0;
      chatStatusClear();
      if (ev.text && !$("#chatInput").value) {
        $("#chatInput").value = ev.text;
        chatGrow();
      }
      toast(ev.reason ? `Not sent: ${ev.reason}` : "That message was not sent");
      break;
    case "session_asks": {
      // A conversation nobody is looking at is waiting on an approval, and
      // its card times itself out. The rail's badge is the other half of
      // this and it is not enough on a phone, where there is no rail.
      const who = ev.title ? `“${ev.title}”` : "Another chat";
      toast(`${who} needs your OK${ev.tool ? " — " + ev.tool : ""}`, null,
            { label: "Open it",
              run: () => resumeConversation({ id: ev.session_id }) });
      refreshChatRail();
      break;
    }
    case "state":
      chatSetState(ev.state, ev.error);
      break;
    default:
      break;
  }
}

// Which model is answering, and how full the conversation is.
//
// The token figure is the CLI's own report of what it sent on the last model
// call, which IS the conversation so far — so it is a measurement, not an
// estimate. One call, not the whole turn: a turn is many calls and adding
// them up measures work done, not conversation size. The percentage only
// appears for a model whose window we have a published figure for; for
// anything else the count stands on its own, because a percentage of a
// guessed denominator is worse than no percentage.
function chatMeta() {
  const box = $("#chatMeta");
  if (!box) return;
  const info = chatState.info || {};
  const model = info.model || "";
  const ctx = chatState.context || {};
  box.classList.toggle("hidden", !model && !ctx.tokens);
  // The name is the server's — see chat_session.pretty_model. Parsing a
  // model id needs its version read, and a second reading of that in here
  // drifted from the one the context window already uses: it printed both
  // Haiku 4.5 and a hypothetical Haiku 4.9 as "Claude Haiku 4", so picking
  // between them changed nothing you could see.
  $("#chatModel").textContent = info.model_label || model;
  const pill = $("#chatCtx");
  if (!ctx.tokens) { pill.classList.add("hidden"); return; }
  pill.classList.remove("hidden");
  const k = ctx.tokens >= 1000
    ? (ctx.tokens / 1000).toFixed(ctx.tokens >= 10000 ? 0 : 1) + "k"
    : String(ctx.tokens);
  if (ctx.window > 0) {
    const pct = Math.round((ctx.tokens / ctx.window) * 100);
    pill.textContent = `${k} / ${Math.round(ctx.window / 1000)}k context · ${pct}%`;
    // Only two states, and the warning one is the only one worth a colour:
    // a context that is nearly full is about to start dropping the start of
    // the conversation, which is the thing you would want warning about.
    pill.classList.toggle("warn", pct >= 80);
  } else {
    pill.textContent = `${k} tokens of context`;
    pill.classList.remove("warn");
  }
}

// "none" means no API key is paying — a Pro/Max subscription, where the
// tokens are already bought and a per-message price is meaningless.
function chatBilledPerToken() {
  const src = chatState.info && chatState.info.api_key_source;
  return !!src && src !== "none";
}

function chatReset() {
  chatState.backfillGen = (chatState.backfillGen || 0) + 1;
  chatStatusClear();
  chatLog().innerHTML = "";
  chatState.live = null;
  chatState.liveText = "";
  chatState.liveThink = null;
  chatState.thinkBoxes = [];
  chatState.permCard = null;
  chatState.tools.clear();
  chatState.steps = null;
  chatState.question = "";
  chatState.answerNode = null;
  $("#chatEmpty").classList.remove("hidden");
  renderComposerState();
  renderChatQueue();
}

function chatSetState(runState, error) {
  chatState.runState = runState;
  const busy = runState === "busy";
  chatSyncSendStop();
  if (busy) {
    chatState.pendingSend = 0;
    chatStatus();
  } else {
    chatSealLive();
    chatCloseLiveThink();
    // Streamed boxes whose final block never came (an interrupted turn)
    // stay on screen as they are; only the matching queue is dropped.
    chatState.thinkBoxes = [];
    chatState.pendingSend = 0;
    chatStatusClear();
  }
  const box = $("#chatErr");
  box.textContent = error || "";
  box.classList.toggle("hidden", !error);
  chatComposerOnState(runState);
  renderChatQueue();
  // The turn is over: what was queued goes, one message a turn. A turn
  // that failed hands the queue back to the box instead, to be sent (or
  // not) by a person who has seen the error.
  if (runState === "error") chatQueueToComposer();
  else if (!busy && runState !== "starting") setTimeout(chatQueueFlush, 0);
}

// ------------------------------------------------- queued messages (#2241)
//
// Sending while brAIn is still answering queues the message, as Claude
// Code does: it waits above the box, can be edited (back into the box) or
// removed, and goes by itself as the next turn when this one ends. The
// queue belongs to the conversation it was typed in (its key), so moving
// to another chat never sends it into the wrong one; Stop hands it back
// to the box, because stopping is a person taking over.
// A send whose busy state has not landed yet. Bounded, so a state event
// that never came cannot hold every later message in the queue.
const CHAT_SEND_LANDS_MS = 15000;
function chatSendInFlight() {
  return !!chatState.pendingSend && Date.now() - chatState.pendingSend < CHAT_SEND_LANDS_MS;
}

function chatQueueMine() {
  return chatState.queue.filter((q) => q.key === chatState.key);
}

function chatEnqueue(text) {
  chatState.queue.push({ id: `q${Date.now()}${Math.random().toString(36).slice(2, 6)}`,
    key: chatState.key, text });
  renderChatQueue();
}

function chatQueueTake(id) {
  const at = chatState.queue.findIndex((q) => q.id === id);
  if (at < 0) return null;
  const [item] = chatState.queue.splice(at, 1);
  renderChatQueue();
  return item;
}

// Into the box, ahead of anything already typed there.
function chatQueueIntoBox(texts) {
  if (!texts.length) return;
  const input = $("#chatInput");
  const typed = input.value.trim();
  input.value = texts.concat(typed ? [typed] : []).join("\n\n");
  chatGrow();
  chatSyncSendStop();
}

function chatQueueToComposer() {
  const mine = chatQueueMine();
  if (!mine.length) return;
  chatState.queue = chatState.queue.filter((q) => q.key !== chatState.key);
  chatQueueIntoBox(mine.map((q) => q.text));
  renderChatQueue();
}

function chatQueueFlush() {
  if (chatState.runState === "busy" || chatState.runState === "starting"
      || chatState.runState === "error" || chatSendInFlight()) return;
  const next = chatQueueMine()[0];
  if (!next) return;
  chatQueueTake(next.id);
  chatSend(next.text);
}

function renderChatQueue() {
  const box = $("#chatQueue");
  if (!box) return;
  box.textContent = "";
  const mine = chatQueueMine();
  box.classList.toggle("hidden", !mine.length);
  mine.forEach((q, i) => {
    const li = el("li", "chatqrow");
    const words = el("div", "chatqwords");
    words.appendChild(el("span", "chatqlabel", i ? "Queued" : "Next"));
    words.appendChild(el("span", "chatqtext", q.text));
    li.appendChild(words);
    const acts = el("div", "chatqacts");
    const edit = el("button", "btn small", "Edit");
    edit.type = "button";
    edit.addEventListener("click", () => {
      const item = chatQueueTake(q.id);
      if (!item) return;
      chatQueueIntoBox([item.text]);
      $("#chatInput").focus();
    });
    const drop = el("button", "btn small ghost", "Remove");
    drop.type = "button";
    drop.setAttribute("aria-label", "Remove this queued message");
    drop.addEventListener("click", () => chatQueueTake(q.id));
    acts.append(edit, drop);
    li.appendChild(acts);
    box.appendChild(li);
  });
}

// One button where Send and Stop take turns: while an answer runs, a box
// with words in it sends (queues) and an empty one stops. The composer
// line's own labelled Stop stays either way.
function chatSyncSendStop() {
  const busy = chatState.runState === "busy";
  const typed = !!$("#chatInput").value.trim();
  $("#chatSend").classList.toggle("hidden", busy && !typed);
  $("#chatStop").classList.toggle("hidden", !busy || typed);
}

// Which conversation THIS viewer is in, named on every send, stop, model
// pick and approval answer. Every device used to act on one shared
// "attached" session, so a phone's message landed in whichever
// conversation a desktop had opened last. The key is the server's handle on
// the session object (a fresh chat has one before the CLI names it).
function chatWho() {
  const out = {};
  if (chatState.key) out.session_key = chatState.key;
  if (chatState.sessionId) out.session_id = chatState.sessionId;
  return out;
}

function chatWhoQuery() {
  const q = new URLSearchParams(chatWho()).toString();
  return q ? `?${q}` : "";
}

// Move THIS viewer's stream to a conversation (null: the attached one).
function chatReconnect(key, sessionId) {
  chatState.key = key || null;
  chatState.sessionId = sessionId || null;
  chatDisconnect();
  if (chatState.session !== "classic") chatConnect();
}

// Run a switch this viewer asked for: a `switched` that arrives while it is
// in flight is this viewer's own and is followed; any other is another
// device moving ITS view, and is not ours to follow.
async function chatSwitching(run) {
  chatState.switching += 1;
  try { return await run(); }
  finally { setTimeout(() => { chatState.switching = Math.max(0, chatState.switching - 1); }, 1500); }
}

// One stream, reopened on drop. EventSource retries by itself, but only
// while the page believes the connection died — an ingress that closes it
// cleanly looks like a finished response, so the close handler re-arms.
function chatConnect() {
  if (chatState.es) return;
  let es;
  try {
    es = new EventSource("api/chat/stream" + chatWhoQuery());
  } catch (e) {
    return;
  }
  chatState.es = es;
  es.onmessage = (msg) => {
    let ev;
    try { ev = JSON.parse(msg.data); } catch (e) { return; }
    if (ev.type === "snapshot") {
      chatReset();
      // Session facts arrive with the snapshot rather than being waited for:
      // the CLI announces them once, at startup, and a viewer who connected
      // afterwards would otherwise never see them.
      chatState.sessionId = ev.session_id || null;
      chatState.key = ev.key || chatState.key;
      chatState.info = ev.info || {};
      chatState.context = ev.context || {};
      chatState.commands = ev.commands || [];
      chatState.models = ev.models || chatState.models;
      chatState.chatModel = ev.chat_model || "";
      chatState.defaultModel = ev.default_model || "";
      chatState.defaultModelLabel = ev.default_model_label || "";
      // The rail's marks are right on the first paint rather than on the
      // first thing that happens to move.
      chatState.liveSessions = {};
      (ev.sessions || []).forEach((s) => { chatState.liveSessions[s.session_id] = s; });
      chatState.maxSessions = ev.max_sessions || chatState.maxSessions;
      // What sending will do, derived server-side by the same function
      // the rows use. Set BEFORE chatSetState, which only ever flips it
      // between answering and ready off a `state` it has no history for.
      chatState.composer = ev.composer_state || chatState.composer;
      chatMeta();
      chatState.cli = ev.cli || chatState.cli;
      restoreChatFinding(ev.finding_ts || 0);
      // The last turns first, with no layout read between them
      // (`chatAtBottom`), then one scroll to the end: the last screen is
      // what paints first. Everything before them is drawn in the frames
      // after, above it, without moving the view (`chatBackfill`, #1684).
      const { head, tail } = chatSplitReplay(ev.events || []);
      chatState.replaying = true;
      try {
        tail.forEach(chatRender);
      } finally {
        chatState.replaying = false;
      }
      chatBackfill(head);
      chatSetState(ev.state, ev.error);
      if (ev.permission) {
        // A reload mid-question: the turn is still blocked on this card,
        // so it has to come back with the transcript it interrupted.
        chatPermission(ev.permission);
        chatStatus(chatStatusForPermission(ev.permission));
      }
      chatState.ready = true;
      chatScroll(true);
      renderChatRail();
      renderChatHead();
      refreshChatRail();
      return;
    }
    if (ev.session_id) chatState.sessionId = ev.session_id;
    chatRender(ev);
  };
  es.onerror = () => {
    es.close();
    if (chatState.es === es) {
      chatState.es = null;
      // Only while the tab is still the one on screen: a closed stream for a
      // tab nobody is looking at is a reconnect loop nobody asked for.
      if (currentView === "terminal" && chatState.session === "chat") {
        setTimeout(chatConnect, 2000);
      }
    }
  };
}

// A snapshot, split for drawing: `tail` is the last turns (from a message
// somebody sent, so a tool and its result are never apart), at least
// `CHAT_TAIL_EVENTS` of them; `head` is what came before, kept to what
// draws the transcript. Only what follows the last `cleared` is drawn at
// all, which is what replaying it in order showed. A conversation too
// short to split, or one long turn, is all tail.
const CHAT_TAIL_EVENTS = 80;
const CHAT_HEAD_TYPES = new Set(["user", "text", "thinking", "tool",
  "tool_result", "background", "resolutions", "notice", "result",
  "permission", "permission_done", "text_delta", "thinking_delta"]);
function chatSplitReplay(events) {
  let from = 0;
  events.forEach((e, i) => { if (e && e.type === "cleared") from = i + 1; });
  const all = events.slice(from);
  let cut = 0;
  for (let i = all.length - CHAT_TAIL_EVENTS; i > 0; i -= 1) {
    if (all[i] && all[i].type === "user") { cut = i; break; }
  }
  return { head: all.slice(0, cut).filter((e) => e && CHAT_HEAD_TYPES.has(e.type)),
           tail: all.slice(cut) };
}

// The drawing state `chatRender` keeps between events. The older events are
// drawn under a state of their own, so the conversation on screen, and
// anything that arrives on the stream meanwhile, keeps its own.
const CHAT_DRAW_KEYS = ["live", "liveText", "liveThink", "thinkBoxes",
  "permCard", "tools", "steps", "question", "answerNode"];
function chatDrawState(from) {
  const out = {};
  CHAT_DRAW_KEYS.forEach((k) => { out[k] = from[k]; });
  return out;
}

// Draw `events` above what is on screen, a slice per frame, into a
// detached box, then put the box in at the top in one go, keeping the
// distance from the bottom so the view does not move. A new snapshot (or
// a reset) while it works abandons it. A failure keeps what is on screen.
const CHAT_BACKFILL_SLICE = 120;
function chatBackfill(events) {
  chatState.backfillGen = (chatState.backfillGen || 0) + 1;
  if (!events.length) return;
  const gen = chatState.backfillGen;
  const box = document.createElement("div");
  let own = { live: null, liveText: "", liveThink: null, thinkBoxes: [],
              permCard: null, tools: new Map(), steps: null, question: "",
              answerNode: null };
  let at = 0;
  let failed = false;
  const step = () => {
    if (gen !== chatState.backfillGen) return;
    const mine = chatDrawState(chatState);
    Object.assign(chatState, own);
    chatState.logOverride = box;
    chatState.replaying = true;
    try {
      events.slice(at, at + CHAT_BACKFILL_SLICE).forEach(chatRender);
      at += CHAT_BACKFILL_SLICE;
    } catch (e) {
      failed = true;   // stop; what is on screen stays
    } finally {
      own = chatDrawState(chatState);
      chatState.logOverride = null;
      chatState.replaying = false;
      Object.assign(chatState, mine);
    }
    if (failed) return;
    if (at < events.length) { requestAnimationFrame(step); return; }
    if (!box.firstChild) return;
    const log = $("#chatLog");
    if (!log) return;
    const fromBottom = log.scrollHeight - log.scrollTop;
    const frag = document.createDocumentFragment();
    while (box.firstChild) frag.appendChild(box.firstChild);
    log.insertBefore(frag, log.firstChild);
    log.scrollTop = log.scrollHeight - fromBottom;
    $("#chatEmpty").classList.toggle("hidden", log.childElementCount > 0);
  };
  requestAnimationFrame(step);
}

function chatDisconnect() {
  if (!chatState.es) return;
  chatState.es.close();
  chatState.es = null;
}

async function chatSend(text) {
  text = (text || "").trim();
  if (!text) return;
  // The first message makes a conversation: there is a list to go back to.
  document.body.classList.remove("ask-empty");
  const input = $("#chatInput");
  input.value = "";
  $("#chatCmds").classList.add("hidden");
  chatGrow();
  chatSyncSendStop();
  // Still answering, or a send not yet answered: it waits its turn (#2241).
  if (chatState.runState === "busy" || chatSendInFlight()) {
    chatEnqueue(text);
    return;
  }
  // The busy state hasn't landed yet, but the person has let go of the
  // message — the status line starts here so the send is visibly in flight.
  chatState.pendingSend = Date.now();
  chatStatus("Sending…");
  try {
    const out = await api("api/chat/send", {
      method: "POST", body: JSON.stringify({ text, ...chatWho() }) });
    if (out && out.key) chatState.key = out.key;
    if (out && out.pending) chatStatus("Starting Claude…");
  } catch (e) {
    chatState.pendingSend = 0;
    chatStatusClear();
    // Put it back rather than losing what they typed.
    chatQueueIntoBox([text]);
    toast(e.message);
  }
}

// Grow with the text, up to the CSS cap. Reset first so deleting a line
// shrinks it again.
function chatGrow() {
  const input = $("#chatInput");
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, window.innerHeight * 0.4) + "px";
}

$("#chatForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  chatSend($("#chatInput").value);
});

$("#chatInput").addEventListener("input", () => {
  chatGrow();
  chatSyncSendStop();
  chatState.cmdIndex = 0;
  chatRenderCmds();
});

$("#chatInput").addEventListener("keydown", (ev) => {
  const matches = chatCmdMatches();
  const paletteOpen = matches && matches.length
    && !$("#chatCmds").classList.contains("hidden");

  // While the palette is up it owns the arrows, Tab and Escape — and Enter,
  // which picks rather than sends. Sending "/mod" because you were halfway
  // through choosing /model is the failure this prevents.
  if (paletteOpen) {
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      const step = ev.key === "ArrowDown" ? 1 : -1;
      chatState.cmdIndex =
        (chatState.cmdIndex + step + matches.length) % matches.length;
      chatRenderCmds();
      return;
    }
    if (ev.key === "Escape") {
      ev.preventDefault();
      $("#chatCmds").classList.add("hidden");
      return;
    }
    if (ev.key === "Tab" || (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing)) {
      ev.preventDefault();
      // Clamped HERE, not only where the list is drawn. This list is
      // recomputed on every keystroke and shrinks as you type, so an index
      // that was in range when the palette was painted can be past the end
      // by the time you press Enter — and reading past the end threw, which
      // killed this handler outright. The palette then neither picked nor
      // sent, apparently at random, until the index came back into range.
      const pick = matches[Math.min(chatState.cmdIndex, matches.length - 1)];
      if (pick) chatPickCmd((pick.prefix || "") + pick.name);
      return;
    }
  }

  // Enter sends on a keyboard and breaks a line on a touchscreen. On a phone
  // the return key is where your thumb is and a two-line message is normal;
  // on a desktop, reaching for a button to send is the wrong ergonomics.
  if (ev.key !== "Enter" || ev.shiftKey || ev.isComposing) return;
  if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) return;
  ev.preventDefault();
  chatSend($("#chatInput").value);
});

// On an iPhone in the companion app the
// keyboard covers the bottom of HA's ingress frame without resizing it, so
// our own viewport and `dvh` never change and the composer stayed under the
// keys. The frame is same-origin, though, so the page that holds it can be
// asked: how far its visual viewport's bottom sits above our frame's bottom
// is how much of us the keyboard covers. That overlap goes into
// `--kb-overlap` with `body.kb-lift`, and the chat view gives it up
// (style.css). Every cross-frame read is guarded — outside ingress `top` is
// this window, and behind a proxy it can be another origin — and unframed or
// unreadable means nothing happens at all.
const KB_LIFT_MIN_PX = 60;
const kbLift = { px: 0, raf: 0, timer: 0, stop: null };

// The visual viewport of the top page and the bottom of our content in its
// coordinates, or null when there is no such page we may read.
function kbTopViewport() {
  try {
    const top = window.top;
    if (!top || top === window) return null;
    const vv = top.visualViewport; // throws when `top` is another origin
    if (!vv) return null;
    let y = 0;
    for (let w = window; w !== top; w = w.parent) {
      const fe = w.frameElement; // null when the parent is another origin
      if (!fe) return null;
      y += fe.getBoundingClientRect().top + (fe.clientTop || 0);
    }
    return { vv, bottom: y + window.innerHeight };
  } catch (e) {
    return null;
  }
}

function measureKbOverlap() {
  kbLift.raf = 0;
  const m = kbTopViewport();
  let px = 0;
  if (m) {
    const vv = m.vv;
    // Pinch-zoom shrinks the visual viewport too; that is not a keyboard.
    if (!(vv.scale > 1.05)) {
      const overlap = Math.round(m.bottom - (vv.offsetTop + vv.height));
      if (overlap >= KB_LIFT_MIN_PX) px = Math.max(0, Math.min(overlap, window.innerHeight - 120));
    }
  }
  if (px === kbLift.px) return;
  kbLift.px = px;
  if (px) document.body.style.setProperty("--kb-overlap", px + "px");
  else document.body.style.removeProperty("--kb-overlap");
  document.body.classList.toggle("kb-lift", px > 0);
  // The chat view has just given up the keyboard's height: the message
  // box being typed in is brought into what is left, or it could sit under
  // the keys until the next scroll.
  const box = document.activeElement;
  if (px && box && box.id === "chatInput") {
    requestAnimationFrame(() => {
      try { box.scrollIntoView({ block: "nearest" }); } catch (e) { /* gone */ }
    });
  }
}

function installKbLift() {
  if (kbLift.stop) return;
  const m = kbTopViewport();
  if (!m) return;
  const vv = m.vv;
  const schedule = () => {
    try {
      if (!kbLift.raf) kbLift.raf = requestAnimationFrame(measureKbOverlap);
    } catch (e) { /* this frame is going away */ }
  };
  // Focus moves before the keyboard has finished arriving or leaving, so
  // measure now and once more after it has settled; the top viewport's own
  // resize covers the rest.
  const focusMoved = () => {
    schedule();
    clearTimeout(kbLift.timer);
    kbLift.timer = setTimeout(schedule, 350);
  };
  vv.addEventListener("resize", schedule);
  vv.addEventListener("scroll", schedule);
  document.addEventListener("focusin", focusMoved);
  document.addEventListener("focusout", focusMoved);
  // The top page outlives this frame, and a listener left on its viewport
  // would call into a dead document; pagehide is the frame going away.
  kbLift.stop = () => {
    try {
      vv.removeEventListener("resize", schedule);
      vv.removeEventListener("scroll", schedule);
    } catch (e) { /* the top page is already gone */ }
    document.removeEventListener("focusin", focusMoved);
    document.removeEventListener("focusout", focusMoved);
    if (kbLift.raf) cancelAnimationFrame(kbLift.raf);
    clearTimeout(kbLift.timer);
    kbLift.raf = 0;
    kbLift.stop = null;
  };
  measureKbOverlap();
}
window.addEventListener("pagehide", () => { if (kbLift.stop) kbLift.stop(); });
window.addEventListener("pageshow", () => installKbLift());
installKbLift();

// ------------------------------------------------------- the mic (#2242)
//
// Tap, speak, tap again: the words land in the message box to be edited
// and sent like anything typed. The capture is the terminal's Talk
// (ttyd-assets/inject.html): the mic is opened from the tap, box-averaged
// to 16 kHz mono S16LE, nothing kept but the samples. The words are the
// house's own: `/api/chat/dictate` hands the recording to the speech-to-
// text engine Home Assistant's voice assistant uses (`dictation.py`), so
// nothing here turns speech into text and no service is added.
const MIC_RATE = 16000;
const MIC_MAX_MS = 60 * 1000;   // dictation.MAX_SECONDS
const chatMic = { state: "idle", stream: null, ctx: null, node: null, src: null,
  chunks: [], resid: new Float32Array(0), started: 0, tick: 0, stopTimer: 0 };

function micPaint() {
  const btn = $("#chatMic");
  if (!btn) return;
  const st = chatMic.state;
  btn.classList.toggle("on", st === "on");
  btn.classList.toggle("wait", st === "starting" || st === "working");
  btn.disabled = st === "working";
  btn.setAttribute("aria-pressed", st === "idle" ? "false" : "true");
  const label = st === "on" ? "Stop and write it down"
    : st === "working" ? "Writing it down" : st === "starting" ? "Opening the mic" : "Talk";
  btn.setAttribute("aria-label", label);
  btn.title = st === "idle" ? "Talk: tap, speak, tap again" : label;
  const input = $("#chatInput");
  if (st === "on") {
    const s = Math.floor((Date.now() - chatMic.started) / 1000);
    input.placeholder = `Listening… ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} · tap the mic when you are done`;
  } else if (st === "working") {
    input.placeholder = "Writing down what you said…";
  } else if (st === "starting") {
    input.placeholder = "Opening the mic…";
  } else {
    input.placeholder = input.dataset.placeholder || "Message brAIn…";
  }
}

// The terminal's resampler: box-average to 16 kHz, carrying what is left
// of a chunk into the next one so no sample is dropped at the seams.
function micPcm16(input, inRate) {
  let data = input;
  if (chatMic.resid.length) {
    data = new Float32Array(chatMic.resid.length + input.length);
    data.set(chatMic.resid, 0);
    data.set(input, chatMic.resid.length);
  }
  const ratio = inRate / MIC_RATE;
  const n = Math.floor(data.length / ratio);
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * ratio);
    let b = Math.floor((i + 1) * ratio);
    if (b <= a) b = a + 1;
    let sum = 0;
    for (let j = a; j < b; j++) sum += data[j];
    const v = Math.max(-1, Math.min(1, sum / (b - a)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  chatMic.resid = data.slice(Math.floor(n * ratio));
  return out;
}

function micRelease() {
  clearInterval(chatMic.tick);
  clearTimeout(chatMic.stopTimer);
  const m = chatMic;
  if (m.node) { try { m.node.disconnect(); } catch (e) { /* gone */ } m.node.onaudioprocess = null; }
  if (m.src) { try { m.src.disconnect(); } catch (e) { /* gone */ } }
  if (m.stream) m.stream.getTracks().forEach((t) => { try { t.stop(); } catch (e) { /* gone */ } });
  if (m.ctx) { try { m.ctx.close(); } catch (e) { /* gone */ } }
  m.stream = m.ctx = m.node = m.src = null;
  m.resid = new Float32Array(0);
}

// Where the words go: after whatever is already in the box, to be edited.
function micLand(text) {
  const input = $("#chatInput");
  const typed = input.value.replace(/\s+$/, "");
  input.value = typed ? `${typed} ${text}` : text;
  chatGrow();
  chatSyncSendStop();
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

async function micFinish() {
  const chunks = chatMic.chunks;
  chatMic.chunks = [];
  micRelease();
  chatMic.state = "working";
  micPaint();
  try {
    const out = await api("api/chat/dictate", {
      method: "POST", headers: { "Content-Type": "application/octet-stream" },
      body: new Blob(chunks.map((c) => c.buffer)), timeout: 90000 });
    if (out && out.ok && out.text) micLand(out.text);
    else toast((out && out.error) || "Nothing was heard.");
  } catch (e) {
    toast(e.message);
  } finally {
    chatMic.state = "idle";
    micPaint();
  }
}

function micStart() {
  if (!window.isSecureContext || !navigator.mediaDevices
      || typeof navigator.mediaDevices.getUserMedia !== "function") {
    toast("The microphone needs Home Assistant over https (Nabu Casa, or your own certificate).");
    return;
  }
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) { toast("This browser cannot record audio."); return; }
  // The box's own words come back when the mic is done (the page may
  // have renamed brAIn in them since it loaded).
  $("#chatInput").dataset.placeholder = $("#chatInput").placeholder;
  chatMic.state = "starting";
  micPaint();
  // Created inside the tap: iOS will not start an audio context made after
  // the activation ran out.
  try { chatMic.ctx = new AC(); } catch (e) {
    chatMic.state = "idle"; micPaint(); toast("This browser cannot record audio."); return;
  }
  if (chatMic.ctx.resume) { try { chatMic.ctx.resume(); } catch (e) { /* later */ } }
  navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  }).then((stream) => {
    if (chatMic.state !== "starting") { stream.getTracks().forEach((t) => t.stop()); return; }
    const m = chatMic;
    m.stream = stream;
    m.chunks = [];
    m.src = m.ctx.createMediaStreamSource(stream);
    m.node = m.ctx.createScriptProcessor(4096, 1, 1);
    const inRate = m.ctx.sampleRate;
    m.node.onaudioprocess = (e) => {
      if (m.state !== "on") return;
      const pcm = micPcm16(e.inputBuffer.getChannelData(0), inRate);
      if (pcm.length) m.chunks.push(pcm);
    };
    m.src.connect(m.node);
    m.node.connect(m.ctx.destination);  // a ScriptProcessor runs only when connected
    m.state = "on";
    m.started = Date.now();
    m.tick = setInterval(micPaint, 500);
    m.stopTimer = setTimeout(() => { if (m.state === "on") micFinish(); }, MIC_MAX_MS);
    micPaint();
  }, (err) => {
    micRelease();
    chatMic.state = "idle";
    micPaint();
    const name = err && err.name;
    toast(name === "NotAllowedError" || name === "SecurityError"
      ? "Microphone access was refused. Allow it for Home Assistant (in the Companion app: its microphone permission)."
      : "No microphone could be opened.");
  });
}

$("#chatMic").addEventListener("click", () => {
  if (chatMic.state === "idle") micStart();
  else if (chatMic.state === "on") micFinish();
  else if (chatMic.state === "starting") { micRelease(); chatMic.state = "idle"; micPaint(); }
});
$("#chatStop").addEventListener("click", async () => {
  // Stopping is taking over: what was queued comes back to the box.
  chatQueueToComposer();
  try { await api("api/chat/stop", { method: "POST", body: JSON.stringify(chatWho()) }); }
  catch (e) { toast(e.message); }
});

$("#chatNew").addEventListener("click", async () => {
  if (chatState.session === "classic") { openInTerminal({}); return; }
  // Not "this is cleared and Claude forgets": Claude Code keeps the
  // conversation on disk and it stays in the list, so the honest cost is
  // that the next thing you say starts a separate one.
  // From the list page there is nothing on screen to leave, so nothing to
  // confirm.
  if (!askOnList() && chatLog().childElementCount && !window.confirm(
    "Start a new chat? This one is kept — you can reopen it from your "
    + "chats.")) return;
  try { await chatNewHere(); }
  catch (e) { toast(e.message); return; }
  askShow("chat");
  refreshChatRail();
});

// ------------------------------------------------- what sending will do
//
// The line above the message box. A conversation whose process the cap
// paused, one whose context Claude Code no longer holds, and a live one
// look identical from the transcript alone — and the moment that matters
// is the one just before Send. So the server says which it is
// (`composer_state`, the same derivation every row in the rail gets) and
// this draws the sentence and the ONE control that fits it. Nothing here
// decides a state: the two local flips below (a `state` event landing
// before the `sessions` event that follows it) only ever move between
// "answering" and "live", and the server's next word replaces them.
const COMPOSER_LOCAL = {
  answering: { state: "answering", label: "Answering…", hint: "Claude is answering" },
  live: { state: "live", label: "Live", hint: "Ready" },
};
// No control for either kind of pause: sending is what picks a paused
// conversation back up, so a "Resume now" beside the box was a second
// button for what Send already does. A plain pause says nothing at all;
// a cap's pause keeps its sentence, because it says what sending costs.
const COMPOSER_ACTION = {
  live: "New chat",
  answering: "Stop",
  needs_ok: "",
  paused: "",
  paused_room: "",
  context_lost: "Start fresh",
  record: "Ask about it",
};

function composerCurrent() {
  if (chatState.record) return { state: "record", ...composerRecordText() };
  return chatState.composer || COMPOSER_LOCAL.live;
}

function composerRecordText() {
  // The record's hint is the server's wording for the state, when a
  // snapshot has ever carried one; the record itself only names the run.
  return { label: "Record",
           hint: "A card run, shown to be read. It cannot be continued" };
}

function renderComposerState() {
  const host = $("#chatState");
  if (!host) return;
  const cs = composerCurrent();
  // A fresh chat with nothing in it says nothing: "Ready · New chat" on
  // an empty conversation offers a no-op (the server reuses the empty
  // session), and the line costs 44px that a 320px phone does not have.
  // Every other state is worth its sentence whatever is on screen.
  const blank = (cs.state === "live" && !chatState.record
    && chatLog().childElementCount === 0)
    // A state with nothing to say (a plain pause) says nothing.
    || (!cs.label && !cs.hint && !COMPOSER_ACTION[cs.state]);
  host.classList.toggle("hidden", blank);
  host.dataset.state = cs.state || "";
  host.querySelector(".cs-pill").textContent = cs.label || "";
  host.querySelector(".cs-text").textContent = cs.hint || "";
  const act = $("#chatStateAct");
  act.textContent = COMPOSER_ACTION[cs.state] || "";
  act.classList.toggle("primary", cs.state === "context_lost");
  chatComposerTick();
}

// The elapsed seconds on "Claude is answering", kept by the same 1s tick
// as the status line in the log — one clock, two readouts.
function chatComposerTick() {
  const host = $("#chatState");
  if (!host || host.dataset.state !== "answering") return;
  const cs = composerCurrent();
  const s = chatState.busyStart
    ? Math.round((Date.now() - chatState.busyStart) / 1000) : 0;
  host.querySelector(".cs-text").textContent =
    (cs.hint || "Claude is answering") + (s >= 1 ? ` · ${s} s` : "");
}

// A `state` event: busy is answering, and ready after answering is live.
// Anything historical (paused, context lost) is left for the server's
// `sessions` event, which follows every state change and carries the
// derived answer — this only bridges the gap for a chat the CLI has not
// named yet, which `sessions` skips.
function chatComposerOnState(runState) {
  const was = (chatState.composer || {}).state;
  if (runState === "busy") {
    if (was !== "answering" && was !== "needs_ok") {
      chatState.composer = COMPOSER_LOCAL.answering;
    }
    if (!chatState.busyStart) chatState.busyStart = Date.now();
  } else if (was === "answering" || was === "needs_ok") {
    chatState.composer = COMPOSER_LOCAL.live;
  }
  renderComposerState();
}

function chatComposerFromSessions(rows) {
  const mine = rows.find((s) => s.attached && s.row_state);
  if (mine) chatState.composer = mine.row_state;
  renderComposerState();
}

$("#chatStateAct").addEventListener("click", () => {
  const state = composerCurrent().state;
  if (state === "answering") $("#chatStop").click();
  else if (state === "live") $("#chatNew").click();
  else if (state === "context_lost") startFresh();
  else if (state === "record") askAboutRecord();
});

// Start fresh: the new-chat path without its confirm. The confirm asks
// whether you are sure about leaving a conversation Claude still holds,
// and this one it does not.
async function startFresh() {
  try { await chatNewHere(); }
  catch (e) { toast(e.message); }
  refreshChatRail();
}

// A new conversation for THIS viewer (its own empty one reused), and the
// stream moved onto it by its key rather than by a broadcast.
async function chatNewHere() {
  const out = await chatSwitching(() => api("api/chat/new", {
    method: "POST", body: JSON.stringify(chatWho()) }));
  if (out && out.key) {
    chatReconnect(out.key, out.session_id);
    // The chat just left may still be answering; that was ITS turn. The new
    // one has none, and a "busy" carried over would make chatSend drop the
    // first message until the new stream's snapshot said otherwise.
    if (chatState.runState === "busy") chatSetState("idle");
  }
  return out;
}

// Ask about it: a record cannot be continued, so the honest offer is a
// NEW conversation with the record quoted into the composer — pre-filled
// and never sent, because what you want to ask about it is yours to type.
async function askAboutRecord() {
  const rec = chatState.record;
  if (!rec) return;
  closeBox("#convViewModal");
  chatState.record = null;
  try { await chatNewHere(); }
  catch (e) { toast(e.message); return; }
  refreshChatRail();
  const input = $("#chatInput");
  const quoted = (rec.text || "").trim();
  input.value = `About the run ${rec.title} (${rec.id}): `
    + (quoted ? `\n\n> ${quoted.split("\n").join("\n> ")}\n\n` : "");
  chatGrow();
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  renderComposerState();
}

$("#convViewAsk").addEventListener("click", askAboutRecord);

document.querySelectorAll(".chatseeds .seed").forEach((btn) =>
  btn.addEventListener("click", () => {
    // A seed with a blank in it fills the box and waits for the blank.
    if (btn.dataset.fill) {
      const input = $("#chatInput");
      input.value = btn.dataset.fill;
      chatGrow();
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
      return;
    }
    chatSend(btn.textContent);
  }));

// --------------------------------------------------- the finding on trial
//
// A discussion is about one finding, and the decisions about that finding
// have to be reachable from inside it. Otherwise agreeing to a fix at the
// end of a conversation means going back to the other tab and finding the
// card again, which is where a decision goes to die.
//
// It follows the conversation on screen: the snapshot says which card the
// conversation is about (`finding_ts`, kept in the transcript's own meta),
// so reopening a discussion from the list brings its card back with it,
// and opening any other conversation takes it away.

function setChatFinding(f) {
  chatState.finding = f || null;
  const bar = $("#chatFinding");
  // The strip is one element reused for every finding, unlike the cards,
  // which are rebuilt. A reason box left open on the one you just settled
  // would greet the next one with its buttons hidden.
  const openNote = bar.querySelector(".findnote");
  if (openNote) openNote.remove();
  const acts = bar.querySelector(".cfacts");
  if (acts) acts.classList.remove("hidden");
  bar.classList.toggle("hidden", !f);
  renderChatHead();
  if (!f) return;
  $("#chatFindingText").textContent = cardTitleOf(f);
  $("#chatFindingFix").classList.toggle("hidden", !f.fixable);
}

// What a card is called on Today: a Resident case leads with its claim,
// a check's row with its sentence.
function cardTitleOf(f) {
  return String((f && (f.claim || f.text)) || "");
}

// The snapshot's word on which card this conversation is about. A card
// that has since been settled is no longer a decision, so the strip stays
// down for it — the conversation is still there to read.
async function restoreChatFinding(ts) {
  if (ts === undefined) ts = chatState.findingTs;
  chatState.findingTs = Number(ts) || 0;
  if (!chatState.findingTs) { setChatFinding(null); return; }
  const want = chatState.findingTs;
  const find = () => (state.findings || []).find((x) => Number(x.ts) === want);
  if (find()) { setChatFinding(find()); return; }
  // The list may not be loaded yet on a cold start — fetch it once.
  try {
    takeFindings(await api("api/findings"));
  } catch (e) { /* the strip simply stays down */ }
  if (chatState.findingTs !== want) return;   // moved on meanwhile
  setChatFinding(find() || null);
}

// "Show this card": Today, scrolled to the card the conversation is about.
// The feed draws its cards after its own fetch, so this waits for the card
// rather than for a fixed time; a card that has gone (settled, cleared)
// just leaves Today open, which is where it would have been.
function showCardOnToday(ts) {
  switchView("findings");
  let tries = 0;
  const look = () => {
    const card = document.querySelector(`[data-case-id="f:${ts}"]`)
      || document.querySelector(`[data-ts="${ts}"]`);
    if (card) {
      card.scrollIntoView({ block: "center" });
      card.classList.add("cardflash");
      setTimeout(() => card.classList.remove("cardflash"), 2400);
    } else if (++tries < 20) {
      setTimeout(look, 150);
    }
  };
  look();
}

$("#chatFindingText").addEventListener("click", () => {
  if (chatState.finding) showCardOnToday(chatState.finding.ts);
});

async function chatFindingAction(verb, done, note, extraBtns, extra) {
  const f = chatState.finding;
  if (!f) return;
  const btns = [...$("#chatFinding").querySelectorAll("button")]
    .concat(extraBtns || []);
  await findAction(f, verb, done, btns, note, extra);
  // Settled: the discussion can carry on, but it is no longer a decision
  // waiting on you, so the bar goes.
  setChatFinding(null);
}

$("#chatFindingClose").addEventListener("click", () => setChatFinding(null));
// Fix opens the same box the card does, holding the card's suggestion, and
// sends what is in it as the agreed change. It buys the read-only plan, so
// the toast says that rather than announcing a change nothing has made —
// and it names where the steps land, because this strip closes on the press
// and the plan is on the card.
$("#chatFindingFix").addEventListener("click", () => openNoteForm(
  $("#chatFinding"), $("#chatFinding").querySelector(".cfacts"),
  (change, formBtns) => chatFindingAction("fix",
    "Working out the change — the steps land on the card in Today",
    "", formBtns, change ? { change } : null),
  fixBoxOptions({}, (chatState.finding || {}).fix)));
$("#chatFindingDone").addEventListener("click", () => openNoteForm(
  $("#chatFinding"), $("#chatFinding").querySelector(".cfacts"),
  (note, formBtns) => chatFindingAction(
    "done",
    note ? "Fixed — that's gone into memory" : "Fixed — written into memory",
    note, formBtns),
  {
    hint: "What did you do? Optional — it goes into memory with the fix, so "
      + "brAIn knows how this house works next time.",
    placeholder: "Replaced the CR2032 — it's a 3-monthly job on that one.",
    send: "Done",
  }));
// The same ending as the card's, and it asks the same question — the strip
// exists so you don't have to go back to the tab to decide, and an ending
// that quietly dropped the reason would make going back the better option.
// Explaining it to Claude in the chat is not the same thing: that reaches
// this conversation, and the note reaches every future one.
$("#chatFindingWrong").addEventListener("click", () => openNoteForm(
  $("#chatFinding"), $("#chatFinding").querySelector(".cfacts"),
  (note, formBtns) => chatFindingAction(
    "wrong",
    note ? "Noted — brAIn will take that into account"
         : "Noted — brAIn won't raise it again",
    note, formBtns),
  {
    hint: "What's brAIn got wrong? Optional — it goes into memory and into "
      + "what the next analysis knows about your house.",
    placeholder: "That sensor always reads on — it's not stuck.",
    send: "Send",
  }));
$("#chatFindingLater").addEventListener("click", (ev) => {
  const f = chatState.finding;
  if (!f) return;
  openSnoozePop(ev.currentTarget, f, [ev.currentTarget]);
});

// ------------------------------------------------- settling it from the chat
//
// The strip above the composer carries the four endings a finding always
// has; this carries the one the CONVERSATION arrived at. Discussing a
// finding is how you work out what to actually do about it, and until now
// that answer had nowhere to go but a reason box you had to retype it into.
//
// Claude offers them by calling `offer_resolutions`, which changes nothing:
// the panel reads the call off the stream it was already reading and draws
// the buttons. Three rules make that safe to press.
//
// The PRESS is the consent — nothing is settled until one happens, and it
// goes to the same route the tab's own buttons use. The LABEL is the record:
// one string, the button and the note it writes, so nothing is recorded that
// a person did not read first. And no resolution TOUCHES the house: the
// verbs are the three that record a decision, so the worst a mis-tap can do
// is settle a finding, which the toast's Undo takes back whole. "Fix it" is
// deliberately not offerable here — it is the one button that sends Claude
// at the house, it stays on the strip where it is pressed deliberately, and
// it does not end a finding anyway.
//
// What each press DOES is written beside it rather than left to the label,
// because "Replace the CR2032" and "Replaced the CR2032" are one word apart
// and land in different places.
const RESOLUTION_KINDS = {
  done: {
    does: "Marks it fixed, and puts that into memory",
    toast: "Fixed — that's gone into memory",
  },
  todo: {
    does: "Adds it to your to-do list; memory waits until you tick it off",
    toast: "On your to-do list",
  },
  wrong: {
    does: "Tells brAIn it has misread your house, so it stops reporting it",
    toast: "Noted — brAIn won't raise it again",
  },
  // Not an ending: the card keeps the finding and takes this sentence as
  // "What you'd need to do". The consequence line has to say that the
  // finding stays, because the three rows beside it all take it away.
  advice: {
    does: "Puts this on the card as what to do — the finding stays open",
    toast: "Updated what to do on the card",
  },
  // The change the conversation agreed, made the way every change on a
  // card is made: a read-only plan of exactly this, which waits on the
  // card for Apply, and then an Undo. The conversation itself does not
  // act — that is what makes it a conversation rather than a side door.
  plan: {
    does: "brAIn works out exactly this change for you to read — nothing "
      + "changes until you press Apply on the card",
    toast: "Working out exactly that — the steps land on the card, and "
      + "nothing changes until you press Apply",
  },
};

function chatResolutionsNode(ev) {
  const box = el("div", "chatres");
  box.appendChild(el("div", "creshead", "How this could end"));
  const body = el("div", "cresbody");
  box.appendChild(body);
  const options = (ev.options || []).filter((o) => RESOLUTION_KINDS[o.verb]);

  // Whether there is anything to press is DERIVED, never remembered: the
  // transcript replays this card after a reload, and by then the finding may
  // have been settled here, on the Findings tab, or from a phone. Reading
  // the list each paint is what makes those agree — and a card offering to
  // settle something that is already gone is the one thing it must not do.
  const paint = () => {
    body.textContent = "";
    const chose = chatState.chosen[ev.id];
    if (chose) {
      body.appendChild(el("p", "cresnote", `You chose: ${chose}`));
      return;
    }
    if (!ev.finding_ts) {
      body.appendChild(el("p", "cresnote", "This conversation isn't about a "
        + "finding, so there is nothing here to settle."));
      return;
    }
    const f = (state.findings || []).find((x) => x.ts === ev.finding_ts);
    if (!f) {
      body.appendChild(el("p", "cresnote", "That finding has been settled "
        + "already, so there is nothing left to press."));
      return;
    }
    options.forEach((option) => {
      // The row IS the button, with what it does inside it — the question
      // card's own shape, for the question card's own reason: what a press
      // means is half the value of an option, and it must be inside the
      // thing you press rather than beside it.
      const btn = el("button", "cresopt");
      btn.appendChild(el("span", "creslabel", option.label));
      btn.appendChild(el("span", "cresdoes", RESOLUTION_KINDS[option.verb].does));
      body.appendChild(btn);
      btn.addEventListener("click", () => chooseResolution(
        ev, option, f, [...body.querySelectorAll("button")], paint));
    });
  };
  paint();
  return box;
}

async function chooseResolution(ev, option, finding, btns, paint) {
  const spec = RESOLUTION_KINDS[option.verb];
  if (!spec) return;
  if (option.verb === "plan") {
    // Not an ending either: the row moves to `planning`, and the plan
    // lands on its card. The press is Fix it's own route with the agreed
    // change as the run's brief — one plan path, whichever surface asked.
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(`api/finding/${finding.ts}/fix`, {
        method: "POST", body: JSON.stringify({ change: option.label }) });
      takeFindings(data);
      syncFeed();
      renderFindings();
      refreshStatus().catch(() => {}); fastPoll();
      toast(spec.toast);
      chatState.chosen[ev.id] = option.label;
      paint();
    } catch (e) {
      toast(e.message);
      btns.forEach((b) => { b.disabled = false; });
    }
    return;
  }
  if (option.verb === "advice") {
    // The one press here that ends nothing: the sentence goes onto the
    // card and the finding stays, so the strip stays too and the card
    // records the choice without reading the list for the row's absence.
    btns.forEach((b) => { b.disabled = true; });
    try {
      const data = await api(`api/finding/${finding.ts}/advice`, {
        method: "POST", body: JSON.stringify({ fix: option.label }) });
      takeFindings(data);
      renderFindings();
      toast(spec.toast);
      chatState.chosen[ev.id] = option.label;
      paint();
    } catch (e) {
      toast(e.message);
      btns.forEach((b) => { b.disabled = false; });
    }
    return;
  }
  await findAction(finding, option.verb, spec.toast, btns, option.label,
                   option.verb === "todo" ? { fix: option.label } : null);
  // findAction reports its own failures and re-enables the row, so success
  // is read the way the paint reads it: the row is gone from the list. A
  // refused press (a full to-do list) leaves the buttons exactly as they
  // were, which is what lets somebody press a different one.
  if ((state.findings || []).some((x) => x.ts === finding.ts)) return;
  chatState.chosen[ev.id] = option.label;
  // Settled: it is no longer a decision waiting on you, so the strip goes
  // the same way it does when the strip's own buttons are pressed.
  if (chatState.finding && chatState.finding.ts === finding.ts) {
    setChatFinding(null);
  }
  paint();
}

// ------------------------------------------------------- conversations
//
// The list is Claude Code's, not ours: it files every conversation under
// the working directory, and both faces of this tab stand in /config. So a
// session started in the classic terminal is here beside one started in the
// chat, and picking either replays it into this pane and carries on.
//
// It opens on YOUR conversations. The same store holds every run the
// add-on makes there — voice, the automation listener, the memory pass,
// the Resident, card and fix runs — and those are reached from the pills
// under the list's head (`api/chat/conversations?source=…`), one kind at a
// time, so your own chats are never buried under machine prompts and the
// machines' are one press away rather than inside ⚙. The kind you picked
// is remembered; the server only offers kinds that have actually run here.

// What a conversation row says about itself: a word only when the chat is
// doing something or waiting on a person, from its `row_state`, which the
// server derives once for the rail, the composer line and the resume route
// alike. "Answering…" is a background fact and stays quiet; "Needs your OK"
// is the loudest, because the approval card behind it declines itself if
// nobody comes. Every other state draws nothing on the row (#1302): a live
// but idle process, a pause, a pause to make room, lost context and a
// record each said the same word on row after row — five "Live" pills over
// five chats nobody was using told a person nothing — and the composer line
// says the ones worth knowing once the chat is open. An older chat shows
// only its age.
//
// The stream's listing wins over the fetched row: it is refreshed the
// moment anything moves, where the row is as old as the last request.
const CONV_PILLS = {
  answering: "crbusy",
  needs_ok: "crask",
};

function convRowState(row) {
  const pushed = chatState.liveSessions[row.id];
  if (pushed && pushed.row_state) return pushed.row_state;
  if (row.row_state) return row.row_state;
  // A row from before the server said: the three flags it did carry.
  const live = pushed || (row.live ? { busy: row.busy, needs_ok: row.needs_ok } : null);
  if (row.view_only) return { state: "record", label: "Record" };
  if (!live) return { state: "paused", label: "" };
  if (live.needs_ok) return { state: "needs_ok", label: "Needs your OK" };
  if (live.busy) return { state: "answering", label: "Answering…" };
  return { state: "live", label: "Live" };
}

function convMark(row) {
  const rs = convRowState(row);
  const cls = CONV_PILLS[rs.state];
  if (!cls || !rs.label) return null;
  return el("span", cls, rs.label);
}

// Which kind of conversation the list shows: "you" (the default), or one
// of the background faces the server names in `sources`.
const CONV_SOURCE_KEY = "brain.ask.source";
chatState.convSource = prefGet(CONV_SOURCE_KEY) || "you";
chatState.convSources = [];

// A page at a time (#1919): the list opens on the newest 30, and "Show
// older" asks for the next 30 on top, so last month is one press away
// rather than off the end of a list that stopped at 30.
const CONV_PAGE = 30;
chatState.convLimit = CONV_PAGE;
chatState.convMore = false;

function convQuery() {
  return `api/chat/conversations?source=${encodeURIComponent(chatState.convSource || "you")}`
    + `&limit=${chatState.convLimit || CONV_PAGE}`;
}

// A row's ⋯. One item today — Delete — and a menu rather than a ✕ on every
// row: a column of ✕s is a column of the most destructive control in the
// list, each one the width of a thumb from the row it would delete. The
// row itself is a button, so this cannot be its child; the wrapper the
// caller puts both in is what keeps them siblings.
function convRowMenu(c) {
  const more = el("button", "crmore");
  more.type = "button";
  more.setAttribute("aria-label", "More for this chat");
  more.setAttribute("aria-haspopup", "true");
  more.innerHTML = '<svg viewBox="0 0 24 24" class="ico" aria-hidden="true">'
    + '<circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/>'
    + '<circle cx="19" cy="12" r="1.6"/></svg>';
  more.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (chipPopFor === more) { closeChipPop(); return; }
    closeChipPop();
    setChipPop(more, "", '<div class="cardmenu">'
      + '<button class="cardmenuitem crmenudel" type="button">'
      + '<span class="cmtext"><b>Delete</b>'
      + '<small>You can undo it for a few minutes</small></span></button></div>');
    $("#chipPop").querySelector(".crmenudel").addEventListener("click", () => {
      closeChipPop();
      deleteConversation(c, more);
    });
  });
  return more;
}

// Deleting hands back an undo token and the toast grows the button, same as
// every other press that takes something away.
async function deleteConversation(c, btn) {
  if (btn) btn.disabled = true;
  const remove = () => api(
    `api/chat/conversation/${encodeURIComponent(c.id)}/delete`,
    { method: "POST" });
  try {
    let out;
    try {
      out = await remove();
    } catch (e) {
      // The server refuses to delete a conversation something is
      // holding open — deleting the ground a live session stands on
      // either kills it or quietly forks it. A refusal with no way to
      // satisfy it is a dead end, so this offers the way: close the
      // session, then delete. Never silently, because closing one that
      // is mid-answer loses the answer.
      if (!/close it first/.test(e.message)) throw e;
      if (!window.confirm(
        "That conversation still has a live Claude session. Close it and "
        + "delete? Anything it is still writing is lost.")) {
        if (btn) btn.disabled = false;
        return;
      }
      await api(`api/chat/session/${encodeURIComponent(c.id)}/close`,
                { method: "POST" });
      // Closing the one on screen lands this viewer on a fresh chat.
      if (c.id === chatState.sessionId) chatReconnect(null, null);
      out = await remove();
    }
    toast("Conversation deleted", out.undo);
    refreshConversationLists();
  } catch (e) {
    if (btn) btn.disabled = false;
    toast(e.message);
  }
}

// The one list, wherever it is on screen.
function refreshConversationLists() {
  refreshChatRail();
}

// The list: a rail beside the transcript on a wide screen, and the page Ask
// opens on below that (`askShow`). A conversation started in the classic
// terminal shows up here too.
//
// Only fetched when the list is actually on screen: in a narrow transcript
// it is `display: none`, and a list nobody can see is not worth a request
// on every tab switch.
function railVisible() {
  const rail = $("#chatRail");
  return !!rail && getComputedStyle(rail).display !== "none";
}

async function refreshChatRail() {
  if (!railVisible()) return;
  try {
    const data = await api(convQuery());
    chatState.convLoad = "ok";
    chatState.convs = data.conversations || [];
    chatState.convMore = data.more === true;
    chatState.termWindows = data.terminal || [];
    chatState.convSources = data.sources || [];
  } catch {
    // Transient: the rail keeps whatever it last showed. A list that has
    // never landed says so under the welcome rather than nothing at all,
    // with a Try again, and asks again by itself a few times.
    if (chatState.convLoad !== "ok") {
      chatState.convLoad = "failed";
      renderChatRail();
      convRetryLater();
    }
    return;
  }
  chatState.convRetries = 0;
  // A kind remembered from a visit when it had runs, and none now (the
  // store prunes): back to your chats rather than an empty list with no
  // pill lit to explain it.
  if (chatState.convSource !== "you"
      && !chatState.convSources.some((o) => o.id === chatState.convSource)) {
    pickConvSource("you");
    return;
  }
  renderConvKinds();
  renderChatRail();
  renderChatHead();
  // Nothing anybody has asked yet, and nothing brAIn ran either: on a phone
  // the list page would be "No chats yet." and a press before anybody could
  // type, so Ask opens on the message box instead.
  const empty = chatState.convSource === "you" && !chatState.convs.length
    && !chatState.convSources.some((o) => o.id !== "you" && o.count);
  document.body.classList.toggle("ask-empty", empty);
  if (empty && askOnList()) askShow("chat");
}

function pickConvSource(id) {
  chatState.convSource = id;
  chatState.convFilterOpen = false;
  chatState.convLimit = CONV_PAGE;
  chatState.convMore = false;
  prefSet(CONV_SOURCE_KEY, id);
  chatState.convs = [];
  renderConvKinds();
  renderChatRail();
  refreshChatRail();
}

// The pills: Chats first, then every background face that has run here,
// each with its count. A house where nothing but you has driven Claude
// gets no pill row at all — one pill is a label, not a choice.
function renderConvKinds() {
  const host = $("#chatRailKinds");
  if (!host) return;
  const kinds = chatState.convSources.filter((o) => o.id === "you" || o.count);
  const current = kinds.find((o) => o.id === chatState.convSource);
  const title = $("#chatRailTitle");
  if (title) {
    title.textContent = !current || current.id === "you" ? "Your chats" : current.label;
  }
  const hint = $("#chatRailHint");
  if (hint) {
    const blurb = current && current.id !== "you" ? current.blurb || "" : "";
    hint.textContent = blurb ? blurb.charAt(0).toUpperCase() + blurb.slice(1) : "";
    hint.hidden = !blurb;
  }
  host.textContent = "";
  // One "Filter" line stands for the whole row of kinds and their counts:
  // it says which kind is showing, and the pills open under it on a press.
  const filter = $("#chatRailFilter");
  const open = chatState.convFilterOpen === true && kinds.length > 1;
  host.hidden = kinds.length < 2 || !open;
  if (filter) {
    filter.hidden = kinds.length < 2;
    filter.textContent = "";
    filter.appendChild(el("span", "crfilterlabel", "Filter"));
    filter.appendChild(el("span", "crfiltercur",
      current ? `${current.label} ${current.count}` : ""));
    filter.appendChild(el("span", "crfilterchev", ""));
    filter.setAttribute("aria-expanded", open ? "true" : "false");
    filter.onclick = () => { chatState.convFilterOpen = !open; renderConvKinds(); };
  }
  if (host.hidden) return;
  kinds.forEach((o) => {
    const on = o.id === chatState.convSource;
    const b = el("button", "pill crkind" + (on ? " active" : ""));
    b.type = "button";
    b.dataset.source = o.id;
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.appendChild(document.createTextNode(o.label));
    b.appendChild(el("span", "pillcount", String(o.count)));
    if (o.blurb) b.title = o.blurb;
    b.addEventListener("click", () => { if (!on) pickConvSource(o.id); });
    host.appendChild(b);
  });
  // On a phone the kinds are a strip: bring the chosen one into view,
  // moving the strip only (never the page).
  const on = host.querySelector(".pill.active");
  if (on && host.scrollWidth > host.clientWidth) {
    const hr = host.getBoundingClientRect();
    const r = on.getBoundingClientRect();
    if (r.left < hr.left || r.right > hr.right) host.scrollLeft += r.left - hr.left - 12;
  }
}

// The chats are files on the house (Claude Code's own conversation store);
// only the listing of them failed. Said in one plain sentence with a Try
// again, and asked again by itself on a growing wait: a line with no way
// forward read as chats lost. The reason is never pasted in — the server's
// words are written for whoever reads its log (one named which callers may
// read past conversations), not for the person at the page.
const CONV_RETRY_MS = [4000, 15000, 60000];
function convRetryLater() {
  const n = chatState.convRetries || 0;
  if (n >= CONV_RETRY_MS.length) return;
  chatState.convRetries = n + 1;
  clearTimeout(chatState.convRetryTimer);
  chatState.convRetryTimer = setTimeout(() => {
    if (chatState.convLoad === "failed") refreshChatRail();
  }, CONV_RETRY_MS[n]);
}

function convLoadFailed() {
  const box = el("div", "crempty crfailed");
  box.appendChild(el("p", null,
    "Your earlier chats could not be loaded just now, but they are safe."));
  const again = el("button", "btn small", "Try again");
  again.type = "button";
  again.addEventListener("click", async () => {
    again.disabled = true;
    again.textContent = "Trying…";
    chatState.convRetries = 0;
    await refreshChatRail();
    // An answer either way draws the list or this line afresh; a press
    // that reached nothing gives the button back.
    if (again.isConnected) {
      again.disabled = false;
      again.textContent = "Try again";
    }
  });
  box.appendChild(again);
  return box;
}

// The list's groups, in order: "Live now" (it is answering, waiting on an
// OK, or a terminal window has it; an idle process is not news), then
// Today, Yesterday, This week, and each older month by its name. The server
// sends newest first, so each group keeps that order.
function convIsLive(c) {
  if (c.terminal) return true;
  const st = convRowState(c).state;
  return st === "answering" || st === "needs_ok";
}

function convDay(ts) {
  if (!ts) return "Earlier";
  const d = new Date(ts * 1000);
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const day = 86400 * 1000;
  if (d >= start) return "Today";
  if (d >= new Date(start.getTime() - day)) return "Yesterday";
  if (d >= new Date(start.getTime() - 6 * day)) return "This week";
  return d.toLocaleDateString([], d.getFullYear() === start.getFullYear()
    ? { month: "long" } : { month: "long", year: "numeric" });
}

function convGroups(convs) {
  const out = [];
  const add = (label, c) => {
    const last = out[out.length - 1];
    if (last && last.label === label) last.rows.push(c);
    else out.push({ label, rows: [c] });
  };
  convs.filter(convIsLive).forEach((c) => add("Live now", c));
  convs.filter((c) => !convIsLive(c)).forEach((c) => add(convDay(c.modified), c));
  return out;
}

// The welcome a new chat opens on (`#chatEmpty`), at the top of the list
// page too (#1989): below the rail's breakpoint Ask opens on the list, and
// a list of nothing over the message box said neither what Ask is for nor
// whether the chats had failed to load. One copy of the words, cloned; a
// starter question here starts a new chat the way the box under it does.
let chatRailWelcome = null;
function railWelcome() {
  if (chatRailWelcome) return chatRailWelcome;
  const src = $("#chatEmpty");
  if (!src) return null;
  const w = src.cloneNode(true);
  w.removeAttribute("id");
  w.className = "chatempty crwelcome";
  // The composer's own hint (its slash commands) belongs under the box
  // that takes them, not on the page that opens Ask.
  w.querySelectorAll(".chattip").forEach((n) => n.remove());
  w.querySelectorAll(".seed").forEach((btn) => btn.addEventListener("click", () => {
    const box = $("#chatRailInput");
    box.value = btn.dataset.fill || btn.textContent;
    if (btn.dataset.fill) {
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
      return;
    }
    $("#chatRailForm").requestSubmit();
  }));
  chatRailWelcome = w;
  return w;
}

function renderChatRail() {
  const list = $("#chatRailList");
  if (!list) return;
  list.textContent = "";
  // The list could not be read: said first, over the welcome, so its Try
  // again is on screen above the message box on a phone rather than under
  // it at the foot of the starters.
  const failed = !chatState.convs.length && chatState.convLoad === "failed";
  if (failed) list.appendChild(convLoadFailed());
  const welcome = chatState.convSource === "you" ? railWelcome() : null;
  if (welcome) list.appendChild(welcome);
  // The list has not landed yet (a large house takes a while to list), or
  // could not be read: the welcome and its starters are the page (#2077),
  // never a heading over an empty screen, and never "No chats yet" before
  // anybody knows that.
  if (!chatState.convs.length && chatState.convLoad !== "ok") return;
  if (!chatState.convs.length && chatState.convSource !== "you") {
    list.appendChild(el("div", "crempty", "None kept."));
    return;
  }
  if (!chatState.convs.length) {
    // The welcome above is the way to start one, starters and all; a second
    // "Ask" under it would be the same press twice.
    if (welcome) return;
    const empty = el("div", "crempty");
    empty.appendChild(el("p", null, "No chats yet."));
    // On the list page this is the whole screen, so the way to start one
    // is on it rather than only in the corner.
    const start = el("button", "btn small primary", "Ask");
    start.type = "button";
    start.addEventListener("click", () => $("#chatNew").click());
    empty.appendChild(start);
    list.appendChild(empty);
    return;
  }
  // Live chats first, under their own heading, then the rest under the day
  // they were last spoken in (#1119): a flat list of forty titles had no
  // sense of which were going and which were last month's.
  let heading = null;
  convGroups(chatState.convs).forEach(({ label, rows }) => rows.forEach((c) => {
    if (label !== heading) {
      heading = label;
      list.appendChild(el("h3", "crday", label));
    }
    // The one you are in is marked rather than hidden: a list that silently
    // omits the current item makes you wonder where it went. On the list
    // page it is also the way back into it.
    const here = !!chatState.sessionId && c.id === chatState.sessionId;
    const row = el("div", "crrow");
    const btn = el("button", "critem" + (here ? " active" : ""));
    btn.type = "button";
    btn.appendChild(el("span", "ctitle", c.title));
    const foot = el("div", "crfoot");
    const mark = c.terminal ? el("span", "crlive", "In the terminal") : convMark(c);
    if (mark) foot.appendChild(mark);
    foot.appendChild(el("span", "cwhen", c.age));
    btn.appendChild(foot);
    if (here) btn.setAttribute("aria-current", "true");
    if (c.view_only) {
      // A card or fix run: a record to read, never a place to type.
      btn.addEventListener("click", () => viewConversation(c));
    } else if (c.terminal && chatState.session !== "classic") {
      // A terminal window is running it: a second process would fork it,
      // so the row takes you to that window instead.
      btn.addEventListener("click", () => openTerminalWindow(c.terminal.window_id));
    } else if (chatState.session === "classic") {
      // Claude Code's own terminal: the conversation opens in a new window
      // there, resumed, and whatever the terminal was doing stays put.
      btn.addEventListener("click", () => openInTerminal({ session_id: c.id }));
    } else if (here) {
      btn.addEventListener("click", () => askShow("chat"));
    } else {
      btn.addEventListener("click", () => resumeConversation(c));
    }
    row.appendChild(btn);
    // Card and fix runs live in the engine's own store, which this list's
    // delete cannot reach.
    if (!c.view_only) row.appendChild(convRowMenu(c));
    list.appendChild(row);
  }));
  // brAIn's terminal windows on a conversation the list has no row for
  // yet (one a card's Ask started there): Claude processes too, so they
  // are listed rather than running out of sight.
  const listed = new Set(chatState.convs.map((c) => c.id));
  (chatState.termWindows || [])
    .filter((w) => !w.session_id || !listed.has(w.session_id))
    .forEach((w) => {
      const row = el("div", "crrow");
      const btn = el("button", "critem");
      btn.type = "button";
      btn.appendChild(el("span", "ctitle", "A conversation in the terminal"));
      const foot = el("div", "crfoot");
      foot.appendChild(el("span", "crlive", "In the terminal"));
      btn.appendChild(foot);
      btn.addEventListener("click", () => openTerminalWindow(w.window_id));
      row.appendChild(btn);
      list.appendChild(row);
    });
  // Older conversations, a page more per press; the list keeps its place
  // because the new rows arrive under the ones already read.
  if (chatState.convMore) {
    const older = el("button", "btn ghost crolder", "Show older chats");
    older.type = "button";
    older.addEventListener("click", () => {
      older.disabled = true;
      chatState.convLimit = (chatState.convLimit || CONV_PAGE) + CONV_PAGE;
      refreshChatRail();
    });
    list.appendChild(older);
  }
}

$("#chatRailNew").addEventListener("click", () => $("#chatNew").click());

// The list page's message box: what was typed opens a new chat and is its
// first message. The text stays in the box if the chat could not be made —
// and a chat that came back without a key was not made: sending then would
// put the message into the chat being left. A second press while the first
// is still making its chat is the same message, so it makes nothing.
let chatRailSending = false;
$("#chatRailForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (chatRailSending) return;
  const box = $("#chatRailInput");
  const text = box.value.trim();
  if (!text) return;
  const btn = $("#chatRailForm").querySelector('button[type="submit"]');
  chatRailSending = true;
  if (btn) btn.disabled = true;
  let out;
  try { out = await chatNewHere(); }
  catch (e) { toast(e.message); return; }
  finally {
    chatRailSending = false;
    if (btn) btn.disabled = false;
  }
  if (!out || !out.key) { toast("Could not start a new chat. Your message is still in the box."); return; }
  box.value = "";
  box.style.height = "auto";
  askShow("chat");
  refreshChatRail();
  if (chatState.runState === "busy") {
    // Nothing may throw the message away: if it cannot go yet, it waits in
    // the chat's own box.
    const input = $("#chatInput");
    input.value = text;
    chatGrow();
    input.focus();
    return;
  }
  chatSend(text);
});
$("#chatRailInput").addEventListener("input", (ev) => {
  const box = ev.target;
  box.style.height = "auto";
  box.style.height = Math.min(box.scrollHeight, window.innerHeight * 0.3) + "px";
});

// ------------------------------------------------- the list page (narrow)
//
// Below the rail's breakpoint there is no room for a list beside a
// transcript, and the tab used to open straight into the last transcript
// with the list two presses deep in ⋯ — the reported "no way back to the
// list". So Ask opens on the list there, picking a row (or starting a chat)
// opens the transcript, and the transcript's head carries the way back.
// On a wide screen none of this applies: the rail is the list.
const ASK_WIDE = "(min-width: 900px)";

function askNarrow() {
  return !window.matchMedia(ASK_WIDE).matches;
}

function askOnList() {
  return document.body.classList.contains("ask-list");
}

function askShow(page) {
  const list = page === "list" && askNarrow();
  document.body.classList.toggle("ask-list", list);
  // Draw what is known now, then again once the list lands: the page Ask
  // opens on is never blank while it is being fetched.
  if (list) { renderChatRail(); refreshChatRail(); }
  renderChatHead();
}

// The transcript's head on a narrow screen: what this conversation is. A
// discussion is called by its card, which is the link back to it.
function renderChatHead() {
  const title = $("#chatHeadTitle");
  if (!title) return;
  const f = chatState.finding;
  const row = chatState.sessionId
    && (chatState.convs || []).find((c) => c.id === chatState.sessionId);
  title.textContent = f ? cardTitleOf(f)
    : row ? row.title
    : chatLog().childElementCount ? "Chat" : "New chat";
}

$("#chatBack").addEventListener("click", () => askShow("list"));
$("#chatOpen").addEventListener("click", () => askShow("list"));
window.matchMedia(ASK_WIDE).addEventListener("change", () => {
  if (!askNarrow()) document.body.classList.remove("ask-list");
  refreshChatRail();
});

async function resumeConversation(conv) {
  askShow("chat");
  // Nothing to wait for when the process is already there — the switch is
  // a change of attachment. A "one moment" toast over something instant is
  // a toast that teaches people to expect a wait.
  const held = chatState.liveSessions[conv.id];
  if (!held) toast("Opening that conversation…");
  try {
    // `spawn: false`: opening a conversation is reading it. Its transcript
    // comes over now and the Claude process starts with the first message
    // you send — not one per conversation you happened to look at.
    const out = await chatSwitching(() => api("api/chat/resume", {
      method: "POST",
      body: JSON.stringify({ session_id: conv.id, spawn: false }) }));
    if (out && out.in_terminal) {
      // A terminal window is running it: that is where it carries on.
      await openTerminalWindow(out.window_id);
      return;
    }
    if (out && out.key) chatReconnect(out.key, out.session_id);
    // The row's state rides back so the composer line is right before the
    // reconnect's snapshot lands — and a fallback is a state on the line
    // ("Context lost") rather than only the toast below, which vanishes.
    if (out && out.row_state) {
      chatState.composer = out.row_state;
      renderComposerState();
    }
    // The server verified the spawn: `resumed: false` means Claude Code no
    // longer holds this conversation (its store prunes old sessions) and a
    // fresh session opened instead. The transcript is on screen either
    // way; what differs is whether Claude remembers it, and that is worth
    // saying out loud rather than letting the next answer reveal it.
    if (out && out.resumed === false) {
      toast("Claude Code no longer has that conversation — the transcript "
        + "is shown, but the next message starts fresh without its context.");
    }
  } catch (e) {
    toast(e.message);
  }
}

// A card or fix run opens as a record, not a conversation. Its turns ran
// under the analyst's read-only scoping (or the fixer's), so the chat never
// resumes one — what you get is exactly what brAIn sent to Claude about the
// house and what came back, tool calls and all.
async function viewConversation(conv) {
  openBox("#convViewModal");
  $("#convViewTitle").textContent = { fix: "Fix run", triage: "Checking a finding" }[conv.source]
    || "Card run";
  $("#convViewMeta").textContent = `${conv.title} · ${conv.age}`;
  const log = $("#convViewLog");
  log.textContent = "Loading…";
  // While a record is open the composer says so and offers the one thing
  // that fits: asking a new chat about it. Set before the fetch, so the
  // line is right even if the replay is slow or fails.
  chatState.record = { id: conv.id, title: conv.title || "", text: "" };
  renderComposerState();
  let data;
  try {
    data = await api(`api/chat/conversation/${encodeURIComponent(conv.id)}/view`);
  } catch (e) {
    log.textContent = e.message;
    return;
  }
  log.textContent = "";
  const events = data.events || [];
  renderReplayInto(log, events);
  // What "Ask about it" quotes: the run's last words, bounded — a card
  // run's final text is its verdict, and 600 characters of it is context
  // for a question, not a second copy of the transcript.
  const last = events.filter((ev) => ev.type === "text" && ev.text).pop();
  if (chatState.record && chatState.record.id === conv.id) {
    chatState.record.text = last ? String(last.text).slice(0, 600) : "";
  }
}

// A machine run's opening turn is the prompt brAIn built — a card run's is
// pages of focus, measurements and data — and drawn as a bubble it buried
// the answer several screens down. A long one is its first line with the
// rest one press away, `chatUserNode`'s shape for a Discuss opener.
const REPLAY_PROMPT_FOLD = 400;

// A line cut to `max` characters at a word, with an ellipsis that says it
// was cut. Slicing mid-word ("Every sensor it builds t") reads as a typo.
function clipWords(text, max) {
  const t = String(text || "");
  if (t.length <= max) return t;
  const cut = t.slice(0, max - 1);
  const space = cut.lastIndexOf(" ");
  return (space > max * 0.6 ? cut.slice(0, space) : cut).replace(/[\s,;:.—-]+$/, "") + "…";
}

function replayUserNode(text) {
  const t = String(text || "");
  if (t.length <= REPLAY_PROMPT_FOLD) {
    const row = el("div", "msg user");
    row.appendChild(el("div", "bubble", t));
    return row;
  }
  const row = el("div", "msg user");
  const bubble = el("div", "bubble discuss");
  const first = t.split("\n").find((line) => line.trim()) || t;
  bubble.appendChild(el("div", "dtitle", clipWords(first.trim(), 160)));
  const more = el("details", "dmore");
  more.appendChild(el("summary", null, "What brAIn asked Claude"));
  more.appendChild(el("div", "dbody", t));
  bubble.appendChild(more);
  row.appendChild(bubble);
  return row;
}

function closeConvView() {
  closeBox("#convViewModal");
  chatState.record = null;
  renderComposerState();
}

// The replay's five event shapes, drawn with the same nodes the chat uses —
// but into a given host, with the call→result pairing held locally, because
// this renderer must never touch the live chat's state.
function renderReplayInto(host, events) {
  const tools = new Map();
  events.forEach((ev) => {
    if (ev.type === "user") {
      host.appendChild(replayUserNode(ev.text));
    } else if (ev.type === "text") {
      host.appendChild(chatMarkdown(ev.text));
    } else if (ev.type === "background") {
      host.appendChild(chatBackgroundNode(ev));
    } else if (ev.type === "thinking") {
      const box = el("details", "think");
      box.appendChild(el("summary", null, "Thinking"));
      const body = el("div", "tbody");
      body.innerHTML = renderMarkdown(ev.text || "");
      box.appendChild(body);
      host.appendChild(box);
    } else if (ev.type === "tool") {
      const node = chatToolNode(ev);
      node.classList.remove("running");   // a record has no spinner to earn
      host.appendChild(node);
      if (ev.id) tools.set(ev.id, node);
    } else if (ev.type === "tool_result") {
      const box = tools.get(ev.id);
      if (!box) return;
      box.classList.add(ev.ok ? "ok" : "bad");
      const body = box.querySelector(".tbody");
      body.appendChild(el("div", "tlabel", ev.ok ? "Result" : "Error"));
      const pre = el("pre");
      pre.appendChild(el("code", null, ev.text || "(no output)"));
      body.appendChild(pre);
    }
  });
  if (!host.childElementCount) {
    host.appendChild(el("div", "crempty",
      "Nothing to show — this run left no readable transcript."));
  }
}

$("#convViewClose").addEventListener("click", closeConvView);
$("#convViewModal").addEventListener("click", (ev) => {
  if (ev.target === $("#convViewModal")) closeConvView();
});

// ------------------------------------------------------- session details
//
// Claude Code files every conversation under
// ~/.claude/projects/<escaped working directory>/ and `claude --resume`
// only lists the ones belonging to the directory you are standing in. Both
// faces of this tab run in /config so they share that directory — but the
// id is still the thing you need to type, and nothing was showing it.

$("#chatInfo").addEventListener("click", async () => {
  if (chipPopFor === $("#chatInfo")) { closeChipPop(); return; }
  closeChipPop();
  // Read it fresh: the id changes with every "New chat", and a popover is
  // exactly where a stale one would go unnoticed.
  try {
    const snap = await api("api/chat/state");
    chatState.sessionId = snap.session_id || null;
    chatState.info = snap.info || {};
  } catch (e) { /* fall back to what the stream last told us */ }

  const info = chatState.info || {};
  const rows = [];
  const row = (name, value) =>
    `<div class="prow"><span class="pname">${esc(name)}</span>`
    + `<span class="pval mono">${esc(value)}</span></div>`;
  if (info.model) rows.push(row("Model", info.model));
  if (info.cwd) rows.push(row("Project", info.cwd));
  rows.push(row("Billing", chatBilledPerToken()
    ? "API key — charged per token" : "Your Claude subscription"));
  if (chatState.sessionId) {
    // No "continue in the terminal" button here: switching the tab's face
    // already carries the conversation across, and a second control for the
    // same act is how you end up unsure which one actually moves you. The
    // id and the command are still here, for a shell that isn't this one.
    rows.push(`<p class="pnote">This conversation lives in Claude Code, not in
      brAIn — which is why switching to the classic terminal carries it with
      you. Elsewhere (an SSH session, another machine), resume it by id.</p>
      <p class="pnote">One thing the chat can't do: appear in the Claude app
      on your phone. Remote Control only supports interactive sessions, and
      the chat drives Claude Code headlessly — switch to the classic
      terminal and this same conversation can register there.</p>`
      + `<div class="psid mono">${esc(chatState.sessionId)}</div>`
      + `<div class="prow pacts">`
      + `<button class="btn small" id="chatCopyResume">Copy the command</button>`
      + `</div>`);
  } else {
    rows.push(`<p class="pnote">No conversation yet — send a message and this
      is where its id will be.</p>`);
  }
  setChipPop($("#chatInfo"), "Chat session", rows.join(""));

  const copyBtn = $("#chatCopyResume");
  if (copyBtn) {
    copyBtn.addEventListener("click", () => {
      copyText(`claude --resume ${chatState.sessionId}`).then((ok) =>
        toast(ok ? "Copied — paste it in the terminal"
                 : `Run: claude --resume ${chatState.sessionId}`));
    });
  }
});

// ------------------------------------------------------- the model picker
//
// Which model answers the chat, chosen from the chat. The choice is the
// chat's own (`chat_model`, a panel setting): making it the global option
// would silently change what every insight run costs. Two ways in — the
// model name in the meta line, and ⋯ → Model before a first message has
// put a meta line on screen. Applying it restarts the CLI with --resume,
// so the conversation carries across the way it already does when an old
// CLI has to be stopped.

function openModelPick(anchor) {
  if (chipPopFor === anchor) { closeChipPop(); return; }
  closeChipPop();
  const current = chatState.chatModel || "";
  const def = chatState.defaultModel
    ? (chatState.defaultModelLabel || chatState.defaultModel)
    : "the CLI's own choice";
  // The list's own empty-id row ("CLI default") is dropped: in the chat,
  // "" means "follow the model in ⚙ Settings", and the Default row above
  // it is that — two rows with one value would both light up as current.
  const rows = [{ id: "", label: `Default — ${def}`,
                  hint: "follows the model in ⚙ Settings" }]
    .concat((chatState.models || []).filter((m) => m.id));
  const html = rows.map((m) =>
    `<button type="button" class="mpick${(m.id || "") === current ? " on" : ""}"`
    + ` data-model="${esc(m.id || "")}">${esc(m.label)}`
    + (m.hint ? `<span class="mhint">${esc(m.hint)}</span>` : "")
    + `</button>`).join("");
  setChipPop(anchor, "Chat model", html);
  document.querySelectorAll("#chipPopBody .mpick").forEach((btn) =>
    btn.addEventListener("click", () => pickChatModel(btn.dataset.model)));
}

async function pickChatModel(id) {
  closeChipPop();
  try {
    const out = await api("api/chat/model", {
      method: "POST", body: JSON.stringify({ model: id || null, ...chatWho() }) });
    chatState.chatModel = out.chat_model || "";
    // The meta line is the only confirmation a pick landed, and the event
    // that would refresh it (init → info) does not arrive until the next
    // message — a restarted --resume process says nothing until spoken to.
    // So the response carries the server-made label (same parser as the
    // info event; never a second regex here) and the line updates now. A
    // pick that resolves to "let the CLI choose" has no name to show yet,
    // so the Default label stands in until the next init says for sure.
    chatState.info = Object.assign({}, chatState.info, {
      model: out.model || "",
      model_label: out.model_label || chatState.defaultModelLabel || "default",
    });
    chatMeta();
    toast(out.restarted
      ? "Model changed — the conversation carries on"
      : "Model set — it applies from the next message");
  } catch (e) {
    toast(e.message);
  }
}

$("#chatModel").addEventListener("click", () => openModelPick($("#chatModel")));
$("#chatModelPick").addEventListener("click", () =>
  openModelPick($("#chatModelPick")));

// Stopping our session first is the point, not a side effect: while the
// panel holds the conversation open, the terminal is being asked to resume
// something that is still in use.
async function chatHandoff() {
  let out;
  try {
    out = await api("api/chat/handoff", {
      method: "POST", body: JSON.stringify(chatWho()) });
  } catch (e) {
    toast(e.message);
    return;
  }
  closeChipPop();
  // The command is copied as a fallback, not as the instruction: the server
  // has already left the id where the terminal picks it up, and opened a
  // window on it if the terminal was up. Somebody who never pastes it still
  // lands in the conversation.
  const ok = await copyText(out.command);
  setTermMode("classic",
    out.opened ? "Carried over — the terminal is in this conversation"
      : ok ? "Carried over — paste the copied command in the terminal"
           : `Carried over — run: ${out.command}`);
  return out;
}

// Coming back the other way. We can't ask the tmux Claude what it is doing,
// but the handoff left a record and Claude Code writes every conversation
// as it goes, so the server picks the conversation the chat handed over —
// or the one the terminal has written to since — and never one a chat in
// the background is still holding (`chat_session.pick_adopted`). It opens
// it through the registry, so nothing here is stopped to make the switch.
// That Claude is left running: it is somebody's shell.
async function chatAdopt() {
  try {
    let out = await chatSwitching(() => api("api/chat/adopt", { method: "POST" }));
    // The terminal still runs this conversation (#1915). Carrying it on
    // here ends it there, and a quiet terminal can still hold a message
    // being typed or an approval waiting, so the person decides; no is the
    // terminal, where the conversation is.
    if (out && out.in_terminal) {
      if (!window.confirm(out.message)) {
        openTerminalWindow(out.window_id);
        return null;
      }
      out = await chatSwitching(() => api("api/chat/adopt", {
        method: "POST", body: JSON.stringify({ take_back: true }) }));
    }
    // Adopt opens the terminal's conversation as the attached one; this
    // viewer follows it there.
    chatReconnect(null, null);
    return out;
  } catch (e) {
    // Never block the switch on it. The renderer changing is the thing that
    // was asked for; not finding a conversation to carry is a worse chat,
    // not a broken button.
    toast(e.message);
    return null;
  }
}

// One place that changes which face is in front, so the setting, the body
// class and the server can never end up saying three different things.
function setTermMode(mode, note) {
  applyTermMode(mode);
  if (state.status && state.status.settings) {
    state.status.settings.terminal_ui = mode;
  }
  saveSettings({ terminal_ui: mode }, note);
}

// The switch carries the conversation. Flipping the renderer and leaving
// the conversation behind is what made two faces feel like two rooms.
async function switchTermMode(next) {
  const btn = $("#termMode");
  if (btn) btn.disabled = true;
  try {
    if (next === "classic") {
      if (chatState.sessionId) { await chatHandoff(); return; }
      setTermMode("classic", "Ask now opens as the classic terminal");
      return;
    }
    setTermMode("chat", "Ask now opens as chat");
    const out = await chatAdopt();
    if (out && out.adopted) {
      toast(out.title ? `Picked up: ${out.title}` : "Picked up where you left off");
    }
  } finally {
    if (btn) btn.disabled = false;
  }
}

// ------------------------------------------------------ command palette
//
// The list is the CLI's own, sent over the stream (`commands_changed`), so a
// command someone drops into /config/.claude/commands shows up here without
// brAIn knowing anything about it. A hardcoded list would be wrong the first
// time anybody customised their install.

// Two families, one palette. "/" is Claude Code's own; `brain` and `ha` are
// the add-on's CLIs, which are not slash commands and so were the half of
// what you can type here that nothing ever offered. Both lists come from
// the thing that owns them — the CLI announces its commands over the
// stream, the dispatchers are parsed from their own `help` — so neither can
// drift out of date with what this install actually has.
const CLI_PREFIX = /^(brain|ha|hass)(\s.*)?$/i;

function chatCmdMatches() {
  const value = $("#chatInput").value;

  if (/^\/[^\s]*$/.test(value)) {          // only while typing the name
    const term = value.slice(1).toLowerCase();
    return chatState.commands
      .filter((c) => c.name.toLowerCase().includes(term))
      .map((c) => ({ ...c, prefix: "/" }))
      .slice(0, 50);
  }

  // A CLI line, up to the point where arguments start: once you are typing
  // a value ("brain memory add \"the garage…"), suggesting commands is just
  // covering the screen.
  if (CLI_PREFIX.test(value) && !/["'\d]/.test(value)) {
    const term = value.trim().toLowerCase().replace(/\s+/g, " ");
    const matches = chatState.cli
      .filter((c) => c.name.toLowerCase().startsWith(term))
      .slice(0, 50);
    // An exact, complete match is not a suggestion — it is what you typed.
    if (matches.length === 1 && matches[0].name.toLowerCase() === term) return null;
    return matches.map((c) => ({ ...c, prefix: "" }));
  }

  return null;
}

function chatRenderCmds() {
  const box = $("#chatCmds");
  const matches = chatCmdMatches();
  if (!matches || !matches.length) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  chatState.cmdIndex = Math.min(chatState.cmdIndex, matches.length - 1);
  box.innerHTML = matches.map((c, i) =>
    `<button type="button" class="cmd${i === chatState.cmdIndex ? " on" : ""}"
       role="option" data-name="${esc((c.prefix || "") + c.name)}">`
    + `<span class="cname">${esc((c.prefix || "") + c.name)}</span>`
    + (c.hint ? `<span class="chint">${esc(c.hint)}</span>` : "")
    + (c.description ? `<span class="cdesc">${esc(c.description)}</span>` : "")
    + `</button>`).join("");
  box.classList.remove("hidden");
  const on = box.querySelector(".cmd.on");
  if (on) on.scrollIntoView({ block: "nearest" });
}

function chatPickCmd(name) {
  const input = $("#chatInput");
  // `name` already carries its prefix — "/" for a Claude Code command,
  // nothing for a shell one. A trailing space because most take arguments;
  // the ones that don't ignore it.
  input.value = name + " ";
  $("#chatCmds").classList.add("hidden");
  input.focus();
  chatGrow();
}

$("#chatCmds").addEventListener("click", (ev) => {
  const btn = ev.target.closest(".cmd");
  if (btn) chatPickCmd(btn.dataset.name);
});

// ------------------------------------------------- remembered preferences

// The panel runs inside Home Assistant's ingress iframe, and a browser is
// allowed to refuse an iframe its storage (Safari does, under some privacy
// settings). Reading it must therefore never throw: an unremembered
// preference is a small loss, and a script that dies here takes every
// handler declared after it with it.
function prefGet(key) {
  try { return localStorage.getItem(key); } catch (e) { return null; }
}
function prefSet(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* not remembered */ }
}

// ----------------------------------------------------------- the ⋯ menu
//
// Five floating buttons over someone's output was five translucent squares
// on top of the text they came to read. They are occasional, so they are a
// menu — one button, and no decision about which glyph means what. (There
// was a second, ⤢, that folded the header away; it is gone with the fold:
// nothing on this page hides the header.)

function closeTermMenu() {
  $("#termMenuPop").classList.add("hidden");
  $("#termMenu").setAttribute("aria-expanded", "false");
}

$("#termMenu").addEventListener("click", () => {
  const pop = $("#termMenuPop");
  const open = pop.classList.toggle("hidden");
  $("#termMenu").setAttribute("aria-expanded", open ? "false" : "true");
  if (!open) closeChipPop();
});

// Every item closes it — a menu that stays open behind the thing it just
// opened is one more thing to dismiss.
document.querySelectorAll("#termMenuPop .tmitem").forEach((item) =>
  item.addEventListener("click", () => closeTermMenu()));

document.addEventListener("click", (ev) => {
  if ($("#termMenuPop").classList.contains("hidden")) return;
  if (ev.target.closest("#termMenuPop") || ev.target.closest("#termMenu")) return;
  closeTermMenu();
});

// ------------------------------------------------- which terminal you get
//
// Two faces on one Claude Code. The setting is server-side rather than
// per-browser because it is a property of this brAIn, not of the device
// that happened to open it — and because ⚙ Settings is where someone will
// go looking for it after switching by accident.

// The terminal frame, loaded on first need. ttyd attaches to the one tmux
// session, so a window the server just opened is what it shows.
function showTerminalFrame() {
  loadTerminalFrame();
  document.body.classList.remove("ask-list");
}

// The frame, loaded only once the terminal answers. A frame pointed at
// `terminal/` while the panel or ttyd was (re)starting caught the proxy's
// 502 page and kept it — nothing ever loaded it again. So the terminal is
// probed first (ttyd's small `token` route, through the panel's proxy),
// and a frame that lands on an error page anyway is retried, with a short
// backoff and a line saying what is happening.
const termLoad = { timer: null, delay: 1000 };

function termStarting(on) {
  const p = $("#termStarting");
  if (p) p.classList.toggle("hidden", !on);
}

function termRetry() {
  if (termLoad.timer) return;
  termStarting(true);
  termLoad.timer = setTimeout(() => {
    termLoad.timer = null;
    loadTerminalFrame(true);
  }, termLoad.delay);
  termLoad.delay = Math.min(termLoad.delay * 2, 10000);
}

async function loadTerminalFrame(force) {
  const frame = $("#termFrame");
  if (!frame) return;
  if (!force && frame.getAttribute("src") !== "about:blank") return;
  let up = false;
  try {
    const r = await fetch("terminal/token", { cache: "no-store" });
    up = r.ok;
  } catch (e) {
    up = false;
  }
  if (!up) { termRetry(); return; }
  termLoad.delay = 1000;
  termStarting(false);
  frame.src = "terminal/";
}

// What a proxy's error page looks like from here: same origin, so its text
// is readable, and ttyd's own page always carries its terminal element.
function termFrameIsError(frame) {
  try {
    const doc = frame.contentDocument;
    if (!doc || !doc.body) return false;
    if (doc.querySelector(".xterm, #terminal-container")) return false;
    if (doc.body.hasAttribute("data-terminal-starting")) return true;
    return /\b50[234]\b|Bad Gateway|not responding yet/i.test(doc.body.innerText || "");
  } catch (e) {
    return false;
  }
}

$("#termFrame").addEventListener("load", () => {
  const frame = $("#termFrame");
  if (frame.getAttribute("src") === "about:blank") return;
  if (termFrameIsError(frame)) termRetry();
  else termStarting(false);
});

// Open Claude Code in the terminal: on a conversation, with a first message,
// or both. Every way into a conversation from the panel ends here — a row,
// New, Discuss on a card, and pressing and holding anything.
async function openInTerminal(body) {
  // No local face flip here: a face the server has not saved is put back by
  // the next status refresh (`syncTermMode`), which is how Ask on a card
  // used to land people on an empty chat. Asking goes through `askAbout`,
  // which follows the saved face; this is the classic face's own door.
  switchView("terminal");
  showTerminalFrame();
  try {
    const out = await api("api/terminal/open", {
      method: "POST", body: JSON.stringify(body || {}) });
    if (out && out.opened === false && body && (body.prompt || body.session_id)) {
      // No tmux yet: the handoff file is read when the terminal first
      // starts, which the frame above is doing now.
      toast("Starting the terminal…");
    }
  } catch (e) {
    toast(e.message);
  }
}

function applyTermMode(mode) {
  const classic = mode === "classic";
  chatState.session = classic ? "classic" : "chat";
  document.body.classList.toggle("term-classic", classic);
  const btn = $("#termMode");
  const label = classic ? "Switch to chat" : "Switch to terminal";
  // Saved, not peeked: the same setting ⚙ → Terminal & chat changes.
  btn.setAttribute("aria-label",
    classic ? "Switch to chat (Ask opens this way from now on)"
      : "Switch to the classic terminal (Ask opens this way from now on)");
  $("#termModeLabel").textContent = label;
  const onTab = currentView === "terminal";
  if (classic) {
    chatDisconnect();
    // Lazy in both directions: no shell for someone who never opens the tab,
    // and no stream for a chat nobody is looking at.
    if (onTab) showTerminalFrame();
    refreshChatRail();
  } else if (onTab) {
    chatConnect();
  }
  const sel = $("#setTerminalUi");
  if (sel) sel.value = classic ? "classic" : "chat";
}

function syncTermMode() {
  const s = state.status;
  const mode = (s && s.settings && s.settings.terminal_ui) || "classic";
  if (mode !== chatState.session) applyTermMode(mode);
}

$("#termMode").addEventListener("click", () => {
  switchTermMode(chatState.session === "classic" ? "chat" : "classic");
});

// -------------------------------------------------- dashboard card modal


function copyFallback(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(() => true, () => copyFallback(text));
  }
  return Promise.resolve(copyFallback(text));
}

// ------------------------------------------------------------ share modal
// Taking a card somewhere else, two ways. As a picture: the card's face —
// title, answer, numbers and chart, no menus and no token count — drawn to
// a PNG you can paste into a message. On a dashboard: brAIn adds a Webpage
// card to the dashboard and view you pick, which is what used to be a
// block of YAML and four steps in another app. The YAML is still here for
// the one case brAIn cannot write, a dashboard kept in YAML.
//
// The chart is model-authored script in a sandboxed frame with no origin
// of its own, so nothing out here can read it. The frame draws ITSELF
// (`snapInFrame`, injected into its srcdoc) and posts back a PNG; this side
// only ever sees pixels. It is a fresh frame at one fixed width rather than
// the one on screen, so a card shared from a phone is the same picture as
// one shared from a desktop.

let cardInfoCache = null;
const shareState = {
  insight: null, blob: null, url: null, dashboards: [], seq: 0, info: null,
};
const SHARE_WIDTH = 720;
const SNAP_FRAME_WIDTH = 664;

// Runs INSIDE the chart's frame, as source text: nothing here may close
// over anything from the panel. It clones the page, inlines the few
// computed styles an animation leaves behind (a line drawn in with a dash
// offset is invisible without them once animations are switched off), and
// draws the clone through an SVG foreignObject onto a canvas.
function snapInFrame(ID) {
  function styles() {
    var out = [];
    var tags = document.querySelectorAll("style");
    for (var i = 0; i < tags.length; i++) out.push(tags[i].textContent);
    return out.join("\n");
  }
  function snap(scale) {
    return new Promise(function (resolve, reject) {
      var body = document.body;
      var w = Math.ceil(document.documentElement.clientWidth || body.scrollWidth);
      var h = Math.ceil(Math.max(body.scrollHeight, body.getBoundingClientRect().height));
      var clone = body.cloneNode(true);
      var src = body.getElementsByTagName("*");
      var dst = clone.getElementsByTagName("*");
      var keep = ["opacity", "transform", "transform-origin", "stroke-dasharray",
        "stroke-dashoffset", "fill-opacity", "stroke-opacity", "visibility", "clip-path"];
      for (var i = 0; i < src.length && i < dst.length; i++) {
        var node = src[i];
        if (node.tagName && node.tagName.toLowerCase() === "canvas") {
          try {
            var pic = document.createElement("img");
            pic.src = node.toDataURL();
            pic.setAttribute("style", "width:" + node.clientWidth + "px;height:" + node.clientHeight + "px");
            dst[i].parentNode.replaceChild(pic, dst[i]);
          } catch (e) { /* a tainted canvas is left out of the picture */ }
          continue;
        }
        var anims = node.getAnimations ? node.getAnimations() : [];
        if (!anims.length) continue;
        var cs = getComputedStyle(node);
        var inline = "";
        for (var j = 0; j < keep.length; j++) {
          var v = cs.getPropertyValue(keep[j]);
          if (v) inline += keep[j] + ":" + v + " !important;";
        }
        dst[i].setAttribute("style", (dst[i].getAttribute("style") || "") + ";" + inline);
      }
      var scripts = clone.getElementsByTagName("script");
      for (var k = scripts.length - 1; k >= 0; k--) scripts[k].parentNode.removeChild(scripts[k]);
      var text = styles();
      var css = text.replace(/(^|[\s,}>])(?::root|html|body)(?=[\s,{:.#\[>])/g, "$1.brsnap");
      var names = text.match(/--[\w-]+/g) || [];
      var rootStyle = getComputedStyle(document.documentElement);
      var vars = "";
      var seen = {};
      for (var n = 0; n < names.length; n++) {
        if (seen[names[n]]) continue;
        seen[names[n]] = 1;
        var val = rootStyle.getPropertyValue(names[n]);
        if (val) vars += names[n] + ":" + val.trim() + ";";
      }
      var bs = getComputedStyle(body);
      var wrap = document.createElement("div");
      wrap.className = "brsnap";
      wrap.setAttribute("style", vars + "width:" + w + "px;margin:0;font-family:" + bs.fontFamily
        + ";color:" + bs.color + ";font-size:" + bs.fontSize + ";line-height:" + bs.lineHeight + ";");
      var sheet = document.createElement("style");
      sheet.textContent = css + "\n*{animation:none !important;transition:none !important}";
      wrap.appendChild(sheet);
      while (clone.firstChild) wrap.appendChild(clone.firstChild);
      var xml = new XMLSerializer().serializeToString(wrap);
      var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h
        + '"><foreignObject x="0" y="0" width="100%" height="100%">' + xml + "</foreignObject></svg>";
      var img = new Image();
      img.onload = function () {
        try {
          var canvas = document.createElement("canvas");
          canvas.width = w * scale;
          canvas.height = h * scale;
          var ctx = canvas.getContext("2d");
          ctx.scale(scale, scale);
          ctx.drawImage(img, 0, 0);
          resolve({ png: canvas.toDataURL("image/png"), w: w, h: h });
        } catch (e) { reject(e); }
      };
      img.onerror = function () { reject(new Error("the chart could not be drawn")); };
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    });
  }
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (!d || d.type !== "bruh-snap" || d.id !== ID || ev.source !== parent) return;
    snap(d.scale || 2).then(function (r) {
      parent.postMessage({ type: "bruh-snapped", id: ID, png: r.png, w: r.w, h: r.h }, "*");
    }, function (e) {
      parent.postMessage({ type: "bruh-snapped", id: ID, error: String((e && e.message) || e) }, "*");
    });
  });
}

const SNAP_SNIPPET = (id) =>
  `<script>(${snapInFrame.toString()})(${jsonInScript(id)});<\/script>`;

function askSnap(frame, frameId) {
  return new Promise((resolve, reject) => {
    let timer = null;
    const onMsg = (ev) => {
      const d = ev.data;
      if (!d || d.type !== "bruh-snapped" || d.id !== frameId) return;
      if (ev.source !== frame.contentWindow) return;
      done();
      if (d.error || !d.png) reject(new Error(d.error || "no picture"));
      else resolve(d);
    };
    const done = () => {
      clearTimeout(timer);
      window.removeEventListener("message", onMsg);
    };
    timer = setTimeout(() => { done(); reject(new Error("the chart did not answer")); }, 8000);
    window.addEventListener("message", onMsg);
    frame.contentWindow.postMessage({ type: "bruh-snap", id: frameId, scale: 2 }, "*");
  });
}

async function snapChart(insight) {
  if (!insight.html) return null;
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("aria-hidden", "true");
  frame.setAttribute("tabindex", "-1");
  frame.className = "snapframe";
  frame.style.width = `${SNAP_FRAME_WIDTH}px`;
  const frameId = `snap-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  frame.srcdoc = cardDoc(insight.html) + SIZE_SNIPPET(frameId) + SNAP_SNIPPET(frameId);
  document.body.appendChild(frame);
  try {
    await new Promise((res) => {
      frame.addEventListener("load", res, { once: true });
      setTimeout(res, 5000);
    });
    // The contract allows a draw-in of up to 800ms; a picture taken during
    // it is a chart half drawn.
    await new Promise((res) => setTimeout(res, 1100));
    return await askSnap(frame, frameId);
  } finally {
    frame.remove();
  }
}

// A PNG the chart's frame sent, as pixels. Only a base64 PNG data URL is
// accepted, it is decoded here rather than loaded, and anything else is no
// chart at all.
async function chartBitmap(png) {
  const m = typeof png === "string"
    && png.match(/^data:image\/png;base64,([A-Za-z0-9+/]+={0,2})$/);
  if (!m) return null;
  try {
    const raw = atob(m[1]);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
    return await createImageBitmap(new Blob([bytes], { type: "image/png" }));
  } catch (e) {
    return null;
  }
}

function shareEyebrow(insight) {
  if (insight.eyebrow) return insight.eyebrow;
  const named = insight.category_title;
  if (named && named !== "Custom") return named;
  const cats = (state.status && state.status.categories) || [];
  const cat = cats.find((c) => c.id === insight.category);
  return cat ? cat.title : "";
}

// The card's face, laid out in the panel's own colours and drawn to a PNG.
async function composeCardImage(insight, chart) {
  const root = getComputedStyle(document.documentElement);
  const v = (name, fallback) => root.getPropertyValue(name).trim() || fallback;
  const surface = v("--surface", "#ffffff");
  const ink = v("--ink", "#0a1622");
  const ink2 = v("--ink-2", "#33506a");
  const ink3 = v("--ink-3", "#7e96aa");
  const tile = v("--surface-2", "#e8f1f8");
  const line = v("--hairline", "rgba(10,22,34,0.1)");
  const font = 'system-ui,-apple-system,"Segoe UI",sans-serif';
  const add = (parent, tag, style, text) => {
    const node = document.createElement(tag);
    node.setAttribute("style", style);
    if (text != null) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  };
  const box = add(null, "div", `width:${SHARE_WIDTH}px;box-sizing:border-box;`
    + `padding:26px 28px 20px;background:${surface};color:${ink};font-family:${font};`
    + "display:flex;flex-direction:column;gap:14px");
  const head = add(box, "div", "display:flex;flex-direction:column;gap:3px");
  const eyebrow = shareEyebrow(insight);
  if (eyebrow) add(head, "div", `font-size:12px;font-weight:600;color:${ink3}`, eyebrow);
  add(head, "div", "font-size:20px;font-weight:600;line-height:1.4", insight.title || "");
  if (insight.summary) {
    const [lead, rest] = splitLead(insight.summary);
    const sum = add(box, "div", `font-size:14px;line-height:1.45;color:${ink2}`);
    if (lead) add(sum, "strong", `color:${ink}`, lead);
    sum.appendChild(document.createTextNode(lead ? ` ${rest}` : rest));
  }
  const hls = (insight.highlights || []).filter((h) => h && h.label).slice(0, 6);
  if (hls.length) {
    const cols = hls.length <= 4 ? hls.length : 3;
    const grid = add(box, "div", "display:grid;gap:8px;"
      + `grid-template-columns:repeat(${cols},minmax(0,1fr))`);
    hls.forEach((h) => {
      const t = add(grid, "div", `background:${tile};border-radius:10px;padding:10px 12px;`
        + "display:flex;flex-direction:column;gap:3px");
      const made = insight.generated_at;
      add(t, "div", `font-size:12px;color:${ink3}`, tileNow(h.label, made));
      add(t, "div", "font-size:20px;font-weight:600;line-height:1.2",
        tileNow(h.value != null ? h.value : "—", made));
      if (h.delta) add(t, "div", `font-size:12px;color:${ink2}`, tileNow(h.delta, made));
    });
  }
  // The chart is NOT an <img> in the markup. Its PNG arrives in a message
  // from a frame running model-authored script, so nothing it sends is
  // ever used as a URL: the bytes are decoded into a bitmap, a spacer of
  // the right height holds its place in the layout, and the bitmap is
  // painted onto the canvas at the spacer's position afterwards.
  const bitmap = chart ? await chartBitmap(chart.png) : null;
  let spacer = null;
  if (bitmap) {
    const inner = SHARE_WIDTH - 56;
    spacer = add(box, "div", `width:${inner}px;`
      + `height:${Math.round(inner * bitmap.height / bitmap.width)}px`);
  }
  const foot = add(box, "div", `display:flex;justify-content:space-between;`
    + `padding-top:10px;border-top:1px solid ${line};font-size:12px;color:${ink3}`);
  add(foot, "span", "font-weight:700", "brAIn");
  const when = insight.generated_at ? new Date(insight.generated_at) : null;
  add(foot, "span", "", when && !isNaN(when.getTime())
    ? `Analysed ${shortDate(when.getTime() / 1000)}, ${fmtClock(when.getTime() / 1000)}`
    : "");

  const holder = add(document.body, "div", "position:fixed;left:-20000px;top:0");
  holder.appendChild(box);
  try {
    const height = Math.ceil(box.getBoundingClientRect().height);
    const slot = spacer ? {
      x: spacer.offsetLeft, y: spacer.offsetTop,
      w: spacer.offsetWidth, h: spacer.offsetHeight,
    } : null;
    const xml = new XMLSerializer().serializeToString(box);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${SHARE_WIDTH}" `
      + `height="${height}"><foreignObject x="0" y="0" width="100%" height="100%">`
      + `${xml}</foreignObject></svg>`;
    const img = new Image();
    await new Promise((res, rej) => {
      img.onload = res;
      img.onerror = () => rej(new Error("the card could not be drawn"));
      img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    });
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = SHARE_WIDTH * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = surface;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    if (bitmap && slot) ctx.drawImage(bitmap, slot.x, slot.y, slot.w, slot.h);
    return await new Promise((res, rej) => canvas.toBlob(
      (b) => (b ? res(b) : rej(new Error("no image"))), "image/png"));
  } finally {
    holder.remove();
  }
}

async function drawShare(seq) {
  const shot = $("#shareShot");
  const note = $("#shareShotNote");
  const insight = shareState.insight;
  let chart = null;
  let chartErr = "";
  try {
    chart = await snapChart(insight);
  } catch (e) {
    chartErr = e.message;
  }
  if (seq !== shareState.seq) return;
  let blob = null;
  try {
    blob = await composeCardImage(insight, chart);
  } catch (e) {
    if (seq !== shareState.seq) return;
    shot.textContent = "";
    shot.appendChild(el("span", "hint",
      `This browser would not draw the card as a picture (${e.message}). `
      + "Adding it to a dashboard below still works."));
    return;
  }
  if (seq !== shareState.seq) return;
  if (shareState.url) URL.revokeObjectURL(shareState.url);
  shareState.blob = blob;
  shareState.url = URL.createObjectURL(blob);
  shot.textContent = "";
  const img = el("img");
  img.src = shareState.url;
  img.alt = `Picture of the card “${insight.title || ""}”`;
  shot.appendChild(img);
  $("#shareCopy").disabled = false;
  $("#shareDownload").disabled = false;
  // Said, never silent: a picture with the chart missing looks like a
  // card that never had one.
  note.textContent = chartErr
    ? `The chart could not be included (${chartErr}) — the picture has the `
      + "answer and the numbers."
    : "";
  note.classList.toggle("hidden", !chartErr);
}

async function copyShareImage() {
  const blob = shareState.blob;
  if (!blob) return;
  try {
    if (!navigator.clipboard || !window.ClipboardItem || !window.isSecureContext) {
      throw new Error("no clipboard");
    }
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
    toast("Copied — paste the picture anywhere");
  } catch (e) {
    // Home Assistant's ingress frame and several phones refuse an image on
    // the clipboard outright, with no way to ask first. The picture is on
    // screen, which is the fallback: right-click or long-press it.
    toast("This browser won't let brAIn copy a picture — right-click or "
      + "long-press the picture above to copy it, or use Download");
  }
}

function downloadShareImage() {
  if (!shareState.url) return;
  const title = (shareState.insight && shareState.insight.title) || "brain-card";
  const name = title.toLowerCase().replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "").slice(0, 60) || "brain-card";
  const a = document.createElement("a");
  a.href = shareState.url;
  a.download = `${name}.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// How tall the dashboard card should be, as Home Assistant's Webpage card
// wants it: a percentage of its width. Read off the card as it is drawn
// here, because that is the best guess anybody has of how tall the page
// will be; a card that is not on screen gets an ordinary shape.
function shareAspect(show) {
  const id = shareState.insight && shareState.insight.id;
  const card = id && document.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
  const target = card && (show === "chart" ? card.querySelector(".viz iframe") : card);
  if (!target) return show === "chart" ? 60 : 90;
  const r = target.getBoundingClientRect();
  if (!r.width || !r.height) return show === "chart" ? 60 : 90;
  const pad = show === "chart" ? 0 : -40;   // no head buttons, no foot
  return Math.round(Math.min(Math.max((r.height + pad) / r.width * 100, 25), 300));
}

function shareUrl(show) {
  const info = shareState.info;
  if (!info || !shareState.insight) return "";
  const url = `${info.local_dir}/${shareState.insight.id}${info.local_suffix}`;
  return show === "chart" ? url : url.replace(/\.html$/, ".card.html");
}

function fillShareYaml() {
  const show = $("#shareShow").value;
  const url = shareUrl(show);
  if (!url) return;
  const lines = ["type: iframe", `url: ${url}`, `aspect_ratio: ${shareAspect(show)}%`];
  if (show === "chart") {
    lines.push(`title: ${(shareState.insight.title || "Insight")
      .replace(/[:#"\n]/g, " ").trim()}`);
  }
  $("#cardYaml").textContent = lines.join("\n");
}

function onShareDash() {
  const d = shareState.dashboards[Number($("#shareDash").value)];
  const views = $("#shareView");
  views.textContent = "";
  const warn = $("#shareDashWarn");
  const reason = d ? d.reason : "";
  warn.textContent = reason;
  warn.classList.toggle("hidden", !reason);
  (d && d.views ? d.views : []).forEach((view) => {
    const opt = el("option", null, view.title);
    opt.value = String(view.index);
    views.appendChild(opt);
  });
  views.disabled = !(d && d.views && d.views.length);
  $("#shareAdd").disabled = !(d && d.editable && d.views && d.views.length);
  if (d && d.editable && !(d.views || []).length) {
    warn.textContent = "This dashboard has no views yet — add one in Home Assistant first.";
    warn.classList.remove("hidden");
  }
}

async function loadShareDashboards(seq) {
  const sel = $("#shareDash");
  sel.textContent = "";
  sel.appendChild(el("option", null, "Loading…"));
  sel.disabled = true;
  $("#shareView").textContent = "";
  $("#shareAdd").disabled = true;
  let res = null;
  try {
    res = await api("api/dashboards");
  } catch (e) {
    res = { dashboards: [], error: e.message };
  }
  if (seq !== shareState.seq) return;
  shareState.dashboards = res.dashboards || [];
  sel.textContent = "";
  shareState.dashboards.forEach((d, i) => {
    const opt = el("option", null, d.editable ? d.title : `${d.title} (can't add here)`);
    opt.value = String(i);
    sel.appendChild(opt);
  });
  sel.disabled = !shareState.dashboards.length;
  const first = shareState.dashboards.findIndex((d) => d.editable);
  if (first >= 0) sel.value = String(first);
  if (res.error && !shareState.dashboards.length) {
    const warn = $("#shareDashWarn");
    warn.textContent = res.error;
    warn.classList.remove("hidden");
    return;
  }
  onShareDash();
}

async function addShareToDashboard() {
  const d = shareState.dashboards[Number($("#shareDash").value)];
  if (!d || !shareState.insight) return;
  const show = $("#shareShow").value;
  const btn = $("#shareAdd");
  btn.disabled = true;
  const note = $("#shareDashNote");
  try {
    const res = await api(`api/card/${shareState.insight.id}/dashboard`, {
      method: "POST",
      body: JSON.stringify({
        url_path: d.url_path, view: Number($("#shareView").value),
        show, aspect: shareAspect(show),
      }),
    });
    note.textContent = `Added to ${d.title} → ${res.view}. It shows the latest `
      + "run and changes whenever brAIn refreshes this card.";
    toast(`Added to ${d.title} → ${res.view}`);
  } catch (e) {
    note.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

async function openShare(insight) {
  shareState.seq += 1;
  const seq = shareState.seq;
  shareState.insight = insight;
  shareState.blob = null;
  $("#shareTitle").textContent = `Share — ${insight.title || "card"}`;
  const shot = $("#shareShot");
  shot.textContent = "";
  shot.appendChild(el("span", "hint", "Drawing the card…"));
  $("#shareShotNote").classList.add("hidden");
  $("#shareCopy").disabled = true;
  $("#shareDownload").disabled = true;
  $("#shareDashWarn").classList.add("hidden");
  $("#shareDashNote").textContent = "";
  $("#cardYaml").textContent = "Loading…";
  openBox("#shareModal");
  drawShare(seq);
  loadShareDashboards(seq);
  try {
    if (!cardInfoCache) cardInfoCache = await api("api/card_info");
  } catch (e) {
    $("#cardYaml").textContent = "Could not load card info: " + e.message;
    return;
  }
  if (seq !== shareState.seq) return;
  shareState.info = cardInfoCache;
  if (!cardInfoCache.www_cards) {
    $("#cardYaml").textContent = "Dashboard cards are unavailable: the add-on could "
      + "not write to /config/www. Check that the /config mount is writable and "
      + "restart the add-on.";
    return;
  }
  fillShareYaml();
  // The panel shares Home Assistant's origin (ingress), so it can check
  // that /local is really being served before promising a card will load.
  try {
    const probe = await fetch(shareUrl("card"), { cache: "no-store" });
    if (!probe.ok) throw new Error(String(probe.status));
  } catch (e) {
    if (seq !== shareState.seq) return;
    const warn = $("#shareDashWarn");
    warn.textContent = "Home Assistant isn't serving brAIn's cards yet — its www "
      + "folder was just created. Restart Home Assistant once (Settings → System → "
      + "⋮ → Restart Home Assistant), then the card will load.";
    warn.classList.remove("hidden");
  }
}

$("#shareCopy").addEventListener("click", copyShareImage);
$("#shareDownload").addEventListener("click", downloadShareImage);
$("#shareDash").addEventListener("change", onShareDash);
$("#shareShow").addEventListener("change", fillShareYaml);
$("#shareAdd").addEventListener("click", addShareToDashboard);
$("#cardCopy").addEventListener("click", () => {
  copyText($("#cardYaml").textContent).then((ok) =>
    toast(ok ? "YAML copied — paste it into a dashboard card" :
      "Copy failed — select the YAML and copy manually"));
});
$("#shareClose").addEventListener("click", () => closeBox("#shareModal"));
$("#shareModal").addEventListener("click", (ev) => {
  if (ev.target === $("#shareModal")) closeBox("#shareModal");
});

// ------------------------------------------------------------------ boot

$("#reportSearch")?.addEventListener("input", (ev) => {
  state.query = ev.currentTarget.value;
  render();
});

$("#askForm")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("#askInput").value.trim();
  if (!q) return;
  $("#askInput").value = "";
  // No optimistic toast: whether this is a question or a study session is
  // decided server-side (LEARN_RE), and a second copy of that rule here
  // would drift into telling you the wrong thing is happening.
  await generate(null, q);
});

// Coming back to the tab/app: poll immediately — mobile webviews suspend
// timers in the background, so the completed state may be waiting for us.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  refreshStatus().then(async () => {
    if (anyActive()) return;
    await refreshInsights().catch(() => {});
    renderIfChanged();
  }).catch(() => {});
  api("api/auth/setup/status").then((st) => {
    if (["starting", "awaiting_code", "working"].includes(st.phase)) pollSetup();
  }).catch(() => {});
});

(async function init() {
  adoptSetupScreens();
  bindSetup();
  try {
    await Promise.all([refreshStatus(), refreshInsights()]);
  } catch (e) {
    toast("Could not reach the add-on: " + e.message);
  }
  await refreshOnboarding();
  render();
  fastPoll();
  // Today is where the panel lands, so its lists are fetched at boot: the
  // queue, the findings under it, the suggestions, To Do and the two
  // cards no store owns. The badge is the queue's count.
  refreshToday().then(() => { if (currentView === "findings") renderFindings(); });
  // Reports' two rows under the grid are read when Reports is opened; at
  // boot only if the panel happens to land there.
  if (currentView === "insights") {
    refreshIdeas().then(renderIdeas);
    refreshDeepReview();
  }
  // resume a guided sign-in if one is mid-flight (page reload)
  try {
    const st = await api("api/auth/setup/status");
    if (["starting", "awaiting_code", "working"].includes(st.phase)) pollSetup();
  } catch (e) { /* ignore */ }
})();

// --------------------------------------------------------------- upkeep
// Home Assistant's own maintainer: the house book, names and rooms, the
// upgrade advisor and the overnight check. Five GETs read what each has;
// every press STARTS a run and the section polls its own GET until the run
// is no longer `running` — a run is minutes, and ingress will not hold a
// request that long. Drawn from what we have, then again once the fetch
// lands, so opening the tab is never a blank frame.
const upState = {
  tidy: null, upgrades: null, sre: null, book: null, access: null,
  ticked: new Set(), polls: {},
};

async function refreshUpkeep() {
  const get = (path) => api(path).catch((e) => ({ fetch_error: e.message }));
  const [tidy, upgrades, sre, book, access] = await Promise.all([
    get("api/tidy"), get("api/upgrades"), get("api/sre"),
    get("api/house_book"), get("api/access")]);
  Object.assign(upState, { tidy, upgrades, sre, book, access });
  // A new proposal ticks every row by default: the table is a review, and
  // untick-what-you-disagree-with is one press per objection.
  const rows = ((tidy && tidy.proposal) || {}).rows || [];
  const ids = new Set(rows.map((r) => r.id));
  if (![...upState.ticked].every((i) => ids.has(i)) || !upState.ticked.size) {
    upState.ticked = ids;
  }
}

function renderUpkeep() {
  renderUpBook();
}

// Poll one section's GET while its run is in flight.
function upWatch(key, path) {
  clearTimeout(upState.polls[key]);
  const tick = async () => {
    try {
      upState[key] = await api(path);
    } catch (e) { /* keep what we had */ }
    renderUpkeep();
    if (upState[key] && upState[key].running
        && currentView === "housebook") {
      upState.polls[key] = setTimeout(tick, 3000);
    } else if (key === "tidy") {
      await refreshUpkeep();
      renderUpkeep();
    }
  };
  upState.polls[key] = setTimeout(tick, 1500);
}

async function upPress(btn, key, path, body, done) {
  btn.disabled = true;
  try {
    const data = await api(path, {
      method: "POST", ...(body ? { body: JSON.stringify(body) } : {}),
    });
    if (data && typeof data === "object" && key) upState[key] = { ...upState[key], ...data };
    if (done) toast(done(data));
    renderUpkeep();
    if (data && data.running) upWatch(key, `api/${key === "book" ? "house_book" : key}`);
    return data;
  } catch (e) {
    toast(e.message || "that didn't work");
    btn.disabled = false;
    return null;
  }
}

function upLine(text, cls) {
  return el("p", "upline" + (cls ? " " + cls : ""), text);
}

function upStatus(state, runningText) {
  const box = el("div", "upstatus");
  if (!state) return box;
  if (state.fetch_error) box.appendChild(upLine("Could not ask the add-on: " + state.fetch_error, "warn"));
  if (state.running) box.appendChild(upLine(runningText, "busy"));
  if (state.last_error) box.appendChild(upLine("The last run did not finish: " + state.last_error, "warn"));
  if (state.held) box.appendChild(upLine("Not run on its schedule: " + state.held, "muted"));
  return box;
}

function upButton(label, hint, primary) {
  const b = el("button", "btn small" + (primary ? " primary" : ""), label);
  if (hint) tip(b, hint);
  return b;
}

// -- the house book
// How this house works, chapter by chapter. Add info leads — for the whole
// book, or on each chapter — and opens a box where what is typed is handed
// to brAIn to write in (nothing typed asks it to fill the book in by
// itself). Every line can be corrected in place or taken out, and what a
// person wrote survives the run that rewrites the book (the server's
// `house_book.merge`). Sharing a copy is behind ⋯, because it is rarer.
const bookView = { q: "", section: "", room: "", editing: "", addFor: "" };

function bookChapters(st) {
  const list = (st && st.sections) || [];
  if (list.length) return list;
  return ((st && st.book && st.book.sections) || []).map((s) => ({ key: s.key, title: s.title }));
}

function bookEntryMatches(e, skip) {
  if (skip !== "room" && bookView.room && !(e.rooms || []).includes(bookView.room)) return false;
  const words = bookView.q.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length) {
    const hay = (e.text + " " + (e.sources || []).map((x) => x.label).join(" ")).toLowerCase();
    if (!words.every((w) => hay.includes(w))) return false;
  }
  return true;
}

function renderUpBook() {
  const host = $("#upBook");
  if (!host) return;
  const st = upState.book || {};
  const book = st.book;
  const chapters = bookChapters(st);
  const titleOf = (key) => (chapters.find((c) => c.key === key) || {}).title || key;

  // Status: a run in flight, a run that failed, a schedule that held.
  const status = $("#bookStatus");
  const fresh = upStatus(st, st.subject
    ? `Writing the house book — ${titleOf(st.subject)}…`
    : "Writing the house book…");
  fresh.id = "bookStatus";
  if (status) status.replaceWith(fresh);
  const add = $("#bookAdd");
  if (add) add.disabled = !!st.running;

  // ⋯: sharing a copy, which is a rarer thing than reading or adding.
  const moreHost = $("#bookMoreHost");
  if (moreHost) {
    moreHost.textContent = "";
    if (book) {
      moreHost.appendChild(cardMenuButton(() => bookMenuItems(upState.book || {})));
    }
  }

  // The meta line: when, what was left out, and the safety sentence a
  // sitter is told too — on screen whether or not the book is shared.
  const meta = $("#bookMeta");
  meta.textContent = "";
  const line = el("p", "upline muted");
  if (book && book.at) {
    line.appendChild(el("span", null, `Updated ${timeAgo(new Date(book.at * 1000).toISOString())}`));
    if (book.uncited) {
      line.appendChild(el("span", null, ` · ${book.uncited} sentence${book.uncited === 1 ? "" : "s"} `
        + "left out for citing nothing brAIn could check"));
    }
    line.appendChild(el("span", null, " · "));
  }
  line.appendChild(el("span", "booksafe",
    "Every sentence names what it came from; codes and passwords are left out."));
  meta.appendChild(line);
  if (st.published) {
    const wrap = el("p", "upline muted uplink");
    wrap.appendChild(el("span", null, "Shared at "));
    const url = location.origin + st.published.path;
    const a = el("a", null, url);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener";
    wrap.appendChild(a);
    const revoke = el("button", "btn small ghost", "Stop sharing");
    tip(revoke, "Takes the link down: deletes the copy and changes the address, so "
      + "the old link stops working even for somebody who saved it");
    revoke.addEventListener("click", () => bookRevoke(revoke));
    wrap.appendChild(revoke);
    meta.appendChild(wrap);
  }

  const body = $("#bookBody");
  body.textContent = "";
  const filters = $("#bookFilters");
  const sections = (book && book.sections) || [];
  const total = sections.reduce((n, sec) => n + sec.entries.length, 0);
  if (!book || !total) {
    filters.hidden = true;
    if (!st.running) {
      const empty = el("div", "bookempty");
      empty.appendChild(el("p", null, "No house book yet."));
      empty.appendChild(el("p", "muted",
        "Press Add info and leave the box blank, and brAIn writes one from your "
        + "automations, devices and what it has learned. Or type what you want "
        + "documented, and it writes that in."));
      body.appendChild(empty);
    }
    return;
  }
  filters.hidden = false;
  renderBookFilters(sections, titleOf);

  const filtering = !!(bookView.q || bookView.room || bookView.section);
  let shown = 0;
  for (const section of sections) {
    if (bookView.section && section.key !== bookView.section) continue;
    const entries = section.entries.filter((e) => bookEntryMatches(e));
    if (!entries.length) continue;
    shown += entries.length;
    const sec = el("section", "upbooksec");
    sec.dataset.section = section.key;
    const head = el("div", "booksechead");
    head.appendChild(el("h3", null, section.title));
    head.appendChild(el("span", "bookseccount", String(entries.length)));
    sec.appendChild(head);
    const ul = el("ul", "upbooklist");
    for (const entry of entries) ul.appendChild(bookEntryNode(entry));
    sec.appendChild(ul);
    // The chapter's own press sits under its lines, named for what it
    // does, so the head keeps the whole row for the chapter's title and
    // the press is never squeezed into a wrapped two-word block beside it.
    const more = el("button", "btn small ghost booksecadd", "Add to this section");
    tip(more, `Add to “${section.title}”, or have brAIn fill it in`);
    more.type = "button";
    more.disabled = !!st.running;
    more.addEventListener("click", () => openBookAdd(section.key));
    sec.appendChild(more);
    body.appendChild(sec);
  }
  if (!shown) {
    const none = el("div", "actempty");
    none.appendChild(document.createTextNode("Nothing in the house book matches. "));
    const clear = el("button", "btn-tertiary", "Clear the filters");
    clear.type = "button";
    clear.addEventListener("click", clearBookFilters);
    none.appendChild(clear);
    body.appendChild(none);
  }
  // The chapters nothing is written in yet, as presses: a book that is
  // meant to document the house says what it has not covered.
  if (!filtering) {
    const have = new Set(sections.map((sec) => sec.key));
    const missing = chapters.filter((c) => !have.has(c.key));
    if (missing.length) {
      const box = el("div", "bookgaps");
      box.appendChild(el("h3", null, "Not written yet"));
      const row = el("div", "bookgaprow");
      missing.forEach((c) => {
        const b = el("button", "pill", "＋ " + c.title);
        b.type = "button";
        b.disabled = !!st.running;
        b.addEventListener("click", () => openBookAdd(c.key));
        row.appendChild(b);
      });
      box.appendChild(row);
      body.appendChild(box);
    }
  }
}

function bookMenuItems(st) {
  const items = [];
  if (!st.published) {
    items.push(["↗", "Share a copy",
      "A private address Home Assistant serves, for a sitter's phone",
      () => upPress($("#bookAdd"), "book", "api/house_book/publish", null,
        () => "Shared — the link is under the title")]);
  } else {
    items.push(["⧉", "Copy the link", "The address of the shared copy",
      () => copyText(location.origin + st.published.path)
        .then((ok) => toast(ok ? "Link copied" : "Could not copy — the link is under the title"))]);
    items.push(["✕", "Stop sharing", "Deletes the copy and changes the address",
      () => bookRevoke(null)]);
  }
  items.push(["↻", "Rewrite the whole book",
    "One run over the house; the lines you wrote or corrected stay",
    () => startBookAdd("", "")]);
  return items;
}

function bookRevoke(btn) {
  if (!window.confirm("Delete the shared link? Anybody who has it loses the "
    + "house book; the book itself stays here.")) return;
  upPress(btn || $("#bookAdd"), "book", "api/house_book/revoke", null,
    () => "Link deleted — it no longer works");
}

function renderBookFilters(sections, titleOf) {
  const all = sections.flatMap((sec) => sec.entries.map((e) => ({ ...e, _sec: sec.key })));
  // The room picker, counted under the words and the chapter; the chapter
  // pills, counted under the words and the room. Each facet never counts
  // its own filter, so picking one never hides the others.
  const roomSel = $("#bookRoom");
  const rooms = new Map();
  all.filter((e) => (!bookView.section || e._sec === bookView.section)
    && bookEntryMatches(e, "room"))
    .forEach((e) => (e.rooms || []).forEach((r) => rooms.set(r, (rooms.get(r) || 0) + 1)));
  roomSel.textContent = "";
  const anyRoom = el("option", null, "Any room");
  anyRoom.value = "";
  roomSel.appendChild(anyRoom);
  [...rooms.keys()].sort((a, b) => a.localeCompare(b)).forEach((r) => {
    const opt = el("option", null, `${r} (${rooms.get(r)})`);
    opt.value = r;
    roomSel.appendChild(opt);
  });
  if (bookView.room && !rooms.has(bookView.room)) {
    const opt = el("option", null, bookView.room);
    opt.value = bookView.room;
    roomSel.appendChild(opt);
  }
  roomSel.value = bookView.room;
  roomSel.hidden = !rooms.size && !bookView.room;

  const host = $("#bookSecs");
  host.textContent = "";
  const counts = sections.map((sec) => ({
    id: sec.key, label: sec.title,
    count: sec.entries.filter((e) => bookEntryMatches(e)).length,
  })).filter((c) => c.count || c.id === bookView.section);
  const pills = [{ id: "", label: "Everything", count: counts.reduce((n, c) => n + c.count, 0) }]
    .concat(counts);
  const pick = el("select", "sel actkindsel");
  pick.setAttribute("aria-label", "Chapter");
  pills.forEach((k) => {
    const opt = el("option", null, `${k.label} (${k.count})`);
    opt.value = k.id;
    pick.appendChild(opt);
  });
  pick.value = bookView.section;
  pick.addEventListener("change", () => { bookView.section = pick.value; renderUpBook(); });
  host.appendChild(pick);
  pills.forEach((k) => {
    const on = bookView.section === k.id;
    const b = el("button", "pill" + (on ? " active" : ""));
    b.type = "button";
    b.appendChild(el("span", null, k.label));
    b.appendChild(el("span", "pillcount", String(k.count)));
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.addEventListener("click", () => {
      bookView.section = on && k.id ? "" : k.id;
      renderUpBook();
    });
    host.appendChild(b);
  });

  const box = $("#bookActive");
  box.textContent = "";
  const parts = [];
  if (bookView.q) parts.push(["Words", `“${bookView.q}”`, () => {
    bookView.q = ""; $("#bookSearch").value = "";
  }]);
  if (bookView.room) parts.push(["Room", bookView.room, () => { bookView.room = ""; }]);
  if (bookView.section) parts.push(["Chapter", titleOf(bookView.section),
    () => { bookView.section = ""; }]);
  box.hidden = !parts.length;
  parts.forEach(([label, value, clear]) => {
    const tag = el("button", "filtertag");
    tag.type = "button";
    tag.appendChild(el("span", "ftlabel", label));
    tag.appendChild(el("span", null, value));
    tag.appendChild(el("span", "ftx", "✕"));
    tag.setAttribute("aria-label", `Remove filter ${label}: ${value}`);
    tag.addEventListener("click", () => { clear(); renderUpBook(); });
    box.appendChild(tag);
  });
  if (parts.length > 1) {
    const clearAll = el("button", "btn-tertiary", "Clear all");
    clearAll.type = "button";
    clearAll.addEventListener("click", clearBookFilters);
    box.appendChild(clearAll);
  }
}

function clearBookFilters() {
  bookView.q = ""; bookView.room = ""; bookView.section = "";
  const i = $("#bookSearch"); if (i) i.value = "";
  renderUpBook();
}

// A household id in the book's prose as the name a person knows it by, or
// failing that the words in its object id ("script.night_lights" → "night
// lights"): an id is never household text (1600). Only a real Home Assistant
// domain is read as an id, so "e.g" or "3.5" are left alone.
const BOOK_DOMAINS = "automation|script|scene|light|switch|sensor|binary_sensor|climate|"
  + "cover|fan|lock|media_player|input_boolean|input_number|input_select|input_text|"
  + "input_datetime|input_button|number|select|button|camera|vacuum|water_heater|"
  + "alarm_control_panel|valve|siren|humidifier|device_tracker|person|zone|update|"
  + "weather|sun|event|todo|calendar|remote|lawn_mower";
const BOOK_ID = new RegExp(`\\b(?:${BOOK_DOMAINS})\\.([a-z0-9_]+)\\b`, "g");
function bookPlain(text) {
  const names = state.names || {};
  return String(text || "").replace(BOOK_ID, (id, obj) =>
    (names[id] && names[id].name) ? names[id].name : obj.replace(/_/g, " "));
}

// What a citation chip says: the name of what the line came from. A fact's
// chip is the word for what it is and the fact's own sentence moves to a
// note under the line; anything else is cited by its name however long it
// is (the chip wraps), because a long automation name printed as a loose
// line under a generic "An automation" chip read as part of the sentence
// (#2285). The kind's word is for a source with no name. `note` is "" unless
// there is a fact's sentence to read.
const BOOK_KIND_WORDS = { automation: "An automation", script: "A script", scene: "A scene",
  area: "A room", entity: "A device", fact: "Something brAIn learned" };
function bookChip(src, entry) {
  let label = bookPlain(src.label || "").trim();
  // An automation or script with no name of its own is cited by its id.
  if (/^[a-z0-9]+(_[a-z0-9]+)+$/.test(label)) label = label.replace(/_/g, " ");
  const kind = String(src.key || "").split(":")[0];
  const kindWord = BOOK_KIND_WORDS[kind] || "";
  if (kind === "fact") {
    const same = String(entry.text || "").replace(/\W+/g, "").toLowerCase()
      === label.replace(/\W+/g, "").toLowerCase();
    return { name: kindWord, note: label && !same ? label : "" };
  }
  return { name: label || kindWord || "A source", note: "" };
}

// One line of the book: its words, what they came from, and the two
// presses every line has — correct it, or take it out — behind its ⋯.
function bookEntryNode(entry) {
  const li = el("li", "bookentry");
  li.dataset.id = entry.id || "";
  if (bookView.editing && bookView.editing === entry.id) {
    const box = el("textarea", "bookedit");
    box.value = entry.text;
    box.rows = Math.min(6, Math.max(2, Math.ceil(entry.text.length / 70)));
    box.maxLength = 400;
    box.setAttribute("aria-label", "Edit this line");
    li.appendChild(box);
    const row = el("div", "bookeditrow");
    const save = el("button", "btn small primary", "Save");
    const cancel = el("button", "btn small ghost", "Cancel");
    save.addEventListener("click", async () => {
      const text = box.value.trim();
      if (!text) { toast("Type the line first — or Delete it"); return; }
      save.disabled = true;
      try {
        upState.book = { ...upState.book, ...await api(
          `api/house_book/entry/${encodeURIComponent(entry.id)}`,
          { method: "POST", body: JSON.stringify({ text }) }) };
        bookView.editing = "";
        renderUpBook();
        toast("Saved — a rewrite keeps your wording");
      } catch (e) { save.disabled = false; toast(e.message); }
    });
    cancel.addEventListener("click", () => { bookView.editing = ""; renderUpBook(); });
    box.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") cancel.click();
      if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) save.click();
    });
    row.append(save, cancel);
    li.appendChild(row);
    // Caret to the end on open, unless somebody is already in the box: moving
    // their selection would turn a replace into an append.
    setTimeout(() => {
      if (document.activeElement === box) return;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }, 0);
    return li;
  }
  li.appendChild(el("span", "booktext", bookPlain(entry.text)));
  // Under the sentence, one row: where it came from, then ⋯ holding Edit
  // and Delete — so the sentence has the card's whole width and is never
  // squeezed into a column beside two icons.
  const foot = el("div", "bookfoot");
  const chips = el("span", "upchips");
  const notes = [];
  for (const src of entry.sources || []) {
    const chip = bookChip(src, entry);
    chips.appendChild(el("span", "upchip" + (src.key === "you" ? " you" : ""), chip.name));
    if (chip.note) notes.push(chip.note);
  }
  // A fact's own sentence is ordinary text under the line.
  notes.forEach((n) => li.appendChild(el("p", "booknote", n)));
  if (entry.edited) chips.appendChild(el("span", "upchip you", "Edited by you"));
  foot.appendChild(chips);
  const menu = cardMenuButton([
    ["✎", "Edit this line", "Correct the words; a rewrite keeps your wording",
      () => { bookView.editing = entry.id; renderUpBook(); }],
    ["✕", "Delete this line", "Takes it out of the house book",
      () => bookDeleteEntry(entry)],
  ]);
  menu.classList.add("bookact");
  menu.setAttribute("aria-label", "Edit or delete this line");
  foot.appendChild(menu);
  li.appendChild(foot);
  return li;
}

async function bookDeleteEntry(entry) {
  if (!window.confirm("Take this line out of the house book?")) return;
  try {
    upState.book = { ...upState.book, ...await api(
      `api/house_book/entry/${encodeURIComponent(entry.id)}`,
      { method: "POST", body: JSON.stringify({ delete: true }) }) };
    renderUpBook();
    toast("Taken out");
  } catch (e) { toast(e.message); }
}

// The Add info box, for the whole book or one chapter.
function openBookAdd(section) {
  const st = upState.book || {};
  const chapters = bookChapters(st);
  bookView.addFor = section || "";
  const title = section ? (chapters.find((c) => c.key === section) || {}).title : "";
  $("#bookAddTitle").textContent = title ? `Add to “${title}”` : "Add to the house book";
  const sel = $("#bookAddSec");
  sel.textContent = "";
  const auto = el("option", null, "Let brAIn choose");
  auto.value = "";
  sel.appendChild(auto);
  chapters.forEach((c) => {
    const opt = el("option", null, c.title);
    opt.value = c.key;
    sel.appendChild(opt);
  });
  sel.value = section || "";
  $("#bookAddSecRow").hidden = !!section;
  $("#bookAddText").value = "";
  syncBookAdd();
  openBox("#bookAddModal");
  setTimeout(() => $("#bookAddText").focus(), 50);
}

function syncBookAdd() {
  const text = $("#bookAddText").value.trim();
  const section = bookView.addFor || $("#bookAddSec").value;
  const where = section ? "this chapter" : "the book";
  $("#bookAddGo").textContent = text ? "Add" : (section ? "Fill it in" : "Write the book");
  $("#bookAddAsIs").hidden = !text;
  $("#bookAddHint").textContent = text
    ? "brAIn writes this into the book in plain sentences, cited to you — one Claude run."
    : `Leave it blank and brAIn fills ${where} in from your automations, devices `
      + "and what it has learned — one Claude run. Lines you wrote or corrected stay.";
}

async function startBookAdd(text, section) {
  const btn = $("#bookAdd");
  const data = await upPress(btn, "book", "api/house_book/add", { text, section },
    () => (text ? "Adding it — a minute or so" : "Writing — it takes a minute or two"));
  if (data) closeBox("#bookAddModal");
}

$("#bookAdd")?.addEventListener("click", () => openBookAdd(""));
$("#bookAddClose")?.addEventListener("click", () => closeBox("#bookAddModal"));
$("#bookAddModal")?.addEventListener("click", (ev) => {
  if (ev.target === $("#bookAddModal")) closeBox("#bookAddModal");
});
$("#bookAddText")?.addEventListener("input", syncBookAdd);
$("#bookAddSec")?.addEventListener("change", syncBookAdd);
$("#bookAddGo")?.addEventListener("click", () => startBookAdd(
  $("#bookAddText").value.trim(), bookView.addFor || $("#bookAddSec").value));
$("#bookAddAsIs")?.addEventListener("click", async () => {
  const text = $("#bookAddText").value.trim();
  if (!text) return;
  const section = bookView.addFor || $("#bookAddSec").value || "other";
  try {
    upState.book = { ...upState.book, ...await api("api/house_book/write", {
      method: "POST", body: JSON.stringify({ text, section }) }) };
    closeBox("#bookAddModal");
    renderUpBook();
    toast("Added as written");
  } catch (e) { toast(e.message); }
});
(function wireBookSearch() {
  const input = $("#bookSearch");
  if (!input) return;
  input.addEventListener("input", () => { bookView.q = input.value.trim(); renderUpBook(); });
  $("#bookRoom").addEventListener("change", (ev) => {
    bookView.room = ev.currentTarget.value;
    renderUpBook();
  });
})();

// The names-and-rooms table and the assessed updates are cards in Today's
// queue (makeTidyCard / makeUpdateCard); the overnight check and the access
// review are ⚙ › Diagnostics'. Nothing of the Upkeep pane is left but the
// house book above, which House › House book renders.

// ------------------------------------------------------------ the house now
// The words for what the house is doing (`/api/situation`, built by
// `panel/situation.py`), read by House › What happened's top line. The
// situation panel and calendar picker that sat over the old Findings feed
// are gone: the line is What happened's, the calendars are ⚙ › Sources'.
// The mode is a WORD and never a colour alone.
const HOUSE_MODE_WORDS = {
  home: "Someone's home",
  away: "Nobody's home",
  asleep: "Settled for the night",
  waking: "Waking up",
  guests: "Guests are here",
  unknown: "Not sure what the house is doing",
};
// ---------------------------------------------------------------------------
// Who hears what, when — the household's notification sentence (W2D)
// ---------------------------------------------------------------------------
//
// One sentence in the household's own words, saved on change like every
// other control in ⚙, and under it the lines a learned suggestion added —
// each on its own row with its own Remove, because a clause spliced into
// somebody's sentence is one they cannot find again to take out. The box
// is not overwritten while it has focus: `refreshOpenSettings` already
// skips a dialog with focus inside it, and a save re-renders only after
// the change that triggered it has landed.
// The severity floor the house set, in words: what reaches a phone. A
// function with its own table, so ⚙'s summary row can say it whenever it
// is drawn.
function notifyFloorWords(level) {
  const words = {
    critical: "urgent alerts only",
    serious: "serious problems and urgent alerts",
    warning: "smaller problems, serious problems and urgent alerts",
    info: "everything brAIn finds",
  };
  return words[level] || words.critical;
}

// The rule as it stands, in plain words: the level, then what is added to
// it (#1598).
function notifyRuleWords(settings) {
  const policy = String(settings.notify_policy || "").trim();
  const extra = Array.isArray(settings.notify_policy_learned)
    ? settings.notify_policy_learned.length : 0;
  let said = "Right now: brAIn notifies you about "
    + `${notifyFloorWords(settings.notify_level || settings.notify_min_severity)}.`;
  if (policy) said += ` It also follows your note, \u201c${policy}\u201d.`;
  if (extra) said += ` ${extra === 1 ? "1 line" : `${extra} lines`} added from your answers also apply.`;
  if (settings.speak_first === true) said += " Urgent problems are also said aloud.";
  return said;
}

function renderNotifyPolicy(settings) {
  // Speaking first is strictly opt-in, so only an explicit true ticks it:
  // a setting that arrived missing or malformed reads as off.
  const speak = $("#setSpeakFirst");
  if (speak) speak.checked = settings.speak_first === true;
  const box = $("#setNotifyPolicy");
  if (!box) return;
  if (document.activeElement !== box) box.value = settings.notify_policy || "";
  // The level: the one pressed here, else the add-on option's, which is
  // what decides until somebody presses one (#1598).
  const level = $("#setNotifyLevel");
  if (level) {
    const chosen = String(settings.notify_level || "");
    level.value = chosen || String(settings.notify_min_severity || "critical");
    if (!level.value) level.value = "critical";
    paintChoices("setNotifyLevel");
  }
  const reset = $("#setNotifyLevelReset");
  if (reset) reset.classList.toggle("hidden", !settings.notify_level);
  // The rule as it stands, in words, before the box that refines it.
  const now = $("#setNotifyNow");
  if (now) now.textContent = notifyRuleWords(settings);
  const list = $("#setNotifyLearned");
  const learned = Array.isArray(settings.notify_policy_learned)
    ? settings.notify_policy_learned : [];
  list.textContent = "";
  list.classList.toggle("hidden", !learned.length);
  if (!learned.length) return;
  // On the page, not behind a disclosure: these lines change what reaches
  // somebody's phone, and a fold naming how many was one more thing in ⚙
  // nobody opened. Each is its own row with its own Remove.
  list.appendChild(el("p", "setlearnedhead", learned.length === 1
    ? "1 line added from your answers"
    : `${learned.length} lines added from your answers`));
  learned.forEach((item) => {
    const row = el("div", "setlearnedrow");
    row.appendChild(el("span", "setlearnedtext", item.clause || ""));
    const remove = el("button", "btn ghost", "Remove");
    remove.type = "button";
    remove.setAttribute("aria-label", "Remove: " + (item.clause || ""));
    remove.addEventListener("click", () => {
      const keep = learned.filter((c) => c.id !== item.id);
      saveSettings({ notify_policy_learned: keep }, "Removed — that line no longer applies");
    });
    row.appendChild(remove);
    list.appendChild(row);
  });
}

$("#setNotifyLevel").addEventListener("change", () => {
  const id = $("#setNotifyLevel").value;
  saveSettings({ notify_level: id }, `Saved — brAIn will notify you about ${notifyFloorWords(id)}`);
});
$("#setNotifyLevelReset").addEventListener("click", () => {
  saveSettings({ notify_level: "" }, "Back to the add-on's setting");
});

$("#setNotifyPolicy").addEventListener("change", async () => {
  const saved = $("#setNotifySaved");
  const data = await saveSettings({ notify_policy: $("#setNotifyPolicy").value.trim() },
    "Saved — brAIn will time and word notifications by it");
  // The page says it too, where the box is: a toast is gone before it is read.
  if (saved) saved.textContent = data
    ? "Saved. brAIn will time and word notifications by it."
    : "Not saved. Press outside the box to try again.";
});

$("#setSpeakFirst").addEventListener("change", () => {
  const on = $("#setSpeakFirst").checked;
  saveSettings({ speak_first: on }, on
    ? "On — an urgent problem is said aloud where somebody is, then sent to the phone"
    : "Off — problems go to the phone only");
});

// ---------------------------------------------------------------------------
// Every change is a contract: what a plan will do, exactly; the restore a
// fix's calls can be undone with; and what the acting half has done lately.
// ---------------------------------------------------------------------------

// The typed half of a plan, under its steps: why it cannot be applied, what
// will be different, how brAIn will check it held, and — for an edit to an
// automation — the exact bytes it will change and what a replay of the
// old and new config says. Every sentence here is the server's; this only
// lays them out.
function planContract(box, plan) {
  if (plan.ops_refused) box.appendChild(el("p", "findrisk", plan.ops_refused));
  if (!plan.can_fix) return;
  if (plan.expected_effect) {
    box.appendChild(el("p", "planeffect", `Once it works: ${plan.expected_effect}`));
  }
  (plan.preview || []).forEach((p) => {
    if (!p || !p.diff) return;
    const det = el("details", "plandiff");
    det.appendChild(el("summary", null, "The exact change to automations.yaml"));
    det.appendChild(el("pre", null, p.diff));
    box.appendChild(det);
    const line = planReplayLine(p);
    if (line) box.appendChild(el("p", "planreplay", line));
  });
  if (plan.verify_text) box.appendChild(el("p", "planverify", plan.verify_text));
}

function planReplayLine(p) {
  const r = p.replay;
  if (p.replay_note) return p.replay_note;
  if (!r) return "";
  if (r.refused || r.error) return `brAIn could not replay it: ${r.error || "unknown"}`;
  const days = Math.round(r.days ?? 7);
  const after = r.would_run ?? 0;
  const was = p.replay_before;
  const times = (n) => `${n} ${n === 1 ? "time" : "times"}`;
  if (was && !was.refused && !was.error) {
    return `Over the last ${days} days it ran ${times(was.would_run ?? 0)} as it `
      + `is; with this change it would have run ${times(after)}.`;
  }
  return `Over the last ${days} days the changed automation would have run ${times(after)}.`;
}

// A press, never a timer: the server sets each entity back to the state the
// chokepoint recorded before brAIn's call, then reads it again and answers
// per entity. Refusals (protected, less secure, a reading) come back as
// lines too, so the toast is the summary and the card carries the detail.
function addRestoreButton(f, add, btns) {
  const b = add(el("button", "btn small ghost", "⟲  Put them back"));
  tip(b, "Set what brAIn's service calls changed back to how brAIn recorded "
    + "it before. Each entity answers for itself; you press this, brAIn "
    + "never does it on its own.");
  b.addEventListener("click", async () => {
    btns.forEach((x) => { x.disabled = true; });
    try {
      const data = await api(`api/finding/${f.ts}/restore`, { method: "POST" });
      takeFindings(data);
      syncFeed();
      renderFindings();
      const back = (data.restored || []).filter((r) => r.restored).length;
      const total = (data.restored || []).length;
      toast(`Put back ${back} of ${total} — the card says which`);
    } catch (e) {
      toast("Could not put them back: " + e);
      btns.forEach((x) => { x.disabled = false; });
    }
  });
}

function actingDiagRows(d) {
  const a = (d && d.acting) || null;
  if (!a) return [];
  if (a.error) return [diagRow("Changes and the action gate", esc(a.error), true)];
  const iv = a.interventions || {};
  const g = a.gate || {};
  const t = a.tripwire || {};
  const fu = a.followup || {};
  const items = [
    `<li>${iv.rows ?? 0} change${iv.rows === 1 ? "" : "s"} brAIn made: `
      + `${iv.watching ?? 0} being watched, ${iv.held ?? 0} held, `
      + `${iv.regressed ?? 0} came back, ${iv.could_not_check ?? 0} could not be checked`
      + (iv.next_look_at ? ` — next look ${esc(timeUntil(iv.next_look_at))}` : "")
      + "</li>",
    `<li>Follow-up looks: ${fu.looks ?? 0} taken, ${fu.deferred ?? 0} held by a gate`
      + (fu.last_error ? ` — <i>${esc(fu.last_error)}</i>` : "") + "</li>",
    `<li>Action gate: ${g.asked ?? 0} asked — ${g.allow ?? 0} let through, `
      + `${g.ask ?? 0} asked you, ${g.deny ?? 0} refused (${g.fast_path ?? 0} with no `
      + `model, ${g.undecided ?? 0} undecided)</li>`,
    `<li>Tripwire: ${t.entities ? `${t.entities} guarded` : "none set up"}`
      + (t.tripped ? `, tripped ${t.tripped} time${t.tripped === 1 ? "" : "s"}` : "")
      + (t.file_error ? ` — <i>${esc(t.file_error)}</i>` : "") + "</li>",
  ];
  const hr = a.house_rules || {};
  items.push(`<li>House rules: ${hr.rules ? `${hr.compiled ?? 0} of ${hr.rules} `
    + "checked on every action" : "none written"}`
    + ((hr.not_compiled || []).length ? ` — <i>not understood: `
      + `${(hr.not_compiled || []).map(esc).join("; ")}</i>` : "")
    + (hr.error ? ` — <i>${esc(hr.error)}</i>` : "") + "</li>");
  const button = t.entities ? "" : '<button class="btn small" id="tripwireMake" '
    + 'aria-label="Run: make a tripwire entity">Run</button> '
    + '<span class="hint">Make a tripwire entity nothing should ever act on.</span>';
  return [diagRow("Changes and the action gate",
    `<ul>${items.join("")}</ul>${button}`,
    !!(iv.error || t.file_error || hr.error))];
}

// House rules, in ⚙ → Permissions. Read when that section opens; saved by
// a press, because a rule is compiled once (one Claude run) on the save.
async function loadSetHouseRules() {
  const box = $("#setHouseRules");
  if (!box || document.activeElement === box) return;
  try {
    const data = await api("api/house-rules");
    box.value = (data.rules || []).map((r) => r.text).join("\n");
    const missed = (data.rules || []).filter((r) => r.compiled === false);
    $("#setHouseRulesNote").textContent = missed.length
      ? `${missed.length} not understood: ${missed[0].error || missed[0].text}` : "";
  } catch (err) { /* the box stays as it was; saving still works */ }
}

$("#setHouseRulesSave").addEventListener("click", async () => {
  const btn = $("#setHouseRulesSave");
  const rules = $("#setHouseRules").value.split("\n").map((t) => t.trim())
    .filter(Boolean);
  btn.disabled = true;
  try {
    const data = await api("api/house-rules", {
      method: "POST", body: JSON.stringify({ rules }) });
    const missed = (data.rules || []).filter((r) => !r.compiled);
    $("#setHouseRulesNote").textContent = missed.length
      ? `${missed.length} not understood: ${missed[0].error}` : "";
    toast(missed.length
      ? `Saved — ${missed.length} not understood: ${missed[0].error}`
      : "House rules saved");
    if (advancedLoaded) loadDiagnostics();
  } catch (err) {
    toast("Could not save the rules: " + err);
  } finally {
    btn.disabled = false;
  }
});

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
        if (r.last_reason) v.appendChild(el("span", "faultsay", `Your last reason: \u201c${r.last_reason}\u201d`));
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
      if (r.last_reason) v.appendChild(el("span", "faultsay", `Your last reason: \u201c${r.last_reason}\u201d`));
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
    v.appendChild(document.createTextNode(
      scored ? ` · ${scoreCount(scored)} · not raised any more` : " · not raised any more"));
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
      setUpkeepLine(host, "It runs once a night, after 03:00, and costs nothing on a quiet night.");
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
// pass that lands while you are editing never overwrites the box. Read
// when the fold opens, never before: it is the whole document.
// `kDoc` is declared with the fold handlers above, which can run first.

async function loadKnowledgeDoc() {
  let data;
  try {
    data = await api("api/knowledge");
  } catch (e) {
    $("#kDocView").textContent = "Could not read memory: " + e.message;
    return;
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
  items.slice().reverse().forEach((f) => {
    const row = el("div", "kdocitem");
    row.appendChild(el("span", "kdoctext", f.text || ""));
    if (f.source) row.appendChild(el("span", "hint", ` ${kSourceLabel(f.source)}`));
    queue.appendChild(row);
  });
  const hidden = Math.max(0, count - items.length);
  if (hidden) queue.appendChild(el("p", "hint tight", `…and ${hidden} more waiting.`));
  if (kDoc.editing) return;
  kDoc.text = data.shared_memory || "";
  const view = $("#kDocView");
  if (kDoc.text.trim()) {
    view.innerHTML = mdToHtml(kDoc.text);
  } else {
    view.textContent = "Nothing learned yet. Edit starts the document.";
  }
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

$("#kDocEdit").addEventListener("click", () => {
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
    await api("api/memory", { method: "PUT", body: JSON.stringify({ text }) });
    kDoc.text = text;
    kDocEditing(false);
    toast("Memory saved");
    loadKnowledgeDoc();
    loadContextMap();
  } catch (e) {
    toast(e.message);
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
const setCalendarsState = { data: null, saving: false };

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
  const available = data.available || [];
  const chosen = new Set(data.calendars || []);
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
  if (setCalendarsState.saving) return;
  setCalendarsState.saving = true;
  const picked = [...document.querySelectorAll("#setCalendars input[data-cal]")]
    .filter((t) => t.checked).map((t) => t.dataset.cal);
  try {
    await api("api/settings", { method: "PUT",
      body: JSON.stringify({ occasion_calendars: picked }) });
    if (setCalendarsState.data) setCalendarsState.data.calendars = picked;
    toast(picked.length ? "brAIn will read those calendars tonight."
      : "brAIn will not read any calendar.");
  } catch (err) {
    toast("Could not save: " + err.message);
  } finally {
    setCalendarsState.saving = false;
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
    toast("Could not make the tripwire: " + err);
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
  const all = Array.isArray(data.cameras) ? data.cameras : [];
  // A robot vacuum publishes its floor map as a camera entity, and a house
  // with a few of them had nine "cameras" here that show no room at all.
  // Left out unless one is already ticked, because a tick nobody can see is
  // a tick nobody can take back.
  const cams = all.filter((c) => c.allowed || !isMapCamera(c));
  const maps = all.length - cams.length;
  if (!cams.length && !maps) {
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
    if (cam.name && cam.name !== cam.entity_id) {
      words.appendChild(el("span", "subtext", ` ${cam.entity_id}`));
    }
    label.appendChild(words);
    box.appendChild(label);
  });
  if (maps) {
    box.appendChild(el("p", "hint tight", maps === 1
      ? "1 vacuum map is left out — it is published as a camera but shows no room."
      : `${maps} vacuum maps are left out — they are published as cameras but show no room.`));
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
  await saveSettings({ camera_confirm: picked },
    picked.length ? `brAIn may look at ${picked.length} camera${picked.length > 1 ? "s" : ""}`
      : "brAIn will not look at any camera on its own");
}

// ------------------------------------------------- ask brAIn about anything
//
// Right-click, or press and hold on a touch screen, anywhere in the panel and
// brAIn is asked about that thing: a card, a to-do, a fact, a setting, a row
// of history. It opens a Claude Code conversation in the terminal whose first
// message is what was pressed, so "you do this" works whether or not the
// panel has a button for it — and when brAIn cannot, the conversation is
// where it says whether that is a gap in brAIn (and offers to report it) or
// something outside what it can reach.
//
// What it leaves alone: a text box (its own menu is the one wanted there), a
// selection (copying it is), the terminal itself, a link, and shift+right
// click, which is always the browser's.
const HOLD_MS = 550;
const HOLD_SLOP = 10;
const ASK_TEXT_MAX = 1500;

function askableAt(node) {
  if (!(node instanceof Element)) return null;
  if (node.closest("input, textarea, select, [contenteditable], iframe, a[href], #askAbout, .modal.open")) return null;
  if (node.closest("#viewTerminal")) return null;
  // A thing the panel draws as one: a card, a row of a list, a setting.
  const known = node.closest("article, .card, .qcard, .todorow, .crrow, li, tr, "
    + "label, .setgroup > *, .factrow, .hbentry, .histrow, details");
  if (known && !known.matches(".view, main") && (known.innerText || "").trim().length >= 12) {
    return known;
  }
  // Otherwise the smallest block that says something: walk up until there
  // is enough text to be a thing, and stop before a whole page.
  let el = node;
  while (el && el !== document.body) {
    if (el.matches(".view, main, .wrap, #app")) break;
    const text = (el.innerText || "").trim();
    const disp = getComputedStyle(el).display;
    const block = disp !== "inline" && disp !== "contents";
    if (block && text.length >= 40) return el;
    el = el.parentElement;
  }
  return null;
}

function askContext(el) {
  const text = (el.innerText || "").replace(/\n{3,}/g, "\n\n").trim();
  const ids = [];
  for (let n = el; n && n !== document.body; n = n.parentElement) {
    for (const [k, v] of Object.entries(n.dataset || {})) {
      if (v && v.length < 80 && /^(ts|id|entity|case|view|kind|key|source|tab)/.test(k)) {
        ids.push(`${k}=${v}`);
      }
    }
    if (n.id && !/^(app|main)$/.test(n.id)) ids.push(`#${n.id}`);
  }
  const tab = document.querySelector(".viewtab.active");
  const where = [tab && tab.innerText.trim(), currentView].filter(Boolean).join(" › ");
  return {
    where,
    text: text.length > ASK_TEXT_MAX ? text.slice(0, ASK_TEXT_MAX) + "…" : text,
    ids: [...new Set(ids)].slice(0, 12),
  };
}

function askPrompt(ctx, words) {
  const lines = [
    `I'm in the brAIn panel (${ctx.where || "somewhere"}) and pointed at this:`,
    "",
    ctx.text.split("\n").map((l) => "> " + l).join("\n"),
  ];
  if (ctx.ids.length) lines.push("", `(on the page: ${ctx.ids.join(", ")})`);
  lines.push("",
    words ? words
      : "Talk with me about it: what it is, what it means for the house, and what could be done.",
    "",
    "If I ask you to do something with it, do it, whether or not the panel "
    + "has a button for it. If brAIn cannot do it, say whether that is a gap "
    + "in brAIn itself (and offer to file it with report_bug) or something "
    + "outside what brAIn can reach.");
  return lines.join("\n");
}

function closeAskAbout() {
  const box = $("#askAbout");
  if (box) box.remove();
}

function openAskAbout(el, x, y) {
  closeAskAbout();
  const ctx = askContext(el);
  if (!ctx.text) return;
  el.classList.add("askflash");
  setTimeout(() => el.classList.remove("askflash"), 900);
  const box = el.ownerDocument.createElement("div");
  box.id = "askAbout";
  box.className = "askabout";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Ask brAIn about this");
  const head = el.ownerDocument.createElement("div");
  head.className = "aahead";
  head.textContent = "Ask brAIn about this";
  const snippet = el.ownerDocument.createElement("div");
  snippet.className = "aasnip";
  const heading = el.querySelector("h1, h2, h3, h4, .qtitle, .title, .todotitle, .ctitle");
  const firstLong = ctx.text.split("\n").map((l) => l.trim()).find((l) => l.length >= 16);
  snippet.textContent = ((heading && heading.innerText.trim()) || firstLong
    || ctx.text.split("\n")[0]).slice(0, 120);
  const input = el.ownerDocument.createElement("textarea");
  input.className = "aain";
  input.rows = 2;
  input.placeholder = "What do you want? (optional)";
  const row = el.ownerDocument.createElement("div");
  row.className = "aaacts";
  const cancel = el.ownerDocument.createElement("button");
  cancel.type = "button";
  cancel.className = "btn small";
  cancel.textContent = "Cancel";
  const go = el.ownerDocument.createElement("button");
  go.type = "button";
  go.className = "btn small primary";
  go.textContent = "Ask";
  const send = () => {
    if (go.disabled) return;
    const words = input.value.trim();
    const prompt = askPrompt(ctx, words);
    go.disabled = true;
    closeAskAbout();
    askAbout(prompt, null, words || `About ${snippet.textContent}`);
  };
  go.addEventListener("click", send);
  cancel.addEventListener("click", closeAskAbout);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
    if (e.key === "Escape") closeAskAbout();
  });
  row.append(cancel, go);
  box.append(head, snippet, input, row);
  document.body.appendChild(box);
  // Placed at the press, kept on the screen.
  const r = box.getBoundingClientRect();
  const left = Math.max(8, Math.min(x, window.innerWidth - r.width - 8));
  const top = Math.max(8, Math.min(y, window.innerHeight - r.height - 8));
  box.style.left = `${left}px`;
  box.style.top = `${top}px`;
  input.focus({ preventScroll: true });
}

document.addEventListener("contextmenu", (e) => {
  if (e.shiftKey) return;
  if (hold.fired && Date.now() - hold.fired < 1000) { e.preventDefault(); return; }
  const sel = window.getSelection && String(window.getSelection() || "");
  if (sel.trim()) return;
  const el = askableAt(e.target);
  if (!el) return;
  e.preventDefault();
  openAskAbout(el, e.clientX, e.clientY);
});

const hold = { timer: 0, x: 0, y: 0, fired: 0, target: null };
document.addEventListener("pointerdown", (e) => {
  if (e.pointerType === "mouse") return;
  clearTimeout(hold.timer);
  hold.x = e.clientX; hold.y = e.clientY; hold.target = e.target;
  hold.timer = setTimeout(() => {
    // A poll can redraw the list under a still finger; ask what is there now.
    const under = hold.target && hold.target.isConnected
      ? hold.target : document.elementFromPoint(hold.x, hold.y);
    const el = askableAt(under);
    if (!el) return;
    hold.fired = Date.now();
    openAskAbout(el, hold.x, hold.y);
  }, HOLD_MS);
}, { passive: true });
for (const type of ["pointerup", "pointercancel"]) {
  document.addEventListener(type, () => clearTimeout(hold.timer), { passive: true });
}
document.addEventListener("pointermove", (e) => {
  if (Math.abs(e.clientX - hold.x) > HOLD_SLOP || Math.abs(e.clientY - hold.y) > HOLD_SLOP) {
    clearTimeout(hold.timer);
  }
}, { passive: true });
window.addEventListener("scroll", () => clearTimeout(hold.timer), { passive: true, capture: true });
// The release after a hold is not a tap on whatever was held.
document.addEventListener("click", (e) => {
  if (hold.fired && Date.now() - hold.fired < 800 && !e.target.closest("#askAbout")) {
    e.preventDefault();
    e.stopPropagation();
  }
}, true);
document.addEventListener("pointerdown", (e) => {
  const box = $("#askAbout");
  if (box && !box.contains(e.target) && Date.now() - hold.fired > 800) closeAskAbout();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAskAbout(); });

// ---- ⚙ › Personality ------------------------------------------------------
//
// Who brAIn is in this house (`personality.py`, /api/personality): a name
// and a persona the person edits here, and the growth log a conversation
// adds to through `note_personality_change` — read-only on this page,
// newest first. Ask opens Claude Code in the terminal with the personality
// as the subject, so "talk to it about who it is" is one press.
const persState = { data: null };

async function loadPersonality() {
  const list = $("#persGrowth");
  if (!list) return;
  try {
    persState.data = await api("api/personality");
  } catch (e) {
    list.textContent = "";
    list.appendChild(el("li", "persempty", `Could not read the personality: ${e.message}`));
    return;
  }
  renderPersonality();
}

// The persona as the outline it is. A persona moved over from Morph's old
// PERSONA object is labelled parts — `line: …`, `born: …`, `who_i_am:` with
// `- item` lines under it, nested `key: value` lines indented — and was
// shown here as one raw box. A label is a few words at the start of a line
// with no indent (personality.py `_LABEL` is the same rule); words before
// the first label are an untitled lead, and a persona with no labels is its
// paragraphs under no title at all.
const PERS_LABEL = /^([A-Za-z][A-Za-z0-9_' -]{0,39}):(?:\s+(.*))?$/;
// Every key personality.py `TAGLINE_KEYS` reads as the tagline is titled so.
const PERS_TITLES = {
  line: "Tagline", tagline: "Tagline", "tag line": "Tagline", one_line: "Tagline",
  "one line": "Tagline", summary: "Tagline",
  name_why: "Why the name", why_the_name: "Why the name",
};

function personaTitle(key) {
  const k = String(key || "").trim();
  const known = PERS_TITLES[k.toLowerCase()];
  if (known) return known;
  const words = k.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim().toLowerCase()
    .replace(/\bi\b/g, "I");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function personaLabel(line) {
  if (!line || /^\s/.test(line)) return null;
  const m = PERS_LABEL.exec(line.trimEnd());
  if (!m || m[1].trim().split(/\s+/).length > 4) return null;
  return { key: m[1].trim(), value: (m[2] || "").trim() };
}

function personaSections(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let cur = { title: "", lines: [] };
  lines.forEach((line) => {
    const lab = personaLabel(line);
    if (lab) {
      if (cur.title || cur.lines.some((x) => x.trim())) out.push(cur);
      cur = { title: personaTitle(lab.key), lines: lab.value ? [lab.value] : [] };
    } else {
      cur.lines.push(line);
    }
  });
  if (cur.title || cur.lines.some((x) => x.trim())) out.push(cur);
  return out;
}

// One section's words: `- item` lines as a list, an indented `key: value`
// as its own titled line, anything else as paragraphs.
function personaBody(sec, lines) {
  let list = null;
  let para = [];
  const flush = () => {
    if (para.length) sec.appendChild(el("p", "", para.join("\n")));
    para = [];
  };
  lines.forEach((raw) => {
    const t = raw.trim();
    if (!t) { flush(); list = null; return; }
    const item = /^[-*•]\s+(.*)$/.exec(t);
    if (item) {
      flush();
      if (!list) { list = el("ul"); sec.appendChild(list); }
      list.appendChild(el("li", "", item[1]));
      return;
    }
    list = null;
    const sub = /^\s/.test(raw) ? PERS_LABEL.exec(t) : null;
    if (sub && sub[1].split(/\s+/).length <= 4) {
      flush();
      const p = el("p");
      p.appendChild(el("span", "perssub", personaTitle(sub[1]) + (sub[2] ? " · " : "")));
      if (sub[2]) p.appendChild(document.createTextNode(sub[2]));
      sec.appendChild(p);
      return;
    }
    para.push(t);
  });
  flush();
}

function renderPersonaSections(persona, cut) {
  const box = $("#persSections");
  box.textContent = "";
  // A persona the old cap cut ends in its "…": the note under the sections
  // says so, and the sections stop at the last word rather than pretending.
  const text = cut ? String(persona || "").replace(/\s*…\s*$/, "") : persona;
  const secs = personaSections(text);
  if (!secs.length) {
    box.appendChild(el("p", "persempty", "Nothing set yet. Press Edit to say how it speaks and behaves."));
    return;
  }
  secs.forEach((s, i) => {
    const sec = el("section", "perssec" + (!i && (!s.title || s.title === "Tagline") ? " lead" : ""));
    if (s.title) sec.appendChild(el("h4", "perssectitle", s.title));
    personaBody(sec, s.lines);
    box.appendChild(sec);
  });
}

function setPersonaEditing(on) {
  persState.editing = !!on;
  $("#persText").hidden = !on;
  $("#persSections").hidden = !!on;
  $("#persEdit").hidden = !!on;
  $("#persCancel").hidden = !on;
  if (on) $("#persText").focus();
}

function renderPersonality() {
  const d = persState.data || {};
  $("#persName").value = d.name || "";
  $("#persText").value = d.persona || "";
  // The one stored answer for which voice brAIn speaks with: findings and
  // cards quote it (`personality.identity`).
  if ($("#persVoice")) $("#persVoice").value = d.voice || "";
  renderPersonaSections(d.persona, !!d.cut_at_old_limit);
  renderHeaderChoice();
  $("#persCut").hidden = !d.cut_at_old_limit;
  setPersonaEditing(false);
  const list = $("#persGrowth");
  list.textContent = "";
  // The assistant's own overnight notes are listed under "How … is
  // growing" with a Remove each; this list is what the household settled.
  const growth = (Array.isArray(d.growth) ? d.growth : []).filter((g) => g.by !== "self");
  if (!growth.length) {
    list.appendChild(el("li", "persempty", "Nothing yet."));
  }
  growth.forEach((g) => {
    const li = el("li", "persentry");
    li.appendChild(el("span", "persdate", g.date || "Undated"));
    li.appendChild(el("span", "persline", g.text || ""));
    list.appendChild(li);
  });
  renderLearned();
  loadPresence();
}

// ---- ⚙ › Personality › What it has learned about being here ---------------
//
// The one paragraph the assistant keeps itself (`personality.py` `learned`,
// /api/personality/learned): the nightly reflection revises it whole, and the
// household may step it back (Undo), correct it (Edit, saved as theirs) or
// empty it (Clear). The notes under it are the dated trail of the same thing,
// so the paragraph is shown once, here.
function learnedWhen(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  return shortDate(ts);
}

function setLearnedEditing(on) {
  persState.learnedEditing = !!on;
  const l = (persState.data || {}).learned || {};
  $("#learnedEdit").hidden = !on;
  $("#learnedText").hidden = !!on;
  $("#learnedEditBtn").hidden = !!on;
  $("#learnedSave").hidden = !on;
  $("#learnedCancel").hidden = !on;
  $("#learnedUndo").hidden = !!on || !l.can_undo;
  $("#learnedClear").hidden = !!on || !l.text;
  if (on) $("#learnedEdit").focus();
}

function renderLearned() {
  if (!$("#learnedBox")) return;
  const d = persState.data || {};
  const l = d.learned || {};
  const name = (presState.data || {}).name || d.name || "brAIn";
  $("#learnedHead").textContent = `What ${name} has learned about being here`;
  const text = $("#learnedText");
  text.textContent = l.text
    || "Nothing yet. It writes this overnight, from how you talk with it and how you answer it.";
  text.classList.toggle("none", !l.text);
  $("#learnedEdit").value = l.text || "";
  $("#learnedEdit").maxLength = (d.limits || {}).learned || 1200;
  // When it last changed and whose words it is, then the night's result
  // when last night's revision was refused: said, never dropped quietly.
  const meta = [];
  if (l.text && l.updated_at) {
    meta.push(`${l.by === "household" ? "You corrected it" : "It wrote this"} ${learnedWhen(l.updated_at)}.`);
  }
  const result = (presState.data || {}).learned_result || "";
  if (result && !/^Revised/.test(result)) meta.push(result);
  $("#learnedMeta").textContent = meta.join(" ");
  $("#learnedMeta").hidden = !meta.length;
  $("#learnedEditBtn").textContent = l.text ? "Edit" : "Write it";
  setLearnedEditing(false);
}

async function learnedSend(path, method, body, said) {
  try {
    persState.data = await api(path, { method, body: body ? JSON.stringify(body) : undefined });
    renderLearned();
    toast(said);
  } catch (e) {
    toast(e.message);
  }
}

$("#learnedEditBtn").addEventListener("click", () => setLearnedEditing(true));
$("#learnedCancel").addEventListener("click", () => renderLearned());
$("#learnedSave").addEventListener("click", () => {
  const text = $("#learnedEdit").value.trim();
  if (!text) { toast("Write the paragraph, or use Clear."); return; }
  learnedSend("api/personality/learned", "PUT", { text }, "Saved as yours.");
});
$("#learnedUndo").addEventListener("click", () => learnedSend(
  "api/personality/learned/undo", "POST", {}, "Back to the version before."));
$("#learnedClear").addEventListener("click", () => learnedSend(
  "api/personality/learned", "DELETE", null, "Cleared. Undo brings it back."));

// ---- ⚙ › Personality › How … is growing ------------------------------------
//
// The presence loop (presence.py, /api/presence): once a night the assistant
// notes how it is doing and thinks of a few small ways to keep in touch with
// each person; a hard budget decides what is ever sent. Everything it noted,
// has in mind or sent is here, each with the one press that takes it back:
// Remove, Skip, Never (this kind), Restore, Less like this.
const presState = { data: null };

async function loadPresence() {
  const body = $("#presBody");
  if (!body) return;
  try {
    presState.data = await api("api/presence");
  } catch (e) {
    body.textContent = "";
    body.appendChild(el("p", "persempty", `Could not read this: ${e.message}`));
    return;
  }
  renderPresence();
}

async function presencePost(payload, said) {
  try {
    const out = await api("api/presence", { method: "POST", body: JSON.stringify(payload) });
    if (out.personality) {
      persState.data = out.personality;
      renderPersonality();
    } else {
      presState.data = out;
      renderPresence();
    }
    if (said) toast(said);
  } catch (e) {
    toast(e.message);
  }
}

function presButton(label, aria, onClick) {
  const b = el("button", "btn ghost", label);
  b.type = "button";
  b.setAttribute("aria-label", aria);
  b.addEventListener("click", onClick);
  return b;
}

function presRow(main, sub, buttons) {
  const row = el("div", "presrow");
  const words = el("div", "prestext");
  words.appendChild(el("span", "presline", main));
  if (sub) words.appendChild(el("span", "pressub", sub));
  row.appendChild(words);
  if ((buttons || []).length) {
    const acts = el("div", "presacts");
    buttons.forEach((b) => acts.appendChild(b));
    row.appendChild(acts);
  }
  return row;
}

function presCount(n, word) {
  const words = ["no", "one", "two", "three", "four", "five"];
  return `${words[n] || n} ${word}${n === 1 ? "" : "s"}`;
}

// ---- ⚙ › Personality › Shape … ---------------------------------------------
//
// The assistant leads (presence.py `tuning`): ONE question at a time in its
// own words, a few lines it really said for a verdict, and a conversation it
// leads in Ask. Every answer lands in one list ("What you have told …"),
// each removable, and the next reflection revises the learned paragraph
// from them — tonight, or now with Take this in now. Never a list of
// questions: answering shows the next one.
const tuneState = { result: "", differently: "" };

function tuneOwnRow(placeholder, aria, onSend) {
  const row = el("div", "tuneown");
  const input = el("input", "persname");
  input.type = "text";
  input.maxLength = ((presState.data || {}).tuning || {}).limits?.answer || 400;
  input.placeholder = placeholder;
  input.setAttribute("aria-label", aria);
  input.autocomplete = "off";
  const send = presButton("Send", aria, () => {
    const text = input.value.trim();
    if (text) onSend(text);
    else input.focus();
  });
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); send.click(); } });
  row.appendChild(input);
  row.appendChild(send);
  return row;
}

function tunePost(payload) {
  tuneState.differently = "";
  return presencePost(payload);
}

async function tuneTakeIn(btn) {
  btn.disabled = true;
  btn.textContent = "Taking it in…";
  tuneState.result = "";
  try {
    const out = await api("api/presence/tuning/take-in", { method: "POST", body: "{}" });
    tuneState.result = out.ok ? out.said : out.why;
    if (out.personality) { persState.data = out.personality; renderLearned(); }
    if (out.presence) presState.data = out.presence;
  } catch (e) {
    tuneState.result = e.message;
  }
  renderPresence();
}

function tuneTalkPrompt(name) {
  const p = persState.data || {};
  const t = (presState.data || {}).tuning || {};
  const lines = [
    "Lead this conversation: interview me about how you should be in this house. I will answer; you ask.",
    "",
    "How to run it:",
    "- Your first message is your opening question, with no preamble.",
    "- One question at a time, short. Ask about how you should BE (how long your messages are, your humour, "
    + "how blunt, when to speak up, how to take a correction), never about a person, and never what the "
    + "list below already answers.",
    "- Where you can, offer two contrasting ways you could say the same real thing and ask which is closer. "
    + "Use something you actually said lately when you have it.",
    "- After five or six questions, or when I say enough, say back in a few lines what you will change.",
    "- Then record each thing you learned, one call each, in the shell: "
    + "brain tune \"<what you asked>\" \"<what I answered, in my words>\". "
    + "Do not edit any file for this and do not use note_personality_change.",
  ];
  if ((p.learned || {}).text) lines.push("", "How you have learned to be here so far:", p.learned.text);
  const told = (t.answers || []).slice(0, 8);
  if (told.length) {
    lines.push("", "What I have already told you:");
    told.forEach((a) => lines.push(`- ${a.question} -> ${a.answer}`));
  }
  return lines.join("\n");
}

function renderTuning(d, name) {
  const body = $("#tuneBody");
  if (!body) return;
  const t = d.tuning;
  $("#tuneHead").textContent = `Shape ${name}`;
  body.textContent = "";
  $("#tuneOff").hidden = !!t;
  if (!t) {
    // One line, and nothing else: it asks nothing while it is switched off.
    $("#tuneOff").textContent = "Off: it needs Personality and the Learning loop on in Features.";
    return;
  }
  if (t.ack) body.appendChild(el("p", "tunesay", t.ack));
  const q = t.question;
  if (q) {
    const box = el("div", "tuneq");
    box.appendChild(el("p", "tuneqtext", q.text));
    if (q.why) box.appendChild(el("p", "pressub", q.why));
    if ((q.options || []).length) {
      const chips = el("div", "tunechips");
      q.options.forEach((o) => chips.appendChild(presButton(o, `Answer: ${o}`,
        () => tunePost({ do: "tune_answer", id: q.id, answer: o }))));
      box.appendChild(chips);
    }
    box.appendChild(tuneOwnRow((q.options || []).length ? "Or say it your way…" : "Say it your way…",
      "Answer in your own words", (text) => tunePost({ do: "tune_answer", id: q.id, answer: text })));
    const acts = el("div", "tuneacts");
    acts.appendChild(presButton("Skip", "Skip this question",
      () => tunePost({ do: "tune_skip", id: q.id })));
    acts.appendChild(presButton("Don\u2019t ask this", "Do not ask this kind of question",
      () => tunePost({ do: "tune_retire", id: q.id })));
    box.appendChild(acts);
    body.appendChild(box);
  } else {
    body.appendChild(el("p", "tunesay", "I have nothing to ask right now."));
  }
  const said = t.feedback || [];
  if (said.length) {
    body.appendChild(el("p", "preshead", "Things I said lately. Was that right?"));
    said.forEach((r) => {
      const meta = [r.label, r.name ? `to ${r.name}` : "", r.when].filter(Boolean).join(" · ");
      const btns = [
        presButton("More like this", `More like this: ${r.text}`,
          () => tunePost({ do: "tune_feedback", key: r.key, verdict: "more" })),
        presButton("Less like this", `Less like this: ${r.text}`,
          () => tunePost({ do: "tune_feedback", key: r.key, verdict: "less" })),
      ];
      if (tuneState.differently !== r.key) {
        btns.push(presButton("Say it differently", `Say it differently: ${r.text}`,
          () => { tuneState.differently = r.key; renderPresence(); }));
      }
      const row = presRow(r.text, meta, btns);
      row.classList.add("tunerow");
      if (tuneState.differently === r.key) {
        const own = tuneOwnRow("How should I have said it?", "How it should have been said",
          (text) => tunePost({ do: "tune_feedback", key: r.key, verdict: "differently", text }));
        row.appendChild(own);
        setTimeout(() => own.querySelector("input").focus(), 0);
      }
      body.appendChild(row);
    });
  }
  const talk = presButton("Talk it through", `Talk it through with ${name}`, (ev) => {
    askAbout(tuneTalkPrompt(name), ev.currentTarget, "How brAIn should be in this house");
  });
  body.appendChild(presRow("Or we talk it through.",
    "I ask, you answer, and I tell you what I will change.", [talk]));
  const answers = t.answers || [];
  if (t.pending || tuneState.result) {
    const btns = t.pending ? [presButton("Take this in now", "Take these answers in now",
      (ev) => tuneTakeIn(ev.currentTarget))] : [];
    if (t.taking && btns.length) { btns[0].disabled = true; btns[0].textContent = "Taking it in…"; }
    body.appendChild(presRow(
      tuneState.result || (t.pending === 1
        ? "One answer I have not taken in yet."
        : `${t.pending} answers I have not taken in yet.`),
      tuneState.result ? "" : "I do that overnight, or now if you would rather not wait.", btns));
  }
  if (answers.length) {
    body.appendChild(el("p", "preshead", `What you have told ${name}`));
    answers.forEach((a) => body.appendChild(presRow(a.answer, `${a.question} · ${a.when}`, [
      presButton("Remove", `Remove: ${a.answer}`, () => tunePost({ do: "tune_remove", id: a.id })),
    ])));
  }
}

// ⚙'s Personality row: who it is, and that it has something to ask.
function paintPersRow() {
  const base = (persState.data || {}).summary;
  if (!base) return;
  const row = (presState.data || {}).row;
  setSummary("setSumPersonality", row ? `${base} · ${row}` : base);
}

function renderPresence() {
  const d = presState.data || {};
  const p = persState.data || {};
  const name = d.name || p.name || "brAIn";
  renderTuning(d, name);
  paintPersRow();
  $("#presHead").textContent = `How ${name} is growing`;
  // The paragraph's heading carries the name, and its line the night's
  // result: both are this payload's.
  if (!persState.learnedEditing) renderLearned();
  const b = d.budget || {};
  $("#presWhat").textContent = d.on
    ? `Once a night ${name} notes how it is doing and thinks of small ways to keep in touch. `
      + `At most ${presCount(b.per_day || 1, "message")} a person a day and ${b.per_week || 3} a week, `
      + `${b.hours || "08:00–21:00"}, never in quiet hours or to anyone away.`
    : `Off: it needs Personality and the Learning loop on in Features.`;
  const body = $("#presBody");
  body.textContent = "";
  const mine = (Array.isArray(p.growth) ? p.growth : []).filter((g) => g.by === "self");
  if (mine.length) {
    body.appendChild(el("p", "preshead", "Its own notes"));
    mine.slice(0, 6).forEach((g) => body.appendChild(presRow(g.text || "", g.date || "", [
      presButton("Remove", `Remove: ${g.text || ""}`, () => presencePost(
        { do: "growth_remove", at: g.at, text: g.text }, "Removed")),
    ])));
  }
  (d.people || []).forEach((who) => {
    const rows = [];
    (who.ideas || []).forEach((i) => rows.push(presRow(`${i.kind_label}: ${i.text}`, i.reason, [
      presButton("Skip", `Skip: ${i.text}`, () => presencePost(
        { do: "skip", person: who.person, id: i.id }, "Skipped")),
      presButton("Never", `Never a ${i.kind_label.toLowerCase()} for ${who.name}`, () => presencePost(
        { do: "never", person: who.person, kind: i.kind }, `No more of those for ${who.name}`)),
    ])));
    (who.notes || []).forEach((n) => rows.push(presRow(n.text, "Noted from how they answered", [
      presButton("Remove", `Remove: ${n.text}`, () => presencePost(
        { do: "note_remove", person: who.person, id: n.id }, "Removed")),
    ])));
    (who.retired || []).forEach((r) => rows.push(presRow(`Less like this: ${r.kind_label}`, "", [
      presButton("Restore", `Bring back ${r.kind_label.toLowerCase()} for ${who.name}`, () => presencePost(
        { do: "bring_back", person: who.person, kind: r.kind }, "Brought back")),
    ])));
    if (who.paused) rows.push(presRow("Not now — nothing more today", "", []));
    if (!rows.length) return;
    body.appendChild(el("p", "preshead", who.name));
    rows.forEach((r) => body.appendChild(r));
  });
  const sent = d.touches || [];
  if (sent.length) {
    body.appendChild(el("p", "preshead", "Lately"));
    sent.forEach((t) => {
      const meta = [t.when, t.name, t.kind_label, t.reaction_label].filter(Boolean).join(" · ");
      const btns = ["less", "not_now"].includes(t.reaction) ? [] : [
        presButton("Less like this", `Less like this: ${t.text}`, () => presencePost(
          { do: "react", id: t.id, reaction: "less" }, "Fewer of those")),
      ];
      body.appendChild(presRow(t.text, `${meta}. ${t.reason}`, btns));
    });
  }
  if (!body.childElementCount) {
    body.appendChild(el("p", "persempty", d.on ? "Nothing yet: it reflects overnight." : "Nothing yet."));
  }
}

// ---- Header: what the top bar shows --------------------------------------
function renderHeaderChoice() {
  const st = state.status || {};
  const f = st.features || {};
  const h = st.header || {};
  const named = !!(f.personality && f.name);
  const opt = $("#hdrOptName");
  if (opt) opt.hidden = opt.disabled = !named;
  const cur = h.brand || (named ? "name" : "logo");
  $("#hdrBrand").value = cur === "name" && !named ? "logo" : cur;
  $("#hdrText").value = h.text || "";
  $("#hdrCustom").hidden = $("#hdrBrand").value !== "custom";
  $("#hdrClear").hidden = !h.image;
}

async function saveHeader(extra) {
  const brand = $("#hdrBrand").value;
  const text = $("#hdrText").value;
  await api("api/settings", { method: "PUT", body: JSON.stringify({ header_brand: brand, header_text: text }) });
  state.status = state.status || {};
  state.status.header = { ...(state.status.header || {}), brand, text: text.trim().slice(0, 24), ...(extra || {}) };
  applyHeader();
  renderHeaderChoice();
}

$("#hdrBrand").addEventListener("change", () => { $("#hdrCustom").hidden = $("#hdrBrand").value !== "custom"; });
$("#hdrSave").addEventListener("click", async () => {
  try { await saveHeader(); toast("Saved."); } catch (e) { toast(e.message); }
});
$("#hdrFile").addEventListener("change", async (ev) => {
  const file = ev.target.files && ev.target.files[0];
  ev.target.value = "";
  if (!file) return;
  if (file.size > 256 * 1024) { toast("The picture is at most 256 KB."); return; }
  try {
    const r = await api("api/header/logo", { method: "PUT", body: file });
    await saveHeader({ image: r.image });
    toast("Saved.");
  } catch (e) { toast(e.message); }
});
$("#hdrClear").addEventListener("click", async () => {
  try {
    await api("api/header/logo", { method: "DELETE" });
    await saveHeader({ image: null });
    toast("Picture deleted.");
  } catch (e) { toast(e.message); }
});

$("#persEdit").addEventListener("click", () => setPersonaEditing(true));
$("#persCancel").addEventListener("click", () => {
  $("#persText").value = (persState.data || {}).persona || "";
  setPersonaEditing(false);
});

$("#persSave").addEventListener("click", async () => {
  const btn = $("#persSave");
  btn.disabled = true;
  try {
    persState.data = await api("api/personality", {
      method: "PUT", body: JSON.stringify({
        name: $("#persName").value, persona: $("#persText").value,
        voice: $("#persVoice") ? $("#persVoice").value : undefined }) });
    renderPersonality();
    setSummary("setSumPersonality", persState.data.summary
      || (persState.data.set ? persState.data.name || "Set" : "None set"));
    paintPersRow();
    toast("Saved. The next conversation speaks as it.");
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
});

$("#persAsk").addEventListener("click", () => {
  const d = persState.data || {};
  const lines = ["I want to talk with you about who you are in this house: your personality."];
  if (d.name || d.persona) {
    lines.push("", "What is set now:",
      d.name ? `Name: ${d.name}` : "No name is set.",
      d.persona ? `Personality: ${d.persona}` : "No personality text is set.");
  } else {
    lines.push("", "Nothing is set yet.");
  }
  lines.push("",
    `It is kept in ${d.path || "/config/.brain/personality.json"}, which ⚙ › Personality edits. `
    + "When we settle a change to how you speak or behave, record it with "
    + "note_personality_change in one sentence, and if the persona itself should "
    + "change, tell me what to put in ⚙ › Personality.");
  askAbout(lines.join("\n"), $("#persAsk"), "brAIn's personality");
});

// ------------------------------------------------- ⚙ › Instructions
//
// Every prompt brAIn sends Claude and the files Claude reads (panel/
// instructions.py). Picking one opens it in an editor; Save writes an
// override every later run is sent, Restore puts the shipped text back, and
// Ask opens Claude Code in the terminal on that file — so brAIn can be asked
// what an instruction does, or to change it, in its own words.
const instrState = { items: [], key: "", detail: null };

async function loadInstructions() {
  const list = $("#instrList");
  if (!list) return;
  try {
    const data = await api("api/instructions");
    instrState.items = data.items || [];
    instrState.dir = data.dir || "";
  } catch (e) {
    list.textContent = `Could not read brAIn's instructions: ${e.message}`;
    return;
  }
  renderInstructions();
}

function renderInstructions() {
  const list = $("#instrList");
  list.textContent = "";
  let group = "";
  let box = null;
  instrState.items.forEach((it) => {
    if (it.group !== group) {
      group = it.group;
      list.appendChild(el("h4", "sethead", group));
      box = el("div", "setgroup instrgroup");
      list.appendChild(box);
    }
    const row = el("button", "instrrow");
    row.type = "button";
    const top = el("span", "instrrowtop");
    top.appendChild(el("span", "instrname", it.title));
    if (it.overridden) top.appendChild(el("span", "instrpill", "Changed"));
    else if (it.kind === "file") top.appendChild(el("span", "instrpill file", "File"));
    if (it.error) top.appendChild(el("span", "instrpill warn", "Not in force"));
    row.appendChild(top);
    row.appendChild(el("span", "instrwhat", it.what));
    row.addEventListener("click", () => openInstruction(it.key));
    box.appendChild(row);
  });
}

async function openInstruction(key) {
  const it = instrState.items.find((x) => x.key === key);
  if (!it) return;
  let d;
  try { d = await api(`api/instructions/${encodeURIComponent(key)}`); }
  catch (e) { toast(e.message); return; }
  instrState.key = key;
  instrState.detail = d;
  $("#instrList").hidden = true;
  $("#instrEditor").hidden = false;
  $("#instrTitle").textContent = it.title;
  $("#instrWhat").textContent = it.what;
  $("#instrPath").textContent = d.kind === "prompt"
    ? (d.overridden ? `Your version: ${d.path}` : `Shipped with brAIn · a change is saved to ${d.path}`)
    : d.path;
  const note = $("#instrNote");
  const notes = [];
  if (d.error) notes.push(d.error);
  if (d.placeholders && d.placeholders.length) {
    notes.push(`Keep ${d.placeholders.join(", ")}: they are filled in when it is sent.`);
  }
  if (d.kind === "file" && !d.editable) notes.push("brAIn writes this file; it is shown here to read.");
  note.textContent = notes.join(" ");
  note.hidden = !notes.length;
  const text = $("#instrText");
  text.value = d.text || "";
  text.readOnly = !d.editable;
  $("#instrSave").hidden = !d.editable;
  $("#instrReset").hidden = !(d.kind === "prompt" && d.overridden);
  text.focus({ preventScroll: true });
  $("#instrEditor").scrollIntoView({ block: "nearest" });
}

function closeInstruction() {
  instrState.key = "";
  $("#instrEditor").hidden = true;
  $("#instrList").hidden = false;
}

$("#instrBack").addEventListener("click", () => { closeInstruction(); loadInstructions(); });
$("#instrSave").addEventListener("click", async () => {
  const key = instrState.key;
  if (!key) return;
  try {
    await api(`api/instructions/${encodeURIComponent(key)}`, {
      method: "PUT", body: JSON.stringify({ text: $("#instrText").value }) });
    toast("Saved. The next run of this kind is sent your version.");
    await loadInstructions();
    openInstruction(key);
  } catch (e) { toast(e.message); }
});
$("#instrReset").addEventListener("click", async () => {
  const key = instrState.key;
  if (!key || !window.confirm("Put brAIn's own text back? Your version is deleted.")) return;
  try {
    await api(`api/instructions/${encodeURIComponent(key)}`, { method: "DELETE" });
    toast("Restored brAIn's own text.");
    await loadInstructions();
    openInstruction(key);
  } catch (e) { toast(e.message); }
});
$("#instrAsk").addEventListener("click", () => {
  const it = instrState.items.find((x) => x.key === instrState.key);
  if (!it) return;
  const d = instrState.detail || {};
  const lines = [`I want to talk about one of brAIn's instructions: "${it.title}".`,
    it.what];
  if (it.kind === "prompt") {
    lines.push(
      `What brAIn ships is ${it.builtin_path}; a change goes in ${it.path} `
      + "(copy the shipped file there and edit it — every later run of this kind "
      + "is sent it, and deleting it puts the shipped text back).",
      "Keep every placeholder in {braces} or %(this)s form.");
  } else {
    lines.push(`The file is ${it.path}.`
      + (d.editable ? "" : " brAIn writes it, so say where the change belongs instead."));
  }
  lines.push("", "Read it, tell me what it makes brAIn do, and help me change it.");
  leaveSettings();
  askAbout(lines.join("\n"), $("#instrAsk"), `brAIn's instruction “${it.title}”`);
});

// -------------------------------------------------------- ⚙ › Features
//
// brAIn's four switches (panel/features.py). Each is saved the moment it is
// pressed and takes effect without a restart; the shell is told, so the
// Home tab comes or goes at once. The development switch is `#setDevloop`,
// the devloop's own `enabled`, whose handler is the Developer section's.

let featState = null;

function featSummary(f) {
  const on = [f.morph && "Morph", f.personality && "Personality",
    f.learning_loop && "Learning", f.development_loop && "Development"].filter(Boolean);
  return on.length ? on.join(" · ") : "Everything off";
}

function paintFeatures() {
  const f = featState || {};
  $("#featMorph").checked = !!f.morph;
  $("#featPersonality").checked = !!f.personality;
  $("#featLearning").checked = !!f.learning_loop;
  $("#setDevloop").checked = !!f.development_loop;
  $("#setNavDashboard").hidden = !f.morph;
  paintLearned(f.learned);
  paintQuiet(f.learning_loop ? f.quiet : []);
  setSummary("setSumFeatures", featSummary(f));
}

// Under the Learning loop: what each learner wrote in the last week, counted
// off its own ledger on the server (panel/learning_report.py). One sentence
// ("Learned 53 things this week"), and what each learner wrote behind a tap:
// the counts as one log-style line were a ledger, not something to read
// (#1124).
const LEARNED_FROM = { chat: "chats", voice: "voice", assistant: "brAIn's own replies",
  study: "study sessions", morph: "the dashboard", service: "automations",
  person: "you", extractor: "chats" };

function learnedPeriod(days) {
  return days === 7 ? "this week" : `in the last ${days} days`;
}

function learnedLines(learned) {
  const rows = (learned && Array.isArray(learned.learners)) ? learned.learners : [];
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  return rows.filter((r) => r && r.count > 0).map((r) => {
    if (r.key === "memory") {
      // Two ledgers' words for one place ("chat", "extractor") are one entry.
      const by = {};
      Object.entries(r.by_source || {}).forEach(([k, n]) => {
        const w = LEARNED_FROM[k] || "elsewhere";
        by[w] = (by[w] || 0) + (Number(n) || 0);
      });
      const from = Object.entries(by).map(([w, n]) => `${w} (${n})`);
      return plural(r.count, "thing to remember", "things to remember")
        + (from.length ? `, from ${from.join(", ")}` : "");
    }
    if (r.key === "reflect") return plural(r.count, "lesson", "lessons") + " from how its reports ended";
    if (r.key === "presence") {
      const self = (r.growth || 0) + (r.revisions || 0);
      return [self && plural(self, "note about itself", "notes about itself"),
        r.notes && plural(r.notes, "note about the people here", "notes about the people here")]
        .filter(Boolean).join(" and ") || plural(r.count, "note", "notes");
    }
    if (r.key === "morph") return plural(r.count, "dashboard change", "dashboard changes") + " from how it is used";
    return `${String(r.label || r.key)}: ${r.count}`;
  });
}

function learnedTotal(learned) {
  const rows = (learned && Array.isArray(learned.learners)) ? learned.learners : [];
  return rows.reduce((n, r) => n + ((r && r.count) || 0), 0);
}

function paintLearned(learned) {
  const box = $("#featLearned");
  if (!box) return;
  box.hidden = !learned;
  if (!learned) return;
  const total = learnedTotal(learned);
  const when = learnedPeriod(learned.days || 7);
  $("#featLearnedSum").textContent = total
    ? `Learned ${total} thing${total === 1 ? "" : "s"} ${when}`
    : `Nothing learned ${when}`;
  const list = $("#featLearnedList");
  list.textContent = "";
  learnedLines(learned).forEach((t) => list.appendChild(el("li", null, t)));
  // Nothing to open: the sentence is the whole of it.
  box.classList.toggle("empty", !total);
  if (!total) box.open = false;
}

// A learning loop quiet for a fortnight, under the switch (#1906): stalled,
// or what it is waiting on. Said in the open, never behind a fold.
function paintQuiet(quiet) {
  const list = $("#featQuiet");
  if (!list) return;
  const rows = Array.isArray(quiet) ? quiet : [];
  list.textContent = "";
  list.hidden = !rows.length;
  for (const q of rows) {
    const li = el("li", q.stalled ? "stalled" : null);
    if (q.stalled) li.appendChild(el("b", null, "Stalled. "));
    li.appendChild(document.createTextNode(String(q.text || "")));
    list.appendChild(li);
  }
}

async function loadFeatures() {
  loadConnectorSwitch();
  try {
    featState = await api("api/features");
  } catch (e) {
    $("#featNote").textContent = e.message;
    return;
  }
  paintFeatures();
}

// ⚙ › Features › Claude connector: brAIn's own MCP server at
// /api/brain/mcp for Claude and Claude Duet. The box is the integration's
// switch (`switch.brain_system_claude_connector`), read and pressed through
// `api/claude-connector`, so an automation that drives the entity shows
// here. Under it: the address and how to add it, or what is missing.
async function loadConnectorSwitch() {
  const inp = $("#featConnector");
  const box = $("#featConnectorBox");
  if (!inp || !box) return;
  let out;
  try {
    out = await api("api/claude-connector");
  } catch (e) {
    inp.disabled = true;
    box.textContent = "Home Assistant did not answer. Try again in a moment.";
    return;
  }
  paintConnector(out);
}

function paintConnector(out) {
  const inp = $("#featConnector");
  const box = $("#featConnectorBox");
  const known = out.brain_switch === "on" || out.brain_switch === "off";
  inp.checked = out.brain_switch === "on";
  inp.disabled = !known;
  box.textContent = "";
  const steps = el("ol", "srcsteps");
  const step = (text) => { steps.appendChild(el("li", null, text)); };
  if (!known) {
    step("Restart Home Assistant once (Settings › System › Restart) to finish updating brAIn. "
      + "This switch works after that.");
  }
  if (out.brain_url) {
    step("In Claude, Settings › Connectors › Add custom connector (in Claude Duet, Plugins or "
      + "Connections). Paste this address.");
    step("For the OAuth client, use Claude's published identity. Sign in to Home Assistant as "
      + "an administrator.");
  } else {
    step("Claude connects from the internet over https, so Home Assistant needs an https "
      + "address from outside: Settings › System › Network, or Home Assistant Cloud.");
  }
  step("Ask Claude to check on something in your home.");
  box.appendChild(steps);
  if (out.brain_url) {
    const row = el("div", "srcaddr");
    row.appendChild(el("code", null, out.brain_url));
    const copy = el("button", "btn small", "Copy");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      toast(await copyText(out.brain_url) ? "Address copied" : out.brain_url);
    });
    row.appendChild(copy);
    box.appendChild(row);
  }
  box.appendChild(el("p", "tight", "Off, Claude is refused and its open conversations end. "
    + "An automation can switch it too: " + out.brain_switch_entity + "."));
}

$("#featConnector").addEventListener("change", async () => {
  const inp = $("#featConnector");
  const want = inp.checked;
  inp.disabled = true;
  try {
    const out = await api("api/claude-connector", { method: "POST", body: JSON.stringify({ on: want }) });
    paintConnector(out);
    toast(want ? "The Claude connector is on. Claude can use brAIn's tools."
      : "The Claude connector is off. Claude is refused.");
  } catch (e) {
    inp.checked = !want;
    inp.disabled = false;
    toast(e.message);
  }
});

const FEATURE_SAID = {
  morph: ["The Morph UI tab is on. brAIn builds the first dashboard from your floors and rooms.",
    "The Morph dashboard is off. Its files and history are kept."],
  personality: ["brAIn speaks as the personality you gave it.",
    "brAIn is brAIn again. The personality is kept for when you switch it back on."],
  learning_loop: ["The learning loop is on: brAIn learns from this house and improves itself here.",
    "The learning loop is off: brAIn learns and changes nothing on its own."],
};

document.querySelectorAll("input[data-feature]").forEach((inp) =>
  inp.addEventListener("change", async () => {
    const key = inp.dataset.feature;
    const want = inp.checked;
    inp.disabled = true;
    try {
      featState = await api("api/features", { method: "PUT", body: JSON.stringify({ [key]: want }) });
      paintFeatures();
      toast(FEATURE_SAID[key][want ? 0 : 1]);
      shellPost({ features: true });
      refreshStatus().catch(() => {});
    } catch (e) {
      inp.checked = !want;
      toast(e.message);
    } finally {
      inp.disabled = false;
    }
  }));
// The development switch saves through the devloop's route; the switches'
// file follows it, and the summary is read again.
$("#setDevloop").addEventListener("change", () => setTimeout(() => loadFeatures(), 400));
// A section named in a sentence ("switched on in Features") is a link to
// it, not a button: it goes somewhere and does nothing.
document.querySelectorAll("[data-open-sec]").forEach((b) =>
  b.addEventListener("click", (ev) => { ev.preventDefault(); showSettingsSection(b.dataset.openSec); }));

// -------------------------------------------------------- ⚙ › Dashboard
//
// Morph's own Settings page until 4.0. Drawn from Morph's service's mirror
// and changed through its request folder (`api/morph/*`, morph_service.py).
// "This device" is the browser's own: the shell and this page share Home
// Assistant's origin, so Morph reads what is set here as it is set.

let dashState = null;
let dashHist = null;
let dashRegenSure = false;

const DASH_PICKS = {
  tell_model: [["", "brAIn's default"], ["sonnet", "Sonnet"], ["opus", "Opus"], ["haiku", "Haiku"]],
  hold_ms: [[400, "Quick"], [540, "Normal"], [800, "Slow"]],
  // Light or dark is the header's switch (#2120); this is only the shade
  // Morph uses when it is dark, under its own key (`dark_shade`).
  dark_shade: [["dark", "Dark"], ["medium", "Medium"]],
  learning_hours: [[12, "Twice a day"], [24, "Daily"], [72, "Every 3 days"], [168, "Weekly"]],
  learn_model: [["", "brAIn's default"], ["haiku", "Haiku"], ["sonnet", "Sonnet"], ["opus", "Opus"]],
};
const DASH_WHO = { person: "You", brain: "brAIn", learning: "Learning", outside: "Outside", morph: "Morph" };

function dashPick(key, label, value) {
  const opts = DASH_PICKS[key].map(([v, name]) =>
    `<option value="${esc(String(v))}"${String(v) === String(value) ? " selected" : ""}>${esc(name)}</option>`).join("");
  return `<label for="dash_${key}">${esc(label)}</label>`
    + `<select id="dash_${key}" class="sel selin" data-dash-set="${key}" data-num="${typeof DASH_PICKS[key][0][0] === "number"}">${opts}</select>`;
}

function dashSwitch(key, title, body, on) {
  return `<div class="setgroup"><div class="setrow top"><label class="check bigcheck">`
    + `<input class="tog" type="checkbox" data-dash-bool="${key}"${on ? " checked" : ""}>`
    + `<span><b>${esc(title)}</b><span class="subtext">${esc(body)}</span></span></label></div></div>`;
}

// ⚙ › Dashboard › Header tabs: each tab's name and icon (`applyHeaderTabs`).
function dashTabsHtml(own) {
  return Object.keys(TAB_DEFAULTS).map((tab) => {
    const [label, icon] = TAB_DEFAULTS[tab];
    const mine = own[tab] || {};
    const pick = TAB_ICONS[mine.icon] ? mine.icon : icon;
    const opts = Object.keys(TAB_ICONS).map((k) =>
      `<option value="${k}"${k === pick ? " selected" : ""}>${esc(TAB_ICON_WORDS[k])}</option>`).join("");
    return `<div class="setgrid dashtab"><div><label for="dashTab_${tab}">${esc(label)} tab's name</label>`
      + `<input id="dashTab_${tab}" type="text" maxlength="24" autocomplete="off" data-dash-tab="${tab}" data-part="label" value="${esc(mine.label || "")}" placeholder="${esc(label)}"></div>`
      + `<div><label for="dashTabIcon_${tab}">Its icon</label>`
      + `<select id="dashTabIcon_${tab}" class="sel selin" data-dash-tab="${tab}" data-part="icon">${opts}</select></div></div>`;
  }).join("");
}

function dashTabsValue() {
  const out = {};
  Object.keys(TAB_DEFAULTS).forEach((tab) => {
    const label = ($(`#dashTab_${tab}`) || {}).value || "";
    const icon = ($(`#dashTabIcon_${tab}`) || {}).value || "";
    const row = {};
    if (label.trim()) row.label = label.trim();
    if (icon && icon !== TAB_DEFAULTS[tab][1]) row.icon = icon;
    if (Object.keys(row).length) out[tab] = row;
  });
  return out;
}

function renderDashboard() {
  const body = $("#dashBody");
  if (!body) return;
  const st = dashState || {};
  if (!st.settings) {
    body.innerHTML = `<p class="hint">The dashboard's service has not answered yet. It starts within
      a minute of the Morph dashboard being switched on in
      <a class="linkish" href="#" data-dash-act="features">Features</a>.</p>`;
    return;
  }
  const s = st.settings;
  const L = st.learning || {};
  const sc = L.scorecard || {};
  const learningOn = !!(featState ? featState.learning_loop : s.learning);
  const code = st.code || [];
  const parts = [];
  if (st.version) parts.push(`<p class="hint tight">Morph ${esc(st.version)}${st.head ? ` · dashboard at ${esc(st.head)}` : ""}</p>`);
  if (st.brain && st.brain.state && st.brain.state !== "ok") parts.push(`<p class="hint">${esc(st.brain.sentence || "")}</p>`);
  parts.push(`<h4 class="sethead first">Changes</h4>`
    + dashPick("tell_model", "Model for changes", s.tell_model)
    + dashPick("hold_ms", "How long a hold takes", s.hold_ms)
    + `<p class="hint tight">In Edit, hold anything and tell brAIn what to change. Every change is one entry in History below, with an Undo.</p>`);
  const pinned = s.theme === "dark" || s.theme === "light" || s.theme === "medium";
  parts.push(`<h4 class="sethead">Appearance</h4>` + dashPick("dark_shade", "When it is dark", s.dark_shade || "dark")
    + `<p class="hint tight">${pinned
      ? `The dashboard is held ${s.theme} on every device, as it was set before the header had a switch. Choosing Auto, Light or Dark there lets it go.`
      : "Light, dark or the device's own is the switch in the header, for this browser and Home Assistant."}</p>`
    + dashSwitch("reduce_motion", "Reduce motion", "Things move straight to where they belong instead of springing there.", s.reduce_motion));
  parts.push(`<h4 class="sethead">Header tabs</h4>` + dashTabsHtml(s.header_tabs || {})
    + `<p class="hint tight">The name and icon of each tab in the header, on every device of the house. A blank name is the tab's own.</p>`
    + `<p class="hint tight">What the top bar's mark shows (the logo, the assistant's name or your own) is set in <a class="linkish" href="#" data-dash-act="header_mark">Personality › Header</a>.</p>`);
  parts.push(`<h4 class="sethead">Learning loop</h4>`
    + (learningOn ? "" : `<p class="hint">The learning loop is off in <a class="linkish" href="#" data-dash-act="features">Features</a>, so nothing below runs on its own.</p>`)
    + dashPick("learning_hours", "How often", s.learning_hours)
    + dashPick("learn_model", "Model for learning", s.learn_model)
    + `<div class="row"><button type="button" class="btn" data-dash-act="learn"${learningOn ? "" : " disabled"}>Learn now</button>`
    + `<span class="hint tight">${esc(L.running ? "A pass is running…" : L.last_note || "No pass has run yet.")}${L.last_pass ? " · " + esc(timeAgo(new Date(L.last_pass * 1000).toISOString())) : ""}</span></div>`
    + `<p class="hint tight">${sc.done || 0} suggestions done · ${sc.declined || 0} declined · ${sc.tells_kept || 0} of ${sc.tells || 0} brAIn changes kept · ${sc.lessons || 0} lessons</p>`
    + `<label for="dashLessons">What brAIn has learned about this household</label>`
    + `<textarea id="dashLessons" rows="6" spellcheck="false">${esc((L.lessons || []).map((x) => "- " + (typeof x === "string" ? x : (x && x.text) || "")).join("\n"))}</textarea>`
    + `<p class="hint tight">One per line, yours to edit. Every change brAIn makes to the dashboard reads them.</p>`
    + `<div class="row"><button type="button" class="btn" data-dash-act="lessons">Save lessons</button></div>`
    + dashKeepsHtml(L.keeps || []));
  const codeRows = code.length ? code.map((r) => `<div class="drow"><span><b>${esc(r.name)}</b>${r.kind === "new" ? " (new)" : ""} · ${esc(r.status === "paused" ? "paused by an update: Morph's own is running" : "in use")}</span>`
    + `<button type="button" class="btn small" data-dash-act="code_reset" data-v="${esc(r.name)}">Remove my change</button></div>`).join("")
    : `<p class="hint tight">None. brAIn can change any part of the dashboard's own code; ask in Edit.</p>`;
  parts.push(`<h4 class="sethead">Changes to the dashboard's own code</h4>${codeRows}`
    + (code.some((r) => r.status === "paused") ? `<p class="hint tight">A paused change is updated from the note on the dashboard.</p>` : ""));
  const hist = dashHist == null ? `<p class="hint tight">Reading…</p>`
    : dashHist.length ? dashHist.map((h) => `<div class="drow"><span><b>${esc(DASH_WHO[h.who] || h.who || "")}</b> · ${esc(h.message || "")} · <span class="hint">${esc(`${shortDate(h.at)}, ${fmtClock(h.at)}`)}</span></span>`
      + `<span class="row"><button type="button" class="btn small" data-dash-act="undo_commit" data-v="${esc(h.sha)}">Undo</button>`
      + `<button type="button" class="btn small" data-dash-act="restore" data-v="${esc(h.sha)}">Restore</button></span></div>`).join("")
      : `<p class="hint tight">No history yet.</p>`;
  parts.push(`<h4 class="sethead">History</h4><p class="hint tight">Every change to the dashboard — yours, brAIn's, or a suggestion you approved. Undo reverts one change; Restore puts the whole dashboard back as it was then.</p>${hist}`);
  parts.push(`<h4 class="sethead">Rebuild</h4><p class="hint tight">The dashboard is /config/morph/dashboard.yaml. Rebuilding makes a fresh one from your floors and rooms; the current one stays in History.</p>`
    + `<div class="row"><button type="button" class="btn" data-dash-act="regenerate">${dashRegenSure ? "Press again to rebuild" : "Rebuild from the house"}</button></div>`);
  const active = document.activeElement;
  const keepLessons = active && active.id === "dashLessons" ? active.value : null;
  body.innerHTML = parts.join("");
  if (keepLessons != null) { const ta = $("#dashLessons"); ta.value = keepLessons; ta.focus(); }
}

// What the learning loop will not propose moving, hiding or removing: each
// card or section the household said No to changing, or put back by Undo or
// Restore, with Forget to let it be proposed again (`learning.keeps`).
function dashKeepsHtml(keeps) {
  const rows = keeps.map((k) => `<div class="dashkeep"><span><b>${esc(k.name)}</b> · `
    + `${esc(k.how === "undone" ? "you put it back after" : "you said No to")} `
    + `“${esc(k.said)}”</span>`
    + `<button type="button" class="btn small" data-dash-act="keep_clear" data-v="${esc(k.key)}">Forget</button></div>`).join("");
  return `<p class="dashkeephead">Kept as they are</p>`
    + (rows || `<p class="hint tight">Nothing yet. Say No to moving or removing a card, or put one back, and brAIn stops suggesting it.</p>`)
    + (rows ? `<p class="hint tight">brAIn won't suggest moving, hiding or removing these. Forget lets it suggest again.</p>` : "");
}

async function dashRequest(kind, payload) {
  try {
    return await api("api/morph/request", { method: "POST", body: JSON.stringify({ kind, payload: payload || {} }) });
  } catch (e) {
    return { ok: false, error: e.message };
  }
}

async function loadDashboard() {
  try { dashState = await api("api/morph/state"); } catch (e) { dashState = {}; }
  if (dashState && dashState.settings) applyHeaderTabs(dashState.settings.header_tabs || {});
  if (!featState) loadFeatures().then(renderDashboard);
  renderDashboard();
  const h = await dashRequest("history", { limit: 60 });
  dashHist = h && h.ok !== false ? (h.log || []) : [];
  renderDashboard();
}

$("#dashBody").addEventListener("change", async (ev) => {
  const t = ev.target;
  if (t.dataset.dashTab) {
    const tabs = dashTabsValue();
    const r = await dashRequest("settings", { patch: { header_tabs: tabs } });
    if (r.ok) {
      dashState = { ...dashState, settings: r.settings };
      applyHeaderTabs((r.settings || {}).header_tabs || tabs);
      toast("Saved for every device of the house.");
    } else toast(r.error || "Not saved.");
    renderDashboard();
    return;
  }
  const key = t.dataset.dashSet || t.dataset.dashBool;
  if (!key) return;
  const value = t.dataset.dashBool ? t.checked : t.dataset.num === "true" ? Number(t.value) : t.value;
  const r = await dashRequest("settings", { patch: { [key]: value } });
  if (r.ok) { dashState = { ...dashState, settings: r.settings }; toast("Saved."); } else toast(r.error || "Not saved.");
  renderDashboard();
});

$("#dashBody").addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-dash-act]");
  if (!b) return;
  const act = b.dataset.dashAct;
  const v = b.dataset.v || "";
  if (act === "features") { ev.preventDefault(); showSettingsSection("features"); return; }
  if (act === "header_mark") { ev.preventDefault(); showSettingsSection("personality"); return; }
  if (act === "regenerate" && !dashRegenSure) { dashRegenSure = true; renderDashboard(); return; }
  b.disabled = true;
  let r;
  if (act === "learn") r = await dashRequest("learn_now");
  else if (act === "lessons") {
    const lessons = $("#dashLessons").value.split("\n").map((x) => x.replace(/^[-*]\s*/, "").trim()).filter(Boolean);
    r = await dashRequest("lessons", { lessons });
  } else if (act === "code_reset") r = await dashRequest("code_reset", { name: v });
  else if (act === "undo_commit" || act === "restore") r = await dashRequest(act, { sha: v });
  else if (act === "keep_clear") r = await dashRequest(act, { key: v });
  else if (act === "regenerate") { dashRegenSure = false; r = await dashRequest("regenerate"); }
  b.disabled = false;
  const said = { learn: "Learning pass started — suggestions appear on the dashboard when it answers.",
    lessons: "Lessons saved.", code_reset: "The dashboard's own copy is back. Reload the dashboard to see it.",
    undo_commit: "Put back.", restore: "Restored that version. Undo is in History.",
    keep_clear: "Forgotten. brAIn may suggest changing it again.", regenerate: "Rebuilt from the house." };
  toast(r && r.ok ? said[act] : (r && r.error) || "That did not work.");
  loadDashboard();
});

// ---- ⚙ › Minecraft: brAIn's companion in BRUH Minecraft -------------------
// The faculty runs in the integration (custom_components/brain/minecraft.py);
// this is its settings — on/off, the family, bedtime, the limits (0 is no
// limit, where they all start), the models — and what it did, with Undo
// (BRUH Minecraft's own action log). Shown only while BRUH Minecraft's
// integration answers.
const mcState = { data: null };
const MC_MODEL_WORDS = { "": "Default", haiku: "Haiku (quick)", sonnet: "Sonnet", opus: "Opus (strongest)" };
const MC_BUDGETS = [
  ["daily_turns", "Replies and greetings a day", "Each time brAIn writes words in the game."],
  ["daily_actions", "Things it does in the world a day", "Hellos, visits and anything it puts out on its own."],
  ["per_session", "Things it does for one player in one sitting", "Counted from when they join."],
];

// The row and the section are not in the page until BRUH Minecraft's
// integration answers: a house without it has the same ⚙ as before, row
// for row (tests/manual/measure-settings.mjs counts them).
function ensureMinecraftSection() {
  if ($("#setsecMinecraft")) return $("#setNavMinecraft");
  const after = document.querySelector('#setNav .setnavbtn[data-sec="personality"]');
  const secAfter = $("#setsecPersonality");
  if (!after || !secAfter) return null;
  const nav = document.createElement("button");
  nav.type = "button";
  nav.className = "setnavbtn";
  nav.dataset.sec = "minecraft";
  nav.id = "setNavMinecraft";
  nav.setAttribute("role", "tab");
  nav.setAttribute("aria-controls", "setsecMinecraft");
  nav.innerHTML = '<span class="setnavname">Minecraft</span><span class="setnavsum" id="setSumMinecraft">brAIn, playing with your family</span>';
  nav.addEventListener("click", () => showSettingsSection("minecraft"));
  after.after(nav);
  const sec = document.createElement("section");
  sec.className = "setsec";
  sec.id = "setsecMinecraft";
  sec.dataset.sec = "minecraft";
  sec.setAttribute("role", "tabpanel");
  sec.hidden = true;
  sec.innerHTML = '<header class="setsechead"><button type="button" class="setback" aria-label="All settings">‹ Settings</button>'
    + '<h2 class="setsecname">Minecraft</h2></header>'
    + '<div class="setsecbody"><div id="mcBody">Open this section to load the Minecraft settings.</div></div>';
  sec.querySelector(".setback").addEventListener("click", () => showSettingsIndex());
  secAfter.after(sec);
  return nav;
}

async function syncMinecraftNav() {
  try {
    const d = await api("api/minecraft");
    mcState.data = d;
    if (!d.present) {
      const old = $("#setNavMinecraft");
      if (old) old.hidden = true;
      return;
    }
    const nav = ensureMinecraftSection();
    if (!nav) return;
    nav.hidden = !d.present;
    if (d.present) {
      setSummary("setSumMinecraft", d.settings.enabled
        ? `${d.name} plays with ${d.settings.people.length || "nobody yet"}${d.settings.people.length ? " on the list" : ""}`
        : "Off");
    }
  } catch (e) {
    const nav = $("#setNavMinecraft");
    if (nav) nav.hidden = true;
  }
}

function mcPersonRow(p, i) {
  const role = (r) => `<option value="${r}"${p.role === r ? " selected" : ""}>${r === "child" ? "Child" : "Grown-up"}</option>`;
  return `<fieldset class="mcperson" data-i="${i}">
    <legend>Person ${i + 1}</legend>
    <label for="mcPerson${i}">Name</label>
    <input id="mcPerson${i}" type="text" maxlength="40" data-k="person" value="${esc(p.person || "")}">
    <label for="mcRole${i}">Plays as</label>
    <select id="mcRole${i}" data-k="role">${role("child")}${role("reader")}</select>
    <label for="mcPlayers${i}">In-game names</label>
    <input id="mcPlayers${i}" type="text" maxlength="120" data-k="players" autocapitalize="off" spellcheck="false" value="${esc((p.players || []).join(", "))}">
    <p class="hint">Separated by commas. Bedrock names keep their leading dot.</p>
    <label for="mcNicks${i}">Nicknames in chat</label>
    <input id="mcNicks${i}" type="text" maxlength="120" data-k="nicknames" value="${esc((p.nicknames || []).join(", "))}">
    <p class="hint">What a server script shows instead of the in-game name, if anything.</p>
    ${p.role === "reader" ? mcTrustedToggle(p, i) : ""}
    <button type="button" class="btn mcremove" data-i="${i}">Remove ${esc(p.person || "this person")}</button>
  </fieldset>`;
}

// "Can ask for anything": a grown-up's row only (a child's never shows it,
// and the rules read a child's flag as off). It is used only for a name the
// server checks, so a row that has it on says so when the server does not.
function mcAccountsChecked(p) {
  const acc = (mcState.data && mcState.data.accounts) || null;
  if (!acc || !Object.keys(acc).length) return null;
  const names = p.players || [];
  if (!names.length) return null;
  return names.some((n) => (/^[.*]/.test(n) ? acc.bedrock : acc.java));
}

function mcTrustedToggle(p, i) {
  const checked = mcAccountsChecked(p);
  const warn = p.trusted && checked === false
    ? `<p class="hint featwarn">Turned on, but the server doesn't check accounts for ${esc(p.person || "this person")}'s names, so it isn't used — anyone could type as them. Their requests stay in the game.</p>`
    : "";
  return `<label class="check"><input id="mcTrusted${i}" class="tog" type="checkbox" data-k="trusted"${p.trusted ? " checked" : ""}>
      <span><b>Can ask for anything</b><span class="subtext">The house and full control of the server, like talking to brAIn's chat. A house change follows ⚙ › Permissions: it waits for your Yes in Today (and on your phone) unless brAIn may act without asking.</span></span></label>
    ${warn}`;
}

function mcModelSelect(id, value, defaults) {
  const opts = (mcState.data.model_choices || [""]).map((m) => `<option value="${esc(m)}"${m === (value || "") ? " selected" : ""}>${esc(m ? MC_MODEL_WORDS[m] || m : `Default (${defaults.model})`)}</option>`).join("");
  return `<select id="${id}">${opts}</select>`;
}

function mcEffortSelect(id, value, defaults) {
  const opts = [""].concat(mcState.data.efforts || []).map((e) => `<option value="${esc(e)}"${e === (value || "") ? " selected" : ""}>${esc(e || `Default (${defaults.effort})`)}</option>`).join("");
  return `<select id="${id}">${opts}</select>`;
}

function renderMinecraft() {
  const d = mcState.data;
  const body = $("#mcBody");
  if (!d || !d.present) {
    body.innerHTML = `<p class="hint">Install BRUH Minecraft and its Home Assistant integration to have ${esc((d && d.name) || "brAIn")} play in the world with your family.</p>`;
    return;
  }
  const s = d.settings;
  const today = d.today || {};
  const people = s.people.length ? s.people : [];
  body.innerHTML = `
    <p class="hint">${esc(d.name)} plays in the world under this name (⚙ › Personality). Anyone on the list can talk to it in the game's chat; a grown-up's commands start with “${esc(d.name)}” — “${esc(d.name.toLowerCase())} help” lists them.</p>
    ${d.paused ? `<p class="hint featwarn">Paused in the game by ${esc(d.paused_by || "a grown-up")}. Saying “${esc(d.name.toLowerCase())} start” there brings it back.</p>` : ""}
    <label class="check bigcheck"><input id="mcEnabled" class="tog" type="checkbox"${s.enabled ? " checked" : ""}>
      <span><b>Play in the Minecraft world</b><span class="subtext">Off: it says and does nothing in the game.</span></span></label>
    <label class="check bigcheck"><input id="mcGreet" class="tog" type="checkbox"${s.greet ? " checked" : ""}>
      <span><b>Say hello when someone joins</b><span class="subtext">A short visit and a chime; a line in chat for a grown-up.</span></span></label>
    <label class="check bigcheck"><input id="mcEveryLine" class="tog" type="checkbox"${s.every_line !== false ? " checked" : ""}>
      <span><b>Answer every line from the family</b><span class="subtext">On: everything the family types in chat is for ${esc(d.name)}, and it stays quiet when a line isn't. Off: only lines that start with “${esc(d.name)}”.</span></span></label>
    <label class="check bigcheck"><input id="mcSpyglass" class="tog" type="checkbox"${s.spyglass !== false ? " checked" : ""}>
      <span><b>Give everyone a spyglass</b><span class="subtext">“${esc(d.name)}'s Spyglass” when they join. Point it at something and ${esc(d.name)} offers ideas to pick from.</span></span></label>
    <label class="check bigcheck"><input id="mcThoughts" class="tog" type="checkbox"${s.thoughts !== false ? " checked" : ""}>
      <span><b>Show what ${esc(d.name)} is thinking</b><span class="subtext">${esc(d.name)}'s allay stays by what it's building, with a small bubble over it saying what it's doing now and how each job is going. Everyone can see everyone's. Everyone gets “${esc(d.name)}'s Thoughts”, a book that opens the whole stream. Never in chat. Needs a Paper or Purpur server.</span></span></label>
    <label for="mcWorkers">Jobs at once</label>
    <select id="mcWorkers">${[1, 2, 3, 4, 5].map((n) => `<option value="${n}"${n === (s.workers || 5) ? " selected" : ""}>${n}</option>`).join("")}</select>
    <p class="hint">Bigger requests — a build, a room made over — become jobs that run while you keep playing. More than this wait their turn, and so does one in the same place as a job already going.</p>
    <label for="mcJobMinutes">Time for one job</label>
    <select id="mcJobMinutes">${(d.job_minutes || [15, 30, 60, 90, 120]).map((n) => `<option value="${n}"${n === (s.job_minutes || 60) ? " selected" : ""}>${n} minutes</option>`).join("")}</select>
    <p class="hint">A job stops when this runs out, keeping what it built — say “${esc(d.name.toLowerCase())} continue” in the game to pick it up. Saying stop, or cancelling it, ends it within seconds.</p>
    <h3 class="setsubhead">The family</h3>
    <p class="hint">Only people on this list play with ${esc(d.name)}; anybody else is left alone. Everyone on it can ask for anything in the game — build, change, undo — and nothing new starts for a child at bedtime. The house is only ever a grown-up's with “Can ask for anything” on.</p>
    <div id="mcPeople">${people.map(mcPersonRow).join("") || '<p class="hint">Nobody yet.</p>'}</div>
    <button type="button" class="btn" id="mcAddPerson">Add person</button>
    <h3 class="setsubhead">Bedtime</h3>
    <label for="mcBedtime">Bedtime switch</label>
    <input id="mcBedtime" type="text" maxlength="160" autocapitalize="off" spellcheck="false" value="${esc(s.bedtime_entity)}">
    <p class="hint">An entity that is on at bedtime (input_boolean.kids_bedtime), or an entity and the state that means bedtime (binary_sensor.boys_door=off). Empty for none.</p>
    <h3 class="setsubhead">Limits</h3>
    <p class="hint">0 means no limit. ${esc(d.name)} answers one person's lines one at a time, and a line that comes in meanwhile is answered next.</p>
    ${MC_BUDGETS.map(([k, label, hint]) => `<label for="mcBudget_${k}">${esc(label)}</label>
      <input id="mcBudget_${k}" type="number" inputmode="numeric" min="0" step="1" value="${esc(s.budgets[k] || 0)}">
      <p class="hint">${esc(hint)}${k === "daily_turns" ? ` Today: ${esc(today.turns || 0)}.` : k === "daily_actions" ? ` Today: ${esc(today.actions || 0)}.` : ""}</p>`).join("")}
    <h3 class="setsubhead">Models</h3>
    <label for="mcChatModel">For answering in chat</label>
    ${mcModelSelect("mcChatModel", s.chat_model, d.defaults.chat)}
    <label for="mcChatEffort">Effort for answering</label>
    ${mcEffortSelect("mcChatEffort", s.chat_effort, d.defaults.chat)}
    <label for="mcBuildModel">For building</label>
    ${mcModelSelect("mcBuildModel", s.build_model, d.defaults.build)}
    <label for="mcBuildEffort">Effort for building</label>
    ${mcEffortSelect("mcBuildEffort", s.build_effort, d.defaults.build)}
    <p class="hint">Default answers with the quick model, so a child is not kept waiting, and builds with the chat's own model.</p>
    <button type="button" class="btn primary" id="mcSave">Save</button>
    <p id="mcMsg" class="hint" role="status" aria-live="polite"></p>
    <h3 class="setsubhead">What it did</h3>
    <ul class="mcacts">${(d.actions || []).slice(0, 20).map((a) => `<li><span>${esc(new Date((a.t || 0) * 1000).toLocaleString())} · ${esc(a.text || a.kind)} <span class="hint">(${esc(a.status)})</span></span>${a.undoable ? ` <button type="button" class="btn" data-mcundo="${esc(a.id)}">Undo</button>` : ""}</li>`).join("") || '<li class="hint">Nothing yet.</li>'}</ul>
    ${(d.approvals || []).length ? `<h3 class="setsubhead">Asked to approve</h3>
    <ul class="mcacts">${d.approvals.map((a) => `<li><span>${esc(a.person || "")}: ${esc(a.what || "")}</span> <span class="hint">${esc(MC_APPROVAL_WORDS[a.status] || a.status || "")}</span></li>`).join("")}</ul>` : ""}
    <h3 class="setsubhead">Talked with</h3>
    <ul class="mcacts">${(d.talks || []).slice(0, 12).map((t) => `<li><span>${esc(t.person || t.player || "")}${t.trusted ? ' <span class="hint">(can ask for anything)</span>' : ""}${t.said ? `: “${esc(t.said)}”` : ""}</span> <span class="hint">${t.reply ? `→ ${esc(t.reply)}` : ""}</span></li>`).join("") || '<li class="hint">Nobody has talked to it yet.</li>'}</ul>`;
}

const MC_APPROVAL_WORDS = {
  waiting: "waiting in Today", done: "approved and done", failed: "approved, didn't work",
  denied: "not approved", expired: "nobody answered in time",
};

function mcReadPeople() {
  return [...document.querySelectorAll("#mcPeople .mcperson")].map((f) => {
    const v = (k) => (f.querySelector(`[data-k="${k}"]`) || {}).value || "";
    const trusted = f.querySelector('[data-k="trusted"]');
    return { person: v("person").trim(), role: v("role"),
             players: v("players").split(/[,\s]+/).filter(Boolean),
             nicknames: v("nicknames").split(",").map((n) => n.trim()).filter(Boolean),
             trusted: v("role") === "reader" && !!(trusted && trusted.checked) };
  });
}

async function loadMinecraft() {
  $("#mcBody").textContent = "Loading…";
  try {
    mcState.data = await api("api/minecraft");
  } catch (e) {
    $("#mcBody").textContent = "The Minecraft settings could not be read: " + e.message;
    return;
  }
  renderMinecraft();
}

document.addEventListener("click", async (ev) => {
  const t = ev.target;
  if (!(t instanceof Element) || !t.closest("#mcBody")) return;
  if (t.id === "mcAddPerson") {
    const people = mcReadPeople();
    people.push({ person: "", role: "child", players: [], nicknames: [] });
    $("#mcPeople").innerHTML = people.map(mcPersonRow).join("");
    const last = document.querySelector(`#mcPerson${people.length - 1}`);
    if (last) last.focus();
  } else if (t.classList.contains("mcremove")) {
    const people = mcReadPeople().filter((_, i) => String(i) !== t.dataset.i);
    $("#mcPeople").innerHTML = people.map(mcPersonRow).join("") || '<p class="hint">Nobody yet.</p>';
  } else if (t.id === "mcSave") {
    const budgets = {};
    MC_BUDGETS.forEach(([k]) => { budgets[k] = Math.max(0, parseInt($(`#mcBudget_${k}`).value, 10) || 0); });
    const body = {
      enabled: $("#mcEnabled").checked, greet: $("#mcGreet").checked,
      every_line: $("#mcEveryLine").checked, spyglass: $("#mcSpyglass").checked,
      thoughts: $("#mcThoughts").checked,
      workers: parseInt($("#mcWorkers").value, 10) || 5,
      job_minutes: parseInt($("#mcJobMinutes").value, 10) || 60,
      people: mcReadPeople().filter((p) => p.person || p.players.length),
      bedtime_entity: $("#mcBedtime").value.trim(), budgets,
      chat_model: $("#mcChatModel").value, chat_effort: $("#mcChatEffort").value,
      build_model: $("#mcBuildModel").value, build_effort: $("#mcBuildEffort").value,
    };
    t.disabled = true;
    try {
      await api("api/minecraft", { method: "PUT", body: JSON.stringify(body) });
      $("#mcMsg").textContent = "Saved. It takes effect in the game within a minute.";
      await loadMinecraft();
      syncMinecraftNav();
    } catch (e) {
      $("#mcMsg").textContent = "Not saved: " + e.message;
      t.disabled = false;
    }
  } else if (t.dataset.mcundo) {
    t.disabled = true;
    try {
      await api("api/minecraft/undo", { method: "POST", body: JSON.stringify({ id: t.dataset.mcundo }) });
      toast("Undone in the game.");
    } catch (e) {
      toast("Not undone: " + e.message);
    }
    loadMinecraft();
  }
});
// A row's role decides whether it has "Can ask for anything": redrawn on a
// change, so a child's row never carries the toggle.
document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (!(t instanceof Element) || !t.closest("#mcPeople") || t.dataset.k !== "role") return;
  $("#mcPeople").innerHTML = mcReadPeople().map(mcPersonRow).join("");
});
setTimeout(syncMinecraftNav, 2500);


// ---------------------------------------------------------------------------
// Memory › People: one profile per household member (people.py). Every
// line carries when it was written and where it came from, and the
// household can edit or remove any of them; a removal has Undo.
// ---------------------------------------------------------------------------
const peopleState = { data: null };

const PEOPLE_SOURCE_WORDS = {
  person: "added by you",
  conversation: "from a conversation",
  import: "imported",
};

function peopleDay(iso) {
  if (!iso) return "";
  const d = new Date(iso + "T12:00:00");
  if (isNaN(d)) return iso;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

async function loadPeople() {
  const box = $("#peopleBody");
  if (!box) return null;
  if (!peopleState.data) box.textContent = "Loading…";
  try {
    peopleState.data = await api("api/people");
  } catch (e) {
    if (!peopleState.data) box.textContent = "Could not read the profiles: " + e.message;
    return null;
  }
  renderPeople();
  return peopleState.data;
}

function peopleLineRow(person, line, sections) {
  const row = el("li", "pline");
  const body = el("div", "plinebody");
  body.appendChild(el("p", "plinetext", line.text));
  const meta = [peopleDay(line.date), line.from || PEOPLE_SOURCE_WORDS[line.source] || ""]
    .filter(Boolean).join(" · ");
  if (meta) body.appendChild(el("p", "plinemeta", meta));
  row.appendChild(body);
  const acts = el("div", "plineacts");
  const edit = el("button", "btn", "Edit");
  edit.type = "button";
  edit.setAttribute("aria-label", "Edit this line");
  edit.addEventListener("click", () => peopleEdit(row, person, line, sections));
  const del = el("button", "btn", "Remove");
  del.type = "button";
  del.setAttribute("aria-label", "Remove this line");
  del.addEventListener("click", () => peopleRemove(person, line, del));
  acts.append(edit, del);
  row.appendChild(acts);
  return row;
}

function peopleSectionSelect(sections, value) {
  const sel = el("select", "sel");
  sel.setAttribute("aria-label", "Part of the profile");
  for (const s of sections) {
    const o = el("option", null, s.label);
    o.value = s.key;
    if (s.key === value) o.selected = true;
    sel.appendChild(o);
  }
  return sel;
}

function peopleEdit(row, person, line, sections) {
  row.textContent = "";
  row.classList.add("editing");
  const input = el("textarea", "pinput");
  input.rows = 2;
  input.value = line.text;
  input.setAttribute("aria-label", "The line");
  const sel = peopleSectionSelect(sections, line.section);
  const save = el("button", "btn primary", "Save");
  save.type = "button";
  const cancel = el("button", "btn", "Cancel");
  cancel.type = "button";
  cancel.addEventListener("click", renderPeople);
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await api(`api/people/${encodeURIComponent(person.id)}/lines/${encodeURIComponent(line.id)}`,
        { method: "PUT", body: JSON.stringify({ text: input.value, section: sel.value }) });
      toast("Saved.");
      loadPeople();
    } catch (e) {
      save.disabled = false;
      toast(e.message);
    }
  });
  const acts = el("div", "paddacts");
  acts.append(sel, save, cancel);
  row.append(input, acts);
  input.focus();
}

async function peopleRemove(person, line, btn) {
  btn.disabled = true;
  try {
    const out = await api(`api/people/${encodeURIComponent(person.id)}/lines/${encodeURIComponent(line.id)}`,
      { method: "DELETE" });
    await loadPeople();
    toast("Removed from " + person.name + "'s profile.", null, {
      label: "Undo",
      run: async () => {
        try {
          await api(`api/people/${encodeURIComponent(person.id)}/lines/restore`,
            { method: "POST", body: JSON.stringify({ line: out.line }) });
          loadPeople();
        } catch (e) { toast(e.message); }
      },
    });
  } catch (e) {
    btn.disabled = false;
    toast(e.message);
  }
}

function peopleAddForm(person, sections) {
  const form = el("div", "padd");
  const input = el("input", "pinput");
  input.type = "text";
  input.maxLength = 300;
  input.placeholder = "Add something about " + person.name;
  input.setAttribute("aria-label", "Add something about " + person.name);
  const sel = peopleSectionSelect(sections, "projects");
  const add = el("button", "btn primary", "Add");
  add.type = "button";
  const go = async () => {
    if (!input.value.trim()) { input.focus(); return; }
    add.disabled = true;
    try {
      await api(`api/people/${encodeURIComponent(person.id)}/lines`,
        { method: "POST", body: JSON.stringify({ section: sel.value, text: input.value }) });
      loadPeople();
    } catch (e) {
      add.disabled = false;
      toast(e.message);
    }
  };
  add.addEventListener("click", go);
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") go(); });
  const acts = el("div", "paddacts");
  acts.append(sel, add);
  form.append(input, acts);
  return form;
}

// The household's earlier notes folder (people.py `import_folder`): what
// came in from it, and once every line of a file is on a profile, the one
// press that deletes the old files with nothing lost.
function renderPeopleFolder(data) {
  const box = $("#peopleFolder");
  if (!box) return;
  const f = (data && data.folder) || {};
  box.textContent = "";
  box.hidden = !f.files;
  if (!f.files) return;
  const pending = f.pending || [];
  const lines = f.lines || 0;
  box.appendChild(el("p", "hint tight", pending.length
    ? `brAIn brought in ${lines} line${lines === 1 ? "" : "s"} from its earlier notes on the people here. `
      + `${pending.length} of those files still ${pending.length === 1 ? "holds" : "hold"} a line that is not on a profile yet, so ${pending.length === 1 ? "it stays" : "they stay"}.`
    : `brAIn brought in ${lines} line${lines === 1 ? "" : "s"} from its earlier notes on the people here, `
      + "each dated and marked as from the earlier profile notes. Everything in those files is on these profiles now."));
  if (pending.length >= f.files) return;
  const del = el("button", "btn", pending.length ? "Delete the files that are all here" : "Delete the old files");
  del.type = "button";
  del.addEventListener("click", async () => {
    del.disabled = true;
    try {
      const out = await api("api/people-folder/delete", { method: "POST", body: "{}" });
      toast(`Deleted ${out.deleted} old file${out.deleted === 1 ? "" : "s"}`
        + (out.kept ? `; ${out.kept} kept.` : "."));
      loadPeople();
    } catch (e) {
      del.disabled = false;
      toast(e.message);
    }
  });
  box.appendChild(del);
}

function renderPeople() {
  const box = $("#peopleBody");
  const data = peopleState.data;
  if (!box || !data) return;
  renderPeopleFolder(data);
  box.textContent = "";
  const sections = data.sections || [];
  const list = data.people || [];
  if (!list.length) {
    box.appendChild(el("p", "hint", "Nobody yet. brAIn makes a profile for each person in "
      + "Home Assistant (Settings › People) the next time this page is opened."));
    return;
  }
  for (const person of list) {
    const card = el("article", "pcard");
    const head = el("header", "pcardhead");
    const title = el("h2", "pname", person.name);
    head.appendChild(title);
    if (person.id === data.viewer) head.appendChild(el("span", "ptag", "You"));
    if (person.ha === false) head.appendChild(el("span", "ptag", "From earlier notes"));
    if (!person.in_house || person.ha === false) {
      if (!person.in_house) head.appendChild(el("span", "ptag", "No longer in Home Assistant"));
      const rm = el("button", "btn", "Remove profile");
      rm.type = "button";
      rm.addEventListener("click", async () => {
        rm.disabled = true;
        try {
          await api(`api/people/${encodeURIComponent(person.id)}`, { method: "DELETE" });
          toast("Removed " + person.name + "'s profile.");
          loadPeople();
        } catch (e) { rm.disabled = false; toast(e.message); }
      });
      head.appendChild(rm);
    }
    card.appendChild(head);
    const lines = person.lines || [];
    if (!lines.length) {
      // A name with nothing under it, said as that, never laid out as if
      // it were somebody's whole profile.
      card.classList.add("empty");
      card.appendChild(el("p", "hint tight", person.in_house
        ? `Nothing kept about ${person.name} yet. Lines come from what ${person.name} tells `
          + "brAIn's chat while signed in to Home Assistant as themselves, from an import in "
          + "⚙ › Sources, and from what you add here."
        : "Nothing kept."));
    }
    for (const sec of sections) {
      const rows = lines.filter((l) => l.section === sec.key);
      if (!rows.length) continue;
      card.appendChild(el("h3", "psec", sec.label));
      const ul = el("ul", "plines");
      for (const line of rows) ul.appendChild(peopleLineRow(person, line, sections));
      card.appendChild(ul);
    }
    if (person.in_house) card.appendChild(peopleAddForm(person, sections));
    box.appendChild(card);
  }
}

// ---------------------------------------------------------------------------
// ⚙ › Sources › Your Claude account: a claude.ai export or pasted memory,
// read in this house by its structure, listed with where each line came
// from, and kept only where the person ticks it.
// ---------------------------------------------------------------------------
const SRC_KIND_WORDS = { fact: "Memory", project: "Project", skill: "Skill", topic: "Conversation" };
let srcWired = false;

// ⚙ › Sources › brAIn in Claude desktop and claude.ai (#1917): the address
// to add as a custom connector, from Home Assistant's own settings, and
// what is missing when it cannot work yet. The connector is Home
// Assistant's MCP Server; Claude reaches it from the internet, so an
// address only the home network knows is not offered.
async function loadClaudeConnector() {
  const box = $("#srcConnector");
  if (!box) return;
  let out;
  try {
    out = await api("api/claude-connector");
  } catch (e) {
    box.textContent = "Home Assistant did not say its address. Try again in a moment.";
    return;
  }
  box.textContent = "";
  const steps = el("ol", "srcsteps");
  const step = (text) => { steps.appendChild(el("li", null, text)); };
  if (out.mcp_server !== true) {
    step("In Home Assistant, Settings › Devices & services › Add integration › "
      + "Model Context Protocol Server. Leave every AI tool exposed, or tick brAIn measurements.");
  }
  if (out.url) {
    step("In Claude, Settings › Connectors › Add custom connector, with this address. "
      + "For the OAuth client, use Claude's published identity, then sign in to Home Assistant.");
  } else {
    step(out.external_url
      ? "Home Assistant's address from outside is not https, and Claude only connects over "
        + "https. Set an https address in Settings › System › Network, or turn on Home Assistant Cloud."
      : "Claude connects from the internet, so Home Assistant needs an address from outside: "
        + "Settings › System › Network, or Home Assistant Cloud.");
  }
  step("Ask Claude what brAIn knows about something in your home.");
  box.appendChild(steps);
  if (out.url) {
    const row = el("div", "srcaddr");
    row.appendChild(el("code", null, out.url));
    const copy = el("button", "btn small", "Copy");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      toast(await copyText(out.url) ? "Address copied" : out.url);
    });
    row.appendChild(copy);
    box.appendChild(row);
  }
}

async function loadClaudeSource() {
  const data = await loadPeople().catch(() => null) || peopleState.data;
  const sel = $("#srcPerson");
  if (!sel) return;
  const keep = sel.value;
  sel.textContent = "";
  for (const p of (data && data.people) || []) {
    if (!p.in_house) continue;
    const o = el("option", null, p.name);
    o.value = p.id;
    sel.appendChild(o);
  }
  const staged = (data && data.import) || {};
  sel.value = keep || staged.person || (data && data.viewer) || (sel.options[0] && sel.options[0].value) || "";
  if (!srcWired) {
    srcWired = true;
    $("#srcFile").addEventListener("change", srcSendFile);
    $("#srcPasteGo").addEventListener("click", srcSendPaste);
  }
  renderSrcReview(staged);
}

async function srcSendFile(ev) {
  const file = ev.target.files && ev.target.files[0];
  ev.target.value = "";
  if (!file) return;
  const person = $("#srcPerson").value;
  if (!person) { toast("brAIn has no people yet: add them in Home Assistant first."); return; }
  const limit = ((peopleState.data || {}).limits || {}).file_mb || 64;
  if (file.size > limit * 1024 * 1024) {
    toast(`That file is larger than brAIn takes (${limit} MB).`);
    return;
  }
  srcBusy("Reading " + file.name + "…");
  try {
    const out = await api(`api/sources/claude/import?person=${encodeURIComponent(person)}`
      + `&name=${encodeURIComponent(file.name)}`,
      { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
    renderSrcReview(out.import);
  } catch (e) {
    renderSrcReview({});
    toast(e.message);
  }
}

async function srcSendPaste() {
  const text = $("#srcPaste").value;
  const person = $("#srcPerson").value;
  if (!text.trim()) { $("#srcPaste").focus(); return; }
  if (!person) { toast("brAIn has no people yet: add them in Home Assistant first."); return; }
  srcBusy("Reading…");
  try {
    const out = await api("api/sources/claude/import",
      { method: "POST", body: JSON.stringify({ text, person }) });
    $("#srcPaste").value = "";
    renderSrcReview(out.import);
  } catch (e) {
    renderSrcReview({});
    toast(e.message);
  }
}

function srcBusy(words) {
  const box = $("#srcReview");
  box.hidden = false;
  box.textContent = "";
  box.appendChild(el("p", "hint tight", words));
}

function renderSrcReview(staged) {
  const box = $("#srcReview");
  if (!box) return;
  const items = (staged && staged.items) || [];
  box.textContent = "";
  box.hidden = !items.length;
  if (!items.length) return;
  const people = (peopleState.data && peopleState.data.people) || [];
  const who = people.find((p) => p.id === staged.person);
  box.appendChild(el("p", "srchead",
    `brAIn found ${items.length} thing${items.length === 1 ? "" : "s"}`
    + (who ? ` for ${who.name}'s profile` : "") + ". Tick what to keep."));
  const ul = el("ul", "srclist");
  for (const it of items) {
    const li = el("li", "srcitem");
    const lab = el("label", "check srccheck");
    const cb = el("input");
    cb.type = "checkbox";
    cb.value = it.id;
    // A conversation's title says what was talked about once, not what
    // somebody is: offered, not ticked.
    cb.checked = it.kind !== "topic";
    const words = el("span");
    words.appendChild(el("span", "srctext", it.text));
    words.appendChild(el("span", "plinemeta", [SRC_KIND_WORDS[it.kind] || "", it.from]
      .filter(Boolean).join(" · ")));
    lab.append(cb, words);
    li.appendChild(lab);
    ul.appendChild(li);
  }
  box.appendChild(ul);
  const acts = el("div", "srcacts");
  const keep = el("button", "btn primary", "Keep ticked");
  keep.type = "button";
  const drop = el("button", "btn", "Drop all");
  drop.type = "button";
  keep.addEventListener("click", async () => {
    const ids = [...ul.querySelectorAll("input:checked")].map((c) => c.value);
    keep.disabled = true;
    try {
      const out = await api("api/sources/claude/keep", {
        method: "POST", body: JSON.stringify({ ids, person: $("#srcPerson").value }) });
      toast(`Kept ${out.kept}: on the profile in Memory › People, and in what brAIn remembers.`);
      renderSrcReview({});
      loadPeople();
    } catch (e) {
      keep.disabled = false;
      toast(e.message);
    }
  });
  drop.addEventListener("click", async () => {
    try {
      await api("api/sources/claude/drop", { method: "POST", body: "{}" });
      renderSrcReview({});
    } catch (e) { toast(e.message); }
  });
  acts.append(keep, drop);
  box.appendChild(acts);
}
