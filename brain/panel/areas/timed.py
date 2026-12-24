"""One-off requests and timed actions: do something now, and undo it later."""
from __future__ import annotations

import asyncio
import json
import logging
import time

from aiohttp import web

import authoring
import automation_writer
import baselines
import engine
import intents
import journal
import morph_bridge
import onboarding
import plan_ops
import proposals
import routines
import run_queue
import security
import shadow
import timed_actions
import trials
import typed_fix

import areas.action_gate as action_gate_area
import areas.changes as changes_area
import areas.notify as notify_area
import areas.proposing as proposing_area
import areas.replies as replies_area
import areas.schedule as schedule_area
import areas.setup as setup_area
import areas.understanding as understanding_area
import areas.undo as undo_area
from areas.options import (
    _answer, eff_model, eff_skip_permissions, log_safe, yolo_mode,
)
from areas.common import (
    _NAMES, _beat, _claude, _findings_notify_target, _local_now,
    _submit_memory,
)
from areas.jobs import REPLAY_DAYS

log = logging.getLogger("brain")

# Where a typed sentence comes from: the ask bar, Morph's Ask line and a
# phone reply. The Respond box and `brain.intent` keep the card.
TYPED_INTENT_VIAS = ("panel", "morph", "reply")
# The prefix of a drafted rule a card offered from a request somebody made
# (an "automation_edit" card): a person's request, unlike a scheduled
# card's own suggestion ("card:").
ASKED_CARD_VIA = "asked:"


def _accepts_at_once(req: dict) -> bool:
    """Whether a drafted rule is written the moment it is drafted.

    YOLO mode: a plan is applied the moment it is written, so every rule
    a request asked for is — the ask bar, Morph, a reply, `brain.intent`
    from an automation — and only a scheduled card's own suggestion
    (``card:``), which nobody asked for, stays a card. "Let brAIn act
    without asking" without YOLO: only what a person typed. Read now,
    never from the request."""
    via = str(req.get("via") or "")
    if yolo_mode():
        return not via.startswith("card:")
    return (bool(req.get("typed"))
            and (via in TYPED_INTENT_VIAS or via.startswith(ASKED_CARD_VIA))
            and _acts_without_asking())


async def _tell_with() -> list[str]:
    """The notify actions a drafted automation may tell somebody with, the
    one brAIn itself uses first. Empty when Home Assistant did not answer."""
    chosen = _findings_notify_target()[0]
    try:
        names = [r["service"] for r in await setup_area._notify_services()]
    except Exception as exc:  # noqa: BLE001 — a smaller prompt, no more
        log.info("could not list the notify services: %s", exc)
        names = []
    if chosen and "." not in chosen:
        chosen = f"notify.{chosen}"
    return [chosen, *(n for n in names if n != chosen)] if chosen else names


