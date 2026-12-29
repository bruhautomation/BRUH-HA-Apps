"""One line in the weekly report: a box or two that suit the coming days.

BRUH Boxes holds the household's projects with the hours and cost they
planned. The report names at most two that fit the forecast, in code: the
hours are Boxes' own, the days are the forecast's, and no model chooses.

Where a box is done is read off its label, its room and its words, against
two short lists. Outdoor work needs enough dry days in a row and is never put
on a wet or snowy one. A box neither list knows ("fix the bench") may be
outdoors, so it is held to the same. With no forecast only indoor work is
named. What the last report named is left out of the next (`areas/weekly`).
"""
from __future__ import annotations

import datetime as dt
import math
import re

import textclip

MOST = 2
AHEAD_DAYS = 7
# A day's work at a project, and the most hours that suit "the coming days".
DAY_HOURS = 6
MOST_HOURS = 16
# A box planned for later than this is not for this week.
LATER_DAYS = 14
WET_CHANCE = 50
WET_MM = 1.0
FREEZING_C = 0.0
WET = frozenset({"rainy", "pouring", "snowy", "snowy-rainy", "lightning",
                 "lightning-rainy", "hail", "exceptional"})
_OUT = re.compile(
    r"\b(?:out(?:side|doors?|door)|exterior|gardens?|gardening|yards?|backyard"
    r"|lawns?|mow\w*|fenc\w+|gutters?|down ?spouts?|roof\w*|decks?|decking|patios?"
    r"|porch\w*|driveways?|hedges?|trees?|shrubs?|prun\w+|plant\w*|weed\w*"
    r"|mulch\w*|orchards?|ponds?|pools?|sheds?|greenhouses?|pergolas?|siding"
    r"|balcon\w+|terraces?|landscap\w+|leaves|chicken|coop|barn|gates?|paths?"
    r"|paving|chimneys?|sprinklers?|irrigation|solar|snow|car|bikes?)\b", re.I)
_IN = re.compile(
    r"\b(?:in(?:side|doors?|door|terior)|kitchens?|bath\w*|bedrooms?|living"
    r"|lounge|dining|hall\w*|offices?|study|closets?|pantr\w+|basements?|cellars?"
    r"|attics?|lofts?|laundry|utility|nursery|playroom|stairs?|landing"
    r"|wardrobes?|shel(?:f|ves|ving)|cupboards?|cabinets?|drawers?|carpets?"
    r"|curtains?|blinds|taps?|faucets?|sinks?|toilets?|showers?|computer|files|photos?"
    r"|paperwork)\b", re.I)


def place(box: dict) -> str:
    """``out``, ``in``, or "" when its words do not say. Outdoors wins."""
    words = " ".join(str(box.get(k) or "") for k in ("label", "area", "text", "notes"))
    return "out" if _OUT.search(words) else "in" if _IN.search(words) else ""


def _num(value) -> float:
    try:
        out = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return out if math.isfinite(out) else 0.0


def days(rows, today: dt.date, day_of, *, unit: str = "°C") -> list[dict]:
    """``[{date, wet, cold}]`` for each day from ``today`` on that the
    forecast describes, up to the first one it skips. ``rows`` have rain in
    millimetres (`occasions.metric_rows`); several rows of one day (hours,
    half days) make it wet when any of them is. ``day_of`` gives a row's day."""
    seen: dict[dt.date, dict] = {}
    for row in rows or []:
        when = day_of(row) if isinstance(row, dict) else None
        if when is None:
            continue
        day = seen.setdefault(when, {"date": when, "wet": False, "highs": [], "mm": 0.0})
        day["mm"] += _num(row.get("precipitation"))
        day["wet"] = (day["wet"] or str(row.get("condition") or "") in WET
                      or _num(row.get("precipitation_probability")) >= WET_CHANCE)
        if isinstance(row.get("temperature"), (int, float)):
            day["highs"].append(float(row["temperature"]))
    out = []
    for n in range(AHEAD_DAYS):
        day = seen.get(today + dt.timedelta(days=n))
        if day is None:
            break
        high = max(day["highs"], default=None)
        if high is not None and "f" in unit.lower():
            high = (high - 32) / 1.8
        out.append({"date": day["date"], "wet": day["wet"] or day["mm"] >= WET_MM,
                    "cold": high is not None and high <= FREEZING_C})
    return out


