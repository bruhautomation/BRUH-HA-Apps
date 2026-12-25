"""⚙ › Scheduled events: everything that is set to happen, and a stop for each.

Five stores each know a part of it: the timed actions, Home Assistant's holds
(`brain.turn_on_for`), the messages kept back for the end of the quiet hours,
the snoozed cards and brAIn's own nightly jobs. This reads them into one row
shape and owns none of them, and a stop is each store's own ending: the hold
put back, the message dropped, the card back on the list, the job's one turn
skipped. The timed actions keep their own route (`areas.timed`), which the
voice agent and the tools read.
"""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import actions
import backlog
import baselines
import brief
import cases
import checks
import features
import healing
import intents
import night_jobs
import notify_router
import outcomes
import presence
import rhythm
import schedule_store
import settings_store
import timed_actions
import today as today_mod
import todo_store
import typed_fix
import weekly
import weekly_study

import areas.briefs as briefs_area
import areas.checks as checks_area
import areas.healing as healing_area
import areas.maintainer as maintainer_area
import areas.notify as notify_area
import areas.proposing as proposing_area
import areas.resident_look as resident_look_area
import areas.timed as timed_area
import areas.weekly as weekly_area
from areas.common import (
    _NAMES, _json_body, _local_now, _notify_route, _quiet_hours, _quiet_now,
)

log = logging.getLogger("brain")

# How long the rows are good for: the page asks every few seconds, and the
# holds are a question to Home Assistant.
ROWS_KEEP_S = 20
ROWS: dict = {"at": 0.0, "rows": [], "missing": ""}
# A brief can come as late as this after its window opened: a house that
# sleeps in gets it when it wakes.
BRIEF_LATE_S = 12 * 3600


def _row(rid: str, kind: str, title: str, at: float, stop: str,
         note: str = "", **more) -> dict:
    """`{id, kind, title, at, stop, note}`: ``at`` is 0 for no known time and
    ``stop`` the words on its button."""
    return {"id": rid, "kind": kind, "title": title, "at": int(at or 0),
            "stop": stop, "note": note, **more}


def _name(eid: str) -> str:
    row = _NAMES.get(eid) or {}
    return str(row.get("name") or eid.split(".", 1)[-1].replace("_", " "))


# -- the holds Home Assistant is keeping -----------------------------------

async def _holds(now: float) -> tuple[list[dict], str]:
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    try:
        answer = await ha_data.call_with_response("brain", "list_holds", {},
                                                  timeout=10)
    except Exception as exc:  # noqa: BLE001 — the rest of the list stands
        log.debug("could not read the holds: %s", exc)
        return [], ("Home Assistant did not answer, so anything it is holding "
                    "on or off for a while is missing here.")
    rows = []
    for hold in answer.get("holds") or []:
        eid, held = str(hold.get("entity_id") or ""), str(hold.get("held") or "")
        until = actions.parse_when(hold.get("until")) or 0
        if not eid or held not in ("on", "off"):
            continue
        back = "off" if held == "on" else "on"
        rows.append(_row(
            f"hold:{eid}", "hold", f"{_name(eid)} goes back {back}", until,
            "Stop", "Stopping puts it back now." if until > now else
            "It goes back when the device answers.",
            since=actions.parse_when(hold.get("started")) or 0))
    return rows, ""


async def _stop_hold(eid: str) -> str:
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    row = typed_fix.ledger_row("brain", "cancel_hold", [eid], before={
        eid: typed_fix.before_of(await ha_data.entity_state(eid))},
        channel="timed")
    try:
        answer = await ha_data.call_with_response(
            "brain", "cancel_hold", {"entity_id": [eid], "restore": True})
        row["outcome"] = "ok"
    except Exception as exc:
        row.update(typed_fix.refused(exc))
        raise
    finally:
        await asyncio.to_thread(typed_fix.append_ledger, row,
                                actions.LEDGER_FILE)
    how = next((str(r.get("result")) for r in answer.get("results") or []
                if r.get("entity_id") == eid), "")
    return {
        "put_back": f"Stopped, and {_name(eid)} is back how it was.",
        "changed_by_hand": (f"Stopped. {_name(eid)} was changed since, so "
                            "brAIn left it alone."),
        "unavailable": (f"Stopped, but {_name(eid)} is offline, so it was not "
                        "put back."),
        "not_held": "That had already ended.",
    }.get(how, f"Stopped, but {_name(eid)} could not be put back.")


