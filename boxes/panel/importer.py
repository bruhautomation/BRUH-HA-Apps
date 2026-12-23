"""Boxes in and out as files.

Three things are read: this app's own export (JSON), a CSV or JSON export of
the `tasks` table the original Boxes web app kept in Supabase, and any CSV
whose first row names its columns with the words below.
"""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import date

import dates
from store import (BOX_COLUMNS, COLORS, MAX_NOTES, MAX_TEXT, BoxError, _repeat, _steps)

MAX_ROWS = 20_000
# Our name for a column, then every other name it is known by.
NAMES = {
    "text": ("text", "title", "name", "task", "box", "summary"),
    "notes": ("notes", "note", "description", "details"),
    "label": ("label", "label_name", "category", "project"),
    "color": ("color", "colour"),
    "person": ("person", "who", "assignee", "assigned_to", "owner"),
    "area": ("area", "where", "room", "location"),
    "date": ("date", "due", "due_date", "deadline"),
    "start_date": ("start_date", "started"),
    "completed_date": ("completed_date", "finished", "completed_at", "done_date"),
    "completed": ("completed", "done", "complete", "status"),
    "hours": ("hours", "time_required", "time"),
    "cost": ("cost", "price", "budget"),
    "hours_spent": ("hours_spent",), "cost_spent": ("cost_spent",),
    "progress": ("progress", "percent"),
    "pinned": ("pinned", "active"), "pin_order": ("pin_order",),
    "sort_order": ("sort_order", "position"),
    "repeat": ("repeat",), "steps": ("steps",), "created_at": ("created_at", "created"),
    "id": ("id", "uuid"),
}
KNOWN = {alias: ours for ours, aliases in reversed(NAMES.items()) for alias in aliases}
# A spreadsheet runs a cell that starts like a formula, so to_csv puts a ' in
# front of one and read takes it off again.
WORDS = ("text", "notes", "area", "person", "label")
CSV_COLUMNS = ("id", "text", "label", "color", "area", "person", "date", "start_date", "completed",
               "completed_date", "progress", "hours", "hours_spent", "cost", "cost_spent",
               "pinned", "notes", "steps", "repeat", "created_at")


def _yes(value) -> bool:
    return str(value).strip().lower() in ("true", "t", "yes", "y", "1", "x", "✓", "✔", "☑",
                                          "done", "complete", "completed", "finished")


AMOUNTS = ("hours", "cost", "hours_spent", "cost_spent")
# $1,200, 12,50 €, 1.234,56 EUR, 1'200, 3 h, 50%. Two numbers in a cell, or a
# unit that is not money or hours, are not an amount.
_AMOUNT = re.compile(r"(?:[A-Z]{0,3}[^\w\s.,()-]?|kr\.?|zł)\s*([.,]?\d[\d.,\s'’]*)"
                     r"(?:[A-Z]{3}|h|hrs?|hours?|kr\.?|zł|[^\w\s.,()-])?")


def _number(value, empty=0.0, comma=False):
    """An amount, or `empty`. `comma`: 1.200 in this file is 1200, not 1.2."""
    if isinstance(value, str):
        value = value.strip()
        found = _AMOUNT.fullmatch(value) if len(value) <= 40 else None
        digits = re.sub(r"[\s'’]", "", found[1]) if found else ""
        marks = re.findall(r"[.,]", digits)
        point = "," if comma else "."
        if len(set(marks)) > 1 or len(marks) == 1 and not re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", digits):
            point = marks[-1]
        elif len(marks) > 1:
            point = " "
        whole, _, rest = digits.partition(point)
        if not re.fullmatch(r"\d*|\d{1,3}(?:[.,]\d{3})+", whole):
            return empty
        value = f"{re.sub('[.,]', '', whole)}.{rest}"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return empty
    return round(number, 2) if 0 <= number <= 10_000_000 else empty


def _decimal_comma(rows: list[dict], semicolons: bool) -> bool:
    """Whether the file writes 12,50 for twelve and a half. A spreadsheet that
    does puts semicolons between its columns."""
    said = [str(row.get(c) or "") for row in rows for c in AMOUNTS]
    return (semicolons or any(re.search(r",\d\d?\D*$", t) for t in said)) \
        and not any(re.search(r"\.\d\d?\D*$", t) for t in said)


