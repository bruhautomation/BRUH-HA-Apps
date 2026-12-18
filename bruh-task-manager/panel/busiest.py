"""Which app is the busiest, held steady.

The app ahead at one instant is noise when the leaders are all near idle:
two apps at 2 and 3 percent swap places every reading, and a sensor that
follows them writes hundreds of names a day into Home Assistant's history.
So the name changes only when another app has led the one shown by a clear
margin for a few minutes in a row, and below a floor nothing is named at
all ("quiet"). Every figure is the same share of the whole machine the
rest of the add-on uses.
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
        self.pending: tuple[str | None, float] | None = None
        self.first = True

    def _ahead(self, challenger, cpu: dict) -> bool:
        if challenger == self.shown:
            return False
        if challenger is None:  # quiet challenges an app that fell below the floor
            return cpu.get(self.shown, 0.0) < FLOOR_PERCENT
        mine = cpu[challenger]
        if mine < FLOOR_PERCENT:
            return False
        if self.shown is None:
            return True
        return mine >= cpu.get(self.shown, 0.0) + MARGIN_PERCENT

    def update(self, apps) -> dict | None:
        """``apps`` are measured rows (key, cpu, …). Returns the row shown,
        or None when nothing is notably busy."""
        now = self.clock()
        rows = {a["key"]: a for a in apps if a.get("cpu") is not None}
        cpu = {k: float(a["cpu"]) for k, a in rows.items()}
        if self.shown is not None and self.shown not in rows:
            cpu[self.shown] = 0.0  # stopped, or not measured: it leads nothing
        leader = max(cpu, key=cpu.get) if cpu else None
        challenger = leader if leader is not None and cpu[leader] >= FLOOR_PERCENT else None
        if self.first and cpu:
            # Nothing has been shown yet: name the leader at once rather
            # than say "quiet" for the first few minutes after a start.
            self.first = False
            self.shown = challenger
        if not self._ahead(challenger, cpu):
            self.pending = None
        elif self.pending is None or self.pending[0] != challenger:
            self.pending = (challenger, now)
        if self.pending and now - self.pending[1] >= HOLD_S:
            self.shown, self.pending = self.pending[0], None
        return rows.get(self.shown) if self.shown is not None else None
