"""What a report about something that went away says to the household.

`dev.unavailable`'s `text` and `detail` are a row's key and what it is
compared by, so they keep their words; these are what is shown over them
(`headline`, `shown_detail`) and the one step. Each says the device's name
once, what cannot be seen or done until it is back, and a step that belongs to
that kind of thing. What it is comes from its registry rows and never from its
name. Its model and maker, often a code, go under Details.
"""
from __future__ import annotations

from ._gone import lead
from ._util import House, _names_room, domain_of, join_names

# A room somebody never chose.
_NO_ROOM = frozenset({"unassigned", "unknown", "none", "default", "other",
                      "misc", "no room", "no area", "not assigned", "new room",
                      "new area", "placeholder", "temp", "test"})
_READINGS = ("sensor", "binary_sensor")

# What it is for, by the domain that says so, most telling first:
# (what stops, the step).
_POWER = "Check that it has power and is on your network."
_KINDS = {
    "lawn_mower": ("you cannot start it or see what it is doing from Home "
                   "Assistant", "Check that it is on its base with power, and "
                   "online in its own app."),
    "vacuum": ("you cannot start it or see what it is doing from Home "
               "Assistant", "Check that it is on its dock with power, and "
               "online in its own app."),
    "lock": ("you cannot lock or unlock it from Home Assistant, or see "
             "whether it is locked", "Check its batteries."),
    "alarm_control_panel": ("you cannot arm it or see its state from Home "
                            "Assistant", _POWER),
    "camera": ("you cannot see its picture in Home Assistant", _POWER),
    "climate": ("you cannot see or change its temperature from Home "
                "Assistant", "Check its display. If it is blank, it has no "
                "power."),
    "water_heater": ("you cannot see or change its temperature from Home "
                     "Assistant", _POWER),
    "cover": ("you cannot open or close it from Home Assistant",
              "Check that it has power."),
    "valve": ("you cannot open or close it from Home Assistant",
              "Check that it has power."),
    "media_player": ("you cannot play anything on it or control it from Home "
                     "Assistant", "Switch it on, or check that it is plugged "
                     "in and on your network."),
    "fan": ("you cannot switch it from Home Assistant",
            "Check that it is switched on at the wall."),
    "light": ("you cannot switch it from Home Assistant", "Check that the wall "
              "switch or socket it is on is switched on."),
    "humidifier": ("you cannot switch it from Home Assistant",
                   "Check that it is plugged in."),
    "switch": ("you cannot switch it from Home Assistant",
               "Check that it is plugged in and has power."),
}
_CAST = ("you cannot play anything on it from Home Assistant",
         "Look for it in the Google Home app. If you deleted or renamed it "
         "there, nothing is needed; if it is there, check that its speakers "
         "are plugged in.")
_REMOTE = ("its buttons do nothing in Home Assistant",
           "Press it once. If that does not bring it back, change its "
           "battery.")
_CELL = "Change its battery."
_SAFETY = {"smoke": "smoke", "carbon_monoxide": "carbon monoxide",
           "gas": "gas", "moisture": "a leak"}
_SENSES = {
    "motion": "movement there is not noticed",
    "occupancy": "nobody there is noticed",
    "presence": "nobody there is noticed",
    "door": "you cannot see whether it is open",
    "window": "you cannot see whether it is open",
    "garage_door": "you cannot see whether it is open",
    "opening": "you cannot see whether it is open",
}


def _primary(house: House, eid: str) -> bool:
    return not (house.registry.get(eid) or {}).get("entity_category")


