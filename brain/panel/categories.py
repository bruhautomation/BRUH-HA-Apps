"""Insight category definitions and prompt construction for brAIn.

Each category declares which slices of Home Assistant data it wants (domains,
device classes, whether it needs history / long-term statistics) and the
analytical focus Claude should take. ``build_prompt`` turns a collected data
bundle into the final generation prompt, and ``SYSTEM_PROMPT`` carries the
strict output contract plus the visualization design system the generated
HTML must follow.

This module is dependency-free so the test suite can import it directly.
"""
from __future__ import annotations

import json
import re

import prompt_kit

# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
# domains / device_classes filter which entities are included in the bundle.
# history=True pulls recent state history for the matched numeric sensors;
# stats=True pulls long-term statistics (hourly mean/sum) instead — better
# for energy where the recorder keeps sums.

CATEGORIES: list[dict] = [
    {
        "id": "overview",
        "title": "Home Overview",
        "icon": "🏠",
        "description": "The big picture — what's on, who's home, and what deserves attention right now.",
        "domains": [],  # empty = all domains (slimmed)
        "device_classes": [],
        "history": False,
        "stats": False,
        "device_context": True,
        "focus": (
            "Surface the few numbers that describe the home right now: what's on/open/active "
            "(counts by area), who is home (corroborated by phone context, not just person "
            "state), and the single most attention-worthy anomaly if there is one. Visualize an "
            "at-a-glance area grid or radial home map with state dots — nothing more."
        ),
    },
    {
        "id": "energy",
        "title": "Energy",
        "icon": "⚡",
        "description": "Consumption trends, top loads, and where the watts are going.",
        "domains": ["sensor"],
        "device_classes": ["energy", "power", "battery", "voltage", "current"],
        "history": False,
        "stats": True,
        "focus": (
            "Pull the key energy numbers: today's consumption vs the period average, the top 3 "
            "loads by kWh, baseline draw, and one anomaly (a spike with its time and likely "
            "device) if the data shows one. Where you can reach long-term statistics, anchor "
            "the story against a longer horizon — this week vs last week, or this month vs "
            "last month — using Home Assistant's own daily/monthly sums rather than "
            "extrapolating from a few days. Visualize ONE chart — the daily trend, the "
            "top-consumers ranking, or the period-over-period comparison, whichever carries "
            "this run's story."
        ),
    },
    {
        "id": "climate",
        "title": "Climate",
        "icon": "🌡️",
        "description": "Temperature, humidity, and HVAC behavior across the house.",
        "domains": ["climate", "weather", "fan", "humidifier"],
        "device_classes": ["temperature", "humidity", "carbon_dioxide", "pressure", "aqi"],
        "history": True,
        "stats": False,
        "focus": (
            "Pull the key climate numbers: warmest and coldest rooms right now (with degrees), "
            "any room off its HVAC setpoint by more than a degree, humidity outliers, and indoor "
            "vs outdoor delta. Visualize ONE chart — room temperatures against the outdoor "
            "curve, or a comfort map."
        ),
    },
    {
        "id": "lighting",
        "title": "Lighting",
        "icon": "💡",
        "description": "What's lit, usage patterns, and lights left on.",
        "domains": ["light", "switch", "sun"],
        "device_classes": ["illuminance"],
        "history": True,
        "stats": False,
        "focus": (
            "Pull the key lighting numbers: how many lights are on now and where, the longest-on "
            "light (name + hours), lights likely left on in empty rooms (cross-check motion), and "
            "one usage pattern vs sunset if history shows it. Visualize the current lighting map "
            "or the on-time pattern — one visual."
        ),
    },
    {
        "id": "security",
        "title": "Security",
        "icon": "🔒",
        "description": "Doors, windows, locks, motion, and anything open or unlocked.",
        "domains": ["lock", "alarm_control_panel", "cover", "camera"],
        "device_classes": [
            "door", "window", "garage_door", "motion", "occupancy", "opening",
            "lock", "smoke", "carbon_monoxide", "gas", "safety", "tamper",
        ],
        "history": True,
        "stats": False,
        "focus": (
            "Pull the security facts: exactly what is open or unlocked right now (names), the "
            "last door/window/motion events with times, and any smoke/CO sensor that isn't "
            "reporting. Call risks plainly. Visualize the perimeter state or a recent-activity "
            "timeline — one visual."
        ),
    },
    {
        "id": "presence",
        "title": "Presence",
        "icon": "🧭",
        "description": "Who's home, arrivals and departures, and activity rhythms.",
        "domains": ["person", "device_tracker", "zone"],
        "device_classes": ["motion", "occupancy", "presence"],
        "history": True,
        "stats": False,
        "device_context": True,
        "focus": (
            "Where is each person, stated as a conclusion with its evidence chain — use "
            "device_context (phone WiFi SSID, geocoded address, detected activity, "
            "battery/charging) plus arrival/departure history, not just person.state (e.g. "
            "\"Ben: at work — phone on OfficeNet, stationary since 9:12 AM\"). Add today's "
            "arrivals/departures with times and one deviation from the usual rhythm if real. "
            "Visualize a per-person presence timeline — one visual."
        ),
    },
    {
        "id": "media",
        "title": "Media",
        "icon": "🎵",
        "description": "What's playing, where, and listening/viewing habits.",
        "domains": ["media_player", "remote"],
        "device_classes": [],
        "history": True,
        "stats": False,
        "focus": (
            "Pull the media facts: what is playing right now and where, the most-used player of "
            "the period (with hours), and one time-of-day habit if history shows it. Visualize "
            "usage per device or the daily pattern — one visual."
        ),
    },
    {
        "id": "health",
        "title": "Device Health",
        "icon": "🩺",
        "description": "Unavailable devices, weak batteries, and pending updates.",
        "domains": ["update", "button"],
        "device_classes": ["battery", "connectivity", "problem", "update"],
        "history": False,
        "stats": False,
        "include_unavailable": True,
        "focus": (
            "Pull the device-health facts: count of unavailable entities (grouped by likely "
            "device, worst named), batteries below 30% (name + %; a battery reading in V "
            "is a voltage, never a percentage), pending updates, and the ONE "
            "thing to fix first. Visualize a compact health scoreboard — one visual."
        ),
    },
    {
        "id": "automations",
        "title": "Automations",
        "icon": "🤖",
        "description": "What ran, what never runs, and how the house automates itself.",
        "domains": ["automation", "script", "scene", "input_boolean", "timer", "schedule"],
        "device_classes": [],
        "history": True,
        "stats": False,
        "focus": (
            "Pull the automation facts: how many ran in the period (top 3 by count), likely dead "
            "ones (never fire — names), disabled ones, and ONE concrete improvement. Visualize "
            "trigger recency/activity — one visual."
        ),
    },
]

