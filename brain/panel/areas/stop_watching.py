"""Stop watching, stop raising, and a sensor that does not read the room."""
from __future__ import annotations

import asyncio
import logging
import re

from aiohttp import web

import answers as answers_mod
import automation_writer
import budget_lane
import checks
import corrections
import decision_trail
import episodes
import facts_store
import findings_store
import importance
import notify_router
import numfmt
import rule_record
import textclip

import areas.checks as checks_area
import areas.findings as findings_area
import areas.notify as notify_area
from areas.options import log_safe
from areas.common import _NAMES, _device_class, _json_body, person_only

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# "Stop watching this" — every check skips one thing, by the owner's press
# ---------------------------------------------------------------------------
#
# The rule it writes is the one the `entity` correction scope already wrote
# from a reason ("anything about it", `corrections.apply_plan`): an
# `exception:*` fact on the entity, which `House.withheld_by` reads for
# every check on it and, through `_device_rule`, on the rest of its device.
# The press only makes that scope one tap rather than a sentence a model has
# to read. It carries the report's finding key, so the toast's Undo on the
# Ignore it rides with takes it back too (`facts_store.forget_exceptions`),
# and it is listed in Knowledge › Not watched, where Watch again deletes it.


def _cannot_stop_watching(finding: dict) -> str:
    """Why this report cannot offer "Stop watching", or "" when it can.

    The quick reasons' floor (`answers.can_stop_watching`) and then what
    only the server holds: the classes on the entity's device (a leak
    sensor's battery is the leak sensor's), the protected list, and the
    checks no correction may reach (`corrections.never_covered`).
    """
    if not answers_mod.can_stop_watching(finding):
        return "brAIn always watches safety and security devices"
    eid = str(finding.get("entity_id") or "")
    if not rule_record.quietable(str(finding.get("source") or "")):
        return "brAIn always watches safety and security devices"
    family, classes, _device = findings_area._device_family(eid)
    own = str((_NAMES.get(eid) or {}).get("class") or "")
    if corrections.never_covered(
            eid, corrections.check_of(finding), device_class=own,
            protected=automation_writer.protected_patterns(),
            device_classes=classes):
        return "brAIn always watches safety, security and protected devices"
    return ""


def _serious(row: dict) -> bool:
    """Whether this report is never ignored in one press (`answers.one_press`).

    What a reply never makes old news (`notify._never_minor`), what Ignore
    offers no quick reason on (`answers.never_quick`), and one that names a
    thing no correction may reach, a thing on a device with a lock, a door or
    a leak sensor, or, in its headline or that thing's name, one of the words
    a card is called Security or Safety by (`importance`): a relay that opens
    the garage door is only a switch. What cannot be told is serious: a thing
    the last checks pass did not see, a whole integration, a row that cannot
    be read.
    """
    try:
        if notify_area._never_minor(row) or answers_mod.never_quick(
                row, notify_router.is_urgent(row)):
            return True
        named = {row.get("entity_id"), row.get("integration"),
                 *(row.get("items") or []), *(row.get("about") or []),
                 *(row.get("touches") or []),
                 *(e.get("entity") for e in row.get("evidence") or [])} - {None, ""}
        if named - _NAMES.keys():
            return True
        said = " ".join(str(x or "") for x in (row.get("text"), row.get("claim"), *(
            _NAMES[eid].get("name") for eid in named)))
        # A garage is a room too, on a card that names what is in it.
        words = importance.HARM_WORDS - ({"garage"} if named else set())
        if words & set(re.findall(r"\b([a-z]+?)s?\b", said.lower())):
            return True
        check = corrections.check_of(row)
        return any(findings_area._floor_covers(eid, check)
                   or any(budget_lane.on_safety_lane(e, _device_class(e))
                          for e in findings_area._device_family(eid)[0])
                   for eid in named)
    except Exception as exc:  # noqa: BLE001 — unreadable is serious
        log.debug("could not tell how serious a report is: %s", exc)
        return True


def _heat_detector(eid: str) -> bool:
    """Whether this is a heat detector: Home Assistant's `heat` class, or,
    where a sensor has no class at all, its name. A heat pump's or a
    heater's own reading has a class or a unit, and is not one."""
    row = _NAMES.get(eid) or {}
    if row.get("class"):
        return row["class"] == "heat"
    return (eid.split(".", 1)[0] in answers_mod.SENSOR_DOMAINS and not row.get("unit")
            and "heat" in re.findall(r"[a-z]+", f"{eid} {row.get('name') or ''}".lower()))


