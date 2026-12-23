"""Calendar days and repeats.

A box's dates are whole days, kept as YYYY-MM-DD. "Today" is the household's
day, not UTC's: the time zone is Home Assistant's (server.py sets it), so a
box finished at 9 PM in New York is finished today and not tomorrow.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UNITS = ("day", "week", "month", "year")
_ZONE: list[ZoneInfo | None] = [None]


def set_zone(name: str) -> bool:
    try:
        _ZONE[0] = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def now() -> datetime:
    return datetime.now(_ZONE[0]) if _ZONE[0] else datetime.now().astimezone()


def today() -> date:
    return now().date()


def parse(value) -> date | None:
    """A day from YYYY-MM-DD (a time after it is ignored), or None."""
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def say(value) -> str:
    """A day the way the page writes it: Jan 7, or Mar 22, 2027 in another year."""
    day = parse(value)
    if day is None:
        return "No date"
    year = "" if day.year == today().year else f", {day.year}"
    return f"{day:%b} {day.day}{year}"


def month_end(day: date) -> bool:
    return day.day == calendar.monthrange(day.year, day.month)[1]


def _months(day: date, count: int, anchor: int) -> date:
    index = day.year * 12 + day.month - 1 + count
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


def step(day: date, repeat: dict) -> date:
    """One repeat later. A monthly box due on the 31st goes to the 28th in
    February and back to the 31st in March (`day` in the rule)."""
    every, unit = int(repeat["every"]), repeat["unit"]
    anchor = int(repeat.get("day") or day.day)
    if unit == "day":
        return day + timedelta(days=every)
    if unit == "week":
        return day + timedelta(weeks=every)
    return _months(day, every * (12 if unit == "year" else 1), anchor)


def next_due(due: date | None, repeat: dict, done: date) -> date:
    """When the next one is due. `from: done` counts from the day it was
    finished. Otherwise it counts from the due date and skips the ones already
    missed, so a weekly box three weeks late comes back once, not three times."""
    if repeat.get("from") == "done" or due is None:
        return step(done, {**repeat, "day": done.day})
    following = step(due, repeat)
    while following <= done:
        following = step(following, repeat)
    return following
