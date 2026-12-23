"""What is inside a .3mf: is it sliced, which plates, how long, how much.

A Bambu project and a Bambu print job are both .3mf archives. The
difference that matters is whether `Metadata/plate_N.gcode` is in it — the
printer prints that file and nothing else, so an unsliced project sent to
it is a print that never starts. Everything here reads the zip and never
the model, so it is cheap enough to run on every file in the library.
"""
from __future__ import annotations

import json
import re
import zipfile
import xml.etree.ElementTree as ET

import thumbs  # the panel's picture rule: one definition of what a 3MF's picture is

PLATE_GCODE = re.compile(r"^Metadata/plate_(\d+)\.gcode$")
# What an archive may hold before we stop trusting it to be a print job.
MAX_ENTRIES = 5000
# The printer a file is set up for: by name in a project's settings, and by
# model id in slice_info.config (Bambu Studio's resources/printers/*.json).
PRINTER_NAME = re.compile(rb'"printer_model"\s*:\s*"Bambu Lab ([^"\\]+)"')
MODEL_IDS = {
    "BL-P001": "X1C", "BL-P002": "X1", "C13": "X1E", "C11": "P1P", "C12": "P1S", "N7": "P2S",
    "N1": "A1 mini", "N2S": "A1", "O1D": "H2D", "O1E": "H2D Pro", "O1S": "H2S",
    "O1C": "H2C", "O1C2": "H2C"}
# Printers that print each other's files, by the same list (compatible_machine).
ALIKE = ({"X1C", "X1", "X1E", "P1P", "P1S"}, {"H2D", "H2D Pro"})


def inspect(path: str) -> dict:
    """{sliced, project, plates, filaments, seconds, grams} — empty answers as None.

    `seconds`, `grams` and `filament_use` are all the plates together;
    `plate_use` is {plate: the same three for that plate alone} for a file
    with several, because a print is one plate.

    `damaged` is a file that is not a whole 3MF; what was read before that
    showed is still in the answer.

    `printer_model` is the kind of printer it is set up for ("X1C", "A1"),
    or None when the file does not say or it is not one known here;
    `nozzles` is what slice_info.config says it was sliced for ("0.4").

    `project` is a Bambu Studio project, which carries the printer and
    process it is set up for; a 3MF from anywhere else is a bare model and
    has to be given profiles before it can be sliced."""
    out = {"sliced": False, "project": False, "plates": [], "filaments": None,
           "seconds": None, "grams": None, "filament_use": [], "plate_use": {}, "picture": False,
           "damaged": False, "printer_model": None,
           "nozzles": None}
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) > MAX_ENTRIES:
                return out
            plates = sorted(int(m.group(1)) for n in names
                            if (m := PLATE_GCODE.match(n)))
            out["plates"] = plates
            out["sliced"] = bool(plates)
            out["project"] = "Metadata/project_settings.config" in names
            out["picture"] = thumbs.png_member(names) is not None
            if out["project"]:
                named = PRINTER_NAME.search(archive.read("Metadata/project_settings.config"))
                if named:
                    name = named.group(1).decode(errors="replace")
                    out["printer_model"] = "X1C" if name == "X1 Carbon" else name
            if "Metadata/slice_info.config" in names:
                _slice_info(archive.read("Metadata/slice_info.config"), out)
            if out["filaments"] is None and plates:
                info = f"Metadata/plate_{plates[0]}.json"
                if info in names:
                    try:
                        data = json.loads(archive.read(info))
                        ids = data.get("filament_ids") or data.get("filament_colors")
                        if isinstance(ids, list):
                            out["filaments"] = len(ids)
                    except ValueError:
                        pass  # a plate description we cannot read counts nothing
    except OSError:
        return out
    except thumbs.BROKEN_ZIP:
        # One bad file must not take the list it is in with it.
        out["damaged"] = True
    return out


def _slice_info(raw: bytes, out: dict) -> None:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return
    seconds = grams = 0.0
    filaments = set()
    use: dict = {}
    for number, plate in enumerate(root.iter("plate"), start=1):
        own = {"seconds": None, "grams": None, "filament_use": []}
        for meta in plate.iter("metadata"):
            key, value = meta.get("key"), meta.get("value")
            if key == "printer_model_id" and not out["printer_model"]:
                out["printer_model"] = MODEL_IDS.get(value)
            if key == "nozzle_diameters":
                out["nozzles"] = value
            try:
                if key == "index":
                    number = int(value)
                elif key == "prediction":
                    seconds += float(value)
                    own["seconds"] = int(float(value)) or None
                elif key == "weight":
                    grams += float(value)
                    own["grams"] = round(float(value), 1) or None
            except (TypeError, ValueError):
                continue
        for filament in plate.iter("filament"):
            filaments.add(filament.get("id"))
            try:
                used = round(float(filament.get("used_g") or 0), 1)
            except ValueError:
                used = None
            row = {"id": filament.get("id"), "type": filament.get("type") or None,
                   "colour": filament.get("color") or None, "grams": used}
            own["filament_use"].append(row)
            use[filament.get("id")] = {
                **row, "grams": round((use.get(filament.get("id"), {}).get("grams") or 0) + (used or 0), 1)}
        out["plate_use"][number] = own
    if len(out["plate_use"]) < 2:
        out["plate_use"] = {}  # the totals say it already
    out["filament_use"] = list(use.values())
    out["seconds"] = int(seconds) or None
    out["grams"] = round(grams, 1) or None
    if filaments:
        out["filaments"] = len(filaments)


def fits(made_for: str | None, model: str | None) -> bool:
    """Whether a file set up for one kind of printer prints on another.
    Only a file known to be for a different one does not."""
    if not made_for or not model or made_for == model:
        return True
    return any(made_for in alike and model in alike for alike in ALIKE)


def fits_nozzle(sliced_for: str | None, fitted) -> bool:
    """Whether the nozzle a printer reports is one a slice was made for
    ("0.4", or "0.4,0.4" for two). What either does not say is no reason."""
    try:
        return not sliced_for or not fitted or float(fitted) in [
            float(n) for n in re.split(r"[,;\s]+", sliced_for) if n]
    except ValueError:
        return True


def ams_mapping(info: dict, slots=None) -> list[int]:
    """The AMS slot for each filament, as project_file wants it.

    `slots` is one slot per filament the file prints with, in order; left
    out, filament n comes from AMS slot n, which is what Bambu Studio sends
    when nobody has re-mapped anything.

    The printer reads the list by the PROJECT's filament number: a plate that
    prints with filaments 1 and 3 is [a, -1, c], and one with only filament 3
    is [-1, -1, c] (Bambu Studio's SelectMachine.cpp, get_ams_mapping_result).
    """
    used = sorted({int(f["id"]) for f in info.get("filament_use") or []
                   if re.fullmatch(r"0*[1-9][0-9]?", str(f.get("id") or ""), re.A)})
    if not used:
        used = list(range(1, int(info.get("filaments") or 1) + 1))
    given = [int(s) for s in slots] if slots else [n - 1 for n in used]
    if len(given) != len(used):
        return given  # written out by project number already
    out = [-1] * used[-1]
    for number, slot in zip(used, given, strict=True):
        out[number - 1] = slot
    return out[:16]
