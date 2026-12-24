"""The presence loop: how the assistant grows and keeps in touch."""
from __future__ import annotations

import asyncio
import logging
import threading
import time

from aiohttp import web

import automation_writer
import baselines
import chat_session
import conversations
import deliveries
import engine
import household
import night_jobs
import occasions
import personality
import presence
import run_queue
import settings_store
import textclip

import areas.dispatch as dispatch_area
import areas.notify as notify_area
import areas.resident_look as resident_look_area
import areas.understanding as understanding_area
import areas.voice as voice_area
from areas.options import _answer, eff_model, log_safe
from areas.common import (
    _NAMES, _beat, _claude, _findings_notify_target, _now_line, _quiet_hours,
    _quiet_now, _record_usage,
)
from areas.jobs import LEDGER, _ran_tier

log = logging.getLogger("brain")


async def h_personality_growth(request: web.Request) -> web.Response:
    """POST {text}: one dated growth entry (the `note_personality_change`
    MCP tool, from a conversation about who brAIn is)."""
    body = await voice_area._personality_body(request)
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise web.HTTPBadRequest(text="say what changed, as {text}")
    refusal = await asyncio.to_thread(personality.growth_refusal, text)
    if refusal:
        raise web.HTTPBadRequest(text=refusal)
    before = await asyncio.to_thread(personality.identity)
    try:
        entry = await asyncio.to_thread(personality.add_growth, text)
    except (ValueError, OSError):
        log.exception("could not record a personality change")
        raise web.HTTPInternalServerError(
            text="brAIn could not record that; the add-on log says why.")
    await asyncio.to_thread(voice_area._voice_settled, before.get("voice") or "")
    await asyncio.to_thread(voice_area._write_terminal_prompt)
    return web.json_response({"ok": True, "entry": entry})


async def _learned_changed() -> web.Response:
    """After any change to the learned paragraph: the next terminal window
    carries it, and the page gets the personality."""
    await asyncio.to_thread(voice_area._write_terminal_prompt)
    return web.json_response(await asyncio.to_thread(personality.payload))


async def h_personality_learned_put(request: web.Request) -> web.Response:
    """PUT {text}: the household corrects the paragraph brAIn keeps about
    how it has learned to be here. Saved as theirs (`by: household`), the
    version it replaces kept for Undo. Their words are theirs: only the
    length is checked, not what the nightly run's own are held to."""
    body = await voice_area._personality_body(request)
    text = body.get("text")
    refusal = await asyncio.to_thread(personality.learned_refusal, text)
    if refusal:
        raise web.HTTPBadRequest(text=refusal)
    try:
        await asyncio.to_thread(personality.set_learned, text,
                                personality.HOUSEHOLD)
    except (ValueError, OSError):
        log.exception("could not save the learned paragraph")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    return await _learned_changed()


async def h_personality_learned_undo(request: web.Request) -> web.Response:
    """POST: back to the version before this one, in one press."""
    try:
        back = await asyncio.to_thread(personality.undo_learned)
    except OSError:
        log.exception("could not undo the learned paragraph")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    if not back:
        raise web.HTTPNotFound(text="there is no earlier version to go back to")
    return await _learned_changed()


async def h_personality_learned_delete(request: web.Request) -> web.Response:
    """DELETE: clear the paragraph. The version cleared is kept for Undo."""
    try:
        await asyncio.to_thread(personality.clear_learned)
    except OSError:
        log.exception("could not clear the learned paragraph")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    return await _learned_changed()


# ---------------------------------------------------------------------------
# The presence loop — how the assistant grows, and how it keeps in touch
# ---------------------------------------------------------------------------
#
# `presence.py` holds the budget, the store and the strict reading of the
# nightly answer; this is where it meets the house: the bus (an arrival,
# a phone's button), one run a night through the run queue, and
# delivery through the household's own notify target and, when Speak first
# is on, its own voice satellites. Off — Personality or the Learning loop
# switched off in Features — every entry point returns before it reads
# anything, so nothing runs and nothing is sent.

PRESENCE_POLL_S = 5 * 60
PRESENCE_FIRST_DELAY_S = 10 * 60
# An arrival is greeted a few minutes after the tracker says home, so the
# person is through the door and in a room when it is said.
PRESENCE_ARRIVAL_DELAY_S = 3 * 60
PRESENCE_STATE: dict = {"running": False, "last_error": "", "sent": 0,
                        "last_skip": ""}
