"""What is normal for this house, per entity, per hour of the week.

"Unusual" is the word behind most of what people want a smart home to
notice — water running at night, a freezer drifting, a boiler on for
twice as long as it usually is — and until there is a number behind it,
every rule that uses it is a threshold somebody guessed. This turns it
into arithmetic: for each numeric entity, what it normally reads at this
hour of this day of the week, and how far it normally strays.

Five decisions shape what is here.

**The bucket is an hour of the week, in the HOUSE's timezone.** A day of
the week matters (a weekday 7am is not a Sunday 7am) and so does the
local hour — UTC would smear every household's morning across two
buckets and move it twice a year. The timezone comes from the cache
`run.sh` writes; a house whose timezone cannot be read gets UTC and says
so, rather than silently bucketing somebody's evening as their morning.

**Spread is the median absolute deviation, not the standard deviation.**
One enormous reading — a meter that spiked when the oven came on — sets a
standard deviation wide enough to swallow everything that follows, so the
band it draws is a band nothing can ever fall outside. The MAD is the
same measurement with that reading outvoted.

**A sensor that never moves has no spread, and dividing by it makes every
change an emergency.** A thermostat's setpoint sits at 20.0 for weeks;
its MAD is zero, and 20.5 is then infinitely unusual. So the spread has a
floor, relative to the reading's own size, and an entity whose whole
history is one value is reported as having no useful baseline at all
rather than as one that is exquisitely sensitive.

**A bucket with too few samples says nothing.** Four weeks of history
gives four samples per hour-of-week bucket at best, and a house that has
been up for six days has one. `MIN_SAMPLES` is what stops "unusual" from
meaning "I have seen this hour twice".

**Nothing here decides anything.** It answers "how far outside its own
normal is this", in units of that entity's own spread, and the checks and
the model decide what is worth saying. A baseline that also raised alarms
would be two rules in one place, and the threshold would be invisible.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time

log = logging.getLogger("brain.baselines")

STORE = os.environ.get("BRAIN_BASELINE_FILE", "/data/baselines.json")
TZ_CACHE = os.environ.get("BRAIN_TZ_CACHE",
                          "/config/.brain/cache/ha_timezone")

# Four weeks: enough for four samples in every hour-of-week bucket, and
# short enough that a house that changed in the spring is not being
# measured against its winter.
HISTORY_DAYS = 28
# Below this many samples a bucket is an anecdote, not a normal.
MIN_SAMPLES = 3
# The floor under a bucket's spread, as a fraction of its own median. A
# reading that never moves would otherwise make every change infinite.
MIN_SPREAD_FRACTION = 0.02
# And an absolute floor, for a reading whose median is zero (a power
# meter at night, a rain gauge). Without it, 0.0 ± 0 has the same
# problem in a different disguise.
MIN_SPREAD_ABS = 1e-6
# An entity whose entire history is one value has no baseline worth
# having. Reported as such rather than as one that is very sensitive.
FLAT_MAD_FRACTION = 0.0
# A reading that moves in STEPS (a forecast at 1% that steps to 5%, an
# index quantised to halves) has more than half its readings on one value,
# so its MAD is zero and the spread fell to the fractional floor — 0.02 of
# a percent — and a step it takes every few days came out as "200 times
# its normal variation". Its spread is the size of its steps instead: the
# median distance of the readings that are NOT on the resting value, once
# it has stepped at least this many times. Fewer is an outlier, not a
# step size, and one outlier may not set the band.
MIN_STEP_MOVES = 3
# A reading that only ever takes whole values — a count of events that
# resets each evening, a setpoint, a humidity sensor that reports integers
# — cannot move by less than one of its steps. Its hourly means are mostly
# exactly whole, and the few that are not are hours it stepped in partway
# through (1.0167, 0.9833), so a step size measured off those came out at
# 0.02 and a reading of 2 against a usual 1 was "50 spreads" out (#349).
# Past this share of whole-valued readings, with at least two different
# whole values among them, the smallest gap between those values is the
# floor under every spread it has.
WHOLE_SHARE = 0.5
# An hour of the week has at most four samples in a four-week window, and
# four samples that happened to agree say little about how far it strays:
# an hour at 0.55 between neighbours at 7.7 and 9.6 made almost any reading
# look far out (#335). An hour whose spread is under this fraction of the
# hours either side of it borrows theirs; one with no neighbour measured
# borrows the whole history's.
NEIGHBOUR_HOURS = 2
NEIGHBOUR_RATIO = 1 / 3
# Past this a baseline describes a house that may have changed.
STALE_DAYS = 10.0
# One statistics call per batch; the same bound the checks snapshot uses,
# for the same reason — a Pi answers a batch comfortably and a thousand
# ids at once is a request that times out.
BATCH = 50
# 28 days of hourly rows is 672 per entity. The cap is on entities, not
# rows: the fetch is nightly and local, but a house with two thousand
# numeric sensors should not turn it into a five-minute pass.
MAX_ENTITIES = 400
# What a slot under that cap may be spent on, decided BEFORE the cap.
# `measurement` is the one state class whose statistics carry a `mean` —
# a `total`/`total_increasing` meter has a `sum` and nothing to bucket,
# so asking about one comes back empty — and the only one any reader
# judges (`checks/baseline.eligible`). Diagnostic and config entities are
# the settings pages' signal strengths and uptimes, which every reader
# skips too. Capping first and filtering after spent the slots
# alphabetically on rows that could never be measured or read, so on a
# big house `sensor.upstairs_*` and `sensor.water_*` were never asked
# about at all and nothing said so.
BASELINE_STATE_CLASSES = frozenset({"measurement"})
BACKGROUND_CATEGORIES = frozenset({"diagnostic", "config"})
# How many of the ids the cap cut ride in the store, for diagnostics: the
# count is the claim and a sample is what lets somebody recognise theirs.
CUT_SAMPLE = 20

HOURS_PER_WEEK = 168

# A reading that rests on one value for days and then moves to another (a
# tariff, a setpoint, a figure somebody changes now and then) holds one
# value for long stretches by nature (#1658). `holds` counts the stretches
# of at least this many hours on one value that ENDED inside the window:
# the stretch running now is the one `dev.frozen` is asking about, so it is
# never counted, and a sensor that has only ever held one value is `flat`.
HOLD_MIN_HOURS = 72
# A gap in the hourly rows (the sensor unavailable for a while, an hour
# dropped as impossible) with the SAME value on both sides is not a change:
# the reading came back where it was. It used to end the stretch, so a
# battery sensor that dropped off the mesh for a few hours every couple of
# days never measured a hold at all, and `dev.frozen` called its usual
# week on one value stuck (#1756). A gap with a different value after it
# ends the stretch at the last row before it.


def stretches(rows: list[dict]) -> list[tuple[float, float, float]]:
    """Every stretch on one value, oldest first, as (first hour, last hour,
    value) in epoch seconds. The last one is still running at the end of the
    rows. Hourly statistics rows; never raises."""
    points = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        start, value = row.get("start"), row.get("mean")
        if (isinstance(start, (int, float)) and not isinstance(start, bool)
                and isinstance(value, (int, float))
                and not isinstance(value, bool)):
            points.append((float(start), float(value)))
    points.sort()
    out: list[tuple[float, float, float]] = []
    for start, value in points:
        if out and abs(value - out[-1][2]) < 1e-9:
            out[-1] = (out[-1][0], start, out[-1][2])
        else:
            out.append((start, start, value))
    return out


def hold_lengths(rows: list[dict]) -> list[float]:
    """How long, in hours, each stretch on one value lasted before the
    reading changed: the entity's own record of its change intervals over
    the window. The stretch running at the end of the rows has not ended
    and is never in it."""
    return [(last - first) / 3600.0 + 1.0
            for first, last, _value in stretches(rows)[:-1]]


def completed_holds(rows: list[dict]) -> int:
    """How many times the reading held one value for `HOLD_MIN_HOURS` or
    longer and then changed (above). Hourly statistics rows; never raises."""
    return sum(1 for hours in hold_lengths(rows) if hours >= HOLD_MIN_HOURS)

# --- the trend, which is a different question from the band -------------
# A drift needs whole daily cycles under it: a fridge's hourly means rise
# and fall every day, and a line fitted across three days is fitting that
# cycle rather than any drift.
TREND_MIN_DAYS = 14.0
# Fewer hourly points than this and the line is drawn through gaps.
TREND_MIN_POINTS = 120
# A `total` or `total_increasing` sensor only ever goes up — that is what
# the state class means — so a trend on one says nothing at all. This is
# the single way this check could have fired on every energy meter in
# every house, and it is a property of the class rather than of the row.
TREND_STATE_CLASSES = frozenset({"measurement"})


# ---------------------------------------------------------------------------
# The house's own clock
# ---------------------------------------------------------------------------

def house_timezone(path: str | None = None) -> tuple[dt.tzinfo, str]:
    """The house's timezone, and its name.

    Falls back to UTC *and says which* — a baseline bucketed in the wrong
    timezone is not a slightly worse baseline, it is somebody's evening
    filed as their morning, and nothing downstream could tell.
    """
    try:
        with open(path or TZ_CACHE, "r", encoding="utf-8") as fh:
            name = fh.read().strip()
    except OSError:
        name = ""
    if name:
        try:
            from zoneinfo import ZoneInfo  # noqa: PLC0415 — stdlib, optional data
            return ZoneInfo(name), name
        except Exception:  # noqa: BLE001 — an unknown zone is a missing zone
            log.info("timezone %r is not one this system knows; using UTC", name[:40])
    return dt.timezone.utc, "UTC"


def hour_of_week(ts: float, tz: dt.tzinfo) -> int:
    """0 = Monday 00:00 local, 167 = Sunday 23:00 local."""
    when = dt.datetime.fromtimestamp(ts, tz)
    return when.weekday() * 24 + when.hour


# ---------------------------------------------------------------------------
# The arithmetic
# ---------------------------------------------------------------------------

def median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def mad(values: list[float], centre: float | None = None) -> float:
    """Median absolute deviation — the spread that one outlier cannot set."""
    if not values:
        return 0.0
    centre = median(values) if centre is None else centre
    return median([abs(v - centre) for v in values])


def least_squares(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Slope and intercept through (x, y), or None when there is no line.

    The one copy. `checks/forecasts.py` fits the same line through a
    battery's discharge and this fits it through a month of hourly means;
    two implementations of "the slope of these points" is two answers to
    a question that has one, and the copy that drifts is the one nobody
    is looking at.
    """
    n = len(points)
    if n < 2:
        return None
    sx = sum(p[0] for p in points)
    sy = sum(p[1] for p in points)
    sxx = sum(p[0] * p[0] for p in points)
    sxy = sum(p[0] * p[1] for p in points)
    den = n * sxx - sx * sx
    if abs(den) < 1e-9:
        return None
    slope = (n * sxy - sx * sy) / den
    return slope, (sy - slope * sx) / n


