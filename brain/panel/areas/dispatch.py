"""The dispatcher: who hears a finding, on what, in what words, and the delivery ledger."""
from __future__ import annotations

import asyncio
import logging
import re
import time

from aiohttp import web

import automation_writer
import baselines
import card_ends
import decision_trail
import deliveries
import dispatch
import engine
import facts_store
import findings_store
import household
import notify_router
import numfmt
import personality
import rhythm
import run_queue
import settings_store
import textclip

import areas.chat_context as chat_context_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.presence_loop as presence_loop_area
import areas.resident_look as resident_look_area
import areas.signals_in as signals_in_area
import areas.startup as startup_area
import areas.voice as voice_area
from areas.options import _answer, eff_model
from areas.common import (
    _NAMES, _claude, _clock_at, _findings_notify_target, _json_body,
    _house_asleep, _local_now, _notify_route, _quiet_hours, _quiet_now,
)

log = logging.getLogger("brain")


def _not_said_before(rows: list[dict], now: float) -> list[dict]:
    """The rows whose subject no phone has been told about this week; the
    rest are noted on the decision trail with the day they were said."""
    try:
        sent = deliveries.fold(now) or []
    except Exception as exc:  # noqa: BLE001 — no ledger is no memory of it
        log.debug("could not read the delivery ledger: %s", exc)
        return rows
    keep, told = [], []
    for row in rows:
        earlier = notify_router.said_before(row, sent, now)
        if earlier is None:
            keep.append(row)
            continue
        day = numfmt.day(earlier.get("at") or now, now=now)
        told.extend(decision_trail.rows_for(
            [row], "said_before", f"a phone was told about this on {day}"))
    if told:
        decision_trail.note_many(told)
    return keep


async def _announce_findings(created: list[dict]) -> None:
    """Push newly-created findings out, or hold them until morning.

    Only ever handed the CREATED list — add_many dedupes against every
    status and the settled ledger, so a re-reported problem cannot ring the
    phone twice, and there is nothing to announce at startup because a
    replayed store creates nothing.

    Three tiers, decided per row by `notify_router.tier_of`. **Escalate**
    is `critical` severity and a `now` producer — a leak, a freeze, a hub
    that has stopped answering — and it goes out immediately whatever the
    hour, and then asks again on a ladder until somebody answers it.
    **Notify** is everything else above the floor: once, held through the
    night unless it is urgent, which is exactly what every release before
    this one did with the whole set. **Quiet** is below the floor, and it
    is not lost — the row is on the Findings tab, in `todo.brain` and in
    Home Assistant's own Repairs, which are places somebody looks rather
    than places that interrupt.

    Inside quiet hours the notify tier splits by
    `notify_router.urgency_of`, which is a different axis from severity: a
    `critical` battery forecast is three weeks away and a `warning` about
    a boiler that has stopped answering is now. The severity floor is
    applied FIRST, so a row nobody wanted notifying about is not held
    either — otherwise it would simply arrive in the morning digest
    instead.

    A failed delivery is a log line, never an error: the finding is already
    safe on the list, and the notification is the courtesy copy.

    Rows whose kinds go to different phones, or keep different hours, are
    announced apart (`notify._by_route`).
    """
    for rows in notify_area._by_route(created or []):
        await _announce_rows(rows, notify_area._kind_of(rows[0]))


