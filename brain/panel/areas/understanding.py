"""Understanding the house: the world model, occasions and the situation."""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time

from aiohttp import web

import actions
import appliances
import baselines
import checks
import closures
import corrections
import curiosity
import engine
import findings_store
import manual_ledger
import notes_store
import occasions
import resident
import rule_record
import schedule_store
import settings_store
import situation
import weekly
import world_model

import areas.checks as checks_area
import areas.diagnostics as diagnostics_area
import areas.learning as learning_area
import areas.offers as offers_area
import areas.resident_look as resident_look_area
import areas.weekly as weekly_area
from areas.options import _answer
from areas.common import (
    _DOOR_PAIRS, _NAMES, _beat, _claude, _findings_notify_target, _json_body,
    _local_now, _record_usage,
)

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Understanding the house — what each entity IS (`world_model`), what the
# house is doing NOW (`situation`) and what is COMING UP (`occasions`)
# ---------------------------------------------------------------------------
#
# Three readers with one shape: code builds what can be checked, and a
# cheap model fills in only what needs judgement, out of closed
# vocabularies that each module's `parse` validates before anything keeps
# it. Every scheduled turn answers to the three gates every scheduled
# Claude run answers to (`_resident_gate`); a press needs only a
# credential, `h_ideas_run`'s rule. All three claim the `resident` source:
# they are the attention loop's understanding of the house, and a probe
# rather than a conversation anybody had.

# The readings the last checks pass matched against its own registry —
# `_FACTS_CTX`'s rule: refreshed from the snapshot that pass fetched, never
# a registry read for this block's own sake. The bus's known set and its
# added safety classes read this.
WORLD_VIEW: dict = {"world": {}, "at": 0.0}
WORLD_STATE: dict = {"running": False, "starting": False, "last": None,
                     "held": "", "error": ""}
SITUATION_STATE: dict = {"running": False, "refreshed_at": 0.0,
                         "last_error": "", "published": False}
OCCASIONS_STATE: dict = {"running": False, "starting": False, "last": None,
                         "error": ""}
# The frame waits for the panel to settle, like every other loop here.
SITUATION_FIRST_DELAY_S = 90


def _note_world(snapshot: dict) -> None:
    world = snapshot.get("world") if isinstance(snapshot, dict) else None
    if isinstance(world, dict):
        WORLD_VIEW.update(world=world, at=time.time())


def _world_known_ids() -> frozenset:
    try:
        return world_model.important_ids(WORLD_VIEW["world"])
    except Exception:  # noqa: BLE001 — a reading is optional; the bus is not
        return frozenset()


def _world_safety_roles() -> dict:
    try:
        return world_model.added_safety(WORLD_VIEW["world"])
    except Exception:  # noqa: BLE001
        return {}


def _understanding_gate(settings: dict, pressed: bool) -> str:
    """Why no turn may be spent, or "". A press skips the budget and the
    automatic switch — asking by hand always runs — and still needs a
    credential, because there is nothing to run without one."""
    if pressed:
        return "" if engine.get_auth() else "there is no Claude credential"
    return resident_look_area._resident_gate(settings)


async def _registry_snapshot() -> dict:
    """States and the three registries, in the checks snapshot's shape.

    A registry that did not answer RAISES rather than reading as empty:
    with no registry every entity would be read with no area and no
    device, which is a reading of a different house.
    """
    import aiohttp

    import ha_data  # deferred so the module loads without aiohttp in tests
    async with aiohttp.ClientSession() as session:
        states = await ha_data._rest_get(session, "/states", timeout=60)
        areas, devices, ents = await ha_data._ws_commands(session, [
            {"type": "config/area_registry/list"},
            {"type": "config/device_registry/list"},
            {"type": "config/entity_registry/list"}])
    if not isinstance(states, list) or ents is None or areas is None:
        raise RuntimeError("Home Assistant did not answer for its states "
                           "and registries")
    return {"states": {s["entity_id"]: s for s in states
                       if isinstance(s, dict) and s.get("entity_id")},
            "entities": ents, "devices": devices or [], "areas": areas}


async def _world_model_pass(reason: str = "schedule", *, pressed: bool = False,
                            snap: dict | None = None,
                            now: float | None = None) -> dict:
    """Read what each changed entity IS. Returns what it did, for a test.

    Guarded synchronously before the first await (`start_auth_check`'s
    rule): two passes would pay twice for the same rows.
    """
    if WORLD_STATE["running"]:
        return {"skipped": "a reading is already running"}
    WORLD_STATE["running"] = True
    try:
        return await _world_model_read(reason, pressed, snap, now)
    except Exception as exc:  # noqa: BLE001 — a reading is optional; the
        # loop that asked for one is not.
        WORLD_STATE["error"] = str(exc)[:200]
        log.warning("the entity reading failed: %s", exc)
        return {"error": str(exc)[:200]}
    finally:
        WORLD_STATE["running"] = False
        WORLD_STATE["starting"] = False