def spread_floor(centre: float) -> float:
    """The smallest spread a bucket may claim.

    Without it a constant reading divides by zero and every change is an
    emergency; the fraction handles a big number and the absolute handles
    a reading whose normal is zero.
    """
    return max(abs(centre) * MIN_SPREAD_FRACTION, MIN_SPREAD_ABS)


def step_size(values: list[float], centre: float | None = None) -> float:
    """How far a stepped reading moves when it moves, or 0.0.

    The median distance from the centre of the readings that are not ON
    the centre — 0.0 when fewer than `MIN_STEP_MOVES` moved, because one
    spike is an outlier and the MAD exists so an outlier cannot set the
    band. Only consulted where the MAD collapsed (more than half the
    readings on one value); on a reading with an ordinary wobble the MAD
    already measures this and is left alone.
    """
    if not values:
        return 0.0
    centre = median(values) if centre is None else centre
    moves = [abs(v - centre) for v in values if v != centre]
    if len(moves) < MIN_STEP_MOVES:
        return 0.0
    return median(moves)


def whole_step(values: list[float]) -> float:
    """The smallest step of a reading that only takes whole values, or 0.0.

    0.0 for a reading whose values are mostly not whole, or that has only
    ever held one whole value: there is no step to measure there."""
    if not values:
        return 0.0
    whole = [v for v in values if float(v).is_integer()]
    if len(whole) < len(values) * WHOLE_SHARE:
        return 0.0
    distinct = sorted(set(whole))
    if len(distinct) < 2:
        return 0.0
    return min(b - a for a, b in zip(distinct, distinct[1:]))