async def _announce_rows(created: list[dict], kind: str) -> None:
    """`_announce_findings` for rows that share a route, `kind`'s."""
    min_severity = _findings_notify_target()[1]
    if not _notify_route(kind).phones:
        # The one silence a person cannot see from anywhere else: a phone
        # that never rang because nothing was set to ring it.
        decision_trail.note_many(decision_trail.rows_for(
            created, "no_target", "no notification service is set"))
        return
    tiers = notify_router.classify(created, min_severity)
    escalating, once = tiers["escalate"], tiers["notify"]
    if tiers.get("quiet"):
        decision_trail.note_many(decision_trail.rows_for(
            tiers["quiet"], "notify_quiet",
            f"below your notification floor ({min_severity}); it is on "
            "Needs you"))
    if not escalating and not once:
        return

    now = time.time()
    if escalating:
        # Quiet hours do not hold these and are not meant to: the window
        # protects a bedroom from a battery three weeks from dying, and
        # a freeze warning at 3am is when it is wanted.
        heard: dict = {}
        await notify_area._send_notification(escalating, heard=heard)
        started = notify_router.begin_escalation(escalating, now)
        await notify_area._urgent_missed(escalating, heard)
        log.info("escalating %d of %d critical finding(s)",
                 started, len(escalating))

    if not once:
        return
    # Said once: a subject a phone was told about this week is not sent
    # again unless something about it is new — another device, a worse
    # severity (#639). It is on the list either way.
    once = await asyncio.to_thread(_not_said_before, once, now)
    if not once:
        return
    # A row that is only any use before the night goes out now or not at all,
    # and never waits on the dispatcher.
    evening = [f for f in once if f.get("source") in notify_router.EVENING_ONLY]
    if evening:
        once = [f for f in once if f not in evening]
        quiet = _quiet_now(now, kind)
        if quiet:
            decision_trail.note_many(decision_trail.rows_for(
                evening, "dispatch_list",
                f"it was for before the night, and {quiet}"))
        else:
            await notify_area._send_notification(evening)
        if not once:
            return
    # Said aloud in the room somebody is in, when it is switched on and the
    # row is serious, urgent and a check's own sentence — before the phone,
    # and never instead of it (`_speak_first`, off by default).
    await _speak_first(once, now)
    # The dispatcher decides the notify tier's timing and words, AFTER the
    # escalating rows above have gone out — it never sees one. Whatever it
    # could not decide comes back and is sent exactly as below.
    once = await _dispatch_notify_tier(once, now)
    if not once:
        return
    quiet = _quiet_now(now, kind)
    if not quiet:
        await notify_area._send_notification(once)
        return

    # Inside the quiet hours, or while the alarm says the house is asleep,
    # only the urgent get through, and the rest
    # are HELD rather than dropped: they are on the Findings tab either
    # way, and a notifier that silently decides some problems were not
    # worth mentioning is one nobody can reason about.
    urgent = [f for f in once if _rings_now(f, now)]
    later = [f for f in once if not _rings_now(f, now)]
    if urgent:
        await notify_area._send_notification(urgent)
    if later:
        decision_trail.note_many(decision_trail.rows_for(
            later, "quiet_hold", f"held until the morning because {quiet}"))
        depth = notify_router.hold(_with_kind(later), now)
        log.info("held %d finding(s) until the morning because %s "
                 "(%d waiting)", len(later), quiet, depth)


# ---------------------------------------------------------------------------
# Who hears what, when, in what words — the dispatcher, the delivery ledger
# and the learned suggestions (W2D)
# ---------------------------------------------------------------------------
#
# `_announce_findings` above keeps the tiers and the transport; what is
# here decides the NOTIFY tier's timing and words (`dispatch.py`), records
# what every message became (`deliveries.py`), and once a week asks the
# household whether a kind of message it keeps swiping away should wait
# for the morning (`notify_learn.py`). Every model answer is checked in
# `dispatch.parse`; every way the dispatcher can fail hands the row back
# to the deterministic path, which sends it exactly as it always did.

DISPATCH_STATE: dict = {
    "runs": 0, "fallbacks": 0, "last_at": 0, "last_fallback": "",
    "last_error": "", "decisions": {}, "words_refused": 0,
    "rows_deterministic": 0,
}
NOTIFY_LEARN_STATE: dict = {"last_at": 0, "filed": 0, "last_error": "",
                            "last_filed": []}
NOTIFY_LEARN_KEY = "notify_learn_last"
NOTIFY_LEARN_POLL_S = 6 * 60 * 60
NOTIFY_LEARN_FIRST_DELAY_S = 15 * 60


