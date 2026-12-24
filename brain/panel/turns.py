"""The turns of the year: what the morning brief says of them, and when.

The longest night, the longest day, the first frost and the first day the
heating runs are each one plain sentence under the brief, written here and
never by a model. Each is said once a year (`said`, kept on disk), and only
where the house itself can tell:

- **The longest night and day** come from the date and the house's own place
  on the map. Near the equator, and where the sun does not rise or set at
  that time of year, no one day stands out, so none is named.
- **The first frost** is the house's own outdoor thermometer at freezing,
  never a forecast or a weather service's figure, and only when its record
  runs back to the start of the season with no gap a frost could hide in.
- **The first heating** is what the thermostats report doing, watched from
  one brief to the next, and only after `QUIET_DAYS` watched without any.

There is no last frost: on the morning itself nobody knows it was the last.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os

import atomic_write
import numfmt
import thermal

log = logging.getLogger("brain.turns")

STORE = os.environ.get("BRAIN_TURNS_FILE", "/data/turns.json")

NIGHT, DAY = "longest_night", "longest_day"
FROST, HEATING = "first_frost", "first_heating"

DAY_S = 86400.0

# How far the sun stands from the equator at its furthest, and where its
# centre is as its edge meets the horizon, in degrees.
TILT = 23.44
HORIZON = -0.833
# The longest day has to beat the shortest by this much to be worth naming.
MIN_DIFFERENCE_H = 1.0

# An hour is freezing when it reached 0 °C and its average was near it: an
# hour that was mild and touched zero is a sensor dropping out.
FROST_C = 0.0
FROST_MEAN_C = 3.0
# A hole in the record is let past only where no frost could be in it: under
# three days, with nothing this cold in the day either side.
GAP_S = 6 * 3600.0
MAX_GAP_S = 3 * DAY_S
NEAR_FREEZING_C = 5.0

# So long watched without any heating makes its return worth a sentence.
QUIET_DAYS = 60
# Less than this in all since the last look is a setpoint somebody nudged,
# not a house being heated.
MIN_HEAT_S = 600.0
# How far back the watch can pick up where it left off. Core keeps ten days
# of history unless told otherwise.
WATCH_GAP_S = 7 * DAY_S
# A thermostat out of reach for longer than this was not being watched.
MAX_AWAY_S = DAY_S
_NO_READING = ("unavailable", "unknown", "")
# The modes a thermostat may be heating in.
_MAY_HEAT = ("heat", "heat_cool", "auto")


# ---------------------------------------------------------------------------
# What is kept
# ---------------------------------------------------------------------------

def load(for_write: bool = False) -> dict:
    """``{"said": {kind: season}, "heating": {"last", "watched"}}``."""
    raw = atomic_write.read_json(STORE, for_write=for_write)
    raw = raw if isinstance(raw, dict) else {}
    heating = raw.get("heating") if isinstance(raw.get("heating"), dict) else {}
    watched = heating.get("watched")
    return {
        "said": dict(raw.get("said") or {}) if isinstance(raw.get("said"), dict)
        else {},
        "heating": {
            "last": float(heating.get("last") or 0.0),
            "watched": {str(eid): {"from": float(row.get("from") or 0.0),
                                   "seen": float(row.get("seen") or 0.0)}
                        for eid, row in (watched or {}).items()
                        if isinstance(row, dict)}
            if isinstance(watched, dict) else {}}}


def _save(change) -> None:
    """One read, ``change`` and one write. Never raises: a brief is not lost
    over a note about it."""
    if not os.path.isdir(os.path.dirname(STORE) or "."):
        return
    try:
        data = load(for_write=True)
        change(data)
        atomic_write.write_json(STORE, data)
    except (OSError, ValueError, TypeError) as exc:
        log.warning("could not keep the turns of the year: %s", exc)


def said(rows) -> None:
    """These turns are over for their year: told, or found to have passed."""
    rows = [r for r in rows or () if r]
    if rows:
        _save(lambda data: data["said"].update(
            {r["kind"]: r["season"] for r in rows}))


# ---------------------------------------------------------------------------
# Where the house is, and which year a day belongs to
# ---------------------------------------------------------------------------

def place(config_dir: str | None = None) -> tuple[float, float] | None:
    """The house's latitude and longitude off Core's config, or None: with
    no place there is no longest night and no season, so nothing is said."""
    folder = config_dir or os.environ.get("BRAIN_CONFIG_DIR", "/config")
    try:
        with open(os.path.join(folder, ".storage", "core.config"),
                  encoding="utf-8") as fh:
            data = json.load(fh)["data"]
        lat, lon = float(data["latitude"]), float(data["longitude"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def season_start(day: dt.date, lat: float) -> dt.date:
    """The midsummer the cold season holding ``day`` is counted from: the
    first of July in the north, of January in the south."""
    if lat < 0:
        return dt.date(day.year, 1, 1)
    return dt.date(day.year if day.month >= 7 else day.year - 1, 7, 1)


# ---------------------------------------------------------------------------
# The longest night and the longest day
# ---------------------------------------------------------------------------

def _sun_longitude(ts: float) -> float:
    """Where the sun is along its year, in degrees, to about 0.01: a quarter
    of an hour of the solstice's own moment."""
    days = ts / DAY_S - 10957.5
    turn = math.radians(357.528 + 0.9856003 * days)
    return (280.460 + 0.9856474 * days + 1.915 * math.sin(turn)
            + 0.020 * math.sin(2 * turn)) % 360