async def _world_model_read(reason: str, pressed: bool, snap: dict | None,
                            now: float | None) -> dict:
    now = time.time() if now is None else float(now)
    store = await asyncio.to_thread(world_model.load)
    if snap is None:
        snap = await _registry_snapshot()
    cands = world_model.candidates(snap)
    pending = world_model.needs_reading(store, cands)
    if pressed and not pending:
        why = "every entity has a current reading"
        WORLD_STATE["held"] = why
        return {"held": why, "pending": 0}
    if not pressed:
        ok, why = world_model.due(store, now, len(pending))
        if not ok:
            WORLD_STATE["held"] = why
            return {"held": why, "pending": len(pending)}
    settings = await asyncio.to_thread(settings_store.load)
    excuse = _understanding_gate(settings, pressed)
    if excuse:
        WORLD_STATE["held"] = excuse
        return {"held": excuse, "pending": len(pending)}
    WORLD_STATE["held"] = ""

    world_model.prune(store, cands)
    batches, _rest = world_model.batches(store, cands)
    areas = world_model.area_names(snap)
    read = skipped = ran = 0
    error = ""
    for rows in batches:
        ran += 1
        try:
            result = await _claude(
                engine.run_claude, world_model.frame(rows, areas),
                world_model.SYSTEM, "", world_model.TIMEOUT_S, 2, "resident",
                job=world_model.JOB, schema=world_model.SCHEMA)
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc), "meta": {}}
        await asyncio.to_thread(_record_usage, result, "world-model")
        if not result.get("ok"):
            # A failed run is not a verdict about any row: nothing is
            # stored and the rest of the batches wait for the next pass,
            # because a cause that failed one call fails the next.
            error = str(result.get("error") or "the reading failed")[:200]
            break
        run_id = str((result.get("meta") or {}).get("session_id") or "")
        got = world_model.parse(_answer(result), rows, areas,
                                run_id=run_id, now=now)
        if not got:
            error = "the reply could not be read"
            break
        for desc in rows:
            if desc["entity_id"] not in got:
                got[desc["entity_id"]] = world_model.unanswered(
                    desc, run_id=run_id, now=now)
                skipped += 1
        store.setdefault("entities", {}).update(got)
        read += len(got) - skipped
        # Saved per batch, so a panel that dies mid-pass keeps what it paid
        # for — `healing`'s write-after-every-attempt rule.
        await asyncio.to_thread(world_model.save, store)
    remaining = len(world_model.needs_reading(store, cands))
    store["last_pass"] = {"at": int(now), "reason": reason, "batches": ran,
                          "read": read, "skipped": skipped,
                          "remaining": remaining, "error": error}
    store["failures"] = int(store.get("failures") or 0) + 1 if error else 0
    await asyncio.to_thread(world_model.save, store)
    WORLD_STATE["last"] = dict(store["last_pass"])
    WORLD_STATE["error"] = error
    WORLD_VIEW.update(world=world_model.view(store, cands), at=time.time())
    if error:
        log.warning("the entity reading stopped after %d batch(es): %s",
                    ran, error)
    else:
        log.info("read %d entit%s (%d said nothing about); %d still to read",
                 read, "y" if read == 1 else "ies", skipped, remaining)
    return dict(store["last_pass"])


def _start_world_model() -> bool:
    """Start a pressed reading. Flipped synchronously, `h_baselines_run`'s
    rule: `create_task` only schedules."""
    if WORLD_STATE["running"] or WORLD_STATE["starting"]:
        return False
    WORLD_STATE["starting"] = True
    try:
        asyncio.get_running_loop().create_task(
            _world_model_pass("manual", pressed=True))
    except RuntimeError:
        WORLD_STATE["starting"] = False
        raise
    return True


async def _understanding_tick(now: float) -> None:
    """The nightly readers, from the baseline loop's hourly tick. Each
    decides for itself whether it is due."""
    await _world_model_pass("schedule", now=now)
    await _occasions_pass("schedule", now=now)


def _house_date(now: float) -> str:
    """Today's date on the house's own clock, as `YYYY-MM-DD`."""
    return f"{_local_now(now):%Y-%m-%d}"


async def _occasions_pass(reason: str = "schedule", *, pressed: bool = False,
                          now: float | None = None) -> dict:
    """Read the next three days. Guarded like the entity reading."""
    if OCCASIONS_STATE["running"]:
        return {"skipped": "a read is already running"}
    OCCASIONS_STATE["running"] = True
    try:
        return await _occasions_read(reason, pressed, now)
    except Exception as exc:  # noqa: BLE001
        OCCASIONS_STATE["error"] = str(exc)[:200]
        log.warning("reading what is coming up failed: %s", exc)
        return {"error": str(exc)[:200]}
    finally:
        OCCASIONS_STATE["running"] = False
        OCCASIONS_STATE["starting"] = False