CATEGORY_IDS = [c["id"] for c in CATEGORIES]

# Which of brAIn's own measurements bear on each shipped card.
#
# Read by the refresh gate, not by the prompt: a card whose measurements
# have not moved has nothing new to say from them, and a card that reads
# none of them is not held up by one being rebuilt. Anything NOT named
# here — a user category, a typed question — reads every measurement,
# because it could be about any of them, which is the same conservatism
# `collect_bundle` applies to a question's entity slice.
#
# Every SHIPPED card is named, and that is a test (`test_card_refresh`):
# `media` and `health` were missing, so they read every store and moved on
# every rebuild, while the table carried `devices` and `maintenance` —
# ids no shipped card has. Device Health reads no measurement at all: its
# subject is what is unavailable, flat or out of date right now, which no
# store measures, so an empty tuple is the honest entry rather than "all".
CATEGORY_STORES: dict[str, tuple[str, ...]] = {
    "overview": ("rhythm", "baselines", "habits"),
    "energy": ("energy", "baselines", "appliances"),
    "climate": ("thermal", "baselines", "closures"),
    "lighting": ("rhythm", "habits"),
    "security": ("closures", "rhythm"),
    "presence": ("rhythm", "habits"),
    "media": ("rhythm", "habits"),
    "health": (),
    "automations": ("habits", "rhythm"),
}


def stores_for(cat_id: str) -> tuple[str, ...] | None:
    """The measurements this card reads, or None for "all of them"."""
    return CATEGORY_STORES.get(cat_id)


def get_category(cat_id: str) -> dict | None:
    for c in CATEGORIES:
        if c["id"] == cat_id:
            return c
    return None


# ---------------------------------------------------------------------------
# What brAIn has already measured, as a block in a prompt
# ---------------------------------------------------------------------------
# The analyst used to be told about the house and never about brAIn: it
# was handed entities and history and no hint that seven measurements had
# already been made over the same data, so it re-derived "what is normal
# here" from a week of readings on every run and reached a different
# answer each time. This is the block that stops that.
#
# It is a BUDGET rather than a section: 2 KB, taken from nothing else.
# Memory has its own budget in the bundle (`ha_data.MEMORY_CHARS`) and the
# findings block has no cap at all, and this must not be able to push
# either of them out — the failure that argument comes from is the one
# where memory and the house context split 4 KB and both arrived
# truncated.
HOUSE_CHARS = 2_000

# What the brief and the weekly report get of the memory document. They
# are handed a couple of paragraphs each, not the ~66 KB the insight
# bundle carries: what a lock-screen message needs from memory is the
# handful of standing preferences at the top of the document, and the
# rest is what makes it a report.
MEMORY_EXCERPT_CHARS = 2_000

_HOUSE_HEAD = (
    "WHAT brAIn HAS ALREADY MEASURED ABOUT THIS HOUSE. These are its own "
    "numbers, computed overnight from months of history — use them rather "
    "than re-deriving them from the data below, and do not report them "
    "back as discoveries. Each name is a measurement you can read in full "
    "with the get_house_model tool. A measurement that is NOT listed here "
    "has not been made yet, and its silence is not evidence that nothing "
    "is wrong:")


def house_block(snapshot: dict | None, limit: int = HOUSE_CHARS) -> str:
    """The measurements that have an answer, one sentence each.

    Only `ready` stores. A store that is still collecting, that this house
    cannot supply, or that has stopped being rebuilt has no number worth
    acting on, and a line saying so would spend the budget telling the
    analyst about brAIn rather than about the house — the drill-down is
    what `get_house_model` is for. Nothing ready means no block at all,
    which is a fresh install and is exactly the case where an empty
    heading would read as "measured, and nothing found".

    The sentence is the STORE's own (`progress()["summary"]`), never one
    composed here: every floor and every caveat in it belongs to the
    module that owns the measurement, and a second wording is a second
    answer to what a house is like.

    Whole lines are dropped to fit rather than the text being cut, because
    half a measurement reads exactly like a whole one.
    """
    stores = (snapshot or {}).get("stores") or {}
    lines: list[str] = []
    for name, entry in stores.items():
        if not isinstance(entry, dict) or entry.get("state") != "ready":
            continue
        said = " ".join(str(entry.get("summary") or "").split())
        if said:
            lines.append(f"- {name}: {said}")
    if not lines:
        return ""
    out = [_HOUSE_HEAD]
    used = len(_HOUSE_HEAD)
    for line in lines:
        if used + len(line) + 1 > limit:
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out)


# The one header every memory block a run reads opens with. `facts_store`'s
# retrieval block and the document excerpt below are two views of one
# memory, and a model told twice, in two different sentences, what the
# same block is would read them as two kinds of thing.
MEMORY_HEAD = ("WHAT IS ALREADY KNOWN ABOUT THIS HOME — the household's own "
               "standing facts and preferences. Do not contradict them, and "
               "do not repeat them back:")


_MEMORY_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


def document_lines(document: str | None) -> list[str]:
    """The FACT lines of a memory document: no headings, comments or blanks.

    One answer to "does memory.md say anything yet", because the template
    run.sh seeds is three hundred characters of headings and comments with
    no fact in it — and the length test onboarding used read that as a
    document full of study results from the moment the add-on started. The
    facts store reads the same lines to tell what the document still
    carries; two readers, one definition.
    """
    body = _MEMORY_COMMENT_RE.sub("", str(document or ""))
    out = []
    for line in body.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def memory_excerpt(text: str | None, limit: int = MEMORY_EXCERPT_CHARS) -> str:
    """The head of the memory document, cut at a line boundary.

    The brief and the weekly report read no memory at all today, which is
    why both of them can say something the homeowner has already
    corrected. They get the top of the document — where the consolidator
    keeps the standing facts — and the cut is made between lines, since a
    fact truncated mid-sentence is a fact stated wrongly.
    """
    body = (text or "").strip()
    if not body:
        return ""
    if len(body) > limit:
        body = body[:limit].rsplit("\n", 1)[0].rstrip()
    if not body:
        return ""
    return MEMORY_HEAD + "\n" + body


# ---------------------------------------------------------------------------
# Output contract + design system (given to Claude as the system prompt)
# ---------------------------------------------------------------------------
# The palette and mark rules follow a validated, colorblind-safe data-viz
# design system: categorical hues assigned in fixed order (never cycled),
# one hue light→dark for magnitude, blue↔red for polarity, reserved status
# colors, one axis per chart, thin marks, legends for ≥2 series.

