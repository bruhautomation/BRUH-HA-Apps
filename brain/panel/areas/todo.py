"""The to-do list: work you have accepted, and checking a finding again."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import capture
import cases
import checks
import chore_clear
import chore_devices
import decision_trail
import facts_store
import findings_store
import healing
import known_from
import left_out
import note_author
import old_statistics
import older_words
import todo_store
import triage
import undo_store

import areas.checks as checks_area
import areas.findings as findings_area
import areas.fixes as fixes_area
import areas.jobs as jobs
import areas.look_context as look_context_area
import areas.notify_learn as notify_learn_area
import areas.resident_look as resident_look_area
import areas.signals_in as signals_in_area
import areas.status as status_area
from areas.options import log_safe
from areas.common import _NAMES, _json_body, _submit_memory
from areas.jobs import CHECKS_STATE

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# The to-do list — work you have accepted, and the card it came from
# ---------------------------------------------------------------------------
#
# Every ending a finding had was a decision made on the spot. The one thing
# people actually say most often — *yes, that is real, I will do it* — had
# nowhere to go, so a battery that needed replacing stayed on the Findings
# tab as an open question until somebody got round to it, and a list of
# decisions waiting on you filled up with chores instead.
#
# Moving one here is that ending. Three things happen and they are the same
# three every ending does, with one deliberately missing:
#
#   * the row is deleted     — it is not a decision any more
#   * the key is settled     — as `accepted`, so nothing re-raises it while
#                              it sits on To Do
#   * the fact is NOT written — because none is true yet. `done` on this
#                              tab writes the line `done` on the Findings
#                              tab would have, at the moment it becomes true
#
# and a fourth that only this ending does: the card's evidence is copied
# onto an item, because the row it came from is about to stop existing.


def _about(ledger: dict | None = None):
    """What `todo_store` asks which devices an item is about."""
    return chore_devices.About(dict(_NAMES), ledger)


def look_again() -> bool:
    """Each open item's quiet devices as the event bus has them now."""
    bus = jobs.EVENT_BUS
    up = float((bus.stats() if bus else {}).get("connected_since") or 0)
    live = findings_store.LIVE_STATES
    return todo_store.look_again(lambda item: chore_devices.look(item, live, up))


def upkeep() -> None:
    """The list's housekeeping on the tick, with a line on the trail for each
    item that became part of another."""
    device_of = {eid: str(row.get("device")) for eid, row in _NAMES.items()
                 if isinstance(row, dict) and row.get("device")}
    ledger = {str(e.get("key") or ""): e for e in findings_store.settled_listing()
              if e.get("kind") == "accepted"}
    done = todo_store.upkeep(
        None, device_of, {k: e["items"] for k, e in ledger.items() if e.get("items")},
        _about(ledger) if device_of else None)
    for one, into in done["joined"]:
        _note_joined(one, into)
    look_again()


def _note_joined(one: dict, into: dict) -> None:
    decision_trail.note(
        "chore_joined", one.get("entity_id") or into["entity_id"],
        "it is about a device another To Do item is already about: "
        f"“{findings_store.todo_item_text(into)}”. Open that item to make it "
        "its own again",
        check=str(one.get("source") or "").removeprefix("check:"),
        text=str(one.get("text") or ""))


def _todo_payload() -> dict:
    """What To Do reads, and the only thing it reads.

    Each open item carries `snoozed_until` off the cases' snooze sidecar
    (key `t:<id>`), because Snooze on a list item is the case verb and the
    list has to know which of its items are asleep — a snoozed chore that
    stayed on To Do would read as a press that did nothing."""
    try:
        look_again()
    except Exception as exc:  # noqa: BLE001 — the last pass's word stands
        log.debug("could not look at the To Do devices again: %s", exc)
    payload = todo_store.listing()
    for rows in ("items", "done"):
        payload[rows] = [older_words.todo(i) for i in payload.get(rows) or []]
    notify_learn_area._name_producers(payload.get("items"))
    notify_learn_area._name_producers(payload.get("done"))
    try:
        asleep = cases.snoozes()
    except Exception:  # noqa: BLE001 — nothing snoozed shows the item
        asleep = {}
    now = time.time()
    for item in payload.get("items") or []:
        for row in item.get("also") or []:
            row.pop("was", None)
        until = int(asleep.get(f"t:{item.get('id')}", 0) or 0)
        item["snoozed_until"] = until if until > now else 0
        # What the card shows: one headline and one line, nothing said
        # twice (`findings_store.todo_item_parts`, #879).
        item["headline"], item["line"] = findings_store.todo_item_parts(item)
    return payload


