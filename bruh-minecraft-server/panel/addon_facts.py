"""What the add-on list cannot read off the folders alone.

Three things about a world's add-ons are known elsewhere: whether the world
itself has a data pack switched off (the game's own `datapack disable` leaves
the pack in its folder), how much room a plugin's data takes, and what a
plugin complained about in the server's log since the server started. Each
answers "not known" (None, or no entry) rather than guessing, and the list
then says what it said without it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# `[file/My Pack.zip (world)]`, as `datapack list` writes one.
_LISTED = re.compile(r"\[(.+?) \([^()\[\]]*\)\](?=, |\s*$)")
_LOG_LINE = re.compile(r"^\[[^\]]*\] \[[^\]]*/(?:WARN|ERROR)\]: (.*)$")
_TAG = re.compile(r"^\[([^\[\]]{1,80})\]\s*(.*)$")
_COLOURS = re.compile(r"\x1b\[[0-9;]*m|§.")
LOG_LINE_MAX = 200
UNTAGGED_MAX = 200


def enabled_packs(reply: str) -> set[str] | None:
    """The packs `datapack list enabled` names (`vanilla`, `file/x`), or None
    when the answer is not that list, or not all of it."""
    count = re.search(r"(\d+) data pack", reply or "")
    if not count:
        return None
    names = _LISTED.findall(reply[count.end():])
    return set(names) if len(names) == int(count.group(1)) else None


def disabled_in_save(level_dat: Path, read_nbt) -> set[str] | None:
    """The packs the saved world keeps switched off, for a server that is not
    there to ask. `read_nbt` is mcmap.read_nbt_file."""
    try:
        packs = read_nbt(level_dat)["Data"]["DataPacks"]
        return {str(n) for n in packs.get("Disabled") or []}
    except Exception:  # noqa: BLE001 — no save yet, or one this reader does not know
        return None


def packs_off(folder: Path, level_dat: Path, reply: str | None, read_nbt) -> set[str]:
    """The packs in `folder` that this world has switched off, by file name.

    Only what is in the folder now: a pack put there after the server was
    asked is not one it has switched off.
    """
    try:
        there = {p.name for p in Path(folder).iterdir()}
    except OSError:
        return set()
    enabled = enabled_packs(reply) if reply else None
    if enabled is not None:
        return {n for n in there if f"file/{n}" not in enabled}
    disabled = disabled_in_save(level_dat, read_nbt) or set()
    return {n for n in there if f"file/{n}" in disabled}


def folder_bytes(folder: Path) -> int:
    total = 0
    stack = [str(folder)]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def data_sizes(server_dir: Path, worlds: set[str], ident) -> dict[str, int]:
    """Bytes of data per plugin, by `ident(its name)`: its folder in plugins/,
    and one of the same name beside it, where a map plugin keeps its tiles."""
    sizes: dict[str, int] = {}
    skip = worlds | {"plugins", "mods", "logs", "libraries", "versions", "cache", "config"}
    for root, left_out in ((Path(server_dir) / "plugins", None), (Path(server_dir), skip)):
        try:
            folders = [p for p in root.iterdir() if p.is_dir() and not p.is_symlink()
                       and not p.name.startswith(".") and p.name not in (left_out or ())]
        except OSError:
            continue
        for folder in folders:
            key = ident(folder.name)
            if left_out is None or key in sizes:
                sizes[key] = sizes.get(key, 0) + folder_bytes(folder)
    return sizes


class LogComplaints:
    """The WARN and ERROR lines in logs/latest.log, by who wrote them.

    The server starts that file afresh each time it starts, so what is in it
    is what happened since. It is read on from where the last look ended.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self._file: tuple[int, int] = (0, 0)
        self._reset()

    def _reset(self) -> None:
        self._at = 0
        self.tagged: dict[str, dict] = {}
        self.untagged: list[str] = []

    def read(self) -> None:
        try:
            with open(self.path, "rb") as fh:
                info = os.fstat(fh.fileno())
                if self._file != (info.st_dev, info.st_ino) or info.st_size < self._at:
                    self._reset()
                    self._file = (info.st_dev, info.st_ino)
                fh.seek(self._at)
                for raw in fh:
                    if not raw.endswith(b"\n"):
                        break  # still being written
                    self._at += len(raw)
                    if b"/WARN]" in raw or b"/ERROR]" in raw:
                        self._line(raw.decode("utf-8", "replace"))
        except OSError:
            self._reset()

    def _line(self, text: str) -> None:
        found = _LOG_LINE.match(_COLOURS.sub("", text).rstrip())
        if not found:
            return
        message = found.group(1).strip()
        tag = _TAG.match(message)
        if tag and tag.group(2):
            row = self.tagged.setdefault(tag.group(1).lower(),
                                         {"line": _short(tag.group(2)), "count": 0})
            row["count"] += 1
        elif message and len(self.untagged) < UNTAGGED_MAX:
            self.untagged.append(message)

    def about(self, name: str, version: str, file: str) -> dict:
        """The first thing this plugin complained about and how many lines
        there are, {} for none. First, because what is wrong with a plugin is
        said when it loads and what follows comes of it. The server's own
        lines about it name the jar, or the plugin with its version."""
        row = dict(self.tagged.get(name.lower()) or {})
        marks = [m for m in (file, f"{name} v{version}" if name and version else "") if m]
        own = [m for m in self.untagged if any(mark in m for mark in marks)]
        if own:
            row = {"line": row.get("line") or _short(own[0]),
                   "count": row.get("count", 0) + len(own)}
        return row


def _short(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= LOG_LINE_MAX else text[:LOG_LINE_MAX - 1].rstrip() + "…"
