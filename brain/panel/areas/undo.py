"""Undo, muting a producer, and snoozing."""
from __future__ import annotations

import asyncio
import logging
import re
import time

from aiohttp import web

import cases
import conversations
import corrections
import facts_store
import findings_store
import hypotheses
import intents
import knowledge_store
import morph_bridge
import mute_offer
import mutes
import people
import proposals
import rule_record
import settings_store
import shadow
import todo_store
import undo_store
import unfix

import areas.chat_context as chat_context_area
import areas.checks as checks_area
import areas.devloop_house as devloop_house_area
import areas.findings as findings_area
import areas.knowledge as knowledge_area
import areas.leave_out as leave_out_area
import areas.notes as notes_area
import areas.notify_learn as notify_learn_area
import areas.proposing as proposing_area
import areas.replies as replies_area
import areas.scheduled as scheduled_area
import areas.status as status_area
import areas.todo as todo_area
from areas.common import _json_body, person_only

log = logging.getLogger("brain")


async def _replay_config(session, config: dict, start: float, end: float,
                         tz) -> dict:
    """Replay one automation over recorded history. One implementation.

    Both doors read this — the Replay button and the habit miner offering
    a proposal — because "how often would this have fired" asked two ways
    is two answers waiting to disagree, exactly as `brain findings` goes
    through the API rather than the store files.

    A refusal comes back as a payload (`refused`, and the reason in
    words), never as an exception to the caller and never as an empty
    result: *"it would never have fired"* and *"brAIn cannot replay
    this"* are different answers, and only one of them is about the
    automation.
    """
    try:
        watched = sorted(shadow.entities_watched(config))
        shadow.check_replayable(config)
    except shadow.Refused as exc:
        return {"error": str(exc), "refused": True}
    if len(watched) > shadow.MAX_ENTITIES:
        return {"error": f"this reads {len(watched)} entities, more than a "
                         "replay can honestly rebuild", "refused": True}

    history = {}
    if watched:
        # shadow's own fetch, never ha_data.get_history: that one
        # downsamples into hourly buckets, which throws away the very
        # edges a replay counts.
        history = await shadow.fetch_history(session, watched, start, end)
    try:
        return await asyncio.to_thread(
            shadow.replay, config, history, start, end, tz)
    except shadow.Refused as exc:
        return {"error": str(exc), "refused": True}


async def h_undo(request: web.Request) -> web.Response:
    """Put back what the last press took away.

    Everything reversed here happened within the last few minutes and has
    not been consolidated yet, which is what makes it reversible: the memory
    line is still a line in the inbox, the settled key is still only
    suppressing future runs, and the row's id is still free. Once a
    consolidation has run the fact is in the document and this stops being
    able to help — which is why the token expires, rather than pretending.

    Not offered for Fix it: that starts a Claude run against the actual
    house, and an "undo" that only took the card back would be a lie about
    what it undid. Not offered for Remind me later either — it did not take
    anything away, and it already has "Bring it back now".
    """
    person_only(request)
    entry = undo_store.take(request.match_info["token"])
    if entry is None:
        raise web.HTTPNotFound(text="that's expired — nothing to undo")
    return web.json_response(await _apply_undo(entry))


