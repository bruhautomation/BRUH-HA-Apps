"""Proposals: accepting one, the trial, and the replay behind it."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from aiohttp import web

import automation_writer
import cases
import checks
import deliveries
import intents
import journal
import notify_kinds
import notify_router
import numfmt
import personality
import playbooks
import proposals
import reports
import routines
import scenes
import step_edit
import undo_store
import unfix

import areas.action_gate as action_gate_area
import areas.case_feed as case_feed_area
import areas.diagnostics as diagnostics_area
import areas.notify as notify_area
import areas.offers as offers_area
import areas.own_work as own_work_area
from areas.common import _json_body, _notify_route, _submit_memory

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Proposals, and the replay behind them
# ---------------------------------------------------------------------------

def _proposals_payload() -> dict:
    rows = proposals.listing()
    now = time.time()
    armed = intents.listing()
    for row in armed:
        # Derived here rather than stored, because "it has been waiting a
        # fortnight" is a fact about the clock and a stored one would be
        # a number that stops being true the moment it is written.
        row["overdue"] = intents.expired(row, now)
        row["plain"] = numfmt.said_dates(row.get("plain"))
    try:
        asleep = cases.snoozes()
    except Exception:  # noqa: BLE001 — nothing snoozed shows the card
        asleep = {}
    name = personality.assistant_name()
    for row in rows:
        row["snoozed_until"] = int(asleep.get(f"p:{int(row.get('ts') or 0)}", 0))
        # A suggestion leads with Apply: brAIn writes it in.
        row["who"] = case_feed_area._who_for("accept", "opportunity", name)
    return {"proposals": rows, "counts": proposals.counts(rows),
            # What is waiting to happen, what already has, and the
            # sentences brAIn would not arm. Not proposals — nobody owes
            # an answer on an armed one — so they are counted separately
            # and the badge does not move for them.
            "intents": armed,
            "intent_ttl_days": intents.INTENT_TTL_DAYS,
            "trial_days": proposals.TRIAL_DAYS,
            # So an empty tab can say what "enough times" means rather
            # than leaving somebody to wonder whether it is broken.
            "routine_min_days": routines.MIN_DAYS}


async def h_proposals(request: web.Request) -> web.Response:
    return web.json_response(
        await asyncio.to_thread(_proposals_payload))


async def h_playbook_rehearsal(request: web.Request) -> web.Response:
    """What this playbook would do, against what is true right now.

    It **calls nothing**. Home Assistant's `automation.trigger` would run
    the actions, which is not a rehearsal — it is the emergency — so this
    reads `/states` once and reports each target's state beside the state
    the call would produce.
    """
    ts = int(request.match_info["ts"])
    row = await asyncio.to_thread(proposals.get, ts)
    if row is None or not row.get("playbook"):
        return web.json_response(
            {"error": "that is not a playbook"}, status=404)

    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
    try:
        async with aiohttp.ClientSession() as session:
            raw = await ha_data._rest_get(session, "/states", timeout=30)
    except Exception as exc:  # noqa: BLE001 — "I could not ask" and "every
        # light is already on" are different answers, and only one of them
        # is about the house.
        return web.json_response(
            {"error": f"brAIn could not read the current states: {exc}"},
            status=502)
    states = {s["entity_id"]: s for s in (raw or [])
              if isinstance(s, dict) and s.get("entity_id")}
    return web.json_response(
        await asyncio.to_thread(playbooks.rehearsal, row, states))


async def h_scene_areas(request: web.Request) -> web.Response:
    """Every room brAIn could compose scenes for, with its light count.

    The picker's own list. A room with one bulb is never offered and then
    refused: a control that hands somebody a choice its own rule forbids
    is a control that teaches people to distrust it.
    """
    try:
        snap = await checks.snapshot.collect_rooms()
    except Exception as exc:  # noqa: BLE001 — "I could not ask" and "you
        # have no rooms" are different answers, and only one is about the
        # house. `h_ha_entities`' rule, one add-on over.
        return web.json_response(
            {"error": f"brAIn could not read the house: {exc}"}, status=502)
    protected = automation_writer.protected_patterns()
    return web.json_response({
        "areas": await asyncio.to_thread(scenes.areas_with_lights, snap,
                                         protected),
        "min_lights": scenes.MIN_LIGHTS,
    })


async def h_scene_design(request: web.Request) -> web.Response:
    """Design four scenes for one room. The picker's press.

    The same function the ask bar's sentence reaches, because two doors
    into "compose four moods" is two answers to what a mood is.
    """
    body = await _json_body(request)
    out = await offers_area._design_scenes(str(body.get("area") or ""))
    return web.json_response(out, status=409 if out.get("refused") else 200)


async def h_proposal_trial(request: web.Request) -> web.Response:
    ts = int(request.match_info["ts"])
    row = await asyncio.to_thread(proposals.start_trial, ts)
    if row is None:
        return web.json_response(
            {"error": "that proposal is not waiting to be tried"}, status=409)
    return web.json_response(
        {"proposal": row, **await asyncio.to_thread(_proposals_payload)})


# How long an accepted automation gets to appear in Home Assistant, and
# how often to ask. A reload is a config re-read rather than a restart —
# it lands in well under a second on a healthy house — so this is a
# ceiling on a failure, not a budget for a success.
ACCEPT_VERIFY_S = 12.0
ACCEPT_POLL_S = 0.4


async def _wait_for_entity(entity_id: str) -> bool:
    """Whether this entity turns up in Core within the ceiling."""
    import ha_data  # noqa: PLC0415 — deferred, so the module still loads
                    # without aiohttp in the tests that do not need it

    deadline = time.monotonic() + ACCEPT_VERIFY_S
    while True:
        if await ha_data.entity_exists(entity_id):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(ACCEPT_POLL_S)


# How long a single registry read may take before the answer is "I could
# not look". A registry that will not answer must not hold a press open.
REGISTRY_LOOKUP_S = 10


async def _registry_entity_id(unique_id: str, platform: str = "automation"
                              ) -> tuple[str, bool]:
    """The entity id Core registered for this config id, and whether it
    could look at all: ``(entity_id, looked)``.

    An automation's registry entry is keyed on the `id` brAIn wrote into
    its config (Core makes that the `unique_id`), and that is the one
    question about it that is not a guess. The entity id is a CONSEQUENCE
    — `automation.<slug of the alias>` while that slug is free, `_2` when
    it is not, and Home Assistant transliterates where `slugify` here does
    not — so reading it back is the doctor helper's rule
    (`_ensure_helper`), applied to the automations brAIn writes.
    ``("", False)`` is "the registry would not answer", and the caller
    keeps its old behaviour rather than reading that as "not registered".
    """
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    if not unique_id:
        return "", False
    try:
        async with aiohttp.ClientSession() as session:
            answer = await asyncio.wait_for(ha_data._ws_commands(
                session, [{"type": "config/entity_registry/list"}]),
                REGISTRY_LOOKUP_S)
    except Exception as exc:  # noqa: BLE001 — "I could not look"
        log.debug("entity registry unreadable: %s", exc)
        return "", False
    rows = answer[0] if answer else None
    if not isinstance(rows, list):
        return "", False
    for row in rows:
        if (isinstance(row, dict) and row.get("platform") == platform
                and str(row.get("unique_id") or "") == str(unique_id)):
            return str(row.get("entity_id") or ""), True
    return "", True


async def _wait_for_registration(unique_id: str, platform: str = "automation"
                                 ) -> tuple[str, bool]:
    """`_registry_entity_id`, polled until it appears or the ceiling.

    A reload returns before Core has finished setting the automation up,
    which is why `_wait_for_entity` polls; the registry entry is written by
    the same setup. Stops asking the moment the registry will not answer,
    because a ceiling spent polling something that cannot be read is a
    press held open for nothing.
    """
    deadline = time.monotonic() + ACCEPT_VERIFY_S
    while True:
        eid, looked = await _registry_entity_id(unique_id, platform)
        if eid or not looked:
            return eid, looked
        if time.monotonic() >= deadline:
            return "", True
        await asyncio.sleep(ACCEPT_POLL_S)


async def _drop_registry_entry(unique_id: str) -> str:
    """Delete the entity registry entry brAIn's own automation left. "" or why.

    Taking an automation out of the file leaves its registry entry, and
    Core re-publishes that as an `unavailable`, `restored: true` orphan —
    which kept the entity id, so the same sentence accepted again was
    registered as `_2` while verification passed on the orphan and the
    one-off's disarm switched the orphan off (`_registry_entity_id`).
    `dev.restored` then filed a finding about brAIn's own leftover. Found
    by the config id brAIn wrote, never by a guessed entity id: a guess is
    exactly the thing that could name somebody else's automation.
    """
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    eid, looked = await _registry_entity_id(unique_id)
    if not eid:
        return "" if looked else "the entity registry could not be read"
    try:
        async with aiohttp.ClientSession() as session:
            gone = await asyncio.wait_for(ha_data._ws_calls(
                session, [{"type": "config/entity_registry/remove",
                           "entity_id": eid}]), REGISTRY_LOOKUP_S)
    except Exception as exc:  # noqa: BLE001
        return f"{eid}'s registry entry could not be removed: {exc}"
    if not gone or not gone[0].get("ok"):
        return (f"{eid}'s registry entry could not be removed: "
                f"{(gone[0].get('error') if gone else '') or 'refused'}")
    return ""


STEP_MAPS_TTL_S = 60
_STEP_MAPS: dict = {"at": 0.0, "maps": None}


async def _step_maps() -> dict | None:
    """The entity and device registries as `step_edit` reads them, cached a
    minute; None when Home Assistant did not answer."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    now = time.time()
    if _STEP_MAPS["maps"] is not None and \
            now - _STEP_MAPS["at"] < STEP_MAPS_TTL_S:
        return _STEP_MAPS["maps"]
    try:
        async with aiohttp.ClientSession() as session:
            devices, ents = await asyncio.wait_for(ha_data._ws_commands(
                session, [{"type": "config/device_registry/list"},
                          {"type": "config/entity_registry/list"}]),
                REGISTRY_LOOKUP_S)
    except Exception as exc:  # noqa: BLE001 — "I could not look"
        log.debug("registries unreadable for a proposal: %s", exc)
        return None
    if ents is None:
        return None
    maps = step_edit.registry_maps(ents, devices or [])
    _STEP_MAPS.update(at=now, maps=maps)
    return maps


