"""How often this house has something open at this hour of the week.

`baselines.py` answers "is this reading unusual" and cannot answer it for
a door, because it measures medians and spreads over numbers and a door
has neither. So the one question people most want their house to notice
at bedtime — *is anything open, unlocked or ajar that usually is not* —
had no measurement behind it at all, and any rule for it would have been
a threshold somebody guessed.

What a binary entity has instead of a median is **how much of the time it
is open**, and that is a different arithmetic: for each hour of the week,
the seconds it spent open over the seconds it was observed at all. A back
door open at 23:40 is news in a house that has it shut at that hour on 49
nights out of 50, and is not news in one where it stands open all summer.

Four things keep this bounded and honest.

**Only closures**, not every binary entity in the house. A hall motion
sensor being on at midnight is not a thing anybody wants told about, and
including it would bury the one row that matters. Doors, windows, locks,
covers and garages — chosen by device class and domain, which is what
Home Assistant already knows about them.

**Time-weighted, never sampled.** Counting "how many times was it open
when we looked" answers a question about the polling, not the door: a
door open for ten minutes and one open for ten hours look identical to a
sampler that catches each once.

**A bucket has to have been watched.** Four weeks gives four hours of
observation in each hour-of-week bucket at best, and a recorder that was
purged or an entity added on Tuesday gives less. Below
`MIN_OBSERVED_S` a bucket says nothing rather than reporting a fraction
of a fraction.

**And it decides nothing.** It answers "how much of this hour is this
normally open", and the check decides whether that is worth saying — the
same split `baselines.py` keeps, and for the same reason: a measurement
that also raised alarms would be two rules in one place with the
threshold invisible.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import time

log = logging.getLogger("brain.closures")

STORE = os.environ.get("BRAIN_CLOSURE_FILE", "/data/closures.json")

HISTORY_DAYS = 28
SECONDS_PER_HOUR = 3600.0

# What counts as a closure. A motion sensor is not one, and neither is a
# plug: the question is "what is open that shouldn't be", and these are
# the classes Home Assistant already uses to say so.
DOOR_CLASSES = frozenset({
    "door", "garage_door", "window", "opening",
})
COVER_CLASSES = frozenset({
    "door", "garage", "window", "gate", "awning", "shutter", "blind",
    "curtain",
})
# The states that mean "not shut", per domain.
OPEN_STATES = frozenset({"on", "open", "opening", "unlocked"})
SHUT_STATES = frozenset({"off", "closed", "closing", "locked"})

# A bucket watched for less than this is not a measurement. Four weeks
# gives four hours per bucket at best; anything under an hour is a
# recorder that was purged or an entity added part-way through.
MIN_OBSERVED_S = 3600.0
# And the whole entity needs enough of them, or a door added on Friday
# has a confident answer about Friday and nothing else.
MIN_BUCKETS = 24
# Fetching raw history is the expensive half, so this is bounded on
# purpose: a house with more closures than this has bigger questions.
MAX_ENTITIES = 60
# One history request per batch of ids.
BATCH = 15
# Read open for this long, a closure is how the house stands, not something
# that happened in a night.
STANDING_S = 7 * 86400.0


def is_closure(entity_id: str, attrs: dict) -> bool:
    """Whether this entity is a thing that can be left open.

    Domain first, then device class — a `binary_sensor` with no class is
    not a door, and guessing that it is would fill the list with motion.
    """
    domain = str(entity_id or "").split(".", 1)[0]
    klass = str((attrs or {}).get("device_class") or "")
    if domain == "lock":
        return True
    if domain == "cover":
        return klass in COVER_CLASSES or not klass
    if domain == "binary_sensor":
        return klass in DOOR_CLASSES
    return False


def _way_in(entity_id: str, attrs: dict) -> int:
    """Where a closure stands when the cap has to choose: a lock, then a
    door, garage door or gate, then a window, then a blind. By id alone
    every lock sorted last, behind sixty windows and blinds."""
    if str(entity_id or "").startswith("lock."):
        return 0
    klass = str((attrs or {}).get("device_class") or "")
    if klass in ("door", "garage_door", "garage", "gate"):
        return 1
    return 2 if klass in DOOR_CLASSES else 3


def candidates(states: dict) -> list[str]:
    """The closures worth measuring, in a stable order.

    Sorted before capping so the cap takes the *same* entities every
    night — an arbitrary set that changed nightly would give half the
    house a baseline that keeps appearing and disappearing.
    """
    out = []
    for eid, st in (states or {}).items():
        if not isinstance(st, dict):
            continue
        if st.get("state") in ("unavailable", "unknown", None):
            continue
        if is_closure(eid, st.get("attributes") or {}):
            out.append((_way_in(eid, st.get("attributes") or {}), eid))
    return [eid for _rank, eid in sorted(out)][:MAX_ENTITIES]


# ---------------------------------------------------------------------------
# The arithmetic
# ---------------------------------------------------------------------------

def _parse(stamp: str) -> float | None:
    try:
        text = str(stamp).replace("Z", "+00:00")
        when = dt.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.timestamp()


def spread_interval(start: float, end: float, tz: dt.tzinfo,
                    into: dict[int, float]) -> None:
    """Add the seconds between two instants to the buckets they fall in.

    An interval routinely spans many hours — a door shut on Friday and
    opened on Monday is one interval across sixty buckets — so this walks
    the hour boundaries rather than charging the whole span to whichever
    bucket it started in, which is how a rarely-changing entity would
    otherwise report almost every hour as unobserved.
    """
    import baselines  # noqa: PLC0415 — one hour_of_week, one home

    if end <= start:
        return
    cursor = start
    while cursor < end:
        local = dt.datetime.fromtimestamp(cursor, tz)
        bucket = baselines.hour_of_week(cursor, tz)
        top = local.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        step = min(top.timestamp(), end)
        into[bucket] = into.get(bucket, 0.0) + (step - cursor)
        # A clock that does not advance is an infinite loop, and a DST
        # boundary is exactly where that could happen.
        cursor = step if step > cursor else cursor + SECONDS_PER_HOUR


def _reads(points: list) -> list[tuple[float, bool | None]]:
    """One entity's history as (when, open), oldest first. None is a gap: a
    sensor that is unavailable is not still open."""
    rows = []
    for point in points or []:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        when = _parse(point[0])
        state = str(point[1] or "").lower()
        if when is None:
            continue
        rows.append((when, state in OPEN_STATES
                     if state in OPEN_STATES | SHUT_STATES else None))
    return sorted(rows, key=lambda r: r[0])


def read_open_since(points: list, was: float | None = None) -> float | None:
    """Since when a closure has read nothing but open, dropouts aside; None
    when the last thing it read is shut. ``was`` is the last pass's answer,
    which stands while nothing here reads shut: the recorder forgets after a
    few days what stands open for months."""
    since = None
    for when, is_open in _reads(points):
        if is_open is False:
            since = was = None
        elif is_open and since is None:
            since = when
    return since if since is None or was is None else min(since, was)


def build_entity(points: list, tz: dt.tzinfo, now: float) -> dict | None:
    """One entity's history as open-seconds and watched-seconds per bucket."""
    rows = _reads(points)
    known = sum(1 for _when, is_open in rows if is_open is not None)
    if known < 2:
        return None

    watched: dict[int, float] = {}
    opened: dict[int, float] = {}
    for i, (start, is_open) in enumerate(rows):
        if is_open is None:
            continue
        end = rows[i + 1][0] if i + 1 < len(rows) else now
        spread_interval(start, end, tz, watched)
        if is_open:
            spread_interval(start, end, tz, opened)

    buckets = {}
    for hour, seen in watched.items():
        if seen < MIN_OBSERVED_S:
            continue
        buckets[str(hour)] = {
            "open": round(opened.get(hour, 0.0) / seen, 4),
            "hours": round(seen / SECONDS_PER_HOUR, 2),
        }
    if len(buckets) < MIN_BUCKETS:
        return None
    total = sum(watched.values()) or 1.0
    return {"buckets": buckets,
            "overall": round(sum(opened.values()) / total, 4),
            "changes": known}


