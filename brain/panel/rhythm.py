"""When this house wakes, and when it settles.

Every scheduled thing brAIn does happens at a time somebody typed into a
box, which is the definition of a timer rather than a rhythm. A brief
delivered at 07:00 is early on a Sunday and late on a Tuesday in the same
house, and the person who has to keep correcting it stops reading it.

The house already answers this and nothing was asking: `actions.py`
files every state change under a cause, and the first change caused by a
**person** is the house waking up — not a motion sensor (which fires for
a cat and for the heating), not a light coming on (an automation does
that at dawn), but somebody actually doing something. The last one is the
house settling. A **voice** command is a person doing something too, and
the most deliberate one a house records: somebody said what they wanted
in words. Leaving it out measured a voice-first house by its phone taps
alone, which is to say mostly not at all.

**Two more things only a household does.** A house run from its walls has
almost no such change: a switch reaches Core with nobody's name on it. So
each day also keeps what the alarm said of its night (armed for it, and
switched off in the morning, by nothing but the household) and the first and
last press of a wall button or scene controller Home Assistant names as one.
They are three measurements of one house, kept apart, and each answer is the
one that agrees with itself most closely, with its `source` (`_pick`). What
an automation then did because of a press is the automation's. A light or a
switch changing with no name on it, and the first motion, are still nobody.
Beside the three, one script or scene a person runs on most nights, and one
sensor on something people use every morning, can each answer for the house
under their own name (`rhythm_things`).

Four rules keep it honest, and they are the same four the baselines and
the override ledger carry, because they are the same failure.

**A day is one sample, and a fortnight of them is an answer.** Below
`MIN_DAYS` this says nothing at all rather than reporting a habit built
out of last Tuesday.

**Weekdays and weekends are different houses**, so they are measured
apart. A single number over both is a time that is wrong on all seven
days rather than on none. The cost is worth naming: a weekend accrues
two days a week, so the weekend answer takes about five weeks to exist
where the weekday one takes two. That looks like a bug from outside and
is not — the floor is a count of days, and ten of them is ten of them
whichever days they were.

**The spread is what says whether the number means anything.** A house
that stirs anywhere between 05:00 and 11:00 has no wake time, and
reporting its median as one would be a confident answer where the data
holds none. `MAX_SPREAD_MIN` is what refuses it. A few odd days are not
that house: the usual days are found where the days cluster and the odd
ones are trimmed before their spread is taken, so a lie-in or a day
nobody touched anything until noon cannot veto the mornings that agree
(`_shape`), and an answer reached that way says `confidence: low`.

**And the median is CIRCULAR.** Settle times sit either side of midnight
— 23:40 and 00:20 are forty minutes apart and average to *noon* on a
straight number line. Everything here is measured as minutes around the
clock and the centre is found by rotating to the tightest arc first.

**A day ends at 04:00, not at midnight** (`DAY_START_MIN`). The circular
median above defends a settle at 00:20, and a store that filed each
action under its calendar date could never record one: anything after
midnight became the NEXT date's first action, so a household that goes
to bed at 00:40 was measured as waking at 00:40 and settling at 22:00 —
not imprecise but inverted, and every reader downstream inherits it (the
brief arriving at half past midnight, the bedtime check running at ten,
the overnight heal restarting add-ons while people are still up). So an
action belongs to the house day it happened in, which runs from 04:00 to
04:00, and first and last are read in that day's own order. The hour is
fixed rather than measured on purpose: the quiet trough of nearly every
household sits between three and five, and a boundary that moved with
the data would file the same night under two different days as the
store aged, which is the one property a day key may not have. A row
written under the old calendar rule that the new rule would have split
differently is dropped when the store is read rather than carried — a
measurement that was wrong is not one to keep averaging in.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time

import actions as miner
import asleep
import rhythm_things

log = logging.getLogger("brain.rhythm")

STORE = os.environ.get("BRAIN_RHYTHM_FILE", "/data/rhythm.json")

# A fortnight. Below this a "usual time" is last week with extra steps.
MIN_DAYS = 10
# Kept long enough to survive a holiday, short enough that a household
# whose hours changed in the spring is not being quoted its winter.
KEEP_DAYS = 90.0
# Past this much scatter there is no usual time — an answer here would be
# a confident number over data that holds none. It is also how far from
# the usual time a day may sit and still count as one of the usual days.
MAX_SPREAD_MIN = 90.0
# Two ways to an answer (see `_shape`). Every day agreeing: the spread of
# ALL the days about their circular median is under WHOLE_SPREAD_MAX —
# tighter than MAX_SPREAD_MIN, because a median absolute deviation of
# ninety minutes is what mornings spread evenly from 05:00 to 11:00 give,
# and that house has no wake time. Or the usual days agreeing with odd
# days beside them: the centre is looked for where the days actually
# cluster — the densest arc of +/- CORE_HALF_MIN — rather than at the
# median of every day, which a run of lie-ins pulls off the usual
# mornings; the days within MAX_SPREAD_MIN of it are the usual ones, and
# they have to be at least MIN_USUAL_SHARE of the days, tight
# (CORE_SPREAD_MAX), and without a rival: a second cluster half their
# size is two kinds of day, not one usual one with odd ones.
WHOLE_SPREAD_MAX = 60.0
CORE_HALF_MIN = 45.0
CORE_SPREAD_MAX = 20.0
MIN_USUAL_SHARE = 0.4
# Below this share of the days the answer stands, but says it is a
# majority of the usual days and not of every day.
HIGH_CONFIDENCE_SHARE = 0.75
# Two or three kinds of morning (`_split_wakes`): early days and late ones
# mixed through the week (shifts, school weeks, alternate weeks), which no
# one centre and no one day of the week answers. Each kind is a cluster
# within CORE_HALF_MIN of its own middle, tighter than SPLIT_SPREAD_MAX
# (mornings spread evenly across an arc that wide have a spread of about
# 22 minutes, so a flat stretch of the clock is never a kind), holding at
# least SPLIT_MIN_DAYS days and SPLIT_MIN_SHARE of them; the kinds sit at
# least SPLIT_GAP_MIN apart, so there are empty mornings between them; and
# together they hold SPLIT_COVER of the days, which is what refuses a
# house that stirs anywhere: two ninety-minute arcs over mornings spread
# evenly from 05:00 to 11:00 hold half of them.
SPLIT_MAX = 3
SPLIT_MIN_DAYS = 4
SPLIT_MIN_SHARE = 0.2
SPLIT_SPREAD_MAX = 15.0
SPLIT_GAP_MIN = 120.0
SPLIT_COVER = 0.8

# A window when no one time fits (`_window`, #1690): mornings that are
# neither one usual time nor two or three tight kinds, but still keep to a
# stretch of the clock. The shortest arc holding WINDOW_SHARE of the days,
# answered only when it is at most WINDOW_MAX_MIN wide; its START is the
# wake minute ("when the first person may be up": the brief and every "at
# wake" schedule are never late on an early day). Mornings spread evenly
# from 05:00 to 11:00 need an arc near five hours and stay unanswered.
WINDOW_SHARE = 0.8
WINDOW_MAX_MIN = 180.0

WEEKDAY = "weekday"
WEEKEND = "weekend"
# One day of the week measured on its own (`_dow_shape`): a consistent
# Tuesday is a Tuesday, whatever Mondays do. A day of the week accrues one
# sample a week, so its floor is four of them, and with so few it has to
# agree tightly — EVERY day of it within DOW_HALF_MIN of its middle, not a
# median deviation: a median of five deviations calls a usual time in a
# third of houses that stir anywhere between 05:00 and 11:00, where every
# day within half an hour calls one in about one in a hundred.
BY_DOW = "by_dow"
MIN_DOW_DAYS = 4
DOW_HALF_MIN = 30.0
# At most one day in this many may sit far from the rest (`_dow_shape`).
DOW_ODD_IN = 5
DOW_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

# Where one house day ends and the next begins, in minutes after local
# midnight. See the module docstring for why it is a fixed hour.
DAY_START_MIN = 4 * 60
# The causes that are somebody doing something (`actions.CAUSES`).
# `unattributed` stays out: a wall switch and a device's own integration
# reach Core identically, and a wake time measured off a device reporting
# itself is the heating's wake time.
PERSON_CAUSES = frozenset({"person", "voice", "app_account"})

# What a day was measured from, by its key in the day's row ("" is the row
# itself), in the words a person reads it in. A tie goes to the first.
SOURCES = {"": "the app or voice", "alarm": "the alarm",
           "buttons": "wall buttons"}
# A press is an event entity whose state is the moment it was pressed: a
# state restored after a restart is an old moment under a new row.
PRESS_SLACK_S = 10.0
# A panel's state this soon after Home Assistant started was restored.
RESTORED_S = 600.0


def house_day(when: dt.datetime) -> dt.date:
    """The house day an instant belongs to: 00:40 on Saturday is Friday."""
    return (when - dt.timedelta(minutes=DAY_START_MIN)).date()


def _day_order(minute: int) -> int:
    """A clock minute's place within its house day (04:00 is 0)."""
    return (int(minute) - DAY_START_MIN) % MINUTES_PER_DAY


