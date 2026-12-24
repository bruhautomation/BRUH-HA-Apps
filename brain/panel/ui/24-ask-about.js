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
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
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

// A value that is exactly a stored date (`YYYY-MM-DD`) reads as a date; a
// date inside a sentence is the household's own words and stays.
function personaValue(text) {
  const at = /^(\d{4})-(\d\d)-(\d\d)$/.exec(text);
  if (!at) return text;
  const day = new Date(Number(at[1]), Number(at[2]) - 1, Number(at[3]), 12);
  const real = day.getMonth() === Number(at[2]) - 1 && day.getDate() === Number(at[3]);
  return real ? shortDate(day.getTime() / 1000) : text;
}

// `key: value` of an indented line or a list item, else null.
function personaField(text) {
  const m = PERS_LABEL.exec(text);
  return m && m[1].trim().split(/\s+/).length <= 4 ? { key: m[1].trim(), value: (m[2] || "").trim() } : null;
}

const personaIndent = (line) => line.search(/\S/);
// The fields of a trait that are sentences about it.
const PERS_SAYS = ["is", "means", "why"];
// A lone `- trait: honesty` is a trait too.
const PERS_NAMES = ["trait", "name"];

// The entry that starts at line `i`: `- trait: honesty`, or a nested object's
// `honesty:`, and the lines indented under it (personality.py `_render`).
// `first` is what it is called in the outline, `name` what it calls itself.
// null for a line that starts none, which is shown as it stands.
function personaEntry(lines, i, keys) {
  const item = /^[-*•]\s+(.*)$/.exec(lines[i].trim());
  const first = personaField(item ? item[1].trim() : lines[i].trim());
  const at = personaIndent(lines[i]);
  if (!first || (item ? !first.value : first.value || !at)) return null;
  let end = i + 1;
  while (end < lines.length && personaIndent(lines[end]) > at) end += 1;
  const under = lines.slice(i + 1, end);
  const step = Math.min(...under.map(personaIndent));
  const fields = under.map((line) => (personaIndent(line) === step ? personaField(line.trim()) : null));
  if (!fields.some((f) => f && (f.key === "name" || PERS_SAYS.includes(f.key))) && !(item && keys.has(first.key))) return null;
  const own = fields.find((f) => f && f.key === "name" && f.value);
  return { end, first, under, fields, name: own ? own.value : first.key === "name" ? first.value : "" };
}

// A key or an id as words ("dry_wit"); anything a person wrote as it is.
const personaWords = (text) => (/^[a-z0-9]+([_-][a-z0-9]+)*$/.test(text) ? personaTitle(text) : personaValue(text));

// A trait: its name as a small heading (the id beside it when that says
// something else), what it is, means and is for as sentences, and any other
// field under its own label.
function personaTrait(entry) {
  const box = el("div", "perstrait");
  const id = personaWords(entry.first.value || entry.first.key);
  const head = el("h5", "", entry.name || id);
  if (entry.name && id.toLowerCase() !== personaWords(entry.name).toLowerCase()) head.appendChild(el("span", "", ` · ${id}`));
  box.appendChild(head);
  let rest = [];
  const flush = () => { if (rest.length) personaBody(box, rest); rest = []; };
  entry.fields.forEach((f, n) => {
    if (f && f.key === "name" && f.value) return;
    if (!f || !PERS_SAYS.includes(f.key)) { rest.push(entry.under[n]); return; }
    flush();
    if (f.value) box.appendChild(el("p", "", personaValue(f.value)));
  });
  flush();
  return box;
}

