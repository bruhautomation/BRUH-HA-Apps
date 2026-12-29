"""One thing in the house that says when it settles or wakes.

`rhythm.py` measures a house from what people did in it, all of it
together: the last thing anybody did is the house settling. In a house
where somebody is on their phone until all hours that last thing falls
anywhere, and the clearest bedtime it has, the script a person runs every
night on the way up, was lost among the rest. The mornings have the same
gap: nobody opens an app before the first coffee, and a toothbrush in its
holder saw every one of them.

So a day also keeps, by name, the scripts and scenes a person ran that
evening and the first use of the few sensors that move only when somebody
uses the thing they are on. Each is a source of its own beside the ones in
`rhythm.SOURCES`: never merged with them, answered by the same arithmetic
and the same floors, and named in the answer's `source`.

A thing has to earn that. It has to have happened on most days of its half
of the week and still be happening (`_recurs`), and the rest of the house
has to agree that it is the end of the day or the start of it: a film scene
at nine is run on most nights too, and people are still up an hour after it
(`_apart`). A script an automation runs is not a person's and is never
kept. A sensor has three more ways to be wrong, and each has its gate: one
that fires in the small hours is a cat or a draught (`NIGHT_SHARE`), one
that starts at the same minute every day is a timer (`TIMER_SPREAD_MIN`),
and motion, presence and anything that runs by itself are never asked
(`used_by_hand`), which is the rule `rhythm.py` already had.
"""
from __future__ import annotations

import re

import asleep
from circular import MINUTES_PER_DAY, circular_median, circular_spread

DAY_START_MIN = 4 * 60
# The hours an evening run may be a bedtime in: from here to the end of the
# house day.
EVENING_MIN = asleep.BED_FROM_H * 60
# A first use later than this is not the morning.
MORNING_END_MIN = 12 * 60
# The middle of the night, in clock minutes. After midnight is still bedtime
# in many homes, so it does not start there.
NIGHT_FROM_MIN = 60
# Fires in it on more of its days than this: not only people move it.
NIGHT_SHARE = 0.1
# "Most days", over every day since it was first seen, and over the latest
# few, so one that stopped in the spring stops answering.
MIN_SHARE = 0.6
RECENT_DAYS = 7
# The household was still up, or already up, by more than this.
APART_MIN = 60
# People are never this exact. A timer is.
TIMER_SPREAD_MIN = 2.0
# Kept in the store at once. The ones seen on the largest share of days stay.
MAX_THINGS = 24

# What a person has to pick up, open or turn on for its sensor to move.
_USED = re.compile(
    r"\b(tooth ?brush|kettle|shower|toilet|tap|faucet|razor|shaver|"
    r"hair ?dryer|coffee|espresso|drawer|cupboard|wardrobe|fridge|"
    r"refrigerator|medicine|pill ?box)\b", re.I)
_ROOM_DOOR = re.compile(r"\b(bathroom|kitchen|bedroom)\b", re.I)
_NOT_PEOPLE = re.compile(r"\b(cat|dog|pet)\b", re.I)
_DOOR_CLASSES = frozenset({"door", "opening"})
_USE_CLASSES = _DOOR_CLASSES | {"", "running", "moving", "vibration"}
_IN_USE = frozenset({"on", "running", "active", "in use", "in_use",
                     "brushing", "brewing", "heating"})
_NO_READING = frozenset({"", "unknown", "unavailable", "none"})


def _order(minute: int) -> int:
    return (int(minute) - DAY_START_MIN) % MINUTES_PER_DAY


# ---------------------------------------------------------------------------
# What may be one
# ---------------------------------------------------------------------------

def used_by_hand(states: dict, entities, devices) -> dict[str, str]:
    """``{entity_id: name}`` of the sensors that move when somebody uses
    the thing they are on: a real device's, never motion or presence, and
    only where the name says what is being used."""
    by_device = {d.get("id"): d for d in devices or () if isinstance(d, dict)}
    out = {}
    for row in entities or ():
        eid = str(row.get("entity_id") or "")
        domain = eid.split(".", 1)[0]
        device = by_device.get(row.get("device_id"))
        if (domain not in ("binary_sensor", "sensor") or not device
                or row.get("entity_category") or row.get("disabled_by")
                or row.get("hidden_by") or row.get("platform") == "mobile_app"):
            continue
        attrs = (states.get(eid) or {}).get("attributes") or {}
        kind = str(attrs.get("device_class") or "")
        if domain == "sensor":
            if attrs.get("unit_of_measurement") or kind not in ("", "enum"):
                continue
        elif kind not in _USE_CLASSES:
            continue
        thing = str(device.get("name_by_user") or device.get("name") or "")
        name = str(attrs.get("friendly_name") or thing or eid)
        said = f"{thing} {name}"
        if _NOT_PEOPLE.search(said):
            continue
        if _USED.search(said) or (kind in _DOOR_CLASSES
                                  and _ROOM_DOOR.search(said)):
            out[eid] = name
    return out


def _script_name(eid: str, name: str) -> str:
    kind = eid.split(".", 1)[0]
    name = name or eid
    return (f"the {name}" if re.search(rf"\b{kind}\b", name, re.I)
            else f"the {name} {kind}")


# ---------------------------------------------------------------------------
# Keeping them
# ---------------------------------------------------------------------------

def runs(actions, causes) -> list[tuple[str, float, str]]:
    """``(entity_id, ts, name)`` for each script or scene a person ran."""
    out = []
    for action in actions or ():
        eid = str(action.get("entity_id") or "")
        state = str(action.get("state") or "").lower()
        if action.get("cause") not in causes or not action.get("ts"):
            continue
        # A script is on while it runs and off when it is done; a scene's
        # state is the moment it was last used.
        if (eid.startswith("script.") and state == "on") or (
                eid.startswith("scene.") and state not in _NO_READING):
            out.append((eid, float(action["ts"]),
                        _script_name(eid, str(action.get("name") or ""))))
    return out


