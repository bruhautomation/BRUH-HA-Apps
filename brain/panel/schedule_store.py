"""When brAIn last spoke, across a restart.

Both scheduled messages — the morning brief and the weekly report — are
guarded by a "once a day" / "once a week" stamp, and both kept that stamp
in memory only. So a restart set it back to zero, and the next time the
window came round the message went out again: a second brief on the same
morning, or a second weekly report about the same week. Restarting the
add-on is the first thing anybody does after changing an option, which
makes that the ordinary case rather than the unlucky one.

It is deliberately not a store with a schema: stamps by name, a few texts,
one record for each scheduled message (`last_message`), and every failure
reading as "never sent" — which is the safe direction: a lost stamp costs
one duplicate message, and a stamp that could not be *written* must not stop
the message it was recording.
"""
from __future__ import annotations

import json
import logging
import os
import threading

log = logging.getLogger("brain.schedule")

# One key is changed by reading and writing them all.
_LOCK = threading.Lock()

STORE = os.environ.get("BRAIN_SCHEDULE_FILE", "/data/schedule.json")


def load(path: str | None = None) -> dict:
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get(key: str, path: str | None = None) -> float:
    """The stamp, or 0.0 — which every caller already reads as "never"."""
    value = load(path).get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _put(key: str, value, path: str | None) -> None:
    """Write one key. Never raises: what it records has already happened."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    with _LOCK:
        data = load(target)
        data[str(key)] = value
        try:
            atomic_write.write_store(target, data)
        except OSError as exc:
            log.warning("could not record %s: %s", key, exc)


def set(key: str, when: float, path: str | None = None) -> None:  # noqa: A001
    """Record a stamp."""
    _put(key, float(when), path)


# What a message said is kept here for the stamp's own reason: it goes to a
# phone and is gone, and a restart is the ordinary case. Capped because this
# file is a few stamps and paragraphs, not an archive: only the last one is
# ever asked for.
TEXT_MAX = 4000


def get_text(key: str, path: str | None = None) -> str:
    """The last message under this key, or "" — which reads as never."""
    value = load(path).get(key)
    return value if isinstance(value, str) else ""


def set_text(key: str, text: str, path: str | None = None) -> None:
    """Record a message."""
    _put(key, str(text or "")[:TEXT_MAX], path)


def get_record(key: str, path: str | None = None) -> dict:
    """What `set_record` kept under this key, or {} — never written."""
    value = load(path).get(key)
    return value if isinstance(value, dict) else {}


def set_record(key: str, record: dict, path: str | None = None) -> None:
    """Record several things that belong together, in one write."""
    _put(key, dict(record), path)


__all__ = ["STORE", "TEXT_MAX", "get", "get_record", "get_text", "load", "set",
           "set_record", "set_text"]
