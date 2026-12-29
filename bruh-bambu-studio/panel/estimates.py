"""Time and weight for designed parts, worked out before anybody prints.

A designed part is sliced for the printer and its trays when it prints, so
until then the Files list had no time or weight for it. Each version is
sliced once more, for its figures alone, as soon as it is saved: with the
part's own print settings and colours, for the printer it last printed on
(else the first printer with a model). Nothing of it is kept but the
figures (`<part>/v<n>/estimate.json`, which `parts.last_slice` reads), the
slice never goes into the library, and nothing is sent to a printer.

One at a time, from the panel's timer: a version saved before this existed
is filled in the same way, newest part first, so a library of old parts is
worked through one slice after another, never all at once. A person's own
slice goes first: none starts while one runs or Bambu Studio is being
installed, and one running is stopped when a person's slice or an update
starts (`slicer.cancel_estimates`) and tried again later. Bambu Studio's
window goes first too: a background estimate never closes it for memory, it
waits instead. A press of "Work out time and weight" on a row (`ask`) moves
that part to the front, tries again one whose slice failed, and runs even
with little memory free, closing the window as the person's own slice would:
a request a person made never waits for ever.
"""
from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import time
from pathlib import Path

from aiohttp import web

import bambu_atomic
import installer
import library
import slicer
import store
import studio
from design import designer, painting, parts, profiles

log = logging.getLogger("bruh_bambu.estimates")

SCAN_S = 30
# The part's conversation is changing it: the version may not be the last.
BUSY_STATES = ("thinking", "building", "fixing")
NO_PRINTER = ("Add a printer, with its model, under Settings, Printers, so the time and "
              "weight can be worked out.")

_LOCK = threading.Lock()
_running: dict = {}   # {"job", "part", "n", "printer", "machine"} while one slices
_asked: list[str] = []
_said: dict[str, str] = {}  # {part: why a press could not start}
_scanned = 0.0


def _printer(part: dict) -> dict | None:
    """The printer whose figures a person expects: the one this part last
    printed on, else the first with a model set."""
    rows = [r for r in store.load() if r.get("model")]
    last = next((p.get("printer") for p in reversed(part.get("prints") or [])
                 if isinstance(p, dict) and p.get("printer")), None)
    return next((r for r in rows if r.get("name") == last), rows[0] if rows else None)


def _wanted(part_id: str) -> tuple[dict, int, Path] | None:
    """(part, version, its 3MF) when this part's current version has no
    estimate yet and can be sliced now."""
    try:
        part = parts.load(part_id)
    except (LookupError, ValueError, OSError):
        return None
    n = part.get("current")
    row = parts.version(part, n) or {}
    name = (row.get("files") or {}).get("3mf")
    if not row.get("ok") or not name or part.get("state") in BUSY_STATES:
        return None
    if parts.estimate(part_id, n) is not None:
        return None
    try:
        return part, int(n), parts.file_in(part_id, n, name)
    except (LookupError, ValueError):
        return None


def _next() -> tuple[dict, int, Path] | None:
    with _LOCK:
        asked = list(_asked)
    for part_id in asked + [p["id"] for p in parts.listing()]:  # listing: newest first
        found = _wanted(part_id)
        if found:
            return found
        with _LOCK:
            if part_id in _asked:
                _asked.remove(part_id)
    return None


def _colours(part: dict, n: int, names: list[str]) -> dict:
    """Each body's colour, as a print of it would choose (server._body_colours)."""
    fallback = (part.get("print_settings") or {}).get("colour", "")
    chosen = parts.body_colours(part)
    colours = (parts.version(part, n) or {}).get("colors") or {}
    return {name: chosen.get(name) or colours.get(name) or fallback for name in names}


def _start(part: dict, n: int, source: Path, printer: dict, env: dict | None,
           room: bool = False) -> dict:
    """Start the slice for one version's figures; the job, watched by tick."""
    settings = designer.clean_settings(part.get("print_settings")) or {}
    settings.pop("copies", None)  # the figures are for one
    material = settings.get("material", "PLA")
    names = painting.bodies(source)
    work = Path(tempfile.mkdtemp(prefix="bruh-bambu-estimate-"))
    try:
        wanted = None
        if names:
            # One filament per colour, as the trays of a print would be.
            order, filament = painting.plan(_colours(part, n, names))
            wanted = [{"material": material, "colour": colour} for colour in order]
            target = work / "model" / source.name
            painting.retarget(source, target, filament)
            source = target
        nozzle = slicer.NOZZLE_OF(printer["id"]) if slicer.NOZZLE_OF is not None else None
        prepared = profiles.prepare(printer["model"], settings, work / "settings", wanted, nozzle)
        paths = prepared["paths"]
        return slicer.start_paths(
            source, machine=Path(paths["machine"]), process=Path(paths["process"]),
            filaments=[Path(f) for f in paths.get("filaments") or [paths["filament"]]],
            arrange=True, env=env, work=work, estimate=True, room=room)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _keep(part_id: str, n: int, figures: dict) -> None:
    try:
        bambu_atomic.write_json(parts.version_dir(part_id, n) / parts.ESTIMATE,
                                {**figures, "at": time.time()})
    except OSError as exc:
        log.warning("Could not keep the estimate for %s version %s: %s", part_id, n, exc)


