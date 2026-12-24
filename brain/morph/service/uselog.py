"""The two logs Morph's learning reads: how the dashboard is used, and what
came of each request and suggestion.

``usage.jsonl`` is appended by the integration, in Home Assistant's own
container, with every tap; ``outcomes.jsonl`` by this service. Both are kept
for as long as something reads them and pruned once a day, while rows go on
arriving (`paths.take_jsonl`).
"""
from __future__ import annotations

import threading

import paths
import wording

# Between a reader and the day's pruning, which has a log out of its place
# for a moment: read then, it says nobody used the dashboard.
_LOCK = threading.Lock()
LOG_ROWS = 50000


def usage(since: float = 0.0) -> list[dict]:
    with _LOCK:
        rows = paths.read_jsonl(paths.USAGE, limit=LOG_ROWS)
    return [r for r in rows if float(r.get("ts") or 0) >= since]


LOG_SENTENCES = {
    "never": ("Morph has no record of use yet: the panel has not logged a single tap, so the zero "
              "counts are not evidence that nobody uses the dashboard."),
    "unreadable": ("The use log could not be read, so the counts are missing, not zero: they are not "
                   "evidence that nobody uses the dashboard."),
    "quiet": "The use log is there and holds nothing from the last 30 days: nobody used the dashboard.",
    "ok": "",
}


def usage_log(since: float) -> dict:
    with _LOCK:
        return _usage_log(since)


def _usage_log(since: float) -> dict:
    """What the use log can say, apart from its counts. A digest of
    0 events over 0 days read the same whether nothing had ever been
    logged, the file could not be read, or the household really did not
    touch the page for a month — and only the last is evidence about the
    dashboard. ``state`` is never | unreadable | quiet | ok."""
    try:
        size = paths.USAGE.stat().st_size
    except FileNotFoundError:
        return {"state": "never", "newest_at": None}
    except OSError:
        return {"state": "unreadable", "newest_at": None}
    if not paths.USAGE.is_file():
        return {"state": "unreadable", "newest_at": None}
    try:
        with open(paths.USAGE, encoding="utf-8") as f:
            f.read(1)
    except OSError:
        return {"state": "unreadable", "newest_at": None}
    rows = paths.read_jsonl(paths.USAGE, limit=LOG_ROWS) if size else []
    newest = max((float(r.get("ts") or 0) for r in rows), default=0.0) or None
    if not rows:
        return {"state": "never", "newest_at": None}
    return {"state": "ok" if newest and newest >= since else "quiet", "newest_at": newest}


# How long each log is kept: the longest window anything reads of it
# (`learning.WINDOW_S` of use, `learning.scorecard`'s quarter of outcomes).
USAGE_KEEP_S = 60 * 86400
OUTCOMES_KEEP_S = 90 * 86400
OUTCOME_CHARS = 300


def _drop(path, stamp: str, before: float) -> None:
    """Drop a log's rows from before then, and lose none that is added
    meanwhile. A log with nothing that old is left as it is."""
    def old(row: dict) -> bool:
        return float(row.get(stamp) or 0) < before
    with _LOCK:
        if not (paths.aside(path).exists() or any(map(old, paths.read_jsonl(path, limit=LOG_ROWS)))):
            return
        with paths.take_jsonl(path, limit=LOG_ROWS) as rows:
            paths.append_jsonl(path, *(r for r in rows if not old(r)))


def prune(now: float) -> None:
    _drop(paths.USAGE, "ts", now - USAGE_KEEP_S)
    _drop(paths.OUTCOMES, "at", now - OUTCOMES_KEEP_S)


def record_outcome(row: dict) -> None:
    # A long request is evidence by its opening; its Tell and its commit
    # hold every word.
    if isinstance(row.get("text"), str):
        row = {**row, "text": wording.clip(row["text"], OUTCOME_CHARS)}
    try:
        paths.append_jsonl(paths.OUTCOMES, row)
    except OSError:
        pass  # an outcome is evidence for learning, never worth failing the action it records


def outcomes(since: float = 0.0) -> list[dict]:
    with _LOCK:
        rows = paths.read_jsonl(paths.OUTCOMES)
    return [r for r in rows if float(r.get("at") or 0) >= since]
