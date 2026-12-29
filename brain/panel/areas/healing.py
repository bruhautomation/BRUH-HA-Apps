"""The evening message and the overnight self-healing pass."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import addon_options
import automation_writer
import baselines
import brief
import checks
import findings_store
import healing
import journal
import left_out
import night_jobs
import notify_kinds
import notify_router
import reports
import rhythm
import signals
import triage

import areas.checks as checks_area
import areas.diagnostics as diagnostics_area
import areas.notify as notify_area
import areas.own_work as own_work_area
import areas.signals_in as signals_in_area
from areas.common import (
    _beat, _findings_notify_target, _house_asleep, _local_now, _quiet_hours,
    _quiet_now,
)

log = logging.getLogger("brain")

# The bedtime pass. Same shape as the brief's: a cheap poll, a window
# derived from what this house actually does, and at most one a day.
EVENING_POLL_S = 5 * 60
EVENING_FIRST_DELAY_S = 420
EVENING_STATE: dict = {"last_run": 0.0, "armed_night": 0,
                       "tanks_day": "", "tanks": set()}


def _tank_to_say(local) -> bool:
    """Whether a water sensor reads low this evening that no pass this
    evening has looked at: `chore.water_low` speaks only between now and the
    quiet hours, and the scheduled pass may not come round in them."""
    if not checks.tanks.in_evening(local, _quiet_hours()[0]):
        return False
    day = local.date().isoformat()
    if EVENING_STATE["tanks_day"] != day:
        EVENING_STATE["tanks_day"], EVENING_STATE["tanks"] = day, set()
    low = set(checks.tanks.low_now(findings_store.LIVE_STATES))
    fresh = low - EVENING_STATE["tanks"]
    EVENING_STATE["tanks"] |= fresh
    return bool(fresh)


async def _evening_loop():
    """Run the checks once around this house's own bedtime.

    `evening.left_open` can only speak while it is late here, and the
    scheduled pass runs every `checks_interval_hours` from whenever the
    add-on started — so on most houses it would simply never be awake in
    the window. This is what makes the check reachable; it runs the whole
    pass rather than that one check, because the checks are cheap and a
    second route into the store is a second thing to keep true.

    An alarm armed for the night is bedtime too, so the checks run then as
    well, once a night; the pass at the settle time stays where it was.

    And earlier in the evening, only while something reads low on water, one
    pass for the vacuum that would go out with a dry tank (`checks.tanks`).
    """
    await asyncio.sleep(EVENING_FIRST_DELAY_S)
    while True:
        _beat("evening")
        try:
            now = time.time()
            local = _local_now(now)
            settles = rhythm.settle_minute(rhythm.profile(), local)
            skipped = night_jobs.skipped("bedtime", now)
            if (not checks_area.CHECKS_STATE["running"]
                    and await asyncio.to_thread(_tank_to_say, local)):
                await checks_area.run_checks("evening")
            if not skipped and brief.due(
                    now, local.hour * 60 + local.minute, settles,
                    checks.evening.FALLBACK_HOUR,
                    EVENING_STATE["last_run"], grace_min=30):
                EVENING_STATE["last_run"] = now
                # The moment itself, noted and never looked at: a door left
                # open is `evening.left_open`'s row, with a look of its own.
                signals_in_area._resident_offer(signals.from_time(
                    "bedtime", now,
                    text="this house has settled for the night"))
                summary = await checks_area.run_checks("bedtime")
                log.info("bedtime pass: %s ran, %s filed",
                         len(summary.get("ran") or []),
                         summary.get("created", 0))
            house = _house_asleep(now)
            if (house["source"] == "alarm" and not skipped
                    and EVENING_STATE["armed_night"] != house["night"]):
                EVENING_STATE["armed_night"] = house["night"]
                if EVENING_STATE["last_run"] != now:
                    await checks_area.run_checks("bedtime")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("bedtime pass failed: %s", exc)
        await asyncio.sleep(EVENING_POLL_S)


# Overnight self-healing. Same shape as the bedtime pass — a cheap poll and
# a window derived from what this house actually does — and one more
# refusal on top of it: this one is OFF unless somebody switched it on.
HEAL_POLL_S = 5 * 60
HEAL_FIRST_DELAY_S = 900
HEAL_STATE: dict = {"last": None, "running": False}


def _healing_enabled() -> bool:
    """The `self_healing` option, live, with run.sh's export as fallback.

    Read exactly the way `findings_notify_service` is, so a Configuration-tab
    edit lands without a restart and an unreachable Supervisor still gets
    the answer somebody set at boot.
    """
    opts = addon_options.snapshot() or {}
    on = opts.get("self_healing")
    if on is None:
        on = os.environ.get("BRAIN_SELF_HEALING", "").lower() in (
            "true", "1", "yes")
    return bool(on)


def _healing_window(now: float) -> tuple[bool, str]:
    """Whether tonight's pass is due, and the sentence for why not."""
    local = _local_now(now)
    start, end = _quiet_hours()
    settles = rhythm.settle_minute(rhythm.profile(), local)
    return healing.window(local, start, end, settles)


