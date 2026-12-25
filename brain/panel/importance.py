"""What a finding costs the household, as one word from a fixed set (#1691).

Needs you used to be read in the order a rule's severity and how soon to
act put it, so a stopped game server sat above an automation that checks
the front door, and only a look's speculative sentence ("which matters for
security") said which mattered. A finding now carries a consequence class,
decided from structure and never from its words:

* ``security`` — who can get in: a `sec.*` check, the tripwire, a lock, an
  alarm panel, a camera, a door, window or garage door (by device class),
  or a garage/door/gate cover;
* ``safety`` — harm to people, food or the building: the safety lane, a
  safety or freeze check, smoke, gas, CO, a leak or moisture sensor, a
  valve, a water heater, a freezer or fridge probe (`corrections`' floor);
  a gas meter or a soil probe is not one (`reads_an_amount`);
* ``feature`` — something somebody uses stops working (the default);
* ``cosmetic`` — nothing stops working: a dead dashboard card, a device's
  name or room, an unused helper (the check families that are about how
  the house is labelled, never what it does).

The subjects read are the row's entity, every item it names, every entity
in its evidence, and `touches`: what an automation's row says the
automation watches and acts on, so a door-check automation's failure is a
security finding. Pure: the server hands in what each entity is.
"""
from __future__ import annotations

from typing import Callable

CLASSES = ("security", "safety", "feature", "cosmetic")
WORDS = {"security": "Security", "safety": "Safety", "feature": "Feature",
         "cosmetic": "Cosmetic"}
RANK = {c: i for i, c in enumerate(CLASSES)}

SECURITY_SOURCES = frozenset({"security"})
SECURITY_PREFIXES = ("check:sec.",)
SAFETY_SOURCES = frozenset({"safety"})
SAFETY_PREFIXES = ("check:safety.", "check:climate.freeze")
# The check families whose subject is how a dashboard, a name or a label
# looks: nothing in the house stops when one is wrong.
COSMETIC_PREFIXES = ("check:org.", "check:reg.hardware_name",
                     "check:reg.no_area", "check:reg.unused_helper")

SECURITY_DOMAINS = frozenset({"lock", "alarm_control_panel", "camera"})
SECURITY_CLASSES = frozenset({"door", "window", "garage_door", "opening",
                              "lock", "tamper", "garage", "gate"})
SAFETY_DOMAINS = frozenset({"valve", "water_heater", "siren"})
SAFETY_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide", "co",
                            "moisture", "safety", "heat", "cold"})
# The same kinds as words, for a card that names no entity or only a switch.
HARM_WORDS = SECURITY_DOMAINS | SECURITY_CLASSES | SAFETY_DOMAINS | SAFETY_CLASSES


def _subjects(row: dict) -> list[str]:
    out = [str(row.get("entity_id") or "")]
    out += [str(i) for i in (row.get("items") or []) if isinstance(i, str)]
    out += [str(i) for i in (row.get("touches") or []) if isinstance(i, str)]
    for ev in row.get("evidence") or []:
        if isinstance(ev, dict):
            out.append(str(ev.get("entity") or ""))
    return [e for e in dict.fromkeys(out) if "." in e and " " not in e]


def reads_an_amount(entity_id: str, device_class: str = "") -> bool:
    """Gas used, or how wet a plant's soil is: Home Assistant's gas and
    moisture classes on a `sensor`. The detectors of those classes, which
    are about harm, are binary sensors, and a `sensor` named for a leak or a
    flood is read as one."""
    eid = str(entity_id or "").lower()
    return (eid.startswith("sensor.")
            and str(device_class or "").lower() in ("gas", "moisture")
            and "leak" not in eid and "flood" not in eid)


def class_of(row: dict, device_class: Callable[[str], str] | None = None,
             food: Callable[[str], bool] | None = None) -> str:
    """One of `CLASSES` for ``row``. ``device_class(eid)`` is the
    registry's word for what an entity is; ``food(eid)`` says a freezer or
    fridge probe (`corrections.record_floor`'s reading)."""
    row = row if isinstance(row, dict) else {}
    src = str(row.get("source") or "")
    if src in SECURITY_SOURCES or src.startswith(SECURITY_PREFIXES):
        return "security"
    if src in SAFETY_SOURCES or src.startswith(SAFETY_PREFIXES):
        return "safety"
    # A dead card or a missing room is about a label whatever it names: a
    # lock's card that no longer exists stops no lock.
    if src.startswith(COSMETIC_PREFIXES):
        return "cosmetic"
    subjects = _subjects(row)
    kinds = {e: (device_class(e) if device_class else "") or "" for e in subjects}
    if any(e.split(".", 1)[0] in SECURITY_DOMAINS or kinds[e] in SECURITY_CLASSES
           for e in subjects):
        return "security"
    if any(e.split(".", 1)[0] in SAFETY_DOMAINS or kinds[e] in SAFETY_CLASSES
           or (food is not None and food(e)) for e in subjects
           if not reads_an_amount(e, kinds[e])):
        return "safety"
    return "feature"


def rank(cls: str) -> int:
    return RANK.get(str(cls or ""), RANK["feature"])