async def _apply_undo(entry: dict) -> dict:
    """Reverse one taken undo token. `h_undo`'s body, lifted so Morph's Undo
    (`_apply_morph_request`) reverses a press through the same code as the
    toast's, `_end_finding`'s rule."""
    if entry["kind"] == "conversation":
        # A deleted conversation is a file in the trash, and putting it
        # back is a move — none of the findings machinery below applies.
        restored = await asyncio.to_thread(
            conversations.restore_deleted, entry)
        return ({"undone": restored,
                                  "restored_conversation": entry["id"]})

    if entry["kind"] == "profile":
        await asyncio.to_thread(
            chat_context_area._people_change, lambda d: people.restore_person(
                d, entry["person"], entry["profile"]))
        return {"undone": True, "restored_profile": entry["person"]}

    if entry["kind"] == "automation":
        # An accepted proposal is the only undo that reaches outside the
        # panel's own stores, so it reverses in the same order it was
        # made and in reverse: the file first, then the reload, then the
        # row. Putting the proposal back while the automation is still
        # running would offer somebody a change their house is already
        # making.
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

        written = entry.get("written") or {}
        reverted = await asyncio.to_thread(unfix.put_back, written)
        reloaded = True
        domain, service = written.get("reload") or ("automation", "reload")
        try:
            await ha_data.call_core_service(domain, service)
        except Exception as exc:  # noqa: BLE001 — the file is back either
            # way, and saying which half failed is the point.
            reloaded = False
            log.warning("could not reload after undoing an accept: %s", exc)
        # An automation the accept APPENDED leaves a registry entry behind
        # once the file is back, which Core keeps as a restored orphan
        # under the very entity id the next accept of the same thing would
        # want. An edit put somebody's own automation back, whose entry is
        # theirs and stays.
        if (reverted.get("ok") and reloaded
                and written.get("target", "automations") == "automations"
                and not (entry.get("proposal") or {}).get("edits")):
            why = await proposing_area._drop_registry_entry(
                str(written.get("automation_id") or ""))
            if why:
                log.warning("accept undone, but %s", why)

        def put_back() -> tuple[bool, dict]:
            if not reverted.get("ok"):
                # The automation is still there, so the yes still stands.
                return False, proposing_area._proposals_payload()
            restored = proposals.reopen(entry["proposal"]) is not None
            if entry.get("fact"):
                knowledge_area._unqueue_fact(entry["fact_source"], entry["fact"])
            return restored, proposing_area._proposals_payload()

        restored, payload = await asyncio.to_thread(put_back)
        payload["undone"] = bool(restored and reverted.get("ok") and reloaded)
        payload["reverted"] = bool(reverted.get("ok"))
        payload["reloaded"] = reloaded
        payload["restored_proposal"] = restored
        if not reverted.get("ok"):
            payload["error"] = reverted.get("error")
        elif not reloaded:
            payload["error"] = ("automations.yaml is back as it was, but "
                                "Home Assistant would not reload it — the "
                                "automation is still running until it does")
        elif not restored:
            payload["error"] = ("automations.yaml is back as it was, but "
                                "the proposal could not be put back on the "
                                "list")
        return payload

    if entry["kind"] == "intent":
        # The mirror of an accept's undo: the file first, then the reload,
        # then the row. Putting the card back while the automation is
        # still gone would offer somebody a Remove for something that has
        # already been removed.
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

        written = entry.get("written") or {}
        reverted = {"ok": True}
        reloaded = True
        if written:
            reverted = await asyncio.to_thread(unfix.put_back, written)
            try:
                await ha_data.call_core_service("automation", "reload")
            except Exception as exc:  # noqa: BLE001
                reloaded = False
                log.warning("could not reload after undoing a remove: %s", exc)
        restored = bool(reverted.get("ok")) and await asyncio.to_thread(
            intents.restore, entry["intent"])
        scheduled_area.ROWS["at"] = 0.0     # it is waiting again
        payload = await asyncio.to_thread(proposing_area._proposals_payload)
        payload["undone"] = bool(restored and reverted.get("ok") and reloaded)
        payload["reverted"] = bool(reverted.get("ok"))
        payload["reloaded"] = reloaded
        if not reverted.get("ok"):
            payload["error"] = reverted.get("error")
        elif not reloaded:
            payload["error"] = ("automations.yaml is back as it was, but "
                                "Home Assistant would not reload it")
        elif not restored:
            payload["error"] = ("the automation is back, but the one-off "
                                "could not be put back on the list")
        return payload

    if entry["kind"] == "verify_lines":
        restored, payload = await asyncio.to_thread(devloop_house_area._verify_undo_lines, entry)
        payload["undone"] = restored
        return payload

    if entry["kind"] in ("finding_todo", "todo_done", "todo_removed"):
        restored, payload = await asyncio.to_thread(_undo_todo, entry)
        payload["undone"] = restored
        if not restored:
            payload["error"] = "that has already moved on — nothing to put back"
        return payload

    if entry["kind"] == "conversations":
        # A batch delete's Undo: every row goes back, each by the same move
        # the single restore makes. Partial success is reported as such —
        # "undone" only when the whole batch made it, because "Put back"
        # over a half-restored list is a lie about the other half.
        def restore_all() -> int:
            return sum(1 for e in entry["entries"]
                       if conversations.restore_deleted(e))
        count = await asyncio.to_thread(restore_all)
        return ({
            "undone": count == len(entry["entries"]),
            "restored_conversation": count > 0,
            "restored_count": count,
            "restore_total": len(entry["entries"]),
        })

    if entry["kind"] == "note":
        try:
            note = await asyncio.to_thread(notes_area.put_back, entry["id"], removed=True)
        except OSError as exc:
            return {"undone": False, "error": f"the note could not be put back: {exc}"}
        return {"undone": note is not None, "restored_note": True,
                **({} if note else {"error": "that note is already back"})}

    if entry["kind"] == "left_out":
        return await leave_out_area.undo(entry)

    restored, payload = await asyncio.to_thread(_undo_finding, entry)
    payload["undone"] = restored
    return payload