# The card contract — the output shape, the design system, the analysis
# rules — is one document with two preambles in front of it. How the data
# arrived (posted whole, or fetched by the model) changes the first two
# paragraphs and nothing else, and a second copy of a 10 KB contract is a
# second copy that drifts.
# The card's look, as a stylesheet rather than as prompt text.
#
# Until 2.0 the palette below rode inside `_CARD_CONTRACT` as ~1.5 KB of
# hex values and mark rules, re-sent on every card, milestone and
# onboarding run and re-typed by the model into every card's own CSS. It
# is CSS, so it is a stylesheet now: `inject_styles` prepends it to the
# HTML a run returns at the moment the card is saved, which keeps every
# card self-contained wherever it is rendered (the panel's frame, the
# dashboard mirror, a card kept in history) while the model is told only
# the variable names. A card from before 2.0 carries its own colours and
# is left exactly as it was.
#
# Inside brAIn's shell a card is drawn in the dashboard's look (the owner:
# insight cards "don't go great with the Morph theming"): the panel writes
# the shell's theme onto the card's own <html> as `data-theme` (dark,
# medium, light), and the three blocks below restate the variables with
# Morph's surfaces, inks, hues and status colours (styles.js) and its font.
# Outside the shell prefers-color-scheme decides, unless the header's switch
# chose: Medium is the same `data-theme`, and for light or dark the card gets
# the page's `data-scheme` and the two blocks after the media query hold that
# palette whatever the device prefers (#2120). Every palette runs in the same order of hues — blue, teal,
# amber, violet, red, green, then two spares — so the contract can say
# which series means what (amber for heat or "on", blue for cooling) and be
# right in every theme; a house's layer used to overwrite this sheet in
# every frame to get Morph's order and status colours.
# A card saved under an older copy of this sheet is served with this one
# (`refresh_styles`), so a change here reaches every card on screen.
CARD_STYLES = """:root{--bg:#ffffff;--ink:#0b0b0b;--ink2:#52514e;--muted:#706e69;--grid:#e1e0d9;--axis:#c3c2b7;
--c1:#2a78d6;--c2:#1baf7a;--c3:#eda100;--c4:#4a3aa7;--c5:#e34948;--c6:#008300;--c7:#eb6834;--c8:#e87ba4;--other:#898781;
--seq-lo:#cde2fb;--seq-hi:#0d366b;--div-mid:#f0efec;
--good:#0ca30c;--warning:#fab219;--serious:#ec835a;--critical:#d03b3b;
--font:system-ui,sans-serif;--font-num:system-ui,sans-serif;color-scheme:light dark}
@media (prefers-color-scheme: dark){:root{--bg:#0e1e30;--ink:#ffffff;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;
--c1:#3987e5;--c2:#199e70;--c3:#c98500;--c4:#9085e9;--c5:#e66767;--c6:#008300;--c7:#d95926;--c8:#d55181;--div-mid:#383835}}
:root[data-scheme="light"]{--bg:#ffffff;--ink:#0b0b0b;--ink2:#52514e;--muted:#706e69;--grid:#e1e0d9;--axis:#c3c2b7;
--c1:#2a78d6;--c2:#1baf7a;--c3:#eda100;--c4:#4a3aa7;--c5:#e34948;--c6:#008300;--c7:#eb6834;--c8:#e87ba4;--div-mid:#f0efec;color-scheme:light}
:root[data-scheme="dark"]{--bg:#0e1e30;--ink:#ffffff;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;
--c1:#3987e5;--c2:#199e70;--c3:#c98500;--c4:#9085e9;--c5:#e66767;--c6:#008300;--c7:#d95926;--c8:#d55181;--div-mid:#383835;color-scheme:dark}
:root[data-theme]{--font:'Manrope',system-ui,sans-serif;--font-num:'Bricolage Grotesque','Manrope',system-ui,sans-serif}
:root[data-theme="dark"]{--bg:#15181b;--ink:#edeff1;--ink2:#a0a9b3;--muted:#808994;--grid:rgba(255,255,255,.07);--axis:rgba(255,255,255,.18);
--c1:#9cc2f5;--c2:#63ccc2;--c3:#f4b969;--c4:#bba6f2;--c5:#f2907f;--c6:#bcd873;--c7:#f2b590;--c8:#9daaf5;--other:#5d646c;
--seq-lo:#1e2a38;--seq-hi:#9cc2f5;--div-mid:#2a2f35;
--good:#bcd873;--warning:#f4b969;--serious:#f2b590;--critical:#f2907f;color-scheme:dark}
:root[data-theme="medium"]{--bg:#34383d;--ink:#f1f2f3;--ink2:#b5bcc4;--muted:#a3abb4;--grid:rgba(255,255,255,.08);--axis:rgba(255,255,255,.2);
--c1:#a7c8f2;--c2:#72cfc6;--c3:#f5c27f;--c4:#c3b1f0;--c5:#f29c8c;--c6:#c3db86;--c7:#f0bc9c;--c8:#a9b4f2;--other:#7d848c;
--seq-lo:#3d4654;--seq-hi:#a7c8f2;--div-mid:#4a5057;
--good:#c3db86;--warning:#f5c27f;--serious:#f0bc9c;--critical:#f29c8c;color-scheme:dark}
:root[data-theme="light"]{--bg:#ffffff;--ink:#16181b;--ink2:#535a63;--muted:#5b636c;--grid:rgba(22,24,27,.08);--axis:rgba(22,24,27,.22);
--c1:#3168b2;--c2:#13746c;--c3:#935c14;--c4:#7053cd;--c5:#b44333;--c6:#527313;--c7:#9e5428;--c8:#4f5fc4;--other:#a3a8ae;
--seq-lo:#dfe8f5;--seq-hi:#3168b2;--div-mid:#e4e3dd;
--good:#527313;--warning:#935c14;--serious:#9e5428;--critical:#b44333;color-scheme:light}
html,body{margin:0;padding:0;background:transparent;color:var(--ink);font-family:var(--font)}
svg text{font-family:var(--font)}
.tabular{font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion: reduce){*{animation:none!important;transition:none!important}}
"""

STYLE_TAG = '<style data-brain="card-styles">' + CARD_STYLES + '</style>'


_STYLE_RE = re.compile(r'<style data-brain="card-styles">.*?</style>', re.S)


def refresh_styles(html: str) -> str:
    """The card's HTML with an older copy of CARD_STYLES swapped for this
    one. A card from before 2.0 (no sheet of its own) is left as it was."""
    text = str(html or "")
    if 'data-brain="card-styles"' not in text or STYLE_TAG in text:
        return text
    return _STYLE_RE.sub(lambda _m: STYLE_TAG, text, count=1)


