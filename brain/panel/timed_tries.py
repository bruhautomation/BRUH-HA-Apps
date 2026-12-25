"""Whether a timed step landed, and whether it may be tried again.

A scheduled event's ending is owed: a lamp left on, a valve left open. So an
ending that did not go through is tried again, on a clock that slows down
(:data:`WAITS_S`), for :data:`GIVE_UP_S` from when Home Assistant was there to
be asked. That is as long as `brain.turn_on_for` waits for a thing that is
offline: a bulb switched back on at the wall the next evening is somebody
wanting light.

Three rules decide what may be repeated.

**A call that was made is repeated only when making it twice is the same as
making it once** (:func:`repeatable`): a service that says where the thing
ends up (off, closed, 19 degrees), never one that moves it from where it is.
Not for a thing whose state Home Assistant only assumes, where "off" may be
sent as the same button as "on", and not for a garage door, a door or a gate,
which may have come back open because something was in its way, nor for
anything that opens: what is shut now may have been shut on purpose. A call
that was never made (nothing answered, the thing is offline) did nothing, so
trying it later is not a repeat; a toggle, or an ending that opens something,
is still made at its own time or not at all (:func:`waits`). A thing that was
offline is tried as soon as it is back, before anybody can have changed it.

**What somebody has changed since is left alone** (:func:`moved`), and
without a word only where the change says who made it, however soon after the
call it came (:func:`made_by`). One that names nobody may be the thing
itself: it is tried again where it only dropped out or set off and came back
(:func:`came_back`), and otherwise somebody is told. A state names who made
it only until the next reading, so Home Assistant's log is asked before
anybody is told that nobody is named (:func:`log_names`). A temperature or a
position can change with the state staying as it is, so what the step sets is
compared with what it was before the first try too (:func:`set_since`). An
ending that went through and is looked at again keeps the same rule: it is
made once more where the thing never got there or came back by itself, and
never against a hand at the wall.

**A thing is said to have stayed as it was only when its state says so**
(:func:`landed` answers None for everything it cannot tell), and to have got
there only when it came to rest there (:func:`arrived`): a garage door that
was closing and turned around never closed.

Pure: states in, answers out. Stdlib and the panel's own state readers.
"""
from __future__ import annotations

import actions
import unfix

# Seconds after each failed try before the next; the last one repeats.
WAITS_S = (30, 60, 120, 300, 600)
GIVE_UP_S = 6 * 3600
# How many tries have failed before somebody is told that it is still being
# tried: a restart of Home Assistant is over by then.
TELL_AFTER = 4
# After an ending went through, when its things are looked at again. The last
# look is the one that says it did not hold.
LOOKS_S = (30, 120)
# A look this late (the add-on was off) is about something else.
LOOK_LATE_S = 600
# Home Assistant puts a call's own mark on what changes this long after it.
CALL_ECHO_S = 6

OFFLINE = "unavailable"
# States a thing passes through on its way to another.
UNDER_WAY = frozenset({"opening", "closing", "locking", "unlocking",
                       "returning", "buffering"})
_OFF = frozenset({"off", "standby"})


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _state_in(*states):
    wanted = frozenset(states)
    return lambda data, state, attrs: state in wanted


def _off(data, state, attrs):
    # A player that is idle may have been turned off as far as it goes.
    return None if state == "idle" else state in _OFF


def _on(data, state, attrs):
    if state in _OFF:
        return False
    # On, but whether at the brightness or in the colour asked for is not
    # something to try again for.
    return None if data else True


def _attribute(name: str, within: float):
    def read(data, state, attrs):
        want, have = _number(data.get(name)), _number(attrs.get(name))
        return None if want is None or have is None else abs(have - want) <= within
    return read


def _position(data, state, attrs):
    if state in UNDER_WAY:
        return True
    want, have = _number(data.get("position")), _number(attrs.get("current_position"))
    if have is None and state == "closed":
        have = 0
    return None if want is None or have is None else abs(have - want) <= 5


