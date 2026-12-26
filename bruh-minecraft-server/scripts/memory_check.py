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
import re
import sys
import time
from pathlib import Path

# What Home Assistant, the OS and the other apps are left of the whole machine.
RESERVE_MB = 2048
# A Java process takes more than its heap: threads, classes, network buffers
# and the garbage collector's own tables.
PROCESS_PER_HEAP = 1.2


# Swap that sits still is memory nobody needed: the kernel moved it out once
# and it stays there. Swap is pressure only while pages move in and out of it,
# at this many MB a minute or more.
SWAP_MOVING_MB_MIN = 8
SWAP_SAMPLE = "swap-sample.json"


def read_meminfo(path: str = "") -> dict:
    """{total, available, swap_used, swap_total} in MB; {} when /proc/meminfo
    is unreadable. `swap_moving` is added by `look`."""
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
            "swap_used": max(0, found.get("SwapTotal", 0) - found.get("SwapFree", 0)),
            "swap_total": found.get("SwapTotal", 0)}


def _swapped_pages(path: str = "") -> int | None:
    """Pages moved in from swap and out to it since the machine started."""
    try:
        with open(path or os.environ.get("VMSTAT_PATH", "/proc/vmstat")) as f:
            fields = dict(line.split()[:2] for line in f if line.startswith("pswp"))
        return int(fields["pswpin"]) + int(fields["pswpout"])
    except (OSError, ValueError, KeyError):
        return None


def swap_moving(panel_state: Path, now: float | None = None) -> bool:
    """Whether pages are moving in and out of swap: the counters against the
    last look (kept in panel_state), a few minutes back at most. Not known,
    as at the first look, is not moving."""
    now = time.time() if now is None else now
    pages = _swapped_pages()
    if pages is None:
        return False
    out = Path(panel_state) / SWAP_SAMPLE
    try:
        last = json.loads(out.read_text())
        age, moved = now - float(last["t"]), pages - int(last["pages"])
    except (OSError, ValueError, KeyError, TypeError):
        last, age, moved = {}, -1.0, 0  # no last look: this one is the first
    if 0 <= age < 10:
        return bool(last.get("moving"))  # looked at a moment ago
    page_mb = os.sysconf("SC_PAGE_SIZE") / 1048576 if hasattr(os, "sysconf") else 1 / 256
    moving = 0 < age <= 1800 and moved > 0 and moved * page_mb / (age / 60) >= SWAP_MOVING_MB_MIN
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{SWAP_SAMPLE}.{os.getpid()}")
        tmp.write_text(json.dumps({"t": now, "pages": pages, "moving": moving}))
        tmp.replace(out)
    except OSError:
        pass
    return moving


def _xmx_mb(cmdline: bytes) -> int:
    """The heap a Java command line asks for (-Xmx), in MB; 0 when it names none."""
    heap = 0
    for arg in cmdline.split(b"\0"):
        m = re.fullmatch(rb"-Xmx(\d+)([kKmMgG]?)", arg)
        if m:
            n, unit = int(m.group(1)), m.group(2).lower()
            heap = {b"k": n // 1024, b"m": n, b"g": n * 1024}.get(unit, n // 1048576)
    return heap


def server(panel_state: Path) -> dict:
    """The running server: what it holds of this machine's memory and of the
    swap (`held`, `in_memory`, MB) and the heap it was started with (`heap`);
    all 0 when it is not running. Java is a child of server-launcher.sh, whose
    pid is in launcher.pid."""
    none = {"held": 0, "in_memory": 0, "heap": 0}
    try:
        launcher = int((Path(panel_state) / "launcher.pid").read_text().strip())
    except (OSError, ValueError):
        return none
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines()
                          if ":" in line)
            if fields["Name"].strip() == "java" and int(fields["PPid"]) == launcher:
                rss, swap = (int(fields.get(k, "0 kB").split()[0])
                             for k in ("VmRSS", "VmSwap"))
                heap = _xmx_mb((status.parent / "cmdline").read_bytes())
                return {"held": (rss + swap) // 1024, "in_memory": rss // 1024,
                        # Without -Xmx, what it holds stands for its size.
                        "heap": heap or int((rss + swap) / 1024 / PROCESS_PER_HEAP)}
        except (OSError, ValueError, KeyError, IndexError):
            continue  # a process that ended while it was read
    return none