async def _occasions_fetch(calendars: list[str], now: float):
    """`(weather_id, unit, daily, hourly, calendar_response, errors, down)`.

    `down`: the only weather entity there is was unavailable or unknown,
    so its forecast was not asked for (`occasions.weather_down`): asking is
    a refusal that is not a fault of anything brAIn or the house can fix.
    """
    import aiohttp

    import ha_data
    errors: dict[str, str] = {}
    async with aiohttp.ClientSession() as session:
        states = await ha_data._rest_get(session, "/states", timeout=60)
        weather = occasions.pick_weather(states)
        weather_id = str((weather or {}).get("entity_id") or "")
        unit = str(((weather or {}).get("attributes") or {})
                   .get("temperature_unit") or "°C")
        if not weather_id:
            errors["weather"] = "this house has no weather entity"
        down = bool(weather_id) and occasions.weather_down(weather)
        cmds = occasions.commands("" if down else weather_id, calendars, now,
                                  occasions._features(weather or {}))
        answers = await ha_data._ws_calls(session, cmds) if cmds else []
    daily = hourly = None
    cal: dict = {}
    for cmd, answer in zip(cmds, answers):
        if not answer.get("ok"):
            what = ("calendar" if cmd["domain"] == "calendar"
                    else "weather")
            errors[what] = (f"Home Assistant would not answer "
                            f"{cmd['domain']}.{cmd['service']}: "
                            f"{answer.get('error') or 'refused'}")[:200]
            continue
        body = occasions._response(answer.get("result"))
        if cmd["domain"] == "weather":
            rows = occasions.metric_rows(
                (body.get(weather_id) or {}).get("forecast"),
                (weather or {}).get("attributes"))
            if cmd["service_data"]["type"] == "daily":
                daily = rows
            else:
                hourly = rows
        else:
            cal = body
    if weather_id and not down and daily is None and hourly is None \
            and "weather" not in errors:
        errors["weather"] = "the forecast came back empty"
    return weather_id, unit, daily, hourly, cal, errors, down


async def _occasions_read(reason: str, pressed: bool,
                          now: float | None) -> dict:
    now = time.time() if now is None else float(now)
    store = await asyncio.to_thread(occasions.load)
    full = pressed or occasions.due(store, now)
    if not full and not occasions.retry_due(store, now):
        return {"held": "read recently"}
    settings = await asyncio.to_thread(settings_store.load)
    tz, _name = baselines.house_timezone()
    if not full:
        return await _occasions_weather_retry(store, now, tz)
    calendars = list(settings.get("occasion_calendars") or [])
    today = _house_date(now)
    weather_id, unit, daily, hourly, cal, errors, down = await _occasions_fetch(
        calendars, now)
    days = occasions.forecast_days(daily, hourly, now=now, tz=tz, unit=unit)
    rows = occasions.notable_weather(days)

    events = occasions.calendar_events(cal, now=now, tz=tz) if calendars else []
    judged: list[dict] | None = None
    run_id = ""
    if events:
        excuse = _understanding_gate(settings, pressed)
        if excuse:
            errors["calendar"] = ("the calendar was read and not judged: "
                                  + excuse)
        else:
            try:
                result = await _claude(
                    engine.run_claude, occasions.prompt(events, today),
                    occasions.SYSTEM, "", occasions.TIMEOUT_S, 2, "resident",
                    job=occasions.JOB, schema=occasions.SCHEMA)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc), "meta": {}}
            await asyncio.to_thread(_record_usage, result, "occasions")
            if result.get("ok"):
                run_id = str((result.get("meta") or {}).get("session_id") or "")
                judged = occasions.parse(_answer(result), events, today=today)
            else:
                errors["calendar"] = ("the calendar could not be judged: "
                                      + str(result.get("error") or "")[:160])
    if judged is None:
        # Not judged this time is not "nothing on the calendar": what an
        # earlier read found stands until it ends.
        judged = [o for o in occasions.current(store, today)
                  if o.get("kind") != "weather"] if calendars else []
    found = (rows + judged)[:occasions.MAX_OCCASIONS]
    if daily is not None or hourly is not None:
        await asyncio.to_thread(occasions.forget_replaced, rows)
    filed = await asyncio.to_thread(occasions.file_facts, found, run_id=run_id)
    new_store = {"built_at": int(now), "reason": reason,
                 "occasions": found, "weather": weather_id,
                 "calendars": calendars, "events": len(events),
                 "filed": filed, "errors": errors,
                 # The next two nights hour by hour, for the frost check
                 # (`checks.thermal.frost_ahead`), which reads this store.
                 "hourly": occasions.forecast_hours(hourly, now=now, tz=tz,
                                                    unit=unit, daily=daily),
                 "unit": "°F" if "f" in str(unit or "").lower() else "°C"}
    if down:
        new_store.update(weather_down=occasions.WEATHER_DOWN,
                         weather_tried_at=int(now),
                         weather_down_since=occasions.down_since(
                             store, now, True))
    await asyncio.to_thread(occasions.save, new_store)
    OCCASIONS_STATE["last"] = {k: new_store[k] for k in
                               ("built_at", "reason", "weather", "events",
                                "filed", "errors")}
    OCCASIONS_STATE["error"] = "; ".join(errors.values())[:300]
    return {"occasions": found, "errors": errors, "filed": filed}


