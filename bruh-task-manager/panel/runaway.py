"""An app above the threshold for long enough is running away.

A streak, not an average: an update or a backup pins a CPU for a minute and
then stops, and that is not what anybody means by "running too hard". A
reading that could not be taken (the Supervisor did not answer) leaves the
streak where it was rather than resetting it — "I could not look" is not
"it calmed down" — and a reading below the threshold ends it. So does the app
not running: a stopped app has no reading either, and it is not running away.

Two things count as "above", and the reason says which:

* the option's threshold, a share of the WHOLE machine (what the option has
  always said, and still means);
* one core held busy, on a machine with more than one. Every figure here is
  a share of the whole machine, so on an 8-core host an app stuck in a loop
  on one core reads 12.5% and could never reach a threshold of 80. A
  single-threaded loop is the commonest runaway there is, so it is caught on
  its own terms rather than by reinterpreting the threshold. On one core the
  two are the same thing and only the threshold applies.

The last episode (which app, its peak, when it started and ended) is kept
after it clears, and on disk when a path is given, so "off" can say what
last ran away, or that nothing has since a time.

Nothing here stops anything. The panel marks the app, the binary sensor turns
on, and what happens next is a person's decision or an automation's.
"""
from __future__ import annotations

import json
import os
import time

# Share of ONE core, in percent, that counts as holding it busy.
ONE_CORE_PERCENT = 90.0


def _load(path: str | None):
    if not path:
        return None
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class RunawayTracker:
    def __init__(self, clock=time.time, ncpu: int | None = None,
                 state_path: str | None = None) -> None:
        self.clock = clock
        self.ncpu = ncpu or os.cpu_count() or 1
        self.state_path = state_path
        self.since: dict[str, float] = {}
        self.why: dict[str, str] = {}
        self.peak: dict[str, float] = {}
        self.open: dict[str, dict] = {}  # episodes that have reached the time
        saved = _load(state_path) or {}
        self.last: dict | None = saved.get("last") if isinstance(saved.get("last"), dict) else None
        self.watching_since: float = saved.get("watching_since") or clock()
        self.checked_at: float | None = None

    def one_core_share(self) -> float | None:
        """The machine share one busy core is, or None on a single core."""
        return ONE_CORE_PERCENT / self.ncpu if self.ncpu > 1 else None

    def _reason(self, cpu: float, threshold: float) -> str | None:
        if cpu >= threshold:
            return "threshold"
        core = self.one_core_share()
        if core is not None and cpu >= core:
            return "one_core"
        return None

    def sentence(self, why: str, threshold: float, minutes: float) -> str:
        least = f"at least {minutes:g} minute{'' if minutes == 1 else 's'}."
        if why == "one_core":
            return f"Kept one of the machine's {self.ncpu} CPU cores busy for {least}"
        return f"Used over {threshold:g}% of the whole machine's CPU for {least}"

    def update(self, apps, threshold: float, minutes: float) -> list[dict]:
        now = self.clock()
        self.checked_at = now
        present = set()
        out = []
        for app in apps:
            key = app.get("key")
            if not key or app.get("is_self"):
                continue
            present.add(key)
            cpu = app.get("cpu")
            if app.get("state") not in (None, "started", "unknown"):
                self._end(key, now)
            elif cpu is None:
                pass
            else:
                why = self._reason(cpu, threshold)
                if why:
                    self.since.setdefault(key, now)
                    # "Over the threshold" only if the whole streak was; one
                    # reading that only held a core makes it a one-core streak.
                    if key not in self.why or why == "one_core":
                        self.why[key] = why
                    self.peak[key] = max(self.peak.get(key, 0.0), cpu)
                else:
                    self._end(key, now)
            started = self.since.get(key)
            if started is not None and now - started >= minutes * 60:
                why = self.why.get(key, "threshold")
                row = {"key": key, "name": app.get("name"), "slug": app.get("slug"),
                       "cpu": cpu, "since": started,
                       "minutes": round((now - started) / 60, 1),
                       "peak": self.peak.get(key), "why": why,
                       "reason": self.sentence(why, threshold, minutes)}
                out.append(row)
                self.open[key] = row
        for key in list(self.since):
            if key not in present:
                self._end(key, now)
        out.sort(key=lambda r: r["since"])
        return out

    def hold(self) -> list[dict]:
        """The episodes as they stood, for a pass the apps could not be read
        on. An empty list of apps is not every app having gone away."""
        return sorted(self.open.values(), key=lambda r: r["since"])

    def _end(self, key: str, now: float) -> None:
        self.since.pop(key, None)
        self.why.pop(key, None)
        self.peak.pop(key, None)
        row = self.open.pop(key, None)
        if row is None:
            return
        self.last = {"name": row["name"], "slug": row["slug"], "peak": row["peak"],
                     "start": row["since"], "end": now, "reason": row["reason"]}
        self._save()

    def _save(self) -> None:
        if not self.state_path:
            return
        scratch = f"{self.state_path}.tmp"
        try:
            with open(scratch, "w") as handle:
                json.dump({"last": self.last, "watching_since": self.watching_since}, handle)
            os.replace(scratch, self.state_path)
        except OSError:
            pass  # the episode is still in memory; only a restart forgets it

    def summary(self) -> dict:
        """What the mirror carries besides the live list."""
        return {"checked_at": self.checked_at, "last": self.last,
                "watching_since": self.watching_since, "cpus": self.ncpu,
                "one_core_percent": self.one_core_share()}

    def above_since(self, key: str):
        return self.since.get(key)