def usual_open(entry: dict, bucket: int) -> float | None:
    """How much of this hour of the week this is normally open, or None.

    `None` is "this house has not been watched at this hour", which is a
    different answer from "it is never open then" and every caller has to
    tell them apart.
    """
    if not entry:
        return None
    row = (entry.get("buckets") or {}).get(str(bucket))
    return row["open"] if row else None


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"built_at": 0, "entities": {}}
    if not isinstance(data, dict) or not isinstance(data.get("entities"), dict):
        return {"built_at": 0, "entities": {}}
    return data


def save(payload: dict, path: str | None = None) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    try:
        atomic_write.write_json(target, payload)
    except OSError as exc:
        log.warning("could not write the closure store: %s", exc)


def progress(payload: dict | None = None, path: str | None = None,
             now: float | None = None) -> dict:
    """How much of the week this house's doors have been watched for.

    The unit is an **hour of the week**, because that is what a bucket
    is: `have` is the best-watched entity's count of them, since one door
    with a full picture is what makes the bedtime check sayable at all
    and an average over the house would hide it.
    """
    import baselines  # noqa: PLC0415 — one staleness floor, one home
    import house  # noqa: PLC0415 — panel-local, one shape and one eta

    now = time.time() if now is None else now
    payload = load(path) if payload is None else payload
    entities = payload.get("entities") or {}
    best = max((len(e.get("buckets") or {}) for e in entities.values()
                if isinstance(e, dict)), default=0)
    built = int(payload.get("built_at") or 0) or None
    asked = int(payload.get("asked") or 0)
    common = {"unit": "hours", "need": MIN_BUCKETS, "have": best,
              "detail": {"entities": len(entities)}, "updated_at": built,
              # A bucket needs an hour of watching, and until the week
              # wraps that is one more of them per hour of wall clock.
              "per_unit_s": SECONDS_PER_HOUR, "now": now}

    if payload.get("error"):
        return house.progress(
            state=house.UNAVAILABLE, reason=str(payload["error"])[:200],
            summary=f"The last pass could not measure anything: {payload['error']}.",
            **common)
    if not built:
        return house.progress(
            state=house.NOT_STARTED, reason="no pass has run yet",
            summary=("Nothing measured yet — the first pass runs overnight "
                     f"and reads {HISTORY_DAYS} days of door history."),
            **common)
    if not asked:
        return house.progress(
            state=house.UNAVAILABLE,
            reason="no door, window, lock or cover in this house",
            summary=("No door, window, lock or cover to watch, so there is "
                     "nothing here to be left open."),
            **common)
    if baselines.is_stale(payload, now):
        return house.progress(
            state=house.STALE,
            reason=f"last measured {house.days_ago(built, now)}",
            summary=(f"Measured {house.days_ago(built, now)} — the nightly "
                     "pass has not run since."),
            **common)
    if best >= MIN_BUCKETS:
        return house.progress(
            state=house.READY,
            summary=(f"{house.plural(len(entities), 'closure')} watched of "
                     f"{asked} · the best-watched has {best} hours of the "
                     "week with a picture."),
            **common)
    return house.progress(
        state=house.COLLECTING,
        reason=(f"{asked} closures watched, the best with {best} of the "
                f"{MIN_BUCKETS} hours one needs"),
        summary=(f"{house.plural(asked, 'closure')} watched, none with the "
                 f"{MIN_BUCKETS} hours of history one needs before "
                 "“usually open then” means anything."),
        **common)


