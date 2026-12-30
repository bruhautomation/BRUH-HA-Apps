"""The washing that finished and is still in the machine.

Everything else in this package reads a state and asks whether it is
wrong. This asks a question no state answers at all: a dishwasher that
finished an hour ago and a dishwasher that finished an hour ago and was
emptied draw exactly the same watts, sit in exactly the same `off`, and
are the same row in every registry. `panel/appliances.py` measures the
first half — when a cycle actually ended, from the machine's own history
rather than a wattage somebody typed — and this is the part that decides
whether that is worth saying.

**Only what a person has to empty.** The measurement is universal: any
power sensor with an appliance's bimodal shape gets a profile, and the
API and the panel can read every one of them. The *chore* is narrower,
and it is narrowed by NAME — the one guess here, made deliberately and
in the direction where being wrong is cheap. A washer, a dryer and a
dishwasher are the three machines that finish and then wait for
somebody; a television, a kettle and an oven finish and are done. Not
recognising a machine costs a missing chore. Recognising the wrong one
costs a notification telling somebody to go and empty their TV, and that
is the notification that gets the whole feature turned off.

**It waits, and the wait is not a threshold on a state.** A cycle that
ended four minutes ago is a person standing at the machine. `QUIET_MIN`
is how long the house gets to deal with it before this is a chore at
all — and it is on top of the appliance's own measured settle time, so a
long dry phase never reads as a finish.

**And it stops asking.** Past `STALE_HOURS` the washing from yesterday
morning is not a chore, it is a fact about the week; the row clears
itself the moment the machine runs again, because a second cycle is
somebody having dealt with the first. What it cannot see is the machine
being emptied — nothing in the power draw says so — which is exactly
what the To-do list and the notification buttons are for: the ending is
a person's, and there is one press for it.
"""
from __future__ import annotations

import re

import numfmt

from . import _util
from ._util import (CHORE_CHECKS, CouldNotLook, House, clock, domain_of, num,
                    parse_ts, state_words, when)

# The three machines that finish and then wait for somebody. Matched
# against the entity's own name, lower-cased; see the module docstring
# for why this is a name and not a measurement.
WAITING_KINDS = {
    "washer": ("washing machine", "washer", "washing-machine"),
    "dryer": ("tumble dryer", "dryer", "tumble-dryer"),
    "dishwasher": ("dishwasher", "dish washer"),
}
# A name that also says it is one of these is the thing that SERVES the
# machine, not the machine: a booster fan in a dryer's vent duct is named
# for the dryer and draws like a small motor that runs and stops, so the
# measurement profiles it and the phrase above calls it the dryer. Whole
# words only ("fancy" is no fan). The same cheap-direction guess as the
# rest of the gate: a missed chore costs nothing, a false one costs the
# list.
NOT_THE_MACHINE = frozenset({
    "fan", "fans", "blower", "blowers", "booster", "boosters", "vent",
    "vents", "exhaust", "duct", "ducts", "ducting"})
_WORD_RE = re.compile(r"[a-z]+")

# What to call it in the sentence, which is not the entity's name: a
# sensor called "Utility Plug Power" is a washing machine to the check
# and "Utility Plug Power" to nobody.
KIND_NAMES = {"washer": "The washing machine", "dryer": "The dryer",
              "dishwasher": "The dishwasher"}

# On top of the appliance's own measured settle time. Somebody standing
# at the machine as it beeps does not need telling.
QUIET_MIN = 20.0
# Past this it is not a chore any more. Being told at lunchtime about
# yesterday's washing is how a list stops being read.
STALE_HOURS = 14.0
# More than this at once means the measurement moved, not the house.
MAX_ROWS = 3


def kind_of(name: str, world=None, entity_id: str = "") -> str:
    """Which of the three machines this name is, or "".

    Longest phrase first, so "washing machine" is not read as a dryer by
    a name that happens to contain both words.

    With `world` and the entity id, a confident `world_model` reading
    answers first — `Wasmachine` is a washer in any language — and the
    phrase match below is the fallback it always was.
    """
    if world and entity_id:
        import world_model  # noqa: PLC0415

        return world_model.chore_machine(
            world, entity_id, lambda: kind_of(name))
    text = str(name or "").lower()
    if NOT_THE_MACHINE & set(_WORD_RE.findall(text)):
        return ""
    best, longest = "", 0
    for kind, words in WAITING_KINDS.items():
        for word in words:
            if word in text and len(word) > longest:
                best, longest = kind, len(word)
    return best


# What `chore.waiting` says. Power shows a machine stopped and nothing ran
# since — never whether its drum is empty, which is why "still full" was
# marked Wrong — so that is said only where a door or contact sensor on the
# same machine has stayed shut since the cycle ended. `was` carries the old
# wording, so an answer given to it is an answer to this report.
FINISHED_TEXT = "{machine} finished a cycle and nothing has run since"
FULL_TEXT = "{machine} has finished and is still full"
DOOR_CLASSES = frozenset({"door", "opening"})


def _door_of(house: House, eid: str) -> str:
    for other in sorted(house.siblings(eid)):
        if domain_of(other) != "binary_sensor":
            continue
        attrs = (house.states.get(other) or {}).get("attributes") or {}
        if str(attrs.get("device_class") or "") in DOOR_CLASSES:
            return other
    return ""


def _door_since(house: House, eid: str, finished: float) -> str:
    """``"closed"`` when the machine's door has stayed shut since the cycle
    ended, ``"opened"`` when it has moved since, "" for no door to read."""
    door = _door_of(house, eid)
    if not door:
        return ""
    st = house.states.get(door) or {}
    changed = parse_ts(st.get("last_changed"))
    if st.get("state") == "off" and changed is not None and changed < finished:
        return "closed"
    if st.get("state") in ("on", "off"):
        return "opened"
    return ""


def _governed(house: House, eid: str, shape: dict) -> str:
    """What governs a stopped machine, when something does and says it is
    not time yet: the humidity it was measured to start at (its sensor
    still reads under that), or the set point on a humidifier entity of
    the same device (the room has reached it). "" for none. Read before
    `chore.waiting` files, because a dehumidifier that stopped in a dry room
    has finished nothing (#862)."""
    level = shape.get("runs_from_rh")
    rh = str(shape.get("humidity_entity") or "")
    if isinstance(level, (int, float)) and rh:
        try:
            now_rh = float((house.states.get(rh) or {}).get("state"))
        except (TypeError, ValueError):
            now_rh = None
        if now_rh is not None and now_rh < float(level) + DRY_MARGIN:
            return (f"{house.label(rh)} reads {now_rh:.0f}%, under the "
                    f"{float(level):.0f}% it starts at")
    for other in [eid] + house.siblings(eid):
        if domain_of(other) != "humidifier":
            continue
        attrs = (house.states.get(other) or {}).get("attributes") or {}
        try:
            target, current = float(attrs["humidity"]), float(
                attrs["current_humidity"])
        except (KeyError, TypeError, ValueError):
            continue
        if str(attrs.get("device_class") or "") == "dehumidifier" \
                and current <= target:
            return (f"the room is at {current:.0f}%, at or under its "
                    f"{target:.0f}% set point")
    return ""


def _answered_on_device(house: House, eid: str, check_id: str) -> str:
    """What the household said about this machine, or "": a Wrong given to
    either chore check (`CHORE_CHECKS`) about another entity of the same
    device (the plug, the humidity reading, the machine's own sensor) — the
    reason was about the machine, whichever entity the row led with — or an
    explanation stored against this entity itself (a Wrong that came with a
    reason, or a correction: "it only runs when that sensor reads over
    60%"), read by `House.owner_explained`. A machine the household has
    explained is not a chore, whatever its sensor reads now."""
    answers = house.snap.get("answers")
    if isinstance(answers, dict):
        for other in house.siblings(eid):
            for cid in sorted(CHORE_CHECKS | {check_id}):
                row = (answers.get(other) or {}).get(cid)
                if isinstance(row, dict) and int(row.get("wrong") or 0) >= 1:
                    return str((row.get("notes")
                                or ["you marked this wrong"])[-1])
    said = house.owner_explained(eid, CHORE_CHECKS | {check_id})
    return str(said["text"]) if said else ""