def _tell_morph(finding: dict) -> None:
    """A suggestion of Morph's is back on the list: Morph acted on its ending
    (`findings._end_morph_case`), and has to know that it is asked again."""
    if finding.get("source") == findings_store.MORPH_SOURCE:
        morph_bridge.note_ended(str(finding.get("morph_key") or ""), "undone")


def _undo_todo(entry: dict) -> tuple[bool, dict]:
    """Reverse a press on the to-do list. Module-level, `_undo_finding`'s rule.

    Three presses, and each one is reversed as a whole or not at all —
    half of any of them is worse than none. Accepting a finding put a row
    away and an item up, so its undo takes the item down and the row back;
    completing wrote a fact and an upgraded ledger entry, so its undo puts
    the item back on the list, drops the queued fact and restates the entry
    as `accepted`; dropping released a suppression, so its undo re-settles.
    """
    kind = entry["kind"]
    item = entry.get("item") or {}
    restored = False

    if kind == "finding_todo":
        # The item first: if it has already been ticked off or dropped,
        # putting the finding row back would be the same work twice.
        # A move that joined an item already on the list takes only its
        # own report back out of it; the item was somebody's before.
        # A report the item already held changed nothing on the list, so
        # its Undo puts the row back and leaves the key with the item, as
        # it was before the press. A move whose item upkeep has since
        # folded into another comes out of that one (`unmerge`'s key).
        held = item.get("merged") == "held"
        if held:
            gone = True
        elif item.get("merged"):
            gone = todo_store.unmerge(item.get("id") or 0,
                                      entry.get("key") or "") is not None
        else:
            gone = (todo_store.remove(item.get("id") or 0) is not None
                    or (bool(entry.get("key")) and todo_store.unmerge(
                        item.get("id") or 0, entry["key"]) is not None))
        restored = gone and findings_store.restore(entry["finding"]) is not None
        if restored and entry.get("key") and not held:
            findings_store.unsettle(entry["key"])
        if restored:
            _tell_morph(entry["finding"])
    elif kind == "todo_done":
        restored = todo_store.reopen(item.get("id") or 0) is not None
        if restored:
            findings_store.accept_chore(item)
    elif kind == "todo_removed":
        restored = todo_store.restore(item) is not None
        if restored:
            findings_store.accept_chore(item)

    # The memory line has not been consolidated — the token is younger than
    # any pass — so it comes out of the inbox the way a queued fact does.
    if restored and entry.get("fact"):
        knowledge_area._unqueue_fact(entry["fact_source"], entry["fact"])
    payload = todo_area._todo_payload()
    payload["findings"] = findings_store.listing()["findings"]
    return restored, payload


