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

Each episode (which app, its peak, when it started and ended, why) is kept
for a week after it ends, and on disk when a path is given, so "off" can say
which apps ran away and how often. The last one is kept for as long as there
is no newer one, so it can also say what last ran away, or that nothing has
since a time. One still going is saved every minute: an app that takes the
machine down with it is the one a person most wants to find in the list.
Each also keeps when it was marked (`on`), which is when the sensor turned on:
one episode is one turn of the sensor, so the counts can be held against its own
history. They are of the episodes that began since one date (`_count`), and a
listed one that began before it says that it is not counted.

Nothing here stops anything. The panel marks the app, the binary sensor turns
on, and what happens next is a person's decision or an automation's.
"""
from __future__ import annotations

import json
import os
import time

# Share of ONE core, in percent, that counts as holding it busy.
ONE_CORE_PERCENT = 90.0

KEEP_S = 7 * 86400.0   # how long an episode stays in the list after its end
KEEP_MAX = 100         # ...and how many do, however often an app does it
LISTED = 10            # the newest ones the sensor and the state file list
SAVE_EVERY_S = 60.0    # how often one still going is saved again

CUT_OFF = " BRUH Task Manager stopped while it was still going, so its real end is not known."
NOT_COUNTED = " Not in the count, because it began before the count does."


def _load(path: str | None):
    if not path:
        return None
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _readable(row) -> bool:
    return isinstance(row, dict) and isinstance(row.get("name"), str) and all(
        _number(row.get(k)) for k in ("start", "peak"))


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
        self.checked_at: float | None = None
        saved = _load(state_path) or {}
        last = saved.get("last")
        self.last: dict | None = last if _readable(last) and _number(last.get("end")) else None
        if self.last and "why" not in self.last:
            # Written by 0.2.7 or older, whose sentence left the peak out.
            self.last["reason"] = self.sentence(
                None, None, self.last["peak"], self.last["end"] - self.last["start"])
        since = saved.get("watching_since")
        self.watching_since: float = since if _number(since) else clock()
        self.ended: list[dict] = []  # the last week's, oldest end first
        # Every episode that began since this is in `ended` or `open`. 0.2.8
        # and older kept only the last one to end, so there it is its start.
        self.recent_since: float = self.last["start"] if self.last else self.watching_since
        self._restore(saved)
        # Now, not at the first episode's end: until then every restart
        # would start both times again.
        self._save()

    def _restore(self, saved: dict) -> None:
        rows = saved.get("recent")
        if not isinstance(rows, list):
            self.ended = [self.last] if self.last else []
            return
        if _number(saved.get("recent_since")):
            self.recent_since = saved["recent_since"]
        for row in filter(_readable, rows):
            if not _number(row.get("end")):
                seen = row.get("seen") if _number(row.get("seen")) else row["start"]
                row = self._closed(row, seen, CUT_OFF)
            elif row["end"] == self.recent_since and not _number(row.get("on")):
                # 0.2.9 to 0.2.13 began the count at the END of the one
                # episode 0.2.8 had kept, and so left that one out.
                self.recent_since = row["start"]
            self.ended.append(row)
        self.ended.sort(key=lambda r: r["end"])
        if self.ended and (self.last is None or self.ended[-1]["end"] > self.last["end"]):
            self.last = self.ended[-1]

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
        before = set(self.open)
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
            # Marked until it ends, even when the time asked for is made longer
            # meanwhile: the sensor would go off and on again in one episode.
            if started is not None and (key in self.open or now - started >= minutes * 60):
                why = self.why.get(key, "threshold")
                row = {"key": key, "name": app.get("name"), "slug": app.get("slug"),
                       "cpu": cpu, "since": started,
                       "on": self.open.get(key, {}).get("on", now),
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
        if before != set(self.open) or (
                self.open and not 0 <= now - self.saved_at < SAVE_EVERY_S):
            self._save()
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
        if row is not None:
            self.last = self._closed(self._going(row), now)
            self.ended.append(self.last)

    @staticmethod
    def _going(row: dict) -> dict:
        """An open episode as a row of the list: no end yet."""
        return {"name": row["name"], "slug": row["slug"], "peak": row["peak"],
                "start": row["since"], "on": row["on"], "end": None, "why": row["why"],
                "threshold": row["threshold"], "reason": row["reason"]}

    def _closed(self, row: dict, end: float, note: str = "") -> dict:
        why, threshold = row.get("why"), row.get("threshold")
        if why == "threshold" and not _number(threshold):
            why = None
        return {"name": row.get("name"), "slug": row.get("slug"), "peak": row["peak"],
                "start": row["start"], "on": row.get("on"), "end": end, "why": why,
                "reason": self.sentence(why, threshold, row["peak"], end - row["start"]) + note}

    def _prune(self) -> None:
        """By when each ended, so the list also empties on a quiet machine."""
        oldest = self.clock() - KEEP_S
        self.ended = [r for r in self.ended if r["end"] >= oldest]
        if len(self.ended) > KEEP_MAX:
            dropped, self.ended = self.ended[:-KEEP_MAX], self.ended[-KEEP_MAX:]
            self.recent_since = max(self.recent_since, dropped[-1]["end"],
                                    self.ended[0]["start"])

    def _save(self) -> None:
        self._prune()
        self.saved_at = self.clock()
        if not self.state_path:
            return
        going = [{**self._going(r), "seen": self.checked_at} for r in self.hold()]
        scratch = f"{self.state_path}.tmp"
        try:
            with open(scratch, "w") as handle:
                json.dump({"last": self.last, "watching_since": self.watching_since,
                           "recent": self.ended + going,
                           "recent_since": self.recent_since}, handle)
                # A runaway can end in the power switch, and a rename whose
                # bytes never reached the disk leaves an empty file.
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(scratch, self.state_path)
        except OSError:
            pass  # it is still in memory; only a restart forgets it

    def _count(self, rows: list[dict], since: float) -> dict:
        """How many episodes each app began since one date, and in words what
        that date leaves out. One that began before it can still be listed,
        and then its row says that it is not counted (`summary`)."""
        counts: dict[str, dict] = {}
        overlapping, busy_until = 0, float("-inf")
        # An episode from 0.2.9 or older did not keep when it was marked.
        marked = [(r["on"] if _number(r.get("on")) else r["end"], r) for r in rows]
        for on, row in sorted(marked, key=lambda m: m[0]):
            if row["start"] >= since:
                app = counts.setdefault(row.get("slug") or row["name"], {
                    "name": row["name"], "slug": row.get("slug"), "episodes": 0})
                app["episodes"] += 1
                overlapping += on <= busy_until
            busy_until = max(busy_until, float("inf") if row["end"] is None else row["end"])
        when = time.localtime(since)
        note = ("Counted over the last 7 days." if since > self.recent_since else
                f"Counted since {when.tm_mday} {time.strftime('%b %Y, %H:%M', when)}.")
        note += " Anything that began before that is not counted."
        if overlapping:
            note += (f" {overlapping} of these began while another app was already running "
                     "away, when the sensor was already on.")
        return {"by_app": sorted(counts.values(), key=lambda a: -a["episodes"]),
                "recent_since": since, "counts_note": note}

    def summary(self) -> dict:
        """What the mirror carries besides the live list. `by_app` counts the
        whole week, so it can add up to more than the newest ones listed.
        `watching_since` is only for "nothing has run away since": beside
        counts that begin later it read as the date they begin."""
        self._prune()
        rows = [self._going(r) for r in reversed(self.hold())] + self.ended[::-1]
        since = max(self.recent_since, self.clock() - KEEP_S)
        return {"checked_at": self.checked_at, "last": self.last,
                **({} if self.last else {"watching_since": self.watching_since}),
                "cpus": self.ncpu, "one_core_percent": self.one_core_share(),
                "recent": [r if r["start"] >= since else
                           {**r, "reason": (r.get("reason") or "") + NOT_COUNTED}
                           for r in rows[:LISTED]], **self._count(rows, since)}

    def above_since(self, key: str):
        return self.since.get(key)