async def _one_intent(req: dict, now: float) -> dict | None:
    """One sentence into one card. Returns the row it produced, or None.

    Claude writes the config once, with **reading tools only**
    (`run_analyst`, the middle of the three paths): it can search the
    house for the thing the sentence names and it cannot act on it. What
    comes back is checked by `intents.build` before it becomes anything,
    and a refusal is a row on the tab rather than a log line — somebody
    typed a sentence and is waiting for an answer, and *"brAIn will not
    do this, and here is why"* is one.
    """
    sentence = req["sentence"]
    try:
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

        orientation = await ha_data.collect_orientation(sentence)
    except Exception as exc:  # noqa: BLE001 — a map brAIn could not read
        # is a smaller prompt, never a refused sentence.
        log.info("could not orient the intent run: %s", exc)
        orientation = {}
    # One run answers both kinds of sentence. The model decides `once`
    # and the caller routes on it: a one-off is armed through `intents`
    # exactly as before, a standing rule is offered through `authoring`
    # — simulated over the month and graded against the person ledger
    # before it is a card. `authoring.SYSTEM` is the prompt because it
    # is the one that asks the question; the one-off's own prompt
    # presumed the answer.
    started = time.time()
    try:
        result = await _claude(
            engine.run_analyst,
            authoring.prompt(sentence, orientation, await _tell_with()),
            authoring.SYSTEM, eff_model(), intents.TIMEOUT_S,
            intents.MAX_TURNS, "intent", job="automation",
            schema=authoring.SCHEMA, priority=run_queue.PRESS)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": str(exc)}
    journal.record("intent", "ok" if result.get("ok") else "error",
                   ok=bool(result.get("ok")),
                   error="" if result.get("ok") else str(result.get("error")),
                   duration_s=time.time() - started)
    answer = intents.parse_answer(result.get("text") or result.get("raw") or "",
                                  result.get("data"))
    if not result.get("ok") or answer is None:
        return await asyncio.to_thread(intents.note, {
            "sentence": sentence,
            "refused": ("brAIn could not work out an automation from that "
                        "sentence: "
                        + str(result.get("error")
                              or "it did not answer with a config")[:200])},
            now)

    standing = answer.get("once") is False and not answer.get("error")
    if not standing and \
            await asyncio.to_thread(intents.armed_count) >= intents.MAX_ARMED:
        return await asyncio.to_thread(intents.note, {
            "sentence": sentence,
            "refused": (f"you already have {intents.MAX_ARMED} one-offs "
                        "waiting to happen. Remove one and ask again — a "
                        "list of things about to happen is only useful "
                        "while it is short.")}, now)

    protected = automation_writer.protected_patterns()
    builder = authoring.build if standing else intents.build
    obj = await asyncio.to_thread(
        builder, sentence, answer, int(now * 1000), protected)
    if obj.get("refused"):
        return await asyncio.to_thread(intents.note, obj, now)
    # A draft that sends an integration's own action to something that
    # integration does not control could never work (#1681): refused here,
    # with the reason, before it is a card anybody can accept.
    wrong = await proposing_area._wrong_integration(obj.get("config"))
    if wrong:
        return await asyncio.to_thread(intents.note, {
            **obj, "refused": f"brAIn will not offer this: {wrong}."}, now)
    # Who said it rides with what was said, so the automation's own
    # description can quote a person as a person and a card as a card
    # (`automation_writer.description_for`). Never part of the config, so
    # never part of what `proposals.key_for` hashes.
    for said in (obj.get("spoken"), obj.get("intent")):
        if isinstance(said, dict):
            said["via"] = str(req.get("via") or "")[:32]

    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    tz, _name = await asyncio.to_thread(baselines.house_timezone)
    try:
        async with aiohttp.ClientSession() as session:
            obj["replay"] = await undo_area._replay_config(
                session, obj["config"], now - REPLAY_DAYS * 86400, now, tz)
            if standing:
                obj["spoken"]["against_you"] = await _grade_against_you(
                    session, obj["config"], now, tz)
    except Exception as exc:  # noqa: BLE001 — the replay is the card's
        # sanity check on a trigger that has never fired, not a gate: a
        # recorder that will not answer costs the number, never the
        # sentence somebody typed.
        obj["replay"] = {"refused": True,
                         "error": f"brAIn could not replay it: {exc}"}
    if standing:
        obj["spoken"]["case"] = authoring.case_line(
            obj.get("replay"), obj["spoken"].get("against_you"), REPLAY_DAYS)
    row = await asyncio.to_thread(proposals.add, obj)
    if row is None:
        return await asyncio.to_thread(intents.note, {
            **obj, "refused": ("Needs you is full, or brAIn has "
                               "already offered this exact automation. "
                               "Answer what is on it and ask again.")}, now)
    log.info("%s proposed from %s: %s",
             "standing automation" if standing else "one-off intent",
             log_safe(req.get("via") or "the panel"), log_safe(obj["title"]))
    if standing and req.get("trial") and row.get("status") == "proposed":
        # Asked for before the card existed ("try it for a week" on the
        # onboarding screen). A trial writes nothing — it replays the week
        # and grades it — so the press that asked is all the consent it
        # needs; the accept at the end of the week is still a press.
        tried = await asyncio.to_thread(proposals.start_trial, row["ts"])
        if tried is not None:
            log.info("its trial week started, as the request asked")
            row = tried
    if row.get("status") in proposals.OPEN_STATUSES and _accepts_at_once(req):
        # A person typed it and has said brAIn may act without asking, or
        # YOLO mode is on: the card would be a second press for what they
        # already said. The ordinary accept — write, reload, verify,
        # settle, with its Undo — and on a refusal the card stays,
        # carrying why.
        payload, status = await proposing_area._decide_proposal(row["ts"], "accept")
        if status == 200 and isinstance(payload.get("proposal"), dict):
            log.info("accepted at once, as it was typed with brAIn acting "
                     "without asking")
            row = {**payload["proposal"], "accepted_at_once": True,
                   "undo": payload.get("undo")}
        else:
            log.info("could not accept it at once, so it stays a card: %s",
                     log_safe(payload.get("error") or ""))
    return row