async def run_healing(reason: str = "schedule") -> dict:
    """One night's pass: plan against the house, make at most three calls.

    The snapshot is `checks.snapshot.collect` — the same one the checks
    read — because a second fetcher would be a second answer to "what is
    broken here", and the finding this is acting on came out of the
    first one.

    Nothing verifies itself. The next checks pass clears the row or it
    does not, and the morning brief says which: a call returning 200 is
    the Supervisor accepting a request, which is not the same claim.
    """
    if HEAL_STATE["running"]:
        return {"error": "a healing pass is already running"}
    HEAL_STATE["running"] = True
    started = time.time()
    night = healing.night_key(_local_now(started))
    try:
        store = await asyncio.to_thread(healing.load)
        done = healing.attempted_tonight(store, night)
        snapshot = await checks.snapshot.collect(started)
        rows = await asyncio.to_thread(findings_store.list_all, "open")
        patterns = automation_writer.protected_patterns()
        history = dict(store.get("history") or {})
        planned = await asyncio.to_thread(
            healing.plan, rows, snapshot, patterns, done,
            healing.MAX_PER_NIGHT, started, history)

        attempts = list(store["attempts"]) if store.get("night") == night else []
        skips = list(store["skips"]) if store.get("night") == night else []
        # A target that keeps needing the same heal stops being healed and
        # becomes a finding (`healing.plan`'s `chronic`). Filed through the
        # gate every producer files through, so it is looked at before it
        # is shown, and deduped on its text, so a target that stays chronic
        # night after night is one row.
        chronic = planned.get("chronic") or []
        if chronic:
            tz, _tzname = await asyncio.to_thread(baselines.house_timezone)
            # "With the logs read": the lines that say why, read now.
            import aiohttp  # noqa: PLC0415

            read = []
            async with aiohttp.ClientSession() as log_session:
                for c in chronic:
                    read.append(await healing.read_logs(log_session, c))
            rows_for = [healing.chronic_finding(c, c.get("heals") or [], tz,
                                                logs, where)
                        for c, (logs, where) in zip(chronic, read)]
            # A direct call inside the thunk, so the sweep that holds every
            # producer to the gate (`test_triage`) can see this one too.
            await asyncio.to_thread(
                lambda: findings_store.add_many(triage.gate(rows_for)))
            log.info("healing: %d target(s) keep coming back — stopped and "
                     "filed", len(chronic))
        for skipped in planned["skips"]:
            skips.append(skipped)
            journal.record("healing", healing.OUTCOME_SKIP, ok=False,
                           error=str(skipped.get("reason") or "")[:200],
                           extra={"ts": skipped.get("ts"),
                                  "source": skipped.get("source")})

        import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

        async with aiohttp.ClientSession() as session:
            for attempt in planned["attempts"]:
                ok, why = await healing.perform(session, attempt)
                row = {k: attempt.get(k) for k in
                       ("ts", "source", "remedy", "target", "label",
                        "sentence", "text")}
                at = int(time.time())
                row.update({"ok": ok, "error": why, "at": at})
                if ok:
                    row["times"] = healing.record_heal(history, row, at)
                attempts.append(row)
                # Written after EVERY attempt, not at the end: a restart
                # at three in the morning must not find a pass that made
                # two calls and recorded none of them.
                await asyncio.to_thread(
                    healing.save, {"night": night,
                                   "started_at": int(started),
                                   "attempts": attempts, "skips": skips,
                                   "history": history})
                journal.record(
                    "healing",
                    healing.OUTCOME_OK if ok else healing.OUTCOME_FAIL,
                    ok=ok, error="" if ok else why,
                    extra={"ts": attempt.get("ts"),
                           "remedy": attempt.get("remedy"),
                           "target": str(attempt.get("target") or "")[:60]})
                log.info("healing: %s — %s", attempt.get("sentence"),
                         "done" if ok else f"failed: {why}")

        state = {"night": night, "started_at": int(started),
                 "finished_at": int(time.time()), "reason": reason,
                 "attempts": attempts, "skips": skips, "history": history,
                 "chronic": [{"target": c.get("target"),
                              "remedy": c.get("remedy"),
                              "heals": len(c.get("heals") or [])}
                             for c in chronic]}
        await asyncio.to_thread(healing.save, state)
        HEAL_STATE["last"] = state
        log.info("healing pass (%s): %d attempted, %d skipped",
                 reason, len(planned["attempts"]), len(planned["skips"]))
        return state
    except Exception as exc:  # noqa: BLE001 — a bad pass must not take the loop down
        log.warning("healing pass failed: %s", exc)
        journal.record("healing", "error", error=str(exc))
        return {"error": str(exc)[:300], "night": night}
    finally:
        HEAL_STATE["running"] = False