class PartHistory(Exception):
    """Some of the entities asked about were answered for and some were not."""


async def fetch_history(session, ids: list[str], start: dt.datetime,
                        end: dt.datetime, *, whole: bool = False
                        ) -> dict | None:
    """Raw state changes per entity — not the bundle's downsampled shape.

    `ha_data.get_history` keeps only the newest `MAX_STATE_CHANGES` of a
    non-numeric series, which is right for a prompt and wrong here: the
    whole point is the weeks behind the last few changes.

    ``end`` is required for the reason :func:`ha_data.history_params`
    spells out: without it Core answers with the single day that follows
    `start`, which here is a day four weeks ago and outside the
    recorder's retention on any default install. That returned `[]` for
    every door in the house, and `[]` is a list — so this read it as "the
    history holds nothing for these ids" rather than as a refusal, and
    `build` wrote an empty store with no error every night. The store
    then looked measured (`built_at` set, `asked: 18`) while holding
    nothing, `snapshot` marked the key unavailable, and
    `evening.left_open` was skipped for the life of the feature.

    A batch that failed leaves its entities out, which reads as a history
    with nothing in it. ``whole`` raises `PartHistory` instead, for a reader
    that compares one entity's history with another's.
    """
    import ha_data  # noqa: PLC0415

    if not ids:
        return {}
    out: dict[str, list] = {}
    answered = asked = 0
    for i in range(0, len(ids), BATCH):
        batch = ids[i:i + BATCH]
        asked += 1
        try:
            raw = await ha_data._rest_get(
                session, ha_data.history_path(start), timeout=90,
                params=ha_data.history_params(
                    batch, end, minimal=True, no_attributes=True))
        except Exception as exc:  # noqa: BLE001 — a batch that failed is a
            # batch that failed; the rest of the house still gets measured.
            log.info("closure history batch failed: %s", exc)
            continue
        if not isinstance(raw, list):
            log.info("closure history batch answered with no list")
            continue
        answered += 1
        for series in raw:
            if not series:
                continue
            eid = series[0].get("entity_id", "")
            if not eid:
                continue
            out[eid] = [
                [(p.get("last_changed") or p.get("last_updated") or ""),
                 p.get("state")]
                for p in series]
    if whole and 0 < answered < asked:
        raise PartHistory(f"{asked - answered} of {asked} did not answer")
    # None is "Core did not answer for any batch"; {} is a house whose
    # history holds nothing for these ids. `build` writes on the second
    # and refuses on the first.
    return out if answered else None


