#!/usr/bin/env python3
"""What History works out about a print beyond what was stored.

Two questions, both answered from the label document itself:

- `look`: is this the same label as that one? Two rows are two labels only
  when something a person could see on them differs.
- `own_date`: does the label carry the day it was printed, so that a reprint
  can carry today instead? A wrong date on food is worse than no button, so
  this is decided from the day of the print and never from a number that looks
  like a date, and a label holding any other date or time is left alone.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date

from render import label as label_doc
from stores.templates import SUBSTITUTED

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


# -- the same label ----------------------------------------------------------
def _words(text) -> str:
    """The text as the renderer draws it: blank ends are not ink."""
    return "\n".join(line.strip() for line in
                     str(text or "").replace("\t", " ").splitlines()).strip()


def _seen(value):
    """A tenth of a millimetre is about one dot, and History names no less."""
    if isinstance(value, float):
        return math.floor(value * 10 + 0.5) / 10
    return value


def look(raw: dict) -> str:
    """One string for every label that prints the same.

    Read through the renderer's own reading of a document, so a label an older
    release stored without its defaults, or with its fields in another order,
    is the label it always was. A text box with no words prints nothing and is
    not counted, and a name that only repeats the label's first words is no
    name.
    """
    try:
        label = label_doc.Label.from_dict(raw).as_dict()
    except (label_doc.LabelError, AttributeError, TypeError, ValueError):
        return json.dumps(raw, sort_keys=True, default=str)
    elements = []
    for element in label["elements"]:
        props = dict(element["props"])
        if "text" in props:
            props["text"] = _words(props["text"])
            if not props["text"]:
                continue
        # Spacing is a ratio and not a length, so it is not rounded.
        elements.append({**{k: _seen(v) for k, v in element.items()},
                         "props": {k: v if k == "line_spacing" else _seen(v)
                                   for k, v in props.items()}})
    first = next((" ".join(e["props"]["text"].split()) for e in elements
                  if e["type"] == "text"), "")
    name = label["name"].strip()[:80]
    return json.dumps({**label, "name": "" if name == first[:80] else name,
                       "length_mm": _seen(label.get("length_mm", 0.0)),
                       "elements": elements}, sort_keys=True)


# -- the day it was printed --------------------------------------------------
def _written(day: date) -> dict[str, str]:
    """A day in each way this looks for it, by a name for the way.

    `{{date}}` writes the first. The rest name the month, as the README's own
    automation does, so none can be read as another day. 12/3 can, and is not
    here.
    """
    month, year = MONTHS[day.month - 1], day.year
    ways = {"iso": day.isoformat()}
    for size, name in (("short", month[:3]), ("long", month)):
        ways[f"{size} dmy"] = f"{day.day} {name} {year}"
        ways[f"{size} mdy"] = f"{name} {day.day}, {year}"
        ways[f"{size} md y"] = f"{name} {day.day} {year}"
        ways[f"{size} dm"] = f"{day.day} {name}"
        ways[f"{size} md"] = f"{name} {day.day}"
    return ways


# What stands where the print's own date was, while the rest is read: one for
# a date with its year and one for a date without.
WHOLE, NO_YEAR = "\x00", "\x01"
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
          r"|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_JOIN = r"[ ,'’–—&-]*(?:to|and|through)?[ ]*"
# Anything else that may be a date or a time. It withholds the button, so it
# errs towards seeing one: a fraction read as a date costs a trip to Edit.
OTHER_DATE = re.compile("|".join((
    r"\d{1,4}\s?[/-]\s?\d{1,2}(?!\d)",                 # 1/3, 01-03-27, 2027-01
    r"\d{1,4}\.\s?\d{1,2}\.",                          # 3.1. and 3.1.2027
    r"(?<!\d)(?:\d{6}|\d{8})(?!\d)",                   # 030127, 20270103
    r"(?<!\d)20\d\d(?!\d)",                            # a year on its own
    rf"\d(?:st|nd|rd|th)?\.?\s*(?:of\s+)?{_MONTH}\b",  # 3 Jan
    rf"\b{_MONTH}\.?\s*\d",                            # Jan 3
    rf"\b(?:by|before|until|end)\s+(?:of\s+)?{_MONTH}\b",
    r"\b(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\b",
    r"\d\s?[:h]\s?\d\d(?!\d)",                         # 14:05
    r"\d\s?[ap]\.?m\b",                                # 2 pm
    rf"\d{_JOIN}{NO_YEAR}|{NO_YEAR}{_JOIN}\d",         # 20-23 Dec, 23 Dec 26
    rf"\d\s*[–—-]\s*{WHOLE}|{WHOLE}\s*[–—-]\s*\d",
    # The print's own day written as the last day it is good: today is not.
    rf"\b(?:by|before|until|till|bbe?|exp\w*)\b(?:[^\n]*|\W*)[{WHOLE}{NO_YEAR}]",
)), re.IGNORECASE)


def redate(label: dict, printed: date, today: date) -> tuple[dict, str, str] | None:
    """`label` with `today` wherever it has `printed`, and the date as it was
    written and as it is now. None when it does not carry that day, or when it
    holds any other date or time, which would be left from the old print."""
    old, new = _written(printed), _written(today)
    # Short names first, so "May" stays short beside another month.
    ways = {}
    for way, said in old.items():
        ways.setdefault(said, way)
    own = re.compile(r"(?<![\w/.+–—-])(?:"
                     + "|".join(re.escape(s) for s in sorted(ways, key=len, reverse=True))
                     + r")(?![\w/+–—-])(?!\.\w)")
    found: list[str] = []

    def mark(match: re.Match) -> str:
        found.append(match.group())
        return WHOLE if str(printed.year) in match.group() else NO_YEAR

    def swap(text) -> str:
        return own.sub(lambda match: new[ways[match.group()]], str(text or ""))

    elements = []
    for element in label.get("elements") or []:
        props = dict(element.get("props") or {})
        for key in SUBSTITUTED:
            if key in props:
                if OTHER_DATE.search(own.sub(mark, str(props[key] or ""))):
                    return None
                props[key] = swap(props[key])
        elements.append({**element, "props": props})
    if not found:
        return None
    dated = {**label, "elements": elements}
    if label.get("name"):
        dated["name"] = swap(label["name"])
    return dated, found[0], new[ways[found[0]]]


def redated(entry, today: date | None = None) -> tuple[dict, str, str] | None:
    """`redate` for a stored print, on the clock `{{date}}` is written from.
    One printed today already says today, and an exact reprint says the day of
    an earlier print, so the day it happens to match is some other date."""
    today = today or date.today()
    printed = date.fromtimestamp(entry.at)
    copied = entry.source == "reprint" and not entry.dated
    return None if copied or printed == today else redate(entry.label, printed, today)


def rows(entries) -> list[dict]:
    """The prints as the History tab reads them."""
    out = []
    for entry in entries:
        dated = redated(entry)
        out.append({**entry.as_dict(), "look": hashlib.sha256(look(entry.label).encode()).hexdigest()[:16],
                    "own_date": {"printed": dated[1], "today": dated[2]}
                    if dated else None})
    return out