async def h_todo(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_todo_payload))


async def h_todo_add(request: web.Request) -> web.Response:
    """Put something on the list by hand.

    A list that only holds what brAIn noticed is not a list of what needs
    doing — it is a queue of brAIn's opinions — so this takes a plain
    sentence and nothing else is required. It settles no key and carries
    none, which is what `origin` records: there is no report behind it to
    suppress, and dropping it later releases nothing.
    """
    body = await _json_body(request)
    text = str((body or {}).get("text") or "").strip()
    if not text:
        raise web.HTTPBadRequest(text="what needs doing?")
    detail = str((body or {}).get("detail") or "").strip()
    severity = str((body or {}).get("severity") or "warning")
    if severity not in todo_store.SEVERITIES:
        severity = "warning"

    def write() -> tuple[dict | None, dict]:
        item = todo_store.add(text, detail=detail, severity=severity,
                              origin="hand")
        return item, _todo_payload()

    item, payload = await asyncio.to_thread(write)
    if item is None:
        raise web.HTTPConflict(
            text=f"the list is full — {todo_store.MAX_OPEN} is the cap, and "
                 "making room would mean dropping something you put there")
    payload["added"] = item
    return web.json_response(payload)


def _todo_or_404(request: web.Request) -> dict:
    try:
        item_id = int(request.match_info["id"])
    except (TypeError, ValueError):
        raise web.HTTPNotFound(text="no such item") from None
    item = todo_store.get(item_id)
    if item is None:
        raise web.HTTPNotFound(text="no such item")
    return item


async def h_finding_todo(request: web.Request) -> web.Response:
    """Accept a finding as work: off the list, onto the list.

    A separate handler rather than a row in the generic verb table because
    it does one thing the table cannot express — it has to create the item
    BEFORE the row is deleted, since the row is where the evidence is. If
    the item cannot be created nothing is settled and nothing is deleted,
    because a finding that vanished into a list that refused it is the one
    outcome with no way back.
    """
    finding = checks_area._finding_or_404(request)
    body = await _json_body(request)
    note = str((body or {}).get("note") or "").strip()[:findings_store.MAX_NOTE]
    # The step, if the caller has a better one than the producer's. A
    # resolution pressed in the chat does: "replace the CR2032 behind the
    # garage sensor" is what the conversation worked out, where `fix` is
    # whatever the check could say without looking. The item still carries
    # the finding's own text, because that is what the chore is ABOUT.
    fix = str((body or {}).get("fix") or "").strip()[:findings_store.MAX_NOTE]
    return web.json_response(await _move_finding_to_todo(finding, note, fix))


def _todo_worse(finding: dict) -> dict | None:
    """The reading that ends the hold a To Do item keeps on its entity's
    reports (#1864), or None: a battery's level falling to the check's own
    "clearly worse" line (`_WORSE_BELOW`), read off the producer (the
    battery check) or the entity's class (a battery reading any producer
    reported). Until then every report about it is the chore said again,
    so it does not come back at a slightly lower reading; below it, it is
    a card again (`todo_store.wake_worse`)."""
    eid = str(finding.get("entity_id") or "")
    if "." not in eid:
        return None
    source = str(finding.get("source") or "")
    below = findings_area._WORSE_BELOW.get(source)
    if below is None and str((_NAMES.get(eid) or {}).get("class") or "") \
            == "battery":
        below = findings_area._WORSE_BELOW["check:dev.battery_low"]
    return {"entity": eid, "below": below} if below is not None else None