async def _grade_against_you(session, config: dict, now: float, tz) -> dict:
    """The fortnight's firings graded against the person ledger.

    `h_simulate`'s second half, lifted so the card and the tool cannot
    disagree about what "you did the same" means: a replay over
    `authoring.GRADE_DAYS`, the history the trigger watches, and
    `trials.evaluate` over `routines.load()`'s rows. A grade that cannot
    be made is carried as a refusal, never as zeros — `trials._refused`'s
    own shape, which `authoring.case_line` reads.
    """
    start = now - authoring.GRADE_DAYS * 86400
    watched = sorted(shadow.entities_watched(config))
    history = await shadow.fetch_history(session, watched, start, now) \
        if watched else {}
    rows = (await asyncio.to_thread(routines.load)).get("rows") or []
    return await asyncio.to_thread(
        trials.evaluate, config, history, rows, start, now, tz, now)


async def _service_routes(req: dict, now: float) -> int | None:
    """`brain.intent`'s sentence, read. None: the intent path as it was.

    An automation sent it, so it is an unattended surface and answers to
    `auto_enabled` and the budget as well as a credential. A rule (one-off
    or standing) goes to `_one_intent` with the words the reader picked
    out; a fact to keep, a study and a change to an automation go where
    the ask bar sends them. Something to do on a timer is taken on only when
    a person made the call (`person`, set by the integration from the call's
    own user): sent by an automation nobody is there, so it is drafted for
    somebody to accept. A person's one-off is tried as a timer first, as the
    ask bar does, since the reader may call a plain delay either; one that
    waits for a condition is not a timer and is drafted as before. Returns
    how many routes produced something.
    """
    routes = await replies_area._interpret(req["sentence"], "service")
    if routes is None:
        return None
    done = 0
    for route in routes:
        kind, text = route["kind"], route["text"]
        started = await _start_timed(text, "service") \
            if kind in ("timed", "one_off") and req.get("person") is True \
            else None
        if started is not None:
            done += 1
            if started.get("refused"):
                # The service call returned long ago: this is the answer.
                await _timed_notice("brAIn will not do that",
                                    f"{text}: {started['refused']}")
        elif kind in ("timed", "one_off", "standing_rule"):
            if await _one_intent({**req, "sentence": text}, now):
                done += 1
            now += 0.001
        elif kind == "automation_edit":
            card_id = replies_area._new_card_id()
            done += int(schedule_area._enqueue(
                card_id, question=replies_area.AUTOMATION_EDIT_FRAME.format(text)[:500],
                asked_change="service"))
        elif kind == "remember":
            # An automation sent it, so it is not a fact a person typed and
            # is not kept the way one is (`facts_store.KEEP_SOURCES`).
            await _submit_memory(text, source="service")
            done += 1
        elif kind == "study":
            await asyncio.to_thread(onboarding.request_study, text)
            done += 1
    return done


async def _apply_intent_requests() -> int:
    """Drain the intent drop. Returns how many sentences were answered."""
    queued = await asyncio.to_thread(intents.collect)
    now = time.time()
    answered = 0
    for req in queued:
        try:
            if req.get("via") == "service":
                handled = await _service_routes(req, now)
                if handled is not None:
                    answered += handled
                    now += 0.001
                    continue
            if await _one_intent(req, now):
                answered += 1
        except Exception as exc:  # noqa: BLE001 — one bad sentence must
            # not stop the loop that answers the next one.
            log.warning("could not answer an intent: %s", exc)
        now += 0.001                 # so two in one pass get two ids
    return answered


# ---------------------------------------------------------------------------
# Timed actions: something to do now and undo later, with no automation
# ---------------------------------------------------------------------------
#
# "Water the garden for 90 minutes" is two service calls at two moments,
# asked for by somebody who is there. `timed_actions` holds the steps and
# the rules; this is the half that talks to Core: the one cheap run that
# reads the sentence, the loop that runs due steps through `typed_fix`'s
# call (the protected list and the tripwire asked again, the before-state
# read, the ledger row written under `timed`), Stop, and the file Morph
# reads.

TIMED_TICK_S = 5
TIMED_STATE: dict = {"last_tick": 0, "ran": 0, "missed": 0, "failed": 0,
                     "started": 0, "fallbacks": 0, "last_error": "",
                     "published": ""}
_TIMED_LOCK: dict = {"loop": None, "lock": None}
_TIMED_TASKS: set = set()


