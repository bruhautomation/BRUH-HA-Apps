"""What an automation's own definition says it can never do.

Three questions nothing else asks, each answered by reading the config
beside what the house reports, so none of them waits for the night it
matters:

* `auto.safety_path`: an alarm, a lock or a close-up rule whose trigger
  waits for something its sensor never reports. It has never fired, and on
  a healthy house so has every good alarm, which is why `auto.never_fired`
  says nothing about it.
* `auto.restart_forgets`: a time limit held only by a `for:` or a wait.
  Home Assistant drops a running wait when it restarts, and does not start
  counting again for something already in the state.
* `auto.tag_never_sent`: a step that clears a phone notification by a tag
  nothing sends, so it clears nothing, however often it runs.

Every one is about structure: the trigger's kind, the states an entity's
domain and attributes allow, the service and its target. Never a name.
"""
from __future__ import annotations

import difflib
import os
import re

from ._util import (SOFTWARE_DOMAINS, House, age_days, domain_of, join_names,
                    listify, num, parse_ts, when)
from .automations import (BRAIN_PREFIX, CONDITION_MIN_RUNS, DAY,
                          GOOD_WHEN_ON, SAFETY_CLASSES, _actions, _automations,
                          _disabled, _enabled_only, _failsafe_class,
                          _guards_safety, _ids_of, _label, _missing, _polls,
                          _resolve, _scripts, _steps_in, _target_ids,
                          _templated, _trigger_kind, _triggers,
                          _waits_on_unavailable, _watched, _watches_a_fault)


def _runs(house: House, item: dict) -> bool:
    """The automation is switched on and in the registry: one that is off
    does nothing, and `auto.forgotten_off` is about it."""
    return bool(item["entity_id"]) and str((house.states.get(
        item["entity_id"]) or {}).get("state") or "") == "on"


def _held_s(block: dict) -> float:
    """How long a trigger's `for:` is, in seconds; 0 without one. A length
    worked out by a template is an hour: it is a limit, and how long nobody
    can say here."""
    import shadow  # noqa: PLC0415 — see `automations._override_history`
    options = block.get("options")
    spec = block.get("for") or (options.get("for")
                                if isinstance(options, dict) else None)
    return _seconds(spec, shadow)


def _seconds(spec, shadow=None) -> float:
    if shadow is None:
        import shadow  # noqa: PLC0415
    try:
        return shadow._seconds(spec)  # noqa: SLF001 — the one reader of a duration
    except shadow.Refused:
        return 3600.0


# ---------------------------------------------------------------------------
# What a step ends, and what it starts
# ---------------------------------------------------------------------------

# The verbs that put something away for good, as an action's name and as a
# device action's `type`. Locking and closing count whatever set them off;
# switching off counts for the thing itself.
_SECURES = frozenset({"lock", "close_cover", "close_valve", "close"})
_ENDS = _SECURES | {"turn_off"}
_STARTS = frozenset({"turn_on", "open_cover", "open_valve", "open", "unlock"})
_BRANCHES = ("sequence", "then", "else", "default", "parallel")


def _call(house: House, step: dict) -> tuple[str, str, set[str], set[str]]:
    """``(domain, verb, entity ids, device ids)`` of one action step, or
    four empties."""
    service = str(step.get("action") or step.get("service") or "")
    if "." in service and not _templated(service):
        domain, _, verb = service.partition(".")
    elif step.get("device_id") and step.get("domain") and step.get("type"):
        domain, verb = str(step["domain"]), str(step["type"])
        if step.get("entity_id"):
            return domain, verb, {_resolve(house, str(step["entity_id"]))}, \
                {str(step["device_id"])}
    else:
        return "", "", set(), set()
    ids = {_resolve(house, e) for e in _target_ids(step)[0]}
    return domain, verb, ids, set(_ids_of(step, "device_id"))


def _device_ids(house: House, eids) -> set[str]:
    return {str((house.registry.get(e) or {}).get("device_id") or "")
            for e in eids} - {""}