def waiting(snap: dict, now: float) -> list[dict]:
    """Appliances that finished a while ago and have not run since."""
    import appliances  # noqa: PLC0415

    store = snap.get("appliances") or {}
    shapes = store.get("entities") or {}
    recent = store.get("recent") or {}
    if not shapes:
        return []
    house = House(snap)

    hits = []
    for eid, shape in shapes.items():
        if not house.enabled(eid):
            continue
        kind = kind_of(shape.get("name") or house.name(eid) or eid,
                       house.world, eid)
        if not kind:
            continue
        if not house.should_report(eid, "chore.waiting"):
            continue
        reading = appliances.state_at(shape, recent.get(eid) or [], now)
        if reading.get("state") != appliances.FINISHED:
            continue
        finished = float(reading.get("finished_at") or 0)
        if not finished:
            continue
        ago_min = (now - finished) / 60.0
        if ago_min < QUIET_MIN or ago_min > STALE_HOURS * 60.0:
            continue
        if _rule_waits(house, snap, eid, "chore.waiting"):
            continue
        governs = _governed(house, eid, shape)
        if governs:
            house.gave_up("chore.waiting", [{"entity_id": eid}],
                          f"it stops by design: {governs}", kind="explained")
            continue
        said = _answered_on_device(house, eid, "chore.waiting")
        if said:
            house.gave_up("chore.waiting", [{"entity_id": eid}],
                          f"you answered this about the same device: {said}",
                          kind="explained")
            continue
        hits.append((finished, kind, eid, shape))

    # Oldest first: the one that has been sitting longest is the one to
    # deal with.
    hits.sort()

    out = []
    for finished, kind, eid, shape in hits:
        ago = int((now - finished) / 60.0)
        when = numfmt.ago_minutes(ago)
        door = _door_since(house, eid, finished)
        if door == "opened":
            continue        # its door has been opened since: emptied
        full = door == "closed"
        shut = (f"; {house.name(_door_of(house, eid))} has stayed shut"
                if full else "")
        out.append({
            # Stable across runs — the minutes change every pass and the
            # store dedupes on this text, so they live in `detail`. "Still
            # full" only where a door on the machine says it has stayed
            # shut: power cannot see whether a drum is empty.
            "text": (FULL_TEXT if full else FINISHED_TEXT).format(
                machine=KIND_NAMES[kind]),
            "was": [FULL_TEXT.format(machine=KIND_NAMES[kind])],
            "detail": (f"It stopped drawing power {when} "
                       f"(at {clock(finished)}), and nothing has run "
                       f"since{shut}. Measured from {house.name(eid)}: this "
                       f"machine draws about {shape.get('busy_w', 0):.0f}W "
                       f"running against {shape.get('idle_w', 0):.0f}W "
                       "idle, and goes quiet for up to "
                       f"{shape.get('settle_min', 0):.0f} minutes "
                       + ("mid-cycle." if shape.get("measured_settle")
                          else "mid-cycle (not yet measured here).")),
            "fix": ("Empty it if it needs emptying, then tick it off — "
                    "brAIn cannot see that you have, because an empty "
                    "machine and a full one draw exactly the same power. "
                    "It clears itself if the machine runs again."
                    if not full else
                    "Empty it, then tick it off. It clears itself when its "
                    "door is opened or the machine runs again."),
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "chore.waiting", out, MAX_ROWS,
        "{n} machines not on the list yet looked finished at once — past "
        "{limit} that is a measurement gone wrong, not a house full of "
        "washing")


# ---------------------------------------------------------------------------
# The same chore, read off the machine's own STATUS rather than its power
# ---------------------------------------------------------------------------
#
# A 3D printer whose integration publishes a print status — and a washer
# whose integration publishes an operation state — says when its job
# ended in words, and has no power sensor for the half above to profile.
# So `chore.job_done` reads the status, and reads it the only way that
# cannot be fooled by a status that has said `finish` since Tuesday: a
# TRANSITION, a running word followed by a finished word, read off the
# recorder. A finished word alone is not a job that just ended — a
# restart re-publishes it, and a printer left alone says it for days.
#
# Three closed vocabularies, matched on the state lower-cased with spaces
# and hyphens as underscores and an enum's dotted prefix dropped
# (`BSH.Common.EnumType.OperationState.Finished` is `finished`).
JOB_FINISHED = frozenset({"finish", "finished", "complete", "completed",
                          "done", "end", "ended"})
JOB_RUNNING = frozenset({"running", "run", "printing", "washing", "drying",
                         "rinsing", "spinning", "in_progress", "busy",
                         "active"})
# Words a running-then-finished history may pass THROUGH without either
# confirming or breaking it: a restart's unavailable, a pause mid-print.
# Anything else between the two (idle, failed, cancelled, offline) breaks
# the chain, and a broken chain says nothing.
JOB_PASS_THROUGH = frozenset({"unavailable", "unknown", "", "pause",
                              "paused"})
# The one kind only the status path has. A printer is matched on what its
# status entity is CALLED — the integration names it "Print status" — and
# not on "printer", because a label printer and an office printer are
# printers nobody takes a part off. Kept out of `WAITING_KINDS` on purpose:
# a plug called "3D printer" draws like anything else with a heater, and
# the power path's behaviour does not move.
PRINTER_WORDS = ("3d printer", "3d-printer", "3dprinter", "print status",
                 "print job")
JOB_TEXT = {
    "washer": "The washing machine has finished and is waiting to be emptied",
    "dryer": "The dryer has finished and is waiting to be emptied",
    "dishwasher": "The dishwasher has finished and is waiting to be emptied",
    "printer": "The 3D printer has finished and the print is waiting",
}
# How many status entities one checks pass asks the recorder about. One
# house has one printer and perhaps a washer; past this it is a house
# full of statuses that are not chores, and asking about them all is not
# what a checks pass is for.
JOB_FETCH_MAX = 6


def job_state(value) -> str:
    """A status word in the shape the vocabularies are written in."""
    text = str(value or "").strip().lower()
    text = text.rsplit(".", 1)[-1]
    return text.replace(" ", "_").replace("-", "_")


def _running(word: str) -> bool:
    return word in JOB_RUNNING or word.startswith("printing_")


def job_kind_of(name: str) -> str:
    """Which chore a status entity's name says it is, or "".

    The power path's own phrases first, then the printer's. Name only —
    `world_model`'s chore reading is asked of power sensors and has
    nothing to say about a status entity.
    """
    kind = kind_of(name)
    if kind:
        return kind
    text = str(name or "").lower()
    return "printer" if any(w in text for w in PRINTER_WORDS) else ""


def job_candidates(states: dict, now: float) -> list[str]:
    """Status entities worth asking the recorder about this pass.

    A `sensor` whose live state is a finished word, changed inside
    `STALE_HOURS`, on something whose name is a chore — newest first,
    then by id so two passes over the same house ask the same question,
    capped at `JOB_FETCH_MAX`. Pure, so the collector and the check
    agree about which entities a missing history leaves unread.
    """
    picked: list[tuple[float, str]] = []
    for eid, st in (states or {}).items():
        if domain_of(eid) != "sensor" or not isinstance(st, dict):
            continue
        if job_state(st.get("state")) not in JOB_FINISHED:
            continue
        changed = parse_ts(st.get("last_changed"))
        if changed is None or not 0 <= now - changed <= STALE_HOURS * 3600:
            continue
        name = (st.get("attributes") or {}).get("friendly_name") or ""
        if not job_kind_of(name):
            continue
        picked.append((changed, eid))
    picked.sort(key=lambda p: (-p[0], p[1]))
    return [eid for _changed, eid in picked[:JOB_FETCH_MAX]]


def job_finished_at(rows: list, now: float) -> float | None:
    """When the job that is finished now ended, or None if none did.

    Walked newest first: through finished words (each one moves the
    finish earlier, so a restart that re-published `finish` does not make
    a forty-minute-old job look two minutes old) and the pass-through
    words, until a running word — which confirms it — or anything else,
    which does not. A history that never reached a running word is a
    status that has said "finished" all along.
    """
    seq = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        ts = parse_ts(row.get("last_changed") or row.get("last_updated"))
        if ts is None or ts > now:
            continue
        seq.append((ts, job_state(row.get("state"))))
    seq.sort(key=lambda r: r[0])
    finished = None
    for ts, word in reversed(seq):
        if word in JOB_FINISHED:
            finished = ts
        elif word in JOB_PASS_THROUGH:
            continue
        elif _running(word):
            return finished
        else:
            return None
    return None


# A power or energy reading of a machine that cycles is bimodal by
# construction — near nothing, then hundreds of watts for an hour — so an
# hour-of-the-week band lands between the two where it never is, and a wash
# reads as "hundreds of spreads out". `checks/baseline.not_a_house_reading`
# and `appliances.select` both ask this, so the band checks and the nightly
# cap cannot disagree about which sensors those are. Two kinds of evidence,
# both this module's own vocabulary and never a second word list: a name
# (the sensor's or its device's) that `kind_of` reads as a washer, dryer or
# dishwasher, or a status entity on the same device speaking the job
# vocabulary (`JOB_RUNNING` / `JOB_FINISHED`), which is a machine saying in
# words that it runs cycles.
CYCLE_READING_CLASSES = frozenset({"power", "energy"})
CYCLE_READING_UNITS = frozenset({"W", "kW", "Wh", "kWh"})


def is_cycle_reading(attrs: dict) -> bool:
    """A power or energy reading — what a machine's cycle moves."""
    attrs = attrs or {}
    if str(attrs.get("device_class") or "") in CYCLE_READING_CLASSES:
        return True
    return str(attrs.get("unit_of_measurement") or "").strip() in CYCLE_READING_UNITS


def says_a_job(st) -> bool:
    """Whether a status entity's state, or the states it can take, speak the
    job vocabulary: it is a machine that reports running and finishing."""
    if not isinstance(st, dict):
        return False
    word = job_state(st.get("state"))
    if word in JOB_FINISHED or _running(word):
        return True
    options = (st.get("attributes") or {}).get("options")
    if isinstance(options, (list, tuple)):
        return any(_running(job_state(o)) for o in options)
    return False


# A machine at rest says one of these: what a printer's own status reads
# between jobs. Beside `JOB_FINISHED`, the only words that mean nothing is
# running; any other word a status that speaks the job vocabulary says
# (`prepare`, `heatbed_preheating`, `pause`, `changing_filament`) is the
# machine working.
JOB_IDLE = frozenset({"idle", "standby", "ready", "operational", "stopped",
                      "failed", "failure", "cancelled", "canceled",
                      "offline", "sleep", "sleeping"})
# Words that say nothing about whether it is working.
JOB_UNKNOWN = frozenset({"unavailable", "unknown", "", "removed", "none"})
_WORKING_WORDS = frozenset({"pause", "paused", "prepare", "preparing",
                            "heating", "preheating", "slicing", "init"})


def _status_word(st) -> str:
    """The job word a sibling status says now, or "" when it is not one.

    A sibling is a status when its own word is in the job vocabulary, or
    its options (an enum's) carry a running word — never any sensor with
    text in it, because a printer publishes its active spool's name too.
    """
    if not isinstance(st, dict):
        return ""
    word = job_state(st.get("state"))
    if (word in JOB_FINISHED or word in JOB_IDLE or _running(word)
            or word in _WORKING_WORDS):
        return word
    options = (st.get("attributes") or {}).get("options")
    if isinstance(options, (list, tuple)) and any(
            _running(job_state(o)) for o in options):
        return word
    return ""


# A status published as on/off rather than as a word: Home Assistant's own
# `running` class ("Dishwasher running", a printer's "Printing" flag). On is
# the machine working and off is it at rest, the same two answers a job
# word gives; unavailable is "could not tell".
RUNNING_CLASSES = frozenset({"running"})


def _running_flag(eid: str, st) -> bool:
    return (domain_of(eid) == "binary_sensor" and isinstance(st, dict)
            and str((st.get("attributes") or {}).get("device_class") or "")
            in RUNNING_CLASSES)


def _flag_word(st) -> str:
    """A `running` binary sensor's state as a job word."""
    state = job_state((st or {}).get("state"))
    return {"on": "running", "off": "idle"}.get(state, state)


def phase_of(eid: str, state) -> str:
    """``"working"``, ``"idle"`` or "" for one state a status entity held —
    the words `machine_status` reads, for a status's HISTORY, so the nightly
    pass can split a sensor's hours by what its machine was doing."""
    if domain_of(eid) == "binary_sensor":
        word = {"on": "running", "off": "idle"}.get(job_state(state), "")
    else:
        word = job_state(state)
    if word in JOB_UNKNOWN:
        return ""
    if word in JOB_FINISHED or word in JOB_IDLE:
        return "idle"
    return "working"


def machine_status(house: House, eid: str) -> tuple[str, float | None, str]:
    """``(state, since, status_entity)`` for the machine `eid` belongs to.

    ``state`` is ``"working"`` when any status on the device says it is,
    ``"idle"`` when every status there says finished or idle (``since`` the
    latest of their changes), and ``""`` when nothing on the device speaks
    the job vocabulary or a status cannot be read — "could not tell", which
    no caller may read as idle.
    """
    statuses = []
    for other in sorted(house.siblings(eid)):
        st = house.states.get(other)
        if _running_flag(other, st):
            statuses.append((other, _flag_word(st), st))
            continue
        if domain_of(other) != "sensor":
            continue
        word = _status_word(st)
        if word or (isinstance(st, dict)
                    and job_state(st.get("state")) in JOB_UNKNOWN
                    and says_a_job(st)):
            statuses.append((other, word, st))
    if not statuses:
        return "", None, ""
    idle_since, name = None, ""
    for other, word, st in statuses:
        if word in JOB_UNKNOWN:
            return "", None, ""
        if word not in JOB_FINISHED and word not in JOB_IDLE:
            return "working", None, other
        changed = parse_ts(st.get("last_changed"))
        if changed is None:
            return "", None, ""
        if idle_since is None or changed > idle_since:
            idle_since, name = changed, other
    return "idle", idle_since, name


def status_entity(house: House, eid: str) -> str:
    """The job status entity on `eid`'s device, or "" when there is none.

    The same test `machine_status` reads its statuses with, so a reason
    resolved against "the printer's status" names the entity that
    function will later read.
    """
    for other in sorted(house.siblings(eid)):
        st = house.states.get(other)
        if _running_flag(other, st):
            return other
        if domain_of(other) != "sensor":
            continue
        if _status_word(st) or says_a_job(st):
            return other
    return ""


# --- a reason that names when the machine is meant to be like that ------
# "Normal while the printer is printing. Only unusual if hot while the
# printer is idle" is not "never tell me about the nozzle": it says the
# report is wanted in ONE of the machine's two states. Read in words, in
# the cheap direction — a reason this cannot place is asked about rather
# than guessed (`server._record_exception`), so a miss costs a question and
# never a silenced check.
_IDLE_PHRASES = ("not printing", "not running", "not working", "not in use",
                 "isn't printing", "isnt printing", "isn't running",
                 "nothing printing", "nothing is printing", "between prints",
                 "not on", "switched off", "turned off")
_IDLE_WORDS = frozenset({"idle", "idling", "standby", "finished", "done",
                         "off", "stopped", "asleep", "sleeping", "unused"})
_WORKING_WORDS_SAID = frozenset({"printing", "running", "working", "washing",
                                 "drying", "busy", "heating", "printer's",
                                 "print", "printed", "cycle", "on", "use"})
_ONLY_CLAUSE = re.compile(
    r"\bonly\b[^.;!?]*?\b(?:when|whenever|if|while|once|after|during)\b"
    r"([^.;!?]*)|\bunless\b([^.;!?]*)", re.I)
_NORMAL_CLAUSE = re.compile(
    r"\b(?:normal|fine|ok|okay|expected|usual)\b[^.;!?]*?"
    r"\b(?:while|when|whenever|during)\b([^.;!?]*)", re.I)


def _state_said(clause: str) -> str:
    text = " ".join(re.split(r"[^a-z']+", str(clause or "").lower()))
    if any(p in text for p in _IDLE_PHRASES):
        return "idle"
    words = set(text.split())
    if words & _IDLE_WORDS:
        return "idle"
    if words & _WORKING_WORDS_SAID:
        return "working"
    return ""


def report_while(reason: str) -> str:
    """`"idle"` or `"working"`: the machine state in which the person said
    the report IS wanted, or "" when the words do not say one.

    "Only unusual if hot while it is idle" and "fine unless it is idle" say
    idle; "normal while it is printing", with no "only" clause, says the
    report is wanted in the other state, idle.
    """
    for match in _ONLY_CLAUSE.finditer(str(reason or "")):
        said = _state_said(match.group(1) or match.group(2) or "")
        if said:
            return said
    for match in _NORMAL_CLAUSE.finditer(str(reason or "")):
        said = _state_said(match.group(1) or "")
        if said:
            return "working" if said == "idle" else "idle"
    return ""


def condition_holds(house: House, eid: str, reason: str) -> bool | None:
    """Whether a correction whose reason names a machine state stands the
    check down NOW. None when the reason names no state brAIn can read on
    this device — the rule is then the plain one it always was.

    True while the machine is in the state the person said was normal;
    False in the state they said they want to hear about, and False when
    the status cannot be read, because "could not tell" excepts nothing.
    """
    wanted = report_while(reason)
    if not wanted or not status_entity(house, eid):
        return None
    state, _since, _status = machine_status(house, eid)
    if not state:
        return False
    return state != wanted



_util.CONDITION_HOLDS = condition_holds

def cycling_kind(names, sibling_states) -> str:
    """Which cycling machine this is, `"machine"` for one known only by its
    status, or "" when nothing says it cycles.

    ``names`` are the sensor's own names and its device's; ``sibling_states``
    the live states of the `sensor` entities on the same device.
    """
    for name in names:
        kind = kind_of(name)
        if kind:
            return kind
    if any(says_a_job(st) for st in sibling_states or ()):
        return "machine"
    return ""


def cycling_machine(house: House, eid: str) -> str:
    """`cycling_kind` over a snapshot: the sensor's names, its device's name
    and the status entities beside it on that device."""
    st = house.states.get(eid) or {}
    reg = house.registry.get(eid) or {}
    names = [str((st.get("attributes") or {}).get("friendly_name") or ""),
             str(reg.get("name") or ""), str(reg.get("original_name") or ""),
             eid]
    device = house.device_of(eid)
    if device:
        names += [str(device.get("name_by_user") or ""),
                  str(device.get("name") or "")]
    siblings = [house.states.get(s) for s in house.siblings(eid)
                if domain_of(s) == "sensor"]
    return cycling_kind([n for n in names if n], siblings)


def _power_owns(house: House, snap: dict, eid: str) -> bool:
    """Does a power-profiled chore on the same device already cover this?

    A washer with both a smart plug and an operation state would otherwise
    be two rows about one load of washing, from two checks that cannot
    clear each other's. The power path was there first and keeps it.
    """
    device = (house.registry.get(eid) or {}).get("device_id")
    if not device:
        return False
    shapes = ((snap.get("appliances") or {}).get("entities") or {})
    for power_eid, shape in shapes.items():
        if (house.registry.get(power_eid) or {}).get("device_id") != device:
            continue
        if kind_of(shape.get("name") or house.name(power_eid)):
            return True
    return False


# BRUH Bambu Studio's print failure detection publishes, per printer, a
# "Plate clear" binary sensor: off while a print is on the plate, on once it
# has been taken off, unknown when nothing has looked. It is read off the
# snapshot by what the integration REGISTERED (its platform and translation
# key, or the unique id it builds), never by name, and nothing is imported
# from that add-on.
PLATE_PLATFORM = "bruh_bambu"
PLATE_KEY = "plate_clear"


def _is_plate(reg: dict) -> bool:
    if str(reg.get("platform") or "") != PLATE_PLATFORM:
        return False
    if str(reg.get("translation_key") or "") == PLATE_KEY:
        return True
    return str(reg.get("unique_id") or "").endswith("_" + PLATE_KEY)


def plate_for(house: House, eid: str) -> str:
    """The plate sensor for the printer this status entity belongs to, or
    "". On the same device, or on a device carrying the same serial number
    (the add-on's own device beside another integration's)."""
    device = house.device_of(eid) or {}
    if not device:
        return ""
    serial = str(device.get("serial_number") or "").strip()
    for other in house.entities:
        oid = str(other.get("entity_id") or "")
        if domain_of(oid) != "binary_sensor" or not _is_plate(other):
            continue
        if other.get("device_id") == device.get("id"):
            return oid
        theirs = house.devices.get(other.get("device_id") or "") or {}
        if serial and str(theirs.get("serial_number") or "").strip() == serial:
            return oid
    return ""


def plate_reading(house: House, plate: str, finished: float) -> str:
    """`"clear"`, `"occupied"`, or "" when the plate says nothing about
    THIS print: no reading, or a clear plate whose reading predates the
    finish (it was cleared before the job, not after)."""
    st = house.states.get(plate) or {}
    if st.get("state") == "off":
        return "occupied"
    if st.get("state") == "on":
        changed = parse_ts(st.get("last_changed"))
        if changed is not None and changed >= finished:
            return "clear"
    return ""


def job_done(snap: dict, now: float) -> list[dict]:
    """Status entities whose job finished a while ago and has not restarted."""
    states = snap.get("states") or {}
    candidates = job_candidates(states, now)
    if not candidates:
        return []
    if not (snap.get("available") or {}).get("job_status"):
        # Something says it finished and its history could not be read:
        # that is "I could not look", which may not clear last pass's row.
        raise CouldNotLook(
            (snap.get("errors") or {}).get("job_status")
            or "the recorder did not answer for the job status history")
    history = snap.get("job_status") or {}
    house = House(snap)

    hits = []
    for eid in candidates:
        if not house.enabled(eid):
            continue
        kind = job_kind_of(house.name(eid))
        if not kind or _power_owns(house, snap, eid):
            continue
        if not house.should_report(eid, "chore.job_done"):
            continue
        finished = job_finished_at(history.get(eid) or [], now)
        if finished is None:
            continue
        ago_min = (now - finished) / 60.0
        if ago_min < QUIET_MIN or ago_min > STALE_HOURS * 60.0:
            continue
        plate = plate_for(house, eid) if kind == "printer" else ""
        seen = plate_reading(house, plate, finished) if plate else ""
        if seen == "clear":
            continue        # taken off: the chore is done
        hits.append((finished, kind, eid, seen))

    hits.sort()

    out = []
    for finished, kind, eid, seen in hits:
        ago = int((now - finished) / 60.0)
        when = numfmt.ago_minutes(ago)
        state = state_words((states.get(eid) or {}).get("state"))
        out.append({
            # Stable across runs; the minutes live in `detail`.
            "text": JOB_TEXT[kind],
            "detail": (f"{house.name(eid)} went from running to "
                       f"“{state}” {when}, and has not started "
                       "another job since. Read from the status its own "
                       "integration publishes."),
            # The stored `detail` keeps its words; a card shows these.
            "shown_detail": (f"{house.name(eid)} went from running to "
                             f"“{state}” {when}, and has not started "
                             "another job since, as the "
                             + ("printer" if kind == "printer" else "machine")
                             + " itself reports."),
            "fix": ("Take the print off. This clears itself once BRUH "
                    "Bambu Studio sees the plate clear."
                    if seen == "occupied" else
                    ("Take the print off" if kind == "printer"
                     else "Empty it")
                    + ", then mark it done — brAIn cannot see that "
                    "you have, because the status says the same thing "
                    "either way. It clears itself when the next job "
                    "starts."),
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "chore.job_done", out, MAX_ROWS,
        "{n} machines not on the list yet said they had finished at once — "
        "past {limit} that is a status read wrong, not a house full of "
        "chores")


# ---------------------------------------------------------------------------
# A dehumidifier that stopped while the room is still damp
# ---------------------------------------------------------------------------
#
# A dehumidifier is not a machine that finishes and waits: it stops when the
# air is dry, and it stops when its tank is full. Power alone cannot tell the
# two apart, and the room's humidity can — so the appliance store records,
# for a machine it knows is a dehumidifier (`appliances.dehumidifiers`), the
# humidity in its room and the level it measurably starts running at, read
# off its own runs. A machine switched on, at standby for `DRY_STOPPED_H`,
# in a room `DRY_MARGIN` points above that level is a tank to empty. It
# clears itself when the machine runs again or the air dries. Floors: no
# level is no row (nothing measured it), a plug switched off is somebody's
# choice, and more than `MAX_ROWS` at once is a measurement gone wrong.
DRY_STOPPED_H = 3.0
DRY_MARGIN = 5.0


def _reading(house: House):
    """`value_of` over the pass's states: a number, or None."""
    def value_of(eid: str):
        try:
            return float((house.states.get(eid) or {}).get("state"))
        except (TypeError, ValueError):
            return None
    return value_of


def _rule_waits(house: House, snap: dict, eid: str, check_id: str) -> bool:
    """Whether the automations that start this machine (or a plug on its
    device) are all waiting on a reading that is not past their threshold.

    The automation decides when the machine should run, off its own sensor
    and set point: while that reading is on the wrong side of it, a stopped
    machine is the rule working, not a chore or a full tank (#772). Nothing
    that starts it, or a rule this cannot read (a time, a template), is
    False — the check says what it always did. Why goes on the trail.
    """
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    waits = next((w for w in (shadow.not_due(snap.get("automations"), a,
                                             _reading(house))
                              for a in [eid] + house.siblings(eid)) if w),
                 None)
    if not waits:
        return False
    alias, bounds = waits[0]
    house.gave_up(check_id, [{"entity_id": eid}],
                  f"“{alias}” starts it on {house.label(bounds[0]['entity'])}, "
                  "which is not past its threshold", kind="explained")
    return True


def rule_humidity(house: House, snap: dict, eid: str) -> tuple[str, float | None]:
    """The humidity sensor the automations that start this machine (or a
    plug on its device) read, and the level they start it above:
    ``(sensor, level)``, the level None when it is not a plain number, or
    ``("", None)`` when no automation reads one, or they read more than
    one. Read off the automations' own triggers and conditions
    (`shadow.bounds_of`), a numeric trigger counted beside a time or a
    state one: what the household wrote decides which air the machine
    serves, where the room's sensor is only a guess at it."""
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    found: dict[str, float | None] = {}
    for cfg in snap.get("automations") or ():
        if not isinstance(cfg, dict) or not any(
                shadow.starts(cfg, a) for a in [eid] + house.siblings(eid)):
            continue
        bounds = []
        for block in shadow.triggers_of(cfg):
            if shadow.kind_of(block) == "numeric_state":
                bounds += shadow._bounds(block) or []  # noqa: SLF001
        bounds += shadow.bounds_of(cfg)[1]
        for bound in bounds:
            sensor = str(bound.get("entity") or "")
            attrs = (house.states.get(sensor) or {}).get("attributes") or {}
            if str(attrs.get("device_class") or "") != "humidity":
                continue
            above = num(bound.get("above")) if not isinstance(
                bound.get("above"), bool) else None
            if sensor in found and found[sensor] != above:
                above = None
            found[sensor] = above
    if len(found) != 1:
        return "", None
    return next(iter(found.items()))


# --- the week, and a plug left off while the room stays damp --------------
#
# The nightly store keeps each dehumidifier's last week hour by hour (how
# much of each hour it ran, what each humidity sensor in its room read:
# `appliances.week_hours`). What it is held to is the household's own rule
# when they gave one — "it only runs when the cellar sensor reads over 60%",
# a reason or a correction about the machine (`House.owner_explained`),
# read for a percentage and a humidity sensor named by the house's own name
# for it — and otherwise the level it was measured to start at. A plug
# switched off is somebody's choice for a while; a room above that target
# for `DAMP_OFF_H` hours with the plug off the whole time is one row.
DAMP_OFF_H = 12
# An hour it ran less than this share of is an hour it was off.
OFF_SHARE = 0.1
_PERCENT_RE = re.compile(r"(\d{2}(?:[.,]\d)?)\s*(?:%|percent\b)", re.I)


def said_control(house: House, eid: str, shape: dict) -> dict | None:
    """What the household said controls this machine: ``{"sensor",
    "target", "said"}`` when their words name a percentage (and, if they
    name one, a humidity sensor by its name), ``{"said"}`` when they
    explained it in words this cannot read as a rule, None when they said
    nothing. A sensor they did not name is the room's (`humidity_entity`)."""
    said = house.owner_explained(eid, CHORE_CHECKS | {"chore.dehumidifier"})
    if not said:
        return None
    text = str(said.get("text") or "")
    found = _PERCENT_RE.search(text)
    if not found:
        return {"said": text}
    target = float(found.group(1).replace(",", "."))
    lowered = text.lower()
    named = sorted(
        (e for e in house.states if e.startswith("sensor.")
         and str(((house.states.get(e) or {}).get("attributes") or {})
                 .get("device_class") or "") == "humidity"
         and house.name(e) and house.name(e).lower() in lowered),
        key=lambda e: -len(house.name(e)))
    sensor = named[0] if named else str(shape.get("humidity_entity") or "")
    if not sensor:
        return {"said": text}
    return {"sensor": sensor, "target": target, "said": text}


def humidity_week(house: House, eid: str, shape: dict) -> dict | None:
    """The machine's last week against its target: ``{"name", "room",
    "ran_h", "damp_off_h", "spell_h", "sensor", "target", "said"}``, or
    None when there is no week or nothing to hold it to."""
    week = shape.get("week") if isinstance(shape.get("week"), dict) else None
    if not week or not week.get("hours"):
        return None
    control = said_control(house, eid, shape) or {}
    sensor, target = control.get("sensor"), control.get("target")
    if not sensor:
        sensor = str(shape.get("humidity_entity") or "")
        level = shape.get("runs_from_rh")
        # The sensor its own automation reads, where the week holds it
        # (`rule_humidity`), at the level the automation starts it above.
        ruled, above = rule_humidity(house, house.snap, eid)
        if ruled and ruled in ((week.get("humidity") or {})):
            sensor = ruled
            level = above if above is not None else level
        target = float(level) if isinstance(level, (int, float)) else None
    if not sensor or target is None:
        return None
    hours = {int(h): float(v) for h, v in week.get("hours") or ()}
    rh = {int(h): float(v) for h, v in (week.get("humidity") or {}).get(sensor) or ()}
    damp_off = {h for h, share in hours.items()
                if share < OFF_SHARE and h in rh and rh[h] > target}
    spell, hour = 0, max(hours)
    while hour in damp_off:
        spell += 1
        hour -= 3600
    device = house.device_of(eid)
    return {"name": house.device_name(device) if device else house.name(eid),
            "room": house.area_of(eid), "ran_h": round(sum(hours.values())),
            "damp_off_h": len(damp_off), "spell_h": spell, "sensor": sensor,
            "target": target, "said": str(control.get("said") or "")
            if control.get("sensor") else ""}


def humidity_summaries(snap: dict) -> list[str]:
    """One line a dehumidifier for the weekly report: "<room> dehumidifier
    ran X h; humidity above target for Y h while it was off"."""
    import appliances  # noqa: PLC0415

    house = House(snap)
    out = []
    for eid, shape in sorted(((snap.get("appliances") or {}).get("entities")
                              or {}).items()):
        if not isinstance(shape, dict) or shape.get("kind") != appliances.DEHUMIDIFIER:
            continue
        if not house.should_report(eid, "chore.dehumidifier"):
            continue
        week = humidity_week(house, eid, shape)
        if not week:
            continue
        what = f"{week['room']} dehumidifier" if week["room"] else week["name"]
        out.append(f"{what} ran {week['ran_h']} h; humidity above "
                   f"{week['target']:.0f}% for {week['damp_off_h']} h while "
                   f"it was off (read on {house.name(week['sensor'])})")
    return out


def _outside_air(house: House, sensor: str, owner_named: bool) -> bool:
    """Whether a dehumidifier's humidity reading is from a space the
    household said nothing conditions (`thermal.said_unconditioned`): its
    air follows outside, not the rooms a machine plugged in there may
    serve, so damp air there is not a stopped machine's fault (#1261). A
    sensor the household named as the machine's own reading is theirs."""
    if owner_named or not sensor:
        return False
    # Where the household said the sensor sits (inside a cabinet, outdoors)
    # is a fact about the sensor or the device it is on, whatever room it is
    # assigned to: its air is the enclosure's, not a room's (1588).
    for eid in (sensor, *house.siblings(sensor)):
        if house.room_air_verdict(eid)[0] in ("placed", "marked"):
            return True
    # The household's word, the area's own name, or the heat model's
    # measurement of a thermometer in the same space (#1657).
    from .thermal import unconditioned_space  # noqa: PLC0415 — thermal is heavier
    if unconditioned_space(house, sensor):
        return True
    rooms = (house.snap.get("thermal") or {}).get("rooms") or {}
    area = house.area_id_of(sensor)
    return bool(area) and any(
        house.area_id_of(t) == area and unconditioned_space(house, t, e)
        for t, e in rooms.items() if isinstance(e, dict))


def _damp_for_hours(shape: dict, sensor: str, level: float,
                    now: float) -> bool:
    """Whether the air has been past the automation's level for hours and
    the machine is known to run at that level or below: what makes one point
    past it a stopped machine, where `DRY_MARGIN` is asked for otherwise."""
    usual = shape.get("runs_from_rh")
    if (not isinstance(usual, (int, float)) or usual > level
            or str(shape.get("humidity_entity") or "") != sensor):
        return False
    week = shape.get("week") if isinstance(shape.get("week"), dict) else {}
    hours = int(DRY_STOPPED_H)
    rows = sorted((int(h), float(v)) for h, v in
                  (week.get("humidity") or {}).get(sensor) or ())
    last = rows[-hours:]
    return (len(last) == hours and now - last[-1][0] < 30 * 3600
            and all(v > level for _h, v in last))


def _damp_while_off(house: House, eid: str, shape: dict, plugs: list[str],
                    humidity_now) -> dict | None:
    """The row for a plug left off while the room stays damp, or None."""
    week = humidity_week(house, eid, shape)
    if not week or week["spell_h"] < DAMP_OFF_H:
        return None
    if _outside_air(house, week["sensor"], bool(week["said"])):
        house.gave_up("chore.dehumidifier", [{"entity_id": eid}],
                      f"{house.label(week['sensor'])} is in a space nothing "
                      "conditions, so its air is not what this machine is "
                      "judged on", kind="explained")
        return None
    now_rh = humidity_now(week["sensor"])
    if now_rh is None or now_rh <= week["target"]:
        return None
    plug = plugs[0]
    target, sensor = week["target"], house.name(week["sensor"])
    return {
        "text": f"{week['name']} has stayed off while the room is damp",
        "detail": (f"{sensor} reads {now_rh:.0f}% and has been above "
                   f"{target:.0f}% for at least {week['spell_h']} hours, and "
                   f"{house.name(plug)} has been off all that time."
                   + (f" You said: “{week['said']}”." if week["said"] else "")
                   + house.placed(eid, week["name"])),
        "fix": (f"Switch {house.name(plug)} on, or check what is meant to "
                "switch it on."),
        "severity": "warning",
        "fixable": False,
        "entity_id": eid,
    }


# Standby for this long is said by the day it last ran, not by the hour.
LAST_RUN_DAYS = 2


def _last_run(snap: dict, eid: str, shape: dict) -> float:
    """When the nightly pass last saw this machine run, or 0.0 when the
    house's daily statistics say it has run since (the pass is a night old,
    and the live readings do not reach back to it)."""
    import appliances  # noqa: PLC0415

    last = float(shape.get("last_run_at") or 0)
    # The daily rows are in the meter's own unit; a shape is in watts.
    unit = str((((snap.get("states") or {}).get(eid) or {}).get("attributes")
                or {}).get("unit_of_measurement") or "W")
    threshold = float(shape.get("threshold_w") or 0) \
        / appliances.WATTS_PER.get(unit, 1.0)
    for row in (snap.get("stats") or {}).get(eid) or ():
        start, peak = parse_ts(row.get("start")), num(row.get("max"))
        if start is not None and start > last and peak is not None \
                and peak >= threshold:
            return 0.0
    return last


def dehumidifier(snap: dict, now: float) -> list[dict]:
    """Dehumidifiers at standby in a room damper than they run at, and a
    plug left off while the room stays above its target (`_damp_while_off`)."""
    import appliances  # noqa: PLC0415

    store = snap.get("appliances") or {}
    shapes = store.get("entities") or {}
    recent = store.get("recent") or {}
    house = House(snap)
    hits = []
    off_rows = []
    for eid, shape in shapes.items():
        if shape.get("kind") != appliances.DEHUMIDIFIER:
            continue
        switches = [o for o in house.siblings(eid) if domain_of(o) == "switch"]
        if switches and not any((house.states.get(o) or {}).get("state")
                                == "on" for o in switches):
            # Off at the plug. Somebody's choice — unless the room has
            # been damp past the target the whole time it was off. A plug
            # that is offline says neither.
            if not any((house.states.get(o) or {}).get("state") == "off"
                       for o in switches):
                continue
            if house.enabled(eid) and house.should_report(
                    eid, "chore.dehumidifier"):
                control = said_control(house, eid, shape)
                if control and not control.get("sensor"):
                    house.gave_up("chore.dehumidifier", [{"entity_id": eid}],
                                  f"you explained this machine: {control['said']}",
                                  kind="explained")
                    continue
                row = _damp_while_off(house, eid, shape, switches,
                                      _reading(house))
                if row:
                    off_rows.append(row)
            continue
        if str((house.states.get(eid) or {}).get("state") or "").lower() \
                in ("unavailable", "unknown"):
            continue        # its meter is offline: what it draws is not known
        level = shape.get("runs_from_rh")
        rh_eid = str(shape.get("humidity_entity") or "")
        # The sensor its own automation reads, at the level it starts the
        # machine above, before the room's sensor at the measured level:
        # the air the household runs it on is the air it is judged on.
        ruled, above = rule_humidity(house, snap, eid)
        rule_level = bool(ruled) and above is not None
        if ruled:
            rh_eid = ruled
            level = above if above is not None else level
        if not isinstance(level, (int, float)) or not rh_eid:
            continue
        if not house.enabled(eid) or not house.should_report(
                eid, "chore.dehumidifier"):
            continue
        try:
            humidity = float((house.states.get(rh_eid) or {}).get("state"))
        except (TypeError, ValueError):
            continue
        if humidity < float(level) + DRY_MARGIN and not (
                rule_level and humidity > level
                and _damp_for_hours(shape, rh_eid, float(level), now)):
            continue
        # An automation that starts it on this very sensor has said whose
        # air the machine is for, wherever the sensor is.
        if not rule_level and _outside_air(house, rh_eid, False):
            house.gave_up("chore.dehumidifier", [{"entity_id": eid}],
                          f"{house.label(rh_eid)} is in a space nothing "
                          "conditions, so its air is not what this machine "
                          "is judged on", kind="explained")
            continue
        plug = next((o for o in switches
                     if (house.states.get(o) or {}).get("state") == "on"), "")
        if _rule_waits(house, snap, eid, "chore.dehumidifier"):
            continue
        said = _answered_on_device(house, eid, "chore.dehumidifier")
        if said:
            house.gave_up("chore.dehumidifier", [{"entity_id": eid}],
                          f"you explained this machine: {said}",
                          kind="explained")
            continue
        points = recent.get(eid) or []
        reading = appliances.state_at(shape, points, now)
        if reading.get("state") not in (appliances.IDLE, appliances.FINISHED):
            continue
        watts = reading.get("watts")
        if not isinstance(watts, (int, float)) or watts >= float(
                shape.get("threshold_w") or 0):
            continue
        since = float(reading.get("finished_at") or reading.get("since") or 0)
        if not since or now - since < DRY_STOPPED_H * 3600:
            continue
        if reading["state"] == appliances.IDLE:
            # No run in the hours the pass read: how long it has been idle
            # is what the nightly pass measured.
            since = min(since, _last_run(snap, eid, shape) or since)
        hits.append((since, eid, humidity, float(level), rh_eid, plug,
                     float(watts), rule_level))
    out = []
    for since, eid, humidity, level, rh_eid, plug, watts, ruled in sorted(hits):
        hours = int((now - since) // 3600)
        days = hours // 24
        # Days without a run is past a tank nobody emptied: it may have died.
        long = days >= LAST_RUN_DAYS
        device = house.device_of(eid)
        name = house.device_name(device) if device else house.name(eid)
        out.append({
            "text": f"{name} has stopped while the air is still damp",
            "detail": ((f"It last ran on {when(since)}, {days} days ago, and "
                        "has drawn only standby power since, " if long else
                        "It has drawn only standby power for "
                        f"{hours} hours, ")
                       + f"while {house.name(rh_eid)} reads {humidity:.0f}% — "
                       + (f"its automation starts it above {level:.0f}%. "
                          if ruled else
                          f"it usually starts running at about {level:.0f}%. ")
                       + ("A full tank or a fault stops it like this." if long
                          else "A full tank stops it like this.")
                       + house.placed(eid, name)),
            # What brAIn read, never "check it is switched on": the plug's
            # state and its draw say the power reaches it.
            "fix": ((f"{house.name(plug)} reads on and the plug draws "
                     if plug else "The plug draws ")
                    + f"{watts:.0f} W, so it has power: empty its tank. "
                    + ("If it does not start with the tank empty, the "
                       "machine itself has stopped working. " if long else "")
                    + "This clears itself when it runs again."),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "chore.dehumidifier", out, MAX_ROWS,
        "{n} dehumidifiers not on the list yet stopped at once — past "
        "{limit} that is a measurement gone wrong") + off_rows[:MAX_ROWS]


# ---------------------------------------------------------------------------
# A print the printer stopped itself, on its own failure detection
# ---------------------------------------------------------------------------
#
# A printer that pauses a print because its failure detection saw spaghetti
# — or fails one outright — goes quiet: nothing is wrong with any device, the
# heaters may still be on, and the print sits at 10 % until somebody looks.
# `chore.print_stopped` reads three things off the same device, all of them
# states the snapshot already holds: the status says paused or failed, and a
# problem flag (a `problem` binary sensor that is on) or a failure-detection
# sensor reading failure or warning says the printer did it. A pause with no
# flag is a person pressing pause and says nothing. Read by what the
# integration registered (its translation key) first and by name second, so
# BRUH Bambu Studio's sensors and another printer integration's both count.
STOPPED_WORDS = frozenset({"pause", "paused", "failed", "failure", "error"})
PROBLEM_KEYS = frozenset({"print_problem", "print_error", "hms_errors"})
FAILURE_KEYS = frozenset({"failure_detection"})
FAILURE_WORDS = frozenset({"failure", "warning"})
BED_KEYS = frozenset({"bed", "bed_temp", "bed_temperature"})
PROGRESS_KEYS = frozenset({"progress", "print_progress"})
# Warm enough that "the bed is still hot" is worth saying.
BED_WARM = {"°C": 40.0, "°F": 104.0}


def _key_or_words(house: House, eid: str, keys, phrase: str) -> bool:
    reg = house.registry.get(eid) or {}
    if str(reg.get("translation_key") or "") in keys:
        return True
    name = " ".join(_WORD_RE.findall(house.name(eid).lower()))
    return phrase in name


def _flagged(house: House, eid: str) -> str:
    """The sibling that says the printer stopped this print itself, or ""."""
    for other in sorted(house.siblings(eid)):
        st = house.states.get(other) or {}
        attrs = st.get("attributes") or {}
        if domain_of(other) == "binary_sensor" and st.get("state") == "on" and (
                str(attrs.get("device_class") or "") == "problem"
                or _key_or_words(house, other, PROBLEM_KEYS, "print problem")):
            return other
        if domain_of(other) == "sensor" and job_state(
                st.get("state")) in FAILURE_WORDS and _key_or_words(
                    house, other, FAILURE_KEYS, "failure detection"):
            return other
    return ""


def _sibling_reading(house: House, eid: str, keys, word: str):
    for other in sorted(house.siblings(eid)):
        if domain_of(other) != "sensor":
            continue
        reg = house.registry.get(other) or {}
        words = set(_WORD_RE.findall(house.name(other).lower()))
        if str(reg.get("translation_key") or "") in keys or (
                word in words and "target" not in words):
            st = house.states.get(other) or {}
            try:
                return other, float(st.get("state"))
            except (TypeError, ValueError):
                return other, None
    return "", None


def _is_printer(house: House, eid: str) -> bool:
    from . import devices  # noqa: PLC0415 — devices reads this module's words
    if devices.machine_of(house, eid) == "printer":
        return True
    return bool(job_kind_of(house.name(eid)) == "printer")


def printers(house: House, words) -> list[str]:
    """The 3D printers' own status sensors reading one of ``words`` now."""
    return [eid for eid in sorted(house.states)
            if domain_of(eid) == "sensor" and house.enabled(eid)
            and job_state((house.states.get(eid) or {}).get("state")) in words
            and not _key_or_words(house, eid, FAILURE_KEYS,
                                  "failure detection")
            and house.device_of(eid) and _is_printer(house, eid)]


def print_stopped(snap: dict, now: float) -> list[dict]:
    """A print the printer paused or failed on its own failure detection."""
    house = House(snap)
    out = []
    for eid in printers(house, STOPPED_WORDS):
        st = house.states.get(eid) or {}
        flag = _flagged(house, eid)
        if not flag:
            continue        # paused by a person: nothing to say
        if not house.should_report(eid, "chore.print_stopped"):
            continue
        printer = house.device_name(house.device_of(eid) or {})
        since = parse_ts(st.get("last_changed"))
        how_long = (numfmt.ago_minutes(int((now - since) / 60.0))
                    if since is not None else "at a time brAIn cannot read")
        word = state_words(st.get("state") or "")
        bits = [f"{house.name(eid)} went to “{word}” {how_long}, and "
                f"{house.name(flag)} says the printer stopped it."]
        _prog, progress = _sibling_reading(house, eid, PROGRESS_KEYS,
                                           "progress")
        if progress is not None:
            bits.append(f"It stopped at {numfmt.number(progress)} %.")
        bed, bed_value = _sibling_reading(house, eid, BED_KEYS, "bed")
        if bed and bed_value is not None:
            unit = str(((house.states.get(bed) or {}).get("attributes") or {})
                       .get("unit_of_measurement") or "")
            warm = BED_WARM.get(unit)
            hot = warm is not None and bed_value >= warm
            bits.append(f"The bed is {'still hot at' if hot else 'at'} "
                        f"{numfmt.as_read(bed_value, unit)}"
                        + ("." if hot else ", cooled down."))
        out.append({
            # Stable while the print stays stopped; how long lives in detail.
            "text": f"{printer} stopped a print on its own failure detection",
            "detail": " ".join(bits) + house.placed(eid),
            "fix": ("Look at the print, then resume it or cancel it from the "
                    "printer or BRUH Bambu Studio. A cancelled print turns "
                    "the heaters off; a paused one may keep the bed hot."),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return out


# --- a print nothing is watching -----------------------------------------
#
# A printer's failure detection that cannot see (the camera sends nothing,
# the lens is covered, the chamber is dark, the picture has frozen) says so on
# its own sensor, and a print can run for hours like that with nobody told.
# `BLIND_S` lets a camera that is only restarting come back. `off` is the
# household's own setting and says nothing.
BLIND_STATES = frozenset({"no_camera", "covered", "dark", "frozen"})
BLIND_S = 10 * 60


def _failure_sensors(house: House) -> list[str]:
    return [eid for eid in sorted(house.states)
            if domain_of(eid) == "sensor" and house.enabled(eid)
            and _key_or_words(house, eid, FAILURE_KEYS, "failure detection")
            and house.device_of(eid)]


def print_blind(snap: dict, now: float) -> list[dict]:
    """A print running with a failure detection that cannot see it."""
    house = House(snap)
    out = []
    for eid in _failure_sensors(house):
        st = house.states.get(eid) or {}
        since = parse_ts(st.get("last_changed"))
        if (job_state(st.get("state")) not in BLIND_STATES or since is None
                or now - since < BLIND_S):
            continue
        status = next((o for o in sorted(house.siblings(eid))
                       if domain_of(o) == "sensor" and _running(job_state(
                           (house.states.get(o) or {}).get("state")))
                       and _is_printer(house, o)), "")
        if not status or not house.should_report(eid, "chore.print_blind"):
            continue
        attrs = st.get("attributes") or {}
        printer = house.device_name(house.device_of(eid) or {})
        said = str(attrs.get("sentence") or "").strip() or (
            f"{house.name(eid)} reads “{state_words(st.get('state') or '')}”.")
        out.append({
            # Stable for the print; why it cannot see lives in the detail.
            "text": f"{printer} is printing and nothing is watching the print",
            "detail": (f"{said} It has been like that since "
                       f"{clock(st.get('last_changed'))}, so a failed print "
                       "would go on printing." + house.placed(eid)),
            "fix": (str(attrs.get("blind_advice") or "").strip()
                    or "Look at the print, then at the camera: that it is on, "
                       "clean, lit and pointing at the plate."),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return out


def blind_watch(snap: dict) -> dict[str, dict]:
    """What the event bus watches between passes (`checks.watches`)."""
    house = House(snap)

    def over(st: dict) -> bool | None:
        word = job_state((st or {}).get("state"))
        return None if word in JOB_UNKNOWN else word in BLIND_STATES
    return {eid: {"hold_s": BLIND_S + 5, "over": over}
            for eid in _failure_sensors(house)}


# --- a print that was paused overnight -----------------------------------
#
# A person pressing pause is no card (above), and a print paused at two in the
# morning by a filament runout looks exactly the same from here. So it is one
# line in the morning brief, with how far it had got.
PAUSED_WORDS = frozenset({"pause", "paused"})
PAUSED_S = 15 * 60


def printer_slice(snap: dict) -> dict:
    """The registries, cut to the printers' devices: what `paused_prints`
    needs beside the live states."""
    house = House(snap)
    ids = {str((house.device_of(e) or {}).get("id") or "")
           for e in house.states if domain_of(e) == "sensor"
           and house.device_of(e) and _is_printer(house, e)}
    return {"devices": [d for d in snap.get("devices") or ()
                        if d.get("id") in ids],
            "entities": [e for e in snap.get("entities") or ()
                         if e.get("device_id") in ids]} if ids else {}


def paused_prints(snap: dict, now: float, since: float) -> list[dict]:
    """The prints paused after ``since``, for `PAUSED_S` or longer, that have
    no card of their own: ``[{"entity", "printer", "at", "progress",
    "layer"}]``."""
    house = House(snap)
    out = []
    for eid in printers(house, PAUSED_WORDS):
        st = house.states.get(eid) or {}
        at = parse_ts(st.get("last_changed"))
        if (at is None or at < since or now - at < PAUSED_S
                or _flagged(house, eid)):
            continue
        attrs = st.get("attributes") or {}
        progress = _sibling_reading(house, eid, PROGRESS_KEYS, "progress")[1]
        out.append({"entity": eid, "at": int(at),
                    "printer": house.device_name(house.device_of(eid) or {}),
                    "progress": progress if progress is not None
                    else num(attrs.get("progress")),
                    "layer": num(attrs.get("layer"))})
    return out


def no_machines(snap: dict) -> str:
    return "" if (snap.get("appliances") or {}).get("entities") else (
        "no machine here has a power draw brAIn could measure")


CHECKS = [
    {"id": "chore.dehumidifier", "area": "devices",
     "title": "Dehumidifier stopped in a damp room", "absent": no_machines,
     "needs": ("states", "registry", "appliances"), "run": dehumidifier},
    {"id": "chore.waiting", "area": "devices",
     "title": "Finished and not run since", "absent": no_machines,
     "needs": ("states", "registry", "appliances"), "run": waiting},
    # Needs no key of its own up front: on a house with nothing finished
    # it has nothing to read, and when something has finished and the
    # history could not be fetched it says so (`CouldNotLook`).
    {"id": "chore.job_done", "area": "devices",
     "title": "Finished and waiting",
     "needs": ("states", "registry"), "run": job_done},
    {"id": "chore.print_stopped", "area": "devices",
     "title": "Print stopped by the printer",
     "needs": ("states", "registry"), "run": print_stopped},
    {"id": "chore.print_blind", "area": "devices",
     "title": "Print running with nothing watching it",
     "needs": ("states", "registry"), "run": print_blind,
     "watch": blind_watch},
]

__all__ = ["CHECKS"]
