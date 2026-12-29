"""What the add-on list cannot read off the folders alone.

Three things about a world's add-ons are known elsewhere: whether the world
itself has a data pack switched off (the game's own `datapack disable` leaves
the pack in its folder), how much room a plugin's data takes, and what a
plugin complained about on the server's console since the server started. Each
answers "not known" (None, or no entry) rather than guessing, and the list
then says what it said without it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# `[file/My Pack.zip (world)]`, as `datapack list` writes one.
_LISTED = re.compile(r"\[(.+?) \([^()\[\]]*\)\](?=, |\s*$)")
# Paper's console writes `[12:34:56 WARN]: `, vanilla's `[12:34:56] [Server
# thread/WARN]: `, and Fabric's puts ` (Mod)` before the colon.
_LOG_LINE = re.compile(r"^\[[^\]]*(?:\] \[[^\]]*/| )(?:WARN|ERROR)\](?: \([^)]*\))?: (.*)$")
_TAG = re.compile(r"^\[([^\[\]]{1,80})\]\s*(.*)$")
_COLOURS = re.compile(r"\x1b\[[0-9;]*m|§.")
# How a plugin says that something was not saved: a failure, and saving, which
# is a verb here ("failed to load save data" is not one). Its settings are not
# its records; a folder called config in a path is no setting.
_KEPT = r"(?:saved|written|inserted|stored)"
_FAILED = re.compile(r"\b(?:errors?|fail(?:s|ed|ing|ures?)?|unable|cannot|can't|couldn't|could not|not "
                     + _KEPT + r")\b", re.I)
_SAVING = re.compile(r"\b(?:(?:to|on|not|cannot|can't|couldn't|during) (?:save|write|insert|store)"
                     r"|(?:sav|writ|insert|stor)ing|(?:be|been|not) " + _KEPT
                     + r"|(?:save|write|insert) (?:errors?|failed|failure))\b", re.I)
_SETTINGS = re.compile(r"(?<!/)\b(?:config(?:uration)?s?|settings?|options?|ya?ml)\b(?!/)", re.I)
LOG_LINE_MAX = 200
# How many different lines of one plugin are kept to be read; all are counted.
LOG_LINES_KEPT = 20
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


def _save_failed(message: str) -> bool:
    """Whether this line says that records were not saved. Read a clause at a
    time: a failure and a save in two of them are two different things."""
    return any(_FAILED.search(c) and _SAVING.search(c) and not _SETTINGS.search(c)
               for c in re.split(r"[:.;] ", message))


class LogComplaints:
    """The WARN and ERROR lines on the server's console since it was launched,
    by who wrote them.

    Read off the launcher's console.log, which it empties each time it starts
    the server, and never logs/latest.log: the server begins that one again at
    midnight, and for the first seconds of a run it is still the last run's.
    It is read on from where the last look ended.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self._launch: float | None = None
        self._reset()

    def _reset(self) -> None:
        self._at = 0
        self.tagged: dict[str, dict] = {}
        self.untagged: list[str] = []

    def read(self, started: float | None) -> None:
        """`started` is when the server was launched, None while it is
        stopped: what the last run said stands until there is another one."""
        if started and started != self._launch:
            self._reset()
            self._launch = started
        try:
            with open(self.path, "rb") as fh:
                if os.fstat(fh.fileno()).st_size < self._at:
                    self._at = 0  # emptied for a launch that is about to be seen
                fh.seek(self._at)
                for raw in fh:
                    if not raw.endswith(b"\n"):
                        break  # still being written
                    self._at += len(raw)
                    if b"WARN]" in raw or b"ERROR]" in raw:
                        self._line(raw.decode("utf-8", "replace"))
        except OSError:
            pass  # nothing to read now; what was read still happened

    def _line(self, text: str) -> None:
        found = _LOG_LINE.match(_COLOURS.sub("", text).rstrip())
        if not found:
            return
        message = found.group(1).strip()
        tag = _TAG.match(message)
        if tag and tag.group(2):
            row = self.tagged.setdefault(tag.group(1).lower(),
                                         {"lines": {}, "count": 0, "unsaved": False})
            _keep(row["lines"], _short(tag.group(2)))
            row["count"] += 1
            row["unsaved"] = row["unsaved"] or _save_failed(tag.group(2))
        elif message and len(self.untagged) < UNTAGGED_MAX:
            self.untagged.append(message)

    def about(self, name: str, version: str, file: str) -> dict:
        """What this plugin complained about (`lines`, each with how often,
        oldest first), how many lines there are, and whether one of its own
        says its records were not saved (`unsaved`); {} for none. Oldest
        first, because what is wrong with a plugin is said when it loads and
        what follows comes of it. The server's own lines about it name the
        jar, or the plugin with its version."""
        row = dict(self.tagged.get(name.lower()) or {})
        marks = [m for m in (file, f"{name} v{version}" if name and version else "") if m]
        own = [m for m in self.untagged if any(mark in m for mark in marks)]
        if own:
            row = {**row, "lines": dict(row.get("lines") or {}),
                   "count": row.get("count", 0) + len(own)}
            for m in own:
                _keep(row["lines"], _short(m))
        return row


def _keep(lines: dict[str, int], line: str) -> None:
    if line in lines or len(lines) < LOG_LINES_KEPT:
        lines[line] = lines.get(line, 0) + 1


def _short(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= LOG_LINE_MAX else text[:LOG_LINE_MAX - 1].rstrip() + "…"
