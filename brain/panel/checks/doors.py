"""A door that is watched twice, by its lock and by a sensor of its own.

Many smart locks carry a door sensor beside the bolt, and many of those
doors have a contact sensor on the frame as well (`closures.door_pairs`).
Two checks read the pair:

* `dev.door_disagree`: the two sensors say different things about the door;
* `dev.lock_stale`: the door opened while its lock went on reading locked.

**One report per fault, not one per time the door closes.** A lock's sensor
stuck on "open" agrees with the frame each time the door really is open and
disagrees again each time it shuts. What ends a report is therefore the
suspect sensor itself changing, never the other one happening to match it,
and what was already said about a sensor that has not changed since is kept
(`note_told`) so a card that was dismissed is not filed again.

Both read `snap["doors"]` (`door_history`): the recorder's rows for the
sensors and locks of each pair, and what was told before.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import logging
import math
import os
import time

from ._util import (BROKEN_RULE, RETIRED_RULE, CouldNotLook, House, _and_words,
                    after_restart, clock, join_names, num, parse_ts, when)

log = logging.getLogger("brain.checks.doors")

DISAGREE = "dev.door_disagree"
STALE = "dev.lock_stale"

# How far back the pair's history is read. Longer than most recorders keep.
HISTORY_DAYS = 14
# How long both sensors have to have held their readings before a
# disagreement is a fault: a lock's sensor reporting a few seconds behind
# the contact is radio, not a fitting.
DISAGREE_SETTLE_S = 15 * 60
# A sensor that sat still through this many full openings and closings the
# other one saw is stuck.
STUCK_CYCLES = 3
# Two reports of one moment (the bolt, the door) this close together are
# one moment told late, not a contradiction.
SAME_MOMENT_S = 60
# How long an opening with the lock reading locked stays worth a card.
STALE_RECENT_S = 2 * 86400
# How many of its openings a card names.
STALE_NAMED = 3

TOLD_FILE = os.environ.get("BRAIN_DOORS_TOLD_FILE", "/data/doors-told.json")

# The fixed role each sensor is called by, everywhere the household reads
# the row (#1844): two sensors on one door often have nearly one name.
ROLE_LOCK = "the sensor in the lock"
ROLE_FRAME = "the sensor on the door frame"


def pairs_of(house: House) -> dict:
    """`closures.door_pairs` over this snapshot's registries."""
    import closures  # noqa: PLC0415

    return closures.door_pairs(house.states, house.entities,
                               list(house.devices.values()),
                               house.snap.get("areas"))


# ---------------------------------------------------------------------------
# What was read, and what was said
# ---------------------------------------------------------------------------

async def door_history(session, snap: dict, now: float) -> dict:
    """``{"series": {entity: points} | None, "part": bool, "told": {...}}``
    for the doors watched twice. No such door asks nothing; None is a
    recorder that did not answer, for some of them only when ``part``."""
    import closures  # noqa: PLC0415 — panel-local

    out = {"series": {}, "part": False, "told": told()}
    try:
        ids = sorted({eid for sensor, pair in pairs_of(House(snap)).items()
                      for eid in (sensor, *pair.values())})
        if ids:
            end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
            out["series"] = await closures.fetch_history(
                session, ids, end - dt.timedelta(days=HISTORY_DAYS), end,
                whole=True)
    except closures.PartHistory as exc:
        log.info("the doors' history came back in part: %s", exc)
        out.update(series=None, part=True)
    except Exception as exc:  # noqa: BLE001 — said by the check, not here
        log.debug("could not read the doors' history: %s", exc)
        out["series"] = None
    return out


