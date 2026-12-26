"""brAIn's notes: what it has to say at length, kept where it can be read.

A phone notification is a line or two on a lock screen, gone once it is
swiped. The weekly report was about 150 words sent that way, and the
owner: "notifications in general aren't great for large communication."
So something long is a note, kept here and read in Insights › Notes, and
the phone is only told that one is there ("brAIn left a note: <title>"),
with a tap that opens it (#1902).

A note is a title, a body in markdown (drawn by the page's own markdown
renderer, which escapes everything first), when it was left (`at`) and,
where that was later, the day it was written (`written`). Newest written
first, capped so the file stays small, and a `seen` stamp so the pane can
say how many are new. It may ask one thing: the question's words
are kept with it, and `areas/notes` reads what became of it. Two writers: the weekly report, and `POST
/api/notes` (`brain note`), which is how a conversation leaves one; both
append to the same list, so a note is never replaced by a later one. Every change is one locked read-modify-write and an
atomic replace (`atomic_write`), so two writers never lose one another's
note. A file that is there but cannot be read is never written over: the
next note sets it aside, whole, and starts a new one.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import time
from pathlib import Path

import atomic_write

log = logging.getLogger("brain.notes")

NOTES_FILE = Path(os.environ.get("BRAIN_NOTES_FILE", "/data/notes.json"))
# A running list: years of weekly notes and the notes conversations leave
# (`brain note`), the oldest going first only past this many. A note is a
# few hundred words, so the file stays well under a megabyte in practice.
MAX_NOTES = 500
MAX_TITLE = 120
MAX_BODY = 20000
KINDS = ("weekly", "note")


def _load(path: Path) -> dict:
    """The file, or an empty one. No file yet is no notes yet; a file that
    is there but cannot be read or parsed is said with ``unreadable``, so
    a writer sets it aside (`_set_aside`) instead of writing over every
    earlier note with what little it holds."""
    import json  # noqa: PLC0415 — only here

    empty = {"notes": [], "seen": 0.0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except (OSError, ValueError) as exc:
        log.warning("the notes file cannot be read: %s", exc)
        return {**empty, "unreadable": True}
    if not isinstance(data, dict) or not isinstance(data.get("notes", []), list):
        log.warning("the notes file is not the shape brAIn writes")
        return {**empty, "unreadable": True}
    notes = [n for n in data.get("notes") or [] if isinstance(n, dict) and n.get("id")]
    seen = data.get("seen")
    return {"notes": notes, "seen": float(seen) if isinstance(seen, (int, float)) else 0.0}


def _set_aside(path: Path, now: float) -> None:
    """Move an unreadable notes file out of the way, kept whole beside it
    (`notes.json.unreadable-<ms>`), so the next write starts a new file
    rather than replacing it. Raises OSError when it cannot be moved: the
    caller then writes nothing."""
    aside = path.with_name(f"{path.name}.unreadable-{int(now * 1000)}")
    if os.path.lexists(aside):
        raise OSError(f"{aside.name} is already there")
    os.rename(path, aside)
    log.warning("set the unreadable notes file aside as %s", aside.name)


def _shape(note: dict) -> dict:
    out = {
        "id": str(note.get("id") or ""),
        "at": int(note.get("at") or 0),
        "title": str(note.get("title") or "")[:MAX_TITLE],
        "body": str(note.get("body") or "")[:MAX_BODY],
        "kind": note.get("kind") if note.get("kind") in KINDS else "note",
    }
    if note.get("question"):
        out["question"] = str(note["question"])
    if day(note.get("written")):
        out["written"] = note["written"]
    return out


def day(value) -> dt.date | None:
    """A ``YYYY-MM-DD`` as a date, or None."""
    try:
        return dt.datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


# Notes left within this of the one before were put in together, by a run
# working through a pile of older ones: nobody writes two in it.
TOGETHER_S = 120
PILE_DAYS = 300
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
           "oct", "nov", "dec")
# By name, as names are written: "may 12 times" and "Mark 3" are no dates.
_MONTH = (r"(?P<m>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?"
          r"|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?")
_TITLE_DAY = re.compile(
    r"(?<![\d-])(?P<iso>\d{4}-\d\d-\d\d)(?![\d-])"
    r"|\b(?:" + _MONTH + r"\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?\b(?!:)"
    r"|(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+" + _MONTH.replace("<m>", "<m2>")
    + r"(?=\W|$))(?:,?\s+(?P<y>\d{4})\b)?")


def _title_day(title: str, left: dt.date) -> dt.date | None:
    """The one day a title names, up to `PILE_DAYS` before the note was left."""
    found = list(_TITLE_DAY.finditer(title))
    if len(found) != 1:
        return None
    m = found[0]
    if m["iso"]:
        said = day(m["iso"])
    else:
        month = _MONTHS.index((m["m"] or m["m2"])[:3].lower()) + 1
        said = None
        for year in [int(m["y"])] if m["y"] else (left.year, left.year - 1):
            said = day(f"{year}-{month:02d}-{int(m['d'] or m['d2']):02d}")
            if said and said <= left:
                break
    return said if said and 0 <= (left - said).days <= PILE_DAYS else None


def _dated(notes: list[dict]) -> list[dict]:
    """``notes`` (in the order they were left), the ones put in together
    given the day each was written where their titles say it.

    A pile put in at once has one time for all of it, and that is when it was
    put in. Only a pile whose titles name two days or more is read so: the day
    in a lone title ("Boiler serviced Dec 19") is what the note is about."""
    piles: list[list[dict]] = []
    for note in notes:
        if piles and note["at"] - piles[-1][-1]["at"] <= TOGETHER_S:
            piles[-1].append(note)
        else:
            piles.append([note])
    for pile in piles:
        said = {n["id"]: _title_day(n["title"], dt.date.fromtimestamp(n["at"]))
                for n in pile if "written" not in n and n["kind"] == "note"}
        if len({d for d in said.values() if d}) > 1:
            for note in pile:
                if said.get(note["id"]):
                    note["written"] = said[note["id"]].isoformat()
    return notes


def listing(path: Path | None = None) -> dict:
    """Every note, the newest written first, and how many arrived since the
    pane was last opened. Of two written on one day the one left last leads."""
    data = _load(path or NOTES_FILE)
    notes = _dated(sorted((_shape(n) for n in data["notes"]), key=lambda n: n["at"]))
    notes = notes[::-1]
    notes.sort(key=lambda n: day(n.get("written")) or dt.date.fromtimestamp(n["at"]),
               reverse=True)
    unread = sum(1 for n in notes if n["at"] > data["seen"])
    return {"notes": notes, "unread": unread, "seen": int(data["seen"])}


def add(title: str, body: str, *, kind: str = "note", now: float | None = None,
        path: Path | None = None, question: str = "", written: str = "") -> dict | None:
    """Keep one note, ``written`` on that day when it was not today. None when there is nothing to keep (an empty body or
    title) or the file could not be written: the caller then says nothing
    on the phone, because a push about a note that is not there opens on
    nothing."""
    title = " ".join(str(title or "").split())[:MAX_TITLE]
    body = str(body or "").strip()[:MAX_BODY]
    if not title or not body:
        return None
    target = path or NOTES_FILE
    now = time.time() if now is None else float(now)
    note = _shape({"id": f"n{int(now * 1000)}", "at": now, "title": title, "body": body,
                   "kind": kind, "question": question,
                   "written": written if written != dt.date.fromtimestamp(now).isoformat() else ""})
    try:
        with atomic_write.locked(target):
            data = _load(target)
            if data.get("unreadable"):
                _set_aside(target, now)
            # Two left in one millisecond are two notes.
            taken = {n["id"] for n in data["notes"]}
            while note["id"] in taken:
                note["id"] = f"n{int(note['id'][1:]) + 1}"
            notes = [*data["notes"], note]
            notes.sort(key=lambda n: int(n.get("at") or 0))
            atomic_write.write_json(target, {"notes": notes[-MAX_NOTES:], "seen": data["seen"]})
    except OSError as exc:
        log.warning("could not keep the note %r: %s", title, exc)
        return None
    return note


def mark_seen(now: float | None = None, path: Path | None = None) -> None:
    """The pane was opened: every note so far is no longer new. A file that
    cannot be read is left as it is: there is nothing in it to mark."""
    target = path or NOTES_FILE
    try:
        with atomic_write.locked(target):
            data = _load(target)
            if data.get("unreadable"):
                return
            # The day a pile's notes were written is kept with them.
            notes = _dated(sorted((_shape(n) for n in data["notes"]),
                                  key=lambda n: n["at"]))
            atomic_write.write_json(target, {"notes": notes,
                                             "seen": time.time() if now is None else float(now)})
    except OSError as exc:
        log.warning("could not mark the notes read: %s", exc)
