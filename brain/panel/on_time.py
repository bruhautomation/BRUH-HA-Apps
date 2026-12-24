"""Whether what brAIn does on a schedule still comes.

A loop that beats says nothing about what comes out of it: a weekly report
whose run fails every Sunday, and an access review that is held every time it
is due, leave every loop alive and the household waiting for something nobody
notices is missing. So each regular job has a limit (`JOBS`), and one past it
is said in two places from one judgement (`late`): the health verdict and one
finding (`checks.system.regular_jobs`), which clears once the job has come.

**Silence is not lateness when it was decided.** A job that is switched off is
not judged, and one that looked and had nothing to say kept its promise:
`done(quiet=True)` is as good as a report, and Diagnostics says which it was.

**The app being off is not a job that stopped** (`since`): after a gap in
brAIn's own looking, and for a job that was just switched on, the clock starts
again.

When each job last came is mostly on record already (the notes, the house
book, the review's stamp). This file keeps only what nothing else does: since
when the job has been on, a look that had nothing to say, and why the last try
failed, all of which a restart used to forget.
"""
from __future__ import annotations

import json
import logging
import os

import atomic_write
import journal
import numfmt
import textclip

log = logging.getLogger("brain.on_time")

STORE = os.environ.get("BRAIN_ON_TIME_FILE", "/data/on-time.json")

DAY_S = 86400
# A report due this morning is not late before the morning is over.
GRACE_S = DAY_S // 2
# brAIn not looking for this long is the app having been off.
AWAY_S = 3 * DAY_S
MAX_WHY = 200

# Each job: how many days without one is too many, the sentence that names it
# (a finding's text, so it never varies), and what a person can do.
JOBS = {
    "weekly": {
        "days": 14, "name": "Weekly report",
        "late": "The weekly report has not come for two weeks",
        "fix": "brAIn tries again on the day you chose for it. To have one "
               "now, type “brain weekly send” in the terminal."},
    "access": {
        "days": 14, "name": "Who can reach the house",
        "late": "The review of who can reach the house has not run for two weeks",
        "fix": "Press Run under ⚙ › Diagnostics › Who can reach the house."},
    "book": {
        "days": 14, "name": "House book",
        "late": "The house book has not been brought up to date for two weeks",
        "fix": "Open Knowledge › House book and choose Rewrite the whole book "
               "in its menu."},
    "sre": {
        "days": 7, "name": "Overnight health check",
        "late": "The overnight health check has not run for a week",
        "fix": "Press Run under ⚙ › Diagnostics › Overnight health check."},
    # Measured, not run: a house where nobody touches a thing in the morning
    # has no answer to give, which is worth one card and is not brAIn failing.
    "wake": {
        "days": 21, "name": "When the house wakes", "measured": True,
        "late": "brAIn cannot tell when the house wakes up",
        "fix": "Until it can, the morning brief comes at the hour set for it. "
               "It is timed by the first thing somebody does in the app, by "
               "voice or on a wall button, or by an alarm armed at night."},
}

# How a run ended, for a person. A run that ended any other way carries its
# own sentence.
_ENDED = {
    "timeout": "it ran out of time",
    "max_turns": "it ran out of room before it was finished",
    "unparseable": "the answer could not be read",
    "auth": "Claude refused brAIn's sign-in",
    "no_cli": "Claude could not be started",
    "crash": "Claude stopped half way",
    "rate_limited": "Claude's usage limit was reached",
    "stopped": "brAIn was restarted while it was at it",
}

# Why, when it was a fault in brAIn and not something it can name.
BROKE = "something went wrong in brAIn while it was at it"

# The server's reader (`areas.on_time.rows`), for the checks' snapshot, which
# cannot import the server.
READER = None


# ---------------------------------------------------------------------------
# What is kept
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    """``{"looked": ts, "jobs": {name: {...}}}``; an unreadable file is an
    empty one, which reads as every job just switched on."""
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
    return {"looked": _num(data.get("looked")),
            "jobs": {k: v for k, v in jobs.items() if isinstance(v, dict)}}


def _change(edit, path: str | None = None) -> None:
    """Change the file. Never raises: what it records already happened."""
    path = path or STORE
    if not os.path.isdir(os.path.dirname(path) or "."):
        return
    try:
        with atomic_write.locked(path):
            data = load(path)
            before = json.dumps(data, sort_keys=True)
            edit(data)
            if json.dumps(data, sort_keys=True) != before:
                atomic_write.write_store(path, data)
    except OSError as exc:
        log.warning("could not record a regular job: %s", exc)


def done(name: str, now: float, *, quiet: bool = False) -> None:
    """The job came, or (``quiet``) looked and had nothing to say."""
    _change(lambda data: data["jobs"].setdefault(name, {}).update(
        done=int(now), quiet=bool(quiet)))


def failed(name: str, why: str, now: float) -> None:
    """A try that came to nothing, and why."""
    if name in JOBS:
        _change(lambda data: data["jobs"].setdefault(name, {}).update(
            failed=int(now), why=journal.scrub(str(why or ""))[:MAX_WHY]))


def note(rows: dict, now: float) -> None:
    """Keep since when each job has been on, and that brAIn looked."""
    def edit(data: dict) -> None:
        data["looked"] = int(now)
        for name, row in rows.items():
            data["jobs"].setdefault(name, {})["since"] = \
                0 if row.get("off") else int(row["since"])
    _change(edit)


