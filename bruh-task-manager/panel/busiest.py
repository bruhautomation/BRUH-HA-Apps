"""Which app is the busiest, held steady.

The app ahead at one instant is noise when the leaders are all near idle:
two apps at 2 and 3 percent swap places every reading, and a sensor that
follows them writes hundreds of names a day into Home Assistant's history.
Every figure is the same share of the whole machine the rest of the add-on
uses.

**Everything here is an average over the last few minutes** (`WINDOW_S`):
the name, the figure published beside it and the ranking it comes from are
all read off the same window, so the name and its number cannot disagree.
An app whose average is under the floor is not named at all ("quiet"),
however often it spikes above it: before the window, a one-minute spike
just over the floor every couple of minutes reset the hold each time and
kept a 2% app named for hours.

Between two apps that are both above the floor, the name changes only once
another app's average has led the one shown by a clear margin for a few
minutes in a row (`HOLD_S`), counted from when it first led.
"""
from __future__ import annotations

import time
from collections import deque

FLOOR_PERCENT = 5.0     # below this average, nothing is notably busy
MARGIN_PERCENT = 5.0    # a challenger must lead the one shown by this much
HOLD_S = 180.0          # ...for this long, every reading in a row
WINDOW_S = 300.0        # the averages every decision and figure come from


class BusiestPicker:
    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.shown: str | None = None      # app key, or None for quiet
        self.displaced_since: float | None = None
        self._samples: dict[str, deque] = {}
        self.averages: dict[str, float] = {}

    def _smooth(self, cpu: dict, now: float) -> dict:
        """Each app's mean over the window; an app gone from the pass is dropped."""
        for key in list(self._samples):
            if key not in cpu:
                del self._samples[key]
        for key, value in cpu.items():
            window = self._samples.setdefault(key, deque())
            window.append((now, value))
            while now - window[0][0] > WINDOW_S:
                window.popleft()
        self.averages = {k: round(sum(v for _, v in w) / len(w), 2)
                         for k, w in self._samples.items()}
        return self.averages

    def update(self, apps) -> dict | None:
        """``apps`` are measured rows (key, cpu, …), every running app.
        Returns the row shown with ``cpu`` replaced by its average over the
        window, or None when nothing is notably busy."""
        now = self.clock()
        rows = {a["key"]: a for a in apps if a.get("cpu") is not None}
        avg = self._smooth({k: float(a["cpu"]) for k, a in rows.items()}, now)
        leader = max(avg, key=avg.get) if avg else None
        challenger = leader if leader is not None and avg[leader] >= FLOOR_PERCENT else None
        mine = avg.get(self.shown) if self.shown is not None else None
        if mine is None or mine < FLOOR_PERCENT:
            # Nothing that deserves the name is shown (quiet, stopped, or
            # under the floor on average): the window's leader, or quiet.
            self.shown, self.displaced_since = challenger, None
        elif challenger not in (None, self.shown) and avg[challenger] >= mine + MARGIN_PERCENT:
            if self.displaced_since is None:
                self.displaced_since = now
            if now - self.displaced_since >= HOLD_S:
                self.shown, self.displaced_since = challenger, None
        else:
            self.displaced_since = None
        if self.shown is None:
            return None
        return {**rows[self.shown], "cpu": avg[self.shown]}
