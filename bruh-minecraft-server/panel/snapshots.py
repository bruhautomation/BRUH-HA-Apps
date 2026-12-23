#!/usr/bin/env python3
"""The Backups tab's list of git snapshots, and which ones pruning keeps.

The watcher takes a snapshot every hour whether anybody played or not, so
the newest hundred were a few days of "nobody online". `listing` only
chooses what is LISTED. `prune_plan` is the one rule for what
`scripts/prune_snapshots.py` may take out of history, and it never takes a
snapshot the list holds up as worth keeping.

* Every snapshot taken while somebody was on is listed.
* A snapshot somebody asked for, or one taken before a world change or a
  restore (its `kind`), is always listed.
* Between those, a stretch with nobody on is one row per local day, the
  newest one included (#2360): the newest snapshot of the stretch that day,
  carrying how many it stands for and when the stretch began, and marked
  "before" or "after" when it borders play. With nobody on, nothing anybody
  built changed. A join or leave the journal recorded inside a stretch
  splits it (#2361): a snapshot only says who was on as it was taken.

Pruning keeps one snapshot of every local day: on a quiet day, its newest. Before it did (#2277), a quiet day older than the newest `keep` lost
every snapshot, and the list went from one day straight to the day before
last with nothing to restore in between.
"""
from __future__ import annotations

import bisect
import re
import time
from typing import Any

# How many commits the Backups tab reads from git: hourly, about seven weeks.
READ_LIMIT = 1200
QUIET_KINDS = ("", "scheduled")


def record(body: str) -> tuple[str, int | None]:
    """The kind and the player count a snapshot's commit body carries.

    "Kind: scheduled | manual | before a restore | before a world change |
    before a companion change"
    (older snapshots have none: ""), and "Players online at backup: N"
    (None when it was not recorded, or the server did not answer)."""
    kind = re.search(r"^Kind: (.{1,40})$", body, re.M)
    on = re.search(r"^Players online at backup: (\d{1,4})$", body, re.M)
    return (kind.group(1) if kind else "", int(on.group(1)) if on else None)


def _played(c: dict) -> bool:
    return bool(c.get("players"))


def _quiet(c: dict) -> bool:
    return not _played(c) and str(c.get("kind") or "") in QUIET_KINDS


def listing(commits: list[dict[str, Any]], tz_offset_min: int = 0,
            capped: bool = False, plays: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """`commits` newest first (as `git log` gives them). `tz_offset_min` is
    the viewer's `Date.getTimezoneOffset()`, so a "day" is their day.
    `plays` are the joins and leaves the world's journal recorded (`t`,
    `player`): a stretch is never folded across one, because a snapshot
    only says who was on at the moment it was taken (#2361)."""
    def day(c: dict) -> int:
        return (int(c["ts"]) - int(tz_offset_min) * 60) // 86400

    played_at = sorted(int(p["t"]) for p in (plays or [])
                       if isinstance(p, dict) and isinstance(p.get("t"), (int, float)))

    def play_between(older: int, newer: int) -> bool:
        lo = bisect.bisect_right(played_at, older)
        return lo < len(played_at) and played_at[lo] <= newer

    n = len(commits)
    around: dict[int, str] = {}
    for i, c in enumerate(commits):
        if not _played(c):
            continue
        # Newer neighbour without players: how they left it.
        if i > 0 and _quiet(commits[i - 1]):
            around.setdefault(i - 1, "after")
        # Older neighbour without players: how it was before they started.
        if i + 1 < n and _quiet(commits[i + 1]):
            around.setdefault(i + 1, "before")

    shown: list[dict[str, Any]] = []
    # The row standing for the quiet stretch being read: its newest
    # snapshot, which holds the world as the stretch left it (#2360).
    run: dict[str, Any] | None = None
    for i, c in enumerate(commits):
        if not _quiet(c):
            run = None
            shown.append({**c})
            continue
        if (run is not None and run["_day"] == day(c)
                and not play_between(int(c["ts"]), run["folded_from"])):
            run["folded"] += 1
            run["folded_from"] = int(c["ts"])
            if around.get(i) == "after" and "around" not in run:
                run["around"] = "after"
            continue
        if run is not None and play_between(int(c["ts"]), run["folded_from"]):
            # Somebody came and went between two quiet snapshots.
            run.setdefault("around", "after")
            around.setdefault(i, "before")
        run = {**c, "folded": 0, "folded_from": int(c["ts"]), "_day": day(c)}
        if i in around:
            run["around"] = around[i]
        shown.append(run)
    for row in shown:
        row.pop("_day", None)
        if not row.get("folded"):
            row.pop("folded", None)
            row.pop("folded_from", None)
    return {"git": shown, "git_total": n, "git_capped": bool(capped),
            "git_oldest": int(commits[-1]["ts"]) if commits else None}


def _local_day(ts: int, tz_offset_min: int | None) -> int:
    if tz_offset_min is None:
        # The house's own clock (the add-on runs in Home Assistant's zone).
        return (int(ts) + time.localtime(int(ts)).tm_gmtoff) // 86400
    return (int(ts) - int(tz_offset_min) * 60) // 86400


def prune_plan(commits: list[dict[str, Any]], keep: int,
               tz_offset_min: int | None = None) -> list[str | None]:
    """Why each snapshot is kept, or None for one pruning may drop.

    `commits` newest first. Kept: the newest `keep`; every one taken while
    somebody was on and the one just before and just after each stretch of
    play; every one somebody asked for or taken before a restore or a world
    change; every one whose players were not recorded (nobody can say it
    was quiet); and, on a day none of those keeps, its newest quiet one, so
    no day with snapshots drops out of the list. Only a scheduled (or kind-less) snapshot
    that recorded nobody online, older than the newest `keep`, not beside
    play and not its day's last, goes. `tz_offset_min` is as `listing`
    takes it; None is the machine's own zone.
    """
    keep = max(1, int(keep))
    n = len(commits)
    beside: dict[int, str] = {}
    for i, c in enumerate(commits):
        if _played(c):
            if i > 0:
                beside.setdefault(i - 1, "after play")
            if i + 1 < n:
                beside.setdefault(i + 1, "before play")
    why: list[str | None] = []
    days: set[int] = set()
    for i, c in enumerate(commits):
        kind = str(c.get("kind") or "")
        day = _local_day(c["ts"], tz_offset_min)
        if i < keep:
            why.append("newest")
        elif c.get("players") is None:
            why.append("players not recorded")
        elif _played(c):
            why.append("played")
        elif kind not in QUIET_KINDS:
            why.append(kind)
        elif i in beside:
            why.append(beside[i])
        elif day not in days:
            why.append("last of the day")
        else:
            why.append(None)
        if why[-1]:
            # A day with any snapshot kept can be restored from the list.
            days.add(day)
    return why


__all__ = ["listing", "prune_plan", "record", "READ_LIMIT"]
