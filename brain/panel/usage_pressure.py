"""What the account's usage limit cost, and what waits when it is near.

Two halves, both small and both about the same fact: Claude's usage limit
is a window, and inside a window that is nearly spent every run is a run
something else will not get.

**The tally** (`note_run`, `week`). The journal keeps its last couple of
thousand lines, which on a busy house is under a week, so "how many runs
did the account refuse on Tuesday" could not be answered by the time the
weekly report asked. One line per house day here: the Claude runs, the
refusals, and what did not run because of them, by the name a person
knows it by. Fed by a journal listener in the panel, so every run of any
kind that records itself is counted (the shell's rows when they are
booked).

**The order** (`tight`, `order`). Once the account has started refusing
runs, or the usage tracker says the window is nearly spent, the runs the
Resident spends on rows a house check filed are taken in order of how
often that check has been confirmed right by the household (the settled
ledger's scorecard), and a check nobody has ever confirmed waits for the
next window. A safety check never waits: freeze, frost, leak, smoke and
gas (``safety.*``, `SAFETY_IDS`) and the security checks (``sec.*``, a
door left open or whose sensors disagree), nor any row a tripped detector
flagged ``safety``. Rows a check did not
file (a live state change) are not a check's run and keep their place.

Stdlib only, and nothing here starts or stops a run: the caller decides.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

import atomic_write

DAYS_FILE = os.environ.get("BRAIN_LIMIT_DAYS_FILE", "/data/limit_days.json")
KEEP_DAYS = 14
MAX_MISSED = 12

# "Nearly spent", off the usage tracker's own figures: the session window
# at this share, or the weekly one at this. A refusal in the last session
# window is the other way in (the account has already said so).
NEARLY_SPENT_PCT = 90.0
WEEK_NEARLY_PCT = 95.0
RECENT_REFUSAL_S = 5 * 3600

# Above this share of refused runs in the week, the report suggests a
# lighter setting; at or under it the refusals are said and nothing is
# suggested.
SUGGEST_SHARE = 0.10

# Check ids (`checks.CHECKS`) never deferred, by prefix or exactly.
SAFETY_PREFIXES = ("safety.", "sec.")
# The frost night for outdoor water, a heater that should be running and is
# not, a door whose sensors disagree and one left open in the evening are
# a house's safety and security too, whatever their prefix.
SAFETY_IDS = frozenset({"climate.freeze", "climate.frost_ahead",
                        "base.heater_idle", "dev.door_disagree",
                        "evening.left_open"})


# ---------------------------------------------------------------------------
# The tally
# ---------------------------------------------------------------------------

def _load(path: str | None = None) -> dict:
    try:
        with open(path or DAYS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    days = data.get("days") if isinstance(data, dict) else None
    return days if isinstance(days, dict) else {}


def _save(days: dict, path: str | None = None) -> None:
    keep = dict(sorted(days.items())[-KEEP_DAYS:])
    try:
        atomic_write.write_json(path or DAYS_FILE, {"days": keep})
    except OSError:
        # A tally that could not be written costs one line of a report,
        # never the run it was told about.
        pass


def _day(ts: float, tz: dt.tzinfo | None) -> str:
    return dt.datetime.fromtimestamp(ts, tz).date().isoformat()


def note_run(ts: float, refused: bool, missed: str = "", *,
             tz: dt.tzinfo | None = None, path: str | None = None) -> None:
    """Count one Claude run on its house day; a refused one names what did
    not run (``missed``, in a person's words). Never raises."""
    try:
        days = _load(path)
        row = days.setdefault(_day(ts, tz), {"runs": 0, "refused": 0,
                                              "missed": {}})
        row["runs"] = int(row.get("runs") or 0) + 1
        if refused:
            row["refused"] = int(row.get("refused") or 0) + 1
            _miss(row, missed)
        _save(days, path)
    except Exception:  # noqa: BLE001 — a tally never fails a run
        pass


def note_deferred(ts: float, names, *, tz: dt.tzinfo | None = None,
                  path: str | None = None) -> None:
    """Checks that waited for the next window (`order`), on their day."""
    names = [str(n) for n in names or () if str(n).strip()]
    if not names:
        return
    try:
        days = _load(path)
        row = days.setdefault(_day(ts, tz), {"runs": 0, "refused": 0,
                                              "missed": {}})
        for name in names:
            _miss(row, name)
        _save(days, path)
    except Exception:  # noqa: BLE001
        pass


def _miss(row: dict, name: str) -> None:
    name = str(name or "").strip()
    if not name:
        return
    missed = row.get("missed") if isinstance(row.get("missed"), dict) else {}
    if name in missed or len(missed) < MAX_MISSED:
        missed[name] = int(missed.get(name) or 0) + 1
    row["missed"] = missed


def week(since: float, now: float, *, tz: dt.tzinfo | None = None,
         path: str | None = None) -> dict:
    """The window's refusals: ``{"runs", "refused", "share", "days":
    [{"day", "weekday", "runs", "refused"}], "missed": [names]}``, only the
    days with a refusal listed, and ``missed`` most-missed first."""
    first = _day(since, tz)
    last = _day(now, tz)
    runs = refused = 0
    out_days = []
    missed: dict[str, int] = {}
    for day, row in sorted(_load(path).items()):
        if not (first <= day <= last) or not isinstance(row, dict):
            continue
        n = int(row.get("runs") or 0)
        r = int(row.get("refused") or 0)
        runs += n
        refused += r
        for name, count in (row.get("missed") or {}).items():
            missed[name] = missed.get(name, 0) + int(count or 0)
        if r:
            try:
                weekday = dt.date.fromisoformat(day).strftime("%A")
            except ValueError:
                weekday = day
            out_days.append({"day": day, "weekday": weekday, "runs": n,
                             "refused": r})
    ranked = [k for k, _v in sorted(missed.items(),
                                    key=lambda kv: (-kv[1], kv[0]))]
    return {"runs": runs, "refused": refused,
            "share": (refused / runs) if runs else 0.0,
            "days": out_days, "missed": ranked[:6]}


def suggestion(tally: dict, settings: dict) -> str:
    """One lighter setting to try, or "": only past `SUGGEST_SHARE`."""
    if float(tally.get("share") or 0) <= SUGGEST_SHARE:
        return ""
    if str((settings or {}).get("model") or "").strip():
        return ("choosing a lighter Claude model, or letting brAIn pick one "
                "per job (Settings, Model & usage)")
    if str((settings or {}).get("thinking") or "normal") != "light":
        return ("setting How hard brAIn thinks to Light (Settings, Model & "
                "usage)")
    return ""


def report_lines(tally: dict, settings: dict) -> list[str]:
    """The weekly report's lines about the limit; [] when nothing was
    refused."""
    if not tally.get("refused"):
        return []
    per_day = ", ".join(f"{d['weekday']} {d['refused']} of {d['runs']}"
                        for d in tally.get("days") or [])
    out = [f"Claude's usage limit refused {tally['refused']} of "
           f"{tally['runs']} runs this week ({per_day})"]
    if tally.get("missed"):
        out.append("What did not run while it refused: "
                   + ", ".join(tally["missed"]))
    tip = suggestion(tally, settings)
    if tip:
        out.append(f"More than a tenth of the runs were refused; worth "
                   f"{tip}")
    return out


# ---------------------------------------------------------------------------
# The order
# ---------------------------------------------------------------------------

def tight(budget: dict | None, refusals: list[float] | None,
          now: float | None = None) -> str:
    """Why the window counts as nearly spent, or "" when it does not."""
    now = time.time() if now is None else now
    if any(now - float(t) <= RECENT_REFUSAL_S for t in refusals or ()):
        return "Claude's usage limit refused a run in this window"
    budget = budget or {}
    if budget.get("source") == "account":
        if float(budget.get("used_percent") or 0) >= NEARLY_SPENT_PCT:
            return "the usage window is nearly spent"
        if float(budget.get("week_percent") or 0) >= WEEK_NEARLY_PCT:
            return "the week's usage is nearly spent"
    return ""


def check_id(row: dict) -> str:
    """The house check a row came from, or "" (a live signal)."""
    src = str((row or {}).get("source") or "")
    return src[len("check:"):] if src.startswith("check:") else ""


def never_deferred(row: dict) -> bool:
    cid = check_id(row)
    return bool((row or {}).get("safety")) or cid in SAFETY_IDS or \
        cid.startswith(SAFETY_PREFIXES)


def order(rows: list[dict], scorecard: list[dict],
          safety_rank=None) -> tuple[list, list]:
    """``(to run, in order; deferred)`` for a nearly spent window.

    Safety rows first, then rows that are not a check's, then check rows
    by their confirmed share (most confirmed first); a check row whose
    check has no confirmed finding is deferred. ``safety_rank(row)`` (the
    budget lane's `rank`: a detector, food storage, security, water,
    heating) puts the rows it ranks first, in its order, and never defers
    them (#1835)."""
    scores = {str(r.get("source") or ""): r for r in scorecard or ()
              if isinstance(r, dict)}
    run, deferred = [], []
    for i, row in enumerate(rows or []):
        cid = check_id(row)
        ranked = None
        if safety_rank is not None:
            try:
                ranked = safety_rank(row)
            except Exception:  # noqa: BLE001 — unranked keeps its place
                ranked = None
        if ranked is not None:
            run.append(((0, float(ranked), i), row))
            continue
        if never_deferred(row):
            run.append(((0, 9.0, i), row))
            continue
        if not cid:
            run.append(((1, 0.0, i), row))
            continue
        rec = scores.get(str(row.get("source") or "")) or {}
        confirmed = int(rec.get("confirmed") or 0)
        if confirmed <= 0:
            deferred.append(row)
            continue
        total = max(confirmed, int(rec.get("total") or 0))
        run.append(((2, -confirmed / total, i), row))
    run.sort(key=lambda kv: kv[0])
    return [r for _k, r in run], deferred


__all__ = [
    "DAYS_FILE", "NEARLY_SPENT_PCT", "RECENT_REFUSAL_S", "SUGGEST_SHARE",
    "WEEK_NEARLY_PCT", "check_id", "never_deferred",
    "note_deferred", "note_run", "order", "report_lines", "suggestion",
    "tight", "week",
]
