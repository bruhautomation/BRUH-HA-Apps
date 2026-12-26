"""Batteries: which are low or gone quiet, and which are nobody's to change.

A file of its own because `devices`, `network` and `forecasts` all read what
kind of battery a device takes and how low is low.
"""
from __future__ import annotations

from ._util import House, age_days, domain_of, num, parse_ts, when

BATTERY_LOW_PCT = 15
# A battery the household has said they know about reopens as a new row
# only when it is below this: still low, and now close to gone.
BATTERY_ACK_REOPEN_PCT = 10
BATTERY_SILENT_DAYS = 7
# How much of a published battery type a row prints (`battery_type`).
BATTERY_TYPE_MAX = 24
# A battery sensor that reads 0 today and has read nothing but 0 for at
# least this many days of its recorded history is not a cell running down:
# a mains-powered device publishing an unused battery field (a Z-Wave
# energy meter carries the command class and fills it with 0) reads 0 from
# the day it was included. A real battery that went flat has a history
# above 0 before it. Fewer days than this is too short to tell the two apart,
# so the row is still filed.
BATTERY_NEVER_CHARGED_DAYS = 7


# ---------------------------------------------------------------------------
# dev.battery_low — a threshold, and the case a threshold misses
# ---------------------------------------------------------------------------

def _is_battery(st: dict) -> bool:
    attrs = st.get("attributes") or {}
    return attrs.get("device_class") == "battery" and attrs.get(
        "unit_of_measurement") == "%"


# Batteries somebody CHARGES rather than replaces. A phone sits under 15%
# most evenings and is plugged in at bedtime; an EV, a home battery and a
# UPS run their charge down and back up by design; a robot vacuum goes
# back to its dock. Every one of them carries `device_class: battery` in
# percent, so `dev.battery_low` filed "Replace the battery." about a
# phone — the wrong remedy on a row that was never a fault, and a fresh
# one on every dip, because the row clears the moment it recharges.
#
# Decided by the integration that provides the battery and by what else
# the device is, never by its name. The platforms are the ones whose
# battery is the rechargeable kind by construction: the companion app
# (phones, watches, tablets, laptops), UPS monitors, home batteries and
# inverters, EVs, and robot vacuums and mowers. An integration that
# covers both kinds (Xiaomi's, Gardena's — a vacuum and a water timer on
# AA cells) is deliberately absent and decided by what else the device is.
#
# What none of those signals can settle — a battery on a device whose
# integration is not on the list and that has nothing else beside it — is
# asked of the house's own reading (`world_model`), which reads the maker,
# model and name in whatever language the house uses, and is believed only
# above its confidence floor. It comes LAST: a reading may add a charged
# battery the integration could not name, and never takes one away.
RECHARGEABLE_PLATFORMS = frozenset({
    "mobile_app",
    "nut", "apcupsd",
    "powerwall", "enphase_envoy", "solaredge", "fronius", "growatt_server",
    "goodwe", "solax", "huawei_solar", "sonnen", "victron_remote_monitoring",
    "tesla_fleet", "teslemetry", "tessie", "renault", "bmw_connected_drive",
    "volvo", "nissan_leaf", "mercedes_me", "kia_uvo", "smartcar",
    "polestar", "audiconnect", "volkswagen_carnet", "ohme", "zappi",
    "roborock", "ecovacs", "roomba", "neato", "sharkiq", "dreame",
    "husqvarna_automower",
})
# And a device that IS one of these, whoever provides its battery: a
# vacuum or a mower docks to charge, and anything that reports itself
# charging is charged.
RECHARGEABLE_DOMAINS = frozenset({"vacuum", "lawn_mower"})


def rechargeable(house: House, eid: str) -> bool:
    """Whether this battery is charged rather than replaced.

    Shared with `forecast.battery`, whose remedy ("have a replacement
    ready") is wrong in the same way, so the two cannot disagree about
    which batteries those are.
    """
    reg = house.registry.get(eid) or {}
    if str(reg.get("platform") or "") in RECHARGEABLE_PLATFORMS:
        return True
    device = reg.get("device_id")
    if not device:
        return _read_as_rechargeable(house, eid)
    for row in house.entities:
        if row.get("device_id") != device or not row.get("entity_id"):
            continue
        other = str(row["entity_id"])
        if domain_of(other) in RECHARGEABLE_DOMAINS:
            return True
        attrs = (house.states.get(other) or {}).get("attributes") or {}
        cls = (attrs.get("device_class") or row.get("device_class")
               or row.get("original_device_class"))
        if domain_of(other) == "binary_sensor" and cls == "battery_charging":
            return True
    return _read_as_rechargeable(house, eid)


