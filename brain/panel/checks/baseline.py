"""Checks that need to know what is normal here.

Everything in the other check modules asks a question with a fixed
answer: an entity exists or it does not, a backup is a week old or it is
not. These ask a question whose answer is different in every house — is
this reading odd *for this house, at this hour* — and they can only do
that because `panel/baselines.py` measured it first.

The threshold is in **spreads of that entity's own history**, which is
what makes one number work across a freezer, a water meter and a boiler.
It is not a standard deviation: the spread is a median absolute
deviation, which for ordinary data runs about two thirds of one, so the
bar here is higher than the number looks.

The floors matter more here than anywhere else in the package, because
this is the check most able to fire on a healthy house: a reading is odd
only well outside the band, only where the baseline has real samples
behind it, and only where the entity is one whose oddness nothing else
already reports.
"""
from __future__ import annotations

import math
import re

import numfmt

from . import chores, devices
from . import _unusual
from ._util import (House, domain_of, explained_range, in_unit_of,
                    join_names, num, parse_ts, state_words, when)

# Six spreads. On ordinary data a MAD is about 0.67 of a standard
# deviation, so this is roughly four sigma — rare enough that a house
# with three hundred sensors is not handed a row a day.
UNUSUAL_SPREADS = 6.0
# Where the hour-of-week bucket had nothing and the answer came from the
# entity's whole history, the band is wider by construction (it spans
# every hour of the week), so the bar goes up with it.
UNUSUAL_SPREADS_OVERALL = 9.0
# An hour-of-the-week bucket holds one reading a week, so over four weeks it
# holds four, and four readings that happened to agree make a band narrower
# than the sensor's ordinary days. Under this many, a reading has to be
# outside the whole month's range as well (`outside_month`), by the bar
# `resident._judged` holds a case to: what the sensor reads on other days
# is not unusual for it.
FEW_WEEKS = 8
MONTH_SPREADS = 3.0
# A reading that climbs and resets is judged by its lowest and highest of the
# month, two spreads either side of the middle: past them by a quarter of
# that whole range.
CYCLE_SPREADS = 3.0
# A reading has to be outside its band by something a person would
# notice, not merely by arithmetic: a temperature 6 spreads out of a band
# 0.02 wide is 0.12 degrees. The number is in the reading's own unit, so
# one constant meant 0.5 W, 0.5 lx and 0.5 ppm as readily as half a
# degree — nothing at all on a meter that moves in hundreds. The table
# names the units whose "noticeable" is plainly different; anything else
# keeps the old half a unit, which is the cautious direction for a floor
# that only ever stands a row down.
MIN_ABSOLUTE_MOVE = 0.5
MIN_MOVE_BY_UNIT = {
    "°C": 0.5, "K": 0.5, "°F": 1.0,
    "%": 2.0,
    "W": 20.0, "kW": 0.02, "VA": 20.0, "A": 0.2, "mA": 200.0, "V": 3.0,
    "lx": 20.0,
    "ppm": 50.0, "ppb": 20.0, "μg/m³": 5.0,
    "hPa": 1.0, "mbar": 1.0, "Pa": 100.0, "kPa": 0.1, "inHg": 0.03,
    "psi": 0.2, "bar": 0.02,
    "dB": 3.0, "dBA": 3.0, "dBm": 5.0,
    "L/min": 0.5, "L/h": 10.0, "m³/h": 0.05, "gal/min": 0.2,
}


def min_move(unit: str | None, default: float = MIN_ABSOLUTE_MOVE) -> float:
    """The smallest move worth a row, in this reading's own unit.

    Shared with `forecast.decline`, whose floor had the same unitless
    half a unit for the same reason.
    """
    # Home Assistant writes the Greek mu (U+03BC); older versions and some
    # integrations the micro sign (U+00B5), which looks the same.
    return MIN_MOVE_BY_UNIT.get(
        str(unit or "").strip().replace("\u00b5", "\u03bc"), default)
# More than this and the house is not unusual, the baseline is: a
# heating season starting, a meter replaced, a fortnight of samples
# describing a different life. Reporting fifty rows would be reporting
# the measurement rather than the house.
MAX_ROWS = 4

# Whose oddness something else already answers, better.
COVERED_BY_ANOTHER_CHECK = frozenset({"battery"})
# Entities that live in the settings pages. Their readings are real and
# nobody wants a finding about a signal strength that dipped.
BACKGROUND_CATEGORIES = frozenset({"diagnostic", "config"})
# The only state class for which "outside its usual range" means
# anything. See `eligible`.
MEASURED_CLASSES = frozenset({"measurement"})
# A reading this far into a drift is explained by the drift, and
# `forecast.decline` has the fix that matters on it.
DRIFT_SPREADS = 4.0

# --- readings that are not a measurement of the house -------------------
# `state_class: measurement` says the recorder keeps a mean, not that the
# number is something in the house moving. Both checks here spend a row
# cap, and past it they say nothing at all — so one print job, a weather
# integration's forecast and a runtime counter that resets at midnight
# were enough to stand the whole check down on a house with a real fault
# in it. Each exclusion is checkable evidence first (the integration, the
# unit, the device class), and a name only in the cheap direction (whole
# words: a missed unusual reading costs one card, a false one the list).
# A span is a configured or last-measured figure — a timer's length, how
# long the last run took, time at home today — never a quantity that is
# unusual for this hour of the week.
SPAN_CLASSES = frozenset({"duration", "timestamp", "date", "enum"})
SPAN_UNITS = frozenset({"ms", "s", "min", "h", "d", "w"})
# A print job's numbers are the job's, and so are a printer's heaters
# (unusual every time it prints).
PRINTER_PLATFORMS = devices.PRINTER_PLATFORMS
JOB_WORDS = frozenset({"progress", "layer", "layers", "remaining",
                       "elapsed", "eta", "job"})
# A counter that resets every midnight is high at 23:00 and zero at 00:05
# by construction.
DAILY_WORDS = frozenset({"today", "yesterday", "daily"})
# A device's own electrical or radio figure — an element's resistance, a
# radio's received power — says how the device is, not how the house is,
# and its band moves with the device's duty rather than the hour of the week.
DEVICE_UNITS = frozenset({"Ω", "kΩ", "MΩ", "mΩ", "ohm", "ohms", "dBm"})
# A part of a machine: a heat pump's coil, an evaporator, the air in its
# ducts. Each swings with the machine's cycle, which is the machine working.
MACHINE_WORDS = frozenset({"coil", "evaporator", "condenser", "refrigerant",
                           "plenum", "duct", "ducts", "flue", "lineset"})
MACHINE_PHRASES = ("supply air", "return air", "discharge air",
                   "liquid line", "suction line", "air handler")


def _name_words(house: House, eid: str, st: dict) -> list[list[str]]:
    attrs = st.get("attributes") or {}
    reg = house.registry.get(eid) or {}
    return [[w for w in re.split(r"[^a-z0-9]+", str(name or "").lower()) if w]
            for name in (attrs.get("friendly_name"), reg.get("name"),
                         reg.get("original_name"), eid.split(".", 1)[-1])]