def _timed_lock() -> asyncio.Lock:
    """One lock per event loop: the tick and Stop must not both run the
    same step, and a lock made for another loop (a test's) cannot be
    awaited on this one."""
    loop = asyncio.get_running_loop()
    if _TIMED_LOCK["loop"] is not loop:
        _TIMED_LOCK.update(loop=loop, lock=asyncio.Lock())
    return _TIMED_LOCK["lock"]


def _timed_names() -> dict:
    return dict(_NAMES)


async def _timed_states() -> dict | None:
    """Every state, keyed by entity id, or None when Core did not answer."""
    try:
        rows = await understanding_area._fetch_states_once()
    except Exception as exc:  # noqa: BLE001 — "could not look"
        log.info("timed action: could not read the states: %s", exc)
        return None
    return {str(r.get("entity_id")): r for r in rows
            if isinstance(r, dict) and r.get("entity_id")}


def _timed_sentence(row: dict) -> str:
    """What brAIn says when it has taken a timed action on."""
    summary = timed_actions.summary(row, time.time(), _timed_names())
    first = summary["steps"][0]["does"] if summary["steps"] else ""
    when = summary["steps"][0]["at"] if summary["steps"] else 0
    said = f"brAIn will {first[:1].lower() + first[1:]}" if first else \
        "brAIn will do that"
    said += " now" if when - time.time() < 60 else f" {replies_area._when_words(when)}"
    if summary["stop_runs"] and len(summary["steps"]) > 1:
        ends = summary["steps"][-1]["at"]
        said += (f", and {summary['stop_runs'][:1].lower()}"
                 f"{summary['stop_runs'][1:]} {replies_area._when_words(ends)}")
    return said + (". It is in brAIn's settings under Scheduled events, where "
                   "you can stop it.")


async def _add_timed(task: dict) -> dict:
    refusal = await action_gate_area._ops_reach(task.get("steps") or [])
    if refusal:
        return {"refused": refusal}
    row = await asyncio.to_thread(timed_actions.add, task)
    if row is None:
        return {"refused": (f"brAIn already has {timed_actions.MAX_LIVE} "
                            "scheduled events waiting. Stop one and ask again.")}
    TIMED_STATE["started"] += 1
    log.info("timed action taken on: %s", log_safe(row["title"]))
    await _timed_publish()
    # A step due now runs on this press, not on the next tick.
    task = asyncio.get_running_loop().create_task(_timed_tick_quietly())
    _TIMED_TASKS.add(task)
    task.add_done_callback(_TIMED_TASKS.discard)
    return {"task": timed_actions.summary(row, time.time(), _timed_names()),
            "say": _timed_sentence(row)}


async def _start_timed(text: str, via: str) -> dict | None:
    """Read a sentence into a timed action and take it on.

    `{"task", "say"}` when it was taken on, `{"refused": sentence}` when a
    step is one brAIn will not take (said, never handed to the automation
    path, which would offer the same thing as a card), and None when it is
    not a timed action or could not be read — the caller then does what it
    did before timed actions existed.
    """
    if not engine.get_auth():
        return None
    states = await _timed_states()
    if not states:
        return None
    offered = timed_actions.candidates(states, text)
    if not offered:
        return None
    try:
        result = await _claude(
            engine.run_claude, timed_actions.prompt(
                text, offered, f"{_local_now(time.time()):%A %H:%M}"),
            timed_actions.SYSTEM, eff_model(), timed_actions.TIMEOUT_S, 2,
            "timed", job="timed", schema=timed_actions.SCHEMA,
            priority=run_queue.PRESS)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": str(exc)}
    if not result.get("ok"):
        TIMED_STATE["fallbacks"] += 1
        return None
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    try:
        task = timed_actions.build(
            _answer(result), text, states,
            protected=automation_writer.protected_patterns(),
            honeytokens=tokens, via=via)
    except timed_actions.Refused as exc:
        return {"refused": str(exc)}
    if task is None:
        TIMED_STATE["fallbacks"] += 1
        return None
    return await _add_timed(task)


async def _timed_or_intent(text: str, via: str,
                           typed: bool = False) -> tuple[str, object]:
    """A sentence that may be a timed action: `("timed", result)` when it
    was taken on or refused, otherwise `("intent", queued)` — the intent
    drop, exactly as before. `typed` is a person typing into the ask bar or
    Morph's Ask line (`_one_intent`'s accept-at-once rule)."""
    started = await _start_timed(text, via)
    if started is not None:
        return "timed", started
    if typed:
        return "intent", await asyncio.to_thread(intents.request, text, via,
                                                 typed=True)
    return "intent", await asyncio.to_thread(intents.request, text, via)