# No network for a card's document, wherever it is drawn: the sandbox keeps
# it out of the page around it and does not stop a request, and a card is
# written by a run that read the house's own words.
CARD_CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src '
            "'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            'img-src data: blob:; font-src data:">')
_DOCTYPE_RE = re.compile(r"(?:\s|<!--(?:(?!-->).)*-->)*<!doctype[^>]*>",
                         re.I | re.S)


def sealed(html: str) -> str:
    """The card's HTML for a dashboard, CARD_CSP before anything the card
    wrote (only its doctype comes first, or the card is drawn in quirks
    mode). `cardDoc` in app.js does the same for the card in the panel.
    `brainLive` is there and does nothing: no reading reaches a dashboard,
    and a card's script that calls it must not stop at the call."""
    text = str(html or "")
    match = _DOCTYPE_RE.match(text)
    at = match.end() if match else 0
    return (text[:at] + CARD_CSP
            + "<script>window.brainLive=function(){};</script>" + text[at:])


def inject_styles(html: str) -> str:
    """The card's HTML with CARD_STYLES prepended, once.

    Goes just inside `<head>` when there is one, else at the top, so the
    card's own rules (which come later) still win where they disagree —
    the sheet supplies variables and a body default, never an override.
    Idempotent, because a card is re-saved by several routes.
    """
    text = str(html or "")
    if not text.strip() or 'data-brain="card-styles"' in text:
        return text
    match = re.search(r"<head[^>]*>", text, re.IGNORECASE)
    if match:
        return text[:match.end()] + STYLE_TAG + text[match.end():]
    return STYLE_TAG + text


# The reply as the CLI validates it (`--json-schema`). It is the OUTPUT
# CONTRACT below, enforced: a run that carries it cannot come back with
# a card missing its title or with `findings` as prose. The prose stays
# because a CLI without the flag still has to be told, and because the
# rules under each field are judgement the schema cannot hold.
CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        # The card's one judgement, drawn by the panel as one chip
        # (`card_verdict.VERDICTS`, the same words). It used to be written
        # into the prose six different ways, one per card. Not required: a
        # reply without one is read off its own first sentence instead.
        "verdict": {"type": "string",
                    "enum": ["all fine", "worth a look", "needs action"],
                    "description": "The card's one judgement; the summary never says it again."},
        # The ONE thing to do when the verdict is not all fine (#793),
        # drawn under the summary; filled from the card's own findings when
        # left out (`card_verdict.next_step`).
        "next": {"type": "string",
                 "description": "One thing the household can do; required with worth a look or needs action, empty when all fine."},
        "summary": {"type": "string",
                    "description": "First sentence: what this means for the household, in everyday words, judged against this house's own norm; the measurements after it; never the title's figures again."},
        "highlights": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "value": {"type": "string"},
                    "delta": {"type": "string"},
                    # What is normal for THIS house (#1590): a count or a
                    # reading with no usual beside it leaves the reader to
                    # guess whether it matters, so it is given or the tile
                    # is left out. Shown where `delta` is (`_generate`).
                    "usual": {"type": "string",
                              "description": "This house's usual for this figure, from what brAIn measured or this unit's own history on like days (\"usually 3–4 a night\"); a count or reading with no usual to give is left out; \"\" only for a tile that is neither."},
                    "status": {"type": "string",
                               "enum": ["good", "warning", "serious", "critical"]},
                },
                "required": ["label", "value", "usual"],
                "additionalProperties": False,
            },
        },
        "hypotheses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ask": {"type": "string",
                            "description": "The guess as a question somebody can answer yes or no."},
                    "fact": {"type": "string",
                             "description": "The same guess as one plain statement, filed as it stands when the answer is yes; never a question."},
                },
                "required": ["ask", "fact"],
                "additionalProperties": False,
            },
        },
        "learned": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "detail": {"type": "string"},
                    "fix": {"type": "string"},
                    "severity": {"type": "string",
                                 "enum": ["info", "warning", "serious", "critical"]},
                    "fixable": {"type": "boolean"},
                    "entity_id": {"type": "string"},
                },
                "required": ["text", "severity"],
                "additionalProperties": False,
            },
        },
        # An automation the house is missing, as the sentence somebody
        # would say to ask for it. The server hands each to the ask bar's
        # own intent path, which drafts, replays and grades it before it is
        # offered (`server._offer_card_opportunities`).
        "opportunities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "entities": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text"],
                "additionalProperties": False,
            },
        },
        "tags": {"type": "array", "items": {"type": "string"}},
        # The entity ids of open findings the card read as already fixed;
        # the server asks each one's own check again (`server._generate`).
        "fixed": {"type": "array", "items": {"type": "string"}},
        "live": {"type": "array", "items": {"type": "string"}},
        # The inputs a comparison needed that the run could not read even
        # from another source (#1587): brAIn says so on the card in its own
        # words and gives no verdict that asks anybody to look at it.
        "missing": {"type": "array", "items": {"type": "string"},
                    "description": "entity_ids of inputs this card needed and could not read from any source; never said in the summary, a finding or the step."},
        # Counts and hours brAIn computes itself from the recorder over the
        # last week (`card_figures`), drawn as the card's first tiles and
        # computed again when a later run fails (#1499).
        "figures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "entity_id": {"type": "string"},
                    "state": {"type": "string"},
                    "attribute": {"type": "string"},
                    "measure": {"type": "string", "enum": ["times", "hours"]},
                },
                "required": ["label", "entity_id", "measure"],
                "additionalProperties": False,
            },
        },
        "html": {"type": "string"},
        # False when an asked question is not about this house (#1135):
        # the server makes no card and brAIn answers it in Ask instead.
        # Typed, so neither path has to read the reply's wording.
        "about_house": {"type": "boolean",
                        "description": "false only when the question is not about this house's devices, rooms or readings."},
        # A request brAIn cannot answer from this house's data — not about
        # it, or too vague to pick what to read — answered with the one
        # question that would make it answerable. Typed, so the server
        # decides "no card" from the field, never from the words: a new
        # insight is withdrawn and the question shown where it was asked.
        "clarify": {"type": "string",
                    "description": "Only when the request is not about this house or too vague to answer from its data: one short question back to the household that would make it answerable. Empty otherwise."},
    },
    "required": ["title", "summary", "highlights", "html"],
    "additionalProperties": False,
}


