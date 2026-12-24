"""The action ledger's file: every service call brAIn makes, one JSON line each.

Three processes write it (the MCP server under the claude user, the panel
and its overnight repairs as root) and the panel reads it, so the file has
one module and both halves import it: `ha_mcp_server.record_action` and
`typed_fix.append_ledger` write through `append`, `actions.read_ledger`
reads through `read`.

**A call is two lines.** The first is written before the call goes out, so
one that is interrupted still leaves its row; the second says how it ended
and names the first by its stamp (`of`). `read` joins them, and a row whose
second line never came has no `outcome`: nobody knows, and History says so.
A command typed into a shell is one line for the same reason (`shell_calls`).

**What brAIn does in Minecraft has an allowance of its own.** A day of play
is thousands of commands, and with one allowance for everything it pushed
out what brAIn had done in the house.

**A trim never loses a line.** It replaces the file whole, under a lock
every writer takes, and a writer whose file was replaced while it waited
opens the new one.
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time

try:
    import fcntl
except ImportError:  # not on this platform: written as it was before the lock
    fcntl = None

# Roughly a fortnight of a busy house, and of a busy game. Past the two
# together (and some room, so a trim is rare) the file is trimmed.
HOUSE_MAX_BYTES = 2 * 1024 * 1024
GAME_MAX_BYTES = 1024 * 1024
ROOM_BYTES = 512 * 1024
# How long a command given in the game is kept: what History reaches back.
GAME_DAYS = 30
# How long a writer waits for a trim. A line written without the lock may be
# lost to that trim; a call held up for it is somebody waiting on a light.
LOCK_WAIT_S = 2.0
MAX_WHY = 200
MAX_CHANGED = 60

# A service Home Assistant says only answers (`SupportsResponse.ONLY`) is a
# question, and a question gets no row. Some of brAIn's own and its sister
# apps' say otherwise than they behave: these act,
ACTS_THOUGH_IT_ONLY_ANSWERS = frozenset({
    ("brain", "minecraft_job"), ("bruh_bambu", "add_part"),
    ("bruh_bambu", "design_part"), ("bruh_bambu", "print_part"),
    ("bruh_minecraft", "companion_handover"),
})
# and these only read, though they may be called without asking for an answer.
READS = frozenset(("brain", service) for service in (
    "find_orphaned_references", "get_energy_prefs", "list_backups",
    "list_holds", "list_repairs", "list_thread_datasets", "list_users"))
# The two of a Minecraft job's reports that are the job reading its own notes.
JOB_READS = ("list", "inbox")


def only_reads(domain: str, service: str, data=None,
               answers_only: bool = False) -> bool:
    """Whether a call changes nothing, so it is no action of brAIn's.
    ``answers_only`` is what Home Assistant declares of the service."""
    call = (domain, service)
    if call == ("brain", "minecraft_job"):
        return isinstance(data, dict) and data.get("action") in JOB_READS
    return call in READS or (
        answers_only and call not in ACTS_THOUGH_IT_ONLY_ANSWERS)


def is_game(row: dict) -> bool:
    """Whether a call was made in the Minecraft world, not in the house."""
    return (row.get("domain") == "bruh_minecraft"
            or (row.get("domain"), row.get("service"))
            == ("brain", "minecraft_job"))


@contextlib.contextmanager
def _locked(fd: int):
    """The file's lock for as long as the block runs, or no lock where the
    filesystem has none or a trim holds it past `LOCK_WAIT_S`."""
    held = False
    deadline = time.monotonic() + LOCK_WAIT_S
    while fcntl is not None and not held:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        except OSError:
            break
    try:
        yield held
    finally:
        if held:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)


def _open(path: str) -> int:
    """The ledger, open for appending. One this makes belongs to whoever
    owns its folder: root makes it first on some houses, and the claude
    user, who writes most of it, could then never add a line."""
    fresh = not os.path.exists(path)
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
    if fresh and os.geteuid() == 0:
        with contextlib.suppress(OSError):
            folder = os.stat(os.path.dirname(path) or ".")
            os.fchown(fd, folder.st_uid, folder.st_gid)
    return fd


def append(path: str, row: dict) -> bool:
    """Add one line. Never raises: accounting must not fail the call it is
    accounting for. Never makes the folder either (run.sh does): a writer
    that did grew one on every machine the tests ran on."""
    try:
        if not os.path.isdir(os.path.dirname(path) or "."):
            return False
        line = (json.dumps(row) + "\n").encode("utf-8")
        for _try in range(5):
            fd = _open(path)
            try:
                with _locked(fd):
                    if not _same_file(fd, path):
                        continue        # trimmed while this waited
                    os.write(fd, line)
                    # Never on a call's first line: the call waits for it.
                    if "outcome" in row and os.fstat(fd).st_size > (
                            HOUSE_MAX_BYTES + GAME_MAX_BYTES + ROOM_BYTES):
                        _trim(fd, path)
                    return True
            finally:
                os.close(fd)
    except (OSError, TypeError, ValueError):
        pass
    return False


def _same_file(fd: int, path: str) -> bool:
    try:
        return os.path.samestat(os.fstat(fd), os.stat(path))
    except OSError:
        return False


def ended(path: str, call: dict, result=None, why: str = "") -> None:
    """How ``call`` (a row `append` wrote) ended, from what Home Assistant
    answered: ``failed`` with its reason, ``late`` when no answer came in
    time (it may still be running), else ``ok``, with the entities that
    changed under it and that it did not name, where the answer lists them:
    a room, a scene or a group is turned into what was in it."""
    late = isinstance(result, dict) and bool(result.get("timed_out"))
    said = result.get("response") if isinstance(result, dict) else None
    for answer in (result, said):
        if not why and isinstance(answer, dict) and answer.get("error"):
            why = str(answer["error"])
    row = {"ts": time.time(), "of": call.get("ts"),
           "outcome": "late" if late else "failed" if why else "ok"}
    if why and not late:
        row["why"] = " ".join(why.split())[:MAX_WHY]
    if isinstance(result, list):
        named = set(call.get("entities") or ())
        changed = [str(st["entity_id"]) for st in result
                   if isinstance(st, dict) and st.get("entity_id")
                   and st["entity_id"] not in named]
        if changed:
            row["changed"] = changed[:MAX_CHANGED]
    append(path, row)


def _rows(lines):
    """(line, row) for every line that is one; a line cut short by a process
    that was killed is skipped."""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            yield line, row


def read(path: str) -> list[dict]:
    """Every call in the file, oldest first as written, each with how it
    ended (`outcome`, `why`, `changed`) where that is known. Empty when
    there is no file: brAIn has not acted."""
    calls: list[dict] = []
    by_ts: dict[str, dict] = {}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for _line, row in _rows(fh):
                if "of" in row:
                    call = by_ts.get(str(row["of"]))
                    if call is not None:
                        call.update({k: row[k] for k in
                                     ("outcome", "why", "changed") if k in row})
                    continue
                calls.append(row)
                by_ts[str(row.get("ts"))] = row
    except OSError:
        return []
    return calls


def _trim(fd: int, path: str) -> None:
    """Leave the newest of the house's calls and of the game's, each within
    its own allowance, a call with its second line or not at all."""
    with open(os.dup(fd), "r", encoding="utf-8", errors="replace") as fh:
        fh.seek(0)
        lines = list(_rows(fh))
    game_of = {str(row.get("ts")): is_game(row) for _line, row in lines
               if "of" not in row}
    left = {True: GAME_MAX_BYTES, False: HOUSE_MAX_BYTES}
    sizes = {True: 0, False: 0}
    for line, row in lines:
        sizes[bool(game_of.get(str(row.get("of", row.get("ts")))))] += len(line) + 1
    for game in left:
        if sizes[game] > left[game]:
            left[game] = left[game] * 3 // 4    # room for the next while
    oldest = time.time() - GAME_DAYS * 86400
    kept: list[str] = []
    seconds: dict[str, str] = {}
    for line, row in reversed(lines):
        if "of" in row:
            # A call looked at again later has two, and the newest one holds.
            seconds.setdefault(str(row["of"]), line)
            continue
        game = is_game(row)
        second = seconds.get(str(row.get("ts")))
        pair = [line, second] if second else [line]
        left[game] -= sum(len(part) + 1 for part in pair)
        # Past its allowance once, so is everything older of its kind.
        if left[game] >= 0 and not (game and _number(row.get("ts")) < oldest):
            kept.extend(reversed(pair))
    kept.reverse()
    held = os.fstat(fd)
    tmp_fd, tmp = tempfile.mkstemp(prefix=".actions-", suffix=".tmp",
                                   dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write("".join(line + "\n" for line in kept))
            with contextlib.suppress(OSError):
                os.fchown(fh.fileno(), held.st_uid, held.st_gid)
            os.fchmod(fh.fileno(), held.st_mode & 0o777)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0
