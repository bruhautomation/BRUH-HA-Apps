"""Findings: the list, its endings, and what an ending records."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import answers as answers_mod
import automation_writer
import capture
import cases
import checks
import corrections
import decision_trail
import devloop.verify
import fact_words
import facts_store
import findings_store
import house_book
import hypotheses
import minecraft_approvals
import morph_bridge
import mute_offer
import mutes
import note_author
import notify_learn
import notify_router
import outcomes
import personality
import plain_words
import rule_record
import self_care
import sre
import textclip
import triage
import undo_store
from checks._util import ANSWERED_ONCE

import areas.action_gate as action_gate_area
import areas.cards as cards_area
import areas.case_feed as case_feed_area
import areas.checks as checks_area
import areas.devloop_house as devloop_house_area
import areas.look_context as look_context_area
import areas.morph as morph_area
import areas.notify_learn as notify_learn_area
import areas.outcomes as outcomes_area
import areas.replies as replies_area
import areas.resident_look as resident_look_area
import areas.status as status_area
import areas.stop_watching as stop_watching_area
import areas.todo as todo_area
import areas.undo as undo_area
from areas.options import log_safe
from areas.common import (
    _NAMES, _json_body, _local_now, _submit_memory, person_only,
)

log = logging.getLogger("brain")


def _findings_payload() -> dict:
    """What the Findings tab reads — and the ONLY thing it reads.

    There is one list of things waiting on a person, and this is it. A
    finding is something brAIn thinks is broken; a hypothesis is something
    it thinks is true and wants confirmed. They are different kinds of
    knowledge (see findings_store's header) and they are still stored apart,
    but they are the same *job* — a decision only the homeowner can make —
    and splitting that job across two tabs meant neither list was ever
    empty and neither badge meant "you're done".

    So the open count spans both: it is the answer to "how much is waiting
    on me", which is the only question a badge on a work list can be asked.
    """
    payload = findings_store.listing()
    notify_learn_area._name_producers(payload.get("findings"))
    # Awake only: a guess somebody dismissed is still open and is not
    # being asked. Listed here it came straight back onto the feed as a
    # loose card beside the case list that had correctly hidden it.
    open_claims = hypotheses.awake()
    payload["hypotheses"] = open_claims
    # The who-acts line for a card drawn straight off these rows (one the
    # case list does not cover): a house-book question asks for an answer,
    # anything else leads with Add to To Do; a guess asks Yes or No.
    name = personality.assistant_name()
    for row in payload.get("findings") or []:
        gap = (row.get("kind") == "question"
               and row.get("source") == answers_mod.HOUSE_BOOK_SOURCE)
        row["who"] = case_feed_area._who_for("answer" if gap else "todo", name=name)
        # A card no case covers is drawn with its own Ignore, which offers
        # the same chips a case's would (`answers.reason_chips`).
        try:
            urgent = bool(notify_router.is_urgent(row))
        except Exception:  # noqa: BLE001 — unreadable is not urgent; the
            urgent = False  # other rules still hold the chips back
        row["reason_chips"] = answers_mod.reason_chips(row, urgent)
        # ...and the words of a reply nobody read: a press of their own, or
        # already in Ignore's box (`answers.one_press`).
        row["unread_reply"] = answers_mod.unread_reply(row)
        if row["unread_reply"]:
            row["thread"] = answers_mod.shown_thread(row["thread"])
            row["one_press"] = answers_mod.one_press(
                {**row, "serious": stop_watching_area._serious(row)})
        # How soon to act (#1327), the same word a case carries.
        row["act"] = look_context_area._act_of(row, urgent)
        row["importance"] = look_context_area._importance_of(row)
    for row in open_claims:
        row["who"] = case_feed_area._who_for("yes", name=name)
    # The badge's number, its kinds and what waits beside the findings, off
    # THE queue (`areas.status._queued`) rather than this listing's own sum:
    # the tab's badge was painted from here on one poll and from
    # `/api/status` on the next, two derivations that disagreed whenever a
    # proposal or a fixed row was waiting. `counted` marks the rows here that
    # number holds as findings: a question asked through this store is told
    # in `also_waiting`, once.
    try:
        queued = status_area._queued()
    except Exception:  # noqa: BLE001 — the old sum is the floor
        payload["open"] += len(open_claims)
    else:
        payload["queue_parts"] = status_area._queue_parts(queued)
        payload["open"] = sum(payload["queue_parts"].values())
        payload["also_waiting"] = status_area._also_waiting(queued)
        mine = {row["id"] for kind in ("findings", "not_looked_at")
                for row in queued[kind]}
        for row in payload.get("findings") or []:
            row["counted"] = f"f:{row['ts']}" in mine
    payload["queue_count"] = payload["open"]
    # How right each producer has been, from the endings people gave. It
    # rides this payload rather than its own route because it is read in
    # exactly one place — a line under the filter chips — and a number
    # about the list belongs with the list.
    payload["scorecard"] = notify_learn_area._scorecard()
    # ⚙ › Diagnostics' Quiet rules (#1863): the reason the household gave
    # with its newest Wrong, beside each rule brAIn holds back or was let
    # report. Here, not on `_scorecard`'s rows, which `/api/health` also
    # carries: the household's own words stay on the panel.
    quiet = [r for r in payload["scorecard"]
             if r.get("can_lift") or r.get("lifted_words")]
    if quiet:
        try:
            said = findings_store.last_wrong_reasons(
                r.get("source") for r in quiet)
        except Exception:  # noqa: BLE001 — a line beside a row, never the read
            said = {}
        for row in quiet:
            if said.get(row.get("source")):
                row["last_reason"] = said[row["source"]]
    # The producers the homeowner has muted, named. It rides here for the
    # scorecard's reason: the one place it is read is a line under the
    # filters, beside the scorecard rows that argue for each mute.
    payload["muted"] = _muted_rows()
    return payload


# What a muted producer was called when it was muted. The press clears
# the producer's rows, which is where a non-check producer's title lived,
# so it is remembered here at the moment it is still readable. In memory
# only: after a restart the card's category or the settled ledger usually
# still names it, and the id is the fallback for the rest.
MUTED_TITLES: dict[str, str] = {}


def _muted_rows() -> list[dict]:
    """Every muted producer with a title a person would recognise.

    In order: the check catalog's own title for a check ("Sensors frozen
    on one value", never its group's "Device check" — a mute is per rule,
    and three rows reading "Device check" are three things nobody can tell
    apart); the category's title for an insight category; the title the
    producer filed under, off a live row or the settled ledger; what it was
    called when it was muted; and the id put into words when nothing knows
    better (`plain_words.producer_name`), never the bare id.
    """
    titles = findings_store.source_titles()
    out = []
    now = time.time()
    for source, rec in undo_area._mute_records().items():
        title = ""
        if source.startswith("check:"):
            spec = checks.get_check(source[6:]) or {}
            title = str(spec.get("title") or "")
        else:
            cat = cards_area.resolve_category(source) or {}
            title = str(cat.get("title") or "")
        out.append({"source": source,
                    "title": (title or titles.get(source)
                              or MUTED_TITLES.get(source)
                              or plain_words.producer_name(source)),
                    # Since when, by whom, and what it has held back.
                    "said": mutes.said(rec, now),
                    "at": 0 if rec.get("undated") else int(rec["at"])})
    return out


async def h_findings(request: web.Request) -> web.Response:
    # The scheduler owns ingestion; sweeping here too is only about latency,
    # so opening the tab right after a study session finishes doesn't wait
    # out the tick. Both are idempotent, and an empty inbox costs one glob.
    def listing() -> tuple[list[dict], dict]:
        swept = findings_store.sweep_inbox(triage.gate)
        notify_learn_area.said_now()
        return swept, _findings_payload()

    swept, payload = await asyncio.to_thread(listing)
    # Nothing is announced and nothing is triaged here. A study session's
    # finding arrives gated like any other, and the drain on the
    # scheduler's own minute is what looks at it and tells the phone — a
    # Claude run behind a tab fetch is the "refresh everything" control
    # this panel deleted, with a nicer name. The sweep stays because it
    # is only about latency: the row is in the store the moment the tab
    # is opened rather than up to a minute later.
    if swept:
        log.info("swept %d finding(s) on a tab fetch", len(swept))
    if request.query.get("spoken"):
        # A tool's reader has no page to say the assistant's name for it.
        payload = await asyncio.to_thread(
            personality.spoken_all, payload,
            (*findings_store.SPOKEN_KEYS, "reason"))
    return web.json_response(payload)


# The lifecycle buttons. Three of them END a finding, and ending one is the
# same three moves every time: write the answer into memory, remember the
# key so the analyst never raises it again, delete the row. Keeping that in
# one table means the three endings cannot drift into three behaviours.
#
# `memory` is what the home now knows, phrased as a fact rather than as an
# event on a list — `memory.md` is read by a model that has never seen this
# tab. An empty one means the answer is already in memory (the fixer wrote
# it when it made the change) and saying it twice would be the duplicate.
#
# `noted` is the same ending when the homeowner typed a reason, and it is
# deliberately not the same sentence — nor is it the same KIND of thing at
# every ending, which is why `source` is per-verb rather than "a note means
# a correction". Waving a report off is evidence that brAIn has misread the
# house, and the durable part is what they said about the house rather than
# the report; saying how you fixed something corrects nothing, and is simply
# more of the fact you were already recording.
FINDING_VERBS = {
    # "You've got this wrong", or "that's normal here" — the same ending
    # either way, because both mean *stop reporting this*. The optional note
    # is why, in the homeowner's words, and it is the half that teaches.
    "wrong": {"kind": "ignored",
              "memory": "Not a problem in this home: {text}",
              "noted": 'brAIn reported: "{text}". The homeowner says that is '
                       "not a problem here, because: {note}",
              "source": "correction",
              # What this ending means to anything counting them. `kind` is
              # what the settled ledger stores and two verbs share one, so
              # it cannot be the label: "I did it" and "Got it" are both
              # `fixed` and are different evidence about the report.
              "label": "wrong"},
    # "I already handled it myself" — the ending for anything needing hands,
    # and the one where what you did is worth more than that you did it. "I
    # fixed it" leaves brAIn knowing a problem is over; "replaced the CR2032,
    # it's a 3-monthly job on that sensor" leaves it knowing the house.
    "done": {"kind": "fixed",
             "memory": "Fixed by the homeowner on {date}: {text}",
             "noted": "Fixed by the homeowner on {date}: {text}. They said: "
                      "{note}",
             "source": "homeowner",
             # The template is the record of a chore, not a fact about the
             # house: Knowledge keeps it with the records (#1565).
             "record": True,
             "label": "done", "hint": True},
    # "I've read what brAIn changed" — the ending for an automated fix,
    # which already wrote its own memory line when it made the change.
    "ack": {"kind": "fixed", "memory": "", "label": "got_it"},
    # "Yes, that is real, and I will do it." The fourth ending, and the
    # only one that writes no memory line: "I will get to it" says nothing
    # true about the house — the battery is still flat — so the fact is
    # written when the chore is actually done and not when it is accepted.
    # The key is settled all the same, because a report you have agreed to
    # act on must not be raised at you again while it sits on To Do.
    # `h_finding_todo` is what routes here; the spec is the ending half.
    "todo": {"kind": "accepted", "memory": "", "label": "accepted"},
    # "Yes" to a question the Resident filed as a finding. The case said
    # what it would teach if the homeowner agreed (`memory_hint`), and that
    # is the line filed — `hint` says to prefer it over the template, which
    # is the fallback for a case that offered none. Settled as `accepted`:
    # agreeing the guess was right is the report being confirmed.
    "confirm": {"kind": "accepted",
                "memory": "Confirmed by the homeowner: {text}",
                "noted": "Confirmed by the homeowner: {text}. They added: "
                         "{note}",
                "source": "homeowner", "label": "accepted", "hint": True},
    # Dismiss on a question. The card closes and NOTHING is recorded as an
    # answer — no memory line (an empty `memory`), no capture label and no
    # scorecard mark (no `label`), no rule (not `ignored`). The settled key
    # under its own kind is what stops the same question being filed again.
    "not_applicable": {"kind": "not_applicable", "memory": ""},
    # Not an ending: puts a legacy row (dismissed before the ledger existed,
    # and still on disk) back on the list.
    "reopen": {"status": "open"},
}
# What it used to be called, kept because a panel served before an update
# is still open in somebody's browser and its buttons must not 404.
FINDING_VERBS["ignore"] = FINDING_VERBS["wrong"]


# The producers whose row a Wrong's reason may turn into a To Do item: a
# report about the house. A question brAIn asked, an offer, a clean-up card
# and Morph's own suggestions are answered by their own endings.
_NOT_TODO_SOURCES = frozenset({corrections.SOURCE, corrections.CLEANUP_SOURCE,
                               findings_store.MORPH_SOURCE})


async def _wrong_as_todo(finding: dict, note: str, body: dict) -> dict | None:
    """A Wrong whose reason the interpreter reads as To Do: the item made
    through `_move_finding_to_todo` and its payload, said as such; None
    leaves the Wrong to `_end_finding`. Never over a press that chose its
    own reach (Stop raising, Stop watching, the mute, a fixed reason) or a
    row that is not a report about the house."""
    if (body.get("mute") is True or stop_watching_area._chosen_rules(finding)
            or str(finding.get("kind") or "problem") != "problem"
            or str(finding.get("source") or "") in _NOT_TODO_SOURCES
            or corrections.is_offer(finding) or finding.get("asked") is True
            or note in answers_mod.REASON_CHIPS):
        return None
    routes = await replies_area._interpret(note, "repairs", case=finding)
    if not any(r.get("kind") == "case_ending" and r.get("ending") == "todo"
               for r in routes or ()):
        return None
    try:
        payload = await todo_area._move_finding_to_todo(finding, note)
    except web.HTTPException:
        return None   # a full list: the Wrong it was pressed as
    payload["said"] = ("Added to your To Do list — brAIn holds this report "
                       "there and raises it again only if it gets clearly "
                       "worse" if todo_area._todo_worse(finding) else
                       "Added to your To Do list — brAIn holds this report "
                       "there while the item is open")
    return payload


async def h_finding_verb(request: web.Request) -> web.Response:
    verb = request.match_info["verb"]
    spec = FINDING_VERBS.get(verb)
    if spec is None:
        raise web.HTTPNotFound(text="no such action")
    finding = checks_area._finding_or_404(request)
    body = await _json_body(request)
    note = str((body or {}).get("note") or "").strip()[:findings_store.MAX_NOTE]
    if (body or {}).get("mute") is True:
        person_only(request)

    if "status" in spec:
        def move() -> dict:
            findings_store.set_status(finding["ts"], spec["status"])
            return _findings_payload()

        return web.json_response(await asyncio.to_thread(move))

    if verb in ("wrong", "ignore") and note:
        # "It's already on my to-do list", "I'll do it later": a reason
        # whose ending is To Do, read by the interpreter as the Repairs
        # box's reason under "Not a problem" is (#1864). The item it makes
        # holds this report until the reading gets clearly worse; with no
        # reading (no credential, the day's cap, a failed run) the Wrong is
        # what it always was.
        moved = await _wrong_as_todo(finding, note, body or {})
        if moved is not None:
            return web.json_response(moved)
    payload, fact = await _end_finding(finding, spec, note)
    # Both endings delete the row, which is the point of them and also the
    # reason this exists: they sit next to each other and mean opposite
    # things, so a mis-tap is not hypothetical and there is nothing to put
    # back by hand.
    payload["undo"] = _ending_undo(finding, spec, fact, payload)
    # "Wrong — and stop raising these." The box on the Wrong form, for the
    # row that is the fourth of its kind: the ending above is about this
    # row, and the mute is about the rule that filed it. Only Wrong offers
    # it, because agreeing a report was real is no argument against the
    # producer. The rows it takes with it are counted, not undone: the
    # undo token above puts back THIS row, and the mute is one press on
    # the Findings tab to reverse.
    if verb in ("wrong", "ignore") and (body or {}).get("mute") is True \
            and finding.get("source") \
            and finding["source"] not in cases.UNMUTABLE_SOURCES:
        taken = await asyncio.to_thread(undo_area._mute_source, finding["source"], note)
        payload.update(await asyncio.to_thread(_findings_payload))
        payload["muted"] = _muted_rows()
        payload["also_cleared"] = len(taken)
        log.info("muted %s from a Wrong press (%d more row(s) taken off)",
                 finding["source"], len(taken))
    return web.json_response(payload)


# The questions whose Yes is a person's to give and not a session's: stopping
# or starting a rule, and a house change that waited for somebody's approval.
_PERSONS_YES = frozenset({mute_offer.SOURCE, minecraft_approvals.SOURCE})


def _refuse_persons_answer(finding: dict, spec: dict | None = None) -> None:
    """Refuse an answer that is a person's to give when it was not one who
    gave it: a Yes to one of those, and on an approval any answer at all,
    because whoever asked in the game is told it was turned down, and one put
    to sleep is dropped unanswered. The Yes to a rule brAIn offers to follow
    may come out of a conversation too. Asked before anything is written."""
    source = finding.get("source")
    accepted = (spec or {}).get("label") == "accepted"
    if source == minecraft_approvals.SOURCE or (
            accepted and source in _PERSONS_YES):
        status_area._only_a_person()
    elif accepted and corrections.is_offer(finding):
        status_area._only_in_a_conversation()


async def _end_finding(finding: dict, spec: dict, note: str, *,
                      refine: bool = True) -> tuple[dict, str]:
    """Settle a finding and record what it taught. One implementation.

    Both front doors reach this: the tab's own buttons, and a request
    dropped on the shared volume by a tick in the To-do app or a button
    on a notification. A second copy would be the same press teaching
    brAIn two different things depending on where it was made.
    """
    _refuse_persons_answer(finding, spec)
    if finding.get("source") == notify_learn.SOURCE:
        # A question about notifications: Yes adds a clause to the
        # household's sentence, and neither answer is a fact about the house.
        return await notify_learn_area._end_notify_suggestion(finding, spec, note)
    if finding.get("source") == mute_offer.SOURCE:
        # "Stop raising this rule?": Yes is the mute, No is remembered.
        return await notify_learn_area._end_mute_offer(finding, spec, note)
    if finding.get("source") == minecraft_approvals.SOURCE:
        # A house change a trusted grown-up asked for in Minecraft: Approve
        # runs exactly that call; anything else tells them it was not.
        return await action_gate_area._end_minecraft_approval(finding, spec, note)
    if finding.get("source") == self_care.SOURCE:
        # "Shall brAIn take that line out?": Yes is brAIn doing its own
        # upkeep; neither answer is a fact about the house.
        return await notify_learn_area._end_self_care(finding, spec, note)
    if finding.get("source") == devloop.verify.SOURCE:
        # "Is this fixed?": the answer goes back on the report; nothing
        # about it is a fact about the house.
        return await devloop_house_area._end_devloop_verify(finding, spec, note)
    # "Don't remind me" said again about the same check and thing: the
    # hold it asks for has already been given and lifted once, so this
    # answer stands the pair down for good (#1263, #1323). Only the household
    # asks twice: what a run closed the row with is not its answer said again.
    by = status_area._note_by()
    again = 0 if by == note_author.BRAIN else await asyncio.to_thread(
        _answered_again, finding, spec, note)
    if again and not await asyncio.to_thread(
            _stand_down_again, finding, note, again):
        again = 0
    if not again and _for_now(finding, spec, note):
        # "I need to fix this light", "unplugged for now": out of use for
        # the time a repair takes, which is a snooze, not a rule.
        return await _snooze_for_now(finding, note)
    if finding.get("source") == findings_store.MORPH_SOURCE:
        # Morph's own suggestion about its dashboard: the answer is Morph's
        # to act on (`ended_morph` in cases.json), and none of it is a fact
        # about the house.
        return await _end_morph_case(finding, spec, note)

    def settle() -> dict:
        findings_store.settle_and_clear(finding["ts"], spec["kind"], note=note,
                                        answers=again, said_by=by)
        if spec["kind"] in outcomes.WRONG_KINDS:
            outcomes_area._wrong_ends_louder(finding)
        return _findings_payload()

    payload = await asyncio.to_thread(settle)
    if by == note_author.BRAIN:
        # History says what the run wrote. Everything below teaches brAIn
        # what the household said, and the household said nothing: a question
        # the run answered has no answer to file.
        if note and finding.get("asked") is True:
            spec = {**spec, "memory": "", "hint": False}
        note = ""
    # And the label, on the capture of the run that raised it. This is the
    # one door every ending comes through — the tab's buttons, a tick in
    # the To-do app, a button on a notification — so hooking it here is
    # what makes "the ending is the label" true of the ANSWER rather than
    # of the surface it was given on. Best effort in every direction: a
    # capture that was never written, or has been pruned, simply has
    # nothing to label, and an ending must never fail because of one.
    if finding.get("run_id") and spec.get("label"):
        await asyncio.to_thread(
            capture.add_label, finding["run_id"],
            finding_key=findings_store.normalize(finding["text"]),
            verb=spec["label"], note=note)
    # A note only changes the sentence for endings that have a second one to
    # offer. "Got it" plus a comment is still "Got it": falling back to
    # `memory` is what stops a note silently costing the memory line.
    template = spec["noted"] if note and spec.get("noted") else spec["memory"]
    if again or (spec.get("kind") == "ignored"
                 and (_asks_to_stop(finding, note)
                      or _stops_advice(finding, note))):
        # An answer about being reminded, not about the house: no line.
        template = ""
    # Not to a question brAIn asked, where a plain "No" is the whole answer.
    if note and not (finding.get("asked") is True and spec.get("hint")) \
            and facts_store.bare_acknowledgement(note):
        # "That's fine", "ok": an acknowledgement, not a reason. Wrong still
        # writes its rule below (that is what stops the check), but nothing
        # is filed as a fact about the house; any other ending files the
        # sentence it would have filed with no note.
        template = "" if spec.get("kind") == "ignored" else spec["memory"]
        note = ""
    fact = ""
    subjects = resident_look_area._finding_subjects(finding)
    # An investigation's case says what it would teach if a person agreed
    # (`memory_hint`) — asked for, paid for and stored, and until now read
    # by nothing. On an ending that agrees, it is the line: a durable fact
    # about the house in the run's words, rather than the template's
    # "Fixed by the homeowner: <the card's title>".
    # A hint that only asks again states nothing (`fact_words.statement`).
    hint = fact_words.statement("", finding.get("memory_hint") or "")
    # A question that offers to WIDEN a correction (`corrections.offer_row`).
    # Yes writes the rule it offered — and that rule is the effect the undo
    # token has to carry; any other answer writes nothing at all, because
    # "Not a problem in this home: Stop flagging … for the garage?" is not
    # a fact about the house, it is a declined suggestion.
    if corrections.is_offer(finding):
        if spec.get("label") == "accepted":
            got = await asyncio.to_thread(
                corrections.accept_offer, str(finding.get("text") or ""),
                protected=automation_writer.protected_patterns(),
                device_classes=_device_family(
                    str(finding.get("entity_id") or ""))[1],
                entity_id=str(finding.get("entity_id") or ""))
            if got["ids"]:
                payload["_exception_ids"] = got["ids"]
                # A clean-up question that listed automations: Yes is also
                # the card that takes the device out of them, a finding
                # whose Fix it plans the edit for the person to approve
                # (#1264, #1315). Nothing here edits an automation.
                edit = corrections.cleanup_edit_row(got.get("offer") or {})
                if edit:
                    try:
                        await asyncio.to_thread(findings_store.add_case, edit)
                        payload = await asyncio.to_thread(_findings_payload)
                        payload["_exception_ids"] = got["ids"]
                    except Exception as exc:  # noqa: BLE001 — never the ending
                        log.debug("could not file the clean-up card: %s", exc)
            else:
                payload["correction"] = got["why"]
        else:
            template, hint = "", ""
    if spec.get("hint") and hint and finding.get("source") == house_book.SOURCE:
        # A house-book question's hint is a lead-in ("<the subject>:"),
        # not a fact, and the answer is what somebody typed: filed as
        # "<subject>: <answer>", never wrapped in the asking. An answer
        # with no words in it teaches nothing and files nothing.
        fact = house_book.answer_fact(
            hint, note)
        if fact:
            await _submit_memory(
                fact, source=spec.get("source", "homeowner"),
                subject=subjects[0] if subjects else "", subjects=subjects[1:],
                run_id=str(finding.get("run_id") or ""),
                asked=house_book.question_asked(
                    finding.get("claim") or finding["text"]),
                said_words=note)
    elif finding.get("asked") is True and note and spec.get("hint"):
        # A question brAIn asked, answered in words: the line is the
        # question and the answer, never "Confirmed by the homeowner:"
        # around a question nobody confirmed.
        fact = (f"Asked “{str(finding.get('text') or '').strip()}”, the "
                f"homeowner answered: {note}")
        await _submit_memory(
            fact, source=spec.get("source", "homeowner"),
            subject=subjects[0] if subjects else "", subjects=subjects[1:],
            run_id=str(finding.get("run_id") or ""))
    elif spec.get("hint") and hint:
        fact = hint + (f" (The homeowner added: {note})" if note else "")
        await _submit_memory(
            fact, source=spec.get("source", "homeowner"),
            subject=subjects[0] if subjects else "", subjects=subjects[1:],
            run_id=str(finding.get("run_id") or ""))
    elif template and (note or not spec.get("hint")
                       or fact_words.states(finding["text"])):
        # A Yes with no words to a question that states nothing files
        # nothing: the question is in History with its answer, and a line
        # quoting it says nothing about the house.
        claim = str(finding["text"])
        if spec.get("hint") and fact_words.asks(claim):
            # What was agreed to, never "Confirmed:" around the asking.
            claim = (fact_words.statement(claim)
                     or fact_words.said_yes(claim)).rstrip(".") + "."
            template = "{text}" + (" They added: {note}" if note else "")
        fact = template.format(text=claim, note=note,
                               date=time.strftime("%Y-%m-%d"))
        # Filed under what the finding is about, and with the run that
        # raised it. A correction tagged by scanning its sentence lands on
        # the whole house — the report is written in friendly names — and
        # the next look at that very sensor is the run least likely to be
        # shown a house-wide fact (`_finding_subjects`).
        await _submit_memory(
            fact, source=spec.get("source", "homeowner"),
            subject=subjects[0] if subjects else "", subjects=subjects[1:],
            run_id=str(finding.get("run_id") or ""),
            record=spec.get("record") is True)
    # And the rule it corrects. Wrong on a check's row is the homeowner
    # saying this rule has this entity wrong — the sensor is not stuck, it
    # is a contact on a cupboard nobody opens — and until 2.2 that landed
    # in the settled ledger as one WORDING, so the next pass made the same
    # mistake in new words. The exception is keyed on the check id and the
    # entity, and the check reads it before filing (`House.excepted`). The
    # note is the fact's text where there is one, because it is the
    # sentence a person will want to read back beside the rule it muted.
    if spec.get("kind") == "ignored":
        # A reach the person chose by pressing it ("Stop raising this about
        # <it>") is already written; this Wrong carries it for the undo and
        # writes nothing of its own, and no second look reads the words for
        # a scope or a lifetime: the press said both (#1079).
        chosen = await asyncio.to_thread(stop_watching_area._chosen_rules, finding)
        if chosen:
            payload["_exception_ids"] = chosen
            payload["said"] = _said_back(finding)
            return payload, fact
        written = await asyncio.to_thread(
            _record_condition if _is_resident_condition(finding, note)
            else _record_exception, finding, note)
        if written and not (_is_resident_condition(finding, note)
                            or _unwatchable_condition(finding, note)
                            or not _exception_rule(finding, note)[0]):
            # What the press wrote, said back in one line (#1479) — a rule,
            # never the reason kept alone (`_record_reason`).
            payload["said"] = await asyncio.to_thread(
                _said_back, finding, note)
        if written:
            # Private to the press that made it: the route turns it into
            # the undo token and takes it off the payload (`_ending_undo`).
            payload["_exception_ids"] = written
            # And a reason somebody typed gets its second look: how wide,
            # and until when (`corrections`). Started rather than awaited
            # — the press answers now with the narrow rule it always
            # wrote, and the scope lands within seconds — and skipped by a
            # caller that runs it itself and has to quote its answer back.
            if refine and note.strip() and not _one_event(finding):
                replies_area._start_correction(finding, note, written)
    return payload, fact


# The producers whose Wrong a "for now" reason turns into a snooze: a
# house check, the Resident and Morph's suggestions — every row about a
# thing in the house that is out of use for a while. A question brAIn asked
# or an offer to widen a rule is answered, not snoozed.
_FOR_NOW_SOURCES = (findings_store.RESIDENT_SOURCE, findings_store.MORPH_SOURCE)


def _for_now(finding: dict, spec: dict, note: str) -> bool:
    """A Wrong whose reason says the thing is out of use for now, or asks
    not to be reminded (`corrections.puts_off`), on a row that can sleep."""
    if spec.get("kind") != "ignored" or not str(note or "").strip():
        return False
    source = str(finding.get("source") or "")
    if not (source.startswith("check:") or source in _FOR_NOW_SOURCES):
        return False
    if corrections.is_offer(finding):
        return False
    if stop_watching_area._chosen_rules(finding):
        # The person pressed "Stop raising this about <it>" (or "Stop
        # watching <it>") with this Wrong: the reach is the press's, and the
        # words beside it are the reason, never a period to read (#1079).
        return False
    if source.split(":", 1)[-1] in ANSWERED_ONCE:
        # A standing fact about an automation (it has never fired, it has
        # been off for months) is the same fact next pass, so there is
        # nothing for a snooze to wait for: "don't remind me" on it is the
        # Wrong it was pressed as, and the ledger closes the check for that
        # automation (#768).
        return False
    if _asks_to_stop(finding, note) or _stops_advice(finding, note):
        # "Don't remind me again" about one thing: the pair rule, not a hold
        # (#1479); "for now" about a season's advice is that season.
        return False
    return corrections.puts_off(note)


def _asks_to_stop(finding: dict, note: str,
                  says=corrections.stops_telling) -> bool:
    """A Wrong on a house check's row about one thing whose reason tells
    brAIn to stop telling them about it, naming no time ("don't remind me
    again", "stop telling me about this", `corrections.stops_telling`).
    "I'm aware", "I'll deal with it" and "it's on my list" are promises or
    acknowledgements, not that instruction, and stay holds.

    It used to be a hold that lifted when the report changed or went away
    for three days, wrote no rule and covered no other entity of the
    device, so the household said it again for every sensor and every new
    wording (#1479). Now it is the Wrong it was pressed as: the rule on
    this check and this thing (`_record_exception`, which `recall` shows
    and the device's other entities read through `House._device_rule`),
    whose scope and lifetime the correction's second look then reads.
    The hold stays for words that ask for one ("until it changes",
    `corrections.until_it_changes`), and where brAIn may not quiet the
    check or the thing: a safety or security check, a critical row, a
    safety-class or protected device (`corrections.never_covered`).
    """
    source = str(finding.get("source") or "")
    if (not source.startswith("check:") or not rule_record.quietable(source)
            or str(finding.get("severity") or "") == "critical"
            or not says(note)):
        return False
    eid = str(finding.get("entity_id") or "")
    items = findings_store.clean_items(finding.get("items"))
    if not eid and not items:
        return False
    # Every thing the rule would be written on, the row's items included: a
    # row listing a lock or a smoke alarm beside an ordinary sensor is a
    # hold, never a rule on all of them.
    check_id = corrections.check_of(finding)
    return not any(_floor_covers(e, check_id) for e in [eid, *items] if e)


def _stops_advice(finding: dict, note: str) -> bool:
    """A "stop telling me" answer (`_asks_to_stop`) on a row of a check
    whose rows are advice about the whole house (its catalog's
    `house_advice`: the frost warning), filed on no entity of its own: the
    things it names are what one night put at risk, and the answer is
    about the advice. Decided from the row and the catalog; the words only
    say it is "stop telling me" (`corrections.stops_telling`)."""
    if str(finding.get("entity_id") or ""):
        return False
    check_id = corrections.check_of(finding)
    if not (checks.get_check(check_id) or {}).get("house_advice"):
        return False
    return _asks_to_stop(finding, note, corrections.stops_advice)


def _advice_resume(finding: dict, note: str):
    """The day advice somebody asked to stop (`_stops_advice`) may be given
    again: after the season it is about, or None for good
    (`corrections.advice_resume`)."""
    entry = checks.get_check(corrections.check_of(finding)) or {}
    return corrections.advice_resume(
        note, str(entry.get("advice_ends") or ""), _local_now(
            time.time()).date(), southern=corrections.house_southern())


def _floor_covers(eid: str, check_id: str) -> bool:
    """Whether no correction may be written on this entity for this check
    (`corrections.never_covered`: a lock, an alarm, a safety class on it or
    its device, a protected entity, a never-covered check). Unreadable is
    covered: the direction that keeps reporting."""
    try:
        _family, classes, _device = _device_family(eid)
        return bool(corrections.never_covered(
            eid, check_id,
            device_class=str((_NAMES.get(eid) or {}).get("class") or ""),
            protected=automation_writer.protected_patterns(),
            device_classes=classes))
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the floors for %s: %s", log_safe(eid), exc)
        return True


def _said_back(finding: dict, note: str = "") -> str:
    """The one line a Wrong that wrote a rule is answered with (#1479):
    what was understood, by the thing's name — "Got it — brAIn won't raise
    this about the hall remote again". Built by code from the rule's own reach (this
    report's check, this thing), never from the words, so it promises no
    more than was written; the correction's second look may widen it, and
    asks on the list when it would."""
    who = personality.assistant_name()
    eid = str(finding.get("entity_id") or "")
    name = str((_NAMES.get(eid) or {}).get("name") or "").strip()
    items = findings_store.clean_items(finding.get("items"))
    if note and _stops_advice(finding, note):
        # The rule `_stops_advice` wrote: the advice, for the house, and
        # until when.
        resume = _advice_resume(finding, note)
        if resume:
            return (f"Got it — {who} won't give this advice again "
                    f"{corrections.until_words(resume)}")
        return (f"Got it — {who} won't give this advice again until you "
                "turn it back on in Knowledge › Rules you set")
    if name:
        about = f" about {name}"
    elif len(items) > 1:
        about = f" about those {len(items)} things"
    else:
        about = ""
    return f"Got it — {who} won't raise this{about} again"


def _answered_again(finding: dict, spec: dict, note: str) -> int:
    """How many times this check has now been answered about this thing,
    when this answer is a "don't remind me" hold (`corrections.
    held_until_changed`) that repeats an earlier one; else 0.

    A hold lifts when the report changes, and a router whose link wobbles
    or a fact that went away for three days came back and was asked again,
    as many times as it changed (#1263). The earlier answers are the holds
    this row already woke from (`held_before`) and the Wrongs the ledger
    holds for this check on its entity (`answered_checks`): one of either,
    and this answer is the second. Never where a hold is never given (a
    safety or security check, a critical row): those are asked every time.
    """
    if spec.get("kind") != "ignored" or not _for_now(finding, spec, note):
        return 0
    source = str(finding.get("source") or "")
    if (not source.startswith("check:") or not rule_record.quietable(source)
            or str(finding.get("severity") or "") == "critical"
            or not corrections.held_until_changed(note)):
        return 0
    earlier = int(finding.get("held_before") or 0)
    eid = str(finding.get("entity_id") or "")
    if eid:
        try:
            row = (findings_store.answered_checks().get(eid) or {}).get(
                source[len("check:"):]) or {}
            earlier += int(row.get("wrong") or 0)
        except Exception as exc:  # noqa: BLE001 — unread is no earlier answer
            log.debug("could not read the answers for %s: %s",
                      log_safe(eid), exc)
    return earlier + 1 if earlier else 0


def _stand_down_again(finding: dict, note: str, answers: int) -> bool:
    """The pair's rule for an answer `_answered_again` counted: this check
    stops raising this thing (`_stop_raising`'s rule, which refuses a
    safety, security or protected thing — then False, and the answer is
    the hold it always was). A row about no one thing has no rule to
    write: the Wrong it settles as stands its words down."""
    eid = str(finding.get("entity_id") or "")
    if eid or findings_store.clean_items(finding.get("items")):
        got = stop_watching_area._stop_raising(finding, note)
        if got.get("error"):
            log.info("not standing %s down after %d answers: %s",
                     log_safe(eid), answers, got["error"])
            return False
    decision_trail.note(
        "exception", eid, f"stood down after {answers} answers asking not to "
        "be reminded", check=str(finding.get("source") or "").removeprefix(
            "check:"), source=str(finding.get("source") or ""),
        text=str(finding.get("text") or ""))
    return True


# The checks whose "I'll handle it" answer ends early when the reading falls
# to this level (clearly under the check's own 15) or the device goes quiet.
_WORSE_BELOW = {"check:dev.battery_low": 10}


def _wake_entities(finding: dict) -> list[str]:
    """The entities whose return ends a "for now" snooze: the row's own and
    every item it names that is an entity."""
    out = []
    for eid in [str(finding.get("entity_id") or "")] + list(
            findings_store.clean_items(finding.get("items"))):
        if "." in eid and " " not in eid and eid not in out:
            out.append(eid)
    return out


async def _snooze_for_now(finding: dict, note: str) -> tuple[dict, str]:
    """Wrong, read as "out of use for now": the row sleeps for the period
    the reason names (`corrections.temporary_days`) and wakes early when its
    entities report again (`findings_store.wake_returned`). No rule, no
    memory line, no label: a light somebody is repairing is not a fact
    about the house, and a rule would outlive the repair. The undo token
    wakes it (`_undo_finding`)."""
    # "Don't remind me" on a house check's card, naming no period, is a
    # HOLD (#602): the check re-reads the fact every pass, so the fact
    # changing is what ends it (`findings_store.HOLD_ABSENT_S`), never a
    # month going by — a static fact (an empty Matter setup, a short
    # camera retention, a weak router) is the same fact next month.
    # Never a rule brAIn may not quiet (a safety or security check, an
    # unmutable producer) and never a critical row — a severity that cannot
    # rise is a hold nothing ends: those keep the plain 30-day snooze.
    source = str(finding.get("source") or "")
    # Nor on words a run closed the row with: only a person asks for a hold.
    by = status_area._note_by()
    held = (by != note_author.BRAIN
            and source.startswith("check:")
            and rule_record.quietable(source)
            and str(finding.get("severity") or "") != "critical"
            and corrections.held_until_changed(note))
    # A deferral that names a time ("until tomorrow", "till spring") asks
    # for a period, and a season starts on a different day south of the
    # equator (`corrections.named_time_days`).
    days = corrections.HOLD_DAYS if held else corrections.snooze_days(
        note, southern=await asyncio.to_thread(corrections.house_southern))
    until = int(time.time() + days * 86400)
    # "Out of use for now" is over when the thing reports again; "don't
    # remind me" is over when its time is, or its report changes.
    wake = _wake_entities(finding) if corrections.temporary(note) else []
    # "It's on my list" on a card whose thing can get worse stays away for
    # its whole period, unless it does (`findings_store.wake_worse`). A
    # hold watches its reading too: with no level of its own, a reading
    # that has moved a long way is the report changing (#602).
    worse = None
    if not wake and (source in _WORSE_BELOW or held):
        entities = _wake_entities(finding)
        if entities:
            worse = {"entities": entities, "below": _WORSE_BELOW.get(source)}

    said = " ".join(str(note or "").split()) if held else ""

    def sleep() -> dict:
        findings_store.snooze(int(finding["ts"]), until, wake=wake,
                              worse=worse, hold=said)
        if said:
            # The trail says the topic is muted and by which answer.
            decision_trail.note(
                "hold", str(finding.get("entity_id") or ""),
                note_author.quoted(textclip.clip(said, 200), by),
                check=str(finding.get("source") or "").removeprefix("check:"),
                source=str(finding.get("source") or ""),
                text=str(finding.get("text") or ""))
        return _findings_payload()

    payload = await asyncio.to_thread(sleep)
    payload["_snoozed"] = until
    payload["snoozed_until"] = until
    if said:
        payload["held"] = said
    morph_area._morph_dirty()
    return payload, ""


async def _end_morph_case(finding: dict, spec: dict,
                          note: str) -> tuple[dict, str]:
    """End one of Morph's own suggestions, wherever the answer was given.

    The row is settled like any other ending — so the same suggestion is
    not filed again — and what the answer was is recorded for Morph to read
    (`morph_bridge.note_ended`, published as `ended_morph`), because brAIn
    does nothing to the dashboard itself: an accepted suggestion is Morph's
    own Tell to run. Nothing is written to memory, nothing is labelled and
    no rule is recorded: a preference about where a card sits on a page is
    Morph's to learn (its LEARNED.md), not a fact about the house.

    Dismiss on the repair of a dashboard card keeps no key: a broken card is
    a fault, and Morph files it again in a week if it is still broken.
    """
    by = status_area._note_by()
    if spec is FINDING_VERBS["todo"]:
        how = "todo"
    elif spec.get("kind") == "not_applicable":
        # Dismissed, not turned down: Morph learns from a No.
        how = "dismissed"
    elif spec.get("kind") == "ignored":
        how = "declined"
    else:
        how = "accepted"

    def settle() -> dict:
        if (how == "dismissed" and finding.get("morph_key")
                == findings_store.CARD_REPAIR_KEY):
            findings_store.remove(finding["ts"])
        elif spec.get("kind") in findings_store.SETTLE_KINDS:
            findings_store.settle_and_clear(finding["ts"], spec["kind"],
                                            note=note, said_by=by)
        morph_bridge.note_ended(str(finding.get("morph_key") or ""), how,
                                "" if by == note_author.BRAIN else note)
        return _findings_payload()

    payload = await asyncio.to_thread(settle)
    morph_area._morph_dirty()
    return payload, ""


def _ending_undo(finding: dict, spec: dict, fact: str, payload: dict) -> str:
    """The undo token for an ending, carrying every effect it had.

    The rule a Wrong press wrote is one of those effects, and the toast's
    Undo promises to put back all of them — "half of any of them is worse
    than none". A mis-tapped Wrong followed by Undo used to restore the row
    and leave the check muted for that entity until somebody found the
    rule on the Knowledge tab.
    """
    ids = payload.pop("_exception_ids", None) or []
    if payload.pop("_snoozed", None):
        # A Wrong read as "for now" put the row to sleep rather than away:
        # its undo wakes it, and has nothing else to take back.
        return undo_store.record("finding", finding=finding, snoozed=True)
    return undo_store.record(
        "finding", finding=finding,
        key=findings_store.normalize(finding["text"]),
        fact=fact, fact_source=spec.get("source", "homeowner"),
        exception=list(ids))


# Which producers' Wrong becomes a rule, and under what name. A check names
# itself; the Resident is one producer whose judgements are all its own,
# so its rule is `exception:resident` on the entities the case was about —
# what a later look at those entities is shown as "already dismissed here"
# (the reason it is retrievable by subject at all). An analyst card's row
# writes none: it names an entity it noticed on the way past rather than
# one it was asked about, and a rule on the wrong entity is worse than none.
# The overnight check's row is filed under the entity its records are about
# (`sre.subject_of`, chosen by code, never by the run), so a reason that says
# the device is finished with — "it is not in use", "we got rid of it" — is
# a rule on that device like a check's (#1264, #1315): `corrections.
# known_faulty` reads it, and with it every check that asks whether a device
# is finished with (`House.settled_device`, `answered_off`) and the overnight
# check's own mesh records (`_sre_set_aside`). Any other reason on its card
# writes no rule, as before: the ledger folds its next report on the entity.
def _exception_rule(finding: dict, note: str = "") -> tuple[str, list[str]]:
    source = str(finding.get("source") or "")
    if source.startswith("check:"):
        check_id = source[len("check:"):]
        entity_id = str(finding.get("entity_id") or "")
        subjects = [entity_id] if entity_id else []
        # A check whose row is about more than one entity (two rules
        # undoing each other) says so in its catalog entry, and the
        # exception goes under every one the row's evidence names — the
        # check asks about each, so whichever the next row is filed under,
        # the answer is read.
        if entity_id and (checks.get_check(check_id) or {}).get("except_evidence"):
            for extra in resident_look_area._finding_subjects(finding)[1:]:
                if extra not in subjects:
                    subjects.append(extra)
        # A row about several things (devices in no area, helpers nothing
        # uses, orphaned devices) names them in `items`, and a Wrong on it
        # is an answer about every one: the check asks about each before it
        # files again, so a new item is a new row and an answered one stays
        # answered.
        # Never on an item no correction may cover (a lock, a smoke alarm,
        # a protected entity listed beside ordinary things): that one goes
        # on being asked about (`_floor_covers`).
        for item in findings_store.clean_items(finding.get("items")):
            if item not in subjects and not _floor_covers(item, check_id):
                subjects.append(item)
        if note and _stops_advice(finding, note):
            # "Stop reminding me about freezing" on advice about the whole
            # house (#2485): the answer is about the advice, not about the
            # things one night named, so the rule is the check's, for the
            # house, until it is taken back in Knowledge.
            return (check_id, [f"check:{check_id}"])
        return (check_id, subjects)
    if source == findings_store.RESIDENT_SOURCE:
        return "resident", resident_look_area._finding_subjects(finding)
    entity_id = _device_answered(finding)
    if (_device_answer_source(source) and entity_id
            and corrections.gone_for_good(note)):
        # The device is finished with: the rule `known_faulty` reads for
        # every check, the overnight check's set-aside and the mesh records,
        # whichever producer's card it was said on (1582).
        return source, [entity_id]
    return "", []


def _device_answer_source(source: str) -> bool:
    """A model-written producer other than the Resident (the overnight
    check, an insight card): its Wrong writes a rule only for a reason that
    finishes the device, and its scoping is the clean-up question alone,
    never the `correct` job, whose scopes are a check's."""
    return (source == sre.SOURCE
            or (findings_store._model_written(source)
                and source != findings_store.RESIDENT_SOURCE))


def _device_answered(finding: dict) -> str:
    """The entity an answer on ``finding`` is about: its own, else the one
    its words and evidence name (`findings_store.case_subject`)."""
    return (str(finding.get("entity_id") or "")
            or findings_store.case_subject(finding))


def _is_resident_condition(finding: dict, note: str) -> bool:
    """A Wrong on a Resident case whose reason says when the thing is meant
    to act (`corrections.conditional`) — kept as a fact, not a rule."""
    return (str(finding.get("source") or "") == findings_store.RESIDENT_SOURCE
            and corrections.conditional(note))


def _record_condition(finding: dict, note: str) -> list[str]:
    """"It only turns on when…" on a Resident case: the condition, as a
    fact under the entities the case was about, and NO `exception:resident`
    — that rule silences every later look at the unit, the day the
    condition holds and it stays off included. The ids ride the undo token
    exactly as a rule's would."""
    _rule, subjects = _exception_rule(finding)
    if not subjects:
        return []
    report = str(finding.get("claim") or finding.get("text") or "")
    try:
        row, _created = facts_store.add(
            note.strip(), subject=subjects[0],
            extra_subjects=subjects[1:facts_store.MAX_SUBJECTS],
            source="correction", run_id=str(finding.get("run_id") or ""),
            confidence=0.95, about=report,
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001 — `_record_exception`'s rule
        log.debug("could not record the condition for %s: %s",
                  log_safe(subjects[0]), exc)
        return []
    return [row["id"]] if row else []


def _unwatchable_condition(finding: dict, note: str) -> bool:
    """A check's Wrong whose reason names a condition brAIn cannot watch.

    "Only unusual while the printer is idle" on a device whose job status
    brAIn reads is written as a rule and read against that status
    (`House._applies_now`). The same shape of reason about a device with no
    status, or in words that name no state, would be a rule standing the
    check down in the state the person asked to hear about too — so it is
    kept as a fact and the person is asked instead.
    """
    source = str(finding.get("source") or "")
    if not source.startswith("check:") or not corrections.conditional(note):
        return False
    if (source == "check:dev.unavailable"
            and corrections.normally_unpowered(note)):
        # "Unpowered unless we're using it": the condition names the very
        # state this check reports as the normal one, so it is the rule.
        return False
    from checks import chores as _chores  # noqa: PLC0415
    eid = str(finding.get("entity_id") or "")
    return not (_chores.report_while(note) and look_context_area._MACHINE_STATUS.get(eid))


def _ask_about_condition(finding: dict, note: str) -> list[str]:
    """The fact and the question for `_unwatchable_condition`. Returns the
    fact's id, which the undo token carries."""
    ids = _record_condition(finding, note)
    try:
        eid = str(finding.get("entity_id") or "")
        check_id = corrections.check_of(finding)
        row = corrections.condition_offer_row(
            finding, note,
            entity_name=str((_NAMES.get(eid) or {}).get("name") or ""),
            check_title=str((checks.get_check(check_id) or {}).get("title")
                            or finding.get("source_title") or ""),
            finding_key=findings_store.normalize(finding.get("text") or ""),
            about=str(finding.get("claim") or finding.get("text") or ""))
        if row:
            findings_store.add_case(row)
    except Exception as exc:  # noqa: BLE001 — `_record_exception`'s rule
        log.debug("could not ask about a condition: %s", exc)
    return ids


def _device_family(eid: str) -> tuple[list[str], set[str], str]:
    """``(entities on the device, their device classes, the device id)`` for
    one entity, off the names the last checks pass noted. Just the entity
    where it is on no device. A leak sensor's battery shares the leak
    sensor's class, so nothing wide stands it down."""
    device = str((_NAMES.get(eid) or {}).get("device") or "")
    family = [eid] + ([e for e, n in _NAMES.items()
                       if e != eid and n.get("device") == device]
                      if device else [])
    classes = {str((_NAMES.get(e) or {}).get("class") or "") for e in family}
    return family, {c for c in classes if c}, device


def _record_reason(finding: dict, note: str) -> list[str]:
    """A Wrong whose reason writes no rule (an insight card's, a fix's
    "also found", the overnight check's), about one entity: the owner's
    words kept as a correction under that entity (#1675), so `recall` for
    it returns them and the next look at it is handed them. A fact only —
    nothing is stood down by it. Never a bare acknowledgement. Returns its
    id for the undo token; never raises."""
    words = " ".join(str(note or "").split())
    source = str(finding.get("source") or "")
    if (not _device_answer_source(source) or finding.get("asked") is True
            or corrections.is_offer(finding)
            or source in (corrections.SOURCE, corrections.CLEANUP_SOURCE,
                          findings_store.MORPH_SOURCE)):
        # A question brAIn asked, an offer, a clean-up card or one of
        # Morph's suggestions: an answer to it, not a fact about a device.
        return []
    eid = _device_answered(finding)
    if (not words or "." not in eid or " " in eid
            or facts_store.bare_acknowledgement(words)):
        return []
    try:
        row, _created = facts_store.add(
            words, subject=eid, source="correction",
            run_id=str(finding.get("run_id") or ""), confidence=0.95,
            about=str(finding.get("claim") or finding.get("text") or ""),
            finding_key=findings_store.normalize(finding.get("text") or ""))
    except Exception as exc:  # noqa: BLE001 — `_record_exception`'s rule
        log.debug("could not keep the reason for %s: %s", log_safe(eid), exc)
        return []
    return [row["id"]] if row else []


def _one_event(finding: dict):
    """The reader of a reason (``one_event``) on a report of something that
    happened once (a door that opened behind a locked lock). A Wrong on it
    settles that report; the next time is a new one, so no rule is written
    unless the reader says the reason is about the thing itself. None for
    every other row."""
    return (checks.get_check(corrections.check_of(finding)) or {}).get(
        "one_event")


def _record_exception(finding: dict, note: str) -> list[str]:
    """Best effort, `file_incident`'s rule: an ending must not fail on it.

    Returns the ids of the facts it wrote, which the undo token carries.
    """
    about_the_thing = _one_event(finding)
    if about_the_thing and not about_the_thing(note):
        return []
    if _unwatchable_condition(finding, note):
        return _ask_about_condition(finding, note)
    return _record_rule(finding, note) + _record_leave_out(finding, note)


def _record_leave_out(finding: dict, note: str) -> list[str]:
    """"Ignore this sensor", "it isn't worth tracking", "not in use",
    "broken, ignore" typed with a Wrong on a report about one thing
    (#2484): the owner asking for the thing to be left out, so the rule is
    the one Stop watching writes (`exception:*`), which every check, the
    Resident and the summaries read (`corrections.known_faulty`). Read off
    the whole reason by `corrections.leaves_out`, which takes nothing else
    in it; under Stop watching's floors (`_cannot_stop_watching`: never a
    safety, security or protected device). Returns its id, or []."""
    if (not str(finding.get("entity_id") or "")
            or not corrections.leaves_out(note)):
        return []
    got = stop_watching_area._stop_watching(finding, note)
    return [got["id"]] if got.get("ok") else []


def _record_rule(finding: dict, note: str) -> list[str]:
    """`_record_exception`'s rule on the check (or the reason kept alone)."""
    rule, subjects = _exception_rule(finding, note)
    if not rule or not subjects:
        return _record_reason(finding, note)
    report = str(finding.get("claim") or finding.get("text") or "")
    text = facts_store.exception_text(report, note)
    # Advice that comes with a season is stopped for that season.
    expires = (corrections.expires_for(_advice_resume(finding, note))
               if note and _stops_advice(finding, note) else "")
    # One fact carries at most `MAX_SUBJECTS`, so a row naming more items is
    # several facts under one report key — `forget_exceptions` takes them
    # all back together.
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
                expires=expires, about=report,
                finding_key=findings_store.normalize(finding.get("text") or ""),
                # A reading check's row says what range the person was shown
                # (`checks._util.explained_range`): the rule holds while the
                # reading stays in it, and the reading leaving it is news.
                explained=findings_store.clean_explained(
                    finding.get("explained")) if rule != "resident" else None,
                # The one cause the row was about (#1664): the rule holds
                # for it alone, and another failure is news.
                # A Resident case's kind of fault is its cause: "not a
                # problem" about an odd reading is no answer about the same
                # sensor falling silent (`_settled_rule`).
                cause=(answers_mod.clean_fault(finding.get("fault"))
                       if rule == "resident" else findings_store.clean_cause(
                           finding.get("cause"))
                       if rule in checks._util.CAUSED_CHECKS else ""))
        except Exception as exc:  # noqa: BLE001
            log.debug("could not record the exception for %s: %s",
                      log_safe(chunk[0]), exc)
            continue
        if row:
            ids.append(row["id"])
    if (finding.get("entity_id")
            and answers_mod.BROKEN_CHIP in answers_mod.reason_chips(finding)
            and " ".join(str(note or "").split()) == answers_mod.BROKEN_CHIP):
        # The fixed reason "Sensor is broken" (`answers.REASON_CHIPS`): a
        # choice the card offered — a Resident case's, or a house check's
        # about one sensor (#1861) — so its answer is typed (#1656).
        got = stop_watching_area._record_device_state(finding, "broken", note)
        if got.get("ok"):
            ids.append(got["id"])
    return ids


async def _dismiss(finding: dict) -> tuple[dict | None, str]:
    """Dismiss, from any surface: `(the payload, "")`, or `(None, why)`.

    One implementation for the panel's button, a notification's, the
    Repairs dialog's and Morph's, `_end_finding`'s reason: the same press
    must mean the same thing wherever it is given. A question ends as its
    own card's Dismiss ends it (`not_applicable`): dropped with no key, it
    was filed again by the next pass, and somebody waiting in Minecraft
    heard nothing. Any other row goes with nothing recorded.
    """
    if (answers_mod.as_morph_question(finding).get("kind") == "question"
            and finding.get("status") not in ("planning", "fixing", "fixed")):
        spec = FINDING_VERBS["not_applicable"]
        payload, fact = await _end_finding(finding, spec, "")
        payload["undo"] = _ending_undo(finding, spec, fact, payload)
        return payload, ""
    ok, why = await asyncio.to_thread(_dismiss_finding, finding)
    if not ok:
        return None, why
    payload = await asyncio.to_thread(_findings_payload)
    # No key and no fact: Dismiss teaches nothing, so there is nothing to
    # unteach — only the row to put back.
    payload["undo"] = undo_store.record("finding", finding=finding,
                                        fact="", fact_source="")
    return payload, ""


def _dismiss_finding(finding: dict) -> tuple[bool, str]:
    """The row of a report goes, and nothing is recorded (`_dismiss`)."""
    if finding.get("status") in ("planning", "fixing"):
        # Taking the row away under a run that is about to write its plan
        # or its report onto it loses what the run was paid for.
        return False, ("brAIn is working on this one right now — wait for "
                       + "it to finish, then dismiss it")
    if not findings_store.remove(finding["ts"]):
        return False, "no such finding"
    if finding.get("source") == findings_store.MORPH_SOURCE:
        # Dismissed, wherever: Morph is told, `_end_morph_case`'s reason.
        morph_bridge.note_ended(str(finding.get("morph_key") or ""),
                                "dismissed")
    return True, ""


async def h_finding_delete(request: web.Request) -> web.Response:
    """Dismiss: clear it off the list because it is old or no longer
    relevant, and record nothing about it.

    No memory line, no settled key, no rule, no label on the capture — a
    card about a state that has since passed is neither right nor wrong,
    and teaching brAIn either from it would teach it something untrue. If
    the problem is still real, the next pass that sees it files it again
    (`clear_resolved`'s ending, reached by a press). The toast's Undo puts
    the row back. A question keeps its key, so it is not asked again
    (`_dismiss`).
    """
    payload, why = await _dismiss(checks_area._finding_or_404(request))
    if payload is None:
        raise web.HTTPConflict(text=why)
    return web.json_response(payload)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/findings", h_findings)
    app.router.add_post("/api/finding/{ts}/{verb}", h_finding_verb)
    app.router.add_delete("/api/finding/{ts}", h_finding_delete)