async def _move_finding_to_todo(finding: dict, note: str = "",
                                fix: str = "") -> dict:
    """Accept a finding as work, wherever the press came from.

    `_end_finding`'s rule one ending over: the tab's ＋ To-do and a case's
    *Do it* on a problem are the same three things — the item created, the
    row deleted, the key settled as `accepted` — and a second copy would be
    the same press teaching brAIn two different things depending on which
    screen it was given on.
    """
    findings_area._refuse_persons_answer(finding, findings_area.FINDING_VERBS["todo"])
    key = findings_store.normalize(finding["text"])
    # The item's headline is the finding's own To Do words where its
    # producer wrote them ("Replace the battery in the hallway motion
    # sensor."), else its claim, with the thing's name in front when they do
    # not name it (`findings_store.todo_parts`, #879); the claim also rides
    # as `claim`, which is what the settled ledger's entry is still called
    # when the chore is done. A line its producer wrote is kept with it, and
    # so are the words something stood in for, where no fix says the job
    # (#2958); any other is read off the fix whenever the card is shown.
    sentence, line = findings_store.todo_parts(
        {**finding, "fix": fix, "todo_text": "", "todo_line": ""}
        if fix else finding)
    sentence = sentence or finding["text"]
    todo_line = "" if fix else findings_store.clean_todo_line(
        finding.get("todo_line") or ("" if finding.get("fix") else line))

    # What an automation's dead trigger is about is the devices that no longer
    # start it, which its evidence names.
    things = [str(ev.get("entity") or "") for ev in finding.get("evidence") or ()
              if isinstance(ev, dict) and ev.get("entity")] \
        if finding.get("source") == f"check:{chore_clear.TRIGGER}" else []

    def place() -> dict | None:
        # The other items' reports, and this one, whose answer is not kept yet.
        ledger = {str(e.get("key") or ""): e for e in findings_store.settled_listing()}
        return todo_store.add(
            sentence,
            todo_line=todo_line,
            claim=finding["text"],
            from_case=f"f:{int(finding['ts'])}",
            detail=finding.get("detail") or "",
            fix=fix or finding.get("fix") or "",
            entity_id=finding.get("entity_id") or "",
            severity=finding.get("severity") or "warning",
            origin="finding",
            source=finding.get("source") or "",
            source_title=finding.get("source_title") or "",
            finding_key=key,
            run_id=finding.get("run_id") or "",
            looked_into=known_from.looked_into(finding),
            gone=bool(findings_store._reported_missing(finding)),
            # A report about a moment lapses with it, and one about a
            # device that already has a chore joins that chore (#1824).
            valid_until=findings_store.clean_valid_until(
                finding.get("valid_until"))
            or findings_store.clean_valid_until(finding.get("event_ends")),
            device=findings_store.todo_device(
                {"items": things} if things else finding, _NAMES),
            things=things, about=_about({**ledger, key: finding}),
            worse=_todo_worse(finding),
            device_of={eid: str(row.get("device"))
                       for eid, row in _NAMES.items()
                       if isinstance(row, dict) and row.get("device")})

    item = await asyncio.to_thread(place)
    if item is None:
        raise web.HTTPConflict(
            text=f"the to-do list is full — {todo_store.MAX_OPEN} is the cap. "
                 "The finding is untouched.")

    if item.get("merged") is True:
        _note_joined({**finding, "text": sentence}, item)
    payload, _fact = await findings_area._end_finding(finding, findings_area.FINDING_VERBS["todo"], note)
    payload["todo"] = todo_store.counts()
    payload["added"] = item
    # One token reverses both halves, because half of this undone is worse
    # than none of it: the row back with the item still there is the same
    # chore twice, and the item gone with the row still settled is work
    # that has silently disappeared.
    payload["undo"] = undo_store.record(
        "finding_todo", finding=finding, key=key, item=item, fact="",
        fact_source="homeowner")
    return payload


async def h_todo_done(request: web.Request) -> web.Response:
    """Tick one off — and write the fact the move deliberately did not.

    This is the moment it becomes true, so this is the moment memory hears
    about it, in exactly the sentence the Findings tab's own "I fixed it"
    would have written. The ledger entry is upgraded from `accepted` to
    `fixed` in place, keyed on what the item stored rather than on a second
    derivation from a copy of the text.
    """
    item = _todo_or_404(request)
    body = await _json_body(request)
    note = str((body or {}).get("note") or "").strip()[:todo_store.MAX_NOTE]
    # Clear, on one whose device came back by itself: not somebody's Done.
    cleared = (body or {}).get("cleared") is True
    if cleared and not item.get("working_since"):
        raise web.HTTPConflict(text="It has gone quiet again, so it is still to do.")
    payload = await _finish_todo(item, note, cleared)
    if payload is None:
        raise web.HTTPNotFound(text="no such item")
    return web.json_response(payload)


