"""Home Assistant's own maintainer: tidy, upgrades, the overnight check, the house book."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

from aiohttp import web
from checks._util import House

import automation_writer
import checks
import conversations
import corrections
import decision_trail
import engine
import facts_store
import findings_store
import house_book
import journal
import left_out
import night_jobs
import numfmt
import on_time
import personality
import run_queue
import schedule_store
import security
import settings_store
import sre
import textclip
import tidy
import today as today_mod
import triage
import typed_fix
import upgrades
import weekly_study

import areas.card_mirror as card_mirror_area
import areas.case_feed as case_feed_area
import areas.changes as changes_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.house_pages as house_pages_area
import areas.knowledge as knowledge_area
import areas.offers as offers_area
import areas.resident_look as resident_look_area
import areas.signals_in as signals_in_area
import areas.status as status_area
import areas.understanding as understanding_area
from areas.options import _answer, eff_chat_model, log_safe
from areas.common import (
    _NAMES, _beat, _claude, _device_class, _exc_text, _json_body, _local_now,
    person_only,
)
from areas.jobs import _integration_versions

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Home Assistant's own maintainer — tidy, the upgrade advisor, the overnight
# health check, the house book and the access review
# ---------------------------------------------------------------------------
# Every one of these is a run brAIn spends on Home Assistant ITSELF rather
# than on what the house is doing, and they share one shape, so they share
# one in-flight state. A press STARTS a run and never awaits it — each is
# minutes of work and ingress will not hold a request that long
# (`h_baselines_run`'s clock) — the flag is flipped synchronously
# (`start_auth_check`'s rule: `create_task` only schedules, so two presses in
# one tick would both pass a guard their own task had not set yet), and the
# page reads the outcome back off its GET. A pressed run answers to the
# credential only; a scheduled one to the three gates every scheduled run
# answers to (`_resident_gate`), and a gate that holds says so in
# diagnostics, because "it did not run" and "it ran and found nothing" are
# different silences.

MAINT_JOBS = ("tidy", "upgrades", "sre", "book", "pages", "access", "memory_cleanup")
MAINT_STATE: dict = {
    name: {"running": False, "started_at": 0.0, "finished_at": 0.0,
           "last_error": "", "last_note": "", "held": "", "subject": ""}
    for name in MAINT_JOBS}
# Held so the loop cannot collect a task nobody awaits.
_MAINT_TASKS: set = set()
MAINT_POLL_S = 600
MAINT_FIRST_DELAY_S = 900
# The overnight pass runs in the first poll after this local hour, once a
# night; the weekly ones once every seven days.
SRE_HOUR = 3
SRE_STAMP_KEY = "sre_last"
ACCESS_STAMP_KEY = "access_last"
ACCESS_TEXT_KEY = "access_review"
# When the scheduled review was last STARTED. The stamp above is written
# only by a review that landed, so without this one a review failing for
# a reason that does not clear (a CLI too old for the schema, an account
# that will not answer) was re-run on every poll — a paid run every ten
# minutes for ever. A guard that refuses has to change the next attempt.
ACCESS_TRIED_KEY = "access_tried"
ACCESS_RETRY_S = 6 * 3600
MAINT_WEEK_S = 7 * 86400
# The last checks pass's view of who can reach the house, kept so the
# weekly review needs no snapshot of its own — `_note_registry`'s
# arrangement, one hook over.
ACCESS_DIGEST: dict = {"digest": None, "at": 0.0}
# When each update was last ASKED about on a timer, keyed on
# `upgrades.key_for` (an entity and a version), so a verdict that keeps
# failing is asked about every six hours rather than every poll.
UPGRADE_TRIED: dict = {}
UPGRADE_RETRY_S = 6 * 3600


def _note_access(snapshot: dict, now: float) -> None:
    """Called by `run_checks` with the snapshot it already fetched."""
    try:
        ACCESS_DIGEST["digest"] = checks.security.review_digest(snapshot, now)
        ACCESS_DIGEST["at"] = now
    except Exception as exc:  # noqa: BLE001 — a digest must not fail a pass
        log.debug("could not keep the access digest: %s", exc)


def _maint_start(name: str, factory) -> bool:
    """Start one maintainer run unless one is in flight. True if started."""
    state = MAINT_STATE[name]
    if state["running"]:
        return False
    state["running"] = True
    state["started_at"] = time.time()
    state["last_error"] = ""

    async def run() -> None:
        try:
            await factory()
        except Exception as exc:  # noqa: BLE001 — a run's failure is a sentence
            state["last_error"] = str(exc)[:300] or type(exc).__name__
            log.warning("%s run failed: %s", name, state["last_error"])
            # A run raises RuntimeError with a sentence of its own.
            await asyncio.to_thread(
                on_time.failed, name, state["last_error"]
                if isinstance(exc, RuntimeError) else on_time.BROKE, time.time())
        finally:
            state["running"] = False
            state["finished_at"] = time.time()

    task = asyncio.create_task(run())
    _MAINT_TASKS.add(task)
    task.add_done_callback(_MAINT_TASKS.discard)
    return True


def _maint_pressed_refusal() -> str:
    """Why a PRESS may not spend a run right now, or ''. The budget is not
    asked: asking by hand always runs."""
    return "" if engine.get_auth() else (
        "brAIn has no Claude sign-in yet — sign in under ⚙ first.")


def _run_id(result: dict) -> str:
    return str((result.get("meta") or {}).get("session_id") or "")[:64]


def _maint_status(name: str) -> dict:
    s = MAINT_STATE[name]
    return {"running": s["running"], "last_error": s["last_error"],
            "last_note": s["last_note"], "held": s["held"],
            "finished_at": int(s["finished_at"]), "subject": s["subject"]}


# -- tidy: names, rooms and aliases -------------------------------------------

async def _run_tidy(entity: str = "") -> None:
    """Names and rooms for the whole house, or for the device ``entity`` is
    on (a new device's card)."""
    snap = await checks.snapshot.collect_rooms(time.time())
    device = str((House(snap).device_of(entity) or {}).get("id")
                 or "") if entity else ""
    if entity and not device:
        raise RuntimeError("that device is no longer in Home Assistant")
    dig = tidy.digest(snap, device)
    if not dig["entities"] and not dig["devices"]:
        await asyncio.to_thread(tidy.save_proposal, {"rows": []})
        MAINT_STATE["tidy"]["last_note"] = ("Nothing here needs a new name, a "
                                            "room or an alias.")
        return
    result = await _claude(
        engine.run_claude, tidy.frame(dig), tidy.SYSTEM, "", tidy.TIMEOUT_S,
        4, "maintenance", job="tidy", schema=tidy.SCHEMA)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "no reply"))
    answer = _answer(result)
    if answer is None:
        raise RuntimeError("the reply could not be read")
    parsed = tidy.parse(answer, dig, snap, automation_writer.protected_patterns())
    parsed["areas"] = dig.get("areas") or []
    parsed["device"] = device
    await asyncio.to_thread(tidy.save_proposal, parsed, run_id=_run_id(result))
    MAINT_STATE["tidy"]["last_note"] = (
        f"{len(parsed['rows'])} suggestion(s) to review"
        + (f", {len(parsed['refused'])} refused" if parsed["refused"] else ""))


def _tidy_payload() -> dict:
    data = tidy.load()
    return {**_maint_status("tidy"), "proposal": data["proposal"],
            "batches": tidy.undoable(data["batches"], time.time()),
            "undo_days": tidy.UNDO_DAYS, "unreadable": data["unreadable"]}


async def h_tidy(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_tidy_payload))