def _ends(house: House, config: dict) -> list[dict]:
    """Every step that switches off, closes or locks a real thing:
    ``{domain, verb, entities, devices, waited, began, only}``. ``waited``
    is whether the run has waited a minute or more by then, ``began``
    whether this same run started the thing, ``only`` the trigger ids the
    branch it stands in is for (None: any)."""
    out: list[dict] = []

    def walk(steps, waited: bool, began: set, only):
        for step in listify(steps):
            if not isinstance(step, dict) or _disabled(step):
                continue
            only = _for_triggers(step, only)
            domain, verb, ids, devices = _call(house, step)
            if verb in _STARTS:
                began = began | ids | devices
            elif verb in _ENDS:
                kinds = {domain_of(e) for e in ids} or {domain}
                if not kinds <= SOFTWARE_DOMAINS:
                    out.append({
                        "domain": domain if domain != "homeassistant"
                        else next(iter(kinds)),
                        "verb": verb, "entities": ids, "devices": devices,
                        "waited": waited, "only": only,
                        "began": bool((ids | devices) & began)})
            if ("wait_template" in step or "wait_for_trigger" in step
                    or _seconds(step.get("delay")) >= LIMIT_MIN_S):
                waited = True
            for option in listify(step.get("choose")):
                if isinstance(option, dict):
                    walk(option.get("sequence"), waited, began,
                         _for_triggers({"if": option.get("conditions")}, only))
            repeat = step.get("repeat")
            if isinstance(repeat, dict):
                waited, began = walk(repeat.get("sequence"), waited, began,
                                     only)
            for key in _BRANCHES:
                if step.get(key) is not None:
                    waited, began = walk(
                        step[key], waited, began,
                        only if key != "then" else
                        _for_triggers({"if": step.get("if")}, only))
        return waited, began

    walk(_actions(config), False, set(), None)
    return out


def _for_triggers(step: dict, only):
    """The trigger ids a step's own conditions leave: ``only`` narrowed by
    any `condition: trigger` in it."""
    for cond in [step, *listify(step.get("if"))]:
        if isinstance(cond, dict) and cond.get("condition") == "trigger":
            ids = {str(i) for i in listify(cond.get("id"))}
            only = ids if only is None else only & ids
    return only


# ---------------------------------------------------------------------------
# auto.restart_forgets — a time limit a restart throws away
# ---------------------------------------------------------------------------

# A shorter hold than this is a debounce or a pulse, not a limit: a restart
# would have to land inside it.
LIMIT_MIN_S = 60.0
_PRESENCE_CLASSES = frozenset({"motion", "occupancy", "presence"})
RESTART_TEXT = "A restart makes some automations forget their time limit"


def _on_a_clock(config: dict) -> bool:
    """Something other than news sets it off: a clock, the sun, or Home
    Assistant starting. After a restart that trigger still comes round."""
    return any(_polls(t) or _trigger_kind(t) in ("time", "sun")
               for t in _triggers(config))


def _forgets(house: House, config: dict) -> list[dict]:
    """The steps of this automation a restart can stop from ever running:
    what a hold (`for:`) or a wait was timing.

    A lamp counts only when its own time on is the limit, and something
    movement ends (a sensor clear for ten minutes) only when it locks or
    closes: both come round again by themselves the next time somebody
    passes, and nearly every house has a few."""
    if _on_a_clock(config):
        return []
    triggers = [(str(t.get("id") if t.get("id") is not None else i), t)
                for i, t in enumerate(_triggers(config)) if not _disabled(t)]
    ends = _ends(house, config)
    out = []
    for tid, trig in triggers:
        watched = set(_watched(house, trig))
        devices = _device_ids(house, watched) | {
            str(d) for d in listify(trig.get("device_id"))}
        held = (_held_s(trig) >= LIMIT_MIN_S
                and not _waits_on_unavailable(trig))
        people = bool(watched) and all(
            _failsafe_class(house, e) in _PRESENCE_CLASSES for e in watched)
        for end in ends:
            if end["only"] is not None and tid not in end["only"]:
                continue
            itself = bool(end["entities"] & watched
                          or (end["devices"] | _device_ids(
                              house, end["entities"])) & devices)
            secures = end["verb"] in _SECURES or end["domain"] == "siren"
            if not (itself or secures) and (end["domain"] == "light" or people):
                continue
            if held or (end["waited"] and (itself or end["began"])):
                if end not in out:
                    out.append(end)
    return out


