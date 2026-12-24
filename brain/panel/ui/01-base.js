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
        const raw = await resp.text();
        const text = refusalSaid(raw);
        const gone = goneAnswer(resp.status, raw);
        if (gone) {
          // A card's case went somewhere else meanwhile (#1947): the card
          // leaves the screen now, and every caller's toast says the
          // server's plain sentence instead of the route's 404.
          cardGone(path);
          const err = new Error(gone);
          err.gone = true;
          throw err;
        }
        const err = new Error(text || `HTTP ${resp.status}`);
        err.status = resp.status;
        throw err;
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

// The sentence in a refusal. Many routes answer `{"error": "..."}` with the
// rest of their record beside it, and a caller's toast is `e.message`.
function refusalSaid(text) {
  try {
    const body = JSON.parse(text);
    return body && typeof body.error === "string" && body.error || text;
  } catch (e) {
    return text.replace(/^[45]\d\d: /, "");   // aiohttp's own "409: why"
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

// What had the focus when a dialog opened: it gets it back on closing.
let boxFrom = null;

function openBox(sel) {
  if (!document.querySelector(".modal.open")) boxFrom = document.activeElement;
  $(sel).classList.add("open");
  syncModalLock();
  // Into the dialog, or a keyboard goes on through the page behind it. The
  // box, not its first field: that would raise a phone's keyboard.
  const card = $(sel).querySelector(".box");
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
}

function closeBox(sel) {
  // Settings is a page, not a dialog: "closing" it is going back to the
  // view it was opened from.
  if (sel === "#setModal") { leaveSettings(); return; }
  const back = $(sel).contains(document.activeElement) ? boxFrom : null;
  $(sel).classList.remove("open");
  syncModalLock();
  if (back && !document.querySelector(".modal.open")) back.focus({ preventScroll: true });
}

// Tab goes round inside the open dialog.
document.addEventListener("keydown", (ev) => {
  const box = ev.key === "Tab" && [...document.querySelectorAll(".modal.open .box")].pop();
  if (!box || chipPopFor) return;
  const stops = [...box.querySelectorAll("a[href], button, input, select, textarea, summary, iframe")]
    .filter((n) => !n.disabled && n.getClientRects().length);
  const at = stops.indexOf(document.activeElement);
  const inside = at >= 0 || (box.contains(document.activeElement) && !ev.shiftKey);
  if (!stops.length || (inside && at !== (ev.shiftKey ? 0 : stops.length - 1))) return;
  ev.preventDefault();
  stops[ev.shiftKey ? stops.length - 1 : 0].focus();
});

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
          // A To Do press answers with the list too. What it put back is
          // on it again, so nothing ticked a moment ago stays hidden.
          if (data.items && data.done) {
            todoUi.gone = {};
            takeTodo(data);
          }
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
  // Its button goes with it: faded out it is still in the page, and a tap or
  // a Tab there would undo an answer nobody can see.
  toast._t = setTimeout(() => {
    t.classList.remove("show");
    t.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  }, undo ? TOAST_UNDO_MS : TOAST_MS);
}

// When a report was made, for `timeAgo`: its `generated_at` is the house's
// clock with no zone, and this browser may be in another one.
function madeAt(x) {
  return x && x.made_at ? new Date(x.made_at * 1000).toISOString()
    : (x && x.generated_at) || "";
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
//
// First of all comes the policy that gives the card no network: the sandbox
// keeps it out of the page and does not stop a request, and a card is
// written by a run that read the house's own words. (The page's `frame-src`
// stops the frame going anywhere itself.) `categories.sealed` is the same
// for the dashboard's copy.
const CARD_CSP = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data: blob:; font-src data:">`;
const CARD_DOCTYPE = /^(?:\s|<!--(?:(?!-->)[\s\S])*-->)*<!doctype[^>]*>/i;
function cardDoc(html, frameId) {
  const doctype = (String(html || "").match(CARD_DOCTYPE) || [""])[0];
  const text = doctype + CARD_CSP + LIVE_SNIPPET(frameId)
    + String(html || "").slice(doctype.length);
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
// The frame has no network of its own (the contract says so, and
// `CARD_CSP` enforces it), so this IS the channel. `window.brainLive(cb)`
// hands the callback whatever has arrived already and then every refresh
// after, which is what lets a visualization register at any point during
// its own load without racing the first message. `cardDoc` puts it before
// anything the card wrote: written after the card, it did not exist yet
// when the card's own script called it.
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
      const n = Object.keys(states).length;
      const gone = (d.missing || []).length;
      state.liveSeen[insightId] = n
        ? { at: Date.now(), n, gone, ok: !gone }
        : { ...(state.liveSeen[insightId] || {}), gone, ok: !gone };
    } catch (e) {
      // A refresh that did not arrive leaves the card showing what it
      // last had, which is the same thing a card with no live entities
      // shows and is never worse than blanking it — but it must not go on
      // claiming the readings are current. The arrival stamp is KEPT so
      // the foot can age from the last real one rather than resetting.
      const prev = state.liveSeen[insightId] || {};
      state.liveSeen[insightId] = { ...prev, gone: 0, ok: false };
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
  if (!seen || seen.ok) return "";
  // Some are here and some are not, or none ever was: the entity behind
  // one was renamed or removed since the card was made.
  const all = declared || seen.gone || 0;
  if (seen.gone && (seen.gone < all || !seen.at)) {
    return seen.gone < all ? `· ${seen.gone} of ${all} live readings not arriving`
      : `· ${all} live reading${all === 1 ? "" : "s"} not arriving`;
  }
  if (!seen.at) return "";
  const n = declared || seen.n || 0;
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
  span.textContent = liveAgeText(id, Number(span.dataset.liveN) || 0);
  span.classList.toggle("stale", !!span.textContent);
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