# Tasks the bus started, held so they are not collected mid-flight.
PRESENCE_TASKS: set = set()
_PRESENCE_LOCK = threading.Lock()


def _presence_tz():
    try:
        return baselines.house_timezone()[0]
    except Exception:  # noqa: BLE001 — a clock we cannot read is UTC
        return None


def _presence_update(fn):
    """Read, change and write the store under one lock. Returns fn's
    answer."""
    with _PRESENCE_LOCK:
        state = presence.load()
        out = fn(state)
        presence.save(state)
        return out


async def _presence_read_house() -> dict:
    """States and services, one read each. `{}` when Home Assistant cannot
    be reached — which is "say nothing", never a guess."""
    import aiohttp
    import ha_data
    try:
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states")
            services = await ha_data._rest_get(session, "/services")
    except Exception as exc:  # noqa: BLE001
        log.info("presence could not read the house: %s", exc)
        return {}
    return {"states": states if isinstance(states, list) else [],
            "services": services if isinstance(services, list) else []}


def _presence_people(states: list[dict]) -> dict[str, dict]:
    """`{person id: {name, home, trackers}}` off one states read."""
    out: dict[str, dict] = {}
    for s in states or []:
        if not isinstance(s, dict):
            continue
        eid = str(s.get("entity_id") or "")
        if not eid.startswith("person."):
            continue
        attrs = s.get("attributes") if isinstance(s.get("attributes"), dict) \
            else {}
        trackers = attrs.get("device_trackers")
        out[eid] = {"name": str(attrs.get("friendly_name") or
                                eid.split(".", 1)[1].replace("_", " ").title()),
                    "home": str(s.get("state") or "") == "home",
                    "trackers": [str(t) for t in trackers]
                    if isinstance(trackers, list) else []}
    return out


def _presence_channel(pid: str, kind: str, house: dict, now: float) -> tuple:
    """Where a touch for this person may go: `("phone", service)`,
    `("speaker", satellite)` or `("", why not)`.

    The phone only when the household's notify target IS this person's
    own companion app (its tracker is one of theirs) — a greeting for one
    person is never pushed to somebody else's phone. A speaker only while
    Speak first is on (the household's yes to brAIn speaking in a room),
    in the freshest occupied room with a satellite, never a protected
    one, and never for a follow-up, which is about something one person
    said."""
    people = _presence_people(house.get("states") or [])
    person = people.get(pid) or {}
    service, _sev = _findings_notify_target()
    name = str(service or "").strip().removeprefix("notify.")
    if name.startswith("mobile_app_"):
        device = name[len("mobile_app_"):]
        if f"device_tracker.{device}" in person.get("trackers", []):
            return "phone", name
    if kind not in presence.SPOKEN_KINDS:
        return "", "a follow-up goes only to that person's own phone"
    if not dispatch_area._speak_enabled():
        return "", "no phone of theirs is the notify target, and Speak first is off"
    if not any(isinstance(d, dict) and d.get("domain") == "assist_satellite"
               and "announce" in (d.get("services") or {})
               for d in house.get("services") or []):
        return "", "this Home Assistant has no assist_satellite.announce"
    areas = {eid: str(row.get("area") or "") for eid, row in _NAMES.items()
             if isinstance(row, dict)}
    states = house.get("states") or []
    cast = household.roster(states, areas)
    sat = household.pick_satellite(cast, household.occupied_areas(
        states, areas, now))
    if sat is None:
        return "", "nobody is in a room with a voice satellite"
    if automation_writer.is_protected(
            sat["entity_id"], automation_writer.protected_patterns()):
        return "", f"{sat['entity_id']} is protected"
    return "speaker", sat["entity_id"]


