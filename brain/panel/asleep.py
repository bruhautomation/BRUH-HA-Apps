"""Whether the house is asleep: one answer, with since when and from what.

The bedtime check, the brief, the notifications and the situation each
worked this out alone, and none of them read the one thing a household does
on purpose at night: arm the alarm for it. This is the answer they share.

**The alarm first.** A panel armed `armed_home` or `armed_night` in the
evening, with somebody home, is the household saying it has gone to bed.
From then it is asleep until the panel is disarmed or everybody has left,
whatever a restart says in between, and never past `UP_BY_H`. A disarm from
`MORNING_H` on is the household getting up (``up_at``); an earlier one only
takes the alarm's word back.

**Then the usual night**: the settle and wake hours this house was measured
at (`night_window`), else `NIGHT_START_H` to `NIGHT_END_H`.

**The alarm only ever adds to a night.** Every reader keeps what it did on
the clock, the measured rhythm or the hours somebody set, and is asleep as
well while the alarm says so: nobody's quiet hours get shorter, and nothing
urgent waits because of it.

Pure: the states, the clock and the zone come in, and what it remembers of
the night goes out and comes back (`follow`).
"""
from __future__ import annotations

import datetime as dt

import notify_router
import numfmt

# The panel states a household sleeps under.
NIGHT_STATES = frozenset({"armed_home", "armed_night"})
# States that say nothing about whether anybody got up.
NO_NEWS = frozenset({"arming", "pending", "triggered", "unknown",
                     "unavailable", ""})
# The hours a panel armed for the night means bed, and the hour after which
# a disarm is somebody getting up rather than going back out.
BED_FROM_H, MORNING_H, UP_BY_H = 21, 4, 10
# A panel armed earlier in the day than this was not armed for this night.
ARMED_FROM_H = 12
# Every phone away for less than this is a phone, not an empty house.
LEFT_S = 30 * 60
# Until when the morning is still remembered.
FORGET_H = 12

# The usual night until this house has been measured.
NIGHT_START_H = 23
NIGHT_END_H = 6


