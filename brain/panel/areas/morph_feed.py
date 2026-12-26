"""The line typed under a card, and the feed and cases files Morph draws."""
from __future__ import annotations

import asyncio
import logging
import os
import time

from aiohttp import web

import answers as answers_mod
import baselines
import budget_lane
import cases
import closures
import features
import findings_store
import hypotheses
import intents
import morph_bridge
import notify_router
import occasions
import onboarding
import personality
import proposals
import rhythm
import routines
import todo_store
import world_model

import areas.checks as checks_area
import areas.findings as findings_area
import areas.insights as insights_area
import areas.kept_replies as kept_replies_area
import areas.look_context as look_context_area
import areas.morph as morph_area
import areas.offers as offers_area
import areas.replies as replies_area
import areas.resident_look as resident_look_area
import areas.status as status_area
import areas.timed as timed_area
import areas.understanding as understanding_area
from areas.options import log_safe
from areas.common import (
    _DOOR_PAIRS, _FACTS_CTX, _NAMES, _beat, _json_body, _local_now,
)

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Respond: one line typed under a card in the panel
# ---------------------------------------------------------------------------
#
# "These buttons don't cover what needs to happen here" — the owner, under a
# Protection-mode finding whose right answer was "the Task Manager needs it
# off; remember that", which no button said. A card on Today carries a
# Respond box under its buttons, and what is typed there is Morph's reply
# line exactly (`_morph_reply`, on the interpreter's `panel` surface): the
# words decide whether a fix is PLANNED with them as the agreed change, the
# report is ended as Wrong with them as the reason (the correction and the
# exception rule that stop the check raising it), done, moved to To Do,
# snoozed, or answered in words. It is a held task, because a reply can be
# an interpreter run and a reading run — longer than a request should be
# held open (`_start_reply`'s reason) — and the card polls its result.

RESPOND_STATE: dict = {"replies": 0, "fallbacks": 0, "started": 0}
# The answer to the newest reply per case, for the card that is polling.
RESPOND_RESULTS: dict[str, dict] = {}
RESPOND_MAX_CHARS = 500
RESPOND_KEEP_S = 1800


def _respond_prune(now: float) -> None:
    for key in [k for k, v in RESPOND_RESULTS.items()
                if now - float(v.get("at") or 0) > RESPOND_KEEP_S]:
        RESPOND_RESULTS.pop(key, None)


def free_to_read(case_id: str) -> bool:
    """Whether no reply typed on this card is still being answered."""
    now = time.time()
    _respond_prune(now)
    return case_id not in kept_replies_area.READING and (RESPOND_RESULTS.get(case_id) or {}).get("state") != "running"


def start_reading(case_id: str, text: str, answer) -> None:
    """Answer a reply off the request (``answer`` makes the coroutine), and
    leave what brAIn said for the card that is polling."""
    RESPOND_RESULTS[case_id] = {"state": "running", "said": text,
                                "at": time.time()}
    RESPOND_STATE["started"] += 1
    morph_area._morph_task(_panel_respond(case_id, text, answer))


async def _panel_respond(case_id: str, text: str, answer) -> None:
    """Answer one Respond reply and leave the result for the card."""
    sink: list[str] = []
    morph_area._UNDO_SINK.set(sink)
    out: dict | None = None
    try:
        out = await answer()
    finally:
        still = await asyncio.to_thread(cases.get, case_id)
        say = (out or {}).get("say") or answers_mod.AGAIN_SAID
        RESPOND_RESULTS[case_id] = {
            "state": "done" if out is not None else "failed",
            "said": text, "say": say, "at": time.time(),
            "undo": sink[-1] if sink else "",
            "routes": (out or {}).get("routes") or [],
            "read": bool((out or {}).get("read")),
            "ended": still is None}


async def h_case_respond(request: web.Request) -> web.Response:
    """The Respond box: start answering one reply under a case."""
    case_id = request.match_info["id"]
    body = await _json_body(request)
    text = " ".join(str(body.get("text") or "").split())[:RESPOND_MAX_CHARS]
    if not text:
        raise web.HTTPBadRequest(text="type a reply first")
    case = await asyncio.to_thread(cases.get, case_id)
    if case is None:
        raise checks_area._gone(case_id)
    # The words may be a Yes, and they are kept on the card before they are read.
    findings_area._refuse_persons_answer(
        case, findings_area.FINDING_VERBS["confirm"])
    if not free_to_read(case_id):
        raise web.HTTPConflict(text="brAIn is still answering your last reply")
    start_reading(case_id, text,
                  lambda: morph_area._morph_reply(case_id, text, "panel"))
    log.info("case %s: a reply typed in the panel", log_safe(case_id))
    return web.json_response({"started": True, "case": case_id})


