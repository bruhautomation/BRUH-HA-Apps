"""The numbers in a check's report, by what each one says.

Whether a report grew, or is about another thing, is read off its numbers,
and they are not one kind. "Step 2" and "port 5" say WHICH thing failed: any
other number there is another fault. "3 devices" says HOW MANY: more of them
is a worse report. "71%" is a reading, which moves all day, and only a big
move is news. A date, a clock time and a length of time say nothing new by
moving.

A number in no shape known here says which thing it is about: read so, a
changed one costs a look, and read the other way it could cost a fault.
"""
from __future__ import annotations

import re

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_WHEN_RE = re.compile(
    rf"\b\d{{4}}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?\b"
    rf"|\b\d{{1,2}} {_MONTH}\b(?: \d{{4}}\b)?|\b{_MONTH} \d{{1,2}}\b(?:,? \d{{4}}\b)?"
    r"|\b\d{1,2}:\d\d(?::\d\d)?(?: ?[ap]m\b)?|\b\d{1,2} ?[ap]m\b"
    r"|\b\d+(?:[.,]\d+)?(?: |-)?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|"
    r"days?|nights?|weeks?|months?|years?)\b", re.I)
_UNIT = (r"(?: ?%| ?°[CFK]?| ?(?:kWh|Wh|kW|mW|W|kV|mV|V|mA|A|kHz|MHz|Hz|ppm|ppb|"
         r"lx|lm|hPa|mbar|kPa|Pa|psi|dBm?|kB|MB|GB|TB|Mbit/s|Mbps|kbps|mm|cm|km|"
         r"kg|ml|mL|L|m|g|km/h|mph|m/s|µg/m³|μg/m³|m³|spreads?)(?![\w/]))")
_NUM_RE = re.compile(
    r"(?P<which>\b(?:step|port|node|channel|zone|slot|line|part|code|error|number|"
    r"no\.?|id|output|input|relay|socket|bay|disk|drive|unit|trigger|action|"
    r"condition|attempt|version|item) #?|#)?"
    r"(?P<before>\b(?:reads?|reading|usual|value|against|than|from|to|"
    r"about|around|between|and|is|was) )?"
    r"(?P<n>(?<![\w.])[-\u2212+]?\d+(?:[.,]\d+)?)"
    rf"(?:(?P<unit>{_UNIT})|(?P<count> (?:of|more|others?)\b| (?:\w+ ){{0,2}}?"
    r"[a-z]{2,}s\b)|(?![\w]))"
    r"|(?P<name>\b(?=\w*\d)(?=\w*[^\W\d_])\w+)")
# A version or an address: one name, not the numbers in it.
_DOTTED_RE = re.compile(r"\b\w*\d(?:\.\d+){2,}\w*")
# How far a reading moves, as a share of the one judged, to be worse.
BIG_MOVE = 0.5


def figures(text) -> tuple[list[str], list[float], list[float]]:
    """``(which, how many, readings)``, each in the order the text has them;
    versions and addresses come first."""
    said_now = _WHEN_RE.sub(" ", str(text or ""))
    which: list[str] = [n.lower() for n in _DOTTED_RE.findall(said_now)]
    counts: list[float] = []
    readings: list[float] = []
    for m in _NUM_RE.finditer(_DOTTED_RE.sub(" ", said_now)):
        if m["name"]:
            which.append(m["name"].lower())
            continue
        said = m["n"].replace("\u2212", "-").replace(",", ".")
        if m["which"]:
            which.append(said)
            continue
        if m["unit"] or "." in said:
            readings.append(float(said))
        elif m["count"]:
            counts.append(float(said))
        elif m["before"]:
            readings.append(float(said))
        else:
            which.append(said)
    return which, counts, readings


def same_things(old, new) -> bool:
    """Whether two reports name the same step, port, code or version."""
    return figures(old)[0] == figures(new)[0]


def worse(judged, new) -> bool:
    """Whether ``new`` counts more than any report in ``judged`` (every one a
    look has seen on this row), or reads far from all of them. A number a
    judged report did not have is more too."""
    _which, counts, readings = figures(new)
    seen = [figures(text) for text in judged]
    if not seen:
        return False
    alike = [s for s in seen if len(s[1]) == len(counts)
             and len(s[2]) == len(readings)]
    if not alike:
        return bool(counts or readings)
    if any(c > max(s[1][i] for s in alike) for i, c in enumerate(counts)):
        return True
    return any(all(abs(r - s[2][i]) > BIG_MOVE * max(abs(s[2][i]), 1.0)
                   for s in alike) for i, r in enumerate(readings))