def restart_forgets(snap: dict, now: float) -> list[dict]:
    """ONE row naming every automation whose time limit a restart erases.

    An automation another one backs up on a clock or at startup is left
    out: whatever the restart lost, that one puts right."""
    house = House(snap)
    items = [(i, _enabled_only(i["config"])) for i in _automations(house)
             if _runs(house, i)]
    backed: set[str] = set()
    for _item, config in items:
        if _on_a_clock(config):
            for end in _ends(house, config):
                backed |= end["entities"]
    hits: list[dict] = []
    waits = False
    for item, config in items:
        if item["id"].startswith(BRAIN_PREFIX):
            continue                    # brAIn's own: its features time those
        ends = _forgets(house, config)
        if not ends or all(e["entities"] and e["entities"] <= backed
                           for e in ends):
            continue
        if (cannot_go_off(house, item, now) or {}).get("whole"):
            continue                    # `auto.safety_path` says that first
        if house.should_report(item["entity_id"], "auto.restart_forgets"):
            hits.append(item)
            waits = waits or any(e["waited"] for e in ends)
    if not hits:
        return []
    hits.sort(key=lambda i: i["alias"].casefold())
    names = [f"“{i['alias']}”" for i in hits]
    one = len(hits) == 1
    return [{
        "text": RESTART_TEXT,
        "headline": (f"{names[0]} forgets its time limit when Home Assistant "
                     "restarts" if one else
                     f"{len(hits)} automations forget their time limit when "
                     "Home Assistant restarts"),
        "detail": ((f"{names[0]} switches off, closes or locks something "
                    if one else
                    f"{join_names(names)} each switch off, close or lock "
                    "something ")
                   + "once it has been left long enough. If Home Assistant "
                     "restarts before then, the count is lost and does not "
                     "start again, so the thing stays as it was left."),
        "fix": ("Have " + ("it" if one else "each one")
                + " check on a clock as well: keep the trigger it has, add a "
                  "Time pattern trigger that runs every few minutes, and add "
                  "a State condition that the thing has been that way for "
                  "the whole time (its “For”)."
                + (" One that waits inside its actions needs a second "
                   "automation that checks like this." if waits else "")),
        "severity": "info",
        "fixable": True,
        "entity_id": hits[0]["entity_id"] if one else "",
        "items": [i["entity_id"] for i in hits],
    }]


# ---------------------------------------------------------------------------
# auto.safety_path — an alarm that waits for something that never happens
# ---------------------------------------------------------------------------

# What an entity of each domain can report, where Core fixes the list, in
# the order a sentence says them.
_ON_OFF = ("on", "off")
_DOORS = ("open", "closed", "opening", "closing")
_REPORTS = {
    **dict.fromkeys(("binary_sensor", "switch", "input_boolean", "light",
                     "fan", "siren", "humidifier"), _ON_OFF),
    "cover": _DOORS, "valve": _DOORS,
    "lock": ("locked", "unlocked", "locking", "unlocking", "jammed", "open",
             "opening"),
    "alarm_control_panel": (
        "triggered", "armed_away", "armed_home", "armed_night", "disarmed",
        "armed_vacation", "armed_custom_bypass", "pending", "arming",
        "disarming"),
}
_NO_READING = frozenset({"unavailable", "unknown"})
# A percentage that cannot leave 0 to 100, by what it measures.
_BOUNDED_CLASSES = frozenset({"battery", "humidity", "moisture"})
# A sensor that has read trouble this long, under an alarm for it at least
# this old that has never gone off.
STUCK_DAYS = 2
STUCK_SINCE_DAYS = 30


