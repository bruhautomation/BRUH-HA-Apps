#!/usr/bin/env python3
"""How much memory the server can have on this machine, as it is now.

A 6 GB heap on a 16 GB host left about 320 MB for everything else, the kernel
ended Java with SIGKILL, and nothing said why (#585). The size of the machine
does not tell: what the other apps use does, and it changes while the server
runs. So one calculation is behind the panel's "Tune for my hardware"
(`suggested_mb`) and the warning on its Dashboard (`assess`), and the two never
name different numbers.

run.sh runs this at add-on start (the message goes to the log) and
stats-collector.py every few minutes; `check` writes
$MC_PANEL_STATE/memory-warning.json for the panel, or removes it. This only
WARNS: it never touches the stored option.

Inside an HA add-on /proc/meminfo reports the HOST's memory.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# What Home Assistant, the OS and the other apps are left of the whole machine.
RESERVE_MB = 2048
# A Java process takes more than its heap: threads, classes, network buffers
# and the garbage collector's own tables.
PROCESS_PER_HEAP = 1.2


def read_meminfo(path: str = "") -> dict:
    """{total, available, swap_used} in MB; {} when /proc/meminfo is unreadable."""
    found: dict[str, int] = {}
    try:
        with open(path or os.environ.get("MEMINFO_PATH", "/proc/meminfo")) as f:
            for line in f:
                name, _, rest = line.partition(":")
                if name in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                    found[name] = int(rest.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        return {}
    if not found.get("MemTotal"):
        return {}
    return {"total": found["MemTotal"], "available": found.get("MemAvailable", 0),
            "swap_used": max(0, found.get("SwapTotal", 0) - found.get("SwapFree", 0))}


def _java_kb(panel_state: Path) -> tuple[int, int]:
    """What the running server holds, in KB: in memory, and moved out to swap;
    (0, 0) when it is not running. Java is a child of server-launcher.sh, whose
    pid is in launcher.pid."""
    try:
        launcher = int((Path(panel_state) / "launcher.pid").read_text().strip())
    except (OSError, ValueError):
        return 0, 0
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines()
                          if ":" in line)
            if fields["Name"].strip() == "java" and int(fields["PPid"]) == launcher:
                rss, swap = (int(fields.get(k, "0 kB").split()[0])
                             for k in ("VmRSS", "VmSwap"))
                return rss, swap
        except (OSError, ValueError, KeyError, IndexError):
            continue  # a process that ended while it was read
    return 0, 0


def java_mb(panel_state: Path) -> int:
    """What the server would give back: its part of the memory and of the swap."""
    return sum(_java_kb(panel_state)) // 1024


def resident_mb(panel_state: Path) -> int:
    """What the server takes of this machine's memory now, for the Dashboard.
    Without the swap, as Home Assistant and BRUH Task Manager count an app."""
    return _java_kb(panel_state)[0] // 1024


def room_mb(mem: dict, java: int = 0) -> int:
    """The largest heap that fits beside what else runs on this machine now.

    What is free and what the server itself holds is the server's to have,
    less what was pushed out to swap for want of room, and less a tenth of the
    machine that stays free for what the other apps do next. (The server's own
    part of the swap is in both `java` and `swap_used`, so it counts once.)
    """
    spare = min(RESERVE_MB, max(512, mem["total"] // 10))
    return int((mem["available"] + java - mem["swap_used"] - spare) / PROCESS_PER_HEAP)


def suggested_mb(mem: dict, java: int = 0) -> int:
    """The heap to use here: by the size of the machine, since a large heap
    brings a home server little past 8 GB, and never more than there is room
    for. In whole steps of 256 MB, and at least 1024."""
    if not mem:
        return 2048
    left = max(mem["total"] - RESERVE_MB, 1024)
    for at_least, heap in ((16384, 8192), (8192, 6144), (6144, 4096), (4096, 3072), (3072, 2048)):
        if left >= at_least:
            break
    else:
        heap = left
    return max(1024, min(heap, room_mb(mem, java)) // 256 * 256)


def gb(mb: int) -> str:
    return f"{mb / 1024:.1f} GB"


def use_now(mem: dict) -> str:
    """The figures behind a number, for a person: what is free and in swap."""
    text = f"{gb(mem['available'])} of this machine's {gb(mem['total'])} is free"
    if mem["swap_used"] >= 512:
        text += f" and {gb(mem['swap_used'])} was moved out to swap"
    return text


def why(mem: dict, java: int = 0) -> str:
    """One or two sentences on where `suggested_mb` comes from."""
    if not mem:
        return "Could not read how much memory this machine has, so this is a safe 2 GB."
    text = use_now(mem) + (f", and the server holds {gb(java)}" if java else "")
    heap, room = suggested_mb(mem, java), room_mb(mem, java)
    if room < 1024:
        return text + f". That is hardly room for a server: {heap} MB is the least it runs with."
    if heap == room // 256 * 256:
        return text + f", so about {heap} MB fits beside everything else that runs here."
    return text + f". {heap} MB fits, and more would help a home server little."


def assess(memory_mb: int, mem: dict, java: int = 0) -> dict | None:
    """A warning dict when the heap does not fit this machine, else None."""
    if not mem:
        return None  # cannot tell; say nothing rather than guess
    room = room_mb(mem, java)
    if memory_mb <= room and mem["total"] - memory_mb >= RESERVE_MB:
        return None
    suggested = suggested_mb(mem, java)
    message = (f"The server is set to {memory_mb} MB of memory, which is more than fits "
               f"beside everything else that runs here: {use_now(mem)}. When memory runs "
               "out, the server can be stopped without warning.")
    if suggested < memory_mb:
        message += f" Tune for my hardware suggests {suggested} MB."
    return {"memory_mb": memory_mb, "host_total_mb": mem["total"],
            "host_available_mb": mem["available"], "room_mb": max(room, 0),
            "suggested_mb": suggested, "message": message}


def check(panel_state: Path, memory_mb: int) -> dict | None:
    """Assess the heap and put the answer where the panel's status reads it."""
    panel_state = Path(panel_state)
    warning = assess(memory_mb, read_meminfo(), java_mb(panel_state))
    out = panel_state / "memory-warning.json"
    try:
        if warning:
            panel_state.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            tmp.write_text(json.dumps(warning))
            tmp.replace(out)
        else:
            out.unlink(missing_ok=True)
    except OSError:
        pass  # at start the log line is the main channel
    return warning


def main() -> int:
    try:
        memory_mb = int(os.environ.get("MEMORY_MB", "2048"))
    except ValueError:
        return 0
    warning = check(Path(os.environ.get("MC_PANEL_STATE", "/data/panel")), memory_mb)
    if warning:
        print(warning["message"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
