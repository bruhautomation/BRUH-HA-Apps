"""Device and sensor checks.

The physical half of the house: what has gone quiet, what is running on a
dying battery, what is reading a number no sensor should read, what has sat
on exactly one value for a week, and what belongs to an integration that is
no longer there.
"""
from __future__ import annotations

import math
import re

import left_out
import numfmt

from ._batteries import (BATTERY_LOW_PCT, _is_battery, _is_low_battery_flag,
                         battery_low, battery_type, rechargeable)
from . import _gone, _gone_words
from ._registry_facts import (FEATURE_PLATFORMS,
                              SELF_PLATFORMS, SETTINGS_CATEGORIES,
                              entry_not_loaded as _entry_not_loaded,
                              is_node_status)
from ._util import (MEASURED_UNAVAILABLE_DAYS, SOFTWARE_DOMAINS, House,
                    after_restart, age_days, counted_names, domain_of,
                    entity_list, evidence_for,
                    explained_range, join_names, num, parse_ts,
                    spell_integration, when)

UNAVAILABLE_DAYS = 1.0
FROZEN_DAYS = 7
FROZEN_MIN_DAYS = 5
# **A sensor with no `device_class` is not making a measurement claim, and
# that is where every false frozen row came from.** The scorecard read 0
# confirmed against 6 marked Wrong with ten more filed in the same pass —
# the tab saying this rule is wrong about this house, which is exactly what
# `dev.implausible` looked like before the hot-sensor gate, and the same
# failure the check catalog opens by naming.
#
# `state_class: measurement` is already required (the snapshot only fetches
# statistics for those), and it is not enough: an integration sets it on a
# great many numbers that are not measurements of anything that varies — a
# fixed tariff, a rated capacity, a configured current limit, a nameplate
# figure, a count of devices on a hub, a vendor index. Each of those reads
# exactly one value for a week because that is what it IS, and "a real
# sensor moves" is a true sentence about the wrong kind of number.
#
# What those have in common is that nothing declares what kind of quantity
# they are. A stuck thermometer carries `temperature`, a stuck plug carries
# `power`, a stuck barometer carries `pressure` — every case this check is
# for names its own class — so requiring one keeps the whole point and
# drops the rest. It is a guess made in the direction where being wrong is
# cheap, which is `measures_something_hot`'s trade: a missed stuck sensor
# costs one finding nobody got, a false one costs the list.
#
# `monetary` is named as well because a fixed tariff carries it and sits
# still for years, and `aqi`/`enum` because neither is a continuous
# quantity. `battery` and `signal_strength` were already out.
#
# `duration` is the one the first cut missed, and it is the clearest case
# in the set: a duration is a SPAN, and the spans a house publishes are
# almost all either configured or last-measured. A button's hold time, a
# timer's length, how long the last run took, a track's length — each
# reads one value until somebody changes it or runs the thing again,
# which on anything used occasionally is weeks. It reached the list the
# way `temperature`'s ambient gap did: a real house, a real row, and a
# sensor that was working exactly as intended.
FROZEN_SKIP_CLASSES = frozenset({
    "battery", "signal_strength", "monetary", "enum", "aqi",
    "timestamp", "date", "duration",
})
# A device class says what is measured, not that it is MEASURED. An
# estimate integration publishes one figure for a current or a power by
# design — the plug's rated draw, a figure somebody typed in — under the
# same class a real meter carries, and rewrites the state every day with
# the same number, so it reads exactly like a sensor stuck on its last
# value. What gives it away is that it says so: the name calls it an
# estimate, a nominal or rated figure, or the integration reports a fixed
# calculation. Whole words only, so a name that merely contains one is
# not read as one. A name gate, made in the direction FROZEN_SKIP_CLASSES
# makes its own: a stuck sensor called "estimated" costs one finding.
FIXED_FIGURE_WORDS = frozenset({"estimate", "estimated", "nominal", "rated",
                                "assumed", "configured"})
FIXED_MODE_ATTRS = ("calculation_mode", "strategy")


def states_a_fixed_figure(house: House, eid: str, attrs: dict) -> bool:
    """Whether a reading says it is an estimate or a set figure, not a meter."""
    reg = house.registry.get(eid) or {}
    names = (attrs.get("friendly_name"), reg.get("name"),
             reg.get("original_name"), eid.split(".", 1)[-1])
    for name in names:
        words = set(re.split(r"[^a-z0-9]+", str(name or "").lower()))
        if words & FIXED_FIGURE_WORDS:
            return True
    return any(str(attrs.get(key) or "").lower() == "fixed"
               for key in FIXED_MODE_ATTRS)


# A battery's voltage, or any low DC voltage, sits still by design. A cell
# reported at 0.1 V resolution reads 1.3 V for weeks while it discharges
# underneath that step, and a regulated 5 V or 12 V supply rail reads one
# value because regulating it is its whole job. What `dev.frozen` is for on
# a voltage sensor is mains: a supply that wanders by volts every hour and
# has stopped wandering. So a voltage reads as a battery's — and is skipped —
# when its name says battery or cell, when its device also reports a battery
# level, or when it is a DC level under `DC_VOLTAGE_MAX` (mains is 100 V and
# up everywhere). The cheap direction: a stuck 3 V probe costs one finding
# nobody got, and "this battery sensor is broken" on a healthy one costs the
# list, which is what a real house marked Not a problem on two siblings.
DC_VOLTAGE_MAX = 15.0
BATTERY_VOLTAGE_WORDS = frozenset({"battery", "batt", "cell", "vbat"})


def reads_a_battery_voltage(house: House, eid: str, attrs: dict) -> bool:
    reg = house.registry.get(eid) or {}
    for name in (attrs.get("friendly_name"), reg.get("name"),
                 reg.get("original_name"), eid.split(".", 1)[-1]):
        words = set(re.split(r"[^a-z0-9]+", str(name or "").lower()))
        if words & BATTERY_VOLTAGE_WORDS:
            return True
    dev_id = reg.get("device_id")
    if dev_id:
        for row in house.entities:
            if row.get("device_id") != dev_id or row.get("entity_id") == eid:
                continue
            other = house.states.get(row.get("entity_id") or "") or {}
            if (other.get("attributes") or {}).get("device_class") == "battery":
                return True
    value = num((house.states.get(eid) or {}).get("state"))
    unit = str(attrs.get("unit_of_measurement") or "").strip()
    if value is not None and unit in ("V", "mV"):
        volts = value / 1000.0 if unit == "mV" else value
        if abs(volts) < DC_VOLTAGE_MAX:
            return True
    return False


# And a cap, for `base.unusual`'s reason. More than a handful of sensors
# frozen at once is not a house with a handful of broken sensors — it is
# this rule having stopped describing the house (a recorder purge, an
# integration reloaded, a statistics backfill), and fifty rows would be
# reporting the measurement rather than the home.
FROZEN_MAX_ROWS = 5

# Sane physical ranges by device class and unit. A reading outside these is
# a broken sensor, not a hot day.
#
# **The temperature bounds are an AMBIENT range, and `device_class:
# temperature` does not mean ambient.** That gap fired this check on
# healthy houses for its whole life: a 3D printer reported its bed at
# 65°C and its nozzle at 220°C, and brAIn filed four `serious`-looking
# rows saying a temperature sensor cannot read outside -40–60°C. It can;
# that one measures a heater. So do an oven, a kettle, a sous-vide, a
# boiler flow pipe, a CPU, a water tank and a pizza stone. The producer
# scorecard is what caught it — 0 confirmed against 2 marked Wrong,
# which is the tab saying this rule is wrong about this house — and it
# is the exact failure the check catalog opens by naming: a check that
# fires on a healthy house is worse than no check, because it is the one
# a person learns to ignore first.
#
# So the ambient range is applied only where the sensor is plausibly
# measuring room air, and `_MEASURES_SOMETHING_HOT` is the gate. It is a
# name gate, which is a guess, and it is made in the direction where
# being wrong is cheap — the same trade `chore.waiting` writes down for
# the same reason. A missed implausible reading costs one finding nobody
# got; a false one costs the list.
_RANGES = {
    ("temperature", "°C"): (-40.0, 60.0),
    ("temperature", "°F"): (-40.0, 140.0),
    ("humidity", "%"): (0.0, 100.0),
    ("battery", "%"): (0.0, 100.0),
    ("illuminance", "lx"): (0.0, 200000.0),
    # Station pressure, not sea-level: 775 hPa is an ordinary day in Bogotá
    # and 600 hPa a mountain hut. A dead sensor's 0 or 300 is still below.
    ("pressure", "hPa"): (500.0, 1100.0),
    ("pressure", "mbar"): (500.0, 1100.0),
}


# Words that mean "this is not the temperature of a room". Matched on the
# entity id and on the friendly name, as whole words where a bare one
# would be too eager: `bed` is a hotend's build plate and also a bedroom,
# so it is only read as hot beside a printer word. Deliberately long and
# deliberately incomplete — every entry is a class of device that really
# does live outside -40–60°C, and anything missed simply goes back to
# being checked as if it were a room, which is where it started.
_HOT_WORDS = frozenset("""
nozzle extruder hotend hot_end heatbreak heatsink heat_sink
oven grill griddle bbq barbecue smoker fryer hob stove burner kettle
boiler flue exhaust chimney furnace radiator manifold
flow return coolant condenser compressor refrigerant superheat
processor
engine motor inverter transformer inlet outlet
sauna steam hot_water hotwater dhw cylinder immersion
sous_vide sousvide probe meat roast food griddle
tank kiln soldering iron laser
""".split())
# A computer's own parts: its chips, its drives. A subset of the words
# above, named apart because `base.unusual` asks it — a processor's
# temperature follows its load, never the hour of the house's week.
_COMPUTER_WORDS = frozenset("""
cpu gpu chip core soc die vrm nvme ssd drive disk
hdd sata composite pkg x86 chipset apu dimm mainboard motherboard
processor package cputemp coretemp k10temp acpitz tctl tdie pch
""".split())
_HOT_WORDS = _HOT_WORDS | _COMPUTER_WORDS
# `bed`, `chamber`, `plate` and `tool` are only hot next to one of these
# — a heated bed is a printer's, a chamber is its enclosure and `tool0`
# is OctoPrint's name for the hotend, while a bedroom sensor and a
# chamber thermostat are ordinary rooms.
_HOT_WHEN_PAIRED = frozenset({"bed", "chamber", "plate", "platform", "tool"})
_PAIR_WORDS = frozenset({"printer", "print", "3d", "bambu", "prusa", "ender",
                         "creality", "voron", "klipper", "octoprint",
                         "anycubic", "elegoo", "filament", "extruder",
                         "nozzle", "hotend", "kiln", "moonraker",
                         "prusalink", "mainsail", "fluidd"})

