"""brAIn photographs its own panel, redacted, and measures what it shows.

The development loop could report what brAIn SAID (the design stream reads
its words) and what broke (faults), and nothing could see what a screen
LOOKS like on a real house: a control off the edge of a phone, a list
that scrolls sideways, a label the colours make unreadable. Those are the
bugs a person meets first and the ones a fixture house never has, because
a fixture house has eight lights and short names. So this stream drives a
headless Chromium over the panel on loopback, photographs each screen at
a phone's width and a laptop's, measures the layout faults a script can
see, and files one issue per release with the pictures attached. The cloud
half reads the pictures for what a script cannot see: whether it looks
like a modern product.

**What leaves the house is redacted on the page, before the picture is
taken, and a part of the page that cannot be redacted is covered.** Every
string the page renders — text nodes in every frame that can be reached,
the value and placeholder of every field — is collected, sent through
`redact` (one Python function, the same one for every frame), and written
back before the capture. `redact` removes, in this order:

* anything containing a CONFIDENTIAL string read off the house at capture
  time: a calendar entity's event title, description and location, the
  occasions brAIn read off the calendar, and any state or attribute that
  reads as a street address (a phone's geocoded location is one) —
  blanked whole, because a calendar event with one word changed is still
  the event;
* every zone's name but Home's, as whole words where it stands
  (`aliases.standing`): a zone may be called Work, and a sentence with
  that word in it is not about the place;
* credentials: `upstream.scrub`'s rules, a password field's value, and
  anything key-shaped (a long mixed-case-and-digit run, a long hex run);
* addresses: a street address, a postcode beside a state or town, an
  email address, a phone number, a pair of coordinates, and a network
  address (IPv4, IPv6 or MAC, through `upstream.scrub`);
* then the loop's own aliases, so a room or a lamp is called what the
  issue text calls it.

Pixels that are not text cannot be read, so they are covered: every
canvas, video, embedded object and image that is not one of the panel's
own static files, and every frame whose text could not be reached.
Nothing is uploaded from a capture whose redaction did not complete: a
screen that raised is dropped, and a capture where none completed files
nothing.

**It runs only when somebody switches it on**, like every stream, and it
costs no Claude run. It needs Chromium, which ships in the image; a box
without it says so in ⚙ rather than failing quietly.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from textclip import said

from . import aliases as aliases_mod
from . import own_screens, preview, screen_targets
from .preview import FOCUS_ID_RE, NAV_TIMEOUT_S

log = logging.getLogger("brain.devloop.screens")

# Where the panel answers inside the container. Loopback, because this is
# brAIn photographing itself: nothing here reaches past the box.
PANEL_URL = os.environ.get("BRAIN_SCREENS_URL", "http://127.0.0.1:8099/")

# (width, height, touch, colour scheme). A phone in both schemes, because a
# phone is where most people read brAIn and where dark mode is commonest,
# and a laptop with Home Assistant's sidebar open.
VIEWS: list[tuple[int, int, bool, str]] = [
    (390, 844, True, "light"),
    (390, 844, True, "dark"),
    (1200, 800, False, "light"),
]
# A screen taller than this is cut: a ten-thousand-pixel list is not a
# picture anybody reads, and the layout faults are measured whole anyway.
MAX_HEIGHT = 2600
SETTLE_S = 0.8          # quiet on the network for this long = drawn
SETTLE_MAX_S = 9.0
MAX_PROBLEMS_PER_KIND = 6
# A test's look at the page after redaction and before the picture: the
# assertion that nothing confidential is left is made on the real page.
AFTER_REDACT = None

# A file name the panel may serve back for the review preview. Made here,
# checked again where it is read, because the route takes it off a URL.
SHOT_RE = re.compile(r"^[a-z0-9-]{1,60}-\d{3,4}-(?:light|dark)\.png$")
CAPTURE_RE = re.compile(r"^\d{10}$")

BLOCK = "▇"

# One card or section photographed on its own (the chat's screenshot of
# "this card"): named by the id the page keys it with — Morph puts a card's
# id in `data-tile` and a room's in `data-sec`, inside its shadow root. The
# picture is cropped to it wherever it is on the page, so a card far down a
# dashboard is reachable at all (the page capture starts at the top and
# stops at MAX_HEIGHT); this is the ceiling on one element instead.
FOCUS_PRESSES = ("tap", "open")
ELEMENT_MAX_HEIGHT = 6000
FOCUS_MARGIN = 8
# How long a card is given to stop moving before it is photographed.
STILL_STEP_S = 0.25
STILL_TRIES = 10
# Long enough to be a hold on every panel this photographs (Morph's is
# 540 ms), and short enough not to be a second press.
HOLD_S = 0.9


class MissingElement(RuntimeError):
    """The page has nothing with the id asked for — an answer, not a fault."""


class NotShown(MissingElement):
    """A screen this house does not have: what it is about is switched off,
    or not installed (`own_screens.HIDDEN`)."""


class PanelRefused(RuntimeError):
    """An add-on's page refused the token it is read with (one too old to
    allow it): a reason the add-on is not reached, never a picture."""


def parse_focus(screen: str, element: str = "", press: str = "") -> tuple[str, dict | None, str]:
    """``(screen, focus, why)`` from what the chat asked for: a screen name
    that may end in ``#<id>``, an ``element`` id beside it, and a press
    (``tap`` or ``open``) to make first. ``why`` is the sentence for a
    request that cannot be read; ``focus`` is None for the whole screen."""
    screen = str(screen or "").strip()
    wanted = str(element or "").strip()
    if "#" in screen:
        screen, _, after = screen.partition("#")
        screen = screen.strip()
        wanted = wanted or after.strip()
    press = str(press or "").strip().lower()
    if not wanted:
        if press:
            return screen, None, "a press needs a card or section to press (name its id)"
        return screen, None, ""
    if not FOCUS_ID_RE.match(wanted):
        return screen, None, (f"{wanted[:40]!r} is not a card or section id: use the id "
                              "the dashboard gives it (letters, digits, _ - . : @)")
    if press and press not in FOCUS_PRESSES:
        return screen, None, "press must be tap (a press) or open (held, to open it)"
    return screen, {"id": wanted, "press": press}, ""

# ---------------------------------------------------------------------------
# Redaction: one function for every string on every frame
# ---------------------------------------------------------------------------

_STREET_WORDS = (
    "street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|court|ct|"
    "way|place|pl|terrace|ter|close|crescent|cres|highway|hwy|parkway|pkwy|"
    "circle|cir|square|sq|trail|trl|row|grove|gardens|mews|walk|hill")
ADDRESS_RE = re.compile(
    r"\b\d{1,6}[A-Za-z]?(?:[ \t]+[A-Za-z0-9.'-]+){1,5}[ \t]+(?:" + _STREET_WORDS
    + r")\b\.?(?:,?[ \t]+(?:apt|unit|suite|#)\s*[\w-]+)?", re.IGNORECASE)
# A postcode only counts beside something that makes it one: two capital
# letters (a US state) or a UK/Canadian shape that nothing else has.
POSTCODE_RE = re.compile(
    r"\b[A-Z]{2}[ \t]+\d{5}(?:-\d{4})?\b"
    r"|\b[A-Z]{1,2}\d[A-Z\d]?[ \t]*\d[A-Z]{2}\b"
    r"|\b[A-Z]\d[A-Z][ \t]?\d[A-Z]\d\b")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
# Groups of digits split by spaces, dots or dashes, nine digits or more in
# all (`_phone`): a date, a time, a version and a reading all fall short.
PHONE_RE = re.compile(
    r"(?<![\w.])(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?|\d{2,4}[ .-]){1,4}\d{3,4}(?![\w.])")
LATLON_RE = re.compile(r"-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}")
# Key-shaped: what a credential looks like when nothing named it. Mixed
# case AND digits (entity ids are lower-case, so they never match), or a
# long hex run (a device or config entry id is 32, which is also what a
# webhook id looks like, and neither is worth a picture).
_KEYISH_RE = re.compile(r"[A-Za-z0-9_+/=-]{24,}")
_HEX_RE = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_SECRET_LABEL_RE = re.compile(
    r"(?i)\b(password|passcode|passwd|pin|api[ _-]?key|secret|token)\b(\s*[:=]\s*)\S+")


def _blank(match: re.Match) -> str:
    return "".join(c if c.isspace() else BLOCK for c in match.group(0))


def _phone(match: re.Match) -> str:
    if sum(c.isdigit() for c in match.group(0)) >= 9:
        return _blank(match)
    return match.group(0)


def _keyish(match: re.Match) -> str:
    s = match.group(0)
    if (any(c.isupper() for c in s) and any(c.islower() for c in s)
            and any(c.isdigit() for c in s)):
        return BLOCK * min(len(s), 24)
    return s


def _covered(s: str) -> str:
    return "".join(c if c.isspace() else BLOCK for c in s)


class Confidential(NamedTuple):
    """What no picture may show: ``whole`` blanks the string it is in, a
    place's name is taken out of it."""
    whole: list[str] = []
    places: list[str] = []


def redact(text: str, *, confidential: Confidential | None = None,
           aliases=None) -> str:
    """One rendered string as it may appear in a picture that leaves the
    house. Never raises; anything it cannot reason about is blanked."""
    try:
        s = str(text or "")
        if not s.strip():
            return s
        known = confidential or Confidential()
        low = s.casefold()
        for secret in known.whole:
            if secret and secret.casefold() in low:
                return _covered(s)
        # Before anything else rewrites the text round a name.
        for place in known.places:
            spans = aliases_mod.standing(s, place, "zone")
            if not spans and not place.isascii() and place.casefold() in low:
                return _covered(s)  # letters that change length with their case
            for start, end in reversed(spans):
                s = s[:start] + _covered(s[start:end]) + s[end:]
        from .upstream import scrub  # noqa: PLC0415 — upstream imports reports
        out = scrub(s)
        out = _SECRET_LABEL_RE.sub(lambda m: m.group(1) + m.group(2) + BLOCK * 6, out)
        for pattern in (EMAIL_RE, LATLON_RE, ADDRESS_RE, POSTCODE_RE):
            out = pattern.sub(_blank, out)
        out = PHONE_RE.sub(_phone, out)
        out = _HEX_RE.sub(lambda m: BLOCK * 12, out)
        out = _KEYISH_RE.sub(_keyish, out)
        if aliases is not None:
            out = aliases.apply(out)
        return out
    except Exception:  # noqa: BLE001 — a string we could not judge is not sent
        return _covered(str(text or ""))


def confidential_strings(states: list | None, occasions_store: dict | None
                         ) -> Confidential:
    """What the house holds that must never be in a picture, read off the
    house at capture time. Longest first, so a title is matched before a
    word inside it; anything under four characters is too common to blank
    every string that contains it."""
    found: set[str] = set()
    places: set[str] = set()

    def keep(value, into: set[str] = found) -> None:
        if isinstance(value, str):
            v = " ".join(value.split())
            if len(v) >= 4:
                into.add(v[:200])

    for st in states or []:
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        attrs = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
        domain = eid.split(".", 1)[0]
        if domain == "calendar":
            for key in ("message", "description", "location"):
                keep(attrs.get(key))
        elif domain == "zone" and eid != "zone.home":
            keep(attrs.get("friendly_name"), places)
        state = st.get("state")
        if isinstance(state, str) and (eid.endswith("geocoded_location")
                                       or ADDRESS_RE.search(state)):
            keep(state)
        for value in attrs.values():
            if isinstance(value, str) and len(value) <= 200 and ADDRESS_RE.search(value):
                keep(value)
    for occ in (occasions_store or {}).get("occasions") or []:
        if isinstance(occ, dict) and occ.get("kind") != "weather":
            keep(occ.get("text"))
    return Confidential(sorted(found, key=len, reverse=True),
                        sorted(places, key=len, reverse=True))