# A drift is a finding only where its cause could be inside the house. The
# producer scorecard read 0 confirmed against 3 marked Wrong, and the rows
# were the grid's carbon intensity falling over a month, a car's charge
# level following how far somebody drove, and soil drying out in a dry
# spell — each a real drift, measured correctly, about something the house
# does not control and no device in it is doing wrong. What they have in
# common is checkable: what they measure is outside (the weather's own
# classes, the soil), a tariff or an intensity per unit of energy (the
# grid, not the meter), something a person carries (a phone, or a device
# that also reports where it is), or a weather or grid integration's
# figure. A freezer, a room, a boiler's pressure stay — those are what the
# check is for. Each is a guess in the cheap direction: a missed drift on
# one of these costs one card, and a false one is the list.
OUTSIDE_CLASSES = frozenset({
    "moisture", "precipitation", "precipitation_intensity", "wind_speed",
    "wind_direction", "irradiance", "illuminance", "atmospheric_pressure",
    "aqi", "pm1", "pm10", "pm25", "ozone", "nitrogen_dioxide",
    "sulphur_dioxide", "monetary", "distance", "speed",
})
OUTSIDE_PLATFORMS = frozenset({
    "mobile_app", "met", "met_eireann", "openweathermap", "accuweather",
    "pirateweather", "tomorrowio", "nws", "buienradar", "smhi", "ipma",
    "aemet", "environment_canada", "meteo_france", "bom", "open_meteo",
    "weatherkit", "weatherflow", "weatherflow_cloud", "co2signal",
    "electricity_maps", "nordpool", "entsoe", "astroweather", "weatherbit",
    "visual_crossing", "meteoblue", "openuv", "sun", "moon", "season",
    # Relays of data about somewhere else entirely: space weather (solar
    # flux, the Kp index, X-ray flares), outdoor air quality, pollen and
    # aircraft overhead. Their numbers move with the sun, the wind and the
    # season, never with the hour of this house's week.
    "noaa_space_weather", "waqi", "airnow", "airvisual", "luftdaten",
    "iqvia", "opensky",
})
# A label somebody gave an entity that says the same thing: they filed it
# under the weather. Matched on the label id's whole words, since a label
# named "Weather" has the id `weather` and one named "Space weather" has
# `space_weather`.
OUTSIDE_LABEL_WORDS = frozenset({"weather", "forecast", "outdoor", "outside"})
# A tariff or an intensity: anything per kWh/MWh/Wh, which is the grid's
# number rather than the house's.
_PER_ENERGY = re.compile(r"/\s*[kmg]?wh$", re.I)
# Words that cannot mean a thing indoors. Not "grid" (a grid power meter
# is the house's own draw), not "carbon" (a carbon monoxide detector), not
# "external" (a freezer's external probe).
OUTSIDE_WORDS = frozenset({"outdoor", "outside", "exterior", "soil",
                           "weather", "forecast"})


def outside_cause(house: House, eid: str, st: dict, unit: str) -> str:
    """Why a drift on this reading is not the house's, or "" when it may be."""
    attrs = st.get("attributes") or {}
    reg = house.registry.get(eid) or {}
    if str(attrs.get("device_class") or "") in OUTSIDE_CLASSES:
        return "what it measures is outside"
    if _PER_ENERGY.search(str(unit or "").strip()):
        return "a tariff or intensity per unit of energy"
    if str(reg.get("platform") or "") in OUTSIDE_PLATFORMS:
        return "a weather, grid or phone integration"
    for label in reg.get("labels") or ():
        if set(re.split(r"[^a-z0-9]+", str(label).lower())) & OUTSIDE_LABEL_WORDS:
            return "labelled as weather or outdoors"
    device = reg.get("device_id")
    if device and any(e.get("device_id") == device
                      and str(e.get("entity_id") or "").startswith("device_tracker.")
                      for e in house.entities):
        return "a device somebody carries"
    for name in (attrs.get("friendly_name"), reg.get("name"),
                 reg.get("original_name"), eid.split(".", 1)[-1]):
        if set(re.split(r"[^a-z0-9]+", str(name or "").lower())) & OUTSIDE_WORDS:
            return "named as outdoors"
    import thermal  # noqa: PLC0415 — panel-local, like checks/thermal.py
    if thermal._area_is_outdoors(house.area_of(eid)):  # noqa: SLF001
        return "in an area called outdoors"
    return ""


# --- soil moisture after rain -------------------------------------------
# An outdoor soil-moisture reading climbs when it rains: that is the soil
# getting wet, not water where it should not be, and the rule that stands
# in for a look while looks are paused (`budget_lane`, held to this
# check's bar) raised soil sensors "higher than their usual range" the
# morning after every shower. A soil reading is decided from structure: a
# `sensor` of class `moisture` reading a percentage (a leak detector is a
# `binary_sensor`), in an area named as outdoors (`thermal.
# OUTDOOR_AREA_WORDS`) or labelled weather or outdoors — or, anywhere but
# a room something heats, one `base.unusual` already reads as outside (a
# weather integration's, or named for the soil). Rain is read off the
# house's own weather: a weather entity's condition (Home Assistant's fixed
# vocabulary, never free text) or a precipitation sensor rising. With no
# weather to read, nothing changes.
RAIN_CONDITIONS = frozenset({"rainy", "pouring", "lightning-rainy"})
# How long after rain a wet soil reading is the rain.
AFTER_RAIN_H = 48.0
RAIN_CLASSES = frozenset({"precipitation", "precipitation_intensity"})


def soil_moisture(house: House, eid: str) -> bool:
    """Whether ``eid`` is an outdoor soil-moisture level (see above)."""
    if domain_of(eid) != "sensor":
        return False
    attrs = (house.states.get(eid) or {}).get("attributes") or {}
    reg = house.registry.get(eid) or {}
    klass = str(attrs.get("device_class") or reg.get("device_class")
                or reg.get("original_device_class") or "")
    if klass != "moisture" or str(
            attrs.get("unit_of_measurement") or "").strip() != "%":
        return False
    for label in reg.get("labels") or ():
        if set(re.split(r"[^a-z0-9]+", str(label).lower())) & OUTSIDE_LABEL_WORDS:
            return True
    import thermal  # noqa: PLC0415 — panel-local, like checks/thermal.py
    if thermal._area_is_outdoors(house.area_of(eid)):  # noqa: SLF001
        return True
    # An orchard, a lawn, a vegetable bed: an area the house names some
    # other way (#2488). Never a room something heats — a plant pot in the
    # living room is watered, not rained on — and otherwise only where the
    # reading says what it is the way `base.unusual` reads it: a weather
    # integration's, or named for the soil or the outdoors.
    from . import thermal as climate  # noqa: PLC0415 — read lazily
    if house.area_id_of(eid) in climate.heated_areas(house):
        return False
    if str(reg.get("platform") or "") in OUTSIDE_PLATFORMS:
        return True
    st = house.states.get(eid) or {}
    return any(set(words) & OUTSIDE_WORDS
               for words in _name_words(house, eid, st))


def rain_sources(states: dict) -> list[str]:
    """The entities rain is read from: weather entities and precipitation
    sensors, sorted."""
    out = []
    for eid, st in (states or {}).items():
        attrs = (st or {}).get("attributes") or {}
        if eid.startswith("weather.") or (
                eid.startswith("sensor.")
                and str(attrs.get("device_class") or "") in RAIN_CLASSES):
            out.append(eid)
    return sorted(out)


