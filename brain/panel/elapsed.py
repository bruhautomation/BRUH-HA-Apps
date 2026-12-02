"""How long, said from when it was said (1575).

A finding stays open for days, and its words were written at one moment:
"offline for about 19 days", "has not dosed for over 9 hours", "no
overflow risk tonight", "since noon yesterday". Read later they are wrong,
and a title written by one pass beside a detail written by another can give
two different lengths for one stretch.

`said_now` re-says them at display time from the moment the words were
written (`said_at`, per field), so the stored text, the key a row is
deduped and answered by, is never touched:

* a stretch that is still going on ("has been offline for 19 days", "has
  not dosed for 9 hours") is measured again to now; anything else keeps
  its length as written ("ran for 30 minutes", "has run for 30 minutes",
  "is on for 2 hours a day"). Going on is read off the clause's own verb,
  never off what the stretch is about, and a length followed by how often
  ("a day", "per cycle", "at a time") is a rate and never re-measured;
* "N hours ago" is measured again to now;
* "yesterday", "today", "tonight", "last night", "this morning" become the
  day they meant once that day has passed;
* a stretch in a title (`text`, `claim`, `headline`) and one in the detail
  that are the same stretch (within half again of each other, measured
  from the moments they were written) are said from ONE moment, the most
  precisely stated (hours over days), so the two never disagree.

A leaf, stdlib and `numfmt` only.
"""
from __future__ import annotations

import datetime as _dt
import re

import numfmt

TITLE_FIELDS = ("text", "claim", "headline")
BODY_FIELDS = ("detail", "shown_detail")
FIELDS = TITLE_FIELDS + BODY_FIELDS

_UNIT_S = {"minute": 60, "min": 60, "hour": 3600, "hr": 3600,
           "day": 86400, "week": 7 * 86400}
_QUAL = (r"about|around|roughly|nearly|almost|over|more than|at least|"
         r"just over|just under|under|less than|some|well over")
_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"(minute|min|hour|hr|day|week)s?"
# "for about 19 days", optionally restated: "for 586 hours (about 24 days)",
# "for 586 hours, about 24 days".
_FOR_RE = re.compile(
    r"\bfor\s+(?:(?P<q>" + _QUAL + r")\s+)?(?P<n>" + _NUM + r")\s+(?P<u>"
    + _UNIT + r")\b"
    r"(?P<re>\s*(?:\(\s*|,\s*)(?:(?:" + _QUAL + r")\s+)?" + _NUM + r"\s+"
    + _UNIT + r"\b\s*\)?)?", re.I)
_AGO_RE = re.compile(
    r"\b(?:(?P<q>" + _QUAL + r")\s+)?(?P<n>" + _NUM + r")\s+(?P<u>" + _UNIT
    + r")\s+ago\b", re.I)
# The one shape that says a stretch runs from a known start to now, in the
# same clause before "for": a perfect of being ("has been offline for") or a
# negative perfect ("has not dosed for", "hasn't reported for"). Anything
# else keeps its length as written: a past ("ran for"), a finished perfect
# ("has run for 30 minutes"), a present ("is on for 2 hours", which is as
# often a setting or a habit). A title's present-tense stretch is measured
# again only when it is the same stretch as one of these in the detail.
_ONGOING_RE = re.compile(
    r"\b(?:has|have)\s+(?:been|not|never)\b|\b(?:hasn't|haven't)\b", re.I)
# A length followed by how often it happens is a rate, never a stretch
# from a start: "2 hours a day", "3 hours each night", "20 minutes per
# cycle", "40 minutes at a time", "an hour daily".
_RATE_RE = re.compile(
    r"^\s*(?:(?:a|an|per|each|every)\s+\w+|at\s+a\s+time|"
    r"(?:daily|nightly|weekly|hourly|twice|once)\b|"
    r"(?:on|in)\s+(?:most|some|each|every)\b)", re.I)
# A modal or an infinitive puts the stretch ahead ("will run for 2 hours",
# "is expected to last for 3 days"): a length, never measured to now.
_AHEAD_RE = re.compile(
    r"\b(?:will|would|could|should|might|may|must|can|to|won't|next)\b",
    re.I)
_CLAUSE_END = re.compile(r"[.;:!?()]|\b(?:and|but|while|when|after|so)\b",
                         re.I)
_DAY_WORDS = {"yesterday": (-1, ""), "today": (0, ""),
              "tonight": (0, "the night of "),
              "last night": (-1, "the night of "),
              "this morning": (0, "the morning of "),
              "this afternoon": (0, "the afternoon of "),
              "this evening": (0, "the evening of "),
              "tomorrow": (1, "")}
