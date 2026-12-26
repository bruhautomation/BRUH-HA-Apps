"""Leave this one out: one device off a card that lists several.

`left_out` holds the rule and what ends it. Here are the press, the way back
and their Undo. A press writes the record and looks again with the check the
card came from, so the title, the count and the text are the check's own.
"""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import automation_writer
import checks
import corrections
import decision_trail
import facts_store
import findings_store
import left_out
import undo_store

import areas.checks as checks_area
import areas.findings as findings_area
import areas.todo as todo_area
from areas.common import _NAMES, _json_body, person_only
from areas.jobs import CHECKS_STATE
from areas.options import log_safe

log = logging.getLogger("brain")

KEPT = "brAIn always reports safety, security and protected devices"
UNREAD = ("brAIn has not read the house since it started. Try again in a few "
          "minutes.")
STILL = ("That device stays on the list: it went again since this card was "
         "written, or it is one brAIn always reports")
# How long a press waits for a pass that is already reading the house.
WAIT_S = 20
# One press at a time: each looks again at the house it left.
_LOCK = asyncio.Lock()


def _keeps(device: dict) -> bool:
    """Whether a device may not be left out: what the check said of it when
    it was filed, and the floors as they are now, asked of every entity on
    it. A card lists a device by one entity, and the protected list may name
    another. Unread is kept."""
    eid = device.get("entity")
    if device.get("keep") is True or not eid or eid not in _NAMES:
        return True
    try:
        family, classes, _device = findings_area._device_family(eid)
        protected = automation_writer.protected_patterns()
        return any(corrections.never_covered(
            e, "", device_classes=classes, protected=protected) for e in family)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the floors for %s: %s", log_safe(eid), exc)
        return True


def presses(case: dict) -> list[dict]:
    """The devices of a card about several, each with whether it has the
    press (``can``). Nothing for any other card."""
    if not left_out.offered(case):
        return []
    held = case.get("finding_status") not in findings_store.CLEARABLE
    return [{"entity": d["entity"], "name": d["name"],
             "can": not held and not _keeps(d)}
            for d in case["devices"]]


def _card(check_id: str) -> dict | None:
    """The one row such a check has on the list."""
    return next((f for f in findings_store.list_all()
                 if f.get("source") == checks.source_for(check_id)
                 and f.get("status") in findings_store.CLEARABLE), None)


def _cards(check_id: str) -> dict[str, dict | None]:
    return {c: _card(c) for c in left_out.SAME[check_id]}


async def _idle() -> None:
    until = time.monotonic() + WAIT_S
    while CHECKS_STATE["running"]:
        if time.monotonic() > until:
            raise web.HTTPConflict(
                text="brAIn is checking the house right now. Try again in a "
                     "minute.")
        await asyncio.sleep(0.5)


async def _look_again(check_id: str) -> str:
    """The cards this check's devices are on, as they are now. "" or why one
    could not be read, which the next pass puts right."""
    why = ""
    try:
        started = time.time()
        snapshot = await checks.snapshot.collect(started)
        ids = list(left_out.SAME[check_id])
        result = checks.run_all(snapshot, started, only=ids)
        for cid in ids:
            if cid not in result["ran"]:
                why = (result["skipped"].get(cid) or result["errors"].get(cid)
                       or "it could not run") if cid == check_id else why
                continue
            found = [f for f in result["findings"]
                     if f["source"] == checks.source_for(cid)]
            created, _gone = await asyncio.to_thread(
                todo_area._file_one_check, cid, found, snapshot)
            for row in created:
                await asyncio.to_thread(_shown_now, row)
    except Exception as exc:  # noqa: BLE001 — the record is written
        log.warning("could not look again after a device was left out: %s", exc)
        why = "the house could not be read"
    return why


def _shown_now(row: dict) -> None:
    """A card somebody just brought back is on the list at once: they asked
    for it, so it does not wait for a look to say whether to show it."""
    now = findings_store.get(int(row["ts"]))
    if now and now.get("status") == "triaging" and findings_store.remove(now["ts"]):
        findings_store.restore({**now, "status": "open"})


def _record(device: dict, check_id: str) -> dict:
    fact, _created = facts_store.add(
        left_out.text_of(device["name"], check_id, device["kind"]),
        subject=device["entity"], source=left_out.SOURCE, confidence=0.95,
        predicate=left_out.predicate(check_id, device["kind"]),
        brain_fact=False)
    if not fact:
        raise web.HTTPInternalServerError(text="brAIn could not write that down")
    return fact


async def _answer(check_id: str, said: str, why: str, **back) -> web.Response:
    after = await asyncio.to_thread(_cards, check_id)
    token = undo_store.record(
        "left_out", check=check_id,
        after=after, **back)
    if why:
        said += ". The card changes at the next check: brAIn could not look now"
    return web.json_response({
        "ok": True, "said": said, "undo": token, "looked": not why,
        **await asyncio.to_thread(findings_area._findings_payload)})