# ---------------------------------------------------------------------------
# What runs in the page
# ---------------------------------------------------------------------------

# Every element in a frame, open shadow roots included: Lovelace cards and
# Morph draw inside shadow DOM, and a field, a canvas or a word that a
# plain querySelectorAll cannot see is one that is neither redacted,
# covered nor measured. `up` is the parent across a shadow boundary.
_DEEP_JS = r"""
const deepAll = (root) => {
  const out = [];
  const visit = (r) => {
    for (const el of r.querySelectorAll("*")) {
      out.push(el);
      if (el.shadowRoot) visit(el.shadowRoot);
    }
  };
  visit(root);
  return out;
};
const up = (el) => el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
const isPrivate = (el) => {
  for (let e = el; e; e = up(e)) if (e.hasAttribute("data-private")) return true;
  return false;
};
"""

# Collect every rendered string in this frame. Kept on `window` so the
# apply step writes back to exactly the nodes that were read. What the page
# marks `data-private` (a line on somebody's profile, what a child said in a
# game) is not read here at all: it is blanked whole, keeping its shape.
_COLLECT_JS = r"""
(() => {
""" + _DEEP_JS + r"""
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE"]);
  const nodes = [], hidden = [], strings = new Set();
  const walk = (root) => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const p = n.parentElement;
      if (!n.nodeValue.trim() || (p && SKIP.has(p.tagName))) continue;
      if (isPrivate(p)) { hidden.push(n); continue; }
      nodes.push(n); strings.add(n.nodeValue);
    }
    root.querySelectorAll("*").forEach((el) => { if (el.shadowRoot) walk(el.shadowRoot); });
  };
  if (document.body) walk(document.body);
  const fields = document.body ? deepAll(document.body).filter((el) => el.matches("input, textarea")) : [];
  for (const f of fields) {
    if (f.value) strings.add(f.value);
    if (f.placeholder) strings.add(f.placeholder);
  }
  window.__brainShot = { nodes, hidden, fields, shut: new Set(fields.filter(isPrivate)) };
  return [...strings];
})()
"""

# Write the redacted strings back, then cover what is not text. With `sent`
# (the picture leaves the house) what a person typed into a box is dotted
# out whatever it says: no list knows a nickname or a sentence of their own.
_APPLY_JS = r"""
((map, sent) => {
  const s = window.__brainShot;
  if (!s) throw new Error("nothing collected");
  for (const n of s.hidden) n.nodeValue = n.nodeValue.replace(/\S/g, "▇");
  const TYPED = "textarea, input:not([type]), input[type=text], input[type=search], input[type=email], input[type=url], input[type=tel]";
  for (const n of s.nodes) if (Object.prototype.hasOwnProperty.call(map, n.nodeValue)) n.nodeValue = map[n.nodeValue];
  for (const f of s.fields) {
    const shut = s.shut.has(f);
    if (shut) f.placeholder = f.placeholder.replace(/\S/g, "▇");
    else if (f.placeholder && Object.prototype.hasOwnProperty.call(map, f.placeholder)) f.placeholder = map[f.placeholder];
    if (f.type === "password" || shut || (sent && f.matches(TYPED))) { f.value = f.value ? "••••••••" : ""; continue; }
    if (f.value && Object.prototype.hasOwnProperty.call(map, f.value)) f.value = map[f.value];
  }
  const style = document.createElement("style");
  style.textContent = "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}";
  (document.head || document.documentElement).appendChild(style);
  return true;
})
"""

# Cover every pixel that is not text and could not be read: a canvas, a
# video, an embed, an image that is not one of the panel's own files, and a
# frame nobody marked as redacted.
_COVER_JS = r"""
(() => {
""" + _DEEP_JS + r"""
  const own = (img) => {
    const src = img.currentSrc || img.src || "";
    if (!src || src.startsWith("data:") || src.startsWith("blob:")) return false;
    try {
      const u = new URL(src, location.href);
      return u.origin === location.origin && !u.pathname.includes("/api/")
        && /\.(svg|png|ico|webp)$/i.test(u.pathname);
    } catch (e) { return false; }
  };
  const targets = deepAll(document.documentElement).filter((el) => el.matches("canvas, video, object, embed, iframe, frame, img"))
    .filter((el) => (el.tagName === "IFRAME" || el.tagName === "FRAME")
      ? el.dataset.brainRedacted !== "1"
      : el.tagName === "IMG" ? !own(el) : true);
  let n = 0;
  // A second pass covers what is there now, not where it was before.
  document.querySelectorAll("[data-brain-cover]").forEach((el) => el.remove());
  // One layer the size of the page, which cuts off what is past its edge: an
  // image waiting in a row that scrolls sideways is not on the picture, and
  // a cover over where it waits made the page as wide as the whole row. On
  // the root element, so a body with a margin of its own moves nothing.
  const root = document.documentElement;
  const layer = document.createElement("div");
  layer.setAttribute("data-brain-cover", "1");
  Object.assign(layer.style, { position: "absolute", left: "0", top: "0",
    width: root.scrollWidth + "px", height: root.scrollHeight + "px",
    zIndex: 2147483647, pointerEvents: "none", overflow: "hidden" });
  root.appendChild(layer);
  for (const el of targets) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const box = document.createElement("div");
    box.setAttribute("data-brain-cover", "1");
    // The words only when the box can hold them: over a 32px avatar they
    // spilled out and drew "not captured" across the name beside it. The
    // words say whose choice it is: "not captured" alone read as the page's
    // own state (eight camera tiles filed as a wall of broken pictures).
    box.textContent = r.width >= 150 && r.height >= 20 ? "kept out of the preview"
      : r.width >= 96 && r.height >= 20 ? "not in preview" : "";
    Object.assign(box.style, {
      position: "absolute", left: (r.left + scrollX) + "px", top: (r.top + scrollY) + "px",
      width: r.width + "px", height: r.height + "px",
      background: "repeating-linear-gradient(45deg,#8a8f98,#8a8f98 8px,#9aa0a8 8px,#9aa0a8 16px)",
      color: "#fff", font: "12px system-ui", display: "flex", alignItems: "center",
      justifyContent: "center", pointerEvents: "none", overflow: "hidden", boxSizing: "border-box" });
    layer.appendChild(box);
    n++;
  }
  return n;
})()
"""

# Find a card or section by its id through every open shadow root, scroll
# it into view and say where it is now (viewport coordinates). A card's own
# tile wins over anything else carrying the same id. With `still` the
# element is only measured, never scrolled, so a caller can wait for a page's
# own scrolling (Morph glides to an opened card) to stop before it looks.
# `cover` is how far down the top of the window the page keeps for a bar of
# its own (a sticky room line): the element is scrolled to just under it,
# because scrolled to the window's very top an opened card's title and first
# row sit behind that bar and the picture starts partway down the card.
_FOCUS_JS = r"""
((id, still) => {
  const sels = [`.tile[data-tile="${CSS.escape(id)}"]`, `[data-tile="${CSS.escape(id)}"]`,
                `section[data-sec="${CSS.escape(id)}"]`, `[data-sec="${CSS.escape(id)}"]`,
                `[data-card="${CSS.escape(id)}"]`, `#${CSS.escape(id)}`];
  const find = (root, sel) => {
    const hit = root.querySelector(sel);
    if (hit) return hit;
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) { const deep = find(el.shadowRoot, sel); if (deep) return deep; }
    }
    return null;
  };
  let el = null;
  for (const sel of sels) { el = find(document, sel); if (el) break; }
  if (!el) return null;
  const covers = (root, out) => {
    for (const e of root.querySelectorAll("*")) {
      const pos = getComputedStyle(e).position;
      if ((pos === "sticky" || pos === "fixed") && !e.contains(el) && !el.contains(e)) {
        const b = e.getBoundingClientRect();
        if (b.width >= innerWidth * 0.4 && b.height <= innerHeight * 0.5 && b.top <= 2 && b.bottom > 0) out.push(b.bottom);
      }
      if (e.shadowRoot) covers(e.shadowRoot, out);
    }
    return out;
  };
  const bar = () => Math.ceil(Math.max(0, ...covers(document, [])));
  let cover = bar();
  if (!still) {
    // A sticky bar only sticks once the page has scrolled, so the first
    // scroll finds none and lays the element under the bar it then makes:
    // scroll, look for the bar again, and scroll once more under it.
    for (let i = 0; i < 3; i++) {
      el.style.scrollMarginTop = cover + "px";
      el.scrollIntoView({ block: "start", inline: "nearest" });
      el.style.scrollMarginTop = "";
      const now = bar();
      if (now === cover) break;
      cover = now;
    }
  }
  const r = el.getBoundingClientRect();
  return { x: r.left, y: r.top, w: r.width, h: r.height, cover: cover };
})
"""

# A guarded page may open no WebSocket: the constructor refuses, the way a
# network that is down refuses, and the attempt is counted for the report.
_NO_SOCKETS_JS = r"""
(() => {
  const refuse = function () {
    (window.__brainHeldSockets = window.__brainHeldSockets || []).push(String(arguments[0] || ""));
    throw new DOMException("brAIn's screenshots open no WebSocket", "SecurityError");
  };
  refuse.CONNECTING = 0; refuse.OPEN = 1; refuse.CLOSING = 2; refuse.CLOSED = 3;
  try { Object.defineProperty(window, "WebSocket", { value: refuse, configurable: false, writable: false }); }
  catch (e) { window.WebSocket = refuse; }
})();
"""

# Home Assistant's own frontend lives on its WebSocket, so a page of it
# cannot be photographed with the socket refused. Its writes all go over
# that socket too, so instead of refusing the socket, every message the page
# SENDS is read first and one that changes anything is dropped before it
# leaves: a service call, a script, an event, a save, a create, an update,
# a delete, a reload. The page waits for an answer that never comes, which
# is a truer picture than a light that switched. Counted for the report.
_HA_SOCKET_GUARD_JS = r"""
(() => {
  const WRITE = /^(call_service|execute_script|fire_event|conversation\/process|assist_pipeline\/run|validate_config)$|\/(create|update|delete|remove|save|set|reload|enable|disable|install|uninstall|restart|start|stop|apply|run|press|clear|move|rename|reorder|import|upload|ignore|dismiss|subscribe_trigger|turn_on|turn_off|toggle)([_/]|$)/;
  const send = WebSocket.prototype.send;
  const held = (window.__brainHeldSockets = window.__brainHeldSockets || []);
  Object.defineProperty(WebSocket.prototype, "send", { configurable: false, writable: false, value: function (data) {
    try {
      const msg = typeof data === "string" ? JSON.parse(data) : null;
      const kind = msg && typeof msg.type === "string" ? msg.type : "";
      if (kind && WRITE.test(kind)) { held.push("message " + kind); return; }
    } catch (e) { /* not JSON: HA sends none, but it is passed on */ }
    return send.call(this, data);
  } });
})();
"""

