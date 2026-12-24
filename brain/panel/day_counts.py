"""What the panel's counters add up to, for the last 30 days.

The action gate, the Resident, the safety lane and the follow-up looks each
count in a plain dict that starts at zero with the process, so an update took
"how many actions were refused" with it. Here each counter's growth is added
to today's row in one small file, on the scheduler's tick and as the panel
stops; a process killed between ticks loses the last minute.

The dicts stay where they are and stay the live figure. This only reads them.
"""
from __future__ import annotations

import os
import threading

import atomic_write

FILE = os.environ.get("BRAIN_DAY_COUNTS_FILE", "/data/day_counts.json")
KEEP_DAYS = 30

_LOCK = threading.Lock()
# What each counter stood at when it was last added in: nothing yet, in a
# process whose counters started at nothing too.
_ADDED: dict[tuple, int] = {}


def _read(for_write: bool = False) -> dict:
    data = atomic_write.read_json(FILE, for_write=for_write)
    days = data.get("days") if isinstance(data, dict) else None
    return {str(day): row for day, row in (days or {}).items()
            if isinstance(row, dict)}


def _growth(live: dict) -> dict[tuple, int]:
    """`{(source, counter): how much it grew since it was last added in}`."""
    out = {}
    for source, counters in live.items():
        for name, value in counters.items():
            grew = int(value or 0) - _ADDED.get((source, name), 0)
            if grew > 0:
                out[(source, name)] = grew
    return out


def _add(days: dict, day: str, grew: dict) -> dict:
    row = days.setdefault(day, {})
    for (source, name), n in grew.items():
        part = row.setdefault(source, {})
        part[name] = int(part.get(name) or 0) + n
    return {d: days[d] for d in sorted(days)[-KEEP_DAYS:]}


def add(live: dict, day: str) -> bool:
    """Add what `live` (`{source: {counter: total since the start}}`) grew by
    to `day` (the house's, YYYY-MM-DD). Whether anything was written."""
    with _LOCK:
        grew = _growth(live)
        # A checkout with no /data keeps nothing, as every store there.
        if not grew or not os.path.isdir(os.path.dirname(FILE) or "."):
            return False
        atomic_write.write_json(
            FILE, {"days": _add(_read(for_write=True), day, grew)})
        for key, n in grew.items():
            _ADDED[key] = _ADDED.get(key, 0) + n
        return True


def totals(live: dict, day: str) -> dict:
    """`{"since": the first day counted, source: {counter: total}}` over the
    days kept, what has not been written yet included."""
    with _LOCK:
        days = _add(_read(), day, _growth(live))
    out: dict = {"since": min(days)}
    for row in days.values():
        for source, counters in row.items():
            part = out.setdefault(source, {})
            for name, n in counters.items():
                part[name] = part.get(name, 0) + int(n or 0)
    return out


__all__ = ["FILE", "KEEP_DAYS", "add", "totals"]