def told(path: str | None = None) -> dict:
    """``{"disagree": {sensor: {"at", "suspect", "reads"}}, "stale": {lock: {"from",
    "upto", "text"}}}``: what the two checks have already said. An entry
    whose times are not times is no entry. Never raises."""
    try:
        with open(path or TOLD_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = None
    raw = raw if isinstance(raw, dict) else {}
    return {part: {k: v for k, v in raw[part].items() if isinstance(v, dict)
                   and all(_is_time(v.get(t)) for t in times)}
            if isinstance(raw.get(part), dict) else {}
            for part, times in (("disagree", ("at",)),
                                ("stale", ("from", "upto")))}


def _is_time(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def note_told(snap: dict, found, filed, now: float | None = None,
              path: str | None = None) -> None:
    """Keep what a pass put in front of the household: the rows it filed
    and those already on the list (their transient `_door`). A suspect that
    has really changed since is forgotten, so its next fault is news. Never
    raises."""
    now = time.time() if now is None else now
    path = path or TOLD_FILE
    if not os.path.isdir(os.path.dirname(path) or "."):
        return
    try:
        was = told(path)
        house = House(snap)
        kept = {part: dict(rows) for part, rows in was.items()}
        for sensor, row in was["disagree"].items():
            if _moved_since(house, row):
                del kept["disagree"][sensor]
        texts = {r.get("text") for r in filed or ()}
        for row in found or ():
            said = row.get("_door")
            if not isinstance(said, dict) or not (
                    said.get("on_list") or row.get("text") in texts):
                continue
            if said["part"] == "disagree":
                kept["disagree"].setdefault(said["key"], {
                    "at": int(now), "suspect": said["suspect"],
                    "reads": said["reads"]})
            else:
                kept["stale"][said["key"]] = {
                    "from": said["from"], "upto": said["upto"],
                    "text": row["text"]}
        if kept != was:
            import atomic_write  # noqa: PLC0415 — panel-local
            atomic_write.write_text(path, json.dumps(kept))
    except Exception as exc:  # noqa: BLE001 — a lost note repeats one card
        log.debug("could not keep what was said about the doors: %s", exc)


def _series(house: House) -> dict:
    """The pairs' history, {} where nothing answered: `_reads` then has the
    live states alone."""
    doors = house.snap.get("doors")
    return (doors.get("series") or {}) if isinstance(doors, dict) else {}


def _must_have(house: House, *, all_of_it: bool = True) -> None:
    """Raise `CouldNotLook` over a history that came back in part, where one
    sensor's changes would be held against another's missing ones, and
    (``all_of_it``) over one that did not come at all. A pass that never
    asked (no ``doors`` key) did not look either: it must clear no card."""
    doors = house.snap.get("doors")
    if not isinstance(doors, dict) or doors.get("series") is None and (
            all_of_it or doors.get("part")):
        raise CouldNotLook("the recorder did not answer for every door that "
                           "has two sensors")


def _told(house: House, part: str) -> dict:
    return ((house.snap.get("doors") or {}).get("told") or {}).get(part) or {}


def _reads(house: House, eid: str) -> list[tuple[float, bool | None]]:
    """What this sensor or lock has read, oldest first and ending with now:
    (when, open or unlocked). None is a time it said nothing."""
    import closures  # noqa: PLC0415 — panel-local

    rows = closures._reads(_series(house).get(eid))  # noqa: SLF001
    st = house.states.get(eid) or {}
    live = str(st.get("state") or "").lower()
    value = (live in closures.OPEN_STATES if live in
             closures.OPEN_STATES | closures.SHUT_STATES else None)
    if not rows or rows[-1][1] is not value:
        at = parse_ts(st.get("last_changed"))
        if at is not None:
            rows = [*rows, (max(at, rows[-1][0]) if rows else at, value)]
    return rows


def _held(rows: list) -> tuple[bool | None, float | None, bool]:
    """``(what it last read, since when, whether that change was seen)``. A
    dropout or a restart in between is not a change: only a different
    reading is. Not seen: it has read this for as long as history goes."""
    value = since = None
    seen = False
    for at, reads in rows:
        if reads is None or reads is value:
            continue
        seen = value is not None
        value, since = reads, at
    return value, since, seen


def _moved_since(house: House, said: dict) -> bool:
    """Whether the suspect has really changed since it was reported. With no
    history of it, only a different reading says so: its live stamp is new
    after every restart."""
    suspect = str(said.get("suspect") or "")
    value, since, seen = _held(_reads(house, suspect))
    if suspect in _series(house):
        return seen and since > (num(said.get("at")) or 0.0)
    return (value is not None and isinstance(said.get("reads"), bool)
            and value is not said["reads"])


def _in_force(rows: list, start: float, end: float) -> set:
    """Every reading in force at some moment of a stretch."""
    out, before = set(), None
    for at, reads in rows:
        if at <= start:
            before = reads
        elif at <= end:
            out.add(reads)
    return out | {before}


def _changes(rows: list, to: bool) -> list[float]:
    """When it went to ``to`` straight from the other reading: a change
    across a dropout happened at a time nobody knows."""
    return [at for (_was_at, was), (at, reads) in zip(rows, rows[1:])
            if reads is to and was is (not to)]


def _cycles(still: list, other: list, lock: list | None = None) -> int:
    """How many times ``other`` saw the door open and close since ``still``
    last changed. With ``lock``, only openings the lock was not locked for
    count: a sensor that flutters behind a thrown bolt saw no opening."""
    value, since, _seen = _held(still)
    if value is None:
        return 0
    after = since + SAME_MOMENT_S
    opened = [t for t in _changes(other, True) if t > after and (
        lock is None or True in _in_force(
            lock, t - SAME_MOMENT_S, t + SAME_MOMENT_S))]
    return min(len(opened),
               len([t for t in _changes(other, False) if t > after]))


def _stuck(house: House, sensor: str, pair: dict) -> tuple[str, int]:
    """``(the one of the two that is stuck, the cycles it sat through)``."""
    mine, frame = _reads(house, sensor), _reads(house, pair["contact"])
    count = _cycles(mine, frame)
    if count >= STUCK_CYCLES:
        return sensor, count
    count = _cycles(frame, mine, _reads(house, pair["lock"]))
    return (pair["contact"], count) if count >= STUCK_CYCLES else ("", 0)


def _corrected(house: House, eid: str, check_id: str) -> bool:
    """Whether the household has said this sensor is not to be believed: an
    answer on one of these two checks' own cards about it, that it is broken
    or not in use, or Stop watching. Never a rule from a look's case
    (`exception:resident`): that is written on every entity the case cited,
    and "we leave it open on warm days" is about the door, not its sensor.

    `House.should_report` keeps every such answer off a sensor whose device
    carries a lock, so that a lock is never silenced by the way. What stands
    down here is only what rests on the sensor they corrected; the lock and
    the other sensor go on being read. A protected entity keeps its floor.
    """
    import corrections  # noqa: PLC0415 — lazy: it imports the stores

    own = {DISAGREE, STALE}
    rules = house._rules_of(eid)  # noqa: SLF001 — the one reader of them
    text = None
    for rule_id, rule in rules.items():
        rule = rule if isinstance(rule, dict) else {}
        if rule_id in own or (
                rule_id in ("*", BROKEN_RULE, RETIRED_RULE)
                and not house._never_covered(eid, check_id)):  # noqa: SLF001
            text = str(rule.get("text") or "")
            break
    if text is None:
        answers = (house.snap.get("answers") or {}).get(eid) or {}
        wrong = [answers[c] for c in sorted(own) if int(
            (answers.get(c) or {}).get("wrong") or 0)]
        if wrong:
            text = str((wrong[0].get("notes") or [""])[-1])
        elif not house._never_covered(eid, check_id):  # noqa: SLF001
            # Said of this one sensor and nothing else (`House.said_broken`'s
            # words, less its floor for whatever shares a device with a lock).
            words = str((house.snap.get("said_broken") or {}).get(eid) or "")
            text = words if words and corrections.says_sensor_broken(
                words) else None
    if text is None:
        return False
    house._note({"kind": "exception", "subject": eid,  # noqa: SLF001
                 "check": check_id,
                 "reason": str(text) or "you said this sensor is wrong",
                 "text": "you corrected this sensor"})
    return True


def _opening(name: str) -> str:
    """A name as a sentence or a title starts with it: a thing nobody named
    is called "the lock …"."""
    return name[:1].upper() + name[1:]


def _on_list(house: House, check_id: str, text: str, eids) -> bool:
    """Whether the row is on the list, or its chore is open on To Do. A
    snapshot that could not read the list answers yes: the store drops a row
    it holds, and leaving one out would take it off the list."""
    cards = house.snap.get("cards")
    if not isinstance(cards, dict):
        return True
    if text in (cards.get(f"check:{check_id}") or {}).values():
        return True
    chores = (house.snap.get("standing") or {}).get("todo") or ()
    return any(eid in chores for eid in eids)


# ---------------------------------------------------------------------------
# The two sensors disagree
# ---------------------------------------------------------------------------

def _names(house: House, sensor: str, contact: str) -> str:
    """Which sensor is which by name, when the names tell them apart."""
    import closures  # noqa: PLC0415 — panel-local

    mine, frame = house.shown_name(sensor), house.shown_name(contact)
    kind = closures._KIND_WORDS | {"sensor", "contact"}  # noqa: SLF001
    if (closures._words(mine) - kind == closures._words(frame) - kind  # noqa: SLF001
            or difflib.SequenceMatcher(
                None, mine.casefold(), frame.casefold()).ratio() > 0.8):
        return ""
    return (f" In Home Assistant {ROLE_LOCK} is {mine} and {ROLE_FRAME} is "
            f"{frame}.")


def _days(seconds: float) -> str:
    n = max(1, int(seconds // 86400))
    return f"{n} day{'' if n == 1 else 's'}"


def _began(house: House, eid: str, now: float, stuck: bool) -> str:
    """The start of the row's `detail`: since when, off the recorded change
    and never off the edge of what was read or the stamp a restart gave.
    A stuck sensor has no moment worth a clock time, only how long."""
    _value, since, seen = _held(_reads(house, eid))
    if since is None or eid not in _series(house) and (
            not seen and after_restart(house.snap, since) is not None):
        return ""
    if stuck or not seen:
        least = "" if seen else "at least "
        if now - since < 86400:
            return ""
        return (f"{'Stuck for' if stuck else 'For'} {least}"
                f"{_days(now - since)}: ")
    return (f"Since {_moment(since)}, " if now - since < 2 * 86400
            else f"Since {when(since)}, ")


def _shown(house: House, sensor: str, pair: dict, stuck: str, count: int,
           now: float) -> dict:
    """The title, the detail and the step the household reads (#1844): each
    sensor by its fixed role, and nothing said of the door that the frame
    sensor or the lock does not say."""
    contact, lock = pair["contact"], pair["lock"]
    name = _opening(house.shown_name(lock))
    mine, since, seen = _held(_reads(house, sensor))
    frame, frame_since, frame_seen = _held(_reads(house, contact))
    bolt = str((house.states.get(lock) or {}).get("state") or "").lower()
    calibrate = f"calibrate {ROLE_LOCK} again in the lock's own app."
    again = calibrate.replace(ROLE_LOCK, "it")

    def word(value) -> str:
        return "open" if value else "closed"

    def held(value, at, known) -> str:
        return (f"has read {word(value)} since {when(at)}" if known else
                f"has read {word(value)} since at least {when(at)}"
                if now - at < 86400 else
                f"has read {word(value)} for at least {_days(now - at)}")

    if stuck == contact:
        return {
            "headline": f"{name}: {ROLE_FRAME} seems stuck",
            "shown_detail": (
                f"{ROLE_FRAME.capitalize()} "
                f"{held(frame, frame_since, frame_seen)}, while {ROLE_LOCK} "
                f"has seen the door open and close {count} times. brAIn goes "
                f"by {ROLE_FRAME}, so it can get this door wrong until it is "
                f"put right.{_names(house, sensor, contact)}"),
            "fix": (f"Check {ROLE_FRAME}: that its magnet lines up and its "
                    "battery is good.")}

    never = (f" It {held(mine, since, seen)}, through {count} openings and "
             f"closings that {ROLE_FRAME} saw." if stuck else "")
    title = f"{name}: its own door sensor seems wrong"
    step = f"Check {ROLE_LOCK}. If nothing is in its way, {again}"
    if mine is frame:
        said = f"{ROLE_LOCK.capitalize()} does not follow the door.{never}"
    elif frame:
        said = (f"The door reads open: {ROLE_FRAME} says so. "
                f"{ROLE_LOCK.capitalize()} says closed.{never} brAIn takes "
                "the door as open.")
        if not stuck:
            title = f"{name}: the door's two sensors disagree"
            step = (f"Look at the door. If it is open, {calibrate} If it is "
                    f"shut, check {ROLE_FRAME}.")
    elif bolt == "locked":
        said = (f"The door reads shut and locked: {ROLE_FRAME} says closed "
                f"and the lock says locked. Only {ROLE_LOCK} says open."
                f"{never} brAIn takes the door as shut.")
    else:
        door = ("The door reads shut but unlocked: "
               f"{ROLE_FRAME} says closed and the lock says unlocked."
               if bolt == "unlocked" else
               f"The door reads shut: {ROLE_FRAME} says closed. The lock is "
               "not saying whether it is locked.")
        said = f"{door} {ROLE_LOCK.capitalize()} says open.{never}"
        if not stuck:
            title = f"{name}: the door's two sensors disagree"
            step = f"Check that the door is shut. If it is, {calibrate}"
    return {"headline": title, "fix": step,
            "shown_detail": said + _names(house, sensor, contact)}


def door_disagree(snap: dict, now: float) -> list[dict]:
    """A lock's own door sensor that contradicts the door's contact sensor.

    One row per door for as long as the suspect of the two has not changed:
    the text names the two sensors and nothing that moves, so each pass
    finds the same row. What brAIn believes in the meantime is the contact's
    reading while the lock is locked (`closures.outvoted`); while it is
    unlocked, brAIn says the door is unlocked and never that it is open
    (`closures.disputed`).
    """
    house = House(snap)
    out = []
    pairs = pairs_of(house)
    if pairs:
        # A recorder that does not answer at all leaves the live states,
        # which say a disagreement without saying since when.
        _must_have(house, all_of_it=False)
    for sensor, pair in sorted(pairs.items()):
        contact, lock = pair["contact"], pair["lock"]
        text = (f"{house.label(sensor)} disagrees with "
                f"{house.label(contact)} about the same door")
        states = [house.states.get(eid) or {} for eid in (sensor, contact)]
        live = {str(st.get("state") or "").lower() for st in states}
        mine, mine_since, _seen = _held(_reads(house, sensor))
        frame, frame_since, _seen = _held(_reads(house, contact))
        said = _told(house, "disagree").get(sensor)
        same = bool(said) and not _moved_since(house, said)
        on_list = _on_list(house, DISAGREE, text, (sensor, contact))
        if mine is None or frame is None:
            if same and on_list:
                raise CouldNotLook("a door sensor on the list is not "
                                   "answering, and neither is its history")
            continue
        stuck, count = _stuck(house, sensor, pair)
        # A card already given stays until its suspect changes: the door
        # opening, a dropout or a restart is not the sensor put right.
        if not (same and on_list):
            if not live <= {"on", "off"}:
                continue
            if not stuck:
                changed = [parse_ts(st.get("last_changed")) for st in states]
                if len(live) != 2 or any(
                        t is None or now - t < DISAGREE_SETTLE_S
                        for t in changed):
                    continue
        if any([_corrected(house, eid, DISAGREE)
                for eid in (sensor, contact)]):
            continue
        subject = stuck or sensor
        if not house.should_report(subject, DISAGREE):
            continue
        if same and not on_list:
            house.gave_up(DISAGREE, [{"entity_id": subject, "text": text}],
                          "brAIn has said this once, and that sensor has not "
                          "changed since", kind="explained")
            continue
        # What the suspect holds, and so the two readings that contradict,
        # which the other sensor coming round for a while does not change.
        reads = (not frame) if stuck == contact else mine
        began = _began(house, contact if stuck == contact else
                       sensor if stuck or same or mine_since >= frame_since
                       else contact, now, bool(stuck))
        lock_word = str((house.states.get(lock) or {}).get("state") or "")
        said_open, said_shut = ((house.label(sensor), house.label(contact))
                                if reads else
                                (house.label(contact), house.label(sensor)))
        believed = (
            "While the lock is locked and the contact sensor reads closed, "
            "brAIn takes the door as shut; while the lock is unlocked, brAIn "
            "says it is unlocked and never that it is open; whenever the "
            "contact sensor reads open, brAIn takes the door as open."
            if reads else
            "brAIn takes the door as open while the contact sensor says so.")
        # The stuck one, else the one that sat still longest.
        suspect = stuck or (sensor if mine_since <= frame_since else contact)
        out.append({
            "text": text,
            # `text` and `detail` stay the row's key and what it is
            # compared by; the household reads `_shown`.
            **_shown(house, sensor, pair, stuck, count, now),
            "detail": (f"{began}{said_open if began else _opening(said_open)} has read open and "
                       f"{said_shut} closed, with "
                       f"{house.label(lock)} {lock_word or 'in an unknown state'}. "
                       f"{believed}"),
            "severity": "warning",
            "fixable": False,
            "entity_id": subject,
            "evidence": [{"entity": sensor, "value": "on" if mine else "off"},
                         {"entity": contact,
                          "value": "on" if frame else "off"}],
            "_door": {"part": "disagree", "key": sensor, "on_list": on_list,
                      "suspect": suspect,
                      "reads": mine if suspect == sensor else frame},
        })
    return out


# ---------------------------------------------------------------------------
# The door opened, and the lock went on reading locked
# ---------------------------------------------------------------------------

def says_reads_wrong(reason: str) -> bool:
    """Whether a Wrong on one opening says the lock or its sensor is broken
    or finished with, in the words every reader already takes for that. Only
    then is it an answer about the next opening too (`one_event`)."""
    import corrections  # noqa: PLC0415 — lazy: it imports the stores

    return (corrections.says_sensor_broken(reason)
            or corrections.gone_for_good(reason))


def _moment(ts: float) -> str:
    return f"{when(ts)} at {clock(ts)}"


def lock_stale(snap: dict, now: float) -> list[dict]:
    """A door that opened while its lock read locked: the lock's state is an
    old one, or the bolt was thrown with the door open.

    One card a lock, named for the first opening it was filed for (the day
    and the time are in its text and stay, so an answer covers what it was
    given about and the next opening after it is news) and holding every
    later one. It stays for `STALE_RECENT_S` after the last of them, and
    then until the door has opened with the lock following. A Wrong answers
    the openings it was given about (`one_event`); only one that says the
    lock itself reads wrong stands the check down for it.
    """
    house = House(snap)
    out = []
    pairs = pairs_of(house)
    if pairs:
        _must_have(house)
    for sensor, pair in sorted(pairs.items()):
        contact, lock = pair["contact"], pair["lock"]
        frame, bolt = _reads(house, contact), _reads(house, lock)
        wrong, right = [], 0.0
        for at in _changes(frame, True):
            if now - at < SAME_MOMENT_S:
                continue        # the lock may still be about to say so
            read = _in_force(bolt, at - SAME_MOMENT_S, at + SAME_MOMENT_S)
            if read == {False}:
                wrong.append(at)
            elif True in read:
                right = at
        if not wrong or _stuck(house, sensor, pair)[0] == contact:
            continue
        said = _told(house, "stale").get(lock) or {}
        text = ((snap.get("cards") or {}).get(f"check:{STALE}") or {}).get(
            lock) or str(said.get("text") or "")
        on_list = bool(text) and _on_list(house, STALE, text, (lock,))
        # A card holds the openings from the one it was filed for; a new one
        # starts after the last that was said.
        shown = [t for t in wrong if (
            t >= (num(said.get("from")) or 0) if on_list
            else t > (num(said.get("upto")) or 0)
            and now - t <= STALE_RECENT_S)]
        if shown and now - shown[-1] > STALE_RECENT_S and right > shown[-1]:
            shown = []
        if not shown or _corrected(house, contact, STALE):
            continue
        rule = house._rules_of(lock).get(STALE)  # noqa: SLF001
        if (rule is None or says_reads_wrong(
                str((rule or {}).get("text") or ""))) \
                and not house.should_report(lock, STALE):
            continue
        name = house.label(lock)
        if not on_list:
            text = (f"{_opening(house.label(contact))} opened on {_moment(shown[0])} "
                    f"while {name} read locked")
        _value, since, seen = _held([r for r in bolt if r[0] <= shown[-1]])
        opened = [_moment(t) for t in shown]
        opened = (_and_words(opened) if len(opened) <= STALE_NAMED
                  else join_names(opened, STALE_NAMED))
        out.append({
            "text": text,
            "detail": (
                f"The door opened on {opened}. "
                f"{_opening(name)} has read locked since "
                + (_moment(since) if seen else f"before {when(since)}")
                + " and did not change when the door opened. Either Home "
                "Assistant is showing an old state for the lock, or the "
                "bolt was out while the door was open."),
            "fix": ("Look at the bolt and compare it with what Home "
                    "Assistant shows. Lock and unlock it once: if Home "
                    "Assistant does not follow, the lock has lost its "
                    "connection."),
            "severity": "warning",
            "fixable": False,
            "entity_id": lock,
            "evidence": [{"entity": lock, "value": "locked"},
                         {"entity": contact, "value": "on"}],
            "_door": {"part": "stale", "key": lock, "on_list": on_list,
                      "from": ((num(said.get("from")) or 0) if on_list
                               else shown[0]), "upto": wrong[-1]},
        })
    return out


CHECKS = [
    {"id": DISAGREE, "area": "devices",
     "title": "A lock's door sensor contradicts the door's contact sensor",
     "needs": ("states", "registry"), "run": door_disagree},
    {"id": STALE, "area": "devices",
     "title": "A door opened while its lock read locked",
     "needs": ("states", "registry"), "reads_history": True,
     "one_event": says_reads_wrong, "run": lock_stale},
]

__all__ = ["CHECKS", "door_history", "note_told", "pairs_of", "told"]