def set_aside(now: float | None = None) -> frozenset[str]:
    """What a sentence about the house now or last night leaves out: what
    the household said is broken or finished with (`corrections.known_faulty`)
    and what an older answer asked to have ignored
    (`corrections.asked_left_out`), which every check and look still reads.

    A heat detector asked to be left out is not, whichever answer asked.
    An older answer is under Stop watching's floors: never on a security or
    safety check, a lock, an alarm, a safety sensor (`episodes.SAFETY_CLASSES`,
    or by its name where it has no class), anything else on the device of a
    leak, smoke or gas sensor, a protected thing, or one that keeps food or
    water. A lock's own door sensor may be left out, the lock never. One the
    last checks pass did not name may be any of those, and is not left out."""
    out = {eid for eid, why in corrections.known_faulty(now).items()
           if not (why.startswith(corrections.TYPED_LEFT_OUT) and _heat_detector(eid))}
    protected = automation_writer.protected_patterns()
    for eid, check in corrections.asked_left_out(now):
        if eid not in _NAMES or _heat_detector(eid):
            continue
        _family, classes, _device = findings_area._device_family(eid)
        own, name = _device_class(eid), str(_NAMES[eid].get("name") or "")
        if (not check.startswith(corrections.SECURITY_PREFIX)
                and rule_record.quietable("check:" + check)
                and own not in episodes.SAFETY_CLASSES
                and not answers_mod.safety_words(f"{eid} {name}")
                and not corrections.never_covered(
                    eid, check, device_class=own, protected=protected,
                    device_classes=classes)
                and not corrections.food_floor(eid, device_class=own, name=name)):
            out.add(eid)
    return frozenset(out)