async def build(session, states: dict, now: float | None = None,
                path: str | None = None) -> dict:
    """Measure every closure and write the store. Returns the payload.

    A fetch nothing answered writes nothing and hands back the previous
    store with `error` beside it (`baselines.refused`); a house with no
    closures still writes an empty store.
    """
    now = time.time() if now is None else now
    import baselines  # noqa: PLC0415

    tz, tz_name = baselines.house_timezone()
    ids = candidates(states)
    payload = {"built_at": int(now), "tz": tz_name, "days": HISTORY_DAYS,
               "asked": len(ids), "entities": {}}
    if not ids:
        save(payload, path)
        return payload

    start = dt.datetime.fromtimestamp(now - HISTORY_DAYS * 86400,
                                      tz=dt.timezone.utc)
    series = await fetch_history(
        session, ids, start, dt.datetime.fromtimestamp(now, tz=dt.timezone.utc))
    if series is None:
        return baselines.refused(
            "closures", load(path),
            f"Home Assistant did not answer for any of the {len(ids)} "
            "closures asked about")
    # A series that stops well before the door's own live last change is
    # the recorder missing rows, and the hours it is missing would be
    # measured as "shut": left out, and named, rather than stored as a
    # habit nobody has (`ha_data.history_cutoffs`).
    import ha_data  # noqa: PLC0415
    cut = ha_data.history_cutoffs(
        {eid: [{"last_changed": point[0]} for point in points]
         for eid, points in series.items()}, states, now)
    if cut:
        payload["history_incomplete"] = sorted(cut)
    was = load(path)
    stood = {} if baselines.is_stale(was, now) else was.get("open_since") or {}
    payload["open_since"], shut = {}, set(was.get("seen_shut") or ())
    for eid, points in series.items():
        if any(is_open is False for _when, is_open in _reads(points)):
            shut.add(eid)
        if eid in cut:
            continue
        since = read_open_since(points, stood.get(eid))
        if since is not None:
            payload["open_since"][eid] = int(since)
        built = build_entity(points, tz, now)
        if built:
            name = ((states.get(eid) or {}).get("attributes") or {}).get(
                "friendly_name")
            if name:
                built["name"] = str(name)[:60]
            payload["entities"][eid] = built
    # Kept for good: what was ever seen to shut can.
    payload["seen_shut"] = sorted(shut)
    save(payload, path)
    log.info("closures: %d of %d measured over %d days (%s)",
             len(payload["entities"]), len(ids), HISTORY_DAYS, tz_name)
    return payload