def uses(actions, sensors: dict[str, str], starts=(),
         restored_s: float = 0.0) -> list[tuple[str, float, str]]:
    """``(entity_id, ts, name)`` for each time one of ``sensors`` said its
    thing came into use. Coming back after no reading, or just after Home
    Assistant started, is not that."""
    out, was = [], {}
    for action in sorted(actions or (), key=lambda a: a["ts"]):
        eid = str(action.get("entity_id") or "")
        if eid not in sensors:
            continue
        ts, state = float(action["ts"]), str(action.get("state") or "").lower()
        before, was[eid] = was.get(eid), state
        if (state in _IN_USE and before not in _NO_READING
                and before not in _IN_USE
                and not any(0 <= ts - s < restored_s for s in starts)):
            out.append((eid, ts, sensors[eid]))
    return out


def keep_run(row: dict, eid: str, minute: int) -> bool:
    """File an evening's run in its day. The latest of the evening stays."""
    if _order(minute) < _order(EVENING_MIN):
        return False
    mine = row.setdefault("runs", {})
    mine[eid] = max(int(mine.get(eid, minute)), minute, key=_order)
    return True


def keep_use(row: dict, eid: str, minute: int) -> bool:
    """File a morning's first use in its day, and any use in the night."""
    if NIGHT_FROM_MIN <= minute < DAY_START_MIN:
        night = row.setdefault("night", [])
        if eid not in night:
            night.append(eid)
        return True
    if not DAY_START_MIN <= minute < MORNING_END_MIN:
        return False
    mine = row.setdefault("uses", {})
    mine[eid] = min(int(mine.get(eid, minute)), minute)
    return True


def _in(row: dict, field: str) -> dict:
    mine = row.get(field)
    return mine if isinstance(mine, dict) else {}


def prune(days: dict, names: dict) -> dict:
    """Keep the store to ``MAX_THINGS``, the most regular first, and return
    the names of the ones still in it."""
    keys = sorted(days)
    seen: dict[str, list[int]] = {}
    for at, key in enumerate(keys):
        row = days[key]
        for eid in {*_in(row, "runs"), *_in(row, "uses"),
                    *(row.get("night") or ())}:
            seen.setdefault(eid, []).append(at)
    ranked = sorted(seen, key=lambda e: (-len(seen[e]) / (len(keys) - seen[e][0]),
                                         -len(seen[e]), e))
    kept = set(ranked[:MAX_THINGS])
    if len(ranked) > MAX_THINGS:
        for row in days.values():
            for field in ("runs", "uses"):
                if field in row:
                    row[field] = {e: m for e, m in _in(row, field).items()
                                  if e in kept}
            if row.get("night"):
                row["night"] = [e for e in row["night"] if e in kept]
    return {eid: str(names.get(eid) or eid) for eid in sorted(kept)}


# ---------------------------------------------------------------------------
# Which of them answer
# ---------------------------------------------------------------------------

def _recurs(had: list[bool]) -> bool:
    """Whether it happened on most days since it was first seen, and on
    most of the latest ones."""
    if True not in had:
        return False
    since = had[had.index(True):]
    late = since[-RECENT_DAYS:]
    return (sum(since) >= MIN_SHARE * len(since)
            and sum(late) > len(late) / 2)


def _apart(row: dict, eid: str, store: str, things) -> bool:
    """Whether the household was still doing things well after this run, or
    was already doing them well before this use. ``things`` are the ones
    whose word counts: a timer at six says nobody is up."""
    end = "last" if store == "runs" else "first"
    mine = _order(_in(row, store)[eid])
    others = [r.get(end) for r in (row, _in(row, "alarm"), _in(row, "buttons"))]
    others += [m for e, m in _in(row, store).items() if e != eid and e in things]
    sign = 1 if store == "runs" else -1
    return any(sign * (_order(m) - mine) > APART_MIN
               for m in others if isinstance(m, int))


def _steady(rows: list[dict], eid: str, store: str, min_days: int) -> bool:
    """Whether this one thing keeps a time a person keeps."""
    mine = [_in(r, store)[eid] for r in rows if eid in _in(r, store)]
    if len(mine) < min_days or not _recurs([eid in _in(r, store) for r in rows]):
        return False
    if store == "runs":
        return True
    nights = sum(eid in (r.get("night") or ()) for r in rows)
    return (nights <= NIGHT_SHARE * len(mine)
            and circular_spread(mine, circular_median(mine)) >= TIMER_SPREAD_MIN)


def answers(rows: list[dict], field: str, min_days: int) -> dict[str, list[dict]]:
    """``{entity_id: its days}`` for each thing that can say when these days
    end (``field`` "last") or begin ("first"). ``rows`` are one half of the
    week, oldest first."""
    store = "runs" if field == "last" else "uses"
    steady = [eid for eid in sorted({e for r in rows for e in _in(r, store)})
              if _steady(rows, eid, store, min_days)]
    out = {}
    for eid in steady:
        mine = [r for r in rows if eid in _in(r, store)]
        if sum(_apart(r, eid, store, steady) for r in mine) > len(mine) / 2:
            continue
        out[eid] = [{field: _in(r, store)[eid], "dow": r.get("dow")}
                    for r in mine]
    return out


__all__ = ["DAY_START_MIN", "answers", "keep_run", "keep_use", "prune",
           "runs", "used_by_hand", "uses"]
