"""What Home Assistant's own surfaces asked for: phone buttons, Repairs, the To-do list."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import answers as answers_mod
import appliances
import cases
import chat_session
import checks
import conversation_digest
import conversations
import corrections
import finding_requests
import findings_store
import signals
import todo_store

import areas.action_gate as action_gate_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.knowledge as knowledge_area
import areas.morph as morph_area
import areas.notify as notify_area
import areas.notify_learn as notify_learn_area
import areas.replies as replies_area
import areas.signals_in as signals_in_area
import areas.timed as timed_area
import areas.todo as todo_area
from areas.common import _beat
from areas.jobs import CHECKS_STATE
from areas.options import PERSON_ONLY, log_safe

log = logging.getLogger("brain")

# Answers given somewhere else. A glob of a directory that is nearly
# always empty, often enough that ticking an item off in the To-do app
# makes it disappear from the Findings tab while you are still looking at
# your phone — a list that takes half a minute to notice is a list people
# tick twice.
REQUESTS_POLL_S = 15
REQUESTS_FIRST_DELAY_S = 20
REQUESTS_STATE: dict = {"applied": 0, "missed": 0, "last": 0.0}
# A checks pass asked for from outside the panel. `starting` is flipped
# synchronously for `start_auth_check`'s reason — `create_task` only
# schedules, so two requests in one drain would both read a guard their
# own task has not set yet — and it is a SECOND flag rather than
# `CHECKS_STATE["running"]` because `run_checks` owns that one and is also
# called by the loop, and one function setting another's guard is how the
# two callers stop agreeing about what is in flight.
CHECKS_REQUEST_STATE: dict = {"starting": False, "asked": 0, "last": 0.0}


def _needs_a_person(req: dict) -> bool:
    """Whether a request nobody signed in made (``person`` is False) asks for
    what only a person may: any answer to a question whose Yes is a person's
    (`findings._PERSONS_YES`) or writes a rule, and an Undo."""
    if req.get("person") is not False:
        return False
    if req.get("action") == "undo":
        return True
    store, key = "findings", req.get("ts")
    if req.get("kind") == finding_requests.MORPH_KIND:
        store, key = cases.split_id(req["case"]) or ("", 0)
    elif req.get("kind"):
        return False
    row = findings_store.get(key) if store == "findings" else None
    return row is not None and (
        row.get("source") in findings_area._PERSONS_YES
        or corrections.is_offer(row))


def _refuse(req: dict) -> dict:
    """The result of a request `_needs_a_person` holds back. Nothing has heard
    of it yet, so nothing is left behind."""
    REQUESTS_STATE["missed"] += 1
    REQUESTS_STATE["last"] = time.time()
    log.warning("%s %s: refused from %s — %s", log_safe(req.get("case") or "finding"),
                req.get("ts", ""), log_safe(req.get("via") or "elsewhere"), PERSON_ONLY)
    return {**{k: req[k] for k in ("kind", "ts", "case", "action", "via")
               if k in req}, "ok": False, "why": PERSON_ONLY}


async def _apply_finding_requests() -> list[dict]:
    """Drain the request drop, through the tab's own endings.

    Returns one result per request, for the log and for the tests: a
    request naming a finding that is gone is `ok: False`, which is an
    ordinary race — somebody's phone was a few seconds out of date — and
    never a reason to retry or to put the row back.

    A `checks` request is the one kind here that is not an ending, so it
    is collected rather than applied in the loop and the pass is started
    **after** every answer in the drain has landed: a pass that ran first
    would re-file what the answers in the same burst had just settled.
    """
    asked_for = await asyncio.to_thread(finding_requests.collect)
    held = await asyncio.to_thread(
        lambda: [r for r in asked_for if _needs_a_person(r)])
    requests = [r for r in asked_for if r not in held]
    # What a button on a notification answered, in the delivery ledger.
    await asyncio.to_thread(notify_learn_area._deliveries_note_requests, requests)
    # A person answered. It is the highest base weight in the signals
    # table and deliberately not hot — somebody typing an answer is not an
    # emergency — and what it must not do is sit behind a hundred sensors,
    # which is what the weight is for.
    # Morph's own suggestions are not a person answering anything, and a
    # Morph reply is offered by its words rather than by a row's id.
    signals_in_area._resident_offer_many(
        [({"action": r["action"], "note": r.get("text", ""),
           "subject": r["case"], "via": r.get("via", "morph")}
          if r.get("kind") == finding_requests.MORPH_KIND else r)
         for r in requests
         if r.get("kind") not in (finding_requests.MORPH_CASE_KIND,
                                  finding_requests.TIMED_KIND,
                                  finding_requests.NOTIFY_KIND)],
        signals.from_reply, time.time())
    out: list[dict] = [_refuse(r) for r in held]
    asked: list[dict] = []
    for req in requests:
        if req.get("kind") == finding_requests.CHECKS_KIND:
            asked.append(req)
            continue
        if req.get("kind") == "todo":
            out.append(await _apply_todo_request(req))
            continue
        if req.get("kind") == finding_requests.HYPOTHESIS_KIND:
            out.append(await _apply_hypothesis_request(req))
            continue
        if req.get("kind") == finding_requests.MORPH_KIND:
            out.append(await morph_area._apply_morph_request(req))
            continue
        if req.get("kind") == finding_requests.MORPH_CASE_KIND:
            out.append(await morph_area._apply_morph_case(req))
            continue
        if req.get("kind") == finding_requests.NOTIFY_KIND:
            out.append(await notify_area._automation_message(req))
            continue
        if req.get("kind") == finding_requests.TIMED_KIND:
            # Morph's Stop on a timed action: the panel's own Stop.
            payload, status = await timed_area._stop_timed(req["id"])
            out.append({"kind": "timed", "id": req["id"],
                        "via": req.get("via", ""), "ok": status == 200,
                        "why": str(payload.get("error") or "")})
            continue
        ts, action = req["ts"], req["action"]
        result = {"ts": ts, "action": action, "via": req.get("via", ""),
                  "ok": False, "why": "no such finding"}
        if action == "snooze":
            until = await asyncio.to_thread(_request_snooze_until, ts,
                                            req.get("hours"))
            row = await asyncio.to_thread(findings_store.snooze, ts, until)
            result["ok"] = bool(row)
        elif action == "reply":
            finding = await asyncio.to_thread(findings_store.get, ts)
            if finding:
                # Started, never awaited: a reply is a Claude run of up to
                # REPLY_TIMEOUT_S, and an ending given in the same burst —
                # or the next one, fifteen seconds on — must not wait for it.
                ok, why = replies_area._start_reply(finding, req.get("note", ""))
                result["ok"] = ok
                if not ok:
                    result["why"] = why
        elif action == "dismiss":
            # The panel's own Dismiss, from a notification or Repairs: off
            # the list and nothing recorded, so a report comes back only if
            # something reports it again.
            finding = await asyncio.to_thread(findings_store.get, ts)
            if finding:
                payload, result["why"] = await findings_area._dismiss(finding)
                result["ok"] = payload is not None
        elif action == "undo":
            # The Undo on a confirmation a reply was answered with
            # (`_reply_routes`): the toast's own token, found by the row's
            # id, so the phone's Undo puts back exactly what the tab's
            # would — the row, the settled key, the memory line and every
            # rule the correction wrote.
            ok, why = await replies_area._undo_from_phone(ts)
            result["ok"] = ok
            if not ok:
                result["why"] = why
        elif action == "todo":
            # The feed's own *Add to to-do*, from a Repairs dialog or a
            # notification button: the same move the tab makes, through
            # the same door, so the item, the settled key and the missing
            # memory line are exactly what the panel's press produces.
            finding = await asyncio.to_thread(findings_store.get, ts)
            if finding:
                try:
                    await todo_area._move_finding_to_todo(finding, req.get("note", ""))
                    result["ok"] = True
                except web.HTTPException as exc:
                    result["why"] = exc.text or "the to-do list refused it"
        else:
            finding = await asyncio.to_thread(findings_store.get, ts)
            spec = findings_area.FINDING_VERBS.get(finding_requests.verb_for(action))
            if (finding and action == "confirm" and answers_mod.as_morph_question(
                    finding).get("kind") != "question"):
                # Yes is the answer to a question; on a problem it would file
                # "Confirmed by the homeowner" over a report nobody asked
                # about. The panel only ever offers it on a question.
                spec = None
                result["why"] = "only a question can be answered yes"
            note = str(req.get("note") or "")
            if finding and spec and action == "wrong" and note.strip() \
                    and req.get("via") == "repairs":
                # The reason box on a Repairs dialog, read before it is
                # filed: "remind me tomorrow" typed there is a defer, not a
                # permanent rule (`_repairs_routes`). Unread — no
                # credential, a failed run — it is the Wrong it always was.
                routes = await replies_area._interpret(note, "repairs", case=finding)
                if routes is not None:
                    result["ok"] = await replies_area._repairs_routes(finding, note, routes)
                    spec = None
            if finding and spec:
                # No undo token: `undo_store` is the toast's, and there is
                # no toast on a lock screen. By the time somebody un-ticks
                # an item the row it stood for is already gone, so an
                # offer nothing can accept would be worse than none.
                await findings_area._end_finding(finding, spec, note)
                result["ok"] = True
        if result["ok"]:
            result["why"] = ""
            REQUESTS_STATE["applied"] += 1
        else:
            REQUESTS_STATE["missed"] += 1
        REQUESTS_STATE["last"] = time.time()
        log.info("finding %s: %s from %s%s", ts, action,
                 result["via"] or "elsewhere",
                 "" if result["ok"] else f" — {result['why']}")
        out.append(result)
    if asked:
        out.append(_start_requested_checks(asked))
    return out


def _request_snooze_until(ts: int, hours: float | None) -> int:
    """When a snooze asked for from Home Assistant should end.

    One that names its hours gets them — Repairs' "Remind me tomorrow"
    says 24 on the button. One that does not is a Dismiss, and a Dismiss
    is the feed's own press: it buys what the feed would have bought for
    this case (`cases.snooze_until`, keyed on how much it matters), so a
    phone and the panel cannot disagree about when a card comes back.
    """
    now = time.time()
    if hours:
        return int(now + float(hours) * 3600)
    case = cases.get(f"f:{int(ts)}", now)
    if case is None:
        return int(now + finding_requests.SNOOZE_DEFAULT_H * 3600)
    return cases.snooze_until(case, now)


def _start_requested_checks(asked: list[dict]) -> dict:
    """Start one pass for however many asked for it in this drain.

    **Coalescing is load-bearing rather than tidy.** The pass is started
    and not awaited — a run reads the whole house and is minutes of work,
    where this loop has to be back in fifteen seconds for the next answer
    somebody gives from their phone, which is `h_baselines_run`'s clock —
    and `create_task` only schedules, so two tasks made in one tick would
    both pass `run_checks`' own guard before either had set it.

    A pass already in flight means the request is **consumed and logged**,
    never queued: a second pass over the same house a minute later finds
    the same things, and the one running is about to answer the question
    that was asked.
    """
    via = ", ".join(sorted({r.get("via") or "elsewhere" for r in asked}))
    result = {"kind": "checks", "asked": len(asked), "via": via,
              "ok": False, "why": "a checks pass is already running"}
    CHECKS_REQUEST_STATE["asked"] += len(asked)
    CHECKS_REQUEST_STATE["last"] = time.time()
    if CHECKS_STATE["running"] or CHECKS_REQUEST_STATE["starting"]:
        log.info("checks asked for by %s — a pass is already running", via)
        REQUESTS_STATE["missed"] += 1
        return result
    CHECKS_REQUEST_STATE["starting"] = True

    async def run_it() -> None:
        try:
            await checks_area.run_checks("service")
        finally:
            CHECKS_REQUEST_STATE["starting"] = False

    asyncio.create_task(run_it())
    REQUESTS_STATE["applied"] += 1
    REQUESTS_STATE["last"] = time.time()
    log.info("running the house checks — asked for by %s", via)
    return {**result, "ok": True, "why": ""}


async def _apply_hypothesis_request(req: dict) -> dict:
    """An answer to one of brAIn's guesses, given in Home Assistant.

    Through `_answer_hypothesis`, the code the Findings tab's own Yes and
    No run, so `brain.answer_question` closes the guess exactly as a press
    would: a yes files the claim as memory, a no records the dead end and
    files the reason as a correction. A guess that is no longer open — it
    expired, or somebody answered it on the tab a moment earlier — is the
    ordinary race every request here allows for, and is dropped and
    logged rather than retried. One brAIn withdrew since is still answered:
    the integration only writes an answer to a guess that is being asked.

    The undo token `_answer_hypothesis` records is never handed to
    anybody: there is no toast on an automation, and it lapses on its own.
    """
    ts, action = req["ts"], req["action"]
    result = {"kind": finding_requests.HYPOTHESIS_KIND, "ts": ts,
              "action": action, "via": req.get("via", ""),
              "ok": False, "why": "no such open guess"}
    payload = await knowledge_area._answer_hypothesis(
        ts, action, req.get("note", ""), late=True)
    if payload is not None:
        result["ok"], result["why"] = True, ""
        REQUESTS_STATE["applied"] += 1
    else:
        REQUESTS_STATE["missed"] += 1
    REQUESTS_STATE["last"] = time.time()
    log.info("guess %s: %s from %s%s", ts, action,
             result["via"] or "elsewhere",
             "" if result["ok"] else f" — {result['why']}")
    return result


async def _apply_todo_request(req: dict) -> dict:
    """One request about the to-do list, applied through the tab's own code.

    `h_todo_done`'s three steps are not repeated here — the store, the
    ledger upgrade and the memory line are what "done" means, and a second
    implementation would be a tick in the To-do app teaching brAIn
    something different from the identical press on the tab. What is
    absent on purpose is the undo token: `undo_store` is the toast's, and
    there is no toast on a lock screen.
    """
    action = req["action"]
    result = {"kind": "todo", "id": req.get("id", 0), "action": action,
              "via": req.get("via", ""), "ok": False, "why": "no such item"}

    if action == "add":
        item = await asyncio.to_thread(
            todo_store.add, req["text"], origin="hand")
        result["ok"] = item is not None
        if item is None:
            result["why"] = "the list is full"
        else:
            result["id"] = item["id"]
    elif action == "done":
        item = await asyncio.to_thread(todo_store.get, req["id"])
        if item:
            await todo_area._complete_todo(item, req.get("note", ""))
            result["ok"] = True
    elif action == "drop":
        def drop() -> bool:
            removed = todo_store.remove(req["id"])
            for key, _claim in todo_store.keys_of(removed) if removed else []:
                findings_store.unsettle(key)
            return removed is not None

        result["ok"] = await asyncio.to_thread(drop)
    elif action == "snooze":
        # Morph's slide: the case verb `not_now` with its length named,
        # written to the cases' sidecar the To Do list already reads.
        until = int(time.time() + float(req.get("days") or 7) * 86400)
        snoozed = await asyncio.to_thread(
            cases.snooze_case, f"t:{int(req['id'])}", until)
        result["ok"] = snoozed is not None
        if snoozed is not None:
            result["snoozed_until"] = snoozed["snoozed_until"]
            await asyncio.to_thread(todo_store.publish_state, True)

    if result["ok"]:
        result["why"] = ""
        REQUESTS_STATE["applied"] += 1
    else:
        REQUESTS_STATE["missed"] += 1
    REQUESTS_STATE["last"] = time.time()
    log.info("to-do %s %s from %s%s", action, result["id"],
             result["via"] or "elsewhere",
             "" if result["ok"] else f" — {result['why']}")
    return result


# How often claimed transcripts are filed under a person's conversations in
# the terminal's own /resume (`conversations.age_background`).
TRANSCRIPTS_POLL_S = 120
TRANSCRIPTS_FIRST_DELAY_S = 30


async def _transcripts_loop():
    """Age background runs' transcripts in /config's folder, so a person's
    conversations list first in the terminal's /resume, and keep the
    recent conversations' digests read. A stat per recent file and one
    ledger read a pass, and a transcript read only when it changed."""
    await asyncio.sleep(TRANSCRIPTS_FIRST_DELAY_S)
    while True:
        _beat("transcripts")
        try:
            await asyncio.to_thread(conversations.age_background,
                                    chat_session.WORK_DIR)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("transcript ageing pass failed: %s", exc)
        await asyncio.to_thread(conversations.prune_trash)
        try:
            # Digest what changed since the last pass, so a new
            # conversation's first message finds the recent ones read.
            await asyncio.to_thread(conversation_digest.recent,
                                    chat_session.WORK_DIR)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.debug("conversation digest pass failed: %s", exc)
        await asyncio.sleep(TRANSCRIPTS_POLL_S)


async def _requests_loop():
    """Watch the drop directories. Cheap, and empty nearly every pass."""
    await asyncio.sleep(REQUESTS_FIRST_DELAY_S)
    while True:
        _beat("requests")
        try:
            await _apply_finding_requests()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("finding request pass failed: %s", exc)
        try:
            await timed_area._apply_intent_requests()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("intent request pass failed: %s", exc)
        try:
            await action_gate_area._expire_minecraft_approvals()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("Minecraft approval expiry failed: %s", exc)
        await asyncio.sleep(REQUESTS_POLL_S)


def _appliance_summary() -> dict:
    """How many machines have a measured shape, and how many are chores."""
    try:
        store = appliances.load()
    except Exception as exc:  # noqa: BLE001 — a dev checkout has no store
        return {"error": str(exc)[:120]}
    entities = store.get("entities") or {}
    named = sum(1 for shape in entities.values()
                if checks.chores.kind_of(shape.get("name") or ""))
    return {
        "built_at": store.get("built_at", 0),
        "measured": len(entities),
        "asked": store.get("asked", 0),
        # The gap between the two is the one worth reading: nine
        # profiled sensors and no chores means nothing here is named
        # like a machine somebody has to empty.
        "chore_capable": named,
        # And what the nightly cap left unread, by count and by a sample of
        # names: a washer the pass never read is a silence nothing else
        # on any surface could explain.
        "eligible": store.get("eligible", store.get("asked", 0)),
        "cut": store.get("cut_count", 0),
        "cut_sample": list(store.get("cut") or []),
    }


def _requests_diagnostics() -> dict:
    """What has come in from outside the panel, and what is stuck.

    A queue nobody can see is a queue that silently swallows: "nothing
    has been ticked this week" and "the loop died on Tuesday holding
    four answers" look identical from every other surface.
    """
    return {
        "pending": finding_requests.pending(),
        "applied": REQUESTS_STATE["applied"],
        "missed": REQUESTS_STATE["missed"],
        "last": int(REQUESTS_STATE["last"]),
        # `brain.check` and the Run-checks button land here too, and a
        # pass that was asked for and never ran leaves the same silence
        # as one nobody asked for.
        "checks_asked": CHECKS_REQUEST_STATE["asked"],
        "checks_asked_last": int(CHECKS_REQUEST_STATE["last"]),
    }