async def _presence_deliver(pid: str, item: dict, house: dict,
                            now: float) -> dict | None:
    """Send one touch if the budget and a channel allow it. Returns the
    touch kept in the history, or None (and why, in `last_skip`)."""
    people = _presence_people(house.get("states") or [])
    person = people.get(pid)
    if not person:
        PRESENCE_STATE["last_skip"] = "that person is not in the house's list"
        return None
    kind = str(item.get("kind") or "")
    tz = _presence_tz()
    with _PRESENCE_LOCK:
        why = presence.may_touch(presence.load(), pid, kind, now, tz=tz,
                                 quiet=_quiet_hours(), home=person["home"])
    why = why or _quiet_now(now)
    if why:
        PRESENCE_STATE["last_skip"] = why
        return None
    channel, target = _presence_channel(pid, kind, house, now)
    if not channel:
        PRESENCE_STATE["last_skip"] = target
        return None
    words = personality.speak(str(item.get("text") or ""))
    if not words:
        return None
    delivery = ""
    touch_id = ""
    if channel == "phone":
        delivery = deliveries.new_id()
        # The touch is written first so the button carries its id; a send
        # that fails takes it back out.
        touch = await asyncio.to_thread(_presence_update, lambda s: presence.record_touch(
            s, pid, person["name"], item, channel, now, delivery=delivery))
        touch_id = touch["id"]
        ok = await notify_area._send_notification(
            [{"source": "presence", "severity": "info"}],
            message=(personality.assistant_name(), words),
            buttons=presence.buttons(touch_id), kind="presence",
            # This person's own phone, whatever the table says of others.
            delivery=delivery, service=_findings_notify_target()[0])
        if not ok:
            await asyncio.to_thread(_presence_update, lambda s: s.update(
                touches=[t for t in s.get("touches") or []
                         if t.get("id") != touch_id]))
            PRESENCE_STATE["last_skip"] = "the notification did not go"
            return None
    else:
        import ha_data
        try:
            await ha_data.call_core_service(
                "assist_satellite", "announce",
                {"entity_id": target,
                 "message": words[:household.SPOKEN_CHARS]}, timeout=15)
        except Exception as exc:  # noqa: BLE001
            PRESENCE_STATE["last_error"] = str(exc)[:200]
            log.warning("could not say a greeting aloud: %s", exc)
            return None
        touch = await asyncio.to_thread(_presence_update, lambda s: presence.record_touch(
            s, pid, person["name"], item, channel, now))
    PRESENCE_STATE["sent"] += 1
    PRESENCE_STATE["last_skip"] = ""
    log.info("presence: a %s for %s went by %s", kind,
             log_safe(person["name"]), channel)
    return touch


def _presence_on_bus(event_type: str, data: dict) -> None:
    """A person coming home, or a button pressed on one of brAIn's
    touches. Cheap and synchronous; anything slow is a task."""
    if not isinstance(data, dict):
        return
    if event_type == "mobile_app_notification_action":
        parsed = presence.parse_action(data.get("action"))
        if parsed:
            verb, touch_id = parsed
            _presence_update(lambda s: presence.react(
                s, touch_id, verb, time.time(), tz=_presence_tz()))
        return
    if event_type != "state_changed":
        return
    eid = str(data.get("entity_id") or "")
    if not eid.startswith("person."):
        return
    new = data.get("new_state") if isinstance(data.get("new_state"), dict) \
        else {}
    old = data.get("old_state") if isinstance(data.get("old_state"), dict) \
        else {}
    was, now_state = str(old.get("state") or ""), str(new.get("state") or "")
    if was == now_state or not was:
        return
    if not presence.active()[0]:
        return
    now = time.time()
    if was == "home":
        _presence_update(lambda s: presence.note_departure(s, eid, now))
        return
    if now_state != "home":
        return
    if not _presence_update(lambda s: presence.note_arrival(s, eid, now)):
        return
    try:
        task = asyncio.get_running_loop().create_task(
            _presence_arrival(eid, now))
    except RuntimeError:
        return
    PRESENCE_TASKS.add(task)
    task.add_done_callback(PRESENCE_TASKS.discard)


async def _presence_arrival(pid: str, arrived: float) -> dict | None:
    """Greet one arrival, once, if there is a greeting queued for them."""
    try:
        if PRESENCE_ARRIVAL_DELAY_S:
            await asyncio.sleep(PRESENCE_ARRIVAL_DELAY_S)
        if not presence.active()[0]:
            return None
        item = await asyncio.to_thread(
            lambda: presence.idea_for(presence.load(), pid, "arrival",
                                      time.time()))
        if not item:
            PRESENCE_STATE["last_skip"] = "no greeting was queued for them"
            return None
        house = await _presence_read_house()
        if not house:
            return None
        return await _presence_deliver(pid, item, house, time.time())
    except Exception as exc:  # noqa: BLE001 — a greeting is never a failure
        PRESENCE_STATE["last_error"] = str(exc)[:200]
        log.warning("presence: an arrival greeting failed: %s", exc)
        return None