def summarise(values: list[float], stepped_floor: float = 0.0,
              min_spread: float = 0.0) -> dict | None:
    """One bucket, or None when there is not enough of it to mean anything.

    ``stepped_floor`` is the whole history's spread, handed to an hour's
    bucket by `build_buckets`: an hour whose four weekly samples are all
    one value has measured no variation at all, and on a reading that
    moves in steps that is the hour it happened not to step in — not a
    band 0.02 wide. It is applied only where this bucket's own MAD
    collapsed, so an hour that measured a real wobble keeps it.

    ``min_spread`` is a whole-valued reading's step (`whole_step`), which
    is a floor everywhere: such a reading cannot move by less.
    """
    if len(values) < MIN_SAMPLES:
        return None
    centre = median(values)
    own = mad(values, centre)
    spread = max(own, spread_floor(centre))
    if own == 0.0:
        spread = max(spread, step_size(values, centre), stepped_floor)
    spread = max(spread, min_spread)
    return {
        "median": round(centre, 4),
        "spread": round(spread, 6),
        "n": len(values),
    }


# Where most of a month's hourly readings sit: what "usual at any hour" means
# for a reading that moves all the time, whose spread round the middle leaves
# its own everyday peaks outside.
MONTH_LOW, MONTH_HIGH = 0.05, 0.95
# A reading that climbs and drops back (a tank filling, a counter that starts
# again, a filter's hours): a drop is half its range or more inside two
# hours, it has happened three times, and between the drops nearly all of the
# movement goes one way. It climbs a little at a time: a reading that jumps up
# as often as it drops is something switching on and off, and a daily rise and
# fall drops over many hours.
CYCLE_DROP, CYCLE_MIN, CYCLE_ONE_WAY = 0.5, 3, 0.8


def _share(ordered: list[float], share: float) -> float:
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def cycle(rows: list[dict]) -> dict | None:
    """``{low, high, resets}`` for a reading that climbs and resets, or falls
    and is refilled, else None. The hour of the week says nothing about one:
    the reset does not keep to it."""
    values = [float(r["mean"]) for r in sorted(
        (r for r in rows or () if isinstance(r, dict) and all(
            isinstance(r.get(k), (int, float)) and not isinstance(r[k], bool)
            for k in ("start", "mean"))), key=lambda r: r["start"])]
    if len(values) < 24:
        return None
    low, high = min(values), max(values)
    if high <= low:
        return None
    for way in (1.0, -1.0):
        line = [v * way for v in values]
        big = CYCLE_DROP * (high - low)
        resets, jumps, along, against, i = 0, 0, 0.0, 0.0, 1
        while i < len(line):
            # The mean of the hour it resets in sits between the two levels,
            # so a reset may take two steps.
            after = min(line[i:i + 2])
            if line[i - 1] - after >= big:
                resets += 1
                i += line[i:i + 2].index(after) + 1
                continue
            step = line[i] - line[i - 1]
            jumps += max(line[i:i + 2]) - line[i - 1] >= big
            along, against = along + max(step, 0.0), against - min(step, 0.0)
            i += 1
        if (resets >= CYCLE_MIN and jumps * CYCLE_MIN < resets
                and along >= CYCLE_ONE_WAY * (along + against) > 0):
            return {"low": round(low, 4), "high": round(high, 4),
                    "resets": resets}
    return None


def build_buckets(rows: list[dict], tz: dt.tzinfo) -> dict:
    """Hourly statistics rows as {hour_of_week: bucket} plus an overall.

    ``overall`` is what answers for an hour this house has no samples in
    yet — a fortnight-old install has most of the week empty, and "no
    baseline at all" and "no baseline for 3am on a Tuesday" are different
    answers to somebody asking whether a reading is odd.
    """
    by_bucket: dict[int, list[float]] = {}
    every: list[float] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        start = row.get("start")
        value = row.get("mean")
        if not isinstance(start, (int, float)) or isinstance(start, bool):
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        by_bucket.setdefault(hour_of_week(float(start), tz), []).append(float(value))
        every.append(float(value))

    if not every:
        return {}
    # A reading that has never moved has no baseline worth having. Saying
    # so is the honest answer; the alternative is a band so narrow that
    # every change clears it.
    if mad(every) <= FLAT_MAD_FRACTION and len(set(every)) <= 1:
        return {"flat": True, "value": round(every[0], 4), "samples": len(every)}

    step = whole_step(every)
    overall = summarise(every, min_spread=step)
    if not overall:
        return {}
    # Only for a reading that moves all the time: one that rests on a value
    # (a flow at 0) has no everyday range, only the times it was in use.
    if mad(every) > 0.0:
        ordered = sorted(every)
        overall.update(low=round(_share(ordered, MONTH_LOW), 4),
                       high=round(_share(ordered, MONTH_HIGH), 4))
    # A stepped reading's history is what knows its step size; an hour's
    # four samples mostly do not (see `summarise`).
    stepped = overall["spread"] if mad(every) == 0.0 else 0.0
    buckets = {}
    for bucket, values in by_bucket.items():
        summary = summarise(values, stepped, step)
        if summary:
            buckets[str(bucket)] = summary
    built = {"buckets": buckets, "overall": overall, "samples": len(every)}
    if step:
        built["step"] = step
    cycles = cycle(rows)
    if cycles:
        built["cycle"] = cycles
    lengths = hold_lengths(rows)
    holds = sum(1 for hours in lengths if hours >= HOLD_MIN_HOURS)
    if holds:
        built["holds"] = holds
    # The longest it has held one value and then moved, for `dev.frozen`
    # to compare the stretch running now against (#1756).
    if lengths:
        built["longest_hold_h"] = round(max(lengths), 1)
    # The stretch still running, from when to when: a week of statistics and
    # a `last_changed` a restart re-stamps cannot say how old it is.
    first, last, value = stretches(rows)[-1]
    if last - first >= HOLD_MIN_HOURS * 3600.0:
        built.update(hold_since=first, hold_to=last, hold_value=value)
    return built


