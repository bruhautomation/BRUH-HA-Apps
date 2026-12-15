#!/usr/bin/env python3
"""The Backups tab's list of git snapshots: weeks of history on one screen.

The watcher takes a snapshot every hour whether anybody played or not, so
the newest hundred were a few days of "nobody online". This only chooses
what is LISTED; every snapshot stays in the repository as it was (no
history is deleted or rewritten here).

* Every snapshot taken while somebody was on is listed, and so is the one
  just before and just after each stretch of play (how the world was before
  they started, and how they left it), marked as such.
* A snapshot somebody asked for, or one taken before a world change or a
  restore (its `kind`), is always listed.
* Between those, a stretch with nobody on is one row per local day: the
  newest snapshot of the stretch that day, carrying how many it stands for
  and when the stretch began. With nobody on, nothing anybody built changed.
"""
from __future__ import annotations

from typing import Any

# How many commits the Backups tab reads from git: hourly, about seven weeks.
READ_LIMIT = 1200
QUIET_KINDS = ("", "scheduled")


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


__all__ = ["listing", "READ_LIMIT"]
