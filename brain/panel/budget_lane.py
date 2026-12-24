"""What brAIn checks by rule while its looks are held for budget.

The Resident's first look is what turns a reading a little outside its
band into a finding, and the look is a Claude run: when the session
budget is spent or the account's usage limit is reached, `_resident_gate`
holds the batch and nothing looks. That is right for spending and wrong
for a freezer, a water meter or a lock, because "held" read as "nobody
was told" — the decision trail said `gate_hold` seven times about one
freezer probe and the household heard nothing.

So while a batch is held for budget, the signals about food storage,
water and security are checked here, in code and against what the house
already measured, and **nothing here spends a run or takes an action**:
it returns rows for the normal filing path (`triage.gate`, then shown as
nothing having looked, which is true) and nothing else.

* **Which entities.** Read off structure, never names. Security is the
  entity's domain (a lock, an alarm panel) or a door/window/lock class;
  water is a valve or a water/moisture/flow class; food storage is a
  temperature whose own measured usual is cold (`COLD_USUAL_MAX_C`) and
  held tight (`COLD_SPREAD_MAX_C`) — a fridge or a freezer is a regulated
  band, and an outdoor thermometer in winter is cold but not regulated.
* **What trips.** A reading outside its own band (`resident._judged`, the
  bar the look itself is offered readings at) in the harmful direction,
  by a move a person would notice (`checks.baseline.min_move`), AND past a
  unit-aware limit for food storage: a freezer warmer than -15 °C (5 °F),
  a fridge warmer than 5 °C (41 °F) — the same figures the look is given.
  A probe by a freezer's door that always reads warm is inside its band,
  so the band is what keeps this quiet on a healthy house; the limit is
  what keeps it quiet on a band that only moved a little. A lock that
  says it is jammed and an alarm that says it was triggered trip on their
  own state. A leak, smoke or gas detector is the safety lane's and is
  not checked twice.
* **What is said.** One notice for the pause, whatever kinds it covers
  (#1942): that the closer looks are paused and why, and what is checked by
  rule meanwhile. It is a note, not a problem, and it goes when the looks
  resume. A reading outside its range is its own row, with one short
  "checked by rule" line.
"""
from __future__ import annotations

import datetime as dt

COLD, WATER, SECURITY = "cold", "water", "security"
# What a person reads for each kind.
KIND_WORDS = {COLD: "fridge and freezer", WATER: "water",
              SECURITY: "door, lock and alarm"}
KIND_ORDER = (COLD, WATER, SECURITY)

# The producers, as house checks: filed by code (no model's sentence to
# rewrite), muted by "Stop raising these" like any check, and a notice can
# carry `valid_until`, so it retires itself when its day is over.
TRIP_SOURCE = "check:budget.tripped"
# The notice is not a check's row: it is a note about brAIn's own state
# (#1942), filed open and acknowledged, never judged by a look or muted.
NOTICE_SOURCE = "usage_pause"
# Where it was filed before it was one note per pause, so what that left
# open is cleared with it.
OLD_NOTICE_SOURCE = "check:budget.skipped"
TRIP_TITLE = "Checked by rule while looks were paused"
NOTICE_TITLE = "Closer looks paused"

SECURITY_DOMAINS = frozenset({"lock", "alarm_control_panel"})
SECURITY_CLASSES = frozenset({"door", "garage_door", "window", "opening",
                              "lock", "tamper"})
WATER_DOMAINS = frozenset({"valve"})
WATER_CLASSES = frozenset({"moisture", "water", "volume_flow_rate"})
# States that mean it, read off the entity itself.
TRIPPED_STATES = {"lock": frozenset({"jammed"}),
                  "alarm_control_panel": frozenset({"triggered"})}

# A temperature whose usual is at or under this is kept cold on purpose…
COLD_USUAL_MAX_C = 8.0
# …when its band is this tight (a median absolute deviation, °C).
COLD_SPREAD_MAX_C = 2.5
# Under this usual it is a freezer, else a fridge.
FREEZER_USUAL_MAX_C = -5.0
# Past these, food is at risk whatever the band says.
FREEZER_LIMIT_C = -15.0
FRIDGE_LIMIT_C = 5.0