async def h_tidy_run(request: web.Request) -> web.Response:
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    entity = ""
    if "ts" in request.match_info:
        row = await asyncio.to_thread(
            findings_store.get, int(request.match_info["ts"]))
        entity = str((row or {}).get("entity_id") or "")
        if not entity:
            raise web.HTTPNotFound(text="That card is no longer on the list.")
    started = _maint_start("tidy", lambda: _run_tidy(entity))
    return web.json_response({**await asyncio.to_thread(_tidy_payload),
                              "started": started})


async def h_tidy_apply(request: web.Request) -> web.Response:
    import aiohttp  # noqa: PLC0415 — deferred, as every Core call here is
    body = await _json_body(request)
    ids = [str(i) for i in (body.get("ids") or []) if isinstance(i, str)][:tidy.MAX_ROWS]
    async with aiohttp.ClientSession() as session:
        result = await tidy.apply(session, ids)
    if not result["applied"]:
        raise web.HTTPConflict(text=result["error"] or (
            "Home Assistant took none of it: "
            + "; ".join(f"{s['subject']}: {s['why']}" for s in result["skipped"])))
    log.info("tidy: applied %d change(s), %d skipped", len(result["applied"]),
             len(result["skipped"]))
    # The card of a new device that has its name and room now goes with them.
    signals_in_area._watch_task("reg.new_device", signals_in_area._run_watched("reg.new_device"))
    return web.json_response({**await asyncio.to_thread(_tidy_payload),
                              "result": result})


async def h_tidy_revise(request: web.Request) -> web.Response:
    """A proposed row changed to what the person typed instead."""
    row_id = request.match_info["row"]
    if not re.fullmatch(r"r\d{1,4}", row_id):
        raise web.HTTPNotFound(text="no such row")
    body = await _json_body(request)
    value = str(body.get("value") or "")[:tidy.MAX_NAME + 20]
    snap = await checks.snapshot.collect_rooms(time.time())
    proposal = (await asyncio.to_thread(tidy.load))["proposal"] or {}
    dig = tidy.digest(snap, str(proposal.get("device") or ""))
    result = await asyncio.to_thread(
        tidy.revise, row_id, value, dig, snap,
        automation_writer.protected_patterns())
    if not result["ok"]:
        raise web.HTTPConflict(text=result["error"])
    return web.json_response({**await asyncio.to_thread(_tidy_payload),
                              "row": result["row"]})


async def h_tidy_discard(request: web.Request) -> web.Response:
    await asyncio.to_thread(tidy.discard)
    return web.json_response(await asyncio.to_thread(_tidy_payload))


async def h_tidy_undo(request: web.Request) -> web.Response:
    import aiohttp  # noqa: PLC0415
    batch_id = request.match_info["batch"]
    if not re.fullmatch(r"b\d{1,20}", batch_id):
        raise web.HTTPNotFound(text="no such batch")
    async with aiohttp.ClientSession() as session:
        result = await tidy.undo(session, batch_id)
    if result["error"]:
        raise web.HTTPConflict(text=result["error"])
    return web.json_response({**await asyncio.to_thread(_tidy_payload),
                              "result": result})


# -- the upgrade advisor ------------------------------------------------------