# The layout faults a script can see, measured in the main frame.
_AUDIT_JS = r"""
((coarse, width) => {
""" + _DEEP_JS + r"""
  // The window's width as set, not innerWidth: a phone's browser zooms a
  // page that is too wide out to fit, and innerWidth then says it fits.
  const W = width || innerWidth, out = [];
  const desc = (el) => {
    // "button#id (btn tiny)", never "button.btn": `button.x` is an entity
    // id's shape, and the issue's aliases would rename it.
    let d = el.tagName.toLowerCase();
    if (el.id) d += "#" + el.id;
    const cls = [...el.classList].slice(0, 2);
    if (cls.length) d += " (" + cls.join(" ") + ")";
    return d;
  };
  const own = (el) => [...el.childNodes].filter((n) => n.nodeType === 3)
    .map((n) => n.nodeValue).join(" ").replace(/\s+/g, " ").trim();
  const label = (el) => (isPrivate(el) ? "" : own(el) || el.getAttribute("aria-label") || el.innerText || "")
    .replace(/\s+/g, " ").trim().slice(0, 60);
  const shown = (el) => {
    if (el.closest("[data-brain-cover]")) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    // What is inside a closed <details>, or under a hidden or faded-out
    // ancestor, still answers a box of its own size: six Restore buttons
    // folded under one day were measured on top of each other. The
    // browser's own answer to "is this drawn" asks the ancestors too.
    if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true }))
      return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== "hidden" && cs.display !== "none" && +cs.opacity > 0.05;
  };
  const scrollerX = (el) => {
    for (let p = up(el); p && p !== document.body; p = up(p)) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === "auto" || ox === "scroll" || ox === "hidden" || ox === "clip") return true;
    }
    return false;
  };
  const add = (kind, el, detail) => out.push({ kind, el: desc(el), text: label(el), detail });
  const doc = document.scrollingElement || document.documentElement;
  if (doc.scrollWidth > W + 1)
    out.push({ kind: "page_scrolls_sideways", el: "html", text: "",
               detail: `the page is ${doc.scrollWidth}px wide in a ${W}px window` });
  const all = deepAll(document.body).filter(shown);
  const offscreen = all.filter((el) => {
    const r = el.getBoundingClientRect();
    return (r.right > W + 1 || r.left < -1) && getComputedStyle(el).position !== "fixed"
      && !scrollerX(el);
  });
  for (const el of offscreen) {
    if (offscreen.includes(up(el))) continue;
    const r = el.getBoundingClientRect();
    add("off_the_edge", el, `spans ${Math.round(r.left)}–${Math.round(r.right)}px in a ${W}px window`);
  }
  const CONTROL = "button, a[href], [role=button], [role=tab], select, summary, input:not([type=hidden]), textarea";
  const controls = all.filter((el) => el.matches(CONTROL));
  const least = (r) => Math.min(r.width, r.height);
  const tick = (el) => el.matches("input[type=checkbox], input[type=radio]");
  // `up`, by where it is drawn: what a slot holds is inside the slot.
  const around = (el) => el.assignedSlot || up(el);
  // Whether a finger at this point presses `el`: on it, on anything of its
  // own (a child, a ::after), or on a tick's label.
  const presses = (el, x, y) => {
    let hit = null;
    for (let root = document, n; root && (n = root.elementFromPoint(x, y)) && n !== hit; root = n.shadowRoot) hit = n;
    for (let p = hit; p; p = around(p)) {
      if (p === el || (tick(el) && p.matches("label") && p.control === el)) return true;
      if (p.matches(CONTROL)) return false;
    }
    return false;
  };
  // How big `el` is to a finger: out from the middle of `part` (itself, or a
  // label of its own) until a point presses something else, so a larger area
  // worn around it counts and what is drawn over it does not. A point is only
  // answered for inside the window, so it is scrolled there and back.
  const pressArea = (el, part) => {
    const was = [];
    for (let p = around(part); p; p = around(p)) was.push([p, p.scrollLeft, p.scrollTop]);
    part.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
    const r = part.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const far = Math.max(r.width, r.height) / 2 + 44;
    // Chromium answers for the whole pixel right of and below the point it is
    // given, so going left or up the pixel before it is asked about.
    const out = (dx, dy) => {
      for (let d = 0; d < far; d += 0.25) {
        const px = x + dx * d, py = y + dy * d;
        if (px < 0 || py < 0 || !presses(el, Math.max(0, px - (dx < 0)), Math.max(0, py - (dy < 0)))) return d;
      }
      return far;
    };
    const area = { width: Math.floor(out(1, 0) + out(-1, 0)), height: Math.floor(out(0, 1) + out(0, -1)) };
    for (const [p, left, top] of was) p.scrollTo({ left, top, behavior: "instant" });
    return area;
  };
  if (coarse) {
    for (const el of controls) {
      if (el.matches("p a, li a, .md a")) continue;
      const box = (tick(el) && el.closest("label") || el).getBoundingClientRect();
      if (least(box) >= 40) continue;
      const area = [el, ...(tick(el) ? el.labels : [])].map((part) => pressArea(el, part))
        .reduce((a, b) => (least(b) > least(a) ? b : a));
      if (least(area) >= 40) continue;
      const said = least(area) ? area : box;
      add("small_target", el, `${Math.round(said.width)}×${Math.round(said.height)}px, under the 40px a finger needs`);
    }
    for (const el of all.filter((e) => e.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=hidden]), textarea, select"))) {
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 16) add("zooms_on_focus", el, `${fs}px text: iOS zooms the page in on focus below 16px`);
    }
  }
  for (const el of all) {
    const cs = getComputedStyle(el);
    if (!own(el)) continue;
    if ((cs.overflowX === "hidden" || cs.overflowX === "clip") && cs.textOverflow !== "ellipsis"
        && el.scrollWidth > el.clientWidth + 2)
      add("text_cut_off", el, `${el.scrollWidth - el.clientWidth}px of text hidden with no ellipsis`);
  }
  // A bar pinned to the window sits over whatever scrolls under it; that
  // is what it is for, and not two controls fighting for one spot.
  const pinned = (el) => {
    for (let p = el; p && p !== document.body; p = up(p)) {
      const pos = getComputedStyle(p).position;
      if (pos === "fixed" || pos === "sticky") return true;
    }
    return false;
  };
  // The part of a control that is drawn: its box cut by every ancestor that
  // clips (a scrolling list, an overflow: hidden card). A row scrolled past
  // the bottom of a list still answers its full box, which lies under the
  // message box below the list (#1256), though not a pixel of it is shown
  // there.
  const drawn = (el) => {
    const r = el.getBoundingClientRect();
    let l = r.left, t = r.top, rt = r.right, b = r.bottom;
    for (let p = up(el); p && p !== document.body && p !== document.documentElement; p = up(p)) {
      const cs = getComputedStyle(p);
      const clipX = cs.overflowX !== "visible", clipY = cs.overflowY !== "visible";
      if (!clipX && !clipY) continue;
      const pr = p.getBoundingClientRect();
      if (clipX) { l = Math.max(l, pr.left); rt = Math.min(rt, pr.right); }
      if (clipY) { t = Math.max(t, pr.top); b = Math.min(b, pr.bottom); }
    }
    return { left: l, top: t, right: rt, bottom: b,
             width: Math.max(0, rt - l), height: Math.max(0, b - t) };
  };
  for (let i = 0; i < controls.length; i++) {
    if (pinned(controls[i])) continue;
    const a = drawn(controls[i]);
    if (!a.width || !a.height) continue;
    for (let j = i + 1; j < controls.length; j++) {
      if (controls[i].contains(controls[j]) || controls[j].contains(controls[i])
          || pinned(controls[j])) continue;
      const b = drawn(controls[j]);
      const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      const small = Math.min(a.width * a.height, b.width * b.height);
      if (ix > 0 && iy > 0 && small > 0 && ix * iy > 0.25 * small)
        add("controls_overlap", controls[i], `overlaps ${desc(controls[j])} “${label(controls[j])}”`);
    }
  }
  // Any CSS colour as [r, g, b, alpha 0–1], painted on a 1px canvas. A
  // computed colour is not always rgb(): Chromium answers a color-mix() as
  // oklab(0.85 0.02 0.09), and reading those numbers as 0–255 took every
  // mixed label to near black (1.52:1 on Morph's medium background).
  const cv = document.createElement("canvas");
  cv.width = cv.height = 1;
  const cx = cv.getContext("2d", { willReadFrequently: true });
  const rgb = (c) => {
    if (!c) return null;
    if (cx) {
      try {
        cx.clearRect(0, 0, 1, 1);
        cx.fillStyle = "rgba(0, 0, 0, 0)";
        cx.fillStyle = c;
        cx.fillRect(0, 0, 1, 1);
        const d = cx.getImageData(0, 0, 1, 1).data;
        return [d[0], d[1], d[2], d[3] / 255];
      } catch (e) { /* the plain reading below */ }
    }
    const m = /^rgba?\(/.test(c) && c.match(/[\d.]+/g);
    return m ? m.map(Number) : null;
  };
  // Two separate buttons with next to no space between them: a row that
  // wrapped with a gap for its columns and none for its rows. Only buttons
  // drawn as a box of their own count, and only where they are two
  // controls: the parts of one (a segmented control, tabs, a stepper, a
  // button with its menu) are meant to meet. A calendar's day number and
  // the dot under it are marks, however they are made: smaller than a
  // button, and `small_target` has their size.
  const TOUCH = 4, MARK = 26;
  const side = (cs, s) => parseFloat(cs[`border${s}Width`]) > 0
    && cs[`border${s}Style`] !== "none" && (rgb(cs[`border${s}Color`]) || [0, 0, 0, 1])[3] > 0.1;
  const filled = (el) => {
    const c = rgb(getComputedStyle(el).backgroundColor);
    if (!c || c[3] < 0.05) return getComputedStyle(el).backgroundImage !== "none";
    for (let p = up(el); p && c[3] > 0.95; p = up(p)) {
      const b = rgb(getComputedStyle(p).backgroundColor);
      if (b && b[3] > 0.95) return b.slice(0, 3).some((v, i) => Math.abs(v - c[i]) > 3);
    }
    return true;
  };
  const boxed = (el) => {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return Math.min(r.width, r.height) >= MARK
      && (["Top", "Right", "Bottom", "Left"].every((s) => side(cs, s)) || filled(el));
  };
  const buttons = controls.filter((el) => el.matches(
    "button, a[href], [role=button], summary, input[type=button], input[type=submit]") && boxed(el));
  // Whether the buttons of a group stand apart in their row. Then they are
  // separate, whatever the group is called, and a second row that touches
  // the first is one that wrapped.
  const apart = (group) => {
    const rs = buttons.filter((el) => group.contains(el)).map((el) => el.getBoundingClientRect())
      .sort((m, n) => m.left - n.left);
    return rs.some((m, i) => {
      const next = rs.slice(i + 1).find((n) => n.left >= m.right - 1
        && Math.min(m.bottom, n.bottom) - Math.max(m.top, n.top) > 0.5 * m.height);
      return next && next.left - m.right >= TOUCH;
    });
  };
  const GROUP = "[role=group], [role=radiogroup], [role=tablist], [role=listbox], [role=menu], "
    + "[role=menubar], [role=grid], [role=tree], [role=spinbutton]";
  const PART = "[role=tab], [role=radio], [role=option], [role=menuitem], [role=gridcell]";
  // Whether `f` and the button after it, beside it (`x`) or under it, are
  // parts of one control. Said by a role, by an ancestor that draws one box
  // closely around them, or by corners that are square where they meet and
  // round where they do not.
  const oneControl = (f, s, x) => {
    let p = up(f);
    while (p && !p.contains(s)) p = up(p);
    if (!p) return false;
    if (p.matches(GROUP) || (f.matches(PART) && s.matches(PART))) return x || !apart(p);
    const across = (el) => { const r = el.getBoundingClientRect(); return x ? r.height : r.width; };
    const least = Math.min(across(f), across(s));
    // Side by side, the box is also filled by its buttons: a header with two
    // of them at its end is a bar, not a control.
    const hugged = (el) => {
      if (!x) return true;
      const rs = buttons.filter((b) => el.contains(b)).map((b) => b.getBoundingClientRect());
      return Math.max(...rs.map((r) => r.right)) - Math.min(...rs.map((r) => r.left))
        >= 0.7 * el.getBoundingClientRect().width;
    };
    for (; p && p !== document.body && least >= 0.7 * across(p) && hugged(p); p = up(p)) {
      const cs = getComputedStyle(p);
      if (filled(p) || (side(cs, "Top") && side(cs, "Bottom"))) return true;
    }
    const round = (el, ...corners) => corners.map((c) =>
      parseFloat(getComputedStyle(el)[`border${c}Radius`]) || 0);
    const [near, far] = x ? [["TopRight", "BottomRight"], ["TopLeft", "BottomLeft"]]
      : [["BottomLeft", "BottomRight"], ["TopLeft", "TopRight"]];
    return Math.max(...round(f, ...near), ...round(s, ...far)) < 2
      && Math.max(...round(f, ...far), ...round(s, ...near)) >= 2;
  };
  const pin = (el) => {
    for (let p = el; p && p !== document.body; p = up(p))
      if (/fixed|sticky/.test(getComputedStyle(p).position)) return p;
    return null;
  };
  // The box a person sees: a see-through border a button wears to be a
  // bigger target, with its fill kept inside it, is space and not button.
  const painted = (el) => {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    const inset = (s) => side(cs, s) || cs.backgroundClip === "border-box" ? 0
      : parseFloat(cs[`border${s}Width`]) + (cs.backgroundClip === "content-box"
        ? parseFloat(cs[`padding${s}`]) : 0);
    return { left: r.left + inset("Left"), top: r.top + inset("Top"),
             right: r.right - inset("Right"), bottom: r.bottom - inset("Bottom") };
  };
  const faces = buttons.map((el) => {
    const r = painted(el), c = drawn(el);
    const d = { left: Math.max(r.left, c.left), top: Math.max(r.top, c.top),
                right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom) };
    return { el, r, d, pin: pin(el) };
  });
  // The gap between the facing edges, where both edges are really drawn:
  // one cut off by its scrolling list only looks as if it met the next.
  const whole = (n, s) => Math.abs(n.r[s] - n.d[s]) < 0.5;
  for (let i = 0; i < faces.length; i++) {
    for (let j = i + 1; j < faces.length; j++) {
      const a = faces[i], b = faces[j];
      if (a.pin !== b.pin || a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const ix = Math.min(a.d.right, b.d.right) - Math.max(a.d.left, b.d.left);
      const iy = Math.min(a.d.bottom, b.d.bottom) - Math.max(a.d.top, b.d.top);
      const x = iy > ix;
      const gap = -(x ? ix : iy), along = x ? iy : ix;
      const least = x ? Math.min(a.d.bottom - a.d.top, b.d.bottom - b.d.top)
        : Math.min(a.d.right - a.d.left, b.d.right - b.d.left);
      // Half a pixel is rounding: a 4px gap can measure 3.9.
      if (gap < -1 || gap > TOUCH - 0.5 || along < 0.3 * least || along <= 0) continue;
      const [f, s] = (x ? a.d.left < b.d.left : a.d.top < b.d.top) ? [a, b] : [b, a];
      if (!whole(f, x ? "right" : "bottom") || !whole(s, x ? "left" : "top")) continue;
      if (oneControl(f.el, s.el, x)) continue;
      add("controls_touch", f.el, `${Math.max(0, Math.round(gap))}px `
        + `${x ? "beside" : "above"} ${desc(s.el)} “${label(s.el)}”`);
    }
  }
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = (el) => {
    for (let p = el; p; p = up(p)) {
      const c = rgb(getComputedStyle(p).backgroundColor);
      if (c && (c.length < 4 || c[3] > 0.5)) return c;
    }
    return matchMedia("(prefers-color-scheme: dark)").matches ? [0, 0, 0] : [255, 255, 255];
  };
  for (const el of all) {
    // WCAG exempts a control that is switched off.
    if (!own(el) || el.closest(":disabled, [aria-disabled=true]")) continue;
    const cs = getComputedStyle(el);
    const fg = rgb(cs.color);
    if (!fg || (fg.length > 3 && fg[3] < 0.5)) continue;
    const L1 = lum(fg), L2 = lum(bgOf(el));
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const big = parseFloat(cs.fontSize) >= 24 || (parseFloat(cs.fontSize) >= 18.66 && +cs.fontWeight >= 700);
    if (ratio < (big ? 3 : 4.5))
      add("low_contrast", el, `contrast ${ratio.toFixed(2)}:1, under ${big ? 3 : 4.5}:1`);
  }
  return { problems: out, height: Math.min(doc.scrollHeight, 20000) };
})
"""


