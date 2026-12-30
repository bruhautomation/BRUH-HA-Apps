"""When a device or a reading went away, and how it behaved before that.

What `dev.unavailable` measures by. Home Assistant stamps every entity again
when it starts, so the live `last_changed` of something gone for a month is
the last restart. Three things say better, in this order:

* the recorder's last week (`read_rows`): when the present stretch began, or
  only that it is older than the window (``floor``: at least this long);
* the long-term statistics, for a stretch older than the window: the last day
  the thing reported a figure;
* what brAIn wrote down on an earlier pass (`GONE_FILE`), which outlives both
  a restart and a recorder that does not answer.

A dropout around a restart is not a recovery: an integration that reads
"unknown" for a minute, or shows its last value while it sets up, has not
brought anything back.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os

from ._util import (DAY, RESTART_WINDOW_S, SOFTWARE_DOMAINS, House,
                    after_restart, age_days, domain_of, ha_starts, parse_ts,
                    when)

log = logging.getLogger("brain.checks.gone")

GONE_FILE = os.environ.get("BRAIN_GONE_FILE", "/data/gone-since.json")

# How far back the recorder is asked (its default retention, less a margin),
# how many entities one pass asks about, and how many in one request.
HISTORY_DAYS = 7
FETCH_MAX = 600
FETCH_BATCH = 200
# How far back the statistics are read for a stretch older than that window,
# and for how many readings in one pass. Each stretch is asked about once.
STAT_DAYS = 120
STAT_MAX = 100
# A value shorter than this between two silences is no recovery.
BLIP_S = 120
# A reading that exists only while a machine works: no spell of values longer
# than this, and values for less than this share of the week.
RUN_SPELL_S = 12 * 3600
RUN_SHARE = 0.5
# How long after it was last seen to behave so it is still taken to.
RUN_KEPT_S = 30 * DAY
# A calculated reading that went blank and came back this often in the week
# does so in the ordinary way.
ROUTINE_BLANKS = 2
ROUTINE_BLANK_S = 600
# An entity nothing has mentioned for this long is forgotten.
KEPT_S = 30 * DAY
# Where "unknown" is how a working one reads.
_UNKNOWN_IS_FINE = frozenset({"button", "event", "input_button", "scene"})
_SILENT = ("unavailable", "unknown", "", "none")


def candidates(states: dict, now: float, cap: int = FETCH_MAX) -> list[str]:
    """Which unavailable entities the recorder is asked about: every one whose
    live stamp is inside the window, because that stamp may be a restart. An
    older stamp is already further back than the recorder can say. Something
    Core restored is `dev.restored`'s. Sorted, so two passes ask the same."""
    out = []
    for eid, st in states.items():
        if not isinstance(st, dict) or domain_of(eid) in SOFTWARE_DOMAINS:
            continue
        if st.get("state") != "unavailable" or (
                st.get("attributes") or {}).get("restored"):
            continue
        age = age_days(st.get("last_changed"), now)
        if age is not None and age < HISTORY_DAYS:
            out.append(eid)
    return sorted(out)[:cap]


def _stretches(rows: list, now: float, split) -> list[list]:
    """``[[start, end, kind], …]`` from history rows, neighbours of one kind
    joined. ``split(state)`` names the kind."""
    out: list[list] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        at = parse_ts(row.get("last_changed") or row.get("last_updated"))
        if at is None:
            continue
        kind = split(str(row.get("state") or "").lower())
        if out and out[-1][2] == kind:
            continue
        if out:
            out[-1][1] = at
        out.append([at, now, kind])
    return out


def _without_blips(found: list[list], quiet, starts) -> list[list]:
    """The stretches with what a restart or a moment's contact put between
    two silences taken out."""
    out: list[list] = []
    for i, (start, end, kind) in enumerate(found):
        long = end - start
        blip = (kind not in quiet and out and i + 1 < len(found)
                and out[-1][2] in quiet and (
                    long <= BLIP_S or long <= RESTART_WINDOW_S and (
                        kind == "unknown" or any(
                            0 <= start - s <= RESTART_WINDOW_S
                            for s in starts))))
        if blip or out and out[-1][2] == kind:
            out[-1][1] = end
        else:
            out.append([start, end, kind])
    return out


