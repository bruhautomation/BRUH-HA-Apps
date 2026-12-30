"""When a reported stretch began: one start, for every sentence about it.

A check that reports something still going on (a door open, a device not
answering) works out when it began from recorded history. That one start goes
with the row (``began``), is handed to every look as the time to use, and what
a look or an investigation writes is read back against it. A draft whose length
or start disagrees is not used: the look's verdict becomes "look closer" and
the row stays, a rewrite is refused and the row keeps its rule's own words.

Read back: a length straight after what is still going on ("open for 40
minutes", "offline for 3 days", "missing for at least a week"), and a start after
"since" ("since 9:52 PM", "since Saturday", "since 7 Nov"). A rate ("2 hours a
day"), a finished run ("ran for 30 minutes"), a ratio and a sentence that denies
the state say nothing about it. In doubt a draft agrees.
"""
from __future__ import annotations

import datetime as dt
import logging
import re

import numfmt

log = logging.getLogger("brain.began")

MAX_ROWS = 4
# How far a length may be from the measured one and still say the same: a
# quarter of it, or five minutes; and a clock time, ten minutes.
SHARE = 0.25
FLOOR_S = 300.0
CLOCK_S = 600.0
# How far back a door's own history is read for its start.
HISTORY_H = 48

_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
            "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_UNITS = {"min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800,
          "month": 2629800}
_STATE = (r"\b(?:open|opened|unlocked|ajar|unavailable|offline|unreachable|"
          r"missing|gone|silent|down|(?:not|n't|stopped)\s+(?:been\s+)?"
          r"(?:answer|respond|report|send)\w*|no\s+(?:answer|pictures?|"
          r"readings?|values?|reports?))\b")
_GAP = r"(?P<gap>[^.;:!?\d]{0,30}?)"
_LONG = re.compile(
    _STATE + _GAP + r"\s*(?:\bfor\s+)?(?P<mod>(?:only|just|about|around|roughly|nearly|"
    r"almost|over|more\s+than|at\s+least)\s+)*"
    r"(?P<n>\d+(?:\.\d+)?|" + "|".join(_NUMBERS) + r")\s+"
    r"(?P<unit>min|hour|hr|day|week|month)(?:ute)?s?\b"
    r"(?!\s+(?:a|an|per|each|every|out|of)\b)", re.I)
_LEAST = re.compile(r"\b(?:over|more\s+than|at\s+least)\b", re.I)
_SINCE = re.compile(
    r"\bsince\s+(?:about\s+|around\s+|(?P<last>last)\s+|on\s+)?(?:"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])\.?m\.?\b|"
    r"(?P<h2>\d{1,2}):(?P<m2>\d{2})\b|"
    r"(?P<day>mon|tues|wednes|thurs|fri|satur|sun)day\b|"
    r"(?P<d1>\d{1,2})\s+(?P<mo1>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|"
    r"dec)[a-z]*\b|(?P<mo2>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"[a-z]*\s+(?P<d2>\d{1,2})\b(?!:))", re.I)
_DAYS = ("mon", "tues", "wednes", "thurs", "fri", "satur", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
           "oct", "nov", "dec")
_DENIED = re.compile(r"\b(?:not|never|n't|no longer|if|was|were|once)\s*$", re.I)


def row(entity_id: str, at: float, floor: bool, name: str = "",
        state: str = "") -> dict:
    """One start on a check's row. ``floor``: at the latest, so it has lasted
    at least that long."""
    return {"entity_id": entity_id, "at": int(at), "floor": bool(floor),
            "name": name, "state": state}


def clean(value) -> list[dict]:
    out = []
    for r in value if isinstance(value, list) else ():
        if (isinstance(r, dict) and type(r.get("at")) in (int, float)
                and r["at"] > 0):
            out.append(row(str(r.get("entity_id") or "")[:255], r["at"],
                           bool(r.get("floor")), str(r.get("name") or "")[:80],
                           str(r.get("state") or "")[:20]))
    return out[:MAX_ROWS]


def line(value, now: float) -> str:
    """What a look is told: the start and the length, worked out by brAIn."""
    said = []
    for r in clean(value):
        long = numfmt.span(now - r["at"])
        said.append(" ".join(x for x in (
            r["name"], r["state"] or "so",
            f"for at least {long}" if r["floor"] else
            f"since {numfmt.moment(r['at'], now=now)}, {long} ago") if x))
    return ("[measured by brAIn from history, use this and work out no other: "
            + "; ".join(said) + "]") if said else ""


def _length_agrees(stated: float, r: dict, now: float, least: bool) -> bool:
    actual = now - r["at"]
    slack = max(FLOOR_S, SHARE * actual)
    if stated > actual + slack:
        return r["floor"]           # longer than the least it can be
    return least or stated >= actual - slack