async def _wrong_integration(config) -> str:
    """Why an automation could never work because a step sends an
    integration's action to something it does not control
    (`step_edit.refusal`), or "". A registry that did not answer refuses
    nothing: the accept path still reloads and verifies."""
    if not isinstance(config, dict):
        return ""
    maps = await _step_maps()
    return step_edit.refusal(config, maps) if maps else ""


async def _apply_accepted(row: dict) -> tuple[dict | None, str]:
    """Write it, reload, and check it is really there. Or put it back.

    Three claims, and they are not the same one. *The file was written*
    is `automation_writer.apply`. *Home Assistant read it* is the reload.
    *The automation exists* is a state in Core — and that last step is
    what separates this from BRight reporting a `play_media` call that
    was accepted as a speaker making a sound. A `mode:` Core does not
    recognise, a trigger a custom integration owns and has not loaded, a
    read-only `/config`: each of those leaves a file on disk, a reload
    that returns 200, and no automation.

    Any of the three failing puts the file back and reloads again, so a
    yes that could not be honoured leaves nothing behind — neither in
    `automations.yaml` nor on the proposal, which the caller only settles
    once this has come back with something.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    # A proposal that names `edits` changes an automation somebody already
    # has, so it goes through the splice rather than the append: their
    # entry comes back with one thing different and every other byte of
    # the file where it was. Everything after this point is identical,
    # because the three claims are the same three.
    # Which file this yes writes to. A scene proposal carries a LIST of
    # four moods and lands in `scenes.yaml`; everything else is one
    # automation. The five steps below are the same five either way,
    # which is why `apply` takes a target rather than having a twin.
    target = "scenes" if row.get("kind") == "scene" else "automations"
    if target == "automations" and not row.get("edits"):
        # The same question the draft was asked, at the yes: a card offered
        # before it was asked, or by a producer that does not ask, is not
        # written when a step could never work (#1681, #1687). An edit of
        # somebody's own automation is not refused for a step it already
        # had: the check offers that step's repair on its own card.
        wrong = await _wrong_integration(row.get("config"))
        if wrong:
            return None, f"brAIn did not add it: {wrong}"
    if target == "automations":
        reaches = await action_gate_area._reach_refusal(configs=[(
            row.get("config"), await asyncio.to_thread(
                automation_writer.entry_now, str(row.get("edits") or "")))])
        if reaches:
            return None, f"brAIn did not write it: {reaches}"
    if row.get("edits"):
        written = await asyncio.to_thread(automation_writer.apply_edit, row)
    else:
        written = await asyncio.to_thread(automation_writer.apply, row,
                                          target=target)
    if not written.get("ok"):
        return None, str(written.get("error")
                         or "brAIn could not write it")

    domain, service = written.get("reload") or ("automation", "reload")
    failure = ""
    try:
        await ha_data.call_core_service(domain, service)
    except Exception as exc:  # noqa: BLE001 — every way this fails is the
        # same answer to the person waiting: it did not take.
        failure = f"Home Assistant would not reload its {domain}s: {exc}"
    if not failure and target == "automations" and not row.get("edits"):
        # The entity id Core actually registered, read off the registry by
        # the config id brAIn wrote — before anything waits on a guessed
        # one. A guess passes on whatever already answers to that name: a
        # restored orphan of an earlier accept, or somebody's own
        # automation whose alias differs only in case. A registry that
        # will not answer leaves the guess, which is what this did before.
        real, looked = await _wait_for_registration(
            str(written.get("automation_id") or ""))
        if real:
            written["entity_id"] = real
            written["entity_ids"] = [real]
        elif looked:
            failure = ("it was written but Home Assistant never registered "
                       "it, so it is not running — check the add-on log and "
                       "Home Assistant's own")
    if not failure and target == "scenes":
        # The same for a scene, whose registry entry is keyed on its id too:
        # *Küche* is `kuche` to Home Assistant and `k_che` to the guess.
        for i, cid in enumerate(written.get("config_ids") or []):
            real, looked = await _wait_for_registration(cid, "homeassistant")
            if real:
                written["entity_ids"][i] = real
            elif looked:
                failure = (f"it was written but Home Assistant never made "
                           f"{written['entity_ids'][i]}, so it is not there — "
                           "check the add-on log and Home Assistant's own")
            if failure or not looked:
                break
        written["entity_id"] = written["entity_ids"][0]
    if not failure:
        # Every entity the write claimed, not the first: three scenes out
        # of four is a mood missing from a schedule nobody has written
        # yet, and the whole point of the third step is that the file
        # being on disk is not the thing existing.
        for eid in written.get("entity_ids") or [written["entity_id"]]:
            try:
                if not await _wait_for_entity(eid):
                    failure = (
                        f"it was written but {eid} never appeared in Home "
                        "Assistant, so it is not running — check the add-on "
                        "log and Home Assistant's own")
            except Exception as exc:  # noqa: BLE001
                failure = f"brAIn could not check whether {eid} appeared: {exc}"
            if failure:
                break
    if not failure:
        return written, ""

    reverted = await asyncio.to_thread(unfix.take_back, written, failure,
                                       str(row.get("title") or ""))
    try:
        await ha_data.call_core_service(domain, service)
    except Exception as exc:  # noqa: BLE001 — the file is already back;
        # a second failed reload is a log line, not a second error.
        log.warning("could not reload after putting the file back: %s", exc)
    if not reverted.get("ok"):
        failure += (f" — and putting {Path(written['path']).name} back failed: "
                    f"{reverted.get('error')}")
    log.warning("accepting proposal %s failed: %s", row.get("ts"), failure)
    return None, failure


async def _announce_accepted(row: dict, applied: dict) -> None:
    """Say out loud that the house now behaves differently.

    A sibling of `_announce_findings` rather than a finding dressed up as
    one: nothing is wrong, there is no severity to floor it against and
    no button on it that could end anything. A change nobody has read is
    not settled, which is the same argument that keeps a finished fix on
    the Findings list until somebody presses Got it.

    It is sent rather than held — see `notify_router.ACCEPTED_URGENCY`:
    this answers a press made seconds ago, so it is the one message here
    with somebody awake and looking by construction.
    """
    title, body = notify_router.compose_accepted(
        str(row.get("title") or ""), str(applied.get("entity_id") or ""))
    route = _notify_route()
    for service in route.phones:
        await _tell_accepted(service, title, body, route.sound)


async def _tell_accepted(service: str, title: str, body: str,
                         sound: str) -> None:
    """One phone's copy of `_announce_accepted`'s message."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    # A line in the delivery ledger like every other message, sent or not:
    # a ledger that missed one sender is one nobody can read "what did
    # brAIn tell me this week" off. No findings ride on it.
    delivery = deliveries.new_id()
    try:
        await ha_data.send_notification(
            service, title, body,
            data=notify_kinds.sound_data(service, sound) or None)
    except Exception as exc:  # noqa: BLE001 — the automation is already
        # running; the notification is the courtesy copy.
        await asyncio.to_thread(
            deliveries.record, "accepted", delivery_id=delivery,
            service=service, title=title, body=body, ok=False,
            error=str(exc))
        log.warning("accepted-change notification via %s failed: %s",
                    service, exc)
        diagnostics_area._report_async(reports.notify_failure, service, str(exc),
                      context="accepted-change announcement")
        await notify_area._push_failing_after_send()
        return
    await asyncio.to_thread(
        deliveries.record, "accepted", delivery_id=delivery,
        service=service, title=title, body=body)
    await notify_area._push_failing_after_send()
    notify_area._look_again(delivery, service, [title], [])