def _kind(house: House, dev_id: str) -> tuple[str, str, str]:
    """``(kind, what stops, the step)`` for a device, off its registry rows."""
    rows = [e for e in house.on_device(dev_id) if house.enabled(e)]
    main = [e for e in rows if _primary(house, e)]
    domains = {domain_of(e) for e in main}
    classes = {e: house._class_of(e) for e in rows}  # noqa: SLF001
    cell = "battery" in classes.values()
    # What keeps the home safe first, whatever else the device can do.
    unsafe = {classes[e] for e in main if domain_of(e) == "binary_sensor"}
    unsafe = [word for cls, word in _SAFETY.items() if cls in unsafe]
    if unsafe and not domains & {"vacuum", "lawn_mower"}:
        return ("sensor", f"{' or '.join(unsafe)} there would not be "
                "reported", _CELL if cell else _POWER)
    if any(domain_of(e) == "media_player" and (house.registry.get(e) or {})
           .get("platform") == "cast" for e in main):
        return ("cast", *_CAST)
    for domain, (stops, step) in _KINDS.items():
        if domain in domains:
            return domain, stops, step
    reads = [e for e in main if domain_of(e) in _READINGS
             and classes[e] not in ("battery", "signal_strength")]
    if "event" in domains or cell and not reads:
        return ("remote", *_REMOTE)
    step = _CELL if cell else _POWER
    for eid in reads:
        if domain_of(eid) == "binary_sensor" and classes[eid] in _SENSES:
            return "sensor", _SENSES[classes[eid]], step
    if reads:
        named = sorted({classes[e].replace("_", " ") for e in reads
                        if classes[e]})
        return ("sensor", "you cannot see its "
                + (join_names(named, 3) if named else "readings"), step)
    return "device", "nothing it does reaches Home Assistant", step


def _room(house: House, eid: str, kind: str, *names: str) -> str:
    """Where to look for it: not for what moves about or is no one thing, not
    a room nobody chose, and not one its name says already."""
    area = " ".join(house.area_of(eid).split())
    if (not area or area.casefold() in _NO_ROOM
            or kind in ("vacuum", "lawn_mower", "cast")
            or any(_names_room(n, area) for n in names)):
        return ""
    return f" Its room in Home Assistant is {area}."


def _when(house: House, eid: str, now: float) -> str:
    said = lead(house, eid, now)
    return said[:1].lower() + said[1:]


def part(house: House, eid: str) -> str:
    """What one reading or button is called without its device's name."""
    dev = house.device_of(eid)
    name, device = house.shown_name(eid), house.device_name(dev) if dev else ""
    if device and name.casefold().startswith(device.casefold() + " "):
        name = name[len(device) + 1:].strip()
    elif name.casefold() == device.casefold():
        return ""
    # "Cleaning Time" reads "cleaning time"; "VOC", "PM2.5" keep theirs.
    return " ".join(w.lower() if w[1:].islower() else w for w in name.split())


def _details(house: House, dev: dict, more: str = "") -> dict:
    said = house.device_said(dev)
    rows = [said] if said and "unknown" not in said.casefold() else []
    rows += [more] if more else []
    return {"technical": rows} if rows else {}


def _lost(house: House, eids: list[str]) -> str:
    """What cannot be seen or done while these parts of a device are silent,
    by their domain and class, never by their names: a list of names reads as
    that many faults."""
    lost: dict[str, None] = {}
    reads: dict[str, None] = {}
    warns: dict[str, None] = {}
    for eid in sorted(eids, key=lambda e: domain_of(e) in _READINGS):
        domain, cls = domain_of(eid), house._class_of(eid)  # noqa: SLF001
        if domain in _KINDS:
            lost[_KINDS[domain][0]] = None
        elif domain == "binary_sensor" and cls in _SAFETY:
            warns[f"{_SAFETY[cls]} there"] = None
        elif domain == "binary_sensor" and cls == "problem":
            warns["a problem it finds"] = None
        elif domain == "binary_sensor" and cls in _SENSES:
            lost[_SENSES[cls]] = None
        elif domain in _READINGS:
            reads["" if not cls or cls in ("timestamp", "duration", "enum")
                  else cls.replace("_", " ")] = None
        else:
            lost["part of what it does cannot be used from Home "
                 "Assistant"] = None
    if warns:
        lost[f"{join_names(list(warns), 3)} would not be reported"] = None
    if reads and not lost:
        named = [r for r in reads if r]
        more = " or some of its other readings" if "" in reads else ""
        lost["you cannot see " + (f"its {join_names(named, 3)}{more}" if named
                                  else "one of its readings" if len(eids) == 1
                                  else "some of its readings")] = None
    said = list(lost)[:3]
    return said[0] if len(said) == 1 else (
        ", ".join(said[:-1]) + f", and {said[-1]}")


