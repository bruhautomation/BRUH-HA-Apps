"""brAIn's notes: what it has to say at length, kept where it can be read.

A phone notification is a line or two on a lock screen, gone once it is
swiped. The weekly report was about 150 words sent that way, and the
owner: "notifications in general aren't great for large communication."
So something long is a note, kept here and read in Insights › Notes, and
the phone is only told that one is there ("brAIn left a note: <title>"),
with a tap that opens it (#1902).

A note is a title, a body in markdown (drawn by the page's own markdown
renderer, which escapes everything first) and when it was left. Newest
first, capped so the file stays small, and a `seen` stamp so the pane can
say how many are new. Every change is one locked read-modify-write and an
atomic replace (`atomic_write`), so two writers never lose one another's
note.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import atomic_write

log = logging.getLogger("brain.notes")

NOTES_FILE = Path(os.environ.get("BRAIN_NOTES_FILE", "/data/notes.json"))
# More than a year of weekly notes; the oldest go first.
MAX_NOTES = 80
MAX_TITLE = 120
MAX_BODY = 20000
KINDS = ("weekly", "note")


def _load(path: Path) -> dict:
    """The file, or an empty one: unreadable reads as no notes yet."""
    import json  # noqa: PLC0415 — only here

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"notes": [], "seen": 0}
    if not isinstance(data, dict):
        return {"notes": [], "seen": 0}
    notes = [n for n in data.get("notes") or [] if isinstance(n, dict) and n.get("id")]
    seen = data.get("seen")
    return {"notes": notes, "seen": float(seen) if isinstance(seen, (int, float)) else 0.0}


def _shape(note: dict) -> dict:
    return {
        "id": str(note.get("id") or ""),
        "at": int(note.get("at") or 0),
        "title": str(note.get("title") or "")[:MAX_TITLE],
        "body": str(note.get("body") or "")[:MAX_BODY],
        "kind": note.get("kind") if note.get("kind") in KINDS else "note",
    }


def listing(path: Path | None = None) -> dict:
    """Every note, newest first, and how many arrived since the pane was
    last opened."""
    data = _load(path or NOTES_FILE)
    notes = sorted((_shape(n) for n in data["notes"]), key=lambda n: n["at"], reverse=True)
    unread = sum(1 for n in notes if n["at"] > data["seen"])
    return {"notes": notes, "unread": unread, "seen": int(data["seen"])}


def add(title: str, body: str, *, kind: str = "note", now: float | None = None,
        path: Path | None = None) -> dict | None:
    """Keep one note. None when there is nothing to keep (an empty body or
    title) or the file could not be written: the caller then says nothing
    on the phone, because a push about a note that is not there opens on
    nothing."""
    title = " ".join(str(title or "").split())[:MAX_TITLE]
    body = str(body or "").strip()[:MAX_BODY]
    if not title or not body:
        return None
    target = path or NOTES_FILE
    now = time.time() if now is None else float(now)
    note = _shape({"id": f"n{int(now * 1000)}", "at": now, "title": title, "body": body, "kind": kind})
    try:
        with atomic_write.locked(target):
            data = _load(target)
            notes = [n for n in data["notes"] if n.get("id") != note["id"]] + [note]
            notes.sort(key=lambda n: int(n.get("at") or 0))
            atomic_write.write_json(target, {"notes": notes[-MAX_NOTES:], "seen": data["seen"]})
    except OSError as exc:
        log.warning("could not keep the note %r: %s", title, exc)
        return None
    return note


def mark_seen(now: float | None = None, path: Path | None = None) -> None:
    """The pane was opened: every note so far is no longer new."""
    target = path or NOTES_FILE
    try:
        with atomic_write.locked(target):
            data = _load(target)
            atomic_write.write_json(target, {"notes": data["notes"],
                                             "seen": time.time() if now is None else float(now)})
    except OSError as exc:
        log.warning("could not mark the notes read: %s", exc)