def _row_time(row: dict) -> float | None:
    return parse_ts(row.get("last_changed") or row.get("last_updated"))


def last_rain(history: dict, states: dict, now: float) -> dict | None:
    """When it last rained here, off the rain sources' history
    (``{entity_id: rows}``, `/history/period` rows) and their states now:
    ``{"at", "source"}``, ``{}`` when they were read and say no rain, or
    None when the house has nothing to read rain from.

    A weather entity is raining while its condition is one of
    `RAIN_CONDITIONS` (until the next row, or now); a precipitation-rate
    sensor while it reads above zero; an accumulated precipitation sensor
    when it rises (a reset to zero is not rain)."""
    ids = rain_sources(states)
    if not ids:
        return None
    best: dict = {}
    for eid in ids:
        attrs = (states.get(eid) or {}).get("attributes") or {}
        klass = str(attrs.get("device_class") or "")
        rows = [r for r in (history or {}).get(eid) or ()
                if isinstance(r, dict) and _row_time(r) is not None]
        rows.sort(key=_row_time)
        live = dict(states.get(eid) or {})
        if live.get("state") is not None:
            rows.append({**live, "_now": True})
        prev = None
        for i, row in enumerate(rows):
            state = str(row.get("state") or "")
            when = now if row.get("_now") else _row_time(row)
            end = now if i == len(rows) - 1 else (
                now if rows[i + 1].get("_now") else _row_time(rows[i + 1]))
            rained_at = None
            if eid.startswith("weather."):
                if state in RAIN_CONDITIONS:
                    rained_at = end
            else:
                value = num(state)
                if klass == "precipitation_intensity":
                    if value is not None and value > 0:
                        rained_at = end
                elif value is not None and prev is not None and value > prev:
                    rained_at = when
                prev = value if value is not None else prev
            if rained_at is not None and rained_at > best.get("at", 0.0):
                best = {"at": float(min(rained_at, now)), "source": eid}
    return best


def after_rain(house: House, eid: str, now: float,
               rain: dict | None) -> str:
    """Why a high reading on this soil-moisture sensor is the rain, or "".

    ``rain`` is `last_rain`'s answer; None (no weather to read) or a
    sensor that is not an outdoor soil reading is "", so the reading is
    judged as before."""
    if not soil_moisture(house, eid):
        return ""
    return rain_said(rain, now, house.label)


def rain_said(rain: dict | None, now: float, name_of=None) -> str:
    """"it rained 5 hours ago (Home), so wet soil is the rain, …" while
    `last_rain`'s answer is within `AFTER_RAIN_H` of ``now``, else ""."""
    if not isinstance(rain, dict) or not rain.get("at"):
        return ""
    hours = (now - float(rain["at"])) / 3600.0
    if hours > AFTER_RAIN_H:
        return ""
    said = ("it is raining" if hours < 1
            else f"it rained {numfmt.count(round(hours), 'hour')} ago")
    source = str(rain.get("source") or "")
    name = str(rain.get("name") or (name_of(source) if name_of and source
                                     else ""))
    return (f"{said}{f' ({name})' if name else ''}, so wet soil is the "
            "rain, not water where it should not be")


def not_a_house_reading(house: House, eid: str, st: dict) -> str:
    """Why this reading is not a measurement of the house, or "" when it is.

    Shared by `base.unusual` and `forecast.decline` through `eligible`,
    and asked BEFORE either check's row cap, which is the point: a row
    spent on a forecast is a row the cap counts.
    """
    attrs = st.get("attributes") or {}
    reg = house.registry.get(eid) or {}
    platform = str(reg.get("platform") or "")
    if platform in devices.SELF_PLATFORMS:
        return "brAIn's own sensor"
    # A machine that cycles is bimodal — near nothing, then hundreds of
    # watts for hours — and an hour-of-the-week mean lands between the two
    # where it never is: a dehumidifier running its usual morning 700 W
    # was "218,300 times its normal variation" against a usual 0.07 W. The
    # appliance store holds a measured idle/busy profile for exactly these
    # sensors and is the authority on them (`chore.waiting` reads it), so a
    # profiled sensor is not a band reading. Read off the snapshot the pass
    # already holds; a snapshot with no store profiles nothing.
    profiled = (house.snap.get("appliances") or {}).get("entities")
    if isinstance(profiled, dict) and eid in profiled:
        return "an appliance brAIn measures by its own on/off shape"
    # And the same machine with no profile yet — a washer the nightly cap
    # never read, one too new to have run three times — is still a machine
    # that cycles: a power reading named for a washer, dryer or dishwasher,
    # or one whose device carries a status saying it runs jobs. The
    # vocabulary is `chores`', so the two checks cannot disagree about which
    # machines those are.
    if chores.is_cycle_reading(attrs) and chores.cycling_machine(house, eid):
        return "a machine that runs in cycles"
    # A printer's heater is hot every time it prints and at room
    # temperature otherwise: an hour-of-the-week band is a judgement about
    # when somebody prints. `base.heater_idle` reads the printer's own
    # status instead, and files the one case that matters — hot while idle.
    if devices.printer_heater(house, eid):
        return "a printer's heater, judged by whether the printer is printing"
    if platform in PRINTER_PLATFORMS:
        return "a printer's job"
    # A computer's processor or drive follows its load, not the hour of
    # the house's week: 100 °C under a nightly backup is the machine
    # working. Narrower than `dev.implausible`'s hot gate on purpose — a
    # tank or a probe in a room is still a reading worth a band.
    if devices.computer_temperature(house, eid):
        return "a computer's own temperature, which follows its load"
    if devices.is_setpoint(house, eid, st):
        return "a setpoint somebody chose"
    if str(attrs.get("device_class") or "") in SPAN_CLASSES:
        return "a span, not a quantity"
    if str(attrs.get("unit_of_measurement") or "").strip() in SPAN_UNITS:
        return "a span, not a quantity"
    if str(attrs.get("unit_of_measurement") or "").strip() in DEVICE_UNITS:
        return "a device's own electrical or radio reading"
    for words in _name_words(house, eid, st):
        found = set(words)
        said = " ".join(words)
        if found & MACHINE_WORDS or any(p in said for p in MACHINE_PHRASES):
            return "a part of a machine, which swings with its cycle"
        if found & DAILY_WORDS:
            return "a counter that resets daily"
        if found & JOB_WORDS and found & devices._PAIR_WORDS:  # noqa: SLF001
            return "a printer's job"
    unit = attrs.get("unit_of_measurement") or ""
    return outside_cause(house, eid, st, unit)


# Several sensors of one kind that all moved the same way at once are the
# environment moving — a season turning, a heating system switched on —
# and not one device. More than this many in a group is the weather.
SAME_GROUP_MAX = 2


