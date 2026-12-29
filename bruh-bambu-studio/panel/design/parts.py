"""Parts designed with brAIn: one folder each under /share/bambu/designs.

    designs/<id>/part.json          the conversation, versions, prints, state
    designs/<id>/v<n>/design.py     the script brAIn wrote for version n
    designs/<id>/v<n>/report.json   what the build found
    designs/<id>/v<n>/<name>.3mf    ... .stl, .step, bodies/<Body>.stl

On the share, so the STEP and 3MF are reachable over Samba and from Bambu
Studio's own Open dialog as well as from the Design tab. A version is never
edited after it is built: going back to one makes it current, and the next
change becomes a new version on top, so nothing is lost by trying an idea.
"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from pathlib import Path

import bambu_atomic
import library

DESIGNS = library.DESIGNS
MAX_MESSAGES = 200
ID = re.compile(r"^[a-z0-9-]{4,60}$")
_LOCK = threading.RLock()


def root() -> Path:
    return library.ROOT / DESIGNS


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30]
    return slug or "part"


def folder(part_id: str) -> Path:
    """A part's folder. The id arrives off the wire, so it is checked for
    shape AND the result is normalised and held under the designs folder —
    the second is the form a path check can be read in (brAIn's
    `transcript_path` makes the same pair for the same reason)."""
    if not ID.match(str(part_id or "")):
        raise ValueError("No such part.")
    base = os.path.normpath(os.path.realpath(root()))
    candidate = os.path.normpath(os.path.join(base, part_id))
    if not candidate.startswith(base + os.sep):
        raise ValueError("No such part.")
    return Path(candidate)


# What a part is called until somebody, or brAIn, names it.
NEW_PART = "New part"
FROM_CLAUDE = "Part from Claude"
UNNAMED = ("", NEW_PART, FROM_CLAUDE)


def _named(part):
    """The part as stored, one that nobody named under its file's name: the
    name its print goes by on the printer and the card."""
    if isinstance(part, dict) and str(part.get("name") or "").strip() in UNNAMED:
        current = version(part, part.get("current")) or {}
        stem = re.sub(r"\.3mf$", "", str((current.get("files") or {}).get("3mf") or ""), flags=re.I)
        name = " ".join(stem.replace("_", " ").split())[:80]
        if name.lower() not in ("", "part", "model"):
            part["name"] = name
    return part


def load(part_id: str) -> dict:
    data = _named(bambu_atomic.read_json(folder(part_id) / "part.json", None))
    if not isinstance(data, dict):
        raise LookupError("No such part.")
    return data


def find(ref) -> dict:
    """A part by its id, or by its name as somebody says it.

    Home Assistant's services and brAIn's voice name a part the way a person
    does ("the wall hook"), so a name is matched with case and spacing
    ignored; two parts with one name are the most recently changed one.
    LookupError when nothing matches.
    """
    ref = str(ref or "").strip()
    if ID.match(ref):
        try:
            return load(ref)
        except (ValueError, LookupError):
            pass  # an id-shaped word that names no part may still be a name
    wanted = " ".join(ref.lower().split())
    if wanted:
        for row in listing():  # newest first
            if " ".join(str(row.get("name") or "").lower().split()) == wanted:
                return load(row["id"])
    raise LookupError("No such part.")


def save(part: dict) -> dict:
    with _LOCK:
        part["updated"] = time.time()
        part["messages"] = part.get("messages", [])[-MAX_MESSAGES:]
        bambu_atomic.write_json(folder(part["id"]) / "part.json", part)
    return part


def create(name: str) -> dict:
    name = str(name or "").strip()[:80] or NEW_PART
    part_id = f"{_slug(name)}-{uuid.uuid4().hex[:6]}"
    folder(part_id).mkdir(parents=True, exist_ok=False)
    now = time.time()
    return save({"id": part_id, "name": name, "created": now, "updated": now,
                 "session_id": "", "current": None, "versions": [], "messages": [],
                 "print_settings": None, "prints": [], "state": "idle",
                 "state_detail": "", "error": ""})


def listing() -> list[dict]:
    if not root().is_dir():
        return []
    out = []
    for path in root().glob("*/part.json"):
        part = _named(bambu_atomic.read_json(path, None))
        if not isinstance(part, dict):
            continue
        current = version(part, part.get("current"))
        out.append({"id": part["id"], "name": part.get("name"), "updated": part.get("updated"),
                    "versions": len(part.get("versions", [])), "current": part.get("current"),
                    "state": part.get("state"), "prints": len(part.get("prints", [])),
                    "size_mm": (current or {}).get("size_mm"),
                    "thumbnail": (folder(part["id"]) / "thumb.png").is_file()})
    out.sort(key=lambda p: p.get("updated") or 0, reverse=True)
    return out


def final_files() -> list[dict]:
    """Each part's current version as one file, for the Files list."""
    out = []
    for row in listing():
        part = bambu_atomic.read_json(folder(row["id"]) / "part.json", None)
        current = version(part, part.get("current")) if isinstance(part, dict) else None
        threemf_name = ((current or {}).get("files") or {}).get("3mf")
        if not current or not current.get("ok") or not threemf_name:
            continue
        try:
            path = file_in(row["id"], current["n"], threemf_name)
        except LookupError:
            continue
        stat = path.stat()
        out.append({"path": library.relative(path), "name": f"{row['name']}.3mf",
                    "size": stat.st_size, "modified": int(stat.st_mtime),
                    "design": row["id"], "version": current["n"],
                    "last_slice": last_slice(part, current["n"]),
                    "last_start": next(({"at": p.get("at"), "version": p.get("version")}
                                        for p in reversed(part.get("prints") or [])
                                        if isinstance(p, dict) and p.get("state") == "done"), None)})
    return out