# ---------------------------------------------------------------------------
# The browser
# ---------------------------------------------------------------------------

def find_browser() -> str:
    """The Chromium on this box, or "" when there is none."""
    explicit = os.environ.get("BRAIN_CHROMIUM", "")
    if explicit and os.access(explicit, os.X_OK):
        return explicit
    for name in ("chromium-browser", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    for path in ("/usr/lib/chromium/chromium", "/usr/bin/chromium-browser"):
        if os.access(path, os.X_OK):
            return path
    return ""


def _path_of(url: str) -> str:
    """A URL's path, never its query or host: what the report may say
    about a request the guard held back."""
    from urllib.parse import urlsplit  # noqa: PLC0415
    try:
        return urlsplit(str(url or "")).path[:100] or "/"
    except ValueError:
        return "?"


def _origin_of(url: str) -> str:
    """A URL's scheme, host and port, or "" when it has none."""
    from urllib.parse import urlsplit  # noqa: PLC0415
    try:
        parts = urlsplit(str(url or ""))
        return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else ""
    except ValueError:
        return ""


def request_allowed(method: str, url: str, post_data, reads) -> bool:
    """Whether the write guard lets a request through.

    A GET, a HEAD and an OPTIONS go; anything else goes only when its path
    matches one of ``reads`` — ``{"path": regex}``, optionally with
    ``"field"``/``"equals"``: the JSON body's field must hold exactly that
    value (BRUH Garden's one data route carries reads and writes alike). A
    body that is not JSON, or not there, does not satisfy a field."""
    verb = str(method or "").upper()
    if verb in ("GET", "HEAD", "OPTIONS"):
        return True
    path = _path_of(url)
    for rule in reads or []:
        if not isinstance(rule, dict) or not re.search(str(rule.get("path") or "$^"), path):
            continue
        field = rule.get("field")
        if not field:
            return True
        try:
            body = json.loads(post_data) if isinstance(post_data, str) else None
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get(field) == rule.get("equals"):
            return True
    return False


class CDP:
    """The few DevTools calls this needs, over one WebSocket."""

    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.inflight: set[str] = set()
        self.answers_left: dict[str, float] = {}
        self.last_net = time.monotonic()
        # The write guard, per tab: the reads it lets through, and what it
        # held back. A tab with no entry is not guarded.
        self.guards: dict[str, list] = {}
        self.held: dict[str, list[str]] = {}
        # Per tab, (origin, Authorization) for a panel read with its token
        # (BRUH Browser's): added only to requests to that origin.
        self.auth: dict[str, tuple[str, str]] = {}
        # Per such tab, the status its page's own document was answered
        # with: a panel that refuses the token is said, not photographed.
        self.doc_status: dict[str, int] = {}
        self._tasks: set[asyncio.Task] = set()
        self.reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        import aiohttp  # noqa: PLC0415
        async for msg in self.ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            if "id" in data:
                fut = self.pending.pop(data["id"], None)
                if fut and not fut.done():
                    fut.set_result(data)
                continue
            method = data.get("method", "")
            params = data.get("params") or {}
            if method == "Fetch.requestPaused":
                # Answered off the reader: the answer is itself a call
                # whose reply this loop has to read.
                task = asyncio.create_task(self._paused(params, data.get("sessionId")))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
                continue
            if method == "Network.requestWillBeSent":
                self.inflight.add(params.get("requestId", ""))
                self.last_net = time.monotonic()
            elif method in ("Network.loadingFinished", "Network.loadingFailed"):
                self.inflight.discard(params.get("requestId", ""))
                self.last_net = time.monotonic()
            elif method == "Network.responseReceived":
                sid = data.get("sessionId") or ""
                if (sid in self.auth and sid not in self.doc_status
                        and params.get("type") == "Document"):
                    self.doc_status[sid] = int((params.get("response") or {}).get("status") or 0)
                # A stream never finishes; once it answers it is not "loading".
                if "event-stream" in str((params.get("response") or {}).get("mimeType")):
                    self.inflight.discard(params.get("requestId", ""))
        for fut in self.pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("the browser went away"))

    async def _paused(self, params: dict, session: str | None) -> None:
        """A request the write guard stopped: let a read through, fail
        anything else. Never raises — a tab that is closing is fine."""
        req = params.get("request") or {}
        rid = params.get("requestId", "")
        reads = self.guards.get(session or "")
        try:
            if reads is None or request_allowed(req.get("method", ""), req.get("url", ""),
                                                req.get("postData"), reads):
                answer = {"requestId": rid}
                auth = self.auth.get(session or "")
                if auth and _origin_of(req.get("url", "")) == auth[0]:
                    answer["headers"] = [
                        {"name": k, "value": str(v)}
                        for k, v in (req.get("headers") or {}).items()
                        if str(k).lower() != "authorization"
                    ] + [{"name": "Authorization", "value": auth[1]}]
                await self.call("Fetch.continueRequest", answer, session)
                return
            self.held.setdefault(session or "", []).append(
                f"{req.get('method', '?')} {_path_of(req.get('url', ''))}"[:120])
            await self.call("Fetch.failRequest", {"requestId": rid,
                                                  "errorReason": "BlockedByClient"}, session)
        except Exception:  # noqa: BLE001 — the tab went away mid-answer
            pass

    async def call(self, method: str, params: dict | None = None,
                   session: str | None = None, timeout: float = 20) -> dict:
        self.next_id += 1
        mid = self.next_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[mid] = fut
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        await self.ws.send_str(json.dumps(msg))
        data = await asyncio.wait_for(fut, timeout)
        if "error" in data:
            raise RuntimeError(f"{method}: {data['error'].get('message')}")
        return data.get("result") or {}

    async def settle(self) -> None:
        """Wait until the page has stopped fetching, within reason."""
        start = time.monotonic()
        while time.monotonic() - start < SETTLE_MAX_S:
            quiet = time.monotonic() - self.last_net
            if quiet >= SETTLE_S and (not self.inflight or quiet >= 4):
                return
            await asyncio.sleep(0.15)