# -- messages kept back ------------------------------------------------------

def _leaves_at(row: dict, now: float, brief_turn) -> float:
    """When a held message goes out, 0 while only somebody getting up can say:
    its own time, the end of its kind's quiet hours, and the morning brief
    where that takes it (`areas.notify._flush_held_findings`)."""
    kind = notify_area._kind_of(row)
    at = max(notify_router.held_until(row), now,
             float(notify_area.HELD_RETRY["at"]))
    if _quiet_now(at, kind):
        start, end = _quiet_hours(kind)
        tz, _tzname = baselines.house_timezone()
        if end is None or not notify_router.in_quiet_hours(at, start, end, tz):
            return 0
        at = notify_router.quiet_ends_at(at, end, tz)
    if brief_turn and notify_area._in_the_brief(row) and \
            brief_turn[0] - brief.FOLD_LEAD_MIN * 60 <= at <= brief_turn[1]:
        at = max(at, brief_turn[0])
    return at


def _messages(now: float, brief_turn) -> list[dict]:
    try:
        live = notify_area._held_sayable(now)
    except OSError:
        live = None             # not read, so nothing is said to be answered
    rows = []
    for row in notify_router.load_queue():
        ts, said = int(row.get("ts") or 0), notify_router.is_message(row)
        if not ts or not (said or live is None or ts in live):
            continue
        if not _notify_route(notify_area._kind_of(row)).phones:
            continue            # the next flush drops it: nobody to tell
        rows.append(_row(
            f"message:{ts}", "message",
            str(row.get("title") or row.get("text") or "A message"),
            _leaves_at(row, now, brief_turn), "Don't send",
            str(row.get("body") or "") if said else
            "It stays in Needs you either way.", since=row.get("held_at") or 0))
    return rows


# -- snoozed cards -----------------------------------------------------------

def _snoozed(now: float) -> list[dict]:
    rows = [_row(f"case:{case['id']}", "card", str(case.get("claim") or ""),
                 case.get("snoozed_until"), "Bring it back")
            for case in cases.list_cases("snoozed", kinds=cases.KINDS,
                                         stores=cases.STORES, now=now)]
    return rows + [
        _row(f"today:{key}", "card", str(row.get("title") or "A card"),
             row.get("until"), "Bring it back")
        for key, row in today_mod.hidden(now).items()
        if row.get("how") == "snoozed"]


def _wake(case_id: str) -> bool:
    woken = cases.wake(case_id)
    if woken and case_id.startswith("t:"):
        todo_store.publish_state(True)
    return bool(woken)


# -- brAIn's own nights ------------------------------------------------------