async def _occasions_weather_retry(store: dict, now: float, tz) -> dict:
    """Ask the weather again after a read that found it not answering.

    The forecast only: the calendar keeps its twelve-hour clock (`built_at`
    is left alone, so this never re-judges a calendar every hour while a
    weather integration is down), and its occasions and its error stand.
    """
    weather_id, unit, daily, hourly, _cal, errors, down = \
        await _occasions_fetch([], now)
    today = _house_date(now)
    rows = occasions.notable_weather(occasions.forecast_days(
        daily, hourly, now=now, tz=tz, unit=unit))
    kept = [o for o in occasions.current(store, today)
            if o.get("kind") != "weather"]
    found = (rows + kept)[:occasions.MAX_OCCASIONS]
    if daily is not None or hourly is not None:
        await asyncio.to_thread(occasions.forget_replaced, rows)
    filed = await asyncio.to_thread(occasions.file_facts, rows)
    old_errors = {k: v for k, v in (store.get("errors") or {}).items()
                  if k != "weather"}
    new_store = {**store, "occasions": found, "weather": weather_id,
                 "errors": {**old_errors, **errors},
                 "hourly": occasions.forecast_hours(hourly, now=now, tz=tz,
                                                    unit=unit, daily=daily),
                 "unit": "°F" if "f" in str(unit or "").lower() else "°C",
                 "weather_tried_at": int(now)}
    new_store.pop("weather_down", None)
    new_store.pop("weather_down_since", None)
    if down:
        new_store["weather_down"] = occasions.WEATHER_DOWN
        new_store["weather_down_since"] = occasions.down_since(store, now, True)
    await asyncio.to_thread(occasions.save, new_store)
    OCCASIONS_STATE["last"] = {k: new_store.get(k) for k in
                               ("built_at", "reason", "weather", "events",
                                "filed", "errors")}
    OCCASIONS_STATE["error"] = "; ".join(new_store["errors"].values())[:300]
    return {"occasions": found, "errors": new_store["errors"], "filed": filed}


def _start_occasions() -> bool:
    if OCCASIONS_STATE["running"] or OCCASIONS_STATE["starting"]:
        return False
    OCCASIONS_STATE["starting"] = True
    try:
        asyncio.get_running_loop().create_task(
            _occasions_pass("manual", pressed=True))
    except RuntimeError:
        OCCASIONS_STATE["starting"] = False
        raise
    return True


async def _fetch_states_once() -> list:
    import aiohttp

    import ha_data
    async with aiohttp.ClientSession() as session:
        states = await ha_data._rest_get(session, "/states", timeout=30)
    if not isinstance(states, list):
        raise RuntimeError("Home Assistant did not answer for its states")
    return states


async def _situation_refresh(now: float | None = None, *, states=None,
                             run_model: bool = True) -> dict:
    """Rebuild the frame, describe it if it moved, publish the reading.

    One `/states` read; everything else is a store brAIn already wrote.
    Returns the public reading.
    """
    if SITUATION_STATE["running"]:
        return situation.reading(situation.load(), now)
    SITUATION_STATE["running"] = True
    try:
        return await _situation_pass(now, states, run_model)
    finally:
        SITUATION_STATE["running"] = False