async def h_case_respond_result(request: web.Request) -> web.Response:
    """What brAIn did with the newest Respond reply on a case. None is a
    brAIn that restarted while it was reading: what the card says of it."""
    case_id = request.match_info["id"]
    got = RESPOND_RESULTS.get(case_id)
    if got is None:
        return web.json_response({"state": "none", "case": case_id, "say":
                                  await asyncio.to_thread(kept_replies_area.said_last, case_id)})
    return web.json_response({**got, "case": case_id})


async def _answer_morph_ask(ask: dict) -> dict:
    """Morph's Ask line (contract D): read on the `morph` surface, the
    brAIn half done exactly as the ask bar does it, and an answer naming
    what Morph should do next. A case ending names no case here, so it is
    dropped, the way a surface drops a route it cannot carry."""
    answer = {"id": ask["id"], "routes": [], "do": "fallback", "say": "",
              "tell_text": ""}
    routes = await replies_area._interpret(ask["text"], "morph")
    routes = [r for r in routes or []
              if r["kind"] not in ("case_ending", "defer")]
    if not routes:
        morph_area.MORPH_STATE["fallbacks"] += 1
        return answer
    answer["routes"] = [r["kind"] for r in routes]
    say: list[str] = []
    tells = {"dashboard": [], "code": []}
    conversation = False
    for route in routes:
        kind, text = route["kind"], route["text"]
        if kind in tells:
            tells[kind].append(text)
        elif kind in ("card_question", "chat", "automation_edit"):
            # A question for the house, a conversation, or a change to an
            # automation that exists: Morph's conversation task (contract
            # E), which is brAIn's chat and does what it is asked.
            conversation = True
        elif kind in ("timed", "one_off"):
            how, result = await timed_area._timed_or_intent(text, "morph", typed=True)
            if how == "timed":
                say.append(timed_area._timed_say(how, result))
            else:
                say.append(timed_area._intent_say(bool(result), "morph", typed=True))
        elif kind == "standing_rule":
            queued = await asyncio.to_thread(intents.request, text, "morph",
                                             typed=True)
            say.append(timed_area._intent_say(bool(queued), "morph", typed=True))
        elif kind == "remember":
            if await resident_look_area._remember(route):
                say.append("Remembered.")
            else:
                conversation = True
        elif kind == "study":
            match = insights_area.LEARN_RE.match(text)
            topic = (text[match.end():] if match else text).strip().rstrip("?.!")
            await asyncio.to_thread(onboarding.request_study, topic)
            say.append("brAIn will study that and file what it learns.")
        elif kind == "scenes":
            out = await offers_area._design_scenes(route.get("subject", ""))
            say.append(str(out.get("refused") or out.get("say") or ""))
        elif kind == "explain":
            explained = await replies_area._explain_now(text, route.get("subject", ""))
            if explained.get("ok"):
                say.append(explained["answer"]
                           + (f" If you want: {explained['offer']}."
                              if explained.get("offer") else ""))
            else:
                conversation = True
    if tells["code"]:
        answer["do"], answer["tell_text"] = "tell_code", " ".join(tells["code"])
    elif tells["dashboard"]:
        answer["do"] = "tell_dashboard"
        answer["tell_text"] = " ".join(tells["dashboard"])
    elif conversation:
        answer["do"] = "conversation"
    else:
        answer["do"] = "done"
    answer["say"] = " ".join(s for s in say if s)[:morph_area.MORPH_SAY_MAX * 2]
    return answer


async def _morph_ask(ask: dict) -> None:
    try:
        answer = await _answer_morph_ask(ask)
    except Exception as exc:  # noqa: BLE001 — an ask is answered either way
        log.warning("could not answer Morph's ask: %s", exc)
        answer = {"id": ask["id"], "routes": [], "do": "fallback", "say": "",
                  "tell_text": ""}
    morph_area.MORPH_STATE["asks"] += 1
    await asyncio.to_thread(morph_bridge.write_answer, answer)


def _morph_area_of(entity_id: str) -> str:
    return str((_FACTS_CTX.get("entity_areas") or {}).get(entity_id) or "")


def _morph_case_area(case: dict) -> str:
    """The room a case is about: its subject's area, else the area most of
    its evidence is in. Ten of twelve cases on a real house went to Morph
    with no area because their subject (a check about an integration, a
    question about the house) had none, while every sensor they cited did."""
    area = _morph_area_of(str(case.get("entity_id") or ""))
    if area:
        return area
    votes: dict = {}
    for ev in case.get("evidence") or []:
        eid = ev.get("entity") if isinstance(ev, dict) else ev
        a = _morph_area_of(str(eid or ""))
        if a:
            votes[a] = votes.get(a, 0) + 1
    return max(votes, key=lambda k: votes[k]) if votes else ""