# ---------------------------------------------------------------------------
# Clock arithmetic that does not break at midnight
# ---------------------------------------------------------------------------
# The arithmetic lives in `circular.py` — a leaf, because this module reads
# `house` for its progress sentence and `house` reads the ledgers that
# delegate to `habits`, which borrows the median: keeping it here closed an
# import ring. Re-exported under the names every caller has always used.
from circular import (  # noqa: E402, F401 — re-exported, see above
    MINUTES_PER_DAY, circular_distance, circular_median, circular_spread, clock,
)

# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"days": {}}
    if not isinstance(data, dict) or not isinstance(data.get("days"), dict):
        return {"days": {}}
    return _repair(data)


def _repair(payload: dict) -> dict:
    """Drop what a calendar-day store recorded wrongly, once.

    A store written before the house day carries no `day_start`. Where it
    shows a first action before `DAY_START_MIN`, that date's first was
    the previous evening's late activity and the previous date's last
    was missing it — two rows the new rule files differently, so both go.
    Every other old row is exactly what the new rule would have written
    (its activity all fell between 04:00 and midnight) and is kept, so a
    house that never stayed up past midnight loses nothing.
    """
    if payload.get("day_start") == DAY_START_MIN:
        return payload
    days = dict(payload.get("days") or {})
    wrong = set()
    for key, row in days.items():
        first = row.get("first") if isinstance(row, dict) else None
        if isinstance(first, int) and first < DAY_START_MIN:
            wrong.add(key)
            day = _date(key)
            if day:
                wrong.add((day - dt.timedelta(days=1)).isoformat())
    if wrong:
        log.info("rhythm: %d day(s) measured across midnight under the old "
                 "calendar rule were dropped", len(wrong & set(days)))
    return {**payload, "days": {k: v for k, v in days.items()
                                if k not in wrong},
            "day_start": DAY_START_MIN}


