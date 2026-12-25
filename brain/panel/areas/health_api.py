"""The health verdict and the daemons it reads."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path

from aiohttp import web

import health

from areas.options import MEMORY_DIR

log = logging.getLogger("brain")

# The background processes run.sh starts, by the substring that identifies
# each in /proc/*/cmdline. The panel is the foreground process and the
# watchdog target, so "the panel is up" is implied by any answer at all —
# these are the siblings whose death is otherwise invisible: the add-on
# still shows "started", every tab still renders, and the first symptom is
# a queue quietly not draining days later.
# The heartbeat the assist worker pool rewrites every 30s (the same file the
# integration's "Assist healthy" sensor reads).
POOL_STATUS_FILE = Path(os.environ.get(
    "BRAIN_POOL_STATUS_FILE", "/config/.brain/cache/pool_status.json"))

# The longest `/api/health` waits for that roll-call. The Supervisor gives the
# answer ten seconds and restarts brAIn when two in a row do not come.
ROLLCALL_WAIT_S = 2

DAEMON_MARKS = {
    "ttyd": "ttyd",
    "usage_tracker": "usage-limits-tracker.py",
    "memory_consolidator": "brain-memory-consolidate.sh",
    "study_watcher": "brain-study-watcher.sh",
    "assist_worker_pool": "assist-worker-pool.py",
    "assist_listener": "assist-listener.sh",
    "automation_listener": "automation-listener.sh",
}


def _annotate_daemons(rollcall: dict, options: dict) -> dict:
    """The roll-call, with `not_used` on each daemon this configuration did
    not ask for — health's answer, worded for the Diagnostics list."""
    wanted = health.expected_daemons(options)
    for name, row in (rollcall or {}).items():
        if isinstance(row, dict):
            # What it does, which is what the list names it by.
            row["what"] = health.daemon_words(name)
        if isinstance(row, dict) and not row.get("running"):
            why = health.not_used_reason(name, options)
            if why:
                row["not_used"] = why
            # A daemon this configuration asked for and that is not there is
            # the one stopped state worth a different word.
            row["expected"] = name in wanted
    return rollcall


def _daemon_rollcall() -> dict:
    """Which background processes are actually alive right now.

    A /proc scan rather than pidfiles: run.sh restarts pieces, shells wrap
    scripts, and a pidfile is one more thing to go stale — where the
    process table is simply true. Descriptive, not judgemental: several of
    these are optional (a disabled terminal has no ttyd, classic assist
    mode has no pool), so "running: false" is a fact for `brain doctor` to
    interpret against the config, not an alarm by itself.
    """
    found: set[str] = set()
    try:
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                with open(f"/proc/{entry.name}/cmdline", "rb") as fh:
                    cmdline = fh.read().replace(b"\0", b" ").decode(
                        "utf-8", errors="replace")
            except OSError:
                continue
            for name, mark in DAEMON_MARKS.items():
                if mark in cmdline:
                    found.add(name)
    except OSError:
        return {}
    out: dict = {name: {"running": name in found} for name in DAEMON_MARKS}
    # The worker pool's heartbeat, by the file's mtime: a pool process in the
    # table is not a pool going round, and the heartbeat is written from its
    # main loop. `health._assist_daemon` judges the age; this only reads it.
    if out["assist_worker_pool"]["running"]:
        try:
            out["assist_worker_pool"]["heartbeat_age_s"] = int(max(
                0.0, time.time() - POOL_STATUS_FILE.stat().st_mtime))
        except OSError:
            # No heartbeat yet is a pool starting up (it writes one before
            # its first loop) — reported by the field's absence.
            pass
    # The consolidator's heartbeat: when a pass last landed. A running
    # process that never lands a pass is the failure the stale-queue check
    # exists for, and this is the same number, readable from one place.
    try:
        age_h = (time.time()
                 - (MEMORY_DIR / ".last_consolidated").stat().st_mtime) / 3600
        out["memory_consolidator"]["last_pass_hours_ago"] = round(age_h, 1)
    except OSError:
        # No marker file means no pass has ever landed — a real state on a
        # fresh install, reported by the field's absence rather than a fake
        # number.
        pass
    return out


async def h_health(request: web.Request) -> web.Response:
    """Liveness for the watchdog, readiness for whoever asks nicely.

    `ok` is the panel answering and NOTHING else — the Supervisor restarts
    the add-on when this endpoint fails, so folding a dead sibling into it
    would turn "the study watcher crashed" into a restart loop. The
    roll-call rides along for `brain doctor` and anyone curious, and is
    left out when it is late: it waits for a thread the rest of the panel
    uses too, and with every one of them busy the panel still answers.
    """
    payload: dict = {"ok": True}
    try:
        payload["daemons"] = await asyncio.wait_for(
            asyncio.to_thread(_daemon_rollcall), ROLLCALL_WAIT_S)
    except Exception as exc:  # noqa: BLE001 — liveness must never depend on it
        log.debug("daemon roll-call failed: %s", exc)
    return web.json_response(payload)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/health", h_health)