def whole(house: House, dev: dict, first: str, behind: list[str], also: int,
          restarted: bool, now: float) -> dict:
    """A device that does not answer at all."""
    name = house.device_name(dev)
    kind, stops, step = _kind(house, dev["id"])
    if restarted and step not in (_CELL, _REMOTE[1]) and kind != "cast":
        step = ("Reload it in Settings > Devices & services: it stopped right "
                "after Home Assistant restarted.")
    detail = (f"It has not answered {_when(house, first, now)}, so {stops}."
              + _room(house, first, kind, name))
    if behind:
        detail += (f" {house.dependents_said(behind)} "
                   f"{'reports' if len(behind) == 1 else 'report'} through "
                   f"it, so {'that has' if len(behind) == 1 else 'they have'} "
                   "stopped too.")
        step += " What reports through it comes back with it."
    elif also > 1 and kind == "device":
        detail += f" {house.dependents_said(house.on_device(dev['id']))} went with it."
    return {"headline": f"{name} is not answering", "shown_detail": detail,
            "fix": step, **_details(house, dev)}


def some(house: House, dev: dict, eids: list[str], now: float) -> dict:
    """Parts that stopped on a device that still answers."""
    name = house.device_name(dev)
    kind = _kind(house, dev["id"])[0]
    parts = [p for p in dict.fromkeys(part(house, e) for e in eids) if p]
    readings = all(domain_of(e) in _READINGS for e in eids)
    one = len(eids) == 1
    if one and parts:
        headline = (f"{name} no longer reports {parts[0]}" if readings
                    else f"{parts[0][:1].upper() + parts[0][1:]} does not work "
                         f"on {name}")
    elif one:
        headline = f"{name} answers only in part"
    else:
        headline = (f"{name} no longer reports {len(eids)} of its readings"
                    if readings else f"{len(eids)} parts of {name} do not work")
    detail = (f"{lead(house, eids[0], now)}, {_lost(house, eids)}. The rest of it "
              + ("still answers, so it can clean as before."
                 if kind == "vacuum" else "still answers."))
    kept = any(house._never_covered(e, "dev.unavailable")  # noqa: SLF001
               for e in eids)
    back = ("Restart the vacuum" if kind == "vacuum" else
            "Reload it in Settings > Devices & services")
    fix = (f"{back} to get {'it' if one else 'them'} back."
           if kept else
           ("Nothing is needed for it to clean. " if kind == "vacuum" else
            f"Nothing is needed if you do not use {'it' if one else 'them'}. ")
           + f"{back} to get {'it' if one else 'them'} back.")
    return {"headline": headline, "shown_detail": detail, "fix": fix,
            **_details(house, dev, "Not reporting: " + join_names(parts, 6)
                       if parts and len(eids) > 1 else "")}


def alone(house: House, eid: str, now: float, fix: str = "") -> dict:
    """One thing on no device: a helper, a group, a line in a file."""
    name = house.label(eid)
    reading = domain_of(eid) in _READINGS
    detail = (f"It has had no value {_when(house, eid, now)}." if reading else
              f"It has not answered {_when(house, eid, now)}, so it cannot be "
              "used from Home Assistant.")
    return {"headline": (f"{name} has no value" if reading else
                         f"{name} is not answering"),
            "shown_detail": detail + _room(house, eid, "", name),
            "fix": fix or ("Reload what provides it in Settings > Devices & "
                           "services, or remove it if you no longer use it.")}


__all__ = ["alone", "part", "some", "whole"]