def _docks(house: House, eid: str) -> bool:
    """A charged battery something puts back on charge by routine: one the
    integration provides as that kind (a phone, a car, a home battery) or
    on a device that docks (a vacuum, a mower)."""
    reg = house.registry.get(eid) or {}
    if str(reg.get("platform") or "") in RECHARGEABLE_PLATFORMS:
        return True
    return any(domain_of(other) in RECHARGEABLE_DOMAINS
               for other in house.siblings(eid))


def _read_as_rechargeable(house: House, eid: str) -> bool:
    """A confident world-model reading, and nothing guessed from a name.

    No fallback on purpose: a word list here would be the rule this
    function exists to replace, and "I could not tell" keeps the battery
    on the list of things somebody has to go and change.
    """
    import world_model  # noqa: PLC0415 — a leaf; imported where it is read
    return world_model.battery_kind(house.world, eid, None) == "rechargeable"


def _never_above_zero(snap: dict, entity_id: str) -> bool:
    """Whether the recorded history says this battery has only ever read 0.

    Read off `battery_stats` (sixty days of daily means). No history, or
    too little of it, is "I could not tell" and answers False — the row
    is filed as it always was.
    """
    rows = (snap.get("battery_stats") or {}).get(entity_id) or []
    means = [num(r.get("mean")) for r in rows if isinstance(r, dict)]
    means = [m for m in means if m is not None]
    if len(means) < BATTERY_NEVER_CHARGED_DAYS:
        return False
    return max(means) <= 0


# A power or energy reading that changed inside this window is the device
# running, whatever its battery field says.
MAINS_LIVE_S = 86400
MAINS_CLASSES = frozenset({"power", "energy", "current", "apparent_power"})


def _runs_on_mains(house: House, eid: str, now: float) -> bool:
    """Whether a sibling power or energy sensor is reporting live readings.

    A 0% battery beside watts that moved in the last day is a mains device
    filling an unused battery field — the same claim `_never_above_zero`
    makes from a week of statistics, made from the live states the snapshot
    already holds. A sensor unavailable, not a number, or still for a day is
    no evidence, and the row files as it always did.
    """
    for other in house.siblings(eid):
        st = house.states.get(other) or {}
        attrs = st.get("attributes") or {}
        if attrs.get("device_class") not in MAINS_CLASSES:
            continue
        if num(st.get("state")) is None:
            continue
        changed = parse_ts(st.get("last_changed"))
        if changed is not None and now - changed <= MAINS_LIVE_S:
            return True
    return False


def _battery_outlook(snap: dict, eid: str, level: float, now: float) -> str:
    """"It usually loses about 0.8% a day, so it should run out around 3
    Dec." from the sixty days of daily means the snapshot keeps; with too
    few days or no steady fall it says brAIn does not know. A low-battery
    finding owes its reader the level, the usual drain and a rough date
    (#829); this is the second and third, read rather than guessed."""
    rows = (snap.get("battery_stats") or {}).get(eid)
    points = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        start, mean = num(r.get("start")), num(r.get("mean"))
        if start is not None and mean is not None:
            points.append(((start - now) / 86400.0, mean))
    if level <= 0:
        return ""
    # Too few days to read a drain from is said, never guessed (#1865): a
    # level alone does not say how long a battery lasts.
    unknown = (" brAIn has not measured how fast this battery drains yet, "
               "so it does not know how long it will last.")
    if len(points) < 7:
        return unknown
    import baselines  # noqa: PLC0415 — as checks/forecasts.py does
    fit = baselines.least_squares(points)
    if fit is None or fit[0] > -0.05:
        span = round(-min(p[0] for p in points))
        return (f" It has held about level over the last {span} days, so "
                "brAIn cannot say when it will run out.")
    import datetime as dt  # noqa: PLC0415
    days = level / -fit[0]
    if days > 400:
        return (f" It loses about {-fit[0]:.2f}% a day, so it should last "
                "more than a year.")
    date = dt.datetime.fromtimestamp(now + days * 86400.0)
    return (f" It usually loses about {-fit[0]:.1f}% a day, so it should run "
            f"out around {date.day} {date:%b}.")