def read_rows(eid: str, rows: list, now: float, starts=()) -> dict | None:
    """What a week of one unavailable entity's history says:

    ``since`` and ``floor`` (its present silence began before the history
    does, so ``since`` is only the latest it can have begun), ``last_value``
    (when it last had one, or None), ``spells`` (values between two silences),
    ``longest`` spell in seconds, ``share`` of the time with a value, and
    ``blanks`` (silences it came back from). None when the history does not
    end in unavailable."""
    fine = domain_of(eid) in _UNKNOWN_IS_FINE

    def kind(state: str) -> str:
        if state == "unavailable":
            return "gone"
        return "unknown" if state in _SILENT and not fine else "value"

    found = _without_blips(_stretches(rows, now, kind), ("gone",), starts)
    if not found or found[-1][2] != "gone":
        return None
    out = {"since": found[-1][0], "floor": len(found) == 1,
           "last_value": max((b for _a, b, k in found if k == "value"),
                             default=None)}
    blank = _without_blips(_stretches(
        rows, now, lambda s: "value" if kind(s) == "value" else "blank"),
        ("blank",), starts)
    values = [(i, b - a) for i, (a, b, k) in enumerate(blank) if k == "value"]
    total = blank[-1][1] - blank[0][0]
    out["spells"] = sum(1 for i, _long in values if i)
    out["longest"] = max((long for _i, long in values), default=0.0)
    out["share"] = sum(long for _i, long in values) / total if total > 0 else 0
    out["blanks"] = sum(1 for a, b, k in blank[:-1]
                        if k == "blank" and b - a >= ROUTINE_BLANK_S)
    return out


# ---------------------------------------------------------------------------
# What an earlier pass knew
# ---------------------------------------------------------------------------

def _load(path: str | None = None) -> dict[str, dict]:
    """``{entity: {since, floor, live, seen, stat, runs, back}}``. A file that
    cannot be read is no record, and nor is a row with a value of another
    kind. Never raises."""
    try:
        with open(path or GONE_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)
            and _is_time(v.get("since")) and all(
                v.get(t) is None or _is_time(v[t])
                for t in ("live", "seen", "back", "runs"))} \
        if isinstance(raw, dict) else {}


