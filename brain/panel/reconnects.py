"""Doors, windows and blinds that lost connection and came back as they were.

A hub that reconnects reports its devices one by one, and some of them first
in a state they are not in: a shut blind reads open for a few seconds, then
closed. The logbook writes that down as an opening and a closing, and the
Timeline listed a row for each blind of the house that nobody had touched
(#3256).

Two things are read here, both off the changes alone:

* `settled_back`: the states a device passed through on its way back to the
  one it had. Only when the FIRST thing it said on its return was wrong, it was
  back in its earlier state within `SETTLE_S`, nothing is on record as the
  cause of any of it, and the earlier state is known. One that settles in
  another state was moved while nothing was watching, and one that came back
  right and moved after that was used: both keep their rows.
* `events`: going offline and coming back as it was, which is no opening and
  no closing either. `episodes._fold_dropouts` puts those with the burst or
  the restart they belong to, and `one_line` makes one row of the rest.
* `told`: a door or window that read open on its way back is never left out
  without a word. A battery contact may wake because it was opened and nothing
  here can tell, so a line says that it read open and for how long, and claims
  neither: the shared line, or one of its own where it came back alone or a
  burst or a restart took its outage. It is no opening either.

Pure: `episodes.group` is the only caller.
"""
from __future__ import annotations

import numfmt
from episode_words import _norm

# How long after its first word a device may take to settle. A real use this
# short, by one that was opened while it was offline, reads the same.
SETTLE_S = 180.0
KEEP = 40
OPEN = frozenset({"on", "open", "opening"})
# How many a sentence names; of more, the last place is a count.
NAMED = 3


def _uncaused(a: dict) -> bool:
    return (a.get("cause") or "unattributed") == "unattributed"


def settled_back(rows: list[dict], before: dict[str, str] | None,
                 openings, dropouts: frozenset, contact=lambda eid: False,
                 device=lambda eid: eid) -> tuple[set[int], list[dict]]:
    """The `id` of each state that was only passed through after a time
    offline. ``rows`` oldest first, ``before`` as in `episodes.group`,
    ``openings`` says whether an entity is one of these devices, ``contact``
    whether it is a door or a window rather than a blind, and ``device`` which
    device it is of, because a sensor's own battery entity returns with it.

    Second, for `told`, each time a shut contact read open first: its lines
    going offline (``gone``), the line it settled with (``back``), for how long
    it read open (``open_s``) and whether it came back ``alone``."""
    returns: list[tuple[float, str]] = []
    away = {eid for eid, st in (before or {}).items() if _norm(st) in dropouts}
    for a in rows:
        eid = str(a["entity_id"])
        if _norm(a.get("state")) in dropouts:
            away.add(eid)
        elif eid in away:
            away.discard(eid)
            if _uncaused(a):
                returns.append((float(a.get("ts") or 0), device(eid)))

    def alone(eid: str, ts: float) -> bool:
        return not any(
            abs(t - ts) <= SETTLE_S and d != device(eid) for t, d in returns)

    off: dict[str, list[dict]] = {}
    reads: list[dict] = []
    stood = {eid: _norm(st) for eid, st in (before or {}).items()
             if _norm(st) not in dropouts}
    gone: set[str] = {eid for eid, st in (before or {}).items()
                      if _norm(st) in dropouts}
    waiting: dict[str, list[dict]] = {}
    out: set[int] = set()
    for a in rows:
        eid, state = str(a["entity_id"]), _norm(a.get("state"))
        if not openings(eid):
            continue
        if state in dropouts:
            gone.add(eid)
            off.setdefault(eid, []).append(a)
            continue
        run = waiting.get(eid)
        if run is not None and (
                not _uncaused(a) or float(a.get("ts") or 0)
                - float(run[0].get("ts") or 0) > SETTLE_S):
            # It did not settle back: what it said is what happened.
            stood[eid] = _norm(run[-1].get("state"))
            del waiting[eid]
            run = None
        if run is not None:
            if state == stood[eid]:
                out.update(id(x) for x in run)
                read = _open_for([*off.get(eid, ()), *run], a)
                if read is not None and contact(eid):
                    reads.append({
                        "gone": off[eid], "back": a, "open_s": read,
                        "alone": alone(eid, float(run[0].get("ts") or 0))})
                del waiting[eid]
            else:
                run.append(a)
        elif (eid in gone and _uncaused(a)
              and stood.get(eid) not in (None, state)):
            waiting[eid] = [a]
        else:
            stood[eid] = state
        gone.discard(eid)
        if eid not in waiting:
            off.pop(eid, None)
    return out, reads


def _open_for(lines: list[dict], back: dict) -> float | None:
    """How long a device read open before the line it settled with, not
    counting the time it was offline again. None when it never did."""
    told = sorted([*lines, back], key=lambda a: float(a.get("ts") or 0))
    spans = [float(b.get("ts") or 0) - float(a.get("ts") or 0)
             for a, b in zip(told, told[1:]) if _norm(a.get("state")) in OPEN]
    return sum(spans) if spans else None


def events(rows: list[dict], changed: set[int], over, openings, active,
           dropouts: frozenset) -> list[tuple[list[dict], dict]]:
    """Each time one of these devices went offline and came back as it was:
    its lines going offline, and the one it came back with. ``over`` holds
    the `id` of the lines a restart has already taken. One that was open in
    the window is left alone: its row runs on through it and says so."""
    off: dict[str, list[dict]] = {}
    stood: dict[str, str] = {}
    out = []
    for a in rows:
        eid, state = str(a["entity_id"]), _norm(a.get("state"))
        if not openings(eid):
            continue
        if state in dropouts:
            if id(a) not in over:
                off.setdefault(eid, []).append(a)
            continue
        gone = off.pop(eid, None)
        if (gone and _uncaused(a) and id(a) not in changed
                and not active(stood.get(eid, ""))):
            out.append((gone, a))
            continue
        stood[eid] = state
    return out