async def h_proposal_decide(request: web.Request) -> web.Response:
    """Accept or decline. The row leaves the list either way.

    A decline's note goes to the memory inbox exactly as a finding's
    "Wrong" does — one implementation of "what a person told us", so an
    answer teaches the same thing whichever list it was given on.

    An accept writes the automation **first** and settles the row only
    once Home Assistant is running it. A yes that could not be honoured
    is not a yes that was recorded: the refusal comes back as a 409 with
    the sentence, and the proposal is exactly where it was.
    """
    ts = int(request.match_info["ts"])
    verb = request.match_info["verb"]
    body = await _json_body(request)
    note = str(body.get("note") or "")[:proposals.NOTE_MAX]
    payload, status_code = await _decide_proposal(ts, verb, note)
    return web.json_response(payload, status=status_code)


async def _decide_proposal(ts: int, verb: str, note: str = "",
                           by: str = "") -> tuple[dict, int]:
    """Accept or decline, wherever the press came from. `(payload, status)`.

    `_end_finding`'s rule, one store over: the Proposals tab's two buttons
    and an opportunity case's *Do it*/*Wrong* are the same two endings, and
    the whole of what makes an accept safe — write, reload, verify, settle,
    in that order — lives here once rather than in each surface that offers
    it. The status rides back rather than being raised, because a refusal
    is data the caller renders and a 409 is what it renders it as.
    """
    status = {"accept": "accepted", "decline": "declined"}.get(verb)
    if status is None:
        return {"error": "unknown verb"}, 404

    applied = None
    if status == "accepted":
        pending = await asyncio.to_thread(proposals.get, ts)
        if pending is None or pending.get("status") not in \
                proposals.OPEN_STATUSES:
            return {"error": "that proposal has already been answered"}, 409
        if pending.get("edits"):
            # A change to somebody's automation is written onto it as it is
            # now, never over a step added (or a hand edit made) since it
            # was offered.
            pending, stale = await asyncio.to_thread(own_work_area._press_rebase, pending)
            if pending is None:
                return {"error": f"brAIn did not change it: {stale}",
                        **await asyncio.to_thread(_proposals_payload)}, 409
        started = time.time()
        applied, why = await _apply_accepted(pending)
        journal.record("proposal", "applied" if applied else "error",
                       ok=bool(applied), error="" if applied else why,
                       duration_s=time.time() - started,
                       extra={"ts": ts})
        if applied is None:
            return {"error": why,
                    **await asyncio.to_thread(_proposals_payload)}, 409

    row = await asyncio.to_thread(proposals.decide, ts, status, note,
                                  None, applied, by)
    if row is None:
        return {"error": "that proposal has already been answered"}, 409
    # A yes nobody pressed (`by`, the nightly step) is not something the
    # household said, so it is not filed as their words.
    fact = "" if by else proposals.memory_line(row, status)
    if fact:
        # The record of a suggestion answered, kept apart from what brAIn
        # knows about the house on Knowledge (#1565).
        await _submit_memory(fact, source="homeowner", record=True)

    if applied and row.get("kind") == "intent":
        # A proposal is answered and gone; an armed intent is a state of
        # the house, so it moves to a store of its own. Recorded only
        # once the automation is written, reloaded and verified — a row
        # saying the house is holding something, about an automation Core
        # never loaded, is the "the file was written"/"it exists"
        # confusion with a card on top of it.
        await asyncio.to_thread(intents.arm, row, applied)

    payload = {"proposal": row, "learned": fact,
               **await asyncio.to_thread(_proposals_payload)}
    if applied:
        payload["automation"] = applied["automation_id"]
        payload["entity_id"] = applied["entity_id"]
        # The one press in the panel that changes /config, so the one
        # press that owes a way back. Same contract as a finding's
        # ending: a token on the response, and the toast grows an Undo.
        payload["undo"] = undo_store.record(
            "automation", proposal=row, written=applied,
            fact=fact, fact_source="homeowner")
        if not by:
            # The nightly step does not wake anyone: what it did is in
            # History with its Undo, on its list and in the weekly note.
            await _announce_accepted(row, applied)
    return payload, 200