async def _pending_updates() -> list[dict] | None:
    """What is waiting, read live — or None when Core would not answer,
    which the page says rather than reading as "you are up to date"."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415
    try:
        async with aiohttp.ClientSession() as session:
            raw = await ha_data._rest_get(session, "/states", timeout=30)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the update entities: %s", exc)
        return None
    return upgrades.pending(raw if isinstance(raw, list) else [])


def _advise_run(prompt: str, system: str, schema: dict, *,
                pressed: bool = False) -> dict:
    """The upgrade advisor's one Claude call: Home Assistant's READING
    tools and nothing else (`engine.ADVISOR_TOOLS`, the rest of the
    analyst's reads denied by name), so release notes that tried to steer
    the run could make it read, never act — and nothing here could install
    the update if it were asked to.

    It reads the device before it answers (#663): a firmware question's
    facts — a Z-Wave node's configuration parameters, the firmware it runs
    — live on the device, and the tool-less run it replaced could only
    guess them. What its tools RETURNED (and what it asked them, so an
    echo is not a read) comes back off the run's own transcript
    (`conversations.tool_reads`), because that, not the run's own word,
    is what `upgrades.judge` checks a quote against.

    A person's Check again runs on the chat's model — the same thinking
    the person gets when they ask in the chat; a timer's run takes the
    job's planned tier. Neither is charged to the Resident's ledger: the
    timer asks once per new version (`UPGRADE_TRIED`), behind the same
    gates as every scheduled run.
    """
    model = (eff_chat_model() or "opus") if pressed else ""
    result = engine.run_analyst(
        prompt, system, model, upgrades.TIMEOUT_S, upgrades.MAX_TURNS,
        "maintenance", job="upgrade_advice", schema=schema, pressed=pressed,
        allow=engine.ADVISOR_TOOLS)
    session_id = str((result.get("meta") or {}).get("session_id") or "")
    reads = (conversations.tool_reads(engine.CLAUDE_HOME, session_id)
             if session_id else None)
    if reads is not None:
        result["tool_read"] = reads.get("results") or ""
        result["tool_asked"] = reads.get("asked") or ""
        result["tools"] = list(reads.get("tools") or [])
    return result


async def _run_advice(update: dict, pressed: bool = False) -> None:
    import aiohttp  # noqa: PLC0415

    async def run(prompt: str, system: str, schema: dict) -> dict:
        return await _claude(
            _advise_run, prompt, system, schema, pressed=pressed,
            priority=run_queue.PRESS if pressed else run_queue.SCHEDULED)

    async with aiohttp.ClientSession() as session:
        verdict = await upgrades.advise(session, update, run)
    await asyncio.to_thread(upgrades.remember, verdict)
    MAINT_STATE["upgrades"]["last_note"] = (
        f"{update['title']}: {upgrades.VERDICT_WORDS[verdict['verdict']]}")


async def h_upgrades(request: web.Request) -> web.Response:
    updates = await _pending_updates()
    payload = _maint_status("upgrades")
    if updates is None:
        return web.json_response({**payload, "updates": [], "readable": False})
    status_area.UPGRADES_SEEN.update(updates=list(updates), at=time.time())
    rows = await asyncio.to_thread(upgrades.listing, updates)
    hidden = await asyncio.to_thread(today_mod.hidden)
    for row in rows:
        row["today_key"] = today_mod.update_key(row)
        row["today_hidden"] = row["today_key"] in hidden
    return web.json_response({**payload, "updates": rows, "readable": True})


async def h_upgrades_advise(request: web.Request) -> web.Response:
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    body = await _json_body(request)
    entity_id = str(body.get("entity_id") or "")
    updates = await _pending_updates()
    if updates is None:
        raise web.HTTPConflict(text="Home Assistant did not answer for its "
                                    "update entities, so there is nothing to check.")
    update = next((u for u in updates if u["entity_id"] == entity_id), None)
    if update is None:
        raise web.HTTPNotFound(text="that update is not waiting any more")
    started = _maint_start("upgrades", lambda: _run_advice(update, pressed=True))
    if started:
        MAINT_STATE["upgrades"]["subject"] = entity_id
    return web.json_response({**_maint_status("upgrades"), "started": started})


async def h_upgrades_state(request: web.Request) -> web.Response:
    """Where one update's install has got to, read live, for Update all: a
    call Home Assistant never answered is only installed once it says so."""
    import ha_data  # noqa: PLC0415
    entity_id = str(request.query.get("entity_id") or "")
    if not entity_id.startswith("update."):
        raise web.HTTPBadRequest(text="that is not an update")
    try:
        row = await ha_data.entity_state(entity_id)
    except Exception as exc:  # noqa: BLE001 — Core away is "cannot say", not a fault
        log.debug("could not read %s: %s", log_safe(entity_id), exc)
        row = None
    return web.json_response(upgrades.install_state(row))


async def h_upgrades_install(request: web.Request) -> web.Response:
    """Install one update, on a person's press.

    Every update card offers Update now (#2119: the owner wants no update
    on Needs you without one), whatever brAIn's verdict: a checked "safe
    tonight" leads with it, a Wait or a Can't tell shows the verdict and
    its reason beside it, and the person decides. The press is the
    approval, the way Apply is on a plan, so what makes it safe is kept:
    the version the person saw (`latest`, required) must still be the one
    waiting, the call goes through `typed_fix.execute`, so the protected
    list and the tripwire are asked at the moment of acting and the action
    ledger gets the row every other press writes, and a backup is asked
    for where the update offers one (`UpdateEntityFeature.BACKUP`).

    Update all on the routine updates' card (#3223) is one press that asks
    this route once per update, from the page the person has open, so every
    one of them passes the same checks.

    Nothing a timer starts reaches this: it is a POST route and only those
    presses call it, so an unattended run — whatever a verdict says, YOLO or
    not — never installs an update.
    """
    body = await _json_body(request)
    entity_id = str(body.get("entity_id") or "")
    latest = str(body.get("latest") or "")
    updates = await _pending_updates()
    if updates is None:
        raise web.HTTPConflict(text="Home Assistant did not answer for its "
                                    "update entities, so nothing was installed.")
    update = next((u for u in updates if u["entity_id"] == entity_id), None)
    if update is None:
        raise web.HTTPNotFound(text="that update is not waiting any more")
    if not latest or update.get("latest") != latest:
        raise web.HTTPConflict(text=f"the update waiting now is "
                                    f"{update.get('latest') or 'an unknown version'}"
                                    f", not the {latest or 'one'} on the card — "
                                    "nothing was installed")
    hooks = changes_area._typed_hooks()
    # A call Home Assistant never answered (the timeout, or the socket gone
    # while Core restarts for its own update) is not a refusal: the install
    # may still be running. Told apart by the hook's exception type, and
    # only noted here; typed_fix still fails, rolls back and writes no row.
    unanswered: list[str] = []
    call = hooks.call

    async def noted_call(domain: str, service: str, payload: dict):
        import ha_data  # noqa: PLC0415 — deferred, as `_typed_hooks` does
        try:
            return await call(domain, service, payload)
        except ha_data.NoAnswer:
            unanswered.append(entity_id)
            raise

    hooks.call = noted_call
    data: dict = {}
    try:
        state = await hooks.state(entity_id)
        features = int(((state or {}).get("attributes") or {})
                       .get("supported_features") or 0)
    except Exception:  # noqa: BLE001 — no state read is no backup flag
        features = 0
    if features & 8:   # UpdateEntityFeature.BACKUP
        data["backup"] = True
    op = {"op": "call_service", "domain": "update", "service": "install",
          "entities": [entity_id], "data": data}
    protected = automation_writer.protected_patterns()
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    done = await typed_fix.execute([op], hooks, protected=protected,
                                   honeytokens=tokens, channel="panel",
                                   intervention=f"update-{entity_id}")
    if not done["ok"]:
        # Home Assistant's own reason, in its words, where it gave one: an
        # update that needs something done in Home Assistant first (a
        # warning accepted) says so, and the press stays the person's.
        name = update.get("title") or "this update"
        if unanswered:
            # `unanswered` tells Update all to go and look (`h_upgrades_state`)
            # rather than read a kind of answer out of the words.
            raise web.HTTPConflict(content_type="application/json", text=json.dumps({
                "unanswered": True,
                "error": f"{personality.assistant_name()} has not heard back from "
                         f"Home Assistant about {name} yet. The install may still "
                         "be running; this card updates when Home Assistant does."}))
        raise web.HTTPConflict(
            text=f"Home Assistant did not install {name}: {done['why']}"
            if done.get("why") else done["error"] or "it did not install")
    log.info("update install pressed: %s %s", log_safe(entity_id),
             log_safe(update.get("latest") or ""))
    payload = await asyncio.to_thread(case_feed_area._today_payload)
    payload["open"] = await asyncio.to_thread(status_area._queue_count)
    payload["installing"] = entity_id
    return web.json_response(payload)


# How long the press waits to hear the restart refused. Home Assistant refuses
# within a moment (an upgrade of its database is running, say); a restart that
# goes ahead never answers, and this page is served through Home Assistant, so
# the answer has to leave before it stops.
RESTART_REFUSAL_S = 3
HA_RESTART: dict = {"task": None}
_HA_RESTART_LOCK = asyncio.Lock()


async def h_restart_home_assistant(request: web.Request) -> web.Response:
    """POST: restart Home Assistant, on the press of the restart card.

    A person's press and nothing else (`person_only`): brAIn never
    restarts Home Assistant by itself, so no run and no timer may ask for it
    here. Only while brAIn's update is waiting for one, so a second press
    from a page left open does not restart it again. The configuration is
    checked first, as the Repairs entry does (`repairs.
    RestartRequiredRepairFlow`): Home Assistant would refuse on an error and
    say so only in its log."""
    import ha_data  # noqa: PLC0415

    person_only(request, "Home Assistant is restarted from brAIn's page, by a person.")
    async with _HA_RESTART_LOCK:
        if not (await asyncio.to_thread(_integration_versions))["restart_pending"]:
            raise web.HTTPConflict(
                text="Home Assistant already runs the update, so it was not restarted.")
        task = HA_RESTART["task"]
        if task is None or task.done():
            try:
                wrong = await ha_data.config_error()
            except Exception as exc:  # noqa: BLE001 — not known is not fine
                log.warning("restart: Home Assistant did not check its configuration: %s", exc)
                raise web.HTTPServiceUnavailable(
                    text="Home Assistant did not answer when asked to check its "
                         "configuration, so it was not restarted. Try again in a "
                         "moment.") from None
            if wrong:
                raise web.HTTPConflict(
                    text="Home Assistant was not restarted, because its configuration "
                         f"has an error: {textclip.clip(wrong, 500)}")
            log.info("restarting Home Assistant, pressed on the restart card")
            task = HA_RESTART["task"] = asyncio.ensure_future(
                ha_data.call_core_service_answered(
                    "homeassistant", "restart", timeout=300))
            task.add_done_callback(_restart_answered)
            await asyncio.wait({task}, timeout=RESTART_REFUSAL_S)
        refused = task.exception() if task.done() and not task.cancelled() else None
        if refused is not None and not isinstance(refused, ha_data.NoAnswer):
            why = (textclip.clip(str(refused), 500)
                   if isinstance(refused, ha_data.ServiceRefused)
                   else "it did not take the request. Try again in a moment.")
            raise web.HTTPConflict(text=f"Home Assistant did not restart: {why}")
        return web.json_response({"restarting": True})


def _restart_answered(task: asyncio.Task) -> None:
    """A restart that goes ahead takes the connection with it; anything Home
    Assistant did answer goes to the log, whoever is still listening."""
    import ha_data  # noqa: PLC0415

    exc = None if task.cancelled() else task.exception()
    if exc is not None and not isinstance(exc, ha_data.NoAnswer):
        log.warning("Home Assistant did not restart: %s", exc)


# -- the overnight health check (SRE) -----------------------------------------

# The checks whose answer about a device the overnight pass honours: the
# offline checks and the mesh-link checks. A device somebody set aside
# there is not reported again in the log's words or the mesh's (#1263).
SRE_SET_ASIDE_CHECKS = ("dev.unavailable", "dev.zwave_dead", "dev.zha_unseen",
                        "net.connectivity", "net.silent", "net.wifi_hung",
                        "net.zwave_silent", "net.zigbee_silent",
                        "net.zigbee_weak", "net.zwave_link")


def _sre_set_aside(now: float, states: dict | None = None) -> set[str]:
    """The entities the owner set aside on an offline or link check: a rule
    they wrote by answering Wrong (an exception for that check or for the
    whole entity), a row of it they snoozed or held, or one they ignored —
    and every device they said, on any card, is finished with
    (`corrections.known_faulty`: not in use, got rid of, broken; #1264)."""
    out: set[str] = set()
    checks_ = set(SRE_SET_ASIDE_CHECKS) | {"*"}
    try:
        protected = automation_writer.protected_patterns()

        def floored(eid: str) -> bool:
            # Whole-device answers: never a safety device or its battery.
            _family, classes, _dev = findings_area._device_family(eid)
            st = (states or {}).get(eid) or {}
            klass = str((st.get("attributes") or {}).get("device_class")
                        or "")
            return corrections.never_covered(
                eid, "", device_class=klass, device_classes=classes,
                protected=protected)

        for eid, rules in facts_store.exception_map(now).items():
            if set(rules) & (checks_ - {"*"}):
                out.add(eid)
            elif "*" in rules and not floored(eid):
                out.add(eid)
        for eid in corrections.known_faulty(now):
            if eid not in out and not floored(eid):
                out.add(eid)
    except Exception as exc:  # noqa: BLE001 — could not tell holds nothing
        log.debug("sre: exceptions unread: %s", exc)
    sources = {f"check:{c}" for c in SRE_SET_ASIDE_CHECKS}
    try:
        for row in findings_store.list_all():
            if (row.get("source") in sources and row.get("entity_id")
                    and float(row.get("snoozed_until") or 0) > now):
                out.add(str(row["entity_id"]))
                # The connectivity card names every device it lists.
                out |= set(findings_store.clean_items(row.get("items")))
        settled = findings_store.settled_listing()
        for entry in settled:
            if (entry.get("kind") == "ignored"
                    and entry.get("source") in sources
                    and entry.get("entity_id")):
                out.add(str(entry["entity_id"]))
        # The overnight check's own cards answered ("expected, they are
        # unplugged") hold while the thing is still down.
        out |= sre.answered_down(
            [r for r in findings_store.list_all()
             if r.get("source") == sre.SOURCE],
            [e for e in settled if e.get("kind") == "ignored"],
            states, now)
    except Exception as exc:  # noqa: BLE001
        log.debug("sre: findings unread: %s", exc)
    return out


async def _left_out_outages(now: float) -> set[str]:
    """The devices somebody left out of a card whose outage still stands, by
    the house as the checks read it (`left_out.standing`). Read only when one
    is left out; could not tell holds nothing."""
    try:
        if not await asyncio.to_thread(left_out.rows):
            return set()
        snap = await checks.snapshot.collect(now)
        return await asyncio.to_thread(
            lambda: left_out.outage_devices(House(snap), now))
    except Exception as exc:  # noqa: BLE001
        log.warning("sre: could not read which outages were left out: %s", exc)
        return set()


async def _run_sre(reason: str = "schedule") -> None:
    import aiohttp  # noqa: PLC0415
    now = time.time()
    async with aiohttp.ClientSession() as session:
        collected = await sre.collect(session)
    state = await asyncio.to_thread(sre.load)
    # The automation errors the owner explained on an earlier card (#578).
    try:
        settled = await asyncio.to_thread(findings_store.settled_listing)
    except Exception as exc:  # noqa: BLE001 — unread explains nothing
        log.debug("sre: settled answers unread: %s", exc)
        settled = []
    dig = sre.digest(collected, now,
                     set_aside=await asyncio.to_thread(
                         _sre_set_aside, now, collected.get("states")),
                     explained_keys=sre.explained(state, settled, now),
                     outages=await _left_out_outages(now))
    offers_area.SRE_LIMIT_AFFECTED[:] = list(dig.get("limit_held") or ())[:6]
    summary = {"at": int(now), "reason": reason,
               "records": len(dig["records"]), "available": dig["available"],
               "explained": dig.get("explained", 0), "ran": False,
               "causes": 0, "filed": 0, "cleared": 0, "refused": 0,
               "invented": 0, "note": ""}
    if not dig["available"].get("log"):
        # "I could not look" at the log is not a healthy night: nothing is
        # judged and nothing is cleared.
        summary["note"] = ("the system log could not be read, so nothing was "
                           "judged and nothing was cleared")
        state["last"] = summary
        await asyncio.to_thread(sre.save, state)
        MAINT_STATE["sre"]["last_note"] = summary["note"]
        await asyncio.to_thread(on_time.failed, "sre", summary["note"], now)
        return
    rows: list[dict] = []
    if sre.worth_a_run(dig):
        result = await _claude(
            engine.run_claude, sre.frame(dig), sre.SYSTEM, "", sre.TIMEOUT_S,
            4, "maintenance", job="sre", schema=sre.SCHEMA)
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "no reply"))
        answer = _answer(result)
        if answer is None:
            raise RuntimeError("the reply could not be read")
        parsed = sre.parse_causes(answer, dig)
        # A log error that has stopped, or whose integration works now, is
        # held before it is filed, and why goes on the decision trail.
        kept, held = sre.hold_transient(parsed["causes"], dig, now)
        if held:
            await asyncio.to_thread(decision_trail.note_many,
                                    sre.trail_rows(held), now)
        # A cause drawn from a sensor the owner called broken is not filed
        # (#788): the one helper the checks and the Resident read, its
        # floors first, a trail entry for each cause it drops.
        parsed["causes"] = await asyncio.to_thread(
            _sre_without_broken, kept, dig, collected.get("states"))
        rows = sre.rows(parsed["causes"], dig, state, now)
        summary.update(transient=len(held))
        summary.update(ran=True, causes=len(parsed["causes"]),
                       refused=parsed["refused"], invented=parsed["invented"],
                       bundled=parsed["bundled"],
                       rewritten=parsed["rewritten"],
                       unrelated=parsed.get("unrelated", 0),
                       run_id=_run_id(result))
    else:
        summary["note"] = "nothing in the log or the mesh worth a run"

    def apply() -> tuple[list[dict], list[dict]]:
        # Filed as waiting to be looked at, like every producer's rows.
        created = findings_store.add_many(triage.gate(rows))
        findings_store.refresh_details(rows)
        open_rows = [f for f in findings_store.list_all()
                     if f.get("source") == sre.SOURCE]
        keep = ({findings_store.normalize(r["text"]) for r in rows}
                | sre.keep_keys(open_rows, state, dig["available"],
                                {r["entity_id"] for r in rows
                                 if r.get("entity_id")}))
        cleared = findings_store.clear_resolved({sre.SOURCE}, keep)
        return created, cleared

    created, cleared = await asyncio.to_thread(apply)
    summary.update(filed=len(created), cleared=len(cleared))
    state["last"] = summary
    await asyncio.to_thread(sre.save, state)
    if created:
        signals_in_area._offer_findings(created, now)
    MAINT_STATE["sre"]["last_note"] = (
        f"{summary['records']} record(s) read, {summary['causes']} cause(s), "
        f"{len(created)} new, {len(cleared)} cleared")
    journal.record("sre", "ok", extra={"records": summary["records"],
                                       "causes": summary["causes"],
                                       "filed": len(created)})
    await asyncio.to_thread(on_time.done, "sre", now)


def _sre_without_broken(causes: list[dict], dig: dict,
                        states: dict | None) -> list[dict]:
    try:
        faulty = corrections.known_faulty()
    except Exception as exc:  # noqa: BLE001 — unread sets nothing aside
        log.debug("sre: the sensors called broken unread: %s", exc)
        return causes
    states = states if isinstance(states, dict) else {}

    def device_class(eid: str) -> str:
        attrs = (states.get(eid) or {}).get("attributes") or {}
        return str(attrs.get("device_class") or "") or _device_class(eid)

    return sre.set_aside_broken(causes, dig, faulty,
                                device_class=device_class)


def _sre_payload() -> dict:
    return {**_maint_status("sre"), "last": sre.load().get("last")}


async def h_sre(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_sre_payload))