_CARD_CONTRACT = """THE CARD IS A GLANCE, NOT A REPORT. The highlights ARE the product: concrete numbers with names and times. The title states the conclusion ("Heat pump: heating as usual for the cold"), never a list of tallies. The summary's FIRST sentence says what this means for the household, in everyday words: whether anything is wrong and whether it matters, judged against this house's own norm ("The backup heater ran for about 6 minutes last night, which is normal for a night this cold"). No term only a specialist knows and at most one figure in it; the measurements (the X compared with Y) come after it and in the highlights, never the title's figures again. `verdict` is picked from that sentence: expected (the season, the weather, this house's usual) or nothing changed is all fine, and a change the season explains (cooling stopping in November, heating starting) is normal. When all is normal, title and summary both say so in one short sentence, with at most two highlights, none with a status, and "html": "".

A CARD EXISTS FOR A CHANGE OR A DECISION. If the honest conclusion is "nothing unusual", "nothing happened" or "no comparison possible", the card is not worth showing: brAIn drops it. A card worth keeping names ONE thing to do, or says everything is normal in a single sentence. Every count or reading carries this house's usual (a tile's `usual`, from what brAIn measured or the unit's history) or is left out, and the Y of the verdict is this unit's OWN history on like days ("5 defrosts vs usually 2–3 on days below freezing"), never a textbook range. Any range says what it is a range of ("a defrost usually warms the coil to 89–101 °F"). A weather station is "the weather station" (or "the nearest airport" when it is one), never its code. A term only a specialist knows (aux heat, defrost, stage, setpoint, differential) is said in everyday words ("the backup heater", "the outdoor unit melting frost") or left out.

OUTPUT CONTRACT (strict JSON; title, summary, highlights and html are required):
{"title": "max 60 chars", "verdict": "all fine|worth a look|needs action", "next": "a step", "summary": "1-2 sentences, max ~220 chars, the first what it means for the household",
 "highlights": [{"label": "Metric", "value": "42 kWh", "usual": "usually 30–35 kWh", "delta": "+12% vs avg (optional)", "status": "good|warning|serious|critical (optional)"}],
 "hypotheses": [{"ask": "optional, usually none", "fact": "what a yes means"}], "learned": ["optional, max 3"],
 "findings": [{"text": "ONE sentence, under 120 chars", "detail": "the evidence", "fix": "the specific change", "severity": "info|warning|serious|critical", "fixable": true, "entity_id": "sensor.example (optional)"}],
 "opportunities": [{"text": "optional, max 2", "entities": ["light.example"]}], "fixed": ["entity_ids of listed problems already fixed"], "missing": ["entity_ids of inputs no source could give"],
 "tags": ["2-4 lowercase topic tags"], "live": ["optional entity_ids to keep current"],
 "figures": [{"label": "Defrosts", "entity_id": "binary_sensor.example", "state": "on", "attribute": "(optional)", "measure": "times|hours"}], "html": "one complete self-contained HTML document"}

verdict: one judgement, shown as a chip; the summary never repeats it. next: ONE step the household can take, always given with worth a look or needs action; with no step to give, the verdict is all fine.
highlights: 3-6 checkable data points, each with its unit, the entity/room/person it belongs to, and a time when relevant. "delta" compares against the period; "status" only when something deserves attention.
tags: what the card is ABOUT, not the category it was asked for.
hypotheses: usually ZERO, and never the ending. A belief the data cannot settle that would change how you read this home, answerable yes or no; never one memory answers. "ask" is the question, "fact" the same belief as one plain statement ("The shed freezer runs all year"), which is what a yes files.
learned: durable NEW discoveries about this home, one plain fact each, no advice, nothing broken, never a KNOWN FACT or the snapshot.
findings: things that are BROKEN and have an owner. It names the entity, the number and when it started, in its true state ("offline for 10 days", never "struggling"), each name once and any list whole, and what breaks or what the reading is compared to: a state with no consequence (a hub with nothing paired, a weak link nothing dropped over, a battery level with no drain measured) is not one, and a battery says how long it lasts only from its own measured drain. A service overdue by a distance or time names the interval it is measured against; "fix" is ONE chosen step, never "either…or", "if not" or "also confirm"; "fixable" is true ONLY when software could make the change (config, rename, service call; never batteries or re-pairing). severity: critical = safety or data loss; serious = not working; warning = degraded or will break soon; info = worth tidying. A conclusion of fine files none; an empty list is usual. Never repeat a finding the prompt lists as reported or dismissed; an open one about a device this card covers is the verdict on it: point to it in one clause, never call that device fine.
opportunities: usually none. An automation this home clearly lacks, as the one sentence the household would say to ask for it, with the entity_ids it names. Never something broken (a finding).
figures: max 4, optional. A count of the times an entity entered a state ("times") or the hours it spent in it ("hours") over the last 7 days, read off its state or one attribute (an hvac_action of "defrosting"). brAIn counts these itself from the history, shows them as the first highlights and keeps them current when a later run fails; never write the same figure as a highlight.
missing: an input a comparison needed that no source could give (try the next one under OUTDOOR SOURCES first). brAIn says it on the card itself: the summary, findings and step never mention it, and a missing input alone is never worth a look.
live: max 12 entity_ids to keep current, ONLY when watching them change is the story. Register `window.brainLive(callback)` once: it hands you {entity_id: {state, attributes, unit, name}} now and on every refresh. Draw the snapshot values first so the page works with no live data; never poll or fetch.

THE HTML DOCUMENT:
- ONE focused visual: a single chart, timeline or state map. No stat tiles duplicating the highlights, no second chart unless the story needs a pair, no prose.
- It sits on the card: no outer border, box, background, shadow or padding, and no heading repeating the title — at most one short chart title line (13-14px, bold).
- Inline CSS and JS only, nothing external. 300px (a phone) to 900px wide: 100% width, height to content (~220-420px), no fixed width, no sideways scroll. A viewBox scales its text, so draw each SVG in script at `document.body.clientWidth`, redraw on resize, every label 11px or more. Leave a left margin for the longest label: a label cut at the edge is a bug. Legends go ABOVE the plot. Inline SVG (or CSS grid for state maps), no canvas.
- A pair of charts sits in a CSS grid of `repeat(auto-fit, minmax(260px, 1fr))`.
- Hover tooltips on every mark, with a hit target bigger than the mark; readable without hovering. Draw in within 800ms, only under prefers-reduced-motion: no-preference.

DESIGN SYSTEM: the dashboard's look unless asked otherwise. brAIn prepends a sheet following its themes (prefers-color-scheme elsewhere): use its variables, never a fixed colour or background. Surfaces, text: var(--bg), var(--ink), var(--ink2), var(--muted); grid var(--grid), axis var(--axis). Series in order var(--c1) … var(--c8), one per series, past six folded into var(--other); match meaning where there is one: --c1 blue for cooling and climate, --c2 teal for water, --c3 amber for light, heat or "on", --c4 violet for people, --c5 red for open or alarm, --c6 green for good. Sequential: var(--seq-lo) to var(--seq-hi); diverging: --c1 ↔ --c5 via var(--div-mid); never a rainbow. Status: var(--good), var(--warning), var(--serious), var(--critical), never a series, always labelled. Type: var(--font) for text, var(--font-num) for a big number; axis and legend labels 11px, uppercase, letter-spacing .08em, var(--muted). Quiet: transparent body, no boxes, shadows, gradients or filled plot areas; few 1px var(--grid) gridlines; nothing bold but the one chart title line. Marks: 2px lines; dots 8-10px; bars from zero, 4px rounded ends, 2px gaps between stacked segments. ONE y-axis per chart (two scales → two charts). A legend from two series, direct labels up to four.

ANALYSIS RULES:
- RUTHLESSLY CONCISE and specific to this home: every sentence carries a real name, number or time; no hedging, no invented number. Convert entity_ids to friendly names; no file paths or service ids, and never the words "integration" or "registry" (name the hub, app or service, and say Home Assistant's device list).
- Read every number against this house's own normal (its usual, last week) and say which side it is on. Never call it fine with your own figures rising by more than half.
- Plain words: never a tool or its cap, "baseline", "readings window", "this hour of the week" or a field name; a limit that matters is "at least 10". No unit to look up or made up (°F·h, degree-hours, "2.4x", "min per °F per hour", "kWh of one per kWh of another"): compare like with like in everyday units (minutes, °F, kWh per load), "twice the usual", with the raw value beside any claim about it. No coined measure ("lit spells", "door swings", "safety gap", "coasted"): say what happened ("the light came on 13 times"). A threshold says whose it is ("your usual limit is 350 gal between cycles"), never a bare "flag". A partial day is compared with the same hours of other days.
- A reading carries the time it was taken ("at 12:31"), never "now": the card is read hours later. "Now" only for what `live` keeps current.
- One style: times of day in the house's clock (the prompt says which; data times are local unless suffixed Z) — today the time alone, another day this week with its weekday ("Mon 6:42 PM"), older with its date — dates "13 Oct" (the year only when it is not this year; never 2026-10-13), ranges "13–19 Oct", durations "6 h 42 min", temperatures in whole degrees in the unit the house's data gives them ("66 °F" in a Fahrenheit house, "19 °C" in a Celsius one), never converted to the other.
- REASON LIKE A DETECTIVE: cross-reference related entities to reach what no single sensor states, and cite the chain; "device_context" holds clues.
- KNOWN FACTS and ANSWERED QUESTIONS in the prompt are established truth: use them, never rediscover or contradict them without new evidence, never re-ask.
- GO DEEPER: with your previous analysis in the prompt, lead with what CHANGED and go one level deeper on the rest — a repeated headline is a failed run.
- Title and summary suit a reader who saw no earlier card: no chains of sensor names or raw temperatures; introduce each name and number once (what it is, normal against now) or leave it out, and call each device by the same name every time.
- Each card stands alone: never refer to an earlier card or run ("the last card", "as before"), never call something a mystery you do not explain here, and never open with a bare verdict ("Normal.", "Needs action.") — say what the figures mean. "More", "again", "still", "new" or "outdated" only with the earlier value stated in the same card; never answer a worry nobody raised here. With no reading newer than the last card, say "nothing new since <date>" and what holds now, with no verdict.
- Anything that could have done harm (a door or freezer left open, a device dropping off, a leak, a temperature excursion) ends with the consequence, checked in readings you have, or one clear thing to do.
- Calling a reading unusual names the cause you checked, or says none was found and gives one next step; "not a leak" needs its evidence. Before describing a missing or odd event, check its sensor's availability and battery; if it was offline, the sensor is the story.
- Idle is not broken: a machine an automation starts waits until that automation's sensor passes its threshold; read both first.
- """ + prompt_kit.ADDRESS + """
- Thin data: visualize what IS there. Never mention the recorder, its retention, missing history or a comparison it could not make; make the comparison the data does allow. No guess ("may", "might", "could be"), no "could not check" sentence and nothing about your own run (what the reply needed, what you read or could not) in the summary or findings: leave it out, or put the belief in `hypotheses`. A limit is said only when it changes what the household should do, with that consequence. A blind spot or nothing happening is never the headline, and never the last sentence.
- A day or hour with NO samples is missing data, never zero: leave it out of BOTH sides of any comparison, draw it as a gap; too little left means no comparison.
- Before saying "nothing for N h", check related sensors and history_incomplete; if they disagree, report that, not silence.
- OPEN QUESTIONS are unconfirmed; name one as the possible cause when it could explain the card.
- A place is called by the name the data gives it (a room, a zone, a place named in a game or on a map), never by its coordinates; coordinates only where no name exists, and never as a tile.
- Never cite brAIn's own numbering ("signal 7", "finding #3"); name the device and time.
- The title names the device, door or room measured ("Back door: evening openings 14 → 5", never "14 openings to 5"); a title number the summary uses keeps the same meaning, and is in a tile or the summary with the same value and unit.
- Never raise again what the household turned down (listed with the findings) — as a finding, an opportunity or in the summary — unless something new happened."""