async def _heal_loop():
    """Once a night, inside the window, and only when it is switched on."""
    await asyncio.sleep(HEAL_FIRST_DELAY_S)
    while True:
        _beat("healing")
        try:
            if _healing_enabled():
                now = time.time()
                # The window is asked here and again in the diagnostics,
                # rather than cached between them: a stale "why not" is
                # the failure this whole file is built to avoid, and the
                # question is arithmetic over two numbers.
                due, _why = _healing_window(now)
                if due:
                    night = healing.night_key(_local_now(now))
                    store = await asyncio.to_thread(healing.load)
                    if store.get("night") != night \
                            and not night_jobs.skipped("healing", now):
                        await run_healing("schedule")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("healing loop failed: %s", exc)
        # The same night, the same window: one item off brAIn's own list
        # (`run_own_work`), whatever `self_healing` says.
        try:
            await own_work_area._own_work_tick(time.time())
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a step
            log.warning("own list tick failed: %s", exc)
        await asyncio.sleep(HEAL_POLL_S)


def _healing_diagnostics() -> dict:
    """Whether it is on, when it would run, and what last night did.

    A self-healer that has never run looks exactly like one with nothing
    to fix, so the *reason* rides here — including the one refusal
    nothing else could report: no quiet hours and no measured settle
    time, which means brAIn does not know when nobody is looking.
    """
    on = _healing_enabled()
    try:
        store = HEAL_STATE["last"] or healing.load()
    except Exception as exc:  # noqa: BLE001 — a dev checkout has no /data
        return {"enabled": on, "error": str(exc)[:120]}
    # Asked fresh rather than read off the loop's last tick: the dialog is
    # opened when somebody wants to know NOW, and the loop's answer is up
    # to five minutes old and says nothing at all before its first pass.
    reason, due = "", False
    if on:
        try:
            due, reason = _healing_window(time.time())
        except Exception as exc:  # noqa: BLE001 — a dev checkout has no
            # rhythm store, and "I could not work it out" is an answer.
            reason = str(exc)[:120]
    return {
        "enabled": on,
        "max_per_night": healing.MAX_PER_NIGHT,
        "remedies": sorted(healing.REMEDIES),
        "in_window": bool(due),
        # Empty while it is on and inside its window: there is nothing
        # stopping it, and a "reason" beside a working pass is noise —
        # the same rule `budget_state` follows about an excuse next to a
        # number that is fine.
        "reason": "" if (not on or due) else reason,
        "night": store.get("night", ""),
        "last_run": int(store.get("started_at") or 0),
        "attempts": store.get("attempts") or [],
        "skips": store.get("skips") or [],
    }


def _healing_brief_lines() -> list[str]:
    """Last night's healing, as sentences, or nothing at all."""
    if not _healing_enabled():
        return []
    try:
        store = healing.load()
        if not store.get("attempts"):
            return []
        open_ids = {int(f.get("ts") or 0)
                    for f in findings_store.list_all("open")}
        tz, _name = baselines.house_timezone()
        return healing.brief_lines(
            store, open_ids, tz, aside={r["entity"] for r in left_out.rows()})
    except Exception as exc:  # noqa: BLE001 — a brief without this is still
        # a brief; one that failed because of it is not.
        log.info("brief could not read the healing store: %s", exc)
        return []


# A reminder that is due in ten minutes must not wait out a nine-hour
# night, and a loop woken every thirty seconds to find nothing climbing is
# a poll. The floor is what stops a stamp in the past spinning the loop.
ESCALATION_MIN_WAIT_S = 30