async def _wait_for_gone(entity_id: str) -> bool:
    """Whether this automation has stopped being provided, within the ceiling.

    `_wait_for_entity`'s mirror, and separate rather than a flag on it:
    "it turned up" and "it went away" are the two claims, they are read at
    opposite ends of a press, and one function answering both with a
    boolean argument is a call site nobody can read.

    **An entity disappearing is not what happens here, and asking whether
    it exists was a question that could never come back yes.** Every
    automation brAIn writes carries an `id`, so Core gives it a
    `unique_id` and therefore an entity REGISTRY entry — and a registry
    entry outlives the thing that provided it. Splice the entry out of
    `automations.yaml`, reload, and Core unloads the automation and then
    re-publishes the orphaned registry entry as a state of `unavailable`
    carrying `restored: true`. `GET /api/states/<id>` answers 200 for
    that, for ever.

    So this polled a 200 that was never going to become a 404, spent the
    whole `ACCEPT_VERIFY_S`, and reported that the automation "was not
    really removed" — after which `_remove_automation` did the honest
    thing with a failed verification and PUT THE ENTRY BACK. The removal
    worked every time; the check condemned it and the revert undid it,
    which is why a rehearsal's cleanup listed its own planted automations
    as left behind in both the file and the states.

    `checks/devices.py:restored` already reads exactly this shape and
    names it: entities left over with nothing providing them. What is
    being verified is that nothing provides it any more, and a restored
    orphan is that, said by Core in as many words.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    deadline = time.monotonic() + ACCEPT_VERIFY_S
    while True:
        state = await ha_data.entity_state(entity_id)
        if state is None or _is_restored_orphan(state):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(ACCEPT_POLL_S)


def _is_restored_orphan(state: dict) -> bool:
    """A state Core is publishing on behalf of nothing.

    `restored` is the authority — Core sets it on exactly these — and the
    `unavailable` half is required with it rather than instead of it: an
    automation that is merely unavailable for some other reason is still
    somebody's automation, and reading that as "removed" would let a
    failed splice pass verification.
    """
    attrs = state.get("attributes") or {}
    return (attrs.get("restored") is True
            and str(state.get("state")) == "unavailable")


async def _remove_automation(entry_id: str,
                             entity_id: str = "") -> tuple[dict | None, str]:
    """Splice one entry out, reload, and check it really went.

    `_apply_accepted`'s mirror, and the same three claims backwards: the
    bytes are out of the file, Home Assistant read the file again, and the
    entity has left Core. Any of them failing puts the file back and
    reloads again, so a removal that could not be honoured leaves nothing
    half done.

    A function rather than a block inside the Remove route because the
    rehearsal removes what it planted through it: a second implementation
    of taking an automation out is a second chance to leave one behind.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    written = await asyncio.to_thread(automation_writer.remove, entry_id)
    if written.get("missing"):
        # The entry is not in the file: somebody deleted it by hand, and
        # there is nothing to splice, nothing to reload and nothing to put
        # back. Reporting that as a failure would leave an intent card on
        # the tab with no way to end it — Remove is its only ending — so
        # "already gone" IS the removal having happened.
        return None, ""
    if not written.get("ok"):
        return None, str(written.get("error")
                         or "brAIn could not edit automations.yaml")
    failure = ""
    try:
        await ha_data.call_core_service("automation", "reload")
    except Exception as exc:  # noqa: BLE001
        failure = f"Home Assistant would not reload its automations: {exc}"
    if not failure and entity_id:
        try:
            if not await _wait_for_gone(entity_id):
                failure = (f"{entity_id} is still in Home Assistant after "
                           "the reload, so the automation was not really "
                           "removed")
        except Exception as exc:  # noqa: BLE001
            failure = f"brAIn could not check whether it went: {exc}"
    if not failure:
        return written, ""

    reverted = await asyncio.to_thread(unfix.take_back, written, failure)
    try:
        await ha_data.call_core_service("automation", "reload")
    except Exception as exc:  # noqa: BLE001 — the file is back; a second
        # failed reload is a log line.
        log.warning("could not reload after putting it back: %s", exc)
    if not reverted.get("ok"):
        failure += (" — and putting automations.yaml back failed: "
                    f"{reverted.get('error')}")
    return None, failure