def _epoch(value) -> float | None:
    """A state's `last_changed` as epoch seconds, or None."""
    try:
        if isinstance(value, (int, float)):
            return float(value)
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when.replace(tzinfo=when.tzinfo or dt.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _state(states: dict, eid: str) -> str:
    return str((states.get(eid) or {}).get("state") or "").lower()


def _somebody_home(states: dict, now: float) -> bool:
    """Whether a person is home, or was within `LEFT_S`, or nothing here
    says who is."""
    people = [states.get(eid) or {} for eid in list(states)
              if eid.startswith("person.")
              and _state(states, eid) not in ("", "unknown", "unavailable")]
    return not people or any(
        str(st.get("state")).lower() == "home"
        or now - (_epoch(st.get("last_changed")) or 0.0) < LEFT_S
        for st in people)


def _armed_tonight(states: dict, night: dt.datetime, now: float
                   ) -> tuple[str, float] | None:
    """``(panel, when)`` of the panel armed for this night, or None."""
    day = night.replace(hour=ARMED_FROM_H)
    last = (night + dt.timedelta(days=1)).replace(hour=MORNING_H)
    found = []
    for eid in list(states):
        if not eid.startswith("alarm_control_panel.") \
                or _state(states, eid) not in NIGHT_STATES:
            continue
        at = _epoch((states.get(eid) or {}).get("last_changed"))
        if at is not None and day.timestamp() <= at <= min(now, last.timestamp()):
            found.append((at, eid))
    if not found:
        return None
    at, eid = min(found)
    return eid, at


def follow(night: dict | None, states: dict, now: float, tz) -> dict:
    """The night as it stands: what `read` is asked, given what the last
    call returned. ``states`` is ``{entity_id: {state, last_changed}}``. {}
    in the daytime; ``panel`` and ``since`` once the alarm says asleep, and
    ``up_at`` once it has said otherwise in the morning."""
    local = dt.datetime.fromtimestamp(now, tz)
    if FORGET_H <= local.hour < BED_FROM_H:
        return {}
    start = local.replace(hour=BED_FROM_H, minute=0, second=0, microsecond=0)
    if local.hour < FORGET_H:
        start -= dt.timedelta(days=1)
    key = int(start.timestamp())
    night = dict(night or {})
    if night.get("night") != key:
        night = {"night": key}
    if night.get("up_at"):
        return night
    late = FORGET_H > local.hour >= UP_BY_H
    if not _somebody_home(states, now):
        return {"night": key}
    panel = night.get("panel")
    if panel:
        state = _state(states, panel)
        if state in NIGHT_STATES or state in NO_NEWS:
            if late:
                night["up_at"] = local.replace(
                    hour=UP_BY_H, minute=0, second=0,
                    microsecond=0).timestamp()
            return night
    other = None if late else _armed_tonight(states, start, now)
    if other:
        return {"night": key, "panel": other[0], "since": other[1]}
    if panel and MORNING_H <= local.hour < FORGET_H:
        at = _epoch((states.get(panel) or {}).get("last_changed"))
        return {**night, "up_at": min(now, at) if at else now}
    return {"night": key}


def night_window(profile: dict | None = None,
                 when: dt.datetime | None = None) -> tuple[int, int]:
    """The hours this house is not usually up, as (start, end).

    Measured where there is a measurement: `rhythm.settle_minute` and
    `rhythm.wake_minute` are what this house actually does, and a fixed
    23–6 is somebody else's evening. The profile is passed in rather than
    loaded, so this stays pure and a caller with no rhythm store — a
    fresh install, a test — gets the fallback and knows it did. So does a
    caller with a profile and no `when`: see below.

    The two are read for the SAME day, which is what makes a window that
    crosses midnight come out as one: a settle of 23:10 and a wake of
    07:20 is (23, 7), and the comparison that reads it handles the wrap.
    """
    if not isinstance(profile, dict) or not profile or when is None:
        # A measured night is measured per KIND of day — a weekday settle
        # and a weekend one are two shapes — so reading one needs to know
        # which day it is, and taking that off the wall clock is the one
        # clock reach this module does not make.
        return NIGHT_START_H, NIGHT_END_H
    import rhythm  # noqa: PLC0415 — panel-local, and only needed here

    settle = rhythm.settle_minute(profile, when)
    wake = rhythm.wake_minute(profile, when)
    if settle is None or wake is None:
        return NIGHT_START_H, NIGHT_END_H
    start = int(settle // 60) % 24
    end = int(wake // 60) % 24
    # A measured pair that lands on the same hour is a house with no
    # night — which is not a thing, so it is a measurement this cannot
    # use. `in_quiet_hours` reads start == end as "no window" for the
    # same reason, and falling back says which answer is being given.
    if start == end:
        return NIGHT_START_H, NIGHT_END_H
    return start, end


def last_night(profile: dict | None, start: float, end: float, tz,
               alarm: list[dict] | None = None) -> tuple[float, float] | None:
    """When the latest night that was wholly inside ``start`` to ``end``
    began and ended, or None: the usual hours (`night_window`), longer where
    the alarm says so. ``alarm`` is its changes in between, oldest first,
    each with ``ts``, ``entity_id`` and ``state``."""
    noon = dt.datetime.fromtimestamp(end, tz).replace(
        hour=FORGET_H, minute=0, second=0, microsecond=0)
    while noon.timestamp() > start:
        eve = noon - dt.timedelta(days=1)
        settle = night_window(profile, eve.replace(hour=BED_FROM_H))[0]
        wake = night_window(profile, noon)[1]
        lo = (eve if settle >= FORGET_H else noon).replace(hour=settle).timestamp()
        hi = noon.replace(hour=wake).timestamp()
        night: dict = {}
        states: dict = {}
        upto = min(end, noon.timestamp() - 1)
        for row in alarm or []:
            if eve.timestamp() <= row["ts"] <= upto:
                states[row["entity_id"]] = {"state": row["state"],
                                            "last_changed": row["ts"]}
                night = follow(night, states, row["ts"], tz)
        night = follow(night, states, upto, tz)
        if night.get("since"):
            lo = min(lo, max(float(night["since"]),
                             eve.replace(hour=BED_FROM_H).timestamp()))
        hi = max(hi, float(night.get("up_at") or 0))
        if start <= lo < hi <= end:
            return lo, hi
        noon = eve
    return None


def by_alarm(night: dict | None) -> bool:
    """Whether the alarm says the house is asleep."""
    return bool((night or {}).get("panel")) and not (night or {}).get("up_at")


def read(night: dict | None, now: float, tz, profile: dict | None = None
         ) -> dict:
    """Whether the house is asleep at ``now``: ``asleep``, ``since`` (when
    the alarm was armed, else None), ``source`` (``alarm``, ``rhythm`` or
    ``hours``) and ``why``, one phrase a person can read ("" while awake)."""
    if by_alarm(night):
        at = dt.datetime.fromtimestamp(float(night["since"]), tz)
        return {"asleep": True, "since": float(night["since"]),
                "source": "alarm",
                "why": "the alarm has been armed for the night since "
                       + numfmt.house_clock(at.hour, at.minute)}
    local = dt.datetime.fromtimestamp(now, tz)
    start, end = night_window(profile, local)
    measured = (start, end) != (NIGHT_START_H, NIGHT_END_H)
    asleep = notify_router.in_quiet_hours(now, start, end, tz)
    hours = f"{numfmt.house_clock(start, 0)} and {numfmt.house_clock(end, 0)}"
    return {"asleep": asleep, "since": None,
            "source": "rhythm" if measured else "hours",
            "why": "" if not asleep else
            f"it is between {hours}, "
            + ("when this house is usually asleep" if measured
               else "the hours brAIn takes for night until it has learned "
                    "this house's own")}


__all__ = ["BED_FROM_H", "MORNING_H", "NIGHT_END_H", "NIGHT_START_H",
           "NIGHT_STATES", "NO_NEWS", "UP_BY_H", "by_alarm", "follow",
           "last_night", "night_window", "read"]