def _attrs(house: House, eid: str) -> dict:
    return (house.states.get(eid) or {}).get("attributes") or {}


def _is_number(house: House, eid: str) -> bool:
    attrs = _attrs(house, eid)
    return bool(attrs.get("unit_of_measurement") or attrs.get("state_class"))


def _reports(house: House, eid: str) -> tuple | None:
    """The states this entity can be in, or None when that is not known: an
    entity the house does not have (`auto.dead_ref`'s), one whose own state
    now is outside the list, a sensor of free text."""
    if eid not in house.states:
        return None
    options = _attrs(house, eid).get("options")
    known = (tuple(str(o) for o in options)
             if isinstance(options, (list, tuple)) and options
             else _REPORTS.get(domain_of(eid)))
    now = str(house.states[eid].get("state") or "")
    if not known or (now not in known and now not in _NO_READING):
        return None
    return known


def _values(house: House, raw) -> list[str] | None:
    """The states a trigger or condition names, or None when one of them is
    not a plain state: a template, a helper's id, a value YAML read as true
    or false (Home Assistant refuses the automation outright)."""
    out = []
    for value in listify(raw):
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            return None
        text = str(value)
        if _templated(text) or text in house.states:
            return None
        out.append(text)
    return out


def _said_states(states) -> str:
    said = [f"“{s}”" for s in states[:6]]
    if len(states) > 6:
        said.append(f"one of {len(states) - 6} others")
    return (", ".join(said[:-1]) + " or " + said[-1]
            if len(said) > 1 else said[0])


def _state_never(house: House, eid: str, raw) -> dict | None:
    """Why ``eid`` can never be in any of the states named, or None."""
    wanted = _values(house, raw)
    if not wanted or _NO_READING & set(wanted):
        return None
    known = _reports(house, eid)
    if known is not None:
        if set(known) & set(wanted):
            return None
        return {"entity": eid, "wants": _said_states(wanted),
                "reports": known}
    if (_is_number(house, eid) and num(house.states[eid].get("state"))
            is not None and all(num(w) is None for w in wanted)):
        return {"entity": eid, "wants": _said_states(wanted), "number": True}
    return None


def _number_never(house: House, eid: str, block: dict) -> dict | None:
    """Why ``eid`` can never cross a numeric block's bounds, or None."""
    if block.get("attribute") or block.get("value_template") \
            or eid not in house.states:
        return None
    above, below = block.get("above"), block.get("below")
    low = num(above) if isinstance(above, (int, float, str)) else None
    high = num(below) if isinstance(below, (int, float, str)) else None
    if (above is not None and low is None) or (
            below is not None and high is None):
        return None                     # a bound another entity sets
    wants = " and ".join(
        ([f"above {low:g}"] if low is not None else [])
        + ([f"below {high:g}"] if high is not None else []))
    known = _reports(house, eid)
    if known is not None and all(num(s) is None for s in known):
        return {"entity": eid, "wants": wants, "reports": known}
    if low is not None and high is not None and low >= high:
        return {"entity": eid, "wants": wants, "nothing": True}
    attrs = _attrs(house, eid)
    floor = top = None
    if domain_of(eid) in ("number", "input_number"):
        floor, top = num(attrs.get("min")), num(attrs.get("max"))
    elif (str(attrs.get("unit_of_measurement") or "") == "%"
            and _failsafe_class(house, eid) in _BOUNDED_CLASSES):
        floor, top = 0.0, 100.0
    if low is not None and top is not None and low >= top:
        return {"entity": eid, "wants": wants, "limit": f"at most {top:g}"}
    if high is not None and floor is not None and high <= floor:
        return {"entity": eid, "wants": wants, "limit": f"at least {floor:g}"}
    return None


