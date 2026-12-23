#!/usr/bin/env python3
"""What a world's backup holds beside the world folders, and putting it back.

    world_extras.py <server folder> <folder to copy into>

The settings of its plugins and mods, its scripts with their record, and what
the panel keeps about the world: the characters, the build log, named places,
the journal. backup.sh copies it into `_extras` in the backup, laid out as in
the server folder; the panel's restore asks `restore_plan` which of it goes
where.

Left out, because it can be fetched or worked out again, is too big for a
history kept for months, or is nobody else's business: the jars, databases and
anything else that is not text, caches and logs, what a plugin has collected
rather than been told, keys, and the panel's own index of the world.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

EXTRAS = "_extras"
PANEL_DIR = ".bruh-world"
SCRIPTS_RECORD = ".bruh-scripts.json"
ADDONS_RECORD = ".bruh-addons.json"
# The folders settings are in: a plugin's own, and a mod's.
SETTINGS_DIRS = ("plugins", "config")
JOURNAL = (PANEL_DIR, "journal")

MAX_FILE = 5 * 2**20
# A folder inside a plugin's whose text comes to more than this is data.
MAX_FOLDER = 20 * 2**20

SKIP_DIRS = {"cache", "logs", "crash-reports", "libraries", "update"}
SKIP_SUFFIXES = {".jar", ".disabled", ".log", ".lock", ".pid", ".tmp", ".pem", ".key",
                 # Not text either; named so that a map's tiles are not opened one by one.
                 ".png", ".jpg", ".jpeg", ".webp", ".gz", ".zip", ".db", ".dat"}
# The live view's password; the two files the add-on or a proxy keeps its own
# settings in, which have to match what the server runs with now.
SKIP_PATHS = {("plugins", "BruhSight"), ("plugins", "Geyser-Spigot", "config.yml"),
              ("config", "Geyser-Fabric", "config.yml"), ("config", "paper-global.yml")}
# Who was last on, and the number of the last map made: true whichever world
# is in place, and the first is written each time somebody comes or goes. What
# waits for a player's next join: put back by a restore, what they already got
# would be given again.
PANEL_SKIP = {"state.json", "maps.json", "next_join.json"}


def belongs(rel: Path) -> bool:
    """Whether a file at this place in the server folder is one a backup holds."""
    parts = rel.parts
    if ".." in parts or rel.is_absolute() or not parts:
        return False
    if len(parts) == 1:
        return parts[0] in (SCRIPTS_RECORD, ADDONS_RECORD)
    if parts[0] == PANEL_DIR:
        if parts[1] == "atlas":  # worked out from the world, all but the names given
            return parts[-1] == "labels.json"
        return parts[-1] not in PANEL_SKIP and rel.suffix != ".tmp"
    return (parts[0] in SETTINGS_DIRS and rel.suffix.lower() not in SKIP_SUFFIXES
            and not any(p in SKIP_DIRS or p.startswith(".") for p in parts[1:-1])
            and not any(parts[:len(skip)] == skip for skip in SKIP_PATHS))


def _is_text(path: Path) -> bool:
    with open(path, "rb") as fh:
        return b"\0" not in fh.read(4096)


def _walk(server_dir: Path, top: Path) -> Iterator[tuple[Path, int]]:
    for folder, dirs, names in os.walk(server_dir / top):
        rel = Path(folder).relative_to(server_dir)
        if rel.parts[0] in SETTINGS_DIRS:
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")
                       and (*rel.parts, d) not in SKIP_PATHS]
        for name in names:
            path = Path(folder) / name
            if not belongs(rel / name) or path.is_symlink():
                continue
            try:
                size = path.stat().st_size
                if size <= MAX_FILE and _is_text(path):
                    yield rel / name, size
            except OSError:
                continue  # gone since, or not to be read: not in this backup


def files(server_dir: Path) -> list[Path]:
    """Every file a backup holds beside the world, from the server folder."""
    server_dir = Path(server_dir)
    out = [Path(r) for r in (SCRIPTS_RECORD, ADDONS_RECORD) if (server_dir / r).is_file()]
    out += [rel for rel, _ in _walk(server_dir, Path(PANEL_DIR))]
    for top in SETTINGS_DIRS:
        folders: dict[tuple[str, ...], list[tuple[Path, int]]] = {}
        for rel, size in _walk(server_dir, Path(top)):
            # plugins/<plugin>/<folder>/…; what is right in the plugin's own is its settings.
            folders.setdefault(rel.parts[:3] if len(rel.parts) > 3 else (), []).append((rel, size))
        for folder, found in folders.items():
            if folder and sum(size for _, size in found) > MAX_FOLDER:
                print(f"{'/'.join(folder)} is left out of the backup: more than "
                      f"{MAX_FOLDER // 2**20} MB", file=sys.stderr)
                continue
            out += [rel for rel, _ in found]
    return sorted(out)


def copy(server_dir: Path, dest: Path) -> int:
    """Make `dest` hold those files and nothing else; how many there are."""
    server_dir, dest = Path(server_dir), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for rel in files(server_dir):
        src, there = server_dir / rel, dest / rel
        try:
            a = src.stat()
            b = there.stat() if there.is_file() else None
            if b is None or (a.st_size, a.st_mtime_ns) != (b.st_size, b.st_mtime_ns):
                there.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, there)
            wanted.add(rel)
        except FileNotFoundError:
            continue  # gone since it was listed
    for folder, _, names in os.walk(dest, topdown=False):
        for name in names:
            if (Path(folder) / name).relative_to(dest) not in wanted:
                os.unlink(Path(folder) / name)
        if Path(folder) != dest and not os.listdir(folder):
            os.rmdir(folder)
    return len(wanted)


def _rows(path: Path, key: str) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text())
        return {k: v for k, v in data[key].items() if isinstance(v, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def restore_plan(staged: Path, server_dir: Path, was: str,
                 now: str) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """What putting back a backup's `_extras`, unpacked at `staged`, does to
    the live files: (staged, live) pairs to put in place, and the live files
    that go. `was` and `now` are the world folder's name then and now.

    A setting the backup does not hold stays as it is; what the panel keeps
    about the world is put back exactly, all but the journal: what happened
    since the backup did happen, so only days that are missing come back. The
    two records are worked out here, into `staged`.
    """
    staged, server_dir = Path(staged), Path(server_dir)
    then = _rows(staged / SCRIPTS_RECORD, "scripts")
    for row in then.values():
        parts = Path(str(row.get("path") or "")).parts
        if parts[:1] == (was,):
            row["path"] = str(Path(now, *parts[1:]))
    # A script written since: its record goes, so the script does too. The
    # functions went with the world folder.
    gone = [Path(str(row.get("path") or "")) for key, row
            in _rows(server_dir / SCRIPTS_RECORD, "scripts").items() if key not in then]
    gone = [server_dir / rel for rel in gone
            if rel.parts[:3] == ("plugins", "Skript", "scripts") and rel.suffix == ".sk"
            and ".." not in rel.parts and (server_dir / rel).is_file()]
    # The jars and the resource packs stay as they are now, so their rows do;
    # a data pack is in the world folder.
    addons = {k: v for k, v in _rows(server_dir / ADDONS_RECORD, "installed").items()
              if v.get("kind") != "datapack"}
    for key, row in _rows(staged / ADDONS_RECORD, "installed").items():
        if row.get("kind") == "datapack":
            addons.setdefault(key, row)
    for name, key, rows in ((SCRIPTS_RECORD, "scripts", then),
                            (ADDONS_RECORD, "installed", addons)):
        if rows or (server_dir / name).is_file():
            (staged / name).write_text(json.dumps({key: rows}, indent=2, sort_keys=True))

    def kept_under(world: str) -> str:
        return re.sub(r"[^A-Za-z0-9._ -]", "_", world)  # as atlas.py names its folders

    pairs = []
    for path in sorted(staged.rglob("*")):
        rel = path.relative_to(staged)
        if path.is_symlink() or not path.is_file() or not belongs(rel):
            continue
        if rel.parts[:2] == JOURNAL and (server_dir / rel).exists():
            continue
        if rel.parts[:2] == (PANEL_DIR, "atlas") and rel.parts[2] == kept_under(was):
            rel = Path(PANEL_DIR, "atlas", kept_under(now), *rel.parts[3:])
        pairs.append((path, server_dir / rel))
    back = {live for _, live in pairs}
    gone += [server_dir / rel for rel, _ in _walk(server_dir, Path(PANEL_DIR))
             if rel.parts[:2] != JOURNAL and server_dir / rel not in back]
    return pairs, gone


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__.split("\n\n")[1].strip())
    print(copy(Path(sys.argv[1]), Path(sys.argv[2])))
