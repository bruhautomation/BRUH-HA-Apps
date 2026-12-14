"""What part of the house a finding is about, in one fixed vocabulary (#1856).

A finding's producer is a routine ("Overnight health check", a check's
catalog title, "brAIn, watching the house"), and the same household saw two
Zigbee findings under two producers and a fridge under a third, so the
producer said nothing about where to look. The label over a card's title is
one of `LABELS` instead, read from STRUCTURE and never from the row's words:

1. the producer, where the producer IS the subject (a check's id, by its
   exact id first and then its family; the safety lane; brAIn's own rows);
2. otherwise what the row's entities are (the registry's device class,
   then the domain), the row's own entity first;
3. otherwise the producer's fallback, and `DEFAULT` last.

A check family whose subject is whatever entity it names (a reading outside
its usual band, a forecast) is listed in `BY_SUBJECT`: the entity decides,
and the family's own label is the floor. Every id in `checks.CHECKS` maps to
a label other than `DEFAULT` (`python3 house_topics.py` prints the table and
fails on one that does not).

The field is `house_part` on a case and a feed row. A guess already carries
`topic` (the card it came out of), which is a different thing.

Pure: the server hands in what each entity is.
"""
from __future__ import annotations

from typing import Callable

SAFETY = "Safety"
DOORS = "Doors and locks"
CLIMATE = "Climate"
WATER = "Water"
LIGHTS = "Lights"
APPLIANCES = "Appliances"
ENERGY = "Energy"
DEVICES = "Devices"
NETWORK = "Network"
AUTOMATIONS = "Automations"
DASHBOARD = "Dashboard"
PEOPLE = "Phones and people"
HOME_ASSISTANT = "Home Assistant"
BRAIN = "brAIn itself"
DEFAULT = "Around the house"

LABELS = (SAFETY, DOORS, CLIMATE, WATER, LIGHTS, APPLIANCES, ENERGY, DEVICES,
          NETWORK, AUTOMATIONS, DASHBOARD, PEOPLE, HOME_ASSISTANT, BRAIN,
          DEFAULT)

# A check by its exact id: the ones whose family says something else.
CHECK_IDS = {
    "base.heater_idle": CLIMATE,
    "dev.door_disagree": DOORS,
    "evening.left_open": DOORS,
    "sec.lock_cloud_voice": DOORS,
    "sec.brain_posture": BRAIN,
    "sec.addon_unprotected": HOME_ASSISTANT,
    "sec.login_bans": HOME_ASSISTANT,
    "reg.unused_helper": HOME_ASSISTANT,
    "climate.freeze": SAFETY,
    "budget.skipped": BRAIN,
}

# A check by its family (the id up to the first dot).
CHECK_FAMILIES = {
    "addon": HOME_ASSISTANT,
    "auto": AUTOMATIONS,
    "base": DEVICES,
    "budget": DEVICES,
    "chore": APPLIANCES,
    "climate": CLIMATE,
    "dev": DEVICES,
    "energy": ENERGY,
    "evening": DOORS,
    "forecast": DEVICES,
    "hacs": HOME_ASSISTANT,
    "integ": HOME_ASSISTANT,
    "net": NETWORK,
    "org": DASHBOARD,
    "people": PEOPLE,
    "reg": DEVICES,
    "repairs": HOME_ASSISTANT,
    "safety": SAFETY,
    "sec": DOORS,
    "sys": HOME_ASSISTANT,
}

# Families whose rows are about whatever entity they name: the entity's
# own label wins, and the family's is the floor.
BY_SUBJECT = frozenset({"base", "budget", "dev", "forecast"})

# Producers that are not a check, by source. A producer that files about
# anything (the Resident, a follow-up, a card) is not here: its entity
# decides, and `DEFAULT` is the floor.
SOURCES = {
    "safety": SAFETY,
    "security": BRAIN,           # the tripwire: something touched brAIn's bait
    "self_care": BRAIN,
    "doctor": BRAIN,
    "devloop_verify": BRAIN,
    "mute_offer": BRAIN,
    "notify_policy": PEOPLE,
    "notify_failing": PEOPLE,    # alerts not reaching the phone
    "presence": PEOPLE,
    "morph": DASHBOARD,
    "scene": LIGHTS,
    "condition": AUTOMATIONS,
    "timed": AUTOMATIONS,
    "bruh_minecraft": APPLIANCES,
    "minecraft_approval": APPLIANCES,
    "gardenrx": DEFAULT,
}

# Producers that file about whatever they found, with a floor when no
# entity says: the overnight health check is about the house's devices
# and Home Assistant, never about brAIn.
SOURCE_FLOORS = {"sre": HOME_ASSISTANT}

