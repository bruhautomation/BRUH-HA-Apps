"""What brAIn does by itself once a night or once a week, and skipping one run.

Every one of these jobs has a loop of its own that decides when it is due;
nothing here starts any of them. This file holds what Scheduled events needs
beside that: what each is called, when its next turn is (`turn`, the same
arithmetic the loops do), and the one thing a person may do to it there. A
skip is for one turn: it is a stamp the loop asks for (`skipped`), it ends when
that turn does, and it is kept across a restart, which would otherwise run a
job somebody had just stopped.
"""
from __future__ import annotations

import datetime as dt

import schedule_store

# What each is called, and what it is for. A name here is also the word in the
# skip's key, so it is never changed.
JOBS = {
    "bedtime": ("Bedtime checks", "Looks for what was left on or open."),
    "healing": ("Overnight repairs",
                "Tries the safe repairs you switched on."),
    "own_work": ("One thing from its own list",
                 "Works on one item of what it would like to improve."),
    "measure": ("Measuring the house",
                "Works out what is normal here from the last weeks."),
    "grade": ("Checking its own answers",
              "Compares what it told you with what you said about it."),
    "sre": ("Overnight health check",
            "Looks for what has stopped working."),
    "study": ("Study session", "Reads up on one part of the house, weekly."),
    "reflect": ("Looking back on the day",
                "Thinks over how it did with the people here."),
    "brief": ("Morning brief", "Sent to the phones you chose."),
    "weekly": ("Weekly report", "Sent to the phones you chose."),
}


def turn(now: float, minute, length_min: float, tz, done=None,
         weekday: int | None = None) -> tuple[float, float] | None:
    """`(start, end)` of the first turn that is not over and not ``done``.

    ``minute`` is given each day's noon and answers with that day's start in
    minutes past its midnight (past 1440 for one in the small hours after
    it), or None for a day with no turn. ``done`` is asked about each turn's
    `(start, end)`; ``weekday`` keeps to one day of the week."""
    noon = dt.datetime.fromtimestamp(now, tz).replace(
        hour=12, minute=0, second=0, microsecond=0)
    for ahead in range(-2, 16):
        day = noon + dt.timedelta(days=ahead)
        starts = minute(day) if weekday in (None, day.weekday()) else None
        if starts is None:
            continue
        late, clock = divmod(int(starts), 1440)
        start = (day + dt.timedelta(days=late)).replace(
            hour=clock // 60, minute=clock % 60).timestamp()
        end = start + length_min * 60
        if end > now and not (done and done(start, end)):
            return start, end
    return None


def _key(job: str) -> str:
    return f"skip_{job}"


def skipped_until(job: str) -> float:
    return schedule_store.get(_key(job))


def skipped(job: str, now: float) -> bool:
    """Whether somebody said this job is not to start now."""
    return skipped_until(job) > now


def skip(job: str, until: float) -> None:
    """Leave out every start of ``job`` before ``until``; 0 takes it back."""
    if job not in JOBS:
        raise KeyError(job)
    schedule_store.set(_key(job), until)


__all__ = ["JOBS", "skip", "skipped", "skipped_until", "turn"]