def solstice(year: int, longitude: int) -> float:
    """When the sun reaches 90 degrees (June) or 270 (December)."""
    ts = dt.datetime(year, 6 if longitude == 90 else 12, 21, 12,
                     tzinfo=dt.timezone.utc).timestamp()
    for _ in range(4):
        off = (longitude - _sun_longitude(ts) + 180) % 360 - 180
        ts += off * 365.2422 * DAY_S / 360
    return ts


def daylight(lat: float, tilt: float) -> float:
    """Hours from sunrise to sunset, 0 or 24 where there is neither."""
    lat, tilt = math.radians(lat), math.radians(tilt)
    x = ((math.sin(math.radians(HORIZON)) - math.sin(lat) * math.sin(tilt))
         / (math.cos(lat) * math.cos(tilt)))
    return 24 / math.pi * math.acos(max(-1.0, min(1.0, x)))


def sun_turn(now: float, tz: dt.tzinfo, here: tuple[float, float]) -> dict | None:
    """Today as the longest day, or tonight as the longest night."""
    lat, lon = here
    summer = math.copysign(TILT, lat)
    short, long = daylight(lat, -summer), daylight(lat, summer)
    if not 0 < short < long < 24 or long - short < MIN_DIFFERENCE_H:
        return None
    today = dt.datetime.fromtimestamp(now, tz).date()
    for kind, longitude, line in (
            (NIGHT, 270 if lat > 0 else 90,
             "Tonight is the longest night of the year."),
            (DAY, 90 if lat > 0 else 270,
             "Today is the longest day of the year.")):
        # The night whose middle, or the day whose noon, is nearest to the
        # solstice, by the sun at the house rather than by its clock.
        at_house = solstice(today.year, longitude) + lon * 240
        if kind == NIGHT:
            middle = round(at_house / DAY_S) * DAY_S - lon * 240
            when = middle - DAY_S / 4          # its evening
        else:
            when = (math.floor(at_house / DAY_S) + 0.5) * DAY_S - lon * 240
        if dt.datetime.fromtimestamp(when, tz).date() == today:
            return {"kind": kind, "season": str(today.year), "line": line}
    return None


# ---------------------------------------------------------------------------
# The first frost
# ---------------------------------------------------------------------------

def _hours(rows) -> list[tuple[float, float, float]]:
    """``(start, lowest, average)`` for each hour that carries all three."""
    out = []
    for row in rows or ():
        try:
            start = float(row["start"])
            out.append((start / 1000.0 if start > 1e11 else start,
                        float(row["min"]), float(row["mean"])))
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out)


def _freezing(hour: tuple[float, float, float]) -> bool:
    return hour[1] <= FROST_C and hour[2] <= FROST_MEAN_C


def no_gap(hours: list, since: float, until: float) -> bool:
    """Whether these hours run from ``since`` to ``until`` with no hole a
    frost could have been in."""
    marks = [since] + [h[0] for h in hours if since < h[0] < until] + [until]
    for a, b in zip(marks, marks[1:]):
        if b - a <= GAP_S:
            continue
        beside = [low for at, low, _mean in hours
                  if a - DAY_S <= at <= a or b <= at <= b + DAY_S]
        if b - a > MAX_GAP_S or not beside or min(beside) < NEAR_FREEZING_C:
            return False
    return True


def first_frost(hours: list, now: float, tz: dt.tzinfo, lat: float) -> dict | None:
    """The season's first frost, when it came since yesterday began. A
    season whose first frost is older than that answers with no ``line``."""
    today = dt.datetime.fromtimestamp(now, tz)
    start = season_start(today.date(), lat)
    since = dt.datetime.combine(start, dt.time(), tz).timestamp()
    yesterday = dt.datetime.combine(
        today.date() - dt.timedelta(days=1), dt.time(), tz).timestamp()
    frosts = [h for h in hours if h[0] >= since and _freezing(h)]
    if not frosts:
        return None
    turn = {"kind": FROST, "season": str(start.year), "line": ""}
    first = frosts[0][0]
    if first < yesterday:
        return turn
    if not no_gap(hours, since, first):
        return None
    low = min(h[1] for h in frosts if h[0] <= first + DAY_S / 2)
    hour = (first - yesterday) / 3600
    when = ("yesterday morning" if hour < 12 else
            "yesterday afternoon" if hour < 17 else "last night")
    return {**turn, "line": (
        f"The first frost of the season came {when}: the outdoor "
        f"thermometer went down to {numfmt.temperature(round(low, 1) + 0.0, '°C')}.")}


