#!/usr/bin/env python3
"""The files in the Bambu library, as brAIn is told of them.

A person asking how long a part takes to print, or what it weighs, hears what
that file's row on BRUH Bambu Studio's Files page says. `row` is the twin of
the page's `sliceState` (`bruh-bambu-studio/panel/app.js`) and reads the same
fields of the same rows (`/api/files`): change one, change both.

Standard library only: the MCP server cannot import the panel.
"""
from __future__ import annotations

# The most files one answer lists.
MOST = 60


def row(file: dict) -> dict:
    """One file: its path, whether it is sliced, its plates, its print time
    and weight, `estimate` where those two are not a finished slice's, and
    `sliced_path`, the slice already made from it (print that one again
    rather than slicing the source a second time)."""
    out = {k: file.get(k) for k in ("path", "sliced", "plates", "seconds", "grams")}
    if file.get("sliced_path"):
        out["sliced_path"] = file["sliced_path"]
    # A designed part is sliced for the printer and its trays each time it
    # prints, so it has figures of its own only once somebody sliced it by
    # hand; otherwise the app gives what this version's last print came to.
    if file.get("design") and not (out["seconds"] or out["grams"]):
        last = file.get("last_slice") or {}
        out.update(seconds=last.get("seconds"), grams=last.get("grams"))
    if (out["seconds"] or out["grams"]) and (
            file.get("design") or not (file.get("sliced") or file.get("sliced_path"))):
        out["estimate"] = True
    return out


def rows(files) -> list[dict]:
    """The library's list, newest first as the app gives it."""
    return [row(f) for f in (files or [])[:MOST] if isinstance(f, dict)]