def _trigger_never(house: House, trig: dict) -> dict | None:
    """Why this trigger can never fire, or None when it can or nobody can
    say. Any one of the entities it watches is enough to set it off, so all
    of them have to be impossible."""
    kind = _trigger_kind(trig)
    if kind not in ("state", "numeric_state"):
        return None
    watched = _watched(house, trig)
    if not watched or any(_missing(house, e) for e in watched):
        return None
    if kind == "numeric_state":
        found = [_number_never(house, e, trig) for e in watched]
    elif trig.get("attribute"):
        return None
    else:
        found = [_state_never(house, e, trig.get("to"))
                 or _state_never(house, e, trig.get("from")) for e in watched]
    return found[0] if all(found) else None


def _conditions_never(house: House, config: dict) -> dict | None:
    """The first of the automation's own conditions that can never hold.
    Every one of them has to, and each entity of one has to as well."""
    raw = config.get("conditions")
    pending = list(listify(config.get("condition") if raw is None else raw))
    while pending:
        cond = pending.pop(0)
        if not isinstance(cond, dict) or _disabled(cond):
            continue
        kind = str(cond.get("condition") or "").lower()
        if kind == "and":
            pending = list(listify(cond.get("conditions"))) + pending
            continue
        if kind not in ("state", "numeric_state") or cond.get("attribute") \
                or cond.get("match") == "any":
            continue
        for ref in listify(cond.get("entity_id")):
            eid = _resolve(house, str(ref))
            never = (_state_never(house, eid, cond.get("state"))
                     if kind == "state" else _number_never(house, eid, cond))
            if never:
                return never
    return None


def _is_bad(house: House, eid: str, state: str) -> bool:
    """This state is the thing being wrong, by the entity's own kind. A
    door that is shut, or a washer that is off, is not: a rule waiting for
    one of those has simply not been needed."""
    if domain_of(eid) == "alarm_control_panel":
        return state == "triggered"
    cls = _failsafe_class(house, eid)
    return domain_of(eid) == "binary_sensor" and (
        (state == "on" and cls in SAFETY_CLASSES | {"problem", "tamper"})
        or (state == "off" and cls in GOOD_WHEN_ON))


def _already_there(house: House, item: dict, config: dict,
                   now: float) -> dict | None:
    """The one sensor an alarm waits on has read trouble for days, and the
    alarm has never gone off: it can only go off when the sensor changes
    INTO that, and it never leaves it."""
    st = house.states.get(item["entity_id"]) or {}
    age = age_days((house.registry.get(item["entity_id"]) or {})
                   .get("created_at"), now)
    if ((st.get("attributes") or {}).get("last_triggered") or age is None
            or age < STUCK_SINCE_DAYS or listify(
                config.get("conditions") or config.get("condition"))):
        return None
    triggers = _triggers(config)
    if len(triggers) != 1 or _trigger_kind(triggers[0]) != "state" \
            or triggers[0].get("attribute"):
        return None
    watched = _watched(house, triggers[0])
    wanted = _values(house, triggers[0].get("to")) or []
    if len(watched) != 1 or _held_s(triggers[0]) >= STUCK_DAYS * DAY:
        return None
    seen = house.states.get(watched[0]) or {}
    since = parse_ts(seen.get("last_changed"))
    state = str(seen.get("state") or "")
    if (state not in wanted or not _is_bad(house, watched[0], state)
            or since is None or now - since < STUCK_DAYS * DAY):
        return None
    return {"entity": watched[0], "stuck": state, "since": since}


def _is_a_net(house: House, config: dict) -> bool:
    """Whether somebody is relying on this automation for the day something
    goes wrong: it answers a leak, smoke, gas or intruder alarm, it reports
    a fault, or it locks, closes or silences something."""
    if _guards_safety(house, config) or _watches_a_fault(house, config):
        return True
    return any(e["verb"] in _SECURES or e["domain"] == "siren"
               for e in _ends(house, config))


