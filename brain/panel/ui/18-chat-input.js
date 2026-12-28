// ------------------------------------------------- pictures in a message
//
// Chosen with the button, pasted into the box, or dropped on the
// conversation. Each is redrawn here at Claude's own useful size (1568 px on
// its long side) as a JPEG, so a 12 MB phone photo goes up as a few hundred
// KB, any format the browser can open is accepted, and the place a photo was
// taken, which phones write inside the file, never leaves the device. It is
// uploaded at once and the message names it by id.
const PIC_MAX_SIDE = 1568;
const PIC_MAX = 4;   // chat_pictures.MAX_PER_MESSAGE
const chatPics = []; // {id, src, ready}: `ready` settles when it is uploaded

async function picShrink(file) {
  const src = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = src;
    try { await img.decode(); }
    catch (e) { throw new Error("That file is not a picture this browser can open."); }
    const scale = Math.min(1, PIC_MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";   // a see-through PNG would turn black as a JPEG
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.88));
    if (!blob) throw new Error("That picture could not be read.");
    return blob;
  } finally {
    URL.revokeObjectURL(src);
  }
}

function picsRender() {
  const box = $("#chatPics");
  box.textContent = "";
  box.classList.toggle("hidden", !chatPics.length);
  chatPics.forEach((pic, i) => {
    const li = el("li", pic.id ? "" : "wait");
    const img = el("img");
    img.alt = `Picture ${i + 1}`;
    if (pic.src) img.src = pic.src;
    const drop = el("button");
    drop.type = "button";
    drop.setAttribute("aria-label", `Remove picture ${i + 1}`);
    drop.appendChild(el("span", "", "×"));
    drop.addEventListener("click", () => picDrop(pic));
    li.append(img, drop);
    box.appendChild(li);
  });
  chatSyncSendStop();
}

function picDrop(pic) {
  const at = chatPics.indexOf(pic);
  if (at < 0) return;
  chatPics.splice(at, 1);
  picsRender();
}

async function picUpload(pic, file) {
  try {
    const blob = await picShrink(file);
    const out = await api("api/chat/picture", {
      method: "POST", headers: { "Content-Type": blob.type }, body: blob, timeout: 60000 });
    pic.id = out.id;
    pic.src = `api/chat/picture/${encodeURIComponent(out.id)}`;
    picsRender();
  } catch (e) {
    picDrop(pic);
    toast(e.message);
  }
}

function picsAdd(files) {
  const pictures = [...files].filter((f) => f.type.startsWith("image/"));
  if (!pictures.length) {
    if (files.length) toast("Only pictures can be added to a message.");
    return;
  }
  const room = PIC_MAX - chatPics.length;
  if (pictures.length > room) toast(`A message takes up to ${PIC_MAX} pictures.`);
  pictures.slice(0, Math.max(0, room)).forEach((file) => {
    const pic = { id: "", src: "", ready: null };
    chatPics.push(pic);
    pic.ready = picUpload(pic, file);
  });
  picsRender();
}

// Pictures of a message that did not go, or that is being edited, back in
// the tray.
function chatPicsBack(ids) {
  (ids || []).forEach((id) => {
    if (chatPics.length >= PIC_MAX || chatPics.some((p) => p.id === id)) return;
    chatPics.push({ id, src: `api/chat/picture/${encodeURIComponent(id)}`,
      ready: Promise.resolve() });
  });
  picsRender();
}

// The box and the tray, sent together. A picture still on its way up is
// waited for: sending without it would ask about nothing.
let chatSubmitting = false;
async function chatSubmit() {
  if (chatSubmitting) return;
  chatSubmitting = true;
  try {
    const before = chatPics.length;
    await Promise.all(chatPics.map((p) => p.ready));
    // One failed to upload and said so; the message waits for a person.
    if (chatPics.length < before) return;
    const ids = chatPics.map((p) => p.id);
    chatPics.length = 0;
    picsRender();
    // Emptied here and not in chatSend, which also sends what was queued
    // while somebody is typing the next one.
    const text = $("#chatInput").value;
    $("#chatInput").value = "";
    // Claude Code's own /login does nothing here; brAIn's sign-in is a page.
    if (text.trim() === "/login" && !ids.length) {
      $("#chatCmds").classList.add("hidden");
      chatGrow();
      chatSyncSendStop();
      openSignIn();
      return;
    }
    $("#chatCmds").classList.add("hidden");
    chatGrow();
    chatSyncSendStop();
    chatSend(text, ids);
  } finally {
    chatSubmitting = false;
  }
}

$("#chatAttach").addEventListener("click", () => $("#chatFile").click());
$("#chatFile").addEventListener("change", (ev) => {
  picsAdd(ev.target.files);
  ev.target.value = "";   // the same file can be chosen again
});
$("#chatInput").addEventListener("paste", (ev) => {
  const files = [...((ev.clipboardData && ev.clipboardData.files) || [])]
    .filter((f) => f.type.startsWith("image/"));
  // Words win when the clipboard has both: a cell copied from a spreadsheet
  // carries a picture of itself beside its text.
  if (!files.length || ev.clipboardData.getData("text/plain")) return;
  ev.preventDefault();
  picsAdd(files);
});
for (const type of ["dragover", "dragleave", "drop"]) {
  $("#termChat").addEventListener(type, (ev) => {
    if (!ev.dataTransfer || ![...ev.dataTransfer.types].includes("Files")) return;
    ev.preventDefault();   // or the browser opens the file over the panel
    $("#termChat").classList.toggle("dropping", type === "dragover");
    if (type === "drop") picsAdd(ev.dataTransfer.files);
  });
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
  chatSubmit();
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

  if (!enterSends(ev)) return;
  ev.preventDefault();
  chatSubmit();
});

// Enter sends on a keyboard and breaks a line on a touchscreen. On a phone
// the return key is where your thumb is and a two-line message is normal;
// on a desktop, reaching for a button to send is the wrong ergonomics.
function enterSends(ev) {
  if (ev.key !== "Enter" || ev.shiftKey || ev.isComposing) return false;
  return !(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
}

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
  // This page's own conversation. `attached` is whichever any device opened
  // last, so it answers only for a page that is not in one yet.
  const mine = rows.find((s) => s.row_state && (chatState.key || chatState.sessionId
    ? !!s.session_id && s.session_id === chatState.sessionId : s.attached));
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
  const settled = await findAction(f, verb, done, btns, note, extra);
  // Settled: the discussion can carry on, but it is no longer a decision
  // waiting on you, so the bar goes. A refused press leaves it to try again.
  if (settled) setChatFinding(null);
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
    "Working out the change — the steps land on the card in Needs you",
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
                   option.verb === "todo" ? { fix: option.label } : null, true);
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