async def _situation_pass(now: float | None, states, run_model: bool) -> dict:
    now = time.time() if now is None else float(now)
    store = await asyncio.to_thread(situation.load)
    settings = await asyncio.to_thread(settings_store.load)
    tz, tz_name = baselines.house_timezone()
    try:
        if states is None:
            states = await _fetch_states_once()
        upcoming = occasions.lines(await asyncio.to_thread(occasions.load),
                                   _house_date(now))
        frame = situation.build_frame(
            states, now=now, tz=tz, tz_name=tz_name,
            areas=dict(_NAMES), names=dict(_NAMES),
            closures_store=await asyncio.to_thread(closures.load),
            appliances_store=await asyncio.to_thread(appliances.load),
            calendars=settings.get("occasion_calendars") or [],
            occasions=upcoming, world=WORLD_VIEW["world"],
            door_pairs=dict(_DOOR_PAIRS),
            set_aside=frozenset(await asyncio.to_thread(corrections.known_faulty, now)))
    except Exception as exc:  # noqa: BLE001 — a frame that could not be
        # built is a frame that says so; it reads `unknown`, never `away`.
        frame = situation.failed_frame(now, str(exc))
    store["frame"] = frame
    due, why = situation.due(store, frame, now)
    if due and run_model:
        if situation.runs_today(store, now, tz) >= situation.MAX_RUNS_PER_DAY:
            why = "the day's readings are spent"
        else:
            why = _understanding_gate(settings, False)
        if not why:
            local = _local_now(now)
            day = f"{local:%Y-%m-%d}"
            store["runs"] = situation.runs_today(store, now, tz) + 1
            store["day"] = day
            store["last_run_at"] = now
            try:
                result = await _claude(
                    engine.run_claude,
                    situation.prompt(frame, store.get("answer")),
                    situation.SYSTEM, "", situation.TIMEOUT_S, 2, "resident",
                    job=situation.JOB, schema=situation.SCHEMA)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc), "meta": {}}
            await asyncio.to_thread(_record_usage, result, "situation")
            if result.get("ok"):
                store["answer"] = situation.parse(
                    _answer(result), frame, store.get("answer"), now=now,
                    run_id=str((result.get("meta") or {}).get("session_id")
                               or ""))
                SITUATION_STATE["last_error"] = ""
            else:
                why = ("the last reading failed: "
                       + str(result.get("error") or "")[:120])
                SITUATION_STATE["last_error"] = why
    store["held"] = why
    await asyncio.to_thread(situation.save, store)
    read = situation.reading(store, now)
    SITUATION_STATE["refreshed_at"] = now
    SITUATION_STATE["published"] = await asyncio.to_thread(
        situation.publish, read)
    return read


async def _situation_loop() -> None:
    await asyncio.sleep(SITUATION_FIRST_DELAY_S)
    while True:
        _beat("situation")
        try:
            await _situation_refresh()
        except Exception as exc:  # noqa: BLE001 — never let this kill the loop
            SITUATION_STATE["last_error"] = str(exc)[:200]
            log.debug("situation loop: %s", exc)
        await asyncio.sleep(situation.REFRESH_S)


def _rule_records(batch: list[dict]) -> list[str]:
    """`rule_record.lines` for a first look's batch, off the scorecard.

    A rule the household marks wrong most of the time is read to the look
    beside the signals it filed, so its rows are set aside without fresh
    evidence. Never a mute and never a floor: `never_ignore` is handed in,
    and `parse_first_look` applies it after the reply as always. A
    scorecard that cannot be read tells the look nothing.
    """
    try:
        board = findings_store.scorecard()
    except Exception as exc:  # noqa: BLE001 — context, never a reason to fail
        log.debug("the scorecard could not be read for a look: %s", exc)
        return []
    return rule_record.lines(batch, board, floor=resident.never_ignore)


def _situation_line(now: float) -> str:
    """The compact line every first look carries — read off the store, so a
    look never waits on a frame being built."""
    try:
        return situation.prompt_line(situation.reading(situation.load(), now))
    except Exception:  # noqa: BLE001 — context is optional; the look is not
        return ""


def _understanding_diagnostics() -> dict:
    """Counts and verdicts, never the readings or the frame themselves."""
    out: dict = {}
    try:
        store = world_model.load()
        out["world"] = {**world_model.summary(store),
                        "running": WORLD_STATE["running"],
                        "held": WORLD_STATE["held"],
                        "error": WORLD_STATE["error"],
                        "in_use": len(WORLD_VIEW["world"]),
                        "important": len(_world_known_ids()),
                        "added_safety": len(_world_safety_roles())}
    except Exception as exc:  # noqa: BLE001
        out["world"] = {"error": str(exc)[:200]}
    try:
        read = situation.reading(situation.load())
        out["situation"] = {
            "house_mode": read["house_mode"], "source": read["source"],
            "reason": read["reason"], "frame_at": read["frame_at"],
            "generated_at": read["generated_at"],
            "sentence_stale": read["sentence_stale"],
            "published": SITUATION_STATE["published"],
            "last_error": SITUATION_STATE["last_error"]}
    except Exception as exc:  # noqa: BLE001
        out["situation"] = {"error": str(exc)[:200]}
    try:
        store = occasions.load()
        out["occasions"] = {
            "built_at": store.get("built_at"),
            "count": len(store.get("occasions") or []),
            "calendars": len(store.get("calendars") or []),
            "weather": bool(store.get("weather")),
            "errors": store.get("errors") or {}}
    except Exception as exc:  # noqa: BLE001
        out["occasions"] = {"error": str(exc)[:200]}
    return out