async def h_sre_run(request: web.Request) -> web.Response:
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    started = _maint_start("sre", lambda: _run_sre("pressed"))
    return web.json_response({**await asyncio.to_thread(_sre_payload),
                              "started": started})


# -- the house book -----------------------------------------------------------

async def _book_snapshot() -> dict:
    snap = await checks.snapshot.collect_rooms(time.time())
    cfg = checks.snapshot.load_configs()
    snap["scripts"] = cfg.get("scripts") or {}
    return snap


# A page asks every three seconds while the book is being written.
BOOK_OFF_FRESH_S = 10
BOOK_OFF_WAIT_S = 5
_BOOK_OFF: dict = {"at": None, "off": None}


async def _book_off() -> dict | None:
    """The automations that are switched off now (`house_book.switched_off`),
    or None when Home Assistant did not say."""
    now = time.monotonic()
    if _BOOK_OFF["at"] is None or now - _BOOK_OFF["at"] >= BOOK_OFF_FRESH_S:
        try:
            rows = await asyncio.wait_for(
                understanding_area._fetch_states_once(), BOOK_OFF_WAIT_S)
        except Exception as exc:  # noqa: BLE001 — every line stays as it is
            log.debug("house book: could not read the states: %s", exc)
            rows = []
        _BOOK_OFF.update(at=now, off=house_book.switched_off(
            {str(r.get("entity_id")): r for r in rows if isinstance(r, dict)}))
    return _BOOK_OFF["off"]


