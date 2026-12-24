"""The one case for what is wrong in this house's own card files: its words.

`learning` keeps a suggestion per file (what was measured, what a load
closes) and files the open ones as ONE case on brAIn's list
(`learning.sync_brain`). This module says it: a title that is the fault,
then where the card is, what a person sees there, and what Yes changes.
These sentences are code's, not a model's, and brAIn's findings store
keeps them as written (`findings_store._plain_row`).
"""
from __future__ import annotations

import collections
import re

import paths
import settings

KEY = "card-repair"
ASK = "Should brAIn make this repair now?"
# What the panel measures on a house card (util.cardFaults, missingIds):
# (the household's words with {n}, one and many, what it means for whoever
# is looking, the card rule's words, the rule).
PHONE_FAULTS = {
    "cut": ("cuts off {n}", "a line of text", "lines of text", "so part of what it says cannot be read",
            "text cut off by an ellipsis, a line clamp or a hidden overflow",
            "No line a card writes ends in an ellipsis"),
    "small": ("has {n} too small for a finger", "a button", "buttons", "so a press is easy to miss",
              "something to press under 44px", "Everything you can press is a 40px target and 44px on a phone"),
    "tiny": ("draws {n} in its diagram too small to read", "a label", "labels", "so the diagram has to be guessed at",
             "diagram labels under 12px as drawn", "A diagram's labels are 12px or larger as drawn and clear of its lines"),
    "over": ("draws {n} on its drawing's lines or bars", "a label", "labels", "so the two hide each other",
             "labels drawn on a line of the drawing or inside its bars and marks",
             "A diagram's labels are 12px or larger as drawn and clear of its lines"),
    "overlap": ("draws {n} over other words or an icon", "a line of text", "lines of text", "so neither can be read",
                "words drawn over other words or over an icon (a summary over its title, an axis label over the next)",
                "No words are drawn over other words"),
    "broken": ("shows {n} that did not load", "a picture", "pictures", "so an empty frame is in its place",
               "a picture drawn as a broken image",
               "A picture that does not load is not drawn"),
    "gone": ("points at {n} Home Assistant no longer has", "one thing", "things", "so that part of it says nothing",
             "entity ids Home Assistant has neither as a state nor in its registry (renamed or removed)",
             "An entity Home Assistant does not have is missing, not unavailable"),
}
# Wrong at any width, though a phone is where it was measured.
ANYWHERE = ("broken", "gone")
CARD_NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}\.js")
TAG_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+")
_DEFINES = re.compile(r"""customElements\.define\(\s*['"`]([a-z][a-z0-9]*(?:-[a-z0-9]+)+)['"`]""")
DETAIL_MAX = 600  # finding_requests.MORPH_DETAIL_MAX: what brAIn keeps of it


def _by_kind(rows) -> dict:
    by: dict = collections.OrderedDict()
    for r in rows or []:
        if isinstance(r, dict) and r.get("k") in PHONE_FAULTS:
            by.setdefault(r["k"], []).append(r)
    return by


def _said(k: str, n: int) -> str:
    words, one, many = PHONE_FAULTS[k][:3]
    return words.format(n=one if n == 1 else f"{n} {many}")


def names(words: list[str]) -> str:
    words = [w for w in words if w]
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else (words[0] if words else "")


def faults_said(rows: list) -> str:
    """What a card breaks on a phone, in the household's words ("cuts off a
    line of text and has 2 buttons too small for a finger")."""
    return names([_said(k, len(rs)) for k, rs in _by_kind(rows).items()])


def _does(rows: list) -> str:
    """The same for a sentence that has not said "on a phone" yet, which is
    said of what only a phone's width breaks."""
    by = _by_kind(rows)
    phone = names([_said(k, len(rs)) for k, rs in by.items() if k not in ANYWHERE])
    return names([phone and phone + " on a phone", *(_said(k, len(rs)) for k, rs in by.items() if k in ANYWHERE)])


def file_of(item: dict) -> str:
    """The house card file a suggestion is a defect in, or ""."""
    return str(item.get("card_file") or item.get("phone_card") or "")


