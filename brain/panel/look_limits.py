"""What a look need not be spent on: a reading an automation is holding near its
limit, and how often ordinary changes are looked at from what those looks
came to.
"""
from __future__ import annotations

import math

import resident

# What an automation holds a temperature or a humidity with, by kind of
# entity. A lamp or a siren it turns on at a limit is an alarm.
CONTROL_DOMAINS = frozenset({"switch", "climate", "fan", "humidifier",
                             "water_heater"})


def controllers_of(automations, house) -> dict[str, list[dict]]:
    """``{sensor: [{"alias", "rule", "limit", "acts"}]}`` — `drivers_of`
    read from the sensor's side: the limits an automation compares it with
    (`shadow.limits_in`: a number, or the helper holding one), the
    automation's own entity, and what it switches when one is crossed."""
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    real = {str(r.get("id")): str(r.get("entity_id"))
            for r in house.entities if r.get("id") and r.get("entity_id")}
    on_device: dict[str, list[str]] = {}
    for r in house.entities:
        if r.get("device_id") and r.get("entity_id"):
            on_device.setdefault(str(r["device_id"]), []).append(
                str(r["entity_id"]))
    out: dict[str, list[dict]] = {}
    for cfg in automations or ():
        if not isinstance(cfg, dict):
            continue
        limits = shadow.limits_in(cfg, real)
        if not limits:
            continue
        acts: set[str] = set()
        for call in shadow.would_do(cfg):
            domain = str(call.get("service") or "").split(".", 1)[0]
            found = [real.get(str(e), str(e))
                     for e in call.get("entity_id") or ()]
            if not found:
                named = call.get("device_id") or ()
                found = [e for d in ([named] if isinstance(named, str)
                                     else named)
                         for e in on_device.get(str(d), ())
                         if e.startswith(f"{domain}.")]
            acts.update(e for e in found
                        if e.split(".", 1)[0] in CONTROL_DOMAINS)
        if not acts:
            continue
        rule = house.automation_entity(str(cfg.get("id") or ""))
        alias = str(cfg.get("alias") or cfg.get("id") or "an automation")[:80]
        for sensor, held_to in limits:
            out.setdefault(sensor, []).append({
                "alias": alias, "rule": rule, "limit": held_to,
                "acts": sorted(acts)})
    return out


def held_for(series, holds, now: float) -> float:
    """How long, in seconds, a reading has been ``holds(value)`` without a
    break up to ``now``, over its raw history (`_points`' rows, the state
    at the window's start first). A row that is not a number is a gap in
    the record, not the reading going back."""
    since = None
    for stamp, state in resident._points(series):
        try:
            value = float(state)
        except ValueError:
            continue
        if not math.isfinite(value):
            continue
        since = (stamp if since is None else since) if holds(value) else None
    return max(0.0, now - since) if since is not None else 0.0


# A reading is cycling around a limit when it crossed it both ways inside
# this long: a fridge does in an hour or two, a fermenting tank in several.
CYCLE_S = 12 * 3600.0


def cycles(series, limit: float) -> bool:
    """Whether a reading went over ``limit`` and back (or under and back)
    in its raw history: what being held there looks like. One on its way
    past a limit for the first time has crossed it once or not at all."""
    sides = []
    for _stamp, state in resident._points(series):
        try:
            value = float(state)
        except ValueError:
            continue
        if math.isfinite(value) and (not sides or sides[-1] != (value > limit)):
            sides.append(value > limit)
    return len(sides) >= 3


# How often a look at ordinary changes is made, from what those looks came
# to over the ledger's days: every `RESIDENT_LOOK_S` while they lead to
# `LOOKS_FULL_YIELD` confirmed cards per hundred, down to `LOOKS_FLOOR` a day
# when they lead to none. Not before there is a week of them to read.
LOOKS_FLOOR = 40
LOOKS_FULL_YIELD = 2.0
LOOKS_MIN_DAYS = 7
LOOKS_MIN = 100


def look_every(interval_s: float, came_to: dict) -> float:
    """Seconds between looks at ordinary changes (`Ledger.ordinary`)."""
    interval_s = max(1.0, float(interval_s))
    looks = int(came_to.get("looks") or 0)
    if looks < LOOKS_MIN or int(came_to.get("days") or 0) < LOOKS_MIN_DAYS:
        return interval_s
    earned = min(1.0, 100.0 * int(came_to.get("confirmed") or 0) / looks
                 / LOOKS_FULL_YIELD)
    a_day = max(LOOKS_FLOOR, earned * 86400.0 / interval_s)
    return max(interval_s, 86400.0 / a_day)
