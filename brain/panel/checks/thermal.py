"""What the thermal model makes sayable: a room that cannot get warm, and
a room that cannot hold it.

`panel/thermal.py` measures two numbers per room — how fast it falls
towards outdoors, and how fast anything can put heat back. Neither is a
finding on its own; what they answer is a pair of questions a house
otherwise cannot be asked, because both are invisible from any single
state.

**"This room never gets as warm as it is asked to be."** Nothing errors.
The thermostat calls, the valve opens, the boiler runs, and the room
sits two degrees under its setpoint all winter — which reads from inside
as *the heating is on, so it must be working*. Every part of that is
true and the room is still cold.

**"This room empties faster than the rest of the house."** A draught, a
missing loft hatch seal, an open flue: the temperature is fine while the
heating runs and the room is cold an hour after it stops, and no state
anywhere records the difference.

Both are extrapolations from a fit, so both are floored hard.

**A model is not evidence, and the ceiling check needs both.** The
measured gain is what the room was *seen* to do, and a thermostat that
switches off at its setpoint never lets the room show what it could have
done — so a well-heated room's measured ceiling understates it, and a
check reading the ceiling alone would fire on the healthiest houses
first. `climate.underheated` requires the arithmetic *and* the evidence:
the room must never once have been seen at the temperature it is asked
for, over a month of hours.

**A mild month cannot answer a cold-night question.** The ceiling is
computed at the coldest outdoor temperature this house actually saw, and
if that was not cold the check says nothing rather than extrapolating a
January answer out of an August.

**A comparison needs something to compare against.** `climate.heat_loss`
says nothing in a house with fewer than `MIN_ROOMS` measured rooms — two
rooms have no "rest of the house" — and it needs the room to be fast in
absolute terms as well as relatively, because twice the loss rate of a
very well insulated house is still a good room.

**And a room under two fixes is how a list stops being read.** A draughty
room that never reaches its setpoint is one problem; reporting it as both
"the heating cannot reach this" and "this room loses heat quickly" is two
cards and two fixes about one room. They share `underheated_rooms`, so
they cannot disagree about which room that is — the same arrangement
`dev.unavailable` and `dev.zwave_dead` keep.

Three more read the same model against what a room is doing *now*, or
against what it does every morning.

**`climate.preheat`** is the one the model was built for. A schedule that
starts the heating at a fixed hour warms the bedroom to its setpoint at
07:40 in a house that is up at 07:00, every weekday, and nothing anywhere
records that as a fault — the automation ran, the thermostat called, the
room got warm. It needs three measurements agreeing: `rhythm` for when
this house actually gets up, `baselines` for what the room reads at that
hour of the week, and the model for how long the climb takes. It reports
weekday mornings only, because that is where a schedule exists and where
`rhythm` has the days — a weekend takes about five weeks to measure — and
it says nothing at all until the wake time is measured rather than
guessed, since a preheat time pinned to a typed-in 07:00 is a guess
wearing a number.

**`climate.window`** compares a room's observed fall against what its own
`k` allows. Falling twice as fast as physics permits is something open —
and the whole check is only sayable because the model exists: the same
half-degree in ten minutes is a draught in one room and an ordinary
evening in another.

**`climate.freeze`** takes the current reading and asks when it reaches
the floor pipes burst at. It requires the room to be *already falling*
rather than assuming nothing heats it, because `coast` describes an
unheated room and "the heating is off" is not something any state says.

Both live checks read five-minute statistics rather than hourly ones: an
hourly mean cannot see a window opened forty minutes ago, because it is
still inside the hour that has not closed. And both stand down for the
room the other claims, freeze first — a room freezing because a window is
open is one problem, and the sentence that names the freezing is the one
worth waking somebody for.
"""
from __future__ import annotations

import math
import os
import re

import numfmt

from ._util import UNHEATED_RULE, House, domain_of, in_unit_of, join_names, num

# How far under its setpoint a room has to have stayed, all month, before
# this is a fault rather than a thermostat that is slightly optimistic.
# Degrees Celsius; converted for a Fahrenheit house.
UNDER_MARGIN_C = 1.0
# The coldest outdoor hour in the window has to be at least this cold, or
# the month held no night that could test the heating.
COLD_ENOUGH_C = 10.0
# A house needs this many measured rooms before one of them can be
# unusual against the others.
MIN_ROOMS = 4
# How far above the house's median loss rate is "far".
LOSS_FACTOR = 2.0
# And how fast is fast, whatever the rest of the house does: a time
# constant of six hours is a room half way to outdoors in about four.
FAST_TAU_H = 6.0
# Past this it is the measurement, not a room. A cold snap, a boiler that
# was off for a week, or a recorder that was purged moves every room at
# once — the same cap `base.unusual` and `evening.left_open` carry.
MAX_UNDERHEATED = 3
MAX_LOSS_ROWS = 2


# --- climate.preheat -------------------------------------------------------
# How far under its setpoint the room has to be at the moment the house
# gets up. Under this it is a schedule that is very slightly early rather
# than one that is wrong.
PREHEAT_SHORTFALL_C = 1.0
# How much later to look for proof the heating *does* get there. Two hours
# after the house is up is still the morning, and a room that has not
# arrived by then is `climate.underheated`'s finding, not this one.
PREHEAT_LATER_H = 2
# Weekday buckets that have to carry a sample before their median means
# anything. Three of five is a fortnight of ordinary weeks.
PREHEAT_MIN_BUCKETS = 3
# A lead under this is not worth moving a schedule for, and one over it
# says the model or the setpoint is wrong rather than the schedule.
PREHEAT_MIN_LEAD_MIN = 20.0
PREHEAT_MAX_LEAD_H = 4.0
MAX_PREHEAT = 2

# --- climate.window --------------------------------------------------------
# How much faster than the model allows counts as "something is open". A
# room cannot lose heat faster than its own coefficient says without
# either a hole in it or a wrong model, and the factor is what keeps an
# ordinary fit's slop out.
WINDOW_FACTOR = 2.2
# And the excess has to be a real rate, not a factor over almost nothing:
# twice 0.1 degrees an hour is 0.2 degrees an hour.
WINDOW_MIN_EXCESS = 0.8
# Below this difference between the room and outside there is nothing for
# a window to do — an open window in mild weather changes nothing, and the
# model's own prediction near zero is where its errors are largest.
WINDOW_MIN_DELTA_C = 6.0
# A statistics row this old is not "now".
WINDOW_MAX_AGE_MIN = 45.0
# A house being aired out moves every room at once, and reporting that as
# four draughts is reporting the weather.
MAX_WINDOW = 2

# --- climate.freeze --------------------------------------------------------
# Where pipes are at risk. Not zero: water in an outside wall freezes long
# before the room's own thermometer reads freezing.
FREEZE_FLOOR_C = 5.0
# How far ahead it is worth saying. Past this the answer is about the
# weather rather than about tonight, and the next pass will say it again
# when it is true.
FREEZE_HORIZON_H = 12.0
# Rooms, by a thermometer in a room's own air. Cold pipes and devices are not
# counted: they share one row a kind (`_cold_probe_row`), so no number of them
# can silence a freezing room.
MAX_FREEZE = 3

def _deg(celsius: float, unit: str) -> float:
    """A temperature *difference* in the room's own unit."""
    return celsius * 1.8 if unit == "°F" else celsius


def _rooms(snap: dict) -> tuple[dict, dict]:
    """`(store, rooms)` for the thermal store, or two empty dicts."""
    store = snap.get("thermal") or {}
    return store, (store.get("rooms") or {})


def _room_air(house: House, rooms: dict, check_id: str) -> dict:
    """The measured rooms whose thermometer reads the room's air.

    The nightly build leaves out what an entity's own name says is a
    machine (`thermal.room_candidates`); this reads the registries too, at
    the check, so a store built before cannot carry one in: a reading filed
    as the device's own, or one on a device that is a manifold, a coil, a
    pipe or a tank (`thermal.on_a_machine`), or a printer's or a computer's
    (`devices.machine_of`), or one the owner marked as not measuring the
    room's air or called broken (`House.room_air_verdict`). Each left out
    is one `explained` trail line. Not read by `climate.freeze`: a pipe
    heading for freezing is still news, said as a pipe (`freezing_rooms`).
    """
    import thermal  # noqa: PLC0415 — panel-local, like every other check

    from . import devices  # noqa: PLC0415 — it imports this package's util

    out = {}
    for eid, entry in rooms.items():
        # The heat model measured it under Home Assistant's label; the owner
        # said its readings are in another unit, so its figures are not
        # this room's (#2239).
        unit, words = house.owner_unit(eid)
        if unit:
            house.gave_up(check_id, [{"entity_id": eid}],
                          f"you said it reports in {unit}"
                          + (f" (“{words}”)" if words else "")
                          + ", and the heat model read it in the unit "
                          "Home Assistant labels it with, so its figures are "
                          "not compared with the other rooms",
                          kind="explained")
            continue
        kind, said = house.room_air_verdict(eid)
        if kind in ("marked", "not_air", "broken", "placed"):
            house.gave_up(check_id, [{"entity_id": eid}],
                          f"{said}, so it is not read as a room",
                          kind="explained")
            continue
        why = thermal.on_a_machine(house.registry.get(eid),
                                   house.device_of(eid))
        if not why and devices.machine_of(house, eid):
            why = "it is a printer's or a computer's temperature"
        if why:
            house.gave_up(check_id, [{"entity_id": eid}],
                          f"{why}, not the air of a room", kind="explained")
            continue
        out[eid] = entry
    return out