def row(gone: list[dict], back: dict, counted: int, source: str,
        name: str) -> dict:
    """One event as a row shaped like a burst (`episodes._mass_changes`), for
    `episodes._fold_dropouts`. It ends where it began, so that one offline for
    hours does not gather everything that dropped out meanwhile; ``_back`` is
    when it returned."""
    eid, ts = str(back["entity_id"]), float(gone[0].get("ts") or 0)
    state = str(back.get("state") or "")
    return {
        "subject": "system", "kind": "mass", "reconnect": True,
        "entity_id": "", "name": name,
        "started": ts, "ended": ts, "count": counted, "first": "", "last": "",
        "states": [{"ts": float(a.get("ts") or 0), "state": str(a.get("state")),
                    "cause": "unattributed", "by_name": "", "entities": 1}
                   for a in (back, gone[0])],
        "causes": {"unattributed": counted}, "cause": "unattributed",
        "by_name": "", "entities": [eid], "devices": 1, "integration": source,
        "offline": 0, "open": False, "duration_s": 0.0,
        "_last": {eid: state}, "_back": float(back.get("ts") or 0),
    }


def one_line(episodes: list[dict], join_s: float) -> list[dict]:
    """The rows of `row` that belong to no burst and no restart, as one: how
    many devices, and how many times when that was more than once."""
    mine = sorted((e for e in episodes if e.get("reconnect")),
                  key=lambda e: e["started"])
    if not mine:
        return episodes
    names: dict[str, str] = {}
    times, last = 0, None
    for e in mine:
        names.setdefault(e["entities"][0], e["name"])
        if last is None or e["started"] - last > join_s:
            times += 1
        last = e["started"]
    ended = max(e["_back"] for e in mine)
    said = sorted(names.values())
    states = sorted((s for e in mine for s in e["states"]),
                    key=lambda s: s["ts"], reverse=True)
    whole = {**mine[0], "ended": ended,
             "count": sum(e["count"] for e in mine),
             "states": states[:KEEP], "entities": sorted(names)[:KEEP],
             "devices": len(names),
             "duration_s": max(0.0, ended - mine[0]["started"]),
             "name": (" and ".join(said) if len(said) < 3
                      else f"{len(said)} doors, windows and blinds")
             + " went unavailable and came back"
             + (f" · {times} times" if times > 1 else "")}
    whole["causes"] = {"unattributed": whole["count"]}
    sources = {e["integration"] for e in mine}
    whole["integration"] = sources.pop() if len(sources) == 1 else ""
    if times > 1:
        # Not one outage from the first to the last of them.
        whole.update(times=times, last_at=ended)
    return [e for e in episodes if not e.get("reconnect")] + [whole]


def _for(seconds: float) -> str:
    if seconds < 1:
        return "a moment"
    return (numfmt.count(round(seconds), "second") if seconds < 120
            else f"about {round(seconds / 60)} minutes")


def _read_open(reads: list[dict], called, alone: bool) -> str:
    """The sentence naming what read open on its way back: `NAMED` of them at
    most, the longest first, and then how many more did. ``alone`` where the
    line is about nothing else."""
    longest: dict[str, float] = {}
    names: dict[str, str] = {}
    for x in reads:
        eid = str(x["back"]["entity_id"])
        longest[eid] = max(longest.get(eid, 0.0), x["open_s"])
        names[eid] = called(x["back"])
    order = sorted(longest, key=lambda e: (-longest[e], names[e]))
    if len(order) == 1:
        who, most = "It" if alone else names[order[0]], _for(longest[order[0]])
        return (f" {who} read open for {most} first." if len(reads) == 1
                else f" {who} read open first, for {most} at most.")
    if len(order) <= NAMED:
        each = [f"{names[e]} ({_for(longest[e])})" for e in order]
        return f" {', '.join(each[:-1])} and {each[-1]} read open first."
    return (f" {', '.join(names[e] for e in order[:NAMED - 1])} and "
            f"{len(order) - NAMED + 1} more read open first, for "
            f"{_for(longest[order[0]])} at most.")


def told(episodes: list[dict], reads: list[dict], called, source,
         join_s: float) -> list[dict]:
    """The rows with `one_line`'s, and every one of `settled_back`'s ``reads``
    said once: on the shared line where its outage is in it; on a line of its
    own for each device that came back alone; and on one more line for those
    whose outage a burst or a restart took, whose rows say nothing of what
    came back. ``called`` is a device's name with the kind of thing it is and
    ``source`` its integration, both by the line it came back with."""
    out = one_line(episodes, join_s)
    shared = {(e["entities"][0], e["_back"])
              for e in episodes if e.get("reconnect")}
    groups: dict[str, list[dict]] = {}
    for x in reads:
        eid = str(x["back"]["entity_id"])
        here = (eid, float(x["back"].get("ts") or 0)) in shared
        groups.setdefault(eid if x["alone"] else "shared" if here else "taken",
                          []).append(x)
    for key, mine in groups.items():
        if key == "shared":
            line = out[-1]              # where `one_line` puts it
        else:
            line = one_line([row(x["gone"], x["back"], len(x["gone"]) + 1,
                                 source(x["back"]), called(x["back"]))
                             for x in mine],
                            join_s if key == "taken" else -1.0)[0]
            out = [line, *out]
        line["name"] += "." + _read_open(mine, called, line["devices"] == 1)
    return out
