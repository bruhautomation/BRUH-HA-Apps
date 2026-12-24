"""Where everything lives, and the two file helpers every module shares.

Three folders, three owners:

* ``/config/morph`` — the dashboard. Somebody's files, a git repository,
  edited by the person in Edit, by brAIn, and by a suggestion somebody
  approved. Handed to UID 1000 (the ``claude`` user in brAIn's container) so
  brAIn can edit it in place; only this service runs ``git`` in it.
* ``/config/.morph`` — the shared folder. The integration and this service
  talk through it, and the integration reads the mirrors in it directly so a
  dashboard load never waits on a round trip.
* ``/data/morph`` — Morph's own state in brAIn's ``/data``: settings, the
  learning store. (Morph was an add-on of its own until brAIn 4.0, and its
  old ``/data`` went with it.)

Every path reads an environment variable first so a test can point it at a
temporary directory.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path


def _p(var: str, default: str) -> Path:
    return Path(os.environ.get(var, default))


MORPH_DIR = _p("MORPH_DIR", "/config/morph")
SHARED = _p("MORPH_SHARED", "/config/.morph")
DATA = _p("MORPH_DATA", "/data/morph")
BRAIN_SHARED = _p("MORPH_BRAIN_SHARED", "/config/.brain")
# What a brAIn task is doing while it does it: one line per tool call,
# written by brAIn's brain-task-progress.sh hook (spelled the same there).
BRAIN_PROGRESS = BRAIN_SHARED / "task_progress"
DEFAULTS = _p("MORPH_DEFAULTS", str(Path(__file__).resolve().parent.parent / "defaults"))

DASHBOARD = MORPH_DIR / "dashboard.yaml"
AGENTS = MORPH_DIR / "AGENTS.md"
LEARNED = MORPH_DIR / "LEARNED.md"
CARDS_DIR = MORPH_DIR / "cards"
# Home Assistant dashboards brAIn may change (lovelace.py): the YAML kept in
# git, the mirror Core writes of what it holds, what this asks Core to save,
# and the hash both last agreed on.
DASHBOARDS_DIR = MORPH_DIR / "dashboards"
# Those Home Assistant no longer has.
ARCHIVE_DIR = MORPH_DIR / "archive"
TYPES_DIR = MORPH_DIR / "types"
THEMES_DIR = MORPH_DIR / "themes"
# Morph's own panel modules: the copy Home Assistant serves, which brAIn's
# run.sh deploys with the integration. brAIn reads them here to change one.
SHIPPED = _p("MORPH_SHIPPED", "/config/custom_components/brain/morph/frontend")

REQUESTS = SHARED / "requests"
RESPONSES = SHARED / "responses"
MIRROR = SHARED / "dashboard.json"
STATE = SHARED / "state.json"
CODE_STATE = SHARED / "code.json"
TELLS = SHARED / "tells"
# Pictures the panel took of what somebody held, written by the integration
# (`morph/shot`) and read by brAIn's Read tool — so readable by UID 1000.
SHOTS = SHARED / "shots"
LL_MIRROR = SHARED / "lovelace"
LL_APPLY = SHARED / "lovelace-apply"
USAGE = SHARED / "usage.jsonl"
ERRORS = SHARED / "errors.jsonl"
DEVLOOP_OUTBOX = SHARED / "devloop" / "outbox.json"
DEVLOOP_ACK = SHARED / "devloop" / "ack.json"
# brAIn's switches (brain/panel/features.py writes it, nothing here does).
FEATURES = BRAIN_SHARED / "features.json"

SETTINGS = DATA / "settings.json"
SUGGESTIONS = DATA / "suggestions.json"
OUTCOMES = DATA / "outcomes.jsonl"
LEARN_STATE = DATA / "learning.json"
LL_SYNC = DATA / "lovelace-sync.json"

# brAIn's own uid, so the files brAIn edits are files brAIn can write.
BRAIN_UID = int(os.environ.get("MORPH_BRAIN_UID", "1000"))


def read_json(path: Path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path: Path, data, *, indent: int | None = None) -> None:
    write_text(path, json.dumps(data, indent=indent, ensure_ascii=False,
                                sort_keys=indent is not None))


def write_json_if_changed(path: Path, data: dict) -> bool:
    """`write_json`, unless the file says this already. ``at`` at the top is
    when it was written, so it is no news on its own: every open dashboard
    reads a mirror again when the file moves. Answers whether it was
    written."""
    had = read_json(path)
    # Compared as JSON, which is what the file holds: a tuple is a list in it.
    if isinstance(had, dict) and {**had, "at": 0} == {**json.loads(json.dumps(data)), "at": 0}:
        return False
    write_json(path, data)
    return True


def _default_mode() -> int:
    """The mode an ordinary ``open(..., "w")`` would create, read per call."""
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


def write_text(path: Path, text: str) -> None:
    """Atomic against a reader AND a second writer: a unique scratch name in
    the target's own folder, then a rename. A name derived from the target
    is the same name for two writers, and one of them loses its write.
    ``.tmp`` is what git ignores here, should a stop leave it behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        try:
            st = os.stat(path)
            # codeql[py/overly-permissive-file] — this puts back the mode the file already had; tightening it would change who can read an existing file.
            os.chmod(tmp, st.st_mode & 0o7777)
            if os.geteuid() == 0:
                os.chown(tmp, st.st_uid, st.st_gid)
        except FileNotFoundError:
            # A new file gets what an ordinary open(..., "w") would have made
            # (mkstemp's 0600 would hide it from brAIn's claude user).
            os.chmod(tmp, _default_mode())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass  # the scratch file is already gone; the original error is the one to raise
        raise