async def h_world(request: web.Request) -> web.Response:
    """The entity readings: the summary, and one entity's on request."""
    store = await asyncio.to_thread(world_model.load)
    payload: dict = {**world_model.summary(store),
                     "running": WORLD_STATE["running"] or WORLD_STATE["starting"],
                     "held": WORLD_STATE["held"]}
    eid = (request.query.get("entity_id") or "").strip()
    if eid:
        if not ha_data_is_entity_id(eid):
            raise web.HTTPBadRequest(text="not an entity id")
        payload["entity"] = (store.get("entities") or {}).get(eid)
    return web.json_response(payload)


def ha_data_is_entity_id(value: str) -> bool:
    import ha_data  # noqa: PLC0415
    return ha_data.is_entity_id(value)


async def h_world_run(request: web.Request) -> web.Response:
    """Read the entities that changed, now. Skips the budget."""
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")
    if not _start_world_model():
        raise web.HTTPConflict(text="already reading the house")
    return web.json_response({"started": True})


async def h_situation(request: web.Request) -> web.Response:
    """What the house is doing now, and the frame that says so."""
    store = await asyncio.to_thread(situation.load)
    read = situation.reading(store)
    # The sentence may name an entity by its id ("media_player.frame_43
    # playing in the Kitchen"); the line is read by a person, so the panel
    # gets the names the last checks pass knew for every id in it.
    said = str(read.get("sentence") or "")
    names = {eid: str((_NAMES.get(eid) or {}).get("name") or "")
             for eid in set(re.findall(r"\b[a-z_]+\.[a-z0-9_]+\b", said))
             if isinstance(_NAMES.get(eid), dict) and (_NAMES.get(eid) or {}).get("name")}
    return web.json_response({**read, "names": names,
                              "frame": store.get("frame") or {}})


async def h_occasions(request: web.Request) -> web.Response:
    """What is coming up, which calendars brAIn may read, and which exist."""
    store = await asyncio.to_thread(occasions.load)
    settings = await asyncio.to_thread(settings_store.load)
    now = time.time()
    available = sorted(eid for eid in _NAMES if eid.startswith("calendar."))
    return web.json_response({
        "occasions": occasions.current(store, _house_date(now)),
        "lines": occasions.lines(store, _house_date(now)),
        "built_at": store.get("built_at"),
        "errors": store.get("errors") or {},
        "calendars": list(settings.get("occasion_calendars") or []),
        "available": [{"entity_id": eid,
                       "name": (_NAMES.get(eid) or {}).get("name") or eid}
                      for eid in available],
        "running": OCCASIONS_STATE["running"] or OCCASIONS_STATE["starting"]})


async def h_occasions_run(request: web.Request) -> web.Response:
    """Read the next three days now. Skips the budget."""
    if not _start_occasions():
        raise web.HTTPConflict(text="already reading what is coming up")
    return web.json_response({"started": True})


async def h_baselines(request: web.Request) -> web.Response:
    """What brAIn thinks is normal, as numbers rather than as a verdict."""
    store = await asyncio.to_thread(baselines.load)
    entity_id = (request.query.get("entity_id") or "").strip()
    payload = {
        "built_at": store.get("built_at", 0),
        "tz": store.get("tz", ""),
        "days": store.get("days", baselines.HISTORY_DAYS),
        "measured": len(store.get("entities") or {}),
        "asked": store.get("asked", 0),
        "cut": store.get("cut_count", 0),
        "cut_sample": list(store.get("cut") or []),
        "stale": baselines.is_stale(store) if store.get("built_at") else True,
        "running": _baselines_busy(),
        "last": checks_area.BASELINE_STATE["last"],
    }
    if entity_id:
        if not actions.is_entity_id(entity_id):
            return web.json_response({"error": "not an entity id", **payload},
                                     status=400)
        payload["entity_id"] = entity_id
        payload["baseline"] = (store.get("entities") or {}).get(entity_id)
        # `what_is_normal` sends the reading it has just read, so the tool
        # and `base.unusual` compare with the same hour of the week.
        try:
            value = float(request.query.get("value") or "nan")
        except ValueError:
            value = math.nan
        if math.isfinite(value) and payload["baseline"]:
            tz, _name = await asyncio.to_thread(baselines.house_timezone)
            payload["now"] = baselines.deviation(
                checks._util.in_unit_of(
                    value, request.query.get("unit") or "",
                    str(payload["baseline"].get("unit") or "")),
                payload["baseline"],
                baselines.hour_of_week(time.time(), tz))
    return web.json_response(payload)


CURIOSITY_STATE: dict = {"starting": False}


async def h_curiosity(request: web.Request) -> web.Response:
    """What brAIn is curious about, and what it has worked out."""
    payload = await asyncio.to_thread(learning_area._curiosity_diagnostics)
    payload["running"] = bool(CURIOSITY_STATE["starting"])
    return web.json_response(payload)