def _acts_without_asking() -> bool:
    """YOLO mode or "Let brAIn act without asking". Only an explicit True
    acts; anything unreadable asks, the direction that keeps the card."""
    try:
        return eff_skip_permissions() is True
    except Exception:  # noqa: BLE001
        return False


def _intent_say(queued: bool, via: str, typed: bool = False) -> str:
    """What the Ask line says about a sentence sent to the intent drop."""
    if not queued:
        return "brAIn could not queue that just now."
    if _accepts_at_once({"via": via, "typed": typed}):
        return "brAIn is writing that as an automation now."
    return ("brAIn is drafting that as an automation — it will be offered "
            "for you to accept.")


def _timed_say(kind: str, result) -> str:
    if kind == "timed":
        return str(result.get("say") or (
            f"brAIn will not do that: {result.get('refused')}"))
    return ""


async def _run_timed_step(task: dict, index: int) -> tuple[bool, str, bool]:
    """Carry one step out. `(ok, why, sent)`: `sent` is False only for a step
    refused before its call, which is the one failure that changed nothing.

    The step is checked again against the house as it is NOW — each entity
    read fresh, the protected list and the tripwire re-read — and then made
    by `typed_fix.execute`, the call every panel service call goes through.
    """
    step = task["steps"][index]
    hooks = changes_area._typed_hooks()
    states: dict = {}
    for eid in step.get("entities") or []:
        try:
            row = await hooks.state(eid)
        except Exception:  # noqa: BLE001 — could not see it
            row = None
        if isinstance(row, dict):
            states[eid] = row
    protected = automation_writer.protected_patterns()
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    try:
        op = timed_actions.check_step(step, states, protected, tokens)
    except (timed_actions.Refused, plan_ops.Refused) as exc:
        return False, str(exc), False
    out = await typed_fix.execute(
        [op], hooks, protected=protected, honeytokens=tokens,
        channel="timed", intervention=f"timed-{task['id']}")
    return bool(out.get("ok")), str(out.get("error") or ""), \
        not out.get("refused")


async def _timed_notice(title: str, body: str) -> None:
    """Tell somebody who is not looking at a screen of brAIn's. Never raises."""
    try:
        await notify_area._send_notification(
            [{"text": title, "severity": "warning", "source": "timed"}],
            message=(title, body), buttons=[])
    except Exception as exc:  # noqa: BLE001 — the list or the log has it too
        log.warning("could not say what happened to a scheduled event: %s", exc)


async def _timed_failed(task: dict | None) -> None:
    """Say a failed step once per task. Never raises."""
    if not task or task.get("notified"):
        return
    await asyncio.to_thread(timed_actions.mark_notified, task["id"])
    await _timed_notice(
        "brAIn could not finish a scheduled event",
        f"{task.get('title')}: {task.get('error') or 'a step failed'}")


async def _timed_tick(now: float | None = None) -> int:
    """Run every step whose moment has come. Returns how many ran."""
    ran = 0
    async with _timed_lock():
        now = time.time() if now is None else float(now)
        TIMED_STATE["last_tick"] = int(now)
        for task_id, index in await asyncio.to_thread(timed_actions.due, now):
            task = await asyncio.to_thread(timed_actions.get, task_id)
            if task is None or task.get("status") not in timed_actions.LIVE \
                    or task["steps"][index].get("status") != "pending":
                continue
            verdict = timed_actions.decide(task, index, now)
            if verdict == "run":
                ok, why, sent = await _run_timed_step(task, index)
                task = await asyncio.to_thread(
                    timed_actions.mark_step, task_id, index,
                    "done" if ok else "failed", error=why, now=now,
                    unsent=not sent)
                ran += 1
                TIMED_STATE["ran"] += 1
                if not ok:
                    TIMED_STATE["failed"] += 1
                    log.warning("a timed action's step failed: %s", why)
                    await _timed_failed(task)
            elif verdict == "missed":
                TIMED_STATE["missed"] += 1
                await asyncio.to_thread(
                    timed_actions.mark_step, task_id, index, "missed",
                    error="its time passed while brAIn was not running",
                    now=now)
            else:
                await asyncio.to_thread(timed_actions.mark_step, task_id,
                                        index, "skipped", now=now)
    await _timed_publish()
    return ran