def moved_together(hits: list, group_of, direction_of=None,
                   limit: int = SAME_GROUP_MAX) -> list:
    """The hits that moved with more than ``limit`` others of their group.

    ``group_of(hit)`` names the kind (a device class, a unit) and
    ``direction_of(hit)`` the way it moved; with no direction the group
    alone counts. One rule for the two checks that need it, so
    `base.unusual` and `forecast.decline` cannot disagree about what a
    season looks like.
    """
    def key(hit):
        return (group_of(hit), direction_of(hit) if direction_of else 0)
    counts: dict = {}
    for hit in hits:
        counts[key(hit)] = counts.get(key(hit), 0) + 1
    return [h for h in hits if counts[key(h)] > limit]


def eligible(house: House, eid: str, st: dict) -> bool:
    """Whether a reading from this entity is worth reporting on at all.

    Shared with `forecast.decline`, which reports the same kind of thing
    about the same kind of entity — the rule this package keeps returning
    to, and the reason `dev.unavailable` and `dev.zwave_dead` share a
    helper rather than each keeping a list of dead nodes.
    """
    if st.get("state") in ("unavailable", "unknown", None):
        return False
    if not house.enabled(eid):
        return False
    reg = house.registry.get(eid) or {}
    if reg.get("hidden_by"):
        return False
    if str(reg.get("entity_category") or "") in BACKGROUND_CATEGORIES:
        return False
    attrs = st.get("attributes") or {}
    if str(attrs.get("device_class") or "") in COVERED_BY_ANOTHER_CHECK:
        return False
    # A `total_increasing` meter is higher than it has ever been every
    # hour of its life; that is what the class means, so "far above its
    # usual" is a statement about arithmetic rather than about the house.
    # The band's own spread widens with the ramp and mostly hides this,
    # which is worse than it sounds: it means the check is quiet by
    # accident rather than on purpose, and a meter that resets is not.
    if str(attrs.get("state_class") or "") not in MEASURED_CLASSES:
        return False
    # A thermometer reading 99°C is IMPOSSIBLE before it is unusual, and
    # `dev.implausible` says so with the better fix on it. Two checks on
    # one sensor under two different fixes is how a list stops being
    # read — the same rule `dev.unavailable` follows for a dead Z-Wave
    # node, and they share the question so they cannot disagree about it.
    if devices.out_of_range(st, eid, house.world, house):
        return False
    if domain_of(eid) != "sensor":
        return False
    return not not_a_house_reading(house, eid, st)


# --- a room's own dehumidifier ------------------------------------------
# Humidity far below its band right after the room's dehumidifier ran is
# the machine doing what it is for. Decided from the live states the pass
# already holds: a `humidifier` whose device class says dehumidifier, or —
# the fallback, a whole-word name gate in the cheap direction (a missed
# dry room costs one card, a false one the list) — anything whose own
# name or device's name says dehumidifier, on or drawing power. "Recently"
# is the last change of an off one: humidity takes hours to come back.
DEHUMIDIFIER_WORDS = frozenset({"dehumidifier", "dehumidifiers",
                                "dehumidifer", "dehumidifying",
                                "dehumidiser", "dehumidisers",
                                "dehumidising"})
DEHUMIDIFIER_RECENT_S = 6 * 3600
# A plug resting at standby is not a machine running.
DEHUMIDIFIER_RUNNING_W = 20.0
DEHUMIDIFIER_SWITCHED = frozenset({"switch", "input_boolean", "fan",
                                   "humidifier", "climate", "binary_sensor"})


def _says_dehumidifier(house: House, eid: str) -> bool:
    st = house.states.get(eid) or {}
    dev = house.device_of(eid) or {}
    names = (house.name(eid), eid, dev.get("name"), dev.get("name_by_user"),
             (house.registry.get(eid) or {}).get("original_name"))
    words = set()
    for name in names:
        words |= set(w for w in re.split(r"[^a-z0-9]+", str(name or "").lower())
                     if w)
    if words & DEHUMIDIFIER_WORDS:
        return True
    attrs = st.get("attributes") or {}
    return (domain_of(eid) == "humidifier"
            and str(attrs.get("device_class") or "") == "dehumidifier")


def _dehumidifier_running(house: House, eid: str, now: float) -> bool:
    st = house.states.get(eid) or {}
    state = str(st.get("state") or "")
    dom = domain_of(eid)
    if dom == "sensor":
        attrs = st.get("attributes") or {}
        if str(attrs.get("device_class") or "") != "power":
            return False
        try:
            watts = float(state)
        except (TypeError, ValueError):
            watts = 0.0
        unit = str(attrs.get("unit_of_measurement") or "W")
        if unit == "kW":
            watts *= 1000.0
        if watts >= DEHUMIDIFIER_RUNNING_W:
            return True
        return _ran_recently(house, eid, now)
    if dom not in DEHUMIDIFIER_SWITCHED:
        return False
    if state in ("on", "dry", "auto", "heat_cool", "cool"):
        return True
    if state != "off":
        return False
    changed = parse_ts(st.get("last_changed"))
    return changed is not None and 0 <= now - changed <= DEHUMIDIFIER_RECENT_S


def _ran_recently(house: House, eid: str, now: float) -> bool:
    """Whether the appliance store's own shape for this power sensor says
    it ran within `DEHUMIDIFIER_RECENT_S` — the five-minute readings the
    checks pass already fetched for `chore.waiting`, never a new read."""
    store = house.snap.get("appliances") or {}
    shape = (store.get("entities") or {}).get(eid)
    points = (store.get("recent") or {}).get(eid)
    if not shape or not points:
        return False
    try:
        import appliances  # noqa: PLC0415 — the package stays importable without it
        found = appliances.state_at(shape, points, now)
    except Exception:  # noqa: BLE001 — a stand-down, never a reason to fail
        return False
    if found.get("state") == appliances.RUNNING:
        return True
    # With no state its meter went offline while it was running, and `since`
    # is when it was last seen at it.
    ended = float(found.get("finished_at") or 0.0) or (
        0.0 if found.get("state") else float(found.get("since") or 0.0))
    return bool(ended) and 0 <= now - ended <= DEHUMIDIFIER_RECENT_S


def dehumidified(house: House, eid: str, now: float) -> str:
    """The name of a dehumidifier in `eid`'s room that is running or ran
    within `DEHUMIDIFIER_RECENT_S`, or "" — read off the live states and
    registries the pass already has, never a fetch."""
    area = house.area_id_of(eid)
    if not area:
        return ""
    for other in sorted(house.states):
        if other == eid or house.area_id_of(other) != area:
            continue
        if not house.enabled(other):
            continue
        if _says_dehumidifier(house, other) and _dehumidifier_running(
                house, other, now):
            return house.name(other)
    return ""


# What in a room can move a reading of each kind. A fix that says "look at
# what it is measuring" under every row is a sentence nobody can act on; one
# that names the dehumidifier in the same room is a place to look. Domains
# that act on the quantity count whatever they are called; a switch or a
# sensor counts only when its name says it is one of those machines (a
# smart plug carries no class for what is plugged into it).
RELATED_ACTORS = {
    "humidity": ({"humidifier", "fan", "climate"},
                 {"dehumidifier", "humidifier", "extractor", "ventilation",
                  "fan", "dryer"}),
    "temperature": ({"climate", "water_heater", "fan"},
                    {"heater", "radiator", "heating", "boiler", "fan",
                     "aircon", "ac"}),
    "carbon_dioxide": ({"fan", "climate"},
                       {"fan", "extractor", "ventilation", "purifier"}),
    "volatile_organic_compounds": ({"fan"},
                                   {"fan", "extractor", "purifier"}),
    "pm25": ({"fan"}, {"fan", "extractor", "purifier"}),
    "pm10": ({"fan"}, {"fan", "extractor", "purifier"}),
    "illuminance": ({"light", "cover"}, set()),
}
NAMED_ACTOR_DOMAINS = frozenset({"switch", "sensor", "binary_sensor",
                                 "input_boolean", "fan", "humidifier",
                                 "climate"})