def _undo_finding(entry: dict) -> tuple[bool, dict]:
    """Reverse an ending: the row, the settled key and the memory line.

    Module-level rather than a closure inside the route for the same
    reason `_end_finding` is: the deep doctor drives this to prove an undo
    round-trips, and a second implementation of putting a row back would
    be exactly the thing worth catching rather than the thing catching it.
    """
    if entry["kind"] == "finding" and entry.get("snoozed"):
        # A "for now" Wrong left the row on the list, asleep.
        restored = findings_store.snooze(
            int((entry.get("finding") or {}).get("ts") or 0), 0) is not None
        return restored, findings_area._findings_payload()
    if entry["kind"] == "finding":
        # The row may have been re-reported in the meantime, in which
        # case the list already holds a newer version of it and putting
        # this one back would throw away whatever has happened since.
        restored = findings_store.restore(entry["finding"]) is not None
        if restored:
            _tell_morph(entry["finding"])
        if entry.get("key"):
            findings_store.unsettle(entry["key"])
        # And the rule, which is the effect that reaches code: a Wrong on
        # a check's row muted that check for that entity, and an Undo that
        # left it would put the card back under a rule that will never let
        # the same report through again. A token minted before the ids
        # rode on it finds the rule by the report it was written about.
        if "exception" in entry:
            facts_store.forget_ids(entry.get("exception") or [])
        # Every rule carrying the report's key, too: the correction pass
        # (`corrections.apply_plan`) may have added a lifetime or a
        # whole-entity rule after this token was minted, and an Undo that
        # took back the press's rule and left the pass's would be the
        # "half of any of them is worse than none" the toast promises not
        # to do. And a question offering to widen it asks about nothing.
        if entry.get("key"):
            facts_store.forget_exceptions(entry["key"])
            for text_key in corrections.withdraw(entry["key"]):
                replies_area._drop_offer_case(text_key)
    else:
        restored = hypotheses.reopen(entry["ts"]) is not None
        # A rejected guess also went into the ask-history as a dead end.
        # Leaving that behind would put the claim back on the list and
        # make it un-proposable for ever after.
        for q in knowledge_store.list_questions():
            if (entry.get("question")
                    and knowledge_store.normalize(q["text"])
                    == knowledge_store.normalize(entry["question"])):
                knowledge_store.remove_question(q["ts"])
    # The memory line has not been consolidated (the token is younger
    # than any pass), so it is still a line in the inbox and comes out
    # the same way a queued fact does from the Memory tab — and out of
    # the facts store, which read it within the minute.
    if entry.get("fact"):
        knowledge_area._unqueue_fact(entry["fact_source"], entry["fact"])
    # A Yes to a notification suggestion took a clause with it.
    notify_learn_area._notify_learn_undo(entry)
    notify_learn_area._mute_offer_undo(entry)
    devloop_house_area._devloop_verify_undo(entry)
    return restored, findings_area._findings_payload()


async def h_finding_unsettle(request: web.Request) -> web.Response:
    """Let brAIn raise an answered problem again.

    The row is long gone, so there is nothing to put back — what this undoes
    is the suppression, and the next analysis is free to find it again if it
    is still there. That is the honest version of "I changed my mind": if it
    really has stopped being true, nothing comes back.
    """
    body = await _json_body(request)
    key = str((body or {}).get("key") or "").strip()
    if not key:
        raise web.HTTPBadRequest(text="which one?")
    # A check stood down for one thing by several Wrongs is one History row
    # (`today._stood_down`), and its Restore releases every one of them:
    # releasing one left the rest standing the check down.
    more = (body or {}).get("keys")
    keys = [key] + [str(k).strip() for k in (
        more if isinstance(more, list) else [])[:50]
        if isinstance(k, str) and str(k).strip() and str(k).strip() != key]

    def undo() -> tuple[bool, dict]:
        done = False
        for one in keys:
            ok = findings_store.unsettle(one)
            # The rule goes with the wording. "Let brAIn raise it again" on
            # a report somebody once marked Wrong released the key and left
            # the `exception:` fact standing the check down for that
            # entity, so the one press whose whole meaning is "tell me
            # about this again" could never bring the report back for the
            # four checks that read exceptions. Counted as an answer either
            # way: a rule with no ledger entry (the key aged out) is still
            # a rule to release.
            forgot = facts_store.forget_exceptions(one)
            done = done or ok or forgot > 0
        return done, findings_area._findings_payload()

    ok, payload = await asyncio.to_thread(undo)
    if not ok:
        raise web.HTTPNotFound(text="nothing settled under that")
    return web.json_response(payload)


# "Remind me later" in the words people actually use. The list is short on
# purpose: this is a snooze, not a calendar.
SNOOZE_CHOICES = {
    "hour": 3600,
    "tomorrow": 86400,
    "week": 7 * 86400,
    "month": 30 * 86400,
}


