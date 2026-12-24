"""The weekly report: when it goes, what it says, and the notes a person leaves for it."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import addon_options
import backlog
import baselines
import energy
import engine
import findings_store
import journal
import notes_store
import notify_router
import old_statistics
import personality
import rhythm
import run_queue
import schedule_store
import settings_store
import synthesis
import thermal
import usage_pressure
import weekly

import areas.briefs as briefs_area
import areas.card_runs as card_runs_area
import areas.house_facts as house_facts_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.resident_look as resident_look_area
import areas.voice as voice_area
from areas.options import _answer, eff_model
from areas.common import (
    _FACTS_CTX, _NAMES, _beat, _claude, _findings_notify_target, _local_now,
)

log = logging.getLogger("brain")

# The weekly report. The same poll as the brief's and a different gate:
# the day decides whether it goes at all, and the hour only ever opens
# the window — see `weekly.due`.
WEEKLY_POLL_S = 15 * 60
WEEKLY_FIRST_DELAY_S = 600
WEEKLY_SENT_KEY = "weekly_last_sent"
WEEKLY_TEXT_KEY = "weekly_last_text"
WEEKLY_STATE: dict = {"last_sent": schedule_store.get(WEEKLY_SENT_KEY),
                      "last_text": schedule_store.get_text(WEEKLY_TEXT_KEY),
                      "last_error": "", "last_state": {}, "last_pick": {},
                      # One report at a time: a press while one is being
                      # written would send the household a second.
                      "running": False}


def _weekly_enabled() -> tuple[bool, int]:
    """`(on, day index)`. The hour is the brief's, deliberately.

    A third time-of-day option would be a third box saying the same
    thing: `morning_brief_hour` is when brAIn speaks in the morning, and
    the weekly is a morning message. What is genuinely per-report is
    which day.
    """
    opts = addon_options.snapshot() or {}
    on = opts.get("weekly_report")
    if on is None:
        on = os.environ.get("BRAIN_WEEKLY_REPORT", "").lower() in (
            "true", "1", "yes")
    day = opts.get("weekly_report_day")
    if day is None:
        day = os.environ.get("BRAIN_WEEKLY_REPORT_DAY", "")
    return bool(on), weekly.day_index(day or weekly.DEFAULT_DAY)


async def _weekly_energy(now: float) -> dict:
    """The week's meters, or the sentence saying why there are none."""
    import aiohttp

    try:
        async with aiohttp.ClientSession() as session:
            return await energy.week(session, now)
    except Exception as exc:  # noqa: BLE001 — a report without the meters
        # is still a report; one that failed because of them is not.
        log.info("weekly report could not read the meters: %s", exc)
        return {"available": False, "reason": "the meters could not be read"}


async def _weekly_state(now: float, last_sent: float) -> dict:
    """Everything the decision and the prompt read. No model. `last_sent`
    is when the last report went, handed in because a run stamps
    `WEEKLY_STATE` with its own start before it reads the week."""
    # A week, never longer: an add-on that was off for a fortnight must
    # not send a report headed "this week" about three of them, and a
    # finding still open from before it is already in `open_now` and in
    # the one thing to do.
    since = max(last_sent, now - weekly.WEEK_S)
    power = await _weekly_energy(now)
    # The rows somebody can see, which is what "still open" means in a
    # message to them. Unfiltered, the count took in `held` rows — the ones
    # triage looked at and chose NOT to show — and `triaging` ones nothing
    # has judged yet, so the report called rows brAIn had kept off the
    # list "still open", and a week whose only material was held rows
    # could spend a run saying so. The brief has always read "live".
    rows = await asyncio.to_thread(findings_store.list_all, "live")
    settled = await asyncio.to_thread(findings_store.settled_listing)
    tz, _name = baselines.house_timezone()
    tally = await asyncio.to_thread(usage_pressure.week, since, now, tz=tz)
    state = weekly.gather(
        rows, settled, power, since, now=now,
        humidity=list(look_context_area._HUMIDITY_WEEK),
        where=_energy_where(power.get("devices") or {}),
        limit=usage_pressure.report_lines(
            tally, await asyncio.to_thread(settings_store.load)))
    state["limit_tally"] = tally
    # What the nightly step changed on its own this week, in code: the
    # note's closing list (`backlog.shipped_section`), never paraphrased.
    state["own_work"] = backlog.shipped(
        (await asyncio.to_thread(backlog.load))["log"], since, now)
    # The statistics nothing uses while their card is on the list, and what
    # was cleaned up this week.
    state["old_statistics"] = await asyncio.to_thread(
        old_statistics.week_line, now, since, not any(
            f.get("source") == old_statistics.SOURCE for f in rows))
    return state