def _presence_inputs(now: float, people: dict[str, str]) -> str:
    """The nightly run's prompt, from what brAIn already has."""
    tz = _presence_tz()
    state = presence.load()
    pers = personality.load()
    growth = [g.get("text") or "" for g in pers.get("growth") or []]
    titles: list[str] = []
    try:
        for row in conversations.listing(chat_session.WORK_DIR, 20, ("you",)):
            if now - float(row.get("modified") or 0) <= 2 * 86400:
                titles.append(str(row.get("title") or ""))
    except Exception as exc:  # noqa: BLE001
        log.debug("presence could not list conversations: %s", exc)
    try:
        exchanges = _presence_exchanges(now)
    except Exception as exc:  # noqa: BLE001 — no exchanges is a thinner night
        log.debug("presence could not read the conversations: %s", exc)
        exchanges = []
    answered = presence.answer_counts(deliveries.fold(now), now)
    try:
        upcoming = occasions.lines(occasions.load(), understanding_area._house_date(now))
    except Exception:  # noqa: BLE001
        upcoming = []
    return presence.prompt(
        state, people, now, tz=tz, name=personality.assistant_name(pers),
        persona_line=personality.tagline(pers.get("persona")),
        persona=textclip.clip(pers.get("persona") or "",
                              personality.VOICE_PERSONA_CHARS),
        learned=pers["learned"]["text"],
        learned_by=pers["learned"].get("by") or "",
        growth=growth, titles=titles, answered=answered,
        exchanges=exchanges, tuning=presence.tuning_answers(state),
        occasions=upcoming, now_line=_now_line(now))


def _presence_exchanges(now: float) -> list[dict]:
    """What the household said to brAIn in Ask lately and what it answered,
    oldest first, inside the reflection's budget (`presence.budget_
    exchanges`). Only conversations a person started ("you": the chat and
    the terminal), read from the CLI's own transcripts on this machine;
    nothing brAIn ran by itself, and no tool traffic."""
    rows: list[dict] = []
    listed = conversations.listing(chat_session.WORK_DIR, 12, ("you",))
    # Oldest conversation first, so the newest exchange is last.
    for conv in reversed(listed):
        if now - float(conv.get("modified") or 0) > presence.EXCHANGE_DAYS * 86400:
            continue
        events = conversations.transcript(
            chat_session.WORK_DIR, str(conv.get("id") or ""),
            presence.PROMPT_EXCHANGES * 12, pictures=False)
        rows += presence.exchanges_from(events)
    return presence.budget_exchanges(rows)