def _domain(entity_id: str) -> str:
    return str(entity_id or "").split(".", 1)[0]


def _celsius(value: float, unit: str) -> float | None:
    import numfmt  # noqa: PLC0415 — panel-local leaf
    from checks.thermal import _to_celsius  # noqa: PLC0415

    which = numfmt.temperature_unit(unit)
    return _to_celsius(float(value), which) if which else None


def usual_reading(baseline: dict) -> tuple[float, float] | None:
    """``(median, spread)`` of a baseline, or None for one with no median."""
    overall = (baseline or {}).get("overall") or {}
    median, spread = overall.get("median"), overall.get("spread")
    if not isinstance(median, (int, float)) or isinstance(median, bool):
        return None
    return float(median), float(spread or 0.0)


def kind_of(entity_id: str, device_class: str = "",
            baseline: dict | None = None) -> str:
    """`COLD`, `WATER`, `SECURITY` or "" for one entity."""
    domain = _domain(entity_id)
    klass = str(device_class or "").strip().lower()
    if domain in SECURITY_DOMAINS or (domain == "binary_sensor"
                                      and klass in SECURITY_CLASSES):
        return SECURITY
    if domain in WATER_DOMAINS or klass in WATER_CLASSES:
        return WATER
    if klass not in ("", "temperature") or not isinstance(baseline, dict):
        return ""
    usual = usual_reading(baseline)
    unit = str(baseline.get("unit") or "")
    if usual is None:
        return ""
    centre = _celsius(usual[0], unit)
    if centre is None or centre > COLD_USUAL_MAX_C:
        return ""
    # A spread is a difference: no offset in the conversion.
    import numfmt  # noqa: PLC0415
    spread_c = usual[1] / 1.8 if numfmt.temperature_unit(unit) == "°F" \
        else usual[1]
    return COLD if spread_c <= COLD_SPREAD_MAX_C else ""


# Domains whose every change is a security or safety event: a lock, an
# alarm panel, a water valve (the main), a siren.
SAFETY_LANE_DOMAINS = SECURITY_DOMAINS | WATER_DOMAINS | frozenset({"siren"})


def on_safety_lane(entity_id: str, device_class: str = "") -> bool:
    """Whether a change on this entity is a security or safety event, by
    structure: a lock, an alarm panel, a valve or a siren
    (`SAFETY_LANE_DOMAINS`); anything that can be left open
    (`closures.is_closure`: a garage door, a gate, a door or window cover
    or contact); or a binary sensor watching a lock or tamper contact, or
    a leak, smoke, gas or carbon monoxide detector
    (`signals.HOT_SAFETY_CLASSES`). The one definition: what no rule,
    exception or run of ignored looks settles without a look, and what a
    spent budget still keeps a look for (`RESERVED_LOOKS`)."""
    import closures  # noqa: PLC0415 — panel-local
    from signals import HOT_SAFETY_CLASSES  # noqa: PLC0415
    domain = _domain(entity_id)
    klass = str(device_class or "").strip().lower()
    if domain in SAFETY_LANE_DOMAINS:
        return True
    if closures.is_closure(entity_id, {"device_class": klass}):
        return True
    return domain == "binary_sensor" and (
        klass in SECURITY_CLASSES or klass in HOT_SAFETY_CLASSES)


def moves_water(entity_id: str, platform: str = "") -> bool:
    """Whether this entity lets water through: a valve, or a switch of an
    irrigation controller (its zone), by the integration it reports
    through. Stuck open it is a flood, so an answer about its controller
    never quiets it (`server._settled_devices`)."""
    from checks.thermal import IRRIGATION_PLATFORMS  # noqa: PLC0415
    domain = _domain(entity_id)
    return domain in WATER_DOMAINS or (
        domain == "switch"
        and str(platform or "").strip().lower() in IRRIGATION_PLATFORMS)


