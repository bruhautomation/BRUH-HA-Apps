#!/usr/bin/env python3
"""Build one design script: load it, validate it, export it.

    python build.py design.py OUTDIR

Run by the panel in a separate process with a stripped environment and a
time limit (panel/design/runner.py), under the CAD venv's Python. Writes
OUTDIR/report.json always — the panel reads it whether or not the build
worked — and exits 0 (built, perhaps with warnings), 2 (a blocking problem:
an invalid solid or bodies that overlap) or 1 (the script did not run).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PLA_DENSITY = 1.24  # g/cm³, for an estimate of filament weight


def _write(outdir: str, report: dict) -> None:
    with open(os.path.join(outdir, "report.json"), "w") as handle:
        json.dump(report, handle, indent=1)


def _hex(value) -> str:
    """(r, g, b) from 0 to 1 as "#RRGGBB"; a string is a colour already."""
    if isinstance(value, str):
        return value
    try:
        r, g, b = (min(255, max(0, round(float(v) * 255))) for v in value)
    except (TypeError, ValueError):
        return ""
    return f"#{r:02X}{g:02X}{b:02X}"


def _dims(raw) -> dict | None:
    """DIMS as the panel shows it, {label: value}. The make-a-thing skill's is
    a list for its drawing, where only the texts mean anything here."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, (list, tuple)):
        return None
    texts = [str(row["text"]) for row in raw if isinstance(row, dict) and row.get("text")]
    return {str(n): text for n, text in enumerate(texts[:8], 1)} or None


def _colours(raw, parts: dict) -> dict | None:
    """COLORS as the panel can use it: one short string per real body.

    A colour is what the part prints in, so the 3D view can show it; it is
    whatever the script wrote ("white", "#F2F2F2"), and a body the script
    did not give one is left to the panel's fallback.
    """
    if isinstance(raw, (list, tuple)):
        # The make-a-thing skill's shape: one (r, g, b) from 0 to 1 a body, in order.
        raw = {body: _hex(value) for body, value in zip(parts, raw)}
    if not isinstance(raw, dict):
        return None
    out = {str(k): str(v).strip()[:40] for k, v in raw.items()
           if str(k) in parts and isinstance(v, str) and v.strip()}
    return out or None


def main(script: str, outdir: str) -> int:
    os.makedirs(outdir, exist_ok=True)
    report = {"ok": False, "stage": "load", "error": "", "warnings": [], "blocking": []}
    try:
        spec = importlib.util.spec_from_file_location("design", script)
        design = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(design)
        parts = getattr(design, "PARTS", None)
        if not isinstance(parts, dict) or not parts:
            raise ValueError("The script must define PARTS = {\"BodyName\": workplane, ...}.")
        name = str(getattr(design, "NAME", "part")).strip().replace(" ", "_") or "part"
        report.update(name=name, title=str(getattr(design, "TITLE", "") or name),
                      material=str(getattr(design, "MATERIAL", "") or ""),
                      notes=[str(n) for n in getattr(design, "NOTES", [])][:8],
                      dims=_dims(getattr(design, "DIMS", None)),
                      colors=_colours(getattr(design, "COLORS", None), parts))
        import cadkit

        report["stage"] = "validate"
        check = cadkit.validate(parts)
        report.update(bodies=check["bodies"], pairs=check["pairs"],
                      warnings=check["warnings"], blocking=check["blocking"])
        boxes = [b["bbox"] for b in check["bodies"].values()]
        if boxes:
            lo = [min(b[i] for b in boxes) for i in range(3)]
            hi = [max(b[i + 3] for b in boxes) for i in range(3)]
            report["size_mm"] = [round(hi[i] - lo[i], 2) for i in range(3)]
        volume = sum(b["volume_mm3"] for b in check["bodies"].values())
        report["volume_mm3"] = round(volume, 1)
        report["grams_pla"] = round(volume / 1000 * PLA_DENSITY, 1)
        if check["blocking"]:
            _write(outdir, report)
            return 2
        report["stage"] = "export"
        report["files"] = cadkit.export_all(parts, name, outdir, report.get("colors"))
        report["ok"] = True
        report["stage"] = "done"
        _write(outdir, report)
        return 0
    except Exception as exc:  # noqa: BLE001 - every failure is reported, with its traceback
        # Only the design script's own frames: those are the lines brAIn
        # can change, and importlib's and OpenCascade's are noise to it.
        frames = [f for f in traceback.extract_tb(exc.__traceback__)
                  if os.path.abspath(f.filename) == os.path.abspath(script)]
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = [f"design.py line {f.lineno}: {(f.line or '').strip()}"
                               for f in frames[-6:]]
        _write(outdir, report)
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(64)
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
