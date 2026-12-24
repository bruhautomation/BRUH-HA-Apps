"""brAIn's own folder: leftovers removed and sizes measured, once a day.

Nothing used to look at `/data`. A cache could grow there for months and show
up only as a bigger backup, and the leftovers of finished processes were never
taken away: the two small files the Claude CLI writes for every process, the
throwaway profile a headless browser makes for itself, a hand-off to the
terminal nobody opened. `maybe_run` rides the scheduler's tick, does one pass
a day in a thread, and keeps what it found in one small file.

**The tidy is a closed list** (`_sweep`): a folder, the shape of the name in
it, and an age, and a thing in use is never old enough. `projects/` and
`.credentials.json` are on no line of it. Every folder is opened one step at
a time without following a link and every removal is made relative to that
open folder, because the panel is root and these folders belong to the user
Claude runs as: a link planted at `sessions` must not become a deletion
somewhere else.

**The first pass meets months of leftovers**, so one removes at most
`PASS_ENTRIES` and the next tick goes on; the measuring waits until the tidy
is through.

**A folder is named two levels down only where a program chose the name**
(`_label`): the tool folders under `.config`, `.cache` and `.local`, and the
dot folders of the home folder. What somebody saved from the terminal is
counted as `home`, because these names go into Diagnostics and a report.

**What each part of a backup weighs is read off the tar's own headers**
(`read_backup`). The Supervisor's answer carries a size for every app and it
is always 0 (its own source says so). The outer tar is not compressed and
lists its parts in the clear, encrypted or not, so nothing is unpacked: a few
hundred bytes per part, and only for a backup not read before.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import stat
import tarfile
import time
from pathlib import Path

import atomic_write
import browser_reaper
import numfmt

log = logging.getLogger("brain.data_upkeep")

DATA_DIR = os.environ.get("BRAIN_DATA_DIR", "/data")
STORE = os.environ.get("BRAIN_STORAGE_FILE", os.path.join(DATA_DIR, "storage.json"))

DAY_S = 86400
GB = 1024 ** 3
MB = 1024 ** 2

# A dead process's files are of no use to anybody; the day is for one that
# ended while something was still reading about it.
SESSION_AGE_S = DAY_S
SESSION_ENV_AGE_S = 7 * DAY_S
PROFILE_AGE_S = DAY_S
HANDOFF_AGE_S = DAY_S
# What one pass may remove, in files and folders.
PASS_ENTRIES = 5000
# After a pass that failed: not the next minute, and not tomorrow.
RETRY_S = 3600

HISTORY_DAYS = 30
# A folder smaller than this is not worth a line in a month of rows.
KEEP_BYTES = MB
LARGEST = 8
# A measurement older than this says nothing about today.
FRESH_S = 3 * DAY_S
# How much growth in a week is worth a word, here and in a backup.
GROWTH_BYTES = GB
BIG_FOLDER_BYTES = 2 * GB

BACKUPS_KEPT = 60
BACKUPS_PER_PASS = 20
# The largest `backup.json` that is read; a real one is a few kilobytes.
ABOUT_BYTES = 1024 * 1024

HOME = "home"
_TOOL_FOLDERS = (".config", ".cache", ".local")
_CLAUDE_FOLDERS = ((HOME, ".claude"), (".config", "claude"))
_PROFILE_FOLDERS = ((".config",), (".cache",), (HOME, ".config"), (HOME, ".cache"))
_SESSION_FILE = re.compile(r"(\d+)\..+")
_SESSION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_PROFILE = re.compile(r"scoped_dir\w+")
_HANDOFF = re.compile(r"terminal-handoff-.+\.json")

_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC

# When the next pass may look at the store again; the tick asks every minute.
_NEXT = [0.0]


# ---------------------------------------------------------------------------
# The tidy
# ---------------------------------------------------------------------------

class _Tally:
    """What one pass removed, and whether it had to stop."""

    def __init__(self, room: int):
        self.room = room
        self.files = 0
        self.bytes = 0
        self.kinds: dict[str, int] = {}
        self.more = False

    def full(self) -> bool:
        """Whether nothing more may go this pass (noted: there was more)."""
        if self.room <= 0:
            self.more = True
        return self.more

    def count(self, kind: str, entries: int, size: int) -> None:
        self.room -= entries
        self.files += entries
        self.bytes += size
        self.kinds[kind] = self.kinds.get(kind, 0) + 1


@contextlib.contextmanager
def _folder(root: str, *parts: str):
    """An open descriptor on a folder, reached without following a link; None
    when it is not there."""
    fd = None
    try:
        fd = os.open(root, _DIR)
        for part in parts:
            inner = os.open(part, _DIR, dir_fd=fd)
            os.close(fd)
            fd = inner
    except OSError:
        if fd is not None:
            os.close(fd)
            fd = None
    try:
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


def _entries(fd: int | None) -> list[tuple[str, os.stat_result]]:
    """Every (name, lstat) in an open folder."""
    out = []
    if fd is None:
        return out
    try:
        with os.scandir(fd) as found:
            for entry in found:
                with contextlib.suppress(OSError):
                    out.append((entry.name, entry.stat(follow_symlinks=False)))
    except OSError:
        pass
    return out


def _remove_file(fd: int, name: str, info, tally: _Tally, kind: str) -> None:
    try:
        os.unlink(name, dir_fd=fd)
    except OSError as exc:
        log.debug("could not remove %s: %s", name, exc)
        return
    tally.count(kind, 1, info.st_blocks * 512)


def _remove_tree(fd: int, name: str, tally: _Tally, kind: str) -> None:
    entries, size = 1, 0
    for _top, _dirs, files, inner in os.fwalk(name, dir_fd=fd):
        entries += len(files) + len(_dirs)
        for child in files:
            with contextlib.suppress(OSError):
                size += os.stat(child, dir_fd=inner,
                                follow_symlinks=False).st_blocks * 512
    shutil.rmtree(name, ignore_errors=True, dir_fd=fd)
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        tally.count(kind, entries, size)


def _session_id(fd: int, name: str) -> str:
    """The conversation a running process's file names, or ''."""
    try:
        with os.fdopen(os.open(name, _FILE, dir_fd=fd), "rb") as handle:
            return str(json.loads(handle.read(65536)).get("sessionId") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _sweep_sessions(root: str, procs: dict, now: float, tally: _Tally) -> None:
    """The CLI's per-process files, and a folder per conversation beside them
    (`session-env`), which stays while a running process names it."""
    for parts in _CLAUDE_FOLDERS:
        with _folder(root, *parts, "sessions") as fd:
            running, unread = set(), False
            dead = []
            for name, info in _entries(fd):
                match = _SESSION_FILE.fullmatch(name)
                if match is None or not stat.S_ISREG(info.st_mode):
                    continue
                if int(match[1]) not in procs:
                    dead.append((name, info))
                elif name.endswith(".json"):
                    session = _session_id(fd, name)
                    running.add(session)
                    unread = unread or not session
            for name, info in dead:
                if now - info.st_mtime < SESSION_AGE_S:
                    continue
                if tally.full():
                    return
                _remove_file(fd, name, info, tally, "sessions")
        if unread:
            continue
        with _folder(root, *parts, "session-env") as fd:
            for name, info in _entries(fd):
                if (not _SESSION_ID.fullmatch(name) or name in running
                        or not stat.S_ISDIR(info.st_mode)
                        or now - info.st_mtime < SESSION_ENV_AGE_S):
                    continue
                if tally.full():
                    return
                _remove_tree(fd, name, tally, "session_folders")


def _sweep_profiles(fd: int | None, depth: int, in_use: set, now: float,
                    tally: _Tally) -> None:
    for name, info in _entries(fd):
        if not stat.S_ISDIR(info.st_mode):
            continue
        if _PROFILE.fullmatch(name):
            if name in in_use or now - info.st_mtime < PROFILE_AGE_S:
                continue
            if tally.full():
                return
            _remove_tree(fd, name, tally, "browser_profiles")
        elif depth:
            try:
                inner = os.open(name, _DIR, dir_fd=fd)
            except OSError:
                continue
            try:
                _sweep_profiles(inner, depth - 1, in_use, now, tally)
            finally:
                os.close(inner)


def _sweep(root: str, now: float, *, proc_root: str = "/proc",
           room: int = PASS_ENTRIES) -> _Tally:
    """One pass of the tidy."""
    tally = _Tally(room)
    with _folder(root) as fd:
        for name, info in _entries(fd):
            if (_HANDOFF.fullmatch(name) and stat.S_ISREG(info.st_mode)
                    and now - info.st_mtime >= HANDOFF_AGE_S
                    and not tally.full()):
                _remove_file(fd, name, info, tally, "handoffs")
    procs = browser_reaper.processes(proc_root)
    if not procs:
        # Nothing can be called unused when the running ones cannot be read.
        return tally
    _sweep_sessions(root, procs, now, tally)
    in_use = browser_reaper.profiles_in_use(procs)
    if in_use is not None:
        for parts in _PROFILE_FOLDERS:
            with _folder(root, *parts) as fd:
                _sweep_profiles(fd, 2, in_use, now, tally)
    return tally


# ---------------------------------------------------------------------------
# The sizes
# ---------------------------------------------------------------------------

def _label(parts: tuple[str, ...]) -> str:
    """Which row of the measurement a folder's contents belong to; '' is the
    files directly in brAIn's folder."""
    if not parts:
        return ""
    if len(parts) > 1 and (parts[0] in _TOOL_FOLDERS
                           or parts[0] == HOME and parts[1].startswith(".")):
        return "/".join(parts[:2])
    return parts[0]


def measure(root: str) -> dict:
    """{"total", "folders": {label: bytes}}: what is really on the disk, each
    file once however many names it has, on this disk only."""
    device = os.lstat(root).st_dev
    seen: set = set()
    folders: dict[str, int] = {}
    todo: list[tuple[str, tuple[str, ...]]] = [(root, ())]
    while todo:
        path, parts = todo.pop()
        label = _label(parts)
        size = 0
        try:
            with os.scandir(path) as found:
                for entry in found:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if info.st_dev != device:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        todo.append((entry.path, (*parts, entry.name)))
                    elif info.st_nlink > 1:
                        if info.st_ino in seen:
                            continue
                        seen.add(info.st_ino)
                    size += info.st_blocks * 512
        except OSError:
            continue
        folders[label] = folders.get(label, 0) + size
    return {"total": sum(folders.values()), "folders": folders}


# ---------------------------------------------------------------------------
# The backups
# ---------------------------------------------------------------------------

def read_backup(path: str) -> dict | None:
    """What one backup holds and what each part weighs, or None when it is
    not a finished backup. Its list of contents is written last, so a tar
    without one is still being made."""
    parts: dict[str, int] = {}
    about = None
    try:
        with tarfile.open(path, "r:") as tar:
            for member in tar:
                name = member.name.removeprefix("./")
                if not member.isfile():
                    continue
                if name == "backup.json":
                    about = json.loads(tar.extractfile(member).read(ABOUT_BYTES))
                elif "/" not in name:
                    parts[re.sub(r"\.(?:tar(?:\.gz)?|tgz)$", "", name)] = member.size
    except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
        log.debug("could not read the backup %s: %s", path, exc)
        return None
    if not isinstance(about, dict) or not parts:
        return None
    names = {str(a.get("slug") or ""): str(a.get("name") or "")
             for a in about.get("addons") or [] if isinstance(a, dict)}
    names.update({str(f).replace("/", "_"): f"the {f} folder"
                  for f in about.get("folders") or []})
    names["homeassistant"] = "Home Assistant"
    core = about.get("homeassistant")
    return {
        "ts": _when(about.get("date")),
        "compressed": bool(about.get("compressed", True)),
        "history": not (isinstance(core, dict)
                        and core.get("exclude_database")),
        "parts": parts,
        "names": {k: v for k, v in names.items() if k in parts and v},
    }


def _when(value) -> float:
    from datetime import datetime  # noqa: PLC0415
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return 0.0


def _read_backups(folder: str, state: dict) -> None:
    """Add a row for each backup not read before, newest first."""
    rows = state["backups"]
    known = {r["file"] for r in rows}
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                with contextlib.suppress(OSError):
                    info = entry.stat(follow_symlinks=False)
                    if entry.name.endswith(".tar") and stat.S_ISREG(info.st_mode):
                        found.append((info.st_mtime, entry.path,
                                      f"{entry.name}:{info.st_size}"))
    except OSError:
        return
    unread = [f for f in sorted(found, reverse=True) if f[2] not in known]
    for mtime, path, key in unread[:BACKUPS_PER_PASS]:
        row = read_backup(path)
        if row is None:
            continue
        state["part_names"].update(row.pop("names"))
        rows.append({**row, "ts": row["ts"] or mtime, "file": key})
    rows.sort(key=lambda r: r["ts"])
    del rows[:-BACKUPS_KEPT]
    held = {key for r in rows for key in r["parts"]}
    state["part_names"] = {k: v for k, v in state["part_names"].items() if k in held}


def _made(key: str, row: dict) -> str:
    """A part of a backup and how it was made: only sizes made the same way
    can be compared."""
    return (key + ("" if row["compressed"] else ":plain")
            + ("" if key != "homeassistant" or row["history"] else ":no-history"))


def _alike(key: str, one: dict, other: dict) -> bool:
    return (key in one["parts"] and key in other["parts"]
            and _made(key, one) == _made(key, other))


def _part_change(key: str, newest: dict, rows: list[dict], since: float) -> tuple:
    """(bytes, days) a part grew since the last backup like this one made by
    `since`, or the first after it; (None, 0) with none to compare."""
    alike = [r for r in rows if r["ts"] < newest["ts"] and _alike(key, r, newest)]
    before = [r for r in alike if r["ts"] <= since]
    base = before[-1] if before else alike[0] if alike else None
    if base is None:
        return None, 0
    return (newest["parts"][key] - base["parts"][key],
            max(1, round((newest["ts"] - base["ts"]) / DAY_S)))


def backup_growth(told: dict, now: float | None = None) -> tuple[str, dict]:
    """The weekly report's sentence naming each part of the backups that grew
    by more than `GROWTH_BYTES`, or "", and what to hand in as ``told`` next
    time, kept only once that report is out.

    ``told`` is how large each part was when a report last named it, or when
    it was first seen: ``{_made: {"bytes", "ts"}}``. Growth is the newest size
    against that and nothing else, so it is said once whenever a backup was
    made or read and however many reports failed or were skipped, and slow
    growth adds up. ``ts`` is the backup it was last held against; it tells
    a part that shrank from one nothing newer has been read about.
    """
    now = time.time() if now is None else now
    state = load()
    parts: dict[str, dict[str, list[dict]]] = {}
    for row in state["backups"]:
        if row["ts"] <= now:
            for key in row["parts"]:
                parts.setdefault(key, {}).setdefault(_made(key, row), []).append(row)
    keep, grew = dict(told), []
    for key, made in parts.items():
        was = {how: told.get(how) or {"bytes": rows[0]["parts"][key], "ts": 0}
               for how, rows in made.items()}
        change, how = max((rows[-1]["parts"][key] - was[how]["bytes"], how)
                          for how, rows in made.items())
        newest = made[how][-1]
        if change > GROWTH_BYTES:
            # The last backup in which it was still about the size told.
            before = [r["ts"] for r in made[how][:-1]
                      if r["parts"][key] - was[how]["bytes"] <= change / 10]
            grew.append((change, newest["parts"][key], key,
                         max(1, round((newest["ts"] - before[-1]) / DAY_S))
                         if before else 0))
        for other, rows in made.items():
            ts, base = rows[-1]["ts"], was[other]
            grown = rows[-1]["parts"][key] - base["bytes"]
            if change > GROWTH_BYTES and ts < newest["ts"]:
                # Made another way and before all of this growth, which its
                # next backup shows again.
                grown = change
            elif 0 <= grown <= GROWTH_BYTES or ts == base["ts"]:
                grown = 0
            keep[other] = {"bytes": base["bytes"] + grown, "ts": ts}
    if not grew:
        return "", keep
    said = [f"{state['part_names'].get(key, key)} by {numfmt.size(change)}"
            + (f" in {numfmt.count(days, 'day')}" if days else "")
            + f" (now {numfmt.size(size)})"
            for change, size, key, days in sorted(grew, reverse=True)]
    return "The backups grew: " + (
        ", ".join(said[:-1]) + " and " if said[1:] else "") + said[-1] + ".", keep


# ---------------------------------------------------------------------------
# The store and its readers
# ---------------------------------------------------------------------------

def load() -> dict:
    """{"last", "swept", "rows", "backups", "part_names"}; never raises."""
    data = atomic_write.read_json(STORE)
    data = data if isinstance(data, dict) else {}
    return {
        "last": float(data.get("last") or 0),
        "swept": data.get("swept") if isinstance(data.get("swept"), dict) else {},
        "rows": [r for r in data.get("rows") or [] if isinstance(r, dict)],
        "backups": [r for r in data.get("backups") or [] if isinstance(r, dict)],
        "part_names": dict(data.get("part_names") or {}),
    }


def _base(rows: list[dict], days: int) -> dict | None:
    """The measurement the newest one is compared with: the oldest of the
    last `days`, None when the newest is the only one."""
    newest = rows[-1]
    past = [r for r in rows[:-1]
            if newest["ts"] - r["ts"] <= (days + 0.5) * DAY_S]
    return past[0] if past else None


def summary(now: float | None = None) -> dict:
    """What Diagnostics shows: the size, the largest folders and how each
    changed over up to `HISTORY_DAYS`, the last tidy, and the newest backup."""
    now = time.time() if now is None else now
    state = load()
    out: dict = {"swept": state["swept"]}
    rows = state["rows"]
    if rows:
        newest, base = rows[-1], _base(rows, HISTORY_DAYS)
        largest = sorted(newest["folders"].items(), key=lambda kv: -kv[1])
        out.update({
            "measured_at": int(newest["ts"]),
            "total_bytes": newest["total"],
            "change_bytes": newest["total"] - base["total"] if base else None,
            "change_days": round((newest["ts"] - base["ts"]) / DAY_S) if base else 0,
            "folders": [
                {"folder": name, "bytes": size,
                 "change_bytes": (size - base["folders"].get(name, 0)
                                  if base else None)}
                for name, size in largest[:LARGEST]],
        })
    backups = [r for r in state["backups"] if r["ts"] <= now]
    if backups:
        newest = backups[-1]
        parts = []
        for key, size in sorted(newest["parts"].items(),
                                key=lambda kv: -kv[1])[:LARGEST]:
            change, days = _part_change(key, newest, backups,
                                        newest["ts"] - HISTORY_DAYS * DAY_S)
            parts.append({"part": state["part_names"].get(key, key),
                          "bytes": size, "change_bytes": change,
                          "change_days": days})
        out["backup"] = {"made_at": int(newest["ts"]),
                         "total_bytes": sum(newest["parts"].values()),
                         "parts": parts}
    return out


def for_checks(now: float | None = None) -> dict | None:
    """What `sys.brain_disk` reads: {} before the first measurement, None
    when the last one is too old to say anything about today."""
    now = time.time() if now is None else now
    rows = load()["rows"]
    if not rows:
        return {}
    newest = rows[-1]
    if now - newest["ts"] > FRESH_S:
        return None
    base = _base(rows, 7)
    folders = newest["folders"]
    grown = {k: v - base["folders"].get(k, 0) for k, v in folders.items()} \
        if base else {}
    largest = max(folders, key=folders.get, default="")
    fastest = max(grown, key=grown.get, default="")
    return {"total": newest["total"],
            "largest": largest, "largest_bytes": folders.get(largest, 0),
            "grown": fastest, "grown_by": grown.get(fastest, 0),
            "grown_bytes": folders.get(fastest, 0)}


# ---------------------------------------------------------------------------
# The pass
# ---------------------------------------------------------------------------

def _run(root: str, now: float, *, proc_root: str = "/proc",
         backup_dir: str = "", room: int = PASS_ENTRIES) -> bool:
    """One pass; True when it finished the day, False when the tidy has more
    to remove and goes on next time."""
    state = load()
    tally = _sweep(root, now, proc_root=proc_root, room=room)
    before = state["swept"] if state["swept"].get("more") else {}
    kinds = dict(before.get("kinds") or {})
    for kind, count in tally.kinds.items():
        kinds[kind] = kinds.get(kind, 0) + count
    state["swept"] = {"at": int(now), "more": tally.more, "kinds": kinds,
                      "files": int(before.get("files") or 0) + tally.files,
                      "bytes": int(before.get("bytes") or 0) + tally.bytes}
    if tally.files:
        log.info("removed %d leftover file(s) from brAIn's folder, %s%s",
                 tally.files, numfmt.size(tally.bytes),
                 "; more next minute" if tally.more else "")
    if not tally.more:
        sizes = measure(root)
        state["rows"] = [r for r in state["rows"] if r["ts"] < now]
        state["rows"].append({
            "ts": int(now), "total": sizes["total"],
            "folders": {k: v for k, v in sizes["folders"].items()
                        if v >= KEEP_BYTES}})
        del state["rows"][:-(HISTORY_DAYS + 1)]
        if backup_dir:
            _read_backups(backup_dir, state)
        state["last"] = now
    atomic_write.write_json(Path(STORE), state)
    return not tally.more


def maybe_run(now: float | None = None) -> bool | None:
    """The day's pass when it is due, and only inside the add-on; None when
    it was not. Never raises: it rides the scheduler's tick."""
    if not browser_reaper.in_addon():
        return None
    now = time.time() if now is None else now
    if now < _NEXT[0]:
        return None
    try:
        last = load()["last"]
        # A clock that went back must not put the next pass off for months.
        if 0 <= now - last < DAY_S:
            _NEXT[0] = last + DAY_S
            return None
        return _run(DATA_DIR, now, backup_dir=os.environ.get("BACKUP_DIR", ""))
    except Exception as exc:  # noqa: BLE001 — upkeep is never the tick
        _NEXT[0] = now + RETRY_S
        log.warning("the daily tidy of brAIn's folder failed: %s", exc)
        return None