def _start_agrees(m: re.Match, r: dict, now: float, tz) -> bool:
    began = dt.datetime.fromtimestamp(r["at"], tz)
    if m["day"]:
        today = dt.datetime.fromtimestamp(now, tz).date()
        back = (today.weekday() - _DAYS.index(m["day"].lower())) % 7
        # The latest one; "since last Saturday" may be the one before it.
        for days in (back, back + 7) if m["last"] else (back,):
            said = today - dt.timedelta(days=days)
            if said == began.date() or r["floor"] and said < began.date():
                return True
        return False
    if m["h"] or m["h2"]:
        hour, minute = int(m["h"] or m["h2"]), int(m["m"] or m["m2"] or 0)
        if m["ap"]:
            hour = hour % 12 + (12 if m["ap"].lower() == "p" else 0)
        if hour > 23 or minute > 59 or now - r["at"] > 86400:
            return True             # its day is not said, so it is not read
        off = abs((hour * 60 + minute) - (began.hour * 60 + began.minute)) * 60
        return min(off, 86400 - off) <= CLOCK_S or r["floor"]
    month = _MONTHS.index((m["mo1"] or m["mo2"]).lower()) + 1
    try:
        said = began.date().replace(month=month, day=int(m["d1"] or m["d2"]))
    except ValueError:
        return True
    off = (said - began.date()).days
    return abs(off) <= 1 or r["floor"] and off < 0


def disagrees(text, value, now: float, tz=None) -> str:
    """What ``text`` says about how long it has been that the measured start
    does not bear out, or "". Several starts: one that agrees is enough, since
    a sentence may be about any of them."""
    rows, text = clean(value), " ".join(str(text or "").split())
    if not rows or not text:
        return ""
    if tz is None:
        import baselines  # noqa: PLC0415 - panel-local, a leaf
        tz = baselines.house_timezone()[0]
    for m in _LONG.finditer(text):
        if _DENIED.search(text[:m.start()]) or re.search(
                r"\b(?:after|before|when|while|because|as|so|and|but|then|"
                r"ago|since|(?:min(?:ute)?|hour|hr|day|week|month)s?)\b",
                m["gap"], re.I):
            continue
        n = m["n"].lower()
        stated = (_NUMBERS[n] if n in _NUMBERS else float(n)) \
            * _UNITS[m["unit"].lower()]
        least = bool(_LEAST.search(m.group(0)))
        if not any(_length_agrees(stated, r, now, least) for r in rows):
            return m.group(0).strip()
    for m in _SINCE.finditer(text):
        if not any(_start_agrees(m, r, now, tz) for r in rows):
            return m.group(0).strip()
    return ""


def refusal(text, value, now: float) -> str:
    """The trail's sentence for a draft that is not used, or ""."""
    try:
        said = disagrees(text, value, now)
    except Exception as exc:  # noqa: BLE001 - in doubt a draft agrees
        log.debug("could not read a draft's length: %s", exc)
        return ""
    if not said:
        return ""
    r = clean(value)[0]
    long = numfmt.span(now - r["at"])
    return (f"it said “{said}”, and history shows it began "
            + (f"at least {long} ago" if r["floor"] else
               f"{numfmt.moment(r['at'], now=now)}, {long} ago"))


def settle_look(batch: list[dict], verdicts: dict[int, dict], neutral: str,
                now: float) -> list[dict]:
    """Take back, in place, each verdict whose reason gives a length history
    does not bear out: it becomes a closer look with ``neutral`` as its reason,
    forced, so the row stays whatever that look finds. Returns trail rows."""
    trail = []
    for i, signal in enumerate(batch, 1):
        answer = verdicts.get(i) or {}
        why = refusal(answer.get("why"), signal.get("began"), now)
        if not why or answer.get("fallback"):
            continue
        verdicts[i] = {"verdict": "act" if answer.get("verdict") == "act"
                       else "investigate", "why": neutral, "forced": True}
        trail.append(_trail(signal, why))
    return trail


def _trail(signal: dict, why: str) -> dict:
    return {"kind": "look_refused", "subject": str(signal.get("subject") or ""),
            "check": str(signal.get("source") or "").removeprefix("check:"),
            "reason": f"brAIn's first answer was not used: {why}",
            "text": str(signal.get("text") or "")}


def of_case(case: dict) -> str:
    """The words of a rewrite that are about the stretch."""
    return ". ".join(str((case or {}).get(k) or "").rstrip(". ")
                     for k in ("claim", "text", "detail"))


async def open_since(session, snap: dict, ids: list[str],
                     now: float) -> dict[str, list]:
    """``{entity: [start, floor]}`` for doors, windows and locks open now. A
    sensor that dropped out and came back still open began when it opened.
    ``{}`` when the recorder did not answer: no start is given then."""
    import closures  # noqa: PLC0415 - panel-local

    stood = (snap.get("closures") or {}).get("open_since") or {}
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    try:
        got = await closures.fetch_history(
            session, ids[:30], end - dt.timedelta(hours=HISTORY_H), end)
    except Exception as exc:  # noqa: BLE001 - said by leaving it out
        log.debug("could not read since when doors are open: %s", exc)
        return {}
    out = {}
    for eid in ids[:30]:
        points = (got or {}).get(eid)
        since = closures.read_open_since(points or [], stood.get(eid))
        if since is None or not points:
            continue
        seen_shut = any(is_open is False
                        for _at, is_open in closures._reads(points))  # noqa: SLF001
        out[eid] = [since, not seen_shut]
    return out


def points(series) -> list[tuple[float, str]]:
    """Raw history rows ``[[stamp, state], ...]`` as ``(epoch, state)``,
    oldest first; rows that will not read are dropped."""
    out = []
    for row in series or ():
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        stamp = row[0]
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
            ts = float(stamp)
        else:
            try:
                when = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            ts = when.timestamp()
        out.append((ts, str(row[1] if row[1] is not None else "")))
    out.sort(key=lambda p: p[0])
    return out