# ---------------------------------------------------------------------------
# A lock's own door sensor, and a dedicated contact on the same door
# ---------------------------------------------------------------------------
#
# Many smart locks publish a door sensor of their own beside the lock, and
# one fitted or calibrated wrong reads open on a shut door all night. A
# house that also has a dedicated contact sensor on that door has the
# answer, and brAIn went on believing the lock's (#1130): the bedtime check,
# the house summary and Morph's night page all said the door was open.
#
# "The same door" is decided from the registries: the lock's sensor is the
# one door- or opening-class binary sensor on the device that carries the
# lock, and its partner is the one binary sensor of class `door` (never
# `opening`, `window` or `garage_door`) in that area on a device of its own
# that carries no lock. Where an area has one of each, no name is read.
# Where it has several, a lock is paired only with the contact its own name
# points at: a word the two share that no other lock and no other contact
# there carries, and no other word against it (`_by_name`). Names that do not
# settle it pair nothing: a guess about which door is which is the one way
# this could hide an open door.
PAIR_CLASSES = frozenset({"door", "opening"})
# The partner has to say it is a DOOR. An `opening`, a window or a garage
# door alone in the same area is another opening, and letting it outvote the
# lock's own sensor would hide a real open door behind a shut window.
PARTNER_CLASSES = frozenset({"door"})


# What a lock or a contact sensor IS, in the words Home Assistant's own
# domains and classes are made of. They name the kind of thing, so a word of
# these shared by two names says nothing about which door.
_KIND_WORDS = frozenset(
    word for name in ("lock", "binary_sensor", *PAIR_CLASSES)
    for word in name.split("_"))


def _words(*texts) -> set[str]:
    """The words of some names. A number is not one: "Lock 2" and
    "Contact 2" were numbered by two different integrations."""
    return {w for text in texts
            for w in re.findall(r"[^\W\d_]{2,}", str(text or "").casefold())}


def _by_name(locks: dict[str, set], contacts: dict[str, set]) -> dict[str, str]:
    """``{lock's door sensor: contact}`` for one area's doors, by the words
    of their names: a word exactly one of the locks and exactly one of the
    contacts carries ties the two, unless each also has a word of its own
    that none beside it has and the other lacks: "Garage main" and "Garage
    side" share a garage and are two doors. One tied to more than one is not
    tied."""
    def alone(side: dict[str, set], key: str) -> set[str]:
        return side[key].difference(*(w for k, w in side.items() if k != key))

    ties: dict[str, set] = {}
    for word in sorted(set().union(*locks.values())
                       & set().union(*contacts.values())):
        ours = [k for k, words in locks.items() if word in words]
        theirs = [k for k, words in contacts.items() if word in words]
        if len(ours) == len(theirs) == 1 and not (
                alone(locks, ours[0]) - contacts[theirs[0]]
                and alone(contacts, theirs[0]) - locks[ours[0]]):
            ties.setdefault(ours[0], set()).add(theirs[0])
    claimed = [c for found in ties.values() for c in found]
    return {lock: next(iter(found)) for lock, found in ties.items()
            if len(found) == 1 and claimed.count(next(iter(found))) == 1}


