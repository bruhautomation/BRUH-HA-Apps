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
append to the same list, so a new note never replaces an earlier one. A note
is corrected or removed only by its id (`replace`, `remove`), and the words
it had are kept in `earlier`, the newest MAX_EARLIER of them, for `restore`.
Every change is one locked read-modify-write and an atomic replace
(`atomic_write`), so two writers never lose one another's note. A file that is there but cannot be read is never written over: the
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
# What corrected and removed notes said before, for `restore`.
MAX_EARLIER = 100
MAX_TITLE = 120
MAX_BODY = 20000
KINDS = ("weekly", "note")


def _load(path: Path) -> dict:
    """The file, or an empty one. No file yet is no notes yet; a file that
    is there but cannot be read or parsed is said with ``unreadable``, so
    a writer sets it aside (`_set_aside`) instead of writing over every
    earlier note with what little it holds."""
    import json  # noqa: PLC0415 — only here

    empty = {"notes": [], "seen": 0.0, "dated": True, "earlier": []}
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
    return {"notes": notes, "seen": float(seen) if isinstance(seen, (int, float)) else 0.0,
            "dated": data.get("dated") is True,
            "earlier": [e for e in data.get("earlier") or [] if isinstance(e, dict)
                        and isinstance(e.get("note"), dict) and e["note"].get("id")]
            if isinstance(data.get("earlier"), list) else []}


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
    if isinstance(note.get("edited"), (int, float)):
        out["edited"] = int(note["edited"])
    return out


def day(value) -> dt.date | None:
    """A ``YYYY-MM-DD`` as a date, or None."""
    try:
        return dt.datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


# Notes left within this of the one before were put in together.
TOGETHER_S = 60
# How long before it was put in a note of a pile may have been written.
PILE_DAYS = 120
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
           "oct", "nov", "dec")
_MONTH = (r"(?P<m>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?"
          r"|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b")
_DAY_FORMS = tuple(re.compile(p) for p in (
    r"(?<![\d-])(?P<iso>\d{4}-\d\d-\d\d)(?![\d-])",
    r"\b" + _MONTH + r"\s+(?P<d>\d{1,2})(?P<y>)\b(?!\s*,?\s*\d)",
    r"\b" + _MONTH + r"\s+(?P<d>\d{1,2}),?\s+(?P<y>\d{4})\b",
    r"(?<!\d)(?P<d>\d{1,2})\s+" + _MONTH + r"(?P<y>)(?!\s*,?\s*\d)",
    r"(?<!\d)(?P<d>\d{1,2})\s+" + _MONTH + r",?\s+(?P<y>\d{4})\b"))


def _title_day(found: re.Match, left: dt.date) -> dt.date | None:
    """The day a title's date is, never one after the note was left."""
    parts = found.groupdict()
    if parts.get("iso"):
        said = [day(parts["iso"])]
    else:
        month = _MONTHS.index(parts["m"][:3].lower()) + 1
        years = [int(parts["y"])] if parts["y"] else [left.year, left.year - 1]
        said = [day(f"{y}-{month:02d}-{int(parts['d']):02d}") for y in years]
    return next((d for d in said if d and 0 <= (left - d).days <= PILE_DAYS), None)


def _pile_days(pile: list[dict]) -> list[dt.date] | None:
    """The day each note of a pile was written, where every title is a date in
    one form: the date leads them all ("Dec 14: the loft"), or is all that
    differs between them ("House check, Dec 14"). None for any other pile: a
    date in a title is usually what the note is about."""
    titles = [str(n.get("title") or "") for n in pile]
    for form in _DAY_FORMS:
        found = [list(form.finditer(t)) for t in titles]
        if any(len(f) != 1 for f in found):
            continue
        dates = [f[0] for f in found]
        rest = {(t[:m.start()], t[m.end():]) for t, m in zip(titles, dates)}
        said = [_title_day(m, dt.date.fromtimestamp(n["at"]))
                for m, n in zip(dates, pile)]
        if (len(rest) == 1 or all(m.start() == 0 for m in dates)) \
                and all(said) and len(set(said)) == len(said) > 1:
            return said
    return None


def _date_piles(data: dict) -> dict:
    """Give the notes kept before a note held the day it was written that day,
    once for the file (`dated`), where a pile of older ones was put in at one
    time (`_pile_days`). A note added since is never read for a date."""
    if data["dated"]:
        return data
    piles: list[list[dict]] = []
    for note in sorted((n for n in data["notes"] if n.get("kind") != "weekly"),
                       key=lambda n: n.get("at") or 0):
        note["at"] = int(note.get("at") or 0)
        if piles and note["at"] - piles[-1][-1]["at"] <= TOGETHER_S:
            piles[-1].append(note)
        else:
            piles.append([note])
    for pile in piles:
        for note, said in zip(pile, _pile_days(pile) or ()):
            note["written"] = said.isoformat()
    return {**data, "dated": True}


def date_older(path: Path | None = None) -> None:
    """`_date_piles`, at start-up. Never raises."""
    target = path or NOTES_FILE
    try:
        if not target.exists():
            return
        with atomic_write.locked(target):
            data = _load(target)
            if data.get("unreadable") or data["dated"]:
                return
            _write(target, _date_piles(data))
    except Exception as exc:  # noqa: BLE001 — a start never fails on this
        log.warning("could not date the older notes: %s", exc)