async def _launch(binary: str, profile: str):
    args = [
        binary, "--headless=new", "--no-sandbox", "--disable-gpu",
        "--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check",
        "--disable-extensions", "--disable-background-networking",
        "--disable-breakpad", "--disable-crash-reporter", "--mute-audio",
        "--hide-scrollbars", "--force-device-scale-factor=1",
        # The panel's chart frames are sandboxed srcdoc pages. Kept in the
        # page's own process they can be reached to redact; split off they
        # cannot, and would be covered instead. Only loopback is loaded.
        "--disable-site-isolation-trials",
        "--disable-features=IsolateSandboxedIframes,site-per-process,Translate",
        "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank",
    ]
    # Its own session, so the browser and every helper it starts are one
    # process group the panel can end together (report #355: a browser
    # left running costs CPU for as long as the add-on runs).
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True)
    port_file = Path(profile) / "DevToolsActivePort"
    try:
        for _ in range(150):
            if port_file.exists():
                lines = port_file.read_text().splitlines()
                if lines and lines[0].isdigit():
                    return proc, int(lines[0]), lines[1] if len(lines) > 1 else ""
            if proc.returncode is not None:
                break
            await asyncio.sleep(0.1)
    except BaseException:
        # Cancelled, or the port file could not be read: the caller never
        # learns about this process, so it is ended here.
        _kill_group(proc)
        raise
    _kill_group(proc)
    raise RuntimeError("Chromium did not start")


def _kill_group(proc) -> None:
    """SIGKILL the browser's whole process group, synchronously (it may be
    called while a task is being cancelled). Never raises."""
    import signal  # noqa: PLC0415
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except (ProcessLookupError, OSError):
            pass  # already gone: there is nothing left to end


async def _stop(proc) -> None:
    """Wait for the browser to exit, and kill its group if it will not. A
    cancellation during the wait still kills it before propagating."""
    try:
        try:
            await asyncio.wait_for(proc.wait(), 5)
            _kill_group(proc)  # helpers that outlived the browser
            return
        except asyncio.TimeoutError:
            _kill_group(proc)
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except asyncio.TimeoutError:
            log.warning("devloop screens: Chromium did not exit after it was killed")
    except BaseException:
        _kill_group(proc)
        raise


def _redacted(strings: list, confidential: Confidential, aliases) -> dict[str, str]:
    """What each of a frame's ``strings`` becomes, where that is another."""
    out = {s: redact(s, confidential=confidential, aliases=aliases)
           for s in strings if isinstance(s, str)}
    return {s: r for s, r in out.items() if r != s}


async def _redact_frame(cdp: CDP, session: str, frame_id: str, context: int | None,
                        confidential: Confidential, aliases) -> None:
    params = {"expression": _COLLECT_JS, "returnByValue": True}
    if context is not None:
        params["contextId"] = context
    res = await cdp.call("Runtime.evaluate", params, session)
    if res.get("exceptionDetails"):
        raise RuntimeError("could not read the frame's text")
    strings = (res.get("result") or {}).get("value") or []
    # Off the event loop, which is the one that serves the panel.
    mapping = await asyncio.to_thread(_redacted, strings, confidential, aliases)
    sent = json.dumps(aliases is not None)
    params = {"expression": f"({_APPLY_JS})({json.dumps(mapping)}, {sent})",
              "returnByValue": True}
    if context is not None:
        params["contextId"] = context
    res = await cdp.call("Runtime.evaluate", params, session)
    if res.get("exceptionDetails") or (res.get("result") or {}).get("value") is not True:
        raise RuntimeError("could not write the frame's text back")


def _frames(tree: dict) -> list[dict]:
    out = []
    for child in tree.get("childFrames") or []:
        out.append(child["frame"])
        out += _frames(child)
    return out


async def _redact_page(cdp: CDP, session: str, confidential: Confidential, aliases) -> None:
    """Every frame's text redacted, then everything else covered. Raises if
    the MAIN frame could not be redacted: that screen is then not kept."""
    await _redact_frame(cdp, session, "", None, confidential, aliases)
    tree = (await cdp.call("Page.getFrameTree", {}, session)).get("frameTree") or {}
    await cdp.call("DOM.getDocument", {"depth": 0}, session)
    frames = _frames(tree)
    worlds: list[int] = []
    for frame in frames:
        try:
            world = await cdp.call("Page.createIsolatedWorld",
                                   {"frameId": frame["id"], "worldName": "brain-shot",
                                    "grantUniveralAccess": False}, session)
            ctx = int(world["executionContextId"])
            await _redact_frame(cdp, session, frame["id"], ctx, confidential, aliases)
            owner = await cdp.call("DOM.getFrameOwner", {"frameId": frame["id"]}, session)
            obj = await cdp.call("DOM.resolveNode",
                                 {"backendNodeId": owner["backendNodeId"]}, session)
            await cdp.call("Runtime.callFunctionOn", {
                "objectId": obj["object"]["objectId"],
                "functionDeclaration": "function(){this.dataset.brainRedacted='1'}"},
                session)
            worlds.append(ctx)
        except Exception as exc:  # noqa: BLE001 — an unreachable frame is covered
            log.info("devloop screens: a frame was covered, not redacted: %s", exc)
    for ctx in worlds:
        try:
            await cdp.call("Runtime.evaluate", {"expression": _COVER_JS,
                                                "contextId": ctx}, session)
        except Exception:  # noqa: BLE001 — its owner is marked; cover it whole
            pass
    res = await cdp.call("Runtime.evaluate", {"expression": _COVER_JS,
                                              "returnByValue": True}, session)
    if res.get("exceptionDetails"):
        raise RuntimeError("could not cover the page's images")


def own_target(url: str = PANEL_URL, screens=None) -> dict:
    """brAIn's own panel as a capture target. Not guarded: it is brAIn's
    own page on loopback, and the screens (all of them unless ``screens``)
    are opened by its own functions."""
    return {"key": "brain", "product": "brAIn", "url": url, "guard": False,
            "reads": [], "screens": [
                {"slug": slug, "label": label, "url": url, "script": script}
                for slug, label, script in (screens or own_screens.every())]}


# brAIn's page as the phone's sidebar shows it: framed by the shell
# (`harness.shell_page`), under a phone's top safe area, in the Home
# Assistant app's full screen or not, and after a scroll or a focus — the
# header and scroll faults a picture of the page alone could never show.
SHELL_INSET_MAX = 80
SHELL_AFTER = ("", "scroll", "focus")
# The screen's script, run in the shell's frame once brAIn's page is there.
_SHELL_RUN_JS = r"""
(async (script) => {
  const until = Date.now() + 15000;
  let w = null;
  while (Date.now() < until) {
    const sh = document.querySelector('brain-shell');
    const f = sh && sh.shadowRoot && sh.shadowRoot.querySelector('iframe');
    w = f && f.getAttribute('src') ? f.contentWindow : null;
    if (w && typeof w.switchView === 'function' && w.document.readyState === 'complete') break;
    await new Promise((r) => setTimeout(r, 100));
  }
  if (!w || typeof w.switchView !== 'function') throw new Error("brAIn's page did not open in the shell");
  await new Promise((r) => setTimeout(r, 400));
  return script ? await w.eval(script) : true;
})
"""
# A scroll of the page, or the first box on it focused, as a person would.
_AFTER_JS = r"""
(async (after) => {
  const sh = document.querySelector('brain-shell');
  const f = sh && sh.shadowRoot && sh.shadowRoot.querySelector('iframe');
  const w = (f && f.contentWindow) || window;
  const d = w.document;
  if (after === 'scroll') {
    for (let y = 0; y <= 600; y += 60) { w.scrollTo(0, y); await new Promise((r) => setTimeout(r, 40)); }
  } else if (after === 'focus') {
    // Where a person would type: Ask's message box (the conversation's, or
    // the list page's on a phone), the classic terminal's own input inside
    // its frame, else the first text field showing on the screen.
    const FIELD = 'textarea, input[type=text], input[type=search], input:not([type])';
    const shown = (n) => !!n && n.getClientRects().length > 0 && !n.disabled
      && n.ownerDocument.defaultView.getComputedStyle(n).visibility !== 'hidden';
    const term = d.getElementById('termFrame');
    let td = null;
    try { td = shown(term) ? term.contentDocument : null; } catch (e) { td = null; }
    const picks = [d.getElementById('chatInput'), d.querySelector('.crnewchat textarea, .crnewchat input'),
      td && td.querySelector('.xterm-helper-textarea'),
      ...d.querySelectorAll(FIELD)];
    for (const n of picks) {
      if (!n || (n.ownerDocument === d && !shown(n))) continue;
      if (n.ownerDocument !== d) term.focus();
      n.focus();
      if (n.ownerDocument.activeElement === n) break;
    }
  }
  await new Promise((r) => setTimeout(r, 700));
  return true;
})
"""
# Where the header is on the screen, and whether anything outside the page
# was left scrolled: what a picture shows, said in numbers.
_LAYOUT_JS = r"""
(() => {
  const sh = document.querySelector('brain-shell');
  const f = sh && sh.shadowRoot && sh.shadowRoot.querySelector('iframe');
  const w = (f && f.contentWindow) || window;
  const d = w.document;
  const off = f ? f.getBoundingClientRect().top : 0;
  const box = (n) => {
    if (!n || !n.getClientRects().length) return null;
    const cs = w.getComputedStyle(n);
    if (cs.display === 'none' || cs.visibility === 'hidden') return null;
    const r = n.getBoundingClientRect();
    return { top: Math.round(r.top + off), bottom: Math.round(r.bottom + off) };
  };
  const probe = document.createElement('div');
  probe.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:env(safe-area-inset-top,0px);visibility:hidden';
  document.body.appendChild(probe);
  const inset = Math.round(probe.getBoundingClientRect().height);
  probe.remove();
  const row = [d.querySelector('.topbar .brandlink'), d.querySelector('#settingsBtn')].map(box).filter(Boolean);
  const outer = [];
  const se = document.scrollingElement;
  if (se && se.scrollTop) outer.push('the page, ' + Math.round(se.scrollTop) + 'px');
  const ha = document.getElementById('haouter');
  if (ha && ha.scrollTop) outer.push("Home Assistant's scroller, " + Math.round(ha.scrollTop) + 'px');
  const vv = window.visualViewport;
  if (vv && vv.offsetTop > 0.5) outer.push('the visual viewport, ' + Math.round(vv.offsetTop) + 'px');
  const first = row.length ? { top: Math.min(...row.map((r) => r.top)), bottom: Math.max(...row.map((r) => r.bottom)) } : null;
  return {
    framed: !!f, safe_area_top: inset, panel_top: sh ? Math.round(sh.getBoundingClientRect().top) : 0,
    header: box(d.querySelector('.topbar')), first_row: first, tabs: box(d.querySelector('.viewtabs')),
    tabs_slid_away: d.documentElement.classList.contains('bar-hidden'),
    focused: (() => {
      // Through any frame holding the focus (the classic terminal's), to
      // the element typed into: "textarea", or "iframe > textarea".
      const path = [];
      let a = d.activeElement;
      while (a && a !== a.ownerDocument.body) {
        path.push(a.id ? a.tagName.toLowerCase() + '#' + a.id : a.tagName.toLowerCase());
        if (a.localName !== 'iframe') break;
        try { a = a.contentDocument && a.contentDocument.activeElement; } catch (e) { break; }
      }
      return path.join(' > ');
    })(),
    outer_scroll: outer,
  };
})()
"""


