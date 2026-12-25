#!/usr/bin/env python3
"""How warm it is outside at this house: the one figure, beside a tool's
answer about the weather.

The dashboard answers that from a live outdoor sensor first and from the
weather service only without one, and a run that read the weather entity said
another number than the card on the wall. This is the dashboard's rule
(`morph/frontend/util.js` `outsideTemp`, with its reasons), and the two are
changed together.

Standard library only: the MCP server cannot import the panel.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import time

STALE_S = 30 * 60
_GONE = ("unavailable", "unknown")
_FLAGS = re.A | re.I
_OUTDOOR = re.compile(
    r"\b(?:outside|outdoors?|exterior|external|garden|yard|porch|patio|deck"
    r"|balcony|driveway|weather)\b", _FLAGS)
_DERIVED = re.compile(
    r"\b(?:dew|feels?|apparent|chill|heat index|wet bulb|forecast|high|low"
    r"|min|max|minimum|maximum|average|mean|tomorrow|today)\b", _FLAGS)
_OUTSIDE = re.compile(r"\b(?:outside|outdoors?|exterior|external)\b", _FLAGS)

NOTE = ("How warm it is outside at this house now, the figure its dashboard "
        "shows. Say this one for here, not the weather service's temperature; "
        "a weather entity for another place keeps its own.")


def _attrs(state: dict) -> dict:
    return state.get("attributes") or {}


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _epoch(value) -> float:
    try:
        return dt.datetime.fromisoformat(
            str(value or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _words(state: dict) -> str:
    """What a sensor is called, by its name and its id."""
    return (str(_attrs(state).get("friendly_name") or "") + " "
            + state["entity_id"].split(".", 1)[1].replace("_", " "))


def _outdoor(state: dict) -> bool:
    """Whether this reads the outdoor air now, by its name."""
    attrs = _attrs(state)
    return state["entity_id"].startswith("sensor.") \
        and (attrs.get("device_class") == "temperature"
             or "°" in str(attrs.get("unit_of_measurement") or "")) \
        and bool(_OUTDOOR.search(_words(state))) \
        and not _DERIVED.search(_words(state))


def _silent(state: dict, quiet: dict) -> bool:
    """A device the panel could no longer hear when it last looked, and that
    has said nothing since: its reading is the last thing it said."""
    return bool((quiet.get("heard") or {}).get(state["entity_id"])) \
        and _epoch(state.get("last_updated")) <= float(quiet.get("at") or 0)


def outside(states: list, quiet: dict, may_see, now: float) -> dict | None:
    """`{temperature, unit, from}`, whole degrees, or None. ``quiet`` is the
    panel's feed block of that name; ``may_see`` says which entities this
    caller may be told about."""
    rows = [s for s in states if isinstance(s, dict)
            and "." in str(s.get("entity_id") or "")]
    service = next((
        s for s in rows if s["entity_id"].startswith("weather.")
        and s.get("state") not in _GONE
        and _number(_attrs(s).get("temperature")) is not None), None)
    forecast = _number(_attrs(service).get("temperature")) if service else None

    def live(state: dict) -> bool:
        value = _number(state.get("state"))
        if value is None or _silent(state, quiet):
            return False
        # Off the weather service and not moved for a while: a stopped one.
        changed = _epoch(state.get("last_changed") or state.get("last_updated"))
        return forecast is None or abs(value - forecast) <= 1 \
            or not changed or now - changed < STALE_S

    found = sorted((s for s in rows if _outdoor(s) and live(s)
                    and may_see(s["entity_id"])),
                   key=lambda s: (not _OUTSIDE.search(_words(s)), s["entity_id"]))
    if found:
        value, unit = _number(found[0]["state"]), "unit_of_measurement"
    elif service and may_see(service["entity_id"]):
        found, value, unit = [service], forecast, "temperature_unit"
    else:
        return None
    return {"temperature": math.floor(value + 0.5),
            "unit": str(_attrs(found[0]).get(unit) or "°"),
            "from": found[0]["entity_id"]}


def _quiet() -> dict:
    """The readings the panel knows are only the last thing a silent device
    said (`morph_bridge.feed`), or {}."""
    folder = os.environ.get("BRAIN_MORPH_DIR", "/config/.brain/morph")
    try:
        with open(os.path.join(folder, "feed.json"), encoding="utf-8") as fh:
            quiet = json.load(fh).get("quiet")
    except (OSError, ValueError, AttributeError):
        return {}
    return quiet if isinstance(quiet, dict) else {}


def beside(states, may_see) -> dict:
    """What a read of a weather entity adds, off every state there is; {}
    when they could not be read or nothing says how warm it is."""
    if not isinstance(states, list):
        return {}
    found = outside(states, _quiet(), may_see, time.time())
    return {"outside_now": {**found, "note": NOTE}} if found else {}