def battery_type(house: House, device_id: str) -> str:
    """The battery a device takes ("CR2032", "2× AAA"), or "" when nothing
    in Home Assistant says.

    Read off whichever entity of the device publishes it as an attribute
    (`battery_type` and `battery_quantity`, as the Battery Notes integration
    does). Never worked out from a model name: a wrong size is a trip to the
    shop for the wrong battery."""
    for eid in house.on_device(device_id):
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        kind = attrs.get("battery_type")
        kind = " ".join(kind.split()) if isinstance(kind, str) else ""
        if not kind or kind.lower() in ("unknown", "unavailable", "none"):
            continue
        count = num(attrs.get("battery_quantity"))
        if count and count > 1:
            kind = f"{count:g}× {kind}"
        return kind[:BATTERY_TYPE_MAX]
    return ""


def _type_said(kind: str) -> str:
    """" Battery type: CR2032." after a sentence, or "" when not known."""
    return f" Battery type: {kind}." if kind else ""


def _battery_todo(who: str, line: str = "", kind: str = "") -> dict:
    """What To Do says for a battery row, from the parts the check has:
    the device and the job ("Replace the battery in the Hall sensor"), and
    the one thing to add under it, never cut out of `fix` (#879). The type
    comes first: it is what somebody reads in the shop."""
    from . import network  # noqa: PLC0415 — network imports this module
    line = f"{_type_said(kind)} {line}".strip()
    return {"todo_text": f"Replace the battery in {network.the_name(who)}",
            **({"todo_line": line} if line else {})}


def _trigger_devices(house: House) -> dict[str, list[str]]:
    """``{device_id: [automation name]}`` — the devices an automation that is
    on starts from: a device or Z-Wave event trigger naming the device (one
    id or a list, on the trigger or in its ``event_data``), or a trigger
    naming one of its entities. A wall remote's battery is the automation's
    battery: when it runs out the automation stops, and nothing says so."""
    import shadow  # noqa: PLC0415 — panel-local, a leaf
    out: dict[str, list[str]] = {}
    autos = {str(e.get("unique_id") or ""): str(e["entity_id"])
             for e in house.entities
             if e.get("platform") == "automation" and e.get("entity_id")}
    for cfg in house.snap.get("automations") or ():
        if not isinstance(cfg, dict):
            continue
        auto = autos.get(str(cfg.get("id") or ""), "")
        if auto and str((house.states.get(auto) or {}).get("state")) == "off":
            continue
        name = str(cfg.get("alias") or (house.name(auto) if auto else "")
                   or "an automation")[:80]
        for trig in shadow.triggers_of(cfg):
            if not isinstance(trig, dict):
                continue
            data = trig.get("event_data")
            data = data if isinstance(data, dict) else {}
            devices: list[str] = []
            for value in (trig.get("device_id"), data.get("device_id")):
                devices += [value] if isinstance(value, str) else [
                    str(v) for v in value or () if isinstance(v, str)] \
                    if isinstance(value, list) else []
            ids = trig.get("entity_id")
            for eid in [ids] if isinstance(ids, str) else (
                    ids if isinstance(ids, list) else []):
                dev = house.device_of(str(eid))
                if dev:
                    devices.append(str(dev["id"]))
            for dev_id in devices:
                if name not in out.setdefault(dev_id, []):
                    out[dev_id].append(name)
    return out


def _battery_trail(house: House, eid: str, kind: str, reason: str) -> None:
    """A low battery the check stood down for, on the decision trail, so
    "why was I not told" has the rule's own answer (`explain_decision`)."""
    house._note({"kind": kind, "subject": eid, "check": "dev.battery_low",
                 "reason": reason})