def save(payload: dict, path: str | None = None) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    try:
        atomic_write.write_json(target, payload)
    except OSError as exc:
        log.warning("could not write the rhythm store: %s", exc)


def _by_household(action: dict) -> bool:
    """Whether nothing but somebody here can have done this: no automation,
    no app and not brAIn, and a script or a scene only when a person ran it.
    For things a device does not do by itself (arming an alarm, a press)."""
    cause = action.get("cause")
    return (cause in PERSON_CAUSES
            or (cause == "unattributed" and not action.get("app"))
            or (cause in ("script", "scene") and bool(action.get("root_user"))))


def _is_press(action: dict, states: dict) -> bool:
    """Whether this row is a wall button or scene controller being pressed:
    an event entity of the class for one, or one that sends Z-Wave's
    Central Scene presses. A doorbell and a motion event are neither."""
    eid = str(action.get("entity_id") or "")
    if not eid.startswith("event.") or not _by_household(action):
        return False
    attrs = (states.get(eid) or {}).get("attributes") or {}
    if attrs.get("device_class") != "button" \
            and "KeyPressed" not in (attrs.get("event_types") or ()):
        return False
    at = miner.parse_when(action.get("state"))
    return at is not None and abs(at - float(action["ts"])) <= PRESS_SLACK_S


def _alarm_moments(actions: list[dict], tz: dt.tzinfo, starts=()) -> list[float]:
    """When the household armed the alarm for a night, and when it switched
    it off that morning.

    A night is a panel armed for it on one house day and still armed on the
    next, from the last time somebody armed it. Armed before
    `asleep.BED_FROM_H` is an evening in with the alarm on and not a bedtime,
    and one still armed at noon says nothing about the morning. A panel that
    was not answering, or that Home Assistant has just restored, changed when
    nobody touched it.
    """
    out: list[float] = []
    panels: dict[str, dict] = {}
    for action in sorted(actions, key=lambda a: a["ts"]):
        eid = str(action.get("entity_id") or "")
        if not eid.startswith("alarm_control_panel."):
            continue
        ts, state = float(action["ts"]), str(action.get("state") or "").lower()
        panel = panels.setdefault(eid, {"armed": None, "ours": True, "was": ""})
        # On its way (`arming`) under an automation is the automation's when
        # it gets there; not answering is nobody's until it changes again.
        ours = _by_household(action)
        if state in asleep.NO_NEWS:
            panel["ours"] = ours and state not in ("", "unknown", "unavailable")
            continue
        ours = (ours and panel["ours"]
                and not any(0 <= ts - s < RESTORED_S for s in starts))
        was, panel["was"], panel["ours"] = panel["was"], state, True
        if state in asleep.NIGHT_STATES:
            # Back to what it was (after a siren) is not armed again.
            if not panel["armed"] or (ours and state != was):
                panel["armed"] = (ts, ours)
            continue
        armed, panel["armed"] = panel["armed"], None
        if not armed:
            continue
        slept, up = (dt.datetime.fromtimestamp(t, tz) for t in (armed[0], ts))
        if house_day(slept) == house_day(up):
            continue
        if armed[1] and not DAY_START_MIN // 60 <= slept.hour < asleep.BED_FROM_H:
            out.append(armed[0])
        if ours and up.hour < asleep.FORGET_H:
            out.append(ts)
    return out