# The integration that provides a reading is a fact, not a guess from its
# name: every temperature a printer integration publishes is a heater's or
# its enclosure's, and every one a system monitor publishes is a chip's or
# a drive's. Read before the name — the printer word on a Bambu Lab
# reading is on the DEVICE ("P1S"), never on "Bed temperature", which is
# how a working printer was filed as impossible three times.
PRINTER_PLATFORMS = frozenset({
    "octoprint", "prusalink", "bambu_lab", "moonraker", "klipper",
    "elegoo_printer", "anycubic_cloud", "creality_cloud", "duet3d",
    # BRUH Bambu Studio's own integration: a status and two heaters per
    # printer, and nothing on it is a room.
    "bruh_bambu",
})
COMPUTER_PLATFORMS = frozenset({
    "systemmonitor", "glances", "hddtemp", "openhardwaremonitor",
    "librehardwaremonitor", "proxmoxve", "synology_dsm", "qnap", "unraid",
    "truenas", "netdata", "hp_ilo", "scrutiny",
})
HOT_PLATFORMS = PRINTER_PLATFORMS | COMPUTER_PLATFORMS
# What a DEVICE's own name, model or maker may add. Narrower than the
# entity's words on purpose: a thermostatic radiator valve reads the room
# it sits in, so "radiator" on the device says nothing about the reading,
# while a reading on a printer or a computer is a heater's or a chip's.
_HOT_DEVICE_WORDS = _PAIR_WORDS | frozenset({
    "computer", "server", "nas", "synology", "qnap", "unraid", "truenas",
    "proxmox", "raspberry", "nuc", "pc", "laptop", "desktop", "cpu", "gpu"})


def _words(*parts: str) -> set[str]:
    out: set[str] = set()
    for part in parts:
        for word in str(part or "").lower().replace(".", " ").replace(
                "-", " ").replace("_", " ").split():
            out.add(word)
            out.add(word.strip("0123456789"))
    return {w for w in out if w}


def _hot_by_name(eid: str, name: str, device_names=()) -> bool:
    words = _words(eid, name)
    if words & _HOT_WORDS:
        return True
    device = _words(*device_names)
    if device & _HOT_DEVICE_WORDS:
        return True
    return bool(words & _HOT_WHEN_PAIRED and (words | device) & _PAIR_WORDS)


# A setpoint is what somebody asked a heater for, not what anything reads:
# a printer reports the nozzle temperature it was told to reach, and 220 °C
# is a request, never an impossible reading. Whole words only, so a name
# that happens to contain one ("Targetedhall") is still a reading.
SETPOINT_WORDS = frozenset({"target", "setpoint", "setpoints"})


def is_setpoint(house, eid: str, st: dict | None = None) -> bool:
    """Whether this entity reports a target somebody chose, not a reading.

    Shared by `dev.implausible` and `base.unusual` (through
    `not_a_house_reading`), so the two cannot disagree about which numbers
    are requests rather than measurements.
    """
    st = st if st is not None else (
        (house.states.get(eid) if house is not None else None) or {})
    attrs = (st or {}).get("attributes") or {}
    reg = (house.registry.get(eid) if house is not None else None) or {}
    for name in (attrs.get("friendly_name"), reg.get("name"),
                 reg.get("original_name"), eid.split(".", 1)[-1]):
        words = [w for w in re.split(r"[^a-z0-9]+", str(name or "").lower())
                 if w]
        if set(words) & SETPOINT_WORDS or "set point" in " ".join(words):
            return True
    return False


def _platform_key(platform: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(platform or "").lower())


_PRINTER_KEYS = frozenset(_platform_key(p) for p in PRINTER_PLATFORMS)
_COMPUTER_KEYS = frozenset(_platform_key(p) for p in COMPUTER_PLATFORMS)
# The words an integration's own name may carry. Narrower than the
# entity's: `google_drive` is not a disk and `bruh_print` is a label
# printer, so only words that name a chip or a 3D printer's software count.
_PLATFORM_COMPUTER_WORDS = frozenset({
    "cpu", "gpu", "processor", "soc", "coretemp", "cputemp", "k10temp",
    "hwmon", "hardware"})
_PLATFORM_PRINTER_WORDS = _PAIR_WORDS - {"print", "3d", "filament"}


def platform_machine(platform: str) -> str:
    """``"printer"``, ``"computer"`` or "" for a providing integration.

    Read however it is spelled — `system_monitor` and `systemmonitor` are
    one integration to a person, and a custom one or a fork spells it its
    own way — and an integration whose OWN name says cpu, processor or a
    printer word (`rpi_cpu_temp`, `klipper_monitor`) is that machine's.
    """
    key = _platform_key(platform)
    if not key:
        return ""
    if key in _PRINTER_KEYS:
        return "printer"
    if key in _COMPUTER_KEYS:
        return "computer"
    words = _words(platform)
    if words & _PLATFORM_PRINTER_WORDS:
        return "printer"
    if words & _PLATFORM_COMPUTER_WORDS:
        return "computer"
    return ""


def machine_of(house, eid: str) -> str:
    """``"printer"``, ``"computer"`` or "" — what the REGISTRIES say this
    entity is part of, before any word on the entity or a model's reading.

    One classification for `dev.implausible`'s hot gate, `printer_heater`,
    `computer_temperature` and so `base.unusual`: the providing integration
    first, then the integrations of the other entities on the same device
    (a bridged sensor on a printer's device), then the device's own name,
    model and maker. These are facts about the hardware, so they answer
    before `world_model`, whose reading is a guess from a name.
    """
    if house is None:
        return ""
    platform, device_names = heat_context(house, eid)
    own = platform_machine(platform)
    if own:
        return own
    device = (house.registry.get(eid) or {}).get("device_id")
    if device:
        others = {platform_machine(str(
            (house.registry.get(o) or {}).get("platform") or ""))
            for o in house.siblings(eid)}
        if "printer" in others:
            return "printer"
        if "computer" in others:
            return "computer"
    words = _words(*device_names)
    if words & _PAIR_WORDS:
        return "printer"
    if words & (_HOT_DEVICE_WORDS - _PAIR_WORDS):
        return "computer"
    return ""


def heat_context(house, eid: str) -> tuple[str, tuple[str, ...]]:
    """The providing platform and the device's own names, for the gate.

    ``house`` is a `House` (or None, which is no context and the gate
    reading the entity's own words exactly as it always did).
    """
    if house is None:
        return "", ()
    reg = house.registry.get(eid) or {}
    dev = house.device_of(eid) or {}
    names = tuple(str(dev.get(k) or "") for k in
                  ("name_by_user", "name", "model", "manufacturer")
                  if dev.get(k))
    return str(reg.get("platform") or ""), names


# What the registry says a reading IS for. A temperature its integration
# files as `diagnostic` is the device's own: a plug's relay, a hub's board,
# a light's driver, a printer's mainboard, a computer's chip. That is a
# claim the integration makes about the entity, not a guess from its name,
# and none of those is the air of a room.
OWN_DEVICE_CATEGORIES = frozenset({"diagnostic"})


def reads_its_own_device(house, eid: str) -> bool:
    """Whether the registry files this reading as the device's own."""
    if house is None or not eid:
        return False
    reg = house.registry.get(eid) or {}
    return str(reg.get("entity_category") or "") in OWN_DEVICE_CATEGORIES


def measures_something_hot(eid: str, name: str, world=None,
                           house=None) -> bool:
    """Whether this sensor plainly measures something other than room air.

    Public because `base.unusual` stands down for what `dev.implausible`
    claims, and the two have to agree about which sensors those are —
    the same reason `out_of_range` is shared and `_zwave_dead_devices`
    is.

    ``house`` adds what the registries know: the providing integration,
    which answers first (a printer's or a system monitor's temperature is
    never room air, whatever a reading says), and the device's names,
    which the word list reads beside the entity's own.

    `world` is the snapshot's entity readings (`world_model`): a
    confident reading of `heater` or `room_air` answers in any language,
    and the word list above answers whenever there is no reading or it
    was unsure — which is exactly how this answered before.
    """
    import world_model  # noqa: PLC0415 — panel-local, a leaf

    platform, device_names = heat_context(house, eid)
    if platform in HOT_PLATFORMS or machine_of(house, eid):
        return True
    if reads_its_own_device(house, eid):
        return True
    return world_model.measures_heat(
        world, eid, lambda: _hot_by_name(eid, name, device_names))


def computer_temperature(house, eid: str) -> bool:
    """Whether this temperature is a computer's chip or drive.

    The providing integration first (a system monitor's temperatures are
    all a chip's or a drive's), then the chip and drive words on the
    entity, or a computer word on its device. A confident `world_model`
    reading of room air answers no, as it does for the hot gate.
    """
    st = house.states.get(eid) or {}
    attrs = st.get("attributes") or {}
    if str(attrs.get("device_class") or "") != "temperature":
        return False
    name = str(attrs.get("friendly_name") or "")
    machine = machine_of(house, eid)
    if machine:
        return machine == "computer"
    if not measures_something_hot(eid, name, house.world, house):
        return False
    return bool(_words(eid, name) & _COMPUTER_WORDS)