async def _finish_todo(item: dict, note: str = "",
                       cleared: bool = False) -> dict | None:
    """Tick a chore off and hand back the payload with its undo.

    `_complete_todo` is the three things "done" MEANS; this is the press
    around it, shared with a chore case's *Do it* so the tab's button and
    the feed's cannot hand back different answers.
    """
    done, fact = await _complete_todo(item, note, cleared)
    if done is None:
        return None
    payload = await asyncio.to_thread(_todo_payload)
    payload["undo"] = undo_store.record(
        "todo_done", item=item, fact=fact,
        fact_source=findings_area.FINDING_VERBS["done"]["source"])
    return payload


async def _complete_todo(item: dict, note: str,
                         cleared: bool = False) -> tuple[dict | None, str]:
    """Finish a chore, wherever the press came from. One implementation.

    `_end_finding`'s rule, one store over: the tab's Done button and a tick
    in the To-do app both reach this, because "done" is three things — the
    item closed, the ledger entry upgraded from `accepted` to `fixed`, and
    the memory line the move deliberately did not write — and a second copy
    would be the same press teaching brAIn two different things depending
    on where it was made.
    """
    if cleared:
        # The device came back by itself: nobody says they fixed anything, so
        # no fact is written, and the next report about it is news. A tick on
        # the same row is a Done like any other: they may have.
        def clear() -> dict | None:
            closed = todo_store.complete(item["id"], note=todo_store.WORKING_NOTE)
            if closed:
                findings_store.lapse_chore(item)
            return closed
        return await asyncio.to_thread(clear), ""
    by = status_area._note_by()

    def finish() -> dict | None:
        closed = todo_store.complete(item["id"], note=note)
        if closed:
            for key, claim in todo_store.keys_of(item):
                findings_store.remember_answer(
                    key, claim, "fixed", note=note, said_by=by,
                    source=item.get("source", ""),
                    source_title=item.get("source_title", ""))
        return closed

    done = await asyncio.to_thread(finish)
    if done is None:
        return None, ""
    if by == note_author.BRAIN:
        note = ""   # a run's own words, kept for History and quoted nowhere
    # "Done" on somebody's word; the check that filed it says whether it
    # is. A chore it still reports goes back on the list.
    fixes_area._spawn_chore_verification(done)

    # The same sentence "I fixed it" writes on the Findings tab, because it
    # is the same claim — said later, which is the only difference the to-do
    # list makes to it.
    spec = findings_area.FINDING_VERBS["done"]
    noted = note and not facts_store.bare_acknowledgement(note)
    template = spec["noted"] if noted else spec["memory"]
    # About the report it came from (`claim`), as the Findings tab's own
    # "I fixed it" would have said it — the item's `text` is the errand.
    fact = template.format(text=item.get("claim") or item["text"], note=note,
                           date=time.strftime("%Y-%m-%d"))
    subjects = resident_look_area._finding_subjects(item)
    await _submit_memory(fact, source=spec["source"],
                         subject=subjects[0] if subjects else "",
                         run_id=str(item.get("run_id") or ""))
    if item.get("run_id"):
        await asyncio.to_thread(
            capture.add_label, item["run_id"],
            finding_key=item.get("finding_key") or "",
            verb=spec["label"], note=note)
    return done, fact


async def h_todo_reopen(request: web.Request) -> web.Response:
    """Put a finished chore back on the list.

    The one verb the Done filter carries, because a chore ticked off early
    is an ordinary mistake in a way a settled finding is not. What it does
    NOT do is take the memory line back: that was written when the thing
    was reported done, a consolidation may have filed it since, and editing
    the document is the only honest correction once it has — the same
    admission the undo token's five-minute life makes. The ledger goes back
    to `accepted`, because the work is waiting again.
    """
    item = _todo_or_404(request)

    def back() -> tuple[dict | None, dict]:
        restored = todo_store.reopen(item["id"])
        if restored:
            findings_store.accept_chore(restored)
        return restored, _todo_payload()

    restored, payload = await asyncio.to_thread(back)
    if restored is None:
        raise web.HTTPNotFound(text="no such item")
    return web.json_response(payload)


