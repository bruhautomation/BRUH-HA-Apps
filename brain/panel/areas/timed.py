"""One-off requests and timed actions: do something now, and undo it later."""
from __future__ import annotations

import asyncio
import json
import logging
import time

from aiohttp import web

import actions
import authoring
import automation_writer
import baselines
import engine
import intents
import journal
import morph_bridge
import notify_router
import onboarding
import plan_ops
import proposals
import routines
import run_queue
import security
import shadow
import timed_actions
import timed_tries
import trials
import typed_fix

import areas.action_gate as action_gate_area
import areas.changes as changes_area
import areas.jobs as jobs_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.proposing as proposing_area
import areas.replies as replies_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
import areas.setup as setup_area
import areas.understanding as understanding_area
import areas.undo as undo_area
from areas.options import (
    _answer, eff_model, eff_skip_permissions, log_safe, yolo_mode,
)
from areas.common import (
    _NAMES, _beat, _claude, _clock_at, _findings_notify_target, _local_now,
    _notify_route,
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
            if await resident_look_area._remember(route, source="service"):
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
# How long a message waits while Home Assistant is not there to send it.
SAY_WAIT_S = 60
# How long a try waits for what a thing did since the last one.
HISTORY_WAIT_S = 15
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


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _names_of(step: dict, ids, rows: dict | None = None) -> str:
    """What a step's things are called, for a sentence about them."""
    kept = step.get("names") if isinstance(step.get("names"), dict) else {}
    return timed_actions.describe_step(
        {**step, "service": "", "entities": list(ids), "names": kept},
        _timed_names())


def _is_still(step: dict, ids, rows: dict, word: str = "still",
              at: str = "") -> str:
    """How a step's things read now. ``at`` is the time, for a text that
    waits until the rest of the step has ended."""
    row = rows[ids[0]]
    had = {} if step.get("service") == "turn_on" else timed_tries.settings(step, row)
    reads = ("set to " + ", ".join(f"{value:g}" if isinstance(value, float)
                                   else str(value) for value in had.values())
             if had else str(row.get("state")))
    reads, several = reads.replace("_", " "), len(ids) > 1
    if at:
        return (f"{_names_of(step, ids)} {'were' if several else 'was'} "
                f"{reads} at {at}")
    return f"{_names_of(step, ids)} {'are' if several else 'is'} {word} {reads}"


async def _look_at(hooks, ids) -> tuple[dict, bool]:
    """Each thing as it is now, and whether Home Assistant was there to say."""
    rows, home = {}, True
    for eid in ids:
        try:
            row = await hooks.state(eid)
        except Exception:  # noqa: BLE001 — could not see it
            home = False
            continue
        if isinstance(row, dict):
            rows[eid] = row
    return rows, home


async def _all_back(ids: list) -> bool:
    """Whether everything a step is waiting for is there again."""
    state = changes_area._typed_hooks().state
    for eid in ids:
        try:
            row = await state(eid)
        except Exception:  # noqa: BLE001 — could not see it
            return False
        if not isinstance(row, dict) or timed_tries.offline(row):
            return False
    return True


def _home_since() -> float:
    """When Home Assistant last came up, as far as brAIn heard it."""
    bus = jobs_area.EVENT_BUS
    return float(bus.stats().get("connected_since") or 0) if bus else 0.0


async def _since_last(step: dict, ids: list, now: float) -> dict:
    """What each of these has been in since the last look at it."""
    if not ids:
        return {}
    looked = timed_tries.last_seen(step) or now
    try:
        return await asyncio.wait_for(look_context_area._recent_history(
            ids, (now - looked) / 3600, now), HISTORY_WAIT_S) or {}
    except asyncio.TimeoutError:
        return {}


def _put_there(step: dict, ids: list, rows: dict, history: dict) -> list:
    """Which of these, changed by nobody their state names since the last
    look, did not just drop out and come back."""
    return [e for e in ids if timed_tries.set_since(step, e, rows[e])
            or not timed_tries.came_back(rows[e], history.get(e))]


async def _log_says(step: dict, ids: list, rows: dict, now: float,
                    calls) -> dict:
    """`timed_tries.log_names` for each of these, asked before anybody is
    told that nothing says who changed it."""
    if not ids:
        return {}
    import aiohttp  # noqa: PLC0415 — as `_one_intent` does

    async def ask() -> list:
        async with aiohttp.ClientSession() as session:
            return await asyncio.gather(*(actions.fetch_logbook(
                session, float(step.get("tried_from") or now), now, e)
                for e in ids))
    try:
        logs = await asyncio.wait_for(ask(), HISTORY_WAIT_S)
    except asyncio.TimeoutError:
        logs = [None] * len(ids)
    return {e: timed_tries.log_names(rows[e], log, calls)
            for e, log in zip(ids, logs)}


def _left_alone(step: dict, ids: list, rows: dict, when: str, said: dict,
                at: str = "") -> str:
    """What to say about things that changed and that brAIn did not touch."""
    nobody = "" if any(said.get(e) is None for e in ids) else \
        " and nothing says who did that"
    return (f"{_names_of(step, ids)} changed {when}{nobody}, so brAIn left "
            f"{'them' if len(ids) > 1 else 'it'} alone. "
            + _is_still(step, ids, rows, "now", at))


async def _run_timed_step(task: dict, index: int, now: float,
                          owed: list | None = None) -> dict:
    """Try one step, for `timed_actions.after_try`: ``{"how", "why", "sent",
    "final", "home", "owed", "watch", "shut", "unsure"}``.

    The step is checked again against the house as it is NOW — each entity
    read fresh, the protected list and the tripwire re-read — and then made
    by `typed_fix.execute`, the call every panel service call goes through.
    A step tried before is made only for what still needs it: not for a thing
    that got there after all, nor for one somebody has changed since: without
    a word where the change says who made it, and as ``unsure``, what to tell
    somebody, where it does not.
    ``owed`` names those things where the caller has just looked.
    """
    step = task["steps"][index]
    again = bool(step.get("tried_from")) and owed is None
    owed = list(owed or step.get("owed") or step.get("entities") or [])
    hooks = changes_area._typed_hooks()
    rows, home = await _look_at(hooks, owed)
    out: dict = {"how": "failed", "why": "", "home": home, "looked": 0}
    going: list = []            # set off after all: looked at, not sent again
    if again:
        since = _home_since()
        there = [e for e in owed if e in rows
                 and timed_tries.landed(step, e, rows[e]) is True]
        going = [e for e in there if timed_tries.under_way(rows[e])]
        out["shut"] = [e for e in there if e not in going
                       and timed_tries.stands_open(e, rows[e])]
        moved = {e: timed_tries.moved(step, e, rows[e], calls=task["steps"],
                                      home_since=since)
                 for e in owed if e in rows and e not in there}
        unsure = [e for e, who in moved.items() if who is None]
        unsure = _put_there(step, unsure, rows,
                            await _since_last(step, unsure, now))
        said = await _log_says(step, unsure, rows, now, task["steps"])
        left = [e for e, who in moved.items() if who or said.get(e)]
        unsure = [e for e in unsure if e not in left]
        owed = [e for e in owed if e not in left + unsure + there]
        if unsure:
            out["unsure"] = _left_alone(step, unsure, rows, "since the last try",
                                        said, _clock_at(now) if owed else "")
        if not owed:
            return {**out, "how": "left" if left else "done", "watch": going,
                    "why": (f"somebody changed {_names_of(step, left)} since, "
                            "so brAIn left it alone" if left else "")}
    gone = [e for e in owed if e not in rows]
    off = [e for e in owed if timed_tries.offline(rows.get(e))]
    reach = [e for e in owed if e in rows and e not in off]
    missing = ("Home Assistant did not answer" if not home else
               f"Home Assistant does not have {_names_of(step, gone)} just now"
               if gone else f"{_names_of(step, off)} {'are' if len(off) > 1 else 'is'} offline"
               if off else "")
    # One that could only do harm late is made now or not at all.
    late = timed_tries.waits(step, owed, rows)
    if not reach or (gone and not step.get("ends")):
        return {**out, "why": missing, "owed": owed + going, "final": not late}
    out["looked"] = now if not missing else 0
    out["was"] = {e: timed_tries.settings(step, rows[e]) for e in reach}
    protected = automation_writer.protected_patterns()
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    try:
        op = timed_actions.check_step({**step, "entities": reach}, rows,
                                      protected, tokens)
    except (timed_actions.Refused, plan_ops.Refused) as exc:
        return {**out, "why": str(exc), "final": True}
    call, out["call_at"], out["call_id"] = hooks.call, now, ""
    began, silent = time.monotonic(), ""

    async def noted(*args):
        nonlocal silent
        try:
            answer = await call(*args)
        except TimeoutError:        # which is also a call nobody answered
            silent = "Home Assistant did not answer"
            raise
        ctx = (answer.get("context") if isinstance(answer, dict) else 0) or {}
        out["call_id"] = str(ctx.get("id") or "")
        out["call_user"] = str(ctx.get("user_id") or "")
        return answer

    hooks.call = noted
    try:
        ran = await typed_fix.execute(
            [op], hooks, protected=protected, honeytokens=tokens,
            channel="timed", intervention=f"timed-{task['id']}.{index}")
    except Exception as exc:  # noqa: BLE001 — a floor that could not be asked
        ran = {"refused": True, "error": str(exc)}
    out["call_end"] = now + (time.monotonic() - began)
    out["call_ts"] = next((c["ts"] for c in ran.get("calls") or []), 0)
    if not ran.get("ok"):
        sent = not ran.get("refused")
        return {**out, "sent": sent, "owed": owed + going,
                "why": silent or str(ran.get("why") or ran.get("error") or ""),
                "final": not (timed_tries.repeatable(
                    step, {e: rows[e] for e in reach}) if sent else late)}
    if missing and step.get("ends"):
        return {**out, "sent": True, "why": missing, "final": not late,
                "owed": gone + off + going, "watch": reach}
    return {**out, "how": "done", "why": missing, "watch": reach + going}


async def _timed_notice(title: str, body: str) -> bool | None:
    """Tell somebody who is not looking at a screen of brAIn's. Never raises.
    `_send_notification`'s answer: False is a message no phone was sent."""
    try:
        return await notify_area._send_notification(
            [_TIMED_ROW | {"text": title}], message=(title, body), buttons=[])
    except Exception as exc:  # noqa: BLE001 — the list or the log has it too
        log.warning("could not say what happened to a scheduled event: %s", exc)
        return False


_TIMED_ROW = {"severity": "warning", "source": "timed"}


def _timed_words(row: dict, index: int, what: str) -> tuple[str, str]:
    step = row["steps"][index]
    does = _lower_first(timed_actions.describe_step(step, _timed_names()))
    why = str(step.get("error") or "it did not work").rstrip(".")
    lead = f"{str(row.get('title') or '').rstrip('.')}: brAIn "
    if what == timed_actions.LANDED:
        return ("A scheduled event is finished after all",
                f"{lead}managed to {does} at "
                f"{_clock_at(step.get('when') or 0)}.")
    if what == timed_actions.TRYING:
        return ("A scheduled event is not finished yet",
                f"{lead}could not {does}: {why}. It keeps trying, and Scheduled "
                "events in brAIn's settings has a Stop for it."
                + (f" {step['unsure']}." if step.get("unsure") else ""))
    if step.get("undone"):
        return ("Something changed after a scheduled event",
                f"{lead}managed to {does}. After that {why}.")
    return ("brAIn could not finish a scheduled event",
            f"{lead}could not {does}: {why}.")


async def _tell_timed(now: float) -> None:
    """Send what nobody has been told yet (`timed_actions.to_say`).

    It counts as said once a phone was sent it, or may have been. One that
    every phone refused goes again on the clock every other message keeps,
    and one with nowhere to go is on the list and waits for nothing."""
    for row, index, what in await asyncio.to_thread(timed_actions.say_due, now):
        step = row["steps"][index]
        since = float(step.get("tell_since") or now)
        said = True
        if _notify_route(notify_area._kind_of(_TIMED_ROW)).phones:
            _rows, home = await _look_at(changes_area._typed_hooks(),
                                         step["entities"][:1])
            if not home:        # there is nobody to hand the message to
                await asyncio.to_thread(timed_actions.say_later, row["id"],
                                        index, now, now + SAY_WAIT_S)
                continue
            said = await _timed_notice(*_timed_words(row, index, what))
        if said is False and now - since < notify_router.MESSAGE_KEEP_S:
            await asyncio.to_thread(
                timed_actions.say_later, row["id"], index, since,
                now + notify_router.retry_wait(since, now))
        else:
            await asyncio.to_thread(timed_actions.said, row["id"], index, what)


async def _timed_look_back(task_id: int, index: int, now: float) -> None:
    """Look at an ending that went through. A thing that never got there, or
    dropped out and came back, gets the call once more, and after that
    somebody is told. One that got there, or was on its way, and changed
    again with nobody named is left alone, and told of where it stands open
    (`stands_open`), whatever became of the rest of the step."""
    task = await asyncio.to_thread(timed_actions.get, task_id)
    step = (task or {"steps": {index: {}}})["steps"][index]
    if not step.get("looks"):
        return
    watch = list(step.get("watch") or [])
    last = len(step["looks"]) == 1
    if now - step["looks"][0] > timed_tries.LOOK_LATE_S:
        await asyncio.to_thread(timed_actions.looked, task_id, index)
        return
    rows, home = await _look_at(changes_area._typed_hooks(), watch)
    if not home:
        # Its moment stays, so that an outage ends it as being off does.
        return
    watch = [e for e in watch if not timed_tries.moved(
        step, e, rows.get(e), calls=task["steps"])]
    there = {e: timed_tries.landed(step, e, rows.get(e)) for e in watch}
    held = [e for e in watch if there[e] or e in (step.get("held") or [])]
    amiss = [e for e in watch if there[e] is False]
    changed = [e for e in amiss if e in held
               or timed_tries.changed_since(step, rows[e])
               or timed_tries.set_since(step, e, rows[e])]
    history = await _since_last(step, changed, now)
    seen = [e for e in watch if e in (step.get("seen") or [])
            or there[e] and not timed_tries.under_way(rows[e])
            or timed_tries.arrived(step, e, history.get(e))]
    left = [e for e in changed if e in held] + _put_there(
        step, [e for e in changed if e not in held], rows, history)
    still = [e for e in amiss if e not in left]
    # What got there is done with, unless it matters that it stays there.
    watch = [e for e in watch if e not in held + left
             or timed_tries.stands_open(e, rows.get(e))]
    undone = [e for e in left if e in watch]
    may = bool(still) and step["status"] == "done" and not step.get("again") \
        and timed_tries.repeatable(step, {e: rows[e] for e in still})
    if may:
        # History lists the call, and this is what became of it.
        actions.ledger_file().ended(actions.LEDGER_FILE, {
            "ts": step.get("call_ts")}, why=_is_still(step, still, rows))
        await asyncio.to_thread(
            timed_actions.once_more, task_id, index, now, seen=seen,
            watch=[e for e in watch if e not in still], held=held + left)
        log.info("a scheduled ending did not hold; making it once more")
        await _try_timed_step(task, index, now, still)
        return
    said = await _log_says(step, undone if last else [], rows, now,
                           task["steps"])
    undone = [e for e in undone if not said.get(e)]
    if not last or not (still or undone):
        await asyncio.to_thread(timed_actions.looked, task_id, index,
                                watch=watch, held=held, seen=seen)
        return
    # One that only set off never got there, whatever turned it around.
    never = [e for e in undone if e not in seen]
    undone = [e for e in undone if e in seen]
    at = _clock_at(now) if step["status"] == "pending" else ""
    why = " and ".join([_is_still(step, ids, rows, word, at) for ids, word in (
        (still, "still"), (never, "now")) if ids])
    if why:
        TIMED_STATE["failed"] += 1
        actions.ledger_file().ended(actions.LEDGER_FILE, {
            "ts": step.get("call_ts")}, why=why)
        if step.get("taken"):
            why = ("Home Assistant took the command"
                   + (" twice" if step["taken"] > 1 else "") + ", but " + why)
    await asyncio.to_thread(
        timed_actions.did_not_hold, task_id, index, now, timed_actions.both(
            why, _left_alone(step, undone, rows, "again", said, at)
            if undone else ""), undone=not why)


async def _try_timed_step(task: dict, index: int, now: float,
                          owed: list | None = None) -> dict | None:
    """One try of a step, kept: the task as it is after it."""
    out = await _run_timed_step(task, index, now, owed)
    row = await asyncio.to_thread(timed_actions.after_try, task["id"], index,
                                  out, now)
    step = row["steps"][index] if row else {}
    if step.get("status") in ("failed", "pending"):
        given_up = step["status"] == "failed"
        TIMED_STATE["failed"] += 1 if given_up else 0
        log.warning("a timed action's step failed%s: %s",
                    "" if given_up else ", and is tried again",
                    step.get("error") or "")
    return row


async def _timed_tick(now: float | None = None) -> int:
    """Run every step whose moment has come. Returns how many ran."""
    ran = 0
    async with _timed_lock():
        now = time.time() if now is None else float(now)
        TIMED_STATE["last_tick"] = int(now)
        for task_id, index, things in await asyncio.to_thread(
                timed_actions.away, now):
            if await _all_back(things):
                await asyncio.to_thread(timed_actions.try_now, task_id,
                                        index, now)
        for task_id, index in await asyncio.to_thread(timed_actions.due, now):
            task = await asyncio.to_thread(timed_actions.get, task_id)
            if task is None or not timed_actions.ready(task, index, now):
                continue
            verdict = timed_actions.decide(task, index, now)
            if verdict == "run":
                await _try_timed_step(task, index, now)
                ran += 1
                TIMED_STATE["ran"] += 1
            elif verdict == "missed":
                TIMED_STATE["missed"] += 1
                await asyncio.to_thread(
                    timed_actions.mark_step, task_id, index, "missed",
                    error="its time passed while brAIn was not running",
                    now=now)
            else:
                await asyncio.to_thread(timed_actions.mark_step, task_id,
                                        index, "skipped", now=now)
        for task_id, index in await asyncio.to_thread(
                timed_actions.looks_due, now):
            await _timed_look_back(task_id, index, now)
        await _tell_timed(now)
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
        if before.get("status") not in timed_actions.LIVE:
            return {"error": "that has already finished",
                    **timed_actions.listing(names=_timed_names())}, 409
        row, index = await asyncio.to_thread(timed_actions.stop, task_id)
        if row is None:
            return {"error": "there is no such scheduled event"}, 404
        say = "Stopped."
        if index >= 0:
            does = _lower_first(timed_actions.describe_step(
                row["steps"][index], _timed_names()))
            row = await _try_timed_step(row, index, time.time())
            step = (row or before)["steps"][index]
            why = str(step.get("error") or "").rstrip(".")
            if step["status"] == "done":
                say = f"Stopped — {does}."
            elif step["status"] == "pending":
                say = (f"Stopped, but brAIn could not {does} yet: {why}. "
                       "It keeps trying.")
            else:
                say = f"Stopped, but brAIn could not {does}: {why}."
        elif any(s.get("ends") and s.get("tries") and s["status"] == "pending"
                 for s in before["steps"]):
            say = ("Stopped. brAIn will not try to "
                   + _lower_first(timed_actions.describe_step(
                       before["steps"][-1], _timed_names())) + " again.")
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