def _widen(row: dict, minute: int) -> None:
    """Take a minute into a day's first and last. Widened, never replaced."""
    row["first"] = min(int(row.get("first", minute)), minute, key=_day_order)
    row["last"] = max(int(row.get("last", minute)), minute, key=_day_order)


def record(actions: list[dict], tz: dt.tzinfo, now: float | None = None,
           path: str | None = None, *, states: dict | None = None,
           starts=(), sensors: dict | None = None, by_hand=()) -> int:
    """File the first and last minute of each house day seen, from each of
    the things that measure one (`SOURCES`). ``states`` says which event
    entities are buttons, ``starts`` when Home Assistant started, ``sensors``
    which sensors are on things people use (`rhythm_things.used_by_hand`),
    and ``by_hand`` is what `manual_ledger` still holds, so a script somebody
    has run every night for weeks is known now and not weeks from now.

    Returns how many days were touched. A day already recorded is
    *widened*, never replaced: passes overlap, so a window that starts at
    04:00 sees a later "first" than the pass that saw midnight, and
    taking the newest would walk the wake time forwards all morning.

    "First" and "last" are in the house day's own order (`_day_order`),
    so 00:40 is LATER than 23:10 — the stored numbers stay clock minutes,
    which is what the circular median and every reader already take.
    """
    now = time.time() if now is None else now
    payload = load(path)
    days = payload["days"]
    cutoff = dt.datetime.fromtimestamp(now - KEEP_DAYS * 86400, tz).date()
    touched = set()
    seen = [a for a in actions or [] if isinstance(a, dict)
            and isinstance(a.get("ts"), (int, float))
            and not isinstance(a.get("ts"), bool)]
    moments = [("", a["ts"]) for a in seen if a.get("cause") in PERSON_CAUSES]
    moments += [("buttons", a["ts"]) for a in seen if _is_press(a, states or {})]
    moments += [("alarm", ts) for ts in _alarm_moments(seen, tz, starts)]
    for source, ts in moments:
        when = dt.datetime.fromtimestamp(float(ts), tz)
        day = house_day(when)
        key = day.isoformat()
        minute = when.hour * 60 + when.minute
        row = days.get(key)
        if not isinstance(row, dict):
            row = days[key] = {"n": 0}
        row["dow"] = day.weekday()
        if source:
            mine = row.get(source)
            row[source] = mine if isinstance(mine, dict) else {}
            _widen(row[source], minute)
        else:
            _widen(row, minute)
            row["n"] = int(row.get("n", 0)) + 1
        touched.add(key)

    names = payload.get("names")
    names = dict(names) if isinstance(names, dict) else {}
    named = [(rhythm_things.keep_run, *run) for run in rhythm_things.runs(
        [*(by_hand or ()), *seen], PERSON_CAUSES)]
    named += [(rhythm_things.keep_use, *use) for use in rhythm_things.uses(
        seen, sensors or {}, starts, RESTORED_S)]
    for keep, eid, ts, name in named:
        when = dt.datetime.fromtimestamp(ts, tz)
        day = house_day(when)
        key = day.isoformat()
        had = isinstance(days.get(key), dict)
        row = days[key] if had else {"n": 0, "dow": day.weekday()}
        if keep(row, eid, when.hour * 60 + when.minute):
            days[key], names[eid] = row, name
            touched.add(key)

    payload["days"] = {k: v for k, v in days.items()
                       if _date(k) and _date(k) >= cutoff}
    payload["names"] = rhythm_things.prune(payload["days"], names)
    payload["updated_at"] = int(now)
    payload["day_start"] = DAY_START_MIN
    save(payload, path)
    return len(touched)


def _date(key: str):
    try:
        return dt.date.fromisoformat(key)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------

def _densest(minutes: list[int]) -> list[int]:
    """The days inside the most crowded +/- CORE_HALF_MIN arc of the clock.

    Measured around the clock, so a cluster either side of midnight is one
    cluster. Ties go to the earliest arc in sorted order, which is
    deterministic; a tie between two equal clusters is refused later as a
    rival anyway.
    """
    best: list[int] = []
    for m in sorted(set(minutes)):
        core = [x for x in minutes if circular_distance(x, m) <= CORE_HALF_MIN]
        if len(core) > len(best):
            best = core
    return best


def _near(minutes: list[int], centre: float) -> list[int]:
    return [m for m in minutes
            if circular_distance(m, centre) <= MAX_SPREAD_MIN]