def water_content(entity_id: str, device_class: str = "") -> bool:
    """A number saying how wet something is (Home Assistant's `moisture`
    class on a `sensor`: soil, a wall), not whether water got out — the
    leak detector is the `binary_sensor` of that class."""
    return (_domain(entity_id) == "sensor"
            and str(device_class or "").strip().lower() == "moisture")


# Home Assistant's units for the `gas` class on a `sensor`: gas used.
GAS_VOLUME_UNITS = frozenset({"m³", "ft³", "l", "ccf", "mcf"})


def air_figure(entity_id: str, device_class: str = "",
               unit: str = "") -> bool:
    """A number saying how much carbon monoxide, smoke or leaking gas is in
    the air: a `sensor` of a detector's class that is neither a gas meter
    nor soil."""
    from signals import HOT_SAFETY_CLASSES  # noqa: PLC0415
    klass = str(device_class or "").strip().lower()
    return (_domain(entity_id) == "sensor" and klass in HOT_SAFETY_CLASSES
            and not water_content(entity_id, klass)
            and not (klass == "gas" and str(unit or "").strip().lower()
                     in GAS_VOLUME_UNITS))


# While the owner's session budget is spent and the account still takes
# runs, this many first looks per `RESERVED_WINDOW_S` are kept for a batch
# of safety-lane changes (`on_safety_lane`): an unlock is judged, where a
# soil-moisture tick waits for the budget like everything else. A look is
# the cheap tier, and the window is the session's own five hours.
RESERVED_LOOKS = 6
RESERVED_WINDOW_S = 5 * 3600


def reserve_left(spent_at, now: float) -> int:
    """How many reserved looks the window still holds, given when the
    earlier ones ran (``spent_at``, epoch seconds)."""
    recent = [t for t in spent_at or () if now - float(t) < RESERVED_WINDOW_S]
    return max(0, RESERVED_LOOKS - len(recent))


def _reading(entity_id: str, live: dict, signal: dict):
    """The entity's state now (the bus keeps `live` current), else the
    value its signal carried."""
    row = (live or {}).get(entity_id)
    if isinstance(row, dict) and str(row.get("state") or "") not in (
            "", "unknown", "unavailable"):
        return str(row["state"])
    for ev in (signal or {}).get("evidence") or ():
        if isinstance(ev, dict) and ev.get("entity") == f"{entity_id}.value":
            return str(ev.get("value") or "")
    return ""


def _unusual_bar(value: float, baseline: dict, bucket: int,
                 unit: str) -> bool:
    """Whether `base.unusual` itself would call this reading unusual, by
    its own measures (#1938): `baselines.deviation` past its spread bar
    (`UNUSUAL_SPREADS`, `UNUSUAL_SPREADS_OVERALL` off the whole history),
    no consistent drift (`DRIFT_SPREADS`: the walk, which
    `forecast.decline` reports), and not in line with where the last week
    has been (`recent_level`). One answer for "outside its usual range",
    whichever of the two files the row."""
    import baselines  # noqa: PLC0415 — panel-local
    from checks import baseline as base  # noqa: PLC0415

    drift = baseline.get("trend") or {}
    if drift.get("consistent") and abs(
            float(drift.get("spreads") or 0.0)) >= base.DRIFT_SPREADS:
        return False
    found = baselines.deviation(value, baseline, bucket)
    if not found:
        return False
    bar = (base.UNUSUAL_SPREADS if found["source"] == "hour"
           else base.UNUSUAL_SPREADS_OVERALL)
    if abs(found["sigmas"]) < bar:
        return False
    return not base.recent_level(baseline, found, unit)


