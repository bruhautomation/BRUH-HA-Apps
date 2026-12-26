"""A day in the forecast is its high and its low, each said as such.

The line at the top of the dashboard said "tomorrow stays near 30" of a day
with a high of 52. The writer had been handed "30 °F forecast (tomorrow)", a
low with nothing to say it was one, and the check on its sentence only asks
whether the number was in what it read. So what a writer is given says high
and low (`lines`), and what it wrote is checked against the same figures
(`wrong`).

The check speaks only on positive evidence: a clause that is wholly "<day> is
near 30°", in a closed set of words (`_SHAPES`), with nothing else in it. Any
other word (a setpoint, a pool, a record, a wind chill, a room) and the clause
may be about that, so it stands. A wrong sentence missed costs little; a true
one refused is the house's line lost.

Standard library only: Morph's service, another process, loads this same file
for the figures it hands a card's writer (`brain/morph/service/dayclaims.py`).
"""
from __future__ import annotations

import datetime as dt
import re

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
KEPT_DAYS = 3
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_CLAUSE = re.compile(r"\s*(?:[,;]|\s[–—-]\s)\s*(?:(?:and|but|so|while)\s+)?|\s+(?:and|but|so|while)\s+", re.I)
_QUOTED = re.compile(r"“[^”]*”")
_NUMBER = re.compile(r"(?<![\w.])[-−]?\d+(?:\.\d+)?")
_NAMES = r"(?P<day>tomorrow|" + "|".join(DAYS) + ")"
_ABOUT = r"(?:near|around|about)"
_FIGURE = r"(?P<v>[-−]?\d{1,3}(?:\.\d+)?)"
_DEGREES = r"(?:\s?°\s?(?P<unit>[CF])?|\s+degrees)"
_STAY = r"(?:is|will\s+be|stays|will\s+stay|remains)"
_REACH = r"(?:(?:only\s+)?(?:reaches|hits)|(?:won['’]t|will\s+not)\s+(?:reach|get\s+above|rise\s+above)|tops\s+out\s+at)"
_VERB = rf"(?:(?P<reach>{_REACH})|{_STAY})(?:\s+only)?(?:\s+(?:{_ABOUT}|at))?"
_END = r"(?:\s+all\s+day)?[.!]?"
# The whole of a clause that gives a day's weather. A number with no degree
# sign counts only as "stays near 30"; "it" is the day only where the text
# opens with it.
_SHAPES = tuple(re.compile(shape + _END, re.I) for shape in (
    rf"{_NAMES}\s+{_VERB}\s+{_FIGURE}{_DEGREES}",
    rf"{_NAMES}(?:\s*:)?\s+(?:{_ABOUT}\s+)?{_FIGURE}{_DEGREES}",
    rf"{_NAMES}\s+{_STAY}\s+{_ABOUT}\s+{_FIGURE}",
    rf"{_NAMES}\s+{_STAY}\s+in\s+the\s+(?:(?:low|mid|high|upper)\s+)?(?P<decade>\d{{1,2}}0)s",
    rf"{_NAMES}['’]s\s+(?P<kind>high|low)\s+(?:{_STAY}\s+)?(?:only\s+)?(?:{_ABOUT}\s+)?{_FIGURE}{_DEGREES}",
    rf"{_NAMES}\s+the\s+(?P<kind>high|low)\s+{_STAY}\s+(?:only\s+)?(?:{_ABOUT}\s+)?{_FIGURE}{_DEGREES}",
))
_OPENING = tuple(re.compile(shape + _END, re.I) for shape in (
    rf"it\s+{_VERB}\s+{_FIGURE}{_DEGREES}\s+(?:on\s+)?{_NAMES}",
    rf"it\s+{_STAY}\s+{_ABOUT}\s+{_FIGURE}\s+(?:on\s+)?{_NAMES}",
    rf"expect\s+(?:{_ABOUT}\s+)?{_FIGURE}{_DEGREES}\s+(?:on\s+)?{_NAMES}",
))


def _date(text) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(text or "")[:10])
    except ValueError:
        return None