async def h_leave_out(request: web.Request) -> web.Response:
    """Leave one device out of the card it is on."""
    person_only(request)
    entity = str((await _json_body(request)).get("entity") or "")
    async with _LOCK:
        await _idle()
        row = checks_area._finding_or_404(request)
        if not left_out.offered(row) or row["status"] not in findings_store.CLEARABLE:
            raise web.HTTPConflict(text="this card has no device to leave out")
        check_id = row["source"].removeprefix("check:")
        device = next((d for d in row.get("devices") or ()
                       if d["entity"] == entity and entity), None)
        if device is None:
            raise web.HTTPConflict(text="that device is not on this card any more")
        if entity not in _NAMES:
            raise web.HTTPConflict(text=UNREAD)
        if await asyncio.to_thread(_keeps, device):
            raise web.HTTPConflict(text=KEPT)
        before = await asyncio.to_thread(_cards, check_id)
        fact = await asyncio.to_thread(_record, device, check_id)
        why = await _look_again(check_id)
        if not why and any(
                d["entity"] == entity for row in
                (await asyncio.to_thread(_cards, check_id)).values() if row
                for d in row.get("devices") or ()):
            # The house as it is now does not bear the press out.
            await asyncio.to_thread(facts_store.forget_ids, [fact["id"]])
            raise web.HTTPConflict(text=STILL)
        log.info("left %s out of the %s card at the owner's request",
                 log_safe(entity), check_id)
        await asyncio.to_thread(
            decision_trail.note, "exception", entity,
            "you left it out of this card until it answers again",
            check=check_id, source=row["source"], text=str(row.get("text") or ""))
        return await _answer(
            check_id, f"{device['name']} left out until it "
            + ("settles" if device["kind"] == left_out.DROPPING else "answers again"),
            why, entity=entity, forget=fact["id"], before=before)


async def h_bring_back(request: web.Request) -> web.Response:
    """List a left-out device again."""
    person_only(request)
    async with _LOCK:
        await _idle()
        wanted = request.match_info["id"]
        rec = next((r for r in await asyncio.to_thread(left_out.rows)
                    if r["id"] == wanted), None)
        fact = next((f for f in facts_store.export_rows()
                     if f.get("id") == wanted), None)
        if rec is None or fact is None:
            raise web.HTTPNotFound(text="that device is not left out any more")
        before = await asyncio.to_thread(_cards, rec["check"])
        await asyncio.to_thread(facts_store.forget, wanted)
        why = await _look_again(rec["check"])
        return await _answer(rec["check"], "Brought back", why,
                             entity=rec["entity"], fact=fact, before=before)


def _put_back(entry: dict) -> bool:
    """The record as it was before the press, and each card nobody and
    nothing has touched since. Returns whether every card was one."""
    if entry.get("forget"):
        facts_store.forget_ids([entry["forget"]])
    fact = entry.get("fact")
    if fact:
        facts_store.add(fact["text"], subject=fact["subject"],
                        source=left_out.SOURCE, predicate=fact["predicate"],
                        confidence=fact.get("confidence"), ts=fact["ts"],
                        brain_fact=False)
    whole = True
    for check_id, row in entry["before"].items():
        now = _card(check_id)
        if now != entry["after"].get(check_id):
            # Answered, put off, filed again or refreshed since: it stays,
            # and the check brings its words up to date.
            whole = False
            continue
        if now is not None:
            findings_store.remove(now["ts"])
        if row is not None:
            whole = findings_store.restore(row) is not None and whole
    return whole


async def undo(entry: dict) -> dict:
    async with _LOCK:
        restored = await asyncio.to_thread(_put_back, entry)
        # Somebody left another out since: the card as it was would list it.
        out = {d["id"] for row in entry["before"].values() if row
               for d in row.get("left_out") or ()}
        live = {r["id"] for r in await asyncio.to_thread(left_out.rows)
                if r["check"] in left_out.SAME[entry["check"]]}
        if not restored or live != out:
            why = await _look_again(entry["check"])
            now = await asyncio.to_thread(_cards, entry["check"])
            # The record is undone; a card not read now follows at the next
            # check. A card somebody ended since stays ended.
            restored = restored or bool(why) or any(
                d["entity"] == entry["entity"] for row in now.values() if row
                for d in row.get("left_out" if entry.get("fact") else "devices") or ())
    payload = await asyncio.to_thread(findings_area._findings_payload)
    payload["undone"] = restored
    return payload


def routes(app: web.Application) -> None:
    # Before the {verb} catch-all in `findings`, by its place in the list.
    app.router.add_post("/api/finding/{ts}/leave_out", h_leave_out)
    app.router.add_post("/api/left_out/{id}/bring_back", h_bring_back)
