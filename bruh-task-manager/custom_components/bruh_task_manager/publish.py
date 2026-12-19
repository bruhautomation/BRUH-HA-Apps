"""When a sensor's new reading is worth writing to Home Assistant's history.

The coordinator reads the mirror every 15 seconds, and every write of a
changed state or attribute is a row in the recorder. A CPU figure moves by a
tenth of a point nearly every reading at idle, and by ten points or more
from one 5-second sample to the next on a machine that is working, so
following it writes thousands of rows a day that say nothing. A reading is
written at most once a minute, and then only when it moved by a point or
more, or when what it is about changed (the app named, or a figure that
could not be taken). That is at most 1,440 rows a day whatever the machine
does. A change of availability (the add-on stopped measuring) is always
written at once; the entity does that itself. The add-on's own page is not
held back by any of this.

Pure (no Home Assistant import) so a simulated day can be driven through it.
"""
from __future__ import annotations

MIN_INTERVAL_S = 60.0
SMALL_CHANGE = 1.0   # percentage points worth a write once a minute has passed


class Throttle:
    def __init__(self, small: float = SMALL_CHANGE,
                 interval: float = MIN_INTERVAL_S) -> None:
        self.small, self.interval = small, interval
        self.value = None
        self.key = None
        self.at: float | None = None

    def offer(self, value, now: float, key=None) -> bool:
        """True when (value, key) should replace what is shown. ``key`` is
        anything else worth a write when it changes (the app named)."""
        if self.at is None:
            return self._take(value, key, now)
        if now - self.at < self.interval:
            return False
        if key != self.key or (value is None) != (self.value is None):
            return self._take(value, key, now)
        if value is not None and abs(value - self.value) >= self.small:
            return self._take(value, key, now)
        return False

    def _take(self, value, key, now: float) -> bool:
        self.value, self.key, self.at = value, key, now
        return True