async def _run_book(reason: str = "pressed", snap: dict | None = None,
                    request: str = "", section: str = "") -> None:
    """One Claude run over the house, merged into the book.

    With nothing typed and no section it is the whole book written again;
    with a section, that section filled in again, its lines kept but for
    those the run says are no longer so; with words, those words added
    (`house_book.merge`). Every mode keeps the lines a person wrote or
    corrected, and the merge is made against the book as it is when the run
    LANDS, so an edit made while it ran is not lost.
    """
    now = time.time()
    request = str(request or "").strip()[:house_book.MAX_REQUEST]
    section = section if section in house_book.SECTIONS else ""
    mode = "add" if request else ("section" if section else "rewrite")
    snap = snap if snap is not None else await _book_snapshot()
    dig = house_book.digest(snap)
    fp = house_book.fingerprint(snap)
    current = (await asyncio.to_thread(house_book.load)).get("book")
    result = await _claude(
        engine.run_claude,
        house_book.frame(dig, request=request, section=section, book=current),
        house_book.SYSTEM, "",
        house_book.TIMEOUT_S, 4, "maintenance", job="house_book",
        schema=house_book.SCHEMA)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "no reply"))
    answer = _answer(result)
    if answer is None:
        raise RuntimeError("the reply could not be read")
    parsed = house_book.parse(answer, dig, request=request, only=section)
    off = await _book_off()

    def store() -> list[dict]:
        state = house_book.load()
        before = state.get("book")
        if mode == "rewrite":
            before = house_book.without_answers_told(before, parsed["sections"])
        merged = house_book.merge(
            before, parsed["sections"], mode, section, dig["idle"],
            parsed["outdated"], house_book.index_for(dig))
        # Lines kept from an older book get their routine's time too, so
        # the chapter reads through the day whatever wrote it (#2367).
        house_book.stamp_times(merged, dig.get("times") or {})
        state["book"] = {**(before or {}), "at": int(now), "reason": reason,
                         "sections": house_book.order_by_day(merged),
                         "uncited": parsed["uncited"],
                         "redacted": parsed["redacted"],
                         "run_id": _run_id(result)}
        if mode == "rewrite":
            state["fingerprint"] = fp
        state["opted_in"] = True
        state["held"] = ""
        state["last_error"] = ""
        _settle_book_questions(state, dig, now)
        open_count = sum(1 for f in findings_store.list_all()
                         if f.get("source") == house_book.SOURCE)
        rows = house_book.question_rows(parsed["questions"],
                                        state.get("asked") or [], open_count)
        # A question is for the person, so it is filed as a case — on the
        # list at once, answerable at once — and never sent to a look:
        # through `triage.gate` it sat `triaging`, which is not a case,
        # and the card drawn for it had no box to answer in (report #166).
        # The run that wrote it is the judgement `add_case` asks for.
        created = []
        # `add_case` is not the gate, so the mute is read here, the way
        # `_notify_learn_pass` reads it: "Stop raising these" must still
        # stop these.
        muted = house_book.SOURCE in settings_store.muted()
        for row in rows:
            state.setdefault("asked", []).append(row.pop("_subject"))
            if muted:
                continue
            filed = findings_store.add_case(
                row, run_id=str((result.get("meta") or {}).get("session_id")
                                or ""), when=now)
            if filed:
                created.append(filed)
        _republish_book(state, now, off)
        house_book.save(state)
        return created

    created = await asyncio.to_thread(store)
    # Filed open, and still offered to the first look: a question the
    # house already answers (an automation does it, a fact says it) is one
    # the look may set aside with its reason (`look_may_set_aside`).
    if created:
        signals_in_area._offer_findings(created, now)
    added = sum(len(s["entries"]) for s in parsed["sections"])
    MAINT_STATE["book"]["last_note"] = (
        f"{added} entr{'y' if added == 1 else 'ies'}"
        + (f", {parsed['uncited']} dropped for citing nothing"
           if parsed["uncited"] else "")
        + (f", {len(created)} question(s) filed" if created else ""))
    MAINT_STATE["book"]["last_added"] = added


# How often the maintainer looks open house-book questions up again, while
# there are any: a read of Home Assistant, never a Claude run.
BOOK_QUESTIONS_RECHECK_S = 3600
BOOK_QUESTIONS_CHECKED = {"at": 0.0}


def _settle_book_questions(state: dict, dig: dict, now: float) -> int:
    """Answer the open house-book questions the house answers now, instead
    of asking them (#1409). Returns how many were set aside.

    `house_book.answered_now` over today's registry, automations, scripts
    and facts: the line is written into the book, cited as `parse` cites
    one, and the question is held with that line as its reason
    (`findings_store.record_triage` through `look_may_set_aside`, so never
    a question somebody replied under or put back), still in History ›
    Set aside by brAIn. ``state`` is the house book's, saved by the caller.
    """
    rows = [f for f in findings_store.list_all("open")
            if f.get("source") == house_book.SOURCE]
    found = house_book.answered_now(rows, dig)
    if not found:
        return 0
    index = dig.get("index") or {}
    lines: dict[str, list[dict]] = {}
    decided: dict[int, tuple[str, str]] = {}
    for row, hit in found:
        put, line = house_book.found_entry(hit, index)
        if line:
            lines.setdefault(put, []).append(line)
        decided[int(row["ts"])] = ("held", str(hit.get("text") or ""))
    if lines and state.get("book"):
        state["book"] = {**state["book"], "sections": house_book.merge(
            state["book"], [{"key": k, "entries": v} for k, v in lines.items()],
            "add")}
    findings_store.record_triage(decided, "", now)
    held = sum(1 for st in findings_store.statuses(list(decided)).values()
               if st == "held")
    if held:
        log.info("house book: %d open question(s) the house now answers were "
                 "written into the book and set aside", held)
    return held