# The registry's device class, then the domain.
CLASSES = {
    "smoke": SAFETY, "gas": SAFETY, "carbon_monoxide": SAFETY, "co": SAFETY,
    "safety": SAFETY, "heat": SAFETY, "cold": SAFETY,
    "door": DOORS, "garage_door": DOORS, "window": DOORS, "opening": DOORS,
    "lock": DOORS, "tamper": DOORS, "garage": DOORS, "gate": DOORS,
    "moisture": WATER, "water": WATER, "volume_flow_rate": WATER,
    "temperature": CLIMATE, "humidity": CLIMATE, "pressure": CLIMATE,
    "carbon_dioxide": CLIMATE, "pm25": CLIMATE, "pm10": CLIMATE,
    "volatile_organic_compounds": CLIMATE, "aqi": CLIMATE,
    "power": ENERGY, "energy": ENERGY, "current": ENERGY, "voltage": ENERGY,
    "power_factor": ENERGY, "apparent_power": ENERGY,
    "reactive_power": ENERGY, "monetary": ENERGY,
    "battery": DEVICES, "connectivity": NETWORK, "signal_strength": NETWORK,
    "data_rate": NETWORK, "data_size": NETWORK,
    "presence": PEOPLE, "occupancy": PEOPLE, "motion": PEOPLE,
    "update": HOME_ASSISTANT,
}
DOMAINS = {
    "lock": DOORS, "alarm_control_panel": DOORS, "camera": DOORS,
    "valve": WATER, "water_heater": WATER, "siren": SAFETY,
    "climate": CLIMATE, "fan": CLIMATE, "humidifier": CLIMATE,
    "weather": CLIMATE,
    "light": LIGHTS,
    "vacuum": APPLIANCES, "lawn_mower": APPLIANCES, "media_player": APPLIANCES,
    "remote": APPLIANCES,
    "person": PEOPLE, "device_tracker": PEOPLE, "notify": PEOPLE,
    "automation": AUTOMATIONS, "script": AUTOMATIONS, "scene": AUTOMATIONS,
    "update": HOME_ASSISTANT, "zone": PEOPLE,
}


def _check_id(source: str) -> str:
    return source[len("check:"):] if source.startswith("check:") else ""


def _subjects(row: dict) -> list[str]:
    out = [str(row.get("entity_id") or "")]
    out += [str(i) for i in (row.get("items") or []) if isinstance(i, str)]
    for ev in row.get("evidence") or []:
        if isinstance(ev, dict):
            out.append(str(ev.get("entity") or "").rsplit(".value", 1)[0])
    return [e for e in dict.fromkeys(out) if "." in e and " " not in e]


def of_entity(entity_id: str, device_class: str = "",
              food: bool = False) -> str:
    """The label one entity reads under, or "" when nothing says."""
    if food:
        return APPLIANCES
    klass = str(device_class or "").strip().lower()
    if klass in CLASSES:
        return CLASSES[klass]
    return DOMAINS.get(str(entity_id or "").split(".", 1)[0], "")


def of_check(check_id: str) -> str:
    """A catalog check's own label (exact id, then family), or ""."""
    cid = str(check_id or "")
    return CHECK_IDS.get(cid) or CHECK_FAMILIES.get(cid.split(".", 1)[0], "")


def label_of(row: dict, device_class: Callable[[str], str] | None = None,
             food: Callable[[str], bool] | None = None) -> str:
    """One of `LABELS` for ``row`` (a finding, a case or a feed row)."""
    row = row if isinstance(row, dict) else {}
    src = str(row.get("source") or "")
    cid = _check_id(src)
    floor = ""
    if cid:
        own = of_check(cid)
        if own and (cid in CHECK_IDS
                    or cid.split(".", 1)[0] not in BY_SUBJECT):
            return own
        floor = own
    elif src in SOURCES and SOURCES[src] != DEFAULT:
        return SOURCES[src]
    else:
        floor = SOURCE_FLOORS.get(src, "")
    for eid in _subjects(row):
        try:
            klass = device_class(eid) if device_class else ""
            is_food = bool(food(eid)) if food else False
        except Exception:  # noqa: BLE001 — a label, never the list
            klass, is_food = "", False
        found = of_entity(eid, klass, is_food)
        if found:
            return found
    return floor or DEFAULT


def _self_check() -> int:
    """Every catalog check id and the label it reads under; 1 on a default."""
    import sys  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import checks  # noqa: PLC0415

    ids = sorted(c["id"] if isinstance(c, dict) else str(c)
                 for c in checks.CHECKS)
    bad = 0
    for cid in ids:
        label = label_of({"source": f"check:{cid}"})
        if label == DEFAULT or label not in LABELS:
            bad += 1
            print(f"UNPLACED  {cid}")
        else:
            print(f"{label:<18} {cid}")
    print(f"{len(ids)} checks, {bad} unplaced")
    return 1 if bad else 0


__all__ = ["DEFAULT", "LABELS", "label_of", "of_check", "of_entity"]


if __name__ == "__main__":
    raise SystemExit(_self_check())