def _value(data, state, attrs):
    want, have = _number(data.get("value")), _number(state)
    if want is None or have is None:
        return None
    return abs(have - want) <= (_number(attrs.get("step")) or 0.001)


def _option(data, state, attrs):
    return state == str(data.get("option"))


def _mode(data, state, attrs):
    return state == str(data.get("hvac_mode"))


def _cannot_tell(data, state, attrs):
    return None


# The services that say where a thing ends up, and how its state shows that
# it got there. A service that is not here is never made twice.
ENDS_UP = {
    "turn_off": _off, "turn_on": _on,
    "close_valve": _state_in("closed", "closing"),
    "open_valve": _state_in("open", "opening"),
    "close_cover": _state_in("closed", "closing"),
    "open_cover": _state_in("open", "opening"),
    "lock": _state_in("locked", "locking"),
    "return_to_base": _state_in("returning", "docked"),
    "dock": _state_in("returning", "docked"),
    "set_cover_position": _position, "set_valve_position": _position,
    "set_hvac_mode": _mode, "set_temperature": _attribute("temperature", 1.0),
    "set_humidity": _attribute("humidity", 1.0),
    "set_value": _value, "select_option": _option,
    "media_pause": lambda data, state, attrs: state != "playing",
    "media_stop": lambda data, state, attrs: state != "playing",
    "volume_set": _cannot_tell, "volume_mute": _cannot_tell,
    "set_percentage": _cannot_tell, "set_preset_mode": _cannot_tell,
    "set_fan_mode": _cannot_tell, "set_swing_mode": _cannot_tell,
    "set_operation_mode": _cannot_tell, "set_direction": _cannot_tell,
    "oscillate": _cannot_tell,
}
# Data that moves a thing from where it is, or only makes it blink.
_RELATIVE = frozenset({"brightness_step", "brightness_step_pct", "flash"})
# Services whose moment decides what they do: late, they do the opposite.
_FLIPS = frozenset({"toggle", "toggle_cover_tilt", "media_play_pause",
                    "start_pause"})
# What a step sets, where the thing says it under another name, and how near
# is the same.
_READ_AS = {"position": "current_position", "brightness_pct": "brightness"}
_NEAR = {"position": 5, "percentage": 5, "temperature": 1, "humidity": 1,
         "volume_level": 0.02, "brightness": 3, "color_temp_kelvin": 50}
# Domains whose turn_on and turn_off do not read as "on" and "off".
_OWN_WORDS = frozenset({"vacuum", "lawn_mower"})


def _attrs(row) -> dict:
    attrs = row.get("attributes") if isinstance(row, dict) else None
    return attrs if isinstance(attrs, dict) else {}


def offline(row) -> bool:
    """Home Assistant passes over a thing in this state without a word: the
    call is answered, and nothing was sent."""
    return isinstance(row, dict) and row.get("state") == OFFLINE


def _opens(step: dict, row) -> bool:
    """Whether the step opens a thing, or opens it further."""
    service = str(step.get("service") or "")
    if service not in ("set_cover_position", "set_valve_position"):
        return service.startswith("open_")
    have = _number(_attrs(row).get("current_position"))
    return (_number((step.get("data") or {}).get("position")) or 0) > (have or 0)


def _says_where(step: dict) -> bool:
    return step.get("service") in ENDS_UP \
        and not _RELATIVE & set(step.get("data") or {})


def waits(step: dict, ids, rows: dict) -> bool:
    """Whether a step that could not be sent at its time may be sent later."""
    if not step.get("ends"):
        return step.get("service") not in _FLIPS
    return _says_where(step) and not any(_opens(step, rows.get(e)) for e in ids)


def repeatable(step: dict, rows: dict) -> bool:
    """Whether this step's call may be made a second time."""
    return _says_where(step) and not any(
        _opens(step, row) or _attrs(row).get("assumed_state")
        or (str(eid).startswith("cover.") and _attrs(row).get("device_class")
            in unfix.OPENING_COVER_CLASSES)
        for eid, row in rows.items())