def _finish(done: dict) -> None:
    job = done["job"]
    if job["state"] == "cancelled":
        # A person's slice or an update went first: tried again later, and a
        # part somebody asked for stays at the front.
        if done.get("asked"):
            with _LOCK:
                if done["part"] not in _asked:
                    _asked.insert(0, done["part"])
        return
    if job["state"] == "done":
        info = job.get("info") or {}
        _keep(done["part"], done["n"], {"seconds": info.get("seconds"), "grams": info.get("grams"),
                                        "printer": done["printer"], "machine": done["machine"]})
    else:
        log.info("No estimate for %s version %s: %s", done["part"], done["n"], job.get("error"))
        _keep(done["part"], done["n"], {"failed": job.get("error") or "Slicing failed.",
                                        "ours": bool(job.get("ours")),
                                        "printer": done["printer"]})


def tick(env: dict | None = None) -> None:
    """On the panel's timer: finish the estimate that ran, start the next."""
    try:
        _tick(env)
    except Exception:  # noqa: BLE001 - an estimate must not stop the panel's timer
        log.exception("Working out an estimate failed")


def _tick(env: dict | None) -> None:
    global _scanned
    with _LOCK:
        if _running and _running["job"]["state"] == "running":
            return
        done = dict(_running)
        _running.clear()
        due = bool(_asked) or time.time() - _scanned >= SCAN_S
        if due:
            _scanned = time.time()
    if done:
        _finish(done)
    if not due or installer.apprun() is None:
        return
    # A person's slice first, and an install or update of Bambu Studio.
    if slicer.taken():
        return
    found = _next()
    if not found:
        return
    part, n, source = found
    with _LOCK:
        asked = part["id"] in _asked
    # The window keeps its memory for a background estimate; one a person
    # asked for may close it, as their own slice would.
    free = studio.available_mb()
    if not asked and free is not None and free < slicer.SLICE_MEMORY_MB:
        return
    printer = _printer(part)
    if printer is None:
        # Nothing to slice for. One somebody asked for says why, and the row
        # offers the press again; a background one waits for a printer.
        with _LOCK:
            if asked:
                _asked.remove(part["id"])
                _said[part["id"]] = NO_PRINTER
        return
    try:
        job = _start(part, n, source, printer, env, room=asked)
    except (LookupError, OSError, ValueError, KeyError, RuntimeError) as exc:
        _keep(part["id"], n, {"failed": str(exc), "printer": printer.get("name"),
                              "ours": isinstance(exc, (OSError, RuntimeError))})
        return
    with _LOCK:
        _running.update(job=job, part=part["id"], n=n, printer=printer.get("name"), asked=asked,
                        machine=_machine(printer))
        if part["id"] in _asked:
            _asked.remove(part["id"])


def _machine(printer: dict) -> str | None:
    try:
        nozzle = slicer.NOZZLE_OF(printer["id"]) if slicer.NOZZLE_OF is not None else None
        return profiles.machine_for(printer.get("model"), nozzle)
    except LookupError:
        return None


def _problem(row: dict) -> dict | None:
    """Why this file's last slice failed, {short, detail}, or None. A part's
    last one is the newer of a print's slice and its estimate; a file with a
    slice ready prints that one, whatever another try came to."""
    kept = library.failure(row)
    if row.get("design"):
        made = parts.estimate(row["design"], row.get("version")) or {}
        newer = not kept or (made.get("at") or 0) > kept["at"]
        if made.get("ours"):
            pass  # not the part's doing: annotate says it, with another try
        elif made.get("failed") and newer and (kept or not row.get("last_slice")):
            kept = {"error": made["failed"]}
        elif made and not made.get("failed") and newer:
            kept = None
    elif row.get("sliced") or row.get("sliced_path"):
        return None
    return {"short": slicer.plain(kept["error"]), "detail": kept["error"]} if kept else None


def annotate(rows: list[dict]) -> None:
    """Say on each row why its last slice failed (`slice_problem`), and on a
    designed part's whether its figures are being worked out (`estimating`),
    or why that could not start (`estimate_problem`)."""
    with _LOCK:
        busy = set(_asked) | ({_running["part"]} if _running else set())
    for row in rows:
        if row.get("design") in busy:
            row["estimating"] = True
            continue
        why = _problem(row)
        if why:
            row["slice_problem"] = why
        elif row.get("design") and not row.get("last_slice") and (
                made := parts.estimate(row["design"], row.get("version")) or {}).get("ours") \
                and made.get("failed"):
            row["estimate_problem"] = slicer.plain(made["failed"])
        elif row.get("design") in _said:
            row["estimate_problem"] = _said[row["design"]]


async def h_ask(request):
    """POST /api/design/parts/{id}/estimate: work this part's figures out next."""
    part_id = request.match_info["id"]
    try:
        part = parts.load(part_id)
    except (LookupError, ValueError):
        return web.json_response({"ok": False, "error": "No such part."}, status=404)
    if _printer(part) is None:
        return web.json_response({"ok": False, "error": NO_PRINTER}, status=409)
    if installer.apprun() is None:
        return web.json_response({"ok": False, "error": "Bambu Studio is not installed yet — it "
                                  "downloads on first start."}, status=409)
    n = part.get("current")
    made = parts.estimate(part_id, n) or {}
    row = next((r for r in parts.final_files() if r["design"] == part_id), None)
    if made.get("failed") or (row and library.failure(row)):  # asked again: try again
        try:
            (parts.version_dir(part_id, n) / parts.ESTIMATE).unlink(missing_ok=True)
        except (OSError, ValueError, TypeError):
            pass
    with _LOCK:
        _said.pop(part_id, None)
        if part_id not in _asked:
            _asked.append(part_id)
    return web.json_response({"ok": True})