async def _presence_reflect(now: float, people: dict[str, str], *,
                            pressed: bool = False) -> dict:
    """The one run a night: the learned paragraph, growth notes, tomorrow's
    ideas and the questions it would like to ask.

    ``pressed`` is "Take this in now" (⚙ › Personality): the same run, the
    same prompt and the same reading of its answer, made because somebody
    asked, and only the paragraph is taken from it — the night's ideas,
    notes and questions stay the night's, so a press never spends a touch
    or stacks the queue."""
    prompt = await asyncio.to_thread(_presence_inputs, now, people)
    result = await _claude(
        engine.run_claude, prompt, presence.SYSTEM, eff_model(),
        presence.REFLECT_TIMEOUT_S, presence.REFLECT_MAX_TURNS, "presence",
        job="presence", schema=presence.SCHEMA,
        priority=run_queue.PRESS if pressed else run_queue.SCHEDULED)
    # Its own id in the usage ledger: "presence" is also a shipped card's,
    # and an id that names two things puts one of them in the wrong place
    # on ⚙ › Model & usage (`usage_store.SPEND_IDS`).
    cost = await asyncio.to_thread(_record_usage, result, "presence-reflect")
    LEDGER.record("presence", int(cost.get("total") or 0), now,
                  tier=_ran_tier(result, "presence"))
    if not result.get("ok"):
        return {"ok": False,
                "error": str(result.get("error") or "no answer")[:200]}

    def write() -> dict:
        pers = personality.load()
        recent = [g.get("text") or "" for g in
                  (pers.get("growth") or [])[-20:]]
        name = personality.assistant_name(pers)

        def apply(state: dict) -> dict:
            parsed = presence.parse_reflection(
                _answer(result), people, state, recent_growth=recent,
                name="" if name == personality.DEFAULT_NAME else name,
                learned_now=pers["learned"]["text"])
            # Every answer the household gave was in this run's prompt.
            presence.note_absorbed(state, now)
            if pressed:
                return {"parsed": parsed, "ideas": 0, "notes": 0,
                        "questions": 0}
            ideas = presence.add_ideas(state, parsed["ideas"], people, now)
            notes = presence.add_notes(state, parsed["notes"], people, now)
            asked = presence.add_questions(state, parsed["questions"], now)
            return {"parsed": parsed, "ideas": ideas, "notes": notes,
                    "questions": asked}

        got = _presence_update(apply)
        grown = presence.write_growth(got["parsed"]["growth"], now) \
            if personality.writable() and not pressed else 0
        # The paragraph: written whole or not at all, and a refusal — here
        # or in the reading above — is the night's result, said in ⚙.
        revised, why = False, got["parsed"]["learned_refused"]
        if got["parsed"]["learned"] and personality.writable():
            revised, why = presence.write_learned(
                got["parsed"]["learned"], now, people.values())
        return {"ok": True, "growth": grown, "ideas": got["ideas"],
                "notes": got["notes"], "refused": got["parsed"]["refused"],
                "questions": got["questions"],
                "learned": revised, "learned_refused": why}

    out = await asyncio.to_thread(write)
    if out.get("growth") or out.get("learned"):
        await asyncio.to_thread(voice_area._write_terminal_prompt)
    if out.get("learned_refused"):
        log.info("presence: the revised paragraph was not kept (%s); the "
                 "stored one stands", out["learned_refused"])
    log.info("presence: reflected%s — %s, %d growth note(s), %d idea(s), %d "
             "question(s), %d refused", " on a press" if pressed else "",
             "the paragraph revised" if out["learned"]
             else "the paragraph as it was", out["growth"], out["ideas"],
             out["questions"], out["refused"])
    return out


async def _presence_pass(now: float) -> dict:
    """One pass: read the ledger's answers, reflect when due, and send
    what is due. Off, nothing at all."""
    on, why = presence.active()
    if not on:
        return {"off": why}
    tz = _presence_tz()
    folded = await asyncio.to_thread(deliveries.fold, now)
    await asyncio.to_thread(_presence_update,
                            lambda s: presence.absorb(s, folded, now))
    state = await asyncio.to_thread(presence.load)
    out: dict = {}
    reflect_now = (presence.reflect_due(state, now, tz=tz)
                   and not night_jobs.skipped("reflect", now))
    due = presence.due_ideas(state, now, tz=tz)
    if not reflect_now and not due:
        return out
    house = await _presence_read_house()
    if not house:
        return {"held": "Home Assistant could not be read"}
    people = {pid: p["name"] for pid, p in
              _presence_people(house["states"]).items()}
    if reflect_now and people:
        held = resident_look_area._resident_gate(await asyncio.to_thread(settings_store.load))
        if held:
            result = {"held": held}
        else:
            try:
                result = await _presence_reflect(now, people)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc)[:200]}
        await asyncio.to_thread(_presence_update, lambda s: presence.note_reflected(
            s, now, result))
        out["reflect"] = result
    for pid, item in due:
        if await _presence_deliver(pid, item, house, now):
            out["sent"] = out.get("sent", 0) + 1
            break   # one at a time: the house gap holds the rest anyway
    return out


async def _presence_loop() -> None:
    await asyncio.sleep(PRESENCE_FIRST_DELAY_S)
    while True:
        _beat("presence")
        if not PRESENCE_STATE["running"]:
            PRESENCE_STATE["running"] = True
            try:
                await _presence_pass(time.time())
                PRESENCE_STATE["last_error"] = ""
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
                PRESENCE_STATE["last_error"] = str(exc)[:200]
                log.warning("the presence pass failed: %s", exc)
            finally:
                PRESENCE_STATE["running"] = False
        await asyncio.sleep(PRESENCE_POLL_S)


async def h_presence_get(request: web.Request) -> web.Response:
    """⚙ › Personality's "How it is growing": its own notes are in the
    personality payload; this is the people, the queue and the history."""
    return web.json_response(await asyncio.to_thread(_presence_payload))