async def h_curiosity_ask(request: web.Request) -> web.Response:
    """Ask the next question now, rather than waiting for a checks pass.

    **It spends a Claude run**, which is why it is a press and not a
    poll, and why it answers with what it started rather than with what
    it found: a run is minutes of model time, longer than ingress will
    hold a request open — `h_baselines_run`'s clock, and BRight's
    `_claude_job` failure before it. The outcome is read back from
    `GET /api/curiosity`.

    It deliberately ignores the day-and-week budget and nothing else. The
    budget exists to stop an *unattended* schedule spending money nobody
    asked it to; somebody pressing this has asked, which is the whole
    difference, and the same reason `budget_state` lets a typed question
    run while automatic insights are paused. What it does not ignore is
    the settling: a subject already asked about stays asked about, or the
    button would be a way to buy the same answer twice.
    """
    if CURIOSITY_STATE["starting"]:
        return web.json_response(
            {"running": True, "error": "brAIn is already working one out"},
            status=409)
    now = time.time()
    try:
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
        ledger = await asyncio.to_thread(manual_ledger.load)
        found = await asyncio.to_thread(
            manual_ledger.candidates, ledger, tz, now)
        store = await asyncio.to_thread(curiosity.load)
        ranked = await asyncio.to_thread(
            curiosity.worth_asking, found, store, now, tz)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)[:200]}, status=500)
    # The budget is skipped and the settling is not, so what is askable
    # here is "eligible, whether or not there is room today" — which is
    # `why` or `hold`, never `skip`.
    askable = [r for r in ranked if r.get("why") or r.get("hold")]
    if not askable:
        return web.json_response(
            {"asked": 0, "error": "there is nothing brAIn cannot already "
                                  "account for"}, status=409)
    candidate = dict(askable[0])
    candidate.pop("hold", None)
    candidate["why"] = candidate.get("why") or curiosity.describe(candidate)
    # Flipped synchronously, for `start_auth_check`'s reason: a task that
    # has not been scheduled yet has set no flag, so two presses in one
    # tick would both pass a guard reading their own task's state.
    CURIOSITY_STATE["starting"] = True
    await asyncio.to_thread(curiosity.mark_asked, candidate, now)

    async def run_it() -> None:
        try:
            await offers_area._run_curiosity(candidate, ledger, tz, now)
        except Exception as exc:  # noqa: BLE001
            log.warning("a curiosity run failed: %s", exc)
            await asyncio.to_thread(curiosity.record_answer,
                                    candidate["subject"], None, "",
                                    str(exc)[:200], now)
        finally:
            CURIOSITY_STATE["starting"] = False
            await asyncio.to_thread(diagnostics_area.publish_diagnostics)

    asyncio.create_task(run_it())
    return web.json_response({"asked": 1, "running": True,
                              "subject": candidate["subject"],
                              "why": candidate["why"]})


async def h_baselines_run(request: web.Request) -> web.Response:
    """Start a measurement pass. Does NOT wait for it.

    A pass reads a month of hourly statistics for every numeric sensor in
    the house, plus ten days of five-minute statistics for the power ones
    — minutes of recorder work, which is longer than ingress will hold a
    request open. Awaiting it here handed the browser the *absence* of a
    reply while the pass ran on and wrote its stores anyway, which is
    BRight's `_claude_job` failure with a different clock. The outcome is
    read back from `GET /api/baselines`, which has carried `running` and
    `last` since the loop existed.

    It had no caller at all until this — no button, no CLI, nothing in
    the integration — which is the "a button that exists only in prose is
    a button nobody can press" rule, and it is the whole reason a fix to
    a nightly measurement took a day to be visible and could not be
    checked at all: the doors-and-windows fix shipped, the store went on
    reading `0 of 18` because the nightly pass had not come round yet,
    and there was nothing anywhere to ask it to measure now.
    """
    if _baselines_busy():
        return web.json_response(
            {"running": True, "error": "a baseline pass is already running",
             "last": checks_area.BASELINE_STATE["last"]}, status=409)
    # `starting` rather than `running`, and flipped synchronously, for
    # `start_auth_check`'s reason: `create_task` only schedules, so
    # nothing inside the coroutine has run when the next request arrives
    # — two presses in one tick would both pass a guard reading the flag
    # their own task has not set yet. It is a second flag because
    # `build_baselines` owns `running` and is also called by the nightly
    # loop, and one function setting another's guard is how the two
    # callers stop agreeing about what is in flight.
    checks_area.BASELINE_STATE["starting"] = True

    async def run_it() -> None:
        try:
            await checks_area.build_baselines("manual")
        finally:
            checks_area.BASELINE_STATE["starting"] = False
            diagnostics_area.publish_diagnostics()

    asyncio.create_task(run_it())
    return web.json_response({"running": True, "started": True,
                              "last": checks_area.BASELINE_STATE["last"]}, status=202)


def _baselines_busy() -> bool:
    """Whether a measurement pass is in flight, however it was started."""
    return bool(checks_area.BASELINE_STATE["running"] or checks_area.BASELINE_STATE.get("starting"))