def silent_text(who: str) -> str:
    """What this check calls a battery that stopped reporting; also how To Do
    knows that is what a chore is about (`chore_clear`)."""
    return f"{who} has stopped reporting its battery"


def battery_low(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    starts = _trigger_devices(house)
    # A node the Z-Wave controller has declared dead is dev.zwave_dead's
    # row: the battery it shows is the last thing it said before the mesh
    # lost it (often a frozen 0%), and "replace the battery" under it is
    # the same box under a second fix — `dev.unavailable`'s rule, through
    # the same helper so the two cannot disagree about which box that is.
    from . import devices  # noqa: PLC0415 — devices imports this module
    dead_devices = devices._zwave_dead_devices(house)
    # A device its own radio has not heard from (a Z-Wave battery node, a
    # Zigbee device gone for a week) is the network's row: the battery it
    # shows is the last thing it said, and that row already says when it was
    # last heard and to check it. One quiet for hours keeps a low battery's
    # row, and is not also said to have stopped reporting.
    from . import network  # noqa: PLC0415 — network imports this module
    dead_devices = (dead_devices | network.zwave_silent_devices(house, now)
                    | network.zigbee_quiet_devices(house, now, "dropped"))
    quiet = network.zigbee_quiet_devices(house, now)
    out = []
    flagged: list[tuple[str, dict]] = []
    for eid, st in devices._live_hardware(house):
        if _is_low_battery_flag(eid, st):
            flagged.append((eid, st))
            continue
        if not _is_battery(st):
            continue
        dev = house.device_of(eid)
        level = num(st.get("state"))
        low = level is not None and level <= BATTERY_LOW_PCT
        if dev and dev["id"] in dead_devices:
            if low:
                _battery_trail(house, eid, "claimed",
                               "the device is not answering on its network, "
                               "and that row says to check its battery")
            continue
        # Charged, not replaced: see RECHARGEABLE_PLATFORMS. Both halves
        # of this check are about a cell somebody has to go and change,
        # and neither is true of a phone at 9% or an app that has not
        # reported since it was uninstalled.
        # Except a charged battery on a device an automation starts from
        # that nothing puts back on charge by routine (a rechargeable wall
        # remote, not a phone or a vacuum on its dock): run flat, it stops
        # the automation as surely as a spent cell does.
        charged = rechargeable(house, eid)
        if charged and not (dev and starts.get(dev["id"])
                            and not _docks(house, eid)):
            if low:
                _battery_trail(house, eid, "explained",
                               "brAIn reads it as a battery that is charged "
                               "rather than replaced")
            continue
        # Wrong on one of these rows writes an exception fact, and the
        # check has to read it, or it files the same row in new words.
        if not house.should_report(eid, "dev.battery_low"):
            continue
        if level == 0 and (_never_above_zero(snap, eid)
                           or _runs_on_mains(house, eid, now)):
            _battery_trail(house, eid, "explained",
                           "it has only ever read 0%, or the device is "
                           "running on mains power")
            continue
        who = house.device_name(dev) if dev else house.name(eid)
        kind = battery_type(house, dev["id"]) if dev else ""
        if low:
            # Acknowledged: new words only when it went further down than
            # it was (and under the floor); one acknowledged already under
            # the floor is not news until it drops below that level.
            at = house.acknowledged_level(eid, "dev.battery_low")
            worse = (house.acknowledged(eid, "dev.battery_low")
                     and at is not None
                     and level < min(at, BATTERY_ACK_REOPEN_PCT))
            # A device an automation starts from (a wall remote, a
            # button): when its battery goes the automation stops, so the
            # row says which, and a record of Wrongs about other batteries
            # does not hold it back (`triage._record_held`'s `_floor`).
            drives = starts.get(dev["id"]) if dev else None
            out.append({
                "text": (f"{who} battery is almost flat" if worse
                         else f"{who} battery is low"),
                "detail": f"{level:g}% as of {when(st.get('last_updated'))}."
                          + _battery_outlook(snap, eid, level, now)
                          + (_drives_said(drives) if drives else "")
                          + house.placed(eid, who),
                **({"_floor": "an automation starts from this device, and "
                              "it stops working when the battery runs out"}
                   if drives else {}),
                "fix": ("Charge it." if charged else
                        f"Replace the battery.{_type_said(kind)} If this "
                        "device runs off mains power and has no battery, "
                        "disable its battery entity in Home Assistant "
                        "instead."
                        if level == 0 else
                        f"Replace the battery.{_type_said(kind)}"),
                "severity": "warning" if level > 5 else "serious",
                "fixable": False,
                "entity_id": eid,
                **({"todo_text": f"Charge {network.the_name(who)}",
                    "todo_line": ""} if charged else
                   _battery_todo(who, "If it runs off mains power and has "
                                      "no battery, disable its battery "
                                      "entity instead."
                                 if level == 0 else "", kind)),
            })
            continue
        # A dead device stops reporting its own battery, and the last
        # value it sent is whatever it was — often a healthy number. Only
        # `last_reported` (HA 2024.4+) says whether the sensor is still
        # talking; `last_updated` does not move on an unchanged value.
        reported = st.get("last_reported")
        silent = age_days(reported, now) if reported else None
        if silent is not None and silent >= BATTERY_SILENT_DAYS \
                and st.get("state") not in ("unavailable", "unknown") \
                and not (dev and dev["id"] in quiet):
            # A remote pressed this morning works, however long ago it last
            # sent its battery level: many send that on their own slow turn.
            heard = network.last_heard(house, eid)
            if heard and age_days(heard, now) < BATTERY_SILENT_DAYS:
                _battery_trail(house, eid, "explained",
                               "its battery reading is old, and the device "
                               f"itself was heard {when(heard)}")
                continue
            out.append({
                "text": silent_text(who),
                "detail": f"Last heard {when(reported)}; "
                          f"it still shows {st.get('state')}%, which is the "
                          "last thing it said, not what it is now."
                          + house.placed(eid, who),
                "fix": "Replace its battery, or wake it with its button; a "
                       "dead battery is the usual reason a device goes "
                       f"quiet.{_type_said(kind)}",
                "severity": "warning",
                "fixable": False,
                "entity_id": eid,
                **_battery_todo(who, "Or wake it with its button: a dead "
                                     "battery is the usual reason a device "
                                     "goes quiet.", kind),
                "_heard": parse_ts(reported),
            })
    out.extend(_flag_rows(house, flagged, dead_devices))
    return out


def _drives_said(names: list[str]) -> str:
    """' It starts "Hall lights", which stops when the battery runs out.'"""
    quoted = [f"\u201c{n}\u201d" for n in names[:2]]
    said = " and ".join(quoted)
    if len(names) > 2:
        said = ", ".join(quoted) + f" and {len(names) - 2} more"
    verb = "stops" if len(names) == 1 else "stop"
    return (f" It starts {said}, which {verb} working when the battery "
            "runs out.")


def _is_low_battery_flag(eid: str, st: dict) -> bool:
    """A low-battery flag: a binary sensor of class battery, on meaning low.

    Some integrations report a battery only this way (a smoke alarm, a lock,
    a Z-Wave node's notification), so a check reading percentages alone
    never saw them run down.
    """
    attrs = st.get("attributes") or {}
    return domain_of(eid) == "binary_sensor" \
        and attrs.get("device_class") == "battery"


def _flag_rows(house: House, flagged: list, dead_devices: set) -> list[dict]:
    """`dev.battery_low`'s rows for a low-battery flag that is on, where the
    device has no percentage of its own (that one already speaks)."""
    out = []
    for eid, st in flagged:
        if st.get("state") != "on":
            continue
        dev = house.device_of(eid)
        if dev and dev["id"] in dead_devices:
            continue
        if any(_is_battery(house.states.get(o) or {})
               for o in house.siblings(eid)):
            continue
        if rechargeable(house, eid):
            continue
        if not house.should_report(eid, "dev.battery_low"):
            continue
        who = house.device_name(dev) if dev else house.name(eid)
        kind = battery_type(house, dev["id"]) if dev else ""
        out.append({
            "text": f"{who} battery is low",
            "detail": f"It has reported a low battery since "
                      f"{when(st.get('last_changed'))}."
                      + house.placed(eid, who),
            "fix": f"Replace the battery.{_type_said(kind)}",
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
            **_battery_todo(who, kind=kind),
        })
    return out
