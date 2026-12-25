"""Registry housekeeping checks.

Nothing here is broken in the sense an automation is broken. These are the
things that make a house *hard to work with*: entities still wearing the
serial number their integration gave them, devices in no room, helpers
nobody wired up, devices left behind by an integration that was
reconfigured. Every one of them is invisible until you go looking, and
every one of them costs somebody five minutes in a picker, every time.

They are `info` severity for that reason, and each one has a floor that
keeps it quiet on a house where the answer is "I have not got to that yet":
a fresh install has no areas and nothing is wrong with it, a helper made
this morning has not been wired up yet and nothing is wrong with that
either. A check that fires on a healthy house is the one people learn to
ignore first, and these are the checks most at risk of it.
"""
from __future__ import annotations

import json
import os
import re

from ._util import (House, age_days, clock, counted_names, domain_of,
                    evidence_for, join_names, parse_ts, when, without_mac)
from .devices import SELF_PLATFORMS

# A house is "using areas" past this many. Below it, "not in an area" is
# how the house is set up, not a finding.
MIN_AREAS = 3
# A helper younger than this is still being wired up.
HELPER_GRACE_DAYS = 30
# Domains that are a helper somebody created, not a device.
HELPER_DOMAINS = frozenset({
    "input_boolean", "input_number", "input_select", "input_text",
    "input_datetime", "input_button", "counter", "timer", "schedule",
})
# Entities that live in the settings pages rather than in a picker. Their
# names come from the integration by design.
BACKGROUND_CATEGORIES = frozenset({"diagnostic", "config"})

# Hardware ids, in the three shapes they reach a name in: an IEEE/MAC
# address, a UUID, and a bare hex run. The hex run has to carry both a
# digit and an a-f letter, or "Bedroom 123456789012" and "deadbeefface"
# both read as hardware and neither is.
_MAC_RE = re.compile(r"(?<![0-9a-zA-Z])(?:[0-9a-fA-F]{2}[:_-]){5}[0-9a-fA-F]{2}"
                     r"(?![0-9a-zA-Z])")
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                      r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEX_RE = re.compile(r"(?<![0-9a-zA-Z])(?:0x)?([0-9a-fA-F]{12,})(?![0-9a-zA-Z])")


def hardware_token(text: str) -> str:
    """The hardware id inside a name, or ''.

    Order matters only for the message: a MAC is reported as a MAC even
    though the hex rule would also match most of one.
    """
    if not text:
        return ""
    match = _MAC_RE.search(text) or _UUID_RE.search(text)
    if match:
        return match.group(0)
    match = _HEX_RE.search(text)
    if match:
        run = match.group(1).lower()
        if any(c.isdigit() for c in run) and any(c in "abcdef" for c in run):
            return match.group(0)
    return ""


def _in_a_picker(house: House, eid: str) -> bool:
    """Enabled, not hidden, and not a diagnostic or config entity."""
    if not house.enabled(eid):
        return False
    reg = house.registry.get(eid) or {}
    if reg.get("hidden_by"):
        return False
    return str(reg.get("entity_category") or "") not in BACKGROUND_CATEGORIES


# ---------------------------------------------------------------------------
# reg.hardware_name — still called by its serial number
# ---------------------------------------------------------------------------

def hardware_name(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    asked = _asked(snap, now)
    hits: list[tuple[str, str, str]] = []  # (entity_id, name, token)
    for eid in house.states:
        if not _in_a_picker(house, eid):
            continue
        if str((house.device_of(eid) or {}).get("id")) in asked:
            continue
        name = house.name(eid)
        token = hardware_token(name)
        if token and house.should_report(eid, "reg.hardware_name"):
            hits.append((eid, name, token))
    if not hits:
        return []
    hits.sort()
    shown = [house.label(eid) for eid, _name, _ in hits[:6]]
    return [{
        "text": "Some entities are still named after their hardware id",
        "detail": f"{len(hits)} of them, including "
                  + join_names(shown, limit=6)
                  + ". A name like that is unfindable in a picker and "
                    "unsayable to Assist.",
        "fix": "Press Go ahead and brAIn suggests a name for each, in the "
               "style the rest of the house uses, as one card to review — "
               "or rename them in Settings > Devices & services > Entities.",
        "severity": "info",
        "fixable": True,
        "entity_id": hits[0][0],
        "evidence": evidence_for([h[0] for h in hits], "named after hardware"),
        "items": [h[0] for h in hits],
    }]


# ---------------------------------------------------------------------------
# reg.new_device — one just added, not yet named or in a room
# ---------------------------------------------------------------------------
#
# The two rows about the whole house (`hardware_name`, `no_area`) stand for
# months, and a sensor paired this afternoon disappears into them. The day it
# is added is when somebody still knows where they put it, so it is asked
# about once, on its own (`NEW_TOLD_FILE`), and is then left out of those two
# rows whatever was answered. Several added at once are a hub and what came
# with it, or a new install: no card each.
# A day, and an hour for a house that is checked once a day.
NEW_DEVICE_S = 25 * 3600
NEW_TOGETHER_S = 3600
NEW_TOGETHER_MAX = 3
# A phone or a tablet goes where its owner goes.
CARRIED_PLATFORMS = frozenset({"mobile_app"})
NEW_TOLD_FILE = os.environ.get("BRAIN_NEW_DEVICES_FILE",
                               "/data/new-devices.json")


def new_devices_told(path: str | None = None) -> dict:
    """``{device id: {"text", "entity_id"}}`` for every new device that has
    had its card, or {}. Never raises."""
    try:
        with open(path or NEW_TOLD_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, dict)
            } if isinstance(raw, dict) else {}