def _stop_watching(finding: dict, words: str = "") -> dict:
    """Write the rule. ``{"ok", "id", "name"}`` or ``{"error"}``.

    ``words`` is the owner's reason when it asked for this in so many words
    (`corrections.leaves_out`, #2484) rather than by the press: the rule
    keeps them as its text, so Knowledge and recall show what they said."""
    why = _cannot_stop_watching(finding)
    if why:
        return {"error": why}
    eid = str(finding.get("entity_id") or "")
    name = str((_NAMES.get(eid) or {}).get("name") or "") or eid
    report = str(finding.get("claim") or finding.get("text") or "")
    words = " ".join(str(words or "").split())[:corrections.MAX_REASON]
    try:
        row, _created = facts_store.add(
            words or f"Stop watching {name}: you asked brAIn not to check "
            "it or its device any more", subject=eid, source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + "*", confidence=0.95,
            about=report,
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001
        log.warning("could not stop watching %s: %s", log_safe(eid), exc)
        return {"error": "brAIn could not write that down"}
    if not row:
        return {"error": "brAIn could not write that down"}
    log.info("stopped watching %s at the owner's request: every house "
             "check skips it and its device", log_safe(eid))
    decision_trail.note(
        "exception", eid, ("you asked brAIn to leave it out" if words else
                           "you chose Stop watching")
        + ": no house check reports on it or its device", check="*",
        source=str(finding.get("source") or ""),
        text=str(finding.get("text") or ""))
    return {"ok": True, "id": row["id"], "name": name}


async def h_finding_stop_watching(request: web.Request) -> web.Response:
    person_only(request)
    finding = checks_area._finding_or_404(request)
    got = await asyncio.to_thread(_stop_watching, finding)
    if got.get("error"):
        raise web.HTTPConflict(text=got["error"])
    return web.json_response(got)


# ---------------------------------------------------------------------------
# "Stop raising this about <it>" — this check skips this thing, by the press
# ---------------------------------------------------------------------------
#
# Ignore's box on a house check's report about one thing (#1079). A Wrong
# writes this same rule (`_record_exception`), unless the words typed with
# it read as "not now" (`corrections.puts_off`): "don't remind me" became a
# hold that lifted when the report changed, and "stop reminding me" came
# back. The tick is the person saying which, so nothing is read off the
# words: the rule is `exception:<check>` on the row's subjects, permanent,
# with no reading range, and the Wrong that follows carries it
# (`_chosen_rules`) instead of snoozing. Offered where "Stop watching" is
# (`watch_off`): never on a safety, security or protected thing.


def _chosen_rules(finding: dict) -> list[str]:
    """The ids of the rules a press beside this Wrong wrote for this report
    ("Stop raising this about <it>", "Stop watching <it>"), or []: an
    exception under this check or `*`, on the row's own entity, carrying
    the report's finding key."""
    source = str(finding.get("source") or "")
    eid = str(finding.get("entity_id") or "")
    if not source.startswith("check:") or not eid:
        return []
    key = findings_store.normalize(finding.get("text") or "")
    try:
        rows = facts_store.exceptions(eid, source[len("check:"):])
    except Exception as exc:  # noqa: BLE001 — unread is "none chosen"
        log.debug("could not read the rules for %s: %s", log_safe(eid), exc)
        return []
    return [str(r["id"]) for r in rows
            if r.get("id") and str(r.get("finding_key") or "") == key]


def _stop_raising(finding: dict, note: str = "") -> dict:
    """Write the pair rule. ``{"ok", "ids", "name"}`` or ``{"error"}``."""
    if not str(finding.get("source") or "").startswith("check:"):
        return {"error": "only a house check's report can be stopped this way"}
    why = _cannot_stop_watching(finding)
    if why:
        return {"error": why}
    rule, subjects = findings_area._exception_rule(finding)
    if not rule or not subjects:
        return {"error": "this report is not about one thing"}
    eid = str(finding.get("entity_id") or "")
    name = str((_NAMES.get(eid) or {}).get("name") or "") or eid
    report = str(finding.get("claim") or finding.get("text") or "")
    text = facts_store.exception_text(report, note)
    per = max(1, int(getattr(facts_store, "MAX_SUBJECTS", 12)))
    ids: list[str] = []
    for start in range(0, len(subjects), per):
        chunk = subjects[start:start + per]
        try:
            row, _created = facts_store.add(
                text, subject=chunk[0], extra_subjects=chunk[1:],
                source="correction",
                predicate=facts_store.EXCEPTION_PREFIX + rule,
                run_id=str(finding.get("run_id") or ""), confidence=0.95,
                about=report,
                finding_key=findings_store.normalize(finding.get("text") or ""))
        except Exception as exc:  # noqa: BLE001
            log.warning("could not stop raising %s for %s: %s", rule,
                        log_safe(chunk[0]), exc)
            continue
        if row:
            ids.append(row["id"])
    if not ids:
        return {"error": "brAIn could not write that down"}
    decision_trail.note(
        "exception", eid, "you chose Stop raising this: this check does not "
        "report it again", check=rule,
        source=str(finding.get("source") or ""),
        text=str(finding.get("text") or ""))
    return {"ok": True, "ids": ids, "name": name}


async def h_finding_stop_raising(request: web.Request) -> web.Response:
    person_only(request)
    finding = checks_area._finding_or_404(request)
    body = await _json_body(request)
    note = str(body.get("note") or "").strip()[:findings_store.MAX_NOTE]
    got = await asyncio.to_thread(_stop_raising, finding, note)
    if got.get("error"):
        raise web.HTTPConflict(text=got["error"])
    return web.json_response({k: v for k, v in got.items() if k != "ids"})


# ---------------------------------------------------------------------------
# "<It> doesn't read the room's air" — the owner's mark on one thermometer
# ---------------------------------------------------------------------------
#
# Ignore's box on a report that judged a room's air or heat by one
# thermometer (#1082): a sensor inside a pump box, or on a manifold, reads
# what it sits in, and every room-air reader trusted it. The tick writes
# `exception:room_air` on the sensor (`checks._util.ROOM_AIR_RULE`). No
# check has that id, so it quiets nothing by itself; the heat model leaves
# the sensor out (`thermal.marked_not_air`, and `_thermal_payload` at once),
# and the climate checks, the frost warning and `base.unusual` read it
# (`House.room_air_verdict`). It is a fact, so `recall` and Knowledge show
# it, and it carries the report's key, so the Ignore's Undo takes it back.
# Offered on the reports whose rule reads a room's temperature, about a
# temperature sensor, and never on a safety or protected thing's device.
ROOM_AIR_SOURCES = ("check:climate.", "check:base.", "check:forecast.",
                    findings_store.RESIDENT_SOURCE)


def _cannot_mark_room_air(finding: dict, placed: bool = False) -> str:
    """Why this report cannot offer the room-air mark, or "" when it can.
    ``placed`` (where a Wrong's reason said the sensor sits, #1833) takes a
    humidity sensor too: the dehumidifier rows read its air
    (`chores._outside_air`)."""
    source = str(finding.get("source") or "")
    if not (source == findings_store.RESIDENT_SOURCE
            or source.startswith(ROOM_AIR_SOURCES[:-1])):
        return "only a report that judged a room's temperature can"
    eid = str(finding.get("entity_id") or "")
    own = str((_NAMES.get(eid) or {}).get("class") or "")
    if not eid.startswith("sensor.") or own not in (
            ("temperature", "humidity") if placed else ("temperature",)):
        return "only a thermometer can be marked this way"
    _family, classes, _device = findings_area._device_family(eid)
    if corrections.never_covered(
            eid, "", device_class=own,
            protected=automation_writer.protected_patterns(),
            device_classes=classes):
        return "brAIn always reads safety and protected devices"
    return ""


def _mark_not_room_air(finding: dict, *, placed: bool = False) -> dict:
    """Write the mark. ``{"ok", "id", "name"}`` or ``{"error"}``.

    ``placed`` is the second look's reading of a reason (#1476), written
    as `ROOM_AIR_SAID_RULE`: it leaves the sensor out of the heat model and
    the room-physics checks only, never the freeze check, the frost warning
    or `base.unusual` — a probe said to be "in a box" may be a pipe's or a
    freezer's, and only the owner's own tick takes it out of those."""
    why = _cannot_mark_room_air(finding, placed)
    if why:
        return {"error": why}
    eid = str(finding.get("entity_id") or "")
    name = str((_NAMES.get(eid) or {}).get("name") or "") or eid
    rule = (checks._util.ROOM_AIR_SAID_RULE if placed
            else checks._util.ROOM_AIR_RULE)
    try:
        row, _created = facts_store.add(
            f"{name} does not measure the air of the room it is in: brAIn "
            + ("leaves it out of room heat judgments, and still watches it "
               "for freezing" if placed else
               "leaves it out of room temperature and heat judgments"),
            subject=eid, source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + rule,
            confidence=0.95,
            about=str(finding.get("claim") or finding.get("text") or ""),
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001
        log.warning("could not mark %s as not room air: %s", log_safe(eid), exc)
        return {"error": "brAIn could not write that down"}
    if not row:
        return {"error": "brAIn could not write that down"}
    decision_trail.note(
        "exception", eid, "you said where it sits: the heat model and the "
        "room heat checks leave it out; the freeze check still reads it"
        if placed else "you said it does not measure the room's air: the "
        "heat model, the climate checks, the frost warning and the unusual-"
        "reading check leave it out", check=rule,
        source=str(finding.get("source") or ""),
        text=str(finding.get("text") or ""))
    return {"ok": True, "id": row["id"], "name": name}


def _record_device_state(finding: dict, kind: str, words: str,
                         entity_id: str = "") -> dict:
    """The owner's typed answer about the device a report was about (#1656,
    #1666): `exception:retired` or `exception:broken` on that entity, which
    every check reads (`House.owner_set_aside`) and every other reader
    through `corrections.known_faulty`. ``{"ok", "id", "name"}`` or
    ``{"error"}``. Written only by structure — the second look's
    `device_state` with the owner's own words found in what they wrote, the
    fixed "Sensor is broken" reason, Yes on the clean-up question — and
    never about a safety-class, protected or lock device (the floor every
    whole-thing rule has, `corrections.never_covered` over the device's
    classes). It carries the report's key, so the Wrong's Undo and "Let
    brAIn raise it again" take it back with the rest."""
    eid = str(entity_id or finding.get("entity_id") or "")
    if kind not in corrections.DEVICE_STATES or "." not in eid:
        return {"error": "nothing to set aside"}
    family, classes, _device = findings_area._device_family(eid)
    if corrections.never_covered(
            eid, "", device_class=_device_class(eid),
            protected=automation_writer.protected_patterns(),
            device_classes=classes):
        return {"error": "brAIn always watches safety, security and "
                         "protected devices"}
    name = str((_NAMES.get(eid) or {}).get("name") or "") or eid
    words = " ".join(str(words or "").split())
    try:
        row, _created = facts_store.add(
            textclip.clip(words, corrections.MAX_REASON) or (
                f"{name} is no longer in use" if kind == "retired"
                else f"{name} is broken"),
            subject=eid, source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + kind, confidence=0.95,
            about=str(finding.get("claim") or finding.get("text") or ""),
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001 — never the ending's failure
        log.debug("could not keep what %s is: %s", log_safe(eid), exc)
        return {"error": "brAIn could not write that down"}
    if not row:
        return {"error": "brAIn could not write that down"}
    decision_trail.note(
        "exception", eid,
        ("you said it is no longer in use" if kind == "retired"
         else "you said it is broken")
        + ": no check raises it or reads it as evidence, and the overnight "
        "check and brAIn's own looks leave it out", check=kind,
        source=str(finding.get("source") or ""),
        text=str(finding.get("text") or ""))
    return {"ok": True, "id": row["id"], "name": name}


def _record_reads_unit(finding: dict, unit: str, words: str,
                       entity_id: str = "") -> dict:
    """The owner's answer that a thermometer reports in ``unit`` whatever
    Home Assistant labels it (#2239): `reads_unit:<unit>` on the entity, a
    correction in the one facts store, which the frost, climate and
    unusual-reading checks and the Resident's readings read in place of the
    label (`House.read_state`, `_owner_unit`). Only on a temperature, and it
    carries the report's key so Undo takes it back with the rest.
    ``{"ok", "id", "name"}`` or ``{"error"}``."""
    eid = str(entity_id or finding.get("entity_id") or "")
    if unit not in corrections.READS_UNITS or "." not in eid:
        return {"error": "nothing to read in another unit"}
    if _device_class(eid) != "temperature":
        return {"error": "only a temperature is read in another unit"}
    name = str((_NAMES.get(eid) or {}).get("name") or "") or eid
    words = " ".join(str(words or "").split())
    try:
        row, _created = facts_store.add(
            textclip.clip(words, corrections.MAX_REASON)
            or f"{name} reports in {unit}",
            subject=eid, source="correction",
            predicate=corrections.UNIT_PREDICATE + unit, confidence=0.95,
            about=str(finding.get("claim") or finding.get("text") or ""),
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001 — never the ending's failure
        log.debug("could not keep the unit of %s: %s", log_safe(eid), exc)
        return {"error": "brAIn could not write that down"}
    if not row:
        return {"error": "brAIn could not write that down"}
    OWNER_UNITS[eid] = {"unit": unit, "text": str(row.get("text") or "")}
    return {"ok": True, "id": row["id"], "name": name}


# The unit each thermometer really reports in, where the owner said it is
# not Home Assistant's label (`corrections.unit_rows`, #2239): refreshed by
# every checks pass from its snapshot, and on the answer itself.
OWNER_UNITS: dict[str, dict] = {}


def _owner_baseline(eid: str, baseline, label: str):
    """``baseline`` with its unit read as the owner said the sensor reports
    (`checks._util.relabel_unit`), where they did (#2239)."""
    said = OWNER_UNITS.get(str(eid or ""))
    if not isinstance(baseline, dict) or not isinstance(said, dict):
        return baseline
    return {**baseline, "unit": checks._util.relabel_unit(
        str(baseline.get("unit") or ""), label, str(said.get("unit") or ""))}


def _owner_unit(eid: str, unit: str) -> str:
    """``unit`` (Home Assistant's label for ``eid``), or the temperature
    unit the owner said it really reports in."""
    said = OWNER_UNITS.get(str(eid or ""))
    if isinstance(said, dict) and numfmt.temperature_unit(unit or "°C") \
            and said.get("unit") in corrections.READS_UNITS:
        return str(said["unit"])
    return unit


async def h_finding_not_room_air(request: web.Request) -> web.Response:
    person_only(request)
    finding = checks_area._finding_or_404(request)
    got = await asyncio.to_thread(_mark_not_room_air, finding)
    if got.get("error"):
        raise web.HTTPConflict(text=got["error"])
    return web.json_response(got)


def routes(app: web.Application) -> None:
    app.router.add_post("/api/finding/{ts}/stop_watching",
                        h_finding_stop_watching)
    app.router.add_post("/api/finding/{ts}/stop_raising",
                        h_finding_stop_raising)
    app.router.add_post("/api/finding/{ts}/not_room_air",
                        h_finding_not_room_air)
