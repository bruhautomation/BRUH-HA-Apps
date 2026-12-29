"""Models and print jobs under /share/bambu.

/share rather than /data, so Samba, the File Editor and Bambu Studio's own
Open dialog all reach the same folder: drop an STL in from a laptop, open it
in the slicer in the sidebar, print the result from an automation.

Every name that arrives off the wire is resolved and checked to be inside
the library before anything opens it — a `..` in an uploaded file's name is
the classic way out of a folder.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from stat import S_ISREG

import bambu_atomic
from bambu import threemf

log = logging.getLogger("bruh_bambu.library")

ROOT = Path(os.environ.get("BAMBU_LIBRARY", "/share/bambu"))
SLICED = "sliced"
# In that folder: what each slice made here was made from (remember_slice).
SLICES = ".slices.json"
# And why the last slice of a file failed (remember_outcome).
FAILURES = ".failures.json"
_SLICES_LOCK = threading.Lock()
DESIGNS = "designs"
# What the add-on writes for itself: a slice made on the way to a print, and
# every version of every designed part with its per-body meshes. The Files
# list is what somebody brought in, so these stay out of it; a designed part
# appears there once, as its current version (server.h_files).
WORKING = (SLICED, DESIGNS)
SUFFIXES = (".3mf", ".stl", ".step", ".stp", ".obj", ".amf")
# A model may be any size the disk has room for, with this much left over: a
# full disk stops Home Assistant, not only this app.
KEEP_FREE = 512 * 1024 * 1024
NO_ROOM = "There is not enough room on Home Assistant's disk for that file."
NAME = re.compile(r"^[^/\\\x00]{1,160}$")


# A file still arriving from a browser (uploads.py); listing skips it.
UPLOADING = ".upload-"


def ensure() -> None:
    (ROOT / SLICED).mkdir(parents=True, exist_ok=True)
    for path in ROOT.glob(f"{UPLOADING}*"):
        # One the app was stopped in the middle of.
        try:
            if time.time() - path.stat().st_mtime > 86400:
                path.unlink()
        except OSError as exc:
            log.warning("Could not remove %s: %s", path, exc)


def has_room(size: int, folder: Path | None = None) -> bool:
    return shutil.disk_usage(folder or ROOT).free >= size + KEEP_FREE


def path_of(relative: str) -> Path:
    """An existing-or-not path inside the library, or ValueError."""
    rel = str(relative or "").strip().lstrip("/")
    if not rel or "\x00" in rel:
        raise ValueError("No file named.")
    # realpath so a link cannot lead out; normpath + the prefix check is
    # the form a path check is read in.
    root = os.path.normpath(os.path.realpath(ROOT))
    candidate = os.path.normpath(os.path.realpath(os.path.join(root, rel)))
    if not candidate.startswith(root + os.sep):
        raise ValueError("That file is outside the Bambu library.")
    return Path(candidate)


def relative(path: Path) -> str:
    return os.path.relpath(os.path.realpath(path), os.path.realpath(ROOT))


def listing(working: bool = False) -> list[dict]:
    """The model files in the library; `working` adds the add-on's own."""
    if not ROOT.is_dir():
        return []
    out = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        top = path.relative_to(ROOT).parts[0]
        if not working and top in WORKING:
            continue
        name = path.name.lower()
        if not name.endswith(SUFFIXES):
            continue
        stat = path.stat()
        row = {"path": relative(path), "name": path.name, "size": stat.st_size,
               "modified": int(stat.st_mtime)}
        if name.endswith(".3mf"):
            row.update(threemf.inspect(str(path)))
        else:
            row.update(sliced=False, project=False)
        out.append(row)
    out.sort(key=lambda r: r["modified"], reverse=True)
    return out


def slice_stem(name: str) -> str:
    """A slice's name or path without what slicing it added:
    `part-20260101-010101.gcode.3mf` is `part`."""
    stem = re.sub(r"\.gcode\.3mf$", "", name, flags=re.I)
    return re.sub(r"-\d{8}-\d{6}$", "", stem)


def made_from(source: Path, copies: int = 1) -> dict:
    """What a slice of `source` starting now is made from, for remember_slice."""
    stat, rel = source.stat(), relative(source)
    if rel.startswith(f"{DESIGNS}/"):
        # A designed part is sliced from a copy with its trays filled in
        # (server.start_design_print). The copy is not the part's file, so it
        # has no size or time to compare; a version's file never changes.
        plain = re.sub(r"/slicing-[^/]+/", "/", rel)
        if plain != rel:
            return {"source": plain, "copies": int(copies)}
    return {"source": rel, "copies": int(copies),
            "modified": int(stat.st_mtime), "size": stat.st_size}


def _slices() -> dict:
    data = bambu_atomic.read_json(ROOT / SLICED / SLICES, {})
    return data if isinstance(data, dict) else {}


def remember_slice(path: Path, made: dict) -> None:
    """Keep what a finished slice was made from, and forget slices that are gone."""
    with _SLICES_LOCK:
        kept = {name: row for name, row in _slices().items() if (path.parent / name).is_file()}
        kept[path.name] = made
        try:
            bambu_atomic.write_json(path.parent / SLICES, kept)
        except OSError as exc:
            log.warning("Could not note what %s was sliced from: %s", path.name, exc)