def shell_screen(scr: dict, url: str = PANEL_URL, *, inset: int = 0,
                 fullscreen: bool = True, after: str = "") -> dict:
    """One of brAIn's own screens, photographed inside the shell: the page
    framed the way the sidebar frames it, the phone's top safe area
    ``inset`` px, and with the app's full screen off a strip of that height
    above the panel (the band the app keeps for its status bar). ``after``
    scrolls the page or focuses its first box before the picture."""
    inset = max(0, min(SHELL_INSET_MAX, int(inset or 0)))
    strip = 0 if fullscreen else inset
    base = url if url.endswith("/") else url + "/"
    return {**scr, "url": f"{base}devloop/harness/shell?strip={strip}",
            "script": f"({_SHELL_RUN_JS})({json.dumps(scr.get('script') or '')})",
            "inset": inset, "after": after if after in SHELL_AFTER else "", "layout": True}


def layout_problems(layout: dict, label: str, width: int, scheme: str) -> list[dict]:
    """What the header's numbers say is wrong, as problems beside the
    picture: a header not drawn, a first row under the status bar or the
    island, and Home Assistant's page left scrolled around the panel."""
    out = []
    row = layout.get("first_row") or {}
    inset = int(layout.get("safe_area_top") or 0)
    panel_top = int(layout.get("panel_top") or 0)

    def add(kind: str, detail: str) -> None:
        out.append({"screen": label, "width": width, "scheme": scheme, "kind": kind,
                    "el": ".topbar", "text": "", "detail": detail[:160]})

    if not layout.get("header"):
        add("header_hidden", "brAIn's header is not drawn")
    elif row and inset and row.get("top", 0) < inset:
        add("under_status_bar", f"the header's first row starts at {row['top']}px, "
            f"inside the {inset}px status bar and island strip")
    elif row and inset and panel_top >= inset and row.get("top", 0) - inset > 24:
        add("doubled_inset", f"the panel already starts below the {inset}px strip and the "
            f"header pads for it again (first row at {row['top']}px)")
    for what in layout.get("outer_scroll") or []:
        add("outer_scroll", f"left scrolled around the panel: {what}")
    return out


# A pass is bounded by what it has to photograph, not by one fixed limit
# (#890: about seventy screens at three views each hit fifteen minutes and
# filed nothing). Each screen gets at most `SCREEN_MAX_S`, each target
# (one add-on's screens at every view) at most `TARGET_MAX_S`, and the pass
# as a whole `pass_budget` — what finished is kept and filed whatever
# happens after it.
SCREEN_MAX_S = 75
TARGET_MAX_S = 8 * 60
SCREEN_BUDGET_S = 20
PASS_MIN_S = 15 * 60
PASS_MAX_S = 75 * 60


def planned(targets, views=None, screens=None) -> int:
    """How many pictures a pass over brAIn's own panel and ``targets``
    would take."""
    own = len(screens or own_screens.every())
    return (own + sum(len(t.get("screens") or []) for t in targets or [])) \
        * len(views or VIEWS)


def pass_budget(targets, views=None, screens=None) -> float:
    """Seconds a pass may run: `SCREEN_BUDGET_S` a picture, never under
    `PASS_MIN_S` (the old fixed limit, plenty for brAIn alone) or over
    `PASS_MAX_S`."""
    return float(min(PASS_MAX_S, max(PASS_MIN_S,
                                     planned(targets, views, screens) * SCREEN_BUDGET_S)))


def order_targets(targets, first=()) -> list:
    """The targets a previous pass did not finish first (``first``, their
    keys), then the rest as they came: one slow add-on does not keep the
    same others from ever being photographed."""
    first = [str(k) for k in first or ()]
    rank = {k: i for i, k in enumerate(first)}
    return sorted(list(targets or []),
                  key=lambda t: rank.get(str(t.get("key") or ""), len(rank)))


async def capture(out_dir: Path, *, confidential: Confidential, aliases,
                  url: str = PANEL_URL, screens=None, views=None,
                  targets=None, own: bool = True, deadline: float | None = None,
                  progress: dict | None = None) -> dict:
    """Photograph every screen of every target at every view into
    ``out_dir``. Answers ``{"shots": [...], "problems": [...], "errors":
    [...], "planned", "done", "left": [target keys], "unfinished":
    [products], "timed_out", "hidden", "opened"}``; a screen that could not
    be redacted is in ``errors`` and has no picture, one this house does not
    show is in ``hidden`` (its label), and ``opened`` are the slugs of
    brAIn's own screens this pass got to. brAIn's own panel is the first target
    unless ``own`` is false, and each target is photographed at every view
    before the next begins, so brAIn's own panel is whole before any other
    add-on is started; ``targets`` are the others (`screen_targets.py`).

    ``deadline`` (`time.monotonic()`) ends the pass with what it has: the
    targets not finished are ``left``. ``progress`` is kept up to date as
    it goes (``planned``, ``done``), for a caller that has to say how far
    a pass got even if it is cancelled."""
    import aiohttp  # noqa: PLC0415

    binary = find_browser()
    if not binary:
        raise RuntimeError("Chromium is not installed on this box")
    out_dir.mkdir(parents=True, exist_ok=True)
    shots: list[dict] = []
    problems: list[dict] = []
    errors: list = []
    progress = progress if progress is not None else {}
    left: list[str] = []
    unfinished: list[str] = []
    hidden: list[str] = []
    opened: list[str] = []
    timed_out = False
    # The profile is removed by hand, after the browser has gone: its helper
    # processes go on writing to it for a moment after the browser is told
    # to stop, and a TemporaryDirectory that raised on "directory not
    # empty" would throw away a capture that had finished.
    profile = tempfile.mkdtemp(prefix="brain-shot-")
    proc = None
    try:
        proc, port, ws_path = await _launch(binary, profile)
        async with aiohttp.ClientSession() as http:
            async with http.ws_connect(f"ws://127.0.0.1:{port}{ws_path}",
                                       max_msg_size=64 * 1024 * 1024) as ws:
                cdp = CDP(ws)
                work = ([own_target(url, screens)] if own else []) + list(targets or [])
                all_views = list(views or VIEWS)
                progress["planned"] = sum(len(t.get("screens") or []) for t in work) \
                    * len(all_views)
                progress["done"] = progress["captured"] = 0
                for tgt in work:
                    product = tgt.get("product", "brAIn")
                    guard = list(tgt.get("reads") or []) if tgt.get("guard") else None
                    init = str(tgt.get("init") or "")
                    # A panel read with its add-on's token: the token only
                    # with the guard up, and only to the panel's own origin.
                    auth = None
                    if tgt.get("token_file") and guard is not None:
                        header = screen_targets.auth_header(str(tgt["token_file"]))
                        if not header:
                            errors.append({"product": product, "text": (
                                f"{product}: its token for brAIn could not be read")})
                            left.append(str(tgt.get("key") or product))
                            unfinished.append(product)
                            continue
                        auth = (_origin_of(tgt.get("url") or ""), header,
                                str(tgt.get("refused") or ""))
                    sockets = bool(tgt.get("sockets"))
                    todo = [(v, scr) for v in all_views for scr in tgt.get("screens") or []]
                    started = time.monotonic()
                    finished = 0
                    absent: set[str] = set()
                    cut = False
                    for (width, height, touch, scheme), scr in todo:
                        if scr["slug"] in absent:
                            finished += 1
                            progress["done"] += 1
                            continue
                        now = time.monotonic()
                        if cut or (deadline is not None and now >= deadline):
                            timed_out = True
                            break
                        # brAIn's own panel is what a pass is for: only
                        # the pass's end stops it.
                        if (now - started >= TARGET_MAX_S
                                and not (own and tgt is work[0])):
                            errors.append({"product": product, "text": (
                                f"{product}: stopped after {TARGET_MAX_S} s, "
                                f"{finished} of {len(todo)} pictures taken; the "
                                "rest are taken first on the next pass")[:200]})
                            break
                        limit = SCREEN_MAX_S if deadline is None \
                            else max(1.0, min(SCREEN_MAX_S, deadline - now))
                        label = scr["label"]
                        cut = False
                        try:
                            shot = await asyncio.wait_for(_one(
                                cdp, scr["url"], scr["slug"], label, scr.get("script") or "",
                                width, height, touch, scheme, out_dir, confidential,
                                aliases, guard=guard, focus=scr.get("focus"),
                                init=init, sockets=sockets, auth=auth,
                                inset=int(scr.get("inset") or 0),
                                after=str(scr.get("after") or ""),
                                layout=bool(scr.get("layout")),
                                measure=scr.get("measure") or ()), limit)
                        except NotShown:
                            absent.add(scr["slug"])
                            hidden.append(label)
                            continue
                        except MissingElement as exc:
                            errors.append({"product": product,
                                           "missing": True, "text": said(exc)[:200]})
                            continue
                        except PanelRefused as exc:
                            # Every screen of it would say the same: said
                            # once, and the rest are not tried.
                            errors.append({"product": product, "refused": True,
                                           "text": f"{product}: {said(exc)}"[:200]})
                            break
                        except asyncio.TimeoutError:
                            # Cut short by the pass's own end, the screen is
                            # not done: its target is left for the next pass.
                            cut = limit < SCREEN_MAX_S
                            if not cut:
                                errors.append({"product": product, "text": (
                                    f"{label} at {width}px {scheme}: timed out after "
                                    f"{limit:.0f} s")[:200]})
                            continue
                        except Exception as exc:  # noqa: BLE001 — one screen
                            errors.append({"product": product, "text":
                                           f"{label} at {width}px {scheme}: {said(exc)}"[:200]})
                            continue
                        finally:
                            if not cut:
                                finished += 1
                                progress["done"] += 1
                                if own and tgt is work[0] and scr["slug"] not in opened:
                                    opened.append(scr["slug"])
                        shot["product"] = product
                        # Not once per view: the card is as broken in each.
                        for why in shot.pop("failed"):
                            row = {"product": product, "text": f"{label}: {why}"[:200]}
                            if row not in errors:
                                errors.append(row)
                        for p in shot["problems"]:
                            p["product"] = shot["product"]
                        problems += shot.pop("problems")
                        shots.append(shot)
                        progress["captured"] = len(shots)
                    if finished < len(todo):
                        left.append(str(tgt.get("key") or product))
                        if product not in unfinished:
                            unfinished.append(product)
                try:
                    await cdp.call("Browser.close", timeout=5)
                except Exception:  # noqa: BLE001 — it is killed below if it did not go
                    pass
                cdp.reader.cancel()
    finally:
        if proc is not None:
            await _stop(proc)
        shutil.rmtree(profile, ignore_errors=True)
    return {"shots": shots, "problems": problems, "errors": errors,
            "planned": int(progress.get("planned") or 0),
            "done": int(progress.get("done") or 0), "left": left,
            "unfinished": unfinished, "timed_out": timed_out,
            "hidden": hidden, "opened": opened}