def cannot_go_off(house: House, item: dict, now: float) -> dict | None:
    """What stops a safety net from ever working as it is written, or None:
    ``{"never": [faults], "whole": bool, "condition": bool}``. Asked by
    `automations.never_fired` too, which must not call such a rule unused."""
    config = _enabled_only(item["config"])
    if "use_blueprint" in config or not _is_a_net(house, config):
        return None
    triggers = _triggers(config)
    never = [n for n in (_trigger_never(house, t) for t in triggers) if n]
    if never:
        return {"never": never, "whole": len(never) == len(triggers),
                "condition": False}
    # Once it has runs of its own, `auto.condition_never_passes` judges its
    # condition by them.
    runs = (house.snap.get("traces") or {}).get(f"automation.{item['id']}")
    if len(runs or ()) < CONDITION_MIN_RUNS:
        cond = _conditions_never(house, config)
        if cond:
            return {"never": [cond], "whole": True, "condition": True}
    stuck = _already_there(house, item, config, now)
    return stuck and {"never": [stuck], "whole": True, "condition": False}


def _never_said(house: House, fault: dict, condition: bool = False) -> str:
    """One fault as a sentence."""
    name = house.label(fault["entity"])
    if fault.get("stuck"):
        return (f"It waits for {name} to change to “{fault['stuck']}”, and it "
                f"has read that since at least {when(fault['since'])}, so "
                "there is no change left to notice.")
    wants = ("Its condition lets it act only while" if condition
             else "It waits until") + f" {name} reads {fault['wants']}"
    if fault.get("number"):
        return f"{wants}, but that is only ever a number."
    if fault.get("nothing"):
        return f"{wants}, and no number is both."
    if fault.get("limit"):
        return f"{wants}, but that is {fault['limit']}."
    return f"{wants}, but that is only ever {_said_states(fault['reports'])}."


def _never_fix(house: House, found: dict) -> str:
    fault = found["never"][0]
    name = house.label(fault["entity"])
    part = "condition" if found["condition"] else "trigger"
    if fault.get("stuck"):
        return (f"Check {name}: test it, and see that it goes back to normal "
                "afterwards.")
    if fault.get("reports"):
        alarm = (fault["reports"] == _ON_OFF
                 and _failsafe_class(house, fault["entity"]) in SAFETY_CLASSES)
        return (f"Change the {part} to “on”, which is what {name} reads when "
                "it finds something, then test it." if alarm else
                f"Change the {part} to one of the states {name} does report, "
                "then test it.")
    return (f"Change the {part} to a value {name} can reach, then test it.")


def safety_path(snap: dict, now: float) -> list[dict]:
    """One row per safety net that cannot work as it is written.

    An alarm that has simply never been needed is never mentioned: what is
    read is whether its trigger CAN match, not whether it has."""
    house = House(snap)
    out = []
    for item in _automations(house):
        if not _runs(house, item):
            continue
        found = cannot_go_off(house, item, now)
        if not found or not house.should_report(item["entity_id"],
                                                "auto.safety_path"):
            continue
        detail = " ".join(dict.fromkeys(
            _never_said(house, f, found["condition"])
            for f in found["never"][:3]))
        out.append({
            "text": f"{_label('Automation', item)} " + (
                "cannot run while its sensor stays as it is"
                if found["never"][0].get("stuck") else
                "can never run as it is written" if found["whole"] else
                "has a trigger that can never happen"),
            "detail": detail + ("" if found["whole"] else
                                " Its other triggers can still start it."),
            "fix": _never_fix(house, found),
            "severity": "info",
            "fixable": not found["never"][0].get("stuck"),
            "entity_id": item["entity_id"],
            "evidence": [{"entity": f["entity"], "value": str(
                (house.states.get(f["entity"]) or {}).get("state") or "")}
                for f in found["never"][:3]],
        })
    return out


# ---------------------------------------------------------------------------
# auto.tag_never_sent — clearing a notification nothing sends
# ---------------------------------------------------------------------------

CLEAR = "clear_notification"
# The tags brAIn and the other BRUH apps put on what they send themselves
# (`deliveries.TAG_PREFIX`, BRUH Browser's errands, BRUH Bambu Studio's
# alerts): no automation sends those, and one may well clear them.
OWN_TAGS = ("brain-", "bruh-", "bruh_")
_BARE_NAME = re.compile(r"^\s*\{\{\s*([\w.]+)\s*\}\}\s*$")
_TEMPLATE_PART = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)