def _mute_records() -> dict[str, dict]:
    """What each muted rule has done since it was muted (`mutes.records`). A
    mute from before that record is dated by the Yes that gave it, where a
    question did."""
    asked = mute_offer.load()
    dates = {s: r.get("answered_at") for s, r in asked.items()
             if isinstance(r, dict) and r.get("answer") == "accepted"}
    return mutes.records(settings_store.load().get("muted_sources") or [],
                         dates=dates)


def _unmute_source(source: str) -> None:
    """Let a rule report again. Its record is kept for an Undo."""
    current = settings_store.load().get("muted_sources") or []
    settings_store.save({"muted_sources": [s for s in current if s != source]})
    question = mutes.lifted(source)
    if question:
        findings_store.remove(question)


def _mute_source(source: str, why: str = "",
                 asked_by_brain: bool = False) -> list[dict]:
    """Stop a producer's findings, and take what it has already filed off
    the list. One implementation for the two presses that do it (the
    scorecard's button and the Wrong form's box), and the half `triage.
    gate` cannot do for itself: the gate drops what arrives from now on,
    this clears what is already there. Nothing is settled and nothing
    goes into memory — a mute is about the RULE and not about the house."""
    current = settings_store.load().get("muted_sources") or []
    if source not in current:
        settings_store.save({"muted_sources": [*current, source]})
        mutes.given(source, by=status_area._presser_name(), why=why,
                    why_by=status_area._note_by(),
                    asked_by_brain=asked_by_brain)
    # Before the rows go: they are where a non-check producer's title is.
    title = findings_store.source_titles().get(source)
    if title:
        findings_area.MUTED_TITLES[source] = title
    return findings_store.clear_source(source)


# What a producer id looks like: `check:dev.frozen`, `custom-1788980390`,
# `user-1789499215`, `fix`. Anything else off the wire names nothing and
# is refused rather than written into the settings and the log.
_SOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")


def _source_of(body: dict) -> str:
    source = str((body or {}).get("source") or "").strip()
    if not _SOURCE_RE.match(source):
        raise web.HTTPBadRequest(text="which producer? `source` names it")
    return source


def _refuse_unmutable(source: str) -> None:
    """`cases.UNMUTABLE_SOURCES` is refused at the route as well as left off
    the ⋯, because a panel served before this release still offers the
    press — and pressing it deleted every open Resident case, a safety
    case included, while muting nothing that was ever read."""
    if source in cases.UNMUTABLE_SOURCES:
        raise web.HTTPConflict(
            text="That is not a rule brAIn can stop raising. Use Not a "
                 "problem on the card, and say why — that is what it "
                 "learns from.")


async def h_findings_mute(request: web.Request) -> web.Response:
    """"Stop raising these": a producer the homeowner has had enough of.

    A rule wrong about this house — a scorecard reading 0 confirmed against
    6 marked Wrong — used to have exactly one answer, Wrong one row at a
    time, which settles one wording and leaves the next pass to make the
    same mistake in new words. This is the press for the rule itself. It
    takes the producer's open rows off the list and answers with how many,
    because a press that removed six cards has to say so. A person's press,
    as `h_findings_unmute` and `h_findings_hold` are.
    """
    person_only(request)
    body = await _json_body(request)
    source = _source_of(body)
    _refuse_unmutable(source)
    why = str((body or {}).get("note") or "").strip()[:findings_store.MAX_NOTE]

    def apply() -> dict:
        taken = _mute_source(source, why)
        # `muted` is the payload's list of producers; the flag is `ok`.
        return {"ok": True, "cleared": len(taken), **findings_area._findings_payload()}
    payload = await asyncio.to_thread(apply)
    # `_source_of` has already refused anything that is not a producer id;
    # the line breaks are stripped again here because this string arrived
    # off the wire and a log line is where a scanner (rightly) looks.
    log.info("muted %s (%d row(s) taken off the list)",
             source.replace("\r", "").replace("\n", ""), payload["cleared"])
    return web.json_response(payload)


async def h_findings_unmute(request: web.Request) -> web.Response:
    """"Raise these again": stops the mute and nothing more. Nothing comes
    back until the producer reports it on its next pass — `unsettle`'s
    rule, for its reason: what was on the list is not necessarily still
    true of the house."""
    person_only(request)
    source = _source_of(await _json_body(request))

    def apply() -> dict:
        _unmute_source(source)
        return {"ok": True, **findings_area._findings_payload()}
    return web.json_response(await asyncio.to_thread(apply))


