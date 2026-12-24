#!/usr/bin/env python3
"""How old a reading is, said beside it.

Home Assistant keeps the last value a source gave for as long as the source
stays silent, and hands it over looking like any other: a feed that stopped
in the summer still answers in the winter. A tool's answer goes to a model
that quotes what it reads, so a reading nothing has updated for over a day
says so itself (`mark`), in the one place every run looks a state up.

Only what reports readings is marked: a lock, a switch, a door or a helper
holds its state until somebody changes it, and so does a sensor of the kinds
in `HOLDS`. A sensor that may be either (a printer that is idle, a headline)
says both: its state can still be true, and it is not news. Never an
unavailable one, which says it by itself.

Standard library only: the MCP server cannot import the panel.
"""
from __future__ import annotations

import datetime as dt
import re

DAY_S = 86400
# What reports once a day is a few minutes late some days, not a day old.
SLACK_S = 3600
DOMAINS = frozenset({"sensor", "weather", "air_quality"})
# Kinds of sensor that stand still while all is well: a battery reports weeks
# apart, a state or a price holds until it changes, a date tells its own age.
HOLDS = frozenset({"battery", "enum", "monetary", "timestamp", "date",
                   "duration"})
TOTALS = frozenset({"total", "total_increasing"})
# The attributes in which a source says when its data is from. Home Assistant
# stamps a state with when it was written, which a restart renews and a feed
# that repeats its last answer renews every few minutes; these are not.
_OWN = frozenset({
    "lastupdate", "lastupdated", "lastupdatetime", "lastupdatedat", "updated",
    "updatedat", "updatetime", "updatedtime", "lastrefresh", "lastrefreshed",
    "refreshedat", "lastfetch", "lastfetched", "fetchedat", "lastsync",
    "lastsynced", "generatedat", "asof", "dataasof", "observedat",
    "observationtime", "measuredat", "measurementtime", "timestamp"})
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _epoch(value) -> float | None:
    """A stamp as epoch seconds. A date alone is the end of that day, and a
    time without a zone is the house's own (this runs in its zone). A year 1
    or a 1970, which is how some sources write "never", is no stamp."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
    else:
        text = str(value or "").strip()
        try:
            when = dt.datetime.fromisoformat(re.sub(r"[Zz]$", "+00:00", text))
            if len(text) == 10:
                when += dt.timedelta(days=1)
            seconds = when.timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return float(seconds) if 1e9 < seconds < 1e10 else None


def _source_said(state: dict) -> float | None:
    """When the source itself says its data is from."""
    return max((t for t in (
        _epoch(v) for k, v in (state.get("attributes") or {}).items()
        if re.sub(r"[^a-z]", "", str(k).lower()) in _OWN) if t is not None),
        default=None)


def last_updated(state: dict) -> float | None:
    """When this entity's reading is from: the newest of Home Assistant's own
    stamps, or what the source says itself where that is older."""
    heard = max((t for t in (_epoch(state.get(k)) for k in (
        "last_reported", "last_updated", "last_changed")) if t is not None),
        default=None)
    return min((t for t in (heard, _source_said(state)) if t is not None),
               default=None)


def old_reading(state, now: float) -> str:
    """The sentence for a reading that is over a day old, else ""."""
    if not isinstance(state, dict):
        return ""
    attrs = state.get("attributes") or {}
    domain = str(state.get("entity_id") or "").split(".")[0]
    if (domain not in DOMAINS
            or state.get("state") in (None, "", "unavailable", "unknown")
            or str(attrs.get("device_class") or "") in HOLDS
            or str(attrs.get("state_class") or "") in TOTALS):
        return ""
    then = last_updated(state)
    if then is None or now - then <= DAY_S + SLACK_S:
        return ""
    day = dt.datetime.fromtimestamp(then)
    # A measurement, a forecast, or a source that dates its own data. Anything
    # else may be a state that simply holds.
    dated = (domain != "sensor" or attrs.get("state_class") == "measurement"
             or _source_said(state) == then)
    return (f"Not updated since {day.day} {_MONTHS[day.month - 1]} {day.year}. "
            + ("Do not give it as today's." if dated else
               "A state that holds until it changes can still be true; news, a "
               "forecast or a measurement is not today's."))


def mark(row: dict, state, now: float) -> dict:
    """``row`` with `old_reading` on it when the state it came from is old."""
    said = old_reading(state, now)
    if said:
        row["old_reading"] = said
    return row


__all__ = ["DAY_S", "DOMAINS", "HOLDS", "TOTALS", "last_updated", "mark",
           "old_reading"]