async def h_intent_remove(request: web.Request) -> web.Response:
    payload, status = await _remove_intent(int(request.match_info["ts"]))
    return web.json_response(payload, status=status)


async def _remove_intent(ts: int) -> tuple[dict, int]:
    """Take a one-off back out of `automations.yaml`. `(payload, status)`.

    The only press that removes an automation, and the reason nothing
    removes one on its own: an automation that vanished from somebody's
    file while they were not looking is a file they cannot trust. So a
    fired intent sits on the tab saying it fired until this is pressed,
    and an intent that never fired is offered the same press with a
    different sentence.

    The same four claims the accept path makes, in reverse: the entry is
    spliced out, Home Assistant reloads, the entity is gone, and only
    then does the row leave the list. Any of them failing puts the file
    back and answers 409 with the sentence.
    """
    row = await asyncio.to_thread(intents.get, ts)
    if row is None:
        return {"error": "that one-off is not on the list"}, 404

    written = None
    if row.get("status") != "refused" and row.get("automation_id"):
        # The entity Core registered for the id brAIn wrote, when the
        # registry will say: a row armed before that was read back carries
        # a guessed id, and waiting for a guess to go is waiting on a name
        # that may belong to something else.
        real, _looked = await _registry_entity_id(row["automation_id"])
        written, failure = await _remove_automation(
            row["automation_id"], real or row.get("entity_id") or "")
        if failure:
            return {"error": failure,
                    **await asyncio.to_thread(_proposals_payload)}, 409
        # And its registry entry, which the file outlives. Not a failure of
        # the removal when it cannot be done — the automation is gone and
        # the row may go — but said in the log, because the orphan it
        # leaves is one `dev.restored` will report.
        why = await _drop_registry_entry(row["automation_id"])
        if why:
            log.warning("one-off %s removed, but %s", ts, why)

    dropped = await asyncio.to_thread(intents.drop, ts)
    payload = {"removed": bool(dropped),
               **await asyncio.to_thread(_proposals_payload)}
    if dropped:
        # The same toast-and-token contract every press that takes a row
        # away owes, and this one reaches /config as well.
        payload["undo"] = undo_store.record(
            "intent", intent=dropped, written=written)
    return payload, 200


def routes(app: web.Application) -> None:
    # Before the {ts} pattern, which would otherwise swallow it.
    app.router.add_get("/api/proposals", h_proposals)
    app.router.add_get("/api/playbook/{ts}/rehearsal", h_playbook_rehearsal)
    app.router.add_post("/api/proposal/{ts}/trial", h_proposal_trial)
    app.router.add_post("/api/intent/{ts}/remove", h_intent_remove)
    app.router.add_get("/api/scenes/areas", h_scene_areas)
    app.router.add_post("/api/scenes/design", h_scene_design)
    app.router.add_post("/api/proposal/{ts}/{verb}", h_proposal_decide)