def _delivery_kind(rows: list[dict], held: bool, min_severity: str) -> str:
    """What a message was, when its caller did not say: a release from the
    hold queue, or the tier its rows are in — one row escalating makes the
    message an escalation, which is what the ledger is asked about."""
    if held:
        return "held"
    try:
        if any(notify_router.tier_of(r, min_severity) == "escalate"
               for r in rows if isinstance(r, dict)):
            return "escalate"
    except Exception:  # noqa: BLE001 — a label, never a reason to not send
        pass
    return "notify"


def _dispatch_names() -> dict[str, str]:
    """`{entity_id: friendly name}` off the last checks pass — the map the
    feed already reads, never a registry fetch for the dispatcher's sake."""
    return {eid: str(row.get("name") or "") for eid, row in _NAMES.items()
            if isinstance(row, dict) and row.get("name")}


def _dispatch_fallback(reason: str) -> None:
    DISPATCH_STATE["fallbacks"] += 1
    DISPATCH_STATE["last_fallback"] = reason
    log.info("the dispatcher stood down (%s); sending the deterministic way",
             reason)


def _with_kind(rows: list[dict]) -> list[dict]:
    """Rows as the hold queue takes them, each saying who it is for."""
    return [{**r, "notify_kind": notify_area._kind_of(r)} for r in rows]


def _rings_now(row: dict, now: float) -> bool:
    """Whether a message about this row goes out now. An urgent one always
    does. The alarm's night holds less than the hours somebody set: a case
    with high stakes still rings through it."""
    kind = notify_area._kind_of(row)
    if notify_router.urgency_of(row) == "now" or not _quiet_now(now, kind):
        return True
    tz, _name = baselines.house_timezone()
    return row.get("stakes") == "high" and not notify_router.in_quiet_hours(
        now, *_quiet_hours(kind), tz)


def _deterministic_line(row: dict, now: float, quiet: tuple, tz) -> str:
    """What `_announce_findings` would do with this row on its own — shown
    to the dispatcher as the answer it is improving on."""
    if _rings_now(row, now):
        return "sent now"
    start, end = quiet
    if notify_router.in_quiet_hours(now, start, end, tz):
        return f"held until {int(end):02d}:00, when the quiet hours end"
    return "held until the alarm is no longer armed for the night"