def _publish_book(state: dict, now: float, off: dict | None) -> None:
    """Write the shared copy as the page shows the book. ``off`` None (Home
    Assistant did not say) leaves what it was last written with."""
    if off is None:
        off = (state.get("published") or {}).get("off")
    book, _left_out = house_book.shown(state["book"], off)
    state["published"] = {
        "at": int(now), "off": house_book.cited_off(state["book"], off),
        "path": house_book.publish(book, card_mirror_area.WWW_CARD_DIR)}


def _republish_book(state: dict, now: float, off: dict | None) -> None:
    """A published book is kept current: the person already chose to put
    it on the URL, and a stale copy there is the one they shared."""
    if not state.get("published") or not state.get("book"):
        return
    try:
        _publish_book(state, now, off)
    except OSError as exc:
        log.warning("could not republish the house book: %s", exc)


def _copy_behind(state: dict, off: dict | None) -> bool:
    """Whether the shared copy was written with other automations switched
    off than are now. Not when that could not be read."""
    return bool(off is not None and state.get("published") and state.get("book")
                and state["published"].get("off")
                != house_book.cited_off(state["book"], off))


def _book_rooms(entry: dict) -> list[str]:
    """The rooms one entry is about, for the book's room filter: an area it
    cites by name, and the room of every entity it cites (off the last
    checks pass, `_NAMES` — never a fetch of its own)."""
    rooms: list[str] = []
    for src in entry.get("sources") or []:
        key = str(src.get("key") or "")
        room = ""
        if key.startswith("area:"):
            room = str(src.get("label") or "")
        elif key.startswith("entity:"):
            row = _NAMES.get(key.split(":", 1)[1]) or {}
            room = str(row.get("area") or "") if isinstance(row, dict) else ""
        if room and room not in rooms:
            rooms.append(room)
    return rooms


def _book_payload(off: dict | None) -> dict:
    state = house_book.load()
    book, left_out = house_book.shown(state.get("book"), off)
    if book:
        # A book written before its routines carried their time of day is
        # ordered through the day by the automations as they are now
        # (#2367); shown, not stored.
        if any("at_minute" not in e for sec in book["sections"]
               if sec["key"] == "automations" for e in sec["entries"]):
            try:
                autos = checks.snapshot.load_configs().get("automations")
            except Exception:  # noqa: BLE001 — the order, not the book
                autos = None
            house_book.stamp_times(book["sections"],
                                   house_book.automation_times(autos))
            book["sections"] = house_book.order_by_day(book["sections"])
        for sec in book["sections"]:
            for e in sec["entries"]:
                e["rooms"] = _book_rooms(e)
                # A line written before the book said times in the house's
                # clock is shown in it (#2282); what a person typed or
                # edited stays in their words.
                if not e.get("edited") and e.get("by") != house_book.YOU_KEY:
                    e["text"] = numfmt.said_clocks(e.get("text"))
    return {**_maint_status("book"), "book": book, "left_out_off": left_out,
            "sections": [{"key": k, "title": t} for k, t in house_book.SECTIONS.items()],
            "published": state.get("published"),
            "opted_in": bool(state.get("opted_in")),
            "held": state.get("held") or MAINT_STATE["book"]["held"],
            "unreadable": bool(state.get("unreadable"))}


async def _book_page() -> dict:
    return await asyncio.to_thread(_book_payload, await _book_off())


async def h_book(request: web.Request) -> web.Response:
    return web.json_response(await _book_page())


async def h_book_run(request: web.Request) -> web.Response:
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    started = _maint_start("book", lambda: _run_book("pressed"))
    return web.json_response({**await _book_page(), "started": started})


async def h_book_add(request: web.Request) -> web.Response:
    """Add info: what somebody typed, for the whole book or one section —
    and nothing typed asks brAIn to fill it in by itself. A run; started,
    never awaited (`h_baselines_run`'s clock)."""
    body = await _json_body(request)
    text = str(body.get("text") or "").strip()[:house_book.MAX_REQUEST]
    section = str(body.get("section") or "").strip()
    if section and section not in house_book.SECTIONS:
        raise web.HTTPBadRequest(text="There is no such section in the house book.")
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    started = _maint_start("book", lambda: _run_book(
        "added" if text else ("filled in" if section else "pressed"),
        request=text, section=section))
    if started:
        MAINT_STATE["book"]["subject"] = section
    return web.json_response({**await _book_page(), "started": started})


async def h_book_entry(request: web.Request) -> web.Response:
    """One line, rewritten by hand — or, with `"delete": true`, taken out."""
    eid = request.match_info["id"]
    if not re.fullmatch(r"[0-9a-f]{6,40}", eid):
        raise web.HTTPNotFound(text="no such entry")
    body = await _json_body(request)
    off = await _book_off()

    def change() -> dict:
        state = house_book.load()
        if not house_book.find_entry(state.get("book"), eid):
            raise web.HTTPNotFound(text="That line is not in the house book any more.")
        try:
            if body.get("delete"):
                state["book"] = house_book.delete_entry(state["book"], eid)
            else:
                state["book"] = house_book.edit_entry(
                    state["book"], eid, str(body.get("text") or ""))
        except ValueError as exc:
            raise web.HTTPBadRequest(text="Type the line first.") from exc
        _republish_book(state, time.time(), off)
        house_book.save(state)
        return _book_payload(off)

    return web.json_response(await asyncio.to_thread(change))


async def h_book_write(request: web.Request) -> web.Response:
    """A line typed straight into a section, as written — no run."""
    body = await _json_body(request)

    section = str(body.get("section") or "")
    if section not in house_book.SECTIONS:
        raise web.HTTPBadRequest(text="There is no such section in the house book.")
    off = await _book_off()

    def write() -> dict:
        state = house_book.load()
        try:
            state["book"] = house_book.add_written(
                state.get("book"), section, str(body.get("text") or ""))
        except ValueError as exc:
            # A fixed sentence, never the exception's own text: the only
            # ValueError left here is the empty line.
            raise web.HTTPBadRequest(text="Type the line first.") from exc
        state["opted_in"] = True
        _republish_book(state, time.time(), off)
        house_book.save(state)
        return _book_payload(off)

    return web.json_response(await asyncio.to_thread(write))


async def h_book_publish(request: web.Request) -> web.Response:
    off = await _book_off()

    def publish() -> dict:
        state = house_book.load()
        if not state.get("book"):
            raise web.HTTPConflict(text="There is no house book to publish yet.")
        try:
            _publish_book(state, time.time(), off)
        except OSError as exc:
            raise web.HTTPConflict(
                text=f"brAIn could not write to /config/www ({_exc_text(exc)}).") from exc
        house_book.save(state)
        return _book_payload(off)

    return web.json_response(await asyncio.to_thread(publish))


async def h_book_revoke(request: web.Request) -> web.Response:
    off = await _book_off()

    def revoke() -> dict:
        removed = house_book.revoke(card_mirror_area.WWW_CARD_DIR)
        state = house_book.load()
        state["published"] = None
        house_book.save(state)
        return {**_book_payload(off), "removed": removed}

    return web.json_response(await asyncio.to_thread(revoke))