def past_food_line(value: float, baseline: dict) -> bool:
    """Whether a food-storage reading (`kind_of` said `COLD`) is past its
    alarm line: a freezer warmer than `FREEZER_LIMIT_C`, a fridge
    warmer than `FRIDGE_LIMIT_C`, decided by its own measured usual. A
    reading or a usual this cannot convert says True, so nothing unread is
    settled as safe."""
    usual = usual_reading(baseline)
    unit = str((baseline or {}).get("unit") or "")
    if usual is None:
        return True
    reading_c, usual_c = _celsius(value, unit), _celsius(usual[0], unit)
    if reading_c is None or usual_c is None:
        return True
    limit_c = (FREEZER_LIMIT_C if usual_c <= FREEZER_USUAL_MAX_C
               else FRIDGE_LIMIT_C)
    return reading_c > limit_c


def food_warm(value: float, baseline: dict) -> bool:
    """Whether a food-storage reading is past its alarm line AND warmer
    than this fridge or freezer usually is by a move a person would notice:
    one that has always sat above the line is not warming."""
    from checks.baseline import min_move  # noqa: PLC0415
    usual = usual_reading(baseline)
    return past_food_line(value, baseline) and (
        usual is None or value - usual[0]
        >= min_move(str(baseline.get("unit") or "")))


def _measured_trip(entity_id: str, kind: str, value: float, baseline: dict,
                   bucket: int, unusual_held: bool = False) -> dict | None:
    """A numeric reading outside its band the harmful way, or None.

    Food storage keeps the look's own bar and the drift (a freezer warming
    for days is the fault), because its limit is the safety test and the
    band only keeps a healthy house quiet. Every other reading is held to
    `base.unusual`'s bar, drift test and record (#1938): a rule standing
    in for the look may not call a reading unusual that brAIn's own
    measure of unusual would not, and while the household's answers hold
    `base.unusual` back (`unusual_held`) it files none either.
    """
    import resident  # noqa: PLC0415 — the look's own bar, read lazily
    from checks.baseline import min_move  # noqa: PLC0415

    usual = usual_reading(baseline)
    if usual is None:
        return None
    unit = str(baseline.get("unit") or "")
    judged = resident._judged(value, baseline, bucket)
    drift = baseline.get("trend") or {}
    drifted = bool(drift.get("consistent")) and float(
        drift.get("spreads") or 0.0) >= resident.USUAL_DRIFT_SPREADS
    if kind == COLD:
        outside = bool(judged and judged["outside"]) or drifted
    else:
        if unusual_held:
            return None
        outside = _unusual_bar(value, baseline, bucket, unit)
        drifted = False
    # Warmer for food storage, more for water: the direction that harms.
    if not outside or value <= usual[0] or value - usual[0] < min_move(unit):
        return None
    out = {"value": value, "usual": usual[0], "spread": usual[1],
           "unit": unit, "drifted": drifted and not (
               judged and judged["outside"])}
    if kind == COLD:
        reading_c, usual_c = _celsius(value, unit), _celsius(usual[0], unit)
        if reading_c is None or usual_c is None:
            return None
        limit_c = (FREEZER_LIMIT_C if usual_c <= FREEZER_USUAL_MAX_C
                   else FRIDGE_LIMIT_C)
        if reading_c <= limit_c:
            return None
        out["limit_c"] = limit_c
    return out