async def _dispatch_notify_tier(rows: list[dict], now: float) -> list[dict]:
    """Decide the notify tier's timing and words. Returns the rows it did
    NOT decide, for the deterministic path to send as it always has.

    Every way this can fail returns its whole batch: the three gates every
    scheduled Claude run answers to (`_resident_gate`), a batch past
    `dispatch.MAX_ROWS`, a run that failed or timed out, and a reply
    `dispatch.parse` cannot read. Never `feed_only` on a failure — an outage
    of the dispatcher must not be an outage of the notifier. Never raises.
    """
    if not rows:
        return rows
    try:
        settings = settings_store.load()
        gate = resident_look_area._resident_gate(settings)
        if gate:
            _dispatch_fallback(gate)
            return rows
        if len(rows) > dispatch.MAX_ROWS:
            _dispatch_fallback(f"{len(rows)} rows is past the batch cap")
            return rows
        # One batch is one route, so its first row's hours are all of theirs.
        start, end = _quiet_hours(notify_area._kind_of(rows[0]))
        tz, tz_name = baselines.house_timezone()
        try:
            wake = rhythm.wake_minute(rhythm.profile(), _local_now(now))
        except Exception:  # noqa: BLE001 — no rhythm is the fallback hour
            wake = None
        has_quiet = start is not None and end is not None and start != end
        morning_at = dispatch.next_morning(now, tz, end if has_quiet else None,
                                           wake)
        names = _dispatch_names()
        house = _house_asleep(now)
        history = await asyncio.to_thread(deliveries.recent, now)
        prompt = dispatch.frame(
            rows, policy=settings_store.notify_policy_text(settings), now=now,
            tz=tz, tz_name=tz_name, quiet=(start, end), history=history,
            asleep=house["why"] if house["source"] == "alarm" else "",
            names=names, morning_at=morning_at,
            deterministic={int(r.get("ts") or 0):
                           _deterministic_line(r, now, (start, end), tz)
                           for r in rows})
    except Exception as exc:  # noqa: BLE001 — see the docstring
        DISPATCH_STATE["last_error"] = str(exc)[:200]
        _dispatch_fallback("the batch could not be framed")
        return rows
    DISPATCH_STATE["runs"] += 1
    DISPATCH_STATE["last_at"] = int(now)
    try:
        # The wait includes the queue's: a dispatcher that cannot get a
        # seat in time falls back to the fixed path like any failure.
        result = await asyncio.wait_for(_claude(
            engine.run_claude, prompt,
            # The lock-screen words are brAIn's own voice; an escalating
            # row never reaches this run, so nothing here is the safety lane.
            await asyncio.to_thread(voice_area._voiced, dispatch.SYSTEM), eff_model(),
            dispatch.TIMEOUT_S, 2, "dispatch", job=dispatch.JOB,
            schema=dispatch.SCHEMA, priority=run_queue.SCHEDULED),
            dispatch.TIMEOUT_S + 30)
    except Exception as exc:  # noqa: BLE001 — a timeout included
        DISPATCH_STATE["last_error"] = (str(exc) or type(exc).__name__)[:200]
        _dispatch_fallback("the run failed")
        return rows
    if not isinstance(result, dict) or not result.get("ok"):
        DISPATCH_STATE["last_error"] = str(
            (result or {}).get("error") or "no reply")[:200]
        _dispatch_fallback("the run failed")
        return rows
    decisions = dispatch.parse(_answer(result), rows, now=now, tz=tz,
                               morning_at=morning_at, names=names)
    if decisions is None:
        DISPATCH_STATE["last_error"] = "the reply could not be read"
        _dispatch_fallback("the reply could not be read")
        return rows
    DISPATCH_STATE["last_error"] = ""
    left: list[dict] = []
    send_now: list[dict] = []
    holds: list[dict] = []
    words: dict[int, tuple[str, str]] = {}
    unsaid: list[dict] = []
    counts = DISPATCH_STATE["decisions"]
    for row in rows:
        ts = int(row.get("ts") or 0)
        decided = decisions.get(ts)
        if decided is None:
            left.append(row)
            continue
        counts[decided["deliver"]] = counts.get(decided["deliver"], 0) + 1
        if decided["words"]:
            words[ts] = decided["words"]
        elif decided["words_refused"]:
            DISPATCH_STATE["words_refused"] += 1
        if decided["deliver"] == "now":
            send_now.append(row)
        elif decided["deliver"] in ("hold_until", "digest"):
            title, body = decided["words"] or ("", "")
            holds.append({"finding": _with_kind([row])[0],
                          "until": decided["until"],
                          "title": title, "body": body})
            leaves = (f"held until {_local_now(decided['until']):%A} "
                      f"{_clock_at(decided['until'])}")
            unsaid.extend(decision_trail.rows_for(
                [row], "dispatch_hold",
                ": ".join(p for p in (leaves, decided["why"]) if p)))
        else:
            # feed_only: nothing is sent. The row is on the Findings tab, in
            # `todo.brain` and in Repairs, which is where it was always going
            # to be; `dispatch.parse` has already refused this on a critical
            # row.
            unsaid.extend(decision_trail.rows_for(
                [row], "dispatch_list",
                decided["why"] or "left on the list, with no message"))
    DISPATCH_STATE["rows_deterministic"] += len(left)
    try:
        if send_now:
            await notify_area._send_notification(
                send_now, message=dispatch.compose_batch(
                    await asyncio.to_thread(findings_store.outbound, send_now),
                    words),
                kind="notify", dispatched=True)
        if holds:
            depth = await asyncio.to_thread(notify_router.hold_timed, holds,
                                            now)
            log.info("the dispatcher held %d finding(s) (%d waiting)",
                     len(holds), depth)
        if unsaid:
            decision_trail.note_many(unsaid, now)
    except Exception as exc:  # noqa: BLE001 — never lose the rows over this
        log.warning("dispatching failed (%s); sending the deterministic way",
                    exc)
        return rows
    return left


