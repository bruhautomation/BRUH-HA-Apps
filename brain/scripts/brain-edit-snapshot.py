#!/usr/bin/env python3
"""PreToolUse and PostToolUse hook: copy a file before Claude overwrites it,
and once more as Claude left it.

Registered against Write|Edit|NotebookEdit in /config/.claude/settings.local.json.
Claude Code pipes the tool call in as JSON on stdin; we copy the file's
CURRENT contents aside and append one line to an index, so `brain undo`
can put it back. The copy from after the edit is how an undo tells Claude's
text from what a person saved since, however soon after it they did.

This is the narrow replacement for the old git auto-backup. It records
only what Claude itself touched — not the whole of /config — and it lives
under /data, so it never pollutes the config directory or the Supervisor's
own backups.

The hook must never block an edit: any failure here exits 0 silently. A
missing snapshot costs an undo, a raised exception would cost the edit.

It does one more thing first, because it is the one hook that already sees
every edit before it lands: when the target is under /config and the claude
user cannot write it — Home Assistant's UI editors save automations.yaml,
scripts.yaml and scenes.yaml as root — it asks the panel to hand the file
back (`brain_own.ensure_writable`, the same route `brain own` uses). That
step fails open too: a panel that is down or refuses leaves the edit to meet
its own error, and costs at most a few seconds.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

JOURNAL_DIR = Path(os.environ.get("BRAIN_EDIT_JOURNAL", "/data/.brain/edits"))
SNAP_DIR = JOURNAL_DIR / "snapshots"
INDEX = JOURNAL_DIR / "index.jsonl"
# The ids of the edits that were made, one to a line. The index gets its line
# before a person is asked, so a line there may be of an edit they refused.
MADE = JOURNAL_DIR / "made.txt"

# Only /config is worth journalling — edits under /data or /tmp are the
# add-on's own scratch, and snapshotting them would balloon the journal.
WATCH_ROOTS = ("/config",)
# Never snapshot secrets, or files big enough to blow out the volume.
SKIP_NAMES = {"secrets.yaml"}
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_JOURNAL_BYTES = 256 * 1024 * 1024
# `edit_journal_days: 0` is documented as "disables the journal", and for a
# while it only disabled the PRUNE: every edit was still snapshotted and
# indexed, forever, with the size cap skipped too — the one setting that
# turned the journal into an unbounded one was the setting that said off.
# Zero means no snapshot and no index line; the cap runs whenever days > 0.
# The panel reads the same variable the same way (`automation_writer.
# JOURNAL_DAYS`): a copy older than this is gone, so it reads no further.
RETAIN_DAYS = int(os.environ.get("BRAIN_EDIT_JOURNAL_DAYS", "14") or 14)


def watched(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    if resolved.name in SKIP_NAMES:
        return False
    return any(str(resolved).startswith(root) for root in WATCH_ROOTS)


def taken_at(path: Path, mtime: float) -> float:
    """When a snapshot was taken: the stamp its name starts with.

    Never the copy's own mtime, which `copy2` carries over from the source.
    Read as an age, that deleted the copy of any file nobody had touched for
    RETAIN_DAYS in the very run that took it. `mtime` is only the answer for
    a file here that nothing of brAIn's named.
    """
    try:
        return float(path.name.split("-", 1)[0])
    except ValueError:
        return mtime


def prune() -> None:
    """Drop snapshots past the retention window, then oldest-first while the
    journal is over its size cap."""
    cutoff = time.time() - RETAIN_DAYS * 86400
    snaps = []
    for p in SNAP_DIR.glob("*"):
        try:
            st = p.stat()
        except OSError:
            continue
        taken = taken_at(p, st.st_mtime)
        if taken < cutoff:
            p.unlink(missing_ok=True)
        else:
            snaps.append((taken, st.st_size, p))

    total = sum(size for _, size, _ in snaps)
    for _, size, p in sorted(snaps):
        if total <= MAX_JOURNAL_BYTES:
            break
        p.unlink(missing_ok=True)
        total -= size


def make_writable(path: Path) -> None:
    """Ask the panel to hand the target to the claude user if this process
    cannot write it. Never raises and never blocks for long: the edit goes
    ahead whatever the answer (see `brain_own.ensure_writable`)."""
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.append(here)
        import brain_own
        brain_own.ensure_writable(path)
    except Exception:  # noqa: BLE001 — a hook must never break the edit
        pass


def note_after(path: Path, call: str) -> None:
    """Say that this edit was made, and copy the file as it left it beside the
    copy from before (`automation_writer.after_name` is the name the panel
    looks for). The copy can fail or be pruned: it is not what says so."""
    if RETAIN_DAYS <= 0 or not watched(path):
        return
    with MADE.open("a", encoding="utf-8") as fh:
        # On a line of its own whatever a full disk left of the one before.
        fh.write(f"\n{call}\n")
    with INDEX.open("rb") as fh:
        fh.seek(max(0, fh.seek(0, os.SEEK_END) - 65536))
        lines = fh.read().decode("utf-8", "replace").splitlines()
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("call") == call:
            if path.stat().st_size <= MAX_FILE_BYTES:
                before = entry.get("snapshot") \
                    or f"{entry['ts']:.6f}-created-{path.name}"
                # Whole or not at all: an undo takes it for what Claude left.
                part = SNAP_DIR / f"{entry['ts']:.6f}-{os.getpid()}.part"
                try:
                    shutil.copy2(path, part)
                    part.replace(SNAP_DIR / f"{before}.after")
                finally:
                    part.unlink(missing_ok=True)
            return


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0

    tool = str(payload.get("tool_name") or "")
    if tool not in ("Write", "Edit", "NotebookEdit", "MultiEdit"):
        return 0

    tool_input = payload.get("tool_input") or {}
    # NotebookEdit names its target notebook_path, not file_path — reading
    # only file_path meant notebook edits matched the hook and were never
    # snapshotted, so `brain undo` silently could not revert them.
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not raw:
        return 0
    path = Path(str(raw))
    call = "".join(str(payload.get("tool_use_id") or "").split())
    if payload.get("hook_event_name") == "PostToolUse":
        if call:
            note_after(path, call)
        return 0
    # Before the snapshot and before the journal's own early exits — the
    # journal switched off, a file it never snapshots — because a file
    # nobody journals still has to be writable for the edit to land.
    make_writable(path)
    if RETAIN_DAYS <= 0:
        # The journal is switched off: nothing is copied, nothing is
        # indexed, and `brain undo` has nothing to offer — which is what
        # the option's own description promises.
        return 0
    if not watched(path):
        return 0

    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.time()
    existed = path.is_file()
    snapshot = ""

    if existed:
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                return 0
            digest = hashlib.sha256(str(path).encode()).hexdigest()[:10]
            # Not whole seconds: two edits of one file inside a second would
            # share a name, and the second copy would replace the original.
            snapshot = f"{ts:.6f}-{digest}-{path.name}"
            shutil.copy2(path, SNAP_DIR / snapshot)
        except OSError:
            return 0

    entry = {
        "ts": ts,
        "path": str(path),
        "tool": tool,
        "snapshot": snapshot,
        # A brand-new file has nothing to restore — undo deletes it instead.
        "existed": existed,
    }
    if call:
        entry["call"] = call
    # Which face asked for the edit, so History › Changes brAIn made can
    # say "from the chat" or "from a fix" beside it. `brain undo` reads the
    # fields it knows and ignores this one.
    channel = _channel()
    if channel:
        entry["channel"] = channel
    # And which conversation, so it can be told if brAIn takes the edit back
    # by itself (`unfix.note_taken_back`).
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id") or ""))[:64]
    if session:
        entry["session"] = session
    # And who, for an edit a grown-up who can ask for anything asked for in
    # Minecraft (the listener's plain names; the MCP server's ledger reads
    # the same two).
    if channel == "minecraft_trusted":
        person = " ".join(re.sub(r"[^A-Za-z0-9 _.'-]", "",
                                 os.environ.get("BRAIN_MINECRAFT_PERSON", "")).split())[:40]
        if person:
            entry["by"] = {"person": person, "player": re.sub(
                r"[^A-Za-z0-9_.*]", "", os.environ.get("BRAIN_MINECRAFT_PLAYER", ""))[:17]}
    try:
        with INDEX.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        return 0

    prune()
    return 0


def _channel() -> str:
    """The channel this run was started on (`BRAIN_CHANNEL`, or voice for a
    voice launcher that sets only its access level) — the MCP server's own
    reading of the same variables, so a file edit and a service call from
    one run name the same face."""
    word = re.sub(r"[^a-z0-9_-]", "", os.environ.get("BRAIN_CHANNEL", "")
                  .strip().lower())[:32]
    if word:
        return word
    if os.environ.get("BRAIN_ASSIST_ACCESS") or "BRAIN_EXPOSED_ONLY" in os.environ:
        return "voice"
    return ""


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 — a hook must never break the edit
        sys.exit(0)
