"""brAIn's own screens, read off its own page.

The pictures' list was typed by hand and fell behind the page: a tab or a
part of ⚙ added to it was never photographed until somebody remembered the
list. The page is the list now: every tab `index.html` has (``.subtab``, the
one place all of them are named) and every section of ⚙ (``.setnavbtn``).

What a house has switched off is on the page and hidden, so each screen is
opened by a script that says `HIDDEN` when its own button is not shown, and
no picture is taken.
"""
from __future__ import annotations

import functools
import json
import re
from html.parser import HTMLParser
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "index.html"

# What a screen's script answers when this house does not show the screen.
HIDDEN = "hidden"

# Home is the Morph dashboard, photographed as Morph's own.
_NOT_OURS = {"home"}
# Two panes are called by the name on the tab bar, as every report so far has.
_LABELS = {"insights": "Insights", "terminal": "Ask"}
# The one section the page adds itself (`ensureMinecraftSection`), where BRUH
# Minecraft is installed.
_ADDED = [("minecraft", "Minecraft")]

# How many sections of ⚙ one Screens pass takes: each is three pictures
# under one time limit, so a few go with each release and all of them have
# been taken after three.
SECTIONS_A_PASS = 5
SECTION_PREFIX = "settings-"


class _Page(HTMLParser):
    """``tabs`` and ``sections`` as ``[(key, name)]``, in the page's order."""

    def __init__(self) -> None:
        super().__init__()
        self.tabs: list[tuple[str, str]] = []
        self.sections: list[tuple[str, str]] = []
        self._into: list | None = None
        self._key, self._said, self._name = "", "", False

    def handle_starttag(self, tag, attrs):
        at = {k: v or "" for k, v in attrs}
        classes = at.get("class", "").split()
        if tag == "button" and "subtab" in classes and at.get("data-view"):
            self._into, self._key, self._said, self._name = self.tabs, at["data-view"], "", True
        elif tag == "button" and "setnavbtn" in classes and at.get("data-sec"):
            self._into, self._key, self._said, self._name = self.sections, at["data-sec"], "", False
        elif tag == "span" and self._into is self.sections:
            # The row's own name, not the line under it that says how it is set.
            self._name = "setnavname" in classes

    def handle_data(self, data):
        if self._into is not None and self._name:
            self._said += data

    def handle_endtag(self, tag):
        if tag == "span" and self._into is self.sections:
            self._name = False
        elif tag == "button" and self._into is not None:
            self._into.append((self._key, " ".join(self._said.split()) or self._key))
            self._into = None


# A screen is shown the way its own button shows it. A row the page adds or
# uncovers a moment after ⚙ opens is given that moment.
_TAB_JS = r"""
((view) => {
  const tab = document.querySelector(`.subtab[data-view="${view}"]`);
  if (tab && tab.classList.contains("gone")) return "hidden";
  switchView(view);
  return "shown";
})
"""
_SECTION_JS = r"""
(async (sec) => {
  await openSettings();
  const shown = () => {
    const row = document.querySelector(`#setNav .setnavbtn[data-sec="${sec}"]`);
    return !!row && !row.hidden;
  };
  for (let i = 0; i < 20 && !shown(); i++) await new Promise((r) => setTimeout(r, 100));
  if (!shown()) return "hidden";
  showSettingsSection(sec);
  return "shown";
})
"""

# Ask is a person's own conversations, so a picture of it is of an example.
# The page is told the example by the two doors it hears its chats through,
# and from then on it hears nothing else from the house: whatever Ask asks
# for next is left without an answer rather than shown.
_ASK_JS = r"""
((example, page) => {
  const house = window.fetch.bind(window);
  const now = Date.now() / 1000;
  example.list.conversations.forEach((c) => { c.modified = now - c.ago; });
  window.fetch = (what, opts) => {
    const url = new URL(typeof what === "string" ? what : what.url || String(what), location.href);
    if (!url.pathname.includes("/api/")) return house(what, opts);
    if (!url.pathname.endsWith("/api/chat/conversations")) return new Promise(() => {});
    return Promise.resolve(new Response(JSON.stringify(example.list),
      { headers: { "Content-Type": "application/json" } }));
  };
  window.EventSource = function () {
    this.close = () => {};
    setTimeout(() => this.onmessage && this.onmessage({ data: JSON.stringify(example[page]) }), 0);
  };
  applyTermMode("chat");
  chatDisconnect();
  chatReset();
  Object.assign(chatState, { convs: [], convSource: "you", convSources: [], termWindows: [],
                             finding: null, queue: [] });
  switchView("terminal");
  if (page === "conversation") askShow("chat");
  return "shown";
})
"""

