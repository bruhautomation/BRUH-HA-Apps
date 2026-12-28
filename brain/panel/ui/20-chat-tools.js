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
// Once this press is over: it is outside the ⋯, so it would close it again.
$("#chatModelPick").addEventListener("click", () =>
  setTimeout(() => openModelPick($("#termMenu"))));

// Stopping our session first is the point, not a side effect: while the
// panel holds the conversation open, the terminal is being asked to resume
// something that is still in use.
async function chatHandoff() {
  if (chatState.runState === "busy" && !window.confirm(
    "Claude is still answering here. Switching to the terminal ends that "
    + "answer. Switch now?")) return;
  // The stop below ends the turn, and what is queued would go out behind the
  // terminal: it waits in the box instead.
  chatQueueToComposer();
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
  const inside = $("#termMenuPop").contains(document.activeElement);
  $("#termMenuPop").classList.add("hidden");
  $("#termMenu").setAttribute("aria-expanded", "false");
  if (inside) $("#termMenu").focus({ preventScroll: true });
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
  // Signed out, Ask is the sign-in card: a shell started behind it would
  // open on Claude Code's own login and still be there after signing in.
  if (!frame || askSignedOut()) return;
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

// One place to sign in, whichever face Ask has: signed out, the tab is a
// card with a button to it. Somebody who wants the shell anyway can open it.
let termAnyway = false;
function askSignedOut() {
  return !!state.status && !state.status.authenticated && !termAnyway;
}

function syncAskSignIn() {
  const out = askSignedOut();
  document.body.classList.toggle("ask-signin", out);
  $("#askSignInTerm").classList.toggle("hidden", chatState.session !== "classic");
  if (!out && currentView === "terminal"
      && chatState.session === "classic") loadTerminalFrame();
}

$("#askSignInGo").addEventListener("click", openSignIn);
$("#askSignInTerm").addEventListener("click", () => {
  termAnyway = true;
  syncAskSignIn();
});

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
  syncAskSignIn();
}

$("#termMode").addEventListener("click", () => {
  switchTermMode(chatState.session === "classic" ? "chat" : "classic");
});