async def _outdoor(session, eid: str, start: float, now: float) -> list:
    """The outdoor thermometer's hours from ``start``, in °C."""
    import ha_data  # noqa: PLC0415 — see the checks snapshot's own note

    def iso(ts: float) -> str:
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()

    answer = await ha_data._ws_commands(session, [{
        "type": "recorder/statistics_during_period",
        "start_time": iso(start), "end_time": iso(now),
        "statistic_ids": [eid], "period": "hour", "types": ["min", "mean"],
        "units": {"temperature": "°C"}}])
    rows = answer[0] if answer else None
    return _hours(rows.get(eid)) if isinstance(rows, dict) else []


async def frost_turn(session, now: float, tz: dt.tzinfo, lat: float,
                     told: str = "") -> dict | None:
    """`first_frost` off the thermometer the heat model measures against. A
    weather service's reading is not the house's own, so it is not asked;
    nor is anything in a season whose first frost is ``told``."""
    start = season_start(dt.datetime.fromtimestamp(now, tz).date(), lat)
    if told == str(start.year):
        return None
    model = thermal.load()
    eid = str(model.get("outdoor") or "")
    if not eid or model.get("outdoor_modelled"):
        return None
    # Two days first: a season is read only on a morning after a frost.
    if not any(map(_freezing, await _outdoor(session, eid, now - 2 * DAY_S, now))):
        return None
    since = dt.datetime.combine(start, dt.time(), tz).timestamp()
    return first_frost(await _outdoor(session, eid, since, now), now, tz, lat)


# ---------------------------------------------------------------------------
# The first heating
# ---------------------------------------------------------------------------

