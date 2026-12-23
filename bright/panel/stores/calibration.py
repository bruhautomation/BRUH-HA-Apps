"""Per-media-player latency profiles.

A profile is a set of measured runs plus the derived answer playback
actually uses (`offset_ms`, the median). Runs accumulate — the spread
between them is the honest error bar, and a new speaker session that
measures differently shows up as spread before it shows up as a broken
show. A manual fine-tune is stored as an adjustment on top of the
measured offset, never instead of it: re-measuring must not silently
discard a nudge, and nudging must not overwrite a measurement.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import atomic_write

CALIBRATION_DIR = Path(os.environ.get("BRIGHT_STATE", "/data")) / "calibration"

MAX_RUNS = 12

# What a Home Assistant entity id looks like. Anything else never reaches
# a filename — the store's callers take entity ids off the wire, and a
# filename is exactly where wire data must not improvise.
_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


def _path(entity_id: str) -> Path:
    if not _ENTITY_RE.fullmatch(entity_id):
        raise ValueError(f"not an entity id: {entity_id!r}")
    safe = entity_id.replace(".", "_")
    # Belt and suspenders: the strict pattern above cannot produce a
    # separator, so this containment check never fires in practice — it is
    # here so the guarantee survives someone loosening the pattern. Pure
    # string arithmetic (normpath + prefix), because a check that touches
    # the filesystem to validate a path has already used the path.
    base = str(CALIBRATION_DIR)
    candidate = os.path.normpath(os.path.join(base, f"{safe}.json"))
    if not candidate.startswith(base + os.sep):
        raise ValueError(f"path escaped the calibration dir: {entity_id!r}")
    return Path(candidate)


def load(entity_id: str) -> dict:
    try:
        return json.loads(_path(entity_id).read_text())
    except (OSError, ValueError):
        return {"entity_id": entity_id, "runs": [], "adjust_ms": 0}


def _derive(profile: dict) -> dict:
    """The delay the runs add up to: the median of what was measured, or
    the number somebody typed if that is the newest thing said about it.

    The two never mix. A typed delay used to join the median as one run
    among many, so on a speaker measured three times it changed nothing
    while the page said it was saved.
    """
    runs = profile["runs"]
    if runs[-1].get("method") == "manual":
        runs = runs[-1:]
    offsets = sorted(run["offset_ms"] for run in runs
                     if len(runs) == 1 or run.get("method") != "manual")
    profile["offset_ms"] = offsets[len(offsets) // 2]
    profile["spread_ms"] = round(offsets[-1] - offsets[0], 1)
    return _effective(profile)


def _effective(profile: dict) -> dict:
    profile["effective_offset_ms"] = round(
        profile.get("offset_ms", 0) + profile.get("adjust_ms", 0), 1)
    return profile


def add_run(entity_id: str, offset_ms: float, *, method: str,
            confidence: float | None = None,
            position_attr: dict | None = None) -> dict:
    profile = load(entity_id)
    run = {
        "offset_ms": round(float(offset_ms), 1),
        "method": method,
        "measured_at": time.time(),
    }
    if confidence is not None:
        run["confidence"] = confidence
    profile["runs"] = (profile.get("runs") or [])[-(MAX_RUNS - 1):] + [run]
    if position_attr is not None:
        profile["position_attr"] = position_attr
    if method == "manual":
        # The whole delay, not a new base for a trim of the old one.
        profile["adjust_ms"] = 0
    profile = _derive(profile)
    atomic_write.write_json(_path(entity_id), profile, indent=2)
    return profile


def set_adjust(entity_id: str, adjust_ms: float) -> dict:
    """The fine-tune slider: a delta on top of the measured offset."""
    profile = load(entity_id)
    profile["adjust_ms"] = round(float(adjust_ms), 1)
    profile = _effective(profile)
    atomic_write.write_json(_path(entity_id), profile, indent=2)
    return profile


def set_identity(entity_id: str, identity: dict) -> None:
    """Remember what Home Assistant said the speaker is (its device, its
    registry id, its integration, its name) while it is still there.

    A calibration outlives the entity it measured: a speaker re-added to
    Home Assistant comes back under another entity id, and this is what
    lets the panel recognise it then. Written only when it changed, and
    only for a profile that exists.
    """
    path = _path(entity_id)
    try:
        profile = json.loads(path.read_text())
    except (OSError, ValueError):
        return
    if profile.get("identity") == identity:
        return
    profile["identity"] = identity
    atomic_write.write_json(path, profile, indent=2)


def move(old_entity: str, new_entity: str) -> dict:
    """Give a gone speaker's calibration to the entity that replaced it.

    Only ever on a person's tap. The runs, the fine-tune and the playback
    attribute move as they are; the old file goes, so `best_entity` does
    not go on offering a speaker Home Assistant no longer has. Raises
    FileNotFoundError when the old one has no calibration, FileExistsError
    when the new one already has its own (that one is never overwritten).
    """
    old_path, new_path = _path(old_entity), _path(new_entity)
    if old_path == new_path:
        raise ValueError("a calibration cannot move onto itself")
    try:
        profile = json.loads(old_path.read_text())
    except (OSError, ValueError) as error:
        raise FileNotFoundError(old_entity) from error
    if new_path.exists():
        raise FileExistsError(new_entity)
    profile["entity_id"] = new_entity
    profile.pop("identity", None)
    profile["moved_from"] = old_entity
    profile = _effective(profile)
    atomic_write.write_json(new_path, profile, indent=2)
    old_path.unlink(missing_ok=True)
    return profile


def remove(entity_id: str) -> bool:
    """Delete a player's calibration. True if there was one.

    A speaker that left the house should not go on being offered as a
    calibrated player — `best_entity` picks from these files, so a stale
    profile is not clutter, it is a candidate. Deleting is final and
    cheap to reverse: calibration is a measurement, and the Calibrate tab
    re-takes it in under a minute.
    """
    path = _path(entity_id)  # validates before it becomes a filesystem op
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def all_profiles() -> list[dict]:
    profiles = []
    try:
        for path in sorted(CALIBRATION_DIR.glob("*.json")):
            try:
                profiles.append(json.loads(path.read_text()))
            except (OSError, ValueError):
                continue
    except OSError:
        # No calibration directory yet — nothing has been measured, and
        # an empty list is exactly that answer.
        pass
    return profiles


def newest(profiles: list[dict]) -> dict | None:
    """The profile measured most recently: the one a show plays on when
    nobody names a speaker, whether or not the speaker is still there."""
    found, found_at = None, 0.0
    for profile in profiles:
        for run in profile.get("runs", []):
            if run.get("measured_at", 0) > found_at:
                found, found_at = profile, run["measured_at"]
    return found


def best_entity() -> str | None:
    """The most recently calibrated player — party mode's default."""
    return (newest(all_profiles()) or {}).get("entity_id")