def _target_for(house: House, area: str,
                unit: str = "") -> tuple[float, str] | None:
    """The setpoint asked for in this area, and the entity that asks it.

    In ``unit``, the unit of the thermometers it is compared with (the heat
    model's): Home Assistant gives a thermostat's setpoint in the house's
    unit system, and a room measured in °C beside a thermostat asking for
    68 °F was a room that "never reaches" 68.

    A climate entity that is off is not asking for anything, and one
    running a range (heat_cool, with a high and a low) is answering a
    different question than "is this room warm enough" — the low is what
    the heating is asked for, so that is what is read. One that is cooling,
    drying or only blowing asks for a ceiling, not for heat.
    """
    if not area:
        return None
    best: tuple[float, str] | None = None
    for eid, st in sorted((house.states or {}).items()):
        if not eid.startswith("climate.") or house.area_of(eid) != area:
            continue
        state = str(st.get("state") or "").lower()
        if state in ("off", "unavailable", "unknown", "", "cool", "dry",
                     "fan_only"):
            continue
        attrs = st.get("attributes") or {}
        target = num(attrs.get("temperature"))
        low = num(attrs.get("target_temp_low"))
        if target is None or (low is not None
                              and state in ("heat_cool", "auto")):
            target = low
        if target is None:
            continue
        if unit:
            target = in_unit_of(target, numfmt.house_unit(), unit)
        # The coolest setpoint in the room is the one it has to clear:
        # two thermostats in one area asking for different things is a
        # room that is warm enough when it meets the lower of them.
        if best is None or target < best[0]:
            best = (target, eid)
    return best


def underheated_rooms(snap: dict) -> list[dict]:
    """Rooms asked for a temperature they were never once seen to reach.

    Shared, so `heat_loss` can stand down for a room this claims rather
    than reporting the same room under a second fix.
    """
    import thermal  # noqa: PLC0415 — panel-local, like every other check

    store, rooms = _rooms(snap)
    coldest = store.get("coldest")
    if not rooms or not isinstance(coldest, (int, float)):
        return []
    unit = str(store.get("unit") or "°C")
    if coldest > _cold_enough(unit):
        # No night in the window was cold enough to test the heating, so
        # a ceiling computed at this outdoor temperature says nothing
        # about January. "I could not look" rather than "it is fine".
        return []

    house = House(snap)
    rooms = _room_air(house, rooms, "climate.underheated")
    margin = _deg(UNDER_MARGIN_C, unit)
    out = []
    for eid, entry in sorted(rooms.items()):
        if not entry.get("gain") or not entry.get("k"):
            continue
        warmest = num(entry.get("warmest"))
        if warmest is None:
            continue
        area = house.area_of(eid) or entry.get("area") or ""
        asked = _target_for(house, area, unit)
        if asked is None:
            continue
        target, thermostat = asked
        # The evidence first: a room that has been at its setpoint is not
        # a room that cannot reach it, whatever the fit extrapolates.
        if warmest > target - margin:
            continue
        top = thermal.ceiling(entry, float(coldest))
        if top is None or top >= target:
            continue
        out.append({
            "entity_id": eid, "room": area or house.name(eid),
            "name": house.name(eid), "target": target,
            "thermostat": thermostat, "warmest": warmest,
            "ceiling": top, "unit": unit, "coldest": float(coldest),
            "entry": entry,
        })
    return out


def _cold_enough(unit: str) -> float:
    """The coldest an outdoor hour has to have been, in the house's unit."""
    return COLD_ENOUGH_C * 1.8 + 32.0 if unit == "°F" else COLD_ENOUGH_C


def _outside_space_fix(house: House, eid: str, entry: dict, fix: str,
                       outside: str) -> str:
    """``fix`` for a heated room, or, for a space nothing conditions
    (`unconditioned_space`: the household's word, the area's name or the
    heat model's measurement), a step that says so first (#1755): a garage
    with a heater in it is not a living room, and "check the valve" or
    "start earlier" read as if it were. The row is still filed, because a
    thermostat in the room asks for that temperature."""
    why = unconditioned_space(house, eid, entry)
    if not why:
        return fix
    area = house.area_of(eid)
    room = f"the {area}" if area else "this space"
    return (f"brAIn reads {room} as a space nothing heats the way it heats "
            f"the house ({why}). {outside[:1].upper()}{outside[1:]}")


def underheated(snap: dict, now: float) -> list[dict]:
    """A room the heating cannot bring to what it is asked for."""
    house = House(snap)
    hits = [h for h in underheated_rooms(snap)
            if house.should_report(h["entity_id"], "climate.underheated")]
    out = []
    for hit in hits:
        unit = hit["unit"]
        short = hit["target"] - hit["warmest"]
        out.append({
            "text": f"{hit['room']} never reaches the temperature it is set to",
            "detail": (
                f"{hit['name']} is asked for {numfmt.temperature(hit['target'], unit)} and the "
                f"warmest it has been in the last month is "
                f"{numfmt.temperature(hit['warmest'], unit)}. At the coldest it got outside "
                f"({numfmt.temperature(hit['coldest'], unit)}) the heat going in balances the "
                f"heat going out at about {numfmt.temperature(hit['ceiling'], unit)}, so it "
                f"is short by roughly {numfmt.temperature(short, unit, delta=True)} whatever the "
                "thermostat is set to."),
            "fix": _outside_space_fix(house, hit["entity_id"], hit["entry"], (
                "Something is limiting the heat that reaches this room, "
                "rather than the schedule being too short: a valve or vent "
                "that does not open fully, a heater too small for the room, "
                "or a zone that never calls for heat. Check the valve or "
                "vent first — it is the cheapest to rule out."), (
                "a heater there is warming a space that loses its heat to "
                "outside, so it may never reach "
                f"{numfmt.temperature(hit['target'], unit)}. If it does "
                "not need to, set the thermostat lower or dismiss this and "
                "say so; if it does, the heater is too small for the space "
                "or the space needs insulating.")),
            "severity": "warning",
            "fixable": False,
            "entity_id": hit["entity_id"],
        })
    return house.within_cap(
        "climate.underheated", out, MAX_UNDERHEATED,
        "{n} rooms not on the list yet never reached what they are set to — "
        "past {limit} at once that is a cold spell or the measurement, not "
        "the rooms")


# What the snapshot can say about where a room's heat goes: its own door
# and window sensors. A list of fixtures the data does not show (a mail
# slot, a flue, an attic hatch) is a guess about somebody's house dressed
# as advice, so only the openings the house has sensors on are named.
OPENING_CLASSES = frozenset({"door", "window", "opening", "garage_door"})


def _openings_in(house: House, eid: str) -> list[str]:
    area = house.area_of(eid)
    if not area:
        return []
    names = []
    for other, st in sorted(house.states.items()):
        if not other.startswith("binary_sensor."):
            continue
        attrs = (st or {}).get("attributes") or {}
        if str(attrs.get("device_class") or "") not in OPENING_CLASSES:
            continue
        if house.area_of(other) != area:
            continue
        names.append(house.label(other))
    return names


def _heat_loss_fix(house: House, eid: str, room: str) -> str:
    area = house.area_of(eid)
    room = f"the {area}" if area else "this room"
    openings = _openings_in(house, eid)
    if openings:
        return (f"Look for where {room} lets heat out: check that "
                f"{join_names(openings)} close and seal properly, then the "
                "gaps around the room's other doors and windows.")
    return (f"Look for where {room} lets heat out: the gaps around its "
            "doors and windows are the usual place, and an opening left "
            "open is the cheapest one to rule out.")


# --- which rooms a heat-loss ranking may compare ---------------------------
# A switch whose name says it heats a room. Home Assistant has no device
# class for "this switch is a heater", so the words are the only reading;
# a `climate` entity needs none.
HEATER_DOMAINS = frozenset({"switch", "input_boolean"})
_HEATER_WORDS = re.compile(
    r"\b(heater|heaters|heating|radiator|radiators|underfloor|baseboard|"
    r"floor heat|space heater)\b", re.I)
# What the household says about a space nothing conditions. "Not heated"
# and "isn't heated" are the same sentence; "well insulated" is the
# opposite one and must not match, so every alternative names the absence.
# Insulation is matched apart from heating (#1336): "the bedroom wall is
# uninsulated" is said of heated rooms, and insulation is not heating.
_UNHEATED = re.compile(
    r"\b(unheated|unconditioned|non[- ]?heated|"
    r"(?:not|isn'?t|is not|never|no)\s+(?:heated|conditioned)|"
    r"no (?:heating|heat|thermostat))\b", re.I)
_UNINSULATED = re.compile(
    r"\b(uninsulated|(?:not|isn'?t|is not|never|no)\s+insulated|"
    r"no insulation)\b", re.I)


