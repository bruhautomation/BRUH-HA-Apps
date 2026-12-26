"""What the account's usage limit cost, and what waits when it is near.

Three parts, all small and all about the same fact: Claude's usage limit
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

**The pauses** (`note_pause`, `pauses`), in the same file: when automatic
work stopped for the account's limit or the owner's budget, when it was to
end and when it did. What holds runs now is kept elsewhere and is gone the
moment it ends, so "why did nothing run at lunch" had no answer by dinner.

**The order** (`tight`, `order`). While the account refuses runs
(`journal.standing_refusals`: until the time the refusal names), or the
usage tracker says the window is nearly spent, the runs the Resident spends
on rows a house check filed are taken in order of how often that check has
been confirmed right by the household (the settled ledger's scorecard), and
a check nobody has ever confirmed waits for the next window: one window's
length at most (`MAX_WAIT_S`), whatever is refused meanwhile. A safety check
never waits: freeze, frost, leak, smoke and gas (``safety.*``,
`SAFETY_IDS`) and the security checks (``sec.*``, a door left open or whose
sensors disagree), nor any row a tripped detector flagged ``safety``. Rows a
check did not file (a live state change) are not a check's run and keep
their place.

Stdlib only, and nothing here starts or stops a run: the caller decides.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time

import atomic_write

DAYS_FILE = os.environ.get("BRAIN_LIMIT_DAYS_FILE", "/data/limit_days.json")
KEEP_DAYS = 14
MAX_MISSED = 12
# Every writer is a thread of the panel, and each reads the file, changes
# it and writes it back.
_LOCK = threading.Lock()

# How long a pause is kept once it is over, and what held the runs.
KEEP_PAUSES_S = 48 * 3600
MAX_PAUSES = 200
BY_LIMIT = "Claude's usage limit"
BY_BUDGET = "the usage budget you set"
# An end that moved by less than a minute is the same end read again, and a
# hold still there two minutes after its end is the same hold, extended.
SAME_END_S = 60
PAUSE_SLACK_S = 120

# "Nearly spent", off the usage tracker's own figures: the session window
# at this share, or the weekly one at this. A refusal in the last session
# window is the other way in (the account has already said so).
NEARLY_SPENT_PCT = 90.0
WEEK_NEARLY_PCT = 95.0
RECENT_REFUSAL_S = 5 * 3600
# The longest a check nobody has confirmed waits for its first look: a
# session window is this long, so a new one has opened by then.
MAX_WAIT_S = 5 * 3600

# Above this share of refused runs in the week, the report suggests a
# lighter setting; at or under it the refusals are said and nothing is
# suggested.
SUGGEST_SHARE = 0.10

# Check ids (`checks.CHECKS`) never deferred, by prefix or exactly.
SAFETY_PREFIXES = ("safety.", "sec.")
# The frost night for outdoor water, a heater that should be running and is
# not, a door whose sensors disagree and one left open in the evening are
# a house's safety and security too, whatever their prefix, and so is the
# check that says a leak, smoke or door sensor has gone silent.
SAFETY_IDS = frozenset({"climate.freeze", "climate.frost_ahead",
                        "base.heater_idle", "dev.door_disagree",
                        "dev.lock_stale", "evening.left_open", "net.silent"})


# ---------------------------------------------------------------------------
# The tally
# ---------------------------------------------------------------------------

def _load(path: str | None = None) -> dict:
    """``{"days": {...}, "pauses": [...]}``, each empty when unread."""
    try:
        with open(path or DAYS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    data = data if isinstance(data, dict) else {}
    days, held = data.get("days"), data.get("pauses")
    return {"days": days if isinstance(days, dict) else {},
            "pauses": [p for p in held if _is_pause(p)]
            if isinstance(held, list) else []}


def _is_pause(row) -> bool:
    return isinstance(row, dict) and isinstance(row.get("from"), int) and all(
        row.get(k) is None or isinstance(row[k], int) for k in ("to", "until"))


def _save(data: dict, path: str | None = None) -> None:
    try:
        atomic_write.write_json(path or DAYS_FILE, {
            "days": dict(sorted(data["days"].items())[-KEEP_DAYS:]),
            "pauses": data["pauses"][-MAX_PAUSES:]})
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
        with _LOCK:
            data = _load(path)
            row = data["days"].setdefault(_day(ts, tz), {
                "runs": 0, "refused": 0, "missed": {}})
            row["runs"] = int(row.get("runs") or 0) + 1
            if refused:
                row["refused"] = int(row.get("refused") or 0) + 1
                _miss(row, missed)
            _save(data, path)
    except Exception:  # noqa: BLE001 — a tally never fails a run
        pass


def note_deferred(ts: float, names, *, tz: dt.tzinfo | None = None,
                  path: str | None = None) -> None:
    """Checks that waited for the next window (`order`), on their day."""
    names = [str(n) for n in names or () if str(n).strip()]
    if not names:
        return
    try:
        with _LOCK:
            data = _load(path)
            row = data["days"].setdefault(_day(ts, tz), {
                "runs": 0, "refused": 0, "missed": {}})
            for name in names:
                _miss(row, name)
            _save(data, path)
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
    for day, row in sorted(_load(path)["days"].items()):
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
# The pauses
# ---------------------------------------------------------------------------

def note_pause(why: str, until: float = 0.0, now: float | None = None, *,
               path: str | None = None) -> None:
    """What holds automatic work now (``why``, "" for nothing) and when that
    is to end. Asked every minute and whenever a hold changes, and written
    only when a pause begins, moves its end or is over. One a restart left
    open goes on if the hold still stands; if not, it ended when it said it
    would. Never raises."""
    now = time.time() if now is None else now
    until = float(until or 0)
    try:
        with _LOCK:
            data = _load(path)
            rows = data["pauses"]
            last = rows[-1] if rows and not rows[-1].get("to") else None
            if last:
                end = last.get("until") or 0
                if last.get("why") == why and not (
                        end and now > end + PAUSE_SLACK_S):
                    if abs(until - end) >= SAME_END_S:
                        last["until"] = int(until) or None
                        _save(data, path)
                    return
                last["to"] = int(min(end or now, now))
            elif not why:
                return
            if why:
                rows.append({"from": int(now), "to": None,
                             "until": int(until) or None, "why": why})
            data["pauses"] = [p for p in rows if not p.get("to")
                              or now - p["to"] < KEEP_PAUSES_S]
            _save(data, path)
    except Exception:  # noqa: BLE001 — a record never stops the work
        pass


def pauses(now: float | None = None, hours: float = 24, *,
           path: str | None = None) -> list[dict]:
    """The pauses of the last ``hours``, oldest first: ``{"from", "to",
    "until", "why"}``, ``to`` None for the one still on."""
    now = time.time() if now is None else now
    out = []
    for row in _load(path)["pauses"]:
        until = row.get("until")
        # Left open and past its end: nothing has closed it yet.
        to = row.get("to") or (until if until and until <= now else None)
        if not to or now - to < hours * 3600:
            out.append({"from": row["from"], "to": to, "until": until,
                        "why": row.get("why")})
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
          now: float | None = None) -> tuple[list, list]:
    """``(to run, in order; deferred)`` for a nearly spent window.

    Safety rows first, then rows that are not a check's, then check rows
    by their confirmed share (most confirmed first); a check row whose
    check has no confirmed finding is deferred. One that has already waited
    `MAX_WAIT_S` goes right after the safety rows, the longest wait first:
    behind the others it would never get in on a house whose changes fill
    every look."""
    now = time.time() if now is None else now
    scores = {str(r.get("source") or ""): r for r in scorecard or ()
              if isinstance(r, dict)}
    run, deferred = [], []
    for i, row in enumerate(rows or []):
        cid = check_id(row)
        if never_deferred(row):
            run.append(((0, 0.0, i), row))
            continue
        if not cid:
            run.append(((1, 0.0, i), row))
            continue
        rec = scores.get(str(row.get("source") or "")) or {}
        confirmed = int(rec.get("confirmed") or 0)
        if confirmed <= 0:
            since = float(row.get("waiting_since") or now)
            if now - since >= MAX_WAIT_S:
                run.append(((0, since, i), row))
            else:
                deferred.append(row)
            continue
        total = max(confirmed, int(rec.get("total") or 0))
        run.append(((2, -confirmed / total, i), row))
    run.sort(key=lambda kv: kv[0])
    return [r for _k, r in run], deferred


__all__ = [
    "BY_BUDGET", "BY_LIMIT", "DAYS_FILE", "MAX_WAIT_S", "NEARLY_SPENT_PCT",
    "RECENT_REFUSAL_S", "SUGGEST_SHARE", "WEEK_NEARLY_PCT", "check_id",
    "never_deferred", "note_deferred", "note_pause", "note_run", "order",
    "pauses", "report_lines", "suggestion", "tight", "week",
]
