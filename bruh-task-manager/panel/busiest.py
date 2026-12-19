"""Which app is the busiest, held steady.

The app ahead at one instant is noise when the leaders are all near idle:
two apps at 2 and 3 percent swap places every reading, and a sensor that
follows them writes hundreds of names a day into Home Assistant's history.
So the name changes only once the app shown has been displaced for a few
minutes in a row, and below a floor nothing is named at all ("quiet").
Every figure is the same share of the whole machine the rest of the add-on
uses.

An app is displaced when another leads it by a clear margin, OR when it has
fallen below the floor itself: an app at 2% must not stay named because the
leader at 6% is not 5 points ahead of it. The few minutes are counted from
when it was first displaced, whoever displaced it, and the leader at that
moment takes its place; a challenger that hovers around the floor (named,
then quiet, then named) cannot keep resetting the count.
"""
from __future__ import annotations

import time

FLOOR_PERCENT = 5.0     # below this, nothing is notably busy
MARGIN_PERCENT = 5.0    # a challenger must lead the one shown by this much
HOLD_S = 180.0          # ...for this long, every reading in a row


class BusiestPicker:
    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.shown: str | None = None      # app key, or None for quiet
        self.displaced_since: float | None = None
        self.first = True

    def _displaced(self, challenger, cpu: dict) -> bool:
        """Whether what is shown no longer deserves its place: ``challenger``
        is the leader when it is at or above the floor, else None (quiet)."""
        if challenger == self.shown:
            return False
        if self.shown is None:
            return True  # an app has risen above the floor
        mine = cpu.get(self.shown, 0.0)
        if mine < FLOOR_PERCENT:
            return True  # quiet, or whichever app leads, takes over
        if challenger is None:
            return False
        return cpu[challenger] >= mine + MARGIN_PERCENT

    def update(self, apps) -> dict | None:
        """``apps`` are measured rows (key, cpu, …), every running app.
        Returns the row shown, or None when nothing is notably busy."""
        now = self.clock()
        rows = {a["key"]: a for a in apps if a.get("cpu") is not None}
        cpu = {k: float(a["cpu"]) for k, a in rows.items()}
        if self.shown is not None and self.shown not in rows:
            cpu[self.shown] = 0.0  # stopped: it leads nothing
        leader = max(cpu, key=cpu.get) if cpu else None
        challenger = leader if leader is not None and cpu[leader] >= FLOOR_PERCENT else None
        if self.first and cpu:
            # Nothing has been shown yet: name the leader at once rather
            # than say "quiet" for the first few minutes after a start.
            self.first = False
            self.shown = challenger
        if not self._displaced(challenger, cpu):
            self.displaced_since = None
        elif self.displaced_since is None:
            self.displaced_since = now
        if self.displaced_since is not None and now - self.displaced_since >= HOLD_S:
            self.shown, self.displaced_since = challenger, None
        return rows.get(self.shown) if self.shown is not None else None