def printer_heater(house, eid: str) -> bool:
    """Whether this temperature is a 3D printer's heater or enclosure.

    A heater (`measures_something_hot`) on a printer: the providing
    integration is a printer's, or a printer word is on the entity or its
    device. Shared by `base.unusual`, which leaves these to
    `base.heater_idle`, and that check, which judges them by whether the
    printer is printing — the one thing an hour-of-the-week band cannot see.
    """
    st = house.states.get(eid) or {}
    attrs = st.get("attributes") or {}
    if str(attrs.get("device_class") or "") != "temperature":
        return False
    name = str(attrs.get("friendly_name") or "")
    machine = machine_of(house, eid)
    if machine:
        return machine == "printer"
    if not measures_something_hot(eid, name, house.world, house):
        return False
    return bool(_words(eid, name) & _PAIR_WORDS)


# brAIn's own integration. Its entities are readings ABOUT this add-on — the
# usage figures, the health verdict, the open-findings count — and the
# device checks reported them as hardware: "brAIn Usage Limits has been
# unavailable for more than a day — check its power and its connection
# (batteries, Wi-Fi, the hub it pairs through)", on the day the usage
# tracker was stuck. The batteries advice is wrong for a sensor with no
# batteries, and the fault it was about is `health.py`'s to report, which
# it does with the switch named. A check that files a finding about the
# add-on's own sensor is the add-on filing a bug report against itself
# under somebody else's remedy.


def _live_hardware(house: House):
    for eid, st in house.states.items():
        if domain_of(eid) in SOFTWARE_DOMAINS:
            continue
        if not house.enabled(eid):
            continue
        if (house.registry.get(eid) or {}).get("platform") in SELF_PLATFORMS:
            continue
        yield eid, st


def _zwave_dead_nodes(house: House) -> list[dict]:
    """Every device whose Z-Wave node status sensor reads `dead`.

    Both the device id and the **sensor that said so**, because two
    different callers need two different halves of the same answer:
    ``dev.unavailable`` and ``dev.zwave_dead`` want the device, and
    ``panel/healing.py`` wants an entity to ping. Computing it twice is
    how they would come to disagree about which box this is.
    """
    out: list[dict] = []
    for eid, st in sorted(house.states.items()):
        if not is_node_status(eid, house.registry.get(eid) or {}):
            continue
        if str(st.get("state") or "").lower() != "dead":
            continue
        dev = house.device_of(eid)
        if dev:
            out.append({"device_id": dev["id"], "entity_id": eid,
                        "name": house.device_name(dev)})
    return out


def _zwave_dead_devices(house: House) -> set[str]:
    """Device ids whose Z-Wave node status sensor reads `dead`."""
    return {n["device_id"] for n in _zwave_dead_nodes(house)}


def zwave_dead_nodes(snap: dict) -> list[dict]:
    """The public door onto the same answer, for `panel/healing.py`."""
    return _zwave_dead_nodes(House(snap))


# ---------------------------------------------------------------------------
# dev.unavailable — grouped by device, or a dead hub files forty rows
# ---------------------------------------------------------------------------

def _restart_note(house: House, eid: str) -> str:
    """A sentence when the drop came right after Home Assistant started.

    Said in the detail and never the text — the text is what the store
    dedupes on — and only when a start is on record within
    `RESTART_WINDOW_S` before the change: a device that did not come back
    from a restart is usually its integration, not its batteries, and a
    card that does not mention the restart sends somebody to the wrong
    end of the house.
    """
    if after_restart(house.snap, _gone.since(house, eid)) is None:
        return ""
    return (" It went unavailable right after Home Assistant restarted, so "
            "what it reports through may not have come back from the "
            "restart: reloading that in Settings > Devices & services is the "
            "first thing to try.")


# An entity whose state is computed from other entities rather than read off
# a device. A light group goes unavailable when every light in it does; a
# template sensor when what it reads does. Its own row is the same fault said
# again, under a remedy ("check its power, reload its integration") that
# points at the helper rather than at the hardware behind it.
DERIVED_PLATFORMS = frozenset({
    "group", "template", "min_max", "switch_as_x", "derivative",
    "integration", "statistics", "threshold", "trend", "filter",
    "utility_meter", "combine", "mold_indicator", "bayesian", "compensation",
})
# A config entry in one of these states is an integration that did not set
# up, and every entity it provides is unavailable because of that one fact.
# `sys.entry_failed` reports it, naming the integration and its error; a row
# per device here is the same fault said once per device under a remedy
# (batteries, Wi-Fi) that cannot reach it. An entry somebody unloaded is a
# decision, and not news either.


def _down(st: dict | None) -> bool:
    return bool(st) and st.get("state") == "unavailable"


def _members(house: House, eid: str) -> list[str]:
    """The entities a group names, when its state still carries them."""
    raw = ((house.states.get(eid) or {}).get("attributes") or {}).get(
        "entity_id")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [m for m in raw if isinstance(m, str) and "." in m and m != eid]


# Attributes an integration writes on a device's entity while the device is
# out of contact, whatever words its state is in (#1337).
OFFLINE_ATTRIBUTES = ("offline_since", "offline_reason")


def _device_says_offline(house: House, dev_id: str) -> bool:
    """Whether the device's own entities say it is out of contact.

    Read from structure, never from a state's words: a primary
    `binary_sensor` of class `connectivity` reading off, or any entity of
    the device carrying `OFFLINE_ATTRIBUTES` (a cloud appliance's status
    sensor stays available to say "offline" with the reason beside it).
    A settings entity's view (a diagnostic "cloud" link) is not the
    device's, the same split `_device_answers` makes.
    """
    for row in house.entities:
        if row.get("device_id") != dev_id or row.get("disabled_by"):
            continue
        st = house.states.get(row.get("entity_id") or "") or {}
        attrs = st.get("attributes") or {}
        if any(attrs.get(key) for key in OFFLINE_ATTRIBUTES):
            return True
        if str(row.get("entity_category") or "") in SETTINGS_CATEGORIES:
            continue
        cls = str(attrs.get("device_class") or row.get("device_class")
                  or row.get("original_device_class") or "")
        if (domain_of(str(row.get("entity_id") or "")) == "binary_sensor"
                and cls == "connectivity" and st.get("state") == "off"):
            return True
    return False


def _device_answers(house: House, dev_id: str) -> bool:
    """Whether a primary entity on this device still reports a state.

    A device that has gone away takes every entity with it. One whose
    light still answers while its "cloud" sensor does not has not gone
    anywhere, and "check its power and its connection" is the wrong fix
    for it. One whose own entities say it is out of contact
    (`_device_says_offline`) is not answering, however many of them keep
    a last-known state, and its controls being unavailable is that.
    """
    if _device_says_offline(house, dev_id):
        return False
    for row in house.entities:
        if row.get("device_id") != dev_id or row.get("disabled_by"):
            continue
        if str(row.get("entity_category") or "") in SETTINGS_CATEGORIES:
            continue
        st = house.states.get(row.get("entity_id") or "")
        if st and st.get("state") not in ("unavailable", "unknown", None):
            return True
    return False


