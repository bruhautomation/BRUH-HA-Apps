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

The reason also says how far the app went (`sentence`): one reading that only
held a core decides which of the two a streak was, and an app that filled the
machine for the rest of it did more than keep one core busy.

A streak is not what a person watching an average sees: an app that works in
bursts can average well over the limit and never count. `not_counted` names
such an app and says why, and `rule` says the rule.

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


def duration(seconds: float) -> str:
    """Whole minutes that have passed, in words."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "less than a minute"
    if minutes < 120:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    return f"{round(minutes / 60, 1):g} hours"


class RunawayTracker:
    def __init__(self, clock=time.time, ncpu: int | None = None,
                 state_path: str | None = None) -> None:
        self.clock = clock
        self.ncpu = ncpu or os.cpu_count() or 1
        self.state_path = state_path
        self.since: dict[str, float] = {}
        self.why: dict[str, str] = {}
        self.peak: dict[str, float] = {}
        self.below: dict[str, float] = {}  # when each last read under the limit
        self.open: dict[str, dict] = {}  # episodes that have reached the time
        saved = _load(state_path) or {}
        self.last: dict | None = saved.get("last") if isinstance(saved.get("last"), dict) else None
        if self.last and "why" not in self.last and all(
                isinstance(self.last.get(k), (int, float)) for k in ("peak", "start", "end")):
            # Written by 0.2.7 or older, whose sentence left the peak out.
            self.last["reason"] = self.sentence(
                None, None, self.last["peak"], self.last["end"] - self.last["start"])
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

    def sentence(self, why: str | None, threshold: float | None, peak: float,
                 seconds: float) -> str:
        """What the app did: the least it held for the whole streak, and the
        most it reached, in percent of the machine and in cores."""
        lasted = duration(seconds)
        cores = min(round(peak / 100 * self.ncpu), self.ncpu)
        of_cores = f" (about {cores} of its {self.ncpu} cores)" if self.ncpu > 1 and cores else ""
        if why == "threshold":
            return (f"Used at least {threshold:g}% of the whole machine's CPU for {lasted}, "
                    f"and up to {round(peak)}%{of_cores}.")
        if why == "one_core" and cores < 2:
            return f"Kept one of the machine's {self.ncpu} CPU cores busy for {lasted}."
        held = f"and kept at least one core busy for {lasted}" if why else f"within {lasted}"
        return f"Used up to {round(peak)}% of the whole machine's CPU{of_cores} {held}."

    def rule(self, threshold: float, minutes: float) -> str:
        """What counts, in words, from the figures `_reason` compares with."""
        core = self.one_core_share()
        or_core = (f", or {ONE_CORE_PERCENT:g}% of one core ({round(core, 2):g}% of the machine)"
                   if core is not None and core < threshold else "")
        return (f"An app counts as running away when every reading for {duration(minutes * 60)} "
                f"is at least {threshold:g}% of the whole machine's CPU{or_core}. "
                "One reading below that starts the time again.")

    def not_counted(self, apps, averages: dict, window_s: float,
                    threshold: float, minutes: float) -> list[dict]:
        """The apps whose average is over the limit and that are not running
        away, each with why: a reading below it, or not long enough yet."""
        core = self.one_core_share()
        limit = threshold if core is None else min(threshold, core)
        out = []
        for app in apps:
            key = app["key"]
            average = averages.get(key)
            if average is None or average < limit or app.get("cpu") is None or app.get("runaway"):
                continue
            so_far = int((self.clock() - self.since.get(key, self.clock())) // 60)
            out.append({
                "name": app.get("name"), "slug": app.get("slug"), "average": average,
                "last_below": self.below.get(key),
                "reason": f"Averaged {average:g}% of the whole machine over the last "
                          f"{window_s / 60:g} minutes, over the {round(limit, 2):g}% limit, but every "
                          "reading has to be: one below it starts the time again. "
                          f"So far {so_far} of {minutes:g} minutes."})
        out.sort(key=lambda r: -r["average"])
        return out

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
                self.below.pop(key, None)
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
                    self.below[key] = now
                    self._end(key, now)
            started = self.since.get(key)
            if started is not None and now - started >= minutes * 60:
                why = self.why.get(key, "threshold")
                row = {"key": key, "name": app.get("name"), "slug": app.get("slug"),
                       "cpu": cpu, "since": started,
                       "minutes": round((now - started) / 60, 1),
                       "peak": self.peak.get(key), "why": why, "threshold": threshold,
                       "reason": self.sentence(why, threshold, self.peak.get(key, 0.0),
                                               now - started)}
                out.append(row)
                self.open[key] = row
        for key in [k for k in (*self.since, *self.below) if k not in present]:
            self.below.pop(key, None)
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
                     "start": row["since"], "end": now, "why": row["why"],
                     "reason": self.sentence(row["why"], row["threshold"], row["peak"],
                                             now - row["since"])}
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