def unconditioned_from(rows) -> dict:
    """The rooms and sensors the household said nothing heats.

    ``rows`` are facts-store rows (any source, the Wrong reasons among
    them). An `area:` subject names the room; an entity subject names a
    sensor, whose room the check resolves against the registry it holds.
    ``{"areas": [...], "entities": [...], "stated": {"areas", "entities"}}``,
    sorted, for the snapshot: ``stated`` is the part said as a fact about
    the house rather than as the reason for a Wrong (`source` is not
    `correction`), which is all `frost_ahead` names a space on (#1200).
    ``heating`` is the part that says the HEATING is absent, not only the
    insulation (#1336): it is what `said_unconditioned` reads, so a room
    called uninsulated is never stood down by a check for that alone,
    while `frost_ahead` still names it as a space that gets cold.
    """
    found = {"all": (set(), set()), "stated": (set(), set()),
             "heating": (set(), set()), "placed": (set(), set())}
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "")
        subjects = row.get("subjects")
        if not isinstance(subjects, list) or not subjects:
            subjects = [row.get("subject") or ""]
        if str(row.get("predicate") or "") == "exception:" + UNHEATED_RULE:
            # A room the correction's second look read as unheated (#1476):
            # its own part, read only by the checks that compare a room
            # with the house's heating (`said_unconditioned(placed=True)`),
            # never by the freeze check or the frost warning — a model's
            # reading is no reason to stop warning about frozen pipes.
            into = ["placed"]
        else:
            heating = bool(_UNHEATED.search(text))
            if not heating and not _UNINSULATED.search(text):
                continue
            into = ["all"] + ([] if row.get("source") == "correction"
                              else ["stated"]) + (["heating"] if heating
                                                  else [])
        for subject in subjects:
            subject = str(subject or "")
            for which in into:
                areas, entities = found[which]
                if subject.startswith("area:") and subject[5:]:
                    areas.add(subject[5:])
                elif "." in subject and ":" not in subject:
                    entities.add(subject)
    areas, entities = found["all"]
    out = {"areas": sorted(areas), "entities": sorted(entities)}
    for key in ("stated", "heating", "placed"):
        key_areas, key_entities = found[key]
        out[key] = {"areas": sorted(key_areas),
                    "entities": sorted(key_entities)}
    return out


def heated_areas(house: House) -> set[str]:
    """The area ids something heats by what is in them (a thermostat, a
    heater switch), whatever the household said about the room.

    A `climate` entity counts whatever it is doing now — off in August is
    still the room's heating."""
    heated: set[str] = set()
    for eid in set(house.states) | set(house.registry):
        domain = domain_of(eid)
        if domain == "climate" or (
                domain in HEATER_DOMAINS
                and _HEATER_WORDS.search(f"{eid.replace('_', ' ')} "
                                         f"{house.name(eid)}")):
            area = house.area_id_of(eid)
            if area:
                heated.add(area)
    return heated


def _said_areas(house: House, part: str = "") -> set[str]:
    """The area ids named in `snap["unconditioned"]` (or its ``part``): a
    room named, or the room of a sensor named."""
    said = house.snap.get("unconditioned") or {}
    if part:
        said = said.get(part) if isinstance(said, dict) else None
    if not isinstance(said, dict):
        return set()
    areas = {str(a) for a in said.get("areas") or () if a}
    areas |= {house.area_id_of(str(e)) for e in said.get("entities") or ()}
    return {a for a in areas if a}


def said_unconditioned(house: House, placed: bool = False) -> set[str]:
    """The area ids the household said nothing heats, and nothing does.

    A fact about the ROOM, not a correction of one check, so every check
    that judges a room by how it cools against the house's heating reads
    it (`heat_loss`, `window`, `freeze`): a porch the owner said is
    unheated tracks outside, and its falling is not a fault. A room with
    no heating that nobody described is left as it was.

    Two things never make a room one (#1336): a statement about its
    insulation alone (the ``heating`` part of the snapshot only), and
    anything said about a room with a thermostat or a heater of its own
    (`heated_areas`), which is heated whatever was said about its walls.
    Read by `climate.freeze`, the safety lane, so it may only ever shrink.
    ``placed`` adds the rooms the correction's second look read as unheated
    (`UNHEATED_RULE`): only for the checks that compare a room with the
    house's heating (`window`, the dehumidifier rows, the drift stand-down),
    never for `freeze` or `freezing_rooms`.
    """
    said = _said_areas(house, "heating")
    if placed:
        said |= _said_areas(house, "placed")
    return said - heated_areas(house)


def follows_outside(house: House, eid: str) -> str:
    """Why this thermometer's slow drift is the weather, by the household's
    own word, or "" (#1317).

    A temperature reading of a room's air in a space the household said
    nothing heats (`said_unconditioned`) follows outside: weeks of it
    falling into winter is the season, not the house losing heat. Only a
    reading the heat model measured AS a room (`snap["thermal"]["rooms"]`,
    which every room-air test has passed: in the band a room sits in, not
    named or behaving as a machine) and nothing since set aside
    (`House.room_air_verdict`, a probe's device): a freezer's probe in an
    unheated garage is never a room there, and is judged as before.
    """
    import thermal  # noqa: PLC0415 — panel-local, like every other check

    from . import devices  # noqa: PLC0415 — it imports this package's util

    area = house.area_id_of(eid)
    if area not in said_unconditioned(house, placed=True):
        return ""
    if eid not in _rooms(house.snap)[1]:
        return ""
    if house.room_air_verdict(eid)[0]:
        return ""
    if thermal.on_a_machine(house.registry.get(eid), house.device_of(eid)) \
            or devices.machine_of(house, eid):
        return ""
    return ("you said nothing heats this space, so its temperature follows "
            "outside and a drift over weeks is the season")


# Spaces nothing conditions by what they ARE (#1657): a closed list of
# words for an area's own name, matched as the name's last word (its head:
# "Back porch", "Garage 2"), so a lived-in room named after one ("Attic
# bedroom", "Garage office") is still a heated room. Read only by the
# checks that judge a room's air against the house's heating or comfort
# (`heat_loss`, the dehumidifier's damp air), never by `freeze` or the
# frost warning, which warn about exactly these spaces.
UNCONDITIONED_AREA_WORDS = frozenset({
    "garage", "carport", "shed", "attic", "crawlspace", "crawl space",
    "porch", "outdoor", "outdoors", "outside", "patio", "deck", "barn",
    "greenhouse", "veranda", "balcony"})
_UNCONDITIONED_AREA_RE = re.compile(
    r"\b(" + "|".join(sorted((re.escape(w) for w in
                               UNCONDITIONED_AREA_WORDS), key=len,
                              reverse=True)) + r")(?:\s+\d+)?\s*$", re.I)


def unconditioned_area_name(name: str) -> bool:
    """Whether an area's own name says it is a space nothing conditions:
    its last word is one of `UNCONDITIONED_AREA_WORDS` ("Garage", "Back
    porch", "Garage 2"; never "Garage office")."""
    return bool(name) and bool(_UNCONDITIONED_AREA_RE.search(str(name)))


# A space whose thermometer sat no more than this above outside on cold
# nights (`thermal.outside_gap`) follows outside, whatever heater is in
# it or the sun did to it by day (#1755). Celsius; scaled for a Fahrenheit
# house. A heated room sits ten or more above outside on a cold hour.
FOLLOWS_OUTSIDE_C = 4.0


def unconditioned_space(house: House, eid: str,
                        entry: dict | None = None) -> str:
    """Why the space ``eid`` reads is one nothing conditions, or "": the
    household said nothing heats it (the ``heating`` part of what they
    said, or the second look's reading of their answer, #1476), the area's
    own name is one of `UNCONDITIONED_AREA_WORDS`, or the heat model
    measured it following outside: losing heat with nothing ever warming
    it (a fitted loss and no measured gain), or sitting within
    `FOLLOWS_OUTSIDE_C` of outside on cold nights (`outside_gap`).

    Read only by the checks that compare a room with the house's heating or
    comfort (`heat_loss`, the dehumidifier's damp air) and the ones that
    reword for it (`underheated`, `preheat`), never by `freeze` or the
    frost warning. So, unlike `said_unconditioned`, the household's word
    holds here whatever heater is in the room (#1755): it holds for the
    room's own name and its measurement already, and a garage with a
    heater in it that the owner called unconditioned is not a living room.
    Insulation alone is still not heating (#1336)."""
    area = house.area_id_of(eid)
    if area and area in (_said_areas(house, "heating")
                         | _said_areas(house, "placed")):
        return "you said nothing heats this space"
    name = house.areas.get(area, "") if area else ""
    if unconditioned_area_name(name):
        return f"the {name} is a space nothing heats or cools"
    if isinstance(entry, dict) and entry.get("k") and not entry.get("gain"):
        return ("in four weeks of readings nothing was measured warming it, "
                "so it follows the outside temperature")
    gap = num((entry or {}).get("outside_gap")) if isinstance(
        entry, dict) else None
    unit = str((house.snap.get("thermal") or {}).get("unit") or "°C")
    if gap is not None and gap <= _deg(FOLLOWS_OUTSIDE_C, unit):
        return ("over four weeks it stayed within "
                f"{numfmt.temperature(max(gap, 0.0), unit, delta=True)} "
                "of outside on cold nights, so it follows the outside "
                "temperature")
    return ""


