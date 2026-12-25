"""Last night in one sentence: what the Timeline opens on.

What somebody wants to know of a night is short: whether anything was
opened or unlocked and when, whether a safety sensor went off, whether Home
Assistant restarted, and otherwise that nothing was. It is written here, in
code, from the same logbook rows the Timeline groups.

**An opening is a change, never a report.** A device logs the state it is in
again after a restart or an outage, which is no opening. One that came back
open when it had been shut was opened while nothing was watching, and is
"found open" at the time it said so.

**What cannot be known is not claimed.** "No door or window was opened"
needs every one of them known and answering all night with Home Assistant
up (a gap of ten minutes is let pass, `UNHEARD_S`), in the logbook, and none
that has read open for weeks, which may be all it ever says; short of that
nothing "was seen to open". One the owner said to ignore is not watched, so
it falls short too, and is named as the exception when it opened: ignored is
never read as shut. "Every lock stayed locked" needs every lock to have been
locked all night and to answer and read locked now. A door sensor that says
open is believed unless its own lock read locked, or the door's other sensor
read closed, for as long as it said so.
One its own network has not heard from for a week says nothing about the
night: it is named as that, last, and never as open, shut, locked or
unlocked.

**What changed is said first.** What stood open or unlocked through the
night is always named, after it and never in its place; one that has read
that way for a week or more is said as that, not as last night's news.

Pure: the rows, the states and the zone come in.
"""
from __future__ import annotations

import datetime as dt

import closures
import episodes
import numfmt

# What covers a window rather than closing one.
COVERINGS = frozenset({"awning", "blind", "curtain", "damper", "shade",
                       "shutter"})
PASSING = episodes.PASSING
# What a safety device says while something is wrong, and what that was.
WRONG = {"lock": ("jammed", "jammed"), "siren": ("on", "sounded"),
         "alarm_control_panel": ("triggered", "went off")}
# Unheard for longer than this, a thing may have been opened and shut again.
UNHEARD_S = 600.0
# An opening longer than this is said with its end.
LONG_S = 600.0
# How many things are named before the rest are counted; never one alone.
NAMED = 4


class _Thing:
    """One door, window, lock or safety device through the window."""

    def __init__(self, entity_id: str, klass: str, name: str):
        self.id, self.klass = entity_id, klass
        self.lock = entity_id.startswith("lock.")
        # As its row on the Timeline is called.
        self.name = episodes.with_kind(
            episodes.said_words(entity_id, klass, name, "", "").get("called")
            or name, "alarm" if entity_id.startswith("alarm_")
            else episodes.device_kind(entity_id, klass))
        self.first: str | None = None       # as the window opened
        self.changes: list[tuple[float, str, bool]] = []
        self.unheard: list[tuple[float, float]] = []
        self.unlogged = False               # it changed, and no line says so

    def at(self, ts: float) -> str | None:
        state = self.first
        for when, new, _seen in self.changes:
            if when > ts:
                break
            state = new
        return state

    def unheard_s(self, lo: float, hi: float) -> float:
        return sum(max(0.0, min(b, hi) - max(a, lo)) for a, b in self.unheard)

    def spans(self, bad, lo: float, hi: float) -> list[tuple]:
        """The times it was in a ``bad`` state in the night, as (from, to,
        seen), None for before it and after it. Two within the pause that
        ends a Timeline row are one."""
        gap = episodes._BY_ID["security" if self.lock else "openings"]["gap_s"]
        out: list[list] = [[None, None, True]] if self.at(lo) in bad else []
        for ts, state, seen in self.changes:
            if not lo < ts < hi:
                continue
            if state not in bad:
                if out and out[-1][1] is None:
                    out[-1][1] = ts
            elif not out or (out[-1][1] is not None and ts - out[-1][1] > gap):
                out.append([ts, None, seen])
            else:
                out[-1][1] = None
        return [tuple(x) for x in out]


def way_in(entity_id: str, klass: str) -> bool:
    """A door, window, garage door, gate or lock; not a blind."""
    return (closures.is_closure(entity_id, {"device_class": klass})
            and episodes.device_kind(entity_id, klass) not in COVERINGS)


def _wrong(entity_id: str, klass: str) -> tuple[str, str] | None:
    """The state that says something is wrong and what happened, for a
    safety device."""
    if entity_id.startswith("binary_sensor.") and klass != "problem" \
            and klass in episodes.SAFETY_CLASSES:
        words = episodes.EVENT_WORDS[klass][0]
        return "on", words if words.startswith("found ") else "went off"
    return WRONG.get(episodes.domain_of(entity_id))