RELATED_MAX = 2


# A sensor named for one of those machines is a READING of the machine,
# not the machine: a "Dehumidifier power" sensor says when it ran, and is
# named as that — never told it was "running or off" itself. Only these
# classes say anything about when a machine ran; a "Fan temperature"
# sensor says nothing about the fan.
MACHINE_READING_CLASSES = frozenset({"power", "energy", "current", "running",
                                     "power_factor", ""})


def related_nearby(house: House, eid: str, st: dict
                   ) -> tuple[list, list, list]:
    """(machines that can move this reading, sensors measuring the same,
    readings that say when one of those machines ran) in the same area as
    `eid`, by friendly name, stable order.

    Read off the registries the pass already has, so the fix names what is
    there rather than guessing; an entity with no area has no neighbours.
    """
    area = house.area_id_of(eid)
    if not area:
        return [], [], []
    attrs = st.get("attributes") or {}
    klass = str(attrs.get("device_class") or "")
    domains, words = RELATED_ACTORS.get(klass, (set(), set()))
    own_device = (house.registry.get(eid) or {}).get("device_id")
    actors, peers, traces = [], [], []
    for other in sorted(house.states):
        if other == eid or house.area_id_of(other) != area:
            continue
        if not house.enabled(other):
            continue
        other_st = house.states.get(other) or {}
        other_attrs = other_st.get("attributes") or {}
        dom = domain_of(other)
        name = house.name(other)
        if dom in domains:
            actors.append(name)
            continue
        if dom in NAMED_ACTOR_DOMAINS and words:
            found = set(re.split(r"[^a-z0-9]+", f"{name} {other}".lower()))
            if found & words:
                if dom in ("sensor", "binary_sensor"):
                    if (str(other_attrs.get("device_class") or "")
                            in MACHINE_READING_CLASSES
                            and other_attrs.get("device_class") != klass):
                        traces.append(name)
                    continue
                actors.append(name)
                continue
        if (dom == "sensor" and klass
                and other_attrs.get("device_class") == klass
                and (house.registry.get(other) or {}).get("device_id")
                != own_device):
            # "Compare it with" a thermometer that does not read the room's
            # air (the owner's mark, or the heat model's verdict that it is
            # a machine's or is kept warm) sends somebody to a reading that
            # cannot answer whether the room changed (#1131).
            if klass == "temperature" and house.room_air_verdict(other)[0]:
                continue
            peers.append(name)
    return (list(dict.fromkeys(actors))[:RELATED_MAX],
            list(dict.fromkeys(peers))[:RELATED_MAX],
            list(dict.fromkeys(traces))[:RELATED_MAX])


# One action. The card already carries Ignore, and a fix that also told
# somebody to press it was two errands in one sentence. No stock list of
# causes: brAIn does not know this house had a guest, so it does not say so.
GENERIC_FIX = ("Look at what it is measuring for a change brAIn cannot see, "
               "such as something added, moved or used differently near "
               "it.")


def outdoor_reading(house: House, klass: str) -> str:
    """What the snapshot already says it is outside, for a reading of the
    room's air, or "". Pure over the snapshot: the thermal model's outdoor
    reference for a temperature, and a weather entity's own attribute for
    a temperature or a humidity. Nothing is fetched."""
    if klass == "temperature":
        ref = str((house.snap.get("thermal") or {}).get("outdoor") or "")
        st = house.states.get(ref) or {}
        value = num(st.get("state"))
        if ref and value is not None:
            unit = str((st.get("attributes") or {}).get(
                "unit_of_measurement") or "")
            return f"{house.name(ref)} reads {numfmt.quantity(value, unit)}"
    key = {"temperature": "temperature", "humidity": "humidity"}.get(klass)
    if not key:
        return ""
    for weid in sorted(house.states):
        if not weid.startswith("weather."):
            continue
        wattrs = (house.states.get(weid) or {}).get("attributes") or {}
        value = num(wattrs.get(key))
        if value is None:
            continue
        unit = ("%" if key == "humidity"
                else str(wattrs.get("temperature_unit") or ""))
        return (f"the weather for {house.name(weid)} has it at "
                f"{numfmt.quantity(value, unit)} outside")
    return ""


def unusual_fix(house: House, eid: str, st: dict) -> str:
    """The fix for one unusual reading, naming what is nearby when there is.

    A reading is measured, never run: the machines in the room that drive
    it are named as what to look at, a sensor that says when one of them
    ran is named as that, and the outdoor reading is offered beside them
    when the snapshot has one.
    """
    actors, peers, traces = related_nearby(house, eid, st)
    room = house.area_of(eid)
    where = f" in the {room}" if room else ""
    klass = str((st.get("attributes") or {}).get("device_class") or "")
    outside = outdoor_reading(house, klass)
    outside_said = f" Compare it with outside: {outside}." if outside else ""
    if actors:
        one = len(actors) == 1
        said = (f"Look at what drives it{where}: {join_names(actors)}. A "
                f"change in when {'it' if one else 'they'} ran or how "
                f"{'it was' if one else 'they were'} set is the likeliest "
                "reason.")
        if traces:
            said += (f" {join_names(traces)} "
                     f"{'shows' if len(traces) == 1 else 'show'} when it ran.")
        return f"{said}{outside_said}"
    if peers:
        return (f"Compare it with {join_names(peers)}{where}: if that moved "
                "too, something in the room changed; if not, the sensor "
                f"itself may be at fault.{outside_said}")
    if outside:
        return f"{GENERIC_FIX}{outside_said}"
    return GENERIC_FIX


# How wide "usually" is, in spreads either side of the middle. A MAD is
# about two thirds of a standard deviation, so two of them is the band
# most ordinary readings sit in.
USUAL_BAND_SPREADS = 2.0


def usual_range(found: dict, unit: str) -> str:
    """What a reading normally is, in its own units — never as a ratio.

    The detail used to say "That is N times its normal variation", and a
    near-flat sensor has a variation close to nothing, so the house's own
    photographs printed "1,109,306 times its normal variation": a number
    with a denominator nobody can see, and no idea of what is normal. A
    range in the reading's own units says it, and a band so narrow it
    rounds to one number is said as that number."""
    median = float(found.get("median") or 0.0)
    spread = abs(float(found.get("spread") or 0.0)) * USUAL_BAND_SPREADS
    low, high = median - spread, median + spread
    # A reading that is never negative is never usually negative: a plug
    # resting on 0 W "usually reads between −0.4 W and 0.4 W" is noise. A
    # thermometer, a level in decibels or a sensor that reads below zero
    # right now goes there in earnest.
    if median >= 0 and low < 0 <= float(found.get("value") or 0.0) \
            and not numfmt.temperature_unit(unit) \
            and not str(unit or "").startswith("dB"):
        low = 0.0
    flat = high - low < min_move(unit)
    # The reading, its usual and the band's two ends, all in one unit.
    (_now, median, low, high), unit = numfmt.one_unit(
        [float(found.get("value") or 0.0), median, low, high], unit)
    lo_text = numfmt.quantity(low, unit)
    hi_text = numfmt.quantity(high, unit)
    # A band narrower than the smallest move this check would ever report
    # is a reading that holds one value: "between 0% and 0.000099%" is the
    # ratio's problem said in a different shape.
    if lo_text == hi_text or flat:
        return f"about {numfmt.quantity(median, unit)}"
    return f"between {lo_text} and {hi_text}"