def _energy_where(devices: dict) -> dict:
    """Where each separately measured device is, for the weekly report's
    "most went to" line (`weekly.energy_share`, #1324): its room off the
    last checks pass, and why it is kept apart from the rooms — a space the
    household said nothing heats (`_said_unconditioned_areas`, the reader
    the heat model's rows use), or a device whose thermometer the heat
    model set aside as a machine's rather than a room's (the thermal
    store's `not_air`). Never raises: unread is no room."""
    out: dict[str, dict] = {}
    try:
        entity_areas = _FACTS_CTX.get("entity_areas") or {}
        unheated = house_facts_area._said_unconditioned_areas(entity_areas)
        store = thermal.load()
        machines = {
            str((_NAMES.get(e) or {}).get("device") or "")
            for e, row in (store.get("unmeasured") or {}).items()
            if isinstance(row, dict) and row.get("kind") == "not_air"}
        machines.discard("")
        for sid in devices:
            row = _NAMES.get(sid) or {}
            spot = {"room": str(row.get("area") or ""),
                    "name": str(row.get("name") or "")}
            if row.get("device") and str(row["device"]) in machines:
                spot["apart"] = "equipment"
            elif str(entity_areas.get(sid) or "") in unheated:
                spot["apart"] = "unconditioned"
            out[sid] = spot
    except Exception as exc:  # noqa: BLE001 — the report without the line
        log.debug("could not place the measured devices: %s", exc)
    return out


async def _weekly_pick(state: dict, now: float, *,
                       pressed: bool = False) -> dict:
    """The one thing the report ends on: the synthesis job's, else the rank's.

    `synthesis` holds the rules; this is the plumbing. Whatever happens the
    severity pick is computed first and journaled beside the choice as the
    baseline, so "does the synthesis earn its run" is a number in the
    journal rather than an impression. A scheduled report answers to the
    three gates every scheduled run answers to (`_resident_gate`); a send
    pressed by hand needs only a credential, the ideas press's rule —
    "automatic runs pause; asking by hand always runs". Every
    way of not running — one candidate, a gate, a failed run, a reply that
    named nothing it was shown — is the old pick with the reason recorded.
    """
    rows = await asyncio.to_thread(findings_store.list_all, "live")
    cands = synthesis.candidates(rows, now)
    baseline = cands[0] if cands else state.get("one_thing")
    chosen = None
    reason = ""
    if not synthesis.worth_asking(cands):
        reason = "fewer than two open problems to choose between"
    else:
        if pressed:
            reason = "" if engine.get_auth() else "there is no Claude credential"
        else:
            reason = resident_look_area._resident_gate(settings_store.load())
        if not reason:
            result = await _claude(
                engine.run_claude,
                synthesis.frame(cands, weekly.week_lines(state), now,
                                str(state.get("memory") or "")),
                synthesis.SYSTEM, eff_model(), synthesis.TIMEOUT_S,
                synthesis.MAX_TURNS, "weekly", job="synthesis",
                schema=synthesis.SCHEMA,
                priority=(run_queue.PRESS if pressed
                          else run_queue.SCHEDULED))
            if not result.get("ok"):
                reason = "the synthesis run failed: " + str(
                    result.get("error") or "no reply")[:80]
            else:
                chosen = synthesis.parse(_answer(result), cands)
                if chosen is None:
                    reason = "the reply named no problem it was shown"
    picked = synthesis.decision(baseline, chosen, reason)
    journal.record(synthesis.JOURNAL_SOURCE,
                   "ok" if chosen is not None else "fallback", ok=True,
                   extra=picked["extra"])
    WEEKLY_STATE["last_pick"] = dict(picked["extra"])
    return picked