def note_new_devices(rows, path: str | None = None) -> None:
    """Keep which devices a pass's filed rows asked about (their transient
    `_new_device`). Never raises."""
    said = {str(r["_new_device"]): {"text": r["text"],
                                    "entity_id": r["entity_id"]}
            for r in rows or () if isinstance(r, dict) and r.get("_new_device")}
    path = path or NEW_TOLD_FILE
    if not said or not os.path.isdir(os.path.dirname(path) or "."):
        return
    try:
        import atomic_write  # noqa: PLC0415 — panel-local
        atomic_write.write_text(path, json.dumps(
            {**new_devices_told(path), **said}))
    except Exception:  # noqa: BLE001 — a lost note repeats one question
        pass


def _asked(snap: dict, now: float) -> set[str]:
    """The devices that have had, or get in this pass, a card of their own."""
    return set(snap.get("new_devices_told") or ()) | {
        r["_new_device"] for r in new_device({**snap, "_trail": []}, now)}


def _added_alone(house: House, entry_domains: dict, now: float) -> dict:
    """``{device id: when}`` for the devices added in the last day, without
    those that came several at once."""
    added = sorted(
        (at, dev_id) for dev_id, dev in house.devices.items()
        if (at := parse_ts(dev.get("created_at"))) is not None
        and now - at <= NEW_DEVICE_S + NEW_TOGETHER_S
        and not _can_have_no_room(dev, entry_domains))
    groups: list[list[tuple[float, str]]] = []
    for row in added:
        if groups and row[0] - groups[-1][-1][0] <= NEW_TOGETHER_S:
            groups[-1].append(row)
        else:
            groups.append([row])
    return {dev_id: at for group in groups if len(group) <= NEW_TOGETHER_MAX
            for at, dev_id in group if now - at <= NEW_DEVICE_S}


def new_device(snap: dict, now: float) -> list[dict]:
    """One row for each device added in the last day that has no room, or
    still goes by its hardware id."""
    house = House(snap)
    told = snap.get("new_devices_told") or {}
    cards = (snap.get("cards") or {}).get("check:reg.new_device") or {}
    entry_domains = _entry_domains(snap)
    alone = _added_alone(house, entry_domains, now)
    members: dict[str, list[str]] = {}
    for eid in sorted(house.states):
        dev = house.device_of(eid)
        if dev and _in_a_picker(house, eid):
            members.setdefault(str(dev.get("id")), []).append(eid)
    texts = {str(t.get("text")) for t in told.values()}
    out = []
    for dev_id, eids in members.items():
        dev = house.devices.get(dev_id) or {}
        before = told.get(dev_id)
        # Asked about already: only the card still on the list goes on.
        if before and cards.get(before.get("entity_id")) != before.get("text"):
            continue
        if not before and dev_id not in alone or dev.get("disabled_by"):
            continue
        if _integrations_of(dev, entry_domains) & CARRIED_PLATFORMS:
            continue
        no_room = (len(house.areas) >= MIN_AREAS and not dev.get("area_id")
                   and not any((house.registry.get(e) or {}).get("area_id")
                               for e in eids))
        name = house.device_name(dev)
        by_id = bool(hardware_token(name) or any(
            hardware_token(house.name(e)) for e in eids))
        anchor = before["entity_id"] if before else eids[0]
        if not (no_room or by_id) or not house.should_report(
                anchor, "reg.new_device"):
            continue
        at = dev.get("created_at")
        text = before["text"] if before else (
            f"{name} was added on {when(at)} and is not set up yet")
        if not before and text in texts:
            # Two of the same thing on one day are two devices.
            text = (f"{name} was added on {when(at)} at {clock(at)} and is "
                    "not set up yet")
        texts.add(text)
        missing = ([("It is in no room, so \"turn off the kitchen\" and a "
                     "room's card cannot reach it.")] if no_room else []) + (
            ["It still goes by its hardware id, which is hard to find in a "
             "list and impossible to say to Assist."] if by_id else [])
        want = "a name and a room" if no_room else "a name"
        out.append({
            "text": text,
            "detail": " ".join(missing),
            "fix": f"Press Go ahead and brAIn suggests {want} for it, as one "
                   "card to review. Nothing changes until you apply it, and "
                   "it can be undone.",
            "severity": "info",
            "fixable": True,
            "entity_id": anchor,
            "evidence": evidence_for(eids[:4], "added in the last day"),
            "_new_device": dev_id,
        })
    return out