def source_of(rel: str) -> str | None:
    """The file a slice made here was made from, if that was noted."""
    made = _slices().get(rel.split("/")[-1])
    return made.get("source") if isinstance(made, dict) else None


def _failures() -> dict:
    data = bambu_atomic.read_json(ROOT / SLICED / FAILURES, {})
    return data if isinstance(data, dict) else {}


def remember_outcome(made: dict, error: str) -> None:
    """Keep why the slice made from `made` failed, or that the last one worked
    (""). Several copies that do not fit say nothing of the file itself."""
    if error and made.get("copies") != 1:
        return
    with _SLICES_LOCK:
        before = _failures()
        kept = {source: row for source, row in before.items() if (ROOT / source).is_file()}
        kept.pop(made["source"], None)
        if error:
            kept[made["source"]] = {**made, "error": error, "at": time.time()}
        if kept == before:
            return
        try:
            bambu_atomic.write_json(ROOT / SLICED / FAILURES, kept)
        except OSError as exc:
            log.warning("Could not note how slicing %s went: %s", made["source"], exc)


def failure(row: dict) -> dict | None:
    """Why the last slice of this file failed ({error, at}), while the file
    has not changed since."""
    kept = _failures().get(row["path"])
    if not isinstance(kept, dict) or not kept.get("error") or (
            "modified" in kept and (kept["modified"], kept.get("size")) != (row["modified"], row["size"])):
        return None
    return kept


def slices() -> list[dict]:
    """The print files made here, {path, size, modified}: Files leaves them out."""
    rows = []
    for path in (ROOT / SLICED).glob("*.gcode.3mf"):
        try:
            stat = path.lstat()
        except OSError:
            continue
        if not S_ISREG(stat.st_mode):  # a link leads to somebody's own file
            continue
        rows.append({"path": relative(path), "size": stat.st_size, "modified": stat.st_mtime})
    return rows


def link_slices(rows: list[dict]) -> None:
    """Give each source row `sliced_path`, the newest slice made from it, so a
    reprint needs no second slice.

    Never by the file's name alone: every Printables folder has a "lid.stl",
    and a model saved again is not the one that was sliced. A slice made here
    is linked by what it was made from (remember_slice), while that file has
    not changed since; one from before that was noted is not linked. Bambu
    Studio's own Export plate sliced file saves `part.gcode.3mf` beside
    `part.3mf`: in the same folder and no older, that source is sliced as
    surely as one the panel sliced."""
    newest: dict[str, tuple[int, str]] = {}

    def offer(source: str, mtime: int, rel: str) -> None:
        if source not in newest or mtime > newest[source][0]:
            newest[source] = (mtime, rel)

    sources, exported = {}, {}
    for row in rows:
        path = str(row.get("path") or "")
        if path.lower().endswith(".gcode.3mf"):
            key = slice_stem(path).lower()
            if row.get("sliced") and (key not in exported
                                      or row["modified"] > exported[key]["modified"]):
                exported[key] = row
        elif not row.get("sliced"):
            sources[path] = row
    for name, made in _slices().items():
        row = sources.get(made.get("source")) if isinstance(made, dict) else None
        path = ROOT / SLICED / name
        # A slice of several copies is several, whatever Print is asked for.
        if row is None or made.get("copies") != 1 or not path.is_file():
            continue
        if "modified" in made and (made["modified"], made.get("size")) != (
                row["modified"], row["size"]):
            continue
        offer(row["path"], int(path.stat().st_mtime), f"{SLICED}/{name}")
    for path, row in sources.items():
        beside = exported.get(re.sub(r"\.[^./]+$", "", path).lower())
        if beside and beside["modified"] >= row["modified"]:
            offer(path, beside["modified"], beside["path"])
    for path, (_, rel) in newest.items():
        sources[path]["sliced_path"] = rel


def slice_of(source_rel: str) -> str | None:
    """The slice made earlier that Print may send for this file, if there is one."""
    path, rows = relative(path_of(source_rel)), listing()
    link_slices(rows)
    return next((r.get("sliced_path") for r in rows if r["path"] == path), None)


def safe_upload_name(name: str) -> str:
    base = os.path.basename(str(name or "").replace("\\", "/")).strip()
    # A phone can save a MakerWorld/Printables download as "part.3mf.zip"
    # (a 3MF is a zip): the model is the name without the ".zip".
    if base.lower().endswith(".zip") and base[:-4].lower().endswith(SUFFIXES):
        base = base[:-4]
    if not NAME.match(base) or base.startswith(".") or not base.lower().endswith(SUFFIXES):
        raise ValueError("Upload a .3mf, .stl, .step, .obj or .amf file.")
    return base


def unique(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.name, ""
    for ext in (".gcode.3mf",) + SUFFIXES:
        if path.name.lower().endswith(ext):
            stem, suffix = path.name[: -len(ext)], path.name[-len(ext):]
            break
    # A second taken in the same second moves on to the next free one.
    when = time.time()
    while True:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(when))
        dated = path.with_name(f"{stem}-{stamp}{suffix}")
        if not dated.exists():
            return dated
        when += 1