def places(item: dict, dash: dict) -> list[dict]:
    """The cards a card-file suggestion is about as the page shows them,
    {title, room, floor}: the cards drawn by the element its file defines (or
    the one measured), each by its own name or title, else its group's label
    or its section's title. Never the file name: when no card on the page
    uses the file, its name with the extension, the joining marks and a
    closing "card" taken off, and no place."""
    name = file_of(item)
    tags = set()
    if TAG_NAME.fullmatch(str(item.get("phone_tag") or "")):
        tags.add(str(item["phone_tag"]))
    if CARD_NAME.fullmatch(name):
        try:
            tags |= set(_DEFINES.findall((paths.CARDS_DIR / name).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    out: dict = collections.OrderedDict()
    floors = (dash or {}).get("floors") or []
    for f in floors:
        for sec in f.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    inner = c.get("card") if isinstance(c.get("card"), dict) else c
                    ctype = str(inner.get("type") or "")
                    if not ctype.startswith("custom:") or ctype[7:] not in tags:
                        continue
                    said = " ".join(str(c.get("name") or inner.get("title") or inner.get("name")
                                        or g.get("label") or sec.get("title") or "").split())
                    if said:
                        # A house of one floor has no floor to name.
                        out.setdefault(said, {"title": said, "room": str(sec.get("title") or ""),
                                              "floor": str(f.get("title") or "") if len(floors) > 1 else ""})
    if out:
        return list(out.values())
    stem = re.sub(r"\.js$", "", name)
    stem = re.sub(r"(?<=\S) card$", "", " ".join(re.sub(r"[-_.]+", " ", stem).split()))
    return [{"title": stem[:1].upper() + stem[1:], "room": "", "floor": ""}] if stem else []


def _title(titles: list[str], faults: list[tuple[str, list]]) -> str:
    """The fault as a sentence. ``faults``: (card title, what was measured,
    or None for a card that does not load)."""
    one = len(titles) == 1
    who = f"The {names(titles)} card{'' if one else 's'}" if len(titles) < 4 else f"{len(titles)} cards"
    if one and titles[0].lower().endswith(" card"):
        who = f"The {titles[0]}"
    loads = [rows is not None for _, rows in faults]
    if one and not all(loads):
        return f"{who} does not load"
    if not any(loads):
        return f"{who} do not load"
    if not all(loads):
        return f"{who} do not work as they should"
    if one and len(_by_kind(faults[0][1])) < 3:
        return f"{who} {_does(faults[0][1])}"
    return f"{who} {'is' if one else 'are'} not drawn right on a phone"


def _where(place: dict) -> str:
    """"Study (Upstairs)": the room and its floor, or ""."""
    return f"{place['room']} ({place['floor']})" if place["room"] and place["floor"] else place["room"]


def _seen(rows: list | None) -> list[str]:
    """What a person sees of one card, a sentence a fault."""
    if rows is None:
        return ["It does not load, so nothing of it is on the page."]
    by = sorted(_by_kind(rows).items(), key=lambda kv: kv[0] in ANYWHERE)
    return [f"{'It also' if n else 'It' if k in ANYWHERE else 'On a phone it'} {_said(k, len(rs))}, {PHONE_FAULTS[k][3]}."
            for n, (k, rs) in enumerate(by)]


def body(items: list[dict], dash: dict) -> dict | None:
    """brAIn's one case for every open card-file defect, or None when
    nothing wrong can be said of any card: a case that only names a card
    asks for a Yes to nothing."""
    found: list[tuple[dict, list | None]] = []
    for it in items:
        rows = None if it.get("card_file") else it.get("faults") or []
        if rows is None or _by_kind(rows):
            found += [(p, rows) for p in places(it, dash)]
    # What was measured of a card that has stopped loading is not seen now.
    dead = {p["title"] for p, rows in found if rows is None}
    found = [(p, rows) for p, rows in found if rows is None or p["title"] not in dead]
    if not found:
        return None
    titles = list(collections.OrderedDict.fromkeys(p["title"] for p, _ in found))
    one = len(titles) == 1
    tab = (settings.load()["header_tabs"].get("home") or {}).get("label") or "Morph UI"
    # A file no card on the page uses by name has no room to say.
    if all(p["room"] for p, _ in found):
        first = f"{f'It is in {_where(found[0][0])}' if one else 'They are'} on the dashboard, in brAIn's {tab} tab."
    else:
        first = f"{'It is one' if one else 'They are some'} of this house's own cards for the dashboard in brAIn's {tab} tab."
    last = f"Yes has brAIn correct {'this card' if one else 'these cards'}; nothing else on the dashboard changes."
    if one:
        seen = [s for _, rows in found for s in _seen(rows)]
    else:
        seen = [f"{p['title']}{f' in {_where(p)}' if _where(p) else ''} {'does not load' if rows is None else _does(rows)}."
                for p, rows in found]
    # Whole sentences, as many as brAIn keeps, and what Yes does is one of them.
    room = DETAIL_MAX - len(first) - len(last) - 40
    kept: list[str] = []
    for s in seen:
        if len(" ".join([*kept, s])) > room:
            left = len(seen) - len(kept)
            kept.append(f"And {left} more {'thing' if one else 'card'}{' is' if left == 1 else 's are'} wrong.")
            break
        kept.append(s)
    return {"kind": "morph_case", "action": "file", "key": KEY, "case_kind": "opportunity",
            "claim": _title(titles, [(p["title"], rows) for p, rows in found]),
            "detail": " ".join([first, *kept, last]),
            "ask": ASK, "section": "", "card": "", "entity_id": "", "via": "morph"}


def item(items: list[dict], dash: dict) -> dict:
    """The suggestion a Yes on the repair case starts a Tell for: every
    file's change, one after the other."""
    titles = list(collections.OrderedDict.fromkeys(p["title"] for it in items for p in places(it, dash)))
    return {"id": KEY, "title": f"Repair the card{'s' if len(titles) > 1 else ''} {names(titles)} on the dashboard",
            "change": "\n\n".join(str(it.get("change") or "") for it in items)}