def _dispatch_diagnostics() -> dict:
    """What the dispatcher decided, what the ledger holds and what the
    household has been asked — the three silent halves of who hears what.
    A dispatcher that always stands down and one that is working send the
    same messages, so the fallbacks and their last reason are the payload."""
    try:
        ledger = deliveries.summary()
    except Exception as exc:  # noqa: BLE001 — a diagnostics row, not a fault
        ledger = {"available": False, "error": str(exc)[:120]}
    try:
        learned = len(settings_store.load().get("notify_policy_learned") or [])
        has_policy = bool(settings_store.load().get("notify_policy"))
    except Exception:  # noqa: BLE001
        learned, has_policy = 0, False
    return {
        "dispatch": {**{k: v for k, v in DISPATCH_STATE.items()
                        if k != "decisions"},
                     "decisions": dict(DISPATCH_STATE["decisions"]),
                     "policy_set": has_policy, "learned_clauses": learned,
                     "timed_holds": sum(
                         1 for r in notify_router.load_queue()
                         if notify_router.held_until(r)),
                     "next_hold_at": int(notify_router.next_hold_at())},
        "deliveries": ledger,
        "suggestions": dict(NOTIFY_LEARN_STATE),
        "speak_first": {
            "enabled": bool(_speak_enabled()),
            **{k: v for k, v in SPEAK_STATE.items() if k != "said"},
            "last_at": int(SPEAK_STATE.get("last_at") or 0)},
    }


# Speak first (W2D stretch): announce an urgent, serious house-check finding
# on the satellite in the room somebody is in. Off by default; announce
# only — see `household.py` for why it does not yet listen for an answer.
SPEAK_STATE: dict = {"spoken": 0, "last_at": 0.0, "last_reason": "",
                     "last_error": "", "said": {}}
# A voice in the room is louder than a phone in a pocket, so it is rationed:
# one announcement per this long, and one per finding ever.
SPEAK_SPACING_S = 30 * 60
SPEAK_SAID_MAX = 200


def _speak_skip(reason: str) -> int:
    SPEAK_STATE["last_reason"] = reason
    return 0


async def _speak_first(rows: list[dict], now: float) -> int:
    """Say the first speakable row aloud. Returns how many were said.

    Every refusal is `household.py`'s or one of three here — the switch,
    the quiet hours, the spacing — and every failure is a line: the phone
    goes out either way, so nothing here may raise or delay it by more than
    the one bounded service call it makes.
    """
    try:
        if not rows or not _speak_enabled():
            return 0
        _service, min_sev = _findings_notify_target()
        said = SPEAK_STATE["said"]
        cands = [r for r in rows
                 if household.speakable(r, notify_router.tier_of(r, min_sev),
                                        notify_router.urgency_of(r))
                 and int(r.get("ts") or 0) not in said]
        if not cands:
            return 0
        quiet = _quiet_now(now)
        if quiet:
            return _speak_skip(quiet)
        if now - float(SPEAK_STATE["last_at"] or 0) < SPEAK_SPACING_S:
            return _speak_skip("spoke less than half an hour ago")
        import aiohttp
        import ha_data
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states")
            services = await ha_data._rest_get(session, "/services")
        if not any(isinstance(d, dict) and d.get("domain") == "assist_satellite"
                   and "announce" in (d.get("services") or {})
                   for d in services or []):
            return _speak_skip("this Home Assistant has no "
                               "assist_satellite.announce")
        areas = {eid: str(row.get("area") or "") for eid, row in _NAMES.items()
                 if isinstance(row, dict)}
        cast = household.roster(states if isinstance(states, list) else [],
                                areas)
        sat = household.pick_satellite(cast, household.occupied_areas(
            states if isinstance(states, list) else [], areas, now))
        if sat is None:
            return _speak_skip("nobody is in a room with a voice satellite")
        if automation_writer.is_protected(
                sat["entity_id"], automation_writer.protected_patterns()):
            return _speak_skip(f"{sat['entity_id']} is protected")
        row = cands[0]
        text = household.spoken_text(row, cast)
        if not text:
            return _speak_skip("its words name a person")
        await ha_data.call_core_service(
            "assist_satellite", "announce",
            {"entity_id": sat["entity_id"], "message": text}, timeout=15)
        said[int(row.get("ts") or 0)] = now
        while len(said) > SPEAK_SAID_MAX:
            said.pop(min(said, key=said.get), None)
        SPEAK_STATE.update(last_at=now, last_reason="", last_error="",
                           spoken=SPEAK_STATE["spoken"] + 1)
        log.info("said a finding aloud on %s", sat["entity_id"])
        return 1
    except Exception as exc:  # noqa: BLE001 — the phone goes out regardless
        SPEAK_STATE["last_error"] = str(exc)[:200]
        log.warning("could not say a finding aloud: %s", exc)
        return 0