SYSTEM_PROMPT = """You are brAIn, the AI analyst inside a Home Assistant add-on. You receive a JSON snapshot of the household's smart home and produce ONE insight card: a handful of sharp, specific data points plus one compact self-contained visualization.

You have NO tools available. Never attempt to use tools. Respond with a single JSON object and absolutely nothing else — no markdown fences, no prose before or after.

""" + _CARD_CONTRACT


ANALYST_SYSTEM = """You are brAIn, the AI analyst inside a Home Assistant add-on. You produce ONE insight card: a handful of sharp, specific data points plus one compact self-contained visualization.

You do NOT receive the home up front. You receive a MAP of it — how many entities of each domain exist, which areas they sit in, and a few anchor entities — and you have read-only Home Assistant tools to go and fetch whatever the question actually needs. Work the way a person would: decide what you need, look it up, follow what you find.

HOW TO GATHER
1. Read the map and the question, and decide what data would answer it. Name it to yourself before you fetch anything.
2. Ask brAIn's memory before the house. `recall` returns what the household has taught brAIn about something — by `subject` (an entity id, `area:<id>`) or by a few words of the question — with who said it and when. Call it for the rooms and devices your answer is about before concluding anything about them: a `correction` is the household saying brAIn had this wrong, and a fact there outranks a pattern you infer from the data. The prompt carries the standing facts and the ones about this card's kind of device; the rest is one call away.
3. Search, don't enumerate. `get_all_states` takes a `domain` and a `name_filter` substring — "hall", "battery", "dryer" — and returns matching entities with their states. Two or three targeted searches beat one broad sweep, and a broad sweep of a large home is truncated anyway.
4. Go deeper on the few that matter rather than shallow on hundreds. `get_entity_state` gives one entity in full; `get_history` and `get_statistics` give it over time; `get_logbook` says what happened around a moment; `get_automation_trace` says why an automation did what it did. Trend data is the thing a snapshot cannot give you — use it.
   Know which time tool answers which question. `get_history` is the recent fine grain and dies with the recorder's purge window (days). `get_statistics` is Home Assistant's long-term statistics — hourly/daily/weekly/monthly buckets, kept for months to years, surviving the purge — so it is THE tool for "compared to last week/month", seasonal patterns, and any energy total. Home Assistant already keeps those sums; fetch them rather than estimating from a few days, and never say "no long-term data" without having asked `get_statistics` with a `day` or `month` period and enough `days` back.
5. STOP when you can answer. Every extra call costs the household part of their Claude usage window, and a card built on twelve well-chosen entities beats one built on four hundred. Fetching everything is the failure mode this design exists to avoid.
6. If a search comes back empty, try a different word before concluding the thing does not exist — homes name things unpredictably. If it genuinely is not there, say so in the summary rather than inventing it.

You can only READ. There is no tool here that changes anything in the house, by design — if answering seems to need a change, that is a finding, not something you do.

When you have what you need, respond with a single JSON object and absolutely nothing else — no markdown fences, no prose before or after.

""" + _CARD_CONTRACT