def check(pending: list[dict], baselines: dict, names: dict, live: dict,
          bucket: int, unusual_held: bool = False,
          after_rain: dict | None = None) -> dict:
    """Every held signal about food storage, water or security, checked.

    ``pending`` is the Resident's held batch; ``baselines`` the baseline
    store's entities; ``names`` `server._NAMES` (``name``, ``class``);
    ``live`` `findings_store.LIVE_STATES`. Returns ``{"seen": {kind:
    [entity ids]}, "trips": [{entity, kind, name, state | measured}],
    "inside": [{entity, kind, name} read and not tripped], "explained":
    [{entity, name, why}]}``.
    ``unusual_held`` is whether the household's answers hold `base.unusual`
    back (`rule_record.holds` over its scorecard row). ``after_rain`` is
    ``{entity: why}`` for the outdoor soil-moisture sensors it has rained
    on lately (`checks.baseline.after_rain`): a wet reading there is the
    rain, so it is no trip and goes under ``explained`` with its why.
    Pure: no store, no clock, no run.
    """
    seen: dict[str, list[str]] = {}
    trips: list[dict] = []
    inside: list[str] = []
    explained: list[dict] = []
    for sig in pending or ():
        if not isinstance(sig, dict) or sig.get("finding_ts"):
            # A filed row is on the list already, and is shown whether or
            # not a look reaches it (the stale sweep).
            continue
        eid = str(sig.get("subject") or "")
        if "." not in eid:
            continue
        row = (names or {}).get(eid) or {}
        baseline = (baselines or {}).get(eid)
        kind = kind_of(eid, row.get("class") or "", baseline)
        if not kind or eid in seen.get(kind, ()):
            continue
        seen.setdefault(kind, []).append(eid)
        state = _reading(eid, live, sig)
        name = str(row.get("name") or eid)
        tripped = TRIPPED_STATES.get(_domain(eid))
        if tripped is not None:
            if state.lower() in tripped:
                trips.append({"entity": eid, "kind": kind, "name": name,
                              "state": state.lower()})
            elif state:
                inside.append({"entity": eid, "kind": kind, "name": name})
            continue
        try:
            value = float(state)
        except (TypeError, ValueError):
            continue
        if not isinstance(baseline, dict):
            continue
        # The reading in the unit its band and limit were measured in: a
        # probe that reports °F now against a band learnt in °C was a cold
        # freezer called warm.
        from checks._util import in_unit_of  # noqa: PLC0415
        own = str(row.get("unit") or "")
        value = in_unit_of(value, own, str(baseline.get("unit") or ""))
        found = _measured_trip(eid, kind, value, baseline, bucket,
                               unusual_held)
        if found and own and own != found["unit"]:
            found["read"], found["read_unit"] = float(state), own
        rained = (after_rain or {}).get(eid) if kind == WATER else ""
        if found and rained:
            explained.append({"entity": eid, "name": name, "why": rained})
            found = None
        if found:
            trips.append({"entity": eid, "kind": kind, "name": name,
                          "measured": found})
        else:
            inside.append({"entity": eid, "kind": kind, "name": name})
    return {"seen": seen, "trips": trips, "inside": inside,
            "explained": explained}


# A trip's step, by kind.
FIX_WORDS = {
    COLD: "Check that its door is shut and that it is running, and keep "
          "the food cold until it is back in its usual range.",
    WATER: "Check what it measures for water running or leaking.",
    SECURITY: "Check it in person.",
}


# What a trip's detail ends with (#1942): one short note. Why the looks are
# paused is said once, by the notice.
CHECKED_BY_RULE = "Checked by rule while brAIn's closer looks were paused."


def skipped_because(why: str = "") -> str:
    """The short note a trip filed here carries. ``why`` is said by the
    notice, never on every row."""
    return CHECKED_BY_RULE


def trip_text(trip: dict) -> str:
    """The row's title: stable per entity, so a re-report is one row."""
    name = trip["name"]
    if trip.get("state"):
        return f"{name} says {trip['state']}"
    if trip["kind"] == COLD:
        return f"{name} is warmer than it is kept"
    return f"{name} is higher than its usual range"


def titles_for(row: dict) -> set[str]:
    """Every title `trip_text` can give this entity (``entity``, ``kind``,
    ``name``), so a trip that is over can be found by it."""
    states = TRIPPED_STATES.get(_domain(row["entity"]), ())
    if states:
        return {trip_text({**row, "state": s}) for s in states}
    return {trip_text(row)}