def _morph_cases_payload(now: float | None = None) -> dict:
    """`cases.json` (contract B): the one list, as Morph draws it."""
    now = time.time() if now is None else now
    rows = [c for c in cases.list_cases(None, now=now, stores=cases.STORES)
            if cases.on_feed(c)]
    side = morph_bridge.threads()
    assistant = personality.assistant_name()
    out = []
    for case in rows:
        split = cases.split_id(case["id"])
        row = findings_store.get(split[1]) \
            if split and split[0] == "findings" else None
        try:
            urgent = bool(notify_router.is_urgent(case))
        except Exception:  # noqa: BLE001
            urgent = False
        situation = cases.situation(case)
        case_answers = cases.answers(case)
        out.append(morph_bridge.case_row(
            case,
            todo_text=(findings_store.todo_text_of(row)
                       if row is not None else ""),
            thread=answers_mod.shown_thread(
                (row or {}).get("thread") or side.get(case["id"])),
            ask=morph_bridge.ask_line(case, situation),
            answers=morph_bridge.morph_answers(
                case_answers + answers_mod.moved(case)),
            area_id=_morph_case_area(case),
            urgent=urgent,
            finding_status=str(case.get("finding_status") or ""),
            morph_key=str((row or {}).get("morph_key") or ""),
            chip=answers_mod.chip(case, urgent),
            who=answers_mod.who_acts(case, assistant, case_answers)))
    live = {c["id"] for c in out}
    said = []
    for cid, turns in side.items():
        if cid in live or not turns:
            continue
        last = turns[-1]
        if last.get("who") == "brain" and now - int(last.get("at") or 0) < 3600:
            said.append({"case": cid, **last})
    items = todo_store.listing().get("items") or []
    try:
        queue = status_area._queue_count(now)
    except Exception:  # noqa: BLE001
        queue = None
    return {"v": morph_bridge.CASES_VERSION, "at": int(now), "open": queue,
            "cases": out,
            "todo": morph_bridge.todo_rows(
                items, cases.snoozes(), _morph_area_of,
                findings_store.todo_item_text),
            "ended_morph": morph_bridge.ended(),
            "said": sorted(said, key=lambda t: t.get("at") or 0)[-20:]}


def publish_morph_cases() -> bool:
    """Write `cases.json`. Skipped on a dev checkout; never raises."""
    if not morph_bridge.writable():
        return False
    try:
        ok = morph_bridge.publish_cases(_morph_cases_payload())
    except Exception as exc:  # noqa: BLE001
        morph_area.MORPH_STATE["last_error"] = f"cases.json: {exc}"[:200]
        log.warning("could not build cases.json for Morph: %s", exc)
        return False
    morph_area.MORPH_STATE["cases_at"] = time.time()
    return ok


def _morph_normal_judge(entity_id: str, entry: dict) -> dict:
    """How brAIn's own checks read one measured sensor, for Morph's
    "usually about" line (#1993): the smallest move worth a row in its unit
    (`checks.baseline.min_move`), and "up" for food storage
    (`budget_lane.kind_of`), where only warmer is a problem."""
    from checks.baseline import min_move  # noqa: PLC0415

    unit = str((entry or {}).get("unit") or "")
    out: dict = {"move": min_move(unit)}
    klass = str((_NAMES.get(entity_id) or {}).get("class") or "")
    if budget_lane.kind_of(entity_id, klass, entry) == budget_lane.COLD:
        out["harm"] = "up"
    return out


def _machine_switches() -> list[str] | None:
    """The switches brAIn understands to power a machine, or None before a
    checks pass has matched its readings to the house."""
    view = understanding_area.WORLD_VIEW
    return world_model.machine_switches(view["world"]) if view["at"] else None


async def publish_morph_feed() -> bool:
    """Write `feed.json` (contract A). One /states read, for who lives here;
    everything else is a store brAIn already keeps. Never raises."""
    if not morph_bridge.writable():
        return False
    try:
        states = await understanding_area._fetch_states_once()
    except Exception as exc:  # noqa: BLE001 — no people, the rest stands
        log.debug("feed.json without people: %s", exc)
        states = None

    def build() -> dict:
        tz, tz_name = baselines.house_timezone()
        stores: dict = {}
        for name, load in (("baselines", baselines.load),
                           ("closures", closures.load),
                           ("rhythm", rhythm.profile)):
            try:
                stores[name] = load()
            except Exception:  # noqa: BLE001 — absent, never empty
                stores[name] = None
        try:
            routines_rows = routines.mine(tz=tz)
        except Exception:  # noqa: BLE001
            routines_rows = None
        return morph_bridge.build_feed(
            now=time.time(), tz=tz, tz_name=tz_name,
            baselines_store=stores["baselines"],
            closures_store=stores["closures"],
            usual_open=closures.usual_open,
            rhythm_profile=stores["rhythm"],
            routines=routines_rows, states=states,
            door_pairs=dict(_DOOR_PAIRS), normal_judge=_morph_normal_judge,
            quiet=look_context_area._QUIET if look_context_area._QUIET["at"] else None,
            machines=_machine_switches(),
            days=occasions.load().get("days"))

    try:
        feed = await asyncio.to_thread(build)
        ok = await asyncio.to_thread(morph_bridge.publish_feed, feed)
    except Exception as exc:  # noqa: BLE001
        morph_area.MORPH_STATE["last_error"] = f"feed.json: {exc}"[:200]
        log.warning("could not build feed.json for Morph: %s", exc)
        return False
    morph_area.MORPH_STATE["feed_at"] = time.time()
    return ok