def _shape(rows: list[dict], field: str) -> dict | None:
    minutes = [int(r[field]) for r in rows
               if isinstance(r.get(field), int)]
    if len(minutes) < MIN_DAYS:
        return None
    # Every day agreeing: a median absolute deviation, not a range
    # (`circular_spread`), so a holiday or a late night cannot veto it.
    centre = circular_median(minutes)
    if centre is None:
        return None
    spread = circular_spread(minutes, centre)
    if spread <= WHOLE_SPREAD_MAX:
        return {"minute": round(centre, 1), "at": clock(centre),
                "spread_min": round(spread, 1), "days": len(minutes),
                "usual_days": len(_near(minutes, centre)),
                "confidence": "high"}
    # The usual days agreeing, with odd ones beside them. A run of odd days
    # on one side pulls a plain median off the usual mornings and then the
    # spread measured from it says there is no usual time, which is how a
    # house went a month without one.
    centre = circular_median(_densest(minutes))
    kept = _near(minutes, centre)
    centre = circular_median(kept)
    kept = _near(minutes, centre)
    if not kept or len(kept) < MIN_USUAL_SHARE * len(minutes):
        # No usual time. Saying so is the honest answer; a median here
        # would be a confident number over data that holds none.
        return None
    # The spread of the usual days alone: the odd ones are already out, so
    # this says how tight the usual ones are — and "usual" days spread
    # evenly across three hours are a house that stirs anywhere.
    spread = circular_spread(kept, centre)
    if spread > CORE_SPREAD_MAX:
        return None
    rest = [m for m in minutes if circular_distance(m, centre) > MAX_SPREAD_MIN]
    if rest and 2 * len(_densest(rest)) >= len(kept):
        # A second cluster half the size of the first: two kinds of day.
        return None
    share = len(kept) / len(minutes)
    return {"minute": round(centre, 1), "at": clock(centre),
            "spread_min": round(spread, 1), "days": len(minutes),
            "usual_days": len(kept),
            "confidence": ("high" if share >= HIGH_CONFIDENCE_SHARE
                           else "low")}


def _split_wakes(rows: list[dict]) -> dict | None:
    """The earliest of two or three kinds of morning, or None.

    Asked beside `_shape` (`_wakes`), because a median over two kinds of
    morning is a time from one of them (or between them) with a spread
    that still passes, and the early days are the ones it is wrong on. One
    kind, or kinds that do not hold most of the days, is None and
    `_shape` answers as it always has. A wake time is
    read as "when the first person may be up": the brief and every "at
    wake" schedule are early enough on a late day and never late on an
    early one, so the EARLIEST kind is the answer, with its own spread,
    and every kind rides beside it in `clusters` (earliest first). Wakes
    only: the latest settle is a different question and is not asked here.
    """
    minutes = [int(r["first"]) for r in rows if isinstance(r.get("first"), int)]
    if len(minutes) < MIN_DAYS:
        return None
    left = list(minutes)
    kinds: list[tuple[float, list[int]]] = []
    while left and len(kinds) < SPLIT_MAX:
        centre = circular_median(_densest(left))
        if centre is None:
            break
        members = [m for m in left if circular_distance(m, centre) <= CORE_HALF_MIN]
        centre = circular_median(members)
        members = [m for m in left if circular_distance(m, centre) <= CORE_HALF_MIN]
        if (len(members) < SPLIT_MIN_DAYS
                or len(members) < SPLIT_MIN_SHARE * len(minutes)
                or circular_spread(members, centre) > SPLIT_SPREAD_MAX
                or any(circular_distance(centre, c) < SPLIT_GAP_MIN
                       for c, _ in kinds)):
            break
        kinds.append((centre, members))
        taken = list(members)
        rest = []
        for m in left:
            if m in taken:
                taken.remove(m)
            else:
                rest.append(m)
        left = rest
    if (len(kinds) < 2
            or sum(len(m) for _, m in kinds) < SPLIT_COVER * len(minutes)):
        return None
    kinds.sort(key=lambda k: _day_order(round(k[0])))
    clusters = [{"minute": round(c, 1), "at": clock(c),
                 "spread_min": round(circular_spread(m, c), 1),
                 "usual_days": len(m)} for c, m in kinds]
    return {**clusters[0], "days": len(minutes), "confidence": "low",
            "clusters": clusters}