async def h_weekly(request: web.Request) -> web.Response:
    """The week's own numbers, and the last report that went out.

    A weekly report delivered once to a phone and then gone is a report
    nobody can re-read, quote or check — so what was sent stays here,
    beside the numbers it was written from.
    """
    now = time.time()
    on, want_day = weekly_area._weekly_enabled()
    service, _sev = _findings_notify_target()
    state = await weekly_area._weekly_state(now, weekly_area.WEEKLY_STATE["last_sent"])
    return web.json_response({
        "enabled": on,
        "day": weekly.DAYS[want_day],
        "notify_service": service,
        "last_sent": int(weekly_area.WEEKLY_STATE["last_sent"]),
        "last_error": weekly_area.WEEKLY_STATE["last_error"],
        "last_text": weekly_area.WEEKLY_STATE["last_text"],
        "worth_reporting": weekly.worth_reporting(state),
        "energy": state.get("energy") or {},
        "findings": state.get("findings") or {},
        "learned": state.get("learned") or {},
        "one_thing": state.get("one_thing"),
    })


async def h_notes(request: web.Request) -> web.Response:
    """brAIn's notes, newest first, and how many are new."""
    return web.json_response(await asyncio.to_thread(notes_store.listing))


async def h_notes_add(request: web.Request) -> web.Response:
    """POST {title, body}: keep a note in Insights › Notes. The one writer
    a conversation has (`brain note`, which every agent's CLAUDE.md lists),
    through the same store the weekly report writes, so a note an agent
    leaves sits in the running list with every earlier one. Always a plain
    note: only the weekly run leaves a weekly one. No push: the Notes
    count says it is there."""
    body = await _json_body(request)
    title, text = body.get("title"), body.get("body")
    if not isinstance(title, str) or not isinstance(text, str) \
            or not title.strip() or not text.strip():
        raise web.HTTPBadRequest(text="send {title, body} as text")
    note = await asyncio.to_thread(notes_store.add, title, text, kind="note")
    if note is None:
        raise web.HTTPInternalServerError(text="the note could not be kept")
    return web.json_response({"ok": True, "note": note})


async def h_notes_seen(request: web.Request) -> web.Response:
    """The Notes pane was opened: what is there is no longer new."""
    await asyncio.to_thread(notes_store.mark_seen)
    return web.json_response(await asyncio.to_thread(notes_store.listing))


async def h_weekly_run(request: web.Request) -> web.Response:
    """Send this week's report now.

    A report that goes out moves the week rather than adding to it — two
    reports about overlapping weeks is how the numbers in them stop
    meaning anything — while one that found nothing leaves the schedule
    alone.
    """
    service, _sev = _findings_notify_target()
    if not service:
        return web.json_response(
            {"error": "no notification service is configured"}, status=409)
    if weekly_area.WEEKLY_STATE["running"]:
        return web.json_response(
            {"error": "the weekly report is already being written"},
            status=409)
    now = time.time()
    # Stamped before the run so the schedule cannot start a second pass,
    # and put back when nothing was sent: asking by hand on a Saturday
    # and finding the week empty must not silently cancel the Sunday
    # report that would have had another day's material.
    before = weekly_area.WEEKLY_STATE["last_sent"]
    weekly_area.WEEKLY_STATE["last_sent"] = now
    weekly_area.WEEKLY_STATE["running"] = True
    body = ""
    try:
        body = await weekly_area._send_weekly(now, before, pressed=True)
    finally:
        weekly_area.WEEKLY_STATE["running"] = False
        weekly_area.WEEKLY_STATE["last_sent"] = now if body else before
        schedule_store.set(weekly_area.WEEKLY_SENT_KEY, weekly_area.WEEKLY_STATE["last_sent"])
    return web.json_response({
        "sent": bool(body), "text": body,
        "error": weekly_area.WEEKLY_STATE["last_error"],
    })


def routes(app: web.Application) -> None:
    app.router.add_get("/api/baselines", h_baselines)
    app.router.add_get("/api/world", h_world)
    app.router.add_post("/api/world/run", h_world_run)
    app.router.add_get("/api/situation", h_situation)
    app.router.add_get("/api/occasions", h_occasions)
    app.router.add_post("/api/occasions/run", h_occasions_run)
    app.router.add_post("/api/baselines/run", h_baselines_run)
    app.router.add_get("/api/curiosity", h_curiosity)
    app.router.add_post("/api/curiosity/ask", h_curiosity_ask)
    app.router.add_get("/api/weekly", h_weekly)
    app.router.add_post("/api/weekly/run", h_weekly_run)
    app.router.add_get("/api/notes", h_notes)
    app.router.add_post("/api/notes", h_notes_add)
    app.router.add_post("/api/notes/seen", h_notes_seen)