def _write(target: Path, data: dict) -> None:
    atomic_write.write_json(target, {k: data[k] for k in ("notes", "seen", "dated", "earlier")})


def unreadable(path: Path | None = None) -> bool:
    """The notes file is there and cannot be read, which is not no notes."""
    return bool(_load(path or NOTES_FILE).get("unreadable"))


def listing(path: Path | None = None) -> dict:
    """Every note, the newest written first, and how many arrived since the
    pane was last opened. Of two written on one day the one left last leads."""
    data = _load(path or NOTES_FILE)
    notes = sorted((_shape(n) for n in data["notes"]), key=lambda n: n["at"])[::-1]
    notes.sort(key=lambda n: day(n.get("written")) or dt.date.fromtimestamp(n["at"]),
               reverse=True)
    unread = sum(1 for n in notes if n["at"] > data["seen"])
    return {"notes": notes, "unread": unread, "seen": int(data["seen"])}


def add(title: str, body: str, *, kind: str = "note", now: float | None = None,
        path: Path | None = None, question: str = "", written: str = "") -> dict | None:
    """Keep one note, ``written`` on that day (YYYY-MM-DD) when it was not
    today. None when there is nothing to keep (an empty body or title) or the file could not be written: the caller then says nothing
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
            data = _date_piles(data)
            # Two left in one millisecond are two notes.
            taken = {n["id"] for n in data["notes"]}
            while note["id"] in taken:
                note["id"] = f"n{int(note['id'][1:]) + 1}"
            notes = [*data["notes"], note]
            notes.sort(key=lambda n: int(n.get("at") or 0))
            _write(target, {**data, "notes": notes[-MAX_NOTES:]})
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
            _write(target, {**_date_piles(data),
                            "seen": time.time() if now is None else float(now)})
    except OSError as exc:
        log.warning("could not mark the notes read: %s", exc)


def ever(path: Path | None = None) -> list[dict]:
    """Every note there is, and what corrected and removed ones said: for a
    writer that asks whether it has said something before. Removing a note
    is no reason to write it again."""
    data = _load(path or NOTES_FILE)
    return [_shape(n) for n in (*data["notes"], *(e["note"] for e in data["earlier"]))]


def _change(note_id: str, change, path: Path | None):
    """One locked change to the note with ``note_id``: ``change(data, note)``
    changes ``data`` and answers, and nothing is written for None. ``note``
    is None when no note has the id. Raises OSError when the file cannot be
    read or written, which is not the same as no such note."""
    target = path or NOTES_FILE
    with atomic_write.locked(target):
        data = _load(target)
        if data.get("unreadable"):
            raise OSError("the notes file cannot be read")
        data = _date_piles(data)
        note = next((n for n in data["notes"] if n["id"] == note_id), None)
        out = change(data, note)
        if out is not None:
            data["earlier"] = data["earlier"][-MAX_EARLIER:]
            _write(target, data)
        return out


def _earlier(note: dict, how: str, row: dict | None) -> dict:
    return {"note": _shape(note), "how": how, "at": int(time.time()),
            **({"row": row} if row else {})}


def replace(note_id: str, title: str, body: str, *, question: str = "",
            row: dict | None = None, path: Path | None = None) -> dict | None:
    """Give the note new words. Its id, kind, place and dates stay, so it is
    not new again; ``edited`` says when. None for no such note or nothing to
    keep. ``row`` is the open question taken back with the old words, for
    `restore` to hand back."""
    title = " ".join(str(title or "").split())[:MAX_TITLE]
    body = str(body or "").strip()[:MAX_BODY]
    if not title or not body:
        return None

    def change(data, note):
        if note is None:
            return None
        data["earlier"].append(_earlier(note, "replaced", row))
        new = _shape({**note, "title": title, "body": body, "question": question,
                      "edited": time.time()})
        data["notes"] = [new if n is note else n for n in data["notes"]]
        return new
    return _change(note_id, change, path)


def remove(note_id: str, *, row: dict | None = None,
           path: Path | None = None) -> dict | None:
    """Take the note off the list and answer it, or None for no such note."""
    def change(data, note):
        if note is None:
            return None
        data["earlier"].append(_earlier(note, "removed", row))
        data["notes"] = [n for n in data["notes"] if n is not note]
        return _shape(note)
    return _change(note_id, change, path)


def restore(note_id: str, *, removed: bool = False, row: dict | None = None,
            path: Path | None = None) -> dict | None:
    """Undo the last change to a note: ``{note, row}`` as it was before, or
    None when nothing earlier is kept. The words it had until now are kept in
    turn, so a second restore takes the first back. ``removed`` puts back
    only a note that is not on the list."""
    def change(data, note):
        last = next((e for e in reversed(data["earlier"])
                     if e["note"]["id"] == note_id), None)
        if last is None or (removed and note is not None):
            return None
        data["earlier"] = [e for e in data["earlier"] if e is not last]
        back = _shape(last["note"])
        if note is not None:
            data["earlier"].append(_earlier(note, "replaced", row))
        data["notes"] = sorted([*(n for n in data["notes"] if n is not note), back],
                               key=lambda n: int(n.get("at") or 0))
        return {"note": back, "row": last.get("row")}
    return _change(note_id, change, path)
