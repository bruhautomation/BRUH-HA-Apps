"""The whole machine: CPU, memory, swap, load and uptime.

/proc/stat, /proc/meminfo, /proc/vmstat, /proc/loadavg and /proc/uptime are
not namespaced, so these are the HOST's figures at every level — Level 1
included, with Protection mode on.

**How full swap is says nothing on its own.** Full swap that nothing touches
is memory put aside once and not asked for since; full swap that is read back
all the time is a machine short of memory. So the verdict (`swap_state`,
`swap_says`) is judged from how much memory is free and how fast memory comes
back from swap, both averaged over the last few minutes: one reading would
turn it on and off all day.
"""
from __future__ import annotations

import os
import time
from collections import deque

WINDOW_S = 300.0        # what the verdict is averaged over
MIN_WINDOW_S = 60.0     # and the least of it that is enough to say anything
LOW_FREE = 10.0         # percent of memory free: under this it is short
ROOMY_FREE = 50.0       # with this much free, reading back is not a shortage
BUSY_RATE = 1048576.0   # bytes a second that count as swap being used
NEARLY_FULL = 90.0      # percent of swap used
# Once short, it takes this much better than the limit to be fine again.
EASED_FREE, EASED_RATE = 2.0, 0.5


def _read(path: str) -> str:
    try:
        with open(path) as handle:
            return handle.read()
    except OSError:
        return ""


def cpu_times(root: str = "/proc"):
    """(busy, total) jiffies from the aggregate line of /proc/stat."""
    for line in _read(os.path.join(root, "stat")).splitlines():
        if line.startswith("cpu "):
            try:
                values = [int(v) for v in line.split()[1:]]
            except ValueError:
                return None
            # user nice system idle iowait irq softirq steal (guest is
            # already counted in user, so it is left out of the total).
            values = values[:8]
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            total = sum(values)
            return total - idle, total
    return None


def meminfo(root: str = "/proc") -> dict:
    out = {}
    for line in _read(os.path.join(root, "meminfo")).splitlines():
        name, _, rest = line.partition(":")
        try:
            out[name] = int(rest.split()[0]) * 1024
        except (IndexError, ValueError):
            continue
    return out


def swap_moved(root: str = "/proc"):
    """(read back, put aside) in bytes since the machine started, or None."""
    out = {}
    for line in _read(os.path.join(root, "vmstat")).splitlines():
        name, _, rest = line.partition(" ")
        if name in ("pswpin", "pswpout"):
            try:
                out[name] = int(rest) * os.sysconf("SC_PAGE_SIZE")
            except ValueError:
                return None
    return (out["pswpin"], out["pswpout"]) if len(out) == 2 else None


def size(value: float) -> str:
    mb = value / 1048576
    return f"{mb / 1024:.1f} GB" if mb >= 1000 else f"{mb:.0f} MB" if mb >= 10 else f"{mb:.1f} MB"


def swap_state(machine: dict, free: float | None, was_short: bool = False) -> str:
    """"short", "full", "fine", "none" (no swap) or "unknown". `free` is the
    percentage of memory free over the window, None before it is long enough."""
    if free is None:
        return "unknown"
    margin = EASED_FREE if was_short else 0.0
    if free < LOW_FREE + margin:
        return "short"  # with swap or without it
    if machine.get("swap_total") == 0:
        return "none"
    used, back = machine.get("swap_percent"), machine.get("swap_in_rate")
    if used is None or back is None:
        return "unknown"
    if back >= BUSY_RATE * (EASED_RATE if was_short else 1.0) and free < ROOMY_FREE + margin:
        return "short"
    return "full" if used >= NEARLY_FULL else "fine"


def _watch(machine: dict, biggest) -> str:
    """With little or no swap left: the level at which the verdict turns to
    "short", and the app that is using the most memory until then."""
    text = f" It needs attention once less than {LOW_FREE:.0f}% of memory is free"
    if machine.get("swap_total"):
        text += (f", or once {size(BUSY_RATE)} a second is read back from swap "
                 f"with less than {ROOMY_FREE:.0f}% free")
    if biggest:
        name, held = biggest[0]
        return f"{text}. {name} uses the most memory now ({size(held)})."
    return (f"{text}. Which app uses the most memory is not known right now, "
            "because not every app could be measured.")