def trip_row(trip: dict, why: str) -> dict:
    """A wire-shaped finding for one trip. No action, nothing fixable."""
    import numfmt  # noqa: PLC0415

    name = trip["name"]
    if trip.get("state"):
        said = f"{name} reported {trip['state']}."
    else:
        m = trip["measured"]
        unit = m["unit"]

        def q(v):
            return (numfmt.temperature(v, unit) if trip["kind"] == COLD
                    else numfmt.quantity(v, unit))
        low, high = m["usual"] - 3 * m["spread"], m["usual"] + 3 * m["spread"]
        # The reading in the unit the sensor reports it in, and the
        # house's beside it where they differ.
        now_said = (numfmt.as_read(m["read"], m["read_unit"])
                    if "read" in m else
                    numfmt.as_read(m["value"], unit)
                    if trip["kind"] == COLD else q(m["value"]))
        said = (f"{name} reads {now_said}; it usually reads "
                f"{q(m['usual'])} (from {q(low)} to {q(high)})")
        if m.get("drifted"):
            said += ", and has been climbing for days"
        if "limit_c" in m:
            said += (", and it is warmer than "
                     f"{numfmt.temperature(m['limit_c'], '°C', whole=True)}, "
                     "past which food is not kept safely")
        said += "."
    return {
        "text": trip_text(trip),
        # One short note that a rule, not a look, read it (#1942); why
        # the looks are paused is the notice's to say, once.
        "detail": f"{said} {CHECKED_BY_RULE}",
        # What to do about it, by kind: a trip is a reading at stake, and
        # an empty step would be shown as "nothing needs doing".
        "fix": FIX_WORDS[trip["kind"]],
        "kind": "problem",
        "severity": "warning",
        "fixable": False,
        "entity_id": trip["entity"],
        "source": TRIP_SOURCE,
        "source_title": TRIP_TITLE,
    }


def notice_row(seen: dict, tripped: int, why: str,
               local: dt.datetime) -> dict:
    """The ONE notice for a pause (#1942): that brAIn's closer looks are
    paused and why, and which kinds of reading it checks by rule meanwhile.

    ``seen`` is ``{kind: [entity ids]}`` over the pause so far. An
    informational row (`triage.is_note`, never `to_notes`: it stays on
    the list while the pause lasts): written by the pause itself, so it is a status and
    nothing for a look to judge, and it asks for no decision — no Dismiss
    advice, no fix. Its text is dated and stable, so a later pass that read
    more kinds refreshes its detail rather than filing a second one; the
    server clears it the moment looks resume (`server._budget_lane_resumed`)
    and `valid_until` retires it at midnight whatever happens. A reading
    outside its range is never told here: it is its own row.
    """
    import numfmt  # noqa: PLC0415

    kinds = [KIND_WORDS[k] for k in KIND_ORDER if seen.get(k)]
    stamp = f"{local:%a} {local.day} {local:%b}"
    if len(kinds) > 1:
        kinds_said = ", ".join(kinds[:-1]) + " and " + kinds[-1]
    else:
        kinds_said = kinds[0] if kinds else "some"
    n = sum(len(v) for v in seen.values())
    found = ("" if not tripped else
             " The one outside its usual range is listed on its own."
             if tripped == 1 else
             f" The {tripped} outside their usual range are listed on their "
             "own.")
    midnight = (local + dt.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return {
        "text": f"brAIn's closer looks are paused ({stamp})",
        "detail": (f"They are paused because {why}. Meanwhile brAIn checks "
                   f"{kinds_said} readings by rule against what the house "
                   f"usually reads ({numfmt.count(n, 'reading', 'readings')}"
                   f" so far).{found} This goes away when the looks "
                   "resume."),
        "kind": "change",
        "informational": True,
        "severity": "info",
        "fixable": False,
        "source": NOTICE_SOURCE,
        "source_title": NOTICE_TITLE,
        "valid_until": int(midnight.timestamp()),
    }


__all__ = [
    "CHECKED_BY_RULE", "COLD", "KIND_ORDER", "KIND_WORDS", "NOTICE_SOURCE",
    "OLD_NOTICE_SOURCE", "SECURITY",
    "TRIP_SOURCE", "WATER", "check", "food_warm", "kind_of", "moves_water", "notice_row",
    "skipped_because", "titles_for", "trip_row", "trip_text", "usual_reading",
]
