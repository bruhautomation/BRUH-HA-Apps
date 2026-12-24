"""Per-card tag edits.

Tags are written by the model on every run — good ones ("batteries",
"left-on") are how one chip surfaces every card that found the same kind of
thing. Bad ones are noise the dashboard then filters by, and before this the
only way to lose one was to hope the next run didn't repeat it.

What is stored is a **diff, not a list**: which tags this card had removed,
and which were added by hand. Storing the final list instead would freeze
the card's tags forever — a run that discovers a battery problem could never
add "batteries" again, because the stored list would keep overriding it.
With a diff, a new tag from a new run still shows up unless it is one you
specifically threw away.

File shape: {"cards": {"<card_id>": {"hide": ["x"], "add": ["y"]}}}

Stdlib only, so the test suite can import it without the add-on runtime.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import atomic_write

TAGS_FILE = Path(os.environ.get("BRAIN_CARD_TAGS_FILE", "/data/card_tags.json"))

MAX_TAGS = 8
MAX_TAG_CHARS = 24


def clean_tag(tag: str) -> str:
    """One tag, in the only form the dashboard stores: lowercase, trimmed of
    the decoration people type ("#Batteries " → "batteries")."""
    return str(tag or "").strip().strip("#").strip().lower()[:MAX_TAG_CHARS]


_ID_SHAPED = re.compile(r"^[a-z]+[-_]\d{6,}$")


def id_shaped(tag: str) -> bool:
    """Whether a tag is an id rather than a word — `user-1790086614`."""
    return bool(_ID_SHAPED.match(clean_tag(tag)))


def slug(text: str) -> str:
    """A title as a tag: "Lev & Kaz nights" → "lev-kaz-nights"."""
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    out = ""
    for word in words:
        nxt = f"{out}-{word}" if out else word
        if len(nxt) > MAX_TAG_CHARS:
            break
        out = nxt
    return out


def clean_tags(tags) -> list[str]:
    if not isinstance(tags, list):
        return []
    out: list[str] = []
    for tag in tags:
        if not isinstance(tag, str):
            continue
        tag = clean_tag(tag)
        if tag and tag not in out:
            out.append(tag)
        if len(out) >= MAX_TAGS:
            break
    return out


def load_edits() -> dict:
    """Every card's stored edit, keyed by card id.

    Public so a caller shaping a whole dashboard reads the file once rather
    than once per card — see ``effective_tags``.
    """
    try:
        data = json.loads(TAGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    cards = data.get("cards") if isinstance(data, dict) else None
    return {k: v for k, v in cards.items() if isinstance(v, dict)} \
        if isinstance(cards, dict) else {}


_load = load_edits


def _write(cards: dict) -> None:
    atomic_write.write_store(TAGS_FILE, {"cards": cards})


def base_tags(insight: dict) -> list[str]:
    """The tags a card would carry with no edits: what the model wrote, plus
    the card's own category (or "asked" for an ad-hoc question).

    The category tag is included deliberately — it is a tag like any other on
    the filter bar, so it has to be removable like any other.
    """
    tags = [t for t in clean_tags(insight.get("tags")) if not id_shaped(t)]
    category = str(insight.get("category") or "")
    if category == "custom":
        own = "asked"
    elif id_shaped(category):
        # A category somebody made is filed under a minted id
        # ("user-1790086614"), which names nothing a person would filter
        # by. Its title does, so the chip is the title's slug.
        own = slug(str(insight.get("category_title") or ""))
    else:
        own = clean_tag(category)
    if own and own not in tags:
        tags.insert(0, own)
    return tags[:MAX_TAGS]


def effective_tags(insight: dict, edits: dict | None = None) -> list[str]:
    """What the card actually shows: base tags minus removals plus additions.

    ``edits`` lets a caller shaping many cards pass one ``load_edits()``
    result in rather than re-reading the file per card.
    """
    if edits is None:
        edits = load_edits()
    entry = edits.get(str(insight.get("id") or "")) or {}
    hide = set(clean_tags(entry.get("hide")))
    out = [t for t in base_tags(insight) if t not in hide]
    for tag in clean_tags(entry.get("add")):
        if tag not in out:
            out.append(tag)
    return out[:MAX_TAGS]


def set_tags(card_id: str, insight: dict, tags) -> list[str]:
    """Store the edit that turns this card's base tags into ``tags``.

    Returns the effective list, which equals ``tags`` — the caller can render
    it straight back without re-reading.
    """
    wanted = clean_tags(tags)
    base = base_tags(insight)
    entry = {
        "hide": [t for t in base if t not in wanted],
        "add": [t for t in wanted if t not in base],
    }
    cards = _load()
    if entry["hide"] or entry["add"]:
        cards[card_id] = {k: v for k, v in entry.items() if v}
    else:
        cards.pop(card_id, None)
    _write(cards)
    return wanted


def forget(card_id: str) -> None:
    """Drop a deleted card's tag edits so its id can't inherit them later."""
    cards = _load()
    if cards.pop(card_id, None) is not None:
        _write(cards)


# How a tag reads when it is a heading rather than a filter chip. Tags are
# stored lowercase so "HVAC" and "hvac" are one tag; a heading that said
# "Hvac" would read as a typo, so the handful of initialisms a house is
# made of are spelled the way people spell them.
_SPELLED = {
    "ac": "AC", "hvac": "HVAC", "co2": "CO₂", "ev": "EV", "tv": "TV",
    "ups": "UPS", "nas": "NAS", "led": "LED", "uv": "UV", "voc": "VOC",
    "pm25": "PM2.5", "wifi": "Wi-Fi", "zha": "ZHA", "zwave": "Z-Wave",
    "esphome": "ESPHome", "ha": "Home Assistant", "diy": "DIY",
}

# Tags that say where a card came from rather than what it is about. They
# are fine on the filter bar and say nothing as a heading: "Asked" over a
# card is the "Custom" label it replaced, in a different word.
_NOT_A_TOPIC = {"asked", "custom"}


def spell(tag: str) -> str:
    tag = clean_tag(tag)
    if tag in _SPELLED:
        return _SPELLED[tag]
    return tag.replace("-", " ").replace("_", " ").capitalize()


def eyebrow(insight: dict, tags: list[str] | None = None,
            limit: int = 3) -> str:
    """The small line over an ASKED card's title: what the card is about.

    Every asked card used to say CUSTOM there, which is where it came from
    and the one thing about it nobody needs telling. A label somebody gave
    it by hand wins; after that its topic tags, spelled as words; and only
    a card with neither falls back to saying it was asked.
    """
    named = str(insight.get("category_title") or "").strip()
    if named and named != "Custom":
        return named
    if tags is None:
        tags = effective_tags(insight)
    topics = [spell(t) for t in tags if t and t not in _NOT_A_TOPIC]
    if topics:
        return " · ".join(topics[:limit])
    return "Your question"