def swap_says(state: str, machine: dict, free: float | None, biggest=None) -> str:
    """The verdict in words: whether anything needs doing, why, and with
    little or no swap left which app and what level to watch. `biggest` is the apps
    using the most memory as (name, bytes), or None when not every app could
    be measured: some of them ranked is not a ranking."""
    used, total = machine.get("swap_percent"), machine.get("swap_total")
    back, aside = machine.get("swap_in_rate"), machine.get("swap_out_rate")
    if state == "unknown":
        if machine.get("mem_percent") is None or (total and used is None):
            return "The machine's memory could not be read, so whether anything needs doing is not known."
        if free is None:
            return "Not known yet: BRUH Task Manager has to watch the machine for a minute first."
        return ("Whether swap is in use right now could not be read, so whether "
                "anything needs doing is not known.")
    room = f"about {free:.0f}% of the machine's memory {'was' if state == 'short' else 'is'} free"
    closed = "the system may close an app if memory fills up"
    if state == "short":
        act = "Stopping or restarting an app that uses a lot of it helps"
        if biggest:
            act += ": " + " and ".join(f"{name} ({size(held)})" for name, held in biggest)
            act += " use the most now." if len(biggest) > 1 else " uses the most now."
        else:
            act += (". Which one uses the most is not known right now, because "
                    "not every app could be measured.")
        text = f"The machine is short of memory. {act} Over the last few minutes {room}"
        if back is not None and back >= BUSY_RATE * EASED_RATE:
            text += (f", and about {size(back)} a second had to be read back from swap, "
                     "which slows everything down")
        text += "."
        if total == 0:
            text += f" There is no swap to fall back on, so {closed}."
        elif used is not None and used >= NEARLY_FULL:
            text += f" Swap is {used:.0f}% full, so {closed}."
        return text
    if state == "none":
        return (f"Nothing needs doing now: {room}. This machine has no swap to fall "
                f"back on, so {closed}." + _watch(machine, biggest))
    if not machine.get("swap_used"):
        return f"Nothing needs doing: {room}, and swap is empty."
    if back >= BUSY_RATE:
        moving = f"and about {size(back)} a second is being read back, which there is room for"
    elif aside >= BUSY_RATE:
        moving = f"and about {size(aside)} a second is being put aside there"
    elif back >= BUSY_RATE / 10:
        moving = f"and only about {size(back)} a second is being read back"
    else:
        moving = ("but hardly anything is moving in or out of it. It holds memory "
                  "put aside earlier that has hardly been needed since")
    text = f"Nothing needs doing now: {room}. Swap is {used:.0f}% full, {moving}."
    if state == "full":
        text += f" Keep an eye on memory: with almost no swap left, {closed} too." + _watch(machine, biggest)
    elif aside >= BUSY_RATE:
        text += f" Keep an eye on memory: once swap is full, {closed} too." + _watch(machine, biggest)
    return text


class MachineSampler:
    def __init__(self, root: str = "/proc", ncpu: int | None = None,
                 clock=time.monotonic) -> None:
        self.root = root
        self.ncpu = ncpu or os.cpu_count() or 1
        self.clock = clock
        self._prev = None
        self._window: deque = deque()  # (when, percent free, swap_moved)
        self._free: float | None = None
        self._short = False

    def _averages(self, free: float | None):
        """(percent of memory free, bytes a second read back from swap, and
        put aside there), over the window. None for what cannot be said."""
        now = self.clock()
        self._window.append((now, free, swap_moved(self.root)))
        while now - self._window[0][0] > WINDOW_S:
            self._window.popleft()
        first, last = self._window[0], self._window[-1]
        took = last[0] - first[0]
        if took < MIN_WINDOW_S:
            return None, None, None
        known = [f for _, f, _ in self._window if f is not None]
        rates = [None, None]
        if first[2] and last[2]:
            rates = [round(max(b - a, 0) / took) for a, b in zip(first[2], last[2])]
        return sum(known) / len(known) if free is not None else None, *rates

    def judge_swap(self, machine: dict, biggest=None) -> None:
        """Adds the verdict to this pass's sample. Apart from `sample`,
        because the apps it may name are measured after the machine."""
        state = swap_state(machine, self._free, self._short)
        self._short = state == "short"
        machine["swap_state"] = state
        machine["swap_says"] = swap_says(state, machine, self._free, biggest)

    def sample(self) -> dict:
        times = cpu_times(self.root)
        cpu = None
        if times and self._prev:
            busy = times[0] - self._prev[0]
            total = times[1] - self._prev[1]
            if total > 0:
                cpu = round(max(busy, 0) / total * 100.0, 1)
        if times:
            self._prev = times
        mem = meminfo(self.root)
        total = mem.get("MemTotal")
        available = mem.get("MemAvailable")
        used = total - available if total and available is not None else None
        swap, swap_free = mem.get("SwapTotal"), mem.get("SwapFree")
        swap_used = swap - swap_free if None not in (swap, swap_free) else None
        load = _read(os.path.join(self.root, "loadavg")).split()
        uptime = _read(os.path.join(self.root, "uptime")).split()
        self._free, swap_in, swap_out = self._averages(
            available / total * 100.0 if used is not None else None)
        return {
            "cpu": cpu,
            "cpus": self.ncpu,
            "mem_total": total,
            "mem_used": used,
            "mem_percent": round(used / total * 100.0, 1) if used is not None and total else None,
            "swap_total": swap,
            "swap_used": swap_used,
            # No swap at all is none used, not a figure that is missing.
            "swap_percent": round(swap_used / swap * 100.0, 1) if swap else swap_used,
            "swap_in_rate": swap_in,
            "swap_out_rate": swap_out,
            "load": [float(v) for v in load[:3]] if len(load) >= 3 else None,
            "uptime_s": int(float(uptime[0])) if uptime else None,
        }
