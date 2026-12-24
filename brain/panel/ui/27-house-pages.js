// --------------------------------------------------------------- house pages
// Everything known about one room, system or device on one page, in the
// House book pane: a row of pills picks the book or a page. A line looks and
// is edited as a line of the book is (`bookEntryNode`).
const pageView = { open: "", adding: false };

async function pagePost(what, body) {
  upState.pages = { ...upState.pages, ...await api(`api/house_pages/${what}`, {
    method: "POST", body: JSON.stringify({ page: pageView.open, ...body }) }) };
}

const PAGE_ACTS = {
  gone: "Takes it off this page",
  save: (entry, text) => pagePost("edit", { id: entry.id, text }),
  remove: async (entry) => {
    if (!window.confirm("Take this line off the page?")) return;
    try {
      await pagePost("delete", { id: entry.id });
      renderUpBook();
      toast("Taken out");
    } catch (e) { toast(e.message); }
  },
};

function startHousePages(btn) {
  return upPress(btn, "pages", "api/house_pages/run", null,
    () => "Writing the pages. It takes a minute or two");
}

function renderHousePages(reading) {
  const host = $("#housePages");
  if (!host) return;
  // The same rule as the book's: a poll never takes away the box somebody
  // is typing in.
  if (reading === true && host.querySelector("textarea")) return;
  const st = upState.pages || {};
  const pages = st.pages || [];
  if (!pages.some((p) => p.id === pageView.open)) pageView.open = "";
  const page = pages.find((p) => p.id === pageView.open);
  const offer = $("#housePagesOffer");
  host.textContent = "";
  offer.textContent = "";
  $("#upBook").hidden = !!page;
  $("#bookAdd").hidden = !!page;
  $("#bookMoreHost").hidden = !!page;
  if (st.running || st.last_error || st.fetch_error || (st.held && page)) {
    host.appendChild(upStatus(st, "Writing the pages…"));
  }
  if (!pages.length) {
    if (!upState.pages || st.fetch_error || st.running) return;
    const box = el("div", "bookempty");
    box.appendChild(el("p", null, "Pages for single rooms and devices"));
    box.appendChild(el("p", "muted", "brAIn writes a page each about up to five rooms, "
      + "systems and devices it knows the most about, and shows where two things it "
      + "was told disagree. It looks again once a week and rewrites only the pages "
      + "whose facts or automations changed. Each time is one Claude run."));
    if (st.last_note) box.appendChild(el("p", "muted", st.last_note));
    const go = upButton("Write the pages");
    go.addEventListener("click", () => startHousePages(go));
    box.appendChild(go);
    offer.appendChild(box);
    return;
  }
  const row = el("div", "pillseg pagepick");
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", "Page");
  [{ id: "", title: "Whole house" }, ...pages].forEach((p) => {
    const on = p.id === pageView.open;
    const b = el("button", "pill" + (on ? " active" : ""), p.title);
    b.type = "button";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.addEventListener("click", () => {
      Object.assign(pageView, { open: p.id, adding: false });
      Object.assign(bookView, { editing: "", draft: null });
      renderUpBook();
    });
    row.appendChild(b);
  });
  host.appendChild(row);
  if (page) host.appendChild(housePageNode(page, st));
}

function housePageNode(page, st) {
  const box = el("div", "bookbody");
  const run = st.last_run;
  const said = [`${page.kind_word}. Updated ${timeAgo(new Date(page.at * 1000).toISOString())}`];
  if (run) {
    said.push(`the last update used ${(run.tokens_in + run.tokens_out).toLocaleString()} `
      + `tokens for ${run.pages} page${run.pages === 1 ? "" : "s"}`);
  }
  box.appendChild(el("p", "upline muted", said.join(" · ")));

  for (const c of page.conflicts || []) {
    const sec = el("section", "upbooksec pageconflict");
    sec.appendChild(el("h3", null, "Two sources disagree"));
    sec.appendChild(el("p", null, bookPlain(c.text)));
    const ul = el("ul", "pagesays");
    c.sources.forEach((s) => ul.appendChild(el("li", null, bookPlain(s.label))));
    sec.appendChild(ul);
    const acts = el("div", "pageacts");
    const ask = upButton("Ask brAIn to sort it out",
      "Opens a chat about it. Nothing changes until you say so");
    ask.addEventListener("click", () => askAbout(
      `On the house page "${page.title}" two sources disagree: ${c.text}\n`
      + c.sources.map((s) => `- ${s.label} (${s.key})`).join("\n")
      + "\nFind out which is right, tell me, and say what should be corrected.",
      ask, `${page.title}: two sources disagree`));
    const no = upButton("Dismiss", "Stays away until one of the two changes");
    no.addEventListener("click", async () => {
      no.disabled = true;
      try {
        await pagePost("dismiss", { id: c.id });
        renderUpBook();
      } catch (e) { no.disabled = false; toast(e.message); }
    });
    acts.append(ask, no);
    sec.appendChild(acts);
    box.appendChild(sec);
  }

  const sec = el("section", "upbooksec");
  const ul = el("ul", "upbooklist");
  for (const line of page.lines) {
    const li = bookEntryNode(line, PAGE_ACTS);
    if (line.stale && bookView.editing !== line.id) {
      li.insertBefore(el("p", "booknote warn",
        "What this came from is gone or no longer true. Check it, or delete it."),
      li.querySelector(".bookfoot"));
    }
    ul.appendChild(li);
  }
  sec.appendChild(ul);
  sec.appendChild(pageView.adding ? pageAddBox() : pageAddButton());
  box.appendChild(sec);
  return box;
}

function pageAddButton() {
  const b = el("button", "btn small ghost booksecadd", "Add a line");
  b.type = "button";
  tip(b, "Your own words, kept through every rewrite");
  b.addEventListener("click", () => {
    pageView.adding = true;
    renderUpBook();
    $("#pageAddText").focus();
  });
  return b;
}

function pageAddBox() {
  const wrap = el("div", "bookentry");
  const text = el("textarea", "bookedit");
  text.id = "pageAddText";
  text.rows = 2;
  text.maxLength = 400;
  text.setAttribute("aria-label", "A line for this page");
  const row = el("div", "bookeditrow");
  const save = el("button", "btn small primary", "Add");
  const cancel = el("button", "btn small ghost", "Cancel");
  const close = () => { pageView.adding = false; renderUpBook(); };
  save.addEventListener("click", async () => {
    if (!text.value.trim()) { toast("Type the line first"); return; }
    save.disabled = true;
    try {
      await pagePost("write", { text: text.value.trim() });
      close();
    } catch (e) { save.disabled = false; toast(e.message); }
  });
  cancel.addEventListener("click", close);
  text.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") cancel.click();
    if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) save.click();
  });
  row.append(save, cancel);
  wrap.append(text, row);
  return wrap;
}
