#!/usr/bin/env python3
"""The Backups tab's list of git snapshots, and which ones pruning keeps.

The watcher takes a snapshot every hour whether anybody played or not, so
the newest hundred were a few days of "nobody online". `listing` only
chooses what is LISTED. `prune_plan` is the one rule for what
`scripts/prune_snapshots.py` may take out of history.

* Every snapshot taken while somebody was on is listed.
* A snapshot somebody asked for, or one taken before a world change or a
  restore (its `kind`), is always listed.
* Between those, a stretch with nobody on is one row per local day, the
  newest one included (#2360): the newest snapshot of the stretch that day,
  carrying how many it stands for and when the stretch began, and marked
  "before" or "after" when it borders play. With nobody on, nothing anybody
  built changed. A join or leave the journal recorded inside a stretch
  splits it (#2361): a snapshot only says who was on as it was taken.

Pruning thins with age: everything of the last days, then the newest snapshot
of each day, then of each week. It used to keep every snapshot taken while
somebody was on, for ever, so on a server that is played on every day nothing
was dropped and the history grew without end.
"""
from __future__ import annotations

import bisect
import re
import time
from typing import Any

# How many commits the Backups tab reads from git: hourly, about seven weeks.
READ_LIMIT = 1200
# Backups nobody pressed for: the hourly one, and those an automation or a
# dashboard button asks Home Assistant for, which can be as many.
QUIET_KINDS = ("", "scheduled", "asked by Home Assistant")
# What pruning keeps (prune_plan), in days back from the newest snapshot.
ALL_DAYS = 2
DAILY_DAYS = 30
CHANGE_DAYS = 90


def record(body: str) -> tuple[str, int | None]:
    """The kind and the player count a snapshot's commit body carries.

    "Kind: scheduled | manual | asked by Home Assistant | before a restore |
    before a world change | before a companion change"
    (older snapshots have none: ""), and "Players online at backup: N"
    (None when it was not recorded, or the server did not answer)."""
    kind = re.search(r"^Kind: (.{1,40})$", body, re.M)
    on = re.search(r"^Players online at backup: (\d{1,4})$", body, re.M)
    return (kind.group(1) if kind else "", int(on.group(1)) if on else None)


def named(body: str) -> dict[str, str | None]:
    """The change a companion snapshot was taken before ("Change: …") and the
    caller's job it is a part of ("Job: …"); None in older snapshots."""
    change = re.search(r"^Change: (.{1,80})$", body, re.M)
    job = re.search(r"^Job: ([A-Za-z0-9_.:\-]{1,40})$", body, re.M)
    return {"change": change.group(1).strip() if change else None,
            "job": job.group(1) if job else None}


def _parts(commits: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
    """Index -> (n, of) for the listed snapshots of one job, oldest first.
    Which one is from before the whole job is not known: a part too small
    for a snapshot, pruning and the read limit can all leave its start out."""
    jobs: dict[str, list[int]] = {}
    for i, c in enumerate(commits):
        if c.get("job"):
            jobs.setdefault(str(c["job"]), []).append(i)
    return {i: (len(ix) - k, len(ix)) for ix in jobs.values() for k, i in enumerate(ix)}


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
    parts = _parts(commits)
    # The row standing for the quiet stretch being read: its newest
    # snapshot, which holds the world as the stretch left it (#2360).
    run: dict[str, Any] | None = None
    for i, c in enumerate(commits):
        if not _quiet(c):
            run = None
            row = {**c}
            if i in parts:
                row["part"], row["parts"] = parts[i]
            shown.append(row)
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
        row.pop("job", None)  # the caller's id: `part` and `parts` say it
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

    `commits` newest first. A snapshot is the whole world, so the newest of a
    day holds everything that was built that day. Kept, counting back from the
    newest snapshot:

    * the newest `keep`, and everything of the last ALL_DAYS;
    * every one somebody pressed for in the panel (`manual`);
    * every one taken before a world change or a restore, for CHANGE_DAYS;
    * the newest of each day for DAILY_DAYS, and before that the newest of
      each week.

    So a stretch of time never loses its last snapshot: a day loses its own
    only once a later one of the same week is there. `tz_offset_min` is as
    `listing` takes it; None is the machine's own zone.
    """
    keep = max(1, int(keep))
    why: list[str | None] = []
    days: set[int] = set()
    weeks: set[int] = set()
    for i, c in enumerate(commits):
        kind = str(c.get("kind") or "")
        age = (int(commits[0]["ts"]) - int(c["ts"])) / 86400
        day = _local_day(c["ts"], tz_offset_min)
        week = (day + 3) // 7  # from Monday: day 0 was a Thursday
        if i < keep:
            reason = "newest"
        elif age <= ALL_DAYS:
            reason = f"last {ALL_DAYS} days"
        elif kind == "manual":
            reason = kind
        elif kind not in QUIET_KINDS and age <= CHANGE_DAYS:
            reason = kind
        elif age <= DAILY_DAYS:
            reason = "last of the day" if day not in days else None
        else:
            reason = "last of the week" if week not in weeks else None
        why.append(reason)
        days.add(day)
        weeks.add(week)
    return why


__all__ = ["listing", "named", "prune_plan", "record", "READ_LIMIT"]
