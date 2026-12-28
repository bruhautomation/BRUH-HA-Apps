// The changelog a panel opens from its version number.
//
// The source is branding/ui/changelog.js; every panel carries a copy
// (`python3 .github/scripts/ui_tokens.py --write` puts it there). It has no
// dependencies and takes its colours from the panel's own variables.
//
// Anything with a `data-changelog` attribute opens it, and `bruhChangelog.open()`
// does the same from code. It reads CHANGELOG.md, served beside the page, and
// everything in it reaches the page as text, never as markup.
(() => {
  "use strict";
  const PAGE = 15;            // releases drawn at a time: some logs are 100 KB
  const CSS = `
button.version-link { font: inherit; color: inherit; background: none; border: 0; min-height: 0; padding: var(--sp-1, 4px) 0;
  text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
button.version-link:hover { background: none; text-decoration-thickness: 2px; }
@media (pointer: coarse) { button.version-link { min-height: 44px; } }
dialog.bruh-changelog { box-sizing: border-box; width: min(var(--page-read, 760px), calc(100vw - 32px)); max-width: none;
  max-height: min(80vh, 900px); margin: auto; padding: 0; overflow: hidden; text-align: left;
  border: 1px solid var(--line, var(--glass-line, var(--divider-color, GrayText))); border-radius: 12px;
  background: var(--panel, var(--surface, var(--card-background-color, Canvas)));
  color: var(--ink, var(--primary-text-color, CanvasText));
  font-size: 14px; line-height: 20px; box-shadow: 0 12px 40px rgba(0, 0, 0, .3); }
dialog.bruh-changelog[open] { display: flex; flex-direction: column; }
dialog.bruh-changelog::backdrop { background: rgba(0, 0, 0, .55); }
.bruh-changelog .cl-head { display: flex; align-items: center; gap: 12px; padding: 12px 16px;
  border-bottom: 1px solid var(--line, var(--glass-line, var(--divider-color, GrayText))); }
.bruh-changelog .cl-head h2 { flex: 1; min-width: 0; margin: 0; font-size: 16px; line-height: 24px; font-weight: 600; }
.bruh-changelog button { font: inherit; font-weight: 600; min-height: 40px; padding: 0 16px; border-radius: 8px; cursor: pointer;
  color: inherit; background: transparent;
  border: 1px solid var(--line, var(--glass-line, var(--divider-color, GrayText))); }
.bruh-changelog button:hover { background: color-mix(in srgb, currentColor 10%, transparent); }
.bruh-changelog button:focus-visible, .bruh-changelog .cl-body:focus-visible { outline: 2px solid currentColor; outline-offset: -2px; }
.bruh-changelog .cl-body { padding: 16px; overflow-y: auto; overscroll-behavior: contain; overflow-wrap: anywhere; }
.bruh-changelog section + section { margin-top: 16px; padding-top: 16px;
  border-top: 1px solid var(--line, var(--glass-line, var(--divider-color, GrayText))); }
.bruh-changelog h3 { margin: 0; font-size: 16px; line-height: 24px; font-weight: 600; }
.bruh-changelog h4 { margin: 12px 0 4px; font-size: 12px; line-height: 16px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em;
  color: var(--muted, var(--dim, var(--ink-2, var(--secondary-text-color, inherit)))); }
.bruh-changelog p { margin: 8px 0; }
.bruh-changelog ul { margin: 4px 0; padding-left: 20px; list-style: disc; }
.bruh-changelog li { margin: 4px 0; }
.bruh-changelog li.cl-sub { margin-left: 20px; list-style: circle; }
.bruh-changelog code { font-size: 12px; padding: 0 4px; border-radius: 4px; background: color-mix(in srgb, currentColor 12%, transparent); }
.bruh-changelog .cl-more { margin-top: 16px; }
@media (pointer: coarse) { .bruh-changelog button { min-height: 44px; } }`;

  const node = (tag, props, ...kids) => {
    const made = Object.assign(document.createElement(tag), props);
    made.append(...kids);
    return made;
  };

  /** **bold**, `code` and [words](address), as nodes; the rest as text. */
  function inline(text) {
    return text.split(/(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/).filter(Boolean).map((part) => {
      if (/^\*\*.+\*\*$/.test(part)) return node("strong", {}, ...inline(part.slice(2, -2)));
      if (/^`[^`]+`$/.test(part)) return node("code", {}, part.slice(1, -1));
      const link = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(part);
      return link ? link[1] : part;
    });
  }

  /** [{version, blocks: [{kind: "head" | "item" | "sub" | "text", text}]}], in the file's order. */
  function parse(markdown) {
    const releases = [];
    let block = null;
    for (const raw of markdown.split(/\r?\n/)) {
      const line = raw.trim();
      const release = /^##\s+\[?v?([^\]]+)\]?(.*)$/.exec(raw);
      if (release) {
        releases.push({ version: (release[1] + release[2]).trim(), blocks: [] });
        block = null;
        continue;
      }
      if (!releases.length) continue;                 // the file's own title and preamble
      const { blocks } = releases[releases.length - 1];
      const head = /^#{3,}\s+(.*)$/.exec(raw);
      const item = /^(\s*)(?:[-*]|\d+\.)\s+(.*)$/.exec(raw);
      if (!line) block = null;
      else if (head) { blocks.push({ kind: "head", text: head[1] }); block = null; }
      else if (item) blocks.push(block = { kind: item[1].length > 1 ? "sub" : "item", text: item[2] });
      else if (block) block.text += " " + line;        // a wrapped line joins what it continues
      else blocks.push(block = { kind: "text", text: line });
    }
    return releases;
  }

  function draw(release) {
    const section = node("section", {}, node("h3", {}, release.version));
    let list = null;
    for (const { kind, text } of release.blocks) {
      if (kind === "item" || kind === "sub") {
        if (!list) section.append(list = node("ul"));
        list.append(node("li", { className: kind === "sub" ? "cl-sub" : "" }, ...inline(text)));
      } else {
        list = null;
        section.append(node(kind === "head" ? "h4" : "p", {}, ...inline(text)));
      }
    }
    return section;
  }

  async function load(url) {
    const answer = await fetch(url, { cache: "no-cache" });
    if (!answer.ok) throw new Error(`HTTP ${answer.status}`);
    return parse(await answer.text());
  }

  async function open(options = {}) {
    if (document.querySelector("dialog.bruh-changelog")) return;
    style();
    const body = node("div", { className: "cl-body", tabIndex: 0 }, node("p", {}, "Loading…"));
    const shut = node("button", { type: "button" }, options.close || "Close");
    const title = node("h2", { id: "bruhChangelogTitle" }, options.title || "What's new");
    const dialog = node("dialog", { className: "bruh-changelog" }, node("div", { className: "cl-head" }, title, shut), body);
    dialog.setAttribute("aria-labelledby", title.id);
    const from = document.activeElement;
    shut.onclick = () => dialog.close();
    // A press on the dimmed page behind it. The dialog has no padding, so only that lands on it.
    dialog.onclick = (event) => { if (event.target === dialog) dialog.close(); };
    // The panel's own shortcuts stay out of it; Escape still closes it.
    dialog.onkeydown = (event) => event.stopPropagation();
    dialog.onclose = () => { dialog.remove(); from?.focus?.({ preventScroll: true }); };
    document.body.append(dialog);
    dialog.showModal();
    let releases = [];
    try { releases = await load(options.url || "CHANGELOG.md"); } catch { /* said below */ }
    if (!releases.length) {
      body.replaceChildren(node("p", {}, options.failed || "The changelog could not be read."));
      return;
    }
    let shown = 0;
    const more = node("button", { type: "button", className: "cl-more" }, options.more || "Show older versions");
    more.onclick = () => {
      const next = releases.slice(shown, shown += PAGE).map(draw);
      more.before(...next);
      more.hidden = shown >= releases.length;
      if (more.hidden) more.style.display = "none";
      if (shown > PAGE) { next[0].tabIndex = -1; next[0].focus({ preventScroll: true }); }
    };
    body.replaceChildren(more);
    more.onclick();
  }

  function style() {
    if (document.getElementById("bruhChangelogCss")) return;
    document.head.append(node("style", { id: "bruhChangelogCss" }, CSS));
  }

  /** The newest version in the log, for a panel that is not told its own. */
  const newest = async (url) => (await load(url))[0]?.version.split(/\s/)[0] || "";

  globalThis.bruhChangelog = { open, newest };
  if (document.querySelector("[data-changelog]")) style();
  document.addEventListener("click", (event) => {
    if (!event.target.closest?.("[data-changelog]")) return;
    event.preventDefault();
    open();
  });
})();
