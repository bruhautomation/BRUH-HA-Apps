"""A smoke, gas, CO or leak detector that reads tripped NOW.

The safety lane (`server._note_safety`) files a card on a TRANSITION into
the tripped state, seen on the event bus. That is the right door for a
detector going off while somebody is home, and the wrong one for every
other case: a sensor that was already wet when the panel started, or that
tripped while the add-on was being updated, was never a transition anything
saw — so the only thing between it and a person was the Resident's first
look, and on a real house that look set a related row to "watch" saying
there was "no active leak" while the moisture sensor beside it had read
`on` for a week.

So this is the deterministic half of the same rule: on every checks pass,
any binary sensor of a hot safety class whose state is a tripped state is a
critical row. No window and no floor — a leak sensor that reads wet is the
one state in a house that is wrong by itself. The text is stable (it names
the sensor and what it detects; how long it has read so is in the detail),
so the store dedupes it pass after pass, and it clears itself when the
sensor reads dry, `clear_resolved`'s rule for a check that ran.

The classes and states are the lane's (`signals.HOT_SAFETY_CLASSES` /
`HOT_SAFETY_STATES`), spelled here because the checks import nothing of the
panel's, and a test holds the two equal. Only a class the registry or the
state declares counts: a model's reading that ADDS a safety class
(`world_model.added_safety`) deliberately does not reach a deterministic
lane, and this is one.

`safety.food_warm`, below, is the other rule here: a freezer or a fridge that
has been far too warm for food for `FOOD_HOLD_S`.
"""
from __future__ import annotations

import datetime as dt
import logging

import numfmt

from ._util import (CouldNotLook, House, domain_of, evidence_for, house_tz,
                    num, parse_ts)

log = logging.getLogger("brain.checks")

TRIPPED_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide", "moisture"})
TRIPPED_STATES = frozenset({"on", "detected", "wet", "unsafe"})

# What each class detects, in the words the card leads with. The lane's own
# labels (`server.SAFETY_LABELS`) are titles; these sit inside a sentence.
DETECTS = {"moisture": "a water leak", "smoke": "smoke", "gas": "gas",
           "carbon_monoxide": "carbon monoxide"}

FIX = ("Go and look. brAIn does not act on smoke, water or gas on its own. "
       "If the sensor is wrong — wet from cleaning, or faulty — dry or "
       "replace it, and this clears itself the next time it reads clear.")


def _class_of(house: House, eid: str, st: dict) -> str:
    attrs = st.get("attributes") or {}
    reg = house.registry.get(eid) or {}
    return str(attrs.get("device_class") or reg.get("device_class")
               or reg.get("original_device_class") or "")


def _since(value, now: float) -> str:
    ts = parse_ts(value)
    if ts is None:
        return ""
    hours = max(0.0, now - ts) / 3600
    if hours < 1:
        return " for under an hour"
    if hours < 1.5:
        return " for about an hour"
    if hours < 48:
        return f" for about {int(round(hours))} hours"
    return f" for about {int(round(hours / 24))} days"


