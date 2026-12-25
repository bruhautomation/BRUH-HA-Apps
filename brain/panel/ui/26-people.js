// ---------------------------------------------------------------------------
// Memory › People: one profile per household member (people.py). Every
// line carries when it was written and where it came from, and the
// household can edit or remove any of them; a removal has Undo. Somebody
// marked as a child changes nothing here (`manage`).
// ---------------------------------------------------------------------------
const peopleState = { data: null };

const PEOPLE_SOURCE_WORDS = {
  person: "added by you",
  conversation: "from a conversation",
  import: "imported",
};

function peopleDay(iso) {
  if (!iso) return "";
  return shortDate(new Date(iso + "T12:00:00").getTime() / 1000) || iso;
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
  const text = ownWords(el("p", "plinetext", line.text));
  // About a person, in somebody's own words: no picture of this page that
  // brAIn takes shows it (devloop/screens.py).
  text.dataset.private = "";
  body.appendChild(text);
  const meta = [peopleDay(line.date), line.from || PEOPLE_SOURCE_WORDS[line.source] || ""]
    .filter(Boolean).join(" · ");
  if (meta) body.appendChild(el("p", "plinemeta", meta));
  row.appendChild(body);
  if (!peopleState.data.manage) return row;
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
  const sel = peopleSectionSelect(sections, person.ha === false || person.child ? "notes" : "projects");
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
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.isComposing) go(); });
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
  if (pending.length >= f.files || !data.manage) return;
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

// What Knowledge holds about somebody, read here and changed there: one press
// opens Knowledge on that person, where each fact can be deleted.
const PEOPLE_FACTS_SHOWN = 6;
const PEOPLE_CHILD_WORDS = "Child (only the adults here see this profile)";

function peopleFacts(person) {
  const facts = person.facts || [];
  const box = el("div", "pfacts");
  if (!facts.length) return box;
  box.appendChild(el("h3", "psec", "From Knowledge"));
  const ul = el("ul", "plines");
  facts.forEach((f, i) => {
    const row = el("li", "pline");
    row.hidden = i >= PEOPLE_FACTS_SHOWN;
    const body = el("div", "plinebody");
    const text = ownWords(el("p", "plinetext", f.text));
    text.dataset.private = "";
    body.append(text, el("p", "plinemeta",
      [shortDate(f.ts), kSourceLabel(f.source)].filter(Boolean).join(" · ")));
    row.appendChild(body);
    ul.appendChild(row);
  });
  box.appendChild(ul);
  const acts = el("div", "plineacts");
  if (facts.length > PEOPLE_FACTS_SHOWN) {
    const more = el("button", "btn", `Show all ${facts.length}`);
    more.type = "button";
    more.addEventListener("click", () => {
      ul.querySelectorAll("li").forEach((li) => { li.hidden = false; });
      more.remove();
    });
    acts.appendChild(more);
  }
  const open = el("button", "btn", "Open in Knowledge");
  open.type = "button";
  open.addEventListener("click", () => {
    const slug = person.id.slice("person.".length);
    Object.assign(factsView, { q: "", kind: "", source: "", subject: `person:${slug}|${person.id}` });
    $("#kKnownSearch").value = "";
    switchView("memory");
  });
  acts.appendChild(open);
  box.appendChild(acts);
  return box;
}

function peopleCheck(words, on) {
  const label = el("label", "check srccheck");
  const box = el("input");
  box.type = "checkbox";
  box.checked = !!on;
  label.append(box, el("span", null, words));
  return { label, box };
}

// Whose profile is a child's, said on the profile itself.
function peopleChildMark(person) {
  const { label, box } = peopleCheck(PEOPLE_CHILD_WORDS, person.child);
  box.addEventListener("change", async () => {
    box.disabled = true;
    try {
      await api(`api/people/${encodeURIComponent(person.id)}`,
        { method: "PUT", body: JSON.stringify({ child: box.checked }) });
    } catch (e) { toast(e.message); }
    loadPeople();
  });
  return label;
}