async def _one(cdp: CDP, url: str, slug: str, label: str, script: str,
               width: int, height: int, touch: bool, scheme: str,
               out_dir: Path, confidential: Confidential, aliases, *,
               guard: list | None = None, focus: dict | None = None,
               init: str = "", sockets: bool = False, inset: int = 0,
               after: str = "", layout: bool = False, measure=(),
               auth: tuple | None = None) -> dict:
    """One screen in its own tab, so nothing a previous screen left open
    (a dialog, a scroll position) is in this picture. With ``guard`` (the
    reads it lets through) every other write is failed in the browser and
    every WebSocket is blocked, before the page is loaded — or, with
    ``sockets`` (Home Assistant's own frontend, which lives on its socket),
    the socket opens and every message that would change anything is
    dropped instead. ``init`` runs in the page before any of its own
    script (Home Assistant's sign-in, `screen_targets.ha_targets`).
    ``measure`` names cards whose own faults are wanted (`preview.card_faults`)."""
    target = await cdp.call("Target.createTarget", {"url": "about:blank"})
    tid = target["targetId"]
    session = (await cdp.call("Target.attachToTarget",
                              {"targetId": tid, "flatten": True}))["sessionId"]
    try:
        await cdp.call("Page.enable", {}, session)
        await cdp.call("Network.enable", {}, session)
        if init:
            await cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": init}, session)
        if guard is not None:
            cdp.guards[session] = guard
            if auth and auth[0]:
                cdp.auth[session] = (auth[0], auth[1])
            if sockets:
                await cdp.call("Page.addScriptToEvaluateOnNewDocument",
                               {"source": _HA_SOCKET_GUARD_JS}, session)
            else:
                # A WebSocket is not a request the Fetch domain sees, and
                # Chromium's blocked-URL list does not reach its handshake
                # either (the test proved it), so the constructor is replaced
                # in every frame before any of the page's own script runs.
                await cdp.call("Page.addScriptToEvaluateOnNewDocument",
                               {"source": _NO_SOCKETS_JS}, session)
                await cdp.call("Network.setBlockedURLs", {"urls": ["ws://*", "wss://*"]}, session)
            await cdp.call("Fetch.enable", {"patterns": [
                {"urlPattern": "*", "requestStage": "Request"}]}, session)
        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1,
            "mobile": touch}, session)
        await cdp.call("Emulation.setTouchEmulationEnabled",
                       {"enabled": True, "maxTouchPoints": 5} if touch
                       else {"enabled": False}, session)
        await cdp.call("Emulation.setEmulatedMedia", {"features": [
            {"name": "prefers-color-scheme", "value": scheme},
            {"name": "prefers-reduced-motion", "value": "reduce"}]}, session)
        if inset:
            # A phone's top safe area, the way the app reports it to
            # env(safe-area-inset-top). A Chromium without the override
            # photographs the page without one, and the layout says so
            # (`safe_area_top` 0).
            try:
                await cdp.call("Emulation.setSafeAreaInsetsOverride", {"insets": {
                    "top": inset, "topMax": inset, "bottom": 34, "bottomMax": 34,
                    "left": 0, "leftMax": 0, "right": 0, "rightMax": 0}}, session)
            except Exception:  # noqa: BLE001 — an older browser: no inset
                pass
        cdp.answers_left[session] = preview.ANSWERS_MAX_S
        cdp.last_net = time.monotonic()
        await cdp.call("Page.navigate", {"url": url}, session, timeout=NAV_TIMEOUT_S)
        await cdp.settle()
        if session in cdp.auth and cdp.doc_status.get(session, 0) >= 400:
            # An add-on too old to let its token read the page: its error
            # page is no picture of the screen.
            raise PanelRefused(str((auth or ("", "", ""))[2] or
                                   f"its page answered {cdp.doc_status[session]}"))
        if script:
            res = await cdp.call("Runtime.evaluate", {
                "expression": f"Promise.resolve({script})", "awaitPromise": True},
                session, timeout=NAV_TIMEOUT_S)
            if res.get("exceptionDetails"):
                raise RuntimeError("the screen could not be opened")
            if (res.get("result") or {}).get("value") == own_screens.HIDDEN:
                raise NotShown(f"{label} is not shown on this house")
            cdp.last_net = time.monotonic()
            await cdp.settle()
        await preview.answers(cdp, session)
        if focus:
            # Found and pressed BEFORE redaction, so what is redacted is the
            # page as it will be photographed — an opened card included.
            await _focus_press(cdp, session, focus, label, touch)
        else:
            await cdp.call("Runtime.evaluate", {"expression": "window.scrollTo(0, 0)"}, session)
        if after in ("scroll", "focus"):
            await cdp.call("Runtime.evaluate", {
                "expression": f"({_AFTER_JS})({json.dumps(after)})", "awaitPromise": True},
                session, timeout=NAV_TIMEOUT_S)
        await preview.answers(cdp, session)
        placed = None
        if layout:
            res = await cdp.call("Runtime.evaluate", {
                "expression": _LAYOUT_JS, "returnByValue": True}, session)
            placed = (res.get("result") or {}).get("value") or {}
            if after == "focus" and not placed.get("focused"):
                placed["note"] = "nothing on this screen takes typing, so nothing was focused"
        # Before the words on it are blanked, which would change their length.
        cards = await preview.card_faults(cdp, session, measure)
        await _redact_page(cdp, session, confidential, aliases)
        if AFTER_REDACT is not None:
            await AFTER_REDACT(cdp, session)
        res = await cdp.call("Runtime.evaluate", {
            "expression": f"({_AUDIT_JS})({json.dumps(touch)}, {int(width)})",
            "returnByValue": True}, session)
        audit = (res.get("result") or {}).get("value") or {}
        if focus:
            shot_args = await _focus_clip(cdp, session, focus, label, width, height, touch)
        else:
            full = max(height, min(int(audit.get("height") or height), MAX_HEIGHT))
            await cdp.call("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": full, "deviceScaleFactor": 1,
                "mobile": touch}, session)
            await asyncio.sleep(0.3)
            shot_args = {"format": "png", "captureBeyondViewport": False}
        # The page has been running since it was redacted, and one that
        # redraws a list every few seconds has put the real names back. Its
        # scripts are stopped first, so nothing can change between this pass
        # and the picture.
        await cdp.call("Emulation.setScriptExecutionDisabled", {"value": True}, session)
        await _redact_page(cdp, session, confidential, aliases)
        pic = await cdp.call("Page.captureScreenshot", shot_args, session, timeout=30)
        name = f"{slug}-{width}-{scheme}.png"
        if not SHOT_RE.match(name):
            raise RuntimeError("bad screen name")
        data = base64.b64decode(pic["data"])
        (out_dir / name).write_bytes(data)
        problems = layout_problems(placed, label, width, scheme) if placed else []
        per_kind: dict[str, int] = {}
        for p in audit.get("problems") or []:
            if not isinstance(p, dict):
                continue
            kind = str(p.get("kind") or "")
            per_kind[kind] = per_kind.get(kind, 0) + 1
            if per_kind[kind] > MAX_PROBLEMS_PER_KIND:
                continue
            problems.append({
                "screen": label, "width": width, "scheme": scheme, "kind": kind,
                "el": str(p.get("el") or "")[:80],
                "text": redact(str(p.get("text") or "")[:60],
                               confidential=confidential, aliases=aliases),
                "detail": str(p.get("detail") or "")[:160]})
        if guard is not None:
            res = await cdp.call("Runtime.evaluate", {
                "expression": "(window.__brainHeldSockets || []).slice(0, 6)",
                "returnByValue": True}, session)
            for url_ in (res.get("result") or {}).get("value") or []:
                cdp.held.setdefault(session, []).append(
                    url_ if str(url_).startswith("message ") else f"WebSocket {_path_of(url_)}")
        held = sorted(set(cdp.held.pop(session, [])))[:MAX_PROBLEMS_PER_KIND]
        # What the preview page says it could not draw (`harness.py`).
        res = await cdp.call("Runtime.evaluate", {
            "expression": "(window.__harnessFailed || []).slice(0, 6)",
            "returnByValue": True}, session)
        failed = [redact(str(why)[:160], confidential=confidential, aliases=aliases)
                  for why in (res.get("result") or {}).get("value") or []]
        return {"name": name, "screen": label, "width": width, "scheme": scheme,
                "sha": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                "problems": problems, "held": held, "failed": failed,
                **({"cards": {cid: [{**f, "t": redact(f["t"], confidential=confidential, aliases=aliases)}
                                    for f in rows] for cid, rows in cards.items()}} if measure else {}),
                **({"layout": placed} if placed is not None else {})}
    finally:
        cdp.guards.pop(session, None)
        cdp.auth.pop(session, None)
        cdp.doc_status.pop(session, None)
        cdp.held.pop(session, None)
        cdp.answers_left.pop(session, None)
        try:
            await cdp.call("Target.closeTarget", {"targetId": tid})
        except Exception:  # noqa: BLE001 — a tab that will not close dies with the browser
            pass


async def _find(cdp: CDP, session: str, focus: dict, label: str,
                still: bool = False) -> dict:
    res = await cdp.call("Runtime.evaluate", {
        "expression": (f"({_FOCUS_JS})({json.dumps(str(focus.get('found') or focus['id']))}, "
                       f"{'true' if still else 'false'})"),
        "returnByValue": True}, session)
    rect = (res.get("result") or {}).get("value")
    if not isinstance(rect, dict) or not rect.get("w") or not rect.get("h"):
        raise MissingElement(f"{label} has no card or section called {focus['id']!r} "
                             "on screen")
    return rect


