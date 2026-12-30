"""A vacuum that goes out tonight with no water in its tank.

A robot that washes the floor while everybody sleeps says its clean water is
low when the last run ends, in the small hours, and nothing comes of it until
the next run starts, finds the tank dry and stops. The morning then hears
about a clean that is already lost. The one useful moment is the evening in
between, when somebody is up and the tank is a minute's work.

So this speaks in the evening and at no other time (`window`): from
`EVENING_FROM_H` until the household's quiet hours begin or the hour the
vacuum usually leaves, whichever is first. And only about a vacuum that does
go out at night, read off its own last days (`night_starts`): one somebody
sends round after lunch is standing next to the person who will fill it.

A low tank is read off a sensor on the vacuum's own device that names water
and says it is short of it. The dirty water tank is the other tank, and an
empty one of those is good news.
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from ._util import House

log = logging.getLogger("brain.checks.tanks")

CHECK = "chore.water_low"

# When the evening starts, and when it has ended with no quiet hours set.
EVENING_FROM_H, EVENING_TO_H = 18, 23
# At least this much evening, for quiet hours that start early.
EVENING_LEAST_H = 2
# A run starting between these hours is one nobody is up for.
NIGHT_FROM_H, NIGHT_TO_H = 22, 6
# The days of its runs that are read, and the nights of them it takes, more
# than half of all its runs, to say it goes out at night.
RUN_DAYS = 10
MIN_NIGHTS = 3

_WATER = re.compile(r"\bwater\b", re.I)
_DIRTY = re.compile(r"\b(dirty|waste|grey|gray|used|sewage|heater)\b", re.I)
_SHORT = re.compile(r"\b(low|empty|dry|no water|shortage|refill|missing water)\b",
                    re.I)
# A state that says "not low" with the same word in it.
_FINE = re.compile(r"\b(not|no warning|none|ok|normal|full)\b", re.I)


def _words(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def is_low(entity_id: str, name: str, state) -> bool:
    """Whether this reading says a clean water tank needs filling."""
    domain = entity_id.split(".", 1)[0]
    called = _words(f"{entity_id.split('.', 1)[-1]} {name}")
    said = _words(state)
    if domain not in ("sensor", "binary_sensor") or _DIRTY.search(called):
        return False
    if domain == "binary_sensor":
        return bool(said == "on" and _WATER.search(called)
                    and _SHORT.search(called))
    return bool((_WATER.search(called) or _WATER.search(said) or "tank" in called)
                and _SHORT.search(said) and not _FINE.search(said))


def low_now(states) -> list[str]:
    """The sensors that say so among ``states``, by the state alone: which
    of them are a vacuum's is the check's to find out."""
    return sorted(eid for eid, st in (states or {}).items()
                  if isinstance(st, dict) and is_low(
                      eid, (st.get("attributes") or {}).get("friendly_name")
                      or st.get("name") or "", st.get("state")))


def _tanks(house: House) -> list[tuple[str, str]]:
    """``(vacuum, its low tank sensor)``."""
    out = []
    for eid in low_now(house.states):
        if not house.enabled(eid):
            continue
        vacuum = next((o for o in sorted(house.siblings(eid))
                       if o.startswith("vacuum.") and o in house.states
                       and house.enabled(o)), "")
        if vacuum:
            out.append((vacuum, eid))
    return out


def in_evening(local: dt.datetime, quiet_from: int | None) -> bool:
    """Whether somebody can still be told before the night."""
    end = quiet_from if quiet_from is not None and 12 < quiet_from \
        < EVENING_TO_H else EVENING_TO_H
    return min(EVENING_FROM_H, end - EVENING_LEAST_H) <= local.hour < end


# When each low sensor went from a reading that was not low to a low one, as
# the last pass read it off the recorder (`low_since`).
LOW_SINCE: dict[str, float] = {}


def low_since(eid: str, name: str, series) -> float:
    """When this tank was last seen to go low, or 0.0 when it has been low
    for as long as is recorded. A blip offline or a restart in the middle of
    a low spell is still that spell, whatever its `last_changed` says."""
    import actions  # noqa: PLC0415 — panel-local

    since, fine = 0.0, False
    for row in series or ():
        state = str((row or {}).get("state") or "")
        if state.lower() in ("", "unknown", "unavailable"):
            continue
        low = is_low(eid, name, state)
        if low and fine:
            since = actions.parse_when(row.get("last_changed")
                                       or row.get("last_updated")) or since
        fine = not low
    return since


async def runs(session, snap: dict, now: float) -> dict | None:
    """The recorded states over `RUN_DAYS` of each vacuum with a low tank and
    of the tank's sensor, by entity: {} while none has one, None when the
    recorder did not answer."""
    import ha_data  # noqa: PLC0415 — panel-local

    try:
        ids = sorted({e for pair in _tanks(House(snap)) for e in pair})
        if not ids:
            return {}
        end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
        raw = await ha_data._rest_get(  # noqa: SLF001
            session, ha_data.history_path(end - dt.timedelta(days=RUN_DAYS)),
            timeout=60, params=ha_data.history_params(
                ids, end, minimal=True, no_attributes=True))
        return ha_data.series_by_entity(raw) if isinstance(raw, list) else None
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read when a vacuum runs: %s", exc)
        return None


def _starts(series, tz) -> list[dt.datetime]:
    """When each run began. Going on after a pause is not another."""
    import actions  # noqa: PLC0415 — panel-local

    out, was = [], None
    for row in series or ():
        state = str((row or {}).get("state") or "").lower()
        if state in ("", "unknown", "unavailable"):
            continue
        at = actions.parse_when(row.get("last_changed")
                                or row.get("last_updated"))
        if state == "cleaning" and at and was not in (None, "cleaning", "paused"):
            out.append(dt.datetime.fromtimestamp(at, tz))
        was = state
    return out


def night_starts(series, tz) -> list[dt.datetime]:
    """Its runs that began at night, when that is when it usually goes."""
    every = _starts(series, tz)
    nights = [w for w in every
              if w.hour >= NIGHT_FROM_H or w.hour < NIGHT_TO_H]
    # A run stopped and sent again is one night.
    days = {(w - dt.timedelta(hours=NIGHT_TO_H)).date() for w in nights}
    if len(days) < MIN_NIGHTS or 2 * len(nights) <= len(every):
        return []
    return nights


def water_low(snap: dict, now: float) -> list[dict]:
    """A vacuum that cleans at night, with its water tank low this evening."""
    import baselines  # noqa: PLC0415 — panel-local
    import circular  # noqa: PLC0415 — panel-local
    import numfmt  # noqa: PLC0415 — panel-local

    tz, _name = baselines.house_timezone()
    local = dt.datetime.fromtimestamp(now, tz)
    if not in_evening(local, snap.get("quiet_from")):
        return []
    house = House(snap)
    out, seen = [], set()
    for vacuum, eid in _tanks(house):
        nights = night_starts((snap.get("vacuum_runs") or {}).get(vacuum), tz)
        if vacuum in seen or not nights:
            continue
        if not (house.should_report(eid, CHECK)
                and house.should_report(vacuum, CHECK)):
            continue
        usual = circular.circular_median([w.hour * 60 + w.minute
                                          for w in nights])
        # Already gone, or going now: too late to be told.
        if usual >= 12 * 60 and local.hour * 60 + local.minute >= usual:
            continue
        seen.add(vacuum)
        LOW_SINCE[eid] = low_since(eid, house.name(eid),
                                   (snap.get("vacuum_runs") or {}).get(eid))
        device = house.device_of(vacuum)
        name = house.device_name(device) if device else house.name(vacuum)
        at = numfmt.house_clock(int(usual) // 60, int(usual) % 60)
        out.append({
            "text": f"{name} is low on water and usually cleans at night",
            "detail": (f"{house.name(eid)} says the clean water tank is low. "
                       f"{name} usually starts at about {at}, and it stops "
                       "when the tank runs dry." + house.placed(vacuum, name)),
            "fix": "Fill the clean water tank before tonight's run.",
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return out


CHECKS = [
    {"id": CHECK, "area": "devices",
     "title": "A vacuum's water tank low before a night run",
     "needs": ("states", "registry", "vacuum_runs"), "run": water_low},
]

__all__ = ["CHECK", "CHECKS", "in_evening", "is_low", "low_now",
           "night_starts", "runs", "water_low"]