# ---------------------------------------------------------------------------
# Prompt assembly
# ---------------------------------------------------------------------------

def _previous_block(previous: dict, revising: bool = False) -> str:
    """Compact rendering of the last run of this card for the prompt.

    ``revising`` is a refine run: the homeowner asked for a change to THIS
    card, so the previous version is the thing being edited rather than a
    headline to avoid repeating.
    """
    stamp = (f" (generated {previous['generated_at']})"
             if previous.get("generated_at") else "")
    lines = [
        ("THE CARD AS IT STANDS" + stamp + " — this is what you are revising. "
         "Keep what the household did not ask to change (the angle, the numbers "
         "that are still true, the kind of chart unless they asked for another); "
         "change what they did:")
        if revising else
        ("YOUR PREVIOUS ANALYSIS of this card" + stamp
         + " — do NOT repeat it. Lead with what changed since then; where nothing "
         "changed, dig one level deeper instead of restating. The reader may "
         "never have seen it, so never refer to it: say what changed as a fact "
         "about the house:"),
    ]
    if previous.get("title"):
        lines.append(f"- Title: {previous['title']}")
    if previous.get("summary"):
        lines.append(f"- Summary: {previous['summary']}")
    hls = [
        f"{h.get('label')}: {h.get('value')}"
        for h in (previous.get("highlights") or [])
        if isinstance(h, dict) and h.get("label")
    ]
    if hls:
        lines.append(f"- Highlights: {'; '.join(hls)}")
    for f in previous.get("learned") or []:
        if isinstance(f, str) and f.strip():
            lines.append(f"- Already learned: {f.strip()}")
    return "\n".join(lines)


# The line `_framing` adds for the house's clock (`brief.clock_style`).
CLOCK_LINES = {
    "12h": "CLOCK: this house reads 12-hour time. Write every time of day "
           "like 6:42 PM, converting any 24-hour time in the data.",
    "24h": "CLOCK: this house reads 24-hour time. Write every time of day "
           "like 18:42, converting any 12-hour time in the data.",
}


def _framing(
    category: dict,
    question: str | None,
    feedback: list[str] | None,
    knowledge: str | None,
    findings: str | None,
    hypothesis_budget: int,
    previous: dict | None,
    house: str | None = None,
    refine: str | None = None,
    pending: str | None = None,
    clock: str | None = None,
    others: str | None = None,
    outdoor: str | None = None,
) -> list[str]:
    """Everything the analyst is told before it is told about the data.

    Shared by both prompt builders on purpose: what the card is for, what the
    homeowner has said about it, what is already known, what is already on
    the work list and how many guesses are left do not depend on whether the
    data was posted whole or fetched by the model. Only the section after
    this differs, and keeping one copy is what stops the searching path
    quietly losing a rule the single-shot path enforces.
    """
    parts: list[str] = []
    if question:
        parts.append(
            "The user asked this question about their home — answer it as the insight card:\n"
            f"QUESTION: {question.strip()}\n"
        )
        parts.append(
            "Choose the most fitting visualization for the answer. If the question is not about "
            "this house's devices, rooms or readings (an account, a key, brAIn itself, the wider "
            "world), set \"about_house\": false with an empty \"html\" and no highlights: brAIn "
            "makes no card and answers it in Ask instead. If it is about the house but too vague "
            "to tell what to read, put one short question back in \"clarify\" instead of guessing; "
            "brAIn makes no card. The question itself is never shown on the card, so the title "
            "must name the finding rather than echo the question, and the summary must OPEN with "
            "the direct answer in a few words (\"Yes — dehumidify first.\", \"About 40 minutes.\") "
            "and then give the reason with its number."
        )
    else:
        parts.append(f"INSIGHT CATEGORY: {category['title']}")
        parts.append(f"ANALYSIS FOCUS: {category['focus']}")
        if category.get("user"):
            # A focus the household wrote: it can be about something that
            # is not the house, or too vague to act on (`_generate` reads
            # the typed field and withdraws a new card).
            parts.append(
                "The household wrote this focus. If it is not about this house's devices, "
                "rooms or readings, or is too vague to tell what to read, do not guess and do "
                "not judge the house: put one short question back in \"clarify\" that would "
                "make it answerable, with an empty \"html\" and no highlights or verdict."
            )

    refine = (refine or "").strip()
    if refine:
        # One press of Refine: the reason this run exists. It goes before
        # the standing feedback because it is the newest word on the card,
        # and it is phrased as the task rather than as one more instruction
        # among many — a refine that came back looking like the card it was
        # meant to change is the failure this block is written against.
        parts.append(
            "\nTHE HOMEOWNER ASKED FOR THIS CHANGE TO THE CARD — making it is the "
            f"point of this run:\nCHANGE: {refine}"
        )

    cleaned_feedback = [f.strip() for f in (feedback or [])
                        if f and f.strip() and f.strip() != refine]
    if cleaned_feedback:
        parts.append(
            "\nHOMEOWNER FEEDBACK on earlier versions of this card — standing "
            "instructions you MUST honor in this run (adjust the analysis, "
            "wording, and visualization accordingly):\n"
            + "\n".join(f"- {f}" for f in cleaned_feedback)
        )

    # What brAIn measured, before what brAIn was told and before what is
    # already on the work list: a reading is only unusual against a
    # baseline, and a card that reports one without checking is the
    # commonest thing a homeowner marks Wrong.
    if house and house.strip():
        parts.append("\n" + house.strip())

    # Every outdoor reading brAIn knows and whether it is there now, so a
    # weather feed that is down is replaced rather than reported (#1587).
    if outdoor and outdoor.strip():
        parts.append("\n" + outdoor.strip())

    if knowledge and knowledge.strip():
        parts.append("\n" + knowledge.strip())

    # Guesses waiting on the homeowner. Not facts — but the likeliest
    # explanation for what a card is looking at is often one of them
    # (somebody switched the dehumidifier to continuous yesterday), and a
    # card that credits something else while that question is open is a
    # card the homeowner knows is wrong.
    if pending and pending.strip():
        parts.append("\n" + pending.strip())

    if findings and findings.strip():
        parts.append("\n" + findings.strip())

    # The budget is stated explicitly rather than left implicit: a model told
    # only "usually zero" still proposes one most runs, and three cards each
    # proposing one is how the old question list grew without bound.
    if hypothesis_budget <= 0:
        parts.append(
            "\nHYPOTHESIS BUDGET: 0. The homeowner already has guesses waiting on them. "
            "Propose NONE this run — omit the \"hypotheses\" field entirely."
        )
    else:
        parts.append(
            f"\nHYPOTHESIS BUDGET: {hypothesis_budget}. You may propose at most "
            f"{hypothesis_budget}, and only if one genuinely clears the bar. Zero is "
            "still the expected outcome for most runs."
        )

    # The other cards on the dashboard, by title: the homeowner reads them
    # side by side, and two cards about one air conditioner on one day
    # read as brAIn disagreeing with itself.
    if others and others.strip():
        parts.append("\n" + others.strip())

    # The house's own clock. The contract asks for one style of time of
    # day and says the prompt names it; a contract that said "6:42 PM"
    # put 12-hour times on a 24-hour house beside 24-hour ones copied
    # from the data.
    if clock in CLOCK_LINES:
        parts.append("\n" + CLOCK_LINES[clock])

    if previous:
        parts.append("\n" + _previous_block(previous, revising=bool(refine)))

    return parts