def judged(value: float, baseline: dict, bucket: int) -> dict | None:
    """`baselines.deviation` as this check reads it: by the hour of the week,
    or, for a reading that climbs and resets (`baselines.cycle`), by the
    lowest and highest it has been all month. Its reset keeps to no hour, so
    an hour's few readings say only where it happened to be."""
    import baselines  # noqa: PLC0415 — the package stays importable without it

    ends = baseline.get("cycle") if isinstance(baseline, dict) else None
    if not isinstance(ends, dict):
        return baselines.deviation(value, baseline, bucket)
    low, high = float(ends["low"]), float(ends["high"])
    middle = (low + high) / 2.0
    spread = max((high - low) / 2.0 / USUAL_BAND_SPREADS,
                 baselines.spread_floor(middle))
    return {"value": value, "median": middle, "spread": spread,
            "sigmas": round((value - middle) / spread, 2),
            "n": int(ends.get("resets") or 0), "source": "cycle"}


def bar_for(found: dict) -> float:
    """How many of its own spreads away is far, by what it was judged on."""
    return {"hour": UNUSUAL_SPREADS, "cycle": CYCLE_SPREADS}.get(
        str(found.get("source")), UNUSUAL_SPREADS_OVERALL)


def outside_month(baseline: dict, found: dict) -> bool:
    """Whether a reading is also outside what the sensor read over every hour
    of the month (`usual_all_hours` in the `what_is_normal` tool): beyond
    where nine in ten of its hours were, and, for an hour with few weeks
    behind it, beyond the month's own bar. True where there is no month to
    ask."""
    import baselines  # noqa: PLC0415 — the package stays importable without it

    if found.get("source") == "cycle":
        return True
    overall = baseline.get("overall") or {}
    low, high = overall.get("low"), overall.get("high")
    if (isinstance(low, (int, float)) and isinstance(high, (int, float))
            and low <= found["value"] <= high):
        return False
    if found.get("source") != "hour" or int(found.get("n") or 0) >= FEW_WEEKS:
        return True
    month = baselines.deviation(found["value"], {"overall": overall}, 0)
    return month is None or abs(month["sigmas"]) >= MONTH_SPREADS


def recent_level(baseline: dict, found: dict, unit: str | None) -> str:
    """Why a reading outside its band is in line with its own last week.

    The band is this hour of the week over four weeks, so at a season
    turn it is mostly the old season — a room at 70 °F was reported
    against a usual 88–105 °F after ten days at 68–74. The nightly build
    stores how far the last week sat from those same hourly medians
    (`baselines.recent_shift`); a reading within the check's own bar of
    that shifted middle, measured in the larger of the band's and the
    week's spread, is the house's new level rather than a fault. Empty
    when there is no figure (an older store), the figure cannot be read,
    or the reading is outside both — which is still reported.
    """
    recent = baseline.get("recent")
    if not isinstance(recent, dict) or found.get("source") == "cycle":
        return ""
    try:
        offset = float(recent.get("offset"))
        spread = float(recent.get("spread") or 0.0)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(offset) or not math.isfinite(spread):
        return ""
    value = float(found["value"])
    centre = float(found["median"])
    # A week that sat where the band sits explains nothing the band does not.
    if abs(offset) < min_move(unit):
        return ""
    shifted = centre + offset
    width = max(abs(spread), float(found.get("spread") or 0.0))
    bar = bar_for(found)
    off = abs(value - shifted)
    if off >= min_move(unit) and (width <= 0 or off / width >= bar):
        return ""
    days = recent.get("days")
    days = (f"{round(days)}" if isinstance(days, (int, float))
            and not isinstance(days, bool) and math.isfinite(days) and days >= 1
            else "few")
    return (f"{numfmt.quantity(value, unit or '')} is outside the usual range "
            "for this hour of the week, but in line with where the last "
            f"{days} days have been at this hour — the "
            "season or the weather moving the range, not the device")


# The one limit past which a reading the household has answered about is
# raised again (`unusual`): a temperature at or under freezing on a sensor
# whose usual sits clearly above it — a pipe, a pump or a room about to
# freeze. A freezer, whose usual is below it, never crosses it.
FREEZE_AT = {"°C": 0.0, "°F": 32.0}
FREEZE_USUAL_MARGIN = {"°C": 3.0, "°F": 5.4}


def crosses_safety_limit(st: dict, baseline: dict) -> bool:
    attrs = (st or {}).get("attributes") or {}
    if str(attrs.get("device_class") or "") != "temperature":
        return False
    unit = str(attrs.get("unit_of_measurement") or "")
    if unit not in FREEZE_AT:
        return False
    try:
        value = float((st or {}).get("state"))
    except (TypeError, ValueError):
        return False
    usual = ((baseline or {}).get("overall") or {}).get("median")
    if not isinstance(usual, (int, float)) or isinstance(usual, bool):
        return False
    # The usual in the unit the sensor reports now (`in_unit_of`).
    usual = in_unit_of(float(usual), str((baseline or {}).get("unit") or ""),
                       unit)
    return (value <= FREEZE_AT[unit]
            and float(usual) >= FREEZE_AT[unit] + FREEZE_USUAL_MARGIN[unit])


def _read_now(found: dict, unit: str) -> str:
    """The reading a row names, in the unit the sensor reports it in and,
    for a temperature, the house's beside it where they differ."""
    value, own = found.get("read_as") or (found["value"], unit)
    if numfmt.temperature_unit(own):
        return numfmt.as_read(value, own)
    return numfmt.quantity(found["value"], unit)


def unusual_text(house: House, eid: str) -> str:
    """The row's text, which is its key on the list."""
    return f"{house.name(eid)} is reading far outside its usual range"