def _borrowed_spread(baseline: dict, bucket: int, own: float) -> float:
    """The spread a thin hour compares with: its own, unless the hours
    around it say it strays far more (`NEIGHBOUR_RATIO`), then theirs —
    or, with no neighbour measured, the whole history's."""
    rows = baseline.get("buckets") or {}
    near = []
    for offset in range(1, NEIGHBOUR_HOURS + 1):
        for other in (bucket - offset, bucket + offset):
            entry = rows.get(str(other % HOURS_PER_WEEK))
            if isinstance(entry, dict) and entry.get("spread"):
                near.append(float(entry["spread"]))
    if near:
        theirs = median(near)
    else:
        theirs = float((baseline.get("overall") or {}).get("spread") or 0.0)
    if theirs and own < theirs * NEIGHBOUR_RATIO:
        return theirs
    return own


def deviation(value: float, baseline: dict, bucket: int) -> dict | None:
    """How far outside its own normal a reading is, in its own spreads.

    ``None`` when this entity has no usable baseline, or none for this
    hour and none overall — which is a different answer from "normal",
    and every caller has to tell them apart.
    """
    if not baseline or baseline.get("flat"):
        return None
    rows = baseline.get("buckets") or {}
    entry = rows.get(str(bucket))
    source = "hour"
    if not entry:
        entry = baseline.get("overall")
        source = "overall"
    if not entry:
        return None
    spread = entry.get("spread") or spread_floor(entry.get("median") or 0.0)
    if source == "hour":
        spread = _borrowed_spread(baseline, bucket, spread)
    centre = entry.get("median") or 0.0
    return {
        "value": value,
        "median": centre,
        "spread": spread,
        "sigmas": round((value - centre) / spread, 2),
        "n": entry.get("n", 0),
        "source": source,
    }


def trend(rows: list[dict], built: dict, tz: dt.tzinfo,
          now: float) -> dict | None:
    """How far the readings have travelled across the window, and how surely.

    A different question from `deviation`, and one that question cannot
    answer. `base.unusual` buckets by hour of the week, so a *drift* moves
    the bucket along with the reading: a freezer 6°C warmer than a month
    ago has bucket samples of 0, 2, 4, 6 — a median of 3 and a spread of
    2 — and today's 6 comes out at one and a half spreads. Structurally
    invisible, however far it has gone, because every single reading is
    inside the band the drift itself widened.

    So this fits a line instead, and it fits it to what is left once the
    week's own pattern is taken out: each hourly mean minus the median
    for its hour of the week. Subtracting a constant per bucket removes
    the daily and weekly shape without touching a slope, so what is left
    is the drift plus genuine noise — and the noise is then measured as
    the spread *about the line*, which is the one estimate the drift
    cannot inflate.

    Returns the measurement and nothing else. Whether four spreads of
    travel is worth telling somebody about is the check's judgement, and
    keeping it there is what stops the threshold from being invisible.
    """
    buckets = (built or {}).get("buckets") or {}
    overall = (built or {}).get("overall") or {}
    if not overall:
        return None

    points: list[tuple[float, float]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        start = row.get("start")
        value = row.get("mean")
        if not isinstance(start, (int, float)) or isinstance(start, bool):
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        entry = buckets.get(str(hour_of_week(float(start), tz))) or overall
        points.append(((float(start) - now) / 86400.0,
                       float(value) - (entry.get("median") or 0.0)))

    if len(points) < TREND_MIN_POINTS:
        return None
    points.sort()
    span = points[-1][0] - points[0][0]
    if span < TREND_MIN_DAYS:
        return None

    whole = least_squares(points)
    if whole is None:
        return None
    slope, intercept = whole

    # A line through a V has a slope and is not a drift. Both halves of
    # the window have to be going the same way, or what happened is that
    # something turned around in the middle of it.
    half = len(points) // 2
    first = least_squares(points[:half])
    second = least_squares(points[half:])
    consistent = bool(
        first and second
        and (first[0] > 0) == (second[0] > 0) == (slope > 0))

    residuals = [y - (slope * x + intercept) for x, y in points]
    noise = max(mad(residuals), spread_floor(overall.get("median") or 0.0))
    move = slope * span
    return {
        "per_day": round(slope, 6),
        "move": round(move, 4),
        "days": round(span, 2),
        "noise": round(noise, 6),
        "spreads": round(abs(move) / noise, 2),
        "consistent": consistent,
        "points": len(points),
    }


# The last week, against the month's own hour-of-the-week medians. A
# season turning moves the level of a reading while three of the four
# weeks in every bucket are still the old season, so a band built from
# the month is mostly last month's weather.
RECENT_DAYS = 7.0
# Enough of that week to mean anything: a few days' hourly readings.
RECENT_MIN_POINTS = 72
RECENT_MIN_DAYS = 3.0


def recent_shift(rows: list[dict], built: dict, tz: dt.tzinfo,
                 now: float) -> dict | None:
    """How far the last week sat from this entity's hour-of-the-week medians.

    Each reading of the last `RECENT_DAYS` minus the median for its hour
    of the week (the bucket's, else the whole history's — `trend`'s
    residual, over a shorter window): the median of those is `offset`, the
    level the house has moved to since the band was mostly measured, and
    their MAD is `spread`, how far it strays about that new level. The
    daily shape is kept, because the subtraction is per hour: a 3am
    reading is still compared with 3am.

    ``None`` when the week holds too little to say — which a reader takes
    as no recent figure at all, the answer an older store gives too.
    Nothing here decides anything; `base.unusual` reads it.
    """
    buckets = (built or {}).get("buckets") or {}
    overall = (built or {}).get("overall") or {}
    if not overall:
        return None
    since = now - RECENT_DAYS * 86400.0
    residuals: list[float] = []
    first = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        start = row.get("start")
        value = row.get("mean")
        if not isinstance(start, (int, float)) or isinstance(start, bool):
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        if float(start) < since or float(start) > now:
            continue
        entry = buckets.get(str(hour_of_week(float(start), tz))) or overall
        residuals.append(float(value) - (entry.get("median") or 0.0))
        first = float(start) if first is None else min(first, float(start))
    if len(residuals) < RECENT_MIN_POINTS or first is None:
        return None
    days = (now - first) / 86400.0
    if days < RECENT_MIN_DAYS:
        return None
    offset = median(residuals)
    return {
        "offset": round(offset, 4),
        "spread": round(max(mad(residuals, offset),
                            spread_floor(overall.get("median") or 0.0)), 6),
        "n": len(residuals),
        "days": round(days, 2),
    }


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    """Whatever was last built, or an empty payload.

    A missing file is a house brAIn has not measured yet, which is a real
    state on a fresh install and reads as "no baselines" everywhere
    downstream — never as "nothing is unusual".
    """
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"built_at": 0, "tz": "", "entities": {}}
    if not isinstance(data, dict):
        return {"built_at": 0, "tz": "", "entities": {}}
    data.setdefault("entities", {})
    return data