def last_slice(part: dict, n) -> dict | None:
    """The time and weight the newest slice of version n came to, or None.

    A designed part is sliced again for the printer and trays each time it
    prints, so these are what the Files list says as an estimate: the newest
    print of this version that its slice gave a time or a weight for, else
    the slice made for an estimate when the version was saved (estimates.py).
    Another version's figures are a different shape and are never used.
    """
    for row in reversed(part.get("prints") or []):
        if not isinstance(row, dict) or row.get("version") != n:
            continue
        seconds, grams = row.get("seconds"), row.get("grams")
        if seconds or grams:
            return {"seconds": seconds or None, "grams": grams or None,
                    "printer": row.get("printer") or None}
    made = estimate(part["id"], n) or {}
    if made.get("seconds") or made.get("grams"):
        return {"seconds": made.get("seconds") or None, "grams": made.get("grams") or None,
                "printer": made.get("printer") or None}
    return None


ESTIMATE = "estimate.json"


def estimate(part_id: str, n) -> dict | None:
    """What the estimate slice of version n came to, or why it could not be
    made ({"failed": ...}); None when none has been tried."""
    try:
        data = bambu_atomic.read_json(version_dir(part_id, n) / ESTIMATE, None)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def version(part: dict, n) -> dict | None:
    for row in part.get("versions", []):
        if row.get("n") == n:
            return row
    return None


def version_dir(part_id: str, n: int) -> Path:
    return folder(part_id) / f"v{int(n)}"


def next_version(part: dict) -> int:
    return max([v.get("n", 0) for v in part.get("versions", [])] + [0]) + 1


def say(part: dict, role: str, text: str, **extra) -> None:
    part.setdefault("messages", []).append(
        {"role": role, "text": str(text or "")[:8000], "at": time.time(), **extra})


def file_in(part_id: str, n: int, relative: str) -> Path:
    """A built file of one version, never anything outside it."""
    base = os.path.normpath(os.path.realpath(version_dir(part_id, n)))
    path = os.path.normpath(os.path.realpath(os.path.join(base, relative)))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        raise LookupError("No such file.")
    return Path(path)


# -- a body's colour, chosen on the Design tab's key ------------------------
# Stored per part as {body: {"colour": "#RRGGBB", "over": <the script's
# colour it replaced>}}. It is what the body prints in wherever a colour is
# read (the tray offered, a print with no tray named, Bambu Studio's
# filament), brAIn is told it on its next turn, and it stands down once a
# built version writes a colour of its own for that body (settle_body_colours).
HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")
BODY_NAME_MAX = 80


def clean_colour(value) -> str | None:
    m = HEX.match(value.strip()) if isinstance(value, str) else None
    return f"#{m.group(1).upper()}" if m else None


def _script_colour(part: dict, body: str) -> str:
    current = version(part, part.get("current")) or {}
    return str((current.get("colors") or {}).get(body) or "")


def set_body_colour(part: dict, body: str, colour) -> None:
    """Choose (or, with None, clear) one body's colour. Raises ValueError."""
    if not isinstance(body, str) or not body.strip() or len(body) > BODY_NAME_MAX:
        raise ValueError("A body is named by its name.")
    chosen = part.setdefault("body_colours", {})
    if colour is None:
        chosen.pop(body, None)
        return
    hexed = clean_colour(colour)
    if not hexed:
        raise ValueError("A colour is #RRGGBB.")
    chosen[body] = {"colour": hexed, "over": _script_colour(part, body)}


def body_colours(part: dict) -> dict:
    """{body: "#RRGGBB"} for the colours the person chose."""
    return {name: row["colour"] for name, row in (part.get("body_colours") or {}).items()
            if isinstance(row, dict) and clean_colour(row.get("colour"))}


def settle_body_colours(part: dict, colors: dict | None) -> None:
    """A new version built: a body whose script colour moved off the one the
    choice replaced is brAIn's now (it either wrote the chosen colour in, or
    was asked for another), so the choice ends there."""
    colors = colors or {}
    chosen = part.get("body_colours") or {}
    for name in list(chosen):
        row = chosen[name]
        if not isinstance(row, dict) or str(colors.get(name) or "") != str(row.get("over") or ""):
            chosen.pop(name)