async def _send_weekly(now: float, last_sent: float, *,
                       pressed: bool = False) -> str:
    """Gather, decide, and only then ask. Returns what was sent, or ''."""
    state = await _weekly_state(now, last_sent)
    # Numbers, not the content: `last_state` rides into /api/diagnostics
    # and so into the bundle `brain report` attaches to an issue, and a
    # memory line is a fact about somebody's home rather than a
    # diagnostic. Same rule the closures summary carries.
    lore = dict(state.get("learned") or {})
    lore.pop("added", None)
    WEEKLY_STATE["last_state"] = {
        "energy": state.get("energy") or {},
        "findings": state.get("findings") or {},
        "learned": lore,
        "since": state.get("since"),
        "limit": {k: (state.get("limit_tally") or {}).get(k)
                  for k in ("runs", "refused", "days")},
    }
    # Same two blocks the brief gets, and for the same reason: the
    # numbers above are what happened this week, and these are what this
    # house is like. Added after `last_state` is taken, because that
    # rides into /api/diagnostics and a memory excerpt is a fact about
    # somebody's home rather than a diagnostic.
    state["house"] = await card_runs_area._house_prompt_block(now)
    state["memory"] = await asyncio.to_thread(card_runs_area._memory_block)
    if not weekly.worth_reporting(state):
        # Not an error: a quiet week is the design. Clearing it matters
        # because a stale `last_error` beside a report that never went is
        # read as the reason it never went.
        WEEKLY_STATE["last_error"] = ""
        log.info("weekly report: nothing to report, not sent")
        return ""

    # Chosen only once the week is worth a message: a quiet week spends
    # nothing on choosing what it will not say.
    picked = await _weekly_pick(state, now, pressed=pressed)
    state["one_thing"] = picked["pick"]
    state["one_thing_why"] = picked["why"]

    result = await _claude(
        engine.run_analyst, weekly.frame(state),
        await asyncio.to_thread(voice_area._voiced, weekly.SYSTEM),
        eff_model(), weekly.TIMEOUT_S, weekly.MAX_TURNS, "weekly",
        job="weekly",
        priority=run_queue.PRESS if pressed else run_queue.SCHEDULED)
    if not result.get("ok"):
        WEEKLY_STATE["last_error"] = str(result.get("error") or "no reply")
        log.warning("weekly report failed: %s", WEEKLY_STATE["last_error"])
        return ""

    body = weekly.tidy(result.get("text") or result.get("raw") or "")
    if not body:
        WEEKLY_STATE["last_error"] = "the reply was too short to send"
        log.warning("weekly report: %s", WEEKLY_STATE["last_error"])
        return ""
    body += backlog.shipped_section(state.get("own_work") or [],
                                    personality.assistant_name())
    if state.get("old_statistics"):
        body += "\n\n" + state["old_statistics"]

    WEEKLY_STATE["last_error"] = ""
    WEEKLY_STATE["last_text"] = body
    schedule_store.set_text(WEEKLY_TEXT_KEY, body)
    # The report is a note in Insights › Notes, and the phone is only told
    # that it is there (#1902): a notification is a line on a lock screen,
    # not somewhere to read a week.
    note = await asyncio.to_thread(
        notes_store.add, "Your week", body, kind="weekly", now=now)
    if note is None:
        WEEKLY_STATE["last_error"] = "the note could not be kept"
        return ""
    await _send_note_push(note, kind="weekly")
    return body


def _notes_link() -> str | None:
    """Where a tap on a note's push lands: the Notes pane. Only the
    shell's own address carries the pane (`?open=notes`); the Supervisor's
    ingress page does not pass a query on, so there it opens brAIn."""
    path = addon_options.panel_path()
    if path and not path.startswith("/hassio/"):
        return f"{path}?open=notes"
    return path


async def _send_note_push(note: dict, *, kind: str = "note") -> bool:
    """Tell the phone a note is there, by its title, and nothing more."""
    return await notify_area._send_notification(
        [{"text": note["title"], "severity": "info"}],
        message=notify_router.compose_note(note["title"]),
        kind=kind, link=_notes_link())


async def _weekly_loop():
    """Once a week, on the day, at or after the hour this house is up."""
    await asyncio.sleep(WEEKLY_FIRST_DELAY_S)
    while True:
        _beat("weekly")
        try:
            on, want_day = _weekly_enabled()
            service, _sev = _findings_notify_target()
            if on and service:
                now = time.time()
                local = _local_now(now)
                _brief_on, fallback = briefs_area._brief_enabled()
                if weekly.due(now, local.weekday(),
                              local.hour * 60 + local.minute,
                              rhythm.wake_minute(rhythm.profile(), local),
                              fallback, WEEKLY_STATE["last_sent"], want_day):
                    # Stamped before the run, for the brief's reason: a
                    # pass that takes minutes must not let the next tick
                    # start a second one, and a failed report is still
                    # this week's.
                    before = WEEKLY_STATE["last_sent"]
                    WEEKLY_STATE["last_sent"] = now
                    schedule_store.set(WEEKLY_SENT_KEY, now)
                    WEEKLY_STATE["running"] = True
                    try:
                        sent = await _send_weekly(now, before)
                    finally:
                        WEEKLY_STATE["running"] = False
                    log.info("weekly report %s", "sent" if sent else "skipped")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("weekly report pass failed: %s", exc)
        await asyncio.sleep(WEEKLY_POLL_S)


def _weekly_diagnostics() -> dict:
    """Whether the report is on, when it last went, and what it last held."""
    on, want_day = _weekly_enabled()
    return {
        "enabled": on,
        "day": weekly.DAYS[want_day],
        "last_sent": int(WEEKLY_STATE["last_sent"]),
        "last_error": WEEKLY_STATE["last_error"],
        "last_chars": len(WEEKLY_STATE["last_text"]),
        "last_state": WEEKLY_STATE["last_state"],
        # Which rule chose the one thing, and how often the synthesis has
        # agreed with the rank: the number that says whether it earns its run.
        "last_pick": WEEKLY_STATE.get("last_pick") or {},
        "pick": synthesis.agreement(journal.tail(0)),
    }
