"""What the house used, and whether that is more than the week before.

"Energy and cost" is the first line of the weekly report the roadmap
asks for, and the arithmetic is the easy half. The hard half is *which
meters*, and getting it wrong produces a number nobody can tell is
wrong.

**The set of meters is Home Assistant's own, never ours.** Summing
"every sensor with `device_class: energy`" double-counts by
construction: a whole-home clamp, the solar inverter, and every smart
plug behind them all carry that class, so a house with six plugs reports
using roughly twice what it used. Nothing on screen would say so.
`energy/get_prefs` is the set the person themselves told the Energy
dashboard are their grid sources, and it is the only set anybody has
declared. Where there is no energy configuration this says **nothing at
all** rather than picking a plausible group — a fabricated total is
worse than a missing section, and a missing section is a sentence
("no energy configuration") that tells somebody exactly what to do.

**Cost is reported only where a cost STATISTIC exists.** A grid source
may instead carry a price to multiply, in which case Home
Assistant creates its own cost sensor under a derived entity id — and
guessing that id is how a report ends up quoting a number that belongs
to a different sensor. `stat_cost` or no cost.

**Both windows are seven complete days.** A partial week compared
against a full one reports a forty per cent drop that is nothing but the
calendar, on the one number in the report people will act on. The
comparison runs to local midnight and never to `now`.

**A negative day is a meter reset, not a negative amount of
electricity.** A firmware reset, a replaced meter or a purged statistic
makes a day's consumption come out below zero. The day is dropped and
the window reports itself short, because a reset week whose total looks
plausible is the failure this rule exists for.

**The recorder can answer this itself, and where it can it is asked.**
`types: ["change"]` is consumption per period, computed by the component
that owns the statistics; the cumulative `sum` is the fallback for a
core that predates it, and deriving from it costs an extra day at the
front of the fetch — the first row of any range has no predecessor and
yields nothing, so without that day the earlier window would be six days
against the later one's seven and the whole comparison would be a
one-seventh fall that is nothing but the fetch.
"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger("brain.energy")

# One week against the one before it. Seven days is what people plan by,
# and it also cancels the weekday/weekend shape that would otherwise
# dominate any shorter comparison.
WEEK_DAYS = 7
# Below this many usable days in either window there is no comparison to
# make. It is a floor on the *comparison*, not on the total: five days
# against seven is a 30% fall that is entirely the two missing days.
MIN_DAYS = 6
# A move smaller than this is not news. Meters drift, a warm week is a
# warm week, and a report that says "1% more than last week" every week
# is a report that stops being read.
MIN_CHANGE_PCT = 5.0
# Statistic ids per WebSocket call. The recorder answers a long list
# happily; this is the same courtesy `checks.snapshot` extends it.
BATCH = 100
# The unit every energy figure is asked for in, so meters that count in
# Wh, kWh and MWh can be added up and ranked beside each other.
UNIT = "kWh"


# ---------------------------------------------------------------------------
# Which meters
# ---------------------------------------------------------------------------

async def preferences(session) -> dict | None:
    """The house's own Energy dashboard configuration, or None.

    None means "I could not look" *and* "there is nothing configured" —
    both of which are reasons to say nothing about energy, and neither of
    which is a reason to invent a set of meters.
    """
    import ha_data  # noqa: PLC0415 — panel-local

    try:
        results = await ha_data._ws_commands(session, [{"type": "energy/get_prefs"}])
    except Exception as exc:  # noqa: BLE001 — a house with no energy
        # configuration answers this with an error, and that is an
        # ordinary state rather than a failure of the report.
        log.info("no energy preferences: %s", exc)
        return None
    prefs = results[0] if results else None
    return prefs if isinstance(prefs, dict) else None


def sources(prefs: dict | None) -> tuple[list[str], list[str]]:
    """`(consumption statistic ids, cost statistic ids)` from the prefs.

    Grid consumption only. Solar production, batteries, gas and water are
    each a different unit and a different sentence; reporting them as one
    total is the double-count this module exists to avoid, one level up.

    Home Assistant has kept a grid source in two shapes and both are
    read: a `flow_from` list of meters under one source, and, in current
    versions, one source per meter with the same keys on the source.
    """
    energy: list[str] = []
    cost: list[str] = []
    for src in (prefs or {}).get("energy_sources") or []:
        if not isinstance(src, dict) or src.get("type") != "grid":
            continue
        flows = src.get("flow_from")
        for flow in flows if isinstance(flows, list) else [src]:
            if not isinstance(flow, dict):
                continue
            stat = flow.get("stat_energy_from")
            if isinstance(stat, str) and stat:
                energy.append(stat)
            # `stat_cost` only. See the module docstring: a price to
            # multiply means Home Assistant made its own cost sensor
            # under an id we would have to guess.
            money = flow.get("stat_cost")
            if isinstance(money, str) and money:
                cost.append(money)
    return energy, cost


def device_sources(prefs: dict | None) -> list[str]:
    """The statistic ids of the devices the Energy dashboard measures one
    by one (`device_consumption`), for where the week's energy went
    (`weekly.energy_share`, #1324). Read off the same preferences."""
    out: list[str] = []
    for dev in (prefs or {}).get("device_consumption") or []:
        stat = dev.get("stat_consumption") if isinstance(dev, dict) else None
        if isinstance(stat, str) and stat and stat not in out:
            out.append(stat)
    return out


# ---------------------------------------------------------------------------
# The arithmetic
# ---------------------------------------------------------------------------

def midnight(now: float, tz: dt.tzinfo) -> dt.datetime:
    """Local midnight at the start of today. The end of the last full day."""
    local = dt.datetime.fromtimestamp(now, tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def windows(now: float, tz: dt.tzinfo) -> tuple[dt.datetime, dt.datetime, dt.datetime]:
    """`(two weeks ago, one week ago, local midnight)` — two equal windows.

    Subtracting a `timedelta` from an *aware* datetime is wall-clock
    arithmetic in Python, not absolute-time arithmetic, so each boundary
    lands on a local midnight and the two windows are seven calendar days
    each — 169 hours and 168 across a daylight-saving change, which is
    what makes them comparable, since a daily statistic starts at local
    midnight. Doing this in UTC, or on the epoch, would put a boundary at
    23:00 and let one window swallow an extra day's row.
    """
    end = midnight(now, tz)
    mid = end - dt.timedelta(days=WEEK_DAYS)
    return mid - dt.timedelta(days=WEEK_DAYS), mid, end


def consumption(rows: list[dict]) -> list[tuple[float, float]]:
    """Daily rows as `(start, used)` pairs.

    `change` is the recorder's own per-period consumption and is used
    wherever it is present. Where it is not, the step between two
    cumulative `sum` values is the same quantity derived — which is why
    the first row of a range yields nothing, and why the caller fetches
    one day more than it means to report.

    A negative value is a meter reset (see the module docstring) and is
    dropped rather than added, so the caller's day count falls and the
    window reports itself short.
    """
    out: list[tuple[float, float]] = []
    previous: float | None = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        start = row.get("start")
        if isinstance(start, bool) or not isinstance(start, (int, float)):
            continue
        # HA sends milliseconds over the WebSocket and seconds over some
        # REST paths. Anything past the year 5138 is the former.
        when = float(start) / 1000.0 if float(start) > 1e11 else float(start)

        moved, running = row.get("change"), row.get("sum")
        has_change = (isinstance(moved, (int, float))
                      and not isinstance(moved, bool))
        has_sum = (isinstance(running, (int, float))
                   and not isinstance(running, bool))

        if has_change:
            if float(moved) >= 0:
                out.append((when, float(moved)))
        elif has_sum and previous is not None:
            step = float(running) - previous
            if step >= 0:
                out.append((when, step))
        if has_sum:
            # Kept even where `change` answered, so a range that loses
            # the key part way through still has its predecessor.
            previous = float(running)
    return out


def total(series: dict[str, list[dict]], start: dt.datetime,
          end: dt.datetime) -> tuple[float, int]:
    """`(used, complete days)` across every meter, inside `[start, end)`.

    Days are counted as the *fewest* any one meter contributed, not the
    sum: two meters each missing a different day leave a total that is
    short on two days, and a count that averaged them would call that
    window complete.
    """
    used = 0.0
    days: int | None = None
    lo, hi = start.timestamp(), end.timestamp()
    for rows in series.values():
        inside = [(w, v) for w, v in consumption(rows) if lo <= w < hi]
        used += sum(v for _w, v in inside)
        days = len(inside) if days is None else min(days, len(inside))
    return used, days or 0


def change_pct(this: float, last: float) -> float | None:
    """How much more, as a percentage of last week. None when there is no
    denominator — a week that used nothing has no percentage, and
    reporting infinity as a number is how a report loses its reader."""
    if last <= 0:
        return None
    return (this - last) / last * 100.0


def worth_mentioning(pct: float | None) -> bool:
    return pct is not None and abs(pct) >= MIN_CHANGE_PCT


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------

async def _fetch(session, ids: list[str], start: dt.datetime,
                 end: dt.datetime) -> dict[str, list[dict]]:
    import ha_data  # noqa: PLC0415

    out: dict[str, list[dict]] = {}
    for i in range(0, len(ids), BATCH):
        results = await ha_data._ws_commands(session, [{
            "type": "recorder/statistics_during_period",
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "statistic_ids": ids[i:i + BATCH],
            "period": "day",
            "types": ["sum", "change"],
            # Without this each statistic answers in its own entity's
            # unit, and a plug counting in Wh reads a thousand times the
            # heat pump beside it. Money has no unit class and is not
            # converted.
            "units": {"energy": UNIT},
        }])
        for sid, rows in (results[0] or {}).items():
            out[sid] = rows or []
    return out


async def _units(session, ids: list[str]) -> dict[str, str]:
    """The unit each statistic is recorded in, from the recorder itself.

    Asked of the statistics metadata rather than of the entity: a
    statistic outlives the entity that produced it (an energy source can
    name one that no longer exists), and fetching every state in the
    house to read one string would be the most expensive line in the
    report.
    """
    import ha_data  # noqa: PLC0415

    try:
        results = await ha_data._ws_commands(session, [{
            "type": "recorder/list_statistic_ids", "statistic_type": "sum"}])
    except Exception as exc:  # noqa: BLE001 — a unit is a label, and a
        # number with no unit is still the number.
        log.info("could not read statistic units: %s", exc)
        return {}
    out: dict[str, str] = {}
    for row in results[0] or []:
        if not isinstance(row, dict):
            continue
        sid = row.get("statistic_id")
        unit = (row.get("display_unit_of_measurement")
                or row.get("unit_of_measurement"))
        if isinstance(sid, str) and sid in ids and unit:
            out[sid] = str(unit)[:12]
    return out


def _first_unit(units: dict[str, str], ids: list[str]) -> str:
    for eid in ids:
        if units.get(eid):
            return units[eid]
    return ""


async def week(session, now: float | None = None,
               tz: dt.tzinfo | None = None) -> dict:
    """Last week against the week before, in whatever units the house uses.

    Always answers with an `available` flag and, when it is false, a
    `reason` in words — "no energy configuration" and "the recorder had
    nothing to say" send somebody to two different places, and a bare
    absent section sends them nowhere.
    """
    import time  # noqa: PLC0415

    now = time.time() if now is None else now
    if tz is None:
        import baselines  # noqa: PLC0415
        tz, _name = baselines.house_timezone()

    prefs = await preferences(session)
    energy_ids, cost_ids = sources(prefs)
    device_ids = [d for d in device_sources(prefs)
                  if d not in energy_ids and d not in cost_ids]
    if not energy_ids:
        # No whole-house meter declared. The sensors that already measure
        # one device each are still the house's own figures, said device
        # by device and never summed (see the module docstring: a sum of
        # them is the double count). None of them either is a section the
        # report leaves out, saying which meter is missing.
        out = {"available": False,
               "reason": "no energy configuration in Home Assistant",
               "missing": MISSING_METER}
        try:
            out.update(await _metered_devices(session, prefs, now, tz))
        except Exception as exc:  # noqa: BLE001 — the section stays out
            log.info("could not read the device meters: %s", exc)
        return out

    prior_start, mid, end = windows(now, tz)
    # One fetch covering both windows: two calls could straddle a purge
    # and disagree about the same day, and the split is arithmetic. It
    # starts a day early so the `sum` fallback has a predecessor for the
    # earlier window's first day — see `consumption`.
    rows = await _fetch(session, energy_ids + cost_ids + device_ids,
                        prior_start - dt.timedelta(days=1), end)
    if not rows:
        return {"available": False,
                "reason": "the recorder has no statistics for those meters"}

    def _half(ids: list[str]) -> dict | None:
        series = {k: v for k, v in rows.items() if k in ids}
        if not series:
            return None
        this, this_days = total(series, mid, end)
        last, last_days = total(series, prior_start, mid)
        pct = (change_pct(this, last)
               if this_days >= MIN_DAYS and last_days >= MIN_DAYS else None)
        return {"this": round(this, 2), "last": round(last, 2),
                "days": this_days, "days_before": last_days,
                "change_pct": None if pct is None else round(pct, 1),
                "comparable": this_days >= MIN_DAYS and last_days >= MIN_DAYS}

    units = await _units(session, cost_ids) if cost_ids else {}
    out: dict = {"available": True, "reason": "",
                 "from": int(mid.timestamp()), "to": int(end.timestamp())}
    used = _half(energy_ids)
    if used:
        used["unit"] = UNIT
        out["energy"] = used
    money = _half(cost_ids)
    if money:
        money["unit"] = _first_unit(units, cost_ids)
        out["cost"] = money
    if "energy" not in out:
        return {"available": False,
                "reason": "the recorder has no statistics for those meters"}
    # Each device measured on its own, this week only, in the same fetch:
    # where the week's energy went, by room (`weekly.energy_share`). A
    # device short of days is left out rather than read as using less.
    each = {}
    for sid in device_ids:
        if sid not in rows:
            continue
        used_each, days_each = total({sid: rows[sid]}, mid, end)
        if days_each >= MIN_DAYS and used_each > 0:
            each[sid] = round(used_each, 3)
    if each:
        out["devices"] = each
        out["devices_unit"] = UNIT
    return out


# What a house with no energy configuration lacks, in the words of the
# screen that fixes it.
MISSING_METER = ("a grid consumption meter in Home Assistant's Energy "
                 "dashboard (Settings, Dashboards, Energy)")
ENERGY_UNITS = frozenset({"wh", "kwh", "mwh"})


async def _metered_devices(session, prefs: dict | None, now: float,
                           tz: dt.tzinfo) -> dict:
    """This week's use per device meter, for a house with no grid meter.

    The Energy dashboard's own individual devices when it lists any;
    otherwise every sensor whose long-term statistic is an energy sum
    (a smart plug's or an appliance's own kWh counter). `{}` when none
    measured enough of the week."""
    ids = device_sources(prefs)
    # Where the list came from: the household's own device list on the
    # Energy dashboard, or every energy counter in the statistics, which
    # can hold the same device twice (a plug and a meter helper on it) and
    # a whole-house counter, so its figures are never shared out.
    origin = "dashboard" if ids else "statistics"
    if not ids:
        import ha_data  # noqa: PLC0415

        results = await ha_data._ws_commands(session, [{
            "type": "recorder/list_statistic_ids", "statistic_type": "sum"}])
        for row in results[0] or []:
            if not isinstance(row, dict):
                continue
            sid = str(row.get("statistic_id") or "")
            unit = str(row.get("display_unit_of_measurement")
                       or row.get("unit_of_measurement") or "")
            if sid.startswith("sensor.") and unit.lower() in ENERGY_UNITS:
                ids.append(sid)
        ids = ids[:BATCH]
    if not ids:
        return {}
    _prior, mid, end = windows(now, tz)
    rows = await _fetch(session, ids, mid - dt.timedelta(days=1), end)
    each = {}
    for sid in ids:
        if sid not in rows:
            continue
        used, days = total({sid: rows[sid]}, mid, end)
        if days >= MIN_DAYS and used > 0:
            used = round(used, 3)
            # A second counter on the same device (a meter helper that
            # resets daily keeps the same running sum) reads the same
            # week to the watt-hour: said once.
            if origin == "statistics" and used in each.values():
                continue
            each[sid] = used
    if not each:
        return {}
    return {"devices": each, "devices_from": origin, "devices_unit": UNIT}


def progress(answer: dict | None, now: float | None = None) -> dict:
    """What the week's figures amount to, over an answer already fetched.

    Pure over `week()`'s own payload rather than fetching one: this is the
    single measurement with no store behind it, so the fetch (and the
    cache in front of it) belongs to the caller, and this stays a
    function of what came back. `None` is "nobody has asked yet".

    There is deliberately no `stale` here. Every other measurement is a
    file that can stop being rewritten; this one is computed from the
    recorder each time it is asked, so the only ways of having no answer
    are having no meters configured and having no history in them.
    """
    import time  # noqa: PLC0415 — the module has no other need of it
    import house  # noqa: PLC0415 — panel-local, one shape and one eta

    now = time.time() if now is None else now
    answer = answer if isinstance(answer, dict) else {}
    used = answer.get("energy") or {}
    days = int(used.get("days") or 0)
    common = {"unit": "days", "need": MIN_DAYS, "have": days,
              "detail": answer,
              "updated_at": int(answer.get("to") or 0) or None,
              "per_unit_s": 86400.0, "now": now}

    if not answer:
        return house.progress(
            state=house.NOT_STARTED,
            reason="the figures have not been read yet",
            summary="The week's electricity has not been read yet.",
            **common)
    if not answer.get("available"):
        reason = str(answer.get("reason") or "the figures could not be read")
        return house.progress(
            state=house.UNAVAILABLE, reason=reason,
            summary=(reason[:1].upper() + reason[1:]).rstrip(".") + ".",
            **common)
    if days >= MIN_DAYS:
        unit = used.get("unit") or "kWh"
        said = f"{used.get('this')} {unit} over {house.plural(days, 'day')}"
        pct = used.get("change_pct")
        if isinstance(pct, (int, float)):
            said += (f", {abs(pct)}% {'up' if pct > 0 else 'down'} on the "
                     "week before")
        elif not used.get("comparable"):
            said += ", with the week before too short to compare against"
        return house.progress(state=house.READY, summary=said + ".", **common)
    return house.progress(
        state=house.COLLECTING,
        reason=f"{days} of the {MIN_DAYS} complete days a week needs",
        summary=(f"{house.plural(days, 'complete day')} of electricity "
                 f"recorded of the {MIN_DAYS} a week's comparison needs."),
        **common)


__all__ = [
    "BATCH", "MIN_CHANGE_PCT", "MIN_DAYS", "WEEK_DAYS", "change_pct",
    "consumption", "midnight", "preferences", "progress", "sources", "total",
    "week", "windows", "worth_mentioning",
]