def _turns(now: float) -> dict[str, tuple[float, float]]:
    """`{job: (start, end)}` for each of `night_jobs.JOBS` that is switched
    on, read off what its own loop reads. A job whose hour nothing has
    settled yet is left out."""
    tz = _local_now(now).tzinfo
    profile = rhythm.profile()
    begins, ends = _quiet_hours()
    quiet = begins is not None and ends is not None and begins != ends
    brief_on, hour = briefs_area._brief_enabled()
    weekly_on, weekday = weekly_area._weekly_enabled()
    phones = bool(_notify_route().phones)
    out: dict[str, tuple[float, float] | None] = {}

    def settles(day) -> float | None:
        """A bedtime after midnight belongs to the evening before it."""
        at = rhythm.settle_minute(profile, day)
        return at if at is None or at >= 720 else at + 1440

    def night(day) -> float | None:
        if quiet:
            return begins * 60
        at = settles(day)
        return None if at is None else at + healing.SETTLE_OFFSET_MIN

    def bedtime(day) -> float:
        at = settles(day)
        return checks.evening.FALLBACK_HOUR * 60 if at is None else at

    def morning(day) -> float:
        at = rhythm.wake_minute(profile, day)
        return hour * 60 if at is None else at

    def since(last, gap: float = 12 * 3600):
        return lambda start, _end: start - float(last or 0) < gap

    def nights(key):
        return lambda start, _end: healing.night_key(_local_now(start)) == key

    out["bedtime"] = night_jobs.turn(
        now, bedtime, 30, tz, since(healing_area.EVENING_STATE["last_run"]))
    length = (ends - begins) % 24 * 60 if quiet else healing.SETTLE_GRACE_MIN
    if healing_area._healing_enabled():
        out["healing"] = night_jobs.turn(now, night, length, tz,
                                         nights(healing.load().get("night")))
    if features.on("learning_loop"):
        out["own_work"] = night_jobs.turn(now, night, length, tz,
                                          nights(backlog.load()["night"]))
    for job, last, every in (
            ("measure", baselines.load().get("built_at"),
             checks_area.BASELINE_INTERVAL_S),
            ("grade", outcomes.load_state().get("joined_at"),
             outcomes.JOIN_INTERVAL_S)):
        due = float(last or 0) + every      # past, where it is overdue
        out[job] = (due, max(due, now) + every)

    def small_hours(_day) -> float:
        return maintainer_area.SRE_HOUR * 60

    out["sre"] = night_jobs.turn(now, small_hours, 180, tz, since(
        schedule_store.get(maintainer_area.SRE_STAMP_KEY)))
    if weekly_study.on() and not weekly_study.waiting(now):
        study = weekly_study.next_at(now)
        out["study"] = night_jobs.turn(now, small_hours, 180, tz,
                                       lambda _start, end: end <= study)
    if presence.active()[0]:
        first, last = presence.REFLECT_HOURS
        out["reflect"] = night_jobs.turn(
            now, lambda _day: first * 60, (last - first) * 60, tz,
            since((presence.load().get("reflect") or {}).get("at")))
    if brief_on and phones:
        out["brief"] = night_jobs.turn(
            now, morning, 45, tz, since(notify_area.BRIEF_STATE["last_checked"]))
    if weekly_on and phones:
        out["weekly"] = night_jobs.turn(
            now, morning, 24 * 60, tz,
            since(weekly_area.WEEKLY_STATE["last_checked"], weekly.MIN_GAP_S),
            weekday=weekday)
    return {job: when for job, when in out.items() if when}


# The jobs that are a run of Claude's, which the same things hold back.
CLAUDE_JOBS = ("sre", "study", "reflect")


def _is_off(job: str, start: float, now: float) -> bool:
    """Whether a skip holds back the turn on screen, which starts now where
    it is overdue."""
    return night_jobs.skipped_until(job) > max(start, now)


def _jobs(now: float, turns: dict) -> list[dict]:
    held = resident_look_area._resident_gate(settings_store.load())
    rows = []
    for job, (start, _end) in turns.items():
        title, note = night_jobs.JOBS[job]
        off = _is_off(job, start, now)
        if held and job in CLAUDE_JOBS:
            note = f"Held for now: {held}."
        if off:
            # Its week is not over because one night of it was left out.
            note = "Skipped tonight, and done the next night instead." \
                if job == "study" else "Skipped this once."
        rows.append(_row(f"job:{job}", "job", title, max(start, now),
                         "Don't skip" if off else "Skip once",
                         note, skipped=off))
    return rows


def _skip(job: str, now: float) -> str:
    """Leave out the turn on screen, or put it back."""
    title, turn = night_jobs.JOBS[job][0], _turns(now).get(job)
    if turn is None:
        return ""
    if _is_off(job, turn[0], now):
        night_jobs.skip(job, 0)
        return f"{title} is on again."
    night_jobs.skip(job, turn[0] + BRIEF_LATE_S if job == "brief" else turn[1])
    return f"{title} is skipped this once."