# A spreadsheet's own dates: 1/7/2027, 7.1.2027, 1/7/27, with a time after.
_SLASHED = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?:[ ,T].*)?$")
DAY_COLUMNS = ("date", "start_date", "completed_date", "completed")
# An id is written into the page and into Home Assistant's attributes.
_PLAIN_ID = re.compile(r"[\w.:-]{1,64}")


def _day_first(rows: list[dict], semicolons: bool) -> bool:
    """Whether the file writes the day before the month. One date only makes
    sense one way (13/2/2027), and the whole file is read that way. With no
    such date, dots (13.2.2027) and semicolons between the columns mean day first."""
    found = [m for row in rows for c in DAY_COLUMNS
             if (m := _SLASHED.match(str(row.get(c) or "").strip()))]
    return (semicolons or any(int(m[1]) > 12 or m.string[m.end(1)] == "." for m in found)) \
        and not any(int(m[2]) > 12 for m in found)


def _day(value, day_first: bool = False) -> str | None:
    day = dates.parse(value)
    if day is None and (m := _SLASHED.match(str(value or "").strip())):
        first, second, year = int(m[1]), int(m[2]), int(m[3])
        month, number = (second, first) if day_first else (first, second)
        try:
            day = date(year + 2000 if year < 100 else year, month, number)
        except ValueError:
            return None
    return day.isoformat() if day else None


def _parsed(value):
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value or None


def _ours(name) -> str | None:
    return KNOWN.get(str(name or "").strip().lower().replace(" ", "_"))


def _between(header: str) -> str:
    """What stands between the columns: whichever finds the most we know."""
    return max(",;\t", key=lambda d: sum(bool(_ours(n)) for n in next(csv.reader([header], delimiter=d), [])))


def _rows(text: str) -> tuple[list[dict], list[dict], str]:
    """The file's rows, the labels it lists itself (only our export does), and
    what a CSV puts between its columns."""
    text = text.lstrip("\ufeff").strip(" \r\n")
    if not text.strip():
        raise BoxError("That file is empty.")
    if text.lstrip()[0] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            raise BoxError("That JSON file could not be read.") from None
        labels = []
        if isinstance(data, dict):
            labels = [lb for lb in data.get("labels") or [] if isinstance(lb, dict)]
            data = data.get("boxes", data.get("tasks"))
        if not isinstance(data, list):
            raise BoxError("That JSON file holds no list of boxes.")
        return [r for r in data if isinstance(r, dict)], labels, ""
    try:
        between = _between(text.splitlines()[0])
        return [dict(r) for r in csv.DictReader(io.StringIO(text), delimiter=between)], [], between
    except csv.Error:
        raise BoxError("That CSV file could not be read.") from None