def _is_time(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _save(ledger: dict, path: str | None = None) -> None:
    path = path or GONE_FILE
    if not os.path.isdir(os.path.dirname(path) or "."):
        return
    try:
        import atomic_write  # noqa: PLC0415 — panel-local
        atomic_write.write_json(path, ledger)
    except Exception as exc:  # noqa: BLE001 — the next pass writes it again
        log.debug("could not keep when things went away: %s", exc)


def merge(snap: dict, ledger: dict, read: dict, now: float) -> dict:
    """The ledger after this pass. ``read`` is `read_rows` by entity, for the
    ones the recorder answered about. Pure.

    A recovery is a value the recorder holds, or one a pass saw. Without
    either, what was known stands: a new stamp alone is a restart."""
    out: dict[str, dict] = {}
    states = snap.get("states") or {}
    for eid, was in ledger.items():
        state = str((states.get(eid) or {}).get("state") or "").lower()
        if state == "unavailable" or now - (was.get("seen") or 0) > KEPT_S:
            continue
        if state in _SILENT and domain_of(eid) not in _UNKNOWN_IS_FINE:
            out[eid] = was          # not set up yet, or gone for now
        elif now - (was.get("back") or now) < DAY or was.get("runs"):
            out[eid] = {**was, "back": was.get("back") or now}
    for eid, st in states.items():
        if not isinstance(st, dict) or st.get("state") != "unavailable" \
                or domain_of(eid) in SOFTWARE_DOMAINS:
            continue
        live, was, got = parse_ts(st.get("last_changed")), ledger.get(eid), \
            read.get(eid)
        if live is None and not was and not got:
            continue
        new = {"since": live, "floor": False, "live": live, "seen": now}
        if got:
            new.update(since=got["since"], floor=got["floor"])
        elif after_restart(snap, live) is not None:
            new["floor"] = True
        if was:
            if was.get("runs"):
                new["runs"] = was["runs"]
            if got:
                stands = (got["last_value"] is None
                          or got["last_value"] <= was["since"])
            else:
                stands = not was.get("back")
            if stands and (new["since"] is None
                           or was["since"] <= new["since"]):
                new.update(since=was["since"], floor=bool(was.get("floor")))
                if was.get("stat"):
                    new["stat"] = True
        if got and _in_spells(got, 1):
            new["runs"] = now
        out[eid] = new
    return out


def _in_spells(got: dict, least: int) -> bool:
    return (got["spells"] >= least and got["longest"] <= RUN_SPELL_S
            and got["share"] < RUN_SHARE)


async def read(session, snap: dict, now: float) -> dict:
    """The snapshot's keys about what has gone away:

    ``unavailable_since`` ``{entity: iso}`` for every unavailable entity,
    ``unavailable_floor`` the ones that have been gone at least that long,
    ``unavailable_before`` ``{entity: read_rows' answer}``. And whether the
    recorder answered, as ``available["unavailable_since"]``. Never raises."""
    import ha_data  # noqa: PLC0415 — panel-local

    states = snap.get("states") or {}
    starts, got, failed = ha_starts(snap), {}, 0
    ids = candidates(states, now)
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(days=HISTORY_DAYS)
    why: str | Exception = ""
    for i in range(0, len(ids), FETCH_BATCH):
        batch = ids[i:i + FETCH_BATCH]
        try:
            raw = await ha_data._rest_get(
                session, ha_data.history_path(start), timeout=60,
                params=ha_data.history_params(batch, end, minimal=True,
                                              no_attributes=True))
        except Exception as exc:  # noqa: BLE001 — said by the caller
            raw, why = None, exc
        if not isinstance(raw, list):
            failed += 1
            continue
        for eid, rows in ha_data.series_by_entity(raw).items():
            answer = read_rows(eid, rows, now, starts)
            if answer:
                got[eid] = answer
    ledger = _load()
    new = merge(snap, ledger, got, now)
    try:
        await _from_statistics(session, snap, new, now)
    except Exception as exc:  # noqa: BLE001 — "at least a week" is still true
        log.debug("could not read when things last reported: %s", exc)
    if new != ledger:
        _save(new)
    now_gone = {e: r for e, r in new.items() if r.get("since") is not None
                and (states.get(e) or {}).get("state") == "unavailable"}
    for eid, row in now_gone.items():
        if now - (row.get("runs") or 0) < RUN_KEPT_S:
            got.setdefault(eid, {}).setdefault("runs", True)
    return {
        "unavailable_since": {
            e: dt.datetime.fromtimestamp(r["since"], dt.timezone.utc).isoformat()
            for e, r in now_gone.items()},
        "unavailable_floor": sorted(e for e, r in now_gone.items()
                                    if r.get("floor")),
        "unavailable_before": got,
        "_unavailable_unread": (why or "the recorder did not answer for "
                                "unavailable entities") if failed else "",
    }


async def _from_statistics(session, snap: dict, ledger: dict,
                           now: float) -> None:
    """The last day a reading gone for longer than the window gave a figure,
    off Home Assistant's long-term statistics. A device that is gone whole
    went away when the last of its readings did."""
    from . import devices, snapshot  # noqa: PLC0415 — both import this module

    house = House(snap)
    ask = sorted(e for e, r in ledger.items() if r.get("floor")
                 and not r.get("stat") and e.startswith("sensor.")
                 and house._class_of(e) != "timestamp"  # noqa: SLF001
                 and house.states.get(e, {}).get("state") == "unavailable"
                 )[:STAT_MAX]
    if not ask:
        return
    rows = await snapshot._fetch_stats(  # noqa: SLF001
        session, ask, now, STAT_DAYS, ["mean", "state"])
    if rows is None:
        return
    last: dict[str, float] = {}
    for eid in ask:
        ledger[eid]["stat"] = True
        days = [r["start"] for r in rows.get(eid) or ()
                if isinstance(r.get("start"), (int, float))]
        if days and max(days) < ledger[eid]["since"]:
            last[eid] = max(days)
    by_device: dict[str, float] = {}
    for eid, at in last.items():
        dev = str((house.registry.get(eid) or {}).get("device_id") or "")
        if dev:
            by_device[dev] = max(at, by_device.get(dev, 0.0))
    whole = {d for d in by_device
             if not devices._device_answers(house, d)}  # noqa: SLF001
    for eid, row in ledger.items():
        if not row.get("floor"):
            continue
        dev = str((house.registry.get(eid) or {}).get("device_id") or "")
        at = by_device[dev] if dev in whole else last.get(eid)
        if at is not None:
            row.update(since=at, floor=False)


# ---------------------------------------------------------------------------
# What the checks ask of it
# ---------------------------------------------------------------------------

def since(house: House, eid: str):
    """The stamp the present stretch began at, as far as anything knows."""
    live = (house.states.get(eid) or {}).get("last_changed")
    earlier = (house.snap.get("unavailable_since") or {}).get(eid)
    a, b = parse_ts(earlier), parse_ts(live)
    return earlier if a is not None and (b is None or a < b) else live


def at_least(house: House, eid: str) -> bool:
    """Whether `since` is only the latest the stretch can have begun."""
    return eid in (house.snap.get("unavailable_floor") or ())


def lead(house: House, eid: str, now: float) -> str:
    """"Since 7 Nov", or "For at least 9 days" when nothing says which day."""
    at = since(house, eid)
    if not at_least(house, eid):
        return f"Since {when(at)}"
    days = max(1, int((age_days(at, now) or 0) + 0.05))
    return f"For at least {days} day{'' if days == 1 else 's'}"


def began(house: House, eid: str) -> dict:
    """That one start, on the row, for every look at it (`began`)."""
    import began as starts  # noqa: PLC0415 - panel-local

    at = parse_ts(since(house, eid))
    return {} if at is None else {"began": [starts.row(
        eid, at, at_least(house, eid), "", "not answering")]}


def _before(house: House, eid: str) -> dict:
    return (house.snap.get("unavailable_before") or {}).get(eid) or {}


def only_in_runs(house: House, eid: str) -> str:
    """Why a silent reading on a device that answers is the device at rest, or
    "": its week holds nothing but short spells of values between silences.
    One spell is enough on something that does its work in runs, a vacuum or a
    machine with a status of its own; anything else has to have done it
    twice."""
    from .chores import status_entity  # noqa: PLC0415 — chores is heavier

    got = _before(house, eid)
    machine = any(domain_of(e) in ("vacuum", "lawn_mower")
                  for e in house.siblings(eid)) or bool(
                      status_entity(house, eid))
    if got.get("spells") and _in_spells(got, 1 if machine else 2):
        n = got["spells"]
        return (f"it had a value {'once' if n == 1 else f'{n} times'} in the "
                "last week, for a short while each time, and the device it is "
                "on is answering: it only reports while the device is working")
    if machine and got.get("runs") and not (
            got.get("longest") or 0) > RUN_SPELL_S:
        return ("it only reports while the device is working, and the device "
                "is answering")
    return ""


def goes_blank(house: House, eid: str) -> bool:
    """Whether going blank and coming back is this reading's ordinary week."""
    return (_before(house, eid).get("blanks") or 0) >= ROUTINE_BLANKS


__all__ = ["at_least", "candidates", "goes_blank", "lead", "merge",
           "only_in_runs", "read", "read_rows", "since"]