def door_pairs(states: dict, entities, devices,
               areas=None) -> dict[str, dict]:
    """``{lock_door_sensor: {"lock", "contact"}}`` for the doors whose
    lock's own sensor has a dedicated contact sensor beside it.

    ``areas`` is the area registry, read only to leave a room's own name out
    of the words that tell its doors apart."""
    states = states or {}
    by_id = {str(d["id"]): d for d in devices or ()
             if isinstance(d, dict) and d.get("id")}
    dev_area = {i: str(d.get("area_id") or "") for i, d in by_id.items()}
    area_names = {str(a.get("area_id")): a.get("name") for a in areas or ()
                  if isinstance(a, dict)}
    rows = {str(r["entity_id"]): r for r in entities or ()
            if isinstance(r, dict) and r.get("entity_id")
            and not r.get("disabled_by")}

    def area(row: dict) -> str:
        return str(row.get("area_id") or dev_area.get(
            str(row.get("device_id") or ""), "") or "")

    def door_class(eid: str, row: dict, classes=PAIR_CLASSES) -> bool:
        attrs = (states.get(eid) or {}).get("attributes") or {}
        klass = (attrs.get("device_class") or row.get("device_class")
                 or row.get("original_device_class") or "")
        return eid.startswith("binary_sensor.") and str(klass) in classes

    by_device: dict[str, list[str]] = {}
    for eid, row in rows.items():
        if row.get("device_id"):
            by_device.setdefault(str(row["device_id"]), []).append(eid)
    built_in: list[tuple[str, str, str]] = []
    lock_devices: set[str] = set()
    for device, eids in by_device.items():
        locks = [e for e in eids if e.startswith("lock.")]
        if not locks:
            continue
        lock_devices.add(device)
        sensors = [e for e in eids if door_class(e, rows[e])]
        if len(locks) == 1 and len(sensors) == 1:
            built_in.append((sensors[0], locks[0],
                             area(rows[sensors[0]]) or area(rows[locks[0]])))
    contacts: dict[str, list[str]] = {}
    for eid, row in rows.items():
        device = str(row.get("device_id") or "")
        if (device and device not in lock_devices
                and door_class(eid, row, PARTNER_CLASSES)):
            where = area(row)
            if where:
                contacts.setdefault(where, []).append(eid)
    def named(where: str, *eids: str) -> set[str]:
        """What a person called it: its device's name and any name typed
        over its entities', less the kind of thing, its maker, its model
        and the room."""
        dev = by_id.get(str(rows[eids[0]].get("device_id") or "")) or {}
        said = _words(dev.get("name_by_user") or dev.get("name"),
                      *(rows[e].get("name") for e in eids))
        return said - _KIND_WORDS - _words(
            dev.get("manufacturer"), dev.get("model"), area_names.get(where))

    per_area: dict[str, dict[str, str]] = {}
    for sensor, lock, where in sorted(built_in):
        if where:
            per_area.setdefault(where, {})[sensor] = lock
    out: dict[str, dict] = {}
    for where, locks in per_area.items():
        found = contacts.get(where) or []
        if len(locks) == 1 and len(found) == 1:
            pairs = {next(iter(locks)): found[0]}
        elif found:
            pairs = _by_name({s: named(where, s, lock)
                              for s, lock in locks.items()},
                             {c: named(where, c) for c in found})
        else:
            continue
        for sensor, contact in pairs.items():
            out[sensor] = {"lock": locks[sensor], "contact": contact}
    return out


def _state_of(states, eid: str) -> str:
    st = (states or {}).get(eid) or {}
    return str(st.get("state") or "").lower()


def outvoted(states: dict, pairs: dict | None) -> dict[str, dict]:
    """The lock door sensors to read as SHUT now: the sensor says open,
    its door's dedicated contact says shut, and the lock is locked. A
    contact that says open is never outvoted — that door is open."""
    out: dict[str, dict] = {}
    for sensor, pair in (pairs or {}).items():
        if not isinstance(pair, dict):
            continue
        if (_state_of(states, sensor) == "on"
                and _state_of(states, pair.get("contact")) == "off"
                and _state_of(states, pair.get("lock")) == "locked"):
            out[sensor] = pair
    return out


def disputed(states: dict, pairs: dict | None) -> dict[str, dict]:
    """The lock door sensors whose "open" nobody may state as a fact now:
    the sensor says open, its door's contact says shut, and the lock is NOT
    locked, so `outvoted` does not settle it (#1130 keeps an unlocked
    door's sensor). The door is unlocked either way; whether it is open,
    the two sensors disagree. A reader says "unlocked", or says the
    disagreement as one (`dev.door_disagree`'s words), never "is open"."""
    out: dict[str, dict] = {}
    for sensor, pair in (pairs or {}).items():
        if not isinstance(pair, dict):
            continue
        if (_state_of(states, sensor) == "on"
                and _state_of(states, pair.get("contact")) == "off"
                and _state_of(states, pair.get("lock")) != "locked"):
            out[sensor] = pair
    return out