def _runs(ahead: list[dict]) -> list[list[dict]]:
    """The dry days above freezing, in runs."""
    out: list[list[dict]] = [[]]
    for day in ahead:
        if day["wet"] or day["cold"]:
            out.append([])
        else:
            out[-1].append(day)
    return [r for r in out if r]


def _named(day: dict) -> str:
    return f"{day['date']:%A}"


def _dry(run: list[dict], today: dt.date) -> str:
    if len(run) == 1:
        return "today is dry" if run[0]["date"] == today else f"{_named(run[0])} is dry"
    if run[0]["date"] == today:
        return f"dry through {_named(run[-1])}"
    return f"dry from {_named(run[0])} through {_named(run[-1])}"


def _due(box: dict) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(box.get("date") or "")[:10])
    except ValueError:
        return None


def _left(box: dict) -> float:
    done = min(100.0, max(0.0, _num(box.get("progress"))))
    return round(_num(box.get("hours")) * (100 - done) / 100, 1)


def _why(box: dict, ahead: list[dict], today: dt.date) -> str:
    """Why this box suits the coming days, or "" when it does not."""
    need = max(1, math.ceil(_left(box) / DAY_HOURS))
    if place(box) == "in":
        wet = [d for d in ahead if d["wet"]]
        if wet:
            return f"indoor work for {_named(wet[0])}, when it is wet"
        return "indoor work, so the weather does not matter"
    run = next((r for r in _runs(ahead) if len(r) >= need), None)
    return _dry(run, today) if run else ""


def _said(box: dict, why: str, currency: str) -> str:
    # In curly quotes: the household's own words, never spoken over.
    name = " ".join(re.sub(r"[“”`*_\[\]<>#|\\]", " ", str(box.get("text") or "")).split())
    hours, cost = _left(box), _num(box.get("cost"))
    begun = _num(box.get("progress")) > 0
    bits = []
    if hours:
        bits.append(f"{hours:g} hour{'' if hours == 1 else 's'}" + (" left" if begun else ""))
    if cost:
        money = f"{cost:,.2f}".removesuffix(".00")
        bits.append(f"{money} {currency}".strip() if currency.isalpha() or not currency
                    else f"{currency}{money}")
    said = f"“{textclip.clip(name, 80)}”"
    return said + (f" ({', '.join(bits)})" if bits else "") + f": {why}"


def line(boxes, ahead: list[dict], today: dt.date, *, before=(),
         currency: str = "") -> tuple[str, list[str]]:
    """The report's line and the ids it names, or ("", []) when no open box
    suits. ``before`` is what the last report named."""
    before = {str(b) for b in before or ()}
    fits = []
    for n, box in enumerate(boxes or []):
        if not isinstance(box, dict) or box.get("done") or not box.get("id") \
                or str(box["id"]) in before or not str(box.get("text") or "").strip() \
                or _left(box) > MOST_HOURS:
            continue
        due = _due(box)
        if due and due > today + dt.timedelta(days=LATER_DAYS):
            continue
        why = _why(box, ahead, today)
        if why:
            # What is due or begun first, then what was planned, then the
            # work the weather holds up, which cannot wait for any week.
            fits.append(((due is None, due or today, not box.get("active"),
                          not _left(box), place(box) == "in", n), box, why))
    fits.sort(key=lambda f: f[0])
    picked = fits[:MOST]
    if not picked:
        return "", []
    said = "; ".join(_said(box, why, currency) for _k, box, why in picked)
    lead = "A box" if len(picked) == 1 else "Two boxes"
    return (f"**{lead} for the coming days.** {said}.",
            [str(box["id"]) for _k, box, _w in picked])


__all__ = ["days", "line", "place"]