def unusual(snap: dict, now: float) -> list[dict]:
    """Readings well outside what this house normally does at this hour."""
    import baselines  # noqa: PLC0415 — the package stays importable without it

    store = snap.get("baselines") or {}
    entities = store.get("entities") or {}
    if not entities:
        return []
    tz, _name = baselines.house_timezone()
    bucket = baselines.hour_of_week(now, tz)

    from . import safety  # noqa: PLC0415 — it reads this module's rules

    house = House(snap)
    warm = safety.food_claimed(snap, now)
    hits = []
    for eid, baseline in entities.items():
        if eid in warm:
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "brAIn's food check reports this reading",
                          kind="claimed")
            continue
        # In the unit the owner said it reports in, where they did (#2239).
        st = house.read_state(eid)
        if not st:
            continue
        baseline = house.read_baseline(eid, baseline)
        # Reading a value no sensor of its kind can read is
        # `dev.implausible`'s, which files it as faulty; said on the trail
        # as that, so "why was this not unusual" has the true answer.
        if devices.out_of_range(st, eid, house.world, house):
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "it is reading a value no sensor of its kind can "
                          "read, so brAIn's impossible-readings check "
                          "reports it as a faulty sensor", kind="claimed")
            continue
        if not eligible(house, eid, st):
            continue
        # A thermometer the owner said does not measure the room's air
        # (#1082: inside a box, on a manifold they called broken) has no
        # "usual" worth comparing against — what it reads moves with the
        # thing it sits in. Their mark, so it holds past the freezing limit.
        verdict, said = house.room_air_verdict(eid)
        if verdict == "marked":
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "you said it does not measure the room's air, so "
                          "brAIn does not judge its readings",
                          kind="explained")
            continue
        if (verdict == "broken" and not crosses_safety_limit(st, baseline)
                and not house._food_floor(eid)):  # noqa: SLF001
            # The owner said this sensor is broken or not in use (#1656):
            # its readings are evidence of nothing — except a reading at or
            # under freezing on a sensor whose usual is clearly above it,
            # which is raised whatever was said (below).
            words = str((house.owner_set_aside(eid, own_only=True) or {})
                        .get("text") or "")
            quoted = f": “{words}”" if words and words != said else ""
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          f"{said}{quoted}. brAIn does not judge its "
                          "readings",
                          kind="explained")
            continue
        # The household's Wrongs about this sensor (`House.answered_off`)
        # end it, unless the reading has crossed a safety limit: a pipe or a
        # room about to freeze is raised whatever was said about the band.
        # A correction the household wrote still holds either way.
        if crosses_safety_limit(st, baseline):
            # A correction the household wrote about the band holds; their
            # answer that the sensor is broken or not in use does not (#1656
            # review): a pipe at freezing is raised, and says what was said.
            if house.withheld_by(eid, "base.unusual",
                                 set_aside=False) is not None:
                house.should_report(eid, "base.unusual")  # its trail line
                continue
        elif not house.should_report(eid, "base.unusual"):
            continue
        # A reading far from normal on a sensor that has been walking one
        # way for a month is the walk, and `forecast.decline` says so with
        # the fix that matters ("before it reaches a number that does").
        # Reporting both is the same sensor under two fixes, which is how
        # a list stops being read — and they share `baselines.trend`, so
        # they cannot disagree about whether it is drifting.
        # A sensor that read an impossible value in the last few nights is
        # `dev.implausible`'s, which files it once as faulty; its band was
        # built without those nights, but the morning after is the fault
        # still, not something added near it (#337).
        attrs = st.get("attributes") or {}
        if devices.recently_impossible(
                baseline, now,
                devices.bounds_for(attrs, eid, house.world, house)):
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "it read values no sensor of its kind can read in "
                          "the last few days, so brAIn's impossible-readings "
                          "check reports it as a faulty sensor",
                          kind="claimed")
            continue
        drift = baseline.get("trend") or {}
        if drift.get("consistent") and abs(
                drift.get("spreads") or 0.0) >= DRIFT_SPREADS:
            continue
        try:
            value = float(st.get("state"))
        except (TypeError, ValueError):
            continue
        # Compared in the unit its band was measured in: a probe that
        # reports °F now against a band learnt in °C is not 17 degrees off.
        own_unit = str(attrs.get("unit_of_measurement") or "")
        read_as = (value, own_unit)
        value = in_unit_of(value, own_unit, str(baseline.get("unit") or ""))
        # A machine's reading is judged against the band of the state the
        # machine is in NOW, where the nightly pass could learn one
        # (`baselines.by_state`): an idle printer's bed against the idle
        # hours, a print against the print hours. Without one, the band of
        # every hour, and the stand-down below while it says working.
        state, since, status = chores.machine_status(house, eid)
        own = (baseline.get("by_state") or {}).get(state) if state else None
        found = judged(value, own, bucket) if own else None
        judged_in = state if found else ""
        found = found or judged(value, baseline, bucket)
        if not found:
            continue
        if abs(found["sigmas"]) < bar_for(found):
            continue
        measured_in = baseline.get("unit") or (
            st.get("attributes") or {}).get("unit_of_measurement")
        if abs(value - found["median"]) < min_move(measured_in):
            continue
        if (not outside_month(own if judged_in else baseline, found)
                and not crosses_safety_limit(st, baseline)):
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "it is far from what the sensor reads at this hour "
                          "of the week, but inside what it read over the "
                          "whole month", kind="usual")
            continue
        # A reading on a machine that says it is working moves with the
        # job — a dishwasher's water mid-wash, a printer's chamber mid-print
        # — and one band over every hour cannot tell a job from a fault. The
        # device's own status is the authority (`chores.machine_status`, the
        # vocabulary `base.heater_idle` and `chore.job_done` read), so while
        # it says working the band stands down; idle, finished and "could
        # not tell" are compared exactly as before.
        if state == "working" and not judged_in:
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          f"{house.name(status)} says the machine is running "
                          "— a reading that moves with the job is the "
                          "machine working", kind="explained")
            continue
        # And the same machine just after it stopped: a hot part takes time
        # to cool, so a temperature above its band within the cooling time
        # of "finished" or "idle" is the job's tail, not a fault
        # (`base.heater_idle` waits the same time before it speaks).
        if (state == "idle" and since is not None
                and now - since < HEATER_COOL_S and value > found["median"]
                and str(attrs.get("device_class") or "") == "temperature"):
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          f"{house.name(status)} said the machine finished "
                          "only a short while ago — a hot part is still "
                          "cooling", kind="explained")
            continue
        # Dry air beside the room's own dehumidifier is the machine
        # working. Below the band only: damp air beside a running one is
        # still worth a card.
        if (str(attrs.get("device_class") or "") == "humidity"
                and value < found["median"]):
            machine = dehumidified(house, eid, now)
            if machine:
                house.gave_up("base.unusual", [{"entity_id": eid}],
                              f"humidity below its usual range beside "
                              f"{machine}, which was running — that is the "
                              "dehumidifier doing its job", kind="explained")
                continue
        # A band that is mostly last month's weather: the reading sits
        # where the last week has been sitting against this same hour.
        shift = "" if judged_in else recent_level(baseline, found,
                                                  measured_in)
        if shift:
            house.gave_up("base.unusual", [{"entity_id": eid}], shift,
                          kind="drift")
            continue
        if judged_in:
            found = {**found, "phase": judged_in, "status": status}
        found = {**found, "read_as": read_as}
        hits.append((abs(found["sigmas"]), eid, found, baseline))

    # When the seasons change, or the weather dries the house, a lot of
    # sensors are far outside their hour-of-the-week usual at once — 23,
    # 17 and 17 rows against a limit of 4, and three rooms' humidity
    # falling in the same pass under it. Sensors of one kind that moved
    # the SAME way together are the season (`forecast.decline`'s rule,
    # shared, so three or more), whatever the total, and what is left is
    # reported if it fits.
    def kind(h):
        attrs = (house.states.get(h[1]) or {}).get("attributes") or {}
        return str(attrs.get("device_class") or h[3].get("unit")
                   or attrs.get("unit_of_measurement") or "")

    seasonal = moved_together(
        hits, kind, lambda h: 1 if h[2]["value"] >= h[2]["median"] else -1)
    if seasonal:
        house.gave_up("base.unusual", [{"entity_id": h[1]} for h in seasonal],
                      "several sensors of the same kind moved the same "
                      "way at once — that is the season or the weather "
                      "moving, not one device", kind="drift")
        hits = [h for h in hits if h not in seasonal]
    hits.sort(reverse=True)

    said = []
    for _rank, eid, found, baseline in hits:
        unit = baseline.get("unit") or ""
        safety_limit = crosses_safety_limit(house.states.get(eid) or {},
                                            baseline)
        # A figure nobody can say the meaning of is no card: no kind, no
        # unit, and a name that is only its device's.
        if not safety_limit and not _unusual.measures(house, eid, unit):
            house.gave_up("base.unusual", [{"entity_id": eid}],
                          "nothing says what this sensor measures, so a card "
                          "could not say what the reading means",
                          kind="explained")
            continue
        # `n` is a different count on each path: one reading per week in
        # an hour-of-the-week bucket, and every hourly reading in the
        # month on the whole-history fallback — where "from 650 weeks of
        # readings" is what the one sentence used to say.
        if found.get("phase"):
            doing = ("running" if found["phase"] == "working"
                     else "not running")
            against = (f"while {house.name(found['status'])} says the "
                       f"machine is {doing} (from {found['n']} hourly "
                       "readings in that state)")
        elif found["source"] == "cycle":
            against = ("at any hour of the last month: it climbs and drops "
                       "back, so this is its lowest and highest rather than "
                       "one hour of the week")
        elif found["source"] == "overall":
            against = (f"across all its readings (from {found['n']} hourly "
                       "readings over its whole history — this house has "
                       "not been measured at this hour of the week yet)")
        else:
            weeks = found["n"]
            against = (f"for this hour of the week (from {weeks} "
                       f"{'week' if weeks == 1 else 'weeks'} of readings)")
        said.append({
            "text": unusual_text(house, eid),
            "headline": _unusual.headline(house, eid, found, unit),
            "said": _unusual.compared(found, unit),
            "evidence": [{"entity": eid, "when": "",
                          "value": _unusual.compared(found, unit)}],
            "detail": (
                f"{_read_now(found, unit)} now. It usually "
                f"reads {usual_range(found, unit)} {against}."),
            "placed": house.placed(eid),
            "fix": unusual_fix(house, eid, house.states.get(eid) or {}),
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
            # What a reason typed on this row explains: the usual to this
            # reading, so the rule it writes holds until the reading leaves.
            "explained": explained_range(found["value"], found["median"],
                                         min_move(unit)),
            # Past the freezing line: raised whatever was typed about the
            # sensor (`checks._watched_only`); transient, never stored.
            **({"_safety_limit": True} if safety_limit else {}),
        })
    out = _unusual.by_device(house, said, unusual_text)
    # Too many new ones is the measurement being wrong, not the house: not
    # said, rather than said fifty times, and the trail says so.
    return house.within_cap(
        "base.unusual", out, MAX_ROWS,
        "{n} readings not on the list yet were far outside their usual range "
        "at once — past {limit} that is the baseline no longer describing "
        "the house, not the house")