# ---------------------------------------------------------------------------
# reg.no_area — a device in no room
# ---------------------------------------------------------------------------

def _can_have_no_room(dev: dict, entry_domains: dict[str, str]) -> bool:
    """A device that is not a thing in a room, so "no area" is what it is.

    A service device (`entry_type: service` — a Backup manager, the Sun,
    an online service) is how Home Assistant groups a service's entities,
    and the editor offers no area for it. brAIn's own devices — its
    conversation agents and its system device — are the add-on, which is
    not in the lounge. Counting either told somebody to put software in a
    room, and the row was anchored on brAIn's own conversation entity.
    """
    if str(dev.get("entry_type") or "") == "service":
        return True
    return bool(_integrations_of(dev, entry_domains) & SELF_PLATFORMS)


def no_area(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    if len(house.areas) < MIN_AREAS:
        # A house that has not set areas up is not a house with a problem.
        return []
    entry_domains, asked = _entry_domains(snap), _asked(snap, now)
    by_device: dict[str, list[str]] = {}
    for eid in house.states:
        if not _in_a_picker(house, eid):
            continue
        if (house.registry.get(eid) or {}).get("platform") in SELF_PLATFORMS:
            continue  # brAIn's own entity: never counted, never the anchor
        dev = house.device_of(eid)
        if dev is None or dev.get("area_id"):
            continue
        if _can_have_no_room(dev, entry_domains) or str(
                dev.get("id")) in asked:
            continue
        if (house.registry.get(eid) or {}).get("area_id"):
            continue  # the entity overrides its device's area
        if not house.should_report(eid, "reg.no_area"):
            continue
        by_device.setdefault(dev["id"], []).append(eid)
    if not by_device:
        return []
    names = sorted(house.device_name(house.devices[d]) for d in by_device)
    return [{
        "text": "Some devices are not assigned to an area",
        "detail": f"{len(names)} of them: " + join_names(names)
                  + ". Anything not in an area is invisible to \"turn off "
                    "the kitchen\", to area cards, and to every automation "
                    "that targets a room.",
        "fix": "Press Go ahead and brAIn suggests a room for each, saying "
               "which automations a move changes, as one card to review — "
               "or assign them in Settings > Devices & services > Devices.",
        "severity": "info",
        "fixable": True,
        "entity_id": sorted(by_device[sorted(by_device)[0]])[0],
        # One entity per device: a Wrong written under it reaches the
        # device's other entities (`House.withheld_by`'s device step).
        "items": [sorted(by_device[d])[0] for d in sorted(by_device)],
        "evidence": evidence_for([sorted(by_device[d])[0]
                                  for d in sorted(by_device)], "no area"),
    }]


# ---------------------------------------------------------------------------
# reg.unused_helper — created, never wired up
# ---------------------------------------------------------------------------

def _referenced(house: House) -> set[str]:
    """Every entity id named anywhere a helper could be used from.

    One `entity_refs` call over everything, not one per source: it rebuilds
    the registered-services set on each call, and this walks the whole
    house.
    """
    sources: list = [house.snap.get(k) for k in ("automations", "scripts", "scenes")]
    sources += [d.get("config") or {} for d in (house.snap.get("dashboards") or [])]
    # A template entity or a group's own options can name a helper, and
    # those live in attributes rather than in any file.
    sources += [st.get("attributes") or {} for eid, st in house.states.items()
                if domain_of(eid) not in HELPER_DOMAINS]
    return house.entity_refs(sources)


def unused_helper(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    candidates = []
    for eid in house.states:
        if domain_of(eid) not in HELPER_DOMAINS:
            continue
        if not house.enabled(eid):
            continue
        reg = house.registry.get(eid) or {}
        age = age_days(reg.get("created_at"), now)
        # No created_at (a YAML helper) is not young; it is unknown, and a
        # YAML helper has been there since the file was written.
        if age is not None and age < HELPER_GRACE_DAYS:
            continue
        candidates.append(eid)
    if not candidates:
        return []
    refs = _referenced(house)
    unused = sorted(e for e in candidates if e not in refs
                    and house.should_report(e, "reg.unused_helper"))
    if not unused:
        return []
    names = [house.label(e) for e in unused]
    return [{
        "text": "Some helpers are not used by anything",
        "detail": f"{len(unused)} helper{'' if len(unused) == 1 else 's'} "
                  "no automation, script, scene or dashboard refers to: "
                  + join_names(names)
                  + ". Checked against the config files and the storage-mode "
                    "dashboards.",
        "fix": "Delete the ones you have finished with. If one is used from "
               "a YAML dashboard or a template brAIn cannot read, say so "
               "and it will stop asking.",
        "severity": "info",
        "fixable": False,
        "entity_id": unused[0],
        "evidence": evidence_for(unused, "nothing refers to it"),
        "items": list(unused),
    }]


# ---------------------------------------------------------------------------
# reg.orphan_device — a device row with nothing behind it
# ---------------------------------------------------------------------------

# Integrations whose devices have no entities BY DESIGN. HomeKit Bridge
# makes one device per bridge (model "HomeBridge") to stand for the bridge
# itself and never gives it an entity; deleting it breaks the house's
# HomeKit exposure. Decided by the integration that owns the device —
# its config entry's domain or its own identifier — and never by a name,
# because a leftover called "bridge" is still a leftover. Kept to the
# integrations this is known of rather than guessed at.
NO_ENTITIES_BY_DESIGN = frozenset({"homekit"})


def _integrations_of(dev: dict, entry_domains: dict[str, str]) -> set[str]:
    """Which integrations a device row belongs to, as far as it says."""
    found: set[str] = set()
    for entry_id in dev.get("config_entries") or []:
        domain = entry_domains.get(str(entry_id))
        if domain:
            found.add(domain)
    for ident in dev.get("identifiers") or []:
        if isinstance(ident, (list, tuple)) and ident and isinstance(
                ident[0], str):
            found.add(ident[0])
    return found


def _entry_domains(snap: dict) -> dict[str, str]:
    """Config entry id -> integration domain, as far as the snapshot says."""
    return {str(e.get("entry_id")): str(e.get("domain") or "")
            for e in (snap.get("config_entries") or [])
            if isinstance(e, dict) and e.get("entry_id")}


def _name_key(name) -> str:
    """A device name as the Devices page shows it, case folded."""
    return without_mac(str(name or "")).strip().casefold()


def _connections(dev: dict) -> set[tuple[str, str]]:
    """The device's (kind, value) connections, values case folded.

    A MAC reaches the registry in either case depending on the
    integration, and a re-created entry for the same box carries the
    same address.
    """
    out: set[tuple[str, str]] = set()
    for pair in dev.get("connections") or ():
        try:
            kind, value = pair
        except (TypeError, ValueError):
            continue
        if kind and value:
            out.add((str(kind).casefold(), str(value).casefold()))
    return out


def _twin_with_readings(house: House, dev: dict,
                        has_entities: set[str]) -> str:
    """The name of ANOTHER entry for this same device that has entities.

    An integration re-creates a device after a reconfigure or a firmware
    change and can leave the old entry behind with nothing on it, under
    the same name — so on the Devices page the leftover and the working
    entry look alike, and "delete it" reads as deleting the meter. Same
    name (case folded, MAC taken out) or a shared connection (a MAC) is
    the same box. Empty when there is no such entry.
    """
    names = {_name_key(dev.get("name")), _name_key(dev.get("name_by_user"))}
    names.discard("")
    conns = _connections(dev)
    for other_id, other in house.devices.items():
        if other is dev or other_id not in has_entities:
            continue
        other_names = {_name_key(other.get("name")),
                       _name_key(other.get("name_by_user"))}
        if (names & other_names) or (conns & _connections(other)):
            return without_mac(house.device_name(other)) or "another entry"
    return ""


def orphan_device(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    if not house.devices:
        return []
    entry_domains = _entry_domains(snap)
    has_entities: set[str] = set()
    for reg in house.entities:
        dev_id = reg.get("device_id")
        if dev_id:
            has_entities.add(str(dev_id))
    # A hub that another device reports as its via_device is doing a job
    # even with no entities of its own.
    parents = {str(d.get("via_device_id")) for d in house.devices.values()
               if d.get("via_device_id")}
    orphans = []
    answered_ids: list[str] = []
    twins: list[tuple[str, str]] = []
    for dev_id, dev in house.devices.items():
        if dev_id in has_entities or dev_id in parents:
            continue
        if dev.get("disabled_by"):
            continue
        if _integrations_of(dev, entry_domains) & NO_ENTITIES_BY_DESIGN:
            continue
        # A device with no entities has no entity to answer under, so the
        # answer is kept under the device itself (`device:<id>`).
        if not house.should_report(f"device:{dev_id}", "reg.orphan_device"):
            continue
        answered_ids.append(str(dev_id))
        orphans.append(house.device_name(dev))
        other = _twin_with_readings(house, dev, has_entities)
        if other:
            twins.append((without_mac(house.device_name(dev)) or "One of them",
                          other))
    if not orphans:
        return []
    # Named the way the Devices page lists them, less the MAC address an
    # integration puts in brackets; a device named by nothing BUT its
    # address is counted rather than spelled out.
    named = sorted(n for n in (without_mac(o) for o in orphans) if n)
    bare = len(orphans) - len(named)
    if named:
        listed = counted_names(named) if not bare else join_names(named)
        if bare:
            listed = (f"{len(orphans)}: {listed}, and {bare} named only by "
                      "a hardware address")
    else:
        listed = (f"{bare} named only by a hardware address" if bare > 1
                  else "One, named only by a hardware address")
    detail = (listed + ". They are usually what is left after an "
              "integration was reconfigured or a device was replaced.")
    # `detail` is what `refresh_details` compares, and `text` the key: what a
    # card shows says it in the household's words beside them.
    shown = (listed + ". They are usually what is left after a hub or "
             "service was set up again or a device was replaced.")
    fix = ("Remove them in Settings > Devices & services > Devices: "
           "open each one and choose Delete from its menu. A device "
           "with no Delete there still belongs to the hub or service that "
           "added it: remove it from that one's page there instead.")
    if twins:
        said = []
        for empty, other in sorted(set(twins)):
            if _name_key(empty) == _name_key(other):
                said.append(f" {empty} is listed twice: the empty one is a "
                            "leftover second entry for that device, and the "
                            "other entry of the same name has its readings.")
            else:
                said.append(f" {empty} is a leftover second entry for "
                            f"{other}, which has the readings.")
        more = "".join(said[:4]) + (
            f" {len(said) - 4} more are second entries the same way."
            if len(said) > 4 else "")
        detail += more
        shown += more
        fix += (" For a device listed twice, delete the entry with no "
                "entities; deleting it leaves the readings on the other "
                "entry alone.")
    return [{
        "text": "Some devices are left in the registry with no entities",
        "headline": ("Some devices are left in Home Assistant's device list "
                     "with no entities"),
        "detail": detail,
        "shown_detail": shown,
        "fix": fix,
        "severity": "info",
        "fixable": True,
        "entity_id": "",
        "items": [f"device:{d}" for d in sorted(answered_ids)],
    }]


CHECKS = [
    {"id": "reg.hardware_name", "area": "devices", "title": "Entities named after hardware",
     "needs": ("states", "registry"), "run": hardware_name},
    {"id": "reg.new_device", "area": "devices",
     "title": "New devices with no name or room",
     "needs": ("states", "registry"), "run": new_device},
    {"id": "reg.no_area", "area": "devices", "title": "Devices in no area",
     "needs": ("states", "registry"), "run": no_area},
    {"id": "reg.unused_helper", "area": "devices", "title": "Helpers nothing uses",
     "needs": ("states", "registry", "automations", "dashboards"),
     "run": unused_helper,
     "known_from": "from everything in Home Assistant that could use it"},
    {"id": "reg.orphan_device", "area": "devices", "title": "Devices with no entities",
     "needs": ("registry",), "run": orphan_device},
]