async def h_findings_hold(request: web.Request) -> web.Response:
    """POST {source, held}: the household's say over a rule held by its own
    record (1577). ``held: false`` is "Let it report": the hold lifts at
    the rule's Wrong count now, and the next Wrong holds it again
    (`rule_record.lifted`); ``held: true`` takes that back. Only a rule
    brAIn may quiet at all (`rule_record.quietable`); nothing is muted,
    settled or brought back by it."""
    person_only(request)
    body = await _json_body(request)
    source = _source_of(body)
    if not rule_record.quietable(source):
        raise web.HTTPConflict(text="brAIn never holds that one back")
    held = (body or {}).get("held")
    if not isinstance(held, bool):
        raise web.HTTPBadRequest(text="say whether to hold it, as {held: "
                                      "true} or {held: false}")

    def apply() -> dict:
        lifted = dict(settings_store.holds_lifted())
        if held:
            lifted.pop(source, None)
        else:
            row = next((r for r in findings_store.scorecard()
                        if r.get("source") == source), None)
            lifted[source] = int((row or {}).get("wrong") or 0)
        settings_store.save({"holds_lifted": lifted})
        return {"ok": True, **findings_area._findings_payload()}
    try:
        payload = await asyncio.to_thread(apply)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    log.info("%s the record hold on %s at the owner's press",
             "put back" if held else "lifted",
             source.replace("\r", "").replace("\n", ""))
    return web.json_response(payload)


async def h_finding_advice(request: web.Request) -> web.Response:
    """Replace what a finding says to do with what the conversation reached.

    The chat's door onto "What you'd need to do" — the `advice` kind an
    `offer_resolutions` call may carry. Not an ending: the row stays
    exactly where it is with a better sentence on it, and the press is
    the consent, exactly as it is for the three endings beside it. No
    undo token, because nothing was taken away.
    """
    finding = checks_area._finding_or_404(request)
    body = await _json_body(request)
    fix = str((body or {}).get("fix") or "").strip()
    if not fix:
        raise web.HTTPBadRequest(text="`fix` is the sentence to put on the card")

    def apply() -> dict:
        row = findings_store.set_fix(finding["ts"], fix, "chat")
        if row is None:
            raise web.HTTPConflict(text="that finding has gone from the list")
        return {"advised": True, **findings_area._findings_payload()}
    return web.json_response(await asyncio.to_thread(apply))


async def h_finding_snooze(request: web.Request) -> web.Response:
    """Take a finding off the list for a while — without settling it.

    Kept apart from the ignore verb on purpose. Dismissing is permanent and
    is fed back into every future analysis so the same non-problem is never
    raised again; using that for "not right now" would quietly throw away a
    real problem you meant to come back to.
    """
    finding = checks_area._finding_or_404(request)
    findings_area._refuse_persons_answer(finding)
    body = await _json_body(request)
    choice = str((body or {}).get("for") or "tomorrow")
    if choice == "now":
        until = 0                      # bring it back immediately
    elif choice in SNOOZE_CHOICES:
        until = int(time.time()) + SNOOZE_CHOICES[choice]
    else:
        raise web.HTTPBadRequest(
            text=f"snooze for one of: now, {', '.join(SNOOZE_CHOICES)}")

    def settle() -> dict:
        findings_store.snooze(finding["ts"], until)
        return findings_area._findings_payload()

    return web.json_response(await asyncio.to_thread(settle))


def routes(app: web.Application) -> None:
    app.router.add_post("/api/finding/{ts}/snooze", h_finding_snooze)
    # Not an ending either: the chat's sentence onto the card. Before the
    # {verb} catch-all for snooze's reason.
    app.router.add_post("/api/finding/{ts}/advice", h_finding_advice)
    # The producer, not the row. Registered before /api/finding/{ts}/…
    # only for tidiness; the path does not collide.
    app.router.add_post("/api/findings/mute", h_findings_mute)
    app.router.add_post("/api/findings/unmute", h_findings_unmute)
    app.router.add_post("/api/findings/hold", h_findings_hold)
    app.router.add_post("/api/findings/unsettle", h_finding_unsettle)
    app.router.add_post("/api/undo/{token}", h_undo)