def kept(days, today: str) -> list[dict]:
    """The rows with both figures from ``today`` on: ``{date, low, high, unit}``."""
    out = []
    for row in days or []:
        if not isinstance(row, dict) or not _date(row.get("date")) or str(row["date"]) < str(today):
            continue
        try:
            low, high = float(row["low"]), float(row["high"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"date": str(row["date"]), "low": low, "high": high,
                    "unit": "°F" if "f" in str(row.get("unit") or "").lower() else "°C"})
    return out[:KEPT_DAYS]


def _fig(value: float) -> str:
    return f"{value:.0f}".replace("-", "−")


def _called(date: str, today: str) -> str:
    day, now = _date(date), _date(today)
    ahead = (day - now).days if day and now else -1
    return {0: "today", 1: "tomorrow"}.get(ahead, DAYS[day.weekday()].capitalize() if day else date)


def said(row: dict, today: str) -> str:
    """One day, both figures named: "tomorrow: high 52 °F, low 30 °F"."""
    return (f"{_called(row['date'], today)}: high {_fig(row['high'])} {row['unit']}, "
            f"low {_fig(row['low'])} {row['unit']}")


def lines(days, today: str) -> list[str]:
    return [said(row, today) for row in kept(days, today)]


def _rows_by_name(days, today: str) -> dict[str, dict]:
    now = _date(today)
    out: dict[str, dict] = {}
    for row in kept(days, today) if now else []:
        ahead = (_date(row["date"]) - now).days
        if ahead == 1:
            out["tomorrow"] = row
        if 0 < ahead < 7:  # "Friday" on a Friday may be either one
            out[DAYS[_date(row["date"]).weekday()]] = row
    return out


def _claim(clause: str, opens: bool) -> dict | None:
    """What a clause that gives a day's weather says, or None for any other."""
    for shape in _SHAPES + (_OPENING if opens else ()):
        m = shape.fullmatch(clause.strip())
        if m:
            got = m.groupdict()
            value = float((got.get("v") or got.get("decade")).replace("−", "-"))
            return {"day": got["day"].lower(), "lo": value, "hi": value + 9 if got.get("decade") else value,
                    "kind": (got.get("kind") or "").lower(), "reach": bool(got.get("reach")),
                    "unit": (got.get("unit") or "").upper()}
    return None


def _against(claim: dict, row: dict, *, begins: bool) -> str:
    """Why one claim is not what its day's row has, or ""."""
    tol = 3.0 if row["unit"] == "°F" else 1.5
    low, high = row["low"], row["high"]
    day = claim["day"] if claim["day"] == "tomorrow" else claim["day"].capitalize()
    figures = f"{day}'s high is {_fig(high)}° and its low {_fig(low)}°"

    def near(value) -> bool:
        return claim["lo"] - tol <= value <= claim["hi"] + tol

    if claim["unit"] and claim["unit"] != row["unit"][1:]:
        return ""
    if claim["kind"]:
        return "" if near(row[claim["kind"]]) else \
            f"it gives {day}'s {claim['kind']} as {_fig(claim['lo'])}°, and {figures}"
    if near(low) and not near(high) and high - low > 2 * tol:
        return f"it gives {day}'s low as the whole day's temperature, and {figures}"
    if claim["reach"] and begins and claim["lo"] > high + tol:
        return f"it says {_fig(claim['lo'])}° of {day}, and {figures}"
    return ""


def wrong(text: str, days, today: str) -> str:
    """Why ``text`` does not say a day's weather as the forecast has it, or
    ""."""
    rows = _rows_by_name(days, today)
    text = _QUOTED.sub("“”", str(text or "")).strip()
    for n, sentence in enumerate(_SENTENCE.split(text) if rows else ()):
        clauses = _CLAUSE.split(sentence)
        for i, clause in enumerate(clauses):
            claim = _claim(clause, n == 0 and i == 0)
            row = rows.get(claim["day"]) if claim else None
            if not row:
                continue
            # A second figure may be the other half of the day, or say what
            # the clause goes on about ("the shed is at 35° and tomorrow…").
            if not claim["kind"] and len(_NUMBER.findall(sentence)) > 1:
                continue
            why = _against(claim, row, begins=i == 0)
            if why:
                return why
    return ""


__all__ = ["kept", "lines", "said", "wrong"]