async def _focus_press(cdp: CDP, session: str, focus: dict, label: str,
                       touch: bool = False) -> None:
    """Scroll the element into view, and tap it or hold it open first when
    asked. The press is a real pointer down and up at its middle (a finger
    on a phone view, a mouse otherwise), so the
    page answers it exactly as it answers a finger — and the write guard
    and the socket refusal are already on the page, so whatever the press
    tries to change goes nowhere."""
    await preview.reveal(cdp, session, focus)
    await preview.answers(cdp, session)
    rect = await _find(cdp, session, focus, label)
    press = focus.get("press") or ""
    if press not in FOCUS_PRESSES:
        return
    x, y = rect["x"] + rect["w"] / 2, rect["y"] + min(rect["h"] / 2, 40)
    if press == "open":
        # A hold opens a card from its title corner. The middle of a tall
        # card is a stepper, a slider or a chart, which answer a hold
        # themselves, so the card stayed shut and was photographed shut.
        x, y = rect["x"] + min(rect["w"] / 2, 40), rect["y"] + min(rect["h"] / 2, 20)
    hold = HOLD_S if press == "open" else 0.05
    if touch:
        # A phone's press is a finger. A card built on Home Assistant's
        # action handler listens to touch alone once the device has touch
        # (a mouse press never reaches it), and Morph's pointer handlers
        # get the finger's pointer events as well.
        point = [{"x": x, "y": y, "id": 1, "radiusX": 4, "radiusY": 4, "force": 1}]
        await cdp.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": point}, session)
        await asyncio.sleep(hold)
        await cdp.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, session)
    else:
        common = {"x": x, "y": y, "button": "left", "clickCount": 1}
        await cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}, session)
        await cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", **common}, session)
        await asyncio.sleep(hold)
        await cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", **common}, session)
    cdp.last_net = time.monotonic()
    await cdp.settle()
    await asyncio.sleep(0.6)          # an opening card animates into place


async def _focus_clip(cdp: CDP, session: str, focus: dict, label: str,
                      width: int, height: int, touch: bool) -> dict:
    """The screenshot arguments for one element: the window made tall
    enough to hold it (and the bar the page keeps over its own top), the
    element scrolled to just under that bar once the page has stopped
    moving, and the picture cropped to it with a little room round it."""
    rect = await _find(cdp, session, focus, label)
    tall = int(min(rect["h"] + 2 * FOCUS_MARGIN + rect.get("cover", 0), ELEMENT_MAX_HEIGHT))
    await cdp.call("Emulation.setDeviceMetricsOverride", {
        "width": width, "height": max(height, tall), "deviceScaleFactor": 1,
        "mobile": touch}, session)
    # A new window size lays the page out again, and a page that glides to
    # an opened card (Morph's springs) does so for about a second; scrolling
    # to the card first and measuring it while the glide pulls it away took
    # a picture of whatever the glide had moved to. Wait for the card to
    # stand still, then scroll to it and look at once.
    last = None
    for _ in range(STILL_TRIES):
        await asyncio.sleep(STILL_STEP_S)
        now = await _find(cdp, session, focus, label, still=True)
        key = (round(now["x"]), round(now["y"]), round(now["w"]), round(now["h"]))
        if key == last:
            break
        last = key
    rect = await _find(cdp, session, focus, label)
    tall = int(min(rect["h"] + 2 * FOCUS_MARGIN + rect.get("cover", 0), ELEMENT_MAX_HEIGHT))
    view_h = max(height, tall)
    x0 = max(0.0, rect["x"] - FOCUS_MARGIN)
    y0 = max(0.0, rect["y"] - FOCUS_MARGIN)
    x1 = min(float(width), rect["x"] + rect["w"] + FOCUS_MARGIN)
    y1 = min(float(view_h), rect["y"] + rect["h"] + FOCUS_MARGIN)
    if x1 - x0 < 1 or y1 - y0 < 1:
        raise MissingElement(f"{label}: {focus['id']!r} has no size on screen")
    return {"format": "png", "captureBeyondViewport": False,
            "clip": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0, "scale": 1}}


# ---------------------------------------------------------------------------
# Kept on this box, and what the issue says
# ---------------------------------------------------------------------------

def shots_dir(base: Path) -> Path:
    return base / "screens"


def new_capture_dir(base: Path, now: float | None = None) -> Path:
    stamp = str(int(now or time.time()))
    return shots_dir(base) / stamp


def prune(base: Path, keep: str, also=()) -> None:
    """The newest capture is kept, and any in ``also``: a capture a report
    not sent yet still takes its pictures from."""
    root = shots_dir(base)
    if not root.is_dir():
        return
    for child in root.iterdir():
        if child.name != keep and child.name not in also and CAPTURE_RE.match(child.name) and child.is_dir():
            shutil.rmtree(child, ignore_errors=True)


def local_file(base: Path, capture: str, name: str) -> Path | None:
    """A kept picture by name, or None for anything that is not one."""
    if not CAPTURE_RE.match(str(capture or "")) or not SHOT_RE.match(str(name or "")):
        return None
    # The same rule, written where it can be followed from the open():
    # the joined path normalised and required to sit under the folder.
    # Redundant with the two patterns above on purpose — a guard a static
    # analyser cannot see is a guard somebody deletes.
    root = os.path.normpath(str(shots_dir(base)))
    full = os.path.normpath(os.path.join(root, str(capture), str(name)))
    if not full.startswith(root + os.sep):
        return None
    return Path(full) if os.path.isfile(full) else None


KIND_WORDS = {
    "page_scrolls_sideways": "Page scrolls sideways",
    "off_the_edge": "Off the edge of the window",
    "small_target": "Too small to tap",
    "zooms_on_focus": "Field text under 16px (iOS zooms in)",
    "text_cut_off": "Text cut off with no ellipsis",
    "controls_overlap": "Controls overlap",
    "controls_touch": "Buttons touch",
    "low_contrast": "Low contrast",
    "header_hidden": "Header not drawn",
    "under_status_bar": "Header under the status bar",
    "doubled_inset": "Safe area padded twice",
    "outer_scroll": "Home Assistant's page left scrolled",
}


HARNESS_NOTE = ("The cards and the dashboard were drawn in brAIn's own preview page, "
                "handed this house's real states through a read-only proxy: anything "
                "they would have read from Home Assistant's frontend itself (its theme, "
                "a hosted Lovelace card) is a stand-in there, and a hosted card is "
                "drawn as a labelled box. Boxes' cards show made-up boxes instead of the "
                "household's own.")


def rows(result: dict, version: str, capture: str, now: float | None = None,
         versions: dict | None = None, unreached: dict | None = None) -> list[dict]:
    """One rolling issue per product, whatever release it runs: brAIn's own
    panel, and each other BRUH add-on whose screens were captured. Nothing for a
    product with no picture kept. ``versions`` is product → installed
    version for the other add-ons; ``unreached`` is product → why it was
    not photographed, said in brAIn's own issue."""
    shots = result.get("shots") or []
    by_product: dict[str, list[dict]] = {}
    for s in shots:
        by_product.setdefault(s.get("product") or "brAIn", []).append(s)
    out = []
    for product, pics in by_product.items():
        problems = [p for p in result.get("problems") or []
                    if (p.get("product") or "brAIn") == product]
        errors = [e for e in result.get("errors") or []
                  if (e.get("product") if isinstance(e, dict) else "brAIn") == product]
        held = sorted({h for s in pics for h in s.get("held") or []})
        own = product == "brAIn"
        ver = version if own else str((versions or {}).get(product) or "?")
        out.append(_product_row(product, ver, pics, problems, errors, held, capture, now,
                                unreached if own else None))
    return out


def _product_row(product: str, version: str, shots: list[dict], problems: list[dict],
                 errors: list, held: list[str], capture: str, now: float | None,
                 unreached: dict | None) -> dict:
    own = product == "brAIn"
    screens = len({s["screen"] for s in shots})
    subject = "its own panel" if own else f"{product}'s screens"
    lines = [
        (f"brAIn photographed {subject} on this house and measured the "
         + "layout. Every string on screen was redacted before the picture "
         + "was taken (calendar events, addresses, credentials and anything "
         + "key-shaped blanked; names aliased; what somebody typed into a "
         + "box dotted out); images, canvases and frames that could not be "
         + "read are covered."
         + (" Ask shows an example conversation, never one of the house's." if own else "")),
        "",
    ]
    if not own:
        lines += [("Nothing photographed could change anything: every request "
                   + "that was not a read was failed in the browser and every "
                   + "WebSocket was blocked, so a part of a screen that needs "
                   + "one may look empty or say it could not connect."), ""]
        if any(s["screen"].endswith(("Lovelace card", "Lovelace cards", "Dashboard"))
               for s in shots):
            lines += [HARNESS_NOTE, ""]
    lines += [
        ("**For the developer:** the measured problems below are what a "
         + "script can see. Look at the pictures for what it cannot: spacing, "
         + "hierarchy, alignment, consistency, and whether each screen looks "
         + "like a modern, calm product on a phone."),
        "",
        f"Captured {time.strftime('%d %b %Y %H:%M', time.localtime(now or time.time()))}.",
        "",
    ]
    if problems:
        lines.append(f"## Measured problems ({len(problems)})")
        lines.append("")
        by_screen: dict[str, list[dict]] = {}
        for p in problems:
            by_screen.setdefault(f"{p['screen']} — {p['width']}px {p['scheme']}", []).append(p)
        for title, items in by_screen.items():
            lines.append(f"**{title}**")
            for p in items:
                what = KIND_WORDS.get(p["kind"], p["kind"])
                text = f" “{p['text']}”" if p.get("text") else ""
                lines.append(f"- {what}: `{p['el']}`{text} — {p['detail']}")
            lines.append("")
    else:
        lines += ["## Measured problems", "", "None on any screen.", ""]
    if held:
        lines += ["## Requests held back while photographing", ""]
        lines += [f"- `{h}`" for h in held[:12]]
        lines.append("")
    if errors:
        lines += ["## Screens not captured", ""]
        lines += [f"- {e['text'] if isinstance(e, dict) else e}" for e in errors[:12]]
        lines.append("")
    if unreached:
        lines += ["## Other BRUH add-ons not photographed", ""]
        lines += [f"- {name}: {why}" for name, why in sorted(unreached.items())]
        lines.append("")
    gallery = [{"name": s["name"], "screen": s["screen"], "width": s["width"],
                "scheme": s["scheme"], "sha": s["sha"]} for s in shots]
    # What the pictures and the measurements say, without the release or the
    # hour: the same again adds nothing to the issue (`upstream._new_capture`).
    seen = json.dumps([[g["name"], g["sha"]] for g in gallery]
                      + [sorted(json.dumps(p, sort_keys=True, default=str) for p in problems),
                         [str(e.get("text") if isinstance(e, dict) else e) for e in errors],
                         sorted((unreached or {}).items())], default=str)
    row = {
        "key": "screens" if own else f"screens:{product}",
        "content": hashlib.sha256(seen.encode("utf-8")).hexdigest()[:16],
        "where": "Panel screens" if own else f"{product} · Screens",
        "what": (f"UI audit on {product} {version}: {len(problems)} measured "
                 f"problem{'s' if len(problems) != 1 else ''} across {screens} screens"
                 + (f", {len(errors)} not captured" if errors else "")),
        "body": "\n".join(lines),
        "gallery": gallery,
        "capture": capture,
        "ux": True,
    }
    if not own:
        row["product"] = product
        row["product_version"] = version
    return row


def repo_path(version: str, name: str, product: str = "brAIn") -> str:
    safe = re.sub(r"[^0-9A-Za-z.-]", "-", str(version or "dev"))[:40] or "dev"
    who = re.sub(r"[^0-9a-z-]", "-", str(product or "brAIn").lower())[:40] or "brain"
    return f"screens/{who}-{safe}/{name}"


__all__ = [
    "VIEWS", "capture", "confidential_strings", "find_browser",
    "own_target", "request_allowed", "local_file", "new_capture_dir", "prune", "redact", "repo_path", "rows",
]