def _epoch(value) -> float | None:
    try:
        return dt.datetime.fromisoformat(
            str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _says(state: str, action) -> bool:
    """Whether a thermostat can be read at all: in a mode that may heat it
    has to say what it is doing, and in any other it is not heating."""
    return bool(action) or state not in _MAY_HEAT


def thermostats(states, areas: dict[str, str]) -> list[str]:
    """The indoor thermostats that say whether they are heating."""
    out = []
    for st in states or ():
        if not isinstance(st, dict):
            continue
        eid, state = str(st.get("entity_id") or ""), str(st.get("state") or "")
        action = (st.get("attributes") or {}).get("hvac_action")
        if eid.startswith("climate.") and state not in _NO_READING \
                and _says(state, action) \
                and not thermal._area_is_outdoors(areas.get(eid) or ""):
            out.append(eid)
    return out


def spells(rows, since: float, now: float) -> tuple[list, bool]:
    """``([(start, end)] it was heating, whether it was watched all along)``
    from a thermostat's own history between the two moments."""
    marks = []
    for row in rows or ():
        when = _epoch(row.get("last_updated") or row.get("last_changed"))
        if when is not None:
            action = (row.get("attributes") or {}).get("hvac_action")
            marks.append((max(when, since), str(row.get("state") or ""), action))
    marks.sort(key=lambda m: m[0])
    heat, away, unsaid = [], 0.0, 0.0
    for (at, state, action), end in zip(
            marks, [m[0] for m in marks[1:]] + [now]):
        if state in _NO_READING:
            away += end - at
        elif not _says(state, action):
            unsaid += end - at
        elif action == "heating" and end > at:
            if heat and heat[-1][1] >= at:
                heat[-1] = (heat[-1][0], end)
            else:
                heat.append((at, end))
    return heat, away <= MAX_AWAY_S and unsaid < MIN_HEAT_S


def watch(kept: dict, ids: list[str], series: dict, now: float) -> tuple[dict, dict | None]:
    """The watch moved on to ``now``, and the first heating since it was last
    moved on: ``{"at", "entity_id", "quiet_days", "exact"}``, or None.
    ``exact`` is False while brAIn has not itself seen the heating before it.

    ``kept`` is ``{"last": when any of them last stopped heating, "watched":
    {thermostat: {"from", "seen"}}}``. A thermostat that is new, or was not
    seen for longer than history reaches, is watched from now, and the days
    without heating are counted from the newest of all of these."""
    last = ended = kept["last"]
    watched = {eid: dict(row) for eid, row in kept["watched"].items()}
    began: list[tuple[float, str]] = []
    unread = False
    for eid in ids:
        row = watched.get(eid)
        if row is None or now - row["seen"] > WATCH_GAP_S:
            watched[eid] = {"from": now, "seen": now}
            continue
        if not series.get(eid):
            unread = True       # nothing recorded: nobody knows if it heated
            continue
        heat, whole = spells(series[eid], row["seen"], now)
        if sum(end - at for at, end in heat) >= MIN_HEAT_S:
            began.append((heat[0][0], eid))
            ended = max(ended, heat[-1][1])
        elif whole and heat and heat[-1][1] >= now:
            row["seen"] = heat[0][0]    # only just on: the next look judges it
            continue
        watched[eid] = {"from": row["from"] if whole else now, "seen": now}
    # One that has gone from the house holds nothing back.
    watched = {eid: row for eid, row in watched.items()
               if eid in ids or now - row["seen"] <= WATCH_GAP_S}
    first = None
    if began and not unread:
        at, eid = min(began)
        since = max([last] + [row["from"] for row in watched.values()])
        first = {"at": at, "entity_id": eid, "exact": since == last,
                 "quiet_days": int((at - since) // DAY_S)}
    return {"last": ended, "watched": watched}, first


async def heating_turn(session, states, now: float, tz: dt.tzinfo, lat: float,
                       areas: dict[str, str]) -> dict | None:
    """Move the watch on, and the season's first heating when that is it."""
    import ha_data  # noqa: PLC0415 — see the checks snapshot's own note

    ids = thermostats(states, areas)
    if not ids or not areas:
        # Before the first checks pass no thermostat has a room, and a watch
        # moved on now would use up a first heating it cannot name.
        return None
    kept = load()["heating"]
    seen = [row["seen"] for eid, row in kept["watched"].items()
            if eid in ids and now - row["seen"] <= WATCH_GAP_S]
    series: dict = {}
    if seen:
        start = dt.datetime.fromtimestamp(min(seen), dt.timezone.utc)
        end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
        series = ha_data.series_by_entity(await ha_data._rest_get(
            session, ha_data.history_path(start), timeout=60,
            params=ha_data.history_params(ids, end)))
    kept, first = watch(kept, ids, series, now)
    _save(lambda data: data.update(heating=kept))
    # One in no room may be a pool or a car: it is watched, never named.
    room = areas.get(first["entity_id"]) if first else ""
    if not room or first["quiet_days"] < QUIET_DAYS:
        return None
    today = dt.datetime.fromtimestamp(now, tz).date()
    came = dt.datetime.fromtimestamp(first["at"], tz)
    ago = (today - came.date()).days
    turn = {"kind": HEATING, "line": "",
            "season": str(season_start(came.date(), lat).year)}
    if ago > 1:
        return turn
    return {**turn, "line": (
        f"The heating came on in the {room} {'yesterday ' if ago else ''}at "
        f"{numfmt.house_clock(came.hour, came.minute)}, for the first time in "
        f"{'' if first['exact'] else 'at least '}{first['quiet_days']} days.")}


# ---------------------------------------------------------------------------
# This morning's
# ---------------------------------------------------------------------------

async def this_morning(session, states, now: float, tz: dt.tzinfo,
                       areas: dict[str, str]) -> list[dict]:
    """The turns to say this morning, as ``{"kind", "season", "line"}``. The
    caller hands back what it sent to `said`."""
    here = place()
    if here is None:
        return []
    told = load()["said"]
    found = [sun_turn(now, tz, here)]
    for ask in (lambda: frost_turn(session, now, tz, here[0], told.get(FROST, "")),
                lambda: heating_turn(session, states, now, tz, here[0], areas)):
        try:
            found.append(await ask())
        except Exception as exc:  # noqa: BLE001 — a sentence lost, not the brief
            log.info("could not read a turn of the year: %s", exc)
    found = [t for t in found if t and told.get(t["kind"]) != t["season"]]
    said(t for t in found if not t["line"])
    return [t for t in found if t["line"]]


def summary() -> dict:
    """What was said and how the watch stands, for the diagnostics: counts
    and years, never a name."""
    kept = load()
    froms = [row["from"] for row in kept["heating"]["watched"].values()]
    since = max([kept["heating"]["last"]] + froms) if froms else 0
    return {"said": kept["said"], "thermostats_watched": len(froms),
            "no_heating_since": int(since)}


__all__ = ["DAY", "FROST", "HEATING", "NIGHT", "QUIET_DAYS", "daylight",
           "first_frost", "load", "no_gap", "place", "said", "season_start",
           "solstice", "spells", "summary", "sun_turn", "this_morning",
           "thermostats", "watch"]