def own_sensors(states: dict, names: dict | None) -> dict[str, str]:
    """``{door sensor: lock}`` for each lock with one door sensor on its own
    device, whether or not the door has a contact as well (`door_pairs`
    wants one), off the rows the last checks pass named (`_NAMES`). Two of
    either on one device name no door."""
    devices: dict[str, tuple[list, list]] = {}
    for eid, row in (names or {}).items():
        device = str(row.get("device") or "") if isinstance(row, dict) else ""
        if not device or eid not in states:
            continue
        locks, sensors = devices.setdefault(device, ([], []))
        if eid.startswith("lock."):
            locks.append(eid)
        elif (eid.startswith("binary_sensor.")
              and row.get("class") in PAIR_CLASSES):
            sensors.append(eid)
    return {sensors[0]: locks[0] for locks, sensors in devices.values()
            if len(locks) == len(sensors) == 1}


def standing(states: dict, payload: dict | None, seen_from: float
             ) -> dict[str, float]:
    """``{closure: since when}`` for each that reads open now: its own last
    change, or what the nightly pass read (`read_open_since`), which a restart
    or a dropout does not start again. The pass counts only when it is no older
    than ``seen_from``, from where on the caller sees every change itself.
    ``last_changed`` in ``states`` is in epoch seconds."""
    payload = payload or {}
    measured = (payload.get("open_since") or {}
                if float(payload.get("built_at") or 0) >= seen_from else {})
    out = {}
    for eid, row in (states or {}).items():
        if _state_of(states, eid) not in OPEN_STATES:
            continue
        since = [float(t) for t in (row.get("last_changed"), measured.get(eid)) if t]
        if since:
            out[eid] = min(since)
    return out


def opener_locks(names: dict | None, payload: dict | None) -> set[str]:
    """The locks that are a garage door opener's own (on the device that has
    the garage door) and have never read locked: whether its remotes work, not
    whether a door is locked. The door itself is the cover, which stays
    watched. One that was seen locked even once (``seen_shut``), or that the
    nightly pass has not read open for a week, is a lock like any other."""
    payload, rows = payload or {}, {e: r for e, r in (names or {}).items()
                                    if isinstance(r, dict) and r.get("device")}
    openers = {r["device"] for e, r in rows.items()
               if e.startswith("cover.") and r.get("class") == "garage"}
    since = payload.get("open_since") or {}
    built = float(payload.get("built_at") or 0)
    shut = payload.get("seen_shut") or ()
    return {e for e, r in rows.items()
            if e.startswith("lock.") and r["device"] in openers and since.get(e)
            and built - float(since[e]) >= STANDING_S and e not in shut}


def contradicted(states: dict, pairs: dict | None,
                 own: dict[str, str]) -> dict[str, str]:
    """``{sensor: what says otherwise}`` for each door sensor reading open
    that something else on the SAME door answers: its lock reads locked, or
    the door's other sensor reads closed. For a sentence about the house,
    which may call such a door neither open nor shut. One that nothing
    answers is not here, and is believed. ``own`` is `own_sensors`."""
    doors: dict[str, dict] = {s: {"lock": lock} for s, lock in own.items()}
    doors.update((s, p) for s, p in (pairs or {}).items()
                 if isinstance(p, dict))
    out: dict[str, str] = {}
    for sensor, pair in doors.items():
        lock, contact = str(pair.get("lock") or ""), str(pair.get("contact") or "")
        for eid, other in ((sensor, contact), (contact, sensor)):
            if _state_of(states, eid) != "on":
                continue
            if _state_of(states, lock) == "locked":
                out[eid] = lock
            elif _state_of(states, other) == "off":
                out[eid] = other
    return out


__all__ = [
    "HISTORY_DAYS", "MAX_ENTITIES", "MIN_BUCKETS", "MIN_OBSERVED_S", "STORE",
    "PAIR_CLASSES", "PARTNER_CLASSES", "build", "build_entity", "candidates",
    "contradicted", "disputed", "door_pairs", "fetch_history", "is_closure",
    "opener_locks", "outvoted", "own_sensors", "read_open_since",
    "load", "progress", "save", "spread_interval", "standing", "usual_open",
]