# -- the list ----------------------------------------------------------------

def _one_offs() -> list[dict]:
    """The one-off automations that have not run yet."""
    return [_row(f"one_off:{int(r['ts'])}", "one_off",
                 str(r.get("title") or r.get("sentence") or "A one-off"), 0,
                 "Stop", " ".join(filter(None, (
                     str(r.get("plain") or ""),
                     "Stopping removes the automation."))))
            for r in intents.listing()
            if r.get("status") == "armed" and r.get("automation_id")]


async def _gather(now: float) -> dict:
    """Every row, soonest first, and what could not be read."""
    def local() -> list[dict]:
        rows, turns = [], {}
        for name, read in (
                ("turns", lambda: turns.update(_turns(now)) or []),
                ("one-offs", _one_offs),
                ("messages", lambda: _messages(now, None if night_jobs.skipped(
                    "brief", now) else turns.get("brief"))),
                ("cards", lambda: _snoozed(now)),
                ("jobs", lambda: _jobs(now, turns))):
            try:
                rows += read()
            except Exception as exc:  # noqa: BLE001 — the others are still so
                log.warning("scheduled events: could not read the %s: %s",
                            name, exc)
        return rows

    (holds, missing), rest = await asyncio.gather(
        _holds(now), asyncio.to_thread(local))
    rows = sorted(holds + rest, key=lambda r: r["at"] or float("inf"))
    return {"rows": rows, "missing": missing}


async def _payload(fresh: bool = False) -> dict:
    now = time.time()
    if fresh or now - ROWS["at"] > ROWS_KEEP_S:
        ROWS.update(await _gather(now), at=now)
    return {**await asyncio.to_thread(timed_actions.listing, None,
                                      timed_area._timed_names()),
            "rows": ROWS["rows"], "missing": ROWS["missing"]}


async def h_scheduled(_request: web.Request) -> web.Response:
    return web.json_response(await _payload())


async def h_scheduled_stop(request: web.Request) -> web.Response:
    """Stop one row, the way its own store ends it."""
    body = await _json_body(request)
    rid = str((body or {}).get("id") or "")
    if rid.isdigit():
        out, status = await timed_area._stop_timed(int(rid))
        return web.json_response({**await _payload(), **out}, status=status)
    kind, _colon, key = rid.partition(":")
    say, undo = "", None
    try:
        if kind == "hold":
            say = await _stop_hold(key)
        elif kind == "one_off" and key.isdigit():
            gone, status = await proposing_area._remove_intent(int(key))
            if status == 409:
                return web.json_response({"error": gone["error"]}, status=409)
            say = "Stopped, and its automation is gone." if status == 200 else ""
            undo = gone.get("undo")
        elif kind == "message" and key.lstrip("-").isdigit() and any(
                int(r.get("ts") or 0) == int(key)
                for r in notify_router.load_queue()):
            await asyncio.to_thread(notify_router.drop, [int(key)])
            say = "It will not be sent."
        elif kind == "case":
            say = "It is back in Needs you." \
                if await asyncio.to_thread(_wake, key) else ""
        elif kind == "today":
            say = "It is back in Needs you." \
                if await asyncio.to_thread(today_mod.restore, key) else ""
        elif kind == "job" and key in night_jobs.JOBS:
            say = await asyncio.to_thread(_skip, key, time.time())
    except Exception as exc:  # noqa: BLE001 — said on the row it was pressed on
        log.warning("could not stop a scheduled event: %s", exc)
        return web.json_response(
            {"error": "that did not work; try again"}, status=502)
    if not say:
        return web.json_response(
            {"error": "that is no longer on the list"}, status=404)
    return web.json_response({"ok": True, "say": say, "undo": undo,
                              **await _payload(True)})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/scheduled", h_scheduled)
    app.router.add_post("/api/scheduled/stop", h_scheduled_stop)