def _things(actions: list[dict], classes: dict, live: dict, before: dict,
            restarts: list[dict], start: float, end: float
            ) -> dict[str, _Thing]:
    rows: dict[str, list[dict]] = {}
    for a in sorted(actions, key=lambda a: a["ts"]):
        rows.setdefault(str(a.get("entity_id") or ""), []).append(a)
    out: dict[str, _Thing] = {}
    for eid in {**live, **before, **rows}:
        klass = str(classes.get(eid) or "")
        if not (way_in(eid, klass) or _wrong(eid, klass)):
            continue
        mine = rows.get(eid) or []
        now_, then = live.get(eid) or {}, episodes._norm(before.get(eid) or "")
        thing = out[eid] = _Thing(eid, klass, str(
            now_.get("name") or (mine[-1].get("name") if mine else "") or eid))
        if not then and float(now_.get("last_changed") or end) <= start:
            then = episodes._norm(now_.get("state") or "")
        out_since = start if then in episodes.DROPOUT_STATES else None
        state = thing.first = (None if not then or out_since is not None
                               else PASSING.get(then, then) or None)
        heard = start
        for a in mine:
            ts, new = float(a["ts"]), episodes._norm(a.get("state"))
            if new in episodes.DROPOUT_STATES:
                out_since = ts if out_since is None else out_since
                continue
            new = PASSING.get(new, new)
            if not new:
                continue
            # The first word after a restart or an outage is a report.
            back = out_since is not None or (
                (a.get("cause") or "unattributed") == "unattributed"
                and any(heard < episodes._set_up_from(r) <= ts
                        <= r["ended"] + episodes.RESTART_AFTER_S
                        for r in restarts))
            if out_since is not None:
                thing.unheard.append((out_since, ts))
            out_since, heard = None, ts
            if new != state:
                thing.changes.append((ts, new, not back))
                state = new
        if out_since is None and not mine and episodes._norm(
                now_.get("state") or "") in episodes.DROPOUT_STATES:
            out_since = float(now_.get("last_changed") or 0)
        if out_since is not None:
            thing.unheard.append((out_since, end))
        # Left out of the logbook, or a change it lost: no line here is then
        # no sign that nothing happened. It reads another state than its last
        # line, or changed since that, other than by a restart's own stamp.
        moved = float(now_.get("last_changed") or 0)
        reads = episodes._norm(now_.get("state") or "")
        other = (state is not None and moved <= end
                 and reads not in episodes.DROPOUT_STATES
                 and PASSING.get(reads, reads) not in ("", state))
        thing.unlogged = other or (
            moved > max([start, *(a["ts"] for a in mine[-1:])]) + 2
            and not (mine and moved > end)
            and not any(episodes._set_up_from(r) <= moved
                        <= r["ended"] + episodes.RESTART_AFTER_S
                        for r in restarts))
    return out


def unknown(actions: list[dict], house: dict, lifecycle,
            start: float, end: float) -> list[str]:
    """Those `night` is about whose state as the window opened is not known
    from the house now: what to read for it. Never guessed from the first
    line about one, which may be a report of the state it was in already."""
    things = _things(actions, house.get("classes") or {},
                     house.get("live") or {}, {},
                     episodes.restart_episodes(lifecycle or []), start, end)
    return sorted(e for e, t in things.items()
                  if t.first is None and (t.changes or way_in(e, t.klass)))


def _down(restart: dict, actions: list[dict], start: float,
          end: float) -> tuple[float, float]:
    """When Home Assistant was not there to see anything. A start with no
    stop on record (a power cut) is down since the last line before it, and
    a stop with no start until the first one after."""
    a, b = restart["started"], restart["ended"]
    if restart["first"] == "started":
        a = max((x["ts"] for x in actions
                 if x["ts"] < episodes._set_up_from(restart)), default=start)
    elif restart["last"] == "stopped":
        b = min((x["ts"] for x in actions if x["ts"] > b), default=end)
    return a, b


def _named(ways: list[tuple], least: int = 0) -> tuple[list[tuple], int]:
    """The first `NAMED` of them in order (``least`` where that is more), and
    how many are left to count. One is not: it is named."""
    ways, keep = sorted(ways), max(NAMED, least)
    keep += len(ways) == keep + 1
    return ways[:keep], len(ways[keep:])


def _told(ways: list[tuple]) -> list[str]:
    """As clauses, those with the same words as one."""
    told: dict[str, list[str]] = {}
    for *_order, name, what in ways:
        told.setdefault(what, []).append(name)
    return [f"{_and(who)} " + (what if len(who) == 1 else what.replace(
        "was ", "were ").replace("has ", "have ")) for what, who in told.items()]