async def _escalation_tick() -> int:
    """Send the reminders that have come due, and forget the rows that ended.

    The live store is read on **every** tick and the ledger's own copy
    never is: fixed, dismissed, snoozed, moved to the to-do list and
    cleared by the check that filed it are five endings and all of them
    mean stop, and only the store knows which have happened. A snoozed
    row is deliberately in that set — "remind me later" is somebody
    answering, and going on reminding them is the notifier arguing.

    **A store that could not be read holds the reminder rather than
    sending it**, which is the opposite of what the hold queue does with
    the same uncertainty and is deliberate: a held row is announced once
    and never again, so a wrong send there costs one message, where a
    ladder that cannot tell whether a problem is over would go on ringing
    three times about one somebody fixed an hour ago. A reminder deferred
    costs a pass, and the pass is minutes away.
    """
    try:
        now = time.time()
        if not findings_store.readable():
            raise OSError("the findings file cannot be read")
        rows_live = {int(f.get("ts") or 0): f
                     for f in findings_store.list_all("open")
                     if not findings_store.is_snoozed(f, now)}
        live = set(rows_live)
    except Exception as exc:  # noqa: BLE001 — see the docstring: not knowing
        # whether a problem is over is not a licence to ask again.
        log.info("could not read the findings store before a reminder: %s", exc)
        return 0
    dropped = notify_router.prune_escalations(live)
    if dropped:
        log.info("stopped escalating %d finding(s) that were answered",
                 len(dropped))
    due = notify_router.due_escalations(now)
    if not due:
        return 0
    tz, _name = baselines.house_timezone()
    sent = 0
    for row in due:
        if await signals_in_area._safety_over(rows_live.get(int(row.get("ts") or 0)) or {}):
            continue
        message = notify_router.compose_escalation(
            (await asyncio.to_thread(findings_store.outbound, [row])
             or [row])[0], tz)
        # The buttons are the card's own answers, read off the LIVE row
        # rather than the ledger's slim copy: a battery's reminder offers
        # "Replaced it" because its card does, and the ledger row carries
        # neither the check that raised it nor whether hands are needed.
        target = rows_live.get(int(row.get("ts") or 0), row)
        ts = int(row.get("ts") or 0)
        only = notify_router.missed_by(row, now)
        heard: dict = {}
        said = await notify_area._send_notification(
            [target], message=message, kind="reminder", only=only, heard=heard)
        refused = [p for p, ok in heard.items() if ok is False]
        if only:
            # Not a reminder: the phones that missed the last one.
            notify_router.record_caught_up(
                ts, [p for p in only if p not in refused])
        elif said is not False:
            notify_router.record_reminder(ts, time.time())
            sent += 1
        if refused or (said is False and not only):
            # Not said there, so not one of the three: tried again shortly,
            # and until then it is in Home Assistant's own notifications.
            some = only or len(refused) < len(heard)
            if notify_router.record_failed(ts, time.time(),
                                           phones=refused if some else ()):
                await signals_in_area._safety_fallback_notice(target)
    return sent


async def _notify_flush_loop():
    """Wake at the end of each quiet window and send what it held.

    The wait is recomputed every pass rather than slept once: the option
    can be edited from the Configuration tab without a restart, and a
    loop that had already committed to a 9-hour sleep would honour the
    old bedtime until tomorrow. It is also where the escalation ladder
    ticks — one loop, because "is anything waiting to be said" has one
    answer and a second loop would be a second clock to keep true.
    """
    await asyncio.sleep(notify_area.NOTIFY_FLUSH_FIRST_DELAY_S)
    while True:
        _beat("notify_flush")
        try:
            await _escalation_tick()
            now = time.time()
            wait = float(notify_area.NOTIFY_FLUSH_POLL_S)
            if notify_area._brief_takes_held(now):
                # This morning's brief is about to go (or going), and what
                # was held leaves inside it as one message (#2045). Looked
                # at again each pass: a brief that failed or found nothing
                # hands it back to the flush.
                wait = min(wait, float(notify_area.BRIEF_POLL_S))
            # Whatever may go now goes: a kind with no hours, or whose own
            # are over, waits for no other.
            if notify_router.load_queue():
                await notify_area._flush_held_findings()
            tz, _name = baselines.house_timezone()
            for kind in notify_kinds.KINDS:
                if _quiet_now(now, kind):
                    end = _quiet_hours(kind)[1]
                    wait = max(60.0, min(
                        wait, notify_router.quiet_ends_at(now, end, tz) - now))
            due_at = notify_router.next_escalation_at()
            if due_at:
                wait = max(ESCALATION_MIN_WAIT_S,
                           min(wait, due_at - time.time()))
            # And a row the dispatcher held to a time (`hold_timed`): one
            # due at 07:10 must not wait for a poll that comes at 07:15.
            hold_at = notify_router.next_hold_at(after=time.time())
            if hold_at:
                wait = max(ESCALATION_MIN_WAIT_S,
                           min(wait, hold_at - time.time()))
            await asyncio.sleep(wait)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a bad pass
            log.warning("notification flush pass failed: %s", exc)
            diagnostics_area._report_async(reports.notify_failure,
                          _findings_notify_target()[0], str(exc),
                          context="quiet-hours flush pass")
            await asyncio.sleep(notify_area.NOTIFY_FLUSH_POLL_S)