def _notes(config: dict) -> list[tuple[str, object]]:
    """``(message, tag)`` of every step that sends to a phone. The tag is
    "" when there is none, and None when a template decides the whole of
    what is sent."""
    out = []
    for step in _steps_in(config):
        service = str(step.get("action") or step.get("service") or "")
        data = step.get("data") or step.get("data_template")
        if step.get("domain") == "mobile_app" and step.get("type") == "notify":
            message, inner = step.get("message"), data
        elif service.startswith("notify.") or (
                _templated(service) and isinstance(data, dict)
                and "message" in data):
            if isinstance(data, str):
                out.append((data, None))
                continue
            data = data if isinstance(data, dict) else {}
            message, inner = data.get("message"), data.get("data")
        else:
            continue
        if isinstance(inner, str) and _templated(inner):
            out.append((str(message or ""), None))
            continue
        tag = inner.get("tag") if isinstance(inner, dict) else None
        out.append((str(message or ""), "" if tag is None else str(tag)))
    return out


def _passed(house: House, script: str, name: str) -> list | None:
    """The values the house's automations and scripts pass a script for one
    of its fields, or None when one of them works it out. Nothing passed
    anywhere is None too: a person or a dashboard is what calls it."""
    out = []
    for item in [*_automations(house), *_scripts(house)]:
        for step in _steps_in(item["config"]):
            service = str(step.get("action") or step.get("service") or "")
            data = step.get("data") or step.get("data_template")
            if service == "script.turn_on" and f"script.{script}" in \
                    _target_ids(step)[0]:
                data = data.get("variables") if isinstance(data, dict) else None
            elif service != f"script.{script}":
                continue
            if data is None:
                continue
            if not isinstance(data, dict) or _templated(data.get(name)):
                return None
            if data.get(name) is not None:
                out.append(str(data[name]))
    return out or None


def _could_be(house: House, item: dict, script: bool, tag: str) -> list:
    """The tags one templated tag may turn out as: plain strings, or
    patterns where part of it is worked out."""
    bare = _BARE_NAME.match(tag)
    name = bare.group(1) if bare else ""
    if name == "trigger.id":
        return [str(t.get("id") if t.get("id") is not None else i)
                for i, t in enumerate(_triggers(item["config"]))]
    if name and "." not in name:
        own = [s["variables"][name] for s in _steps_in(item["config"])
               if isinstance(s.get("variables"), dict)
               and name in s["variables"]]
        values = own or (_passed(house, item["id"], name) if script else None)
        if values and not any(_templated(v) for v in values):
            field = (item["config"].get("fields") or {}).get(name)
            spare = field.get("default") if isinstance(field, dict) else None
            return [str(v) for v in values] + (
                [str(spare)] if spare is not None else [])
    parts = [re.escape(p) for p in _TEMPLATE_PART.split(tag)]
    return [re.compile(".*".join(parts) + r"\Z", re.S)]