def since(kept: dict, name: str, now: float, *, evidence: float = 0.0,
          away_s: float = AWAY_S) -> float:
    """Since when this job has had its chance.

    ``evidence`` is the last sign of the job on record, for the first look
    after an update: the clock starts there and not at the update.
    """
    if kept["looked"] and now - kept["looked"] > away_s:
        return now
    entry = kept["jobs"].get(name) or {}
    if "since" not in entry:
        return min(evidence, now) or now
    return _num(entry["since"]) or now


# ---------------------------------------------------------------------------
# The judgement
# ---------------------------------------------------------------------------

def row(name: str, kept: dict, now: float, *, off: str = "", last: float = 0.0,
        holding: str = "", evidence: float = 0.0,
        away_s: float = AWAY_S) -> dict:
    """One job's facts: ``off`` (why it is not meant to come), when it last
    did, why the last try failed, and what holds it now."""
    entry = kept["jobs"].get(name) or {}
    looked = _num(entry.get("done"))
    came = max(_num(last), looked)
    tried = _num(entry.get("failed"))
    return {
        "off": off, "last": int(came),
        "quiet": bool(entry.get("quiet")) and looked >= came > 0,
        "since": int(since(kept, name, now, evidence=evidence or came,
                           away_s=away_s)),
        "failed": int(tried) if tried > came else 0,
        "why": str(entry.get("why") or "") if tried > came else "",
        "holding": str(holding or "").strip().rstrip("."),
    }


def _late(name: str, row: dict, now: float) -> bool:
    if row.get("off") or not row.get("since"):
        return False
    return (now - max(_num(row.get("last")), _num(row["since"]))
            > JOBS[name]["days"] * DAY_S + GRACE_S)


def _came(job: dict, row: dict) -> str:
    last = _num(row.get("last"))
    if not last:
        lead = ("It has been measuring" if job.get("measured")
                else "There has been none")
        return f"{lead} since {_day(row['since'])}."
    if job.get("measured"):
        return f"The last day it could measure was {_day(last)}."
    if row.get("quiet"):
        return f"brAIn last had nothing to say on {_day(last)}."
    return f"The last one was on {_day(last)}."


def _reason(job: dict, row: dict) -> str:
    if row.get("why"):
        ended = _ENDED.get(journal.classify({"error": row["why"]}))
        return (f"The last try, on {_day(row['failed'])}, did not work: "
                f"{ended or textclip.clip(row['why'], 160).rstrip('.')}.")
    if row.get("holding"):
        return (f"{'So far' if job.get('measured') else 'It is waiting'}: "
                f"{row['holding']}.")
    if job.get("measured"):
        return ("brAIn has not been able to read what happens in the house "
                "since then.")
    return "brAIn has not started one, and nothing it knows of is holding it."


def late(rows: dict | None, now: float) -> list[dict]:
    """The jobs past their limit: the sentence, when it last came, the reason
    and what to do."""
    out = []
    for name, job in JOBS.items():
        row = (rows or {}).get(name)
        if not isinstance(row, dict) or not _late(name, row, now):
            continue
        out.append({"id": name, "text": job["late"],
                    "detail": f"{_came(job, row)} {_reason(job, row)}",
                    "fix": job["fix"],
                    "technical": [row["why"]] if row.get("why") else [],
                    "measured": bool(job.get("measured"))})
    return out


def lines(rows: dict | None, now: float) -> list[dict]:
    """Every job in one line, for Diagnostics: ``{name, said, late}``."""
    behind = {job["id"] for job in late(rows, now)}
    out = []
    for name, job in JOBS.items():
        row = (rows or {}).get(name)
        # What is measured has a line of its own there.
        if not isinstance(row, dict) or job.get("measured"):
            continue
        last = _num(row.get("last"))
        if row.get("off"):
            said = f"off: {row['off']}"
        elif row.get("quiet"):
            said = f"looked on {_day(last)}, with nothing new to say"
        elif last:
            said = f"last on {_day(last)}"
        else:
            said = "not yet"
        if not row.get("off") and (row.get("why") or name in behind):
            said += f". {_reason(job, row).rstrip('.')}"
        out.append({"name": job["name"], "said": said, "late": name in behind})
    return out


def for_checks(now: float) -> list[dict] | None:
    """What `sys.regular_jobs` reads, or None when nobody could say."""
    if READER is None:
        return None
    try:
        rows = READER(now)
    except Exception as exc:  # noqa: BLE001 — a check that cannot look says so
        log.debug("could not read the regular jobs: %s", exc)
        return None
    # One that could not be read would be cleared as if it had come.
    return late(rows, now) if len(rows) == len(JOBS) else None


def _num(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _day(ts: float) -> str:
    try:
        import baselines  # noqa: PLC0415 — the house's own clock
        tz = baselines.house_timezone()[0]
    except Exception:  # noqa: BLE001 — the process's zone, then
        tz = None
    return numfmt.day(ts, tz) or "an unknown day"


__all__ = ["AWAY_S", "BROKE", "GRACE_S", "JOBS", "STORE", "done", "failed",
           "for_checks", "late", "lines", "load", "note", "row", "since"]