def _presence_said(state: dict, now: float) -> list[dict]:
    """What brAIn really said lately (`presence.said_lately`): its touches
    and, off the delivery ledger, the brief, the weekly report and the
    notifications whose words it wrote. An unreadable ledger is those
    lines left out."""
    try:
        folded = deliveries.fold(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("presence could not read the delivery ledger: %s", exc)
        folded = None
    return presence.said_lately(state, folded, now, tz=_presence_tz())


def _presence_payload(ack: str = "") -> dict:
    """⚙ › Personality's two sections the presence loop owns: "Shape
    <name>" (`tuning`, only while the loop is on: off, the page says so in
    one line and shows nothing else) and "How <name> is growing"."""
    tz = _presence_tz()
    now = time.time()
    on, why = presence.active()
    state = presence.load()
    out = presence.payload(state, now, tz=tz, on=on, why=why)
    out["name"] = name = personality.assistant_name()
    if on:
        out["tuning"] = presence.tuning_payload(
            state, _presence_said(state, now), now, tz=tz)
        out["tuning"]["ack"] = personality.speak(ack)
        out["tuning"]["taking"] = bool(PRESENCE_STATE.get("taking"))
    out["row"] = presence.waiting_line(state, now, name) if on else ""
    return out


PRESENCE_TUNING_OFF = ("That is switched off: it needs Personality and the "
                       "Learning loop on in Features.")


async def h_presence_tune(request: web.Request) -> web.Response:
    """POST {question, answer}: one thing the household settled about how
    brAIn should be, recorded from a conversation brAIn led (`brain tune`,
    which the "Talk it through" conversation is told to run). Kept with
    the answers given on the page, and read by the next reflection."""
    body = await voice_area._personality_body(request)
    question, answer = body.get("question"), body.get("answer")
    if not isinstance(question, str) or not isinstance(answer, str) \
            or not question.strip() or not answer.strip():
        raise web.HTTPBadRequest(text="send {question, answer} as text")
    if not (await asyncio.to_thread(presence.active))[0]:
        raise web.HTTPConflict(text=PRESENCE_TUNING_OFF)
    now = time.time()
    row = await asyncio.to_thread(_presence_update, lambda s: presence.add_answer(
        s, question, answer, now, "ask"))
    if row is None:
        raise web.HTTPBadRequest(text="send {question, answer} as text")
    return web.json_response({"ok": True, "answer": row})


async def h_presence_take_in(request: web.Request) -> web.Response:
    """POST: "Take this in now". The reflection's paragraph revision, made
    because somebody pressed: the same job through the run queue and the
    same refusals. A press needs only a credential, as every pressed run
    does (`_maint_pressed_refusal`): the budget and the pause on automatic
    runs are for runs nobody asked for. When no run can be made the answer
    says why, in a sentence, and nothing changed."""
    def held(why: str) -> web.Response:
        return web.json_response({"ok": False, "why": why})

    on, why = await asyncio.to_thread(presence.active)
    if not on:
        return held(why[:1].upper() + why[1:] + ".")
    if PRESENCE_STATE.get("taking"):
        return held("I am already taking them in.")
    if not engine.get_auth():
        return held("I cannot make a run right now: there is no Claude "
                    "sign-in yet. Sign in under ⚙ and press again.")
    house = await _presence_read_house()
    people = {pid: p["name"] for pid, p in
              _presence_people(house.get("states") or []).items()}
    if not people:
        return held("I could not read Home Assistant just now, so I "
                    "cannot tell who lives here. Nothing changed.")
    PRESENCE_STATE["taking"] = True
    try:
        result = await _presence_reflect(time.time(), people, pressed=True)
    except Exception as exc:  # noqa: BLE001 — said, never a 500
        log.warning("presence: taking the answers in failed: %s", exc)
        result = {"ok": False, "error": str(exc)[:200]}
    finally:
        PRESENCE_STATE["taking"] = False
    if not result.get("ok"):
        log.info("presence: the pressed run did not answer: %s",
                 result.get("error"))
        return held("The run did not come back with an answer. Nothing "
                    "changed; the add-on log says why.")
    if result.get("learned"):
        said = "Taken in. The paragraph below is my new one; Undo steps back."
    elif result.get("learned_refused"):
        said = ("I read them, but my revision was not kept, because "
                f"{result['learned_refused']}. Nothing changed.")
    else:
        said = ("I read them and my paragraph already says it. Nothing "
                "changed.")
    return web.json_response({
        "ok": True, "said": personality.speak(said),
        "changed": bool(result.get("learned")),
        "personality": await asyncio.to_thread(personality.payload),
        "presence": await asyncio.to_thread(_presence_payload)})


async def h_presence_post(request: web.Request) -> web.Response:
    """POST {do, …}: skip an idea, never this kind, bring a kind back,
    remove a note, react to a touch, or remove one of its own growth
    notes. Each answers with the section's payload."""
    body = await voice_area._personality_body(request)
    do = body.get("do")
    pid = str(body.get("person") or "")
    now = time.time()
    tz = _presence_tz()
    if do == "growth_remove":
        gone = await asyncio.to_thread(personality.remove_growth,
                                       body.get("at"), body.get("text"))
        if not gone:
            raise web.HTTPNotFound(text="that note is not there any more")
        await asyncio.to_thread(voice_area._write_terminal_prompt)
        return web.json_response({"ok": True,
                                  "personality": await asyncio.to_thread(
                                      personality.payload)})
    # "Shape <name>": an answer to its question, Skip, Don't ask this, a
    # verdict on a line it said, and Remove on an answer already given.
    said = await asyncio.to_thread(
        lambda: _presence_said(presence.load(), now)) \
        if do == "tune_feedback" else []
    verdict = str(body.get("verdict") or "")
    tune = {
        "tune_answer": (lambda s: presence.answer_question(
            s, str(body.get("id") or ""), str(body.get("answer") or ""), now),
            presence.ACK_ANSWER),
        "tune_skip": (lambda s: presence.pass_question(
            s, str(body.get("id") or ""), False, now), presence.ACK_SKIP),
        "tune_retire": (lambda s: presence.pass_question(
            s, str(body.get("id") or ""), True, now), presence.ACK_RETIRE),
        "tune_feedback": (lambda s: presence.give_feedback(
            s, said, str(body.get("key") or ""), verdict,
            str(body.get("text") or ""), now),
            presence.ACK_FEEDBACK.get(verdict, "")),
        "tune_remove": (lambda s: presence.remove_answer(
            s, str(body.get("id") or "")), ""),
    }
    if isinstance(do, str) and do in tune:
        if not (await asyncio.to_thread(presence.active))[0]:
            raise web.HTTPConflict(text=PRESENCE_TUNING_OFF)
        change, ack = tune[do]
        if not await asyncio.to_thread(_presence_update, change):
            raise web.HTTPNotFound(text="that is not there any more")
        return web.json_response(
            await asyncio.to_thread(_presence_payload, ack))
    actions = {
        "skip": lambda s: presence.skip_idea(s, pid, str(body.get("id") or "")),
        "never": lambda s: (presence.retire(s, pid, str(body.get("kind") or ""),
                                            now), True)[1]
        if body.get("kind") in presence.KINDS else False,
        "bring_back": lambda s: presence.unretire(s, pid,
                                                  str(body.get("kind") or "")),
        "note_remove": lambda s: presence.remove_note(
            s, pid, str(body.get("id") or "")),
        "react": lambda s: presence.react(
            s, str(body.get("id") or ""), str(body.get("reaction") or ""),
            now, tz=tz) is not None
        if body.get("reaction") in presence.REACTIONS else False,
    }
    if do not in actions:
        raise web.HTTPBadRequest(text="send {do: skip|never|bring_back|"
                                      "note_remove|react|growth_remove}")
    done = await asyncio.to_thread(_presence_update, actions[do])
    if not done:
        raise web.HTTPNotFound(text="that is not there any more")
    return await h_presence_get(request)


def routes(app: web.Application) -> None:
    app.router.add_post("/api/personality/growth", h_personality_growth)
    app.router.add_put("/api/personality/learned", h_personality_learned_put)
    app.router.add_delete("/api/personality/learned",
                          h_personality_learned_delete)
    app.router.add_post("/api/personality/learned/undo",
                        h_personality_learned_undo)
    app.router.add_get("/api/presence", h_presence_get)
    app.router.add_post("/api/presence", h_presence_post)
    app.router.add_post("/api/presence/tuning", h_presence_tune)
    app.router.add_post("/api/presence/tuning/take-in", h_presence_take_in)
