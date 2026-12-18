#!/usr/bin/env python3
"""The Backups tab's list of git snapshots, and which ones pruning keeps.

The watcher takes a snapshot every hour whether anybody played or not, so
the newest hundred were a few days of "nobody online". `listing` only
chooses what is LISTED. `prune_plan` is the one rule for what
`scripts/prune_snapshots.py` may take out of history, and it never takes a
snapshot the list holds up as worth keeping.

* Every snapshot taken while somebody was on is listed, and so is the one
  just before and just after each stretch of play (how the world was before
  they started, and how they left it), marked as such.
* A snapshot somebody asked for, or one taken before a world change or a
  restore (its `kind`), is always listed.
* Between those, a stretch with nobody on is one row per local day: the
  newest snapshot of the stretch that day, carrying how many it stands for
  and when the stretch began. With nobody on, nothing anybody built changed.

Pruning keeps one snapshot of every local day: on a quiet day, its newest. Before it did (#2277), a quiet day older than the newest `keep` lost
every snapshot, and the list went from one day straight to the day before
last with nothing to restore in between.
"""
from __future__ import annotations

import re
import time
from typing import Any

# How many commits the Backups tab reads from git: hourly, about seven weeks.
READ_LIMIT = 1200
QUIET_KINDS = ("", "scheduled")


def record(body: str) -> tuple[str, int | None]:
    """The kind and the player count a snapshot's commit body carries.

    "Kind: scheduled | manual | before a restore | before a world change"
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
            capped: bool = False) -> dict[str, Any]:
    """`commits` newest first (as `git log` gives them). `tz_offset_min` is
    the viewer's `Date.getTimezoneOffset()`, so a "day" is their day."""
    def day(c: dict) -> int:
        return (int(c["ts"]) - int(tz_offset_min) * 60) // 86400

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
    run: dict[str, Any] | None = None  # the row standing for a quiet stretch today
    for i, c in enumerate(commits):
        if _quiet(c) and i not in around and i != 0:
            if run is not None and run["_day"] == day(c):
                run["folded"] += 1
                run["folded_from"] = int(c["ts"])
                continue
            run = {**c, "folded": 0, "folded_from": int(c["ts"]), "_day": day(c)}
            shown.append(run)
            continue
        run = None
        row = {**c}
        if i in around:
            row["around"] = around[i]
        shown.append(row)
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
