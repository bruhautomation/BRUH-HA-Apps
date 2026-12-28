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
  queue: [],         // [{id, key, sid, text, pictures}]: sent while answering, not gone yet (#2241)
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
// asked again as a card under Insights, so an answer worth keeping outlives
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
  save.title = "Ask this again as a card under Insights › Cards";
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await api("api/generate", {
        method: "POST", body: JSON.stringify({ question, report: true }) });
      row.textContent = "";
      row.appendChild(el("span", "msgsaved", "Saving as a report under Insights › Cards"));
      toast("Saving as a report — it will be under Insights › Cards when it is ready");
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

// The pictures a message carried, over its words. A tap shows one whole,
// in place. A copy brAIn no longer keeps says so rather than drawing a
// broken image.
function chatPicturesNode(ids) {
  const box = el("div", "msgpics");
  ids.forEach((id, i) => {
    const btn = el("button", "msgpic");
    btn.type = "button";
    btn.setAttribute("aria-label", `Picture ${i + 1}: show it whole`);
    btn.setAttribute("aria-expanded", "false");
    const img = el("img");
    img.alt = "";
    img.addEventListener("error", () => btn.replaceWith(
      el("span", "msgpicgone", "A picture was here. brAIn no longer keeps a copy.")));
    img.src = `api/chat/picture/${encodeURIComponent(id)}`;
    btn.appendChild(img);
    btn.addEventListener("click", () => {
      const whole = btn.classList.toggle("whole");
      btn.setAttribute("aria-expanded", String(whole));
      btn.setAttribute("aria-label",
        `Picture ${i + 1}: ${whole ? "make it small" : "show it whole"}`);
    });
    box.appendChild(btn);
  });
  return box;
}

function chatWithPictures(row, ids) {
  if (Array.isArray(ids) && ids.length) {
    row.classList.add("pics");
    row.insertBefore(chatPicturesNode(ids), row.firstChild);
  }
  return row;
}

