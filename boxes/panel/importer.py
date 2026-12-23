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
    "completed": ("completed", "done", "complete"),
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
CSV_COLUMNS = ("id", "text", "label", "color", "area", "person", "date", "start_date", "completed",
               "completed_date", "progress", "hours", "hours_spent", "cost", "cost_spent",
               "pinned", "notes", "steps", "repeat", "created_at")


def _yes(value) -> bool:
    return str(value).strip().lower() in ("true", "t", "yes", "y", "1", "x")


def _number(value, empty=0.0):
    try:
        number = float(str(value).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return empty
    return round(number, 2) if 0 <= number <= 10_000_000 else empty


# A spreadsheet's own dates: 1/7/2027, 7.1.2027, 1/7/27, with a time after.
_SLASHED = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?:[ ,T].*)?$")
DAY_COLUMNS = ("date", "start_date", "completed_date")


def _day_first(rows: list[dict]) -> bool:
    """Whether the file writes the day before the month. One date only makes
    sense one way (13/2/2027), and the whole file is read that way."""
    found = [m for row in rows for c in DAY_COLUMNS
             if (m := _SLASHED.match(str(row.get(c) or "").strip()))]
    return any(int(m[1]) > 12 for m in found) and not any(int(m[2]) > 12 for m in found)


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


def _rows(text: str) -> tuple[list[dict], list[dict]]:
    """The file's rows, and the labels it lists itself (only our export does)."""
    text = text.lstrip("\ufeff").strip()
    if not text:
        raise BoxError("That file is empty.")
    if text[0] in "[{":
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
        return [r for r in data if isinstance(r, dict)], labels
    try:
        return [dict(r) for r in csv.DictReader(io.StringIO(text))], []
    except csv.Error:
        raise BoxError("That CSV file could not be read.") from None


def read(text: str) -> dict:
    """A file as {boxes, labels, skipped}, ready for the store's import."""
    raw, listed = _rows(text)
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
    boxes, skipped, undated, seen = [], 0, 0, set()
    named = []
    for row in raw:
        got = {}
        for key, value in row.items():
            ours = KNOWN.get(str(key or "").strip().lower().replace(" ", "_"))
            if ours and got.get(ours) in (None, ""):
                got[ours] = value
        named.append(got)
    day_first = _day_first(named)
    for got in named:
        title = " ".join(str(got.get("text") or "").split())
        if not title:
            skipped += 1
            continue
        key = str(got.get("id") or "").strip()[:64]
        if not key or key in seen:
            key = str(uuid.uuid4())
        seen.add(key)
        name = str(got.get("label") or "")
        done = _yes(got.get("completed"))
        progress = 100 if done else min(int(_number(got.get("progress"))), 95)
        due = _day(got.get("date"), day_first)
        undated += bool(str(got.get("date") or "").strip()) and due is None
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
            "completed": done, "completed_date": _day(got.get("completed_date"), day_first) if done else None,
            "hours": _number(got.get("hours")), "cost": _number(got.get("cost")),
            "hours_spent": _number(got.get("hours_spent"), None),
            "cost_spent": _number(got.get("cost_spent"), None),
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
            "undated": undated}


def preview(parsed: dict, here: set[str]) -> dict:
    boxes = parsed["boxes"]
    return {"boxes": len(boxes), "open": sum(not b["completed"] for b in boxes),
            "done": sum(b["completed"] for b in boxes),
            "already": sum(b["id"] in here for b in boxes), "skipped": parsed["skipped"],
            "undated": parsed["undated"], "labels": [lb["name"] for lb in parsed["labels"]],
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
        # A spreadsheet runs a cell that starts like a formula.
        for key in ("text", "notes", "area", "person", "label"):
            if str(row[key])[:1] in ("=", "+", "-", "@"):
                row[key] = "'" + str(row[key])
        writer.writerow(row)
    return out.getvalue()