async def h_todo_delete(request: web.Request) -> web.Response:
    """Take it off the list without doing it — and put the problem back.

    Deciding not to do something is not evidence it stopped being true, so
    a moved finding's key is released and the next checks pass is free to
    file it again. That is `clear_resolved`'s own argument: if it really is
    over, nothing comes back. A hand-added item carries no key and releases
    nothing, which is the whole of what `origin` is for.
    """
    item = _todo_or_404(request)
    payload = await _drop_todo(item)
    if payload is None:
        raise web.HTTPNotFound(text="no such item")
    return web.json_response(payload)


async def h_todo_split(request: web.Request) -> web.Response:
    """Take a joined report back out into an item of its own: the undo of a
    join, for as long as the item is on the list."""
    item = _todo_or_404(request)
    key = str((await _json_body(request)).get("finding_key") or "")

    def part() -> dict | None:
        done = todo_store.split(item["id"], key)
        if done is None:
            return None
        decision_trail.note(
            "chore_joined", done[0]["entity_id"], "you made it an item of its own "
            "again", check=done[0]["source"].removeprefix("check:"),
            text=done[0]["text"])
        return _todo_payload()

    payload = await asyncio.to_thread(part)
    if payload is None:
        raise web.HTTPConflict(text="that is not part of this item any more")
    return web.json_response(payload)


async def h_todo_ignore(request: web.Request) -> web.Response:
    """Today's Ignore on a list item (`_drop_todo(ignore=True)`)."""
    item = _todo_or_404(request)
    payload = await _drop_todo(item, ignore=True)
    if payload is None:
        raise web.HTTPNotFound(text="no such item")
    return web.json_response(payload)


async def _drop_todo(item: dict, ignore: bool = False) -> dict | None:
    """Take a chore off the list undone, wherever the press came from.

    `ignore` is Today's Ignore on a list item: the report a finding moved
    here is settled as `ignored` rather than released, because "never
    raise this again" is what the word says. The undo token is the same
    either way, and its reversal writes the key back to `accepted`."""

    def drop() -> tuple[dict | None, bool, dict]:
        removed = todo_store.remove(item["id"])
        unsettled = False
        for key, claim in todo_store.keys_of(removed) if removed else []:
            if ignore:
                findings_store.remember_answer(
                    key, claim, "ignored",
                    source=removed.get("source", ""),
                    source_title=removed.get("source_title", ""))
            else:
                unsettled = findings_store.unsettle(key) or unsettled
        return removed, unsettled, _todo_payload()

    removed, unsettled, payload = await asyncio.to_thread(drop)
    if removed is None:
        return None
    payload["unsettled"] = unsettled
    payload["undo"] = undo_store.record("todo_removed", item=removed)
    return payload


# ---------------------------------------------------------------------------
# Check again — the one check that filed this row, run now
# ---------------------------------------------------------------------------
#
# Every other ending on a finding is a person saying something about their
# house: it is fixed, it is normal here, come back tomorrow. This one says
# nothing at all — it asks the producer to look again, right now.
#
# It exists because a check reads one instant. A device unavailable while
# its hub rebooted, a reading implausible while a printer was hot, an
# add-on stopped mid-update: each is a true report of a moment that has
# since passed, and the row then sits there until somebody answers a
# question about a problem that is over. The scheduled pass would clear it
# — in up to `checks_interval_hours`, which is six by default, and on a
# list you are looking at now that may as well be never.
#
# Three rules, and all three are `clear_resolved`'s, because this is that
# same rule reached by a press rather than by a timer.
#
# **Only a check may be re-run.** A finding from the analyst came out of a
# Claude run over a whole category, and "run that again" is Regenerate on
# the card — it is not free, and it would not answer this question anyway.
# The button is absent on those rows rather than failing on them.
#
# **A check that could not look clears nothing.** A skipped or raising
# check is reported as such and the row is left exactly as it was: "I
# could not look" and "it went away" are different claims and only the
# second may take a row off the list.
#
# **The whole check clears, not the row.** `clear_resolved` is given this
# check's source and the keys it still reports, so a re-run that finds two
# of its three rows gone clears both. Clearing only the row that was
# pressed would leave the other two to be pressed individually about a
# thing the same look already proved is over.
async def h_finding_elevate(request: web.Request) -> web.Response:
    """Put a held finding on the list, because a person said to.

    The one press on the Looked-at filter, and it is `unsettle`'s: it
    stops the suppression and changes nothing else. What triage said is
    kept beside the row rather than erased — it is the only evidence that
    a verdict was wrong about this house, and a verdict nothing can
    correct is a verdict nobody should trust.

    A row that is not held is a 409 naming what it is instead, because
    "already on the list" and "somebody settled it while you were
    reading" are different things and only one of them is a surprise.
    """
    ts = checks_area._finding_ts(request)
    shaped = await asyncio.to_thread(findings_store.elevate, ts)
    if shaped is None:
        raise web.HTTPConflict(
            text="That one is not being held back any more — it is either "
                 "already on the list or it has been answered.")
    return web.json_response({
        "elevated": True, **(await asyncio.to_thread(findings_area._findings_payload))})