def landed(step: dict, eid: str, row) -> bool | None:
    """Whether the thing is as the step leaves it, or None: cannot tell."""
    state = str(row.get("state") or "") if isinstance(row, dict) else ""
    read = ENDS_UP.get(step.get("service"))
    attrs = _attrs(row)
    if read is None or state in ("", OFFLINE, "unknown") \
            or attrs.get("assumed_state") \
            or eid.split(".", 1)[0] in _OWN_WORDS \
            and step.get("service") in ("turn_on", "turn_off"):
        return None
    return read(step.get("data") or {}, state, attrs)


def settings(step: dict, row) -> dict:
    """What the step sets, as the thing has it: ``{data key: value}``."""
    attrs = _attrs(row)
    had = {key: attrs.get(_READ_AS.get(key, key)) for key in step.get("data") or {}}
    return {key: value for key, value in had.items() if value is not None}


def _alike(one, two, near: float = 0.001) -> bool:
    a, b = _number(one), _number(two)
    if a is not None and b is not None:
        return abs(a - b) <= near
    return [*one] == [*two] if isinstance(one, (list, tuple)) \
        and isinstance(two, (list, tuple)) else one == two


def set_since(step: dict, eid: str, row) -> bool:
    """Whether what the step sets reads neither what it did before the first
    try (``step["was"]``) nor what was asked for: another hand set it."""
    was, now = (step.get("was") or {}).get(eid) or {}, settings(step, row)
    data = step.get("data") or {}
    return landed(step, eid, row) is not True and any(
        key in now and not _alike(now[key], was[key])
        and not _alike(now[key], (_number(data[key]) or 0) * 2.55
                       if key == "brightness_pct" else data[key],
                       _NEAR.get(_READ_AS.get(key, key), _NEAR.get(key, 0.001)))
        for key in was if key in data)


def _echo(call: dict, when: float) -> bool:
    """Whether something happened within a moment of one of the event's calls."""
    return float(call.get("call_at") or 0) <= when \
        <= float(call.get("call_end") or 0) + CALL_ECHO_S


def made_by(ctx, when: float, calls) -> str:
    """Who made a change, by its context: ``"ours"`` for a call of the
    event's own steps (``calls``), ``"named"`` for a person or a rule of the
    house, and ``""`` where it names nobody. A call nobody answered left no
    mark to compare, so its change is known by the user brAIn calls as."""
    ctx = ctx if isinstance(ctx, dict) else {}
    if ctx.get("id") and any(ctx["id"] == own.get("call_id") for own in calls):
        return "ours"
    if not (ctx.get("user_id") or ctx.get("parent_id")):
        return ""
    users = {own["call_user"] for own in calls if own.get("call_user")}
    lost = any(not own.get("call_id") and _echo(own, when) for own in calls)
    return "ours" if lost and not ctx.get("parent_id") \
        and (not users or ctx["user_id"] in users) else "named"


def moved(step: dict, eid: str, row, *, calls=(),
          home_since: float = 0.0) -> bool | None:
    """Whether somebody, or a rule of the house, has changed this since the
    step was first tried, or None: it changed, and the change names nobody.

    That one is a wall switch or the thing itself, and :func:`came_back` says
    which. It is seen only where the last look was after Home Assistant came
    up (``home_since``), which starts every clock again. One that names nobody
    within a moment of a call of the event's own steps (``calls``) is that
    call's.
    """
    row, calls = row if isinstance(row, dict) else {}, calls or (step,)
    tried = float(step.get("tried_from") or 0)
    changed = actions.parse_when(row.get("last_changed")) or 0.0
    who = made_by(actions.change_context(row), changed, calls) \
        if changed > tried else "ours"
    if who == "named":
        return True
    # `change_context` is about the state; the setting has the update's.
    updated = actions.parse_when(row.get("last_updated")) or 0.0
    setter = made_by(row.get("context"), updated, calls)
    if set_since(step, eid, row):
        if setter != "ours":
            return True if setter else None
    elif setter == "named" and updated > tried and settings(step, row) \
            and not (step.get("was") or {}).get(eid) \
            and landed(step, eid, row) is not True:
        return True     # nothing says what it was before, and somebody set it
    if who or any(_echo(own, changed) for own in calls):
        return False
    looked = float(step.get("looked") or 0)
    return None if 0 < looked < changed and home_since <= looked else False


