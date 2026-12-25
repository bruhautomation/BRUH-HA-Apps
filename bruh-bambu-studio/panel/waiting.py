"""A print that was asked for while the last one was still on the plate.

A start from outside the app's own page (an automation, a chat, a voice
request) is not printed onto a part that is still there: it is kept here, the
caller is told so, and it starts once somebody says the plate is clear. One
per printer, so asking twice is one question. It is kept on disk, because an
answer can take hours and the app may be restarted meanwhile.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path

import bambu_atomic
import library
import store

log = logging.getLogger("bruh_bambu.waiting")

FILE = store.DATA / "waiting.json"
# How long a start waits for its answer, from when it was last asked for.
KEEP_S = 24 * 3600
NAME_MAX = 60


PRINT_FILE = re.compile(r"\.(gcode|3mf|stl|step|stp|obj|amf)$", re.I)


def called(name) -> str:
    """A print's name in a sentence: no folder, extension, time stamp or
    underscores. Only what ends as a print file has a folder: a slash in a
    name somebody gave ("1/2 inch lid") is part of the name (fileStem in
    names.js)."""
    text = str(name or "")
    if PRINT_FILE.search(text):
        text = os.path.basename(text)
    text = PRINT_FILE.sub("", library.slice_stem(text))
    text = " ".join(text.replace("_", " ").split())
    return text if len(text) <= NAME_MAX else text[:NAME_MAX - 1].rstrip() + "…"


def refusal(printer: str, row: dict, instead_of: str) -> str:
    """What the caller is told: why nothing printed, and how to go on."""
    return (f"{printer} still has {row['on_plate'] or 'the last print'} on its plate, so "
            f"{row['name']} is waiting and has not started. Once the plate is clear, start it "
            "again with plate_clear: true, or answer on the printer's card."
            + (f" It takes the place of {instead_of}, which was waiting." if instead_of else ""))


def sentence(row: dict, occupied: bool) -> str:
    """What a person reads beside the two answers."""
    if not occupied:
        return f"{row['name']} is waiting to print. Is the plate clear?"
    return f"{row['name']} is waiting to print: {row['on_plate'] or 'the last print'} is still on the plate."


def _plain(request: dict) -> dict:
    """As it is read back from the file, so the same start is known again."""
    return json.loads(json.dumps(request))


class Waiting:
    def __init__(self, path: Path | None = None):
        self.path = path or FILE
        self._lock = threading.Lock()
        rows = bambu_atomic.read_json(self.path, {})
        self.rows: dict[str, dict] = {pid: row for pid, row in rows.items()
                                      if isinstance(row, dict) and row.get("id")} \
            if isinstance(rows, dict) else {}

    def _save(self) -> None:
        try:
            bambu_atomic.write_json(self.path, self.rows)
        except OSError as exc:
            log.warning("Could not save the prints waiting for a clear plate: %s", exc)

    def keep(self, pid: str, kind: str, name: str, request: dict, on_plate: str) -> tuple[dict, str]:
        """Keep a start until it is answered: (what is kept, the name of the
        other start it took the place of, or "")."""
        now = time.time()
        row = {"id": uuid.uuid4().hex[:12], "at": now, "until": now + KEEP_S, "kind": kind,
               "name": name, "request": _plain(request), "on_plate": on_plate}
        with self._lock:
            old = self.rows.get(pid)
            same = old and (old["kind"], old["request"]) == (kind, row["request"])
            if same:
                row.update(id=old["id"], at=old["at"])
            self.rows[pid] = row
            self._save()
        return row, old["name"] if old and not same else ""

    def settle(self, pid: str, kind: str, request: dict) -> None:
        """This start goes ahead: the same one does not go on waiting beside it."""
        row = self.rows.get(pid)
        if row and (row["kind"], row["request"]) == (kind, _plain(request)):
            self.drop(pid, "it is starting", row["id"])

    def take(self, pid: str, wait_id: str = "") -> dict:
        """The start that is being answered, no longer waiting."""
        with self._lock:
            row = self.rows.get(pid)
            if row is None or (wait_id and wait_id != row["id"]):
                raise LookupError("That print is no longer waiting.")
            self.rows.pop(pid)
            self._save()
        return row

    def put_back(self, pid: str, row: dict) -> None:
        """One that could not start after all goes on waiting, unless another
        has taken its place meanwhile."""
        with self._lock:
            if pid not in self.rows:
                self.rows[pid] = row
                self._save()

    def drop(self, pid: str, why: str, wait_id: str = "") -> None:
        try:
            log.info("%s is no longer waiting to print: %s.", self.take(pid, wait_id)["name"], why)
        except LookupError:
            pass  # nothing was waiting

    def sweep(self, printing: set[str]) -> None:
        """Forget one whose printer prints something else by now, and one
        nobody answered."""
        for pid, row in list(self.rows.items()):
            if pid in printing:
                self.drop(pid, "another print has started", row["id"])
            elif time.time() > row["until"]:
                self.drop(pid, "nobody answered for a day", row["id"])

    def view(self, pid: str, occupied: bool) -> dict | None:
        """What the page, the card and the notification show, never the request itself."""
        row = self.rows.get(pid)
        if row is None:
            return None
        return {"id": row["id"], "at": row["at"], "name": row["name"],
                "sentence": sentence(row, occupied)}

    def for_part(self, part_id: str) -> tuple[str, dict] | None:
        """(printer id, what is kept) of a designed part's start that waits."""
        return next(((pid, row) for pid, row in list(self.rows.items())
                     if row["kind"] == "part" and row["request"].get("part") == part_id), None)