ADDON_ROW_SOURCES = ("check:sys.addon_down", "check:addon.needed_stopped")


async def h_finding_start_addon(request: web.Request) -> web.Response:
    """Start now, on a stopped or crashed add-on's row (#1688): the add-on
    the row names, found by its own row text (`system.addon_texts`, an
    identity, never a pattern) in the Supervisor's list, started through
    the same call the overnight healing makes (`healing.perform`, which
    writes it to the action ledger first)."""
    import aiohttp  # noqa: PLC0415
    from checks import system as sys_checks  # noqa: PLC0415

    finding = checks_area._finding_or_404(request)
    if str(finding.get("source") or "") not in ADDON_ROW_SOURCES:
        raise web.HTTPBadRequest(text="This row is not about an add-on.")
    text = str(finding.get("text") or "")
    try:
        async with aiohttp.ClientSession() as session:
            listed = await checks.snapshot._supervisor_get(session, "/addons")
            addons = (listed or {}).get("addons") or []
            target = next((a for a in addons if isinstance(a, dict)
                           and text in sys_checks.addon_texts(a)), None)
            if target is None or not target.get("slug"):
                raise web.HTTPConflict(
                    text="brAIn could not find that add-on in the "
                         "Supervisor's list any more.")
            name = str(target.get("name") or target["slug"])
            ok, why = await healing.perform(session, {
                "remedy": "addon.start", "verb": "start",
                "kind": "supervisor",
                "path": f"/addons/{target['slug']}/start",
                "target": target["slug"], "label": name, "entities": [],
                "sentence": f"started the {name} add-on"})
    except web.HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — said, never a 500
        log.warning("could not start an add-on: %s", exc)
        raise web.HTTPConflict(text="The Supervisor could not be reached.")
    if not ok:
        raise web.HTTPConflict(text=f"{name} did not start: {why}")
    log.info("started the %s add-on on the household's press",
             log_safe(name))
    return web.json_response({"ok": True, "started": name})


async def h_finding_recheck(request: web.Request) -> web.Response:
    finding = checks_area._finding_or_404(request)
    return web.json_response(await _recheck_finding(finding))


def _file_one_check(check_id: str, found: list[dict], snapshot: dict
                    ) -> tuple[list[dict], list]:
    """What one check run on its own found, filed and cleared as the
    scheduled pass would: ``(created, cleared)``."""
    # New rows first, for the same reason the scheduled pass files
    # before it clears: a check looking again may find the problem has
    # moved rather than gone (the same hub, a different device), and
    # filing that in the same breath is what makes one press enough.
    created = findings_store.add_many(signals_in_area._gated(found))
    filed = look_context_area._filed_rows(found, created)
    checks.thermal.note_frost_told(filed)
    checks.registry.note_new_devices(filed)
    checks.doors.note_told(snapshot, found, filed)
    # The number in a detail is the half that is allowed to change —
    # the text is stable because the store dedupes on it — so a row
    # that is still there comes back with today's number rather than
    # the one it was filed with. Often that IS the answer.
    # Under a mute, `raised` holds the smaller card about what a mute never
    # covers, and `over` the rules whose smaller card is done.
    raised, over = triage.as_raised(found)
    findings_store.refresh_details(raised)
    left_out.settle(snapshot)
    cleared = findings_store.clear_resolved(
        {checks.source_for(check_id)},
        {findings_store.normalize(f["text"]) for f in found})
    for source in over:
        cleared = cleared + findings_store.clear_source(source)
    return created, cleared