# --- a printer's heater, by whether the printer is printing -------------
# A nozzle at 220 °C during a print and at room temperature an hour after
# it is a printer working, and an hour-of-the-week band can only say when
# somebody usually prints. What a homeowner wants to hear is the other
# case — a heater still hot with nothing printing — and the printer's own
# status says which case it is. A check of its own, rather than a branch of
# `base.unusual`, so an answer given about the band ("normal while it
# prints") is not read as an answer about this, and it is in
# `corrections.NEVER_CHECKS` so no wide rule (the whole sensor, its room)
# stands it down either: only an answer about the idle case does.
# Long enough after a print for a nozzle and a bed to have cooled.
HEATER_COOL_S = 45 * 60
# Hot for a heater with nothing to heat: well above any room.
HEATER_IDLE_HOT = {"°C": 50.0, "°F": 122.0, "K": 323.15}


def heater_idle(snap: dict, now: float) -> list[dict]:
    """A printer's heater still hot well after the printer went idle."""
    house = House(snap)
    out = []
    for eid in sorted(house.states):
        st = house.states.get(eid) or {}
        if domain_of(eid) != "sensor" or not house.enabled(eid):
            continue
        if not devices.printer_heater(house, eid):
            continue
        attrs = st.get("attributes") or {}
        unit = str(attrs.get("unit_of_measurement") or "")
        bar = HEATER_IDLE_HOT.get(unit)
        value = num(st.get("state"))
        if bar is None or value is None or value < bar:
            continue
        state, since, status = chores.machine_status(house, eid)
        if state != "idle" or since is None or now - since < HEATER_COOL_S:
            continue
        if not house.should_report(eid, "base.heater_idle"):
            continue
        word = state_words((house.states.get(status) or {}).get("state") or "")
        out.append({
            "text": f"{house.name(eid)} is hot while the printer is idle",
            "detail": (f"{numfmt.as_read(value, unit)} now, and "
                       f"{house.name(status)} has said “{word}” since "
                       f"{when(since)}. A heater this hot with nothing "
                       "printing is not cooling down."
                       + house.placed(eid)),
            "fix": ("Turn the heater off from the printer or its app; a "
                    "print that ended early or a temperature set by hand "
                    "is the usual reason it stayed on."),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return out


def stale_baselines(snap: dict, now: float) -> list[dict]:
    """The measurement itself has stopped being taken.

    Not a fact about the house — a fact about brAIn — and it belongs on
    the list because every check above it silently says nothing while it
    is true, which is indistinguishable from a house with nothing odd in
    it.
    """
    import baselines  # noqa: PLC0415

    store = snap.get("baselines") or {}
    if not store.get("entities"):
        return []
    if not baselines.is_stale(store, now):
        return []
    age = baselines.age_days(store, now)
    return [{
        "text": "brAIn's picture of what is normal here has stopped updating",
        "detail": (f"The baselines were last measured "
                   f"{int(age) if age is not None else '?'} days ago, over "
                   f"{store.get('days', baselines.HISTORY_DAYS)} days of "
                   f"{len(store['entities'])} sensors. Nothing is being "
                   "compared against them until they are rebuilt, so "
                   "'unusual' has quietly stopped meaning anything."),
        "fix": ("Restart the add-on. The rebuild runs nightly, so it has "
                "either failed every night or the panel is not running it."),
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
    }]


CHECKS = [
    {"id": "base.unusual", "area": "devices", "title": "Readings outside their usual range",
     "needs": ("states", "registry", "baselines"), "run": unusual},
    {"id": "base.stale", "area": "devices", "title": "Baselines no longer being measured",
     "needs": ("baselines",), "run": stale_baselines,
     "known_from": "from a check on itself"},
    {"id": "base.heater_idle", "area": "devices",
     "title": "Printer heaters hot while the printer is idle",
     "needs": ("states", "registry"), "run": heater_idle},
]

__all__ = ["CHECKS"]