def _and(words: list[str], comma: bool = False) -> str:
    """A list as a sentence says it, with a comma before its "and" where
    one of the words holds a comma or an "and" of its own."""
    comma = "," if comma or any(" and " in w or ", " in w for w in words[:-1]) else ""
    return (", ".join(words[:-1]) + f"{comma} and " + words[-1]
            if len(words) > 1 else "".join(words))


def night(actions: list[dict], house: dict, lifecycle, start: float,
          end: float, lo: float, hi: float, tz, *, current: bool,
          names: dict | None = None, pairs: dict | None = None,
          set_aside=(), gone=(), openers=(), since: dict | None = None) -> str:
    """The sentence about ``lo`` to ``hi``, a night inside ``start`` to
    ``end``, as it goes on after "Last night"; "" when there is nothing it
    can be about. ``current``: the window ends now, so ``house["live"]`` is
    how things stand at its end. ``names`` and ``pairs`` say which sensors
    and lock are one door's (`closures.own_sensors`, `closures.door_pairs`),
    and ``set_aside`` is what the owner said to leave out, which only ever
    weakens what is said of the rest; a lock never is. ``gone`` is what its
    own network has not heard from (`checks.network.dropped_entities`), which
    is said and nothing it reads is,
    ``openers`` the locks that are no door's (`closures.opener_locks`), and
    ``since`` since when each closure has read open (`closures.standing`)."""
    live = house.get("live") or {}
    restarts = episodes.restart_episodes(lifecycle or [])
    things = _things(actions, house.get("classes") or {}, live,
                     house.get("opened") or {}, restarts, start, end)
    for eid in openers:
        if eid in things and not things[eid].changes:
            del things[eid]
    # Its state is only the last thing it said, unless it has spoken since.
    lost = {e for e in gone if e in things and not things[e].changes}
    for eid in lost:
        things[eid].first, things[eid].unheard = None, [(start, end)]

    def clock(ts: float) -> str:
        at = dt.datetime.fromtimestamp(ts, tz)
        return numfmt.house_clock(at.hour, at.minute)

    def when(verb: str, at: list[float]) -> str:
        if len(at) == 1:
            return f"{verb} at {clock(at[0])}"
        if len(at) < 4:
            return f"{verb} {numfmt.times(len(at))} ({_and([clock(t) for t in at])})"
        return (f"{verb} {numfmt.times(len(at))} between {clock(at[0])} and "
                f"{clock(at[-1])}")

    # The other word on each door: its own lock, and its second sensor.
    others: dict[str, set[str]] = {
        s: {lock} for s, lock in closures.own_sensors(live, names).items()}
    twin: dict[str, str] = {}
    for sensor, pair in (pairs or {}).items():
        lock, contact = str(pair.get("lock") or ""), str(pair.get("contact") or "")
        others.setdefault(sensor, set()).update({lock, contact})
        others.setdefault(contact, set()).update({lock, sensor})
        if contact not in set_aside:
            twin[sensor] = contact

    def denied(eid: str, a: float, b: float) -> str:
        """What else on the same door read shut all the way from a to b."""
        for other in sorted(others.get(eid) or ()):
            t = things.get(other)
            if (t and (t.lock or other not in set_aside)
                    and not t.unheard_s(a, b)
                    and t.at(a) in closures.SHUT_STATES
                    and not any(a < ts <= b for ts, *_ in t.changes)):
                return ("its lock read locked" if t.lock
                        else "the door's other sensor read closed")
        return ""

    # How the house stands, and not something the night did.
    weeks = {e for e, ts in (since or {}).items() if e in things
             and ts <= lo - closures.STANDING_S
             and not (things[e].changes or things[e].unlogged)}
    alarms, ways, stood, unheard, doubt, ignored = [], [], [], [], False, set()
    for eid, t in things.items():
        wrong = _wrong(eid, t.klass)
        if wrong:
            at = [a for a, _b, _seen in t.spans({wrong[0]}, lo, hi) if a]
            if at:
                alarms.append((at[0], t.name, when(wrong[1], at)))
        if not way_in(eid, t.klass):
            continue
        spans = t.spans(closures.OPEN_STATES, lo, hi)
        if eid in set_aside and not t.lock:
            if any(a and not denied(eid, a, b or hi) for a, b, _seen in spans):
                ignored.add(t.name)
            continue
        if eid in lost:
            unheard.append((not t.lock, t.name))
            continue
        said, does = ("unlocked", "unlocked") if t.lock else ("open", "opened")
        parts, trips = [], []
        double = things.get(twin.get(eid, ""))
        for a, b, seen in spans:
            x, y = a or lo, b or hi
            if double and any((c or lo) <= y and x <= (d or hi) for c, d, _s in
                              double.spans(closures.OPEN_STATES, lo, hi)):
                continue        # the door's contact says the same
            against = denied(eid, x, y)
            if against:
                doubt = True
                if a:
                    parts.append(f"read open at {clock(a)} while {against}")
            elif eid in weeks and not a and not b:
                parts.append(f"has read {said} for over a week")
            elif not a:
                parts.append(f"was {said} until {clock(b)}" if b else
                             f"was {said} all night"
                             if t.unheard_s(lo, hi) <= UNHEARD_S
                             else f"was {said} at {clock(lo)}")
            elif not seen:
                parts.append(f"was found {said} at {clock(a)}")
            elif len(spans) == 1 and b and b - a >= LONG_S:
                parts.append(f"was {said} from {clock(a)} to {clock(b)}")
            else:
                trips.append(a)
        if trips:
            parts.append(when(f"was {does}", trips))
        stays = bool(spans) and spans[-1][1] is None
        if parts and stays and spans[-1][0] and not (
                denied(eid, spans[-1][0], hi) or t.unheard_s(hi - 1, hi)):
            parts.append(f"was still {said} at {clock(hi)}")
        if parts and any(a or b for a, b, _s in spans):
            ways.append((not stays, t.lock, next((a for a, _b, _s in spans if a),
                                                 lo), t.name, " and ".join(parts)))
        elif parts:
            stood.append((eid in weeks, t.lock, t.name, parts[0]))

    blind = any(min(b, hi) - max(a, lo) > UNHEARD_S for a, b in
                (_down(r, actions, start, end) for r in restarts))
    clauses = [f"{name} {what}" for _at, name, what in sorted(alarms)]
    named, more = _named(ways)
    clauses += _told(named)
    if more:
        clauses.append(numfmt.count(more, "other")
                       + " read open or unlocked for part of the night")
    named, more = _named(stood)
    clauses += _told([w for w in named if not w[0]])
    by_name: dict[str, list[float]] = {}
    for r in restarts:
        if lo <= r["ended"] < hi:
            by_name.setdefault(r["name"], []).append(r["ended"])
    clauses += [when(name, at) for name, at in by_name.items()]

    doors = [t for e, t in things.items() if way_in(e, t.klass) and not t.lock
             and (t.klass or not e.startswith("cover."))]
    watched = [t for t in doors if t.id not in set_aside]
    locks = [t for t in things.values() if t.lock]
    silent = [t for t in watched + locks if t.unheard_s(lo, hi) > UNHEARD_S]
    heard = [t for t in watched if t not in silent]
    if heard and not any(not lock for _s, lock, *_rest in ways) and not any(
            not (long or lock) for long, lock, *_rest in stood):
        sure = (len(heard) == len(doors) and not blind and not doubt
                and not ignored and not any(t.id in weeks for t in doors)
                and all(t.at(lo) and not t.unlogged for t in doors))
        but = (_and(sorted(ignored)) if len(ignored) < 3 else
               numfmt.count(len(ignored), "door or window", "doors and windows"))
        clauses.append(
            "no door or window was " + ("opened" if sure else "seen to open")
            + (f" apart from {but}, which you told brAIn to ignore"
               if ignored else ""))
    if locks and current and not blind and all(
            t.at(lo) == "locked" and t not in silent and not t.unlogged
            and not any(lo < ts < hi for ts, *_ in t.changes)
            and (live.get(t.id) or {}).get("state") == "locked" for t in locks):
        clauses.append("every lock stayed locked" if len(locks) > 1
                       else f"{locks[0].name} stayed locked")
    silent = [t for t in silent if t.id not in lost]
    if silent:
        clauses.append((_and([t.name for t in silent]) if len(silent) < 3 else
                        numfmt.count(len(silent), "door, window or lock",
                                     "doors, windows and locks"))
                       + " did not answer for part of the night")
    clauses += _told([w for w in named if w[0]])
    if more:
        clauses.append(numfmt.count(more, "other")
                       + " stood open or unlocked all night")
    if unheard:
        # Every lock by name, before the rest: nobody knows if it is locked.
        named, more = _named(unheard, sum(not other for other, _name in unheard))
        who = [name for _other, name in named]
        if more:
            who.append(numfmt.count(more, "other"))
        clauses.append(f"{_and(who)} {'has' if len(who) == 1 else 'have'} "
                       "not been heard from for over a week")
    if not clauses:
        return ""
    return (f"between {clock(lo)} and {clock(hi)}, "
            f"{_and(clauses, comma=len(unheard) > 1)}.")


__all__ = ["night", "unknown", "way_in"]