def _left_unheated(house: House, eid: str, unheated: set[str],
                   check_id: str) -> bool:
    """True, with its trail line, when ``eid`` is in a room the household
    said nothing heats."""
    if house.area_id_of(eid) not in unheated:
        return False
    house.gave_up(check_id, [{"entity_id": eid}],
                  "you said nothing heats this room, so it is expected to "
                  "follow the outside temperature", kind="explained")
    return True


def heat_loss(snap: dict, now: float) -> list[dict]:
    """A room that empties much faster than the rest of the house.

    Only rooms something heats are compared — with each other, and for
    the median. A garage or a loft with no thermostat has no heat of the
    house's to lose, so it was the leakiest room in every house that had
    one, and it says nothing about a heated room that it falls faster.
    """
    import baselines  # noqa: PLC0415

    store, rooms = _rooms(snap)
    house = House(snap)
    rooms = _room_air(house, rooms, "climate.heat_loss")
    heated = heated_areas(house)
    measured = {eid: e for eid, e in rooms.items()
                if e.get("k") and house.area_id_of(eid) in heated}
    # A space nothing conditions, by the household's word, its own name or
    # its measured loss (#1657), is not one of the house's heated rooms,
    # whatever heater sits in it.
    for eid in sorted(measured):
        why = unconditioned_space(house, eid, measured[eid])
        if why:
            house.gave_up("climate.heat_loss", [{"entity_id": eid}],
                          f"{why}, so it is not compared with the heated "
                          "rooms", kind="explained")
            measured.pop(eid)
    unheated = sorted(eid for eid, e in rooms.items()
                      if e.get("k") and eid not in measured)
    if unheated:
        house.gave_up("climate.heat_loss",
                      [{"entity_id": eid} for eid in unheated],
                      "nothing heats this room (no thermostat or heater, or "
                      "you said it is unheated), so it is not compared",
                      kind="explained")
    if len(measured) < MIN_ROOMS:
        return []
    claimed = {h["entity_id"] for h in underheated_rooms(snap)}
    middle = baselines.median([float(e["k"]) for e in measured.values()])
    if middle <= 0:
        return []

    hits = []
    for eid, entry in sorted(measured.items()):
        if eid in claimed:
            continue
        k = float(entry["k"])
        tau = float(entry.get("tau_h") or (1.0 / k))
        if k < middle * LOSS_FACTOR or tau > FAST_TAU_H:
            continue
        if not house.should_report(eid, "climate.heat_loss"):
            continue
        hits.append((tau, eid, entry))
    hits.sort()

    out = []
    # `tau` is the time constant (63% of the way to outside); half way, the
    # figure the card says, is `ln 2` of it.
    half = math.log(2)
    for tau, eid, entry in hits:
        room = house.area_of(eid) or entry.get("area") or house.name(eid)
        out.append({
            "text": f"{room} loses heat much faster than the rest of the house",
            "detail": (
                f"Measured over a month of nights, {house.name(eid)} falls "
                f"half way to outside in about {tau * half:.1f} hours; the "
                f"rest of this house takes about {half / middle:.1f}. "
                "Nothing is wrong with the heating — the heat is leaving as "
                "fast as it arrives."),
            "fix": _heat_loss_fix(house, eid, room),
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "climate.heat_loss", out, MAX_LOSS_ROWS,
        "{n} rooms not on the list yet lost heat much faster than the rest — "
        "past {limit} at once that is the measurement, not the rooms")


# ---------------------------------------------------------------------------
# climate.preheat
# ---------------------------------------------------------------------------

def _weekday_wake(now: float) -> tuple[float | None, str]:
    """The measured weekday wake minute, and the timezone name.

    ``None`` when this house has not been measured yet — which is a real
    state for the first few weeks and reads as "say nothing", never as
    seven o'clock. `rhythm` is asked through its own helper rather than
    by reaching into the profile, so this cannot drift from what the
    morning brief reads.
    """
    try:
        import baselines  # noqa: PLC0415
        import rhythm  # noqa: PLC0415
    except Exception:  # noqa: BLE001 — the package stays importable without
                       # the panel around it, exactly as `evening` does
        return None, "UTC"
    import datetime as dt  # noqa: PLC0415

    tz, name = baselines.house_timezone()
    local = dt.datetime.fromtimestamp(now, tz)
    # Any weekday will do — `wake_minute` keys on the *kind* of day, and a
    # Monday is what the weekday half was measured from.
    monday = local - dt.timedelta(days=local.weekday())
    return rhythm.wake_minute(rhythm.profile(), monday), name


def _weekday_median(entry: dict, hour: int) -> float | None:
    """The median of this entity's weekday buckets at `hour`.

    One weekday is a day; five of them is a habit. A bucket with no
    samples is absent rather than zero, and under `PREHEAT_MIN_BUCKETS`
    the answer is "not measured at this hour" rather than a median of two.
    """
    import baselines  # noqa: PLC0415

    buckets = (entry or {}).get("buckets") or {}
    seen = []
    for dow in range(5):
        bucket = buckets.get(str(dow * 24 + hour))
        if isinstance(bucket, dict) and isinstance(bucket.get("median"),
                                                   (int, float)):
            seen.append(float(bucket["median"]))
    if len(seen) < PREHEAT_MIN_BUCKETS:
        return None
    return baselines.median(seen)


def preheat(snap: dict, now: float) -> list[dict]:
    """A room still climbing at the hour this house actually gets up."""
    import thermal  # noqa: PLC0415

    store, rooms = _rooms(snap)
    outdoor_id = store.get("outdoor") or ""
    if not rooms or not outdoor_id:
        return []
    unit = str(store.get("unit") or "°C")
    wake, _tz = _weekday_wake(now)
    if wake is None:
        return []
    hour = int(wake // 60)
    # A wake time late enough that "two hours later" is the next day is
    # not a morning, and wrapping the bucket would compare a room to
    # itself on a different day.
    if hour + PREHEAT_LATER_H > 23:
        return []

    base = (snap.get("baselines") or {}).get("entities") or {}
    outside = _weekday_median(base.get(outdoor_id) or {}, hour)
    if outside is None:
        return []

    house = House(snap)
    rooms = _room_air(house, rooms, "climate.preheat")
    claimed = {h["entity_id"] for h in underheated_rooms(snap)}
    margin = _deg(PREHEAT_SHORTFALL_C, unit)
    hits = []
    for eid, entry in sorted(rooms.items()):
        if eid in claimed or not entry.get("k") or not entry.get("gain"):
            continue
        at_wake = _weekday_median(base.get(eid) or {}, hour)
        later = _weekday_median(base.get(eid) or {}, hour + PREHEAT_LATER_H)
        if at_wake is None or later is None:
            continue
        area = house.area_of(eid) or entry.get("area") or ""
        asked = _target_for(house, area, unit)
        if asked is None:
            continue
        target = asked[0]
        if at_wake > target - margin:
            continue
        # The heating has to actually get there later in the morning. A
        # room that never arrives is `climate.underheated`'s, and saying
        # "start earlier" about one is advice that cannot work.
        if later < target - margin:
            continue
        lead_h = thermal.hours_to_warm(entry, at_wake, outside, target)
        if lead_h is None:
            continue
        lead_min = lead_h * 60.0
        if lead_min < PREHEAT_MIN_LEAD_MIN or lead_h > PREHEAT_MAX_LEAD_H:
            continue
        if not house.should_report(eid, "climate.preheat"):
            continue
        hits.append((-(target - at_wake), eid, entry, at_wake, target,
                     lead_min, area))

    hits.sort()

    out = []
    for _rank, eid, entry, at_wake, target, lead_min, area in hits:
        room = area or house.name(eid)
        start = int(wake - lead_min) % 1440
        out.append({
            "text": f"{room} is still warming up when this house gets up",
            "detail": (
                f"On weekday mornings {house.name(eid)} reads about "
                f"{numfmt.temperature(at_wake, unit)} at {int(wake) // 60:02d}:"
                f"{int(wake) % 60:02d}, which is when somebody here is "
                f"first up, and it is asked for {numfmt.temperature(target, unit)}. It gets "
                f"there later in the morning, so nothing is broken — the "
                f"heating starts too late rather than falling short. From "
                f"that temperature this room takes about "
                f"{numfmt.span(lead_min * 60)} to climb, so the call "
                f"would need to come at about {start // 60:02d}:"
                f"{start % 60:02d}."),
            "fix": _outside_space_fix(house, eid, entry, (
                "Move the heating schedule for this room earlier by about "
                f"{numfmt.span(lead_min * 60)}, or give the thermostat a "
                "target that starts before the house does."), (
                "starting the heating earlier spends heat it loses quickly "
                "to outside. If nobody needs it warm first thing, dismiss "
                "this and say so; otherwise move its schedule earlier by "
                f"about {numfmt.span(lead_min * 60)}.")),
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "climate.preheat", out, MAX_PREHEAT,
        "{n} rooms not on the list yet were still warming up at getting-up "
        "time — past {limit} at once that is the measurement, not the rooms")


# ---------------------------------------------------------------------------
# climate.window and climate.freeze — the same live reading, two questions
# ---------------------------------------------------------------------------

def _live(snap: dict) -> tuple[dict, dict, str, float | None]:
    """`(rooms, recent, unit, outdoor_now)` for the two live checks."""
    import thermal  # noqa: PLC0415

    store, rooms = _rooms(snap)
    recent = store.get("recent") or {}
    unit = str(store.get("unit") or "°C")
    outdoor_id = store.get("outdoor") or ""
    seen = thermal.latest(recent.get(outdoor_id) or []) if outdoor_id else None
    return rooms, recent, unit, (seen[1] if seen else None)


def freezing_rooms(snap: dict, now: float,
                   set_aside: list | None = None) -> list[dict]:
    """Rooms falling now that reach the freeze floor inside the horizon,
    and the pipes a probe sits on.

    Shared, so `climate.window` can stand down for a room this claims
    rather than reporting the same room under a second fix.

    Each hit says what it reads (``on``): "" the air of a room, ``pipe`` a
    pipe, ``device`` the inside of a device. One that reads a duct, a coil
    or a flue is no hit at all: that cold is a machine at work, never a room
    freezing. It goes to ``set_aside`` too.

    A thermometer the owner called broken (#1202, `House.said_broken`) is
    not evidence of freezing: what it would have claimed goes into
    ``set_aside`` when the caller hands a list, so `freeze` can say it did
    not rely on it, and it is never a hit. Every other room is read as
    before.
    """
    import thermal  # noqa: PLC0415

    rooms, recent, unit, outside = _live(snap)
    pipes = (snap.get("thermal") or {}).get("pipes") or {}
    if not (rooms or pipes) or outside is None:
        return []
    floor = _deg_absolute(FREEZE_FLOOR_C, unit)
    if outside > floor:
        # A room cannot fall below what is outside it, so there is nothing
        # to forecast — and `hours_to_fall` says so structurally.
        return []

    house = House(snap)
    unheated = said_unconditioned(house)
    out = []
    for eid, entry in sorted({**rooms, **pipes}.items()):
        # A probe on a pipe is still read here, on purpose; a sensor the
        # owner said does not measure the room's air (#1082: a manifold
        # they called broken, a thermometer inside a box) is not, and
        # a room they said nothing heats (#1200) is marked for `freeze` to
        # leave out (still claimed here, so `window` does not take it up).
        # One the owner called broken (#1202), said is not in use or asked
        # brAIn to stop watching (#1656) is set aside, never a hit;
        # `window` leaves it out too (`_room_air`).
        verdict, said = house.room_air_verdict(eid)
        if verdict == "marked":
            continue
        rows = recent.get(eid) or []
        seen = thermal.latest(rows)
        if seen is None or not entry.get("k"):
            continue
        _when, indoor = seen
        # Already falling, measured — rather than assuming nothing heats
        # it. `coast` describes an unheated room and no state anywhere
        # says the heating is off.
        fall = thermal.recent_fall(rows, now)
        if fall is None or fall["age_min"] > WINDOW_MAX_AGE_MIN:
            continue
        hours = thermal.hours_to_fall(entry, indoor, outside, floor)
        if hours is None or hours > FREEZE_HORIZON_H:
            continue
        hit = {"entity_id": eid, "entry": entry, "indoor": indoor,
               "outside": outside, "hours": hours, "unit": unit,
               "floor": floor, "said": said, "on": _sits_on(
                   house, eid, "pipe" if eid in pipes else ""),
               "said_unheated": house.area_id_of(eid) in unheated}
        if verdict == "broken" or hit["on"] == "machine":
            if set_aside is not None:
                set_aside.append(hit)
            continue
        out.append(hit)
    return out


def _sits_on(house: House, eid: str, known: str = "") -> str:
    """What a thermometer the heat model holds reads, by the registries:
    "" a room's air, ``pipe``, ``machine`` (a duct, a coil) or ``device``
    (a plug's own relay, a tank's probe, a printer)."""
    import thermal  # noqa: PLC0415 — panel-local, like every other check

    from . import devices  # noqa: PLC0415 — it imports this package's util
    device = house.device_of(eid)
    if not known and not thermal.on_a_machine(
            house.registry.get(eid), device) and \
            not devices.machine_of(house, eid):
        return ""
    return thermal.reads_on(eid, house.states.get(eid), device) or "device"


def _room_agrees(house: House, snap: dict, hit: dict) -> str:
    """A sentence naming a thermometer that reads the air of the same room
    and is at the freeze floor too, or "": the second reading that makes a
    cold pipe a cold room."""
    import thermal  # noqa: PLC0415

    rooms, recent, _unit, _outside = _live(snap)
    for other in _other_thermometers(house, rooms, hit["entity_id"]):
        seen = thermal.latest(recent.get(other) or [])
        if seen and seen[1] <= hit["floor"] and not _sits_on(house, other):
            return (f" {house.label(other)}, in the same room, reads "
                    f"{numfmt.temperature(seen[1], hit['unit'])}.")
    return ""


def _other_thermometers(house: House, rooms: dict, eid: str) -> list[str]:
    """The modelled thermometers in the same area as ``eid`` that the freeze
    check still reads — none marked, none called broken."""
    area = house.area_id_of(eid)
    if not area:
        return []
    return [other for other in sorted(rooms) if other != eid
            and house.area_id_of(other) == area
            and house.room_air_verdict(other)[0] not in ("marked", "broken")]


def _deg_absolute(celsius: float, unit: str) -> float:
    """A temperature, not a difference — 5 °C is 41 °F."""
    return celsius * 1.8 + 32.0 if unit == "°F" else celsius


def freeze(snap: dict, now: float) -> list[dict]:
    """A room on course for the temperature pipes are at risk at."""
    house = House(snap)
    unheated = said_unconditioned(house)
    # A room the household said nothing heats (#1200) follows outside by
    # design, "check the heating is reaching it" has no heating to check,
    # and its cold night is `climate.frost_ahead`'s to warn about, as the
    # unheated space it is — the warning they can answer.
    set_aside: list[dict] = []
    hits = [h for h in freezing_rooms(snap, now, set_aside)
            if not (h["said_unheated"] and _left_unheated(
                house, h["entity_id"], unheated, "climate.freeze"))
            and house.should_report(h["entity_id"], "climate.freeze")]
    # What a sensor the owner called broken would have said is not a
    # warning (#1202), and the trail says so in words. A room it was the
    # only thermometer for is NOT MEASURED, never fine: the sentence says
    # brAIn cannot tell, so "why didn't you warn me" has its answer.
    _, rooms = _rooms(snap)
    for hit in set_aside:
        eid, unit = hit["entity_id"], hit["unit"]
        if hit["on"] == "machine":
            house.gave_up("climate.freeze", [{"entity_id": eid}], (
                f"it reads {numfmt.temperature(hit['indoor'], unit)} and is "
                "falling, but it measures the inside of a heating or cooling "
                "machine, whose cold is how it works and says nothing about "
                "the room"), kind="explained")
            continue
        area = house.area_of(eid)
        room = f"the {area}" if area else "this room"
        others = _other_thermometers(house, rooms, eid)
        house.gave_up("climate.freeze", [{"entity_id": eid}], (
            f"it reads {numfmt.temperature(hit['indoor'], unit)} and is falling, but "
            f"{hit.get('said') or 'you said this sensor is broken'}, so "
            "brAIn did not warn about freezing from it — "
            + (f"the other thermometers in {room} are still read"
               if others else
               f"nothing else measures {room}, so whether it is cold "
               "there is not measured")), kind="explained")
    hits.sort(key=lambda h: h["hours"])
    # Only a room's air is a freezing room. What a probe sits on is said as
    # that and one step lower, unless the room's own thermometer is that cold
    # too and has no row of its own.
    rooms_cold = [h for h in hits if not h["on"]]

    def places(rows: list[dict]) -> set[str]:
        return {house.area_id_of(h["entity_id"]) or h["entity_id"]
                for h in rows}

    def text(hit: dict) -> str:
        eid = hit["entity_id"]
        room = house.area_of(eid) or hit["entry"].get("area") or house.name(eid)
        return f"{room} is on course to get cold enough to matter"

    # A room already warned about is no part of a flood (`House.within_cap`):
    # it neither uses the limit up nor goes off the list with the rest.
    new = [h for h in rooms_cold
           if not house.standing("climate.freeze", {"text": text(h)})]
    told = places(rooms_cold)
    room_for = MAX_FREEZE - len(places(new))
    if room_for < 0:
        house.gave_up("climate.freeze", new, (
            f"{len(places(new))} rooms not on the list yet looked like "
            f"freezing at once — past {MAX_FREEZE} that is the weather or the "
            "measurement, not a room"))
        rooms_cold = [h for h in rooms_cold if h not in new]
    probes: dict[str, list[dict]] = {}
    for hit in (h for h in hits if h["on"]):
        area = house.area_id_of(hit["entity_id"])
        agrees = room_for > 0 and area not in told \
            and _room_agrees(house, snap, hit)
        if agrees:
            room_for -= 1
            told.add(area)
            rooms_cold.append({**hit, "agrees": agrees})
        else:
            probes.setdefault(hit["on"], []).append(hit)
    out = []
    for hit in rooms_cold:
        eid, unit = hit["entity_id"], hit["unit"]
        floor = numfmt.temperature(hit["floor"], unit)
        # Already there: how long until it gets there is no sentence.
        risk = (f"It is already at or below {floor}, which is where water in "
                "an outside wall starts to be at risk."
                if hit["indoor"] <= hit["floor"] else
                f"At the rate this room loses heat it reaches {floor} in "
                f"{_in_hours(hit)} if nothing heats it — which is where water "
                "in an outside wall starts to be at risk, well before the "
                "room's own thermometer reads freezing.")
        out.append({
            "text": text(hit),
            "detail": (
                f"{house.name(eid)} reads {numfmt.temperature(hit['indoor'], unit)} and is "
                f"falling, and it is {numfmt.temperature(hit['outside'], unit)} outside. "
                f"{risk}{hit.get('agrees', '')}"),
            "fix": (
                "Check the heating is actually reaching this room, and "
                "that nothing is open."),
            "severity": "critical",
            "fixable": False,
            "entity_id": eid,
        })
    return out + [_cold_probe_row(house, on, found)
                  for on, found in sorted(probes.items(), reverse=True)]


def _in_hours(hit: dict) -> str:
    hours = hit["hours"]
    return ("under an hour" if hours < 1 else
            "about an hour" if hours < 1.5 else f"about {hours:.0f} hours")


def _cold_probe_row(house: House, on: str, hits: list[dict]) -> dict:
    """The one row about every cold pipe, or about every cold device: what
    the probes read, never the room. The text is the same however many there
    are, so a second one joining is the same card."""
    from .network import list_said  # noqa: PLC0415 — it imports this package

    pipe, unit = on == "pipe", hits[0]["unit"]
    floor = numfmt.temperature(hits[0]["floor"], unit)
    first = house.label(hits[0]["entity_id"])
    said = [f"{house.label(h['entity_id'])} reads "
            f"{numfmt.temperature(h['indoor'], unit)} and is falling, "
            + (f"already at or below {floor}" if h["indoor"] <= h["floor"]
               else f"and at this rate reaches {floor} in {_in_hours(h)}")
            for h in hits]
    if pipe:
        text = "Pipes are on course to get cold enough to freeze"
        only = f"A pipe is on course to get cold enough to freeze: {first}"
        means = ("A probe on a pipe measures the pipe, not the air of the "
                 "room, and a pipe that cold in an outside wall or an unheated "
                 "space can freeze and burst.")
        fix = ("Keep some heat near the pipe until it warms up, or leave the "
               "tap it feeds running slightly.")
    else:
        text = "Devices are on course to get cold enough to matter"
        only = f"{first} is on course to get cold enough to matter"
        means = ("A thermometer inside a device measures the device, not the "
                 "air of the room, so brAIn cannot say how cold the room is.")
        fix = ("Check the heating is reaching where it stands, and that "
               "nothing is open there.")
    return {
        "text": text,
        # Always given: a refresh never takes a headline away, and the first
        # pipe's would stay on a card that has come to name three.
        "headline": only if len(hits) == 1 else text,
        "detail": (f"{list_said(said)}. It is "
                   f"{numfmt.temperature(hits[0]['outside'], unit)} outside. "
                   f"{means}"),
        "fix": fix,
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
        "items": [h["entity_id"] for h in hits],
    }


def window(snap: dict, now: float) -> list[dict]:
    """A room losing heat faster than its own coefficient allows."""
    import thermal  # noqa: PLC0415

    rooms, recent, unit, outside = _live(snap)
    if not rooms or outside is None:
        return []
    claimed = {h["entity_id"] for h in freezing_rooms(snap, now)}
    min_delta = _deg(WINDOW_MIN_DELTA_C, unit)
    min_excess = _deg(WINDOW_MIN_EXCESS, unit)

    house = House(snap)
    rooms = _room_air(house, rooms, "climate.window")
    unheated = said_unconditioned(house, placed=True)
    hits = []
    for eid, entry in sorted(rooms.items()):
        if eid in claimed or not entry.get("k"):
            continue
        fall = thermal.recent_fall(recent.get(eid) or [], now)
        if fall is None or fall["age_min"] > WINDOW_MAX_AGE_MIN:
            continue
        if fall["from"] - outside < min_delta:
            continue
        # A room cooling toward outdoors approaches the outdoor reading and
        # cannot pass it — that is the law the whole model is. So a span
        # that ENDS below the reference disproves its own premise: either
        # this is not a room (it is outdoors, or refrigerated, or being
        # cooled on purpose) or the reference is wrong, and in both cases
        # `expected_fall` was computed from something that did not happen.
        # It costs one comparison and it is the guard that would have
        # caught an irrigation manifold reported as a room with a window
        # open, measured against a dew point.
        if fall["to"] <= outside:
            continue
        # Measured against where the room STARTED, which is the fastest
        # the model ever claims over this span: as the room falls its own
        # prediction falls with it, so using the start is the reading that
        # gives the model the benefit of the doubt.
        expected = thermal.expected_fall(entry, fall["from"], outside)
        if expected is None or expected <= 0:
            continue
        if fall["rate"] < expected * WINDOW_FACTOR:
            continue
        if fall["rate"] - expected < min_excess:
            continue
        if _left_unheated(house, eid, unheated, "climate.window"):
            continue
        if not house.should_report(eid, "climate.window"):
            continue
        hits.append((-(fall["rate"] / expected), eid, entry, fall, expected))

    hits.sort()

    out = []
    for _rank, eid, entry, fall, expected in hits:
        room = house.area_of(eid) or entry.get("area") or house.name(eid)
        out.append({
            "text": f"{room} is losing heat faster than it can",
            "detail": (
                f"{house.name(eid)} fell from {numfmt.temperature(fall['from'], unit)} to "
                f"{numfmt.temperature(fall['to'], unit)} over the last "
                f"{numfmt.span(fall['span_min'] * 60)} — about "
                f"{numfmt.temperature(fall['rate'], unit, delta=True)} an hour, where this room's own "
                f"measured insulation allows about {numfmt.temperature(expected, unit, delta=True)} an "
                f"hour at {numfmt.temperature(outside, unit)} outside. Heat is leaving by "
                "some route the walls do not have."),
            "fix": (
                "Shut whatever is open: a window, a door to outside, a roof "
                "light, or a vent."),
            "severity": "warning",
            "fixable": False,
            "entity_id": eid,
        })
    return house.within_cap(
        "climate.window", out, MAX_WINDOW,
        "{n} rooms not on the list yet were losing heat at once — past "
        "{limit} that is the house being aired, not a window left open")


# ---------------------------------------------------------------------------
# climate.frost_ahead — a near-freezing night, and what holds water outside
# ---------------------------------------------------------------------------
#
# `climate.freeze` watches a room already falling and is a safety check no
# answer may quiet. This one reads the FORECAST (`snap["forecast"]`, the
# occasions read's hourly temperatures) and names what in this house holds
# water where the heating does not reach: irrigation and outdoor taps, a
# pool, a space the household said nothing heats (or a garage, crawl space
# or shed with a thermometer and no heating). One row per cold night,
# naming them all, so a house with six valves is told once; the night's
# date is in the text, so it is not filed again each pass and the next cold
# night is a new row. Kept apart from `climate.freeze` because the owner
# may quiet this one — a thing they stopped watching or explained is left
# out (`House.should_report`, `owner_explained` on this check).
FROST_CHECK = "climate.frost_ahead"
# Within this of freezing is "near freezing": a forecast low is a regional
# figure and a hose bib against a north wall reads colder than it.
FROST_WARN_C = 2.0
# How far ahead: tonight, from any pass made during the day.
FROST_AHEAD_H = 24
# Integrations that run irrigation or a pool, read off the registry's
# platform: what the device IS, where a name is only what it is called.
IRRIGATION_PLATFORMS = frozenset({
    "rachio", "hydrawise", "rainbird", "opensprinkler", "bhyve",
    "orbit_bhyve", "linktap", "gardena_bluetooth", "melnor", "rain_bird",
    "hunter_hydrawise", "b_hyve", "netro_watering", "rainmachine"})
POOL_PLATFORMS = frozenset({
    "screenlogic", "omnilogic", "iaqualink", "intellicenter", "pentair",
    "poolsync", "aqualink", "fluidra"})
_IRRIGATION_WORDS = re.compile(
    r"\b(irrigation|sprinklers?|"
    r"(?<!coffee )drip(?! (?:coffee|brew|machine|maker|tray))|"
    r"hose ?bibs?|spigots?|garden taps?|"
    r"outdoor (?:taps?|faucets?|water)|outside (?:taps?|faucets?)|"
    r"yard hydrants?)\b", re.I)
_POOL_WORDS = re.compile(r"\b(pool|spa|hot ?tub|jacuzzi)\b", re.I)
_COLD_SPACE_WORDS = re.compile(
    r"\b(garage|crawl ?space|crawlspace|shed|barn|pump ?house|well ?house|"
    r"outbuilding|workshop|greenhouse)\b", re.I)
FROST_KINDS = ("irrigation", "pool", "space")
MAX_FROST_NAMES = 8
# How many of them the sentence names before "and N more". The card shows
# every one under its count line (`items`, Show all), and a sentence naming
# eight was cut mid-name by the card's three-line clamp (#1190).
FROST_SENTENCE_NAMES = 3


# One warning a cold season (#2412). A row a night repeated the same
# advice through the winter, so what was said is kept across passes
# (`FROST_TOLD_FILE`: the season, how cold, which things) and a night no
# colder than that, about nothing new, files nothing. Colder is said again,
# and a later warning names what is exposed in its title. The season's
# label is in the first warning's text, so an answer to it holds for the
# season and the next season's warning is a new row.
FROST_TOLD_FILE = os.environ.get("BRAIN_FROST_TOLD_FILE",
                                 "/data/frost-told.json")
# How cold a night is, in steps that each change what to do: near freezing
# (the most exposed spots), below freezing (water left out freezes), and a
# hard freeze (buried and insulated lines too).
FROST_LEVELS = ("near", "below", "hard")
HARD_FREEZE_C = -4.0


def frost_told(path: str | None = None) -> dict:
    """What the frost check said this season, or {}. Never raises."""
    import json  # noqa: PLC0415
    try:
        with open(path or FROST_TOLD_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def note_frost_told(rows, path: str | None = None) -> None:
    """Keep what a pass's frost rows said (their transient `_frost`): the
    season, the coldest level and every thing named. Never raises."""
    said = [r.get("_frost") for r in rows or ()
            if isinstance(r, dict) and isinstance(r.get("_frost"), dict)]
    if not said:
        return
    path = path or FROST_TOLD_FILE
    if not os.path.isdir(os.path.dirname(path) or "."):
        return
    told = frost_told(path)
    for new in said:
        if told.get("season") != new.get("season"):
            told = {"season": new.get("season"), "level": -1, "items": []}
        told["level"] = max(int(told.get("level", -1)), int(new["level"]))
        told["items"] = sorted(set(told.get("items") or ())
                               | set(new.get("items") or ()))
    try:
        import json  # noqa: PLC0415

        import atomic_write  # noqa: PLC0415 — panel-local
        atomic_write.write_text(path, json.dumps(told))
    except Exception:  # noqa: BLE001 — a lost note repeats one warning
        pass


def _cold_season(date: str) -> str:
    """The cold season a night belongs to, as its years: "2026–27" for any
    night from July 2026 to June 2027."""
    import datetime as _dt  # noqa: PLC0415
    try:
        day = _dt.date.fromisoformat(str(date or "")[:10])
    except ValueError:
        return ""
    start = day.year if day.month >= 7 else day.year - 1
    return f"{start}\u2013{str(start + 1)[2:]}"


def _frost_night(forecast: dict, now: float) -> dict | None:
    """The coldest hour in the next `FROST_AHEAD_H`, when it is within
    `FROST_WARN_C` of freezing: ``{"temp", "unit", "hm", "date", "night"}``
    where ``night`` is the date of the evening it belongs to (an hour
    before noon is the night before's)."""
    import datetime as _dt  # noqa: PLC0415

    unit = str((forecast or {}).get("unit") or "°C")
    fahrenheit = unit == "°F"
    rows = [r for r in (forecast or {}).get("hourly") or ()
            if isinstance(r, dict) and num(r.get("temp")) is not None
            and now - 3600 <= float(r.get("t") or 0) <= now + FROST_AHEAD_H * 3600]
    if not rows:
        return None
    low = min(rows, key=lambda r: (float(r["temp"]), float(r["t"])))
    celsius = (float(low["temp"]) - 32.0) * 5.0 / 9.0 if fahrenheit \
        else float(low["temp"])
    if celsius > FROST_WARN_C:
        return None
    # The warning lasts until the last near-freezing hour after the low has
    # passed (#1265): past it, the night it was about is over.
    until = float(low["t"])
    for row in sorted(rows, key=lambda r: float(r["t"])):
        t = float(row["t"])
        if t <= until:
            continue
        temp = float(row["temp"])
        if ((temp - 32.0) * 5.0 / 9.0 if fahrenheit else temp) > FROST_WARN_C:
            break
        until = t
    night = str(low.get("date") or "")
    try:
        if int(low.get("hour", 12)) < 12:
            night = (_dt.date.fromisoformat(night)
                     - _dt.timedelta(days=1)).isoformat()
        label = _dt.date.fromisoformat(night)
        night_words = f"{label:%a} {label.day} {label:%b}"
        day = _dt.date.fromisoformat(str(low.get("date") or ""))
        day_words = f"on {day:%a} {day.day} {day:%b}"
    except (TypeError, ValueError):
        night_words, day_words = night, ""
    return {"temp": float(low["temp"]), "unit": unit,
            "until": int(until + 3600), "t": float(low["t"]),
            # A daily low's hour is a stand-in (`occasions._low_rows`), so
            # no time is said for it.
            "hm": "" if low.get("daily") else str(low.get("hm") or ""),
            "date": str(low.get("date") or ""),
            "night": night, "night_words": night_words,
            "day_words": day_words}


def _frost_kind(house: House, eid: str, conditioned: set[str],
                said_cold: dict) -> str:
    """Which of `FROST_KINDS` this entity is at risk as, or ""."""
    reg = house.registry.get(eid) or {}
    platform = str(reg.get("platform") or "")
    domain = domain_of(eid)
    device = house.device_of(eid) or {}
    names = " ".join([house.name(eid), eid.replace("_", " "),
                      str(device.get("name_by_user") or ""),
                      str(device.get("name") or "")])
    area = house.area_of(eid)
    if domain in ("switch", "valve") and (
            platform in IRRIGATION_PLATFORMS or _IRRIGATION_WORDS.search(names)):
        return "irrigation"
    if platform in POOL_PLATFORMS or (
            domain in ("switch", "sensor", "water_heater", "climate", "pump")
            and (_POOL_WORDS.search(names) or _POOL_WORDS.search(area))):
        return "pool"
    if domain == "sensor":
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        if str(attrs.get("device_class") or reg.get("device_class")
               or reg.get("original_device_class") or "") != "temperature":
            return ""
        area_id = house.area_id_of(eid)
        if not ((eid in said_cold["entities"]
                 or (area_id and area_id in said_cold["areas"]))
                or (area_id and area_id not in conditioned
                    and _COLD_SPACE_WORDS.search(area))):
            return ""
        # A thermometer is the evidence a space is there and cold. One the
        # owner said does not read the room's air, one the heat model found
        # is a machine's, and one it found something keeps warm at night
        # are not that evidence (#1131): a room whose only thermometers are
        # those is not named. One the model merely lacked nights for still
        # counts — a cold garage is exactly what this warns about.
        kind, said = house.room_air_verdict(eid)
        # A placement a model read off a reason is no reason to stop
        # warning about a cold space (`ROOM_AIR_SAID_RULE`).
        if kind and kind != "placed":
            house.gave_up(FROST_CHECK, [{"entity_id": eid}],
                          f"{said}, so it is not evidence of a space that "
                          "gets cold", kind="explained")
            return ""
        return "space"
    return ""


# A space whose own measured heat loss keeps it at least this far above
# freezing through the forecast low needs nothing done (#1312).
FROST_SAFE_MARGIN_C = 2.0
# And the outside is held this much colder than the forecast low for it:
# a forecast low is routinely a few degrees off, and in doubt the space
# is listed.
FROST_FORECAST_ERROR_C = 3.0


def _to_celsius(value: float, unit: str) -> float:
    return (value - 32.0) * 5.0 / 9.0 if unit == "°F" else value


def _space_holds(house: House, eid: str, night: dict, now: float) -> str:
    """Why this thermometer's space stays above freezing through the night
    without anything done, or "" (#1312).

    Measured, never assumed: the space's own heat-loss figure (the heat
    model's `k` for this thermometer) coasting from its live reading with
    the outside held `FROST_FORECAST_ERROR_C` under the forecast low the
    whole time, still `FROST_SAFE_MARGIN_C` above freezing at the last
    near-freezing hour of the night. No model, no live reading, or a unit nobody can convert
    is "" — the space stays named."""
    import thermal  # noqa: PLC0415

    entry = _rooms(house.snap)[1].get(eid)
    if not isinstance(entry, dict) or not entry.get("k"):
        return ""
    unit = str((house.snap.get("thermal") or {}).get("unit") or "")
    # In the unit the owner said it reports in, where they did (#2239).
    attrs = house.read_state(eid).get("attributes") or {}
    if str(attrs.get("unit_of_measurement") or unit) != unit \
            or unit not in ("°C", "°F"):
        return ""
    reading = num((house.states.get(eid) or {}).get("state"))
    if reading is None:
        return ""
    low = _to_celsius(night["temp"], night["unit"]) - FROST_FORECAST_ERROR_C
    # Through the last near-freezing hour of the night, not only to the
    # low's hour: a long cold stretch keeps pulling the space down.
    hours = max(0.0, (night["until"] - 3600 - now) / 3600.0)
    ahead = thermal.coast(entry, _to_celsius(reading, unit), low, hours)
    if ahead is None or ahead < FROST_SAFE_MARGIN_C:
        return ""
    return f"{numfmt.temperature(reading, unit, whole=True)} now"


def frost_ahead(snap: dict, now: float) -> list[dict]:
    """A near-freezing night in the forecast, and what here holds water
    where the heating does not reach. One row a night."""
    night = _frost_night(snap.get("forecast") or {}, now)
    if night is None:
        return []
    house = House(snap)
    # Every room anything was said of, insulation included, may be named
    # as a space that gets cold: naming one more is the safe direction for
    # a frost warning, and `said_unconditioned`'s narrowing is for the
    # checks that stand a room DOWN (#1336).
    conditioned = heated_areas(house) - _said_areas(house)
    # A room is named as a cold space on what the household STATED about
    # it, never on the reason they gave for waving off a report about it:
    # "it's an unheated porch" said to the heat-loss card means leave the
    # porch alone, and naming it on the next cold night undid that answer
    # (#1200). Every climate check that compares rooms reads both.
    said_cold = snap.get("unconditioned") or {"areas": [], "entities": []}
    if isinstance(said_cold.get("stated"), dict):
        said_cold = said_cold["stated"]
    said_cold = {"areas": set(said_cold.get("areas") or ()),
                 "entities": set(said_cold.get("entities") or ())}
    found: dict[str, list[str]] = {k: [] for k in FROST_KINDS}
    # What each name IS, as the keys this check asks by: a room's
    # `area:<id>`, a device's entities. A Wrong on the card writes its rule
    # under the row's `items` (`server._exception_rule`), and the names a
    # person reads are not anything `should_report` is ever asked about —
    # the porch answered Wrong one night was named again the next (#1200).
    keys: dict[str, list[str]] = {}
    seen: set[str] = set()
    safe: dict[str, tuple[str, str]] = {}
    for eid in sorted(set(house.states) | set(house.registry)):
        if not house.enabled(eid):
            continue
        kind = _frost_kind(house, eid, conditioned, said_cold)
        if not kind:
            continue
        if not house.should_report(eid, FROST_CHECK):
            continue
        said = house.owner_explained(eid, {FROST_CHECK})
        if said:
            house.gave_up(FROST_CHECK, [{"entity_id": eid}],
                          f"you explained it: {said['text']}", kind="explained")
            continue
        # A space is named by its room, a device by its device: six zones
        # of one controller are one thing to drain.
        area_id = house.area_id_of(eid)
        if kind == "space":
            what = house.area_of(eid) or house.label(eid)
            key = f"area:{area_id}" if area_id else eid
            # Safe only while EVERY thermometer of it says so.
            if what:
                holds = _space_holds(house, eid, night, now)
                if what.lower() not in safe:
                    safe[what.lower()] = (what, holds)
                elif not holds:
                    safe[what.lower()] = (what, "")
        else:
            device = house.device_of(eid)
            what = house.device_name(device) if device else house.label(eid)
            key = eid
        if not what:
            continue
        if what.lower() not in seen:
            seen.add(what.lower())
            found[kind].append(what)
        held = keys.setdefault(what.lower(), [])
        if key not in held:
            held.append(key)
    # What is already safe is said once, never listed as at risk (#1312).
    held = [(what, why) for what, why in safe.values() if why]
    for what, why in held:
        found["space"] = [n for n in found["space"] if n != what]
        house.gave_up(FROST_CHECK, [{"entity_id": k}
                                    for k in keys.get(what.lower()) or ()],
                      f"it reads {why}, and at the rate it loses heat it "
                      "stays above freezing through the forecast low",
                      kind="explained")
    names = [n for k in FROST_KINDS for n in found[k]]
    if not names:
        return []
    named = names[:MAX_FROST_NAMES]
    items = list(dict.fromkeys(k for n in named for k in keys[n.lower()]))
    temp, unit = night["temp"], night["unit"]
    celsius = _to_celsius(temp, unit)
    level = 2 if celsius <= HARD_FREEZE_C else 1 if celsius <= 0 else 0
    season = _cold_season(night["night"] or night["date"])
    told = house.snap.get("frost_told") or {}
    told = told if season and told.get("season") == season else {}
    if told:
        before = set(told.get("items") or ())
        new = [n for n in named if not set(keys[n.lower()]) <= before]
        if level <= int(told.get("level", -1)) and not new:
            # Said already this season, at least this cold, about these.
            house.gave_up(FROST_CHECK, [{"entity_id": k} for k in items],
                          "brAIn already warned about freezing nights this "
                          "winter, and this one is no colder and "
                          "names nothing new", kind="dedupe")
            return []
        # A later warning names what is exposed: what is new first.
        named = new + [n for n in named if n not in new]
    low = numfmt.temperature(temp, unit, whole=True)
    # How far from freezing the low is, in the forecast's own degrees.
    freezing = 32.0 if unit == "°F" else 0.0
    margin = round(temp - freezing)
    below = margin <= 0
    margin_words = (
        "right at freezing" if margin == 0 else
        f"{numfmt.temperature(abs(margin), unit, delta=True, whole=True)} "
        f"{'below' if margin < 0 else 'above'} freezing")
    margin_words += (
        ", so water left in these will freeze" if below else
        ", so only water in the most exposed spots is at risk")
    nothing = ""
    if held:
        nothing = (" Nothing needed for "
                   + join_names([f"{what} ({why})" for what, why in held])
                   + (": at the rate each loses heat, each stays"
                      if len(held) > 1 else
                      ": at the rate it loses heat, it stays")
                   + " above freezing through the low.")
    steps = []
    if found["irrigation"]:
        steps.append("shut off and drain the outdoor taps and irrigation")
    if found["pool"]:
        steps.append("keep the pool pump running or drain its lines")
    if found["space"]:
        steps.append("keep the unheated spaces above freezing (a heater, or "
                     "leave a tap dripping)")
    fix = "; ".join(steps)
    when = " ".join(w for w in (
        f"around {night['hm']}" if night["hm"] else "overnight",
        night["day_words"]) if w)
    if told:
        text = (f"{('Near freezing', 'Below freezing', 'Hard freeze')[level]}"
                f" the night of "
                f"{night['night_words']}: "
                + join_names(named, limit=FROST_SENTENCE_NAMES) + " exposed")
    else:
        text = (f"{('Near-freezing', 'Freezing', 'Hard-freeze')[level]} "
                f"nights this winter ({season}): protect what holds water "
                "outside" if season else
                f"{'Below' if below else 'Near'} freezing the night of "
                f"{night['night_words']}: protect what holds water outside")
    return [{
        "text": text,
        # What this said, kept across passes by the caller
        # (`note_frost_told`); transient, the store keeps no `_` key.
        "_frost": {"season": season, "level": level, "items": items},
        "detail": (f"The forecast low is {low} {when}, {margin_words}. "
                   "At risk here: "
                   + join_names(names[:MAX_FROST_NAMES],
                                limit=FROST_SENTENCE_NAMES) + "."
                   + nothing),
        "fix": fix[:1].upper() + fix[1:] + ".",
        # From the same low the title and the detail say (#2235): water
        # left out freezes below freezing; near it, only the most exposed.
        "severity": "serious" if below else "warning",
        "fixable": False,
        "entity_id": "",
        # The keys the rule is written under, and the names the card shows
        # for them under its count line (`findings_store.item_labels`).
        "items": items,
        "item_names": named,
        "evidence": [{"entity": "", "value": f"forecast low {low}",
                      "when": f"{night['date']} {night['hm']}".strip()}],
        # Retired once the cold hours are over, even by a pass that could
        # not read a forecast (`findings_store.resolve_clear`).
        "valid_until": night["until"],
    }]


CHECKS = [
    {"id": "climate.underheated", "area": "devices",
     "title": "Asked for a temperature it never reaches",
     "needs": ("states", "registry", "thermal"), "run": underheated},
    {"id": "climate.heat_loss", "area": "devices",
     "title": "Loses heat faster than the rest of the house",
     "needs": ("states", "registry", "thermal"), "run": heat_loss},
    {"id": "climate.preheat", "area": "devices",
     "title": "Still warming when the house gets up",
     "needs": ("states", "registry", "thermal", "baselines"), "run": preheat},
    {"id": "climate.freeze", "area": "devices",
     "title": "On course to get cold enough to matter",
     "needs": ("states", "registry", "thermal"), "run": freeze},
    {"id": "climate.window", "area": "devices",
     "title": "Losing heat faster than it can",
     "needs": ("states", "registry", "thermal"), "run": window},
    # `house_advice`: its rows are advice about the whole house, so "stop
    # telling me" on one is a rule for the check, not for what one night
    # named (`server._stops_advice`, #2485). `advice_ends` is the last
    # season it is about: the rule ends with it, unless the words say for
    # good (`corrections.advice_resume`).
    {"id": FROST_CHECK, "area": "devices", "house_advice": True,
     "advice_ends": "spring",
     "title": "Near-freezing night for outdoor water",
     "needs": ("states", "registry", "forecast"), "run": frost_ahead},
]

__all__ = ["CHECKS", "freezing_rooms", "underheated_rooms"]