# What a write is called until it is whole: ``.tmp`` here, the time in the
# integration (its `_write_json`), and in earlier releases eight characters here.
# Those can be a word somebody chose for a copy of their own, so one is only
# ours while it has the mode `mkstemp` gives, which nothing else here does.
_SCRATCH = re.compile(r"\.[^/]+\.(?:tmp|(?:[0-9]+\.)?[0-9]{15,})")
_OLD_SCRATCH = re.compile(r"\.[^/]+\.[a-z0-9_]{8}")


def tidy_scratch(*folders: Path) -> int:
    """Remove what a write cut off by a stop left behind, once it is an hour
    old. Answers how many."""
    n = 0
    for top in folders:
        for at, inside, names in os.walk(top):
            inside[:] = [d for d in inside if d != ".git"]
            for name in names:
                f = Path(at) / name
                try:
                    st = f.lstat()
                    ours = _SCRATCH.fullmatch(name) or (
                        _OLD_SCRATCH.fullmatch(name) and stat.S_IMODE(st.st_mode) == 0o600)
                    if ours and time.time() - st.st_mtime > 3600:
                        f.unlink()
                        n += 1
                except OSError:
                    continue  # gone already, or not ours to remove
    return n


def append_jsonl(path: Path, *rows: dict) -> None:
    """Add rows to a log that somebody else may be taking away to read
    (`take_jsonl`). The integration writes the same way
    (custom_components/brain/morph/websocket.py, `_append`): wait for the
    reader, then look whether the file held open is still the log, because
    a row written into the one already read is a row lost."""
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    for last in (False, False, False, False, True):
        with open(path, "a", encoding="utf-8") as f:
            _hold(f)
            try:
                if not last and os.fstat(f.fileno()).st_ino != os.stat(path).st_ino:
                    continue
            except FileNotFoundError:
                if not last:
                    continue
            f.write(text)
            return


def _hold(f) -> None:
    try:
        fcntl.flock(f, fcntl.LOCK_EX)
    except OSError:
        pass  # a file system without locks: the second look above still catches nearly all of it


def aside(path: Path) -> Path:
    return path.with_name(f".{path.name}.taken")


@contextlib.contextmanager
def take_jsonl(path: Path, limit: int = 20000):
    """The rows of a log, taken out of it: each is handed over once, and one
    added meanwhile is there the next time. The file is set aside under
    another name, so the next row starts a new one, and it goes only when
    the block ends without an error. One a stop left aside is handed over
    first, before the log is touched."""
    taken = aside(path)
    if not taken.exists():
        try:
            os.replace(path, taken)
        except FileNotFoundError:
            yield []
            return
    with open(taken, encoding="utf-8") as f:
        _hold(f)  # a row being written as it was set aside is finished first
    yield read_jsonl(taken, limit)
    taken.unlink(missing_ok=True)


def read_jsonl(path: Path, limit: int = 20000) -> list[dict]:
    out: list[dict] = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    out.append(row)
    except OSError:
        return []
    return out[-limit:]


def hand_to_brain(path: Path) -> None:
    """Give a file under /config/morph to brAIn's uid, so a Claude run can
    edit it in place. Never raises: ownership is a convenience, and brAIn's
    own edit hook hands an unwritable file back anyway."""
    if os.geteuid() != 0:
        return
    try:
        os.chown(path, BRAIN_UID, BRAIN_UID)
    except OSError:
        pass  # ownership is a convenience; brAIn's edit hook hands a file back anyway