def tripped(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    out = []
    for eid in sorted(house.states):
        if domain_of(eid) != "binary_sensor" or not house.enabled(eid):
            continue
        st = house.states.get(eid) or {}
        state = str(st.get("state") or "").lower()
        if state not in TRIPPED_STATES:
            continue
        klass = _class_of(house, eid, st)
        if klass not in TRIPPED_CLASSES:
            continue
        if not house.should_report(eid, "safety.tripped"):
            continue
        name = house.label(eid)
        what = DETECTS.get(klass, "a safety alarm")
        out.append({
            "text": f"{name} is reporting {what}",
            "detail": (f"{name} has read {state}"
                       f"{_since(st.get('last_changed'), now)}. A tripped "
                       "detector is reported on every pass while it stays "
                       "tripped, whether or not anything saw it go off."
                       + house.placed(eid)),
            "fix": FIX,
            "severity": "critical",
            "fixable": False,
            "entity_id": eid,
            "evidence": evidence_for([eid], state),
        })
    return out


# --- a freezer or a fridge too warm for food ---------------------------
#
# Everything else that would say so can be off: `base.unusual` can be muted
# or answered, a look can judge it away, and the budget lane's rule runs only
# while looks are held. This one is always on, files its own card with
# nothing in between (`DIRECT`), and an answer given about the probe's usual
# range does not cover it (`corrections.NEVER_CHECKS`).
#
# Which probes: a temperature whose own measured usual is cold and tight
# (`budget_lane.kind_of`), that measures the house and not the outdoors or a
# machine's coil (`baseline.not_a_house_reading`), and that something KEEPS
# cold. An unheated garage in January is cold and tight too, so one of three
# things has to say so: an automation cools it off this very reading, it is
# kept `FOOD_OVER_C` colder than outdoors usually is, or it is called a
# freezer or a fridge.
#
# The line: `FOOD_OVER_C` above the top of the range it usually reads in, or
# `FOOD_HELD_OVER_C` above the limit an automation holds it at, whichever is
# lower — and never under the reading at which food is at risk at all
# (`budget_lane.FREEZER_LIMIT_C`). Held for `FOOD_HOLD_S`, because a freezer
# defrosting itself passes any line for a while; read off five-minute
# statistics, so a pass that starts in the middle knows how long it has been.
#
# Cold again is a second line, further down (`cold_c`): under the first by as
# much as this appliance's reading ordinarily moves, the width of its usual
# range and at least `FOOD_SWING_C`, and never colder than that range. A
# failing freezer hovers round the first line, and one line for both filed a
# new card and rang the phone on every swing.
FOOD_OVER_C = 8.3
FOOD_HELD_OVER_C = 4.4
# What the air in a freezer or a fridge moves between two starts of its
# compressor. A usual range is read off hourly means, which hide it.
FOOD_SWING_C = 3.0
FOOD_HOLD_S = 45 * 60
# Warm for longer than the statistics reach back with no card about it: it
# has been answered, or it is not a freezer in use. Nothing new is filed.
FOOD_WINDOW_S = 3 * 86400
# The newest five-minute mean may be this old, and a hole this long in them
# does not end a stretch.
FOOD_STALE_S = 25 * 60


def _food_unit(house: House, eid: str, band: dict) -> str:
    st = house.read_state(eid)
    return str((st.get("attributes") or {}).get("unit_of_measurement")
               or band.get("unit") or "")


# What an automation that cools something switches.
COOLED_BY = frozenset({"switch", "input_boolean", "climate"})


def _held_limit(house: House, eid: str, unit: str
                ) -> tuple[float | None, str]:
    """The reading the automations that cool this probe start at, in °C, and
    the automation's name: a cold numeric `above` on it, a number or a helper
    read now, in a running automation that switches something on. An attic
    fan that starts at 25 °C keeps nothing cold. ``(None, "")`` when none
    does."""
    import budget_lane  # noqa: PLC0415 — panel-local
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    def value_of(other: str):
        return num((house.states.get(other) or {}).get("state"))

    found: list[tuple[float, str]] = []
    for cfg in house.snap.get("automations") or ():
        if not isinstance(cfg, dict):
            continue
        blocks = [b for t in shadow.triggers_of(cfg)
                  if shadow.kind_of(t) == "numeric_state"
                  for b in shadow._bounds(t) or ()]  # noqa: SLF001
        limits = [shadow._limit(b["above"], value_of)  # noqa: SLF001
                  for b in blocks if b["entity"] == eid
                  and b["above"] not in (None, "")]
        limits = [x for x in limits if x is not None]
        if not limits or not any(
                str(call.get("service") or "").split(".", 1)[-1]
                in shadow.START_VERBS and domain_of(str(target)) in COOLED_BY
                for call in shadow.would_do(cfg)
                for target in call.get("entity_id") or ()):
            continue
        entity = house.automation_entity(str(cfg.get("id") or ""))
        if (house.states.get(entity) or {}).get("state") == "off":
            continue
        limit = budget_lane._celsius(min(limits), unit)  # noqa: SLF001
        if limit is not None and limit <= budget_lane.COLD_USUAL_MAX_C:
            found.append((limit, str(cfg.get("alias") or "").strip()))
    return min(found) if found else (None, "")


def food_lines(house: House) -> dict[str, dict]:
    """Every probe that keeps food cold, and the reading past which it is far
    too warm: ``{entity_id: {"line_c", "cold_c", "unit", "band", "held",
    "freezer"}}``."""
    import budget_lane  # noqa: PLC0415 — panel-local
    import corrections  # noqa: PLC0415 — panel-local
    from . import baseline as base  # noqa: PLC0415 — it reads this module

    bands = (house.snap.get("baselines") or {}).get("entities") or {}

    def usual_c(eid: str, band: dict) -> tuple[float, float] | None:
        """The middle and the top of a band's usual range, in °C."""
        usual = budget_lane._usual(band)  # noqa: SLF001
        unit = str(band.get("unit") or "")
        if usual is None:
            return None
        middle = budget_lane._celsius(usual[0], unit)  # noqa: SLF001
        top = budget_lane._celsius(  # noqa: SLF001
            usual[0] + base.USUAL_BAND_SPREADS * abs(usual[1]), unit)
        return None if middle is None or top is None else (middle, top)

    outdoor = str((house.snap.get("thermal") or {}).get("outdoor") or "")
    outside = usual_c(outdoor, bands.get(outdoor) or {})
    out: dict[str, dict] = {}
    for eid, stored in sorted(bands.items()):
        if (eid == outdoor or domain_of(eid) != "sensor"
                or eid not in house.states or not house.enabled(eid)):
            continue
        st = house.read_state(eid)
        if _class_of(house, eid, st) != "temperature":
            continue
        band = house.read_baseline(eid, stored)
        if budget_lane.kind_of(eid, "temperature", band) != budget_lane.COLD:
            continue
        usual = usual_c(eid, band)
        if usual is None or base.not_a_house_reading(house, eid, st):
            continue
        middle, top = usual
        unit = _food_unit(house, eid, band)
        held, alias = _held_limit(house, eid, unit)
        device = house.device_of(eid)
        if (held is None
                and not (outside and outside[0] - middle >= FOOD_OVER_C)
                and not corrections.named_for_food(eid, " ".join(
                    n for n in (house.name(eid), house.device_name(device)
                                if device else "") if n))):
            continue
        freezer = middle <= budget_lane.FREEZER_USUAL_MAX_C
        line = top + FOOD_OVER_C
        if held is not None:
            line = min(line, max(top, held) + FOOD_HELD_OVER_C)
        line = max(line, budget_lane.FREEZER_LIMIT_C if freezer
                   else budget_lane.FRIDGE_LIMIT_C)
        out[eid] = {
            "line_c": line,
            "cold_c": max(top, line - max(FOOD_SWING_C, 2 * (top - middle))),
            "unit": unit, "band": band, "freezer": freezer,
            "held": alias if held is not None else ""}
    return out


def _food_reading(st: dict | None, unit: str) -> float | None:
    """The probe's reading in °C, or None when it gives none."""
    import budget_lane  # noqa: PLC0415 — panel-local
    value = num((st or {}).get("state"))
    return None if value is None else budget_lane._celsius(value, unit)  # noqa: SLF001


def food_over(snap: dict) -> list[str]:
    """The probes past their line right now: the ones `snapshot.collect`
    fetches the last days of. None on an ordinary day."""
    house, out = House(snap), []
    for eid, food in food_lines(house).items():
        reading = _food_reading(house.states.get(eid), food["unit"])
        if reading is not None and reading > food["line_c"]:
            out.append(eid)
    return out


async def food_series(session, snap: dict, now: float) -> dict | None:
    """The recent readings of each freezer and fridge past its line: {}
    while they are all cold, None when the recorder did not answer."""
    import appliances  # noqa: PLC0415 — panel-local
    try:
        warm = food_over(snap)
        return await appliances.fetch(session, warm, dt.datetime.fromtimestamp(
            now - FOOD_WINDOW_S, tz=dt.timezone.utc)) if warm else {}
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read how long a freezer has been warm: %s", exc)
        return None


def _over_since(rows: list, food: dict, now: float) -> float | None:
    """When the stretch above the line that is still running began, off
    five-minute means; None when the newest one is not above it."""
    import budget_lane  # noqa: PLC0415 — panel-local
    import thermal  # noqa: PLC0415 — panel-local

    began = None
    for at, value in sorted(thermal._hourly_map(rows).items(),  # noqa: SLF001
                            reverse=True):
        reading = budget_lane._celsius(value, food["unit"])  # noqa: SLF001
        if ((began or now) - at > FOOD_STALE_S or reading is None
                or reading <= food["line_c"]):
            break
        began = float(at)
    return began


def _door(house: House, eid: str) -> str:
    """What the door contact on the probe's own device says, as a sentence."""
    for other in sorted(house.siblings(eid)):
        st = house.states.get(other) or {}
        if domain_of(other) == "binary_sensor" and _class_of(
                house, other, st) in ("door", "opening") and st.get(
                    "state") in ("on", "off"):
            return (f" {house.name(other)} says the door is "
                    f"{'open' if st['state'] == 'on' else 'shut'}.")
    return ""


def food_warm(snap: dict, now: float) -> list[dict]:
    """A freezer or a fridge far too warm for food for `FOOD_HOLD_S`."""
    from . import baseline as base, devices  # noqa: PLC0415

    house = House(snap)
    # The card already on the list about each probe, by its text: the day in
    # it is the day the stretch began, and stays that for as long as it runs.
    cards = _food_cards(snap)
    series = snap.get("food_series")
    out = []
    for eid, food in food_lines(house).items():
        st = house.read_state(eid)
        name, card = house.label(eid), cards.get(eid)
        reading = _food_reading(st, food["unit"])
        if reading is None:
            # Silent is not cold again. A probe with no card says nothing.
            if card:
                out.append(_food_row(eid, card, (
                    f"{name} has stopped reporting, so brAIn cannot tell "
                    "whether it is cold again."), st))
            continue
        # On the list it stays there, the same card, until it is cold again.
        over = reading > food["line_c"]
        if not (over or (card and reading > food["cold_c"])) \
                or devices.out_of_range(st, eid, house.world, house):
            continue
        if not house.should_report(eid, "safety.food_warm"):
            continue
        if over and series is None:
            raise CouldNotLook("the recorder did not answer for a freezer or "
                               "fridge that is warm now")
        since = _over_since((series or {}).get(eid) or [], food, now)
        if not card:
            if since is None or now - since < FOOD_HOLD_S:
                continue
            if now - since > FOOD_WINDOW_S - 3600:
                house.gave_up("safety.food_warm", [{"entity_id": eid}],
                              "it has been this warm for days, so it is not "
                              "a freezer or a fridge that has just failed",
                              kind="explained")
                continue
            day = dt.datetime.fromtimestamp(since, tz=house_tz())
            card = (f"{name} has been too warm for food since "
                    f"{day:%A} {day.day} {day:%b}")
        usual = base.usual_range(
            {**(food["band"].get("overall") or {}), "value": 0.0},
            str(food["band"].get("unit") or ""))
        said = base._read_now({"value": num(st.get("state"))},  # noqa: SLF001
                              food["unit"])
        for_ = "" if since is None else f" for {numfmt.span(now - since)}"
        detail = (f"It reads {said}, and has been far above its usual "
                  f"range{for_}. It usually reads {usual}."
                  f"{_door(house, eid)}")
        if food["held"]:
            detail += (f" “{food['held']}” should be cooling it.")
        cold, unit = numfmt.in_unit(food["cold_c"], "°C", food["unit"])
        detail += (" This clears when it is down to "
                   f"{numfmt.as_read(round(cold, 1), unit)}.")
        out.append(_food_row(eid, card, detail + house.placed(eid), st))
    return out


def _food_cards(snap: dict) -> dict[str, str]:
    return (snap.get("cards") or {}).get("check:safety.food_warm") or {}


def food_claimed(snap: dict, now: float) -> set[str]:
    """The probes `food_warm` has a card for, which no other rule about the
    same reading files a second one about (`base.unusual`)."""
    try:
        return {row["entity_id"]
                for row in food_warm({**snap, "_trail": []}, now)}
    except CouldNotLook:
        return set(_food_cards(snap))


def _food_row(eid: str, text: str, detail: str, st: dict) -> dict:
    return {"text": text, "detail": detail, "fix": FOOD_FIX,
            "severity": "critical", "fixable": False, "entity_id": eid,
            "evidence": evidence_for([eid], str(st.get("state") or ""))}


FOOD_FIX = ("Check that the door is shut and that it has power. If it is not "
            "cooling, move the food to another one now. This clears itself "
            "when it is cold again.")


def food_watch(snap: dict) -> dict[str, dict]:
    """What the event bus watches between passes (`checks.watches`)."""
    house = House(snap)

    def over(food, line="line_c"):
        def test(st: dict) -> bool | None:
            reading = _food_reading(st, food["unit"])
            return None if reading is None else reading > food[line]
        return test

    def level(food):
        return lambda st: _food_reading(st, food["unit"])

    # Past the hold, for the last five-minute mean to be written.
    return {eid: {"hold_s": FOOD_HOLD_S + 6 * 60, "over": over(food),
                  "still": over(food, "cold_c"),
                  "level": level(food), "step": FOOD_WORSE_C}
            for eid, food in food_lines(house).items()}


# How much warmer than when it was last said is worth saying again.
FOOD_WORSE_C = 5.6


CHECKS = [
    {"id": "safety.tripped", "area": "devices", "title": "Safety detectors reading tripped",
     "needs": ("states", "registry"), "run": tripped},
    {"id": "safety.food_warm", "area": "devices",
     "title": "Freezer or fridge too warm for food",
     "needs": ("states", "registry", "baselines"), "run": food_warm,
     "direct": True, "watch": food_watch},
]