def is_stale(payload: dict, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    built = payload.get("built_at") or 0
    return (now - built) > STALE_DAYS * 86400


def age_days(payload: dict, now: float | None = None) -> float | None:
    now = time.time() if now is None else now
    built = payload.get("built_at") or 0
    if not built:
        return None
    return max(0.0, (now - built) / 86400.0)


def save(payload: dict, path: str | None = None) -> None:
    """Write the store. Skipped silently on a dev checkout with no /data.

    Uses the panel's atomic writer: the checks pass reads this file while
    the nightly build replaces it, and `tmp + rename` derived from the
    target name is the race every store in here already had once.
    """
    import atomic_write  # noqa: PLC0415 — panel-local, and this module is
                         # imported by the checks package without it

    target = path or STORE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    try:
        atomic_write.write_json(target, payload)
    except OSError as exc:
        log.warning("could not write the baseline store: %s", exc)


# ---------------------------------------------------------------------------
# The one thing here that touches the network
# ---------------------------------------------------------------------------

def select(states: dict, entities: list | None = None) -> dict:
    """Which entities tonight's pass asks about, and what the cap cut.

    `{"ids", "eligible", "cut", "skipped", "categories_read"}`. Every
    filter runs before the cap, so a slot is only ever spent on a sensor
    that can come back with a baseline something reads. Sorted so the cap
    takes the same entities every night rather than a different arbitrary
    set each time. `entities` is the entity registry; without it the
    category filter cannot be applied and `categories_read` says so —
    the state class still is, because it rides on the state.
    """
    registry = {str(e["entity_id"]): e for e in (entities or [])
                if isinstance(e, dict) and e.get("entity_id")}
    eligible: list[str] = []
    skipped = {"not_measurement": 0, "background": 0}
    for eid, st in (states or {}).items():
        if not isinstance(st, dict):
            continue
        attrs = st.get("attributes") or {}
        state_class = str(attrs.get("state_class") or "")
        # Anything with no `state_class` is not something the recorder
        # keeps long-term statistics for, so it is not a candidate at all
        # rather than a skipped one.
        if not state_class:
            continue
        if st.get("state") in ("unavailable", "unknown", None):
            continue
        if state_class not in BASELINE_STATE_CLASSES:
            skipped["not_measurement"] += 1
            continue
        category = str((registry.get(eid) or {}).get("entity_category") or "")
        if category in BACKGROUND_CATEGORIES:
            skipped["background"] += 1
            continue
        eligible.append(eid)
    eligible.sort()
    return {"ids": eligible[:MAX_ENTITIES], "eligible": len(eligible),
            "cut": eligible[MAX_ENTITIES:], "skipped": skipped,
            "categories_read": entities is not None}


def candidates(states: dict, entities: list | None = None) -> list[str]:
    """Numeric entities worth a baseline, in a stable order. See `select`."""
    return select(states, entities)["ids"]


async def fetch_hourly(session, ids: list[str], now: float,
                       days: int = HISTORY_DAYS) -> dict | None:
    """Hourly means per entity for the window.

    `{}` is the recorder answering that it holds nothing for these ids;
    None is the recorder not answering at all — every batch refused or
    failed. The two used to be one return value, and a `build` that read
    them the same way wrote an empty store over a good one whenever the
    recorder was busy, stamped as tonight's measurement.
    """
    import ha_data  # noqa: PLC0415 — see the checks snapshot's own note

    if not ids:
        return {}
    start = dt.datetime.fromtimestamp(now - days * 86400, tz=dt.timezone.utc)
    out: dict[str, list] = {}
    answered = 0
    for i in range(0, len(ids), BATCH):
        batch = ids[i:i + BATCH]
        try:
            results = await ha_data._ws_commands(session, [{
                "type": "recorder/statistics_during_period",
                "start_time": start.isoformat(),
                "statistic_ids": batch,
                "period": "hour",
                # The hour's extremes ride with its mean in the same
                # answer: a probe swinging to an impossible value and back
                # inside one hour averages to a possible one, and only the
                # minimum or maximum says the hour was broken
                # (`_without_impossible`).
                "types": ["mean", "min", "max"],
            }])
        except Exception as exc:  # noqa: BLE001 — a batch that failed is a
            # batch that failed; the rest of the house still gets a baseline.
            log.info("baseline statistics batch failed: %s", exc)
            continue
        rows_by_id = results[0] if results else None
        if not isinstance(rows_by_id, dict):
            log.info("baseline statistics batch refused by the recorder")
            continue
        answered += 1
        for sid, rows in rows_by_id.items():
            clean = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                start_ts = row.get("start")
                if isinstance(start_ts, (int, float)) and start_ts > 1e11:
                    # Core reports milliseconds here and seconds elsewhere.
                    start_ts = start_ts / 1000.0
                entry = {"start": start_ts, "mean": row.get("mean")}
                for key in ("min", "max"):
                    if isinstance(row.get(key), (int, float)) and not \
                            isinstance(row.get(key), bool):
                        entry[key] = row[key]
                clean.append(entry)
            out[sid] = clean
    return out if answered else None


# --- the same weeks a year ago, for a drift that may be the season -------
# A month of steady drift in November is, for most of what a house reads,
# the season: the cellar cools, the boiler's flow warms, the humidity falls.
# The trend alone cannot tell that from a failing freezer, and the house's
# own history can: the same weeks one year earlier, read off Home
# Assistant's long-term statistics (kept indefinitely, one row a day).
# `forecast.decline` speaks only about a drift those weeks did not also show.
YEAR_S = 365 * 86400
# Daily rows the same weeks last year need before a line through them is
# a measurement: under this the sensor has less than a year of history.
YEAR_MIN_DAYS = 7


async def fetch_year_ago(session, ids: list[str], now: float,
                         days: float) -> dict | None:
    """``{entity: [daily rows]}`` for the ``days`` that ended one year ago,
    or None when the recorder would not answer. The same statistics command
    `fetch_hourly` sends, a year back and a day at a time."""
    import ha_data  # noqa: PLC0415 — see the checks snapshot's own note

    if not ids:
        return {}
    end = dt.datetime.fromtimestamp(now - YEAR_S, tz=dt.timezone.utc)
    start = end - dt.timedelta(days=max(1.0, float(days)))
    out: dict[str, list] = {}
    answered = 0
    for i in range(0, len(ids), BATCH):
        batch = ids[i:i + BATCH]
        try:
            results = await ha_data._ws_commands(session, [{
                "type": "recorder/statistics_during_period",
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
                "statistic_ids": batch,
                "period": "day",
                "types": ["mean"],
            }])
        except Exception as exc:  # noqa: BLE001 — a batch, not the pass
            log.info("baseline year-ago batch failed: %s", exc)
            continue
        rows_by_id = results[0] if results else None
        if not isinstance(rows_by_id, dict):
            continue
        answered += 1
        for sid in batch:
            clean = []
            for row in rows_by_id.get(sid) or []:
                if not isinstance(row, dict):
                    continue
                start_ts = row.get("start")
                if isinstance(start_ts, (int, float)) and start_ts > 1e11:
                    start_ts = start_ts / 1000.0
                clean.append({"start": start_ts, "mean": row.get("mean")})
            out[sid] = clean
    return out if answered else None


def year_ago_move(rows: list) -> dict:
    """How far a reading travelled across the same weeks a year ago:
    ``{"move", "days"}`` from a line through the daily means, or
    ``{"move": None, "days": n}`` when there are fewer than `YEAR_MIN_DAYS`
    of them — less than a year of history."""
    points = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        start, value = row.get("start"), row.get("mean")
        if (isinstance(start, (int, float)) and not isinstance(start, bool)
                and isinstance(value, (int, float))
                and not isinstance(value, bool)):
            points.append((float(start) / 86400.0, float(value)))
    if len(points) < YEAR_MIN_DAYS:
        return {"move": None, "days": len(points)}
    points.sort()
    fit = least_squares(points)
    span = points[-1][0] - points[0][0]
    if fit is None:
        return {"move": 0.0, "days": len(points)}
    return {"move": round(fit[0] * span, 4), "days": len(points)}


# How many machines' status histories one nightly pass asks for. A house
# has a printer, a dishwasher, a washer; past this it is a house full of
# statuses, and the sensors beyond it keep the one band they always had.
STATUS_FETCH_MAX = 12


async def fetch_status_history(session, ids: list[str], now: float,
                               days: int = HISTORY_DAYS) -> dict | None:
    """``{status entity: [history rows]}`` over the window, or None when
    Core would not answer — then no sensor gets a band per state, and the
    check reads each one as it did before. The same `/history/period`
    request the checks pass already makes for a machine's last job, over the
    baseline's month, minimal and without attributes: a status is a handful
    of changes a day."""
    import ha_data  # noqa: PLC0415 — see the checks snapshot's own note

    if not ids:
        return {}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    try:
        raw = await ha_data._rest_get(
            session, ha_data.history_path(start), timeout=60,
            params=ha_data.history_params(ids, end, minimal=True,
                                          no_attributes=True))
    except Exception as exc:  # noqa: BLE001 — a fetch, not the pass
        log.info("baseline status history failed: %s", exc)
        return None
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    return {eid: got.get(eid) or [] for eid in ids}


def _phases(status: str, rows: list, machines) -> list[tuple[float, str]]:
    """A status's history as ``[(since, "working"|"idle"|"")]``, oldest
    first, in the words `chores.phase_of` reads."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        stamp = row.get("last_changed") or row.get("last_updated")
        try:
            ts = dt.datetime.fromisoformat(
                str(stamp).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            continue
        out.append((ts, machines.phase_of(status, row.get("state"))))
    out.sort(key=lambda p: p[0])
    return out


def split_by_phase(series: list, phases: list) -> dict[str, list]:
    """``{"working": rows, "idle": rows}``: each hourly row under what the
    machine was doing at the middle of that hour. An hour before the first
    change the history holds, or in a "could not tell", is in neither."""
    out: dict[str, list] = {"working": [], "idle": []}
    if not phases:
        return out
    stamps = [p[0] for p in phases]
    import bisect  # noqa: PLC0415 — one caller

    for row in series or []:
        start = row.get("start") if isinstance(row, dict) else None
        if not isinstance(start, (int, float)) or isinstance(start, bool):
            continue
        at = bisect.bisect_right(stamps, float(start) + 1800) - 1
        if at < 0:
            continue
        phase = phases[at][1]
        if phase in out:
            out[phase].append(row)
    return out


def by_state(series: list, phases: list, tz: dt.tzinfo) -> dict:
    """A band per machine state, for each state with enough hours to have
    one (`build_buckets`' own floor). Empty when the machine was only ever
    seen in one state: there is then nothing to tell apart."""
    split = split_by_phase(series, phases)
    if not (split["working"] and split["idle"]):
        return {}
    out = {}
    for phase, rows in split.items():
        built = build_buckets(rows, tz)
        if built and not built.get("flat"):
            out[phase] = built
    return out


# One nightly pass. Every store built by `build_baselines` accrues at
# this rate, which is why they each hand this number to `house.eta`
# rather than the panel guessing on their behalf.
PROGRESS_UNIT_S = 86400.0


def progress(payload: dict | None = None, path: str | None = None,
             now: float | None = None) -> dict:
    """How much of this house has a picture of what is normal for it.

    `have` is entities with at least one hour-of-the-week bucket rather
    than entities *read*: a sensor whose month held three readings is
    measured and answers nothing, and counting it would report a house as
    ready for a question none of its baselines can take.
    """
    import house  # noqa: PLC0415 — panel-local, one shape and one eta

    now = time.time() if now is None else now
    payload = load(path) if payload is None else payload
    entities = payload.get("entities") or {}
    with_buckets = flat = trends = 0
    for entry in entities.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("flat"):
            flat += 1
        if entry.get("buckets"):
            with_buckets += 1
        if entry.get("trend"):
            trends += 1
    built = int(payload.get("built_at") or 0) or None
    cut = int(payload.get("cut_count") or 0)
    detail = {"measured": len(entities), "with_buckets": with_buckets,
              "flat": flat, "trends": trends, "cut": cut}
    # Said wherever the store is described, because a sensor past the
    # cap is one every reader is silently blind to.
    past_cap = (f" {house.plural(cut, 'more sensor')} "
                f"{'was' if cut == 1 else 'were'} past the nightly cap of "
                f"{MAX_ENTITIES} and not measured." if cut else "")
    common = {"unit": "entities", "need": 1, "have": with_buckets,
              "detail": detail, "updated_at": built,
              "per_unit_s": PROGRESS_UNIT_S, "now": now}

    if payload.get("error"):
        return house.progress(
            state=house.UNAVAILABLE, reason=str(payload["error"])[:200],
            summary=("The last pass could not measure anything: "
                     f"{payload['error']}."),
            **common)
    if not built:
        return house.progress(
            state=house.NOT_STARTED,
            reason="no pass has run yet",
            summary=("Nothing measured yet — the first pass runs overnight "
                     f"and reads {HISTORY_DAYS} days of statistics for every "
                     "numeric sensor."),
            **common)
    if is_stale(payload, now):
        return house.progress(
            state=house.STALE,
            reason=f"last measured {house.days_ago(built, now)}",
            summary=(f"Measured {house.days_ago(built, now)} — the nightly "
                     "pass has not run since, so this describes the house as "
                     "it was then."),
            **common)
    if with_buckets:
        return house.progress(
            state=house.READY,
            summary=(f"{house.plural(len(entities), 'sensor')} measured · "
                     f"{with_buckets} with a picture for every hour of the "
                     f"week.{past_cap}"),
            **common)
    return house.progress(
        state=house.COLLECTING,
        reason=(f"{len(entities)} sensors read, none with {MIN_SAMPLES} "
                "readings in one hour of the week yet"),
        summary=(f"{house.plural(len(entities), 'sensor')} read, none with "
                 f"enough history yet — a bucket needs {MIN_SAMPLES} readings "
                 f"at the same hour of the week.{past_cap}"),
        **common)


def refused(kind: str, prev: dict, reason: str) -> dict:
    """What a nightly `build` hands back when the fetch did not answer.

    The store on disk is left exactly as it was — a good measurement from
    last night beats no measurement stamped tonight — and the caller gets
    the store it would have read anyway with `error` beside it, so the
    summary can say the pass did not measure rather than that it measured
    nothing. Shared by the four nightly builders because a rule that lives
    in one and not its siblings is a rule nobody can see is missing.
    """
    log.warning("%s: %s — keeping the store from %s",
                kind, reason,
                time.strftime("%Y-%m-%d %H:%M",
                              time.gmtime(prev.get("built_at") or 0))
                if prev.get("built_at") else "before (none yet)")
    return {**prev, "error": reason}


def _without_impossible(series: list, attrs: dict, eid: str,
                        devices, house=None) -> tuple[list, dict | None]:
    """The rows a baseline may learn from, and what was thrown away.

    A thermometer that read −150 °F overnight is broken, not cold, and a
    baseline that learned the night as normal reported the morning after
    as unusual (#337). Readings outside what the sensor's kind can read
    (`checks.devices.bounds_for`, the table `dev.implausible` reports
    against) are dropped, and how many, the lowest and the newest are
    kept so `dev.implausible` can still name the night once it has passed.
    """
    if devices is None or not series:
        return series, None
    # A series that has been warmer than any room every hour for days, and
    # past the ambient ceiling on some of them, is something hot working
    # (`devices.history_says_hot`, the rule `dev.implausible` reads off the
    # daily statistics): learned, not thrown away hour by hour.
    says_hot = getattr(devices, "history_says_hot", None)
    if says_hot is not None and says_hot(
            series, attrs, devices.HOT_HISTORY_MIN_DAYS * 24):
        return series, None
    kept, dropped, bad = [], [], []
    for row in series:
        values = [row.get(k) for k in ("mean", "min", "max")] if isinstance(
            row, dict) else []
        wrong = [float(v) for v in values
                 if isinstance(v, (int, float)) and not isinstance(v, bool)
                 and devices.impossible_value(float(v), attrs, eid,
                                              house=house)]
        if wrong:
            # An hour whose mean was possible and whose minimum was not is
            # a broken hour all the same: the mean of 24 °C and −100 °C is
            # a number nothing in the room ever read, and a week of them is
            # what the recent-level figure would otherwise be built from.
            dropped.append(row)
            bad.extend(wrong)
        else:
            kept.append(row)
    if not dropped:
        return series, None
    stamps = [r.get("start") for r in dropped
              if isinstance(r.get("start"), (int, float))]
    return kept, {"count": len(dropped),
                  "lowest": round(min(bad), 2),
                  "highest": round(max(bad), 2),
                  "last": int(max(stamps)) if stamps else None}


async def build(session, states: dict, now: float | None = None,
                path: str | None = None,
                entities: list | None = None, ranges=None,
                house=None, machines=None) -> dict:
    """Measure the house and write the store. Returns the payload.

    A fetch the recorder refused writes nothing: see `refused`. A house
    with no candidates still writes, because a fresh install with no
    sensors must not keep a stale store forever. `entities` is the entity
    registry, for `select`'s category filter; a pass whose registry did
    not answer measures without it rather than not at all. `ranges` is the
    device checks' range table and `house` their view of the registries
    (`checks._util.House`), both handed in by the caller: with them the
    range check knows which readings are a printer's or a computer's, so a
    print bed at 65 °C is learned rather than dropped as impossible.

    ``machines`` is the checks' `chores` module, handed in for the same
    reason: with it and a ``house`` that carries the live states, a sensor
    on a device with a job status (a printer's, a dishwasher's `running`)
    also gets a band per state (`by_state`), learned from the hours the
    status said working and the hours it said idle, so the check can judge
    a reading against what the machine is doing rather than against when
    it usually does it.
    """
    now = time.time() if now is None else now
    tz, tz_name = house_timezone()
    chosen = select(states, entities)
    ids = chosen["ids"]
    payload = {"built_at": int(now), "tz": tz_name, "days": HISTORY_DAYS,
               "asked": len(ids), "eligible": chosen["eligible"],
               "cut_count": len(chosen["cut"]),
               "cut": chosen["cut"][:CUT_SAMPLE],
               "skipped": chosen["skipped"],
               "categories_read": chosen["categories_read"],
               "entities": {}}
    if chosen["cut"]:
        log.info("baselines: %d eligible sensors, %d past the cap of %d "
                 "(first cut: %s)", chosen["eligible"], len(chosen["cut"]),
                 MAX_ENTITIES, ", ".join(chosen["cut"][:5]))
    if not ids:
        save(payload, path)
        return payload
    rows = await fetch_hourly(session, ids, now)
    if rows is None:
        return refused("baselines", load(path),
                       "the recorder did not answer for any of the "
                       f"{len(ids)} sensors asked about")
    # The range table is the device checks' (`checks.devices`), handed in
    # by the caller rather than imported: the checks read this module for
    # the house's clock, and importing them back is a cycle. Without it
    # every reading is kept.
    _devices = ranges
    # The house's registries as the checks read them (`checks._util.House`),
    # also handed in, for the same reason: a printer's bed at 65 °C is
    # learned rather than dropped as impossible.
    _house = house
    statuses: dict[str, str] = {}
    if machines is not None and _house is not None:
        for eid in sorted(rows):
            status = machines.status_entity(_house, eid)
            if status and (status in statuses.values()
                           or len(set(statuses.values())) < STATUS_FETCH_MAX):
                statuses[eid] = status
    histories = (await fetch_status_history(
        session, sorted(set(statuses.values())), now) if statuses else {})
    phases = {status: _phases(status, hist, machines)
              for status, hist in (histories or {}).items()}
    for eid, series in rows.items():
        attrs = ((states.get(eid) or {}).get("attributes") or {})
        series, impossible = _without_impossible(series, attrs, eid, _devices,
                                                 _house)
        built = build_buckets(series, tz)
        if not built:
            continue
        if impossible:
            built["impossible"] = impossible
        unit = attrs.get("unit_of_measurement")
        if unit:
            built["unit"] = str(unit)[:16]
        # A `total_increasing` meter goes up because that is what the
        # class means. Fitting a line to one finds a slope every time,
        # in every house, so the gate is here rather than in the check:
        # a trend nothing should read is a trend nothing should store.
        if str(attrs.get("state_class") or "") in TREND_STATE_CLASSES:
            moved = trend(series, built, tz, now)
            if moved:
                built["trend"] = moved
        # What the last week did against the month's own buckets, for a
        # band that is mostly the old season (`recent_shift`). Absent on
        # a store built before it, which the check reads as no figure.
        if not built.get("flat"):
            shifted = recent_shift(series, built, tz, now)
            if shifted:
                built["recent"] = shifted
        status = statuses.get(eid)
        if status and phases.get(status):
            bands = by_state(series, phases[status], tz)
            if bands:
                built["by_state"] = bands
                built["status"] = status
        payload["entities"][eid] = built
    # The same weeks a year ago, for every drift `forecast.decline` might
    # speak about. A recorder that does not answer leaves no figure, which
    # the check reads as "not compared yet" and stays quiet.
    drifting = {eid: b["trend"] for eid, b in payload["entities"].items()
                if (b.get("trend") or {}).get("consistent")}
    if drifting:
        span = max(float(t.get("days") or 0) for t in drifting.values())
        try:
            past = await fetch_year_ago(session, sorted(drifting), now, span)
        except Exception as exc:  # noqa: BLE001 — a fetch, not the pass
            log.info("baseline year-ago fetch failed: %s", exc)
            past = None
        for eid, moved in drifting.items():
            if past is not None:
                moved["year_ago"] = year_ago_move(past.get(eid) or [])
    save(payload, path)
    log.info("baselines: %d of %d entities measured over %d days (%s)",
             len(payload["entities"]), len(ids), HISTORY_DAYS, tz_name)
    return payload