def _mtimes(paths) -> dict:
    out = {}
    for path in paths:
        try:
            out[str(path)] = os.stat(path).st_mtime
        except OSError:
            out[str(path)] = 0.0
    return out


def _morph_cases_due(now: float) -> bool:
    """A store under the list moved, a write hook said so, or a minute
    passed (a snooze lapsing changes the list with nothing written)."""
    stamps = _mtimes((findings_store.FINDINGS_FILE, todo_store.TODO_FILE,
                      hypotheses.HYPOTHESES_FILE, proposals.STORE,
                      cases.SNOOZE_FILE, morph_bridge.THREADS_FILE,
                      morph_bridge.ENDED_FILE))
    moved = stamps != morph_area.MORPH_STATE["mtimes"]
    morph_area.MORPH_STATE["mtimes"] = stamps
    due = (morph_area.MORPH_STATE["dirty"] or moved
           or now - morph_area.MORPH_STATE["cases_at"] >= morph_area.MORPH_CASES_EVERY_S)
    if due:
        morph_area.MORPH_STATE["dirty"] = False
    return due


def _morph_feed_due(now: float) -> bool:
    """Startup, the top of every local hour, after a nightly build rewrote
    one of the stores the feed reads, and when a checks pass found another
    device gone quiet or one back, or a switch that powers a machine."""
    hour = _local_now(now).strftime("%Y-%m-%d %H")
    stamps = _mtimes((baselines.STORE, closures.STORE, rhythm.STORE,
                      routines.STORE, occasions.STORE))
    stamps["quiet"] = sorted(e for d in look_context_area._QUIET["devices"]
                             for e in d["entities"])
    stamps["machines"] = _machine_switches()
    due = (hour != morph_area.MORPH_STATE["feed_hour"]
           or stamps != morph_area.MORPH_STATE["feed_mtimes"])
    morph_area.MORPH_STATE["feed_hour"] = hour
    morph_area.MORPH_STATE["feed_mtimes"] = stamps
    return due


async def _morph_loop() -> None:
    """Morph's Ask line every second, and the two files it draws from.

    One loop for the three because they are one wire: a glob of a folder
    that is nearly always empty, a handful of stats, and a rewrite only when
    something moved. A dev checkout with no shared volume does nothing.
    """
    await asyncio.sleep(morph_area.MORPH_FIRST_DELAY_S)
    while True:
        _beat("morph")
        now = time.time()
        if morph_bridge.writable():
            try:
                for ask in await asyncio.to_thread(morph_bridge.take_asks, now):
                    morph_area._morph_task(_morph_ask(ask))
                if _morph_cases_due(now):
                    await asyncio.to_thread(publish_morph_cases)
                if _morph_feed_due(now):
                    await publish_morph_feed()
                if now - morph_area.MORPH_STATE["swept_at"] >= morph_area.MORPH_SWEEP_EVERY_S:
                    morph_area.MORPH_STATE["swept_at"] = now
                    await asyncio.to_thread(morph_bridge.sweep_answers, now)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
                morph_area.MORPH_STATE["last_error"] = str(exc)[:200]
                log.warning("Morph pass failed: %s", exc)
        await asyncio.sleep(morph_area.MORPH_POLL_S)


def _morph_diagnostics() -> dict:
    return {"on": features.load()["morph"],
            "replies": morph_area.MORPH_STATE["replies"], "presses": morph_area.MORPH_STATE["presses"],
            "asks": morph_area.MORPH_STATE["asks"], "fallbacks": morph_area.MORPH_STATE["fallbacks"],
            "cases_at": int(morph_area.MORPH_STATE["cases_at"]),
            "feed_at": int(morph_area.MORPH_STATE["feed_at"]),
            "in_flight": len(morph_area._MORPH_TASKS),
            "last_error": morph_area.MORPH_STATE["last_error"],
            "writable": morph_bridge.writable()}


def routes(app: web.Application) -> None:
    app.router.add_post("/api/case/{id}/respond", h_case_respond)
    app.router.add_get("/api/case/{id}/respond", h_case_respond_result)
