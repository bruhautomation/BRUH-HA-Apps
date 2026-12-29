"""The last print of each file in the library, and how it ended.

`/data/printed.json` is {file: {at, printer, job, version, began, result,
ended}}: a library path, or `designs/<id>` for a designed part, which is one
row on Files whatever its version. A slice made here is counted for the file
it was made from.

A printer names its job and says it finished or failed, and never which start
that was: until a new print takes over, it still says "finished" for the one
before, which may have the same name. So an ending counts only once the job
was seen running, or when the printer named another job as this one was sent.
A start nothing was seen of is not a print, and the row keeps the one before.
"""
from __future__ import annotations

import logging
import re
import threading
import time

import bambu_atomic
import library
import store
from bambu import protocol

log = logging.getLogger("bruh_bambu.printed")

_LOCK = threading.Lock()
# A printer can name the new job a moment before it stops saying "finished" for
# the last one, so an ending nobody saw a beginning of waits this long.
UNSEEN_S = 300
ENDED = {"finish": "finished", "failed": "failed"}


def _read() -> dict:
    data = bambu_atomic.read_json(store.DATA / "printed.json", {})
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _write(rows: dict) -> None:
    try:
        bambu_atomic.write_json(store.DATA / "printed.json", rows)
    except OSError as exc:
        log.warning("Could not keep what was printed: %s", exc)


def _job(name) -> str:
    """A print's name as the printer says it: its file's, without the ending."""
    return re.sub(r"(\.gcode)?\.3mf$", "", str(name or ""), flags=re.I)


def _key(source: str) -> tuple[str, int | None]:
    """The row on Files a library path belongs to, and a part's version."""
    if source.startswith(f"{library.SLICED}/"):
        source = library.source_of(source) or source
    part = re.match(rf"{library.DESIGNS}/([^/]+)/v(\d+)/", source)
    return (f"{library.DESIGNS}/{part[1]}", int(part[2])) if part else (source, None)


def _settle(rows: dict, key: str) -> None:
    """Another print follows on that printer: how this one ended is not known,
    and one nothing was seen of gives its place back."""
    row = rows[key]
    if row.get("began"):
        row["result"] = "unknown"
    elif row.get("before"):
        rows[key] = row["before"]
    else:
        rows.pop(key)


def started(pid: str, source: str, name: str, showed) -> None:
    """A print of `source` was sent to a printer as `name`; `showed` is the
    job the printer named before that."""
    key, version = _key(source)
    with _LOCK:
        rows = {k: v for k, v in _read().items() if (library.ROOT / k).exists()}
        for other in [k for k, v in rows.items() if v.get("printer") == pid and not v.get("result")]:
            _settle(rows, other)
        before = rows.get(key)
        if before:
            before = {k: v for k, v in before.items() if k != "before"} if before.get("began") \
                else before.get("before")
        rows[key] = {"at": time.time(), "printer": pid, "job": _job(name), "version": version,
                     "began": False, "other": _job(showed) != _job(name), "result": None,
                     "ended": None, "before": before}
        _write(rows)


def follow(pid: str, summary: dict) -> None:
    """On the panel's timer: what the printer says of the print it was sent."""
    state, name = summary.get("state"), _job(summary.get("file"))
    if not summary.get("online") or not name:
        return
    with _LOCK:
        rows = _read()
        key = next((k for k, v in rows.items() if v.get("printer") == pid and not v.get("result")), None)
        if key is None:
            return
        row, same = rows[key], name == rows[key].get("job")
        if state in protocol.ACTIVE_STATES:
            if same and not row["began"]:
                row["began"] = True
            elif not same and row["began"]:
                _settle(rows, key)
            else:
                return
        elif state in ENDED and same and (
                row["began"] or row.get("other") and time.time() - row["at"] > UNSEEN_S):
            row.update(began=True, result=ENDED[state], ended=summary.get("ended_at"))
        else:
            return
        _write(rows)


def annotate(rows: list[dict], summaries: dict[str, dict]) -> None:
    """Put each file's last print on its row: `printed` is {at, version,
    result}, the result finished, failed, running, or None when not known."""
    kept = _read()
    for row in rows:
        last = kept.get(f"{library.DESIGNS}/{row['design']}" if row.get("design") else row["path"])
        if last and not last.get("began"):
            last = last.get("before")
        # A part's own list goes back further than this file does.
        start = row.pop("last_start", None)
        if not last and start and start.get("at"):
            last = {**start, "result": None}
        if not last:
            continue
        result = last.get("result")
        now = summaries.get(last.get("printer")) or {}
        if not result and now.get("printing") and _job(now.get("file")) == last.get("job"):
            result = "running"
        row["printed"] = {"at": last.get("ended") or last["at"], "version": last.get("version"),
                          "result": None if result == "unknown" else result}