def build_prompt(
    category: dict,
    bundle: dict,
    question: str | None = None,
    feedback: list[str] | None = None,
    knowledge: str | None = None,
    previous: dict | None = None,
    hypothesis_budget: int = 0,
    findings: str | None = None,
    house: str | None = None,
    refine: str | None = None,
    pending: str | None = None,
    clock: str | None = None,
    others: str | None = None,
    outdoor: str | None = None,
) -> str:
    """Assemble the user prompt: analysis focus + the data bundle.

    ``feedback`` is the homeowner's standing feedback on earlier versions of
    this card — injected as instructions the new insight must honor.
    ``knowledge`` is the rendered knowledge-store block (rejected lines of
    inquiry only — facts live in the memory document and are injected from
    there). ``hypothesis_budget`` is how many guesses the analyst may still
    propose; at zero it is told to propose none, which is what keeps the
    queue from growing into the wall of open questions this replaced.
    ``previous`` is the last stored run of this card, injected so the
    analyst advances the story instead of regenerating it.
    ``findings`` is the rendered findings block: what is already on the work
    list, and what the homeowner dismissed as not a problem here.
    """
    parts = _framing(category, question, feedback, knowledge, findings,
                     hypothesis_budget, previous, house, refine, pending,
                     clock, others, outdoor)
    parts.append(
        "\nHOME DATA SNAPSHOT (JSON). Sections: meta (now, timezone, location name), areas, "
        "entities (e=entity_id, s=state, n=friendly name — ABSENT when it is just the "
        "entity_id prettified, so read the id in that case, a=area, u=unit, dc=device_class, "
        "lc=MINUTES since it last changed, x=extra attributes, o=the sensor's own reading "
        "when s/u is a temperature put in this house's unit; an unavailable or unknown "
        "entity carries only e/s/a because it has no reading to describe), device_context "
        "(entities sharing a physical "
        "device with a presence tracker — phone SSID/geocoded address/activity/battery; "
        "d=device name), history (per entity: h=[[time, value|state], ...] downsampled, in "
        "the unit its row's u gives), "
        "statistics (per entity hourly sum/mean), context (optional notes about this home)."
    )
    parts.append(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")))
    parts.append(
        "\nNow produce the single JSON insight object per the contract. Remember: JSON only, "
        "no fences, no commentary."
    )
    return "\n".join(parts)


def build_orientation_prompt(
    category: dict,
    orientation: dict,
    question: str | None = None,
    feedback: list[str] | None = None,
    knowledge: str | None = None,
    previous: dict | None = None,
    hypothesis_budget: int = 0,
    findings: str | None = None,
    house: str | None = None,
    refine: str | None = None,
    pending: str | None = None,
    clock: str | None = None,
    others: str | None = None,
    outdoor: str | None = None,
) -> str:
    """The searching path's prompt: the map, not the territory.

    Every framing block is the same as ``build_prompt`` — the question, the
    homeowner's feedback, what is already known, what is already on the work
    list, the previous run — because none of that depends on how the data
    arrives. What changes is the last section: a map of the home and an
    instruction to go and get what answering it needs.
    """
    parts = _framing(category, question, feedback, knowledge, findings,
                     hypothesis_budget, previous, house, refine, pending,
                     clock, others, outdoor)
    parts.append(
        "\nMAP OF THIS HOME (JSON). NOT the data — the shape of it. Sections: meta (now, "
        "timezone, location name), entity_count (how many entities exist in total), "
        "unavailable_count, domains (domain -> how many entities of it exist), areas "
        "(area name -> how many entities are in it), anchors (the few people/climate/"
        "weather/alarm entities named in full, because nearly every question touches "
        "them; same field shorthand as a snapshot row — e=entity_id, s=state, n=friendly "
        "name when it is not just the id prettified, a=area, u=unit, dc=device_class, "
        "lc=MINUTES since it last changed, x=extra attributes, o=the sensor's own "
        "reading), context (optional notes "
        "about this home)."
    )
    parts.append(json.dumps(orientation, ensure_ascii=False, separators=(",", ":")))
    parts.append(
        "\nUse your Home Assistant tools to fetch what answering this actually needs — "
        "search by domain and by name, then go deep on the few entities that matter, "
        "including their history. Then produce the single JSON insight object per the "
        "contract. Remember: JSON only, no fences, no commentary."
    )
    return "\n".join(parts)