def unavailable(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    # The card each entity already has: a card keeps its lead, whose name is
    # in its text, or a restart's new stamps would make it a second one.
    cards = (snap.get("cards") or {}).get("check:dev.unavailable") or {}
    # A node the Z-Wave controller has declared dead is dev.zwave_dead's
    # row, with a mesh fix on it. Reporting the same box twice under two
    # different fixes is how a list stops being read.
    dead_devices = _zwave_dead_devices(house)
    # A Wi-Fi client UniFi still holds while its entities are gone is
    # `net.wifi_hung`'s row (named by its access point), and a Zigbee
    # device gone quiet is `net.silent`'s or `dev.zha_unseen`'s —
    # the same box under one fix, never two.
    from . import network  # noqa: PLC0415 — network imports this module
    claimed = (network.wifi_hung_devices(house, now)
               | network.zigbee_quiet_devices(house, now)
               # and one somebody left out of such a card, for that outage.
               | left_out.outage_devices(house, now))
    by_device: dict[str, list[tuple[str, float]]] = {}
    loose: list[tuple[str, float]] = []
    derived: list[tuple[str, float]] = []
    # Every entity a finding names this pass — a row filed below, or
    # another check's row about it (a dead node, a dropped client, an
    # integration that did not set up, a leftover). A helper built on one
    # of these is that fault said again; on anything else it is not
    # (`_derived_rows`).
    covered: set[str] = set()
    # While the household's record stands this check down (#1078), a device
    # is filed only when the stretch itself is the measurement: at least
    # `MEASURED_UNAVAILABLE_DAYS` offline. A remote that sleeps, a lamp
    # switched off at the wall for an evening, is a day or two.
    stood = house.stand_down("dev.unavailable", now)
    for eid, st in _live_hardware(house):
        if st.get("state") != "unavailable":
            continue
        # When its stretch really began, not when Home Assistant last
        # started (`_gone`).
        age = age_days(_gone.since(house, eid), now)
        if age is None or age < UNAVAILABLE_DAYS:
            continue
        if (stood and age < MEASURED_UNAVAILABLE_DAYS
                and not house._never_covered(eid, "dev.unavailable")):
            house.gave_up("dev.unavailable", [{"entity_id": eid}],
                          f"offline for {age:.0f} "
                          f"day{'' if round(age) == 1 else 's'}; "
                          + stood["reason"], kind="stand_down")
            continue
        # An entity whose integration is gone is the `restored` check's.
        if (st.get("attributes") or {}).get("restored"):
            covered.add(eid)
            continue
        reg = house.registry.get(eid) or {}
        # Somebody hid it: they have decided it is not something they
        # want to look at, and a serious card about it is the opposite.
        if reg.get("hidden_by") == "user":
            continue
        # The integration did not set up: `sys.entry_failed`'s row.
        if _entry_not_loaded(snap, reg):
            covered.add(eid)
            continue
        if (reg.get("platform") in DERIVED_PLATFORMS
                or (_members(house, eid) and not house.device_of(eid))):
            derived.append((eid, age))
            continue
        dev = house.device_of(eid)
        if dev:
            if dev["id"] in dead_devices or dev["id"] in claimed:
                covered.add(eid)
                continue
            by_device.setdefault(dev["id"], []).append((eid, age))
        else:
            loose.append((eid, age))
    out = []
    # A device that reports through another (its registry `via_device_id`)
    # is down because that one is when both are: one row, about the one the
    # rest hang off, naming what stops with it. Hubs are read first, and a
    # device is folded only into a hub row that was filed.
    hubs = {str(house.devices[d].get("via_device_id") or "")
            for d in by_device}
    filed_hubs: dict[str, str] = {}
    for dev_id, rows in sorted(by_device.items(),
                               key=lambda kv: (kv[0] not in hubs, kv[0])):
        dev = house.devices[dev_id]
        answers = _device_answers(house, dev_id)
        via = str(dev.get("via_device_id") or "")
        if not answers and via in filed_hubs and via != dev_id:
            covered.update(r[0] for r in rows)
            house._note({"kind": "dedupe", "subject": rows[0][0],
                         "check": "dev.unavailable",
                         "reason": f"it reports through {filed_hubs[via]}, "
                                   "which is unavailable too and reported "
                                   "with it", "text": ""})
            continue
        if answers:
            # The device is there. What is left is a primary entity that
            # stopped reporting on a device that did not; a settings-page
            # entity on its own is not worth a card.
            rows = [r for r in rows if str((house.registry.get(r[0]) or {})
                    .get("entity_category") or "") not in SETTINGS_CATEGORIES
                    and (house.registry.get(r[0]) or {}).get("platform")
                    not in FEATURE_PLATFORMS]
            rows = [r for r in rows if not _at_rest(house, r[0])]
            if not rows:
                continue
        # The row is filed under whichever entity has been down longest, so
        # a Wrong given about it is written under that one; the next pass
        # may lead with a sibling (a restart re-stamps them all). An answer
        # about one entity of a device reaches its siblings
        # (`House.withheld_by`'s device step), so what is left here is only
        # what nobody answered — a safety sibling, which no answer covers.
        rows = [r for r in rows if house.should_report(r[0], "dev.unavailable")]
        if not rows:
            continue
        rows.sort(key=lambda r: (r[0] not in cards, -r[1], r[0]))
        first = rows[0][0]
        name = house.device_name(dev)
        covered.update(r[0] for r in rows)
        if answers:
            out.append({
                "text": f"{house.name(first)} on {name} has been unavailable "
                        "for more than a day",
                "detail": _gone.lead(house, first, now)
                          + (f"; {len(rows)} of its entities are affected"
                             if len(rows) > 1 else "")
                          + f". {name} itself is still answering, so this is "
                            "that entity rather than the device."
                          + _what_it_is(house, dev, [])
                          + house.placed(first, house.name(first), name)
                          + _restart_note(house, first),
                **_gone_words.some(house, dev, [r[0] for r in rows], now),
                "severity": "warning",
                "fixable": False,
                "entity_id": first,
            })
            continue
        # What it is, from the registry, and what reports through it —
        # never a kind of thing guessed from what it serves.
        behind = [e for e in house.served_by(dev_id)
                  if _down(house.states.get(e))
                  and _device_says_down(house, e)]
        # And what stopped on the device itself: a gateway whose soil
        # sensors are its own entities (not devices of their own) said only
        # "4 of its entities are affected", which names nothing that stopped.
        note = _restart_note(house, first)
        out.append({
            "text": f"{name} has been unavailable for more than a day",
            "detail": _gone.lead(house, first, now) + "."
                      + _what_it_is(house, dev, behind,
                                    on=[r[0] for r in rows]
                                    if len(rows) > 1 else ())
                      + house.placed(first, name) + note,
            **_gone_words.whole(house, dev, first, behind, len(rows),
                                bool(note), now),
            "severity": "serious",
            "fixable": False,
            "entity_id": first,
        })
        if behind:
            filed_hubs[dev_id] = name
        covered.update(behind)
        covered.update(r[0] for r in by_device[dev_id])
    for eid, age in loose:
        if not house.should_report(eid, "dev.unavailable"):
            continue
        covered.add(eid)
        out.append({
            "text": f"{house.name(eid)} has been unavailable for more than "
                    "a day",
            "detail": _gone.lead(house, eid, now) + "."
                      + house.placed(eid) + _restart_note(house, eid),
            **_gone_words.alone(house, eid, now),
            "severity": "serious",
            "fixable": False,
            "entity_id": eid,
        })
    out.extend(_derived_rows(snap, house, derived, now, covered))
    return out


def _at_rest(house: House, eid: str) -> bool:
    """Whether this silent reading is its device not working just now
    (`_gone.only_in_runs`), with why on the trail. Never a reading that keeps
    the home safe."""
    if house._never_covered(eid, "dev.unavailable"):  # noqa: SLF001
        return False
    why = _gone.only_in_runs(house, eid)
    if why:
        house.gave_up("dev.unavailable", [{"entity_id": eid}], why,
                      kind="explained")
    return bool(why)


def _device_says_down(house: House, eid: str) -> bool:
    """Whether the device ``eid`` is on is not answering (an entity with no
    device: its own state says it)."""
    dev = house.device_of(eid)
    return not dev or not _device_answers(house, dev["id"])


def _what_it_is(house: House, dev: dict, behind: list[str],
                on=()) -> str:
    """The sentences an offline row says about the device itself: its model
    and maker off the device registry, the device it reports through, what
    stopped on it (``on``, its own entities that are down) and the entities
    that report through it (``behind``) — never a guessed kind of thing (a
    gateway for soil sensors was called a weather station). "" when the
    registry says none of it."""
    said = house.device_said(dev)
    out = ""
    if said:
        out += (f" It is {said}." if said.startswith("made by")
                else f" It is a {said}.")
    parent = house.devices.get(str(dev.get("via_device_id") or ""))
    if parent and parent.get("id") != dev.get("id"):
        how = house.device_said(parent)
        out += (f" It reports through {house.device_name(parent)}"
                + (f" ({how})" if how else "") + ".")
    if on:
        out += (f" {house.dependents_said(list(on))} on it "
                f"{'is' if len(on) == 1 else 'are'} unavailable with it.")
    if behind:
        verb = "reports" if len(behind) == 1 else "report"
        out += (f" {house.dependents_said(behind)} {verb} through it, so "
                f"{'it is' if len(behind) == 1 else 'they are'} unavailable "
                "with it.")
    return out


def _template_sources(house: House) -> dict[str, set[str]] | None:
    """``{template entity: the entity ids its definition reads}`` off the
    snapshot's `templates` (`snapshot.load_templates`), matched to the
    registry's own template rows by config entry or unique id. None when
    the definitions were not read, which is "could not tell"."""
    defs = house.snap.get("templates")
    if not isinstance(defs, list):
        return None
    by_entry: dict[str, str] = {}
    by_uid: dict[tuple[str, str], str] = {}
    for eid, reg in house.registry.items():
        if reg.get("platform") != "template":
            continue
        if reg.get("config_entry_id"):
            by_entry[str(reg["config_entry_id"])] = eid
        if reg.get("unique_id"):
            by_uid[(domain_of(eid), str(reg["unique_id"]))] = eid
    out: dict[str, set[str]] = {}
    for d in defs:
        if not isinstance(d, dict):
            continue
        eid = by_entry.get(str(d.get("entry_id") or "")) if d.get(
            "entry_id") else ""
        if not eid and d.get("unique_id"):
            eid = next((by_uid[(dom, str(d["unique_id"]))]
                        for dom in d.get("domains") or ()
                        if (dom, str(d["unique_id"])) in by_uid), "")
        if not eid:
            continue
        out.setdefault(eid, set()).update(
            house.entity_refs(d.get("config")) - {eid})
    return out


def _source_down(house: House, eid: str) -> bool:
    """Whether a helper's input gives it nothing to read: gone from Home
    Assistant, or unavailable."""
    return not house.exists(eid) or _down(house.states.get(eid))


def _derived_rows(snap: dict, house: House, derived: list, now: float,
                  covered: set[str] | None = None) -> list:
    """A group or helper that is down, said only where it is the fault.

    A helper's state is made of other entities, so one that is unavailable
    is almost always its inputs being unavailable. Left unsaid only when a
    row this pass files names what it is built from (``covered``: a row
    above, or another check's about that entity) — "reported by name" has
    to be true, or a whole set of helpers is said nowhere (#2491).
    Otherwise: a group says which members are missing or down; template
    helpers that read the same input that is gone or down are ONE row
    naming that input and listing them; any other helper is its own row,
    told to check its inputs or its configuration. A helper whose inputs
    cannot be read is stood down only beside a row about hardware of its
    kind, as before.
    """
    covered = covered or set()
    out = []
    covered_domains = {domain_of(e) for e in covered}
    sources = _template_sources(house)
    by_source: dict[str, list[tuple[str, float]]] = {}
    blank: list[str] = []
    for eid, _age in derived:
        members = _members(house, eid)
        reg = house.registry.get(eid) or {}
        kind = "group" if (reg.get("platform") == "group" or members) \
            else (str(reg.get("platform") or "").replace("_", " ")
                  + " helper").strip()
        if members:
            missing = [m for m in members if not house.exists(m)]
            down = [m for m in members if _down(house.states.get(m))]
            if (not missing and len(down) == len(members)
                    and set(down) & covered):
                house._note({"kind": "dedupe", "subject": eid,
                             "check": "dev.unavailable",
                             "reason": "every member of this group is "
                                       "unavailable and reported by name",
                             "text": ""})
                continue
            if missing:
                one = len(missing) == 1
                fix = ("It is a group with "
                       f"{join_names([house.label(m) for m in missing])} in "
                       f"it, which no longer exist{'s' if one else ''}. Take "
                       f"{'that' if one else 'those'} out of the group.")
            else:
                # A member the household settled (finished with, broken,
                # Stop watching) is not named again (#1204); a lock or an
                # alarm still is (`House.settled_device`'s floor).
                named = [m for m in members if not house.settled_device(
                    house.device_of(m), m, "dev.unavailable")]
                if not named:
                    # Every member is one the household settled: nothing
                    # left to name, so no row.
                    continue
                fix = ("It is a group of "
                       f"{join_names([house.label(m) for m in named])}. "
                       "Bring those back and the group comes back with "
                       "them.")
        else:
            reads = (sources or {}).get(eid)
            if reads:
                if reads & covered:
                    house._note({"kind": "dedupe", "subject": eid,
                                 "check": "dev.unavailable",
                                 "reason": "it reads " + join_names(sorted(
                                     house.label(r) for r in reads & covered))
                                 + ", which is unavailable and reported by "
                                   "name",
                                 "text": ""})
                    continue
                gone = sorted(r for r in reads if _source_down(house, r))
                if gone:
                    if house.should_report(eid, "dev.unavailable"):
                        by_source.setdefault(gone[0], []).append((eid, _age))
                    continue
            elif domain_of(eid) in covered_domains:
                # What it reads could not be told: stood down only beside a
                # row filed about hardware of its kind.
                house._note({"kind": "dedupe", "subject": eid,
                             "check": "dev.unavailable",
                             "reason": f"a {kind} goes unavailable with what "
                                       "it reads, and that is reported by name",
                             "text": ""})
                continue
            if reg.get("platform") == "template":
                blank.append(eid)
                continue
            fix = ("Home Assistant works it out from other readings. Check "
                   "what it is built from in Settings > Devices & services > "
                   "Helpers.")
        if not house.should_report(eid, "dev.unavailable"):
            continue
        out.append(_helper_row(house, eid, fix, now))
    out.extend(_blank_rows(house, blank, sources or {}, now))
    for source, rows in sorted(by_source.items()):
        out.append(_source_row(house, source, rows, now))
    return out


def _helper_row(house: House, eid: str, fix: str, now: float) -> dict:
    return {
        "text": f"{house.name(eid)} has been unavailable for more than "
                "a day",
        "detail": _gone.lead(house, eid, now) + "." + house.placed(eid)
                  + _restart_note(house, eid),
        **_gone_words.alone(house, eid, now, fix),
        "severity": "warning",
        "fixable": False,
        "entity_id": eid,
    }


# Calculated readings that went blank within this long of each other went
# together.
BLANK_TOGETHER_S = 600


def _blank_rows(house: House, eids: list[str], sources: dict,
                now: float) -> list[dict]:
    """Template sensors that are blank although nothing they are known to
    read is down: one row for all that went at one moment, and none for one
    whose own week shows it going blank and coming back while what it reads
    is reporting. One the household has on its list, or asked not to be
    reminded of, keeps its own row, which is what its answer holds."""
    held = set(house.snap.get("held_cards") or ())
    groups: list[tuple[float, list[str]]] = []
    out = []
    for eid in sorted(eids, key=lambda e: (
            parse_ts(_gone.since(house, e)) or 0.0, e)):
        reads = sources.get(eid)
        if (reads and _gone.goes_blank(house, eid)
                and not house._never_covered(eid, "dev.unavailable")):  # noqa: SLF001
            house.gave_up("dev.unavailable", [{"entity_id": eid}],
                          "it went blank and came back more than once in the "
                          "last week, and what it reads is reporting",
                          kind="explained")
            continue
        if not house.should_report(eid, "dev.unavailable"):
            continue
        at = parse_ts(_gone.since(house, eid)) or 0.0
        if eid in held or house.acknowledged(eid, "dev.unavailable"):
            out.append(_helper_row(house, eid, _reads_said(
                house, [eid], sources), now))
        elif groups and at - groups[-1][0] <= BLANK_TOGETHER_S:
            groups[-1][1].append(eid)
        else:
            groups.append((at, [eid]))
    for _at, group in groups:
        fix = _reads_said(house, group, sources)
        if len(group) == 1:
            out.append(_helper_row(house, group[0], fix, now))
            continue
        group = sorted(group)
        first = group[0]
        out.append({
            "text": f"{house.name(first)} and other calculated readings have "
                    "been unavailable for more than a day",
            "headline": f"{len(group)} calculated readings went blank "
                        "together",
            "detail": f"{entity_list(house, group)}: no value "
                      f"{_gone_words._when(house, first, now)}.",  # noqa: SLF001
            "fix": fix,
            "severity": "warning",
            "fixable": False,
            "entity_id": "",
            "items": group,
            "item_names": [house.label(e) for e in group],
            "evidence": evidence_for(group, "unavailable"),
        })
    return out


def _reads_said(house: House, eids: list[str], sources: dict) -> str:
    """The step for blank template sensors, saying what they read: only that
    can be why they are blank."""
    one = len(eids) == 1
    it, them = ("it", "it") if one else ("they", "them")
    reads = sorted(set().union(*(sources.get(e) or () for e in eids)),
                   key=house.label)
    where = ("open Settings > Devices & services > Helpers (or the YAML "
             f"{'it is' if one else 'they are'} written in) and check "
             f"{'its' if one else 'their'} template")
    if not reads or any(not sources.get(e) for e in eids):
        return (f"Home Assistant works {them} out from other readings: "
                f"{where}.")
    return (f"{it.capitalize()} {'is' if one else 'are'} worked out from "
            f"{join_names([house.label(r) for r in reads], 4)}, and "
            f"{'that is' if len(reads) == 1 else 'those are'} answering: "
            f"{where}.")


def _source_row(house: House, source: str, rows: list[tuple[str, float]],
                now: float) -> dict:
    """One row for the helpers that all read ``source``, which is gone or
    unavailable and named by no other row (#2491). Filed on no entity, its
    helpers as `items`, so a Wrong answers about each and a new one is
    news; the text names the input and is the key."""
    eids = sorted(e for e, _age in rows)
    first = min(eids, key=lambda e: parse_ts(_gone.since(house, e)) or 0)
    one = len(eids) == 1
    name = house.label(source)
    exists = house.exists(source)
    detail = (f"{entity_list(house, eids)} "
              + ("has" if one else "have")
              + f" been unavailable {_gone_words._when(house, first, now)}"  # noqa: SLF001
              + f", and {'it reads' if one else 'each reads'} {name}, which "
              + ("is unavailable too." if exists else
                 "Home Assistant no longer has."))
    fix = (f"Bring {name} back and {'it comes' if one else 'they come'} "
           "back with it; if it is gone for good, point "
           + ("it" if one else "them") + " at what replaced it or delete "
           + ("it" if one else "them") + " in Settings > Devices & services > "
           "Helpers (or the YAML they are written in)."
           if exists else
           "Point " + ("it" if one else "them") + " at the entity that "
           f"replaced {name}, or delete " + ("it" if one else "them")
           + " in Settings > Devices & services > Helpers (or the YAML they "
           "are written in).")
    return {
        "text": f"Helpers that read {name} have been unavailable for more "
                "than a day",
        "detail": detail,
        "fix": fix,
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
        "items": eids,
        "item_names": [house.label(e) for e in eids],
        "evidence": [{"entity": source, "value": "what they read",
                      "when": ""}, *evidence_for(eids, "unavailable")],
    }


# ---------------------------------------------------------------------------
# dev.implausible — a reading no sensor should give
# ---------------------------------------------------------------------------

# **A heater's gate lifts the ceiling, never the floor.** The hot-sensor
# gate exists because a nozzle or a boiler pipe reads far above room air;
# nothing in a house reads below the coldest air on earth, and an outdoor
# heat-pump thermometer named for its compressor read −150 °F overnight
# while the house's outdoor reference read 54 °F (#337). With the whole
# range lifted, nothing called that impossible, the baseline learned the
# night as normal and the morning's +18 °F was filed as unusual. So the
# cold floor holds for every temperature — a few degrees below the lowest
# air temperature anywhere people live — and only cold storage (a freezer,
# a dewar, a cryogenic store, whose name says so) is allowed below it,
# down to what liquid nitrogen reaches.
COLD_FLOOR = {"°C": -55.0, "°F": -67.0}
CRYO_FLOOR = {"°C": -200.0, "°F": -328.0}
_COLD_STORAGE_WORDS = frozenset({
    "freezer", "freezers", "deepfreeze", "cryo", "cryogenic", "cryostat",
    "ult", "nitrogen", "ln2", "dewar"})
# An impossible reading the nightly baseline pass threw away is still the
# sensor's fault after it starts reading sanely again; reported for this
# long after the last one, then left to the next night.
IMPOSSIBLE_RECENT_DAYS = 2.0

# **What a sensor has read is evidence about what it measures.** Every gate
# above is a name or an integration, and every one of them was eventually
# met by a processor temperature that carried none of the words — so it
# was judged by the ambient range of its device class and filed as
# impossible. A reading that has been warmer than any room is kept EVERY
# hour of the last several days, and above the ambient ceiling on some of
# them, while moving the way a real reading moves, is something hot: a
# chip, a rack, a boiler. A room thermometer that spiked today has cool
# days behind it, and one stuck at its failure value (85 °C on a DS18B20)
# has not moved, so both still file; the cold floor is never lifted.
HOT_HISTORY_MIN_DAYS = 4
WARM_FLOOR = {"°C": 30.0, "°F": 86.0}
HOT_HISTORY_MIN_SPREAD = {"°C": 2.0, "°F": 3.6}


def history_says_hot(rows, attrs: dict, min_rows: int = HOT_HISTORY_MIN_DAYS
                     ) -> bool:
    """Whether a temperature's own readings show it measures something hot.

    ``rows`` are statistics rows (``min``/``max``, else ``mean``): the
    snapshot's daily ones, or the nightly pass's hourly ones with
    ``min_rows`` scaled to match. True only when there are ``min_rows`` of
    them, every one stayed at or above `WARM_FLOOR`, at least one went past
    the ambient ceiling, and the whole span moved by `HOT_HISTORY_MIN_SPREAD`.
    """
    attrs = attrs or {}
    if attrs.get("device_class") != "temperature":
        return False
    unit = attrs.get("unit_of_measurement")
    bounds = _RANGES.get(("temperature", unit))
    if not bounds or unit not in WARM_FLOOR:
        return False
    lows, highs = [], []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        lo = num(row.get("min"))
        hi = num(row.get("max"))
        mean = num(row.get("mean"))
        lo = lo if lo is not None else mean
        hi = hi if hi is not None else mean
        if lo is None or hi is None:
            continue
        lows.append(lo)
        highs.append(hi)
    if len(lows) < max(1, int(min_rows)):
        return False
    if min(lows) < WARM_FLOOR[unit]:
        return False
    if max(highs) <= bounds[1]:
        return False
    return max(highs) - min(lows) >= HOT_HISTORY_MIN_SPREAD[unit]


def _hot_by_history(house, eid: str, attrs: dict) -> bool:
    if house is None or not eid:
        return False
    stats = (getattr(house, "snap", None) or {}).get("stats") or {}
    return history_says_hot(stats.get(eid), attrs)


def bounds_for(attrs: dict, entity_id: str = "", world=None, house=None
               ) -> tuple[float, float] | None:
    """The physical range a reading of this kind can take, or None.

    Shared by `dev.implausible`, `base.unusual` (through `out_of_range`)
    and the nightly baseline pass, which drops what falls outside it so a
    broken night never becomes a normal one.
    """
    attrs = attrs or {}
    klass = attrs.get("device_class")
    unit = attrs.get("unit_of_measurement")
    bounds = _RANGES.get((klass, unit))
    if klass != "temperature" or not bounds:
        return bounds
    name = attrs.get("friendly_name") or ""
    low, high = bounds
    # A heater's temperature is not an impossible temperature. The upper
    # bound is an ambient one and this is the only thing standing between
    # it and every oven, kettle, boiler and print head in the house.
    if (measures_something_hot(entity_id, name, world, house)
            or _hot_by_history(house, entity_id, attrs)):
        low, high = COLD_FLOOR.get(unit, low), float("inf")
    if _words(entity_id, name) & _COLD_STORAGE_WORDS:
        low = CRYO_FLOOR.get(unit, low)
    return low, high


def impossible_value(value: float | None, attrs: dict, entity_id: str = "",
                     world=None, house=None) -> bool:
    """True when ``value`` is outside what this kind of sensor can read."""
    bounds = bounds_for(attrs, entity_id, world, house)
    if not bounds or value is None:
        return False
    return not bounds[0] <= value <= bounds[1]


def out_of_range(state: dict, entity_id: str = "", world=None,
                 house=None) -> bool:
    """True when a reading is outside what its kind of sensor can produce.

    Shared with `base.unusual`, which stands down for exactly these: a
    thermometer reading 99°C is impossible before it is unusual, and the
    two checks reporting one sensor under two different fixes is how a
    list stops being read. Same reasoning — and the same shape — as
    `dev.unavailable` standing down for a dead Z-Wave node.

    ``entity_id`` is optional only because `base.unusual` calls this with
    a bare state row; the name gate reads the friendly name either way,
    and an id given is one more place to find a word like `nozzle`.
    """
    attrs = (state or {}).get("attributes") or {}
    return impossible_value(num((state or {}).get("state")), attrs,
                            entity_id, world, house)


def recently_impossible(baseline: dict | None, now: float,
                        bounds: tuple[float, float] | None = None
                        ) -> dict | None:
    """What the nightly pass threw away as impossible for this sensor, when
    the last of it was inside `IMPOSSIBLE_RECENT_DAYS`, or None.

    ``bounds`` is the range this sensor's kind can read as the pass reading
    it NOW knows it (`bounds_for` with the registries). A record a pass
    with less to go on left — one that took a chip's 90 °C for a room's —
    is not evidence once the same values are possible: given the bounds,
    a record whose lowest and highest both sit inside them is no record.
    """
    seen = (baseline or {}).get("impossible") if isinstance(
        baseline, dict) else None
    if not isinstance(seen, dict):
        return None
    last = seen.get("last")
    if not isinstance(last, (int, float)) or isinstance(last, bool):
        return None
    if now - float(last) > IMPOSSIBLE_RECENT_DAYS * 86400:
        return None
    if bounds:
        low, high = bounds
        values = [num(seen.get(k)) for k in ("lowest", "highest")]
        values = [v for v in values if v is not None]
        if values and all(low <= v <= high for v in values):
            return None
    return seen


def _range_said(key: tuple, bounds: tuple[float, float]) -> str:
    lo, hi = bounds
    if hi == float("inf"):
        return (f"a {key[0]} sensor cannot read below "
                f"{numfmt.quantity(lo, key[1])}")
    return (f"a {key[0]} sensor cannot read outside {numfmt.number(lo)}–"
            f"{numfmt.quantity(hi, key[1])}")


def _outside_said(house: House, attrs: dict) -> str:
    if attrs.get("device_class") != "temperature":
        return ""
    from .baseline import outdoor_reading  # noqa: PLC0415 — it imports us
    said = outdoor_reading(house, "temperature")
    return f" For comparison, {said}." if said else ""


IMPLAUSIBLE_FIX = ("The sensor is likely faulty or misconfigured. Check its "
                   "wiring or pairing, and exclude it from automations until "
                   "it reads sanely.")


def implausible(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    stored = (snap.get("baselines") or {}).get("entities") or {}
    out = []
    for eid, st in _live_hardware(house):
        attrs = st.get("attributes") or {}
        key = (attrs.get("device_class"), attrs.get("unit_of_measurement"))
        bounds = bounds_for(attrs, eid, house.world, house)
        if not bounds:
            continue
        # A target is what the heater was asked for, never a reading.
        if is_setpoint(house, eid, st):
            continue
        value = num(st.get("state"))
        if value is None:
            continue
        # What a Wrong typed on this row explains: the reading the row
        # shows, out to an anchor. Impossible NOW, the anchor is the edge
        # of what its kind can read; sane now after an impossible night, it
        # is the reading NOW — a range from the old extreme back to the
        # bound would exclude the very reading the rule is read against.
        shown = value
        anchor = bounds[1] if value > bounds[1] else bounds[0]
        if out_of_range(st, eid, house.world, house):
            detail = (f"{numfmt.as_read(value, key[1])} as of "
                      f"{when(st.get('last_updated'))}; "
                      f"{_range_said(key, bounds)}.")
        else:
            # Reading sanely now, after a night it could not have read:
            # still the sensor, and the night was kept out of its baseline.
            seen = recently_impossible(stored.get(eid), now, bounds)
            lowest = num((seen or {}).get("lowest"))
            if lowest is None:
                continue
            if lowest >= bounds[0]:
                lowest = num(seen.get("highest")) or lowest
            shown, anchor = lowest, value
            detail = (f"It read {numfmt.quantity(lowest, key[1])} as "
                      f"recently as {when(seen.get('last'))} and reads "
                      f"{numfmt.as_read(value, key[1])} now; "
                      f"{_range_said(key, bounds)}.")
        if not house.should_report(eid, "dev.implausible"):
            continue
        out.append({
            "text": f"{house.name(eid)} is reporting an impossible value",
            "detail": detail + _outside_said(house, attrs) + house.placed(eid),
            "fix": IMPLAUSIBLE_FIX,
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
            # So "that's normal for this sensor" holds until it reads
            # further out than anything the row showed.
            "explained": explained_range(shown, anchor, 1.0),
        })
    return out


# ---------------------------------------------------------------------------
# dev.frozen — exactly one value for a week, from long-term statistics
# ---------------------------------------------------------------------------

def _flat_battery_beside(house: House, eid: str) -> str:
    """A battery on this entity's device reading at or under the low mark.

    Read off the live state only — the snapshot holds it already — and a
    battery somebody charges (`rechargeable`) does not count, because a
    phone at 9% is not why its other sensors stopped.
    """
    for other in house.siblings(eid):
        st = house.states.get(other) or {}
        # A low-battery FLAG on the device, on: `dev.battery_low` files it
        # (`_flag_rows`), so a reading stuck beside it is that card's too —
        # "it's still reading, probably low battery", said under a frozen
        # row on a device whose only battery reading is a flag.
        if _is_low_battery_flag(other, st) and st.get("state") == "on":
            return other
        if not _is_battery(st):
            continue
        level = num(st.get("state"))
        if level is not None and level <= BATTERY_LOW_PCT \
                and not rechargeable(house, other):
            return other
    return ""


# What a sensor that carries its own battery as an attribute calls it.
OWN_BATTERY_ATTRS = ("battery_level", "battery")


def _own_battery_low(attrs: dict) -> float | None:
    """The sensor's OWN battery attribute, when it reads at or under the
    low mark — the level, else None. `dev.battery_low` reads battery
    entities, so this is not a card of its own; it is what a stuck
    reading's fix should name first."""
    for key in OWN_BATTERY_ATTRS:
        level = num((attrs or {}).get(key))
        if level is not None and 0 <= level <= BATTERY_LOW_PCT:
            return level
    return None


FROZEN_FIX = ("Power-cycle the sensor: it has probably stopped sending, "
              "and Home Assistant keeps showing its last value.")


def _frozen_fix(attrs: dict) -> str:
    """The fix, leading with the sensor's own battery when it reads low: a
    sensor that runs flat repeats its last value, and "power-cycle it"
    sends somebody to the wrong end of the problem."""
    level = _own_battery_low(attrs)
    if level is None:
        return FROZEN_FIX
    return (f"Its own battery reads {numfmt.number(level)}% — replace it "
            "first; a sensor running flat stops sending new readings. If it "
            "still reads one value after that, power-cycle it.")


# A reading is not stuck while the stretch it is in is no longer than this
# many times the longest it has held one value and then moved in the
# baseline's four weeks (`baselines.hold_lengths`, the store's
# `longest_hold_h`): a level that sat for three days between refills is
# not frozen on its fifth (#1756).
FROZEN_HOLD_SLACK = 3.0


def _held_hours(st: dict, value: float, days: int, now: float,
                baseline: dict | None = None) -> float:
    """How long the reading has been on `value`, in hours: the longest of
    the days of statistics that held it, the live state's `last_changed`,
    and the stretch the nightly baseline saw running (`hold_since`) where
    that ran into those days on the same value. A restart re-stamps
    `last_changed`, which can only make the stretch look younger."""
    held = days * 24.0
    changed = parse_ts(st.get("last_changed"))
    live = num(st.get("state"))
    if (changed is not None and live is not None
            and abs(live - value) <= 1e-9):
        held = max(held, (now - changed) / 3600.0)
    seen = baseline if isinstance(baseline, dict) else {}
    since, to, was = (num(seen.get(k)) for k in
                      ("hold_since", "hold_to", "hold_value"))
    if (since is not None and to is not None and was is not None
            and to >= now - days * 86400
            and math.isclose(was, value, rel_tol=1e-6, abs_tol=1e-6)):
        held = max(held, (now - since) / 3600.0)
    return held


def _days_said(hours: float) -> str:
    days = hours / 24.0
    if days < 1.5:
        whole = round(hours)
        return f"{whole} hour{'' if whole == 1 else 's'}"
    return f"{numfmt.number(round(days, 1))} days"


def _holds_this_long(baseline: dict, held_h: float) -> str:
    """Why the entity's own record of change intervals says a stretch of
    `held_h` hours on one value is not a stuck sensor, or "" when it does
    not.

    Two answers, both off the nightly baseline: it held one value for
    `HOLD_MIN_HOURS` or longer and then moved (`holds`, #1658), or the
    stretch now is within `FROZEN_HOLD_SLACK` times the longest it held
    one value before moving (`longest_hold_h`). "How it normally reads" is
    said only of a stretch no longer than one before it; a longer one says
    which of the two let it pass. An entity the baseline did not measure,
    or that has only ever read one value (`flat`), has no record, and is
    judged as before."""
    if not isinstance(baseline, dict) or baseline.get("flat"):
        return ""
    longest = num(baseline.get("longest_hold_h"))
    held = int(num(baseline.get("holds")) or 0)
    if longest is not None and longest > 0:
        if held_h <= longest:
            return ("its own readings over the last four weeks held one value "
                    f"for up to {_days_said(longest)} before changing, and it "
                    f"has been on this one for {_days_said(held_h)}, so that "
                    "is how it normally reads")
        longer = (f"it has been on this value for {_days_said(held_h)}, longer "
                  "than it held any other in the last four weeks "
                  f"({_days_said(longest)} at most)")
        if held_h <= FROZEN_HOLD_SLACK * longest:
            return (f"{longer}, and brAIn calls a reading stuck only past "
                    f"{numfmt.number(FROZEN_HOLD_SLACK)} times that")
        if held:
            return (f"{longer}, and brAIn does not call a reading stuck when "
                    "it has held one value for three days or more before and "
                    "then changed")
        return ""
    if held:
        # A store written before `longest_hold_h` was measured.
        return ("its own readings over the last four weeks held one value "
                f"for days at a time and then changed ({held} time"
                f"{'' if held == 1 else 's'}), so a week on one value is "
                "how it normally reads")
    return ""


def frozen(snap: dict, now: float) -> list[dict]:
    from . import network  # noqa: PLC0415 — network imports this module
    house = House(snap)
    stats = snap.get("stats") or {}
    out = []
    silent: dict | None = None
    for eid, rows in stats.items():
        st = house.states.get(eid)
        if not st or domain_of(eid) in SOFTWARE_DOMAINS or not house.enabled(eid):
            continue
        if st.get("state") in ("unavailable", "unknown"):
            continue
        attrs = st.get("attributes") or {}
        # A sensor that does not say what it measures is not one this can
        # claim should have moved: see FROZEN_SKIP_CLASSES. Batteries sit
        # at 100 for weeks, signal strength sits wherever the router is,
        # and a fixed tariff sits still for years — none is a stuck
        # sensor, and nor is a rated capacity or a device count.
        device_class = str(attrs.get("device_class") or "")
        if not device_class or device_class in FROZEN_SKIP_CLASSES:
            continue
        if states_a_fixed_figure(house, eid, attrs):
            continue
        if device_class == "voltage" and reads_a_battery_voltage(
                house, eid, attrs):
            continue
        days = [r for r in rows if isinstance(r, dict)
                and r.get("min") is not None and r.get("max") is not None]
        if len(days) < FROZEN_MIN_DAYS:
            continue
        lo = min(num(r["min"]) or 0.0 for r in days)
        hi = max(num(r["max"]) or 0.0 for r in days)
        if hi - lo > 1e-9:
            continue
        if abs(lo) < 1e-9:
            # A power sensor on an idle plug reads 0 for a week and is fine.
            continue
        # The live state is the one reading the statistics cannot speak
        # for: a sensor whose state changed inside the window to something
        # other than the value the week supposedly held was not frozen —
        # the statistics are missing the rows that would have shown it.
        live = num(st.get("state"))
        changed = parse_ts(st.get("last_changed"))
        if (live is not None and abs(live - lo) > 1e-9
                and changed is not None
                and changed >= now - len(days) * 86400):
            continue
        flat = _flat_battery_beside(house, eid)
        if flat:
            # A reading that stopped beside a battery at or near empty is
            # the battery's row (`dev.battery_low`), not a second card about
            # the same box under a different fix.
            house._note({"kind": "dedupe", "subject": eid,
                         "check": "dev.frozen",
                         "reason": (f"{house.label(flat)} says its battery "
                                    "is low"
                                    if _is_low_battery_flag(
                                        flat, house.states.get(flat) or {})
                                    else f"{house.label(flat)} reads "
                                    f"{house.states[flat].get('state')}%")
                                   + ", so the battery check owns this device",
                         "text": ""})
            continue
        # A reading whose own last four weeks show it resting on one value
        # for days and then moving (a tariff, a figure somebody changes now
        # and then, a level that holds between refills) holds one value by
        # nature, and a week of it is how it normally reads (#1658, #1756).
        # The stretch running now is compared with the entity's own record
        # of how long it has held one value before (`_holds_this_long`).
        if (not house._never_whole(eid, "dev.frozen")  # noqa: SLF001
                and not house._food_floor(eid)):  # noqa: SLF001
            measured = (((snap.get("baselines") or {}).get("entities") or {})
                        .get(eid) or {})
            why = _holds_this_long(
                measured, _held_hours(st, lo, len(days), now, measured))
            if why:
                house.gave_up("dev.frozen", [{"entity_id": eid}], why,
                              kind="explained")
                continue
        # A device nothing has been heard from shows its last reading for as
        # long as it is silent: its silence is the row, with the day it was
        # last heard. Never held for food, whose probe is said twice before
        # it is said not at all.
        if silent is None:
            silent = network.silent_entities(snap, now)
        if eid in silent and not house._food_floor(eid):  # noqa: SLF001
            house._note({"kind": "claimed", "subject": eid,  # noqa: SLF001
                         "check": "dev.frozen", "text": "",
                         "reason": "nothing has been heard from this device, "
                                   "and the network report about that owns "
                                   "it"})
            continue
        if not house.should_report(eid, "dev.frozen"):
            # "It is a contact on a cupboard nobody opens" — said once,
            # on the Wrong button, and read here ever after.
            continue
        unit = attrs.get("unit_of_measurement") or ""
        out.append({
            "text": f"{house.name(eid)} has read exactly the same value "
                    "for a week",
            "detail": f"{numfmt.quantity(lo, unit)} on every one of the "
                      f"last {len(days)} "
                      "days. A real sensor moves." + house.placed(eid),
            "fix": _frozen_fix(attrs),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    # Past the cap this says nothing new at all, rather than saying it more
    # quietly: a dozen at once is a fact about the statistics rather than
    # about the sensors. And it says on the decision trail that it did.
    return house.within_cap(
        "dev.frozen", out, FROZEN_MAX_ROWS,
        "{n} sensors not on the list yet read one value for a week at once — "
        "past {limit} that is a recorder purge or a reload rather than "
        "broken sensors")


# ---------------------------------------------------------------------------
# dev.restored — the integration that provided it is gone
# ---------------------------------------------------------------------------

def restored(snap: dict, now: float) -> list[dict]:
    """Restored entities whose provider is really gone.

    `restored: true` says the integration has not added the entity THIS
    run, which is also true of a config entry retrying its setup (a
    device that did not answer at boot) and of a loaded one whose device
    is simply away (a beacon out of range): deleting those takes a
    working device out of the house. So an entity whose config entry
    still exists, in any state, is not left over — and the check needs
    the config entries to say so, or it is skipped ("I could not look").
    """
    house = House(snap)
    entries = {str(e.get("entry_id")) for e in (snap.get("config_entries") or [])
               if isinstance(e, dict) and e.get("entry_id")}
    by_platform: dict[str, list[str]] = {}
    for eid, st in house.states.items():
        if (st.get("attributes") or {}).get("restored") is not True:
            continue
        reg = house.registry.get(eid) or {}
        if str(reg.get("config_entry_id") or "") in entries:
            continue
        by_platform.setdefault(str(reg.get("platform") or "unknown"), []).append(eid)
    out = []
    for platform, eids in sorted(by_platform.items()):
        eids = sorted(e for e in eids if house.should_report(e, "dev.restored"))
        if not eids:
            continue
        # Whether what each one stood for still works, said before anybody
        # is asked to act (#863): a leftover beside its live replacement is
        # clutter to remove, and one with nothing standing in for it is the
        # only sign a device is no longer in Home Assistant at all.
        still = {e: _stands_in_for(house, e) for e in eids}
        covered = [e for e in eids if still[e]]
        lost = [e for e in eids if not still[e]]
        # Each name once (#1086): the list is said in the detail, and every
        # later sentence says "it"/"them" or "the rest". "Restored" is
        # Home Assistant's word for an entity kept after its source went;
        # the reader is told what that means instead (#1084).
        one = len(eids) == 1
        named = []
        for e in eids:
            label = house.label(e)
            now_by = house.label(still[e]) if still[e] else ""
            named.append(label if not now_by else
                         f"{label} (a newer copy still reports)"
                         if now_by == label else
                         f"{label} (now reported by {now_by})")
        detail = (("This is" if one else f"These {len(eids)} are")
                  + " left over from something Home Assistant no longer has, "
                  "so " + ("it shows" if one else "they show")
                  + " as unavailable and clutter" + ("s" if one else "")
                  + " every picker: " + ", ".join(named) + ".")
        remove = ("remove " + ("it" if one else "them")
                  + " in Settings > Devices & services > "
                  "Entities: select " + ("it" if one else "them")
                  + " and press Remove selected.")
        if covered and lost:
            detail += (" Nothing else in the house reports for the "
                       + ("other one" if len(lost) == 1 else "rest") + " now.")
        elif lost:
            detail += (" Nothing else in the house reports for "
                       + ("it" if one else "them") + " now.")
        if not lost:
            fix = ("What " + ("it" if one else "they") + " stood for still "
                   "works, so " + remove)
        else:
            what = ("it" if one else "them") if not covered else (
                "the " + ("other one" if len(lost) == 1 else "rest"))
            fix = ("If you still use " + what + ", set "
                   + spell_integration(platform) + " up again in Settings > "
                   "Devices & services. Otherwise " + remove)
        out.append({
            "text": f"Entities from the {spell_integration(platform)} "
                    "integration are left over with nothing providing them",
            # `text` is the key it was filed under; what a card shows names
            # the thing that provided them, not the word for it.
            "headline": f"Entities from {spell_integration(platform)} are "
                        "left over with nothing providing them",
            "detail": detail,
            "fix": fix,
            "evidence": evidence_for(eids, "restored, nothing provides it"),
            "severity": "info",
            "fixable": True,
            "entity_id": eids[0],
        })
    return out


def _stands_in_for(house: House, eid: str) -> str:
    """The live entity that now does what a restored one did, or "".

    Another entity of the same domain and the same kind (device class) on
    the same device that reports a state, or one anywhere carrying the same
    name: a device re-added under another integration keeps its name and
    gets a new id beside the old. A sibling of another kind is a different
    reading, not the same one carried on.
    """
    domain = domain_of(eid)
    reg = house.registry.get(eid) or {}
    device = reg.get("device_id")
    name = house.name(eid).strip().lower()

    def live(other: str) -> bool:
        st = house.states.get(other) or {}
        return (other != eid and domain_of(other) == domain
                and st.get("state") not in (None, "unavailable", "unknown")
                and not (st.get("attributes") or {}).get("restored"))

    klass = _klass(house, eid)
    if device and klass:
        for other in house.siblings(eid):
            if live(other) and _klass(house, other) == klass:
                return other
    if name and name != eid.lower():
        for other in sorted(house.states):
            if live(other) and house.name(other).strip().lower() == name:
                return other
    return ""


def _klass(house: House, eid: str) -> str:
    attrs = (house.states.get(eid) or {}).get("attributes") or {}
    reg = house.registry.get(eid) or {}
    return str(attrs.get("device_class") or reg.get("device_class")
               or reg.get("original_device_class") or "")


# ---------------------------------------------------------------------------
# dev.zwave_dead — the controller has given up on a node
# ---------------------------------------------------------------------------

def zwave_dead(snap: dict, now: float) -> list[dict]:
    """Z-Wave JS publishes a node status sensor per device, and it says
    `dead` when the controller has stopped getting answers.

    That is a different finding from ``dev.unavailable`` even when both are
    true of the same box: unavailable says Home Assistant has no state,
    dead says the *mesh* has lost the node, and the fix is a mesh fix — move
    it, re-interview it, or replace a failed node — not a restart.
    """
    from . import network  # noqa: PLC0415 — network imports this module
    house = House(snap)
    # A node somebody disabled, labelled not in use, or said to be finished
    # with or broken is not named again (`network.not_in_use`, #1204); a
    # lock or an alarm still is (`House.settled_device`'s floor).
    # One entry per device (two devices that share a name are both named).
    by_device = {n["device_id"]: {
        "entity": n["entity_id"], "devices": [n["device_id"]], "name": n["name"]}
        for n in _zwave_dead_nodes(house)
        if not network.not_in_use(house, house.devices.get(n["device_id"]),
                                  n["entity_id"])}
    listed, out = left_out.split(
        house, sorted(by_device.values(), key=lambda e: e["name"]),
        "dev.zwave_dead", now, note=True)
    if not listed:
        return []
    dead = [e["name"] for e in listed]
    return [{
        "text": "Z-Wave nodes are marked dead by the controller",
        "detail": counted_names(dead)
                  + ". " + (left_out.said(out) + " " if out else "")
                  + "The controller has stopped getting answers from "
                    "them, so nothing they do reaches Home Assistant.",
        "fix": "Wake a battery node (its button usually does it). For a "
               "plugged-in node, check it still has power and is in range "
               "of another plugged-in node — then re-interview it from its "
               "device page. A node that is really gone should be removed with "
               "'Remove failed node' so the mesh stops routing through it.",
        "severity": "serious",
        "fixable": False,
        "entity_id": "",
        **left_out.fields(house, "dev.zwave_dead", listed, out),
    }]


# ---------------------------------------------------------------------------
# dev.zha_unseen — a Zigbee device that has stopped checking in
# ---------------------------------------------------------------------------

def zha_unseen(snap: dict, now: float) -> list[dict]:
    """ZHA records `last_seen` per device, which is the honest question for
    a Zigbee mesh: a sleepy sensor is `available` between check-ins, so
    availability alone says nothing, and silence is what matters.

    A week is this check's; hours are `net.silent`'s. One classifier
    (`network.zigbee_quiet`) decides which, over one list of the devices a
    check may speak about, so a device is never in both.
    """
    from . import network  # noqa: PLC0415 — network imports this module
    house = House(snap)
    rows = []
    for dev, reg, entity in network.zigbee_devices(house):
        if network.zigbee_quiet(dev, now) != "dropped":
            continue
        age = age_days(dev.get("last_seen"), now) or 0.0
        mains = network._zha_mains(dev)
        rows.append((age, network.zigbee_name(dev, reg, house),
                     "zigbee_mains" if mains else "zigbee", entity,
                     "" if mains or not reg else battery_type(house, reg["id"])))
    entries, out = left_out.split(
        house, [{"entity": r[3], "name": r[1], "at": r, "devices": [
            str((house.device_of(r[3]) or {}).get("id") or "")]}
            for r in sorted(rows, reverse=True)],
        "dev.zha_unseen", now, note=True)
    rows = [e["at"] for e in entries]
    if not rows:
        return []
    longest, first = rows[0][:2]
    by_kind: dict[str, list[str]] = {}
    for _age, name, kind, _entity, _cell in rows:
        by_kind.setdefault(kind, []).append(name)
    # Each with when it was last heard and, where something says, the battery
    # it takes: this row is the only one about it.
    said = [f"{name}, last heard {when(max(0.0, now - age * 86400))}"
            + (f", battery type {cell}" if cell else "")
            for age, name, _kind, _entity, cell in rows]
    # To Do's words for it, from the devices and the job, never cut out of
    # the fix below (`network.todo_words`, #879).
    todo_text, todo_line = network.todo_words(list(by_kind), by_kind)
    # The step for what each one is (#1326): a plugged-in router silent
    # for a week has lost its power, never its battery.
    steps = []
    if "zigbee_mains" in by_kind:
        steps.append("A plugged-in device this quiet has usually lost its "
                     "power: check the socket or wall switch it is on.")
    if "zigbee" in by_kind:
        steps.append("A battery device this quiet has usually run its "
                     "battery down or dropped off the mesh — press its "
                     "button to wake it. If it does not come back, re-pair "
                     "it near the coordinator, then move it back.")
    return [{
        "text": "Zigbee devices have stopped checking in",
        # One device is named in its own headline, with how long (#1326);
        # the text stays the key whatever the list holds.
        **({"headline": f"{first} has not checked in for "
                        f"{numfmt.count(int(longest), 'day')}"}
           if len(rows) == 1 else {}),
        "detail": (f"{network.list_said(said)}. The quietest has been silent "
                  f"for {numfmt.count(int(longest), 'day')}."
                  if len(rows) > 1 else f"{said[0]}.")
                  + (f" {left_out.said(out)}" if out else ""),
        "fix": " ".join(steps),
        "todo_text": todo_text,
        "todo_line": todo_line,
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
        # Every device it lists, so a card about one of them is known to be
        # about the same thing (`findings_store._fold_devices`).
        **({"items": [r[3] for r in rows if r[3]]}
           if any(r[3] for r in rows) else {}),
        **left_out.fields(house, "dev.zha_unseen", entries, out),
    }]


CHECKS = [
    {"id": "dev.unavailable", "area": "devices", "title": "Devices unavailable for a day",
     "needs": ("states", "registry"), "run": unavailable},
    {"id": "dev.battery_low", "area": "devices", "title": "Batteries low or gone quiet",
     "needs": ("states", "registry"), "run": battery_low},
    {"id": "dev.implausible", "area": "devices", "title": "Impossible sensor readings",
     "needs": ("states", "registry"), "run": implausible},
    {"id": "dev.frozen", "area": "devices", "title": "Sensors frozen on one value",
     "needs": ("states", "registry", "stats"), "run": frozen,
     # A week of one value read off a recorder that is missing rows is a
     # week of holes: skipped (never "it went away") while the history
     # probe says the recorder is incomplete — `checks.run_all`.
     "reads_history": True},
    {"id": "dev.restored", "area": "devices", "title": "Entities with no integration",
     "needs": ("states", "registry", "config_entries"), "run": restored},
    {"id": "dev.zwave_dead", "area": "networks", "title": "Z-Wave nodes marked dead",
     "needs": ("states", "registry"), "run": zwave_dead},
    {"id": "dev.zha_unseen", "area": "networks", "title": "Zigbee devices gone quiet",
     "needs": ("zha_devices",), "run": zha_unseen},
]
