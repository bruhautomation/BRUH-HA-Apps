"""What the house measures: baselines, closures, thermal, appliances, habits."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import actions
import appliances
import automation_writer
import baselines
import checks
import closures
import corrections
import episodes
import facts_store
import house
import last_message
import override_ledger
import rhythm
import routines
import settings_store
import thermal

import areas.briefs as briefs_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.notify as notify_area
from areas.common import _FACTS_CTX, _device_class, _local_now
from areas.jobs import CHECKS_STATE

log = logging.getLogger("brain")


async def h_appliances(request: web.Request) -> web.Response:
    """What each machine's own history says about it.

    The measurement is universal — every power sensor with an
    appliance's shape gets a profile — while the chore is narrow, so
    this is where somebody checks whether their washing machine was
    measured at all before wondering why no chore ever arrives.
    """
    store = await asyncio.to_thread(appliances.load)
    rows = []
    for eid, shape in sorted((store.get("entities") or {}).items()):
        rows.append({"entity_id": eid, **shape,
                     "chore_kind": shape.get("kind") or checks.chores.kind_of(
                         shape.get("name") or "")})
    return web.json_response({
        "built_at": store.get("built_at", 0),
        "asked": store.get("asked", 0),
        "days": store.get("days", appliances.HISTORY_DAYS),
        "appliances": rows,
    })


def _brief_block() -> dict:
    """What the morning brief is, in the aggregate's own shape.

    The two scheduled messages are the server's rather than `house.py`'s
    because they are about what brAIn *said*, not about what it has
    measured — but they belong in the same payload, because "there is
    nothing to say yet" and "there was something and it went out at 07:12"
    are the same screen's question.
    """
    on, fallback = briefs_area._brief_enabled()
    local = _local_now(time.time())
    return {
        "enabled": on,
        # When brAIn last looked and how that ended, and the last text with
        # when it was written: a quiet morning moves only the first two.
        **last_message.report(notify_area.BRIEF_STATE),
        "reasons": list(notify_area.BRIEF_STATE["last_reasons"]),
        "fallback_hour": fallback,
        # Whether the hour above is a measurement or the fallback. A brief
        # arriving at a typed-in hour and one arriving when this house is
        # actually up look identical from outside.
        "wake_measured": rhythm.wake_minute(
            rhythm.profile(), local) is not None,
    }


async def h_house(request: web.Request) -> web.Response:
    """Every measurement's own answer about how far along it is.

    One route rather than seven, because the question a person is asking
    is about the house and not about any one store: a fresh install is
    silent everywhere at once, and seven separate fetches would tell them
    so seven times without ever adding up to "this is what brAIn is still
    waiting for".
    """
    import aiohttp  # noqa: PLC0415 — the module has no other need of it

    now = time.time()
    async with aiohttp.ClientSession() as session:
        week = await house.energy_week(session, now)
    payload = await asyncio.to_thread(house.snapshot, now, week,
                                      _brief_block())
    return web.json_response(payload)


def _baselines_rows(store: dict) -> list[dict]:
    rows = []
    for eid, entry in sorted((store.get("entities") or {}).items()):
        if not isinstance(entry, dict):
            continue
        rows.append({
            "entity_id": eid,
            # Nothing stores a friendly name against a baseline, and the
            # object id is what the store holds — saying so is better than
            # a name invented here that disagrees with Home Assistant's.
            "name": entry.get("name") or eid.split(".", 1)[-1].replace("_", " "),
            "unit": entry.get("unit") or "",
            "flat": bool(entry.get("flat")),
            "buckets_n": len(entry.get("buckets") or {}),
            "trend": entry.get("trend"),
        })
    return rows


def _closure_rows(store: dict) -> list[dict]:
    rows = []
    for eid, entry in sorted((store.get("entities") or {}).items()):
        if not isinstance(entry, dict):
            continue
        rows.append({
            "entity_id": eid,
            "name": entry.get("name") or eid.split(".", 1)[-1].replace("_", " "),
            "overall": entry.get("overall"),
            # The share only. The hours behind it are what made the bucket
            # count, and that number is already the store's `have`.
            "buckets": {h: (b or {}).get("open")
                        for h, b in (entry.get("buckets") or {}).items()},
        })
    return rows


def _placed_not_air() -> set[str]:
    """The sensors whose place the owner described in a Wrong's words
    (`ROOM_AIR_SAID_RULE`, read by the correction's second look). Unread
    is none: the checks read the same rule live."""
    try:
        return {eid for eid, rules in facts_store.exception_map().items()
                if checks._util.ROOM_AIR_SAID_RULE in rules}
    except Exception as exc:  # noqa: BLE001 — unread settles nothing
        log.debug("could not read where sensors sit: %s", exc)
        return set()


def _broken_thermometers(rooms: dict) -> set[str]:
    """The modelled thermometers the owner has said are broken since the
    nightly pass (#1202): their answer about that sensor alone
    (`corrections.sensor_said_broken`), under the room-air mark's floors
    (`_cannot_mark_room_air`)."""
    try:
        said = corrections.sensor_said_broken()
    except Exception:  # noqa: BLE001 — unread settles nothing
        return set()
    if not said:
        return set()
    protected = automation_writer.protected_patterns()
    out: set[str] = set()
    for eid in rooms:
        if not corrections.says_sensor_broken(said.get(eid) or ""):
            continue
        _family, classes, _device = findings_area._device_family(eid)
        if corrections.never_covered(
                eid, "", device_class=_device_class(eid),
                protected=protected, device_classes=classes):
            continue
        out.add(eid)
    return out


def _said_unconditioned_areas(entity_areas: dict,
                              part: str = "heating") -> set[str]:
    """The area ids the household said nothing heats, off the facts store
    as the checks pass reads it (`checks.thermal.unconditioned_from`), with
    a named sensor read as its room. Empty when the store cannot be read.
    ``part`` "placed" is the rooms the correction's second look read as
    unheated from a Wrong's own words (`UNHEATED_RULE`)."""
    from checks import thermal as thermal_check  # noqa: PLC0415

    try:
        now = time.time()
        said = thermal_check.unconditioned_from(
            r for r in facts_store.export_rows()
            if not facts_store._expired(r, now))  # noqa: SLF001
    except Exception:  # noqa: BLE001 — unread says nothing about a room
        return set()
    # What was said of the heating, never of the insulation alone (#1336).
    said = said.get(part) or {}
    areas = {str(a) for a in said.get("areas") or () if a}
    areas |= {str(entity_areas.get(e) or "") for e in said.get("entities") or ()}
    # A room with a thermostat of its own is heated whatever was said about
    # its walls ("uninsulated" is said of heated rooms too).
    heated = {str(a) for e, a in entity_areas.items()
              if str(e).startswith("climate.")}
    return {a for a in areas if a and a not in heated}


def _thermal_payload(store: dict) -> dict:
    """The rooms, with the one derived number a person can act on.

    `hours_to_warm` is measured between this room's own extremes on the
    coldest night the month held — its coolest reading to its warmest,
    against `coldest` — because those are three numbers the store already
    holds. A target typed in here would be a threshold invented by the
    panel, which is the thing every floor in `thermal.py` exists to avoid.
    """
    outdoor = store.get("coldest")
    rooms = []
    # Each room's area id and aliases, off the registry the last checks
    # pass read: `room_physics` takes "the area name or id", and a room
    # matched only by its display name answered "no measured room by that
    # name" about an id somebody had typed.
    entity_areas = _FACTS_CTX.get("entity_areas") or {}
    area_aliases = _FACTS_CTX.get("area_aliases") or {}
    # A sensor the owner marked as not reading the room's air since the
    # nightly pass is shown as the pass will file it, not as a room (#1082).
    marked = thermal.marked_not_air()
    # And one whose place the owner described (in a box, a cabinet; the
    # correction's second look, `ROOM_AIR_SAID_RULE`): the room-heat checks
    # leave it out (`checks.thermal._room_air`), and a look reading this
    # must not find the box "losing heat" either (#2485).
    placed = _placed_not_air() - marked
    # And one the owner called broken since (#1202): not measured, never
    # a room with numbers that look fine.
    broken = _broken_thermometers(store.get("rooms") or {})
    # And a room the household said nothing heats (#1317): its numbers are
    # the outside reaching it, so the row says so, and nothing reading this
    # takes its loss rate as a fault of a heated room.
    unheated = _said_unconditioned_areas(entity_areas)
    # And what the second look read in a Wrong's own words (#1476), which
    # the heat-loss check reads as well (`unconditioned_space`).
    unheated |= _said_unconditioned_areas(entity_areas, "placed")
    from checks import thermal as thermal_check  # noqa: PLC0415

    def _where(eid: str) -> dict:
        area_id = str(entity_areas.get(eid) or "")
        return {"area_id": area_id,
                "area_aliases": [str(a) for a in area_aliases.get(area_id) or []]}

    for eid, entry in sorted((store.get("rooms") or {}).items()):
        if (not isinstance(entry, dict) or eid in marked or eid in broken
                or eid in placed):
            continue
        ends = (entry.get("coolest"), entry.get("warmest"))
        warm = None
        if isinstance(outdoor, (int, float)) and all(
                isinstance(v, (int, float)) for v in ends):
            warm = thermal.hours_to_warm(entry, ends[0], outdoor, ends[1])
        rooms.append({
            "id": eid,
            "name": entry.get("name") or eid.split(".", 1)[-1].replace("_", " "),
            "area": entry.get("area") or "",
            "k": entry.get("k"),
            "tau_h": entry.get("tau_h"),
            "gain": entry.get("gain"),
            "warmest": entry.get("warmest"),
            "coolest": entry.get("coolest"),
            "hours_to_warm": None if warm is None else round(warm, 1),
            "measured": True,
            **_where(eid),
        })
        if rooms[-1]["area_id"] in unheated:
            rooms[-1]["conditioned"] = False
            rooms[-1]["why_unconditioned"] = (
                "you said nothing heats this room, so it follows the outside "
                "temperature: how fast it loses heat is not a fault, and it "
                "is not compared with the heated rooms")
        elif thermal_check.unconditioned_area_name(rooms[-1]["area"]):
            # A garage, a shed, a porch by the area's own name: the
            # heat-loss check leaves it out on the same words
            # (`UNCONDITIONED_AREA_WORDS`), so the tool says so too.
            rooms[-1]["conditioned"] = False
            rooms[-1]["why_unconditioned"] = (
                f"the {rooms[-1]['area']} is a space nothing heats or cools, "
                "so it follows the outside temperature: how fast it loses "
                "heat is not a fault, and it is not compared with the "
                "heated rooms")
    # The rooms the nightly pass considered and could not measure, each with
    # its reason, as rows of their own: the `room_physics` tool answers from
    # this list, and "no measured room by that name" about a room with a
    # thermometer in it is an answer that cannot be acted on, where "only
    # three nights of readings" can.
    measured_ids = {r["id"] for r in rooms}
    unmeasured = dict(store.get("unmeasured") or {})
    for eid in marked:
        entry = (store.get("rooms") or {}).get(eid)
        if isinstance(entry, dict):
            unmeasured[eid] = {"name": entry.get("name"),
                               "area": entry.get("area"),
                               "reason": "you said it does not measure the "
                                         "room's air"}
    for eid in placed - broken:
        entry = (store.get("rooms") or {}).get(eid)
        if isinstance(entry, dict):
            unmeasured[eid] = {"name": entry.get("name"),
                               "area": entry.get("area"),
                               "reason": "you said where it sits, so it does "
                                         "not measure the room's air"}
    for eid in broken:
        entry = (store.get("rooms") or {}).get(eid)
        if isinstance(entry, dict) and eid not in marked:
            unmeasured[eid] = {"name": entry.get("name"),
                               "area": entry.get("area"),
                               "reason": "you said this sensor is broken, so "
                                         "the room is not measured from it"}
    for eid, left in sorted(unmeasured.items()):
        if not isinstance(left, dict) or eid in measured_ids:
            continue
        rooms.append({
            "id": eid,
            "name": left.get("name") or eid.split(".", 1)[-1].replace("_", " "),
            "area": left.get("area") or "",
            "k": None, "tau_h": None, "gain": None,
            "warmest": None, "coolest": None, "hours_to_warm": None,
            "measured": False,
            "why_not_measured": str(left.get("reason") or "")[:300],
            **_where(eid),
        })
    # The reference every `k` above was measured against, why it was the
    # one, and what else could have been — so the tab can say it and the
    # person who knows better can change it (`thermal_outdoor`). The
    # choice is read live: it takes effect at the next nightly pass, and
    # the tab has to be able to say a choice is waiting for one.
    try:
        chosen = settings_store.load().get("thermal_outdoor")
    except Exception:  # noqa: BLE001 — a setting nobody could read is unset
        chosen = None
    return {"outdoor": store.get("outdoor") or "",
            "unit": store.get("unit") or "",
            "outdoor_source": store.get("outdoor_source") or "",
            "outdoor_why": store.get("outdoor_why") or "",
            # A forecast model's value rather than a thermometer here
            # (`thermal.MODEL_PLATFORMS`): `room_physics` says so (#1476).
            "outdoor_modelled": bool(store.get("outdoor_modelled")),
            "outdoor_candidates": list(store.get("outdoor_candidates") or []),
            "outdoor_choice": chosen,
            "rooms": rooms}


async def _appliance_detail(now: float) -> dict:
    """Every profiled machine, and what each one is doing right now.

    The shapes are the nightly store's; what a machine is doing *now* is a
    live question, so this is the one drill-down that fetches — the same
    split and the same cheap fetch the checks pass makes, over the same
    window, so the tab and the chore cannot disagree about which machine
    is running.
    """
    import aiohttp  # noqa: PLC0415
    import datetime  # noqa: PLC0415

    store = await asyncio.to_thread(appliances.load)
    shapes = store.get("entities") or {}
    live: dict = {}
    error = ""
    ids = sorted(shapes)
    if ids:
        start = datetime.datetime.fromtimestamp(
            now - checks.snapshot.APPLIANCE_HOURS * 3600,
            tz=datetime.timezone.utc)
        try:
            async with aiohttp.ClientSession() as session:
                live = await appliances.fetch(session, ids, start)
            if live is None:
                # The recorder refused: what each machine is doing now is
                # unknown, which is not "idle".
                live, error = {}, ("the recorder did not answer for the "
                                   + "appliance sensors")
        except Exception as exc:  # noqa: BLE001 — the shapes still answer
            live, error = {}, str(exc)[:200]
    rows = []
    for eid, shape in sorted(shapes.items()):
        rows.append({"entity_id": eid, **shape,
                     "chore_kind": (shape.get("kind")
                                    or checks.chores.kind_of(shape.get("name") or "")),
                     "now": appliances.state_at(shape, live.get(eid) or [], now)
                     if live else {}})
    return {"built_at": store.get("built_at", 0),
            "asked": store.get("asked", 0),
            "days": store.get("days", appliances.HISTORY_DAYS),
            "hours": checks.snapshot.APPLIANCE_HOURS,
            "live_error": error,
            "appliances": rows}


def _habits_payload(now: float) -> dict:
    """What this house does by hand, and what it keeps undoing.

    One payload because they are one question from a person's side, and
    the patterns ride beside the raw overrides because a count with no
    shape is what `auto.overridden` shipped as and could not act on.
    """
    tz, _name = baselines.house_timezone()
    ledger = routines.load()
    rows = override_ledger.load()
    patterns = []
    for key, group in sorted(override_ledger.by_automation(rows).items()):
        shape = override_ledger.pattern(group, tz, now)
        if shape:
            patterns.append({"automation": key,
                             "name": group[-1].get("by_name") or key,
                             **shape})
    return {
        "routines": {
            "presses": len(ledger.get("rows") or []),
            "rows": [{**r, "said": episodes.state_said(
                r["entity_id"], _device_class(r["entity_id"]), r["state"])}
                     for r in routines.mine(ledger, tz, now)],
            "automated": len(ledger.get("automated") or {}),
        },
        "overrides": {
            "events": override_ledger.times(rows),
            "automations": len(override_ledger.by_automation(rows)),
            "recent": [actions.as_one(undo) for undo in
                       reversed(actions.occasions(rows)[-50:])],
        },
        "patterns": patterns,
    }


async def h_house_store(request: web.Request) -> web.Response:
    """One measurement in full — the rows behind the aggregate's number.

    Split from the aggregate rather than folded into it because these are
    the expensive halves: every closure's whole week, every baseline in
    the house, a live recorder fetch. The aggregate is polled; this is
    opened.
    """
    name = request.match_info["name"]
    if name not in house.STORES:
        raise web.HTTPNotFound(text=f"no measurement called {name[:40]}")
    now = time.time()
    if name == "rhythm":
        return web.json_response(await asyncio.to_thread(rhythm.profile))
    if name == "baselines":
        store = await asyncio.to_thread(baselines.load)
        return web.json_response(_baselines_rows(store))
    if name == "thermal":
        store = await asyncio.to_thread(thermal.load)
        return web.json_response(_thermal_payload(store))
    if name == "closures":
        store = await asyncio.to_thread(closures.load)
        return web.json_response(_closure_rows(store))
    if name == "appliances":
        return web.json_response(await _appliance_detail(now))
    if name == "habits":
        return web.json_response(await asyncio.to_thread(_habits_payload, now))
    import aiohttp  # noqa: PLC0415

    async with aiohttp.ClientSession() as session:
        return web.json_response(await house.energy_week(session, now))


async def h_checks(request: web.Request) -> web.Response:
    return web.json_response({
        # `shadow` per row rather than a separate list: `brain check list`
        # prints one catalog, and a check that files somewhere the tab
        # does not render has to say so on its own line or somebody goes
        # looking for rows that are not there.
        "catalog": [{"id": c["id"], "title": c["title"],
                     "group": checks.title_for(c["id"]),
                     "shadow": checks.is_shadow(c["id"])}
                    for c in checks.CHECKS],
        "last": CHECKS_STATE["last"],
        "running": CHECKS_STATE["running"],
        "interval_hours": checks_area.eff_checks_interval_hours(),
    })


async def h_checks_run(request: web.Request) -> web.Response:
    summary = await checks_area.run_checks("manual")
    status = 409 if summary.get("error") == "a checks pass is already running" else 200
    return web.json_response(summary, status=status)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/checks", h_checks)
    app.router.add_post("/api/checks/run", h_checks_run)
    app.router.add_get("/api/appliances", h_appliances)
    # The fixed prefix before the {name} pattern, which would otherwise
    # answer the aggregate with a 404 for a store called "".
    app.router.add_get("/api/knowledge/house", h_house)
    app.router.add_get("/api/knowledge/house/{name}", h_house_store)