async def _timed_tick_quietly() -> None:
    try:
        await _timed_tick()
    except Exception as exc:  # noqa: BLE001 — the loop's next pass retries
        TIMED_STATE["last_error"] = str(exc)[:200]
        log.warning("timed actions pass failed: %s", exc)


async def _stop_timed(task_id: int) -> tuple[dict, int]:
    """Stop a timed action: cancel what is waiting, run its ending."""
    async with _timed_lock():
        before = await asyncio.to_thread(timed_actions.get, task_id)
        if before is None:
            return {"error": "there is no such scheduled event"}, 404
        row, index = (before, -1) if before.get("status") not in \
            timed_actions.LIVE else await asyncio.to_thread(
                timed_actions.stop, task_id)
        if row is None:
            return {"error": "there is no such scheduled event"}, 404
        if before.get("status") not in timed_actions.LIVE:
            return {"error": "that has already finished",
                    **timed_actions.listing(names=_timed_names())}, 409
        say = "Stopped."
        if index >= 0:
            does = timed_actions.describe_step(row["steps"][index],
                                               _timed_names())
            ok, why, _sent = await _run_timed_step(row, index)
            row = await asyncio.to_thread(
                timed_actions.mark_step, task_id, index,
                "done" if ok else "failed", error=why)
            await asyncio.to_thread(timed_actions.finish_stop, task_id)
            if ok:
                say = f"Stopped — {does[:1].lower() + does[1:]}."
            else:
                say = ("Stopped, but brAIn could not "
                       f"{does[:1].lower() + does[1:]}: {why}")
                await _timed_failed(row)
    await _timed_publish()
    return {"ok": True, "say": say,
            **timed_actions.listing(names=_timed_names())}, 200


async def _timed_publish() -> bool:
    """Write `timed.json` for Morph when what it says moved. Never raises."""
    if not morph_bridge.writable():
        return False
    try:
        payload = timed_actions.morph_payload(names=_timed_names())
        digest = json.dumps(payload["tasks"], sort_keys=True)
        if digest == TIMED_STATE["published"]:
            return False
        ok = await asyncio.to_thread(morph_bridge.publish_timed, payload)
        if ok:
            TIMED_STATE["published"] = digest
        return ok
    except Exception as exc:  # noqa: BLE001 — a mirror, never the panel
        log.warning("could not publish timed.json: %s", exc)
        return False


async def _timed_loop() -> None:
    """Run due timed steps. Its first pass is the restart recovery: a step
    whose moment passed while the add-on was down is run or recorded as
    missed by `timed_actions.decide`, never hours late."""
    while True:
        _beat("timed")
        try:
            await _timed_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            TIMED_STATE["last_error"] = str(exc)[:200]
            log.warning("timed actions pass failed: %s", exc)
        await asyncio.sleep(TIMED_TICK_S)


async def h_timed(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(
        timed_actions.listing, None, _timed_names()))


async def h_timed_add(request: web.Request) -> web.Response:
    """Take on a timed action from steps already written (the chat's
    `timed_action` tool). Every step is checked exactly as a sentence's."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return web.json_response({"error": "send the steps as JSON"},
                                 status=400)
    states = await _timed_states()
    if states is None:
        return web.json_response(
            {"error": "Home Assistant did not answer, so brAIn could not "
                      "check the devices"}, status=503)
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    try:
        task = timed_actions.build(
            {"timed": True, "title": body.get("title"),
             "steps": body.get("steps")},
            str(body.get("said") or body.get("title") or ""), states,
            protected=automation_writer.protected_patterns(),
            honeytokens=tokens, via=str(body.get("via") or "chat"))
    except timed_actions.Refused as exc:
        return web.json_response({"error": str(exc)}, status=409)
    if task is None:
        return web.json_response(
            {"error": "every step needs after_minutes, a domain, a service "
                      "and the entities it acts on"}, status=400)
    out = await _add_timed(task)
    if out.get("refused"):
        return web.json_response({"error": out["refused"]}, status=409)
    return web.json_response(out)


async def h_timed_stop(request: web.Request) -> web.Response:
    try:
        task_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "there is no such scheduled event"},
                                 status=404)
    payload, status = await _stop_timed(task_id)
    return web.json_response(payload, status=status)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/timed", h_timed)
    app.router.add_post("/api/timed", h_timed_add)
    app.router.add_post("/api/timed/{id}/stop", h_timed_stop)