// Somebody with no person in Home Assistant, a child mostly.
function peopleAddSomeone() {
  const card = el("section", "pcard paddwho");
  card.appendChild(el("h2", "pname", "Add someone"));
  card.appendChild(el("p", "hint tight", "For somebody with no person in Home Assistant, such as a child."));
  const input = el("input", "pinput");
  input.type = "text";
  input.maxLength = 60;
  input.placeholder = "Name";
  input.setAttribute("aria-label", "Name");
  const child = peopleCheck(PEOPLE_CHILD_WORDS, true);
  const add = el("button", "btn primary", "Add");
  add.type = "button";
  const go = async () => {
    if (!input.value.trim()) { input.focus(); return; }
    add.disabled = true;
    try {
      await api("api/people", { method: "POST",
        body: JSON.stringify({ name: input.value, child: child.box.checked }) });
      await loadPeople();
      toast(`Added ${input.value.trim()}.`);
    } catch (e) {
      add.disabled = false;
      toast(e.message);
    }
  };
  add.addEventListener("click", go);
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.isComposing) go(); });
  const acts = el("div", "paddacts");
  acts.appendChild(add);
  card.append(input, child.label, acts);
  return card;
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
  }
  for (const person of list) {
    const card = el("article", "pcard");
    // A child, and anybody the household added itself, is in none of the
    // development loop's pictures: not the name, nor that they are here.
    if (person.child || person.ha === false) card.dataset.private = "";
    const head = el("header", "pcardhead");
    const title = el("h2", "pname", person.name);
    head.appendChild(title);
    if (person.id === data.viewer) head.appendChild(el("span", "ptag", "You"));
    if (person.child) head.appendChild(el("span", "ptag", "Child"));
    if (person.ha === false) {
      head.appendChild(el("span", "ptag", person.from_notes ? "From earlier notes" : "Added by you"));
    }
    if (!person.closed && !person.in_house) {
      head.appendChild(el("span", "ptag", "No longer in Home Assistant"));
    }
    if (data.manage && (!person.in_house || person.ha === false)) {
      const rm = el("button", "btn", "Remove profile");
      rm.type = "button";
      rm.addEventListener("click", async () => {
        rm.disabled = true;
        try {
          const out = await api(`api/people/${encodeURIComponent(person.id)}`, { method: "DELETE" });
          await loadPeople();
          toast("Removed " + person.name + "'s profile.", out.undo);
        } catch (e) { rm.disabled = false; toast(e.message); }
      });
      head.appendChild(rm);
    }
    card.appendChild(head);
    if (person.closed) {
      card.classList.add("empty");
      card.appendChild(el("p", "hint tight", "Only the adults here see this profile."));
      box.appendChild(card);
      continue;
    }
    const lines = person.lines || [];
    if (!lines.length && !(person.facts || []).length) {
      // A name with nothing under it, said as that, never laid out as if
      // it were somebody's whole profile.
      card.classList.add("empty");
      card.appendChild(el("p", "hint tight", !person.in_house ? "Nothing kept."
        : !data.manage ? `Nothing kept about ${person.name} yet.`
        : person.ha === false
          ? `Nothing kept about ${person.name} yet. Add a note below, and brAIn has it when an adult here talks to it.`
          : `Nothing kept about ${person.name} yet. Lines come from what ${person.name} tells `
            + "brAIn's chat while signed in to Home Assistant as themselves, from an import in "
            + "⚙ › Sources, and from what you add here."));
    }
    for (const sec of sections) {
      const rows = lines.filter((l) => l.section === sec.key);
      if (!rows.length) continue;
      card.appendChild(el("h3", "psec", sec.label));
      const ul = el("ul", "plines");
      for (const line of rows) ul.appendChild(peopleLineRow(person, line, sections));
      card.appendChild(ul);
    }
    card.appendChild(peopleFacts(person));
    if (person.in_house && data.manage) {
      card.append(peopleAddForm(person, sections), peopleChildMark(person));
    }
    box.appendChild(card);
  }
  if (data.manage) box.appendChild(peopleAddSomeone());
}

// ---------------------------------------------------------------------------
// ⚙ › Sources › Bring in what Claude knows about you: a claude.ai export or pasted memory,
// read in this house by its structure, listed with where each line came
// from, and kept only where the person ticks it.
// ---------------------------------------------------------------------------
const SRC_KIND_WORDS = { fact: "Memory", project: "Project", skill: "Skill", topic: "Conversation" };
let srcWired = false;

// ⚙ › Sources › Let the Claude app read brAIn's memory (#1917): the address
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
  // An empty picker is a question with no answers to choose from.
  sel.closest(".srcfield").hidden = !sel.options.length;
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
    words.appendChild(ownWords(el("span", "srctext", it.text)));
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