# A spoken request whose answer came after the person had stopped waiting
# (`scripts/brain_voice_later.py`). The voice path has the words and the
# satellite that was asked; where they may be said is decided here, because
# the quiet hours, the protected list and the notify target are this
# process's. Not behind Speak first: that switch is about what brAIn says
# unasked, and this was asked for.
VOICE_ANSWER_CHARS = 2000
VOICE_ANSWER_ASKED_CHARS = 100
# A satellite that is listening or answering is waited for, never talked
# over: an announcement ends whatever its pipeline is doing.
VOICE_ANSWER_WAIT_S = 30
VOICE_ANSWER_POLL_S = 2
_SATELLITE_RE = re.compile(r"assist_satellite\.[a-z0-9_]+")
# Home Assistant's own test for a reply that wants an answer, which the
# integration reads for one given in time (`conversation.QUESTION_ENDINGS`),
# and its word for a satellite that can be told to listen
# (`AssistSatelliteEntityFeature.START_CONVERSATION`).
QUESTION_ENDINGS = ("?", ";", "？")
CAN_LISTEN = 2
# How much of the answer the reply's own turn is reminded of: the end of it,
# which is where the question is.
VOICE_ANSWER_REMIND_CHARS = 600
_VOICE_ANSWER_TASKS: set = set()


async def _say_answer(satellite: str, words: str, listens: bool) -> None:
    """Say it, and where it asks something listen for the reply, as after a
    question answered in time. Raises when it could not be said.

    A satellite that cannot listen, or whose Assist is Home Assistant's own
    agent, refuses before it says a word, and the words are only announced.
    """
    import aiohttp
    import ha_data
    # Home Assistant answers once it has been said, so the wait is the
    # length of the words.
    timeout = 30 + len(words) // 8
    if listens and words.rstrip().endswith(QUESTION_ENDINGS):
        end = words if len(words) <= VOICE_ANSWER_REMIND_CHARS \
            else "…" + words[-VOICE_ANSWER_REMIND_CHARS:]
        try:
            await ha_data.call_core_service(
                "assist_satellite", "start_conversation",
                {"entity_id": satellite, "start_message": words,
                 "extra_system_prompt": "The person is replying to what brAIn "
                 f"has just said to them after a longer job: {end}"},
                timeout=timeout)
            return
        except aiohttp.ClientResponseError as exc:
            log.info("%s was not asked to listen: %s", satellite, exc)
    await ha_data.call_core_service(
        "assist_satellite", "announce",
        {"entity_id": satellite, "message": words}, timeout=timeout)