def read(text: str) -> dict:
    """A file as {boxes, labels, skipped}, ready for the store's import."""
    raw, listed, between = _rows(text)
    if len(raw) > MAX_ROWS:
        raise BoxError(f"That file has more than {MAX_ROWS} rows.")
    label_names = {str(lb.get("id")): str(lb.get("name") or "").strip() for lb in listed}
    labels: dict[str, dict] = {}

    def label(name: str, color: str) -> str:
        name = name.strip()[:40]
        if not name or name.lower() in ("none", "no label"):
            return ""
        if name.lower() not in labels:
            taken = {lb["color"] for lb in labels.values()}
            free = next((c for c in COLORS if c not in taken), COLORS[-1])
            labels[name.lower()] = {"name": name, "color": color if color in COLORS else free}
        return name

    for lb in listed:
        label(str(lb.get("name") or ""), str(lb.get("color") or ""))
    boxes, skipped, undated, unread, seen = [], 0, 0, 0, set()
    named = []
    for row in raw:
        got = {}
        for key, value in row.items():
            ours = _ours(key)
            if ours and got.get(ours) in (None, ""):
                got[ours] = value[1:] if between and ours in WORDS and re.match("'[=+@-]", value or "") else value
        named.append(got)
    day_first = _day_first(named, between == ";")
    comma = _decimal_comma(named, between == ";")
    for got in named:
        title = " ".join(str(got.get("text") or "").split())
        if not title:
            skipped += 1
            continue
        key = str(got.get("id") or "").strip()
        if key and not _PLAIN_ID.fullmatch(key):
            # The same one every time, so the file can still be read twice.
            key = str(uuid.uuid5(uuid.NAMESPACE_OID, key))
        if not key or key in seen:
            key = str(uuid.uuid4())
        seen.add(key)
        name = str(got.get("label") or "")
        said = str("" if got.get("completed") is None else got["completed"]).strip()
        ended = _day(got.get("completed_date"), day_first) or _day(said, day_first)
        progress = int(_number(got.get("progress")))
        done = _yes(said) or ended is not None or _yes(got.get("completed_date")) or progress >= 100
        done = done and said.lower() not in ("false", "f", "no", "n", "0")
        progress = 100 if done else min(progress, 95)
        due = _day(got.get("date"), day_first)
        undated += bool(str(got.get("date") or "").strip()) and due is None
        amount = {c: _number(got.get(c), None, comma) for c in AMOUNTS}
        unread += sum(n is None and bool(re.search(r"\w", str(got.get(c) or ""))) for c, n in amount.items())
        try:
            repeat, steps = _repeat(_parsed(got.get("repeat")), due), _steps(_parsed(got.get("steps")))
        except BoxError:
            repeat, steps = None, []
        box = {
            "id": key, "text": title[:MAX_TEXT], "notes": str(got.get("notes") or "")[:MAX_NOTES],
            "label": label(label_names.get(name, name), str(got.get("color") or "").lower()),
            "person": str(got.get("person") or "").strip()[:60],
            "area": str(got.get("area") or "").strip()[:80], "date": due,
            "start_date": _day(got.get("start_date"), day_first),
            "completed": done, "completed_date": ended if done else None,
            "hours": amount["hours"] or 0.0, "cost": amount["cost"] or 0.0,
            "hours_spent": amount["hours_spent"], "cost_spent": amount["cost_spent"],
            "progress": progress, "pinned": _yes(got.get("pinned")) and not done,
            "pin_order": _number(got.get("pin_order")),
            "sort_order": _number(got.get("sort_order"), None),
            "repeat": repeat, "steps": steps,
        }
        if got.get("created_at"):
            box["created_at"] = str(got["created_at"])[:40]
        boxes.append(box)
    if not boxes:
        raise BoxError("No boxes were found in that file. A CSV needs a first row that "
                       "names its columns, with one called text, title or name.")
    # A box never dragged had no place of its own: the original showed those by
    # label and then by name, after the ones that had one. Kept as a real place.
    days: dict[str | None, list[dict]] = {}
    for box in boxes:
        days.setdefault(box["date"], []).append(box)
    for group in days.values():
        group.sort(key=lambda b: (b["sort_order"] is None, b["sort_order"] or 0,
                                  b["label"].lower(), b["text"].lower()))
        for index, box in enumerate(group):
            box["sort_order"] = float(index + 1)
    return {"boxes": boxes, "labels": list(labels.values()), "skipped": skipped,
            "undated": undated, "unread": unread}


def preview(parsed: dict, here: set[str]) -> dict:
    boxes = parsed["boxes"]
    return {"boxes": len(boxes), "open": sum(not b["completed"] for b in boxes),
            "done": sum(b["completed"] for b in boxes),
            "already": sum(b["id"] in here for b in boxes), "skipped": parsed["skipped"],
            "undated": parsed["undated"], "unread": parsed["unread"],
            "labels": [lb["name"] for lb in parsed["labels"]],
            "sample": [b["text"] for b in boxes[:5]]}


def to_json(state: dict) -> str:
    return json.dumps({"app": "Boxes", "format": 1, "exported": dates.now().isoformat(timespec="seconds"),
                       "labels": state["labels"],
                       "boxes": [{c: b[c] for c in BOX_COLUMNS} for b in state["boxes"]]},
                      ensure_ascii=False, indent=1)


def to_csv(state: dict) -> str:
    labels = {lb["id"]: lb for lb in state["labels"]}
    out = io.StringIO()
    writer = csv.DictWriter(out, CSV_COLUMNS)
    writer.writeheader()
    for box in state["boxes"]:
        label = labels.get(box["label"], {})
        row = {**{c: box.get(c) for c in CSV_COLUMNS},
               "label": label.get("name", ""), "color": label.get("color", ""),
               "steps": json.dumps(box["steps"], ensure_ascii=False) if box["steps"] else "",
               "repeat": json.dumps(box["repeat"]) if box["repeat"] else ""}
        for key in WORDS:
            if str(row[key])[:1] in ("=", "+", "-", "@"):
                row[key] = "'" + str(row[key])
        writer.writerow(row)
    return out.getvalue()