_DAY_RE = re.compile(
    r"\b(?:(?P<pre>since|until|till|from|before|after|by)\s+)?"
    r"(?P<w>last night|this morning|this afternoon|this evening|yesterday|"
    r"today|tonight|tomorrow)\b(?!['’])", re.I)
# Two stretches are one when the longer is within this of the shorter.
SAME_STRETCH = 1.5


def _seconds(n: str, unit: str) -> float:
    unit = unit.lower()
    return float(n.replace(",", "")) * _UNIT_S.get(
        unit, _UNIT_S.get(unit.rstrip("s"), 0))


def _ongoing(text: str, start: int) -> bool:
    before = text[:start]
    cut = list(_CLAUSE_END.finditer(before))
    clause = before[cut[-1].end():] if cut else before
    return bool(_ONGOING_RE.search(clause)) and not _AHEAD_RE.search(clause)


def _stretches(text: str, said: float) -> list[dict]:
    out = []
    for m in _FOR_RE.finditer(text):
        secs = _seconds(m.group("n"), m.group("u"))
        if secs <= 0 or _RATE_RE.match(text[m.end():]):
            continue
        out.append({"kind": "for", "m": m, "secs": secs,
                    "unit": _seconds("1", m.group("u")),
                    "anchor": said - secs,
                    "ongoing": _ongoing(text, m.start())})
    for m in _AGO_RE.finditer(text):
        secs = _seconds(m.group("n"), m.group("u"))
        if secs <= 0 or _RATE_RE.match(text[m.end():]):
            continue
        out.append({"kind": "ago", "m": m, "secs": secs,
                    "unit": _seconds("1", m.group("u")),
                    "anchor": said - secs, "ongoing": True})
    return out


def _same(a: float, b: float) -> bool:
    lo, hi = sorted((max(a, 1.0), max(b, 1.0)))
    return hi / lo <= SAME_STRETCH


def _render(text: str, found: list[dict], now: float) -> str:
    for s in sorted(found, key=lambda s: s["m"].start(), reverse=True):
        m = s["m"]
        if not s["ongoing"]:
            continue
        length = numfmt.span(now - s["anchor"])
        q = f"{m.group('q')} " if m.group("q") else ""
        said = (f"for {q}{length}" if s["kind"] == "for"
                else f"{q}{length} ago")
        if m.group(0)[:1].isupper():
            said = said[:1].upper() + said[1:]
        text = text[:m.start()] + said + text[m.end():]
    return text


def _days(text: str, said: float, now: float, tz) -> str:
    try:
        then = _dt.datetime.fromtimestamp(said, tz)
        today = _dt.datetime.fromtimestamp(now, then.tzinfo)
    except (OverflowError, OSError, ValueError):
        return text
    if then.date() == today.date():
        return text

    def one(m: re.Match) -> str:
        shift, lead = _DAY_WORDS[m.group("w").lower()]
        day = numfmt.day((then + _dt.timedelta(days=shift)).timestamp(), tz,
                         now=now)
        if not day:
            return m.group(0)
        pre = m.group("pre")
        said_ = f"{pre} {lead}{day}" if pre else f"on {lead}{day}"
        if m.group(0)[:1].isupper():
            said_ = said_[:1].upper() + said_[1:]
        return said_

    return _DAY_RE.sub(one, text)


def said_now(fields: dict, said_at: dict, now: float, tz=None) -> dict:
    """The fields of ``fields`` whose words about time change when said at
    ``now``: ``{field: text}``, only those that change. ``said_at`` is
    ``{field: epoch seconds}`` — when each field's words were written."""
    found: dict[str, list[dict]] = {}
    for key in FIELDS:
        text = fields.get(key)
        said = float(said_at.get(key) or 0)
        if isinstance(text, str) and text and said > 0:
            found[key] = _stretches(text, said)
    # A title's stretch said from the detail's moment when the two are one
    # stretch: the most precisely stated (the smaller unit) decides.
    body = [s for k in BODY_FIELDS for s in found.get(k, ())]
    for key in TITLE_FIELDS:
        for s in found.get(key, ()):
            same = [b for b in body if _same(now - b["anchor"],
                                             now - s["anchor"])]
            if not same:
                continue
            best = min(same + [s], key=lambda x: x["unit"])
            ongoing = any(x["ongoing"] for x in same + [s])
            for x in same + [s]:
                x["anchor"] = best["anchor"]
                x["ongoing"] = ongoing
    out = {}
    for key in FIELDS:
        text = fields.get(key)
        said = float(said_at.get(key) or 0)
        if not isinstance(text, str) or not text or said <= 0:
            continue
        new = _days(_render(text, found.get(key, []), now), said, now, tz)
        if new != text:
            out[key] = new
    return out