async def _recheck_finding(finding: dict) -> dict:
    """Check again on one finding: the check that filed it runs now.

    Lifted out of the route so Morph's Check again (`_apply_morph_request`)
    is the same press, `_end_finding`'s rule. Refuses with an HTTP error in
    the sentences the route has always answered with."""
    source = str(finding.get("source") or "")
    check_id = source[6:] if source.startswith("check:") else ""
    if not check_id or checks.get_check(check_id) is None:
        # Not a check's row, or a check this build no longer ships. Both
        # are "there is nothing here to re-run", and neither is an error
        # the person can do anything about.
        raise web.HTTPBadRequest(
            text="This one did not come from a house check, so there is "
                 "nothing to run again.")
    if CHECKS_STATE["running"]:
        raise web.HTTPConflict(
            text="A checks pass is already running — this row will be "
                 "brought up to date by it.")

    if checks.is_shadow(check_id):
        # The row predates the check being moved into the shadow set. It
        # is on the tab and this cannot honestly update it: a shadow
        # check files to a different store and reaches nobody, so running
        # it would answer about a row that is not this one.
        raise web.HTTPBadRequest(
            text="That check is being trialled and no longer files here.")

    started = time.time()
    snapshot = await checks.snapshot.collect(
        started, look=source == old_statistics.SOURCE)
    result = checks.run_all(snapshot, started, only=[check_id])
    if check_id not in result["ran"]:
        # The honest answer, and the one the row is left alone for. Both
        # halves are named: the snapshot key that was missing, or the
        # exception the rule raised.
        why = (result["skipped"].get(check_id)
               or result["errors"].get(check_id) or "it could not run")
        return {"checked": False, "cleared": False, "why": why,
                **(await asyncio.to_thread(findings_area._findings_payload))}

    found = result["findings"]
    raised, _over = triage.as_raised(found)
    still = findings_store.normalize(finding.get("text", "")) in {
        findings_store.normalize(f["text"]) for f in raised}

    def apply() -> tuple[list[dict], int, dict]:
        created, cleared = _file_one_check(check_id, found, snapshot)
        # And the stamp that makes a "still there" answer survive the
        # toast. Without it the one outcome people actually get most of
        # the time — the problem is still there — left the card looking
        # exactly as it did before the press, which is what "it is an
        # invisible action" was.
        findings_store.mark_checked([f["text"] for f in found], started)
        return created, len(cleared), findings_area._findings_payload()

    created, cleared, payload = await asyncio.to_thread(apply)
    await signals_in_area._announce_direct(created)
    ids = {d["entity"] for k in ("devices", "left_out")
           for d in finding.get(k) or ()}
    aside = [] if still or not ids else [
        r for r in await asyncio.to_thread(left_out.rows) if r["entity"] in ids]
    return {
        "checked": True, "cleared": not still, "created": len(created),
        # The card went because of who was left out of it, not a recovery.
        "left_out": len(aside),
        # Everything else that check was reporting and no longer is. The
        # row pressed is not counted twice: it is already in `cleared`.
        "also_cleared": max(cleared - (0 if still else 1), 0),
        "why": "", **payload}


def routes(app: web.Application) -> None:
    # Before the {verb} catch-all: aiohttp matches in registration order,
    # and "recheck" is not an ending, so it must not fall into the table
    # of them.
    app.router.add_post("/api/finding/{ts}/recheck", h_finding_recheck)
    app.router.add_post("/api/finding/{ts}/start_addon",
                        h_finding_start_addon)
    app.router.add_post("/api/finding/{ts}/elevate", h_finding_elevate)
    # Before the generic {verb} route, like snooze and discuss: this ending
    # has to create the item before the row it reads is deleted, which the
    # verb table cannot express.
    app.router.add_post("/api/finding/{ts}/todo", h_finding_todo)
    app.router.add_get("/api/todo", h_todo)
    app.router.add_post("/api/todo", h_todo_add)
    app.router.add_post("/api/todo/{id}/done", h_todo_done)
    app.router.add_post("/api/todo/{id}/reopen", h_todo_reopen)
    app.router.add_post("/api/todo/{id}/ignore", h_todo_ignore)
    app.router.add_post("/api/todo/{id}/split", h_todo_split)
    app.router.add_delete("/api/todo/{id}", h_todo_delete)