_ASK_SESSION = "example-1"
_ASK_LIST = {
    "conversations": [
        {"id": _ASK_SESSION, "title": "Why the hall lamp stayed on", "age": "5 min ago",
         "ago": 300},
        {"id": "example-2", "title": "A calmer light for reading", "age": "2 h ago",
         "ago": 7200},
        {"id": "example-3", "title": "Rename the switches in the garage", "age": "1 d ago",
         "ago": 86400},
        {"id": "example-4", "title": "Which batteries need changing before the winter, "
                                     "and which can wait until spring", "age": "9 d ago",
         "ago": 777600},
    ],
    "sources": [{"id": "you", "label": "Chats", "count": 4},
                {"id": "voice", "label": "Voice", "count": 2, "blurb": "what was asked by voice"}],
    "terminal": [], "more": False,
}
_ASK_EVENTS = [
    {"type": "user", "text": "Why was the hall lamp still on this morning?"},
    {"type": "tool", "id": "t1", "name": "get_history", "summary": "the lamp, last 12 hours",
     "input": '{"hours": 12}'},
    {"type": "tool_result", "id": "t1", "ok": True, "text": "on since 22:14"},
    {"type": "text", "text": (
        "It came on at 22:14 and nothing turned it off.\n\n"
        "- **Hall light at night** turns it on when somebody walks past.\n"
        "- The same automation should turn it off after five minutes, but it waits for the "
        "motion sensor to clear, and the sensor stopped reporting at 22:15.\n\n"
        "| What | When |\n|---|---|\n| Lamp on | 22:14 |\n| Last motion report | 22:15 |\n\n"
        "The sensor's battery is at 4%, so changing it is the fix. I can also make the "
        "automation turn the lamp off after an hour whatever the sensor says.")},
    {"type": "result", "duration_ms": 14200, "turns": 2},
    {"type": "user", "text": "Yes please, do that too."},
    {"type": "text", "text": "Done. The lamp now goes off an hour after it came on, even with no "
                             "word from the sensor. `Undo` in History puts the old one back."},
    {"type": "result", "duration_ms": 8600, "turns": 3},
]


def _ask_example() -> dict:
    """What the page would have been sent: the list, and the frame a chat's
    stream opens with, for a new chat and for a conversation."""
    new = {"type": "snapshot", "session_id": None, "key": "example", "events": [],
           "state": "ready", "info": {}, "context": {}, "sessions": [], "max_sessions": 0}
    return {"list": _ASK_LIST, "new": new, "conversation": {
        **new, "session_id": _ASK_SESSION, "events": _ASK_EVENTS,
        "info": {"model": "sonnet", "model_label": "Claude Sonnet", "api_key_source": "none"},
        "context": {"tokens": 42000, "window": 200000}}}


def _call(js: str, *args) -> str:
    return f"({js.strip()})({', '.join(json.dumps(a) for a in args)})"


def _ask() -> list[tuple[str, str, str]]:
    """The page a phone opens on (the list of chats), and a conversation."""
    return [("ask", "Ask", _call(_ASK_JS, _ask_example(), "new")),
            ("ask-conversation", "Ask › Conversation",
             _call(_ASK_JS, _ask_example(), "conversation"))]


@functools.lru_cache(maxsize=1)
def every() -> tuple[tuple[str, str, str], ...]:
    """Every screen of brAIn's own as ``(slug, label, the script that shows
    it)``: the tabs, then the sections of ⚙."""
    page = _Page()
    page.feed(PAGE.read_text(encoding="utf-8"))
    out: list[tuple[str, str, str]] = []
    for view, name in page.tabs:
        label = _LABELS.get(view, name)
        if view in _NOT_OURS:
            continue
        if view == "terminal":
            out += _ask()
        elif view == "settings":
            out.append(("settings", label, "openSettings()"))
        else:
            out.append((re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-"), label,
                        _call(_TAB_JS, view)))
    there = {sec for sec, _ in page.sections}
    for sec, name in page.sections + [row for row in _ADDED if row[0] not in there]:
        out.append((SECTION_PREFIX + sec, f"Settings › {name}", _call(_SECTION_JS, sec)))
    return tuple(out)


def for_pass(turn: dict | None = None) -> list[tuple[str, str, str]]:
    """The screens one Screens pass takes: every tab, and the
    `SECTIONS_A_PASS` sections of ⚙ whose last picture is the oldest.
    ``turn`` is slug → when it was last taken (`upstream.sections_taken`)."""
    turn = turn or {}
    rows = every()
    sections = [r for r in rows if r[0].startswith(SECTION_PREFIX)]
    due = {r[0] for r in sorted(sections, key=lambda r: float(turn.get(r[0]) or 0))[:SECTIONS_A_PASS]}
    return [r for r in rows if not r[0].startswith(SECTION_PREFIX) or r[0] in due]