// One section's words: a trait under its name, `- item` lines as a list, an
// indented `key: value` as its own titled line, anything else as paragraphs.
function personaBody(sec, lines) {
  let list = null;
  let para = [];
  const flush = () => {
    if (para.length) sec.appendChild(el("p", "", para.join("\n")));
    para = [];
  };
  const keys = new Set(PERS_NAMES);
  lines.forEach((_, i) => { const e = personaEntry(lines, i, keys); if (e && e.first.value) keys.add(e.first.key); });
  for (let i = 0; i < lines.length; i += 1) {
    const raw = lines[i];
    const t = raw.trim();
    if (!t) { flush(); list = null; continue; }
    const entry = personaEntry(lines, i, keys);
    if (entry) {
      flush();
      list = null;
      sec.appendChild(personaTrait(entry));
      i = entry.end - 1;
      continue;
    }
    const item = /^[-*•]\s+(.*)$/.exec(t);
    if (item) {
      flush();
      if (!list) { list = el("ul"); sec.appendChild(list); }
      list.appendChild(el("li", "", personaValue(item[1])));
      continue;
    }
    list = null;
    const sub = /^\s/.test(raw) ? personaField(t) : null;
    if (sub) {
      flush();
      const p = el("p");
      p.appendChild(el("span", "perssub", personaTitle(sub.key) + (sub.value ? " · " : "")));
      if (sub.value) p.appendChild(document.createTextNode(personaValue(sub.value)));
      sec.appendChild(p);
      continue;
    }
    para.push(personaValue(t));
  }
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
    box.appendChild(el("p", "persempty", "Nothing set yet. Select Edit to say how it speaks and behaves."));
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
  list.hidden = !growth.length;
  $("#grownHead").hidden = !growth.length;
  growth.forEach((g) => {
    const li = el("li", "persentry");
    li.appendChild(el("span", "persdate", stampWords(g.date) || "Undated"));
    li.appendChild(ownWords(el("span", "persline", g.text || "")));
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
  words.appendChild(ownWords(el("span", "presline", main)));
  if (sub) words.appendChild(el("span", "pressub", sub));
  row.appendChild(words);
  if ((buttons || []).length) {
    const acts = el("div", "presacts");
    // Each names the line it is for, in the line's own words.
    buttons.forEach((b) => acts.appendChild(ownWords(b)));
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
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); send.click(); } });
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
  $("#tuneHead").hidden = !t;
  // One line, and nothing else: it asks nothing while it is switched off.
  if (!t) return;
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
      + `${stampWords(b.hours || "08:00–21:00")}, never in quiet hours or to anyone away.`
    : "";
  $("#presHead").hidden = !d.on;
  $("#presWhat").hidden = !d.on;
  // What it wrote before stays readable (and yours to change) while it is off.
  $("#learnedBox").hidden = !d.on && !((p.learned || {}).text);
  const body = $("#presBody");
  body.textContent = "";
  const mine = (Array.isArray(p.growth) ? p.growth : []).filter((g) => g.by === "self");
  if (mine.length) {
    body.appendChild(el("p", "preshead", "Its own notes"));
    mine.slice(0, 6).forEach((g) => body.appendChild(presRow(g.text || "", stampWords(g.date), [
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
// what an instruction does, or to change it, in its own words. An update
// that changes the shipped text under an override says so and shows what
// changed; nothing but Save changes the override.
const instrState = { items: [], key: "", detail: null };

async function loadInstructions() {
  const list = $("#instrList");
  if (!list) return;
  try {
    const data = await api("api/instructions");
    instrState.items = data.items || [];
    instrState.dir = data.dir || "";
    const behind = instrState.items.filter((it) => it.behind).length;
    if (setSummaryData) setSummaryData.instructions_behind = behind;
    setSummary("setSumInstructions", ...instrSummary(behind));
  } catch (e) {
    list.textContent = `Could not read brAIn's instructions: ${e.message}`;
    return;
  }
  renderInstructions();
}

// The section's line on the ⚙ list, and whether it is a warning.
function instrSummary(behind) {
  return behind ? [`${behind} of your versions ${behind === 1 ? "is" : "are"} behind`, true]
    : ["What brAIn tells Claude", false];
}

// How old an override is, and what is known of brAIn's own text since.
function instrAge(d, full) {
  const yours = `Your version is from ${shortDate(d.saved)}`;
  const since = shortDate(d.since);
  if (d.behind) {
    return `${yours}. brAIn's own text has changed since ${since === shortDate(d.saved) ? "then" : since}.`
      + (d.older && full ? ` What it changed before ${since} is not known.` : "");
  }
  if (!d.older) return "";
  return `${yours}, ${resultAge(d.saved)}.`
    + (full ? ` brAIn kept no copy of its own text from then, so what it changed before ${since} cannot be shown.` : "");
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
    if (it.behind) top.appendChild(el("span", "instrpill warn", "Behind"));
    row.appendChild(top);
    row.appendChild(el("span", "instrwhat", it.what));
    const age = it.overridden ? instrAge(it) : "";
    if (age) row.appendChild(el("span", "instrwhat", age));
    row.addEventListener("click", () => openInstruction(it.key));
    box.appendChild(row);
  });
}

// Where a paragraph stands in a text, however its lines are broken.
function instrFind(text, para) {
  const words = String(para || "").trim().split(/\s+/).filter(Boolean);
  const m = words.length && new RegExp(words.map(
    (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+")).exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}

// One paragraph of brAIn's new text into the editor: in the place of the one
// it rewords, else after the one it follows, else at the end.
function instrPlace(c) {
  const box = $("#instrText");
  const text = box.value;
  const was = instrFind(text, c.was);
  const after = instrFind(text, c.after);
  const gap = /^\s*([-*]|\d+[.)])\s/.test(c.text) ? "\n" : "\n\n";
  if (was) box.value = text.slice(0, was[0]) + c.text.trim() + text.slice(was[1]);
  else if (after) box.value = text.slice(0, after[1]) + gap + c.text + text.slice(after[1]);
  else box.value = text.trimEnd() + gap + c.text + "\n";
}

// What changed in brAIn's own text, over the editor: every paragraph with its
// words marked, and a press that puts one into the text below.
function renderInstrDiff(d) {
  const box = $("#instrDiff");
  box.textContent = "";
  box.hidden = !(d.changes && d.changes.length);
  if (box.hidden) return;
  box.appendChild(el("h4", "sethead", "What changed in brAIn's own text"));
  d.changes.forEach((c) => {
    const row = el("div", "instrchange");
    row.appendChild(el("span", "instrwhat",
      { added: "New paragraph", removed: "Taken out", changed: "Reworded" }[c.kind]));
    const p = el("p", "instrpara");
    (c.parts || [[c.kind, c.text || c.was]]).forEach(([how, words]) => {
      p.append(how === "same" ? words : el(how === "added" ? "ins" : "del", null, words), " ");
    });
    row.appendChild(p);
    const text = $("#instrText").value;
    if (c.kind !== "removed" && instrFind(text, c.text)) {
      row.appendChild(el("span", "instrwhat", "In the text below."));
    } else if (c.kind !== "removed") {
      const add = el("button", "btn small", instrFind(text, c.was) ? "Use the new wording" : "Add this paragraph");
      add.type = "button";
      add.addEventListener("click", () => {
        instrPlace(c);
        renderInstrDiff(d);
        toast("Put into the text below. Save keeps it.");
      });
      row.appendChild(add);
    }
    box.appendChild(row);
  });
  const seen = el("button", "btn", "I've seen it");
  seen.type = "button";
  seen.addEventListener("click", instrSeen);
  const foot = el("div", "instrchange");
  foot.appendChild(el("p", "hint tight", "Save keeps your version with what you changed below; I've seen it keeps it as it is. Either way this list goes until brAIn's own text changes again."));
  foot.appendChild(seen);
  box.appendChild(foot);
}

async function instrSeen() {
  try {
    const d = await api(`api/instructions/${encodeURIComponent(instrState.key)}/seen`, { method: "POST" });
    // What is typed below and not saved yet stays as it is.
    instrState.detail = d;
    instrNotes(d);
    renderInstrDiff(d);
    loadInstructions();
  } catch (e) { toast(e.message); }
}

function instrNotes(d) {
  const notes = [d.overridden ? instrAge(d, true) : "", d.error];
  if (d.placeholders && d.placeholders.length) {
    notes.push(`Keep ${d.placeholders.join(", ")}: they are filled in when it is sent.`);
  }
  if (d.kind === "file" && !d.editable) notes.push("brAIn writes this file; it is shown here to read.");
  $("#instrNote").textContent = notes.filter(Boolean).join(" ");
  $("#instrNote").hidden = !$("#instrNote").textContent;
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
  instrNotes(d);
  const text = $("#instrText");
  text.value = d.text || "";
  text.readOnly = !d.editable;
  renderInstrDiff(d);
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
    if (d.behind) {
      lines.push("What brAIn ships has changed since I saved mine. What it said then is under "
        + `"${it.key}" in ${instrState.dir}/base.json; show me what changed and what of it I should take over.`);
    }
  } else {
    lines.push(`The file is ${it.path}.`
      + (d.editable ? "" : " brAIn writes it, so say where the change belongs instead."));
  }
  lines.push("", "Read it, tell me what it makes brAIn do, and help me change it.");
  leaveSettings();
  askAbout(lines.join("\n"), $("#instrAsk"), `brAIn's instruction “${it.title}”`);
});