def _unseen_senders(house: House) -> str:
    """Why a tag nobody here sends may still be sent, or "": an automation
    or script whose definition brAIn does not read (a package's; one Home
    Assistant only remembers is gone), or a blueprint that sets a tag of
    its own."""
    read = {("automation", i["alias"]) for i in _automations(house)
            } | {("script", i["alias"]) for i in _scripts(house)}
    known = {i["entity_id"] for i in [*_automations(house), *_scripts(house)]}
    keys = {i["id"] for i in _scripts(house)}
    if any(domain_of(e) in ("automation", "script") and e not in known
           and not _attrs(house, e).get("restored")
           and (domain_of(e), str(_attrs(house, e).get("friendly_name")))
           not in read
           and str((house.registry.get(e) or {}).get("unique_id")) not in keys
           for e in house.states):
        return ("some automations or scripts here are defined where brAIn "
                "does not read them, and one of those may send it")
    base = str(house.snap.get("blueprints_dir") or "")
    for kind, items in (("automation", _automations(house)),
                        ("script", _scripts(house))):
        for item in items:
            use = item["config"].get("use_blueprint")
            if not isinstance(use, dict):
                continue
            try:
                with open(os.path.join(base, kind, str(use.get("path"))),
                          encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                text = "tag"            # unread is not "it sends none"
            if re.search(r"\btag\b", text):
                return ("a blueprint used here sets a notification's tag, "
                        "and it may be this one")
    return ""


def tag_never_sent(snap: dict, now: float) -> list[dict]:
    """One row per automation or script that clears tags nothing sends."""
    house = House(snap)
    sent: list = []
    cleared: list[tuple[str, dict, list[str]]] = []
    for kind, items in (("Automation", _automations(house)),
                        ("Script", _scripts(house))):
        for item in items:
            # What is sent is read off every step, a disabled one and a
            # switched-off automation's included: either may be back
            # tomorrow. What is cleared, only off what runs.
            for message, tag in _notes(item["config"]):
                if message.strip() == CLEAR:
                    continue
                if tag is None:
                    sent.append(re.compile(".*", re.S))
                elif _templated(tag):
                    sent += _could_be(house, item, kind == "Script", tag)
                elif tag:
                    sent.append(tag)
            if kind == "Automation" and not _runs(house, item):
                continue
            tags = sorted({
                tag for message, tag in _notes(_enabled_only(item["config"]))
                if message.strip() == CLEAR and tag and not _templated(tag)
                and not tag.startswith(OWN_TAGS)})
            if tags:
                cleared.append((kind, item, tags))
    plain = {s for s in sent if isinstance(s, str)}
    patterns = [s for s in sent if not isinstance(s, str)]
    out = []
    for kind, item, tags in cleared:
        dead = [t for t in tags if t not in plain
                and not any(p.match(t) for p in patterns)]
        if not dead or not house.should_report(item["entity_id"],
                                               "auto.tag_never_sent"):
            continue
        text = f"{_label(kind, item)} clears a notification nothing sends"
        unseen = _unseen_senders(house)
        if unseen:
            house.gave_up("auto.tag_never_sent", [{
                "entity_id": item["entity_id"], "text": text}], unseen,
                kind="explained")
            continue
        one = len(dead) == 1
        near = (difflib.get_close_matches(dead[0], sorted(plain), n=1,
                                          cutoff=0.6) or [""])[0]
        named = join_names([f"“{t}”" for t in dead])
        out.append({
            "text": text,
            "headline": (f"{_label(kind, item)} clears the notification "
                         f"tagged {named}, which nothing sends" if one else
                         f"{_label(kind, item)} clears {len(dead)} "
                         "notifications nothing sends"),
            "detail": (f"No automation or script here sends a notification "
                       f"with the tag {named}, so clearing it does nothing."
                       if one else
                       "No automation or script here sends a notification "
                       f"with any of these tags: {named}. Clearing them does "
                       "nothing.")
                      + (f" The closest tag to “{dead[0]}” that is sent is "
                         f"“{near}”." if near else ""),
            "fix": ((f"If “{dead[0]}” is meant to be “{near}”, use that tag. "
                     if near else
                     "If it is meant to clear one of your notifications, put "
                     "the same tag on that notification. " if one else
                     "Put the same tags on the notifications they are meant "
                     "to clear. ")
                    + ("Otherwise take the step out." if one else
                       "Take out the steps that are not needed.")),
            "severity": "info",
            "fixable": True,
            "entity_id": item["entity_id"],
        })
    return out


CHECKS = [
    {"id": "auto.safety_path", "area": "automations",
     "title": "Safety automations that can never run",
     "needs": ("states", "registry", "automations"), "run": safety_path},
    {"id": "auto.restart_forgets", "area": "automations",
     "title": "Time limits a restart forgets",
     "needs": ("states", "registry", "automations"), "run": restart_forgets},
    {"id": "auto.tag_never_sent", "area": "automations",
     "title": "Notifications cleared that nothing sends",
     "needs": ("states", "registry", "automations"), "run": tag_never_sent},
]

__all__ = ["CHECKS"]
