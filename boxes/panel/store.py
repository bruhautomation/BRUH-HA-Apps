"""The boxes: one SQLite file, and every rule about what a change means.

Everything that changes a box goes through `Store.act`: the page, the
`boxes` integration (so the to-do list, automations and Assist) and brAIn.
So "finished" means the same thing whoever says it, and every change is one
entry in the journal that Undo can take back.

The database keeps the ordinary rollback journal rather than WAL, so the one
file is the whole of it once a change is written.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import uuid

import dates

SCHEMA_VERSION = 1
JOURNAL_KEEP = 200
MAX_TEXT = 500
MAX_NOTES = 10_000
MAX_STEPS = 100
MAX_LABELS = 40
MAX_GET = 500
COLORS = ("blue", "green", "purple", "amber", "rose", "lime",
          "teal", "orange", "pink", "gray")
STARTER_LABELS = (("Home", "blue"), ("Yard", "green"), ("Build", "amber"),
                  ("Buy", "lime"), ("Plan", "purple"), ("Other", "rose"))
STATUSES = ("open", "done", "active", "overdue", "all")

BOX_COLUMNS = ("id", "text", "notes", "label", "area", "date", "start_date",
               "completed_date", "completed", "hours", "cost", "hours_spent",
               "cost_spent", "progress", "pinned", "pin_order", "sort_order",
               "repeat", "steps", "person", "created_at", "updated_at")
LABEL_COLUMNS = ("id", "name", "color", "position")
TABLES = {"box": ("boxes", BOX_COLUMNS), "label": ("labels", LABEL_COLUMNS)}

SCHEMA = """
CREATE TABLE IF NOT EXISTS boxes (
  id TEXT PRIMARY KEY, text TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
  label TEXT, area TEXT NOT NULL DEFAULT '', date TEXT, start_date TEXT,
  completed_date TEXT, completed INTEGER NOT NULL DEFAULT 0,
  hours REAL NOT NULL DEFAULT 0, cost REAL NOT NULL DEFAULT 0,
  hours_spent REAL, cost_spent REAL,
  progress INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0,
  pin_order REAL NOT NULL DEFAULT 0, sort_order REAL NOT NULL DEFAULT 0,
  repeat TEXT, steps TEXT NOT NULL DEFAULT '[]',
  person TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS labels (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,
  position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, who TEXT NOT NULL,
  kind TEXT NOT NULL, box TEXT, what TEXT NOT NULL, changes TEXT NOT NULL,
  undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class BoxError(Exception):
    """A change that was refused; the message is the sentence a person reads."""


# -- reading what was sent ---------------------------------------------------

def _text(value, field: str, limit: int, required: bool = False) -> str:
    # Half an emoji cannot be stored.
    text = str(value if value is not None else "").encode("utf-8", "replace").decode().strip()
    if required and not text:
        raise BoxError(f"{field} cannot be empty.")
    if len(text) > limit:
        raise BoxError(f"{field} is longer than {limit} characters.")
    return text


def _number(value, field: str, empty=0.0):
    if value in (None, ""):
        return empty
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BoxError(f"{field} must be a number.") from None
    if not math.isfinite(number) or not 0 <= number <= 10_000_000:
        raise BoxError(f"{field} must be between 0 and 10 million.")
    return round(number, 2)


def _day(value, field: str) -> str | None:
    if value in (None, ""):
        return None
    day = dates.parse(value)
    if day is None:
        raise BoxError(f"{field} must be a date, YYYY-MM-DD.")
    return day.isoformat()


def _percent(value) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BoxError("Progress must be a number from 0 to 100.") from None
    if not math.isfinite(number) or not 0 <= number <= 100:
        raise BoxError("Progress must be a number from 0 to 100.")
    return round(number)


def _repeat(value, due: str | None) -> dict | None:
    if not value:
        return None
    if not isinstance(value, dict) or value.get("unit") not in dates.UNITS:
        raise BoxError("A repeat needs a unit: day, week, month or year.")
    try:
        every = int(value.get("every", 1))
    except (TypeError, ValueError):
        raise BoxError("A repeat's number must be a whole number.") from None
    if not 1 <= every <= 365:
        raise BoxError("A repeat's number must be from 1 to 365.")
    rule = {"every": every, "unit": value["unit"],
            "from": "done" if value.get("from") == "done" else "due"}
    if rule["unit"] in ("month", "year") and due:
        on = dates.parse(due)
        old = value.get("day")
        # Kept while the due date is only the short month's stand-in for it.
        rule["day"] = old if isinstance(old, int) and dates.month_end(on) and on.day < old <= 31 else on.day
    return rule


def _steps(value) -> list[dict]:
    if not value:
        return []
    if not isinstance(value, list):
        raise BoxError("Steps must be a list.")
    out = []
    for item in value[:MAX_STEPS + 1]:
        item = item if isinstance(item, dict) else {"text": item}
        text = _text(item.get("text"), "A step", 200)
        if text:
            out.append({"id": str(item.get("id") or uuid.uuid4().hex[:8])[:40],
                        "text": text, "done": bool(item.get("done"))})
    if len(out) > MAX_STEPS:
        raise BoxError(f"A box holds at most {MAX_STEPS} steps.")
    return out


def _steps_progress(steps: list[dict]) -> int:
    return round(100 * sum(s["done"] for s in steps) / len(steps)) if steps else 0


def quoted(text: str) -> str:
    text = " ".join(str(text).split())
    return f"“{text if len(text) <= 60 else text[:59] + '…'}”"


class Store:
    def __init__(self, path: str) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA synchronous=FULL")
        self._changes: list[dict] = []
        with self._lock:
            fresh = not self._db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='boxes'").fetchone()
            self._db.executescript(SCHEMA)
            found = int(self.meta("schema", SCHEMA_VERSION))
            if found > SCHEMA_VERSION:
                raise RuntimeError(
                    f"The database is from a newer Boxes (schema {found}). "
                    "Update the app, or restore the backup from before the downgrade.")
            # Added in 0.2.0. An older app still opens the file: it names its columns.
            if "person" not in {r[1] for r in self._db.execute("PRAGMA table_info(boxes)")}:
                self._db.execute("ALTER TABLE boxes ADD COLUMN person TEXT NOT NULL DEFAULT ''")
            self._set_meta("schema", SCHEMA_VERSION)
            if fresh:
                for index, (name, color) in enumerate(STARTER_LABELS):
                    self._write("label", {"id": name.lower(), "name": name,
                                          "color": color, "position": index})

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- rows ----------------------------------------------------------------

    def meta(self, key: str, default=None):
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def _set_meta(self, key: str, value) -> None:
        self._db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    @staticmethod
    def _box(row: sqlite3.Row) -> dict:
        box = dict(row)
        box["completed"], box["pinned"] = bool(box["completed"]), bool(box["pinned"])
        box["repeat"] = json.loads(box["repeat"]) if box["repeat"] else None
        box["steps"] = json.loads(box["steps"] or "[]")
        return box

    def _row(self, kind: str, key: str) -> dict | None:
        table, _ = TABLES[kind]
        row = self._db.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        return self._box(row) if kind == "box" else dict(row)

    def boxes(self) -> list[dict]:
        with self._lock:
            return [self._box(r) for r in self._db.execute(
                "SELECT * FROM boxes ORDER BY completed, date IS NULL, date, sort_order, created_at")]

    def labels(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT * FROM labels ORDER BY position, name")]

    def _write(self, kind: str, row: dict | None, key: str | None = None) -> None:
        table, columns = TABLES[kind]
        if row is None:
            self._db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
            return
        values = dict(row)
        if kind == "box":
            values.setdefault("person", "")  # a journal entry from before 0.2.0
            values["repeat"] = json.dumps(values["repeat"]) if values["repeat"] else None
            values["steps"] = json.dumps(values["steps"])
        self._db.execute(
            f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) "
            f"VALUES ({','.join('?' * len(columns))})", [values[c] for c in columns])

    def _put(self, kind: str, row: dict | None, key: str | None = None) -> None:
        """Write (or with None, delete) one row and remember what was there."""
        key = row["id"] if row else key
        before = self._row(kind, key)
        if kind == "box" and row is not None:
            if before is not None and {**before, "updated_at": ""} == {**row, "updated_at": ""}:
                return
            row = {**row, "updated_at": dates.now().isoformat(timespec="seconds")}
        elif before == row:
            return
        self._write(kind, row, key)
        self._changes.append({"kind": kind, "id": key, "before": before, "after": row})

    # -- one change ------------------------------------------------------------

    def act(self, action: str, data: dict | None = None, who: str = "You") -> dict:
        """Do one thing, or raise BoxError having changed nothing."""
        handler = getattr(self, f"_do_{action}", None) if action in ACTIONS else None
        if handler is None:
            raise BoxError(f"Boxes does not know how to “{str(action)[:40]}”.")
        data = data if isinstance(data, dict) else {}
        with self._lock:
            self._changes = []
            self._db.execute("BEGIN IMMEDIATE")
            try:
                result = handler(data)
                if self._changes:
                    # A change after an Undo ends what Redo could bring back.
                    self._db.execute("DELETE FROM journal WHERE undone=1")
                    entry = self._db.execute(
                        "INSERT INTO journal (at, who, kind, box, what, changes) VALUES (?,?,?,?,?,?)",
                        (dates.now().isoformat(timespec="seconds"), who[:60],
                         result.pop("_kind", action), (result.get("box") or {}).get("id"),
                         result["message"], json.dumps(self._changes)))
                    result["entry"] = entry.lastrowid
                    self._db.execute(
                        "DELETE FROM journal WHERE id <= (SELECT MAX(id) FROM journal) - ?",
                        (JOURNAL_KEEP,))
                    self._set_meta("rev", self.rev() + 1)
                result.pop("_kind", None)
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            finally:
                self._changes = []
        return {"ok": True, **result}

    def rev(self) -> int:
        with self._lock:
            return int(self.meta("rev", 0))

    def _replay(self, undone: int, entry=None) -> dict:
        """Undo (undone=0: the newest change standing) or redo (undone=1: the
        oldest change taken back). `entry` is the change the caller means, so
        a toast's Undo never takes back what somebody else did meanwhile."""
        row = self._db.execute(
            "SELECT * FROM journal WHERE undone=? ORDER BY id " + ("ASC" if undone else "DESC")
            + " LIMIT 1", (undone,)).fetchone()
        if row is None:
            raise BoxError("There is nothing to redo." if undone else "There is nothing to undo.")
        if entry is not None and entry != row["id"]:
            raise BoxError("Something else changed since. Look in History to undo it.")
        changes = json.loads(row["changes"])
        for change in (changes if undone else reversed(changes)):
            self._write(change["kind"], change["after" if undone else "before"], change["id"])
        self._db.execute("UPDATE journal SET undone=? WHERE id=?", (1 - undone, row["id"]))
        self._set_meta("rev", self.rev() + 1)
        return {"message": f"{'Redone' if undone else 'Undone'}: {row['what']}"}

    def _do_undo(self, data: dict) -> dict:
        return self._replay(0, data.get("entry"))

    def _do_redo(self, _data: dict) -> dict:
        return self._replay(1)

    # -- finding -----------------------------------------------------------------

    def _find(self, data: dict) -> dict:
        """The box a caller means: its id, its words, or part of them."""
        ref = str(data.get("box") or data.get("id") or "").strip()
        if not ref:
            raise BoxError("Say which box.")
        box = self._row("box", ref)
        if box:
            return box
        want, boxes = " ".join(ref.lower().split()), self.boxes()
        named = [(b, " ".join(b["text"].lower().split())) for b in boxes]
        for match in ([b for b, t in named if t == want], [b for b, t in named if want in t]):
            standing = [b for b in match if not b["completed"]] or match
            if len(standing) == 1:
                return standing[0]
            if standing:
                some = ", ".join(quoted(b["text"]) for b in standing[:5])
                raise BoxError(f"{len(standing)} boxes match {quoted(ref)}: {some}. "
                               "Give more of its name, or its id.")
        raise BoxError(f"No box matches {quoted(ref)}.")

    def _label(self, value) -> str | None:
        """A label's id from its id or its name; "" or None is no label."""
        ref = str(value or "").strip()
        if not ref or ref.lower() in ("none", "no label"):
            return None
        for label in self.labels():
            if ref == label["id"] or ref.lower() == label["name"].lower():
                return label["id"]
        names = ", ".join(lb["name"] for lb in self.labels()) or "none yet"
        raise BoxError(f"There is no label {quoted(ref)}. The labels are: {names}.")

    def _last_in(self, day: str | None) -> float:
        row = self._db.execute(
            "SELECT MAX(sort_order) FROM boxes WHERE date IS ?", (day,)).fetchone()
        return (row[0] or 0) + 1

    def _last_pin(self) -> float:
        row = self._db.execute("SELECT MAX(pin_order) FROM boxes WHERE pinned=1").fetchone()
        return (row[0] or 0) + 1

    # -- what a change means -------------------------------------------------------

    def _blank(self) -> dict:
        now = dates.now().isoformat(timespec="seconds")
        return {"id": str(uuid.uuid4()), "text": "", "notes": "", "label": None, "area": "",
                "date": None, "start_date": None, "completed_date": None, "completed": False,
                "hours": 0.0, "cost": 0.0, "hours_spent": None, "cost_spent": None,
                "progress": 0, "pinned": False, "pin_order": 0.0, "sort_order": 0.0,
                "repeat": None, "steps": [], "person": "", "created_at": now, "updated_at": now}

    def _set_progress(self, box: dict, progress: int) -> dict | None:
        """Move a box to a progress. Started (above 0) is Active; 100 is
        finished; back below 100 is open again. Returns the next box of a
        repeating one that this finished."""
        today = dates.today().isoformat()
        if progress > 0 and not box["start_date"]:
            box["start_date"] = today
        if progress >= 100:
            box["progress"], box["pinned"] = 100, False
            if box["completed"]:
                return None
            box["completed"] = True
            box["completed_date"] = today
            return self._next(box)
        box["progress"] = progress
        box["completed"], box["completed_date"] = False, None
        if progress > 0 and not box["pinned"]:
            box["pinned"], box["pin_order"] = True, self._last_pin()
        return None

    def _next(self, box: dict) -> dict | None:
        """The next one of a repeating box. The repeat moves on to it, so
        reopening and finishing the old one again does not make a second."""
        rule = box["repeat"]
        if not rule:
            return None
        done = dates.today()
        try:
            due = dates.next_due(dates.parse(box["date"]), rule, done)
        except (OverflowError, ValueError):  # past the year 9999
            return None
        if rule["unit"] in ("month", "year") and rule["from"] == "done":
            rule = {**rule, "day": due.day}
        elif rule["unit"] in ("month", "year") and not box["date"]:
            rule = {**rule, "day": done.day}
        following = {**self._blank(), **{k: box[k] for k in
                     ("text", "notes", "label", "area", "person", "hours", "cost")},
                     "date": due.isoformat(), "repeat": rule,
                     "sort_order": self._last_in(due.isoformat()),
                     "steps": [{**s, "done": False} for s in box["steps"]]}
        box["repeat"] = None
        return following

    def _save(self, box: dict, following: dict | None) -> str:
        self._put("box", box)
        if following is None:
            return ""
        self._put("box", following)
        return f" The next one is due {dates.say(following['date'])}."

    def _fields(self, box: dict, data: dict) -> None:
        if "text" in data:
            box["text"] = _text(data["text"], "The box's name", MAX_TEXT, required=True)
        if "notes" in data:
            box["notes"] = _text(data["notes"], "Notes", MAX_NOTES)
        if "label" in data:
            box["label"] = self._label(data["label"])
        if "area" in data:
            box["area"] = _text(data["area"], "Where", 80)
        if "person" in data:
            box["person"] = _text(data["person"], "Who", 60)
        if "date" in data:
            day = _day(data["date"], "Due")
            if day != box["date"]:
                box["sort_order"] = self._last_in(day)
            box["date"] = day
        for field, name in (("start_date", "Started"), ("completed_date", "Finished")):
            if field in data:
                box[field] = _day(data[field], name)
        for field, name in (("hours", "Hours"), ("cost", "Cost")):
            if field in data:
                box[field] = _number(data[field], name)
        for field, name in (("hours_spent", "Hours spent"), ("cost_spent", "Money spent")):
            if field in data:
                box[field] = _number(data[field], name, empty=None)
        if "repeat" in data:
            box["repeat"] = _repeat(data["repeat"], box["date"])
        elif box["repeat"] and "date" in data:
            box["repeat"] = _repeat(box["repeat"], box["date"])

    def _apply(self, box: dict, data: dict) -> dict | None:
        """Every field sent, then the progress they add up to."""
        self._fields(box, data)
        following = None
        ticked = None
        if "steps" in data:
            before = {s["id"]: s["done"] for s in box["steps"]}
            # A list of plain words (an automation, brAIn) keeps the ticks of
            # the steps it still names.
            named = {s["text"].lower(): s for s in box["steps"]}
            sent = data["steps"] if isinstance(data["steps"], list) else []
            box["steps"] = _steps([named.get(s.strip().lower(), s) if isinstance(s, str) else s
                                   for s in sent])
            if before != {s["id"]: s["done"] for s in box["steps"]} and box["steps"]:
                ticked = _steps_progress(box["steps"])
        if "progress" in data and _percent(data["progress"]) != box["progress"]:
            following = self._set_progress(box, _percent(data["progress"]))
        elif ticked is not None and ticked != box["progress"] and (ticked or before):
            # A finished box stays finished while its leftover steps are ticked
            # off. One cleared or added opens it again.
            if not box["completed"] or any(before.get(s["id"], True) and not s["done"] for s in box["steps"]):
                following = self._set_progress(box, ticked)
        if box["completed"] and data.get("completed_date"):
            box["completed_date"] = _day(data["completed_date"], "Finished")
        elif not box["completed"]:
            box["completed_date"] = None
        if "pinned" in data and not box["completed"] and bool(data["pinned"]) != box["pinned"]:
            box["pinned"] = bool(data["pinned"])
            if box["pinned"]:
                box["pin_order"] = self._last_pin()
        return following

    def _do_add(self, data: dict) -> dict:
        box = self._blank()
        if data.get("text") in (None, ""):
            raise BoxError("Give the box a name.")
        box["sort_order"] = self._last_in(None)
        following = self._apply(box, {k: v for k, v in data.items() if k in EDITABLE})
        more = self._save(box, following)
        return {"box": box, "message": f"Added {quoted(box['text'])}.{more}"}

    def _do_update(self, data: dict) -> dict:
        box = self._find(data)
        was_done = box["completed"]
        following = self._apply(box, {k: v for k, v in data.items() if k in EDITABLE})
        more = self._save(box, following)
        finished = box["completed"] and not was_done
        if not self._changes:
            return {"box": box, "message": f"{quoted(box['text'])} is unchanged."}
        return {"box": box, "_kind": "complete" if finished else "update",
                "message": f"{'Finished' if finished else 'Changed'} {quoted(box['text'])}.{more}"}

    def _do_progress(self, data: dict) -> dict:
        if data.get("progress") is None:
            raise BoxError("Say how far along it is, from 0 to 100.")
        progress = _percent(data["progress"])
        box = self._find(data)
        was_done = box["completed"]
        more = self._save(box, self._set_progress(box, progress))
        finished = box["completed"] and not was_done
        what = f"Finished {quoted(box['text'])}." if finished else \
            f"{quoted(box['text'])} is at {box['progress']}%."
        return {"box": box, "message": what + more, "_kind": "complete" if finished else "progress"}

    def _do_complete(self, data: dict) -> dict:
        box = self._find(data)
        if box["completed"]:
            return {"box": box, "message": f"{quoted(box['text'])} is already finished."}
        more = self._save(box, self._set_progress(box, 100))
        return {"box": box, "message": f"Finished {quoted(box['text'])}.{more}"}

    def _do_reopen(self, data: dict) -> dict:
        box = self._find(data)
        if not box["completed"]:
            return {"box": box, "message": f"{quoted(box['text'])} is already open."}
        # Its steps say how far it had got; one with none starts again.
        self._set_progress(box, min(_steps_progress(box["steps"]), 95))
        self._save(box, None)
        return {"box": box, "message": f"Reopened {quoted(box['text'])}."}

    def _do_step(self, data: dict) -> dict:
        box = self._find(data)
        ref = str(data.get("step") or "").strip()
        step = next((s for s in box["steps"]
                     if s["id"] == ref or s["text"].lower() == ref.lower()), None)
        if step is None:
            raise BoxError(f"{quoted(box['text'])} has no step {quoted(ref)}.")
        done = bool(data.get("done", True))
        steps = [{**s, "done": done} if s is step else s for s in box["steps"]]
        was_done = box["completed"]
        following = self._apply(box, {"steps": steps})
        more = self._save(box, following)
        finished = box["completed"] and not was_done
        word = "Ticked" if done else "Cleared"
        what = f"{word} {quoted(step['text'])} in {quoted(box['text'])}."
        if finished:
            what = f"That was the last step. Finished {quoted(box['text'])}."
        return {"box": box, "message": what + more, "_kind": "complete" if finished else "step"}

    def _do_pin(self, data: dict) -> dict:
        box = self._find(data)
        on = bool(data.get("pinned", True))
        if on and box["completed"]:
            raise BoxError("A finished box cannot be Active. Reopen it first.")
        if on != box["pinned"]:
            box["pinned"] = on
            if on:
                box["pin_order"] = self._last_pin()
            self._save(box, None)
        return {"box": box, "message": f"{quoted(box['text'])} is "
                f"{'now Active' if on else 'back in the list'}."}

    def _do_order_active(self, data: dict) -> dict:
        ids = [str(i) for i in data.get("ids") or []]
        if data.get("pin"):
            self._do_pin({"box": data["pin"]})
        active = {b["id"]: b for b in self.boxes() if b["pinned"] and not b["completed"]}
        # Any the caller did not name (hidden by a search) follow in their order.
        rest = sorted((b for i, b in active.items() if i not in ids),
                      key=lambda b: b["pin_order"])
        for index, box in enumerate([active[i] for i in dict.fromkeys(ids) if i in active] + rest):
            self._put("box", {**box, "pin_order": float(index)})
        return {"message": "Reordered the Active boxes."}

    def _do_move(self, data: dict) -> dict:
        """To a day (or to none) and a place in it: before or after another
        box, else last. The whole day is renumbered, so the place holds."""
        box = self._find(data)
        day = _day(data.get("date"), "Due")
        beside = str(data.get("before") or data.get("after") or "")
        siblings = [b for b in self.boxes() if b["date"] == day and b["id"] != box["id"]]
        siblings.sort(key=lambda b: (b["sort_order"], b["created_at"]))
        at = next((i for i, b in enumerate(siblings) if b["id"] == beside), None)
        if at is None:
            at = 0 if data.get("first") else len(siblings)
        elif not data.get("before"):
            at += 1
        moved = {**box, "date": day}
        if data.get("pinned") is False:
            moved["pinned"] = False
        if moved["repeat"]:
            moved["repeat"] = _repeat(moved["repeat"], day)
        siblings.insert(at, moved)
        for index, row in enumerate(siblings):
            self._put("box", {**row, "sort_order": float(index + 1)})
        when = f"to {dates.say(day)}"
        return {"box": self._row("box", box["id"]),
                "message": f"Moved {quoted(box['text'])}{'' if day == box['date'] else ' ' + when}."}

    def _do_delete(self, data: dict) -> dict:
        box = self._find(data)
        self._put("box", None, box["id"])
        return {"box": box, "message": f"Deleted {quoted(box['text'])}."}

    def _do_many(self, data: dict) -> dict:
        """One change to several boxes, and one entry to undo it."""
        ids = list(dict.fromkeys(str(i) for i in data.get("ids") or []))
        boxes = [b for b in (self._row("box", i) for i in ids) if b]
        if not boxes:
            raise BoxError("Choose at least one box.")
        many = f"{len(boxes)} box{'es' if len(boxes) != 1 else ''}"
        do = data.get("do")
        if do == "delete":
            for box in boxes:
                self._put("box", None, box["id"])
            return {"message": f"Deleted {many}."}
        if do == "complete":
            for box in boxes:
                if not box["completed"]:
                    self._save(box, self._set_progress(box, 100))
            return {"message": f"Finished {many}.", "_kind": "complete_many"}
        change = {k: v for k, v in (data.get("set") or {}).items() if k in MANY}
        if not change:
            raise BoxError("Choose what to change.")
        for box in boxes:
            self._save(box, self._apply(box, change))
        if set(change) == {"date"}:
            return {"message": f"Moved {many} to {dates.say(change['date'])}."
                    if change["date"] else f"Took the date off {many}."}
        return {"message": f"Changed {many}."}

    def _do_save_labels(self, data: dict) -> dict:
        """The whole list, in order. A label left out is deleted, and its
        boxes keep everything else."""
        rows = data.get("labels")
        if not isinstance(rows, list) or len(rows) > MAX_LABELS:
            raise BoxError(f"Send the list of labels, at most {MAX_LABELS}.")
        known = {lb["id"]: lb for lb in self.labels()}
        kept, names = [], set()
        for index, row in enumerate(rows):
            row = row if isinstance(row, dict) else {}
            name = _text(row.get("name"), "A label's name", 40, required=True)
            if name.lower() in names or name.lower() in ("none", "no label"):
                raise BoxError(f"There can be only one label {quoted(name)}."
                               if name.lower() in names else f"{quoted(name)} is not a label name.")
            names.add(name.lower())
            color = row.get("color")
            if color not in COLORS:
                raise BoxError(f"{quoted(name)} needs a color from: {', '.join(COLORS)}.")
            key = str(row.get("id") or "")
            kept.append({"id": key if key in known else uuid.uuid4().hex[:12],
                         "name": name, "color": color, "position": index})
        gone = set(known) - {lb["id"] for lb in kept}
        for box in self.boxes():
            if box["label"] in gone:
                self._put("box", {**box, "label": None})
        for key in gone:
            self._put("label", None, key)
        for label in kept:
            self._put("label", label)
        return {"labels": kept, "message": "Saved the labels."}

    def _do_import(self, data: dict) -> dict:
        """Rows importer.py has read. A box already here (the same id) is
        replaced, so importing one file twice changes nothing."""
        rows, labels = data["boxes"], data["labels"]
        here = {b["id"] for b in self.boxes()}
        if not here or data.get("replace"):
            # Starting over: the starter labels would sit beside the file's own.
            for key in here:
                self._put("box", None, key)
            for label in self.labels():
                if label["name"].lower() not in {lb["name"].lower() for lb in labels}:
                    self._put("label", None, label["id"])
            here = set()
        ids = {lb["name"].lower(): lb["id"] for lb in self.labels()}
        for label in labels:
            if label["name"].lower() in ids:
                continue
            key = uuid.uuid4().hex[:12]
            self._put("label", {"id": key, "name": label["name"], "color": label["color"],
                                "position": len(ids)})
            ids[label["name"].lower()] = key
        for row in rows:
            self._put("box", {**self._blank(), **row,
                              "label": ids.get((row["label"] or "").lower())})
        updated = sum(r["id"] in here for r in rows)
        return {"added": len(rows) - updated, "updated": updated,
                "message": f"Imported {len(rows)} box{'es' if len(rows) != 1 else ''}."}

    # -- reading -------------------------------------------------------------------

    def journal(self, limit: int = 40) -> list[dict]:
        with self._lock:
            return [{**dict(r), "undone": bool(r["undone"])} for r in self._db.execute(
                "SELECT id, at, who, kind, box, what, undone FROM journal "
                "ORDER BY id DESC LIMIT ?", (limit,))]

    def state(self) -> dict:
        with self._lock:
            history = self.journal()
            return {"rev": self.rev(), "today": dates.today().isoformat(), "colors": COLORS,
                    "labels": self.labels(), "boxes": self.boxes(), "history": history,
                    "can_undo": self._any_entry(0), "can_redo": self._any_entry(1)}

    def _any_entry(self, undone: int) -> bool:
        return self._db.execute("SELECT 1 FROM journal WHERE undone=? LIMIT 1", (undone,)).fetchone() is not None

    def _events(self, names: dict) -> list[dict]:
        """The boxes added and finished lately, newest first."""
        out = []
        for row in self._db.execute(
                "SELECT id, who, kind, box, changes FROM journal WHERE undone=0 AND "
                "kind IN ('add','complete','complete_many') ORDER BY id DESC LIMIT 20"):
            keys = [row["box"]]
            if row["kind"] == "complete_many":
                keys = [c["id"] for c in json.loads(row["changes"])
                        if c["before"] and c["after"] and c["after"]["completed"] and not c["before"]["completed"]]
            for key in keys:
                box = self._row("box", key or "")
                out.append({"id": row["id"], "kind": "add" if row["kind"] == "add" else "complete",
                            "who": row["who"], "box": self._public(box, names) if box else None})
        return out

    def _public(self, box: dict, names: dict) -> dict:
        """A box as Home Assistant and brAIn see it: the label by name, and
        nothing about how the page draws it."""
        today = dates.today().isoformat()
        out = {k: box[k] for k in ("id", "text", "date", "progress", "hours", "cost")}
        out["label"] = names.get(box["label"], ("", ""))[0]
        out["color"] = names.get(box["label"], ("", ""))[1]
        out["active"] = box["pinned"] and not box["completed"]
        out["done"] = box["completed"]
        out["overdue"] = not box["completed"] and bool(box["date"]) and box["date"] < today
        for key in ("notes", "area", "person", "completed_date", "hours_spent", "cost_spent", "repeat"):
            if box[key]:
                out[key] = box[key]
        if box["steps"]:
            out["steps"] = [{"text": s["text"], "done": s["done"]} for s in box["steps"]]
        return out

    def _do_get(self, data: dict) -> dict:
        status = str(data.get("status") or "open")
        if status not in STATUSES:
            raise BoxError(f"status is one of: {', '.join(STATUSES)}.")
        today = dates.today().isoformat()
        words = str(data.get("query") or "").lower().split()
        label = self._label(data["label"]) if data.get("label") else None
        area = str(data.get("area") or "").strip().lower()
        person = str(data.get("person") or "").strip().lower()
        after, before = _day(data.get("after"), "after"), _day(data.get("before"), "before")
        names = {lb["id"]: (lb["name"], lb["color"]) for lb in self.labels()}
        found = []
        for box in self.boxes():
            # A finished box is looked for by the day it was finished.
            day = done_day(box) if box["completed"] else box["date"]
            open_ = not box["completed"]
            if not {"open": open_, "done": not open_, "active": open_ and box["pinned"],
                    "overdue": open_ and bool(day) and day < today, "all": True}[status]:
                continue
            if label and box["label"] != label or area and box["area"].lower() != area:
                continue
            if person and box["person"].lower() != person:
                continue
            if (after or before) and not day:
                continue
            if after and day < after or before and day > before:
                continue
            hay = f"{box['text']} {box['notes']} {box['area']} {box['person']} {names.get(box['label'], ('',))[0]}".lower()
            if all(w in hay for w in words):
                found.append(box)
        if status == "done":
            found = newest_first(found)
        try:
            limit = max(1, min(int(data.get("limit") or 50), MAX_GET))
        except (TypeError, ValueError):
            raise BoxError("limit must be a whole number.") from None
        out = {"boxes": [self._public(b, names) for b in found[:limit]], "count": len(found),
               "hours": round(sum(b["hours"] for b in found), 2),
               "cost": round(sum(b["cost"] for b in found), 2),
               "message": f"{len(found)} box{'es' if len(found) != 1 else ''}."}
        if len(found) > limit:
            how = "a filter" if limit == MAX_GET else f"a higher limit (up to {MAX_GET}) or a filter"
            out.update(shown=limit, truncated=True,
                       message=f"Showing {limit} of {len(found)} boxes. Ask with {how} for the rest.")
        return out

    def summary(self) -> dict:
        """What the integration polls."""
        with self._lock:
            today = dates.today().isoformat()
            names = {lb["id"]: (lb["name"], lb["color"]) for lb in self.labels()}
            boxes = self.boxes()
            standing = [b for b in boxes if not b["completed"]]
            done = newest_first(b for b in boxes if b["completed"])
            active = sorted((b for b in standing if b["pinned"]), key=lambda b: b["pin_order"])
            month = [b for b in done if (done_day(b) or "")[:7] == today[:7]]
            last = self._db.execute("SELECT MAX(id) FROM journal").fetchone()[0] or 0
            return {
                "rev": self.rev(), "today": today, "labels": [n for n, _ in names.values()],
                "open": [self._public(b, names) for b in standing],
                "done": [self._public(b, names) for b in done[:20]],
                "done_this_month": [self._public(b, names) for b in month],
                "active": [self._public(b, names) for b in active],
                "counts": {
                    "open": len(standing), "active": len(active),
                    "overdue": sum(bool(b["date"]) and b["date"] < today for b in standing),
                    "due_today": sum(b["date"] == today for b in standing),
                    "done_this_month": len(month),
                    "hours_to_go": round(sum(b["hours"] * (100 - b["progress"]) / 100 for b in standing), 1),
                    "cost_to_go": round(sum(b["cost"] for b in standing), 2)},
                "last_event": last, "events": self._events(names)}


def done_day(box: dict) -> str | None:
    """The day a box was finished. Boxes from before that was recorded have
    only their date, which is when they were done or due."""
    return box["completed_date"] or box["date"]


def newest_first(boxes) -> list[dict]:
    return sorted(boxes, key=lambda b: (done_day(b) or "", b["updated_at"]), reverse=True)


EDITABLE = frozenset({"text", "notes", "label", "area", "date", "start_date", "completed_date",
                      "hours", "cost", "hours_spent", "cost_spent", "progress", "pinned",
                      "repeat", "steps", "person"})
# What may be set on several boxes at once.
MANY = frozenset({"date", "label", "area", "person", "pinned"})
# What `act` may be asked for: by the page, and by Home Assistant and brAIn.
HA_ACTIONS = frozenset({"add", "update", "progress", "complete", "reopen", "step", "pin",
                        "move", "delete", "undo", "get"})
ACTIONS = HA_ACTIONS | {"redo", "order_active", "save_labels", "import", "many"}