def came_back(row, history) -> bool:
    """Whether a thing only dropped out, or set off and stopped, since it was
    last looked at: ``history`` (``[[when, state], ...]`` from that look on,
    what it was in then first) has it in no state of rest but the one it is
    in. False too where the history does not reach its last change."""
    row = row if isinstance(row, dict) else {}
    seen = [(actions.parse_when(when) or 0, state)
            for when, state in history or []]
    changed = actions.parse_when(row.get("last_changed")) or 0
    if not seen or max(when for when, _state in seen) < changed - 1:
        return False
    rests = {state for _when, state in seen} | {row.get("state")}
    return len(rests - {OFFLINE, "unknown", "", None} - UNDER_WAY) <= 1


def arrived(step: dict, eid: str, history) -> bool:
    """Whether ``history`` has a thing at rest where the step leaves it."""
    return any(state not in UNDER_WAY and landed(step, eid, {"state": state})
               for _when, state in history or [])


def log_names(row, entries, calls) -> bool | None:
    """Whether Home Assistant's log (``entries``, one thing's) says who made
    the change a thing is in now, or None: the log does not have it. A state
    keeps who made it only until the next reading, and a door somebody opens
    on a phone is theirs while it is opening and nobody's once it is open, so
    the way there counts too."""
    row = row if isinstance(row, dict) else {}
    seen = sorted(((actions.parse_when(e.get("when")) or 0, i, e)
                   for i, e in enumerate(entries or [])
                   if isinstance(e, dict) and e.get("state")), reverse=True)
    if not seen or seen[0][0] < (actions.parse_when(
            row.get("last_changed")) or 0) - 1:
        return None
    users = {own["call_user"] for own in calls if own.get("call_user")}
    for n, (_when, _i, entry) in enumerate(seen):
        if entry.get("context_domain") in ("automation", "script"):
            return True
        if entry.get("context_user_id"):
            # brAIn's own user: this event's call, or something else asked of it.
            return None if not users or entry["context_user_id"] in users \
                else True
        if n + 1 == len(seen) or seen[n + 1][2]["state"] not in UNDER_WAY:
            break
    return False


def last_seen(step: dict) -> float:
    """When the step last read its things before its call."""
    return float(step.get("looked") or step.get("call_at")
                 or step.get("tried_from") or 0)


def changed_since(step: dict, row) -> bool:
    """Whether a thing is in another state than it was in just before the
    step's call: what moved it may have been the call, or somebody since."""
    row = row if isinstance(row, dict) else {}
    return (actions.parse_when(row.get("last_changed")) or 0) > last_seen(step)


def stands_open(eid: str, row) -> bool:
    """A lock, a valve, or a garage door, door or gate: somebody is told when
    one of these is open again after an ending closed it, whoever did it."""
    domain = str(eid).split(".", 1)[0]
    return domain in ("lock", "valve") or domain == "cover" and \
        _attrs(row).get("device_class") in unfix.OPENING_COVER_CLASSES


def under_way(row) -> bool:
    """Whether a thing is on its way to where it will be."""
    return isinstance(row, dict) and row.get("state") in UNDER_WAY


def next_try(tries: int, now: float) -> int:
    """When to try again after ``tries`` that did not work."""
    return int(now + WAITS_S[min(max(tries, 1), len(WAITS_S)) - 1])


__all__ = ["CALL_ECHO_S", "ENDS_UP", "GIVE_UP_S", "LOOKS_S", "LOOK_LATE_S",
           "OFFLINE", "TELL_AFTER", "UNDER_WAY", "WAITS_S", "arrived",
           "came_back", "changed_since", "landed", "last_seen", "log_names",
           "made_by", "moved", "next_try", "offline", "repeatable",
           "set_since", "settings", "stands_open", "under_way", "waits"]