def resident_mb(panel_state: Path) -> int:
    """What the server takes of this machine's memory now, for the Dashboard.
    Without the swap, as Home Assistant and BRUH Task Manager count an app."""
    return server(panel_state)["in_memory"]


def look(panel_state: Path) -> tuple[dict, dict]:
    """This machine's memory as it is now (with `swap_moving`) and the server's."""
    mem = read_meminfo()
    if mem:
        mem["swap_moving"] = swap_moving(panel_state)
    return mem, server(panel_state)


def _pressure(mem: dict) -> int:
    """The swap that counts against the room: all of it while pages move."""
    return mem["swap_used"] if mem.get("swap_moving") else 0


def room_mb(mem: dict, srv: dict | None = None) -> int:
    """The largest heap that fits beside what else runs on this machine now.

    The running server's own memory is its to keep: it fits now, so the room
    is its heap and what more would fit in what is free, less a tenth of the
    machine that stays free for what the other apps do next, and less the
    swap while pages are moving in and out of it.
    """
    spare = min(RESERVE_MB, max(512, mem["total"] // 10))
    heap = (srv or {}).get("heap", 0)
    return int(heap + (mem["available"] - _pressure(mem) - spare) / PROCESS_PER_HEAP)


def suggested_mb(mem: dict, srv: dict | None = None) -> int:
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
    return max(1024, min(heap, room_mb(mem, srv)) // 256 * 256)


def gb(mb: int) -> str:
    return f"{mb / 1024:.1f} GB"


def use_now(mem: dict, srv: dict | None = None) -> str:
    """The figures behind a number, for a person: what is free, what the
    server holds, and the swap when pages are moving through it."""
    text = f"{gb(mem['available'])} of this machine's {gb(mem['total'])} is free"
    held = (srv or {}).get("in_memory", 0)
    if held:
        text += f", and the server holds {gb(held)}"
    if mem.get("swap_moving") and mem["swap_used"]:
        full = mem.get("swap_total") and mem["swap_used"] >= 0.9 * mem["swap_total"]
        text += ("; the swap is full and memory is moving in and out of it now" if full
                 else f"; memory is moving in and out of swap now ({gb(mem['swap_used'])} in it)")
    return text


def why(mem: dict, srv: dict | None = None) -> str:
    """One or two sentences on where `suggested_mb` comes from."""
    if not mem:
        return "Could not read how much memory this machine has, so this is a safe 2.0 GB."
    text = use_now(mem, srv)
    heap, room = suggested_mb(mem, srv), room_mb(mem, srv)
    if room < 1024:
        return text + f". That is hardly room for a server: {gb(heap)} is the least it runs with."
    if heap == room // 256 * 256:
        return text + f", so about {gb(heap)} fits beside everything else that runs here."
    return text + f". {gb(heap)} fits, and more would help a home server little."


def assess(memory_mb: int, mem: dict, srv: dict | None = None) -> dict | None:
    """A warning dict when the heap does not fit this machine, else None."""
    if not mem:
        return None  # cannot tell; say nothing rather than guess
    room = room_mb(mem, srv)
    if memory_mb <= room and mem["total"] - memory_mb >= RESERVE_MB:
        return None
    suggested = suggested_mb(mem, srv)
    message = (f"The server is set to {gb(memory_mb)} of memory, which is more than fits "
               f"beside everything else that runs here: {use_now(mem, srv)}. When memory "
               "runs out, the server can be stopped without warning.")
    if suggested < memory_mb:
        message += f" Tune for my hardware suggests {gb(suggested)}."
    return {"memory_mb": memory_mb, "host_total_mb": mem["total"],
            "host_available_mb": mem["available"], "room_mb": max(room, 0),
            "suggested_mb": suggested, "message": message}


def check(panel_state: Path, memory_mb: int) -> dict | None:
    """Assess the heap and put the answer where the panel's status reads it."""
    panel_state = Path(panel_state)
    warning = assess(memory_mb, *look(panel_state))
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
