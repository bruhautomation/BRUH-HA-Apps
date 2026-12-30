"""What a first look is told about each signal: devices, history, facts, neighbours."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

import actions
import answers as answers_mod
import automation_writer
import baselines
import budget_lane
import card_ends
import checks
import closures
import corrections
import eventbus
import facts_store
import findings_store
import house_book
import house_words
import importance
import left_out
import look_limits
import media_rows
import numfmt
import resident
import shadow
import signals
from checks._util import House

import areas.fixes as fixes_area
import areas.resident_look as resident_look_area
import areas.signals_in as signals_in_area
import areas.stop_watching as stop_watching_area
import areas.understanding as understanding_area
from areas.common import (
    _DOOR_PAIRS, _ENTITY_IN_TEXT_RE, _FACTS_CTX, _NAMES, _device_class,
)
from areas.jobs import RESIDENT_PARKED, RESIDENT_PARKED_MAX

log = logging.getLogger("brain")


def _signal_context() -> signals.RegistryContext:
    """What the adapters ask about an entity, rebuilt on the bus's interval.

    The same object the event bus builds for itself, for the producers that
    are not the bus: a checks pass and an override both want to know
    whether an entity is protected and whether brAIn holds a fact about it,
    and two answers to "may brAIn touch this" is the one that acts being
    wrong. The protected list is parsed by `automation_writer` and never by
    a second matcher here, which is `eventbus._refresh_context`'s rule.
    """
    now = time.time()
    if now - float(signals_in_area._SIGNAL_CTX["at"]) < eventbus.CTX_REFRESH_S:
        return signals_in_area._SIGNAL_CTX["ctx"]
    try:
        patterns = automation_writer.protected_patterns()
    except Exception as exc:  # noqa: BLE001 — "I could not look" is not
        # "nothing is protected": the previous context stands.
        log.debug("could not read the protected list: %s", exc)
        return signals_in_area._SIGNAL_CTX["ctx"]
    signals_in_area._SIGNAL_CTX["ctx"] = signals.RegistryContext(
        patterns, signals_in_area._known_entity_ids(), built_at=now,
        added_safety=understanding_area._world_safety_roles(), set_aside=_set_aside_ids())
    signals_in_area._SIGNAL_CTX["at"] = now
    return signals_in_area._SIGNAL_CTX["ctx"]


def _set_aside_ids() -> frozenset[str]:
    """The entities whose changes start no look and join none (#1935):
    every entity of a device the household settled (`_settled_devices`,
    whose floors keep a leak, smoke or gas sensor, a lock, an alarm and a
    protected entity out) and the `brain` integration's own entities, as
    the last checks pass read the registry. Unreadable is empty: the cost
    of the wrong answer is a look about something brAIn could ignore."""
    out: set[str] = set(_FACTS_CTX.get("self_entities") or ())
    try:
        out.update(_settled_devices()[0])
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the settled devices: %s", exc)
    return frozenset(out)


def _signal_entities(signal: dict) -> list[str]:
    """The entity ids one signal is about: its subject and its evidence."""
    out: list[str] = []
    subject = str((signal or {}).get("subject") or "")
    if subject:
        out.append(subject)
    for row in (signal or {}).get("evidence") or []:
        # `entity` is what `signals.evidence_row` writes; `entity_id` is
        # read too for a row built by hand. It read only `entity_id`, so
        # every evidence entity was missing from the memory retrieval an
        # investigation was handed.
        eid = (row.get("entity") or row.get("entity_id")) if isinstance(
            row, dict) else row
        if isinstance(eid, str) and eid and eid not in out:
            out.append(eid)
    return out
# How old the registry the facts store reads may be before "this entity is
# not in the house" stops being a claim it can make. Two checks passes at
# the default interval: a registry read once and never again is a list
# that was true on a Tuesday.
FACTS_REGISTRY_FRESH_S = 13 * 3600
# The last checks pass's states, as it fetched them (`findings_store.READING`).
_READINGS: dict[str, dict] = {}


def _note_registry(snapshot: dict) -> None:
    # The running Core's version, for which spelling a new automation is
    # written in (`automation_writer.modern_keys_ok`).
    core = ((snapshot.get("supervisor") or {}).get("core") or {})
    if isinstance(core, dict):
        automation_writer.note_core_version(core.get("version"))
    # The house's services, so a service id in a sentence a person reads
    # is known by its domain whatever that is called (`house_words.ids`).
    if snapshot.get("services"):
        house_words.note_services(snapshot.get("services"))
        fixes_area.LAST_SERVICES[:] = sorted(str(x) for x in snapshot.get("services") or ())
    try:
        states = snapshot.get("states") or {}
        if isinstance(states, dict) and states:
            _READINGS.clear()
            _READINGS.update(states)
        areas = {a["area_id"]: a.get("name") or a["area_id"]
                 for a in (snapshot.get("areas") or []) if a.get("area_id")}
        # Which room each entity is in, by area ID — the key a fact about a
        # room is filed under (`area:<id>`). A run is handed entities and
        # asks for the facts about them, and "the lounge gets cold in the
        # afternoon" is a fact about the lounge thermometer's room that no
        # caller could reach: none of them passed an area, ever.
        devices = {d["id"]: d.get("area_id") for d in
                   (snapshot.get("devices") or []) if d.get("id")}
        entity_areas: dict[str, str] = {}
        for row in snapshot.get("entities") or []:
            eid = row.get("entity_id")
            if not eid:
                continue
            area = row.get("area_id") or devices.get(row.get("device_id") or "")
            if area:
                entity_areas[eid] = area
        # What the facts store files against beyond the ids and rooms
        # (`facts_store.context`): a room's aliases, so "the den" finds the
        # area somebody called that; what a 32-hex device or config-entry
        # id NAMES, so a fact never carries one; and the `brain`
        # integration's own entities, which is half of how a fact about
        # brAIn being broken is told from a fact about the house.
        aliases = {a["area_id"]: [str(x) for x in (a.get("aliases") or [])
                                  if x]
                   for a in (snapshot.get("areas") or [])
                   if a.get("area_id") and a.get("aliases")}
        device_names = {str(d["id"]).lower():
                        str(d.get("name_by_user") or d.get("name") or "")
                        for d in (snapshot.get("devices") or [])
                        if d.get("id") and (d.get("name_by_user")
                                            or d.get("name"))}
        entry_titles = {str(e["entry_id"]).lower(): str(e.get("title") or "")
                        for e in (snapshot.get("config_entries") or [])
                        if isinstance(e, dict) and e.get("entry_id")
                        and e.get("title")}
        own = frozenset(str(r.get("entity_id"))
                        for r in snapshot.get("entities") or []
                        if r.get("entity_id") and r.get("platform") == "brain")
        _FACTS_CTX.update(entities=frozenset(states), areas=areas,
                          entity_areas=entity_areas, area_aliases=aliases,
                          devices=device_names, entries=entry_titles,
                          self_entities=own, at=time.time())
    except Exception as exc:  # noqa: BLE001
        log.debug("facts registry note failed: %s", exc)
    try:
        house = House(snapshot)
        names = {}
        # Which device each entity is ABOUT — a UniFi client's tracker
        # joined to the device it is a client of — so the findings store
        # files one device's drops as one card (#440).
        device_of = checks.network.device_keys(house)
        for eid in set(house.states) | set(house.registry):
            names[eid] = {"name": house.name(eid), "area": house.area_of(eid)}
            # The device it belongs to, so two cards about one heat pump
            # are told apart from two cards about two (`_card_subject`).
            if device_of.get(eid):
                names[eid]["device"] = device_of[eid]
            # And what the household calls that device, which a To Do
            # names it by (`findings_store._device_name`, #1824).
            dev = house.device_of(eid)
            if dev and (dev.get("name_by_user") or dev.get("name")):
                names[eid]["device_name"] = house.device_name(dev)
            # The recorder a camera is a channel of, where Home Assistant
            # knows one: its own name may be only "Channel 1".
            parent = house.devices.get((dev or {}).get("via_device_id") or "")
            if eid.startswith("camera.") and parent:
                names[eid]["recorder"] = house.device_name(parent)
            # What kind of thing it is, for the one reader that has to
            # refuse a safety device before it asks anybody anything
            # (`corrections.never_covered`). Only where it says.
            attrs = (house.states.get(eid) or {}).get("attributes") or {}
            reg = house.registry.get(eid) or {}
            klass = (attrs.get("device_class") or reg.get("device_class")
                     or reg.get("original_device_class") or "")
            if klass:
                names[eid]["class"] = str(klass)
            # What its number is measured in, so a reading handed to a run
            # says its unit (#1901).
            unit = str(attrs.get("unit_of_measurement") or "").strip()
            if unit:
                names[eid]["unit"] = unit[:16]
            # The labels somebody put on it ("always_on"): the one place
            # a homeowner has already said how a thing is MEANT to be,
            # and what the brief has to read before it tells them to
            # switch one off. Registry label ids, which Core slugs from
            # the name the label was given.
            labels = [str(x) for x in (reg.get("labels") or []) if x]
            if labels:
                names[eid]["labels"] = labels[:8]
            # The integration it reports through, a fact about what it is
            # where its name is only a guess (#2411).
            if reg.get("platform"):
                names[eid]["platform"] = str(reg["platform"])[:40]
        # Which media players are one television or speaker.
        for eid, player in media_rows.same_player(
                house.entities, house.devices.values(), names).items():
            if eid in names:
                names[eid]["player"] = player
        _NAMES.clear()
        _NAMES.update(names)
    except Exception as exc:  # noqa: BLE001
        log.debug("names note failed: %s", exc)
    try:
        pairs = closures.door_pairs(snapshot.get("states") or {},
                                    snapshot.get("entities") or [],
                                    snapshot.get("devices") or [],
                                    snapshot.get("areas") or [])
        _DOOR_PAIRS.clear()
        _DOOR_PAIRS.update(pairs)
        # One door's lock, its own sensor and its contact, so two looks at
        # one opening are one card (`card_joins._joins`).
        for sensor, pair in pairs.items():
            for eid in (sensor, *pair.values()):
                if eid in _NAMES:
                    _NAMES[eid]["door"] = sensor
    except Exception as exc:  # noqa: BLE001 — no pairs is every door as read
        log.debug("door pairs note failed: %s", exc)
    try:
        _MACHINE_STATUS.clear()
        _MACHINE_STATUS.update(_machine_status_map(snapshot))
    except Exception as exc:  # noqa: BLE001
        log.debug("machine-status note failed: %s", exc)
    try:
        # Each dehumidifier's week, for the weekly report's lines
        # (`checks.chores.humidity_summaries`), and the printers.
        from checks import chores as _chores  # noqa: PLC0415
        _HUMIDITY_WEEK[:] = _chores.humidity_summaries(snapshot)
        _PRINTERS.clear()
        _PRINTERS.update(_chores.printer_slice(snapshot))
    except Exception as exc:  # noqa: BLE001
        log.debug("humidity week note failed: %s", exc)
    try:
        _QUIET.update(devices=checks.network.quiet_devices(snapshot,
                                                           time.time()),
                      dropped=checks.network.dropped_entities(snapshot,
                                                              time.time()),
                      left_out=_left_out_entities(snapshot), at=time.time())
    except Exception as exc:  # noqa: BLE001 — the last pass's answer stands
        log.debug("quiet devices note failed: %s", exc)
    try:
        _USED_BY.clear()
        _USED_BY.update(_used_by_map(snapshot))
    except Exception as exc:  # noqa: BLE001
        log.debug("used-by note failed: %s", exc)
    try:
        # The outdoor soil-moisture sensors and when it last rained
        # (`checks.baseline.soil_moisture` / `last_rain`), for the rule that
        # stands in for a look while looks are paused (`_budget_lane_file`).
        house_now = House(snapshot)
        resident_look_area._SOIL_SENSORS.clear()
        resident_look_area._SOIL_SENSORS.update(
            e for e in house_now.states
            if checks.baseline.soil_moisture(house_now, e))
        rain = snapshot.get("rain")
        resident_look_area._RAIN.clear()
        if isinstance(rain, dict):
            resident_look_area._RAIN.update(rain)
            if rain.get("source"):
                resident_look_area._RAIN["name"] = house_now.label(str(rain["source"]))
            resident_look_area._RAIN["read"] = True
    except Exception as exc:  # noqa: BLE001 — unread rain explains nothing
        log.debug("rain note failed: %s", exc)
    try:
        signals_in_area._ROOM_AIR.clear()
        # No trail: the checks say on theirs which rooms they leave out.
        signals_in_area._ROOM_AIR.update(checks.thermal._room_air(  # noqa: SLF001
            House({**snapshot, "_trail": None}),
            (snapshot.get("thermal") or {}).get("rooms") or {}, ""))
    except Exception as exc:  # noqa: BLE001 — unread is the machine's limit
        log.debug("room thermometers note failed: %s", exc)
    try:
        device_of, devices = _device_map(snapshot)
        _DEVICE_OF.clear()
        _DEVICE_OF.update(device_of)
        _DEVICES.clear()
        _DEVICES.update(devices)
    except Exception as exc:  # noqa: BLE001
        log.debug("device map note failed: %s", exc)
    try:
        _CONTROLLED_BY.clear()
        _CONTROLLED_BY.update(_controlled_by_map(snapshot))
    except Exception as exc:  # noqa: BLE001
        log.debug("controlled-by note failed: %s", exc)
    try:
        driven = resident.drivers_of(snapshot.get("automations") or [],
                                     House(snapshot))
        _DRIVEN_BY.clear()
        _DRIVEN_BY.update(driven)
        _note_live_readings(snapshot, driven)
        _HELD_TO.clear()
        _HELD_TO.update(look_limits.controllers_of(
            snapshot.get("automations"), House(snapshot)))
        _OPERATED.clear()
        _OPERATED.update(house_book.operated_by(snapshot.get("automations")))
        _SCRIPTED.clear()
        _SCRIPTED.update(house_book.scripted_by(snapshot.get("scripts")))
        _SWITCHED_ON_BY.clear()
        _SWITCHED_ON_BY.update(actions.switched_on_by(
            _OPERATED, _SCRIPTED,
            {str(row.get("id")): str(row.get("entity_id"))
             for row in snapshot.get("entities") or ()
             if isinstance(row, dict) and row.get("id")
             and row.get("entity_id")}))
        _HELD_LOOKS.clear()
        _HELD_LOOKS.update(actions.looks_set(snapshot.get("automations"),
                                             snapshot.get("scripts")))
    except Exception as exc:  # noqa: BLE001
        log.debug("driven-by note failed: %s", exc)
    understanding_area._note_world(snapshot)


# Which entities sit on a device that reports a job status (a printer's
# "Print status", a washer's operation state): `{entity_id: status_entity}`.
# What a reason like "only unusual while the printer is idle" can be read
# against (`chores.condition_holds`), so a press with such a reason knows,
# before writing, whether brAIn can watch the condition or has to ask.
_MACHINE_STATUS: dict[str, str] = {}
# "<room> dehumidifier ran X h; humidity above …" per dehumidifier, off the
# last checks pass, for the weekly report (`weekly.gather(humidity=)`).
_HUMIDITY_WEEK: list[str] = []
# The 3D printers' registry rows (`checks.chores.printer_slice`), for the
# morning brief to read a paused print off its own live states.
_PRINTERS: dict = {}
# The battery devices nothing has been heard from (`checks.network.
# quiet_devices`) and when that was read, for the brief's line and Morph's
# tiles, and every entity whose own network has not heard from it for a week
# (`dropped_entities`), for what is said of the house's doors and windows.
# `left_out` is what is on a device somebody left out of its card for the
# outage it is still in, which the brief does not say again.
# `at` is 0 until the first pass: nothing is said before one.
_QUIET: dict = {"at": 0.0, "devices": [], "dropped": {}, "left_out": frozenset()}


def _left_out_entities(snapshot: dict) -> set[str]:
    house = House(snapshot)
    return {e for dev in left_out.outage_devices(house, time.time())
            for e in house.on_device(dev)}


def _machine_status_map(snapshot: dict) -> dict[str, str]:
    from checks import chores as _chores  # noqa: PLC0415
    house = House(snapshot)
    out: dict[str, str] = {}
    by_device: dict[str, list[str]] = {}
    for row in house.entities:
        if row.get("device_id") and row.get("entity_id"):
            by_device.setdefault(row["device_id"], []).append(
                str(row["entity_id"]))
    for members in by_device.values():
        status = _chores.status_entity(house, members[0]) if len(
            members) > 1 else ""
        if not status and len(members) > 1:
            status = _chores.status_entity(house, members[1])
        if status:
            for eid in members:
                if eid != status:
                    out[eid] = status
    return out


# Which automations and scripts NAME each entity: `{entity_id: [label]}`.
# A plug dropping off Wi-Fi is nothing in a house where nothing uses it
# and the crawl-space fan in a house where an automation runs it every
# hour — and a first look handed only the signal and the memory facts
# filed under that entity said "no known critical load" about exactly
# the second. The automations are the one record of what depends on a
# device that nobody had to type in, so a look is shown them. Built from
# the snapshot the checks pass already fetched, `_NAMES`' rule.
_USED_BY: dict[str, list[str]] = {}
USED_BY_PER_ENTITY = 6


def _used_by_map(snapshot: dict) -> dict[str, list[str]]:
    house = House(snapshot)
    out: dict[str, list[str]] = {}

    def note(refs, label: str) -> None:
        for ref in sorted(refs):
            rows = out.setdefault(ref, [])
            if label not in rows and len(rows) < USED_BY_PER_ENTITY:
                rows.append(label)

    for cfg in snapshot.get("automations") or []:
        if not isinstance(cfg, dict):
            continue
        name = str(cfg.get("alias") or cfg.get("id") or "").strip()
        if name:
            note(house.entity_refs(cfg), f"automation “{name[:80]}”")
    scripts = snapshot.get("scripts")
    for key, cfg in (scripts.items() if isinstance(scripts, dict) else ()):
        if not isinstance(cfg, dict):
            continue
        name = str(cfg.get("alias") or key or "").strip()
        if name:
            note(house.entity_refs(cfg) - {f"script.{key}"},
                 f"script “{name[:80]}”")
    # And every other entity on a device something uses: a door sensor's
    # signal-strength reading is not named by the auto-lock that reads its
    # contact, but the radio it reports is the one the contact rides on —
    # so a look handed "only a signal-strength note" was handed nothing
    # behind it, and passed it over twice.
    by_device: dict[str, list[str]] = {}
    for row in house.entities:
        if row.get("device_id") and row.get("entity_id"):
            by_device.setdefault(str(row["device_id"]), []).append(
                str(row["entity_id"]))
    direct = {eid: list(users) for eid, users in out.items()}
    for members in by_device.values():
        for eid in members:
            if eid in direct:
                continue
            for other in members:
                for label in direct.get(other, ()):
                    note({eid}, f"{label} (through {other}, on the same "
                                "device)")
    return out


# The device each entity is on, and what else that device carries (#1421):
# `{entity_id: device_id}` and `{device_id: {"name", "members"}}`, each
# member `(entity_id, what it is, its state at the last checks pass)`. An
# investigation told a household to replace the battery in a door sensor
# that was a smart lock's own door sensor — the remedy was the lock's
# (recalibrate it), and the lock's battery read healthy. A step for a
# person is a remedy, and a remedy belongs to the device that makes the
# reading, so the run that writes one is handed the device first: what it
# is, what else is on it, its battery. Read off the registries, never a
# brand or a name. Same snapshot, same pass, `_NAMES`' rule.
_DEVICE_OF: dict[str, str] = {}
_DEVICES: dict[str, dict] = {}
DEVICE_MEMBERS_SHOWN = 8


def _device_map(snapshot: dict) -> tuple[dict[str, str], dict[str, dict]]:
    house = House(snapshot)
    device_of: dict[str, str] = {}
    devices: dict[str, dict] = {}
    for row in house.entities:
        eid = str(row.get("entity_id") or "")
        device = str(row.get("device_id") or "")
        if not eid or not device or row.get("disabled_by"):
            continue
        device_of[eid] = device
        dev = house.devices.get(device) or {"id": device}
        entry = devices.get(device)
        if entry is None:
            # What the registry says the device is and what reports
            # through it, so a look names it by its model and maker and
            # never by a kind of thing guessed from what it serves.
            parent = house.devices.get(str(dev.get("via_device_id") or ""))
            served = house.served_by(device)
            entry = devices[device] = {
                "name": house.device_name(dev), "members": [],
                "said": house.device_said(dev),
                "via": (house.device_name(parent) if parent
                        and parent.get("id") != device else ""),
                "serves": (house.dependents_said(served)
                           if served else "")}
        st = house.states.get(eid) or {}
        attrs = st.get("attributes") or {}
        klass = str(attrs.get("device_class") or row.get("device_class")
                    or row.get("original_device_class") or "")
        what = eid.split(".", 1)[0] + (f" ({klass})" if klass else "")
        state = str(st.get("state") or "")
        unit = str(attrs.get("unit_of_measurement") or "")
        entry["members"].append((eid, what, numfmt.reading(state, unit)
                                 if state else ""))
    return device_of, devices


def _device_rows(entities) -> tuple[list[str], set[str]]:
    """One line per entity that sits on a device with others on it: the
    device, and each other entity on it with what it is and what it read
    at the last checks pass. And the entities those lines give a reading
    for, which a case may then cite as read."""
    rows: list[str] = []
    cited: set[str] = set()
    seen: set[str] = set()
    for eid in entities or ():
        device = _DEVICE_OF.get(str(eid))
        dev = _DEVICES.get(device or "")
        if not dev or device in seen:
            continue
        others = [m for m in dev["members"] if m[0] != eid]
        about = "".join(
            f"; {k} {dev[key]}" for k, key in (
                ("the device registry says it is", "said"),
                ("it reports through", "via"),
                ("reporting through it:", "serves")) if dev.get(key))
        if not others and not about:
            continue
        seen.add(device)
        name = (_NAMES.get(str(eid)) or {}).get("name") or ""
        label = f"{eid} ({name})" if name and name != eid else str(eid)
        bits = []
        for other, what, state in others[:DEVICE_MEMBERS_SHOWN]:
            bits.append(f"{other} [{what}]" + (f" read {state}" if state else ""))
            if state:
                cited.add(other)
        more = len(others) - DEVICE_MEMBERS_SHOWN
        rows.append(f"{label} is on the device “{dev['name']}”"
                    + (", which also carries " + ", ".join(bits)
                       + (f" and {more} more" if more > 0 else "")
                       if bits else "")
                    + about)
    return rows, cited


# Which automations SWITCH each entity, and what they watch to do it:
# `{entity_id: [sentence]}`. `_USED_BY` says what names a device, which is
# what stops when it fails; this says what decides when it should run. An
# investigation said a dehumidifier "hasn't run even when the room humidity
# hit 73%" off the room's sensor, while the automation that switches the
# unit watches a thermostat's humidity and turns it on above 60% — so a
# device's own controller is handed to the run that judges it, with the
# sensor and the threshold the automation itself uses. Same snapshot, same
# pass, `_NAMES`' rule.
_CONTROLLED_BY: dict[str, list[str]] = {}
CONTROLLED_BY_PER_ENTITY = 4
# The same automations as structure rather than prose, for the gate a case
# saying a device "did not run" passes (`resident.ungrounded_did_not_run`):
# `{actuator: [{alias, reads}]}`. Empty until the first checks pass, which
# gates nothing — "I could not look" must not refuse a case.
_DRIVEN_BY: dict[str, list[dict]] = {}
# The same limits from the sensor's side (`look_limits.controllers_of`): what
# each sensor is held to, by which automation, with what.
_HELD_TO: dict[str, list[dict]] = {}
# The other entities on a driven device (its plug's power sensor) mapped to
# the device the automation switches (`resident.device_aliases`).
_DRIVEN_ALIASES: dict[str, str] = {}
# The readings those automations start on — their numeric triggers' and
# conditions' sensors and any helper holding a threshold — as numbers,
# seeded by each checks pass and kept current by the bus
# (`_note_live_reading`), so "is that sensor past its threshold NOW" is
# answered without a fetch. A sensor nobody has read is absent, and absent
# never holds a claim (`resident.not_due`).
_LIVE_READINGS: dict[str, float | None] = {}
# What each automation's actions do to an entity (`house_book.operated_by`),
# for a question to the owner an automation already answers (#561).
_OPERATED: dict[str, list[dict]] = {}
# ...and each script's sequence (`house_book.scripted_by`, #1310).
_SCRIPTED: dict[str, list[dict]] = {}
# Of those, the ones with a step that can switch the entity on, device
# actions included (`actions.switched_on_by`): the brief names one beside
# a light with no recorded cause only when it ran as the light came on
# (`brief.ran_then`), never for being able to (#2044).
_SWITCHED_ON_BY: dict[str, list[dict]] = {}
# The colours an automation or a script turns each light on in
# (`actions.looks_set`): a light the brief finds held in one was put there
# on purpose (#2405).
_HELD_LOOKS: dict[str, list[dict]] = {}


async def _recent_history(ids: list[str], hours: float,
                          now: float | None = None) -> dict | None:
    """Raw state changes for ``ids`` over the last ``hours``
    (`closures.fetch_history`), or None when Core could not be read."""
    ids = [e for e in dict.fromkeys(ids) if e][:30]
    if not ids:
        return {}
    import datetime as dt  # noqa: PLC0415 — one call per case

    import aiohttp  # noqa: PLC0415

    end = dt.datetime.fromtimestamp(now if now is not None else time.time(),
                                    dt.timezone.utc)
    try:
        async with aiohttp.ClientSession() as session:
            return await closures.fetch_history(
                session, ids, end - dt.timedelta(hours=hours), end)
    except Exception as exc:  # noqa: BLE001 — could not look refuses nothing
        log.debug("history for a case: %s", exc)
        return None


def _case_as_read(case: dict, signal: dict | None = None,
                  refining: dict | None = None) -> dict:
    """A case as it is filed: its ending (`clears_when`) kept only when the
    row it lands on can end itself (`card_ends.may_end_itself`: never
    a safety, check or correction row, never a safety device, never a
    safety-flagged or hot signal) and the entity reads something else now,
    and then said once at the end of the step a person reads (#2048); its
    step (`asks_for`) kept only for an entity the house has (#2042); each
    evidence figure with its sensor's unit, and a temperature in the
    house's too (#2046, `resident.evidence_reading`)."""
    case = dict(case)
    if case.get("evidence"):
        case["evidence"] = [
            {**ev, "value": resident.evidence_reading(
                ev.get("value"), _unit_of(str(ev.get("entity") or "")))}
            if isinstance(ev, dict) else ev
            for ev in case["evidence"]]
    end = case.get("clears_when")
    if isinstance(end, dict):
        signal = signal or {}
        host = {**case, **({"source": refining.get("source"),
                            "entity_id": refining.get("entity_id")
                            or case.get("entity_id")}
                           if isinstance(refining, dict) else
                           {"source": findings_store.RESIDENT_SOURCE})}
        live = findings_store.LIVE_STATES.get(end["entity_id"])
        if (signal.get("safety") or signal.get("hot")
                or signals_in_area._is_safety_signal(signal)
                or not card_ends.may_end_itself(host)
                or not isinstance(live, dict)
                or live.get("state") == end["state"]):
            case.pop("clears_when")
        else:
            key = "fix" if str(case.get("fix") or "").strip() else "detail"
            case[key] = card_ends.with_ending(case.get(key), [], [end])
    asks = case.get("asks_for")
    if isinstance(asks, dict) and asks["entity_id"] not in (
            findings_store.LIVE_STATES or {asks["entity_id"]: None}):
        case.pop("asks_for")
    return case


# Why a re-look of a row whose step was taken was sent (#2042); what was
# taken, and when, is the row's own (`resident.taken_line`).
ASKED_STEP_TAKEN = ("The step this card asked for was taken and the card is "
                    "still open: judge it again.")


async def _asked_steps(states: dict, now: float) -> int:
    """Open rows whose step was taken and whose problem may not be over
    (#2042): each changed entity's history since the row (or since the
    step was last seen) is read, and a change that IS the step — the state
    its action leaves, or any change for a toggle or a press — marks the
    row and sends it back to be judged again, as a re-look that clears it
    or rewrites it to say the step did not help, with the next one."""
    due = await asyncio.to_thread(findings_store.asked_steps_due, states)
    sent = 0
    pending = signals_in_area._pending_finding_ts() | {int(t[2]) for t in RESIDENT_PARKED
                                       if len(t) > 2 and t[2]}
    for row in due[:RESIDENT_PARKED_MAX]:
        ts = int(row.get("ts") or 0)
        if not ts or ts in pending:
            continue
        asks = row["asks_for"]
        since = float(row.get("asked_since") or row.get("ts") or now)
        history = await _recent_history(
            [asks["entity_id"]], max(1.0, (now - since) / 3600 + 0.1), now)
        if not history:
            continue
        found = resident.step_taken(history.get(asks["entity_id"]), since,
                                    asks["service"])
        if not found:
            continue
        marked = await asyncio.to_thread(findings_store.mark_asks_taken, ts,
                                         found[0], found[1])
        if marked is None:
            continue
        try:
            signal = signals_in_area._signal_for_finding(marked, now, _signal_context())
        except Exception as exc:  # noqa: BLE001 — `_offer_findings`' rule
            log.debug("could not build a signal from finding %s: %s", ts, exc)
            continue
        if signal is None:
            continue
        RESIDENT_PARKED.append((signal, ASKED_STEP_TAKEN, ts))
        sent += 1
    return sent


async def _resident_history_gates(case: dict, now: float,
                                  floor: bool = False) -> tuple[str, dict]:
    """``(why, case)``: why the history refuses a case, or "" with the case
    as it may be filed — its stated open duration corrected when the door
    is still open for a different time than it said (#580), and a stated
    count of changes read against that entity's own week (#2487): refused
    at its usual rate, else filed with the usual beside it. A signal the
    never-ignore floors hold (``floor``) is never refused by the count,
    only given its week."""
    stated = resident.stated_open(case, _device_class)
    if stated:
        history = await _recent_history(stated[1], stated[0] / 60.0 + 3, now)
        verdict, fixed, why = resident.open_duration(case, history, now,
                                                     _device_class)
        if verdict == "refuse":
            return why, case
        if verdict == "correct":
            log.info("a case's open duration was corrected from the "
                     "history: %s", why)
            case = fixed
    changes = resident.stated_changes(case)
    if changes:
        history = await _recent_history(
            changes[2], (resident.FLIP_WEEK_S + changes[1]) / 3600.0, now)
        verdict, fixed, why = resident.changes_against_week(
            case, history, now,
            name=lambda e: str((_NAMES.get(e) or {}).get("name") or ""))
        if verdict == "refuse" and not floor:
            return why, case
        case = fixed
    return "", case


async def _usual_gate(case: dict, signal_subject: str,
                      now: float) -> tuple[str, dict]:
    """``(why, case)`` from `resident.against_usual`: the entities the case
    is about read against their own bands, over the baseline store, their
    hourly means for the last day and their states now. Never raises: a
    store, a recorder or a state that cannot be read refuses nothing."""
    try:
        wanted = resident.usual_entities(
            case, findings_store.case_subject(case, signal_subject))
        if not wanted:
            return "", case
        store = await asyncio.to_thread(baselines.load)
        if baselines.is_stale(store, now):
            return "", case
        entries = {e: (store.get("entities") or {}).get(e) for e in wanted}
        entries = {e: v for e, v in entries.items()
                   if isinstance(v, dict) and not v.get("flat")}
        if not entries:
            return "", case
        tz, _name = baselines.house_timezone()
        import aiohttp  # noqa: PLC0415 — one call per case

        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
        hours = None
        try:
            async with aiohttp.ClientSession() as session:
                hours = await baselines.fetch_hourly(
                    session, list(entries), now,
                    days=resident.USUAL_HOURS / 24)
        except Exception as exc:  # noqa: BLE001 — the recorder did not answer
            log.debug("hourly means for a case's usual range: %s", exc)
        try:
            states = await ha_data.entity_states(list(entries))
        except Exception as exc:  # noqa: BLE001 — Core did not answer
            log.debug("states for a case's usual range: %s", exc)
            states = {}
        judged = []
        for entity, entry in entries.items():
            state = states.get(entity)
            live, fresh = None, False
            if isinstance(state, dict):
                live = _as_number(state)
                # Judged in the band's own unit (#1901): a sensor whose
                # unit was changed since the band was measured is read in
                # the unit the band was built in.
                label = str((state.get("attributes") or {})
                            .get("unit_of_measurement") or "")
                entry = stop_watching_area._owner_baseline(entity, entry, label)
                if live is not None and entry.get("unit"):
                    live, _unit = numfmt.in_unit(
                        live, stop_watching_area._owner_unit(entity, label),
                        str(entry.get("unit")))
                changed = checks._util.parse_ts(state.get("last_changed"))
                fresh = (changed is not None
                         and now - changed <= resident.USUAL_FRESH_S)
            name = str((_NAMES.get(entity) or {}).get("name") or "")
            judged.append({
                "entity": entity, "baseline": entry,
                "name": name or House({"states": {}}).label(entity),
                "unit": str(entry.get("unit") or ""),
                "hours": (hours.get(entity) if isinstance(hours, dict)
                          else None),
                "live": live, "fresh": fresh})
        why, judged_case = resident.against_usual(case, judged, tz, now)
        if why and len(entries) < len(wanted):
            # A cited entity with no usable band of its own cannot be
            # judged, so the case is never refused on the others alone.
            return "", case
        return why, judged_case
    except Exception as exc:  # noqa: BLE001 — a gate, never the case
        log.debug("could not read a case against its usual range: %s", exc)
        return "", case


def _settled_devices() -> tuple[dict[str, str], dict[str, list[str]]]:
    """``({entity_id: what the owner said}, {entity_id: [its names]})`` for
    every entity of a device the household has settled (#1132): said to be
    finished with or broken (`corrections.known_faulty`), or Stop watching
    (an `exception:*` rule), on any card about any of its entities. "This
    sensor is broken" is about that sensor alone
    (`corrections.about_one_sensor`): the device's battery, link and other
    readings are still reported. Never a device with a pair
    `corrections.never_covered` names or one that lets water through
    (`budget_lane.moves_water`): a leak or smoke sensor, a lock, an alarm,
    a valve, a sprinkler zone or a protected entity is named whatever was
    said. The names are the entity's and, where the whole device is
    settled, its device's, as the last checks pass read them, less any that
    is also a room's."""
    said: dict[str, str] = {
        eid: reason for eid, reason in corrections.known_faulty().items()
        # A typed answer never sets aside a thing that keeps food, water or
        # the home safe (`corrections.food_floor`, #1656 review).
        if not (corrections.is_typed_reason(reason) and corrections.food_floor(
            eid, device_class=_device_class(eid),
            name=str((_NAMES.get(eid) or {}).get("name") or "")))}
    try:
        for eid, checks_off in facts_store.exception_map().items():
            if "*" in checks_off and eid not in said:
                said[eid] = "you asked brAIn to stop watching it"
    except Exception as exc:  # noqa: BLE001 — unread settles nothing
        log.debug("settled devices: %s", exc)
    by_device: dict[str, list[str]] = {}
    for eid, row in _NAMES.items():
        if row.get("device"):
            by_device.setdefault(str(row["device"]), []).append(eid)
    alone = {eid for eid, reason in said.items()
             if corrections.about_one_sensor(eid, reason)}
    for eid, reason in list(said.items()):
        if eid in alone:
            continue
        device = str((_NAMES.get(eid) or {}).get("device") or "")
        for other in by_device.get(device, ()):
            said.setdefault(other, reason)
            alone.discard(other)
    protected = automation_writer.protected_patterns()
    settled: dict[str, str] = {}
    for eid, reason in said.items():
        device = str((_NAMES.get(eid) or {}).get("device") or "")
        family = by_device.get(device, [eid]) if device else [eid]
        if any(corrections.never_covered(e, "resident",
                                         device_class=_device_class(e),
                                         protected=protected)
               or budget_lane.moves_water(
                   e, str((_NAMES.get(e) or {}).get("platform") or ""))
               for e in family):
            continue
        settled[eid] = reason
    rooms = {str(a).strip().lower()
             for a in (_FACTS_CTX.get("areas") or {}).values() if a}
    devices = _FACTS_CTX.get("devices") or {}
    names: dict[str, list[str]] = {}
    for eid in settled:
        row = _NAMES.get(eid) or {}
        own = [str(row.get("name") or "")]
        if eid not in alone:
            own.append(str(devices.get(
                str(row.get("device") or "").lower()) or ""))
        names[eid] = [n for n in own if n and n.strip().lower() not in rooms]
    return settled, names


def _act_of(row: dict, urgent: bool = False) -> str:
    """How soon a card wants a person to act (`answers.act_tier`, #1327),
    with the subject's own kind read here: food, water, heat or security is
    `corrections.record_floor`, the one reading of those four that brAIn's
    own record already keeps shown (#1320), over the row's entity and every
    item it names. Never raises: an unreadable row reads as its severity."""
    try:
        subjects = [str(row.get("entity_id") or "")]
        subjects += [str(i) for i in (row.get("items") or [])
                     if isinstance(i, str)]
        at_stake = any(corrections.record_floor(
            eid, device_class=_device_class(eid),
            name=str((_NAMES.get(eid) or {}).get("name") or ""))
            for eid in subjects if "." in eid
            and not importance.reads_an_amount(eid, _device_class(eid)))
        return answers_mod.act_tier(row, urgent, at_stake)
    except Exception as exc:  # noqa: BLE001 — a word on a card, never the list
        log.debug("could not weigh a card's stakes: %s", exc)
        return answers_mod.act_tier(row, urgent)


def _importance_of(row: dict) -> str:
    """What a card costs the household (`importance.class_of`, #1691):
    security, safety, a feature somebody uses, or cosmetic, from the
    producer and what each entity it is about IS (the registry's class;
    a food or water probe by `corrections.record_floor`). Never raises."""
    try:
        def food(eid: str) -> bool:
            name = str((_NAMES.get(eid) or {}).get("name") or "")
            return bool(eid.split(".", 1)[0] == "sensor"
                        and corrections.record_floor(eid, name=name))
        return importance.class_of(row, _device_class, food)
    except Exception as exc:  # noqa: BLE001 — a word on a card, never the list
        log.debug("could not weigh what a card costs: %s", exc)
        return "feature"


def _registry_answers(case: dict, subject: str = "") -> str:
    """What already answers a question an investigation would ask the
    owner — the entity's room, or the automation that does what it asks
    how to do — or "" (`house_book.registry_answers`, over the maps the
    last checks pass left)."""
    if str(case.get("kind") or "") != "question":
        return ""
    about = str(case.get("entity_id") or subject or "")
    dig = {"placed": [e for e, v in _NAMES.items() if v.get("area")],
           "names": {e: [v["name"]] for e, v in _NAMES.items()
                     if v.get("name")},
           "operated": _OPERATED,
           "scripted": _SCRIPTED,
           # What the house was already told: an earlier answer, a fact
           # filed under the thing (#697).
           "facts": house_book._fact_rows(),
           "areas": [{"name": v.get("area")} for v in _NAMES.values()
                     if v.get("area")]}
    for said in (case.get("claim"), case.get("text")):
        why = house_book.registry_answers(str(said or ""), about, dig)
        if why:
            return why
    return ""


def _as_number(state) -> float | None:
    try:
        value = float((state or {}).get("state"))
    except (TypeError, ValueError, AttributeError):
        return None
    return value if math.isfinite(value) else None


def _note_live_readings(snapshot: dict, driven: dict) -> None:
    house = House(snapshot)
    _DRIVEN_ALIASES.clear()
    _DRIVEN_ALIASES.update(resident.device_aliases(driven, house))
    watched: set[str] = set()
    for rules in driven.values():
        for rule in rules:
            for bound in ((rule.get("trigger_bounds") or [])
                          + (rule.get("condition_bounds") or [])):
                watched.add(bound["entity"])
                for key in ("above", "below"):
                    if isinstance(bound.get(key), str) and "." in bound[key]:
                        watched.add(bound[key])
    _LIVE_READINGS.clear()
    _LIVE_READINGS.update({e: _as_number(house.states.get(e))
                           for e in sorted(watched)})


def _mark_stale_settings(states: dict) -> int:
    """Mark the remembered facts that give a setting (`facts_store.
    SETTING_DOMAINS`: a helper's or a device's own figure) a value it does
    not read now, and unmark those that agree again
    (`facts_store.mark_stale_settings`), from these Home Assistant states
    (``{entity: state}``). Never raises; returns how many facts changed."""
    readings: dict = {}
    for eid, st in (states or {}).items():
        if str(eid).split(".", 1)[0] not in facts_store.SETTING_DOMAINS:
            continue
        value = _as_number(st)
        if value is None:
            continue
        attrs = (st or {}).get("attributes") or {}
        unit = str(attrs.get("unit_of_measurement") or "")
        readings[str(eid)] = {
            "value": value, "unit": unit,
            "reads": numfmt.reading(value, unit, house=False),
            "name": str(attrs.get("friendly_name") or "")}
    # And a fact filed under the device an automation switches (#2533):
    # the helper that automation holds it to is its set point, and the
    # sensor it compares is the one it uses. The sensors' units and names
    # come from a whole pass; the bus hands over one helper and reuses them.
    sensors = {str(eid): {
        "unit": str(((st or {}).get("attributes") or {})
                    .get("unit_of_measurement") or ""),
        "name": str(((st or {}).get("attributes") or {})
                    .get("friendly_name") or "")}
        for eid, st in (states or {}).items()
        if str(eid).startswith("sensor.")}
    if sensors:
        _SETTING_SENSORS.clear()
        _SETTING_SENSORS.update(sensors)
    devices = facts_store.settings_of_devices(_DRIVEN_BY)
    if not readings and not devices:
        return 0
    try:
        return facts_store.mark_stale_settings(
            readings, devices=devices, sensors=dict(_SETTING_SENSORS))
    except Exception as exc:  # noqa: BLE001 — a mark, never the caller
        log.debug("could not mark remembered settings: %s", exc)
        return 0


# The sensors' units and names as the last checks pass read them, for a
# setting the bus saw change (`_mark_stale_settings`).
_SETTING_SENSORS: dict[str, dict] = {}


def _note_live_reading(entity: str, new_state) -> None:
    """The bus's half: keep a watched reading current."""
    if entity in _LIVE_READINGS:
        _LIVE_READINGS[entity] = _as_number(new_state)


def _live_reading(entity: str) -> float | None:
    return _LIVE_READINGS.get(entity)


async def _never_dropped(signal: dict, case: dict) -> bool:
    """Whether a signal is one a look may never drop, by the predicates
    that already decide it: the never-ignore floors (`resident.never_ignore`:
    the safety lane's producers, a tripped detector, a protected entity),
    the safety lane's own trips (`_is_safety_signal`), the not-news floor
    (`resident.not_news_floor`: a leak or smoke sensor, a lock, an alarm, a
    critical row), and a reading past the freezing
    limit (`checks.baseline.crosses_safety_limit`, the test that lets a
    set-aside sensor through `_measurement_signals`), read for the signal's
    subject and the case's."""
    if (resident.never_ignore(signal)[0] or signals_in_area._is_safety_signal(signal)
            or resident.not_news_floor(signal)):
        return True
    subject = str(signal.get("subject") or "")
    ids = [e for e in dict.fromkeys(
        (subject, findings_store.case_subject(case, subject))) if e]
    if not ids:
        return False
    import ha_data  # noqa: PLC0415 — deferred, as every route that needs it
    try:
        store = await asyncio.to_thread(baselines.load)
        states = await ha_data.entity_states(ids)
    except Exception as exc:  # noqa: BLE001 — unread is not safe: keep it
        log.debug("could not read %s for the safety limit: %s", ids, exc)
        return True
    entities = (store or {}).get("entities") or {}
    return any(checks.baseline.crosses_safety_limit(
        states.get(e) or {}, entities.get(e) or {}) for e in ids)


def _unit_of(entity: str) -> str:
    """The unit an entity reports in (`_NAMES`), or ""."""
    return str((_NAMES.get(entity) or {}).get("unit") or "")


def _filed_rows(rows, created) -> list[dict]:
    """The rows of a pass that the store actually filed (`add_many`'s
    answer, matched by text): what a warning said is kept only once it
    was filed, never for a row the store turned away (#2412)."""
    keys = {findings_store.normalize(str(c.get("text") or ""))
            for c in created or () if isinstance(c, dict)}
    return [r for r in rows or () if isinstance(r, dict)
            and findings_store.normalize(str(r.get("text") or "")) in keys]


def _recorded_reading(entity: str) -> float | None:
    """An entity's last recorded reading: the live one where brAIn follows
    it, else the last checks pass's (`_READINGS`)."""
    value = _LIVE_READINGS.get(entity)
    return value if value is not None else _as_number(_READINGS.get(entity))


def _declared_unit(entity: str) -> str:
    """The unit a sensor itself declares, off its last recorded state, else
    `_unit_of`."""
    attrs = (_READINGS.get(entity) or {}).get("attributes") or {}
    return str(attrs.get("unit_of_measurement") or _unit_of(entity))


# The keys of a trigger that say WHEN it fires, beside the entity it reads.
_TRIGGER_TERMS = ("above", "below", "to", "from", "for", "at")


def _trigger_words(house: House, trig: dict) -> str:
    kind = shadow.kind_of(trig) or "trigger"
    refs = sorted(house.entity_refs(trig))
    names = sorted(house.label(e) for e in refs)
    # The unit a threshold is in (#2046): its one sensor's, when the state
    # rather than an attribute is read. "below 0" on a °F probe is not
    # freezing, and a bare number is read in whatever unit the reader
    # assumes.
    units = {str(((house.states.get(e) or {}).get("attributes") or {})
                 .get("unit_of_measurement") or "") for e in refs}
    unit = (units.pop() if len(units) == 1 and not trig.get("attribute")
            and not trig.get("value_template") else "")
    terms = []
    for key in _TRIGGER_TERMS:
        value = trig.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, (dict, list)):
            value = json.dumps(value, separators=(",", ":"))[:40]
        elif key in ("above", "below") and unit:
            value = numfmt.reading(value, unit)
        terms.append(f"{key} {value}")
    said = " ".join(bit for bit in (", ".join(names), " ".join(terms)) if bit)
    return f"{kind} {said}".strip()


def _controlled_by_map(snapshot: dict) -> dict[str, list[str]]:
    house = House(snapshot)
    out: dict[str, list[str]] = {}
    # Each automation's own state by its config id: when it last ran, and
    # whether it is switched off. Being able to switch a device is not
    # having switched it, and a row with no run on it read as a cause: an
    # automation months since its last run, and one switched off, were
    # offered as what "may have" turned a light on (#2532).
    ran: dict[str, str] = {}
    for eid, st in (house.states or {}).items():
        attrs = (st or {}).get("attributes") or {}
        if not str(eid).startswith("automation.") or not attrs.get("id"):
            continue
        when = actions.parse_when(attrs.get("last_triggered"))
        said = f"last ran {numfmt.day(when)}" if when else "has never run"
        if str((st or {}).get("state") or "") == "off":
            said += ", switched off"
        ran[str(attrs["id"])] = said
    for cfg in snapshot.get("automations") or []:
        if not isinstance(cfg, dict):
            continue
        name = str(cfg.get("alias") or cfg.get("id") or "").strip()[:80]
        if not name:
            continue
        acts: dict[str, set[str]] = {}
        for call in shadow.would_do(cfg):
            verb = str(call.get("service") or "").split(".", 1)[-1]
            for eid in call.get("entity_id") or []:
                acts.setdefault(str(eid), set()).add(verb)
        if not acts:
            continue
        triggers = [_trigger_words(house, t) for t in shadow.triggers_of(cfg)]
        conditions = cfg.get("conditions", cfg.get("condition"))
        watched = sorted(house.label(e) for e in house.entity_refs(
            conditions or [])) if conditions else []
        when = "; ".join(t for t in triggers if t)[:240]
        for eid, verbs in acts.items():
            row = f"automation “{name}” ({', '.join(sorted(verbs))})"
            if ran.get(str(cfg.get("id") or "")):
                row += f" — {ran[str(cfg.get('id'))]}"
            if when:
                row += f" — triggered by {when}"
            if watched:
                row += f" — only if {', '.join(watched)[:160]} allow"
            rows = out.setdefault(eid, [])
            if row not in rows and len(rows) < CONTROLLED_BY_PER_ENTITY:
                rows.append(row)
    return out


def _controlled_by_rows(entities) -> list[str]:
    """One line per automation that switches one of these entities — or
    the device one of them sits on — and what its sensors read now."""
    rows: list[str] = []
    wanted: list[str] = []
    for eid in entities or ():
        for one in (str(eid), _DRIVEN_ALIASES.get(str(eid), "")):
            if one and one not in wanted:
                wanted.append(one)
    for eid in wanted:
        name = (_NAMES.get(eid) or {}).get("name") or ""
        label = f"{eid} ({name})" if name and name != eid else eid
        for how in _CONTROLLED_BY.get(eid) or []:
            rows.append(f"{label}: {how}")
        bounds = [b for r in _DRIVEN_BY.get(eid) or () if r.get("starts")
                  for b in ((r.get("trigger_bounds") or [])
                            + (r.get("condition_bounds") or []))]
        now = sorted({b["entity"] for b in bounds
                      if _LIVE_READINGS.get(b["entity"]) is not None})
        if now:
            # In the sensor's own unit, and the house's for a temperature
            # (#1901): the bound it is waiting on is in the sensor's.
            rows.append(f"{label}: what starts it reads now — " + ", ".join(
                f"{e} " + numfmt.reading(_LIVE_READINGS[e], (
                    _NAMES.get(e) or {}).get("unit")) for e in now[:4]))
        # The helper a bound holds that reading to IS the device's set
        # point (#2533): a remembered figure for it is what it was when
        # somebody said it, and this is what it is.
        held_to = sorted({b[key] for b in bounds for key in ("above", "below")
                          if isinstance(b.get(key), str) and "." in b[key]
                          and _LIVE_READINGS.get(b[key]) is not None})
        if held_to:
            rows.append(f"{label}: its set point now — " + ", ".join(
                f"{e} " + numfmt.reading(_LIVE_READINGS[e], (
                    _NAMES.get(e) or {}).get("unit")) for e in held_to[:3]))
        # And a probe on a device of its own, told what it is held to: the
        # rows above are said of the plug, which its signal does not name.
        for how in (_HELD_TO.get(eid) or ())[:CONTROLLED_BY_PER_ENTITY]:
            limit = shadow.limit(how["limit"], signals_in_area._reading_now)
            if limit is None or any(a in wanted for a in how["acts"]):
                continue
            off = (findings_store.LIVE_STATES.get(how["rule"]) or {}
                   ).get("state") == "off"
            rows.append(
                f"{label}: automation “{how['alias']}” switches "
                f"{', '.join(how['acts'][:3])} when this reads "
                f"{numfmt.reading(limit, _unit_of(eid))}"
                + (f" ({how['limit']}, now)"
                   if isinstance(how["limit"], str) and "." in how["limit"]
                   and shadow.limit(how["limit"], lambda _e: None) is None
                   else "") + (", and is switched off" if off else ""))
    return rows


# At most one line per signal in half a batch: the first look is cheap.
IDENTITY_ROWS_MAX = signals.MAX_BATCH // 2


def _identity_rows(entities) -> list[str]:
    """One line per entity saying what the registry says it is (#2411):
    the device's model and maker, the integration, its room (and that the
    room is outdoors) and its labels. Off the last checks pass, never a
    fetch; an entity nothing is known about has no line."""
    import thermal  # noqa: PLC0415 — panel-local, as checks/thermal.py

    rows: list[str] = []
    for eid in dict.fromkeys(str(e) for e in entities or ()):
        if len(rows) >= IDENTITY_ROWS_MAX:
            break
        row = _NAMES.get(eid) or {}
        dev = _DEVICES.get(_DEVICE_OF.get(eid) or "") or {}
        bits = []
        if dev.get("said"):
            bits.append(f"the registry says it is {dev['said']}")
        if row.get("platform"):
            bits.append(f"reports through the {row['platform']} integration")
        area = str(row.get("area") or "")
        if area:
            outdoors = thermal._area_is_outdoors(area)  # noqa: SLF001
            bits.append(f"placed in the {area}"
                        + (" (outdoors)" if outdoors else ""))
        if row.get("class"):
            bits.append(f"Home Assistant class {row['class']}")
        if row.get("labels"):
            bits.append("labelled " + ", ".join(row["labels"][:4]))
        if not bits:
            continue
        name = str(row.get("name") or "")
        label = f"{eid} ({name})" if name and name != eid else eid
        rows.append(f"{label}: " + "; ".join(bits))
    return rows


def _weather_line(entities, now: float) -> str:
    """The rain an outdoor soil reading among these follows, or "" (#2411):
    `_soil_after_rain`'s sentence, the one `base.unusual` gives."""
    rained = resident_look_area._soil_after_rain(now)
    for eid in entities or ():
        if rained.get(str(eid)):
            return rained[str(eid)][:1].upper() + rained[str(eid)][1:] + "."
    return ""


def _uses(entity: str) -> list[str]:
    """What names this entity, or another of its device."""
    dev = _DEVICE_OF.get(entity)
    return [u for eid, users in dict(_USED_BY).items() for u in users
            if eid == entity or dev and _DEVICE_OF.get(eid) == dev]


def _used_by_rows(entities) -> list[str]:
    """One line per entity something depends on, naming what does."""
    rows: list[str] = []
    for eid in entities or ():
        users = _USED_BY.get(str(eid))
        if not users:
            continue
        name = (_NAMES.get(str(eid)) or {}).get("name") or ""
        label = f"{eid} ({name})" if name and name != eid else str(eid)
        rows.append(f"{label}: used by " + ", ".join(users))
    return rows


def _subject_names(entities) -> str:
    """The friendly names of these entities, as a retrieval query: a fact
    a person typed says "the Wemo Mini drives the crawl-space fan", in
    words, and is filed under no entity id a tagger could find in it."""
    names = []
    for eid in entities or ():
        name = (_NAMES.get(str(eid)) or {}).get("name") or ""
        if name and name != eid and name not in names:
            names.append(name)
    return " ".join(names)


def _entity_names_in(*texts: str) -> dict[str, dict]:
    """The names for every known entity id mentioned in these strings."""
    out: dict[str, dict] = {}
    for text in texts:
        for m in _ENTITY_IN_TEXT_RE.finditer(str(text or "")):
            eid = m.group(0)
            row = _NAMES.get(eid)
            if row is not None:
                out[eid] = row
    return out