async def h_book_answer(request: web.Request) -> web.Response:
    """A gap question answered. The answer is required — "where is the
    stopcock" with nothing typed is not an answer — and it goes through
    the one door every ending uses, so the memory line, the settled key
    and the capture label are what any other Yes would have written."""
    finding = checks_area._finding_or_404(request)
    if finding.get("source") != house_book.SOURCE:
        raise web.HTTPConflict(text="that is not a house book question")
    body = await _json_body(request)
    note = str(body.get("note") or "").strip()[:findings_store.MAX_NOTE]
    if not note:
        raise web.HTTPBadRequest(text="Type the answer first.")
    note = house_book.redact_text(note)
    payload, _fact = await findings_area._end_finding(finding, findings_area.FINDING_VERBS["confirm"], note)

    # The book says it too, in the person's own words and cited to them:
    # the card promised "the house book will say so", and a line that only
    # reached memory waited for the next weekly rewrite to appear, if it
    # appeared at all. Under "Worth knowing", because a question carries
    # no section; the person can edit it like any written line, and a rewrite
    # that has put it in a sentence takes over from it.
    off = await _book_off()

    def into_book() -> None:
        line = house_book.answer_fact(finding.get("memory_hint") or "", note)
        if not line:
            return
        state = house_book.load()
        try:
            state["book"] = house_book.add_written(
                state.get("book"), house_book.ANSWER_SECTION, line)
        except ValueError:
            return
        _republish_book(state, time.time(), off)
        house_book.save(state)

    try:
        await asyncio.to_thread(into_book)
    except Exception as exc:  # noqa: BLE001 — the answer is in memory already
        log.warning("house book: could not write the answer in: %s", exc)
    return web.json_response({**payload, **await asyncio.to_thread(
        case_feed_area._cases_payload, time.time())})


async def h_question_answer(request: web.Request) -> web.Response:
    """A question brAIn asked about the house answered in words
    (`findings_store.as_asked`). The answer is required, and it goes
    through the one door every ending uses: `_end_finding`'s confirm,
    which files the question and the answer into the memory inbox
    together."""
    finding = checks_area._finding_or_404(request)
    if not (finding.get("asked") is True
            and finding.get("kind") == "question"):
        raise web.HTTPConflict(text="that is not a question brAIn asked")
    body = await _json_body(request)
    note = str(body.get("note") or "").strip()[:findings_store.MAX_NOTE]
    if not note:
        raise web.HTTPBadRequest(text="Type the answer first.")
    note = house_book.redact_text(note)
    payload, _fact = await findings_area._end_finding(finding, findings_area.FINDING_VERBS["confirm"], note)
    return web.json_response({**payload, **await asyncio.to_thread(
        case_feed_area._cases_payload, time.time())})


# -- the access review --------------------------------------------------------

async def _run_access(reason: str = "pressed") -> None:
    digest = ACCESS_DIGEST["digest"]
    if digest is None:
        snap = await checks.snapshot.collect(time.time())
        _note_access(snap, time.time())
        digest = ACCESS_DIGEST["digest"]
    open_rows = [f["text"] for f in findings_store.list_all()
                 if str(f.get("source") or "").startswith("check:sec.")]
    prompt = ("DIGEST:\n" + json.dumps(digest, ensure_ascii=False, default=str)
              + "\n\nOPEN SECURITY FINDINGS:\n"
              + json.dumps(open_rows, ensure_ascii=False))
    result = await _claude(
        engine.run_claude, prompt, checks.security.REVIEW_SYSTEM, "", 180, 4,
        "maintenance", job="access_review",
        schema=checks.security.REVIEW_SCHEMA)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "no reply"))
    sentence = checks.security.review_sentence(_answer(result))
    if not sentence:
        raise RuntimeError("the review came back too short to show")
    await asyncio.to_thread(schedule_store.set_text, ACCESS_TEXT_KEY, sentence)
    await asyncio.to_thread(schedule_store.set, ACCESS_STAMP_KEY, time.time())
    MAINT_STATE["access"]["last_note"] = reason


def _access_payload() -> dict:
    return {**_maint_status("access"),
            "sentence": schedule_store.get_text(ACCESS_TEXT_KEY),
            "at": int(schedule_store.get(ACCESS_STAMP_KEY)),
            "open": sum(1 for f in findings_store.list_all()
                        if str(f.get("source") or "").startswith("check:sec."))}


async def h_access(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_access_payload))


async def h_access_run(request: web.Request) -> web.Response:
    excuse = _maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    started = _maint_start("access", lambda: _run_access("pressed"))
    return web.json_response({**await asyncio.to_thread(_access_payload),
                              "started": started})


# -- the schedule: overnight, and weekly --------------------------------------