function chatUserNode(text) {
  const row = el("div", "msg user");
  const t = String(text || "");
  if (!t.startsWith(DISCUSS_PREFIX)) {
    const bubble = ownWords(el("div", "bubble", t));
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
    more.appendChild(ownWords(el("div", "dbody", rest)));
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
    // The first message of a chat could not be sent: the welcome is back,
    // and with it the box at the foot of the page.
    $("#chatEmpty").classList.toggle("hidden", chatLog().childElementCount > 0);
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
  const wire = /^mcp__/.test(ev.tool || "");   // named as its step is, below
  const head = el("div", "permhead", "Claude wants to use "
    + (wire ? `“${toolDisplayName(ev.tool)}”` : ev.tool || "a tool"));
  if (wire) head.title = ev.tool;
  card.appendChild(head);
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
      chatAppend(chatWithPictures(chatUserNode(ev.text), ev.pictures), true);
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
      chatStatus(`Running ${ev.name ? toolDisplayName(ev.name) : "a tool"}…`);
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
      {
        const box = el("div", "chatnotice" + (ev.level === "error" ? " error" : ""),
          ev.text || "");
        if (ev.sign_in) {
          const b = el("button", "btn small primary", "Sign in to Claude");
          b.type = "button";
          b.addEventListener("click", openSignIn);
          box.append(" ", b);
        }
        chatAppend(box);
      }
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
      if (!chatState.replaying) chatListSoon(10000);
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
      chatQueueFlushOthers();
      chatListUnknown(ev.sessions || []);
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
      if (ev.text) chatQueueIntoBox([ev.text]);
      chatPicsBack(ev.pictures);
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

// Whether a queued message is this conversation's. By its key, or by the id
// Claude Code knows it under: after a restart the server holds the same
// conversation under a new key.
function chatQueueIsMine(q) {
  return q.key === chatState.key || (!!q.sid && q.sid === chatState.sessionId);
}

function chatQueueMine() {
  return chatState.queue.filter(chatQueueIsMine);
}

// The id this page's conversation goes by, also on what is queued for it:
// a new chat gets one only after its first message.
function chatNamed(id) {
  chatState.sessionId = id || null;
  if (!id) return;
  chatState.queue.forEach((q) => { if (q.key === chatState.key) q.sid = id; });
}

function chatEnqueue(text, pictures) {
  chatState.queue.push({ id: `q${Date.now()}${Math.random().toString(36).slice(2, 6)}`,
    key: chatState.key, sid: chatState.sessionId, text, pictures });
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
  chatState.queue = chatState.queue.filter((q) => !mine.includes(q));
  chatQueueIntoBox(mine.map((q) => q.text).filter(Boolean));
  mine.forEach((q) => chatPicsBack(q.pictures));
  renderChatQueue();
}

function chatQueueFlush() {
  if (chatState.runState === "busy" || chatState.runState === "starting"
      || chatState.runState === "error" || chatSendInFlight()) return;
  const next = chatQueueMine()[0];
  if (!next) return;
  chatQueueTake(next.id);
  chatSend(next.text, next.pictures);
}

// Queued in a chat this page has left: it goes when that chat's answer
// ends, as it would with that chat on screen. One at a time per chat, and
// one that is refused waits in the queue for the next change.
const chatQueueSending = new Set();
function chatQueueFlushOthers() {
  chatState.queue.slice().forEach(async (q) => {
    if (!q.sid || chatQueueIsMine(q) || chatQueueSending.has(q.sid)) return;
    const there = chatState.liveSessions[q.sid];
    if (!there || !there.live || there.busy || there.needs_ok) return;
    chatQueueSending.add(q.sid);
    chatQueueTake(q.id);
    try {
      await api("api/chat/send", { method: "POST", body: JSON.stringify({
        text: q.text, pictures: q.pictures, session_key: q.key, session_id: q.sid }) });
    } catch (e) {
      chatState.queue.unshift(q);
      renderChatQueue();
    } finally {
      chatQueueSending.delete(q.sid);
    }
  });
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
    if (q.text) words.appendChild(el("span", "chatqtext", q.text));
    const n = q.pictures.length;
    if (n) words.appendChild(el("span", "chatqlabel", n === 1 ? "1 picture" : `${n} pictures`));
    li.appendChild(words);
    const acts = el("div", "chatqacts");
    const edit = el("button", "btn small", "Edit");
    edit.type = "button";
    edit.addEventListener("click", () => {
      const item = chatQueueTake(q.id);
      if (!item) return;
      if (item.text) chatQueueIntoBox([item.text]);
      chatPicsBack(item.pictures);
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
  const typed = !!$("#chatInput").value.trim() || chatPics.length > 0;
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
      chatState.key = ev.key || chatState.key;
      chatNamed(ev.session_id);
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
      // A new key on a conversation with something queued: brAIn restarted,
      // and cut off the answer it was waiting for. Back to the box, as after
      // a turn that failed.
      if (chatQueueMine().some((q) => q.key !== chatState.key)) chatQueueToComposer();
      chatQueueFlushOthers();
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
    // Only `info` is about this conversation: `switched` and `session_asks`
    // carry the id of another one.
    if (ev.type === "info" && ev.session_id) chatNamed(ev.session_id);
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

async function chatSend(text, pictures = []) {
  text = (text || "").trim();
  if (!text && !pictures.length) return;
  // The first message makes a conversation: there is a list to go back to.
  document.body.classList.remove("ask-empty");
  // Still answering, or a send not yet answered: it waits its turn (#2241).
  if (chatState.runState === "busy" || chatSendInFlight()) {
    chatEnqueue(text, pictures);
    return;
  }
  // The busy state hasn't landed yet, but the person has let go of the
  // message — the status line starts here so the send is visibly in flight.
  chatState.pendingSend = Date.now();
  chatStatus("Sending…");
  const from = chatState.key;
  try {
    const out = await api("api/chat/send", {
      method: "POST", body: JSON.stringify({ text, pictures, ...chatWho() }) });
    if (out && out.key && out.key !== from && chatState.key === from) {
      // The server holds this conversation anew (another device closed it),
      // so what this page is reading ended: the answer is on the new one.
      if (from) chatReconnect(out.key, out.session_id);
      else chatState.key = out.key;
    }
    if (out && out.pending) chatStatus("Starting Claude…");
  } catch (e) {
    chatState.pendingSend = 0;
    chatStatusClear();
    // Put it back rather than losing what they typed.
    if (text) chatQueueIntoBox([text]);
    chatPicsBack(pictures);
    toast(e.message);
  }
}

