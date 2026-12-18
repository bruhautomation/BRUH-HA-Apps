"""When a sensor's new reading is worth writing to Home Assistant's history.

The coordinator reads the mirror every 15 seconds, and every write of a
changed state or attribute is a row in the recorder. A CPU figure at idle
moves by a tenth of a point nearly every reading, so following it writes
about 5,000 rows a day that say nothing. A reading is written when it moved
by a lot (at once), or by a little once a minute has passed since the last
write, and never for a move smaller than that; a change of availability is
always written (the entity does that itself).

Pure (no Home Assistant import) so a simulated day can be driven through it.
"""
from __future__ import annotations

MIN_INTERVAL_S = 60.0
SMALL_CHANGE = 1.0   # percentage points worth a write once a minute has passed
BIG_CHANGE = 10.0    # percentage points worth a write at once


class Throttle:
    def __init__(self, small: float = SMALL_CHANGE, big: float = BIG_CHANGE,
                 interval: float = MIN_INTERVAL_S) -> None:
        self.small, self.big, self.interval = small, big, interval
        self.value = None
        self.key = None
        self.at: float | None = None

    def offer(self, value, now: float, key=None) -> bool:
        """True when (value, key) should replace what is shown. ``key`` is
        anything else that must be written when it changes (a name)."""
        if self.at is None or key != self.key or (value is None) != (self.value is None):
            return self._take(value, key, now)
        if value is None:
            return False
        moved = abs(value - self.value)
        if moved >= self.big or (moved >= self.small and now - self.at >= self.interval):
            return self._take(value, key, now)
        return False

    def _take(self, value, key, now: float) -> bool:
        self.value, self.key, self.at = value, key, now
        return True