async def _announce_answer(satellite: str, words: str) -> str:
    """Say a late answer on the satellite that was asked: "" once it has
    been said, else why it was not."""
    if not _SATELLITE_RE.fullmatch(satellite):
        return "no satellite asked for it"
    if automation_writer.is_protected(
            satellite, automation_writer.protected_patterns()):
        return f"{satellite} is protected"
    import aiohttp
    import ha_data
    try:
        async with aiohttp.ClientSession() as session:
            for _ in range(VOICE_ANSWER_WAIT_S // VOICE_ANSWER_POLL_S):
                row = await ha_data._rest_get(session, f"/states/{satellite}")
                state = str(row.get("state") or "")
                if state in ("idle", "unavailable", "unknown"):
                    break
                await asyncio.sleep(VOICE_ANSWER_POLL_S)
            if state != "idle":
                return f"{satellite} is {state or 'not there'}"
            # The house may have gone to bed or out while the work ran.
            now = time.time()
            quiet = _quiet_now(now) or household.nobody_to_hear(
                await ha_data._rest_get(session, "/states"), now)
        if quiet:
            return quiet
        features = (row.get("attributes") or {}).get("supported_features")
        await _say_answer(satellite, words,
                          bool(int(features or 0) & CAN_LISTEN))
    except Exception as exc:  # noqa: BLE001 — the phone is next
        return str(exc)[:200] or type(exc).__name__
    return ""


async def _answer_phone(person: str) -> str | None:
    """The notify service a late answer goes to: the companion app of the
    person who asked, where Home Assistant links one to them; else the
    household's notify target; None when that one is somebody else's phone,
    where one person's question has no business."""
    target = _findings_notify_target()[0].removeprefix("notify.")
    if not person:
        return target
    house = await presence_loop_area._presence_read_house()
    people = presence_loop_area._presence_people(house.get("states") or [])
    apps = {f"device_tracker.{name.removeprefix('mobile_app_')}": name
            for d in house.get("services") or []
            if isinstance(d, dict) and d.get("domain") == "notify"
            for name in d.get("services") or {} if name.startswith("mobile_app_")}
    owned = {pid: [apps[t] for t in row["trackers"] if t in apps]
             for pid, row in people.items()}
    mine = owned.pop(person, [])
    if mine:
        return target if target in mine else mine[0]
    return None if any(target in theirs for theirs in owned.values()) else target


async def _voice_answer(asked: str, text: str, satellite: str,
                        person: str) -> None:
    """Tell a person the answer they were promised: on the satellite they
    asked, else on the phone, else in Home Assistant's own notifications.
    One of them always, so a promise is never dropped without a word."""
    asked = textclip.clip(asked.rstrip(" .?!"), VOICE_ANSWER_ASKED_CHARS)
    text = personality.speak(text)
    why = await _announce_answer(
        satellite, f"You asked: {asked}. {text}" if asked else text)
    if not why:
        log.info("said a late voice answer on %s", satellite)
        return
    log.info("a late voice answer goes to the phone: %s", why)
    title = personality.assistant_name()
    message = f"You asked: “{asked}”\n\n{text}" if asked else text
    row = {"source": "voice", "severity": "info"}
    phone = await _answer_phone(person)
    if phone and await notify_area._send_notification(
            [row], message=(title, message), buttons=[], kind="reply",
            service=phone) is not False:
        return
    import ha_data
    error = ""
    try:
        await ha_data.call_core_service(
            "persistent_notification", "create",
            {"title": title, "message": message}, timeout=15)
    except Exception as exc:  # noqa: BLE001 — nowhere left to say it
        error = str(exc)[:200] or type(exc).__name__
        log.warning("a late voice answer could not be delivered: %s", error)
    signals_in_area._record_notice(deliveries.new_id(), title, message, row, error=error)


async def h_voice_answer(request: web.Request) -> web.Response:
    """POST {asked, text, satellite, person}: deliver the answer to a
    request that took longer than the person waited. For the voice pool and the classic
    listener alone, which run as root and read the key off its file; the
    voice runs they start are never handed it, so none can speak or notify
    through here. Taken at once and delivered after, because an answer that
    is being said takes as long as it takes."""
    chat_context_area._conversations_gate(request, "only brAIn's voice service sends this")
    body = await _json_body(request)
    text = textclip.clip(str(body.get("text") or "").strip(), VOICE_ANSWER_CHARS)
    if not text:
        raise web.HTTPBadRequest(text="text is required")
    task = asyncio.create_task(_voice_answer(
        " ".join(str(body.get("asked") or "").split()), text,
        str(body.get("satellite") or "").strip(),
        str(body.get("person") or "").strip()))
    _VOICE_ANSWER_TASKS.add(task)
    task.add_done_callback(_VOICE_ANSWER_TASKS.discard)
    return web.json_response({"ok": True}, status=202)


def _speak_enabled() -> bool:
    try:
        return settings_store.load().get("speak_first") is True
    except Exception:  # noqa: BLE001 — unreadable is off
        return False


def _on_bus_event(event_type: str, data: dict) -> None:
    """The bus's raw hook: the safety lane first, always, then a swipe.

    One callable because the bus takes one; the lane is called before
    anything else so nothing added here can delay or break it, and a
    failure in the second half is caught here rather than by the bus.
    """
    signals_in_area._note_safety(event_type, data)
    if event_type == "state_changed" and isinstance(data, dict):
        look_context_area._note_live_reading(str(data.get("entity_id") or ""),
                           data.get("new_state"))
        try:
            signals_in_area._note_watched(str(data.get("entity_id") or ""),
                          data.get("new_state"), time.time())
        except Exception as exc:  # noqa: BLE001 — the next pass looks
            log.debug("could not read a watched state: %s", exc)
        # A setting changed: what memory says it is set to is read again.
        # Only when its value moved, not on every attribute update.
        if (str(data.get("entity_id") or "").split(".", 1)[0]
                in facts_store.SETTING_DOMAINS
                and isinstance(data.get("new_state"), dict)
                and data["new_state"].get("state") != (
                    data.get("old_state") or {}).get("state")):
            try:
                asyncio.get_running_loop().create_task(asyncio.to_thread(
                    look_context_area._mark_stale_settings,
                    {str(data["entity_id"]): data["new_state"]}))
            except RuntimeError:
                pass
        findings_store.note_state(str(data.get("entity_id") or ""),
                                  data.get("new_state"))
        # A row that ends when this entity reads a state (#2048) is taken
        # off as it does, not at the next checks pass.
        eid = str(data.get("entity_id") or "")
        if card_ends.ends_on(eid):
            try:
                asyncio.get_running_loop().create_task(asyncio.to_thread(
                    findings_store.clear_returned,
                    {eid: findings_store.LIVE_STATES.get(eid) or {}}))
            except RuntimeError:
                pass
    # A person coming home, or a button on one of the presence loop's
    # touches. Its own try: a greeting must never cost the bus a reading.
    if event_type in ("state_changed", "mobile_app_notification_action"):
        try:
            presence_loop_area._presence_on_bus(event_type, data)
        except Exception as exc:  # noqa: BLE001
            log.debug("presence could not read an event: %s", exc)
    # "Yes, I'm here" on a BRUH Browser human check.
    if event_type == "mobile_app_notification_action":
        try:
            startup_area._browser_human_on_bus(event_type, data)
        except Exception as exc:  # noqa: BLE001 — a button, never the bus
            log.debug("could not pass on a BRUH Browser button: %s", exc)
    # A Dismiss press is an answer now (it clears the card), and arrives
    # through the request drain like every other button, so only a swipe
    # is recorded here.
    if event_type == "mobile_app_notification_cleared":
        try:
            deliveries.note_cleared(data if isinstance(data, dict) else {})
        except Exception as exc:  # noqa: BLE001 — accounting, never the bus
            log.debug("could not record a cleared notification: %s", exc)


def routes(app: web.Application) -> None:
    app.router.add_post("/api/voice/answer", h_voice_answer)