async def _maint_tick(now: float) -> list[str]:
    """One pass of the maintainer's schedule. Returns what it started."""
    started: list[str] = []
    settings = await asyncio.to_thread(settings_store.load)
    local = _local_now(now)
    excuse = resident_look_area._resident_gate(settings)

    # The overnight health check: once a night, after SRE_HOUR.
    last = await asyncio.to_thread(schedule_store.get, SRE_STAMP_KEY)
    in_window = SRE_HOUR <= local.hour < SRE_HOUR + 3
    done_tonight = bool(last) and _local_now(last).date() == local.date()
    if in_window and not done_tonight and not night_jobs.skipped("sre", now):
        if excuse:
            MAINT_STATE["sre"]["held"] = excuse
        elif _maint_start("sre", lambda: _run_sre("schedule")):
            MAINT_STATE["sre"]["held"] = ""
            await asyncio.to_thread(schedule_store.set, SRE_STAMP_KEY, now)
            started.append("sre")

    # One study session a week, on the topic studied longest ago. Not beside
    # the overnight check: two long runs at once is a slow house.
    if (in_window and not MAINT_STATE["sre"]["running"]
            and not night_jobs.skipped("study", now)
            and await asyncio.to_thread(weekly_study.ask, now, excuse)):
        started.append("a study session")

    # The access review: weekly, off the last checks pass's digest.
    last = await asyncio.to_thread(schedule_store.get, ACCESS_STAMP_KEY)
    tried = await asyncio.to_thread(schedule_store.get, ACCESS_TRIED_KEY)
    if (ACCESS_DIGEST["digest"] is not None and now - last >= MAINT_WEEK_S
            and now - tried >= ACCESS_RETRY_S):
        if excuse:
            MAINT_STATE["access"]["held"] = excuse
        elif _maint_start("access", lambda: _run_access("schedule")):
            MAINT_STATE["access"]["held"] = ""
            await asyncio.to_thread(schedule_store.set, ACCESS_TRIED_KEY, now)
            started.append("access")

    # "Is it safe tonight?", asked on its own once per new update rather
    # than on a press (the design doc's capability decision 5), so an update
    # arrives on Today already assessed. One per pass, behind the same
    # gates as every scheduled run, and switched off by the
    # `upgrade_advice_auto` setting. A failed verdict is not retried more
    # often than `UPGRADE_RETRY_S`: a guard that refuses has to change the
    # next attempt.
    if settings.get("upgrade_advice_auto", True) and not MAINT_STATE["upgrades"]["running"]:
        updates = await _pending_updates()
        if updates is not None:
            status_area.UPGRADES_SEEN.update(updates=list(updates), at=now)
            rows = await asyncio.to_thread(upgrades.listing, updates)
            # A verdict made without the notes of an update that has them
            # (`notes_from` empty, `has_notes`) is a read that failed, not
            # an answer, so it is asked again on the retry clock rather
            # than kept for the life of the version with nothing on its
            # card to ask again (#2522). So is a run that did not finish
            # (`upgrades.needs_asking`).
            waiting = [u for u, r in zip(updates, rows)
                       if upgrades.needs_asking(u, r.get("advice"))
                       and now - UPGRADE_TRIED.get(upgrades.key_for(u), 0)
                       >= UPGRADE_RETRY_S]
            if waiting:
                if excuse:
                    MAINT_STATE["upgrades"]["held"] = excuse
                else:
                    first = waiting[0]
                    UPGRADE_TRIED[upgrades.key_for(first)] = now
                    if _maint_start("upgrades", lambda: _run_advice(first)):
                        MAINT_STATE["upgrades"]["held"] = ""
                        MAINT_STATE["upgrades"]["subject"] = first["entity_id"]
                        started.append("upgrades")

    # The house book: weekly, only once somebody has asked for one, and
    # only when what it reads has moved.
    state = await asyncio.to_thread(house_book.load)
    # Its shared copy says what the page says: a switch turned since it was
    # written, or a line held to a new rule, and it is written again.
    off = await _book_off() if state.get("published") else None
    if ((state.get("cleaned") or _copy_behind(state, off))
            and not MAINT_STATE["book"]["running"]):
        def refresh() -> dict:
            fresh = house_book.load()
            if fresh.get("cleaned") or _copy_behind(fresh, off):
                _republish_book(fresh, now, off)
                house_book.save(fresh)
            return house_book.load()
        state = await asyncio.to_thread(refresh)
    # Its open questions, hourly while there are any: one answered since it
    # was asked (a room set, an automation written) is written in and set
    # aside (#1409). No Claude run, so no gate.
    if (state.get("opted_in")
            and now - BOOK_QUESTIONS_CHECKED["at"] >= BOOK_QUESTIONS_RECHECK_S
            and not MAINT_STATE["book"]["running"]):
        BOOK_QUESTIONS_CHECKED["at"] = now
        try:
            if any(f.get("source") == house_book.SOURCE for f in
                   await asyncio.to_thread(findings_store.list_all, "open")):
                dig = house_book.digest(await _book_snapshot())

                def settle() -> None:
                    fresh = house_book.load()
                    if _settle_book_questions(fresh, dig, now):
                        _republish_book(fresh, now, off)
                        house_book.save(fresh)
                await asyncio.to_thread(settle)
                state = await asyncio.to_thread(house_book.load)
        except Exception as exc:  # noqa: BLE001 — a question stays asked
            log.debug("house book: open questions not looked up: %s", exc)
    # A held week stays due, and the house is not read again for it while the
    # same hold stands: a panel with automatic runs paused stays so for months.
    if (state.get("opted_in") and now - float(state.get("last_weekly") or 0) >= MAINT_WEEK_S
            and not (excuse and state.get("held") == excuse)):
        snap = await _book_snapshot()
        fp = await asyncio.to_thread(house_book.fingerprint, snap)
        changed, why = house_book.moved(state.get("fingerprint"), fp)
        held = why if not changed else excuse
        if held:
            MAINT_STATE["book"]["held"] = held
        elif _maint_start("book", lambda: _run_book("weekly: " + why, snap)):
            MAINT_STATE["book"]["held"] = ""
            started.append("book")

        # On the file as it is now: reading the house takes a moment, and
        # Stop sharing or an edit pressed in it is not to be written over.
        def stamp() -> None:
            fresh = house_book.load()
            if not fresh.get("opted_in"):
                return
            if not changed or "book" in started:
                fresh["last_weekly"] = int(now)
            fresh["held"] = held
            house_book.save(fresh)
        await asyncio.to_thread(stamp)
        if not changed:
            await asyncio.to_thread(on_time.done, "book", now, quiet=True)
    if await house_pages_area.weekly(now, excuse):
        started.append("pages")
    return started


async def _maint_loop() -> None:
    await asyncio.sleep(MAINT_FIRST_DELAY_S)
    while True:
        _beat("maintainer")
        try:
            started = await _maint_tick(time.time())
            if started:
                log.info("maintainer: started %s", ", ".join(started))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("maintainer pass failed: %s", exc)
        await asyncio.sleep(MAINT_POLL_S)


def _maintainer_diagnostics() -> dict:
    """Whether each of the five has run, is held, or failed — a scheduled
    run nobody can see is one that silently stopped."""
    out = {name: _maint_status(name) for name in MAINT_JOBS}
    try:
        data = tidy.load()
        out["tidy"]["pending_rows"] = len((data["proposal"] or {}).get("rows") or [])
        out["tidy"]["undoable_batches"] = len(tidy.undoable(data["batches"], time.time()))
        out["upgrades"]["verdicts"] = len(upgrades.load()["verdicts"])
        out["sre"]["last"] = sre.load().get("last")
        book = house_book.load()
        out["book"].update(
            opted_in=bool(book.get("opted_in")),
            built_at=int((book.get("book") or {}).get("at") or 0),
            uncited=int((book.get("book") or {}).get("uncited") or 0),
            published=bool(book.get("published")))
        out["pages"].update(house_pages_area.diagnostics())
        out["access"]["digest_at"] = int(ACCESS_DIGEST["at"])
        out["access"]["reviewed_at"] = int(schedule_store.get(ACCESS_STAMP_KEY))
    except Exception as exc:  # noqa: BLE001 — diagnostics must not fail on one reader
        out["error"] = str(exc)[:200]
    return out


def _maint_routes(app: web.Application) -> None:
    app.router.add_get("/api/memory/cleanup", knowledge_area.h_memory_cleanup)
    app.router.add_post("/api/memory/cleanup/run", knowledge_area.h_memory_cleanup_run)
    app.router.add_post("/api/memory/cleanup/apply", knowledge_area.h_memory_cleanup_apply)
    app.router.add_post("/api/memory/cleanup/discard", knowledge_area.h_memory_cleanup_discard)
    app.router.add_get("/api/tidy", h_tidy)
    app.router.add_post("/api/tidy/run", h_tidy_run)
    app.router.add_post(r"/api/tidy/run/{ts:\d{1,12}}", h_tidy_run)
    app.router.add_post("/api/tidy/apply", h_tidy_apply)
    app.router.add_post("/api/tidy/row/{row}", h_tidy_revise)
    app.router.add_post("/api/tidy/discard", h_tidy_discard)
    app.router.add_post("/api/tidy/undo/{batch}", h_tidy_undo)
    app.router.add_get("/api/upgrades", h_upgrades)
    app.router.add_get("/api/upgrades/state", h_upgrades_state)
    app.router.add_post("/api/upgrades/advise", h_upgrades_advise)
    app.router.add_post("/api/upgrades/install", h_upgrades_install)
    app.router.add_post("/api/restart-home-assistant", h_restart_home_assistant)
    app.router.add_get("/api/sre", h_sre)
    app.router.add_post("/api/sre/run", h_sre_run)
    app.router.add_get("/api/house_book", h_book)
    app.router.add_post("/api/house_book/run", h_book_run)
    app.router.add_post("/api/house_book/add", h_book_add)
    app.router.add_post("/api/house_book/write", h_book_write)
    app.router.add_post("/api/house_book/entry/{id}", h_book_entry)
    app.router.add_post("/api/house_book/publish", h_book_publish)
    app.router.add_post("/api/house_book/revoke", h_book_revoke)
    app.router.add_post("/api/house_book/question/{ts}/answer", h_book_answer)
    app.router.add_post("/api/question/{ts}/answer", h_question_answer)
    app.router.add_get("/api/access", h_access)
    app.router.add_post("/api/access/run", h_access_run)