def _window(minutes: list[int], floor: int) -> dict | None:
    """The shortest arc of the clock holding `WINDOW_SHARE` of the days,
    when it is at most `WINDOW_MAX_MIN` wide, or None. Its start is the
    answer's minute; `until` is its end."""
    if len(minutes) < floor:
        return None
    need = max(floor, -(-len(minutes) * WINDOW_SHARE // 1))
    need = int(min(need, len(minutes)))
    best = None
    for start in sorted(set(minutes)):
        ahead = sorted((m - start) % MINUTES_PER_DAY for m in minutes)
        width = ahead[need - 1]
        if best is None or width < best[1]:
            best = (start, width)
    if best is None or best[1] > WINDOW_MAX_MIN:
        return None
    start, width = best
    inside = [m for m in minutes
              if (m - start) % MINUTES_PER_DAY <= width]
    middle = (start + width / 2.0) % MINUTES_PER_DAY
    return {"minute": float(start), "at": clock(start),
            "until": clock((start + width) % MINUTES_PER_DAY),
            "window_min": round(float(width), 1),
            "spread_min": round(circular_spread(inside, middle), 1),
            "days": len(minutes), "usual_days": len(inside),
            "confidence": "low", "window": True}


def _wakes(rows: list[dict]) -> dict | None:
    """One half's wake time: `_shape`'s, unless the mornings are two or
    three kinds and it is not already the earliest of them; and when
    neither fits, the window most mornings fall in (`_window`)."""
    one = _shape(rows, "first")
    split = _split_wakes(rows)
    if split is None or (one is not None and circular_distance(
            one["minute"], split["minute"]) <= CORE_HALF_MIN):
        if one is None and split is None:
            return _window([int(r["first"]) for r in rows
                            if isinstance(r.get("first"), int)], MIN_DAYS)
        return one
    return split


def _dow_shape(rows: list[dict], field: str) -> dict | None:
    """One day of the week's usual minute, or None.

    Every day of it has to sit within `DOW_HALF_MIN` of the circular
    median, because four or five days leave no room to trim odd ones the
    way `_shape` does: a house that stirs anywhere gives no Tuesday either.
    """
    minutes = [int(r[field]) for r in rows if isinstance(r.get(field), int)]
    if len(minutes) < MIN_DOW_DAYS:
        return None
    centre = circular_median(minutes)
    if centre is None:
        return None
    widest = max(circular_distance(m, centre) for m in minutes)
    if widest <= DOW_HALF_MIN:
        return {"minute": round(centre, 1), "at": clock(centre),
                "spread_min": round(circular_spread(minutes, centre), 1),
                "days": len(minutes),
                "usual_days": len(minutes), "confidence": "low"}
    # One odd day in DOW_ODD_IN (a bank holiday, a late night): the rest
    # still have to agree within DOW_HALF_MIN, and the odd ones have to be
    # far away (further than MAX_SPREAD_MIN), so a house that stirs
    # anywhere is still refused — its days are spread, not one apart.
    # Without this, five weeks of data put one odd day on nearly every day
    # of the week and the whole week went unanswered.
    core = _densest(minutes)
    if not core:
        return None
    centre = circular_median(core)
    if centre is None:
        return None
    kept = [m for m in minutes if circular_distance(m, centre) <= DOW_HALF_MIN]
    odd = [m for m in minutes if circular_distance(m, centre) > DOW_HALF_MIN]
    if (len(kept) < MIN_DOW_DAYS
            or len(odd) > len(minutes) // DOW_ODD_IN
            or any(circular_distance(m, centre) <= MAX_SPREAD_MIN for m in odd)):
        return None
    centre = circular_median(kept)
    return {"minute": round(centre, 1), "at": clock(centre),
            "spread_min": round(circular_spread(kept, centre), 1),
            "days": len(minutes),
            "usual_days": len(kept), "confidence": "low"}


def _days_by_source(rows: list[dict], field: str,
                    names: dict) -> dict[str, list[dict]]:
    """The days as each source saw them, by the source's own name: ``dow``
    and ``field`` (``first`` or ``last``). ``rows`` are one half of the week,
    oldest first; ``names`` are the things with a name in the store."""
    out = {said: rows if not key else
           [{**r[key], "dow": r.get("dow")} for r in rows
            if isinstance(r.get(key), dict)] for key, said in SOURCES.items()}
    for eid, days in rhythm_things.answers(rows, field, MIN_DAYS).items():
        out.setdefault(str(names.get(eid) or eid), days)
    return out


def _pick(days: dict[str, list[dict]], read, only: str = "") -> dict | None:
    """One answer out of the sources: ``read`` of each one's days, the one
    whose days agree most closely, named by its ``source``.

    An answer the app and voice already give closely stands. One read off
    every day comes before one read off the usual days, and a window most
    days fall in is the last resort. ``only`` is the source to keep to.
    """
    best, best_rank = None, None
    for source, rows in days.items():
        if only and source != only:
            continue
        shape = read(rows)
        if not shape:
            continue
        shape["source"] = source
        if source == SOURCES[""] and shape["confidence"] == "high" \
                and shape["spread_min"] <= CORE_SPREAD_MAX:
            return shape
        rank = (bool(shape.get("window")), shape["confidence"] != "high",
                shape["spread_min"])
        if best is None or rank < best_rank:
            best, best_rank = shape, rank
    return best


def _halves(payload: dict) -> dict[str, dict[str, dict[str, list[dict]]]]:
    """``{half: {"first" | "last": {source: days}}}``."""
    stored = payload.get("days") or {}
    names = payload.get("names")
    names = names if isinstance(names, dict) else {}
    rows = [stored[k] for k in sorted(stored) if isinstance(stored[k], dict)
            and isinstance(stored[k].get("dow"), int)]
    return {half: {field: _days_by_source(
        [r for r in rows if (r["dow"] >= 5) == (half == WEEKEND)], field, names)
        for field in ("first", "last")} for half in (WEEKDAY, WEEKEND)}


def profile(payload: dict | None = None, path: str | None = None) -> dict:
    """When this house usually stirs and settles, weekdays and weekends apart.

    Every time carries its `source`, what it was measured from (`_pick`).

    A half whose mornings fall into two or three kinds wakes at the
    earliest kind, and its `clusters` say what the kinds are
    (`_split_wakes`).

    A missing half is a real state and reads as "not measured yet"
    everywhere downstream — never as midnight, and never as the other
    half's answer.
    """
    payload = load(path) if payload is None else payload
    rows = [r for r in (payload.get("days") or {}).values()
            if isinstance(r, dict)]
    out: dict = {"days": len(rows), "updated_at": payload.get("updated_at", 0)}
    halves = _halves(payload)
    for name, part in halves.items():
        out[name] = {"wakes": _pick(part["first"], _wakes),
                     "settles": _pick(part["last"], lambda d: _shape(d, "last"))}
    by_dow = {}
    for dow in range(7):
        name = WEEKEND if dow >= 5 else WEEKDAY
        # A Tuesday is compared with the weekdays it is one of, so it is
        # read off what they were.
        half = out[name]
        part = {field: {source: [r for r in days if r.get("dow") == dow]
                        for source, days in sources.items()}
                for field, sources in halves[name].items()}
        shape = {
            "wakes": _pick(part["first"], lambda d: _dow_shape(d, "first"),
                           (half["wakes"] or {}).get("source", "")),
            "settles": _pick(part["last"], lambda d: _dow_shape(d, "last"),
                             (half["settles"] or {}).get("source", ""))}
        if shape["wakes"] or shape["settles"]:
            by_dow[str(dow)] = shape
    out[BY_DOW] = by_dow
    return out


def _minute_for(payload: dict, day: dt.date, key: str) -> float | None:
    """The usual minute for the kind of day ``day`` is: its own day of the
    week where that is measured and the half of the week has no time or
    one far from it (a Tuesday that is not like the other weekdays), else
    the half's."""
    part = payload.get(WEEKEND if day.weekday() >= 5 else WEEKDAY) or {}
    half_row = part.get(key) or {}
    half = half_row.get("minute")
    own_row = ((payload.get(BY_DOW) or {}).get(str(day.weekday())) or {}
               ).get(key) or {}
    own = own_row.get("minute")
    if own is not None and (half is None
                            or circular_distance(own, half) > CORE_HALF_MIN
                            # A day of the week measured to one time says
                            # more than the half's window does.
                            or half_row.get("window")):
        return own
    return half


# A weekday arrives five times in seven, which is the whole reason the
# weekend half takes about five weeks to exist where the weekday one takes
# two. The rate is the store's because only the store knows what its unit
# is; `house.eta` does the arithmetic.
PROGRESS_UNIT_S = 86400.0 * 7.0 / 5.0


def progress(payload: dict | None = None, path: str | None = None,
             now: float | None = None) -> dict:
    """How close this house is to having a measured rhythm.

    The weekday half is what is counted, deliberately: it is the half the
    brief reads on five mornings in seven, and it is the half that fills
    first. The weekend is not ignored — it is what the sentence is about
    once the weekdays are answered, because "measured" and "measured on
    both kinds of day" are different claims and only the sentence can
    carry the second.
    """
    import house  # noqa: PLC0415 — panel-local, one shape and one eta

    now = time.time() if now is None else now
    payload = load(path) if payload is None else payload
    rows = [r for r in (payload.get("days") or {}).values()
            if isinstance(r, dict)]
    halves = _halves(payload)

    def mornings(half: str) -> int:
        """The days of one half the source that saw the most of them saw."""
        return max(sum(isinstance(r.get("first"), int) for r in days)
                   for days in halves[half]["first"].values())

    weekdays, weekends = mornings(WEEKDAY), mornings(WEEKEND)
    shape = profile(payload)
    week = shape.get(WEEKDAY) or {}
    end = shape.get(WEEKEND) or {}
    updated = int(payload.get("updated_at") or 0) or None
    detail = {"weekday_days": weekdays, "weekend_days": weekends,
              "weekday": week, "weekend": end}
    common = {"unit": "days", "need": MIN_DAYS, "have": weekdays,
              "detail": detail, "updated_at": updated,
              "per_unit_s": PROGRESS_UNIT_S, "now": now}

    if not rows:
        return house.progress(
            state=house.NOT_STARTED,
            reason="no person-caused change has been filed yet",
            summary=("Nothing has been filed yet — the wake time is measured "
                     "from the first thing somebody does each day, and the "
                     f"first answer needs {MIN_DAYS} of them."),
            **common)

    import baselines  # noqa: PLC0415 — one staleness floor, one home
    if updated and baselines.is_stale({"built_at": updated}, now):
        return house.progress(
            state=house.STALE,
            reason=f"nothing has been filed since {house.days_ago(updated, now)}",
            summary=("Nothing has been filed since "
                     f"{house.days_ago(updated, now)}, so this is the house "
                     "as it was then."),
            **common)

    if week.get("wakes"):
        wake = week["wakes"]
        said = (f"Weekdays wake about {wake['at']}, spread "
                f"{round(wake['spread_min'])} min")
        later = [c["at"] for c in (wake.get("clusters") or [])[1:]]
        if later:
            said = (f"Weekdays wake from about {wake['at']} (spread "
                    f"{round(wake['spread_min'])} min), on other days about "
                    + " or ".join(later))
        elif wake.get("window"):
            # No one time, but a stretch most mornings keep to (#1690).
            said = (f"Weekdays wake at no one time, but most mornings "
                    f"between {wake['at']} and {wake['until']}")
        if (end.get("wakes") or {}).get("window"):
            said += (f" · weekends between {end['wakes']['at']} and "
                     f"{end['wakes']['until']}")
        elif end.get("wakes"):
            said += f" · weekends about {end['wakes']['at']}"
        else:
            said += (" · weekends need "
                     + house.plural(max(1, MIN_DAYS - weekends), "more day"))
        return house.progress(state=house.READY,
                              summary=said + "." + said_source(wake), **common)

    by_dow = shape.get(BY_DOW) or {}
    own = [(int(d), v["wakes"]) for d, v in sorted(by_dow.items())
           if int(d) < 5 and v.get("wakes")]
    if own:
        # No one weekday time, but days of the week that each keep their
        # own: the house is measured, one day at a time.
        said = "Weekdays differ: " + ", ".join(
            f"{DOW_NAMES[d]} about {w['at']}" for d, w in own)
        return house.progress(state=house.READY, summary=said + "."
                              + said_source(own[0][1]), **common)

    if weekdays >= MIN_DAYS:
        # Enough days and no answer: this house stirs anywhere across the
        # morning, and a median of that would be a confident number over
        # data that holds none. More days will not fix it, so it is not
        # `collecting` — see MAX_SPREAD_MIN.
        return house.progress(
            state=house.UNAVAILABLE,
            reason=(f"{weekdays} weekdays recorded, but they are spread "
                    f"wider than {int(MAX_SPREAD_MIN)} minutes"),
            summary=(f"{house.plural(weekdays, 'weekday')} recorded, but this "
                     "house stirs at too wide a range of times for one of "
                     "them to be the usual one."),
            **common)

    return house.progress(
        state=house.COLLECTING,
        reason=f"{weekdays} of the {MIN_DAYS} weekdays a wake time needs",
        summary=(f"{house.plural(weekdays, 'weekday')} recorded of the "
                 f"{MIN_DAYS} a wake time needs."),
        **common)


def said_source(shape: dict | None) -> str:
    """" Measured from the alarm." for a time that did not come from what
    somebody did in the app or by voice, which every description of it is
    written for; "" for one that did."""
    source = (shape or {}).get("source") or SOURCES[""]
    return "" if source == SOURCES[""] else f" Measured from {source}."


def wake_minute(payload: dict, when: dt.datetime) -> float | None:
    """The usual first-activity minute for the kind of day `when` is."""
    return _minute_for(payload, when.date(), "wakes")


def settle_minute(payload: dict, when: dt.datetime) -> float | None:
    """The usual last-activity minute for the house day `when` is in.

    The HOUSE day, where `wake_minute` reads the calendar one: at 00:30
    on a Saturday the settle that matters is Friday night's, which is the
    day it was filed under, and the wake still to come is Saturday's.
    """
    return _minute_for(payload, house_day(when), "settles")


__all__ = [
    "BY_DOW", "DAY_START_MIN", "KEEP_DAYS", "MIN_DOW_DAYS", "MAX_SPREAD_MIN", "MINUTES_PER_DAY",
    "MIN_DAYS", "PERSON_CAUSES", "house_day",
    "PROGRESS_UNIT_S", "SOURCES", "STORE", "WEEKDAY", "WEEKEND", "circular_distance",
    "circular_median",
    "circular_spread", "clock", "load", "profile", "progress", "record",
    "said_source", "save", "settle_minute", "wake_minute",
]
